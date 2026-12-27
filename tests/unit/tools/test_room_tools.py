"""The ``room`` tool verb matrix — happy paths + typed refusals.

Agent group chat Phase 2 / P5 (2026-11-16).

Real file-backed SQLite (the F9-parity room harness), a REAL
``RoomChatService`` and a REAL ``RoomDeliveryService`` over a
MagicMock manager whose lifecycle seams (set_injection /
enqueue_message / get_queue_stats / has_live_graph_task) are
controlled per test.

Coverage map:

* ``room_create`` — happy path (room + OWNER membership row) + the
  service-absent refusal.
* ``room_post`` — happy path (the append carries the RESOLVED names +
  the durable resolution warnings), the membership gate (non-member /
  LEFT), the closed-room refusal, the purged-room not-found, the
  body-cap refusal.
* ``room_read`` — happy path (the messages + the roster + the read
  cursor advance), the non-member not-found, the purged-room
  not-found.
* ``room_task_decision`` — happy path (the decision row lands on the
  room), the non-owner refusal (tasking is parent-decided), the
  unknown-proposal refusal.
"""

from __future__ import annotations

import asyncio
import json
from typing import Iterator
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

import daemon.repositories.event.models  # noqa: F401
import daemon.repositories.instance.models  # noqa: F401
from daemon.repositories.instance.models import Instance
from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.repositories.room.models import ChatRoom, RoomMessage
from daemon.services.room_delivery import RoomDeliveryService
from daemon.tools.room import create_room_tools
from tests.helpers.room_harness import (
    join_member,
    make_room,
    make_room_engine,
    seed_instance,
)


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


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_room_engine(tmp_path, "room_tools.db")
    yield eng
    eng.dispose()


@pytest.fixture
def stack(engine):
    """A room with an owner ("lead") and a child member ("worker")."""
    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    owner = "owner-1"
    seed_instance(engine, owner, None, "idle")
    room_id = make_room(repo, tree_root=owner, owner=owner, owner_member_name="lead")
    seed_instance(engine, "child-1", owner, "idle")
    join_member(engine, room_id, "child-1", "worker")
    return engine, repo, svc, room_id, owner


def _tools(manager, instance_id: str, agent_id: str = "ari"):
    return {
        t.name: t
        for t in create_room_tools(
            manager, current_instance_id=instance_id, agent_id=agent_id
        )
    }


def _call(coro):
    return asyncio.run(coro)


# ── room_create ────────────────────────────────────────────────────────


def test_room_create_opens_a_room_and_seeds_the_owner_row(stack):
    engine, repo, svc, _room_id, _owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, "owner-1")
    raw = _call(tools["room_create"].ainvoke({"name": "scene-3", "member_name": "producer"}))
    assert raw.startswith("{"), raw
    payload = json.loads(raw)
    assert payload["room_id"]
    assert payload["your_member_name"] == "producer", payload
    # The OWNER membership row exists (D2) — one transaction.
    created = repo.get_room(payload["room_id"])
    assert created is not None
    owner_row = repo.get_member(payload["room_id"], "owner-1")
    assert owner_row is not None
    assert owner_row["role"] == "owner"
    assert owner_row["member_name"] == "producer"
    assert owner_row["last_read_seq"] == 0
    assert owner_row["last_delivered_seq"] == 0


def test_room_create_without_a_room_service_is_typed(stack):
    engine, _repo, svc, _room_id, _owner = stack
    manager = _manager(engine, svc)
    manager._room_chat_service = None
    tools = _tools(manager, "owner-1")
    raw = _call(tools["room_create"].ainvoke({"name": "x"}))
    assert raw.startswith("Error:"), raw
    assert "room-service-unavailable" in raw, raw


# ── room_post ──────────────────────────────────────────────────────────


def test_room_post_happy_path_persists_resolved_names_and_warnings(stack):
    engine, repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    raw = _call(
        tools["room_post"].ainvoke(
            {
                "room_id": room_id,
                "text": "scene 3 build done",
                "tagged": ["worker", "not-a-member"],
                "addressed_to": ["worker"],
            }
        )
    )
    payload = json.loads(raw)
    assert payload["seq"] == 1, payload
    assert payload["author"] == "lead"
    # The RESOLVED names persist (the machine-shaped routing columns).
    assert payload["tagged"] == ["worker"], payload
    assert payload["addressed_to"] == ["worker"], payload
    # The UNRESOLVED name persists as the durable warning set (A-P3-16).
    assert payload["warnings"] == [
        {"kind": "tag", "name": "not-a-member", "reason": "unresolvable"}
    ], payload
    with Session(engine) as s:
        rows = list(s.exec(select(RoomMessage)).all())
        assert len(rows) == 1
        row = rows[0]
        assert list(row.tagged_members or []) == ["worker"]
        assert list(row.addressed_members or []) == ["worker"]
        assert list(row.resolution_warnings or []) == [
            {"kind": "tag", "name": "not-a-member", "reason": "unresolvable"}
        ]


def test_room_post_refuses_a_non_member(stack):
    engine, repo, svc, room_id, _owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, "outsider-1")
    raw = _call(tools["room_post"].ainvoke({"room_id": room_id, "text": "hi"}))
    assert raw.startswith("Error:"), raw
    assert "not-a-member" in raw, raw
    with Session(engine) as s:
        assert len(list(s.exec(select(RoomMessage)).all())) == 0, (
            "no row may be written"
        )


def test_room_post_refuses_a_closed_room(stack):
    engine, repo, svc, room_id, owner = stack
    # Close the room through the room row's own state column.
    from daemon.repositories.room.models import ChatRoom

    with Session(engine) as s:
        row = s.get(ChatRoom, room_id)
        row.state = "closed"
        s.commit()
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    raw = _call(tools["room_post"].ainvoke({"room_id": room_id, "text": "hi"}))
    assert raw.startswith("Error:"), raw
    assert "room-closed" in raw, raw


def test_room_post_refuses_a_purged_room_as_not_found(stack):
    engine, repo, svc, room_id, owner = stack
    repo.purge_room(room_id, reason="test")
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    raw = _call(tools["room_post"].ainvoke({"room_id": room_id, "text": "hi"}))
    assert raw.startswith("Error:"), raw
    assert "room-not-found" in raw, raw


