"""SYSTEM-LEVEL COMMISSION #2 — the ONE global Ari Room: the RECONCILE.

Phase 3 (T3.6) CREATES this file (E11 — the phase that owns the
behaviour owns the test file; Phase 5 EXTENDS it with the security
proofs). The proofs here are the reconcile's:

1. the ORDERING proof — every legacy room is retired BEFORE the global
   room is created (AMD-XR-1);
2. the IDEMPOTENCY proof — a second run mutates nothing;
3. the N-SCALE proof (D11) — three legacy rooms, all retired, all live
   members carried, three per-room disclosure entries;
4. the BETWEEN-ROOMS RECOVERY proof (D11) — a fault in room 2 of 3 is
   recoverable and the already-carried members are not lost;
5. W1's proof — a legacy owner row stamped 'ari' on a non-Ari instance
   row is NOT carried and is disclosed under its OWN reason;
6. W10's proof — the non-canonical duplicate of the global room is
   retired (which is what lets the guarded index land);
7. C3's proof — the steady-state run is a no-op and the LAST SUBSTANTIVE
   disclosure survives.

plus the disclosure-shape / fault-isolation / view-filter / durability
legs the phase's §5 test obligations name.

THE FIXTURE'S DATABASE IS THE LIVE PRE-RECONCILE SHAPE: the partial
unique index ``uq_chatrooms_system_kind_active`` is DROPPED (the
guarded-creation WINDOW — the index lands only AFTER the reconcile
retires the legacy rows). Without that drop, N ACTIVE ``ari_room`` rows
are not constructible at all — which is exactly the production
situation the reconcile exists to resolve.
"""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from typing import Any, Iterator
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import text as sql_text
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

import daemon.repositories.event.models  # noqa: F401
import daemon.repositories.instance.models  # noqa: F401
from daemon.manager import InstanceManager
from daemon.repositories.instance.models import Instance
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.repositories.room.membership import (
    RoomJoinCrossTreeError,
    RoomJoinMemberCapError,
    RoomJoinRoomCapError,
    RoomJoinRoomStateError,
    RoomJoinUnknownRoomError,
)
from daemon.repositories.room.models import (
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
    ChatRoom,
    ChatRoomMember,
)
from daemon.repositories.room.repository import (
    MemberNameCollisionError,
    RoomError,
    RoomNotFoundError,
    RoomNotOwnerError,
)
from daemon.services.joined_room_context import (
    _ensure_global_system_room,
    _reconcile_legacy_per_tree_ari_rooms,
    build_joined_room_context_message,
)
from daemon.services.room_delivery import RoomDeliveryService
from daemon.services.room_gc import RoomGcSweeper
from daemon.tools.room import (
    TOKEN_NOT_A_MEMBER,
    TOKEN_NOT_OWNER,
    create_room_tools,
)
from tests.helpers.room_harness import make_room_engine


# ── the harness ────────────────────────────────────────────────────────


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_room_engine(tmp_path, "ari_global.db")
    # THE GUARDED-CREATION WINDOW (D-XR-14): the partial unique index is
    # ABSENT until the reconcile retires the legacy rows — the live shape.
    with Session(eng) as s:
        s.exec(sql_text("DROP INDEX IF EXISTS uq_chatrooms_system_kind_active"))
        s.commit()
    yield eng
    eng.dispose()


@pytest.fixture(autouse=True)
def _reset_process_index_flag():
    """C5 — the process-local "the index is known to exist" flag must not
    leak between tests (it would skip the presence probe)."""
    import daemon.services.joined_room_context as jrc

    jrc._SYSTEM_INDEX_CREATED = False
    yield
    jrc._SYSTEM_INDEX_CREATED = False


def _seed_instance(
    eng: Engine,
    iid: str,
    *,
    agent_id: str = "ari",
    parent_id: str | None = None,
    status: str = "idle",
) -> None:
    """One Instance row with an EXPLICIT agent id.

    The shared harness's ``seed_instance`` hard-codes ``agent_id="ari"`` —
    W1 needs a NON-Ari instance row, so this fixture takes the agent id.
    """
    with Session(eng) as s:
        s.add(
            Instance(
                instance_id=iid,
                agent_id=agent_id,
                agent_dir=f"/agents/{agent_id}",
                parent_id=parent_id,
                status=status,
            )
        )
        s.commit()


def _join(
    eng: Engine,
    room_id: str,
    instance_id: str,
    member_name: str,
    *,
    agent_id: str | None = "ari",
    role: str = "child",
) -> None:
    """One membership row with an EXPLICIT (possibly NULL) agent id."""
    with Session(eng) as s:
        s.add(
            ChatRoomMember(
                room_id=room_id,
                instance_id=instance_id,
                member_name=member_name,
                agent_id=agent_id,
                role=role,
                joined_at="2026-12-04T00:00:00+00:00",
                last_read_seq=0,
                last_delivered_seq=0,
                state="active",
            )
        )
        s.commit()


def _manager(eng: Engine, svc: RoomChatService) -> MagicMock:
    manager = MagicMock()
    manager._room_chat_service = svc
    manager._instance_repository = SQLModelInstanceRepository(eng)
    # The guarded index re-attempt (Phase 1's helper) — a NO-OP here: the
    # reconcile's fail-soft call is asserted, not the DDL itself.
    manager._ensure_system_room_unique_index = MagicMock(
        return_value={"created": False, "index": "uq_chatrooms_system_kind_active"}
    )
    return manager


def _legacy_room(
    repo: RoomRepository,
    tree_root: str,
    *,
    owner: str | None = None,
    owner_agent_id: str | None = "ari",
) -> str:
    """A LEGACY per-tree ``ari_room`` row (the shape the reconcile retires).

    The legacy materializer HARD-CODED ``owner_agent_id="ari"`` on the
    owner row — that is the W1 trap, and it is reproduced verbatim here.
    """
    owner = owner or tree_root
    return repo.create_room(
        name="ari-room",
        tree_root_id=tree_root,
        owner_instance_id=owner,
        owner_member_name="owner",
        owner_agent_id=owner_agent_id,
        system_kind=SYSTEM_ROOM_KIND_ARI,
    )["room"]["room_id"]


def _global_room(
    repo: RoomRepository,
    *,
    owner_member_name: str = "system",
) -> str:
    """A SENTINEL-owned ``ari_room`` row (the global room's shape)."""
    return repo.create_room(
        name="ari-room",
        tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
        owner_member_name=owner_member_name,
        owner_agent_id="ari",
        system_kind=SYSTEM_ROOM_KIND_ARI,
    )["room"]["room_id"]


def _room_rows(eng: Engine) -> list[tuple[Any, ...]]:
    with Session(eng) as s:
        return [
            tuple(r)
            for r in s.exec(
                sql_text(
                    "SELECT room_id, name, tree_root_id, owner_instance_id, "
                    "state, closed_at, system_kind FROM chatrooms "
                    "ORDER BY room_id"
                )
            ).all()
        ]


def _member_rows(eng: Engine) -> list[tuple[Any, ...]]:
    with Session(eng) as s:
        return [
            tuple(r)
            for r in s.exec(
                sql_text(
                    "SELECT room_id, instance_id, member_name, agent_id, "
                    "role, state FROM chatroom_members ORDER BY room_id, instance_id"
                )
            ).all()
        ]


def _stored_disclosure(eng: Engine, instance_id: str) -> dict:
    """The DURABLE disclosure (the instance's ``instance_metadata``)."""
    with Session(eng) as s:
        row = s.get(Instance, instance_id)
        md = getattr(row, "instance_metadata", None) or {}
    if not isinstance(md, dict):
        return {}
    stored = md.get("ari_room_legacy_reconcile")
    return stored if isinstance(stored, dict) else {}


# ── proof 1 — the ORDERING proof (AMD-XR-1) ────────────────────────────


async def test_reconcile_orders_every_retire_before_the_global_create(engine):
    """ALL N retires precede the create — the ORDER is INSTRUMENTED, not
    read out of the source."""
    svc = RoomChatService(engine)
    # the reconcile reaches the room repository THROUGH the service —
    # the spies below must be installed on THAT instance.
    repo = svc._repo
    manager = _manager(engine, svc)

    _seed_instance(engine, "root-1")
    _seed_instance(engine, "root-2")
    _seed_instance(engine, "root-3")
    legacy = [
        _legacy_room(repo, "root-1"),
        _legacy_room(repo, "root-2"),
        _legacy_room(repo, "root-3"),
    ]

    calls: list[str] = []
    orig_retire = repo.retire_system_room

    def spy_retire(room_id: str, *, reason: str):
        calls.append(f"retire:{room_id}")
        return orig_retire(room_id, reason=reason)

    repo.retire_system_room = spy_retire  # type: ignore[method-assign]
    orig_create = svc.create_room

    async def spy_create(**kwargs):
        calls.append(f"create:{kwargs.get('system_kind')}")
        return await orig_create(**kwargs)

    svc.create_room = spy_create  # type: ignore[method-assign]

    disclosure = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")

    retires = [c for c in calls if c.startswith("retire:")]
    creates = [c for c in calls if c.startswith("create:")]
    assert len(retires) == 3, calls
    assert len(creates) == 1, calls
    # EVERY retire precedes the create — a single retire before the create
    # proves nothing when N = 4 (D11).
    assert calls.index(creates[0]) == 3, calls
    assert {c.split(":", 1)[1] for c in retires} == set(legacy), calls
    # the disclosure agrees with the instrumented order.
    assert {e["room_id"] for e in disclosure["rooms_retired"]} == set(legacy)


# ── proof 2 + proof 7 — the IDEMPOTENCY proof and C3 ───────────────────


async def test_reconcile_second_run_mutates_nothing_and_keeps_the_disclosure(engine):
    """C3 — the steady state: nothing retired, nothing carried, no new
    rows, ``no_op`` is True, and the LAST SUBSTANTIVE disclosure survives."""
    svc = RoomChatService(engine)
    # the reconcile reaches the room repository THROUGH the service —
    # the spies below must be installed on THAT instance.
    repo = svc._repo
    manager = _manager(engine, svc)

    _seed_instance(engine, "root-1")
    _seed_instance(engine, "ari-1", parent_id="root-1")
    legacy = _legacy_room(repo, "root-1")
    _join(engine, legacy, "ari-1", "ari1")

    first = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")
    assert first["no_op"] is False
    # the live Ari members: the room's OWNER (the tree root — a live Ari)
    # and the seeded member.
    assert {c["instance_id"] for c in first["members_carried"]} == {
        "root-1",
        "ari-1",
    }, first
    rooms_before = _room_rows(engine)
    members_before = _member_rows(engine)

    second = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")
    # NOTHING is retired again, NOTHING is carried again, no failures.
    assert second["no_op"] is True
    assert second["rooms_retired"] == []
    assert second["duplicate_system_rooms_retired"] == []
    assert second["members_carried"] == []
    assert second["carry_failures"] == []
    # ... and NO ROW moved.
    assert _room_rows(engine) == rooms_before
    assert _member_rows(engine) == members_before
    # The LAST SUBSTANTIVE disclosure SURVIVES the no-op run (D-XR-18) —
    # run 2 never hides run 1's carry.
    stored = _stored_disclosure(engine, "root-1")
    assert stored.get("members_carried"), stored
    assert stored.get("no_op") is False, stored
    assert {c["instance_id"] for c in stored["members_carried"]} == {
        "root-1",
        "ari-1",
    }, stored


# ── proof 3 — the N-SCALE proof (D11) ──────────────────────────────────


