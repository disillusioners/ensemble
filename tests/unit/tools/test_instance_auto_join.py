"""Tests for Ari Room auto-join (T2.20)."""

from __future__ import annotations

#: The ENUMERATION PREDICATE (D-AR-1 / AMD-AR-14): every direct
#: ``spawn_instance(`` call site in ``daemon/`` must be classified as
#: HOOKED (the auto-join helper runs in the SAME function), FUNNEL (the
#: coverage arrives through the single ``spawn_instance_with_mcp`` funnel
#: hook) or WHITELISTED (with a proven reason). The keys are
#: ``(rel_path, node.lineno)`` — PER CALL SITE, so a NEW unhooked site
#: inside an already-hooked file is caught.
HOOKED: frozenset[tuple[str, int]] = frozenset({
    # hook 1 — the ``spawn_instance`` TOOL (room-locked branch + plain branch)
    # RE-DERIVED (merge 4d14ee26d onto ce7ee1ea9 + Phase-1 4aa632615):
    # the sites sit at 3903/3912/4404 on the merged tree.
    ("daemon/tools/instance.py", 3903),
    ("daemon/tools/instance.py", 3912),
    # hook 5 — ``spawn_councilor`` (registry-resolved agent id: the helper
    # gate makes the hook free for non-Ari councilors)
    ("daemon/tools/instance.py", 4404),
    # hook 3 — the mappings router (the human-facing root can originate here)
    ("daemon/routers/mappings.py", 119),
    # hook 4 — the Slack adapter
    ("daemon/sources/adapters/slack/thread_manager.py", 222),
})

FUNNEL: frozenset[tuple[str, int]] = frozenset({
    # hook 2 — inside ``spawn_instance_with_mcp``: ONE hook covers EVERY
    # funnel caller (the operator router, the source mapper, the sync
    # subagent helper, the job observer and the job processor).
    # RE-DERIVED (Phase 1, T1.9): the guarded index helper + its call
    # site shift every daemon/manager.py line below them by +149.
    # RE-DERIVED AGAIN (review follow-up — the guarded helper's
    # conflict-count guard, W-cheap-2): the guard adds 21 lines ABOVE
    # both sites ⇒ every daemon/manager.py line below it shifts by +21.
    # RE-DERIVED AGAIN (f1-offloop-route): the async facade
    # (``spawn_instance_async``) is inserted between the sync wrapper and
    # this call ⇒ the site shifts by the facade's length.
    # RE-DERIVED AGAIN (merge 4d14ee26d onto ce7ee1ea9 + Phase-1
    # 4aa632615): the site sits at 12861 on the merged tree (verified against base a9968bafa; +45 from the Phase B seeder hunk, which adds NO spawn site).
    ("daemon/manager.py", 12861),
})

WHITELISTED: frozenset[tuple[str, int]] = frozenset({
    # ``convene_council`` — literal ``agent_id="governor"``: can never
    # create an "ari" instance.
    ("daemon/tools/instance.py", 4613),
    # ``convene_council_with_skill`` — literal ``agent_id="governor"``:
    # can never create an "ari" instance.
    ("daemon/tools/instance.py", 4825),
    # ``manager.spawn_instance`` itself — the shared lifecycle delegate
    # (``self._lifecycle_service.spawn_instance``); NOT an entry point of
    # its own (hooking it would double-fire every funnel caller).
    # RE-DERIVED (review follow-up): +21 — see the FUNNEL note above.
    # RE-DERIVED AGAIN (f1-offloop-route): +1 — the sonic_preflight
    # import line added to daemon/manager.py.
    # RE-DERIVED AGAIN (merge 4d14ee26d onto ce7ee1ea9 + Phase-1
    # 4aa632615): the site sits at 12620 on the merged tree (verified against base a9968bafa; +45 from the Phase B seeder hunk, which adds NO spawn site).
    ("daemon/manager.py", 12620),
    # ``spawn_instance_async``'s OWN direct forward (the kill-switch /
    # non-sonic branch) — the async facade is not an entry point of its
    # own either; it forwards to the sync spawn, which is classified
    # above.
    ("daemon/manager.py", 12701),
})

#: The proven reason for each WHITELISTED site (the one-line reason the
#: decision record requires).
WHITELIST_REASONS: dict[tuple[str, int], str] = {
    ("daemon/tools/instance.py", 4613): "convene_council — literal agent_id='governor'",
    ("daemon/tools/instance.py", 4825): "convene_council_with_skill — literal agent_id='governor'",
    ("daemon/manager.py", 12620): "manager.spawn_instance — the shared lifecycle delegate, not an entry point",
    ("daemon/manager.py", 12701): "spawn_instance_async — the async facade's own forward, not an entry point",
}

#: The enclosing function each classified site MUST sit in. The
#: ``(rel, lineno)`` key is the CALL SITE (so a NEW site inside an
#: already-hooked file is caught); this map is the drift alarm — when a
#: line shifts, the census fails with a NAMED expectation instead of an
#: anonymous "unclassified" line.
CLASSIFIED_SITE_FUNCTIONS: dict[tuple[str, int], str] = {
    ("daemon/tools/instance.py", 3903): "spawn_instance",
    ("daemon/tools/instance.py", 3912): "spawn_instance",
    ("daemon/tools/instance.py", 4404): "spawn_councilor",
    ("daemon/tools/instance.py", 4613): "convene_council",
    ("daemon/tools/instance.py", 4825): "convene_council_with_skill",
    ("daemon/routers/mappings.py", 119): "create_mapping",
    ("daemon/sources/adapters/slack/thread_manager.py", 222): "get_or_create_instance",
    ("daemon/manager.py", 12861): "spawn_instance_with_mcp",
    ("daemon/manager.py", 12620): "spawn_instance",
    ("daemon/manager.py", 12701): "spawn_instance_async",
}


import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from daemon.repositories.room.service import RoomChatService
from daemon.services.joined_room_context import (
    ARI_ROOM_NAME,
    SYSTEM_ROOM_KIND_ARI,
    maybe_auto_join_tree_room,
    short_id_member_name,
)
from tests.helpers.room_harness import make_room_engine, seed_instance

REPO_ROOT = Path(__file__).resolve().parents[3]


# ---------- short_id_member_name unit tests ----------

def test_short_id_returns_8_when_no_collision():
    iid = "abcdef12-3456-7890-abcd-ef1234567890"
    assert short_id_member_name(iid, set()) == iid.replace("-", "").lower()[:8]


