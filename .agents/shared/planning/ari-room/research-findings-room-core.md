# Room Core — Change-Surface Map (ari-room-working-tags)

Worktree: `/home/nea/ensemble-src-wt-ari-room-working-tags`
Branch: `feature/ari-room-working-tags`
Base: `origin/latest` = `855d94cf75c7e21b8a8fac23e66e4d27f03ba09d`
Read-only survey. All line refs are at HEAD of this worktree. No source edited.

---

## 1. VERIFIED ANCHORS TABLE

| # | Claim (caller fact base) | Actual file:line | Verdict |
|---|---|---|---|
| 1 | `ROOM_TOOLS` ~:134 | `daemon/tools/room.py:134-140` | CORRECT — tuple of 5: room_create/post/read/task_decision/close |
| 2 | `ROOM_CATEGORY_KEY` ~:127 | `daemon/tools/room.py:129` (`ROOM_CATEGORY_KEY = "room"`) | CORRECT (comment header 127-128, value 129) |
| 3 | `RoomPostInput` ~:381-417; tagged=INTERRUPT, addressed_to=ROUTE | `daemon/tools/room.py:381-417` | CORRECT verbatim |
| 4 | `RoomReadInput` ~:419-442 (room_id, after_seq, limit) | `daemon/tools/room.py:419-442` | CORRECT |
| 5 | room_post handler order ~:610-828 | `daemon/tools/room.py:610-827` | MOSTLY CORRECT. Order confirmed: gate (:619) → room-exists (:650) → ACTIVE membership (:662-669) → per-turn budget peek (:693-713) → list_members (:714) → resolve_room_targets tag/addressed (:721-726) → append_message (:734-742) → charge (:763-764) → route_post (:774-776) → JSON (:810). "~:828" is the except boundary (:825-827). |
| 6 | `route_post` call ~:774 | `daemon/tools/room.py:774` | CORRECT |
| 7 | where tagged targets persist ~:745 | `daemon/tools/room.py:739-740` (inside `append_message(... tagged_members=[m["member_name"] for m in resolved_tags], addressed_members=[...])`) | WRONG line (~745 is inside the JSON return, not the persist). Persist is the `append_message` kwargs at :739-740; the accepted names also re-emitted in JSON at :815-816. |
| 8 | room_read handler ~:831-949 | `daemon/tools/room.py:831-952` | CORRECT (ends :952; JSON body :927-949) |
| 9 | joined-room system-message "Working rules" block ~:120-135 in room.py | `daemon/tools/room.py:110-125` is only `CATEGORY_DOC` (category help prose). The ACTUAL system-message guidelines are `ROOM_GUIDELINES_TEXT` at `daemon/services/joined_room_context.py:116-126`, rendered by `_render_joined_room_block` (:220-289). | WRONG FILE. Working-rules text needing tag vocabulary lives in `joined_room_context.py`, not `room.py`. |
| 10 | `_room_readable` ~:379-389 | `daemon/repositories/room/repository.py:379-388` | CORRECT |
| 11 | EXACTLY two callers of `_room_readable` (~:796, ~:1491) | `repository.py:796` (`_require_room_access`) and `repository.py:1491` (`list_readable_rooms_for_caller`) | CORRECT — exactly two callers |
| 12 | `member_payload` ~:394-407 | `daemon/repositories/room/repository.py:391-402` | CORRECT (starts 391, ends 402) |
| 13 | `create_room` owner seed ~:469-560 | `daemon/repositories/room/repository.py:469-571` | CORRECT (owner row built :521-531, inserted :564; cap check :548-562) |
| 14 | append_message + tagged/addressed persisted | `repository.py:898-991`; INSERT stmt `_APPEND_MESSAGE_STMT` binds `tagged_members`/`addressed_members` as JSONBType (:350-351, :957-958) | CORRECT |
| 15 | `RoomClosedError` ~:943-947 | Class def `repository.py:170-172`; raise site inside append `:944-948` | PARTIAL: "943-947" is the raise inside append_message, NOT the class. Class is :170-172. |
| 16 | `close` ~:606-660 | `repository.py:606-668` (`close_room`) | CORRECT (ends 668) |
| 17 | `resolve_room_targets` ~:155-195; exact case-sensitive member_name + UUID fallback, no tag vocabulary | `daemon/services/room_delivery.py:155-195` | CORRECT. Exact `by_name.get(name)` (:182), UUID fallback via `_is_uuid_like` (:183), no tag vocabulary. |
| 18 | `route_post` ~:213 | `daemon/services/room_delivery.py:213-361` | CORRECT |
| 19 | TAGGED interrupt-vs-queue, ADDRESSED digest_only (6 sites), terminal-addressee task_proposal | TAGGED lane `_tagged_lane` :418-521; ADDRESSED lane `_addressed_lane` :820-937; terminal addressee mints task_proposal via `_mint_proposal` :941-... call site :844-851 | CORRECTION: `return "digest_only"` appears exactly **5** return sites (`:840, :926, :931, :935, :937`) plus 1 doc mention (`:27`). Not "6 sites"; 5 return sites understate/overstate depending on counting. |
| 20 | cursor/lane-first redelivery ~:363 | `daemon/services/room_delivery.py:363-414` (`redeliver_tag_for_member`) | CORRECT |
| 21 | spawn join path: instance.py:3593 join_room param | `daemon/tools/instance.py:3371-3384` (schema field), `:3593` is the `async def spawn_instance` line. join_room field is :3371. | PARTIAL — :3593 is the function def; the join_room param declaration is :3371-3384. |
| 22 | `_prepare_room_join` ~:3141-3193 | `daemon/tools/instance.py:3141-3191` | CORRECT |
| 23 | `validate_room_join` in membership.py ~:230+, 5 conjuncts (<16 active members, <8 active rooms/tree, same tree_root) | `daemon/repositories/room/membership.py:236-314`; caps `:126` (`ROOM_MAX_MEMBERS=16`), `:127` (`ROOM_MAX_ACTIVE_ROOMS_PER_TREE=8`) | CORRECT |
| 24 | INSERT in spawn txn instance_lifecycle.py ~:5927-5951 | `daemon/services/instance_lifecycle.py:5930-5941` (join_room_in_session inside txn), instance INSERT :5950-5964 | CORRECT |
| 25 | IntegrityError→MemberNameCollisionError→rollback | `instance_lifecycle.py:5992-6015` (fingerprint-gated re-type, then `raise`), class `repository.py:191`, `raise_typed_member_integrity` `repository.py:249-266` | CORRECT |
| 26 | failure ABORTS spawn (instance.py ~:4011-4026) | `daemon/tools/instance.py:4011-4026` (MemberNameCollisionError → collision text; RoomJoinError → refusal text) | CORRECT — but note: admission failures (`RoomJoinError`) occur BEFORE any write (nothing to roll back); commit-time `MemberNameCollisionError` rolls the WHOLE spawn back. |
| 27 | warn-and-continue / non-fatal join pattern exists anywhere? | Grep for `auto_join|warn_and_continue|join failed|best.effort join` in daemon/ → only unrelated detached-join log lines (api.py:5132,5162,5198; metrics_census.py:522). **No non-fatal / warn-and-continue room-join path exists.** | ABSENT (confirmed) |
| 28 | room.py create ~:508-606, name regex ~:185, NO reserved names, NO system/seeded room | tool `room_create` `room.py:509-606`; regex `ROOM_NAME_PATTERN` `:185`; repo create `:469-571` | CORRECT. No reserved-name logic anywhere; no seeded/system room. `chatrooms` has NO UNIQUE on `name` (only PK `room_id`) → room names need not be unique. |
| 29 | room_gc.py ~:89-98 closed 14-day purge, P-idle 72h, 6h sweep | `daemon/services/room_gc.py:89-97` (`CLOSE_AGE_DAYS=14`, `IDLE_AGE_HOURS=72`, `INTERVAL_HOURS=6.0`); decision logic :359-422; purge :424-455 | CORRECT |
| 30 | Chatroom DDL — chatroom_members 9 cols; room_messages | `daemon/migrations/versions/20261115_080000_create_chatroom_tables.sql:106-118` (members: room_id, instance_id, member_name, agent_id, role, joined_at, last_read_seq, last_delivered_seq, state = 9 cols); room_messages :123-135 (id, room_id, seq, author_instance_id, author_name, text, tagged_members JSON, addressed_members JSON, kind, created_at); later ADD-COLUMN migrations: source_message_id/trigger/member (`20261115_120000`), resolution_warnings JSON (`20261116_083000`) | CORRECT (members=9 cols; messages grows to 13 cols incl. 2 JSON tags/addr + resolution_warnings JSON) |
| 31 | roster build: list_members ~:685-704 LIVE SELECT | `repository.py:685-704`; service `service.py:442-450`; `_member_dict` `room.py:337-344` (member_name, role, state, agent_id); `_member_dict` used only in room_read `:945` | CORRECT |
| 32 | event-loop discipline: async tool → to_thread → sync repo; per-room asyncio.Lock service.py ~:155 | `daemon/repositories/room/service.py:155-181` (`get_room_lock`); every service method wraps `asyncio.to_thread` (e.g. append :279-294, list_members :442-450) | CORRECT |
| 33 | Instance row: agent_tag triad ~:56-59; instance_metadata JSONB no validator ~:64-67; update rejects instance_metadata ~:1849; set_metadata ~:3077; set_metadata_many ~:3189 | `daemon/repositories/instance/models.py:56-60` (agent_tag), `:64-67` (instance_metadata JSONBType, no validator); `repository.py:1849-1891` (`update` rejects instance_metadata at :1887-1891); `:3077-3120` (`set_metadata`); `:3189-3287` (`set_metadata_many`) | CORRECT |

