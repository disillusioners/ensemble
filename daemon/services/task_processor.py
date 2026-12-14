"""Task processor for message queue redesign - routes tasks to type-specific handlers."""

from __future__ import annotations

import asyncio
import logging
import time
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Literal, Optional

from .main_loop_bridge import MainLoopBridge
from .message_processing_pipeline import (
    MessageProcessingPipeline,
    PipelineCallbacks,
    ProcessingContext,
    ProcessingResult,
)
from daemon.cancellation import CancellationToken, OperationCancelledError
from daemon.llm_error_classifier import UsageLimitError
from daemon.repositories.message_queue.models import MessageStatus
from daemon.repositories.task.models import SuspensionReason, TaskStatus, TaskType
from daemon.services.message_processing_errors import (
    handle_message_processing_error,
)
from daemon.services.job_queue_service import DISPATCH_CHAIN_KEY
from daemon.services.mission_record_service import MISSION_ID_KEY
from daemon.services.usage_limit_schedule import clear_usage_limit_first_seen
from daemon.services.work_notifier import notify_work_watchers

if TYPE_CHECKING:
    from daemon.repositories.task.models import Task
    from daemon.repositories.task.repository import TaskRepository
    from daemon.repositories.event.repository import EventRepository

logger = logging.getLogger(__name__)


class BaseProcessor(ABC):
    """Base class for task processors."""

    @abstractmethod
    async def process(self, task: "Task", cancellation_token: "CancellationToken | None" = None) -> dict[str, Any]:
        """Process a task asynchronously.

        Args:
            task: The task to process.
            cancellation_token: Optional token for cancellation.

        Returns:
            Result dictionary with processing outcome.
        """
        pass