def test_short_id_extends_to_12_on_8_collision():
    iid = "abcdef12-3456-7890-abcd-ef1234567890"
    hexid = iid.replace("-", "").lower()
    existing = {hexid[:8]}
    assert short_id_member_name(iid, existing) == hexid[:12]


def test_short_id_extends_to_16_on_12_collision():
    iid = "abcdef12-3456-7890-abcd-ef1234567890"
    hexid = iid.replace("-", "").lower()
    existing = {hexid[:8], hexid[:12]}
    assert short_id_member_name(iid, existing) == hexid[:16]


# ---------- non-Ari spawn = zero room work ----------

@pytest.mark.asyncio
async def test_non_ari_zero_room_work(tmp_path):
    eng = make_room_engine(tmp_path, "autojoin_nonari.db")
    from daemon.repositories.instance import SQLModelInstanceRepository
    instance_repo = SQLModelInstanceRepository(eng)
    seed_instance(eng, "root-1", status="idle")
    # a GENUINELY non-ari spawn: the instance row carries agent_id="worker"
    # (the ladder's last resort must NOT rescue a non-ari agent).
    from sqlmodel import Session as _S
    from daemon.repositories.instance.models import Instance
    with _S(eng) as s:
        inst = s.get(Instance, "root-1")
        inst.agent_id = "worker"
        s.add(inst)
        s.commit()
    instance_repo = SQLModelInstanceRepository(eng)
    from daemon.repositories.room.repository import RoomRepository
    room_repo = RoomRepository(eng)
    room_service = RoomChatService(eng)
    manager = MagicMock()
    manager._room_chat_service = room_service
    manager._instance_repository = instance_repo
    # non-ari agent
    result = await maybe_auto_join_tree_room(manager, instance_id="root-1", agent_id="worker")
    assert result is None
    eng.dispose()


# ---------- happy path ----------

@pytest.mark.asyncio
async def test_happy_path_joins(tmp_path):
    eng = make_room_engine(tmp_path, "autojoin_happy.db")
    from daemon.repositories.instance import SQLModelInstanceRepository
    instance_repo = SQLModelInstanceRepository(eng)
    # SYSTEM-LEVEL COMMISSION #2 (D-XR-8): the tree root joins the
    # GLOBAL room like EVERY other member — its 8-hex short id, role
    # 'child'. The room's OWNER row is the SENTINEL's ("system"), never
    # the root's. A UUID-shaped instance id so the short id is
    # genuinely EIGHT hex characters.
    root_id = "abcdef12-3456-7890-abcd-ef1234567890"
    seed_instance(eng, root_id, status="idle")
    # tree root is itself
    from daemon.repositories.room.repository import RoomRepository
    from daemon.services.joined_room_context import (
        SYSTEM_ROOM_KIND_ARI,
    )
    room_repo = RoomRepository(eng)
    room_service = RoomChatService(eng)
    manager = MagicMock()
    manager._room_chat_service = room_service
    manager._instance_repository = instance_repo
    result = await maybe_auto_join_tree_room(manager, instance_id=root_id, agent_id="ari")
    # The GLOBAL system room is materialized by the helper — read
    # through the SCOPE-KEYED lookup (the tree-scoped one can never
    # see the global room: its scope key is the sentinel).
    rid = room_repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)["room_id"]
    # SYSTEM-LEVEL COMMISSION #2: the tree root joins the GLOBAL room
    # like every other member — its 8-hex short id, role 'child'. The
    # room's owner row is the SENTINEL's, not the root's.
    expected_short_id = short_id_member_name(root_id, set())
    assert len(expected_short_id) == 8, expected_short_id
    # R9-4: the join line is asserted in the UNCHANGED PRODUCER'S
    # FORMAT — the member name is QUOTED and the naming suffix rides
    # the line (a pin missing either is RED against an unchanged
    # producer).
    assert result == (
        f"room join: room={rid} member_name='{expected_short_id}' "
        "(naming: tier 1 parent-provided)"
    ), result
    # EXACTLY ONE membership row for the root — a 'child' row (the root
    # is reclaimable; the 'owner' row is the sentinel's).
    members = room_repo.list_members(
        room_id=rid, caller_instance_id=root_id, active_only=True
    )
    root_rows = [m for m in members if m.get("instance_id") == root_id]
    assert len(root_rows) == 1, root_rows
    assert root_rows[0].get("member_name") == expected_short_id, root_rows
    assert root_rows[0].get("role") == "child", root_rows
    # The SENTINEL's owner row is a DIFFERENT row — member_name
    # "system", role "owner", and NOT the root's row.
    owner_rows = [m for m in members if m.get("role") == "owner"]
    assert len(owner_rows) == 1, owner_rows
    assert owner_rows[0].get("member_name") == "system", owner_rows
    assert owner_rows[0].get("instance_id") != root_id, owner_rows
    # NO skip stamp on the success path.
    from daemon.repositories.instance.models import Instance
    from sqlmodel import Session as _S
    with _S(instance_repo.engine) as s:
        inst = s.get(Instance, root_id)
        md = inst.instance_metadata if inst is not None else {}
    assert not (
        isinstance(md, dict)
        and (md.get("ari_room_auto_join") or {}).get("status") == "skipped"
    ), md
    eng.dispose()


# ---------- spawn-site enumeration guard ----------

def _enclosing_function(site: tuple[str, int]) -> str:
    """The name of the function enclosing a classified spawn site."""
    import ast
    rel, lineno = site
    path = REPO_ROOT / rel
    tree = ast.parse(path.read_text())
    best = "<module>"
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.lineno <= lineno <= (node.end_lineno or node.lineno):
                if node.lineno <= lineno:
                    best = node.name
    return best


def test_spawn_site_enumeration():
    """LINE-LEVEL census: every spawn_instance( hit (excluding comments/
    docstrings) must be in hooked \u222a whitelisted; FAIL on any
    unclassified."""
    import ast
    hits: list[tuple[str, int]] = []
    for path in sorted((REPO_ROOT / "daemon").rglob("*.py")):
        rel = str(path.relative_to(REPO_ROOT))
        try:
            tree = ast.parse(path.read_text())
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else (
                fn.attr if isinstance(fn, ast.Attribute) else None
            )
            if name in ("spawn_instance", "spawn_instance_async"):
                hits.append((rel, node.lineno))
    allowed = HOOKED | FUNNEL | WHITELISTED
    unclassified = [h for h in hits if h not in allowed]
    assert len(hits) == 10, hits
    assert unclassified == [], (
        f"unclassified spawn_instance( sites (each must be HOOKED, FUNNEL "
        f"or WHITELISTED): {unclassified}"
    )
    # the drift alarm — each classified site sits in its named function
    for site, func in CLASSIFIED_SITE_FUNCTIONS.items():
        assert _enclosing_function(site) == func, (
            f"{site} moved out of {func} (now {_enclosing_function(site)}) — "
            f"re-derive the census line numbers"
        )
    # every classified site is classified EXACTLY once
    assert not (HOOKED & FUNNEL) and not (HOOKED & WHITELISTED) and not (
        FUNNEL & WHITELISTED
    )
    # every WHITELISTED site carries its proven reason
    for site in WHITELISTED:
        assert site in WHITELIST_REASONS, site




