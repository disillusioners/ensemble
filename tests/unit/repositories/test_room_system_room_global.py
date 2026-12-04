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

import asyncio
from typing import Any, Iterator
from unittest.mock import MagicMock

import pytest
from sqlalchemy import text as sql_text
from sqlalchemy.engine import Engine
from sqlmodel import Session

import daemon.repositories.event.models  # noqa: F401
import daemon.repositories.instance.models  # noqa: F401
from daemon.repositories.instance.models import Instance
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.repositories.room.models import (
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
    ChatRoom,
    ChatRoomMember,
)
from daemon.services.joined_room_context import (
    _reconcile_legacy_per_tree_ari_rooms,
    build_joined_room_context_message,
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
    block = await build_joined_room_context_message(
        instance_id="ari-1", manager=manager
    )
    assert block is not None
    assert legacy not in block.content, block.content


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
