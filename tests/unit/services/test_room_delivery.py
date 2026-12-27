"""P3 delivery router behavior pins.

Real file-backed SQLite (F9-parity harness), real RoomChatService +
RoomDeliveryService wired over a MagicMock manager whose lifecycle
seams (get_queue_stats/set_injection/enqueue_message/
has_live_graph_task) are controlled per test.

Coverage map: tagged lane-map outcomes (injected / enqueued /
parked_paused / proposal / deferred_cursor) × addressing outcomes
(tag_dominates / parent_notice / digest_only / deferred_cursor) × boot
pins (mint-only at boot, counts dict, cursor untouched on mint fail).
"""

from __future__ import annotations

import asyncio
from typing import Iterator
from unittest.mock import AsyncMock, MagicMock

import pytest
import sqlmodel
from sqlalchemy.engine import Engine
from sqlmodel import Session

import daemon.repositories.event.models  # noqa: F401
import daemon.repositories.instance.models  # noqa: F401
from daemon.repositories.instance.models import Instance
from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.repositories.room.models import RoomMessage
from daemon.services.room_delivery import RoomDeliveryService
from tests.helpers.room_harness import join_member, make_room, make_room_engine


def _seed_instance(eng: Engine, iid: str, parent: str | None = None, status: str = "idle") -> None:
    with Session(eng) as s:
        s.add(Instance(instance_id=iid, agent_id="ari", agent_dir="/agents/ari",
                       parent_id=parent, status=status))
        s.commit()


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_room_engine(tmp_path, "room_delivery.db")
    yield eng
    eng.dispose()


@pytest.fixture
def stack(engine):
    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    caller = "owner-1"
    _seed_instance(engine, caller, None, "idle")
    room_id = make_room(repo, tree_root=caller, owner=caller, owner_member_name="lead")
    # add a child member
    _seed_instance(engine, "child-1", caller, "idle")
    join_member(engine, room_id, "child-1", "worker")
    return engine, repo, svc, room_id, caller


def _make_manager(engine, svc, *, queue_stats=None,
                  live_graph=True, inject_ok=True, enqueue_ok=True):
    queue_stats = queue_stats or {}
    manager = MagicMock()
    manager.has_live_graph_task = MagicMock(return_value=live_graph)

    async def fake_enqueue(iid, msg, **kw):
        if not enqueue_ok:
            raise RuntimeError("enqueue boom")
        return MagicMock(queued=True, message_id="m-1")
    manager.enqueue_message = AsyncMock(side_effect=fake_enqueue)
    manager.set_injection = MagicMock()
    if not inject_ok:
        manager.set_injection.side_effect = RuntimeError("inject boom")
    manager.get_queue_stats = AsyncMock(
        side_effect=lambda iid: queue_stats.get(iid, {"pending_count": 0, "processing_count": 0})
    )
    return manager


def test_lane_map_totality_pin():
    # The router uses the shared sets; re-assert the partition here.
    from daemon.repositories.room.models import (
        TERMINAL_INSTANCE_STATUSES_FOR_ROOMS,
        NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS,
    )
    from daemon.repositories.instance.models import InstanceStatus
    enum_values = {s.value for s in InstanceStatus}
    assert TERMINAL_INSTANCE_STATUSES_FOR_ROOMS | NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS == (
        enum_values
    )
    assert TERMINAL_INSTANCE_STATUSES_FOR_ROOMS.isdisjoint(NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS)


def test_addressed_to_terminal_does_not_revive_member(stack):
    engine, repo, svc, room_id, caller = stack
    # child terminal
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "completed"
        s.commit()

    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)

    # post a tagged message from owner to worker
    async def run():
        post = await svc.append_message(
            room_id=room_id, author_instance_id=caller, author_name="lead",
            text_body="hello", tagged_members=["worker"], addressed_members=[],
        )
        return await delivery.route_post(
            room_id=room_id, post=post,
        )
    res = asyncio.run(run())
    # member must NOT be revived
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        assert inst.status == "completed", "member must never be auto-revived"
    # a proposal outcome should be present
    outcomes = [o["outcome"] for o in res["tag_outcomes"]]
    assert "proposal" in outcomes


def test_addressed_to_running_no_injection(stack):
    engine, repo, svc, room_id, caller = stack
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)
    async def run():
        post = await svc.append_message(
            room_id=room_id, author_instance_id=caller, author_name="lead",
            text_body="hi", tagged_members=[], addressed_members=["worker"],
        )
        return await delivery.route_post(
            room_id=room_id, post=post,
        )
    res = asyncio.run(run())
    # addressed to running → the ROUTE outcome, NO set_injection call for
    # the member. (The outcome spelling moved from "digest_only" to the
    # vocabulary's ROUTE token — the 2026-12-21 truthfulness ruling.)
    member_calls = [c for c in manager.set_injection.call_args_list
                    if c.args and c.args[0] == "child-1"]
    assert member_calls == [], "addressing alone must never inject"
    addr_outcomes = [o["outcome"] for o in res["addressed_outcomes"]]
    assert "routed" in addr_outcomes


def test_co_presence_tag_dominates(stack):
    engine, repo, svc, room_id, caller = stack
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "completed"
        s.commit()
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)
    async def run():
        post = await svc.append_message(
            room_id=room_id, author_instance_id=caller, author_name="lead",
            text_body="hi", tagged_members=["worker"], addressed_members=["worker"],
        )
        return await delivery.route_post(
            room_id=room_id, post=post,
        )
    res = asyncio.run(run())
    addr_outcomes = [o["outcome"] for o in res["addressed_outcomes"]]
    assert "tag_dominates" in addr_outcomes


def test_cross_room_addressed_fails_closed(stack):
    engine, repo, svc, room_id, caller = stack
    # a name not in this room's roster
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)
    async def run():
        post = await svc.append_message(
            room_id=room_id, author_instance_id=caller, author_name="lead",
            text_body="hi", tagged_members=[], addressed_members=["nope-not-a-member"],
        )
        return await delivery.route_post(
            room_id=room_id, post=post,
        )
    res = asyncio.run(run())
    # P5 (A-P3-16): the warning shape is the STRUCTURED
    # {"kind", "name", "reason"} map — the durable shape the room row
    # carries. The pre-P5 string form ("addressed unresolved: 'x'") is
    # superseded: the row-level persistence needs the name AND the
    # reason as separate fields.
    assert {
        "kind": "addressed", "name": "nope-not-a-member", "reason": "unresolvable",
    } in res["warnings"]
    assert res["addressed_outcomes"] == []


def test_unresolvable_left_post_succeeds(stack):
    engine, repo, svc, room_id, caller = stack
    # leave the child
    async def run():
        await svc.leave_room(room_id=room_id, instance_id="child-1")
        post = await svc.append_message(
            room_id=room_id, author_instance_id=caller, author_name="lead",
            text_body="hi", tagged_members=[], addressed_members=["worker"],
        )
        return post
    post = asyncio.run(run())
    # post succeeded; routing should warn (worker now LEFT → not in active roster)
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)
    async def run2():
        return await delivery.route_post(
            room_id=room_id, post=post,
        )
    res = asyncio.run(run2())
    # P5 (A-P3-16): structured warning shape (kind/name/reason).
    assert {
        "kind": "addressed", "name": "worker", "reason": "unresolvable",
    } in res["warnings"]


def test_every_router_warning_branch_mints_the_same_shape(stack):
    """M1: the router's warning shape is UNIFORM across its branches.

    The room-not-found branch used to return a BARE STRING
    ("room not found") while every sibling branch returned the
    structured ``{"kind", "name", "reason"}`` map the router's own
    docstring publishes (A-P5-5) — a dict-consuming caller raised
    on the string. The pin asserts the KEY SET is identical across
    the not-found branch and the resolver's unresolvable branch, and
    that no branch mints a bare string.
    """
    engine, repo, svc, room_id, caller = stack
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)

    async def run_not_found():
        return await delivery.route_post(
            room_id="room-does-not-exist",
            post={
                "author_instance_id": caller,
                "author_name": "lead",
                "seq": 1,
                "tagged_members": [],
                "addressed_members": [],
            },
        )

    async def run_unresolved():
        post = await svc.append_message(
            room_id=room_id, author_instance_id=caller, author_name="lead",
            text_body="hi", tagged_members=[], addressed_members=["nope-not-a-member"],
        )
        return await delivery.route_post(room_id=room_id, post=post)

    not_found = asyncio.run(run_not_found())
    unresolved = asyncio.run(run_unresolved())

    for res in (not_found, unresolved):
        assert res["warnings"], res
        for warning in res["warnings"]:
            assert isinstance(warning, dict), (
                f"a bare-string warning breaks a dict consumer: {warning!r}"
            )

    not_found_warning = not_found["warnings"][0]
    unresolved_warning = next(
        w for w in unresolved["warnings"] if w["name"] == "nope-not-a-member"
    )
    # The SHAPE-EQUALITY pin: the same key set on both branches.
    assert set(not_found_warning) == set(unresolved_warning) == {
        "kind", "name", "reason",
    }
    assert not_found_warning["kind"] == "room"
    assert not_found_warning["name"] == "room-does-not-exist"
    assert not_found_warning["reason"] == "room-not-found"


