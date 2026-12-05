# Architecture Recommendation — THE ARI ROOM BECOMES ONE NEST-WIDE PREDEFINED ROOM

**Lane:** `/home/nea/ensemble-src-wt-ari-nest-room` · branch `feature/ari-nest-room` · HEAD `d9db17884cb52980af2e072eec854b99a12a7d63`
**Date:** 2026-12-04 (UTC)
**Author:** architect — 3-lane evidence fan-out (`data-flow-design` ×2, `resilience-design` ×1), each finding adjudicated against the code at HEAD
**Status:** PLANNING ONLY — advisory. No source edited, no test run, no git command issued, no live promote.
**Authority:** this file does **not** re-decide. It stress-tests the plan set against the real code. Rulings **R-1**, **R-2**, **d1–d4** are accepted as issued and are not touched here.

**Plan set under review:** `plan-overview.md` (513 L) · `design-decisions.md` (390 L) · `migration-and-rollback.md` (254 L) · `acceptance-test.md` (248 L) · 3 staged explorer reports.

---

## 0. Verdict

**The re-scoping design is SOUND.** The plan's central hinge is carried by the code: the tree scope is enforced **at join admission only** (`daemon/repositories/room/membership.py:275-281`), the read/post paths are already membership-scoped and tree-agnostic (`repository.py:382-391`, `:865-911`), and the `"__nest__"` sentinel is **inert at every persistence boundary** — no FK, no UUID parsing, no `chatrooms ↔ instances` join on `tree_root_id`, and no FE render of the field, so there is no `"__nest__"` link to 404. The plan's 48-site scoping sweep is **complete**. The chosen identity scheme (pinned PK + sentinel + zero schema change) is the right scheme.

**But the plan's membership story is built on a premise the code does not support, and it has one population hole.** Three independent lanes converged on the same two conclusions:

1. **Nest-room membership is INSERT-only.** A `LEFT` row blocks re-join *permanently* — the composite PK `(room_id, instance_id)` collides, the collision is re-typed to a base `RoomError` (`repository.py:266-273`), and the auto-join swallows it as `skipped (IntegrityError)`. **There is no re-entry path.** The plan's "the instance re-joins at its next spawn" (`design-decisions.md:237`, `:362`) is false twice over: a spawn joins a *different* id, and the pruned id's own re-entry is structurally impossible.
2. **Only spawning instances ever join.** The five hooks are all spawn-shaped; `daemon/services/instance_messaging.py` contains **zero** `auto_join`/`joined_room` references, so a revived-from-terminal Ari never re-enters; and the live Ari root that already exists at promote will never spawn again. Spec point 2 ("EVERY ari instance auto-joins it") is therefore false for the population the lane exists for.

**And the acceptance test is not sufficient to prove the fix** — it is sufficient to prove the *scope re-scoping* (and its BASE-fails-A-2 non-vacuity rule is correct and must be kept), but it bypasses every hook, never exercises the pinned-PK collision, never covers re-entry, the prune, the GC immunity, the handover, the boot window, or any of §4.6's addressing claims. It also contains a **self-contradiction**: assertion A-7 pins a *child* as the convener while ruling C-3 claims the read leg is `{convener}` — in the fixture's own shape, `root-x` (a non-member) **can read the nest room**, which falsifies guard G-4's blanket "a non-member cannot read".

**Bottom line:** ship the plan's identity, admission, GC-immunity and migration architecture — they hold. **Do not ship Phase 3 (auto-join) and Phase 4 (prune) as written.** They need the amendments in §4 and §5, and the single highest-leverage change is **materializing the room at boot rather than lazily at the first spawn** (§4, M-2/M-12).

---

## 1. Method

| Lane | Skill | Focus | Instance |
|---|---|---|---|
| A | `data-flow-design` | FOCUS 1 — singleton identity: sentinel consumers, pinned-PK race, restore/migration survival | `architect-worker-identity` |
| B | `data-flow-design` | FOCUS 2 — spawn-path coverage · FOCUS 3 — short-id / tag resolution | `architect-worker-spawn-routing` |
| C | `resilience-design` | FOCUS 4 — GC/purge immunity · FOCUS 5 — concurrency & lifecycle | `architect-worker-gc-lifecycle` |

**Adjudication rule applied:** a worker report is a claim, not proof. Every 🔴 finding and every load-bearing 🟡 claim was re-read in the worktree by the architect before it entered this file. Claims not personally re-read are attributed to their lane. Seven citations were confirmed by direct inspection (§10 lists them); no finding in §4/§5 rests on an unverified citation.

**Dedup rule applied:** where lanes overlapped, the **highest severity + most specific variant** was kept and the others folded in (M-1 = Lane B F-2 ∪ Lane C F-1; M-3 = Lane A F-1 ∪ Lane C F-9; M-4 = Lane C F-2 ∪ Lane A F-3).

---

## 2. Findings ledger

