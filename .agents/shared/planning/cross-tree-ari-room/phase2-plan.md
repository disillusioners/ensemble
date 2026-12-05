# Phase 2 — Predicate Carve-Out + Global Materialization

**Lane:** `/home/nea/ensemble-src-wt-xtree-ari-room` · branch `feature/cross-tree-ari-room` · base `0f63e145d`.
**Implements:** D-XR-2 (the carve-out — **sentinel-keyed**, leader ruling **D1**), D-XR-3 (`agent_id` propagation), D-XR-4 (the read narrowing), D-XR-6 (global materialization — **scope-keyed lookup** + the **corrected** adopt belt), D-XR-15 (the scope key), D-XR-16 (the proposal/decision authority — leader ruling **D4**).
**Depends on:** Phase 1 (strict — the carve-out imports `SYSTEM_ROOM_KIND_ARI` **and** `SYSTEM_ROOM_TREE_SCOPE_ID`; the scope-keyed lookup and the guarded index live in Phase 1's T1.8/T1.9).
**Blocks:** Phase 3 (the reconcile), Phase 4 (the default-room resolver), Phase 5 (the security leg).

---

## 1. Objective

Open exactly one door — the system room's tree-root conjunct, for Ari only — and close every other door at the same time:

1. **the carve-out** in `validate_room_join` (conjunct 3 replaced), keyed on the **SENTINEL ROOM** (D1) with `agent_id` propagated through all four layers;
2. **the narrowing** of the system room's read at the **two callers** of `_room_readable` — the helper itself is not touched, and the branch is **sentinel-scoped** so no normal room's predicate moves;
3. **the global materialization** — one room per database, one fixed lock key, one PATH-1 rewrite against the **scope-keyed** lookup, and the **corrected** adopt belt (the typed base `RoomError`, never `MemberNameCollisionError`);
4. **the proposal/decision authority in a system room** (D4) — the `room_task_decision` gate re-pointed at the target member's own tree root.

**Invariant to hold throughout:** every other room's behaviour is **byte-identical** to the base.

---

## 2. File footprint (EXACT — nothing outside this list)

| Path | Action | Change |
|---|---|---|
| `daemon/repositories/room/membership.py` | MODIFY | the `validate_room_join` signature (`:236-243`) + the conjunct-3 block (`:275-281`) + the models import (`:61-67`) |
| `daemon/repositories/room/repository.py` | MODIFY | the `validate_room_join` pass-through (`:917-930`); the two read branches (`:899-905`, `:1596-1605`); **the `room_payload` `system_kind` addition** (`:367-379` — the payload gains the `system_kind` key so the ONE helper can read it from a payload dict, T2.11). ⚠️ **The THREE machinery APIs (near `:704-735`) are PHASE-1-OWNED, not Phase-2-owned:** they are CREATED by **Phase 1's T1.8** (`find_active_system_room_by_kind` / `list_system_rooms_by_kind` / `retire_system_room`) and **Phase 2's T2.8 only CONSUMES them** (it states their contract and re-asserts the not-agent-facing property — **it adds no new API**) ⇒ the three APIs are **not** a Phase-2 footprint change |
| `daemon/repositories/room/service.py` | MODIFY | the `validate_room_join` pass-through (`:307-321`) |
| `daemon/services/joined_room_context.py` | MODIFY | the lock-key constant; PATH 1 (`:236-330`); the PATH-2 `agent_id` (`:429`) |
| `daemon/tools/instance.py` | MODIFY (containment-risk) | **ONE** line in `_prepare_room_join` (`:3177-3178`) |
| `daemon/tools/room.py` | MODIFY (containment-risk) | the `room_task_decision` **owner gate** (`:1210`) — the system-room authority (T2.11). Phase 4 touches the same file at a **disjoint** region (the three input classes + the resolver) |
| `tests/unit/repositories/test_room_membership.py` | MODIFY | ADD the system-room refusal cases (the five existing pins at `:167/:173/:181/:300/:328` stay **unmodified** and green) |
| `tests/unit/tools/test_spawn_room_join.py` | MODIFY | ADD the global-room join + non-Ari refusal cases (the existing pins at `:430/:441/:501` stay unmodified) |
| `tests/unit/tools/test_instance_auto_join.py` | MODIFY (**supersession**) | ⚠️ **R9-3(b) — this phase OWNS the `:280` supersession:** `test_foreign_owned_marker_skip` asserts `auto-join: skipped (foreign-owned-system-room)`, and this phase's **T2.9** deletes the foreign-owned probe, its flag and its skip reason (**AC2.6**) ⇒ the asserted string is **unproducible** ⇒ the test is **superseded here** (removed) and replaced by **Phase 3's reconcile-retire proofs** (`tests/unit/repositories/test_room_system_room_global.py`). It **stays green at the Phase-1 boundary** (Phase 1 does **not** touch `:280` — R9-2 dropped it from the re-pin list) and is **red at the Phase-2 boundary** until this supersession lands |

---

## 3. Tasks — the EXACT code to write

### T2.1 — the carve-out: `membership.validate_room_join`

**Path:** `daemon/repositories/room/membership.py`.

**3.1a — the signature.** The current signature (`:236-243`) is:

```python
def validate_room_join(
    engine: Engine,
    *,
    room_id: str,
    joiner_tree_root: str | None,
) -> dict[str, Any]:
```

**After T2.1a it reads:**

```python
def validate_room_join(
    engine: Engine,
    *,
    room_id: str,
    joiner_tree_root: str | None,
    agent_id: str | None = None,
) -> dict[str, Any]:
```

The default keeps every existing caller compiling; all four layers pass it explicitly (T2.2–T2.5).

**3.1b — the models import.** The block at `:61-67` gains the kind constant **and** the sentinel scope id:

```python
from daemon.repositories.room.models import (
    ChatRoom,
    ChatRoomMember,
    RoomMemberRole,
    RoomMemberState,
    RoomState,
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
    is_global_system_room,
)
```

**3.1c — conjunct 3.** The current text (`:275-281`) is:

```python
        if joiner_tree_root is None or joiner_tree_root != room.tree_root_id:
            raise RoomJoinCrossTreeError(
                f"room join refused: joiner tree root "
                f"{joiner_tree_root!r} != room tree root "
                f"{room.tree_root_id!r} for room={room_id} (rooms are "
                f"tree-scoped; cross-tree joins fail closed)"
            )
```

**It is replaced by exactly this block** (the **sentinel-room predicate** of Phase 1's T1.10 — one predicate, two call sites):

```python
        if is_global_system_room(room) and agent_id == "ari":
            # SYSTEM-LEVEL COMMISSION #2 — the cross-tree system Ari
            # room: ONE global room, reachable by every Ari in every
            # tree. Tree-root EQUALITY is waived ONLY for this
            # (SENTINEL room, agent_id) pair. The key is the SENTINEL
            # ROOM, not the kind (decisions.md D-XR-15 / T1.10): a
            # LEGACY per-tree ari_room row keeps the tree-root conjunct
            # below, so it can never be admitted cross-tree, never
            # adopted as the global room, never read as it, and never
            # resolved as the default room_id. The unresolvable-root
            # fail-closed posture is RETAINED: the system room waives
            # tree scoping, not root resolution. NO new error class —
            # the non-Ari path falls to the unchanged elif below with
            # the byte-identical tree-scoped text (the five-refusal
            # taxonomy and the distinct-text pins stay intact).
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

**Three properties the block must preserve (D-XR-2):**

| Property | How the block guarantees it |
|---|---|
| **No new error class** | the non-Ari path falls to the unchanged `elif` and raises the same `RoomJoinCrossTreeError` with **byte-identical** text |
| **`agent_id=None` ⇒ no carve-out** | the `if` requires `agent_id == "ari"`; `None` never satisfies it ⇒ tree-scoped refusal (fail-closed) |
| **The unresolvable-root refusal is retained** | inside the carve-out branch, `joiner_tree_root is None` still raises |
| **A LEGACY per-tree room is NOT carve-out-eligible (D1)** | the carve-out requires `tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID` **and** `owner_instance_id == SYSTEM_ROOM_TREE_SCOPE_ID` ⇒ a legacy row falls to the unchanged `elif` ⇒ a cross-tree Ari is **refused** against it (fail-closed), and PATH 1 can never adopt it |
| **ONE definition (W4)** | the block calls `is_global_system_room(room)` (Phase 1's T1.10a) — it does **not** re-spell the three conjuncts. A second copy of the predicate is exactly the drift the review found (two call sites had silently dropped the owner conjunct ⇒ a kind-only, fail-open predicate). |

**Conjuncts 4 and 5 are NOT touched.** Conjunct 5 counts ACTIVE rooms with `tree_root_id == sentinel` excluding the target ⇒ 0 ⇒ never blocks.

### T2.2 — repository pass-through

**Path:** `daemon/repositories/room/repository.py:917-930`. The current wrapper:

```python
    def validate_room_join(
        self, *, room_id: str, joiner_tree_root: str | None
    ) -> dict[str, Any]:
```

becomes:

```python
    def validate_room_join(
        self,
        *,
        room_id: str,
        joiner_tree_root: str | None,
        agent_id: str | None = None,
    ) -> dict[str, Any]:
```

and the delegation at `:928-930` becomes:

```python
        return _membership.validate_room_join(
            self._engine,
            room_id=room_id,
            joiner_tree_root=joiner_tree_root,
            agent_id=agent_id,
        )
```

### T2.3 — service pass-through

**Path:** `daemon/repositories/room/service.py:307-321`. The current method:

```python
    async def validate_room_join(
        self, *, room_id: str, joiner_tree_root: str | None
    ) -> dict[str, Any]:
```

becomes:

```python
    async def validate_room_join(
        self,
        *,
        room_id: str,
        joiner_tree_root: str | None,
        agent_id: str | None = None,
    ) -> dict[str, Any]:
```

and the `asyncio.to_thread` call at `:318-321` becomes:

```python
        return await asyncio.to_thread(
            self._repo.validate_room_join,
            room_id=room_id,
            joiner_tree_root=joiner_tree_root,
            agent_id=agent_id,
        )
```

**Event-loop discipline (constraint 4):** the DB call stays inside `asyncio.to_thread` — the new kwarg changes nothing about the binding.

### T2.4 — the auto-join PATH 2 call

**Path:** `daemon/services/joined_room_context.py:429`. The current call:

```python
            await room_service.validate_room_join(room_id=room_id, joiner_tree_root=tree_root)
```

becomes:

```python
            await room_service.validate_room_join(
                room_id=room_id, joiner_tree_root=tree_root, agent_id=agent_id
            )
```

The `agent_id` local is already normalized non-empty by `auto_join_best_effort` (`:171`) — **verify this at implementation time**; if it is not guaranteed non-empty, the call site must normalize it before the call (an empty string would not satisfy `agent_id == "ari"`, which is the fail-closed direction, but the auto-join path must still admit a genuine Ari).

### T2.5 — the spawn tool's join path

**Path:** `daemon/tools/instance.py:3177-3178` — **ONE** line changed. The current call:

```python
    await room_service.validate_room_join(
        room_id=join_room, joiner_tree_root=tree_root
    )
```

becomes:

```python
    await room_service.validate_room_join(
        room_id=join_room, joiner_tree_root=tree_root, agent_id=agent_id
    )
```

`agent_id` is already a parameter of `_prepare_room_join` (`:3147`) — it is the **child's** agent id. **This tightens the surface (D-XR-3):** a non-Ari child spawned with `join_room=<the global room id>` is refused at the predicate. Today the predicate has no agent gate at all, so a same-tree non-Ari child could already be spawned into its tree's ari room; post-change that closes.

### T2.6 — the read branch at `_require_room_access`

**Path:** `daemon/repositories/room/repository.py:899-905`. The current text:

```python
            if _room_readable(
                is_active_member=is_active_member,
                owner_ancestry_ok=owner_ancestry_ok,
            ):
                return room_payload(room)
```

**is replaced by exactly this block:**

```python
            if is_global_system_room(room):
                # SYSTEM-LEVEL COMMISSION #2: the cross-tree system Ari
                # room is MEMBERS-ONLY. Owner-ancestry grants nothing —
                # the owner is the system sentinel (no Instance row,
                # so the chain is {sentinel}); this branch makes the
                # narrowing explicit instead of emergent. The branch
                # is SENTINEL-SCOPED (the same predicate as the join
                # carve-out, D-XR-15 / T1.10): a LEGACY per-tree
                # ari_room row keeps the normal predicate, so NO other
                # room's readability moves.
                readable = is_active_member
            else:
                readable = _room_readable(
                    is_active_member=is_active_member,
                    owner_ancestry_ok=owner_ancestry_ok,
                )
            if readable:
                return room_payload(room)
```

**`_room_readable`'s own body is NOT modified** (D-XR-4) — it stays `return is_active_member or owner_ancestry_ok`.

⚠️ **The import (N1 — revision 5):** `is_global_system_room` is used in this module, so the implementer ADDS it to the **EXISTING** module-level `from daemon.repositories.room.models import (...)` block (`repository.py:87-95`) — **one name, one import**, no new import statement. **No cycle:** `daemon.repositories.room.models` imports only `daemon.repositories.infra.types` and `sqlmodel` (`models.py:60-72`) ⇒ no cycle (the same check as `phase1-plan.md:215`).

### T2.7 — the read branch at `list_readable_rooms_for_caller`

**Path:** `daemon/repositories/room/repository.py:1596-1605`. The current text:

```python
            if not _room_readable(
                is_active_member=is_active_member,
                owner_ancestry_ok=owner_ancestry_ok,
            ):
                continue
```

**is replaced by exactly this block:**

```python
            if is_global_system_room(room):
                readable = is_active_member
            else:
                readable = _room_readable(
                    is_active_member=is_active_member,
                    owner_ancestry_ok=owner_ancestry_ok,
                )
            if not readable:
                continue
```

**The pre-computed `owner_ancestry_ok` (`:1597-1600`) may stay as-is** — it computes False for the sentinel room and the branch simply never consults it.

⚠️ **The import (N1 — revision 5):** the second branch uses the **same** helper, so **T2.6's single import** serves both — the implementer adds `is_global_system_room` to the `repository.py:87-95` models-import block **once**, not twice.

⚠️ **Both branches must use the SAME branch shape** (the ledger asserts the two blocks are identical apart from the trailing `if not readable: continue`) — and they must call the **ONE helper** `is_global_system_room(room)` (Phase 1's T1.10a), exactly as the join carve-out (T2.1) does. One helper, **five** Python call sites (the carve-out, the two read branches, the decision gate, the notice target); a drift in any of them is a fail-open regression (W4).

⚠️ **The sentinel-scoped condition is load-bearing, not cosmetic:** with the kind-only condition, a **legacy** per-tree `ari_room` room would also be narrowed to members-only — a change to a *normal* room's read behaviour, which the prior lane's hard constraint 1 forbids. The scope key keeps every non-global room on the untouched `_room_readable` path.

### T2.8 — the three machinery-only repository APIs (implemented in Phase 1, consumed here)

**The implementations live in Phase 1's T1.8** (`daemon/repositories/room/repository.py` — near `get_system_room` / `find_system_room_any_owner`, `:704-735`): the **scope-keyed** `find_active_system_room_by_kind`, the legacy enumeration `list_system_rooms_by_kind`, and the machinery-only `retire_system_room`. **This task states the contract Phase 2 relies on and re-asserts the not-agent-facing property (constraint 2, D-XR-6); it adds no new API.**

**The three APIs (Phase 1's T1.8, quoted there in full):**

- `find_active_system_room_by_kind(system_kind)` — **SCOPE-KEYED**: `system_kind` + `tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID` + `owner_instance_id == SYSTEM_ROOM_TREE_SCOPE_ID` + `state == 'active'`, `limit(1)` (defence-in-depth). A legacy per-tree room is **invisible** to it ⇒ PATH 1 can never adopt one.
- `list_system_rooms_by_kind(system_kind)` — the **legacy enumeration surface**, deliberately **not** scope-keyed (Phase 3 filters `tree_root_id != sentinel`).
- `retire_system_room(room_id, *, reason)` — machinery-only, forward-only, idempotent, writes no event row (the **no-broadcast** disclosure, A-14.3).


**`retire_system_room`'s body (the implementer writes it; the contract is fixed):** it sets `state='closed'`, `closed_at=now`, `updated_at=now`, returns the `room_payload`, refuses nothing else, and writes **no event row** (same posture as `close_room`, `repository.py:677-680`). On an already-closed room it returns the payload unchanged (**idempotent**).

**`get_system_room` / `find_system_room_any_owner` STAY** — their production callers vanish (PATH 1 `:241` and the foreign probe `:267` are rewritten), but the prior lane's tests use them as **fixture builders** (`tests/unit/repositories/test_room_repository.py:1233-1251`, `tests/unit/tools/test_instance_auto_join.py:151/:329/:400`), and the Phase-3 reconcile tests need exactly that.

⚠️ **The Phase-1 scope key must be re-verified here (G2.11):** PATH 1's lookup (T2.9d) calls `find_active_system_room_by_kind` — the **scope-keyed** one. If the PATH-1 rewrite ever calls the *unscoped* by-kind lookup, the fail-open intermediate state returns (a legacy room adopted as the global room).

### T2.9 — the lock key + the PATH 1 rewrite

**Path:** `daemon/services/joined_room_context.py`.

**3.9a — the lock-key constant.** Place it beside the other Ari-room constants (after `ARI_ROOM_JOIN_AGENT_IDS`, `:133`):

```python
#: SYSTEM-LEVEL COMMISSION #2 — the global materialization lock key.
#: FIXED and GLOBAL: one system room per database, so one lock key per
#: database. (The per-tree key is GONE, and this comment deliberately
#: does NOT quote it: a quoted key would make the XR-C-14 count two
#: instead of one — C4.) The lock ordering is fixed everywhere:
#: materialize -> room. The per-room lock is a string-keyed LRU
#: (service.py:158-183, MAX_ROOM_LOCKS=1000).
SYSTEM_ROOM_LOCK_KEY = "ari-materialize:system"
```

**3.9b — PATH 1.** The current PATH-1 region (`:236-330`) is replaced. The three parts that **change**:

**(i) the lock key** — `lock = await room_service.get_room_lock(f"ari-materialize:{tree_root}")` (`:237`) becomes:

```python
        lock = await room_service.get_room_lock(SYSTEM_ROOM_LOCK_KEY)
```

**(ii) the lookup + (iii) the create** — the whole `get_system_room` call (`:241-243`) and the old `create_room` call (`:275-283`, with `tree_root_id=tree_root, owner_instance_id=tree_root, owner_member_name="owner"`) are replaced by ONE call to the shared helper of §3.9d:

```python
            try:
                room = await _ensure_global_system_room(room_service)
            except Exception as exc:
                # An UNREADABLE room is not an ABSENT room — re-raise so
                # the outer handler stamps + skips instead of falling
                # through to create_room (which could materialise a
                # SECOND system_kind='ari_room' row for one database).
                path1_exc = exc
                raise
```

**The fault posture is preserved exactly:** the helper's own lookup runs BEFORE its create, so a lookup fault still never falls through to a create; the helper's create failures that are not an adoptable `IntegrityError` propagate to this same `except` and are stamped + skipped.

**3.9d — the shared helper** (module level in `joined_room_context.py`, beside the lock-key constant). The **lookup is the SCOPE-KEYED one** (Phase 1's T1.8a) and the **adopt belt catches the typed base `RoomError`** (never a raw `IntegrityError`):

```python
async def _ensure_global_system_room(room_service) -> dict | None:
    """SYSTEM-LEVEL COMMISSION #2 — the ONE global system room.

    LOOKUP BY THE SENTINEL-ROOM PREDICATE (D-XR-15 / T1.8a): the
    scope key is what makes a legacy per-tree ari_room row invisible
    here, so PATH 1 can never ADOPT one as the global room.

    CREATE it (sentinel-owned) if absent; on the typed base RoomError
    (the DB-level backstop uq_chatrooms_system_kind_active rejects a
    SECOND active row for this system_kind) re-look-up and ADOPT the
    winner: never create a second row, never fail the spawn. Within
    one daemon the global lock prevents the race outright — this path
    is a belt, not the mechanism.

    The caller MUST already hold SYSTEM_ROOM_LOCK_KEY (the lock is
    NOT re-acquired here: get_room_lock returns a non-reentrant
    asyncio.Lock and re-acquiring it would deadlock — the same wedge
    the prior lane's R-2 rule names for join_room).
    """
    from daemon.repositories.room.repository import (
        MemberNameCollisionError,
        RoomError,
    )

    repo = room_service._repo
    room = await _asyncio.to_thread(
        repo.find_active_system_room_by_kind, SYSTEM_ROOM_KIND_ARI
    )
    if room is not None:
        return room
    try:
        created = await room_service.create_room(
            name=ARI_ROOM_NAME,
            tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID,
            owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID,
            owner_member_name="system",
            owner_agent_id="ari",
            system_kind=SYSTEM_ROOM_KIND_ARI,
        )
    except RoomError as exc:
        # The CORRECTED belt (P-16): create_room never lets a raw
        # IntegrityError escape — the repository's typed classifier
        # (repository.py:250-269, the wrapper at :600) maps a
        # chatrooms-level unique violation to the BASE RoomError.
        # MemberNameCollisionError is a SUBCLASS of RoomError (:192)
        # and is a DIFFERENT fault (the room row exists; only the
        # owner row collided) => re-raise it, never launder it into
        # an "adopt".
        if isinstance(exc, MemberNameCollisionError):
            raise
        adopted = await _asyncio.to_thread(
            repo.find_active_system_room_by_kind, SYSTEM_ROOM_KIND_ARI
        )
        if adopted is None:
            raise
        return adopted
    return created.get("room") if isinstance(created, dict) else None
```

**The corrected belt, in one sentence:** `create_room` never lets a raw `IntegrityError` escape ⇒ the belt catches the **typed base `RoomError`** and re-raises `MemberNameCollisionError` untouched (P-16). The plan's earlier "catch `IntegrityError`" would never have fired.

**The re-attempt seam (D2 / D-XR-14 (v)):** the helper also exposes the guarded-index re-attempt for the reconcile. The reconcile (Phase 3, T3.2 **step 4** — the re-attempt; step 5 persists the disclosure) calls it at the **end of a successful run**, under `SYSTEM_ROOM_LOCK_KEY`:

```python
async def _reattempt_system_room_index(manager) -> dict | None:
    """SYSTEM-LEVEL COMMISSION #2 (D2 / D-XR-14 (v)) — re-attempt the
    GUARDED creation of uq_chatrooms_system_kind_active at the end of a
    successful reconcile: the legacy rows are retired by then, so the
    index lands. Fail-soft by construction (Phase 1's T1.9).

    ⚠️ C5 — the helper is a SYNCHRONOUS database call, so it runs in
    ``asyncio.to_thread``: calling it directly on the event loop would
    BLOCK the loop for the duration of the DDL (and of the conflict
    COUNT query the failure path runs). The event-loop discipline
    (constraint 4) applies to this call exactly as it applies to every
    repository call in the reconcile."""
    try:
        return await _asyncio.to_thread(
            manager._ensure_system_room_unique_index
        )
    except Exception as exc:  # noqa: BLE001 — never abort the reconcile
        logger.warning(
            "ari-room index re-attempt failed: %s", type(exc).__name__
        )
        return None
```

⚠️ **C5 — TWO fixes, both load-bearing:**

1. **the sync DB call leaves the event loop.** `_ensure_system_room_unique_index`
   is a SYNCHRONOUS database call (it opens its own transaction and runs the
   DDL plus the conflict COUNT query) ⇒ it runs in `asyncio.to_thread`.
   Calling it directly on the loop would BLOCK the loop for the duration of
   the DDL — the event-loop discipline (constraint 4) applies to it exactly
   as it applies to every repository call in the reconcile.
2. **the re-attempt is GATED on "the index is absent".** The helper is
   idempotent (`CREATE UNIQUE INDEX IF NOT EXISTS`), but calling it on every
   reconcile would re-run a DDL — and, on the failure path, the conflict
   COUNT query — on every Ari spawn (a per-spawn cost for no gain). ⇒ The
   reconcile calls the re-attempt **only when the index is missing**. The
   authoritative "is the index present" signal is the helper's own return
   payload (`created=True` ⇒ the index landed; `created=False` ⇒ it is still
   absent ⇒ the duplicates are not retired yet). Phase 3's **G3.8** asserts
   the AST shape (no sync DB call on the event loop) and Phase 3's **G3.11**
   asserts the gating.

(The helper is a **method on `InstanceManager`** — the class re-derived at base `0f63e145d`; there is **no `EnsembleManager`** in `daemon/` (Phase 1's T1.9a); this wrapper keeps the call off the reconcile's critical path and guarantees the reconcile is never aborted by it.)

**One create implementation only:** the Phase-3 reconcile calls this same helper (Phase 3, T3.2) — a second create implementation would be a second race surface.

**DELETED in this task** (the foreign-owned probe and the ignore-forever block — `decisions.md` D-XR-6):

- the `foreign_owned` flag (`:232`) and its `False` initialization;
- the `foreign-owned-system-room` probe (`:252-262`) and its WARNING log;
- the ignore-forever block (`:318-330`).

**Why they go:** a same-name foreign room is now, **by definition**, a legacy per-tree room — and legacy rows are **retired + carried** (Phase 3), not ignored forever. Leaving the probe in place would make the global materialization permanently skip any database that has a legacy room.

⚠️ **R9-3(b) — the `:280` test is SUPERSEDED at this phase (named here, not merely implied):** `tests/unit/tools/test_instance_auto_join.py:280` (`test_foreign_owned_marker_skip`) asserts the exact string `auto-join: skipped (foreign-owned-system-room)`. With the probe, the flag and the skip reason **deleted here**, that string can **no longer be produced** ⇒ the test is **removed at this phase** (it is **superseded**, and it is **not** re-pinned into a new shape here) and its **replacement** is Phase 3's reconcile-retire proof (`tests/unit/repositories/test_room_system_room_global.py`, T3.6). **Boundary state:** the test is **green at the Phase-1 boundary** (Phase 1 does **not** touch `:280` — R9-2 dropped it from the re-pin list) and **red at the Phase-2 boundary** until this supersession lands ⇒ the phase's own gate must show the removal, not a silent green.

**PRESERVED verbatim:** the fault posture — a lookup fault re-raises into the outer skip-stamp handler (`:312-330`); it never falls through to create. The H2 fail-closed shape survives.

**Phase-3 seam (declared now):** the reconcile call is inserted **as step 1 of PATH 1, before the lookup** — i.e. between `async with lock:` and the lookup. Phase 3 owns that insertion; Phase 2 leaves the seam clean (a single obvious insertion point inside the lock).

### T2.10 — the five hook sites: **ZERO code changes**

**Verification obligation, not an edit.** Each site is unchanged; the table states what each does after the change:

| # | Site | After the change |
|---|---|---|
| 1 | `daemon/manager.py:12300-12308` (`spawn_instance_with_mcp`) | unchanged; swallows every auto-join fault. The auto-join now resolves the GLOBAL room (or materializes it). |
| 2 | `daemon/routers/mappings.py:126-131` (mapping-create root spawn) | unchanged; swallows. |
| 3 | `daemon/sources/adapters/slack/thread_manager.py:230-235` (Slack thread root spawn) | unchanged; swallows. |
| 4 | `daemon/tools/instance.py:3927-3941` (spawn tool, before `_auto_dispatch_first_turn`) | unchanged; the **only** site that surfaces the returned line (`:3928`) — the surfaced line now names the **global** room id. |
| 5 | `daemon/tools/instance.py:4361-4368` (`convene_council` councilor spawn) | unchanged; swallows. |

**None fire at boot/resume/revive** (unchanged posture). Net effect: the first Ari spawn after deploy materializes + joins; every later Ari spawn (any tree) joins the same room.

### T2.11 — the proposal/decision authority in a system room (D4 / D-XR-16)

**Path:** `daemon/tools/room.py` — the `room_task_decision` **owner gate** (`:1210`).

⚠️ **C1 — THE AUTHORITY IS THE TARGET MEMBER'S TREE ROOT, NOT THE CALLER'S.**
The plan's earlier helper returned `get_tree_root_id(caller_instance_id)` on the
premise (docstring `:562-563`) that "the proposal's target member IS the caller".
**That premise is FALSE BY CONSTRUCTION:** the caller is the **DECIDER**
(`daemon/tools/room.py:535` — `caller_instance_id = current_instance_id`), while
the proposal's `member` is the **TERMINAL CHILD** the proposal is ABOUT
(`room_delivery.py:385`, `:898-903`) — a member that cannot call tools at all.
The old gate therefore reduced to "the caller is an active Ari root" ⇒ **any Ari
root could decide any proposal about another tree's member.** The helper is
rewritten below to resolve the **target** and compare ITS tree root with the
caller.

**The `task_proposal` schema finding (verified, dispatcher-checked):**
`room_messages.member` is a **member NAME**, not an instance id —
`daemon/repositories/room/models.py:503-509` ("the member name a task_proposal
row is about"); `_mint_proposal` stores `member=member_name`
(`daemon/services/room_delivery.py:1060`). A **second, independent** code path
confirms it: `record_task_decision` reads the proposal row and reads
`proposal.get("member")` as a NAME (`room_delivery.py:1221`).
⇒ **The mapping exists:** the room's membership rows carry
`UNIQUE(room_id, member_name)` and **LEFT rows KEEP their names registered**
(`models.py:277-296`; `RoomMemberState.LEFT` rows stay on disk), so
name → `instance_id` is stable for the room's lifetime and is lost only on a
**whole-room purge** — which deletes the proposal row too. The mapping is
therefore read through `list_members(..., active_only=False)` (the LEFT rows
included) — the EXISTING roster read, no new read surface.

**The current gate (`:1207-1216`):**

```python
            # TASKING IS PARENT-DECIDED: only the room's OWNER (the
            # parent that opened the room) records a decision. A member
            # that is not the owner is refused — fail-closed.
            if room.get("owner_instance_id") != caller_instance_id:
                return _refusal(
                    "room_task_decision",
                    TOKEN_NOT_OWNER,
                    "only the room owner (the parent) can decide a task "
                    "proposal — tasking is parent-decided",
                )
```

**Under sentinel ownership this gate is DEAD** — the global room's owner is the
sentinel, which is not a caller ⇒ **no proposal can ever be decided** in the
global room (A-4). The **system-room authority** is the **TARGET MEMBER'S OWN
TREE ROOT** (D4), which **restores today's semantics** (today the room owner IS
the tree root).

**It is replaced by exactly this block:**

```python
            # SYSTEM-LEVEL COMMISSION #2 (D4 / D-XR-16): in a SYSTEM
            # room the decision authority is the TREE ROOT OF THE TARGET
            # MEMBER — the member the proposal is ABOUT — and only that
            # root may decide. Today the room owner IS the tree root, so
            # this restores the per-tree semantics exactly. The caller is
            # the DECIDER, never the target (C1): the target is a
            # terminal child that cannot call tools at all. The sentinel
            # is NOT an authority (it has no Instance row, so
            # get_tree_root_id returns None for it) and a non-member is
            # never a target, so nothing is granted beyond what the
            # target's tree root already governs. Normal rooms keep the
            # owner-equality gate verbatim.
            if is_global_system_room(room):
                # (1) the MEMBERSHIP check runs FIRST in a system room:
                # the authority resolution must READ the proposal row,
                # and in a system room the read predicate grants exactly
                # the ACTIVE members (the owner is the sentinel, so the
                # owner-ancestry conjunct grants nothing). A caller that
                # cannot read the room is refused `not-a-member` (R-W11)
                # — there is NO notice-only path for a non-member.
                member = await room_service.get_member(
                    room_id, caller_instance_id
                )
                if member is None or member.get("state") != "active":
                    return _refusal(
                        "room_task_decision",
                        TOKEN_NOT_A_MEMBER,
                        "you are not an active member of room "
                        f"{room_id}",
                    )
                # (2) the AUTHORITY — the target member's own tree root.
                authority_iid = await _system_room_decision_authority(
                    room_service,
                    room,
                    int(proposal_seq),
                    caller_instance_id,
                )
                if authority_iid != caller_instance_id:
                    return _refusal(
                        "room_task_decision",
                        TOKEN_NOT_OWNER,
                        "only the target member's own tree root can "
                        "decide a task proposal in the system room — "
                        "tasking is parent-decided",
                    )
            elif room.get("owner_instance_id") != caller_instance_id:
                return _refusal(
                    "room_task_decision",
                    TOKEN_NOT_OWNER,
                    "only the room owner (the parent) can decide a task "
                    "proposal — tasking is parent-decided",
                )
```

⚠️ **The import (N1 — revision 5):** `is_global_system_room` is used in this module, so the implementer ADDS it to the **EXISTING** module-level `from daemon.repositories.room.models import (...)` block (`daemon/tools/room.py:100-103`) — **one name, one import**, no new import statement. **No cycle:** `daemon.repositories.room.models` imports only `daemon.repositories.infra.types` and `sqlmodel` (`models.py:60-72`) ⇒ no cycle (the same check as `phase1-plan.md:215`).

⚠️ **Transitivity of the "Ari-only decider" rule (N4 — revision 5, DISCLOSED, not fixed):** the rule is **transitive through the tree** — if the proposal's target member is an Ari whose **own tree root is NOT an Ari** (an Ari **child** of a non-Ari root), then the target's tree root is refused `not-a-member` (R-W11) ⇒ the proposal is **permanently undecidable** (fail-closed; there is **no** notice-only path). This is the intended posture of D16 / R-W11, not a defect; it is **disclosed** here and in `plan-overview.md`'s **R-XR-43**, and it is **not** fixed by this lane.

**The helper (module level, beside `_gate`):**

```python
async def _system_room_decision_authority(
    room_service: Any,
    room: dict[str, Any],
    proposal_seq: int,
    caller_instance_id: str,
) -> str | None:
    """The system room's decision authority for a proposal: the TREE
    ROOT OF THE **TARGET MEMBER** (D4 / C1).

    ⚠️ NOT the caller's own tree root. The CALLER is the DECIDER; the
    proposal's `member` is the TERMINAL CHILD the proposal is ABOUT
    (`room_delivery.py:385`, `:898-903`) — a member that cannot call
    tools at all. Only the tree root that OWNS THE TARGET may decide.

    The proposal row's `member` is a MEMBER NAME
    (`models.py:503-509`; `_mint_proposal` stores `member=member_name`,
    `room_delivery.py:1060`) — NOT an instance id. The name maps to an
    instance id through the room's membership rows
    (`UNIQUE(room_id, member_name)`); **LEFT rows KEEP their name
    registered**, so the mapping survives until the whole-room purge —
    which deletes the proposal row too.

    Returns the target member's tree root, or None when it cannot be
    resolved (no readable proposal row, no membership row for the name,
    or the member has no Instance row). **None = FAIL-CLOSED: nobody may
    decide** (the caller is refused `TOKEN_NOT_OWNER`).
    """
    room_id = str(room.get("room_id") or "")
    try:
        messages = await room_service.read_messages(
            room_id,
            caller_instance_id=caller_instance_id,
            after_seq=max(int(proposal_seq) - 1, 0),
            limit=1,
        )
    except Exception:  # noqa: BLE001 — fail-closed
        return None
    proposal = next(
        (
            m
            for m in messages
            if int(m.get("seq") or 0) == int(proposal_seq)
        ),
        None,
    )
    if proposal is None:
        return None
    if proposal.get("kind") != "task_proposal":
        return None
    member_name = str(proposal.get("member") or "")
    if not member_name:
        return None
    try:
        members = await room_service.list_members(
            room_id,
            caller_instance_id=caller_instance_id,
            active_only=False,
        )
    except Exception:  # noqa: BLE001 — fail-closed
        return None
    target_iid = next(
        (
            str(row.get("instance_id"))
            for row in members
            if str(row.get("member_name") or "") == member_name
        ),
        None,
    )
    if not target_iid:
        return None
    from daemon.repositories.instance.repository import (
        SQLModelInstanceRepository,
    )

    repo = SQLModelInstanceRepository(engine=room_service._repo._engine)
    return await asyncio.to_thread(repo.get_tree_root_id, target_iid)
```

**The authority resolver's anchors:** `SQLModelInstanceRepository.get_tree_root_id`
— `daemon/repositories/instance/repository.py:840-858`; it walks
`instances.parent_id` up to `_MAX_TRAVERSAL_DEPTH` and returns **`None`** when
the instance row is missing ⇒ **the sentinel path is unreachable** (the sentinel
has no `Instance` row) and a target with no resolvable tree root can never be
decided for (fail-closed). The construction precedent is
`daemon/repositories/room/service.py:469`
(`SQLModelInstanceRepository(self._engine)`).

**The payload must carry `system_kind` (one line, `daemon/repositories/room/repository.py:367-379`):** `room_payload` today returns `room_id, name, tree_root_id, owner_instance_id, state, closed_at, last_post_at, message_count, created_at, updated_at` — **not** `system_kind`. The ONE helper (`is_global_system_room`) reads `system_kind` from the payload, so the payload gains the key:

```python
def room_payload(room: ChatRoom) -> dict[str, Any]:
    return {
        "room_id": room.room_id,
        "name": room.name,
        "tree_root_id": room.tree_root_id,
        "owner_instance_id": room.owner_instance_id,
        # SYSTEM-LEVEL COMMISSION #2 (D4 / D-XR-16): the system-room
        # decision gate needs the kind. Additive — no consumer is
        # affected (no test pins the payload's key set).
        "system_kind": room.system_kind,
        "state": room.state,
        "closed_at": room.closed_at,
        "last_post_at": room.last_post_at,
        "message_count": room.message_count,
        "created_at": room.created_at,
        "updated_at": room.updated_at,
    }
```

⚠️ **The gate's condition uses the ONE helper** (Phase 1's T1.10a,
`is_global_system_room(room)` — the **sentinel-scoped** predicate, all THREE
conjuncts) — a **legacy** per-tree `ari_room` room keeps the **owner-equality**
gate, so no normal room's decision path moves.

**The footprint disclosure (D4):** this task widens the phase's footprint to `daemon/tools/room.py`; the **terminal-member notice target** in `daemon/services/room_delivery.py` is Phase 3's task (T3.8) — and it covers **FOUR** live sites, not one (C2): `:500-503` (tagged terminal), `:733-741` (CAS-miss re-route), `:909` (addressed terminal) and `:1435-1442` (boot pass).

⚠️ **R-W11 — THE DECIDER IS ARI-ONLY, AND THAT IS DISCLOSED, NOT EXTENDED.**
The global room's membership is Ari-only (the carve-out requires
`agent_id == "ari"`), so the authority a caller can hold is an **Ari tree
root** — a **non-Ari** tree root that receives a notice about one of its own
terminal members is **refused `not-a-member`** at the membership check above
(the room is members-only) and **no state changes**. **There is NO notice-only
path for a non-Ari root** — granting one would be a scope expansion (a new
auth surface) that the commission did **not** approve. The named **fail-closed
proof** is in §5's test obligations.


### T2.12 — DELETE the B2 root self-join branch (moved here from Phase 4 — S6)

**Path:** `daemon/services/joined_room_context.py`.

⚠️ **ANCHOR RE-DERIVED at base `0f63e145d`: the block is `:370-409`** (the
plan's earlier `:372-409` started two lines late — the comment block begins at
`:370`).

**The entire block is deleted** (the comment at `:370-373`, the `if
instance_id == tree_root:` at `:374`, the `_has_owner()` probe at `:376-392`,
the `try/except` at `:394-407` and the hard-coded owner line at `:408-409`):

```python
    # B2: Ari ROOT self-join — the owner row already exists (seeded in
    # PATH 1). Do NOT insert a second `child` row for the same
    # instance_id (PK conflict). Return the owner join line without
    # stamping.
    if instance_id == tree_root:
        # ensure an active owner row exists; if not, fall through to join
        def _has_owner() -> bool:
            from sqlmodel import Session as _S
            from sqlmodel import select as _select
            from daemon.repositories.room.models import ChatRoomMember

            session = _S(room_service._repo._engine)
            try:
                rows = session.exec(
                    _select(ChatRoomMember).where(
                        ChatRoomMember.room_id == room_id,
                        ChatRoomMember.instance_id == instance_id,
                        ChatRoomMember.state == "active",
                    )
                ).all()
                return len(rows) > 0
            finally:
                session.close()

        try:
            has_owner = await _asyncio.to_thread(_has_owner)
        except Exception as exc:
            # H1: same shape — the probe sat outside every try.
            cls = type(exc).__name__
            await _asyncio.to_thread(_stamp_skip, manager, instance_id, cls)
            logger.warning(
                "ari-room auto-join outcome=skipped reason=%s room=%s tree=%s instance=%s",
                cls,
                room_id,
                tree_root,
                instance_id,
            )
            return f"auto-join: skipped ({cls})"
        if has_owner:
            return f"room join: room={room_id} member_name='owner' (naming: tier 1 parent-provided)"
```

**Why it moves to Phase 2 (S6):** the branch is **correctness-coupled to the
SENTINEL OWNER** — under sentinel ownership the room's owner row is the
**sentinel's** (a different `instance_id`), so "the owner row already exists …
do NOT insert a second `child` row for the same `instance_id`" no longer
applies, and the probe is **INSTANCE-scoped, not role-scoped**
(`room_id + instance_id + state='active'`) ⇒ once the root Ari is itself an
ACTIVE member of the global room, the probe returns True and the branch
short-circuits with the **false name** `member_name='owner'` — a name that is
NOT that member's registered name (it is its 8-hex short id). Deleting the
branch is what makes the false name **impossible**, and the deletion is only
*correct* once the sentinel owns the room ⇒ it belongs with the sentinel
ownership change, not a phase later.

**The hard-coded owner line must be GONE from the source:**

```python
            return f"room join: room={room_id} member_name='owner' (naming: tier 1 parent-provided)"
```

**What Phase 4 now owns (the rest of the old T4.1):** the **kept** line
(`short_id = short_id_member_name(instance_id, existing_member_names)`) and the
root-identity invariants — a root joins like everyone else (8-hex short id,
`role="child"`). Phase 4's T4.1 is **re-scoped to "the root-identity
invariants"** and the B2-deletion half is discharged here.

**S7 — the sentinel's roster name (`system`) is NOT an addressee.** The
materialization seeds the owner row with `owner_member_name="system"`
(T2.9d) ⇒ the global room's roster renders a member called `system`. The
sentinel is **machinery, not a participant**: it has no `Instance` row, it
never posts, it never decides. ⇒ **Never address it** — neither `to: system`
nor `@system` — and the prompt surfaces and the operator guideline carry that
sentence (Phase 5's T5.4 edits).


## 4. Verification steps

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room

# G2.1 — the carve-out block is present EXACTLY as specified
grep -n -A22 'is_global_system_room(room) and agent_id == "ari"' daemon/repositories/room/membership.py

# G2.2 — the elif refusal text is BYTE-IDENTICAL to the base (POK grep-01: multi-line tolerant)
git show 0f63e145d:daemon/repositories/room/membership.py > /tmp/base_membership.py
python3 - <<'PY'
import re
base = open('/tmp/base_membership.py').read()
now  = open('daemon/repositories/room/membership.py').read()
def block(src, keyword):
    m = re.search(keyword + r' joiner_tree_root is None or joiner_tree_root != room\.tree_root_id:\n\s*raise RoomJoinCrossTreeError\(\n.*?tree-scoped; cross-tree joins fail closed\)"\n\s*\)', src, re.S)
    return m.group(0) if m else None
b = block(base, 'if')
n = block(now,  'elif')
print("ELIF TEXT IDENTICAL:", b is not None and n is not None and b.split(chr(10), 1)[1] == n.split(chr(10), 1)[1])
PY

# G2.3 — _room_readable is BYTE-IDENTICAL to the base
git show 0f63e145d:daemon/repositories/room/repository.py > /tmp/base_repository.py
python3 - <<'PY'
import re
def fn(src, name):
    m = re.search(rf'def {name}\(.*?(?=\ndef |\nclass )', src, re.S)
    return m.group(0) if m else None
base = open('/tmp/base_repository.py').read(); now = open('daemon/repositories/room/repository.py').read()
print("_room_readable IDENTICAL:", fn(base,'_room_readable') == fn(now,'_room_readable'))
PY

# G2.4 — both read branches carry the system-room narrowing
#   C4 + W4: the AUTHORITATIVE command is the ONE HELPER call count — the
#   branches call `is_global_system_room(room)`, they do NOT re-spell the
#   three conjuncts (the old bare grep expected 2 hits of the spelled
#   predicate; on a correct tree that count is 0 and the helper count is 2).
grep -c "is_global_system_room(room)" daemon/repositories/room/repository.py   # expect 2 (the two read branches)
grep -c "room.system_kind == SYSTEM_ROOM_KIND_ARI" daemon/repositories/room/repository.py   # expect 0 (the predicate is NOT re-spelled — W4)
grep -c 'if room.system_kind == SYSTEM_ROOM_KIND_ARI:' daemon/repositories/room/repository.py   # expect 0 (the predicate is NOT re-spelled — W4)
#   ⚠️ C9 — the CALL-SITE COUNT conjunct (WITHDRAWN from Phase 1's G1.9, where
#   it was FALSE at the Phase-1 boundary because the call sites do not exist
#   yet). Phase 2 owns THREE of the helper's Python call sites — the carve-out
#   (membership.py, T2.1) and the TWO read branches (repository.py, T2.6/T2.7);
#   the FOURTH (the decision gate, room.py, T2.11) is asserted by G2.12, and
#   the FIFTH (the notice target, room_delivery.py, T3.8a) is Phase 3's and
#   is asserted by G3.10.
grep -c "is_global_system_room(" daemon/repositories/room/membership.py   # expect >= 1 (the carve-out — T2.1)
grep -c "is_global_system_room(" daemon/repositories/room/repository.py   # expect >= 2 (the two read branches — T2.6/T2.7)

# G2.5 — agent_id reaches all four layers
grep -n 'agent_id' daemon/repositories/room/membership.py | head -3
grep -n 'agent_id' daemon/repositories/room/service.py | head -3
grep -n 'agent_id=agent_id' daemon/services/joined_room_context.py | head -3
grep -n 'agent_id=agent_id' daemon/tools/instance.py | head -3

# G2.6 — the three machinery APIs exist and are NOT agent-facing
grep -n 'def find_active_system_room_by_kind\|def list_system_rooms_by_kind\|def retire_system_room' daemon/repositories/room/repository.py
grep -rn 'def find_active_system_room_by_kind\|def list_system_rooms_by_kind\|def retire_system_room' daemon/tools/ daemon/routers/   # expect EMPTY

# G2.7 — the lock key is the fixed global one; the old per-tree key is gone
grep -n 'SYSTEM_ROOM_LOCK_KEY' daemon/services/joined_room_context.py
grep -rn 'ari-materialize:' daemon/   # expect only the constant's value

# G2.8 — the five hook sites are UNCHANGED (zero diff lines)
git diff 0f63e145d -- daemon/routers/mappings.py daemon/sources/adapters/slack/thread_manager.py   # expect EMPTY
#   ⚠️ D10 — the manager.py conjunct is RE-BASED TO THE PHASE BOUNDARY.
#   daemon/manager.py is PHASE 1's file (the guarded index creation), so a diff
#   against the RELEASE base 0f63e145d measures PHASE 1's work (86 diff lines
#   on a correct tree) and can NEVER be 0. The question this conjunct must
#   answer is "does PHASE 2 touch manager.py?" — and at the Phase-2 boundary
#   HEAD IS Phase 1's tip, so the phase's OWN diff is `git diff HEAD`.
MANAGER_DIFF_LINES=$(git diff HEAD -- daemon/manager.py | grep -c '^[-+]' || true)
echo "PHASE-2 DIFF LINES IN daemon/manager.py: $MANAGER_DIFF_LINES"   # expect 0 (Phase 2 does NOT touch manager.py)

# G2.9 — the prior lane's membership/spawn pins stay green UNMODIFIED
python3 -m pytest tests/unit/repositories/test_room_membership.py tests/unit/tools/test_spawn_room_join.py -q

# G2.10 — the carve-out is SENTINEL-KEYED (D1) and the lookup is SCOPE-KEYED
grep -c 'is_global_system_room(room) and agent_id == "ari"' daemon/repositories/room/membership.py   # expect 1 (the carve-out calls the ONE helper — the conjuncts live in models.py)
grep -c "tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID" daemon/repositories/room/repository.py   # expect >= 1 (the scope-keyed lookup)
#   and the LEGACY row is NOT carve-out-eligible: a per-tree ari_room room
#   still refuses a cross-tree Ari with the byte-identical tree-scoped text.

# G2.11 — the adopt belt catches the typed BASE RoomError, never MemberNameCollisionError
grep -n "except RoomError as exc:" -A 12 daemon/services/joined_room_context.py | grep -c "MemberNameCollisionError"   # expect >= 1 (the re-raise)
grep -c "except IntegrityError" daemon/services/joined_room_context.py   # expect 0 — a raw IntegrityError never escapes create_room

# G2.12 — the system-room decision authority (D4 / C1) — the ONE helper + the D4 tests
grep -c "is_global_system_room(room)" daemon/tools/room.py   # expect 1 (the decision gate calls the ONE helper — W4)
grep -c "def is_global_system_room" daemon/repositories/room/models.py   # expect 1 (the ONE definition)
#   ⚠️ C9 — the PHASE-2 call-site TOTAL (the FOUR sites Phase 2 owns: the
#   carve-out + the two read branches + the decision gate). Phase 3 owns the
#   fifth site (the notice target, room_delivery.py) and asserts it in G3.10.
python3 - <<'PY'
import pathlib
sites = {
    'daemon/repositories/room/membership.py': 1,   # the carve-out (T2.1)
    'daemon/repositories/room/repository.py': 2,   # the two read branches (T2.6/T2.7)
    'daemon/tools/room.py': 1,                    # the decision gate (T2.11)
}
total = 0
for path, minimum in sites.items():
    n = pathlib.Path(path).read_text().count("is_global_system_room(")
    total += n
    print(f"{path}: HELPER CALLS >= {minimum}:", n >= minimum)
print("PHASE-2 HELPER CALL SITES >= 4:", total >= 4)
PY
grep -n "async def _system_room_decision_authority" daemon/tools/room.py   # expect 1
#   C1 — the authority is the TARGET MEMBER's tree root, never the caller's:
grep -c "get_tree_root_id, target_iid" daemon/tools/room.py   # expect 1 (the TARGET, not the caller)
grep -c "get_tree_root_id, caller_instance_id" daemon/tools/room.py   # expect 0 (the old, wrong shape is gone)
#   and the name->instance_id roster lookup (including LEFT rows):
grep -c "active_only=False" daemon/tools/room.py   # expect 1 (the roster read keeps the LEFT rows registered)
grep -c '"system_kind": room.system_kind' daemon/repositories/room/repository.py   # expect 1 (the payload carries the kind)
```

---

## 5. Dependencies, rollback, test obligations

- **Depends on:** Phase 1 (the constants + the index).
- **Blocks:** Phases 3, 4, 5.
- **Rollback:** every change in this phase is code-only and additive — reverting the commit restores the base behaviour exactly. The **index from Phase 1 stays** (a reverting of the whole lane drops it too, via the Phase-1 DOWN).
- **Test obligations (this phase owns):**
  - the carve-out admits an Ari (`agent_id="ari"`) against the global room **and** refuses the same room for `agent_id="developer"` with the **byte-identical** tree-scoped text;
  - the carve-out **refuses** a cross-tree Ari against a **LEGACY** per-tree `ari_room` room (the sentinel key, D1) — the fail-closed intermediate state;
  - the scope-keyed lookup returns **None** for a legacy per-tree `ari_room` room (it cannot be adopted);
  - the adopt belt catches the typed base `RoomError` and **re-raises** `MemberNameCollisionError` (P-16);
  - in a system room, the **target member's own tree root** may decide a proposal; a plain member may not; the sentinel may not (the sentinel path is unreachable); a **normal** room's owner-equality gate is unchanged;
  - **C1's named proof — "root of a DIFFERENT tree (active member) is refused `TOKEN_NOT_OWNER` for a proposal about another tree's member"**: the fixture has TWO trees, each with an ACTIVE Ari member of the global room; a proposal is minted about tree B's terminal member; tree A's root calls `room_task_decision` ⇒ the refusal token is `TOKEN_NOT_OWNER`, **no decision row is written**, and the proposal stays unanswered;
  - **R-W11's named fail-closed proof — "a non-Ari tree root receives the notice, is refused `not-a-member`, no state change"**: the notice about a non-Ari tree's terminal member is delivered (the notice is a delivery, not a grant); the non-Ari root's `room_task_decision` call is refused with `TOKEN_NOT_A_MEMBER`; **no decision row, no membership row, no other state change** is written;
  - **W9's named proof — `test_cross_tree_ari_cannot_join_legacy_room`**: a cross-tree Ari is refused against a **LEGACY** per-tree `ari_room` room with the byte-identical tree-scoped text;
  - **W9's named proof — `test_scope_keyed_lookup_ignores_legacy_row`**: `find_active_system_room_by_kind` returns `None` for a database whose only `ari_room` row is a legacy per-tree row;
  - the B2 branch is gone: `member_name='owner'`, `_has_owner` and `instance_id == tree_root` do **not** appear in `joined_room_context.py`, and a root joining the global room produces ONE membership row with the 8-hex short id and `role="child"` (T2.12);
  - the carve-out still refuses an Ari whose `joiner_tree_root is None`;
  - `agent_id=None` gets tree-scoped refusal (fail-closed);
  - both read branches narrow the system room to `is_active_member`;
  - a normal room's read behaviour is unchanged (the prior lane's pins stay green **unmodified**);
  - the global materialization is idempotent: a second PATH-1 attempt finds the room and joins it;
  - the IntegrityError path adopts the winner rather than creating a second row;
  - the fault posture: a lookup fault stamps a skip and never falls through to create.
- **Test obligations (inherited, must stay green unmodified):** `tests/unit/repositories/test_room_membership.py` (`:167/:173/:181/:300/:328`), `tests/unit/tools/test_spawn_room_join.py` (`:430/:441/:501/:163-171`).
- ⚠️ **R9-3(b) — the `:280` supersession (this phase OWNS it; it is NOT in the inherited-green list and must NOT be added to it):** `tests/unit/tools/test_instance_auto_join.py:280` (`test_foreign_owned_marker_skip`) is superseded by this phase's **T2.9** (the foreign-owned probe and its skip reason are deleted — **AC2.6**), so its asserted string is unproducible ⇒ it is removed here and replaced by Phase 3's reconcile-retire proof. It was **green at the Phase-1 boundary** and is **red at the Phase-2 boundary** until this supersession lands.
- **Phase-local risks (carried into the program risk table):** R-XR-3 (`_room_readable` edited), R-XR-4 (a propagation layer missed), R-XR-1 (the global room's creation refused by the index while the legacy row is active — this is why Phase 3 exists), R-XR-2 (the carve-out window on a legacy room — **narrowed by D1**: the window is now "no global room yet", fail-closed, instead of "a cross-tree Ari joins a tree-scoped room", fail-open).

---

## 6. Acceptance criteria

| ID | Criterion |
|----|-----------|
| **AC2.1** | `membership.validate_room_join` accepts `agent_id: str \| None = None` and its conjunct-3 region is **character-for-character** the block of §3.1c — including the `elif` refusal text, which is byte-identical to the base. |
| **AC2.2** | The four layers pass `agent_id`: `membership.py` (signature), `repository.py` (`:917-930`), `service.py` (`:307-321`), `joined_room_context.py:429`, `daemon/tools/instance.py:3177-3178`. |
| **AC2.3** | `_room_readable`'s source is **byte-identical** to the base; the two callers carry the `if is_global_system_room(room): readable = is_active_member` branch (exactly **2** occurrences of the helper call in `repository.py`, and **0** re-spelled predicates — W4). |
| **AC2.4** | The three machinery APIs exist in `repository.py` and appear **nowhere** under `daemon/tools/` or `daemon/routers/`. |
| **AC2.5** | `SYSTEM_ROOM_LOCK_KEY = "ari-materialize:system"` is the only materialize lock key; the string `ari-materialize:` appears nowhere else in `daemon/`. |
| **AC2.6** | PATH 1 creates the global room with `tree_root_id=SYSTEM_ROOM_TREE_SCOPE_ID`, `owner_instance_id=SYSTEM_ROOM_TREE_SCOPE_ID`, `owner_member_name="system"`, `owner_agent_id="ari"`, `system_kind=SYSTEM_ROOM_KIND_ARI`; the foreign-owned probe and the ignore-forever block are gone. ⚠️ **R9-3(b) — the `:280` supersession rides this criterion:** with the probe and the skip reason gone, `tests/unit/tools/test_instance_auto_join.py:280` (`test_foreign_owned_marker_skip`) can no longer produce its asserted `auto-join: skipped (foreign-owned-system-room)` ⇒ it is **superseded at this phase** (removed here; the replacement is Phase 3's reconcile-retire proof) and **must not** be claimed green-unmodified by this phase or any later one. |
| **AC2.7** | An `IntegrityError` from the create leads to a re-lookup + **adopt**, never to a second row and never to a failed spawn. |
| **AC2.8** | The five hook sites have **zero** diff lines against the base. |
| **AC2.9** | `tests/unit/repositories/test_room_membership.py` and `tests/unit/tools/test_spawn_room_join.py` are green, and the five named prior-lane pins were **not modified** (the diff shows additions only). |
| **AC2.10** | The carve-out is **sentinel-keyed**: it calls the ONE helper `is_global_system_room(room)` (whose three conjuncts are `system_kind == SYSTEM_ROOM_KIND_ARI` **and** `tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID` **and** `owner_instance_id == SYSTEM_ROOM_TREE_SCOPE_ID`) **and** requires `agent_id == "ari"`; a **legacy** per-tree `ari_room` room is therefore NOT carve-out-eligible and still refuses a cross-tree Ari with the **byte-identical** tree-scoped text. |
| **AC2.11** | Both read branches carry the **sentinel-scoped** condition, so a legacy per-tree `ari_room` room keeps the untouched `_room_readable` path — **no other room's predicate moved** (the prior lane's hard constraint 1). |
| **AC2.12** | The adopt belt catches the typed base `RoomError` and re-raises `MemberNameCollisionError`; **no** `except IntegrityError` remains in the helper (P-16). The scope-keyed lookup is the one PATH 1 calls. |
| **AC2.13** | **The system-room decision authority is the TARGET MEMBER'S OWN TREE ROOT (D4 / C1).** The gate resolves the `task_proposal` row at `proposal_seq`, takes its `member` (a member **NAME** — `models.py:503-509`; `_mint_proposal` stores `member=member_name`, `room_delivery.py:1060`), maps it to an `instance_id` through the room's membership rows **including the LEFT rows** (`active_only=False`), and compares `get_tree_root_id(target_iid)` with the caller. The sentinel cannot decide (no `Instance` row ⇒ `None` ⇒ fail-closed); a **root of a DIFFERENT tree** is refused `TOKEN_NOT_OWNER`; a **non-Ari** tree root is refused `not-a-member` with no state change (R-W11 — no notice-only path); a **normal** room's owner-equality gate is byte-identical to the base. `room_payload` carries `system_kind`. |

---

## 7. Gates

| ID | Gate | Passes when |
|----|------|--------------|
| **G2.1** | The carve-out block | §4's G2.1 block shows the exact §3.1c block |
| **G2.2** | The `elif` text is unchanged | the G2.2 script prints `ELIF TEXT IDENTICAL: True` |
| **G2.3** | `_room_readable` is unchanged | the G2.3 script prints `_room_readable IDENTICAL: True` |
| **G2.4** | Both read branches present + **the Phase-2 call sites** (C9) | §4's G2.4 block: `grep -c "is_global_system_room(room)" daemon/repositories/room/repository.py` == **2** and the re-spelled predicate count == **0** (the ONE helper — W4); and — ⚠️ **C9, the CALL-SITE COUNT conjunct moved here from Phase 1's G1.9** (it was FALSE at the Phase-1 boundary: the call sites do not exist yet) — `grep -c "is_global_system_room(" daemon/repositories/room/membership.py` ≥ **1** (the carve-out, T2.1) and the same grep on `daemon/repositories/room/repository.py` ≥ **2** (the two read branches, T2.6/T2.7) |
| **G2.5** | `agent_id` reaches four layers | G2.5 shows a hit in each of the four files |
| **G2.6** | The machinery APIs are not agent-facing | G2.6's tool/router grep is **EMPTY** |
| **G2.7** | The lock key is global and singular | G2.7 shows one definition and no other `ari-materialize:` occurrence |
| **G2.8** | The hook sites are untouched (+ the manager.py conjunct, RE-BASED) | G2.8's two `git diff 0f63e145d -- …` diffs are **EMPTY**; and the manager.py conjunct prints `PHASE-2 DIFF LINES IN daemon/manager.py: 0` — ⚠️ **D10: that conjunct is `git diff HEAD -- daemon/manager.py` (the PHASE BOUNDARY — at Phase 2, HEAD IS Phase 1's tip), NOT `git diff 0f63e145d -- daemon/manager.py`** (the release-base form measures Phase 1's 86 diff lines and can never be 0) |
| **G2.9** | The prior lane's pins stay green | G2.9 passes with no modification to the named pins |
| **G2.10** | The carve-out and the lookup are sentinel-keyed | §4's G2.10 block: the carve-out calls the ONE helper `is_global_system_room` (the three conjuncts live in `models.py`, Phase 1's T1.10a), the scope-keyed lookup carries both sentinel conjuncts in its WHERE clause, and the legacy-room refusal test passes |
| **G2.11** | The adopt belt's mechanism | §4's G2.11 block shows `except RoomError as exc:` with the `MemberNameCollisionError` re-raise, and **0** `except IntegrityError` |
| **G2.12** | The system-room decision authority (D4 / C1) + **the Phase-2 call-site TOTAL** (C9) | §4's G2.12 block passes: the decision gate calls the ONE helper (`is_global_system_room(room)` == 1 in `daemon/tools/room.py`); ⚠️ **C9 — the CALL-SITE COUNT conjunct lives here**: the per-site prints show `membership.py` ≥ **1**, `repository.py` ≥ **2**, `room.py` ≥ **1** and `PHASE-2 HELPER CALL SITES >= 4: True` (the FOUR sites Phase 2 owns; Phase 3's fifth site is asserted by G3.10); `_system_room_decision_authority` resolves the **TARGET** member (`get_tree_root_id, target_iid` == 1) and the old caller-shaped call (`get_tree_root_id, caller_instance_id`) == **0**; the roster read keeps the LEFT rows (`active_only=False` == 1); and **the D4 tests pass** — the target's own tree root may decide; a **root of a DIFFERENT tree** (an active member) is refused `TOKEN_NOT_OWNER` for a proposal about another tree's member; the sentinel cannot decide; a non-Ari tree root is refused `not-a-member` with no state change (R-W11); a normal room's gate is unchanged |
