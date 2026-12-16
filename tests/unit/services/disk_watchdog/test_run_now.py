"""run_now acceptance: the manual path goes through the SAME fences.

A manual run is a REQUEST into the same fence the scheduled fire takes
(rule 6 binds it; the CLI detector is suppress-only).

HERMETICITY (FIX PASS #2, item 2)
----------------------------------
``run_now`` performs ONE fresh tick (``sampler.tick()`` →
``statvfs_sample(mount)``). That tick MUST NOT read the live host disk
inside a unit test — the verdict must be driven by FIXED samples, never
by ``/`` usage. Two stubs are exercised here:

* ``STUB_BREACH`` (0.99) — a SUSTAINED breach: the three fence tests
  (rule-6 refusal, UNKNOWN census refusal, clear-fences dispatch) need
  a sustained verdict to reach the fence logic.
* ``STUB_QUIET``  (0.50) — a NO-BREACH sample: the
  ``test_run_now_no_breach_dispatches_nothing`` leg needs a quiet tick.

The spy guard (``no_real_disk``, autouse) patches ``os.statvfs`` at the
seam the production code honors and FAILS (``AssertionError``) if the
real disk is ever consulted — that is the mutation proof: removing the
stub re-introduces the real read and the guard goes RED.
"""

from __future__ import annotations

import os

import pytest

from daemon.services.disk_watchdog.config import WatchdogConfig
from daemon.services.disk_watchdog.service import DiskWatchdogService
from daemon.services.disk_watchdog.sampler import (
    DiskSampler,
    Sample,
    storage,
    statvfs_sample as _real_statvfs_sample,  # kept for the mutation proof only
)
from daemon.services.disk_watchdog.evaluator import Evaluator
from daemon.services.disk_watchdog.fences import Fences

from .conftest import FakeManager, FakeJobQueueService, make_sample


# ── the two stubs the file exercises (NEVER the live host disk) ────────
STUB_BREACH = 0.99  # sustained breach (>= cap_ratio 0.91)
STUB_QUIET = 0.50  # no breach


def _stub_statvfs(used_ratio):
    """The narrowest seam the production code honors: ``sampler.tick``
    calls ``statvfs_sample(mount)`` (a module global resolved at call
    time), so replacing it makes the tick produce a DETERMINISTIC sample
    without ever touching ``os.statvfs``."""

    def _stub(mount, *, clock=None):
        size = 100_000_000_000  # 100 GB (matches make_sample)
        used = int(size * used_ratio)
        return Sample(
            mount=mount,
            ts=storage.now_iso(),
            size_bytes=size,
            used_bytes=used,
            avail_bytes=size - used,
            used_ratio=used_ratio,
        )

    return _stub


@pytest.fixture(autouse=True)
def no_real_disk(monkeypatch):
    """Spy guard — the real host disk must NEVER be consulted.

    The production path goes through ``statvfs_sample`` (stubbed per
    test). If any code path bypasses the stub and calls ``os.statvfs``
    directly, this spy raises and the test goes RED — the mutation
    proof that the hermeticity holds.
    """
    calls = {"n": 0}

    def _spy(*_a, **_k):
        calls["n"] += 1
        raise AssertionError("REAL DISK CONSULTED — hermeticity violated")

    monkeypatch.setattr("daemon.services.disk_watchdog.sampler.os.statvfs", _spy)
    monkeypatch.setattr("os.statvfs", _spy, raising=False)
    yield calls
    assert calls["n"] == 0, "the real host disk was consulted during the test"


def _cfg(**overrides):
    from .conftest import watchdog_config

    return watchdog_config(**overrides)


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
async def test_run_now_inside_24h_refused_with_rule6_text(engine, monkeypatch):
    """A manual run inside the 24h window is REFUSED with the rule-6
    text (a manual run is bound by the same fence)."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_BREACH),
    )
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
async def test_run_now_unknown_census_refused(engine, monkeypatch):
    """A census that cannot be read (UNKNOWN) REFUSES a manual run —
    never 'none'."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_BREACH),
    )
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
async def test_run_now_no_breach_dispatches_nothing(engine, monkeypatch):
    """A manual run without a sustained breach dispatches NOTHING."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_QUIET),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs)
    result = await svc.run_now(reason="routine", requester_agent_id="ari")
    assert result["dispatched"] is False
    assert "not authorised" in result["result"]
    assert jobs.calls == []


@pytest.mark.asyncio
async def test_run_now_clear_fences_dispatches(engine, monkeypatch):
    """A manual run over a sustained breach with open fences dispatches
    through the daemon's queue (the authorised path)."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(STUB_BREACH),
    )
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
