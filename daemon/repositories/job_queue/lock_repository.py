"""SQLModel-based JobLock Repository implementation."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import List, Sequence

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlmodel import Session as SQLModelSession, select

from .models import (
    JobLock,
    LockReclaimOutcome,
    LockReclaimTarget,
    active_admission_states_sql,
)

logger = logging.getLogger(__name__)


class JobLockSlotNotReleased(RuntimeError):
    """Raised when a reclaimed lock's slot could not be proven free.

    The reclaim transaction rolls back on this exception: a reclaim
    whose slot release cannot be proven inside the transaction does not
    happen (fail-closed — see
    :meth:`LockRepository.reclaim_locks`).
    """


# Subquery used by ``clear_stale_job_locks`` / ``clear_terminal_job_locks``
# to identify job_ids that still hold an active (non-terminal, non-deleted)
# job.
#
# Phase 3: queries admission_state instead of status. Must include BOTH
# 'queued' AND 'active' (C3 fix) — the stale-lock sweep uses this in a
# NOT IN clause. If only 'active' were matched, a 'queued' job that just
# acquired its lock (but hasn't yet transitioned to 'active' in the same
# transaction — the B1 single-transaction window) would have its lock
# race-deleted. Including both states protects the entire admission window.
# The IN-list is built from the shared ``ACTIVE_ADMISSION_STATES``
# constant so the membership set is spelled exactly once.
_ACTIVE_JOB_IDS_SUBQUERY = (
    "SELECT job_id FROM job_queue_items "
    f"WHERE admission_state IN {active_admission_states_sql()} "
    "  AND deleted_at IS NULL"
)


class LockRepository:
    """Persistence layer for job locks."""

    def __init__(self, engine: Engine):
        """Initialize repository with a database engine."""
        self.engine = engine

    def acquire(self, lock: JobLock) -> JobLock:
        """Persist a lock record."""
        with SQLModelSession(self.engine) as session:
            session.add(lock)
            session.commit()
            session.refresh(lock)
            return lock

    def release(self, lock_id: str) -> bool:
        """Release a specific lock by ID. Returns True if found and deleted.

        F09 fix: converted from SELECT-then-DELETE to a single
        ``DELETE ... WHERE ...`` statement. The previous pattern held
        the row in the ORM identity map between read and write, which
        under concurrent callers could observe a row that another
        caller had already deleted (or fail to observe a row another
        caller had just inserted with the same id, depending on
        isolation level). Atomic DELETE makes the read+write a single
        statement so the result is consistent across SQLite and
        PostgreSQL.

        Returns True iff ``rowcount > 0``. We deliberately do NOT use
        ``DELETE ... RETURNING lock_id`` here even though both SQLite
        3.35+ and PostgreSQL support it: with the pysqlite driver,
        RETURNING leaves a cursor open on the connection, and when
        SQLAlchemy commits the transaction at the end of the
        ``engine.begin()`` block it raises
        ``sqlite3.OperationalError: cannot commit transaction - SQL
        statements in progress``. Using ``rowcount`` avoids the
        cursor entirely while preserving atomicity (it is still a
        single DELETE statement, no SELECT first).
        """
        with self.engine.begin() as conn:
            result = conn.execute(
                text(
                    "DELETE FROM job_locks "
                    "WHERE lock_id = :lock_id"
                ),
                {"lock_id": lock_id},
            )
            return (result.rowcount or 0) > 0

    def release_by_job(self, project_id: str, queue_id: str, job_id: str) -> bool:
        """Release lock by job identity. Returns True if found and deleted.

        F09 fix: atomic ``DELETE ... WHERE ...`` instead of
        SELECT-then-DELETE — see :meth:`release` for the rationale.
        Uses ``rowcount`` rather than ``RETURNING`` because the
        pysqlite/SQLite driver errors with "cannot commit
        transaction - SQL statements in progress" when a RETURNING
        cursor is still open at commit time.
        """
        with self.engine.begin() as conn:
            result = conn.execute(
                text(
                    "DELETE FROM job_locks "
                    "WHERE project_id = :project_id "
                    "  AND queue_id = :queue_id "
                    "  AND job_id = :job_id"
                ),
                {
                    "project_id": project_id,
                    "queue_id": queue_id,
                    "job_id": job_id,
                },
            )
            return (result.rowcount or 0) > 0

    def release_by_instance(self, instance_id: str) -> int:
        """Release all locks held by an instance. Returns count of released locks.

        F09 fix: atomic ``DELETE ... WHERE ...`` instead of
        SELECT-then-DELETE — see :meth:`release` for the rationale.
        Uses ``rowcount`` rather than ``RETURNING`` because the
        pysqlite/SQLite driver errors with "cannot commit
        transaction - SQL statements in progress" when a RETURNING
        cursor is still open at commit time.
        """
        with self.engine.begin() as conn:
            result = conn.execute(
                text(
                    "DELETE FROM job_locks "
                    "WHERE instance_id = :instance_id"
                ),
                {"instance_id": instance_id},
            )
            return result.rowcount or 0

    def get_active_locks(self, project_id: str, queue_id: str) -> List[JobLock]:
        """Get all active locks for a queue."""
        with SQLModelSession(self.engine) as session:
            stmt = select(JobLock).where(
                JobLock.project_id == project_id,
                JobLock.queue_id == queue_id,
            )
            return list(session.exec(stmt))

    def get_lock_count(self, project_id: str, queue_id: str) -> int:
        """Count active locks for a queue."""
        with SQLModelSession(self.engine) as session:
            stmt = select(JobLock).where(
                JobLock.project_id == project_id,
                JobLock.queue_id == queue_id,
            )
            return len(list(session.exec(stmt)))

    def get_all_locks(self) -> List[JobLock]:
        """Get all active locks (for startup reconciliation)."""
        with SQLModelSession(self.engine) as session:
            stmt = select(JobLock)
            return list(session.exec(stmt))

    def get_locks_by_instance(self, instance_id: str) -> List[JobLock]:
        """Get all locks held by an instance."""
        with SQLModelSession(self.engine) as session:
            stmt = select(JobLock).where(JobLock.instance_id == instance_id)
            return list(session.exec(stmt))

    def delete_by_project(self, project_id: str) -> int:
        """Delete all locks for a project.
        
        Args:
            project_id: Project identifier.
            
        Returns:
            Number of locks deleted.
        """
        from sqlalchemy import delete as sql_delete
        with SQLModelSession(self.engine) as session:
            stmt = sql_delete(JobLock).where(JobLock.project_id == project_id)
            result = session.exec(stmt)
            session.commit()
            return result.rowcount

    # --------------------------------------------------------
    # C5: ATOMIC PER-SLOT ACQUIRE
    # --------------------------------------------------------

    def try_acquire_slot(
        self,
        lock_id: str,
        project_id: str,
        queue_id: str,
        job_id: str,
        instance_id: str | None,
        slot: int,
    ) -> bool:
        """Atomically claim a specific ``slot`` in the (project_id,
        queue_id) lock space.

        The atomicity is provided by the DB engine via the
        ``uq_job_locks_slot`` UNIQUE constraint on
        ``(project_id, queue_id, lock_slot)`` (see JobLock model
        and migration ``20260619_000001_add_lock_slot_to_job_locks.sql``):

        - SQLite: ``INSERT OR IGNORE``. If a row already exists for
          this (project_id, queue_id, slot), the INSERT is silently
          dropped and rowcount is 0.
        - PostgreSQL: ``INSERT ... ON CONFLICT (project_id, queue_id,
          lock_slot) DO NOTHING``. Same semantics.

        Returns True iff we won the slot (rowcount == 1). Returns
        False if the slot was already taken by another holder.

        Mirrors the dialect-branching pattern in
        ``ExecutionLeaseRepository.try_acquire`` (raw ``text()``
        SQL, branch on ``self.engine.dialect.name``). The atomic
        INSERT is the *only* cross-process synchronisation point —
        the in-process ``asyncio.Lock`` in the manager is no longer
        required for correctness, only removed there for clarity.

        Args:
            lock_id: Pre-generated UUID for the new lock row.
            project_id: Owning project.
            queue_id: Owning queue.
            job_id: Job claiming the slot.
            instance_id: Instance running the job (None allowed).
            slot: Slot index in 0..concurrency_limit-1.
        """
        now = datetime.now(timezone.utc).isoformat()
        dialect = self.engine.dialect.name
        if dialect == "postgresql":
            stmt = text(
                """
                INSERT INTO job_locks
                    (lock_id, project_id, queue_id, job_id,
                     instance_id, lock_slot, acquired_at)
                VALUES
                    (:lock_id, :project_id, :queue_id, :job_id,
                     :instance_id, :slot, :now)
                ON CONFLICT (project_id, queue_id, lock_slot) DO NOTHING
                """
            )
        else:
            stmt = text(
                """
                INSERT OR IGNORE INTO job_locks
                    (lock_id, project_id, queue_id, job_id,
                     instance_id, lock_slot, acquired_at)
                VALUES
                    (:lock_id, :project_id, :queue_id, :job_id,
                     :instance_id, :slot, :now)
                """
            )
        with self.engine.begin() as conn:
            result = conn.execute(
                stmt,
                {
                    "lock_id": lock_id,
                    "project_id": project_id,
                    "queue_id": queue_id,
                    "job_id": job_id,
                    "instance_id": instance_id,
                    "slot": slot,
                    "now": now,
                },
            )
            return (result.rowcount or 0) == 1

    # --------------------------------------------------------
    # C12: STARTUP SWEEP / PERIODIC CLEANUP
    # --------------------------------------------------------

    def clear_stale_job_locks(self) -> int:
        """Bulk-delete every ``job_locks`` row whose job is no longer
        in an active (pending / processing) state.

        An "orphan" lock is one whose ``job_id`` either:

        - No longer exists in ``job_queue_items`` (job was hard-deleted
          or never existed in this DB — e.g. restored from a partial
          backup or written by a different process).
        - Has transitioned to a terminal status
          (``completed``/``failed``/``cancelled``/``dead_letter``).
          The lock should have been released when the job completed;
          a leftover row means the worker crashed between
          ``atomic_transition`` and ``release_queue_lock``, or
          ``release_queue_lock`` itself errored.
        - Has been soft-deleted (``deleted_at IS NOT NULL``).

        Used at daemon startup to clear orphans left behind by a
        previous process that died mid-execution. Idempotent: safe to
        call multiple times. Companion to
        ``InstanceExecutionLease.clear_stale_leases`` (different
        table, same purpose).

        Returns the number of rows deleted. Callers log a warning
        when this is non-zero so operators can audit when orphans
        had to be cleared.
        """
        stmt = text(
            f"""
            DELETE FROM job_locks
            WHERE job_id NOT IN ({_ACTIVE_JOB_IDS_SUBQUERY})
            """
        )
        with self.engine.begin() as conn:
            result = conn.execute(stmt)
            return result.rowcount or 0

    def clear_terminal_job_locks(self) -> int:
        """Periodic cleanup of ``job_locks`` rows for jobs in a
        terminal status.

        Same logic as ``clear_stale_job_locks`` — kept as a separate
        method so periodic-cleanup callers can log differently
        (INFO vs WARNING) and so the call sites document intent
        (startup sweep vs periodic cleanup). One-shot DELETE;
        idempotent.
        """
        return self.clear_stale_job_locks()

    # --------------------------------------------------------
    # HOLDER-DERIVED RECLAIM (seam: job-lock-reaper-act)
    # --------------------------------------------------------

    def reclaim_locks(
        self, targets: Sequence["LockReclaimTarget"]
    ) -> "LockReclaimOutcome":
        """Delete the given lock rows in ONE transaction (idempotent).

        The holder-derived reclaim (seam ``job-lock-reaper-act``). The
        criterion itself lives in
        ``daemon/services/job_lock_reclaim.py``; this method owns the
        TRANSACTION and the slot-visibility proof.

        Transaction shape (the house idiom — ``with self.engine.begin()
        as conn:``, one statement per row, ``rowcount`` as the result):

        * ONE transaction for the WHOLE batch — either every targeted
          row is deleted or none is.
        * Each DELETE is scoped to ``(lock_id, job_id)``: ``lock_id`` is
          minted per acquisition (``try_acquire_slot``), so a row that
          was released and RE-acquired carries a NEW ``lock_id`` and can
          never be hit by a stale enumeration.
        * After each delete the slot is PROVEN free INSIDE the same
          transaction: ``SELECT COUNT(*) FROM job_locks WHERE
          project_id = ... AND queue_id = ... AND lock_slot = ...`` must
          be 0. The ``uq_job_locks_slot`` UNIQUE constraint is what the
          queue's admission check (``try_acquire_slot``) relies on, so
          "no row for this slot" IS "the admission check's INSERT can
          no longer conflict".

          WHY A READ AND NOT A PROBE INSERT: the probe INSERT would be
          the strongest proof, but the PROD-shape PostgreSQL constraint
          trigger ``trg_job_locks_active_guard`` (deferred to COMMIT)
          REQUIRES every ``job_locks`` row to have an ``active``
          JobItem for its ``instance_id`` — a probe row for a LEG-1
          (terminal-job) candidate has no active job, so the probe
          would abort the whole transaction at COMMIT on PostgreSQL
          while passing on SQLite. The read is dialect-neutral and
          proves the same property (the UNIQUE index carries no entry
          for the slot any more).

        * A slot that is NOT free after the delete RAISES
          :class:`JobLockSlotNotReleased` — the transaction rolls back,
          nothing is reclaimed, and the caller reports the failure.
          Fail-closed: a reclaim whose slot release cannot be proven
          does not happen.

        Idempotency: a second pass over the same targets deletes
        nothing (the rows are gone → ``rowcount == 0``) and reports
        ``reclaimed == 0``.

        Args:
            targets: The lock rows to free.

        Returns:
            ``LockReclaimOutcome`` — the deleted ids and the number of
            slots proven free inside the transaction.
        """
        if not targets:
            return LockReclaimOutcome(
                reclaimed=0, reclaimed_lock_ids=(), slots_verified=0
            )

        reclaimed_ids: list[str] = []
        slots_verified = 0
        with self.engine.begin() as conn:
            for target in targets:
                result = conn.execute(
                    text(
                        "DELETE FROM job_locks "
                        "WHERE lock_id = :lock_id AND job_id = :job_id"
                    ),
                    {
                        "lock_id": target.lock_id,
                        "job_id": target.job_id,
                    },
                )
                if not (result.rowcount or 0):
                    # Already gone (idempotent second pass) — nothing to
                    # do and nothing to prove.
                    continue
                reclaimed_ids.append(target.lock_id)
                still_held = conn.execute(
                    text(
                        "SELECT COUNT(*) FROM job_locks "
                        "WHERE project_id = :project_id "
                        "AND queue_id = :queue_id "
                        "AND lock_slot = :lock_slot"
                    ),
                    {
                        "project_id": target.project_id,
                        "queue_id": target.queue_id,
                        "lock_slot": target.lock_slot,
                    },
                ).scalar()
                if still_held:
                    raise JobLockSlotNotReleased(
                        f"lock {target.lock_id} was deleted but slot "
                        f"({target.project_id}/{target.queue_id}/"
                        f"{target.lock_slot}) is still held — the reclaim "
                        "is rolled back (fail closed)"
                    )
                slots_verified += 1
        return LockReclaimOutcome(
            reclaimed=len(reclaimed_ids),
            reclaimed_lock_ids=tuple(reclaimed_ids),
            slots_verified=slots_verified,
        )