# ── reclaim matrix (deliverable C) ──────────────────────────────────────


async def test_reclaim_terminal_member(tmp_path):
    """R9-3(a) / Phase 2 (T2.9) — RE-SCOPED TO THE GLOBAL ROOM.

    The reclaim now runs against the room the child ACTUALLY JOINS —
    the ONE global system room (the scope-keyed lookup never resolves
    a legacy per-tree marker). The fixture therefore seeds the GLOBAL
    (sentinel-owned) room; the assertion shape is unchanged: a
    TERMINAL member is reclaimed (LEFT) by the join, a LIVE member
    stays ACTIVE.

    (The base's legacy-per-tree fixture asserted the reclaim against a
    room the child no longer joins — that assertion cannot hold once
    PATH 1 resolves the global room.)
    """
    from tests.helpers.room_harness import make_room_engine, seed_instance, join_member, make_room
    from daemon.repositories.instance import SQLModelInstanceRepository
    from daemon.repositories.room.repository import RoomRepository
    from daemon.repositories.room.service import RoomChatService
    from daemon.services.joined_room_context import maybe_auto_join_tree_room
    from daemon.repositories.room.models import (
        SYSTEM_ROOM_KIND_ARI,
        SYSTEM_ROOM_TREE_SCOPE_ID,
    )
    from unittest.mock import MagicMock

    eng = make_room_engine(tmp_path, "reclaim.db")
    seed_instance(eng, "root-1", None)
    seed_instance(eng, "dead-1", "root-1", status="terminated")
    seed_instance(eng, "live-1", "root-1", status="idle")
    repo = RoomRepository(eng)
    svc = RoomChatService(eng)
    # ⚠️ A-7 — VACUOUS RE-PIN SITE. This fixture holds EXACTLY ONE ACTIVE
    # `ari_room` row, so the partial unique index
    # (``uq_chatrooms_system_kind_active``) NEVER FIRES here: the create
    # below cannot be refused by the index, and the reclaim assertion
    # that follows says NOTHING about it. The index's own behaviour is
    # proven in ``tests/unit/repositories/test_room_system_room_index_guard.py``
    # (the guarded creation) — not here.
    r = repo.create_room(name=ARI_ROOM_NAME, tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
                         owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
                         owner_member_name="system", owner_agent_id="ari",
                         system_kind=SYSTEM_ROOM_KIND_ARI)
    rid = r["room"]["room_id"]
    join_member(eng, rid, "dead-1", "dead")
    join_member(eng, rid, "live-1", "live")
    instance_repo = SQLModelInstanceRepository(eng)
    manager = MagicMock()
    manager._room_chat_service = svc
    manager._instance_repository = instance_repo
    # spawn a new child whose tree root is root-1
    seed_instance(eng, "new-child", "root-1")
    await maybe_auto_join_tree_room(manager, instance_id="new-child", agent_id="ari")
    # dead-1 should be reclaimed (left)
    m = repo.get_member(rid, "dead-1")
    assert m is None or m.get("state") != "active"
    # live-1 remains active
    m2 = repo.get_member(rid, "live-1")
    assert m2 is not None and m2.get("state") == "active"
    eng.dispose()


# ── conflict matrix: foreign-owned marker skip ──────────────────────────
# ⚠️ R9-3(b) — SUPERSEDED AT PHASE 2 (T2.9). The foreign-owned probe,
# its flag and its skip reason are DELETED from the auto-join path, so
# the asserted string ("auto-join: skipped (foreign-owned-system-room)")
# is UNPRODUCIBLE ⇒ the test is REMOVED here (it is NOT re-pinned into
# a new shape). Its replacement is Phase 3's reconcile-retire proof
# (tests/unit/repositories/test_room_system_room_global.py). The test was
# green at the Phase-1 boundary and is red at the Phase-2 boundary until
# this supersession lands — this removal IS that supersession.


