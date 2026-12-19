"""Behavior matrix for the room REJOIN primitive + the dead-seat reclaim list.

Ari-room seat-loss fix, module 1 (the primitives). Real file-backed
SQLite (``tmp_path`` + per-connection PRAGMAs — the P1 room-matrix
harness; ``PRAGMA foreign_keys=ON``), NOT ``StaticPool``/``:memory:``.

Coverage:

* the DEATH predicate ``is_reclaimable_instance_status`` — ``None``
  (row absent) plus ``{terminated, error, failed}`` only; ``completed``
  is NOT reclaimable (a revivable ``completed`` instance is LIVE for
  seat purposes), and neither are idle / running / queued / paused /
  waiting / waiting_children;
* ``RECLAIMABLE_INSTANCE_STATUSES_FOR_ROOMS`` is EXACTLY
  ``TERMINAL_INSTANCE_STATUSES_FOR_ROOMS - {completed}`` — the enum
  partitions themselves are UNCHANGED by this lane;
* ``list_reclaimable_member_instance_ids`` (membership + repository +
  service) — completed excluded, dead/missing included, owner excluded,
  LEFT rows excluded, live statuses excluded;
* ``rejoin_room`` three-state upsert — idempotent when ACTIVE (no write,
  no event), LEFT reactivation in place (name + cursors kept,
  ``joined_at`` refreshed, ONE content-free ``room_join`` event), insert
  when absent (through the naming registry: suffix collision + short-id
  fallback);
* ``repo.rejoin_room`` admission — the SAME typed 5-conjunct predicate as
  a join (unknown room, closed room, member cap, cross-tree, unresolved
  root, system-room Ari waiver);
* the D5 ``restore_eligibility`` pin stays UNCHANGED (LEFT is not
  eligible — "member_left"); rejoin is the distinct deliberate path back;
* the cap BOUNDARY — a returning member fits at 15 active, refuses at 16;
* the async service wrapper + the lifecycle broadcast (fired ONLY when
  the rejoin actually changed something).
"""

from __future__ import annotations

import json
from typing import Any, Iterator

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

import daemon.repositories.event.models  # noqa: F401 — register event
import daemon.repositories.instance.models  # noqa: F401 — register instances
from daemon.repositories.event.models import Event
from daemon.repositories.room import (
    RoomChatService,
    RoomJoinCrossTreeError,
    RoomJoinMemberCapError,
    RoomJoinRoomStateError,
    RoomJoinUnknownRoomError,
    RoomRepository,
)
from daemon.repositories.room.models import (
    RECLAIMABLE_INSTANCE_STATUSES_FOR_ROOMS,
    TERMINAL_INSTANCE_STATUSES_FOR_ROOMS,
    NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS,
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
    ChatRoomMember,
    is_reclaimable_instance_status,
)
from tests.helpers.room_harness import (
    count_rows,
    join_member,
    make_room,
    make_room_engine,
    seed_instance,
)


# ---------------------------------------------------------------------------
# Harness (the P1/P2 matrix shape)
# ---------------------------------------------------------------------------


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_room_engine(tmp_path, "room_rejoin_matrix.db")
    yield eng
    eng.dispose()


@pytest.fixture
def repo(engine: Engine) -> RoomRepository:
    return RoomRepository(engine)


@pytest.fixture
def tree(engine: Engine) -> dict[str, str]:
    """grand-1 (root) → parent-1 (room owner) → {child-1, child-2}."""
    seed_instance(engine, "grand-1", None)
    seed_instance(engine, "parent-1", "grand-1")
    seed_instance(engine, "child-1", "parent-1")
    seed_instance(engine, "child-2", "parent-1")
    seed_instance(engine, "other-root", None)
    return {
        "root": "grand-1",
        "owner": "parent-1",
        "child1": "child-1",
        "child2": "child-2",
        "foreign_root": "other-root",
    }


@pytest.fixture
def room_id(repo: RoomRepository, tree: dict[str, str]) -> str:
    rid = make_room(
        repo,
        tree_root=tree["root"],
        owner=tree["owner"],
        owner_member_name="lead",
    )
    join_member(repo._engine, rid, tree["child1"], "worker-a")
    return rid