def test_room_post_refuses_an_oversized_body(stack):
    engine, repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    raw = _call(
        tools["room_post"].ainvoke({"room_id": room_id, "text": "x" * 4001})
    )
    assert raw.startswith("Error:"), raw
    assert "invalid-input" in raw, raw


def test_room_post_routes_through_the_delivery_service(stack):
    engine, repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    raw = _call(
        tools["room_post"].ainvoke(
            {"room_id": room_id, "text": "ping", "tagged": ["worker"]}
        )
    )
    payload = json.loads(raw)
    assert payload["tag_outcomes"], payload
    assert payload["tag_outcomes"][0]["member_name"] == "worker"


def test_room_post_without_a_delivery_service_persists_and_flags_the_gap(stack):
    """M2: an ABSENT delivery router is a TRUTHFUL signal.

    The append is the durable truth — the row is committed BEFORE the
    routing call, so the tool can never refuse the post here (that
    would negate an already-persisted row). The honest signal is
    ``routing_error: true`` PLUS the reason token naming the absent
    router, so the agent can tell "the routing never ran" from
    "there was nobody to notify" (the old shape reported
    ``routing_error: false`` for both).
    """
    engine, repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    manager._room_delivery_service = None
    tools = _tools(manager, owner)
    raw = _call(
        tools["room_post"].ainvoke(
            {"room_id": room_id, "text": "ping", "tagged": ["worker"]}
        )
    )
    payload = json.loads(raw)
    assert payload["routing_error"] is True, payload
    assert payload["routing_reason"] == "delivery-service-unavailable", payload
    # The post LANDED — the append is the durable truth (the boot
    # re-derivation recovers the undelivered tagged rows).
    with Session(engine) as s:
        rows = list(s.exec(select(RoomMessage)).all())
        assert len(rows) == 1, rows
        assert rows[0].text == "ping"


def test_room_post_with_a_delivery_service_reports_no_routing_error(stack):
    """The router-present path is UNCHANGED: no error, no reason."""
    engine, repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    raw = _call(
        tools["room_post"].ainvoke(
            {"room_id": room_id, "text": "ping", "tagged": ["worker"]}
        )
    )
    payload = json.loads(raw)
    assert payload["routing_error"] is False, payload
    assert payload["routing_reason"] == "", payload
    assert payload["tag_outcomes"], payload


# ── room_read ──────────────────────────────────────────────────────────


def test_room_read_returns_the_log_and_advances_the_read_cursor(stack):
    engine, repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    _call(tools["room_post"].ainvoke({"room_id": room_id, "text": "one"}))
    _call(tools["room_post"].ainvoke({"room_id": room_id, "text": "two"}))
    raw = _call(tools["room_read"].ainvoke({"room_id": room_id}))
    payload = json.loads(raw)
    assert [m["text"] for m in payload["messages"]] == ["one", "two"]
    assert payload["next_after_seq"] == 2
    names = {m["member_name"] for m in payload["roster"]}
    assert names == {"lead", "worker"}, names
    # The read ACK — the read cursor advanced to the last seq returned.
    member = repo.get_member(room_id, owner)
    assert member["last_read_seq"] == 2, member


def test_room_read_refuses_a_non_member(stack):
    engine, repo, svc, room_id, _owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, "outsider-1")
    raw = _call(tools["room_read"].ainvoke({"room_id": room_id}))
    assert raw.startswith("Error:"), raw
    assert "room-not-found" in raw, raw


def test_room_read_refuses_a_purged_room(stack):
    engine, repo, svc, room_id, owner = stack
    repo.purge_room(room_id, reason="test")
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    raw = _call(tools["room_read"].ainvoke({"room_id": room_id}))
    assert raw.startswith("Error:"), raw
    assert "room-not-found" in raw, raw


def test_room_read_honours_the_after_seq_cursor(stack):
    engine, repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    _call(tools["room_post"].ainvoke({"room_id": room_id, "text": "one"}))
    _call(tools["room_post"].ainvoke({"room_id": room_id, "text": "two"}))
    raw = _call(tools["room_read"].ainvoke({"room_id": room_id, "after_seq": 1}))
    payload = json.loads(raw)
    assert [m["text"] for m in payload["messages"]] == ["two"], payload


# ── the P6 backlog pins (N-9, A-P5-16, N-2) ───────────────────────────


def test_room_read_never_echoes_an_unclamped_cursor(stack):
    """N-9 — the cursor echo is CLAMPED.

    The HTTP surface clamps the same way ("an unclamped cursor is NEVER
    echoed"); the agent-tool path used to echo the CALLER's cursor when
    the window came back empty, so a caller could pass an arbitrary
    number and get it back as "where to resume". The tool now clamps
    the cursor to the room's latest seq.
    """
    engine, repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    _call(tools["room_post"].ainvoke({"room_id": room_id, "text": "one"}))
    _call(tools["room_post"].ainvoke({"room_id": room_id, "text": "two"}))
    # A cursor FAR beyond the room's latest seq (the log ends at seq 2).
    raw = _call(
        tools["room_read"].ainvoke({"room_id": room_id, "after_seq": 999_999})
    )
    payload = json.loads(raw)
    assert payload["messages"] == [], payload
    assert payload["next_after_seq"] == 2, payload
    # The CLAMPED cursor is a REAL position: resuming from it returns
    # nothing (the log is exhausted), never a phantom row.
    raw = _call(
        tools["room_read"].ainvoke(
            {"room_id": room_id, "after_seq": payload["next_after_seq"]}
        )
    )
    assert json.loads(raw)["messages"] == []


def test_room_read_reports_a_degraded_roster_separately(stack):
    """N-2 — the epilogue try is its OWN failure domain.

    The messages were already read (and the read ACK already advanced
    the cursor); a roster fault must DEGRADE the answer, never discard
    the messages. The success path and the degradation path are
    separately observable (``roster_degraded``).
    """
    engine, repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    _call(tools["room_post"].ainvoke({"room_id": room_id, "text": "one"}))

    # The SUCCESS path — the roster rides along.
    raw = _call(tools["room_read"].ainvoke({"room_id": room_id}))
    payload = json.loads(raw)
    assert payload["roster_degraded"] is False, payload
    assert payload["roster"], payload

    # The DEGRADATION path — the roster read raises.
    async def _boom(*args, **kwargs):
        raise RuntimeError("roster store is down")

    svc.list_members = _boom
    raw = _call(tools["room_read"].ainvoke({"room_id": room_id}))
    payload = json.loads(raw)
    assert payload["roster_degraded"] is True, payload
    assert payload["roster"] == [], payload
    # The MESSAGES survived — the degradation never discards them.
    assert [m["text"] for m in payload["messages"]] == ["one"], payload


