# Acceptance Test — Two Ari Instances Under Two Tree Roots Reach Each Other Through The One Room

**Lane:** `/home/nea/ensemble-src-wt-ari-nest-room` · branch `feature/ari-nest-room` · worktree HEAD `2ff135c74dd4f9fd120f0dfca7c192b317226058` (**A-5** — one commit above `d9db17884cb…`, touching two prompt-versioning test files only; no plan-cited seam differs — see `plan-overview.md` §11).
**Status:** PLANNING ONLY. **No test file is created by this document** — what follows is the specification of the test, precise enough to implement without re-deriving anything.
**This test IS the acceptance criterion.** Tonight's defect is precisely that it cannot pass.

---

## 1. The criterion in one sentence

> **Instance A under tree root X and instance B under tree root Y both auto-join the ONE predefined Ari Room; A posts into it; B reads the same room and sees A's post.**

Today this is impossible: the auto-join materialises **one room per tree root** (`daemon/services/joined_room_context.py:276-283`), the tree roots differ, so A and B land in **two different rooms**; and if they are forced into one room, the admission predicate refuses the join (`daemon/repositories/room/membership.py:275-281` → `"cross-tree join"`, `daemon/tools/instance.py:3212-3218`).

---

## 2. The test file

**NEW:** `tests/unit/tools/test_ari_room_nest_reachability.py`

**Placement rationale:** the sibling suite for the auto-join lives at `tests/unit/tools/test_instance_auto_join.py` (the acceptance surface of the predecessor lane, per `research-findings-mig-ids.md` §5), and the file drives `maybe_auto_join_tree_room` + the real room tools — exactly this test's job. A separate file keeps the **nest-wide** contract greppable and keeps the predecessor file's re-derived per-tree expectations (plan-overview Phase 7 §7.2) separate from the new invariant.

**Style:** the house style of the room suites — `from __future__ import annotations`, `pytest.mark.asyncio` for the async cases, a `tmp_path` file-backed SQLite engine, `eng.dispose()` in a `finally`/fixture teardown.

---

## 3. The harness entry points (all cited)

| Need | Entry point | Where |
|---|---|---|
| A real, file-backed SQLite engine (FK pragma ON, WAL, busy timeout) — **not** `:memory:` | `make_room_engine(tmp_path, name)` | `tests/helpers/room_harness.py:49-70` |
| An instance row (**agent `"ari"` by default**) | `seed_instance(eng, instance_id, parent_id=None, status="idle")` | `tests/helpers/room_harness.py:73-90` |
| A direct membership-row insert (bypassing the registry) | `join_member(eng, room_id, instance_id, member_name)` | `tests/helpers/room_harness.py:93-111` |
| The two-tree fixture shape (**`foreign_root`**) | the `tree` fixture: `grand-1 (root) → parent-1 (owner) → {child-1, child-2}` **plus `other-root`** | `tests/unit/repositories/test_room_membership.py:87-100` |
| The auto-join's manager double | `MagicMock()` carrying `manager._room_chat_service = RoomChatService(eng)` and `manager._instance_repository = SQLModelInstanceRepository(eng)` | `tests/unit/tools/test_instance_auto_join.py:114-148` (the `_manager` shape at `:120-125`, `:146-148`) |
| The room tools, driven as an agent would | `create_room_tools(manager, current_instance_id=..., agent_id=...)` → `{t.name: t for t in ...}`; call via `await tools["room_post"].ainvoke({...})` | `daemon/tools/room.py:514-534`; the call shape at `tests/unit/tools/test_room_tools.py:89-99`, `:143-149` |
| The delivery/lifecycle seams the room tools touch | `manager._room_delivery_service = RoomDeliveryService(manager, svc)`, `manager.has_live_graph_task`, `manager.set_injection`, `manager.enqueue_message`, `manager.get_queue_stats` | `tests/unit/tools/test_room_tools.py:53-71` |

