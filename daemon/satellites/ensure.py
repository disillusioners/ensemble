"""THE satellite ensure — one path, at kingdom-node start (plan §1, §15a, §15b).

The orchestrator that wires the Phase-1 building blocks into the Emperor's
single duty: *when the kingdom-node starts, check the satellite by HTTP; if it
is not living, terminate the port occupant (by port) and start a new one* —
plus the E13 versioning branch for a LIVING satellite on a different release.

Sequence (design §1 + §15a + §15b), every step audited (D8):

1. **platform seam** — ``arm_supported(platform)`` False ⇒ ``skipped-gate``.
2. **arming gate** (memoised identity, five legs incl. C1 physical identity)
   — not armed ⇒ ONE ``skipped-gate`` row (reasons in ``detail``); no probe,
   no signal, no unit (NC10). The operator kill switch (env
   ``ENSEMBLE_SATELLITES_ENSURE`` = a false token) lands here with reason
   ``disabled-by-operator``.
2b. **pre-cutover guard** (``check_legacy_views_unit``) — the LIVE host with a
   present/enabled LEGACY ``ensemble-views.service`` ⇒
   ``refused-predicate:legacy-views-unit-present`` (ONE audit row + loud
   alarm), before any probe/signal/start. Other self-envs are unaffected.
3. **refuse before probing** (``check_preprobe_refusals``) ⇒
   ``refused-predicate:<code>``.
4. **probe** MY port (``probe_liveness``, the six health shapes).
5. **NOT living** ⇒ the approved path:
   tri-state occupancy → (foreign / unreadable ⇒ refuse; empty ⇒ skip kill) →
   **``kill-pending`` row COMMITTED before any signal** (write fails ⇒ NO
   kill) → the ladder (SIGTERM → grace → SIGKILL → verify) → start the
   USER-bus transient unit → bounded post-start wait (probe + unit state).
6. **LIVING** ⇒ E13 versioning: resolve the listener pid, learn the release
   LOCALLY (``/proc/<pid>/exe`` + start-time corroboration), then ``same`` ⇒
   ``left-alone``; ``unestablishable`` ⇒ ``refused-version-unestablished``
   (fail safe, kill nothing); ``different`` (ANY mismatch, rollback shape
   included) ⇒ audit-before-signal → terminate → start → verify the NEW
   release answers.
7. **cancellation** ⇒ a terminal ``ensure:interrupted`` row (never leave a run
   ending on a bare ``kill-pending``).
7b. **an unexpected exception** ⇒ a terminal ``ensure:exception`` row (the
   RESERVED code for a generic body failure — ``ensure:interrupted`` is
   reserved for the CANCELLATION path above, so alert triage reads the
   outcome name correctly).

Everything is injectable (a :class:`SatelliteEnsureDeps` dataclass; keyword
overrides on :func:`satellite_ensure`) so the whole flow is unit-testable with
NO real ``/proc``, signals, sockets or systemd.

NOTHING RAISES out of the ensure body except :class:`asyncio.CancelledError`
(which is re-raised after the terminal row): this is a fire-and-forget boot
task — an unexpected error is audited + alarmed, never a daemon crash.

SIZE RATIONALE
--------------
This module legitimately sits in the 1000–3000-line band because it is ONE
boot-time action expressed end-to-end: the ``satellite_ensure`` dispatcher
(gate → refusal → probe), its two branch handlers (``_handle_not_living`` /
``_handle_living`` — the E13 versioning branch), the shared start + bounded
wait (``_start_and_wait``), the audit-row builder, the injectable dependency
bundle, and the fenced CLI. Splitting further is possible but deliberately
DEFERRED: bundling the dispatcher's locals into an ``_EnsureContext`` and
flattening ``_start_and_wait`` are recorded follow-ups, not in-lane churn —
today the whole flow reads as one path and every step is audited in order.
"""

from __future__ import annotations

import argparse
import asyncio
import inspect
import json
import logging
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field, replace
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from daemon.repositories.satellites.models import (
    OUTCOME_ENSURE_EXCEPTION,
    OUTCOME_ENSURE_INTERRUPTED,
    OUTCOME_KILLED,
    OUTCOME_KILL_PENDING,
    OUTCOME_KILL_PENDING_WRITE_FAILED,
    OUTCOME_LEFT_ALONE,
    OUTCOME_NO_OCCUPANT,
    OUTCOME_PORT_STILL_OCCUPIED,
    OUTCOME_REFUSED_FOREIGN,
    OUTCOME_REFUSED_LEGACY_VIEWS_UNIT,
    OUTCOME_REFUSED_OCCUPANT,
    OUTCOME_REFUSED_VERSION_UNESTABLISHED,
    OUTCOME_REVERIFY_FAILED,
    OUTCOME_SIGNAL_FAILED,
    OUTCOME_SKIPPED_GATE,
    OUTCOME_STARTED_LOST_RACE,
    OUTCOME_STARTED_OK,
    OUTCOME_STARTED_REPLACEMENT_UNVERIFIED,
    OUTCOME_STARTED_UNHEALTHY,
    OUTCOME_START_FAILED_UNIT_BUSY,
    OUTCOME_START_PENDING,
    OUTCOME_START_PENDING_WRITE_FAILED,
    OUTCOME_START_REFUSED_UNIT_FRAGMENT,
    OUTCOME_UNATTRIBUTABLE,
    REFUSED_PREDICATE_PREFIX,
    STARTED_EXITED_PREFIX,
    START_REFUSED_PREFIX,
    SatelliteAuditEvent,
)
from daemon.satellites import identity as ID
from daemon.satellites import manifest as M
from daemon.satellites import port_ops as PO
from daemon.satellites import probe as PR
from daemon.satellites import refusals as RF
from daemon.satellites import start_unit as SU
from daemon.satellites import version as V
from daemon.satellites.backoff import BoundedBackoff, RollRetryParams
from daemon.satellites.platform import arm_supported

logger = logging.getLogger(__name__)

__all__ = [
    "EnsureResult",
    "RollRetryParams",
    "SatelliteEnsureDeps",
    "default_deps",
    "ensure_task_done_callback",
    "make_default_alarm",
    "outcome_log_level",
    "ladder_failure_fires_alarm",
    "ladder_failure_log_level",
    "satellite_ensure",
    "main",
]

#: Outcome tail used when the run is aborted by an unexpected exception (a
#: terminal row for the same reason ``ensure:interrupted`` exists: no run may
#: end on a bare ``kill-pending``/``killed``). The audit vocabulary stays the
#: documented one — the error itself is carried in ``detail``.
#:
#: M27 (approver ruling): the generic BODY catch-all commits the RESERVED
#: ``ensure:exception`` outcome — NOT ``ensure:interrupted``, which stays
#: reserved for the CANCELLATION path (``CancelledError`` between kill and
#: start). Triage must be able to read the outcome name and know whether the
#: run was CANCELLED or RAISED.
_ERROR_PHASE_KEY = "phase"

_UNIT_ACTIVE_STATES = ("active", "activating", "reloading")
_UNIT_DEAD_STATES = ("inactive", "failed", "dead")

#: S8: upper bound on the terminal (shutdown) audit-row commit. The row rides
#: the same ``to_thread`` path as the rest of the I/O; a wedged DB write must
#: never hang the shutdown path, so the commit is wrapped in ``wait_for`` and a
#: timeout is swallowed (the row is best-effort at that point). B2 reuses the
#: same bound for EVERY informational handler commit (never a synchronous DB
#: write on the lifespan event loop that readyz shares).
_TERMINAL_COMMIT_TIMEOUT_S = 5.0

#: Reviewer item #13: the port-occupancy read is a ``/proc`` walk on the
#: injected ``to_thread`` seam — a wedged walk must never hang the ensure
#: with no trace. EVERY occupancy read is bounded by this timeout; a timeout
#: surfaces as an UNREADABLE occupancy (the same shape a failed read has),
#: so the branch refuses loudly instead of continuing on an unknown state.
_OCCUPANCY_READ_TIMEOUT_S = 5.0

#: N11 (NC8 clause b): main-lane env markers that must never leak into the
#: satellite's unit-owned child env. Presence in the kingdom env is a WARNING
#: (never a refusal): the env is assembled in-process by ``satellite-exec`` from
#: the allow-list, so a hit here is a hygiene signal, not a failure.
_MAIN_ENV_MARKER_PREFIX = "ENSEMBLE_LIVE_VIEWS_"

# ── DD1: terminal-outcome level classes ─────────────────────────────────────
# "INFO ok · WARNING refusals/left-alone · ERROR failures" (roll-silent-exit
# fix plan DD1). The emitter derives the log level from the OUTCOME so the
# mechanical sweep cannot drift a level away from its class.
_OUTCOME_INFO_EXACT = frozenset({
    OUTCOME_STARTED_OK,
    OUTCOME_START_PENDING,
    OUTCOME_SKIPPED_GATE,
    OUTCOME_NO_OCCUPANT,
})
_OUTCOME_ERROR_EXACT = frozenset({
    OUTCOME_STARTED_UNHEALTHY,
    OUTCOME_ENSURE_INTERRUPTED,
    OUTCOME_ENSURE_EXCEPTION,
    OUTCOME_SIGNAL_FAILED,
    OUTCOME_REFUSED_OCCUPANT,
    OUTCOME_REVERIFY_FAILED,
    OUTCOME_PORT_STILL_OCCUPIED,
    OUTCOME_KILL_PENDING_WRITE_FAILED,
    OUTCOME_START_FAILED_UNIT_BUSY,
})
_OUTCOME_ERROR_PREFIXES = ("start-failed:", "start-refused:", "started:exited:")


#: The ladder outcomes that MUST alarm on the COLD path (the port is still
#: held after the SIGKILL ladder ⇒ the satellite stays DOWN and UNREPLACED).
#:
#: The ROLL path uses the SAME set — the same outcome ⇒ the same alarm set
#: (approver iteration 002, blocker 2: the identical ladder outcome used to
#: alarm on the cold path and to stay QUIET on the roll path, where the
#: satellite was already SIGKILLed and NOT replaced — the WORSE case and the
#: QUIETER one) — and ADDS the down-leaving ``no-occupant`` refusal
#: (ruling 12: on the roll path the old satellite raced away mid-ladder and
#: the replacement was NEVER started ⇒ the satellite is DOWN and UNREPLACED ⇒
#: that must be loud).
_LADDER_ALARM_OUTCOMES: frozenset[str] = frozenset({OUTCOME_PORT_STILL_OCCUPIED})


def ladder_failure_fires_alarm(term_outcome: str, *, roll_path: bool) -> bool:
    """Whether a ladder failure must fire the alarm — ONE decision, both paths.

    The COLD path (the satellite was NOT running) and the ROLL path (the
    satellite WAS running and is being replaced) share this decision, so the
    same outcome can never be loud on one path and quiet on the other.

    * ``port-still-occupied`` — the port is still held after SIGKILL ⇒ the
      satellite stays DOWN ⇒ LOUD on BOTH paths.
    * ``no-occupant`` — the holder raced away between the occupancy read and
      the signal. On the COLD path nothing was killed, so the run proceeds to
      START (a benign pass-through — that path never reaches a terminal row
      for it). On the ROLL path the old satellite is GONE and the replacement
      was NEVER started ⇒ DOWN and UNREPLACED ⇒ LOUD (ruling 12).
    """
    if term_outcome == OUTCOME_NO_OCCUPANT:
        return bool(roll_path)
    return term_outcome in _LADDER_ALARM_OUTCOMES


def ladder_failure_log_level(term_outcome: str, *, roll_path: bool) -> Optional[int]:
    """The ``level=`` override for a ladder failure row (``None`` = the class).

    ``no-occupant`` is classified INFO by :func:`outcome_log_level` — that is
    the COLD path's benign pass-through semantics and it stays EXACTLY as it
    is. On the ROLL path the same outcome is a terminal down-leaving refusal
    (the satellite is DOWN and UNREPLACED), so the row is logged at ERROR via
    the emitter's ``level=`` override instead of a global class change
    (approver iteration 002, blocker 1).
    """
    if roll_path and term_outcome == OUTCOME_NO_OCCUPANT:
        return logging.ERROR
    return None


def outcome_log_level(outcome: str) -> int:
    """DD1: the ``daemon.satellites`` log level for a terminal outcome.

    INFO for the healthy/started shapes, ERROR for the failure family
    (start-failed / start-refused / exited / unhealthy / interrupted /
    exception), WARNING for everything else (refusals, ``left-alone``,
    ``started:lost-race``, informational mid-run rows). Unknown outcomes
    default to WARNING — a non-ok terminal is at least notable.
    """
    if outcome in _OUTCOME_INFO_EXACT:
        return logging.INFO
    if outcome in _OUTCOME_ERROR_EXACT:
        return logging.ERROR
    if str(outcome).startswith(_OUTCOME_ERROR_PREFIXES):
        return logging.ERROR
    return logging.WARNING


