"""C7 — Unified Blueprint Trigger Coordinator.

A single chokepoint for all blueprint build enqueuing. Every trigger
surface (manual ``/rebuild``, ``/{blueprint_id}/rebuild``, ``/update``,
``/scan``, the daily maintenance scan, the high-water threshold) MUST
call ``coordinator.try_claim()`` before enqueuing a blueprinter job.
The coordinator guarantees:

* **Atomic project claim** — at most one build per project at a time.
* **Coalescing** — a second claim for the same mode returns the
  in-flight ``job_id`` instead of enqueuing a duplicate.
* **Cross-mode conflict** — a claim for a different mode (e.g.
  ``incremental`` while a ``rebuild`` is in flight, or ``single`` while
  any mode is in flight) returns ``conflict_mode`` so the caller can
  decide (e.g. 409).
* **Terminal release** — the blueprinter calls ``release()`` with its
  ``run_token`` on success/failure/cancel. The token reaches the agent
  in the ``[blueprint-trigger]`` block of the job message.
* **Daemon-side release** — the job-feedback observer releases the
  lease when the blueprinter job terminalizes, so an agent that never
  calls the tool cannot wedge the project.
* **Startup reconciliation** — on daemon start, leases whose backing
  job is gone (or already terminal) are released.
* **Absolute expiry** — a LOST lease (past the TTL, default 180
  minutes, from ``claimed_at``, AND without a live backing job) is
  released by the periodic sweep and is treated as absent by the next
  claim. A lease whose job is still alive is NEVER expired by the TTL
  — the TTL recovers a lost lease, it does not abandon a running one.
  That keep is NOT silent: an aged lease whose job is still alive
  emits a rate-limited WARNING naming the project, the job, the age
  and the TTL (``KEPT_LEASE_WARNING_INTERVAL_MINUTES``, one line per
  project per hour by default), so a wedged lease can never be an
  invisible one.

Supported modes
---------------

The coordinator is mode-string-generic — ``try_claim`` dispatches on
plain string equality (``existing.get("mode") == mode``). Three modes
are in active use:

* ``"rebuild"`` — full project-wide rebuild (``POST /rebuild``).
* ``"incremental"`` — process accumulated pending-experience records
  (``POST /update``).
* ``"single"`` — rebuild exactly ONE blueprint identified by
  ``metadata.blueprint_id`` (``POST /{blueprint_id}/rebuild``).
  Coalesces with itself (deduplicates rapid retries for the same
  project) and conflicts with ``"rebuild"`` / ``"incremental"``. Two
  ``"single"`` triggers for DIFFERENT blueprints coalesce onto the
  first — a known limitation; a per-``(project_id, blueprint_id)``
  lease is a follow-up.

Lease lifecycle
---------------

* **Claim** — on ``try_claim()``, the coordinator atomically acquires
  a lease for the project.
* **Release** — on job completion (success/failure/cancel), the
  blueprinter calls ``release(run_token)``. The token reaches the
  agent in the ``[blueprint-trigger]`` block of the job message.
* **Daemon-side release** — when the blueprinter job terminalizes,
  :class:`~daemon.services.job_feedback_observer.JobFeedbackObserver`
  releases the lease as a safety net (the agent may never call the
  tool).
* **Reconcile** — on daemon startup, ``reconcile_on_startup()`` scans
  for leases whose backing job is gone or already terminal and
  releases them.
* **Expiry (absolute TTL)** — a lease also expires on its own. The
  TTL is measured from the lease's ``claimed_at`` field (the lease
  dict shape is frozen — there is deliberately NO heartbeat field) and
  defaults to 180 minutes, tunable per run via the
  ``BLUEPRINT_LEASE_TTL_MINUTES`` env knob. A LOST lease (past the
  TTL AND without a live backing job) is treated as ABSENT by
  ``try_claim()`` — the next trigger reclaims the project without a
  daemon restart — and is released by the periodic
  ``sweep_expired_leases()`` pass (registered on the maintenance
  registry as ``blueprint_lease_sweep``). A lease whose backing job is
  still ALIVE is never expired by the TTL.

There is no heartbeat and no LLM-dependent renewal: expiry is
absolute and derived from the claim timestamp alone, so a stuck
agent cannot keep a lease alive by accident.

Atomicity
---------

The claim is TOCTOU-safe enough for background-maintenance scale:
an ``asyncio.Lock`` per project serializes the read-check-write
critical section. Blueprint builds are infrequent (a few per day at
most), and the lock is per-project, so unrelated projects never
block each other. The DB row is the durable record; the lock
prevents in-process races between concurrent triggers (e.g. a
``/rebuild`` API call while the daily scan is firing).

.. note::

   Uses per-project ``asyncio.Lock`` for single-daemon coordination.
   DB-level ``ON CONFLICT DO NOTHING`` atomicity is a future enhancement
   for multi-daemon deployments. The current design is safe for the
   single-process deployment model.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, TYPE_CHECKING
from uuid import uuid4

from daemon.repositories.job_queue.models import (
    ACTIVE_ADMISSION_STATES,
    AdmissionState,
)

if TYPE_CHECKING:
    pass  # SQLModelProjectRepository is duck-typed; no import needed at runtime.

logger = logging.getLogger(__name__)


# ── Constants ────────────────────────────────────────────────────────────


#: Metadata key under which the lease dict is stored on the project row.
LEASE_META_KEY = "blueprint_build_lease"


#: Default ABSOLUTE lease TTL, in minutes (3 hours).
#:
#: The TTL is a LAST-RESORT backstop for a LOST lease, not a licence
#: to abandon a running one: a lease whose backing JobItem is still
#: alive (``admission_state`` in ``{queued, active}``) is NEVER expired
#: by the TTL, however old it is (see
#: :meth:`BlueprintTriggerCoordinator._lease_is_lost`).
#:
#: The daemon-side release at job terminalization is immediate, and the
#: 30-minute sweep is near-term. 180 minutes matches the comparable
#: pending-queue lease reaper (``BLUEPRINT_LEASE_REAPER_*_LEASE_MINUTES``)
#: and clears the measured ceiling of a real blueprint rebuild with
#: worker fan-out, so a legitimately long build is never cut short.
#:
#: MEASURED INTERACTION (2026-12-08): the observed blueprint scan
#: interval on the live system is 10-25 h — far longer than this TTL.
#: On its own the TTL would therefore never produce a coalescing
#: window; it would re-claim and enqueue ANOTHER job on every scan.
#: Coalescing is restored by the terminality fix (the
#: ``admission_state`` authority), and the TTL exists ONLY to recover a
#: LOST lease (job gone / job soft-deleted / job terminal). An
#: INDETERMINATE probe does NOT make a lease lost — "I could not look"
#: is not "nothing in flight".
DEFAULT_LEASE_TTL_MINUTES = 180


#: Env knob that overrides :data:`DEFAULT_LEASE_TTL_MINUTES`.
#:
#: Read PER RUN (never cached at import time) — the house convention for
#: operator knobs, so a config change takes effect on the next claim or
#: sweep without a daemon restart.
LEASE_TTL_ENV_VAR = "BLUEPRINT_LEASE_TTL_MINUTES"


#: The interval, in MINUTES, between two AGED-BUT-KEPT lease warnings for
#: the SAME project.
#:
#: WHY THIS EXISTS (bg-claim-gate-parity, commit 8, 2026-12-09). An aged
#: lease whose backing job is still ALIVE is KEPT (the TTL is a lost-lease
#: backstop, not a licence to abandon a running build). Before this
#: constant the keep path was SILENT: the lease stayed held forever and
#: NOTHING reported it. A silent keep is not acceptable in a lane about
#: visibility, so the keep path now emits a WARNING.
#:
#: THE RATE LIMITER IS WHAT MAKES THE HOT PATH SAFE. The keep path is
#: inside :meth:`BlueprintTriggerCoordinator._lease_is_lost`, which EVERY
#: caller passes through — including the HOT paths
#: (:meth:`BlueprintTriggerCoordinator.try_claim` on every trigger and
#: :meth:`BlueprintTriggerCoordinator.is_active` on every poll). Without a
#: limiter those hot paths would emit one WARNING per call, forever. The
#: limiter bounds the emission to at most ONE line per project per
#: interval, so the hot path pays a dict lookup and the operator still
#: gets a periodic "this lease is aged and being kept" signal.
KEPT_LEASE_WARNING_INTERVAL_MINUTES = 60


#: How many times the daemon-side release (B5's self-guard) probes the
#: backing job's terminality before it refuses.
#:
#: WHY A RETRY (bg-claim-gate-parity, commit 9, 2026-12-09): the
#: observer commits the JobItem's terminal transition and THEN calls the
#: release, so a probe that lands inside that window reads the row as
#: still ALIVE and would refuse a legitimate release. The retry is
#: BOUNDED — a genuinely alive job costs a bounded delay and is then
#: REFUSED (fail-closed); the guard never waits for a verdict it cannot
#: get.
RELEASE_GUARD_PROBE_ATTEMPTS = 3


#: The delay between the guard's probes, in seconds.
RELEASE_GUARD_PROBE_DELAY_SECONDS = 0.1
RELEASE_GUARD_PROBE_TIMEOUT_SECONDS = 5.0



#: The per-project rate limiter for the aged-but-kept lease WARNING.
#:
#: Module-level (the house's module-global pattern — the same shape as
#: ``daemon/services/background_admission.py``'s cache): the limiter
#: belongs to the PROCESS, not to a coordinator instance, so a daemon
#: that rebuilds the coordinator (or a test that builds several) cannot
#: lose the "already warned" state and re-emit on every call.
#:
#: Keyed by ``project_id``; the value is the monotonic timestamp of the
#: last emission for that project.
_KEPT_LEASE_WARNING_LOCK = threading.Lock()
_KEPT_LEASE_WARNING_LAST: dict[str, float] = {}


def _monotonic_now() -> float:
    """Return the monotonic clock reading (seconds).

    A separate seam so the rate limiter can be driven deterministically
    in tests without touching the process-wide clock.
    """
    return time.monotonic()


def reset_kept_lease_warning_state() -> None:
    """Clear the aged-but-kept warning rate-limiter state (TEST-ONLY).

    The limiter is module-global (see
    :data:`_KEPT_LEASE_WARNING_LAST`), so a test that asserts the
    "one warning per interval" behaviour must be able to start from a
    clean slate. Production code never calls this.
    """
    with _KEPT_LEASE_WARNING_LOCK:
        _KEPT_LEASE_WARNING_LAST.clear()


def _kept_lease_warning_due(project_id: str, now: float) -> bool:
    """Return True when the aged-but-kept warning may be emitted.

    The limiter is PER PROJECT: one project's noisy lease must not
    silence another project's warning. At most ONE emission per project
    per :data:`KEPT_LEASE_WARNING_INTERVAL_MINUTES`.

    The map is pruned when it grows past a small bound (the number of
    projects is bounded in practice, but a daemon that churns through
    many projects must not accumulate dead entries forever).
    """
    interval_seconds = KEPT_LEASE_WARNING_INTERVAL_MINUTES * 60.0
    with _KEPT_LEASE_WARNING_LOCK:
        last = _KEPT_LEASE_WARNING_LAST.get(project_id)
        if last is not None and (now - last) < interval_seconds:
            return False
        if len(_KEPT_LEASE_WARNING_LAST) > 256:
            for key, stamp in list(_KEPT_LEASE_WARNING_LAST.items()):
                if (now - stamp) >= interval_seconds:
                    del _KEPT_LEASE_WARNING_LAST[key]
        _KEPT_LEASE_WARNING_LAST[project_id] = now
        return True



#: The canonical terminal set for a queue job, in the four-value
#: ``AdmissionState`` vocabulary that ``job_queue_items.admission_state``
#: actually stores.
#:
#: ``admission_state`` has been the sole write authority since Phase 4/5
#: and the legacy ``JobStatus`` enum was removed in Phase 7b. A
#: ``JobItem`` therefore carries NEITHER ``status`` NOR ``state`` — the
#: ONLY field that says whether a job is finished is ``admission_state``
#: (plus the advisory ``terminal_reason``, which can be NULL on a
#: terminal row and is therefore NOT consulted).
TERMINAL_ADMISSION_STATES: frozenset[str] = frozenset(
    {AdmissionState.DONE.value, AdmissionState.DEAD.value}
)

#: The non-terminal admission states — the job still holds its slot, so
#: the build lease must be kept. Sourced from the canonical
#: ``ACTIVE_ADMISSION_STATES`` constant so the set is spelled once.
LIVE_ADMISSION_STATES: frozenset[str] = frozenset(ACTIVE_ADMISSION_STATES)


def _lease_ttl_minutes() -> int:
    """Return the configured lease TTL in minutes.

    Read from the environment on EVERY call (per-run read, never cached).
    A malformed or non-positive value falls back to
    :data:`DEFAULT_LEASE_TTL_MINUTES` — an operator typo must not take
    the lease lane down, and a zero TTL would release every lease on
    the next claim.
    """
    raw = os.environ.get(LEASE_TTL_ENV_VAR)
    if raw is None or raw.strip() == "":
        return DEFAULT_LEASE_TTL_MINUTES
    try:
        value = int(raw.strip())
    except (TypeError, ValueError):
        logger.warning(
            "C7: %s=%r is not an integer — using the default %s minutes",
            LEASE_TTL_ENV_VAR, raw, DEFAULT_LEASE_TTL_MINUTES,
        )
        return DEFAULT_LEASE_TTL_MINUTES
    if value <= 0:
        logger.warning(
            "C7: %s=%r is not positive — using the default %s minutes",
            LEASE_TTL_ENV_VAR, raw, DEFAULT_LEASE_TTL_MINUTES,
        )
        return DEFAULT_LEASE_TTL_MINUTES
    return value


def _utcnow_iso() -> str:
    """Return current UTC time as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()


