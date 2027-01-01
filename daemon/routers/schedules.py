"""Schedule API endpoints."""

import asyncio
import logging
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from daemon.constants import (
    DEFAULT_SCHEDULE_EXECUTIONS_LIMIT,
    MAX_SCHEDULE_EXECUTION_LIMIT,
    SOURCE_CONFIG_PAGE_SIZE,
)
from daemon.models import (
    ErrorCodes,
    ErrorResponse,
    ScheduleCancelRestResponse,
    ScheduleCreate,
    ScheduleCreateRestResponse,
    ScheduleDetailRestResponse,
    ScheduleExecutionInfo,
    ScheduleExecutionListResponse,
    ScheduleInfo,
    ScheduleListResponse,
    ScheduleTriggerResponse,
    ScheduleUpdate,
    SourceActionResponse,
    SourceStatus,
)
from daemon.services.scheduling_service import (
    REARM_FAILED,
    REARM_NOT_APPLICABLE,
    REARM_NOT_REARMED_PAUSED,
    REARM_REBUILT_AND_STARTED,
    REST_CALLER_ID,
    ScheduleCreatePayload,
    LabelNamespaceUnavailable,
    SystemOwnedScheduleError,
    _rearm_timestamp,
    _validate_condition_shape,
    assert_system_owned_writable,
    condition_code_owner,
    condition_summary,
    condition_tier_note,
    is_armed,
    live_label_conflict,
    listing_view,
    row_next_run,
)
from daemon.services.schedule_row_class import (
    OWNER_SYSTEM,
    VERB_CONDITION_EDIT,
    VERB_START,
    VERB_STOP,
    VERB_UPDATE,
    is_system_row,
    owner_class,
    system_key_of,
)
from daemon.utils import parse_utc_datetime, validate_instance_mode
from daemon.routers.sources import WEBHOOK_SECRET_MASK, _mask_source_config

logger = logging.getLogger(__name__)

# Create router with /api/schedules prefix
router = APIRouter(prefix="/schedules", tags=["schedules"])


def _get_manager(request: Request) -> "InstanceManager":
    """Get the InstanceManager from app state."""
    return request.app.state.manager


# The condition_* error-code family prefix (frozen schedule_condition
# contract). A service ValueError whose message LEADS with one of these
# codes is a condition shape failure → 400 with the code echoed verbatim.
_CONDITION_CODE_PREFIX = "condition_"


def _condition_error_code(message: str) -> str | None:
    """Return the leading ``condition_*`` code of a service ValueError, or None.

    The service re-raises condition failures as ``ValueError(f"{code}: {exc}")``
    (``scheduling_service._validate_condition_shape``); the POST handler maps
    that leading token to ``detail={"code": <code>, "message": str(e)}``. Any
    ValueError without a ``condition_*`` leading token returns None and keeps
    its existing mapping (duplicate label 409, generic 400) untouched.
    """
    head = message.split(":", 1)[0].strip()
    if head.startswith(_CONDITION_CODE_PREFIX) and re.fullmatch(
        r"condition_[a-z0-9_]+", head
    ):
        return head
    return None


# ---------------------------------------------------------------------------
# THE RE-ARM (R3) — the REST twin of the service's evict -> rebuild ->
# register -> start.
#
# WHY: ``SchedulerAdapter`` parses the ``condition`` block ONCE at
# CONSTRUCTION (``daemon/sources/adapters/scheduler.py``) and never re-reads
# it at fire time — so "the row was written" and "the RUNNING adapter
# enforces the new condition" are DIFFERENT facts.  A REST PUT that writes
# the row directly would leave the running gate enforcing the OLD
# condition: a row that READS new while the gate is old — an instrument that
# looks current and is not.
#
# The helpers are the SAME ones the service uses
# (``scheduling_service._evict_and_stop_adapter`` /
# ``_rebuild_register_start``), following the house precedent that a
# non-service caller already invokes them (``daemon/tools/self_alarm.py``,
# ``daemon/manager.py``).  Every failure is REPORTED, never fatal: the row
# persists and the schedule starts on the next boot — the same contract the
# service's rebuild path has.
#
# BOUNDARY: the re-arm runs ONLY when the request carried a condition.
# A PUT that carries none keeps its CURRENT behaviour exactly.
# ---------------------------------------------------------------------------


async def _evict_schedule_adapter(manager: Any, source_id: str) -> str | None:
    """Evict + stop a schedule's adapter (the REST pre-write evict).

    Returns ``None`` on success, or a one-line error note (the re-arm then
    reports ``rearm_failed`` — the row still persists).
    """
    module = getattr(manager, "scheduling_service", None)
    if module is None:
        return "the scheduling service is not wired"
    try:
        await module._evict_and_stop_adapter(source_id)
    except Exception as exc:  # noqa: BLE001 — reported, never fatal
        logger.warning(
            "schedules: PUT re-arm EVICT failed for %s (%s) — the write "
            "lands, the running gate keeps the old condition",
            source_id,
            type(exc).__name__,
        )
        return f"the adapter could not be evicted ({type(exc).__name__})"
    return None


async def _rearm_schedule_adapter(
    manager: Any,
    source_id: str,
    row: Any,
    *,
    evict_error: str | None,
) -> tuple[str, str | None, str | None]:
    """Rebuild + register + start a schedule's adapter after a condition write.

    Returns ``(status, detail, last_rearmed_at)`` where status is one of:

    * ``rebuilt_and_started`` — the adapter was rebuilt from the NEW config
      and started: the running gate now holds the new condition (and
      ``last_rearmed_at`` is the ISO-8601 UTC time OF THAT RE-ARM);
    * ``not_rearmed_paused`` — the row is PAUSED (not enabled): a paused
      row has no running gate to update, so there is nothing to re-arm;
    * ``rearm_failed`` — the re-arm did NOT happen.  The row persists and
      the schedule starts on the next boot.

    ``last_rearmed_at`` is ``None`` in every state but
    ``rebuilt_and_started``: a "last re-armed" that implies a re-arm that
    did not occur is the phantom this field must not be.
    """
    module = getattr(manager, "scheduling_service", None)
    if module is None:
        return REARM_FAILED, "the scheduling service is not wired", None
    if evict_error:
        return REARM_FAILED, evict_error, None
    if not getattr(row, "enabled", None):
        return (
            REARM_NOT_REARMED_PAUSED,
            "the row is paused (enabled=false) — there is no running adapter "
            "to re-arm",
            None,
        )
    try:
        started = await module._rebuild_register_start(source_id, row)
    except Exception as exc:  # noqa: BLE001 — reported, never fatal
        logger.warning(
            "schedules: PUT re-arm REBUILD failed for %s (%s) — the row "
            "persists and starts on the next boot",
            source_id,
            type(exc).__name__,
        )
        return (
            REARM_FAILED,
            f"the adapter could not be rebuilt ({type(exc).__name__})",
            None,
        )
    if started:
        return (
            REARM_REBUILT_AND_STARTED,
            "the adapter was rebuilt and started with the new condition",
            _rearm_timestamp(),
        )
    return (
        REARM_FAILED,
        "the adapter could not be rebuilt/started — the row persists and the "
        "schedule starts on the next boot",
        None,
    )


