"""The M1 token-ledger repository — the drainer's ONLY write surface.

Learning-engine Phase 3, task T3.1 (the plan's B-D leg: "THE
DRAINER'S WRITE SURFACE, NAMED"). The surface is deliberately tiny:

* :meth:`M1Repository.insert_batch` — ONE transaction per batch (no
  per-row commits). Returns the number of rows inserted.

The drainer (``daemon/services/learning_engine/m1_sink.py``) is the ONLY
caller. A raise here PROPAGATES to the drainer's DROP-and-COUNT
(``db_error``) — it never reaches the model call, because the model call
never calls this repository (the sink only queues rows).

Layer discipline (the husk-recovery repository precedent): this module
NEVER builds an engine and NEVER reads an ambient ``POSTGRES_*``
variable. It wraps the CALLER'S engine; the daemon's boot path injects
the shared engine, and the tests use a throwaway in-memory SQLite
engine.

House precedents followed:

* ``daemon/services/board_service.py:182`` — the service-held-engine
  ``Session`` pattern (``with Session(self._engine) as session:``);
* ``daemon/repositories/custom_agent_configs/repository.py:458`` — the
  bulk ``__table__.insert().values(...)`` shape.
"""

from __future__ import annotations

from typing import Any

from sqlmodel import Session

from daemon.repositories.llm_token_ledger.models import M1

__all__ = ["M1Repository"]


class M1Repository:
    """Batch-write access to the ``llm_token_ledger`` table."""

    def __init__(self, engine: Any) -> None:
        self._engine = engine

    def insert_batch(self, rows: list[dict]) -> int:
        """Insert ``rows`` in ONE transaction; return the row count.

        Args:
            rows: The M1 row dicts (the column set of
                :class:`~daemon.repositories.llm_token_ledger.models.M1`
                minus the autoincrement ``id``). An empty list is a
                no-op that returns ``0`` WITHOUT touching the database.

        Returns:
            The number of rows inserted (``len(rows)``).

        Raises:
            Exception: whatever the driver raises. The raise
                PROPAGATES on purpose — the drainer is the catcher
                (DROP-and-COUNT under ``db_error``), and a silent
                swallow here would turn a write failure into a silent
                measurement loss.
        """
        if not rows:
            return 0
        with Session(self._engine) as session:
            session.execute(M1.__table__.insert().values(rows))
            session.commit()
        return len(rows)