def test_room_post_mints_the_routing_reason_when_the_router_raises(stack):
    """A-P5-16's follow-up — the routing EXCEPTION path carries the
    reason token (the closed M5 split vocabulary), so the agent can
    tell "the router failed" from "there was nobody to notify"."""
    engine, repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)

    async def _boom(*args, **kwargs):
        raise RuntimeError("the delivery router exploded")

    manager._room_delivery_service.route_post = _boom
    tools = _tools(manager, owner)
    raw = _call(tools["room_post"].ainvoke({"room_id": room_id, "text": "ping"}))
    payload = json.loads(raw)
    assert payload["routing_error"] is True, payload
    assert payload["routing_reason"] == "delivery-service-unavailable", payload
    # The post LANDED — the append is the durable truth.
    with Session(engine) as s:
        rows = list(s.exec(select(RoomMessage)).all())
    assert len(rows) == 1, rows


# ── room_task_decision ─────────────────────────────────────────────────


def test_room_task_decision_records_the_decision_on_the_room(stack):
    engine, repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    # A proposal row: the parent posts a message addressed to a terminal
    # member — the delivery router mints the durable proposal.
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "completed"
        s.commit()
    posted = _call(
        tools["room_post"].ainvoke(
            {"room_id": room_id, "text": "who can finish scene 4?", "tagged": ["worker"]}
        )
    )
    # PIN 7 (the bounce-shaped site, strengthened): a terminal target
    # with NO last-turn age is GONE (fail-closed on evidence) and
    # still BOUNCES — the outcome keeps the bounce spelling and the
    # author's answer carries the bounce options.
    post_payload = json.loads(posted)
    assert post_payload["tag_outcomes"][0]["outcome"] == "proposal", post_payload
    bounces = post_payload["delivery"]["bounces"]
    assert [b["member"] for b in bounces] == ["worker"], post_payload
    assert bounces[0]["options"] == ["revive", "reroute", "answer-in-room"], bounces
    proposals = [
        m for m in repo.list_messages(
            room_id, caller_instance_id=owner, after_seq=0, limit=50
        )
        if m["kind"] == "task_proposal"
    ]
    assert len(proposals) == 1, proposals
    proposal = proposals[0]

    raw = _call(
        tools["room_task_decision"].ainvoke(
            {
                "room_id": room_id,
                "proposal_seq": proposal["seq"],
                "decision": "revive",
                "note": "worker knows the scene",
            }
        )
    )
    payload = json.loads(raw)
    assert payload["recorded"] is True, payload
    assert payload["decision"] == "revive"
    assert payload["member_name"] == "worker", payload

    # The decision is ON THE ROOM (the Ruling-A loop-back).
    kinds = [
        m["kind"]
        for m in repo.list_messages(
            room_id, caller_instance_id=owner, after_seq=0, limit=50
        )
    ]
    assert "task_decision" in kinds, kinds
    decisions = [
        m
        for m in repo.list_messages(
            room_id, caller_instance_id=owner, after_seq=0, limit=50
        )
        if m["kind"] == "task_decision"
    ]
    assert decisions[0]["member"] == "worker"
    assert "revive" in decisions[0]["text"]


def test_room_task_decision_refuses_a_non_owner(stack):
    engine, repo, svc, room_id, _owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, "child-1")
    raw = _call(
        tools["room_task_decision"].ainvoke(
            {"room_id": room_id, "proposal_seq": 1, "decision": "revive"}
        )
    )
    assert raw.startswith("Error:"), raw
    assert "not-the-owner" in raw, raw


def test_room_task_decision_refuses_an_unknown_proposal(stack):
    engine, repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    raw = _call(
        tools["room_task_decision"].ainvoke(
            {"room_id": room_id, "proposal_seq": 99, "decision": "revive"}
        )
    )
    assert raw.startswith("Error:"), raw
    assert "no-such-proposal" in raw, raw


def test_room_task_decision_without_the_room_service_names_the_room_service(stack):
    """M5: each missing service names ITSELF.

    The two services are independent (a daemon can carry the room
    service and NOT the delivery/routing service), so the refusal
    token must match the component that is actually missing — and
    must NEVER name the other one.
    """
    engine, _repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    manager._room_chat_service = None
    tools = _tools(manager, owner)
    raw = _call(
        tools["room_task_decision"].ainvoke(
            {"room_id": room_id, "proposal_seq": 1, "decision": "revive"}
        )
    )
    assert raw.startswith("Error:"), raw
    assert "room-service-unavailable" in raw, raw
    assert "delivery-service-unavailable" not in raw, raw


def test_room_task_decision_without_the_delivery_service_names_the_delivery_service(
    stack,
):
    """M5: the delivery/routing service has its OWN token + message.

    The pre-fix shape refused with the ROOM service's token and text
    even when only the delivery service was missing — the agent was
    told the wrong component was gone.
    """
    engine, _repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    manager._room_delivery_service = None
    tools = _tools(manager, owner)
    raw = _call(
        tools["room_task_decision"].ainvoke(
            {"room_id": room_id, "proposal_seq": 1, "decision": "revive"}
        )
    )
    assert raw.startswith("Error:"), raw
    assert "delivery-service-unavailable" in raw, raw
    assert "room-service-unavailable" not in raw, raw


# ── P5 review re-gate pins (2026-11-16) ───────────────────────────────