def test_dedup_no_duplicate_proposal(stack):
    engine, repo, svc, room_id, caller = stack
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "completed"
        s.commit()
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)
    async def run():
        post = await svc.append_message(
            room_id=room_id, author_instance_id=caller, author_name="lead",
            text_body="hi", tagged_members=["worker"], addressed_members=[],
        )
        r1 = await delivery.route_post(room_id=room_id, post=post)
        # re-route same post → should not mint a second proposal
        r2 = await delivery.route_post(room_id=room_id, post=post)
        return r1, r2, post
    r1, r2, post = asyncio.run(run())
    # count proposal rows
    proposals = _proposal_rows(engine, room_id)
    assert len(proposals) == 1, f"expected 1 proposal, got {len(proposals)}"


def test_parent_terminal_one_hop_no_recursion(stack):
    engine, repo, svc, room_id, caller = stack
    # owner (parent) terminal; child terminal
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "completed"
        owner = s.get(Instance, caller)
        owner.status = "completed"
        s.commit()
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)
    async def run():
        post = await svc.append_message(
            room_id=room_id, author_instance_id=caller, author_name="lead",
            text_body="hi", tagged_members=["worker"], addressed_members=[],
        )
        return await delivery.route_post(room_id=room_id, post=post)
    res = asyncio.run(run())
    # owner must NOT be revived
    with Session(engine) as s:
        owner = s.get(Instance, caller)
        assert owner.status == "completed", "parent must not be auto-revived (one-hop)"
    # no enqueue to parent (would revive) — set_injection not called for parent
    parent_injects = [
        c for c in manager.set_injection.call_args_list if c.args and c.args[0] == caller
    ]
    # parent injection may happen only if running; here parent terminal → no injection
    assert parent_injects == []


def test_lane_map_branch_for_paused_member(stack):
    engine, repo, svc, room_id, caller = stack
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "paused"
        s.commit()
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)
    async def run():
        post = await svc.append_message(
            room_id=room_id, author_instance_id=caller, author_name="lead",
            text_body="hi", tagged_members=["worker"], addressed_members=[],
        )
        return await delivery.route_post(room_id=room_id, post=post)
    res = asyncio.run(run())
    outcomes = [o["outcome"] for o in res["tag_outcomes"]]
    assert "parked_paused" in outcomes


def test_addressed_terminal_route_is_held_not_bounced(stack):
    """2026-12-21 truthfulness — a ``to:`` route to a TERMINAL seat is NOT
    an error: it is HELD for the addressee and REPORTED.

    The OLD shape (which this pin used to assert) minted an
    ``addressed_terminal`` ``task_proposal`` row and routed a parent
    notice — i.e. it treated a route as a failure. The Emperor's ruling
    removed that: NO proposal row, NO parent notice, NO wake.
    """
    engine, repo, svc, room_id, caller = stack
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "completed"
        s.commit()
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)
    async def run():
        post = await svc.append_message(
            room_id=room_id, author_instance_id=caller, author_name="lead",
            text_body="please revive", tagged_members=[], addressed_members=["worker"],
        )
        return await delivery.route_post(room_id=room_id, post=post)
    res = asyncio.run(run())
    addr_outcomes = [o["outcome"] for o in res["addressed_outcomes"]]
    assert addr_outcomes == ["routed"], addr_outcomes
    # NO proposal row — a route is not a bounce.
    assert _proposal_rows(engine, room_id) == []
    # NO wake, NO parent notice.
    assert manager.enqueue_message.await_count == 0
    assert manager.set_injection.call_count == 0
    # The outcome tells the AUTHOR the addressee's state (and the age).
    entry = res["addressed_outcomes"][0]
    assert entry["liveness"] == "gone", entry
    assert entry["revived"] is False, entry
    assert entry["warning"], entry


# ---------------------------------------------------------------------------
# P3 remediation pins — CAS-miss / fresh==running branch (A-P3-17), the
# graphless-running parent downgrade (A-P3-19), boot counts (A-P3-20).
# Mutation-grade: reverting room_delivery.py to the pre-fix 3b092ea85
# shape reddens every test in this section (each asserts behavior the
# pre-fix code did not perform — see the remediation report).
# ---------------------------------------------------------------------------


def _race_flip_to_running(engine, svc):
    """Wrap svc.cas_instance_status_to_running so a concurrent actor's
    running-flip lands between the lane read and the CAS — the exact
    TOCTOU that makes the CAS miss (rowcount 0) with a fresh running
    status. Deterministic race simulation; restores the real method."""
    real_cas = svc.cas_instance_status_to_running

    async def racing_cas(iid, allowed):
        with Session(engine) as s:
            inst = s.get(Instance, iid)
            inst.status = "running"
            s.commit()
        return await real_cas(iid, allowed)

    svc.cas_instance_status_to_running = racing_cas  # type: ignore[method-assign]
    return real_cas


def _member_row(engine, room_id):
    from daemon.repositories.room.models import ChatRoomMember
    with Session(engine) as s:
        return s.get(ChatRoomMember, (room_id, "child-1"))


def test_cas_miss_running_injects_and_advances_cursor(stack):
    """Finding 1 / A-P3-17: a tagged lane-B row whose CAS misses against
    a concurrent running flip must take lane (a) — INJECT (with the
    A-P3-1 composite source stamp) and advance the cursor. Pre-fix shape
    advanced the cursor and returned "enqueued" without delivering."""
    engine, repo, svc, room_id, caller = stack
    real_cas = _race_flip_to_running(engine, svc)
    manager = _make_manager(engine, svc, live_graph=True, inject_ok=True)
    delivery = RoomDeliveryService(manager, svc)

    async def run():
        try:
            post = await svc.append_message(
                room_id=room_id, author_instance_id=caller, author_name="lead",
                text_body="ping", tagged_members=["worker"], addressed_members=[],
            )
            return post, await delivery.route_post(
                room_id=room_id, post=post,
                )
        finally:
            svc.cas_instance_status_to_running = real_cas  # type: ignore[method-assign]

    post, res = asyncio.run(run())
    outcomes = [o["outcome"] for o in res["tag_outcomes"]]
    assert outcomes == ["injected"], f"expected injected, got {outcomes}"
    # the injection carried the A-P3-1 composite source stamp
    inj = [c for c in manager.set_injection.call_args_list
           if c.args and c.args[0] == "child-1"]
    assert len(inj) == 1, "lane (a) injection must fire exactly once"
    expected_source = f"room:{room_id}:lead:{post['seq']}:author={caller}"
    assert inj[0].kwargs.get("source") == expected_source
    # cursor advanced on successful delivery
    assert _member_row(engine, room_id).last_delivered_seq == post["seq"]


def test_cas_miss_running_inject_failure_leaves_cursor_untouched(stack):
    """Finding 1 / A-P3-17: when the post-CAS-miss injection cannot be
    completed, the outcome is deferred_cursor and the delivered cursor
    is NOT advanced — boot re-derivation must still see (and retry) the
    row. Pre-fix shape returned "enqueued" with the cursor advanced."""
    engine, repo, svc, room_id, caller = stack
    real_cas = _race_flip_to_running(engine, svc)
    manager = _make_manager(engine, svc, live_graph=True, inject_ok=False)
    delivery = RoomDeliveryService(manager, svc)

    async def run():
        try:
            post = await svc.append_message(
                room_id=room_id, author_instance_id=caller, author_name="lead",
                text_body="ping", tagged_members=["worker"], addressed_members=[],
            )
            return post, await delivery.route_post(
                room_id=room_id, post=post,
                )
        finally:
            svc.cas_instance_status_to_running = real_cas  # type: ignore[method-assign]

    post, res = asyncio.run(run())
    outcomes = [o["outcome"] for o in res["tag_outcomes"]]
    assert outcomes == ["deferred_cursor"], f"expected deferred_cursor, got {outcomes}"
    assert manager.enqueue_message.await_count == 0, "no enqueue on the inject lane"
    assert _member_row(engine, room_id).last_delivered_seq == 0, (
        "failed delivery must NOT advance the delivered cursor"
    )


