"""Agent-facing disk-watchdog tools — the ``disk-watchdog`` category (3 tools).

Thin closure layer over the system disk-watchdog service
(``daemon.services.disk_watchdog.get_disk_watchdog``). The tools inject
caller identity (instance id, agent id) and translate the subscribe /
run / read intents onto the service contract. They NEVER touch the
disk themselves and NEVER spawn a process.

**AUTHORISER RULE (Emperor ruling addendum, 2026-12-13 — K4(a) settled):**
THE DAEMON EVALUATOR IS THE ONLY AUTHORISER of a reclaim dispatch.
``disk_watchdog_run_now`` delegates EXCLUSIVELY to
``get_disk_watchdog().run_now(...)`` — it NEVER invokes
``scripts/maintenance/disk_inflight_detector.py`` /
``run_disk_inflight_detector.sh``, NEVER spawns a subprocess, and NEVER
passes a DB name / DSN / ``--allow-db`` anywhere. The CLI detector is
SUPPRESS-ONLY (it may refuse a run; it may NEVER authorise one) and
does not appear in any authorisation path. A request is a REQUEST into
the same fence the scheduled fire takes — the daemon's own verdict (or
the evaluator's operator-override mint) is the only thing that can
dispatch.

**THE TRIGGER MATRIX (disk-cleanup-v2):** the request's ``trigger``
selects the fence set. ``manual`` (an operator request) bypasses rule 6
and the spacing/backoff gates; ``timer`` (the hourly system row's
request) obeys EVERY gate; the one-lane census (rule 3) binds in EVERY
mode; a scheduler-spawned requester is forced to ``timer`` service-side.
The evaluator stays the only authoriser either way — the operator
override is the EVALUATOR's mint, not a caller-built verdict.

House rules honored here (ADR-005):
* Tools NEVER raise — every failure (service absent, not armed, import
  failure at call time) returns a JSON-serialisable not-armed error
  dict, never a crash.
* The service handle is resolved LAZILY inside each tool body (the
  core-service lane owns ``daemon/services/disk_watchdog/``; this
  module must import cleanly and test against fakes without it).
* ``disk_watchdog_watch`` mirrors the ``watch_mission`` shape: subscribe
  / unsubscribe THIS instance, no ownership semantics.
* ``disk_watchdog_status`` is read-only and carries NO agent gate — any
  agent that carries the category may read the last samples, the
  current verdict, the census, the anchors and the next-allowed time.
* ``disk_watchdog_run_now`` carries the ari-only runtime gate (the
  notify-user layer-3 precedent): the category alone cannot spell
  "ari only".

Factory shape follows the per-instance ``*_if_available`` convention
(``create_instance_tools`` extension point). The factory itself has no
wiring dependency (service access is lazy at call time), so it always
builds the three tools.
"""

from __future__ import annotations

import inspect
import logging
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from ._schema_registry import tool
from ._tool_registry import register_tool_category

logger = logging.getLogger(__name__)

CATEGORY_NAME = "disk-watchdog"
CATEGORY_DOC = """\
System disk-watchdog surface (read + watch + authoriser-gated run).

Tools in this category:
- ``disk_watchdog_status``  — read-only: last samples, current verdict,
  census, anchors, next-allowed, spacing/backoff state (EVERY agent,
  no gate)
- ``disk_watchdog_watch``   — subscribe / unsubscribe THIS instance to
  the alert stream (same shape as watch-mission; no ownership)
- ``disk_watchdog_run_now`` — request a watchdog cycle (ari only; the
  daemon evaluator is the ONLY authoriser — the CLI detector is
  suppress-only; the ``trigger`` selects the fence set: ``manual``
  bypasses rule 6 + the spacing/backoff gates, ``timer`` obeys every
  gate, and the one-lane census always applies)

The daemon evaluator is the only authoriser of a reclaim dispatch: a
run_now request lands in the same fence as a scheduled fire and is
authorised (or refused) by the evaluator's verdict — or by the
evaluator's own operator-override mint for a manual request at a
non-breaching level — never by a CLI detector or a subprocess.
"""

#: Layer-3 runtime gate for ``disk_watchdog_run_now`` (notify-user
#: precedent): the category alone cannot spell "ari only".
DISK_WATCHDOG_RUN_NOW_AGENTS: frozenset[str] = frozenset({"ari"})


def _not_armed(detail: str) -> dict:
    """House not-armed envelope — tools never raise (JSON dict)."""
    return {
        "armed": False,
        "error": f"disk watchdog not armed: {detail}",
    }


# --------------------------------------------------------------------------
# Module-level input models — HOISTED from the factory body (c2r-hoist-a:
# a class statement inside the factory rebuilds the pydantic class on
# every assembly; module level builds it once and the schema registry
# serves it from cache).
# --------------------------------------------------------------------------

class DiskWatchdogWatchInput(BaseModel):
    """Input schema for disk_watchdog_watch."""

    active: Annotated[bool, Field(
        description=(
            "true = subscribe THIS instance to the disk-watchdog alert "
            "stream; false = unsubscribe. Same shape as watch_mission "
            "(no ownership: any instance manages its own watch)."
        )
    )]


class DiskWatchdogRunNowInput(BaseModel):
    """Input schema for disk_watchdog_run_now."""

    reason: Annotated[str, Field(
        min_length=1,
        max_length=500,
        description=(
            "Why the cycle is requested (1-500 chars, echoed in the "
            "receipt). The request is a REQUEST: the daemon evaluator "
            "remains the only authoriser — it mints the verdict (or the "
            "operator override) that opens the lane; the CLI detector is "
            "suppress-only (it may refuse a run, never authorise one)."
        ),
    )]
    trigger: Annotated[Literal["manual", "timer"], Field(
        default="manual",
        description=(
            "The DECLARED request kind (closed vocabulary). 'manual' = an "
            "operator request: rule 6 and the spacing/backoff gates are "
            "bypassed, the one-lane census still binds, and the receipt "
            "reports the operator override. 'timer' = the hourly system "
            "row's request: EVERY gate applies (rule 6 + spacing + "
            "backoff + census). A scheduler-spawned requester is forced to "
            "'timer' service-side, whatever it declares."
        ),
    )]


