# Research Findings — Chatroom Subsystem Core

> **Provenance:** verbatim report of explorer instance `plan-explorer-rooms-core` (`01a0ebda-3420-4fb0-9a7b-e52776bcdc09`), delivered 2026-12-04. Staged by the planner for the plan-creation worker. Content is the explorer's own, unedited; all citations are `file:line` at worktree HEAD `d9db17884` (branch `feature/ari-nest-room`).

## Confidence: HIGH

## Concise
The chatroom subsystem is three tables (`chatrooms`, `chatroom_members`, `room_messages`) with the tree-scope enforced in exactly two live places — the spawn-time join predicate (`RoomJoinCrossTreeError`, `daemon/repositories/room/membership.py:275`) and the per-tree room-budget counts — while the read predicate (`_room_readable`, `daemon/repositories/room/repository.py:382`) and all six tool bodies are tree-agnostic and gate on membership rows only. The per-tree "ari-room" machinery already exists and landed in this worktree (`system_kind` marker, `get_system_room`, `maybe_auto_join_tree_room`), so the nest-wide change is a re-scoping of that machinery, not a green-field build.

---

## 1. MODEL + TABLE

**SQLModel class** — `ChatRoom`, `daemon/repositories/room/models.py:193-271`, `__tablename__ = "chatrooms"` (`:196`).

| Column | Type | Null | Site |
|---|---|---|---|
| `room_id` | TEXT, **PK** | no | `models.py:209-212` |
| `name` | TEXT | no | `models.py:213-216` |
| `tree_root_id` | TEXT | **no** | `models.py:217-223` |
| `owner_instance_id` | TEXT | **no** | `models.py:224-231` |
| `state` | TEXT, default `'active'` | no | `models.py:232-236` |
| `closed_at` | TEXT | yes | `models.py:237-241` |
| `last_post_at` | TEXT | yes | `models.py:242-249` |
| `message_count` | BIGINT, default 0 | no | `models.py:250-258` |
| `created_at` | TEXT | no | `models.py:259-262` |
| `updated_at` | TEXT | no | `models.py:263-266` |
| `system_kind` | TEXT | yes | `models.py:267-271` — "D-AR-1: durable system-room marker (e.g. 'ari_room')" |

Indexes (`models.py:198-207`): `idx_chatrooms_tree_root_id (tree_root_id)` `:202`; `idx_chatrooms_state_closed_at (state, closed_at)` `:204`; `idx_chatrooms_state_last_post_at (state, last_post_at)` `:206`.

**Migrations**
- Base: `daemon/migrations/versions/20261115_080000_create_chatroom_tables.sql:84-95` (table, 10 columns) + `:97-104` (3 indexes).
- `system_kind` added by `daemon/migrations/versions/20261203_000000_add_room_tags_and_chatroom_system_kind.sql:9` (UP) / `:13` (DOWN) — one file, two columns (also `room_messages.tags` `:8`/`:12`).
- PostgreSQL mirror: `daemon/manager.py:9570-9573` (`ALTER TABLE chatrooms ADD COLUMN IF NOT EXISTS system_kind TEXT`).
- Execution pin (exact, ordered): `tests/unit/repositories/test_room_migration_runner_execution.py:88-92` — `PINNED_COLUMNS["chatrooms"]` now 11 columns, `system_kind` LAST. Migration filename constant: `tests/helpers/migration_execution.py:38-39`.

**WRITES of `tree_root_id` / `owner_instance_id`**
1. `repository.py:534-546` — `ChatRoom(... tree_root_id=tree_root_id (:537), owner_instance_id=owner_instance_id (:538), system_kind=system_kind (:545))`; owner membership row seeded at `:547-557` with `instance_id=owner_instance_id` (`:549`), `role="owner"` (`:552`).
2. `service.py:190-223` — async facade passing `tree_root_id`/`owner_instance_id`/`system_kind` through (`:194-211`); lifecycle broadcast carries `tree_root_id` (`:219`).
3. `tools/room.py:590-609` — `room_create` resolves the caller's tree root (`:590-592`) and stamps it (`:605`), owner = caller (`:606`).
4. `joined_room_context.py:276-283` — the ari-room materialization: `create_room(name=ARI_ROOM_NAME, tree_root_id=tree_root, owner_instance_id=tree_root, owner_member_name="owner", owner_agent_id="ari", system_kind=SYSTEM_ROOM_KIND_ARI)`.

**EVERY query that FILTERS on `tree_root_id`** (the core change surface)

| # | Site | Query |
|---|---|---|
| 1 | `repository.py:574-581` | create-time per-tree active-room count: `WHERE ChatRoom.tree_root_id == tree_root_id AND state=='active'` → `RoomJoinRoomCapError` `:582-588` |
| 2 | `repository.py:709` (+`:713`) | `get_system_room`: `tree_root_id == X AND name == N AND state=='active' AND system_kind == K AND owner_instance_id == tree_root_id` |
| 3 | `repository.py:726` | `find_system_room_any_owner`: same minus the owner conjunct |
| 4 | `repository.py:1409` | `list_rooms_for_tree`: `WHERE ChatRoom.tree_root_id == tree_root_id` (the tree-scoped FE list) |
| 5 | `membership.py:296-304` | join conjunct 5: count ACTIVE sibling rooms `WHERE tree_root_id == room.tree_root_id AND room_id != target` |
| 6 | `membership.py:275` | join conjunct 3: `joiner_tree_root != room.tree_root_id` → `RoomJoinCrossTreeError` |

