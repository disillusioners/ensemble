"""Source Management API endpoints."""

import asyncio
import json
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from daemon.models import (
    DeleteResponse,
    ErrorCodes,
    ErrorResponse,
    SourceActionResponse,
    SourceCreate,
    SourceInfo,
    SourceListResponse,
    SourceStatus,
    SourceTestRequest,
    SourceTestResponse,
    SourceType,
    SourceUpdate,
)
from daemon.auth.decorators import scope_required
from daemon.constants import (
    CHAT_SOURCE_PREFIXES,
    MAX_CREDENTIALS_SIZE,
    SOURCE_LIST_HARD_MAX,
)
from daemon.routers.schemas import JobValidationError
from daemon.utils import parse_utc_datetime, validate_instance_mode
from daemon.services.scheduling_service import (
    SystemOwnedScheduleError,
    _is_system_owned,
    assert_system_owned_writable,
)
from daemon.services.schedule_row_class import (
    VERB_CONFIG_REPLACE,
    VERB_ENABLE_DISABLE,
    VERB_UPDATE,
    is_system_row,
)

logger = logging.getLogger(__name__)

# Create router with /sources prefix
router = APIRouter(prefix="/sources", tags=["sources"])


def _get_manager(request: Request) -> Any:
    """Get the InstanceManager from app state."""
    return request.app.state.manager


def _get_credential_manager(request: Request) -> Any:
    """Get the CredentialManager from app state."""
    return request.app.state.credential_manager


async def _reject_scheduler_lifecycle(source_id: str, manager: Any, hint: str | None = None) -> None:
    """Raise error if source is a scheduler type.
    
    Scheduler sources manage their own lifecycle automatically and cannot be
    controlled via API. This helper checks if a source is a scheduler and
    raises an HTTPException if so.
    
    Args:
        source_id: The source ID to check.
        manager: The InstanceManager instance.
        hint: Optional extra sentence appended to the message pointing at
            the correct route (ADR-012 — used by the DELETE guard to point
            at ``DELETE /api/schedules/{id}``; start/stop omit it).
        
    Raises:
        HTTPException: If the source is a scheduler type.
    """
    source = await asyncio.to_thread(manager._source_repository.get_source_config, source_id)
    if source and source.source_type == "scheduler":
        message = "Scheduler sources manage their own lifecycle and cannot be controlled via API."
        if hint:
            message = f"{message} {hint}"
        raise HTTPException(
            status_code=400,
            detail={
                "code": "SCHEDULER_SOURCE_UPDATE_NOT_ALLOWED",
                "message": message
            }
        )


WEBHOOK_SECRET_MASK = "********"

# ML-3 (OAuth2 phase-3 rider, user instruction): `webhook_secret` rides
# the generic config column and was returned IN PLAINTEXT on every
# GET /api/sources* response (pre-existing exposure — [REQ] §5.0 row 2
# risk ML-3). Read-side masking below replaces the value with the mask
# sentinel on every serialized response.
#
# Round-trip guard: the PUT path treats an incoming webhook_secret that
# EQUALS the mask sentinel as "unchanged" (keeps the stored value) —
# without this, a client that GETs and PUTs back the whole object would
# silently overwrite the real secret with the mask.


def _mask_source_config(config: dict | None) -> dict:
    """Return a copy of ``config`` with ``webhook_secret`` masked."""
    if not config:
        return dict(config or {})
    masked = dict(config)
    secret = masked.get("webhook_secret")
    if isinstance(secret, str) and secret:
        masked["webhook_secret"] = WEBHOOK_SECRET_MASK
    return masked


def _source_to_info(source) -> SourceInfo:
    """Convert source config to SourceInfo response model.

    ML-3: ``webhook_secret`` is masked in the serialized config — the
    plaintext value is write-only through this API (set it via POST/PUT
    with a real value; read-backs carry the mask sentinel).
    """
    return SourceInfo(
        source_id=source.source_id,
        source_type=SourceType(source.source_type),
        name=source.name,
        config=_mask_source_config(source.config),
        enabled=source.enabled,
        autostart=getattr(source, "autostart", True),
        status=SourceStatus(source.status),
        error_message=source.error_message,
        created_at=parse_utc_datetime(source.created_at),
        updated_at=parse_utc_datetime(source.updated_at),
        has_credentials=bool(source.credentials),
    )


# ==================== Endpoints ====================