| ID | Verdict | Sev | Focus | One-line |
|---|---|---|---|---|
| **M-1** | **BLIND SPOT** | 🔴 | 2, 5 | A `LEFT` membership row blocks re-join **permanently** — the membership step is INSERT-only |
| **M-2** | **BLIND SPOT** | 🔴 | 2, 5 | Pre-existing, revived and pruned Ari instances have **no join path at all**; "predefined" ≠ "lazy at first spawn" |
| **M-3** | AMENDMENT | 🔴 | 1 | The pinned-PK loser **never joins** — "the loser re-reads the pinned id" exists in no seam and no task |
| **M-4** | **BLIND SPOT** | 🔴 | 5 | A stale owner with no successor **deadlocks** self-promotion; every owner-gated path fails closed for everyone |
| **M-5** | AMENDMENT | 🟡 | 5 | The prune has **no room lock and no compare-and-set** — it can remove a live member; with M-1 the removal is permanent |
| **M-6** | AMENDMENT | 🟡 | 5 | The activity predicate's three stamp formats **do not fit `_parse_iso`** → the sweep silently never prunes (or risks pruning everything) |
| **M-7** | AMENDMENT | 🟡 | 1 | The materialization lock is **per-process and LRU-evictable** — the pinned PK detects the race; it does not prevent it |
| **M-8** | AMENDMENT | 🟡 | 1 | A child convener **widens the read leg** to its ancestors — and the plan's own fixture makes the convener a child |
| **M-9** | AMENDMENT | 🟡 | 1 | The rollback window leaves the nest room under an old binary's GC with **no immunity** → "never a lost message" is false |
| **M-10** | AMENDMENT | 🟡 | 1 | A **poisoned pinned-id row** is exempt from retirement *and* blocks materialization forever — no named remedy |
| **M-11** | AMENDMENT | 🟡 | 2 | The ari fast path compares the **raw** spawn argument; the row's agent id is the **resolved** one → `agents/ari` never joins |
| **M-12** | AMENDMENT | 🟡 | 5 | The **boot window is unspecified** and the sweep's first tick is boot+60 s (dry) / boot+24 h (real) |
| **M-13** | AMENDMENT | 🟡 | 3 | `addressed_to:` is **digest-only** for a running peer — reachability is "next digest", not "delivered now" |
| **M-14** | AMENDMENT | 🟢 | 3 | The 600-char roster render is **front-biased** (oldest kept, newest hidden) — NR-10 is a prompt-tax control only |
| **M-15** | AMENDMENT | 🟢 | 2 | The census counts **call** sites, not **insert** sites → add an INSERT-site pin |
| **M-16** | AMENDMENT | 🟢 | 5 | `_reclaim_dead_members` and the prune **disagree in both directions**; the stricter predicate wins |
| **M-17** | AMENDMENT | 🟢 | 2 | Hook #5 (councilor) **can never carry `ari`** — it is not a coverage contributor for the nest room |
| **S-1…S-11** | SOUND | 🟢/🟡 | 1–5 | 11 claims the plan gets right — see §3 |

---

## 3. SOUND — what the plan gets right (verified)

| # | Claim | Evidence |
|---|---|---|
| **S-1** | **The `"__nest__"` sentinel is inert at every persistence boundary.** `tree_root_id` and `owner_instance_id` are plain `Text` with **no FK** (`models.py:217-231`); the create-table SQL's only FKs are child→parent (`20261115_080000_create_chatroom_tables.sql:84-95`); no UUID parsing is applied to a room id (the only shape check, `_is_uuid_like`, applies to **member names** — `room_delivery.py:128-156`); no query joins `chatrooms` to `instances` on `tree_root_id`; and the FE never renders the field (`frontend/src/app/models/room.model.ts:77`, `:184` — carried, not rendered) ⇒ **no `"__nest__"` link → no 404**. | Lane A F-6; the plan's 48-site sweep is **complete** (independently re-grepped: 78 hits in `daemon/`, 301 in `tests/`, all accounted for) |
| **S-2** | **The budget and sibling counts behave as the plan says.** The create-time active-room count filters `tree_root_id == X` (`repository.py:574-588`) ⇒ 0 before insert ⇒ the cap never refuses materialization; the join-time sibling count uses the same filter **excluding the room itself** (`membership.py:296-311`) ⇒ 0 siblings ⇒ **conjunct 5 never fires** — plan Q2.4 row 5 is correct. | Lane A F-7 |
| **S-3** | **The room row and the seeded owner membership row commit in ONE transaction** (`repository.py:539-557`, `:566-578` — `session.add(room); session.add(owner_row); session.commit()`) ⇒ a PK collision aborts both (no half-materialized room), and the repository opens its own session per call ⇒ the caller's session is never left unusable. | Lane A F-7 |
| **S-4** | **Restore / boot ordering is consistent.** SQLite: the ledger and the data live in the same DB file (`migrations/runner.py:214-247`, `:659`, `:728-735`) ⇒ a file-level restore restores both ⇒ the retirement re-applies ⇒ **no drift**. PG: `_ensure_postgres_columns` is idempotent and runs on **every** boot (`manager.py:9153-9161`) ⇒ the mirror re-runs ⇒ **no drift**. The retirement predicate is consistent whether or not the nest room exists yet. | Lane A F-8 |
| **S-5** | **The id literal is safe.** No code validates a room id's UUID version/variant; `00000000-0000-4000-8000-000000000001` is v4-shaped, not nil, and sorts before every `uuid4()` (all-zero prefix) ⇒ stable, predictable ordering, no rejection, no mis-sort. | Lane A F-9 |
| **S-6** | **The GC arms and the purge write set are fully characterized, and the identity-scoped immunity covers every reachable arm.** P-idle keys on room-level `last_post_at`/`created_at` > 72 h **and** liveness over members ∪ owner ∪ owner-ancestry (`room_gc.py:375-422`, `:468-535`); the cursor guard joins on `room_id` + active members only (`repository.py:1664-1673`) ⇒ `tree_root_id` plays no role. The purge is a child-first DELETE of messages → members → room (`repository.py:1240-1285`) in one transaction. | Lane C F-7 |
| **S-7** | **The 17 legacy rows are genuinely purgeable and unshielded.** P-close's clock is `closed_at`, stamped by the migration in `_utc_now_iso` shape; the idempotency guard preserves the original stamp; the identity-scoped immunity **cannot** match them (`room_id ≠ ARI_ROOM_ID`). No adoption path: `get_system_room` filters `state='active'` (`repository.py:709-713`), so a closed row is invisible and an old binary re-materializes a *new* per-tree room instead — which the re-runnable UP already covers. **The legacy rooms are NOT inadvertently immortal.** | Lane C F-7 |
| **S-8** | **No other room-deletion path exists.** `purge_room`'s only caller is the sweeper (`room_gc.py:438`); the rooms router is GET-only (`routers/rooms.py:222/:310/:457`); no room-table deletes exist in the instance/project/terminate cascades; `close_room` is a forward-only state transition (`repository.py:635-653`). | Lane C F-7 |
| **S-9** | **Success criterion 6 is achievable** — `leave_room` writes only `chatroom_members.state` plus one content-free `Event` row (`membership.py:510-525`); the service wrapper's notify is SSE-only, best-effort, with no instance-row write (`service.py:134-160`). The pruned instance's row is untouched. | Lane C F-8 — *the plan must pin which path the sweeper calls*, so an implementer does not add a metadata stamp "for observability" and break the criterion |
| **S-10** | **Short-id resolution is sound.** `UNIQUE(room_id, member_name)` (`models.py:287-293`) makes two members of one room sharing a name structurally impossible; the roster handed to the resolver is the room's **full ACTIVE roster** (`tools/room.py:757-760`, ordered by `joined_at` — `repository.py:759`); the 8→12→16 ladder reads the room's full name set **including LEFT rows** (`joined_room_context.py:337-354`) ⇒ cross-tree collisions are caught and an existing member's name is never re-issued (its row is immutable). | Lane B F-8 |
| **S-11** | **Tags and cross-tree delivery are sound.** Tags are **per-instance** (`instance_metadata.working_tags`) with **no uniqueness constraint** (`tools/room.py:1097-1116`) ⇒ multi-carrier tags are allowed and a tag addresses every ACTIVE carrier except the author (`room_delivery.py:174-205`). The room path has **no tree / subtree / parent / team gate**: the post gates are the layer-2 `_gate` (`tools/room.py:240-275`) and the membership gate (`:703-711`); delivery injects via `set_injection`/`enqueue_message` with no ownership check (`room_delivery.py:534-541`; `manager.py:5406-5413`). The team-membership gate (`tools/_auth.py:89-90`) is a **spawn** gate and is not on the room path. | Lane B F-9, F-10 |
| — | **The census claim holds.** Independently re-derived at HEAD: exactly **9** sites, matching the plan's classification; the only production `Instance(` INSERT is `instance_lifecycle.py:5950`; the governor spawns are `agent_id="governor"`. | Lane B F-5 (verified: `tests/unit/tools/test_instance_auto_join.py:218` asserts `len(hits) == 9`) |

