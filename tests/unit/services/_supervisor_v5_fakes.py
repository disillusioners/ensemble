"""Shared fakes for the v5 scheduled-fire supervisor pins.

THE VERDICT LADDER lives HERE (M9): the fake ladder was copy-pasted
byte-for-byte into ``test_scheduled_fire_supervisor_pins.py`` and
``test_supervisor_riders_b4_pins.py``. One copy, imported by both — a
drift between the two fakes would make the two pin files disagree about
what the REAL classifier means.

The module name deliberately does NOT match pytest's ``python_files``
patterns (``test_*.py`` / ``*_test.py``), so it is never COLLECTED as a
test module — the census of both packs is unchanged by its existence.

This is a support module, NOT a test module: it holds no test functions.
"""

from __future__ import annotations

from typing import Any

from daemon.repositories.source.repository import DeliveryVerdict, LineageVerdict


def _verdict_from_evidence(evidence: list[dict[str, Any]]) -> DeliveryVerdict:
    """The fake's ladder — mirrors the real classifier's §3.2 ordering."""
    if not evidence:
        return DeliveryVerdict(LineageVerdict.NO_DELIVERY)
    rows = tuple(evidence)
    for row in rows:
        status = str(row.get("task_status") or "")
        if status in ("pending", "running", "paused"):
            return DeliveryVerdict(LineageVerdict.LIVE, evidence_nonempty=True, tasks=rows)
        if status in ("completed", "failed", "cancelled"):
            return DeliveryVerdict(
                LineageVerdict.LANDED,
                outcome="completed" if status == "completed" else "error",
                evidence_nonempty=True, tasks=rows,
            )
    for row in rows:
        state = str(row.get("admission_state") or "")
        if state in ("queued", "active"):
            return DeliveryVerdict(LineageVerdict.LIVE, evidence_nonempty=True, job_items=rows)
        if state == "done":
            return DeliveryVerdict(
                LineageVerdict.LANDED,
                outcome="completed" if str(row.get("terminal_reason")) == "completed" else "error",
                evidence_nonempty=True, job_items=rows,
            )
        if state == "dead":
            return DeliveryVerdict(LineageVerdict.DEAD, outcome="error",
                                   evidence_nonempty=True, job_items=rows)
    for row in rows:
        status = str(row.get("message_status") or "")
        if status in ("pending", "ready", "processing", "retrying"):
            return DeliveryVerdict(LineageVerdict.LIVE, evidence_nonempty=True, messages=rows)
    return DeliveryVerdict(LineageVerdict.BEGAN, evidence_nonempty=True, messages=rows)


__all__ = ["_verdict_from_evidence"]
