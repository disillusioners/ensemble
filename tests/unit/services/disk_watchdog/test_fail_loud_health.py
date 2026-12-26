"""M4 fail-loud health surface pins (URGENT#6).

Hermetic: no DB, no network. The metric reader is swapped via the seam
(``daemon.services.disk_watchdog.schedule_health.default_reader`` and/or the
source module) — never by touching the real registry.
"""

from __future__ import annotations

import asyncio

import pytest

from daemon.services.disk_watchdog import schedule_health as sh
from daemon.services import schedule_condition as sc

_ORIGINAL_READER = sc.default_reader
try:
    _ORIGINAL_GET_LIVE_ROW = sh._get_live_row
except Exception:
    _ORIGINAL_GET_LIVE_ROW = None

from .test_run_now import (
    _service,
    _stub_stage_tree_census,
    _stub_statvfs,
)
from .conftest import FakeJobQueueService


def _cfg():
    from .test_run_now import _cfg as c

    return c()


@pytest.fixture()
def svc(engine, monkeypatch):
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(0.5),
    )
    jobs = FakeJobQueueService()
    s = _service(engine, job_service=jobs, live_rows=[])
    _stub_stage_tree_census(s, count=0)
    s.loop = asyncio.get_running_loop()
    return s, jobs


def _set_reader(fake):
    sh.default_reader = fake
    sc.default_reader = fake


def _restore():
    try:
        sc.default_reader = _ORIGINAL_READER
        sh.default_reader = _ORIGINAL_READER
    except Exception:
        pass


# ── the four health verdicts ─────────────────────────────────────────────


def test_health_green_when_metric_present():
    _set_reader(lambda m: (1.0, 0.0, None))
    try:
        h = sh.evaluate_backstop_health()
        assert h.state == "green"
        assert h.metric == "ensemble_disk_watchdog_work_due"
    finally:
        _restore()


def test_health_metric_never_published():
    _set_reader(lambda m: (None, None, "metric_never_published"))
    try:
        h = sh.evaluate_backstop_health()
        assert h.state == "red"
        assert h.reason == "metric_never_published"
    finally:
        _restore()


def test_health_metric_read_error():
    _set_reader(lambda m: (None, None, "metric_not_registered"))
    try:
        h = sh.evaluate_backstop_health()
        assert h.state == "red"
        assert h.reason.startswith("metric_read_error:")
    finally:
        _restore()


def test_health_metric_read_error_raising_reader():
    def boom(m):
        raise RuntimeError("boom")

    _set_reader(boom)
    try:
        h = sh.evaluate_backstop_health()
        assert h.state == "red"
        assert h.reason == "metric_read_error: boom"
    finally:
        _restore()


def test_health_definition_unreadable():
    import daemon.services.system_schedules.registry as reg

    orig = reg.get_definition
    reg.get_definition = lambda key: None
    try:
        h = sh.evaluate_backstop_health()
        assert h.state == "red"
        assert h.reason == "definition_unreadable"
    finally:
        reg.get_definition = orig


# ── reader seam via kwarg ────────────────────────────────────────────────


def test_health_reader_kwarg():
    h = sh.evaluate_backstop_health(reader=lambda m: (1.0, 0.0, None))
    assert h.state == "green"


# ── notice: red fires once, dedupes, recovery resolves once ──────────────


@pytest.mark.asyncio
async def test_health_notice_red_once_and_recovery_resolves(engine):
    # start green baseline
    _set_reader(lambda m: (1.0, 0.0, None))
    import daemon.services.schedule_condition as sc2

    sc2.default_reader = lambda m: (1.0, 0.0, None)
    jobs = FakeJobQueueService()
    s = _service(engine, job_service=jobs, live_rows=[])
    _stub_stage_tree_census(s, count=0)
    s.loop = asyncio.get_running_loop()

    # flip to red
    _set_reader(lambda m: (None, None, "metric_never_published"))
    sc2.default_reader = lambda m: (None, None, "metric_never_published")

    s._on_tick_health(None)
    await asyncio.sleep(0.1)
    s._on_tick_health(None)
    await asyncio.sleep(0.1)
    s._on_tick_health(None)
    await asyncio.sleep(0.1)
    # red notice fired once
    red_notices = [
        e for e in s.alerter.emissions
        if "backstop health RED" in str(e.get("text", ""))
    ]
    assert len(red_notices) == 1

    # recovery -> resolved once
    _set_reader(lambda m: (1.0, 0.0, None))
    sc2.default_reader = lambda m: (1.0, 0.0, None)
    s._on_tick_health(None)
    await asyncio.sleep(0.1)
    resolved = [
        e for e in s.alerter.emissions
        if "backstop health RESOLVED" in str(e.get("text", ""))
    ]
    assert len(resolved) == 1

    _restore()