Payload exposure: `repository.py:371` (`room_payload` → `"tree_root_id"`), `repository.py:1262` (purge event data).

---

## 2. STATE LIFECYCLE

**Enum** — `RoomState` (`models.py:95-106`): `ACTIVE = "active"`, `CLOSED = "closed"`. **No PURGED state** — purge is row deletion, by design:

> "The third lifecycle outcome, PURGE, is NOT a state — it is the transactional deletion of every room row" — `models.py:99-102`

`ROOM_LIVE_STATES = {active}` / `ROOM_CLOSED_STATES = {closed}` (`models.py:181-182`).

**Transition sites**

| Transition | Who | Site |
|---|---|---|
| (none) → `active` | room create | `repository.py:539` (`state=RoomState.ACTIVE.value`) |
| `active` → `closed` | **`close_room` is the ONLY producer** | `repository.py:680-682` (sets `state=CLOSED`, `closed_at=now`, `updated_at=now`); guards: owner-only `:670-674` (`RoomNotOwnerError`), forward-only `:675-679` (`RoomClosedError`), absent/purged `:666-669` (`RoomNotFoundError`) |
| `closed` → *gone* | GC sweeper | `room_gc.py:435-455` → `service.purge_room` → `repository.purge_room` |
| `active` → *gone* | GC sweeper (P-idle) | same |

**Purge path** — `repository.purge_room` (`repository.py:1212-1307`), ONE transaction: counts rows (`:1239-1252`) → ONE content-free `room_purged` event (`:1254-1269`, `instance_id = room.owner_instance_id`) → DELETE `room_messages` (`:1271-1275`) → `chatroom_members` (`:1276-1280`) → `chatrooms` (`:1281-1285`) → commit (`:1286`). Child-first is mandatory because the child FKs are NO ACTION (no `ondelete=`) — `models.py:31-36`, `:311-318`.

**GC triggers** — `daemon/services/room_gc.py`:
- `ROOM_GC_CLOSE_AGE_DAYS = 14` (`:89-90`) → P-close: `state=closed AND closed_at < now−14d` (`:360-373`).
- `ROOM_GC_IDLE_AGE_HOURS = 72` (`:92-94`) → P-idle: `state=active AND (last_post_at or created_at) < now−72h` **AND** no living participant (`:375-422`; skips: undelivered-tagged rows `:403-411`, live participants `:412-421`).
- Liveness set = `members(active) ∪ owner ∪ owner-ancestry` (`:468-517`).
- Sweeper wired at `manager.py:2602`, scheduled at `manager.py:4906`; interval `ROOM_GC_INTERVAL_HOURS = 6.0` (`:97`).

> ⚠️ **A system room is NOT exempt from GC.** `room_payload` (`repository.py:367-379`) does not carry `system_kind`, and `room_gc.py` never reads it. A nest-wide singleton with no activity for 72h and no live member is a purge candidate today.

---

## 3. MEMBERSHIP

**Model** — `ChatRoomMember` (`models.py:277-368`), table `chatroom_members`.

| Column | Type | Site |
|---|---|---|
| `room_id` | TEXT, **PK part 1**, FK → `chatrooms.room_id` (NO ACTION) | `models.py:304-319` |
| `instance_id` | TEXT, **PK part 2** | `models.py:320-323` |
| `member_name` | TEXT NOT NULL | `models.py:324-330` |
| `agent_id` | TEXT NULL (denormalized tag-resolution aid) | `models.py:331-335` |
| `role` | TEXT NOT NULL (`owner`/`parent`/`child`) | `models.py:336-339` |
| `joined_at` | TEXT NOT NULL | `models.py:340-343` |
| `last_read_seq` | BIGINT default 0 | `models.py:344-353` |
| `last_delivered_seq` | BIGINT default 0 | `models.py:354-363` |
| `state` | TEXT (`active`/`left`) | `models.py:364-368` |

Constraints (`models.py:291-302`): composite PK `(room_id, instance_id)` (`:304-323`) → duplicate membership structurally impossible; `UNIQUE(room_id, member_name)` named `uq_chatroom_members_room_member_name` (`:295-299`); index `idx_chatroom_members_instance_id` (`:301`).

**There is NO `tree_root_id` column on the membership table** — membership is **not** tree-scoped at the schema level.