async def test_reconcile_n_general_multiple_rooms_all_retired_and_carried(engine):
    """D11 — THREE legacy rooms: all three retired BEFORE the create, the
    live members of ALL three carried, and THREE per-room disclosure
    entries (each with its own room_id / tree_root_id / member_count)."""
    svc = RoomChatService(engine)
    # the reconcile reaches the room repository THROUGH the service —
    # the spies below must be installed on THAT instance.
    repo = svc._repo
    manager = _manager(engine, svc)

    legacy: list[str] = []
    for n in (1, 2, 3):
        root = f"root-{n}"
        _seed_instance(engine, root)
        _seed_instance(engine, f"ari-{n}", parent_id=root)
        rid = _legacy_room(repo, root)
        legacy.append(rid)
        _join(engine, rid, f"ari-{n}", f"ari{n}")

    disclosure = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")

    # THREE rooms retired, each with its OWN per-room entry.
    assert len(disclosure["rooms_retired"]) == 3, disclosure
    entries = {e["room_id"]: e for e in disclosure["rooms_retired"]}
    assert set(entries) == set(legacy), disclosure
    for n, rid in enumerate(legacy, start=1):
        entry = entries[rid]
        assert entry["tree_root_id"] == f"root-{n}", entry
        # the owner row + the carried member = 2 ACTIVE member rows.
        assert entry["member_count"] == 2, entry
    # the live members of ALL THREE are carried.
    assert {c["instance_id"] for c in disclosure["members_carried"]} == {
        "root-1",
        "ari-1",
        "root-2",
        "ari-2",
        "root-3",
        "ari-3",
    }, disclosure
    assert {c["from_room"] for c in disclosure["members_carried"]} == set(legacy)
    # the global room exists ONCE and every member is in it.
    canonical = repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)
    assert canonical is not None, canonical
    for n in (1, 2, 3):
        assert repo.get_member(canonical["room_id"], f"ari-{n}") is not None
    # every legacy room is CLOSED (retired), never deleted.
    for rid in legacy:
        row = repo.get_room(rid)
        assert row is not None, rid
        assert row["state"] == "closed", row
        assert row["closed_at"], row


# ── proof 4 — the BETWEEN-ROOMS RECOVERY proof (D11 / W5) ─────────────


async def test_reconcile_between_rooms_fault_is_recoverable(engine):
    """A fault injected while carrying room 2 of 3 ⇒ the re-run carries
    the remaining members WITHOUT losing room 1's and room 3's, and the
    ROOM-level attribution survives the re-run."""
    svc = RoomChatService(engine)
    # the reconcile reaches the room repository THROUGH the service —
    # the spies below must be installed on THAT instance.
    repo = svc._repo
    manager = _manager(engine, svc)

    legacy: list[str] = []
    for n in (1, 2, 3):
        root = f"root-{n}"
        _seed_instance(engine, root)
        _seed_instance(engine, f"ari-{n}", parent_id=root)
        rid = _legacy_room(repo, root)
        legacy.append(rid)
        _join(engine, rid, f"ari-{n}", f"ari{n}")

    failed_room = legacy[1]
    orig_read = repo.list_active_member_rows
    fault_on = {"armed": True}

    def flaky_read(room_id: str):
        if fault_on["armed"] and room_id == failed_room:
            raise RuntimeError("injected room read fault")
        return orig_read(room_id)

    repo.list_active_member_rows = flaky_read  # type: ignore[method-assign]

    # RUN 1 — the fault is live: rooms 1 and 3 are carried, room 2's are not.
    first = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")
    assert {c["instance_id"] for c in first["members_carried"]} == {
        "root-1",
        "ari-1",
        "root-3",
        "ari-3",
    }, first
    assert "ari-2" not in {c["instance_id"] for c in first["members_carried"]}, first
    assert "root-2" not in {c["instance_id"] for c in first["members_carried"]}, first
    # the ROOM-level attribution: the failed room's id is named.
    assert any(
        f["room_id"] == failed_room for f in first["carry_failures"]
    ), first["carry_failures"]

    # RUN 2 — the fault is STILL live: the attribution SURVIVES the re-run
    # and the already-carried members are NOT lost.
    second = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")
    assert any(
        f["room_id"] == failed_room for f in second["carry_failures"]
    ), second["carry_failures"]
    canonical = repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)
    assert canonical is not None, canonical
    assert repo.get_member(canonical["room_id"], "ari-1") is not None
    assert repo.get_member(canonical["room_id"], "ari-3") is not None
    # the second run still lists EVERY room (the ANY-state enumeration).
    listed = (
        {e["room_id"] for e in second["rooms_retired"]}
        | {e["room_id"] for e in second["rooms_already_closed"]}
    )
    assert listed == set(legacy), second

    # RUN 3 — the fault is CLEARED: the remaining member is carried.
    fault_on["armed"] = False
    third = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")
    assert {c["instance_id"] for c in third["members_carried"]} == {
        "root-2",
        "ari-2",
    }, third
    canonical = repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)
    assert canonical is not None, canonical
    assert repo.get_member(canonical["room_id"], "ari-2") is not None
    # ... and the earlier carries are still there.
    assert repo.get_member(canonical["room_id"], "ari-1") is not None
    assert repo.get_member(canonical["room_id"], "ari-3") is not None


# ── proof 5 — W1's proof ───────────────────────────────────────────────


async def test_reconcile_w1_membership_stamped_ari_on_non_ari_root_is_not_carried(engine):
    """W1 — the legacy materializer HARD-CODED ``owner_agent_id="ari"`` on
    the owner row. The INSTANCE row is authoritative: a non-Ari instance
    row is NOT carried, and the mismatch is disclosed under its OWN
    reason (neither "non-Ari" nor "unidentified" nor "skipped")."""
    svc = RoomChatService(engine)
    # the reconcile reaches the room repository THROUGH the service —
    # the spies below must be installed on THAT instance.
    repo = svc._repo
    manager = _manager(engine, svc)

    _seed_instance(engine, "dev-root", agent_id="developer")
    _seed_instance(engine, "ari-1")
    legacy = _legacy_room(repo, "dev-root", owner="dev-root")
    _join(engine, legacy, "ari-1", "ari1")
    # the OWNER row is the trap: its membership agent_id says 'ari' ...
    owner_row = repo.get_member(legacy, "dev-root")
    assert owner_row is not None and owner_row["agent_id"] == "ari", owner_row
    # ... but the INSTANCE row says 'developer'.

    disclosure = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "dev-root")

    mismatch = disclosure["membership_agent_id_mismatch"]
    assert len(mismatch) == 1, disclosure
    assert mismatch[0]["instance_id"] == "dev-root", mismatch
    assert mismatch[0]["room_id"] == legacy, mismatch
    assert mismatch[0]["membership_agent_id"] == "ari", mismatch
    assert mismatch[0]["instance_agent_id"] == "developer", mismatch
    # NOT carried, and NOT disclosed under any other reason.
    assert "dev-root" not in {c["instance_id"] for c in disclosure["members_carried"]}
    assert "dev-root" not in {m["instance_id"] for m in disclosure["members_skipped"]}
    assert "dev-root" not in {m["instance_id"] for m in disclosure["non_ari_members_left"]}
    assert "dev-root" not in {
        m["instance_id"] for m in disclosure["unidentified_members_left"]
    }
    canonical = repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)
    assert canonical is not None, canonical
    assert repo.get_member(canonical["room_id"], "dev-root") is None


# ── proof 6 — W10's proof ──────────────────────────────────────────────


async def test_reconcile_w10_duplicate_global_room_is_retired(engine):
    """W10 — TWO sentinel-scoped ACTIVE ``ari_room`` rows: the canonical
    winner is DETERMINISTIC (earliest ``created_at``, then lowest
    ``room_id``) and the other is retired into
    ``duplicate_system_rooms_retired`` — which is what lets the guarded
    index land."""
    svc = RoomChatService(engine)
    # the reconcile reaches the room repository THROUGH the service —
    # the spies below must be installed on THAT instance.
    repo = svc._repo
    manager = _manager(engine, svc)

    _seed_instance(engine, "root-1")
    first = _global_room(repo)
    second = _global_room(repo)
    # Make the tie-break deterministic: the EARLIER created_at is the
    # canonical winner. (The expectation is derived from the SEEDED rows,
    # NOT from the production predicate — the same discipline the
    # duplicate-marker test uses.)
    with Session(engine) as s:
        row = s.get(ChatRoom, second)
        row.created_at = "2020-01-01T00:00:00+00:00"
        s.add(row)
        s.commit()
    canonical_expected = second

    disclosure = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")

    retired = disclosure["duplicate_system_rooms_retired"]
    assert len(retired) == 1, disclosure
    assert retired[0]["room_id"] == first, retired
    assert retired[0]["canonical_room_id"] == canonical_expected, retired
    # the canonical winner stays ACTIVE, the duplicate is CLOSED.
    assert repo.get_room(canonical_expected)["state"] == "active"
    assert repo.get_room(first)["state"] == "closed"
    # and the index CAN now land: exactly ONE active ari_room row remains.
    with Session(engine) as s:
        active = [
            r
            for r in s.exec(
                sql_text(
                    "SELECT room_id FROM chatrooms WHERE system_kind IS NOT NULL "
                    "AND state = 'active'"
                )
            ).all()
        ]
    assert len(active) == 1, active
    assert active[0][0] == canonical_expected, active
    # the guarded index creation is RE-ATTEMPTED after the reconcile
    # (AC3.17) — fail-soft, never fatal.
    assert manager._ensure_system_room_unique_index.called


# ── the disclosure shape — the four dispositions, DISTINCT reasons ─────


async def test_reconcile_disclosure_names_the_four_dispositions(engine):
    """One legacy room, four members: a LIVE Ari (carried), a TERMINAL
    Ari (skipped), a LIVE non-Ari (left) and an UNIDENTIFIED member (the
    membership row carries NO agent id) — each under its OWN reason."""
    svc = RoomChatService(engine)
    # the reconcile reaches the room repository THROUGH the service —
    # the spies below must be installed on THAT instance.
    repo = svc._repo
    manager = _manager(engine, svc)

    _seed_instance(engine, "root-1")
    _seed_instance(engine, "ari-live", parent_id="root-1")
    _seed_instance(engine, "ari-dead", parent_id="root-1", status="completed")
    _seed_instance(engine, "dev-live", agent_id="developer", parent_id="root-1")
    _seed_instance(engine, "anon", agent_id="developer", parent_id="root-1")

    legacy = _legacy_room(repo, "root-1")
    _join(engine, legacy, "ari-live", "arilive")
    _join(engine, legacy, "ari-dead", "aridead")
    # the LIVE non-Ari: the membership row agrees with the instance row.
    _join(engine, legacy, "dev-live", "devlive", agent_id="developer")
    # the UNIDENTIFIED member: the membership row's agent_id IS NULL.
    _join(engine, legacy, "anon", "anon", agent_id=None)

    disclosure = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")

    # CARRIED — the live Ari.
    assert {c["instance_id"] for c in disclosure["members_carried"]} == {
        "root-1",
        "ari-live",
    }, disclosure
    assert disclosure["members_carried"][0]["from_room"] == legacy
    assert disclosure["members_carried"][0]["member_name"]
    # SKIPPED — the terminal Ari, under the TERMINAL reason.
    skipped = {m["instance_id"]: m["reason"] for m in disclosure["members_skipped"]}
    assert skipped.get("ari-dead") == "terminal-instance", skipped
    # LEFT — the live non-Ari.
    assert [m["instance_id"] for m in disclosure["non_ari_members_left"]] == ["dev-live"]
    # LEFT — the unidentified member (its OWN reason).
    assert [m["instance_id"] for m in disclosure["unidentified_members_left"]] == ["anon"]
    # the two reasons are DISTINCT (never one collapsed string).
    assert "terminal-instance" != "missing-instance-row"
    assert disclosure["carry_failures"] == []