def _schedule_create_to_payload(req: ScheduleCreate) -> ScheduleCreatePayload:
    """REST ScheduleCreate → canonical ScheduleCreatePayload (ADR-013 F1 rewrite).

    Builds a FULLY-TYPED payload — NOT ``req.model_dump()`` — because the
    REST surface field names differ from the canonical ones:
    ``source_id``/``name`` → ``label``, ``agent_id`` → ``agent``,
    ``local_time``/``run_at`` → ``when`` (one per recurrence);
    ``timezone``/``cron_expression``/``weekday``/``priority``/
    ``project_id``/``instance_mode`` pass through. ``enabled``/
    ``autostart`` are NOT in the canonical payload (phase-2 hardcodes
    enabled=True, autostart=True — lifecycle flows through
    update/pause/cancel, never create).

    Label reconciliation (plan Task 1.3 vs Task 1.7, binding approver
    correction (c)): Task 1.3's "REST CREATE requires source_id == label"
    contradicts this frozen mapping ``label = req.name or req.source_id``.
    The FROZEN MAPPING FUNCTION wins: the canonical label is the display
    ``name`` when provided, else ``source_id``. Uniqueness is enforced
    ONCE, downstream, on the resolved label (the service raises
    ``ValueError("label already exists")`` → handler maps to 409); no
    separate ``source_id == label`` equality rule and no second
    uniqueness check are added here (Task 1.3's single-source-of-truth
    intent is preserved).
    """
    label = req.name or req.source_id
    if req.recurrence == "once":
        when = req.run_at.isoformat() if req.run_at else (req.local_time or "")
    else:  # daily / weekly / cron
        when = req.local_time or ""
    return ScheduleCreatePayload(
        label=label,
        agent=req.agent_id,
        message=req.message,
        when=when,
        timezone=req.timezone,
        recurrence=req.recurrence,
        weekday=req.weekday,
        cron_expression=req.cron_expression,
        project_id=req.project_id,
        priority=req.priority,
        instance_mode=req.instance_mode,
        condition=req.condition,
    )


# ==================== Endpoints ====================


# GET /schedules - List only scheduler sources
@router.get("", response_model=ScheduleListResponse)
async def list_schedules(request: Request, include_cancelled: bool = False):
    """List all configured scheduler sources.
    
    This endpoint filters sources to only return those with source_type='scheduler'.
    Returns schedules in the format expected by the frontend.

    Cancelled schedules are HIDDEN by default (ADR-005); pass
    ``?include_cancelled=true`` to include them. (GET
    /schedules/{schedule_id} always returns cancelled rows — the
    "did I actually cancel X?" path.)
    """
    manager = _get_manager(request)
    # Page past the repository page cap — the cap is a page size, not a
    # completeness contract (wi-b97ec302: newer inert rows evicted the
    # oldest chat rows from the old implicit 100-row page 1).
    from daemon.repositories.source.models import SourceConfig as SourceConfigRow

    all_sources: list[SourceConfigRow] = []
    offset = 0
    while True:
        page = await asyncio.to_thread(
            manager._source_repository.list_source_configs,
            None, None, SOURCE_CONFIG_PAGE_SIZE, offset,
        )
        all_sources.extend(page)
        if len(page) < SOURCE_CONFIG_PAGE_SIZE:
            break
        offset += SOURCE_CONFIG_PAGE_SIZE
    schedules = []
    for src in all_sources:
        if src.source_type == "scheduler":
            # Default-exclude cancelled rows (architecture §3.4 / ADR-005).
            if not include_cancelled and src.status == SourceStatus.cancelled.value:
                continue
            # ── next_run_at: ONE authoritative source (the STORED config) ──
            #
            # ONE source — the STORED config via the shared
            # ``row_next_run`` helper (scheduling_service).  There is NO
            # adapter-derived path (M-D): no ``_get_next_trigger_time``
            # fallback, so no sentinel (e.g. "__PAST_LATENESS_CAP__")
            # can reach a response.  The tool surface and the REST
            # surface share this single helper.
            next_local, next_utc, _tz_warning = row_next_run(
                src.config or {},
                enabled=getattr(src, "enabled", True),
                status=getattr(src, "status", None),
            )
            next_run_at = parse_utc_datetime(next_utc) if next_utc else None

            # Get last_run_at from latest execution record
            #
            # ASSUMPTION (execution-receipt contract): last-fire and
            # status are rendered from ``schedule_executions`` as stored;
            # outcome-truth (instance linkage + terminal status) is owned
            # by the execution-receipt lane (job d271db9d) — until that
            # lands, ``last_execution_status`` is NOT evidence that a
            # turn ran.
            last_run_at = None
            last_execution_status = None
            try:
                latest_execution = manager._source_repository.get_latest_execution(src.source_id)
                if latest_execution:
                    last_run_at = parse_utc_datetime(latest_execution.triggered_at)
                    last_execution_status = getattr(latest_execution, "status", None)
            except Exception as e:
                logger.debug(f"Failed to get last_run_at: {e}")

            # The DERIVED listing view (effective recurrence + window +
            # project scope) — shared with the tool surface so the two
            # can never disagree about the same row.
            view = listing_view(src.config)

            schedules.append(ScheduleInfo(
                id=src.source_id,
                name=src.name,
                # M-2 (2026-10-11 security review): the scheduler-source
                # config echo goes through the SAME read-side mask as
                # the sources router (ML-3) — webhook_secret rides the
                # generic config column and must never leave in
                # plaintext on a GET.
                config=_mask_source_config(src.config),
                status=SourceStatus(src.status),
                created_at=parse_utc_datetime(src.created_at),
                updated_at=parse_utc_datetime(src.updated_at),
                last_run_at=last_run_at,
                next_run_at=next_run_at,
                recurrence=view["recurrence"],
                window=view["window"],
                project_id=view["project_id"],
                last_execution_status=last_execution_status,
                enabled=bool(getattr(src, "enabled", True)),
                armed=is_armed(getattr(src, "enabled", True), getattr(src, "status", None)),
                # A3 — the owner-class marker + system identity + condition
                # summary (closed vocabulary: "system" | "agent").
                owner=owner_class(src),
                system_key=system_key_of(src),
                # LEG (i) — the projection must stop lying: a system-owned
                # row's condition is CODE-OWNED (the stored value is the
                # registry spec's, repaired at every boot) and the owner is
                # NAMED.  An agent-owned row renders normally.
                condition_code_owned=(
                    bool(system_key_of(src))
                    and (src.config or {}).get("condition") is not None
                ),
                condition_code_owner=(
                    condition_code_owner(system_key_of(src))
                    if (
                        system_key_of(src)
                        and (src.config or {}).get("condition") is not None
                    )
                    else None
                ),
                condition_summary=condition_summary(
                    (src.config or {}).get("condition"),
                    metric=(src.config or {}).get("metric"),
                ),
            ))
    return ScheduleListResponse(schedules=schedules)


