"""AC-A1.3 / AC-A1.4 / AC-A1.10 / AC-A1.11 — the stamp lands in the spawn txn.

Drives the REAL ``_spawn_instance_db_sync`` against a scratch SQLite
engine (no live DB) with a recording commit listener, and both manager
facades with a fake lifecycle service. No ``InstanceManager`` is
constructed.
"""

from __future__ import annotations

import ast
import asyncio
import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event
from sqlmodel import Session, select as sqlmodel_select

from daemon.manager import InstanceManager
from daemon.repositories.instance.models import Instance, InstanceHierarchy
from daemon.services.dispatch_intent import (
    DispatchIntentConflict,
    build_intent,
)
from daemon.services.instance_lifecycle import InstanceLifecycleService

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture()
def engine():
    engine = create_engine("sqlite://")
    Instance.__table__.create(engine)
    InstanceHierarchy.__table__.create(engine)
    return engine


class _Guard:
    def write_enter(self) -> None:
        pass

    def write_exit(self) -> None:
        pass


def _spawn(engine, *, instance_id="spawn-intent-1", metadata=None, intent=None):
    service = object.__new__(InstanceLifecycleService)
    return service._spawn_instance_db_sync(
        engine,
        _Guard(),
        instance_id=instance_id,
        resolved_agent_id="developer",
        resolved_agent_dir="agents/developer",
        version_tag=None,
        agent_name="Developer",
        parent_id=None,
        project_id=None,
        instance_metadata=metadata or {},
        room_join=None,
        dispatch_intent=intent,
    )


def _row(engine, instance_id):
    with Session(engine) as session:
        return session.exec(
            sqlmodel_select(Instance).where(Instance.instance_id == instance_id)
        ).first()


def test_stamp_commits_with_the_row_in_one_transaction(engine):
    stamp = build_intent("none-by-design", "api-spawn", "operator", None, 0)
    snapshots: list[dict | None] = []

    def at_commit(conn):
        raw = conn.exec_driver_sql(
            "SELECT metadata FROM instances WHERE instance_id = 'spawn-intent-1'"
        ).scalar()
        snapshots.append(json.loads(raw) if raw else None)

    event.listen(engine, "commit", at_commit)
    try:
        _spawn(engine, intent=stamp)
    finally:
        event.remove(engine, "commit", at_commit)

    assert len(snapshots) == 1
    assert snapshots[0]["dispatch_intent"]["kind"] == "none-by-design"
    row = _row(engine, "spawn-intent-1")
    assert row is not None
    assert row.instance_metadata["dispatch_intent"]["reason"] == "api-spawn"


def test_no_intent_leaves_key_absent(engine):
    _spawn(engine)
    row = _row(engine, "spawn-intent-1")
    assert row is not None
    assert "dispatch_intent" not in row.instance_metadata


def test_conflicting_kind_rolls_back_and_leaves_no_row(engine):
    existing = build_intent("none-by-design", "api-spawn", "operator", None, 0)
    incoming = build_intent("spawn-brief", "spawn-tool", "p", "spawn:p:c", 3600)
    with pytest.raises(DispatchIntentConflict):
        _spawn(engine, metadata={"dispatch_intent": existing}, intent=incoming)
    assert _row(engine, "spawn-intent-1") is None
    with Session(engine) as session:
        assert session.exec(sqlmodel_select(Instance)).all() == []


def test_same_kind_is_a_noop(engine):
    existing = build_intent("spawn-brief", "spawn-tool", "p", "spawn:p:c", 3600)
    incoming = build_intent("spawn-brief", "council-spawn", "p", "spawn:p:c", 3600)
    _spawn(engine, metadata={"dispatch_intent": existing}, intent=incoming)
    row = _row(engine, "spawn-intent-1")
    assert row.instance_metadata["dispatch_intent"]["reason"] == "spawn-tool"


def test_no_instances_column_for_the_stamp(engine):
    with engine.connect() as conn:
        columns = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(instances)")}
    assert "dispatch_intent" not in columns


def test_merge_lives_inside_db_sync_not_the_async_caller():
    """M-A1-i control: hoisting the merge above the hop must RED."""
    source = (REPO_ROOT / "daemon/services/instance_lifecycle.py").read_text()
    tree = ast.parse(source)
    functions = {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    # Methods are nested in the class; collect them by walking.
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            functions[node.name] = node

    def calls_merge(node):
        return any(
            isinstance(child, ast.Call)
            and isinstance(child.func, ast.Name)
            and child.func.id == "merge_dispatch_intent"
            for child in ast.walk(node)
        )

    assert calls_merge(functions["_spawn_instance_db_sync"])
    assert not calls_merge(functions["spawn_instance"])


class _FakeLifecycle:
    def __init__(self):
        self.captured = None

    def spawn_instance(self, **kwargs):
        self.captured = kwargs
        return "instance-1", None


class _FakeManager:
    def __init__(self, lifecycle):
        self._lifecycle_service = lifecycle
        self._mcp_service = None

    def spawn_instance(self, **kwargs):
        return self._lifecycle_service.spawn_instance(**kwargs)

    async def spawn_instance_async(self, **kwargs):
        """The ASYNC facade the tool bodies await (f1-offloop-route).

        Delegates to the same sync ``spawn_instance`` above — faithful to
        the real facade for an agent OUTSIDE the sonic pre-flight set.
        """
        return self._lifecycle_service.spawn_instance(**kwargs)

    async def ensure_mcp_preloaded(self, *args, **kwargs):
        return None


def test_sync_manager_facade_forwards_stamp_intact():
    lifecycle = _FakeLifecycle()
    stamp = build_intent("spawn-brief", "spawn-tool", "p", "spawn:p:c", 3600)
    fake = _FakeManager(lifecycle)
    InstanceManager.spawn_instance(fake, agent_id="developer", dispatch_intent=stamp)
    assert lifecycle.captured["dispatch_intent"] == stamp


def test_async_manager_facade_forwards_stamp_intact():
    lifecycle = _FakeLifecycle()
    stamp = build_intent("inbound-message", "mapper-inbound", "intake", "inbound:s:m", 900)
    fake = _FakeManager(lifecycle)
    result = asyncio.run(
        InstanceManager.spawn_instance_with_mcp(
            fake, instance_id="instance-1", agent_id="developer", dispatch_intent=stamp
        )
    )
    assert result == "instance-1"
    assert lifecycle.captured["dispatch_intent"] == stamp