def test_cas_miss_running_graphless_downgrades_to_enqueue(stack):
    """Finding 1 / A-P3-17: the DEFECT-A downgrade — fresh running with
    NO live graph task cannot see an injection, so the branch enqueues
    (lane (b) shape) and advances the cursor. Pre-fix shape neither
    injected nor enqueued (silent drop)."""
    engine, repo, svc, room_id, caller = stack
    real_cas = _race_flip_to_running(engine, svc)
    manager = _make_manager(engine, svc, live_graph=False, inject_ok=True)
    delivery = RoomDeliveryService(manager, svc)

    async def run():
        try:
            post = await svc.append_message(
                room_id=room_id, author_instance_id=caller, author_name="lead",
                text_body="ping", tagged_members=["worker"], addressed_members=[],
            )
            return post, await delivery.route_post(
                room_id=room_id, post=post,
                )
        finally:
            svc.cas_instance_status_to_running = real_cas  # type: ignore[method-assign]

    post, res = asyncio.run(run())
    outcomes = [o["outcome"] for o in res["tag_outcomes"]]
    assert outcomes == ["enqueued"], f"expected enqueued (downgrade), got {outcomes}"
    assert manager.set_injection.call_count == 0, "graphless running cannot inject"
    assert manager.enqueue_message.await_count == 1
    enqueue_args = manager.enqueue_message.await_args
    assert enqueue_args.args[0] == "child-1"
    assert enqueue_args.kwargs.get("metadata") == {
        "room_id": room_id, "seq": post["seq"],
    }
    assert _member_row(engine, room_id).last_delivered_seq == post["seq"]


def test_tagged_terminal_graphless_running_parent_gets_enqueue(stack):
    """Finding 4 / A-P3-19: a graphless-running PARENT (running, no live
    graph task) receives the terminal-tag proposal notice via the
    DEFECT-A downgrade to enqueue instead of silently durable-pending."""
    engine, repo, svc, room_id, caller = stack
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "completed"
        owner = s.get(Instance, caller)
        owner.status = "running"  # graphless-running parent, not idle
        s.commit()
    manager = _make_manager(engine, svc, live_graph=False, inject_ok=True)
    delivery = RoomDeliveryService(manager, svc)

    async def run():
        post = await svc.append_message(
            room_id=room_id, author_instance_id=caller, author_name="lead",
            text_body="status?", tagged_members=["worker"], addressed_members=[],
        )
        return await delivery.route_post(
            room_id=room_id, post=post,
        )

    res = asyncio.run(run())
    outcomes = [o["outcome"] for o in res["tag_outcomes"]]
    assert "proposal" in outcomes
    # parent is running ∧ graphless → the proposal notice is ENQUEUED
    parent_enqueues = [c for c in manager.enqueue_message.await_args_list
                       if c.args and c.args[0] == caller]
    assert len(parent_enqueues) == 1, (
        "graphless-running parent must get the lane-(b) enqueue downgrade"
    )
    assert parent_enqueues[0].kwargs.get("metadata", {}).get("kind") == "task_proposal"
    assert manager.set_injection.call_count == 0


def test_addressed_terminal_route_never_touches_the_parent(stack):
    """2026-12-21 truthfulness — the ADDRESSED lane no longer routes the
    parent AT ALL.

    The OLD shape (which this pin used to assert) enqueued the
    graphless-running parent with the proposal notice. A route is now
    HELD for the addressee: no parent enqueue, no parent injection, no
    proposal row.
    """
    engine, repo, svc, room_id, caller = stack
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "completed"
        owner = s.get(Instance, caller)
        owner.status = "running"  # graphless-running parent, not idle
        s.commit()
    manager = _make_manager(engine, svc, live_graph=False, inject_ok=True)
    delivery = RoomDeliveryService(manager, svc)

    async def run():
        post = await svc.append_message(
            room_id=room_id, author_instance_id=caller, author_name="lead",
            text_body="please revive", tagged_members=[], addressed_members=["worker"],
        )
        return await delivery.route_post(room_id=room_id, post=post)

    res = asyncio.run(run())
    addr_outcomes = [o["outcome"] for o in res["addressed_outcomes"]]
    assert addr_outcomes == ["routed"], addr_outcomes
    parent_enqueues = [c for c in manager.enqueue_message.await_args_list
                       if c.args and c.args[0] == caller]
    assert parent_enqueues == [], (
        "a `to:` route must NEVER route the parent"
    )
    assert manager.set_injection.call_count == 0
    assert _proposal_rows(engine, room_id) == []


def test_boot_deliver_counts_reflect_outcomes(stack):
    """Finding 5 / A-P3-20: boot_deliver counts outcomes, not attempts —
    a parked_paused row counts deferred (cursor untouched), the same row
    delivers on a later boot once the member is routable."""
    engine, repo, svc, room_id, caller = stack
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "paused"
        s.commit()
    manager = _make_manager(engine, svc, live_graph=True, inject_ok=True)
    delivery = RoomDeliveryService(manager, svc)

    # seed the tagged row (unrouted — the boot pass is the router);
    # advance the OWNER's delivered cursor so the pinned pair #1's
    # owner-row over-inclusion doesn't ride along — this pin isolates
    # the parked MEMBER row.
    post = asyncio.run(svc.append_message(
        room_id=room_id, author_instance_id=caller, author_name="lead",
        text_body="boot ping", tagged_members=["worker"], addressed_members=[],
    ))
    asyncio.run(svc.advance_delivered_cursor(room_id, caller, post["seq"]))

    counts1 = asyncio.run(delivery.boot_deliver(engine))
    assert counts1["delivered"] == 0, "parked row is not delivered"
    assert counts1["deferred"] == 1, "parked row counts deferred"

    # member becomes routable → the SAME row delivers on the next boot
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "idle"
        s.commit()
    counts2 = asyncio.run(delivery.boot_deliver(engine))
    assert counts2["delivered"] == 1
    assert counts2["deferred"] == 0


# ---------------------------------------------------------------------------
# P3 remediation iteration-2 pins — F1 mint-admission gating (A-P3-22),
# C1 boot pair-#2 dedicated pin, C2 boot terminal race (A-P3-21), F3
# alive-addressee no-wake. F1 + C2 pins are mutation-grade (evidence in
# the remediation report); C1/F3 pin EXISTING guarantees that lacked a
# dedicated pin (pair #2 and §4.4's promised pin #2 respectively).
# ---------------------------------------------------------------------------


def _raise_append(svc):
    """Swap svc.append_message for a raiser; returns the real method for
    restoration. Used to inject a proposal-mint failure deterministically."""
    real_append = svc.append_message

    async def boom(**kw):
        raise RuntimeError("mint boom")

    svc.append_message = boom  # type: ignore[method-assign]
    return real_append


def _proposal_rows(engine, room_id):
    with Session(engine) as s:
        return s.exec(sqlmodel.select(RoomMessage).where(
            RoomMessage.room_id == room_id, RoomMessage.kind == "task_proposal")).all()


def test_mint_failure_route_time_defers_and_keeps_cursor(stack):
    """F1 / A-P3-22 (lane (c), route-time): when the proposal mint fails,
    the terminal lane must return deferred_cursor, leave the delivered
    cursor UNTOUCHED, and NOT parent-route — the advanced cursor would
    permanently hide the undelivered notification. Mutation-grade:
    reddens against the pre-fix 939cf171a shape (swallowed mint +
    unconditional advance → 'proposal')."""
    engine, repo, svc, room_id, caller = stack
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "completed"
        owner = s.get(Instance, caller)
        owner.status = "running"  # routing (if it ran) would inject — detectable
        s.commit()
    post = asyncio.run(svc.append_message(
        room_id=room_id, author_instance_id=caller, author_name="lead",
        text_body="hello", tagged_members=["worker"], addressed_members=[],
    ))
    real_append = _raise_append(svc)
    manager = _make_manager(engine, svc, live_graph=True, inject_ok=True)
    delivery = RoomDeliveryService(manager, svc)

    async def run():
        try:
            return await delivery.route_post(
                room_id=room_id, post=post,
                )
        finally:
            svc.append_message = real_append  # type: ignore[method-assign]

    res = asyncio.run(run())
    outcomes = [o["outcome"] for o in res["tag_outcomes"]]
    assert outcomes == ["deferred_cursor"], f"expected deferred_cursor, got {outcomes}"
    assert _proposal_rows(engine, room_id) == [], "no proposal row may exist"
    assert _member_row(engine, room_id).last_delivered_seq == 0, (
        "mint failure must NOT advance the delivered cursor"
    )
    assert manager.set_injection.call_count == 0, "parent routing must be gated"
    assert manager.enqueue_message.await_count == 0