@router.get("", response_model=SourceListResponse, dependencies=[scope_required("sources:write")])
async def list_sources(
    request: Request,
    limit: int | None = Query(default=None, ge=1, description="Page size; clamped to the hard max when larger"),
    offset: int = Query(default=0, ge=0, description="Rows to skip before the first returned row"),
):
    """List all configured message sources.

    Correctness first: the DEFAULT call (no params) returns every source
    up to ``SOURCE_LIST_HARD_MAX`` — nothing is hidden by a silent page
    cap (wi-b97ec302: >100 newer inert rows evicted the oldest chat rows
    from the old implicit 100-row page). Ordering is stable
    (``created_at DESC``). ``total`` always carries the UNTRUNCATED row
    count, so ``len(sources) < total`` reveals truncation.

    Pagination: explicit ``limit``/``offset`` page the same ordering. A
    ``limit`` above ``SOURCE_LIST_HARD_MAX`` is CLAMPED to the hard max
    (deliberate choice over 422: with ``total`` in the response a clamp
    can never silently hide rows; structural errors — ``limit < 1``,
    ``offset < 0`` — are 422 via query validation).
    """
    manager = _get_manager(request)
    repo = manager._source_repository
    effective_limit = SOURCE_LIST_HARD_MAX if limit is None else min(limit, SOURCE_LIST_HARD_MAX)
    sources_data, total = await asyncio.gather(
        asyncio.to_thread(repo.list_source_configs, None, None, effective_limit, offset),
        asyncio.to_thread(repo.count_source_configs),
    )
    sources = [_source_to_info(src) for src in sources_data]
    return SourceListResponse(sources=sources, total=total)