# POST /schedules - Create a new schedule
@router.post("", response_model=ScheduleCreateRestResponse, status_code=201)
async def create_schedule(req: ScheduleCreate, request: Request):
    """Create a new scheduled task.

    The body mirrors the scheduling tool category's `task_schedule`
    semantics. User-stated `local_time` is ALWAYS interpreted in the
    supplied `timezone` (or the default chain: explicit → user timezone
    setting → ENSEMBLE_SCHEDULING_DEFAULT_TIMEZONE → host-local → UTC
    with a loud warning). The response echoes BOTH local and UTC for
    `next_run_at_*` so external callers never have to re-derive timezone.

    Schedules are created enabled+autostart; lifecycle via update/pause/
    cancel (POST /schedules/{id}/stop|start, DELETE /schedules/{id}).
    """
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")

    # 400 on instance_mode invalid (mirror the update route's validation).
    validate_instance_mode(instance_mode=req.instance_mode, config={})

    # REST ↔ canonical mapping (phase-3 §Task 1.2/1.7 + ADR-013 F1):
    # builds a fully-typed ScheduleCreatePayload; NOT req.model_dump()
    # (REST name/agent_id/local_time+run_at vs canonical label/agent/when).
    payload = _schedule_create_to_payload(req)

    # The service raises ValueError on invalid input (duplicate label,
    # unknown agent, bad recurrence/when/timezone). Duplicate label maps
    # to 409 Conflict (per plan §Task 1.3 uniqueness is enforced ONCE on
    # the resolved label); every other ValueError is client input error
    # → 400 (service docstring: callers map to 4xx).
    #
    # Landed service call: create_schedule is ASYNC (awaited directly —
    # correction (b); NOT wrapped in asyncio.to_thread, which never runs
    # a coroutine function) and requires keyword-only caller ids for
    # audit logging. REST has no calling instance/agent — the marker
    # below keeps the audit line truthful about its origin.
    try:
        created = await manager.scheduling_service.create_schedule(
            payload,
            caller_instance_id=REST_CALLER_ID,
            caller_agent_id="",
        )
    except LabelNamespaceUnavailable as e:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "SCHEDULE_LABEL_CHECK_UNAVAILABLE",
                "message": str(e),
            },
        )
    except ValueError as e:
        # sched-metric-rest: a condition SHAPE failure leads its message
        # with a condition_* code (service re-raise contract) — map to 400
        # with the code echoed verbatim. This branch sits FIRST so the
        # duplicate-label 409 and the generic 400 below keep their exact
        # behaviour for every non-condition error.
        condition_code = _condition_error_code(str(e))
        if condition_code is not None:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": condition_code,
                    "message": str(e),
                },
            )
        if "label" in str(e).lower() and "exists" in str(e).lower():
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "SCHEDULE_LABEL_CONFLICT",
                    "message": str(e),
                },
            )
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.INVALID_REQUEST,
                message=str(e),
            ).model_dump(),
        )

    # Flat ScheduleCreateRestResponse (no `detail=` envelope).
    return ScheduleCreateRestResponse(
        id=created.source_id,
        source_id=created.source_id,
        label=created.label,
        status=created.status,
        next_run_at_local=created.next_run_at_local,
        next_run_at_utc=created.next_run_at_utc,
        tz_warning=created.tz_warning,
    )


# GET /schedules/{schedule_id} - Single fetch (returns cancelled rows per architecture §3.4)
@router.get("/{schedule_id}", response_model=ScheduleDetailRestResponse)
async def get_schedule_by_id(schedule_id: str, request: Request):
    """Fetch a single schedule by source_id (or label — the service resolves either).

    Ungated (house posture for GETs; may surface rows mid-migration).
    Returns cancelled rows too: this is the "did I actually cancel X?"
    path (architecture §3.4); `cancelled_at` is populated when
    status == "cancelled". Both `next_run_at_local` and `next_run_at_utc`
    are computed by the shared service (null together when no upcoming
    run). Accepts id or label; unknown refs and non-scheduler rows are
    both 404.
    """
    manager = _get_manager(request)

    # Landed service call: get_schedule is ASYNC (awaited directly — correction (b)).
    try:
        detail = await manager.scheduling_service.get_schedule(schedule_id)
    except LabelNamespaceUnavailable as e:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "SCHEDULE_LABEL_CHECK_UNAVAILABLE",
                "message": str(e),
            },
        )
    except ValueError as e:
        # An ambiguous LABEL (two live schedules share it — dead labels are
        # reusable, so the resolver refuses the guess) is a conflict, not a
        # 404: the row EXISTS, the reference is just not unique.
        if "ambiguous" in str(e).lower():
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "SCHEDULE_LABEL_AMBIGUOUS",
                    "message": str(e),
                },
            )
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_NOT_FOUND,
                message=str(e),
            ).model_dump(),
        )
    if detail is None:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_NOT_FOUND,
                message=f"Schedule not found: {schedule_id}",
            ).model_dump(),
        )
    return ScheduleDetailRestResponse(
        id=detail.source_id,
        source_id=detail.source_id,
        label=detail.label,
        status=detail.status,
        recurrence=detail.recurrence,
        local_time=detail.local_time,
        timezone=detail.timezone,
        cron_expression=detail.cron_expression,
        weekday=detail.weekday,
        next_run_at_local=detail.next_run_at_local,
        next_run_at_utc=detail.next_run_at_utc,
        last_run_at=detail.last_run_at,
        agent_id=detail.agent,
        project_id=detail.project_id,
        instance_mode=detail.instance_mode,
        cancelled_at=detail.cancelled_at,
        tz_warning=detail.tz_warning,
        window=detail.window.model_dump() if detail.window is not None else None,
        last_execution_status=detail.last_execution_status,
        enabled=detail.enabled,
        armed=detail.armed,
        condition=detail.condition,
        system_owned=detail.system_owned,
        owner=detail.owner,
        system_key=detail.system_key,
        condition_summary=detail.condition_summary,
    )


# DELETE /schedules/{schedule_id} - Cancel a schedule (terminal; history preserved)
@router.delete("/{schedule_id}", response_model=ScheduleCancelRestResponse)
async def cancel_schedule(schedule_id: str, request: Request):
    """Cancel a schedule.

    Terminal — the schedule is hidden from default list output, never
    fires post-restart, and history (schedule_executions) is PRESERVED.
    This route NEVER purges the row (that is the /api/sources delete
    path); the shared service performs the atomic cancel
    (status → "cancelled") and evicts the live adapter. Pause/resume
    remain the non-terminal alternative (POST /schedules/{id}/stop|start).
    """
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")

    # Landed service call: cancel_schedule is ASYNC (awaited directly —
    # correction (b)). Service ValueError space: unknown reference → 404,
    # already-cancelled → 409 (cancel is terminal).
    try:
        cancelled = await manager.scheduling_service.cancel_schedule(schedule_id)
    except SystemOwnedScheduleError as e:
        # C2/A1: the SERVICE row-class guard refuses a system row; REST
        # inherits it. Map it to 403 (not the generic 404) so the caller can
        # tell "protected" from "missing". The TYPED per-verb reason code
        # reaches the wire in ``code``; the historical literal survives as
        # ``legacy_code`` (alias for older clients/pins).
        raise HTTPException(
            status_code=403,
            detail={
                "code": getattr(e, "code", None) or "SCHEDULE_SYSTEM_OWNED",
                "legacy_code": "SCHEDULE_SYSTEM_OWNED",
                "verb": getattr(e, "verb", None),
                "message": str(e),
            },
        )
    except LabelNamespaceUnavailable as e:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "SCHEDULE_LABEL_CHECK_UNAVAILABLE",
                "message": str(e),
            },
        )
    except ValueError as e:
        if "already cancelled" in str(e).lower():
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "SCHEDULE_ALREADY_CANCELLED",
                    "message": str(e),
                },
            )
        if "ambiguous" in str(e).lower():
            # Two LIVE schedules share the label (dead labels are
            # reusable, so the resolver refuses to guess) — a conflict,
            # not a 404: the row exists, the reference is not unique.
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "SCHEDULE_LABEL_AMBIGUOUS",
                    "message": str(e),
                },
            )
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_NOT_FOUND,
                message=str(e),
            ).model_dump(),
        )

    return ScheduleCancelRestResponse(
        id=cancelled.source_id,
        source_id=cancelled.source_id,
        status=cancelled.status,
        cancelled_at=cancelled.cancelled_at,
        last_execution_id=cancelled.last_execution_id,  # architecture §5.3 echo
        message=f"Schedule {schedule_id} cancelled (history retained)",
    )