---

## 4. AMENDMENT — concrete amendments required

Each item gives the **exact text to add** and its **target**. Character-for-character ready to paste.

### M-3 🔴 — The pinned-PK loser never joins
**Plan text that is false today:** `design-decisions.md:73` — *"Two materializations race → one `IntegrityError` → the loser re-reads the pinned id."*
**Code (verified):** `joined_room_context.py:285-287` — `except Exception as exc: path1_exc = exc; room = None`; `:319-331` — `if not room_id:` → `_stamp_skip(...)` → `"auto-join: skipped (RoomError)"`. **No re-read, no retry.** Additionally `repository.py:271-275` re-types a `chatrooms` PK collision as the base **`RoomError`**, which is **not** a `RoomJoinError` (`:156`, `:192-195`) ⇒ an implementer catching `RoomJoinError` misses it entirely.

> **Amendment — `design-decisions.md` §Q2.3, new seam S14 (and `plan-overview.md` T-3.1 acceptance):**
> *"**S14 — PINNED-PK LOSER.** Inside the locked materialisation section, a materialisation failure under the pinned id is **not** a skip: re-read `get_system_room_by_id(ARI_ROOM_ID, 'ari_room')` and **continue** to the membership step. Catch the type the repository actually raises — the PK collision is re-typed as the base `RoomError` (`repository.py:271-275`), **not** `MemberNameCollisionError` and **not** a `RoomJoinError`. Only a foreign-row probe under the pinned id may stamp `foreign-owned-system-room`."*

### M-7 🟡 — The lock is per-process and evictable
**Plan text:** `design-decisions.md:126` (S3) — *"ONE global lock"*; Q1.2(b) — *"the primary key becomes the uniqueness guarantee."*
**Code (verified):** `service.py:101` `MAX_ROOM_LOCKS = 1000`; `:160-186` `get_room_lock` is an LRU dict of `asyncio.Lock`s and **evicts the oldest at capacity** (`popitem(last=False)`), and the house documents that a **held** lock can be dropped (`repository.py:212-218`). The materialization lock shares this registry with every per-room append/join lock (`joined_room_context.py:237`, `service.py:287`, `:341`) ⇒ `ari-materialize:__nest__` — touched only at Ari spawns — **ages to the front of the LRU**. The lock gives **no cross-process** exclusion.

> **Amendment — `design-decisions.md` §Q1.2(b) + §Q2.3/S3:**
> *"State the lock's scope and exposure: the materialisation lock is an **in-process `asyncio.Lock` in an LRU registry capped at `MAX_ROOM_LOCKS=1000`** (`service.py:101`, `:160-186`); a >1000-room key cycle can evict it **while held** (`repository.py:212-218`), and it provides **no cross-process** mutual exclusion. The pinned-PK loser path (**S14**) is therefore **load-bearing, not a corner case**. Prefer pinning the materialisation lock **outside** the evictable registry (a dedicated lock attribute on `RoomChatService`); if the eviction is accepted instead, S14 must be implemented **and** tested."*

### M-8 🟡 — The owner-ancestry read leg, and the plan's own fixture
**Plan text:** `design-decisions.md:299` (C-3) — *"If the convener is a tree root, that chain is `{convener}` and nobody else gains read access"*; ruling **d4** — the leg is *"never widened."*
**Code (verified):** `repository.py:842-863` `_owner_ancestry_chain` = `{owner} ∪ ancestors via instances.parent_id`; `:866-912` `_require_room_access` = ACTIVE member ∪ owner-ancestry. **The acceptance fixture makes the convener a child**: `acceptance-test.md:49-52` joins `ari-a` (child of `root-x`) and `:77` asserts A-7 `ari-a` is `role="owner"` — while neither root is a member ⇒ **"prefer a root member" has no candidate** ⇒ `root-x` (a non-member ancestor) **can read the nest room**.