def test_room_task_decision_duplicate_is_typed_and_never_leaks(stack):
    """A second decision for the SAME proposal rides the dedup-UNIQUE
    backstop: the repository raises RoomError with the IntegrityError
    EMBEDDED, and the tool must answer with a static typed envelope —
    the constraint name / DETAIL / driver text never reach the payload
    (the PB-F1 leak class, room.py's own house rule)."""
    engine, repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    # Mint the proposal (a tagged post to a terminal child).
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "completed"
        s.commit()
    _call(
        tools["room_post"].ainvoke(
            {"room_id": room_id, "text": "who can finish scene 4?", "tagged": ["worker"]}
        )
    )
    proposals = [
        m for m in repo.list_messages(
            room_id, caller_instance_id=owner, after_seq=0, limit=50
        )
        if m["kind"] == "task_proposal"
    ]
    proposal = proposals[0]
    first = _call(
        tools["room_task_decision"].ainvoke(
            {
                "room_id": room_id,
                "proposal_seq": proposal["seq"],
                "decision": "revive",
            }
        )
    )
    assert first.startswith("{"), first
    # The SECOND decision for the same proposal — the dedup refusal.
    raw = _call(
        tools["room_task_decision"].ainvoke(
            {
                "room_id": room_id,
                "proposal_seq": proposal["seq"],
                "decision": "revive",
            }
        )
    )
    assert raw.startswith("Error:"), raw
    assert "duplicate-decision" in raw, raw
    assert "already recorded" in raw, raw
    # THE NO-LEAK ASSERTION: neither the constraint identity, nor the
    # driver text, nor the repository wrapper text may appear.
    for fragment in (
        "UNIQUE constraint failed",   # SQLite driver message
        "duplicate key",              # PG driver message
        "DETAIL:",                    # PG detail line
        "source_message_id",          # the constraint's columns
        "uq_room_messages",           # the constraint name
        "IntegrityError",             # the wrapped driver exception
        "append integrity failure",   # the repository wrapper text
    ):
        assert fragment not in raw, (fragment, raw)
    # The refusal persisted NOTHING — exactly one decision on the log.
    decisions = [
        m for m in repo.list_messages(
            room_id, caller_instance_id=owner, after_seq=0, limit=50
        )
        if m["kind"] == "task_decision"
    ]
    assert len(decisions) == 1, decisions


def test_room_task_decision_on_a_closed_room_is_room_closed_not_duplicate(stack):
    """(A-P6-35 j) A decision on a CLOSED room is a NAMED condition —
    ``room-closed`` — never ``duplicate-decision``.

    ``room_close`` (A-P6-30) made the closed state REACHABLE, so a
    decision recorded after the close rides the repository's
    ``RoomClosedError`` — a SUBCLASS of ``RoomError``. Without its own
    branch the generic ``RoomError`` handler answered
    ``duplicate-decision`` with "already recorded", which is FALSE
    here: the proposal was never decided, the ROOM is closed. The
    EXISTING ``room-closed`` token is minted (NO new token, no
    vocabulary growth) and the message states the real reason."""
    engine, repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    # Mint the proposal (a tagged post to a terminal child).
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "completed"
        s.commit()
    _call(
        tools["room_post"].ainvoke(
            {"room_id": room_id, "text": "who can finish scene 4?", "tagged": ["worker"]}
        )
    )
    proposals = [
        m
        for m in repo.list_messages(
            room_id, caller_instance_id=owner, after_seq=0, limit=50
        )
        if m["kind"] == "task_proposal"
    ]
    proposal = proposals[0]
    # CLOSE the room (the owner's own verb) — the state is now live.
    closed_raw = _call(tools["room_close"].ainvoke({"room_id": room_id}))
    assert closed_raw.startswith("{"), closed_raw
    # The decision on the CLOSED room: room-closed, never duplicate.
    raw = _call(
        tools["room_task_decision"].ainvoke(
            {
                "room_id": room_id,
                "proposal_seq": proposal["seq"],
                "decision": "revive",
            }
        )
    )
    assert raw.startswith("Error:"), raw
    assert "room-closed" in raw, raw
    assert "duplicate-decision" not in raw, raw
    assert "already recorded" not in raw, raw


def test_room_create_refuses_when_the_tree_room_cap_is_reached(stack):
    """The 9th ACTIVE room in one tree is refused — typed at the tool
    (``room-cap``), repository-enforced (A-P5-14). The tool-created
    rooms all land in the mocked tree ``tree-1``."""
    engine, repo, svc, _room_id, owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    for i in range(8):
        raw = _call(
            tools["room_create"].ainvoke({"name": f"scene-{i}", "member_name": "producer"})
        )
        assert raw.startswith("{"), (i, raw)
    # The 9th — the cap refusal.
    raw = _call(
        tools["room_create"].ainvoke({"name": "scene-8", "member_name": "producer"})
    )
    assert raw.startswith("Error:"), raw
    assert "room-cap" in raw, raw
    assert "ROOM_MAX_ACTIVE_ROOMS_PER_TREE=8" in raw, raw
    assert "close a room" in raw, raw
    # Nothing was inserted by the refusal — still 8 rooms in the tree.
    with Session(engine) as s:
        held = len(
            s.exec(
                select(ChatRoom).where(ChatRoom.tree_root_id == "tree-1")
            ).all()
        )
    assert held == 8, held


def test_room_create_refuses_a_name_outside_the_bound(stack):
    """A-P5-17 — the room NAME is BOUNDED at creation, with a TYPED
    refusal (``invalid-room-name``), fail-closed BEFORE any DB touch.

    The bound exists because the name rides the agent-facing
    joined-room block on EVERY turn: an unbounded name crowded the
    block until the ROSTER, then the guidelines, silently vanished (the
    B-1 defect). The bound is 64 chars over a conservative charset
    (the design's room-name idiom, 'scene-3 build').

    The refusal is TYPED — a schema-only constraint would surface a
    generic validation string, so the TOOL BODY owns the check.
    """
    engine, repo, svc, _room_id, owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)

    def _held() -> int:
        with Session(engine) as s:
            return len(
                s.exec(
                    select(ChatRoom).where(ChatRoom.tree_root_id == "tree-1")
                ).all()
            )

    before = _held()
    # The BOUNDARY: 64 legal chars are ACCEPTED, 65 are REFUSED.
    legal = "a" * 64
    raw = _call(
        tools["room_create"].ainvoke({"name": legal, "member_name": "producer"})
    )
    assert raw.startswith("{"), raw
    # 65 chars — one over the bound.
    raw = _call(
        tools["room_create"].ainvoke({"name": "a" * 65, "member_name": "producer"})
    )
    assert raw.startswith("Error:"), raw
    assert "invalid-room-name" in raw, raw
    assert "64" in raw, raw
    # The CHARSET — the escapable class (``&``/``<``/``>``) and the
    # structural noise are refused outright.
    for bad in ("&" * 8, "room <gov>", " room", "-leading", "room\nline", ""):
        raw = _call(
            tools["room_create"].ainvoke({"name": bad, "member_name": "producer"})
        )
        assert raw.startswith("Error:"), (bad, raw)
        assert "invalid-room-name" in raw, (bad, raw)
    # Fail-closed: NOTHING was persisted by the refusals — only the one
    # accepted room (the legal 64-char name) landed.
    after = _held()
    assert after == before + 1, (before, after)


