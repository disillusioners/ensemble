"""Ari-room SEAT RECOVERY — the joined-room context seam (ari-seat M2).

THE DEFECT this pack pins. ``_reclaim_dead_members`` used to run on
EVERY Ari auto-join and reclaim members whose status was in
``TERMINAL_INSTANCE_STATUSES_FOR_ROOMS`` = ``{completed, error,
terminated, failed}``. ``completed`` is the BETWEEN-TURNS state of a
live Ari root (``send_message`` revives it — the instance_messaging
carve-out), so every new Ari auto-join swept the live Ari roots out of
the room. The next turn then started with a stale roster and no seat:
``room_post`` answered ``not-a-member`` while the agent believed it was
in the room.

THE FIX (three parts, all in ``daemon/services/joined_room_context.py``):

A. the reclaim delegates the dead predicate to the room substrate
   (``list_reclaimable_member_instance_ids``: terminated/error/failed or
   a MISSING instance row — ``completed`` is LIVE);
B. a turn-start, IDEMPOTENT re-assert of an Ari's seat in the ONE global
   Ari room (``_reassert_ari_system_room_seat``), so a seat lost to a
   sweep / a leave comes back on the next turn;
C. a SEAT-LOST ``[TEAM ROOM]`` section under the SAME stable id
   ``joined_room:{instance_id}`` when an Ari holds no active seat while
   the room exists — it says the seat is lost, the earlier roster is
   STALE, and names the ``room_rejoin`` verb.

Coverage map:

1. reclaim: a live ``completed`` Ari keeps its seat; terminated / error
   / failed / row-gone members are reclaimed (directly AND through
   ``maybe_auto_join_tree_room``);
2. the seat survives a restart boundary (LEFT row + auto-join ON ⇒ the
   builder re-asserts; idempotent second call; ONE ari_room row; no
   duplicate membership row);
3. the cap path: a full room refuses the rejoin (no crash), the dead
   seats are reclaimed once, and the caller gets the SEAT-LOST signal;
4. the SEAT-LOST signal content (LEFT row and no-row), and its ABSENCE
   for an active member;
5. the mutation-meaningful pin: the builder must NOT return ``None``
   (the stale-roster behaviour) when the Ari row is LEFT;
6. the re-assert NEVER raises on a rejoin fault.

Real file-backed SQLite (the F9-parity room harness) + the REAL
``RoomChatService`` over a ``MagicMock`` manager — the same shape the
sibling pack (``test_joined_room_context.py``) uses.

The reclaim half of coverage 1, the re-assert of 2/3 and the cap sweep
depend on the ari-seat M1 substrate (``RoomChatService.rejoin_room`` +
``RoomChatService.list_reclaimable_member_instance_ids``). That module
lands at merge slot 1; until then those nodes SKIP with an explicit
reason (mutation-inert, never green-by-accident).
"""

from __future__ import annotations

import asyncio
from typing import Iterator
from unittest.mock import MagicMock

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

import daemon.repositories.event.models  # noqa: F401
import daemon.repositories.instance.models  # noqa: F401
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.repositories.room.models import (
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
    ChatRoom,
    ChatRoomMember,
)
from daemon.services import joined_room_context as jrc
from daemon.services.joined_room_context import (
    ARI_ROOM_NAME,
    _reclaim_dead_members,
    build_joined_room_context_message,
    maybe_auto_join_tree_room,
)
from tests.helpers.room_harness import (
    join_member,
    make_room_engine,
    seed_instance,
)

#: The ari-seat M1 substrate (merge slot 1). Honest skip until it
#: lands: the nodes below are the ones that EXERCISE it.
_HAS_M1_SUBSTRATE = hasattr(
    RoomChatService, "rejoin_room"
) and hasattr(RoomChatService, "list_reclaimable_member_instance_ids")

requires_m1 = pytest.mark.skipif(
    not _HAS_M1_SUBSTRATE,
    reason=(
        "requires the ari-seat M1 substrate "
        "(RoomChatService.rejoin_room + "
        "list_reclaimable_member_instance_ids) — merge slot 1"
    ),
)


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_room_engine(tmp_path, "ari_seat.db")
    yield eng
    eng.dispose()


@pytest.fixture(autouse=True)
def _auto_join_on(monkeypatch):
    """The auto-join flag is read PER CALL from the env — pin it ON for
    the whole pack (the individual legs switch it OFF explicitly)."""
    monkeypatch.delenv("ENSEMBLE_ROOM_AUTO_JOIN_ENABLED", raising=False)


# ── harness ────────────────────────────────────────────────────────────