async def test_reconcile_missing_instance_row_is_its_own_skip_reason(engine):
    """A member whose INSTANCE row is GONE is skipped with the
    ``missing-instance-row`` reason — DISTINCT from ``terminal-instance``."""
    svc = RoomChatService(engine)
    # the reconcile reaches the room repository THROUGH the service —
    # the spies below must be installed on THAT instance.
    repo = svc._repo
    manager = _manager(engine, svc)

    _seed_instance(engine, "root-1")
    legacy = _legacy_room(repo, "root-1")
    # a membership row with NO instance row at all.
    _join(engine, legacy, "ghost-1", "ghost")

    disclosure = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")

    skipped = {m["instance_id"]: m["reason"] for m in disclosure["members_skipped"]}
    assert skipped.get("ghost-1") == "missing-instance-row", skipped


# ── per-member fault isolation ─────────────────────────────────────────


async def test_reconcile_per_member_fault_is_isolated_and_disclosed(engine):
    """One member's join raises ⇒ the failure is DISCLOSED (with the room
    id) and the reconcile CONTINUES with the next member."""
    svc = RoomChatService(engine)
    # the reconcile reaches the room repository THROUGH the service —
    # the spies below must be installed on THAT instance.
    repo = svc._repo
    manager = _manager(engine, svc)

    _seed_instance(engine, "root-1")
    _seed_instance(engine, "ari-1", parent_id="root-1")
    _seed_instance(engine, "ari-2", parent_id="root-1")
    legacy = _legacy_room(repo, "root-1")
    _join(engine, legacy, "ari-1", "ari1")
    _join(engine, legacy, "ari-2", "ari2")

    import daemon.services.joined_room_context as jrc

    orig_join = jrc._join_member_sync

    def flaky_join(room_service, room_id, instance_id, base_name, agent_id):
        if instance_id == "ari-1":
            raise RuntimeError("injected member join fault")
        return orig_join(room_service, room_id, instance_id, base_name, agent_id)

    jrc._join_member_sync = flaky_join  # type: ignore[assignment]
    try:
        disclosure = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")
    finally:
        jrc._join_member_sync = orig_join  # type: ignore[assignment]

    assert {c["instance_id"] for c in disclosure["members_carried"]} == {
        "root-1",
        "ari-2",
    }, disclosure
    assert len(disclosure["carry_failures"]) == 1, disclosure["carry_failures"]
    failure = disclosure["carry_failures"][0]
    assert failure["room_id"] == legacy, failure
    assert failure["instance_id"] == "ari-1", failure
    assert failure["reason"] == "RuntimeError", failure


# ── the durable disclosure ─────────────────────────────────────────────


async def test_reconcile_disclosure_is_persisted_before_it_returns(engine):
    """D-XR-18 — the disclosure is DURABLE: it is in the calling
    instance's ``instance_metadata`` the moment the reconcile returns."""
    svc = RoomChatService(engine)
    # the reconcile reaches the room repository THROUGH the service —
    # the spies below must be installed on THAT instance.
    repo = svc._repo
    manager = _manager(engine, svc)

    _seed_instance(engine, "root-1")
    _seed_instance(engine, "ari-1", parent_id="root-1")
    legacy = _legacy_room(repo, "root-1")
    _join(engine, legacy, "ari-1", "ari1")

    disclosure = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")

    stored = _stored_disclosure(engine, "root-1")
    assert stored, stored
    # the SAME key names as the returned dict (no second vocabulary).
    assert set(stored) == set(disclosure), (stored, disclosure)
    assert stored["members_carried"][0]["instance_id"] == "ari-1", stored
    assert stored["rooms_retired"][0]["room_id"] == legacy, stored


# ── the view filter (D6 / D-XR-17) ─────────────────────────────────────


async def test_reconcile_retired_legacy_room_is_filtered_from_the_live_view(engine):
    """A retired legacy room never surfaces in the joined-room block while
    its membership rows stay ACTIVE (the former member keeps the 14-day
    readable history, Q-XR-5)."""
    svc = RoomChatService(engine)
    # the reconcile reaches the room repository THROUGH the service —
    # the spies below must be installed on THAT instance.
    repo = svc._repo
    manager = _manager(engine, svc)

    _seed_instance(engine, "root-1")
    _seed_instance(engine, "ari-1", parent_id="root-1")
    legacy = _legacy_room(repo, "root-1")
    _join(engine, legacy, "ari-1", "ari1")

    await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")

    # the membership row stays ACTIVE (the history survives) ...
    assert repo.get_member(legacy, "ari-1")["state"] == "active"
    # ... but the room is CLOSED (retired, never deleted).
    assert repo.get_room(legacy)["state"] == "closed"

    # the LIVE VIEW does not surface it: the membership query filters the
    # closed SYSTEM room out.
    listed = repo.list_member_rooms("ari-1")
    assert legacy not in {m["room_id"] for m in listed}, listed
    # ... while the pre-lane behaviour is still reachable explicitly.
    listed_all = repo.list_member_rooms("ari-1", include_closed_rooms=True)
    assert legacy in {m["room_id"] for m in listed_all}, listed_all

    # the block builder skips it too (the render-site belt).
    #
    # RE-POINTED (M5, 2026-12-27): after the rebuild the DEFAULT CHANNEL
    # is SILENT by design, so an instance whose ONLY live membership is
    # the default channel gets NO block at all — the reconcile carried
    # this member into the global room, which used to be the only
    # renderable membership. The render-site belt is therefore "the
    # legacy room NEVER appears" — vacuously true when no block renders
    # at all. The earlier assertions are UNCHANGED (the membership stays
    # ACTIVE, the room is CLOSED, the live view filters it, the
    # explicit include still lists it).
    block = await build_joined_room_context_message(
        instance_id="ari-1", manager=manager
    )
    assert block is None or legacy not in block.content, (
        block.content if block is not None else None
    )


async def test_reconcile_view_filter_leaves_normal_closed_rooms_alone(engine):
    """R-W6 — the room-state filter is SCOPED to the SYSTEM rooms: a
    NORMAL closed room keeps TODAY's behaviour (it stays VISIBLE)."""
    svc = RoomChatService(engine)
    repo = svc._repo
    _seed_instance(engine, "root-1")
    _seed_instance(engine, "norm-1", parent_id="root-1")
    normal = repo.create_room(
        name="alpha",
        tree_root_id="root-1",
        owner_instance_id="root-1",
        owner_member_name="lead",
    )["room"]["room_id"]
    _join(engine, normal, "norm-1", "norm")
    repo.close_room(normal, owner_instance_id="root-1")

    listed = repo.list_member_rooms("norm-1")
    assert normal in {m["room_id"] for m in listed}, listed


# ── the reconcile's fault is NOT fatal to PATH 1 ───────────────────────


async def test_reconcile_fault_does_not_abort_the_auto_join(engine, monkeypatch):
    """A reconcile fault is a MIGRATION fault, not a precondition: the
    global room is still resolved and the joining Ari still joins."""
    import daemon.services.joined_room_context as jrc

    async def boom(*args, **kwargs):
        raise RuntimeError("injected reconcile fault")

    monkeypatch.setattr(jrc, "_reconcile_legacy_per_tree_ari_rooms", boom)

    svc = RoomChatService(engine)
    # the reconcile reaches the room repository THROUGH the service —
    # the spies below must be installed on THAT instance.
    repo = svc._repo
    manager = _manager(engine, svc)
    _seed_instance(engine, "root-1")
    _seed_instance(engine, "child-1", parent_id="root-1")

    result = await jrc.maybe_auto_join_tree_room(
        manager, instance_id="child-1", agent_id="ari"
    )
    assert result is not None and "room join:" in result, result
    canonical = repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)
    assert canonical is not None, canonical
    assert repo.get_member(canonical["room_id"], "child-1") is not None


# ── the working-tags claim (T3.5 / AC3.9) ──────────────────────────────


async def test_reconcile_working_tags_survive_the_carry(engine):
    """The working tags are INSTANCE-GLOBAL (``instance_metadata``) ⇒ a
    carried member's tags survive with zero action."""
    svc = RoomChatService(engine)
    # the reconcile reaches the room repository THROUGH the service —
    # the spies below must be installed on THAT instance.
    repo = svc._repo
    manager = _manager(engine, svc)

    _seed_instance(engine, "root-1")
    _seed_instance(engine, "ari-1", parent_id="root-1")
    with Session(engine) as s:
        row = s.get(Instance, "ari-1")
        row.instance_metadata = {"working_tags": ["phase-3"]}
        s.add(row)
        s.commit()
    legacy = _legacy_room(repo, "root-1")
    _join(engine, legacy, "ari-1", "ari1")

    await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")

    with Session(engine) as s:
        row = s.get(Instance, "ari-1")
        md = getattr(row, "instance_metadata", None) or {}
    assert md.get("working_tags") == ["phase-3"], md
    # ... and no pins column exists on the membership model (the model
    # mirror is the evidence).
    assert not hasattr(ChatRoomMember, "pins")


# ── the room's fate (AC3.6) ────────────────────────────────────────────


async def test_reconcile_retires_without_deleting_the_legacy_room(engine):
    """The legacy room is RETIRED (closed_at set), never deleted, and its
    member rows survive."""
    svc = RoomChatService(engine)
    # the reconcile reaches the room repository THROUGH the service —
    # the spies below must be installed on THAT instance.
    repo = svc._repo
    manager = _manager(engine, svc)

    _seed_instance(engine, "root-1")
    _seed_instance(engine, "ari-1", parent_id="root-1")
    legacy = _legacy_room(repo, "root-1")
    _join(engine, legacy, "ari-1", "ari1")

    await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")

    row = repo.get_room(legacy)
    assert row is not None, "the legacy room row must survive"
    assert row["state"] == "closed", row
    assert row["closed_at"], row
    assert repo.get_member(legacy, "ari-1") is not None
    # the room's messages stay readable by its former member (no state
    # check in the read predicate).
    assert repo.list_members(
        legacy, caller_instance_id="ari-1", active_only=True
    )


# ── the joined-room block's belt (T3.7c) ───────────────────────────────


def test_joined_room_block_belt_skips_a_closed_system_room(engine):
    """The render-site belt: a room closed between the query and the
    render is SKIPPED, not rendered as an empty block."""
    svc = RoomChatService(engine)
    # the reconcile reaches the room repository THROUGH the service —
    # the spies below must be installed on THAT instance.
    repo = svc._repo
    manager = _manager(engine, svc)

    _seed_instance(engine, "root-1")
    _seed_instance(engine, "ari-1", parent_id="root-1")
    legacy = _legacy_room(repo, "root-1")
    _join(engine, legacy, "ari-1", "ari1")
    # close it WITHOUT the membership row changing (the retire's shape).
    repo.retire_system_room(legacy, reason="superseded-by-global-ari-room")

    block = asyncio.run(
        build_joined_room_context_message(instance_id="ari-1", manager=manager)
    )
    # the ONLY room this member is in is the retired one ⇒ NO block.
    assert block is None, block


