"""Job Queue CRUD API endpoints."""

import logging
from typing import Any

from daemon.services.timestamps import to_utc_iso

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from daemon.auth.decorators import scope_required
from daemon.services.job_queue_service import JobQueueService, normalize_statuses
from daemon.services.dead_letter_service import DeadLetterService
from daemon.services.project_normalizer import normalize_project_id
from daemon.services.work_status import _derive_legacy_status
from daemon.services.mission_resolver import mission_ref_to_dict
from daemon.repositories.job_queue.models import (
    AdmissionState,
    _VALID_LEGACY_STATUSES,
)
from daemon.constants import DEFAULT_JOB_LIST_LIMIT, MAX_JOB_LIST_LIMIT
from daemon.constants import (
    CHAT_SOURCE_PREFIXES,
    COMPLETION_GATE_ESCALATED_DISPLAY,
    RESERVED_SOURCE_PREFIXES,
    is_chat_source,
    is_reserved_source,
)
from daemon.utils import create_service_dependency, validate_agent_id
from .schemas import (
    JobCreateRequest,
    JobResponse,
    JobListResponse,
    JobValidationError,
    JobNotFoundResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/jobs", tags=["jobs"])

# Service dependencies
get_job_queue_service = create_service_dependency(JobQueueService)
get_dead_letter_svc = create_service_dependency(DeadLetterService)

# Terminal statuses for job lifecycle (legacy vocabulary — Phase 7b
# removed the JobStatus enum; these are the inline string values the
# API still emits / accepts for backward compatibility).
#
# M3 (mission-class, 2026-09-03, ``feature/mission-class``) — the
# transport-receipt terminal for mirror rows (``job_type='message'``)
# is ``settled`` (ADR-MISSION-01 §6.6 I3 amendment). Added here so
# the SSE stream's terminal-state detection (``initial.status in
# TERMINAL_STATUSES``) treats a settled mirror as terminal —
# otherwise the WS would loop forever waiting for a never-arriving
# completion event. Task rows keep ``completed`` unchanged.
TERMINAL_STATUSES = frozenset({
    "completed",
    "settled",
    "failed",
    "cancelled",
    "dead_letter",
})


def _get_manager(request: Request) -> Any:
    """Get the InstanceManager from app state."""
    return request.app.state.manager


def _job_to_response(
    job,
    work_record: Any | None = None,
    position: int | None = None,
    message: str | None = None,
    dlq_reason: str | None = None,
    retry_count: int | None = None,
    moved_to_dlq_at: str | None = None,
) -> JobResponse:
    """Convert JobItem (and optional WorkRecord) to JobResponse.

    Phase 1 (Job as Queue Proxy): execution state (``status``,
    ``result_summary``, ``error_message``) is sourced from the
    resolver-supplied ``WorkRecord`` when one is provided. The
    resolver is instance-authoritative — ``status`` is read off the
    joined ``Instance`` row, not the JobItem mirror column. When
    ``work_record`` is ``None`` (legacy fallback path or batched
    callers that haven't fetched a record yet) execution state falls
    back to the JobItem columns so the response still has values to
    serialise.

    The JobItem-direct reads are kept for fields the WorkRecord
    doesn't carry — these are queue-payload (``priority``,
    ``agent_dir``, ``queue_id``, ``source``, ``job_metadata``,
    ``idempotency_key``, ``deleted_at``, ``message``) and the
    ``cancelled_at`` execution field (derivable from
    ``Instance.status == TERMINATED``, which Phase 4 will surface).
    Execution timing (``started_at`` / ``completed_at``) is sourced
    from the WorkRecord, which reads the linked TASK row (D1, tz
    fix Phase 3): ``Task.started_at`` is the dispatch/claim stamp,
    ``Task.completed_at`` the terminal finalize stamp. PENDING jobs
    show no ``started_at``; non-terminal jobs show no
    ``completed_at``. The Instance columns are deliberately not
    consulted for job timing (``last_activity_at`` is bumped by
    unrelated instance activity).

    Args:
        job: The ``JobItem`` row to project.
        work_record: Optional :class:`WorkRecord` from
            ``WorkResolverService.resolve_work`` — provides
            instance-authoritative execution state. ``None`` falls
            back to the JobItem mirror columns (legacy behaviour).
        position: Optional queue position (only meaningful for
            PENDING jobs; supplied by the caller).
        message: Optional status message override (defaults to
            ``job.message`` when omitted).
        dlq_reason: Optional DLQ reason (populated for DEAD_LETTER
            jobs by the caller from the matching DeadLetterItem).
        retry_count: Optional retry count (same source as
            ``dlq_reason``).
        moved_to_dlq_at: Optional DLQ timestamp (same source as
            ``dlq_reason``).
    """
    if work_record is not None:
        # Resolver-aware path (Phase 1). Execution state comes from
        # the WorkRecord, which sources ``status`` from the joined
        # Instance and ``result_summary`` / ``error_message`` from the
        # JobItem mirror columns (the Instance doesn't model these
        # yet; see the Phase 1 transition note in
        # ``work_resolver._job_to_record``).
        status = work_record.status
        instance_id = work_record.instance_id
        result_summary = work_record.result_summary
        error_message = work_record.error
        # Timing: the WorkRecord carries ``started_at`` /
        # ``completed_at`` sourced from the linked Task row (D1, tz
        # fix Phase 3). Prefer the WorkRecord value so the API
        # response stays in sync with the resolver's view.
        started_at = work_record.started_at
        completed_at = work_record.completed_at
        # D3 (tz fix, Phase 3): ``created_at`` is sourced from the
        # JobItem TEXT column VERBATIM — byte-stable across
        # create → dispatch → get on list AND detail views. The
        # previous WorkRecord-derived serialization re-rendered a
        # parsed datetime (normalising e.g. 'Z' → '+00:00'), so the
        # create response and a later get could disagree byte-wise.
        # ``to_utc_iso`` passes str values through UNCHANGED (the
        # real TEXT column shape) and only serializes non-str inputs
        # (defensive for datetime-shaped fixtures).
        created_at = to_utc_iso(job.created_at)
    else:
        # Legacy fallback path. Execution state comes straight off
        # the JobItem mirror columns — used by older tests / partial
        # wirings where the resolver isn't reachable. The Phase 1
        # exit criterion is "execution-state reads resolve through
        # the instance/work layer"; this branch is the documented
        # exception for callers that haven't migrated yet.
        #
        # F16 fix: route through ``_derive_legacy_status`` so a
        # ``done`` job with ``terminal_reason='failed'`` /
        # ``'cancelled'`` / ``'aborted'`` no longer mis-reports as
        # ``"completed"`` (the lossy raw-map behaviour). Mirrors the
        # F3 fix in ``WorkResolverService._job_to_record``.
        #
        # M3 (mission-class, 2026-09-03) — pass ``job_type`` so the
        # per-kind dispatch in ``_derive_legacy_status`` applies:
        # mirror rows surface ``"settled"`` instead of ``"completed"``
        # (ADR-MISSION-01 §6.6 I3 amendment). Task rows keep
        # ``"completed"`` unchanged (a task job IS its own mission).
        status = _derive_legacy_status(
            job.admission_state,
            getattr(job, "terminal_reason", None),
            getattr(job, "job_type", None),
        )
        instance_id = job.instance_id
        # Phase 5: JobItem mirror columns (``result_summary``,
        # ``error_message``, ``started_at``, ``completed_at``) were
        # removed from the SQLModel in Phase B; the legacy fallback
        # returns ``None`` for them. Use the resolver/``work_record``
        # path above (lines 116-117) for Instance-sourced values.
        result_summary = None
        error_message = None
        # Legacy timing: read directly from the JobItem mirror columns.
        started_at = None
        completed_at = None
        # D3: JobItem TEXT verbatim (byte-stable via to_utc_iso's
        # str pass-through).
        created_at = to_utc_iso(job.created_at)

    # 7d4a3bd9 false-completion fix (2026-09-26) — Fix 1 unverified
    # surface. When the linked instance ended via the attestation
    # gate's ``terminal_after_bound`` escalation, the completion is
    # UNVERIFIED: render the DISTINCT string instead of plain
    # ``completed`` so the user surface is loud (Episode B rendered
    # plain ``completed`` and the unverified shape was invisible).
    # Applies on both the resolver-backed path (``work_record`` is
    # the instance-authoritative view; escalation rides the joined
    # Instance) and NEVER on the legacy fallback (no instance view —
    # honest default: plain status). Mirror-receipt ``settled``
    # rows are deliberately NOT rewritten — the flag describes the
    # MISSION completion, and the receipt vocabulary is disjoint.
    if (
        work_record is not None
        and getattr(work_record, "completion_gate_escalated", False)
        and status == "completed"
    ):
        status = COMPLETION_GATE_ESCALATED_DISPLAY

    # 7d4a3bd9 Fix 1 (2026-09-26, reviewer-flagged A4.3): thread the
    # machine-readable escalation flag onto the jobs-API response so
    # the FE can key off the boolean (suffix-matching the surfaced
    # ``status`` string is fragile). Mirrors the fail-soft contract
    # from ``daemon.services.mission_resolver.py`` (:900-902): the
    # column rides the joined Instance via the resolver-backed
    # ``WorkRecord``; partial rows / older test doubles without the
    # column degrade to ``False`` instead of erroring. Legacy fallback
    # (``work_record is None``) is also ``False`` — no instance view
    # means no escalation signal.
    completion_gate_escalated = bool(
        getattr(work_record, "completion_gate_escalated", False)
    ) if work_record is not None else False

    return JobResponse(
        job_id=job.job_id,
        status=status,
        admission_state=job.admission_state,
        priority=job.priority,
        agent_id=job.agent_id,
        agent_dir=job.agent_dir,
        project_id=job.project_id,
        queue_id=job.queue_id,
        instance_id=instance_id,
        created_at=created_at,
        # D1 (tz fix, Phase 3): timing fields are sourced from the
        # linked Task row via the resolver (``Task.started_at`` is
        # the dispatch/claim stamp; ``Task.completed_at`` the
        # terminal finalize stamp). PENDING jobs show no
        # ``started_at``; non-terminal jobs show no ``completed_at``.
        # The legacy fallback branch (no WorkRecord) stays ``None``
        # for both.
        started_at=started_at,
        completed_at=completed_at,
        result_summary=result_summary,
        error_message=error_message,
        source=job.source,
        job_metadata=job.job_metadata,
        # Phase 5: ``cancelled_at`` column was dropped from JobItem.
        # Cancellation timestamp is now derivable from
        # ``Instance.status == TERMINATED`` + ``Instance.terminated_at``.
        cancelled_at=None,
        idempotency_key=job.idempotency_key,
        position=position,
        message=message or job.message,
        dlq_reason=dlq_reason,
        retry_count=retry_count,
        moved_to_dlq_at=moved_to_dlq_at,
        deleted_at=job.deleted_at,
        # Phase 7c: terminal_reason discriminator. Read directly
        # from the JobItem — it's a queue-side field, not part of
        # the resolver's work-record view-model. Pre-7c rows have
        # ``None`` here (the column didn't exist); the resolver's
        # ``done → completed`` lossy fallback handles those rows
        # correctly. ``status`` above already carries the
        # canonicalised value (``"cancelled"`` for an aborted job,
        # etc.) — ``terminal_reason`` is the discriminator that
        # distinguishes ``cancelled`` from ``completed`` at the
        # source. ``getattr`` with ``None`` default keeps this
        # backward-compatible with mocks / older test fixtures that
        # construct ``JobItem`` rows without the column.
        terminal_reason=getattr(job, "terminal_reason", None),
        # Fix C — read-model split (additive). Two new fields close
        # the "is the work done?" ambiguity: ``job_type`` is the
        # JobItem-side discriminator (``"task"`` vs ``"message"``),
        # ``mission_liveness`` is the linked instance's canonical
        # status (mirror-only — ``None`` for mission rows and for
        # degraded lookups). Both JobResponse surfaces
        # (jobs_crud + jobs_management delegation) source the
        # fields from the resolver-backed WorkRecord; SSE
        # (_ResolvedWork, third surface) carries them verbatim.
        # The DLQ surface is an orthogonal DeadLetterItem
        # projection and does not consume these fields — see
        # §8.2 / DLQ footnote. When ``work_record`` is ``None``
        # (batch list path: a JobItem that the resolver filtered
        # out — e.g. child-instance or status mismatch between
        # ``list_jobs`` and ``list_work``), the legacy fallback
        # sources ``job_type`` from ``JobItem.job_type`` and
        # leaves ``mission_liveness=None``; the consumer should
        # treat a ``None`` ``mission_liveness`` as "split
        # semantics unavailable, fall back to receipt-only view"
        # rather than "instance dead".
        job_type=(
            getattr(work_record, "job_type", None)
            if work_record is not None
            else getattr(job, "job_type", None)
        ),
        mission_liveness=(
            getattr(work_record, "mission_liveness", None)
            if work_record is not None
            else None
        ),
        # M1 (mission-class, 2026-09-02) — additive mission projection
        # fields. Source verbatim from the WorkRecord (when one is
        # supplied) so the four Fix-C read surfaces (§8.2 canonical
        # enumeration: this jobs_crud `_job_to_response` delegation +
        # work_resolver primary `_job_to_record` + jobs_streaming SSE
        # `_ResolvedWork` + jobs_management delegation, which builds
        # its responses via this same `_job_to_response`) stay in
        # lock-step. The legacy fallback
        # branch (``work_record is None``) returns ``None`` —
        # consistent with how ``mission_liveness`` and ``job_type``
        # already degrade in that path. Kill-switch OFF ⇒ all three
        # values stay ``None`` (the M1 OFF default).
        mission_id=(
            getattr(work_record, "mission_id", None)
            if work_record is not None
            else None
        ),
        mission_epoch=(
            getattr(work_record, "mission_epoch", None)
            if work_record is not None
            else None
        ),
        mission_terminal_reason=(
            getattr(work_record, "mission_terminal_reason", None)
            if work_record is not None
            else None
        ),
        # M2 (mission-class, 2026-09-02, ``feature/mission-class``) —
        # anti-trap guardrails (contract draft §3). Two new keys
        # surface on every transport (job) payload:
        #
        # * ``outcome`` — ALWAYS ``None`` on transport. The asymmetric
        #   outcome token (draft §3.2): ``outcome: null`` on a job
        #   means "NOT done" (the transport layer has nothing to say
        #   about the work). The agent branches on this literal key.
        # * ``mission_ref`` — the cross-reference payload that ties a
        #   job row to its linked mission. Mandatory on terminal
        #   payloads (draft §3.3); surfaced uniformly on every
        #   payload for shape uniformity (the four Fix-C surfaces
        #   agree on the key — §8.2).
        #
        # Derivation: ``mission_ref.liveness`` is the canonical
        # mission vocabulary value. For task rows (where
        # ``mission_liveness`` is ``None`` by Fix C split-semantics
        # design) the row's own canonical ``status`` IS the mission
        # liveness; for mirror rows the ``mission_liveness`` field
        # already carries the canonical mission vocabulary.
        outcome=None,
        mission_ref=_derive_m2_mission_ref(work_record, job),
        # 7d4a3bd9 Fix 1 (2026-09-26) — machine-readable escalation
        # flag. Computed above via the fail-soft getattr pattern
        # (mirrors mission_resolver.py:900-902). Surfaces on every
        # jobs-API response alongside the surfaced ``status`` string
        # so the FE narrowings / analytics can key off the boolean
        # without suffix-matching the status.
        completion_gate_escalated=completion_gate_escalated,
        # F10 drift-reconciler receipt block (additive). Sourced from
        # the resolver-backed WorkRecord; legacy fallback (no
        # work_record) yields None.
        reconciliation=(
            getattr(work_record, "reconciliation", None)
            if work_record is not None else None
        ),
        reconciliation_block=(
            getattr(work_record, "reconciliation_block", None)
            if work_record is not None else None
        ),
        drift_reconciliation=(
            getattr(work_record, "drift_reconciliation", None)
            if work_record is not None else None
        ),
    )


def _derive_m2_mission_ref(
    work_record: Any | None,
    job: Any,
) -> dict[str, Any] | None:
    """Compose the M2 ``mission_ref`` cross-reference payload.

    The cross-reference ties a transport (job) row to its linked
    mission — a single payload an agent can read to learn the
    mission's state without a separate ``get_mission`` call.
    Mandatory on terminal job payloads per the contract draft §3.3;
    surfaced uniformly on every payload for shape uniformity.

    Args:
        work_record: The resolver-backed :class:`WorkRecord` (``None``
            when the resolver filtered the row out — e.g.
            child-instance or status mismatch).
        job: The JobItem row.

    Returns:
        A ``dict`` with ``{mission_id, agent_id, liveness}`` keys —
        ``None`` when the resolver degraded (no Instance lookup).
    """
    if work_record is None:
        # No resolver view — degrade to the legacy fallback shape:
        # ``mission_id`` from ``job.instance_id`` (the instance the
        # JobItem was bound to), ``agent_id`` from ``job.agent_id``,
        # and ``liveness`` from ``job.terminal_reason`` /
        # ``_derive_legacy_status`` (the closest the legacy branch
        # has to a canonical value). When even those are missing the
        # payload is ``None`` — the renderer falls back to the
        # receipt-only view per §8.2.
        #
        # M3 (mission-class, 2026-09-03) — pass ``job_type`` so the
        # per-kind dispatch in ``_derive_legacy_status`` applies:
        # mirror rows surface ``"settled"`` (transport-receipt
        # terminal) instead of ``"completed"`` (which now belongs
        # only to the work/mission layer). Task rows keep
        # ``"completed"`` (the row IS its own mission).
        mission_id = getattr(job, "instance_id", None)
        agent_id = getattr(job, "agent_id", None)
        legacy_status = _derive_legacy_status(
            getattr(job, "admission_state", None),
            getattr(job, "terminal_reason", None),
            getattr(job, "job_type", None),
        )
        if mission_id is None and agent_id is None and legacy_status is None:
            return None
        return mission_ref_to_dict(
            mission_id=mission_id,
            agent_id=agent_id,
            liveness=legacy_status,
        )

    # Resolver-backed path — work_record already carries the canonical
    # three fields (``mission_id``, ``agent_id``, ``mission_liveness``,
    # ``status``). The ``liveness`` derivation: mirror rows use
    # ``mission_liveness`` (canonical); task rows use ``status``
    # (canonical — the row IS its own mission). Degraded rows
    # (resolver returned ``None`` for one of the fields) pass through
    # as ``None`` — same degrade contract as ``mission_liveness``.
    mission_id = getattr(work_record, "mission_id", None)
    agent_id = getattr(work_record, "agent_id", None)
    job_type = getattr(work_record, "job_type", None)
    mission_liveness = getattr(work_record, "mission_liveness", None)
    row_status = getattr(work_record, "status", None)

    if job_type == "task":
        liveness = row_status  # task: row IS the mission
    else:
        # mirror / unknown: mission_liveness is the canonical view
        liveness = mission_liveness if mission_liveness is not None else row_status

    if mission_id is None and agent_id is None and liveness is None:
        # The resolver degraded across all three fields — fall back to
        # ``None`` (the renderer treats this as "split semantics
        # unavailable").
        return None
    return mission_ref_to_dict(
        mission_id=mission_id,
        agent_id=agent_id,
        liveness=liveness,
    )


# ==================== CRUD Endpoints ====================


@router.post(
    "",
    dependencies=[scope_required("jobs:write")],
    response_model=JobResponse,
    responses={
        201: {"description": "Job created"},
        200: {"description": "Existing job returned (idempotent)"},
        422: {"model": JobValidationError, "description": "Validation error"},
    },
)
async def create_job(
    request: Request,
    body: JobCreateRequest,
    service: JobQueueService = Depends(get_job_queue_service),
):
    """Submit a new job for processing.
    
    Jobs are queued and processed by the JobProcessor. The job starts
    as PENDING and transitions to PROCESSING when picked up by the processor.
    
    With idempotency_key: if a job with the same key exists and is non-terminal,
    returns HTTP 200 with the existing job instead of creating a duplicate.
    
    Returns:
        201 with job details (new job created)
        200 with job details (existing non-terminal job returned)
        422 if validation errors
    """
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")
    # Validate: queue_id requires project_id
    if body.queue_id and not body.project_id:
        raise HTTPException(
            status_code=422,
            detail={"error": "Validation Error", "message": "project_id is required when queue_id is specified"}
        )

    # Validate and resolve agent input
    try:
        resolved_agent_id, agent_path = validate_agent_id(body.agent_id)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail={"error": "Invalid agent", "message": str(e)}
        )

    # Stability-backlog item 7 / F2 pre-close: user-supplied ``source``
    # at the HTTP boundary must not be able to forge an internal
    # dispatch origin. Internal callers (cascade-resume, watchover,
    # agent-to-agent ``internal_agent:``, completion-report drain
    # ``internal_report:``, error-report drain
    # ``internal_error_report:``, invoke_agent_and_wait
    # ``internal_invoke_and_wait:``, ``system:*`` infrastructure
    # notices) stamp these directly via ``manager.enqueue_message`` /
    # ``service.enqueue`` — they bypass this HTTP body path and are
    # unaffected.
    #
    # Post-fix 422 surface (Reviewer Warning #2, 2026-08-30):
    #   * source omitted        → Pydantic default ``"api"`` reaches
    #                             the service (legacy contract
    #                             preserved).
    #   * source is JSON null   → 422 from Pydantic type validation
    #                             (``JobCreateRequest.source`` is
    #                             typed ``str``, not ``str | None``).
    #   * source is ``""``      → 422 from Pydantic ``min_length=1``
    #                             on ``JobCreateRequest.source``.
    #   * source is a reserved prefix / exact value (see
    #     ``is_reserved_source`` + ``RESERVED_SOURCE_PREFIXES``) → 422
    #     from THIS gate, NOT from Pydantic. The response body uses
    #     the same ``JobValidationError`` envelope as the
    #     ``ValidationError`` re-raise block below so the frontend
    #     treats it like any other validation failure.
    #   * source is a chat-channel prefix (see ``is_chat_source`` +
    #     ``CHAT_SOURCE_PREFIXES`` — chat-source-worker-lane, D10.1)
    #     → 422 from THIS gate, SAME envelope. Chat rows are minted
    #     only by source adapters; a user-supplied chat prefix would
    #     forge the lane-routing provenance.
    if is_reserved_source(body.source):
        raise HTTPException(
            status_code=422,
            detail=JobValidationError(
                error="Validation Error",
                details=[
                    {
                        "field": "source",
                        "message": (
                            f"Source '{body.source}' is reserved for "
                            "internal callers and cannot be supplied "
                            f"via HTTP. Reserved origins: "
                            f"{sorted(RESERVED_SOURCE_PREFIXES)}."
                        ),
                    }
                ],
            ).model_dump(),
        )

    # Chat-source gate (chat-source-worker-lane, D10.1 — parallel to
    # the reserved-source gate above, SAME envelope so /api/jobs
    # validation failures stay operator-indistinguishable).
    #
    # ``telegram:`` / ``slack:`` / ``discord:`` are chat-lane ROUTING
    # keys (CHAT_SOURCE_PREFIXES): rows carrying them are claimed
    # exclusively by the dedicated chat worker pool. Chat rows are
    # minted ONLY by configured source adapters via the registry
    # (``daemon/sources/registry.py:857``) — a user-supplied chat
    # prefix in the HTTP body would forge the routing provenance the
    # lane predicate keys on, so it is rejected with the same 422
    # JobValidationError envelope as the reserved gate above.
    #
    # Deliberate SUBSET only: this gate does NOT widen to the full
    # RESERVED_SOURCE_PREFIXES surface beyond the chat prefixes — the
    # backlog's 18-prefix gate-widen item is a separate coordinated
    # change (phase1 Implementer Note (c)). Chat prefixes are NOT
    # members of RESERVED_SOURCE_PREFIXES (no census change) — the
    # gates COMPOSE: a value is rejected here iff it matches either
    # family.
    if is_chat_source(body.source):
        raise HTTPException(
            status_code=422,
            detail=JobValidationError(
                error="Validation Error",
                details=[
                    {
                        "field": "source",
                        "message": (
                            f"Source '{body.source}' uses a chat-channel "
                            "prefix reserved for the chat worker lane "
                            "and cannot be supplied via HTTP. Chat "
                            f"origins: {sorted(CHAT_SOURCE_PREFIXES)} "
                            "are minted only by configured source "
                            "adapters."
                        ),
                    }
                ],
            ).model_dump(),
        )

    # Normalize project_id for defense-in-depth consistency
    normalized_project_id = normalize_project_id(body.project_id)

    # Enqueue the job (service.enqueue handles idempotency check internally)
    try:
        # agent_tag intentionally omitted: HTTP API does not expose version_tag; jobs use base agent resolution
        job = await service.enqueue(
            agent_id=resolved_agent_id,
            message=body.message,
            source=body.source,
            project_id=normalized_project_id,
            priority=body.priority,
            metadata=body.metadata,
            queue_id=body.queue_id,
            idempotency_key=body.idempotency_key,
        )
    except ValidationError as e:
        raise HTTPException(
            status_code=422,
            detail=JobValidationError(
                error="Validation Error",
                details=[{"field": str(err["loc"][0]) if err["loc"] else "unknown", "message": err["msg"]} 
                        for err in e.errors()]
            ).model_dump()
        )
    except Exception as e:
        logger.error(f"Failed to enqueue job: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={"error": "Job submission failed", "message": "An internal error occurred while submitting the job"}
        )
    
    # Check if this was an idempotent return (job existed before this request)
    # This is detected by checking if the returned job has the same idempotency_key
    # and was already non-pending when returned
    is_idempotent_return = False
    if body.idempotency_key and job.idempotency_key == body.idempotency_key:
        if job.admission_state != AdmissionState.QUEUED.value:
            is_idempotent_return = True
    
    # Job is always PENDING at creation - return position if project_id provided
    position = None
    if job.project_id:
        try:
            position = await service._get_queue_position(job.job_id, job.project_id)
        except Exception:
            pass  # Best effort - position is optional

    # Phase 1 (Job as Queue Proxy): resolve the freshly-created job
    # through the resolver so ``status`` is sourced from the unified
    # ``WorkRecord`` rather than the JobItem mirror. At creation time
    # ``job.instance_id`` is ``None`` (job hasn't been dequeued yet),
    # so the resolver returns a ``WorkRecord`` with canonical
    # ``status="pending"`` and ``instance_id=None`` — which is
    # exactly what the JobResponse wants to surface.
    work_record = await service.get_work(job.job_id)

    response = _job_to_response(
        job,
        work_record=work_record,
        position=position,
        message="Job queued for processing",
    )
    
    # Return 200 for idempotent returns, 201 for new jobs
    return JSONResponse(
        status_code=200 if is_idempotent_return else 201,
        content=response.model_dump()
    )