def test_mint_failure_boot_time_defers_and_keeps_cursor(stack):
    """F1 / A-P3-22 (lane (c′)/boot-time): a mint failure at boot counts
    deferred, leaves the cursor untouched, and mints no row — the row
    re-derives (and retries) on the next boot. Mutation-grade: reddens
    against the pre-fix 939cf171a shape (delivered += 1 + cursor advance
    on a swallowed mint)."""
    engine, repo, svc, room_id, caller = stack
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "completed"
        s.commit()
    post = asyncio.run(svc.append_message(
        room_id=room_id, author_instance_id=caller, author_name="lead",
        text_body="boot ping", tagged_members=["worker"], addressed_members=[],
    ))
    asyncio.run(svc.advance_delivered_cursor(room_id, caller, post["seq"]))
    real_append = _raise_append(svc)
    manager = _make_manager(engine, svc, live_graph=True, inject_ok=True)
    delivery = RoomDeliveryService(manager, svc)

    async def run():
        try:
            return await delivery.boot_deliver(engine)
        finally:
            svc.append_message = real_append  # type: ignore[method-assign]

    counts = asyncio.run(run())
    assert counts["delivered"] == 0, "failed mint is not delivered"
    assert counts["deferred"] == 1, "failed mint counts deferred (retry next boot)"
    assert _proposal_rows(engine, room_id) == [], "no proposal row may exist"
    assert _member_row(engine, room_id).last_delivered_seq == 0, (
        "mint failure must NOT advance the delivered cursor"
    )


def test_boot_delivers_only_resolved_tagged_targets_owner_receives_nothing(stack):
    """F-1 (tester-gate critical) — boot_deliver resolves targets through
    route_post's resolver semantics BEFORE any lane assignment. A post
    tagged ONLY to `worker` plus an UNTAGGED owner whose delivered
    cursor sits at 0 (NO pre-advance workaround — the substrate pair
    for the owner IS derived) must deliver to `worker` ONLY: the owner
    receives NOTHING (no injection, no enqueue, no proposal), its
    status is UNCHANGED (no CAS flip), and its delivered cursor stays
    0. Mutation-grade: neutralizing the F-1 gate (the filter predicate
    forced False → boot trusts the substrate's over-included pairs, the
    pre-fix shape) reddens the owner over-delivery assertions; the
    byte-identical restore is green.

    RE-POINTED (ari-room-rebuild M3, after M1's author-cursor advance):
    the AUTHOR is now a NON-MEMBER system producer (the sweep's
    sentinel shape — D-ARR-8), not the owner. M1 made "you have read
    what you wrote" TRUE at the substrate (``append_message`` advances
    the author's own ``last_read_seq``), so a MEMBER author's pair no
    longer derives — the owner-as-author fixture had gone VACUOUS on
    its own over-inclusion precondition. With a non-member author the
    owner is an UNTAGGED MEMBER at cursors 0/0 again: the substrate
    over-includes its pair for real, and the F-1 gate must filter it.
    The leg also pins the producer bridge: a non-member author's
    durable row boot-delivers to its tagged target exactly like a
    member's (``_route_roster``'s machinery fallback)."""
    engine, repo, svc, room_id, caller = stack
    # owner (member_name "lead") stays idle at cursors 0/0 —
    # deliberately NOT cursor-pre-advanced: the over-included (owner,
    # post) pair must be derived and then FILTERED.
    manager = _make_manager(engine, svc, live_graph=False, inject_ok=True)
    delivery = RoomDeliveryService(manager, svc)

    producer = "00000000-0000-0000-0000-futurersweep0"
    post = asyncio.run(svc.append_message(
        room_id=room_id, author_instance_id=producer, author_name="futurer-sweep",
        text_body="solo-tag boot ping", tagged_members=["worker"],
        addressed_members=[],
    ))
    assert repo.get_member(room_id, producer) is None, "the author holds no seat"

    # substrate over-inclusion is REAL: the (owner, post) pair derives.
    derived = repo.derive_undelivered_tagged()
    derived_members = {r["instance_id"] for r in derived}
    assert caller in derived_members, "substrate over-includes the untagged owner"
    assert "child-1" in derived_members, "substrate derives the tagged member"

    counts = asyncio.run(delivery.boot_deliver(engine))

    # the tagged target delivers (the filter must not over-drop).
    assert counts["delivered"] == 1, "tagged target delivers exactly once"
    assert counts["deferred"] == 0
    assert counts["filtered_not_targets"] == 1, "owner pair filtered as non-target"
    x_row = _member_row(engine, room_id)
    assert x_row.last_delivered_seq == post["seq"], "target cursor advanced"
    with Session(engine) as s:
        assert s.get(Instance, "child-1").status == "running", (
            "target takes the lane-(b) CAS flip"
        )

    # THE pin: the UNTAGGED owner receives NOTHING — no seam of any
    # kind targets the owner; status UNCHANGED (no CAS flip); cursor
    # UNCHANGED (still 0). Over-included substrate pair ≠ delivery.
    inject_targets = {c.args[0] for c in manager.set_injection.call_args_list}
    enqueue_targets = {c.args[0] for c in manager.enqueue_message.await_args_list}
    assert caller not in inject_targets, "owner never injected at boot"
    assert caller not in enqueue_targets, "owner never enqueued at boot"
    assert len(_proposal_rows(engine, room_id)) == 0, "no proposal for a non-target"
    with Session(engine) as s:
        owner = s.get(Instance, caller)
        assert owner.status == "idle", "owner status UNCHANGED (no CAS flip)"
        from daemon.repositories.room.models import ChatRoomMember
        owner_row = s.get(ChatRoomMember, (room_id, caller))
        assert owner_row is not None
        assert owner_row.last_delivered_seq == 0, "owner cursor UNCHANGED (still 0)"
        assert owner_row.last_read_seq == 0, "owner READ cursor too (nobody read for them)"


def test_boot_terminal_mints_exactly_once_and_never_routes_parent(stack):
    """C1 — the pinned pair #2 DEDICATED pin: terminal member + tagged
    row at boot → EXACTLY ONE task_proposal row minted, Y14 cursor
    advance, ZERO parent set_injection/enqueue_message calls, parent
    status unchanged."""
    engine, repo, svc, room_id, caller = stack
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "completed"
        owner = s.get(Instance, caller)
        owner.status = "running"  # if routing happened, injection would fire
        s.commit()
    post = asyncio.run(svc.append_message(
        room_id=room_id, author_instance_id=caller, author_name="lead",
        text_body="boot ping", tagged_members=["worker"], addressed_members=[],
    ))
    asyncio.run(svc.advance_delivered_cursor(room_id, caller, post["seq"]))
    manager = _make_manager(engine, svc, live_graph=True, inject_ok=True)
    delivery = RoomDeliveryService(manager, svc)

    counts = asyncio.run(delivery.boot_deliver(engine))
    proposals = _proposal_rows(engine, room_id)
    assert len(proposals) == 1, f"exactly one proposal, got {len(proposals)}"
    assert counts["delivered"] == 1, "terminal mint advances the cursor (Y14)"
    assert _member_row(engine, room_id).last_delivered_seq == post["seq"]
    assert manager.set_injection.call_count == 0, "never parent-inject at boot"
    assert manager.enqueue_message.await_count == 0, "never parent-enqueue at boot"
    with Session(engine) as s:
        assert s.get(Instance, caller).status == "running", "parent untouched"


def test_boot_terminal_race_never_routes_parent(stack):
    """C2 / A-P3-21: a member flipping terminal between boot_deliver's
    status read and _tagged_lane's re-read takes the MINT-ONLY boot
    branch (at_boot=True) — the parent-routing branch never fires at
    boot, restoring pair #2's absolute wording. Mutation-grade: reddens
    when the at_boot guard is removed (parent gets injected/enqueued)."""
    engine, repo, svc, room_id, caller = stack
    with Session(engine) as s:
        owner = s.get(Instance, caller)
        owner.status = "running"  # routing (if it ran) would inject — detectable
        s.commit()
    post = asyncio.run(svc.append_message(
        room_id=room_id, author_instance_id=caller, author_name="lead",
        text_body="race ping", tagged_members=["worker"], addressed_members=[],
    ))
    asyncio.run(svc.advance_delivered_cursor(room_id, caller, post["seq"]))
    # Deterministic race: the FIRST status read (boot_deliver's lane
    # assignment) sees the member alive; the member flips terminal before
    # _tagged_lane's re-read.
    real_status = svc.get_instance_status
    flipped = False

    async def racing_status(iid):
        nonlocal flipped
        if iid == "child-1":
            if not flipped:
                flipped = True
                return "idle"  # boot_deliver's lane-assignment read sees alive
            with Session(engine) as s:
                inst = s.get(Instance, iid)
                inst.status = "completed"
                s.commit()
        return await real_status(iid)  # every other read (parent!) passes through

    svc.get_instance_status = racing_status  # type: ignore[method-assign]
    manager = _make_manager(engine, svc, live_graph=True, inject_ok=True)
    delivery = RoomDeliveryService(manager, svc)

    async def run():
        try:
            return await delivery.boot_deliver(engine)
        finally:
            svc.get_instance_status = real_status  # type: ignore[method-assign]

    counts = asyncio.run(run())
    assert counts["delivered"] == 1, "terminal mint at boot advances the cursor"
    assert len(_proposal_rows(engine, room_id)) == 1, "exactly one proposal"
    assert manager.set_injection.call_count == 0, (
        "pair #2 absolute: the race path must NEVER parent-inject at boot"
    )
    assert manager.enqueue_message.await_count == 0, (
        "pair #2 absolute: the race path must NEVER parent-enqueue at boot"
    )