> **Amendment — `design-decisions.md` §4.2 (C-2/C-3/C-4) + `acceptance-test.md` §6 (G-4):**
> *"State the rule **with its fallback**: the convener is the earliest-joined ACTIVE member **whose instance row is a tree root**; **when no root member exists** — the acceptance fixture is exactly that shape — the convener is the earliest-joined ACTIVE member and **its ancestors gain read**. That is the d4 consequence (the frozen predicate is untouched), not a widening of it. Restate the same root-preference inside C-4's handover (it currently says only 'recompute the convener')."*
> *"**Narrow G-4:** a non-member that is an **ancestor of the convener** IS readable — the guard must use an instance **outside** the owner-ancestry chain (e.g. a sibling tree's non-member), not `root-x`."*

### M-5 🟡 — The prune has no lock and no compare-and-set
**Code (verified):** the join holds `get_room_lock(room_id)` across reclaim → validate → join (`joined_room_context.py:425-449`); `leave_room` writes `state=LEFT` **unconditionally** — no CAS, no activity re-check (`membership.py:510-516`); the GC's own purge is lock-free (`service.py:621-630` → `to_thread`; `room_gc.py:438`).

> **Amendment — `design-decisions.md` Q3.3 (Body row) + `plan-overview.md` T-4.3:**
> *"Each prune takes `get_room_lock(ARI_ROOM_ID)` **per member** and **re-evaluates the activity predicate inside the lock**, immediately before `leave_room`; a member whose activity changed, or whose membership row was re-activated, is skipped. Pin with a test that interleaves a join between scan and act."*

### M-6 🟡 — The activity predicate does not fit `_parse_iso`
**Plan text:** `design-decisions.md` Q3.2 — *"the same aware-datetime convention the room GC uses (`room_gc.py:112-118` `_parse_iso`)."*
**Code (verified):** `_parse_iso` accepts **strings only** — `if not value or not isinstance(value, str): return None` (`room_gc.py:120-121`). But the union's three signals are: `instances.updated_at` (a datetime column, ORM listener `instance/models.py:199-201`), `instances.last_activity_at` (written **naive** — `now_utc_naive()`, `manager.py:12792-12793`), and `task.last_heartbeat_at` (a datetime column — `task/models.py:284`). Read back, they are **datetime objects**, not strings ⇒ `_parse_iso` returns `None` for every component ⇒ the fallback (`created_at`, also a datetime) also fails ⇒ **fail-safe keep ⇒ the sweep silently never prunes**. Worse, if an implementer compares raw strings across formats, a space-separated naive stamp sorts before an ISO-`T` cutoff of the same date — the **prune-everything-on-first-sweep** failure.

> **Amendment — `design-decisions.md` Q3.2 (NULL-handling paragraph):**
> *"Name the three physical formats (aware ISO string; **naive** datetime; datetime column) and mandate a **per-signal normaliser**: datetime objects → attach UTC when naive; strings → `_parse_iso`; NULL → skip. Evaluate the predicate **in Python per member**, with per-member try/except — never as a cross-backend SQL expression, and never via the GC's `_parse_iso` alone."*

### M-9 🟡 — The rollback window has no immunity
**Plan text:** `migration-and-rollback.md:239` — *"never a lost message, never a lost membership, never a deleted instance."*
**Code:** the DOWN excludes `room_id <> ARI_ROOM_ID` ⇒ the nest room row **survives the rollback**; the old binary's GC scans **every** active room, `tree_root_id` never consulted (`room_gc.py:344-346`) and has **no immunity** for the pinned id; P-idle then purges it child-first — **destroying the message log** (`repository.py:1255-1290`). A later re-promote re-materializes an **empty** room.

> **Amendment — `migration-and-rollback.md` §5 + a new row in §8:**
> *"An old binary's room GC has **no immunity** for the pinned-id room: with the nest room row left behind by the rollback, once its members and convener are terminal the old GC purges it (child-first DELETE — messages and memberships destroyed) and a later re-promote re-materialises an **empty** room. The rollback procedure must **delete the nest room row explicitly (child-first)** in R-2, or state that the nest room's message log is at risk in the rollback window."*

### M-10 🟡 — The poisoned pinned-id row
**Code:** the machinery read filters `state='active'` **and** `system_kind` (`repository.py:704-719`) ⇒ a row under the pinned id that is closed or carries another `system_kind` is **invisible**; `create_room` then INSERTs the pinned id ⇒ PK collision ⇒ `RoomError` (M-3) ⇒ every Ari stamped `skipped`. The retirement predicate's two exclusions are **AND-ed** (`migration-and-rollback.md:92-99`) ⇒ any row with `room_id = ARI_ROOM_ID` is **exempt from retirement whatever its `tree_root_id`** ⇒ the poison is permanent and unnamed.

> **Amendment — `migration-and-rollback.md` §3.2 + `design-decisions.md` Q1.2(c):**
> *"The two exclusions are AND-ed: any row carrying `room_id = ARI_ROOM_ID` is **exempt from retirement whatever its `tree_root_id`**. State the recovery for the poisoned-pinned-id case: if the pinned id is occupied by a row that is not `(system_kind='ari_room', state='active')`, the nest room **can never be materialised** and every Ari auto-join is silently skipped. The operator remedy is to purge that row child-first (messages → members → room; NO-ACTION FKs) or to re-point the constant. Either name that remedy, or OR the exclusions so a pinned-id row with `system_kind <> 'ari_room'` is retired."*

### M-11 🟡 — The ari fast path compares the raw argument
**Code:** the fast path compares the raw arg — `if agent_id not in ARI_ROOM_JOIN_AGENT_IDS: return None` (`joined_room_context.py:201-202`) — while the row's agent id is the **resolved** one (`resolved_agent_id = registry.resolve_to_id(agent_id) or agent_id`, `instance_lifecycle.py:1943`; path forms + aliases resolved at `registry.py:900-925`, `:106`). A spawn with `agent_id="agents/ari"` writes `agent_id='ari'` on the row but the fast path sees a non-member spelling ⇒ **never joins**.

