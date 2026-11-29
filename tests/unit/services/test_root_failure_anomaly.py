"""Seam E / E-3 — root-internal failure files an anomaly report (AC-E9..E11, E13)."""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from unittest.mock import MagicMock, patch

import pytest

from daemon.services.message_processing_errors import handle_message_processing_error
from daemon.tools.nest_report import _anomaly_service


def _mgr_with_anomaly(anomaly_svc=None, parent_id=None, agent_id="dev-agent"):
    mgr = MagicMock()
    meta = MagicMock()
    meta.parent_id = parent_id
    meta.agent_id = agent_id
    meta.agent_name = "dev"
    meta.agent_dir = "/tmp"
    mgr._instance_repository = MagicMock()
    mgr._instance_repository.get.return_value = meta
    mgr._queue_repository = MagicMock()
    mgr._events_service = None
    mgr._live_hub = None
    mgr._job_queue_service = None
    mgr._error_reporting_service = None
    mgr._anomaly_service = anomaly_svc
    mgr.anomaly_service = anomaly_svc
    async def _publish(*a, **k):
        return None
    mgr._publish_instance_lifecycle_event = _publish
    mgr.enqueue_message = MagicMock()
    # _send_error_report: make it a coroutine that terminalizes root via manager engine? Use MagicMock returning None
    async def _ser(**kw):
        return None
    mgr._send_error_report = _ser
    return mgr, meta


@pytest.mark.asyncio
async def test_ac_e9_root_files_anomaly():
    calls = []
    anomaly = MagicMock()
    async def _ar(**kw):
        calls.append(kw)
        return MagicMock()
    anomaly.accept_report = _ar

    mgr, meta = _mgr_with_anomaly(anomaly_svc=anomaly, parent_id=None, agent_id="dev-agent")
    iid = f"root-{uuid.uuid4()}"
    err_text = f"SENTINEL-ERR-{uuid.uuid4()}"
    payload = f"SENTINEL-PAYLOAD-{uuid.uuid4()}"
    tid = f"task-{uuid.uuid4()}"
    wid = f"work-{uuid.uuid4()}"
    mid = f"msg-{uuid.uuid4()}"

    await handle_message_processing_error(
        instance_manager=mgr,
        instance_id=iid,
        error=RuntimeError(err_text),
        message_id=mid,
        task_id=tid,
        work_id=wid,
    )

    assert len(calls) == 1
    kw = calls[0]
    assert kw["category"] == "wedge-suspected"
    assert kw["severity"] == "major"
    assert kw["instance_id"] == iid
    assert kw["agent_id"] == "dev-agent"
    desc = kw["description"]
    assert iid in desc
    assert tid in desc
    assert wid in desc
    assert mid in desc
    assert err_text not in desc
    assert payload not in desc


@pytest.mark.asyncio
async def test_ac_e10_service_none_no_raise():
    mgr, meta = _mgr_with_anomaly(anomaly_svc=None, parent_id=None)
    iid = f"root-{uuid.uuid4()}"
    # should not raise
    await handle_message_processing_error(
        instance_manager=mgr,
        instance_id=iid,
        error=RuntimeError("boom"),
        message_id=None,
    )
    # warning logged (best-effort; no assertion on exact)


@pytest.mark.asyncio
async def test_ac_e10_accept_raises_no_raise():
    anomaly = MagicMock()
    async def _ar(**kw):
        raise RuntimeError("rate-limited-token")
    anomaly.accept_report = _ar
    mgr, meta = _mgr_with_anomaly(anomaly_svc=anomaly, parent_id=None)
    iid = f"root-{uuid.uuid4()}"
    await handle_message_processing_error(
        instance_manager=mgr,
        instance_id=iid,
        error=RuntimeError("boom"),
        message_id=None,
    )
    # no raise


@pytest.mark.asyncio
async def test_ac_e11_child_no_anomaly():
    calls = []
    anomaly = MagicMock()
    async def _ar(**kw):
        calls.append(kw)
        return MagicMock()
    anomaly.accept_report = _ar
    mgr, meta = _mgr_with_anomaly(anomaly_svc=anomaly, parent_id="parent-x")
    iid = f"child-{uuid.uuid4()}"
    await handle_message_processing_error(
        instance_manager=mgr,
        instance_id=iid,
        error=RuntimeError("boom"),
        message_id=None,
    )
    assert len(calls) == 0


def test_ac_e13_no_asyncio_run_in_file():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[3]
    text = (root / "daemon/services/message_processing_errors.py").read_text()
    assert "asyncio.run(" not in text


def test_ac_e13_to_thread_pin_error_reporting():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[3]
    text = (root / "daemon/services/error_reporting.py").read_text()
    assert "asyncio.to_thread" in text


@pytest.mark.asyncio
async def test_ac_e5_root_exactly_one_lifecycle_event():
    """AC-E5: handle_message_processing_error on a root publishes exactly ONE
    lifecycle event (step 2); the E-1 root branch publishes none."""
    publish_calls = []

    async def _publish(*a, **k):
        publish_calls.append((a, k))

    mgr = MagicMock()
    meta = MagicMock()
    meta.parent_id = None
    meta.agent_id = "dev-agent"
    meta.agent_name = "dev"
    meta.agent_dir = "/tmp"
    mgr._instance_repository = MagicMock()
    mgr._instance_repository.get.return_value = meta
    mgr._queue_repository = MagicMock()
    mgr._events_service = None
    mgr._live_hub = None
    mgr._job_queue_service = None
    mgr._error_reporting_service = None
    mgr._anomaly_service = None
    mgr._publish_instance_lifecycle_event = _publish
    mgr.enqueue_message = MagicMock()

    async def _ser(**kw):
        return None
    mgr._send_error_report = _ser

    iid = f"root-{uuid.uuid4()}"
    await handle_message_processing_error(
        instance_manager=mgr,
        instance_id=iid,
        error=RuntimeError("boom"),
        message_id=None,
    )
    assert len(publish_calls) == 1

    # E-1 root branch publishes none: drive _send_error_report root path
    from daemon.services.error_reporting import ErrorReportingService
    # build a minimal db-backed manager for the real root path
    import asyncio as _a
    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool
    from sqlmodel import SQLModel
    from daemon.repositories.factory import create_instance_repository
    from daemon.repositories.instance.models import Instance, InstanceHierarchy

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine, tables=[Instance.__table__, InstanceHierarchy.__table__])
    repo = create_instance_repository(engine=engine, create_tables=False)
    repo.create(instance_id=iid, agent_id="dev", agent_dir="/tmp", status="running", parent_id=None)

    mgr2 = MagicMock()
    mgr2.engine = engine
    mgr2.write_guard = MagicMock()
    mgr2._instance_repository = repo
    mgr2._queue_repository = MagicMock()
    mgr2._events_service = None
    mgr2._live_hub = None
    mgr2._task_repo = None
    mgr2.enqueue_message = MagicMock()
    async def _enq(**kw):
        mgr2.enqueue_message(**kw)
        r = MagicMock(); r.message_id = "m"; return r
    mgr2.enqueue_message.side_effect = _enq

    svc = ErrorReportingService(manager=mgr2)
    before = len(publish_calls)
    await svc._send_error_report(instance_id=iid, error="boom", error_type="execution_error", message_id=None)
    # root branch publishes no lifecycle event
    assert len(publish_calls) == before
    assert len(publish_calls) == 1
    engine.dispose()