# ── reserved room name (deliverable C) ──────────────────────────────────
import pytest as _pytest


@_pytest.mark.asyncio
async def test_room_create_reserved_name_refusal():
    from daemon.tools.room import create_room_tools

    manager = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
    manager._room_chat_service = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
    manager._room_delivery_service = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
    tools = {t.name: t for t in create_room_tools(manager, current_instance_id="iid-1", agent_id="ari")}
    raw = await tools["room_create"].ainvoke({"name": "ari-room"})
    assert raw.startswith("Error:")
    assert "reserved-room-name" in raw


# ── deliverable C: room_read(tag=) + _member_dict + post tag expansion ──
import json as _json


async def test_room_read_tag_does_not_advance_cursor():
    from unittest.mock import AsyncMock, MagicMock
    manager, svc = None, None
    # build stub manager
    manager = MagicMock()
    room_service = MagicMock()
    for name in ("get_member", "list_members", "append_message", "read_messages",
                 "unread_count", "create_room", "close_room", "advance_read_cursor",
                 "list_member_rooms", "get_room"):
        setattr(room_service, name, AsyncMock())
    manager._room_chat_service = room_service
    manager._room_delivery_service = MagicMock()
    manager._instance_repository = MagicMock()
    room_service.get_room = AsyncMock(return_value={"room_id": "r-1", "state": "active"})
    room_service.get_member = AsyncMock(return_value={"member_name": "w", "state": "active"})
    room_service.read_messages = AsyncMock(return_value=[{"seq": 1, "author_instance_id": "o", "author_name": "lead", "text": "hi", "kind": "message", "created_at": "t"}])
    room_service.advance_read_cursor = AsyncMock()
    tools = _tools(manager, instance_id="iid-1")
    await tools["room_read"].ainvoke({"room_id": "r-1", "tag": "backend"})
    room_service.advance_read_cursor.assert_not_awaited()


async def test_room_read_unfiltered_advances_cursor():
    from unittest.mock import AsyncMock, MagicMock
    manager = MagicMock()
    room_service = MagicMock()
    for name in ("get_member", "list_members", "append_message", "read_messages",
                 "unread_count", "create_room", "close_room", "advance_read_cursor",
                 "list_member_rooms", "get_room"):
        setattr(room_service, name, AsyncMock())
    manager._room_chat_service = room_service
    manager._room_delivery_service = MagicMock()
    manager._instance_repository = MagicMock()
    room_service.get_room = AsyncMock(return_value={"room_id": "r-1", "state": "active"})
    room_service.get_member = AsyncMock(return_value={"member_name": "w", "state": "active"})
    room_service.read_messages = AsyncMock(return_value=[{"seq": 1, "author_instance_id": "o", "author_name": "lead", "text": "hi", "kind": "message", "created_at": "t"}])
    room_service.advance_read_cursor = AsyncMock()
    tools = _tools(manager, instance_id="iid-1")
    await tools["room_read"].ainvoke({"room_id": "r-1"})
    room_service.advance_read_cursor.assert_awaited()


async def test_member_dict_working_tags_shape():
    from daemon.tools.room import _member_dict
    assert _member_dict({"member_name": "x", "role": "child", "state": "active", "agent_id": "ari", "working_tags": ["t"]})["working_tags"] == ["t"]
    out = _member_dict({"member_name": "x", "role": "child", "state": "active", "agent_id": "ari"})
    assert "working_tags" not in out


async def test_room_read_tag_feature_disabled_refusal():
    from unittest.mock import AsyncMock, MagicMock
    import os
    os.environ["ENSEMBLE_ROOM_WORKING_TAGS_ENABLED"] = "0"
    try:
        manager = MagicMock()
        room_service = MagicMock()
        for name in ("get_member", "list_members", "append_message", "read_messages",
                     "unread_count", "create_room", "close_room", "advance_read_cursor",
                     "list_member_rooms", "get_room"):
            setattr(room_service, name, AsyncMock())
        manager._room_chat_service = room_service
        manager._room_delivery_service = MagicMock()
        manager._instance_repository = MagicMock()
        room_service.get_room = AsyncMock(return_value={"room_id": "r-1", "state": "active"})
        room_service.get_member = AsyncMock(return_value={"member_name": "w", "state": "active"})
        tools = _tools(manager, instance_id="iid-1")
        raw = await tools["room_read"].ainvoke({"room_id": "r-1", "tag": "backend"})
        assert raw.startswith("Error:")
        assert "feature-disabled" in raw
    finally:
        os.environ.pop("ENSEMBLE_ROOM_WORKING_TAGS_ENABLED", None)


# ── B4: real room_post tag expansion integration ──────────────────────
import asyncio as _aio


async def test_room_post_tag_expands_to_tagged_members(stack):
    engine, repo, svc, room_id, owner = stack
    from daemon.repositories.instance.models import Instance
    from sqlmodel import Session as _S
    with _S(engine) as s:
        inst = s.get(Instance, "child-1")
        if inst is not None:
            inst.instance_metadata = {"working_tags": ["x"]}
            s.add(inst); s.commit()
    manager = _make_manager_with_real_svc(engine, svc)
    tools = _tools(manager, instance_id="owner-1")
    await tools["room_post"].ainvoke({"room_id": room_id, "text": "hi", "tagged": ["tag:x"]})
    rows = repo.list_messages(room_id=room_id, caller_instance_id="owner-1")
    last = rows[-1]
    assert last.get("tags") == ["x"]
    assert "worker" in last.get("tagged_members", [])