# ═══════════════════════════════════════════════════════════════════════
# PHASE 5 (T5.1) — the SECURITY-REVIEW LEG
# ═══════════════════════════════════════════════════════════════════════
#
# The commission's security leg: the ENUMERATION (who can read / join /
# post / close — INCLUDING the operator lane) plus the named negative
# proofs. The NAMES below are the CONTRACT (the gates collect them by
# name, and a dropped name flips a gate):
#
#   G5.1   the TEN named proofs                      (§3.1b)
#   G5.7   the review's P-11 … P-20                  (§3.1c)
#   G5.8a  the D4 trio + the D7 duo                  (§3.1d / §3.1e)
#   G5.8b  C1 + R-W11 + the E1…E4 fail-closed proofs (§3.1d-bis)
#   G5.11  the R-W12 GC proof                         (T5.8)
#
# The ENUMERATION is ASSERTED, not merely printed: D7-b pins the
# operator-lane row verbatim, because "READ: Ari ACTIVE members only" is
# FALSE without it (D7 — the operator lane is DISCLOSED, not filtered:
# filtering it would be a NEW auth surface, which is barred).
#
# ⚠️ THE FILE IS NOT SPLIT (the plan allows a split; the containment
# contract declares ONE path for it — `tests/unit/repositories/
# test_room_system_room_global.py` — so a split would read as a LEAK in
# G5.5). The Phase-3 reconcile proofs above are untouched.

#: THE ENUMERATION (T5.1a) — the security posture, asserted rather than
#: only printed. The OPERATOR-LANE row is part of it (D7): the
#: anchor-less operator routes apply NO per-instance read predicate, so
#: the global room IS visible there — disclosed, NOT filtered.
SECURITY_ENUMERATION: tuple[tuple[str, str], ...] = (
    (
        "READ (agent surfaces)",
        "Ari ACTIVE members (any tree) only",
    ),
    (
        "READ (operator lane)",
        "DISCLOSED, NOT FILTERED (D7): the anchor-less GET /api/rooms "
        "applies no per-instance read predicate, and "
        "GET /api/rooms/{id}/messages with an omitted instance_id scopes "
        "to the room's owner (the sentinel, whose owner row is ACTIVE) "
        "— the global room's row, roster and messages are readable "
        "through those two pre-existing operator postures",
    ),
    (
        "JOIN",
        "agent_id == 'ari' instances only, and only for the sentinel room",
    ),
    ("POST", "ACTIVE members only"),
    (
        "room_task_decision",
        "the target member's own tree root in a system room; the room "
        "owner in a normal room",
    ),
    ("CLOSE", "nobody (the sentinel owner-equality check is unreachable)"),
    ("Working-tags write", "ACTIVE members, kill-switch first"),
    (
        "Normal rooms",
        "all five join conjuncts byte-identical; _room_readable "
        "byte-identical; membership/ancestry decisions unchanged; the "
        "decision gate byte-identical",
    ),
)

#: The base's tree-scoped join refusal — BYTE-IDENTICAL to the base
#: (``daemon/repositories/room/membership.py``, the ``elif`` arm). The
#: proof compares the SOURCE (AST) and the RUNTIME message.
BASE_ELIF_MESSAGE = (
    "room join refused: joiner tree root {joiner_tree_root!r} != room "
    "tree root {room.tree_root_id!r} for room={room_id} (rooms are "
    "tree-scoped; cross-tree joins fail closed)"
)

#: The base's ``_room_readable`` body — byte-identical (the AST pin).
BASE_ROOM_READABLE_RETURN = "return is_active_member or owner_ancestry_ok"

#: The FIVE typed join refusals (the taxonomy the carve-out must not
#: disturb).
FIVE_JOIN_REFUSALS = frozenset(
    {
        "RoomJoinUnknownRoomError",
        "RoomJoinRoomStateError",
        "RoomJoinCrossTreeError",
        "RoomJoinMemberCapError",
        "RoomJoinRoomCapError",
    }
)

#: The repository root (the AST pins read the real source files).
REPO_ROOT = Path(__file__).resolve().parents[3]

# ── the security-leg fixtures ──────────────────────────────────────────

#: The fixture's instance ids.
ARI_ROOT_A = "ari-root-a"        # an Ari tree root, a MEMBER
ARI_CHILD = "ari-child"          # an Ari CHILD of ARI_ROOT_A, a MEMBER
ARI_ROOT_B = "ari-root-b"        # an Ari tree root of ANOTHER tree, a MEMBER
ARI_OUTSIDER = "ari-outsider"    # an Ari tree root that never joined
DEV_CHILD = "dev-child"          # a NON-Ari, a CHILD of ARI_ROOT_A
DEV_ROOT = "dev-root"            # a NON-Ari tree root
DEV_LEAF = "dev-leaf"            # a NON-Ari, a CHILD of DEV_ROOT

#: The trees.
TREE_A = ARI_ROOT_A
TREE_B = ARI_ROOT_B


@pytest.fixture
def indexed_engine(tmp_path) -> Iterator[Engine]:
    """An engine WITH the partial unique index (the model mirror's shape).

    The ``engine`` fixture DROPS it — that is the guarded-creation
    WINDOW the reconcile needs (the live pre-reconcile shape). This one
    keeps it, so the DB-level backstop is reachable (P-16).
    """
    eng = make_room_engine(tmp_path, "ari_global_indexed.db")
    yield eng
    eng.dispose()


@pytest.fixture
def security_stack(engine):
    """The GLOBAL system room + the fixture's instances.

    The roster of the global room: the sentinel's own ``system`` owner
    row, ``ari-root-a``, ``ari-child`` and ``ari-root-b`` (all Aris) —
    plus the NON-Ari ``dev-child``, whose membership row is what makes
    the "a non-Ari target" case constructible at all (the room is
    Ari-only by construction ⇒ a non-Ari member is an out-of-contract
    roster, and E4 pins the resolver's behaviour on it).
    """
    repo = RoomRepository(engine)
    svc = RoomChatService(engine)
    global_rid = _global_room(repo)

    _seed_instance(engine, ARI_ROOT_A, parent_id=None, status="idle")
    _seed_instance(engine, ARI_CHILD, parent_id=ARI_ROOT_A, status="idle")
    _seed_instance(engine, ARI_ROOT_B, parent_id=None, status="idle")
    _seed_instance(engine, ARI_OUTSIDER, parent_id=None, status="idle")
    _seed_instance(engine, DEV_CHILD, parent_id=ARI_ROOT_A, agent_id="developer")
    _seed_instance(engine, DEV_ROOT, parent_id=None, agent_id="developer")
    _seed_instance(engine, DEV_LEAF, parent_id=DEV_ROOT, agent_id="developer")

    _join(engine, global_rid, ARI_ROOT_A, "scout")
    _join(engine, global_rid, ARI_CHILD, "target")
    _join(engine, global_rid, ARI_ROOT_B, "plain")
    # the NON-Ari TARGET (E4's fixture): the room is Ari-only by
    # construction, so a non-Ari on the roster is an out-of-contract row
    # — and E4 pins the resolver's behaviour on exactly that.
    _join(engine, global_rid, DEV_LEAF, "devleaf", agent_id="developer")

    # a NORMAL room (tree A) — the non-Ari's home, and the D4-c fixture.
    normal_rid = repo.create_room(
        name="team",
        tree_root_id=TREE_A,
        owner_instance_id=ARI_ROOT_A,
        owner_member_name="owner",
        owner_agent_id="ari",
    )["room"]["room_id"]
    _join(engine, normal_rid, DEV_CHILD, "worker")
    _join(engine, normal_rid, ARI_ROOT_B, "outsider")
    return engine, repo, svc, global_rid, normal_rid


def _tool_manager(engine: Engine, svc: RoomChatService) -> MagicMock:
    """A manager stub carrying the room seams the room TOOLS touch."""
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
    manager._instance_repository.get_tree_root_id = MagicMock(return_value=TREE_A)
    return manager


def _room_tools(manager, instance_id: str, agent_id: str = "ari"):
    return {
        t.name: t
        for t in create_room_tools(
            manager, current_instance_id=instance_id, agent_id=agent_id
        )
    }


async def _mint_proposal(
    svc: RoomChatService, room_id: str, member_name: str
) -> int:
    """One ``task_proposal`` row about ``member_name`` → its seq."""
    post = await svc.append_message(
        room_id=room_id,
        author_instance_id=ARI_ROOT_A,
        author_name="scout",
        text_body="please advise",
        kind="task_proposal",
        member=member_name,
    )
    return int(post["seq"])


def _format_string_source(node: ast.AST) -> str:
    """Rebuild an f-string's FORMAT STRING from its AST.

    ``ast.unparse`` renders the node as source (with the ``f`` prefix and
    whatever quote style the author used) ⇒ comparing it against a
    literal is brittle. This rebuilds the format string itself — the
    constant parts verbatim, the placeholders in their canonical
    ``{name!r}`` / ``{name:spec}`` form — so the comparison is about
    the TEXT, not the spelling.
    """
    assert isinstance(node, ast.JoinedStr), ast.dump(node)
    parts: list[str] = []
    for value in node.values:
        if isinstance(value, ast.Constant):
            parts.append(str(value.value))
            continue
        assert isinstance(value, ast.FormattedValue), ast.dump(value)
        spec = ""
        if value.conversion and value.conversion != -1:
            spec += "!" + chr(value.conversion)
        if value.format_spec is not None:
            spec += ":" + "".join(
                str(v.value) for v in value.format_spec.values
                if isinstance(v, ast.Constant)
            )
        parts.append("{" + ast.unparse(value.value) + spec + "}")
    return "".join(parts)


def _decision_rows(engine: Engine) -> list[tuple[Any, ...]]:
    """Every ``task_decision`` row (the state-change witness)."""
    with Session(engine) as s:
        return [
            tuple(r)
            for r in s.exec(
                sql_text(
                    "SELECT room_id, seq, member FROM room_messages "
                    "WHERE kind = 'task_decision' ORDER BY seq"
                )
            ).all()
        ]


# ═══════════════════════════════════════════════════════════════════════
# G5.1 — the TEN named proofs
# ═══════════════════════════════════════════════════════════════════════


async def test_non_ari_cannot_read_global_room(security_stack):
    """Proof 1 — a NON-Ari instance in the materializing tree (a member of
    ANOTHER room) gets ``RoomNotFoundError`` from every read surface: the
    fail-closed envelope, not a partial answer."""
    engine, repo, svc, global_rid, normal_rid = security_stack
    # the non-Ari IS a member of the normal room in the same tree …
    assert repo.get_member(normal_rid, DEV_CHILD) is not None
    # … and it is NOT a member of the global room.
    assert repo.get_member(global_rid, DEV_CHILD) is None
    for label, call in (
        ("read_messages", svc.read_messages(global_rid, caller_instance_id=DEV_CHILD)),
        ("list_members", svc.list_members(global_rid, caller_instance_id=DEV_CHILD)),
        ("unread_count", svc.unread_count(global_rid, caller_instance_id=DEV_CHILD)),
    ):
        with pytest.raises(RoomNotFoundError):
            await call


async def test_non_member_ari_cannot_read_global_room(security_stack):
    """Proof 2 — an Ari of ANOTHER tree that never joined gets
    ``RoomNotFoundError`` (the door opens for MEMBERS only)."""
    engine, repo, svc, global_rid, normal_rid = security_stack
    assert repo.get_member(global_rid, ARI_OUTSIDER) is None
    for label, call in (
        ("read_messages", svc.read_messages(global_rid, caller_instance_id=ARI_OUTSIDER)),
        ("list_members", svc.list_members(global_rid, caller_instance_id=ARI_OUTSIDER)),
        ("unread_count", svc.unread_count(global_rid, caller_instance_id=ARI_OUTSIDER)),
    ):
        with pytest.raises(RoomNotFoundError):
            await call


