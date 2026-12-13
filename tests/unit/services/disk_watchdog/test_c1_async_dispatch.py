"""C1 (fix-round 2) — the PHANTOM DISPATCH regression pins.

The defect: ``dispatch_reclaim_lane`` was SYNC but called
``JobQueueService.enqueue``, whose real member is ``async def``. The
coroutine was never awaited, nothing was enqueued, ``lane_ref`` stayed
"" and the rule-6 anchor was written empty while ``dispatched=True``
was reported. The sync fake hid it.

These tests pin the SHAPE (the real entry point is a coroutine
function), the AWAITED result (a non-empty reference and EXACTLY ONE
lane), the one-shot token, and the reservation VOID on failure.
"""

from __future__ import annotations

import inspect

from daemon.services.disk_watchdog.actuation import DispatchResult
from daemon.services.disk_watchdog.config import WatchdogConfig
from daemon.services.disk_watchdog.evaluator import (
    KIND_DISK_CLEANUP,
    Evaluator,
)
from daemon.services.disk_watchdog.fences import Fences

from .conftest import FakeJobQueueService, make_sample


def _cfg() -> WatchdogConfig:
    return WatchdogConfig(
        mount="/",
        cap_ratio=0.91,
        caution_bytes=100,
        relay_ratio=0.95,
        sample_interval_s=60,
        sustain_s=300,
        valid=True,
        invalid_reason="",
    )


def _sustained(ev: Evaluator):
    return ev.evaluate(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ]
    )


def _actuator(engine, jobs, *, evaluator, fences=None):
    from daemon.services.disk_watchdog.actuation import Actuator

    return Actuator(
        engine,
        _cfg(),
        evaluator=evaluator,
        fences=fences or Fences(engine, _cfg()),
        job_queue_service_provider=lambda: jobs,
        agent_exists=lambda _a: True,
    )


def test_real_enqueue_is_a_coroutine_function():
    """THE SHAPE PIN: ``JobQueueService.enqueue`` is ``async def``.

    If this ever becomes sync again, the awaited call site below is
    wrong and the phantom dispatch could silently return.
    """
    from daemon.services.job_queue_service import JobQueueService

    assert inspect.iscoroutinefunction(JobQueueService.enqueue)


def test_dispatch_entry_is_a_coroutine_function():
    """The dispatcher itself must be async — a sync entry cannot await."""
    from daemon.services.disk_watchdog.actuation import Actuator

    assert inspect.iscoroutinefunction(Actuator.dispatch_reclaim_lane)


async def test_awaited_dispatch_yields_real_lane_ref_and_one_lane(engine):
    """An AWAITED async enqueue produces a NON-EMPTY lane_ref.

    The C1 defect produced ``lane_ref == ""`` with ``dispatched=True``.
    """
    jobs = FakeJobQueueService()
    ev = Evaluator(_cfg())
    act = _actuator(engine, jobs, evaluator=ev)
    result = await act.dispatch_reclaim_lane(_sustained(ev))

    assert isinstance(result, DispatchResult)
    assert result.dispatched is True
    assert result.lane_ref != ""
    assert result.lane_ref == "job-0001"
    # EXACTLY ONE lane — not zero (phantom) and not two.
    assert len(jobs.calls) == 1
    # The commission's typed token grammar survived the await.
    assert jobs.calls[0]["message"].rstrip().endswith("kind=disk-cleanup")


async def test_anchor_carries_the_real_lane_ref(engine):
    """The reservation is STAMPED with the enqueued job's id."""
    from daemon.services.disk_watchdog import storage

    jobs = FakeJobQueueService()
    ev = Evaluator(_cfg())
    fences = Fences(engine, _cfg())
    act = _actuator(engine, jobs, evaluator=ev, fences=fences)
    result = await act.dispatch_reclaim_lane(_sustained(ev))

    anchor = storage.latest_anchor(engine, fences.population())
    assert anchor is not None
    assert anchor.lane_ref == result.lane_ref != ""
    assert anchor.kind == KIND_DISK_CLEANUP


async def test_second_dispatch_of_same_verdict_is_refused(engine):
    """The capability token is ONE-SHOT: a replay enqueues no second lane."""
    jobs = FakeJobQueueService()
    ev = Evaluator(_cfg())
    act = _actuator(engine, jobs, evaluator=ev)
    verdict = _sustained(ev)

    first = await act.dispatch_reclaim_lane(verdict)
    second = await act.dispatch_reclaim_lane(verdict)

    assert first.dispatched is True
    assert second.dispatched is False
    assert len(jobs.calls) == 1


async def test_enqueue_failure_voids_the_reservation(engine):
    """W3 + C1: a failed enqueue leaves NO anchor (the reservation is voided)."""
    from daemon.services.disk_watchdog import storage
    from daemon.services.disk_watchdog.fences import Fences

    class _Boom:
        async def enqueue(self, **_kw):
            raise RuntimeError("queue down")

    ev = Evaluator(_cfg())
    fences = Fences(engine, _cfg())
    act = _actuator(engine, _Boom(), evaluator=ev, fences=fences)
    result = await act.dispatch_reclaim_lane(_sustained(ev))

    assert result.dispatched is False
    assert "voided" in result.refused_reason
    assert storage.latest_anchor(engine, fences.population()) is None
    ok, _next, _view = fences.check_lane_window(KIND_DISK_CLEANUP)
    assert ok is True


async def test_empty_job_id_is_refused_not_reported_as_a_lane(engine):
    """A job object without an id must NOT be reported as a dispatched lane."""

    class _NoId:
        async def enqueue(self, **_kw):
            from types import SimpleNamespace

            return SimpleNamespace(job_id="")

    ev = Evaluator(_cfg())
    fences = Fences(engine, _cfg())
    act = _actuator(engine, _NoId(), evaluator=ev, fences=fences)
    result = await act.dispatch_reclaim_lane(_sustained(ev))

    assert result.dispatched is False
    assert result.lane_ref == ""
    assert "phantom" in result.refused_reason
