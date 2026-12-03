# Architecture Recommendation — Ari Room + Working Tags (deliverable C)

**Status:** COMPLETE — advisory to the implementer lane. Stage only; no promote performed or recommended.
**Date:** 2026-12-03
**Worktree:** `/home/nea/ensemble-src-wt-ari-room-working-tags` — branch `feature/ari-room-working-tags`, base `origin/latest` = `855d94cf75c7e21b8a8fac23e66e4d27f03ba09d`
**Inputs:** `decisions.md` (FROZEN v1, authority), `plan-overview.md`, `phase1/2/3-plan.md`, the three research reports, and the code at this HEAD.
**Method:** competitive fan-out, one skill per worker, three dimensions in parallel — `structural-design` (D-AR-1 mechanism), `data-flow-design` (D-AR-2 storage + D-AR-3/4/5 flows + seams i–iii), `resilience-design` (lane-a failure containment, D-AR-6, D-AR-7, seams iv–v). Every finding below was re-verified at this worktree; two worker claims I re-verified by hand are marked **[re-verified]**.
**Authority note:** this document amends **by superseding** — the implementer must edit `decisions.md` first (its own rule: "a defect in this text is fixed by superseding the section here, never by quiet drift downstream") and then propagate. Amendment ids use the `ARC-` prefix to avoid collision with the existing `AMD-AR-*` set.

---

## 0. Verdict summary

| Decision | Verdict | Why (one line) |
|---|---|---|
| **D-AR-1** predefined-room mechanism | **AMEND** (mechanism endorsed, 8 clauses changed) | Name + lazy materialization + root owner survives; but as written it joins *every* agent (not every *Ari*), inherits a **lifetime** 16-cap, can adopt a user room, and two failure paths can refuse a healthy spawn. |
| **D-AR-2** tags storage + tool | **ENDORSE** + 2 contract corrections | Metadata JSONB is right; `room_id` is an authorization witness, not a scope; the audit act must fail closed on a no-op write. |
| **D-AR-3** addressing grammar | **ENDORSE** + 1 clarification | Total `tag:` prefix dispatch is correct; the unresolved-token persistence rule is unstated and the warning `name` must carry the full token. |
| **D-AR-4** channel-view persistence | **ENDORSE** + exact SQL | One nullable column is right; the PG predicate as written is **broken** (LIKE, not `@>`) and the cast form does not compile on SQLite — the dialect branch is mandatory. |
| **D-AR-5** roster tag carriage | **AMEND** (render rule only) | Batched fetch is right; rendering 8×32-char tags per member cannot coexist with a 600-char roster (worst case 5,054). |
| **D-AR-6** kill-switch | **ENDORSE** + 1 rule | Env-only is the correct call; define the resolver ONCE — the neighbouring precedent has inverse default semantics. |
| **D-AR-7** migration/upgrade | **AMEND (blocking)** | The specified DOWN is inert and contradicts its own rollback test; a passive rollback under `rollback_safe=1` is a false disclosure. |
| **D-AR-8** testing strategy | **ENDORSE** + 8 added assertions | The 3 NEW + 11 EXTEND set stands; the amendments add cases that must be in it before code lands. |

**Blocking before any source edit:** ARC-1 (agent-id gate), ARC-4 (inner `except Exception`), ARC-14 (live DOWN), ARC-11 (dialect branch), ARC-2 (owner conjunct). Each is a one-to-three-line change with a test; none requires a new schema change.

---

## 1. D-AR-1 — competitive comparison (predefined-room mechanism)

Four credible mechanisms. The question is not "how do we find a room" but "how does the invariant *exactly one machinery room per tree* hold, and what happens when it does not".

| Axis | **A) FROZEN** — reserved name + lazy materialize per `tree_root_id`, owner = tree root, post-commit guarded join | **B)** `is_system`/`predefined_kind` flag (or `predefined_rooms` table) | **C)** Settings / shared-KV pointer (tree → `room_id`) | **D)** Deterministic `room_id` = f(tree_root) (PK uniqueness by construction) |
|---|---|---|---|---|
| **Complexity** | Low — 1 new read + ~50 lines in the spawn block + 1 refusal token; zero DDL | High — migration + model + PG mirror + exact-ordered `PINNED_COLUMNS ==` pin + partial unique index (dialect-split) | Low LOC but a second source of truth + GC interlock | Lowest — `create_room` already accepts `room_id` (`repository.py:477`, `service.py:195-206`); T2.2 collapses to a PK get |
| **Scalability** | O(1) indexed (`idx_chatrooms_tree_root_id`) but 2 reads/spawn and a **name-keyed** singleton (no `UNIQUE(name)`) | Best — 1 indexed read, uniqueness by construction | 2 reads; drift-prone | Best — 1 PK get; the PK is the serialization point across racers *and* processes |
| **Maintainability** | Good mechanics, weak semantics: the invariant is a Python constant + a tool-body refusal; any future route/script can mint a second room | Best — declarative invariant | Worst — pointer/row drift, no referential integrity, GC must maintain a pointer | Good, but the id↔tree derivation is implicit and undocumented by the schema |
| **Risk** | Hijack of a pre-existing same-named room; duplicate rows under concurrency; tie-break splits the *population*, not just future lookups; 1 of 8 tree slots consumed | Lowest correctness risk; changes `create_room`'s failure mode (new typed mapping for the partial index) | Stale pointer → purged room → typed refusal → **silent permanent** degradation; KV is ari-writable | PK collision must be mapped explicitly; **id reuse across purge cycles converts the frozen `room-not-found` contract into a silent alias** (breaks R2/R2.9) |
| **Cost** | 2 tasks, 2 test files, no migration, no pin fan-out | Highest — 3-artefact lockstep + ~6 test files | Low LOC, high test surface | Lowest — deletes T2.2's test surface, adds 1 branch |
| **Recommendation** | **KEEP + amend (ARC-1…ARC-8)** | Reject — cost for zero behavioural gain over an amended A | Reject — drift + ari-writable pointer | Reject as the frozen replacement (breaks the purged-room contract); record as the fallback **only** if multi-process-per-DB is ever a real topology |

**Why A survives.** Rooms are structurally tree-scoped: `validate_room_join` conjunct 3 (`membership.py:276-284`) refuses `joiner_tree_root != room.tree_root_id`, and `None` fails closed. A cross-project room is therefore impossible without re-opening a pinned predicate, so **per-`tree_root` is the only correct reading of "ONE room"**. Within a tree, a name key + a root-owner conjunct *is* a unique key in practice, because the machinery is the only creator (`create_room` has exactly one production caller, `room.py:564`; the operator router is GET-only) and the owner conjunct excludes every room the machinery did not create. B and D buy a DB-level invariant at the price of a schema change this lane must not spend (D-AR-7 caps it at one, and that one is already allocated to `room_messages.tags`). C is wrong-grained *and* mutable by the agent it constrains.

**What the plan got wrong** (each with its own amendment, §4): the join is **not** scoped to Ari; the 16-cap is a **lifetime** cap because nothing ever produces a `LEFT` row; the lookup can adopt a user room; two error paths can refuse a healthy spawn; naming enters the LLM tier on every spawn.

**Stated residuals (not fixed):** the room is per-**session** (a new root is a new tree is a new empty room); the feature taxes 1 of 8 active-room slots per tree (`membership.py:127`), leaving 7 for user rooms; a purged room re-materializes as a NEW row with an empty log and the old id answers `room-not-found` (that is the design); a failed pre-commit spawn still materializes the (empty, owned) standing room.

---

## 2. D-AR-2 — competitive comparison (tags storage)