@router.post("", response_model=SourceInfo, status_code=201, dependencies=[scope_required("sources:write")])
async def create_source(source_create: SourceCreate, request: Request):
    """Create a new message source."""
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")
    credential_manager = _get_credential_manager(request)
    
    # Check if source already exists
    existing = await asyncio.to_thread(manager._source_repository.get_source_config, source_create.source_id)
    if existing:
        raise HTTPException(
            status_code=409,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_ALREADY_EXISTS,
                message=f"Source already exists: {source_create.source_id}"
            ).model_dump()
        )
    
    # Validate source type is supported
    supported_types = {"telegram", "webhook", "whatsapp", "discord", "scheduler", "slack"}
    if source_create.source_type.value not in supported_types:
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_TYPE_NOT_SUPPORTED,
                message=f"Source type not supported: {source_create.source_type}. Supported: {supported_types}"
            ).model_dump()
        )
    
    # Chat-source registration validator (chat-source-worker-lane,
    # D10.1 architect amendment A7.2 — closes the OPERATOR vector the
    # HTTP /jobs gate cannot reach).
    #
    # TRUE behavior (this validator enforces an EXACT-CASE match between
    # ``source_id`` and the chat type id; the validator does NOT
    # normalize operator input):
    #
    #   * Validation (line below): case-SENSITIVE equality —
    #     ``source_id != source_type.value`` ⇒ 422. Any case-variant
    #     operator input (``"Telegram"``, ``"TELEGRAM"``, ``"slack:"``)
    #     is REJECTED at registration time.
    #   * Mint (``daemon/sources/registry.py:857``):
    #     ``f"{source_id}:{external_user_id}"`` uses the RAW
    #     ``source_id`` verbatim — there is NO normalization seam
    #     between this validator and the mint. An exact-case
    #     ``source_id="telegram"`` mints ``telegram:<user>`` rows that
    #     match the case-SENSITIVE lane predicate (``LIKE 'telegram:%'``
    #     over ``CHAT_SOURCE_PREFIXES`` — lowercase prefixes only).
    #   * Mint site and lane predicate are case-SENSITIVE by design
    #     and remain UNCHANGED. The validator is the single point
    #     where case is enforced — operators MUST supply the canonical
    #     lowercase type id at registration (the chat adapter types
    #     accept no other case).
    #
    # The chat TYPE-name set is DERIVED from ``CHAT_SOURCE_PREFIXES``
    # (colon stripped) — a literal ``{"telegram", "slack", "discord"}``
    # here would fork the membership the 5-pin pattern exists to
    # prevent. String membership via ``.value`` (approver note (n)):
    # ``SourceType`` is a ``str`` Enum, but ``.value`` comparison is
    # the safe form regardless of Pydantic coercion semantics.
    #
    # Deliberate scope decision (A7.2): operators needing custom
    # source_ids use a non-chat adapter type. Forward-looking gate
    # only — pre-existing misconfigured sources pass silently until
    # re-registered (audit WARNING is a P3 follow-up). Envelope: the
    # SAME ``JobValidationError`` shape the /api/jobs forged-source
    # gates use (jobs_crud.py ``is_reserved_source`` /
    # ``is_chat_source`` gates) so validation failures look identical
    # to operators across both surfaces.
    chat_source_types = {prefix.rstrip(":") for prefix in CHAT_SOURCE_PREFIXES}
    if source_create.source_type.value in chat_source_types:
        if source_create.source_id != source_create.source_type.value:
            raise HTTPException(
                status_code=422,
                detail=JobValidationError(
                    error="Validation Error",
                    details=[
                        {
                            "field": "source_id",
                            "message": (
                                f"For source_type '{source_create.source_type.value}' "
                                "the source_id must exactly equal the type name "
                                "(case-sensitive, lowercase) so adapter messages "
                                "mint into the chat lane "
                                f"(got '{source_create.source_id}'). "
                                "Operators needing a custom source_id "
                                "must use a non-chat adapter type."
                            ),
                        }
                    ],
                ).model_dump(),
            )
    
    # For scheduler sources, validate instance_mode in config
    instance_mode = source_create.config.get("instance_mode")
    validated = validate_instance_mode(
        instance_mode=instance_mode,
        config=source_create.config
    )
    final_config = {**source_create.config, **validated}

    # C2/B1-R2: ``config.system_key`` is the SYSTEM identity of a
    # daemon-minted row (the disk-watchdog backstop). It is NEVER a
    # caller-writable key — a foreign row carrying it could impersonate
    # (or shadow) the protected identity. Refuse outright.
    if "system_key" in final_config:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "SYSTEM_KEY_RESERVED",
                "message": (
                    "config.system_key is reserved for daemon-internal "
                    "writers; it cannot be set through the sources API."
                ),
            },
        )
    
    # If instance_mode is reuse_instance, enforce max_concurrent = 1
    if final_config.get("instance_mode") == "reuse_instance":
        current_max = final_config.get("max_concurrent")
        if current_max is not None and current_max != 1:
            logger.info(f"Adjusting max_concurrent from {current_max} to 1 for reuse_instance mode")
            final_config["max_concurrent"] = 1
    
    # Validate and encrypt credentials
    credentials_json = None
    if source_create.credentials:
        # Validate credentials size
        cred_str = json.dumps(source_create.credentials)
        if len(cred_str) > MAX_CREDENTIALS_SIZE:
            raise HTTPException(
                status_code=400,
                detail=ErrorResponse(
                    code=ErrorCodes.INVALID_REQUEST,
                    message=f"Credentials too large (max {MAX_CREDENTIALS_SIZE} bytes)"
                ).model_dump()
            )
        credentials_json = credential_manager.encrypt(source_create.credentials)
    
    # Create source config using repository
    source = await asyncio.to_thread(
        manager._source_repository.create_source_config,
        source_type=source_create.source_type.value,
        name=source_create.name,
        config=final_config,
        credentials=credentials_json,
        enabled=source_create.enabled,
        autostart=source_create.autostart,
        source_id=source_create.source_id,
    )
    
    # Auto-start enabled sources (start adapter immediately for running daemon)
    if source.enabled:
        try:
            await manager.source_registry.start_adapter(source.source_id)
        except Exception as e:
            logger.warning(f"Failed to auto-start source {source.source_id}: {e}")
    
    return _source_to_info(source)


@router.post("/test", response_model=SourceTestResponse, dependencies=[scope_required("sources:write")])
async def test_source(test_request: SourceTestRequest):
    """Test a source configuration without saving it.
    
    Validates credentials by attempting to connect to the external service.
    """
    from daemon.sources.base import SourceConfig
    
    # Create a temporary config for testing
    temp_config = SourceConfig(
        source_id="test",
        source_type=test_request.source_type.value,
        name="Test",
        config=test_request.config,
        credentials=test_request.credentials,
        enabled=True,
    )
    
    # Get the appropriate adapter class
    if test_request.source_type == SourceType.telegram:
        from daemon.sources.adapters.telegram import TelegramAdapter
        success, message = await TelegramAdapter.test_connection(temp_config)
    elif test_request.source_type == SourceType.webhook:
        # Webhook doesn't require external connection test
        success, message = True, "Webhook sources don't require connection testing"
    elif test_request.source_type == SourceType.whatsapp:
        # WhatsApp not implemented yet
        success, message = False, "WhatsApp adapter not yet implemented"
    elif test_request.source_type == SourceType.discord:
        from daemon.sources.adapters.discord import DiscordAdapter
        success, message = await DiscordAdapter.test_connection(temp_config)
    elif test_request.source_type == SourceType.scheduler:
        # Scheduler doesn't require external connection test
        success, message = True, "Scheduler sources don't require connection testing"
    elif test_request.source_type == SourceType.slack:
        from daemon.sources.adapters.slack import SlackAdapter
        success, message = await SlackAdapter.test_connection(temp_config)
    else:
        success, message = False, f"Unknown source type: {test_request.source_type}"
    
    return SourceTestResponse(success=success, message=message)


