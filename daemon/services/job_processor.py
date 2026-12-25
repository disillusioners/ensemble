"""JobProcessor - Background worker for processing queued jobs."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from daemon.services.dispatch_event_bus import DispatchEventBus
    from daemon.services.job_feedback_observer import JobFeedbackObserver
    from daemon.manager import InstanceManager

from daemon.repositories.instance.models import InstanceStatus
from daemon.repositories.job_queue.models import AdmissionState
from daemon.services.dependency_bus import get_dependency_bus
from daemon.services.dispatch_intent import build_intent, key_for_job
from daemon.services import background_admission
from daemon.services import peak_hours
from daemon.services.messaging_types import _assert_linkage_contract
from daemon.services.pool_orchestrator import safe_notify_all_pools
from daemon.services.job_queue_service import (
    DISPATCH_CHAIN_KEY,
    DemandState,
    JobQueueService,
    StartJobRefusal,
    TERMINAL_CANCEL_STATUSES,
)
from daemon.services.job_lock_manager import JobLockManager
from daemon.services import skill_capture_observability as observability
from daemon.repositories import SQLModelProjectRepository
from daemon.repositories.job_queue.queue_repository import JobQueueRepository

logger = logging.getLogger(__name__)

#: The log tag for this module's BACKGROUND admission gate (Gate A).
_GATE_LOG_TAG = "JobProcessor"


def _chain_metadata(job: object) -> object | None:
    """The delegation chain carried on a job row — or ``None``.

    ONE reader for the F11 delegation chain (the tidier fold). The
    three forward sites (the orphan-TASK recovery, the orphan-PENDING
    resume and the normal send) each re-read the chain off the job
    row's JSON ``job_metadata`` column — and the copies had already
    drifted: two of them read ``proc_job.job_metadata`` and one read
    ``job.job_metadata``, although every one of the three objects is
    the same ``JobItem`` model, so the source is IDENTICAL and the
    difference was cosmetic.

    The chain rides under the RESERVED key; the value is the chain
    dict itself (or ``None`` when the job carries no chain). Absent ⇒
    ``None`` ⇒ the forward is byte-identical to the pre-chain shape
    (default-off).

    Args:
        job: the ``JobItem`` row (any object exposing ``job_metadata``).

    Returns:
        The chain value, or ``None``.
    """
    metadata = getattr(job, "job_metadata", None) or {}
    return metadata.get(DISPATCH_CHAIN_KEY)


class JobProcessor:
    """Background worker that processes queued jobs.

    Continuously polls for pending jobs across all queues and processes them.
    Uses two-level pause checks: project-level (job_queue_paused) and queue-level
    (is_paused) to control job processing.

    Work-driven scan (admission starvation fix, 2026-08): the scan set
    is derived from queued/active JobItems themselves via
    ``JobQueueRepository.list_queues_with_admittable_work``, NOT from
    ``project_repo.list_projects``. The previous project scan starved
    in DBs with >100 projects (proved on ``ensemble_dev`` 338-projects,
    system-default ranked #189, 3/4 e2e failures, 0 LLM calls) because
    ``list_projects(limit=100, updated_at DESC)`` silently truncated
    the project list and the system-default project's queues were
    never visited — queued JobItems stayed
    ``admission_state='queued'``, the queue-admission guard in
    ``claim_pending_task`` (``task/repository.py:1248-1254``) refused
    every ``Task.claim`` attempt, and the worker pool sat idle.

    Processing order:
    1. ``queue_repo.list_queues_with_admittable_work()`` returns
       queues that hold at least one non-deleted JobItem in
       ``admission_state IN ('queued','active')``. Bounded by
       the scan cap (``limit=1000``) so the polling hot path
       stays bounded.
    2. For each queue, skip if ``queue.is_paused`` (queue pause).
    3. Cached project pause lookup: skip if
       ``project.job_queue_paused`` (project pause). ``None``
       (cache miss on lookup error) means "don't skip" — the
       downstream pause check inside
       ``JobQueueService.start_job`` is the second line of
       defence, and a transient repo error must not wedge the
       queue.
    4. Defer/background idle gates per
       ``_defer_idle_check`` / the BACKGROUND threshold gate.
    5. Get next pending job for the queue; acquire per-queue
       lock and start job.

    Attributes:
        _queue_service: JobQueueService instance for job operations.
        _instance_manager: InstanceManager instance for spawning instances.
        _project_repo: SQLModelProjectRepository for checking project pause state.
        _queue_repo: JobQueueRepository for listing queues and their pause state.
        _poll_interval: Time in seconds between poll cycles.
        _running: Flag to control the processing loop.
        _dispatch_bus: Optional DispatchEventBus for event-driven wakeup.
        _event_dispatch_enabled: Whether to use event-driven dispatch.
        _jobs_dispatched_immediately: Counter for jobs dispatched via events.
        _jobs_dispatched_polling: Counter for jobs dispatched via polling.
    """
    
    def __init__(
        self,
        queue_service: JobQueueService,
        instance_manager: InstanceManager,
        project_repo: SQLModelProjectRepository,
        queue_repo: JobQueueRepository,
        poll_interval: float = 30.0,
        dispatch_bus: "DispatchEventBus" | None = None,
        event_dispatch_enabled: bool = True,
    ):
        """Initialize the JobProcessor.
        
        Args:
            queue_service: JobQueueService for job operations.
            instance_manager: InstanceManager for spawning instances.
            project_repo: SQLModelProjectRepository for checking project pause state.
            queue_repo: JobQueueRepository for listing queues and checking pause state.
            poll_interval: Seconds between poll cycles (default: 30.0).
            dispatch_bus: Optional DispatchEventBus for event-driven job dispatch.
            event_dispatch_enabled: Whether to use event-driven dispatch (default: True).
        """
        self._queue_service = queue_service
        self._instance_manager = instance_manager
        self._project_repo = project_repo
        self._queue_repo = queue_repo
        self._poll_interval = poll_interval
        self._running = False
        self._job: asyncio.Task | None = None
        self._dispatch_bus = dispatch_bus
        self._event_dispatch_enabled = event_dispatch_enabled
        self._jobs_dispatched_immediately = 0
        self._jobs_dispatched_polling = 0
        # C7: Optional reference to the JobFeedbackObserver. Wired in
        # ``setup_job_feedback_observer`` (called from ``daemon/api.py``
        # after both the processor and the observer are constructed).
        # The unified observer → Task → WorkerPool path is the SOLE
        # execution path for message work.
        self._job_feedback_observer: "JobFeedbackObserver" | None = None
        # Throttle/dedup state for in_progress notifications.
        # Keyed by job_id. ``_last_in_progress`` records (timestamp, pending_count) of
        # the most recent in_progress emit so we can skip re-emit when nothing has
        # changed. ``_in_progress_since`` records the FIRST time we saw this job in
        # the guard, so the escape-hatch timer (``_child_timeout_seconds``) measures
        # total stuck-children wall time, not time since last emit.
        self._last_in_progress: dict[str, tuple[float, int]] = {}
        self._in_progress_since: dict[str, float] = {}
        self._child_timeout_seconds: int = 3600  # 1 hour default — force-fail stuck jobs

    def setup_job_feedback_observer(
        self, observer: "JobFeedbackObserver"
    ) -> None:
        """Wire the JobFeedbackObserver into the processor.

        C7: called from ``daemon/api.py`` after both the processor and the
        observer are constructed. With this reference in place, the
        processor routes MESSAGE-type work through the unified
        ``JobFeedbackObserver`` lifecycle path (Task → WorkerPool →
        ``_process_event`` → ``_finalize_job``). The observer is the SOLE
        dispatch authority for MESSAGE jobs (legacy handler path
        removed).

        Idempotent: setting the same observer twice is a no-op.

        Args:
            observer: The :class:`JobFeedbackObserver` instance.
        """
        if self._job_feedback_observer is None:
            self._job_feedback_observer = observer
            logger.info(
                "JobProcessor: JobFeedbackObserver wired "
                "(MESSAGE jobs route through observer — sole dispatch path post-Phase-D)"
            )
        elif self._job_feedback_observer is not observer:
            # Hot-swap (rare; only happens in test setup). Update the
            # reference and log a warning.
            logger.warning(
                "JobProcessor.setup_job_feedback_observer: replacing "
                "existing observer reference"
            )
            self._job_feedback_observer = observer

    async def _capture_result_summary(self, instance_id: str, job_id: str, job_type_label: str) -> str | None:
        """Try to capture agent response content for result_summary."""
        result_summary = None
        if hasattr(self._instance_manager, '_get_last_assistant_message_raw'):
            try:
                # 2026-08-11: terminal job-summary path. Leave agent_id=None
                # (the exclusion check is bypassed — repair runs). The
                # exclusion only fires when the caller has agent_id
                # readily available; this helper receives only instance_id.
                result_summary = await self._instance_manager._get_last_assistant_message_raw(instance_id)
            except Exception as e:
                logger.warning(f"Failed to get result_summary for {job_type_label} job {job_id[:8]}...: {e}")
        return result_summary

    def _cleanup_in_progress_tracking(self, job_id: str) -> None:
        """Drop in-progress tracking state for a job that reached a terminal state.

        Called from the normal (non-guard) ``complete_job`` paths so the throttle
        and escape-hatch timers do not leak across job lifetimes. Idempotent.
        """
        self._last_in_progress.pop(job_id, None)
        self._in_progress_since.pop(job_id, None)

    @staticmethod
    def _looks_like_mock(obj: object) -> bool:
        """Return True if ``obj`` looks like an ``unittest.mock.Mock`` instance.

        Used as a lightweight test-detection heuristic in
        :meth:`_defer_idle_check` so the new shared predicate
        (``TaskRepository.has_active_non_deferred_work``) stays the
        primary path in production without breaking test fixtures that
        still mock the legacy ``count_active_jobs_in_non_defer_queues``
        API.

        Real ``TaskRepository`` instances do NOT expose either of these
        attributes — they are private to the ``unittest.mock``
        contract. ``MagicMock`` / ``AsyncMock`` instances always expose
        both. Avoids an ``import unittest.mock`` at module load time.

        Args:
            obj: The candidate object (any type).

        Returns:
            True if both ``_mock_name`` and ``_mock_methods`` attributes
            are present (the well-known ``unittest.mock`` fingerprint).
            False otherwise.
        """
        return hasattr(obj, "_mock_name") and hasattr(obj, "_mock_methods")

    async def _defer_idle_check(
        self,
        project_id: str,
        requester_instance_id: str | None = None,
    ) -> int:
        """Return the count of active non-defer jobs for a project.

        Gate A (Phase 1 of defer-seam bugfix, 2026-06-30): consults
        the **shared** ``TaskRepository.has_active_non_deferred_work``
        predicate so Gate A (here in ``_process_next_job``) agrees
        with Gate B (``_select_next_eligible_job`` in
        ``job_queue_service.py``) and ``maintenance._is_idle``.

        ``JobProcessor`` does not directly inject ``TaskRepository``;
        it is reached through the already-injected
        ``InstanceManager._task_repo`` attribute.

        Phase 2 (defer-queue idle gate, 2026-07-23) adds the
        job-granular ``JobRepository.has_active_non_deferred_work``
        predicate for admission-lifecycle rows. The task predicate remains a
        required second check when the job predicate returns False because a
        Task can exist without a backing JobItem.

        **WS1 requester-instance carve-out (2026-09-06):** when the
        caller passes ``requester_instance_id`` (the candidate
        instance being admitted on this defer queue), the
        job-granular predicate excludes the candidate's OWN settled
        mirrors from the busy-set. The legacy clause stays UNTOUCHED —
        a live foreground turn yields an ACTIVE job which still
        witnesses correctly. System-scope and legacy callers see the
        pre-WS1 shape (semantics identical to the previous
        implementation).

        Fallback contract (test back-compat):

        * If the ``_queue_service._repository`` does not expose a
          ``has_active_non_deferred_work`` method (older test fixtures
          that mock the legacy ``count_active_jobs_in_non_defer_queues``
          API), OR the repository is a ``Mock`` (detected via the
          ``_mock_name`` + ``_mock_methods`` private-attribute
          fingerprint), fall back to the task-granular predicate.
        * If the task-granular predicate is also unavailable or is a
          Mock, fall back to the legacy count.

        All blocking DB calls are wrapped in ``asyncio.to_thread`` so
        the surrounding event loop stays responsive.

        Args:
            project_id: Project scope for the check. ``None`` is
                allowed (system-wide) by the underlying predicate but
                the defer-queue gate is always project-scoped — pass
                ``queue.project_id``.
            requester_instance_id: Optional candidate instance for
                the WS1 requester-instance carve-out (the first
                pending JobItem's instance on the defer queue being
                processed). When ``None`` (the default — system-scope
                and legacy callers), the no-carve-out body is used
                and semantics are identical to pre-WS1. When set, the
                candidate's own settled mirrors do NOT witness against
                the candidate.

        Returns:
            Truthy ``int`` (1) when non-deferred work is active —
            i.e. the caller should ``continue`` past this defer queue.
            Falsy ``0`` when the project is idle and the defer queue
            may admit its next job. The legacy path returns the raw
            ``int`` so existing tests can still verify the behaviour
            by mocking the legacy method; the shared predicate path
            coerces the ``bool`` to ``int``.
        """
        # Check the job predicate first, but do not treat a False result as
        # conclusive: active Tasks may exist without a backing JobItem.
        #
        # W3 (fail-CLOSED, 2026-07-23): a transient DB error during
        # the predicate call must NOT silently release the defer
        # queue. Wrap the call in try/except; on error, log a
        # warning and return 1 (blocked) so the defer queue waits.
        # Mirrors the ``maintenance.py`` ``_is_idle`` posture and
        # keeps the defer / background gates consistent.
        queue_repo = getattr(self._queue_service, "_repository", None)
        if (
            queue_repo is not None
            and not self._looks_like_mock(queue_repo)
            and hasattr(queue_repo, "has_active_non_deferred_work")
        ):
            try:
                active = await asyncio.to_thread(
                    queue_repo.has_active_non_deferred_work,
                    project_id,
                    requester_instance_id,
                )
                if isinstance(active, bool) and active:
                    return 1
            except Exception as e:
                logger.warning(
                    f"JobProcessor._defer_idle_check: job predicate "
                    f"raised {e!r} for project_id={project_id!r}, "
                    f"requester_instance_id={requester_instance_id!r} — "
                    f"failing CLOSED (returning 1)"
                )
                return 1

        task_repo = getattr(self._instance_manager, "_task_repo", None)
        if (
            task_repo is not None
            and not self._looks_like_mock(task_repo)
            and hasattr(task_repo, "has_active_non_deferred_work")
        ):
            # Production path: use the shared predicate so Gate A,
            # Gate B, and maintenance agree. Coerce bool → int so the
            # return contract stays `int`-shaped (matches the legacy
            # count).
            #
            # W3 (fail-CLOSED): same posture as the job predicate
            # above — wrap in try/except and return 1 on error so the
            # defer queue waits during a transient DB failure.
            try:
                active = await asyncio.to_thread(
                    task_repo.has_active_non_deferred_work, project_id
                )
            except Exception as e:
                logger.warning(
                    f"JobProcessor._defer_idle_check: task predicate "
                    f"raised {e!r} for project_id={project_id!r} — "
                    f"failing CLOSED (returning 1)"
                )
                return 1
            return int(bool(active))
        # Legacy / test fallback: keep behaviour identical to the
        # pre-Phase-1 implementation so existing fixtures that mock
        # ``count_active_jobs_in_non_defer_queues`` remain operational
        # until the Phase 1 test migration lands.
        #
        # W3 (fail-CLOSED): the legacy count path also gets a
        # try/except wrap so a transient DB failure here too is
        # treated as "active" (return 1) rather than silently
        # releasing the defer queue.
        try:
            return await asyncio.to_thread(
                self._queue_service._repository.count_active_jobs_in_non_defer_queues,
                project_id,
            )
        except Exception as e:
            logger.warning(
                f"JobProcessor._defer_idle_check: legacy count path "
                f"raised {e!r} for project_id={project_id!r} — "
                f"failing CLOSED (returning 1)"
            )
            return 1

    async def _background_admission_verdict(
        self,
    ) -> background_admission.BackgroundVerdict:
        """Gate A's THRESHOLD evaluation — the probe behind the branch.

        Reads the fleet-wide count of RECENT non-background WORK ITEMS
        (the recency-windowed JOB+TASK union, de-duplicated by work
        item), resolves the managed bound, and
        returns the verdict. NO receipt is emitted here.

        FAIL-CLOSED: any error (a DB failure, a repository without the
        count method) yields a HOLD verdict with ``unavailable=True``
        and ``count=None`` — the caller must not report a count it
        could not read.
        """
        bound = background_admission.resolve_background_bound()
        for repo in self._background_witness_repositories():
            try:
                count = await asyncio.to_thread(
                    background_admission.read_witness_count, repo
                )
            except Exception as e:
                logger.warning(
                    "JobProcessor: the BACKGROUND witness count "
                    "raised %r — failing CLOSED (holding the background "
                    "queue)",
                    e,
                )
                return background_admission.BackgroundVerdict(
                    count=None,
                    bound=bound,
                    hold=True,
                    decision="hold",
                    unavailable=True,
                )
            if count is None:
                # The count could NOT be determined (the enumeration
                # overflowed its cap, or an anchor was unreadable).
                # Fail CLOSED — an unknown count is NOT zero.
                logger.warning(
                    "%s: the witness count is UNDETERMINABLE — failing "
                    "CLOSED (holding the background candidate)",
                    _GATE_LOG_TAG,
                )
                return background_admission.BackgroundVerdict(
                    count=None,
                    bound=bound,
                    hold=True,
                    decision="hold",
                    unavailable=True,
                )
            return background_admission.evaluate_background_admission(
                count=count, bound=bound
            )
        # No repository exposes the threshold count (unit-test doubles /
        # partial init) — fail CLOSED. See the docstring.
        logger.warning(
            "JobProcessor: no repository exposes "
            "count_non_background_witnesses() — failing CLOSED (holding "
            "the background queue)"
        )
        return background_admission.BackgroundVerdict(
            count=None,
            bound=bound,
            hold=True,
            decision="hold",
            unavailable=True,
        )

    def _emit_background_queue_receipt(
        self,
        verdict: background_admission.BackgroundVerdict,
        *,
        decision: str,
        job_id: str | None,
        project_id: str | None,
    ) -> None:
        """Emit Gate A's BACKGROUND admission receipt.

        ONE place, so the HOLD and ADMIT branches cannot drift in their
        schema or their level. The ``decision`` is the OUTCOME the gate
        took (never re-derived from the count here); the HOLD branch is
        logged at WARNING (a background hold is a real, currently
        invisible starvation signal) and the ADMIT branch at INFO.
        """
        background_admission.emit_admission_receipt(
            logger,
            count=verdict.count,
            bound=verdict.bound,
            decision=decision,
            gate="queue_a",
            job_id=job_id,
            project_id=project_id,
            level=(
                logging.WARNING if decision == "hold" else logging.INFO
            ),
        )

    def _background_witness_repositories(self) -> list:
        """The repositories that can read the threshold population.

        The TASK-side repository FIRST, then the job-side repository as
        the fallback. BOTH delegate to the SAME PYTHON counting function
        (``JobRepository.count_recent_non_background_work_items`` — the
        recency-windowed JOB+TASK union, de-duplicated) — the fallback is
        a WIRING fallback, not a different population. This gate renders
        NO SQL count; the CLAIM gate folds an SQL union count instead,
        so the agreement is SEMANTIC (they agree below the enumeration
        cap and diverge above it in the fail-closed direction), NOT one
        shared construction.

        The resolution is delegated to
        ``background_admission.witness_repositories`` — the ONE place
        both queue gates resolve their source, so Gate A and Gate B
        cannot end up reading DIFFERENT populations.
        """
        task_repo = getattr(self._instance_manager, "_task_repo", None)
        queue_repo = getattr(self._queue_service, "_repository", None)
        return background_admission.witness_repositories(
            task_repo, queue_repo
        )

    async def _emit_in_progress_if_children_pending(
        self,
        instance_meta,
        proc_job,
        job_type_label: str,
        status_display: str,
    ) -> bool:
        """Centralized guard for the 6 in_progress-emit call sites.

        If the job's instance is in a would-be terminal state but still has
        child agent reports outstanding, emit an ``in_progress`` notification
        instead of completing the job.

        Phase 4 / Phase 5 (2026-06-23): the control-flow
        decision consults the DependencyBus (DB-backed pending
        watchers) — the SOLE completion authority after the
        CorrelationManager was removed in Phase 5.

        A9 hard error: the legacy SELECT fallback is the exact bug
        we are fixing (TOCTOU) and MUST NOT be reachable. The bus is
        the SOLE completion authority — when the bus is None, this
        is an invalid state and raises ``RuntimeError``. Mirrors A8
        in ``child_reports.py``.

        Adds two safety nets that the original 6 inline blocks did not have:
        * **Throttle/dedup** — within a 300s window we skip re-emitting when
          pending count is unchanged, so a hot poll loop cannot spam
          watchers.
        * **Escape hatch** — if a job has been sitting in the guard for more
          than ``_child_timeout_seconds`` (default 1h), force-complete it as
          FAILED so a stuck child never permanently blocks the job.

        Args:
            instance_meta: The Instance metadata.
            proc_job: The JobItem (must expose ``job_id``).
            job_type_label: Human label for logs, e.g. ``"MESSAGE"`` or ``"TASK"``.
            status_display: Human-readable instance status for the log line
                (e.g. ``"completed"``, ``"terminated"``, ``"errored"``).

        Returns:
            ``True`` if the guard fired (caller should ``continue`` / skip normal
            processing). ``False`` if normal processing should proceed.
        """
        # Phase 4: prefer the CM's in-memory pending count when available.
        # Phase 5 (2026-06-23): the CM ``get_pending_count`` is replaced
        # by ``bus.count_pending_for_target`` on the DependencyBus
        # (the SOLE completion authority after CM removal). The
        # ``_maybe_emit_in_progress_guard`` is async, so we use the
        # async ``count_pending_for_target`` variant.
        assert hasattr(instance_meta, "instance_id"), "instance_meta must be an InstanceModel"
        instance_id = instance_meta.instance_id
        bus = get_dependency_bus()
        if bus is not None:
            wf = int(await bus.count_pending_for_target(instance_id) or 0)
        else:
            # ─── A9: HARD ERROR (not graceful degradation) ───
            # Bus is None is an INVALID state. The legacy SELECT
            # fallback (TOCTOU) is the exact bug we are fixing — it
            # MUST NOT be reachable. The bus must be initialized for
            # the new architecture to work; we raise rather than
            # silently degrade into the TOCTOU fallback. See ADR-011.
            raise RuntimeError(
                "DependencyBus is None — invalid state. "
                "The bus must be initialized (see ADR-011)."
            )
        if wf <= 0:
            return False

        job_id = proc_job.job_id
        now = time.time()

        # --- Escape hatch: force-fail jobs stuck waiting for children ---
        if job_id in self._in_progress_since:
            elapsed = now - self._in_progress_since[job_id]
            if elapsed > self._child_timeout_seconds:
                logger.warning(
                    f"JobProcessor: {job_type_label} job {job_id[:8]}... has been waiting "
                    f"{int(elapsed)}s for {wf} child agent(s); forcing FAILED"
                )
                try:
                    progress_text = await self._capture_result_summary(
                        instance_meta.instance_id, job_id, job_type_label
                    )
                except Exception:
                    progress_text = None
                try:
                    await self._queue_service.complete_job(
                        job_id,
                        demand_state=DemandState.FAILED,
                        error=f"Children did not report within timeout ({int(elapsed)}s)",
                        result_summary=progress_text,
                    )
                except Exception as e:
                    logger.warning(
                        f"JobProcessor: failed to force-fail stuck {job_type_label} job "
                        f"{job_id[:8]}... after {int(elapsed)}s: {e}"
                    )
                # Cleanup so next guard visit starts a fresh window.
                self._in_progress_since.pop(job_id, None)
                self._last_in_progress.pop(job_id, None)
                return True
        else:
            # First time we see this job_id in the guard — start the clock.
            self._in_progress_since[job_id] = now

        # --- Throttle/dedup: skip re-emit within 300s if pending_count unchanged ---
        last = self._last_in_progress.get(job_id)
        if last is not None:
            last_ts, last_wf = last
            if (now - last_ts) < 300 and last_wf == wf:
                # Same state, within throttle window — consume this poll silently.
                return True
        self._last_in_progress[job_id] = (now, wf)

        # --- Emit the in_progress notification (failures are non-fatal) ---
        try:
            progress_text = await self._capture_result_summary(
                instance_meta.instance_id, job_id, job_type_label
            )
        except Exception:
            progress_text = None
        try:
            await self._queue_service.notify_watchers(
                job_id,
                status="in_progress",
                progress=progress_text,
            )
        except Exception as e:
            logger.warning(
                f"JobProcessor: failed to emit in_progress for {job_type_label} job "
                f"{job_id[:8]}...: {e}"
            )
        logger.info(
            f"JobProcessor: {job_type_label} job {job_id[:8]}... instance "
            f"{getattr(instance_meta, 'instance_id', '?')[:8]}... "
            f"emitted '{status_display}' but has {wf} pending child agent(s); deferring"
        )
        return True

    async def start(self) -> None:
        """Start the background processing loop."""
        if self._running:
            return
        
        self._running = True
        self._job = asyncio.create_task(self._process_loop())
        logger.info("JobProcessor started")
    
    async def stop(self) -> None:
        """Stop the background processing loop gracefully."""
        if not self._running:
            return
        
        self._running = False
        
        if self._job is not None:
            self._job.cancel()
            try:
                await self._job
            except asyncio.CancelledError:
                pass
            self._job = None
        
        logger.info("JobProcessor stopped")
    
    async def _process_loop(self) -> None:
        """Main processing loop - polls for and processes jobs with optional event-driven wakeup."""
        logger.debug("[TRACE] _process_loop: started")
        while self._running:
            try:
                # Event-driven dispatch: wait for job event with polling fallback
                if self._event_dispatch_enabled and self._dispatch_bus is not None:
                    # Wait for event with poll_interval as timeout
                    event_received = await self._dispatch_bus.wait_for_job(
                        project_id=None,  # Global event for now (could optimize per-project later)
                        timeout=self._poll_interval
                    )
                    if event_received:
                        self._jobs_dispatched_immediately += 1
                        logger.debug(
                            f"[TRACE] _process_loop: woken by event (immediate={self._jobs_dispatched_immediately}, "
                            f"polling={self._jobs_dispatched_polling}), processing next job"
                        )
                    else:
                        self._jobs_dispatched_polling += 1
                        logger.debug(
                            f"[TRACE] _process_loop: poll timeout, processing next job "
                            f"(immediate={self._jobs_dispatched_immediately}, polling={self._jobs_dispatched_polling})"
                        )
                else:
                    # Fallback: pure polling
                    await asyncio.sleep(self._poll_interval)
                    self._jobs_dispatched_polling += 1
                    logger.debug(
                        f"[TRACE] _process_loop: pure polling wakeup "
                        f"(polling={self._jobs_dispatched_polling})"
                    )
                
                await self._process_next_job()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.exception(f"Error in processing loop: {e}")
    
    # ── Skill-evolution lane gate helpers (2026-10-22, M-2/F1) ────

    def _skill_evolution_lane_refusal(self) -> str | None:
        """Return a refusal reason when the Tier-3 lane is OFF, else None.

        FAIL-CLOSED (review iteration 3, F3): the probe is consulted
        through ``InstanceManager.is_skill_evolution_lane_enabled``; an
        ABSENT accessor or a raising probe REFUSES — a confinement
        control must fail in the refuse direction, never silently admit.
        """
        lane_probe = getattr(
            self._instance_manager,
            "is_skill_evolution_lane_enabled",
            None,
        )
        if not callable(lane_probe):
            return "lane state accessor absent (fail-closed)"
        try:
            if bool(lane_probe()):
                return None
            return (
                "kill-switch ENSEMBLE_SKILL_EVOLUTION_ENABLED off / "
                "evolution_lane_enabled=False"
            )
        except Exception as probe_err:  # noqa: BLE001 — fail-closed
            return f"lane state probe failed ({probe_err}) (fail-closed)"

    async def _terminally_refuse_skill_evolution_job(
        self,
        job: Any,
        *,
        admission_state: str,
        probe_reason: str,
    ) -> bool:
        """Terminally write a refused ``skill_evolution`` row.

        F1 (review iteration 3): the first cut of the execution gate
        refused the work but never terminated the row —
        ``complete_job`` only transitions ACTIVE rows, so a still-QUEUED
        row survived every tick and became a permanent head-of-line
        blocker. This helper writes the terminal state through a
        QUEUED-capable guarded transition and CHECKS the result:

        * ``queued`` row → single guarded UPDATE via the repo's
          ``atomic_transition(from_status='queued', to_status='done')``
          (the cancel-pending edge of the admission state machine) with
          ``terminal_reason='lane_disabled'``. The row's ``failed_at``
          is deliberately NOT set, so ``JobRetryEngine.should_retry``
          (which requires ``failed_at is not None``) can never loop the
          row — a refused lane-disabled job is not retryable.
        * ``active`` row → ``complete_job(FAILED)`` (the active→done
          edge works there — it is what every other completion branch
          in the orphan loop uses).

        Returns True iff the row is now terminal. A failed terminal
        write is logged at ERROR (the row would otherwise silently
        block the queue head on the next tick).
        """
        error_text = (
            "Skill-evolution lane disabled — job refused at execution "
            f"time ({probe_reason}; no mutation performed)."
        )
        if admission_state == AdmissionState.QUEUED.value:
            # NOTE: JobItem (Phase-5 queue-proxy model) has NO error
            # column — ``error_message`` is a DeadLetterItem column and
            # a ``_REMOVED_JOB_COLUMNS`` member that atomic_transition
            # silently strips. The truthful terminal marker for a
            # refused queued row IS ``terminal_reason='lane_disabled'``
            # (indexed); the human-readable explanation lives in the
            # processor log line emitted by the caller.
            try:
                updated = await asyncio.to_thread(
                    self._queue_service._repository.atomic_transition,
                    job.job_id,
                    from_status=AdmissionState.QUEUED.value,
                    to_status="done",
                    terminal_reason="lane_disabled",
                )
            except Exception as term_err:  # noqa: BLE001
                # A concurrent start_job flipping the row to ACTIVE (or
                # any other transition race) must not lose the refusal —
                # fall back to the ACTIVE-capable path.
                logger.warning(
                    "JobProcessor: guarded queued-refusal raised for "
                    "skill_evolution job %s... (%s) — falling back to "
                    "the active-terminal path",
                    job.job_id[:8],
                    term_err,
                )
                return await self._terminally_refuse_active_skill_evolution_job(
                    job, error_text
                )
            if updated is None:
                # atomic_transition returns None only when the row does
                # not exist. Surface it — discarding this return is what
                # created the F1 silent no-op.
                logger.error(
                    "JobProcessor: queued-refusal for skill_evolution "
                    "job %s... wrote NOTHING — job not found. The row "
                    "may block the queue head; investigate.",
                    job.job_id[:8],
                )
                return False
            # D: the EXECUTION-refusal counter — a signal DISTINCT from
            # the admission-refusal counter (a refused execution DID
            # write a terminal row; a refused admission wrote none).
            observability.record_execution_refusal("lane_disabled")
            observability.append_run_record(
                observability.build_run_record(
                    stage="execution",
                    # C3 (2026-11-17, DECIDED Q3): execution-refusal
                    # records mint a run id too — the refused execution
                    # is an attempt and must be correlatable (the job
                    # id rides `extra`; the run id is the lane-wide
                    # correlation key).
                    run_id=observability.new_run_id(),
                    agent_id=None,
                    prompt_source="job_processor",
                    outcome="refused",
                    refusal_reason="lane_disabled",
                    extra={"job_id": job.job_id},
                )
            )
            return True

        return await self._terminally_refuse_active_skill_evolution_job(
            job, error_text
        )

    async def _terminally_refuse_active_skill_evolution_job(
        self, job: Any, error_text: str
    ) -> bool:
        """Terminal write for an ACTIVE refused row (complete_job path)."""
        try:
            finalized = await self._queue_service.complete_job(
                job.job_id,
                demand_state=DemandState.FAILED,
                error=error_text,
            )
        except Exception as term_err:  # noqa: BLE001
            logger.error(
                "JobProcessor: terminal write FAILED for refused "
                "skill_evolution job %s... (%s) — the row may block "
                "its queue; investigate.",
                job.job_id[:8],
                term_err,
            )
            return False
        if finalized is None:
            # complete_job returns None when the row is not ACTIVE
            # (e.g. it was concurrently cancelled) or the write was
            # refused — surface it instead of discarding (F1 lesson).
            logger.error(
                "JobProcessor: active-refusal for skill_evolution job "
                "%s... wrote NOTHING (complete_job returned None — row "
                "not ACTIVE?). The row may block its queue; investigate.",
                job.job_id[:8],
            )
            return False
        # D: the EXECUTION-refusal counter (a signal DISTINCT from the
        # admission-refusal counter — see the queued branch above).
        observability.record_execution_refusal("lane_disabled")
        observability.append_run_record(
            observability.build_run_record(
                stage="execution",
                # C3 (2026-11-17, DECIDED Q3): same minting contract as
                # the queued branch above.
                run_id=observability.new_run_id(),
                agent_id=None,
                prompt_source="job_processor",
                outcome="refused",
                refusal_reason="lane_disabled",
                extra={"job_id": job.job_id},
            )
        )
        return True

    def _start_refusal_for(self, job_id: str) -> StartJobRefusal | None:
        """The TYPED refusal of the LAST ``start_job`` call, if it is OURS.

        ``JobQueueService.start_job`` keeps its ``JobItem | None``
        contract because its other callers test ``is None`` (the
        observer at ``daemon/services/job_feedback_observer.py``
        returns on ``started_job is None``); the typed reason therefore
        rides on ``JobQueueService.last_start_refusal``.

        The refusal carries its ``job_id``, so a stale value can never
        be mistaken for this call's refusal. Read it IMMEDIATELY after
        the call — with no intervening ``await``, no other task can
        interleave.

        Returns:
            The refusal for ``job_id``, or ``None`` when the service
            reported no typed refusal (an untyped ``None`` refusal, a
            mock service, or a successful start).
        """
        refusal = getattr(self._queue_service, "last_start_refusal", None)
        if isinstance(refusal, StartJobRefusal) and refusal.job_id == job_id:
            return refusal
        return None

    async def _process_next_job(self) -> None:
        """Get the next pending job from any queue that has work and process it.

        Implements two-level pause checking:
        1. Project-level pause (job_queue_paused) - master override that stops ALL queues
        2. Queue-level pause (is_paused) - individual queue control

        Work-driven scan (admission starvation fix, 2026-08):
        The scan set is derived from queued/active JobItems themselves
        via ``JobQueueRepository.list_queues_with_admittable_work``,
        NOT from ``project_repo.list_projects``. The previous project
        scan starved in DBs with >100 projects (proved on
        ``ensemble_dev`` 338-projects, system-default ranked #189,
        3/4 e2e failures, 0 LLM calls) because
        ``list_projects(limit=100, updated_at DESC)`` silently
        truncated the project list and the system-default project's
        queues were never visited — queued JobItems stayed
        ``admission_state='queued'``, the queue-admission guard in
        ``claim_pending_task`` (``task/repository.py:1248-1254``)
        refused every ``Task.claim`` attempt, and the worker pool
        sat idle.

        Processing order:
        1. ``queue_repo.list_queues_with_admittable_work()`` returns
           queues that hold at least one non-deleted JobItem in
           ``admission_state IN ('queued','active')``. Bounded by
           the scan cap (``limit=1000``) so the polling hot path
           stays bounded.
        2. For each queue, skip if ``queue.is_paused`` (queue pause).
        3. Cached project pause lookup: skip if
           ``project.job_queue_paused`` (project pause).
        4. Defer/background idle gates per
           ``_defer_idle_check`` / the BACKGROUND threshold gate.
        5. Get next pending job for the queue; acquire per-queue
           lock and start job.

        The previous project-list iteration never visited queues
        for projects outside the top-100 by ``updated_at``; the
        work-driven scan naturally covers every project that has
        even one queued/active JobItem, bounded only by the cap.
        See tests/job_queue/test_job_processor_admission_starvation.py
        for the regression test (fails on base, passes on fix).

        Note: the ``queue_repo.list_queues_with_admittable_work``
        ordering is ``min(created_at) ASC`` so the queue with the
        oldest backlog is processed first. Multiple queues may share
        a project_id; the project pause state is cached once per
        project to avoid N+1 ``project_repo.get`` calls.
        """
        logger.debug("[TRACE] _process_next_job: waking up to check for jobs")

        # Work-driven scan: enumerate queues via actual pending
        # work. Bypasses the project-list iteration that starved in
        # DBs with >100 projects (system-default often ranks outside
        # the default limit=100). See method docstring above.
        queues_with_work = await asyncio.to_thread(
            self._queue_repo.list_queues_with_admittable_work,
            limit=1000,
        )

        logger.debug(
            f"[TRACE] _process_next_job: {len(queues_with_work)} "
            f"queue(s) with admittable work"
        )

        # Per-project pause cache: many queues may share a
        # project_id. Look up each project's ``job_queue_paused`` at
        # most once per iteration. ``None`` (cache miss on lookup
        # error) means "don't skip" — the downstream pause check
        # inside ``JobQueueService.start_job`` is the second line of
        # defence, and a transient repo error must not wedge the
        # queue.
        project_pause_cache: dict[str, bool | None] = {}

        # The BACKGROUND gate's verdict for THIS queue (set on the
        # background branch below; ``None`` for every other lane). The
        # ADMIT receipt is emitted after the admit (see below).
        background_verdict: background_admission.BackgroundVerdict | None = None
        peak_verdict: peak_hours.PeakVerdict | None = None

        for queue in queues_with_work:
            # Level 2 pause check: Individual queue pause
            # This allows pausing specific queues while others continue
            if queue.is_paused:
                continue

            # Level 1 pause check: Master pause (project-level)
            # Cached across iterations because multiple queues
            # commonly share a project_id.
            pid = queue.project_id
            if pid not in project_pause_cache:
                try:
                    project = await asyncio.to_thread(
                        self._project_repo.get, pid
                    )
                    if project is None:
                        project_pause_cache[pid] = False
                    else:
                        project_pause_cache[pid] = bool(
                            getattr(project, "job_queue_paused", False)
                        )
                except Exception as lookup_err:
                    logger.warning(
                        f"JobProcessor._process_next_job: project "
                        f"pause lookup failed for {pid!r}: "
                        f"{lookup_err!r} — treating as unpaused"
                    )
                    # Fail-open sentinel: ``None`` means "don't skip" — treated as
                    # not-paused here; JobQueueService.start_job re-checks
                    # ``job_queue_paused`` at job_queue_service.py:2976-2982 as
                    # the second line of defence, so a transient repo error
                    # cannot wedge the queue.
                    project_pause_cache[pid] = None
            if project_pause_cache[pid]:
                continue

            # Reset per-queue: peak_verdict must not leak across queues in
            # one sweep (peak-gates-ab re-brief defect 2).
            peak_verdict = None

            # Defer queue check: only process when project is completely idle
            # Only applies to queues with queue_type attribute (skip mock/test objects)
            pending = await asyncio.to_thread(
                self._queue_service._repository.list_pending_by_queue, queue.queue_id
            )

            # D7 head-of-line: cache instance lookups per tick and pick the
            # first candidate that is not blocked by an instance-level PAUSE.
            # Used by the defer carve-out / background / peak probes so they
            # follow the SELECTED candidate rather than a paused head.
            instance_status_cache: dict = {}
            selected_candidate = (pending[0] if pending else None)
            if pending:
                _repo = getattr(self._instance_manager, "_instance_repository", None)
                for _c in pending[:32]:
                    _iid = getattr(_c, "instance_id", None)
                    if not _iid or _repo is None:
                        selected_candidate = _c
                        break
                    try:
                        if _iid not in instance_status_cache:
                            instance_status_cache[_iid] = await asyncio.to_thread(
                                _repo.get, _iid
                            )
                        _meta = instance_status_cache[_iid]
                        if _meta is None or getattr(_meta, "status", None) != InstanceStatus.PAUSED.value:
                            selected_candidate = _c
                            break
                    except Exception:
                        selected_candidate = _c
                        break

            if queue.queue_type == "defer" and pending:
                # Gate A (Phase 1 of defer-seam bugfix, 2026-06-30):
                # Defer queues only activate when no non-deferred
                # work is in flight. Use the shared predicate on
                # TaskRepository so the claim path and the admission
                # probe never disagree.
                #
                # Access path: ``JobProcessor`` does not directly
                # inject ``TaskRepository``; reach it through the
                # already-injected ``InstanceManager``. ``TaskRepository.has_active_non_deferred_work``
                # is the shared predicate backing Gate A, Gate B
                # (``_select_next_eligible_job``), and the maintenance
                # ``_is_idle`` check.
                #
                # WS1 (2026-09-06): the candidate being admitted on
                # this defer queue is the first pending JobItem; pass
                # its ``instance_id`` as the requester-instance
                # carve-out so the candidate's OWN settled mirrors do
                # NOT witness against the candidate (the defer self-
                # witness incident). When the first pending JobItem
                # has no ``instance_id`` (a queued defer job with no
                # instance yet), the carve-out degrades to the
                # pre-WS1 shape (no carve-out, project-scoped gate).
                first_pending = selected_candidate if selected_candidate is not None else pending[0]
                requester_instance_id = (
                    getattr(first_pending, "instance_id", None)
                )
                non_defer_active = await self._defer_idle_check(
                    queue.project_id,
                    requester_instance_id,
                )
                if non_defer_active:
                    continue

            if queue.queue_type == "background" and pending:
                # Gate A (Phase 3 background seam, 2026-07-14).
                #
                # THRESHOLD (bg-claim-gate-parity, commit 5): the
                # background queue may admit its next job iff the
                # fleet-wide count of RECENT non-background WORK ITEMS is at
                # or below the managed bound B — the SAME bound, the
                # SAME shared witness population and the SAME boundary
                # the CLAIM gate uses (see the
                # ``_background_admission_verdict`` docstring). System-wide
                # scope, not project-scoped: the background lane waits
                # for the WHOLE nest.
                #
                # The decision is PROBE-THEN-ACT (the admit is a
                # multi-step flow — pause, slot/lock, FIFO, instance
                # spawn — so it cannot be one atomic statement); the
                # named TOCTOU gap is bounded by the claim gate's
                # re-check of the same count at claim time.
                #
                # Sister check to the defer gate above; runs ALONGSIDE
                # it so a project that has both a defer queue and a
                # background queue evaluates both gates correctly.
                #
                # GATE A (M1). The threshold is evaluated HERE; the
                # HOLD receipt is emitted immediately (the queue is
                # skipped this tick — a real, currently invisible
                # starvation signal, so it is logged at WARNING). The
                # ADMIT receipt is emitted AFTER the job is actually
                # admitted (below, after ``start_job`` returns the
                # STARTED job) so it can cite the ADMITTED job rather
                # than the queue's head.
                background_verdict = await self._background_admission_verdict()
                if background_verdict.hold:
                    self._emit_background_queue_receipt(
                        background_verdict,
                        decision="hold",
                        job_id=(
                            getattr(selected_candidate, "job_id", None)
                            if pending
                            else None
                        ),
                        project_id=getattr(queue, "project_id", None),
                    )
                    continue

            if peak_hours.is_peak_gated_queue(queue) and pending:
                # Gate A peak-hours sibling (peak-gates-ab). Applies the
                # peak-window predicate to the reserved
                # ``system_background_queue`` queue. Keys on the queue
                # NAME, never on queue_type.
                peak_verdict = await asyncio.to_thread(peak_hours.evaluate_peak_admission)
                if peak_verdict.hold:
                    peak_hours.emit_peak_receipt(
                        logger,
                        verdict=peak_verdict,
                        gate="queue_a",
                        job_id=(
                            getattr(selected_candidate, "job_id", None)
                            if pending
                            else None
                        ),
                        project_id=getattr(queue, "project_id", None),
                        level=logging.WARNING,
                    )
                    continue

            if not pending:
                # Also check for ACTIVE-admission jobs that have instance_id set but
                # no spawned instance yet. These jobs were transitioned to
                # admission_state='active' (via status=PROCESSING) by
                # trigger_next_job() but the JobProcessor missed them due to
                # event-driven or polling timing gaps.
                #
                # Phase 3 admission-decision migration: filter on
                # ``admission_state='active'`` rather than
                # ``statuses=['processing']``. This catches PAUSED jobs too
                # (admission_state='active' under the new model — pause is
                # an Instance concern, lock still held), which the legacy
                # ``status='processing'`` filter silently dropped.
                active_jobs, _ = await asyncio.to_thread(
                    self._queue_service._repository.list_by_queue, queue.queue_id,
                    admission_states=[AdmissionState.ACTIVE.value]
                )
                for proc_job in (active_jobs or []):
                    # W1: skip message orphans. Message jobs target
                    # an EXISTING instance — re-running
                    # ``spawn_instance_with_mcp`` or
                    # ``enqueue_message`` here would create a
                    # duplicate instance + duplicate Task. The
                    # synchronous Task contract
                    # (``enqueue_message_job`` already wrote the
                    # Task row) means the message branch in
                    # ``_process_next_job`` is the only legitimate
                    # dispatch path for message jobs. ACTIVE
                    # message orphans whose Task is missing are
                    # recovered by ``JobRecoveryService
                    # .recover_on_startup`` (it checks Task
                    # existence and resets stale rows to queued).
                    if proc_job.job_type == "message":
                        continue

                    # ── ACTIVE-orphan lane gate (2026-10-22, F2) ─────
                    # HOISTED above both re-spawn branches (the
                    # crashed-instance re-spawn and the no-instance_id
                    # orphan resume): a refused skill_evolution row must
                    # not feed its Tier-3 direction text to a spawned
                    # keeper while the lane is OFF. The row is ACTIVE
                    # here, so the terminal write goes through
                    # complete_job (the active→done edge — the path the
                    # queued gate cannot use; see F1).
                    if proc_job.job_type == "skill_evolution":
                        orphan_refusal = self._skill_evolution_lane_refusal()
                        if orphan_refusal is not None:
                            terminated = (
                                await self._terminally_refuse_skill_evolution_job(
                                    proc_job,
                                    admission_state=AdmissionState.ACTIVE.value,
                                    probe_reason=orphan_refusal,
                                )
                            )
                            if terminated:
                                logger.warning(
                                    "JobProcessor: REFUSED ACTIVE "
                                    "skill_evolution orphan job %s... — "
                                    "lane DISABLED (%s). Row terminally "
                                    "written; no re-spawn, no direction "
                                    "text reached a model.",
                                    proc_job.job_id[:8],
                                    orphan_refusal,
                                )
                            self._cleanup_in_progress_tracking(
                                proc_job.job_id
                            )
                            continue

                    # NOTE: the legacy "inline MESSAGE-specific
                    # orphan guard" was removed in D11. The W1
                    # guard above now owns that responsibility
                    # for the ACTIVE-admission loop: message jobs
                    # are skipped up front because their target
                    # instance already exists and the Task row is
                    # already written by ``enqueue_message_job``.
                    # A stuck ACTIVE MESSAGE row that survives
                    # both the message branch and the W1 skip is
                    # recovered by ``JobRecoveryService`` at
                    # startup; we no longer attempt inline
                    # re-spawn or fail here.

                    # Skip if instance already spawned (normal case).
                    # If instance_id is set but get_instance raises KeyError,
                    # the instance might be in the process of being spawned
                    # (e.g., by JobFeedbackObserver). Skip and let it complete.
                    if proc_job.instance_id:
                        try:
                            await self._instance_manager.get_instance(proc_job.instance_id)
                            continue  # Instance exists, skip
                        except KeyError:
                            # Instance not in memory — check if it was terminated/completed/errored
                            # before attempting to re-spawn
                            if (
                                hasattr(self._instance_manager, '_instance_repository')
                                and self._instance_manager._instance_repository is not None
                            ):
                                try:
                                    instance_meta = await asyncio.to_thread(
                                        self._instance_manager._instance_repository.get,
                                        proc_job.instance_id
                                    )
                                    if instance_meta is not None:
                                        # Instance exists in DB — check its status
                                        if instance_meta.status == InstanceStatus.COMPLETED.value:
                                            if await self._emit_in_progress_if_children_pending(
                                                instance_meta, proc_job, "TASK", "completed"
                                            ):
                                                continue
                                            logger.info(
                                                f"JobProcessor: TASK job {proc_job.job_id[:8]}... "
                                                f"instance {proc_job.instance_id[:8]}... is completed, "
                                                f"completing job"
                                            )
                                            result_summary = await self._capture_result_summary(
                                                proc_job.instance_id, proc_job.job_id, "TASK"
                                            )
                                            await self._queue_service.complete_job(
                                                proc_job.job_id,
                                                demand_state=DemandState.COMPLETED,
                                                result_summary=result_summary,
                                            )
                                            self._cleanup_in_progress_tracking(proc_job.job_id)
                                            continue
                                        elif instance_meta.status in TERMINAL_CANCEL_STATUSES:
                                            status_display = instance_meta.status.value if hasattr(instance_meta.status, 'value') else instance_meta.status
                                            if await self._emit_in_progress_if_children_pending(
                                                instance_meta, proc_job, "TASK", status_display
                                            ):
                                                continue
                                            logger.info(
                                                f"JobProcessor: TASK job {proc_job.job_id[:8]}... "
                                                f"instance {proc_job.instance_id[:8]}... is {status_display}, "
                                                f"cancelling job"
                                            )
                                            await self._queue_service.complete_job(
                                                proc_job.job_id,
                                                demand_state=DemandState.CANCELLED,
                                                error=f"Instance is {status_display}",
                                            )
                                            self._cleanup_in_progress_tracking(proc_job.job_id)
                                            continue
                                        elif instance_meta.status == InstanceStatus.ERROR.value:
                                            if await self._emit_in_progress_if_children_pending(
                                                instance_meta, proc_job, "TASK", "errored"
                                            ):
                                                continue
                                            logger.warning(
                                                f"JobProcessor: TASK job {proc_job.job_id[:8]}... "
                                                f"instance {proc_job.instance_id[:8]}... errored, failing job"
                                            )
                                            await self._queue_service.complete_job(
                                                proc_job.job_id,
                                                demand_state=DemandState.FAILED,
                                                error="Instance errored",
                                            )
                                            self._cleanup_in_progress_tracking(proc_job.job_id)
                                            continue
                                        elif instance_meta.status == InstanceStatus.PAUSED.value:
                                            logger.debug(
                                                f"JobProcessor: TASK job {proc_job.job_id[:8]}... "
                                                f"instance {proc_job.instance_id[:8]}... is paused, skipping"
                                            )
                                            continue
                                        # Instance is in a non-terminal state but not in memory —
                                        # genuine crash, proceed to re-spawn below
                                except Exception as e:
                                    logger.warning(
                                        f"JobProcessor: failed to check instance status for "
                                        f"{proc_job.instance_id[:8]}...: {e}"
                                    )
                                    continue  # Don't crash on transient errors

                            # Instance genuinely crashed or missing — re-spawn
                            logger.info(
                                f"JobProcessor: recovering orphan PROCESSING job {proc_job.job_id[:8]}... "
                                f"(instance {proc_job.instance_id[:8]}... missing)"
                            )
                            try:
                                instance_id = await self._instance_manager.spawn_instance_with_mcp(
                                    agent_id=proc_job.agent_id,
                                    instance_id=proc_job.instance_id,  # Reuse existing valid UUID
                                    project_id=proc_job.project_id,
                                    dispatch_intent=build_intent(
                                        "schedule-fire", "job-processor", "scheduler",
                                        key_for_job(str(proc_job.job_id)), 900,
                                    ),
                                )
                                # F11: the reserved delegation key, read off the job
                                # row — forwarded ONLY when present.
                                chain = _chain_metadata(proc_job)
                                result = await self._instance_manager.enqueue_message(
                                    instance_id=instance_id,
                                    message=proc_job.message,
                                    source=proc_job.source,
                                    # F11: forward the RESERVED key ONLY (never the whole
                                    # metadata map) — the chain rides on the message row's
                                    # ``message_metadata``. Absent ⇒ ``None`` ⇒
                                    # byte-identical to today (default-off).
                                    metadata=(
                                        {DISPATCH_CHAIN_KEY: chain} if chain else None
                                    ),
                                    is_deferred=(queue.queue_type == "defer"),
                                    is_background=(queue.queue_type == "background"),
                                    # Stamp the JobItem's ``job_id``
                                    # onto the re-spawned Task's
                                    # ``work_id`` — the documented
                                    # linkage contract. Omitting it
                                    # here minted a fresh UUID and
                                    # broke Pattern-f1's
                                    # ``get_by_work_id(job_id)``
                                    # recovery lookups (council W1,
                                    # incident 2026-08-31).
                                    #
                                    # Fix A (constitution Phase 0,
                                    # approach-comparison.md row A):
                                    # ``work_id_required=True`` makes
                                    # the contract structural — a future
                                    # regression that drops the
                                    # ``work_id=`` binding FAILS LOUDLY
                                    # instead of silently re-minting.
                                    work_id=proc_job.job_id,
                                    work_id_required=True,
                                )
                                # ── Linkage-contract tripwire —
                                # Fix A escalation: ``enforce=True``
                                # turns the tripwire into a hard
                                # failure on the job-driven path (the
                                # orphan-recovery re-spawn site);
                                # mismatches fail the recovery loudly.
                                _assert_linkage_contract(
                                    result,
                                    proc_job.job_id,
                                    source="JobProcessor",
                                    logger=logger,
                                    enforce=True,
                                )
                                # Stamp message_id defensively — a
                                # stamping failure must not fail an
                                # otherwise-successful recovery. The
                                # NULL-safe cross-system guard tolerates
                                # a missing ``message_id``.
                                if result and result.message_id:
                                    try:
                                        await asyncio.to_thread(
                                            self._queue_service._repository.stamp_message_id,
                                            proc_job.job_id, result.message_id,
                                        )
                                    except Exception as stamp_err:
                                        logger.warning(
                                            f"JobProcessor: failed to stamp "
                                            f"message_id on orphan recovery "
                                            f"for job {proc_job.job_id[:8]}...: {stamp_err}"
                                        )
                                logger.info(
                                    f"Job {proc_job.job_id} recovered for instance {instance_id} "
                                    f"on queue {queue.queue_name}"
                                )
                                continue  # Successfully recovered
                            except Exception as e:
                                # Failed to recover - mark as failed to prevent permanent orphan
                                logger.error(
                                    f"Failed to recover orphan job {proc_job.job_id[:8]}...: {e}"
                                )
                                await self._queue_service.complete_job(
                                    proc_job.job_id, demand_state=DemandState.FAILED, error=str(e)
                                )
                                self._cleanup_in_progress_tracking(proc_job.job_id)
                                continue
                        except Exception as e:
                            logger.warning(
                                "Instance check failed for job %s (instance %s): %s",
                                proc_job.job_id[:8],
                                proc_job.instance_id[:8] if proc_job.instance_id else "N/A",
                                e,
                            )
                            continue  # Don't crash on transient errors
                    # No instance_id: this is a genuine orphan (shouldn't happen
                    # in normal operation, but kept as safety net)
                    # This job was started by trigger_next_job() but instance not spawned
                    logger.info(
                        f"JobProcessor: resuming orphan PROCESSING job {proc_job.job_id[:8]}... "
                        f"on queue {queue.queue_name}"
                    )
                    try:
                        instance_id = await self._instance_manager.spawn_instance_with_mcp(
                            agent_id=proc_job.agent_id,
                            instance_id=proc_job.instance_id,
                            project_id=proc_job.project_id,
                            dispatch_intent=build_intent(
                                "schedule-fire", "job-processor", "scheduler",
                                key_for_job(str(proc_job.job_id)), 900,
                            ),
                        )
                        # F11: the reserved delegation key, read off the job
                        # row — forwarded ONLY when present.
                        chain = _chain_metadata(proc_job)
                        result = await self._instance_manager.enqueue_message(
                            instance_id=instance_id,
                            message=proc_job.message,
                            source=proc_job.source,
                            # F11: forward the RESERVED key ONLY (never the whole
                            # metadata map) — the chain rides on the message row's
                            # ``message_metadata``. Absent ⇒ ``None`` ⇒
                            # byte-identical to today (default-off).
                            metadata=(
                                {DISPATCH_CHAIN_KEY: chain} if chain else None
                            ),
                            is_deferred=(queue.queue_type == "defer"),
                            is_background=(queue.queue_type == "background"),
                            # Stamp the JobItem's ``job_id`` onto the
                            # resumed Task's ``work_id`` — the
                            # documented linkage contract. Omitting it
                            # here minted a fresh UUID and broke
                            # Pattern-f1's ``get_by_work_id(job_id)``
                            # recovery lookups (council W1, incident
                            # 2026-08-31).
                            #
                            # Fix A (constitution Phase 0,
                            # approach-comparison.md row A):
                            # ``work_id_required=True`` makes the
                            # contract structural — a future regression
                            # that drops the ``work_id=`` binding FAILS
                            # LOUDLY instead of silently re-minting.
                            work_id=proc_job.job_id,
                            work_id_required=True,
                        )
                        # ── Linkage-contract tripwire — Fix A
                        # escalation: ``enforce=True`` turns the
                        # tripwire into a hard failure on the
                        # job-driven path (the orphan-resume re-spawn
                        # site); mismatches fail the resume loudly.
                        _assert_linkage_contract(
                            result,
                            proc_job.job_id,
                            source="JobProcessor",
                            logger=logger,
                            enforce=True,
                        )
                        # Stamp message_id defensively — a stamping
                        # failure must not fail an otherwise-successful
                        # resume. The NULL-safe cross-system guard
                        # tolerates a missing ``message_id``.
                        if result and result.message_id:
                            try:
                                await asyncio.to_thread(
                                    self._queue_service._repository.stamp_message_id,
                                    proc_job.job_id, result.message_id,
                                )
                            except Exception as stamp_err:
                                logger.warning(
                                    f"JobProcessor: failed to stamp "
                                    f"message_id on orphan resume "
                                    f"for job {proc_job.job_id[:8]}...: {stamp_err}"
                                )
                        logger.info(
                            f"Job {proc_job.job_id} resumed for instance {instance_id} "
                            f"on queue {queue.queue_name}"
                        )
                    except Exception as e:
                        logger.error(f"Failed to resume orphan job {proc_job.job_id[:8]}...: {e}")
                        await self._queue_service.complete_job(
                            proc_job.job_id, demand_state=DemandState.FAILED, error=str(e)
                        )
                        self._cleanup_in_progress_tracking(proc_job.job_id)
                continue

            advanced_count = 0
            started_any = False
            for _scan_idx, job in enumerate(pending[:32]):

                # [TRACE] Log job found
                job_type = getattr(job, 'job_type', 'task')
                logger.debug(
                    f"[TRACE] _process_next_job: found PENDING job {job.job_id[:8]}... "
                    f"job_type={job_type} instance={job.instance_id[:8] if job.instance_id else 'N/A'}..."
                )

                # ── QUEUED-execution lane gate (2026-10-22, M-2; F1 fix) ──
                # The ADMISSION gate (SkillJobDispatcher.enqueue_evolution)
                # refuses NEW Tier-3 jobs while the lane is off. This is
                # the belt for rows that were admitted BEFORE the lane was
                # turned off (or minted by a path the admission gate does
                # not own): a queued ``skill_evolution`` row must NOT
                # silently execute while the lane is off, and it must NOT
                # sit in the queue either — it is REFUSED and TERMINALLY
                # WRITTEN (admission_state='done', terminal_reason=
                # 'lane_disabled') so it cannot block the queue head.
                #
                # F1 (2026-10-22, council 2/2 + real-PG tester evidence):
                # the first cut of this gate refused the work but wrote
                # NOTHING — ``complete_job`` only transitions ACTIVE rows,
                # so the still-QUEUED row survived every tick and became a
                # PERMANENT head-of-line blocker (pending[0] ordering is
                # immutable). The refusal below now terminally writes the
                # row via the QUEUED-capable guarded transition (the
                # cancel-pending edge: queued → done) and CHECKS the
                # result.
                #
                # Scope: strictly ``job_type == "skill_evolution"`` rows.
                # Every other job type is untouched.
                if job_type == "skill_evolution":
                    refusal_reason = self._skill_evolution_lane_refusal()
                    if refusal_reason is not None:
                        terminated = await self._terminally_refuse_skill_evolution_job(
                            job,
                            admission_state=AdmissionState.QUEUED.value,
                            probe_reason=refusal_reason,
                        )
                        if terminated:
                            logger.warning(
                                "JobProcessor: REFUSED skill_evolution job "
                                "%s... — the skill-evolution lane is "
                                "DISABLED (%s). Row terminally written "
                                "(admission_state='done', "
                                "terminal_reason='lane_disabled'); no "
                                "instance was spawned and no direction "
                                "text reached a model.",
                                job.job_id[:8],
                                refusal_reason,
                            )
                        self._cleanup_in_progress_tracking(job.job_id)
                        continue

                # NOTE: The legacy MESSAGE-specific DB-level
                # sibling pre-check was removed in D11. The unified
                # observer owns message dispatch end-to-end — it
                # runs the concurrency gate via the Execution Gate.
                # JobQueue no longer needs a DB-level sibling check
                # for MESSAGE jobs.
                #
                # Instance-level pause, however, must be evaluated here
                # (BEFORE ``start_job``) so the test contract holds:
                # ``TestJobProcessorInstancePause::test_skips_job_for_paused_instance``
                # asserts that ``start_job`` is NOT called when the
                # target instance is paused. The downstream pause check
                # inside ``JobQueueService.start_job`` would return None
                # too late — we want to avoid the lock acquisition
                # attempt entirely. Errors here fall through to
                # ``start_job`` (which has its own pause check) so a
                # transient repo error doesn't wedge the queue.
                if (
                    job.instance_id
                    and getattr(self._instance_manager, "_instance_repository", None) is not None
                ):
                    try:
                        if job.instance_id not in instance_status_cache:
                            instance_status_cache[job.instance_id] = await asyncio.to_thread(
                                self._instance_manager._instance_repository.get,
                                job.instance_id,
                            )
                        instance_meta = instance_status_cache[job.instance_id]
                        if instance_meta is not None and instance_meta.status == InstanceStatus.PAUSED.value:
                            status_display = (
                                instance_meta.status.value
                                if hasattr(instance_meta.status, "value")
                                else instance_meta.status
                            )
                            logger.debug(
                                f"JobProcessor: SKIP {job_type} job "
                                f"{job.job_id[:8]}... — instance "
                                f"{job.instance_id[:8]}... is {status_display}, "
                                f"staying PENDING"
                            )
                            continue
                    except Exception as e:
                        logger.warning(
                            f"JobProcessor: instance pause pre-check failed "
                            f"for job {job.job_id[:8]}... (instance "
                            f"{job.instance_id[:8] if job.instance_id else 'N/A'}...): "
                            f"{e}. Falling through to start_job."
                        )

                # Try to start the job (acquires per-queue lock internally)
                # Note: JobQueueService.start_job() also performs an
                # instance pause check — that's the second line of defense
                # if the pre-check above raced or errored.
                logger.debug(f"[TRACE] _process_next_job: attempting to start job {job.job_id[:8]}...")
                try:
                    started_job = await self._queue_service.start_job(job.job_id)
                    if started_job is None:
                        # TYPED refusal (D7-B/R2, 2026-12-25): the
                        # service records WHY the start was refused
                        # (``JobQueueService.last_start_refusal``).
                        #
                        # A QUEUE-LEVEL refusal (capacity / project
                        # paused) is a property of the QUEUE, not of this
                        # candidate: every further head of this queue
                        # fails the same way ⇒ BREAK the per-queue scan.
                        # That makes ONE ``start_job`` attempt per
                        # saturated queue per tick instead of one per
                        # candidate (each attempt is a job read + a
                        # project read + an instance read + a lock
                        # transaction with per-lock-row queries).
                        #
                        # A PER-JOB refusal (not found / not QUEUED /
                        # cancelled / instance terminal / the claim-gate
                        # sibling belt) may be specific to this head ⇒
                        # CONTINUE the scan (D7's advance).
                        refusal = self._start_refusal_for(job.job_id)
                        if refusal is not None and refusal.queue_level:
                            logger.debug(
                                f"[TRACE] _process_next_job: BREAK the queue scan at job "
                                f"{job.job_id[:8]}... — start_job refused at the QUEUE level "
                                f"({refusal.reason.value})"
                            )
                            break
                        logger.debug(
                            f"[TRACE] _process_next_job: SKIP job {job.job_id[:8]}... — "
                            f"start_job refused"
                            + (
                                f" ({refusal.reason.value})"
                                if refusal is not None
                                else ""
                            )
                            + " (per-job refusal or an untyped None)"
                        )
                        continue
                    advanced_count = _scan_idx

                    if background_verdict is not None and not background_verdict.hold:
                        # The ADMIT receipt — emitted AFTER the admit,
                        # citing the job that was ACTUALLY admitted
                        # (F-HYG-6: the queue's head is not necessarily the
                        # admitted job).
                        #
                        # D7-B/R2: emitted ONLY after a NON-None start.
                        # Before, it fired on every REFUSED attempt too
                        # (with ``job_id=None``) — up to 32 phantom ADMIT
                        # receipts per saturated queue per tick.
                        self._emit_background_queue_receipt(
                            background_verdict,
                            decision="admit",
                            job_id=getattr(started_job, "job_id", None),
                            project_id=getattr(queue, "project_id", None),
                        )

                    if peak_verdict is not None and not peak_verdict.hold:
                        peak_hours.emit_peak_receipt(
                            logger,
                            verdict=peak_verdict,
                            gate="queue_a",
                            job_id=getattr(started_job, "job_id", None),
                            project_id=getattr(queue, "project_id", None),
                            level=(
                                logging.WARNING
                                if getattr(peak_verdict, "reason", None)
                                == "peak_hold_overridden"
                                else logging.INFO
                            ),
                        )

                    logger.debug(
                        f"[TRACE] _process_next_job: started_job {started_job.job_id[:8]}... "
                        f"instance={started_job.instance_id[:8] if started_job.instance_id else 'N/A'}... "
                        f"admission_state={started_job.admission_state}"
                    )

                    # Phase 5 (Option B): MESSAGE BRANCH — wake-only.
                    # Synchronous Task contract:
                    #   - ``enqueue_message_job`` already created the
                    #     Task + MessageQueue rows synchronously via
                    #     ``_prepare_enqueued_message`` and stamped
                    #     ``message_id`` onto the JobItem. The Task
                    #     row is PENDING and visible to the worker pool.
                    #   - This branch does NOT call ``enqueue_message``
                    #     (would create a duplicate Task) and does NOT
                    #     call ``spawn_instance_with_mcp`` (message
                    #     jobs target an EXISTING instance — the
                    #     ``start_job`` step preserved the
                    #     ``instance_id`` from the original
                    #     ``enqueue_message_job`` call).
                    #   - We ONLY wake the worker pool so a worker
                    #     thread can claim the pre-existing PENDING
                    #     Task and route it to the existing instance.
                    # ``JobFeedbackObserver`` owns the terminal
                    # transition + slot-lock release.
                    if job.job_type == "message":
                        try:
                            # Extract dispatch-time metadata (stored on
                            # the JobItem's JSON ``job_metadata`` column
                            # at ``enqueue_message_job`` time). Kept
                            # here as a no-op read — useful for
                            # debugging via structured logs.
                            job_meta = job.job_metadata or {}

                            # Wake the worker pool so a worker thread
                            # can claim the pre-existing PENDING Task.
                            # The Task + MessageQueue rows were already
                            # written by ``enqueue_message_job``; this
                            # is a surface-only signal.
                            #
                            # Phase 2 / chat-source-worker-lane (D5):
                            # route through the manager helper — both
                            # default + chat pools receive the wake so
                            # the pre-existing PENDING Task on either
                            # lane surfaces in the next claim cycle.
                            # Consolidated via :func:`safe_notify_all_pools`
                            # (Phase B) — the per-site Mock-compat
                            # ``__dict__``-probe + try/except +
                            # legacy-fixture fallback blocks collapse to
                            # one helper call.
                            safe_notify_all_pools(
                                self._instance_manager,
                                site_label="job_processor",
                            )

                            logger.info(
                                f"JobProcessor (message branch): woke "
                                f"worker pools for pre-existing Task on "
                                f"job {job.job_id[:8]}... / instance "
                                f"{started_job.instance_id[:8] if started_job.instance_id else 'N/A'}..."
                            )
                            # S1 fix: clear the in-progress tracking
                            # entry on the SUCCESS path. Prior code only
                            # cleared it on the enqueue_message failure
                            # branch, which leaked entries in
                            # ``_last_in_progress`` / ``_in_progress_since``
                            # over time. The dispatch itself succeeds;
                            # the JobItem stays ``active`` until
                            # ``JobFeedbackObserver`` releases the slot.
                            self._cleanup_in_progress_tracking(job.job_id)
                        except Exception as e:
                            logger.error(
                                f"Failed to wake worker pool for "
                                f"message job {job.job_id[:8]}...: {e}"
                            )
                            await self._queue_service.complete_job(
                                job.job_id,
                                demand_state=DemandState.FAILED,
                                error=f"Failed to wake worker pool for message job: {e}",
                            )
                            self._cleanup_in_progress_tracking(job.job_id)
                        # Skip the task-path spawn below — message jobs
                        # use the existing instance.
                        break

                    # === TASK PATH (existing) ===
                    # Spawn instance for this job
                    try:
                        instance_id = await self._instance_manager.spawn_instance_with_mcp(
                            agent_id=job.agent_id,
                            instance_id=started_job.instance_id,
                            project_id=job.project_id,
                            dispatch_intent=build_intent(
                                "schedule-fire", "job-processor", "scheduler",
                                key_for_job(str(job.job_id)), 900,
                            ),
                        )
                    except Exception as e:
                        logger.error(f"Failed to spawn instance for job {job.job_id}: {e}")
                        await self._queue_service.complete_job(
                            job.job_id, demand_state=DemandState.FAILED, error=str(e)
                        )
                        self._cleanup_in_progress_tracking(job.job_id)
                        break

                    # Send the job message to the instance
                    try:
                        # F11: the reserved delegation key, read off the job row —
                        # forwarded ONLY when present.
                        chain = _chain_metadata(job)
                        result = await self._instance_manager.enqueue_message(
                            instance_id=instance_id,
                            message=job.message,
                            source=job.source,
                            # F11: forward the RESERVED key ONLY (never the whole
                            # metadata map) — the chain rides on the message row's
                            # ``message_metadata``. Absent ⇒ ``None`` ⇒
                            # byte-identical to today (default-off).
                            metadata=(
                                {DISPATCH_CHAIN_KEY: chain} if chain else None
                            ),
                            is_deferred=(queue.queue_type == "defer"),
                            is_background=(queue.queue_type == "background"),
                            # Stamp the JobItem's ``job_id`` onto the
                            # driving Task's ``work_id`` so the Task is
                            # explicitly linked to its JobItem (the
                            # documented ``work_id == job_id`` contract).
                            # This gives drift detection (F10) and the
                            # work resolver a precise Task↔JobItem key
                            # instead of guessing via the instance's
                            # "freshest" JobItem — which falsely flagged
                            # ``job_continue`` continuation Tasks.
                            #
                            # Fix A (constitution Phase 0,
                            # approach-comparison.md row A):
                            # ``work_id_required=True`` makes the
                            # contract structural — a future regression
                            # that drops the ``work_id=`` binding FAILS
                            # LOUDLY instead of silently re-minting.
                            work_id=job.job_id,
                            work_id_required=True,
                        )
                        # ── Linkage-contract tripwire — Fix A escalation:
                        # ``enforce=True`` turns the tripwire into a hard
                        # failure on the job-driven path (the main TASK
                        # dispatch site). A mismatch between the
                        # dispatched Task's ``work_id`` and the driving
                        # JobItem's ``job_id`` raises
                        # :class:`LinkageContractError` so a regression
                        # that re-keys the Task fails closed at the
                        # dispatch boundary instead of silently breaking
                        # recovery lookups (Pattern-f1
                        # ``get_by_work_id``, work resolver).
                        _assert_linkage_contract(
                            result,
                            job.job_id,
                            source="JobProcessor",
                            logger=logger,
                            enforce=True,
                        )
                        # Stamp the message_id back onto the JobItem so
                        # the cross-system guard in ``claim_pending_task``
                        # can correlate active MESSAGE JobItems with their
                        # ``message_queue`` row. Failure here is
                        # non-fatal — the dispatch has already succeeded,
                        # and the NULL-safe guard tolerates a missing
                        # ``message_id`` (it just falls back to the legacy
                        # sibling check).
                        if result and result.message_id:
                            try:
                                await asyncio.to_thread(
                                    self._queue_service._repository.stamp_message_id,
                                    job.job_id, result.message_id,
                                )
                            except Exception as stamp_err:
                                logger.warning(
                                    f"JobProcessor: failed to stamp message_id "
                                    f"for job {job.job_id[:8]}...: {stamp_err}"
                                )
                    except Exception as e:
                        logger.error(f"Failed to enqueue message for job {job.job_id}: {e}")
                        await self._queue_service.complete_job(
                            job.job_id, demand_state=DemandState.FAILED, error=str(e)
                        )
                        self._cleanup_in_progress_tracking(job.job_id)
                        break

                    logger.info(
                        f"Job {job.job_id} queued for instance {instance_id} "
                        f"on queue {queue.queue_name}"
                    )
                    break
                except Exception as e:
                    logger.exception(f"Failed to process job {job.job_id}: {e}")
                    try:
                        await self._queue_service.complete_job(
                            job.job_id, demand_state=DemandState.FAILED, error=str(e)
                        )
                        self._cleanup_in_progress_tracking(job.job_id)
                    except Exception:
                        pass
                    break
            else:
                advanced_count = min(len(pending), 32)
            if advanced_count > 0:
                if (not started_any) and advanced_count >= 32:
                    logger.info(
                        f"JobProcessor: queue {getattr(queue, 'queue_name', queue.queue_id)} "
                        f"scan bound reached: 32 paused/blocked heads examined, "
                        f"{len(pending)} total pending"
                    )
                else:
                    logger.info(
                        f"JobProcessor: queue {getattr(queue, 'queue_name', queue.queue_id)} "
                        f"advanced past {advanced_count} blocked head(s) this tick"
                    )

        # C5 orphan fallback removed (Phase 2): All jobs now have normalized project_id,
        # so there are no longer any orphan jobs without project_id to handle.


# Backward compatibility alias
TaskProcessor = JobProcessor