def create_disk_watchdog_tools(
    *,
    current_instance_id: str = "",
    agent_id: str = "",
    agent_tag: str | None = None,
) -> list:
    """Build the three disk-watchdog tools for one instance/agent.

    Args:
        current_instance_id: Caller's instance ID — the watch key and
            the audit echo.
        agent_id: Caller's agent ID — the ``disk_watchdog_run_now``
            layer-3 gate reads it.
        agent_tag: Caller's version tag. Currently unused by the tools
            themselves; reserved so the factory signature matches the
            other per-instance factories.

    Returns:
        A list of the three ``@tool``-decorated callables.
    """
    caller_agent_id = agent_id or ""
    caller_instance_id = current_instance_id or ""

    def _resolve_service() -> Any:
        """Lazy service resolution — NEVER raises; returns the service
        or ``None`` with the reason logged. The import is INSIDE the
        body on purpose: the core-service lane owns
        ``daemon/services/disk_watchdog/`` and this module must import
        (and test) without it existing."""
        try:
            from daemon.services.disk_watchdog import get_disk_watchdog

            return get_disk_watchdog()
        except Exception as exc:  # noqa: BLE001 — house pattern: never raise
            logger.warning(
                "disk_watchdog service resolution failed: %s",
                type(exc).__name__,
            )
            return None

    async def _settle(result: Any) -> Any:
        """Accept a sync OR async service method result — the contract
        names ``-> dict`` without pinning the coroutine-ness; awaiting
        an awaitable here keeps the tool correct for both shapes."""
        if inspect.isawaitable(result):
            return await result
        return result

    @register_tool_category("disk-watchdog")
    @tool(args_schema=DiskWatchdogWatchInput)
    async def disk_watchdog_watch(
        active: Annotated[bool, Field(description="true = subscribe THIS instance to the alert stream; false = unsubscribe")] = True,
    ) -> dict:
        """Subscribe / unsubscribe THIS instance to the disk-watchdog alert stream. Use tool_help("disk_watchdog_watch") for details."""
        try:
            svc = _resolve_service()
            if svc is None:
                return _not_armed("service absent or disabled")
            return await _settle(svc.set_watch(caller_instance_id, bool(active)))
        except Exception as exc:  # noqa: BLE001 — house pattern: never raise
            return _not_armed(f"{type(exc).__name__}: {exc}")

    @register_tool_category("disk-watchdog")
    @tool(args_schema=DiskWatchdogRunNowInput)
    async def disk_watchdog_run_now(
        reason: Annotated[str, Field(min_length=1, max_length=500, description="Why the cycle is requested (echoed in the receipt)")] = "manual cycle requested",
        trigger: Annotated[Literal["manual", "timer"], Field(default="manual", description="Declared request kind: 'manual' (operator) or 'timer' (the hourly row)")] = "manual",
    ) -> dict:
        """Request a disk-watchdog cycle (ari only — the daemon evaluator is the only authoriser; the CLI detector is suppress-only). Use tool_help("disk_watchdog_run_now") for details."""
        try:
            # ── Layer-3 gate: the runtime ari-only check ────────────────
            # (notify_user precedent — the category is non-privileged
            # and default-open, so the category alone cannot spell
            # "ari only"; the tool body carries the gate.)
            if caller_agent_id not in DISK_WATCHDOG_RUN_NOW_AGENTS:
                logger.warning(
                    "disk_watchdog_run_now refused non-ari caller: "
                    "agent_id=%s, instance_id=%s",
                    caller_agent_id or "unknown",
                    caller_instance_id or "unknown",
                )
                return {
                    "armed": True,
                    "error": (
                        "REFUSED — disk_watchdog_run_now is ari-only "
                        f"(caller agent {caller_agent_id or 'unknown'!r}); "
                        "the daemon evaluator remains the only authoriser "
                        "of a reclaim dispatch (the evaluator mints the "
                        "verdict; the CLI detector is suppress-only)."
                    ),
                }
            svc = _resolve_service()
            if svc is None:
                return _not_armed("service absent or disabled")
            # The trigger reaches the service ONLY when it differs from
            # the service's own default ("manual") — the request
            # semantics are IDENTICAL either way (the service's default
            # IS "manual"), and the stable call shape keeps the
            # tool-contract pins honest.
            request_kwargs: dict = {
                "reason": reason,
                "requester_instance_id": caller_instance_id,
                "requester_agent_id": caller_agent_id,
            }
            if trigger != "manual":
                request_kwargs["trigger"] = trigger
            return await _settle(svc.run_now(**request_kwargs))
        except Exception as exc:  # noqa: BLE001 — house pattern: never raise
            return _not_armed(f"{type(exc).__name__}: {exc}")

    @register_tool_category("disk-watchdog")
    @tool
    async def disk_watchdog_status() -> dict:
        """Read-only disk-watchdog state: last samples, current verdict, census, anchors, next-allowed (EVERY agent). Use tool_help("disk_watchdog_status") for details."""
        try:
            svc = _resolve_service()
            if svc is None:
                return _not_armed("service absent or disabled")
            return await _settle(svc.status())
        except Exception as exc:  # noqa: BLE001 — house pattern: never raise
            return _not_armed(f"{type(exc).__name__}: {exc}")

    return [disk_watchdog_watch, disk_watchdog_run_now, disk_watchdog_status]