@pytest.fixture
def svc(engine: Engine) -> RoomChatService:
    return RoomChatService(engine)


def _room_join_event_count(engine: Engine) -> int:
    return count_rows(engine, Event, kind="room_join")


def _set_status(engine: Engine, instance_id: str, status: str) -> None:
    from daemon.repositories.instance.models import Instance

    with Session(engine) as s:
        row = s.get(Instance, instance_id)
        assert row is not None, instance_id
        row.status = status
        s.add(row)
        s.commit()


# ---------------------------------------------------------------------------
# (a) the death predicate
# ---------------------------------------------------------------------------


class TestReclaimableStatusPredicate:
    def test_death_states_and_missing_row_are_reclaimable(self):
        assert is_reclaimable_instance_status(None) is True
        for status in ("terminated", "error", "failed"):
            assert is_reclaimable_instance_status(status) is True, status

    def test_completed_is_live_for_seats(self):
        """The whole point of the predicate: ``completed`` is TERMINAL
        for rooms yet REVIVABLE (send_message revives it) — a live
        participant. Reclaiming its seat would strand the revive path."""
        assert "completed" in TERMINAL_INSTANCE_STATUSES_FOR_ROOMS
        assert is_reclaimable_instance_status("completed") is False

    def test_every_other_status_is_live(self):
        for status in (
            "idle",
            "running",
            "queued",
            "paused",
            "waiting",
            "waiting_children",
            "completed",
        ):
            assert is_reclaimable_instance_status(status) is False, status

    def test_reclaimable_set_is_terminal_minus_completed(self):
        assert RECLAIMABLE_INSTANCE_STATUSES_FOR_ROOMS == frozenset(
            {"terminated", "error", "failed"}
        )
        assert RECLAIMABLE_INSTANCE_STATUSES_FOR_ROOMS == (
            TERMINAL_INSTANCE_STATUSES_FOR_ROOMS - {"completed"}
        )

    def test_enum_partitions_are_unchanged(self):
        """This lane ADDS a narrower predicate; the D5/enum pins stand:
        TERMINAL keeps its four values and the partition still holds."""
        assert TERMINAL_INSTANCE_STATUSES_FOR_ROOMS == frozenset(
            {"completed", "error", "terminated", "failed"}
        )
        assert TERMINAL_INSTANCE_STATUSES_FOR_ROOMS.isdisjoint(
            NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS
        )
        assert len(TERMINAL_INSTANCE_STATUSES_FOR_ROOMS) + len(
            NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS
        ) == 10


# ---------------------------------------------------------------------------
# (b) list_reclaimable_member_instance_ids
# ---------------------------------------------------------------------------


class TestListReclaimableMemberInstanceIds:
    @pytest.fixture
    def populated(self, engine: Engine, repo: RoomRepository, tree, room_id):
        """One active seat per status cohort (owner + worker-a are the
        fixture rows)."""
        cohorts = {
            "completed-1": "completed",
            "terminated-1": "terminated",
            "error-1": "error",
            "failed-1": "failed",
            "idle-1": "idle",
            "running-1": "running",
            "paused-1": "paused",
        }
        for iid, status in cohorts.items():
            seed_instance(engine, iid, tree["owner"], status=status)
            join_member(engine, room_id, iid, iid)
        # A member whose INSTANCE ROW IS GONE (absent ⇒ reclaimable).
        join_member(engine, room_id, "ghost-1", "ghost-1")
        # A LEFT row with a dead instance is NOT an active seat.
        seed_instance(engine, "left-dead-1", tree["owner"], status="terminated")
        join_member(engine, room_id, "left-dead-1", "left-dead-1")
        repo.leave_room(room_id=room_id, instance_id="left-dead-1")
        return room_id

    def test_listed_cohorts(self, engine, repo, populated):
        listed = set(repo.list_reclaimable_member_instance_ids(room_id=populated))
        assert listed == {"terminated-1", "error-1", "failed-1", "ghost-1"}

    def test_completed_not_listed(self, engine, repo, populated):
        listed = repo.list_reclaimable_member_instance_ids(room_id=populated)
        assert "completed-1" not in listed

    def test_live_statuses_not_listed(self, engine, repo, populated):
        listed = repo.list_reclaimable_member_instance_ids(room_id=populated)
        for live in ("idle-1", "running-1", "paused-1", "worker-a"):
            assert live not in listed, live

    def test_left_rows_not_listed(self, engine, repo, populated):
        listed = repo.list_reclaimable_member_instance_ids(room_id=populated)
        assert "left-dead-1" not in listed

    def test_owner_never_listed(self, engine, repo, tree, populated):
        """The owner's seat is retired only WITH the room (D2) — even a
        dead owner instance grants no reclaim."""
        _set_status(engine, tree["owner"], "terminated")
        listed = repo.list_reclaimable_member_instance_ids(room_id=populated)
        assert tree["owner"] not in listed

    def test_empty_room_list_is_empty(self, engine, repo):
        assert repo.list_reclaimable_member_instance_ids(
            room_id="no-such-room"
        ) == []

    async def test_service_wrapper(self, engine, repo, svc, populated):
        direct = repo.list_reclaimable_member_instance_ids(room_id=populated)
        via_service = await svc.list_reclaimable_member_instance_ids(
            room_id=populated
        )
        assert via_service == direct
        assert set(via_service) == {"terminated-1", "error-1", "failed-1", "ghost-1"}