def _default_linger_probe() -> Optional[str]:
    """Best-effort ``loginctl show-user <uid> -p Linger`` — "yes"/"no"/None.

    Never raises (N8): when linger is off, a user-bus satellite dies with the
    session. The caller WARNS (never refuses). Runs in a thread (blocking
    subprocess), injectable via ``deps.linger_fn`` so tests never execute it.
    """
    try:
        completed = subprocess.run(
            ["loginctl", "show-user", str(os.getuid()), "-p", "Linger"],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
    except Exception:  # noqa: BLE001 — best-effort probe
        return None
    if completed.returncode != 0:
        return None
    for line in (completed.stdout or "").splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "Linger":
            value = value.strip().lower()
            return value if value in ("yes", "no") else None
    return None


# ───────────────────────────────────────────────────────────────────────────
# Result / deps
# ───────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class EnsureResult:
    """The ensure's terminal answer (used by the CLI and by tests)."""

    outcome: str
    armed: bool = True
    detail: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SatelliteEnsureDeps:
    """Every side-effecting collaborator of the ensure, injectable.

    The defaults wire the Phase-1 modules; tests replace individual fields
    (via :func:`dataclasses.replace` or the ``satellite_ensure`` keyword
    overrides) so no real ``/proc`` read, signal, socket or systemd call ever
    happens in a unit test.
    """

    #: The platform seam (``daemon.satellites.platform.arm_supported``).
    arm_supported_fn: Callable[[str], bool] = arm_supported
    #: The arming gate (``identity.resolve_arming_gate``-shaped: zero args).
    gate_fn: Callable[[], Any] = None  # type: ignore[assignment]
    #: Async liveness probe (``probe.probe_liveness``).
    probe_fn: Callable[..., Any] = PR.probe_liveness
    #: Sync occupancy probe (``port_ops.probe_occupants``) — run in a thread.
    occupants_fn: Callable[..., Any] = PO.probe_occupants
    #: Sync version verdict (``version.resolve_satellite_version``) — threaded.
    version_fn: Callable[..., Any] = V.resolve_satellite_version
    #: Sync kingdom release info (``version.kingdom_release_info``) — threaded.
    kingdom_info_fn: Callable[[], Any] = V.kingdom_release_info
    #: Async transient-unit start (``start_unit.systemd_run_user``).
    start_fn: Callable[..., Any] = SU.systemd_run_user
    #: Async unit-state query (``start_unit.query_unit_state``).
    query_state_fn: Callable[..., Any] = SU.query_unit_state
    #: Async best-effort ``reset-failed`` (``start_unit.reset_failed_user``).
    reset_fn: Callable[..., Any] = SU.reset_failed_user
    #: Async kill ladder (``port_ops.terminate_by_port``).
    terminate_fn: Callable[..., Any] = PO.terminate_by_port
    #: Sync classifier (``port_ops.classify_occupant``).
    classify_fn: Callable[[Any, Any], str] = PO.classify_occupant
    #: Sync pre-probe refusal predicate (``refusals.check_preprobe_refusals``).
    refusal_fn: Callable[..., Any] = RF.check_preprobe_refusals
    #: PRE-CUTOVER guard (``refusals.check_legacy_views_unit``): the LIVE ensure
    #: refuses while the LEGACY static ``ensemble-views.service`` is present
    #: (``refused-predicate:legacy-views-unit-present``) — evaluated BEFORE the
    #: port refusal predicate and before any probe/signal/start.
    legacy_check_fn: Callable[..., Any] = RF.check_legacy_views_unit
    #: Sync argv builder (``start_unit.build_systemd_run_argv``).
    execstart_builder: Callable[..., Any] = SU.build_systemd_run_argv
    #: N8: sync linger probe (``loginctl show-user <uid> -p Linger``) — threaded,
    #: returns "yes"/"no"/None. A non-"yes" answer WARNS (never refuses).
    linger_fn: Callable[[], Optional[str]] = _default_linger_probe
    #: G3 (fix round 5): uid probe for the transient-fragment path rule — the
    #: transient root is derived as ``/run/user/<uid>/systemd/transient/``
    #: (never a hardcoded uid). Injectable so tests can pin the root shape.
    uid_fn: Callable[[], int] = os.getuid
    #: Best-effort alarm (``make_default_alarm`` result). Never raises.
    alarm_fn: Callable[[str, Dict[str, Any]], Any] = None  # type: ignore[assignment]
    #: ``asyncio.to_thread`` seam (tests may make it synchronous).
    to_thread: Callable[..., Awaitable[Any]] = asyncio.to_thread


def make_default_alarm(anomaly_service: Any = None) -> Callable[[str, Dict[str, Any]], Any]:
    """The house alarm: WARN log + best-effort nest-anomaly record. Never raises.

    ``anomaly_service`` is the daemon's ``AnomalyService`` (``manager.anomaly_service``)
    when available; absent ⇒ log-only (still the honest signal).
    """

    async def _alarm(outcome: str, detail: Dict[str, Any]) -> None:
        try:
            logger.warning("satellite ensure ALARM: %s — %s", outcome, _json(detail))
        except Exception:  # pragma: no cover - logging never breaks the ensure
            pass
        if anomaly_service is None:
            return
        try:
            summary = str(detail.get("summary") or outcome)[:400]
            await anomaly_service.accept_report(
                agent_id="satellite-ensure",
                instance_id="kingdom-node",
                category="satellite-ensure",
                description=f"satellite ensure outcome {outcome}: {summary}",
                severity="major",
                suspected_cause=str(detail.get("suspected_cause") or "")[:400] or None,
            )
        except Exception as exc:  # noqa: BLE001 — an alarm is best-effort
            logger.warning("satellite ensure alarm persist failed: %s", exc)

    return _alarm


def default_deps(
    *,
    manifest: Optional[M.SatelliteManifest] = None,
    main_port: Optional[int] = None,
    platform: Optional[str] = None,
    anomaly_service: Any = None,
    gate_fn: Optional[Callable[[], Any]] = None,
) -> SatelliteEnsureDeps:
    """Wire the real Phase-1 collaborators (the production default set)."""
    platform_name = platform if platform is not None else sys.platform

    if gate_fn is None:
        def gate_fn() -> Any:  # type: ignore[misc]
            return ID.resolve_arming_gate(
                manifest, main_port=main_port, platform=platform_name
            )

    return SatelliteEnsureDeps(
        arm_supported_fn=arm_supported,
        gate_fn=gate_fn,
        probe_fn=PR.probe_liveness,
        occupants_fn=PO.probe_occupants,
        version_fn=V.resolve_satellite_version,
        kingdom_info_fn=V.kingdom_release_info,
        start_fn=SU.systemd_run_user,
        query_state_fn=SU.query_unit_state,
        reset_fn=SU.reset_failed_user,
        terminate_fn=PO.terminate_by_port,
        classify_fn=PO.classify_occupant,
        refusal_fn=RF.check_preprobe_refusals,
        legacy_check_fn=RF.check_legacy_views_unit,
        execstart_builder=SU.build_systemd_run_argv,
        linger_fn=_default_linger_probe,
        alarm_fn=make_default_alarm(anomaly_service),
    )


# ───────────────────────────────────────────────────────────────────────────
# small helpers
# ───────────────────────────────────────────────────────────────────────────
def _json(value: Any) -> str:
    try:
        return json.dumps(value, default=str, sort_keys=True)
    except Exception:  # pragma: no cover - defensive
        return json.dumps({"unserialisable": type(value).__name__})


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


def _get(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _transient_root(uid: int) -> str:
    """systemd 255 writes the WINNER's transient unit snapshot under
    ``/run/user/<uid>/systemd/transient/`` — a FragmentPath there is NOT a
    static unit file (G3, fix round 5). Derived from the (injectable) uid."""
    return f"/run/user/{uid}/systemd/transient/"


def _first_snapshot(occupancy: Any) -> Optional[Any]:
    holders = tuple(_get(occupancy, "holders", ()) or ())
    if not holders:
        return None
    try:
        return sorted(holders, key=lambda h: int(_get(h, "pid", 0) or 0))[0]
    except Exception:  # pragma: no cover - defensive
        return holders[0]


@dataclass(frozen=True)
class _OccupancyTimeout:
    """The occupancy read did not answer within the bound (reviewer item #13).

    Carries the SAME shape a failed occupancy read has, so every call site
    treats a timeout exactly like an unreadable occupancy: the not-living and
    the living branch REFUSE (loudly, with the alarm), the peer check
    declines to call a collider a VERIFIED peer, and the E13 re-verify
    reports UNVERIFIED. Never a silent success.
    """

    tables_state: str = "unreadable"
    holders: Tuple[Any, ...] = ()
    holders_unresolvable: bool = True
    inodes: frozenset = frozenset()
    unresolved_inodes: frozenset = frozenset()
    detail: str = field(
        default_factory=lambda: (
            f"occupancy read timed out after {_OCCUPANCY_READ_TIMEOUT_S}s"
        )
    )


async def _bounded_occupancy_read(
    deps: SatelliteEnsureDeps,
    proc_root: str,
    port: int,
    exclude_pid: int,
) -> Any:
    """Read the port occupancy with an EXPLICIT bound (reviewer item #13).

    The read rides the injected ``to_thread`` seam; a wedged ``/proc`` walk
    must never hang the ensure with no trace. On timeout the caller gets an
    UNREADABLE occupancy (:class:`_OccupancyTimeout`) — the same shape a
    failed read has — so the branch refuses loudly / declines to call a peer
    verified instead of continuing on an unknown state.
    """
    call = deps.to_thread(
        deps.occupants_fn, proc_root, port=port, exclude_pid=exclude_pid
    )
    try:
        return await asyncio.wait_for(
            _maybe_await(call), timeout=_OCCUPANCY_READ_TIMEOUT_S
        )
    except asyncio.TimeoutError:
        logger.warning(
            "satellite ensure: occupancy read TIMED OUT after %ss (port=%s)",
            _OCCUPANCY_READ_TIMEOUT_S,
            port,
        )
        return _OccupancyTimeout()


def _execstart_from_manifest(
    manifest: M.SatelliteManifest, release_dir: Optional[str]
) -> Tuple[str, ...]:
    """Materialise the manifest ``command`` (``{release}`` → the release dir)."""
    parts = []
    for token in manifest.command:
        if "{release}" in token:
            if not release_dir:
                raise M.ManifestError(
                    "manifest command needs {release} but the gate resolved no release dir"
                )
            token = token.replace("{release}", release_dir)
        parts.append(token)
    return tuple(parts)


class _Auditor:
    """Builds + commits the ensure's audit rows (common fields carried).

    ``commit`` stays the SYNC writer for non-loop callers/tests; the ensure's
    async handlers use :meth:`commit_async`, which rides the injected bounded
    ``to_thread`` seam — no synchronous DB write ever happens on the lifespan
    event loop (that loop also serves readyz; B2).

    ``main_env_markers`` (N11/NC8 clause b): the first row this auditor writes
    carries the names of any ``ENSEMBLE_LIVE_VIEWS_*`` keys seen in the kingdom
    env (names only — never values). Later rows do not repeat it.
    """

    def __init__(
        self,
        repo: Any,
        *,
        manifest: M.SatelliteManifest,
        env_name: Optional[str],
        env_source: Optional[str],
        install_root: Optional[str],
        main_env_markers: Optional[Sequence[str]] = None,
    ) -> None:
        self.repo = repo
        self.manifest = manifest
        self.env_name = env_name
        self.env_source = env_source
        self.install_root = install_root
        self._main_env_markers = list(main_env_markers or ())
        self._first_row_built = False

    def build(
        self,
        outcome: str,
        *,
        deployment: Optional[M.DeploymentRow] = None,
        declared_port: Optional[int] = None,
        probe_outcome: Optional[str] = None,
        snapshot: Optional[Any] = None,
        detail: Optional[Dict[str, Any]] = None,
    ) -> SatelliteAuditEvent:
        row_detail: Dict[str, Any] = dict(detail or {})
        if self._main_env_markers and not self._first_row_built:
            row_detail.setdefault("main_env_markers", list(self._main_env_markers))
        self._first_row_built = True
        kwargs: Dict[str, Any] = dict(
            # M16: v1 has ONE action verb — `ensure`. The action a row describes
            # is carried by `outcome`; the verb column is always "ensure" here
            # (the kill/start/probe vocabulary is not a produced dimension).
            verb="ensure",
            outcome=outcome,
            # The SATELLITE name (e.g. "views") — the deployment identity is
            # the env_name column (live / dev-fenced-rig) + declared_port.
            deployment_name=self.manifest.name,
            declared_port=(
                int(declared_port)
                if declared_port is not None
                else (deployment.bind_port if deployment is not None else None)
            ),
            env_name=self.env_name,
            env_source=self.env_source,
            install_root=self.install_root,
            probe_outcome=probe_outcome,
            detail=_json(row_detail),
        )
        if snapshot is not None:
            kwargs.update(
                occupant_pid=_get(snapshot, "pid"),
                occupant_starttime=_get(snapshot, "starttime"),
                occupant_exe=_get(snapshot, "exe"),
                occupant_argv0=_get(snapshot, "argv0"),
                occupant_cmdline_sha256=_get(snapshot, "cmdline_sha256"),
                occupant_cwd=_get(snapshot, "cwd"),
                occupant_attribution=_get(snapshot, "attribution_raw"),
                occupant_cgroup_leaf=_get(snapshot, "cgroup_leaf"),
            )
        return SatelliteAuditEvent(**kwargs)

    def commit(
        self,
        outcome: str,
        **kwargs: Any,
    ) -> bool:
        """Commit an informational row — never raises (WARN on failure)."""
        row = self.build(outcome, **kwargs)
        try:
            self.repo.commit(row)
            return True
        except Exception as exc:  # noqa: BLE001 — audit best-effort off the write-ahead
            logger.warning(
                "satellite ensure audit commit failed (outcome=%s): %s", outcome, exc
            )
            return False

    async def commit_async(
        self,
        outcome: str,
        *,
        to_thread: Callable[..., Any],
        timeout_s: float = _TERMINAL_COMMIT_TIMEOUT_S,
        **kwargs: Any,
    ) -> bool:
        """Commit an informational row OFF the event loop (B2/W5).

        The blocking DB write rides the injected ``to_thread`` seam, bounded by
        ``wait_for`` so a wedged DB can never hang the loop. Never raises on a
        commit failure or timeout (WARN + ``False``); a genuine task
        CANCELLATION still propagates (``CancelledError`` is not swallowed).
        A synchronous ``to_thread`` double is tolerated (``_maybe_await``).
        """
        row = self.build(outcome, **kwargs)
        try:
            call = to_thread(self.repo.commit, row)
            await asyncio.wait_for(_maybe_await(call), timeout=timeout_s)
            return True
        except asyncio.TimeoutError:
            logger.warning(
                "satellite ensure audit commit TIMED OUT after %ss (outcome=%s)",
                timeout_s,
                outcome,
            )
            return False
        except Exception as exc:  # noqa: BLE001 — informational rows are best-effort
            logger.warning(
                "satellite ensure audit commit failed (outcome=%s): %s", outcome, exc
            )
            return False

    async def finish(
        self,
        outcome: str,
        *,
        to_thread: Callable[..., Any],
        deployment: Optional[M.DeploymentRow] = None,
        probe_outcome: Optional[str] = None,
        snapshot: Optional[Any] = None,
        detail: Optional[Dict[str, Any]] = None,
        level: Optional[int] = None,
        alarm: Optional[Callable[..., Awaitable[None]]] = None,
        fire_alarm: bool = False,
    ) -> None:
        """DD1 — the ONE terminal emitter: ``daemon.satellites`` log + audit row.

        Every terminal return of :func:`satellite_ensure` /
        :func:`_handle_living` / :func:`_handle_not_living` /
        :func:`_start_and_wait` routes through this method — the audit row the
        old branches committed inline is committed HERE, and the outcome log
        line (level by class via :func:`outcome_log_level`, override with
        ``level``) is emitted here too, so no exit can land one without the
        other. ``fire_alarm=True`` additionally fires the caller's ``alarm``
        closure (kwargs-form) with the same detail — the emitter never decides
        alarm-worthiness itself; the branch does, mechanically, at the call
        site. Commit failures are best-effort (never raise) exactly like
        :meth:`commit_async`.
        """
        resolved_level = level if level is not None else outcome_log_level(outcome)
        payload = dict(detail or {})
        try:
            logger.log(
                resolved_level,
                "satellite ensure outcome=%s detail=%s",
                outcome,
                _json(payload),
            )
        except Exception:  # pragma: no cover — logging never breaks the ensure
            pass
        await self.commit_async(
            outcome,
            to_thread=to_thread,
            deployment=deployment,
            probe_outcome=probe_outcome,
            snapshot=snapshot,
            detail=payload,
        )
        if fire_alarm and alarm is not None:
            try:
                await alarm(outcome, **payload)
            except Exception as exc:  # noqa: BLE001 — an alarm never breaks the ensure
                logger.warning("satellite ensure alarm_fn failed: %s", exc)


# ───────────────────────────────────────────────────────────────────────────
# The ensure
# ───────────────────────────────────────────────────────────────────────────
async def satellite_ensure(
    *,
    repo: Any,
    manifest: M.SatelliteManifest,
    env_name: Optional[str] = None,
    main_port: Optional[int] = None,
    install_dir: Optional[str] = None,
    execstart: Optional[Sequence[str]] = None,
    env_token: Optional[str] = None,
    platform: Optional[str] = None,
    proc_root: str = "/proc",
    metrics_env_value: Optional[str] = None,
    main_port_raw: Any = None,
    exclude_pid: Optional[int] = None,
    grace_s: float = 10.0,
    verify_s: float = 5.0,
    post_start_wait_s: Optional[float] = None,
    poll_interval_s: Optional[float] = None,
    roll_retry: Optional[RollRetryParams] = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    anomaly_service: Any = None,
    deps: Optional[SatelliteEnsureDeps] = None,
    **dep_overrides: Any,
) -> EnsureResult:
    """Run the ONE ensure path once. Never raises (except ``CancelledError``).

    Args:
        repo: The ``SatelliteAuditRepository`` (or a recording fake).
        manifest: The satellite manifest (``load_manifest`` in production,
            ``fenced_rig_manifest`` in the rig/tests).
        env_name: The kingdom-node identity; ``None`` ⇒ taken from the gate
            (the gate resolves + memoises it — the only production source).
        main_port: ``config.daemon.port`` (the refusal predicate's own-listener
            leg).
        install_dir: The kingdom-node's own install root — used for occupant
            classification AND the unit's ``WorkingDirectory``. ``None`` ⇒
            the gate's ``install_root``.
        execstart: The unit's argv; ``None`` ⇒ materialised from
            ``manifest.command`` + the gate's release dir.
        env_token: The ``@<token>`` unit suffix; ``None`` ⇒ ``env_name``.
        platform: The platform seam input (default ``sys.platform``).
        proc_root: Injected into every ``/proc`` read (tests).
        metrics_env_value / main_port_raw: Boot-smoke hardening inputs for the
            refusal predicate.
        exclude_pid: pid excluded from occupancy (default: our own).
        grace_s / verify_s: The kill ladder bounds (D5).
        post_start_wait_s / poll_interval_s: The bounded post-start wait (D6);
            default from ``manifest.health``.
        roll_retry: DD3/DD8 knob bundle for the in-roll collision retry;
            ``None`` ⇒ :class:`RollRetryParams` plan defaults.
        clock / sleep: Injectable timers (bounded-wait determinism in tests).
        anomaly_service: The house ``AnomalyService`` for the default alarm.
        deps / **dep_overrides: The dependency bundle (+ per-field overrides).
    """
    platform_name = platform if platform is not None else sys.platform
    health = manifest.health
    wait_s = float(post_start_wait_s if post_start_wait_s is not None else health.post_start_wait_s)
    interval_s = float(
        poll_interval_s if poll_interval_s is not None else health.poll_interval_s
    )
    exclude = exclude_pid if exclude_pid is not None else os.getpid()
    # DD3/DD8: the in-roll retry knob bundle — ``None`` ⇒ the plan defaults
    # (config.services.satellites_roll_retry_* is wired by the api call site).
    retry_params = roll_retry if roll_retry is not None else RollRetryParams()

    if deps is None:
        deps = default_deps(
            manifest=manifest,
            main_port=main_port,
            platform=platform_name,
            anomaly_service=anomaly_service,
        )
    if dep_overrides:
        deps = replace(deps, **dep_overrides)

    started_at = clock()
    phase = "start"
    gate: Any = None
    deployment: Optional[M.DeploymentRow] = None
    # N11 (NC8 clause b): main-lane env markers present in the kingdom env are a
    # hygiene WARNING (never a refusal — `satellite-exec` builds the child env
    # in-process from the allow-list). The NAMES ride the FIRST audit row only.
    main_env_markers = sorted(
        name for name in os.environ if name.startswith(_MAIN_ENV_MARKER_PREFIX)
    )
    if main_env_markers:
        logger.warning(
            "satellite ensure: main-lane env markers present in the kingdom env "
            "(NC8 hygiene — no values ever ride the unit): %s",
            main_env_markers,
        )
    auditor = _Auditor(
        repo,
        manifest=manifest,
        env_name=env_name,
        env_source=None,
        install_root=install_dir,
        main_env_markers=main_env_markers,
    )

    async def alarm(outcome: str, **detail: Any) -> None:
        try:
            await _maybe_await(deps.alarm_fn(outcome, detail))
        except Exception as exc:  # noqa: BLE001 — an alarm never breaks the ensure
            logger.warning("satellite ensure alarm_fn failed: %s", exc)

    try:
        # ── 1. platform seam ─────────────────────────────────────────────
        phase = "platform"
        if not deps.arm_supported_fn(platform_name):
            detail = {"platform": platform_name, "reason": "platform-unsupported"}
            await auditor.finish(
                OUTCOME_SKIPPED_GATE, to_thread=deps.to_thread, detail=detail
            )
            return EnsureResult(OUTCOME_SKIPPED_GATE, armed=False, detail=detail)

        # ── 2. arming gate (memoised identity) ───────────────────────────
        phase = "gate"
        try:
            gate = await _maybe_await(deps.gate_fn())
        except Exception as exc:  # noqa: BLE001 — fail closed, never a crash
            # X22: a gate that ERRORED is not an operator choice ⇒ the row
            # ALARMS (ERROR). The operator's own choice
            # (`disabled-by-operator`), the platform seam and the not-armed
            # shapes stay INFO with NO alarm.
            detail = {
                "error": f"gate raised: {type(exc).__name__}: {exc}",
                "reason": "gate-error",
                "summary": (
                    "the arming gate RAISED — the ensure cannot decide "
                    "(the re-ensure monitor must act)"
                ),
                "suspected_cause": "arming-gate-raised",
            }
            await auditor.finish(
                OUTCOME_SKIPPED_GATE,
                to_thread=deps.to_thread,
                detail=detail,
                level=logging.ERROR,
                alarm=alarm,
                fire_alarm=True,
            )
            return EnsureResult(OUTCOME_SKIPPED_GATE, armed=False, detail=detail)

        if not bool(_get(gate, "armed", False)):
            reasons = list(_get(gate, "reasons", ()) or ())
            detail = {
                "reasons": reasons,
                "gate_detail": _get(gate, "detail", ""),
                "env_name": _get(gate, "env_name"),
                "env_source": _get(gate, "env_source"),
            }
            auditor.env_name = env_name or _get(gate, "env_name")
            auditor.env_source = _get(gate, "env_source")
            auditor.install_root = install_dir or _get(gate, "install_root")
            await auditor.finish(
                OUTCOME_SKIPPED_GATE, to_thread=deps.to_thread, detail=detail
            )
            # NC10: no probe, no signal, no unit.
            return EnsureResult(OUTCOME_SKIPPED_GATE, armed=False, detail=detail)

        # ── identity / install root / execstart from the gate ────────────
        resolved_env = env_name or _get(gate, "env_name")
        release_dir = _get(gate, "release_dir")
        resolved_install = install_dir or _get(gate, "install_root")
        token = env_token or resolved_env
        auditor.env_name = resolved_env
        auditor.env_source = _get(gate, "env_source")
        auditor.install_root = resolved_install
        if not resolved_env or not token:
            detail = {"reason": "env-unresolved-after-gate"}
            await auditor.finish(
                OUTCOME_SKIPPED_GATE, to_thread=deps.to_thread, detail=detail
            )
            return EnsureResult(OUTCOME_SKIPPED_GATE, armed=False, detail=detail)
        if not resolved_install:
            detail = {"reason": "install-root-unresolved-after-gate"}
            await auditor.finish(
                OUTCOME_SKIPPED_GATE, to_thread=deps.to_thread, detail=detail
            )
            return EnsureResult(OUTCOME_SKIPPED_GATE, armed=False, detail=detail)

        phase = "manifest"
        try:
            deployment = M.resolve_armed_deployment(manifest, resolved_env)
        except M.ManifestError as exc:
            detail = {"reason": str(exc)}
            await auditor.finish(
                OUTCOME_SKIPPED_GATE, to_thread=deps.to_thread, detail=detail
            )
            return EnsureResult(OUTCOME_SKIPPED_GATE, armed=False, detail=detail)

        if execstart is None:
            execstart = _execstart_from_manifest(manifest, release_dir)
        else:
            execstart = tuple(execstart)
        unit_name = SU.UNIT_TEMPLATE.format(env_token=token)

        # ── 2b. PRE-CUTOVER GUARD — legacy views unit ────────────────────
        # A present/enabled LEGACY ``ensemble-views.service`` on the LIVE host
        # is restarted by the next main start via Wants and races the transient
        # satellite on the shared port. Refuse BEFORE any probe, signal or
        # start: ONE audit row + a LOUD alarm. Live-only scoping lives inside
        # the predicate (the fenced rig must keep producing ``started:ok``).
        phase = "legacy-views-unit"
        legacy = await _maybe_await(deps.legacy_check_fn(self_env=resolved_env))
        if bool(_get(legacy, "refused", False)):
            code = _get(legacy, "code") or OUTCOME_REFUSED_LEGACY_VIEWS_UNIT
            detail = {
                "refusal_detail": _get(legacy, "detail", ""),
                "summary": "legacy ensemble-views.service present — pre-cutover refusal",
            }
            await auditor.finish(
                code,
                to_thread=deps.to_thread,
                deployment=deployment,
                detail=detail,
                alarm=alarm,
                fire_alarm=True,
            )
            return EnsureResult(code, detail=detail)

        # ── 3. refuse BEFORE probing (E12) ───────────────────────────────
        phase = "refusals"
        refusal = await _maybe_await(
            deps.refusal_fn(
                deployment=deployment,
                manifest=manifest,
                own_main_port=main_port,
                metrics_env_value=metrics_env_value,
                main_port_raw=main_port_raw,
            )
        )
        if bool(_get(refusal, "refused", False)):
            # The refusal module answered "refused" but carried NO code ⇒ the
            # DECLARED unclassified tail (`refused-predicate:unknown`). The
            # outcome string is unchanged (vocabulary stability); the tail is
            # part of the CLOSED vocabulary in refusals.py and is classified
            # TRANSIENT by the monitor (a "no code returned" condition is not
            # a static fact — fail toward action).
            code = _get(refusal, "code") or (
                f"{REFUSED_PREDICATE_PREFIX}{RF.UNCLASSIFIED_PREDICATE}"
            )
            detail = {"refusal_detail": _get(refusal, "detail", "")}
            await auditor.finish(
                code, to_thread=deps.to_thread, deployment=deployment, detail=detail
            )
            return EnsureResult(code, detail=detail)

        # ── 4. probe MY port ─────────────────────────────────────────────
        phase = "probe"
        probe_result = await _maybe_await(
            deps.probe_fn(
                deployment.bind_host,
                deployment.bind_port,
                path=health.path,
                timeout_s=health.timeout_s,
                attempts=health.attempts,
                gap_s=health.gap_s,
            )
        )
        living = bool(_get(probe_result, "living", False))
        probe_detail = str(_get(probe_result, "detail", ""))

        # ── 6. LIVING ⇒ E13 versioning ───────────────────────────────────
        if living:
            # The phase is set BEFORE the dispatch so an exception raised
            # INSIDE `_handle_living` (occupancy read, version resolution, the
            # replace tail) reports `phase="living"` in its terminal row
            # instead of inheriting the preceding "probe".
            phase = "living"
            return await _handle_living(
                auditor=auditor,
                deps=deps,
                manifest=manifest,
                deployment=deployment,
                env_token=token,
                unit_name=unit_name,
                execstart=execstart,
                install_dir=resolved_install,
                proc_root=proc_root,
                exclude_pid=exclude,
                grace_s=grace_s,
                verify_s=verify_s,
                wait_s=wait_s,
                interval_s=interval_s,
                clock=clock,
                sleep=sleep,
                health=health,
                probe_detail=probe_detail,
                started_at=started_at,
                alarm=alarm,
                roll_retry=retry_params,
            )

        # ── 5. NOT living ⇒ the approved path (extracted handler) ────────
        # The not-living branch (occupancy → classify → kill-pending → ladder
        # → start) lives in ``_handle_not_living``, mirroring ``_handle_living``
        # so the two branches share one dependency-passing shape and this
        # function stays the gate/refusal/probe dispatcher.
        phase = "not-living"
        return await _handle_not_living(
            auditor=auditor,
            deps=deps,
            manifest=manifest,
            deployment=deployment,
            env_token=token,
            unit_name=unit_name,
            execstart=execstart,
            install_dir=resolved_install,
            proc_root=proc_root,
            exclude_pid=exclude,
            grace_s=grace_s,
            verify_s=verify_s,
            wait_s=wait_s,
            interval_s=interval_s,
            clock=clock,
            sleep=sleep,
            health=health,
            probe_detail=probe_detail,
            started_at=started_at,
            alarm=alarm,
            roll_retry=retry_params,
        )

    except asyncio.CancelledError:
        # ── 7. cancellation: a terminal row — no run ends on bare kill-pending
        # S8: the terminal-row commit rides the same ``to_thread`` path as the
        # rest of the ensure I/O, BOUNDED by a ``wait_for`` so a wedged DB
        # write can never hang shutdown (best effort — a timeout is swallowed).
        # DD1: the exit is LOGGED here (WARNING) — the api.py done-callback
        # logs the boundary side; the row carries the phase.
        logger.warning(
            "satellite ensure CANCELLED at phase=%s — terminal ensure:interrupted row",
            phase,
        )
        try:
            await asyncio.wait_for(
                deps.to_thread(
                    auditor.commit,
                    OUTCOME_ENSURE_INTERRUPTED,
                    deployment=deployment,
                    detail={_ERROR_PHASE_KEY: phase, "reason": "cancelled"},
                ),
                timeout=_TERMINAL_COMMIT_TIMEOUT_S,
            )
        except (asyncio.TimeoutError, asyncio.CancelledError):
            pass
        except Exception:  # noqa: BLE001 — best effort during cancellation
            pass
        raise
    except Exception as exc:  # noqa: BLE001 — fire-and-forget: audit + alarm, never crash
        detail = {
            _ERROR_PHASE_KEY: phase,
            "error": f"{type(exc).__name__}: {exc}",
            "suspected_cause": "unexpected-error",
        }
        # M27 (approver ruling): the generic BODY catch-all commits the
        # RESERVED ``ensure:exception`` code — NOT ``ensure:interrupted``
        # (that name is reserved for the CANCELLATION path above: a
        # ``CancelledError`` between kill and start). Alert triage must be
        # able to read the outcome name and know whether the run was
        # CANCELLED or RAISED.
        # DD1: the catch-all routes through the emitter (log + row), then the
        # alarm — an unexpected error is never silent.
        await auditor.finish(
            OUTCOME_ENSURE_EXCEPTION,
            to_thread=deps.to_thread,
            deployment=deployment,
            detail=detail,
            alarm=alarm,
            fire_alarm=True,
        )
        return EnsureResult(OUTCOME_ENSURE_EXCEPTION, detail=detail)


# ───────────────────────────────────────────────────────────────────────────
# The NOT-living branch (occupancy → kill-pending → ladder → start)
# ───────────────────────────────────────────────────────────────────────────
async def _commit_kill_pending_or_fail(
    *,
    auditor: _Auditor,
    deps: SatelliteEnsureDeps,
    deployment: M.DeploymentRow,
    probe_outcome: str,
    snapshot: Any,
    pending_detail: Dict[str, Any],
    fail_extra: Optional[Dict[str, Any]] = None,
    alarm: Callable[..., Awaitable[None]],
) -> Tuple[Optional[EnsureResult], Optional[str]]:
    """Commit the write-ahead ``kill-pending`` row; on failure audit + alarm + return.

    THE audit-before-signal primitive (plan §3): if the row cannot be COMMITTED
    — the commit RAISES, TIMES OUT, or returns anything other than the single
    row it must write (``1``) — NO signal may follow: return a terminal
    :class:`EnsureResult`. On success return ``None`` and the caller proceeds to
    the ladder. Both kill tails (not-living occupancy, E13 version-mismatch
    replace) funnel through here so the failure shape (terminal row outcome +
    alarm + detail) cannot drift apart.

    B2: the blocking write rides the injected bounded ``to_thread`` seam and is
    AWAITED — the ladder cannot start until the commit resolves.

    DD5: on success the SECOND tuple element carries the committed row's id —
    the ``roll_generation`` the start tail links its ``start-pending`` and
    terminal rows with (``None`` on the failure path).
    """
    try:
        pending_row = auditor.build(
            OUTCOME_KILL_PENDING,
            deployment=deployment,
            probe_outcome=probe_outcome,
            snapshot=snapshot,
            detail=pending_detail,
        )
        # W7 (DD5 linkage): the row's OWN id is the roll generation, stamped
        # into its OWN detail BEFORE the insert. The start-pending and
        # terminal rows already link to this id; without it the monitor's
        # open-roll detection falls back to the age window for a kill-pending
        # newest row and can act MID-roll once the kill ladder outlives
        # 3 x post_start_wait_s. The stamp is part of the same committed row
        # (the write-ahead contract is untouched: no kill without the row).
        try:
            stamped_detail: Dict[str, Any] = dict(json.loads(pending_row.detail or "{}"))
        except Exception:  # noqa: BLE001 — an unreadable detail is rebuilt, never fatal
            stamped_detail = dict(pending_detail or {})
        stamped_detail["roll_generation"] = str(pending_row.id)
        pending_row.detail = _json(stamped_detail)
        # Defense in depth (M24): the primitive returns the rows written (``1``
        # on success, see ``SatelliteAuditRepository.commit``). A NON-``1``
        # return means the write-ahead row did NOT land, so — exactly like a
        # raised commit — NO signal may follow. Treated as failure below.
        call = deps.to_thread(auditor.repo.commit_kill_pending, pending_row)
        committed = await asyncio.wait_for(
            _maybe_await(call), timeout=_TERMINAL_COMMIT_TIMEOUT_S
        )
        if committed != 1:
            raise RuntimeError(
                f"kill-pending commit returned {committed!r} (expected 1)"
            )
    except Exception as exc:  # noqa: BLE001 — DB failure/timeout ⇒ NO SIGNAL
        detail: Dict[str, Any] = {
            "error": f"kill-pending commit failed: {exc}",
            "suspected_cause": "audit-write-failed",
            **(fail_extra or {}),
        }
        # N3: the terminal row's OUTCOME names the failure itself (the constant
        # exists in models.py) — never a generic ``ensure:exception`` (the
        # body's own catch-all code) nor ``ensure:interrupted`` (the
        # cancellation code).
        await auditor.finish(
            OUTCOME_KILL_PENDING_WRITE_FAILED,
            to_thread=deps.to_thread,
            deployment=deployment,
            probe_outcome=probe_outcome,
            snapshot=snapshot,
            detail=detail,
            alarm=alarm,
            fire_alarm=True,
        )
        return EnsureResult(OUTCOME_KILL_PENDING_WRITE_FAILED, detail=detail), None
    return None, str(getattr(pending_row, "id", "") or "")


async def _handle_not_living(
    *,
    auditor: _Auditor,
    deps: SatelliteEnsureDeps,
    manifest: M.SatelliteManifest,
    deployment: M.DeploymentRow,
    env_token: str,
    unit_name: str,
    execstart: Sequence[str],
    install_dir: str,
    proc_root: str,
    exclude_pid: int,
    grace_s: float,
    verify_s: float,
    wait_s: float,
    interval_s: float,
    clock: Callable[[], float],
    sleep: Callable[[float], Awaitable[Any]],
    health: M.HealthParams,
    probe_detail: str,
    started_at: float,
    alarm: Callable[..., Awaitable[None]],
    roll_retry: RollRetryParams = RollRetryParams(),
) -> EnsureResult:
    """A NOT-living satellite: tri-state occupancy → kill-pending → ladder → start.

    Mirrors :func:`_handle_living` (same dependency-passing shape). The
    write-ahead ``kill-pending`` row rides :func:`_commit_kill_pending_or_fail`;
    the start + bounded wait ride :func:`_start_and_wait`.
    """
    declared_port = deployment.bind_port

    # ── occupancy (tri-state) ────────────────────────────────────────────
    occupancy = await _bounded_occupancy_read(
        deps, proc_root, declared_port, exclude_pid
    )
    tables_state = str(_get(occupancy, "tables_state", "ok"))
    if tables_state != "ok":
        code = f"{REFUSED_PREDICATE_PREFIX}occupant-tables-unreadable"
        detail = {"occupancy_detail": str(_get(occupancy, "detail", ""))}
        await auditor.finish(
            code,
            to_thread=deps.to_thread,
            deployment=deployment,
            probe_outcome=probe_detail,
            detail=detail,
            alarm=alarm,
            fire_alarm=True,
        )
        return EnsureResult(code, detail=detail)
    # W1: "ANY LISTEN inode without a resolved holder" is the refusal signal.
    # `holders_unresolvable` is the pre-B boolean; `unresolved_inodes` is the
    # field B appends. Reading BOTH via `_get` (defaults) keeps this correct
    # before AND after port_ops lands the change, so a MIXED resolution (one
    # inode resolved, one not) refuses instead of naively subtracting the
    # resolved inodes and starting into a half-occupied port.
    unresolved_inodes = _get(occupancy, "unresolved_inodes", frozenset()) or frozenset()
    if bool(_get(occupancy, "holders_unresolvable", False)) or unresolved_inodes:
        code = f"{REFUSED_PREDICATE_PREFIX}occupant-unresolvable"
        detail = {"occupancy_detail": str(_get(occupancy, "detail", ""))}
        if unresolved_inodes:
            detail["unresolved_inodes"] = sorted(str(i) for i in unresolved_inodes)
        await auditor.finish(
            code,
            to_thread=deps.to_thread,
            deployment=deployment,
            probe_outcome=probe_detail,
            detail=detail,
            alarm=alarm,
            fire_alarm=True,
        )
        return EnsureResult(code, detail=detail)

    # ── classify every holder ────────────────────────────────────────────
    holders = tuple(_get(occupancy, "holders", ()) or ())
    classifications: list[dict[str, Any]] = []
    for holder in holders:
        klasse = deps.classify_fn(holder, install_dir)
        classifications.append({"pid": _get(holder, "pid"), "class": klasse})
    if any(item["class"] == "foreign" for item in classifications):
        detail = {"classifications": classifications}
        await auditor.finish(
            OUTCOME_REFUSED_FOREIGN,
            to_thread=deps.to_thread,
            deployment=deployment,
            probe_outcome=probe_detail,
            snapshot=_first_snapshot(occupancy),
            detail=detail,
        )
        return EnsureResult(OUTCOME_REFUSED_FOREIGN, detail=detail)

    inodes = tuple(_get(occupancy, "inodes", ()) or ())
    need_kill = bool(inodes) or bool(holders)
    kill_pending_id: Optional[str] = None
    occupant_snapshot = _first_snapshot(occupancy)

    if need_kill:
        # E8(d): an unattributable occupant is killable — name it first.
        if any(item["class"] == "unattributable" for item in classifications):
            await auditor.commit_async(
                OUTCOME_UNATTRIBUTABLE,
                to_thread=deps.to_thread,
                deployment=deployment,
                probe_outcome=probe_detail,
                snapshot=occupant_snapshot,
                detail={"classifications": classifications},
            )

        # ── audit BEFORE signal (write-ahead; failure ⇒ NO kill) ─────────
        fail, kill_pending_id = await _commit_kill_pending_or_fail(
            auditor=auditor,
            deps=deps,
            deployment=deployment,
            probe_outcome=probe_detail,
            snapshot=occupant_snapshot,
            pending_detail={
                "classifications": classifications,
                "holder_pids": [item["pid"] for item in classifications],
                "probe": probe_detail,
            },
            alarm=alarm,
        )
        if fail is not None:
            return fail

        # ── the ladder ───────────────────────────────────────────────────
        termination = await _maybe_await(
            deps.terminate_fn(
                occupancy,
                port=declared_port,
                proc_root=proc_root,
                grace_s=grace_s,
                verify_s=verify_s,
                self_install_root=install_dir,
            )
        )
        term_outcome = str(_get(termination, "outcome", "signal-failed"))
        signal_log = list(_get(termination, "signal_log", ()) or ())
        if term_outcome == "killed":
            await auditor.commit_async(
                OUTCOME_KILLED,
                to_thread=deps.to_thread,
                deployment=deployment,
                probe_outcome=probe_detail,
                snapshot=occupant_snapshot,
                detail={"signal_log": signal_log},
            )
        elif term_outcome == "no-occupant":
            pass  # raced away — proceed to start
        else:
            detail = {
                "termination": term_outcome,
                "termination_detail": str(_get(termination, "detail", "")),
                "signal_log": signal_log,
            }
            if term_outcome == OUTCOME_PORT_STILL_OCCUPIED:
                detail["summary"] = "port still occupied after SIGKILL — not starting"
            await auditor.finish(
                term_outcome,
                to_thread=deps.to_thread,
                deployment=deployment,
                probe_outcome=probe_detail,
                snapshot=occupant_snapshot,
                detail=detail,
                alarm=alarm,
                # The SAME outcome ⇒ the SAME alarm set as the ROLL path
                # (approver iteration 002, blocker 2) — one shared decision.
                fire_alarm=ladder_failure_fires_alarm(term_outcome, roll_path=False),
            )
            return EnsureResult(term_outcome, detail=detail)

    # ── start + bounded wait ─────────────────────────────────────────────
    outcome, detail = await _start_and_wait(
        auditor=auditor,
        deps=deps,
        deployment=deployment,
        env_token=env_token,
        unit_name=unit_name,
        execstart=execstart,
        install_dir=install_dir,
        manifest=manifest,
        health=health,
        wait_s=wait_s,
        interval_s=interval_s,
        clock=clock,
        sleep=sleep,
        probe_detail=probe_detail,
        alarm=alarm,
        proc_root=proc_root,
        exclude_pid=exclude_pid,
        roll_generation=kill_pending_id,
        roll_retry=roll_retry,
    )
    detail.setdefault("elapsed_s", round(clock() - started_at, 3))
    return EnsureResult(outcome, detail=detail)


# ───────────────────────────────────────────────────────────────────────────
# The LIVING branch (E13 versioning)
# ───────────────────────────────────────────────────────────────────────────
async def _handle_living(
    *,
    auditor: _Auditor,
    deps: SatelliteEnsureDeps,
    manifest: M.SatelliteManifest,
    deployment: M.DeploymentRow,
    env_token: str,
    unit_name: str,
    execstart: Sequence[str],
    install_dir: str,
    proc_root: str,
    exclude_pid: int,
    grace_s: float,
    verify_s: float,
    wait_s: float,
    interval_s: float,
    clock: Callable[[], float],
    sleep: Callable[[float], Awaitable[Any]],
    health: M.HealthParams,
    probe_detail: str,
    started_at: float,
    alarm: Callable[..., Awaitable[None]],
    roll_retry: RollRetryParams = RollRetryParams(),
) -> EnsureResult:
    """A LIVING satellite answered — decide same / unestablishable / different."""
    declared_port = deployment.bind_port

    # ── resolve the listener pid ─────────────────────────────────────────
    occupancy = await _bounded_occupancy_read(
        deps, proc_root, declared_port, exclude_pid
    )
    tables_state = str(_get(occupancy, "tables_state", "ok"))
    holders = tuple(_get(occupancy, "holders", ()) or ())
    snapshot = _first_snapshot(occupancy)

    # W1: refuse when ANY LISTEN inode lacks a resolved holder — same reading as
    # the `_handle_not_living` block. `unresolved_inodes` (B+) and
    # `holders_unresolvable` (pre-B) are read with `_get` defaults so this holds
    # before AND after the port_ops change lands.
    unresolved_inodes = _get(occupancy, "unresolved_inodes", frozenset()) or frozenset()
    if (
        tables_state != "ok"
        or bool(_get(occupancy, "holders_unresolvable", False))
        or unresolved_inodes
        or snapshot is None
    ):
        detail = {
            "reason": "listener-pid-unresolvable",
            "occupancy_detail": str(_get(occupancy, "detail", "")),
            "tables_state": tables_state,
        }
        if unresolved_inodes:
            detail["unresolved_inodes"] = sorted(str(i) for i in unresolved_inodes)
        await auditor.finish(
            OUTCOME_REFUSED_VERSION_UNESTABLISHED,
            to_thread=deps.to_thread,
            deployment=deployment,
            probe_outcome=probe_detail,
            detail=detail,
            alarm=alarm,
            fire_alarm=True,
        )
        return EnsureResult(OUTCOME_REFUSED_VERSION_UNESTABLISHED, detail=detail)

    # S6: classify EVERY holder — a living port may carry more than one
    # listener snapshot. ANY foreign holder ⇒ refuse (no signal): another
    # deployment owns a listener on our port. Each unattributable holder is
    # audited by NAME (never a silent kill of an unattributable process).
    # Version resolution runs on the FIRST holder only (one listener process
    # per port in practice — a split multi-listener shape is not a supported
    # replacement decision, so the first holder's release is authoritative).
    classifications = [
        {"pid": _get(holder, "pid"), "class": deps.classify_fn(holder, install_dir)}
        for holder in holders
    ]
    for holder, item in zip(holders, classifications):
        if item["class"] == "foreign":
            detail = {
                "reason": "living-listener-foreign",
                "attribution": _get(holder, "attribution_root_normalised"),
                "classifications": classifications,
            }
            await auditor.finish(
                OUTCOME_REFUSED_FOREIGN,
                to_thread=deps.to_thread,
                deployment=deployment,
                probe_outcome=probe_detail,
                snapshot=holder,
                detail=detail,
            )
            return EnsureResult(OUTCOME_REFUSED_FOREIGN, detail=detail)

    for holder, item in zip(holders, classifications):
        if item["class"] == "unattributable":
            # E8(d) shape for a LIVING listener: it MAY be replaced, but the row
            # names it (never a silent kill of an unattributable process).
            await auditor.commit_async(
                OUTCOME_UNATTRIBUTABLE,
                to_thread=deps.to_thread,
                deployment=deployment,
                probe_outcome=probe_detail,
                snapshot=holder,
                detail={"phase": "living-version-branch", "classifications": classifications},
            )

    # ── learn both releases LOCALLY (never over HTTP) ────────────────────
    # M22: `install_root=install_dir` wires the F1 fallback
    # (`<install_root>/releases/<claim>` when the exe target cannot be stat'ed)
    # at the production call — the resolved self install root the gate supplied.
    kingdom_release, release_dir, release_mtime = await _maybe_await(
        deps.to_thread(deps.kingdom_info_fn)
    )
    verdict = await _maybe_await(
        deps.to_thread(
            deps.version_fn,
            int(_get(snapshot, "pid")),
            kingdom_release=kingdom_release,
            release_mtime=release_mtime,
            proc_root=proc_root,
            install_root=install_dir,
        )
    )
    state = str(_get(verdict, "state", "unestablishable"))
    version_detail = {
        "pid": _get(snapshot, "pid"),
        "satellite_release": _get(verdict, "release"),
        "kingdom_release": kingdom_release,
        "corroboration": _get(verdict, "corroboration"),
        "version_detail": str(_get(verdict, "detail", "")),
    }

    if state == "same":
        detail = dict(version_detail)
        detail["elapsed_s"] = round(clock() - started_at, 3)
        await auditor.finish(
            OUTCOME_LEFT_ALONE,
            to_thread=deps.to_thread,
            deployment=deployment,
            probe_outcome=probe_detail,
            snapshot=snapshot,
            detail=detail,
            alarm=alarm,
            fire_alarm=False,
        )
        return EnsureResult(OUTCOME_LEFT_ALONE, detail=detail)

    if state != "different":
        detail = dict(version_detail)
        detail["reason"] = "version-unestablishable"
        detail["summary"] = "satellite release unestablishable — refused, nothing killed"
        await auditor.finish(
            OUTCOME_REFUSED_VERSION_UNESTABLISHED,
            to_thread=deps.to_thread,
            deployment=deployment,
            probe_outcome=probe_detail,
            snapshot=snapshot,
            detail=detail,
            alarm=alarm,
            fire_alarm=True,
        )
        return EnsureResult(OUTCOME_REFUSED_VERSION_UNESTABLISHED, detail=detail)

    # ── `different` (ANY mismatch, rollback shape included) ⇒ replace ────
    old_release = _get(verdict, "release")
    # M18: the write-ahead tail is shared with the not-living branch via
    # `_commit_kill_pending_or_fail` (one shape: commit fails ⇒ terminal
    # `kill-pending-write-failed` row + alarm + this result, NO signal — NOT
    # the generic `ensure:exception` / `ensure:interrupted` codes).
    # `version_detail` rides the failure detail (fail_extra) so the row keeps
    # the version context.
    fail, kill_pending_id = await _commit_kill_pending_or_fail(
        auditor=auditor,
        deps=deps,
        deployment=deployment,
        probe_outcome=probe_detail,
        snapshot=snapshot,
        pending_detail={
            "reason": "version-mismatch-replace",
            "old_release": old_release,
            "kingdom_release": kingdom_release,
            **version_detail,
        },
        fail_extra=version_detail,
        alarm=alarm,
    )
    if fail is not None:
        return fail

    termination = await _maybe_await(
        deps.terminate_fn(
            occupancy,
            port=declared_port,
            proc_root=proc_root,
            grace_s=grace_s,
            verify_s=verify_s,
            self_install_root=install_dir,
        )
    )
    term_outcome = str(_get(termination, "outcome", "signal-failed"))
    signal_log = list(_get(termination, "signal_log", ()) or ())
    if term_outcome != "killed":
        detail = {
            "termination": term_outcome,
            "termination_detail": str(_get(termination, "detail", "")),
            "signal_log": signal_log,
            **version_detail,
        }
        if term_outcome == OUTCOME_PORT_STILL_OCCUPIED:
            detail["summary"] = "port still occupied after SIGKILL — not starting"
        elif term_outcome == OUTCOME_NO_OCCUPANT:
            # Ruling 12 (approver iteration 002, blocker 1): on the ROLL path
            # `no-occupant` is NOT the COLD path's benign pass-through — the
            # old satellite raced away mid-ladder, so the replacement was
            # NEVER started: the satellite is DOWN and UNREPLACED. A terminal
            # refusal that leaves the satellite down MUST be loud.
            detail["summary"] = "old satellite gone — replacement NOT started"
        await auditor.finish(
            term_outcome,
            to_thread=deps.to_thread,
            deployment=deployment,
            probe_outcome=probe_detail,
            snapshot=snapshot,
            detail=detail,
            # The ROLL path's own level: `no-occupant` is a down-leaving
            # refusal here (ERROR), while the COLD path's INFO pass-through
            # semantics stay EXACTLY as they are.
            level=ladder_failure_log_level(term_outcome, roll_path=True),
            alarm=alarm,
            # The SAME outcome ⇒ the SAME alarm set as the COLD path
            # (approver iteration 002, blocker 2) — plus the roll-only
            # down-leaving `no-occupant` refusal.
            fire_alarm=ladder_failure_fires_alarm(term_outcome, roll_path=True),
        )
        return EnsureResult(term_outcome, detail=detail)

    await auditor.commit_async(
        OUTCOME_KILLED,
        to_thread=deps.to_thread,
        deployment=deployment,
        probe_outcome=probe_detail,
        snapshot=snapshot,
        detail={"signal_log": signal_log, "old_release": old_release},
    )

    # ── start the new release + bounded wait ─────────────────────────────
    async def _verify_new_release() -> Dict[str, Any]:
        """E13: after the new satellite is LIVING, confirm ITS release answers.

        M2: BOTH shapes — a ``verified=False`` verdict AND a re-verification that
        RAISES — land on ONE ``started:replacement-unverified`` alarm, so an
        errored re-verify can never commit ``started:ok`` silently. The raised
        shape carries the same detail SHAPE as the non-raising one (incl.
        ``new_listener_release: None`` — nothing was ever learned about the new
        listener) plus ``ok_extra_error`` (see the caller).
        """
        try:
            fresh = await _bounded_occupancy_read(
                deps, proc_root, declared_port, exclude_pid
            )
            fresh_snapshot = _first_snapshot(fresh)
            verified = False
            new_release: Optional[str] = None
            if fresh_snapshot is not None:
                fresh_verdict = await _maybe_await(
                    deps.to_thread(
                        deps.version_fn,
                        int(_get(fresh_snapshot, "pid")),
                        kingdom_release=kingdom_release,
                        release_mtime=release_mtime,
                        proc_root=proc_root,
                        install_root=install_dir,
                    )
                )
                new_release = _get(fresh_verdict, "release")
                verified = str(_get(fresh_verdict, "state", "")) == "same"
            extra: Dict[str, Any] = {
                "replaced": f"{old_release} -> {kingdom_release}",
                "replacement_verified": verified,
                "new_listener_release": new_release,
                **version_detail,
            }
            if isinstance(fresh, _OccupancyTimeout):
                # #13: the re-verify could not even READ the new listener.
                extra["occupancy_read"] = "timed-out"
            if not verified:
                await alarm(
                    OUTCOME_STARTED_REPLACEMENT_UNVERIFIED,
                    summary=(
                        "satellite replaced but the NEW listener's release could not "
                        f"be confirmed (kingdom={kingdom_release!r}, new={new_release!r})"
                    ),
                    **extra,
                )
            return extra
        except Exception as exc:  # noqa: BLE001 — an ERRORED re-verify is UNVERIFIED
            extra = {
                "replacement_verified": False,
                # Mirror the non-raising detail shape: nothing was learned about
                # the new listener (the re-verify raised before resolution).
                "new_listener_release": None,
                "ok_extra_error": f"{type(exc).__name__}: {exc}",
            }
            await alarm(
                OUTCOME_STARTED_REPLACEMENT_UNVERIFIED,
                summary=(
                    "satellite replaced but the NEW listener's release re-verification "
                    f"RAISED before confirmation: {extra['ok_extra_error']}"
                ),
                **extra,
            )
            return extra

    outcome, detail = await _start_and_wait(
        auditor=auditor,
        deps=deps,
        deployment=deployment,
        env_token=env_token,
        unit_name=unit_name,
        execstart=execstart,
        install_dir=install_dir,
        manifest=manifest,
        health=health,
        wait_s=wait_s,
        interval_s=interval_s,
        clock=clock,
        sleep=sleep,
        probe_detail=probe_detail,
        alarm=alarm,
        ok_extra=_verify_new_release,
        proc_root=proc_root,
        exclude_pid=exclude_pid,
        roll_generation=kill_pending_id,
        roll_retry=roll_retry,
    )
    detail.update(version_detail)
    detail.setdefault("replaced", f"{old_release} -> {kingdom_release}")
    detail.setdefault("elapsed_s", round(clock() - started_at, 3))
    return EnsureResult(outcome, detail=detail)


# ───────────────────────────────────────────────────────────────────────────
# Start + bounded wait (shared by both branches)
# ───────────────────────────────────────────────────────────────────────────
async def _handle_start_collision(
    *,
    auditor: _Auditor,
    deps: SatelliteEnsureDeps,
    deployment: M.DeploymentRow,
    unit_name: str,
    plan: Any,
    health: M.HealthParams,
    proc_root: str,
    exclude_pid: int,
    first_call: Any,
    uid: Callable[[], int],
    linger_detail: Dict[str, Any],
    disclosure: Dict[str, Any],
    probe_detail: str,
    alarm: Callable[..., Awaitable[None]],
    clock: Callable[[], float],
    sleep: Callable[[float], Awaitable[Any]],
    roll_retry: RollRetryParams,
    roll_generation: Optional[str],
) -> "_CollisionOutcome":
    """DD2 + DD3: the in-roll bounded retry for the ``already-exists`` collision.

    Returns a :class:`_CollisionOutcome` — either ``retry_ok=True`` (a retry
    created the unit, proceed to the bounded post-start wait) or a terminal
    outcome the caller returns verbatim.
    """
    failed_attempts: List[Dict[str, Any]] = []
    collider_pre: List[Dict[str, Any]] = []
    delays: List[float] = []
    backoff = BoundedBackoff(roll_retry, clock=clock)
    call = first_call
    attempt = 1
    uid_value = -1
    try:
        uid_value = int(uid())
    except Exception:  # noqa: BLE001 — a uid probe failure must not crash ensure
        uid_value = -1
    transient_root = _transient_root(uid_value)

    failed_attempts.append(
        {
            "attempt": 1,
            "refused_reason": _get(call, "refused_reason") or "already-exists",
            "returncode": _get(call, "returncode"),
            "stderr": str(_get(call, "stderr", ""))[:800],
        }
    )

    while True:
        # DD3: capture collider state BEFORE the next start attempt.
        state, state_error = await _read_collider_state(deps, unit_name)
        entry: Dict[str, Any] = {
            "before_attempt": attempt + 1,
            "found": bool(_get(state, "found", False)) if state is not None else False,
            "active_state": _get(state, "active_state") if state is not None else None,
            "main_pid": _get(state, "main_pid") if state is not None else None,
            "fragment_path": _get(state, "fragment_path") if state is not None else None,
            "transient": _get(state, "transient") if state is not None else None,
        }
        if state_error:
            entry["query_error"] = state_error
        collider_pre.append(entry)

        # ── static-fragment rule (fail-closed, unchanged) ──────────────
        fragment_path = _get(state, "fragment_path") if state is not None else None
        transient_flag = _get(state, "transient") if state is not None else None
        under_our_transient_root = bool(fragment_path) and str(fragment_path).startswith(
            transient_root
        )
        if fragment_path and not (
            transient_flag is True or under_our_transient_root
        ):
            detail = {
                "refused_reason": "already-exists",
                "fragment_path": fragment_path,
                "transient": transient_flag,
                "transient_root": transient_root,
                "disclosure": disclosure,
                **linger_detail,
                "collider_state_pre": collider_pre,
                "attempts": failed_attempts,
                **({"roll_generation": roll_generation} if roll_generation is not None else {}),
                "summary": (
                    "a STATIC unit file exists under our unit name "
                    f"({fragment_path}) — the transient start cannot own the name"
                ),
                "suspected_cause": "unit-fragment-exists",
            }
            if state_error:
                detail["fragment_query_error"] = state_error
            await auditor.finish(
                OUTCOME_START_REFUSED_UNIT_FRAGMENT,
                to_thread=deps.to_thread,
                deployment=deployment,
                probe_outcome=probe_detail,
                detail=detail,
                alarm=alarm,
                fire_alarm=True,
            )
            return _CollisionOutcome(False, OUTCOME_START_REFUSED_UNIT_FRAGMENT, detail)

        # ── DD2: peer only when genuinely serving ──────────────────────
        peer_ok, peer_detail = await _peer_serving(
            deps=deps,
            deployment=deployment,
            health=health,
            proc_root=proc_root,
            exclude_pid=exclude_pid,
            state=state,
        )
        if peer_ok:
            detail = {
                "refused_reason": "already-exists",
                "fragment_path": fragment_path,
                "transient": transient_flag,
                "transient_root": transient_root,
                "disclosure": disclosure,
                **linger_detail,
                "peer_verified": True,
                "peer": peer_detail,
                "collider_state_pre": collider_pre,
                "attempts": failed_attempts,
                **({"roll_generation": roll_generation} if roll_generation is not None else {}),
            }
            if state_error:
                detail["fragment_query_error"] = state_error
            await auditor.finish(
                OUTCOME_STARTED_LOST_RACE,
                to_thread=deps.to_thread,
                deployment=deployment,
                probe_outcome=probe_detail,
                detail=detail,
                alarm=alarm,
                fire_alarm=False,
            )
            return _CollisionOutcome(False, OUTCOME_STARTED_LOST_RACE, detail)

        # ── DD3: wait for unload, then retry (bounded) ─────────────────
        if attempt >= int(roll_retry.max_attempts):
            break
        wait = backoff.grant()
        if wait is None:
            break
        logger.warning(
            "satellite ensure: unit %s still registered (%s) before retry %d/%d "
            "— waiting up to %.2fs for unload",
            unit_name,
            entry.get("active_state"),
            attempt + 1,
            int(roll_retry.max_attempts),
            wait,
        )
        _unloaded, unload_detail = await _wait_for_unload(
            deps=deps,
            unit_name=unit_name,
            budget_s=wait,
            sleep=sleep,
            clock=clock,
        )
        delays.append(float(unload_detail.get("waited_s", wait)))
        backoff.record_wait(unload_detail.get("waited_s", wait))

        attempt += 1
        call = await _maybe_await(deps.start_fn(plan))
        if bool(_get(call, "ok", False)):
            return _CollisionOutcome(True, None, {
                "collider_state_pre": collider_pre,
                "attempts": failed_attempts,
                "retry_ok": True,
                "retry_attempt": attempt,
                "unloaded_before_retry": _unloaded,
                "unload_detail": unload_detail,
            })
        new_reason = _get(call, "refused_reason") or "other"
        failed_attempts.append(
            {
                "attempt": attempt,
                "refused_reason": new_reason,
                "returncode": _get(call, "returncode"),
                "stderr": str(_get(call, "stderr", ""))[:800],
            }
        )
        if new_reason != "already-exists":
            detail = {
                "refused_reason": new_reason,
                "returncode": _get(call, "returncode"),
                "stderr": str(_get(call, "stderr", ""))[:800],
                "disclosure": disclosure,
                **linger_detail,
                "collider_state_pre": collider_pre,
                "attempts": failed_attempts,
                **({"roll_generation": roll_generation} if roll_generation is not None else {}),
                "summary": f"start refused ({new_reason}) — occupant may have been killed and NOT replaced",
                "suspected_cause": "start-refused",
            }
            await auditor.finish(
                f"{START_REFUSED_PREFIX}{new_reason}",
                to_thread=deps.to_thread,
                deployment=deployment,
                probe_outcome=probe_detail,
                detail=detail,
                alarm=alarm,
                fire_alarm=True,
            )
            return _CollisionOutcome(False, f"{START_REFUSED_PREFIX}{new_reason}", detail)

    # ── exhausted ───────────────────────────────────────────────────────
    last_state = collider_pre[-1] if collider_pre else {}
    detail = {
        "refused_reason": "already-exists",
        "attempts": failed_attempts,
        "collider_state_pre": collider_pre,
        "last_collider_state_pre": last_state,
        "delays": delays,
        "disclosure": disclosure,
        **linger_detail,
        **({"roll_generation": roll_generation} if roll_generation is not None else {}),
        "summary": (
            "ghost collision (already-exists) survived every in-roll bounded retry — "
            "occupant killed, replacement NOT started"
        ),
        "suspected_cause": "unit-busy",
    }
    await auditor.finish(
        OUTCOME_START_FAILED_UNIT_BUSY,
        to_thread=deps.to_thread,
        deployment=deployment,
        probe_outcome=probe_detail,
        detail=detail,
        alarm=alarm,
        fire_alarm=True,
    )
    return _CollisionOutcome(False, OUTCOME_START_FAILED_UNIT_BUSY, detail)


@dataclass
class _CollisionOutcome:
    retry_ok: bool
    outcome: Optional[str]
    detail: Dict[str, Any] = field(default_factory=dict)


async def _read_collider_state(
    deps: SatelliteEnsureDeps, unit_name: str
) -> Tuple[Optional[Any], Optional[str]]:
    """Tolerant ``query_state_fn`` read — a raise is reported, never swallowed
    into a 'not-found' (DD2: a raised state query is NOT benign)."""
    try:
        state = await _maybe_await(deps.query_state_fn(unit_name))
        return state, None
    except Exception as exc:  # noqa: BLE001 — surface the failure
        return None, f"{type(exc).__name__}: {exc}"


def _is_unloaded(state: Any) -> bool:
    if state is None:
        return False
    if _get(state, "error") is not None:
        return False
    found = bool(_get(state, "found", False))
    if not found:
        return True
    active_state = _get(state, "active_state")
    return active_state in ("inactive", "failed", "dead")


async def _wait_for_unload(
    *,
    deps: SatelliteEnsureDeps,
    unit_name: str,
    budget_s: float,
    sleep: Callable[[float], Awaitable[Any]],
    clock: Callable[[], float],
) -> Tuple[bool, Dict[str, Any]]:
    """Poll ``query_state_fn`` until the unit is unloaded or the budget runs out."""
    deadline = clock() + max(0.0, budget_s)
    polls = 0
    unloaded = False
    last_error: Optional[str] = None
    started = clock()
    while True:
        state, err = await _read_collider_state(deps, unit_name)
        polls += 1
        if err:
            last_error = err
        if _is_unloaded(state):
            unloaded = True
            break
        remaining = deadline - clock()
        if remaining <= 0:
            break
        # Bounded poll cadence: fast enough to catch a quick teardown, slow
        # enough not to hammer systemctl for the whole wait budget.
        await sleep(min(0.5, remaining))
    return unloaded, {
        "waited_s": round(clock() - started, 3),
        "polls": polls,
        "unloaded": unloaded,
        "last_error": last_error,
    }


async def _peer_serving(
    *,
    deps: SatelliteEnsureDeps,
    deployment: M.DeploymentRow,
    health: M.HealthParams,
    proc_root: str,
    exclude_pid: int,
    state: Any,
) -> Tuple[bool, Dict[str, Any]]:
    """DD2: the colliding unit counts as a peer only if it is genuinely
    healthy-serving (unit ACTIVE + live MainPID + listener + livez)."""
    detail: Dict[str, Any] = {
        "active_state": _get(state, "active_state") if state is not None else None,
        "main_pid": _get(state, "main_pid") if state is not None else None,
        "listener": False,
        "livez": False,
        "tables_state": None,
    }
    if state is None or _get(state, "error") is not None:
        detail["reason"] = "state-unavailable-or-error"
        return False, detail
    if not bool(_get(state, "found", False)):
        detail["reason"] = "unit-not-found"
        return False, detail
    active_state = _get(state, "active_state")
    if active_state != "active":
        detail["reason"] = f"active_state={active_state!r} (not active)"
        return False, detail
    main_pid = _get(state, "main_pid")
    try:
        main_pid = int(main_pid)
    except (TypeError, ValueError):
        main_pid = 0
    if main_pid <= 0:
        detail["reason"] = "no-live-mainpid"
        return False, detail

    declared_port = deployment.bind_port
    try:
        occupancy = await _bounded_occupancy_read(
            deps, proc_root, declared_port, exclude_pid
        )
    except Exception as exc:  # noqa: BLE001 — an error means not a verified peer
        detail["reason"] = f"occupancy-raised: {type(exc).__name__}: {exc}"
        return False, detail
    tables_state = str(_get(occupancy, "tables_state", "ok"))
    detail["tables_state"] = tables_state
    if isinstance(occupancy, _OccupancyTimeout):
        # #13: the occupancy read did not answer within the bound — an unknown
        # state is NEVER a verified peer.
        detail["reason"] = "occupancy-timeout"
        return False, detail
    holders = tuple(_get(occupancy, "holders", ()) or ())
    unresolved = _get(occupancy, "unresolved_inodes", frozenset()) or frozenset()
    if tables_state != "ok" or not holders or unresolved:
        detail["reason"] = "occupancy-unresolvable-or-empty"
        return False, detail
    listener = any(
        int(_get(h, "pid", 0) or 0) == main_pid for h in holders
    )
    detail["listener"] = listener
    if not listener:
        detail["reason"] = "mainpid-not-a-listener"
        return False, detail

    host = deployment.bind_host
    try:
        probe = await _maybe_await(
            deps.probe_fn(
                host,
                declared_port,
                path=health.path,
                timeout_s=health.timeout_s,
                attempts=1,
                gap_s=0.0,
            )
        )
    except Exception as exc:  # noqa: BLE001 — probe failure ⇒ not serving
        detail["reason"] = f"probe-raised: {type(exc).__name__}: {exc}"
        return False, detail
    living = bool(_get(probe, "living", False))
    detail["livez"] = living
    if not living:
        detail["reason"] = "livez-not-ok"
        return False, detail
    detail["reason"] = "peer-verified"
    return True, detail



async def _start_and_wait(
    *,
    auditor: _Auditor,
    deps: SatelliteEnsureDeps,
    deployment: M.DeploymentRow,
    env_token: str,
    unit_name: str,
    execstart: Sequence[str],
    install_dir: str,
    manifest: M.SatelliteManifest,
    health: M.HealthParams,
    wait_s: float,
    interval_s: float,
    clock: Callable[[], float],
    sleep: Callable[[float], Awaitable[Any]],
    probe_detail: str,
    alarm: Callable[..., Awaitable[None]],
    ok_extra: Optional[Callable[[], Awaitable[Dict[str, Any]]]] = None,
    proc_root: str = "/proc",
    exclude_pid: int = 0,
    roll_generation: Optional[str] = None,
    roll_retry: Optional[RollRetryParams] = None,
) -> Tuple[str, Dict[str, Any]]:
    """reset-failed → build argv → start → bounded wait. Returns (outcome, detail).

    ``ok_extra`` runs ONCE the new satellite is LIVING, just before the
    ``started:ok`` row is committed, and returns extra detail for that row
    (the E13 replacement re-verification rides this hook).

    DD5: a ``start-pending`` row is committed BEFORE the start attempt, carrying
    ``roll_generation``; terminal rows carry the same linkage.
    DD3: an ``already-exists`` collision routes through the in-roll bounded
    retry (wait for unload + retry ``systemd-run``) — see
    :func:`_handle_start_collision`.
    DD6: ``started:ok`` is committed only when the FULL tuple holds — unit
    ACTIVE + a LIVE MainPID (the unit half, read on the same tick as the
    probe) + listener + ``/views/livez`` (the probe's own verdict) — AND, on
    the E13 roll path, the ``ok_extra`` hook PROVED the replacement
    (``replacement_verified: true``). An absent ``replacement_verified`` key
    is NOT a proof: the row may never claim a verification that did not
    happen. A path that cannot prove the tuple lands
    ``started:unhealthy-after-bound`` + alarm, never ``started:ok``.
    """
    retry_params = roll_retry if roll_retry is not None else RollRetryParams()

    # Best-effort reset-failed (D6) — a failure never blocks the start.
    try:
        await _maybe_await(deps.reset_fn(unit_name))
    except Exception as exc:  # noqa: BLE001
        logger.warning("satellite ensure reset-failed failed (ignored): %s", exc)

    # N8: linger is a WARN, never a refusal. Without linger a user-bus
    # satellite dies with the session — record the fact on every start outcome.
    linger: Optional[str] = None
    try:
        linger = await _maybe_await(deps.to_thread(deps.linger_fn))
    except Exception as exc:  # noqa: BLE001 — best-effort probe
        logger.warning("satellite ensure linger probe failed (ignored): %s", exc)
        linger = None
    linger_detail: Dict[str, Any] = {"linger": linger}
    if linger != "yes":
        logger.warning(
            "satellite ensure: Linger is not enabled (linger=%r) — a user-bus "
            "satellite may stop at session exit; enable with "
            "`loginctl enable-linger %s`",
            linger,
            os.getuid(),
        )
        linger_detail["linger_warning"] = True

    plan = deps.execstart_builder(
        env_token=env_token,
        execstart=tuple(execstart),
        install_dir=install_dir,
        manifest=manifest,
        # B3/D11: the ONE non-secret env marker (TOCTOU closure) — the
        # gate-resolved deployment identity, never a manifest default.
        self_env=auditor.env_name or env_token,
    )
    disclosure = dict(_get(plan, "disclosure", {}) or {})

    # ── DD5 write-ahead: start-pending BEFORE the start attempt ─────────
    # Primitive (repo.commit_start_pending) — refuses a non-start-pending row.
    # CONTRACT (review decision 2026-12-21): a start-pending write FAILURE is
    # LOUD BUT NON-BLOCKING — the start STILL proceeds (constructive act; never
    # re-create the outage shape over an audit write). ERROR log + alarm fire,
    # and `start_pending_committed=false` rides the terminal row's detail
    # (`true` on success).
    start_pending_committed = False
    try:
        pending_row = auditor.build(
            OUTCOME_START_PENDING,
            deployment=deployment,
            probe_outcome=probe_detail,
            detail={"roll_generation": roll_generation, "unit_name": unit_name},
        )
        committed = await asyncio.wait_for(
            _maybe_await(deps.to_thread(auditor.repo.commit_start_pending, pending_row)),
            timeout=_TERMINAL_COMMIT_TIMEOUT_S,
        )
        if committed == 1:
            start_pending_committed = True
        else:
            raise RuntimeError(
                f"start-pending commit returned {committed!r} (expected 1)"
            )
    except Exception as exc:  # noqa: BLE001 — LOUD but non-blocking
        logger.error(
            "satellite ensure: start-pending write FAILED (start proceeds): %s",
            exc,
        )
        try:
            # The alarm NAMES the failure (``start-pending-write-failed``), not
            # the successful row's own outcome — the two are different events.
            await _maybe_await(deps.alarm_fn(OUTCOME_START_PENDING_WRITE_FAILED, {
                "error": f"start-pending commit failed: {exc}",
                "suspected_cause": "audit-write-failed",
                "roll_generation": roll_generation,
                "unit_name": unit_name,
            }))
        except Exception as alarm_exc:  # noqa: BLE001 — alarm best-effort
            # The ALARM's own failure is logged — never the outer write exc.
            logger.warning("satellite ensure alarm_fn failed: %s", alarm_exc)
    rg_detail: Dict[str, Any] = {
        "roll_generation": roll_generation,
        "start_pending_committed": start_pending_committed,
    }

    start_call = await _maybe_await(deps.start_fn(plan))
    if not bool(_get(start_call, "ok", False)):
        reason = _get(start_call, "refused_reason") or "other"
        if reason == "already-exists":
            collision = await _handle_start_collision(
                auditor=auditor,
                deps=deps,
                deployment=deployment,
                unit_name=unit_name,
                plan=plan,
                health=health,
                proc_root=proc_root,
                exclude_pid=exclude_pid,
                first_call=start_call,
                uid=deps.uid_fn,
                linger_detail=linger_detail,
                disclosure=disclosure,
                probe_detail=probe_detail,
                alarm=alarm,
                clock=clock,
                sleep=sleep,
                roll_retry=retry_params,
                roll_generation=roll_generation,
            )
            if collision.retry_ok:
                pass  # fall through to the bounded post-start wait
            else:
                detail = dict(collision.detail)
                detail.update(rg_detail)
                return collision.outcome, detail
        else:
            detail = {
                "refused_reason": reason,
                "returncode": _get(start_call, "returncode"),
                "stderr": str(_get(start_call, "stderr", ""))[:800],
                "disclosure": disclosure,
                **linger_detail,
                **rg_detail,
                "summary": f"start refused ({reason}) — occupant may have been killed and NOT replaced",
                "suspected_cause": "start-refused",
            }
            await auditor.finish(
                f"{START_REFUSED_PREFIX}{reason}",
                to_thread=deps.to_thread,
                deployment=deployment,
                probe_outcome=probe_detail,
                detail=detail,
                alarm=alarm,
                fire_alarm=True,
            )
            return f"{START_REFUSED_PREFIX}{reason}", detail

    # ── bounded post-start wait: probe + unit state each tick ────────────
    deadline = clock() + max(0.0, wait_s)
    interval = max(0.05, interval_s)
    saw_found = False
    last_state: Any = None
    last_living: Any = None

    while True:
        last_living = await _maybe_await(
            deps.probe_fn(
                deployment.bind_host,
                deployment.bind_port,
                path=health.path,
                timeout_s=health.timeout_s,
                attempts=1,
                gap_s=0.0,
            )
        )
        last_state = await _maybe_await(deps.query_state_fn(unit_name))
        found = bool(_get(last_state, "found", False))
        active_state = _get(last_state, "active_state")
        exec_main_status = _get(last_state, "exec_main_status")
        if found:
            saw_found = True

        if bool(_get(last_living, "living", False)):
            extra: Dict[str, Any] = {}
            # ── DD6 — the FULL tuple, on EVERY path ───────────────────────
            # `started:ok` requires: unit ACTIVE + a LIVE MainPID (the unit
            # half — computable on every path, from the SAME tick's unit
            # query) + listener + `/views/livez` (the health half — the
            # probe's own verdict, which is what gated this branch).
            unit_ok = bool(
                found
                and active_state in _UNIT_ACTIVE_STATES
                and int(_get(last_state, "main_pid") or 0) > 0
            )
            if ok_extra is not None:
                try:
                    extra = dict(await ok_extra() or {})
                except Exception as exc:  # noqa: BLE001 — verification never blocks the report
                    extra = {
                        "ok_extra_error": f"{type(exc).__name__}: {exc}",
                        "replacement_verified": False,
                    }
                    verified = False
                # DD6: the roll path must PROVE the replacement. An ABSENT
                # `replacement_verified` key is NOT a proof — the old
                # `get(..., True)` default CLAIMED a verification that never
                # happened, so a hook that returned no verdict could land
                # `started:ok` with an UNVERIFIED replacement.
                replacement_verified = bool(extra.get("replacement_verified", False))
                extra["replacement_verified"] = replacement_verified
                verified = unit_ok and replacement_verified
            else:
                verified = unit_ok
                extra = {"replacement_verified": verified}
            detail = {
                **extra,
                "dd6": {
                    "listener_livez": True,
                    "unit_active": unit_ok,
                    "unit_main_pid": _get(last_state, "main_pid"),
                    "replacement_verified": bool(extra.get("replacement_verified", False)),
                    "verified": verified,
                },
                "probe": str(_get(last_living, "detail", "")),
                "unit": {
                    "found": found,
                    "active_state": active_state,
                    "exec_main_status": exec_main_status,
                    "main_pid": _get(last_state, "main_pid"),
                },
                "disclosure": disclosure,
                **linger_detail,
                **rg_detail,
            }
            if not verified:
                detail["summary"] = (
                    "satellite not verified after the post-start bound "
                    "(DD6: replacement_verified="
                    f"{detail['dd6']['replacement_verified']}, unit_active="
                    f"{detail['dd6']['unit_active']}) — left running, alarm raised"
                )
                await auditor.finish(
                    OUTCOME_STARTED_UNHEALTHY,
                    to_thread=deps.to_thread,
                    deployment=deployment,
                    probe_outcome=str(_get(last_living, "detail", "")),
                    detail=detail,
                    alarm=alarm,
                    fire_alarm=True,
                )
                return OUTCOME_STARTED_UNHEALTHY, detail
            await auditor.finish(
                OUTCOME_STARTED_OK,
                to_thread=deps.to_thread,
                deployment=deployment,
                probe_outcome=str(_get(last_living, "detail", "")),
                detail=detail,
                alarm=alarm,
                fire_alarm=False,
            )
            return OUTCOME_STARTED_OK, detail

        exited = False
        if found and active_state in _UNIT_DEAD_STATES:
            exited = True
        elif not found and (saw_found or exec_main_status is not None):
            exited = True
        if exited:
            code = exec_main_status if exec_main_status is not None else "unknown"
            detail = {
                "exit_code": code,
                "active_state": active_state,
                "unit_found": found,
                "summary": f"satellite unit EXITED inside the wait window (code={code})",
                "suspected_cause": "unit-exited",
                "disclosure": disclosure,
                **linger_detail,
                **rg_detail,
            }
            await auditor.finish(
                f"{STARTED_EXITED_PREFIX}{code}",
                to_thread=deps.to_thread,
                deployment=deployment,
                probe_outcome=str(_get(last_living, "detail", "")),
                detail=detail,
                alarm=alarm,
                fire_alarm=True,
            )
            return f"{STARTED_EXITED_PREFIX}{code}", detail

        remaining = deadline - clock()
        if remaining <= 0:
            active = bool(found and active_state in _UNIT_ACTIVE_STATES)
            detail = {
                "waited_s": round(wait_s, 3),
                "unit_active": active,
                "active_state": active_state,
                "probe": str(_get(last_living, "detail", "")),
                "summary": "satellite not living within the post-start bound (left running)",
                "suspected_cause": "slow-or-unhealthy-start",
                "disclosure": disclosure,
                **linger_detail,
                **rg_detail,
            }
            await auditor.finish(
                OUTCOME_STARTED_UNHEALTHY,
                to_thread=deps.to_thread,
                deployment=deployment,
                probe_outcome=str(_get(last_living, "detail", "")),
                detail=detail,
                alarm=alarm,
                fire_alarm=True,
            )
            return OUTCOME_STARTED_UNHEALTHY, detail

        await sleep(min(interval, remaining))



# ───────────────────────────────────────────────────────────────────────────
# DD7 — task-boundary done-callback (registered on the satellite-ensure task
# in daemon/api.py). Lives here so the audit/alarm logic is unit-testable
# without importing the FastAPI app.
# ───────────────────────────────────────────────────────────────────────────
def _schedule_ensure_exception_row(
    repo: Any,
    alarm_fn: Optional[Callable[[str, Dict[str, Any]], Any]],
    detail: Dict[str, Any],
    logger_obj: logging.Logger,
) -> None:
    """Best-effort: commit the ``ensure:exception`` row + alarm, off the loop."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger_obj.warning(
            "[Satellites] no running loop — ensure:exception row not committed: %s",
            detail.get("error"),
        )
        return

    async def _write() -> None:
        if repo is not None:
            try:
                from daemon.repositories.satellites.models import SatelliteAuditEvent

                row = SatelliteAuditEvent(
                    verb="ensure",
                    outcome=OUTCOME_ENSURE_EXCEPTION,
                    deployment_name=str(detail.get("deployment_name") or "views"),
                    declared_port=detail.get("declared_port"),
                    env_name=None,
                    env_source=None,
                    install_root=None,
                    detail=_json(detail),
                )
                commit = getattr(repo, "commit", None)
                if commit is not None:
                    await asyncio.wait_for(
                        _maybe_await(asyncio.to_thread(commit, row)),
                        timeout=_TERMINAL_COMMIT_TIMEOUT_S,
                    )
            except Exception as exc:  # noqa: BLE001 — best effort
                logger_obj.warning(
                    "[Satellites] ensure:exception commit failed: %s", exc
                )
        if alarm_fn is not None:
            try:
                await _maybe_await(alarm_fn(OUTCOME_ENSURE_EXCEPTION, dict(detail)))
            except Exception as exc:  # noqa: BLE001 — alarm is best-effort
                logger_obj.warning(
                    "[Satellites] ensure:exception alarm failed: %s", exc
                )

    try:
        loop.create_task(_write())
    except Exception as exc:  # noqa: BLE001 — never raises out of the callback
        logger_obj.warning(
            "[Satellites] ensure done-callback could not schedule the row: %s", exc
        )


def ensure_task_done_callback(
    task: Any,
    *,
    repo: Any = None,
    alarm_fn: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
    logger: Optional[logging.Logger] = None,
    deployment_name: str = "views",
) -> None:
    """DD7 — the satellite-ensure task's done-callback (never raises).

    THE DEDUPE (M27): exactly ONE ``ensure:exception`` row per failed run.

    * the task was CANCELLED ⇒ the ensure BODY committed the terminal
      ``ensure:interrupted`` row (the cancellation code is reserved for
      cancellation) ⇒ the callback only logs;
    * the task RAISED ⇒ the body's own catch-all never ran (it swallows the
      error and commits ``ensure:exception`` itself) ⇒ the callback owns the
      ONE ``ensure:exception`` row + alarm;
    * the task RETURNED ⇒ the body committed the terminal row and returned it
      ⇒ the callback only logs (never a second row).
    """
    lg = logger or logging.getLogger(__name__)
    try:
        exc = task.exception()
    except asyncio.CancelledError:
        lg.warning(
            "[Satellites] ensure task CANCELLED at the task boundary — terminal "
            "ensure:interrupted row committed by the ensure body"
        )
        return
    except Exception as probe_exc:  # noqa: BLE001
        lg.warning(
            "[Satellites] ensure done-callback could not read the task result: %s",
            probe_exc,
        )
        return
    if exc is not None:
        import traceback as _tb

        tb_head = "".join(
            _tb.format_exception(type(exc), exc, exc.__traceback__)
        )[-1200:]
        detail: Dict[str, Any] = {
            "deployment_name": deployment_name,
            "phase": "task-boundary",
            "error": f"{type(exc).__name__}: {exc}",
            "traceback_head": tb_head,
            "suspected_cause": "unexpected-error",
        }
        lg.error("[Satellites] ensure task RAISED: %s", detail["error"])
        # M27: the task RAISED ⇒ the ensure BODY's catch-all did NOT commit a
        # row (it swallows its own errors and returns an EnsureResult) ⇒ the
        # callback owns the ONE `ensure:exception` row + alarm. The RESERVED
        # code is `ensure:exception` (`ensure:interrupted` stays the
        # cancellation code) — so triage reads the outcome name correctly.
        _schedule_ensure_exception_row(repo, alarm_fn, detail, lg)
        return
    try:
        result = task.result()
    except Exception as res_exc:  # noqa: BLE001
        lg.warning(
            "[Satellites] ensure done-callback could not read the task result: %s",
            res_exc,
        )
        return
    outcome = getattr(result, "outcome", None)
    detail = getattr(result, "detail", None) or {}
    if outcome is None:
        lg.warning(
            "[Satellites] ensure task finished without an EnsureResult (result=%r)",
            result,
        )
        return
    # M27: the DEDUPE, made EXPLICIT — the ensure BODY committed the terminal
    # row and returned it as the result, so the done-callback NEVER writes a
    # second row (one run ⇒ exactly ONE row + ONE alarm). The body-committed
    # name for a generic failure is the RESERVED `ensure:exception` (the
    # cancellation path commits `ensure:interrupted` — the CANCELLED branch
    # above); the check below names THAT outcome, so a future body change
    # that renamed the committed code could not silently double-write.
    if str(outcome) == OUTCOME_ENSURE_EXCEPTION:
        lg.log(
            outcome_log_level(str(outcome)),
            "[Satellites] ensure terminal outcome=%s detail=%s (the "
            "ensure:exception row was committed by the ensure body — the "
            "done-callback does NOT write a second row)",
            outcome,
            _json(detail),
        )
        return
    # DD1: log only — the row was already committed by the ensure (dedupe).
    lg.log(
        outcome_log_level(str(outcome)),
        "[Satellites] ensure terminal outcome=%s detail=%s (audit row committed by the ensure)",
        outcome,
        _json(detail),
    )


# CLI — `python -m daemon.satellites.ensure --once [--fenced-rig]`
# ───────────────────────────────────────────────────────────────────────────
_FENCED_TOKEN = "dev-fenced-rig"

#: W3: live-shaped roots the fenced CLI must NEVER be pointed at (defense in
#: depth). Prefix-matched on a PATH BOUNDARY so the sanctioned
#: ``/home/nea/ensemble-src-wt-*`` worktree never matches; a ``/releases/``
#: segment anywhere in the resolved path is refused too.
_LIVE_SHAPED_ROOTS = ("/home/nea/agents-ensemble", "/home/nea/ensemble-src")


def _live_shaped_path_reason(path: Optional[str]) -> Optional[str]:
    """Return why ``path`` is LIVE-SHAPED (or ``None``) — the fenced-rig fence.

    Checks the resolved (``realpath``) form: the two live install roots on a
    path boundary, plus any path carrying a ``/releases/`` segment.
    """
    if not path:
        return "empty path"
    try:
        resolved = os.path.realpath(os.path.abspath(path))
    except OSError:  # pragma: no cover - defensive
        resolved = os.path.abspath(path)
    for root in _LIVE_SHAPED_ROOTS:
        if resolved == root or resolved.startswith(root + os.sep):
            return f"resolved path {resolved!r} is under live root {root!r}"
    if "/releases/" in resolved:
        return f"resolved path {resolved!r} contains a '/releases/' segment"
    return None


def _prepare_fake_install_root(path: str, version: str) -> Tuple[str, str]:
    """Create (idempotently) ``releases/<ver>/ensemble-prod`` + ``current``."""
    root = os.path.abspath(path)
    release_dir = os.path.join(root, "releases", version)
    os.makedirs(release_dir, exist_ok=True)
    exe = os.path.join(release_dir, "ensemble-prod")
    if not os.path.exists(exe):
        with open(exe, "w", encoding="utf-8"):
            pass
    current = os.path.join(root, "current")
    if not os.path.islink(current) and not os.path.exists(current):
        os.symlink(release_dir, current)
    return root, release_dir


def _write_rows(repo: Any, limit: int = 20) -> None:
    try:
        rows = repo.list_recent(limit=limit)
    except Exception as exc:  # noqa: BLE001
        print(f"[ensure] audit read failed: {exc}")
        return
    print(f"[ensure] audit rows (latest {len(rows)}):")
    for row in rows:
        print(
            "  {ts}  {verb:<7} {outcome:<34} port={port} env={env} "
            "pid={pid} probe={probe}".format(
                ts=row.ts,
                verb=row.verb,
                outcome=row.outcome,
                port=row.declared_port,
                env=row.env_name,
                pid=row.occupant_pid,
                probe=(row.probe_outcome or "")[:60],
            )
        )
        try:
            print(f"      detail={row.detail}")
        except Exception:  # pragma: no cover
            pass


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run ONE ensure (``--once``), optionally fenced to ``dev-fenced-rig``."""
    parser = argparse.ArgumentParser(prog="daemon.satellites.ensure")
    parser.add_argument("--once", action="store_true", help="run one ensure and exit")
    parser.add_argument("--fenced-rig", action="store_true", help="arm the FENCED rig manifest only")
    parser.add_argument("--port", type=int, default=M.FENCED_BIND_PORT)
    parser.add_argument("--fake-install-root", default=None)
    parser.add_argument("--fake-version", default="v0.0.0-fenced")
    parser.add_argument("--env-install-dir", default=None)
    parser.add_argument("--db", default=None)  # S9: no world-writable default; required
    parser.add_argument("--main-port", type=int, default=None)  # W3(b): no default
    parser.add_argument("--grace-s", type=float, default=10.0)
    parser.add_argument("--verify-s", type=float, default=5.0)
    args = parser.parse_args(argv)

    if not args.once:
        parser.error("--once is required (the ensure is a one-shot action)")

    from sqlalchemy import create_engine

    from daemon.repositories.satellites.repository import SatelliteAuditRepository

    # ── the manifest + the identity / gate ───────────────────────────────
    if args.fenced_rig:
        manifest = M.fenced_rig_manifest()
        if tuple(manifest.armed_deployments) != (_FENCED_TOKEN,):
            print(
                f"[ensure] FENCE REFUSAL: fenced manifest must arm only "
                f"{_FENCED_TOKEN!r}, got {list(manifest.armed_deployments)!r}",
                file=sys.stderr,
            )
            return 2
        env_name = _FENCED_TOKEN
        if args.fake_install_root is None or args.env_install_dir is None:
            print(
                "[ensure] FENCE REFUSAL: --fenced-rig requires --fake-install-root "
                "and --env-install-dir",
                file=sys.stderr,
            )
            return 2
        # W3(b)/S9: neither --main-port nor --db has a default under the fence —
        # REQUIRE both explicitly (exit 2 if absent) so a rig can never arm on a
        # made-up port or a world-writable audit path.
        if args.db is None:
            print(
                "[ensure] FENCE REFUSAL: --fenced-rig requires --db (no default "
                "— never a world-writable path)",
                file=sys.stderr,
            )
            return 2
        if args.main_port is None:
            print(
                "[ensure] FENCE REFUSAL: --fenced-rig requires --main-port "
                "explicitly (no default)",
                file=sys.stderr,
            )
            return 2
        # W3(a): live-shaped roots are refused (defense in depth) — no probe, no
        # unit. A live-shaped path means the rig was mis-pointed at a real
        # install (or a /releases/ dir).
        for _label, _path in (
            ("--fake-install-root", args.fake_install_root),
            ("--env-install-dir", args.env_install_dir),
            ("--db", args.db),
        ):
            _reason = _live_shaped_path_reason(_path)
            if _reason is not None:
                print(
                    f"[ensure] FENCE REFUSAL: {_label} is live-shaped: {_reason}",
                    file=sys.stderr,
                )
                return 2
        # The fenced manifest row's port must match --port (one fenced row).
        if int(manifest.deployments[_FENCED_TOKEN].bind_port) != int(args.port):
            print(
                f"[ensure] FENCE REFUSAL: --port {args.port} != the fenced row's port "
                f"{manifest.deployments[_FENCED_TOKEN].bind_port}",
                file=sys.stderr,
            )
            return 2
        root, release_dir = _prepare_fake_install_root(
            args.fake_install_root, args.fake_version
        )
        gate_result = ID.GateResult(
            armed=True,
            reasons=(),
            env_name=env_name,
            env_source="explicit",
            install_root=root,
            release_dir=release_dir,
            release_version=args.fake_version,
            detail="fenced-rig injected gate (frozen=True, exe under releases/)",
        )
        gate_fn = lambda: gate_result  # noqa: E731
        # The satellite actually runs from the ENV install dir (the worktree,
        # where the fenced .env lives) — that root is "ours" for classification.
        self_install_dir = os.path.abspath(args.env_install_dir)
        execstart = (
            sys.executable,
            "-m",
            "daemon.satellites.satellite_exec",
            "--install-dir",
            self_install_dir,
            "--manifest",
            "fenced",
            "--deployment",
            _FENCED_TOKEN,
        )
    else:
        manifest = M.load_manifest()
        env_name = None
        gate_fn = None
        self_install_dir = None
        execstart = None

    # S9: --db has no default — a non-fenced run must name one explicitly too
    # (argparse exit 2), never fall back to a world-writable path.
    if args.db is None:
        parser.error("--db is required (no default — never a world-writable path)")

    # ── the audit repo (SQLite) ───────────────────────────────────────────
    db_path = os.path.abspath(args.db)
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    engine = create_engine(f"sqlite:///{db_path}")
    # Create ONLY the audit table (the row-level ``create`` — ``metadata``
    # create_all would mint every model module imported by the repository
    # package into a throwaway rig DB).
    SatelliteAuditEvent.__table__.create(engine, checkfirst=True)
    repo = SatelliteAuditRepository(engine)

    deps = default_deps(
        manifest=manifest,
        main_port=args.main_port,
        gate_fn=gate_fn,
    )

    result = asyncio.run(
        satellite_ensure(
            repo=repo,
            manifest=manifest,
            env_name=env_name,
            main_port=args.main_port,
            install_dir=self_install_dir,
            execstart=execstart,
            env_token=env_name,
            proc_root="/proc",
            metrics_env_value=os.environ.get("LIMITS_METRICS_LISTENER_PORT"),
            main_port_raw=args.main_port,
            grace_s=args.grace_s,
            verify_s=args.verify_s,
            deps=deps,
        )
    )

    print(f"[ensure] outcome={result.outcome}")
    print(f"[ensure] detail={_json(result.detail)}")
    _write_rows(repo)
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry
    sys.exit(main())
