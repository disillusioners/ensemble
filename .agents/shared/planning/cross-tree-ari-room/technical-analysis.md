> ## ⚠️ SUPERSEDED — READ `decisions.md` FIRST
>
> **This document is the PRE-DECISION analysis of the commission. It is SUPERSEDED.**
> The authoritative sources are:
>
> - **`decisions.md` D2** — the index creation is **GUARDED** (own transaction + `SAVEPOINT ens_system_room_uq` + a caught `DBAPIError` that warns and **never aborts the boot**), and the `.sql` file is **RECORD-ONLY** (`-- MANUAL: TRUE`) so the migration runner can never auto-apply it;
> - **`decisions.md` D4** — the proposal/decision authority in a system room is **the target member's own tree root** (the sentinel is unreachable);
> - **`decisions.md` D5** — the prompt-artifact footprint is **ALL FOUR** stale-doctrine surfaces + the seal map + the 217-row manifest;
> - and the **CURRENT FILE FOOTPRINT**, declared verbatim in the phase files: `phase1-plan.md` §2 · `phase2-plan.md` §2 · `phase3-plan.md` §2 · `phase4-plan.md` §2 · `phase5-plan.md` §2.
>
> **Why this matters (READ BEFORE BUILDING):** a reader who follows **THIS FILE ALONE** would build the **BRICKING** variant — the one D2 **OVERRULED**: the unique index created as a statement inside `_ensure_postgres_columns`' shared statement list, which runs in **ONE transaction with NO exception handling** ⇒ on any database holding **≥ 2 ACTIVE `system_kind` rows** (live prod holds **FOUR** today) the creation raises and **the boot aborts**. The shipped shape is the **guarded** creation, the `.sql` is **RECORD-ONLY**, and the legacy rows are retired by the in-code reconcile (Phase 3) before the index is re-attempted.
>
> **§11 item 2 still carries the WITHDRAWN U-5 statement.** Its *"unread counts grow with global volume (bounded reads, unbounded counter)"* consequence is **WITHDRAWN** — see `decisions.md` **D8** and the amendment **AMD-XR-8**: *"digest routing is a durable enqueue"* and *"the addressed lane never advances the delivered cursor ⇒ unread counts grow"* were **factually false**; the digest is the **last 3 rows of the WHOLE room**, and a `to:` is a **ROUTE, not a delivery**. Per-recipient digest scope and `to:`-wakes were **escalated, not absorbed** (`Q-XR-11`).
>
> **ANNOTATION-ONLY:** this header block is **PREPENDED**; **every remaining byte below is unchanged** from the original analysis. Where this document and `decisions.md` disagree, **`decisions.md` wins**.

# Technical Analysis — Cross-Tree System Ari Room (SYSTEM-LEVEL COMMISSION #2)

- **Commission:** Emperor "Go", 2026-12-03 — one cross-tree `system_kind='ari_room'` room; root short-id identity; default `room_id`; retention confirmation.
- **Worktree:** `/home/nea/ensemble-src-wt-xtree-ari-room` (branch `feature/cross-tree-ari-room`, HEAD `0f63e145d` = v0.32.15 base, tree clean — verified this session).
- **Method:** every anchor below was re-read in THIS worktree via `bash` (shared file-walk tools are bounded to `/home/nea/ensemble-src` and hold no room feature). Anchors are cited `file:line` as read here. Items marked **[RA]** rest on the dispatch's research findings (high confidence, spot-consistent with everything read) but were not independently re-read line-by-line.
- **Deliverable posture:** analysis only. No code, no commit, no file outside this document.

---

## 0. Verification ledger + premise corrections

**Verified by direct read (this session):** join predicate and its 5 conjuncts (`daemon/repositories/room/membership.py:236-314`); error classes (`:150-190`); `ROOM_MAX_MEMBERS=16`/`ROOM_MAX_ACTIVE_ROOMS_PER_TREE=8` (`:126-127`); `resolve_member_name` tier-4 (`:215-230`); `join_room_in_session` (`:320-410`, role default `child`, emits the content-free `room_join` Event row, caller must hold the per-room lock); `ChatRoom` model + `__table_args__` (`daemon/repositories/room/models.py:193-271`, three plain `Index` objects at `:198-207`); `_room_readable` (`daemon/repositories/room/repository.py:382-391`); `_owner_ancestry_chain` (`:842-863`); `_require_room_access` (`:865-911`); `create_room` incl. owner-row seed and per-tree budget re-gate (`:493-597`); `close_room` owner-equality (`:632-694`); `get_system_room`/`find_system_room_any_owner` (`:704-735`); `cas_instance_status_to_running` (`:1318-1348`); `list_rooms_for_tree` (`:1385-1424`); `list_readable_rooms_for_caller` (`:1558-1618`); auto-join constants + `short_id_member_name` + PATH 1 + PATH 2 + `_join_member_sync` + `_reclaim_dead_members` + `_stamp_skip` (`daemon/services/joined_room_context.py:130-603`); block template + label fallback (`:640-810`, caps `:72-105`); tool verbs/inputs/gates (`daemon/tools/room.py:137-147, 353-362, 385-475, 540-560, 700-780, 940-1031, 1075-1145`); all 5 hook sites verbatim (`daemon/manager.py:12300-12308`, `daemon/routers/mappings.py:126-131`, `daemon/sources/adapters/slack/thread_manager.py:230-235`, `daemon/tools/instance.py:3927-3941` and `:4361-4368`); `_prepare_room_join` (`daemon/tools/instance.py:3141-3196`); `send_message` team gate + PAUSED refusal (`:4977-4983, 5077-5083`); room PG mirror block (`daemon/manager.py:9528-9573`); `_ensure_postgres_columns` docstring "runner skips non-SQLite engines" (`:9153-9160`); `INTERNAL_STAMPED_SOURCE_PREFIXES` (`daemon/constants.py:1435-1454`); tree-scoped HTTP list route (`daemon/routers/rooms.py:253-282`); GC constants + P-close/P-idle/cursor-guard (`daemon/services/room_gc.py:85-110, 355-415`); latest room migration file (`daemon/migrations/versions/20261203_000000_add_room_tags_and_chatroom_system_kind.sql`, bare ALTERs); delivery is tree-agnostic (`grep parent_id|tree_root|root_id|protected daemon/services/room_delivery.py` → **zero hits**); `resolve_room_targets` + `expand_tag_tokens` author-exclusion (`daemon/services/room_delivery.py:174-248`); `get_tree_root_id` (`daemon/repositories/instance/repository.py:840-858`); the root-line test pin incl. its "flips RED" comment (`tests/unit/tools/test_instance_auto_join.py:150-160`); `KNOWN_TOOL_NAMES == 272` pin (`tests/unit/tools/test_pok_gate_tool_unit.py:1009`); `agents/ari/rule.md` "Ari Room as a Standing Duty" heading `:266`, the "ONE system room" sentence **split across lines `:270-271`** (single-line grep misses it — the POK `grep-01` lesson, live again); sealed manifest `agents/.prompt-artifacts.sha256` exists (20,325 bytes, per-file sha256 lines).

**Premise corrections (commission text vs code):**

