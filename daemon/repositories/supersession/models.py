"""SQLModel for the dedicated supersession record (chat-bound instance lifecycle P1).

One table, ``instance_supersessions``: the DEDICATED supersession
record — the state machine (``status``) + handle list
(``released_handles``) + the two routing facts (predecessor /
successor) + the binding key. ONE row per supersession act. The
``instance_ops_audit`` row (action ``instance_supersede``) is the
ACT-SIDE MIRROR ONLY (plan §8.2/§8.6, B2 correction) — the fence and
the reconcile read THIS table, never the ledger.

THE THREE RULES THIS SHAPE ENCODES (plan §8.5, stated here because
they are the reason the columns are what they are):

1. THE FENCE IS ROW EXISTENCE — a row for the predecessor fences it,
   whatever the status: ``pending`` is the in-flight tombstone, \
``committed`` is the settled act, and ``error`` STILL FENCES (a
   permanently-failing release handle does NOT unfence the
   predecessor). ``refused`` is NOT a member of this vocabulary — a
   refused act writes no tombstone; ``refused`` is a LEDGER outcome.
2. THE PARTIAL UNIQUE INDEX ``(predecessor_instance_id) WHERE
   status='pending'`` IS THE IDEMPOTENCY + CONCURRENCY GUARD (plan
   §2.4, D-28): two in-flight tombstones for one predecessor are
   impossible; a concurrent second ``/new`` hits the violation and
   must re-read — the loser re-reads, never overwrites.
3. THE STATUS CHECK IS MIRRORED MODEL-SIDE, BYTE-IDENTICALLY — the
   ``CheckConstraint`` below and the ``CHECK`` in
   ``daemon/migrations/versions/20261213_171634_create_instance_supersessions.sql``
   carry the SAME ``status IN ('pending','committed','error')``
   expression (the husk-ledger precedent,
   ``daemon/repositories/husk_recovery/models.py``, with the model↔DDL
   equivalence pin).

House conventions: every string column is TEXT on both drivers (never
VARCHAR); ISO-8601 TEXT timestamps; JSON-shaped columns use
:class:`~daemon.repositories.infra.types.JSONBType` (JSONB on PG,
JSON/TEXT on SQLite). No FOREIGN KEY anywhere — the instance ids are
plain TEXT wires maintained at the application layer, so the
additive-only migration is rollback-inert. The SQLite-side canonical
DDL is the one ``.sql`` file per table under ``daemon/migrations/versions/``.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import CheckConstraint, Column, Index, Integer, Text, text
from sqlmodel import Field, SQLModel

from daemon.repositories.infra.types import JSONBType

__all__ = [
    "INSTANCE_SUPERSESSION_STATUSES",
    "InstanceSupersession",
]


#: Closed vocabulary — module-local (``daemon/constants.py`` is
#: seal-pinned and is NOT touched by this lane). Keep byte-equivalent
#: to the CHECK constraint in the migration and to plan §8.5.
#: THREE values, not four: a refused act writes no tombstone at all
#: (``refused`` belongs to the LEDGER's act row, never to the state
#: machine), and ``error`` still fences.
INSTANCE_SUPERSESSION_STATUSES: tuple[str, ...] = (
    "pending",
    "committed",
    "error",
)


def _new_uuid() -> str:
    return str(uuid.uuid4())


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _in_clause(values: tuple[str, ...]) -> str:
    """Render a CHECK ``IN`` list from the module-local vocabulary.

    No spaces after the commas — the rendered expression must be
    BYTE-IDENTICAL to the ``CHECK`` line in the migration file
    (plan §8.5's equivalence-pin requirement).
    """
    return ",".join("'" + value + "'" for value in values)


class InstanceSupersession(SQLModel, table=True):
    """One durable supersession record (the fence's marker; plan §8.5).

    Attributes:
        id: Primary key (UUID4).
        created_at: ISO-8601 timestamp (UTC) — the tombstone write.
        settled_at: ISO-8601 timestamp (UTC) of the settle
            (``pending → committed``/``error``); NULL while in flight.
        predecessor_instance_id: The superseded instance (the fenced
            row; stays TERMINATED — the record is orthogonal to the
            status machine). Indexed for the fence's point read.
        successor_instance_id: The successor (NOT NULL — Shape A: S is
            minted BEFORE the tombstone, so the id always exists).
        binding_source_id: The chat binding's source_id (first-class —
            the ledger cannot carry it, which is WHY this table
            exists; plan §8.2 capacity evaluation).
        binding_external_user_id: The chat binding's external_user_id.
        released_handles: JSON list of per-handle receipt entries (plan
            §4.5) — written at settle; NULL while in flight.
        forwarded_chat_rows: Count of pre-T queued CHAT rows forwarded
            to S (P-17(B)/(C)); written by ``write_ahead``/``settle``.
        status: ``pending`` | ``committed`` | ``error`` (CHECK-enforced,
            mirrored byte-identically model-side and in the ``.sql``).
    """

    __tablename__ = "instance_supersessions"
    __table_args__ = (
        CheckConstraint(
            f"status IN ({_in_clause(INSTANCE_SUPERSESSION_STATUSES)})",
        ),
        Index(
            "idx_instance_supersessions_pred",
            "predecessor_instance_id",
        ),
        Index(
            "uq_instance_supersessions_pred_pending",
            "predecessor_instance_id",
            unique=True,
            sqlite_where=text("status='pending'"),
            postgresql_where=text("status='pending'"),
        ),
        Index(
            "idx_instance_supersessions_pending",
            "status",
            "created_at",
            sqlite_where=text("status='pending'"),
            postgresql_where=text("status='pending'"),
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
    settled_at: Optional[str] = Field(
        default=None, sa_column=Column("settled_at", Text, nullable=True)
    )

    predecessor_instance_id: str = Field(
        sa_column=Column("predecessor_instance_id", Text, nullable=False)
    )
    successor_instance_id: str = Field(
        sa_column=Column("successor_instance_id", Text, nullable=False)
    )
    binding_source_id: str = Field(
        sa_column=Column("binding_source_id", Text, nullable=False)
    )
    binding_external_user_id: str = Field(
        sa_column=Column("binding_external_user_id", Text, nullable=False)
    )

    released_handles: Optional[Any] = Field(
        default=None,
        sa_column=Column("released_handles", JSONBType, nullable=True),
    )
    forwarded_chat_rows: int = Field(
        default=0,
        sa_column=Column(
            "forwarded_chat_rows", Integer, nullable=False, server_default="0"
        ),
    )

    status: str = Field(sa_column=Column("status", Text, nullable=False))
