"""Ari-room SEAT RECOVERY — the joined-room context seam (ari-seat M2).

THE DEFECT this pack pins. ``_reclaim_dead_members`` used to run on
EVERY Ari auto-join and reclaim members whose status was in
``TERMINAL_INSTANCE_STATUSES_FOR_ROOMS`` = ``{completed, error,
terminated, failed}``. ``completed`` is the BETWEEN-TURNS RESTING state
of a live Ari root, so every new Ari auto-join swept the live Ari roots
out of the room. The next turn then started with a stale roster and no
seat: ``room_post`` answered ``not-a-member`` while the agent believed
it was in the room.

THE LIVENESS RULE (what the comments below state). ``completed`` is the
between-turns resting state of a live Ari root → LIVE for seat
purposes. The reclaim frees ONLY the non-completed terminal EXIT states
``{terminated, error, failed}`` plus a member whose instance ROW is
gone. That is a SEAT policy, not a revival policy: ``instance_messaging``
treats COMPLETED, TERMINATED, ERROR and FAILED identically
(``is_terminal_revival``) and revives ALL FOUR, so "terminated / error /
failed are not revivable" would be FALSE. The turn-start re-assert
BACKSTOPS any live Ari whose seat was reclaimed anyway.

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
   builder re-asserts; ONE instance-row read per turn; idempotent second
   call; ONE ari_room row; no duplicate membership row);
3. the cap path: a full room of FRESH idle seats refuses the rejoin (no
   crash, nothing evicted), the dead seats are reclaimed once, and the
   caller gets the SEAT-LOST signal; a full room of STALE idle seats
   lets the live Ari REGAIN its seat by evicting the stalest idle one;
4. the SEAT-LOST signal content (LEFT row and no-row, the why string
   escaped), and its ABSENCE for an active member;
5. the mutation-meaningful pin: the builder must NOT return ``None``
   (the stale-roster behaviour) when the Ari row is LEFT;
6. the re-assert NEVER raises on a rejoin fault.

Real file-backed SQLite (the F9-parity room harness) + the REAL
``RoomChatService`` over a ``MagicMock`` manager — the same shape the
sibling pack (``test_joined_room_context.py``) uses.

The reclaim half of coverage 1 depends on the ari-seat M1 substrate
(``RoomChatService.list_reclaimable_member_instance_ids``). The re-assert
of 2/3 and both cap paths additionally depend on the ari-seat F1 substrate
(``rejoin_room(..., allow_insert=...)`` + ``evict_stale_idle_seat``).
Both modules land at merge slot 1; until then those nodes SKIP with an
explicit reason (mutation-inert, never green-by-accident).
"""

from __future__ import annotations

import asyncio
import json
from typing import Iterator
from unittest.mock import MagicMock

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

import daemon.repositories.event.models  # noqa: F401
import daemon.repositories.instance.models  # noqa: F401
from daemon.repositories.event.models import Event
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.repositories.room.models import (
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
    ChatRoom,
    ChatRoomMember,
)
from daemon.services import joined_room_context as jrc
from daemon.services.context_block import escape_for_context_block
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

#: The ari-seat F1 substrate (merge slot 1, AFTER M1): the insert opt-in
#: on the rejoin plus the zombie idle-seat remedy. The cap-path and
#: re-assert nodes exercise it.
_HAS_F1_SUBSTRATE = hasattr(RoomChatService, "evict_stale_idle_seat")