1. **"whichever root materialized it first would leak the room to its non-Ari descendants" — the direction is inverted, and the real leak is worse.** The ancestry read grants to the owner's *ancestors*, not descendants: `_owner_ancestry_chain` seeds `{owner}` and walks `instances.parent_id` **upward** (`repository.py:853-863`), and the list-path variant grants when `owner ∈ caller's descendant closure` (`:1601-1604`) — i.e. caller is an ancestor of the owner. Both paths agree: ancestry-read = the owner's ancestor chain. Consequences: (a) under today's per-tree model (owner = tree root, parentless), the ancestry conjunct grants nothing beyond the root itself — in-tree non-Ari descendants **already cannot** read the ari room; (b) the *actual* leak vector of a naive global room is the **materializer identity**: PATH 1 runs for every Ari auto-join (`joined_room_context.py:236+`), and Ari children spawned under non-Ari leaders are common (councilor spawns, hook 5). If such a child materialized a global room owned by itself, its entire non-Ari ancestor chain (leader → … → tree root) would gain ancestry read. The sentinel owner kills exactly this — structurally, for any materializer.
2. **§5 "the tree root's member_name is its short id … (role stays `owner`)" is not supportable in the global room.** The global room's only `role='owner'` row belongs to the sentinel; a tree root cannot be the room's owner. Granting roots `role='owner'` rows would make them reclaim-exempt (`_reclaim_dead_members` selects `role != "owner"`, `joined_room_context.py:536`) — the exact unreclaimable leak §4 of the commission orders fixed. Resolution: roots join as ordinary members (`role='child'`, `_join_member_sync` hard-codes it, `joined_room_context.py:499`) with short-id names; their "owner" identity remains their tree role, not a room row. Flagged in §11 for an explicit Emperor ruling if he disagrees.
3. **"root materializes the room"** — the materializer is whichever Ari reaches PATH 1 first (usually the root via the spawn hook, not necessarily). See (1).

---

## 1. READ-PREDICATE CARVE-OUT

### 1.1 Join predicate — exact replacement (`daemon/repositories/room/membership.py`)

Signature grows one keyword (default keeps every existing caller compiling; all four layers pass it explicitly, see 1.2):

```python
def validate_room_join(
    engine: Engine,
    *,
    room_id: str,
    joiner_tree_root: str | None,
    agent_id: str | None = None,
) -> dict[str, Any]:
```

Conjunct 3 replacement (current text verified at `:275-281`; the `elif` branch keeps the refusal message **byte-identical** so the distinct-text pins stay green):

```python
        if (
            room.system_kind == SYSTEM_ROOM_KIND_ARI
            and agent_id == "ari"
        ):
            # SYSTEM-LEVEL COMMISSION #2 — the cross-tree system Ari
            # room: ONE global room per database. Tree-root equality is
            # waived ONLY for this (system_kind, agent_id) pair. The
            # unresolvable-root fail-closed posture is RETAINED: the
            # system room waives tree scoping, not root resolution.
            if joiner_tree_root is None:
                raise RoomJoinCrossTreeError(
                    f"room join refused: joiner tree root unresolved for "
                    f"room={room_id} (the system room waives tree "
                    f"scoping, not root resolution)"
                )
        elif joiner_tree_root is None or joiner_tree_root != room.tree_root_id:
            raise RoomJoinCrossTreeError(
                f"room join refused: joiner tree root "
                f"{joiner_tree_root!r} != room tree root "
                f"{room.tree_root_id!r} for room={room_id} (rooms are "
                f"tree-scoped; cross-tree joins fail closed)"
            )
```

Design notes (all deliberate):
- **No new error class.** A non-Ari caller against the system room falls to the unchanged `elif` and gets the standard `RoomJoinCrossTreeError` with the byte-identical tree-scoped text. This keeps the five-refusal taxonomy, the spawn tool's distinct-text matrix (`daemon/tools/instance.py:3198+`), and the `test_all_five_refusals_are_distinct_types` pin (`tests/unit/repositories/test_room_membership.py:181`) untouched — "nothing else changes" honored maximally.
- **`agent_id is None` ⇒ no carve-out.** The waiver requires an affirmative Ari identity; a caller that fails to identify itself gets tree-scoped refusal semantics (fail-closed).
- Conjunctions 4 and 5 are untouched. For the system room, conjunct 5 counts ACTIVE rooms with `tree_root_id == sentinel` excluding the target → 0 → never blocks (`:296-311`); conjunct 4 remains the 16-member cap, now a **global** budget (see §11-1).
- Import: `SYSTEM_ROOM_KIND_ARI` moves to `daemon/repositories/room/models.py` as the single home (see §2.1) and is imported here — `membership.py` already imports `RoomState` from `.models` (used at `:270`), so no new import direction.

### 1.2 `agent_id` propagation — the four call layers

| Layer | Site | Change |
|---|---|---|
| repository | `repository.py:913-928` `validate_room_join` | add `agent_id: str \| None = None` kwarg, pass through |
| service | `daemon/repositories/room/service.py:307-321` | add `agent_id: str \| None = None`, pass into the `asyncio.to_thread` call |
| auto-join PATH 2 | `joined_room_context.py:429` | `validate_room_join(room_id=room_id, joiner_tree_root=tree_root, agent_id=agent_id)` (the `agent_id` local is already normalized non-empty by `auto_join_best_effort`, `:171`) |
| spawn tool | `daemon/tools/instance.py:3176-3178` `_prepare_room_join` | pass `agent_id=agent_id` — this function already holds the **child's** agent id as a parameter (`:3144`), so a non-Ari child spawned with `join_room=<global room id>` is refused at the predicate. **This is a tightening**: today the predicate has no agent gate at all, so a same-tree non-Ari child could already be spawned into its tree's ari room; post-change that surface closes. |

### 1.3 Read predicate — the two decision sites, `_room_readable` untouched

`_room_readable` (`repository.py:382-391`) is **not modified** — not even a branch. The narrowing is applied at its two callers, each with an explicit fail-closed system-room branch (defense-in-depth: the sentinel owner already makes `owner_ancestry_ok` False by construction — §2.4 proves it — but an explicit branch makes the security property legible, refactor-proof, and mechanically assertable by the gate, rather than an emergent property of a missing row).

**Caller 1 — `_require_room_access`** (`repository.py:899-905`; consumed by `list_members` `:753`, `list_messages` `:1131`, `unread_count` `:1155`):

```python
            if room.system_kind == SYSTEM_ROOM_KIND_ARI:
                # SYSTEM-LEVEL COMMISSION #2: the cross-tree system Ari
                # room is MEMBERS-ONLY. Owner-ancestry grants nothing —
                # the owner is the system sentinel (no Instance row,
                # so the chain is {sentinel}); this branch makes the
                # narrowing explicit instead of emergent.
                readable = is_active_member
            else:
                readable = _room_readable(
                    is_active_member=is_active_member,
                    owner_ancestry_ok=owner_ancestry_ok,
                )
            if readable:
                return room_payload(room)
```

**Caller 2 — `list_readable_rooms_for_caller`** (`repository.py:1596-1605`; different shape — it computes per-room membership from the batched roster map and the caller's injected descendant closure, then filters):

```python
            if room.system_kind == SYSTEM_ROOM_KIND_ARI:
                readable = is_active_member
            else:
                readable = _room_readable(
                    is_active_member=is_active_member,
                    owner_ancestry_ok=owner_ancestry_ok,
                )
            if not readable:
                continue
