"""Source-related database models (tables).

This module contains the SQLModel table definitions for SourceConfig,
InstanceMapping, and ProcessedMessage entities.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Column, Index, UniqueConstraint, text
from sqlmodel import SQLModel, Field

from daemon.repositories.infra.types import JSONBType


class SourceStatus(str, enum.Enum):
    """Source status enum."""
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    ERROR = "error"
    # Phase 1 / ADR-007: terminal state distinct from resumable pause.
    # Added to BOTH this uppercase SQLModel enum AND the lowercase
    # Pydantic/REST enum at ``daemon/models/source.py``; ``is_valid()``
    # gates the write path at ``repository.py:250`` so both must gain the
    # value before any service code writes ``'cancelled'``. Boot filter
    # at ``daemon/sources/registry.py:292`` was extended to skip
    # ``status in {STOPPED.value, CANCELLED.value}``.
    CANCELLED = "cancelled"

    @classmethod
    def is_valid(cls, status: str) -> bool:
        return status in cls._value2member_map_


class ExecutionStatus(str, enum.Enum):
    """Execution status enum for schedule executions."""
    TRIGGERED = "triggered"
    RUNNING = "running"  # Reserved for future use
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    QUEUED = "queued"
    # ``deferred`` — the scheduled fire produced a DURABLE PENDING delivery
    # to the pinned caller instead of a direct dispatch (commission
    # ``scheduler-deferred-alarm-delivery``; decisions.md DEC-9 / DEC-12).
    #
    # PURE PYTHON over the existing TEXT column: ``schedule_executions.status``
    # is a String column, so the new member needs NO migration (plan §(d) D5
    # — the migration file set stays byte-for-byte identical).
    DEFERRED = "deferred"

    # ── ADDENDUM A (execution receipt, fix/post-outage-recovery SCOPE b3) ──
    # PURE PYTHON over the existing TEXT column (models.py:52's own
    # comment): these members need NO schema change. Closed vocabulary —
    # ``queued`` is a TRANSIENT dispatch-phase state, never a resting state.
    EXECUTED = "executed"                    # turn ran to a terminal outcome
    DISPATCHED = "dispatched"                # turn started, outcome pending (the ONLY open state)
    NEVER_STARTED = "never-started"          # fired; zero checkpoints/task/message/children
    FAILED_TO_DISPATCH = "failed-to-dispatch"  # enqueue/claim path failed
    # RESERVED vocabulary (fix/post-outage-recovery D3, leader decision):
    # accepted on the registry callback path and member of the closed
    # Addendum-A vocabulary, but NO writer mints it today — the re-arm's
    # ``skipped_operator`` outcome (scheduler.py) is consumed log-locally
    # and never reaches the receipt write. Do NOT invent a writer to
    # exercise it; a future suppression path ratifies the member first.
    SUPPRESSED = "suppressed"                # operator intent won (mirrors re-arm skipped_operator)

    # ── SCHEDULE METRIC CONDITIONS (commission schedule-metric-conditions,
    # module sched-metric-gate) — PURE PYTHON over the existing TEXT column
    # (same precedent as ``deferred`` and the Addendum-A members: NO
    # migration).  BOTH are CONDITION outcomes, NEVER fire outcomes.
    #
    # THE FIRE OUTCOME DELIBERATELY MINTS NO NEW STATUS: a fire that passed
    # the gate runs today's status vocabulary unchanged (``triggered`` →
    # ``dispatched`` / ``executed`` / …) and its condition detail rides the
    # row's ``error_message`` (written at start by
    # ``record_execution_start(detail=...)``, preserved through completion).
    # Minting a ``fired``/other start status would BLIND the fire-path
    # supervision, which keys on ``triggered`` — verified call sites:
    # ``get_running_executions`` selects ``status == TRIGGERED``
    # (repository.py:1728); ``_RECEIPT_OPEN_STATES`` carries TRIGGERED as
    # the entry state every dispatched/executed advance starts from
    # (repository.py:1743); the supervisor's stale-selection
    # ``stale_dispatched`` includes TRIGGERED (repository.py:2053) and
    # ``_REDRIVABLE_RECEIPT_STATES`` (:1766) re-drives it.
    SKIPPED_BY_CONDITION = "skipped_by_condition"  # gate said skip — no instance row, no turn
    CONDITION_ERROR = "condition_error"            # malformed config / evaluation failed — no instance row, no turn

    @classmethod
    def is_valid(cls, status: str) -> bool:
        return status in cls._value2member_map_


class SourceConfig(SQLModel, table=True):
    """SQLModel SourceConfig table - internal ORM representation."""
    __tablename__ = "source_configs"

    source_id: str = Field(default_factory=lambda: str(uuid.uuid4()), primary_key=True)
    source_type: str = Field(index=True)
    name: str = Field(index=True)
    
    config: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSONBType)
    )

    credentials: str | None = None
    enabled: bool = Field(default=True)
    autostart: bool = Field(default=True)
    #: PROTECTION FLAG (system-disk-metric-alert / disk-watchdog commission,
    #  2026-12-13): the row is SYSTEM-OWNED — minted by a daemon service,
    #  not by an agent or operator. Agent-facing surfaces MUST refuse to
    #  cancel it (the loud refusal names the Emperor's ruling in
    #  ``daemon/tools/scheduling.py::task_schedule_cancel``), and the
    #  chat-bound-instance supersede release must SKIP it (the release
    #  wrapper in ``daemon/services/scheduling_service.py``, AND — since
    #  the 2026-12-15 disk-watchdog merge composition — the act's R5/R13
    #  release handles in ``daemon/services/supersession_release.py``,
    #  which record the skip as ``not_released_skipped_protected``). The
    #  column is server-defaulted FALSE so every pre-existing row reads
    #  as unprotected; only a daemon-side write path sets it TRUE.
    system_owned: bool = Field(
        default=False,
        nullable=False,
        # ``text("false")`` is the dual-driver literal (house form:
        # task.is_deferred / task.is_background): SQLite 3.23+ and
        # PostgreSQL both accept the bare FALSE keyword, so fresh
        # databases created by ``SQLModel.metadata.create_all()`` and
        # rows inserted by the migration's ADD COLUMN DEFAULT converge
        # on the same unprotected default.
        sa_column_kwargs={"server_default": text("false")},
    )
    status: str = Field(default=SourceStatus.STOPPED.value)
    error_message: str | None = None
    
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "source_id": self.source_id,
            "source_type": self.source_type,
            "name": self.name,
            "config": dict(self.config),
            "credentials": self.credentials,
            "enabled": self.enabled,
            "autostart": self.autostart,
            "system_owned": bool(self.system_owned),
            "status": self.status,
            "error_message": self.error_message,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class InstanceMapping(SQLModel, table=True):
    """SQLModel InstanceMapping table - internal ORM representation."""
    __tablename__ = "instance_mappings"
    __table_args__ = (
        UniqueConstraint(
            "source_id",
            "external_user_id",
            name="uq_instance_mappings_source_user",
        ),
    )

    mapping_id: str = Field(default_factory=lambda: str(uuid.uuid4()), primary_key=True)
    source_id: str = Field(foreign_key="source_configs.source_id", index=True)
    external_user_id: str = Field(index=True)
    agent_instance_id: str = Field(index=True)
    agent_id: str
    agent_dir: str
    
    mapping_metadata: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column("mapping_metadata", JSONBType)
    )
    
    last_message_at: str | None = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "mapping_id": self.mapping_id,
            "source_id": self.source_id,
            "external_user_id": self.external_user_id,
            "agent_instance_id": self.agent_instance_id,
            "agent_id": self.agent_id,
            "agent_dir": self.agent_dir,
            "metadata": dict(self.mapping_metadata),
            "last_message_at": self.last_message_at,
            "created_at": self.created_at,
        }


class ProcessedMessage(SQLModel, table=True):
    """SQLModel ProcessedMessage table for message deduplication.

    Seam A2 — this row is ALSO the inbound spool (R1: one identity, one
    table). ``payload`` holds the inbound message until a delivery
    commit clears it; ``state`` is the tri-state decision of
    :meth:`SQLModelSourceRepository.spool_inbound`.

    THE TWO-DEFAULT DIVERGENCE (W-3 — deliberate, pinned by AC-A2.8):

    * The DB column default is ``'enqueued'`` — a row that existed
      BEFORE the A2 migration was handled by the pre-spool code and
      must never be re-processed (dedup).
    * The ORM default is ``'marked'`` — a NEW row is pending until a
      durable enqueue / live injection commits, at which point
      ``mark_enqueued`` flips it to ``'enqueued'`` and clears the payload.

    A crash before that commit leaves ``'marked'`` with the payload
    intact ⇒ the source redelivery is a ``'redrive'`` (at-least-once
    DELIVERY); the inbound idempotency key keeps EXECUTION at-most-once.
    """

    __tablename__ = "processed_external_messages"

    source_id: str = Field(primary_key=True)
    external_message_id: str = Field(primary_key=True)
    processed_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    #: The inbound payload (JSONB on PG, JSON/TEXT on SQLite). NULL on
    #: ``enqueued`` rows (R1) — never logged, pruned by retention.
    payload: dict[str, Any] | None = Field(
        default=None, sa_column=Column("payload", JSONBType, nullable=True)
    )
    #: marked | enqueued | lost — ORM default 'marked' (see docstring).
    state: str = Field(default="marked")
    #: Best-effort pointer to the instance that handled the inbound.
    instance_id: str | None = Field(default=None)
    #: ISO-8601 UTC of the last state transition.
    updated_at: str | None = Field(default=None)
    #: A5 owns the discriminator; A2 only carries the column + token
    #: semantics in ``spool_inbound`` (a NEW token ⇒ redrive, W-8).
    edit_token: str | None = Field(default=None)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "source_id": self.source_id,
            "external_message_id": self.external_message_id,
            "processed_at": self.processed_at,
            "state": self.state,
            "instance_id": self.instance_id,
            "updated_at": self.updated_at,
            # Payload is NEVER serialized into a log/API surface (R1).
        }


class ScheduleExecution(SQLModel, table=True):
    """SQLModel ScheduleExecution table for tracking scheduler execution history."""
    __tablename__ = "schedule_executions"
    __table_args__ = (
        Index("idx_schedule_executions_schedule_id_status", "schedule_id", "status"),
        Index("idx_schedule_executions_triggered_at", "triggered_at"),
    )

    execution_id: str = Field(default_factory=lambda: str(uuid.uuid4()), primary_key=True)
    schedule_id: str = Field(foreign_key="source_configs.source_id", index=True)
    triggered_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    instance_id: str | None = Field(default=None, index=True)
    status: str = Field(default=ExecutionStatus.TRIGGERED.value)  # 'triggered', 'completed', 'failed'
    error_message: str | None = None
    completed_at: str | None = None

    # ── ADDENDUM A execution receipt (fix/post-outage-recovery SCOPE b3) ──
    # Durable handles to the spawned Task/JobItem. ``job_item_id`` is the
    # JobItem PK (== Task.work_id, the cross-system linkage handle);
    # ``task_id`` is the Task row PK. Both NULL on never-started /
    # failed-to-dispatch fires. These make the repair path DECIDABLE — a
    # supervisor can FIND a pending task on a live instance instead of
    # answering ``no_active_job``.
    task_id: str | None = Field(default=None, index=True)
    job_item_id: str | None = Field(default=None, index=True)
    #: Terminal outcome of the turn (``completed`` / ``error`` / …) carried
    #: on the ``executed`` row. Pointer-or-value per A.1.
    outcome: str | None = None
    #: Supervisor CAS stamp + bounded re-drive bookkeeping (A.4).
    redriven_at: str | None = None
    redrive_count: int = Field(default=0)
    #: v5 — the supervisor's ATTEMPT counter (the refusal-loop bound).
    #: ``redrive_count`` counts ACCEPTED re-drives; this counts CLAIMS.
    #: Exactly one of the two moves per tick (§2.6).
    redrive_attempts: int = Field(default=0)
    #: v5 — the supervisor's terminalization marker (sticky-forever).
    #: NULL until the supervisor terminalizes the row; a row carrying it is
    #: never re-driven again, while the heal/callback seams ignore it so
    #: truth can still land (§10, R-C).
    supervisor_terminalized_at: str | None = None
    #: Loud reason when a row terminalizes after exhausting its re-drive cap.
    redrive_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize the receipt (all A.1 fields; read side derives display)."""
        return {
            "execution_id": self.execution_id,
            "schedule_id": self.schedule_id,
            "triggered_at": self.triggered_at,
            "instance_id": self.instance_id,
            "status": self.status,
            "error_message": self.error_message,
            "completed_at": self.completed_at,
            "task_id": self.task_id,
            "job_item_id": self.job_item_id,
            "outcome": self.outcome,
            "redriven_at": self.redriven_at,
            "redrive_count": self.redrive_count,
            "redrive_attempts": self.redrive_attempts,
            "supervisor_terminalized_at": self.supervisor_terminalized_at,
            "redrive_reason": self.redrive_reason,
        }