# ── duplicate markers newest-wins ───────────────────────────────────────
async def test_duplicate_markers_newest_wins(tmp_path):
    """R9-3 / Phase 2 (T2.9) — ADAPTED: the SCOPE-KEYED CANONICAL wins.

    The lookup is SCOPE-KEYED (D-XR-15): the canonical global room is
    the SENTINEL-owned row, so a LEGACY per-tree marker is invisible to
    it and can never be adopted.

    ⚠️ PHASE 3 CORRECTION (this docstring used to describe the
    PRE-Phase-3 shape: "while a legacy marker is still ACTIVE … the
    child SKIPS and joins NOTHING"). On the FINAL tree there is NO
    "joins NOTHING" leg: the reconcile runs INSIDE the auto-join, so by
    the time the child's join is resolved the legacy ACTIVE marker is
    ALREADY RETIRED (the reconcile retires every legacy row BEFORE the
    global room is created — AMD-XR-1) and the GLOBAL room has
    materialized. The child therefore joins THE GLOBAL room on the
    FIRST run — never a legacy marker — and the SECOND run is a no-op
    that joins the SAME global room. The body's LEG 1 / LEG 2 assert
    exactly that.
    """
    from tests.helpers.room_harness import make_room_engine, seed_instance
    from daemon.repositories.instance import SQLModelInstanceRepository
    from daemon.repositories.room.repository import RoomError, RoomRepository
    from daemon.repositories.room.service import RoomChatService
    from daemon.services.joined_room_context import maybe_auto_join_tree_room, SYSTEM_ROOM_KIND_ARI, ARI_ROOM_NAME
    from unittest.mock import MagicMock

    eng = make_room_engine(tmp_path, "dup.db")
    seed_instance(eng, "root-1", None)
    repo = RoomRepository(eng)
    svc = RoomChatService(eng)
    # A-7 re-pin (SYSTEM-LEVEL COMMISSION #2): the DB-level invariant
    # ``uq_chatrooms_system_kind_active`` admits AT MOST ONE ACTIVE row
    # per ``system_kind`` ⇒ the old fixture's TWO ACTIVE duplicate
    # markers are no longer constructible. The historical marker is
    # created and CLOSED first (the index frees the slot), the live
    # marker is created after it (newest + ACTIVE).
    r2 = repo.create_room(name=ARI_ROOM_NAME, tree_root_id="root-1", owner_instance_id="root-1",
                          owner_member_name="owner", system_kind=SYSTEM_ROOM_KIND_ARI)
    repo.close_room(r2["room"]["room_id"], owner_instance_id="root-1")
    r1 = repo.create_room(name=ARI_ROOM_NAME, tree_root_id="root-1", owner_instance_id="root-1",
                          owner_member_name="owner", system_kind=SYSTEM_ROOM_KIND_ARI)
    # The new truth this re-pin asserts: a SECOND ACTIVE marker is now
    # REFUSED by the database — the application-level tie-break is no
    # longer load-bearing (the DB-level backstop replaced it).
    with pytest.raises(RoomError):
        repo.create_room(name=ARI_ROOM_NAME, tree_root_id="root-1", owner_instance_id="root-1",
                         owner_member_name="owner", system_kind=SYSTEM_ROOM_KIND_ARI)
    instance_repo = SQLModelInstanceRepository(eng)
    manager = MagicMock()
    manager._room_chat_service = svc
    manager._instance_repository = instance_repo
    seed_instance(eng, "child-1", "root-1")
    result = await maybe_auto_join_tree_room(manager, instance_id="child-1", agent_id="ari")
    # BLOCKING: the expected winner is derived INDEPENDENTLY of
    # ``get_system_room`` — from the SEEDED markers by ``created_at``
    # (the two creates carry DISTINCT timestamps). Deriving it from the
    # same predicate under test would make this leg GREEN even if the
    # production tie-break were inverted.
    from daemon.repositories.room.models import ChatRoom
    from sqlmodel import Session as _S, select as _select
    with _S(eng) as s:
        active = list(
            s.exec(
                _select(ChatRoom).where(
                    ChatRoom.name == ARI_ROOM_NAME,
                    ChatRoom.state == "active",
                    ChatRoom.system_kind == SYSTEM_ROOM_KIND_ARI,
                )
            ).all()
        )
        closed = list(
            s.exec(
                _select(ChatRoom).where(
                    ChatRoom.name == ARI_ROOM_NAME,
                    ChatRoom.state == "closed",
                    ChatRoom.system_kind == SYSTEM_ROOM_KIND_ARI,
                )
            ).all()
        )
    # A-7 re-pin + Phase 3: EXACTLY ONE ACTIVE system room survives — the
    # GLOBAL (sentinel-owned) one. The seeded per-tree markers are BOTH
    # closed now: r2 by the fixture, r1 by the RECONCILE (which retires
    # every legacy ACTIVE row before the global room is created).
    assert len(active) == 1, active
    assert len(closed) == 2, closed
    seeded = {r["room"]["room_id"] for r in (r1, r2)}
    assert {r.room_id for r in closed} == seeded, (closed, seeded)
    # the survivor is the GLOBAL room — the scope-keyed canonical.
    canonical = repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)
    assert canonical is not None, canonical
    assert active[0].room_id == canonical["room_id"], (active, canonical)
    # ⚠️ W7 — THE CLOSED ROWS ARE ASSERTED ON THE **SET**, NEVER ON THE
    # POSITION. The `closed` query above is an UNORDERED SELECT (no
    # ORDER BY) ⇒ the row order is a property of the storage engine, not
    # a contract of the code under test — an index-based assertion would
    # be green-or-red BY ACCIDENT. The set assertion above (both seeded
    # markers are closed, and no other room is) IS the proof; the
    # positional pair that used to live here was the order-dependent
    # duplicate of it.
    assert {r.room_id for r in closed} == {r2["room"]["room_id"], r1["room"]["room_id"]}
    # LEG 1 — the legacy marker is NOT adopted: the scope-keyed lookup
    # cannot see it, and the RECONCILE retires it (the fail-closed
    # intermediate state, R-XR-1 — resolved in Phase 3) ⇒ the global room
    # materializes and the child joins THE GLOBAL room, never a legacy
    # marker.
    assert result.startswith("room join:"), result
    assert repo.get_member(r1["room"]["room_id"], "child-1") is None
    assert repo.get_member(r2["room"]["room_id"], "child-1") is None
    assert repo.get_member(canonical["room_id"], "child-1") is not None
    # the reconcile's disclosure proves the retire (the operator can see
    # WHICH room was retired and how many members it held). It is durable:
    # it lands in the CALLING instance's metadata.
    from daemon.repositories.instance.models import Instance as _Inst
    with _S(eng) as s:
        inst = s.get(_Inst, "child-1")
        md = inst.instance_metadata if inst is not None else {}
    disclosure = (md or {}).get("ari_room_legacy_reconcile") or {}
    assert [e["room_id"] for e in disclosure.get("rooms_retired", [])] == [
        r1["room"]["room_id"]
    ], disclosure
    # LEG 2 — the reconcile is a NO-OP on the second run: the canonical
    # stays THE canonical, and a second child joins the SAME global room.
    seed_instance(eng, "child-2", "root-1")
    result2 = await maybe_auto_join_tree_room(manager, instance_id="child-2", agent_id="ari")
    canonical2 = repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)
    assert canonical2 is not None, canonical2
    assert canonical2["room_id"] == canonical["room_id"], (canonical, canonical2)
    assert result2 == (
        f"room join: room={canonical['room_id']} "
        f"member_name='{_member_name_for(repo, canonical['room_id'], 'child-2')}' "
        "(naming: tier 1 parent-provided)"
    ), result2
    # the join went to THE CANONICAL room — no legacy marker holds it
    assert repo.get_member(r1["room"]["room_id"], "child-2") is None
    assert repo.get_member(r2["room"]["room_id"], "child-2") is None
    assert repo.get_member(canonical["room_id"], "child-2") is not None
    eng.dispose()


def _member_name_for(repo, room_id, instance_id):
    m = repo.get_member(room_id, instance_id)
    return m["member_name"] if m else "?"