```

In caller 2 the pre-computed `owner_ancestry_ok = owner == caller or owner in descendant_set` (`:1601-1604`) may stay as-is (it computes False for the sentinel room; the branch simply never consults it). A Closed-room read stays possible: `_require_room_access` has **no state check** (verified `:874-905`; `close_room`'s docstring states "a closed room still reads", `:652-654`) — retired legacy rooms remain readable by their former members until purge (§4).

### 1.4 The matrix

| Caller | JOIN global room | READ global room | POST global room | Normal rooms (unchanged) |
|---|---|---|---|---|
| Ari member (any tree) | admitted (carve-out) | **YES** (`is_active_member`) | YES (member gate `room.py:704-715`) | unchanged |
| Ari non-member (any tree) | admitted via auto-join/explicit path; until joined | **NO** (not member; ancestry {sentinel} grants nothing) | NO (`TOKEN_NOT_A_MEMBER`) | unchanged |
| non-Ari in the materializing tree (incl. root's descendants) | refused (`RoomJoinCrossTreeError`, unchanged text) | **NO** (not member; ancestry empty) | NO | unchanged |
| non-Ari elsewhere | refused (same) | **NO** | NO | unchanged |
| owner of a normal room | — | own room via ancestry/membership **unchanged**; global room NO | — | unchanged |
| member of a normal room | — | own rooms via membership **unchanged**; global room NO | — | unchanged |
| anyone vs CLOSE global room | — | — | — | `close_room` owner-equality (`:668-671`) unreachable for the sentinel ⇒ **nobody can close the global room** (intended; disclosed) |

Who can *become* a member at all: only `agent_id='ari'` instances (join carve-out §1.1 + auto-join's Ari-only gate, `ARI_ROOM_JOIN_AGENT_IDS`, `joined_room_context.py:132` — both must hold). There is **no `room_join` tool** (verbs are exactly `room_create`, `room_post`, `room_read`, `room_task_decision`, `room_close`, `room_set_working_tags` — `room.py:137-147`), so the only join surfaces are the spawn machinery (`_prepare_room_join`, `auto_join_best_effort`) — both gated above.

### 1.5 Negative proofs the security gate MUST produce

1. **non-Ari cannot read:** fixture with a non-Ari instance in the materializing tree (member of another room) → `room_read(global_id)` refuses with the `RoomNotFoundError` fail-closed envelope (`repository.py:905-910`); assert via `read_messages` → `RoomNotFoundError`.
2. **non-member Ari cannot read:** Ari of tree B (never joined) → `read_messages(global_id)` → `RoomNotFoundError`.
3. **non-Ari cannot join:** spawn-tool path `_prepare_room_join` with `join_room=global_id`, child `agent_id='developer'` → `RoomJoinCrossTreeError` (byte-identical tree-scoped text).
4. **positive control:** Ari member of tree B reads and posts cross-tree → succeeds (proves the carve-out actually opens the intended door).
5. **no other room's predicate moved:** AST-compare `validate_room_join` — assert the non-system `elif` text is byte-identical to base; assert `_room_readable` body byte-identical to base; assert all five conjunct error classes still raised for a normal-room matrix (reuse `test_cross_tree_refusal_typed :167`, `test_unresolvable_tree_root_fails_closed :173`, `test_all_five_refusals_are_distinct_types :181`, cap tests `:300/:328` — all must stay green unmodified). (Per POK `grep-01`: use AST or multi-line-tolerant assertions — the codebase splits literals across lines.)
6. **owner-ancestry grants nothing:** unit-call `_owner_ancestry_chain` on a sentinel-owned room → returns exactly `{SYSTEM_ROOM_TREE_SCOPE_ID}`; assert no real instance id is a member; assert a non-Ari instance that is a member of another room has `owner ∉ descendant_set` in the list path (global room absent from its `list_readable_rooms_for_caller` output).
7. **listing surfaces:** `list_rooms_for_tree(tree)` (tree-scoped HTTP list, `routers/rooms.py:253-282` → `repository.py:1385-1424`) never contains the sentinel room; an Ari member sees the global room in `list_readable_rooms_for_caller` cross-tree; a non-member does not.
8. **budget untouched:** `test_room_cap_counts_active_rooms_only`/`..._base_excludes_target` stay green; the sentinel tree never appears in any tree's count (sentinel ≠ any real root — nil-UUID cannot be minted by UUIDv4).

---

## 2. OWNERSHIP + SCHEMA

### 2.1 Decision: documented sentinel, NOT nullable columns

```python
# daemon/repositories/room/models.py — placed beside TERMINAL_INSTANCE_STATUSES_FOR_ROOMS (:161-166)
#: SYSTEM-LEVEL COMMISSION #2 — the cross-tree system Ari room is
#: materialized ONCE per database. The sentinel is BOTH its
#: tree_root_id and its owner_instance_id: a fixed nil-UUID that no
#: UUIDv4 minting can ever produce, therefore:
#:   * the per-tree active-room budget (counted by tree_root_id,
#:     membership.py:296-311 and repository.py:574-588) never mixes
#:     the system room with any tree's rooms;
#:   * _owner_ancestry_chain seeds {sentinel} and finds no Instance
#:     row => the ancestry conjunct grants NOTHING to anyone;
#:   * close_room's owner-equality check (:668-671) is unreachable
#:     => no caller can close the system room.
SYSTEM_ROOM_TREE_SCOPE_ID = "00000000-0000-0000-0000-000000000000"
#: The one system room kind (moved here from joined_room_context.py:131;
#: joined_room_context re-imports it so its public name survives).
SYSTEM_ROOM_KIND_ARI = "ari_room"
```

Justification against the mandated considerations:
- **NOT NULL stays.** `tree_root_id`/`owner_instance_id` are `nullable=False` (`models.py:217-224`) and load-bearing in the budget counts, `list_rooms_for_tree`, the tree HTTP list, and three indexes. Nullability would touch the model, the SQLite `.sql` DDL history (never re-cut an applied migration — D-AR-7), the PG mirror, and every query assuming non-null. The sentinel changes **zero** column definitions.
- **D2 owner membership row** (`create_room` seeds `role=owner`, `repository.py:547-557`): cannot leave (`RoomLeaveOwnerError`, `membership.py:181-190` — the owner membership is retired only WITH the room) and counts toward the 16-member cap — the global room starts at 1/16 with a member that is nobody. Accepted and disclosed; the roster renders it as `system (owner)` (member_name choice below), and `list_members` reads tags from `instances.instance_metadata` (`:774`) — missing row ⇒ empty tags, no fault.
- **`close_room` owner-EQUALITY** (`:668-671`): sentinel ⇒ unreachable ⇒ the global room has no close path. The commission asks for a persistent room; inability to close is a feature. The reconcile's retire path is a separate machinery-only method (§3.3), NOT a reopening of `close_room` and NOT agent-facing.
- **Ancestry proof:** `_owner_ancestry_chain` seeds `chain = {room.owner_instance_id}` then `session.get(Instance, current)` → `None` → `break` (`:853-857`). With `owner = sentinel`: chain = `{sentinel}` exactly. No real instance id equals the sentinel (UUIDv4 never yields nil) and no `instances.parent_id` chain can reach it, so `owner_ancestry_ok = False` for **every** caller in both decision sites — proven by construction, and additionally forced by the explicit branch (§1.3).
- **Per-tree room budget:** counts by `tree_root_id`; the sentinel is its own group. Join-side conjunct 5 excludes the target → counts 0 sibling sentinel-tree rooms → passes; create-side re-gate (`:574-588`) counts existing sentinel-tree rooms → 0 before first create → passes; a post-GC re-materialization (§8) again sees 0 active sentinel rooms because the previous one was purged.
- **Tree-scoped HTTP list** (`routers/rooms.py:253-282` → `list_rooms_for_tree`): filters `tree_root_id == resolved tree root` — the sentinel room never appears in any tree's list. Intended: tree lists stay tree-local; members discover the global room via the joined-room block (now carrying the id, §6) and the default `room_id` (§6); members also see it in `list_readable_rooms_for_caller`.
- **Three-way lockstep + SQLite compat:** the only schema artifact is an index (§2.2); mirrored in the model, the SQLite `.sql`, and the PG mirror. Partial indexes need SQLite ≥ 3.8.0 (the room migrations already pin ≥ 3.35).

### 2.2 The exact migration + mirror

**New file** `daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql` (naming per `daemon/migrations/README.md:38-49`; never re-cut applied files — D-AR-7):

```sql
-- Migration: 20261204_000000_add_chatrooms_uq_system_kind_active
-- Created: 2026-12-04
-- PRECONDITION: sqlite>=3.8.0
-- SYSTEM-LEVEL COMMISSION #2: at most ONE ACTIVE system room per
-- system_kind — the DB-level race backstop for the global Ari-room
-- materialization. Partial: NULL system_kind rows (every ordinary
-- room) and CLOSED system rows (retired legacy rooms) are excluded,
-- so ordinary traffic can never collide and a post-GC
-- re-materialization stays possible.
-- Rollback: drop the index live on both drivers (additive-only).
-- PostgreSQL DOWN (manual — _ensure_postgres_columns is ensure-only):
--   DROP INDEX IF EXISTS uq_chatrooms_system_kind_active;

