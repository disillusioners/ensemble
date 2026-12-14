"""The ``instance_supersessions`` repository (chat-bound instance lifecycle P1).

Layer discipline: this module NEVER builds an engine and NEVER reads an
ambient ``POSTGRES_*`` variable. It wraps the CALLER'S engine (the
husk-recovery ledger repository precedent); the supersession act passes
the SAME engine/session to this repository AND to the
``instance_ops_audit`` repository — the shared-session seam of plan
§2.3 S5a: the ``instance_supersessions`` INSERT and the
``instance_ops_audit`` INSERT share ONE Session and commit ONCE;
neither module opens its own session for that write.

Surface:

* :meth:`InstanceSupersessionRepository.write_ahead` — the Tier-2
  write-ahead INSERT (``status='pending'``) inside the CALLER'S
  Session. Adds + flushes; the caller's commit decides the outcome.
* :meth:`InstanceSupersessionRepository.settle` — the settle write
  (``pending → committed``/``error``) with the released-handles
  receipt. Own transaction; defensive (a settle failure is logged,
  never raised — the row stays ``pending`` and the reconcile retries).
* :meth:`InstanceSupersessionRepository.get_for_predecessor` — THE
  FENCE'S READ (plan §3.1): the indexed point read by
  ``predecessor_instance_id``. Returns the row or ``None``; a READ
  FAILURE raises :class:`SupersessionReadError` — NEVER a safe
  default. "No record" and "read failed" are DIFFERENT OUTCOMES
  (ruling O-1): a safe default would silently treat a DB blip as "not
  superseded".
* :meth:`InstanceSupersessionRepository.list_pending` — the
  reconcile's work list (plan §9.1 step 1); defensive (a read failure
  logs and returns ``[]`` — the next tick retries).
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Engine
from sqlmodel import Session, select

from daemon.repositories.supersession.models import (
    INSTANCE_SUPERSESSION_STATUSES,
    InstanceSupersession,
)

logger = logging.getLogger(__name__)

__all__ = [
    "INSTANCE_SUPERSESSION_STATUSES",
    "InstanceSupersessionRepository",
    "STATUS_COMMITTED",
    "STATUS_ERROR",
    "STATUS_PENDING",
    "SupersessionReadError",
]


#: The record's status vocabulary — re-exported for callers that need
#: it without importing the model module (byte-identical with the
#: model's ``CheckConstraint`` and the migration's ``CHECK``).
STATUS_PENDING = "pending"
STATUS_COMMITTED = "committed"
STATUS_ERROR = "error"


class SupersessionReadError(Exception):
    """The fence's dedicated-table read FAILED (ruling O-1).

    Distinct from "no record" (which is ``None``): a read failure means
    the fence could NOT determine whether the target is superseded. The
    fence's read-error posture (``fail_open`` DEFAULT / ``fail_closed``
    operator OPT-IN, plan §7.6) is the CALLER's decision — this error
    carries the distinction so the caller can map it to the typed
    ``supersession-read-failed`` token (never
    ``superseded-target-refused``).
    """


class InstanceSupersessionRepository:
    """Writer + readers for the ``instance_supersessions`` record.

    Constructed with the daemon engine (the same engine the
    ``instance_ops_audit`` repository uses — the two INSERTs of the
    supersession act MUST share one Session, plan §2.3 S5a).
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    # ─────────────────────────────────────────────────────────────────
    # Tier-2 write-ahead — the SHARED-SESSION seam (plan §2.3 S5a)
    # ─────────────────────────────────────────────────────────────────
    def write_ahead(
        self,
        session: Session,
        *,
        predecessor_instance_id: str,
        successor_instance_id: str,
        binding_source_id: str,
        binding_external_user_id: str,
        forwarded_chat_rows: int = 0,
    ) -> str:
        """INSERT the pending tombstone inside the CALLER'S session.

        The record is written BEFORE the terminate (plan §9.3): from
        this row's commit onward the predecessor is fenced, regardless
        of what happens to the terminate. This method only ``add``s and
        ``flush``es — the caller's commit decides the outcome, so the
        ``instance_ops_audit`` INSERT of the same act commits in the
        SAME transaction (the shared-session seam; neither module opens
        its own session for this write).

        A violation of the partial unique index
        ``uq_instance_supersessions_pred_pending`` (a concurrent second
        act for the same predecessor) raises ``IntegrityError`` and the
        caller's transaction rolls back BOTH rows — the loser re-reads,
        never overwrites (plan §2.4, D-28).

        Returns:
            The record row id (captured BEFORE the caller's commit —
            commit expires the row's attributes).
        """
        row = InstanceSupersession(
            predecessor_instance_id=predecessor_instance_id,
            successor_instance_id=successor_instance_id,
            binding_source_id=binding_source_id,
            binding_external_user_id=binding_external_user_id,
            forwarded_chat_rows=forwarded_chat_rows,
            status=STATUS_PENDING,
        )
        session.add(row)
        # Flush so an INSERT failure (closed vocabulary, unique-index
        # violation) surfaces HERE, inside the caller's transaction,
        # rather than at the caller's commit.
        session.flush()
        return row.id

    # ─────────────────────────────────────────────────────────────────
    # Settle — pending → committed / error (plan §2.3 S7)
    # ─────────────────────────────────────────────────────────────────
    def settle(
        self,
        *,
        id: str,
        status: str,
        released_handles: Any | None = None,
        forwarded_chat_rows: int | None = None,
        settled_at: str | None = None,
    ) -> None:
        """Settle a record row to ``committed`` / ``error``.

        ``status`` must be a member of the closed vocabulary (the DB
        CHECK enforces it too). ``released_handles`` is the §4.5
        receipt list; ``settled_at`` defaults to now (UTC ISO-8601).

        Defensive (the house ``settle_audit`` posture): a settle
        failure is logged, never raised — the row stays ``pending`` and
        the reconcile (plan §9) retries it on the next pass.
        """
        if status not in INSTANCE_SUPERSESSION_STATUSES:
            logger.error(
                "instance_supersessions: settle refused unknown status %r "
                "for row %s (vocabulary: %s)",
                status,
                id,
                ", ".join(INSTANCE_SUPERSESSION_STATUSES),
            )
            return
        if settled_at is None:
            settled_at = datetime.now(timezone.utc).isoformat()
        try:
            with Session(self._engine) as session:
                row = session.get(InstanceSupersession, id)
                if row is None:
                    logger.warning(
                        "instance_supersessions: settle target %s not found", id
                    )
                    return
                row.status = status
                row.settled_at = settled_at
                if released_handles is not None:
                    row.released_handles = released_handles
                if forwarded_chat_rows is not None:
                    row.forwarded_chat_rows = forwarded_chat_rows
                session.add(row)
                session.commit()
        except Exception as exc:  # noqa: BLE001 — settle is best-effort
            logger.error(
                "instance_supersessions: settle failed for row %s: %s: %s",
                id,
                type(exc).__name__,
                exc,
            )

    # ─────────────────────────────────────────────────────────────────
    # Readers
    # ─────────────────────────────────────────────────────────────────
    def get_for_predecessor(
        self, *, predecessor_instance_id: str
    ) -> InstanceSupersession | None:
        """THE FENCE'S READ (plan §3.1) — indexed point read.

        Returns the LATEST record row for the predecessor (``ORDER BY
        created_at DESC LIMIT 1`` on ``idx_instance_supersessions_pred``),
        or ``None`` when no row exists. The fence's predicate is ROW
        EXISTENCE, whatever the status.

        ⚠ NOT defensive on purpose (ruling O-1): a read failure raises
        :class:`SupersessionReadError` — a defensive safe default here
        would silently treat a DB blip as "not superseded". The
        CALLER's posture (``fail_open`` default / ``fail_closed``
        opt-in, plan §7.6) decides what a read error means.

        Raises:
            SupersessionReadError: the read itself failed.
        """
        try:
            with Session(self._engine) as session:
                stmt = (
                    select(InstanceSupersession)
                    .where(
                        InstanceSupersession.predecessor_instance_id
                        == predecessor_instance_id
                    )
                    .order_by(InstanceSupersession.created_at.desc())
                    .limit(1)
                )
                return session.exec(stmt).first()
        except Exception as exc:  # noqa: BLE001 — O-1: raise, never a default
            raise SupersessionReadError(
                "instance_supersessions read failed for predecessor "
                f"{predecessor_instance_id}: {type(exc).__name__}: {exc}"
            ) from exc

    def list_pending(self, *, limit: int = 100) -> list[InstanceSupersession]:
        """The reconcile's work list (plan §9.1 step 1).

        Every record row with ``status='pending'``, oldest first (the
        partial index ``idx_instance_supersessions_pending`` covers the
        scan). Defensive: a read failure logs and returns ``[]`` — the
        reconcile's next tick retries, and the house's aggregate
        ``audit_pending`` surface shows a rising count if the reconcile
        were broken.
        """
        try:
            with Session(self._engine) as session:
                stmt = (
                    select(InstanceSupersession)
                    .where(InstanceSupersession.status == STATUS_PENDING)
                    .order_by(InstanceSupersession.created_at.asc())
                    .limit(limit)
                )
                return list(session.exec(stmt).all())
        except Exception as exc:  # noqa: BLE001 — defensive (house posture)
            logger.error(
                "instance_supersessions: pending list failed: %s: %s",
                type(exc).__name__,
                exc,
            )
            return []
