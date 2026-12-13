"""``disk_watchdog.actuation`` — the daemon-side lane dispatcher.

EMPEROR RULING K4(a) — BINDING: THE DAEMON EVALUATOR IS THE ONLY AUTHORISER of a reclaim dispatch. The CLI detector is suppress-only: it may refuse a run, it may never authorise one.

The dispatch entry is ``dispatch_reclaim_lane(verdict, ...)`` and it
REQUIRES an evaluator-minted verdict:

* verdict ABSENT (None) ⇒ refused;
* verdict NOT SUSTAINED ⇒ refused (no breach, no lane);
* verdict FORGED (its token is not in the evaluator's live mint set —
  a hand-built ``ReclaimVerdict`` cannot carry a valid token) ⇒ refused;
* verdict STALE (token older than the TTL) ⇒ refused and the token
  burned.

The token is verified AND burned at dispatch (one-shot): a replayed
verdict cannot dispatch twice.

THE INTERNAL DISPATCH API (the substance — reported verbatim):
``daemon/services/job_queue_service.py::JobQueueService.enqueue`` —
reached as ``manager._job_queue_service.enqueue(agent_id=..., message=...,
source="disk_watchdog", ...)``. It creates a ``JobItem`` (``job_type=
"task"``, ``admission_state=QUEUED``) which the ``JobProcessor``
dispatches — the daemon's own task-dispatch machinery, in-process.
The rule-6 anchor row is written AT the dispatch moment with
``lane_ref = job.job_id``; a dispatch failure voids the anchor.

Target agent by kind (the typed-lane routing):
* ``kind=disk-cleanup``    → ``maintenancer`` (fallback ``ari`` when
  maintenancer is absent from the registry)
* ``kind=worktree-reclaim`` → ``giter``

The commission TEXT carries the class-admissibility fence text
VERBATIM (``fences.FENCE_TEXT``) and ENDS with EXACTLY the bare typed
token as the final non-empty line — ``kind=disk-cleanup`` or
``kind=worktree-reclaim`` — nothing after it, no leading whitespace
(the typed-lane token grammar).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

from . import fences as fences_mod
from .config import WatchdogConfig
from .evaluator import (
    KIND_DISK_CLEANUP,
    KIND_WORKTREE_RECLAIM,
    ReclaimVerdict,
)

logger = logging.getLogger(__name__)

#: kind → primary agent (the fallback is resolved live via the registry).
KIND_TARGET_AGENT: dict[str, str] = {
    KIND_DISK_CLEANUP: "maintenancer",
    KIND_WORKTREE_RECLAIM: "giter",
}


def _no_authorisation(*_args: Any, **_kwargs: Any) -> bool:
    """Fail-closed stand-in when the evaluator lacks the token API.

    A verifier/consumer that cannot BIND (kind, population) can never
    authorise — K4(a) fail-closed (fix-round 1 binding semantics).
    """
    return False

#: kind → fallback agent when the primary is not registered.
KIND_FALLBACK_AGENT: dict[str, str] = {
    KIND_DISK_CLEANUP: "ari",
    KIND_WORKTREE_RECLAIM: "ari",
}

#: Job priority for reclaim lanes (2 = near-front; a breach is urgent
#: but must not starve interactive work at priority 1).
LANE_PRIORITY = 2


@dataclass(frozen=True)
class DispatchResult:
    """The dispatch receipt (never raises past this shape)."""

    dispatched: bool
    lane_ref: str = ""
    agent_id: str = ""
    refused_reason: str = ""
    anchor_id: int | None = None
    detail: dict = field(default_factory=dict)


class Actuator:
    """The verdict-gated dispatcher (rule 5's authoriser-bound entry)."""

    def __init__(
        self,
        engine: Any,
        config: WatchdogConfig,
        *,
        evaluator: Any,
        fences: Any,
        job_queue_service_provider: Callable[[], Any] | None = None,
        agent_exists: Callable[[str], bool] | None = None,
    ) -> None:
        self._engine = engine
        self._config = config
        self._evaluator = evaluator
        self._fences = fences
        self._job_queue_service_provider = job_queue_service_provider
        self._agent_exists = agent_exists

    # ── the commission text ─────────────────────────────────────────────

    def build_commission(
        self, verdict: ReclaimVerdict, kind: str, *, reason: str = ""
    ) -> str:
        """Build the reclaim commission.

        The class-admissibility fence text rides VERBATIM and the
        message ENDS with EXACTLY the bare typed token as the final
        non-empty line (the grammar ``^kind=[a-z][a-z-]*$`` full
        match, no leading whitespace, nothing after it).
        """
        header = (
            f"DISK RECLAIM LANE — {kind}\n"
            f"Population: {self._fences.population()}\n"
            f"Observed: used_ratio={verdict.used_ratio:.4f} "
            f"(cap {verdict.cap_ratio:.4f}), "
            f"avail_bytes={verdict.avail_bytes} "
            f"(caution {verdict.caution_bytes}B), "
            f"sustain window {verdict.sustain_s}s "
            "(two-sample rule satisfied).\n"
        )
        if reason:
            header += f"Trigger context: {reason}\n"
        body = (
            "Investigate and reclaim disk space on the fenced population "
            "above. Honor every class-admissibility line below; report "
            "what you reclaimed and what you refused.\n\n"
        )
        # The fence text VERBATIM, then the bare token as the FINAL
        # non-empty line — nothing after it.
        return f"{header}\n{body}{fences_mod.FENCE_TEXT}\nkind={kind}"

    def resolve_agent(self, kind: str) -> str | None:
        """Target agent by kind, with the live registry fallback."""
        primary = KIND_TARGET_AGENT.get(kind)
        fallback = KIND_FALLBACK_AGENT.get(kind, "ari")
        exists = self._agent_exists
        if exists is None:
            try:
                from daemon.registry import get_registry

                registry = get_registry()
                exists = registry.exists
            except Exception:  # noqa: BLE001 — no registry ⇒ fallback by default
                exists = None
        if primary and (exists is None or exists(primary)):
            return primary
        if exists is not None and exists(fallback):
            return fallback
        # No registry and no probe: prefer the primary, the enqueue path
        # will fail loudly if the agent truly does not exist.
        return primary or fallback

    # ── THE AUTHORISED DISPATCH ENTRY (rule 5) ──────────────────────────

    def dispatch_reclaim_lane(
        self,
        verdict: ReclaimVerdict | None,
        *,
        reason: str = "",
        requester: str = "",
    ) -> DispatchResult:
        """Dispatch ONE reclaim lane for an EVALUATOR-MINTED verdict.

        THE ONLY authorisation path. Refuses (never dispatches) when:

        * ``verdict`` is ABSENT;
        * the verdict is not SUSTAINED;
        * the verdict is FORGED (token not in the evaluator's live
          mint set);
        * the verdict is STALE (token past TTL);
        * the fences refuse (rule 6 window / rule 3 census);
        * the config is degraded (NEUTRAL — fail-closed);
        * the job service is unavailable.

        On SUCCESS the rule-6 anchor is written AT the dispatch moment
        with ``lane_ref = job.job_id``. On FAILURE the anchor (if
        already minted) is voided — no live anchor survives a failed
        dispatch.
        """
        kind = verdict.kind if verdict is not None else ""

        # ── 1. the verdict gate (absent / not-sustained / forged / stale) ──
        if verdict is None:
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused: no evaluator verdict — THE DAEMON EVALUATOR "
                    "IS THE ONLY AUTHORISER of a reclaim dispatch (K4(a) "
                    "rule 5); the CLI detector is suppress-only"
                ),
            )
        if not verdict.sustained:
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    f"refused: verdict not sustained ({verdict.reason}) — "
                    "no lane without a sustained breach"
                ),
            )
        if not verdict.config_valid:
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused: config degraded (NEUTRAL, fail-closed) — "
                    + verdict.reason
                ),
            )
        # BINDING CHECK (fix-round 1): the token authorises ONLY its own
        # (kind, population) — a dataclass replace(kind=...) cannot
        # re-target a minted capability at a different lane family.
        if not getattr(self._evaluator, "verify_token", _no_authorisation)(
            verdict.token,
            kind=verdict.kind,
            population=verdict.population,
        ):
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused: verdict token is not a live evaluator mint "
                    "(forged/stale/consumed) — THE DAEMON EVALUATOR IS "
                    "THE ONLY AUTHORISER of a reclaim dispatch"
                ),
            )

        # ── 2. the fences (rule 6 then rule 3) ─────────────────────────────
        decision = self._fences.pre_dispatch(kind)
        if not decision.admissible:
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused by fences: " + decision.reason_text
                ),
                detail={"census": decision.census},
            )

        # ── 3. the target agent ────────────────────────────────────────────
        agent_id = self.resolve_agent(kind)
        if not agent_id:
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    f"refused: no target agent resolvable for kind={kind}"
                ),
            )

        # ── 3b. burn the capability token (ONE-SHOT, after the fences) ─────
        # The consume re-verifies atomically: a raced/forged/stale token
        # fails HERE, before any enqueue. After this point the verdict
        # cannot dispatch again (replay-proof).
        if not getattr(self._evaluator, "consume_token", _no_authorisation)(
            verdict.token,
            kind=verdict.kind,
            population=verdict.population,
        ):
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused: capability token could not be burned "
                    "(not a live evaluator mint) — THE DAEMON EVALUATOR "
                    "IS THE ONLY AUTHORISER of a reclaim dispatch"
                ),
            )

        # ── 4. the commission ──────────────────────────────────────────────
        message = self.build_commission(verdict, kind, reason=reason)

        # ── 5. the INTERNAL DISPATCH API ───────────────────────────────────
        job_queue_service = (
            self._job_queue_service_provider()
            if self._job_queue_service_provider is not None
            else self._resolve_job_service()
        )
        if job_queue_service is None:
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    "refused: job queue service unavailable — dispatch "
                    "not possible (fail-closed; the anchor stays open)"
                ),
            )
        try:
            job = job_queue_service.enqueue(
                agent_id=agent_id,
                message=message,
                source="disk_watchdog",
                priority=LANE_PRIORITY,
                metadata={
                    "disk_watchdog": {
                        "kind": kind,
                        "population": self._fences.population(),
                        "used_ratio": verdict.used_ratio,
                        "avail_bytes": verdict.avail_bytes,
                        "relay": verdict.relay,
                        "requester": requester or "scheduled-fire",
                    }
                },
                job_type="task",
            )
        except Exception as exc:  # noqa: BLE001 — fail-closed, said via alert
            logger.warning(
                "[disk-watchdog] dispatch failed (%s: %s) — no anchor "
                "written (fail-closed)",
                type(exc).__name__,
                exc,
            )
            return DispatchResult(
                dispatched=False,
                refused_reason=(
                    f"refused: dispatch failed ({type(exc).__name__}: {exc}) "
                    "— no live anchor was left"
                ),
            )

        lane_ref = str(getattr(job, "job_id", "") or "")
        anchor_id = None
        try:
            anchor_id = self._fences.record_anchor(kind, lane_ref)
        except Exception:  # noqa: BLE001 — an anchor failure voids the lane?
            # The lane IS dispatched; a missing anchor would let a
            # second lane through — the safer side is to NOT record
            # success and let the caller alert loudly. The anchor
            # failure is logged; the anchor-less state fail-OPENS the
            # next rule-6 read (admissible), which the alert reports.
            logger.exception(
                "[disk-watchdog] anchor write failed AFTER dispatch — "
                "rule-6 window will read admissible; LOUD alert required"
            )

        return DispatchResult(
            dispatched=True,
            lane_ref=lane_ref,
            agent_id=agent_id,
            anchor_id=anchor_id,
            detail={"census": decision.census},
        )

    # ── helpers ─────────────────────────────────────────────────────────

    def _resolve_job_service(self) -> Any | None:
        """The daemon's OWN JobQueueService — reached through the
        manager (the same object the JobProcessor consumes). NO DSN,
        no subprocess, K4(a) throughout."""
        try:
            from daemon.services.disk_watchdog.service import (
                get_disk_watchdog,
            )
        except Exception:  # noqa: BLE001
            return None
        service = get_disk_watchdog()
        manager = getattr(service, "manager", None) if service else None
        return getattr(manager, "_job_queue_service", None)
