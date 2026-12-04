"""SQLModel table definition for the M1 token ledger (learning-engine P3 T3.1).

One table, ``llm_token_ledger``: ONE ROW PER LLM CALL that produced
usage, at the ELEVEN in-scope emission sites (D3.2 / ``phase3-plan.md``
§3.1). It is the ONLY table the cost spine adds.

THE SCHEMA CONTRACT IS PINNED (T3.1) — a parallel lane writes the
rollup SQL and the fixture DDL against these EXACT column names:

======================  ==================================  ==========
column                  type                               nullability
======================  ==================================  ==========
``id``                  int PK, autoincrement              NOT NULL
``instance_id``         str                                NULLABLE
``site``                str (one of the eleven labels)    NOT NULL
``call_ordinal``        int (process-local sequence)       NOT NULL
``model``               str (model / cluster label)        NULLABLE
``input_tokens``        int                                NULLABLE
``output_tokens``       int                                NULLABLE
``total_tokens``        int                                NULLABLE
``attempt``             int (default 1)                   NOT NULL
``usage_missing``       bool (default false)               NOT NULL
``created_at``          datetime                           NOT NULL
======================  ==================================  ==========

WHY THE NULLABLE SHAPE (D3.3):

* ``instance_id`` is NULLABLE and NULL rows are **RECORDED, NEVER
  SKIPPED** — a skipped row corrupts the global total while the
  per-instance rollup (a recursive CTE over ``instances.parent_id``)
  excludes NULLs. A row with no instance is still a row.
* the token columns are NULLABLE with the ``usage_missing`` flag: a
  provider that reports no usage yields a row with NULL token columns
  and ``usage_missing = TRUE`` — the CALL is counted, its tokens are
  not invented.
* ``call_ordinal`` is a PROCESS-LOCAL monotonic sequence assigned at
  enqueue (the T3.1 wording "the call ordinal" is unspecified — see
  the phase-3 report's GAP 2). It orders the calls of one process; it
  is NOT a global sequence and carries no cross-process meaning.

House conventions: every string column is TEXT on both drivers (never
VARCHAR); the index name is byte-identical across the model, the
``.sql`` migration and the PostgreSQL mirror in
``daemon/manager.py::_ensure_postgres_columns`` (the 3-site pin).
The SQLite-side canonical DDL is the one ``.sql`` file per table under
``daemon/migrations/versions/``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, Column, DateTime, Index, Integer, Text, text
from sqlmodel import Field, SQLModel

__all__ = ["M1", "M1_TABLE_NAME", "M1_INDEX_NAME"]


#: The table name — byte-identical in the model, the ``.sql`` migration
#: and the PostgreSQL mirror.
M1_TABLE_NAME = "llm_token_ledger"

#: The single index (on ``instance_id``) — byte-identical across the
#: three surfaces (model ``__table_args__`` / ``.sql`` / PG mirror).
M1_INDEX_NAME = "idx_llm_token_ledger_instance_id"


def _utc_now() -> datetime:
    """Return the current UTC time as a timezone-aware datetime."""
    return datetime.now(timezone.utc)


class M1(SQLModel, table=True):
    """One LLM call's token usage (the M1 token-ledger row)."""

    __tablename__ = M1_TABLE_NAME
    __table_args__ = (
        Index(M1_INDEX_NAME, "instance_id"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    instance_id: Optional[str] = Field(
        default=None, sa_column=Column("instance_id", Text, nullable=True)
    )
    site: str = Field(sa_column=Column("site", Text, nullable=False))
    call_ordinal: int = Field(
        sa_column=Column("call_ordinal", Integer, nullable=False)
    )
    model: Optional[str] = Field(
        default=None, sa_column=Column("model", Text, nullable=True)
    )
    input_tokens: Optional[int] = Field(
        default=None, sa_column=Column("input_tokens", Integer, nullable=True)
    )
    output_tokens: Optional[int] = Field(
        default=None, sa_column=Column("output_tokens", Integer, nullable=True)
    )
    total_tokens: Optional[int] = Field(
        default=None, sa_column=Column("total_tokens", Integer, nullable=True)
    )
    attempt: int = Field(
        default=1,
        sa_column=Column(
            "attempt",
            Integer,
            nullable=False,
            server_default=text("1"),
        ),
    )
    usage_missing: bool = Field(
        default=False,
        sa_column=Column(
            "usage_missing",
            Boolean,
            nullable=False,
            server_default=text("FALSE"),
        ),
    )
    created_at: datetime = Field(
        default_factory=_utc_now,
        sa_column=Column(
            "created_at",
            DateTime(timezone=True),
            nullable=False,
        ),
    )
