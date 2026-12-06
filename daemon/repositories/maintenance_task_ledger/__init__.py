"""Repository package for the ``maintenance_task_ledger`` — the proof store.

* ``models`` — :class:`MaintenanceTaskLedger` SQLModel (the pinned
  schema: composite PK ``(task_id, window_key)``, TEXT ISO timestamps,
  ``JSONBType`` proof column).
* ``repository`` — :class:`MaintenanceTaskLedgerRepository`, the SYNC
  store the engine consumes by duck typing (async callers bridge with
  ``asyncio.to_thread``).

WHY THIS PACKAGE EXISTS
=======================
The maintenance CATALOG says what SHOULD run; this ledger says what HAS
run, when, and with what result. The ledger is the ONLY source of truth
for a task's done-ness: the catalog file carries no done-ness at all, so
editing it can never silently un-do work — the proof lives in the
database.

RETENTION BOUND (bounded from birth)
====================================
At most ONE row per run-once task (``window_key = 'once'``) plus ONE
row per check-config task per monthly window (``window_key =
'YYYY-MM'``), pruned to the newest ``keep_windows`` windows (default
12). The prune NEVER deletes a run-once row and NEVER deletes the
newest successful row of a check-config task — the proven-good history
of every check-config task survives even when its window falls out of
the retained set. The resulting bound is ``#run-once tasks +
#check-config tasks × (keep_windows + 1)`` rows.
"""

from .models import (
    STATUS_DONE,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_UNVERIFIED,
    STATUSES,
    TASK_TYPE_CHECK_CONFIG,
    TASK_TYPE_RUN_ONCE,
    TASK_TYPES,
    WINDOW_ONCE,
    MaintenanceTaskLedger,
)
from .repository import MaintenanceTaskLedgerRepository

__all__ = [
    "MaintenanceTaskLedger",
    "MaintenanceTaskLedgerRepository",
    "TASK_TYPES",
    "TASK_TYPE_RUN_ONCE",
    "TASK_TYPE_CHECK_CONFIG",
    "STATUSES",
    "STATUS_PENDING",
    "STATUS_UNVERIFIED",
    "STATUS_FAILED",
    "STATUS_DONE",
    "WINDOW_ONCE",
]
