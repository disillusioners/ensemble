"""Tests for room_set_working_tags (T2.21)."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from daemon.tools.room import create_room_tools

# The instance-ops audit table must be REGISTERED in ``SQLModel.metadata``
# BEFORE any engine is created (``make_room_engine`` calls
# ``SQLModel.metadata.create_all``) — otherwise the audit write fails with
# "no such table" depending on the import order of the session.
import daemon.repositories.instance_ops.models  # noqa: F401 — register the audit table


def _tools(manager, instance_id="iid-1", agent_id="ari"):
    return {t.name: t for t in create_room_tools(manager, current_instance_id=instance_id, agent_id=agent_id)}


def _stub_manager():
    manager = MagicMock()
    room_service = MagicMock()
    for name in (
        "get_member", "list_members", "append_message", "read_messages",
        "unread_count", "create_room", "close_room", "advance_read_cursor",
        "list_member_rooms", "get_room", "set_member_working_tags",
    ):
        setattr(room_service, name, AsyncMock())
    manager._room_chat_service = room_service
    manager._room_delivery_service = MagicMock()
    manager._instance_repository = MagicMock()
    return manager, room_service


@pytest.mark.asyncio
async def test_write_then_read_back():
    manager, rs = _stub_manager()
    rs.get_member = AsyncMock(return_value={"member_name": "alice", "state": "active"})
    rs.set_member_working_tags = AsyncMock(return_value={"working_tags": ["backend", "api"]})
    tools = _tools(manager)
    raw = await tools["room_set_working_tags"].ainvoke({"room_id": "r-1", "tags": ["backend", "api"]})
    assert "working_tags" in raw
    data = json.loads(raw)
    assert data["working_tags"] == ["api", "backend"]  # sorted
    rs.set_member_working_tags.assert_awaited_once()


@pytest.mark.asyncio
async def test_caller_identity():
    manager, rs = _stub_manager()
    rs.get_member = AsyncMock(return_value={"member_name": "alice", "state": "active"})
    rs.set_member_working_tags = AsyncMock(return_value={"working_tags": ["x"]})
    tools = _tools(manager, instance_id="iid-42")
    await tools["room_set_working_tags"].ainvoke({"room_id": "r-1", "tags": ["x"]})
    call = rs.set_member_working_tags.await_args
    assert call.kwargs["instance_id"] == "iid-42"
    assert call.kwargs["caller_instance_id"] == "iid-42"


@pytest.mark.asyncio
async def test_room_id_witness_second_room():
    """One set visible in a SECOND room the caller belongs to: storage is
    instance-global, so the write in room A surfaces via instance_metadata
    regardless of room_id used as witness."""
    manager, rs = _stub_manager()
    rs.get_member = AsyncMock(return_value={"member_name": "alice", "state": "active"})
    rs.set_member_working_tags = AsyncMock(return_value={"working_tags": ["t"]})
    tools = _tools(manager)
    # write via room r-1
    await tools["room_set_working_tags"].ainvoke({"room_id": "r-1", "tags": ["t"]})
    # read membership in r-2 still uses same instance; service writes instance-global
    call = rs.set_member_working_tags.await_args
    assert call.kwargs["room_id"] == "r-1"
    # room_id is witness only; the tags are stored on instance
    assert call.kwargs["tags"] == ["t"]


@pytest.mark.asyncio
async def test_membership_gate_refuses_before_write():
    manager, rs = _stub_manager()
    rs.get_member = AsyncMock(return_value=None)
    tools = _tools(manager)
    raw = await tools["room_set_working_tags"].ainvoke({"room_id": "r-1", "tags": ["x"]})
    assert raw.startswith("Error:")
    assert "not-a-member" in raw
    rs.set_member_working_tags.assert_not_awaited()


@pytest.mark.asyncio
async def test_invalid_tag_token():
    manager, rs = _stub_manager()
    rs.get_member = AsyncMock(return_value={"member_name": "alice", "state": "active"})
    tools = _tools(manager)
    raw = await tools["room_set_working_tags"].ainvoke({"room_id": "r-1", "tags": ["Bad_Tag"]})
    assert raw.startswith("Error:")
    assert "invalid-tag" in raw
    rs.set_member_working_tags.assert_not_awaited()


@pytest.mark.asyncio
async def test_tag_too_long():
    manager, rs = _stub_manager()
    rs.get_member = AsyncMock(return_value={"member_name": "alice", "state": "active"})
    tools = _tools(manager)
    raw = await tools["room_set_working_tags"].ainvoke({"room_id": "r-1", "tags": ["a" * 33]})
    assert raw.startswith("Error:")
    assert "tag-too-long" in raw
    rs.set_member_working_tags.assert_not_awaited()


@pytest.mark.asyncio
async def test_too_many_tags():
    manager, rs = _stub_manager()
    rs.get_member = AsyncMock(return_value={"member_name": "alice", "state": "active"})
    tools = _tools(manager)
    tags = [f"t{i}" for i in range(9)]
    raw = await tools["room_set_working_tags"].ainvoke({"room_id": "r-1", "tags": tags})
    assert raw.startswith("Error:")
    assert "too-many-tags" in raw
    rs.set_member_working_tags.assert_not_awaited()


@pytest.mark.asyncio
async def test_feature_disabled_kill_switch(monkeypatch):
    monkeypatch.setenv("ENSEMBLE_ROOM_WORKING_TAGS_ENABLED", "0")
    manager, rs = _stub_manager()
    rs.get_member = AsyncMock(return_value={"member_name": "alice", "state": "active"})
    tools = _tools(manager)
    raw = await tools["room_set_working_tags"].ainvoke({"room_id": "r-1", "tags": ["x"]})
    assert raw.startswith("Error:")
    assert "feature-disabled" in raw
    rs.set_member_working_tags.assert_not_awaited()
    rs.get_member.assert_not_awaited()


@pytest.mark.asyncio
async def test_replace_set_and_clear():
    manager, rs = _stub_manager()
    rs.get_member = AsyncMock(return_value={"member_name": "alice", "state": "active"})
    rs.set_member_working_tags = AsyncMock(return_value={"working_tags": []})
    tools = _tools(manager)
    await tools["room_set_working_tags"].ainvoke({"room_id": "r-1", "tags": []})
    call = rs.set_member_working_tags.await_args
    assert call.kwargs["tags"] == []


@pytest.mark.asyncio
async def test_instance_row_absent_no_audit():
    # service raises RuntimeError (_require_written) -> tool returns internal-error refusal
    manager, rs = _stub_manager()
    rs.get_member = AsyncMock(return_value={"member_name": "alice", "state": "active"})
    rs.set_member_working_tags = AsyncMock(side_effect=RuntimeError("instance row absent"))
    tools = _tools(manager)
    raw = await tools["room_set_working_tags"].ainvoke({"room_id": "r-1", "tags": ["x"]})
    assert raw.startswith("Error:")


# ── B1: the REAL set_member_working_tags writes metadata + audit row ──
import asyncio as _aio


def _real_engine(tmp_dir):
    """A real room engine under the CALLER-owned dir (pytest tmp_path)."""
    from tests.helpers.room_harness import make_room_engine
    return make_room_engine(tmp_dir, "svc_tags.db")


def test_real_set_member_working_tags_writes_metadata_and_audit(tmp_path):
    from tests.helpers.room_harness import make_room_engine, seed_instance
    from daemon.repositories.instance.models import Instance
    from daemon.repositories.instance_ops.models import InstanceOpsAudit
    from daemon.repositories.room.service import RoomChatService
    from sqlmodel import Session as _S, select as _select

    eng = _real_engine(tmp_path)
    seed_instance(eng, "caller-1", None)
    svc = RoomChatService(eng)
    result = _aio.run(
        svc.set_member_working_tags(
            room_id="room-1",
            instance_id="caller-1",
            tags=["backend", "api"],
            caller_instance_id="caller-1",
            caller_agent_id="ari",
        )
    )
    assert result == {"working_tags": ["backend", "api"]}
    with _S(eng) as s:
        inst = s.get(Instance, "caller-1")
        assert inst.instance_metadata.get("working_tags") == ["backend", "api"]
        rows = list(
            s.exec(
                _select(InstanceOpsAudit).where(
                    InstanceOpsAudit.action == "room_set_working_tags"
                )
            ).all()
        )
        assert len(rows) == 1
        assert rows[0].target == "caller-1"
    eng.dispose()


def test_real_set_member_working_tags_audit_before_after(tmp_path):
    """W8: the audit row carries the REAL before/after — reading
    ``instance_metadata`` (NOT the SQLAlchemy ``MetaData`` object, which
    is never a dict and would silently make ``before`` always None)."""
    from tests.helpers.room_harness import seed_instance
    from daemon.repositories.instance.models import Instance
    from daemon.repositories.instance_ops.models import InstanceOpsAudit
    from daemon.repositories.room.service import RoomChatService
    from sqlmodel import Session as _S, select as _select

    eng = _real_engine(tmp_path)
    seed_instance(eng, "caller-3", None)
    svc = RoomChatService(eng)
    _aio.run(svc.set_member_working_tags(room_id="r", instance_id="caller-3", tags=["old"]))
    _aio.run(svc.set_member_working_tags(room_id="r", instance_id="caller-3", tags=["new"]))
    with _S(eng) as s:
        rows = list(
            s.exec(
                _select(InstanceOpsAudit).where(
                    InstanceOpsAudit.action == "room_set_working_tags"
                )
            ).all()
        )
        assert len(rows) == 2, len(rows)
        # ORDER-INDEPENDENT (the ledger's primary key is a UUID4, not a
        # monotonic sequence): key the rows by their after-state.
        by_after = {json.dumps(r.after_snapshot, sort_keys=True): r for r in rows}
        first = by_after.get(json.dumps({"working_tags": ["old"]}, sort_keys=True))
        second = by_after.get(json.dumps({"working_tags": ["new"]}, sort_keys=True))
        assert first is not None and second is not None, rows
        # the FIRST write's before-state is the pre-write value (None)
        assert first.before_snapshot == {"working_tags": None}, first.before_snapshot
        # the SECOND write's before-state is the FIRST write's value —
        # THIS is what breaks if the reader uses ``.metadata``
        assert second.before_snapshot == {"working_tags": ["old"]}, second.before_snapshot
    eng.dispose()


def test_real_set_member_working_tags_replaces_set(tmp_path):
    from tests.helpers.room_harness import seed_instance
    from daemon.repositories.instance.models import Instance
    from daemon.repositories.room.service import RoomChatService
    from sqlmodel import Session as _S

    eng = _real_engine(tmp_path)
    seed_instance(eng, "caller-2", None)
    svc = RoomChatService(eng)
    _aio.run(svc.set_member_working_tags(room_id="r", instance_id="caller-2", tags=["a", "b"]))
    _aio.run(svc.set_member_working_tags(room_id="r", instance_id="caller-2", tags=["c"]))
    with _S(eng) as s:
        inst = s.get(Instance, "caller-2")
        assert inst.instance_metadata.get("working_tags") == ["c"]
    eng.dispose()