# ── closed marker re-materializes ──────────────────────────────────────
async def test_closed_marker_rematerializes(tmp_path):
    from tests.helpers.room_harness import make_room_engine, seed_instance
    from daemon.repositories.instance import SQLModelInstanceRepository
    from daemon.repositories.room.repository import RoomRepository
    from daemon.repositories.room.service import RoomChatService
    from daemon.services.joined_room_context import maybe_auto_join_tree_room, SYSTEM_ROOM_KIND_ARI, ARI_ROOM_NAME
    from unittest.mock import MagicMock
    from sqlmodel import Session as _S

    eng = make_room_engine(tmp_path, "closed.db")
    seed_instance(eng, "root-1", None)
    repo = RoomRepository(eng)
    svc = RoomChatService(eng)
    # ⚠️ A-7 — VACUOUS RE-PIN SITE (the second of the two). This fixture
    # holds EXACTLY ONE ACTIVE `ari_room` row at any moment — the marker
    # below is created ACTIVE and then CLOSED — so the partial unique
    # index (``uq_chatrooms_system_kind_active``) NEVER FIRES here: no
    # create can be refused by the index, and the re-materialization
    # assertions that follow say NOTHING about it. The index's own
    # behaviour is proven in
    # ``tests/unit/repositories/test_room_system_room_index_guard.py``.
    r = repo.create_room(name=ARI_ROOM_NAME, tree_root_id="root-1", owner_instance_id="root-1",
                         owner_member_name="owner", system_kind=SYSTEM_ROOM_KIND_ARI)
    # close it
    rid = r["room"]["room_id"]
    with _S(eng) as s:
        from daemon.repositories.room.models import ChatRoom
        room = s.get(ChatRoom, rid)
        room.state = "closed"
        s.add(room); s.commit()
    instance_repo = SQLModelInstanceRepository(eng)
    manager = MagicMock()
    manager._room_chat_service = svc
    manager._instance_repository = instance_repo
    seed_instance(eng, "child-1", "root-1")
    result = await maybe_auto_join_tree_room(manager, instance_id="child-1", agent_id="ari")
    # B5: the EXACT join line + the re-materialization count/state.
    # R9-3 / Phase 3 — the re-materialization happens in the GLOBAL
    # (sentinel-owned) room: the scope-keyed lookup never resolves a legacy
    # per-tree marker, and the CLOSED legacy marker is NOT re-materialized
    # in place — the reconcile enumerates it (ANY state), leaves it closed
    # (it is NOT re-retired) and the global room takes its place.
    new_rid = repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)["room_id"]
    assert new_rid != rid, (new_rid, rid)
    assert result == (
        f"room join: room={new_rid} member_name='{_member_name_for(repo, new_rid, 'child-1')}' "
        "(naming: tier 1 parent-provided)"
    ), result
    # the CLOSED legacy marker stays closed and is NEVER adopted.
    assert repo.get_room(rid)["state"] == "closed"
    assert repo.get_member(rid, "child-1") is None
    assert repo.get_member(new_rid, "child-1") is not None
    from daemon.repositories.room.models import ChatRoom
    from sqlmodel import Session as _S, select as _select
    with _S(eng) as s:
        active = list(
            s.exec(
                _select(ChatRoom).where(
                    ChatRoom.name == ARI_ROOM_NAME,
                    ChatRoom.state == "active",
                    ChatRoom.system_kind == SYSTEM_ROOM_KIND_ARI,
                )
            ).all()
        )
        closed = list(
            s.exec(
                _select(ChatRoom).where(
                    ChatRoom.name == ARI_ROOM_NAME,
                    ChatRoom.state == "closed",
                )
            ).all()
        )
    # EXACTLY ONE active system room (the re-materialized GLOBAL one) and
    # the closed marker stays closed.
    assert len(active) == 1 and active[0].room_id == new_rid, active
    assert len(closed) == 1 and closed[0].room_id == rid, closed
    eng.dispose()


# ── materialization race convergence ────────────────────────────────────
async def test_materialization_race_convergence(tmp_path):
    from tests.helpers.room_harness import make_room_engine, seed_instance
    from daemon.repositories.instance import SQLModelInstanceRepository
    from daemon.repositories.room.repository import RoomRepository
    from daemon.repositories.room.service import RoomChatService
    from daemon.services.joined_room_context import maybe_auto_join_tree_room
    from unittest.mock import MagicMock
    import asyncio

    eng = make_room_engine(tmp_path, "race.db")
    seed_instance(eng, "root-1", None)
    repo = RoomRepository(eng)
    svc = RoomChatService(eng)
    instance_repo = SQLModelInstanceRepository(eng)
    manager = MagicMock()
    manager._room_chat_service = svc
    manager._instance_repository = instance_repo
    seed_instance(eng, "c1", "root-1")
    seed_instance(eng, "c2", "root-1")
    r1, r2 = await asyncio.gather(
        maybe_auto_join_tree_room(manager, instance_id="c1", agent_id="ari"),
        maybe_auto_join_tree_room(manager, instance_id="c2", agent_id="ari"),
    )
    assert r1 is not None and r2 is not None
    import re as _re
    def _rid(r):
        m = _re.search(r"room=([0-9a-f-]+)", r)
        return m.group(1) if m else None
    assert _rid(r1) is not None and _rid(r1) == _rid(r2)
    eng.dispose()


# ── raise-injection ─────────────────────────────────────────────────────
async def test_raise_injection_join_raises(tmp_path, monkeypatch):
    from tests.helpers.room_harness import make_room_engine, seed_instance
    from daemon.repositories.instance import SQLModelInstanceRepository
    from daemon.repositories.room.repository import RoomRepository
    from daemon.repositories.room.service import RoomChatService
    from daemon.services.joined_room_context import maybe_auto_join_tree_room
    from unittest.mock import MagicMock

    eng = make_room_engine(tmp_path, "raise.db")
    seed_instance(eng, "root-1", None)
    seed_instance(eng, "child-1", "root-1")
    repo = RoomRepository(eng)
    svc = RoomChatService(eng)
    instance_repo = SQLModelInstanceRepository(eng)
    manager = MagicMock()
    manager._room_chat_service = svc
    manager._instance_repository = instance_repo

    # make join_room_in_session raise
    import daemon.repositories.room.membership as mmod
    orig = mmod.join_room_in_session
    def boom(*a, **k):
        raise ValueError("boom")
    monkeypatch.setattr(mmod, "join_room_in_session", boom)
    # also patch the reference in joined_room_context module namespace if present
    try:
        import daemon.services.joined_room_context as jrc
        if hasattr(jrc, "join_room_in_session"):
            monkeypatch.setattr(jrc, "join_room_in_session", boom)
    except Exception:
        pass

    result = await maybe_auto_join_tree_room(manager, instance_id="child-1", agent_id="ari")
    assert result is not None
    assert result.startswith("auto-join: skipped (") 
    eng.dispose()