**Join / leave / remove**
- `membership.join_room_in_session` (`membership.py:320-410`) — builds the row inside the caller's transaction, runs the tier-4 suffix registry (`:357`, `resolve_member_name` `:215-230`), stamps `joined_at` (`:364`), emits the `room_join` event on the **owner's** stream (`:385-398`).
- `repository.join_room` (`repository.py:930-971`) — standalone surface, under the service's per-room lock.
- `service.join_room` (`service.py:323-367`).
- Spawn path: inserts inside the spawn transaction (`tools/instance.py:_prepare_room_join:3141-3191`).
- `membership.leave_room` (`membership.py:464-536`) — sets `state='left'` (`:512`), **the row is never deleted** (`:470-476`), the owner row is exempt (`:504-508` → `RoomLeaveOwnerError`), the member name stays registered (UNIQUE spans LEFT rows).
- `membership.restore_eligibility` (`membership.py:416-458`) — `room.state ∈ {active, closed}` ∧ `member.state == active`.
- Caps: `ROOM_MAX_MEMBERS = 16` (`membership.py:126`, ACTIVE rows only, owner counts, LEFT free), `ROOM_MAX_ACTIVE_ROOMS_PER_TREE = 8` (`:127`).

**Can an instance be a member of a room whose `tree_root_id` differs from its own tree root?**
**Yes — structurally.** The membership table has no tree column, and the read/write paths never consult `tree_root_id`. The **only** guard is the *admission-time* conjunct 3:

> `if joiner_tree_root is None or joiner_tree_root != room.tree_root_id:` → `RoomJoinCrossTreeError` — `membership.py:275-281`
> "the joiner's resolved tree root does not equal ``room.tree_root_id`` (rooms are tree-scoped). Fail-closed when the joiner's tree root cannot be resolved at all." — `membership.py:163-166`

Once a membership row exists, **nothing re-checks the tree**. The spawn tool surfaces it as: `"ERROR: spawn refused — room join rejected: cross-tree join. … HINT: rooms are scoped to their creating instance's tree"` (`tools/instance.py:3212-3218`).

---

## 4. ROOM TOOLS

All six live in **`daemon/tools/room.py`**, factory `create_room_tools` (`:514-…`), tool list `ROOM_TOOLS` (`:140-147`). Category key `room` (`:134`), privileged (docstring `:38-44`).

**Common layer-2 gate** — `_gate` (`:240-275`) → `_is_authorized` (`:223-237`): requires a non-empty agent id and a caller instance id. `_refusal` envelope shape: `f"Error: {label} REFUSED — reason={token}: {message}"` (`:213-220`).

| Tool | Def | Service call | Authorization / scoping checks (in order) |
|---|---|---|---|
| `room_create` | `:540` | `room_service.create_room` `:603-609` | gate `:544` → **reserved name `"ari-room"`** `:549-554` (`TOKEN_RESERVED_ROOM_NAME`) → name bound `:561-576` → **tree root resolution** `:590-599` (fail-closed if unresolvable) → create → `RoomJoinRoomCapError` → `TOKEN_ROOM_CAP` `:626-642` |
| `room_post` | `:649` | `append_message` `:840-849` | gate `:658` → body/length `:668-679` → **existence** `get_room` `:692-698` → **membership gate** `:704-711` → per-turn post budget `:735-755` → roster `:756-759` → append → `RoomClosedError`→`room-closed` `:850-856`, `RoomNotFoundError`→`room-not-found` `:857-862` |
| `room_read` | `:938` | `read_messages` `:986-992` | gate `:947` → existence `:965-971` → tag validation `:972-982` → **read predicate** (`_require_room_access`) → `RoomNotFoundError`→`room-not-found` `:993-999` → read-cursor ACK `:1004-1008` → roster epilogue `:1017-1031` |
| `room_set_working_tags` | `:1076` | `set_member_working_tags` (service `:451-501`) | gate `:1078` → kill-switch `:1084-1089` → tag validation `:1097-1117` → **membership gate** `:1125-1130` |
| `room_task_decision` | `:1156` | `delivery.record_task_decision` `:1225-1232` | gate `:1165` → delivery service present `:1180-1186` → existence `:1200-1206` → **OWNER gate** `:1210-1216` → **membership gate** `:1217-1223` → `RoomNotFoundError`→`no-such-proposal` `:1233-1238` |
| `room_close` | `:1285` | `close_room` `:1337-1340` | gate `:1289` → existence `:1306-1314` → **OWNER gate** `:1319-1325` → **membership gate** `:1329-1335` → `RoomNotFoundError` `:1341-1346`, `RoomNotOwnerError` `:1347-1355`, `RoomClosedError` `:1356-1364` |

> **None of the six bodies compares the caller's tree root with the room's `tree_root_id`.** Only `room_create` resolves a tree root — to *stamp* the new room. Every other verb's scope is decided by the membership row (`get_member`) and, for reads, the owner-ancestry chain.

---

## 5. READ PREDICATE

**Definition** — `daemon/repositories/room/repository.py:382-391`:

```python
def _room_readable(*, is_active_member: bool, owner_ancestry_ok: bool) -> bool:
    """The shared fail-closed read decision (single definition). …"""
    return is_active_member or owner_ancestry_ok
```

**Every caller (2)**
1. `repository.py:902-906` — inside `_require_room_access` (`:865-911`), the single read gate for `list_messages` (`:1131`), `unread_count` (`:1147+`), `list_members` (`:753`).
2. `repository.py:1601-1605` — `list_readable_rooms_for_caller` (`:1558-1618`), the caller-scoped room list (predicate evaluated per room, then clamped).

