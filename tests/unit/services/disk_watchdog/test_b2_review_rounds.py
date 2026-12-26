"""B2 — re-review rounds: R3 (adoption), W-3 (on-loop task drain/alert),
W-5 (durable start), and the W1/W2 pins.

R3: a POST-planted ``config.system_key`` row (``system_owned != True``)
must NEVER be adopted; a PROTECTED row that drifted (dead cron,
``autostart=False``, ``status='stopped'``) is adopted AND repaired AND
started, and after adoption the real boot-filter predicate does not skip
it (durable across restart).

W-3: an on-loop hand-off failure ALERTS (rule 5 — never log-only) and
``disarm()`` DRAINS tracked on-loop tasks.

W1 pin: the manual tick's follow-through is thread-scoped — exactly ONE
follow-through for a manual run (1 dispatch + 1 alert), while a
scheduled tick racing inside the window is NOT muted.

W2 pin: ``status()`` reports ``anchor_kind`` correctly for BOTH kinds
(the entry's ``kind`` stays the REQUESTED kind even when the barring
anchor is of the other kind — the clobber mutant goes RED here).
"""

from __future__ import annotations

import asyncio
import threading
from types import SimpleNamespace

import pytest
from sqlmodel import Session, select

from daemon.repositories.source.models import SourceConfig
from daemon.services.disk_watchdog import liveness
from daemon.services.disk_watchdog.config import WatchdogConfig
from daemon.services.disk_watchdog.service import (
    BACKSTOP_LABEL,
    BACKSTOP_SYSTEM_KEY,
    DiskWatchdogService,
)

from .conftest import FakeJobQueueService, FakeManager, make_sample
from .test_c1_async_dispatch import _actuator


def _cfg():
    from .conftest import watchdog_config

    return watchdog_config()


class _StubSampler:
    """Branch-only sampler stand-in (no thread started)."""

    def __init__(self, samples=None, on_tick=None, tick_sample=None):
        self.samples = list(samples or [])
        self.tick_sample = tick_sample
        self.tick_count = len(self.samples)
        self.running = True
        self.interval_s = 60
        self.last_error = None
        self.persist_errors = 0
        self.last_sample = self.samples[-1] if self.samples else None
        self.last_tick_gap_s = None
        self._on_tick = on_tick

    def tick(self):
        sample = (
            self.tick_sample
            if self.tick_sample is not None
            else make_sample(used_ratio=0.99, offset_s=300.0)
        )
        self.samples.append(sample)
        self.tick_count += 1
        self.last_sample = sample
        if self._on_tick is not None:
            self._on_tick(sample)
        return sample

    def ring_snapshot(self):
        return list(self.samples)

    def preload(self, _rows):
        return 0

    def start(self):
        self.running = True

    def stop(self):
        self.running = False
        return None

    def last_sample_age_seconds(self):
        return 0.0

    def avg_sample_cost_ms(self):
        return 0.0

    def last_sample_cost_ms(self):
        return 0.0