requires_f1 = pytest.mark.skipif(
    not _HAS_F1_SUBSTRATE,
    reason=(
        "requires the ari-seat F1 substrate "
        "(RoomChatService.evict_stale_idle_seat + the rejoin "
        "allow_insert opt-in) — merge slot 1"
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
    """``completed`` is the between-turns RESTING state of a live Ari
    root → its seat must survive the sweep. The reclaim frees ONLY the
    non-completed terminal EXIT states (``terminated`` / ``error`` /
    ``failed``) and a member whose instance ROW is gone. ALL terminal
    statuses are revivable by ``instance_messaging`` (it treats the four
    identically) — the reclaim is a SEAT policy, never a revival
    verdict; the turn-start re-assert backstops a live Ari whose seat
    was reclaimed anyway."""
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
@requires_f1
def test_restart_boundary_reasserts_the_lost_seat_idempotently(engine, monkeypatch):
    """A LEFT row (the restart/shutdown shape) is re-seated by the FIRST
    turn and NOT re-seated again by the second: one membership row, one
    ari_room row, no duplicates. The turn reads the instance row exactly
    ONCE (the builder's read is passed into the re-assert)."""
    reads: list[str] = []
    real_read = jrc._read_caller_instance_row

    async def _counting_read(room_service, instance_id):
        reads.append(instance_id)
        return await real_read(room_service, instance_id)

    monkeypatch.setattr(jrc, "_read_caller_instance_row", _counting_read)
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
    # ONE instance-row read per turn (two turns ⇒ two reads).
    assert reads == ["ari-1", "ari-1"], reads


# ═══════════════════════════════════════════════════════════════════════
# 3 — the CAP path: refuse (no crash) + reclaim + SEAT-LOST signal
# ═══════════════════════════════════════════════════════════════════════


@requires_m1
@requires_f1
def test_full_room_refuses_the_reassert_without_crashing(engine):
    """16 LIVE active seats (the owner counts) + 1 LEFT Ari: the rejoin
    is refused, the reclaim sweeps NOTHING (no dead seats), and the idle
    seats are all FRESH (just seeded) ⇒ the zombie-seat eviction must NOT
    fire either. The builder still answers — with the SEAT-LOST
    signal."""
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
    # member to make room: the FRESH idle seats are not stale.
    assert repo.get_member(rid, "ari-1")["state"] == "left"
    assert _active_member_count(engine, rid) == 16
    for i in range(15):
        assert repo.get_member(rid, f"live-{i}")["state"] == "active", i


@requires_m1
@requires_f1
def test_full_room_of_stale_idle_seats_lets_the_live_ari_regain_a_seat(engine):
    """The mutant target of the zombie-seat remedy: a full room of STALE
    ``idle`` seats + one LEFT live Ari ⇒ the re-assert evicts the STALEST
    idle seat and regains the seat. Disabling the eviction remedy leaves
    ``ari-1`` LEFT and REDS this node."""
    repo, svc, manager = _stack(engine)
    seed_instance(engine, "root-1", None)
    rid = _seed_ari_room(repo)  # the owner row counts as 1 of 16
    stale_ts = "2026-12-18T00:00:00+00:00"
    for i in range(15):
        iid = f"zombie-{i:02d}"
        seed_instance(engine, iid, "root-1", status="idle")
        join_member(engine, rid, iid, iid)
        # The ORM ``before_update`` listener overwrites ``updated_at`` on
        # every ORM UPDATE, so the stale timestamps must go in via CORE SQL.
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE instances SET created_at=:ts, updated_at=:ts "
                    "WHERE instance_id=:iid"
                ),
                {"ts": stale_ts, "iid": iid},
            )
    seed_instance(engine, "ari-1", "root-1", status="completed")
    join_member(engine, rid, "ari-1", "ari-1")
    _set_member_state(engine, rid, "ari-1", "left")
    assert _active_member_count(engine, rid) == 16

    block = _block(manager, "ari-1")

    # the live Ari REGAINED its seat ...
    assert repo.get_member(rid, "ari-1")["state"] == "active"
    # ... exactly ONE zombie was evicted (the stalest: ties break on id,
    # so the OLDEST evidence + smallest instance id wins).
    assert repo.get_member(rid, "zombie-00")["state"] == "left"
    for i in range(1, 15):
        assert repo.get_member(rid, f"zombie-{i:02d}")["state"] == "active", i
    # the room is full again: owner + 14 zombies + ari-1.
    assert _active_member_count(engine, rid) == 16
    # the block is the NORMAL room block, not the seat-lost signal.
    assert block is not None
    assert block.id == "joined_room:ari-1"
    assert "[TEAM ROOM]" in block.content, block.content
    assert "SEAT LOST" not in block.content, block.content
    # structural invariants: ONE ari room, ONE membership row each.
    assert _ari_room_rows(engine) == 1
    assert _member_count(engine, rid, "ari-1") == 1
    assert _member_count(engine, rid, "zombie-00") == 1
    # the eviction is audited: a ``room_leave`` event for the evicted id.
    with Session(engine) as s:
        events = list(s.exec(select(Event).where(Event.kind == "room_leave")).all())
    evicted = [
        json.loads(e.data)["instance_id"]
        for e in events
        if e.data and "zombie-00" in e.data
    ]
    assert evicted == ["zombie-00"], [e.data for e in events]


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


def test_seat_lost_why_is_escaped(engine, monkeypatch):
    """The WHOLE why string is untrusted data (the membership state comes
    from the store): it rides the same narrow escape as the room id. The
    helper rewrites only ``&``/``<``/``>`` (to their ``\\uXXXX`` form), so
    "LEFT" still appears LITERALLY while the raw markup never does."""
    repo, svc, manager = _stack(engine)
    monkeypatch.setattr(jrc, "resolve_auto_join_enabled", lambda: False)
    seed_instance(engine, "root-1", None)
    seed_instance(engine, "ari-1", "root-1", status="completed")
    rid = _seed_ari_room(repo)
    monkeypatch.setattr(
        svc._repo, "get_member", lambda *a, **k: {"state": "left<b>&x"}
    )

    block = _block(manager, "ari-1")

    assert block is not None
    assert block.id == "joined_room:ari-1"
    content = block.content
    assert "SEAT LOST" in content, content
    # the escape is the documented narrow one: & < > → \uXXXX.
    expected = escape_for_context_block("LEFT<B>&X")
    assert expected == "LEFT\\u003cB\\u003e\\u0026X"
    assert expected in content, content
    # the raw markup never lands in the block ...
    assert "<b>&x" not in content, content
    assert "<B>&X" not in content, content
    # ... while the plain word survives the escape (only & < > are
    # rewritten) and the room id is still spelled out.
    assert "LEFT" in content, content
    assert f"room id: {rid}" in content, content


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
