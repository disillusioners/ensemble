"""D3 — polish round pins.

NEW-1: EXACTLY ONE DISPATCHED alert per normal dispatch (the settle
callback announces only on the cancellation path; both paths share the
``("dispatched_lane", lane_ref)`` key) with the REAL telemetry.

H7: a BEHAVIOURAL pin — the extracted ``_report_disk_watchdog_arming_failure``
publishes up=0 and AWAITS the report exactly once (a bare ``emit`` never
runs — the pin catches it).

H6 legs: the real ``DiskSampler`` on a bad mount returns None but the
``on_tick`` health check still alerts; the threshold leg (30 s silent,
300 s alerts).
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from .conftest import FakeJobQueueService
from .test_b2_review_rounds import _Repo, _service, _StubSampler
from .test_c1_async_dispatch import _actuator, _sustained


async def _wait_for(predicate, tries=300):
    for _ in range(tries):
        if predicate():
            return True
        await asyncio.sleep(0.01)
    return False


# ── NEW-1: one DISPATCHED alert, real telemetry ────────────────────────


@pytest.mark.asyncio
async def test_new1_exactly_one_dispatched_alert_with_real_telemetry(engine):
    jobs = FakeJobQueueService()
    svc, alerter = _service(
        engine, _Repo(engine), sampler=_StubSampler(), jobs=jobs
    )
    # The service's OWN actuator (alert_emitter wired) — the mutant path
    # (settle announcing on a normal dispatch) must be observable.
    verdict = _sustained(svc.evaluator)

    outcome = await svc.follow_through(verdict, reason="new1")
    assert outcome["dispatched"] is True
    # Let any (mutant) spawned announce task run before counting.
    await asyncio.sleep(0.1)

    dispatched = [
        call
        for call in alerter.calls
        if "DISPATCHED" in str(call.get("text", ""))
    ]
    assert len(dispatched) == 1, (
        f"expected EXACTLY ONE dispatched alert, got {len(dispatched)}: "
        f"{[c.get('text') for c in dispatched]}"
    )
    # The REAL telemetry from the verdict — never 0.0 / 0 B.
    assert dispatched[0]["used_ratio"] == verdict.used_ratio
    assert dispatched[0]["avail_bytes"] == verdict.avail_bytes


# ── H7: BEHAVIOURAL arming-failure pin ─────────────────────────────────


@pytest.mark.asyncio
async def test_h7_behavioral_arming_failure_reports_once(engine, monkeypatch):
    import daemon.api as api_mod
    import daemon.services.disk_watchdog.alerts as alerts_mod
    from daemon.services.disk_watchdog import liveness as liveness_mod

    publishes: list[dict] = []
    monkeypatch.setattr(
        liveness_mod, "publish", lambda **kw: publishes.append(kw)
    )

    emitted: list[dict] = []

    class _RecAlerter:
        def __init__(self, *_args, **_kwargs):
            pass

        async def emit(self, **kw):
            emitted.append(kw)

    monkeypatch.setattr(alerts_mod, "Alerter", _RecAlerter)

    exc = ImportError("package-root import")
    manager = SimpleNamespace(engine=engine)
    await api_mod._report_disk_watchdog_arming_failure(exc, manager)

    assert any(p.get("up") is False for p in publishes), (
        "up=0 was not published"
    )
    assert len(emitted) == 1, (
        f"the report must be AWAITED exactly once (got {len(emitted)})"
    )
    assert emitted[0]["severity"] == "critical"
    assert "ImportError" in str(emitted[0]["payload"]["error"])


# ── H6 leg (a): the REAL sampler on a bad mount still alerts ───────────


@pytest.mark.asyncio
async def test_h6a_real_sampler_bad_mount_health_check_alerts(engine):
    from daemon.services.disk_watchdog.sampler import DiskSampler

    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()
    sampler = DiskSampler(
        engine=engine,
        mount="/nonexistent-d3-mount",
        interval_s=60,
        on_tick=svc._on_tick_health,
    )
    svc.sampler = sampler

    assert sampler.tick() is None  # the tick FAILED — no sample
    assert await _wait_for(lambda: bool(alerter.calls)), (
        "the on_tick health check emitted NO alert for a failing real sampler"
    )
    assert any("NO sample" in str(a.get("text", "")) for a in alerter.calls)


# ── H6 leg (b): the threshold leg (30 s silent, 300 s alerts) ──────────


@pytest.mark.asyncio
async def test_h6b_tick_health_threshold_leg(engine):
    class _Aged(_StubSampler):
        def __init__(self):
            super().__init__()
            self.age = 30.0

        def last_sample_age_seconds(self):
            return self.age

    sampler = _Aged()
    svc, alerter = _service(engine, _Repo(engine), sampler=sampler)
    svc.loop = asyncio.get_running_loop()

    # 30 s < 3x60 s — silent.
    svc._on_tick_health(None)
    await asyncio.sleep(0.05)
    assert alerter.calls == [], "a fresh-enough sample alerted"

    # 300 s > 3x60 s — alerts.
    sampler.age = 300.0
    svc._on_tick_health(None)
    assert await _wait_for(lambda: bool(alerter.calls)), (
        "a 300s-stale sampler emitted NO alert"
    )
    assert any("NO sample" in str(a.get("text", "")) for a in alerter.calls)