| Axis | **A) FROZEN** — `instance_metadata.working_tags` JSONB, zero migration, `room_set_working_tags` | **B)** `chatroom_members.working_tags` column | **C)** `room_member_tags` table | **D)** hybrid / derive / shared-KV |
|---|---|---|---|---|
| **Complexity** | **Low** — reuses `set_metadata(session=)` (`instance/repository.py:3077-3187`) + `write_audit_and_act` (`instance_ops/repository.py:88-152`); roster read +1 batched query, precedented in the same file (`get_instance_records`, `room/repository.py:1512-1529`) | Medium — 3-artefact lockstep + `PINNED_COLUMNS["chatroom_members"]` exact-ordered append | High — new model/migration/repo/FK/cleanup + re-aims the "exactly three CREATE TABLE" pin | Low build, **no fitness** |
| **Scalability** | Adequate by design: resolution is roster-scoped (≤16 ACTIVE), containment in memory; write is one `jsonb_set`, statement-atomic, **no room lock** | Same read cost; N writes for an instance in N rooms | Best for fleet-wide tag queries — a query that does not exist | shared-KV partitions by **tree root** (`context_key`), i.e. one tag set per *tree*, not per instance — unusable |
| **Maintainability** | **Highest** — one obvious key, visible on instance-inspection surfaces, migration-free; costs a new cross-domain write edge (room service → instance + audit) | Worse — two pin surfaces + `member_payload`'s 6 call sites silently become per-room, including the inverse `list_member_rooms` (`:731`) where per-room tags are ambiguous | Worst — most surfaces, most lifecycle invariants | `agent_tag` is a *version* tag (`v0.32.x`) and not agent-writable |
| **Risk** | Lowest DDL risk; remaining risks are semantic (ARC-9) and audit (ARC-10) | Medium-High — forks tag meaning per room, contradicting D-AR-2's own rationale ("tags describe WORK, not a room seat") | High — orphans after purge, GC interaction | Rejected on fitness |
| **Cost** | Smallest | Higher | Highest | ~zero value |
| **Recommendation** | **KEEP** (+ ARC-9, ARC-10) | Reject | Reject | Reject |

**Key point for the reviewer:** storing tags on `chatroom_members` would be *cheaper at read time but wrong at the semantic layer*, and it would spend the lane's one permitted schema change on a convenience rather than on the channel-view column that cannot be derived. The frozen choice is correct.

---

## 3. Seam audit — the five asserted seams

### (i) Delivery integrity — **PASS** (one display-side caveat)
- **`"tag:x"` cannot masquerade as a name or UUID.** `resolve_room_targets` tries exact `member_name` then `_is_uuid_like` only (`room_delivery.py:182-183`); `_is_uuid_like` accepts exactly 32-hex or 8-4-4-4-12 dashed (`:124-152`) — `tag:` fails both. Member names are kebab-sanitized (`membership.py:196-212`, `_KEBAB_RE:134`, max 48) so a colon cannot survive. **Total prefix dispatch holds.**
- **No delivery path consults the `tags` column.** Verified across all consumers: `route_post` (`:282-338`), `redeliver_tag_for_member` (`:363-414`), `_resolve_tagged_target_identities` (`:1439-1470`), `boot_deliver` (`:1273-1400`), `_tagged_lane`/`_addressed_lane`, and the digest (`joined_room_context.py:358-373`, author+text only). `derive_undelivered_tagged` uses `tagged_members` for emptiness only (`room/repository.py:1582-1650`). **Pin it:** `grep -c "\.tags" daemon/services/room_delivery.py` == 0.
- **A mis-persisted token fails closed.** It resolves to `{"kind","name","reason":"unresolvable"}`, is skipped (`:185-196`), and at boot is `filtered` as a non-target (`:1340-1360`). Bounded loss, never mis-route. Caveat: `room_nudge.py:358` renders the first `tagged_members` entry as an agent-facing `@name`, so a mis-persist would *display* `@tag:backend` — cosmetic, but a reason to assert on `tagged_members` rows in tests, not only on warning tokens.
- **Cursors cannot double-deliver or lose.** Advances are per-`(member, seq)` monotonic CAS (`room/repository.py:1081-1102`); the delivered cursor advances only on a completed delivery (`room_delivery.py:490/572/715/731/787/815`). Tag expansion changes *which names are in the row*, never the cursor arithmetic. **[re-verified]** `advance_read_cursor` has exactly one tool caller (`room.py:888`) — the tag-filtered read gate is a single `tag is None` conjunct.
- **Late joiners are not retro-targeted — correct, and the ruling is satisfied read-side.** Expansion is a post-time roster snapshot; delivery re-resolves those names against the current roster (a LEFT member is skipped, today's behaviour). "A working tag reaches every current carrier" is therefore true for *post-time* carriers, and a *later* carrier reaches the history through `room_read(tag=)` — they are an ACTIVE member, so `_require_room_access` passes (`:759-805`). **State this in the contract**: `tags` is intent/channel truth; `tagged_members` is delivery truth; they are not the same set.

### (ii) Read predicate — **PASS**, but the SQL form must be fixed (ARC-11)
- Guard order is verbatim as frozen: `limit <= 0` raises first (`repository.py:1022-1023`), then `_require_room_access` (`:1024`). Note the tool clamps `window<=0` to a default (`room.py:851-853`), so the repo guard is the last line of defence — keep it.
- `_room_readable` has exactly two callers (`:796`, `:1491`) and must not be widened or duplicated. The filter adds a `WHERE`, not a second predicate.
- Containment must be SQL-side (`WHERE`) so `.limit()` pages correctly; a Python post-filter is forbidden.
- Tag-filtered read must not advance `last_read_seq`; the clamp (`room.py:913-926`) is unchanged.
- Unknown tag → empty page; legacy `NULL` never matches (`json_each(NULL)` → 0 rows; PG `NULL @> x` → NULL).
- **The frozen PG predicate is wrong.** **[re-verified by compilation at this HEAD]** `JSONBType` is a `TypeDecorator(impl=JSON)`, so `RoomMessage.tags.contains([tag])` compiles to `tags LIKE '%' || :param::JSONB || '%'` on PG — invalid for a JSONB operand. `cast(RoomMessage.tags, JSONB).contains([tag])` compiles to `CAST(tags AS JSONB) @> :param::JSONB`, **and that form raises at compile time on SQLite** (`SQLiteTypeCompiler has no attribute visit_JSONB`). Therefore the dialect branch is **mandatory** and must be decided before the statement is built — exactly the in-repo precedent `snapshot/repository.py:726-745` (Blocker 1) with its `TestTagFilterPGDriftPin`. See ARC-11.

### (iii) Roster fetch — **PASS**
- One batched `SELECT … WHERE instance_id IN (:ids)` (≤16 rows), same shape as `get_instance_records` (`room/repository.py:1512-1529`); `Instance` is already imported at `:84`, so this is **not** a layering break and there is **no N+1**.
- **Degradation contract (mandatory):** `chatroom_members.instance_id` has **no FK** to `instances` (`20261115_080000:106-118`), so an orphan row is legal. Absent from the map ⇒ `[]` (or the key omitted on non-roster surfaces) — **never an exception, never a None dereference**. Same-session is a consistency nicety, not what guarantees the single query.
- `member_payload`'s optional-param default keeps the **6** existing call sites byte-identical (`membership.py:509`; `repository.py:538/:683/:702/:731/:861`).

### (iv) Roster render budget — **FAIL as specified → ARC-12**
Measured at this HEAD: guidelines 546 chars; `ROOM_ROSTER_MAX_CHARS = 600`; truncation is a blind slice `roster_line[:597] + "..."` (`joined_room_context.py:206-207`).

| Case | chars | vs 600 |
|---|---|---|
| 16 × (48-char name + 8 tags × 32 chars) + owner markers | **5,054** | ~1.9 members render; one member eats the roster |
| 16 × 10-char names + 3 tags × 8 chars (realistic) | 646 | one member clipped |
| 16 × 48-char names, **no tags (today)** | 814 | already over — pre-existing |

One member's tag set can crowd out the roster: this is the B-1 defect class (`room.py:174-186`) reintroduced in a narrower form, and blind slicing can fabricate a plausible-looking truncated name. Amend the **render** rule only; storage stays ≤8.

### (v) Migration lockstep — **PASS on pins, FAIL on the DOWN (ARC-14)**
- Corrected anchor C-6 is right: `test_room_models_and_migration.py`'s executed schema applies only the base + proposal-dedup files (`:81-93`) and its `room_messages` pin ends at `member` (`:170-185`) — an ADD-COLUMN file cannot reach it. The **runner-execution** pins do move: `PINNED_COLUMNS` (`:86-105`, exact-ordered `==` at `:294-297`), fixture chain (`:287-289`), ordered version lists (`:228`, `:233`).
- PG mirror is correct (`ADD COLUMN IF NOT EXISTS tags JSONB`, room precedents `manager.py:9528-9565`, doctrine `:9384-9396`); PG `@>` is valid on JSONB (not on JSON) — which is why ARC-11's cast is required at the read site.
- **The DOWN as specified is inert.** `rollback_migration` strips full-line `--` comments, then splits on `;` (`runner.py:788-795`); a commented DOWN executes nothing but still deletes the ledger row (the `down_sql` non-empty guard at `:765` passes) → the next boot re-applies and silently no-ops on "duplicate column name". The P5 predecessor cited everywhere else uses a **live** DOWN (`20261116_083000…sql:43-45`) and its rollback test passes (`test_room_migration_runner_execution.py:414-427`). A passive DOWN also makes the `ENSEMBLE_ROLLBACK_SAFE=1` disclosure false in effect.

---

## 4. Amendments (exact replacement text)

Each amendment names the frozen cell it supersedes and the downstream tasks it invalidates. Apply in `decisions.md` first.

### ARC-1 — 🔴 **Auto-join is scoped to Ari instances, not to every spawn**
Supersedes D-AR-1's implicit scope ("auto-joined best-effort at spawn") and T2.3's condition.
> **Joiner predicate.** The implicit join runs only when `agent_id ∈ ARI_ROOM_JOIN_AGENT_IDS`, a module constant `frozenset({"ari"})` beside `ARI_ROOM_NAME`. Every other agent spawn is byte-identical to pre-lane (no resolve, no materialize, no join, no stamp, no block). Rationale: (1) the ruling is "auto-joined by every **Ari** instance"; (2) the membership cap is a **lifetime** cap (ARC-3), so joining every spawn would saturate a tree's room inside one fan-out and then silently exclude Ari itself; (3) joining every spawn adds the joined-room block (546-char guidelines + ≤600 roster) to **every** agent's prompt on every turn, fleet-wide.
> Non-Ari teammates are reached by *inviting them into a sub-room*, or by being named/tagged in a room they belong to; they are not members of the Ari Room by default.

*Invalidates:* T2.3 (condition) and T2.20 (add "non-Ari spawn → no room work at all, asserted by query-count zero"). `plan-overview.md:13` ("every agent tree ... auto-joined at spawn") must be reworded to "every Ari instance in every tree".

### ARC-2 — 🔴 **The lookup is owner-scoped (closes the user-room hijack)**
Supersedes D-AR-1's `get_room_by_name` predicate (§2 bullet 2) and T2.2's SQL.
> `WHERE tree_root_id = :tree AND name = :name AND state = 'active' AND owner_instance_id = :tree_root ORDER BY created_at DESC, room_id ASC LIMIT 1`
>
> The owner conjunct is the machinery's **own-room** predicate: a room named `ari-room` whose owner is not the tree root is invisible, so the machinery materializes its own room beside it instead of adopting a user room. Adoption would put auto-joined Ari inside a user-owned room (the user can close it; user posts can `@`-interrupt Ari; Ari consumes that room's 16 slots; lane (c)/(e) would expand tags over a roster the machinery does not own). Residual accepted: a room the **root itself** created under that name is still adopted — benign, the root is the tree's own principal. `owner_instance_id` is always equal to `tree_root_id` at machinery call sites, so it stays an internal predicate, not a parameter.