def test_addressed_alive_not_running_is_routed_no_wake(stack):
    """F3 / 2026-12-21 — §4.4's doc-promised pin #2: an addressed-to
    ALIVE-NOT-RUNNING addressee gets a ROUTE with NO wake — no
    MessageQueue write, no injection call (addressing alone never
    interrupts).

    The outcome SPELLING moved: the lane's "digest_only" label is
    replaced by the vocabulary's ROUTE token ("routed") — the route is
    now REPORTED with the addressee's state, not silently digested.
    """
    engine, repo, svc, room_id, caller = stack
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "idle"  # alive, not running
        s.commit()
    manager = _make_manager(engine, svc, live_graph=True, inject_ok=True)
    delivery = RoomDeliveryService(manager, svc)

    async def run():
        post = await svc.append_message(
            room_id=room_id, author_instance_id=caller, author_name="lead",
            text_body="fyi", tagged_members=[], addressed_members=["worker"],
        )
        return await delivery.route_post(
            room_id=room_id, post=post,
        )

    res = asyncio.run(run())
    addr_outcomes = [o["outcome"] for o in res["addressed_outcomes"]]
    assert addr_outcomes == ["routed"], addr_outcomes
    assert manager.enqueue_message.await_count == 0, "alive addressee: no wake"
    assert manager.set_injection.call_count == 0, "alive addressee: no injection"
    assert res["addressed_outcomes"][0]["liveness"] == "live"


def test_boot_two_hop_race_never_routes_parent(stack):
    """C2 residual / A-P3-24 — the TWO-HOP race: the member reads ALIVE
    at boot_deliver's lane read AND at _tagged_lane's re-read, then
    flips TERMINAL before _lane_b_enqueue's fresh re-read (hooked on the
    CAS: alive at descent, terminal at the fresh read). At boot the
    fresh-terminal branch must stay MINT-ONLY: proposal minted, ZERO
    parent routing, member never revived.

    Trap avoidance (the C2 one-hop pin's lesson): the PARENT is seeded
    routable-looking (running in the DB + live-graph mock) and the flip
    touches ONLY the member — under the targeted mutation the reddening
    assertion is the real _route_proposal_to_parent call firing
    set_injection on the untouched running parent, not a parent-status
    side-effect. Mutation-grade: reddens when the fresh-terminal
    at_boot guard is removed (see the remediation report's red/green)."""
    engine, repo, svc, room_id, caller = stack
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "idle"  # alive at BOTH pre-descent reads
        owner = s.get(Instance, caller)
        owner.status = "running"  # routable-looking parent, never mutated
        s.commit()
    post = asyncio.run(svc.append_message(
        room_id=room_id, author_instance_id=caller, author_name="lead",
        text_body="two-hop ping", tagged_members=["worker"], addressed_members=[],
    ))
    asyncio.run(svc.advance_delivered_cursor(room_id, caller, post["seq"]))
    # The flip rides the CAS: by the time _lane_b_enqueue's fresh
    # re-read runs, the member is terminal (CAS misses — terminal is
    # outside the allowed set).
    real_cas = svc.cas_instance_status_to_running

    async def flipping_cas(iid, allowed):
        if iid == "child-1":
            with Session(engine) as s:
                inst = s.get(Instance, iid)
                inst.status = "completed"
                s.commit()
        return await real_cas(iid, allowed)

    svc.cas_instance_status_to_running = flipping_cas  # type: ignore[method-assign]
    manager = _make_manager(engine, svc, live_graph=True, inject_ok=True)
    delivery = RoomDeliveryService(manager, svc)

    async def run():
        try:
            return await delivery.boot_deliver(engine)
        finally:
            svc.cas_instance_status_to_running = real_cas  # type: ignore[method-assign]

    counts = asyncio.run(run())
    proposals = _proposal_rows(engine, room_id)
    assert len(proposals) == 1, f"exactly one proposal, got {len(proposals)}"
    assert counts["delivered"] == 1, "boot counting classifies proposal as delivered"
    assert _member_row(engine, room_id).last_delivered_seq == post["seq"], "Y14 advance"
    assert manager.set_injection.call_count == 0, (
        "two-hop window: NEVER parent-inject at boot"
    )
    assert manager.enqueue_message.await_count == 0, (
        "two-hop window: NEVER parent-enqueue at boot"
    )
    with Session(engine) as s:
        assert s.get(Instance, "child-1").status == "completed", "member not revived"
        assert s.get(Instance, caller).status == "running", "parent untouched"


# ---------------------------------------------------------------------------
# P3 carry-over — registry-clear-on-stop symmetry
# ---------------------------------------------------------------------------


class TestRoomLockRegistryClear:
    async def test_clear_lock_registry_drops_all_locks(self, engine):
        """The shutdown step's mechanic: clear_lock_registry drops
        every per-room lock and returns the count; a subsequent
        get_room_lock mints a FRESH lock (identity differs)."""
        svc = RoomChatService(engine)
        l1 = await svc.get_room_lock("room-a")
        l2 = await svc.get_room_lock("room-b")
        dropped = await svc.clear_lock_registry()
        assert dropped == 2
        # The registry is empty: a fresh get mints a NEW lock.
        l3 = await svc.get_room_lock("room-a")
        assert l3 is not l1

    async def test_clear_on_empty_registry_is_zero(self, engine):
        svc = RoomChatService(engine)
        assert await svc.clear_lock_registry() == 0


# ── working-tags expand_tag_tokens (deliverable C) ─────────────────────
from daemon.services.room_delivery import expand_tag_tokens, validate_tag_name


def test_expand_tag_tokens_exactness():
    members = [
        {"instance_id": "a", "member_name": "alice", "working_tags": ["backend"]},
        {"instance_id": "b", "member_name": "bob", "working_tags": ["backend"]},
    ]
    resolved, warnings = expand_tag_tokens(members, ["tag:backend"], kind="tag", author_instance_id="x")
    assert len(resolved) == 2
    assert warnings == []


def test_expand_tag_tokens_author_excluded():
    members = [
        {"instance_id": "a", "member_name": "alice", "working_tags": ["backend"]},
    ]
    resolved, warnings = expand_tag_tokens(members, ["tag:backend"], kind="tag", author_instance_id="a")
    assert resolved == []
    # author-only tag persists with NO warning
    assert warnings == []


def test_expand_tag_tokens_unknown_tag_warns_full_token():
    members = [
        {"instance_id": "a", "member_name": "alice", "working_tags": []},
    ]
    resolved, warnings = expand_tag_tokens(members, ["tag:backend"], kind="tag", author_instance_id="x")
    assert resolved == []
    assert warnings == [{"kind": "tag", "name": "tag:backend", "reason": "unknown-tag"}]


def test_tag_never_falls_through_to_name_uuid():
    # "tag:..." is handled by expand, not resolve_room_targets; ensure
    # validate_tag_name rejects names with colons
    assert validate_tag_name("tag:backend") is False


def test_non_prefixed_never_reads_as_tag():
    assert validate_tag_name("backend") is True


def test_grep_dot_tags_zero():
    import subprocess
    r = subprocess.run(
        ["grep", "-c", r"\.tags", "daemon/services/room_delivery.py"],
        capture_output=True, text=True,
    )
    assert r.stdout.strip() == "0"


# ---------------------------------------------------------------------------
# SYSTEM-LEVEL COMMISSION #2 (Phase 3, T3.6-7 / AC3.23) — the FOUR
# notice sites.
#
# C2: under sentinel ownership ``room["owner_instance_id"]`` is the
# SENTINEL, which has no Instance row ⇒ ``get_instance_status(sentinel)``
# is None ⇒ the notice is NEVER routed (the dead path). The ONE resolver
# re-points every site at the TARGET MEMBER'S OWN TREE ROOT.
#
# The proof is PER SITE (one assertion per site — not one for the family):
# each site asserts that the notice was INJECTED / ENQUEUED / EVENTED
# (never a silent fall-through) and that the SENTINEL is NEVER the target.
# ---------------------------------------------------------------------------


class _ResolverSpy:
    """Records the ONE resolver's calls AND their results.

    The boot pass never ROUTES the target (pinned pair #2 — mint-only at
    boot), so site 4's proof reads the RESOLUTION itself.
    """

    def __init__(self, delivery):
        self.calls: list[tuple[dict, str, str | None]] = []
        self._orig = delivery._notice_target_instance_id

    async def __call__(self, room, member_instance_id):
        target = await self._orig(room, member_instance_id)
        self.calls.append((dict(room), member_instance_id, target))
        return target


