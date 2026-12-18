"""Instance todo-graph repository (todo-store-core module).

Persistence layer for the ``instance_todo_graphs`` table — the durable
tier of the per-instance todo store. ONE row per owning instance; the
``graph`` column holds the frozen node-list snapshot (the dicts
returned by ``TodoGraphManager.get_all()``) and ``version`` is the
optimistic-concurrency CAS counter.

The repository is intentionally narrow: a thin CAS CRUD layer on top
of :class:`daemon.repositories.todo_graph.models.InstanceTodoGraph`,
mirroring :class:`daemon.repositories.shared_meta_kv.repository.
SharedMetaKVRepository` style — sync methods, one
``with Session(self.engine) as session:`` block per call, and ONE
process-level ``threading.RLock`` around the Session block
(StaticPool serialization; house precedent).

Write protocol (all in ONE transaction, commit is the ack point):

* ``save(instance_id, nodes, expected_version=0)`` — dialect-aware
  ``INSERT ... ON CONFLICT DO NOTHING`` (SQLite and PostgreSQL, the
  same ``_get_dialect_insert`` pattern as the shared-meta-kv
  repository); ``rowcount == 0`` means the row already exists →
  :class:`TodoGraphConflictError`.
* ``save(instance_id, nodes, expected_version>0)`` — guarded
  ``UPDATE ... WHERE instance_id = :id AND version = :expected``;
  ``rowcount == 0`` means a concurrent writer won the CAS →
  :class:`TodoGraphConflictError` (no lost update, ever).

All SQL is dialect-portable (SQLAlchemy Core + SQLModel); no raw
PG-only SQL lives in Python — the ``.sql`` audit artifact under
``daemon/migrations/versions/`` is separate.

Layering: this module does NOT import the service layer.
"""

from __future__ import annotations

import copy
import logging
import threading
from datetime import datetime, timezone

from sqlalchemy import delete as sql_delete
from sqlalchemy import update as sql_update
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from .models import InstanceTodoGraph

logger = logging.getLogger(__name__)


class TodoGraphConflictError(Exception):
    """Raised when a CAS write loses the optimistic-concurrency race.

    ``save`` raises it when the row already exists (expected_version=0
    insert raced a concurrent creator) or the stored ``version`` no
    longer equals ``expected_version`` (a concurrent writer committed
    first). ``delete`` raises it when the stored version moved between
    the caller's load and the delete. Callers
    (:class:`daemon.services.todo_store.PersistentTodoManager`)
    re-load the committed state and retry ONCE.
    """