*Invalidates:* T2.2 (SQL), T2.20/T2.24 (add "foreign-owner same-name row ignored → machinery materializes its own").

### ARC-3 — 🔴 **The 16-member cap is a lifetime cap — reclaim before skipping**
New D-AR-1 step 1b and T2.3 sub-step.
> **Facts.** `ROOM_MAX_MEMBERS = 16` with the owner counting (`membership.py:126, :282-295`); "LEFT rows are free" (`:252-254`) is **unreachable** today — `leave_room` (`membership.py:464`) has **zero production callers** (verified: only tests and re-exports), and nothing outside `daemon/repositories/room/` writes `ChatRoomMember`. Every auto-joined instance therefore keeps an ACTIVE row after termination. With ARC-1 the population is small, but a long-lived tree still saturates.
> **1b.** When the machinery room exists and `validate_room_join` would raise `RoomJoinMemberCapError`, **reclaim then retry once**: list ACTIVE members (`repository.py:685-704`), fetch their instance records (`get_instance_records`, `:1512-1529`), and for each member whose instance row is missing **or** whose status is terminal (`NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS`, `room/models.py:173-177`) call `room_service.leave_room(room_id=…, instance_id=…)` (`service.py:387-405`; owner exempt by construction, `membership.py:505-512`), then re-run `validate_room_join` once. Scoped to the **machinery room only** (resolved by name **and** owner per ARC-2) — never a user room; gated by the same kill switch; failures swallowed.
> Residual: a **revived** instance whose row was reclaimed is no longer a member and gets the honest `not-a-member` refusal from `room_post` (better than a silent permanent cliff). A recovered Tree-with-many-Ari may therefore see `room_leave` events for the first time — `leave_room` gets its first production caller here.

*Invalidates:* T2.3 (new sub-step), T2.20 (new cases: at cap with terminal members → reclaim → join; all-live at cap → skip), T2.25 (owner-exemption reuse).

### ARC-4 — 🔴 **Two guarded blocks, both `except Exception`; `RoomJoinError` must never escape**
Supersedes T2.3 steps 1 and 3.
> **Facts.** One `try:` opens at `instance.py:3720` and covers the whole spawn body; handlers at `:4011` (`MemberNameCollisionError` — which is a `RoomJoinError` subclass, `repository.py:191`), `:4020` (`RoomJoinError` → `_format_room_join_refusal`), `:4027` (`ValueError`), `:4065` (`Exception` → `"ERROR: Failed to spawn instance: …"`). The spawn commits at `:3848`/`:3857`; the success string is assembled at `:3990-4008`. **Any raise between commit and return replaces the whole result with a failure line while the child exists and is RUNNING** — and, because the R18 auto-dispatch at `:3928` is skipped, the child never receives its first turn.
> **Required structure.** (a) Pre-spawn resolve/materialize in its own `try/except Exception` — an `OperationalError` there must not reach `:4065` and turn a healthy spawn into a refusal. (b) Post-commit join in its own `try/except Exception` placed **after** the spawn call returns and **before** `_auto_dispatch_first_turn` (`:3928`). (c) No `RoomJoinError` (and no other exception) may reach the outer handlers. (d) The failure path stamps `instance_metadata["ari_room_auto_join"] = {"status": "skipped", "reason": <exception class name>}` in a nested `try/except`, and the result line is `auto-join: skipped (<class name>)` — the *class name* is the token, so it is greppable in logs and in the spawn result. (e) The pre-spawn block holds a **tree-scoped** lock around resolve→materialize: `async with await get_room_lock(f"ari-materialize:{tree_root}")` (a synthetic key in the existing registry — nothing iterates `_room_locks` except `clear_lock_registry`, `service.py:586-598`), released before the spawn call. Rationale: no `UNIQUE(tree_root_id, name)` exists, so two concurrent first-spawns both insert; the loser joins its own room (the tie-break steers only *future* lookups), each duplicate burns 1 of the tree's 8 slots, and the root — owner of both rows — renders an extra joined-room section per turn until the 4000-char block cap truncates. This **supersedes R2.8** (likelihood Low → Medium; mitigation replaced).

*Invalidates:* T2.3 (structure), R2.1/R2.8 (text), T2.20 (add a test that injects a raise from the join and asserts `"Successfully spawned instance"` is present **and** the instance row exists with no first-turn dispatch).

### ARC-5 — 🟡 **Naming must hit tier 1 (no LLM on the spawn path)**
Supersedes T2.3 step 3's `resolve_base_name(provided=None, …)`.
> Pass `provided=instance_name or agent_id` so the cascade short-circuits at tier 1. With `provided=None` the cascade enters tier 2 — a quick-model call bounded by `ROOM_NAME_MODEL_TIMEOUT_S = 3.0` (`room_naming.py:71`, docstring `:14-22`) — i.e. an LLM round trip on **every** auto-joining spawn. The explicit path may keep its current behaviour; the implicit path must not add latency or cost. Collisions still resolve through the suffix registry (`resolve_member_name`) inside the join, so uniqueness is unaffected; only the *base* is supplied.

*Invalidates:* T2.3 (call), T2.20 (assert naming service tier 2 is never invoked on the auto path — a mock/spy on the model call).

### ARC-6 — 🟡 **The auto join emits the `room_joined` broadcast**
Supersedes T2.3 step 4.
> On success, `await manager._room_chat_service.notify_spawn_join(room_id=…, instance_id=…, role=ROLE_CHILD)` in its own nested `try/except`. **Do not** edit `instance_lifecycle.py`: `_broadcast_spawn_room_join` is gated on `room_join is not None` (`:2508`) and `tests/unit/services/test_spawn_room_join_broadcast.py:266-289` pins the *first* occurrence of that call inside the branch — a second call there reds the pin. Put the call in the spawn **tool** (and in the helper of ARC-7) and extend that test with an auto-join case.