`_require_room_access` resolution order (`:880-911`): (1) room row exists? no → `RoomNotFoundError` "absent or purged — R2: purged rooms are nonexistent" (`:883-886`); (2) membership row with `state == "active"`? (`:887-891`); (3) caller ∈ owner-ancestry chain (`:898-901`), computed by `_owner_ancestry_chain` (`:842-863`: the owner + every ancestor via `instances.parent_id`, bounded by `_ANCESTRY_WALK_DEPTH`, fail-closed on cycles); (4) neither → `RoomNotFoundError` "not an active member and not in the owner-ancestry chain" (`:907-911`).

**What makes a room readable today (one paragraph):** A room is readable to an instance iff that instance holds an **ACTIVE membership row** in the room (`chatroom_members.state == 'active'`, owner rows included) **OR** the instance lies in the room **owner's ancestor chain** (the owner itself plus every `parent_id` ancestor of the owner, walked from `instances`). The predicate is fail-closed: absent membership **and** absent ancestry ⇒ the room is reported as *not found*, never as *access denied*, so room existence does not leak across the boundary (`repository.py:160-168`). Crucially the predicate never looks at `tree_root_id` — so the *read* scope of a room is a **membership/ancestry** scope, while the *join* scope of a room is a **tree** scope. Those two are different scopes, and that asymmetry is the hinge of the nest-wide change.

---

## 6. THE REFUSAL PATH

**The token** — `TOKEN_ROOM_NOT_FOUND = "room-not-found"` (`tools/room.py:160`); envelope built by `_refusal` (`:213-220`): `Error: {label} REFUSED — reason=room-not-found: {message}`.

**The literal string `room-not-found: absent or purged` does not exist in the codebase.** The verbatim strings are:

| Verbatim message | Sites |
|---|---|
| `room {room_id} does not exist (absent or purged)` | `tools/room.py:696-697` (post, pre-check), `:860-861` (post, append), `:969-970` (read, pre-check), `:1204-1205` (task_decision), `:1312-1313` + `:1344-1345` (close) |
| `room {room_id} is not available to you (not a member, or it was purged)` | `tools/room.py:996-998` (read, via the fail-closed predicate) |

Repository-side text: `repository.py:884-885` (`_require_room_access`), `repository.py:1049` (`append_message`), `membership.py:496` (`leave_room`).

**The branches that produce it**
- `room_post` pre-check (`room.py:692-698`): `room = await room_service.get_room(room_id)` → `None` ⇒ not-found. `get_room` is **existence WITHOUT any ACL predicate** (`repository.py:698-702`, `service.py:441-442`) — it does **not** filter by tree root.
- `room_post` append (`room.py:857-862`): `RoomNotFoundError` from `append_message` (`repository.py:1047-1050`) — fires only if the row vanished between the pre-check and the append.
- `room_read` (`room.py:993-999`): `RoomNotFoundError` from `_require_room_access` — i.e. **the caller is neither an active member nor in the owner-ancestry chain**.

**Why a sibling instance under a different tree root gets it when posting to another tree root's room id — the exact reason:**
- For **`room_post` to an existing room in another tree**, this worktree's code does **not** produce `room-not-found`. `get_room` returns the row (`repository.py:698-702`, no tree filter) so the pre-check at `room.py:692` passes; the **membership gate** fires instead:

  ```python
  member = await room_service.get_member(room_id, caller_instance_id)
  if member is None or member.get("state") != "active":
      return _refusal("room_post", TOKEN_NOT_A_MEMBER,
                      f"you are not an active member of room {room_id} — …")
  ```
  — `tools/room.py:704-711`. (`get_member` is a composite-PK lookup, `repository.py:737-742`.)

- The cross-tree refusal that **is** `room-not-found` is the **read** path (`room.py:993-999`), because the read predicate is membership ∪ owner-ancestry and a sibling under a different tree is neither — fail-closed not-found.

- The cross-tree refusal at **spawn/join** time is a third, distinct string: `"ERROR: spawn refused — room join rejected: cross-tree join. …"` (`tools/instance.py:3212-3218`).

**⇒ Ground-truth reconciliation (flag for the plan):** the measured `room-not-found` refusal is consistent with the **read** path (or with a room id that has no row). If the measurement was definitely a `room_post`, then either (a) the posted room id had no row in that database, or (b) the exercised build differs from this worktree. What the code says with certainty is: **`tree_root_id` is enforced at JOIN admission, not at post/read time.** For the nest-wide plan this matters: removing the tree scope does **not** require touching the post/read path at all — it requires changing the admission predicate (`membership.py:275`) and the system-room resolution (`repository.py:709`, `:726`).

---

## 7. IDENTITY

**Room id minting** — `daemon/repositories/room/repository.py:149-150`:
```python
def _new_room_id() -> str:
    return str(uuid.uuid4())
```
Plain UUID4, **no prefix**. `create_room` also accepts an explicit `room_id` (`repository.py:501`, used at `:522` `rid = room_id or _new_room_id()`), so a caller can pin a well-known id.

**Short-id / prefix-match resolution: NONE for room ids.** There is no prefix resolver anywhere in the room domain. The only "short id" is `short_id_member_name` (`joined_room_context.py:154-160`) — an 8/12/16-hex-char **member name** derived from the *instance* id (collision-extended), not a room id.

