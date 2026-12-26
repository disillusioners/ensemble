"""B1/R1 — a dispatch CANCELLED after the reservation must compensate.

The defect: the reservation was voided only inside ``except Exception``
around the enqueue. ``asyncio.CancelledError`` is a ``BaseException`` —
it escaped, leaving the anchor with ``lane_ref=''`` (rule 6 barred the
population for 24 h) and the one-shot token burned: the phantom-dispatch
symptom via cancellation (reachable through a pause-cancelled graph task
awaiting a ``run_now`` dispatch).

The fix wraps the ENTIRE post-reservation remainder in
``try / except BaseException`` and compensates before RE-RAISING: the
reserved anchor is voided (the rule-6 window re-opens) and the burned
token is re-armed (``Evaluator.release_token``), so a retry is not
blocked. This test goes RED if that compensation is removed.
"""

from __future__ import annotations

import asyncio

import pytest

from daemon.services.disk_watchdog import storage
from daemon.services.disk_watchdog.actuation import Actuator
from daemon.services.disk_watchdog.evaluator import (
    KIND_DISK_CLEANUP,
    Evaluator,
)
from daemon.services.disk_watchdog.fences import Fences

from .conftest import FakeJobQueueService
from .test_c1_async_dispatch import _actuator, _cfg, _sustained


class _CancellingQueue:
    """An enqueue that is CANCELLED mid-dispatch (after the reservation)."""

    def __init__(self) -> None:
        self.calls = 0

    async def enqueue(self, **_kw):
        self.calls += 1
        raise asyncio.CancelledError()


@pytest.mark.asyncio
async def test_cancelled_dispatch_after_entry_is_unknown_and_reserved(engine):
    """D1 (SUPERSEDES the B1 blanket-compensation pin): a cancellation
    AFTER the enqueue was ENTERED is UNKNOWN — the to_thread worker may
    have committed the row. FAIL-CLOSED: the anchor stays RESERVED (the
    24 h bar stands), the token stays burned, and a CRITICAL alert says
    so. (The provably-no-job case — cancelled BEFORE entry — still
    compensates; pinned in ``test_d1_settle_by_future.py``.)"""
    ev = Evaluator(_cfg())
    fences = Fences(engine, _cfg())
    queue = _CancellingQueue()
    alerts: list[dict] = []

    async def emitter(*, severity, text, payload, **_extra):
        alerts.append({"severity": severity, "text": text, "payload": payload})

    act = Actuator(
        engine,
        _cfg(),
        evaluator=ev,
        fences=fences,
        job_queue_service_provider=lambda: queue,
        agent_exists=lambda _a: True,
        skill_head_guard_required=False,
        alert_emitter=emitter,
    )
    verdict = _sustained(ev)
    assert verdict.sustained and verdict.token

    with pytest.raises(asyncio.CancelledError):
        await act.dispatch_reclaim_lane(verdict)
    await asyncio.sleep(0.1)  # let the tracked alert task run

    anchor = storage.latest_anchor(engine, fences.population())
    assert anchor is not None, "UNKNOWN outcome voided the reservation"
    assert anchor.lane_ref == ""
    ok, _next_allowed, view = fences.check_lane_window(KIND_DISK_CLEANUP)
    assert ok is False, f"the 24 h bar must stand on UNKNOWN: {view}"
    assert queue.calls == 1
    # the token is NOT released — the lane may exist.
    assert (
        ev.verify_token(
            verdict.token, kind=verdict.kind, population=verdict.population
        )
        is False
    )
    assert alerts and alerts[0]["severity"] == "critical"
    assert alerts[0]["payload"]["action"] == "reserved-unknown"