async def test_room_post_author_only_tag_persists_no_warnings(tmp_path):
    # build a single-member room where only the author carries the tag
    from tests.helpers.room_harness import make_room_engine, seed_instance, make_room, join_member
    engine = make_room_engine(tmp_path, "authoronly.db")
    repo = __import__("daemon.repositories.room.repository", fromlist=["RoomRepository"]).RoomRepository(engine)
    svc = __import__("daemon.repositories.room.service", fromlist=["RoomChatService"]).RoomChatService(engine)
    owner = "owner-1"
    seed_instance(engine, owner, None)
    room_id = make_room(repo, tree_root=owner, owner=owner, owner_member_name="lead")
    from daemon.repositories.instance.models import Instance
    from sqlmodel import Session as _S
    with _S(engine) as s:
        inst = s.get(Instance, owner)
        if inst is not None:
            inst.instance_metadata = {"working_tags": ["solo"]}
            s.add(inst); s.commit()
    manager = _make_manager_with_real_svc(engine, svc)
    tools = _tools(manager, instance_id=owner)
    raw = await tools["room_post"].ainvoke({"room_id": room_id, "text": "hi", "tagged": ["tag:solo"]})
    assert not raw.startswith("Error:")
    rows = repo.list_messages(room_id=room_id, caller_instance_id=owner)
    last = rows[-1]
    assert last.get("tags") == ["solo"]
    assert last.get("tagged_members") == []
    # no warnings
    assert not last.get("resolution_warnings")


async def test_room_post_addressed_tag_expands(tmp_path):
    from tests.helpers.room_harness import make_room_engine, seed_instance, make_room, join_member
    engine = make_room_engine(tmp_path, "addr.db")
    repo = __import__("daemon.repositories.room.repository", fromlist=["RoomRepository"]).RoomRepository(engine)
    svc = __import__("daemon.repositories.room.service", fromlist=["RoomChatService"]).RoomChatService(engine)
    owner = "owner-1"
    seed_instance(engine, owner, None)
    room_id = make_room(repo, tree_root=owner, owner=owner, owner_member_name="lead")
    seed_instance(engine, "child-1", owner)
    join_member(engine, room_id, "child-1", "worker")
    from daemon.repositories.instance.models import Instance
    from sqlmodel import Session as _S
    with _S(engine) as s:
        inst = s.get(Instance, "child-1")
        if inst is not None:
            inst.instance_metadata = {"working_tags": ["x"]}
            s.add(inst); s.commit()
    manager = _make_manager_with_real_svc(engine, svc)
    tools = _tools(manager, instance_id=owner)
    await tools["room_post"].ainvoke({"room_id": room_id, "text": "hi", "addressed_to": ["tag:x"]})
    rows = repo.list_messages(room_id=room_id, caller_instance_id=owner)
    last = rows[-1]
    assert last.get("tags") == ["x"]
    assert "worker" in last.get("addressed_members", [])


async def test_room_post_mixed_tag_and_name_union(tmp_path):
    from tests.helpers.room_harness import make_room_engine, seed_instance, make_room, join_member
    engine = make_room_engine(tmp_path, "mixed.db")
    repo = __import__("daemon.repositories.room.repository", fromlist=["RoomRepository"]).RoomRepository(engine)
    svc = __import__("daemon.repositories.room.service", fromlist=["RoomChatService"]).RoomChatService(engine)
    owner = "owner-1"
    seed_instance(engine, owner, None)
    room_id = make_room(repo, tree_root=owner, owner=owner, owner_member_name="lead")
    seed_instance(engine, "child-1", owner)
    join_member(engine, room_id, "child-1", "worker")
    from daemon.repositories.instance.models import Instance
    from sqlmodel import Session as _S
    with _S(engine) as s:
        inst = s.get(Instance, "child-1")
        if inst is not None:
            inst.instance_metadata = {"working_tags": ["x"]}
            s.add(inst); s.commit()
    manager = _make_manager_with_real_svc(engine, svc)
    tools = _tools(manager, instance_id=owner)
    await tools["room_post"].ainvoke({"room_id": room_id, "text": "hi", "tagged": ["tag:x", "worker"]})
    rows = repo.list_messages(room_id=room_id, caller_instance_id=owner)
    last = rows[-1]
    assert last.get("tags") == ["x"]
    tagged = last.get("tagged_members", [])
    # no duplication
    assert tagged.count("worker") == 1


def _make_manager_with_real_svc(engine, svc):
    from unittest.mock import MagicMock
    from daemon.services.room_delivery import RoomDeliveryService
    manager = MagicMock()
    manager._room_chat_service = svc
    manager._room_delivery_service = RoomDeliveryService(manager, svc)
    manager._instance_repository = MagicMock()
    manager._instance_repository.get_tree_root_id = MagicMock(return_value="tree-1")
    return manager


# ── B4 extra: author exclusion, unknown-tag warning, names+tokens persist, no double-deliver ──
async def test_room_post_author_excluded_tagged_and_addressed(tmp_path):
    from tests.helpers.room_harness import make_room_engine, seed_instance, make_room, join_member
    engine = make_room_engine(tmp_path, "authex.db")
    repo = __import__("daemon.repositories.room.repository", fromlist=["RoomRepository"]).RoomRepository(engine)
    svc = __import__("daemon.repositories.room.service", fromlist=["RoomChatService"]).RoomChatService(engine)
    owner = "owner-1"
    seed_instance(engine, owner, None)
    room_id = make_room(repo, tree_root=owner, owner=owner, owner_member_name="lead")
    from daemon.repositories.instance.models import Instance
    from sqlmodel import Session as _S
    with _S(engine) as s:
        inst = s.get(Instance, owner)
        if inst is not None:
            inst.instance_metadata = {"working_tags": ["x"]}
            s.add(inst); s.commit()
    manager = _make_manager_with_real_svc(engine, svc)
    tools = _tools(manager, instance_id=owner)
    # author carries tag x; no other carrier -> empty tagged_members, no warning (author-only)
    await tools["room_post"].ainvoke({"room_id": room_id, "text": "hi", "tagged": ["tag:x"]})
    rows = repo.list_messages(room_id=room_id, caller_instance_id=owner)
    last = rows[-1]
    assert last.get("tagged_members") == []
    assert last.get("tags") == ["x"]


async def test_room_post_unknown_tag_warning_full_token(tmp_path):
    from tests.helpers.room_harness import make_room_engine, seed_instance, make_room
    engine = make_room_engine(tmp_path, "unk.db")
    repo = __import__("daemon.repositories.room.repository", fromlist=["RoomRepository"]).RoomRepository(engine)
    svc = __import__("daemon.repositories.room.service", fromlist=["RoomChatService"]).RoomChatService(engine)
    owner = "owner-1"
    seed_instance(engine, owner, None)
    room_id = make_room(repo, tree_root=owner, owner=owner, owner_member_name="lead")
    manager = _make_manager_with_real_svc(engine, svc)
    tools = _tools(manager, instance_id=owner)
    raw = await tools["room_post"].ainvoke({"room_id": room_id, "text": "hi", "tagged": ["tag:ghost"]})
    assert not raw.startswith("Error:")
    rows = repo.list_messages(room_id=room_id, caller_instance_id=owner)
    last = rows[-1]
    warnings = last.get("resolution_warnings") or []
    assert any(w.get("name") == "tag:ghost" for w in warnings)