# PUT /schedules/{schedule_id} - Update a schedule
@router.put("/{schedule_id}", response_model=ScheduleInfo)
async def update_schedule(schedule_id: str, schedule_update: ScheduleUpdate, request: Request):
    """Update a schedule configuration."""
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")

    # Check source exists and is a scheduler
    existing = await asyncio.to_thread(manager._source_repository.get_source_config, schedule_id)
    if not existing:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_NOT_FOUND,
                message=f"Schedule not found: {schedule_id}"
            ).model_dump()
        )
    
    if existing.source_type != "scheduler":
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.INVALID_REQUEST,
                message=f"Source {schedule_id} is not a scheduler (type: {existing.source_type})"
            ).model_dump()
        )

    # C2/A1: SYSTEM-OWNED PROTECTION. The PUT route merges a FREE-FORM config
    # (condition / agent / message / paused) and writes the row directly —
    # it does not pass through ``scheduling_service.update_schedule``, so
    # the service guard cannot be inherited implicitly. Read it explicitly
    # here (default-REFUSE; the single operator override is the daemon env).
    # The VERB family is derived from WHAT the request touches: an incoming
    # ``condition`` — in the FIRST-CLASS field or in the config blob — is
    # the condition-edit family; anything else is the update family.
    # ``reason_code`` carries the typed code.
    #
    # ORDER (FIX-6): the row-class gate runs BEFORE the cancelled gate, so a
    # SYSTEM row ALWAYS answers with the system code (never the generic
    # SCHEDULE_ALREADY_CANCELLED 409).  A cancelled AGENT row still gets the
    # terminal 409 from the gate below.
    _condition_in_config = (
        isinstance(schedule_update.config, dict)
        and "condition" in schedule_update.config
    )
    # The first-class field's PRESENCE is read from ``model_fields_set``
    # (pydantic v2): an OMITTED field and an EXPLICIT null are both ``None``
    # as values, and only the fields-set tells them apart.  An explicit null
    # is a REMOVE, an omitted field is "leave the stored condition alone".
    _condition_first_class = "condition" in schedule_update.model_fields_set
    _put_verb = (
        VERB_CONDITION_EDIT
        if (_condition_in_config or _condition_first_class)
        else VERB_UPDATE
    )
    try:
        assert_system_owned_writable(existing, operation=_put_verb, verb=_put_verb)
    except SystemOwnedScheduleError as exc:
        # R1 — a CONDITION-EDIT refusal on a SYSTEM row NAMES THE OWNING
        # SPEC TIER **AND THE CODE OWNER** (the registry member whose spec
        # tier owns the condition): the condition on a system row is not
        # stored truth, it is DERIVED from the registry spec, and the boot
        # seeder REPAIRS any divergent stored value back to the constant at
        # every boot.  The tier statement is added HERE (the router owns
        # the condition channel) — NOT in
        # ``schedule_row_class.build_refusal_message``, whose text is
        # shared by every verb family.
        _tier = (
            condition_tier_note(
                OWNER_SYSTEM,
                system_key=getattr(exc, "system_key", None)
                or system_key_of(existing),
            )
            if getattr(exc, "verb", None) == VERB_CONDITION_EDIT
            else None
        )
        raise HTTPException(
            status_code=403,
            detail={
                "code": getattr(exc, "code", None) or "SCHEDULE_SYSTEM_OWNED",
                "legacy_code": "SCHEDULE_SYSTEM_OWNED",
                "verb": getattr(exc, "verb", None),
                "condition_tier": _tier,
                "message": (
                    f"{exc} — CONDITION TIER: {_tier}"
                    if _tier
                    else str(exc)
                ),
            },
        )

    # Round-5 fix: cancel is TERMINAL (ADR-005/007). PUT /schedules/{id}
    # must not mutate a cancelled row — cancel_schedule evicts the adapter
    # (seam-2 invariant), but the DB row + name + config still linger.
    # Without it the route silently re-writes the persisted config (so the
    # row becomes re-cancellable / re-boot-startable), violating the
    # "never fires again, not after a daemon restart" tools_note contract.
    # Mirrors the landed POST /start 409 (commit 2e7c5288, schedules.py:516)
    # — same error code, same HTTP status — and the DELETE cancel-already-
    # cancelled mapping at :284. Gate sits AFTER the get-or-404 (unknown
    # ids still 404 SOURCE_NOT_FOUND) and source_type check (non-scheduler
    # rows still 400 INVALID_REQUEST) and AFTER the row-class gate (a
    # SYSTEM row answers its own code first).
    if existing.status == SourceStatus.cancelled.value:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "SCHEDULE_ALREADY_CANCELLED",
                "message": f"Schedule {schedule_id} is cancelled and cannot be updated (cancel is terminal)",
            },
        )

    # sched-metric-rest — condition write-boundary validation. The EFFECTIVE
    # condition is the one that will be WRITTEN: the FIRST-CLASS field when it
    # is supplied (it WINS over the config blob), else the config blob's
    # ``condition`` value.  The SHAPE is validated with the ONE validator
    # (``scheduling_service._validate_condition_shape`` → the frozen
    # schedule_condition contract) BEFORE any merge/persist: failure → 400 with
    # detail={"code": <condition_ code>, "message": ...} (mirrors the POST
    # mapping). Metric existence is NOT checked here — a typo'd metric name
    # surfaces at fire time as condition_error in the execution ledger.
    # "condition": null (either channel) is the REMOVE sentinel and skips
    # shape validation (null is not a shape).
    _effective_condition: Any = None
    _effective_condition_supplied = False
    if _condition_first_class:
        _effective_condition = schedule_update.condition
        _effective_condition_supplied = True
    elif _condition_in_config:
        _effective_condition = schedule_update.config["condition"]
        _effective_condition_supplied = True
    if _effective_condition_supplied and _effective_condition is not None:
        try:
            _validate_condition_shape(_effective_condition)
        except ValueError as exc:
            _code = _condition_error_code(str(exc)) or "condition_shape_invalid"
            raise HTTPException(
                status_code=400,
                detail={
                    "code": _code,
                    "message": str(exc),
                },
            )

    # Merge updates
    #
    # M-4 — the RENAME normalises the label exactly like CREATE does
    # (``scheduling_service.create_schedule``: ``label = payload.label.strip()``
    # then "empty after strip ⇒ 400").  Without the strip the REST rename
    # stored a padded label and compared a padded value against the
    # namespace — so " Weekly Report " neither matched the live row that
    # owns "Weekly Report" (the collision gate was skipped) nor normalised
    # the stored name.  Symmetric with create: strip, refuse an empty
    # result, compare the STRIPPED value.
    if schedule_update.name is not None:
        updated_name = schedule_update.name.strip()
        if not updated_name:
            raise HTTPException(
                status_code=400,
                detail=ErrorResponse(
                    code=ErrorCodes.INVALID_REQUEST,
                    message="name must be a non-empty string",
                ).model_dump(),
            )
    else:
        updated_name = existing.name
    # NOTE: when the request carries NO config, ``updated_config`` is a COPY
    # of the stored config — never the stored dict itself.  The condition
    # normalisation below POPS a key, and popping on the stored dict would
    # mutate the row snapshot this handler still reads from (the aliasing
    # hazard the copy closes).
    if schedule_update.config is not None:
        updated_config = schedule_update.config
    elif isinstance(existing.config, dict):
        updated_config = dict(existing.config)
    else:
        updated_config = existing.config

    # B1 (BLOCKING): a free-form PUT must never PROMOTE an agent row into the
    # SYSTEM class.  The merge below replaces the JSON column with no key
    # filter, so an incoming ``config.system_key`` would make the row SYSTEM
    # from the next read on (refused by every verb AND GC-exempt →
    # unremovable in-app).  The shared helper is the ONE gate (the sources
    # PUT calls it too); the row-class gate above only classified the
    # EXISTING row.  Also drop the daemon-only ``system_owned`` flag: a PUT
    # never sets the protection column.
    from daemon.services.schedule_row_class import (
        assert_config_not_promoting_system,
        strip_reserved_config_keys,
    )

    if isinstance(schedule_update.config, dict):
        try:
            assert_config_not_promoting_system(
                schedule_update.config,
                (existing.config or {}).get("system_key")
                if isinstance(existing.config, dict)
                else None,
                surface="PUT /api/schedules/{id}",
            )
        except SystemOwnedScheduleError as exc:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": getattr(exc, "code", None)
                    or "SYSTEM_SCHEDULE_CREATE_AS_SYSTEM",
                    "legacy_code": "SYSTEM_KEY_RESERVED",
                    "verb": getattr(exc, "verb", None),
                    "message": str(exc),
                },
            )
        strip_reserved_config_keys(schedule_update.config)

    # Handle partial config update (merge with existing config)
    if schedule_update.config is not None and existing.config:
        merged_config = {**existing.config, **schedule_update.config}
        updated_config = merged_config

    # sched-metric-rest — the FIRST-CLASS condition channel.  PRECEDENCE:
    # the first-class field WINS over ``config["condition"]`` when both are
    # supplied — it is the typed, schema-visible channel (the front door
    # reads the OpenAPI schema), while ``config`` is the legacy free-form
    # blob.  Semantics match the config-blob path exactly:
    #   * OMITTED  → the stored condition is PRESERVED (the merge above
    #     already carried it through);
    #   * EXPLICIT null → the stored condition is REMOVED (the key is
    #     popped — a stored null is never meaningful, create omits the key);
    #   * a mapping → the stored condition is REPLACED.
    if _condition_first_class:
        if not isinstance(updated_config, dict):
            # A row with no stored config at all — the first-class channel
            # still has to WRITE (the condition is the whole payload).
            updated_config = {}
        if schedule_update.condition is None:
            updated_config.pop("condition", None)
        else:
            updated_config["condition"] = schedule_update.condition

    # sched-metric-rest — condition normalization on the MERGED config:
    # a PUT that OMITS the condition key preserves the stored one (the
    # merge above already carries it through — pinned by test); a PUT
    # that sets "condition": null REMOVES it. A stored null is never
    # meaningful (create omits the key when None), so pop it on every
    # write path.
    if isinstance(updated_config, dict) and updated_config.get("condition") is None:
        updated_config.pop("condition", None)

    # schedule-fire-notify (N6): creator_instance_id is captured at create
    # time and is IMMUTABLE via PUT — a client cannot inject, overwrite, or
    # erase it. The pin below is the single enforcement point (it also
    # covers the case where no partial-config merge ran at all), so no
    # earlier pop is needed.
    if isinstance(updated_config, dict):
        if isinstance(existing.config, dict) and "creator_instance_id" in existing.config:
            updated_config["creator_instance_id"] = existing.config["creator_instance_id"]
        else:
            updated_config.pop("creator_instance_id", None)

    # ML-3 round-trip guard (M-2 rider, 2026-10-11): the GET echo masks
    # webhook_secret with the sentinel — an incoming config that still
    # carries the sentinel means "unchanged", NOT a literal value. A
    # client that GETs and PUTs back the whole object would otherwise
    # silently overwrite the real secret with "********". Mirrors the
    # sources.py PUT guard.
    if isinstance(updated_config, dict) and existing.config:
        if (
            updated_config.get("webhook_secret") == WEBHOOK_SECRET_MASK
            and existing.config.get("webhook_secret")
        ):
            updated_config["webhook_secret"] = existing.config[
                "webhook_secret"
            ]
    
    # Validate and process instance_mode
    instance_mode_config = validate_instance_mode(
        instance_mode=schedule_update.instance_mode,
        config=updated_config
    )
    updated_config["instance_mode"] = instance_mode_config["instance_mode"]
    
    # If instance_mode is reuse_instance, enforce max_concurrent = 1
    if updated_config.get("instance_mode") == "reuse_instance":
        current_max = updated_config.get("max_concurrent")
        if current_max is not None and current_max != 1:
            logger.info(f"Adjusting max_concurrent from {current_max} to 1 for reuse_instance mode")
            updated_config["max_concurrent"] = 1
    
    # M-C: on a RENAME, enforce the live-label namespace (excluding the
    # row being renamed so it never conflicts with itself).  Refuse a
    # live/live collision with 409 SCHEDULE_LABEL_CONFLICT.
    if updated_name != existing.name:
        try:
            conflict = await asyncio.to_thread(
                live_label_conflict, manager._source_repository, updated_name,
                exclude_source_id=schedule_id,
            )
        except LabelNamespaceUnavailable:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "SCHEDULE_LABEL_CHECK_UNAVAILABLE",
                    "message": "label-namespace check unavailable",
                },
            )
        if conflict:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "SCHEDULE_LABEL_CONFLICT",
                    "message": f"label already exists: {updated_name}",
                },
            )

    # ── R3: the RE-ARM (ONLY when the request carried a condition) ───────
    # ``SchedulerAdapter`` parses the ``condition`` block ONCE at
    # CONSTRUCTION and never re-reads it at fire time — so a REST PUT that
    # wrote the row without re-arming would leave the RUNNING gate enforcing
    # the OLD condition (a row that reads new while the gate is old).  The
    # route therefore evicts BEFORE the write and rebuilds+starts AFTER it,
    # exactly like the service does.
    #
    # BOUNDARY: a PUT that carries NO condition keeps its CURRENT behaviour
    # exactly — the re-arm block does not run at all.
    _carries_condition = bool(_condition_in_config or _condition_first_class)
    _evict_error: str | None = None
    if _carries_condition:
        # Evict BEFORE the write: no trigger lookup may reach a draining
        # adapter while the config mutates underneath it (the service's
        # §5.2 discipline).
        _evict_error = await _evict_schedule_adapter(manager, schedule_id)

    # Update source config using repository
    updated = await asyncio.to_thread(
        manager._source_repository.update_source_config,
        source_id=schedule_id,
        source_type=existing.source_type,
        name=updated_name,
        config=updated_config,
        credentials=existing.credentials,
        enabled=existing.enabled,
    )

    # ── R3: rebuild + register + start (the new condition must reach the
    # RUNNING adapter) — and REPORT the outcome ──────────────────────────
    rearm_status = REARM_NOT_APPLICABLE
    rearm_detail: str | None = (
        "the request carried no condition — no re-arm was needed"
    )
    last_rearmed_at: str | None = None
    if _carries_condition:
        (
            rearm_status,
            rearm_detail,
            last_rearmed_at,
        ) = await _rearm_schedule_adapter(
            manager, schedule_id, updated, evict_error=_evict_error
        )
        # MA-2: the echo must reflect the POST-RE-ARM row — the re-arm
        # writes the adapter status (starting/running) in its own session,
        # so ``updated`` is a STALE snapshot.
        try:
            refreshed = await asyncio.to_thread(
                manager._source_repository.get_source_config, schedule_id
            )
        except Exception as exc:  # noqa: BLE001 — a stale echo beats a 500
            refreshed = None
            logger.debug("schedules: post-re-arm re-read failed (%s)", exc)
        if refreshed is not None:
            updated = refreshed

    # Calculate next_run_at from the STORED config (the one authoritative
    # source on EVERY surface — no adapter fallback).
    row_enabled = (
        getattr(updated, "enabled", None)
        if getattr(updated, "enabled", None) is not None
        else existing.enabled
    )
    row_status = getattr(updated, "status", None) or existing.status
    next_local, next_utc, _tz_warning = row_next_run(
        updated.config or {},
        enabled=row_enabled,
        status=row_status,
    )
    next_run_at = parse_utc_datetime(next_utc) if next_utc else None

    # Get last_run_at from latest execution record
    #
    # ASSUMPTION (execution-receipt contract): last-fire and status are
    # rendered from ``schedule_executions`` as stored; outcome-truth is
    # owned by the execution-receipt lane (job d271db9d) — until that
    # lands, ``last_execution_status`` is NOT evidence that a turn ran.
    last_run_at = None
    last_execution_status = None
    try:
        latest_execution = manager._source_repository.get_latest_execution(schedule_id)
        if latest_execution:
            last_run_at = parse_utc_datetime(latest_execution.triggered_at)
            last_execution_status = getattr(latest_execution, "status", None)
    except Exception as e:
        logger.debug(f"Failed to get last_run_at: {e}")

    view = listing_view(updated.config)

    return ScheduleInfo(
        id=updated.source_id,
        name=updated.name,
        # R1 (2026-10-11 merge gate): mask the RESPONSE like every other
        # read-back — the sibling-verb defeat of the M-2 GET mask. The
        # PUT handler legitimately touches the persisted plaintext
        # internally (sentinel round-trip above), but the serialized
        # ScheduleInfo must carry the WEBHOOK_SECRET_MASK sentinel, not
        # the secret (ML-3 write-only discipline).
        config=_mask_source_config(updated.config),
        status=SourceStatus(updated.status),
        created_at=parse_utc_datetime(updated.created_at),
        updated_at=parse_utc_datetime(updated.updated_at),
        last_run_at=last_run_at,
        next_run_at=next_run_at,
        recurrence=view["recurrence"],
        window=view["window"],
        project_id=view["project_id"],
        last_execution_status=last_execution_status,
        enabled=bool(row_enabled),
        armed=is_armed(row_enabled, row_status),
        owner=owner_class(updated),
        system_key=system_key_of(updated),
        condition_summary=condition_summary(
            (updated.config or {}).get("condition"),
            metric=(updated.config or {}).get("metric"),
        ),
        # R1 — the write receipt NAMES THE TIER the condition landed in.
        condition_tier=(
            condition_tier_note(owner_class(updated)) if _carries_condition else None
        ),
        # R2 — the write receipt carries the RE-ARM OUTCOME (three states
        # plus "not_applicable"), never a boolean that silently lies.
        rearm_status=rearm_status,
        rearm_detail=rearm_detail,
        # "last re-armed at <ts>" — the TIME OF THE RE-ARM (None when no
        # re-arm happened).  NOT persisted into the row's config (on a
        # system row such a key is outside the registry's drift contract
        # and the boot seeder would REPAIR IT AWAY).
        last_rearmed_at=last_rearmed_at,
        # LEG (i) — the projection must stop lying: a system-owned row's
        # condition is CODE-OWNED, and the owner is NAMED.
        condition_code_owned=(
            bool(system_key_of(updated))
            and (updated.config or {}).get("condition") is not None
        ),
        condition_code_owner=(
            condition_code_owner(system_key_of(updated))
            if (
                system_key_of(updated)
                and (updated.config or {}).get("condition") is not None
            )
            else None
        ),
    )


