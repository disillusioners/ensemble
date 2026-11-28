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


    def find_terminal_task_on_non_terminal_instances(self, limit: int = 200) -> list[dict[str, Any]]:
        """Class-4 detection (husk-recovery lane, C5b).

        Non-terminal instances whose LATEST task has a terminal status
        (completed/failed/cancelled), excluding the known-healthy turn-end
        shape (instance status == 'idle' AND latest task == 'completed').
        Newest-first, bounded by ``limit``. Status-agnostic over the task
        status (the lane classifier applies the act split).
        """
        from sqlalchemy import text as _text

        sql = _text(
            """
            SELECT i.instance_id AS instance_id,
                   i.status AS instance_status,
                   i.parent_id AS parent_id,
                   i.metadata AS metadata,
                   t.id AS task_id,
                   t.work_id AS work_id,
                   t.status AS task_status,
                   t.created_at AS task_terminal_at
            FROM instances i
            JOIN task t ON t.instance_id = i.instance_id
            WHERE i.status NOT IN ('completed','error','terminated','failed')
              AND t.id = (SELECT MAX(t2.id) FROM task t2 WHERE t2.instance_id = i.instance_id)
              AND t.status IN ('completed','failed','cancelled')
              AND NOT (i.status = 'idle' AND t.status = 'completed')
              AND NOT EXISTS (
                    SELECT 1 FROM task t3
                    WHERE t3.instance_id = i.instance_id
                      AND t3.status IN ('pending','running','paused','processing')
              )
            ORDER BY t.created_at DESC
            LIMIT :limit
            """
        )
        rows: list[dict[str, Any]] = []
        with Session(self._engine) as session:
            try:
                result = session.execute(sql, {"limit": int(limit)})
                for r in result.mappings().all():
                    d = dict(r)
                    d.setdefault("live_task_count", 0)
                    d.setdefault("mq_ready_count", 0)
                    d.setdefault("live_jobitem", False)
                    rows.append(d)
            except Exception:
                rows = []
        return rows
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
    def has_key(self, key: str) -> bool:
        """Return True if a row with this idempotency key exists (committed act)."""
        if not key:
            return False
        statement = select(HuskRecoveryLedger.id).where(
            HuskRecoveryLedger.idempotency_key == key
        )
        with Session(self._engine) as session:
            row = session.execute(statement).first()
        return row is not None

    def attempts_for(self, instance_id: str) -> int:
        """Count act rows + refused:race/timeout rows for this instance."""
        statement = select(func.count(HuskRecoveryLedger.id)).where(
            HuskRecoveryLedger.instance_id == instance_id,
            HuskRecoveryLedger.kind.in_(
                ["redispatched", "nudged", "notified", "retired", "terminalized", "refused"]
            ),
        )
        with Session(self._engine) as session:
            value = session.execute(statement).scalar()
        return int(value or 0)

    def latest_observed(self, instance_id: str) -> "HuskRecoveryLedger | None":
        """Return the newest ``observed`` row for this instance, if any."""
        statement = (
            select(HuskRecoveryLedger)
            .where(
                HuskRecoveryLedger.instance_id == instance_id,
                HuskRecoveryLedger.kind == "observed",
            )
            .order_by(HuskRecoveryLedger.created_at.desc())
            .limit(1)
        )
        with Session(self._engine) as session:
            return session.execute(statement).scalars().first()

    def prune_observed_before(self, cutoff_iso: str, limit: int) -> int:
        """Delete up to ``limit`` ``observed`` rows older than ``cutoff_iso``."""
        with Session(self._engine) as session:
            rows = session.execute(
                select(HuskRecoveryLedger.id).where(
                    HuskRecoveryLedger.kind == "observed",
                    HuskRecoveryLedger.created_at < cutoff_iso,
                ).limit(limit)
            ).all()
            ids = [r[0] for r in rows]
            if not ids:
                return 0
            from sqlalchemy import delete as _delete

            stmt = _delete(HuskRecoveryLedger).where(HuskRecoveryLedger.id.in_(ids))
            result = session.execute(stmt)
            session.commit()
            return int(result.rowcount or 0)