class ScheduleExecutionArchive(SQLModel, table=True):
    """Archive copy of a reaped schedule's execution history (source-gc).

    Written by ``SQLModelSourceRepository.gc_archive_and_delete`` in the
    SAME transaction that deletes the live rows (copy-then-delete,
    decisions.md D1-final). NO FK to the table it records (plain TEXT
    ids — house archive precedent, memoir template); ``instance_id``
    survives the unmapped ``instance_mappings`` delete so the
    schedule→instance linkage is not lost (architect §3 disclosure).
    """

    __tablename__ = "schedule_executions_archive"
    __table_args__ = (
        Index(
            "idx_schedule_executions_archive_schedule_id",
            "schedule_id",
        ),
        Index(
            "idx_schedule_executions_archive_archived_at",
            "archived_at",
        ),
    )

    execution_id: str = Field(primary_key=True)
    schedule_id: str
    triggered_at: str | None = None
    instance_id: str | None = None
    status: str | None = None
    error_message: str | None = None
    completed_at: str | None = None
    archived_at: str


class SourceConfigArchive(SQLModel, table=True):
    """Archive copy of a reaped source config row (source-gc).

    ``config`` is the JSON-serialized snapshot of the live config dict
    and is the SOLE reconstruction input for a restored schedule
    (advisory C — no restore API exists in v1; update-of-missing
    raises). NO ``credentials`` column (AM-4): scheduler rows carry
    ``credentials=None`` always, and chat credentials can never enter
    this GC's reachable set — an always-NULL column would be a
    pointless second secret surface.
    """

    __tablename__ = "source_configs_archive"
    __table_args__ = (
        Index(
            "idx_source_configs_archive_archived_at",
            "archived_at",
        ),
    )

    source_id: str = Field(primary_key=True)
    source_type: str | None = None
    name: str | None = None
    config: str | None = None
    enabled: bool | None = None
    autostart: bool | None = None
    status: str | None = None
    error_message: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    archived_at: str


__all__ = [
    "SourceStatus",
    "ExecutionStatus",
    "SourceConfig",
    "InstanceMapping",
    "ProcessedMessage",
    "ScheduleExecution",
    "ScheduleExecutionArchive",
    "SourceConfigArchive",
]