def _install_resolver_spy(delivery):
    spy = _ResolverSpy(delivery)
    delivery._notice_target_instance_id = spy  # type: ignore[method-assign]
    return spy


def _system_room_stack(engine):
    """A SENTINEL-owned system room + a terminal member whose OWN tree
    root is the notice target.

    The room's owner IS the sentinel — that is the whole point: the old
    ``parent_iid = room["owner_instance_id"]`` shape pointed at an
    instance row that does not exist.
    """
    from daemon.repositories.room.models import (
        SYSTEM_ROOM_KIND_ARI,
        SYSTEM_ROOM_TREE_SCOPE_ID,
    )

    svc = RoomChatService(engine)
    repo = svc._repo
    _seed_instance(engine, "root-1", None, "running")        # the tree root
    _seed_instance(engine, "author-1", "root-1", "idle")       # the poster
    _seed_instance(engine, "child-1", "root-1", "completed")   # terminal member
    room_id = repo.create_room(
        name="ari-room",
        tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_member_name="system",
        owner_agent_id="ari",
        system_kind=SYSTEM_ROOM_KIND_ARI,
    )["room"]["room_id"]
    join_member(engine, room_id, "author-1", "author")
    join_member(engine, room_id, "child-1", "worker")
    return engine, repo, svc, room_id


def _race_flip_to_terminal(engine, svc):
    """The CAS-MISS race, TERMINAL variant: the member's status flips to
    terminal between the lane read and the lane-(b) CAS ⇒ the CAS misses
    and the fresh re-read takes the TOTAL MAP's terminal branch."""
    real_cas = svc.cas_instance_status_to_running

    async def racing_cas(iid, allowed):
        with Session(engine) as s:
            inst = s.get(Instance, iid)
            inst.status = "completed"
            s.commit()
        return await real_cas(iid, allowed)

    svc.cas_instance_status_to_running = racing_cas  # type: ignore[method-assign]
    return real_cas


def _notice_targets(manager):
    """Every instance id the manager was asked to notify."""
    inject = [c.args[0] for c in manager.set_injection.call_args_list]
    enqueue = [c.args[0] for c in manager.enqueue_message.await_args_list]
    return inject, enqueue


def test_tagged_terminal_notice_at_tagged_lane(engine):
    """SITE 1 — the TAGGED terminal lane (room_delivery.py:498-503).

    The terminal member's proposal notice reaches the TARGET MEMBER'S OWN
    TREE ROOT (``root-1``), never the sentinel.
    """
    from daemon.repositories.room.models import SYSTEM_ROOM_TREE_SCOPE_ID

    engine, repo, svc, room_id = _system_room_stack(engine)
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)
    spy = _install_resolver_spy(delivery)

    async def run():
        post = await svc.append_message(
            room_id=room_id, author_instance_id="author-1", author_name="author",
            text_body="status?", tagged_members=["worker"], addressed_members=[],
        )
        return await delivery.route_post(room_id=room_id, post=post)

    res = asyncio.run(run())
    outcomes = [o["outcome"] for o in res["tag_outcomes"]]
    assert "proposal" in outcomes, res
    inject, enqueue = _notice_targets(manager)
    # the notice was INJECTED at the member's own tree root ...
    assert "root-1" in inject, inject
    # ... and the SENTINEL is never the target.
    assert SYSTEM_ROOM_TREE_SCOPE_ID not in inject, inject
    assert SYSTEM_ROOM_TREE_SCOPE_ID not in enqueue, enqueue
    # the resolver was consulted with the TARGET MEMBER.
    assert spy.calls, spy.calls
    assert spy.calls[-1][1] == "child-1", spy.calls
    assert spy.calls[-1][2] == "root-1", spy.calls


def test_tagged_terminal_notice_at_cas_miss_reroute(engine):
    """SITE 2 — the CAS-MISS re-route (room_delivery.py:733-741).

    The member takes lane (b) and flips terminal under the CAS ⇒ the
    re-route's terminal branch resolves the notice target through the ONE
    resolver.
    """
    from daemon.repositories.room.models import SYSTEM_ROOM_TREE_SCOPE_ID

    engine, repo, svc, room_id = _system_room_stack(engine)
    with Session(engine) as s:
        inst = s.get(Instance, "child-1")
        inst.status = "idle"   # lane (b) — the CAS is what misses
        s.commit()
    real_cas = _race_flip_to_terminal(engine, svc)
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)
    spy = _install_resolver_spy(delivery)

    async def run():
        post = await svc.append_message(
            room_id=room_id, author_instance_id="author-1", author_name="author",
            text_body="status?", tagged_members=["worker"], addressed_members=[],
        )
        return await delivery.route_post(room_id=room_id, post=post)

    try:
        res = asyncio.run(run())
    finally:
        svc.cas_instance_status_to_running = real_cas
    outcomes = [o["outcome"] for o in res["tag_outcomes"]]
    assert "proposal" in outcomes, res
    inject, enqueue = _notice_targets(manager)
    assert "root-1" in inject, inject
    assert SYSTEM_ROOM_TREE_SCOPE_ID not in inject, inject
    assert SYSTEM_ROOM_TREE_SCOPE_ID not in enqueue, enqueue
    assert spy.calls, spy.calls
    assert spy.calls[-1][1] == "child-1", spy.calls
    assert spy.calls[-1][2] == "root-1", spy.calls


def test_tagged_terminal_notice_at_addressed_terminal(engine):
    """SITE 3 — the CO-PRESENCE case (tagged AND addressed to the SAME
    member).

    2026-12-21 truthfulness: the TAG dominates — the row is bounced ONCE
    (the ``tag_terminal`` proposal) and the addressed lane adds NOTHING
    ("tag_dominates"). The old shape of this pin covered the ADDRESSED
    lane's own terminal branch (the mint + the parent notice) — that
    branch is GONE (a route is held, never bounced), so the case the pin
    can still carry is the co-presence one.

    The target is an explicitly GONE seat (a terminal seat with NO
    measurable last turn), so this is a BOUNCE case — never accidentally
    a revive case.
    """
    from daemon.repositories.room.models import SYSTEM_ROOM_TREE_SCOPE_ID

    engine, repo, svc, room_id = _system_room_stack(engine)
    # The target is GONE: a terminal seat with no measurable last turn
    # (the liveness read reports an UNKNOWN age ⇒ GONE ⇒ the bounce).
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)
    spy = _install_resolver_spy(delivery)

    async def run():
        post = await svc.append_message(
            room_id=room_id, author_instance_id="author-1", author_name="author",
            text_body="please revive", tagged_members=["worker"],
            addressed_members=["worker"],
        )
        return await delivery.route_post(room_id=room_id, post=post)

    res = asyncio.run(run())
    outcomes = [o["outcome"] for o in res["tag_outcomes"]]
    assert outcomes == ["proposal"], res
    # The bounce minted ONCE — the ``tag_terminal`` row (the addressed
    # lane minted nothing: a route is never a bounce).
    proposals = _proposal_rows(engine, room_id)
    assert len(proposals) == 1, proposals
    assert proposals[0].trigger == "tag_terminal", proposals[0]
    # The addressed lane adds NOTHING (the tag dominates).
    addr_outcomes = [o["outcome"] for o in res["addressed_outcomes"]]
    assert addr_outcomes == ["tag_dominates"], res
    # The tagged lane's bounce still resolves its notice target through
    # the ONE resolver (the member's own tree root — never the sentinel).
    inject, enqueue = _notice_targets(manager)
    assert "root-1" in inject, inject
    assert SYSTEM_ROOM_TREE_SCOPE_ID not in inject, inject
    assert SYSTEM_ROOM_TREE_SCOPE_ID not in enqueue, enqueue
    assert spy.calls, spy.calls
    assert spy.calls[-1][1] == "child-1", spy.calls
    assert spy.calls[-1][2] == "root-1", spy.calls


