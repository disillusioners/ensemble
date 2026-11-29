"""SQLModel for the husk-recovery ledger (Seam A / A-ledger).

One table, ``husk_recovery_ledger``: the APPEND-ONLY substrate shared
by the intake side (``kind='loss'``, written by
:mod:`daemon.services.dispatch_loss`) and the recovery lane
(observe / act / refusal rows). No FOREIGN KEY anywhere — the ids are
plain TEXT wires maintained at the application layer, so the
additive-only migration is rollback-inert.

ROW-SHAPE VOCABULARY (mirrored in BOTH this docstring AND
``daemon/migrations/versions/20261128_132500_create_husk_recovery_ledger.sql``;
the DB CHECK constraints make the vocabulary FAIL-CLOSED at the
storage layer):

* ``kind`` ∈ ``observed``, ``loss``, ``redispatched``, ``nudged``,
  ``notified``, ``retired``, ``refused``, ``terminalized`` (exactly 8 —
  design D3.11; ``terminalized`` is the class-4 act).
* ``classification`` ∈ the 18 codes of design D3.8a: ``BY_DESIGN_IDLE``,
  ``BY_DESIGN_IDLE_INFERRED``, ``PROTECTED_SURFACE``,
  ``AMBIGUOUS_SURFACE``, ``UNRECOVERABLE_IDENTITY_LOST``,
  ``UNRECOVERABLE_OWNER_GONE``, ``UNRECOVERABLE_DISPATCH_FAILING``,
  ``RECOVERABLE_REUSABLE_PAYLOAD_LOST``, ``RECOVERABLE_RECONSTRUCTABLE``,
  ``RECOVERABLE_REDISPATCHABLE``, ``SESSION_IDLE_BY_DESIGN``,
  ``COMPLETED_NOT_LANDED_CHILD``, ``ZOMBIE_TERMINALIZE_TO_MATCH``,
  ``ZOMBIE_IDLE_SUSPECTED``, ``ZOMBIE_WITH_LIVE_CHILDREN``,
  ``TORN_INSTANCE_WITHOUT_MAPPING``, ``TORN_SPOOL_PAYLOAD``,
  ``TORN_STAMP_WITHOUT_SPOOL``. ``HELD_USER_ORIGIN`` is RETIRED and is
  NOT in the set. A NULL ``classification`` PASSES (the intake loss
  row carries none).
* ``actor`` ∈ ``intake``, ``husk-recovery``.

House conventions: every string column is TEXT on both drivers (never
VARCHAR); ISO-8601 TEXT timestamps; JSON-shaped columns use
:class:`~daemon.repositories.infra.types.JSONBType` (JSONB on PG,
JSON/TEXT on SQLite). The SQLite-side canonical DDL is the one
``.sql`` file per table under ``daemon/migrations/versions/``.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import CheckConstraint, Column, Index, Integer, Text, text
from sqlmodel import Field, SQLModel

from daemon.repositories.infra.types import JSONBType

__all__ = [
    "HUSK_LEDGER_ACTORS",
    "HUSK_LEDGER_CLASSIFICATIONS",
    "HUSK_LEDGER_KINDS",
    "HuskRecoveryLedger",
]


#: Closed vocabulary — module-local (``daemon/constants.py`` is
#: seal-pinned and is NOT touched by this lane). Keep byte-equivalent
#: to the two CHECK constraints in the migration and to design
#: D3.11 / D3.8a.
HUSK_LEDGER_KINDS: tuple[str, ...] = (
    "observed",
    "loss",
    "redispatched",
    "nudged",
    "notified",
    "retired",
    "refused",
    "terminalized",
)

HUSK_LEDGER_CLASSIFICATIONS: tuple[str, ...] = (
    "BY_DESIGN_IDLE",
    "BY_DESIGN_IDLE_INFERRED",
    "PROTECTED_SURFACE",
    "AMBIGUOUS_SURFACE",
    "UNRECOVERABLE_IDENTITY_LOST",
    "UNRECOVERABLE_OWNER_GONE",
    "UNRECOVERABLE_DISPATCH_FAILING",
    "RECOVERABLE_REUSABLE_PAYLOAD_LOST",
    "RECOVERABLE_RECONSTRUCTABLE",
    "RECOVERABLE_REDISPATCHABLE",
    "SESSION_IDLE_BY_DESIGN",
    "COMPLETED_NOT_LANDED_CHILD",
    "ZOMBIE_TERMINALIZE_TO_MATCH",
    "ZOMBIE_IDLE_SUSPECTED",
    "ZOMBIE_WITH_LIVE_CHILDREN",
    "TORN_INSTANCE_WITHOUT_MAPPING",
    "TORN_SPOOL_PAYLOAD",
    "TORN_STAMP_WITHOUT_SPOOL",
)

HUSK_LEDGER_ACTORS: tuple[str, ...] = ("intake", "husk-recovery")


def _new_uuid() -> str:
    return str(uuid.uuid4())


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _in_clause(values: tuple[str, ...]) -> str:
    """Render a CHECK ``IN`` list from the module-local vocabulary."""
    return ", ".join("'" + value + "'" for value in values)


class HuskRecoveryLedger(SQLModel, table=True):
    """One append-only husk-recovery event (vocabulary in the docstring above)."""

    __tablename__ = "husk_recovery_ledger"
    __table_args__ = (
        CheckConstraint(
            f"kind IN ({_in_clause(HUSK_LEDGER_KINDS)})",
            name="ck_husk_recovery_kind",
        ),
        CheckConstraint(
            f"classification IN ({_in_clause(HUSK_LEDGER_CLASSIFICATIONS)})",
            name="ck_husk_recovery_classification",
        ),
        Index("idx_husk_recovery_instance_created", "instance_id", "created_at"),
        Index("idx_husk_recovery_kind_created", "kind", "created_at"),
        Index(
            "uq_husk_recovery_idempotency_key",
            "idempotency_key",
            unique=True,
            sqlite_where=text("idempotency_key IS NOT NULL"),
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    id: str = Field(
        default_factory=_new_uuid,
        sa_column=Column("id", Text, primary_key=True),
    )
    created_at: str = Field(
        default_factory=_utc_now_iso,
        sa_column=Column("created_at", Text, nullable=False),
    )
    boot_id: Optional[str] = Field(
        default=None, sa_column=Column("boot_id", Text, nullable=True)
    )
    engine_job_id: Optional[str] = Field(
        default=None, sa_column=Column("engine_job_id", Text, nullable=True)
    )
    kind: str = Field(sa_column=Column("kind", Text, nullable=False))
    instance_id: Optional[str] = Field(
        default=None, sa_column=Column("instance_id", Text, nullable=True)
    )
    agent_id: Optional[str] = Field(
        default=None, sa_column=Column("agent_id", Text, nullable=True)
    )
    parent_id: Optional[str] = Field(
        default=None, sa_column=Column("parent_id", Text, nullable=True)
    )
    source_id: Optional[str] = Field(
        default=None, sa_column=Column("source_id", Text, nullable=True)
    )
    identity_key: Optional[str] = Field(
        default=None, sa_column=Column("identity_key", Text, nullable=True)
    )
    intent_kind: Optional[str] = Field(
        default=None, sa_column=Column("intent_kind", Text, nullable=True)
    )
    classification: Optional[str] = Field(
        default=None, sa_column=Column("classification", Text, nullable=True)
    )
    rule: Optional[str] = Field(
        default=None, sa_column=Column("rule", Text, nullable=True)
    )
    evidence: Optional[dict[str, Any]] = Field(
        default=None, sa_column=Column("evidence", JSONBType(), nullable=True)
    )
    actor: Optional[str] = Field(
        default=None, sa_column=Column("actor", Text, nullable=True)
    )
    action: Optional[str] = Field(
        default=None, sa_column=Column("action", Text, nullable=True)
    )
    outcome: Optional[str] = Field(
        default=None, sa_column=Column("outcome", Text, nullable=True)
    )
    idempotency_key: Optional[str] = Field(
        default=None, sa_column=Column("idempotency_key", Text, nullable=True)
    )
    attempts: int = Field(
        default=0,
        sa_column=Column("attempts", Integer, nullable=False, server_default="0"),
    )
    error_class: Optional[str] = Field(
        default=None, sa_column=Column("error_class", Text, nullable=True)
    )
    detail: Optional[dict[str, Any]] = Field(
        default=None, sa_column=Column("detail", JSONBType(), nullable=True)
    )