**The per-turn post cap needs no setup:** `RoomPostTurnCap.peek` reads the manager-level counter registry; with a `MagicMock` manager the registry entry never matches the turn key, so `spent = 0` and the budget is not spent (`daemon/services/room_post_cap.py:123-147`; the `_post_cap` degrade-to-no-budget posture, `daemon/tools/room.py:313-330`). The existing happy-path test proves it.

---

## 4. The acceptance test — arrange / act / assert

### 4.1 Arrange

| Instance | `parent_id` | Tree root | Agent | Role in the test |
|---|---|---|---|---|
| `root-x` | `None` | **itself** (`root-x`) | ari (harness default) | tree root X |
| `root-y` | `None` | **itself** (`root-y`) | ari (harness default) | tree root Y |
| `ari-a` | `"root-x"` | **root-x** | ari | **the poster** |
| `ari-b` | `"root-y"` | **root-y** | ari | **the reader** |

**Why the tree roots are separate instances with `parent_id=None`:** that is the **production shape** for the defect — every job/schedule fire is its own tree root (`instance_mode=new_instance` → `parent_id NULL` → `daemon/repositories/instance/repository.py:840-858`). Making A and B children of two distinct roots proves the scope difference exactly as it occurs in production.

(The two-tree fixture pattern of `test_room_membership.py:87-100` is the same shape with the `foreign_root` member — the acceptance test generalises it to the **auto-join + real tools** path.)

### 4.2 Act

1. `line_a = await maybe_auto_join_tree_room(manager, instance_id="ari-a", agent_id="ari")`
2. `line_b = await maybe_auto_join_tree_room(manager, instance_id="ari-b", agent_id="ari")`
3. Resolve the room **from the DB row** (B6): query the `ari_room` rows and take the row's `room_id` — `rooms = select(ChatRoom).where(ChatRoom.system_kind == SYSTEM_ROOM_KIND_ARI)`; `rid = rooms[0].room_id if rooms else ARI_ROOM_ID`. **Do NOT call the Phase-1 machinery read here** — the Phase-1 method (T-1.3) is absent at HEAD, so on BASE it would raise `AttributeError` (an **ERROR**, not the promised behavioural failure). The Phase-1 read is exercised by the **guards**, not by the criterion.
4. Build the tools **as the caller**: `tools_a = {t.name: t for t in create_room_tools(manager, current_instance_id="ari-a", agent_id="ari")}` (and the same for `ari-b`).
5. **A posts:** `raw_post = await tools_a["room_post"].ainvoke({"room_id": rid, "text": "milestone: nest room reachable"})`
6. **B reads:** `raw_read = await tools_b["room_read"].ainvoke({"room_id": rid})`

### 4.3 Assert (the acceptance criterion)