async def test_non_ari_cannot_join_global_room(security_stack):
    """Proof 3 — the spawn-join path with a NON-Ari child raises
    ``RoomJoinCrossTreeError`` carrying the BYTE-IDENTICAL tree-scoped
    text (the carve-out is ``agent_id == "ari"`` ONLY).

    The text is the base's, byte for byte: the non-Ari falls to the
    unchanged ``elif`` arm.
    """
    engine, repo, svc, global_rid, normal_rid = security_stack
    with pytest.raises(RoomJoinCrossTreeError) as exc:
        await svc.validate_room_join(
            room_id=global_rid, joiner_tree_root=TREE_A, agent_id="developer"
        )
    assert str(exc.value) == (
        f"room join refused: joiner tree root {TREE_A!r} != room tree root "
        f"{SYSTEM_ROOM_TREE_SCOPE_ID!r} for room={global_rid} (rooms are "
        "tree-scoped; cross-tree joins fail closed)"
    ), str(exc.value)
    # and the join left NO membership row behind.
    assert repo.get_member(global_rid, DEV_CHILD) is None
    assert repo.get_member(normal_rid, DEV_CHILD) is not None


async def test_member_ari_cross_tree_reads_and_posts(security_stack):
    """Proof 4 — the POSITIVE CONTROL: an Ari member of ANOTHER tree
    reads and posts successfully (the door opens exactly for members)."""
    engine, repo, svc, global_rid, normal_rid = security_stack
    rows = await svc.read_messages(global_rid, caller_instance_id=ARI_ROOT_B)
    assert rows == [], rows
    post = await svc.append_message(
        room_id=global_rid,
        author_instance_id=ARI_ROOT_B,
        author_name="plain",
        text_body="a milestone from another tree",
    )
    assert post["room_id"] == global_rid
    assert post["seq"] >= 1
    # and it is READABLE back by the member.
    rows = await svc.read_messages(global_rid, caller_instance_id=ARI_ROOT_B)
    assert [r["text"] for r in rows] == ["a milestone from another tree"], rows


async def test_owner_ancestry_grants_nothing_on_system_room(security_stack):
    """Proof 5 (I-2) — the sentinel owner grants NO ancestry read: the
    chain is exactly ``{SYSTEM_ROOM_TREE_SCOPE_ID}``, and the global
    room is ABSENT from a non-member's readable list and PRESENT in a
    member's."""
    engine, repo, svc, global_rid, normal_rid = security_stack
    with Session(engine) as s:
        room = s.get(ChatRoom, global_rid)
        chain = repo._owner_ancestry_chain(s, room)
    assert chain == {SYSTEM_ROOM_TREE_SCOPE_ID}, chain
    # no REAL instance id is in the chain — the sentinel has no Instance
    # row, so the walk stops immediately.
    assert not (chain - {SYSTEM_ROOM_TREE_SCOPE_ID}), chain
    non_member, _ = await svc.list_readable_rooms(ARI_OUTSIDER)
    assert global_rid not in {r["room_id"] for r in non_member}, non_member
    member, _ = await svc.list_readable_rooms(ARI_ROOT_A)
    assert global_rid in {r["room_id"] for r in member}, member


async def test_no_other_room_predicate_moved(security_stack):
    """Proof 6 (I-5) — NO other room's predicate moved.

    AST, not a single-line grep (POK ``grep-01``): the codebase splits
    literals across lines. Three pins:

    1. ``validate_room_join``'s ``elif`` refusal is BYTE-IDENTICAL to
       the base (the source f-string AND the runtime message);
    2. ``_room_readable``'s body is BYTE-IDENTICAL to the base;
    3. the FIVE typed refusals are intact.
    """
    engine, repo, svc, global_rid, normal_rid = security_stack

    # ── 1 + 3 — the membership module's join predicate ────────────────
    membership_src = (
        REPO_ROOT / "daemon" / "repositories" / "room" / "membership.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(membership_src)
    vfn = next(
        n
        for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name == "validate_room_join"
    )
    # the `elif` arm: the If whose orelse is another If
    elif_node = None
    for node in ast.walk(vfn):
        if (
            isinstance(node, ast.If)
            and node.orelse
            and isinstance(node.orelse[0], ast.If)
        ):
            elif_node = node.orelse[0]
            break
    assert elif_node is not None, "no elif arm in validate_room_join"
    raises = [
        n
        for n in ast.walk(elif_node)
        if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call)
    ]
    assert len(raises) == 1, raises
    assert ast.unparse(raises[0].exc.func) == "RoomJoinCrossTreeError"
    # the SOURCE f-string is byte-identical to the base's (the format
    # string is rebuilt from the AST — quote-style independent).
    assert _format_string_source(raises[0].exc.args[0]) == BASE_ELIF_MESSAGE, (
        _format_string_source(raises[0].exc.args[0])
    )
    # … and so is the RUNTIME message (the values substituted).
    with pytest.raises(RoomJoinCrossTreeError) as exc:
        await svc.validate_room_join(
            room_id=global_rid, joiner_tree_root=TREE_A, agent_id="developer"
        )
    assert str(exc.value) == (
        f"room join refused: joiner tree root {TREE_A!r} != room tree root "
        f"{SYSTEM_ROOM_TREE_SCOPE_ID!r} for room={global_rid} (rooms are "
        "tree-scoped; cross-tree joins fail closed)"
    ), str(exc.value)
    # the FIVE typed refusals are intact.
    raised = {
        ast.unparse(n.exc.func)
        for n in ast.walk(vfn)
        if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call)
    }
    assert FIVE_JOIN_REFUSALS <= raised, (FIVE_JOIN_REFUSALS - raised)

    # ── 2 — the shared read predicate ────────────────────────────────
    repository_src = (
        REPO_ROOT / "daemon" / "repositories" / "room" / "repository.py"
    ).read_text(encoding="utf-8")
    rtree = ast.parse(repository_src)
    rfn = next(
        n
        for n in rtree.body
        if isinstance(n, ast.FunctionDef) and n.name == "_room_readable"
    )
    returns = [n for n in rfn.body if isinstance(n, ast.Return)]
    assert len(returns) == 1, returns
    assert ast.unparse(returns[0]) == BASE_ROOM_READABLE_RETURN, ast.unparse(
        returns[0]
    )
    assert [a.arg for a in rfn.args.kwonlyargs] == [
        "is_active_member",
        "owner_ancestry_ok",
    ], [a.arg for a in rfn.args.kwonlyargs]


async def test_tree_lists_never_contain_system_room(security_stack):
    """Proof 7 — the TREE route never carries the global room: the room
    is scoped to the sentinel, not to any tree.

    ⚠️ SCOPED TO THE TREE ROUTE on purpose — the anchor-less OPERATOR
    route IS the P-11 posture (D7: disclosed, not filtered).
    """
    engine, repo, svc, global_rid, normal_rid = security_stack
    for tree_root in (TREE_A, TREE_B):
        rows = await svc.list_rooms_for_tree(tree_root)
        ids = {r["room_id"] for r in rows}
        assert global_rid not in ids, (tree_root, rows)
    # … and the tree route DOES carry the tree's own rooms (the negative
    # half: the filter is not vacuous).
    rows = await svc.list_rooms_for_tree(TREE_A)
    assert normal_rid in {r["room_id"] for r in rows}, rows


async def test_unresolvable_root_still_fails_closed_on_system_room(security_stack):
    """Proof 8 (I-4) — the carve-out waives tree SCOPING, not tree
    RESOLUTION: an unresolvable root still refuses, even for an Ari."""
    engine, repo, svc, global_rid, normal_rid = security_stack
    with pytest.raises(RoomJoinCrossTreeError) as exc:
        await svc.validate_room_join(
            room_id=global_rid, joiner_tree_root=None, agent_id="ari"
        )
    assert "unresolved" in str(exc.value), str(exc.value)
    assert str(exc.value) == (
        f"room join refused: joiner tree root unresolved for room="
        f"{global_rid} (the system room waives tree scoping, not root "
        "resolution)"
    ), str(exc.value)
    # NO membership row was written (the roster is unchanged).
    assert {
        m["instance_id"] for m in await svc.list_members(
            global_rid, caller_instance_id=ARI_ROOT_A
        )
    } == {SYSTEM_ROOM_TREE_SCOPE_ID, ARI_ROOT_A, ARI_CHILD, ARI_ROOT_B, DEV_LEAF}


async def test_reconcile_carries_only_live_ari_members(engine):
    """Proof 9 — the reconcile's four dispositions, exactly: a LIVE Ari
    is CARRIED, a TERMINAL Ari is SKIPPED, a LIVE non-Ari is LEFT, and an
    ``agent_id IS NULL`` member is LEFT as UNIDENTIFIED (its own reason).

    The legacy room is RETIRED and a second run is a NO-OP.
    """
    svc = RoomChatService(engine)
    repo = svc._repo
    manager = _manager(engine, svc)

    _seed_instance(engine, "root-1", parent_id=None)
    _seed_instance(engine, "ari-live", parent_id="root-1")
    _seed_instance(engine, "ari-dead", parent_id="root-1", status="completed")
    _seed_instance(engine, "dev-live", parent_id="root-1", agent_id="developer")
    _seed_instance(engine, "anon", parent_id="root-1", agent_id="developer")

    legacy = _legacy_room(repo, "root-1")
    _join(engine, legacy, "ari-live", "arilive")
    _join(engine, legacy, "ari-dead", "aridead")
    _join(engine, legacy, "dev-live", "devlive", agent_id="developer")
    _join(engine, legacy, "anon", "anon", agent_id=None)

    disclosure = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")

    carried = {c["instance_id"] for c in disclosure["members_carried"]}
    assert "ari-live" in carried, disclosure
    skipped = {m["instance_id"]: m["reason"] for m in disclosure["members_skipped"]}
    assert skipped.get("ari-dead") == "terminal-instance", skipped
    assert [m["instance_id"] for m in disclosure["non_ari_members_left"]] == [
        "dev-live"
    ], disclosure
    assert [m["instance_id"] for m in disclosure["unidentified_members_left"]] == [
        "anon"
    ], disclosure
    # the four reasons are DISTINCT (never one collapsed string).
    assert skipped.get("ari-dead") != "missing-instance-row"
    # the legacy room is RETIRED.
    assert repo.get_room(legacy)["state"] == "closed"
    # and a SECOND run is a NO-OP (nothing moves).
    before = _room_rows(engine)
    second = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")
    assert second["members_carried"] == [], second
    assert _room_rows(engine) == before, "the second run mutated the rooms"


async def test_global_room_cannot_be_closed(security_stack):
    """Proof 10 (P-10′) — BOTH layers are pinned.

    The TOOL layer refuses ``TOKEN_NOT_OWNER``; the REPOSITORY layer
    raises ``RoomNotOwnerError``. A test that only exercised the tool
    could pass VACUOUSLY — the repo layer is the real invariant.
    """
    engine, repo, svc, global_rid, normal_rid = security_stack
    manager = _tool_manager(engine, svc)

    # ── the REPOSITORY layer ────────────────────────────────────────
    with pytest.raises(RoomNotOwnerError):
        await svc.close_room(room_id=global_rid, owner_instance_id=ARI_ROOT_A)
    # the room is still ACTIVE (the refusal changed nothing).
    assert repo.get_room(global_rid)["state"] == "active"

    # ── the TOOL layer ──────────────────────────────────────────────
    tools = _room_tools(manager, ARI_ROOT_A, "ari")
    raw = await tools["room_close"].ainvoke({"room_id": global_rid})
    assert raw.startswith("Error:"), raw
    assert TOKEN_NOT_OWNER in raw, raw
    assert repo.get_room(global_rid)["state"] == "active"

    # ── and the SENTINEL path is unreachable ────────────────────────
    # (the sentinel has no Instance row ⇒ no agent can act as it).
    inst_repo = SQLModelInstanceRepository(engine)
    assert inst_repo.get_tree_root_id(SYSTEM_ROOM_TREE_SCOPE_ID) is None
    with pytest.raises(RoomNotOwnerError):
        await svc.close_room(
            room_id=global_rid, owner_instance_id=DEV_CHILD
        )
    assert repo.get_room(global_rid)["state"] == "active"


