"""The room FEATURE switch — ``ENSEMBLE_ROOM_FEATURE_ENABLED`` (D-ARR-6).

The Ari-room rebuild's "room feature off" switch (the M1 leaf
``daemon.services.room_feature.resolve_room_feature_enabled``): with
the switch OFF,

* EVERY agent-facing room verb refuses with the typed
  ``feature-disabled`` token — and the tools STAY GRANTED (the fence:
  the switch narrows no grant; it refuses INSIDE the body) — kills
  mutant **M11** (the feature switch's verb refusal removed);
* the layer-2 gate still comes FIRST (a blank agent id answers
  ``unknown-agent`` even with the feature off — the gate/switch order
  is pinned);
* the refusal touches NO service seam (a pure env read);
* :meth:`RoomDeliveryService.route_post` answers its standard summary
  with ONE ``feature-disabled`` warning and WAKES NOBODY — no lane
  runs, no cursor moves, no event is emitted (the tagged row stays
  durable above the cursors);
* the boot pass routes nothing (zero counts + ``feature_disabled``)
  and the completion gate's re-attempt defers — the two other wake
  paths honour the same switch;
* the switch is read at CALL TIME: one in-process flip changes the
  answer on the very next call (no boot capture).

The delivery legs run on the REAL ``RoomChatService`` + repository
over a file-backed SQLite engine (the room-matrix harness) with a
MagicMock manager whose wake seams (``set_injection`` /
``enqueue_message``) are the observable "did anybody get woken".
"""

from __future__ import annotations

import asyncio
from typing import Iterator
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session

import daemon.repositories.event.models  # noqa: F401
import daemon.repositories.instance.models  # noqa: F401
from daemon.repositories.event.models import Event
from daemon.repositories.instance.models import Instance
from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.repositories.room.models import ChatRoomMember
from daemon.services.room_delivery import (
    ROUTING_WARNING_FEATURE_DISABLED,
    RoomDeliveryService,
)
from daemon.services.room_feature import (
    ROOM_FEATURE_ENV,
    resolve_room_feature_enabled,
)
from daemon.tools._tool_registry import (
    DYNAMIC_TOOL_NAMES,
    KNOWN_TOOL_NAMES,
    PRIVILEGED_TOOL_CATEGORIES,
)
from daemon.tools.room import ROOM_TOOLS, TOKEN_FEATURE_DISABLED, create_room_tools
from tests.helpers.room_harness import join_member, make_room, make_room_engine, seed_instance

OWNER = "owner-1"
MEMBER = "child-1"
MEMBER_NAME = "worker"


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_room_engine(tmp_path, "room_feature_disabled.db")
    yield eng
    eng.dispose()


@pytest.fixture
def feature_off(monkeypatch):
    """The switch OFF for the test's duration (the in-process flip)."""
    monkeypatch.setenv(ROOM_FEATURE_ENV, "0")
    assert resolve_room_feature_enabled() is False


@pytest.fixture
def feature_on(monkeypatch):
    monkeypatch.setenv(ROOM_FEATURE_ENV, "1")
    assert resolve_room_feature_enabled() is True


def _manager(svc: RoomChatService | None, engine: Engine | None = None) -> MagicMock:
    """A manager stub: the room service (or None), the lifecycle seams."""
    manager = MagicMock(name="InstanceManager")
    manager._room_chat_service = svc
    manager.has_live_graph_task = MagicMock(return_value=True)
    manager.set_injection = MagicMock()
    manager.enqueue_message = AsyncMock(return_value=MagicMock(queued=True))
    manager.get_queue_stats = AsyncMock(
        return_value={"pending_count": 0, "processing_count": 0}
    )
    manager._instance_repository = MagicMock()
    manager._instance_repository.get_tree_root_id = MagicMock(return_value=OWNER)
    manager._room_delivery_service = None
    return manager


def _tools(manager: MagicMock, caller: str = OWNER) -> dict:
    return {
        t.name: t
        for t in create_room_tools(
            manager, current_instance_id=caller, agent_id="ari"
        )
    }


#: One minimal payload per verb (the gate's inputs are valid; the body
#: must reach the switch, never a schema error).
PAYLOADS: dict[str, dict] = {
    "room_create": {"name": "scene-3"},
    "room_post": {"room_id": "r-1", "text": "hello"},
    "room_read": {"room_id": "r-1"},
    "room_task_decision": {"room_id": "r-1", "proposal_seq": 1, "decision": "revive"},
    "room_close": {"room_id": "r-1"},
    "room_set_working_tags": {"room_id": "r-1", "tags": ["backend"]},
    "room_rejoin": {"room_id": "r-1"},
    "room_join": {"channel": "scene-3"},
}