# POST /schedules/{schedule_id}/trigger - Manually trigger a schedule
@router.post("/{schedule_id}/trigger", response_model=ScheduleTriggerResponse)
async def trigger_schedule(schedule_id: str, request: Request):
    """Manually trigger a scheduled job.
    
    Triggers the schedule immediately, regardless of its configured schedule.
    """
    from daemon.sources.base import SourceConfig

    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")

    # Check source exists and is a scheduler
    source = await asyncio.to_thread(manager._source_repository.get_source_config, schedule_id)
    if not source:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_NOT_FOUND,
                message=f"Schedule not found: {schedule_id}"
            ).model_dump()
        )

    if source.source_type != "scheduler":
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.INVALID_REQUEST,
                message=f"Source {schedule_id} is not a scheduler (type: {source.source_type})"
            ).model_dump()
        )

    # Round-5 fix: cancel is TERMINAL (ADR-005/007). POST /trigger must
    # not fire on a cancelled row — cancel_schedule evicts the adapter
    # (seam-2 invariant), so the registry.get() below would return None
    # and the route would 503 (adapter-not-running) instead of the
    # semantically correct 409. Make the gate explicit so callers
    # (retry middleware, web-UI "run now" button hidden-state-survival
    # check) treat trigger-of-cancelled identically to start-of-cancelled
    # and cancel-of-cancelled. Mirrors the landed POST /start 409 (commit
    # 2e7c5288, schedules.py:516) — same error code, same HTTP status.
    # Gate sits AFTER get-or-404 (unknown ids still 404) and AFTER
    # source_type check (non-scheduler rows still 400).
    if source.status == SourceStatus.cancelled.value:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "SCHEDULE_ALREADY_CANCELLED",
                "message": f"Schedule {schedule_id} is cancelled and cannot be triggered (cancel is terminal)",
            },
        )

    # A4 (system-schedule-row-class): a SYSTEM row's manual trigger is
    # ALLOWED, but it MUST route through the SAME pre_dispatch fence path an
    # automatic fire uses — the owning service's ``run_now()`` (fresh tick ->
    # evaluator -> follow_through -> Fences.pre_dispatch -> dispatch). It is
    # CALLED, never reimplemented: rule 6 (one lane / 24 h / population),
    # rule 3 (in-flight census), the post-void backoff, class admissibility
    # and rule 5's always-report receipt run INSIDE the owner. THE DAEMON
    # EVALUATOR IS THE ONLY AUTHORISER — a run with no sustained verdict
    # dispatches nothing.
    #
    # EVERY fence refusal reaches the wire as a TYPED code + message in the
    # same envelope shape the FE parses (``extractApiErrorCode`` /
    # ``extractApiErrorMessage``): caller-not-permitted -> 403, every other
    # refusal (lane in flight / 24h window / backoff / not authorised /
    # degraded / unavailable / generic fence) -> 409. ``legacy_code`` keeps
    # the historical SYSTEM_OWNED literal as an alias.
    if is_system_row(source):
        try:
            outcome = await manager.scheduling_service.run_schedule_now(
                schedule_id,
                caller_instance_id="",
                caller_agent_id="",  # REST operator path: no agent identity
                reason="REST /trigger",
            )
        except SystemOwnedScheduleError as exc:
            code = getattr(exc, "code", None) or "SCHEDULE_SYSTEM_OWNED"
            status = (
                403
                if code == "SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED"
                else 409
            )
            raise HTTPException(
                status_code=status,
                detail={
                    "code": code,
                    "legacy_code": "SCHEDULE_SYSTEM_OWNED",
                    "verb": getattr(exc, "verb", None),
                    "message": str(exc),
                },
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=503,
                detail=ErrorResponse(
                    code=ErrorCodes.INTERNAL_ERROR,
                    message=f"Failed to trigger schedule: {exc}",
                ).model_dump(),
            )
        return ScheduleTriggerResponse(
            execution_id=str(
                (outcome or {}).get("execution_id")
                or (outcome or {}).get("lane_ref")
                or ""
            ),
            schedule_id=schedule_id,
            message=(
                "System schedule run-now dispatched through the owning "
                "service's fence path"
                if (outcome or {}).get("dispatched")
                else "System schedule run-now completed (nothing dispatched)"
            ),
        )

    # Check if registry has the source
    if not manager.source_registry:
        raise HTTPException(
            status_code=503,
            detail=ErrorResponse(
                code=ErrorCodes.INTERNAL_ERROR,
                message="Source registry not available"
            ).model_dump()
        )
    
    adapter = manager.source_registry.get(schedule_id)
    if not adapter:
        raise HTTPException(
            status_code=503,
            detail=ErrorResponse(
                code=ErrorCodes.INTERNAL_ERROR,
                message=f"Schedule adapter not running: {schedule_id}"
            ).model_dump()
        )
    
    # Trigger the schedule
    try:
        execution_id = await adapter.manual_trigger()
        # Note: Execution is recorded by the scheduler's execution_callback,
        # not here, to avoid duplicate records
        
        return ScheduleTriggerResponse(
            execution_id=execution_id,
            schedule_id=schedule_id,
            message="Schedule triggered successfully"
        )
    except Exception as e:
        logger.error(f"Failed to trigger schedule {schedule_id}: {e}")
        raise HTTPException(
            status_code=500,
            detail=ErrorResponse(
                code=ErrorCodes.INTERNAL_ERROR,
                message=f"Failed to trigger schedule: {str(e)}"
            ).model_dump()
        )