# ---------------------------------------------------------------------------
# (c) rejoin — the three-state upsert
# ---------------------------------------------------------------------------


class TestRejoinIdempotentWhenActive:
    def test_active_member_rejoin_is_a_noop(
        self, engine, repo, tree, room_id
    ):
        before_events = _room_join_event_count(engine)
        out = repo.rejoin_room(
            room_id=room_id,
            instance_id=tree["child1"],
            joiner_tree_root=tree["root"],
        )
        assert out["rejoined"] is False
        assert out["member_name"] == "worker-a"
        assert out["state"] == "active"
        assert _room_join_event_count(engine) == before_events

    def test_noop_ignores_base_name(self, engine, repo, tree, room_id):
        """An idempotent rejoin never renames: the registered name is
        the participant's identity."""
        out = repo.rejoin_room(
            room_id=room_id,
            instance_id=tree["child1"],
            joiner_tree_root=tree["root"],
            base_name="different-name",
        )
        assert out["rejoined"] is False
        assert out["member_name"] == "worker-a"

    def test_noop_does_not_refuse_a_full_room(
        self, engine, repo, tree, room_id
    ):
        """A FULL room must never refuse a member it already holds: the
        already-active path skips admission entirely."""
        for i in range(14):
            iid = f"fill-{i}"
            seed_instance(engine, iid, tree["owner"])
            join_member(engine, room_id, iid, iid)
        assert count_rows(
            engine, ChatRoomMember, room_id=room_id, state="active"
        ) == 16
        out = repo.rejoin_room(
            room_id=room_id,
            instance_id=tree["child1"],
            joiner_tree_root=tree["root"],
        )
        assert out["rejoined"] is False
        assert out["member_name"] == "worker-a"

    async def test_service_noop_does_not_rebroadcast(self, engine, svc, tree, room_id):
        calls: list[dict[str, Any]] = []

        async def notifier(**kwargs):
            calls.append(kwargs)

        svc.set_lifecycle_notifier(notifier)
        out = await svc.rejoin_room(
            room_id=room_id,
            instance_id=tree["child1"],
            joiner_tree_root=tree["root"],
        )
        assert out["rejoined"] is False
        assert calls == []


