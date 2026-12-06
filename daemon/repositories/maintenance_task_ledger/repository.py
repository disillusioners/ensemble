"""Repository for the ``maintenance_task_ledger`` — the durable proof store.

Sync methods, engine-injected ctor (``daemon/repositories/maintenance_runs/repository.py``
precedent); async callers bridge with ``asyncio.to_thread``.

WHAT THIS STORE IS (and is not)
===============================
The repository is a DUMB STORE. It owns NO task semantics: no
selection ("which task should run next"), no retry counting ("has this
been tried three times?"), no "done" rule ("does this evidence prove
success?"). Those belong to the engine. This store only:

* persists a row per ``(task_id, window_key)``,
* reads rows back as plain dicts, and
* prunes the window history so the table stays BOUNDED.

The engine module consumes this API BY DUCK TYPING and never imports
this module — so the method names and signatures below are the
contract.

THE UPSERT CONTRACT (read this before calling it)
=================================================
``upsert`` is an INSERT-OR-UPDATE keyed on the composite primary key
``(task_id, window_key)``. The rule is:

    **An argument left as ``None`` is UNSPECIFIED — the stored value
    is KEPT. Only the arguments you actually pass are written.**

Consequences (both intentional):

* ``task_type`` and ``status`` have no default — they are ALWAYS
  written (they are the two facts every row must carry).
* ``attempts`` defaults to ``0`` on INSERT when unspecified; a stored
  ``attempts`` is preserved when the argument is ``None``.
* A stored column can never be NULLed out through this API. To clear
  a value, write the empty value instead: ``last_error=""`` clears
  the error text, ``evidence={}`` clears the proof. (The engine never
  needs a NULL-only state — a row's status carries the meaning, and
  the error text is a history field, not a tri-state.)
* ``created_at`` is stamped on INSERT and never rewritten;
  ``updated_at`` is stamped on EVERY write.

The write is a single dialect-aware ``INSERT ... ON CONFLICT DO
UPDATE`` (PostgreSQL / SQLite), so a concurrent writer cannot race a
stale SELECT-then-INSERT loop — the shared-meta-KV precedent.

THE PRUNE CONTRACT (the retention bound)
========================================
``prune`` keeps the table bounded:

* A RUN-ONCE row is NEVER deleted — never, whatever its window key
  says. A run-once row is identified by EITHER marker
  (``window_key == 'once'`` OR ``task_type == 'run-once'``); both are
  honoured, so a malformed row is still spared.
* For check-config tasks, the window rows are ranked by their window
  key (lexical order == chronological order for the ``'YYYY-MM'``
  shape) and only the newest ``keep_windows`` windows SURVIVE. The
  window ranking is over the STORED windows, NOT over the wall clock:
  a ledger that deleted its history because the lane stalled for a
  month would erase its own proof.
* The newest SUCCESSFUL row of every check-config task is NEVER
  deleted — even when its window falls out of the retained set. The
  proven-good history of every task therefore survives the prune.

The resulting bound: ``#run-once tasks + #check-config tasks ×
(keep_windows + 1)`` rows (the ``+1`` is the protected newest
success per check-config task).
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from sqlalchemy import and_, delete as sql_delete, func, or_
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from daemon.services.timestamps import now_utc_iso

from .models import (
    STATUS_DONE,
    TASK_TYPE_CHECK_CONFIG,
    WINDOW_ONCE,
    MaintenanceTaskLedger,
)

logger = logging.getLogger(__name__)


class MaintenanceTaskLedgerRepository:
    """Sync store for the ``maintenance_task_ledger`` proof table."""

    def __init__(self, engine: Engine) -> None:
        """Initialize the repository.

        Args:
            engine: Shared SQLAlchemy engine (created once at the
                manager level and passed to every repository — the
                snapshot-repo / maintenance-runs pattern). The same
                engine should be shared across repositories to avoid
                lock contention.
        """
        self.engine = engine

    # ── internals ─────────────────────────────────────────────────────

    def _dialect_insert(self):
        """Return the dialect-specific insert callable for upserts.

        Generic ``sqlalchemy.insert()`` does not expose
        ``on_conflict_do_update()`` — that method is dialect-specific.
        Mirrors ``SharedMetaKVRepository._get_dialect_insert``.

        Returns:
            The PostgreSQL or SQLite dialect insert callable.
        """
        if self.engine.dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert as pg_insert

            return pg_insert
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        return sqlite_insert

    @staticmethod
    def _row_to_dict(row: MaintenanceTaskLedger) -> dict[str, Any]:
        """Render a row as a plain dict.

        The dict carries BOTH ``evidence_json`` (the column name) and
        ``evidence`` (the upsert parameter name) with the SAME value,
        so a consumer may read either spelling.

        Args:
            row: The ORM row to render.

        Returns:
            A plain dict of the row's columns.
        """
        evidence = row.evidence_json
        return {
            "task_id": row.task_id,
            "window_key": row.window_key,
            "task_type": row.task_type,
            "status": row.status,
            "attempts": row.attempts,
            "first_attempted_at": row.first_attempted_at,
            "last_attempted_at": row.last_attempted_at,
            "completed_at": row.completed_at,
            "last_error": row.last_error,
            "evidence_json": evidence,
            "evidence": evidence,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }

    @staticmethod
    def _is_run_once(row: MaintenanceTaskLedger) -> bool:
        """Whether the row is a run-once row (never prunable).

        Either marker counts: the window key ``'once'`` OR the task
        type ``'run-once'``. A malformed row (one marker only) is
        still spared — the prune errs toward keeping.

        Args:
            row: The ORM row to classify.

        Returns:
            ``True`` when the row must never be pruned.
        """
        return row.window_key == WINDOW_ONCE or row.task_type != TASK_TYPE_CHECK_CONFIG

    # ── reads ─────────────────────────────────────────────────────────

    def get_row(self, task_id: str, window_key: str) -> Optional[dict[str, Any]]:
        """Fetch one row by its composite key.

        Args:
            task_id: The catalog task id.
            window_key: The cadence window (``'once'`` or ``'YYYY-MM'``).

        Returns:
            A plain dict of the row, or ``None`` when no such row
            exists.
        """
        with Session(self.engine) as session:
            stmt = (
                select(MaintenanceTaskLedger)
                .where(MaintenanceTaskLedger.task_id == task_id)
                .where(MaintenanceTaskLedger.window_key == window_key)
            )
            row = session.exec(stmt).first()
        return self._row_to_dict(row) if row is not None else None

    def list_rows(self, task_id: Optional[str] = None) -> list[dict[str, Any]]:
        """List rows, optionally restricted to one task.

        The ordering is deterministic (``task_id``, then ``window_key``)
        so a caller can render the list without sorting it itself.

        Args:
            task_id: Restrict to this task when given; ``None`` lists
                every row.

        Returns:
            A list of plain row dicts (empty when there are none).
        """
        with Session(self.engine) as session:
            stmt = select(MaintenanceTaskLedger)
            if task_id is not None:
                stmt = stmt.where(MaintenanceTaskLedger.task_id == task_id)
            stmt = stmt.order_by(
                MaintenanceTaskLedger.task_id,
                MaintenanceTaskLedger.window_key,
            )
            rows = list(session.exec(stmt))
        return [self._row_to_dict(row) for row in rows]

    def latest_success(self, task_id: str) -> Optional[dict[str, Any]]:
        """The newest VERIFIED success of a task.

        Only ``status='done'`` rows count — a ``failed`` /
        ``unverified`` / ``pending`` row is NOT a success and is never
        returned. Among the successes, the one with the GREATEST
        ``completed_at`` wins (TEXT ISO sorts lexicographically ==
        chronologically).

        A ``done`` row WITHOUT a ``completed_at`` is malformed (the
        stamp is written only on a verified success) and is skipped —
        the same rows are excluded from the prune's protected set, so
        the two reads agree on what "success" means.

        Args:
            task_id: The catalog task id.

        Returns:
            A plain dict of the newest successful row, or ``None`` when
            the task has NEVER succeeded.
        """
        with Session(self.engine) as session:
            stmt = (
                select(MaintenanceTaskLedger)
                .where(MaintenanceTaskLedger.task_id == task_id)
                .where(MaintenanceTaskLedger.status == STATUS_DONE)
                .where(MaintenanceTaskLedger.completed_at.is_not(None))
                .order_by(MaintenanceTaskLedger.completed_at.desc())
                .limit(1)
            )
            row = session.exec(stmt).first()
        return self._row_to_dict(row) if row is not None else None

    def count(self) -> int:
        """The number of rows in the ledger.

        Returns:
            The row count (0 on an empty table).
        """
        with Session(self.engine) as session:
            stmt = select(func.count()).select_from(MaintenanceTaskLedger)
            return int(session.exec(stmt).one())

    # ── writes ────────────────────────────────────────────────────────

    def upsert(
        self,
        *,
        task_id: str,
        window_key: str,
        task_type: str,
        status: str,
        attempts: Optional[int] = None,
        first_attempted_at: Optional[str] = None,
        last_attempted_at: Optional[str] = None,
        completed_at: Optional[str] = None,
        last_error: Optional[str] = None,
        evidence: Optional[dict] = None,
        now_iso: Optional[str] = None,
    ) -> None:
        """Insert-or-update the row for ``(task_id, window_key)``.

        An argument left as ``None`` is UNSPECIFIED and KEEPS the
        stored value; see the module docstring for the full contract.

        Args:
            task_id: The catalog task id.
            window_key: The cadence window (``'once'`` / ``'YYYY-MM'``).
            task_type: ``'run-once'`` | ``'check-config'`` — always
                written.
            status: ``'pending'`` | ``'unverified'`` | ``'failed'`` |
                ``'done'`` — always written.
            attempts: The attempt count for this window. Unspecified
                keeps the stored value; ``0`` on a fresh row.
            first_attempted_at: ISO-8601 UTC stamp of the first
                attempt (unspecified keeps the stored value).
            last_attempted_at: ISO-8601 UTC stamp of the latest
                attempt.
            completed_at: ISO-8601 UTC stamp of the VERIFIED success.
            last_error: The most recent failure reason.
            evidence: The proof payload (stored in ``evidence_json``).
            now_iso: The write stamp. Defaults to
                ``now_utc_iso()``.

        Returns:
            None. The write is committed before the call returns.
        """
        stamp = now_iso if now_iso is not None else now_utc_iso()

        values: dict[str, Any] = {
            "task_id": task_id,
            "window_key": window_key,
            "task_type": task_type,
            "status": status,
            # The INSERT path needs a non-NULL value for the NOT NULL
            # counter; the UPDATE path only touches it when the caller
            # actually specified it.
            "attempts": 0 if attempts is None else int(attempts),
            "first_attempted_at": first_attempted_at,
            "last_attempted_at": last_attempted_at,
            "completed_at": completed_at,
            "last_error": last_error,
            "evidence_json": evidence,
            "created_at": stamp,
            "updated_at": stamp,
        }

        # The UPDATE set carries ONLY the specified columns — an
        # unspecified column is simply absent from the SET list, so it
        # keeps its stored value. `created_at` is never in the set.
        updates: dict[str, Any] = {
            "task_type": task_type,
            "status": status,
            "updated_at": stamp,
        }
        if attempts is not None:
            updates["attempts"] = int(attempts)
        if first_attempted_at is not None:
            updates["first_attempted_at"] = first_attempted_at
        if last_attempted_at is not None:
            updates["last_attempted_at"] = last_attempted_at
        if completed_at is not None:
            updates["completed_at"] = completed_at
        if last_error is not None:
            updates["last_error"] = last_error
        if evidence is not None:
            updates["evidence_json"] = evidence

        insert = self._dialect_insert()
        stmt = insert(MaintenanceTaskLedger).values(**values).on_conflict_do_update(
            index_elements=["task_id", "window_key"],
            set_=updates,
        )
        with Session(self.engine) as session:
            session.exec(stmt)
            session.commit()

    def prune(self, *, keep_windows: int, now_iso: str) -> int:
        """Delete the window rows that fall out of the retention bound.

        The rules (see the module docstring for the reasoning):

        * a run-once row is NEVER deleted;
        * for check-config tasks only the newest ``keep_windows``
          window keys survive (lexical order == chronological order);
        * the newest SUCCESSFUL row of every check-config task is never
          deleted, even when its window is out of the retained set;
        * a row whose ``updated_at`` is NEWER than ``now_iso`` is never
          deleted — it was written after the reference instant of this
          prune (a concurrent writer, or a clock that moved backwards).
          A skip is logged at WARNING so a clock-jump-induced stall is
          visible rather than silent.

        Args:
            keep_windows: How many of the newest windows to KEEP per
                check-config task. ``0`` keeps none (only the
                protected successes survive).
            now_iso: The reference instant of the prune (ISO-8601 UTC
                TEXT). Rows written after it are spared.

        Returns:
            The number of deleted rows.
        """
        keep = max(0, int(keep_windows))

        with Session(self.engine) as session:
            stmt = select(MaintenanceTaskLedger)
            rows = list(session.exec(stmt))

            windowed = [row for row in rows if not self._is_run_once(row)]
            if not windowed:
                return 0

            # The newest `keep` window keys survive; everything older is
            # a candidate for deletion.
            windows = sorted({row.window_key for row in windowed}, reverse=True)
            stale_windows = set(windows[keep:])
            if not stale_windows:
                return 0

            # The newest successful row of every task is protected.
            protected: set[tuple[str, str]] = set()
            newest_success: dict[str, tuple[str, str]] = {}
            for row in windowed:
                if row.status != STATUS_DONE or not row.completed_at:
                    continue
                current = newest_success.get(row.task_id)
                if current is None or row.completed_at > current[0]:
                    newest_success[row.task_id] = (row.completed_at, row.window_key)
            protected = {(tid, wk) for tid, (_stamp, wk) in newest_success.items()}

            victims: list[tuple[str, str]] = []
            skipped_newer = 0
            for row in windowed:
                if row.window_key not in stale_windows:
                    continue
                if (row.task_id, row.window_key) in protected:
                    continue
                if row.updated_at and now_iso and row.updated_at > now_iso:
                    skipped_newer += 1
                    continue
                victims.append((row.task_id, row.window_key))

            if skipped_newer:
                logger.warning(
                    "maintenance_task_ledger.prune: skipped %d row(s) written "
                    "after the reference instant (updated_at > now_iso=%s) — "
                    "clock skew or a concurrent writer",
                    skipped_newer,
                    now_iso,
                )

            if not victims:
                return 0

            conditions = [
                and_(
                    MaintenanceTaskLedger.task_id == task_id,
                    MaintenanceTaskLedger.window_key == window_key,
                )
                for task_id, window_key in victims
            ]
            result = session.exec(
                sql_delete(MaintenanceTaskLedger).where(or_(*conditions))
            )
            session.commit()
            return int(result.rowcount or 0)


__all__ = ["MaintenanceTaskLedgerRepository"]