@router.get("/{source_id}", response_model=SourceInfo, dependencies=[scope_required("sources:write")])
async def get_source(source_id: str, request: Request):
    """Get a specific message source."""
    manager = _get_manager(request)
    
    source = await asyncio.to_thread(manager._source_repository.get_source_config, source_id)
    if not source:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_NOT_FOUND,
                message=f"Source not found: {source_id}"
            ).model_dump()
        )
    
    return _source_to_info(source)


@router.put("/{source_id}", response_model=SourceInfo, dependencies=[scope_required("sources:write")])
async def update_source(source_id: str, source_update: SourceUpdate, request: Request):
    """Update a message source configuration."""
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")
    credential_manager = _get_credential_manager(request)
    
    existing = await asyncio.to_thread(manager._source_repository.get_source_config, source_id)
    if not existing:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_NOT_FOUND,
                message=f"Source not found: {source_id}"
            ).model_dump()
        )
    
    # Scheduler sources cannot be enabled/disabled
    if existing.source_type == "scheduler" and source_update.enabled is not None:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "SCHEDULER_SOURCE_UPDATE_NOT_ALLOWED",
                "message": "Scheduler sources manage their own lifecycle and cannot be controlled via API."
            }
        )
    
    # C2/B1-R2 + A2 (system-schedule-row-class): the row-class guard. A
    # daemon-minted protected row must not be re-targeted through the
    # generic sources API: name / config / autostart writes AND the
    # enable/disable toggle are REFUSED with the TYPED verb-family reason
    # code (``enabled`` was previously NOT in ``guarded_fields`` — the
    # ``scheduler`` type check above happens to cover scheduler rows, but a
    # system row of another type would have slipped through). The legacy
    # SYSTEM_OWNED string survives as ``legacy_code``; the ONE operator-only
    # env override is honoured inside the chokepoint.
    sensitive_fields = {
        "name": VERB_UPDATE,
        "config": VERB_CONFIG_REPLACE,
        "autostart": VERB_UPDATE,
        "enabled": VERB_ENABLE_DISABLE,
    }
    touched_fields = [
        field
        for field, value in (
            ("name", source_update.name),
            ("config", source_update.config),
            ("autostart", source_update.autostart),
            ("enabled", source_update.enabled),
        )
        if value is not None
    ]
    if touched_fields and is_system_row(existing):
        # config wins the verb when it rides the request (the broader
        # replace); otherwise the first touched field's verb.
        verb = (
            VERB_CONFIG_REPLACE
            if "config" in touched_fields
            else sensitive_fields[touched_fields[0]]
        )
        try:
            assert_system_owned_writable(
                existing,
                operation="rest-update:" + ",".join(touched_fields),
                verb=verb,
            )
        except SystemOwnedScheduleError as exc:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": getattr(exc, "code", None) or "SYSTEM_OWNED_WRITE_REFUSED",
                    "legacy_code": "SYSTEM_OWNED_WRITE_REFUSED",
                    "verb": getattr(exc, "verb", None),
                    "message": str(exc),
                },
            )

    # Merge updates
    updated_name = source_update.name if source_update.name is not None else existing.name
    updated_config = source_update.config if source_update.config is not None else existing.config
    # ML-3 round-trip guard: a config echoed back from a GET response
    # carries the mask sentinel in webhook_secret — keep the stored
    # value instead of persisting the mask over the real secret.
    if isinstance(updated_config, dict):
        stored_secret = (existing.config or {}).get("webhook_secret")
        if (
            updated_config.get("webhook_secret") == WEBHOOK_SECRET_MASK
            and stored_secret
        ):
            updated_config = {
                **updated_config,
                "webhook_secret": stored_secret,
            }

    # C2/B1-R2 + B1 (system-schedule-row-class): never let a generic update
    # INJECT or CHANGE the system identity key on ANY row (a foreign row
    # carrying system_key could be mistaken for the protected backstop). An
    # unchanged echo is a no-op and stays allowed (GET->PUT round-trips
    # survive). The adjudication is the SHARED helper (the schedules PUT
    # calls the same one); this route keeps its historical literal as the
    # ``legacy_code`` alias.
    from daemon.services.schedule_row_class import (
        assert_config_not_promoting_system,
        strip_reserved_config_keys,
    )

    if isinstance(updated_config, dict):
        try:
            assert_config_not_promoting_system(
                updated_config,
                (existing.config or {}).get("system_key")
                if isinstance(existing.config, dict)
                else None,
                surface="PUT /api/sources/{id}",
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
        strip_reserved_config_keys(updated_config)
    updated_enabled = source_update.enabled if source_update.enabled is not None else existing.enabled
    updated_autostart = source_update.autostart if source_update.autostart is not None else getattr(existing, "autostart", True)
    
    # Handle credentials separately (dict from request vs encrypted string from DB)
    credentials_json = None
    if source_update.credentials is not None:
        # New credentials provided - validate and encrypt
        if source_update.credentials:  # Non-empty dict
            cred_str = json.dumps(source_update.credentials)
            if len(cred_str) > MAX_CREDENTIALS_SIZE:
                raise HTTPException(
                    status_code=400,
                    detail=ErrorResponse(
                        code=ErrorCodes.INVALID_REQUEST,
                        message=f"Credentials too large (max {MAX_CREDENTIALS_SIZE} bytes)"
                    ).model_dump()
                )
            credentials_json = credential_manager.encrypt(source_update.credentials)
        # else: empty dict means clear credentials (credentials_json stays None)
    else:
        # Keep existing encrypted credentials
        credentials_json = existing.credentials
    
    # Update source config using repository
    updated = await asyncio.to_thread(
        manager._source_repository.update_source_config,
        source_id=source_id,
        source_type=existing.source_type,
        name=updated_name,
        config=updated_config,
        credentials=credentials_json,
        enabled=updated_enabled,
        autostart=updated_autostart,
    )
    if updated is None:
        # Leader-authorized fence carve-out (source-gc, W7 follow-up):
        # update_source_config returns None when the row vanished during
        # the update (concurrent delete; StaleDataError -> None). Mirror
        # the house 404 shape used above for a missing source instead of
        # letting _source_to_info(None) raise AttributeError -> HTTP 500.
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_NOT_FOUND,
                message=f"Source not found: {source_id}"
            ).model_dump()
        )
    
    return _source_to_info(updated)