def test_tagged_terminal_notice_at_boot_pass(engine):
    """SITE 4 — the BOOT pass (room_delivery.py:1435-1442).

    The boot pass never ROUTES the parent (pinned pair #2 — mint-only at
    boot), so this proof reads the RESOLUTION itself: the site resolves
    the target through the ONE resolver (the member's own tree root), the
    durable proposal is minted (never a silent fall-through), and the
    sentinel is never the target.
    """
    from daemon.repositories.room.models import SYSTEM_ROOM_TREE_SCOPE_ID

    engine, repo, svc, room_id = _system_room_stack(engine)
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)
    spy = _install_resolver_spy(delivery)

    post = asyncio.run(svc.append_message(
        room_id=room_id, author_instance_id="author-1", author_name="author",
        text_body="boot ping", tagged_members=["worker"], addressed_members=[],
    ))

    counts = asyncio.run(delivery.boot_deliver(engine))
    assert counts["delivered"] == 1, counts
    # the durable proposal is minted (never a silent fall-through).
    proposals = _proposal_rows(engine, room_id)
    assert len(proposals) == 1, proposals
    # the resolver was consulted with the TARGET MEMBER and resolved to the
    # member's OWN tree root — the SENTINEL is never the target.
    assert spy.calls, spy.calls
    assert spy.calls[-1][1] == "child-1", spy.calls
    assert spy.calls[-1][2] == "root-1", spy.calls
    assert SYSTEM_ROOM_TREE_SCOPE_ID not in {c[2] for c in spy.calls}, spy.calls
    # ... and the boot pass still NEVER routes the parent (pinned pair #2).
    inject, enqueue = _notice_targets(manager)
    assert inject == [], inject
    assert enqueue == [], enqueue


# ── Phase 5 (T5.2) — the CROSS-TREE WAKE proof ─────────────────────────


def _cross_tree_stack(engine):
    """The GLOBAL room: an AUTHOR in tree A and TARGETS in tree B.

    All three carry the working tag ``backend`` ⇒ the tag expansion
    reaches them all, and the AUTHOR-EXCLUSION is what keeps the author
    out of the delivered set. ``sleeper-b`` is PAUSED — the status-
    derived protection the lane map reads (it is tree-blind).
    """
    from daemon.repositories.room.models import (
        SYSTEM_ROOM_KIND_ARI,
        SYSTEM_ROOM_TREE_SCOPE_ID,
    )

    svc = RoomChatService(engine)
    repo = svc._repo
    _seed_instance(engine, "root-a", None, "idle")           # tree A's root
    _seed_instance(engine, "root-b", None, "idle")           # tree B's root
    _seed_instance(engine, "sleeper-b", "root-b", "paused")   # tree B, paused
    room_id = repo.create_room(
        name="ari-room",
        tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_member_name="system",
        owner_agent_id="ari",
        system_kind=SYSTEM_ROOM_KIND_ARI,
    )["room"]["room_id"]
    join_member(engine, room_id, "root-a", "author")
    join_member(engine, room_id, "root-b", "worker")
    join_member(engine, room_id, "sleeper-b", "sleeper")
    for iid in ("root-a", "root-b", "sleeper-b"):
        asyncio.run(
            svc.set_member_working_tags(
                room_id, iid, ["backend"],
                caller_instance_id=iid, caller_agent_id="ari",
            )
        )
    return svc, room_id


def test_cross_tree_tag_wakes_a_foreign_tree_member(engine):
    """T5.2 — the CROSS-TREE WAKE (D-XR-11 / D9).

    ``cas_instance_status_to_running`` carries NO tree filter ⇒ a
    cross-tree room CAN wake a foreign-tree member. ACCEPTED and
    DISCLOSED (not a defect) — the disclosure is stated in CONSEQUENCES:

    1. the CAS's unique contribution is ``waiting → running``: it destroys
       a FOREIGN-TREE instance's "awaiting next user input" posture on a
       bare @-mention;
    2. the ``idle`` / ``waiting_children`` → ``running`` displacement is
       inherent to the ENQUEUE, not to the CAS;
    3. the displaced parent is NOT self-healing (the stale-running sweep
       skips a running instance holding a non-terminal message row);
    4. on the enqueue lane the source is ``internal_agent:<author>`` ⇒ a
       cross-tree post reaches the recipient as an ordinary
       agent-to-agent dispatch.

    WHAT STAYS PROTECTED (status-derived, tree-blind): ``paused`` ⇒ the
    parked lane (no interrupt). A TERMINAL seat is no longer a verdict:
    the 2026-12-21 truthfulness ruling made it a CLASSIFICATION — a
    SLEEPING seat (terminal + a recent last turn) is REVIVED, a GONE
    seat keeps the proposal row. The AUTHOR-EXCLUSION on ``tag:<t>`` is
    KEPT and pinned.
    """
    import ast
    from pathlib import Path

    from daemon.services.room_delivery import expand_tag_tokens

    # ── the pin: the CAS has NO tree filter ─────────────────────────
    repo_src = (
        Path(__file__).resolve().parents[3]
        / "daemon" / "repositories" / "room" / "repository.py"
    ).read_text(encoding="utf-8")
    cas_fn = next(
        n
        for n in ast.walk(ast.parse(repo_src))
        if isinstance(n, ast.FunctionDef)
        and n.name == "cas_instance_status_to_running"
    )
    cas_source = ast.unparse(cas_fn)
    assert "tree" not in cas_source.lower(), cas_source

    svc, room_id = _cross_tree_stack(engine)
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)

    async def run():
        roster = await svc.list_members(
            room_id, caller_instance_id="root-a", active_only=True,
            include_working_tags=True,
        )
        resolved, warnings = expand_tag_tokens(
            roster, ["tag:backend"], kind="tag", author_instance_id="root-a"
        )
        names = [m["member_name"] for m in resolved]
        post = await svc.append_message(
            room_id=room_id, author_instance_id="root-a", author_name="author",
            text_body="backend ping", tagged_members=names, addressed_members=[],
        )
        res = await delivery.route_post(room_id=room_id, post=post)
        return res, names, warnings

    res, names, warnings = asyncio.run(run())

    # ── the AUTHOR-EXCLUSION is KEPT ────────────────────────────────
    assert "author" not in names, names
    assert "worker" in names, names
    assert "sleeper" in names, names
    assert warnings == [], warnings

    outcomes = {o["member_name"]: o["outcome"] for o in res["tag_outcomes"]}
    assert outcomes.get("worker") == "enqueued", outcomes

    # ── the FOREIGN-TREE member was WOKEN ───────────────────────────
    with Session(engine) as s:
        assert s.get(Instance, "root-b").status == "running"

    # ── and a DURABLE ENQUEUE exists (the delivery carrier) ─────────
    enqueued = [c.args[0] for c in manager.enqueue_message.await_args_list]
    assert "root-b" in enqueued, enqueued
    # … with the ordinary agent-to-agent source (consequence 4).
    sources = [
        c.kwargs.get("source")
        for c in manager.enqueue_message.await_args_list
        if c.args and c.args[0] == "root-b"
    ]
    assert sources == ["internal_agent:root-a"], sources

    # ── the AUTHOR was NOT delivered to (the exclusion) ─────────────
    assert "root-a" not in enqueued, enqueued

    # ── the PAUSED foreign-tree target was NOT woken ────────────────
    with Session(engine) as s:
        assert s.get(Instance, "sleeper-b").status == "paused"
    assert "sleeper-b" not in enqueued, enqueued
    assert outcomes.get("sleeper") == "parked_paused", outcomes


# ---------------------------------------------------------------------------
# The SYSTEM-PRODUCER delivery seam (ari-room-rebuild M3, D-ARR-8)
#
# The measured gap (design §0.6): the service-level append wrote the row
# and NOTHING else — route_post had exactly ONE caller (the room_post
# tool) — so the futurer sweep's @tag reached nobody until the seat's
# next turn, and after the rebuild the default channel is in neither the
# digest nor the nudge. `deliver_system_tagged_post` appends AND routes.
# ---------------------------------------------------------------------------

#: The sweep's sentinel author (``futurer_sweep.delivery.ROOM_AUTHOR_INSTANCE_ID``
#: — spelled here, not imported: this file must not import M4's module).
SWEEP_AUTHOR = "00000000-0000-0000-0000-futurersweep0"
SWEEP_NAME = "futurer-sweep"


def _seam_stack(engine):
    """The DEFAULT channel (sentinel-owned) + the census a sweep tags by:
    a LIVE running Ari WITH a seat ('live'), a LIVE idle Ari with NO seat
    ('seatless'), a non-Ari worker with NO seat, and a DEAD Ari
    (terminated) with NO seat. The author is the sweep's sentinel id — a
    NON-MEMBER (the point of the seam)."""
    from daemon.repositories.room.models import (
        SYSTEM_ROOM_KIND_ARI,
        SYSTEM_ROOM_TREE_SCOPE_ID,
    )

    svc = RoomChatService(engine)
    repo = svc._repo
    room_id = repo.create_room(
        name="ari-room",
        tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_member_name="system",
        owner_agent_id="ari",
        system_kind=SYSTEM_ROOM_KIND_ARI,
    )["room"]["room_id"]
    _seed_instance(engine, "live", None, "running")
    join_member(engine, room_id, "live", "live")
    _seed_instance(engine, "seatless", None, "idle")
    _seed_instance(engine, "dead", None, "terminated")
    with Session(engine) as s:
        s.add(Instance(instance_id="worker-x", agent_id="worker",
                       agent_dir="/agents/worker", parent_id=None, status="idle"))
        s.commit()
    assert repo.get_member(room_id, SWEEP_AUTHOR) is None
    return svc, room_id