*Invalidates:* T2.3, the lane-(a) test set.

### ARC-7 — 🔴 **Cover the non-tool spawn paths for Ari (ZERO operator action)**
Supersedes the tool-only placement implicit in T2.3.
> **Facts.** The `spawn_instance` tool is **not** the only place an Ari is created. `routers/mappings.py:119` and `sources/adapters/slack/thread_manager.py:219` call `manager.spawn_instance(...)` directly, and `daemon/sources/mapper.py:488` calls `manager.spawn_instance_with_mcp(...)` (the async wrapper, `manager.py:12230-12300`). The **human-facing Ari root** — the one that must carry the standing habit — is created by those paths. A tool-only hook leaves it outside the room and fails "auto-joined by every Ari instance … ZERO operator action".
> **Required.** Extract ONE async helper `maybe_auto_join_tree_room(manager, *, instance_id, agent_id)` (module: `daemon/services/joined_room_context.py`, beside the constant and the guideline text — it already imports what it needs and is acyclic with `tools/room.py` and `tools/instance.py`), and call it after the spawn returns at: (1) `daemon/tools/instance.py` before `_auto_dispatch_first_turn` (rich result line via the existing `get_member` read-back); (2) `manager.spawn_instance_with_mcp` after the sync spawn (covers every mapper/source spawn); (3) `routers/mappings.py`; (4) `sources/adapters/slack/thread_manager.py`. The helper early-returns unless the ARC-1 predicate, the kill switch, and the room substrate all hold; it never raises. Add a guard test that enumerates `manager.spawn_instance(` / `spawn_instance_with_mcp(` call sites so a **future** path is a conscious decision rather than a silent gap.