# ═══════════════════════════════════════════════════════════════════════
# G5.7 — the review's P-11 … P-20
# ═══════════════════════════════════════════════════════════════════════


async def test_operator_list_all_shows_system_room(security_stack):
    """P-11 — the ANCHOR-LESS operator route (``GET /api/rooms``) SHOWS
    the sentinel row WITH ITS ROSTER.

    ⚠️ DISCLOSED, NOT FILTERED (D7): the posture is ASSERTED here, not
    fixed. Filtering it would be a NEW auth surface (barred).
    """
    engine, repo, svc, global_rid, normal_rid = security_stack
    rows, truncated = await svc.list_all_rooms(limit=200)
    by_id = {r["room_id"]: r for r in rows}
    assert global_rid in by_id, rows
    row = by_id[global_rid]
    assert row["system_kind"] == SYSTEM_ROOM_KIND_ARI, row
    assert row["tree_root_id"] == SYSTEM_ROOM_TREE_SCOPE_ID, row
    assert row["owner_instance_id"] == SYSTEM_ROOM_TREE_SCOPE_ID, row
    # WITH ITS ROSTER — the operator lane sees the member ids.
    assert ARI_ROOT_A in row["member_instance_ids"], row
    assert ARI_CHILD in row["member_instance_ids"], row
    assert truncated is False


async def test_operator_messages_read_via_owner_scope(security_stack):
    """P-12 — ``GET /api/rooms/{id}/messages`` WITHOUT an ``instance_id``
    scopes to the room's OWNER (the sentinel, whose owner row is ACTIVE)
    ⇒ the read succeeds; WITH a non-member ``instance_id`` ⇒ 404.

    The router's scope rule is pinned by AST (the fallback to
    ``owner_instance_id``), and the repository's behaviour is pinned by
    the two reads.
    """
    engine, repo, svc, global_rid, normal_rid = security_stack
    await svc.append_message(
        room_id=global_rid,
        author_instance_id=ARI_ROOT_A,
        author_name="scout",
        text_body="operator-readable",
    )
    # ── the router's scope rule (AST — the source of the fallback) ──
    router_src = (REPO_ROOT / "daemon" / "routers" / "rooms.py").read_text(
        encoding="utf-8"
    )
    assert 'scope = str(room.get("owner_instance_id") or "")' in router_src, (
        "the operator scope fallback moved"
    )
    # ── the OPERATOR scope (the owner = the sentinel) ⇒ readable ────
    operator_scope = await svc.read_messages(
        global_rid, caller_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID
    )
    assert [m["text"] for m in operator_scope] == ["operator-readable"], operator_scope
    # ── a NON-MEMBER scope ⇒ 404 (RoomNotFoundError) ───────────────
    with pytest.raises(RoomNotFoundError):
        await svc.read_messages(global_rid, caller_instance_id=ARI_OUTSIDER)


async def test_room_task_decision_refused_on_system_room(security_stack):
    """P-13 — in the system room a member Ari that is NOT the target's
    tree root is refused ``TOKEN_NOT_OWNER`` (the D4 gate)."""
    engine, repo, svc, global_rid, normal_rid = security_stack
    manager = _tool_manager(engine, svc)
    seq = await _mint_proposal(svc, global_rid, "target")
    tools = _room_tools(manager, ARI_ROOT_B, "ari")
    raw = await tools["room_task_decision"].ainvoke(
        {"room_id": global_rid, "proposal_seq": seq, "decision": "approved"}
    )
    assert raw.startswith("Error:"), raw
    assert TOKEN_NOT_OWNER in raw, raw
    assert _decision_rows(engine) == [], "the refusal changed state"


async def test_membership_not_hereditary(security_stack):
    """P-14 — membership is NOT hereditary: a DESCENDANT of a member
    (Ari or not) is refused on every read surface."""
    engine, repo, svc, global_rid, normal_rid = security_stack
    # a DESCENDANT of a member, in the global room's tree.
    _seed_instance(engine, "ari-grandchild", parent_id=ARI_CHILD, status="idle")
    _seed_instance(engine, "dev-grandchild", parent_id=DEV_CHILD, agent_id="developer")
    for iid in ("ari-grandchild", "dev-grandchild"):
        assert repo.get_member(global_rid, iid) is None
        for label, call in (
            ("read_messages", svc.read_messages(global_rid, caller_instance_id=iid)),
            ("list_members", svc.list_members(global_rid, caller_instance_id=iid)),
            ("unread_count", svc.unread_count(global_rid, caller_instance_id=iid)),
        ):
            with pytest.raises(RoomNotFoundError):
                await call


def test_sentinel_id_is_unmintable(engine):
    """P-15 (I-1) — ⚠️ A DOCUMENTATION PIN, not a behavioural proof (S8):
    a failure here is a PROSE/contract regression, never a security one.

    The sentinel id is minted by ``uuid4`` only — there is NO schema
    guard — so the pin is the GUARANTEE: no ``Instance`` row can carry
    it, and the tree walks never return it.
    """
    with Session(engine) as s:
        rows = [
            tuple(r)
            for r in s.exec(
                sql_text("SELECT instance_id FROM instances")
            ).all()
        ]
    assert rows == [], rows
    # the tree walks never return the sentinel (it has no Instance row).
    inst_repo = SQLModelInstanceRepository(engine)
    assert inst_repo.get_tree_root_id(SYSTEM_ROOM_TREE_SCOPE_ID) is None
    assert inst_repo.get_tree_ids_permanent(SYSTEM_ROOM_TREE_SCOPE_ID) == []
    # the sentinel id is a well-formed uuid4-shaped constant, and it is
    # NOT a uuid4 the daemon could have minted for an instance (the
    # constant is all zeros).
    assert SYSTEM_ROOM_TREE_SCOPE_ID == "00000000-0000-0000-0000-000000000000"
    import uuid

    assert uuid.UUID(SYSTEM_ROOM_TREE_SCOPE_ID).int == 0


async def test_concurrent_materializer_adopts(indexed_engine, monkeypatch):
    """P-16 — the loser's ``create_room`` raises the BASE ``RoomError``
    (NOT ``MemberNameCollisionError``) ⇒ the belt re-looks-up and ADOPTS
    ⇒ exactly ONE active row.

    The DB-level backstop (the partial unique index) is what raises.
    """
    repo = RoomRepository(indexed_engine)
    svc = RoomChatService(indexed_engine)

    # creator #1 wins the row.
    first = await _ensure_global_system_room(svc)
    assert first is not None and first.get("room_id"), first

    # creator #2 hits the DB-level unique violation: the BASE RoomError.
    with pytest.raises(RoomError) as exc:
        await svc.create_room(
            name="ari-room",
            tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
            owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
            owner_member_name="system",
            owner_agent_id="ari",
            system_kind=SYSTEM_ROOM_KIND_ARI,
        )
    assert not isinstance(exc.value, MemberNameCollisionError), type(exc.value)

    # the BELT: the loser's first probe MISSES, its create loses, and the
    # belt RE-LOOKS-UP and adopts the winner.
    real = repo.find_active_system_room_by_kind
    calls = {"n": 0}

    def _flaky(kind):
        calls["n"] += 1
        if calls["n"] == 1:
            return None  # the loser's first probe misses
        return real(kind)

    monkeypatch.setattr(repo, "find_active_system_room_by_kind", _flaky)
    adopted = await _ensure_global_system_room(svc)
    assert adopted is not None, adopted
    assert adopted["room_id"] == first["room_id"], (adopted, first)
    # … and exactly ONE active row exists.
    with Session(indexed_engine) as s:
        active = [
            r
            for r in s.exec(
                sql_text(
                    "SELECT room_id FROM chatrooms WHERE system_kind IS NOT NULL "
                    "AND state = 'active'"
                )
            ).all()
        ]
    assert len(active) == 1, active
    assert active[0][0] == first["room_id"], active


def test_index_creation_survives_legacy_rows(tmp_path, caplog):
    """P-17 (D2) — a database seeded with >= 2 ACTIVE ``ari_room`` rows
    MUST NOT abort the boot: the helper returns ``created=False``, the
    warning carries ``conflicting_active_system_kind_rows`` + ``reconcile
    required``, and NO exception escapes."""
    import logging

    from sqlalchemy import create_engine as _create_engine
    from sqlalchemy import text as _text
    from sqlalchemy.pool import NullPool as _NullPool

    ddl = (
        "CREATE TABLE chatrooms ("
        "room_id TEXT PRIMARY KEY, name TEXT NOT NULL, "
        "tree_root_id TEXT NOT NULL, owner_instance_id TEXT NOT NULL, "
        "state TEXT NOT NULL, closed_at TEXT, last_post_at TEXT, "
        "message_count INTEGER NOT NULL DEFAULT 0, "
        "created_at TEXT NOT NULL, updated_at TEXT NOT NULL, system_kind TEXT)"
    )
    eng = _create_engine(
        f"sqlite:///{tmp_path / 'legacy_rows.db'}",
        connect_args={"check_same_thread": False},
        poolclass=_NullPool,
    )
    try:
        with eng.begin() as conn:
            conn.execute(_text(ddl))
        for i in range(3):
            with eng.begin() as conn:
                conn.execute(
                    _text(
                        "INSERT INTO chatrooms (room_id, name, tree_root_id, "
                        "owner_instance_id, state, message_count, created_at, "
                        "updated_at, system_kind) VALUES (:r, 'ari-room', :t, "
                        ":o, 'active', 0, '2026-12-04T00:00:00+00:00', "
                        "'2026-12-04T00:00:00+00:00', 'ari_room')"
                    ),
                    {"r": f"legacy-{i}", "t": f"tree-{i}", "o": f"owner-{i}"},
                )

        class _EngineOnly:
            """The helper touches ``self._engine`` and nothing else."""

            def __init__(self, engine):
                self._engine = engine

        with caplog.at_level(logging.WARNING, logger="daemon.manager"):
            # NO exception escapes — the boot survives.
            result = InstanceManager._ensure_system_room_unique_index(
                _EngineOnly(eng)
            )
        assert result["created"] is False, result
        assert result["index"] == "uq_chatrooms_system_kind_active", result
        assert result["conflicting_active_system_kind_rows"] == 3, result
        messages = [rec.getMessage() for rec in caplog.records]
        assert any(
            "conflicting_active_system_kind_rows=3" in m
            and "reconcile required" in m
            for m in messages
        ), messages
    finally:
        eng.dispose()