def _seam(delivery, room_id, targets, text="advice"):
    return asyncio.run(
        delivery.deliver_system_tagged_post(
            room_id=room_id,
            author_instance_id=SWEEP_AUTHOR,
            author_name=SWEEP_NAME,
            text_body=text,
            tagged_instance_ids=targets,
        )
    )


def test_seam_routes_a_tagged_live_seat_through_the_lane_machinery(engine):
    """Kills **M12** at the seam level: a system producer's @tag to a
    LIVE running seat is ROUTED — the summary carries the lane outcome
    (``injected``), the manager's injection seam fired for that seat,
    the delivered cursor advanced (the completion gate never re-derives
    it), and the author-not-a-member degradation is reported EXACTLY
    once (the seam's own warning + route_post's are deduplicated)."""
    svc, room_id = _seam_stack(engine)
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)

    res = _seam(delivery, room_id, ["live"])

    outcomes = {o["instance_id"]: o["outcome"] for o in res["tag_outcomes"]}
    assert outcomes == {"live": "injected"}, res
    assert {c.args[0] for c in manager.set_injection.call_args_list} == {"live"}
    assert res["granted_seats"] == [] and res["unroutable_targets"] == []
    reasons = [w["reason"] for w in res["warnings"]]
    assert reasons.count("author-not-a-member") == 1, res["warnings"]
    # The row carries the RESOLVED NAME (names resolve exactly; the id
    # rode the census) and the producer's identity.
    assert res["post"]["tagged_members"] == ["live"], res["post"]
    assert res["post"]["author_instance_id"] == SWEEP_AUTHOR
    assert res["post"]["author_name"] == SWEEP_NAME
    with Session(engine) as s:
        row = s.get(__import__("daemon.repositories.room.models", fromlist=["ChatRoomMember"]).ChatRoomMember, (room_id, "live"))
        assert row.last_delivered_seq == res["post"]["seq"]


def test_seam_grants_a_seatless_live_ari_then_routes_it(engine):
    """The census→roster gap bridged: a LIVE Ari with NO seat is GRANTED
    one (the durable ``granted: true`` audit) and then ROUTED through
    the ordinary lane map (idle → the enqueue family)."""
    svc, room_id = _seam_stack(engine)
    repo = svc._repo
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)

    res = _seam(delivery, room_id, ["seatless"])

    assert res["granted_seats"] == ["seatless"], res
    assert res["unroutable_targets"] == []
    seat = repo.get_member(room_id, "seatless")
    assert seat is not None and seat["state"] == "active", seat
    assert seat["agent_id"] == "ari", seat
    outcomes = {o["instance_id"]: o["outcome"] for o in res["tag_outcomes"]}
    assert outcomes == {"seatless": "enqueued"}, res
    assert "seatless" in [c.args[0] for c in manager.enqueue_message.await_args_list]
    with Session(engine) as s:
        from daemon.repositories.event.models import Event
        grants = [
            e for e in s.exec(sqlmodel.select(Event)).all()
            if e.kind == "room_join" and '"granted": true' in e.data
            and '"seatless"' in e.data
        ]
        assert len(grants) == 1, grants


def test_seam_reports_a_non_ari_and_a_dead_target_unroutable_and_continues(engine):
    """The two grant guards: a non-Ari row is refused by the grant's ROW
    guard (``seat-grant-refused``) and a DEAD instance is never seated
    (``target-dead``); both are UNROUTABLE, NOTHING is woken, and the
    durable row is still appended (the producer's log is not lost)."""
    svc, room_id = _seam_stack(engine)
    repo = svc._repo
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)

    res = _seam(delivery, room_id, ["worker-x", "dead"])

    assert res["tag_outcomes"] == [] and res["addressed_outcomes"] == []
    assert sorted(res["unroutable_targets"]) == ["dead", "worker-x"], res
    assert res["granted_seats"] == []
    reasons = {(w["name"], w["reason"]) for w in res["warnings"]}
    assert ("worker-x", "seat-grant-refused") in reasons, reasons
    assert ("dead", "target-dead") in reasons, reasons
    assert ("worker-x", "target-unroutable") in reasons, reasons
    assert ("dead", "target-unroutable") in reasons, reasons
    assert repo.get_member(room_id, "worker-x") is None
    assert repo.get_member(room_id, "dead") is None
    manager.set_injection.assert_not_called()
    manager.enqueue_message.assert_not_called()
    assert res["post"] is not None and res["post"]["tagged_members"] == [], res["post"]


def test_seam_in_a_topic_room_never_grants_a_seat(engine, stack):
    """The grant is the DEFAULT channel's primitive only: in a topic room
    a seatless target is unroutable (no grant), a seated target routes,
    and the membership rows are untouched by the seam."""
    engine, repo, svc, room_id, caller = stack
    seedless = "stranger-1"
    _seed_instance(engine, seedless, caller, "idle")
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)

    res = _seam(delivery, room_id, [seedless])

    assert res["granted_seats"] == [] and res["unroutable_targets"] == [seedless], res
    assert repo.get_member(room_id, seedless) is None
    assert res["tag_outcomes"] == []
    manager.enqueue_message.assert_not_called()


def test_seam_without_a_room_appends_nothing(engine):
    """An absent/purged room: the standard summary + the room-not-found
    warning, ``post`` is None (nothing was appended — the caller can say
    so), every target is unroutable."""
    svc = RoomChatService(engine)
    manager = _make_manager(engine, svc)
    delivery = RoomDeliveryService(manager, svc)
    res = _seam(delivery, "no-such-room", ["live"])
    assert res["post"] is None, res
    assert res["warnings"] == [
        {"kind": "room", "name": "no-such-room", "reason": "room-not-found"}
    ], res
    assert res["unroutable_targets"] == ["live"]
    assert res["tag_outcomes"] == []


def test_seam_propagates_the_append_typed_errors(engine, stack):
    """The append's OWN typed errors propagate (nothing was written — the
    caller owns that policy exactly as it did calling append_message
    itself): a CLOSED room raises ``RoomClosedError``."""
    from daemon.repositories.room.repository import RoomClosedError

    engine, repo, svc, room_id, caller = stack
    asyncio.run(svc.close_room(room_id=room_id, owner_instance_id=caller))
    manager = _make_manager(engine, svc)
    delivery = RoomDeliveryService(manager, svc)
    with pytest.raises(RoomClosedError):
        _seam(delivery, room_id, ["child-1"])


def test_route_post_for_a_non_member_author_degrades_to_the_machinery_roster(engine):
    """The router's roster read: a NON-MEMBER author (the producer) no
    longer raises out of route_post — the roster degrades to the
    machinery read, the ``author-not-a-member`` warning says so, and
    the targets resolve exactly as a member's would."""
    svc, room_id = _seam_stack(engine)
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)
    post = asyncio.run(
        svc.append_message(
            room_id=room_id, author_instance_id=SWEEP_AUTHOR, author_name=SWEEP_NAME,
            text_body="ping", tagged_members=["live", "nobody-here"], addressed_members=[],
        )
    )
    res = asyncio.run(delivery.route_post(room_id=room_id, post=post))
    assert [o["outcome"] for o in res["tag_outcomes"]] == ["injected"], res
    reasons = [w["reason"] for w in res["warnings"]]
    assert reasons.count("author-not-a-member") == 1, res["warnings"]
    assert reasons.count("unresolvable") == 1, res["warnings"]


def test_seam_with_the_feature_off_appends_the_row_and_wakes_nobody(
    engine, monkeypatch
):
    """D-ARR-6: the switch disables the WAKE, never the record — the
    durable row lands (the SEATED target is recorded by name, the
    seatless one is unroutable — no grant), nobody is routed, and the
    answer carries the ``feature-disabled`` warning."""
    from daemon.services.room_feature import ROOM_FEATURE_ENV

    monkeypatch.setenv(ROOM_FEATURE_ENV, "0")
    svc, room_id = _seam_stack(engine)
    repo = svc._repo
    manager = _make_manager(engine, svc, live_graph=True)
    delivery = RoomDeliveryService(manager, svc)

    res = _seam(delivery, room_id, ["live", "seatless"])

    assert res["post"] is not None and res["post"]["seq"] == 1, res
    assert res["tag_outcomes"] == [] and res["granted_seats"] == []
    assert res["unroutable_targets"] == ["seatless"], res
    assert res["post"]["tagged_members"] == ["live"], res["post"]
    reasons = [w["reason"] for w in res["warnings"]]
    assert reasons.count("feature-disabled") == 1, res["warnings"]
    assert repo.get_member(room_id, "seatless") is None
    manager.set_injection.assert_not_called()
    manager.enqueue_message.assert_not_called()