class TestRejoinLeftReactivation:
    @pytest.fixture
    def left_member(self, engine, repo, tree, room_id):
        seed_instance(engine, "returner-1", tree["owner"])
        repo.join_room(
            room_id=room_id, instance_id="returner-1", base_name="returner"
        )
        # Give the row history worth preserving (cursors).
        repo.advance_read_cursor(room_id, "returner-1", 7)
        repo.advance_delivered_cursor(room_id, "returner-1", 9)
        before = repo.get_member(room_id, "returner-1")
        assert before is not None and before["state"] == "active"
        repo.leave_room(room_id=room_id, instance_id="returner-1")
        return before

    def test_reactivates_in_place_keeping_name_and_cursors(
        self, engine, repo, tree, room_id, left_member
    ):
        before_events = _room_join_event_count(engine)
        out = repo.rejoin_room(
            room_id=room_id,
            instance_id="returner-1",
            joiner_tree_root=tree["root"],
            # A NEW base name must NOT rename a returning seat.
            base_name="renamed",
        )
        assert out["rejoined"] is True
        assert out["state"] == "active"
        assert out["member_name"] == "returner"
        assert out["last_read_seq"] == 7
        assert out["last_delivered_seq"] == 9
        assert out["joined_at"] >= left_member["joined_at"]
        # ONE durable content-free room_join event, on the owner stream.
        assert _room_join_event_count(engine) == before_events + 1
        with Session(engine) as s:
            newest = s.exec(
                select(Event)
                .where(Event.kind == "room_join")
                .order_by(Event.id)
            ).all()[-1]
            assert newest.instance_id == tree["owner"]
            payload = json.loads(newest.data)
        assert payload == {
            "room_id": room_id,
            "instance_id": "returner-1",
            "member_name": "returner",
        }

    def test_row_is_reused_not_duplicated(
        self, engine, repo, tree, room_id, left_member
    ):
        repo.rejoin_room(
            room_id=room_id,
            instance_id="returner-1",
            joiner_tree_root=tree["root"],
        )
        # Composite PK: still exactly ONE row for (room, instance).
        assert count_rows(
            engine, ChatRoomMember, room_id=room_id, instance_id="returner-1"
        ) == 1
        assert count_rows(
            engine, ChatRoomMember, room_id=room_id, state="left"
        ) == 0

    def test_agent_id_filled_only_when_absent(self, engine, repo, tree, room_id):
        seed_instance(engine, "agentless-1", tree["owner"])
        repo.join_room(
            room_id=room_id, instance_id="agentless-1", base_name="agentless"
        )
        with Session(engine) as s:
            row = s.get(ChatRoomMember, (room_id, "agentless-1"))
            row.agent_id = None
            s.add(row)
            s.commit()
        repo.leave_room(room_id=room_id, instance_id="agentless-1")
        out = repo.rejoin_room(
            room_id=room_id,
            instance_id="agentless-1",
            joiner_tree_root=tree["root"],
            agent_id="ari",
        )
        assert out["agent_id"] == "ari"

    async def test_service_broadcasts_once_on_change(
        self, engine, svc, tree, room_id, left_member
    ):
        calls: list[dict[str, Any]] = []

        async def notifier(**kwargs):
            calls.append(kwargs)

        svc.set_lifecycle_notifier(notifier)
        out = await svc.rejoin_room(
            room_id=room_id,
            instance_id="returner-1",
            joiner_tree_root=tree["root"],
        )
        assert out["rejoined"] is True
        assert len(calls) == 1
        assert calls[0]["kind"] == "room_joined"
        assert calls[0]["room_id"] == room_id
        assert calls[0]["data"] == {
            "room_id": room_id,
            "instance_id": "returner-1",
            "role": "child",
        }


class TestRejoinInsertIfAbsent:
    def test_inserts_through_registry_with_suffix(
        self, engine, repo, tree, room_id
    ):
        seed_instance(engine, "taker-1", tree["owner"])
        repo.join_room(room_id=room_id, instance_id="taker-1", base_name="dup")
        seed_instance(engine, "newcomer-1", tree["owner"])
        before_events = _room_join_event_count(engine)
        out = repo.rejoin_room(
            room_id=room_id,
            instance_id="newcomer-1",
            joiner_tree_root=tree["root"],
            base_name="dup",
        )
        assert out["rejoined"] is True
        assert out["member_name"] == "dup-1"
        assert out["last_read_seq"] == 0
        assert _room_join_event_count(engine) == before_events + 1

    def test_insert_short_id_fallback_when_no_base_name(
        self, engine, repo, tree, room_id
    ):
        iid = "1234567890ab4def-0000-4000-8000-000000000000"
        seed_instance(engine, iid, tree["owner"])
        out = repo.rejoin_room(
            room_id=room_id,
            instance_id=iid,
            joiner_tree_root=tree["root"],
        )
        assert out["rejoined"] is True
        assert out["member_name"] == "12345678"
        assert out["state"] == "active"

    def test_short_id_extends_on_collision(self, engine, repo, tree, room_id):
        """8 → 12 → 16 hex chars: a registered 8-char prefix pushes the
        fallback to the next length."""
        iid = "abcdef1234567890-0000-4000-8000-000000000000"
        seed_instance(engine, "occupier-1", tree["owner"])
        repo.join_room(
            room_id=room_id, instance_id="occupier-1", base_name="abcdef12"
        )
        seed_instance(engine, iid, tree["owner"])
        out = repo.rejoin_room(
            room_id=room_id,
            instance_id=iid,
            joiner_tree_root=tree["root"],
        )
        assert out["member_name"] == "abcdef123456"