# ── self-failure pins ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_self_failure_evaluator_failed_alerts(engine):
    class _BoomEval:
        last_verdict = None

        def evaluate(self, _samples):
            raise RuntimeError("evaluator boom")

    from tests.unit.services.disk_watchdog.test_b2_review_rounds import _Repo
    from tests.unit.services.disk_watchdog.test_b2_review_rounds import _StubSampler

    sampler = _StubSampler(samples=[])
    manager = None
    from tests.unit.services.disk_watchdog.conftest import FakeManager

    manager = FakeManager(job_service=None)
    manager._source_repository = _Repo(engine)
    svc = __import__(
        "daemon.services.disk_watchdog.service", fromlist=["DiskWatchdogService"]
    ).DiskWatchdogService(
        manager=manager,
        engine=engine,
        config=_cfg(),
        ensure_backstop=False,
        skill_head_guard_required=False,
        sampler=sampler,
        alerter=_Rec(),
    )
    svc.evaluator = _BoomEval()
    svc.loop = asyncio.get_running_loop()
    svc._on_sample(sampler.samples[0] if sampler.samples else None) if False else None
    # trigger via a sample
    from daemon.services.disk_watchdog.sampler import Sample

    # craft minimal sample
    import time as _t

    sample = Sample(
        mount="/",
        ts=_t.time(),
        size_bytes=100,
        used_bytes=50,
        avail_bytes=50,
        used_ratio=0.5,
    )
    svc._on_sample(sample)
    await asyncio.sleep(0.1)
    assert any("evaluator FAILED" in str(c.get("text", "")) for c in svc.alerter.calls)


class _Rec:
    def __init__(self):
        self.calls = []

    async def emit(self, **kw):
        self.calls.append(kw)


@pytest.mark.asyncio
async def test_self_failure_no_samples_alerts_and_dedupes(engine):
    from tests.unit.services.disk_watchdog.test_d2_tidier import _NeverSampled

    sampler = _NeverSampled()
    from tests.unit.services.disk_watchdog.test_b2_review_rounds import _Repo, _service

    svc, alerter = _service(engine, _Repo(engine), sampler=sampler)
    svc.loop = asyncio.get_running_loop()
    svc._on_tick_health(None)
    await asyncio.sleep(0.1)
    svc._on_tick_health(None)
    await asyncio.sleep(0.1)
    no_sample = [a for a in alerter.calls if "NO sample" in str(a.get("text", ""))]
    assert len(no_sample) == 1


# ── FIX-2 live-row legs ──────────────────────────────────────────────────


def test_health_green_when_row_present_and_metric_published():
    import daemon.services.disk_watchdog.schedule_health as sh

    sh._get_live_row = lambda *a, **k: object()
    _set_reader(lambda m: (1.0, 0.0, None))
    try:
        h = sh.evaluate_backstop_health()
        assert h.state == "green"
    finally:
        _restore()
        sh._get_live_row = _ORIGINAL_GET_LIVE_ROW


def test_health_red_when_row_absent_and_metric_published():
    import daemon.services.disk_watchdog.schedule_health as sh

    sh._get_live_row = lambda *a, **k: None
    _set_reader(lambda m: (1.0, 0.0, None))
    try:
        h = sh.evaluate_backstop_health()
        assert h.state == "red"
        assert h.reason == "row_absent"
    finally:
        _restore()
        sh._get_live_row = _ORIGINAL_GET_LIVE_ROW
