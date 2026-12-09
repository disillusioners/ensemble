"""Shared error handling for message processing failures.

Phase 0 of the CorrelationManager migration. The WorkerPool path
(``daemon/services/task_processor.py``) and the JobQueue path
(``daemon/services/message_job_handler.py``) historically diverged in
their error side-effects: the WorkerPool path wrote an error event to
the DB, published an instance lifecycle event with status="error", and
sent an error report to the parent instance; the JobQueue path only
called ``complete_job(FAILED)`` and dropped the other three side-effects
on the floor. That divergence left parents stuck in
WAITING_CHILDREN and dropped the per-error DB record needed by
downstream observability.

This module is the single source of truth for those side-effects. Both
paths call :func:`handle_message_processing_error` so a root instance
that fails during message processing produces the same external
state regardless of which dispatcher picked the job up.

Design notes:

- **Shared function, not inheritance.** ``ProcessMessageProcessor`` and
  ``MessageJobHandler`` are different classes with no meaningful
  common base for this concern; a free function is cleaner than
  refactoring both into a shared base.

- **Pure helpers first.** :func:`_truncate_error` and
  :func:`_classify_error_type` are pure (no I/O, no shared state) so
  they are safe to import from any context and trivially testable.

- **Idempotent best-effort.** Each side-effect is wrapped in its own
  try/except. If ``_send_error_report`` fails, we still want the
  lifecycle event to fire; if the lifecycle event publish fails, we
  still want the job to be marked FAILED. The error itself is what
  the caller cares about — best-effort reporting is layered on top.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from typing import TYPE_CHECKING, Any

from daemon.constants import MAX_ERROR_LEN, RETRY_BUDGET_EXHAUSTED_MARKER
from daemon.services.event_registry import record as _event_registry_record
from daemon._special_token_fingerprint import fingerprint_special_tokens

# ── LangGraph recursion-ceiling exhaustion ───────────────────────────────────
#
# ``GraphRecursionError`` is raised by LangGraph's Pregel loop when the graph
# exhausts ``recursion_limit`` (the agent's step budget for one turn) without
# hitting a stop condition. It subclasses ``RecursionError`` -> ``RuntimeError``,
# so WITHOUT the branch in :func:`_classify_error_type` it lands on the generic
# ``runtime_error`` lane and the parent is told "something went wrong" instead
# of "this turn hit the step ceiling" — the parent then revives the child into
# the SAME wall.
#
# IMPORT DEFENSIVENESS: the import is guarded so that ANY failure while
# importing the class — a LangGraph version bump that RELOCATES it, a broken
# install, or a non-ImportError raised during the import — can never break
# THIS module's import (every error path in the daemon imports it). The guard
# catches ``Exception`` (not just ``ImportError``) on purpose: a broken
# langgraph install must degrade this module, never break it.
#
# A RENAME is NOT covered by either detector: the isinstance check compares
# against the imported symbol and the fallback matches the literal class name
# ``GraphRecursionError``. A renamed class (e.g. ``RecursionCeilingError``)
# falls through to the generic ``runtime_error`` lane — only a RELOCATION is
# tolerated by the name+module matcher in :func:`_is_graph_recursion_error`.
logger = logging.getLogger(__name__)

try:  # pragma: no cover - the direct import path is environment-dependent
    from langgraph.errors import GraphRecursionError as _GraphRecursionError
except Exception as _langgraph_import_err:  # pragma: no cover - missing/broken
    # Degraded value: ``None`` keeps the name+module matcher in charge.
    _GraphRecursionError = None
    logger.warning(
        "message_processing_errors: could not import "
        "langgraph.errors.GraphRecursionError (%s) — falling back to the "
        "name+module matcher",
        type(_langgraph_import_err).__name__,
    )

if TYPE_CHECKING:
    pass


def _truncate_error(error: str, max_len: int = MAX_ERROR_LEN) -> str:
    """Truncate error message, stripping HTML if present.

    Args:
        error: The raw error string (may contain HTML).
        max_len: Maximum length of the returned string. ``"..."`` is
            appended when truncation occurs.

    Returns:
        The cleaned, length-bounded error string.
    """
    # Pre-pass: replace any cl100k special-token literal with a transport-safe
    # fingerprint BEFORE the HTML strip (which would otherwise delete it).
    error = fingerprint_special_tokens(error)
    if "<" in error and ">" in error:
        error = error.replace("<", " <").replace(">", "> ")
        error = re.sub(r"<[^>]+>", "", error)
        error = " ".join(error.split())
    if len(error) > max_len:
        return error[:max_len] + "..."
    return error


def _is_graph_recursion_error(e: Exception) -> bool:
    """Return True when ``e`` is a LangGraph recursion-ceiling exhaustion.

    Two independent detectors, so a LangGraph version bump that RELOCATES the
    class cannot silently downgrade the terminal back to the generic
    ``runtime_error`` lane:

    1. ``isinstance`` against the imported class (fast, exact).
    2. A class-name + module-name match (the fallback used when the direct
       import is unavailable). The module check keeps the matcher narrow: only
       a class named ``GraphRecursionError`` living under ``langgraph.*``
       qualifies.

    BOUNDARY — a RENAME defeats BOTH detectors: the isinstance check compares
    against the imported symbol, and the fallback matches the literal class
    name ``GraphRecursionError``. A class renamed to e.g.
    ``RecursionCeilingError`` falls through to the generic ``runtime_error``
    lane. Only a RELOCATION is tolerated by the fallback.

    BOUNDARY — a class whose ``__module__`` is SPOOFED to a ``langgraph.*``
    path matches BY DESIGN: the fallback is a name+module string match, so any
    class that claims to live under ``langgraph.errors`` and carries the name
    ``GraphRecursionError`` is treated as a recursion-ceiling exhaustion. The
    trade-off is deliberate — a false positive routes the parent to the
    budget-cut guidance (a terminus, not a fault), while a false negative
    lets the parent retry into the same wall.

    Args:
        e: The exception to test.

    Returns:
        True if ``e`` is a graph recursion-ceiling exhaustion.
    """
    if _GraphRecursionError is not None:
        try:
            if isinstance(e, _GraphRecursionError):
                return True
        except TypeError:  # pragma: no cover - defensive: non-class symbol
            pass
    exc_type = type(e)
    # ``__module__`` is not guaranteed to be a string: a class built with
    # ``type("X", (RuntimeError,), {"__module__": None})`` carries None. An
    # unconditional ``.split(".")`` would raise AttributeError INSIDE this
    # matcher, and the matcher is called from ``_classify_error_type`` —
    # which runs BEFORE the first ``try:`` of the error handler, so the
    # AttributeError would escape the handler and the parent report would
    # never be sent. A defensive helper that crashes and suppresses the
    # report is worse than no helper.
    module = exc_type.__module__ or ""
    return (
        exc_type.__name__ == "GraphRecursionError"
        and module.split(".")[0] == "langgraph"
    )


def _classify_error_type(e: Exception) -> str:
    """Classify an exception into an error_type string for ``_send_error_report``.

    Pure function: no I/O, no shared state, no side-effects. Safe to
    import from any context and trivially testable.

    Args:
        e: The exception to classify.

    Returns:
        Error type string (e.g., ``"payload_too_large"``,
        ``"timeout_exhausted"``, ``"turn_budget_exhausted"``). The default is
        ``"execution_error"`` for any unrecognised exception.
    """
    import openai
    import httpx

    exc_type = type(e)
    exc_name = exc_type.__name__

    # API status errors (includes 413, 401, 403, 404, 400, etc.)
    if isinstance(e, openai.APIStatusError):
        status = getattr(e, 'status_code', None)
        if status == 413:
            return "payload_too_large"
        if status == 401:
            return "authentication_error"
        if status == 403:
            return "forbidden"
        if status == 404:
            return "endpoint_not_found"
        if status == 400:
            return "bad_request"
        if status == 429:
            return "rate_limit"
        if status and 500 <= status < 600:
            return "server_error"
        return f"api_error_{status}" if status else "api_error"

    # Timeout errors
    if isinstance(e, (openai.APITimeoutError, httpx.TimeoutException, TimeoutError)):
        return "timeout_exhausted"

    # Context length errors
    if exc_name == "ContextLengthExceededError":
        return "context_length_exceeded"

    # Circuit breaker errors
    if exc_name == "CircuitOpenError":
        return "circuit_breaker_open"

    # Connection errors
    if isinstance(e, (openai.APIConnectionError, ConnectionResetError, BrokenPipeError, ConnectionAbortedError)):
        return "connection_error"

    # Bad request (non-context)
    if isinstance(e, openai.BadRequestError):
        return "bad_request"

    # Validation errors
    # Note: ``EmptyLLMResponseError`` is a subclass of ``LLMResponseValidationError``
    # (defined in ``daemon/response_validation.py``); the name-match machinery
    # only fires when the literal class name appears, so the subclass must be
    # listed explicitly to route to ``validation_error``.
    if exc_name in (
        "LLMResponseValidationError",
        "APIResponseValidationError",
        "EmptyLLMResponseError",
    ):
        # Exhaustion promotion (monitoring-followups): the agent_node
        # loud-ERROR handler (daemon/graph.py) stamps validation-family
        # exceptions with ``RETRY_BUDGET_EXHAUSTED_MARKER`` — for this
        # family, reaching that handler means the full retry budget
        # (transient attempts + HA failover) is burned. A stamped
        # exception is the retries-burned EXHAUSTION terminal and mints
        # its own lane so ``CRITICAL_ERROR_TYPES`` (error_reporting.py)
        # severity-maps it critical. Unstamped validation errors keep
        # the legacy ``validation_error`` lane (severity warning)
        # unchanged — a directly-constructed or non-graph-path
        # validation error never becomes critical noise.
        if getattr(e, RETRY_BUDGET_EXHAUSTED_MARKER, False):
            return "validation_error_exhausted"
        return "validation_error"

    # Transient API errors (shouldn't reach here, but just in case)
    if exc_name == "TransientAPIError":
        return "transient_error"

    # Non-status transient channels (bare APIError pattern-match,
    # 200-body ValueError, stream shape — plan work unit 6,
    # docs/plans/transient-channel-retry-widening.md). Same type the
    # TransientAPIError path produces so parents see
    # transient_error/warning after L1 exhaustion instead of
    # invalid_data/execution_error.
    if exc_name == "TransientLLMError":
        return "transient_error"

    # Infrastructure / processing errors (Category C from error catalog)
    if isinstance(e, KeyError):
        return "instance_not_found"
    if isinstance(e, ValueError):
        return "invalid_data"

    # Graph recursion-ceiling exhaustion (the agent's step budget for ONE turn
    # ran out). MUST be checked BEFORE the generic ``RuntimeError`` branch
    # below: ``GraphRecursionError`` subclasses ``RuntimeError``, so without
    # this branch it would be classified as the opaque ``runtime_error`` and
    # the parent would be told "something went wrong" instead of "the turn hit
    # the step ceiling". The distinct type is what lets the parent's report
    # carry type-appropriate recovery guidance (a budget cut is a deliberate
    # terminus, NOT a fault to retry into the same wall).
    if _is_graph_recursion_error(e):
        return "turn_budget_exhausted"

    if isinstance(e, RuntimeError):
        return "runtime_error"

    # Default
    return "execution_error"


def log_task_failure_ids(
    *,
    instance_id: Any,
    task_id: Any,
    work_id: Any,
    message_id: Any,
    error_type: str,
    exc_class: str,
    error_text: str,
) -> None:
    """Log ONE full-id, text-free ERROR line for a task failure (R9 ii).

    Carries the FULL ids (no ``[:8]`` truncation) and an
    ``error_sha256`` prefix of the error text — NEVER the text itself,
    so exception messages (which may embed user content) never reach a
    log.

    Args:
        instance_id: The failing instance id.
        task_id: The task primary key (or its string form).
        work_id: The task's ``work_id`` UUID (or ``None``).
        message_id: The triggering message id (or ``None``).
        error_type: Classified error type.
        exc_class: Exception class name.
        error_text: The raw error text (used only for the sha256 prefix).
    """
    try:
        sha = hashlib.sha256(str(error_text).encode()).hexdigest()[:12]
    except Exception:
        sha = ""
    try:
        logger.error(
            f"task_failed_ids: instance_id={instance_id} task_id={task_id} "
            f"work_id={work_id} message_id={message_id} "
            f"error_type={error_type} exc_class={exc_class} "
            f"error_sha256={sha}"
        )
    except Exception:
        pass


async def handle_message_processing_error(
    instance_manager: Any,
    instance_id: str,
    error: Exception,
    message_id: str | None = None,
    job_id: str | None = None,
    task_id: str | None = None,
    work_id: str | None = None,
) -> None:
    """Unified error handling for message processing failures.

    Both WorkerPool (``ProcessMessageProcessor.process``) and JobQueue
    (``MessageJobHandler.handle``) call this so a root instance that
    fails during message processing produces the same external state
    regardless of which dispatcher picked the job up.

    Performs, in order, the same three side-effects the WorkerPool
    path already had:

    1. **Error event in DB.** Persisted via the EventBus
       (``create_error_event``) or, as a fallback, the EventRepository
       directly. This is what downstream observability keys off of.
    2. **Lifecycle event publish.** ``status="error"`` event routed
       through ``InstanceManager._publish_instance_lifecycle_event``,
       which fans out to the EventBus and wakes
       ``JobFeedbackObserver`` to fire ``notify_watchers`` for any
       linked job. The parent_id is resolved from the instance
       repository so observers can identify the parent.
    3. **Error report to parent.** ``_send_error_report`` performs the
       atomic DB update (child → ERROR, parent counter decrement,
       hierarchy cleanup) and enqueues an ``internal_error_report:``
       message to the parent's queue, which is what actually
       unblocks a parent stuck in ``WAITING_CHILDREN``.

    If ``job_id`` is provided (JobQueue path), the job is also marked
    ``FAILED`` via ``JobQueueService.complete_job``. The WorkerPool
    path completes its own tasks via ``TaskRepository.complete_task``
    and does NOT call this with ``job_id`` set.

    Each side-effect is best-effort: a failure in one is logged and
    does not prevent the others from running. The original exception
    (``error``) is the caller's concern; this helper does not raise.

    Args:
        instance_manager: The ``InstanceManager`` facade. Must expose
            ``_event_bus``, ``_events_service``, ``_instance_repository``,
            ``_publish_instance_lifecycle_event``, and
            ``_send_error_report``. Optionally ``_job_queue_service``
            when ``job_id`` is provided.
        instance_id: The instance that failed during message
            processing.
        error: The exception that was raised.
        message_id: Optional message ID that triggered the error. Used
            by ``_send_error_report`` for dedup and metadata.
        job_id: JobQueue path identifier. If provided, the job is
            marked FAILED via ``JobQueueService.complete_job``.
        task_id: WorkerPool path identifier. Currently included for
            symmetry/logging only — task completion is handled by the
            WorkerPool itself, not here.
    """
    error_msg = _truncate_error(str(error))
    error_type = _classify_error_type(error)
    error_data: dict[str, Any] = {
        "error": error_msg,
        "error_type": error_type,
    }
    if message_id:
        error_data["message_id"] = message_id
    if job_id:
        error_data["job_id"] = job_id
    if task_id:
        error_data["task_id"] = task_id

    try:
        logger.error(
            f"handle_message_processing_error: instance={instance_id[:8]}... "
            f"job_id={str(job_id)[:8] if job_id else 'none'}... "
            f"task_id={str(task_id)[:8] if task_id else 'none'}... "
            f"error_type={error_type} error={error_msg}",
            exc_info=True,
        )
    except (TypeError, AttributeError):
        logger.error(
            f"handle_message_processing_error: instance={instance_id}... "
            f"job_id={job_id} task_id={task_id} "
            f"error_type={error_type} error={error_msg}",
            exc_info=True,
        )

    # E-2 (R9 ii): full-id, text-free ERROR at the failure point.
    try:
        log_task_failure_ids(
            instance_id=instance_id,
            task_id=task_id,
            work_id=work_id,
            message_id=message_id,
            error_type=error_type,
            exc_class=type(error).__name__,
            error_text=str(error),
        )
    except Exception:
        pass

    # 1. Error event in DB
    if getattr(instance_manager, "_event_bus", None):
        try:
            await instance_manager._event_bus.create_error_event(
                instance_id=instance_id,
                error=error_data,
            )
            # Phase 5 event registry — class-2 bridge (T5.4/L-10): observe
            # the durable error row AFTER the emitter returns.
            _event_registry_record("event_bus:error",
                                   instance_id=instance_id,
                                   source="event_bus")
        except Exception as ebus_err:
            logger.warning(
                f"handle_message_processing_error: failed to write error event "
                f"via event_bus for {instance_id[:8]}...: {ebus_err}"
            )
    else:
        # Fallback: write directly via EventRepository if event_bus is missing
        event_repo = getattr(instance_manager, "_event_repo", None)
        if event_repo is not None:
            try:
                await asyncio.to_thread(
                    event_repo.create_event,
                    instance_id=instance_id,
                    kind="error",
                    data=error_data,
                    message_id=message_id,
                )
                # Phase 5 event registry — class-2 bridge (T5.4/L-10):
                # the repo-direct fallback IS a real producer (L-10
                # CONSCIOUS INCLUSION — the earlier "non-class-2
                # fallback" exclusion was an enumeration-round artifact).
                _event_registry_record("event_bus:error",
                                       instance_id=instance_id,
                                       source="event_repo_fallback")
            except Exception as repo_err:
                logger.warning(
                    f"handle_message_processing_error: failed to write error event "
                    f"via event_repo for {instance_id[:8]}...: {repo_err}"
                )

    # 2. Lifecycle event publish (triggers JobFeedbackObserver cascade)
    publish = getattr(instance_manager, "_publish_instance_lifecycle_event", None)
    if publish is not None:
        try:
            instance_repo = getattr(instance_manager, "_instance_repository", None)
            parent_id = None
            if instance_repo is not None:
                try:
                    meta = instance_repo.get(instance_id)
                    parent_id = getattr(meta, "parent_id", None) if meta else None
                except Exception as meta_err:
                    logger.debug(
                        f"handle_message_processing_error: failed to read "
                        f"parent_id for {instance_id[:8]}... (non-fatal): {meta_err}"
                    )
            await publish(
                instance_id=instance_id,
                status="error",
                error=error_msg,
                parent_id=parent_id,
            )
        except Exception as lifecycle_err:
            logger.warning(
                f"handle_message_processing_error: failed to publish lifecycle "
                f"event for {instance_id[:8]}...: {lifecycle_err}"
            )

    # 3. Error report to parent (triggers parent cascade)
    send_report = getattr(instance_manager, "_send_error_report", None)
    if send_report is not None:
        try:
            await send_report(
                instance_id=instance_id,
                error=error_msg,
                error_type=error_type,
                message_id=message_id,
            )
        except Exception as report_err:
            logger.warning(
                f"handle_message_processing_error: failed to send error report "
                f"to parent for {instance_id[:8]}...: {report_err}"
            )

    # E-3 (R9 iii): root-internal failure files an anomaly report, fail-open.
    # Determine root-ness from the instance row (parent_id empty/None).
    try:
        _inst_repo = getattr(instance_manager, "_instance_repository", None)
        _meta = None
        if _inst_repo is not None:
            try:
                _meta = _inst_repo.get(instance_id)
            except Exception:
                _meta = None
        _parent_id = getattr(_meta, "parent_id", None) if _meta is not None else None
        if not _parent_id:
            _agent_id = getattr(_meta, "agent_id", None) if _meta is not None else None
            if not _agent_id:
                _agent_id = instance_id
            _service = None
            try:
                from daemon.tools.nest_report import _anomaly_service as _resolve_anomaly_service
                _service = _resolve_anomaly_service(instance_manager)
            except Exception:
                _service = None
            if _service is None:
                logger.warning(
                    f"handle_message_processing_error: anomaly service unavailable "
                    f"for root instance {instance_id}; skipping anomaly report"
                )
            else:
                try:
                    _sha = hashlib.sha256(str(error).encode()).hexdigest()[:12]
                except Exception:
                    _sha = ""
                _desc = (
                    f"root task failed; instance_id={instance_id} "
                    f"task_id={task_id} work_id={work_id} "
                    f"message_id={message_id} error_type={error_type} "
                    f"error_sha256={_sha}"
                )
                try:
                    await _service.accept_report(
                        agent_id=_agent_id,
                        instance_id=instance_id,
                        category="wedge-suspected",
                        severity="major",
                        description=_desc,
                        suspected_cause="root task failed; instance terminalization path (husk-recovery Seam E)",
                    )
                except Exception as anom_err:
                    logger.warning(
                        f"handle_message_processing_error: anomaly report failed "
                        f"for {instance_id[:8]}...: {anom_err}"
                    )
    except Exception as _outer:
        logger.warning(
            f"handle_message_processing_error: anomaly step failed for "
            f"{instance_id[:8]}...: {_outer}"
        )

    # 4. Job completion (JobQueue path only)
    if job_id:
        job_service = getattr(instance_manager, "_job_queue_service", None)
        if job_service is not None:
            try:
                from daemon.services.job_queue_service import DemandState
                await job_service.complete_job(
                    job_id,
                    demand_state=DemandState.FAILED,
                    error=error_msg,
                )
            except Exception as complete_err:
                logger.warning(
                    f"handle_message_processing_error: failed to complete job "
                    f"{str(job_id)[:8]}... as FAILED: {complete_err}"
                )