# ── 1. every verb refuses; the tools stay granted ──────────────────────


class TestEveryVerbRefuses:
    def test_the_payload_table_covers_every_verb(self):
        assert set(PAYLOADS) == set(ROOM_TOOLS)

    async def test_every_verb_refuses_feature_disabled_while_off(self, feature_off):
        """Kills **M11**: with the switch off, every one of the eight
        verbs answers the house refusal envelope with the typed
        ``feature-disabled`` token — the switch's env name rides the
        message so the operator can act on it."""
        service = MagicMock(name="RoomChatService")
        for seam_name in (
            "get_room", "get_member", "list_members", "append_message",
            "read_messages", "create_room", "close_room", "grant_room_seat",
            "join_room", "rejoin_room", "validate_room_join", "list_rooms_for_tree",
            "advance_read_cursor",
        ):
            setattr(service, seam_name, AsyncMock())
        tools = _tools(_manager(service))
        assert set(tools) == set(ROOM_TOOLS)
        for verb, payload in PAYLOADS.items():
            raw = await tools[verb].ainvoke(payload)
            assert raw.startswith("Error:"), (verb, raw)
            assert f"{verb} REFUSED" in raw, (verb, raw)
            assert f"reason={TOKEN_FEATURE_DISABLED}" in raw, (verb, raw)
            assert ROOM_FEATURE_ENV in raw, (verb, raw)

    async def test_the_refusal_touches_no_service_seam(self, feature_off):
        """The switch is a pure env read — a refused verb reaches NO
        service seam at all (no DB touch, no write)."""
        service = MagicMock(name="RoomChatService")
        for seam_name in (
            "get_room", "get_member", "list_members", "append_message",
            "read_messages", "create_room", "close_room", "grant_room_seat",
            "join_room", "rejoin_room", "validate_room_join", "list_rooms_for_tree",
        ):
            setattr(service, seam_name, AsyncMock())
        tools = _tools(_manager(service))
        for verb, payload in PAYLOADS.items():
            await tools[verb].ainvoke(payload)
        for seam_name in (
            "get_room", "get_member", "list_members", "append_message",
            "read_messages", "create_room", "close_room", "grant_room_seat",
            "join_room", "rejoin_room", "validate_room_join", "list_rooms_for_tree",
        ):
            getattr(service, seam_name).assert_not_called()

    async def test_the_gate_precedes_the_switch(self, feature_off):
        """The layer-2 gate is still the FIRST logic: with the feature
        off AND a blank agent id, the refusal is ``unknown-agent`` — the
        switch never pre-empts the authorization layer."""
        tools = {
            t.name: t
            for t in create_room_tools(
                _manager(None), current_instance_id="iid-1", agent_id=""
            )
        }
        for verb, payload in PAYLOADS.items():
            raw = await tools[verb].ainvoke(payload)
            assert "reason=unknown-agent" in raw, (verb, raw)
            assert TOKEN_FEATURE_DISABLED not in raw, (verb, raw)

    async def test_the_switch_is_read_at_call_time(self, monkeypatch):
        """One in-process flip: the SAME tool object refuses while off
        and runs (to its next refusal) once on — no boot capture."""
        monkeypatch.setenv(ROOM_FEATURE_ENV, "0")
        service = MagicMock(name="RoomChatService")
        tools = _tools(_manager(service))
        raw_off = await tools["room_read"].ainvoke({"room_id": "r-1"})
        assert f"reason={TOKEN_FEATURE_DISABLED}" in raw_off, raw_off
        monkeypatch.setenv(ROOM_FEATURE_ENV, "1")
        service.get_room = AsyncMock(return_value=None)
        raw_on = await tools["room_read"].ainvoke({"room_id": "r-1"})
        assert TOKEN_FEATURE_DISABLED not in raw_on, raw_on
        assert "reason=room-not-found" in raw_on, raw_on

    def test_the_tools_stay_granted(self):
        """THE FENCE (load-bearing): the switch narrows no grant. The
        eight names stay in BOTH registry lists, the category stays
        privileged, and the factory still constructs every tool — a
        switched-off daemon takes away the BEHAVIOUR, never the tool."""
        for name in ROOM_TOOLS:
            assert name in DYNAMIC_TOOL_NAMES, name
            assert name in KNOWN_TOOL_NAMES, name
        assert "room" in PRIVILEGED_TOOL_CATEGORIES
        constructed = {
            t.name
            for t in create_room_tools(
                _manager(None), current_instance_id="iid-1", agent_id="ari"
            )
        }
        assert constructed == set(ROOM_TOOLS)

    def test_the_default_is_on(self, monkeypatch):
        """An ABSENT switch leaves the feature ON (the house default-ON
        policy — an operator must never lose the room feature by
        typo)."""
        monkeypatch.delenv(ROOM_FEATURE_ENV, raising=False)
        assert resolve_room_feature_enabled() is True


