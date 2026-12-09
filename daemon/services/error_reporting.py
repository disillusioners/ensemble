"""Error reporting service for handling and reporting errors to parent instances."""

import asyncio
import logging
import uuid
from datetime import datetime, timezone

from daemon.services.timestamps import now_utc_naive
from typing import TYPE_CHECKING, NamedTuple

from sqlalchemy import text
from sqlmodel import Session

from ..repositories.instance.models import Instance, InstanceStatus
from ..repositories.message_queue.models import MessageQueue, MessageStatus
from .report_integrity_guard import log_declared_waiting_violations
from ..write_pause_guard import WriteGuardSession

if TYPE_CHECKING:
    from ..config import Config
    from ..persistence import MessageQueueRepository
    from ..repositories.instance.repository import SQLModelInstanceRepository
    from .event_publisher import EventPublisherService


logger = logging.getLogger(__name__)

# Error report severity classification
CRITICAL_ERROR_TYPES = frozenset({
    "max_retries_exceeded",
    "circuit_breaker_open",
    # Exhaustion terminal of the validation lane (monitoring-followups):
    # a validation-family exception stamped ``retry_budget_exhausted`` by
    # the agent_node loud-ERROR handler — i.e. the provider-failure
    # terminal with the FULL retry budget burned (transient attempts +
    # HA failover). Minted by ``_classify_error_type``
    # (message_processing_errors.py); see ``RETRY_BUDGET_EXHAUSTED_MARKER``
    # (daemon/constants.py). Plain (non-exhaustion) ``validation_error``
    # deliberately stays warning — only the retries-burned terminal is
    # critical.
    "validation_error_exhausted",
})
# "Recoverable" here means RESUME semantics (an operator/automation can still
# revive the instance) — NOT the same vocabulary as RECOVERY_GUIDANCE_HINT's
# "cannot be recovered by waiting", which is about autonomous self-healing.
RECOVERABLE_ERROR_TYPES = frozenset({"watchdog_timeout", "circuit_breaker_open"})

# Recovery guidance appended to every error report sent to a parent instance.
#
# WHY: in the verified prod incident f10b7694 (2026-08-15) the parent LLM
# received the child error report and chose "wait and see" — but ERROR is a
# TERMINAL status, so the failed instance never resumes on its own and the
# completion gate closed the parent as COMPLETED while the child work was
# silently lost. The gate and terminal statuses are deliberately untouched
# (final design decision); instead this hint tells the parent LLM, in-band,
# that waiting cannot work and what the valid recovery options are.
RECOVERY_GUIDANCE_HINT = """\
[RECOVERY GUIDANCE]
This error cannot be recovered by waiting — the instance will not resume on its own.
Recovery options:
1. Try revive: send a "continue" message to the failed instance. This revives it from its last checkpoint. Do this AT MOST ONCE.
2. If revive fails or the instance errors again: spawn a new child instance to check the state and continue the task.
3. If a replacement also fails the same way: stop retrying and report the situation upward instead of spawning again.
Do not wait for the failed instance to recover by itself."""


# Type-specific guidance for the graph recursion-ceiling terminal
# (``turn_budget_exhausted`` — minted by ``_classify_error_type`` in
# ``daemon/services/message_processing_errors.py`` when the agent's per-turn
# step budget is exhausted).
#
# WHY a separate block: the generic hint above tells the parent to "revive
# AT MOST ONCE" and, on a second failure, to spawn a replacement. For a budget
# cut BOTH are wrong — the turn was cut by the step ceiling, not by a fault,
# and a replacement with the same budget hits the SAME wall. The work done up
# to the cut is preserved in the checkpoint, so the recovery is to continue
# with a NARROWER scope or a larger budget.
#
# This is a DELIBERATE terminus, NOT a fault: it stays OUT of
# ``CRITICAL_ERROR_TYPES`` (severity ``warning``).
#
# THE TERMINAL FACT IS IN-BAND: the type-specific block REPLACES the generic
# hint, and the generic hint was the only place that told the parent the
# instance is terminal. Without that fact a parent can read "continue with a
# NARROWER scope" as *wait for the cut turn to continue* rather than
# *re-dispatch*. On this path the instance IS made terminal —
# ``handle_message_processing_error`` publishes ``status="error"`` — so the
# sentence is TRUE. It deliberately avoids the word "revive" (a revive
# re-enters the same wall).
TURN_BUDGET_EXHAUSTED_GUIDANCE = """\
[TURN BUDGET EXHAUSTED]
This turn was cut by the step budget, not by a fault — the work done before the cut is preserved in the checkpoint.
The instance's status is ERROR and it will not resume on its own — re-dispatch a narrower scope.
Recovery: continue with a NARROWER scope, or with a larger step budget for that agent. Do not retry the same scope into the same wall."""


# Per-error-type guidance overrides. ``RECOVERY_GUIDANCE_HINT`` stays the
# fallback for every type that has no specific block — the generic hint is
# appended to EVERY error report exactly as before, so no existing type's
# report changes.
#
# The override EXISTS because the generic hint's recovery ladder ("revive it
# AT MOST ONCE", then "spawn a replacement") is actively wrong for a budget
# cut: a revived child with the SAME step budget hits the SAME wall. The
# type-specific block says what actually recovers this terminal.
#
# Keys are the error_type strings minted by ``_classify_error_type``
# (``daemon/services/message_processing_errors.py``) — same
# cross-module-string convention as ``CRITICAL_ERROR_TYPES`` above.
TYPE_SPECIFIC_GUIDANCE: dict[str, str] = {
    "turn_budget_exhausted": TURN_BUDGET_EXHAUSTED_GUIDANCE,
}


