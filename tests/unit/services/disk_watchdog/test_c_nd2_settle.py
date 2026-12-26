"""Phase C — ND-2 settle-by-outcome + fold-ins.

ND-2: ``job_queue_service.enqueue`` commits its JobItem in a worker
thread (``asyncio.to_thread``) — cancelling the await does NOT stop that
thread. Pre-fix, the handler voided the anchor and re-armed the token
while the job COMMITTED: the lane ran unannounced and the 24 h bar stayed
unclaimed. The fix shields the enqueue and settles by the REAL outcome:
a lane that landed keeps its bar (stamped), keeps the token burned, and
is ANNOUNCED; only a no-lane outcome compensates. (The no-lane case is
pinned by ``test_b1_cancellation_dispatch.py``.)

ND-1: the backstop start-failure alert is emitted from BOTH the mint and
adopt paths and BOTH failure shapes (returned False / raised) — one
helper, never log-only.

W-3 residual: the bound-loop (``run_coroutine_threadsafe``) and
fallback (``asyncio.run``) hand-off failures ALERT (rule 5), and the
bound-loop alert task is tracked for the drain.

Drain deadline: ``disarm`` computes ONE deadline (never N×timeout).

Liveness lie: ``last_sample_age_s=None`` publishes NOTHING for the age
gauge — a false 0.0 would read as healthy.
"""

from __future__ import annotations

import asyncio
import threading
import time
from types import SimpleNamespace

import pytest

from daemon.services.disk_watchdog import liveness, storage
from daemon.services.disk_watchdog.actuation import Actuator
from daemon.services.disk_watchdog.evaluator import (
    KIND_DISK_CLEANUP,
    Evaluator,
)
from daemon.services.disk_watchdog.fences import Fences

from .test_b2_review_rounds import (
    _make_drifted_protected,
    _Repo,
    _service,
)
from .test_c1_async_dispatch import _cfg, _sustained


class _CommitsThenWaits:
    """The measured ND-2 shape: the JobItem COMMITS (the worker thread
    finished — cancelling the await cannot stop it) while the enqueue
    coroutine is still in flight; the CALLER is then cancelled and the
    coroutine later RETURNS the committed job."""

    def __init__(self) -> None:
        self.created: list = []
        self.committed = asyncio.Event()
        self.release = asyncio.Event()

    async def enqueue(self, **_kw):
        job = SimpleNamespace(job_id="job-landed-1", admission_state="queued")
        self.created.append(job)  # the row COMMITTED
        self.committed.set()
        await self.release.wait()  # still in flight when the caller is cancelled
        return job


@pytest.mark.asyncio
async def test_nd2_cancelled_settle_keeps_the_real_lane(engine):
    ev = Evaluator(_cfg())
    fences = Fences(engine, _cfg())
    queue = _CommitsThenWaits()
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

    task = asyncio.ensure_future(act.dispatch_reclaim_lane(verdict))
    await asyncio.wait_for(queue.committed.wait(), 5)  # the JobItem COMMITTED
    task.cancel()  # the caller is pause-cancelled mid-dispatch
    await asyncio.sleep(0)  # let the cancellation reach the shield
    queue.release.set()  # the enqueue coroutine now RETURNS the real job
    with pytest.raises(asyncio.CancelledError):
        await task

    # Settlement is COMPLETION-DRIVEN (D1): poll for the stamp + announce.
    for _ in range(300):
        anchor = storage.latest_anchor(engine, fences.population())
        if anchor is not None and anchor.lane_ref and alerts:
            break
        await asyncio.sleep(0.01)

    # The reservation was NOT voided — the lane is REAL and STAMPED.
    anchor = storage.latest_anchor(engine, fences.population())
    assert anchor is not None, "the reservation was voided although the lane landed"
    assert anchor.lane_ref == "job-landed-1"
    # The 24 h bar is CLAIMED (a second lane within 24 h is inadmissible).
    ok, _next, _view = fences.check_lane_window(KIND_DISK_CLEANUP)
    assert ok is False
    # Exactly ONE lane.
    assert len(queue.created) == 1
    # The lane is ANNOUNCED (rule 5 — never unannounced).
    assert len(alerts) == 1
    assert "DISPATCHED" in alerts[0]["text"]
    assert alerts[0]["payload"]["lane_ref"] == "job-landed-1"
    assert alerts[0]["payload"]["settled"] == "cancelled-dispatch"
    # The token stays BURNED — the lane is real (a retry cannot double it).
    assert (
        ev.verify_token(
            verdict.token, kind=verdict.kind, population=verdict.population
        )
        is False
    )


# ── ND-1: the start-failure alert is pinned on BOTH paths ──────────────


@pytest.mark.asyncio
async def test_nd1_adopt_start_failure_alerts(engine, monkeypatch):
    import daemon.services.scheduling_service as scheduling_service

    async def _boom(_sid, _row):
        raise RuntimeError("adapter boom")

    monkeypatch.setattr(scheduling_service, "_rebuild_register_start", _boom)
    repo = _Repo(engine)
    _make_drifted_protected(repo)
    svc, alerter = _service(engine, repo)

    sid = await svc.ensure_backstop_schedule()
    assert sid == "dw-drifted-1"
    hits = [
        call
        for call in alerter.calls
        if "NOT running now" in str(call.get("text", ""))
    ]
    assert hits, "the ADOPT path start failure did NOT alert (log-only)"
    assert hits[0]["payload"]["context"] == "adopt"
    assert "adapter boom" in str(hits[0]["payload"]["error"])