# POST /schedules/{schedule_id}/start - Start a scheduler
@router.post("/{schedule_id}/start", response_model=SourceActionResponse)
async def start_schedule(schedule_id: str, request: Request):
    """Start a scheduler source."""
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")

    # Check source exists
    source = await asyncio.to_thread(manager._source_repository.get_source_config, schedule_id)
    if not source:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_NOT_FOUND,
                message=f"Schedule not found: {schedule_id}"
            ).model_dump()
        )
    
    # Verify it's a scheduler source
    if source.source_type != "scheduler":
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.INVALID_REQUEST,
                message=f"Source {schedule_id} is not a scheduler (type: {source.source_type})"
            ).model_dump()
        )

    # Round-5 fix: cancel is TERMINAL (ADR-005/007). POST /start must not
    # resurrect a cancelled row — cancel_schedule evicts the adapter
    # (seam-2 invariant), so without this gate the rebuild branch below
    # always fires: _create_adapter_from_config (ignores status) → register
    # → start_adapter persists STARTING→RUNNING, erasing the terminal
    # 'cancelled' status in the DB (the row becomes boot-startable again,
    # violating the "never fires again, not after a daemon restart" tools_note
    # contract). Mirrors DELETE /schedules/{id} cancel-already-cancelled
    # mapping at :284 — same error code, same HTTP status, so callers
    # (web-UI "start" button hidden-state-survival check, retry middleware)
    # treat start-of-cancelled identically to double-cancel. Gate sits
    # AFTER the get-or-404 (unknown ids still 404) and source_type check
    # (non-scheduler rows still 400 INVALID_REQUEST).
    if source.status == SourceStatus.cancelled.value:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "SCHEDULE_ALREADY_CANCELLED",
                "message": f"Schedule {schedule_id} is cancelled and cannot be started (cancel is terminal)",
            },
        )

    # A2 (system-schedule-row-class): a SYSTEM row must NOT be started by an
    # ordinary caller either — starting/arming a protected lane's adapter is
    # a lifecycle mutation, refused by the row-class chokepoint (the typed
    # reason code rides ``reason_code``; default-REFUSE, the operator env is
    # the only override).
    try:
        assert_system_owned_writable(source, operation="rest-start", verb=VERB_START)
    except SystemOwnedScheduleError as exc:
        raise HTTPException(
            status_code=403,
            detail={
                "code": getattr(exc, "code", None) or "SCHEDULE_SYSTEM_OWNED",
                "legacy_code": "SCHEDULE_SYSTEM_OWNED",
                "verb": getattr(exc, "verb", None),
                "message": str(exc),
            },
        )

    # Start the scheduler adapter
    try:
        # Round-2 fix: scheduler adapters are constructed ONLY at boot
        # (registry.start_all at daemon/sources/registry.py:208-215). The
        # /sources/{id}/start route rejects schedulers (sources.py:364/:465),
        # so there is no other register site. After stop_adapter evicts
        # (seam-2 invariant, registry.py:578), the registry has no adapter
        # for this id. We must rebuild from the fresh DB row before calling
        # start_adapter — otherwise start_adapter returns False, the route
        # falls through to ``status = adapter.status if adapter else None``,
        # SourceActionResponse(status=None, ...) is rejected by pydantic
        # (source.py:181-183), and EVERY same-session pause→resume returns
        # HTTP 500. The same rebuild branch heals resume-after-restart for
        # schedulers that were persisted as 'stopped' at boot (boot-skip at
        # registry.py:201-203) — pre-existing breakage, fixed here for free.
        if manager.source_registry:
            existing_adapter = manager.source_registry.get(schedule_id)
            if existing_adapter is None:
                # Re-load the persisted config (already validated above;
                # re-use the `source` row we fetched at :259).
                adapter = await manager.source_registry._create_adapter_from_config(source)
                if adapter is None:
                    raise HTTPException(
                        status_code=500,
                        detail=ErrorResponse(
                            code=ErrorCodes.INTERNAL_ERROR,
                            message=f"Failed to build scheduler adapter for: {schedule_id} (unsupported type)"
                        ).model_dump()
                    )
                manager.source_registry.register(adapter)

        started = await manager.source_registry.start_adapter(schedule_id)
        if not started:
            # Surface the registry-level failure instead of constructing
            # SourceActionResponse(status=None, ...) which pydantic would
            # reject — that was the round-2 500-on-resume regression.
            raise HTTPException(
                status_code=500,
                detail=ErrorResponse(
                    code=ErrorCodes.INTERNAL_ERROR,
                    message=f"Failed to start scheduler adapter: {schedule_id}"
                ).model_dump()
            )
        adapter = manager.source_registry.get(schedule_id)
        status = adapter.status if adapter else SourceStatus.running
        return SourceActionResponse(
            source_id=schedule_id,
            status=status,
            message=f"Scheduler {schedule_id} started successfully"
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to start scheduler {schedule_id}: {e}")
        raise HTTPException(
            status_code=500,
            detail=ErrorResponse(
                code=ErrorCodes.INTERNAL_ERROR,
                message=f"Failed to start scheduler: {str(e)}"
            ).model_dump()
        )


# POST /schedules/{schedule_id}/stop - Stop a scheduler
@router.post("/{schedule_id}/stop", response_model=SourceActionResponse)
async def stop_schedule(schedule_id: str, request: Request):
    """Stop a scheduler source."""
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")

    # Check source exists
    source = await asyncio.to_thread(manager._source_repository.get_source_config, schedule_id)
    if not source:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_NOT_FOUND,
                message=f"Schedule not found: {schedule_id}"
            ).model_dump()
        )
    
    # Verify it's a scheduler source
    if source.source_type != "scheduler":
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.INVALID_REQUEST,
                message=f"Source {schedule_id} is not a scheduler (type: {source.source_type})"
            ).model_dump()
        )

    # Round-5 fix: cancel is TERMINAL (ADR-005/007). POST /stop must
    # not re-run on a cancelled row — cancel_schedule evicts the adapter
    # (seam-2 invariant), so stop_adapter would be a registry-level
    # no-op (or "unknown source" error) on a terminal row. Make the gate
    # explicit so callers (retry middleware, web-UI pause/stop button)
    # treat stop-of-cancelled identically to start-of-cancelled. Mirrors
    # the landed POST /start 409 (commit 2e7c5288, schedules.py:516) —
    # same error code, same HTTP status. Gate sits AFTER get-or-404
    # (unknown ids still 404) and AFTER source_type check (non-scheduler
    # rows still 400).
    if source.status == SourceStatus.cancelled.value:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "SCHEDULE_ALREADY_CANCELLED",
                "message": f"Schedule {schedule_id} is cancelled and cannot be stopped (cancel is terminal)",
            },
        )

    # C2/A1: a SYSTEM row cannot be stopped by an ordinary caller — stopping
    # the disk-watchdog backstop silences the protected hourly lane.
    # Default-REFUSE (the operator override is the daemon env); the typed
    # reason code rides ``reason_code``.
    try:
        assert_system_owned_writable(source, operation="rest-stop", verb=VERB_STOP)
    except SystemOwnedScheduleError as exc:
        raise HTTPException(
            status_code=403,
            detail={
                "code": getattr(exc, "code", None) or "SCHEDULE_SYSTEM_OWNED",
                "legacy_code": "SCHEDULE_SYSTEM_OWNED",
                "verb": getattr(exc, "verb", None),
                "message": str(exc),
            },
        )

    # Stop the scheduler adapter
    try:
        await manager.source_registry.stop_adapter(schedule_id)
        return SourceActionResponse(
            source_id=schedule_id,
            status=SourceStatus.stopped,
            message=f"Scheduler {schedule_id} stopped successfully"
        )
    except Exception as e:
        logger.error(f"Failed to stop scheduler {schedule_id}: {e}")
        raise HTTPException(
            status_code=500,
            detail=ErrorResponse(
                code=ErrorCodes.INTERNAL_ERROR,
                message=f"Failed to stop scheduler: {str(e)}"
            ).model_dump()
        )