-- UP
CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active
    ON chatrooms (system_kind)
    WHERE system_kind IS NOT NULL AND state = 'active';

-- DOWN
DROP INDEX IF EXISTS uq_chatrooms_system_kind_active;
```

**Model mirror** — `ChatRoom.__table_args__` (`models.py:198-207`) gains one entry (add `Text`-sibling import `text` from sqlalchemy — currently absent from the import block, verified `:63-70`):

```python
        # SYSTEM-LEVEL COMMISSION #2: at most ONE ACTIVE row per
        # system_kind (the global materialization's DB-level race
        # backstop). Partial: NULL system_kind (ordinary rooms) and
        # closed system rows are excluded.
        Index(
            "uq_chatrooms_system_kind_active",
            "system_kind",
            unique=True,
            sqlite_where=text("system_kind IS NOT NULL AND state = 'active'"),
            postgresql_where=text("system_kind IS NOT NULL AND state = 'active'"),
        ),
```

**PG mirror** — appended to the room block of `_ensure_postgres_columns` (`daemon/manager.py`, right after the `chatrooms.system_kind` ADD COLUMN at `:9571-9573`, same list format as the `uq_room_messages_proposal_dedup` precedent `:9548-9551`):

```python
            # SYSTEM-LEVEL COMMISSION #2 (2026-12-03): at most ONE
            # ACTIVE system room per system_kind — the global Ari-room
            # materialization's DB-level race backstop. Partial index:
            # NULL system_kind rows (ordinary rooms) and closed system
            # rows are excluded. SQLite counterpart:
            # daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql
            (
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active "
                "ON chatrooms (system_kind) "
                "WHERE system_kind IS NOT NULL AND state = 'active'"
            ),
```

Recording statement (mandate: "if you add an index/constraint instead, say explicitly how it is recorded"): the index is recorded three ways — (1) the `.sql` file (SQLite path; the file is the persistent audit record per the runner doctrine), (2) the model `__table_args__` (fresh-PG `create_all` path), (3) the `_ensure_postgres_columns` statement (existing-PG path). Parity pins must be extended in `tests/unit/repositories/test_room_models_and_migration.py` (PINNED_COLUMNS/lockstep pins `:274/:308`) and `tests/unit/repositories/test_room_migration_runner_execution.py` (executed-schema pins `:299+:`), following the `tests/migration/test_drift_events_index_parity.py` precedent. No new SQLModel table ⇒ no new per-table `.sql` obligation.

---

## 3. GLOBAL MATERIALIZATION

### 3.1 New lookup + enumerate + retire APIs (`daemon/repositories/room/repository.py`)

```python
    def find_active_system_room_by_kind(
        self, system_kind: str
    ) -> dict[str, Any] | None:
        """The ONE active system room of this kind (whole database).

        The partial unique index uq_chatrooms_system_kind_active
        guarantees at most one ACTIVE row per system_kind; limit-1 is
        defence-in-depth.
        """
        stmt = (
            select(ChatRoom)
            .where(ChatRoom.system_kind == system_kind)
            .where(ChatRoom.state == "active")
            .order_by(ChatRoom.created_at.desc(), ChatRoom.room_id.asc())
            .limit(1)
        )
        with Session(self._engine) as session:
            room = session.exec(stmt).first()
            return room_payload(room) if room is not None else None

    def list_system_rooms_by_kind(
        self, system_kind: str
    ) -> list[dict[str, Any]]:
        """Every room stamped with this system_kind, ACTIVE ones first
        (the legacy reconcile's enumeration surface — no such API
        existed; verified: get_system_room/find_system_room_any_owner
        both filter tree_root_id, repository.py:704-735)."""
        stmt = (
            select(ChatRoom)
            .where(ChatRoom.system_kind == system_kind)
            .order_by(ChatRoom.state.desc(), ChatRoom.created_at.desc())
        )
        with Session(self._engine) as session:
            return [room_payload(r) for r in session.exec(stmt).all()]

    def retire_system_room(self, room_id: str, *, reason: str) -> dict[str, Any]:
        """MACHINERY-ONLY retire (the legacy reconcile) — the
        forward-only active→closed move WITHOUT the owner-equality
        authorization check (the caller is the daemon's own reconcile,
        never an agent). NOT exposed on the service's agent surface or
        any tool — no new auth surface (K). Idempotent: an already
        closed room returns its payload unchanged."""
```

(retire sets `state='closed'`, `closed_at=now`, `updated_at=now`, returns `room_payload`; refuses nothing else; no event row — same posture as `close_room` `:677-680`.) `get_system_room`/`find_system_room_any_owner` **stay**: their production callers vanish (PATH 1 `:241` and the foreign probe `:254` are rewritten), but tests use them as fixture helpers (`tests/unit/repositories/test_room_repository.py:1233-1251`, `tests/unit/tools/test_instance_auto_join.py:151/:329/:400`) — they become the *legacy-room fixture builders*, which the reconcile tests need.

### 3.2 Race-safe creation

- **Lock key:** `f"ari-materialize:{tree_root}"` (`joined_room_context.py:239`) becomes the fixed global `"ari-materialize:system"` (module constant `SYSTEM_ROOM_LOCK_KEY`). All materialization + reconcile work happens under it; the member-carry joins then take the global room's own per-room lock inside it (fixed ordering materialize→room everywhere ⇒ no deadlock; `get_room_lock` is a string-keyed LRU, `service.py:158-183`, `MAX_ROOM_LOCKS=1000`).
- **DB backstop:** the partial unique index (§2.2). `create_room` routes `IntegrityError` through `_raise_typed_integrity` (`:595-597`) which classifies member-name collisions; a `chatrooms`-level unique violation must be handled at the call site: catch, re-run `find_active_system_room_by_kind`, **adopt the winner** (never create a second, never fail the spawn — the failure mode "two daemons race" cannot occur within one daemon because of the lock, so the IntegrityError path is purely a belt).
- **Idempotency:** lookup-before-create under the lock; a materialization attempt when the room exists logs `outcome=resolved` and proceeds to join.

### 3.3 PATH 1 rewrite (`joined_room_context.py:236-317`) and the legacy reconcile

PATH 1 becomes, in order, under `SYSTEM_ROOM_LOCK_KEY`:
1. `_reconcile_legacy_per_tree_ari_rooms(room_service)` (new module function, §4) — idempotent, no-op once no legacy ACTIVE rows remain;
2. `find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)` — the old `get_system_room` call (`:241-243`) and the foreign-owned probe/ignore block (`:252-262`, `:318-330`) are **deleted**: a same-name foreign room is now, by definition, a legacy per-tree room, and legacy rows are *retired+carried*, not ignored-forever;
3. if still `None`: create with

```python
                    created = await room_service.create_room(
                        name=ARI_ROOM_NAME,
                        tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
                        owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
                        owner_member_name="system",
                        owner_agent_id="ari",
                        system_kind=SYSTEM_ROOM_KIND_ARI,
                    )
