from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class ErrorCodes(str, Enum):
    """Error codes for API responses."""

    INVALID_REQUEST = "INVALID_REQUEST"
    INSTANCE_NOT_FOUND = "INSTANCE_NOT_FOUND"
    INSTANCE_TERMINATED = "INSTANCE_TERMINATED"
    RATE_LIMITED = "RATE_LIMITED"
    LLM_ERROR = "LLM_ERROR"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    SOURCE_NOT_FOUND = "SOURCE_NOT_FOUND"
    SOURCE_ALREADY_EXISTS = "SOURCE_ALREADY_EXISTS"
    MCP_SERVER_NOT_FOUND = "MCP_SERVER_NOT_FOUND"
    MCP_SERVER_ALREADY_EXISTS = "MCP_SERVER_ALREADY_EXISTS"
    SOURCE_TYPE_NOT_SUPPORTED = "SOURCE_TYPE_NOT_SUPPORTED"
    SCHEDULER_ENABLE_NOT_ALLOWED = "SCHEDULER_ENABLE_NOT_ALLOWED"
    SCHEDULER_SOURCE_UPDATE_NOT_ALLOWED = "SCHEDULER_SOURCE_UPDATE_NOT_ALLOWED"
    MAPPING_NOT_FOUND = "MAPPING_NOT_FOUND"
    MAPPING_ALREADY_EXISTS = "MAPPING_ALREADY_EXISTS"
    TODO_NOT_FOUND = "TODO_NOT_FOUND"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    # 409 for a lost CAS on the durable per-instance todo store.
    TODO_STORE_CONFLICT = "TODO_STORE_CONFLICT"
    BUILTIN_SERVER_PROTECTED = "BUILTIN_SERVER_PROTECTED"
    # Phase 1 / WS-1.5 — slash-command subsystem. Additive on top of
    # the existing {code, message} envelope (mirrors O13, 2026-08-31);
    # FE toasts on ``code`` and ``details.available`` later feeds
    # slash autocomplete without a contract change.
    UNKNOWN_COMMAND = "UNKNOWN_COMMAND"
    # clipboard-image-chat Phase 1 (router: GET/DELETE /api/tmp_images/{id}).
    # Additive — wire consumers that pattern-match on the code value
    # need to handle this new entry (FE phase-4/5 toast on ``code``).
    TMP_IMAGE_NOT_FOUND = "TMP_IMAGE_NOT_FOUND"
    # clipboard-image-chat Phase 1 (POST /api/tmp_images). Surfaced
    # when the O_CREAT|O_EXCL atomic-create collides on a uuid4 id
    # (vanishingly rare with random hex; possible on a client retry
    # that re-mints deterministically).
    TMP_IMAGE_CONFLICT = "TMP_IMAGE_CONFLICT"
    # clipboard-image-chat Phase 1 (POST /api/tmp_images). Surfaced
    # when the store byte cap is exceeded — the router turns this
    # into HTTP 507 + a rate-limited WARNING log.
    TMP_IMAGE_STORE_FULL = "TMP_IMAGE_STORE_FULL"
    # Mid-flight QA channel (2026-09-21, feature/midflight-qa-channel).
    # Answer-path error codes — live in the shared
    # ``_answer_questions_via_instance`` helper so BOTH surfaces
    # (instance-addressed + job-addressed) inherit them.
    NO_PENDING_QUESTION = "NO_PENDING_QUESTION"
    QUESTION_PACK_LOST = "QUESTION_PACK_LOST"
    ANSWER_TARGET_TERMINAL = "ANSWER_TARGET_TERMINAL"
    QUESTION_PACK_MISMATCH = "QUESTION_PACK_MISMATCH"
    JOB_NOT_FOUND = "JOB_NOT_FOUND"


class ErrorResponse(BaseModel):
    """Error response schema."""

    code: ErrorCodes = Field(..., description="Error code")
    message: str = Field(..., description="Error message")
    details: dict[str, Any] | None = Field(default=None, description="Additional error details")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "code": "INVALID_REQUEST",
                "message": "The request body is invalid",
                "details": {"field": "agent_id", "reason": "required field"}
            }
        }
    )


class DeleteResponse(BaseModel):
    """Generic delete response."""

    deleted: bool = Field(..., description="Whether the resource was deleted")
    message: str = Field(..., description="Status message")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "deleted": True,
                "message": "Resource deleted successfully"
            }
        }
    )


