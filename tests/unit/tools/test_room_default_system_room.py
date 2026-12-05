"""The OPTIONAL ``room_id`` — the default system Ari room (Phase 4).

SYSTEM-LEVEL COMMISSION #2 (D-XR-9 / D-XR-15) — the BEHAVIOURAL leg
(B7(c)) of the default-room resolver. The resolver's four-row
taxonomy, exercised through the REAL room tools over the REAL
``RoomChatService`` + a real file-backed SQLite engine (the F9-parity
room harness), the same way the room-tool matrix does it.

Coverage map:

* the three inputs declare ``room_id`` as OPTIONAL (``str | None``,
  ``default=None``) — and the OTHER fields' validation is unchanged;
* an OMITTED ``room_id`` resolves to the GLOBAL system Ari room for
  ALL THREE verbs (``room_post`` / ``room_read`` /
  ``room_set_working_tags``);
* a NON-Ari caller is refused with ``default-room-not-available``
  AND NEVER reaches the repository (the default must not become a
  capability oracle — R-XR-7);
* an Ari who is NOT a member is refused by the EXISTING membership
  gate — the resolver SUCCEEDS (the default is a convenience, NEVER a
  grant — D-XR-9);
* an Ari with no materialized system room is refused with the
  "not materialized" message;
* a LEGACY per-tree ``ari_room`` room is NEVER the default (the
  SCOPE-KEYED lookup — D-XR-15 / AC4.12);
* an EXPLICIT ``room_id`` is byte-for-byte today's behaviour — the
  differential (AC4.7): the resolver returns the id untouched, makes
  NO repository call for it, and the verbs answer with the base
  refusal strings.
"""

from __future__ import annotations

import asyncio
import json
from typing import Iterator
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

import daemon.repositories.event.models  # noqa: F401
import daemon.repositories.instance.models  # noqa: F401
# BEFORE any engine is created (``make_room_engine`` calls
# ``create_all``) — the audit table must be registered or the working-
# tags write fails with "no such table".
import daemon.repositories.instance_ops.models  # noqa: F401
from daemon.repositories.instance.models import Instance
from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.repositories.room.models import RoomMessage
from daemon.services.joined_room_context import (
    ARI_ROOM_NAME,
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
)
from daemon.services.room_delivery import RoomDeliveryService
from daemon.tools.room import (
    TOKEN_DEFAULT_ROOM_NOT_AVAILABLE,
    RoomPostInput,
    RoomReadInput,
    RoomSetWorkingTagsInput,
    _resolve_default_room_id,
    create_room_tools,
)
from tests.helpers.room_harness import (
    join_member,
    make_room_engine,
    seed_instance,
)

#: An Ari that IS a member of the global room.
ARI_MEMBER = "ari-member-1"
#: An Ari that is NOT a member of anything.
ARI_OUTSIDER = "ari-outsider-1"
#: A NON-Ari caller (the default room is Ari-only).
WORKER = "worker-1"


def _manager(engine: Engine, svc: RoomChatService):
    """A manager stub carrying the room seams the tools touch."""
    manager = MagicMock()
    manager.has_live_graph_task = MagicMock(return_value=False)
    manager.set_injection = MagicMock()
    manager.enqueue_message = AsyncMock(return_value=MagicMock(queued=True))
    manager.get_queue_stats = AsyncMock(
        return_value={"pending_count": 0, "processing_count": 0}
    )
    manager._room_chat_service = svc
    manager._room_delivery_service = RoomDeliveryService(manager, svc)
    manager._instance_repository = MagicMock()
    manager._instance_repository.get_tree_root_id = MagicMock(return_value="tree-1")
    return manager


def _tools(manager, instance_id: str, agent_id: str = "ari"):
    return {
        t.name: t
        for t in create_room_tools(
            manager, current_instance_id=instance_id, agent_id=agent_id
        )
    }


def _call(coro):
    return asyncio.run(coro)


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_room_engine(tmp_path, "room_default.db")
    yield eng
    eng.dispose()


@pytest.fixture
def stack(engine):
    """The GLOBAL system room (sentinel-owned) + the three callers."""
    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    created = repo.create_room(
        name=ARI_ROOM_NAME,
        tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_member_name="system",
        owner_agent_id="ari",
        system_kind=SYSTEM_ROOM_KIND_ARI,
    )
    global_rid = created["room"]["room_id"]
    # an Ari MEMBER of the global room
    seed_instance(engine, ARI_MEMBER, None)
    join_member(engine, global_rid, ARI_MEMBER, "scout")
    # an Ari who is NOT a member of any room
    seed_instance(engine, ARI_OUTSIDER, None)
    # a NON-Ari caller (the default is Ari-only)
    with Session(engine) as s:
        s.add(
            Instance(
                instance_id=WORKER,
                agent_id="worker",
                agent_dir="/agents/worker",
                parent_id=None,
                status="idle",
            )
        )
        s.commit()
    return engine, repo, svc, global_rid