@router.get(
    "/{job_id}",
    dependencies=[scope_required("jobs:read")],
    responses={
        200: {"description": "Job details"},
        404: {"model": JobNotFoundResponse, "description": "Job not found"},
    },
)
async def get_job(
    job_id: str,
    service: JobQueueService = Depends(get_job_queue_service),
    dlq_service: DeadLetterService = Depends(get_dead_letter_svc),
) -> JobResponse:
    """Get job status and details by ID.

    Returns:
        200 with job details
        404 if job doesn't exist
    """
    job = await service.get_job(job_id)

    if job is None:
        raise HTTPException(
            status_code=404,
            detail=JobNotFoundResponse(
                error="Job not found",
                job_id=job_id
            ).model_dump()
        )

    # Get position if job is pending
    position = None
    if job.admission_state == AdmissionState.QUEUED.value and job.project_id:
        try:
            position = await service._get_queue_position(job.job_id, job.project_id)
        except Exception:
            pass  # Best effort

    # Get DLQ info if job is in dead_letter state
    dlq_reason = None
    retry_count = None
    moved_to_dlq_at = None
    if job.admission_state == AdmissionState.DEAD.value:
        dlq_item = dlq_service.get_dlq_by_job_id(job_id)
        if dlq_item:
            dlq_reason = dlq_item.reason
            retry_count = dlq_item.retry_count
            moved_to_dlq_at = dlq_item.moved_to_dlq_at

    # Phase 1 (Job as Queue Proxy): source execution state from the
    # resolver rather than the JobItem mirror. The WorkRecord's
    # ``status`` is read off the joined Instance (or "pending" when
    # the job hasn't been dequeued yet) — see
    # ``work_resolver._job_to_record``.
    work_record = await service.get_work(job_id)

    return _job_to_response(
        job,
        work_record=work_record,
        position=position,
        dlq_reason=dlq_reason,
        retry_count=retry_count,
        moved_to_dlq_at=moved_to_dlq_at,
    )


