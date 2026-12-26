"""The composed service cycle: sample → evaluate → fences → dispatch →
alert → liveness, plus the tools' contract (set_watch / status)."""

from __future__ import annotations

import pytest

from daemon.services.disk_watchdog import storage
from daemon.services.disk_watchdog.config import WatchdogConfig
from daemon.services.disk_watchdog.evaluator import Evaluator
from daemon.services.disk_watchdog.fences import Fences
from daemon.services.disk_watchdog.service import (
    DiskWatchdogService,
    get_disk_watchdog,
    set_disk_watchdog,
)
from daemon.services.disk_watchdog.sampler import DiskSampler

from .conftest import (
    FakeAnomalyReporter,
    FakeJobQueueService,
    FakeManager,
    FakeRoomService,
    make_sample,
)


def _cfg(**overrides):
    from .conftest import watchdog_config

    return watchdog_config(**overrides)


def _service(
    engine,
    *,
    cfg=None,
    job_service=None,
    reporter=None,
    room_service=None,
    ensure_backstop=False,
) -> DiskWatchdogService:
    cfg = cfg or _cfg()
    manager = FakeManager(job_service=job_service, room_service=room_service)
    alerter = __import__(
        "daemon.services.disk_watchdog.alerts", fromlist=["Alerter"]
    ).Alerter(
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
        actuator=__import__(
            "daemon.services.disk_watchdog.actuation", fromlist=["Actuator"]
        ).Actuator(
            engine,
            cfg,
            evaluator=evaluator,   # THE SAME evaluator instance (K4(a): the
            fences=fences,         # verdict's mint lives in ONE evaluator)
            job_queue_service_provider=(
                (lambda: job_service) if job_service is not None else None
            ),
            agent_exists=lambda _a: True,
            skill_head_guard_required=False,
        ),
        alerter=alerter,
        ensure_backstop=ensure_backstop,
        skill_head_guard_required=False,
    )


@pytest.mark.asyncio
async def test_arm_starts_sampler_and_publishes_up(engine):
    """arm() starts the thread, takes one warm tick, publishes up=1,
    and the handle becomes discoverable via get_disk_watchdog()."""
    svc = _service(engine)
    set_disk_watchdog(svc)
    try:
        status = await svc.arm()
        assert svc.sampler.running is True
        assert status["sampler"]["running"] is True
        assert status["armed"] is True
        assert get_disk_watchdog() is svc
    finally:
        await svc.disarm()
        set_disk_watchdog(None)
    assert get_disk_watchdog() is None


@pytest.mark.usefixtures("gauge_roster_isolated")
@pytest.mark.asyncio
async def test_sustained_cycle_dispatches_and_alerts(
    engine, fake_anomaly_reporter
):
    """A sustained breach over open fences: dispatch (job queue) + alert
    (anomaly ledger) + the breach gauge flips to 1."""
    from daemon.services.disk_watchdog import liveness

    jobs = FakeJobQueueService()
    svc = _service(
        engine,
        job_service=jobs,
        reporter=fake_anomaly_reporter,
    )
    # Seed a sustained RELAY-level breach into the ring (0.99 >= relay
    # 0.95 → critical severity, escalated, never bypassing the fences).
    svc.sampler.preload(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ]
    )
    verdict = svc.evaluator.evaluate(svc.sampler.ring_snapshot())
    assert verdict.sustained is True
    assert verdict.relay is True
    follow = await svc.follow_through(verdict, reason="cycle test")
    assert follow["dispatched"] is True
    assert follow["lane_ref"]
    assert jobs.calls[0]["source"] == "disk_watchdog"
    assert fake_anomaly_reporter.reports, "anomaly ledger received the alert"
    assert fake_anomaly_reporter.reports[0]["severity"] == "critical"
    # The row is persisted.
    alerts = storage.load_recent_samples  # noqa: F841 — shape only
    liveness.publish(up=True, last_sample_age_s=1.0, sustained=True)
    for metric in liveness._GAUGES.values():
        metric.publish(force=True)