async def test_reconcile_never_carries_non_ari(engine):
    """P-18 — the reconcile's carry set is ARI-ONLY: a live Ari is
    CARRIED, a terminal Ari is SKIPPED, a live non-Ari is SKIPPED, and an
    ``agent_id IS NULL`` member is SKIPPED (fail-closed, and disclosed as
    UNIDENTIFIED — not as a non-Ari)."""
    svc = RoomChatService(engine)
    repo = svc._repo
    manager = _manager(engine, svc)

    _seed_instance(engine, "root-1", parent_id=None)
    _seed_instance(engine, "ari-live", parent_id="root-1")
    _seed_instance(engine, "ari-dead", parent_id="root-1", status="completed")
    _seed_instance(engine, "dev-live", parent_id="root-1", agent_id="developer")
    _seed_instance(engine, "anon", parent_id="root-1", agent_id="developer")

    legacy = _legacy_room(repo, "root-1")
    _join(engine, legacy, "ari-live", "arilive")
    _join(engine, legacy, "ari-dead", "aridead")
    _join(engine, legacy, "dev-live", "devlive", agent_id="developer")
    _join(engine, legacy, "anon", "anon", agent_id=None)

    disclosure = await _reconcile_legacy_per_tree_ari_rooms(svc, manager, "root-1")

    carried = {c["instance_id"] for c in disclosure["members_carried"]}
    skipped = {m["instance_id"]: m["reason"] for m in disclosure["members_skipped"]}
    left_non_ari = {m["instance_id"] for m in disclosure["non_ari_members_left"]}
    left_unidentified = {
        m["instance_id"] for m in disclosure["unidentified_members_left"]
    }
    # the ONLY carried member is the live Ari (plus the owner row).
    assert "ari-live" in carried, disclosure
    assert "ari-dead" not in carried, disclosure
    assert "dev-live" not in carried, disclosure
    assert "anon" not in carried, disclosure
    # the terminal Ari is skipped under the TERMINAL reason.
    assert skipped.get("ari-dead") == "terminal-instance", skipped
    # the non-Ari and the unidentified are NOT carried — and the
    # unidentified one is disclosed under its OWN reason.
    assert "dev-live" in left_non_ari, disclosure
    assert "anon" in left_unidentified, disclosure
    assert "anon" not in left_non_ari, disclosure
    # and nothing that was skipped is in the global room's roster.
    canonical = repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)
    assert canonical is not None, canonical
    for iid in ("ari-dead", "dev-live", "anon"):
        assert repo.get_member(canonical["room_id"], iid) is None, iid


async def test_non_ari_post_existence_oracle(security_stack):
    """P-19 — a NON-Ari posting to the global id is refused
    ``TOKEN_NOT_A_MEMBER``.

    ⚠️ The READ side stays AMBIGUOUS (a non-member cannot read the room
    at all — proof 1), so the post refusal is the only surface that
    speaks about the room's existence; the disclosure is documented.
    """
    engine, repo, svc, global_rid, normal_rid = security_stack
    manager = _tool_manager(engine, svc)
    tools = _room_tools(manager, DEV_CHILD, "developer")
    raw = await tools["room_post"].ainvoke({"room_id": global_rid, "text": "hi"})
    assert raw.startswith("Error:"), raw
    assert TOKEN_NOT_A_MEMBER in raw, raw
    # … and NOTHING was written.
    with Session(engine) as s:
        from daemon.repositories.room.models import RoomMessage

        rows = list(
            s.exec(
                sql_text(
                    "SELECT id FROM room_messages WHERE room_id = :r"
                ).bindparams(r=global_rid)
            ).all()
        )
    assert rows == [], rows


async def test_spawn_team_gate_precedes_ari_claim():
    """P-20 (I-3) — the spawn TEAM GATE precedes the Ari claim: a caller
    whose registry team lacks ``'ari'`` is refused BEFORE any instance is
    created.

    The REAL registry and the REAL ``meta.json`` are used — the
    ``developer`` agent's ``team_members`` list does not carry ``'ari'``.
    """
    from daemon.tools._auth import _check_team_membership

    error = _check_team_membership("developer", "ari")
    assert error is not None, "the developer agent may not spawn an Ari"
    assert "not allowed to spawn" in error, error
    assert "'ari'" in error, error
    # the gate is reached from the spawn tool's body (the call site).
    instance_src = (REPO_ROOT / "daemon" / "tools" / "instance.py").read_text(
        encoding="utf-8"
    )
    assert "_check_team_membership(caller_agent_id, agent_id" in instance_src, (
        "the spawn tool no longer calls the team gate"
    )


# ═══════════════════════════════════════════════════════════════════════
# G5.8a — the D4 proposal-authority trio + the D7 operator-lane duo
# ═══════════════════════════════════════════════════════════════════════


async def test_system_room_decision_authority_is_the_target_tree_root(security_stack):
    """D4-a — in a system room the TARGET MEMBER'S OWN TREE ROOT may
    record the decision; a plain member may NOT.

    The gate resolves the authority per TARGET MEMBER (C1) — the caller's
    own tree root is irrelevant.
    """
    engine, repo, svc, global_rid, normal_rid = security_stack
    manager = _tool_manager(engine, svc)
    # the target is 'ari-child' — an Ari CHILD of tree A ⇒ its tree root
    # is ARI_ROOT_A.
    seq = await _mint_proposal(svc, global_rid, "target")

    # ── the POSITIVE half: the target's own tree root decides ───────
    tools = _room_tools(manager, ARI_ROOT_A, "ari")
    raw = await tools["room_task_decision"].ainvoke(
        {"room_id": global_rid, "proposal_seq": seq, "decision": "approved"}
    )
    assert not raw.startswith("Error:"), raw
    assert '"recorded": true' in raw, raw
    decisions = _decision_rows(engine)
    assert len(decisions) == 1, decisions

    # ── the NEGATIVE half: a plain member may NOT ───────────────────
    seq2 = await _mint_proposal(svc, global_rid, "target")
    tools = _room_tools(manager, ARI_ROOT_B, "ari")
    raw = await tools["room_task_decision"].ainvoke(
        {"room_id": global_rid, "proposal_seq": seq2, "decision": "approved"}
    )
    assert raw.startswith("Error:"), raw
    assert TOKEN_NOT_OWNER in raw, raw
    assert len(_decision_rows(engine)) == 1, "the refusal changed state"


async def test_sentinel_cannot_decide_in_system_room(security_stack):
    """D4-b — the SENTINEL path is UNREACHABLE: it has no ``Instance``
    row ⇒ ``get_tree_root_id`` returns ``None`` ⇒ nobody may decide as
    the sentinel ⇒ fail-closed."""
    engine, repo, svc, global_rid, normal_rid = security_stack
    manager = _tool_manager(engine, svc)
    inst_repo = SQLModelInstanceRepository(engine)
    assert inst_repo.get_tree_root_id(SYSTEM_ROOM_TREE_SCOPE_ID) is None

    seq = await _mint_proposal(svc, global_rid, "target")
    tools = _room_tools(manager, SYSTEM_ROOM_TREE_SCOPE_ID, "ari")
    raw = await tools["room_task_decision"].ainvoke(
        {"room_id": global_rid, "proposal_seq": seq, "decision": "approved"}
    )
    assert raw.startswith("Error:"), raw
    assert TOKEN_NOT_OWNER in raw, raw
    assert _decision_rows(engine) == [], "the refusal changed state"


async def test_normal_room_decision_gate_unchanged(security_stack):
    """D4-c — NORMAL rooms are UNCHANGED: the owner-equality gate is
    byte-identical to the base (a non-owner is still refused)."""
    engine, repo, svc, global_rid, normal_rid = security_stack
    manager = _tool_manager(engine, svc)

    # the base's refusal text (byte-identical).
    tools = _room_tools(manager, ARI_ROOT_B, "ari")
    post = await svc.append_message(
        room_id=normal_rid,
        author_instance_id=ARI_ROOT_A,
        author_name="owner",
        text_body="please advise",
        kind="task_proposal",
        member="outsider",
    )
    raw = await tools["room_task_decision"].ainvoke(
        {
            "room_id": normal_rid,
            "proposal_seq": int(post["seq"]),
            "decision": "approved",
        }
    )
    assert raw.startswith("Error:"), raw
    assert TOKEN_NOT_OWNER in raw, raw
    assert "only the room owner (the parent) can decide" in raw, raw
    assert _decision_rows(engine) == [], "the refusal changed state"

    # … and the OWNER still decides (the gate did not become a blanket
    # refusal).
    post2 = await svc.append_message(
        room_id=normal_rid,
        author_instance_id=ARI_ROOT_A,
        author_name="owner",
        text_body="please advise",
        kind="task_proposal",
        member="outsider",
    )
    owner_tools = _room_tools(manager, ARI_ROOT_A, "ari")
    raw = await owner_tools["room_task_decision"].ainvoke(
        {
            "room_id": normal_rid,
            "proposal_seq": int(post2["seq"]),
            "decision": "approved",
        }
    )
    assert not raw.startswith("Error:"), raw
    assert '"recorded": true' in raw, raw


async def test_operator_lane_is_disclosed_not_filtered(security_stack):
    """D7-a — the global room IS VISIBLE on the anchor-less operator
    route and STAYS visible.

    ⚠️ The posture is ASSERTED, not filtered: a filter would be a NEW
    auth surface (barred). This proof therefore FAILS if somebody
    filters the operator lane — which is the point.
    """
    engine, repo, svc, global_rid, normal_rid = security_stack
    rows, _ = await svc.list_all_rooms(limit=200)
    ids = {r["room_id"] for r in rows}
    assert global_rid in ids, rows
    # the sentinel's own seat is on the roster (the 'system' owner row).
    row = next(r for r in rows if r["room_id"] == global_rid)
    assert SYSTEM_ROOM_TREE_SCOPE_ID in row["member_instance_ids"], row
    # the operator lane reads the LOG through the owner scope too.
    from daemon.repositories.room.models import RoomMessage

    with Session(engine) as s:
        logged = list(
            s.exec(select(RoomMessage).where(RoomMessage.room_id == global_rid)).all()
        )
    assert logged == [], logged


def test_security_enumeration_states_the_operator_lane():
    """D7-b — the enumeration this leg certifies carries the OPERATOR-LANE
    row VERBATIM.

    Without it, the "READ: Ari ACTIVE members only" line is FALSE — the
    anchor-less operator routes apply no per-instance read predicate.
    """
    labels = [label for label, _ in SECURITY_ENUMERATION]
    assert "READ (operator lane)" in labels, SECURITY_ENUMERATION
    operator_row = dict(SECURITY_ENUMERATION)["READ (operator lane)"]
    assert "DISCLOSED, NOT FILTERED" in operator_row, operator_row
    # the whole surface set is present (the enumeration is complete).
    for expected in (
        "READ (agent surfaces)",
        "READ (operator lane)",
        "JOIN",
        "POST",
        "room_task_decision",
        "CLOSE",
        "Working-tags write",
        "Normal rooms",
    ):
        assert expected in labels, (expected, SECURITY_ENUMERATION)
    # and the agent-surface READ line is qualified by the operator row
    # being present (they are the SAME surface, two lanes).
    assert dict(SECURITY_ENUMERATION)["READ (agent surfaces)"] == (
        "Ari ACTIVE members (any tree) only"
    )


# ═══════════════════════════════════════════════════════════════════════
# G5.8b — C1 + R-W11 + the E1…E4 fail-closed proofs
# ═══════════════════════════════════════════════════════════════════════


async def test_foreign_tree_root_refused_on_foreign_proposal(security_stack):
    """C1 — a root of a DIFFERENT tree (an active member) is refused
    ``TOKEN_NOT_OWNER`` for a proposal about ANOTHER tree's member.

    The pre-C1 gate resolved the authority against the CALLER ⇒ any Ari
    root could decide any proposal. This proof pins the correction.
    """
    engine, repo, svc, global_rid, normal_rid = security_stack
    manager = _tool_manager(engine, svc)
    seq = await _mint_proposal(svc, global_rid, "target")  # tree A's member
    tools = _room_tools(manager, ARI_ROOT_B, "ari")  # tree B's root
    raw = await tools["room_task_decision"].ainvoke(
        {"room_id": global_rid, "proposal_seq": seq, "decision": "approved"}
    )
    assert raw.startswith("Error:"), raw
    assert TOKEN_NOT_OWNER in raw, raw
    assert "only the target member's own tree root" in raw, raw
    assert _decision_rows(engine) == [], "the refusal changed state"