# ── the schema (T4.3 / AC4.3) ──────────────────────────────────────────


def test_the_three_inputs_declare_the_room_id_optional():
    for cls in (RoomPostInput, RoomReadInput, RoomSetWorkingTagsInput):
        field = cls.model_fields["room_id"]
        assert field.default is None, cls
        assert field.is_required() is False, cls
        assert "None" in str(field.annotation), (cls, field.annotation)
    # the OMITTED id is accepted — and the OTHER fields' validation is
    # unchanged (``text`` / ``tags`` stay REQUIRED).
    assert RoomPostInput(text="hi").room_id is None
    assert RoomReadInput().room_id is None
    assert RoomSetWorkingTagsInput(tags=["x"]).room_id is None
    with pytest.raises(Exception):
        RoomPostInput()
    with pytest.raises(Exception):
        RoomSetWorkingTagsInput()


# ── the default resolution (B7(c) leg 1) ───────────────────────────────


def test_an_omitted_room_id_resolves_to_the_global_room_for_all_three_tools(stack):
    engine, repo, svc, global_rid = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, ARI_MEMBER, "ari")
    # ── room_post: the message lands in the GLOBAL room.
    raw = _call(tools["room_post"].ainvoke({"text": "milestone one"}))
    payload = json.loads(raw)
    assert payload["room_id"] == global_rid, payload
    with Session(engine) as s:
        rows = list(
            s.exec(select(RoomMessage).where(RoomMessage.room_id == global_rid)).all()
        )
    assert len(rows) == 1, rows
    # ── room_read: the GLOBAL room's log comes back.
    raw = _call(tools["room_read"].ainvoke({}))
    payload = json.loads(raw)
    assert [m["text"] for m in payload["messages"]] == ["milestone one"], payload
    # ── room_set_working_tags: the write lands on the GLOBAL room.
    raw = _call(tools["room_set_working_tags"].ainvoke({"tags": ["backend"]}))
    payload = json.loads(raw)
    assert payload["room_id"] == global_rid, payload
    assert payload["working_tags"] == ["backend"], payload
    # NOTHING was written to any other room.
    with Session(engine) as s:
        others = list(
            s.exec(select(RoomMessage).where(RoomMessage.room_id != global_rid)).all()
        )
    assert others == [], others


# ── the non-Ari refusal (B7(c) leg 2 — R-XR-7) ────────────────────────


def test_a_non_ari_caller_is_refused_without_a_repository_call(stack, monkeypatch):
    engine, repo, svc, global_rid = stack
    calls = {"lookup": 0, "get_room": 0}
    orig_lookup = RoomRepository.find_active_system_room_by_kind
    orig_get_room = RoomRepository.get_room

    def _spy_lookup(self, system_kind):
        calls["lookup"] += 1
        return orig_lookup(self, system_kind)

    def _spy_get_room(self, room_id):
        calls["get_room"] += 1
        return orig_get_room(self, room_id)

    monkeypatch.setattr(
        RoomRepository, "find_active_system_room_by_kind", _spy_lookup
    )
    monkeypatch.setattr(RoomRepository, "get_room", _spy_get_room)
    manager = _manager(engine, svc)
    tools = _tools(manager, WORKER, "worker")
    for label, payload in (
        ("room_post", {"text": "hi"}),
        ("room_read", {}),
        ("room_set_working_tags", {"tags": ["x"]}),
    ):
        raw = _call(tools[label].ainvoke(payload))
        assert raw.startswith("Error:"), (label, raw)
        assert TOKEN_DEFAULT_ROOM_NOT_AVAILABLE in raw, (label, raw)
        assert (
            "the omitted room_id default is the system Ari room" in raw
        ), (label, raw)
    # NO repository call at all — the refusal fires BEFORE the first DB
    # touch (the default must never leak the room's existence).
    assert calls == {"lookup": 0, "get_room": 0}, calls


# ── the membership gate keeps the authority (B7(c) leg 3 / AC4.6) ─────


def test_an_ari_who_is_not_a_member_is_refused_by_the_membership_gate(stack):
    engine, repo, svc, global_rid = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, ARI_OUTSIDER, "ari")
    # room_post — the EXISTING membership gate (not-a-member), NOT the
    # resolver's token.
    raw = _call(tools["room_post"].ainvoke({"text": "hi"}))
    assert raw.startswith("Error:"), raw
    assert "not-a-member" in raw, raw
    assert TOKEN_DEFAULT_ROOM_NOT_AVAILABLE not in raw, raw
    # room_set_working_tags — the same gate.
    raw = _call(tools["room_set_working_tags"].ainvoke({"tags": ["x"]}))
    assert raw.startswith("Error:"), raw
    assert "not-a-member" in raw, raw
    assert TOKEN_DEFAULT_ROOM_NOT_AVAILABLE not in raw, raw
    # room_read — the fail-closed READ predicate (room-not-found).
    raw = _call(tools["room_read"].ainvoke({}))
    assert raw.startswith("Error:"), raw
    assert "room-not-found" in raw, raw
    assert TOKEN_DEFAULT_ROOM_NOT_AVAILABLE not in raw, raw
    # NOTHING was written.
    with Session(engine) as s:
        assert list(s.exec(select(RoomMessage)).all()) == []


