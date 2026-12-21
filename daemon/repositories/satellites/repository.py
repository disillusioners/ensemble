"""The ``satellite_audit_events`` writer (D8 — audit-before-signal).

Layer discipline (the ``notify_audit`` / husk-recovery precedent): this
module NEVER builds an engine and NEVER reads an ambient ``POSTGRES_*``
variable — it wraps the CALLER'S engine (the daemon's engine, shared with the
ensure task).

The two commit primitives:

* :meth:`SatelliteAuditRepository.commit` — the generic one-row writer: OWN
  transaction, COMMIT, raise on failure.
* :meth:`SatelliteAuditRepository.commit_kill_pending` — THE audit-before-
  signal primitive (plan §3: "a ``kill-pending`` row is COMMITTED first …
  **DB write fails ⇒ NO kill**"). It refuses (``ValueError``) a row whose
  outcome is not ``kill-pending`` — the primitive cannot be repurposed — and
  otherwise delegates to :meth:`commit`. The caller MUST abort the kill path
  if this raises.
* :meth:`SatelliteAuditRepository.commit_start_pending` — the DD5
  write-ahead-before-start primitive (same refusal contract for
  ``start-pending``).

Reads: :meth:`SatelliteAuditRepository.list_recent` — the operator-facing
tail (most recent first). It RAISES on failure (honest diagnostics — a
silent empty list would read as "nothing ever happened").
"""

from __future__ import annotations

from sqlalchemy import Engine
from sqlmodel import Session, select

from daemon.repositories.satellites.models import (
    OUTCOME_KILL_PENDING,
    OUTCOME_START_PENDING,
    SatelliteAuditEvent,
)

__all__ = ["SatelliteAuditRepository"]


class SatelliteAuditRepository:
    """Writer + reader for the ``satellite_audit_events`` ledger."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    # ── writers ───────────────────────────────────────────────────────────

    def commit(self, row: SatelliteAuditEvent) -> int:
        """Commit ONE audit row in its own transaction. Raises on failure.

        Returns ``1`` (rows written) — the caller-visible success value.
        A failure (engine down, table missing, constraint violation)
        propagates: the audit is the safety substrate, so a silent failure
        is never acceptable.
        """
        if not isinstance(row, SatelliteAuditEvent):
            raise TypeError("commit() expects a SatelliteAuditEvent row")
        with Session(self._engine, expire_on_commit=False) as session:
            session.add(row)
            session.commit()
        return 1

    def commit_kill_pending(self, row: SatelliteAuditEvent) -> int:
        """THE audit-before-signal primitive: commit a ``kill-pending`` row.

        The caller MUST abort the kill path if this raises — the write-ahead
        row is what makes a kill auditable, so no row ⇒ no signal. A row
        that is not ``kill-pending`` is a programming error (:class:`ValueError`)
        — use :meth:`commit` for every other outcome.
        """
        if not isinstance(row, SatelliteAuditEvent):
            raise TypeError("commit_kill_pending() expects a SatelliteAuditEvent row")
        if row.outcome != OUTCOME_KILL_PENDING:
            raise ValueError(
                f"commit_kill_pending() requires outcome={OUTCOME_KILL_PENDING!r}, "
                f"got {row.outcome!r} — use commit() for other outcomes"
            )
        return self.commit(row)

    def commit_start_pending(self, row: SatelliteAuditEvent) -> int:
        """The DD5 write-ahead primitive: commit a ``start-pending`` row.

        Mirrors :meth:`commit_kill_pending` — the row is committed BEFORE the
        start attempt so a crash between kill and start leaves an auditable
        "a start was about to happen" marker (the re-ensure monitor keys on
        the mid-roll window). A row that is not ``start-pending`` is a
        programming error (:class:`ValueError`) — use :meth:`commit` for
        every other outcome.
        """
        if not isinstance(row, SatelliteAuditEvent):
            raise TypeError("commit_start_pending() expects a SatelliteAuditEvent row")
        if row.outcome != OUTCOME_START_PENDING:
            raise ValueError(
                f"commit_start_pending() requires outcome={OUTCOME_START_PENDING!r}, "
                f"got {row.outcome!r} — use commit() for other outcomes"
            )
        return self.commit(row)

    # ── readers ───────────────────────────────────────────────────────────

    def list_recent(self, limit: int = 50) -> list[SatelliteAuditEvent]:
        """The most recent rows, newest first (ISO-8601 TEXT ordering).

        Raises on read failure (see the module docstring).
        """
        safe_limit = int(limit) if limit and int(limit) > 0 else 50
        with Session(self._engine, expire_on_commit=False) as session:
            statement = (
                select(SatelliteAuditEvent)
                .order_by(SatelliteAuditEvent.created_at.desc())
                .limit(safe_limit)
            )
            return list(session.exec(statement))
