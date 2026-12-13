"""C3 + W7 (fix-round 2) — the degraded-config alert and the stall alert.

C3: ``evaluate`` returns ``sustained=False`` when the config is degraded,
and every caller gated the follow-through on ``sustained`` — so the
degraded emitter was UNREACHABLE dead code. The alert is now driven by
``not verdict.config_valid`` through the SAME follow-through.

W7: a sampler stall (tick gap > 3x interval) was silent; the watchdog
was blind and nothing said so.
"""

from __future__ import annotations

import pytest

from daemon.services.disk_watchdog.alerts import Alerter
from daemon.services.disk_watchdog.actuation import Actuator
from daemon.services.disk_watchdog.config import WatchdogConfig
from daemon.services.disk_watchdog.evaluator import Evaluator
from daemon.services.disk_watchdog.fences import Fences
from daemon.services.disk_watchdog.sampler import DiskSampler
from daemon.services.disk_watchdog.service import (
    STALE_GAP_FACTOR,
    DiskWatchdogService,
)

from .conftest import (
    FakeJobQueueService,
    FakeManager,
    FakeRoomService,
    make_sample,
)


def _cfg(**overrides) -> WatchdogConfig:
    base = dict(
        mount="/",
        cap_ratio=0.91,
        caution_bytes=100,
        relay_ratio=0.95,
        sample_interval_s=60,
        sustain_s=300,
        valid=True,
        invalid_reason="",
    )
    base.update(overrides)
    return WatchdogConfig(**base)


def _service(engine, *, cfg, job_service=None, reporter=None):
    manager = FakeManager(
        job_service=job_service, room_service=FakeRoomService()
    )
    alerter = Alerter(
        engine,
        manager=manager,
        anomaly_reporter_provider=(
            (lambda: reporter.accept_report) if reporter else None
        ),
    )
    evaluator = Evaluator(cfg)
    fences = Fences(engine, cfg)
    return DiskWatchdogService(
        manager=manager,
        engine=engine,
        config=cfg,
        sampler=DiskSampler(engine=engine, mount=cfg.mount, interval_s=60.0),
        evaluator=evaluator,
        fences=fences,
        actuator=Actuator(
            engine,
            cfg,
            evaluator=evaluator,
            fences=fences,
            job_queue_service_provider=(
                (lambda: job_service) if job_service is not None else None
            ),
            agent_exists=lambda _a: True,
        ),
        alerter=alerter,
        ensure_backstop=False,
    )


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_c3_degraded_alert_emitted_from_the_tick(engine, fake_anomaly_reporter):
    """C3: a DEGRADED config alerts from ``_on_sample`` — even though
    ``sustained`` is False (the old dead-code path).

    SYNC on purpose: ``_on_sample`` runs on the sampler thread, where the
    hand-off falls back to ``asyncio.run`` — a sync test is that thread.
    """
    cfg = _cfg(valid=False, invalid_reason="cap_ratio missing")
    jobs = FakeJobQueueService()
    svc = _service(engine, cfg=cfg, job_service=jobs, reporter=fake_anomaly_reporter)

    svc._on_sample(make_sample(used_ratio=0.5, offset_s=0.0))

    texts = [r.get("description", "") for r in fake_anomaly_reporter.reports]
    assert any("DEGRADED" in t for t in texts), texts
    # The destructive trigger stays fail-CLOSED: no lane.
    assert jobs.calls == []


@pytest.mark.usefixtures("gauge_roster_isolated")
@pytest.mark.asyncio
async def test_c3_degraded_alert_emitted_from_run_now(engine, fake_anomaly_reporter):
    """C3 through the PRODUCTION manual path (``run_now``)."""
    cfg = _cfg(valid=False, invalid_reason="caution_bytes missing")
    jobs = FakeJobQueueService()
    svc = _service(engine, cfg=cfg, job_service=jobs, reporter=fake_anomaly_reporter)

    result = await svc.run_now(reason="unit: degraded", requester_agent_id="tester")

    assert result["dispatched"] is False
    assert "degraded" in result["result"].lower()
    assert result["verdict"]["config_valid"] is False
    texts = [r.get("description", "") for r in fake_anomaly_reporter.reports]
    assert any("DEGRADED" in t for t in texts), texts
    assert jobs.calls == []


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_c3_healthy_not_sustained_does_not_alert_degraded(
    engine, fake_anomaly_reporter
):
    """CONTROL: a healthy, non-breaching tick emits no degraded alert."""
    svc = _service(engine, cfg=_cfg(), reporter=fake_anomaly_reporter)
    svc._on_sample(make_sample(used_ratio=0.5, offset_s=0.0))
    texts = [r.get("description", "") for r in fake_anomaly_reporter.reports]
    assert not any("DEGRADED" in t for t in texts), texts


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_w7_stalled_sampler_alerts(engine, fake_anomaly_reporter):
    """W7: a tick gap above 3x the interval is reported, not silent."""
    svc = _service(engine, cfg=_cfg(), reporter=fake_anomaly_reporter)
    svc.sampler._last_tick_gap_s = STALE_GAP_FACTOR * svc.sampler.interval_s + 1.0

    svc._on_sample(make_sample(used_ratio=0.5, offset_s=0.0))

    texts = [r.get("description", "") for r in fake_anomaly_reporter.reports]
    assert any("STALLED" in t for t in texts), texts


@pytest.mark.usefixtures("gauge_roster_isolated")
def test_w7_normal_gap_is_silent(engine, fake_anomaly_reporter):
    """CONTROL: a normal cadence emits no stall alert."""
    svc = _service(engine, cfg=_cfg(), reporter=fake_anomaly_reporter)
    svc.sampler._last_tick_gap_s = 61.0
    svc._on_sample(make_sample(used_ratio=0.5, offset_s=0.0))
    texts = [r.get("description", "") for r in fake_anomaly_reporter.reports]
    assert not any("STALLED" in t for t in texts), texts
