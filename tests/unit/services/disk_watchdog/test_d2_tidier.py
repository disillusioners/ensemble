"""D2 — tidier highs + consequence mediums, pinned.

H6: a blind sampler must not read healthy (bad mount ⇒ NEUTRAL config;
no sample at boot ⇒ up=0 + CRITICAL alert; a periodic per-tick no-samples
check independent of the success-only consumer).
H7: an arming failure publishes up=0 and REPORTS (source pin — the
lifespan is not bootable in a unit test).
H8: an evaluator exception ALERTS (its config-degraded sibling already did).
M12: an UNREADABLE identity scan must REFUSE to mint (never "absent").
M13: a NULL reservation must refuse the dispatch (no unanchored lane).
M15: run_now ticks OFF the event loop.
"""

from __future__ import annotations

import asyncio
import pathlib
import time
from types import SimpleNamespace

import pytest
from sqlmodel import Session, select

from daemon.repositories.source.models import SourceConfig
from daemon.services.disk_watchdog import liveness as liveness_mod
from daemon.services.disk_watchdog.actuation import Actuator
from daemon.services.disk_watchdog.evaluator import Evaluator
from daemon.services.disk_watchdog.fences import Fences
from daemon.services.disk_watchdog.service import DiskWatchdogService

from .conftest import FakeJobQueueService, FakeManager, make_sample
from .test_b2_review_rounds import _Repo, _service, _StubSampler
from .test_c1_async_dispatch import _cfg, _sustained


class _BlindSampler(_StubSampler):
    """Every tick fails: no sample, last_error set."""

    def __init__(self):
        super().__init__()
        self.last_error = "OSError: bad mount"

    def tick(self):
        self.tick_count += 1
        self.last_error = "OSError: bad mount"
        return None


class _NeverSampled(_StubSampler):
    def last_sample_age_seconds(self):
        return None


async def _wait_for(predicate, tries=300):
    for _ in range(tries):
        if predicate():
            return True
        await asyncio.sleep(0.01)
    return False


# ── H6(a): a bad mount degrades the config NEUTRAL ─────────────────────


