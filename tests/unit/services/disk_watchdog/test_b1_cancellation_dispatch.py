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
async def test_cancelled_dispatch_voids_reservation_and_rearms_token(engine):
    ev = Evaluator(_cfg())
    fences = Fences(engine, _cfg())
    queue = _CancellingQueue()
    act = _actuator(engine, queue, evaluator=ev, fences=fences)
    verdict = _sustained(ev)
    assert verdict.sustained and verdict.token

    with pytest.raises(asyncio.CancelledError):
        await act.dispatch_reclaim_lane(verdict)

    # (a) the RESERVATION is VOIDED — rule 6 is admissible again (NOT +24 h).
    assert storage.latest_anchor(engine, fences.population()) is None
    ok, _next_allowed, view = fences.check_lane_window(KIND_DISK_CLEANUP)
    assert ok is True, f"rule-6 window still barred after cancellation: {view}"
    # no lane exists from the cancelled attempt.
    assert queue.calls == 1

    # (b) the burned TOKEN was RE-ARMED — the retry is not blocked.
    assert (
        ev.verify_token(
            verdict.token, kind=verdict.kind, population=verdict.population
        )
        is True
    )

    # ...and the SAME verdict now dispatches for real (exactly one lane).
    jobs = FakeJobQueueService()
    act2 = _actuator(engine, jobs, evaluator=ev, fences=fences)
    again = await act2.dispatch_reclaim_lane(verdict)
    assert again.dispatched is True
    assert again.lane_ref == "job-0001"
    assert len(jobs.calls) == 1