**Predefined / builtin / system-room concept — EXISTS, but PER-TREE:**
- Constants (`daemon/services/joined_room_context.py:130-133`):
  ```python
  ARI_ROOM_NAME = "ari-room"
  SYSTEM_ROOM_KIND_ARI = "ari_room"
  ARI_ROOM_JOIN_AGENT_IDS: frozenset[str] = frozenset({"ari"})
  ```
- Durable marker column `chatrooms.system_kind` (`models.py:267-271`; migration `20261203_000000_...sql:9`; PG mirror `manager.py:9570-9573`).
- Resolution reads (both **tree-scoped**): `repository.get_system_room(tree_root_id, system_kind, name)` (`repository.py:704-719`) and `repository.find_system_room_any_owner(tree_root_id, system_kind, name)` (`:721-735`).
- Reserved-name guard so agents cannot create it: `tools/room.py:549-554`.
- Env kill-switch: `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` (`joined_room_context.py:145-151`).

**Is there a nest-wide / well-known room id or alias? NO.** Greps for `predefined|well.known|nest.wide|nest_wide|NEST_ROOM|builtin_room` over `daemon/` return only (a) agent-prompt-baseline meanings of "predefined agent" (`daemon/api.py:1667-1737`, `daemon/services/baseline_service.py:1,149-187`), and (b) the **operator** nest-wide *room list* route (`daemon/routers/rooms.py:37-42`, `:329`; `repository.py:1530` `list_all_rooms_with_extras`; `service.py:567-573`) — which is a **read breadth** over all trees, not a room scope.

**How a well-known room would be found today:** `get_system_room(tree_root_id, "ari_room", "ari-room")` — the `tree_root_id` conjunct (`repository.py:709`) plus the `owner_instance_id == tree_root_id` conjunct (`:713`) are precisely what makes it per-tree. There is **no `UNIQUE(name)`** on `chatrooms` (only the PK — `20261115_080000_create_chatroom_tables.sql:84-95`), so a nest-wide lookup by `(system_kind, name)` alone must carry a deterministic tie-break — the existing one is `created_at DESC, room_id ASC` (`repository.py:714`, `:730`).

---

## 8. SCOPING ASSUMPTION SWEEP — every "a room belongs to a tree root" site

**Schema / model**
1. `daemon/repositories/room/models.py:202` — index `idx_chatrooms_tree_root_id`; the comment says "the join predicate resolves the joiner's tree root and compares it against this column".
2. `models.py:217-223` — `tree_root_id` NOT NULL; "Instance-tree root the room is scoped to — join admission compares the joiner's resolved tree root against this."
3. `models.py:224-231` — `owner_instance_id` = creator; for the ari room the creator *is* the tree root.
4. `daemon/migrations/versions/20261115_080000_create_chatroom_tables.sql:87` — `tree_root_id TEXT NOT NULL` (no nullable escape hatch for a nest-wide room).
5. `tests/unit/repositories/test_room_migration_runner_execution.py:89` — `PINNED_COLUMNS["chatrooms"]` pins `tree_root_id` in position 3 (an exact-ordered `==` compare).

**Repository**
6. `repository.py:371` — `room_payload` exposes `tree_root_id` (every payload consumer sees it).
7. `repository.py:537` — `create_room` writes `tree_root_id`.
8. `repository.py:574-588` — create-time per-tree active-room budget count (`WHERE tree_root_id == X`) → `RoomJoinRoomCapError`.
9. `repository.py:709` — `get_system_room` filters `tree_root_id == X`.
10. `repository.py:713` — `get_system_room` filters `owner_instance_id == tree_root_id` (owner ≡ tree root).
11. `repository.py:726` — `find_system_room_any_owner` filters `tree_root_id == X`.
12. `repository.py:1262` — the purge event carries `tree_root_id`.
13. `repository.py:1385-1424` — `list_rooms_for_tree` = "Every room in the TREE scope"; `WHERE tree_root_id == tree_root_id` at `:1409`.
14. `repository.py:842-863` — `_owner_ancestry_chain` anchors the readable scope on the owner instance (a tree-shaped anchor).
15. `repository.py:670` — close is owner-only (owner ≡ tree root for the ari room).
16. `repository.py:1597-1600` — `list_readable_rooms_for_caller` scope = owner + descendants (no tree filter; tree-shape comes from the owner).

**Membership**
17. `membership.py:10` — module contract: "the joiner's resolved tree root equals ``room.tree_root_id``".
18. `membership.py:249-251` — conjunct 3 documented as the tree-equality admission clause.
19. `membership.py:275-281` — `RoomJoinCrossTreeError` raise ("rooms are tree-scoped; cross-tree joins fail closed").
20. `membership.py:296-311` — conjunct 5 counts ACTIVE sibling rooms **by `tree_root_id`** (per-tree room budget).
21. `membership.py:127` — `ROOM_MAX_ACTIVE_ROOMS_PER_TREE = 8`.
22. `membership.py:163-166` — the error class docstring ("rooms are tree-scoped").