class _ErrorReportDbResult(NamedTuple):
    """Result of the sync DB half of :meth:`ErrorReportingService._send_error_report`.

    Carries the values the async caller needs after the ``WriteGuardSession``
    block has run on a worker thread (via ``asyncio.to_thread``):

    * ``skip`` — when True, the child instance row was not found in the DB.
      The caller should return early without firing the post-commit side
      effects (CompletionRegistry / SSE / lifecycle event / enqueue).
    * ``child_instance_id`` / ``child_agent_id`` — captured from the child
      instance row before the session closes (the instance is detached
      after commit). Used by the caller for the child-error SSE.
    * ``cascade_status`` — ``"completed"`` or ``"waiting_children"`` when
      the CM-disabled inline cascade ran and committed a parent status
      transition; ``None`` when no cascade happened (CM-active path, or
      the parent still has pending children, or parent is already
      terminal). The caller uses this to fire the appropriate
      post-commit SSE + lifecycle event on the parent.
    * ``cascade_parent_id`` / ``cascade_parent_agent_id`` /
      ``cascade_parent_parent_id`` — the parent instance IDs captured
      before the cascade commit. Only meaningful when ``cascade_status``
      is not ``None``.
    """

    skip: bool
    child_instance_id: str | None
    child_agent_id: str | None
    cascade_status: str | None
    cascade_parent_id: str | None
    cascade_parent_agent_id: str | None
    cascade_parent_parent_id: str | None