# ── 2. the delivery lane wakes nobody ──────────────────────────────────


@pytest.fixture
def stack(engine):
    """A topic room with the owner ('lead') and a LIVE running member
    ('worker') — the seat an ``@tag`` would inject into."""
    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    seed_instance(engine, OWNER, None, "idle")
    room_id = make_room(repo, tree_root=OWNER, owner=OWNER, owner_member_name="lead")
    seed_instance(engine, MEMBER, OWNER, "running")
    join_member(engine, room_id, MEMBER, MEMBER_NAME)
    return engine, repo, svc, room_id


def _member_row(engine, room_id, iid):
    with Session(engine) as s:
        return s.get(ChatRoomMember, (room_id, iid))


def _event_count(engine, kind="room_tag_delivery") -> int:
    with Session(engine) as s:
        from sqlmodel import select

        return len(s.exec(select(Event).where(Event.kind == kind)).all())


class TestRoutePostWakesNobody:
    def test_route_post_carries_the_warning_and_wakes_nobody(self, stack, feature_off):
        """``route_post`` with the feature off: the STANDARD summary
        shape (the three published keys, nothing renamed), ONE
        ``feature-disabled`` warning, NO lane outcome — and the live
        running seat is neither injected nor enqueued, its cursors do
        not move, its status is unchanged, and NO delivery event is
        emitted. The row stays durable."""
        engine, repo, svc, room_id = stack
        manager = _manager(svc)
        delivery = RoomDeliveryService(manager, svc)
        post = asyncio.run(
            svc.append_message(
                room_id=room_id,
                author_instance_id=OWNER,
                author_name="lead",
                text_body="ping",
                tagged_members=[MEMBER_NAME],
                addressed_members=[],
            )
        )
        before = _member_row(engine, room_id, MEMBER).model_copy()
        events_before = _event_count(engine)

        res = asyncio.run(delivery.route_post(room_id=room_id, post=post))

        assert set(res) == {"tag_outcomes", "addressed_outcomes", "warnings"}, res
        assert res["tag_outcomes"] == [] and res["addressed_outcomes"] == []
        assert res["warnings"] == [
            {
                "kind": "room",
                "name": room_id,
                "reason": ROUTING_WARNING_FEATURE_DISABLED,
            }
        ], res
        assert ROUTING_WARNING_FEATURE_DISABLED == "feature-disabled"
        manager.set_injection.assert_not_called()
        manager.enqueue_message.assert_not_called()
        after = _member_row(engine, room_id, MEMBER)
        assert after.last_delivered_seq == before.last_delivered_seq
        assert after.last_read_seq == before.last_read_seq
        with Session(engine) as s:
            assert s.get(Instance, MEMBER).status == "running"
        assert _event_count(engine) == events_before
        # The row itself is durable (the switch disables the wake, not
        # the record).
        assert post["seq"] == 1

    def test_the_same_post_routes_once_the_switch_is_on(self, stack, feature_on):
        """The differential: with the switch on, the SAME post routes
        into the live seat (injected) — the warning is absent. The pin
        is non-vacuous: the off-leg's silence is the switch's doing."""
        engine, repo, svc, room_id = stack
        manager = _manager(svc)
        delivery = RoomDeliveryService(manager, svc)
        post = asyncio.run(
            svc.append_message(
                room_id=room_id,
                author_instance_id=OWNER,
                author_name="lead",
                text_body="ping",
                tagged_members=[MEMBER_NAME],
                addressed_members=[],
            )
        )
        res = asyncio.run(delivery.route_post(room_id=room_id, post=post))
        assert res["warnings"] == [], res
        assert [o["outcome"] for o in res["tag_outcomes"]] == ["injected"], res
        assert manager.set_injection.call_count == 1

    def test_the_redeliver_reattempt_defers(self, stack, feature_off):
        """The completion gate's re-attempt honours the same switch —
        ``deferred_cursor`` (leave-durable), no lane, no wake."""
        engine, repo, svc, room_id = stack
        manager = _manager(svc)
        delivery = RoomDeliveryService(manager, svc)
        post = asyncio.run(
            svc.append_message(
                room_id=room_id,
                author_instance_id=OWNER,
                author_name="lead",
                text_body="ping",
                tagged_members=[MEMBER_NAME],
                addressed_members=[],
            )
        )
        member = repo.get_member(room_id, MEMBER)
        outcome = asyncio.run(
            delivery.redeliver_tag_for_member(
                room_id=room_id, post=post, member=member
            )
        )
        assert outcome == "deferred_cursor", outcome
        manager.set_injection.assert_not_called()
        manager.enqueue_message.assert_not_called()

    def test_the_boot_pass_routes_nothing(self, stack, feature_off):
        """``boot_deliver`` with the feature off: zero counts, the
        ``feature_disabled`` marker, no wake — the pending tagged row
        stays above the cursor and re-derives on the next boot with the
        feature on."""
        engine, repo, svc, room_id = stack
        manager = _manager(svc)
        delivery = RoomDeliveryService(manager, svc)
        post = asyncio.run(
            svc.append_message(
                room_id=room_id,
                author_instance_id=OWNER,
                author_name="lead",
                text_body="ping",
                tagged_members=[MEMBER_NAME],
                addressed_members=[],
            )
        )
        counts = asyncio.run(delivery.boot_deliver(engine))
        assert counts == {
            "pending_rows": 0,
            "rooms_with_pending": 0,
            "members_with_pending": 0,
            "delivered": 0,
            "deferred": 0,
            "filtered_not_targets": 0,
            "feature_disabled": True,
        }, counts
        manager.set_injection.assert_not_called()
        manager.enqueue_message.assert_not_called()
        assert _member_row(engine, room_id, MEMBER).last_delivered_seq == 0
        assert post["seq"] == 1

    def test_the_boot_pass_routes_once_on(self, stack, feature_on):
        """The differential for the boot leg: with the switch on, the
        SAME pending row delivers (counts > 0, the cursor advances)."""
        engine, repo, svc, room_id = stack
        manager = _manager(svc)
        delivery = RoomDeliveryService(manager, svc)
        asyncio.run(
            svc.append_message(
                room_id=room_id,
                author_instance_id=OWNER,
                author_name="lead",
                text_body="ping",
                tagged_members=[MEMBER_NAME],
                addressed_members=[],
            )
        )
        counts = asyncio.run(delivery.boot_deliver(engine))
        assert counts["delivered"] == 1, counts
        assert "feature_disabled" not in counts, counts
        assert _member_row(engine, room_id, MEMBER).last_delivered_seq == 1