class ProcessMessageProcessor(BaseProcessor):
    """Processor for process_message tasks.

    This processor handles the actual message processing. Phase 5 of
    the CorrelationManager migration: the six shared stages
    (acquire-lease, mark-message-completed, dispatch, child-completion
    check, error reporting, contention/cancellation handling) are
    delegated to :class:`MessageProcessingPipeline`. Path-specific
    behaviour (throttled lease-contention logging, the "task paused"
    log message on cancellation, task-completion writes via
    ``TaskRepository.complete_task``, error re-raise to the worker
    pool) lives in this class and is supplied to the pipeline as
    :class:`PipelineCallbacks`.
    """
    
    def __init__(
        self,
        instance_manager,
        task_repo: "TaskRepository",
        event_repo: "EventRepository | None" = None,
        message_repository=None,
        source_dispatcher=None,  # ResponseDispatcher for external routing
        pipeline: "MessageProcessingPipeline | None" = None,
        work_resolver=None,  # WorkResolverService — Phase 2 Batch 2 notification
        watcher_repo=None,  # JobWatcherRepository — Phase 2 Batch 2 notification
    ):
        """Initialize the message processor.

        Args:
            instance_manager: InstanceManager for message processing.
            task_repo: TaskRepository for task operations.
            event_repo: Optional EventRepository for event creation.
                Accepted for API compatibility — the refactored
                implementation no longer writes events directly (the
                pipeline's error helper handles it for failure paths
                and no event is needed for success).
            message_repository: Optional MessageQueueRepository for
                message updates. Wired into the pipeline as
                ``queue_repository`` if ``pipeline`` is not provided.
            source_dispatcher: Optional ResponseDispatcher for
                external routing. Wired into the pipeline if
                ``pipeline`` is not provided.
            pipeline: Optional pre-built
                :class:`MessageProcessingPipeline`. When ``None``
                (default) the processor constructs one from
                ``instance_manager.execution_gate``,
                ``instance_manager``, ``source_dispatcher``, and
                ``message_repository``. Test/extension code may
                inject a custom pipeline.
            work_resolver: Optional WorkResolverService — Phase 2
                Batch 2 ``on_success`` notification routing.
            watcher_repo: Optional JobWatcherRepository — Phase 2
                Batch 2 ``on_success`` notification claim.
        """
        self._manager = instance_manager
        self._task_repo = task_repo
        self._event_repo = event_repo  # accepted for API compat; unused
        self._message_repo = message_repository
        self._source_dispatcher = source_dispatcher
        self._work_resolver = work_resolver
        self._watcher_repo = watcher_repo
        # Per-instance contention counters. When a task hits gate
        # contention against the same sibling MESSAGE job repeatedly
        # (typical for a hot instance receiving many concurrent child
        # reports), the per-occurrence log is at DEBUG and a periodic
        # INFO summary is emitted instead so we don't flood the log on
        # a hot instance. ``_last_info_at`` throttles the summary to
        # one per minute per instance.
        self._contention_counts: dict[str, int] = {}
        self._last_info_at: dict[str, float] = {}

        if pipeline is None:
            pipeline = MessageProcessingPipeline(
                execution_gate=instance_manager.execution_gate,
                manager=instance_manager,
                source_dispatcher=source_dispatcher,
                queue_repository=message_repository,
            )
        self._pipeline = pipeline

    async def _skip_task_as_completed(self, task: "Task") -> dict[str, Any]:
        """Mark a task completed (skipped) + fire watcher notification.

        Shared by the two no-op skip paths in :meth:`process`:
        * the report-injection dedup skip (``process_report`` whose
          report was already delivered via the live drain), and
        * the already-COMPLETED-message idempotency skip (resume
          re-claim).

        Consolidating them here prevents the drift that caused the
        prior "orphan-retry-task bug" (see the comment at the
        COMPLETED-message guard): both paths must atomically
        ``complete_task``, fire ``notify_work_watchers`` only when the
        atomic status guard was won, and return the canonical skipped
        dict. One authoritative site, one shape.

        Defect-2 carve-out (answer-gate resume chain, 2026-09-10):
        re-read the live task before completing. If the cascade pause
        already suspended the task back to PAUSED with a fresh
        ``awaiting_answer`` handle (the ``finally`` in
        ``_process_message_with_tracking`` runs
        ``pause_instance_cascade`` after the graph turn emits
        ``ask_questions``, before the ExecutionGate releases to the
        WorkerPool), the skip path's ``complete_task`` silently
        no-ops on the PAUSED row — ``complete_task`` returns None
        when ``prior_status != RUNNING.value``
        (``daemon/repositories/task/repository.py:2054-2058``); the
        CompleteTurn-wipe at ``daemon/services/turn_transitions.py:386-389``
        only fires on RUNNING rows, so the handle-clearing concern
        does NOT apply on this path. The actual broken state on the
        no-op path is: (a) the message-level COMPLETED row is never
        written, risking duplicate INJECTED report delivery; and (b)
        ``notify_work_watchers`` never fires because the caller gates
        it on a non-None ``completed_task``, so parents and the queue
        are not released. The carve-out's primary repairs are the
        explicit ``queue_repository.complete`` and watcher-notification
        calls below. Preserving the freshly-set ``awaiting_answer``
        handle is a downstream CONSEQUENCE of skipping
        ``complete_task``, not the primary repair — handle preservation
        matters because the answer endpoint resolves it via
        ``find_suspended_turn_for_answer``, but the proximate fix is
        the two explicit calls.

        Args:
            task: The task to mark completed as a no-op skip.

        Returns:
            The canonical skipped-result dict expected by the worker
            pool (``{success, content: None, message_id, skipped}``).
        """
        # Re-read the live task state. The cascade pause runs in the
        # ``finally`` of ``_process_message_with_tracking`` BEFORE this
        # skip path runs (the ExecutionGate serialises them). The task
        # may have transitioned RUNNING → PAUSED with a fresh
        # awaiting_answer handle — the original ``task`` arg we hold
        # here is stale and reflects the WorkerPool's claim-time state.
        live_task = await asyncio.to_thread(
            self._task_repo.get_by_work_id, task.work_id
        )
        if (
            live_task is not None
            and live_task.status == TaskStatus.PAUSED.value
            and live_task.suspension_reason
            == SuspensionReason.AWAITING_ANSWER.value
            and live_task.resume_target_turn_id is not None
        ):
            # Cascade pause has set a fresh awaiting_answer handle on
            # this task. Do NOT call ``complete_task`` — that would
            # clear the handle via ``CompleteTurn`` and orphan the
            # next pause cycle / next answer endpoint call.
            logger.info(
                f"Task {task.id}: cascade pause set a fresh "
                f"awaiting_answer handle on task {task.id} "
                f"(message {task.message_id[:8]}...); preserving "
                f"handle — deferring task completion so the answer "
                f"endpoint can consume the handle"
            )
            # Mark the message COMPLETED so no duplicate report
            # delivery (the report was already delivered via INJECTED).
            if self._queue_repository is not None:
                try:
                    await asyncio.to_thread(
                        self._queue_repository.complete, task.message_id
                    )
                except Exception as e:
                    logger.warning(
                        f"Task {task.id}: failed to mark message "
                        f"{task.message_id[:8]}... COMPLETED on "
                        f"defer-skip path: {e}"
                    )
            # Fire watcher notification so the WorkerPool releases
            # its slot — the gate release is what allows the next
            # claim attempt to find (or not find) other tasks.
            if (
                self._work_resolver is not None
                and self._watcher_repo is not None
            ):
                # C2 completeness (cycle 2 fixback, 2026-09-25):
                # the carve-out branch (cascade-pause handle
                # preservation) ALSO notifies — same race-safe
                # threading pattern as the dedup-skip site
                # immediately below at `_skip_task_as_completed` :
                # 293+. Fetch the message content via
                # ``message_repo.get`` and thread
                # ``result_summary=<content>`` directly so the
                # ``[JOB_EVENT]`` body carries a populated
                # ``Result:`` block. Pre-fix this carve-out notify
                # ran without the kwarg (status-only envelope) —
                # same stranding class the dedup-skip site closed
                # in cycle 1 (the 2026-09-25 mission 36be8aef
                # incident's 57-byte header + Agent-only envelope
                # pattern). The kind is ``"completed"`` (NOT
                # ``"settled"``) — PROCESS_REPORT tasks are
                # task-kind WorkRecords, not message-mirror
                # JobItems, so the M3 settled guardrail doesn't
                # apply.
                carve_result_summary: str | None = None
                if self._message_repo is not None and task.message_id:
                    try:
                        carve_msg = await asyncio.to_thread(
                            self._message_repo.get, task.message_id
                        )
                        if carve_msg is not None:
                            carve_content = getattr(
                                carve_msg, "content", None
                            )
                            if (
                                isinstance(carve_content, str)
                                and carve_content
                            ):
                                carve_result_summary = carve_content
                    except Exception as carve_fetch_exc:
                        logger.warning(
                            f"Task {task.id}: carve-out content "
                            f"fetch failed for message "
                            f"{task.message_id[:8]}...: "
                            f"{carve_fetch_exc!r} — notifying "
                            f"without content (status-only envelope, "
                            f"same as pre-C2)."
                        )
                await notify_work_watchers(
                    work_id=task.work_id,
                    status="completed",
                    instance_manager=self._manager,
                    work_resolver=self._work_resolver,
                    watcher_repo=self._watcher_repo,
                    result_summary=carve_result_summary,
                )
            return {
                "success": True,
                "content": None,
                "message_id": task.message_id,
                "skipped": True,
                "handle_preserved": True,
            }

        completed_task = await asyncio.to_thread(
            self._task_repo.complete_task,
            task.id,
            {"success": True, "message_id": task.message_id, "skipped": True},
        )
        # Fire watcher notification only if the atomic complete_task
        # returned non-None (we won the ``status='running'`` guard
        # race). The TaskRepository's WHERE status='running' check is
        # what makes the guard effective; without gating the notify on
        # the return value, a recovery racing with this skip path could
        # double-notify.
        if (
            completed_task is not None
            and self._work_resolver is not None
            and self._watcher_repo is not None
        ):
            # C2 (2026-09-25, ``fix/mission-terminal-watch-report-publish``):
            # fetch the report content from the message row so the
            # ``[JOB_EVENT]`` body carries a populated ``Result:`` line
            # — without this the skip path notifies status-only (the
            # dedup-skip path's notify ran with no content kwarg, the
            # resolver returned ``None`` for the just-completed task's
            # ``task.result`` because the write hadn't committed yet, and
            # the body was the 57-byte header + Agent-only envelope the
            # 2026-09-25 mission 36be8aef incident recorded). The kind
            # is ``"completed"`` (NOT ``"settled"``) — PROCESS_REPORT
            # tasks are task-kind WorkRecords, not message-mirror
            # JobItems, so the M3 settled guardrail doesn't apply here.
            skip_result_summary: str | None = None
            if self._message_repo is not None and task.message_id:
                try:
                    skip_msg = await asyncio.to_thread(
                        self._message_repo.get, task.message_id
                    )
                    if skip_msg is not None:
                        skip_content = getattr(
                            skip_msg, "content", None
                        )
                        if isinstance(skip_content, str) and skip_content:
                            skip_result_summary = skip_content
                except Exception as skip_fetch_exc:
                    logger.warning(
                        f"Task {task.id}: skip-path content fetch "
                        f"failed for message {task.message_id[:8]}...: "
                        f"{skip_fetch_exc!r} — notifying without content "
                        f"(status-only envelope, same as pre-C2)."
                    )
            await notify_work_watchers(
                work_id=completed_task.work_id,
                status="completed",
                instance_manager=self._manager,
                work_resolver=self._work_resolver,
                watcher_repo=self._watcher_repo,
                result_summary=skip_result_summary,
            )
        return {
            "success": True,
            "content": None,
            "message_id": task.message_id,
            "skipped": True,
        }

    async def process(self, task: "Task", cancellation_token: "CancellationToken | None" = None) -> dict[str, Any]:
        """Process a message task with full lifecycle.

        Phase 5 refactor: pre-pipeline work (loading the message,
        computing ``is_retry`` / ``silent`` flags) and post-pipeline
        mapping (ProcessingResult → worker dict, error re-raise to
        the worker pool) stay in this method. The shared stages
        (lease acquisition, mark-completed, dispatch, child
        completion, error reporting) are delegated to the pipeline.

        The worker loop expects a dict return:
        - ``{success: True, content, message_id}`` on success
        - ``{success: False, requeued: True, content: None, message_id}`` on contention
        - exception is raised on error or cancellation so the
          worker pool can mark the task FAILED / leave it RUNNING
          for resume, respectively.

        Args:
            task: The task with message_id to process.
            cancellation_token: Optional token for cancellation.

        Returns:
            Result dictionary with processing outcome.
        """
        if not task.message_id:
            raise ValueError(f"Task {task.id} has no message_id")

        # Log-hygiene (step 5): per-task routine telemetry demoted
        # INFO→DEBUG.
        logger.debug(
            f"Processing message task {task.id}: "
            f"message={task.message_id[:8]}..., instance={task.instance_id[:8]}..."
        )

        # ---- Pre-pipeline: load message and compute flags ----
        # The Task row (this function's ``task`` arg) only carries
        # ``message_id`` as a foreign key — the Message itself (with
        # content, source, images, metadata) lives in the
        # ``message_queue`` table and must be fetched via the message
        # repository wired in at construction time.
        #
        # IMPORTANT: do NOT fall back to
        # ``self._task_repo.get_by_message`` here. That method returns a
        # ``Task`` object (per its signature in
        # ``daemon/repositories/task/repository.py:get_by_message``) —
        # NOT a ``MessageQueue``. Assigning a Task to ``message`` and
        # then accessing ``message.content`` raises
        # ``AttributeError: 'Task' object has no attribute 'content'``
        # and wedges message processing for every task that hit the
        # secondary lookup path. The previous code carried this broken
        # fallback since phase 3; once ``_message_repo.get`` returned
        # ``None`` for any reason (race with cleanup, missing wiring in
        # a test path, etc.) the fallback converted the situation into
        # an opaque crash with no actionable error. Fail fast instead.
        if self._message_repo is None:
            raise RuntimeError(
                f"ProcessMessageProcessor has no message_repository wired; "
                f"cannot load message {task.message_id} for task {task.id}"
            )

        message = await asyncio.to_thread(
            self._message_repo.get, task.message_id
        )

        if message is None:
            raise ValueError(
                f"Message {task.message_id} not found in message_queue "
                f"for task {task.id}"
            )

        # ---- Report-injection dedup (process_report only) ----
        # The DB-backed report-injection queue delivers child reports to
        # a parent's LIVE graph turn ASAP (drain → ``INJECTED``). This
        # ``process_report`` task is the FALLBACK delivery path for when
        # no parent turn is live (and the crash-recovery path). To keep
        # delivery exactly-once across the two paths, claim the
        # companion ``report_injections`` row here. The claim is a
        # TRI-STATE (see ``TaskDeliveryClaim``):
        #   * ``"claimed"``        — PENDING→TASK_DELIVERED; this task
        #                            OWNS delivery → proceed normally.
        #   * ``"already_delivered"`` — row is terminal (INJECTED by the
        #                            live drain, or TASK_DELIVERED by a
        #                            prior run) → SKIP (dedup gate).
        #   * ``"missing"``        — no companion row (PROCESS_REPORT
        #                            task from older code, or a path that
        #                            did not enqueue) → PROCEED normally
        #                            so the report is NOT lost. Conflating
        #                            "missing" with "already_delivered"
        #                            would silently drop reports.
        if task.task_type == TaskType.PROCESS_REPORT.value:
            repo = getattr(self._manager, "_report_injection_repo", None)
            if repo is not None:
                claim = await asyncio.to_thread(
                    repo.claim_for_task_delivery, task.message_id
                )
                if claim.status == "already_delivered":
                    logger.info(
                        f"Task {task.id}: report {task.message_id[:8]}... "
                        f"already delivered via report-injection "
                        f"(INJECTED) — skipping PROCESS_REPORT graph turn"
                    )
                    return await self._skip_task_as_completed(task)
                # "claimed" or "missing" → fall through to normal
                # delivery below. "missing" intentionally does NOT skip:
                # there is no row to dedup against, so the report must
                # be delivered by this task.

        # ---- Idempotency guard: skip already-completed messages ----
        # On resume of a paused root instance, two graph-driving paths
        # converge on the same thread:
        #   1. ``resume_processing_job`` → ``_resume_processing_background``
        #      drives the graph from checkpoint and marks the message
        #      COMPLETED synchronously *before* its background turn.
        #   2. ``_resume_cascade_db_sync`` re-arms the paused
        #      ``process_message`` task (PAUSED→PENDING), so the
        #      WorkerPool re-claims it and would re-process the same
        #      message as a *fresh* turn (is_retry=False).
        # Without this guard, path #2 re-injects the original message
        # with its existing ID; LangGraph's ``add_messages`` reducer
        # then replaces the project-context-wrapped message with the
        # bare text, corrupting history (lost project context, broken
        # LLM context, duplicate SSE output).
        # A COMPLETED message has nothing left to process, so we treat
        # the task as a successful no-op and let the worker complete it.
        #
        # BUG FIX (2026-06-26, orphan-retry-task bug): the previous
        # implementation returned ``{success: True, skipped: True}``
        # directly without invoking the success callback, so
        # ``task_repo.complete_task(...)`` was never called for this
        # path. The task stayed in ``running`` status indefinitely and
        # was eventually flagged stale by ``StaleTaskRecovery``, which
        # would force-cancel it and create a phantom retry task. After
        # 3 retries, the recovery service would permanently fail the
        # task and fire a spurious error report to the parent — even
        # though the underlying message and the actual agent work had
        # already completed successfully. This is now handled by the
        # shared :meth:`_skip_task_as_completed` helper (one
        # authoritative skip shape for both no-op paths).
        if message.status == MessageStatus.COMPLETED.value:
            logger.info(
                f"Task {task.id}: message {task.message_id[:8]}... already "
                f"COMPLETED — skipping graph turn (resume re-claim no-op)"
            )
            return await self._skip_task_as_completed(task)

        message_content = message.content if message else ""
        message_source = message.source if message else None
        # Phase 2 / clipboard-image-chat (council NEEDS-FIXES,
        # 2026-09-19, council Option A): ``images`` column carries
        # LEGACY data-URI entries ONLY; ``image_refs`` is the dedicated
        # column for clipboard ``/api/tmp_images/<32hex>`` refs. Both
        # fields load into the SEPARATE ProcessingContext fields so the
        # ``_build_message_content`` / ``has_images`` /
        # ``use_vision_model`` chain cannot reach refs.
        message_images = getattr(message, 'images', None) if message else None
        message_image_refs = getattr(message, 'image_refs', None) if message else None
        message_metadata = getattr(message, 'message_metadata', None) if message else None
        original_resume_mode = (
            message_metadata.get("resume_mode", False)
            if message_metadata else False
        )
        # task_context: pre-formatted ``[SYSTEM CONTEXT: Task Context]``
        # block supplied by the parent's ``send_message(context=...)``
        # call. Stored in message_metadata by the tool and forwarded
        # to ``_process_message_with_tracking`` via
        # ``ProcessingContext.task_context``. ``None`` / missing key
        # means no context to inject (backward-compatible).
        task_context_text = (
            message_metadata.get("task_context")
            if message_metadata else None
        )
        # ``is_retry`` drives ``_process_message_with_tracking``'s
        # checkpoint-resume path. The original WP code computed it as
        # ``retry_count > 0 or resume_mode``; the pipeline maps
        # ``ProcessingContext.resume_mode`` to the ``is_retry`` kwarg,
        # so we pre-compute the OR here to preserve identical
        # behaviour.
        is_retry = task.retry_count > 0 or original_resume_mode
        # silent: if True, skip message injection during checkpoint resume
        silent = (
            message_metadata.get("silent", False)
            if message_metadata else False
        )
        # F11 — the DELEGATION CHAIN, read off the persisted message
        # row's ``message_metadata`` under the RESERVED key. It names
        # the DELEGATING instance; the funnel's provenance mint re-reads
        # that instance's live user-origin window and re-checks expiry
        # before it mints anything. Absent ⇒ ``None`` ⇒ byte-identical
        # to today.
        dispatch_chain = (
            message_metadata.get(DISPATCH_CHAIN_KEY)
            if message_metadata else None
        )
        # Proposal B PR1 — the MISSION carrier, read off the SAME
        # persisted metadata under its RESERVED key (stamped once at the
        # producer, ``_prepare_enqueued_message``). This is persistence-
        # carried threading (the F11 shape), NOT consumer-side
        # re-derivation: the producer computed the value and it travels
        # verbatim. Record-side only in PR1 — the only consumer is the
        # delivery-time ``message_metadata.mission_id`` stamp.
        mission_id = (
            message_metadata.get(MISSION_ID_KEY)
            if message_metadata else None
        )

        # ---- Build pipeline input ----
        # P0 hotfix (review-2): compute the ledger-derived
        # fresh-episode flag from the PERSISTED MessageQueue row's
        # ``priority`` + ``type`` columns using the EXACT same logic
        # the ledger uses at ``_prepare_enqueued_message``:2009-2013:
        # ``(priority == 1 AND type == MessageType.HUMAN.value)``.
        # Re-deriving from the row (which already carries the columns
        # — no extra DB round-trip needed) gives the flag identical to
        # what the ledger computed at enqueue time, and captures cases
        # where priority != 1 (e.g. scheduler with priority=5 stamps
        # False — the previous ad-hoc re-derivation missed this because
        # priority was not in scope at the consumer seam).
        is_fresh_episode_user_message = False
        if message is not None:
            from daemon.repositories.message_queue.models import (
                MessageType,
            )
            is_fresh_episode_user_message = (
                message.priority == 1
                and message.type == MessageType.HUMAN.value
            )
        context = ProcessingContext(
            instance_id=task.instance_id,
            message_id=task.message_id,
            message=message_content,
            retry_count=task.retry_count,
            message_source=message_source,
            silent=silent,
            images=message_images,
            # Phase 2 / clipboard-image-chat (council NEEDS-FIXES,
            # 2026-09-19): SEPARATE ``image_refs`` channel — refs do
            # NOT enter ``images``. The pipeline passes image_refs
            # through the kwargs stamp at
            # ``message_processing_pipeline.py:_do_process``.
            image_refs=message_image_refs,
            resume_mode=is_retry,
            cancellation_token=cancellation_token,
            task_context=task_context_text,
            # P0 hotfix (review-2): ledger-derived fresh-episode flag,
            # re-derived from the persisted MessageQueue row using the
            # SAME identity as ``_prepare_enqueued_message``:2009-2013.
            is_fresh_episode_user_message=is_fresh_episode_user_message,
            # F11: the delegation chain (a POINTER to the delegating
            # instance) — claim → context → funnel.
            dispatch_chain=dispatch_chain,
            # Proposal B PR1: the mission carrier — claim → context →
            # delivery-side stamp (record-side only).
            mission_id=mission_id,
        )
        callbacks = self._build_callbacks(task)

        # ---- Run the pipeline ----
        # The pipeline handles the six shared stages. Errors from
        # stage 2 (gate.run / work_fn) propagate as exceptions;
        # errors from stages 4-6 are caught inside the pipeline and
        # returned as ``ProcessingResult(success=False, error=e)``
        # (the pipeline runs ``handle_message_processing_error``
        # for those). ``on_cancel`` is left as ``None`` so the
        # pipeline re-raises cancellation and we can attach the
        # WorkerPool's "task paused" log message in the outer
        # except clause below.
        try:
            result = await self._pipeline.execute(
                context=context,
                holder_id=f"task:{task.id}",
                holder_kind="task",
                callbacks=callbacks,
                error_handler_id={
                    "task_id": str(task.id) if task.id is not None else None,
                },
            )
        except OperationCancelledError:
            # Cancellation requested via cancellation_token (pause /
            # shutdown). Re-raise silently — the worker pool's
            # ``_handle_cancellation`` distinguishes pause from
            # shutdown via the cancellation reason.
            #
            # NOTE: the skill-metrics completion hook is
            # INTENTIONALLY NOT fired here. A pause / shutdown
            # cancellation is not a work failure — the task will be
            # retried (pause) or terminated (shutdown) and the
            # ``consecutive_failures`` counter must not be
            # incremented on a transient operator-driven pause.
            # The retry / resume path will fire the hook with the
            # real terminal outcome.
            raise
        except asyncio.CancelledError:
            # asynqio task cancellation (e.g. worker thread pool
            # cancellation during pause). Log a friendly message
            # so the operator can correlate the log line with the
            # task, then re-raise.
            #
            # NOTE: same rationale as ``OperationCancelledError``
            # above — cancellation during pause is not a work
            # failure and must not bump ``consecutive_failures``.
            logger.info(
                f"Task {task.id} paused (instance {task.instance_id[:8]}...)"
            )
            raise
        except UsageLimitError:
            # Dedicated usage-limit deferral path
            # (docs/plans/usage-limit-deferral-path.md W3): a typed
            # quota-window error is a STAGE-2 error (the classifier
            # raises it inside the LLM call — i.e. work_fn, OUTSIDE the
            # pipeline's internal post-processing try), so without this
            # carve-out the generic ``except Exception`` below would run
            # the FULL report cascade (DB error event, lifecycle
            # status="error" event, ``_send_error_report``, parent
            # envelope, ``consecutive_failures`` bump) on EVERY in-window
            # deferral (~26×/episode) before the worker seam ever sees
            # the exception. Re-raise UNTOUCHED — the worker seam owns
            # the episode decision (anchor/deadline are worker-seam
            # state; this carve-out contains no policy).
            #
            # STAGE-BOUNDARY INVARIANT (review rev3 §3.3): this works
            # ONLY because LLM classification happens in work_fn /
            # stage 2. An error raised inside the pipeline's stages 3-6
            # rides ``result.error`` and the cascade fires INSIDE the
            # pipeline (``message_processing_pipeline`` post-processing
            # except), where no carve-out can help. A future stage
            # refactor must not move LLM classification into stages 3-6
            # without re-deriving this path.
            raise
        except Exception as e:
            # Work_fn / gate error: the pipeline did NOT run
            # ``handle_message_processing_error`` for this case (the
            # error bypassed the pipeline's post-processing try
            # block). Run the unified error helper so the three
            # side-effects (DB error event, lifecycle event, parent
            # report) still fire regardless of which stage raised.
            logger.error(
                f"Failed to process message task {task.id}: {e}", exc_info=True
            )
            await handle_message_processing_error(
                instance_manager=self._manager,
                instance_id=task.instance_id,
                error=e,
                message_id=task.message_id,
                task_id=str(task.id) if task.id is not None else None,
            )

            # Phase 4 fix: fire the skill metrics completion hook
            # for the failure path so ``total_completions`` is NOT
            # bumped (only on success) but ``consecutive_failures``
            # IS incremented for any injected skills. Mirrors the
            # success-side hook in ``on_success`` — both routes
            # flow through the same idempotent helper so a worker
            # that called ``skill_feedback`` before failing still
            # has its row's ``task_succeeded`` updated from
            # ``False`` placeholder to the real failure outcome.
            # Soft-fail inside the helper; we always re-raise below
            # so the worker pool's ``_handle_task_failure`` still
            # marks the task FAILED via ``fail_task``.
            await self._record_metrics_for_task(task, succeeded=False)
            raise

        # If the pipeline returned a result with an error
        # (post-processing error from stages 4-6), the pipeline
        # already ran ``handle_message_processing_error``. Fire the
        # skill-metrics completion hook so ``total_completions`` is
        # NOT bumped (only on success) but ``consecutive_failures``
        # IS incremented for any injected skills — same rationale as
        # the ``except Exception`` branch above (mirrors the
        # work_fn-error failure path). Soft-fail inside the helper,
        # then re-raise so the worker pool's ``_handle_task_failure``
        # marks the task FAILED via ``fail_task``.
        if result.error is not None:
            await self._record_metrics_for_task(task, succeeded=False)
            raise result.error

        # Map ``ProcessingResult`` back to the dict the worker loop
        # expects.
        if result.should_defer:
            # ``on_contention`` already re-queued the task with
            # jittered backoff. Return a dict that signals
            # "re-queued, not failed" so the worker loop can move
            # on to the next claim.
            #
            # NOTE: the skill-metrics completion hook is
            # INTENTIONALLY NOT fired here. A requeue is not a
            # terminal outcome — the task will run again and fire
            # the hook with the real terminal outcome. Firing it
            # here would double-count ``total_completions`` /
            # ``consecutive_failures`` on every retry.
            return {
                "success": False,
                "requeued": True,
                "content": None,
                "message_id": task.message_id,
            }

        return {
            "success": True,
            "content": result.result_content,
            "message_id": task.message_id,
        }

    async def _record_metrics_for_task(
        self,
        task: "Task",
        succeeded: bool,
    ) -> None:
        """Phase 4: fire the skill metrics completion hook for process_message tasks.

        Mirrors :meth:`JobQueueService._record_task_metrics` for the
        ``process_message`` path that bypasses the job queue.
        ``_record_task_metrics`` is wired into
        ``JobQueueService._finalize_terminal``, but child instances
        (workers, coders, any spawned agent) execute via
        ``process_message`` tasks that NEVER route through that hook.
        Without this method, a worker that calls ``skill_feedback``
        would have its ``total_selections`` bumped but
        ``total_completions`` would stay at 0 forever (the on-miss
        feedback row's ``task_succeeded=False`` placeholder is never
        overwritten).

        Reads injected skill IDs from instance metadata
        (``INJECTED_SKILLS_METADATA_KEY``) via the manager's
        ``_instance_repository`` and bumps the denormalized counters
        via :meth:`SkillMetricsService.record_task_completion`. That
        method is idempotent — if the agent's ``skill_feedback``
        already inserted a usage row, this call updates the existing
        row's ``task_succeeded`` column without double-bumping
        ``total_selections``.

        Soft-fail: never raises. Metrics code must never block task
        completion. A failure is logged at WARNING and swallowed so
        the caller (the success / failure paths in ``process()`` /
        ``on_success``) sees the same outcome whether metrics
        recording succeeded or not.

        Args:
            task: The terminal task whose completion should be recorded.
            succeeded: True iff the task ended in the completed
                status; False for any failure path.
        """
        metrics_service = getattr(
            self._manager, "_skill_metrics_service", None
        )
        if metrics_service is None:
            return

        try:
            instance_repo = getattr(
                self._manager, "_instance_repository", None
            )
            agent_id = ""
            project_id: Optional[str] = None
            if instance_repo is not None:
                inst = await asyncio.to_thread(
                    instance_repo.get, task.instance_id
                )
                if inst is not None:
                    agent_id = (
                        getattr(inst, "agent_id", "") or ""
                    )
                    project_id = getattr(inst, "project_id", None)

            # Compute real ``iterations`` and ``duration_seconds`` so
            # the CAPTURED-skill eligibility gate in
            # :class:`SkillMetricsService._record_one` (which requires
            # ``iterations > min_iter OR duration_seconds > min_dur``)
            # can fire for child-instance ``process_message`` tasks.
            # Without these, the hardcoded 0/0 the previous commit
            # passed in always tripped the gate's early ``return None``
            # and child instances could NEVER trigger skill capture
            # — a regression vs the job-queue path. Mirrors
            # :meth:`JobQueueService._get_task_details` (see
            # ``job_queue_service.py`` lines 1915-2082).
            #
            # Also computes ``task_message`` (the snapshot of the
            # user's original request) so the CAPTURED skill-
            # evolution flow has it. Same already-loaded ``messages``
            # list is reused — no second DB roundtrip.
            iterations, duration_seconds, task_message = await self._compute_iterations_and_duration(
                task
            )

            await metrics_service.record_task_completion(
                instance_id=task.instance_id,
                agent_id=agent_id,
                project_id=project_id,
                task_succeeded=succeeded,
                iterations=iterations,
                duration_seconds=duration_seconds,
                task_message=task_message,
            )
        except Exception as exc:
            logger.warning(
                f"Skill metrics recording failed for process_message "
                f"task {getattr(task, 'id', '?')}: {exc}"
            )

    async def _compute_iterations_and_duration(
        self,
        task: "Task",
    ) -> tuple[int, int, str]:
        """Best-effort ``(iterations, duration_seconds, task_message)`` for the metrics hook.

        Mirrors the job-queue path's derivation in
        :meth:`JobQueueService._get_task_details`:

        * ``iterations`` — count of ``type='agent'`` rows on the
          instance's message queue created at or after this task's
          ``created_at``. Falls back to ``0`` when the queue
          repository, instance, or message timestamps are unavailable
          or unparseable — a missing count must NEVER block the
          completion hook. Best-effort lookup, same shape as the JQ
          path so the CAPTURED gate sees comparable values.
        * ``duration_seconds`` — wall-clock seconds from the task's
          ``created_at`` to whichever terminal timestamp exists:
          ``completed_at`` (success path), ``failed_at`` (failure
          path; the Task model doesn't currently carry a
          ``failed_at`` column, so the ``getattr`` fallback
          gracefully returns ``None`` for now), or ``utcnow()`` when
          neither is present (in-flight completion — should not
          happen here but kept as a defensive fallback). Clamped to
          ``>= 0`` so a clock skew never produces a negative metric.
        * ``task_message`` — the FIRST ``type='human'`` message's
          content on the same instance queue, truncated to
          :data:`TASK_MESSAGE_MAX_LEN` (1000) characters with a
          ``...[truncated]`` marker when longer. Same constants as
          the job-queue path so the CAPTURED prompt sees
          identical-shape snapshots regardless of the path. Empty
          string (``""``) when no human message exists or the
          queue repo is missing.

        Args:
            task: The terminal task whose iteration / duration we
                need to derive.

        Returns:
            ``(iterations, duration_seconds, task_message)`` —
            iterations and duration are non-negative ints; the
            message is an empty string when unavailable.
        """
        # Default fallback (no repo, no created_at): 0/0/"".
        iterations = 0
        duration_seconds = 0
        task_message = ""

        # ── duration_seconds ──────────────────────────────────────
        task_created_at: datetime | None = None
        raw_created_at = getattr(task, "created_at", None)
        if isinstance(raw_created_at, datetime):
            task_created_at = raw_created_at
            if task_created_at.tzinfo is None:
                task_created_at = task_created_at.replace(
                    tzinfo=timezone.utc
                )
        elif isinstance(raw_created_at, str) and raw_created_at:
            try:
                task_created_at = datetime.fromisoformat(
                    raw_created_at.replace("Z", "+00:00")
                )
                if task_created_at.tzinfo is None:
                    task_created_at = task_created_at.replace(
                        tzinfo=timezone.utc
                    )
            except (ValueError, TypeError):
                task_created_at = None

        terminal_at: datetime | None = None
        for attr in ("completed_at", "failed_at"):
            raw_terminal = getattr(task, attr, None)
            if raw_terminal is None:
                continue
            if isinstance(raw_terminal, datetime):
                terminal_at = raw_terminal
                if terminal_at.tzinfo is None:
                    terminal_at = terminal_at.replace(tzinfo=timezone.utc)
                break
            if isinstance(raw_terminal, str) and raw_terminal:
                try:
                    terminal_at = datetime.fromisoformat(
                        raw_terminal.replace("Z", "+00:00")
                    )
                    if terminal_at.tzinfo is None:
                        terminal_at = terminal_at.replace(
                            tzinfo=timezone.utc
                        )
                    break
                except (ValueError, TypeError):
                    terminal_at = None

        if task_created_at is not None:
            end_at = terminal_at or datetime.now(timezone.utc)
            delta = end_at - task_created_at
            duration_seconds = max(0, int(delta.total_seconds()))

        # ── iterations ────────────────────────────────────────────
        # Best-effort count of agent-typed message rows enqueued
        # at-or-after ``task.created_at``. ``_queue_repository`` is
        # the same handle ``JobQueueService._get_task_details``
        # reaches via the manager facade. Soft-fail: missing repo,
        # missing timestamps, or a query error all collapse to
        # ``0`` so the completion hook never raises.
        queue_repo = getattr(
            self._manager, "_queue_repository", None
        )
        # ``task_messages`` is the same already-loaded list used by
        # the ``task_message`` extraction below — no second DB
        # roundtrip. Default ``[]`` is the "no queue repo wired" case,
        # which mirrors the JQ path's behaviour (extract returns
        # ``""`` for empty input).
        task_messages: list = []
        if queue_repo is not None:
            try:
                messages = await asyncio.to_thread(
                    queue_repo.get_by_instance, task.instance_id
                )
            except Exception as exc:
                logger.debug(
                    f"ProcessMessageProcessor: failed to fetch "
                    f"messages for instance "
                    f"{(task.instance_id or '')[:8]}... for "
                    f"iteration count: {exc}"
                )
                messages = None

            if messages:
                task_messages = list(messages)
                if task_created_at is not None:
                    filtered: list[Any] = []
                    parse_failed = False
                    for message in task_messages:
                        msg_at = getattr(message, "created_at", None)
                        if msg_at is None:
                            # MessageQueue's timestamp column is
                            # ``enqueued_at``; fall back to that
                            # before declaring the row unusable.
                            msg_at = getattr(
                                message, "enqueued_at", None
                            )
                        parsed: datetime | None = None
                        if isinstance(msg_at, datetime):
                            parsed = msg_at
                        elif isinstance(msg_at, str) and msg_at:
                            try:
                                parsed = datetime.fromisoformat(
                                    msg_at.replace("Z", "+00:00")
                                )
                            except (ValueError, TypeError):
                                parsed = None
                        if parsed is None:
                            parse_failed = True
                            break
                        if parsed.tzinfo is None:
                            parsed = parsed.replace(tzinfo=timezone.utc)
                        if parsed >= task_created_at:
                            filtered.append(message)
                    if parse_failed:
                        # Mirror the JQ path's "count all" fallback
                        # — the gate still sees non-zero iterations
                        # when timestamps are missing.
                        task_messages = list(messages)
                    else:
                        task_messages = filtered
                iterations = sum(
                    1
                    for m in task_messages
                    if getattr(m, "type", None) == "agent"
                )

        # ── task_message ─────────────────────────────────────────
        # Reuse the already-loaded ``task_messages`` list to compute
        # the CAPTURED-flow "what the user asked" snapshot. Same
        # truncation rule as :meth:`JobQueueService._get_task_details`
        # (1000-char cap with ``...[truncated]`` marker) so the
        # CAPTURED prompt sees identical-shape snapshots regardless
        # of the code path. ``from daemon.services.job_queue_service
        # import _extract_task_message_from_messages`` keeps the
        # duplication footprint at zero — both paths share one
        # canonical implementation.
        from daemon.services.job_queue_service import (
            _extract_task_message_from_messages,
        )
        task_message = _extract_task_message_from_messages(task_messages)

        return iterations, duration_seconds, task_message

    def _build_callbacks(self, task: "Task") -> PipelineCallbacks:
        """Build :class:`PipelineCallbacks` for the WorkerPool path.

        ``on_success``     - marks the task COMPLETED in the task
        repo with ``{"success": True, "message_id": ...}``. This
        happens AFTER the pipeline's mark-message-completed,
        dispatch, and child-completion stages, which matches the
        observable behaviour of the post-refactor implementation
        (the unified pipeline's success path ends with the
        ``on_success`` callback).

        ``on_error``       - no-op. The pipeline already runs
        ``handle_message_processing_error`` (which writes the DB
        error event, publishes the lifecycle event, and sends the
        error report to the parent), and the worker pool marks the
        task FAILED via ``fail_task`` when ``process()`` re-raises.
        No additional task-specific cleanup is required.

        ``on_contention``  - throttled gate-contention logging
        (per-instance count + 60-second INFO summary) plus
        ``requeue_task_with_backoff``. Returns
        ``ProcessingResult(success=False, should_defer=True)`` so
        the worker loop knows the task was re-queued. Under the
        asyncio.Lock gate this callback is never invoked — the
        second caller blocks on the same event loop — but the
        body is retained as a defensive fallback.

        ``on_cancel`` is intentionally left as ``None``: the
        pipeline re-raises cancellation, and ``process()``'s outer
        try/except attaches the WorkerPool-specific "task paused"
        log message for ``asyncio.CancelledError``.
        """
        task_id = task.id
        instance_id = task.instance_id
        message_id = task.message_id
        task_repo = self._task_repo
        work_resolver = self._work_resolver
        watcher_repo = self._watcher_repo
        instance_manager = self._manager
        counts = self._contention_counts
        last_info = self._last_info_at
        # W6 — instance repo handle for the usage-limit anchor clear on
        # success (soft-fail inside the helper; captured here so the
        # callback closes over a plain local, same pattern as the
        # watcher-notify handles above).
        instance_repo = getattr(instance_manager, "_instance_repository", None)

        async def on_success(result: ProcessingResult) -> None:
            # Phase 2 Batch 2 — atomically transition the task, then
            # gate the watcher notification on the non-None return.
            # ``complete_task`` returns ``None`` when another caller
            # already won the status=running guard (e.g. stale recovery
            # raced us); skipping the notify in that branch is what
            # gives us exactly-once notifications.
            #
            # v0.13.9 fix (fix/job-completed-result-arm, 2026-09-22):
            # the durable home for the agent's last assistant message
            # is ``Task.result`` (the JobItem ``result_summary`` /
            # ``error_message`` mirror columns were dropped in Phase 5
            # Batch 2 — commit 41633433 — and writes to those names
            # are stripped at the JobRepository layer). The producer
            # here stamps the pipeline's ``ProcessingResult.result_content``
            # under the canonical ``content`` key so the dual-backed
            # resolver (``work_resolver._job_to_record``) can surface it
            # via ``_parse_task_result_summary(task)`` on the next read.
            # The OBSERVER-side pre-fetch (``_get_last_assistant_message_raw``
            # at job_feedback_observer.py:1540-1544) still runs and
            # remains the source for the JOB_COMPLETED event row and
            # the global notification — this ``content`` key is the
            # producer→consumer path that surfaces through the resolver.
            completed_task = await asyncio.to_thread(
                task_repo.complete_task,
                task_id,
                {
                    "success": True,
                    "message_id": message_id,
                    "content": result.result_content,
                },
            )
            if (
                completed_task is not None
                and work_resolver is not None
                and watcher_repo is not None
            ):
                # N8 (mission-class, 2026-09-03, ``feature/mission-class``)
                # — per-kind token at the notify site. The Task row's
                # work_id here is also the JobItem PK for the message
                # mirror it carries (Fix C read-model split); a mirror
                # row's per-kind dispatch surfaces ``settled`` (NOT
                # ``completed``). Resolve via the resolver so the
                # rendered token matches the row's actual kind — the
                # Task branch returns ``"completed"`` for the
                # task-backed WorkRecord, the JobItem branch returns
                # ``"settled"`` for a mirror. Default ``"completed"``
                # for the un-resolvable branch keeps the prior
                # behaviour (the wire text is the task-outcome
                # vocabulary, which is correct for Task rows).
                per_kind_status = work_resolver.per_kind_status_for(
                    completed_task.work_id,
                    default="completed",
                )
                # DEFECT-1b (2026-09-24, fix/watch-notify-delivery-gaps):
                # thread ``result_summary=`` directly with the in-memory
                # ``ProcessingResult.result_content`` (the agent's last
                # assistant message) instead of relying on the resolver's
                # ``task.result`` read. The resolver read races the
                # ``complete_task`` commit: live E2E (work_id
                # 4a7236e2..., 2026-09-24) showed the notify enqueue 60ms
                # BEFORE the Task row's commit became visible to the
                # resolver, so ``_parse_task_result_summary`` saw an empty
                # ``task.result`` and the watcher body carried NO
                # ``Result:`` line despite ``Task.result`` being committed.
                # Same threading discipline as the OBSERVER's post-commit
                # outbox (``job_feedback_observer.py:2076``), but here we
                # hold the content in scope from the pipeline return value
                # (``gate_outcome.content``) so we don't need a second
                # message-queue pre-fetch. The kwarg overrides the
                # resolver fallback in ``work_notifier.effective_result``
                # (``work_notifier.py:306``), closing the gap.
                await notify_work_watchers(
                    work_id=completed_task.work_id,
                    status=per_kind_status,
                    instance_manager=instance_manager,
                    work_resolver=work_resolver,
                    watcher_repo=watcher_repo,
                    result_summary=result.result_content,
                )

            # Phase 4 fix: fire the skill metrics completion hook
            # for ``process_message`` tasks that bypass the
            # job-queue path. ``complete_task`` returning non-None
            # is the canonical "we won the status=running race" gate
            # — same gate as the watcher notify above. Soft-fail
            # inside the helper; never blocks the success path.
            if completed_task is not None:
                await self._record_metrics_for_task(
                    task, succeeded=True
                )

            # ─── Fix B — inline idempotent mirror transition ───
            # The T0 finalization of the message-mirror JobItem
            # (the JobItem side of the virtual-job pair). Called
            # AFTER ``complete_task`` commits so the Task is the
            # authoritative "work is done" signal and the JobItem
            # mirror is the read-model projection that follows.
            #
            # RACE COEXISTENCE — the inline transition is safe to
            # race with:
            #   * the observer's ``_finalize_job_db_sync``
            #     (job_feedback_observer.py) — the SQL guard
            #     ``admission_state IN ('queued','active')`` ensures
            #     exactly one writer wins.
            #   * ``reconcile_terminal_task`` (Step 4 post-commit).
            #   * the instance-terminal cascade
            #     (``_terminate_instance_db_sync`` in
            #     ``instance_lifecycle.py``).
            #   * ``force_finalize_orphan`` (legacy reaper path).
            #   * f2's pre-retirement path (which the f-sweep's
            #     message-skip now blocks for message-type rows
            #     anyway — defense-in-depth).
            #
            # Soft-fail: any exception is logged and swallowed so
            # the success path is never blocked by the mirror
            # transition. The SQL guard makes race-loss a silent
            # no-op so the soft-fail is purely belt-and-braces.
            # The repo access pattern mirrors the existing
            # ``getattr(self._manager, "_queue_repository", None)``
            # style at the iterations-count block above — soft
            # ``getattr`` so unit tests that wire a partial
            # ``InstanceManager`` do not crash.
            job_repo = None
            # Engine phase (Shape (b) site 1): bind OUTSIDE the
            # conditional below — when the Task is already terminal
            # (concurrent-finalizer race, complete_task → None) the
            # block is skipped entirely, and the post-block notify read
            # would raise UnboundLocalError (merge-blocker fix round
            # 2026-09-20).
            finalized_mirror = None
            job_queue_service = getattr(
                instance_manager, "_job_queue_service", None
            )
            if job_queue_service is not None:
                job_repo = getattr(job_queue_service, "_repository", None)
            if (
                completed_task is not None
                and job_repo is not None
                and getattr(completed_task, "work_id", None) is not None
            ):
                try:
                    finalized_mirror = await asyncio.to_thread(
                        job_repo.finalize_mirror_job_at_completion,
                        completed_task.work_id,
                    )
                except Exception as mirror_exc:
                    logger.warning(
                        f"Fix B inline mirror transition soft-failed "
                        f"for task_id={getattr(completed_task, 'id', '?')} "
                        f"work_id={completed_task.work_id}: "
                        f"{type(mirror_exc).__name__}: {mirror_exc} "
                        f"— F-1 "
                        f"``reconcile_terminal_message_mirrors`` is the "
                        f"bounded residual recoverer; the legacy "
                        f"``reap_legacy_mirror_zombies`` leg remains "
                        f"pre-cutover-only, and the observer may also race "
                        f"as a terminal writer",
                        exc_info=True,
                    )

            # Engine phase (Shape (b) §2 site 1): post-commit mirror
            # notify. The Fix-B inline finalize is a structurally silent
            # terminal write (no observer lifecycle event exists on this
            # path). Canonical facade, mirror token 'settled' — the
            # row's terminal_reason='completed' is the per-kind bridge
            # input, never the notify token. Guard: the write returns
            # None on race-loss / task-kind ⇒ no notify (phantom-event
            # guard).
            #
            # C3 (2026-09-25, ``fix/mission-terminal-watch-report-publish``):
            # thread ``result_summary=result.result_content`` so the
            # settled envelope carries a populated ``Result:`` line.
            # ``result.result_content`` is the in-memory
            # ``ProcessingResult.result_content`` (the agent's last
            # assistant message) — race-safe via the producer-side
            # threading that DEFECT-1b established for the
            # ``completed`` arm above (task_processor.py:1010-1020).
            # Pre-C3 (M3 settled guardrail, 2026-09-24) the
            # ``result_summary`` kwarg was intentionally omitted for
            # settled envelopes — the M3 by-design NO-Result-block
            # shape. C3 reverses that for settled-mirror envelopes
            # specifically (user-ratified, 2026-09-25): the
            # ``result.result_content`` is in scope from the
            # pipeline return value and threading it closes the
            # same ``task.result`` commit-visibility race the
            # DEFECT-1b close documented at
            # task_processor.py:1010-1020.
            if finalized_mirror is not None and job_queue_service is not None:
                try:
                    await job_queue_service.notify_watchers(
                        completed_task.work_id, "settled",
                        result_summary=result.result_content,
                    )
                except Exception as e:
                    logger.warning(
                        f"on_success: notify_watchers failed for "
                        f"{completed_task.work_id[:8]}... (settled): {e}"
                    )

            # W6 — usage-limit anchor clear (success ENDS the episode):
            # a successful turn means the quota window lifted; remove
            # ``usage_limit_first_seen_at`` so the next quota hit on
            # this instance starts a FRESH window (set-once is
            # per-episode). Unconditional + soft-fail — deleting an
            # absent key is a no-op on both dialects, and clearing
            # must never break a finalize.
            await asyncio.to_thread(
                clear_usage_limit_first_seen, instance_repo, instance_id
            )

        async def on_error(result: ProcessingResult) -> None:
            # The pipeline already ran ``handle_message_processing_error``
            # before invoking this callback, and ``process()`` re-raises
            # ``result.error`` afterwards so the worker pool can mark
            # the task FAILED. There is no task-specific cleanup to do
            # here.
            return

        async def on_contention(exc: Exception) -> ProcessingResult:
            # Cross-dispatcher contention (defensive fallback). Under
            # the asyncio.Lock gate this callback is never invoked —
            # the second caller blocks on the same event loop until
            # the holder releases. The body is retained as a safety
            # net for any future gate that does signal contention.
            #
            # Back off: re-queue the task to PENDING with a jittered
            # ``next_retry_at`` (0.5–2.0 s) so the worker poll does NOT
            # re-claim the same task immediately and busy-spin against
            # the holding MESSAGE job.
            #
            # Log at DEBUG per occurrence to avoid flooding on a
            # hot instance; emit a throttled INFO summary at most
            # once per minute per instance.
            counts[instance_id] = counts.get(instance_id, 0) + 1
            logger.debug(
                f"ProcessMessageProcessor: gate contention for task {task_id} "
                f"instance={instance_id[:8]}... "
                f"— re-queuing with backoff: {type(exc).__name__}: {exc}"
            )
            now = time.monotonic()
            last = last_info.get(instance_id, 0.0)
            if now - last >= 60.0:
                logger.info(
                    f"ProcessMessageProcessor: gate contention summary "
                    f"instance={instance_id[:8]}... "
                    f"count={counts[instance_id]} "
                    f"in the last {int(now - last)}s"
                )
                last_info[instance_id] = now

            # Transition: RUNNING -> PENDING with a short jittered
            # backoff. ``requeue_task_with_backoff`` is conditional
            # on ``status='running'`` so a task that has been
            # completed/cancelled in the meantime is left alone.
            await asyncio.to_thread(
                task_repo.requeue_task_with_backoff, task_id
            )
            # Bail out of this task run without an exception — the
            # next worker poll will re-claim and retry.
            return ProcessingResult(success=False, should_defer=True)

        return PipelineCallbacks(
            on_success=on_success,
            on_error=on_error,
            on_contention=on_contention,
        )