class _Repo:
    """SourceConfig repository stand-in over the REAL table (with the
    daemon-internal write paths the service uses: create / update /
    status)."""

    def __init__(self, engine):
        self.engine = engine
        self.status_updates: list[tuple[str, str]] = []

    def list_source_configs(self, _a=None, _b=None, limit=200, offset=0):
        with Session(self.engine) as session:
            stmt = (
                select(SourceConfig)
                .order_by(SourceConfig.created_at)
                .offset(offset)
                .limit(limit)
            )
            return list(session.exec(stmt))

    def get_source_config(self, source_id):
        with Session(self.engine) as session:
            return session.get(SourceConfig, source_id)

    def create_source_config(
        self, source_type, name, config, credentials=None, enabled=True,
        autostart=True, source_id=None, system_owned=False,
    ):
        import uuid
        from datetime import datetime, timezone

        row = SourceConfig(
            source_id=source_id or str(uuid.uuid4()),
            source_type=source_type,
            name=name,
            config=config,
            credentials=credentials,
            enabled=enabled,
            autostart=autostart,
            system_owned=bool(system_owned),
            status="stopped",
            created_at=datetime.now(timezone.utc).isoformat(),
            updated_at=datetime.now(timezone.utc).isoformat(),
        )
        with Session(self.engine) as session:
            session.add(row)
            session.commit()
            session.refresh(row)
        return row

    def update_source_config(
        self, source_id, source_type=None, name=None, config=None,
        credentials=None, enabled=None, autostart=None,
    ):
        from datetime import datetime, timezone

        with Session(self.engine) as session:
            row = session.get(SourceConfig, source_id)
            if row is None:
                return None
            if source_type is not None:
                row.source_type = source_type
            if name is not None:
                row.name = name
            if config is not None:
                row.config = config
            if enabled is not None:
                row.enabled = enabled
            if autostart is not None:
                row.autostart = autostart
            row.updated_at = datetime.now(timezone.utc).isoformat()
            session.add(row)
            session.commit()
            session.refresh(row)
            return row

    def update_source_status(self, source_id, status, error_message=None):
        from datetime import datetime, timezone

        self.status_updates.append((source_id, status))
        with Session(self.engine) as session:
            row = session.get(SourceConfig, source_id)
            if row is None:
                return None
            row.status = status
            row.error_message = error_message
            row.updated_at = datetime.now(timezone.utc).isoformat()
            session.add(row)
            session.commit()
            session.refresh(row)
            return row