@pytest.mark.asyncio
async def test_nd1_mint_start_failure_alerts(engine, monkeypatch):
    import daemon.services.scheduling_service as scheduling_service

    async def _no(_sid, _row):
        return False

    monkeypatch.setattr(scheduling_service, "_rebuild_register_start", _no)
    repo = _Repo(engine)
    svc, alerter = _service(engine, repo)

    sid = await svc.ensure_backstop_schedule()
    assert sid
    hits = [
        call
        for call in alerter.calls
        if "NOT running now" in str(call.get("text", ""))
    ]
    assert hits, "the MINT path start failure did NOT alert"
    assert hits[0]["payload"]["context"] == "mint"


# ── W-3 residual: bound-loop failure ALERTS ────────────────────────────


@pytest.mark.asyncio
async def test_w3_bound_loop_failure_alerts(engine):
    svc, alerter = _service(engine, _Repo(engine))
    ready = threading.Event()
    holder: dict = {}

    def _loop_main() -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        holder["loop"] = loop
        ready.set()
        loop.run_forever()
        loop.close()

    loop_thread = threading.Thread(target=_loop_main, daemon=True)
    loop_thread.start()
    assert ready.wait(5), "background loop never started"
    bg_loop = holder["loop"]
    svc.loop = bg_loop  # the run_coroutine_threadsafe branch

    async def _boom():
        raise RuntimeError("bound-loop boom")

    worker = threading.Thread(
        target=svc._hand_off, args=(_boom(),), daemon=True
    )
    worker.start()
    worker.join(timeout=5)
    assert not worker.is_alive(), "the bound-loop hand-off hung"

    for _ in range(300):
        if alerter.calls:
            break
        await asyncio.sleep(0.01)
    assert alerter.calls, "a bound-loop hand-off failure emitted NO alert"
    assert "hand-off FAILED" in str(alerter.calls[0].get("text", ""))

    bg_loop.call_soon_threadsafe(bg_loop.stop)
    loop_thread.join(timeout=5)


# ── drain: ONE deadline ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_disarm_drain_uses_one_deadline(engine, monkeypatch):
    import daemon.services.disk_watchdog.service as service_mod

    monkeypatch.setattr(service_mod, "HANDOFF_DRAIN_TIMEOUT_S", 0.3)
    svc, _alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()

    finished: list[str] = []

    async def _slow():
        await asyncio.sleep(1.2)
        finished.append("done")

    svc._hand_off(_slow())  # tracked on-loop task
    started = time.monotonic()
    result = await svc.disarm()
    elapsed = time.monotonic() - started

    # ONE deadline (~0.3 s) — the old 3×10 s loop would take ~3×timeout.
    assert elapsed < 0.7, f"disarm exceeded the single deadline: {elapsed:.2f}s"
    assert result["handoffs_drained"] == 0
    # Let the abandoned task finish cleanly (no pending-task warnings).
    while not finished:
        await asyncio.sleep(0.05)


# ── liveness: a None age is not a healthy 0.0 ──────────────────────────


def test_liveness_none_age_publishes_no_false_zero(gauge_roster_isolated):
    class _Spy:
        def __init__(self):
            self.sets: list = []
            self.publishes = 0

        def set(self, value):
            self.sets.append(value)

        def publish(self, force=False):
            self.publishes += 1
            return True

    spy = _Spy()
    liveness.register_gauges()
    liveness._GAUGES[liveness.GAUGE_LAST_AGE] = spy

    liveness.publish(up=True, last_sample_age_s=None, sustained=False)
    assert spy.sets == [], "None age published a value (the liveness lie)"
    assert spy.publishes == 0

    # Control: a REAL age publishes exactly that value.
    liveness.publish(up=True, last_sample_age_s=12.5, sustained=False)
    assert spy.sets == [12.5]
    assert spy.publishes == 1


@pytest.mark.asyncio
async def test_nd1_mint_raise_alerts_once(engine, monkeypatch):
    """ND-1 path×shape cell: mint + RAISED — exactly ONE alert (the
    raise path must not double-alert through the shared helper)."""
    import daemon.services.scheduling_service as scheduling_service

    async def _boom(_sid, _row):
        raise RuntimeError("mint boom")

    monkeypatch.setattr(scheduling_service, "_rebuild_register_start", _boom)
    repo = _Repo(engine)
    svc, alerter = _service(engine, repo)

    sid = await svc.ensure_backstop_schedule()
    assert sid
    hits = [
        call
        for call in alerter.calls
        if "NOT running now" in str(call.get("text", ""))
    ]
    assert len(hits) == 1, f"mint-raise alerted {len(hits)} times"
    assert hits[0]["payload"]["context"] == "mint"
    assert "mint boom" in str(hits[0]["payload"]["error"])


@pytest.mark.asyncio
async def test_nd1_adopt_return_false_alerts(engine, monkeypatch):
    """ND-1 path×shape cell: adopt + returned False."""
    import daemon.services.scheduling_service as scheduling_service

    async def _no(_sid, _row):
        return False

    monkeypatch.setattr(scheduling_service, "_rebuild_register_start", _no)
    repo = _Repo(engine)
    _make_drifted_protected(repo)
    svc, alerter = _service(engine, repo)

    sid = await svc.ensure_backstop_schedule()
    assert sid == "dw-drifted-1"
    hits = [
        call
        for call in alerter.calls
        if "NOT running now" in str(call.get("text", ""))
    ]
    assert len(hits) == 1
    assert hits[0]["payload"]["context"] == "adopt"