class SendReportProcessor(BaseProcessor):
    """Processor for send_report tasks.

    Sends completion reports to parent instances.
    """

    def __init__(
        self,
        instance_manager,
        task_repo: "TaskRepository",
        event_repo: "EventRepository | None",
    ):
        self._manager = instance_manager
        self._task_repo = task_repo
        self._event_repo = event_repo

    async def process(self, task: "Task", cancellation_token: "CancellationToken | None" = None) -> dict[str, Any]:
        """Send a completion report to the parent instance.

        Args:
            task: The task with report data.
            cancellation_token: Optional token for cancellation.

        Returns:
            Result dictionary.
        """
        logger.info(f"Sending report for task {task.id}")

        raise NotImplementedError(f"SendReportProcessor.process() not yet implemented for task {task.id}")


class CleanupProcessor(BaseProcessor):
    """Processor for cleanup tasks.

    Handles instance termination and resource cleanup.
    """

    def __init__(
        self,
        instance_manager,
        task_repo: "TaskRepository",
        event_repo: "EventRepository | None",
    ):
        self._manager = instance_manager
        self._task_repo = task_repo
        self._event_repo = event_repo

    async def process(self, task: "Task", cancellation_token: "CancellationToken | None" = None) -> dict[str, Any]:
        """Perform cleanup for an instance.

        Args:
            task: The task with cleanup instructions.
            cancellation_token: Optional token for cancellation.

        Returns:
            Result dictionary.
        """
        logger.info(f"Cleanup task {task.id} for instance {task.instance_id[:8]}...")

        raise NotImplementedError(f"CleanupProcessor.process() not yet implemented for task {task.id}")