async def test_room_post_names_and_tokens_persist_one_row(tmp_path):
    from tests.helpers.room_harness import make_room_engine, seed_instance, make_room, join_member
    engine = make_room_engine(tmp_path, "persist.db")
    repo = __import__("daemon.repositories.room.repository", fromlist=["RoomRepository"]).RoomRepository(engine)
    svc = __import__("daemon.repositories.room.service", fromlist=["RoomChatService"]).RoomChatService(engine)
    owner = "owner-1"
    seed_instance(engine, owner, None)
    room_id = make_room(repo, tree_root=owner, owner=owner, owner_member_name="lead")
    seed_instance(engine, "child-1", owner)
    join_member(engine, room_id, "child-1", "worker")
    from daemon.repositories.instance.models import Instance
    from sqlmodel import Session as _S
    with _S(engine) as s:
        inst = s.get(Instance, "child-1")
        if inst is not None:
            inst.instance_metadata = {"working_tags": ["x"]}
            s.add(inst); s.commit()
    manager = _make_manager_with_real_svc(engine, svc)
    tools = _tools(manager, instance_id=owner)
    await tools["room_post"].ainvoke({"room_id": room_id, "text": "hi", "tagged": ["tag:x", "worker"]})
    rows = repo.list_messages(room_id=room_id, caller_instance_id=owner)
    last = rows[-1]
    assert last.get("tags") == ["x"]
    assert "worker" in (last.get("tagged_members") or [])
    # no double-deliver
    assert (last.get("tagged_members") or []).count("worker") == 1


async def test_room_post_name_and_tag_same_member_no_double(tmp_path):
    from tests.helpers.room_harness import make_room_engine, seed_instance, make_room, join_member
    engine = make_room_engine(tmp_path, "nodedup.db")
    repo = __import__("daemon.repositories.room.repository", fromlist=["RoomRepository"]).RoomRepository(engine)
    svc = __import__("daemon.repositories.room.service", fromlist=["RoomChatService"]).RoomChatService(engine)
    owner = "owner-1"
    seed_instance(engine, owner, None)
    room_id = make_room(repo, tree_root=owner, owner=owner, owner_member_name="lead")
    seed_instance(engine, "child-1", owner)
    join_member(engine, room_id, "child-1", "worker")
    from daemon.repositories.instance.models import Instance
    from sqlmodel import Session as _S
    with _S(engine) as s:
        inst = s.get(Instance, "child-1")
        if inst is not None:
            inst.instance_metadata = {"working_tags": ["x"]}
            s.add(inst); s.commit()
    manager = _make_manager_with_real_svc(engine, svc)
    tools = _tools(manager, instance_id=owner)
    await tools["room_post"].ainvoke({"room_id": room_id, "text": "hi", "tagged": ["tag:x", "worker"]})
    rows = repo.list_messages(room_id=room_id, caller_instance_id=owner)
    last = rows[-1]
    assert (last.get("tagged_members") or []).count("worker") == 1


# ── ari-room-rebuild M3: the roster bound (D-ARR-5's consequence) and the
#    silent default channel's addressing truth (D-ARR-13) ─────────────────


def _seat_with_joined_at(engine, room_id, iid, name, joined_at):
    """A membership row with an EXPLICIT joined_at (the bound's sort key)."""
    from datetime import datetime

    from daemon.repositories.room.models import ChatRoomMember

    with Session(engine) as s:
        s.add(
            ChatRoomMember(
                room_id=room_id,
                instance_id=iid,
                member_name=name,
                agent_id="ari",
                role="child",
                joined_at=joined_at,
                last_read_seq=0,
                last_delivered_seq=0,
                state="active",
            )
        )
        s.commit()
    assert datetime.fromisoformat(joined_at).tzinfo is not None  # sanity


def _default_channel_stack(tmp_path, *, seats: int):
    """The DEFAULT channel (sentinel-owned) + ``seats`` live Ari seats
    with ascending joined_at stamps (seat-000 the oldest)."""
    from daemon.repositories.room.models import (
        SYSTEM_ROOM_KIND_ARI,
        SYSTEM_ROOM_TREE_SCOPE_ID,
    )

    engine = make_room_engine(tmp_path, "room_read_bound.db")
    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    room_id = repo.create_room(
        name="ari-room",
        tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_member_name="system",
        owner_agent_id="ari",
        system_kind=SYSTEM_ROOM_KIND_ARI,
    )["room"]["room_id"]
    # The sentinel's seeded OWNER row gets an OLD stamp (the seed is
    # born "now" by the repository; here it must be the row the bound
    # drops, so the expectation below is about the seats alone).
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE chatroom_members SET joined_at='2026-01-01T00:00:00+00:00' "
                "WHERE room_id=:r"
            ),
            {"r": room_id},
        )
    for n in range(seats):
        iid = f"seat-{n:03d}"
        seed_instance(engine, iid, None, "idle")
        # strictly ascending stamps (November has 30 days): seat-000 the
        # oldest, seat-{seats-1} the newest.
        _seat_with_joined_at(
            engine, room_id, iid, f"seat-{n:03d}",
            f"2026-11-{1 + n:02d}T08:00:00+00:00",
        )
    return engine, repo, svc, room_id