```

plus the IntegrityError→re-lookup→adopt belt from §3.2. (`owner_member_name="system"`: the owner row is the *sentinel's*, not a root's; "system" is hex-collision-free by construction — short ids are hex — and renders legibly in the roster as `system (owner)`. The repository default `"owner"` at `repository.py:499` is untouched for normal rooms.)

Fault posture preserved: a lookup fault re-raises into the outer skip-stamp handler (`:312-330`), never falls through to create — the H2 fail-closed shape survives verbatim.

### 3.4 The five hook sites after the change — each unchanged in code

All five call `auto_join_best_effort(manager, instance_id=…, agent_id=…)` (which resolves the tree root *inside* via `get_tree_root_id`), swallow everything, and are touched by **zero** lines:

1. `daemon/manager.py:12300-12308` (`spawn_instance_with_mcp`) — swallow; unchanged.
2. `daemon/routers/mappings.py:126-131` (mapping-create root spawn) — swallow; unchanged.
3. `daemon/sources/adapters/slack/thread_manager.py:230-235` (Slack thread root spawn) — swallow; unchanged.
4. `daemon/tools/instance.py:3927-3941` (spawn tool, before `_auto_dispatch_first_turn`) — the only site that surfaces the returned line (`:3928`); unchanged; the surfaced line now names the global room id.
5. `daemon/tools/instance.py:4361-4368` (`convene_council` councilor spawn) — swallow; unchanged.

None fire at boot/resume/revive (unchanged posture). Net effect: the first Ari spawn after deploy triggers reconcile → materialize → join; every subsequent Ari spawn (any tree) joins the same room. PATH 2's join flow (`:331-476`) is otherwise unchanged: name fetch → short id → reclaim → `validate_room_join` (now with `agent_id`) → `_join_member_sync` → `notify_spawn_join` (`role="child"`).

---

## 4. EXISTING PER-TREE ROWS — RECOMMENDATION: in-code RECONCILE (not a migration)

**Why not a migration:** the `.sql` runner is a SQLite-only no-op on PostgreSQL (`manager.py:9153-9160` docstring: "The migration runner (run_pending_migrations) skips non-SQLite engines"; research anchor M `runner.py:815-842`), and `_ensure_postgres_columns` is ADD-only (columns/indexes, no data DML). A `.sql` data migration would therefore execute on the *dev* driver and silently skip **PostgreSQL — the live driver**. Only in-code reconcile runs on both drivers. DECIDED: in-code reconcile, executed under `SYSTEM_ROOM_LOCK_KEY` at PATH-1 time (§3.3), idempotent, effectively one-time.

**The reconcile function** (new, `joined_room_context.py`):

```python
def _reconcile_legacy_per_tree_ari_rooms(room_service) -> dict:
    """SYSTEM-LEVEL COMMISSION #2 §4 — one-time (idempotent) legacy
    reconcile. Retires per-tree ari_room rows and carries their LIVE
    Ari members into the global room.

    Carried:     ACTIVE members with agent_id == 'ari' whose instance
                 row exists and is non-terminal (reclaim semantics).
    Not carried: non-Ari members (the global room is Ari-only) and
                 terminal/missing-row members (reclaimable) — all
                 DISCLOSED in the returned dict.
    Names:       short_id_member_name against the global room's
                 registered names; tier-4 suffix registry
                 (join_room_in_session) is the collision backstop.
    Tags:        working tags are INSTANCE-GLOBAL
                 (instances.instance_metadata['working_tags'],
                 service.py:451-501) — carried automatically by
                 membership; NO pins column exists on ChatRoomMember
                 (verified model :277-368) => nothing room-scoped to
                 lose.
    Fate:        legacy rooms are RETIRED (state=closed, closed_at=now)
                 via repo.retire_system_room — never deleted, never
                 orphaned; their message history stays readable by
                 their former members (no state check in
                 _require_room_access, repository.py:874-905) until the
                 P-close purge (14d, room_gc.py:90/:359-373).
    """
```

Mechanics, exactly:
1. `legacy = repo.list_system_rooms_by_kind(SYSTEM_ROOM_KIND_ARI)` filtered to `state == 'active' and tree_root_id != SYSTEM_ROOM_TREE_SCOPE_ID` (the sentinel room is never its own legacy). Closed legacy rows are already retired — skip (disclosed as `already_retired`).
2. Ensure the global room exists (the §3.3 create + IntegrityError-adopt belt) — members need a target before carry.
3. Per legacy room, under the global room's per-room lock (already inside the materialize lock): fetch its ACTIVE member rows; for each:
   - skip + disclose if `agent_id != 'ari'` (the global room is Ari-only);
   - skip + disclose if the instance row is missing or status ∈ `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` (KEEP terminal-member reclaim: dead members are not resurrected into the new room; reclaim drops them from the old room on its next touch — and the old room is retired anyway);
   - skip (idempotent no-op) + disclose if `(global_room_id, instance_id)` already has a membership row (a previously interrupted reconcile);
   - else insert via `join_room_in_session(session, room_id=global_id, instance_id=…, base_name=short_id_member_name(instance_id, existing_names), role="child", agent_id=member.agent_id)` — the tier-4 registry resolves cross-tree member_name collisions (two trees' roots both want their own 8-hex; distinct instance ids ⇒ distinct prefixes, and the 8→12→16 extension + `-N` suffix absorb the pathological case); cursors start at 0 (fresh global room ≈ empty log ⇒ unread 0).
   - legacy `role='owner'` rows (the tree roots) are carried like any member — as `role='child'` with short-id names (§5); they do NOT bring their owner role into the global room.
4. `repo.retire_system_room(legacy.room_id, reason="superseded-by-global-ari-room")` — after the carry commits; a fault mid-carry aborts before retire (retry is safe: already-carried members hit the idempotent skip).
5. Return the **disclosure dict** and log it: `{rooms_retired: [{room_id, tree_root_id}], members_carried: [{instance_id, member_name, from_room}], members_skipped: [{instance_id, reason}], non_ari_members_left: [{instance_id, room_id}]}`. The gate asserts this shape and that a second run mutates nothing.

**Working tags:** instance-global, keyed on `instances.instance_metadata["working_tags"]` (`service.py:495`, written audited via `set_member_working_tags`), read per-roster (`repository.py:774`) — a carried member's tags survive with zero action; no pins column exists (verified) so there is nothing else to carry. **Disclosure duty:** the plan must report the four lists above (which rooms retired, who was carried and under what name, who was skipped and why, which non-Ari members were left behind in retired rooms).

**Per-tree owner rows ("every other tree's root would be an unreclaimable leak"):** dissolved structurally — no per-tree root ever obtains a row in the global room (they join as children, or are carried as children); the ONLY `role='owner'` row in the global room is the sentinel's, which is exempt from reclaim twice over: the role filter (`joined_room_context.py:536`) and the missing-instance-row rule (missing rows are reclaimable — but the sentinel row is excluded by the role filter before that check is reached; verified `:536-561`). Legacy owner rows die WITH their retired rooms.

---

## 5. ROOT IDENTITY

**The mechanism is the sentinel ownership — the root stops being special because the room no longer belongs to it.** Three parts:

1. **Materialization seed** (the only place a root-derived `member_name` was written): PATH 1's `create_room(..., owner_member_name="owner", owner_instance_id=tree_root, ...)` (`joined_room_context.py:276-283`) becomes the §3.3 call — owner is the sentinel, owner row name `"system"`. 
2. **The B2 root self-join branch is deleted** (`joined_room_context.py:367-409`): keyed on `instance_id == tree_root` and returning the hard-coded line `room join: room={room_id} member_name='owner' (naming: tier 1 parent-provided)` (`:409`). Under sentinel ownership its `_has_owner()` probe (`:383-403`, queries an ACTIVE member row for the root) is always False, so the branch is dead code — but dead code that pins a false mental model; delete it. The test itself declares this: "Removing the root self-join guard flips this RED" (`tests/unit/tools/test_instance_auto_join.py:152-153`).
3. **Roots join like everyone:** PATH 2 proceeds to `short_id_member_name(instance_id, existing_member_names)` (`:410`) — first 8 lowercase hex of the dash-stripped uuid, extending 8→12→16 on per-room collision, final fallback returns the 16-char prefix (`:154-160`) — and `join_room_in_session`'s tier-4 `resolve_member_name` suffixes `-N` if even the 16-char prefix is taken (`membership.py:215-230`; the `UNIQUE(room_id, member_name)` constraint is the last backstop). Role = `child` (`_join_member_sync` `:499`), reclaimable when terminal — the leak §4 orders fixed, fixed.

**Single source of truth** for owner naming remains `create_room`'s `owner_member_name` parameter (`repository.py:499` default `"owner"` + seed `:547-557`), with the global room passing `"system"` explicitly; `room_create`'s agent-facing fallback `member_name or caller_agent_id or "owner"` (`daemon/tools/room.py:600-608`) is untouched (normal rooms). **Root short-id derivation** = the same `short_id_member_name` helper as every member; **collision resolution** = 8→12→16 extension then tier-4 `-N` (both verified above).

**Tests that pin the old shape and flip RED** (supersede, do not preserve): `tests/unit/tools/test_instance_auto_join.py:150-160` (exact owner line + "EXACTLY ONE membership row … it is the OWNER row" — becomes: exactly one row, `member_name == <8-hex short id of root>`, `role == 'child'`), `:653` `test_helper_level_explicit_join_yields_a_room_join_line`, `:742` `test_explicit_join_yields_two_room_join_lines` (both assert the `'owner'` name in lines). The stable pins (`test_short_id_* :91/:96/:103`, `test_non_ari_zero_room_work :113`) stay green.

---

## 6. DEFAULT room_id = the system room

### 6.1 Resolution rule (tool layer, before any repository call)

The three inputs drop their required flag — exact shape for each of `RoomPostInput` (`room.py:395-397`), `RoomReadInput` (`:433-435`), `RoomSetWorkingTagsInput` (`:465-467`):

```python
    room_id: Annotated[
        str | None,
        Field(
            default=None,
            description=(
                "The chatroom UUID. Omit to use your system Ari room "
                "(Ari agents only)."
            ),
        ),
    ]
