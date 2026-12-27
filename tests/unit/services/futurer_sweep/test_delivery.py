"""Delivery tests (re-derived)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, AsyncMock

import pytest
from sqlmodel import SQLModel

from tests.helpers.room_harness import make_room_engine

from daemon.repositories.instance.models import Instance
from daemon.repositories.project.repository import SQLModelProjectRepository
from daemon.services.futurer_sweep.delivery import (
    DELIVERED,
    DELIVERY_APPEND_REFUSED,
    DELIVERY_NO_LIVE_ARI,
    DELIVERY_NO_ROOM,
    resolve_live_ari,
    deliver_to_room,
)


def _engine(tmp_path):
    eng = make_room_engine(tmp_path, "del.db")
    SQLModel.metadata.create_all(eng)
    proj_repo = SQLModelProjectRepository(eng)
    sid = proj_repo.ensure_system_default_project()
    import daemon.constants as dc
    dc.SYSTEM_DEFAULT_PROJECT_ID = sid
    return eng


def test_resolve_live_ari_picks_running_recent(tmp_path):
    eng = _engine(tmp_path)
    now = datetime.now(timezone.utc)
    with __import__("sqlmodel").Session(eng) as session:
        session.add(Instance(instance_id="i1", agent_id="ari", agent_dir="agents/ari", status="completed", last_activity_at=now))
        session.add(Instance(instance_id="i2", agent_id="ari", agent_dir="agents/ari", status="running", last_activity_at=now - timedelta(seconds=10)))
        session.commit()
    # completed with newer activity is NOT chosen
    assert resolve_live_ari(eng, now=now) == "i2"


def test_resolve_live_ari_none_when_no_live(tmp_path):
    eng = _engine(tmp_path)
    now = datetime.now(timezone.utc)
    with __import__("sqlmodel").Session(eng) as session:
        session.add(Instance(instance_id="i1", agent_id="ari", agent_dir="agents/ari", status="completed", last_activity_at=now))
        session.commit()
    assert resolve_live_ari(eng, now=now) is None


@pytest.mark.asyncio
async def test_deliver_to_room_no_live_ari(tmp_path):
    eng = _engine(tmp_path)
    outcome = await deliver_to_room(engine=eng, message="hi")
    assert outcome.status == DELIVERY_NO_LIVE_ARI


@pytest.mark.asyncio
async def test_deliver_to_room_patched_service_calls_tagged_members(tmp_path):
    eng = _engine(tmp_path)
    now = datetime.now(timezone.utc)
    with __import__("sqlmodel").Session(eng) as session:
        session.add(Instance(instance_id="i-live", agent_id="ari", agent_dir="agents/ari", status="running", last_activity_at=now))
        session.commit()

    # fake room service
    fake_service = MagicMock()
    fake_repo = MagicMock()
    fake_repo.find_active_system_room_by_kind.return_value = {"room_id": "room-1"}
    fake_service._repo = fake_repo
    fake_service.append_message = AsyncMock(return_value={"seq": 1})

    outcome = await deliver_to_room(engine=eng, message="hello", room_service=fake_service, now=now)
    assert outcome.status == DELIVERED
    assert outcome.delivered is True
    call = fake_service.append_message.call_args
    assert call is not None
    kwargs = call.kwargs
    assert kwargs.get("tagged_members") == ["i-live"]
    assert kwargs.get("room_id") == "room-1"


@pytest.mark.asyncio
async def test_deliver_to_room_raising_service_returns_typed_failure(tmp_path):
    eng = _engine(tmp_path)
    now = datetime.now(timezone.utc)
    with __import__("sqlmodel").Session(eng) as session:
        session.add(Instance(instance_id="i-live", agent_id="ari", agent_dir="agents/ari", status="running", last_activity_at=now))
        session.commit()

    fake_service = MagicMock()
    fake_repo = MagicMock()
    fake_repo.find_active_system_room_by_kind.return_value = {"room_id": "room-1"}
    fake_service._repo = fake_repo

    async def _raise(*a, **k):
        raise RuntimeError("boom")
    fake_service.append_message = _raise

    outcome = await deliver_to_room(engine=eng, message="hello", room_service=fake_service, now=now)
    assert outcome.status == DELIVERY_APPEND_REFUSED
    assert outcome.delivered is False