class HeartbeatEmitStuckProcessor(BaseProcessor):
    """Processor for ``heartbeat_emit_stuck`` one-shot wedge-guard wakes.

    Mid-flight QA channel (design §4.3 / §8.7, 2026-09-21). Each
    ``heartbeat_emit_stuck`` Task row is ONE link of a FINITE chain
    (max 3 emissions) — the wedge guard. The row is future-dated
    (``next_retry_at``) at pause time and at each re-arm; the standard
    atomic claim wakes it exactly once, ≤3s after the due time. There
    is no loop, no poll, no periodic scan.

    Processing sequence (first statement after claim is the durable
    no-op predicate — OQ-4 #2):

    1. **No-op predicate (durable, never in-RAM pack status):**
       ``find_suspended_turn_for_answer(asker)`` returns ``None``
       once the answer consumed the handle (``ResumeTurn`` clears
       ``suspension_reason``/``resume_target_turn_id``) — that is the
       "answer already landed" signal. Also read the asker instance
       status: TERMINATED/COMPLETED/ERROR/FAILED → silent no-op
       completion (the claim-gate carve-out is deliberately broad
       over TERMINATED so this row is claimable — the terminal no-op
       IS its cleanup path; no orphaned invisible rows by
       construction).
    2. **Wedge alive → emit** ``stuck_awaiting_answer`` on the push
       lanes (EventBus + LiveEventHub + work_notifier non-terminal
       fan-out). ``emission_index`` derives from PERSISTED event
       history (count of prior stuck events for the pack id + 1).
    3. **Re-arm clause (MAJOR-2):** when ``emission_index < 3`` (the
       escalation threshold), mint EXACTLY ONE successor one-shot at
       ``now + STUCK_HEARTBEAT_AFTER_SECONDS`` for the SAME asker.
       No successor when ``emission_index >= 3`` OR the no-op
       predicate fired (self-cancel).
    4. **Escalation at ``emission_index == 3``:** call
       ``manager.terminate_instance`` DIRECTLY (NOT via task-ERROR →
       ``JobFeedbackObserver`` inference — that drifts into the
       deferred error-lane defect, ``error_reporting.py:222-296``)
       and fan out UNCONDITIONALLY to ``NotificationBroadcaster``
       (``emit_question_escalation``) so operators see the wedge even
       when every watch row was GC'd. The terminate cascade lives
       inside ``terminate_instance`` itself.

    Concurrency-gate interaction (approver item H7): the heartbeat
    row's ``instance_id`` IS the asker. When the asker has resumed
    and another of its tasks is RUNNING, the per-instance
    concurrency gate (``status='running'``-only, untouched by the
    carve-out) holds this row PENDING for that turn's duration —
    deterministic, bounded interference (~ms), accepted per OQ-4 #3.
    The processor itself consumes NO asker concurrency slot beyond
    its own claimed row.

    Crash between claim and emit: ``StaleTaskRecovery`` force-cancels
    and mints a retry child preserving ``task_type`` / ``instance_id``
    / ``next_retry_at`` → re-claim → the no-op check re-runs. At-least-
    once in the crash window, exactly-once normally — the same
    contract as PROCESS_REPORT delivery.
    """

    def __init__(
        self,
        instance_manager,
        task_repo: "TaskRepository",
        event_repo: "EventRepository | None",
    ):
        self._manager = instance_manager
        self._task_repo = task_repo
        self._event_repo = event_repo

    async def process(self, task: "Task", cancellation_token: "CancellationToken | None" = None) -> dict[str, Any]:
        """Emit one wedge-guard heartbeat (or no-op / escalate).

        Args:
            task: The claimed ``heartbeat_emit_stuck`` task. Its
                ``instance_id`` is the ASKER.
            cancellation_token: Optional token (unused — the emission
                is short-lived; completion is idempotent).

        Returns:
            Result dictionary for the worker log.
        """
        from daemon.constants import (
            STUCK_HEARTBEAT_AFTER_SECONDS,
            STUCK_HEARTBEAT_ESCALATION_INDEX,
        )
        from daemon.repositories.instance.models import InstanceStatus
        from daemon.repositories.task.models import SuspensionReason
        from daemon.services.midflight_qa import (
            emit_question_escalation_notification,
            emit_stuck_awaiting_answer,
            enumerate_mission_work_ids,
            mint_stuck_heartbeat_one_shot,
            read_question_pack_id_from_metadata,
        )

        asker_id = task.instance_id
        logger.info(
            f"HeartbeatEmitStuck task {task.id}: checking wedge for asker "
            f"{asker_id[:8]}..."
        )

        # ── 1. Durable no-op predicate (OQ-4 #2) ─────────────────────
        # find_suspended_turn_for_answer is the durable "answer already
        # landed" check — NOT the in-RAM QuestionManager pack status
        # (gone on restart). A ValueError (ambiguous rows) is treated
        # as "handle present" — the wedge check errs on the side of
        # emitting (bounded: 3 emissions, then escalation).
        handle = None
        try:
            handle = await asyncio.to_thread(
                self._task_repo.find_suspended_turn_for_answer, asker_id
            )
        except Exception as e:  # noqa: BLE001 — ambiguity still counts as alive
            logger.warning(
                f"HeartbeatEmitStuck task {task.id}: handle lookup raised "
                f"({type(e).__name__}: {e}) — treating wedge as alive"
            )
            handle = "ambiguous"

        asker_status: str | None = None
        try:
            instance = await asyncio.to_thread(
                getattr(self._manager, "_instance_repository").get, asker_id
            )
            asker_status = getattr(instance, "status", None) if instance else None
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"HeartbeatEmitStuck task {task.id}: asker status read "
                f"failed ({type(e).__name__}: {e})"
            )

        _TERMINAL = {
            InstanceStatus.COMPLETED.value,
            InstanceStatus.TERMINATED.value,
            InstanceStatus.ERROR.value,
            InstanceStatus.FAILED.value,
        }
        if handle is None or asker_status in _TERMINAL or asker_status is None:
            # Answer already landed (handle consumed) OR asker
            # terminal/missing → the heartbeat SELF-CANCELS: complete
            # silently, mint NO successor.
            logger.info(
                f"HeartbeatEmitStuck task {task.id}: no-op (handle={handle!r}, "
                f"asker_status={asker_status!r}) — self-cancelling, no successor"
            )
            await asyncio.to_thread(
                self._task_repo.complete_task,
                task.id,
                {
                    "success": True,
                    "emission": "no_op",
                    "reason": "handle_consumed_or_terminal",
                },
            )
            return {
                "success": True,
                "content": "heartbeat no-op (wedge resolved or asker terminal)",
                "emission": "no_op",
            }

        # ── 2. Wedge alive → emit ────────────────────────────────────
        pack_id = read_question_pack_id_from_metadata(self._manager, asker_id)
        # Fix pass MINOR-1: report ``1800 × prior`` — the number of
        # PERSISTED prior stuck events for this pack IS the number of
        # full 1800s intervals elapsed since pause (emission #1 fires
        # at pause time with waiting_for_seconds=0, heartbeat #k lands
        # at t = k×1800s with k prior rows). The old ``× (prior+1)``
        # double-counted the current interval (heartbeat #2 at t=1800s
        # reported 3600s) and drifted from the "~60 min escalation"
        # prose (escalation fires at heartbeat #3, t≈3600s).
        waiting_for_seconds = STUCK_HEARTBEAT_AFTER_SECONDS * (
            await self._derive_prior_emissions(asker_id, pack_id)
        )
        emission_index, _notified = await emit_stuck_awaiting_answer(
            self._manager,
            asker_id,
            pack_id,
            waiting_for_seconds=waiting_for_seconds,
        )

        escalated = False
        if emission_index >= STUCK_HEARTBEAT_ESCALATION_INDEX:
            # ── 4. Escalation: terminate + unconditional broadcast ──
            escalated = True
            logger.warning(
                f"HeartbeatEmitStuck task {task.id}: ESCALATION — asker "
                f"{asker_id[:8]}... wedged awaiting answer after "
                f"{emission_index} emissions; terminating asker and "
                f"broadcasting operator escalation"
            )
            # PRE-FLIP receipt snapshot (question-watch-fanout iteration
            # 1, review blocker): the terminate cascade DELETES the
            # asker's ``task`` rows UNCONDITIONALLY (Step 4b,
            # ``DELETE FROM task WHERE instance_id = :iid``) while the
            # instances row survives status-only. For a ROOT-asker
            # mission (the canonical wedge geometry — the asker IS the
            # chat-mission leader) a POST-flip receipt scan finds NO
            # Task rows, so mission watchers armed on Task receipts
            # would be unreachable for the escalation envelope. Resolve
            # the mission receipt set HERE, before the flip, and pass
            # it through to the escalation emission. Watcher ROWS are
            # safe: terminate only removes watches OWNED by the
            # terminated instance.
            escalation_mission_work_ids: list[str] = []
            try:
                escalation_mission_work_ids = enumerate_mission_work_ids(
                    self._manager, asker_id
                )
            except Exception as e:  # noqa: BLE001 — snapshot is best-effort
                logger.warning(
                    f"HeartbeatEmitStuck task {task.id}: pre-flip mission "
                    f"receipt snapshot failed for asker "
                    f"{asker_id[:8]}...: {type(e).__name__}: {e}"
                )
            try:
                await asyncio.to_thread(
                    self._task_repo.complete_task,
                    task.id,
                    {
                        "success": True,
                        "emission": "escalated",
                        "emission_index": emission_index,
                    },
                )
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    f"HeartbeatEmitStuck task {task.id}: complete-before-"
                    f"escalate failed: {e}"
                )
            # terminate_instance DIRECTLY (never via observer inference
            # — the deferred error-lane defect is out of scope). The
            # terminate cascade (children, cleanup, mirrors) lives
            # inside terminate_instance itself.
            try:
                await self._manager.terminate_instance(
                    asker_id,
                    terminal_reason="wedge_guard_terminated",
                )
            except Exception as e:  # noqa: BLE001 — escalation must never crash the worker
                logger.warning(
                    f"HeartbeatEmitStuck task {task.id}: escalation "
                    f"terminate failed for asker {asker_id[:8]}...: "
                    f"{type(e).__name__}: {e}"
                )
            # Unconditional NotificationBroadcaster fan-out (MINOR-7:
            # WARN-carried, never raises) + mission-watcher delivery
            # keyed on the PRE-FLIP receipt snapshot.
            asker_agent_id = None
            try:
                instance = await asyncio.to_thread(
                    getattr(self._manager, "_instance_repository").get, asker_id
                )
                asker_agent_id = getattr(instance, "agent_id", None)
            except Exception:  # noqa: BLE001
                pass
            await emit_question_escalation_notification(
                self._manager,
                asker_id,
                asker_agent_id,
                pack_id,
                emission_index,
                mission_work_ids=escalation_mission_work_ids,
            )
            return {
                "success": True,
                "content": (
                    f"heartbeat escalated at emission_index={emission_index}"
                ),
                "emission": "escalated",
                "emission_index": emission_index,
            }

        # ── 3. Re-arm: exactly ONE successor (MAJOR-2) ──────────────
        mint_stuck_heartbeat_one_shot(self._manager, asker_id)
        await asyncio.to_thread(
            self._task_repo.complete_task,
            task.id,
            {
                "success": True,
                "emission": "stuck_awaiting_answer",
                "emission_index": emission_index,
                "re_armed": True,
            },
        )
        return {
            "success": True,
            "content": (
                f"heartbeat emission_index={emission_index}; successor minted"
            ),
            "emission": "stuck_awaiting_answer",
            "emission_index": emission_index,
            "re_armed": True,
        }

    async def _derive_prior_emissions(
        self, asker_id: str, pack_id: str | None
    ) -> int:
        """Count prior stuck emissions for the pack (best-effort, 0 on miss)."""
        from daemon.repositories.event.models import EventKind

        event_repo = getattr(self._manager, "_event_repo", None)
        if event_repo is None or not pack_id:
            return 0
        try:
            return int(
                event_repo.count_kind_for_instance_matching(
                    instance_id=asker_id,
                    kind=EventKind.STUCK_AWAITING_ANSWER.value,
                    data_like=pack_id,
                )
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "HeartbeatEmitStuck: prior-emission count failed for asker "
                "%s: %s",
                asker_id[:8],
                e,
            )
            return 0