def _stack(engine: Engine):
    """(repo, service, manager) over one real SQLite database."""
    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    manager = MagicMock()
    manager._room_chat_service = svc
    # Never trusted by the builder (it reads the ROW through the room
    # repository's engine) — set anyway, the MANAGED shape.
    manager._instance_repository = SQLModelInstanceRepository(engine)
    return repo, svc, manager


def _seed_ari_room(repo: RoomRepository) -> str:
    """The ONE global Ari room (sentinel-scoped, system_kind=ari_room)."""
    return repo.create_room(
        name=ARI_ROOM_NAME,
        tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_member_name="system",
        owner_agent_id="ari",
        system_kind=SYSTEM_ROOM_KIND_ARI,
    )["room"]["room_id"]


def _set_member_state(engine: Engine, room_id: str, iid: str, state: str) -> None:
    with Session(engine) as s:
        row = s.get(ChatRoomMember, (room_id, iid))
        assert row is not None, (room_id, iid)
        row.state = state
        s.add(row)
        s.commit()


def _member_count(engine: Engine, room_id: str, iid: str) -> int:
    with Session(engine) as s:
        rows = s.exec(
            select(ChatRoomMember).where(
                ChatRoomMember.room_id == room_id,
                ChatRoomMember.instance_id == iid,
            )
        ).all()
        return len(list(rows))


def _active_member_count(engine: Engine, room_id: str) -> int:
    with Session(engine) as s:
        rows = s.exec(
            select(ChatRoomMember).where(
                ChatRoomMember.room_id == room_id,
                ChatRoomMember.state == "active",
            )
        ).all()
        return len(list(rows))


def _ari_room_rows(engine: Engine) -> int:
    with Session(engine) as s:
        rows = s.exec(
            select(ChatRoom).where(ChatRoom.system_kind == SYSTEM_ROOM_KIND_ARI)
        ).all()
        return len(list(rows))


def _block(manager, instance_id: str):
    return asyncio.run(
        build_joined_room_context_message(instance_id=instance_id, manager=manager)
    )


# ═══════════════════════════════════════════════════════════════════════
# 1 — RECLAIM: ``completed`` is LIVE, the death states are RECLAIMABLE
# ═══════════════════════════════════════════════════════════════════════


@requires_m1
def test_reclaim_keeps_a_live_completed_ari_and_drops_the_dead(engine):
    """A ``completed`` Ari root is the REVIVABLE between-turns state of a
    live lane — its seat must survive the sweep. ``terminated`` /
    ``error`` / ``failed`` (and a member whose instance ROW is gone) are
    the death states: their seats are reclaimed."""
    repo, svc, manager = _stack(engine)
    seed_instance(engine, "root-1", None)
    seed_instance(engine, "live-completed", "root-1", status="completed")
    seed_instance(engine, "dead-terminated", "root-1", status="terminated")
    seed_instance(engine, "dead-error", "root-1", status="error")
    seed_instance(engine, "dead-failed", "root-1", status="failed")
    # No instance ROW at all — nothing can ever revive it.
    rid = _seed_ari_room(repo)
    for iid in (
        "live-completed",
        "dead-terminated",
        "dead-error",
        "dead-failed",
        "row-gone",
    ):
        join_member(engine, rid, iid, iid)

    reclaimed = asyncio.run(_reclaim_dead_members(svc, rid))

    assert "live-completed" not in reclaimed, reclaimed
    assert repo.get_member(rid, "live-completed")["state"] == "active"
    for iid in ("dead-terminated", "dead-error", "dead-failed", "row-gone"):
        assert iid in reclaimed, (iid, reclaimed)
        assert repo.get_member(rid, iid)["state"] != "active", iid


@requires_m1
def test_auto_join_reclaim_no_longer_sweeps_a_live_completed_ari(engine):
    """The END-TO-END shape (the defect's own path): a NEW Ari auto-join
    used to sweep the ``completed`` Ari root out of the room. It must
    now leave that seat ACTIVE and reclaim only the dead ones."""
    repo, svc, manager = _stack(engine)
    seed_instance(engine, "root-1", None)
    seed_instance(engine, "ari-root", "root-1", status="completed")
    seed_instance(engine, "dead-1", "root-1", status="terminated")
    seed_instance(engine, "new-child", "root-1")
    rid = _seed_ari_room(repo)
    join_member(engine, rid, "ari-root", "ari-root")
    join_member(engine, rid, "dead-1", "dead")

    result = asyncio.run(
        maybe_auto_join_tree_room(manager, instance_id="new-child", agent_id="ari")
    )
    assert result is not None and "room join:" in result, result
    # the live (completed) Ari kept its seat ...
    assert repo.get_member(rid, "ari-root")["state"] == "active"
    # ... the dead member was reclaimed ...
    assert repo.get_member(rid, "dead-1")["state"] != "active"
    # ... and the joining child is seated.
    assert repo.get_member(rid, "new-child")["state"] == "active"