@router.get(
    "",
    dependencies=[scope_required("jobs:read")],
    response_model=JobListResponse,
)
async def list_jobs(
    request: Request,
    status: str | None = None,
    project_id: str | None = None,
    queue_id: str | None = None,
    limit: int = DEFAULT_JOB_LIST_LIMIT,
    include_deleted: bool = False,
    job_types: str | None = Query(
        default=None,
        description=(
            "M2 (mission-class, 2026-09-02): optional comma-separated "
            "filter on JobItem.job_type — accepted values are ``task`` "
            "and ``message``. Default: BOTH kinds (no filter). "
            "Additive vs the legacy ``status`` filter, which is RETAINED "
            "through the M3 window."
        ),
    ),
    mission_id: str | None = Query(
        default=None,
        min_length=1,
        description=(
            "Mission tree panel (2026-09-07): optional filter to a "
            "single mission's jobs. Mission identity rule: "
            "mission_id == instance_id, so this narrows "
            "job_queue_items by JobItem.instance_id. Composes with "
            "the other filters (status, project_id, queue_id, "
            "job_types). Read-only. An empty string is rejected with "
            "422 (min_length=1) — unlike the deprecated "
            "``instance_id`` alias, which treats empty as "
            "filter-by-empty."
        ),
    ),
    instance_id: str | None = Query(
        default=None,
        deprecated=True,
        description=(
            "Deprecated alias for mission_id (the two names mean the "
            "same filter — mission_id is primary). Used ONLY when "
            "mission_id is absent. Unlike the primary param, an "
            "EMPTY string is accepted and means filter-by-empty "
            "(⇒ an empty page) rather than a 422."
        ),
    ),
    service: JobQueueService = Depends(get_job_queue_service),
    dlq_service: DeadLetterService = Depends(get_dead_letter_svc),
) -> JobListResponse:
    """List jobs with optional filters.

    Query params:
        - status: Filter by status(es), comma-separated (pending, processing, completed, failed, cancelled, dead_letter)
        - project_id: Filter by project ID
        - queue_id: Filter by queue ID
        - limit: Maximum number of jobs to return (default: 50)
        - include_deleted: Include soft-deleted jobs (default: False)
        - job_types: M2 — comma-separated JobItem.job_type filter
          (task, message). Default: BOTH kinds.
        - mission_id: Mission tree panel — filter to one mission's
          jobs (mission_id == instance_id). ``instance_id`` is a
          deprecated alias for the same filter.

    Returns:
        200 with list of jobs and total count
    """
    # Parse and validate statuses if provided
    statuses = None
    if status:
        # Parse, deduplicate, and normalize
        status_list = list(dict.fromkeys(
            s.strip().lower() for s in status.split(',') if s.strip()
        ))
        if len(status_list) > 20:
            raise HTTPException(
                status_code=400,
                detail={"error": "Too many status filters", "message": "Maximum 20 status values allowed"}
            )
        # Resolve natural-language aliases (e.g. "running" -> "processing") before validation
        status_list = normalize_statuses(status_list)
        invalid_statuses = [s for s in status_list if s not in _VALID_LEGACY_STATUSES]
        if invalid_statuses:
            raise HTTPException(
                status_code=400,
                detail={"error": "Invalid status", "message": f"Invalid status: {', '.join(invalid_statuses)}. Valid values: pending, processing, completed, failed, cancelled, dead_letter"}
            )
        statuses = status_list
    
    # Clamp limit
    limit = max(1, min(limit, MAX_JOB_LIST_LIMIT))
    
    # Validate: queue_id requires project_id
    if queue_id and not project_id:
        raise HTTPException(
            status_code=422,
            detail={"error": "Validation Error", "message": "project_id is required when queue_id is specified"}
        )
    
    # Validate queue belongs to project (IDOR protection)
    if queue_id and project_id:
        from daemon.routers.queues import get_mgmt_service
        try:
            mgmt = get_mgmt_service()
            queue = await mgmt.get_queue(project_id, queue_id)
            if queue is None:
                raise HTTPException(
                    status_code=404,
                    detail={"error": "Queue not found", "message": f"Queue {queue_id} not found for project {project_id}"}
                )
        except ValueError:
            raise HTTPException(
                status_code=404,
                detail={"error": "Queue not found", "message": f"Queue {queue_id} not found for project {project_id}"}
            )
    
    # M2 (mission-class, 2026-09-02) — parse the ``job_types`` filter
    # (comma-separated; default = None ⇒ both kinds). Validate against
    # the accepted vocabulary before passing to the repository
    # (unknown values degrade to an honestly-empty page per §8.2 /
    # the M4(i) HTTP list's "unknown filter ⇒ empty" precedent). The
    # legacy ``status`` filter is RETAINED through the M3 window.
    job_types_list: list[str] | None = None
    if job_types:
        job_types_list = list(dict.fromkeys(
            t.strip().lower() for t in job_types.split(",") if t.strip()
        ))
        valid_job_types = {"task", "message"}
        unknown = [t for t in job_types_list if t not in valid_job_types]
        if unknown:
            # Source-less filter — IN-clause matches nothing,
            # returns empty page (the §8.2 source-less degrade). The
            # service's source-of-truth check enforces the same shape
            # below, so this is defense-in-depth at the router layer.
            job_types_list = []

    # Mission tree panel (2026-09-07) — resolve the mission filter.
    # ``mission_id`` is primary; ``instance_id`` is a deprecated
    # alias for the same filter (used only when ``mission_id`` is
    # ABSENT — the alias does not override a supplied primary).
    # Mission identity rule: mission_id == instance_id — the filter
    # narrows job_queue_items by JobItem.instance_id in SQL.
    #
    # W-1 (second-pass review fold, 2026-09-07): the resolution is
    # ``is not None``-gated, NOT truthiness — an EMPTY-STRING filter
    # must filter-by-empty (⇒ empty page), never silently degrade to
    # "no filter". (The primary ``mission_id`` cannot be empty at
    # this point — its ``min_length=1`` Query rejects that with 422
    # upstream — but the deprecated ``instance_id`` alias can, and
    # its empty value must flow through honestly.)
    effective_instance_id = (
        mission_id if mission_id is not None else instance_id
    )

    # List jobs
    jobs = await service.list_jobs(
        statuses=statuses,
        project_id=project_id,
        limit=limit,
        queue_id=queue_id,
        include_deleted=include_deleted,
        job_types=job_types_list,
        instance_id=effective_instance_id,
    )

    # Phase 1 (Job as Queue Proxy): batch-resolve every JobItem
    # through the resolver so the response rows carry
    # instance-authoritative execution state (``status``, timing,
    # ``result_summary``, ``error_message``). The previous
    # implementation did a per-row ``asyncio.gather`` of
    # ``service.get_work`` — a classic N+1 (50 jobs → 50 resolver
    # calls → 50 ``SELECT … FROM instances`` round-trips). The
    # batched path issues ONE ``WorkResolverService.list_work`` call
    # which already does the per-page Instance lookup in a single
    # ``SELECT … WHERE instance_id IN (...)`` (see
    # ``work_resolver.list_work`` / ``_batch_instances``).
    #
    # Filter alignment: ``list_jobs`` accepts source-status values
    # (e.g. ``"processing"``); ``list_work`` accepts the canonical
    # vocabulary (``"processing"`` happens to be the canonical form
    # so we pass it through unchanged). When the caller passes a
    # multi-status filter (``"completed,failed"``) we join them into
    # a comma-separated canonical string — ``list_work`` does the
    # per-token canonical-to-source mapping internally.
    work_records_by_id: dict[str, Any] = {}
    if jobs:
        status_filter = ",".join(statuses) if statuses else None
        # Enrichment is only sliced/patch-up-bounded when the client sent
        # an explicit ``limit`` query param — otherwise the full job page
        # is enriched unconditionally (D-29/D-69 page-completeness).
        _explicit_limit = "limit" in (request.query_params or {})
        records = await service.list_work(
            project_id=project_id,
            status=status_filter,
            kind="job",
            limit=(limit if _explicit_limit else None),
            ensure_job_ids=({j.job_id for j in jobs} if _explicit_limit else None),
        )
        for record in records:
            # Defensive: only ``kind="job"`` rows belong on the
            # ``list_jobs`` response. ``list_work(kind="job")``
            # already filters server-side but a stale Test double or
            # future kind filter change should not leak Task rows
            # onto the JobResponse wire.
            if record.kind != "job":
                continue
            work_records_by_id[record.work_id] = record

    # Batch-compute queue positions for the queued jobs on this page
    # (single pending-list fetch instead of one per row).
    queued_jobs = [
        j for j in jobs
        if j.admission_state == AdmissionState.QUEUED.value and j.project_id
    ]
    positions_by_id: dict = {}
    if queued_jobs:
        try:
            positions_by_id = await service._get_queue_positions(queued_jobs)
        except Exception:
            positions_by_id = {}

    # Batch-fetch DLQ enrichment for the dead_letter rows on this page
    # (single IN SELECT instead of one per row).
    dead_job_ids = [
        j.job_id for j in jobs
        if j.admission_state == AdmissionState.DEAD.value
    ]
    dlq_by_id: dict = {}
    if dead_job_ids:
        try:
            dlq_by_id = dlq_service.get_dlq_by_job_ids(dead_job_ids)
        except Exception:
            dlq_by_id = {}

    # Convert to response format
    job_responses = []
    for job in jobs:
        # Get position if pending
        position = None
        if job.admission_state == AdmissionState.QUEUED.value and job.project_id:
            position = positions_by_id.get(job.job_id)

        # Get DLQ info if job is in dead_letter state
        dlq_reason = None
        retry_count = None
        moved_to_dlq_at = None
        if job.admission_state == AdmissionState.DEAD.value:
            dlq_item = dlq_by_id.get(job.job_id)
            if dlq_item:
                dlq_reason = dlq_item.reason
                retry_count = dlq_item.retry_count
                moved_to_dlq_at = dlq_item.moved_to_dlq_at

        job_responses.append(_job_to_response(
            job,
            work_record=work_records_by_id.get(job.job_id),
            position=position,
            dlq_reason=dlq_reason,
            retry_count=retry_count,
            moved_to_dlq_at=moved_to_dlq_at,
        ))

    return JobListResponse(
        jobs=job_responses,
        total=len(job_responses),  # Note: for accurate total, would need a count method
    )


__all__ = ["router", "_job_to_response", "TERMINAL_STATUSES"]