# ── Result dataclass ────────────────────────────────────────────────────


@dataclass
class ClaimResult:
    """Outcome of :meth:`BlueprintTriggerCoordinator.try_claim`.

    Attributes:
        claimed: True only when this caller acquired the lease.
        job_id: The ``job_id`` the caller should enqueue. Equals the
            caller's own ``job_id`` on a fresh claim; equals the
            in-flight job's id on a coalesce.
        coalesced: True when an active build of the same mode was
            found; caller should NOT enqueue.
        conflict_mode: Set when a build of a different mode is in
            flight; caller should reject with HTTP 409 or equivalent.
        run_token: The opaque lease token; the caller (the blueprinter
            job) must pass this back to ``release()``.
    """

    claimed: bool
    job_id: str | None = None
    coalesced: bool = False
    conflict_mode: str | None = None
    run_token: str | None = None


# ── Coordinator ─────────────────────────────────────────────────────────


class BlueprintTriggerCoordinator:
    """C7 unified trigger coordinator for ALL blueprint build enqueuing.

    Five trigger surfaces MUST go through ``try_claim()`` before
    enqueuing a blueprinter job:

    1. Manual ``/rebuild``
    2. Manual ``/update``
    3. ``/scan`` (manual smart scan)
    4. Daily maintenance (:class:`BlueprintScanService`)
    5. High-water threshold trigger

    Args:
        project_repository: The :class:`SQLModelProjectRepository`
            instance. Must expose ``get_metadata``, ``set_metadata``,
            ``delete_metadata``, and ``list_projects``.
        job_queue_service: Optional. Used only by
            :meth:`reconcile_on_startup` to check whether a leased
            ``job_id`` is still alive in the queue. May be ``None``
            for unit tests; reconciliation then treats every lease as
            orphaned.
    """

    def __init__(self, project_repository: Any, job_queue_service: Any = None) -> None:
        self._project_repository = project_repository
        self._job_queue_service = job_queue_service
        # Per-project asyncio.Lock. Lazily created on first claim so we
        # don't pay memory for projects we'll never see.
        self._locks: dict[str, asyncio.Lock] = {}
        self._locks_guard = asyncio.Lock()

    # ── Lock management ─────────────────────────────────────────────

    async def _get_lock(self, project_id: str) -> asyncio.Lock:
        """Return (or create) the per-project claim lock."""
        # Fast path: avoid the guard for already-known projects.
        lock = self._locks.get(project_id)
        if lock is not None:
            return lock
        async with self._locks_guard:
            lock = self._locks.get(project_id)
            if lock is None:
                lock = asyncio.Lock()
                self._locks[project_id] = lock
            return lock

    def set_job_queue_service(self, service: Any) -> None:
        """Late-bind the JobQueueService (manager wiring)."""
        self._job_queue_service = service

    # ── Lease helpers ────────────────────────────────────────────────

    def _read_lease(self, project_id: str) -> dict[str, Any] | None:
        """Read the lease dict from project metadata (sync)."""
        try:
            value = self._project_repository.get_metadata(
                project_id, LEASE_META_KEY,
            )
        except Exception as exc:
            # A malformed metadata value should not crash the claim.
            logger.warning(
                "C7: failed to read lease for project %s: %s",
                project_id, exc,
            )
            return None
        if not isinstance(value, dict):
            return None
        return value

    def _write_lease(self, project_id: str, lease: dict[str, Any]) -> None:
        """Persist the lease dict to project metadata (sync)."""
        self._project_repository.set_metadata(
            project_id, LEASE_META_KEY, lease,
        )

    def _delete_lease(self, project_id: str) -> None:
        """Remove the lease dict from project metadata (sync)."""
        try:
            self._project_repository.delete_metadata(
                project_id, LEASE_META_KEY,
            )
        except Exception as exc:
            logger.warning(
                "C7: failed to delete lease for project %s: %s",
                project_id, exc,
            )

    # ── try_claim ────────────────────────────────────────────────────

    async def try_claim(
        self,
        project_id: str,
        mode: str,
        job_id: str,
    ) -> ClaimResult:
        """Atomically acquire (or coalesce onto) the project's build lease.

        A lease is "active" if it exists, has not been released, and is
        not past the absolute TTL. An EXPIRED lease is treated as
        ABSENT: it is dropped and a fresh lease is claimed, so a leaked
        lease self-heals at the next trigger WITHOUT a daemon restart.

        There is no heartbeat — expiry is absolute and derived from the
        lease's ``claimed_at`` field.

        Args:
            project_id: Project whose blueprint set is being built.
            mode: ``"rebuild"``, ``"incremental"``, or ``"single"``.
                ``"single"`` is a third valid mode that targets one
                specific blueprint (via ``metadata.blueprint_id``) for
                a focused rebuild — it coalesces with itself and
                conflicts with ``"rebuild"`` / ``"incremental"``. The
                coordinator is mode-string-generic; the lease semantics
                are uniform across all three.
            job_id: The caller-chosen UUID for the would-be blueprinter
                job. Echoed back as ``ClaimResult.job_id`` on a fresh
                claim; preserved for caller-side correlation.

        Returns:
            :class:`ClaimResult` — see its docstring for the three
            outcomes (claimed, coalesced, conflict).
        """
        lock = await self._get_lock(project_id)
        async with lock:
            existing = self._read_lease(project_id)

            # Case 0: a LOST lease is treated as absent — drop it and
            # fall through to a fresh claim. This is what makes a
            # leaked lease self-heal without a daemon restart.
            #
            # "LOST" means past the TTL AND without a live backing job
            # (:meth:`_lease_is_lost`). A lease whose job is still
            # running is NEVER dropped here, however old it is: the
            # next trigger must COALESCE onto the outstanding build
            # instead of enqueuing a second one.
            if existing is not None and await self._lease_is_lost(
                project_id, existing
            ):
                logger.info(
                    "C7: lease for project %s is LOST (past the %s-minute "
                    "TTL, no live job) — reclaiming",
                    project_id, _lease_ttl_minutes(),
                    existing.get("claimed_at"),
                )
                self._delete_lease(project_id)
                existing = None

            # Case 1: no lease → fresh claim.
            if existing is None:
                now = _utcnow_iso()
                run_token = str(uuid4())
                lease = {
                    "run_token": run_token,
                    "job_id": job_id,
                    "mode": mode,
                    "claimed_at": now,
                }
                self._write_lease(project_id, lease)
                logger.info(
                    "C7: claimed %s lease for project %s (job=%s, token=%s)",
                    mode, project_id, job_id, run_token,
                )
                return ClaimResult(
                    claimed=True,
                    job_id=job_id,
                    run_token=run_token,
                )

            # Case 2: active lease, same mode → coalesce.
            if existing.get("mode") == mode:
                return ClaimResult(
                    claimed=False,
                    job_id=existing.get("job_id"),
                    coalesced=True,
                )

            # Case 3: active lease, different mode → conflict.
            return ClaimResult(
                claimed=False,
                conflict_mode=existing.get("mode"),
            )

    # ── release ──────────────────────────────────────────────────────

    async def release(self, project_id: str, run_token: str) -> bool:
        """Release the lease if the token matches.

        Returns False when the lease is absent or owned by a different
        token (the caller is not the current lease holder).
        """
        lock = await self._get_lock(project_id)
        async with lock:
            existing = self._read_lease(project_id)
            if existing is None:
                return False
            if existing.get("run_token") != run_token:
                return False
            self._delete_lease(project_id)
            logger.info(
                "C7: released lease for project %s (job=%s)",
                project_id, existing.get("job_id"),
            )
            return True

    async def release_by_job(
        self, project_id: str, job_id: str, *, actor: str = "unknown-caller",
    ) -> bool:
        """Release the lease when it NAMES ``job_id`` (token-agnostic).

        THE DAEMON-SIDE RELEASE SEAM. The agent-side :meth:`release`
        keeps its ``run_token`` check (a stale token must never free a
        later lease). The DAEMON cannot rely on the token: each stranded
        build job carries a ``run_token`` minted at ITS OWN scan time, and
        a later scan mints a NEW token, so an admitted stranded job's
        token will never match the live lease. A token-keyed release then
        returns False on the mismatch and leaves the lease pinning the
        terminalized job pinned forever. Keying the daemon release on the
        lease's ``job_id`` releases exactly the lease that NAMES the
        terminalized job — regardless of its token — while a lease naming
        a DIFFERENT job is untouched.

        With the liveness/"zombie" arm WITHDRAWN (2026-12-08), this
        daemon-side, job-keyed release is the ONLY remaining cure for a
        lease whose job is alive-but-stale-tokened: it fires the instant
        that job terminalizes.

        THE SELF-GUARD (bg-claim-gate-parity, commit 9, 2026-12-09 — the
        B5 close). This method BYPASSES the TTL-age test AND the
        terminality test by design — it is the "the job is done, free the
        lease now" seam — and until this commit the ONLY thing standing
        between it and a wrong release was CALL-SITE DISCIPLINE (the
        observer's two call sites). A call-site discipline is not a
        guard: any future caller (or a caller that fires before the
        terminalization commits) releases a lease whose job is STILL
        RUNNING — and a released lease lets the next scan enqueue a
        DUPLICATE build of a live project.

        So the release now REQUIRES the backing job to be TERMINAL
        (:meth:`_job_is_terminal` is ``True``): a job that is ALIVE
        (``False``) is REFUSED, and an INDETERMINATE probe (``None`` —
        the queue raised, no usable API, an unrecognised state) is
        REFUSED as well ("I could not look" never licenses an actuating
        decision — the house guideline
        ``guideline-fail-closed-census-gate``).

        THE OBSERVER'S TERMINALIZATION CALL CAN RACE THIS PROBE. The
        observer commits the JobItem's terminal transition and THEN calls
        this method; a probe that observed the row before that commit
        was visible would read it as still ALIVE and refuse a legitimate
        release. The guard therefore PROBES A FEW TIMES (bounded retry,
        :data:`RELEASE_GUARD_PROBE_ATTEMPTS` /
        :data:`RELEASE_GUARD_PROBE_DELAY_SECONDS`) before it refuses. If
        the job is still not terminal after the retries, the release is
        REFUSED (fail-closed) and the refusal is logged at WARNING with
        the ACTOR — the lease stays held, which is CORRECT for a job
        that is genuinely still running (the lost-lease TTL path is the
        backstop once the job is gone or terminal).

        Args:
            project_id: The project whose lease is released.
            job_id: The job the lease must NAME.
            actor: Who is asking for the release (the caller's identity,
                logged on a refusal). The observer passes
                ``"job-feedback-observer"``.

        Returns False when the lease is absent, names another job, or the
        backing job is not (yet) terminal.
        """
        lock = await self._get_lock(project_id)
        async with lock:
            existing = self._read_lease(project_id)
            if existing is None:
                return False
            if not job_id or existing.get("job_id") != job_id:
                return False
            try:
                verdict = await asyncio.wait_for(
                    self._probe_job_terminality(job_id),
                    timeout=RELEASE_GUARD_PROBE_TIMEOUT_SECONDS,
                )
            except asyncio.TimeoutError:
                logger.warning(
                    "C7: release_by_job probe TIMED OUT for job %s "
                    "(held the per-project lock for %s s) — treating as "
                    "INDETERMINATE, keeping lease",
                    job_id,
                    RELEASE_GUARD_PROBE_TIMEOUT_SECONDS,
                )
                verdict = None
            if verdict is not True:
                logger.warning(
                    "C7: REFUSING the daemon-side lease release for project "
                    "%s (job=%s, actor=%s): the backing job is %s — a lease "
                    "whose job is not terminal must NOT be released (the "
                    "release would let the next scan enqueue a DUPLICATE "
                    "build). The lease stays held; the lost-lease TTL path "
                    "is the backstop once the job is gone or terminal.",
                    project_id,
                    job_id,
                    actor,
                    "ALIVE" if verdict is False else "INDETERMINATE",
                )
                return False
            self._delete_lease(project_id)
            logger.info(
                "C7: released lease for project %s by job_id=%s "
                "(token-%s..., actor=%s)",
                project_id,
                job_id,
                str(existing.get("run_token") or "")[:8],
                actor,
            )
            return True

    async def _probe_job_terminality(self, job_id: str) -> bool | None:
        """Probe the job's terminality for the release guard (bounded retry).

        Returns the tri-state of :meth:`_job_is_terminal` (``True`` =
        terminal / gone / soft-deleted, ``False`` = alive, ``None`` =
        indeterminate).

        THE RETRY absorbs the observer's terminalization race: the
        observer commits the JobItem's terminal transition and THEN
        calls the release, so a probe that lands inside that window
        reads the row as still ALIVE. The retry re-reads a few times
        before the caller refuses.

        The retry is BOUNDED (:data:`RELEASE_GUARD_PROBE_ATTEMPTS`
        attempts, :data:`RELEASE_GUARD_PROBE_DELAY_SECONDS` apart): a
        genuinely alive job costs a bounded delay and is then REFUSED —
        the guard never waits for a verdict it cannot get.

        Never raises: a raising probe is INDETERMINATE (``None``), and
        the caller refuses on ``None``.
        """
        verdict: bool | None = None
        for attempt in range(RELEASE_GUARD_PROBE_ATTEMPTS):
            try:
                verdict = await self._job_is_terminal(job_id)
            except Exception as exc:  # noqa: BLE001 — indeterminate, never raises
                logger.warning(
                    "C7: queue probe failed for job %s: %s", job_id, exc,
                )
                verdict = None
            if verdict is True:
                return True
            if attempt + 1 < RELEASE_GUARD_PROBE_ATTEMPTS:
                await asyncio.sleep(RELEASE_GUARD_PROBE_DELAY_SECONDS)
        return verdict

    # ── is_active ────────────────────────────────────────────────────

    async def is_active(self, project_id: str, mode: str | None = None) -> bool:
        """Return True if a lease exists for ``project_id``.

        A LOST lease does not count as active — it is treated as
        absent, exactly as :meth:`try_claim` treats it (a lease that
        cannot block a claim must not report itself as blocking). "LOST"
        means past the TTL AND without a live backing job
        (:meth:`_lease_is_lost`): a lease whose job is still running
        stays active however old it is.

        When ``mode`` is provided, only leases matching that mode count
        (an ``incremental`` lease does not satisfy a ``rebuild``
        query).
        """
        existing = self._read_lease(project_id)
        if existing is None:
            return False
        if await self._lease_is_lost(project_id, existing):
            return False
        if mode is not None and existing.get("mode") != mode:
            return False
        return True

    # ── expiry ───────────────────────────────────────────────────────

    def _lease_is_expired(self, lease: dict[str, Any]) -> bool:
        """Return True when the lease is older than the absolute TTL.

        PURE AGE CHECK — unchanged from ``fa2935f14``. It says nothing
        about whether the lease's backing job is still running; use
        :meth:`_lease_is_lost` for the "may this lease be treated as
        absent?" question.

        The TTL is measured from the lease's ``claimed_at`` field — the
        lease dict shape is frozen (there is deliberately NO heartbeat
        field), so the claim timestamp is the only clock the lease
        carries. No LLM-dependent renewal is involved.

        A lease whose ``claimed_at`` is missing or unparsable is treated
        as NOT expired: expiry frees a build slot, so the unprovable
        case keeps the lease (the startup reconciliation and the
        job-aware sweep still free it).
        """
        claimed_at = lease.get("claimed_at")
        if not claimed_at:
            return False
        try:
            claimed = datetime.fromisoformat(str(claimed_at))
        except (TypeError, ValueError):
            logger.warning(
                "C7: lease claimed_at=%r is unparsable — treating the "
                "lease as live", claimed_at,
            )
            return False
        if claimed.tzinfo is None:
            claimed = claimed.replace(tzinfo=timezone.utc)
        ttl_minutes = _lease_ttl_minutes()
        age_seconds = (datetime.now(timezone.utc) - claimed).total_seconds()
        return age_seconds > ttl_minutes * 60

    @staticmethod
    def _lease_age_minutes(lease: dict[str, Any]) -> float | None:
        """Return the lease's AGE in minutes, or ``None`` when unknowable.

        The age is measured from the lease's ``claimed_at`` field — the
        same clock :meth:`_lease_is_expired` uses, so the number quoted
        in the aged-but-kept warning and the expiry decision can never
        disagree.

        ``None`` means "the age could not be read" (no ``claimed_at``,
        or an unparsable one). The caller then quotes ``age=unknown``
        rather than a fabricated number — the house rule is that an
        unprovable number is worse than no number.
        """
        claimed_at = lease.get("claimed_at")
        if not claimed_at:
            return None
        try:
            claimed = datetime.fromisoformat(str(claimed_at))
        except (TypeError, ValueError):
            return None
        if claimed.tzinfo is None:
            claimed = claimed.replace(tzinfo=timezone.utc)
        return (
            datetime.now(timezone.utc) - claimed
        ).total_seconds() / 60.0

    async def _lease_is_lost(
        self, project_id: str, lease: dict[str, Any],
    ) -> bool:
        """Return True when the lease may be treated as ABSENT.

        TWO conditions, ANDed:

        1. the lease is past the absolute TTL (the pure age check,
           :meth:`_lease_is_expired`), AND
        2. its backing job is GONE — the :meth:`_job_is_terminal`
           tri-state says ``True`` (terminal / soft-deleted / gone).

        A LIVE job (``admission_state`` in ``{queued, active}``) makes
        the verdict ``False``: the lease is NOT lost, however old it is.

        An INDETERMINATE verdict (``None`` — the queue raised, the
        service exposes no usable API, or the row carries an
        unrecognised state) ALSO keeps the lease: "I could not look"
        is NOT "nothing in flight". The house guideline
        ``guideline-fail-closed-census-gate`` is directly on point —
        *"Neither instrument is ever allowed to turn 'I could not look'
        into 'nothing in flight'."* A failed probe must never license
        an actuating decision.

        WHY (leader ruling, 2026-12-08): "THE LEASE MUST NOT BE EXPIRED
        WHILE ITS JOB IS STILL ALIVE. The TTL is a backstop for a LOST
        lease, not a licence to abandon a running one." The observed
        blueprint scan interval on the live system is 10-25 h, far longer
        than the 180-minute TTL: expiring a lease whose job is still
        alive would re-claim and enqueue ANOTHER job on every scan —
        the very accumulation the terminality fix removes. The TTL
        therefore only recovers a LOST lease (job row gone / job
        soft-deleted / job terminal). An INDETERMINATE probe — including
        a no-queue-service read (R2) — does NOT recover a lease.

        R2 — NO QUEUE SERVICE IS INDETERMINATE ⇒ KEEP. With no service
        to ask, the reading is "I could not look", which must NOT license
        a release. The pre-R2 code returned ``True`` here (aging the lease
        out with no queue wired) — that arm was fail-OPEN and is DROPPED.

        R3 — UNKNOWN ⇒ KEEP. Every INDETERMINATE arm (the queue raised,
        the service exposes no usable API, the row carries an
        unrecognised state) keeps the lease. The house guideline
        ``guideline-fail-closed-census-gate`` governs every arm —
        *"Neither instrument is ever allowed to turn 'I could not look'
        into 'nothing in flight'."*

        THE TTL IS LOST-LEASE-ONLY. Leader ruling (2026-12-08): "THE
        LEASE MUST NOT BE EXPIRED WHILE ITS JOB IS STILL ALIVE." "LOST"
        means the backing job is demonstrably TERMINAL, SOFT-DELETED or
        GONE — NEVER merely because the lease is aged on a LIVE job. (A
        liveness/"zombie" arm was PROPOSED and WITHDRAWN: a background
        build is claimed only when the fleet is idle, so a
        dispatched-but-unclaimed background task is observationally
        indistinguishable from a wedge — expiring on that shape would
        duplicate a live build. The lease seam does NOT author liveness;
        it would CONSUME a boot-recovery class-1c verdict, which does not
        exist yet, so an aged lease on a live background-lane task is
        KEPT.)

        The liveness verdict comes from the SAME authority as the
        terminality fix — :meth:`_job_is_terminal` — so there is never
        a second notion of "is this job still running" in this module.
        """
        if not self._lease_is_expired(lease):
            return False  # Inside the TTL — never lost.
        job_id = lease.get("job_id")
        if not job_id:
            # No job id at all -> nothing to probe -> the lease is lost.
            return True
        if self._job_queue_service is None:
            # R2: no queue to consult -> INDETERMINATE. "I could not
            # look" is NOT "nothing in flight" -> KEEP the lease.
            self._warn_aged_lease_kept(
                project_id, lease, job_id, reason="NO-QUEUE-SERVICE",
            )
            return False
        probe_exc = None
        try:
            verdict = await self._job_is_terminal(job_id)
        except Exception as exc:  # noqa: BLE001 — indeterminate, never raises
            probe_exc = exc
            verdict = None
        if verdict is False:
            # The job is ALIVE -> the lease is not lost, however old.
            self._warn_aged_lease_kept(
                project_id, lease, job_id, reason="ALIVE",
            )
            return False
        if verdict is None:
            # INDETERMINATE -> "I could not look" is NOT "nothing in
            # flight". Keep the lease.
            reason = "PROBE-RAISED" if probe_exc is not None else "INDETERMINATE"
            self._warn_aged_lease_kept(
                project_id, lease, job_id, reason=reason, exc=probe_exc,
            )
            return False
        # True (terminal / soft-deleted / gone) -> the TTL may fire and
        # the lease may be treated as absent.
        return True

    def _warn_aged_lease_kept(
        self, project_id: str, lease: dict[str, Any], job_id: str,
        *, reason: str = "ALIVE", exc: Exception | None = None,
    ) -> None:
        """Warn (rate-limited) that an AGED lease is being KEPT.

        THE VISIBILITY SEAM (bg-claim-gate-parity, commit 8, 2026-12-09).
        The keep path — an aged lease whose backing job is ALIVE,
        INDETERMINATE, NO-QUEUE-SERVICE, or whose probe RAISED — was
        SILENT: the lease stayed held, the project stayed blocked, and
        NOTHING said so. In a lane whose purpose is to END INVISIBLE
        STARVATION, a silent keep is the worst possible outcome, so the
        keep path now emits a WARNING naming the PROJECT, the JOB, the
        lease's AGE, the TTL and the REASON (one of ALIVE,
        INDETERMINATE, NO-QUEUE-SERVICE, PROBE-RAISED) for all three
        aged arms, not only the ALIVE case.

        RATE-LIMITED PER PROJECT
        (:data:`KEPT_LEASE_WARNING_INTERVAL_MINUTES`). The limiter is
        what makes the emission safe on the HOT paths
        (:meth:`try_claim` and :meth:`is_active` both pass through
        :meth:`_lease_is_lost`), which would otherwise log on EVERY
        call. The limiter bounds the noise to one line per project per
        interval while keeping the signal alive for a genuinely stuck
        lease.

        The age is quoted from the lease's OWN ``claimed_at`` (the same
        clock the expiry decision used), so the number in the log and
        the decision that produced it can never disagree.

        Never raises: a warning must not break a claim.
        """
        try:
            ttl_minutes = _lease_ttl_minutes()
            age_minutes = self._lease_age_minutes(lease)
            if not _kept_lease_warning_due(project_id, _monotonic_now()):
                return
            logger.warning(
                "C7: AGED lease KEPT for project %s (job=%s, age=%s, "
                "ttl=%s min, reason=%s) — the backing job is %s, so the "
                "TTL does not release it; the lease stays held until the "
                "job terminalizes (rate-limited to one line per %s min)%s",
                project_id,
                job_id,
                (
                    f"{age_minutes:.1f} min"
                    if age_minutes is not None
                    else "unknown"
                ),
                ttl_minutes,
                reason,
                reason,
                KEPT_LEASE_WARNING_INTERVAL_MINUTES,
                (f" (probe error: {exc})" if exc is not None else ""),
            )
        except Exception as exc:  # noqa: BLE001 — a warning never breaks a claim
            logger.warning(
                "C7: failed to emit the aged-lease-kept warning for "
                "project %s: %s",
                project_id,
                exc,
            )

    async def _maybe_release_expired(
        self, project_id: str, lease: dict[str, Any],
    ) -> bool:
        """Release the lease on ``project_id`` if it is LOST.

        Returns True when a release happened.

        "LOST" = past the absolute TTL AND without a live backing job
        (:meth:`_lease_is_lost`). A lease whose job is still running is
        KEPT, however old it is — the TTL is a backstop for a lost
        lease, not a licence to abandon a running build.

        TOCTOU safety mirrors :meth:`_maybe_release_orphaned`: the
        lease snapshot observed by the outer scan is re-read under the
        per-project lock and the ``run_token`` is compared, so a
        concurrent ``try_claim`` that replaced the lease is never
        deleted.
        """
        lock = await self._get_lock(project_id)
        async with lock:
            existing = self._read_lease(project_id)
            if existing is None:
                return False  # Lease absent — nothing to release
            # The concurrent try_claim may have already replaced it.
            if existing.get("run_token") != lease.get("run_token"):
                return False  # Lease replaced concurrently — keep the new lease
            if not await self._lease_is_lost(project_id, existing):
                # Still inside the TTL, or the backing job is still
                # alive — keep the lease.
                return False
            self._delete_lease(project_id)
            if not existing.get("job_id"):
                logger.warning(
                    "C7: released lost lease for project %s (job=%s — the "
                    "lease had no job_id; malformed/legacy, so this release "
                    "is a WARNING not an INFO) (claimed_at=%s)",
                    project_id, existing.get("job_id"),
                    existing.get("claimed_at"),
                )
            else:
                logger.info(
                    "C7: released lost lease for project %s (job=%s, "
                    "claimed_at=%s)",
                    project_id, existing.get("job_id"),
                    existing.get("claimed_at"),
                )
            return True

    # ── periodic sweep ───────────────────────────────────────────────

    async def sweep_expired_leases(self) -> int:
        """Release leases that are past the TTL or whose job is gone.

        Two legs:

        * **TTL leg** — the lease is past the absolute TTL AND its
          backing job is GONE (:meth:`_lease_is_lost`). This is
          the backstop for a LOST lease (the agent never called the
          tool AND the job never terminalized, or the job row is gone,
          or the job row was soft-deleted). A lease whose job is still
          running is NOT released by this leg, however old it is — and
          neither is a lease whose probe came back INDETERMINATE.
        * **Job-aware leg** — the backing job is gone or already
          terminal. This reuses the existing tri-state
          :meth:`_maybe_release_orphaned` machinery (which holds the
          per-project lock and the ``run_token`` re-check TOCTOU
          guard).

        Registered on the maintenance registry as
        ``blueprint_lease_sweep`` (every 30 minutes).

        Returns the count of leases released.
        """
        released = 0
        # The full-project DB scan is the expensive sync operation; keep
        # it off the event loop (same shape as reconcile_on_startup).
        entries = await asyncio.to_thread(self._iter_projects_with_lease)
        for project_id, lease in entries:
            try:
                if await self._maybe_release_expired(project_id, lease):
                    released += 1
                    continue
                # Not expired — the job-aware leg. With no queue to
                # consult the verdict is UNKNOWN, and the tri-state
                # contract keeps the lease (R2 — the SAME read at the
                # startup reconciliation, where the no-service arm is
                # ALSO indeterminate now).
                if self._job_queue_service is None:
                    continue
                if await self._maybe_release_orphaned(project_id, lease):
                    released += 1
            except Exception as exc:
                # One bad project must not abort the whole pass.
                logger.warning(
                    "C7: lease sweep failed for project %s: %s",
                    project_id, exc,
                )
        if released:
            logger.info(
                "C7: lease sweep released %d lease(s)", released,
            )
        return released

    # ── reconciliation ──────────────────────────────────────────────

    async def reconcile_on_startup(self) -> int:
        """Release LOST leases on the first boot (R2).

        The first boot after a promote is the GUARANTEED-DUE pass: the
        wedged leases this lane exists for are the exact trigger, and
        waiting for the 30-minute maintenance sweep would leave the
        project blocked for up to half an hour after every restart. The
        pass therefore applies the SAME lost-lease (TTL-aged, job GONE)
        evaluation the sweep does via :meth:`_maybe_release_expired`,
        before the job-aware (:meth:`_maybe_release_orphaned`) leg.

        For each project with a lease:

        * If the lease is LOST (:meth:`_lease_is_lost` — past the TTL
          AND its job GONE / soft-deleted / terminal), release it.
          THE TWO-LINE BOOT GUARD —
          ``if await self._maybe_release_expired(...): released += 1;
          continue`` — is what makes the boot pass apply the TTL
          evaluation at all.
        * Otherwise ask the queue whether ``job_id`` is still active. If
          the job is unknown or in a terminal state, release.
        * If ``_job_queue_service`` is None the probe is INDETERMINATE and
          the lease is KEPT (R2 — "I could not look" never licenses a
          release).

        A LIVE job's lease is NEVER expired here (the TTL is LOST-LEASE
        ONLY). Returns the count of leases released.
        """
        released = 0
        # This full-project DB scan is the expensive sync operation; keep it
        # off the event loop. Single-row lease operations remain inline.
        entries = await asyncio.to_thread(self._iter_projects_with_lease)
        for project_id, lease in entries:
            try:
                # R2 — the boot pass ALSO applies the lost-lease (TTL)
                # evaluation; the sweep is not the only path.
                if await self._maybe_release_expired(project_id, lease):
                    released += 1
                    continue
                if not await self._maybe_release_orphaned(project_id, lease):
                    continue
                released += 1
            except Exception as exc:
                # One bad project must not abort the whole pass.
                logger.warning(
                    "C7: reconcile failed for project %s: %s",
                    project_id, exc,
                )
        if released:
            logger.info(
                "C7: startup reconciliation released %d orphaned lease(s)",
                released,
            )
        return released

    # ── internal helpers ─────────────────────────────────────────────

    def _iter_projects_with_lease(self) -> list[tuple[str, dict[str, Any]]]:
        """Yield ``(project_id, lease_dict)`` for projects holding a lease.

        We can't filter by metadata in SQL without an extra join, and
        the project count is bounded enough that listing all projects
        and probing each one is acceptable for startup reconciliation.

        The ``lease_dict`` snapshot is the one reconciliation will
        compare against after re-reading inside the per-project
        lock. If a concurrent ``try_claim`` replaces the lease between
        this scan and the locked re-read, the ``run_token`` mismatch
        prevents us from deleting the new lease.
        """
        try:
            projects = self._project_repository.list_projects(limit=10_000)
        except Exception as exc:
            logger.warning("C7: list_projects failed: %s", exc)
            return []
        out: list[tuple[str, dict[str, Any]]] = []
        for p in projects:
            pid = getattr(p, "project_id", None)
            if not pid:
                continue
            try:
                lease = self._project_repository.get_metadata(pid, LEASE_META_KEY)
            except Exception:
                continue
            if isinstance(lease, dict) and lease:
                out.append((pid, lease))
        return out

    async def _maybe_release_orphaned(
        self, project_id: str, lease: dict[str, Any],
    ) -> bool:
        """Release the lease on ``project_id`` if its job is gone/terminal.

        Returns True when a release happened. Tri-state from
        :meth:`_job_is_terminal` (True = terminal, False = active,
        None = unknown) controls the outcome — on ``None`` we keep
        the lease (an operator can clear it manually, or the next
        daemon restart will retry reconciliation).

        TOCTOU safety: ``lease`` is the snapshot observed by the
        outer scan (before we acquired the per-project lock). After
        acquiring the lock we re-read the lease; if a concurrent
        ``try_claim`` has already replaced it (different
        ``run_token``) we leave the new lease alone. Without this
        guard, a reconcile racing with a fresh claim could delete the
        just-claimed lease.
        """
        lock = await self._get_lock(project_id)
        async with lock:
            existing = self._read_lease(project_id)
            if existing is None:
                return False  # Lease absent — nothing to release
            # The concurrent try_claim may have already replaced it.
            if existing.get("run_token") != lease.get("run_token"):
                return False  # Lease replaced concurrently — keep the new lease
            # R2: no queue to consult → INDETERMINATE. "I could not
            # look" is NOT "nothing in flight": the lease is KEPT (the
            # pre-R2 arm released it, which was fail-OPEN).
            if self._job_queue_service is None:
                return False
            job_id = existing.get("job_id")
            if not job_id:
                # Item 3 (commit 13): a job-less lease inside its TTL
                # is NOT released — the TTL is the backstop.
                if not self._lease_is_expired(existing):
                    return False
                # Item 2 (commit 13): keep the release (a job-less
                # lease can never be coalesced, so keeping it forever
                # makes the project permanently un-buildable) but make
                # it LOUD.
                logger.warning(
                    "C7: releasing job-less lease for project %s "
                    "(no job_id) — a lease with no job_id cannot be "
                    "coalesced, so keeping it forever would make the "
                    "project permanently un-buildable; releasing it.",
                    project_id,
                )
                self._delete_lease(project_id)
                return True  # Lease released
            try:
                verdict = await self._job_is_terminal(job_id)
            except Exception as exc:
                logger.warning(
                    "C7: queue probe failed for job %s: %s", job_id, exc,
                )
                verdict = None  # Probe failed (indeterminate) — keep lease.
            if verdict is None:
                # Probe failed (indeterminate) — keep lease.
                return False  # Job still active or can't determine — keep lease
            if verdict is True:
                self._delete_lease(project_id)
                return True  # Lease released
            return False  # Job still active or can't determine — keep lease

    async def _job_is_terminal(self, job_id: str) -> bool | None:
        """Best-effort terminality probe via JobQueueService.

        Returns a tri-state:
            ``True``  — the job row is GONE (absent, or SOFT-DELETED /
                        tombstoned), or its ``admission_state`` is
                        terminal (``done`` / ``dead``).
            ``False`` — the job is still LIVE (``queued`` / ``active``) —
                        the lease MUST be kept.
            ``None``  — could not determine (queue raised / the row
                        carries no usable admission state / the service
                        exposes no usable API). Callers MUST treat
                        ``None`` as "keep the lease" so a transient queue
                        blip does not free a live build.

        THE AUTHORITY IS ``JobItem.admission_state`` — the four-value
        ``AdmissionState`` vocabulary (``queued`` | ``active`` | ``done``
        | ``dead``), which has been the sole write authority since
        Phase 4/5. The legacy ``JobStatus`` enum was removed in Phase 7b
        and a ``JobItem`` carries NEITHER a ``status`` NOR a ``state``
        column.

        DEFECT (fixed 2026-12-08): the previous implementation read
        ``getattr(job, "status", None) or getattr(job, "state", None)``
        and returned ``True`` when both were absent — which they ALWAYS
        are on a real ``JobItem``. Every live job therefore read as
        terminal, so the boot-time reconciliation
        (:meth:`reconcile_on_startup`, scheduled on every daemon boot)
        released every live blueprint build lease. The sweep added by
        ``fa2935f14`` reuses this probe on its job-aware leg, so
        landing that sweep without this fix would have turned a
        boot-time defect into a 30-minute-interval one.

        DEFECT (fixed 2026-12-08 — terminality follow-up): a
        SOFT-DELETED ``JobItem`` (``deleted_at`` set) was read as
        ALIVE. ``JobRepository.get``
        (``daemon/repositories/job_queue/repository.py``) resolves the
        row with ``db_session.get(JobItem, job_id)`` and applies NO
        ``deleted_at IS NULL`` filter, so a tombstoned row came back
        with its deletion-time ``admission_state`` snapshot (``active``)
        intact: the lease was pinned FOREVER and the TTL never fired —
        the exact wedge the TTL was carried to prevent. The
        repository-level gap is DELIBERATELY NOT fixed here (adding
        the filter to a shared repository method changes the contract
        for every caller; the front door routed it as a SEPARATE
        finding). The fix is in this READ: a tombstoned row is GONE.
        """
        svc = self._job_queue_service
        # Common API: ``get_job(job_id)`` returning a JobItem-like row.
        get_job = getattr(svc, "get_job", None)
        if callable(get_job):
            try:
                job = await get_job(job_id)
            except Exception as exc:  # noqa: BLE001 — indeterminate
                logger.warning(
                    "C7: _job_is_terminal get_job raised for job %s: %s",
                    job_id, exc,
                )
                return None  # unknown — don't release on a queue blip
            if job is None:
                return True  # the job row is gone — the lease is orphaned
            if getattr(job, "deleted_at", None) is not None:
                # A soft-deleted JobItem is GONE — the row is tombstoned;
                # the lease must not be pinned by it. Its
                # ``admission_state`` is a DELETION-TIME SNAPSHOT, not a
                # liveness claim (the JobItem soft-delete semantics say
                # so explicitly), so it must never read as ALIVE.
                return True
            return self._admission_state_is_terminal(
                getattr(job, "admission_state", None)
            )
        # No usable API — INDETERMINATE. Keep the lease: the absolute
        # TTL sweep is the backstop. (The old code returned True here,
        # which released the lease on any service that did not expose
        # ``get_job``.)
        logger.warning(
            "C7: _job_is_terminal: no usable get_job API for job %s "
            "(service=%r) — INDETERMINATE, keeping lease",
            job_id, type(self._job_queue_service).__name__,
        )
        return None

    @staticmethod
    def _admission_state_is_terminal(admission_state: Any) -> bool | None:
        """Map a JobItem ``admission_state`` onto the terminal tri-state.

        ``True``  — ``done`` / ``dead``: the job is terminal, the lease
                    may be released.
        ``False`` — ``queued`` / ``active``: the job is live (it still
                    holds its slot), the lease MUST be kept.
        ``None``  — ``None`` or an unrecognised value: INDETERMINATE.
                    The caller keeps the lease.

        The DB column ``job_queue_items.admission_state`` is ``NOT NULL``
        (default ``'queued'`` — see the SQLModel declaration and the
        ``20260628_000001_job_admission_state.sql`` migration), so the
        ``None`` arm cannot occur for a persisted row — it is defensive
        (a hand-built row object, a mocked service, or a shape this code
        does not know about). An unrecognised value is treated as
        INDETERMINATE, never as terminal: releasing a live lease is the
        expensive mistake.

        F3/F8 (commit 7, 2026-12-08): the real-PostgreSQL execution of
        the claim path's threshold union is OWED TO THE TESTER — the
        union adds two EXPANDING IN-list binds (``terminal_statuses``,
        ``excluded_queue_types``) to the claim statement, the same
        ``AmbiguousParameter`` parameter-type class the house paid for in
        2026-09-04. That PG leg was NOT executed here (no PG test DB), so
        dialect-neutrality of the claim statement is DISCLOSED, not
        proven. The ``admission_state`` NOT NULL precondition above is
        recorded HERE where the terminality predicate documents its
        ``None`` arm.

        ``terminal_reason`` is deliberately NOT consulted — it can be
        NULL on a terminal row, so it is not a reliable authority.
        """
        if admission_state is None:
            return None
        # Accept both the enum member and the raw column string.
        raw = getattr(admission_state, "value", admission_state)
        value = str(raw).strip().lower()
        if value in TERMINAL_ADMISSION_STATES:
            return True
        if value in LIVE_ADMISSION_STATES:
            return False
        return None


__all__ = [
    "BlueprintTriggerCoordinator",
    "ClaimResult",
    "DEFAULT_LEASE_TTL_MINUTES",
    "LEASE_META_KEY",
    "LEASE_TTL_ENV_VAR",
    "LIVE_ADMISSION_STATES",
    "TERMINAL_ADMISSION_STATES",
]
