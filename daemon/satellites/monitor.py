"""DD9 — the default-ON satellites re-ensure monitor (G8).

The boot ensure is no longer the ONLY chance a managed satellite gets. This
module owns the monitor loop that runs BESIDE the ensure (same daemon, same
audit ledger) and re-runs the ensure when a managed satellite is NOT serving
while the kingdom-node is up.

The monitor is deliberately BORING: every decision it takes is one of four
shapes, and each shape is pinned by a unit test:

* **STAND DOWN** — the main is not up (boot epoch unset / readiness not
  green), the boot ensure task is still in flight, a mid-roll row is young
  (``kill-pending`` / ``killed`` / ``start-pending`` younger than
  ``3 x post_start_wait_s``), the satellite is HEALTHY, or the deployment is
  inside its cooldown. No action; the healthy case resets the attempt
  counter / backoff / cooldown.
* **ACT** — the unit is inactive/not-found while the main is up, OR the
  newest audit row for this env is a non-verified terminal with no later
  ``started:ok`` / ``reensure:recovered``. One attempt = one
  ``reensure:attempt`` row (INFO log) + one awaited ``ensure_fn`` call.
* **RECOVERED** — the attempt ended in a VERIFIED satellite
  (``started:ok`` / ``left-alone``) ⇒ one ``reensure:recovered`` row and the
  counters reset.
* **EXHAUSTED** — the bounded attempt cap (N) was burned without a verified
  satellite ⇒ one ``reensure:exhausted`` row + a LOUD alarm, then a COOLDOWN;
  after the cooldown a FRESH cycle of N attempts starts (so the monitor never
  becomes a permanent blind spot, and never thrashes either).

INVARIANTS (the pins):

* never run two ensures concurrently (the ensure is awaited INLINE and the
  boot-ensure in-flight guard stands the monitor down);
* never touch a healthy satellite (healthy ⇒ stand down);
* never act while the main is not up;
* never raise out of the loop (a raising tick is logged ERROR and the loop
  continues with the next tick).

All time is injectable (``sleep_fn`` / ``clock`` / ``now_fn``) so the unit
pins drive time without waiting.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from daemon.repositories.satellites.models import (
    OUTCOME_KILL_PENDING,
    OUTCOME_KILLED,
    OUTCOME_LEFT_ALONE,
    OUTCOME_REENSURE_ATTEMPT,
    OUTCOME_REENSURE_EXHAUSTED,
    OUTCOME_REENSURE_RECOVERED,
    OUTCOME_REFUSED_FOREIGN,
    OUTCOME_SKIPPED_GATE,
    OUTCOME_START_PENDING,
    OUTCOME_STARTED_OK,
    REFUSED_PREDICATE_PREFIX,
    SatelliteAuditEvent,
)
from daemon.satellites import identity as ID
from daemon.satellites import manifest as M
from daemon.satellites import refusals as R
from daemon.satellites import start_unit as SU
from daemon.satellites.backoff import BoundedBackoff, RollRetryParams

logger = logging.getLogger("daemon.satellites")

# W2: upper bound on a monitor audit commit (mirrors ensure's discipline).
_TERMINAL_COMMIT_TIMEOUT_S = 5.0

#: X3: the bound on the monitor's READS (the audit tail + the occupancy
#: probe). The SAME discipline as ``_TERMINAL_COMMIT_TIMEOUT_S``: a wedged read
#: must never hang a tick — the tick STANDS DOWN with ONE WARN (no row, no
#: act). Never an exception out of the loop.
_READ_TIMEOUT_S = 5.0

#: The FLOOR of the stand-down streak (how many not-up ticks since the last ACT
#: end the lane LOUD). A named constant, not a bare 5: the floor is a
#: operational decision (the live incident logged 15 silent stand-downs), and
#: a magic number in an expression is invisible in a review.
_STAND_DOWN_EXHAUST_FLOOR = 5

#: X2 — the DETERMINISTIC refusal reasons (the ENUMERATED set). A refusal is
#: deterministic ONLY when its REASON is one of these tokens; EVERYTHING else
#: (``gate-error``, ``occupant-tables-unreadable``, ``occupant-unresolvable``,
#: any unknown reason) is TRANSIENT ⇒ the monitor ACTS (fail toward action,
#: never toward blindness).
#:
#: The arming-gate reasons are the house vocabulary
#: (``daemon/satellites/identity.py`` — the ``REASON_*`` constants): the
#: platform seam (``platform-unsupported``), the operator kill switch
#: (``disabled-by-operator``) and the NOT-ARMED shape(s) (every gate leg).
DETERMINISTIC_GATE_REASONS = frozenset(
    {
        ID.REASON_PLATFORM_UNSUPPORTED,
        ID.REASON_DISABLED_BY_OPERATOR,
        ID.REASON_ROLE_PUBLIC_SURFACE,
        ID.REASON_ENV_UNRESOLVED,
        ID.REASON_INSTALL_LAYOUT_MISSING,
        ID.REASON_NOT_FROZEN,
        ID.REASON_EXE_NOT_UNDER_RELEASES,
        ID.REASON_MANIFEST_ROW_MISSING,
        ID.REASON_DEPLOYMENT_NOT_ARMED,
        ID.REASON_MAIN_PORT_EPHEMERAL,
        ID.REASON_EXE_NOT_CURRENT_RELEASE,
        ID.REASON_PYTEST_DEFAULT_OFF,
    }
)

#: The TRANSIENT predicate tails: refusals whose CAUSE is a runtime READ (the
#: occupancy tables / the holders) that may well succeed next tick, PLUS the
#: CALLER's unclassified fallback tail (``unknown`` — a "no code returned"
#: condition, which is NOT a static fact). Everything else in
#: :data:`daemon.satellites.refusals.PREDICATE_TAILS` is DETERMINISTIC (a
#: static config fact: retrying can never change the answer).
#:
#: ``unknown`` is DECLARED here (approver finding d) — it used to land in the
#: transient bucket only INCIDENTALLY (it was simply absent from the closed
#: vocabulary), which meant an undeclared tail could reappear silently.
TRANSIENT_PREDICATE_TAILS = frozenset(
    {
        "occupant-tables-unreadable",
        "occupant-unresolvable",
        R.UNCLASSIFIED_PREDICATE,
    }
)

#: The DETERMINISTIC predicate tails (``daemon/satellites/refusals.py``) —
#: DERIVED from the module's CLOSED list MINUS the transient set above (R1):
#: the pre-cutover sibling (``legacy-views-unit-present``), the ``port-*``
#: family and the listener/other-deployment facts (``own-main-listener``,
#: ``own-metrics-listener``, ``other-deployment-port``, ``main-port-ephemeral``).
#: Deriving (not enumerating) means a NEW predicate in refusals.py is
#: deterministic by default and can never silently land in the transient
#: bucket (attempt → exhaust → 600 s cooldown → repeat, forever).
DETERMINISTIC_PREDICATE_TAILS = frozenset(
    set(R.PREDICATE_TAILS) - TRANSIENT_PREDICATE_TAILS
)

#: The ``port-*`` predicate family (a PREFIX rule — a future port leg stays
#: deterministic without a code change here).
DETERMINISTIC_PREDICATE_PREFIXES = ("port-",)

#: The DETERMINISTIC refusal OUTCOMES (approver finding d-ii). A refusal that
#: carries NO reason token cannot be classified by reason — but one outcome is
#: a deterministic FACT about the deployment, not a runtime read:
#:
#: * ``refused-foreign-deployment`` — the occupant attributes to ANOTHER root.
#:   That is a STATIC fact about the holder: retrying can never change the
#:   answer, so the monitor MUST stand down instead of burning a full cycle
#:   (attempt → exhaust → ``reensure:exhausted`` alarm → 600 s cooldown) every
#:   ~11 minutes against a holder it may never touch.
#:
#: The set is explicit (never prefix-derived): a NEW refusal outcome must be
#: added here deliberately, so the transient/deterministic split can never
#: drift by omission.
DETERMINISTIC_REFUSAL_OUTCOMES = frozenset(
    {
        OUTCOME_REFUSED_FOREIGN,
    }
)

__all__ = [
    "DETERMINISTIC_GATE_REASONS",
    "DETERMINISTIC_PREDICATE_PREFIXES",
    "DETERMINISTIC_PREDICATE_TAILS",
    "DETERMINISTIC_REFUSAL_OUTCOMES",
    "MID_ROLL_OUTCOMES",
    "NON_VERIFIED_TERMINALS_EXACT",
    "NON_VERIFIED_TERMINALS_PREFIXES",
    "RECOVERY_OUTCOMES",
    "SatelliteReEnsureMonitor",
    "TICK_DISABLED",
    "TICK_EXHAUSTED",
    "TICK_RECOVERED",
    "TICK_STAND_DOWN",
    "TICK_TRIGGERED",
    "TRANSIENT_PREDICATE_TAILS",
    "TRIGGER_UNIT_INACTIVE",
    "TRIGGER_UNIT_NOT_SERVING",
    "TRIGGER_UNVERIFIED_TERMINAL",
]


# ── vocabulary ──────────────────────────────────────────────────────────────

#: Rows that mean "a roll is IN FLIGHT". While the newest row for the
#: deployment is one of these AND it is young, the monitor stands down (the
#: mid-roll window — never act on a satellite that is being rolled).
MID_ROLL_OUTCOMES = frozenset({OUTCOME_KILL_PENDING, OUTCOME_KILLED, OUTCOME_START_PENDING})

#: Terminal outcomes that mean "the last roll did NOT end in a verified
#: satellite" (the monitor's trigger when the unit looks alive but is not
#: serving).
NON_VERIFIED_TERMINALS_EXACT = frozenset(
    {
        "started:lost-race",
        "started:unhealthy-after-bound",
        "ensure:exception",
        "ensure:interrupted",
    }
)

#: Prefix families of the same class (``start-failed:*`` / ``start-refused:*``
#: / ``refused-*`` — the tail is data).
NON_VERIFIED_TERMINALS_PREFIXES = ("start-failed:", "start-refused:", "refused-")

#: The ensure outcomes that count as a RECOVERY (the satellite is verified
#: serving again).
RECOVERY_OUTCOMES = frozenset({OUTCOME_STARTED_OK, OUTCOME_LEFT_ALONE})

#: Terminal outcomes that CLOSE a roll generation (G5 linkage): once one of
#: these carries the same ``roll_generation`` as the newest roll-progress row,
#: the roll is over and the mid-roll guard no longer applies.
ROLL_TERMINAL_OUTCOMES = frozenset(
    {
        "started:ok",
        "started:lost-race",
        "started:unhealthy-after-bound",
    }
)
ROLL_TERMINAL_PREFIXES = ("start-failed:", "start-refused:", "started:exited:")

# Tick outcomes (the value :meth:`SatelliteReEnsureMonitor.run_once` returns).
TICK_DISABLED = "disabled"
TICK_STAND_DOWN = "stand-down"
TICK_TRIGGERED = "attempted"
TICK_RECOVERED = "recovered"
TICK_EXHAUSTED = "exhausted"

#: Trigger names (the ``reensure:attempt`` row's ``detail.trigger``).
TRIGGER_UNIT_INACTIVE = "unit-inactive"
TRIGGER_UNVERIFIED_TERMINAL = "unverified-terminal"
TRIGGER_UNIT_NOT_SERVING = "unit-not-serving"


def _get(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


def _json(value: Any) -> str:
    try:
        return json.dumps(value, default=str, sort_keys=True)
    except Exception:  # pragma: no cover — defensive
        return json.dumps({"unserialisable": type(value).__name__})


def _ensure_switch_disabled(value: Any) -> bool:
    if value is None:
        return False
    token = str(value).strip().lower()
    if not token:
        return False
    return token in ("0", "false", "no", "off")


def _is_non_verified_terminal(outcome: Optional[str]) -> bool:
    """True iff ``outcome`` is a terminal that did NOT verify a satellite."""
    if not outcome:
        return False
    text = str(outcome)
    if text in NON_VERIFIED_TERMINALS_EXACT:
        return True
    return text.startswith(NON_VERIFIED_TERMINALS_PREFIXES)


def _refusal_reason_tokens(outcome: Optional[str], detail: Any = None) -> List[str]:
    """The reason tokens a refusal row/result carries (never raises).

    ONLY the two refusal shapes carry a reason:

    * ``refused-predicate:<tail>`` — the CODE is the reason (``refusals.py``
      builds it there; the row's detail only EXPLAINs it);
    * ``skipped-gate`` — the reason is in the DETAIL: the platform seam
      writes ``{"reason": "platform-unsupported"}`` and the gate's
      not-armed shape writes ``{"reasons": [...]}`` (``ensure.py``).

    Any OTHER outcome (a recovery, a terminal, ...) is NOT a refusal and
    carries NO token — it can never be classified as a deterministic refusal.

    An EMPTY token list (a refusal whose reason could not be read) ⇒ the
    refusal is TRANSIENT (the monitor acts — fail toward action, never toward
    blindness).
    """
    tokens: List[str] = []
    text = str(outcome or "")
    if text.startswith(REFUSED_PREDICATE_PREFIX):
        tail = text[len(REFUSED_PREDICATE_PREFIX) :].strip()
        if tail:
            tokens.append(tail)
    elif text == OUTCOME_SKIPPED_GATE:
        payload = detail
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except Exception:
                payload = None
        if isinstance(payload, dict):
            reason = payload.get("reason")
            if isinstance(reason, str) and reason.strip():
                tokens.append(reason.strip())
            reasons = payload.get("reasons")
            if isinstance(reasons, (list, tuple)):
                for item in reasons:
                    if isinstance(item, str) and item.strip():
                        tokens.append(item.strip())
    seen = set()
    unique: List[str] = []
    for token in tokens:
        if token in seen:
            continue
        seen.add(token)
        unique.append(token)
    return unique


def _is_deterministic_reason(token: str) -> bool:
    """True iff ONE reason token names a DETERMINISTIC refusal reason."""
    text = str(token or "").strip()
    if not text:
        return False
    if text in DETERMINISTIC_GATE_REASONS:
        return True
    if text in DETERMINISTIC_PREDICATE_TAILS:
        return True
    return text.startswith(DETERMINISTIC_PREDICATE_PREFIXES)


def _is_deterministic_refusal(outcome: Optional[str], detail: Any = None) -> bool:
    """True iff the refusal is DETERMINISTIC (X2 — NEVER the prefix).

    Two shapes, in this order:

    1. the refusal's OUTCOME is one of the ENUMERATED deterministic outcomes
       (:data:`DETERMINISTIC_REFUSAL_OUTCOMES` — e.g.
       ``refused-foreign-deployment``): a STATIC fact about the deployment,
       which no retry can change;
    2. otherwise the refusal's REASON is deterministic — only for the
       ENUMERATED set (the arming-gate reasons, ``legacy-views-unit-present``
       and the ``port-*`` predicate family).

    EVERYTHING else — ``gate-error``, ``occupant-tables-unreadable``,
    ``occupant-unresolvable``, the ``unknown`` fallback tail, any unknown
    reason, a reason-less row — is TRANSIENT ⇒ the monitor ACTS (fail toward
    action, never toward blindness).
    """
    if str(outcome or "") in DETERMINISTIC_REFUSAL_OUTCOMES:
        return True
    tokens = _refusal_reason_tokens(outcome, detail)
    if not tokens:
        return False
    return all(_is_deterministic_reason(token) for token in tokens)


def _is_roll_terminal(outcome: Optional[str]) -> bool:
    """True iff ``outcome`` is a TERMINAL row of a roll (closes its generation)."""
    if not outcome:
        return False
    text = str(outcome)
    if text in ROLL_TERMINAL_OUTCOMES:
        return True
    return text.startswith(ROLL_TERMINAL_PREFIXES)


def _roll_generation(row: Any) -> Optional[str]:
    """The ``roll_generation`` linkage carried in a row's detail (G5), or None."""
    detail = _get(row, "detail")
    if isinstance(detail, str):
        try:
            detail = json.loads(detail)
        except Exception:
            return None
    if isinstance(detail, dict):
        generation = detail.get("roll_generation")
        if generation:
            return str(generation)
    return None


def _parse_iso(value: Optional[str]) -> Optional[datetime]:
    """Parse an ISO-8601 stamp; ``None`` when unparseable (never raises)."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except Exception:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


class _MonitorReadTimeout(Exception):
    """A monitor read exceeded its bound (X3).

    The tick STANDS DOWN on it: no row, no act, ONE WARN (never an exception
    out of the loop). The audit-tail read raises it; the occupancy read turns
    it into "unreadable" (the health verdict's ``unknown`` shape).
    """


@dataclass
class _Cycle:
    """The per-deployment attempt counter + cooldown deadline."""

    attempts: int = 0
    cooldown_until: float = 0.0


class _AuditSink:
    """Adapts the ensure's ``_Auditor`` OR the raw audit repository.

    The monitor only ever writes three outcomes, so the sink is thin: build
    the row (via the ``_Auditor`` when one is supplied, else locally) and
    commit it OFF the event loop through the injected ``to_thread`` seam (the
    ensure's B2 discipline — a blocking DB write never stalls the daemon's
    lifespan loop).
    """

    def __init__(
        self,
        audit: Any,
        *,
        manifest: M.SatelliteManifest,
        env_name: Optional[str] = None,
        env_source: Optional[str] = None,
        install_root: Optional[str] = None,
        to_thread: Callable[..., Any] = asyncio.to_thread,
        logger: logging.Logger = logger,
    ) -> None:
        self._audit = audit
        self._manifest = manifest
        self._env_name = env_name
        self._env_source = env_source
        self._install_root = install_root
        self._to_thread = to_thread
        self._logger = logger

    def _build(self, outcome: str, detail: Dict[str, Any], deployment: Any) -> Any:
        return SatelliteAuditEvent(
            verb="ensure",
            outcome=outcome,
            deployment_name=self._manifest.name,
            declared_port=(
                int(deployment.bind_port) if deployment is not None else None
            ),
            env_name=self._env_name,
            env_source=self._env_source,
            install_root=self._install_root,
            detail=_json(detail),
        )

    async def commit(
        self,
        outcome: str,
        *,
        detail: Optional[Dict[str, Any]] = None,
        deployment: Any = None,
    ) -> bool:
        """Commit ONE monitor row. Never raises (a failed audit is a WARN)."""
        if self._audit is None:
            self._logger.warning(
                "satellite re-ensure audit sink has no writer (outcome=%s)", outcome
            )
            return False
        payload = dict(detail or {})
        try:
            if hasattr(self._audit, "commit_async"):
                await self._audit.commit_async(
                    outcome,
                    to_thread=self._to_thread,
                    deployment=deployment,
                    detail=payload,
                )
                return True
            row = self._build(outcome, payload, deployment)
            await asyncio.wait_for(
                _maybe_await(self._to_thread(self._audit.commit, row)),
                timeout=_TERMINAL_COMMIT_TIMEOUT_S,
            )
            return True
        except Exception as exc:  # noqa: BLE001 — the audit is best-effort here
            self._logger.error(
                "satellite re-ensure audit commit failed (outcome=%s): %s", outcome, exc
            )
            return False

    def set_context(
        self,
        env_name: Optional[str] = None,
        env_source: Optional[str] = None,
        install_root: Optional[str] = None,
    ) -> None:
        """The env identity is resolved lazily (the arming gate) — keep it fresh."""
        if env_name is not None:
            self._env_name = env_name
        if env_source is not None:
            self._env_source = env_source
        if install_root is not None:
            self._install_root = install_root


class SatelliteReEnsureMonitor:
    """The DD9 monitor: one tick per interval, bounded attempts, loud terminal.

    Every collaborator is injectable, so the unit pins drive the monitor with
    fakes only (no systemd, no ``/proc`` read, no DB, no socket).
    """

    def __init__(
        self,
        *,
        manifest: M.SatelliteManifest,
        ensure_fn: Callable[..., Any],
        audit: Any = None,
        repo: Any = None,
        alarm: Optional[Callable[..., Any]] = None,
        logger_: Optional[logging.Logger] = None,
        main_up_fn: Optional[Callable[[], Any]] = None,
        ensure_in_flight_fn: Optional[Callable[[], bool]] = None,
        env_name: Optional[str] = None,
        deps: Any = None,
        query_state_fn: Optional[Callable[..., Any]] = None,
        probe_fn: Optional[Callable[..., Any]] = None,
        occupants_fn: Optional[Callable[..., Any]] = None,
        gate_fn: Optional[Callable[..., Any]] = None,
        enabled: bool = True,
        ensure_enabled: bool = True,
        initial_delay_s: float = 45.0,
        interval_s: float = 30.0,
        base_backoff_s: float = 2.0,
        max_backoff_s: float = 120.0,
        max_attempts: int = 5,
        cooldown_s: float = 600.0,
        sleep_fn: Callable[[float], Awaitable[Any]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
        now_fn: Optional[Callable[[], datetime]] = None,
        to_thread: Callable[..., Any] = asyncio.to_thread,
        proc_root: str = "/proc",
        exclude_pid: Optional[int] = None,
        audit_scan_limit: int = 50,
        read_timeout_s: float = _READ_TIMEOUT_S,
        env_source: Optional[str] = None,
        install_root: Optional[str] = None,
    ) -> None:
        """Construct the monitor.

        Args:
            manifest: The satellite manifest (the armed deployment row + the
                health params, incl. ``post_start_wait_s``).
            ensure_fn: The UNCHANGED ``satellite_ensure`` entry point, awaited
                INLINE by the monitor (``await ensure_fn()``).
            audit: The ensure's ``_Auditor`` OR the audit repository.
            repo: The audit repository (used to read the newest rows); falls
                back to ``audit`` when it exposes ``list_recent``.
            alarm: The house alarm closure — the PRODUCTION shape
                (``make_default_alarm``): ``alarm(outcome, detail_dict)``,
                ONE detail dict (never unpacked kwargs).
            main_up_fn: The main-up gate — ``True`` only when the boot epoch
                is set AND (the readiness composite is green OR the main's own
                listener answers — the composite OR the listener, per
                ``probe.satellites_main_up``; the composite alone flaps under
                load). It MAY be a coroutine function: the monitor AWAITS it
                (``bool(<coroutine>)`` is always True — an unawaited gate
                inverts guard 1, the C1 defect).
            ensure_in_flight_fn: ``True`` while the boot ensure task is not
                done.
            env_name: The kingdom env (resolved from the arming gate when
                absent).
            deps: The ensure's ``SatelliteEnsureDeps`` bundle — the monitor
                reuses its ``probe_fn`` / ``occupants_fn`` /
                ``query_state_fn`` / ``to_thread`` / ``alarm_fn`` /
                ``gate_fn`` when the individual callables are not given.
            enabled: The kill switch (DEFAULT ON). Disabled ⇒ the loop never
                starts (one INFO log, no audit row).
            initial_delay_s / interval_s: The loop cadence.
            base_backoff_s / max_backoff_s / max_attempts: The bounded retry
                schedule (DD8 ``BoundedBackoff``).
            cooldown_s: How long the monitor stands down after an exhaustion
                before it starts a FRESH cycle.
            sleep_fn / clock / now_fn: The injectable timers (the unit pins
                drive time without waiting).
        """
        self.manifest = manifest
        self.ensure_fn = ensure_fn
        self._logger = logger_ if logger_ is not None else logger
        self._alarm = alarm
        self._main_up_fn = main_up_fn
        self._ensure_in_flight_fn = ensure_in_flight_fn
        self.env_name = env_name
        self.enabled = bool(enabled)
        self.ensure_enabled = bool(ensure_enabled)

        self.initial_delay_s = float(initial_delay_s)
        self.interval_s = float(interval_s)
        self.base_backoff_s = float(base_backoff_s)
        self.max_backoff_s = float(max_backoff_s)
        self.max_attempts = max(1, int(max_attempts))
        # The STAND-DOWN streak (2026-12-22 roll-repair): how many CONSECUTIVE
        # guard stand-downs end the lane LOUD. A guard stand-down consumes NO
        # attempt (no row, no act), so WITHOUT this the lane could stand down
        # forever in silence while the satellite drifted. Its threshold is
        # DERIVED from ``max_attempts`` (the attempt ladder's budget) but it
        # counts a DIFFERENT thing — CONSECUTIVE stand-downs, not attempts:
        # the two budgets never mix (a stand-down consumes no attempt).
        self.stand_down_exhaust_after = max(_STAND_DOWN_EXHAUST_FLOOR, int(self.max_attempts))
        self._stand_down_streak: int = 0
        self._stand_down_guard: Optional[str] = None
        self._stand_down_cooldown_until: float = 0.0
        self.cooldown_s = float(cooldown_s)

        self._sleep_fn = sleep_fn
        self._clock = clock
        self._now_fn = now_fn if now_fn is not None else (lambda: datetime.now(timezone.utc))
        self._to_thread = to_thread
        self._proc_root = proc_root
        self._exclude_pid = exclude_pid
        self._audit_scan_limit = int(audit_scan_limit) if audit_scan_limit else 50
        # X3: the bound on every READ the tick does (the audit tail + the
        # occupancy probe). Injectable so the unit pins can drive a hanging
        # read without waiting the production bound.
        self._read_timeout_s = max(0.01, float(read_timeout_s))

        # Collaborators: explicit wins, else the ensure's deps bundle.
        self._query_state_fn = query_state_fn
        self._probe_fn = probe_fn
        self._occupants_fn = occupants_fn
        self._gate_fn = gate_fn
        if deps is not None:
            if self._query_state_fn is None:
                self._query_state_fn = getattr(deps, "query_state_fn", None)
            if self._probe_fn is None:
                self._probe_fn = getattr(deps, "probe_fn", None)
            if self._occupants_fn is None:
                self._occupants_fn = getattr(deps, "occupants_fn", None)
            if self._gate_fn is None:
                self._gate_fn = getattr(deps, "gate_fn", None)
            if self._to_thread is asyncio.to_thread:
                candidate = getattr(deps, "to_thread", None)
                if candidate is not None:
                    self._to_thread = candidate
            if self._alarm is None:
                self._alarm = getattr(deps, "alarm_fn", None)
        self._exclude_pid = (
            exclude_pid if exclude_pid is not None else os.getpid()
        )

        # The audit sink + the row reader.
        self._audit_obj = audit if audit is not None else repo
        self._repo = repo
        if self._repo is None and hasattr(self._audit_obj, "list_recent"):
            self._repo = self._audit_obj
        self._sink = _AuditSink(
            self._audit_obj,
            manifest=manifest,
            env_name=env_name,
            env_source=env_source,
            install_root=install_root,
            to_thread=self._to_thread,
            logger=self._logger,
        )

        self._cycles: Dict[str, _Cycle] = {}
        self._backoffs: Dict[str, BoundedBackoff] = {}
        self._task: Optional[asyncio.Task] = None
        self._last_state: Any = None
        self._last_rows: List[Any] = []

    # ── knobs / helpers ──────────────────────────────────────────────────

    @property
    def health(self) -> M.HealthParams:
        """The manifest's health params (incl. ``post_start_wait_s``)."""
        return self.manifest.health

    @property
    def mid_roll_window_s(self) -> float:
        """The mid-roll window: ``3 x post_start_wait_s`` (DD9)."""
        return 3.0 * float(self.health.post_start_wait_s)

    def _cycle(self, key: str) -> _Cycle:
        cycle = self._cycles.get(key)
        if cycle is None:
            cycle = _Cycle()
            self._cycles[key] = cycle
        return cycle

    def _backoff_for(self, key: str) -> BoundedBackoff:
        """The cycle's shared DD8 backoff (one instance per attempt cycle).

        The cumulative budget is the cycle's own schedule sum, so the shared
        helper's per-wait cap is the monitor's ``max_backoff_s`` and the
        cumulative trim never eats into the cycle.
        """
        existing = self._backoffs.get(key)
        if existing is not None:
            return existing
        schedule = [
            min(self.base_backoff_s * (2.0**index), self.max_backoff_s)
            for index in range(self.max_attempts)
        ]
        params = RollRetryParams(
            max_attempts=self.max_attempts,
            base_delay_s=self.base_backoff_s,
            factor=2.0,
            per_wait_cap_s=self.max_backoff_s,
            total_cap_s=sum(schedule) if schedule else 0.0,
        )
        backoff = BoundedBackoff(params, clock=self._clock)
        self._backoffs[key] = backoff
        return backoff

    def _reset(self, key: str) -> None:
        """A healthy tick (or a recovery) resets the counters + cooldown."""
        cycle = self._cycle(key)
        cycle.attempts = 0
        cycle.cooldown_until = 0.0
        self._backoffs.pop(key, None)

    # ── public read-only state (the pins + the operator surface) ─────────

    def attempt_count(self, deployment_name: str = "") -> int:
        """The current cycle's attempt count (0 after a healthy tick)."""
        if not deployment_name:
            values = [cycle.attempts for cycle in self._cycles.values()]
            return max(values) if values else 0
        return self._cycle(deployment_name).attempts

    def cooldown_remaining_s(self, deployment_name: str = "") -> float:
        """How long the deployment still cools down (0 = no cooldown)."""
        now = self._clock()
        if not deployment_name:
            remaining = [cycle.cooldown_until - now for cycle in self._cycles.values()]
            return max(0.0, max(remaining)) if remaining else 0.0
        return max(0.0, self._cycle(deployment_name).cooldown_until - now)

    # ── lifecycle ─────────────────────────────────────────────────────────

    def start(self) -> Optional[asyncio.Task]:
        """Create the loop task (the kill switch is honoured HERE).

        Disabled ⇒ the loop NEVER starts: one INFO log, no audit row, and
        ``None`` is returned (the caller stores ``None`` in ``app.state``).
        """
        if not self.enabled:
            self._logger.info(
                "[Satellites] re-ensure monitor disabled by the operator kill "
                "switch (ENSEMBLE_SATELLITES_REENSURE) — the loop never starts"
            )
            return None
        if (not self.ensure_enabled) or _ensure_switch_disabled(
            os.environ.get("ENSEMBLE_SATELLITES_ENSURE")
        ):
            self._logger.info(
                "[Satellites] re-ensure monitor disabled by the operator kill "
                "switch (ENSEMBLE_SATELLITES_ENSURE) — the loop never starts"
            )
            return None
        self._task = asyncio.create_task(self.run(), name="satellite-reensure-monitor")
        return self._task

    async def stop(self) -> None:
        """Cancel the loop task (idempotent; never raises)."""
        task = self._task
        self._task = None
        if task is None or task.done():
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001 — shutdown hygiene only
            self._logger.warning("satellite re-ensure monitor stop error: %s", exc)

    async def run(self) -> None:
        """The loop: initial delay, then one tick per interval.

        Never raises out (a raising tick is logged ERROR and the loop
        continues) — except ``CancelledError`` (the shutdown cancel).
        """
        if not self.enabled:
            return
        try:
            await self._sleep_fn(self.initial_delay_s)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the loop NEVER dies
            self._logger.error(
                "satellite re-ensure initial sleep raised (the loop continues): %s: %s",
                type(exc).__name__,
                exc,
            )
        while True:
            try:
                await self.run_once()
                await self._sleep_fn(self.interval_s)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 — the loop NEVER dies
                self._logger.error(
                    "satellite re-ensure tick raised (the loop continues): %s: %s",
                    type(exc).__name__,
                    exc,
                )

    # ── the tick ──────────────────────────────────────────────────────────

    async def run_once(self) -> str:
        """ONE tick — the STAND-DOWN STREAK wrapper (2026-12-22 roll-repair).

        A lane that stands down on the SAME guard for N consecutive ticks used
        to be SILENT: no row, no attempt, no alarm. The readiness composite
        flapped degraded and the lane logged "the main is not up" over and
        over while the satellite drifted — a silent blind spot is the worst
        shape a safety net can take (the live incident: 15 stand-downs, zero
        attempts, zero alarms, a stale satellite never replaced). The streak
        turns that silence into a LOUD terminal: ONE ``reensure:exhausted``
        row + an alarm, then the bounded cooldown — after which a FRESH cycle
        starts (never a permanent blind spot, never silence).

        THE COUNTER IS "not-up ticks since the last ACT", NOT "consecutive
        not-up ticks": a HEALTHY tick also returns ``TICK_STAND_DOWN`` and
        deliberately does NOT reset the counter. A literal reset would make
        the lane silent again on the live incident shape — a composite
        flapping ready/degraded for hours alternates healthy and not-up
        ticks, and a per-healthy reset would never reach the cap.
        """
        now = self._clock()
        if self._stand_down_cooldown_until > now:
            self._logger.info(
                "satellite re-ensure stand-down: the lane is cooling down after "
                "a stand-down exhaustion (%.0fs left)",
                self._stand_down_cooldown_until - now,
            )
            return TICK_STAND_DOWN
        self._stand_down_guard = None
        outcome = await self._run_once_inner()
        if outcome != TICK_STAND_DOWN:
            self._stand_down_streak = 0
            return outcome
        # ONLY the "the main is not up" guard feeds the streak (see the guard
        # itself): the other guards are legitimate transients.
        if self._stand_down_guard != "main-not-up":
            return outcome
        self._stand_down_streak += 1
        if self._stand_down_streak < self.stand_down_exhaust_after:
            return outcome
        self._stand_down_streak = 0
        await self._stand_down_exhausted(reason="main-not-up")
        return TICK_EXHAUSTED

    async def _stand_down_exhausted(
        self,
        *,
        deployment: Any = None,
        env_name: Optional[str] = None,
        reason: str = "stand-down-streak",
        attempts: Optional[int] = None,
    ) -> None:
        """The LOUD terminal: ONE ``reensure:exhausted`` row + an alarm.

        Two callers share it: the stand-down STREAK (guard 1 — "the main is
        not up" — kept the lane down N CONSECUTIVE ticks) and the
        health-UNKNOWN budget (the occupancy read could not be answered N
        times in a row). Both are the silent shape the incident showed: no
        attempt, no row, no alarm, forever.

        ``max_attempts`` in the detail is the CALLER's budget, NOT the
        attempt ladder's: for the streak it counts CONSECUTIVE stand-downs (a
        stand-down consumes NO attempt); for the health-unknown terminal it
        counts the unreadable reads.
        """
        if deployment is None:
            try:
                env_name = env_name or await self._resolve_env_name()
                if env_name:
                    deployment = M.resolve_armed_deployment(self.manifest, env_name)
            except Exception as exc:  # noqa: BLE001 — the alarm must still fire
                self._logger.warning(
                    "satellite re-ensure: the deployment could not be resolved for "
                    "the exhaustion (%s: %s)",
                    type(exc).__name__,
                    exc,
                )
        count = int(attempts) if attempts is not None else int(self.stand_down_exhaust_after)
        detail = {
            "env": env_name,
            "deployment": getattr(deployment, "name", None),
            "max_attempts": count,
            "summary": (
                f"satellite re-ensure exhausted its bounded attempts ({count}/{count}) "
                f"by {reason} without a verified satellite"
            ),
            "suspected_cause": reason,
        }
        try:
            await self._commit_or_alarm(
                OUTCOME_REENSURE_EXHAUSTED, detail=detail, deployment=deployment
            )
        except Exception as exc:  # noqa: BLE001 — the ALARM must still fire
            self._logger.error(
                "satellite re-ensure: the stand-down exhaustion row could not be "
                "committed (%s: %s) — the alarm still fires",
                type(exc).__name__,
                exc,
            )
        self._logger.error(
            "satellite re-ensure exhausted its bounded attempts (%s/%s) by "
            "%s (deployment=%s) — cooling down %.0fs",
            count,
            count,
            reason,
            getattr(deployment, "name", None),
            self.cooldown_s,
        )
        await self._fire_alarm(OUTCOME_REENSURE_EXHAUSTED, detail)
        self._stand_down_cooldown_until = self._clock() + self.cooldown_s

    async def _run_once_inner(self) -> str:
        """ONE tick: stand down, act, recover or exhaust. Returns the shape.

        The decision is pure (no side effect) until the ACT branch, which
        writes the attempt row and awaits the ensure INLINE.
        """
        if not self.enabled:
            return TICK_DISABLED

        # ── stand-down guard 1: the main is not up ──────────────────────
        # The gate is ASYNC (see _main_up): the daemon's own gate awaits the
        # listener probe so a blocking connect can never stall the lifespan
        # loop that serves readyz on every tick.
        if not await self._main_up():
            self._logger.info(
                "satellite re-ensure stand-down: the main is not up "
                "(boot epoch unset or readiness not green)"
            )
            # The streak counts ONLY this guard (2026-12-22 roll-repair): the
            # other guards are legitimate transients (the boot ensure is in
            # flight, a mid-roll row is young, an audit read timed out, the
            # cooldown is running) and escalating them would alarm on normal
            # operation. THIS guard is the one that starved the lane for
            # hours while the main was live (the flapping readiness composite).
            self._stand_down_guard = "main-not-up"
            return TICK_STAND_DOWN

        # ── stand-down guard 2: the boot ensure is still in flight ──────
        if self._ensure_in_flight():
            self._logger.info(
                "satellite re-ensure stand-down: the boot ensure task is in flight"
            )
            return TICK_STAND_DOWN

        # ── the deployment this environment manages ──────────────────────
        env_name = await self._resolve_env_name()
        if not env_name:
            self._logger.info(
                "satellite re-ensure stand-down: the kingdom env is unresolved"
            )
            return TICK_STAND_DOWN
        try:
            deployment = M.resolve_armed_deployment(self.manifest, env_name)
        except M.ManifestError as exc:
            self._logger.info(
                "satellite re-ensure stand-down: no armed deployment for env=%s (%s)",
                env_name,
                exc,
            )
            return TICK_STAND_DOWN

        key = deployment.name
        unit_name = SU.UNIT_TEMPLATE.format(env_token=env_name)

        # ── the newest audit row for this env/deployment ─────────────────
        try:
            newest = await self._newest_row(env_name)
        except _MonitorReadTimeout:
            # X3: the audit-tail read exceeded its bound ⇒ the tick STANDS
            # DOWN (no row, no act — the monitor never acts on a guess).
            self._logger.info(
                "satellite re-ensure stand-down: the audit tail read timed out "
                "(the monitor never acts on a guess)"
            )
            return TICK_STAND_DOWN

        # ── stand-down guard 2b: deterministic refusals are STAND-DOWN ────
        # X2: determinism is decided by the row's REASON, never by the
        # outcome prefix — a `gate-error` / occupancy refusal is TRANSIENT
        # and the monitor ACTS (fail toward action, never toward blindness).
        newest_outcome = str(_get(newest, "outcome", "") or "") if newest is not None else ""
        newest_detail = _get(newest, "detail") if newest is not None else None
        if _is_deterministic_refusal(newest_outcome, newest_detail):
            self._logger.info(
                "satellite re-ensure stand-down: the newest row is a deterministic "
                "refusal (outcome=%s reason=%s) — not retried",
                newest_outcome,
                ",".join(_refusal_reason_tokens(newest_outcome, newest_detail)),
            )
            return TICK_STAND_DOWN

        # ── stand-down guard 3: the mid-roll window ─────────────────────
        if self._in_mid_roll(newest):
            self._logger.info(
                "satellite re-ensure stand-down: a mid-roll row is young "
                "(outcome=%s) — the monitor never acts mid-roll",
                getattr(newest, "outcome", None),
            )
            return TICK_STAND_DOWN

        # ── health (unit + listener + livez 200) ────────────────────────
        self._last_state = None
        verdict, unit_active = await self._health_verdict(deployment, unit_name)
        if verdict == "healthy":
            self._reset(key)
            return TICK_STAND_DOWN
        if verdict == "unknown":
            # The verdict could not be READ — the monitor never acts on a
            # guess. It DOES count (2026-12-22 roll-repair): a wedged
            # occupancy read (the 5.0s timeout) used to stand down with NO row
            # and NO attempt, so the lane could neither advance its ladder nor
            # ever alarm — the silent shape the incident showed. The attempt
            # budget now bounds it: the cap goes LOUD.
            cycle = self._cycle(key)
            now = self._clock()
            # D1 (2026-12-23 cycle 3): the cooldown is consulted INSIDE this
            # branch. The terminal below sets ``cycle.cooldown_until``, but the
            # ladder's own cooldown check sits AFTER this branch returns — so a
            # PERSISTENTLY-unknown verdict (the live incident's wedge shape)
            # re-ran the whole ladder every tick and alarmed every ~5 reads
            # (~150 s at the 30 s interval), NOT once per cooldown_s. One
            # alarm per cooldown_s, exactly like the act-ladder's terminal.
            if cycle.cooldown_until > now:
                self._logger.info(
                    "satellite re-ensure stand-down: the deployment is cooling down "
                    "(%.1fs left) and its health is still unknown",
                    cycle.cooldown_until - now,
                )
                return TICK_STAND_DOWN
            cycle.attempts += 1
            attempt = cycle.attempts
            self._logger.info(
                "satellite re-ensure stand-down: the satellite health could not "
                "be read (the monitor never acts on a guess) — counted as "
                "attempt %s/%s",
                attempt,
                self.max_attempts,
            )
            if attempt >= self.max_attempts:
                await self._stand_down_exhausted(
                    deployment=deployment,
                    env_name=env_name,
                    reason="health-unknown",
                    attempts=attempt,
                )
                # M14-T: mirror the act-ladder's terminal state — the cycle
                # cools down, the attempt counter resets and the backoff is
                # dropped, so the tick after the cooldown starts a FRESH cycle
                # (never a permanent blind spot, never a double alarm).
                cycle.cooldown_until = self._clock() + self.cooldown_s
                cycle.attempts = 0
                self._backoffs.pop(key, None)
                return TICK_EXHAUSTED
            return TICK_STAND_DOWN

        # ── the cooldown (after an exhaustion) ───────────────────────────
        cycle = self._cycle(key)
        now = self._clock()
        if cycle.cooldown_until > now:
            self._logger.info(
                "satellite re-ensure stand-down: the deployment is cooling down "
                "(%.1fs left)",
                cycle.cooldown_until - now,
            )
            return TICK_STAND_DOWN

        # ── the trigger ──────────────────────────────────────────────────
        trigger = self._trigger(deployment, newest, unit_name, verdict, unit_active)
        if trigger is None:
            return TICK_STAND_DOWN

        return await self._act(deployment, env_name, unit_name, trigger)

    # ── the decision helpers ─────────────────────────────────────────────

    async def _resolve_env_name(self) -> Optional[str]:
        """The kingdom env (explicit, else the arming gate's answer)."""
        if self.env_name:
            return self.env_name
        if self._gate_fn is None:
            return None
        try:
            gate = await _maybe_await(self._gate_fn())
        except Exception as exc:  # noqa: BLE001 — a gate hiccup stands us down
            self._logger.warning(
                "satellite re-ensure: the arming gate raised (%s: %s)",
                type(exc).__name__,
                exc,
            )
            return None
        if _get(gate, "armed", True) is False:
            reason = _get(gate, "detail")
            reasons = _get(gate, "reasons")
            if not reason and reasons:
                reason = reasons[0] if isinstance(reasons, (list, tuple)) else reasons
            self._logger.info(
                "satellite re-ensure stand-down: the arming gate is not armed "
                "(reason=%s)",
                reason,
            )
            return None
        resolved = _get(gate, "env_name")
        if resolved:
            self.env_name = str(resolved)
            self._sink.set_context(
                env_name=self.env_name,
                env_source=_get(gate, "env_source"),
                install_root=_get(gate, "install_root"),
            )
        return str(resolved) if resolved else None

    async def _newest_row(self, env_name: str) -> Any:
        """The newest audit row ATTRIBUTABLE to this env/deployment.

        Attribution rule (F2): a row counts ONLY when it names BOTH this
        deployment (``deployment_name == manifest.name``) AND this env
        (``env_name == env_name``). A row with a NULL identity
        (``deployment_name`` or ``env_name`` is ``None``) is NOT attributable
        — it is skipped, so a newer unattributable row can never shadow the
        newest attributable one (and the monitor never reads another
        deployment's terminal as its own).
        """
        if self._repo is None:
            return None
        try:
            try:
                rows = await asyncio.wait_for(
                    _maybe_await(
                        self._to_thread(
                            self._repo.list_recent, limit=self._audit_scan_limit
                        )
                    ),
                    timeout=self._read_timeout_s,
                )
            except TypeError:
                rows = await asyncio.wait_for(
                    _maybe_await(self._to_thread(self._repo.list_recent)),
                    timeout=self._read_timeout_s,
                )
        except asyncio.TimeoutError:
            # X3: a wedged read stands the tick DOWN (no row, no act) — ONE
            # WARN, never an exception out of the loop.
            self._logger.warning(
                "satellite re-ensure: the audit tail read TIMED OUT after %ss "
                "— the tick stands down (no row, no act)",
                self._read_timeout_s,
            )
            raise _MonitorReadTimeout()
        except Exception as exc:  # noqa: BLE001 — a read failure stands us down
            self._logger.warning(
                "satellite re-ensure: the audit tail read failed (%s: %s)",
                type(exc).__name__,
                exc,
            )
            return None
        self._last_rows = list(rows or ())
        for row in rows or ():
            row_env = _get(row, "env_name")
            row_deployment = _get(row, "deployment_name")
            if row_deployment is None or row_env is None:
                # A NULL identity is not attributable to this deployment.
                continue
            if str(row_deployment) != str(self.manifest.name):
                continue
            if str(row_env) != str(env_name):
                continue
            return row
        return None

    def _in_mid_roll(self, newest: Any) -> bool:
        """True iff the newest row is a mid-roll row whose roll is still OPEN.

        Preferred key (G5 linkage, AGE-INDEPENDENT): the newest row is a
        roll-progress row (``kill-pending`` / ``killed`` / ``start-pending``)
        carrying a ``roll_generation`` AND no NEWER row of the same generation
        is a roll TERMINAL (``started:ok`` / ``started:lost-race`` /
        ``start-failed:*`` / ``start-refused:*`` / ``started:exited:*`` /
        ``started:unhealthy-after-bound``). Because the progress row is the
        newest attributable one, a roll still in its kill ladder or bounded
        collision retries stays OPEN no matter how long it takes.

        The age window (``3 x post_start_wait_s``) stays as a BACKSTOP for a
        mid-roll row with NO linkage (older rows / a roll that died before
        writing its generation): only age says whether it may still be in
        flight there.
        """
        if newest is None:
            return False
        outcome = str(_get(newest, "outcome", "") or "")
        if outcome not in MID_ROLL_OUTCOMES:
            return False
        generation = _roll_generation(newest)
        if generation is None:
            # No linkage on the newest row: the age window is all we have.
            return self._young_enough(newest)
        for row in self._last_rows or ():
            if row is newest:
                break
            # Rows are newest-first: everything above `newest` is NEWER.
            if _roll_generation(row) != generation:
                continue
            if _is_roll_terminal(_get(row, "outcome")):
                return False
        return True

    def _young_enough(self, row: Any) -> bool:
        stamp = _parse_iso(_get(row, "created_at") or _get(row, "ts"))
        if stamp is None:
            # A mid-roll row with no readable stamp: treat it as young (the
            # safe direction — never act while a roll may be in flight).
            return True
        age = (self._now_fn() - stamp).total_seconds()
        if age < 0:
            age = 0.0
        return age < self.mid_roll_window_s

    async def _health_verdict(
        self, deployment: M.DeploymentRow, unit_name: str
    ) -> Tuple[str, bool]:
        """The satellite's health verdict.

        Returns ``(verdict, unit_active)``:

        * ``"healthy"``      — unit ACTIVE + live MainPID + a listener on the
                               declared port + livez **200**.
        * ``"not-serving"``  — a CONCLUSIVE negative (the unit is gone /
                               inactive / has no MainPID, or the unit answers
                               a non-200 livez, or the port has no listener).
        * ``"unknown"``      — the verdict could not be READ (a query/probe/
                               occupancy failure): the monitor stands down
                               (it never acts on a guess).
        """
        state = await self._query_state(unit_name)
        if state is None:
            return "unknown", False
        if _get(state, "error") is not None:
            return "unknown", False
        if not bool(_get(state, "found", False)):
            return "not-serving", False
        if str(_get(state, "active_state", "") or "").lower() != "active":
            return "not-serving", False
        main_pid = _get(state, "main_pid") or 0
        try:
            pid_ok = int(main_pid) > 0
        except (TypeError, ValueError):
            pid_ok = False
        if not pid_ok:
            return "not-serving", False
        unit_active = True

        occupancy = await self._occupants(deployment.bind_port)
        if occupancy is None:
            return "unknown", unit_active
        tables_state = str(_get(occupancy, "tables_state", "ok") or "ok")
        if tables_state != "ok":
            return "unknown", unit_active
        holders = tuple(_get(occupancy, "holders", ()) or ())
        if not holders:
            return "not-serving", unit_active

        probe = await self._probe(deployment)
        if probe is None:
            return "unknown", unit_active
        status_code = _get(probe, "status_code")
        try:
            code = int(status_code)
        except (TypeError, ValueError):
            return "unknown", unit_active
        if code == 200:
            return "healthy", unit_active
        # A 503-stale satellite is NOT healthy (the old release still serves
        # its stale body) — the monitor must act on it.
        return "not-serving", unit_active

    def _trigger(
        self,
        deployment: M.DeploymentRow,
        newest: Any,
        unit_name: str,
        verdict: str,
        unit_active: bool,
    ) -> Optional[str]:
        """The trigger name, or ``None`` (stand down).

        * ``unit-inactive``      — the unit is gone/inactive while the main is
          up (the literal DD9 trigger).
        * ``unverified-terminal`` — the newest row is a non-verified terminal
          (the literal DD9 trigger) — the unit may look alive but the last
          roll did not end in a verified satellite.
        * ``unit-not-serving``   — the unit is up but the satellite does not
          SERVE (a non-200 livez / no listener) and no non-verified terminal
          says why. Without this the monitor would be blind to a stale 503
          satellite that never produced a failure row.
        """
        if self._query_state_fn is None:
            # Without a state reader the monitor cannot judge the unit — it
            # stands down (never acts on a guess).
            self._logger.info(
                "satellite re-ensure stand-down: no unit-state reader wired "
                "(the monitor never acts on a guess)"
            )
            return None
        if verdict == "unknown":
            return None
        if not unit_active:
            return TRIGGER_UNIT_INACTIVE
        outcome = str(_get(newest, "outcome", "") or "") if newest is not None else ""
        if _is_non_verified_terminal(outcome):
            return TRIGGER_UNVERIFIED_TERMINAL
        return TRIGGER_UNIT_NOT_SERVING

    # ── the action ────────────────────────────────────────────────────────

    async def _commit_or_alarm(
        self,
        outcome: str,
        *,
        detail: Optional[Dict[str, Any]] = None,
        deployment: Any = None,
    ) -> bool:
        """Commit one row; a FAILED ``reensure:*`` row is alarmed, not silent.

        The evidence trail (attempt/recovered/exhausted) is the monitor's only
        record that it acted at all: a write failure that only WARNed would let
        it go quiet. Non-``reensure`` rows stay best-effort.
        """
        ok = await self._sink.commit(
            outcome, detail=detail, deployment=deployment
        )
        if not ok and str(outcome).startswith("reensure:"):
            failure_detail = {
                "outcome": outcome,
                "env": self._sink._env_name,
                "deployment": getattr(deployment, "name", None),
                "summary": (
                    f"satellite re-ensure audit row FAILED to commit ({outcome}) "
                    "— the evidence trail is incomplete"
                ),
                "suspected_cause": "audit-write-failure",
            }
            await self._fire_alarm(outcome, failure_detail)
        return ok

    async def _act(
        self,
        deployment: M.DeploymentRow,
        env_name: str,
        unit_name: str,
        trigger: str,
    ) -> str:
        """One attempt: audit, wait, ensure, then recover or back off."""
        key = deployment.name
        cycle = self._cycle(key)
        cycle.attempts += 1
        attempt = cycle.attempts
        backoff = self._backoff_for(key)
        delay = backoff.grant()
        if delay is None:
            delay = 0.0
        detail = {
            "env": env_name,
            "deployment": deployment.name,
            "trigger": trigger,
            "attempt": attempt,
            "max_attempts": self.max_attempts,
            "delay_s": round(float(delay), 3),
            "declared_port": deployment.bind_port,
            "unit_name": unit_name,
        }
        self._logger.info(
            "satellite re-ensure attempt %s/%s trigger=%s deployment=%s delay_s=%.1f",
            attempt,
            self.max_attempts,
            trigger,
            deployment.name,
            float(delay),
        )
        await self._commit_or_alarm(
            OUTCOME_REENSURE_ATTEMPT, detail=detail, deployment=deployment
        )

        # The bounded wait BEFORE this attempt (the DD8 schedule).
        if delay > 0:
            try:
                await self._sleep_fn(float(delay))
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 — a sleep failure is not fatal
                self._logger.warning(
                    "satellite re-ensure sleep failed (%s: %s)", type(exc).__name__, exc
                )
            backoff.record_wait(float(delay))

        # The ensure — awaited INLINE (never two concurrent ensures).
        outcome = ""
        detail_payload: Dict[str, Any] = {}
        try:
            result = await _maybe_await(self.ensure_fn())
            outcome = str(_get(result, "outcome", "") or "")
            result_detail = _get(result, "detail", {}) or {}
            if isinstance(result_detail, dict):
                detail_payload = dict(result_detail)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — a raising ensure is a failed attempt
            outcome = "ensure:exception"
            detail_payload = {
                "error": f"{type(exc).__name__}: {exc}",
                "raised": True,
            }
            self._logger.error(
                "satellite re-ensure: the ensure raised (%s: %s) — the loop continues",
                type(exc).__name__,
                exc,
            )

        # X2: the roll-back is REASON-based too — only a DETERMINISTIC
        # refusal (the enumerated reasons) unwinds the attempt it consumed.
        # A transient refusal (gate-error / occupancy) COUNTS (the cap must
        # eventually alarm).
        if _is_deterministic_refusal(outcome, detail_payload):
            self._logger.info(
                "satellite re-ensure stand-down: the ensure returned a deterministic "
                "refusal (outcome=%s reason=%s) — not counted as an attempt",
                outcome,
                ",".join(_refusal_reason_tokens(outcome, detail_payload)),
            )
            cycle.attempts = max(0, cycle.attempts - 1)
            return TICK_STAND_DOWN

        if outcome in RECOVERY_OUTCOMES:
            recovered_detail = dict(detail)
            recovered_detail.update(
                {
                    "ensure_outcome": outcome,
                    "ensure_detail": detail_payload,
                }
            )
            await self._commit_or_alarm(
                OUTCOME_REENSURE_RECOVERED,
                detail=recovered_detail,
                deployment=deployment,
            )
            self._logger.info(
                "satellite re-ensure recovered (ensure outcome=%s deployment=%s)",
                outcome,
                deployment.name,
            )
            self._reset(key)
            return TICK_RECOVERED

        # Failed attempt — the cap ends the cycle LOUDLY.
        if attempt >= self.max_attempts:
            exhausted_detail = dict(detail)
            exhausted_detail.update(
                {
                    "ensure_outcome": outcome,
                    "ensure_detail": detail_payload,
                    "cooldown_s": self.cooldown_s,
                    "summary": (
                        "satellite re-ensure exhausted its bounded attempts "
                        f"({attempt}/{self.max_attempts}) for env={env_name} "
                        f"deployment={deployment.name} without a verified satellite"
                    ),
                }
            )
            await self._commit_or_alarm(
                OUTCOME_REENSURE_EXHAUSTED,
                detail=exhausted_detail,
                deployment=deployment,
            )
            self._logger.error(
                "satellite re-ensure exhausted (%s/%s) deployment=%s ensure_outcome=%s "
                "— cooling down %.0fs",
                attempt,
                self.max_attempts,
                deployment.name,
                outcome,
                self.cooldown_s,
            )
            await self._fire_alarm(OUTCOME_REENSURE_EXHAUSTED, exhausted_detail)
            # Cool down, then a FRESH cycle (never a permanent blind spot).
            cycle.cooldown_until = self._clock() + self.cooldown_s
            cycle.attempts = 0
            self._backoffs.pop(key, None)
            return TICK_EXHAUSTED

        return TICK_TRIGGERED

    async def _fire_alarm(self, outcome: str, detail: Dict[str, Any]) -> None:
        """The LOUD terminal alarm (never raises)."""
        if self._alarm is None:
            self._logger.error(
                "satellite re-ensure ALARM (no alarm closure wired): %s — %s",
                outcome,
                _json(detail),
            )
            return
        try:
            # The PRODUCTION alarm shape: `make_default_alarm` returns
            # ``_alarm(outcome, detail)`` — ONE detail DICT, NOT unpacked
            # kwargs. A kwargs call raises TypeError, the except swallows it
            # and the nest-anomaly record NEVER lands (the loud terminal would
            # be silent). The monitor therefore speaks the house shape.
            await _maybe_await(self._alarm(outcome, dict(detail)))
        except Exception as exc:  # noqa: BLE001 — an alarm never breaks the loop
            self._logger.error(
                "satellite re-ensure alarm FAILED (%s: %s) — the loud terminal "
                "did not reach the anomaly service",
                type(exc).__name__,
                exc,
            )

    # ── the injected collaborators ───────────────────────────────────────

    async def _main_up(self) -> bool:
        """The main is up (the boot epoch is set AND the main is SERVING).

        The injected gate may be SYNC or ASYNC — the daemon's own gate is a
        coroutine (the listener probe must not block the lifespan loop that
        serves readyz). The await sits INSIDE the try, so a raising gate (sync
        or async) is "not up", never an exception out of the tick.

        A bare ``bool(<coroutine>)`` is ALWAYS True (C1, 2026-12-22): collapsing
        the gate without awaiting it inverted guard 1 — the lane attempted on
        EVERY tick (the inverse of the incident), the "main-not-up" flag was
        unreachable, and the stand-down streak could never advance.
        """
        if self._main_up_fn is None:
            return False
        try:
            return bool(await _maybe_await(self._main_up_fn()))
        except Exception as exc:  # noqa: BLE001 — never act on a guess
            self._logger.warning(
                "satellite re-ensure: the main-up probe raised (%s: %s)",
                type(exc).__name__,
                exc,
            )
            return False

    def _ensure_in_flight(self) -> bool:
        """True while the boot ensure task is still running."""
        if self._ensure_in_flight_fn is None:
            return False
        try:
            return bool(self._ensure_in_flight_fn())
        except Exception as exc:  # noqa: BLE001 — never act on a guess
            self._logger.warning(
                "satellite re-ensure: the ensure-in-flight probe raised (%s: %s)",
                type(exc).__name__,
                exc,
            )
            return False

    async def _query_state(self, unit_name: str) -> Any:
        if self._query_state_fn is None:
            return None
        try:
            state = await _maybe_await(self._query_state_fn(unit_name))
        except Exception as exc:  # noqa: BLE001 — a query failure is not healthy
            self._logger.warning(
                "satellite re-ensure: the unit-state query raised (%s: %s)",
                type(exc).__name__,
                exc,
            )
            return None
        self._last_state = state
        return state

    async def _occupants(self, port: int) -> Any:
        if self._occupants_fn is None:
            return None
        try:
            return await asyncio.wait_for(
                _maybe_await(
                    self._to_thread(
                        self._occupants_fn,
                        self._proc_root,
                        port=port,
                        exclude_pid=self._exclude_pid,
                    )
                ),
                timeout=self._read_timeout_s,
            )
        except asyncio.TimeoutError:
            # X3: a wedged occupancy read ⇒ the health verdict is UNKNOWN ⇒
            # the tick STANDS DOWN (no row, no act) — ONE WARN.
            self._logger.warning(
                "satellite re-ensure: the occupancy probe TIMED OUT after %ss "
                "— the tick stands down (no row, no act)",
                self._read_timeout_s,
            )
            return None
        except Exception as exc:  # noqa: BLE001 — a read failure is not healthy
            self._logger.warning(
                "satellite re-ensure: the occupancy probe raised (%s: %s)",
                type(exc).__name__,
                exc,
            )
            return None

    async def _probe(self, deployment: M.DeploymentRow) -> Any:
        if self._probe_fn is None:
            return None
        health = self.health
        try:
            return await _maybe_await(
                self._probe_fn(
                    deployment.bind_host,
                    deployment.bind_port,
                    path=health.path,
                    timeout_s=health.timeout_s,
                    attempts=1,
                    gap_s=0.0,
                )
            )
        except Exception as exc:  # noqa: BLE001 — a probe failure is not healthy
            self._logger.warning(
                "satellite re-ensure: the liveness probe raised (%s: %s)",
                type(exc).__name__,
                exc,
            )
            return None


async def _await_alarm_quietly(payload: Any) -> None:
    """Await a scheduled alarm WITHOUT letting it escape the loop (X7)."""
    try:
        await payload
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 — an alarm never breaks the loop
        logger.error(
            "satellite re-ensure monitor crash alarm raised (%s: %s)",
            type(exc).__name__,
            exc,
        )


def monitor_task_done_callback(
    task: Any,
    *,
    alarm_fn: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
    logger: Optional[logging.Logger] = None,
) -> None:
    """Best-effort done-callback for the monitor task (never raises).

    Logs ERROR and fires a best-effort alarm on unexpected termination; a
    clean cancel (shutdown) is silent.

    X7: the alarm SCHEDULING is never silent — a scheduling failure (no
    running loop, a non-awaitable alarm, a raising alarm) is logged ERROR
    (the anomaly record did NOT land; silence would hide the dead safety
    net). The loop is the RUNNING loop (``get_running_loop`` — the
    deprecated ``get_event_loop`` no longer creates one on 3.12+).
    """
    lg = logger if logger is not None else logging.getLogger("daemon.satellites")
    try:
        exc = task.exception()
    except asyncio.CancelledError:
        return
    except Exception as probe_exc:  # noqa: BLE001
        lg.warning(
            "satellite re-ensure monitor done-callback could not read the task "
            "result: %s",
            probe_exc,
        )
        return
    if exc is not None:
        lg.error(
            "[Satellites] re-ensure monitor task RAISED: %s: %s",
            type(exc).__name__,
            exc,
        )
        if alarm_fn is not None:
            try:
                loop = asyncio.get_running_loop()
                payload = alarm_fn(
                    "reensure:monitor-crashed",
                    {"error": f"{type(exc).__name__}: {exc}"},
                )
                if inspect.isawaitable(payload):
                    loop.create_task(_await_alarm_quietly(payload))
                else:
                    lg.error(
                        "[Satellites] re-ensure monitor crash alarm returned a "
                        "non-awaitable (%s) — the anomaly record did NOT land",
                        type(payload).__name__,
                    )
            except Exception as sched_exc:  # noqa: BLE001 — never silent (X7)
                lg.error(
                    "[Satellites] re-ensure monitor crash alarm SCHEDULING failed "
                    "(%s: %s) — the anomaly record did NOT land",
                    type(sched_exc).__name__,
                    sched_exc,
                )
        return
    # clean completion — nothing to do
