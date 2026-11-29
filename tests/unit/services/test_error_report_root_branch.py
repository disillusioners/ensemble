"""Seam E / E-1 — root task failure terminalizes the instance (R9 i)."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

from daemon.repositories.factory import create_instance_repository
from daemon.repositories.instance.models import Instance, InstanceHierarchy
from daemon.services.error_reporting import ErrorReportingService

_ROOT = __import__("pathlib").Path(__file__).resolve().parents[3]


@pytest.fixture()
def db_engine():
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    SQLModel.metadata.create_all(engine, tables=[Instance.__table__, InstanceHierarchy.__table__])
    yield engine
    engine.dispose()


def _manager(engine):
    from daemon.repositories.instance.repository import SQLModelInstanceRepository

    mgr = MagicMock()
    mgr.engine = engine
    mgr.write_guard = MagicMock()
    repo = create_instance_repository(engine=engine, create_tables=False)
    mgr._instance_repository = repo
    mgr._queue_repository = MagicMock()
    mgr._events_service = None
    # service resolver for anomaly etc not needed
    return mgr, repo


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro) if False else asyncio.run(coro)


def test_root_task_failure_terminalizes_instance(db_engine):
    mgr, repo = _manager(db_engine)
    iid = "root-inst"
    repo.create(instance_id=iid, agent_id="dev", agent_dir="/tmp", status="running", parent_id=None)
    svc = ErrorReportingService(manager=mgr)
    asyncio.run(svc._send_error_report(instance_id=iid, error="boom", error_type="execution_error", message_id=None))
    inst = repo.get(iid)
    assert inst is not None
    assert inst.status == "error"




@pytest.mark.parametrize("terminal", ["completed", "error", "terminated", "failed"])
def test_root_already_terminal_no_write(db_engine, terminal):
    mgr, repo = _manager(db_engine)
    iid = "root-term"
    repo.create(instance_id=iid, agent_id="dev", agent_dir="/tmp", status=terminal, parent_id=None)
    inst_before = repo.get(iid)
    updated_before = inst_before.updated_at
    svc = ErrorReportingService(manager=mgr)
    asyncio.run(svc._send_error_report(instance_id=iid, error="boom", error_type="execution_error", message_id=None))
    inst_after = repo.get(iid)
    assert inst_after.status == terminal
    # updated_at unchanged (no write)
    assert inst_after.updated_at == updated_before


    # No enqueue to parent
    mgr._queue_repository.list.assert_not_called() if hasattr(mgr._queue_repository, "list") else None

