"""D8 owner-tap mid-cycle gate tests."""

from __future__ import annotations

import os
import time
import uuid
from types import SimpleNamespace

import pytest
from sqlmodel import Session

from daemon.services.disk_watchdog import owner_tap
from daemon.repositories.task.models import Task

from .conftest import watchdog_config
from .test_owner_tap import (
    FakeManager,
    FakeService,
    _live_instance,
    _make_entry,
    _make_holder,
    _spawn_row,
)


@pytest.fixture(autouse=True)
def _reset_scan_state():
    owner_tap._LAST_SCAN_AT.clear()
    yield
    owner_tap._LAST_SCAN_AT.clear()


def _seed_task(engine, instance_id="inst-owner-1", status="running", work_id=None):
    Task.__table__.create(engine, checkfirst=True)
    wid = work_id or f"work-{uuid.uuid4().hex[:12]}"
    with Session(engine) as session:
        t = Task(instance_id=instance_id, status=status, work_id=wid)
        session.add(t)
        session.commit()
        session.refresh(t)
        return t, wid


def _mark_task(engine, task_id, status):
    with Session(engine) as session:
        t = session.get(Task, task_id)
        t.status = status
        session.add(t)
        session.commit()


# ── run_owner_tap ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_run_mid_cycle_deferred_then_delivered(engine, tmp_path):
    entry = _make_entry(tmp_path, size=4096)
    proc_root = _make_holder(tmp_path, entry)
    task, _ = _seed_task(engine, status="running")
    manager = FakeManager(instances=[_live_instance(status="idle")], spawn_rows=[_spawn_row()])
    service = FakeService(engine=engine, manager=manager)

    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )
    assert result["notices_sent"] == []
    assert manager.delivered == []
    assert result["entries"][0]["outcome"] == "deferred-mid-cycle"
    assert result["entries"][0].get("skipped_reason") == "instance-busy"
    assert result["deferred_mid_cycle"] == 1
    assert owner_tap.storage.latest_notice(
        engine, kind=owner_tap.NOTICE_KIND, subject="inst-owner-1"
    ) is None

    # mark completed -> delivered
    _mark_task(engine, task.id, "completed")
    owner_tap._LAST_SCAN_AT.clear()
    result2 = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )
    assert len(result2["notices_sent"]) == 1
    assert len(manager.delivered) == 1
    assert manager.delivered[0]["source"] == "system:disk_watchdog_owner_tap"
    notice = owner_tap.storage.latest_notice(
        engine, kind=owner_tap.NOTICE_KIND, subject="inst-owner-1"
    )
    assert notice is not None


@pytest.mark.asyncio
async def test_run_idle_owner_delivered_first(engine, tmp_path):
    entry = _make_entry(tmp_path, size=4096)
    proc_root = _make_holder(tmp_path, entry)
    manager = FakeManager(instances=[_live_instance(status="idle")], spawn_rows=[_spawn_row()])
    service = FakeService(engine=engine, manager=manager)
    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )
    assert len(result["notices_sent"]) == 1
    assert result["deferred_mid_cycle"] == 0


@pytest.mark.asyncio
async def test_run_query_error_fail_open(engine, tmp_path):
    # no Task table -> query error -> fail-open (delivered)
    entry = _make_entry(tmp_path, size=4096)
    proc_root = _make_holder(tmp_path, entry)
    manager = FakeManager(instances=[_live_instance(status="idle")], spawn_rows=[_spawn_row()])
    service = FakeService(engine=engine, manager=manager)
    # drop task table if exists
    try:
        Task.__table__.drop(engine, checkfirst=True)
    except Exception:
        pass
    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )
    assert len(result["notices_sent"]) == 1


@pytest.mark.asyncio
async def test_run_active_job_mid_cycle_deferred(engine, tmp_path):
    from daemon.repositories.job_queue.models import JobItem
    JobItem.__table__.create(engine, checkfirst=True)
    entry = _make_entry(tmp_path, size=4096)
    proc_root = _make_holder(tmp_path, entry)
    # active job item
    job_id = f"job-{uuid.uuid4().hex[:8]}"
    with Session(engine) as session:
        ji = JobItem(job_id=job_id, agent_id="a", agent_dir="/tmp", message="m",
                    instance_id="inst-owner-1", admission_state="active")
        session.add(ji)
        session.commit()
    # backing task running
    _seed_task(engine, status="running", work_id=job_id)
    manager = FakeManager(instances=[_live_instance(status="idle")], spawn_rows=[_spawn_row()])
    service = FakeService(engine=engine, manager=manager)
    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )
    assert result["entries"][0]["outcome"] == "deferred-mid-cycle"
    assert result["entries"][0].get("skipped_reason") == "instance-busy"
    assert result["deferred_mid_cycle"] == 1


# ── deleted-open emitter ────────────────────────────────────────────────


def _scan():
    return {
        "top_holders": [
            {
                "pid": 42,
                "comm": "python",
                "unit": "ensemble-exec-track-1.service",
                "path": "/var/tmp/huge.bin",
                "bytes": 3 * 1024**3,
                "size_exact": True,
                "instance_id": "inst-owner-1",
                "evidence": "holder-cgroup",
            }
        ]
    }


@pytest.mark.asyncio
async def test_deleted_open_mid_cycle_deferred_then_delivered(engine):
    _seed_task(engine, status="running")
    manager = FakeManager(instances=[_live_instance(status="idle")])
    service = FakeService(engine=engine, manager=manager)
    sent = await owner_tap.notify_deleted_open_holders(service, _scan())
    assert sent == []
    assert manager.delivered == []
    # ledger not written
    assert owner_tap.storage.latest_notice(
        engine, kind=owner_tap.NOTICE_KIND, subject="inst-owner-1"
    ) is None

    # mark completed
    # find task
    with Session(engine) as session:
        from sqlmodel import select
        t = session.exec(select(Task).where(Task.instance_id == "inst-owner-1")).first()
        t.status = "completed"
        session.add(t)
        session.commit()

    sent2 = await owner_tap.notify_deleted_open_holders(service, _scan())
    # rate-limited? no, because no notice yet; but scan same owner, first was deferred no ledger, so not rate-limited
    assert len(sent2) == 1
    assert len(manager.delivered) == 1


@pytest.mark.asyncio
async def test_deleted_open_idle_delivered_first(engine):
    manager = FakeManager(instances=[_live_instance(status="idle")])
    service = FakeService(engine=engine, manager=manager)
    sent = await owner_tap.notify_deleted_open_holders(service, _scan())
    assert len(sent) == 1


@pytest.mark.asyncio
async def test_deleted_open_query_error_fail_open(engine):
    manager = FakeManager(instances=[_live_instance(status="idle")])
    service = FakeService(engine=engine, manager=manager)
    try:
        Task.__table__.drop(engine, checkfirst=True)
    except Exception:
        pass
    sent = await owner_tap.notify_deleted_open_holders(service, _scan())
    assert len(sent) == 1