**Service**
23. `service.py:194-211` — `create_room` facade passes `tree_root_id` through.
24. `service.py:219` — the `room_created` lifecycle broadcast carries `tree_root_id`.
25. `service.py:307-321` — `validate_room_join` facade carries `joiner_tree_root`.
26. `service.py:557-563` — `list_rooms_for_tree` facade.

**Tools**
27. `tools/room.py:334-342` — `_tree_root_id(manager, instance_id)` helper ("the room's scope anchor").
28. `tools/room.py:590-599` — `room_create` resolves the caller's tree root; unresolvable ⇒ fail-closed `invalid-input`.
29. `tools/room.py:603-609` — `room_create` stamps `tree_root_id=tree_root`.

**Ari-room machinery (the per-tree singleton itself)**
30. `joined_room_context.py:133` — `ARI_ROOM_JOIN_AGENT_IDS = frozenset({"ari"})`.
31. `joined_room_context.py:214` — auto-join resolves the instance's tree root (fail-closed skip `:218-230`).
32. `joined_room_context.py:237` — per-tree materialization lock key `f"ari-materialize:{tree_root}"`.
33. `joined_room_context.py:240-242` — `get_system_room(tree_root, "ari_room", "ari-room")`.
34. `joined_room_context.py:253-255` — `find_system_room_any_owner(tree_root, …)` probe.
35. `joined_room_context.py:276-283` — materialization writes `tree_root_id=tree_root, owner_instance_id=tree_root`.
36. `joined_room_context.py:374-409` — the "Ari ROOT self-join" branch (`instance_id == tree_root` ⇒ owner row, no second join).
37. `joined_room_context.py:429` — `validate_room_join(room_id=room_id, joiner_tree_root=tree_root)` — passes **the same** tree as the room, so conjunct 3 always passes today.
38. `joined_room_context.py:337-351` + `:410` — the member-name set fetch (room-scoped, not tree-scoped).

**HTTP / SSE / delivery / GC (owner-as-tree-anchor)**
39. `daemon/routers/rooms.py:18-22` — route contract "the room's own scope anchor is `chatrooms.tree_root_id`".
40. `routers/rooms.py:253-274` + `:282` — `GET /api/instances/{id}/rooms` resolves the instance's tree root and lists by it.
41. `routers/rooms.py:442` — the nest-wide list row includes `tree_root_id`.
42. `routers/rooms.py:518-524` — the operator read scope anchor is the room's **owner instance** ("the room's own scope anchor (the owner)").
43. `daemon/routers/messages.py:1040-1053` — the SSE room channel resolves to the room's **owner instance**'s event stream.
44. `daemon/services/room_delivery.py:503`, `:737`, `:909`, `:1439` — the room's **owner** is the `parent_iid` that receives terminal-outcome task proposals.
45. `daemon/services/room_gc.py:488-497` — GC liveness = members ∪ owner ∪ owner-ancestry (tree-shaped, owner-anchored).
46. `daemon/tools/instance.py:3141-3191` — the spawn path resolves the **caller's** tree root as the child's future tree root and validates the join against it.
47. `daemon/tools/instance.py:3212-3218` — the refusal text "rooms are scoped to their creating instance's tree".
48. `daemon/repositories/room/__init__.py:34,36,88,93` — re-exports of `ROOM_MAX_ACTIVE_ROOMS_PER_TREE` / `RoomJoinCrossTreeError` (public vocabulary).

---

## 9. ARI-ONLY MEMBERSHIP — what marks an instance as `ari`

**The instance row carries the agent id** — `daemon/repositories/instance/models.py:53`:
```python
class Instance(SQLModel, table=True):
    __tablename__ = "instances"
    instance_id: str = Field(primary_key=True)
    project_id: str | None = …
    agent_id: str = Field(index=True)      # ← :53
    agent_dir: str = Field(index=True)     # ← :54
    agent_name: str | None = Field(default=None, index=True)   # ← :55
    parent_id: str | None = Field(default=None, index=True)    # ← :61
    status: str = Field(default=InstanceStatus.IDLE.value, index=True)  # ← :62
    instance_metadata: dict[str, Any] = Field(default_factory=dict, sa_column=Column("metadata", JSONBType))  # ← :64-67
    last_activity_at: datetime | None = Field(default=None)   # ← :72
```

**The agent definition** — `agents/ari/meta.json:2` `"id": "ari"`, `:3` `"name": "Ari"`, `:52` `"room"` in `tools.allow` (the room category is already granted to ari).

**The existing ari-only gate is an ARGUMENT check, not a DB read** — `daemon/services/joined_room_context.py:199-202`:
```python
if not resolve_auto_join_enabled():
    return None
if agent_id not in ARI_ROOM_JOIN_AGENT_IDS:
    return None
```
The `agent_id` is the **spawn-time argument**, threaded through `auto_join_best_effort` (`:164-188`, normalises `str(agent_id or "")` at `:177`) from exactly **5 call sites**:
1. `daemon/manager.py:12304-12306` — the `spawn_instance` wrapper; `agent_id=effective_agent_id` (`:12280`).
2. `daemon/routers/mappings.py:127-129` — `agent_id=resolved_agent_id`.
3. `daemon/sources/adapters/slack/thread_manager.py:232-234` — `agent_id=agent_id`.
4. `daemon/tools/instance.py:3935-3937` — the spawn tool; `agent_id=agent_id`.
5. `daemon/tools/instance.py:4364-4366` — the councilor spawn; `agent_id=resolved_agent_id`.