# GET /schedules/{schedule_id}/executions - Get execution history
@router.get("/{schedule_id}/executions", response_model=ScheduleExecutionListResponse)
async def get_schedule_executions(
    schedule_id: str,
    request: Request,
    limit: int = DEFAULT_SCHEDULE_EXECUTIONS_LIMIT,  # 100
    offset: int = 0
):
    """Get execution history for a scheduled job.
    
    Args:
        schedule_id: The schedule to get executions for.
        limit: Maximum number of executions to return (default: 100).
        offset: Number of executions to skip (default: 0).
    """
    manager = _get_manager(request)
    
    # Check source exists and is a scheduler
    source = await asyncio.to_thread(manager._source_repository.get_source_config, schedule_id)
    if not source:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_NOT_FOUND,
                message=f"Schedule not found: {schedule_id}"
            ).model_dump()
        )
    
    if source.source_type != "scheduler":
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.INVALID_REQUEST,
                message=f"Source {schedule_id} is not a scheduler (type: {source.source_type})"
            ).model_dump()
        )
    
    # Input validation
    limit = max(1, min(limit, MAX_SCHEDULE_EXECUTION_LIMIT))  # Clamp to 1-MAX_SCHEDULE_EXECUTION_LIMIT
    offset = max(0, offset)  # Ensure non-negative
    
    # Get executions from repository
    executions_data = await asyncio.to_thread(
        manager._source_repository.list_schedule_executions,
        schedule_id=schedule_id,
        limit=limit,
        offset=offset
    )
    
    # Get total count (approximate - using len for now)
    # For accurate total, we'd need a count method in the repository
    total = len(executions_data)
    
    executions = []
    for exec_data in executions_data:
        executions.append(ScheduleExecutionInfo(
            execution_id=exec_data.execution_id,
            schedule_id=exec_data.schedule_id,
            triggered_at=parse_utc_datetime(exec_data.triggered_at),
            instance_id=exec_data.instance_id,
            status=exec_data.status,
            error_message=exec_data.error_message,
            completed_at=parse_utc_datetime(exec_data.completed_at),
        ))
    
    return ScheduleExecutionListResponse(
        executions=executions,
        total=total
    )