# ── the not-materialized refusal (B7(c) leg 4) ────────────────────────


def test_an_ari_without_a_materialized_system_room_is_refused(engine):
    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    seed_instance(engine, ARI_MEMBER, None)
    manager = _manager(engine, svc)
    tools = _tools(manager, ARI_MEMBER, "ari")
    for label, payload in (
        ("room_post", {"text": "hi"}),
        ("room_read", {}),
        ("room_set_working_tags", {"tags": ["x"]}),
    ):
        raw = _call(tools[label].ainvoke(payload))
        assert raw.startswith("Error:"), (label, raw)
        assert TOKEN_DEFAULT_ROOM_NOT_AVAILABLE in raw, (label, raw)
        assert (
            "system room not materialized (it materializes on the first "
            "Ari spawn)" in raw
        ), (label, raw)


# ── a legacy per-tree room is NEVER the default (B7(c) leg 5 / AC4.12) ─


def test_a_legacy_per_tree_room_is_never_the_default(engine):
    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    # a LEGACY per-tree ``ari_room`` room — the tree-scoped scope key,
    # so the SCOPE-KEYED lookup can never see it.
    legacy = repo.create_room(
        name=ARI_ROOM_NAME,
        tree_root_id="root-1",
        owner_instance_id="root-1",
        owner_member_name="lead",
        system_kind=SYSTEM_ROOM_KIND_ARI,
    )
    legacy_rid = legacy["room"]["room_id"]
    seed_instance(engine, ARI_MEMBER, None)
    join_member(engine, legacy_rid, ARI_MEMBER, "scout")
    manager = _manager(engine, svc)
    tools = _tools(manager, ARI_MEMBER, "ari")
    raw = _call(tools["room_post"].ainvoke({"text": "hi"}))
    assert raw.startswith("Error:"), raw
    assert TOKEN_DEFAULT_ROOM_NOT_AVAILABLE in raw, raw
    assert (
        "system room not materialized (it materializes on the first "
        "Ari spawn)" in raw
    ), raw
    # the LEGACY room was never written to, and the scope-keyed lookup
    # does not resolve it.
    with Session(engine) as s:
        assert list(s.exec(select(RoomMessage)).all()) == []
    assert repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI) is None


# ── the EXPLICIT path is byte-for-byte unchanged (AC4.7) ───────────────


def test_an_explicit_room_id_is_returned_byte_for_byte(stack, monkeypatch):
    engine, repo, svc, global_rid = stack
    calls = {"lookup": 0}
    orig_lookup = RoomRepository.find_active_system_room_by_kind

    def _spy_lookup(self, system_kind):
        calls["lookup"] += 1
        return orig_lookup(self, system_kind)

    monkeypatch.setattr(
        RoomRepository, "find_active_system_room_by_kind", _spy_lookup
    )
    # an Ari caller — the id is returned UNTOUCHED.
    resolved, refusal = _call(
        _resolve_default_room_id(global_rid, "ari", svc)
    )
    assert resolved == global_rid
    assert refusal is None
    # a NON-Ari caller — the explicit path is NOT Ari-only.
    resolved, refusal = _call(
        _resolve_default_room_id(global_rid, "worker", svc)
    )
    assert resolved == global_rid
    assert refusal is None
    # the explicit path NEVER consults the repository.
    assert calls == {"lookup": 0}, calls


def test_the_explicit_room_id_path_answers_with_the_base_refusals(stack):
    engine, repo, svc, global_rid = stack
    manager = _manager(engine, svc)
    # a NON-MEMBER caller naming the room EXPLICITLY — the base
    # behaviour, byte-for-byte (the membership gate's own texts).
    tools = _tools(manager, ARI_OUTSIDER, "ari")
    raw = _call(tools["room_post"].ainvoke({"room_id": global_rid, "text": "hi"}))
    assert raw == (
        "Error: room_post REFUSED — reason=not-a-member: "
        f"you are not an active member of room {global_rid} — "
        "posting is refused (fail-closed)"
    ), raw
    raw = _call(tools["room_read"].ainvoke({"room_id": global_rid}))
    assert raw == (
        "Error: room_read REFUSED — reason=room-not-found: "
        f"room {global_rid} is not available to you (not a member, "
        "or it was purged)"
    ), raw
    raw = _call(
        tools["room_set_working_tags"].ainvoke(
            {"room_id": global_rid, "tags": ["x"]}
        )
    )
    assert raw == (
        "Error: room_set_working_tags REFUSED — reason=not-a-member: "
        f"you are not an active member of room {global_rid}"
    ), raw