# ── cap-held-after-reclaim skip ─────────────────────────────────────────
async def test_cap_held_after_reclaim_skip(tmp_path):
    """R9-3 / Phase 2 (T2.9) — the fixture is RE-SCOPED to the GLOBAL
    room: the cap the join hits is the GLOBAL room's cap (the room the
    child actually joins), not a legacy per-tree room's.

    ⚠️ The test's continued greenness is a side effect of the room's
    move — it is NOT evidence that the reclaim/cap semantics are
    unchanged (the plan-set's note: it must never be cited as an
    "unchanged behaviour" claim).
    """
    # fill room to 16 members (cap) with live members; new join should skip
    from tests.helpers.room_harness import make_room_engine, seed_instance, join_member, make_room
    from daemon.repositories.instance import SQLModelInstanceRepository
    from daemon.repositories.room.repository import RoomRepository
    from daemon.repositories.room.service import RoomChatService
    from daemon.services.joined_room_context import maybe_auto_join_tree_room
    from unittest.mock import MagicMock

    from daemon.services.joined_room_context import SYSTEM_ROOM_KIND_ARI, ARI_ROOM_NAME
    from daemon.repositories.room.models import SYSTEM_ROOM_TREE_SCOPE_ID
    eng = make_room_engine(tmp_path, "cap.db")
    seed_instance(eng, "root-1", None)
    repo = RoomRepository(eng)
    svc = RoomChatService(eng)
    r = repo.create_room(name=ARI_ROOM_NAME, tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
                         owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
                         owner_member_name="system", owner_agent_id="ari",
                         system_kind=SYSTEM_ROOM_KIND_ARI)
    rid = r["room"]["room_id"]
    # fill to cap (16 total incl owner => 15 more)
    for i in range(15):
        iid = f"m{i}"
        seed_instance(eng, iid, "root-1")
        join_member(eng, rid, iid, f"w{i}")
    instance_repo = SQLModelInstanceRepository(eng)
    manager = MagicMock()
    manager._room_chat_service = svc
    manager._instance_repository = instance_repo
    seed_instance(eng, "new-child", "root-1")
    result = await maybe_auto_join_tree_room(manager, instance_id="new-child", agent_id="ari")
    # RE-POINTED (M2): the default channel is cap-EXEMPT (M1 / D-ARR-5),
    # so a full room no longer refuses the join — the new member is
    # admitted and the cap error never fires.
    assert result is not None and "room join:" in result, result
    from daemon.repositories.room.repository import RoomRepository
    repo2 = RoomRepository(eng)
    members = repo2.list_members(room_id=rid, caller_instance_id="m0", active_only=True)
    assert len(members) == 17
    eng.dispose()


# ── name spy: tier-2 naming never invoked ──────────────────────────────
async def test_name_spy_tier2_not_invoked(tmp_path, monkeypatch):
    from tests.helpers.room_harness import make_room_engine, seed_instance
    from daemon.repositories.instance import SQLModelInstanceRepository
    from daemon.repositories.room.repository import RoomRepository
    from daemon.repositories.room.service import RoomChatService
    from daemon.services.joined_room_context import maybe_auto_join_tree_room
    from unittest.mock import MagicMock

    from daemon.services.room_naming import RoomNamingService
    called = {"n": 0}
    def spy(self, *a, **k):
        called["n"] += 1
        raise RuntimeError("tier2 should not be called")
    monkeypatch.setattr(RoomNamingService, "resolve_base_name", spy)

    eng = make_room_engine(tmp_path, "spy.db")
    seed_instance(eng, "root-1", None)
    seed_instance(eng, "child-1", "root-1")
    repo = RoomRepository(eng)
    svc = RoomChatService(eng)
    instance_repo = SQLModelInstanceRepository(eng)
    manager = MagicMock()
    manager._room_chat_service = svc
    manager._instance_repository = instance_repo
    await maybe_auto_join_tree_room(manager, instance_id="child-1", agent_id="ari")
    # tier2 spy should never have been invoked
    assert called["n"] == 0
    eng.dispose()


# ── broadcast called exactly once ────────────────────────────────────────
async def test_broadcast_called_once(tmp_path):
    from tests.helpers.room_harness import make_room_engine, seed_instance
    from daemon.repositories.instance import SQLModelInstanceRepository
    from daemon.repositories.room.repository import RoomRepository
    from daemon.repositories.room.service import RoomChatService
    from daemon.services.joined_room_context import maybe_auto_join_tree_room
    from unittest.mock import MagicMock, AsyncMock

    eng = make_room_engine(tmp_path, "broadcast.db")
    seed_instance(eng, "root-1", None)
    seed_instance(eng, "child-1", "root-1")
    repo = RoomRepository(eng)
    svc = RoomChatService(eng)
    svc.notify_spawn_join = AsyncMock()
    instance_repo = SQLModelInstanceRepository(eng)
    manager = MagicMock()
    manager._room_chat_service = svc
    manager._instance_repository = instance_repo
    await maybe_auto_join_tree_room(manager, instance_id="child-1", agent_id="ari")
    assert svc.notify_spawn_join.await_count == 1
    eng.dispose()


# ── foreign-same-name invisible + materialize-beside ────────────────────
async def test_foreign_same_name_materialize_beside(tmp_path):
    from tests.helpers.room_harness import make_room_engine, seed_instance
    from daemon.repositories.instance import SQLModelInstanceRepository
    from daemon.repositories.room.repository import RoomRepository
    from daemon.repositories.room.service import RoomChatService
    from daemon.services.joined_room_context import maybe_auto_join_tree_room, ARI_ROOM_NAME, SYSTEM_ROOM_KIND_ARI
    from unittest.mock import MagicMock

    eng = make_room_engine(tmp_path, "beside.db")
    seed_instance(eng, "root-1", None)
    repo = RoomRepository(eng)
    svc = RoomChatService(eng)
    # a user room named ari-room with system_kind NULL (foreign-same-name)
    repo.create_room(name=ARI_ROOM_NAME, tree_root_id="root-1", owner_instance_id="root-1",
                     owner_member_name="lead")  # system_kind defaults None
    instance_repo = SQLModelInstanceRepository(eng)
    manager = MagicMock()
    manager._room_chat_service = svc
    manager._instance_repository = instance_repo
    seed_instance(eng, "child-1", "root-1")
    result = await maybe_auto_join_tree_room(manager, instance_id="child-1", agent_id="ari")
    # should materialize beside (system room) and join
    assert result is not None and "room join:" in result
    eng.dispose()