# ---------------------------------------------------------------------------
# (d) repo.rejoin_room admission — the SAME typed 5-conjunct predicate
# ---------------------------------------------------------------------------


class TestRejoinAdmissionRefusals:
    def test_unknown_room(self, engine, repo, tree):
        import uuid

        with pytest.raises(RoomJoinUnknownRoomError):
            repo.rejoin_room(
                room_id=str(uuid.uuid4()),
                instance_id=tree["child2"],
                joiner_tree_root=tree["root"],
            )

    def test_closed_room(self, engine, repo, tree, room_id):
        from daemon.repositories.room.models import ChatRoom

        with Session(engine) as s:
            room = s.get(ChatRoom, room_id)
            room.state = "closed"
            s.add(room)
            s.commit()
        with pytest.raises(RoomJoinRoomStateError):
            repo.rejoin_room(
                room_id=room_id,
                instance_id=tree["child2"],
                joiner_tree_root=tree["root"],
            )

    def test_member_cap(self, engine, repo, tree, room_id):
        for i in range(14):
            iid = f"fill-{i}"
            seed_instance(engine, iid, tree["owner"])
            join_member(engine, room_id, iid, iid)
        assert count_rows(
            engine, ChatRoomMember, room_id=room_id, state="active"
        ) == 16
        with pytest.raises(RoomJoinMemberCapError):
            repo.rejoin_room(
                room_id=room_id,
                instance_id=tree["child2"],
                joiner_tree_root=tree["root"],
            )

    def test_cross_tree_non_ari(self, engine, repo, tree, room_id):
        with pytest.raises(RoomJoinCrossTreeError):
            repo.rejoin_room(
                room_id=room_id,
                instance_id=tree["child2"],
                joiner_tree_root=tree["foreign_root"],
                agent_id="not-ari",
            )

    def test_unresolved_tree_root_fails_closed(self, engine, repo, tree, room_id):
        with pytest.raises(RoomJoinCrossTreeError):
            repo.rejoin_room(
                room_id=room_id,
                instance_id=tree["child2"],
                joiner_tree_root=None,
                agent_id="ari",
            )

    @pytest.fixture
    def system_room_id(self, repo: RoomRepository) -> str:
        return repo.create_room(
            name="ari-room",
            tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
            owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
            owner_member_name="system",
            owner_agent_id="ari",
            system_kind=SYSTEM_ROOM_KIND_ARI,
        )["room"]["room_id"]

    def test_system_room_admits_cross_tree_ari(
        self, engine, repo, tree, system_room_id
    ):
        """The sentinel-room carve-out is the SAME waiver a join gets:
        a real tree root + ``agent_id='ari'`` is admitted."""
        seed_instance(engine, "ari-emissary", tree["root"])
        out = repo.rejoin_room(
            room_id=system_room_id,
            instance_id="ari-emissary",
            joiner_tree_root=tree["root"],
            agent_id="ari",
            base_name="emissary",
        )
        assert out["rejoined"] is True
        assert out["member_name"] == "emissary"
        assert out["state"] == "active"

    def test_system_room_refuses_non_ari(
        self, engine, repo, tree, system_room_id
    ):
        seed_instance(engine, "non-ari-1", tree["root"])
        with pytest.raises(RoomJoinCrossTreeError):
            repo.rejoin_room(
                room_id=system_room_id,
                instance_id="non-ari-1",
                joiner_tree_root=tree["root"],
                agent_id=None,
            )

    def test_refusals_leave_no_state_behind(self, engine, repo, tree, room_id):
        """A refused rejoin writes NOTHING (no row, no event)."""
        import uuid

        before_events = _room_join_event_count(engine)
        before_members = count_rows(engine, ChatRoomMember)
        with pytest.raises(RoomJoinUnknownRoomError):
            repo.rejoin_room(
                room_id=str(uuid.uuid4()),
                instance_id=tree["child2"],
                joiner_tree_root=tree["root"],
            )
        with pytest.raises(RoomJoinCrossTreeError):
            repo.rejoin_room(
                room_id=room_id,
                instance_id=tree["child2"],
                joiner_tree_root=tree["foreign_root"],
            )
        assert _room_join_event_count(engine) == before_events
        assert count_rows(engine, ChatRoomMember) == before_members


