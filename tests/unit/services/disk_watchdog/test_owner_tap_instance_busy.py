"""D8 owner-tap instance-status guard tests."""

from __future__ import annotations

import os
import time
import uuid
from types import SimpleNamespace

import pytest
from sqlmodel import Session, select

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


def _task_count(engine):
    try:
        with Session(engine) as session:
            return len(session.exec(select(Task)).all())
    except Exception:
        return 0


def _pending_task_count(engine):
    try:
        with Session(engine) as session:
            return len(session.exec(select(Task).where(Task.status == "pending")).all())
    except Exception:
        return 0


# ── run_owner_tap ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_run_busy_running_deferred(engine, tmp_path):
    entry = _make_entry(tmp_path, size=4096)
    proc_root = _make_holder(tmp_path, entry)
    manager = FakeManager(instances=[_live_instance(status="running")], spawn_rows=[_spawn_row()])
    service = FakeService(engine=engine, manager=manager)

    before = _task_count(engine)
    before_pending = _pending_task_count(engine)

    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )
    assert result["notices_sent"] == []
    assert manager.delivered == []
    assert result["entries"][0]["outcome"] == "deferred-instance-busy"
    assert result["entries"][0].get("skipped_reason") == "instance-busy"
    assert result["deferred_instance_busy"] == 1
    assert owner_tap.storage.latest_notice(
        engine, kind=owner_tap.NOTICE_KIND, subject="inst-owner-1"
    ) is None
    # task count unchanged
    assert _task_count(engine) == before
    assert _pending_task_count(engine) == before_pending
    # scan result skipped_reason
    assert result["skipped_reason"] == "instance-busy"


@pytest.mark.asyncio
async def test_run_busy_waiting_children_deferred(engine, tmp_path):
    entry = _make_entry(tmp_path, size=4096)
    proc_root = _make_holder(tmp_path, entry)
    manager = FakeManager(instances=[_live_instance(status="waiting_children")], spawn_rows=[_spawn_row()])
    service = FakeService(engine=engine, manager=manager)

    before = _task_count(engine)
    before_pending = _pending_task_count(engine)

    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )
    assert result["notices_sent"] == []
    assert manager.delivered == []
    assert result["entries"][0]["outcome"] == "deferred-instance-busy"
    assert result["deferred_instance_busy"] == 1
    assert _task_count(engine) == before
    assert _pending_task_count(engine) == before_pending


@pytest.mark.asyncio
async def test_run_idle_delivered(engine, tmp_path):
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
    assert len(manager.delivered) == 1
    assert result["deferred_instance_busy"] == 0


@pytest.mark.asyncio
async def test_run_defer_not_drop_no_ledger(engine, tmp_path):
    entry = _make_entry(tmp_path, size=4096)
    proc_root = _make_holder(tmp_path, entry)
    manager = FakeManager(instances=[_live_instance(status="running")], spawn_rows=[_spawn_row()])
    service = FakeService(engine=engine, manager=manager)

    await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )
    # ledger not consumed
    assert owner_tap.storage.latest_notice(
        engine, kind=owner_tap.NOTICE_KIND, subject="inst-owner-1"
    ) is None


@pytest.mark.asyncio
async def test_run_fail_open_status_read_raises(engine, tmp_path):
    entry = _make_entry(tmp_path, size=4096)
    proc_root = _make_holder(tmp_path, entry)
    manager = FakeManager(instances=[_live_instance(status="running")], spawn_rows=[_spawn_row()])
    # make status read raise
    manager._instance_repository.get = lambda iid: (_ for _ in ()).throw(RuntimeError("boom"))
    service = FakeService(engine=engine, manager=manager)

    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )
    # fail-open: delivered
    assert len(result["notices_sent"]) == 1
    assert len(manager.delivered) == 1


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
async def test_deleted_open_busy_running_deferred(engine):
    manager = FakeManager(instances=[_live_instance(status="running")])
    service = FakeService(engine=engine, manager=manager)
    sent = await owner_tap.notify_deleted_open_holders(service, _scan())
    assert sent == []
    assert manager.delivered == []
    assert owner_tap.storage.latest_notice(
        engine, kind=owner_tap.NOTICE_KIND, subject="inst-owner-1"
    ) is None


@pytest.mark.asyncio
async def test_deleted_open_busy_waiting_children_deferred(engine):
    manager = FakeManager(instances=[_live_instance(status="waiting_children")])
    service = FakeService(engine=engine, manager=manager)
    sent = await owner_tap.notify_deleted_open_holders(service, _scan())
    assert sent == []
    assert manager.delivered == []


@pytest.mark.asyncio
async def test_deleted_open_idle_delivered(engine):
    manager = FakeManager(instances=[_live_instance(status="idle")])
    service = FakeService(engine=engine, manager=manager)
    sent = await owner_tap.notify_deleted_open_holders(service, _scan())
    assert len(sent) == 1
    assert len(manager.delivered) == 1


@pytest.mark.asyncio
async def test_deleted_open_fail_open(engine):
    manager = FakeManager(instances=[_live_instance(status="running")])
    manager._instance_repository.get = lambda iid: (_ for _ in ()).throw(RuntimeError("boom"))
    service = FakeService(engine=engine, manager=manager)
    sent = await owner_tap.notify_deleted_open_holders(service, _scan())
    assert len(sent) == 1
    assert len(manager.delivered) == 1


@pytest.mark.asyncio
async def test_deleted_open_defer_not_drop(engine):
    manager = FakeManager(instances=[_live_instance(status="running")])
    service = FakeService(engine=engine, manager=manager)
    await owner_tap.notify_deleted_open_holders(service, _scan())
    assert owner_tap.storage.latest_notice(
        engine, kind=owner_tap.NOTICE_KIND, subject="inst-owner-1"
    ) is None


# helper-level
def test_helper_returns_status():
    inst = _live_instance(status="running")
    mgr = FakeManager(instances=[inst])
    assert owner_tap._owner_instance_status(mgr, "inst-owner-1") == "running"
    assert owner_tap._owner_is_instance_busy(mgr, "inst-owner-1") is True


def test_helper_fail_open():
    mgr = FakeManager(instances=[_live_instance(status="running")])
    mgr._instance_repository.get = lambda iid: (_ for _ in ()).throw(RuntimeError("boom"))
    assert owner_tap._owner_instance_status(mgr, "inst-owner-1") == ""
    assert owner_tap._owner_is_instance_busy(mgr, "inst-owner-1") is False