### Caller fact base — explicit corrections
1. **"Working rules block in room.py ~:120-135"** — wrong file. System-message guidelines = `daemon/services/joined_room_context.py:116-126` (`ROOM_GUIDELINES_TEXT`), rendered `:220-289`. `room.py:110-125` is only `CATEGORY_DOC` (tool-help prose).
2. **"tagged targets persist ~:745"** — the persistence is the `append_message(...)` kwargs at `room.py:739-740`; :745 is inside the return JSON.
3. **"ADDRESSED digest_only (6 sites)"** — there are exactly **5** `return "digest_only"` sites (`:840, :926, :931, :935, :937`); the 6th occurrence is a docstring mention (`:27`).
4. **"spawn join path: instance.py:3593 (join_room param)"** — :3593 is the `spawn_instance` def; the `join_room` param `Field(...)` declaration is `:3371-3384`.
5. **"RoomClosedError ~:943-947"** — :943-947 is the *raise* inside `append_message`; the exception *class* is `repository.py:170-172`.

---

## 2. LANE CHANGE-SURFACE MAP

### Lane (a) — Predefined auto-join room

| Touch point | File:line / symbol | Work |
|---|---|---|
| Auto-join trigger | `daemon/tools/instance.py:3814-3833` (only place `join_room` is honored; default `None` → no join) | Introduce a resolution step: when `join_room` is absent, resolve a designated "default/town-square" room (by invariant name or tree-root-scoped lookup) and set `room_join_spec`. Must remain OFF when no such room is configured. |
| Admission | `daemon/tools/instance.py:3141-3191` (`_prepare_room_join` → `validate_room_join`) | Reuse as-is. Auto-join inherits the same 5-conjunct fail-closed admission. |
| Room lookup by invariant | `daemon/repositories/room/repository.py:469-571` (`create_room`) — no name uniqueness; need a `get_room_by_name(tree_root_id, name)` query | NEW read needed to find the predefined room. `chatrooms` has no UNIQUE(name) (`migrations/...080000...sql:84-95`), so a named lookup must disambiguate by `tree_root_id` and pick deterministically. |
| Non-fatal behavior | Currently NO non-fatal path (see #27). `instance.py:4020-4026` returns a refusal string and the spawn does NOT complete. | To let auto-join NOT brick a spawn the join must be *detached from the critical path*: e.g. resolve/validate the auto-room OPTIONALLY (skip on any `RoomJoinError`) and perform the membership insert post-commit or in a guarded branch — NOT through the current single-transaction `join_room_in_session` (:5930-5941). This is a design change to the one-tx contract; must be called out explicitly. |
| Result line | `daemon/tools/instance.py:3253` (`_room_join_result_line`), readback `:3864-3875` | Only emit the join line when auto-join actually succeeded. |

**Constraint:** the current join is deliberately in the spawn transaction (membership row + JSONB `join_room`/`member_name` commit atomically, `instance_lifecycle.py:5922-5945`). Any "non-fatal auto-join" breaks that atomicity unless done as a separate post-commit guarded step.

### Lane (b) — working_tags storage + tool

Two storage options; both are attach points:

Option B1 — **chatroom_members new column** (per-room working tags):
| Touch point | File:line |
|---|---|
| DDL | NEW migration `daemon/migrations/versions/<ts>_add_member_working_tags.sql` (ADD COLUMN `working_tags JSON`) |
| Model | `daemon/repositories/room/models.py:272-363` (`ChatRoomMember`) — add field |
| Payload | `daemon/repositories/room/repository.py:391-402` (`member_payload`) — add `working_tags` |
| Write | NEW repo method after `join_room`/`advance_*`; service wrapper `service.py` (asyncio.to_thread) under `get_room_lock` (:155) |
| Tool | NEW verb in `daemon/tools/room.py` (register in `ROOM_TOOLS:134-140` + gate `_gate` + membership gate + `_is_authorized`) |

Option B2 — **instance_metadata JSONB** (per-instance global tags, cross-room):
| Touch point | File:line |
|---|---|
| Model (already arbitrary JSONB) | `daemon/repositories/instance/models.py:64-67` |
| Atomic write | `daemon/repositories/instance/repository.py:3077-3120` (`set_metadata`) / `:3189-3287` (`set_metadata_many`) — MUST use these; `update()` rejects `instance_metadata` (`:1887-1891`) |
| Read for roster | requires a batched join instances→members (see Lane e) |
| Tool | NEW verb same as B1 |

**Recommendation note (record only):** B1 is per-room and naturally joins `list_members`; B2 is global but needs an extra batched read. Neither exists today (`grep working_tags` → no matches).

### Lane (c) — Tag addressing in post

| Touch point | File:line / symbol | Work |
|---|---|---|
| Input schema | `daemon/tools/room.py:397-417` (`tagged`, `addressed_to`) | Add `tags` (or similar) field to `RoomPostInput`. |
| Resolve | `daemon/services/room_delivery.py:155-195` (`resolve_room_targets`) — exact member_name + UUID only | Tag vocabulary would be a NEW resolver (or extended resolver) that expands a tag to the set of active members whose working_tags contain it. No tag vocabulary today. |
| Post handler wiring | `daemon/tools/room.py:719-742` (resolve block → append) | Resolve tag→members, union into `tagged_members`/`addressed_members` persisted (:739-740). |
| Persist | `daemon/repositories/room/repository.py:898-991` (`append_message`); stmt `:340-358` | `tagged_members`/`addressed_members` are JSONB lists → **the resolved member NAMES are what persist**; a tag string itself is NOT stored unless a new column/JSON field is added (see Lane d). |
| Routing | `daemon/services/room_delivery.py:282-338` (`route_post` re-resolves `post["tagged_members"]` names) | Because routing re-resolves NAMES from the row, storing the *tag name* instead of resolved names would break delivery. Store resolved member_names (current) OR store tags + resolved names. |

### Lane (d) — Tag channel view in read

| Touch point | File:line / symbol | Work |
|---|---|---|
| Read query | `daemon/repositories/room/repository.py:1006-1035` (`list_messages`) — no tag filter | New filtered query (filter by `working_tags` containing tag, or by a stored message-tag column). |
| Service | `daemon/repositories/room/service.py:465-479` (`read_messages`) | Add optional `tag=` param. |
| Tool | `daemon/tools/room.py:831-952` (`room_read`), shaping :933-943 | Add `tag` filter to `RoomReadInput` (:419-442) and pass through. |
| Storage for a channel view | DDL `migrations/...080000...sql:123-135`; ADD-COLUMNs `20261115_120000` and `20261116_083000` | To support a *tag channel* view you must persist the message's tag(s). Today `tagged_members`/`addressed_members` hold resolved MEMBER NAMES (JSON), no tag identity. Add a `tags JSON` column (new migration) + model field + `append_message` bind. |
| digest_only reality | `room_delivery.py:820-937` | "digest_only" is only an OUTCOME LABEL — the joined-room digest (`joined_room_context.py:358-373`) shows the last-N messages regardless of addressee; there is **no per-member tag-filtered channel** today. A "tag channel view" is net-new.

### Lane (e) — Roster tags

| Touch point | File:line / symbol | Work |
|---|---|---|
| Roster read (LIVE SELECT) | `daemon/repositories/room/repository.py:685-704` (`list_members`) | Attach tags here or via a batched second query. |
| **Batched fetch (no N+1)** | Insert a single `SELECT instance_id, metadata->working_tags FROM instances WHERE instance_id IN (:ids)` keyed by the room's roster instance ids — right after the roster select at :702. (Instance model JSONB at `daemon/repositories/instance/models.py:64-67`.) | One query for all members; join in Python by `instance_id`. |
| Payload | `repository.py:391-402` (`member_payload`) | Add `working_tags` (from the batched map). |
| Public shape | `daemon/tools/room.py:337-344` (`_member_dict`) → currently `member_name, role, state, agent_id`; used at `:945` | Add `working_tags`. |
| System-message roster | `daemon/services/joined_room_context.py:190-205` (roster_line built from `member_name`+`role`) | Optionally render tags in the roster line (respect `ROOM_ROSTER_MAX_CHARS=600`, `:81`). |
| ALL callers of roster/member_payload | `list_members` callers: `room.py:714` (room_post), `room.py:900` (room_read), `room_delivery.py:278` (route_post), `room_delivery.py:1453` (`_resolve_tagged_target_identities`), `joined_room_context.py:332` (digest). `member_payload` callers: `repository.py:538` (create_room seed), `:683` (get_member), `:702` (list_members), `:731` (list_member_rooms), `:861` (join_room); `membership.py:509`. | Adding a key to `member_payload` is additive/back-compatible for all dict consumers, but each consumer that re-emits dicts (`_member_dict`, delivery outcomes) decides whether to surface it. |

---

## 3. DESIGN-RELEVANT CONSTRAINTS

1. **Read predicate is single-sourced.** `_room_readable` (`repository.py:379-388`) has EXACTLY two callers: `_require_room_access` (:796) — used by every read/write gate — and `list_readable_rooms_for_caller` (:1491). Any new tag-filtered read MUST route through `_require_room_access` (`:759-805`) to keep the active-member ∪ owner-ancestry fail-closed posture. Do not re-implement.

2. **16-member cap / 8-room-per-tree cap.** `membership.py:126-127`; enforced at `validate_room_join` (:290-295, :305-311) and `create_room` (:556-562). A predefined auto-join room counts against `<8 active rooms/tree` and each auto-joined child counts against `<16 active members`. A shared "town-square" room will sit near the 16-cap as team grows.

3. **Spawn abort on join failure.** Admission `RoomJoinError` (`membership.py:137-...`) is raised BEFORE any instance row; commit-time `MemberNameCollisionError` (`repository.py:191`) rolls back the WHOLE spawn (`instance_lifecycle.py:5992-6015`). Tool surfaces these at `instance.py:4011-4026`. **No warn-and-continue path exists** — making auto-join non-fatal requires moving it off the spawn critical path (see Lane a).

4. **GC treats every room uniformly.** `room_gc.py`: P-close 14d (:90), P-idle 72h + no living participant (:94, :375-422), cursor guard for undelivered tagged rows (:394-411), 6h interval (:97). A "system room" would be PURGED like any other unless protected (age/liveness/`undelivered-tagged` guard). A reserved room needs an explicit GC exemption or its `last_post_at` will never keep it alive in an idle tree.

5. **Close is forward-only and owner-only.** `repository.py:606-668`; a system room closed by its owner is purged 14 days later — irreversible (R2 whole-row delete, no tombstone). Reopening is impossible.

6. **Schema mini-summary.** `chatroom_members` = 9 cols (`migrations/...080000...sql:106-118`). `room_messages` starts 10 cols (`:123-135`) + `source_message_id`,`trigger`,`member` (`20261115_120000`) + `resolution_warnings JSON` (`20261116_083000`) = 13. Tags/address persist as **JSON arrays of member NAMES** (`tagged_members`, `addressed_members`); no tag-identity column exists. Adding message tags ⇒ new `tags JSON` column + model field (`models.py:369-...`) + `append_message` bind (`repository.py:340-358`).

7. **Event-loop discipline is the template.** async tool → `asyncio.to_thread` → sync repo; writes under the per-room `asyncio.Lock` (`service.py:155-181`, used in `append_message` :279-281, `join_room` :332-334). Any new working_tags write and any tag-filtered read must follow: async surface method → `to_thread(repo_method)`; writes take `get_room_lock`.

8. **instance_metadata write path.** Never via `update()` (rejected, `repository.py:1887-1891`). Use `set_metadata(instance_id, key, value, session=None)` (`:3077-3120`) or `set_metadata_many(instance_id, updates)` (`:3189-3287`) — atomic `jsonb_set`/`json_set`. Signature: `set_metadata(self, instance_id: str, key: str, value: Any, session: "Session | None" = None) -> Instance | None`; `set_metadata_many(self, instance_id: str, updates: dict[str, Any]) -> Instance | None` (raises ValueError on empty).

9. **Room name is not unique.** No UNIQUE on `chatrooms.name`; a predefined room must be located by a stable id (e.g. a known `room_id`) or a `(tree_root_id, name)` lookup with deterministic tie-break.

---

## 4. OPEN QUESTIONS / RISKS

1. **Auto-join atomicity vs non-fatal requirement.** The one-tx contract (`instance_lifecycle.py:5922-5945`) means membership + instance commit together. Making auto-join "non-fatal" implies either (a) pre-resolve+validate and skip on failure BEFORE entering the txn, or (b) post-commit guarded join. (a) is cheaper but still aborts if the predefined room is at member-cap; (b) leaves a spawned instance that is not a member. Decision needed on desired failure semantics.
2. **tag → member expansion vs delivery re-resolution.** `route_post` re-resolves `post["tagged_members"]` (names) at `room_delivery.py:282-288`. If tags are stored as tag strings rather than resolved names, delivery breaks. If resolved names are stored, the "tag channel" cannot be reconstructed later without also storing tags. Likely need BOTH a `tags` column and resolved-name `tagged_members`.
3. **digest_only is not a channel.** No per-member filtered digest exists; the joined-room digest (`joined_room_context.py:358-373`) is the last-N globally. A tag channel view is a new surface, not a tweak.
4. **Roster tags N+1 risk.** `list_members` returns row-by-row `member_payload`; tags living on the instance row require a batched instance join (single `IN (:ids)`), otherwise the 16-member roster becomes 16 lookups × every turn (digest runs every turn, `joined_room_context.py:292-424`).
5. **GC will eat a system room.** No exemption exists; P-idle (72h, no living participant) will purge an idle reserved room. Needs explicit protection.
6. **16-member cap.** A single predefined room shared by the whole tree caps at 16 active members (`membership.py:126`); owner-row counts. Behavior when full must be defined (currently hard refusal).
7. **9-col member table.** Adding working_tags per-room changes the DDL parity pin (`tests/unit/repositories/test_room_models_and_migration.py`, referenced at `migrations/...080000...sql:46-49`); both the .sql and the SQLModel must move in lockstep on both drivers (PG via `create_all`, SQLite via migration).
8. **close/GC irreversibility.** A closed reserved room is gone 14 days later with no reopen (`repository.py:606-668`, `room_gc.py:89-90`).