class TaskProcessor:
    """Routes tasks to type-specific processors and provides thread-safe execution.

    TaskProcessor is the main interface for the WorkerPool. It:
    1. Claims pending tasks from the database (thread-safe)
    2. Routes tasks to type-specific processors
    3. Provides the thread-to-async bridge for processing
    4. Updates task status in the database
    """

    def __init__(
        self,
        task_repo: "TaskRepository",
        instance_manager,
        event_repo: "EventRepository | None" = None,
        graph_timeout_minutes: float = 40.0,
        source_dispatcher=None,  # ResponseDispatcher for external routing
        work_resolver=None,  # WorkResolverService — Phase 2 Batch 2 notification
        watcher_repo=None,  # JobWatcherRepository — Phase 2 Batch 2 notification
    ):
        """Initialize the task processor.

        Args:
            task_repo: TaskRepository for task operations.
            instance_manager: InstanceManager for message processing.
            event_repo: Optional EventRepository for event creation.
            graph_timeout_minutes: Hard timeout for LangGraph execution (MainLoopBridge).
            source_dispatcher: Optional ResponseDispatcher for external routing.
            work_resolver: Optional WorkResolverService for ``on_success``
                notification routing (Phase 2 Batch 2). When ``None``,
                the ``on_success`` callback short-circuits the
                notification call so direct-construction tests / partial
                wiring do not crash. Wired in via ``set_work_resolver``
                from ``daemon/api.py`` after construction.
            watcher_repo: Optional JobWatcherRepository for the
                ``on_success`` notification claim (Phase 2 Batch 2).
                Same nullability contract as ``work_resolver``.
        """
        self._task_repo = task_repo
        self._instance_manager = instance_manager
        self._event_repo = event_repo
        self._graph_timeout_minutes = graph_timeout_minutes
        self._source_dispatcher = source_dispatcher
        self._work_resolver = work_resolver
        self._watcher_repo = watcher_repo

        # Create type-specific processors
        # Phase 1 (2026-06-24, report-lane decoupling): PROCESS_REPORT
        # shares the ProcessMessageProcessor pipeline because report
        # delivery is identical — read ``message_queue`` row by
        # ``message_id``, feed ``message.content`` to ``_do_process``.
        # Reports differ from user messages ONLY in admission (they
        # have no JobItem) and so are routed to a different TaskType
        # that bypasses the cross-system job guard in
        # ``claim_pending_task``. The processor itself is the same
        # class instance — aliasing avoids code duplication while
        # keeping the dispatcher table self-documenting.
        self._processors: dict[str, BaseProcessor] = {
            "process_message": ProcessMessageProcessor(
                instance_manager, task_repo, event_repo,
                message_repository=instance_manager._queue_repository,
                source_dispatcher=source_dispatcher,
                work_resolver=work_resolver,
                watcher_repo=watcher_repo,
            ),
            "process_report": ProcessMessageProcessor(
                instance_manager, task_repo, event_repo,
                message_repository=instance_manager._queue_repository,
                source_dispatcher=source_dispatcher,
                work_resolver=work_resolver,
                watcher_repo=watcher_repo,
            ),
            "send_report": SendReportProcessor(
                instance_manager, task_repo, event_repo,
            ),
            "cleanup": CleanupProcessor(
                instance_manager, task_repo, event_repo,
            ),
            # Mid-flight QA channel (2026-09-21, design §4.3): the
            # wedge-guard one-shot wake. Default-lane fuel; wake
            # latency ≤3s after ``next_retry_at`` via the existing
            # condition-timeout claim loop. The asker-bound row is
            # claimable while the asker is PAUSED via the type-scoped
            # carve-out in ``claim_pending_task`` (repository.py — the
            # ``heartbeat_emit_stuck`` disjunct around the pause gate).
            # Per-instance concurrency gate interaction: when the asker
            # is RUNNING (resumed mid-chain), the gate serializes this
            # row behind the asker's live turn — deterministic, bounded
            # (see HeartbeatEmitStuckProcessor docstring / OQ-4 #3).
            "heartbeat_emit_stuck": HeartbeatEmitStuckProcessor(
                instance_manager, task_repo, event_repo,
            ),
        }

    def claim_task(
        self, worker_id: str, lane: Literal["default", "chat"] = "default"
    ) -> "Task | None":
        """Atomically claim the next pending task.

        This is called from the worker thread (synchronous).

        ``lane`` is the calling pool's routing-INTENT signal
        (``"default"`` or ``"chat"`` — chat-source-worker-lane,
        Task #8 / reviewer F3), forwarded to
        ``TaskRepository.claim_pending_task`` as a CLAIM ARGUMENT.
        The TaskProcessor remains the SHARED SINGLETON across pools —
        the lane is never processor state. Row-level enforcement
        lives in the source-prefix predicate inside
        ``claim_pending_task``; the default value preserves the
        pre-lane behavior byte-for-byte for every existing caller.

        Args:
            worker_id: The worker claiming the task.
            lane: Routing-intent signal from the calling pool.

        Returns:
            The claimed task, or None if no tasks available.
        """
        task = self._task_repo.claim_pending_task(worker_id, lane=lane)
        # ── B31 (chat-bound instance lifecycle) — the heartbeat fence ──────
        # The heartbeat_emit_stuck disjunct in claim_pending_task bypasses
        # the PAUSED/TERMINATED status exclusion entirely, so a superseded
        # row's heartbeat Task is claimable through it. Consult the fence IN
        # THE CALLER (task/repository.py stays NO EDIT) and complete the row
        # as a SILENT no-op — no emit, no successor, no turn.
        if (
            task is not None
            and getattr(task, "task_type", None) == "heartbeat_emit_stuck"
            and self._instance_is_superseded(getattr(task, "instance_id", None))
        ):
            logger.info(
                "claim_task: heartbeat_emit_stuck task %s for superseded "
                "instance %s — completed as a silent no-op (fenced)",
                getattr(task, "id", "?"),
                (getattr(task, "instance_id", "") or "")[:8],
            )
            try:
                self._task_repo.complete_task(
                    task.id,
                    {
                        "success": True,
                        "emission": "no_op",
                        "reason": "superseded_target",
                    },
                )
            except Exception as exc:  # noqa: BLE001 — never wedge the claim loop
                logger.warning(
                    "claim_task: completing superseded heartbeat task %s "
                    "failed: %s: %s",
                    getattr(task, "id", "?"),
                    type(exc).__name__,
                    exc,
                )
            return None
        return task

    def _instance_is_superseded(self, instance_id: str | None) -> bool:
        """B31 — TRUE iff the instance carries a supersession record.

        Synchronous (the claim runs on a worker thread). A read error FAILS
        OPEN — the G1/G3 fences remain authoritative.
        """
        from daemon.services.supersession import predecessor_is_fenced

        return predecessor_is_fenced(
            instance_id, engine=getattr(self._instance_manager, "engine", None)
        )

    def run_task(self, task: "Task", cancellation_token: "CancellationToken | None" = None) -> None:
        """Run a task asynchronously via the main event loop.

        This method is called from the worker thread. It uses
        MainLoopBridge to run the async processing code.

        Args:
            task: The task to run.
            cancellation_token: Optional token for cancellation.

        Raises:
            Exception: If the task fails.
        """
        processor = self._processors.get(task.task_type)
        if processor is None:
            raise ValueError(f"Unknown task type: {task.task_type}")

        async def _run():
            return await processor.process(task, cancellation_token=cancellation_token)

        # Bridge from worker thread to main event loop
        # Use config-based graph timeout (0 = no timeout)
        timeout = self._graph_timeout_minutes * 60.0 if self._graph_timeout_minutes > 0 else None
        return MainLoopBridge.run_async(_run(), timeout=timeout)

    def get_pending_count(self) -> int:
        """Get the number of pending tasks."""
        return self._task_repo.get_pending_count()

    def set_work_resolver(self, work_resolver) -> None:
        """Late-wire the WorkResolverService for Phase 2 Batch 2 notification.

        Wired by ``daemon/api.py`` AFTER ``setup_worker_pool`` returns,
        because the resolver is constructed in ``api.py`` after the
        worker pool (it depends on the JobRepository). The TaskProcessor
        is constructed inside ``setup_worker_pool`` so it must accept
        the resolver via setter rather than constructor.
        """
        self._work_resolver = work_resolver

    def set_watcher_repo(self, watcher_repo) -> None:
        """Late-wire the JobWatcherRepository for Phase 2 Batch 2 notification.

        Same rationale as :meth:`set_work_resolver` — constructed in
        ``api.py`` after the worker pool.
        """
        self._watcher_repo = watcher_repo