> **Amendment — `design-decisions.md` §Q2.5 (first bullet):**
> *"The fast path must compare the **resolved** agent id (`registry.resolve_to_id(agent_id) or agent_id`), and when it cannot resolve, fall back to the **DB truth** (`Instance.agent_id`) rather than silently skipping — the authoritative conjunct 3a must never be gated by a spelling difference."*

### M-12 🟡 — The boot window and first-run timing
**Code:** `MaintenanceService._loop` sleeps **60 s** before its first tick and `_is_due` is true while `job.last_run is None` ⇒ a newly registered job fires on the **first tick**: first sweep ≈ **boot+60 s** (dry, via the own latch mirroring `room_gc.py:102-105`), first **real** prune ≈ **boot+24 h**; the boot sweep is checkpoint-cleanup-only (`maintenance_boot_sweep.py:63-66`). The nest room, meanwhile, materializes **lazily at the first Ari spawn** (all five hooks are spawn-shaped).

> **Amendment — `plan-overview.md` Phase 4 + §8:**
> *"State the timing explicitly: first sweep ≈ boot+60 s (dry), first real prune ≈ boot+24 h. Add a boot-window paragraph: materialisation is lazy at the first Ari spawn, so **between promote-boot and the first spawn there is no room row at all**; a **resumed** Ari (alive across the restart) gets no auto-join and its joined-room block degrades to no block; the prune sweep treats room-absent as **0 candidates / `unavailable`**, never a raise."*
> *(Superseded by the M-2 boot-time materialisation if the leader adopts it.)*

### M-13 🟡 — `addressed_to:` is digest-only
**Code (verified):** `room_delivery.py:976-978` — *"running → no delivery action"* → `return "digest_only"` (the same for alive-not-running, paused and terminal). Only `tag:`/`@` interrupts via the tagged lane.

> **Amendment — `plan-overview.md` §4.6:**
> *"In a nest-wide room, `addressed_to:` routes (the target's **next digest**) while `tag:`/`@` interrupts — a running peer is **never** injected by an addressed post (`room_delivery.py:976-984`). The cross-tree reachability criterion is therefore '**visible in the peer's next digest**', not 'delivered now'."*

### M-14 🟢 — The roster render is front-biased
**Code:** the roster section truncates at member boundaries inside 600 chars (`joined_room_context.py:700-722`) and the order is `joined_at ASC` (`repository.py:759`) ⇒ the **earliest** members are kept and the newest are replaced by `"…+NN more"`; with plain 8-char ids ≈ 55 members fit, with long tag suffixes as few as ~6. The full roster remains available on demand via `room_read` (`tools/room.py:1065`).

> **Amendment — `plan-overview.md` NR-10:**
> *"The per-turn roster render truncates at member boundaries inside 600 chars, keeping the **earliest**-joined members (new joiners are hidden from the block); the complete roster is available on demand via `room_read`. NR-10 bounds **prompt tax only** — it is not a membership bound (R-1 removed that) and not a name-discovery bound."*

### M-15 / M-16 / M-17 🟢 — three precision amendments
- **M-15** → `plan-overview.md` Phase 7: *"add an **INSERT-site pin**: the only `Instance(` constructor reachable in production is `instance_lifecycle.py:5950`; a new one must be classified in the census or the guard fails."*
- **M-16** → `design-decisions.md` §Q3.1 (after the house-precedent sentence): *"The nest roster is governed by the **stricter** of (terminal-status reclaim on every auto-join, 7-day activity prune). The two predicates disagree in both directions: a just-completed instance (fresh `updated_at`) is kept by the prune but removed by the next spawn's reclaim; a non-terminal instance stale 8 days is removed by the prune and kept by the reclaim. The prune alone does not determine membership."*
- **M-17** → `design-decisions.md` §Q2.1: *"Hook #5 (`spawn_councilor`) **cannot carry `ari`** — the councilor must be in the governor's `team_members` (`agents/governor/meta.json`: developer, coder, wanderer, explorer, doc-writer, reviewer, worker). It is **not** a coverage contributor for the nest room; keep it in the census for the guard's sake, and say so."*

---

## 5. BLIND SPOTS — what the plan does not see at all

