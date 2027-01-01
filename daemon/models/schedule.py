"""Schedule models for the daemon API."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from daemon.models.source import SourceStatus


class SchedulerInstanceMode(str, Enum):
    """Instance mode for scheduler executions."""

    NEW_INSTANCE = "new_instance"
    REUSE_INSTANCE = "reuse_instance"


class ScheduleExecutionInfo(BaseModel):
    """Response for schedule execution information."""

    execution_id: str = Field(..., description="Unique execution identifier")
    schedule_id: str = Field(..., description="Schedule that triggered this execution")
    triggered_at: datetime = Field(..., description="When the execution was triggered")
    instance_id: str | None = Field(default=None, description="Instance that was triggered")
    status: str = Field(..., description="Execution status (triggered, completed, failed)")
    error_message: str | None = Field(default=None, description="Error message if failed")
    completed_at: datetime | None = Field(default=None, description="When execution completed")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "execution_id": "exec-123",
                "schedule_id": "morning-briefing",
                "triggered_at": "2024-01-01T08:00:00Z",
                "instance_id": "instance-456",
                "status": "completed",
                "error_message": None,
                "completed_at": "2024-01-01T08:00:05Z"
            }
        }
    )


class ScheduleExecutionListResponse(BaseModel):
    """Response for listing schedule executions."""

    executions: list[ScheduleExecutionInfo] = Field(..., description="List of executions")
    total: int = Field(..., description="Total number of executions")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "executions": [],
                "total": 0
            }
        }
    )


class ScheduleTriggerResponse(BaseModel):
    """Response for manually triggering a schedule."""

    execution_id: str = Field(..., description="ID of the triggered execution")
    schedule_id: str = Field(..., description="Schedule that was triggered")
    message: str = Field(..., description="Status message")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "execution_id": "exec-789",
                "schedule_id": "morning-briefing",
                "message": "Schedule triggered successfully"
            }
        }
    )


class ScheduleInfo(BaseModel):
    """Response for schedule information (matches frontend Schedule interface)."""

    id: str = Field(..., description="Unique schedule identifier (maps to source_id)")
    name: str = Field(..., description="Display name for the schedule")
    config: dict[str, Any] = Field(..., description="Schedule configuration")
    status: SourceStatus = Field(..., description="Current schedule status")
    created_at: datetime = Field(..., description="Schedule creation timestamp")
    updated_at: datetime | None = Field(default=None, description="Last update timestamp")
    last_run_at: datetime | None = Field(default=None, description="Last execution timestamp")
    next_run_at: datetime | None = Field(default=None, description="Next scheduled execution")
    # ── Truth-telling listing fields (schedule listing truth, Phase 1) ──────
    #: The EFFECTIVE recurrence — for a windowed (chain-mode) row this is
    #: the DERIVED label, never the stored "once".
    recurrence: str | None = Field(
        default=None,
        description=(
            "Effective recurrence: once | daily | weekly | cron | "
            "'weekly (windowed)' (derived for a windowed chain row)"
        ),
    )
    #: The scheduling WINDOW (start / end / weekday / timezone) when the
    #: row carries one; ``None`` for every row without a window.
    window: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Scheduling window (start, end, weekday, timezone) when the row "
            "carries one; null otherwise"
        ),
    )
    #: The project scope of the schedule (the row's project_id).
    project_id: str | None = Field(
        default=None, description="Project scope of the schedule"
    )
    #: The status of the LAST fire, AS STORED in ``schedule_executions``.
    #: NOT evidence that a turn ran — the execution-receipt lane owns the
    #: outcome truth (job d271db9d).
    last_execution_status: str | None = Field(
        default=None,
        description=(
            "Status of the last fire as stored in schedule_executions "
            "(not evidence that a turn ran)"
        ),
    )
    #: Raw ``enabled`` column — the operator's pause flag.
    enabled: bool = Field(default=True, description="Raw enabled flag (pause)")
    #: Derived armed flag: enabled is True AND status not in {cancelled, stopped}.
    armed: bool = Field(default=True, description="Derived armed flag")
    #: OWNER CLASS (system-schedule-row-class, A3): ``"system"`` for a
    #: daemon-owned row (``system_owned`` OR non-null ``config.system_key``),
    #: else ``"agent"``.  CLOSED vocabulary — the FE classifies on
    #: ``owner === 'system'``.
    owner: str = Field(default="agent", description="Owner class: system | agent")
    #: The stable SYSTEM IDENTITY (``config.system_key``) — null for an
    #: agent-owned row.
    system_key: str | None = Field(
        default=None, description="System identity key (null for agent rows)"
    )
    #: One-line human-readable condition summary (null when no condition).
    condition_summary: str | None = Field(
        default=None, description="Condition summary string (null when none)"
    )
    #: THE CONDITION TIER (a write receipt's statement): which home the
    #: condition lives in for THIS row — "row — DB-authoritative,
    #: agent-owned" (an agent-owned row: the condition is stored truth and
    #: survives a boot) or the spec-tier statement (a system-owned row: the
    #: condition is derived from the registry spec and the boot seeder
    #: repairs it).  Null on the READ surfaces (a read is not a write
    #: receipt).
    condition_tier: str | None = Field(
        default=None,
        description=(
            "Condition tier statement (null on read surfaces — this is a "
            "write-receipt field)"
        ),
    )
    #: THE RE-ARM OUTCOME (a write receipt's statement): did the RUNNING
    #: adapter pick the new condition up?  One of "rebuilt_and_started" /
    #: "not_rearmed_paused" / "rearm_failed" / "not_applicable".  NEVER a
    #: bare boolean — "the row was written" and "the running gate enforces
    #: the new condition" are different facts.
    rearm_status: str | None = Field(
        default=None,
        description=(
            "Re-arm outcome of the write (null on read surfaces — this is a "
            "write-receipt field)"
        ),
    )
    #: A one-line human note for ``rearm_status``.
    rearm_detail: str | None = Field(
        default=None,
        description="Human note for the re-arm outcome (write receipt only)",
    )
    #: "last re-armed at <ts>" — the ISO-8601 UTC time OF THE RE-ARM (not of
    #: the request).  ``None`` when no re-arm happened (a paused row, a
    #: failed rebuild, a request that carried no condition).  It is NOT
    #: persisted into the row's config (on a system row such a key is
    #: outside the registry's drift contract and the boot seeder would
    #: repair it away), so it lives on the RECEIPT only.
    last_rearmed_at: str | None = Field(
        default=None,
        description=(
            "ISO-8601 UTC time of the re-arm (null when no re-arm happened; "
            "never persisted onto the row)"
        ),
    )
    #: IS THIS ROW'S CONDITION OWNED BY CODE?  ``True`` when the row is
    #: SYSTEM-OWNED (``config["system_key"]`` present) AND carries a
    #: condition: the stored condition is a PROJECTION OF THE REGISTRY
    #: SPEC, and the boot seeder repairs it back to that literal at every
    #: boot — so it is not the gate's condition and the operator must not
    #: read it as theirs.
    condition_code_owned: bool = Field(
        default=False,
        description=(
            "True when this row's condition is owned by CODE (a system row: "
            "the stored value is the registry spec's, repaired at every "
            "boot)"
        ),
    )
    #: THE CODE OWNER of this row's condition — the registry MEMBER whose
    #: spec tier owns it (``None`` for an agent-owned row).  The resolution
    #: fails soft: an unreadable registry names the ``system_key`` itself.
    condition_code_owner: str | None = Field(
        default=None,
        description=(
            "The named code owner of this row's condition (the registry "
            "member); null for an agent-owned row"
        ),
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "id": "scheduler-123",
                "name": "Morning Briefing",
                "config": {
                    "type": "cron",
                    "schedule": "0 9 * * *",
                    "agent": "./agents/leader",
                    "message": "Daily briefing",
                    "timezone": "UTC"
                },
                "status": "running",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T09:00:00Z",
                "last_run_at": "2024-01-01T09:00:00Z",
                "next_run_at": "2024-01-02T09:00:00Z"
            }
        }
    )


class ScheduleUpdate(BaseModel):
    """Request for updating a schedule."""

    name: str | None = Field(default=None, description="Display name for the schedule", min_length=1, max_length=128)
    config: dict[str, Any] | None = Field(default=None, description="Schedule configuration (partial updates). The condition block rides this free-form config: a merge preserves a stored condition when the key is omitted; 'condition': null removes it; a present condition is shape-validated at the write boundary.")
    condition: dict[str, Any] | None = Field(
        default=None,
        description=(
            "FIRST-CLASS fire condition block (the metric-condition language: "
            "type='metric', metric, op, threshold, on_no_data). OMITTED = "
            "leave the stored condition UNCHANGED; EXPLICIT null = REMOVE "
            "the stored condition; a mapping = REPLACE it. Shape-validated "
            "at the write boundary — a failure is a 400 carrying "
            "detail.code = the condition_ code. When BOTH this field and "
            "config['condition'] are supplied THIS FIELD WINS: it is the "
            "typed, schema-visible channel, while config is the legacy "
            "free-form blob. A condition write RE-ARMS the running "
            "adapter (the adapter parses the condition once, at "
            "construction): the response carries condition_tier (which "
            "home the condition lives in) and rearm_status / rearm_detail "
            "(whether the RUNNING gate now holds the new condition — "
            "'rebuilt_and_started' / 'not_rearmed_paused' / 'rearm_failed'). "
            "A SYSTEM-OWNED row refuses the edit with "
            "SYSTEM_SCHEDULE_CONDITION_EDIT and names the owning spec tier."
        ),
    )
    instance_mode: str | None = Field(
        default=None,
        description="Instance mode: 'new_instance' (default) creates new instance per execution, 'reuse_instance' reuses existing instance. Note: a one_time schedule defaults to 'new_instance' unless 'reuse_instance' is explicitly requested (the caller-bound wake)."
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Updated Schedule Name",
                "config": {"interval_seconds": 600},
                "instance_mode": "new_instance"
            }
        }
    )


class ScheduleListResponse(BaseModel):
    """Response for listing schedules (matches frontend ScheduleListResponse)."""

    schedules: list[ScheduleInfo] = Field(..., description="List of configured schedules")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "schedules": [
                    {
                        "id": "scheduler-123",
                        "name": "Morning Briefing",
                        "config": {"type": "cron", "schedule": "0 9 * * *", "agent": "./agents/leader"},
                        "status": "running",
                        "created_at": "2024-01-01T00:00:00Z",
                        "updated_at": "2024-01-01T09:00:00Z"
                    }
                ]
            }
        }
    )


# ==================== Phase 3: REST surface ====================
# Canonical create/response models live in daemon.services.scheduling_service
# (ScheduleCreatePayload / ScheduleCreateResponse / ScheduleDetail /
# ScheduleCancelResponse). The models below are the THIN REST surface only —
# they never redefine a canonical model; routers map REST ↔ canonical via
# _schedule_create_to_payload (daemon/routers/schedules.py).


class ScheduleCreate(BaseModel):
    """REST request body for POST /schedules.

    REST-conventional field names (`source_id` / `agent_id` /
    `local_time` + `run_at`) differ from the canonical
    ``ScheduleCreatePayload`` (`label` / `agent` / `when`) — the router
    maps at its boundary (ADR-013 F1 rewrite). NO `enabled` / `autostart`
    fields: schedules are always created enabled+autostart; lifecycle
    flows through update / pause / cancel (POST /schedules/{id}/stop|start,
    DELETE /schedules/{id}).
    """

    source_id: str = Field(
        ...,
        pattern=r"^[a-zA-Z0-9_-]+$",
        min_length=1,
        max_length=64,
        description="URL-stable id; used as label for create (uniqueness)",
    )
    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        description="Human-readable display name; defaults to source_id",
    )
    agent_id: str = Field(..., min_length=1, max_length=64)
    message: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    priority: int = Field(default=5, ge=1, le=10)
    instance_mode: Literal["new_instance", "reuse_instance"] = "new_instance"
    recurrence: Literal["once", "daily", "weekly", "cron"]
    local_time: str | None = Field(
        default=None,
        description="HH:MM for daily/weekly; full ISO for once (alternative to run_at)",
    )
    timezone: str | None = Field(
        default=None,
        description="IANA name; service resolves default chain",
    )
    cron_expression: str | None = Field(default=None)
    weekday: int | None = Field(
        default=None,
        ge=0,
        le=6,
        description="0=Sun..6=Sat (matches phase-2 / cron DOW)",
    )

    run_at: datetime | None = Field(
        default=None,
        description="tz-aware preferred; naive → treated as local per resolved tz",
    )
    condition: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional fire condition: {'type': 'metric', 'metric': <registered "
            "metric name>, 'op': 'lt|lte|gt|gte|eq', 'threshold': <number>, "
            "'on_no_data': 'open|closed' (default closed)}. SHAPE is validated "
            "at write time (400 + a condition_ code on failure); metric "
            "EXISTENCE is NOT validated at write time — a typo surfaces "
            "later as condition_error in the execution ledger."
        ),
    )

    @model_validator(mode="after")
    def _validate_recurrence_requirements(self):
        if self.recurrence == "cron" and not self.cron_expression:
            raise ValueError("cron_expression required when recurrence == 'cron'")
        if self.recurrence == "weekly" and self.weekday is None:
            raise ValueError("weekday required when recurrence == 'weekly'")
        if self.recurrence == "once" and not (self.run_at or self.local_time):
            raise ValueError("either run_at or local_time required when recurrence == 'once'")
        if self.recurrence in {"daily", "weekly"} and not self.local_time:
            raise ValueError("local_time required when recurrence in {'daily', 'weekly'}")
        return self

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "source_id": "morning-briefing",
                "name": "Morning Briefing",
                "agent_id": "ari",
                "message": "Give me a morning briefing",
                "project_id": "default",
                "recurrence": "daily",
                "local_time": "06:00",
                "timezone": "America/New_York",
            }
        }
    )


class ScheduleCreateRestResponse(BaseModel):
    """Wraps phase-2 ScheduleCreateResponse; adds REST-conventional field names."""

    id: str  # = phase-2 source_id
    source_id: str
    label: str
    status: str
    next_run_at_local: str | None
    next_run_at_utc: str | None
    tz_warning: str = ""


class ScheduleDetailRestResponse(BaseModel):
    """Wraps phase-2 ScheduleDetail; adds 'id' field for REST URL consistency."""

    id: str  # = source_id (= label for REST creates)
    source_id: str
    label: str
    status: str
    recurrence: str | None
    local_time: str | None
    timezone: str | None
    cron_expression: str | None
    weekday: int | None
    next_run_at_local: str | None
    next_run_at_utc: str | None
    last_run_at: str | None
    agent_id: str | None  # = phase-2 agent
    project_id: str | None
    instance_mode: str | None
    cancelled_at: str | None
    tz_warning: str = ""
    #: The scheduling WINDOW (start / end / weekday / timezone) when the
    #: row carries one; ``None`` for every row without a window.
    window: dict[str, Any] | None = None
    #: The status of the LAST fire, AS STORED in ``schedule_executions``.
    #: NOT evidence that a turn ran — the execution-receipt lane owns the
    #: outcome truth (job d271db9d).
    last_execution_status: str | None = None
    #: Raw ``enabled`` column — the operator's pause flag.
    enabled: bool = True
    #: Derived armed flag: enabled is True AND status not in {cancelled, stopped}.
    armed: bool = True
    #: Optional fire condition echoed from the stored config (sched-metric-rest).
    condition: dict[str, Any] | None = None
    #: PROTECTION FLAG (disk-watchdog commission, 2026-12-13): the row is
    #: SYSTEM-OWNED — agent cancel is refused with a loud Emperor-named
    #: error, and the supersede release skips it.
    system_owned: bool = False
    #: The OWNER CLASS (system-schedule-row-class, A3): ``"system"`` for a
    #: daemon-owned row (``system_owned`` OR a non-null
    #: ``config["system_key"]``), else ``"agent"``.  CLOSED vocabulary —
    #: the FE classifies on ``owner === 'system'``.
    owner: str = "agent"
    #: The stable SYSTEM IDENTITY (``config["system_key"]``) — ``None`` for
    #: every agent-owned row.  Never the human label.
    system_key: str | None = None
    #: One-line human-readable CONDITION SUMMARY derived from the stored
    #: ``config["condition"]`` block — ``None`` when the row carries none.
    condition_summary: str | None = None


class ScheduleCancelRestResponse(BaseModel):
    """Wraps phase-2 ScheduleCancelResponse; adds last_execution_id echo (§5.3) + message."""

    id: str
    source_id: str
    status: str
    cancelled_at: str
    last_execution_id: str | None  # §5.3 echo — cancel the in-flight JobItem with this
    message: str  # e.g. "Schedule {id} cancelled (history retained)"


__all__ = [
    "SchedulerInstanceMode",
    "ScheduleExecutionInfo",
    "ScheduleExecutionListResponse",
    "ScheduleTriggerResponse",
    "ScheduleInfo",
    "ScheduleUpdate",
    "ScheduleListResponse",
    "ScheduleCreate",
    "ScheduleCreateRestResponse",
    "ScheduleDetailRestResponse",
    "ScheduleCancelRestResponse",
]