def test_h6a_nonexistent_mount_degrades_neutral(engine, monkeypatch):
    from daemon.services import settings_service
    from daemon.services.disk_watchdog.config import resolve_watchdog_config

    for var in (
        "LIMITS_DISK_WATCHDOG_CAP_RATIO",
        "LIMITS_DISK_WATCHDOG_CAUTION_BYTES",
        "LIMITS_DISK_WATCHDOG_RELAY_RATIO",
        "LIMITS_DISK_WATCHDOG_SAMPLE_INTERVAL_S",
        "LIMITS_DISK_WATCHDOG_SUSTAIN_S",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("LIMITS_DISK_WATCHDOG_MOUNT", "/nonexistent-d2-mount")
    settings_service.set_settings_resolution_snapshot(None)

    cfg = resolve_watchdog_config(engine)
    assert cfg.valid is False
    assert "does not exist" in cfg.invalid_reason


# ── H6(b): no sample at boot ⇒ up=0 + CRITICAL alert ───────────────────


@pytest.mark.asyncio
async def test_h6b_blind_sampler_at_boot_publishes_up_zero_and_alerts(
    engine, monkeypatch
):
    calls: list[dict] = []
    monkeypatch.setattr(
        liveness_mod, "publish", lambda **kw: calls.append(kw)
    )
    sampler = _BlindSampler()
    svc, alerter = _service(engine, _Repo(engine), sampler=sampler)

    await svc.arm()

    assert any(c.get("up") is False for c in calls), (
        "a blind sampler at boot published up=1 (the lie)"
    )
    assert any(
        "NO sample" in str(a.get("text", "")) for a in alerter.calls
    ), "the blind boot emitted NO alert"


# ── H6(c): the no-samples check is INDEPENDENT of _on_sample ───────────


@pytest.mark.asyncio
async def test_h6c_no_samples_tick_check_alerts(engine):
    sampler = _NeverSampled()
    svc, alerter = _service(engine, _Repo(engine), sampler=sampler)
    svc.loop = asyncio.get_running_loop()

    # A tick that fails with NO sample ever — on_tick (not on_sample).
    svc._on_tick_health(None)
    assert await _wait_for(lambda: bool(alerter.calls)), (
        "the no-samples tick check emitted NO alert"
    )
    assert any("NO sample" in str(a.get("text", "")) for a in alerter.calls)

    # Negative: a SUCCESSFUL tick never alerts.
    before = len(alerter.calls)
    svc._on_tick_health(make_sample())
    await asyncio.sleep(0.05)
    assert len(alerter.calls) == before


# ── H7: arming failure publishes up=0 and reports (source pin) ─────────


def test_h7_arming_failure_publishes_up_zero_and_reports():
    import daemon.api as api_mod

    src = pathlib.Path(api_mod.__file__).read_text()
    idx = src.index("disk-watchdog arming failed")
    window = src[idx : idx + 4000]
    assert "up=False" in window, "arming failure does not publish up=0"
    assert "Alerter(" in window and "emit(" in window, (
        "arming failure is not REPORTED"
    )


# ── H8: an evaluator exception ALERTS ──────────────────────────────────


@pytest.mark.asyncio
async def test_h8_evaluator_exception_alerts(engine):
    class _Rec:
        def __init__(self):
            self.calls: list[dict] = []

        async def emit(self, **kw):
            self.calls.append(kw)

    class _Boom:
        last_verdict = None

        def evaluate(self, _samples):
            raise RuntimeError("evaluator boom")

    sampler = _StubSampler(samples=[make_sample(0.99, offset_s=0.0)])
    manager = FakeManager(job_service=None)
    manager._source_repository = _Repo(engine)
    svc = DiskWatchdogService(
        manager=manager,
        engine=engine,
        config=_cfg(),
        ensure_backstop=False,
        sampler=sampler,
        alerter=_Rec(),
    )
    svc.evaluator = _Boom()
    svc.loop = asyncio.get_running_loop()

    svc._on_sample(sampler.samples[0])
    assert await _wait_for(lambda: bool(svc.alerter.calls)), (
        "the evaluator exception emitted NO alert"
    )
    assert any(
        "evaluator FAILED" in str(c.get("text", ""))
        for c in svc.alerter.calls
    )


# ── M12: an UNREADABLE identity scan REFUSES to mint ───────────────────


@pytest.mark.asyncio
async def test_m12_unreadable_identity_scan_refuses_to_mint(engine):
    class _BrokenRepo(_Repo):
        def list_source_configs(self, *_a, **_k):
            raise RuntimeError("scan down")

    repo = _BrokenRepo(engine)
    svc, alerter = _service(engine, repo)

    sid = await svc.ensure_backstop_schedule()
    assert sid is None, "an unreadable scan must not report 'ensured'"
    with Session(engine) as session:
        rows = list(session.exec(select(SourceConfig)))
    assert rows == [], "an unreadable scan MINTED a row (possible duplicate)"
    assert any(
        c.get("payload", {}).get("action") == "mint-refused-scan-unreadable"
        for c in alerter.calls
    ), "the refuse-to-mint posture was silent"


# ── M13: a NULL reservation refuses the dispatch ───────────────────────


@pytest.mark.asyncio
async def test_m13_none_reservation_refuses_the_dispatch(engine, monkeypatch):
    ev = Evaluator(_cfg())
    fences = Fences(engine, _cfg())
    monkeypatch.setattr(fences, "record_anchor", lambda *_a, **_k: None)
    jobs = FakeJobQueueService()
    act = Actuator(
        engine,
        _cfg(),
        evaluator=ev,
        fences=fences,
        job_queue_service_provider=lambda: jobs,
        agent_exists=lambda _a: True,
    )

    result = await act.dispatch_reclaim_lane(_sustained(ev))
    assert result.dispatched is False
    assert "no row id" in result.refused_reason
    assert jobs.calls == [], "a NULL reservation still enqueued a lane"


# ── M15: run_now must not block the event loop ─────────────────────────


@pytest.mark.asyncio
async def test_m15_run_now_tick_runs_off_the_loop(engine):
    class _SlowTickSampler(_StubSampler):
        def tick(self):
            time.sleep(0.3)  # statvfs + a synchronous commit, simulated
            return make_sample(used_ratio=0.5, offset_s=0.0)

    sampler = _SlowTickSampler()
    svc, _alerter = _service(engine, _Repo(engine), sampler=sampler)

    task = asyncio.ensure_future(svc.run_now(reason="m15"))
    started = time.monotonic()
    await asyncio.sleep(0.05)
    heartbeat = time.monotonic() - started
    assert heartbeat < 0.2, (
        f"the loop was BLOCKED by the inline tick ({heartbeat:.2f}s)"
    )
    result = await task
    assert result["armed"] is True