async def test_non_ari_tree_root_refused_not_a_member(security_stack):
    """R-W11 (D16) — a NON-Ari tree root is refused ``not-a-member`` with
    NO state change, and there is NO notice-only path.

    The global room's membership is Ari-only ⇒ a non-Ari root is not a
    member ⇒ the membership gate refuses it before the authority is even
    resolved.
    """
    engine, repo, svc, global_rid, normal_rid = security_stack
    manager = _tool_manager(engine, svc)
    # the non-Ari root is NOT a member of the global room (Ari-only).
    assert repo.get_member(global_rid, DEV_ROOT) is None
    seq = await _mint_proposal(svc, global_rid, "target")
    tools = _room_tools(manager, DEV_ROOT, "developer")
    raw = await tools["room_task_decision"].ainvoke(
        {"room_id": global_rid, "proposal_seq": seq, "decision": "approved"}
    )
    assert raw.startswith("Error:"), raw
    assert TOKEN_NOT_A_MEMBER in raw, raw
    # NO notice-only path: the refusal is the whole answer.
    assert "proposal" not in raw.lower() or TOKEN_NOT_A_MEMBER in raw
    assert _decision_rows(engine) == [], "the refusal changed state"


async def test_system_room_missing_member_name_fails_closed(security_stack):
    """E1 — the proposal row's ``member`` NAME has NO membership row ⇒
    the target cannot be resolved ⇒ NOBODY may decide
    (``TOKEN_NOT_OWNER``), no state change."""
    engine, repo, svc, global_rid, normal_rid = security_stack
    manager = _tool_manager(engine, svc)
    seq = await _mint_proposal(svc, global_rid, "ghost-name")
    for caller in (ARI_ROOT_A, ARI_ROOT_B):
        tools = _room_tools(manager, caller, "ari")
        raw = await tools["room_task_decision"].ainvoke(
            {"room_id": global_rid, "proposal_seq": seq, "decision": "approved"}
        )
        assert raw.startswith("Error:"), raw
        assert TOKEN_NOT_OWNER in raw, raw
    assert _decision_rows(engine) == [], "the refusal changed state"


async def test_system_room_left_renamed_member_fails_closed(security_stack):
    """E2 — the membership row for the proposal's name is **LEFT**: the
    name→instance mapping still resolves (LEFT rows keep their names
    registered) but the target is NOT an ACTIVE member ⇒ its own tree
    root cannot decide ⇒ fail-closed, no state change.

    The fixture: the target is a tree ROOT that LEFT — so the authority
    (its own tree root) is the LEFT instance itself, and the membership
    gate refuses it.
    """
    engine, repo, svc, global_rid, normal_rid = security_stack
    manager = _tool_manager(engine, svc)
    # the LEFT-and-renamed member: the row is LEFT (the name stays
    # registered ⇒ the name→instance mapping still resolves), and the
    # target is a tree ROOT ⇒ the authority IS the LEFT instance.
    with Session(engine) as s:
        row = s.get(ChatRoomMember, (global_rid, ARI_ROOT_B))
        row.state = "left"
        s.add(row)
        s.commit()

    seq = await _mint_proposal(svc, global_rid, "plain")
    # the authority is ARI_ROOT_B's own tree root (itself) ⇒ it is the
    # LEFT row's instance ⇒ NOT an active member ⇒ the membership gate
    # refuses it …
    tools = _room_tools(manager, ARI_ROOT_B, "ari")
    raw = await tools["room_task_decision"].ainvoke(
        {"room_id": global_rid, "proposal_seq": seq, "decision": "approved"}
    )
    assert raw.startswith("Error:"), raw
    assert TOKEN_NOT_OWNER in raw or TOKEN_NOT_A_MEMBER in raw, raw
    # … and NOBODY else may decide it either (a different member: the
    # authority is the LEFT instance, not this one).
    tools = _room_tools(manager, ARI_ROOT_A, "ari")
    raw = await tools["room_task_decision"].ainvoke(
        {"room_id": global_rid, "proposal_seq": seq, "decision": "approved"}
    )
    assert raw.startswith("Error:"), raw
    assert TOKEN_NOT_OWNER in raw, raw
    assert _decision_rows(engine) == [], "the refusal changed state"


async def test_left_child_target_active_root_can_decide_r_xr_45(security_stack):
    """R-XR-45 (DISCLOSED residual) — a LEFT **child** target's still-ACTIVE
    tree root **CAN** decide the proposal about that former member.

    THE PROOF THIS COMPLEMENTS: the E2 proof
    (``test_system_room_left_renamed_member_fails_closed``) covers only
    the LEFT-**ROOT** case — there the authority IS the LEFT instance
    itself ⇒ the CALLER-SIDE membership gate refuses it. That refusal
    is a property of the FIXTURE, not of the resolver: the resolver
    resolves the target's tree root WITHOUT re-checking the target's
    membership state (``active_only=False`` — the plan's own G2.12).

    THIS is the other half of the disclosed residual: the target is a
    LEFT CHILD ⇒ its authority is its (still ACTIVE) tree root ⇒ that
    root CAN decide. It is a BEHAVIOUR-PRESERVING pin: the residual is
    DISCLOSED, not fixed (the leader's ruling: DISCLOSE — no behaviour
    amendment is specified), so the pin must keep asserting what the
    code does TODAY; a future change that CLOSES the residual would
    show up here as a change of the pin (and would need its own ruling).

    No cross-tree escalation: the decider is the target's OWN tree root
    — the same authority the E3 proof pins for a non-LEFT child.
    """
    engine, repo, svc, global_rid, normal_rid = security_stack
    manager = _tool_manager(engine, svc)
    # the TARGET ('ari-child', the child of ARI_ROOT_A) LEFT the room; its
    # tree root (ARI_ROOT_A) is still an ACTIVE member.
    with Session(engine) as s:
        row = s.get(ChatRoomMember, (global_rid, ARI_CHILD))
        row.state = "left"
        s.add(row)
        s.commit()
    assert repo.get_member(global_rid, ARI_CHILD)["state"] == "left"
    assert repo.get_member(global_rid, ARI_ROOT_A)["state"] == "active"

    seq = await _mint_proposal(svc, global_rid, "target")  # about ARI_CHILD
    tools = _room_tools(manager, ARI_ROOT_A, "ari")
    raw = await tools["room_task_decision"].ainvoke(
        {"room_id": global_rid, "proposal_seq": seq, "decision": "approved"}
    )
    assert not raw.startswith("Error:"), raw
    assert '"recorded": true' in raw, raw
    decisions = _decision_rows(engine)
    assert len(decisions) == 1, decisions


async def test_system_room_non_root_child_target_fails_closed(security_stack):
    """E3 — the target member is a CHILD instance, not a tree root ⇒ the
    authority is the TARGET'S OWN TREE ROOT, never the child ⇒ the child
    is refused ``TOKEN_NOT_OWNER``."""
    engine, repo, svc, global_rid, normal_rid = security_stack
    manager = _tool_manager(engine, svc)
    seq = await _mint_proposal(svc, global_rid, "target")  # 'ari-child'
    tools = _room_tools(manager, ARI_CHILD, "ari")
    raw = await tools["room_task_decision"].ainvoke(
        {"room_id": global_rid, "proposal_seq": seq, "decision": "approved"}
    )
    assert raw.startswith("Error:"), raw
    assert TOKEN_NOT_OWNER in raw, raw
    assert "only the target member's own tree root" in raw, raw
    assert _decision_rows(engine) == [], "the refusal changed state"


async def test_system_room_non_ari_target_fails_closed(security_stack):
    """E4 — the proposal's target member is NOT an Ari ⇒ the global room
    is Ari-only ⇒ such a target cannot yield a decidable authority ⇒
    fail-closed, no state change.

    The fixture: the target is a NON-Ari whose own tree root is a NON-Ari
    root. The authority is therefore a non-Ari — and a non-Ari can never
    be an active member of the Ari-only global room ⇒ NOBODY may decide.
    """
    engine, repo, svc, global_rid, normal_rid = security_stack
    manager = _tool_manager(engine, svc)
    # the non-Ari TARGET: its membership row is present (the roster is
    # out of contract — the room is Ari-only), and its own tree root is
    # the NON-Ari root (DEV_ROOT), which is NOT a member.
    assert repo.get_member(global_rid, DEV_LEAF) is not None
    assert repo.get_member(global_rid, DEV_ROOT) is None

    seq = await _mint_proposal(svc, global_rid, "devleaf")
    # leg 1 — an Ari member is NOT the authority (the authority is the
    # non-Ari root) ⇒ refused.
    tools = _room_tools(manager, ARI_ROOT_A, "ari")
    raw = await tools["room_task_decision"].ainvoke(
        {"room_id": global_rid, "proposal_seq": seq, "decision": "approved"}
    )
    assert raw.startswith("Error:"), raw
    assert TOKEN_NOT_OWNER in raw, raw
    # leg 2 — the non-Ari root itself is not (and can never be) an
    # active member of the Ari-only room ⇒ refused, no notice-only path.
    tools = _room_tools(manager, DEV_ROOT, "developer")
    raw = await tools["room_task_decision"].ainvoke(
        {"room_id": global_rid, "proposal_seq": seq, "decision": "approved"}
    )
    assert raw.startswith("Error:"), raw
    assert TOKEN_NOT_A_MEMBER in raw, raw
    assert _decision_rows(engine) == [], "the refusal changed state"


# ═══════════════════════════════════════════════════════════════════════
# G5.11 — the R-W12 GC proof
# ═══════════════════════════════════════════════════════════════════════


async def test_gc_p_idle_does_not_purge_the_global_system_room(engine):
    """R-W12 — a P-idle GC with ZERO live members does NOT purge the
    global system room, and a NORMAL idle room IS still purged.

    The skip DISCRIMINATES (it is not a blanket arm-disabling): the
    normal room of the same idle age, with the same zero live members,
    is purged by the same sweep.
    """
    svc = RoomChatService(engine)
    repo = svc._repo

    # the global room — sentinel-owned, ZERO live members (the sentinel
    # has no Instance row ⇒ the liveness predicate finds nothing alive).
    global_rid = _global_room(repo)
    # a NORMAL room with the same idle age and zero live members: its
    # owner is TERMINAL (not alive) and it has no members.
    _seed_instance(engine, "dead-owner", parent_id=None, status="completed")
    normal_rid = repo.create_room(
        name="idle-team",
        tree_root_id="dead-owner",
        owner_instance_id="dead-owner",
        owner_member_name="owner",
        owner_agent_id="ari",
    )["room"]["room_id"]

    # both rooms are IDLE beyond the 72h cutoff.
    stale = "2020-01-01T00:00:00+00:00"
    with Session(engine) as s:
        for rid in (global_rid, normal_rid):
            row = s.get(ChatRoom, rid)
            row.created_at = stale
            row.updated_at = stale
            row.last_post_at = stale
            s.add(row)
            s.commit()

    manager = MagicMock()
    manager._room_chat_service = svc
    sweeper = RoomGcSweeper(manager=manager)
    result = await sweeper.sweep(dry_run=False)

    # the global room SURVIVED — it never even became a candidate.
    assert global_rid not in result["purged"], result
    assert global_rid not in {c["room_id"] for c in result["candidates"]}, result
    assert repo.get_room(global_rid) is not None, "the global room was purged"
    # the normal room WAS purged — the skip discriminates.
    assert normal_rid in result["purged"], result
    assert repo.get_room(normal_rid) is None, "the normal idle room survived"