# ---------------------------------------------------------------------------
# (e) the cap BOUNDARY, precisely
# ---------------------------------------------------------------------------


class TestRejoinCapBoundary:
    def test_returning_member_fits_at_15_and_refuses_at_16(
        self, engine, repo, tree, room_id
    ):
        # Fixture: 2 active (owner + worker-a). Fill to 15.
        for i in range(13):
            iid = f"fill-{i}"
            seed_instance(engine, iid, tree["owner"])
            join_member(engine, room_id, iid, iid)
        assert count_rows(
            engine, ChatRoomMember, room_id=room_id, state="active"
        ) == 15

        # The returning member: LEFT, so it is FREE vs the cap.
        seed_instance(engine, "returning-1", tree["owner"])
        repo.join_room(
            room_id=room_id, instance_id="returning-1", base_name="returning"
        )
        repo.leave_room(room_id=room_id, instance_id="returning-1")
        assert count_rows(
            engine, ChatRoomMember, room_id=room_id, state="left"
        ) == 1

        # 15 active → the 16th seat is open.
        out = repo.rejoin_room(
            room_id=room_id,
            instance_id="returning-1",
            joiner_tree_root=tree["root"],
        )
        assert out["rejoined"] is True
        assert count_rows(
            engine, ChatRoomMember, room_id=room_id, state="active"
        ) == 16

        # Free it again, then fill the last slot with someone else.
        repo.leave_room(room_id=room_id, instance_id="returning-1")
        seed_instance(engine, "filler-16", tree["owner"])
        join_member(engine, room_id, "filler-16", "filler-16")
        assert count_rows(
            engine, ChatRoomMember, room_id=room_id, state="active"
        ) == 16
        # 16 active → the returning member would be the 17th: REFUSED.
        with pytest.raises(RoomJoinMemberCapError):
            repo.rejoin_room(
                room_id=room_id,
                instance_id="returning-1",
                joiner_tree_root=tree["root"],
            )


# ---------------------------------------------------------------------------
# (f) the D5 pin — UNCHANGED, and rejoin is a DISTINCT decision
# ---------------------------------------------------------------------------


class TestRestoreEligibilityPinUnchanged:
    def test_left_member_is_not_restore_eligible(
        self, engine, repo, tree, room_id
    ):
        seed_instance(engine, "d5-1", tree["owner"])
        repo.join_room(room_id=room_id, instance_id="d5-1", base_name="d5")
        repo.leave_room(room_id=room_id, instance_id="d5-1")
        out = repo.restore_eligibility(room_id=room_id, instance_id="d5-1")
        assert out == {
            "eligible": False,
            "reason": "member_left",
            "room_state": "active",
            "member_state": "left",
            "member_name": "d5",
        }

    def test_rejoin_is_the_distinct_path_back(
        self, engine, repo, tree, room_id
    ):
        """restore says NO for a LEFT row; the explicit rejoin is what
        makes it eligible again — two different questions, two
        primitives."""
        seed_instance(engine, "d5-2", tree["owner"])
        repo.join_room(room_id=room_id, instance_id="d5-2", base_name="d5b")
        repo.leave_room(room_id=room_id, instance_id="d5-2")
        assert repo.restore_eligibility(
            room_id=room_id, instance_id="d5-2"
        )["eligible"] is False
        repo.rejoin_room(
            room_id=room_id,
            instance_id="d5-2",
            joiner_tree_root=tree["root"],
        )
        out = repo.restore_eligibility(room_id=room_id, instance_id="d5-2")
        assert out["eligible"] is True
        assert out["reason"] == "eligible"
        assert out["member_state"] == "active"