class _AlertRecorder:
    def __init__(self):
        self.calls: list[dict] = []

    async def emit(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(anomaly=False, room=False, log=True, errors=[])


def _patch_start(monkeypatch):
    """Patch the daemon-internal start seam; record the calls."""
    import daemon.services.scheduling_service as scheduling_service

    starts: list[str] = []

    async def _fake_start(source_id, _row):
        starts.append(source_id)
        return True

    monkeypatch.setattr(
        scheduling_service, "_rebuild_register_start", _fake_start
    )
    return starts


def _service(engine, repo, *, sampler=None, jobs=None):
    alerter = _AlertRecorder()
    manager = FakeManager(job_service=jobs)
    manager._source_repository = repo
    # I1: production always has a project repository; the queue-pause
    # probe RAISES without one (fail-closed). Default: NOT paused.
    manager._project_repository = SimpleNamespace(
        get=lambda _pid: SimpleNamespace(job_queue_paused=False),
        get_by_name=lambda _n: None,
    )
    svc = DiskWatchdogService(
        manager=manager,
        engine=engine,
        config=_cfg(),
        ensure_backstop=False,
        skill_head_guard_required=False,
        sampler=sampler or _StubSampler(),
        alerter=alerter,
    )
    return svc, alerter


# ── R3a: a planted keyed row is NEVER adopted ──────────────────────────


@pytest.mark.asyncio
async def test_r3a_planted_non_system_keyed_row_is_not_adopted(
    engine, monkeypatch
):
    repo = _Repo(engine)
    repo.create_source_config(
        "scheduler",
        "planted-imposter",
        {
            "system_key": BACKSTOP_SYSTEM_KEY,  # forged identity
            "agent": "worker",
            "schedule": "0 0 1 1 *",
        },
        None,
        True,
        True,
        "planted-1",
        False,  # NOT system_owned — the protection flag is absent
    )
    starts = _patch_start(monkeypatch)
    svc, _alerter = _service(engine, repo)

    sid = await svc.ensure_backstop_schedule()
    assert sid and sid != "planted-1", "a planted keyed row was ADOPTED"

    rows = repo.list_source_configs()
    protected = [
        row
        for row in rows
        if row.config.get("system_key") == BACKSTOP_SYSTEM_KEY
        and row.system_owned is True
    ]
    assert len(protected) == 1, "the protected backstop was never minted"
    assert protected[0].source_id == sid
    planted_row = repo.get_source_config("planted-1")
    assert planted_row.system_owned is False
    assert planted_row.name == "planted-imposter"  # untouched, never adopted
    assert sid in starts


# ── R3b: a drifted PROTECTED row is adopted + repaired + started ───────


def _make_drifted_protected(repo):
    repo.create_source_config(
        "scheduler",
        BACKSTOP_LABEL,
        {
            "agent": "worker",              # drifted
            "schedule": "0 0 1 1 *",        # dead cron — drifted
            "timezone": "UTC",
            "recurrence": "cron",
            "system_key": BACKSTOP_SYSTEM_KEY,
        },
        None,
        True,
        False,                              # autostart drifted
        "dw-drifted-1",
        True,                               # PROTECTED
    )
    repo.update_source_status("dw-drifted-1", "stopped")


@pytest.mark.asyncio
async def test_r3b_drifted_protected_row_adopted_repaired_and_started(
    engine, monkeypatch
):
    repo = _Repo(engine)
    _make_drifted_protected(repo)
    starts = _patch_start(monkeypatch)
    svc, _alerter = _service(engine, repo)

    sid = await svc.ensure_backstop_schedule()
    assert sid == "dw-drifted-1", "the protected row was not adopted"

    row = repo.get_source_config(sid)
    # REPAIRED: canonical fields re-asserted.
    assert row.config["schedule"] == "0 * * * *"
    assert row.config["agent"] == "ari"
    assert row.config["condition"]["metric"] == liveness.GAUGE_WORK_DUE
    assert row.config["condition"]["op"] == "gte"
    assert row.config["condition"]["threshold"] == 1
    assert row.config["system_key"] == BACKSTOP_SYSTEM_KEY
    assert row.enabled is True
    assert row.autostart is True
    # STARTED (the daemon-internal start seam was invoked).
    assert "dw-drifted-1" in starts
    # W-5: status reset so the boot filter no longer skips the row.
    assert row.status == "starting"
    assert ("dw-drifted-1", "starting") in repo.status_updates


# ── R3c: after adopt, the boot filter does NOT skip (durable) ──────────


@pytest.mark.asyncio
async def test_r3c_adopted_row_survives_the_boot_filter_predicate(
    engine, monkeypatch
):
    repo = _Repo(engine)
    _make_drifted_protected(repo)
    _patch_start(monkeypatch)
    svc, _alerter = _service(engine, repo)

    sid = await svc.ensure_backstop_schedule()

    # Read back through a FRESH session (the durable record), then apply
    # the REAL boot-filter predicate (registry.py: enabled, autostart,
    # status not in {stopped, cancelled}).
    row = repo.get_source_config(sid)
    skipped = (
        (not row.enabled)
        or (not getattr(row, "autostart", True))
        or row.status in {"stopped", "cancelled"}
    )
    assert skipped is False, "the boot filter would still skip the backstop"

    # ...and a SECOND ensure adopts the SAME row (no re-mint, still sane).
    again = await svc.ensure_backstop_schedule()
    assert again == sid
    row2 = repo.get_source_config(sid)
    assert row2.status not in {"stopped", "cancelled"}


# ── W-3: failing on-loop hand-off ALERTS; disarm DRAINS ────────────────


@pytest.mark.asyncio
async def test_w3_failing_onloop_handoff_alerts_and_disarm_drains(engine):
    svc, alerter = _service(engine, _Repo(engine))
    svc.loop = asyncio.get_running_loop()

    async def _boom():
        raise RuntimeError("handoff exploded")

    svc._hand_off(_boom())  # we ARE the loop thread → scheduled + tracked

    for _ in range(200):
        if alerter.calls:
            break
        await asyncio.sleep(0.01)
    assert alerter.calls, "a failed on-loop hand-off emitted NO alert"
    text = str(alerter.calls[0].get("text", ""))
    assert "hand-off FAILED" in text
    assert alerter.calls[0]["severity"] == "caution"

    # drain: a slow hand-off handed off on-loop is awaited by disarm.
    seen: list[str] = []

    async def _slow():
        await asyncio.sleep(0.05)
        seen.append("drained")

    svc._hand_off(_slow())
    result = await svc.disarm()
    assert seen == ["drained"], "disarm did not drain the on-loop task"
    assert result["handoffs_drained"] >= 1


# ── W2 pin: anchor_kind for BOTH kinds ─────────────────────────────────


@pytest.mark.asyncio
async def test_w2_status_reports_anchor_kind_for_both_kinds(engine):
    svc, _alerter = _service(engine, _Repo(engine))
    svc.fences.record_anchor("disk-cleanup", "lane-x")

    status = await svc.status()
    by_kind = {entry["kind"]: entry for entry in status["anchors"]}
    assert set(by_kind) == {"disk-cleanup", "worktree-reclaim"}

    owned = by_kind["disk-cleanup"]
    assert owned["admissible"] is False
    assert owned["anchor_kind"] == "disk-cleanup"

    cross = by_kind["worktree-reclaim"]
    # The REQUESTED kind WINS; the anchor's own kind is reported apart.
    assert cross["kind"] == "worktree-reclaim"
    assert cross["anchor_kind"] == "disk-cleanup"
    assert cross["admissible"] is False


# ── W1 pin: the manual window is THREAD-scoped ─────────────────────────


@pytest.mark.asyncio
async def test_w1_manual_run_single_follow_through(engine):
    """1 dispatch + 1 alert — the manual tick is not double-followed."""
    jobs = FakeJobQueueService()
    sampler = _StubSampler(
        samples=[make_sample(used_ratio=0.99, offset_s=0.0)]
    )
    svc, alerter = _service(engine, _Repo(engine), sampler=sampler, jobs=jobs)
    sampler._on_tick = svc._on_sample
    svc.loop = asyncio.get_running_loop()
    svc.actuator = _actuator(engine, jobs, evaluator=svc.evaluator,
                             fences=svc.fences)

    result = await svc.run_now(reason="w1-dedupe")
    # Let any (mutant) scheduled follow-through run before counting.
    await asyncio.sleep(0.05)

    assert result.get("dispatched") is True
    assert len(jobs.calls) == 1, f"dispatch count: {len(jobs.calls)}"
    assert len(alerter.calls) == 1, f"alert count: {len(alerter.calls)}"


@pytest.mark.asyncio
async def test_w1_scheduled_tick_inside_the_manual_window_is_not_muted(
    engine,
):
    """A SCHEDULED tick racing inside the manual window still follows
    through — the mute belongs to the OWNING thread only."""
    jobs = FakeJobQueueService()
    samples = [
        make_sample(used_ratio=0.99, offset_s=0.0),
        make_sample(used_ratio=0.99, offset_s=300.0),
    ]
    sampler = _StubSampler(samples=samples)
    svc, _alerter = _service(engine, _Repo(engine), sampler=sampler, jobs=jobs)
    svc.loop = asyncio.get_running_loop()
    svc.actuator = _actuator(engine, jobs, evaluator=svc.evaluator,
                             fences=svc.fences)

    # Open the manual window in THIS context (as run_now does mid-tick).
    from daemon.services.disk_watchdog import service as service_mod

    token = service_mod._MANUAL_TICK.set(True)
    try:
        scheduled = make_sample(used_ratio=0.99, offset_s=600.0)
        sampler.samples.append(scheduled)
        sampler.tick_count += 1
        sampler.last_sample = scheduled

        # The SAMPLER thread's tick lands inside the window.
        worker = threading.Thread(
            target=svc._on_sample, args=(scheduled,), daemon=True
        )
        worker.start()
        for _ in range(1000):
            if not worker.is_alive():
                break
            await asyncio.sleep(0.01)
        assert not worker.is_alive(), "sampler-thread tick hung"
        assert len(jobs.calls) == 1, "scheduled tick was MUTED (missed)"

        # The OWNING thread's own tick is still muted (the dedupe).
        svc._on_sample(make_sample(used_ratio=0.99, offset_s=900.0))
        assert len(jobs.calls) == 1, "manual tick double-followed"
    finally:
        service_mod._MANUAL_TICK.reset(token)