def test_room_read_roster_is_bounded_to_the_most_recent_rows(tmp_path):
    """Kills **M14**: the default channel's roster is UNBOUNDED, so the
    render carries at most 25 rows — the MOST RECENT by ``joined_at``
    (newest first) — plus ``roster_truncated`` / ``roster_total`` so
    the truncation is OBSERVABLE, never a silent loss. The read-ack,
    the cursor echo and the member shape are unchanged."""
    from daemon.tools.room import ROOM_READ_ROSTER_MAX_ROWS

    engine, repo, svc, room_id = _default_channel_stack(tmp_path, seats=30)
    manager = _manager(engine, svc)
    tools = _tools(manager, "seat-029")
    _call(tools["room_post"].ainvoke({"room_id": room_id, "text": "one"}))
    raw = _call(tools["room_read"].ainvoke({"room_id": room_id}))
    payload = json.loads(raw)
    assert ROOM_READ_ROSTER_MAX_ROWS == 25
    assert payload["roster_truncated"] is True, payload["roster_truncated"]
    # 30 seats + the sentinel seed
    assert payload["roster_total"] == 31, payload["roster_total"]
    assert len(payload["roster"]) == 25, len(payload["roster"])
    names = [m["member_name"] for m in payload["roster"]]
    # the 25 NEWEST by joined_at (seat-005 .. seat-029), newest first;
    # the five oldest seats (seat-000 .. seat-004) and the sentinel
    # seed are the six rows the bound drops.
    assert names == [f"seat-{n:03d}" for n in range(29, 4, -1)], names
    assert "system" not in names
    # the member shape and the read-ack are unchanged (``working_tags``
    # rides the shape when the working-tags feature is on — the
    # pre-existing ``_member_dict`` contract, untouched by the bound).
    assert set(payload["roster"][0]) == {
        "member_name", "role", "state", "agent_id", "working_tags",
    }
    assert payload["roster_degraded"] is False
    assert payload["next_after_seq"] == 1
    assert repo.get_member(room_id, "seat-029")["last_read_seq"] == 1
    engine.dispose()


def test_room_read_roster_bound_is_invisible_in_a_topic_room(stack):
    """A topic room's ACTIVE roster is capped at 16 — the bound never
    bites: the roster is returned UNCHANGED (same rows, same order) with
    ``roster_truncated`` False and the true total."""
    from daemon.repositories.room.membership import ROOM_MAX_MEMBERS

    engine, repo, svc, room_id, owner = stack
    assert ROOM_MAX_MEMBERS < 25
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    payload = json.loads(_call(tools["room_read"].ainvoke({"room_id": room_id})))
    assert payload["roster_truncated"] is False
    assert payload["roster_total"] == 2
    # the repository's OWN joined_at order, untouched by the bound (the
    # harness seeds the worker's stamp OLDER than the owner's "now").
    assert [m["member_name"] for m in payload["roster"]] == ["worker", "lead"]


def test_room_read_degraded_roster_reports_no_total(stack):
    """The degradation path reports NO total (``None``) — a count of 0
    would be a lie about the room; ``roster_degraded`` carries the
    truth and the bound is not applied to an empty roster."""
    engine, repo, svc, room_id, owner = stack

    async def _boom(*args, **kwargs):
        raise RuntimeError("roster store is down")

    svc.list_members = _boom
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    payload = json.loads(_call(tools["room_read"].ainvoke({"room_id": room_id})))
    assert payload["roster_degraded"] is True
    assert payload["roster_total"] is None, payload
    assert payload["roster_truncated"] is False


def test_room_post_addressed_in_the_default_channel_is_reported_held(tmp_path):
    """D-ARR-13: an ``addressed_to`` target in the DEFAULT channel is
    HELD — the route entry's warning tells the author the truth (held
    for a manual read; the channel is SILENT; an ``@tag`` is what
    interrupts). The summary's SHAPE is unchanged (the same keys), and
    the silence does NOT extend to an explicit @tag in that channel:
    the same post tagged reaches the seat through the ordinary lane."""
    from daemon.repositories.room.models import (
        SYSTEM_ROOM_KIND_ARI,
        SYSTEM_ROOM_TREE_SCOPE_ID,
    )
    from daemon.services.room_feature import is_default_channel

    engine = make_room_engine(tmp_path, "room_silent_channel.db")
    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    room_id = repo.create_room(
        name="ari-room",
        tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_member_name="system",
        owner_agent_id="ari",
        system_kind=SYSTEM_ROOM_KIND_ARI,
    )["room"]["room_id"]
    seed_instance(engine, "author-1", None, "idle")
    seed_instance(engine, "target-1", None, "idle")
    join_member(engine, room_id, "author-1", "author")
    join_member(engine, room_id, "target-1", "target")
    assert is_default_channel(repo.get_room(room_id)) is True
    manager = _manager(engine, svc)
    manager.has_live_graph_task = MagicMock(return_value=False)
    tools = _tools(manager, "author-1")

    # ── the HELD route ──────────────────────────────────────────────
    payload = json.loads(_call(tools["room_post"].ainvoke(
        {"room_id": room_id, "text": "for you", "addressed_to": ["target"]}
    )))
    assert payload["addressed_to"] == ["target"], payload
    assert set(payload["delivery"]) == {"interrupts", "routes", "bounces"}, payload
    assert payload["delivery"]["interrupts"] == []
    route = payload["delivery"]["routes"][0]
    assert set(route) == {
        "member", "outcome", "liveness", "last_turn_at", "age_seconds", "warning",
    }, route
    assert route["member"] == "target" and route["outcome"] == "routed", route
    assert "HELD" in route["warning"] and "SILENT" in route["warning"], route
    assert "room_read" in route["warning"] and "@tag" in route["warning"], route
    # a to: never woke anybody (the lane map's own rule, unchanged)
    manager.enqueue_message.assert_not_called()
    manager.set_injection.assert_not_called()

    # ── the @tag lane is the ONE exception (contract §6) ───────────
    tagged = json.loads(_call(tools["room_post"].ainvoke(
        {"room_id": room_id, "text": "now please", "tagged": ["target"]}
    )))
    assert [i["outcome"] for i in tagged["delivery"]["interrupts"]] == ["enqueued"], tagged
    assert [c.args[0] for c in manager.enqueue_message.await_args_list] == ["target-1"]
    engine.dispose()


def test_room_post_addressed_in_a_topic_room_keeps_the_plain_warning(stack):
    """The differential: in a TOPIC room a route to a LIVE seat carries
    NO warning (nothing to warn about) — the held-in-silence text is
    the default channel's alone."""
    engine, repo, svc, room_id, owner = stack
    manager = _manager(engine, svc)
    tools = _tools(manager, owner)
    payload = json.loads(_call(tools["room_post"].ainvoke(
        {"room_id": room_id, "text": "for you", "addressed_to": ["worker"]}
    )))
    route = payload["delivery"]["routes"][0]
    assert route["outcome"] == "routed", route
    assert route["warning"] == "", route