**DB-grounded reads available for a real ari-only gate**
- `Instance.agent_id` column, indexed — `daemon/repositories/instance/models.py:53`.
- `SQLModelInstanceRepository.get_by_agent_id(agent_id)` — `daemon/repositories/instance/repository.py:775-785` (`stmt = select(Instance).where(Instance.agent_id == agent_id)`).
- Batch resolver `get_agent_ids_for(instance_ids)` — `daemon/repositories/instance/repository.py:1337-1359`.
- The denormalized roster copy `chatroom_members.agent_id` — `models.py:331-335`, written at `membership.py:361` (`agent_id=agent_id`) and `repository.py:551`.
- The auto-join already stamps its outcome into the instance metadata JSONB: `instance_repo.set_metadata(instance_id, "ari_room_auto_join", {"status": "skipped", "reason": reason}, …)` — `joined_room_context.py:585-587`.

**Liveness inputs for the "prune stale ari members" requirement** — `InstanceStatus` enum `models.py:20-31` (`idle, running, waiting, paused, completed, error, terminated, queued, waiting_children, failed`); the room-domain partition `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` / `NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` (`models.py:161-177`, `waiting` counts alive); `get_instance_records` returns `{status, parent_id}` (`repository.py:1620-1645`); the existing reclaim helper `_reclaim_dead_members` (`joined_room_context.py:517-573`) reclaims only members whose instance row is **missing or terminal-status** (`:531-556`), excludes `role == "owner"` (`:534`), and calls `leave_room` (`:563`) — membership removal only, never instance deletion. Note `leave_room` **refuses the owner row** (`membership.py:504-508`), and `Instance.last_activity_at` (`models.py:72`) is *not* a liveness truth in this codebase (an enqueue/nudge restamps it).

---

# CHANGE SURFACE FOR A NEST-WIDE SINGLETON ROOM

**A. The ari-room machinery itself (must flip from per-tree to nest-wide)**
1. `daemon/services/joined_room_context.py:210-230` — stop resolving the tree root as the scope key; the tree root becomes irrelevant to *which* room, only to *who* joins.
2. `joined_room_context.py:237` — lock key `f"ari-materialize:{tree_root}"` → a nest-wide key (e.g. `ari-materialize:nest`).
3. `joined_room_context.py:240-242` — `get_system_room(tree_root, …)` call → nest-wide lookup.
4. `joined_room_context.py:253-255` — `find_system_room_any_owner(tree_root, …)` probe → nest-wide.
5. `joined_room_context.py:262-273` — the "foreign-owned" ignore branch (tree-scoped by construction) → re-define for nest scope.
6. `joined_room_context.py:276-283` — `create_room(tree_root_id=tree_root, owner_instance_id=tree_root, …)` → decide the nest-wide `tree_root_id`/`owner_instance_id` sentinel values (both are `NOT NULL`, `models.py:217-231`, `20261115_080000…sql:87-88`).
7. `joined_room_context.py:374-409` — the "Ari ROOT self-join" branch (`instance_id == tree_root`) no longer identifies the owner → re-key on the nest-wide owner.
8. `joined_room_context.py:429` — `validate_room_join(joiner_tree_root=tree_root)` → **conjunct 3 will now FAIL** for every non-owner-tree ari instance. This is the single most load-bearing edit.
9. `joined_room_context.py:517-573` — `_reclaim_dead_members` (the existing prune shape) → extend to the 7-day staleness rule; note it excludes `role=="owner"` (`:534`).

**B. The admission predicate (the actual scope enforcement)**
10. `daemon/repositories/room/membership.py:236-314` — `validate_room_join`, conjunct 3 at `:275-281` (`RoomJoinCrossTreeError`) → must admit a joiner whose tree root ≠ the room's.
11. `membership.py:163-166` — `RoomJoinCrossTreeError` docstring/semantics.
12. `membership.py:296-311` — conjunct 5 counts ACTIVE sibling rooms **by `tree_root_id`** → for a nest-wide room this count is nest-wide.
13. `membership.py:127` / `membership.py:41-46` — `ROOM_MAX_ACTIVE_ROOMS_PER_TREE = 8` semantics; also `membership.py:290` `ROOM_MAX_MEMBERS = 16` — a nest-wide room with every ari instance joining will hit the **member cap** long before the room cap (16 members).
14. `daemon/tools/instance.py:3141-3191` + `:3201-3229` — the spawn-time join path + the "cross-tree join" refusal text.

**C. The system-room resolution reads (the two tree-scoped SELECTs)**
15. `daemon/repositories/room/repository.py:704-719` — `get_system_room`: drop/replace the `tree_root_id` conjunct (`:709`) and the `owner_instance_id == tree_root_id` conjunct (`:713`); keep the `system_kind` marker; keep a deterministic tie-break (`:714`).
16. `repository.py:721-735` — `find_system_room_any_owner`: drop the `tree_root_id` conjunct (`:726`).