*Invalidates:* T2.3 (placement), T2.20 (per-site cases), the phase-1 guardrail sentence in `tools_note.md` (must state that auto-join applies to the tree's Ari instances, whichever surface created them).

### ARC-8 — 🟡 **Lifecycle statements that are currently over-broad**
Supersedes decisions §2 D-AR-1's close/GC sentence and `plan-overview.md` §12 bullet 2.
> A TERMINATED root means the room can never be closed by anyone **until the root is revived** (`send_message` revives terminal instances; the close predicate is identity-based, `repository.py:644`). The P-idle arm reclaims it **only when no participant is alive** (`room_gc.py:376-398`, liveness `:455-548` skips on any non-terminal member). A terminated root plus one non-terminal member therefore leaves the room **active, unclosable and unpurgeable** until that member terminates — and a single undelivered **tagged** row blocks the purge regardless of age (`repository.py:1538-1580`; no age bound). There is no operator purge route (`routers/rooms.py` is GET-only). **Closing the room is not an opt-out**: `get_room_by_name` filters `state='active'`, so the next spawn materializes a fresh room — document this in the operator guideline.

*Invalidates:* decisions:63/69 (text), plan-overview §12 bullet 2 (text), phase-1 guideline §2/§7 (state it).

### ARC-9 — 🟡 **`room_id` is an authorization witness, not a tag scope** (D-AR-2 / T-2)
Supersedes T-2's `room_id` semantics cell and T-1's one-liner.
> | `room_id` | str | yes | — | must be a chatroom UUID where the caller has an ACTIVE membership (per-body membership gate, RK-7-before-append shape `room.py:657-669`) | **The caller's authorization witness, not a tag scope.** The set is written once to `instance_metadata.working_tags` (instance-global) and resolves in EVERY room the caller belongs to; membership in any one room is sufficient. |
> T-1 one-liner: "Set/replace YOUR working tags (one set per instance, visible in every room you belong to)." Rationale: the tool takes a room because the write is gated on membership, but D-AR-5 reads the tags from the instance row for every roster — telling an agent "these tags apply in this room" is false.

*Invalidates:* T-2 cell, T-1 row, T2.13 prose, phase-1 `tools_note.md` wording.

### ARC-10 — 🟡 **The audit act must fail closed on a no-op write** (D-AR-2)
Supersedes T2.12's `act=` lambda.
> `set_metadata` returns `None` **without raising** when the instance row is absent (`instance/repository.py:3184-3187`), and orphan membership rows are legal (no FK). `write_audit_and_act` flushes the audit row before invoking the act (`instance_ops/repository.py:145-151`), so a 0-row update would commit `outcome="committed"` with nothing written.
> T2.12 `act = lambda s: _require_written(instance_repo.set_metadata(instance_id, "working_tags", tags, session=s))`, where `_require_written(r)` raises when `r is None` (the raise rolls both halves back, AC-9a). Test: no audit row when the instance row is absent.
> Also record in D-AR-2 that the ledger is `instance_ops_audit`, whose docstring scopes it to instance-ops act tools (`instance_ops/models.py:6-26`): reuse is sanctioned (free-form `action`, no allow-list) but the widening must be stated, not silent.

*Invalidates:* T2.12, T2.22 (new case).

### ARC-11 — 🔴 **Read-filter SQL: mandatory dialect branch, exact forms** (D-AR-4 / T2.9)
Supersedes T2.9's PG predicate text.
> Branch on `engine.dialect.name` **before** building the statement (the `snapshot/repository.py:726-745` precedent, Blocker 1):
> - **PostgreSQL:** `select(...).where(cast(RoomMessage.tags, JSONB).contains([tag]))` → `CAST(room_messages.tags AS JSONB) @> :p::JSONB`. **Never** `RoomMessage.tags.contains([tag])` (renders `LIKE '%' || :p::JSONB || '%'` — invalid). **Never** build the cast form for a SQLite engine (it raises `AttributeError: SQLiteTypeCompiler has no attribute visit_JSONB` at compile time).
> - **SQLite:** `EXISTS (SELECT 1 FROM json_each(room_messages.tags) WHERE json_each.value = :tag AND json_type(room_messages.tags) = 'array')`. The `json_type` guard prevents a scalar-JSON row (`json_each('"backend"')` yields `backend`) from matching.
> - No GIN index (the read is already `UNIQUE(room_id, seq)`-scoped).
> - Add a dialect **drift pin** compiling the PG builder against `postgresql.dialect()` with no live connection (the `TestTagFilterPGDriftPin` idiom, `tests/unit/test_snapshot_repository.py`), so a regression to the LIKE form reds on SQLite CI.

*Invalidates:* T2.9 (form), T2.24 (add the drift pin), R2.12 (drift risk becomes pinned).

### ARC-12 — 🟡 **Render-only tag cap + member-boundary truncation** (D-AR-5 / T2.19)
Supersedes D-AR-5's last bullet and T2.19's render rule.
> Each member renders `name[t1,t2,t3]` when it holds ≤3 tags, else `name[t1,t2,t3,+N]` (N = count − 3). Render names at ≤24 chars. If the line still overflows `ROOM_ROSTER_MAX_CHARS = 600`, cut at a **member boundary** and append `…+N more` — never mid-name, never mid-tag. Storage remains ≤8 tags × ≤32 chars; `ROOM_BLOCK_MAX_CHARS = 4000` untouched.
> State the residual honestly: 600 chars cannot hold 16 maximum-length member names even today (814 measured), so the roster is inherently a *partial* view at the cap; what matters is that it never fabricates a truncated name and never displaces the guidelines.

*Invalidates:* T2.19, T2.25 (budget test), phase-1 `tools_note.md` roster description if it mentions tags.

### ARC-13 — 🟢 **One kill-switch resolver, defined once** (D-AR-6)
Supersedes the "copy `instance_ops.py:247-256`" instruction.
> Implement `resolve_working_tags_enabled()` / `resolve_auto_join_enabled()` as thin callers of ONE shared `_env_flag(name: str, default: bool = True) -> bool`. Do **not** copy a nearby precedent: `ari_managing_empyrea.py:9-31` uses **absence ⇒ OFF** truthy-set semantics — the inverse default. A copy-paste silently flips both switches OFF while looking correct. Read per call, never cache; ENV-only, no managed key (ari holds `settings` and the ladder is DB > env, `settings_service.py:1068-1074`).

*Invalidates:* T2.1 (implementation note only).

### ARC-14 — 🔴 **Live DOWN + PRECONDITION** (D-AR-7 / T2.5 / G2.7)
Supersedes D-AR-7 step 1, T2.5's content spec, and G2.7's DOWN assertion.
> Migration header gains `-- PRECONDITION: sqlite>=3.35.0` (parsed `runner.py:144-147`; gates the DOWN `:767-786`). The DOWN is **live** and mirrors the P5 file verbatim:
> ```
> -- UP
>
> ALTER TABLE room_messages ADD COLUMN tags JSON;
>
> -- DOWN
>
> ALTER TABLE room_messages DROP COLUMN tags;
> ```
> G2.7's grep becomes `grep -n "DROP COLUMN tags"` → exactly one **uncommented** hit (drop "NO trailing semicolon"). Phase-3's delta prose must read "UP adds; DOWN drops the same column, SQLite-gated by PRECONDITION" — not "no DROP in the delta". Keep `test_room_models_and_migration.py` untouched (C-6) and make T2.11's per-column rollback test the proof.

*Invalidates:* D-AR-7 step 1, T2.5, G2.7, `phase3-plan.md` delta prose (~:201), `plan-overview.md` §12 bullet 3.

### ARC-15 — 🟢 **Persist grammar-valid unresolved tokens as intent; warning carries the full token** (D-AR-3 / T-5)
> A grammar-valid `tag:<t>` that expands to zero members still persists `t` in the `tags` column (intent/channel truth) and produces `{"kind": "tag"|"addressed", "name": "tag:<t>", "reason": "unknown-tag"}` — the **full token**, matching how `unresolvable` echoes the caller's raw input (`room_delivery.py:190`) and keeping the two vocabularies distinguishable in agent-visible warnings. A malformed token is refused and never persisted. State in the contract: `tags` = intent, `tagged_members`/`addressed_members` = delivery targets; they differ exactly when a tag was unknown at post time.

*Invalidates:* T-5 step 7 (clarification), T2.16/T2.23 (assert full-token warning + intent persistence).

### ARC-16 — 🟢 **Prompt wording: full instance id or roster name** (deliverable A)
Supersedes phase-1 T1.1 element 3 / T1.3 element 2 wording ("instance id (short UUID)").
> The prompt must say: address a teammate by **the member name shown in the roster** or by the **full instance id** (36-char dashed, or 32-hex) — **a truncated / 8-char prefix will not resolve** (`_is_uuid_like` accepts exactly 32-hex or 8-4-4-4-12, `room_delivery.py:124-152`; a short prefix falls through to a name match and then to an `unresolvable` warning). The ruling's "no nickname/slug" is satisfied by naming only what the roster shows; inventing pet names is what remains forbidden.

*Invalidates:* phase-1 T1.1/T1.3 text only.

---

## 5. Risk register (implementation: apply the mitigation, do not re-litigate)

| # | Risk | Sev | Evidence | Mitigation |
|---|---|---|---|---|
| R-1 | **False-denial orphan** — a post-commit raise replaces the spawn result while the child exists and never gets its first turn | 🔴 | `instance.py:3720/4011/4020/4027/4065`, commit `:3848/:3857`, dispatch `:3928` | ARC-4 (two `except Exception` blocks; line-order test) |
| R-2 | **Room wedge** — re-entering a non-reentrant `asyncio.Lock` hangs the spawn *and* every post/join to that room for the daemon's life | 🔴 | `service.py:155-181` (`asyncio.Lock()`), `join_room` re-acquires `:332-333`; `join_room_in_session` contract `membership.py:330-338` | ARC-4: call `join_room_in_session` under the manually held lock; test asserts no `join_room` call on that path |
| R-3 | **Inert DOWN under a `rollback_safe=1` label** | 🔴 | `runner.py:788-795`, `:765`; P5 live DOWN `20261116_083000:43-45` | ARC-14 |
| R-4 | **PG read filter never matches (or errors)** — `JSONBType.contains` renders LIKE; the cast form cannot compile on SQLite | 🔴 | **[re-verified]** compiled both forms at this HEAD; `snapshot/repository.py:726-745` | ARC-11 (branch before build + drift pin) |
| R-5 | **Lifetime cap cliff** — no `LEFT` producer; 15 joins per tree for life | 🔴 | `leave_room` zero callers; no `ChatRoomMember` writers outside the room repo | ARC-1 (scope) + ARC-3 (reclaim) |
| R-6 | **User-room hijack** — adoption of a pre-existing `ari-room` | 🔴 | `create_room` single caller `room.py:564`; router GET-only | ARC-2 |
| R-7 | **Materialization split-brain** — duplicate rooms, split population, 8-slot burn, block overflow | 🟡 | no `UNIQUE(tree_root_id, name)`; `create_room` check-then-act `:548-562`; `joined_room_context.py:396-420` | ARC-4 (tree-scoped lock); supersede R2.8 |
| R-8 | **Audit says committed, nothing written** | 🟡 | `set_metadata` → `None` `:3184-3187`; `write_audit_and_act` flushes before act `:145-151` | ARC-10 |
| R-9 | **Roster crowding** (B-1 class) | 🟡 | worst case 5,054 vs 600; realistic 646; today 814 | ARC-12 |
| R-10 | **LLM call per spawn** (tier-2 naming, ≤3 s) | 🟡 | `room_naming.py:71`, `:14-22`; T2.3 `provided=None` | ARC-5 |
| R-11 | **Unread accumulation + nudge churn** for channel-only readers (a tag read never advances the cursor) | 🟡 | `room/repository.py:1040-1055`; `room_nudge.py:340-366` | Guideline/tools_note rule: one unfiltered read acknowledges. State in D-AR-4. |
| R-12 | **Silent per-tree degradation** — an operator sees a stream of successful spawns and no aggregate | 🟡 | one result line + one per-instance stamp only | One INFO/WARNING log line with a stable token: `ari-room auto-join outcome=joined\|skipped reason=<class> room=<id> tree=<id> instance=<id>` |
| R-13 | **Close is not an opt-out** | 🟡 | `get_room_by_name` filters `state='active'` | ARC-8 + operator guideline |
| R-14 | **Self-tagging** — a tag the author holds notifies the author (routine, unlike `@self`) | 🟢 | no self-skip in `room_delivery`; post budget bounds a loop (`room.py:693-713`) | Accept (literal ruling) and document; if a loop is observed, `ENSEMBLE_ROOM_WORKING_TAGS_ENABLED=0` is the immediate relief; revisit only with telemetry |
| R-15 | **HTTP asymmetry** — `routers/rooms.py:529` projects an explicit field set, so `tags` never reaches the wire | 🟢 | explicit projection | Deliberate (tool-only channel view); note it so it is not "discovered" later |
| R-16 | **Fleet prompt tax** if ARC-1 is not applied | 🟡 | 546-char guidelines + ≤600 roster per turn per member | ARC-1 |
| R-17 | **Test-pin surprises** — `KNOWN_TOOL_NAMES` 271→272; `HOISTED` classes; `TOOL_COUNTS` 5→6; pack `EXPECTED_NODES`; `test_spawn_room_join_broadcast.py:266-289` | 🟡 | `test_pok_gate_tool_unit.py:1008`, `test_module_level_inputs_c.py:59-100`, packs `:57`/`:60` | D-AR-8's fan-out list stands; add the broadcast pin to it (ARC-6) |

---

## 6. Implementer contract (one page)

### 6.1 Tool surface deltas
| Tool | Category | Delta |
|---|---|---|
| `room_set_working_tags` | `room` (NEW) | Input: `room_id: str` (required), `tags: list[str]` (required). Output `{"room_id","member_name","instance_id","working_tags":[…]}`. Refusal envelope `<label> REFUSED — reason=<token>: <message>`. Replace-set; `[]` clears. Target is ALWAYS the caller. |
| `room_post` | `room` | `tagged`/`addressed_to` accept `tag:<t>`; description text names the grammar. No new fields. |
| `room_read` | `room` | `tag: str \| None` (bare name, no prefix). Response rows gain `"tags"`; roster rows gain `"working_tags"`. |
| `room_create` | `room` | new refusal `reserved-room-name`, checked **before** `_is_valid_room_name`, exact string only. |
| `spawn_instance` | `instance` | schema unchanged; behavior per ARC-1/4/7 (Ari only, best-effort, non-fatal, result line on success or `skipped (<class>)`). |

### 6.2 Token vocabulary (exact strings)
New: `unknown-tag` (warning, post succeeds), `invalid-tag` (refusal: post + write), `tag-too-long`, `too-many-tags`, `feature-disabled`, `reserved-room-name`. Warning `name` carries the **full token** (`tag:backend`). Skip reasons on the auto path are **exception class names** (`RoomJoinMemberCapError`, …). Unchanged: `invalid-room-name`, `room-not-found`, `room-closed`, `not-a-member`, `post-cap`, `room-cap`, `not-the-owner`, `invalid-input`, `room-service-unavailable`, `internal-error`.

### 6.3 Guard order (frozen; do not reorder)
- `room_read`: `limit <= 0` → `_require_room_access` → (new) SQL containment → `.limit()`. Advance cursor only `if messages and tag is None`.
- `room_post`: `_gate` → room exists → ACTIVE membership → per-turn budget peek → roster fetch → partition tokens → validate/expand → union by `instance_id` → ONE append (names + tokens + warnings) → charge → route.
- `room_set_working_tags`: `_gate` → kill switch → pure validation (dedupe/sort/grammar/counts) → ACTIVE membership → service write (one txn).

### 6.4 Transaction boundaries
| Write | Boundary |
|---|---|
| `working_tags` | ONE session: `write_audit_and_act(act=set_metadata(session=s))`; act returns `None` ⇒ raise ⇒ both roll back. No room lock. |
| room post | existing per-room lock; one append (names, `tags`, `warnings` in the same INSERT). |
| auto-join | spawn txn **unchanged**; post-commit fresh `Session` inside `get_room_lock(room_id)`; `join_room_in_session` only (never `join_room`). |
| materialize | tree-scoped synthetic lock around `get_room_by_name` + `create_room`; released before spawn. |
| migration | one `.sql` (live DOWN + PRECONDITION) + one PG `ADD COLUMN IF NOT EXISTS tags JSONB` + one nullable model field. |

### 6.5 Tests that prove each lane (added to D-AR-8)
- **(a)** happy path; skip matrix (cap / closed / cross-tree / 8-room cap / database error / unexpected) **and** a raise-injected join asserting spawn success + no first-turn dispatch; tree-lock convergence (two racers → same `room_id`); ownership conjunct (foreign-owner row ignored); reclaim (at cap, terminal members reclaimed, join succeeds; all-live ⇒ skip); non-Ari spawn performs zero room work; tier-1 naming (model spy never called); broadcast called; line-order pin (join before `_auto_dispatch_first_turn`).
- **(b)** write/read-back; author-only; membership gate first; four refusal tokens; replace-set + clear; migration-free (no new column); one-txn commit/rollback pair; instance-row-absent ⇒ no audit row.
- **(c)** tag expands to exactly the ACTIVE carriers; unknown tag → durable warning + post succeeds + token persisted; malformed → refusal; names and tokens persisted in one row; name+tag co-presence → one delivery (`tag_dominates`); delivery re-resolution name-only (`room_delivery.py` never references `.tags`).
- **(d)** filter returns only carrying rows; `limit<=0` before DB; `_require_room_access` still gates; unknown tag → empty page; tag read does not advance `read_seq`; unfiltered still does; clamp unchanged; **PG drift pin**; `json_type` guard case.
- **(e)** ONE extra query for the roster (statement-count listener); orphan member row ⇒ `[]`; `_member_dict` key omitted when unset; render caps at 3 tags + `+N`; member-boundary truncation; guidelines never displaced; block ≤4000.
- **(migration)** executed column 15 with `tags` after `resolution_warnings`; live rollback drops exactly it; P5 column survives; base-file pin untouched; version lists updated.

---

## 7. Decisions pending (leader/operator)

1. **ARC-1 (Ari-only auto-join) is a scope change against `plan-overview.md:13`** ("every agent tree … auto-joined"). It follows the ruling and is required for cap sanity, but it changes who is a member. If the intent is in fact a *town square* for every agent, the alternative is to keep every-agent join and (i) reclaim aggressively (ARC-3), (ii) accept a ≥16 live-agent ceiling, and (iii) accept the fleet-wide prompt tax — I do not recommend it.
2. **ARC-3 reclaim mutates membership at spawn time** (`leave_room` gains its first production caller). Approved-or-not is a policy call: the alternative is to accept a 15-spawn lifetime ceiling per tree.
3. **Self-tagging (R-14)** — accept (literal ruling) or exclude the author from tag expansion. I recommend accept + document, with the kill switch as relief.

## 8. Open questions / unverified

- **No live PG execution.** The PG `@>` form was verified by compilation only (`CAST(tags AS JSONB) @> :p::JSONB`), plus the in-repo `snapshot` precedent. The stage soak must exercise a PG read once.
- **Multi-process-per-DB** was not established. If it is real, the tree lock (ARC-4) is process-local and only approach D would converge — the reason D is recorded as a fallback, not a rejection.
- **Spawn fan-out width in Ari trees** was argued from the tool's parallel capability, not from telemetry.
- **`rollback_migration` callers**: none outside tests at this HEAD; other hosts/branches not inspected.
- **SSE room-channel keying across purge + re-materialization** was not traced (it is the concrete cost of approach D).

## 9. Gaps in this analysis (stated, not hidden)

- Phase 1's seal/baseline ceremony was reviewed from `research-findings-prompt-docs.md` and `phase1-plan.md`, not re-measured; the two seal rows (`test_chart_image_delivery_e2e.py:1454`, `:1506`) and the 217-row manifest are reported as anchored, not independently re-pinned.
- No test was executed (read-only commission). Every "PASS" here is a static reading plus, where marked, a compilation probe.
- The 5-axis scores are comparative judgments over the cited evidence, not measurements.

---

## 10. Settled amendments (leader-ratified 2026-12-03) — paste-ready

**Ratified:** (1) ARC-1 approved — auto-join is Ari-only. (2) ARC-3 approved, strictly scoped. (3) Self-tagging decided — the author is excluded from tag expansion.

### 10.1 (a) D-AR-1 — system-room identification that cannot be hijacked (supersedes ARC-2)

**Mechanism: one durable marker column `chatrooms.system_kind TEXT NULL`.** This is a **second schema change** (the first is `room_messages.tags`); size is stated at the end of this clause. It is the only mechanism that meets "a pre-existing user room named `ari-room` can never be adopted" — the three zero-schema alternatives each fail that bar: an ownership conjunct still adopts a room the **root itself** created pre-lane (reachable: `room_create` accepted the name before this lane); a daemon-internal pointer in `instance_metadata` is agent-writable (`ari` holds `instance_ops`, and `set_metadata` is a general write surface); a colon-namespaced storage name (`ari-room::system`) is uncreatable *today* but makes the room's identity depend on the room-name charset never being validated at the repository layer — a hidden, easily-broken invariant. The marker is explicit, typed, and readable by a future maintainer.

**Identification (machinery-only read; never exposed to agents):**
```sql
SELECT * FROM chatrooms
WHERE tree_root_id = :tree
  AND name = :name
  AND state = 'active'
  AND system_kind = 'ari_room'          -- the durable witness
  AND owner_instance_id = :tree_root    -- secondary assert (owner semantics made explicit)
ORDER BY created_at DESC, room_id ASC LIMIT 1
```
New repository read: `get_system_room(tree_root_id: str, system_kind: str, name: str) -> dict | None`. It does **not** widen `_room_readable` (hard constraint 1) and is not exposed on any agent-facing tool (hard constraint 3). The marker value is a module constant `SYSTEM_ROOM_KIND_ARI = "ari_room"`.

**Why it is not agent-writable / hijackable:** (i) no agent-facing tool accepts or sets `system_kind` — `room_create` calls `create_room` without it, so every agent-created room has `system_kind IS NULL`; (ii) there is **no room-update or rename path at all** (rooms mutate only by append and close), so a marker cannot be added after creation; (iii) the marker is a module constant, never derived from caller input; (iv) `room_create`'s exact-name refusal (`reserved-room-name`) is kept as defence-in-depth; (v) the machinery is still the only production `create_room` caller (`room.py:564`; the operator router is GET-only).

**Fail-closed behaviour on every conflict — the machinery never adopts and never mutates a room it did not create:**

| Case | Action | Spawn result | Log | Anything created? |
|---|---|---|---|---|
| Marker row found (active, tree root, name, kind, owner = root) | Join it | join line with final member name | INFO `outcome=joined room=<id8>` | No |
| A row with the same name exists but `system_kind IS NULL` (pre-existing user room) | **Invisible** — materialize the machinery row beside it | join line (into the machinery room) | INFO `outcome=joined reason=foreign-same-name-room-ignored room=<new id8>` (ids only; never the user room's title or content) | Yes — the machinery's own room |
| Marker row exists but `state='closed'` | Not selected (`state='active'`); materialize a **new** marker row | join line (new room) | INFO `outcome=joined reason=rematerialized` | Yes — new row, empty log; old id answers `room-not-found` |
| `system_kind='ari_room'` row owned by a non-root (corrupt/legacy — unreachable by design) | **Skip, do not materialize** (never create a second claimant, never adopt) | `auto-join: skipped (foreign-owned-system-room)` | WARNING `outcome=skipped reason=foreign-owned-system-room` | No |
| Two active marker rows (race/legacy) | Newest wins (tie-break `created_at DESC, room_id ASC`) | join line | INFO `outcome=joined reason=duplicate-marker` | No |
| No row, materialization fails (8-room cap / DB error / IntegrityError) | Skip; `create_room` is one transaction so nothing survives | `auto-join: skipped (<ExceptionClassName>)` | WARNING on `instance.py` / each non-tool site | No |
| Materialization races (two first-spawns) | Tree-scoped synthetic lock (ARC-4 §1b) serializes resolve→create; the loser re-reads and joins the same row | join line, same `room_id` for both | INFO per racer | Yes — once |

**Size (second schema element):** 1 file added to the existing new migration (two `ALTER`s, one version string — see §10.4); 1 line in `_ensure_postgres_columns` (`ADD COLUMN IF NOT EXISTS system_kind TEXT`); 1 nullable field on `ChatRoom`; `create_room(..., system_kind: str | None = None)` + row construction; 1 new repository read; `PINNED_COLUMNS["chatrooms"]` append; fixture chain + ordered version lists; 1 new per-column rollback assertion; 1 new test for the marker write + conflict matrix. **`room_payload` is deliberately NOT changed** (byte-shape stable; the marker is a WHERE clause, not a returned field). No new table, no backfill, `ENSEMBLE_ROLLBACK_SAFE=1` stays honest (live DOWN).

### 10.2 (b) ARC-3 — reclaim predicate, txn boundary, failure behaviour (ratified scope)

**Trigger:** ONLY when the materialized system room exists AND `validate_room_join` raises `RoomJoinMemberCapError` AND the joiner is an Ari (ARC-1) AND `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` is ON. No reclaim work on any other path or for any other agent.

**Exact selection predicate** (one read, its own session, `instances` LEFT JOIN because `chatroom_members.instance_id` carries no FK):
```sql
SELECT m.instance_id
FROM chatroom_members AS m
LEFT JOIN instances AS i ON i.instance_id = m.instance_id
WHERE m.room_id = :room_id
  AND m.state = 'active'
  AND m.role <> 'owner'
  AND (i.instance_id IS NULL OR i.status IN ('completed','error','terminated','failed'))
```
Status set = `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` (`room/models.py:161-166`, exactly those four). A member whose instance row is **missing** is treated as dead (the row is gone; the walk stops there — same rule as `room_gc`). **No live member is ever selected**: `idle`/`running`/`waiting`/`paused`/`queued`/`waiting_children` are all non-terminal and excluded by construction; the owner row is excluded twice (`role <> 'owner'`, and `leave_room` raises `RoomLeaveOwnerError`).

**Transaction boundary:** OUTSIDE the spawn transaction, entirely. Runs in the post-commit auto-join block, inside the per-room `asyncio.Lock`, in this order: `async with get_room_lock(room_id):` → reclaim read (own session) → one `room_service.leave_room(room_id, instance_id)` per selected member (each its own session/commit, `membership.py:492-540`) → `validate_room_join` **once** → `join_room_in_session` (fresh `Session`) → `commit`. Never inside `_spawn_instance_db_sync`'s transaction; never before the spawn commits.

**Failure behaviour:** each `leave_room` in its own `try/except Exception` → WARNING with ids, continue; the whole reclaim in an outer `try/except Exception` → on any error, fall through to `validate_room_join`, which raises the cap and yields a skip. Reclaim never raises into the spawn path. Known side effect: each reclaimed member emits one `room_leave` event (`membership.py:517-532`) — `leave_room` gets its first production caller here. If the cap still holds after one reclaim pass, skip as today (no second pass).

### 10.3 (c) ARC-1 — Ari-only gate, exact location; one-line overview change

**One predicate, one helper, hooked per the ENUMERATION PREDICATE** — every direct `spawn_instance(` site ∈ hooked ∪ whitelisted; the phase2 T2.3 SPAWN-SITE TABLE is the classification of record (5 hook insertions). The gate lives *inside* the helper, not at the call sites:
```python
ARI_ROOM_JOIN_AGENT_IDS: frozenset[str] = frozenset({"ari"})

async def maybe_auto_join_tree_room(manager, *, instance_id, agent_id) -> dict | None:
    if not resolve_auto_join_enabled():                       # 1. kill switch (ARC-13)
        return None
    if agent_id not in ARI_ROOM_JOIN_AGENT_IDS:               # 2. ARC-1 gate — THE line
        return None
    if getattr(manager, "_room_chat_service", None) is None:   # 3. substrate
        return None
    ...                                                        # 4. ARC-4 blocks
```
Called after the spawn returns at: (1) `daemon/tools/instance.py` immediately **before** `_auto_dispatch_first_turn` (`:3928`), using the read-back to render the join line; (2) `daemon/manager.py::spawn_instance_with_mcp` after the sync spawn (`:12285`, covers every mapper/source spawn incl. `sources/mapper.py:488`); (3) `daemon/routers/mappings.py` after `:119`; (4) `daemon/sources/adapters/slack/thread_manager.py` after `:219`. Add a guard test enumerating `manager.spawn_instance(` / `spawn_instance_with_mcp(` call sites so a future path is a conscious decision.

**`plan-overview.md:13` replacement (one line):** replace
> Give every agent tree a **canonical, self-provisioning "Ari Room"** — lazily materialized per tree root, auto-joined best-effort at spawn …

with
> Give every agent tree a **canonical, self-provisioning "Ari Room"** — lazily materialized per tree root and auto-joined best-effort at spawn by **every Ari instance** (`agent_id == "ari"`), whichever surface created it …

### 10.4 (d) ARC-14 — migration DOWN fix, exact text + replacement assertion

**File (renamed to carry both columns; ONE version string):** `daemon/migrations/versions/20261203_000000_add_room_tags_and_chatroom_system_kind.sql`
```sql
-- Migration: add room_messages.tags + chatrooms.system_kind (ari-room + working-tags)
-- Created: 2026-12-03
-- PRECONDITION: sqlite>=3.35.0
--
-- Adds TWO nullable columns (no table, no index, no backfill):
--   * room_messages.tags        — the tag-channel identity (D-AR-4)
--   * chatrooms.system_kind     — the durable system-room marker (D-AR-1 §10.1)
--
-- DUAL-DRIVER NOTES
--   - SQLite (this file): applied by the .sql runner on startup; ADD COLUMN
--     is idempotent-tolerated ("duplicate column name" -> skip).
--   - PostgreSQL: _ensure_postgres_columns carries the IF NOT EXISTS mirrors;
--     fresh PG databases get both columns from SQLModel.metadata.create_all.
--   - Rollback: LIVE DROP COLUMN on both, gated by the precondition above
--     (SQLite 3.35+). Additive-only — no data rewrite; rollback_safe=true.

-- UP

ALTER TABLE room_messages ADD COLUMN tags JSON;

ALTER TABLE chatrooms ADD COLUMN system_kind TEXT;

-- DOWN

ALTER TABLE room_messages DROP COLUMN tags;

ALTER TABLE chatrooms DROP COLUMN system_kind;
```
**Replacement for T2.11's rollback assertion** (replaces the assertion written against the specified inert DOWN):
```python
def test_the_tags_and_system_kind_columns_execute_and_roll_back(executed_engine):
    """The 2026-12-03 migration, EXECUTED: both columns land, the LIVE DOWN
    drops exactly them, and the prior migration's column survives."""
    assert "tags" in [c["name"] for c in sqlite_columns(executed_engine, "room_messages")]
    assert "system_kind" in [c["name"] for c in sqlite_columns(executed_engine, "chatrooms")]

    runner = MigrationRunner(executed_engine, migrations_dir=MIGRATIONS_DIR)
    runner.rollback_migration("20261203_000000")

    after_msgs = [c["name"] for c in sqlite_columns(executed_engine, "room_messages")]
    after_rooms = [c["name"] for c in sqlite_columns(executed_engine, "chatrooms")]
    assert "tags" not in after_msgs, after_msgs
    assert "system_kind" not in after_rooms, after_rooms
    assert "resolution_warnings" in after_msgs, after_msgs   # prior migration survives
    assert "updated_at" in after_rooms, after_rooms          # base columns survive
```
Also: `G2.7` becomes `grep -c "DROP COLUMN" <file>` → **2, uncommented**; `grep -c "CREATE TABLE"` stays `0`; `grep -n "ADD COLUMN IF NOT EXISTS system_kind TEXT" daemon/manager.py` → exactly 1. Phase-3 delta prose reads "UP adds two columns; DOWN drops the same two, SQLite-gated by PRECONDITION".

### 10.5 (e) ARC-11 — PG read predicate, dialect-portable, never compile-breaking

```python
# Branch BEFORE building the statement (engine.dialect.name is available on the repo's engine).
if self._engine.dialect.name == "postgresql":
    stmt = stmt.where(
        cast(RoomMessage.tags, postgresql.JSONB).contains([tag])   # -> CAST(tags AS JSONB) @> :p::JSONB
    )
else:
    stmt = stmt.where(
        text(
            "EXISTS (SELECT 1 FROM json_each(room_messages.tags) "
            " WHERE json_each.value = :tag "
            "   AND json_type(room_messages.tags) = 'array')"
        ).bindparams(tag=tag)
    )
```
- **Never** `RoomMessage.tags.contains([tag])` — on PG it renders `tags LIKE '%' || :p::JSONB || '%'` (invalid for a JSONB operand; in-repo Blocker 1, `snapshot/repository.py:726-745`).
- **Never** build the `cast(..., JSONB)` form for SQLite — it raises `AttributeError: SQLiteTypeCompiler has no attribute visit_JSONB` at compile time. The branch is mandatory, not stylistic.
- `json_type(...) = 'array'` prevents a scalar-JSON row (`json_each('"backend"')` yields `backend`) from matching.
- Guard order unchanged: `limit <= 0` → `_require_room_access` → filter → `.limit()`. Cursor gate: `if messages and tag is None:` around `advance_read_cursor` (`room.py:888`).
- Add the drift pin: compile the PG statement against `postgresql.dialect()` with no live connection (the `TestTagFilterPGDriftPin` idiom) and assert `"@>" in sql and "LIKE" not in sql`.

### 10.6 (f) ARC-4 — the two post-commit/pre-commit error paths, exact control flow

**Fact:** one `try:` opens at `instance.py:3720` and covers the whole body; `except RoomJoinError` (`:4020`) returns `_format_room_join_refusal`, and `except Exception` (`:4065`) returns `"ERROR: Failed to spawn instance: …"`. The spawn commits at `:3848`/`:3857`. Any raise after commit replaces the entire result while the child is RUNNING, and skips the R18 dispatch at `:3928`.

```python
# ── PATH 1: pre-spawn resolve/materialize (inside the `else` of `if join_room:`)
room_id_or_none = None
if resolve_auto_join_enabled() and agent_id in ARI_ROOM_JOIN_AGENT_IDS and room_svc is not None:
    try:
        async with await room_svc.get_room_lock(f"ari-materialize:{tree_root}"):
            room_id_or_none = await _resolve_or_materialize_system_room(manager, tree_root)  # ARC-4 §1b
    except Exception as exc:                      # NEVER RoomJoinError-only; OperationalError included
        room_id_or_none = None
        logger.warning("ari-room resolve/materialize skipped: %r", exc)

# ── the spawn call: UNCHANGED (room_join_spec stays None on the auto path)
new_instance_id, validated = manager.spawn_instance(**spawn_kwargs, ...)

# ── PATH 2: post-commit guarded join — after the spawn returns, BEFORE :3928
if room_id_or_none is not None:
    auto_join_line = ""
    try:
        async with await room_svc.get_room_lock(room_id_or_none):
            await _reclaim_if_at_cap(room_svc, room_id_or_none)     # ARC-3, own sessions
            await room_svc.validate_room_join(room_id_or_none, joiner_tree_root=tree_root)
            await _join_in_session(room_svc, room_id_or_none, new_instance_id, base_name, ROLE_CHILD)
        await room_svc.notify_spawn_join(room_id=room_id_or_none,
                                         instance_id=new_instance_id, role=ROLE_CHILD)
        auto_join_line = _room_join_result_line(...)                # read-back, existing renderer
    except Exception as exc:                      # catches RoomJoinError TOO — must not escape
        reason = type(exc).__name__
        try:
            manager._instance_repository.set_metadata(
                new_instance_id, "ari_room_auto_join", {"status": "skipped", "reason": reason})
        except Exception:
            pass
        logger.warning("ari-room auto-join skipped instance=%s room=%s reason=%s",
                       new_instance_id, room_id_or_none, reason)
        auto_join_line = f"auto-join: skipped ({reason})"
```

**Guarantee:** no exception from either block may reach `:4011`/`:4020`/`:4027`/`:4065`. The spawn result always begins `Successfully spawned instance: <id>`; the auto-join contributes at most one line — the join line (with the final member name read back from the committed row) on success, or `auto-join: skipped (<ExceptionClassName>)` on any failure. Nothing is stamped on success; on failure the stamp is diagnostic only (the membership ROW is the truth). Test: inject a raise from `_join_in_session` and assert `"Successfully spawned instance"` is present, the instance row exists, `_auto_dispatch_first_turn` ran, and the result carries `auto-join: skipped (RuntimeError)` (or the injected class).

### 10.7 (g) Task IDs invalidated by these amendments

| Task / cell | Change |
|---|---|
| `T2.1` | constants: add `ARI_ROOM_JOIN_AGENT_IDS`, `SYSTEM_ROOM_KIND_ARI`, and the helper `maybe_auto_join_tree_room` in `joined_room_context.py` |
| `T2.2` | `get_room_by_name` → `get_system_room(tree_root, kind, name)` with the `system_kind` + owner predicates (§10.1) |
| `T2.3` | full rewrite to §10.3 gate + §10.6 control flow + §10.2 reclaim + ARC-5 naming (`provided=`) + ARC-6 broadcast |
| `T2.5` | file renamed to `20261203_000000_add_room_tags_and_chatroom_system_kind.sql`; two UP/two live DOWN statements (§10.4) |
| `T2.6` | two PG mirror lines: `tags JSONB` **and** `system_kind TEXT` |
| `T2.7` | two model fields: `RoomMessage.tags`, `ChatRoom.system_kind` |
| `T2.11` | `PINNED_COLUMNS` appends for BOTH tables; version lists; the replacement assertion in §10.4 |
| `T2.15` | `expand_tag_tokens(..., author_instance_id)` — expansion excludes the author (§10.8) |
| `T2.16` | pass `author_instance_id` to expansion for both `tagged` and `addressed_to` |
| `T2.20` | add: non-Ari spawn → zero room work; foreign-same-name room ignored; closed marker re-materialized; foreign-owned marker skipped; reclaim matrix; raise-injected join; tree-lock convergence; tier-1 naming; four call-site cases |
| `T2.23` | add: author excluded from both lanes; other carriers still expanded |
| `T2.24` | add: PG drift pin; `json_type='array'` case |
| `T2.26` | pack/`PACKS.md` node counts re-derived (the new files and cases move them) |
| `phase1 T1.1` / `T1.3` | wording: "every **Ari** instance", full-id-or-roster-name addressing (ARC-16) |
| `plan-overview §3` (D-AR-1 row) / `:13` / `§12` | the marker column, the Ari-only scope, the corrected GC/close statements |
| `phase3-plan.md` delta prose | "UP adds two columns; DOWN drops the same two" |

### 10.8 Ratified decision 3 — author excluded from tag expansion

> **Expansion predicate.** For each `tag:<t>` in `tagged` or `addressed_to`, the resolved carrier set is `{m ∈ ACTIVE roster | t ∈ m.working_tags AND m.instance_id != author_instance_id}`. The author is excluded from BOTH lanes — "a tag reaches every **other** current carrier". The `tags` column still persists every grammar-valid token (intent/channel truth unchanged); only delivery expansion excludes the author. A `tag:<t>` that matches only the author therefore resolves to zero members: it persists, produces **no** `unknown-tag` warning (the tag exists — the author carries it), and delivers to nobody. Name/UUID addressing is unchanged (an explicit `@self` still resolves to the author, today's behaviour).