class ErrorReportingService:
    """Service for handling and reporting errors to parent instances.
    
    Called when a child instance encounters an unrecoverable error:
    - Max retries exceeded
    - Stale task recovery failure
    - Cancellation (shutdown, user request)
    - Circuit breaker opened (via CircuitOpenError)
    - Unhandled exception
    
    This service:
    - Checks for duplicate error reports (idempotency)
    - Fetches metadata outside transaction
    - Performs atomic DB update: child status, message status, parent counter/cache,
      hierarchy deletion, and parent cascade
    - Enqueues error report message to parent
    - Broadcasts child_failed SSE event
    """

    def __init__(
        self,
        manager: "InstanceManager",
        events_service: "EventPublisherService | None" = None,
    ):
        """Initialize the error reporting service.
        
        Args:
            manager: The InstanceManager facade.
            events_service: Optional event publisher service for lifecycle events.
        """
        self._manager = manager
        self._events_service = events_service

    def _terminalize_root_on_failure(
        self, instance_id: str, target_status: str
    ) -> None:
        """Instance half ONLY for a ROOT task failure (R9 i).

        Conditional ``UPDATE instances SET status=:target, updated_at=:now
        WHERE instance_id=:id AND status NOT IN (terminal set)``. Rowcount 0
        => ONE INFO "already terminal" and return. NO parent enqueue, NO
        parent counter/cache, NO hierarchy deletion, NO parent report, NO
        second lifecycle event.
        """
        from sqlalchemy import update as sql_update
        from sqlmodel import Session as _Session, col
        from ..repositories.instance.repository import TERMINAL_INSTANCE_STATUSES
        terminal = list(TERMINAL_INSTANCE_STATUSES)

        stmt = (
            sql_update(Instance)
            .where(Instance.instance_id == instance_id)
            .where(col(Instance.status).not_in(terminal))
            .values(
                status=target_status,
                updated_at=datetime.now(timezone.utc).isoformat(),
            )
        )
        with WriteGuardSession(
            _Session(self._manager.engine), self._manager.write_guard
        ) as session:
            result = session.execute(stmt)
            session.commit()
            rowcount = getattr(result, "rowcount", 0) or 0
            if rowcount == 0:
                logger.info(
                    f"Instance {instance_id} already terminal; "
                    f"root failure terminalization skipped"
                )
            else:
                logger.info(
                    f"Instance {instance_id} terminalized to {target_status} "
                    f"on root task failure"
                )

    def _send_error_report_db_sync(
        self,
        instance_id: str,
        parent_id: str,
        message_id: str | None,
    ) -> _ErrorReportDbResult:
        """Sync DB half of :meth:`_send_error_report`.

        Opens a ``WriteGuardSession`` and performs ALL the DB operations
        that were previously inlined in the async caller:

          a) Set child instance status to ERROR + bookkeeping.
          b) Fail the associated message (if ``message_id`` is provided).
          c) Parent bookkeeping: ``last_activity_at``, ``version`` bump.
          d) Delete from ``instance_hierarchy``.
          e) Inline cascade (A9: hard error when bus is None): bus is
             the SOLE completion authority.
             or WAITING_CHILDREN, then commit.

        The bus terminal hook (``bus.emit_terminal``) is the SOLE
        completion emission — it is NOT a DB operation and therefore
        NOT in this helper. The async caller invokes it AFTER this
        helper returns.

        Post-commit async side effects (SSE ``status_change``,
        lifecycle event publish) are also NOT in this helper — they
        remain in the async caller so they can use ``await``. This
        method returns a :class:`_ErrorReportDbResult` that tells the
        caller which post-commit SSE/lifecycle event to fire (if any).

        Runs on a worker thread via ``asyncio.to_thread`` from
        :meth:`_send_error_report`. This keeps ``session.commit()`` off
        the event loop so SQLite WAL write contention cannot deadlock
        the daemon (see the deadlock analysis in the experience docs).

        Idempotency: if the child instance row is missing, returns
        ``skip=True`` and the caller short-circuits without firing
        the post-commit side effects.

        Args:
            instance_id: The child instance ID that has failed.
            parent_id: The parent instance ID (already resolved by the
                caller from a pre-session read; passed in so the helper
                doesn't re-read the instance row just to find the
                parent).
            message_id: Optional message ID that triggered the error.

        Returns:
            :class:`_ErrorReportDbResult` carrying ``skip=True`` when
            the child row is missing, or ``skip=False`` with the
            captured child IDs and (if the inline cascade ran) the
            parent status transition info.
        """
        from sqlalchemy import func, select

        with WriteGuardSession(
            Session(self._manager.engine), self._manager.write_guard
        ) as session:
            # a) Get child instance
            instance = session.get(Instance, instance_id)
            if not instance:
                return _ErrorReportDbResult(
                    skip=True,
                    child_instance_id=None,
                    child_agent_id=None,
                    cascade_status=None,
                    cascade_parent_id=None,
                    cascade_parent_agent_id=None,
                    cascade_parent_parent_id=None,
                )

            # Capture child agent_id before session closes
            child_agent_id = instance.agent_id

            # b) Set child instance status to ERROR
            instance.status = InstanceStatus.ERROR.value
            instance.updated_at = datetime.now(timezone.utc).isoformat()

            # Capture instance_id before session closes
            error_instance_id = instance.instance_id

            # c) Fail associated message if provided
            if message_id:
                message = session.get(MessageQueue, message_id)
                if message:
                    message.status = MessageStatus.FAILED.value
                    # Naive-UTC digits (DC-A fix) — naive column bind.
                    message.completed_at = now_utc_naive()

            # d) Capture child instance_id; the completion cascade below
            # uses ``bus.count_pending_for_target_sync`` as the SOLE
            # completion authority (A9: hard error when bus is None).
            parent = session.get(Instance, parent_id)
            if parent:

                # NOTE: The bus terminal hook (``await
                # _emit_terminal_via_bus``) used to live here but has
                # been moved out of this sync helper to the async
                # caller. It is an async bus operation that runs on
                # the asyncio event loop — it cannot be called from a
                # worker thread. The hook is safe to run AFTER this
                # helper returns because the bus DB state read here
                # (``count_pending_for_target_sync``) is the only
                # authoritative completion source: the post-commit
                # emission + re-trigger in the async caller is what
                # actually fires the bus terminal event and finalizes
                # the parent job.

                session.expire(parent)
                parent = session.get(Instance, parent_id)
                # Naive-UTC digits (DC-A fix): last_activity_at is a
                # tz-naive column on PostgreSQL.
                parent.last_activity_at = now_utc_naive()
                parent.version = (parent.version or 1) + 1

                # NOTE: parent.children cache column was dropped in Phase 4.

                # f) Delete from instance_hierarchy
                session.execute(
                    text("DELETE FROM instance_hierarchy WHERE child_id = :child_id"),
                    {"child_id": instance_id},
                )

                # g) Cascade: check if parent can complete after all children done/error.
                # A9: bus is the SOLE completion authority; bus=None is hard error.
                from .dependency_bus import get_dependency_bus
                bus = get_dependency_bus()
                if bus is not None:
                    # Bus is wired — it is the SOLE completion authority.
                    all_children_done = (
                        bus.count_pending_for_target_sync(
                            parent.instance_id
                        )
                        == 0
                    )
                else:
                    raise RuntimeError(
                        "DependencyBus is None — invalid state. "
                        "The bus must be initialized (see ADR-011)."
                    )
                if (
                    all_children_done
                    and parent.status != InstanceStatus.COMPLETED.value
                    and parent.status != InstanceStatus.ERROR.value
                ):
                    # Cascade Unification: when the bus is wired, the
                    # inline cascade + SELECT COUNT(*) fallback + inline
                    # status transition are all SKIPPED. The
                    # DependencyBus (the SOLE completion authority)
                    # transitions PENDING → FIRED watchers via
                    # ``emit_terminal(status="error")`` from the
                    # async caller in ``_send_error_report``; the bus
                    # stamps ``_parent_errored`` so the next
                    # ``_process_event`` lifecycle event on the
                    # parent's report Task applies the error
                    # override when ``_finalize_job`` runs. No DB
                    # query, no TOCTOU window (Race #3 eliminated).
                    #
                    # ``bus`` is already in scope from the
                    # ``get_dependency_bus()`` call at the top of
                    # this `if` block (Phase 5 dedup). The
                    # ``all_children_done`` check above guarantees
                    # the bus will succeed when its emit fires from
                    # the async caller.
                    if bus is not None:
                        # Bus is wired — bus callback owns completion.
                        logger.info(
                            f"Bus-active: skipping inline cascade for parent "
                            f"{parent.instance_id[:8]}... (error path) — "
                            f"bus callback owns completion"
                        )
                    else:
                        # (dead-code fallback — bus-active path bypasses)
                        # Phase 2 hardening: ``parent_pending`` uses the
                        # shared positive-polarity predicate so terminal
                        # backing work does not block parent completion.
                        # The reachable production site is
                        # ``child_reports.py:1459``; this is future-proofing
                        # for any code path that bypasses the bus.
                        from ..repositories.message_queue.predicates import (
                            message_queue_counts_as_pending,
                        )
                        _fallback_candidates_3 = session.exec(
                            select(MessageQueue)
                            .where(MessageQueue.instance_id == parent.instance_id)
                            .where(
                                MessageQueue.status.in_(
                                    [
                                        MessageStatus.READY.value,
                                        MessageStatus.PROCESSING.value,
                                        MessageStatus.RETRYING.value,
                                    ]
                                )
                            )
                        ).scalars().all()
                        parent_pending = sum(
                            1
                            for _r in _fallback_candidates_3
                            if message_queue_counts_as_pending(_r, self._manager.engine)
                        )
                        del _fallback_candidates_3

                        if parent_pending == 0:
                            # No pending messages, parent is truly complete
                            parent.status = InstanceStatus.COMPLETED.value
                            parent.updated_at = datetime.now(
                                timezone.utc
                            ).isoformat()
                            logger.info(
                                f"Parent {parent.instance_id[:8]}... completed after child error"
                            )

                            # ── W2 dead-site symmetry attach (council, 2026-08-30) ──
                            # NOTE: dead-site attach — this branch is the bus=None
                            # fallback (see the ``if bus is not None`` /
                            # ``else: raise RuntimeError("DependencyBus is None …")``
                            # pair at :241-253). Bus=None raises A8 (RuntimeError)
                            # before control reaches here, so this log line NEVER
                            # fires in production. Same A8 pattern as the inline
                            # twin at ``child_reports.py:~3390``. Symmetry
                            # coverage ONLY — if this branch ever becomes live
                            # (a future bus-bypass code path), the log position
                            # already matches the active ``child_reports.root_completion``
                            # site so soak analysis stays comparable. LOG ONLY
                            # (no enforcement, no return value usage).
                            log_declared_waiting_violations(
                                session,
                                parent.instance_id,
                                context_tag=(
                                    "error_reporting.parent_completion_bus_none_fallback"
                                ),
                            )

                            # Capture parent_id and agent_id for event publishing (outside transaction)
                            completed_parent_id = parent.instance_id
                            completed_parent_agent_id = parent.agent_id
                            completed_parent_parent_id = parent.parent_id

                            session.commit()

                            # Return cascade info so the async caller can
                            # fire the post-commit SSE + lifecycle event
                            # AFTER ``await asyncio.to_thread`` returns.
                            return _ErrorReportDbResult(
                                skip=False,
                                child_instance_id=error_instance_id,
                                child_agent_id=child_agent_id,
                                cascade_status="completed",
                                cascade_parent_id=completed_parent_id,
                                cascade_parent_agent_id=completed_parent_agent_id,
                                cascade_parent_parent_id=completed_parent_parent_id,
                            )
                        else:
                            # Has pending messages - transition to WAITING_CHILDREN
                            # Parent should wait for its message processing to complete
                            parent.status = InstanceStatus.WAITING_CHILDREN.value
                            parent.updated_at = datetime.now(
                                timezone.utc
                            ).isoformat()
                            session.commit()  # Commit the WAITING_CHILDREN status change
                            logger.info(
                                f"Parent {parent.instance_id[:8]}... all children done but has {parent_pending} "
                                f"pending messages, status=WAITING_CHILDREN after child error"
                            )
                            # Return cascade info so the async caller can
                            # fire the post-commit SSE AFTER the helper.
                            return _ErrorReportDbResult(
                                skip=False,
                                child_instance_id=error_instance_id,
                                child_agent_id=child_agent_id,
                                cascade_status="waiting_children",
                                cascade_parent_id=parent.instance_id,
                                cascade_parent_agent_id=parent.agent_id,
                                cascade_parent_parent_id=parent.parent_id,
                            )

        # Session exited (no active bus completion path, or cascade
        # didn't trigger). Return the captured child IDs so the async
        # caller can fire the post-commit CompletionRegistry / child-error
        # SSE. No cascade_status set — the next caller's processing owns
        # any parent-side transition.
        return _ErrorReportDbResult(
            skip=False,
            child_instance_id=error_instance_id,
            child_agent_id=child_agent_id,
            cascade_status=None,
            cascade_parent_id=None,
            cascade_parent_agent_id=None,
            cascade_parent_parent_id=None,
        )

    @property
    def _config(self) -> "Config":
        """Access config through manager for test mockability."""
        return self._manager.config

    @property
    def _instance_repository(self) -> "SQLModelInstanceRepository":
        """Access instance repository through manager for test mockability."""
        return self._manager._instance_repository

    @property
    def _queue_repository(self) -> "MessageQueueRepository":
        """Access queue repository through manager for test mockability."""
        return self._manager._queue_repository

    async def _send_error_report(
        self,
        instance_id: str,
        error: str,
        error_type: str = "execution_error",
        message_id: str | None = None,
        root_failure_status: str | None = InstanceStatus.ERROR.value,
    ) -> None:
        """Send error report to parent instance when child fails permanently.
        
        Args:
            instance_id: The child instance ID that has failed.
            error: The error message describing what went wrong.
            error_type: Category of error (e.g., "max_retries", "timeout", "circuit_breaker").
            message_id: Optional message ID that triggered the error.
        """
        from ..repositories.instance.repository import get_agent_name
        
        try:
            # Step 1: Dedup check - prevent duplicate error reports
            # First try message_id-based dedup (most precise)
            dedup_key = f"internal_error_report:{instance_id}"
            dedup_source_filter = message_id  # Use None if no message_id

            if message_id:
                meta_check = await asyncio.to_thread(self._instance_repository.get, instance_id)
                if meta_check and meta_check.parent_id:
                    # Check for existing error report in parent's queue
                    existing = await asyncio.to_thread(
                        self._queue_repository.list,
                        instance_id=meta_check.parent_id,
                        status="ready",
                        limit=10
                    )
                    for existing_msg in existing:
                        if existing_msg.source == dedup_key:
                            logger.debug(f"Error report already queued for instance {instance_id[:8]}..., skipping duplicate")
                            return
            else:
                # Fallback: dedup by instance_id + error_type when no message_id
                # This prevents duplicate reports when the same instance fails multiple times
                # without an associated message
                meta_check = await asyncio.to_thread(self._instance_repository.get, instance_id)
                if meta_check and meta_check.parent_id:
                    existing = await asyncio.to_thread(
                        self._queue_repository.list,
                        instance_id=meta_check.parent_id,
                        status="ready",
                        limit=10
                    )
                    for existing_msg in existing:
                        # Match: same instance + same error_type
                        msg_metadata = existing_msg.message_metadata or {}
                        if (existing_msg.source == dedup_key and
                                msg_metadata.get("error_type") == error_type):
                            logger.debug(
                                f"Error report already queued for instance {instance_id[:8]}... "
                                f"(type={error_type}), skipping duplicate"
                            )
                            return
            
            # Step 2: Fetch metadata outside transaction
            meta = await asyncio.to_thread(self._instance_repository.get, instance_id)
            if not meta:
                logger.warning(f"Cannot send error report: instance {instance_id} not found")
                return
            
            parent_id = meta.parent_id
            if not parent_id:
                if root_failure_status:
                    await asyncio.to_thread(
                        self._terminalize_root_on_failure,
                        instance_id,
                        root_failure_status,
                    )
                logger.debug(f"Instance {instance_id} has no parent, skipping error report")
                return
            
            agent_name = meta.agent_name or get_agent_name(meta.agent_dir)
            
            logger.info(f"Instance {instance_id[:8]}... failed, sending error report to parent {parent_id[:8]}...")
            
            # Compute these before transaction to avoid issues if computation fails
            truncated_error = error[:2000] if len(error) > 2000 else error
            severity = "critical" if error_type in CRITICAL_ERROR_TYPES else "warning"
            
            # Step 3: Atomic DB transaction — runs on a worker thread via
            # ``asyncio.to_thread`` so the sync ``session.commit()`` cannot
            # block the event loop. SQLite WAL + 30s busy_timeout would
            # otherwise wedge the loop completely on write contention
            # (the documented deadlock chain). The helper returns a
            # ``_ErrorReportDbResult`` carrying everything the async caller
            # needs to fire the post-commit side effects.
            db_result = await asyncio.to_thread(
                self._send_error_report_db_sync,
                instance_id,
                parent_id,
                message_id,
            )
            if db_result.skip:
                # Child instance row missing — return without firing
                # any post-commit side effects (CompletionRegistry / SSE
                # / lifecycle event / enqueue). The helper already
                # logged at debug-equivalent; nothing to do here.
                return

            # CM hook — runs on the event loop AFTER the sync helper
            # returns. This is an in-memory CM notification (acquires the
            # CM's per-parent ``asyncio.Lock``; N3 constraint: must run
            # on the main event loop) and is therefore NOT in the sync
            # helper. Safe to run after the helper because:
            #   - The bus owns terminal completion (the inline cascade
            #     inside the helper is SKIPPED when the bus is active),
            #     so ordering the hook before or after the cascade check
            #     does not change the outcome.
            #   - The bus terminal emission is fired from the async
            #     caller via ``_emit_terminal_via_bus`` (not from this
            #     worker thread — async operations cannot run there).
            #
            # Skip the hook when message_id is missing/empty:
            # the bus keys watchers on the child task id and
            # cannot fire watchers with a None/empty message_id
            # (no entry to resolve against). Calling with
            # message_id="" would silently no-op and the pending
            # entry would stay forever.
            #
            # DependencyBus (SOLE completion authority): the bus
            # emission is keyed on the child task id, with
            # ``status="error"`` and the error message forwarded as
            # the Outcome's ``error`` field. The bus is a pure state
            # machine — it does NOT deliver messages to the LLM. The
            # re-trigger of ``_finalize_job`` is the actual
            # finalization path (see ``_emit_terminal_via_bus``
            # docstring).
            if message_id:
                # DependencyBus path — the SOLE completion authority.
                _child_task_err = None
                _task_repo_err = getattr(self._manager, "_task_repo", None)
                if _task_repo_err is not None:
                    _child_task_err = await asyncio.to_thread(
                        _task_repo_err.get_by_message, message_id
                    )
                # Import here to avoid module-level cycle with
                # dependency_bus importing from this module transitively.
                from .dependency_bus import (
                    Outcome,
                    get_dependency_bus,
                )
                _bus = get_dependency_bus()
                if _bus is None:
                    # Bus singleton missing is an invalid state. Log
                    # loudly so operators see the misconfiguration;
                    # there is no fallback path.
                    logger.warning(
                        "bus singleton is None — invalid state "
                        "(bus must be initialized); no fallback "
                        "available for child error finalization"
                    )
                else:
                    # Delegate the bus emission + FollowUp enqueue
                    # + re-trigger loop to
                    # ``child_reports._emit_terminal_via_bus`` so the
                    # finalize re-trigger fires uniformly for BOTH
                    # completion and error paths. Previously this
                    # code called ``_bus.emit_terminal`` directly
                    # and enqueued FollowUps, but never invoked
                    # ``_retrigger_parent_finalize`` — meaning a
                    # child error could leave the parent stuck in
                    # PROCESSING forever (the inverse-regression
                    # bug the re-trigger was added to prevent on
                    # the completion path). See
                    # ``child_reports._emit_terminal_via_bus``
                    # docstring for the full rationale and the
                    # ``_retriggered`` set guard that prevents
                    # redundant observer work.
                    _child_reports_svc = getattr(
                        self._manager, "_child_reports_service", None
                    )
                    if _child_reports_svc is not None:
                        try:
                            await _child_reports_svc._emit_terminal_via_bus(
                                task_id=getattr(_child_task_err, "id", None),
                                status="error",
                                error=error,
                                summary=f"child errored: {error_type}",
                            )
                        except Exception as hook_err:
                            logger.warning(
                                f"bus hook: _emit_terminal_via_bus "
                                f"(error) failed "
                                f"(parent={parent_id[:8]}..., "
                                f"child={instance_id[:8]}...): {hook_err}"
                            )
                        # C1 (Batch C, 2026-09-11): corrective
                        # (parent, child) instance-pair emit on the
                        # ERROR lane — mirrors the
                        # ``regular_child_completed`` /
                        # ``child_still_running_defer`` corrective
                        # emit in ``child_reports.py:_dispatch_post_commit_side_effects``
                        # (~line 3711 / 3933). The task-keyed emit
                        # above matches watchers on the
                        # CURRENT-task id (single-turn child case)
                        # — correct for a child whose terminal
                        # graph turn lands on the same task that
                        # registered the parent's watcher. For a
                        # multi-turn child (Wanderer-class — the
                        # watcher was registered on the FIRST
                        # ``process_message`` task but the child
                        # reaches its terminal turn on a LATER
                        # ``PROCESS_REPORT`` task), the task-keyed
                        # emit is a no-op and the parent's
                        # PENDING watcher is stranded. The
                        # instance-pair emit fires watchers by
                        # ``(target_instance_id, metadata.child_id)``
                        # — closing that gap. Exactly-once is
                        # preserved by ``transition_state``'s
                        # guarded UPDATE (single-turn case: the
                        # task-keyed emit already fired the
                        # watcher → ``rowcount == 0`` here, no-op).
                        # No new env flag (HARD POLICY: bugfixes
                        # are NOT user-togglable).
                        try:
                            await _child_reports_svc._emit_terminal_for_child_instance_via_bus(
                                parent_instance_id=parent_id,
                                child_instance_id=instance_id,
                                status="error",
                                error=error,
                                summary=(
                                    f"child errored (corrective multi-turn "
                                    f"emit; parent watcher release): "
                                    f"{error_type}"
                                ),
                            )
                        except Exception as hook_err:
                            logger.warning(
                                f"bus hook: "
                                f"_emit_terminal_for_child_instance_via_bus "
                                f"(error) failed "
                                f"(parent={parent_id[:8]}..., "
                                f"child={instance_id[:8]}...): {hook_err}"
                            )
                        # ─── S1 (wake-path-carrier-fix): the target-
                        # agnostic child-keyed fire, on the ERROR lane.
                        # The two emits above are keyed on the child's
                        # FINAL task and on the (structural parent,
                        # child) PAIR — a watcher armed by a NUDGER
                        # (or any waiter that is not the child's
                        # structural parent) is matched by NEITHER, so
                        # it stayed PENDING forever and the mission
                        # HOLD guards (`report_delivery_recovery`)
                        # blocked every commission abandonment —
                        # strictly worse than the completion wedge.
                        # This supplementary fire is exactly-once by
                        # the bus's guarded ``transition_state``
                        # UPDATE (rowcount == 0 when the pair emit
                        # above already fired the row), and its
                        # delivery is per-row filtered by
                        # ``DELIVER(w)`` inside the helper.
                        # Cross-module call into ChildReportsService._fire_terminal_child_and_deliver
                        # (S1 fire + delivery); kept as a private seam by design.
                        try:
                            await _child_reports_svc._fire_terminal_child_and_deliver(
                                instance_id,
                                "error",
                            )
                        except Exception as s1_err:
                            logger.warning(
                                f"bus hook (error): S1 "
                                f"_fire_terminal_child_and_deliver failed "
                                f"(non-fatal; child={instance_id[:8]}...): "
                                f"{s1_err}"
                            )
                    else:
                        # Defensive fallback: ``child_reports``
                        # service is not wired (unit tests with a
                        # bare MagicMock manager, or partial init
                        # during early daemon startup). Replicate
                        # the bus emit so the FIRED transition
                        # happens on the bus DB, but DO NOT
                        # enqueue a FollowUp message — the bus
                        # path is internal plumbing, not a
                        # message source the LLM consumes. The
                        # re-trigger finalization is also lost in
                        # this branch (the helper lives on
                        # ``ChildReportsService``), so the parent
                        # may stay PROCESSING in this extremely
                        # rare fallback path. In production this
                        # branch should never trigger; the
                        # ``_child_reports_service`` attribute is
                        # set in
                        # ``InstanceManager.__init__`` before the
                        # error-reporting service is wired.
                        logger.warning(
                            f"bus hook (error): child_reports "
                            f"service not wired; falling back to "
                            f"direct _bus.emit_terminal (no "
                            f"FollowUp enqueue, no re-trigger — "
                            f"parent may be stuck in PROCESSING). "
                            f"parent={parent_id[:8]}..., "
                            f"child={instance_id[:8]}..."
                        )
                        try:
                            _outcome = Outcome(
                                status="error",
                                error=error,
                                summary=f"child errored: {error_type}",
                            )
                            _fired = await _bus.emit_terminal(
                                task_id=str(
                                    getattr(_child_task_err, "id", None) or ""
                                ),
                                outcome=_outcome,
                            )
                            # No FollowUp enqueue — the bus does
                            # not deliver messages. The FollowUp
                            # payload is logged for observability
                            # but discarded.
                            for _fu in _fired:
                                logger.debug(
                                    f"bus error: FIRED watcher "
                                    f"target={_fu.target_instance_id[:8]}..., "
                                    f"outcome=error (no FollowUp "
                                    f"enqueue — re-trigger lost in "
                                    f"this fallback path)",
                                    extra={"completion_delivery_path": "bus"},
                                )
                        except Exception as hook_err:
                            logger.warning(
                                f"bus hook: emit_terminal (error) failed "
                                f"(parent={parent_id[:8]}..., "
                                f"child={instance_id[:8]}...): {hook_err}"
                            )
                        # C1 (Batch C, 2026-09-11): corrective
                        # (parent, child) instance-pair emit on
                        # the ERROR lane's defensive fallback
                        # path. Mirrors the task-keyed emit
                        # above — same multi-turn child class
                        # (Wanderer). The bus's
                        # ``emit_terminal_for_child_instance``
                        # is the same primitive the happy path
                        # uses via
                        # ``_emit_terminal_for_child_instance_via_bus``;
                        # calling it directly here keeps the
                        # fallback path self-contained when the
                        # ``ChildReportsService`` is not wired
                        # (unit tests with a bare MagicMock
                        # manager, partial init). Exactly-once
                        # preserved by ``transition_state``'s
                        # guarded UPDATE — single-turn case is
                        # a no-op here.
                        #
                        # INDEPENDENT try/except: deliberately
                        # outside the task-keyed emit's try
                        # block so a task-keyed failure does NOT
                        # skip the corrective emit (the
                        # multi-turn child class is exactly the
                        # case where the task-keyed emit
                        # cannot help, so skipping the
                        # corrective when the task-keyed
                        # raises would re-introduce the silent
                        # park bug for any future bug that
                        # breaks the task-keyed emit).
                        try:
                            _fired_corrective = (
                                await _bus.emit_terminal_for_child_instance(
                                    parent_instance_id=parent_id,
                                    child_instance_id=instance_id,
                                    outcome=Outcome(
                                        status="error",
                                        error=error,
                                        summary=(
                                            f"child errored (corrective "
                                            f"multi-turn emit; parent "
                                            f"watcher release): {error_type}"
                                        ),
                                    ),
                                )
                            )
                            for _fu in _fired_corrective:
                                logger.debug(
                                    f"bus error (corrective fallback): "
                                    f"FIRED watcher "
                                    f"target={_fu.target_instance_id[:8]}..., "
                                    f"outcome=error",
                                    extra={
                                        "completion_delivery_path": "bus"
                                    },
                                )
                        except Exception as hook_err:
                            logger.warning(
                                f"bus hook (error fallback): "
                                f"emit_terminal_for_child_instance "
                                f"failed "
                                f"(parent={parent_id[:8]}..., "
                                f"child={instance_id[:8]}...): {hook_err}"
                            )
            else:
                logger.debug(
                    f"bus hook: skipping resolve (error) for parent="
                    f"{parent_id[:8]}..., child={instance_id[:8]}... "
                    f"(no message_id — error reported without a tracked send)"
                )

            # Post-commit side effects for the inline cascade
            # (bus is None — invalid state, no completion fires). The
            # sync helper committed the parent status transition; we
            # now fire the corresponding SSE + lifecycle event on the
            # event loop.
            if db_result.cascade_status == "completed":
                # Emit status_change SSE event for parent completed
                if self._manager._live_hub:
                    try:
                        await self._manager._live_hub.stream_status_change(
                            db_result.cascade_parent_id,
                            "completed",
                            agent_id=db_result.cascade_parent_agent_id,
                        )
                    except Exception as e:
                        logger.warning(
                            f"Failed to emit status_change for completed parent: {e}"
                        )

                # FIX: Publish lifecycle event so JobFeedbackObserver completes the job
                if self._events_service:
                    await self._events_service._publish_instance_lifecycle_event(
                        instance_id=db_result.cascade_parent_id,
                        status="completed",
                        error=None,
                        parent_id=db_result.cascade_parent_parent_id,
                    )
            elif db_result.cascade_status == "waiting_children":
                # Emit status_change SSE event for parent waiting_children
                if self._manager._live_hub:
                    try:
                        await self._manager._live_hub.stream_status_change(
                            db_result.cascade_parent_id,
                            "waiting_children",
                            agent_id=db_result.cascade_parent_agent_id,
                        )
                    except Exception as e:
                        logger.warning(
                            f"Failed to emit status_change for waiting_children parent: {e}"
                        )
            
            # Signal CompletionRegistry for invoke_agent_and_wait() callers
            # After session commit — instance is in ERROR state in DB
            from .completion_registry import get_completion_registry
            get_completion_registry().complete(
                instance_id,
                result=f"Agent error: {truncated_error}",
                is_error=True,
            )
            
            # Emit status_change SSE event for child error
            if self._manager._live_hub:
                try:
                    await self._manager._live_hub.stream_status_change(
                        db_result.child_instance_id,
                        "error",
                        agent_id=db_result.child_agent_id,
                    )
                except Exception as e:
                    logger.warning(f"Failed to emit status_change for error instance: {e}")
            
            # Step 4: Enqueue error report message to parent.
            #
            # BUG FIX (2026-06-26, orphan-error-report bug): the previous
            # implementation called ``self._queue_repository.enqueue(...)``
            # directly, which only inserts into ``message_queue``. The
            # ``task`` row that the worker pool's ``claim_pending_task``
            # polls for was never created, so the error report sat in
            # ``message_queue.status='ready'`` forever with no worker ever
            # picking it up. The parent instance stayed in
            # ``waiting_children`` indefinitely even though all children
            # had completed.
            #
            # The fix routes through ``manager.enqueue_message`` which
            # goes through ``_prepare_enqueued_message`` (atomic
            # MessageQueue + Task insert in a single transaction) and
            # wakes the worker pool via ``notify_work()``. This mirrors
            # the working ``internal_report:`` path in
            # ``child_reports._create_completion_report`` and the
            # user-message path in ``instance_messaging.enqueue_message``.
            # Matches the system-message convention used by the
            # completion-report path.
            # Guidance block: the generic RECOVERY_GUIDANCE_HINT for every
            # type that has no type-specific override (i.e. every existing
            # type — their reports are byte-identical to before), and the
            # type-specific block for the types that DO have one. The
            # override REPLACES the generic ladder for that type on purpose:
            # the generic "revive AT MOST ONCE, then spawn a replacement"
            # advice is wrong for a step-budget cut (a revive re-enters the
            # same wall), so shipping both would contradict itself.
            guidance = TYPE_SPECIFIC_GUIDANCE.get(error_type, RECOVERY_GUIDANCE_HINT)

            error_report = (
                f"⚠️ {agent_name} encountered an error:\n\n"
                f"**Error Type:** {error_type}\n"
                f"**Severity:** {severity}\n"
                f"**Details:** {truncated_error}"
                f"\n\n{guidance}"
            )

            result = await self._manager.enqueue_message(
                instance_id=parent_id,
                message=error_report,
                source=f"internal_error_report:{instance_id}",
                priority=1,
                metadata={
                    "type": "error_report",
                    "child_instance_id": instance_id,
                    "error_type": error_type,
                    "error": truncated_error,
                    "original_message_id": message_id,
                    "severity": severity,
                    "recoverable": error_type in RECOVERABLE_ERROR_TYPES,
                },
            )
            report_message_id = result.message_id
            
            # Step 5: Broadcast child_failed SSE event with null guard
            if self._manager._live_hub:
                try:
                    await self._manager._live_hub.stream_lifecycle(
                        instance_id=parent_id,
                        event_type="child_failed",
                        data={
                            "type": "error_report",
                            "child_instance_id": instance_id,
                            "agent_name": agent_name,
                            "error_type": error_type,
                            "error": truncated_error,
                            "original_message_id": message_id,
                            "severity": severity,
                            "report_message_id": report_message_id,
                        }
                    )
                except Exception as e:
                    logger.warning(f"Failed to broadcast child_failed event: {e}")
            
            logger.info(f"Sent error report from {agent_name} ({instance_id[:8]}...) to parent ({parent_id[:8]}...)")
            
        except Exception as e:
            logger.error(
                f"Failed to send error report for instance {instance_id[:8]}...: {e}. "
                f"Original error was: {error_type}: {error[:200]}"
            )
