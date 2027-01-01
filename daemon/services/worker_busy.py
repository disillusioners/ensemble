"""Canonical derivation of the number of worker threads currently holding a task.

Single source of truth shared by the metrics gauge (F11) and the fleet
capacity summary. The binding lives on the worker's heartbeat
(``worker._heartbeat._current_task_id``); this module only READS it.

LOUD-FAILURE CONTRACT: a worker whose ``_heartbeat`` or whose
``_heartbeat._current_task_id`` is unreadable MUST raise (AttributeError
or a dedicated exception). This function NEVER returns a fabricated 0
for an unreadable binding — that lie is the defect this module exists
to cure. Callers are responsible for containment (log at ERROR, skip
publish / represent "unknown" as None).
"""


def count_busy_workers(workers) -> int:
    """Count workers CURRENTLY HOLDING a task.

    Reads ``worker._heartbeat._current_task_id`` directly — no defaulting
    getattr anywhere on this path.
    """
    busy = 0
    for worker in workers:
        if worker._heartbeat._current_task_id is not None:
            busy += 1
    return busy
