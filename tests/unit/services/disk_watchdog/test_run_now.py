"""run_now acceptance: the manual path goes through the SAME fences.

A manual run is a REQUEST into the same fence the scheduled fire takes
(rule 6 binds it; the CLI detector is suppress-only).
"""

from __future__ import annotations

import pytest

from daemon.services.disk_watchdog.config import WatchdogConfig
from daemon.services.disk_watchdog.service import DiskWatchdogService
from daemon.services.disk_watchdog.sampler import DiskSampler
from daemon.services.disk_watchdog.evaluator import Evaluator
from daemon.services.disk_watchdog.fences import Fences

from .conftest import FakeManager, FakeJobQueueService, make_sample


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


def _service(
    engine,
    *,
    cfg=None,
    job_service=None,
    live_rows=None,
    sampler=None,
) -> DiskWatchdogService:
    cfg = cfg or _cfg()
    ev = Evaluator(cfg)
    fnc = Fences(engine, cfg)
    probe_fences = _FencesWithProbe(fnc, live_rows)
    act = __import__(
        "daemon.services.disk_watchdog.actuation", fromlist=["Actuator"]
    ).Actuator(
        engine,
        cfg,
        evaluator=ev,
        fences=probe_fences,
        job_queue_service_provider=(
            (lambda: job_service) if job_service is not None else None
        ),
        agent_exists=lambda _a: True,
    )
    return DiskWatchdogService(
        manager=FakeManager(job_service=job_service),
        engine=engine,
        config=cfg,
        sampler=sampler or DiskSampler(engine=engine, mount=cfg.mount, interval_s=60.0),
        evaluator=ev,
        fences=probe_fences,
        actuator=act,
        alerter=_QuietAlerter(engine),
        ensure_backstop=False,
    )


class _FencesWithProbe:
    """Fences whose census reads the injected live rows (or is UNKNOWN).

    Only the CENSUS leg is overridden; the rule-6 window leg delegates
    to the wrapped real fences (the anchor table is real in tests).
    """

    def __init__(self, fences, live_rows):
        self._fences = fences
        self._live_rows = live_rows

    def __getattr__(self, name):
        return getattr(self._fences, name)

    def census_live_by_kind(self, *, live_probe=None):
        if self._live_rows == "UNREADABLE":
            # Simulate a census that cannot be read — UNKNOWN, never none.
            return {}, "census read failed: simulated silence"
        counts = {}
        from daemon.services.disk_watchdog.fences import extract_kind_token

        for row in self._live_rows or []:
            kind = extract_kind_token(getattr(row, "message", ""))
            if kind:
                counts[kind] = counts.get(kind, 0) + 1
        return counts, None

    def check_census(self, kind, *, live_probe=None):
        counts, error = self.census_live_by_kind(live_probe=live_probe)
        if error is not None:
            return False, {"census": "unknown", "error": error}
        same_kind = counts.get(kind, 0)
        view = {"census": counts, "same_kind_live": same_kind}
        return (same_kind == 0), view

    def pre_dispatch(self, kind, *, live_probe=None):
        from daemon.services.disk_watchdog.fences import FenceDecision

        r6_ok, r6_reasons, _view = self._fences._rule6_reason(kind)
        census_ok, census_view = self.check_census(kind, live_probe=live_probe)
        if census_ok:
            r3_reasons: tuple[str, ...] = ()
        elif census_view.get("census") == "unknown":
            r3_reasons = (
                "rule 3 (in-flight census): census UNKNOWN (not "
                "'none') — refusing to dispatch: "
                + str(census_view.get("error", "unreadable")),
            )
        else:
            r3_reasons = (
                f"rule 3 (in-flight census): "
                f"{census_view.get('same_kind_live', 0)} live "
                f"same-kind ({kind}) lane(s) cross-project — "
                "same-kind in-flight suppresses",
            )
        reasons = tuple(r6_reasons) + tuple(r3_reasons)
        return FenceDecision(
            admissible=not reasons,
            reasons=reasons,
            census=census_view,
        )


class _QuietAlerter:
    """An alerter stand-in that records emissions without side effects."""

    def __init__(self, engine):
        self.emissions: list[dict] = []
        self.engine = engine

    async def emit(self, **kwargs):
        self.emissions.append(kwargs)
        return {"ok": True}


def _make_service_with_samples(engine, samples):
    """A service whose ring is preloaded with the given samples."""
    from daemon.services.disk_watchdog import storage
    from daemon.models.disk_watchdog import DiskWatchdogSample

    for s in samples:
        storage.insert_sample(
            engine,
            DiskWatchdogSample(
                mount=s.mount,
                ts=s.ts,
                size_bytes=s.size_bytes,
                used_bytes=s.used_bytes,
                avail_bytes=s.avail_bytes,
                used_ratio=s.used_ratio,
            ),
        )
    return engine


@pytest.mark.asyncio
async def test_run_now_inside_24h_refused_with_rule6_text(engine):
    """A manual run inside the 24h window is REFUSED with the rule-6
    text (a manual run is bound by the same fence)."""
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs)
    svc.fences.record_anchor("disk-cleanup", "job-earlier")
    # Seed a sustained breach so the run reaches the fences.
    _make_service_with_samples(
        engine,
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ],
    )
    svc.sampler.preload(
        __import__(
            "daemon.services.disk_watchdog.storage", fromlist=["load_recent_samples"]
        ).load_recent_samples(engine, "/")
    )
    result = await svc.run_now(
        reason="manual check", requester_instance_id="i-1", requester_agent_id="ari"
    )
    assert result["verdict"]["sustained"] is True
    assert result["dispatched"] is False
    assert "rule 6" in result["refused"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_run_now_unknown_census_refused(engine):
    """A census that cannot be read (UNKNOWN) REFUSES a manual run —
    never 'none'."""
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows="UNREADABLE")
    _make_service_with_samples(
        engine,
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ],
    )
    from daemon.services.disk_watchdog import storage

    svc.sampler.preload(storage.load_recent_samples(engine, "/"))
    result = await svc.run_now(reason="manual check", requester_agent_id="ari")
    assert result["dispatched"] is False
    assert "UNKNOWN" in result["refused"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_run_now_no_breach_dispatches_nothing(engine):
    """A manual run without a sustained breach dispatches NOTHING."""
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs)
    result = await svc.run_now(reason="routine", requester_agent_id="ari")
    assert result["dispatched"] is False
    assert "not authorised" in result["result"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_run_now_clear_fences_dispatches(engine):
    """A manual run over a sustained breach with open fences dispatches
    through the daemon's queue (the authorised path)."""
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    _make_service_with_samples(
        engine,
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ],
    )
    from daemon.services.disk_watchdog import storage

    svc.sampler.preload(storage.load_recent_samples(engine, "/"))
    result = await svc.run_now(
        reason="operator asked", requester_instance_id="i-1", requester_agent_id="ari"
    )
    assert result["dispatched"] is True
    assert result["lane_ref"] == "job-0001"
    assert jobs.calls[0]["agent_id"] == "maintenancer"
    assert jobs.calls[0]["message"].rstrip().endswith("kind=disk-cleanup")