# ═══════════════════════════════════════════════════════════════════════
# 2 — the SEAT SURVIVES A RESTART BOUNDARY (turn-start re-assert)
# ═══════════════════════════════════════════════════════════════════════


@requires_m1
def test_restart_boundary_reasserts_the_lost_seat_idempotently(engine):
    """A LEFT row (the restart/shutdown shape) is re-seated by the FIRST
    turn and NOT re-seated again by the second: one membership row, one
    ari_room row, no duplicates."""
    repo, svc, manager = _stack(engine)
    seed_instance(engine, "root-1", None)
    seed_instance(engine, "ari-1", "root-1", status="completed")
    rid = _seed_ari_room(repo)
    join_member(engine, rid, "ari-1", "ari-1")
    _set_member_state(engine, rid, "ari-1", "left")

    first = _block(manager, "ari-1")
    assert first is not None
    assert first.id == "joined_room:ari-1"
    assert repo.get_member(rid, "ari-1")["state"] == "active"
    # the restored seat is a real one: the block is the NORMAL room
    # block, not the seat-lost signal.
    assert "SEAT LOST" not in first.content, first.content

    second = _block(manager, "ari-1")
    assert second is not None and second.id == first.id
    # IDEMPOTENT: no second write, no duplicate row, no second room.
    assert _member_count(engine, rid, "ari-1") == 1
    assert _ari_room_rows(engine) == 1
    assert repo.get_member(rid, "ari-1")["state"] == "active"


# ═══════════════════════════════════════════════════════════════════════
# 3 — the CAP path: refuse (no crash) + reclaim + SEAT-LOST signal
# ═══════════════════════════════════════════════════════════════════════


@requires_m1
def test_full_room_refuses_the_reassert_without_crashing(engine):
    """16 LIVE active seats (the owner counts) + 1 LEFT Ari: the rejoin
    is refused, the reclaim sweeps NOTHING (no dead seats), and the
    builder still answers — with the SEAT-LOST signal."""
    repo, svc, manager = _stack(engine)
    seed_instance(engine, "root-1", None)
    rid = _seed_ari_room(repo)  # the owner row counts as 1 of 16
    for i in range(15):
        iid = f"live-{i}"
        seed_instance(engine, iid, "root-1", status="idle")
        join_member(engine, rid, iid, iid)
    seed_instance(engine, "ari-1", "root-1", status="completed")
    join_member(engine, rid, "ari-1", "ari-1")
    _set_member_state(engine, rid, "ari-1", "left")
    assert _active_member_count(engine, rid) == 16

    block = _block(manager, "ari-1")

    assert block is not None
    assert block.id == "joined_room:ari-1"
    assert "SEAT LOST" in block.content, block.content
    # the refusal did NOT silently seat anyone and did NOT evict a live
    # member to make room.
    assert repo.get_member(rid, "ari-1")["state"] == "left"
    assert _active_member_count(engine, rid) == 16


# ═══════════════════════════════════════════════════════════════════════
# 4 — the SEAT-LOST SIGNAL (content, both absence shapes, and its
#     absence for an active member)
# ═══════════════════════════════════════════════════════════════════════


def test_seat_lost_block_for_a_left_row(engine, monkeypatch):
    """Auto-join OFF (the re-assert is the ONLY writer): a LEFT row ⇒ a
    ``[TEAM ROOM]`` block under the stable id that says the seat is LOST,
    the earlier roster is STALE, and names ``room_rejoin``."""
    repo, svc, manager = _stack(engine)
    monkeypatch.setattr(jrc, "resolve_auto_join_enabled", lambda: False)
    seed_instance(engine, "root-1", None)
    seed_instance(engine, "ari-1", "root-1", status="completed")
    rid = _seed_ari_room(repo)
    join_member(engine, rid, "ari-1", "ari-1")
    _set_member_state(engine, rid, "ari-1", "left")

    block = _block(manager, "ari-1")

    assert block is not None, "a lost seat must NEVER read as 'no room'"
    assert block.id == "joined_room:ari-1"
    content = block.content
    assert "[TEAM ROOM]" in content, content
    assert "SEAT LOST" in content, content
    assert "NOT an active member" in content, content
    assert "STALE" in content, content
    assert "room_rejoin" in content, content
    assert "omit room_id" in content, content
    # the two absence shapes are DISTINGUISHED: this one is a LEFT row.
    assert "LEFT" in content, content
    # ... and the room id is spelled out for the explicit rejoin path.
    assert f"room id: {rid}" in content, content
    # the re-assert was OFF ⇒ the row is untouched.
    assert repo.get_member(rid, "ari-1")["state"] == "left"