### M-1 🔴 — Nest-room membership is INSERT-only; a pruned member can never re-join
**Plan text:** `design-decisions.md` S11 — *"if an ACTIVE membership row for `(room_id, instance_id)` already exists, no second insert"*; `:237`/`:362` — *"the instance re-joins at its next spawn"*; *"a pruned Ari is addressed by nobody until it re-joins."*
**Code (verified):** `join_room_in_session` builds a **new** `ChatRoomMember(... state=ACTIVE)` and `session.add(row)` — **no existing-row check, no re-activation** (`membership.py:356-374`, confirmed at HEAD). The composite PK is `(room_id, instance_id)` (`models.py:277-300`, confirmed) ⇒ a re-INSERT over a `LEFT` row collides; the collision is re-typed to a base `RoomError` (`repository.py:266-273`, confirmed) ⇒ swallowed as `skipped (IntegrityError)`. The **only** UNIQUE is `(room_id, member_name)` — so the collision is *not* classified as a name collision. `leave_room` sets `state='left'` (`membership.py:511`, confirmed) and **no site in `daemon/repositories/room/` ever flips a row back to `active`** (grep: one hit, a docstring at `repository.py:1788`).
**Reachable trigger:** the lane's own prune writes a `LEFT` row; the orphan-recovery job re-spawns **the same `instance_id`** (`job_processor.py:1296` — `instance_id=proc_job.instance_id`) while the old membership row survives (no FK on `chatroom_members.instance_id`) ⇒ hook #1 fires ⇒ PK collision ⇒ **that Ari is excluded from the nest room for good**.
**Assessment:** S11 protects the ACTIVE case only. The **LEFT** case — the prune's own output — is uncovered, and the plan's recovery sentence is doubly wrong (a spawn joins a different id; the pruned id's re-entry is structurally impossible).

> **Amendment — `design-decisions.md` §Q2.3 S11 (replace the sentence) and §Q3.1:**
> *"The idempotent membership step must be a **three-state upsert**: **ACTIVE** → short-circuit (return the existing `member_name`, no write); **LEFT** → **re-activate in place** (`state='active'`, `role='child'` unless the instance is the convener, `joined_at` refreshed, `last_read_seq`/`last_delivered_seq` preserved); **absent** → INSERT. A composite-PK collision must be **unreachable as a skip outcome**."*
> *"§Q3.1 add: the prune's LEFT rows are **re-joinable** — the prune must not retire a row the join path cannot revive."*

### M-2 🔴 — The population that never spawns has no join path; "predefined" ≠ "lazy at first spawn"
**Plan text:** `plan-overview.md:46` — *"EVERY ari instance auto-joins it"*; `design-decisions.md` §Q2.1 — the 5 hook sites, unchanged.
**Code (verified):** `daemon/services/instance_messaging.py` contains **zero** `auto_join`/`joined_room` references (grep count = 0, confirmed) ⇒ a COMPLETED/TERMINATED instance **revived by `send_message`** never re-enters the room; `manager.py:12790-12796` (`_revive_terminal_instance`) only flips status and `last_activity_at`. All five hooks are **spawn-shaped** (they join the *new* instance's id). `migration-and-rollback.md` §2.2 retires the 17 legacy rows by closing them and inserts **no** membership; phases 0–8 contain **no bootstrap leg**.
**Assessment — three populations are excluded, and the first is the reason the lane exists:**
1. **The live Ari root that already exists at promote.** It will never spawn again ⇒ it keeps a row in its **closed** per-tree room and has no row in the nest room ⇒ **spec point 2 is false for exactly the instance the lane is for.**
2. **Any Ari revived from terminal** (`send_message` → COMPLETED → RUNNING, same id).
3. **Any Ari the lane's own prune has set to `LEFT`** (M-1 — permanently, today).
Compounding this: the nest room **does not exist at all** between promote-boot and the first Ari spawn (materialization is lazy), so "predefined" is not yet true.

> **Amendment — `design-decisions.md`, new §Q2.9 "The population that never spawns" (cross-ref §Q2.1, §Q3.2) + `plan-overview.md` Phase 1/3:**
> *"**§Q2.9 — Nest-room membership is populated at spawn time only, so the lane MUST ship the other two entry paths:**
> **(a) BOOT-TIME MATERIALISATION.** The nest room is **predefined** (Emperor spec point 1) ⇒ it must be materialized **deterministically at manager startup**, not lazily at the first Ari spawn: after the repositories are live and before the first dispatch, materialize under the pinned PK (idempotent; the loser path is S14). This removes the window in which the nest does not exist and gives the backfill its natural home.
> **(b) ADOPTION OF THE LIVE POPULATION.** At that same boot-time materialisation, adopt every live ari instance — every `instances` row with `agent_id='ari'` and a non-terminal status — into the room.
> **(c) RE-ARM ON REVIVE.** The revive path (`send_message` → terminal instance → RUNNING) re-enters the auto-join, so a revived Ari rejoins.
> **Acceptance gate:** after the backfill, `COUNT(active members of the nest room) == COUNT(live ari instances)`."*
>
> **⚠ The adoption MUST be a Python-side sweep, not a SQL migration DML.** A `INSERT … SELECT` backfill (as proposed in one lane's draft amendment) **cannot** mint collision-free member names: the names come from `short_id_member_name` (8→12→16 ladder, `joined_room_context.py:154-160`) and `resolve_member_name`'s tier-4 suffix registry (`membership.py:361`), both Python-side, and the room carries `UNIQUE(room_id, member_name)`. The backfill must reuse the **real join path** so the constraints, the naming registry and the `room_join` event are identical to an organic join.

### M-4 🔴 — A stale owner with no successor deadlocks self-promotion
**Plan text:** `design-decisions.md` S13 — self-promotion fires *"if the room has no ACTIVE owner membership row"*; C-5 — *"if no ACTIVE member qualifies, the room is left without an ACTIVE owner; the next Ari to arrive self-promotes."*
**Code (verified):** `leave_room` refuses the owner **before any state write** — `if member.role == RoomMemberRole.OWNER.value: raise RoomLeaveOwnerError` (`membership.py:503-508`, confirmed). The only demotion path is the plan's own `handover_room_ownership`, which **requires a successor**. No other writer of `chatroom_members.role` / `chatrooms.owner_instance_id` exists.
**Assessment:** a single-member room whose owner's instance goes terminal (or stale with no other member) ⇒ the sweep cannot `leave_room` the owner, handover has no successor ⇒ **the owner row stays `state='active', role='owner'` forever** ⇒ S13's precondition ("no ACTIVE owner row") is **unreachable** ⇒ even a newly arriving Ari joins as `child` under a dead convener. Every owner-gated path then fails closed for everyone (`tools/room.py:1209-1216`, `:1317-1325`), terminal-outcome proposals keep parking on the dead owner (`room_delivery.py:503`, `:737`, `:909`, `:1439`), and the SSE room channel rides a dead stream (`routers/messages.py:1040-1053`). **C-5 asserts a state that no code path produces.**

> **Amendment — `design-decisions.md` §4.2 (C-2/C-4/C-5) and §Q2.3 S13:**
> *"Define owner **eligibility** = ACTIVE row ∧ non-terminal instance ∧ fresh activity. When the owner is ineligible and **no eligible successor exists**, the sweep **demotes the owner row directly** (`role='child'` UPDATE — **not** `leave_room`, which refuses the role), leaving no owner row so S13 can fire; equivalently widen S13's precondition to 'no ACTIVE owner row whose instance is eligible' with demote-then-promote inside its locked transaction. **Pin with a test:** one stale owner, no successor → after one sweep + one join, the joiner is the owner."*

---

## 6. Is the plan's acceptance test architecturally sufficient?

> **The plan's criterion:** two Ari instances under two different tree roots reach each other through the one room; on BASE, **A-2 must fail** (`acceptance-test.md` §4.3, `:80`).

### Verdict — **NO, not sufficient to prove the fix. It IS sufficient to prove the scope re-scoping, and its non-vacuity rule must be kept.**

**What it does prove (and proves well):**
- The **one-room invariant** (A-4/A-5): exactly one `system_kind='ari_room'` row, under the pinned id, with the sentinel scope.
- The **cross-tree read** (A-2): a different-tree peer reads A's post through the **real** tool bodies against a **real** file-backed SQLite — with the `MagicMock` manager carrying a real `RoomChatService` and a real instance repository.
- **Non-vacuity:** BASE fails A-2 for a *code-verified* reason (the room materializes per tree today), which is the right rule and should be kept verbatim.
- The **membership and owner shape** (A-6/A-7/A-8).

**Why it is not sufficient — six concrete gaps:**

| # | Gap | Consequence |
|---|---|---|
| 1 | **It bypasses all five hooks.** It calls `maybe_auto_join_tree_room` **directly**. | A lane that hooked **nothing** would still pass A-1…A-8. The test proves the *helper*, never the *wiring* — which is the whole of spec point 2's delivery mechanism. |
| 2 | **The pinned-PK collision is never exercised.** G-2 counts rows after two *sequential* joins. | The uniqueness guarantee the plan rests on (`design-decisions.md:73`) is **untested** — and M-3 shows the loser path does not exist. |
| 3 | **No population.** No pre-existing instance, no revive, no prune→rejoin. | M-1 and M-2 are invisible: A-6 ("exactly two ACTIVE membership rows") passes in a world where the hook never fires and the live Ari never joins. |
| 4 | **A-7 and G-4 are mutually inconsistent with C-3.** The fixture's convener is a **child**; `root-x` is a non-member ancestor and **can read** the room (`repository.py:842-863`). | G-4's blanket "a non-member cannot read → `room-not-found`" is **false for the fixture's own shape** — a guard written as specified fails against the plan's own fixture. |
| 5 | **No addressing at all.** A-1…A-8 never post `addressed_to:` or `tag:`. | §4.6 / Q5's short-id and tag claims — a whole focus area of the commission — are **entirely untested**, including M-13's digest-only semantics. |
| 6 | **No lifecycle, no concurrency, no boot.** | The prune, the GC immunity, the handover, the prune/join race, the first-boot window, and the migration's "nest room absent" case are all outside the run. |

**Recommended additions — six named guards for `acceptance-test.md` §6 (each cheap; each fails loudly today):**

| # | Guard | Assertion | Catches |
|---|---|---|---|
| **G-12** | **spawn-path coverage** | a real `manager.spawn_instance(..., agent_id="ari")` ⇒ an ACTIVE membership row in the nest room (not a direct helper call) | gap 1 |
| **G-13** | **backfill** | a pre-existing live ari row ⇒ joined **without any spawn** | M-2 |
| **G-14** | **revive** | COMPLETED → `send_message` ⇒ re-joined | M-2 |
| **G-15** | **LEFT-row re-join** | prune, then re-join ⇒ **one** ACTIVE row, no `IntegrityError`, no `skipped` stamp | M-1 |
| **G-16** | **pinned-PK loser** | two concurrent materialisations ⇒ **exactly one row** and the **loser joins** (no `skipped` stamp) | M-3 |
| **G-17** | **name + tag addressing** | A addresses B by B's short id in another tree ⇒ outcome `injected`/`digest_only` (M-13); two tag carriers + the author ⇒ the author is excluded | gaps 5, M-13 |

Plus two edits to the existing text: **A-7** must either seed the convener as a **root** (restoring C-3's headline claim) or its comment must state the child-convener fallback; **G-4** must use an instance **outside** the owner-ancestry chain (M-8).

---

## 7. The premise that must be rewritten

One sentence in the plan is load-bearing and false, and it is load-bearing *because it justifies not building the re-entry path*:

> `design-decisions.md:237` — *"the failure mode is benign: the instance re-joins at its next spawn."*

**Rewritten:** *"the failure mode is benign **only if** a re-entry path exists. As of HEAD there is none: membership is INSERT-only (a `LEFT` row collides on the composite PK and the collision is re-typed to a base `RoomError`), the auto-join runs only at spawn, and the revive path has no join. Therefore the lane must ship (i) a three-state membership upsert (M-1), (ii) a boot-time materialisation + adoption of the live population (M-2), and (iii) a revive re-arm (M-2) — or the 7-day prune becomes a **one-way door** that silently removes Aries from the nest forever."*

---

## 8. Amendment index (where each amendment lands)

| Plan file | Section | Amendments |
|---|---|---|
| `design-decisions.md` | §Q1.2(b) | M-7 |
| `design-decisions.md` | §Q1.2(c) | M-10 |
| `design-decisions.md` | §Q2.1 | M-17 |
| `design-decisions.md` | §Q2.3 (S3, S11, new S14) | M-3, M-7, M-1 |
| `design-decisions.md` | §Q2.5 | M-11 |
| `design-decisions.md` | §Q2.9 (**new**) | **M-2** |
| `design-decisions.md` | §Q3.1 | M-1, M-16 |
| `design-decisions.md` | §Q3.2 | M-6 |
| `design-decisions.md` | §Q3.3 | M-5 |
| `design-decisions.md` | §4.2 (C-2/C-3/C-4/C-5) | M-4, M-8 |
| `plan-overview.md` | Phase 1 / Phase 3 (new task) | **M-2** (boot-time materialisation + adoption) |
| `plan-overview.md` | Phase 4 (T-4.3) | M-5, M-6 |
| `plan-overview.md` | §4.6 | M-13 |
| `plan-overview.md` | §8 (NR-10) | M-14 |
| `plan-overview.md` | Phase 7 | M-15 |
| `plan-overview.md` | §7 (new risk rows) | M-1, M-2, M-3, M-4 (each as a numbered risk with the amendment as its mitigation) |
| `migration-and-rollback.md` | §3.2 / §5 / §8 | M-10, M-9 |
| `acceptance-test.md` | §4.3 (A-7), §6 (G-4 + G-12…G-17) | M-8, M-1, M-2, M-3, M-13 |

---

## 9. Trade-offs at the three open design choices

The evidence changes the recommendation at three points where the plan locked an option. Each is a real fork; my recommendation is given with the axis that decides it.

### T-1 — Materialization: lazy at first spawn (plan) vs. boot-time (recommended)

| Option | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A. Lazy (plan as written)** | Low — no boot wiring | Low — the room does not exist until an Ari spawns; every non-spawning consumer sees "no room" | Medium — a room that appears and disappears with traffic is hard to reason about | **High** — spec point 2 is false for the live population (M-2) and the nest is not "predefined" | Low | |
| **B. Boot-time, idempotent, pinned PK (recommended)** | Medium — one startup step + an adoption sweep | High — the room always exists; adoption is a bounded one-shot | High — "the nest room exists" becomes an invariant, not an event | Low — S14 covers the loser | Medium — one startup task | ✅ **Recommended** — B is the only option under which spec point 1 ("predefined") and spec point 2 ("every Ari") are simultaneously true |

### T-2 — Pruned membership: `LEFT` + re-activate (recommended) vs. delete the row

| Option | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A. `LEFT` + re-activate in place (recommended)** | Medium — a three-state upsert | High — LEFT rows are free against the cap (`membership.py:282-295`) | High — preserves the cursor history and the audit trail; `leave_room` semantics stay uniform | Low — the re-activate path is a named, testable state transition | Low | ✅ **Recommended** |
| **B. DELETE the membership row on prune** | Low — no upsert needed | Medium — unbounded row churn in the membership table; the naming registry loses its history | Low — the tier-4 name suffix could be re-minted to a different member | Medium — deleting a row is a destructive act inside a lane whose whole posture is "membership only, never delete" | Low | Rejected — it converts a state transition into a deletion and re-opens the collision question the tier-4 registry exists to close |

### T-3 — Pinned-PK safety: re-read-and-join (recommended) vs. a non-evictable lock vs. a DB advisory lock

| Option | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A. S14 — on a create failure, re-read the pinned id and continue** | Low — one branch in the existing helper | High — works across processes without new infrastructure | High — the recovery is explicit, typed and testable | Low — the PK still guarantees **at most one** room; S14 guarantees the **loser joins** | Negligible | ✅ **Recommended** |
| **B. Pin the materialization lock outside the LRU registry** | Low — one attribute | Medium — still per-process only | Medium — a bespoke lock to maintain | Medium — does not help across processes; eviction solved, cross-process still open | Negligible | Adopt **in addition** to A (defence in depth), not instead of it |
| **C. DB advisory lock** | High — new cross-dialect primitive, PG + SQLite | High | Low — a bespoke distributed-lock idiom in a codebase that has none | Medium — new failure modes (lock timeouts, connection loss) | Medium | Rejected for v1 — the pinned PK + S14 already makes double-materialization **detectable and recoverable** |

---

## 10. Decisions pending (leader) and the limits of this review

### Decisions for the leader
1. **Adopt boot-time materialisation + adoption of the live population (T-1, M-2)?** This is the one change that alters the plan's phase shape (a new startup task) and it is the precondition for spec point 2 being true. *If declined, the lane must instead state explicitly that the nest room is materialized at the first Ari spawn and that pre-existing Aries join at their next spawn — i.e. that spec point 2 holds only for the spawned population.*
2. **Acknowledge the plan's re-entry premise as rewritten (§7).** The prune is a one-way door until M-1's three-state upsert lands.
3. **Choose the rollback stance for the nest room (M-9):** delete the nest room row explicitly in R-2 (child-first), or accept and disclose that the message log is at risk in the rollback window.

*Everything else in this document is an architecturally-determined amendment and is delivered, not deferred.*

### What this review did **not** verify
- The **live** count of 17 legacy rows and the real member counts of the nest (no database access; the 17 is the plan's measured figure, carried forward unverified).
- The **PG mirror's** byte-identity on a real PG instance (the mirror's text is specified; only its SQLite/PG equivalence was reasoned, not executed).
- The FE's room-browser rendering was checked for `tree_root_id` **rendering** only; a full FE pass was out of scope.
- The **exact manager startup seam** for the boot-time materialisation is left to the implementer (the plan must name the seam, not this document).
- No test, build, migration or git command was run; nothing outside this file was written.

### Citations personally re-read by the architect (all at HEAD `d9db17884`)
`daemon/repositories/room/membership.py` :503-508 (owner refusal) · :511 (`state='left'`) · :356-374 (blind INSERT) — `daemon/repositories/room/models.py` :277-300 (composite PK + `UNIQUE(room_id, member_name)`) — `daemon/repositories/room/repository.py` :266-273 (integrity re-typing) · :842-863 (owner-ancestry chain) — `daemon/repositories/room/service.py` :101, :160-186 (LRU lock, oldest-eviction) — `daemon/services/joined_room_context.py` :285-287, :319-331 (IntegrityError → skip) — `daemon/services/room_gc.py` :120-121 (`_parse_iso` string-only) — `daemon/services/room_delivery.py` :976-978 (digest-only) — `daemon/services/instance_messaging.py` (0 auto-join hits, grep -c).

---

**Confidence: HIGH** for every 🔴 and 🟡 finding in §4/§5 (each re-read at HEAD). **MEDIUM** for the 🟢 items (advisory). The recommendation would change only if the room domain's membership write path turns out to have a LEFT→ACTIVE re-activation outside `daemon/repositories/room/` — the grep in §5/M-1 covered that package, and the hook sites do not write membership rows.