class TodoGraphRepository:
    """SQLModel-based CAS repository for ``instance_todo_graphs``.

    The repository takes a SQLAlchemy ``Engine`` only — same pattern
    as :class:`daemon.repositories.shared_meta_kv.repository.
    SharedMetaKVRepository` and
    :class:`daemon.repositories.db_connection.repository.
    DbConnectionRepository`. All operations are scoped by the owning
    instance's own row id.

    Concurrency: every method that opens a ``Session`` block holds
    :attr:`_db_lock` — a process-level ``threading.RLock`` — so that
    DB-bound calls serialise on the bound ``Engine``. Under a SQLite
    ``StaticPool`` (the test backend) ``Session(self.engine)`` hands
    the same connection to multiple threads, so without the lock
    concurrent writers and readers corrupt the prepared statement
    cache and raise ``sqlite3.InterfaceError``. The lock wraps ONLY
    the ``with Session(...)`` block.
    """

    def __init__(self, engine: Engine):
        """Initialize the repository with a database engine.

        Args:
            engine: SQLAlchemy engine bound to a SQLite or PostgreSQL
                database. The same engine should be shared across all
                repositories to avoid lock contention.
        """
        self.engine = engine
        # Re-entrant DB-bound serialisation — see the class docstring
        # for the StaticPool race that motivates this lock.
        self._db_lock = threading.RLock()

    def _get_dialect_insert(self, session: Session):
        """Return the dialect-specific insert callable for ON CONFLICT support.

        Generic ``sqlalchemy.insert()`` does not expose
        ``on_conflict_do_nothing()`` — that method is dialect-specific.
        This helper returns the dialect-specific insert callable so the
        caller can chain ``on_conflict_do_nothing`` for both SQLite and
        PostgreSQL. Mirrors
        :meth:`SharedMetaKVRepository._get_dialect_insert`.

        Args:
            session: SQLAlchemy Session whose bound engine determines dialect.

        Returns:
            Dialect-specific insert callable. Both the SQLite and
            PostgreSQL dialect inserts support ``on_conflict_do_nothing``.
        """
        if session.bind is not None and session.bind.dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert as pg_insert
            return pg_insert
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert
        return sqlite_insert

    # ==================== READ ====================

    def load(self, instance_id: str) -> tuple[list[dict] | None, int]:
        """Load the committed graph for ``instance_id``.

        Args:
            instance_id: The owning instance's own row id.

        Returns:
            ``(graph_list, version)`` for an existing row — ``graph_list``
            is a private deep copy (callers may mutate it freely) — or
            ``(None, 0)`` when the row is absent.
        """
        with self._db_lock:
            with Session(self.engine) as session:
                row = session.exec(
                    select(InstanceTodoGraph).where(
                        InstanceTodoGraph.instance_id == instance_id
                    )
                ).first()
                if row is None:
                    return None, 0
                # Deep copy: the deserialized list must never alias a
                # session-owned object the caller could mutate.
                return copy.deepcopy(row.graph), int(row.version)

    # ==================== WRITE (CAS) ====================

    def save(
        self,
        instance_id: str,
        nodes: list[dict],
        expected_version: int,
    ) -> int:
        """Atomically CAS-write the graph for ``instance_id``.

        One transaction; the commit is the ack point.

        Args:
            instance_id: The owning instance's own row id.
            nodes: The frozen node-list snapshot (the dicts returned by
                ``TodoGraphManager.get_all()``).
            expected_version: The version the caller believes the row is
                at. ``0`` means "I believe the row does not exist" and
                takes the INSERT path; ``> 0`` takes the guarded UPDATE
                path.

        Returns:
            The new committed version — ``1`` after a first insert, or
            ``expected_version + 1`` after a guarded update.

        Raises:
            TodoGraphConflictError: ``expected_version == 0`` but a row
                already exists (rowcount 0 from ON CONFLICT DO
                NOTHING), or ``expected_version > 0`` and the stored
                version no longer matches (rowcount 0 — a concurrent
                writer committed first).
        """
        now = datetime.now(timezone.utc).isoformat()
        with self._db_lock:
            with Session(self.engine) as session:
                if expected_version == 0:
                    # First-write path: INSERT ... ON CONFLICT DO NOTHING.
                    # rowcount 0 ⇒ the row already exists (concurrent
                    # creator won) ⇒ conflict, not overwrite.
                    insert_fn = self._get_dialect_insert(session)
                    stmt = insert_fn(InstanceTodoGraph).values(
                        instance_id=instance_id,
                        graph=nodes,
                        version=1,
                        updated_at=now,
                    )
                    stmt = stmt.on_conflict_do_nothing(
                        index_elements=[InstanceTodoGraph.instance_id]
                    )
                    result = session.exec(stmt)
                    if result.rowcount == 0:
                        session.rollback()
                        raise TodoGraphConflictError(
                            "instance_todo_graphs insert raced an existing row: "
                            f"instance_id={instance_id!r} already has a row "
                            "(expected_version=0)"
                        )
                    session.commit()
                    return 1
                # Guarded-update path: CAS on the version column. The
                # WHERE clause carries BOTH the row identity and the
                # expected version, so a concurrent writer's committed
                # bump makes this UPDATE match zero rows.
                stmt = (
                    sql_update(InstanceTodoGraph)
                    .where(
                        InstanceTodoGraph.instance_id == instance_id,
                        InstanceTodoGraph.version == expected_version,
                    )
                    .values(
                        graph=nodes,
                        version=expected_version + 1,
                        updated_at=now,
                    )
                )
                result = session.exec(stmt)
                if result.rowcount == 0:
                    session.rollback()
                    raise TodoGraphConflictError(
                        "instance_todo_graphs CAS lost: "
                        f"instance_id={instance_id!r} is no longer at version "
                        f"{expected_version} (a concurrent writer committed first)"
                    )
                session.commit()
                return expected_version + 1

    def delete(self, instance_id: str, expected_version: int) -> None:
        """CAS-delete the graph row for ``instance_id``.

        Args:
            instance_id: The owning instance's own row id.
            expected_version: The version the caller believes the row is
                at (``0`` for "I believe the row does not exist").

        Raises:
            TodoGraphConflictError: The row is PRESENT but its stored
                version no longer equals ``expected_version``. An
                ABSENT row is a no-op (idempotent clear — done, not an
                error).
        """
        with self._db_lock:
            with Session(self.engine) as session:
                stmt = sql_delete(InstanceTodoGraph).where(
                    InstanceTodoGraph.instance_id == instance_id,
                    InstanceTodoGraph.version == expected_version,
                )
                result = session.exec(stmt)
                if result.rowcount == 1:
                    session.commit()
                    return
                # rowcount 0 ⇒ either absent (idempotent clear) or the
                # version moved under us (conflict). Disambiguate with a
                # SELECT inside the same session (the UPDATE matched
                # nothing, so the transaction is still usable).
                row = session.exec(
                    select(InstanceTodoGraph).where(
                        InstanceTodoGraph.instance_id == instance_id
                    )
                ).first()
                if row is None:
                    session.commit()
                    return
                session.rollback()
                raise TodoGraphConflictError(
                    "instance_todo_graphs delete CAS lost: "
                    f"instance_id={instance_id!r} is no longer at version "
                    f"{expected_version} (a concurrent writer committed first)"
                )

    # ==================== DIAGNOSTIC ====================

    def row_count(self) -> int:
        """Number of stored rows (diagnostic/test convenience)."""
        with self._db_lock:
            with Session(self.engine) as session:
                return len(list(session.exec(select(InstanceTodoGraph))))
