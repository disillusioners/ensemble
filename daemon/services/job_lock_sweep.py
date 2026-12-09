"""JobLock periodic sweep — F3 of the joblock-leak fix.

The F3 fix wires the existing ``JobLockManager.cleanup_terminal_job_locks``
(the periodic variant of ``recover_stale_job_locks``) into a steady-state
asyncio sweep. The method itself has existed since the C12 ship but was
never wired into any periodic service — a previous process that died
mid-execution would have its orphans cleared at the next boot, but the
LIVE daemon (the production 7807e521-class root cause) had no steady-state
backstop. The sweep closes the gap by reclaiming locks orphaned by:

  * F1 Fix-B inline writer races (inline writer wins the SQL guard and
    transitions ``active → done`` BEFORE the bus publishes the terminal
    event — observer ``_finalize_job_db_sync`` never fires, lock leaked
    unless the inline writer's atomic same-commit release (F1) caught
    it).
  * F2 cancellation mid-release (R6 / R7 sites: the previous
    ``except Exception`` missed ``asyncio.CancelledError``; the sweep
    reclaims what those hardened sites log as warnings).
  * F5 ``force_finalize_orphan`` reap (the orphan-reaper writer
    transitions ``active → done`` for an orphan but does NOT release the
    lock atomically — same gap F1 closes inline; the sweep reclaims the
    remaining stragglers).

**F4 pause-contract alignment.** The sweep is also the
"smallest-risk carve-out" for the F4 pause contract — "a paused
instance holds ZERO locks for FINALIZED jobs". The underlying SQL
``DELETE FROM job_locks WHERE job_id NOT IN (active job ids)`` deletes
locks for jobs whose ``admission_state`` is terminal (``done`` /
``dead``) regardless of the parent instance's status. A paused
instance holding a lock for a FINALIZED job is therefore reclaimed on
the next sweep tick — exactly the desired F4 contract. The
2026-08-24 paused-race guard lives on the
``reconcile_turn_mirror`` path
(``daemon/repositories/task/repository.py:3180`` (``reconcile_turn_mirror`` method) /
``:3295-3320`` (paused-race guard binds), gated on
``instance.status IN (waiting_children, paused, running)``) which
runs ONLY during resume races — a different code path that this
sweep does NOT touch. The two paths are complementary: this sweep
reclaims for FINALIZED jobs in any instance state; the
``reconcile_turn_mirror`` guard protects ACTIVE jobs during the
resume race. No carve-out needed in this sweep.

**ALWAYS ON** (no env flag). Per the project owner's HARD POLICY
(Batch A spec, 2026-09-11): a kill-switch defaulting OFF that gates
a fix is an unacceptable deliverable. The sweep is ALWAYS-ON
infrastructure; the only tuning knob is the interval (default 90s,
shared with A3 cadence). Out-of-range values FAIL FAST AT BOOT via the
pydantic ``Field(ge=1)`` constraint in ``ServicesConfig``.

**Idempotent + safe**: ``clear_terminal_job_locks`` is a single atomic
``DELETE FROM job_locks WHERE job_id NOT IN (active job ids)``. A live
job whose lock is reclaimed would be one whose JobItem already moved to
a terminal state — a bug, not normal traffic — so a stray race is
benign (the worker would re-claim on the next tick). The 2026-08-24
paused-race guard lives on ``reconcile_turn_mirror`` (a different path
that fires only on resume races), NOT on this sweep — see
``daemon/repositories/task/repository.py:3180`` (``reconcile_turn_mirror``) /
``:3295-3320`` (paused-race guard). This sweep
deletes ONLY for jobs whose ``admission_state`` is terminal, so a
paused instance holding a lock for a still-ACTIVE job is NEVER
touched.

**THE HOLDER-DERIVED LANE (seam ``job-lock-reaper-act``)**. The
criterion above is TERMINALITY-ONLY: a lock whose HOLDER is provably
dead while its JobItem still reads ``active`` is invisible to it, so
the queue's slot stays occupied forever. A second, COMPLEMENTARY lane
runs on the SAME tick: ``daemon/services/job_lock_reclaim.py`` reads
the HOLDER's own liveness — the PORTED Pattern-(h) zombie-close
verdict (the discounted mission-live guard + the (h) instance-inflight
probe) — and classifies the population into SET A (terminal job),
SET B (live job + provably-dead holder), named REFUSALS
(unreadable/absent/indeterminate holder state — HOLD) and HOLDS (alive
holders).

The two lanes are complementary, NOT redundant: the criterion above
frees a lock whose JOB is terminal (it never consults the holder at
all), while the holder-derived lane refuses to free ANY lock whose
holder is ALIVE. The holder-derived lane is REPORT-ONLY until the
CONFIG knob ``services.job_lock_sweep_holder_derived_reclaim_enabled``
is armed (env
``SERVICES_JOB_LOCK_SWEEP_HOLDER_DERIVED_RECLAIM_ENABLED``, read once
at BOOT ⇒ restart-scoped). It NEVER frees a lock whose holder is
alive.

**THE HOLDER-DERIVED LANE'S CADENCE (report-only throttle).** While
the lane is ARMED it runs on EVERY sweep tick (unchanged). While it is
REPORT-ONLY it runs at most once every
``DEFAULT_HOLDER_DERIVED_REPORT_ONLY_EVERY_N_TICKS`` (= 10) ticks
(⇒ every 900 s at the default 90 s interval); the FIRST tick after
start always runs it. The lane walks the mission-live tree per
distinct holder and logs a line per row, so running it on the
always-on cadence would tax the LIVE daemon for a lane that frees
NOTHING — while the report-only ENUMERATION must keep running, because
it is the arming ceremony's measurement input (the design doc's
ARMING PRECONDITION) and the §10 freshness guard's own evidence. The
throttle bounds the COST without destroying the MEASUREMENT.

**NO KILL SWITCH ON THE PRE-EXISTING SWEEP.** The terminality-only
cleanup above stays ALWAYS-ON (project-owner hard policy — "a
kill-switch defaulting OFF that gates a fix is an unacceptable
deliverable"). The new knob gates the NEW leg only.

Modeling: borrows the asyncio-task + cancel/await lifecycle pattern
from ``daemon/services/eligible_pending_sweep.py`` (A3) and the
daemon/api.py lifespan wiring from the same service — but unlike A3,
this service does NOT use an ``asyncio.Event`` stop_event for
polite shutdown. The loop exits via ``task.cancel()`` + the loop's
``CancelledError`` handler (``_stopping`` is a defensive flag for
the rare path where the loop has not yet entered ``asyncio.sleep``,
NOT the primary exit). The sweep itself is a single async method —
bounded DB read, structured log, NO new admission-state writers /
JobItem creators / ``work_id`` mints; the census stays at 23/1/0.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from daemon.services.job_lock_manager import JobLockManager

logger = logging.getLogger(__name__)


# Default cadence — shared with A3 (90s). The F3 sweep is a steady-
# state reclaim backstop, not a high-frequency monitor; the boot-time
# ``recover_stale_job_locks`` covers the restart window and the F1/F5
# inline writers cover the hot path. 90s = bounded reclaim latency
# (~90s worst case) without spinning the DB.
DEFAULT_JOB_LOCK_SWEEP_INTERVAL_SECONDS: int = 90

#: The HOLDER-DERIVED lane's REPORT-ONLY throttle — the lane runs at
#: most once every N sweep ticks while it is REPORT-ONLY.
#:
#: WHY: the holder-derived lane performs a full mission-live tree walk
#: per distinct holder plus a per-row log line. On the always-on
#: sweep's 90 s cadence that taxes the LIVE daemon for a lane that
#: frees NOTHING while it is report-only.
#:
#: WHY THE ENUMERATION IS NOT GATED OFF: the report-only enumeration
#: IS the arming ceremony's INPUT (the design doc's ARMING
#: PRECONDITION — the false-positive rate of a non-terminal
#: ``holder_status`` among the candidates, and the §10 freshness
#: guard's own evidence). A report-only lane that never enumerates
#: could never be armed, and the pinned report-only behaviour (the
#: enumeration + its log line) would break.
#:
#: ⇒ the throttle bounds the COST without destroying the MEASUREMENT.
#: At the default 90 s sweep interval, N=10 ⇒ the lane runs every
#: 900 s (the FIRST tick after start ALWAYS runs it, so a fresh daemon
#: yields data immediately).
DEFAULT_HOLDER_DERIVED_REPORT_ONLY_EVERY_N_TICKS: int = 10


class JobLockSweepService:
    """Periodic job-lock reclaim sweep — F3 systemic backstop.

    Each tick calls ``JobLockManager.cleanup_terminal_job_locks``
    (delegating to ``LockRepository.clear_terminal_job_locks``),
    which DELETEs every ``job_locks`` row whose ``job_id`` is no
    longer in an active (``{queued, active}``) state. The DELETE
    is a single SQL statement with the ``job_id NOT IN (...)``
    guard so it is race-safe against concurrent terminal writers
    (F1 inline / F5 reap) that release the same lock atomically —
    a double-DELETE is benign (second call sees ``rowcount == 0``).

    The sweep does NOT touch the ``admission_state`` of any
    JobItem, nor does it mint ``work_id``-shaped handles — the
    census stays untouched (23/1/0). The atomic DELETE is the
    only state mutation.

    Args:
        job_lock_manager: ``JobLockManager`` (already wired into
            the lifespan via ``manager._job_lock_manager``). The
            ``cleanup_terminal_job_locks`` method has existed
            since C12 and was previously DEAD CODE (no periodic
            caller) — F3 wires it into this sweep.
        interval_seconds: How often the sweep runs. Default 90s
            (shared with A3 cadence). Floor 1 to avoid spin;
            out-of-range values FAIL FAST AT BOOT via the
            pydantic ``Field(ge=1)`` constraint in
            ``ServicesConfig``.
        holder_derived_report_only_every_n_ticks: How often the
            HOLDER-DERIVED lane runs while it is REPORT-ONLY.
            Default 10 (⇒ every 900 s at the default 90 s sweep
            interval). Floor 1 (⇒ every tick). ARMED ⇒ the lane runs
            on EVERY tick regardless (this knob governs the
            report-only cadence only). The FIRST tick after start
            always runs the lane.

    Lifecycle:
        * ``start()`` — spawn the asyncio task. Idempotent.
        * ``stop()`` — cancel + await the asyncio task. Safe to
          call when the task was never started (silent no-op).
    """

    def __init__(
        self,
        job_lock_manager: "JobLockManager",
        *,
        interval_seconds: int = DEFAULT_JOB_LOCK_SWEEP_INTERVAL_SECONDS,
        holder_derived_report_only_every_n_ticks: int = (
            DEFAULT_HOLDER_DERIVED_REPORT_ONLY_EVERY_N_TICKS
        ),
    ) -> None:
        self._job_lock_manager = job_lock_manager
        self._interval_seconds = max(1, int(interval_seconds))
        self._holder_derived_every_n_ticks = max(
            1, int(holder_derived_report_only_every_n_ticks)
        )
        self._holder_derived_ticks = 0
        self._task: asyncio.Task[None] | None = None
        self._stopping: bool = False

    @property
    def interval_seconds(self) -> int:
        """Current sweep interval (seconds). Read-only."""
        return self._interval_seconds

    def start(self) -> None:
        """Spawn the periodic sweep as an asyncio task.

        Idempotent — a second call while a task is already running
        is a no-op (matches the ``EligiblePendingSweepService``
        pattern). ``asyncio.sleep`` between ticks exits promptly
        on ``stop()``.
        """
        if self._task is not None and not self._task.done():
            logger.debug(
                f"JobLockSweepService: start() called while "
                f"already running — no-op"
            )
            return
        self._stopping = False
        self._task = asyncio.create_task(
            self._run(), name="JobLockSweepService"
        )
        logger.info(
            f"JobLockSweepService started: interval="
            f"{self._interval_seconds}s (default "
            f"{DEFAULT_JOB_LOCK_SWEEP_INTERVAL_SECONDS}s)"
        )

    async def stop(self) -> None:
        """Cancel the sweep task and await its cancellation.

        Safe to call when the task was never started — silent
        no-op (matches ``EligiblePendingSweepService.stop``).
        """
        if self._task is None:
            return
        self._stopping = True
        task = self._task
        self._task = None
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            # CancelledError is the normal shutdown path; Exception
            # is a defensive catch in case the task raised something
            # unexpected during shutdown. Either way the sweep is
            # stopped — no re-raise.
            pass
        logger.info("JobLockSweepService stopped")

    async def sweep_once(self) -> int:
        """Run a single reclaim tick. Returns the rowcount deleted.

        Public entry point so tests can exercise a single tick
        deterministically without spawning the asyncio task. Returns
        the rowcount of locks deleted (an int — deliberately narrower
        than ``EligiblePendingSweepService.sweep_once``'s dict shape).
        The daemon lifespan starts the periodic loop exclusively via
        ``start()``; no synchronous pre-tick is wired — the first
        reclaim tick runs after the first interval sleep.

        TWO LANES run per tick:

        1. the shipped TERMINALITY-ONLY cleanup
           (``JobLockManager.cleanup_terminal_job_locks``) — whose
           return value this method reports; and
        2. the HOLDER-DERIVED lane
           (``JobLockManager.run_holder_derived_reclaim`` — seam
           ``job-lock-reaper-act``), which ENUMERATES the population
           against the two-leg criterion (the ported Pattern-(h)
           liveness verdict) and frees nothing unless the CONFIG knob
           ``services.job_lock_sweep_holder_derived_reclaim_enabled``
           is armed.

        The two lanes are complementary, not redundant: lane 1 cannot
        see a lock whose JobItem still reads ``active`` (the wedge
        class), and lane 2 refuses everything lane 1 cannot prove
        (it never frees a lock whose holder is ALIVE).

        LANE 2's CADENCE: while the holder-derived lane is ARMED it
        runs on EVERY tick (unchanged). While it is REPORT-ONLY it runs
        at most once every ``holder_derived_report_only_every_n_ticks``
        ticks (default 10 ⇒ every 900 s at the default 90 s interval) —
        the lane walks the mission-live tree per distinct holder, and a
        report-only lane must not tax the live daemon. The FIRST tick
        after start ALWAYS runs it (a fresh daemon yields data
        immediately). The report-only ENUMERATION is never gated off —
        it is the arming ceremony's measurement input.
        """
        try:
            cleared = await self._job_lock_manager.cleanup_terminal_job_locks()
        except Exception as sweep_err:  # noqa: BLE001
            # Defensive: a transient DB error must not crash the
            # sweep loop. Log and return 0 — the next tick will
            # retry. Mirrors the ``OrphanWatcherSweepService``
            # fail-closed-on-error pattern.
            logger.warning(
                f"JobLockSweepService: sweep failed: "
                f"{type(sweep_err).__name__}: {sweep_err} — "
                "next tick will retry",
                exc_info=True,
            )
            return 0
        if cleared:
            logger.info(
                f"JobLockSweepService: reclaimed {cleared} "
                "stale job lock(s) for terminal jobs"
            )
        self._holder_derived_ticks += 1
        if self._holder_derived_lane_due():
            await self._run_holder_derived_lane()
        else:
            logger.debug(
                f"JobLockSweepService: holder-derived reclaim lane SKIPPED "
                f"on tick {self._holder_derived_ticks} (report-only "
                f"throttle: every "
                f"{self._holder_derived_every_n_ticks} ticks) — next run "
                f"on tick "
                f"{self._next_holder_derived_tick()}"
            )
        return cleared

    def _holder_derived_lane_due(self) -> bool:
        """Is the holder-derived lane DUE on this tick?

        * ARMED (``reclaim_enabled``) ⇒ EVERY tick (unchanged).
        * REPORT-ONLY ⇒ the FIRST tick, then once every
          ``holder_derived_report_only_every_n_ticks`` ticks.

        The arming state is read from the manager's ``reclaim_enabled``
        property (the BOOT-scoped arming gate). A manager that does not
        expose it is treated as ARMED (the pre-throttle behaviour) —
        fail-safe towards running the lane, never towards skipping it.
        """
        if getattr(self._job_lock_manager, "reclaim_enabled", True):
            return True
        if self._holder_derived_ticks <= 1:
            return True
        elapsed = self._holder_derived_ticks - 1
        return elapsed % self._holder_derived_every_n_ticks == 0

    def _next_holder_derived_tick(self) -> int:
        """The tick on which the report-only lane runs next."""
        if getattr(self._job_lock_manager, "reclaim_enabled", True):
            return self._holder_derived_ticks + 1
        ticks = self._holder_derived_ticks
        # invariant: next tick >= current whose zero-based offset is a multiple of N
        while (ticks - 1) % self._holder_derived_every_n_ticks != 0:
            ticks += 1
        return ticks

    async def _run_holder_derived_lane(self) -> None:
        """Run (and LOG) the holder-derived reclaim lane.

        REPORT-ONLY by default: the lane logs the enumeration — SET A
        (terminal job), SET B (live job + provably-dead holder), the
        refusals with their named tokens and the holds (alive holders)
        — and frees NOTHING unless the arming gate is ON (the CONFIG
        knob ``services.job_lock_sweep_holder_derived_reclaim_enabled``,
        read once at BOOT).

        A failure inside the lane is logged and swallowed: the shipped
        terminality-only cleanup has already run and its result is the
        tick's return value — a broken enumeration must not take the
        periodic sweep down with it.
        """
        try:
            report = await self._job_lock_manager.run_holder_derived_reclaim()
        except Exception as lane_err:  # noqa: BLE001
            logger.warning(
                f"JobLockSweepService: holder-derived reclaim lane failed: "
                f"{type(lane_err).__name__}: {lane_err} — next tick will "
                "retry",
                exc_info=True,
            )
            return

        logger.info(
            "JobLockSweepService: holder-derived reclaim — mode=%s "
            "measurement=%s population=%d set_a=%d set_b=%d held=%d "
            "refused=%d reclaimed=%d",
            report.mode,
            report.measurement,
            report.population,
            len(report.set_a),
            len(report.set_b),
            len(report.holds),
            len(report.refusals),
            report.reclaimed,
        )
        for candidate in report.candidates:
            logger.info(
                "JobLockSweepService: reclaim candidate leg=%s lock_id=%s "
                "job_id=%s instance_id=%s slot=%s queue=%s/%s "
                "admission_state=%s holder_status=%s — %s",
                candidate.leg,
                candidate.lock_id,
                candidate.job_id,
                candidate.instance_id,
                candidate.lock_slot,
                candidate.project_id,
                candidate.queue_id,
                candidate.job_admission_state,
                candidate.holder_status,
                candidate.detail,
            )
        for refusal in report.refusals:
            logger.warning(
                "JobLockSweepService: reclaim REFUSED token=%s lock_id=%s "
                "job_id=%s instance_id=%s — HOLD (%s)",
                refusal.token,
                refusal.lock_id,
                refusal.job_id,
                refusal.instance_id,
                refusal.detail,
            )
        for hold in report.holds:
            logger.info(
                "JobLockSweepService: lock HELD token=%s lock_id=%s "
                "job_id=%s instance_id=%s — %s",
                hold.token,
                hold.lock_id,
                hold.job_id,
                hold.instance_id,
                hold.detail,
            )

    async def _run(self) -> None:
        """Periodic tick loop — exits on ``stop()`` cancellation.

        Sleeps ``interval_seconds`` between ticks; ``asyncio.sleep``
        raises ``CancelledError`` promptly when ``stop()`` invites
        the task via ``task.cancel()``. The loop does NOT use
        ``EligiblePendingSweepService``'s ``asyncio.Event``
        ``stop_event``-driven early-exit pattern — the ``_stopping``
        flag is only a defensive guard for the path between
        ``sweep_once`` return and the next ``asyncio.sleep`` call,
        not the primary exit mechanism.
        """
        try:
            while not self._stopping:
                await self.sweep_once()
                await asyncio.sleep(self._interval_seconds)
        except asyncio.CancelledError:
            # Normal shutdown path via stop() — exit cleanly.
            return
        except Exception as loop_err:  # noqa: BLE001
            # Defensive: an unexpected loop error must not crash
            # the daemon. Log loudly and exit. The next start()
            # (if any) will re-spawn the loop.
            logger.error(
                f"JobLockSweepService: unexpected loop error: "
                f"{type(loop_err).__name__}: {loop_err} — exiting",
                exc_info=True,
            )
            return