class HealthResponse(BaseModel):
    """Health check response."""

    status: str = Field(..., description="Service status (always 'healthy')")
    uptime_seconds: float = Field(..., description="Service uptime in seconds")
    version: str = Field(..., description="Service version")
    current_database: str | None = Field(
        default=None,
        description="Active database backend ('sqlite' or 'postgres'). None until lifespan wires up ensemble_config.",
    )
    postgres_env_available: bool | None = Field(
        default=None,
        description="Whether POSTGRES_HOST and POSTGRES_DB env vars are set. None until lifespan wires up ensemble_config.",
    )
    migration_available: bool | None = Field(
        default=None,
        description="Whether a SQLite→PostgreSQL migration can currently start. None until the migration worker is wired up in lifespan.",
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "status": "healthy",
                "uptime_seconds": 3600.0,
                "version": "1.0.0",
                "current_database": "sqlite",
                "postgres_env_available": False,
                "migration_available": False,
            }
        }
    )


class LivezResponse(BaseModel):
    """Liveness probe response (GET /livez).

    Mounted at the app root (NOT under /api) so supervisor/launcher
    probes hit http://host:PORT/livez directly. Pure event-loop
    answer: if the handler runs, the process is alive. No database
    access, no component checks — liveness never depends on
    infrastructure (ADR-002/003: restart on liveness failure only,
    never on readiness failure).
    """

    status: str = Field(..., description="Always 'alive' while the event loop answers")
    uptime_seconds: float = Field(..., description="Process uptime in seconds")
    version: str = Field(..., description="Daemon version")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "status": "alive",
                "uptime_seconds": 3600.0,
                "version": "1.0.0",
            }
        }
    )


class ReadyzResponse(BaseModel):
    """Readiness probe response (GET /readyz).

    Served from a background-refreshed cached composite — the handler
    performs zero database access per request (ADR-003). HTTP 200 when
    every component is up, 503 + Retry-After when any component is
    degraded. ``draining`` is a reserved Phase-4 field (drain
    controller); it is always false in Phase 1.
    """

    status: str = Field(..., description="'ready' when all components pass, 'degraded' otherwise")
    components: dict[str, bool] = Field(
        ...,
        description="Per-component booleans: database, queue_freshness, services.",
    )
    detail: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Diagnostics: reasons (list of degraded reasons), "
            "queue_max_age_seconds (None when no RUNNING tasks), "
            "queue_max_age_seconds_reason (WHY the age is (or is not) "
            "there: 'measured' (a real age), 'empty' (the RUNNING set "
            "was empty — the verdict is vacuous), 'probe_timeout' / "
            "'unknown' (the age was never determined). An absent age is "
            "NEVER an unqualified 'fresh'.), "
            "checked_at (ISO timestamp of the last composite refresh), "
            "inflight_turns (ADVISORY integer — RUNNING tasks with fresh "
            "heartbeats, i.e. alive-and-working turns; None when unknown. "
            "Never affects status/components/reasons; consumers must "
            "tolerate its absence)."
        ),
    )
    draining: bool = Field(
        default=False,
        description="Reserved Phase-4 drain-controller flag. Always false in Phase 1.",
    )
    auth_dependency_status: Optional[str] = Field(
        default=None,
        description=(
            "OAuth2 auth-subsystem advisory state (T3.9 / FR-30 enum): "
            "'ok' (IdP reachable, sessions validate), 'degraded' (IdP "
            "unreachable — existing sessions still validate PG-only; new "
            "logins 503), 'unconfigured' (auth enabled but no redirect "
            "base). ABSENT (null) when auth is disabled — the OFF-state "
            "body stays byte-identical to the pre-build contract. "
            "ADVISORY ONLY: never affects status/components/reasons — the "
            "verdict NEVER flips due to auth state (OD-9 / AC-31). Also "
            "mirrored into detail.auth_dependency_status."
        ),
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "status": "ready",
                "components": {
                    "database": True,
                    "queue_freshness": True,
                    "services": True,
                },
                "detail": {
                    "reasons": [],
                    "queue_max_age_seconds": 12.3,
                    "checked_at": "2026-08-16T01:00:00+00:00",
                    "inflight_turns": 2,
                },
                "draining": False,
            }
        }
    )


__all__ = ["ErrorCodes", "ErrorResponse", "DeleteResponse", "HealthResponse", "LivezResponse", "ReadyzResponse"]