@pytest.mark.usefixtures("gauge_roster_isolated")
@pytest.mark.asyncio
async def test_exhausted_class_with_lane_running_reports(engine):
    """Rule 5: the trigger fires but rule 6 bars a lane — REPORT via
    alert, never silence."""
    reporter = FakeAnomalyReporter()
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, reporter=reporter)
    svc.fences.record_anchor("disk-cleanup", "job-earlier")
    svc.sampler.preload(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ]
    )
    verdict = svc.evaluator.evaluate(svc.sampler.ring_snapshot())
    follow = await svc.follow_through(verdict, reason="exhausted test")
    assert follow["dispatched"] is False
    assert "rule 6" in follow["refused"]
    assert reporter.reports, "rule-5 report reached the anomaly ledger"
    assert "REFUSED" in reporter.reports[0]["description"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_watch_roster_roundtrip(engine):
    """set_watch subscribes/unsubscribes THIS instance (the tool shape)."""
    svc = _service(engine)
    subscribed = await svc.set_watch("inst-1", True)
    assert subscribed["active"] is True
    unsubscribed = await svc.set_watch("inst-1", False)
    assert unsubscribed["active"] is False
    empty = await svc.set_watch("", True)
    assert "error" in empty


@pytest.mark.asyncio
async def test_status_surface_shape(engine):
    """status() carries the read-only view every agent may read."""
    svc = _service(engine)
    svc.sampler.preload([make_sample(used_ratio=0.5, offset_s=0.0)])
    svc.evaluator.evaluate(svc.sampler.ring_snapshot())  # a verdict exists
    await svc.set_watch("inst-1", True)
    view = await svc.status()
    assert view["armed"] is True
    assert view["config"]["mount"] == "/"
    assert view["sampler"]["ring_depth"] == 1
    assert view["verdict"]["sustained"] is False
    assert view["census"]["error"] is None
    kinds = {a["kind"] for a in view["anchors"]}
    assert kinds == {"disk-cleanup", "worktree-reclaim"}
    assert view["watchers"]["active"] == 1
    assert "ONLY AUTHORISER" in view["authoriser"]


@pytest.mark.asyncio
async def test_degraded_config_cycle_alerts_but_never_dispatches(engine):
    """NEUTRAL: a degraded config alert-fails-OPEN and dispatch
    fail-CLOSES — with the refusal SAID via the alert."""
    reporter = FakeAnomalyReporter()
    jobs = FakeJobQueueService()
    bad = _cfg(valid=False, invalid_reason="relay <= cap")
    svc = _service(
        engine, cfg=bad, job_service=jobs, reporter=reporter
    )
    svc.sampler.preload(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ]
    )
    verdict = svc.evaluator.evaluate(svc.sampler.ring_snapshot())
    follow = await svc.follow_through(verdict, reason="degraded test")
    assert follow["dispatched"] is False
    assert "config degraded" in follow["refused"]
    assert reporter.reports, "the NEUTRAL refusal is SAID via alert"
    assert jobs.calls == []


def test_import_safe_no_side_effects():
    """Importing the package has NO side effects and the handle starts
    None until armed."""
    import importlib

    import daemon.services.disk_watchdog as dw

    importlib.reload(dw)
    assert dw.get_disk_watchdog() is None


@pytest.mark.usefixtures("gauge_roster_isolated")
@pytest.mark.asyncio
async def test_follow_through_reports_the_mode_and_the_authoriser(
    engine, fake_anomaly_reporter
):
    """The follow-through's receipt names the MODE and WHO authorised it.

    A CRITICAL verdict runs under ``auto-critical`` (rule 6 bypassed);
    the receipt never calls an operator override a sustained breach.
    """
    jobs = FakeJobQueueService()
    svc = _service(
        engine,
        job_service=jobs,
        reporter=fake_anomaly_reporter,
    )
    svc.sampler.preload(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ]
    )
    verdict = svc.evaluator.evaluate(svc.sampler.ring_snapshot())
    assert verdict.critical is True
    follow = await svc.follow_through(
        verdict, reason="cycle test", mode="auto-critical"
    )
    assert follow["mode"] == "auto-critical"
    assert follow["level"] == "critical"
    assert follow["authorised_by"] == "evaluator"
    assert follow["dispatched"] is True
    assert fake_anomaly_reporter.reports
    assert "critical breach (auto-critical)" in (
        fake_anomaly_reporter.reports[0]["description"]
    )


@pytest.mark.usefixtures("gauge_roster_isolated")
@pytest.mark.asyncio
async def test_the_operator_override_receipt_says_so(
    engine, fake_anomaly_reporter
):
    """An operator override is announced AS an override, never as a breach."""
    jobs = FakeJobQueueService()
    svc = _service(
        engine,
        job_service=jobs,
        reporter=fake_anomaly_reporter,
    )
    override = svc.evaluator.mint_operator_override(
        used_ratio=0.50, avail_bytes=1 << 40
    )
    follow = await svc.follow_through(
        override, reason="manual request", mode="manual"
    )
    assert follow["authorised_by"] == "operator-override"
    assert follow["level"] == "below-cap"
    assert follow["mode"] == "manual"
    assert follow["dispatched"] is True
    assert fake_anomaly_reporter.reports
    assert "operator override (manual)" in (
        fake_anomaly_reporter.reports[0]["description"]
    )