```

Resolution helper in the tool factory (runs FIRST, right after `_gate`, before `_room_service` handling; every DB touch stays inside `asyncio.to_thread` discipline):

```python
def _resolve_default_room_id(
    room_id: str | None, caller_agent_id: str
) -> tuple[str | None, str | None]:
    """Returns (resolved_room_id, refusal_text). refusal wins."""
    if room_id is not None:
        return room_id, None                      # explicit path: today's behaviour, byte-for-byte
    from daemon.services.joined_room_context import ARI_ROOM_JOIN_AGENT_IDS
    if caller_agent_id not in ARI_ROOM_JOIN_AGENT_IDS:
        return None, (
            "the omitted room_id default is the system Ari room, which "
            "is available to Ari agents only — pass room_id explicitly"
        )
    # Ari + omitted: resolve THE global system room (repo call runs in
    # to_thread at the call site).
    ...
```

Taxonomy (all typed, no new auth surface — this is input resolution, not authorization):
- **non-Ari caller, room_id omitted** → refusal at resolution (token `"default-room-not-available"`), with the explicit path still fully available. Non-Ari callers lose nothing they lawfully had: they could never *join* the system room (§1.1), so a default pointing at it would be a capability oracle.
- **Ari caller, room_id omitted, no active system room exists** (never materialized — possible only pre-first-spawn) → refusal `"system room not materialized (it materializes on the first Ari spawn)"`.
- **Ari caller, room_id omitted, room exists but caller is not a member** → resolution SUCCEEDS (id substitution) and the **existing** membership gate refuses with today's exact taxonomy (`TOKEN_NOT_A_MEMBER` on post/tags `room.py:704-715, 1118-1131`; `RoomNotFoundError` → `room-not-found` on read `:986-1000`). The T-2 "room_id is an authorization witness" contract is **preserved**: the default resolves to a concrete id that then passes through the unchanged gates; the default is a convenience, never a grant.
- **Explicit `room_id`** → byte-for-byte today's behaviour (that path is why the block must carry the id, §6.3).

### 6.2 Blast radius of making `room_id` optional

- **Module-level cached pydantic classes** (`room.py:353-362`): the classes are built once at import and the schema registry serves later assemblies from a per-process cache — a source change is picked up on the next process start; there is no cross-restart stale-schema hazard. Within a process, the cache is built from the changed classes, so tool→schema consistency holds.
- **`KNOWN_TOOL_NAMES == 272`** (`tests/unit/tools/test_pok_gate_tool_unit.py:1009`): unaffected — tool *names* are unchanged (`ROOM_TOOLS`, `room.py:137-147`); only a field's optionality changes. The name-set registration pins (`test_anomaly_report_tool_registration.py:280` etc.) stay green. A repo-wide grep found no pin asserting `room_id` is a *required* field of these inputs; the gate should still run the room tool pack to confirm (flagged in §10).
- **Spawn-tool param surface** (`tests/unit/tools/test_spawn_room_join.py:163-171` `TestParamSurface`) pins spawn params, not room-tool inputs — unaffected.

### 6.3 The joined-room block carries the room id

Today the template (`joined_room_context.py:800-806`) carries the label (the NAME; room id only as the empty-name fallback `:661-663`):

```python
    return (
        f'[TEAM ROOM] "{label}" — '
        f"your name in this room: {parts.own}\n"
        f"{parts.guidelines}\n"
        ...
```

Change: thread `room_id = str(room.get("room_id") or "")` into `_joined_room_parts` (escaped like every block string, `:655-663` discipline) and add one line after "your name":

```python
        f"room id: {parts.room_id}\n"
```

Budget impact: +≈50 chars against `ROOM_BLOCK_MAX_CHARS=4000` (`:78`) and the section-aware per-room split (`:903+`) — no cap change needed; `ROOM_LABEL_MAX_CHARS=384` untouched. `tests/unit/services/test_joined_room_context.py:95` (`test_the_block_carries_the_own_name_the_roster_and_the_digest`) flips RED → update to assert the id line; `:349/:297/:609` (non-member/no-block, roster caps, truncation) stay green.

---

## 7. CROSS-TREE DELIVERY

**Verified tree-agnosticism:** `grep parent_id|tree_root|root_id daemon/services/room_delivery.py` → zero hits; `resolve_room_targets` resolves only against the room's own ACTIVE roster (`:208-248`, exact/case-sensitive name match + uuid fallback `:128-156`, fail-soft warning+skip `:221-225`); `expand_tag_tokens` author-exclusion is `m.get("instance_id") != author_instance_id` (`:186-189`) — all roster-scoped, tree-blind. The messaging/injection path assumes nothing about trees: interrupt = `manager.set_injection` (TTL 3600, `manager.py:5406`; drained at `daemon/graph.py:9174-9216` into a `HumanMessage` marked `injected_message=True` **[RA]**); digest routing = durable enqueue; room interrupt source `room:{room_id}:{sender}:{seq}:author={author}` and `"room:"` ∉ `INTERNAL_STAMPED_SOURCE_PREFIXES` (`constants.py:1435-1454`, verified) — both formats are room-scoped, not tree-scoped. Membership admission (conjunct 3) was the only hard blocker; §1 removes it for Ari.

**`cas_instance_status_to_running` cross-tree side effect — decided: ACCEPT, no code change, disclosed.** The CAS (`repository.py:1318-1348`) is `UPDATE instances SET status='running' WHERE instance_id=:iid AND status IN (...)` — no tree filter, so in a cross-tree room it can flip a foreign-tree member. That is acceptable *because the target set cannot contain an ambient row*: `instance_id` reaches the lane map only via `resolve_room_targets` against the room's own roster — i.e., only instances an Ari deliberately @-tagged or `to:`-addressed, all of whom are members by construction. The wake is the intended cross-tree behaviour (an Ari in tree B tagged from tree A must actually wake). What changes is the *blast radius class*: today the CAS physically cannot touch a foreign-tree row (per-tree rosters); post-change it can, by explicit addressing only. The gate proves it with a cross-tree wake test (member in tree B, `tagged` author in tree A, target idle → status flips to `running` + durable enqueue; lane-map totality pin `tests/unit/services/test_room_delivery.py:81` stays green).

**Digest weakness in a global high-traffic room — stated, not fixed.** The joined-room digest is the last-3 global window (`ROOM_DIGEST_LAST_N=3`, `joined_room_context.py:103-104`; `read_messages(after_seq=message_count-3)`, `:863-870`) — cross-tree traffic dilutes it (an Ari's digest may be three messages about other trees' work), and the addressed lane never advances the delivered cursor (`room_delivery.py:873-990` **[RA]**; tag reads never advance the read cursor either — `room.py:1004-1008` verified), so unread counts grow with global volume. Mitigations already present: read windows are bounded (`ROOM_READ_DEFAULT_LIMIT=50/MAX=200`, `models.py:186-187`), the block is capped (4000), and tag-filtered reads let an Ari slice by its own tags. **Recommendation: accept for v1** (per-member digest scoping would be a new feature, unprompted); revisit under §11-2 if volume makes digests noise.

**Protections — proven to hold, and what they actually are:**
- **Lane map / status-derived protection:** delivery reads ONLY `instances.status` (`repository.py:1350-1358` `get_instance_status` — verified); terminal → proposal row + parent notice, never revive; paused → parked, no interrupt; the totality pin (`test_room_delivery.py:81`) holds unchanged.
- **question-paused instances:** there is no delivery-side notion of question-paused — `question_paused` is a durable marker in `instances.instance_metadata` read only by the stale-paused sweep **[RA]** (`daemon/repositories/instance/repository.py:1196-1311`); a question-paused instance is protected *solely because its status is `paused`* → lane (d) parked. In a cross-tree room this holds identically — the lane map is status-keyed, tree-blind.
- **"no direct instance message" rule:** PROMPT-ONLY — `agents/ari/rule.md` "Never Use `instance` Tools" section (`:300-318`, verified in this worktree) instructs it; **nothing in `daemon/` refuses a direct `send_message`** (its only gates: team-membership `instance.py:4977-4983` and the PAUSED rejection `:5077-5083` — verified; no parent-ownership, no tree check), and room delivery never calls `send_message` (it calls `set_injection`/`enqueue_message` directly). Cross-tree room delivery therefore does not weaken this rule — it never depended on code.
- **Protected targets:** plainly — **no per-agent protected-target concept exists** (grep `protected` across `room_delivery.py`/`room.py`: zero hits). Protection is entirely status-derived + roster-derived + author-exclusion. Adding one would be a new authorization surface = out of scope under K.

---

## 8. RETENTION

**The per-tree accumulation concern dissolves — confirmed and documented.** Today every tree accumulates its own `ari-room` row + member rows + log. Post-change: exactly ONE active system room per database (the partial unique index makes >1 unrepresentable), so room-row accumulation is bounded by construction.

**Remaining unbounded surface, stated:** the global room's message log is append-only with **no per-room message cap and no message-history sweeper** — the whole-room purge (`purge_room`, `repository.py:1212-1307`) is the only history bound. The global room is effectively purge-immune while alive: P-close requires `closed` (nobody can close it, §2.1); P-idle requires 72h inactivity AND every participant terminal (`room_gc.py:94/:375-392` — realistically never for a fleet-wide Ari room) AND no undelivered tagged rows above any participant's cursor (cursor guard `:394-411`). If a total wind-down ever trips P-idle → purge, re-materialization still works **because the unique index is partial on `state='active'`** — the closed/purged cycle frees the slot (this is why §2.2's index must exclude non-active rows; an unconditional unique index would permanently brick materialization after one GC pass). Reads stay bounded regardless: digest 3×160 chars, read limit 200, post body ≤4000, per-turn post budget (`room.py:717-756`).

**Bound needed?** Said, not built: the active global room's `room_messages` rows grow unboundedly (disk-bound only). Recommendation: defer (§11-3); terminal-member reclaim is KEPT unchanged and remains the only roster bound — now load-bearing, since the 16-cap conjunct and the reclaim are what keep the global roster ≈ live Aris.

---

## 9. SECURITY-REVIEW LEG SPEC (the gate's exact contract)

The gate must produce this enumeration and these negative proofs, as named tests:

**Enumeration output (asserted in test output):**
- READ: Ari ACTIVE members (any tree) only. JOIN: `agent_id='ari'` instances only (auto-join 5 sites + spawn machinery). POST: ACTIVE members only (`room.py:704-715`). CLOSE: nobody (sentinel owner-equality unreachable). Working-tags write: ACTIVE members, kill-switch first (`room.py:1081-1131`).
- Normal rooms: all five join conjuncts byte-identical; `_room_readable` byte-identical; membership/ancestry decisions unchanged (§1.5-5).

**Negative proofs (each a named test):**
1. `test_non_ari_cannot_read_global_room` — non-Ari in-tree, member of another room → `RoomNotFoundError` on `read_messages`/`list_members`/`unread_count`.
2. `test_non_member_ari_cannot_read_global_room` — cross-tree Ari, never joined → `RoomNotFoundError`.
3. `test_non_ari_cannot_join_global_room` — spawn-join with child `agent_id='developer'` → `RoomJoinCrossTreeError`, byte-identical tree-scoped text.
4. `test_member_ari_cross_tree_reads_and_posts` — positive control (the door opens exactly for members).
5. `test_owner_ancestry_grants_nothing_on_system_room` — `_owner_ancestry_chain(sentinel room) == {sentinel}`; global room absent from a non-member's `list_readable_rooms_for_caller` output; present in a member's.
6. `test_no_other_room_predicate_moved` — AST assertions: `validate_room_join`'s else-branch message byte-identical; `_room_readable` source byte-identical; five typed refusals intact (`test_room_membership.py:167/:173/:181` unmodified and green).
7. `test_tree_lists_never_contain_system_room` — `list_rooms_for_tree` for two trees excludes the sentinel room.
8. `test_unresolvable_root_still_fails_closed_on_system_room` — Ari with `joiner_tree_root=None` against the global room → `RoomJoinCrossTreeError` (the retained None-refusal in §1.1).
9. `test_reconcile_carries_only_live_ari_members` — legacy room with a live Ari, a terminal Ari, a live non-Ari → carry/disclose/retire exactly per §4; second run is a no-op.
10. `test_global_room_cannot_be_closed` — `room_close` by any caller → `RoomNotOwnerError` (unchanged producer semantics).

---

## 10. PREDICTED FILE FOOTPRINT (for the containment gate)

**CREATED (2):**
- `daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql` — §2.2 verbatim.
- `tests/unit/repositories/test_room_system_room_global.py` — the §1.5/§9 leg (or split: predicate carve-out tests may extend `tests/unit/repositories/test_room_membership.py`; reconcile tests extend `tests/unit/tools/test_instance_auto_join.py` — implementer's choice, declare it).

**MODIFIED — inside the room/ari-room area (6):**
1. `daemon/repositories/room/models.py` — sentinel + kind constants (`:161+`), `__table_args__` index mirror (`:198-207`), `text` import.
2. `daemon/repositories/room/membership.py` — `validate_room_join` signature + conjunct-3 carve-out (`:236-314`).
3. `daemon/repositories/room/repository.py` — `agent_id` pass-through (`:913-928`); `find_active_system_room_by_kind`, `list_system_rooms_by_kind`, `retire_system_room` (near `:704-735`).
4. `daemon/repositories/room/service.py` — `validate_room_join` pass-through (`:307-321`).
5. `daemon/services/joined_room_context.py` — PATH 1 rewrite + reconcile fn + lock key (`:236-330`), B2 branch deletion (`:367-409`), `agent_id` into validate (`:429`), block template id line (`:642-810`), re-import of `SYSTEM_ROOM_KIND_ARI` (constant moved to models).
6. `daemon/tools/room.py` — three input classes optional `room_id` (`:393-472`), default-room resolver + refusal tokens in the three verbs.

**MODIFIED — OUTSIDE the room area (containment-risk paths, each must be declared):**
7. `daemon/manager.py` — ONE statement tuple in the `_ensure_postgres_columns` room block (`:9571-9573` area). *Declared reason: the PG mirror lives here by architecture; no other manager change.*
8. `daemon/tools/instance.py` — ONE line in `_prepare_room_join` (`:3176-3178`, add `agent_id=agent_id`). *Declared reason: the spawn join path is the predicate's caller.*
9. `agents/ari/rule.md` (`:266-272`, heading `:266`, the "ONE system room" sentence split across `:270-271`) + `agents/.prompt-artifacts.sha256` re-seal. *Declared reason: the prompt still teaches "one system room per tree". ⚠️ prompt artifacts are DB-versioned and sealed — the file edit is refused at runtime (`daemon/tools/prompt_artifacts.py` check_write) and must go through the prompt-versioning approval lane (human session); the seal manifest must be regenerated in the same change. Without it the fleet's Aris operate on stale guidance.* **[RA for the check_write mechanism; file+manifest verified]**

**TESTS MODIFIED (supersessions, from the §O pin census — all verified present):**
- `tests/unit/tools/test_instance_auto_join.py` — root-line pins `:150-160`, `:653`, `:742` → short-id/child-row assertions; `:280` foreign-owned-marker-skip and `:599` foreign-same-name → replaced by reconcile-retire tests; `:371` closed-marker-rematerializes and `:434` race-convergence → rewritten against `find_active_system_room_by_kind` + global lock; `:195` site enumeration stays (sites unchanged); `:243/:506` reclaim pins stay; `:306` duplicate-markers → adapt to the kind-based lookup.
- `tests/unit/repositories/test_room_membership.py` — `:167/:173/:181/:300/:328` stay green unmodified (assertion: they must); add the system-room non-Ari refusal case.
- `tests/unit/tools/test_spawn_room_join.py` — `:430/:441/:501` stay (non-system texts unchanged); add global-room join + non-Ari refusal cases.
- `tests/unit/repositories/test_room_models_and_migration.py` + `tests/unit/repositories/test_room_migration_runner_execution.py` — extend pin sets with `uq_chatrooms_system_kind_active` (three-way lockstep, §2.2).
- `tests/unit/services/test_joined_room_context.py` — `:95` block-content pin gains the id line; `:349/:297/:609` stay.
- `tests/unit/services/test_room_delivery.py`, `tests/unit/repositories/test_room_gc_repository.py` — unchanged (assert they stay green; add the cross-tree CAS wake test in the delivery file).
- Registration pins (`KNOWN_TOOL_NAMES == 272` at `test_pok_gate_tool_unit.py:1009` and the name-set pins) — must stay green with **zero** modification; a change there would signal accidental surface growth.

Nothing else. If the containment gate finds a path outside this list, the design leaked.

---

## 11. OPEN DECISIONS NOT YOURS TO MAKE (each with recommendation + consequences)

1. **System-room member cap (conjunct 4) is now a GLOBAL 16.** Recommendation: keep unchanged for v1 — auto-join is best-effort (over-cap ⇒ `RoomJoinMemberCapError` ⇒ stamped skip + log, `joined_room_context.py:466-476`), reclaim bounds the roster to ≈ live Aris, and the failure mode is a logged non-membership, not a fault. Consequence of keeping: a fleet momentarily running >15 live Aris silently under-joins (some Aris miss room context until a slot frees). Consequence of exempting/raising: unbounded roster vs the cap's purpose; needs a new constant + pin. Say the word and §1.1 grows one branch.
2. **Global digest composition.** The last-3 window is now fleet-wide (§7). Recommendation: accept for v1. Consequence of accepting: digests may show cross-tree noise; unread counts grow with global volume (bounded reads, unbounded counter). Consequence of acting: per-member digest scoping = new feature + prompt guidance, out of this commission's scope.
3. **Message-history bound for the global room.** None exists today for ANY room; the global room merely makes it permanent-ish (§8). Recommendation: defer; monitor `message_count`. Consequence of deferring: unbounded table growth (disk only; reads/caps bounded). Consequence of acting now: a purge design — explicitly out of scope per the commission.
4. **Root role in the global room (premise conflict, §0-2).** Recommendation: roots are ordinary `role='child'` members (already the design's consequence). If the Emperor rules roots must carry `role='owner'` rows, the reclaim exemption must be reworked (e.g. reclaim by instance-status for system rooms) — a different §4 with its own leak analysis.
5. **`agents/ari/rule.md` edit + seal re-manifest** (containment-risk path 9). Recommendation: include it in this commission via the prompt-versioning approval lane so prompt and code ship together. Consequence of deferring: Aris are taught "one system room per tree" while the code runs one per database — drift manifests as Aris passing explicit stale room ids or hesitating to post cross-tree (functional, not security).
6. **Legacy-room history after retire.** Recommendation: retire-closed (readable by former members until the P-close 14-day purge — zero new code; verified closed rooms read). Consequence of the alternative (immediate purge): members lose context at the cutover instant and the reconcile needs a `purge_room` call whose only payoff is earlier disk reclaim.

---

## Verdict

The commission is implementable as specified, with two premise corrections (§0.1 ancestry direction + materializer identity; §0.2 root role) and one structural insight that collapses most of the risk: **making the room sentinel-owned does most of the security work by construction** — the read carve-out then only needs to be made *explicit* at two decision sites, and the root-identity change falls out as dead-code deletion. Net new authorization surface: zero. Net schema change: one partial unique index, recorded three ways (§2.2). The five hook sites, the delivery router, the GC, and the lane map require no code changes — only disclosure of widened blast radius (§7) and two accepted weaknesses (global digest dilution, unbounded log) documented rather than built.