| # | Assertion | Why it matters |
|---|---|---|
| A-1 | `raw_post` does **not** start with `"Error:"` and parses as JSON with `seq == 1` | A's post landed |
| A-2 | `raw_read` does **not** start with `"Error:"` and its payload **contains A's text** | **B (a different tree) read A's post — the headline criterion** |
| A-3 | The payload of `raw_read` names A as the author — the **`author`** field equals **ari-a's member NAME**, resolved from `chatroom_members` in the test | The message is attributed to A, not invented. **NC-4 / B7 (leader item 7):** the read payload carries **member names, never instance ids** — the message projection is `"author": m.get("author_name")` (`daemon/tools/room.py:1056`) and the roster's `_member_dict` projects `member_name`/`role`/`state`/`agent_id` (`daemon/tools/room.py:345-355`) ⇒ the assertion compares the **`author` field** against ari-a's **member name** (under the pinned `owner_member_name="owner"` default, `repository.py:499`, that name is `"owner"`). **The assertion still FAILS on BASE** — there the cross-tree read is refused (`room-not-found`), so A-2 fails first |
| A-4 | Exactly **one** row exists in `chatrooms` with `system_kind == 'ari_room'` | There is ONE predefined room, not one per tree |
| A-5 | That row's `room_id == ARI_ROOM_ID` and its `tree_root_id == NEST_SCOPE_ID` | The identity is pinned and the scope is the nest |
| A-6 | That room has exactly **two** ACTIVE membership rows — `ari-a` and `ari-b` | Both instances joined the same room; no second room exists for either tree |
| A-7 | `ari-a`'s row is `role == "owner"` (the materialiser is the provisional convener) and `ari-b`'s is `role == "child"` | The owner is a live Ari instance (not a sentinel). **M-8 fallback, stated here (the fixture's convener is a CHILD):** `ari-a` is a child of `root-x`, so **no root member exists** and the convener falls back to the earliest-joined ACTIVE member — `ari-a` — whose **ancestors (`root-x`) then gain read**. That is the **d4** consequence (the frozen predicate is untouched), **not** a widening — see the amended `design-decisions.md` §4.2 (C-2/C-3) |
| A-8 | `line_a` and `line_b` both contain the **same** `room={rid}` | The two join lines agree on the room |

**A-2 is the acceptance criterion. A-1 … A-8 are its supporting invariants — a run that passes A-2 but fails any of A-4…A-8 has NOT met the spec.**

### 4.4 What the test looks like today (before this lane)

| Step | Today |
|---|---|
| 1–2 | Each call materialises **its own** room: `ari-a` gets a room scoped to `root-x`, `ari-b` a room scoped to `root-y` — two rows, two `system_kind='ari_room'` rows (the same shape as the 17 measured in production). |
| 3 | `get_system_room_by_id` **does not exist**; the nest room is absent. |
| 5 | A posts into **its** room. |
| 6 | B reads **its** room — A's post is **not there** ⇒ A-2 fails. |

And the forced variant (both instances pointed at one room id) is refused at admission: `RoomJoinCrossTreeError` → `"ERROR: spawn refused — room join rejected: cross-tree join. …"` (`daemon/tools/instance.py:3212-3229`).

---

## 5. The test skeleton (specification — the implementer writes the file)

```python
"""Nest-wide Ari Room — the CROSS-TREE REACHABILITY acceptance test.

Two Ari instances under TWO DIFFERENT tree roots must reach each
other through the ONE predefined Ari Room.  This is the acceptance
criterion for the ari-nest-room lane; before the lane it cannot pass
(the room was materialised per tree root and the admission predicate
refused the cross-tree join).

Harness: tests/helpers/room_harness.py (real file-backed SQLite).
Seams:   daemon/services/joined_room_context.maybe_auto_join_tree_room
         daemon/tools/room.create_room_tools  (the REAL tool bodies)
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlmodel import Session, select

from daemon.repositories.instance import SQLModelInstanceRepository
from daemon.repositories.room import RoomChatService, RoomRepository
from daemon.repositories.room.models import ChatRoom, ChatRoomMember
from daemon.services.joined_room_context import maybe_auto_join_tree_room
from daemon.services.room_delivery import RoomDeliveryService
from daemon.tools.room import create_room_tools
from tests.helpers.room_harness import make_room_engine, seed_instance

# ── N1 / F-16 — THE PINNED CONSTANTS + A BEHAVIOURAL BASE FAILURE ─────
# The ONE criterion NEVER imports the Phase-1 module
# (`daemon/repositories/room/system_room`) and never calls the Phase-1
# machinery read: the room id is RESOLVED FROM THE DB ROW below.  On BASE
# the testcase is therefore COLLECTED and fails ON THE ASSERTIONS — A-2
# (the two Ari reach two DIFFERENT rooms) — a BEHAVIOURAL failure, not a
# collection error and not an import error.
# F-16 — this block PINS the constants choice: the three literals below MUST
# equal the Phase-1 module's exports (T-1.1) — the test file and the module
# are ONE contract, and the implementer changes them together.
# (The `maybe_auto_join_tree_room` / `create_room_tools` imports above DO
# exist on BASE, so they stay at module level.)
ARI_ROOM_ID = "00000000-0000-4000-8000-000000000001"   # F-16 — the pinned room id
NEST_SCOPE_ID = "__nest__"                               # F-16 — the scope sentinel
SYSTEM_ROOM_KIND_ARI = "ari_room"                        # F-16 — the kind marker


def _manager(eng):
    """The manager double: the auto-join seams + the room-tool seams."""
    m = MagicMock()
    svc = RoomChatService(eng)
    m._room_chat_service = svc
    m._instance_repository = SQLModelInstanceRepository(eng)
    m._room_delivery_service = RoomDeliveryService(m, svc)
    m.has_live_graph_task = MagicMock(return_value=False)
    m.set_injection = MagicMock()
    m.enqueue_message = AsyncMock(return_value=MagicMock(queued=True))
    m.get_queue_stats = AsyncMock(return_value={"pending_count": 0, "processing_count": 0})  # NC-8 — the house precedent uses AsyncMock (`tests/unit/tools/test_room_tools.py:60-61`); a MagicMock would raise on `await` and the seam's `except Exception` would swallow it
    return m


def _tools(manager, instance_id, agent_id="ari"):
    return {
        t.name: t
        for t in create_room_tools(
            manager, current_instance_id=instance_id, agent_id=agent_id
        )
    }


@pytest.mark.asyncio
async def test_two_ari_instances_under_two_tree_roots_reach_each_other(tmp_path):
    eng = make_room_engine(tmp_path, "ari_nest_reach.db")
    try:
        repo = RoomRepository(eng)
        manager = _manager(eng)

        # ── arrange: TWO tree roots, ONE Ari under each ──────────────
        seed_instance(eng, "root-x", None)
        seed_instance(eng, "root-y", None)
        seed_instance(eng, "ari-a", "root-x")
        seed_instance(eng, "ari-b", "root-y")

        # ── act: both Ari instances auto-join ────────────────────────
        line_a = await maybe_auto_join_tree_room(manager, instance_id="ari-a", agent_id="ari")
        line_b = await maybe_auto_join_tree_room(manager, instance_id="ari-b", agent_id="ari")

        # ── resolve the room id FROM THE DB ROW (N1) ──────────────────
        # No Phase-1 import, no Phase-1 machinery read: on BASE two PER-TREE
        # rooms exist (one per root) → `rid` is one of them → the cross-tree
        # read fails, and the `len(rooms) == 1` assertion below fails with 2.
        with Session(eng) as s:
            rooms = list(
                s.exec(
                    select(ChatRoom).where(ChatRoom.system_kind == SYSTEM_ROOM_KIND_ARI)
                ).all()
            )
        rid = rooms[0].room_id if rooms else ARI_ROOM_ID

        # A posts ...
        raw_post = await _tools(manager, "ari-a")["room_post"].ainvoke(
            {"room_id": rid, "text": "milestone: nest room reachable"}
        )
        # ... and B, under a DIFFERENT tree, reads it.
        raw_read = await _tools(manager, "ari-b")["room_read"].ainvoke({"room_id": rid})

        # ── assert ───────────────────────────────────────────────────
        assert not raw_post.startswith("Error:"), raw_post
        assert json.loads(raw_post)["seq"] == 1, raw_post

        assert not raw_read.startswith("Error:"), raw_read
        assert "milestone: nest room reachable" in raw_read, raw_read

        # A-3 (NC-5 + **B7** — leader item 7) — the payload's AUTHOR field is
        # the MEMBER NAME: the message projection is "author": author_name
        # (`daemon/tools/room.py:1056`) and the roster's `_member_dict`
        # projects member_name/role/state/agent_id and NO instance id
        # (`daemon/tools/room.py:345-355`).  So resolve ari-a's member name
        # from the DB and compare THAT (under the pinned owner_member_name
        # default it is "owner" — `daemon/repositories/room/repository.py:499`).
        # The assertion is NOT weakened: on BASE the read is refused
        # ("room-not-found"), so A-2 fails FIRST and this line never runs.
        with Session(eng) as s:
            ari_a_name = s.exec(
                select(ChatRoomMember.member_name).where(
                    ChatRoomMember.room_id == ARI_ROOM_ID,
                    ChatRoomMember.instance_id == "ari-a",
                )
            ).one()
        payload = json.loads(raw_read) if raw_read.lstrip().startswith("{") else raw_read
        author = payload["messages"][0]["author"] if isinstance(payload, dict) else ""
        assert author == ari_a_name, (author, ari_a_name, payload)

        with Session(eng) as s:
            rooms = list(s.exec(select(ChatRoom).where(ChatRoom.system_kind == SYSTEM_ROOM_KIND_ARI)).all())
            assert len(rooms) == 1, [r.room_id for r in rooms]
            assert rooms[0].room_id == ARI_ROOM_ID, rooms[0].room_id
            assert rooms[0].tree_root_id == NEST_SCOPE_ID, rooms[0].tree_root_id
            members = list(
                s.exec(
                    select(ChatRoomMember).where(
                        ChatRoomMember.room_id == ARI_ROOM_ID,
                        ChatRoomMember.state == "active",
                    )
                ).all()
            )
            assert {m.instance_id for m in members} == {"ari-a", "ari-b"}, members
            by_iid = {m.instance_id: m.role for m in members}
            assert by_iid["ari-a"] == "owner", by_iid
            assert by_iid["ari-b"] == "child", by_iid

            # A-8 (NC-5) — BOTH join lines name the SAME room.
            assert "room=" in line_a and "room=" in line_b, (line_a, line_b)
            assert (
                line_a.split("room=")[1].split()[0] == line_b.split("room=")[1].split()[0]
            ), (line_a, line_b)
    finally:
        eng.dispose()
```

**Skeleton notes:**
- **B6 — there is NO Phase-1 import in this file, at any level.** The Phase-1 constants home (`daemon/repositories/room/system_room.py`, plan-overview T-1.1) is **not** imported: the criterion uses the **locally pinned literals** (the F-16 block above). A module-level import of the Phase-1 module would raise `ImportError` **at collection** on BASE ⇒ the whole file would fail to collect ⇒ the BASE verdict would be hollow. **The Phase-1 module is exercised by the guards, which import it function-locally (see §6's import discipline).**

**NA-10 — the import COUNT, reconciled with the file as it now stands:** the criterion file's module-level imports are **TEN** (excluding `from __future__ import annotations` and `import json`): `unittest.mock` (`AsyncMock`, `MagicMock`) · `pytest` · `sqlmodel` (`Session`, `select`) · `daemon.repositories.instance` (`SQLModelInstanceRepository`) · `daemon.repositories.room` (`RoomChatService`, `RoomRepository`) · `daemon.repositories.room.models` (`ChatRoom`, `ChatRoomMember`) · `daemon.services.joined_room_context` (`maybe_auto_join_tree_room`) · `daemon.services.room_delivery` (`RoomDeliveryService`) · `daemon.tools.room` (`create_room_tools`) · `tests.helpers.room_harness` (`make_room_engine`, `seed_instance`). **Every one of them resolves at HEAD** (machine-checked by the approver's V-C) and **none** of them is a Phase-1 name. (An earlier note said **seven**; the file as it now stands has **ten** — this is the accurate count.)
- **N1 — the criterion does NOT use the Phase-1 machinery read.** The Phase-1 read (T-1.3) is exercised by the **guards** (supporting coverage) — the criterion itself resolves the room id from the **DB row**, so BASE fails **behaviourally**.
- **F-16 — the constants choice is pinned by this file.** The three literals in the pinned block MUST equal the Phase-1 module's exports (T-1.1); the implementer changes them together, in one commit.
- The `try/finally` + `eng.dispose()` matches the house harness discipline (the caller owns disposal — `tests/helpers/room_harness.py:49-70`).
- `raw_read`'s payload shape: the room read returns the messages plus the roster epilogue (`daemon/tools/room.py:1017-1031`); the **text containment** assertion is deliberately shape-agnostic (the payload may be JSON or text) so the test pins the **behaviour**, not the response format.

---

## 6. The guard set (companion tests — the acceptance test's surroundings)

Each guard is a named case in the same file (or the named sibling file). They are **not** the acceptance criterion; they are the invariants that keep it true.

**G-1…G-11** are the landed lane's supporting guards. **G-12…G-17** are the **architecture review's SUPPORTING COVERAGE** (`architecture-recommendation.md` §6) — **NOT** the acceptance criterion. **The ONE acceptance criterion remains the function in §5** (`test_two_ari_instances_under_two_tree_roots_reach_each_other`), with its arrange/act/assert **A-1…A-8** and its **BASE-must-fail-A-2** non-vacuity rule **kept verbatim**.

**B6 — THE IMPORT DISCIPLINE (binding on every guard in this file).** The ONE criterion and the guards may live in the same file, so a **module-level** import of any name that does not exist at HEAD would raise `ImportError` **at collection** ⇒ the whole file (the criterion included) would fail to collect on BASE ⇒ the BASE verdict would be hollow. Therefore, for **every** name that this lane introduces — `RoomJoinAriOnlyError` (G-1), `get_system_room_by_id` (G-16), the Phase-1 constants module, the boot pass, the prune sweeper — **exactly one** of these two shapes is used, and never a module-level import:

1. **a function-local import INSIDE the guard body** — `def test_g16_pinned_pk_loser(): from daemon.repositories.room.repository import RoomRepository as R; ...` — the guard then **fails on BASE with a missing-name error**, which is **supporting coverage only** and does not touch the criterion's verdict; **or**
2. **the guard moves to a SIBLING file** (e.g. `tests/unit/services/test_ari_room_boot_pass.py`) — then the import may be module-level in that file, because that file's collection failure cannot affect the criterion's file.

**The criterion's own file imports only names that exist at HEAD.** The two guards that name new symbols (**G-1** → `RoomJoinAriOnlyError`, **G-16** → `get_system_room_by_id`) take shape (1) or (2) — never a module-level import.

| # | Guard | Where | Assertion |
|---|---|---|---|
| G-1 | **The room is ari-only** | same file | A **non-Ari** instance (`seed_instance` with a non-ari agent, or a direct `Instance` row with `agent_id="worker"`) under a third tree root is refused at admission with the new typed `RoomJoinAriOnlyError` / the `ari-only` refusal token — **and holds no membership row**. |
| G-2 | **The nest room is the ONLY system room** | same file | After both joins, `SELECT COUNT(*) FROM chatrooms WHERE system_kind='ari_room'` == 1 (guards the double-materialization race the pinned id prevents). |
| G-3 | **The explicit `join_room` overlap is harmless** | same file | An explicit `join_room=<nest id>` at spawn for an Ari that the auto-join also joins produces **one** membership row (the idempotent step) — and the predecessor's two-`room join:`-lines shape is preserved. |
| G-4 | **A non-member OUTSIDE the owner-ancestry chain cannot read the nest room** | same file | An instance with no membership **and no ancestry path to the convener** (e.g. a **sibling tree's** non-member — **NOT `root-x`**, which IS an ancestor of the convener in this fixture and is therefore readable under the M-8 fallback) reads the nest room → `room-not-found` (`daemon/tools/room.py:993-999`) — the fail-closed read predicate is unchanged (hard constraint 1). |
| G-5 | **The prune removes membership, not the instance** | NEW `tests/unit/services/test_ari_room_prune.py` | A seeded stale member (activity 8 days old) is `state='left'` after one sweep **and its `instances` row still exists with the same `status`**; a fresh member stays `active`. |
| G-6 | **The prune never calls an instance-deletion path** | same | The sweeper's write set is bounded: assert the instance row is untouched **and** that the delete/spy seams (`repository.delete`, `hard_delete_tree`, the project delete) were **not** called during the sweep. |
| G-7 | **The GC never purges the nest room** | `tests/unit/services/test_room_gc_sweeper.py` | A quiet nest room (no posts for > 72 h, no live participant) is **skipped** with the reason `system-room-purge-exempt`; the 17 **legacy** rooms are **not** shielded (the immunity is identity-scoped). |
| G-8 | **The nest room is not closable** | `tests/unit/repositories/test_room_close_producer.py` | `room_close` on the nest room → a typed refusal; the room stays `active`. |
| G-9 | **The convener handover** | NEW, in the prune suite | When the owner's instance row is terminal, the sweep promotes the next ACTIVE member to `role='owner'` and updates `chatrooms.owner_instance_id`; the old owner's row becomes retirable. |
| G-10 | **The retirement migration** | `tests/migration/test_retire_per_tree_ari_rooms.py` | The **seven** cases **MC-1…MC-7** of [`migration-and-rollback.md`](migration-and-rollback.md) §7 (NF-W3: the old string named the architecture-review amendment-id series, which they collided with). |
| G-11 | **The spawn-site census is unchanged** | `tests/unit/tools/test_instance_auto_join.py:195-235` | `len(hits) == 9` still holds — this lane adds no hook site. **Re-derive only if a hook site moves.** |
| **G-12** | **spawn-path coverage** (review §6) — **SUPPORTING COVERAGE** | same file | **NF-W5 — two spellings:** (a) `agent_id="ari"` ⇒ an ACTIVE membership row in the nest room; (b) `agent_id="agents/ari"` (the path/alias spelling) ⇒ **also** an ACTIVE membership row — the resolved-id path (W-1) must not be gated by the spelling. **W-9 — drive the SPAWN TOOL** (or `spawn_instance_with_mcp`), **not** `manager.spawn_instance` — the tool path carries the hook; `manager.spawn_instance` contains **zero** auto-join calls, so a `manager.spawn_instance(...)` call can never produce a membership row and G-12 would fail as originally specified. Vehicle: the existing pack shape at `tests/unit/tools/test_instance_auto_join.py:736` (the spawn tool + the patched registry + `_check_team_membership`). Assertion: spawn ⇒ an **ACTIVE membership row** in the nest room — the **wiring**, not a direct helper call (the criterion calls `maybe_auto_join_tree_room` directly, so without this guard a lane that hooked nothing would still pass A-1…A-8). Catches the review's **gap 1** |
| **G-13** | **backfill** (review §6) — **SUPPORTING COVERAGE** | same file | a **pre-existing live ari row** ⇒ joined **without any spawn** (M-2b). The assertion is the **canonical gate**: `COUNT(active members of the nest room) == COUNT(non-terminal AND fresh ari instances)` after the boot-time adoption sweep (NF-C3 — the old string said "live ari instances"). Catches **M-2** |
| **G-14(a)** | **revive — the `send_message` path** (review §6; **B3-guard**) — **SUPPORTING COVERAGE** | same file | COMPLETED → `send_message` ⇒ **re-joined** — the terminal→RUNNING flip at `daemon/services/instance_messaging.py:2975` (inside `_prepare_enqueued_message`, def `:2531`) re-enters the auto-join (M-2c; that file carries **zero** auto-join references at HEAD `d9db17884`). Catches **M-2** on the enqueue leg |
| **G-14(b)** | **revive — the MANAGER path** (review §6) — **SUPPORTING COVERAGE** | same file | COMPLETED/TERMINATED → revived through the **manager** lane (`_revive_terminal_instance`, `daemon/manager.py:12702`; the status→RUNNING flip at `:12790-12796` — the deferred-row-resume / report-delivery / turn-start lane) ⇒ **re-joined**. **B3-guard — the two legs are SEPARATE guards on purpose**: the enqueue leg does **not** route through the manager helper (`daemon/manager.py:15761`, `report_delivery_recovery.py:1820`, `daemon/services/instance_messaging.py:4306-4312` are the manager-helper callers), so **a lane that patches only one site MUST fail the suite** — G-14(a) covers the `send_message` leg and G-14(b) this one. Catches **M-2** on the manager leg |
| **G-15** | **LEFT-row re-join** (review §6) — **SUPPORTING COVERAGE** | same file | prune, then re-join ⇒ **ONE** ACTIVE row, **no `IntegrityError`**, **no `skipped` stamp** (the three-state upsert, M-1). Catches **M-1** |
| **G-16** | **pinned-PK loser** (review §6) — **SUPPORTING COVERAGE** | same file | **R-A / NF-C5 — the M-10 sub-case, both variants:** with the pinned id **pre-occupied by a FOREIGN `system_kind` row** ⇒ the self-heal arm clears it and the **S14 re-read proceeds and the join lands**; with the pinned id **pre-occupied by a pre-closed `ari_room`** ⇒ the re-open arm restores it and the join lands. **W-10 — DEFEAT the materialisation lock** (patch the dedicated nest-room materialisation lock to a no-op) so two materialisations genuinely interleave: run them **concurrently** ⇒ **exactly one `chatrooms` row** AND the **loser returns a join line** — **no `skipped` stamp**, **no `ari_room_auto_join` skip metadata** (the S14 path, M-3; the pinned lock outside the evictable registry, M-7, is defence in depth and must not mask the loser path). **Plus one more case (M-10):** with the pinned id **pre-occupied by a foreign row** ⇒ after the M-10 self-heal retirement the S14 re-read proceeds and the **join still lands**. Catches **M-3** and **M-10** |
| **G-17** | **name + tag addressing** (review §6) — **SUPPORTING COVERAGE** | same file | A addresses B by **B's short id in another tree** ⇒ the outcome is `injected`/`digest_only` — **M-13: `addressed_to:` is digest-only for a running peer**, so the criterion is "**visible in the peer's next digest**", not "delivered now"; and **two tag carriers + the author** ⇒ the **author is excluded** from the expansion (`daemon/services/room_delivery.py:174-205`). Catches the review's **gap 5** and **M-13** |

---

## 7. Pass / fail criteria for the lane

| Criterion | Where |
|---|---|
| **The acceptance test passes** (A-1…A-8) | §4.3 |
| The guard set passes | §6 |
| The predecessor's per-tree expectations are **re-derived**, not deleted | plan-overview Phase 7 §7.2 |
| The pin fan-out is closed | plan-overview Phase 7 §7.3 + `migration-and-rollback.md` §9 |
| The staged-verification shape is honoured: dual-side (BASE + HEAD) verdicts from **junitxml** digests, **per-variable** `POSTGRES_*` scrubbing (never `env -u POSTGRES_*` — it is a silent no-op), `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned explicitly, pack rows carrying accurate counts | `ari-room/decisions.md:204` |

**The BASE side of the dual verdict is the point:** on BASE (the pre-lane base — `d9db17884`, one commit below the current worktree HEAD `2ff135c74` per **A-5**), the acceptance test **fails** — that failure is the measured defect, and it is the proof that the test is not vacuous. Per **N1** the criterion imports **nothing** from the Phase-1 module and resolves the room id from the **DB row**, so BASE **collects** this testcase and fails **BEHAVIOURIALLY on the assertions** (A-2 — the two Ari reach two different rooms), not on a collection error and not on an import error. A test that passes on BASE proves nothing.

**The one remaining BASE-side caveat, stated once:** the **six supporting guards** (G-12…G-17) necessarily reference the **new** machinery (the boot pass, the typed refusal, `get_system_room_by_id`), which does not exist on BASE ⇒ on BASE they fail with a missing-attribute error. That is **supporting coverage only** — it does **not** weaken the criterion's BASE verdict, which is a behavioural assertion failure.