# ── W19: materialize raise -> skipped (<class>) ────────────────────────
async def test_materialize_raise_skipped_class(tmp_path, monkeypatch):
    from tests.helpers.room_harness import make_room_engine, seed_instance
    from daemon.repositories.instance import SQLModelInstanceRepository
    from daemon.repositories.room.repository import RoomRepository
    from daemon.repositories.room.service import RoomChatService
    from daemon.services.joined_room_context import maybe_auto_join_tree_room, SYSTEM_ROOM_KIND_ARI, ARI_ROOM_NAME
    from unittest.mock import MagicMock

    eng = make_room_engine(tmp_path, "matraise.db")
    seed_instance(eng, "root-1", None)
    repo = RoomRepository(eng)
    svc = RoomChatService(eng)
    # make get_system_room return None and create_room raise
    async def boom(*a, **k):
        raise RuntimeError("boom")
    svc.create_room = boom
    instance_repo = SQLModelInstanceRepository(eng)
    manager = MagicMock()
    manager._room_chat_service = svc
    manager._instance_repository = instance_repo
    seed_instance(eng, "child-1", "root-1")
    result = await maybe_auto_join_tree_room(manager, instance_id="child-1", agent_id="ari")
    assert result is not None and result.startswith("auto-join: skipped (RuntimeError)")
    eng.dispose()


# ── Leader Decision #3: unconditional auto-join ────────────────────────
async def test_helper_level_explicit_join_yields_a_room_join_line(tmp_path):
    """B2 (helper level): the auto-join helper yields a room-join line
    for an Ari instance regardless of an explicit join_room. (The
    SPAWN-TOOL-level two-line case is
    ``test_explicit_join_yields_two_room_join_lines`` below — the two
    definitions used to share a name, so this one was DEAD code.)"""
    # At helper level: maybe_auto_join always returns a join line for an
    # Ari instance regardless of an explicit join_room, so a spawn that
    # also performed an explicit join carries two `room join:` lines.
    from tests.helpers.room_harness import make_room_engine, seed_instance
    from daemon.repositories.instance import SQLModelInstanceRepository
    from daemon.repositories.room.repository import RoomRepository
    from daemon.repositories.room.service import RoomChatService
    from daemon.services.joined_room_context import maybe_auto_join_tree_room, SYSTEM_ROOM_KIND_ARI, ARI_ROOM_NAME
    from unittest.mock import MagicMock

    eng = make_room_engine(tmp_path, "twojoin.db")
    seed_instance(eng, "root-1", None)
    seed_instance(eng, "child-1", "root-1")
    repo = RoomRepository(eng)
    svc = RoomChatService(eng)
    # pre-materialize the system room so auto-join joins (not materializes)
    legacy = repo.create_room(name=ARI_ROOM_NAME, tree_root_id="root-1", owner_instance_id="root-1",
                     owner_member_name="lead", system_kind=SYSTEM_ROOM_KIND_ARI)
    legacy_rid = legacy["room"]["room_id"]
    instance_repo = SQLModelInstanceRepository(eng)
    manager = MagicMock()
    manager._room_chat_service = svc
    manager._instance_repository = instance_repo
    result = await maybe_auto_join_tree_room(manager, instance_id="child-1", agent_id="ari")
    assert result is not None and "room join:" in result
    # R9-3 / Phase 3 (retire+carry semantics — owner: Phase 3): the
    # pre-materialized LEGACY per-tree room holds the
    # ('ari_room','active') slot the global room needs ⇒ the RECONCILE
    # retires it and the child joins the GLOBAL (sentinel-owned) room,
    # never the legacy one. The greenness is SEMANTIC, not coincidental:
    # without the reconcile the global room's creation is refused by the
    # DB-level invariant and the child would SKIP (R-XR-1).
    canonical = repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)
    assert canonical is not None, canonical
    assert repo.get_room(legacy_rid)["state"] == "closed"
    assert repo.get_member(legacy_rid, "child-1") is None
    assert repo.get_member(canonical["room_id"], "child-1") is not None
    # T4.7 — the ROOT-LINE SPELLING (owner: Phase 4): the join line
    # carries the SHORT ID in the UNCHANGED PRODUCER'S FORMAT — the
    # member name QUOTED, the naming suffix riding the line. The hard-
    # coded 'owner' name is GONE (the B2 branch was deleted in Phase 2:
    # its probe was instance-scoped, not role-scoped ⇒ it could return
    # the FALSE name).
    expected_short_id = short_id_member_name("child-1", set())
    assert (
        _member_name_for(repo, canonical["room_id"], "child-1")
        == expected_short_id
    )
    assert result == (
        f"room join: room={canonical['room_id']} "
        f"member_name='{expected_short_id}' "
        "(naming: tier 1 parent-provided)"
    ), result
    # no skip stamp on success
    from sqlmodel import Session as _S
    with _S(instance_repo.engine) as s:
        from daemon.repositories.instance.models import Instance
        inst = s.get(Instance, "child-1")
        md = inst.instance_metadata if inst else {}
        assert not (isinstance(md, dict) and md.get("ari_room_auto_join", {}).get("status") == "skipped")
    eng.dispose()


# ── B2: SPAWN-TOOL level — explicit join_room + unconditional auto-join ──
#
# Leader Decision #3: the auto-join is UNCONDITIONAL — an explicit
# ``join_room`` does NOT suppress it. The spawn result therefore
# carries TWO ``room join:`` lines (the explicit one + the auto one)
# and the child holds an ACTIVE membership in BOTH rooms.
SPAWN_CALLER = "11111111-1111-1111-1111-111111111111"
SPAWN_TREE_ROOT = "22222222-2222-2222-2222-222222222222"


def _spawn_manager(engine, svc, spawn_sim, tree_root=SPAWN_TREE_ROOT):
    from unittest.mock import MagicMock, AsyncMock
    from daemon.services.room_naming import RoomNamingService

    manager = MagicMock()
    manager.ensure_mcp_preloaded = AsyncMock(return_value=None)
    manager.config.llm.allowed_models = []
    manager.config.llm.model_quick = "quick-model"
    manager.config.llm.model = "fallback-model"
    manager._project_repository = MagicMock()
    manager._instance_repository = MagicMock()
    manager._instance_repository.get.return_value = None
    manager._instance_repository.get_tree_root_id.return_value = tree_root
    manager._instance_repository.count_children.return_value = 0
    manager._room_chat_service = svc
    manager._room_naming_service = RoomNamingService(manager)
    manager.spawn_instance = MagicMock(side_effect=spawn_sim)
    # The ASYNC facade the tool body awaits (f1-offloop-route) —
    # delegates to the SAME sync stub (assertions keep their meaning).
    manager.spawn_instance_async = AsyncMock(
        side_effect=lambda **kw: manager.spawn_instance(**kw)
    )
    manager._lifecycle_service._format_model_fallback_notice = MagicMock(return_value="")
    return manager