@router.delete("/{source_id}", response_model=DeleteResponse, dependencies=[scope_required("sources:write")])
async def delete_source(source_id: str, request: Request):
    """Delete a message source."""
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")

    # Get source to check type first
    existing = await asyncio.to_thread(manager._source_repository.get_source_config, source_id)
    if not existing:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_NOT_FOUND,
                message=f"Source not found: {source_id}"
            ).model_dump()
        )

    # ADR-012 (architecture §2 OD-5) cancel-confusion guard: scheduler rows
    # must NOT be deleted here — /api/sources DELETE purges schedule_executions
    # history. Placed AFTER the get-or-404 (unknown ids still 404, not 400)
    # and BEFORE any adapter stop / row delete.
    await _reject_scheduler_lifecycle(
        source_id,
        manager,
        hint="To cancel this schedule (history preserved), use DELETE /api/schedules/{id} instead.",
    )

    # Stop and unregister adapter if running
    try:
        adapter = manager.source_registry.get(source_id)
        if adapter:
            await manager.source_registry.stop_adapter(source_id)
            # stop_adapter evicts from registry; unregister redundant post-eviction
            logger.info(f"Stopped and evicted adapter: {source_id}")
    except Exception as e:
        logger.warning(f"Failed to stop adapter during delete {source_id}: {e}")

    # Delete from database
    await asyncio.to_thread(manager._source_repository.delete_source_config, source_id)
    
    return DeleteResponse(deleted=True, message=f"Source {source_id} deleted")


