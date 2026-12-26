"""D1 — settlement is driven by the INNER future's completion.

The defect: the settle ``await enqueue_future`` sat INSIDE the cancellable
handler, so one ``_cancel_all_tasks`` pass cancelled the inner enqueue
task while the ``to_thread`` worker had already committed the row →
``job=None`` → void + release → a LANDED lane with no rule-6 anchor,
silent, second lane admissible (measured lanes=2; on PG a fresh sequence
id makes the idempotency key useless).

The fix: a synchronous done-callback on the inner future settles by its
OWN completion — real job → stamp + announce (D4); real exception →
compensate + alert; cancelled AFTER entry → UNKNOWN → FAIL-CLOSED
(reserved, token burned, CRITICAL alert — D3); cancelled WITHOUT entry →
provably no job → compensate. The ``compensated`` ledger guarantees at
most ONE void + ONE release (D2).
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from daemon.services.disk_watchdog import storage
from daemon.services.disk_watchdog.actuation import Actuator
from daemon.services.disk_watchdog.evaluator import (
    KIND_DISK_CLEANUP,
    Evaluator,
)
from daemon.services.disk_watchdog.fences import Fences

from .conftest import FakeJobQueueService
from .test_c1_async_dispatch import _cfg, _sustained


class _CommitsThenWaits:
    """The measured shape: the JobItem COMMITS (the worker thread
    finished) while the enqueue coroutine is still in flight; the caller
    is cancelled and the coroutine later RETURNS the committed job."""

    def __init__(self) -> None:
        self.created: list = []
        self.committed = asyncio.Event()
        self.release = asyncio.Event()
        self.kwargs: list[dict] = []

    async def enqueue(self, **kw):
        self.kwargs.append(kw)
        job = SimpleNamespace(job_id="job-landed-1", admission_state="queued")
        self.created.append(job)
        self.committed.set()
        await self.release.wait()
        return job


class _EntersThenCancels:
    """The enqueue ENTERS (the worker may commit) and is then cancelled —
    the provably-UNKNOWN shape."""

    def __init__(self) -> None:
        self.calls = 0

    async def enqueue(self, **_kw):
        self.calls += 1
        raise asyncio.CancelledError()


def _mk_act(engine, queue, alerts, tracked=None):
    async def emitter(*, severity, text, payload, **_extra):
        alerts.append({"severity": severity, "text": text, "payload": payload})

    ev = Evaluator(_cfg())
    fences = Fences(engine, _cfg())
    act = Actuator(
        engine,
        _cfg(),
        evaluator=ev,
        fences=fences,
        job_queue_service_provider=lambda: queue,
        agent_exists=lambda _a: True,
        skill_head_guard_required=False,
        alert_emitter=emitter,
        task_tracker=(tracked.append if tracked is not None else None),
    )
    return ev, fences, act


async def _wait_for(predicate, tries=300):
    for _ in range(tries):
        if predicate():
            return True
        await asyncio.sleep(0.01)
    return False


# ── (a) a single cancel pass + a LANDED job → STAMPED, one lane ────────


@pytest.mark.asyncio
async def test_d1a_cancel_after_commit_stamps_the_landed_lane(engine):
    queue = _CommitsThenWaits()
    alerts: list[dict] = []
    tracked: list = []
    ev, fences, act = _mk_act(engine, queue, alerts, tracked)
    verdict = _sustained(ev)

    task = asyncio.ensure_future(act.dispatch_reclaim_lane(verdict))
    await asyncio.wait_for(queue.committed.wait(), 5)  # the row COMMITTED
    task.cancel()  # ONE _cancel_all_tasks-shaped pass
    await asyncio.sleep(0)
    queue.release.set()  # the enqueue coroutine RETURNS the real job
    with pytest.raises(asyncio.CancelledError):
        await task

    settled = await _wait_for(
        lambda: (
            storage.latest_anchor(engine, fences.population()) is not None
            and bool(
                storage.latest_anchor(engine, fences.population()).lane_ref
            )
        )
    )
    anchor = storage.latest_anchor(engine, fences.population())
    assert settled, "the landed lane's anchor was never stamped"
    assert anchor.lane_ref == "job-landed-1"
    ok, _next, _view = fences.check_lane_window(KIND_DISK_CLEANUP)
    assert ok is False  # the 24 h bar is CLAIMED
    assert len(queue.created) == 1  # exactly ONE lane
    assert (
        ev.verify_token(
            verdict.token, kind=verdict.kind, population=verdict.population
        )
        is False
    )  # the token stays burned — the lane is real

    assert await _wait_for(lambda: bool(alerts))
    assert any("DISPATCHED" in a["text"] for a in alerts)
    # D4: the announce ran on a TRACKED task.
    assert tracked, "the announce task was not tracked (D4)"


# ── (b) cancelled BEFORE entry → provably no job → compensate ──────────


@pytest.mark.asyncio
async def test_d1b_cancelled_before_entry_compensates(engine):
    queue = _CommitsThenWaits()  # never entered
    alerts: list[dict] = []
    ev, fences, act = _mk_act(engine, queue, alerts)
    verdict = _sustained(ev)
    anchor_id = fences.record_anchor(KIND_DISK_CLEANUP, "")
    assert (
        ev.consume_token(
            verdict.token, kind=verdict.kind, population=verdict.population
        )
        is True
    )

    fut = asyncio.get_running_loop().create_future()
    fut.cancel()
    settlement = {"settled": False, "compensated": False}
    act._settle_dispatch_by_outcome(
        fut,
        anchor_id=anchor_id,
        verdict=verdict,
        entered=False,  # the wrapper never ran → provably no job
        settlement=settlement,
        agent_id="ari",
        kind=KIND_DISK_CLEANUP,
        reason="test",
        requester=None,
    )

    assert storage.latest_anchor(engine, fences.population()) is None
    ok, _next, _view = fences.check_lane_window(KIND_DISK_CLEANUP)
    assert ok is True  # a clean retry is admissible
    assert (
        ev.verify_token(
            verdict.token, kind=verdict.kind, population=verdict.population
        )
        is True
    )  # re-armed for the clean retry
    await _wait_for(lambda: bool(alerts))
    assert alerts and alerts[0]["payload"]["action"] == "compensated"


# ── (c) cancelled AFTER entry → UNKNOWN → FAIL-CLOSED ──────────────────


@pytest.mark.asyncio
async def test_d1c_cancelled_after_entry_is_unknown_and_reserved(engine):
    queue = _EntersThenCancels()
    alerts: list[dict] = []
    ev, fences, act = _mk_act(engine, queue, alerts)
    verdict = _sustained(ev)

    with pytest.raises(asyncio.CancelledError):
        await act.dispatch_reclaim_lane(verdict)
    await asyncio.sleep(0.1)

    anchor = storage.latest_anchor(engine, fences.population())
    assert anchor is not None, "UNKNOWN outcome must NOT void the reservation"
    assert anchor.lane_ref == ""
    ok, _next, view = fences.check_lane_window(KIND_DISK_CLEANUP)
    assert ok is False, f"the 24 h bar must stand on UNKNOWN: {view}"
    assert (
        ev.verify_token(
            verdict.token, kind=verdict.kind, population=verdict.population
        )
        is False
    )  # the token is NOT released
    assert alerts and alerts[0]["severity"] == "critical"
    assert alerts[0]["payload"]["action"] == "reserved-unknown"


# ── (d) the idempotency key is pinned (mutant M6) ──────────────────────


@pytest.mark.asyncio
async def test_d1d_enqueue_carries_the_anchor_idempotency_key(engine):
    jobs = FakeJobQueueService()
    alerts: list[dict] = []
    ev, fences, act = _mk_act(engine, jobs, alerts)
    verdict = _sustained(ev)

    result = await act.dispatch_reclaim_lane(verdict)
    assert result.dispatched is True
    anchor = storage.latest_anchor(engine, fences.population())
    assert anchor is not None and anchor.lane_ref == result.lane_ref
    assert jobs.calls[0]["idempotency_key"] == f"disk-watchdog:{anchor.id}"


# ── D2: at most ONE void + ONE release per reservation ─────────────────


@pytest.mark.asyncio
async def test_d2_compensation_runs_at_most_once(engine):
    alerts: list[dict] = []
    ev, fences, act = _mk_act(engine, _CommitsThenWaits(), alerts)
    verdict = _sustained(ev)
    anchor_id = fences.record_anchor(KIND_DISK_CLEANUP, "")
    assert (
        ev.consume_token(
            verdict.token, kind=verdict.kind, population=verdict.population
        )
        is True
    )

    settlement = {"settled": False, "compensated": False}
    act._compensate_and_alert(
        anchor_id, verdict, settlement, text="first", payload={"action": "one"}
    )
    act._compensate_and_alert(
        anchor_id, verdict, settlement, text="second", payload={"action": "two"}
    )
    await asyncio.sleep(0.05)

    assert len(alerts) == 1, f"double compensation: {len(alerts)} alerts"
    assert storage.latest_anchor(engine, fences.population()) is None