# ── 3. the tool surface reports the switch honestly ────────────────────


class TestTheToolSurface:
    async def test_room_post_with_the_feature_off_never_appends(self, stack, feature_off):
        """The tool-level bite: ``room_post`` refuses BEFORE the append —
        the room log stays untouched (the switch is not a silent
        append-only mode for agents)."""
        engine, repo, svc, room_id = stack
        manager = _manager(svc)
        manager._room_delivery_service = RoomDeliveryService(manager, svc)
        tools = _tools(manager)
        raw = await tools["room_post"].ainvoke({"room_id": room_id, "text": "hello"})
        assert f"reason={TOKEN_FEATURE_DISABLED}" in raw, raw
        with Session(engine) as s:
            from daemon.repositories.room.models import RoomMessage
            from sqlmodel import select

            assert s.exec(select(RoomMessage)).all() == []

    async def test_room_join_with_the_feature_off_grants_nothing(self, stack, feature_off):
        """``room_join`` refuses before any resolution: no channel is
        created, no seat is granted (the roster is untouched)."""
        engine, repo, svc, room_id = stack
        from tests.helpers.room_harness import count_rows
        from daemon.repositories.room.models import ChatRoom

        rooms_before = count_rows(engine, ChatRoom)
        tools = _tools(_manager(svc))
        raw = await tools["room_join"].ainvoke({"channel": "scene-3"})
        assert f"reason={TOKEN_FEATURE_DISABLED}" in raw, raw
        assert count_rows(engine, ChatRoom) == rooms_before
        assert count_rows(engine, ChatRoomMember, room_id=room_id) == 2