def test_seat_lost_block_for_a_missing_row(engine, monkeypatch):
    """The NO-ROW shape: an Ari that never joined (or whose row was
    retired) gets the same block, and the text names the missing row."""
    repo, svc, manager = _stack(engine)
    monkeypatch.setattr(jrc, "resolve_auto_join_enabled", lambda: False)
    seed_instance(engine, "root-1", None)
    seed_instance(engine, "ari-1", "root-1", status="idle")
    _seed_ari_room(repo)  # exists, but this Ari holds no row in it

    block = _block(manager, "ari-1")

    assert block is not None
    assert block.id == "joined_room:ari-1"
    content = block.content
    assert "SEAT LOST" in content, content
    assert "NO membership row" in content, content
    assert "room_rejoin" in content, content


def test_an_active_member_gets_the_normal_block_not_the_seat_lost_signal(
    engine, monkeypatch
):
    """The negative: an ACTIVE seat renders the ordinary room block — no
    seat-lost marker, no recovery verb (a seated agent must not be told
    to rejoin)."""
    repo, svc, manager = _stack(engine)
    monkeypatch.setattr(jrc, "resolve_auto_join_enabled", lambda: False)
    seed_instance(engine, "root-1", None)
    seed_instance(engine, "ari-1", "root-1", status="completed")
    rid = _seed_ari_room(repo)
    join_member(engine, rid, "ari-1", "ari-1")
    asyncio.run(
        svc.append_message(
            room_id=rid,
            author_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
            author_name="system",
            text_body="milestone one",
        )
    )

    block = _block(manager, "ari-1")

    assert block is not None
    content = block.content
    assert "[TEAM ROOM]" in content
    assert "SEAT LOST" not in content, content
    assert "room_rejoin" not in content, content
    assert "milestone one" in content, content


# ═══════════════════════════════════════════════════════════════════════
# 5 — MUTATION-MEANINGFUL: the builder must not go silent on a LEFT seat
# ═══════════════════════════════════════════════════════════════════════


def test_a_left_ari_row_never_yields_no_block(engine, monkeypatch):
    """The STALE-ROSTER behaviour: before the fix, a LEFT row meant
    ``list_member_rooms(active_only=True)`` was empty ⇒ the builder
    returned ``None`` and the agent started the turn believing the
    earlier roster still held. This node REDS if the builder returns
    ``None`` (or a block without the signal) in that state."""
    repo, svc, manager = _stack(engine)
    monkeypatch.setattr(jrc, "resolve_auto_join_enabled", lambda: False)
    seed_instance(engine, "root-1", None)
    seed_instance(engine, "ari-1", "root-1", status="completed")
    rid = _seed_ari_room(repo)
    join_member(engine, rid, "ari-1", "ari-1")
    _set_member_state(engine, rid, "ari-1", "left")

    # the membership read the builder performs is EMPTY in this state —
    # this is the exact condition that used to short-circuit to None.
    listed = asyncio.run(svc.list_member_rooms("ari-1", active_only=True))
    assert listed == [], listed

    block = _block(manager, "ari-1")
    assert block is not None, (
        "a LEFT Ari seat must produce the SEAT-LOST block — returning "
        "None is the stale-roster defect"
    )
    assert "SEAT LOST" in block.content, block.content


# ═══════════════════════════════════════════════════════════════════════
# 6 — the re-assert NEVER raises
# ═══════════════════════════════════════════════════════════════════════


def test_reassert_fault_never_breaks_the_turn(engine, monkeypatch):
    """A rejoin fault (RuntimeError) is logged and swallowed: the builder
    still answers — and answers with the SEAT-LOST signal, because the
    seat really is still LEFT."""
    repo, svc, manager = _stack(engine)
    seed_instance(engine, "root-1", None)
    seed_instance(engine, "ari-1", "root-1", status="completed")
    rid = _seed_ari_room(repo)
    join_member(engine, rid, "ari-1", "ari-1")
    _set_member_state(engine, rid, "ari-1", "left")

    calls: list[dict] = []

    async def _boom(**kwargs):
        calls.append(kwargs)
        raise RuntimeError("injected rejoin fault")

    monkeypatch.setattr(svc, "rejoin_room", _boom, raising=False)

    block = _block(manager, "ari-1")  # must NOT raise

    assert calls, "the re-assert must have been attempted"
    assert block is not None
    assert "SEAT LOST" in block.content, block.content
    assert repo.get_member(rid, "ari-1")["state"] == "left"