async def _run_spawn(manager, **params) -> str:
    from unittest.mock import MagicMock, patch
    from daemon.tools.instance import create_instance_tools

    tools = create_instance_tools(
        manager, current_instance_id=SPAWN_CALLER, agent_id="tester"
    )
    spawn_tool = next(t for t in tools if getattr(t, "name", "") == "spawn_instance")
    fake_registry = MagicMock()
    fake_registry.get_version.return_value = MagicMock(snapshot_enabled=False)
    fake_registry.get_resolved.return_value = MagicMock(snapshot_enabled=False)
    # The auto-join agent-id ladder (M2) resolves the spawn argument
    # through the registry FIRST — the fake must mirror the real
    # resolver's identity resolution for the agents the spawn tool
    # exercises (an unknown spelling resolves to None).
    fake_registry.resolve_to_id.side_effect = lambda x: (
        x if x in ("ari", "worker") else None
    )
    with patch("daemon.tools.instance._check_team_membership", return_value=None):
        with patch("daemon.registry.get_registry", return_value=fake_registry):
            result = await spawn_tool.coroutine(**params)
    return result if isinstance(result, str) else str(result)


@pytest.mark.asyncio
async def test_explicit_join_yields_two_room_join_lines(tmp_path):
    """B2: an Ari spawn with an explicit ``join_room`` produces TWO
    ``room join:`` lines and an ACTIVE membership in BOTH rooms."""
    from unittest.mock import MagicMock
    from daemon.repositories.room import RoomChatService, RoomRepository
    from tests.helpers.room_harness import (
        _make_spawn_sim,
        make_room,
        make_room_engine,
        seed_instance,
    )

    eng = make_room_engine(tmp_path, "spawn_two_join.db")
    seed_instance(eng, SPAWN_CALLER, None)
    seed_instance(eng, SPAWN_TREE_ROOT, None)
    repo = RoomRepository(eng)
    svc = RoomChatService(eng)
    explicit_room = make_room(
        repo, tree_root=SPAWN_TREE_ROOT, owner=SPAWN_CALLER
    )
    calls: list[dict] = []
    spawn_sim = _make_spawn_sim(eng, calls)
    manager = _spawn_manager(eng, svc, spawn_sim)

    result = await _run_spawn(
        manager,
        agent_id="ari",
        instance_name="scout",
        join_room=explicit_room,
        member_name="Scout",
    )
    assert result.startswith("Successfully spawned instance:"), result
    # TWO room join lines — the explicit one and the auto-join one.
    assert result.count("room join:") == 2, result
    # BOTH rooms carry an ACTIVE membership row for the child.
    child_id = calls[0]["instance_id"]
    explicit_member = repo.get_member(explicit_room, child_id)
    assert explicit_member is not None and explicit_member["state"] == "active"
    from daemon.repositories.room.models import ChatRoom, ChatRoomMember
    from sqlmodel import Session as _S, select as _select
    with _S(eng) as s:
        ari_rooms = list(
            s.exec(
                _select(ChatRoom).where(
                    ChatRoom.name == "ari-room", ChatRoom.state == "active"
                )
            ).all()
        )
    assert len(ari_rooms) == 1, ari_rooms
    auto_member = repo.get_member(ari_rooms[0].room_id, child_id)
    assert auto_member is not None and auto_member["state"] == "active"
    # T4.7 — the ROOT-LINE SPELLING (owner: Phase 4): the AUTO-join
    # line carries the SHORT ID in the UNCHANGED PRODUCER'S FORMAT — the
    # member name QUOTED, the naming suffix riding the line (the hard-
    # coded 'owner' name is GONE: the B2 branch was deleted in Phase 2
    # — its probe was instance-scoped, not role-scoped ⇒ it could
    # return the FALSE name).
    expected_short_id = short_id_member_name(child_id, set())
    assert auto_member["member_name"] == expected_short_id, auto_member
    assert (
        f"room join: room={ari_rooms[0].room_id} "
        f"member_name='{expected_short_id}' "
        "(naming: tier 1 parent-provided)"
    ) in result, result
    # NO skip stamp on the success path.
    from daemon.repositories.instance.models import Instance
    with _S(eng) as s:
        inst = s.get(Instance, child_id)
        md = inst.instance_metadata if inst is not None else {}
    assert not (
        isinstance(md, dict)
        and (md.get("ari_room_auto_join") or {}).get("status") == "skipped"
    ), md
    eng.dispose()


@pytest.mark.asyncio
async def test_spawn_tool_materialize_raise_still_succeeds(tmp_path):
    """W19: a materialize raise leaves the SPAWN successful and the
    result carries ``auto-join: skipped (<class>)``."""
    from daemon.repositories.room import RoomChatService, RoomRepository
    from tests.helpers.room_harness import (
        _make_spawn_sim,
        make_room,
        make_room_engine,
        seed_instance,
    )
    from unittest.mock import AsyncMock

    eng = make_room_engine(tmp_path, "spawn_matraise.db")
    seed_instance(eng, SPAWN_CALLER, None)
    seed_instance(eng, SPAWN_TREE_ROOT, None)
    repo = RoomRepository(eng)
    svc = RoomChatService(eng)
    explicit_room = make_room(repo, tree_root=SPAWN_TREE_ROOT, owner=SPAWN_CALLER)
    calls: list[dict] = []
    spawn_sim = _make_spawn_sim(eng, calls)
    manager = _spawn_manager(eng, svc, spawn_sim)
    # the materialize raises
    svc.create_room = AsyncMock(side_effect=RuntimeError("materialize boom"))

    result = await _run_spawn(
        manager,
        agent_id="ari",
        instance_name="scout",
        join_room=explicit_room,
        member_name="Scout",
    )
    assert result.startswith("Successfully spawned instance:"), result
    assert "auto-join: skipped (RuntimeError)" in result, result
    eng.dispose()


# ── B4: the PATH-2 join is OFF-LOOP ────────────────────────────────────
def test_no_session_commit_in_async_body():
    """The AST pin: no ``session.commit(`` / ``session.rollback(`` may
    appear DIRECTLY in an ``async def`` body of the module (every DB
    touch runs in ``asyncio.to_thread``)."""
    import ast
    path = REPO_ROOT / "daemon" / "services" / "joined_room_context.py"
    tree = ast.parse(path.read_text())
    offenders = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.AsyncFunctionDef):
            continue
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
                if sub.func.attr in ("commit", "rollback"):
                    offenders.append((node.name, sub.func.attr, sub.lineno))
    assert offenders == [], offenders