**D. The write + budget paths**
17. `repository.py:493-597` — `create_room`: `tree_root_id`/`owner_instance_id` write (`:537-538`) and the per-tree active-room cap (`:574-588`) → a nest-wide room must not consume a *tree's* budget, and the per-tree count is now meaningless for it.
18. `service.py:190-223` — `create_room` facade + `room_created` broadcast (`:219`).

**E. The read/list surfaces (tree-shaped scoping)**
19. `repository.py:1385-1424` (`list_rooms_for_tree`, filter `:1409`) + `service.py:557-563` + `routers/rooms.py:253-282` — the tree-scoped room list must now also surface the nest-wide room (or the room is invisible to every tree's modal).
20. `repository.py:1558-1618` (`list_readable_rooms_for_caller`) + `service.py:575-587` — the caller-scoped list; a cross-tree member becomes readable (membership ∪ ancestry, `:1601-1605`) — likely already correct once the membership row exists.
21. `repository.py:842-863` (`_owner_ancestry_chain`) + `repository.py:865-911` (`_require_room_access`) — the owner-ancestry leg: with a nest-wide owner, ancestry no longer equals tree.
22. `routers/rooms.py:518-524` — the operator read scope anchor (owner instance).
23. `routers/messages.py:1040-1053` — the SSE room channel rides the **owner's** event stream → a nest-wide room's live stream would ride one tree root only.
24. `daemon/services/room_delivery.py:503, 737, 909, 1439` — terminal-outcome task proposals are addressed to the room's **owner** (one tree root), not to each member's tree.

**F. Lifecycle / GC**
25. `daemon/services/room_gc.py:330-464` — P-idle (72h) and P-close (14d) sweeps would **purge the nest-wide singleton**; `room_payload` (`repository.py:367-379`) does not even carry `system_kind`, so the sweeper cannot exempt it today.
26. `repository.py:1212-1307` — purge deletes the room; a system room should be exempt or re-materializable (`joined_room_context.py:250-303` already re-materializes).

**G. Identity + membership metadata**
27. `daemon/services/joined_room_context.py:131-133` — `ARI_ROOM_NAME` / `SYSTEM_ROOM_KIND_ARI` / `ARI_ROOM_JOIN_AGENT_IDS` (the ari-only gate set).
28. `joined_room_context.py:199-202` — the ari-only gate (spawn-time argument, not a DB read) → ground it on `Instance.agent_id` (`daemon/repositories/instance/models.py:53`, `repository.py:775-785`) if a DB-truth gate is wanted.
29. `daemon/repositories/room/models.py:331-335` + `membership.py:361` — `chatroom_members.agent_id` (denormalized) — available for a roster-scoped ari-only assertion.
30. `daemon/tools/room.py:549-554` — the reserved-name guard (`"ari-room"`), still correct.
31. `daemon/repositories/room/repository.py:149-150` — `uuid4()` minting; no well-known id/alias exists ⇒ a nest-wide room would still be found by `(system_kind, name)`.

**H. Schema / migration / pins (if a scope column changes)**
32. `daemon/repositories/room/models.py:217-231` — `tree_root_id` / `owner_instance_id` are `NOT NULL` with no nest sentinel.
33. `daemon/migrations/versions/20261115_080000_create_chatroom_tables.sql:84-104` (base) and `daemon/migrations/versions/20261203_000000_add_room_tags_and_chatroom_system_kind.sql:9,13` (the `system_kind` column) — a new scope discriminator (e.g. `scope = 'tree' | 'nest'`) needs a new file + a PG mirror at `daemon/manager.py:9570-9573` style.
34. `tests/unit/repositories/test_room_migration_runner_execution.py:87-108` — `PINNED_COLUMNS` (exact-ordered) + the rollback assertion at `:436-452`.
35. `tests/helpers/migration_execution.py:38-39` — the migration filename constant.

**I. Test surface that pins per-tree behaviour**
36. `tests/unit/tools/test_instance_auto_join.py` — the whole ari-room pack (per-tree `"root-1"` assumptions at `:151, :258-259, :293-294, :318-321, :384-385, :515-521, :612-613, :675-676, :783-791`).
37. `tests/unit/repositories/test_room_repository.py:1238-1251` — `get_system_room` / `find_system_room_any_owner` signatures (both take `tree_root_id`).
38. `tests/unit/repositories/test_room_membership.py:862-872` — the auto-join membership test.

**J. Ground-truth correction to carry into the plan**
39. The refusal that a cross-tree caller receives from `room_post` in this worktree is **`not-a-member`** (`tools/room.py:704-711`), not `room-not-found`; `room-not-found` for a cross-tree caller comes from the **read** path (`tools/room.py:993-999`) and the **spawn-join** path refuses with `"cross-tree join"` (`tools/instance.py:3212-3218`). The string `room-not-found: absent or purged` does not exist verbatim; the emitted messages are `"room {id} does not exist (absent or purged)"` and `"room {id} is not available to you (not a member, or it was purged)"`. **Design consequence: the tree scope is enforced at JOIN admission only — the post/read/write paths are already membership-scoped and need no change.**