@router.post("/{source_id}/start", response_model=SourceActionResponse, dependencies=[scope_required("sources:write")])
async def start_source(source_id: str, request: Request):
    """Start a message source adapter."""
    from daemon.sources.base import SourceConfig

    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")
    credential_manager = _get_credential_manager(request)

    source = await asyncio.to_thread(manager._source_repository.get_source_config, source_id)
    if not source:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_NOT_FOUND,
                message=f"Source not found: {source_id}"
            ).model_dump()
        )
    
    # Reject lifecycle operations for scheduler sources
    await _reject_scheduler_lifecycle(source_id, manager)
    
    if not source.enabled:
        raise HTTPException(
            status_code=400,
            detail=ErrorResponse(
                code=ErrorCodes.INVALID_REQUEST,
                message=f"Source {source_id} is disabled. Enable it first."
            ).model_dump()
        )
    
    # Check if registry has the source
    if manager.source_registry:
        try:
            # Check if adapter is already registered
            existing_adapter = manager.source_registry.get(source_id)
            
            if existing_adapter is None:
                # Create adapter from config
                source_type = source.source_type
                credentials = source.credentials
                
                # Decrypt credentials if encrypted
                if credentials and isinstance(credentials, str):
                    credentials = credential_manager.decrypt(credentials)
                
                config = SourceConfig(
                    source_id=source.source_id,
                    source_type=source_type,
                    name=source.name,
                    config=source.config or {},
                    credentials=credentials,
                    enabled=source.enabled,
                )
                
                # Create the appropriate adapter
                if source_type == "telegram":
                    from daemon.sources.adapters.telegram import TelegramAdapter
                    # Create callback wrapper that includes source_id
                    async def on_message(msg):
                        await manager.source_registry._handle_message(source_id, msg)
                    adapter = TelegramAdapter(config, on_message)
                elif source_type == "slack":
                    from daemon.sources.adapters.slack import SlackAdapter
                    async def on_message(msg):
                        await manager.source_registry._handle_message(source_id, msg)
                    adapter = SlackAdapter(config, on_message)
                    adapter._source_repo = manager._source_repository
                elif source_type == "discord":
                    from daemon.sources.adapters.discord import DiscordAdapter
                    async def on_message(msg):
                        await manager.source_registry._handle_message(source_id, msg)
                    adapter = DiscordAdapter(config, on_message, manager=manager)
                    adapter._source_repo = manager._source_repository
                else:
                    raise ValueError(f"Source type '{source_type}' adapter not yet implemented")
                
                # Register the adapter
                manager.source_registry.register(adapter)
            
            # Start the adapter
            await manager.source_registry.start_adapter(source_id)
            await asyncio.to_thread(manager._source_repository.update_source_status, source_id, "running")
            return SourceActionResponse(
                source_id=source_id,
                status=SourceStatus.running,
                message=f"Source {source_id} started successfully"
            )
        except Exception as e:
            await asyncio.to_thread(manager._source_repository.update_source_status, source_id, "error", str(e))
            return SourceActionResponse(
                source_id=source_id,
                status=SourceStatus.error,
                message=f"Failed to start source: {str(e)}"
            )
    
    return SourceActionResponse(
        source_id=source_id,
        status=SourceStatus.stopped,
        message="Source registry not available"
    )


@router.post("/{source_id}/stop", response_model=SourceActionResponse, dependencies=[scope_required("sources:write")])
async def stop_source(source_id: str, request: Request):
    """Stop a message source adapter."""
    manager = _get_manager(request)
    if manager.is_write_paused:
        raise HTTPException(status_code=503, detail="Writes are paused for database migration")

    source = await asyncio.to_thread(manager._source_repository.get_source_config, source_id)
    if not source:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code=ErrorCodes.SOURCE_NOT_FOUND,
                message=f"Source not found: {source_id}"
            ).model_dump()
        )

    # Reject lifecycle operations for scheduler sources
    await _reject_scheduler_lifecycle(source_id, manager)
    
    # Check if registry has the source
    if manager.source_registry:
        try:
            await manager.source_registry.stop_adapter(source_id)
            await asyncio.to_thread(manager._source_repository.update_source_status, source_id, "stopped")
            return SourceActionResponse(
                source_id=source_id,
                status=SourceStatus.stopped,
                message=f"Source {source_id} stopped successfully"
            )
        except Exception as e:
            await asyncio.to_thread(manager._source_repository.update_source_status, source_id, "error", str(e))
            return SourceActionResponse(
                source_id=source_id,
                status=SourceStatus.error,
                message=f"Failed to stop source: {str(e)}"
            )
    
    await asyncio.to_thread(manager._source_repository.update_source_status, source_id, "stopped")
    return SourceActionResponse(
        source_id=source_id,
        status=SourceStatus.stopped,
        message=f"Source {source_id} marked as stopped"
    )
