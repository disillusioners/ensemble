"""The husk-recovery ledger repository — engine-passed, append-only.

Layer discipline: this module NEVER builds an engine and NEVER reads an
ambient ``POSTGRES_*`` variable. It wraps the CALLER'S engine; tests use
a throwaway in-memory SQLite engine and no ``InstanceManager`` is
constructed.

Surface (mechanics only, no policy):

* :meth:`HuskRecoveryLedgerRepository.append` — the ONLY mutator. One
  ``INSERT ... ON CONFLICT (idempotency_key) DO NOTHING``; returns
  ``"written"`` or ``"echo"``. A closed-vocabulary violation is a
  CHECK failure and propagates (FAIL-CLOSED).
* :meth:`HuskRecoveryLedgerRepository.latest_per_instance` — one
  latest row per instance id.
* :meth:`HuskRecoveryLedgerRepository.counts_by` — grouped counts by
  ``kind`` / ``classification`` (the rising counters).

Lane-side selectors are added in Seam C; there is deliberately no
update or delete method here.
"""

from __future__ import annotations

from typing import Any, Iterable, Literal

from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select as sqlmodel_select

from daemon.repositories.husk_recovery.models import HuskRecoveryLedger

__all__ = ["HuskRecoveryLedgerRepository"]


def _is_idempotency_violation(exc: BaseException) -> bool:
    """Only a UNIQUE-idempotency-key violation means ``echo``.

    Every other integrity error (notably a closed-vocabulary CHECK
    failure) MUST propagate — an unknown ``kind`` / ``classification``
    can never be silently swallowed as a duplicate.
    """
    orig = getattr(exc, "orig", exc)
    # Use the DBAPI message ONLY: ``str(IntegrityError)`` also embeds
    # the full SQL text (which names idempotency_key in the UPSERT
    # clause), so it would mislabel a CHECK failure as an echo.
    message = str(orig).upper()
    if getattr(orig, "pgcode", None) == "23505":
        return "IDEMPOTENCY_KEY" in message
    return "UNIQUE" in message and "IDEMPOTENCY_KEY" in message


class HuskRecoveryLedgerRepository:
    """Append-only ledger operations over a caller-owned SQLAlchemy engine."""

    def __init__(self, engine: Any) -> None:
        self._engine = engine

    def append(self, row: HuskRecoveryLedger) -> Literal["written", "echo"]:
        """Append one row; return ``"written"`` or ``"echo"``.

        The database's partial UNIQUE index on ``idempotency_key`` is
        the claim: a concurrent duplicate loses the race and gets an
        ``echo``. ``ON CONFLICT DO NOTHING`` keeps that race to one
        statement. SQLite additionally falls back to an IntegrityError
        discrimination for older SQLite versions / plain-index schemas.
        """
        # ``exclude_none`` keeps JSON columns at SQL NULL: SQLAlchemy's
        # JSON binder otherwise serializes Python None to the literal
        # string 'null'. Omitted columns take their DB defaults.
        values: dict[str, Any] = row.model_dump(exclude_none=True)
        idempotency_index_where = HuskRecoveryLedger.__table__.c.idempotency_key.isnot(
            None
        )
        dialect_name = self._engine.dialect.name
        if dialect_name == "postgresql":
            statement = (
                postgresql.insert(HuskRecoveryLedger)
                .values(**values)
                .on_conflict_do_nothing(
                    index_elements=["idempotency_key"],
                    index_where=idempotency_index_where,
                )
            )
        else:
            statement = (
                sqlite.insert(HuskRecoveryLedger)
                .values(**values)
                .on_conflict_do_nothing(
                    index_elements=["idempotency_key"],
                    index_where=idempotency_index_where,
                )
            )

        with Session(self._engine) as session:
            try:
                result = session.execute(statement)
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                if _is_idempotency_violation(exc):
                    return "echo"
                raise
            return "echo" if result.rowcount == 0 else "written"

    def latest_per_instance(
        self, instance_ids: Iterable[str]
    ) -> dict[str, HuskRecoveryLedger]:
        """Return the newest ledger row per requested instance id."""
        ids = list(instance_ids)
        if not ids:
            return {}
        statement = (
            sqlmodel_select(HuskRecoveryLedger)
            .where(HuskRecoveryLedger.instance_id.in_(ids))
            .order_by(HuskRecoveryLedger.created_at.desc())
        )
        latest: dict[str, HuskRecoveryLedger] = {}
        with Session(self._engine) as session:
            for row in session.exec(statement).all():
                if row.instance_id and row.instance_id not in latest:
                    latest[row.instance_id] = row
        return latest

    def counts_by(
        self,
        *,
        kind: str | None = None,
        classification: str | None = None,
    ) -> list[tuple[str | None, str | None, int]]:
        """Grouped ``(kind, classification, count)`` rows, optionally filtered."""
        statement = select(
            HuskRecoveryLedger.kind,
            HuskRecoveryLedger.classification,
            func.count(HuskRecoveryLedger.id),
        ).group_by(HuskRecoveryLedger.kind, HuskRecoveryLedger.classification)
        if kind is not None:
            statement = statement.where(HuskRecoveryLedger.kind == kind)
        if classification is not None:
            statement = statement.where(
                HuskRecoveryLedger.classification == classification
            )
        with Session(self._engine) as session:
            return [(row[0], row[1], int(row[2])) for row in session.execute(statement)]
