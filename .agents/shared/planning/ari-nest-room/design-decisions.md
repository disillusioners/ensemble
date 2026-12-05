# Design Decisions — The Nest-Wide Ari Room (Q1–Q5 + the owner strategy)

**Lane:** `/home/nea/ensemble-src-wt-ari-nest-room` · branch `feature/ari-nest-room` · worktree HEAD `2ff135c74dd4f9fd120f0dfca7c192b317226058` (one commit above `d9db17884cb…`; that commit touches two prompt-versioning test files only — **no plan-cited seam differs**; see §11).
**Status:** PLANNING ONLY. This file is the **design authority** for `ari-nest-room`; the master plan (`plan-overview.md`) and the migration/acceptance files cite it and never re-decide it.
**Supersedes:** `ari-room/decisions.md` D-AR-1's per-tree clauses (owner = tree root; lazy materialization per tree root) and `docs/guidelines/guideline-ari-room.md:37` (the tree-scoping ruling). Per `ari-room/decisions.md:225`, the authority text is superseded **first**, then the code.

Every `file:line` is at HEAD `d9db17884` unless stated. Research citations are passed through from the staged explorer reports in this directory.

---

## Leader rulings — 2026-12-04

Recorded **as issued** by the leader, 2026-12-04. These are rulings, not proposals: the body below is annotated where they land (`(RULED 2026-12-04 — R-1)` / `(RULED 2026-12-04 — R-2)` / `(ACCEPTED DEFAULT 2026-12-04 — dN)`), and nothing is renumbered by this block. The ruling text is authoritative — it is recorded, not re-derived.

| ID | Ruling (as issued) | Ground (as issued) | Recorded at |
|---|---|---|---|
| **R-1** (room cap) | **EXEMPT** the nest room from `ROOM_MAX_MEMBERS=16`; ari membership is **unbounded**, bounded instead by the 7-day prune. The alternative (a dedicated larger cap) is **REJECTED** — it re-introduces a silent-drop ceiling. The exemption must be **identity-scoped** (nest room only), **not marker-scoped**. | The Emperor's spec point 2 says **EVERY** ari instance auto-joins it — a 16-cap would silently drop the 17th Ari, which is tonight's defect at scale. | §Q2.4; implemented at Phase 2 (T-2.3) |
| **R-2** (close lever) | The nest room is **NOT closable in v1**. No close lever ships. A future operator lever requires its own commission and either a non-pinned room id or an explicit purge-and-rematerialise path — recorded as **Future F-1**, not an open question. | "predefined" + "stable identity across daemon restarts and instance churn". | §4.3 (the `room_close` row) |
| **d1** (sweep interval) | **24 h** sweep interval | accepted as stated | §Q3.3 |
| **d2** (legacy disposition) | Retire the 17 legacy per-tree rows by **state transition (close, not delete)** | accepted as stated | §5; `migration-and-rollback.md` §2.2 |
| **d3** (activity predicate) | Activity = **union**(`last_activity_at`, `updated_at`, `task.last_heartbeat_at`); prune **only when ALL are stale** | accepted as stated | §Q3.2 |
| **d4** (owner-ancestry read leg) | The owner-ancestry read leg is **unchanged and never widened** (pre-existing; empty for a root/ownerless nest room) | accepted as stated | §4.2 (rule C-3) |

### Architecture review adjudication — 2026-12-04

The architecture review (`architecture-recommendation.md`, 2026-12-04) produced **17 amendments — M-1..M-17, ALL ACCEPTED by the leader** — plus **three pending decisions**, now RULED. The three rulings are recorded **as issued**; every amendment has a concrete landing site annotated inline (`(M-n)`) and the authoritative landing map is `architecture-recommendation.md` §8.

**Ruling T-1/M-2 — RULED: ADOPT boot-time materialisation + adoption of the live population.** Ground: "predefined" (spec 1) means the room exists independent of any spawn; "EVERY ari instance auto-joins it" (spec 2) includes the population alive at promote time. The alternative (materialize at first Ari spawn; pre-existing Aries join at next spawn) violates both readings and is **rejected as the unconditional mechanism; retained as the empty-nest fallback per C-1** (i.e. it is exactly the path the boot pass falls back to when **zero** eligible ari exist at boot — see §Q2.9(a)). The backfill is a Python-side sweep (member names come from the 8→12→16 ladder + tier-4 suffix registry; INSERT…SELECT would violate UNIQUE(room_id, member_name)) — never SQL DML.
→ Lands at **§Q2.9** (new) + `plan-overview.md` **T-3.6** (boot-time materialisation) / **T-3.7** (adoption of the live population) / **T-3.8** (revive re-arm).

**Ruling M-1 — RULED: ADOPT the three-state membership upsert (absent→insert active; LEFT→flip to active; active→no-op).** The 7-day prune must NOT be a one-way door; re-entry (revive, next spawn, backfill) must work. This supersedes the plan's "re-joins at next spawn" premise — the premise is rewritten accordingly (see §Q3.1 / the rewritten premise below).
→ Lands at **§Q2.3 S11** (the upsert) + **§Q3.1** (the rewrite + "the prune's LEFT rows are re-joinable").

**Ruling M-9 — RULED: the rollback procedure (migration-and-rollback.md §5) gains an explicit child-first delete of the nest room row (messages → memberships → room) as an R-2 step, with an explicit disclosure that messages posted to the nest room during the rolled-back window are lost (FIX-LOSS, house doctrine).** An unmanaged zombie room in the old binary is worse than honest message loss.
→ Lands at `migration-and-rollback.md` **§5 (R-2)** + **§8**.

### Council review adjudication — 2026-12-04

The council review returned **2 Critical · 15 Warnings · 15 Advisories**; all are **ACCEPTED** and folded. The two Criticals are **RULED as issued**:

**Ruling C-1 — boot materialisation owner subject: RULED (a) owner-first / conditional creation. NO placeholder owner. §4.4 STANDS UNAMENDED.**
Ground: (1) §4.4's rationale (no room whose owner row is a non-instance — "nobody can close, no proposals delivered, SSE channel pointing at nothing") is a leader-recorded ruling; a placeholder would amend it AND require a GC-immunity window, guards for the five §4.1 owner-gated paths, and a heal-on-first-join path — all of it existing only to cover the edge case of zero live ari at boot. (2) Spec 1's "stable identity across daemon restarts and instance churn" is carried by the **PINNED room_id**, not by physical row existence — the row is re-materializable at any time and the identity never changes. (3) Spec 2 still holds under (a): every ari instance auto-joins the room; when none exist there is nothing to join, and the FIRST ari to spawn materialises and joins it. (4) Simplest-that-works: no phantom owner, no §4.4 amendment, no immunity window, no owner-gated-path guards.
**Accordingly:** T-3.6's acceptance becomes "the pinned room row exists **iff ≥ 1 eligible (real, non-terminal) ari instance at boot**"; **NA-4 (ANNOTATION — the recorded wording above is NOT edited):** the post-condition is corrected by NB-8 at `plan-overview.md` §6 **T-3.6** — the row **PERSISTS across boots**; the pass **creates** it only when it does not already exist **and** ≥ 1 eligible ari instance exists — and §8's criterion 2 words it correctly; the boot pass logs `no-eligible-convener` when zero eligible ari exist; the **spawn path is the documented fallback and is specified explicitly** (materialise + join at the first ari spawn, via the existing hook + S14); **T-5.1's identity-scoped GC immunity keeps the row alive once created**, so the only absence window is the empty-nest case. **§4.4 was NOT amended.**
→ Lands at **§Q2.9(a)** (rewritten) + `plan-overview.md` T-3.6 + §4.4 (unchanged).

> **As amended by C-2 / R-C (round 2) — annotation, the leader's recorded text above is NOT edited:** the eligibility predicate is **non-terminal AND FRESH(i)** — the **ONE** predicate of **§Q3.2** (the exact **negation** of the prune condition, computed from the same normalised signals per **M-6 / T-4.8**) — and it is the **same** predicate in **every** consumer: the boot convener (T-3.6), the boot adoption (T-3.7) and the owner eligibility (the owner-strategy **C-4 (owner)**).

**Ruling C-2 — boot adoption re-adds pruned members: RULED: adopt the M-16 predicate — T-3.7 adopts only instances that are non-terminal AND fresh** (the §Q3.2 union-activity predicate, normalised per M-6/T-4.8); a stale-but-alive ari pruned by the 7-day sweep is **NOT** re-adopted at the next boot. T-3.7's gate becomes `COUNT(active members) == COUNT(non-terminal AND fresh ari instances)`. **ORDERING IS PART OF THE FIX: T-4.2 and T-4.8 must precede T-3.7.**
→ Lands at **§Q2.9(b)** + `plan-overview.md` T-3.7 (gate + ordering).

**LEADER RULING 2026-12-04 (B2 — boot-convener SELECTION + DISPLACEMENT; recorded as issued):** *"SELECTION at boot, in order: (1) prefer an eligible ari instance that is a TREE ROOT (a root has no ancestors ⇒ the owner-ancestry read leg stays empty ⇒ no non-ari ancestor can read the ari-only room); (2) tie-break by created_at, then instance_id; (3) if no root is eligible, the earliest-created eligible ari (possibly a child) — with the owner-ancestry read-leg widening DISCLOSED and guarded per M-8. DISPLACEMENT: a healthy convener is NEVER displaced by a later-arriving root. Ownership changes only on ineligibility (the S13 self-promotion path). Ground: stability — ownership flapping creates races and churn, and the child-convener read widening is a disclosed, guarded residual (a pre-existing read-leg behaviour), not a membership violation. Record this as a dated leader ruling; it resolves the §4.4 contradiction ('preferring a tree root' vs 'recomputed only on ineligibility') — BOTH are now true in their respective roles: root-preference at selection, no displacement while healthy."* → **B2's landing: the SELECTION rule in §Q2.9(a) and in the owner-strategy table (C-1/C-2/C-3), the NO-DISPLACEMENT rule in C-3 and in `plan-overview.md` §4.4 items 1–3 and T-3.6, and the child-convener read widening DISCLOSED (C-2/C-3).**

**Ruling M-10 (final; council warning W-3) — RULED: pin remedy (iii) — OR the exclusions** (a pinned-id row whose `system_kind <> 'ari_room'` is retired; **self-healing, idempotent, no operator action**). The three-option menu collapses to (iii).
→ Lands at §Q1.2(c) + `migration-and-rollback.md` §3.2 (the amended predicate) + `plan-overview.md` §9 item 10 ("DECIDED: option (iii)").

> **F-13 — SUPERSEDED by the round-2 ruling R-A (2026-12-04).** The two lines above are the leader's **recorded ruling as issued** and are **NOT edited**. R-A replaced the mechanism with remedy **(a)** — an **identity-scoped child-first self-heal** with **two sub-arms** — instead of remedy (iii). The landing is `migration-and-rollback.md` §3.2 (**UP branch 1** = the retirement, **branch 2** = the **child-first DELETE trio** — leader ruling **B1**, quoted there — and **branch 3** = the re-open sub-arm), §3.4 (the DOWN's **re-close** clause for sub-arm (ii), with the **unrecoverable original `closed_at`** disclosed), §4 (the **byte-identical** PG mirror of all three branches), and `plan-overview.md` §9 item 10 (as amended by R-A).

---

## 0. The shape of the substrate (what the code already gives us)

Five facts determine every answer below.

| # | Fact | Evidence |
|---|---|---|
| S-1 | `chatrooms` columns: `room_id` (TEXT PK), `name`, `tree_root_id` (**NOT NULL**), `owner_instance_id` (**NOT NULL**), `state`, `closed_at`, `last_post_at`, `message_count`, `created_at`, `updated_at`, `system_kind` (nullable). **No UNIQUE on `name`.** | `daemon/repositories/room/models.py:193-271`; `daemon/migrations/versions/20261115_080000_create_chatroom_tables.sql:84-95`; `.agents/tester/RESULTS/2026-11-15-group-chat-p1-tester-gate.md:29` |
| S-2 | The tree scope is enforced at **JOIN ADMISSION ONLY** — conjunct 3 of `validate_room_join`. The read predicate is membership ∪ owner-ancestry and never looks at `tree_root_id`. | `daemon/repositories/room/membership.py:275-281`; `daemon/repositories/room/repository.py:382-391`, `:865-911` |
| S-3 | `chatroom_members` has **no `tree_root_id` column** and **no FK on `instance_id`** — a membership row is structurally tree-agnostic, and an instance whose row is deleted leaves an orphaned membership row. | `daemon/repositories/room/models.py:304-323`; `research-findings-autojoin-gc.md` §7 |
| S-4 | Room ids are minted by `uuid4()` — but `create_room` accepts an **explicit `room_id`** (`rid = room_id or _new_room_id()`). No agent-facing tool accepts a room id (the room PK is not an input to any verb). | `daemon/repositories/room/repository.py:149-150`, `:501`, `:522`; `daemon/tools/room.py:540` (`room_create(name, member_name)`) |
| S-5 | The system-room marker already exists: `chatrooms.system_kind = 'ari_room'`, with a machinery-only resolution pair `get_system_room(tree_root_id, …)` / `find_system_room_any_owner(tree_root_id, …)`, a reserved name, and a per-tree auto-join helper. | `daemon/services/joined_room_context.py:130-133`, `:191-476`; `daemon/repositories/room/repository.py:704-735`; `daemon/tools/room.py:549-554` |

**The consequence that shapes everything:** the change is a **re-scoping**, not a rebuild. The read/write paths (`room_post`, `room_read`, `room_set_working_tags`, delivery) are already membership-scoped and tree-agnostic (`research-findings-rooms-core.md` §4, §5). The work is concentrated in **four places**: the system-room resolution, the admission predicate, the auto-join helper, and the GC.

---

## Q1. Where the singleton row lives and how it survives a tree-root change

### Q1.1 The problem, restated

Three binding facts collide:

- `chatrooms.tree_root_id` and `owner_instance_id` are **NOT NULL** with **no nest sentinel** (`models.py:217-231`; `20261115_080000…sql:87-88`).
- `create_room` accepts an explicit `room_id` (`repository.py:501`, `:522`).
- The system marker exists (`models.py:267-271`), but `chatrooms.name` has **NO UNIQUE constraint**, so a lookup by `(system_kind, name)` alone needs a deterministic tie-break (the existing one is `created_at DESC, room_id ASC`, `repository.py:714`, `:730`).
- **Every job/schedule fire is its own tree root** (`parent_id NULL` → `daemon/repositories/instance/repository.py:840-858`), so per-tree scoping can never converge on one room.

### Q1.2 Decision

**(a) SCOPE VALUE — a daemon-wide sentinel stored in `tree_root_id`.**

`NEST_SCOPE_ID = "__nest__"` is a **NEW constant** (same Phase-1 constants home) written to `chatrooms.tree_root_id` for the nest room. It is not a valid instance id (instance ids are UUIDs), so it can never collide with a real tree root.

*Why the sentinel rather than a new scope column:*

| Option | Verdict | Why |
|---|---|---|
| **NA-4 (corroborated by the approver at the repository)** | **The substrate fits with no schema change** | The sentinel value lives in `chatrooms.tree_root_id` (`TEXT NOT NULL`, `daemon/repositories/room/models.py:217-223`) ⇒ **no schema change, no `PINNED_COLUMNS` churn, no model lockstep, no `ALTER TABLE` PG mirror**. `create_room` accepts an **explicit** `room_id` **and** `system_kind` (`daemon/repositories/room/repository.py:493-502`, `:522` — `rid = room_id or _new_room_id()`) ⇒ the **primary key carries the singleton guarantee** — the pinned id cannot be duplicated by a racing materialisation. And the two tree-scoped reads Phase 1 deletes have **exactly ONE production caller each** (`get_system_room` → `daemon/services/joined_room_context.py:241`; `find_system_room_any_owner` → `:254`) ⇒ the deletion is **bounded**, with no hidden fan-out. |
| **Sentinel value in the existing column** | **CHOSEN** | Zero schema change ⇒ zero `PINNED_COLUMNS` churn, zero model lockstep, zero `ALTER TABLE` PG mirror, zero old-binary incompatibility (`tree_root_id` stays `TEXT NOT NULL` — `models.py:217-223`). It also **keeps the nest room out of every tree's budgets**: the create-time active-room count (`repository.py:574-588`) and the join-time sibling count (`membership.py:296-311`) both filter `tree_root_id == X`; with the sentinel, the nest room is charged to no tree. And it keeps `list_rooms_for_tree` (`repository.py:1409`) tree-scoped — the tree list stays "rooms of this tree", with the nest room added deliberately in Phase 5.3 rather than by accident. |
| New scope column (`scope_kind` / `scope_id`) | Rejected | A schema change buys nothing the sentinel does not: the marker column already carries "this is a system room", and the sentinel carries "this room is nest-scoped". It costs a migration file, a PG mirror, an exact-ordered column pin (`tests/unit/repositories/test_room_migration_runner_execution.py:88-92`), and a model lockstep — all for a second way to say "nest". |
| Sentinel only (no pinned id) | Rejected | `name` is not unique (`S-1`); two concurrent materializations under the nest-scoped lock could each insert a row, and the tie-break would pick one — leaving **two nest rooms**, which is the defect itself at a smaller scale. The per-tree design had the same exposure and produced 17 rows; a nest-scoped version would produce 2. |

**(b) IDENTITY — a pinned, well-known `room_id`.**

`ARI_ROOM_ID` is a **NEW constant — a fixed UUID** (the literal is **PINNED** at `00000000-0000-4000-8000-000000000001` — **NB-2: the pin wins; the implementer does NOT pick the literal**. The acceptance test's pinned block (`acceptance-test.md` §5) is the single authority: `ARI_ROOM_ID`, `NEST_SCOPE_ID` and `SYSTEM_ROOM_KIND_ARI` there MUST be byte-identical to this module's exports (plan-overview T-1.1 / F-16), and the two change together, in one commit. The literal is UUID-shaped and outside the `uuid4()` space — `S-4`). It is defined once, in the Phase-1 constants home, and it does not exist at HEAD `d9db17884`.

*Why:*

- The **primary key becomes the uniqueness guarantee**. Two materializations race → one `IntegrityError` → the loser re-reads the pinned id. There is exactly one nest room, by construction, not by tie-break.
- The id is **stable across daemon restarts and instance churn** — an agent (or an operator script) can address the room without re-reading it. Today the id is a fresh `uuid4()` per tree, so it is neither stable nor shared.
- It is **un-hijackable**: no agent-facing verb accepts a room id (`S-4`); `room_create` refuses the reserved name `"ari-room"` (`daemon/tools/room.py:549-554`); the marker column is written only by the machinery (`repository.py:545`).
- **Ruling link (RULED 2026-12-04 — R-2):** the pinned identity is what makes the nest room **not closable in v1** — a closed room could never be re-created under a pinned id. See §4.3 (the `room_close` row) and **Future F-1**.
- **M-7 — the lock's real scope.** The materialisation lock is an **in-process `asyncio.Lock` in an LRU registry capped at `MAX_ROOM_LOCKS=1000`** (`daemon/repositories/room/service.py:101` — **NB-7**: `MAX_ROOM_LOCKS = 1000` is at `:101`, and `:99` is a comment — and `:160-186`, `get_room_lock`, whose LRU `popitem(last=False)` is the eviction); a >1000-room key cycle can evict it **while held** (**NA-2**: the eviction site is `daemon/repositories/room/service.py:160-186` — the `daemon/repositories/room/repository.py:212–218` block is the `RoomSeqConflictError` **docstring**, which only *describes* the hazard, and is not the site), and it provides **no cross-process** mutual exclusion. The pinned PK detects the race; it does **not** prevent it ⇒ the **S14** loser path is therefore **load-bearing, not a corner case**. Per the leader's parenthetical: **pin BOTH the materialisation lock AND the nest room's own per-room lock OUTSIDE the evictable registry** (two dedicated lock attributes on `RoomChatService` — the materialisation lock and the nest room's join/append lock; **every other room stays in the LRU registry**) **AND** implement **S14**. A **DB advisory lock is rejected for v1** (review §9 T-3: option **A + B** in addition, option **C** rejected). Lands at `plan-overview.md` **T-3.5** (the pinned lock) and **T-3.2** (S14).

**(c) FINDING IT WITHOUT TREE CONTEXT — a machinery-only read keyed on the pinned id.**

`get_system_room_by_id(room_id, system_kind)` replaces `get_system_room(tree_root_id, …)` (`repository.py:704-719`) and `find_system_room_any_owner(tree_root_id, …)` (`:721-735`).

- The **only production callers** of the two tree-scoped reads are the auto-join (`daemon/services/joined_room_context.py:241`, `:254`) — so replacing them is a clean substitution, not a widening.
- The read stays **machinery-only** (hard constraint 3 of the predecessor, `ari-room/decisions.md:214`): it is never exposed on an agent-facing tool, and it returns only the machinery's own room.
- The "foreign room" branch survives in a stronger form: a row under the pinned id whose `system_kind` is **not** `'ari_room'` is **never adopted** — it is refused (fail-closed) with a stamped skip reason. (This is the P-infinity of the predecessor's "foreign-same-name / foreign-owned" matrix, `ari-room/decisions.md:67-70`, now keyed on the id instead of the name.)
- `room_payload` gains **`system_kind`** (`repository.py:367-379`). It is required by two consumers that cannot work without it: the GC immunity (**§Q2.7 / Phase 5.1** — **A-9**/**NF-W14**, the section number was wrong) and the `room_close` refusal (Phase 5.2). The payload is **additive** — no field is removed or renamed.
- **M-10 — the poisoned pinned-id row.** The machinery read filters `state='active'` **and** `system_kind` (`repository.py:704-719`) ⇒ a row under the pinned id that is closed, or that carries another `system_kind`, is **invisible** to `get_system_room_by_id`; the materialisation then INSERTs the pinned id ⇒ PK collision ⇒ `RoomError` (see **S14**) ⇒ every Ari is stamped `skipped`. The retirement predicate's two exclusions are **AND-ed** (`migration-and-rollback.md` §3.2) ⇒ any row carrying `room_id = ARI_ROOM_ID` is **exempt from retirement whatever its `tree_root_id`** ⇒ the poison is permanent unless a remedy is named. **Remedy (both named, the implementer picks one and pins it):** (i) the **operator remedy** — purge the poisoned row **child-first** (messages → members → room; NO-ACTION FKs) and let the next materialisation re-create the room; or (ii) **re-point the constant** `ARI_ROOM_ID` to a free id; **or** (iii) **OR the exclusions** in the retirement predicate so a pinned-id row with `system_kind <> 'ari_room'` **is** retired (the retirement then re-opens the pinned id for materialisation). **RULED 2026-12-04 (round 2, R-A): remedy (a) — the operator remedy — PLUS a re-open sub-arm.** The remedy is an **identity-scoped self-heal with TWO sub-arms**, covering **both** invisibility modes:
- **(i) FOREIGN `system_kind` squatting on the pinned id (ANY state)** → **child-first DELETE — the SQL TRIO** (`DELETE FROM room_messages` → `DELETE FROM chatroom_members` → `DELETE FROM chatrooms`, **ONE transaction**, identity-scoped to the pinned id; NO-ACTION FKs) — **leader ruling B1**: a `.sql` migration **cannot** call the Python repository method, so the trio **is** the mechanism (it reproduces `purge_room`'s child-first order exactly). The PK is freed and materialisation proceeds. **This arm has NO DOWN inverse BY CONSTRUCTION** (it removes a corrupt/foreign row): the rollback cannot resurrect it, and the "exactly/real inverse" claims in `migration-and-rollback.md` §3.4 are **restated to exclude the self-heal row**, with the irreversibility **disclosed** there.
- **(ii) `ari_room` at the pinned id in a NON-ACTIVE state** (reachable only via an old binary or a manual close — the new binary never closes it per R-2) → **RE-OPEN to active** (clear `closed_at`), **preserving the message log**; **DOWN = re-close** (restore `state='closed'` + the original `closed_at`).
Ground: a closed row keeps the single-column PK and is **invisible to the S14 re-read** (the `state='active'` filter) ⇒ the INSERT collides ⇒ every Ari is skipped **permanently** — the round-1 remedy could never self-heal. Options (ii) re-point and (iii) OR-the-exclusions are recorded as considered-and-not-chosen.


**(d) OWNER — a live Ari instance (the convener).** Full rule in §4 below.

### Q1.3 What survives a tree-root change

The room's scope is the **nest sentinel**, which is **not derived from any instance** — so nothing about it changes when a tree root is created, dies, or is re-parented. The owner pointer is a **live instance id** that the convener rule keeps current (§3). The room id is **pinned**, so nothing about it changes when instances churn. This is the whole answer to "how does it survive a tree-root change": **it no longer depends on one.**

### Q1.4 Rejected alternative, stated once

> *"Keep `tree_root_id` as the scope and add a `nest_scope` boolean."* — Rejected: it keeps the row inside the tree-scoped query set, so every tree-scoped budget/list query has to special-case it, and the "which room is the nest room" question still needs the pinned id to be answerable without a tree context. The sentinel + pinned id answers it with one value and one read.

---

## Q2. How auto-join resolves the nest room at spawn — across BOTH spawn paths

### Q2.1 The spawn surfaces (and why no new hook site is needed)

| Surface | Auto-join today | After this change |
|---|---|---|
| `spawn_instance_with_mcp` (the async facade) | hook #1 — `daemon/manager.py:12302-12308` | **unchanged** |
| HTTP source-mapping creation | hook #2 — `daemon/routers/mappings.py:125-131` | **unchanged** |
| Slack thread instance | hook #3 — `daemon/sources/adapters/slack/thread_manager.py:230-236` | **unchanged** |
| `spawn_instance` (agent tool) | hook #4 — `daemon/tools/instance.py:3929-3939` | **unchanged** |
| `spawn_councilor` | hook #5 — `daemon/tools/instance.py:4362-4368` | **unchanged** |
| **Job / task-driven spawn** (`instance_mode=new_instance`) | **covered by hook #1** — all three job spawn sites call `spawn_instance_with_mcp` (`daemon/services/job_processor.py:1296-1304`, `:1402-1410`, `:1683-1694`), whose body carries hook #1 | **unchanged** |
| Message-path job | **no spawn** (`job_processor.py:1679-1681` — "message jobs use the existing instance") ⇒ no auto-join | **unchanged** |
| Governor spawns (`tools/instance.py:4558`, `:4770`) | unhooked; they spawn `agent_id="governor"`, which the ari-only predicate excludes | **unchanged** (still WHITELISTED in the census) |

**Consequence for the census guard** (`tests/unit/tools/test_instance_auto_join.py:195-235`, `assert len(hits) == 9` at `:218`): **the census is NOT re-derived** — this design adds no hook site and moves none. The drift alarm (`:224-228`) stays valid.

**M-17 — hook #5 is not a coverage contributor.** `spawn_councilor` **cannot carry `ari`**: the councilor must be in the governor's `team_members` (`agents/governor/meta.json` — developer, coder, wanderer, explorer, doc-writer, reviewer, worker), so an `ari` councilor is unreachable. Hook #5 is therefore **not** a contributor to the nest room's population; it stays in the census **for the guard's sake** (the census counts sites, not contributors), and that is stated here so nobody reads its presence as coverage.

### Q2.2 The helper that changes

`maybe_auto_join_tree_room(manager, *, instance_id, agent_id)` — `daemon/services/joined_room_context.py:191-476`. The name says "tree room"; it becomes the **nest-room** helper (a rename is optional; the plan keeps the symbol to avoid churn across 5 call sites, and states the rename as a naming-cleanliness follow-up, not a requirement).

### Q2.3 The seams that change, seam by seam

| # | Site (today) | Today | After |
|---|---|---|---|
| S1 | gates `:199-208` | kill-switch + ari-only (spawn-arg) + service/repo presence | **amended (W-1)**: the gate resolves the agent id at **both ends** — `registry.resolve_to_id(agent_id) or agent_id`, falling back to the **DB truth** (`Instance.agent_id`) — and passes the **RESOLVED id** to conjunct 3a, so a spawn with `agent_id="agents/ari"` is never gated by a spelling difference. **NA-4 (ANNOTATION — the recorded wording above is NOT edited):** the resolution is the **THREE-STEP** fallback of §Q2.2/§Q2.3 (:221): (1) `resolve_to_id` → (2) the raw argument → (3) the DB truth (`Instance.agent_id`, a separate row read). The recorded two-step wording above is superseded by that annotation |
| S2 | tree-root resolution `:210-230` | `get_tree_root_id(instance_id)`; **unresolved ⇒ skip** | The tree root is **no longer a scope input**. It is resolved **best-effort for observability only**; an unresolved tree root **no longer skips the join** (the nest room does not depend on the tree). New behaviour: the instance still joins; the skip reason `tree-root-unresolved` is retired from the auto-join's vocabulary (the stamp remains for genuine failures). |
| S3 | materialization lock key `:237` | `f"ari-materialize:{tree_root}"` — one lock **per tree** | `f"ari-materialize:{NEST_SCOPE_ID}"` — **ONE global lock** for ONE global room. **M-7 — the lock's real scope:** an **in-process `asyncio.Lock` in an LRU registry capped at `MAX_ROOM_LOCKS=1000`** (`daemon/repositories/room/service.py:101` — **NB-7** — and `:160-186`, the `get_room_lock` LRU `popitem(last=False)`), evictable **while held** (**NA-2** — the eviction is at `daemon/repositories/room/service.py:160-186`; the `daemon/repositories/room/repository.py:212–218` block is the `RoomSeqConflictError` docstring, not the site), with **no cross-process** exclusion ⇒ **pin BOTH the materialisation lock AND the nest room's own per-room lock OUTSIDE the evictable registry** (two dedicated lock attributes on `RoomChatService`; every other room stays in the registry) **and** implement **S14**; a DB advisory lock is **rejected for v1** |
| S4 | resolution `:240-242` | `get_system_room(tree_root, SYSTEM_ROOM_KIND_ARI, ARI_ROOM_NAME)` | `get_system_room_by_id(ARI_ROOM_ID, SYSTEM_ROOM_KIND_ARI)` |
| S5 | foreign probe `:253-273` | `find_system_room_any_owner(tree_root, …)` → "ignored, never adopted" | A row under the **pinned id** whose `system_kind` is not `'ari_room'` → **ignored, never adopted** (fail-closed; stamped skip `foreign-owned-system-room`) |
| S6 | materialization `:276-283` | `create_room(name=ARI_ROOM_NAME, tree_root_id=tree_root, owner_instance_id=tree_root, owner_member_name="owner", owner_agent_id="ari", system_kind=SYSTEM_ROOM_KIND_ARI)` | `create_room(name=ARI_ROOM_NAME, **room_id=ARI_ROOM_ID**, tree_root_id=NEST_SCOPE_ID, owner_instance_id=<the materialising instance>, owner_member_name="owner", owner_agent_id="ari", system_kind=SYSTEM_ROOM_KIND_ARI)` — the **pinned id** plus the **materialiser as the provisional convener** |
| S7 | owner carve-out `:374-409` | `if instance_id == tree_root:` → return the owner join line | `if instance_id == <the room's current owner>:` → return the owner join line. The "owner" is now the **convener**, not a tree root |
| S8 | member-name fetch `:337-354`, `:410` | the room's existing member names (for the 8→12→16 collision ladder) | **unchanged** — the fetch is already room-scoped (`WHERE room_id == room_id`); the roster is now nest-wide, and the ladder absorbs the wider namespace (Q5.2) |
| S9 | reclaim `:416` → `_reclaim_dead_members` `:517-573` | reclaims missing/terminal members on every attempt | **unchanged** — it now runs against the nest room. It remains the *dead-member* reclaim; the *staleness* prune is Q3's sweep. **NF-C6/NF-W13:** the per-room lock it runs under is the **PINNED nest-room lock accessor** (the dedicated non-evictable attribute of W-4/T-3.5), not the evictable `get_room_lock` registry |
| S10 | admission `:429` | `validate_room_join(room_id=room_id, joiner_tree_root=tree_root)` — passes the **same** tree, so conjunct 3 always passed | `validate_room_join(room_id=room_id, joiner_tree_root=None, joiner_agent_id=<resolved agent id>)` — the **scope-aware, ari-only** conjunct (Q2.5). **W-13:** the nest scope is **derived from the ROOM ROW** inside the predicate (`room.system_kind` / `room.tree_root_id`) — there is **no caller-supplied `joiner_scope` kwarg** and none is trusted |
| S11 | membership insert `:433-440` (`_join_member_sync`) | unconditional insert — `join_room_in_session` builds a NEW `ChatRoomMember(state=ACTIVE)` with **no existing-row check and no re-activation** (`daemon/repositories/room/membership.py:356-374`); the composite PK is `(room_id, instance_id)` (`models.py:304-323`), so a re-INSERT over a **LEFT** row collides and the collision is re-typed to a base `RoomError` (`repository.py:271-275`) — **not** a `RoomJoinError` | **Three-state upsert (M-1)**: **ACTIVE** → short-circuit (return the existing `member_name`, no write); **LEFT** → **re-activate in place** (`state='active'`, `role='child'` unless the instance is the convener, `joined_at` refreshed, `last_read_seq`/`last_delivered_seq` **preserved**); **absent** → INSERT. A composite-PK collision must be **unreachable as a skip outcome**. This also makes the explicit-`join_room` overlap harmless (Q2.6) |
| S12 | notify `:443` | `notify_spawn_join(...)` | **unchanged** (the membership row is already durable; the notify fault is logged) |
| S13 | *(new)* | — | **Convener self-promotion (M-4)**: inside the locked section — the **PINNED nest-room lock accessor** (NF-C6/NF-W13), not the evictable registry — before the join, if the room has **no ACTIVE owner row whose instance is ELIGIBLE** (eligibility = ACTIVE row ∧ non-terminal ∧ **FRESH(i)** — §4.2 C-2 and the one predicate of §Q3.2), the joining instance promotes itself (role + `chatrooms.owner_instance_id`), demote-then-promote inside the **same locked transaction**. When the owner is ineligible and **no eligible successor exists**, the **sweep** calls the **T-3.4a-owned combined membership write** — **the T-3.4a-owned COMBINED membership write `demote_owner_and_leave(room_id, instance_id)`** (NEW, `daemon/repositories/room/membership.py` — the module that owns `leave_room`): ONE `Session`/transaction (the repository's single-Session pattern, `daemon/repositories/room/repository.py:566`/`:664`/`:700`) that **(1) demotes** the owner row (`role='child'`) **and then (2) removes the member** (`state='left'` — the same durable membership write `leave_room` performs, `daemon/repositories/room/membership.py:528`) and commits **ONCE**. **The ordering is forced, and factually correct (NA-8):** the owner refusal keys on the **row's** `role` (`member.role == RoomMemberRole.OWNER.value`, `membership.py:504-508`) — **NOT** on `chatrooms.owner_instance_id` ⇒ demote-first is exactly what unlocks the removal. **The atomicity is forced (leader ruling, 2026-12-04):** `leave_room` opens **its own** `Session` and commits internally (`:492`, `:528`) and the service facade is a plain `asyncio.to_thread` passthrough (`daemon/repositories/room/service.py:396-411`) ⇒ demote-then-`leave_room` would be **TWO transactions**, and the demote would commit even if the removal then failed. **`leave_room` is UNCHANGED** (its "No change" pin holds) — the combined write neither modifies nor calls it. — so the room is left with **no ACTIVE owner row** and the stale owner has **left the room** (`state='left'`), and S13 can fire on the next join. (**B1-residue / B1-atomicity** — the demote-only mechanism that used to stand here is **removed**.) Pin: one stale owner, no successor → after one sweep + one join, **the joiner is the owner** |
| S14 | *(new)* | — | **PINNED-PK LOSER (M-3).** Inside the locked materialisation section, a materialisation failure under the pinned id is **not** a skip: re-read `get_system_room_by_id(ARI_ROOM_ID, 'ari_room')` and **continue** to the membership step. Catch the type the repository actually raises — the PK collision is re-typed as the base `RoomError` (`repository.py:271-275`), **not** `MemberNameCollisionError` and **not** a `RoomJoinError`. Only a foreign-row probe under the pinned id may stamp `foreign-owned-system-room` |

### Q2.4 The admission predicate (`daemon/repositories/room/membership.py:236-314`)

The 5 conjuncts today:

1. the room exists → `RoomJoinUnknownRoomError` (`:264-269`)
2. `room.state == active` → `RoomJoinRoomStateError` (`:270-274`)
3. `joiner_tree_root == room.tree_root_id` → `RoomJoinCrossTreeError` (`:275-281`)
4. `COUNT(active members) < ROOM_MAX_MEMBERS` → `RoomJoinMemberCapError` (`:282-295`)
5. the tree's active-room budget → `RoomJoinRoomCapError` (`:296-311`)

**After this change:**

| Conjunct | Ordinary room | **Nest-scoped room** (`system_kind == 'ari_room'` AND `tree_root_id == NEST_SCOPE_ID`) |
|---|---|---|
| 1 | unchanged | unchanged |
| 2 | unchanged | unchanged (the nest room is never closed — Phase 5.2) |
| **3** | **UNCHANGED** — the tree-equality conjunct, fail-closed when the joiner's root cannot be resolved (`membership.py:163-166`) | **Split into 3a + 3b.** **3a (ari-only):** the joiner's `agent_id` MUST be in `ARI_ROOM_JOIN_AGENT_IDS = frozenset({"ari"})`, else a **new typed** `RoomJoinAriOnlyError`. **3b:** the tree-equality conjunct **does not apply** — the room is nest-scoped by construction, so a joiner from any tree is admitted. |
| **4 (member cap)** | **UNCHANGED** — `ROOM_MAX_MEMBERS = 16` (`:126`), owner counts, LEFT rows are free | **EXEMPT** — see the ruling below |
| 5 (tree room cap) | unchanged | **unchanged in code, and it never fires**: the sibling count filters `tree_root_id == room.tree_root_id`; only the nest room carries the sentinel and it is excluded from its own count ⇒ 0 siblings ⇒ `0 < ROOM_MAX_ACTIVE_ROOMS_PER_TREE` always holds |

**The member-cap ruling (RULED 2026-12-04 — R-1).**

`ROOM_MAX_MEMBERS = 16` (`membership.py:126`) counts ACTIVE rows, owner included, LEFT free. The nest room is the one room every Ari joins, so the cap would refuse the 17th Ari with `RoomJoinMemberCapError` — and because the auto-join is best-effort, the refusal degrades into "auto-join: skipped (RoomJoinMemberCapError)": **the defect returns at scale, silently.**

**RULED 2026-12-04 — R-1: the nest room is EXEMPT from `ROOM_MAX_MEMBERS`; ari membership is unbounded, bounded instead by the 7-day prune.** Rationale:
- The cap is a **per-tree resource bound** (the room domain's §9 caps: "16 members / 8 active rooms per tree" — `ari-room/decisions.md:158`). A nest-scoped room has no tree, so the cap has no scope to bind.
- The bound that actually matters is **already in place**: the roster *render* is capped (`ROOM_ROSTER_MAX_CHARS = 600`, `ROOM_DIGEST_MAX_CHARS = 2000`, `joined_room_context.py:72-105`), so the per-turn prompt tax does not grow with the nest; and the roster itself is kept small by the 7-day prune (Q3) and the dead-member reclaim.
- The write cost is one single-row INSERT under the room's per-room lock (`membership.py:320-410`).
- Ordinary rooms keep the cap **unchanged** — no existing behaviour moves.

**Implementation note (where a developer implements the exemption, Phase 2 / T-2.3):** the exemption keys on the **pinned nest-room identity** — `room_id == ARI_ROOM_ID` AND `tree_root_id == NEST_SCOPE_ID` (the `is_nest_scoped_room(payload)` helper from the Phase-1 constants home) — and **NOT on `system_kind == 'ari_room'` alone**. Marker-scoping would also exempt the **retired per-tree rooms** (a **set predicate** — the count is not load-bearing) and **any future system room**, which is exactly the zombie-room failure the Phase-5 GC immunity was scoped to avoid. The GC purge immunity (**Q2.7** — *The GC collision (must be discharged)*; **N7** — the earlier pointer named the room-list section, which is a different subsection) is identity-scoped for the same reason; the two predicates must stay consistent.

**REJECTED (RULED 2026-12-04 — R-1):** a dedicated larger cap (e.g. 512) instead of an exemption — it re-introduces a **silent-drop ceiling** (ari instances beyond the cap are refused with `RoomJoinMemberCapError`, and the auto-join degrades that into "auto-join: skipped"), making spec point 2 ("every ari instance auto-joins") conditional on the nest size.

### Q2.5 The ari-only rule — where it is enforced

Enforced **at admission** (conjunct 3a) is the load-bearing place: a membership row is the thing that grants post/read (the read predicate is membership ∪ owner-ancestry — `repository.py:865-911`; the post gate is membership — `daemon/tools/room.py:704-711`).

Supporting facts:
- The **spawn-argument** ari-only check (`joined_room_context.py:201-202`) stays as the **fast path** — it keeps non-Ari spawns at zero room work. **M-11:** the fast path must compare the **resolved** agent id, and the resolution is a **THREE-STEP fallback** (**NB-6** — the old wording conflated step 1 with step 2): **(1)** `registry.resolve_to_id(agent_id)` (`daemon/registry.py:900`) — it resolves the path spellings, `"agents/ari"` → `"ari"` (`resolve_path_to_id`, `daemon/registry.py:959-990`); **(2)** if that returns `None`, fall back to the **raw argument** `agent_id` (unchanged, so a legitimate id the registry does not know still passes); **(3)** if there is no usable argument at all, fall back to the **DB truth** — `Instance.agent_id`, a **separate row read** of the instance row, NOT a variant of step 1 — rather than silently skipping. The **RESOLVED** id (the outcome of steps 1–2) is what conjunct 3a compares, so a spawn with `agent_id="agents/ari"` is never gated by a spelling difference (**NA-3 — this must LAND: without it, the subset spelled exactly `"ari"` would be the only one that joins**).
- The **DB-truth** sources for "is this an Ari" are available: `Instance.agent_id` (indexed — `daemon/repositories/instance/models.py:53`), the batch resolver `get_agent_ids_for` (`daemon/repositories/instance/repository.py:1337-1359`), and the denormalized `chatroom_members.agent_id` (`models.py:331-335`).
- The admission path must therefore carry the joiner's agent id: `validate_room_join` gains a **NEW parameter** `joiner_agent_id` (default `None`), the service facade (`service.py:307-321`) passes it through, and the spawn-time path (`daemon/tools/instance.py:3141-3191`) supplies the **spawn target's** agent id.
- **Fail-closed**: a nest-room join with an **unknown** agent id is **refused** (`None ∉ ARI_ROOM_JOIN_AGENT_IDS`) — an unresolvable joiner never gets in.

**Capability ≠ membership (carried from the landed lane):** joining admits to the roster and injects the roster/guidelines into the system message, but posting/reading additionally require the `room` category in the agent's allow set — Ari already holds it (`agents/ari/meta.json:52`). A non-Ari that *does* hold the `room` category still cannot join (3a), so it still cannot post or read the nest room. (`research-findings-autojoin-gc.md` "Related Experience".)

### Q2.6 The explicit `join_room` spawn path — and the ONE-room rule

`daemon/tools/instance.py:3814-3833` → `_prepare_room_join` (`:3141-3191`) → `validate_room_join`. It is **not gated** by any room flag and has **no ari-only check** today (any agent may join any room in its own tree) — `research-findings-autojoin-gc.md` §3.

**Decisions:**

1. **The explicit path stays allowed and unchanged** (it is the predecessor's D-AR-1 ruling: "the explicit join stays strict/unchanged and ADDS a second membership"). Spec point 2 says an Ari joins **no other room BY DEFAULT** — "by default" is the auto-join's behaviour; an explicit `join_room` is an explicit, deliberate act and is not prohibited by the spec.
2. **For the nest room specifically, the explicit path is a no-op-equivalent**: the joiner's own tree does not match the nest scope, but conjunct 3b does not apply to a nest-scoped room — so an **Ari** may explicitly name the nest room, and the **ari-only** rule (3a) refuses anyone else. A non-Ari naming the nest room at spawn gets the new typed refusal instead of the old "cross-tree join" text — and the spawn is refused (the existing refusal mapping, `tools/instance.py:3194-3229`).
3. **The overlap is made harmless** by the idempotent membership step (S11): when the auto-join finds an existing ACTIVE row (because the explicit path already created it in the spawn transaction), it does not insert again — it returns the join line. Without S11 the post-commit auto-join would raise a typed PK collision and stamp a spurious "skipped" reason.
4. The two-`room join:`-lines result shape is retained (the predecessor pinned it at `tests/unit/tools/test_instance_auto_join.py:742`); the auto-join's line is emitted whenever the instance ends up active in the room.

### Q2.7 The GC collision (must be discharged)

The existing `RoomGcSweeper` would **purge the nest room**:

- **P-idle** (`room_gc.py:375-422`): an ACTIVE room with `last_post_at`/`created_at` older than `ROOM_GC_IDLE_AGE_HOURS = 72` **and no living participant** (liveness = ACTIVE members ∪ owner ∪ owner-ancestry, `:468-517`). A quiet nest with only stale Ari members is exactly that shape.
- **P-close** (`room_gc.py:360-373`): a CLOSED room older than 14 days — not reachable for the nest room (it is never closed), but the arm is the natural place for a general system-room exemption.
- **The blocker today:** `room_payload` does not carry `system_kind` and the GC never reads it (`research-findings-rooms-core.md` §2, change-surface #25).
- **The cursor guard is NOT an exemption:** `rooms_with_undelivered_tagged` (`daemon/repositories/room/repository.py:1645-1688`) blocks a purge only while a **tagged** row sits above a member's delivered cursor — it is incidental, not a rule.

**Decision: grant the nest room purge immunity, scoped by IDENTITY (the room IS the nest room), not by `system_kind` alone.**

*Why identity-scoped and not marker-scoped:* if the immunity were "any room with a `system_kind`", then the **17 legacy rooms** — which the migration retires to `closed` — would become **immortal zombies** (P-close would also be exempt and nothing would ever delete them). Scoping the immunity to the pinned nest id keeps the legacy rooms on the ordinary P-close path (they are purged 14 days after retirement).

**Interaction with the P-idle cursor guard:** unchanged — the guard keeps its current meaning for ordinary rooms; for the nest room the immunity fires first (the room is skipped with the reason `system-room-purge-exempt`) and the guard is never consulted.

**Defence in depth — RESTATED per council W-14:** the **identity-scoped immunity is the ONLY guarantee** that the nest room is not purged. The convener-liveness argument is **conditional**: it holds whenever an ACTIVE owner with a live instance row exists, and it **does not hold in the C-5 no-owner window** — after the direct demote there is **no owner row**, and if the remaining members are all terminal the liveness set **can** be empty, in which case **P-idle can fire**. The immunity is therefore explicit and load-bearing, not incidental; it must land with (or before) Phase 4.

### Q2.8 The interaction with the room list (visibility)

`list_rooms_for_tree(tree_root_id)` (`repository.py:1385-1424`) filters `tree_root_id == tree_root_id` (`:1409`) — the nest room's sentinel never matches a real tree, so the room is **absent from every tree's room list** (the FE modal behind `GET /api/instances/{id}/rooms`, `daemon/routers/rooms.py:253-282`).

- The **nest-wide browser list** (`routers/rooms.py:329+` → `list_readable_rooms_for_caller`, `repository.py:1558-1618`) already surfaces it: the predicate is membership ∪ owner-ancestry, tree-agnostic (`repository.py:1601-1605`).
- **Decision:** the tree-scoped route **unions the nest room in when the calling instance holds an ACTIVE membership in it** (Phase 5.3). The one shared surface must be visible in the instance's own room list; it must not appear in the list of an instance that is not a member (that would leak a room's existence to a non-member — hard constraint 3).

### Q2.9 The population that never spawns (M-2 — RULED 2026-12-04, T-1)

Nest-room membership is populated at spawn time only, so the lane MUST ship the other two entry paths.

**(a) BOOT-TIME MATERIALISATION — OWNER-FIRST, CONDITIONAL CREATION (C-1, RULED 2026-12-04).** The nest room is **predefined** (Emperor spec point 1), and its identity is carried by the **pinned `room_id`**, not by physical row existence. The boot pass therefore **materialises the room only when it has an eligible owner**: it looks for **≥ 1 ari instance that is non-terminal AND FRESH(i)** (the one predicate of §Q3.2 — R-C) and, **iff one exists**, materialises the room under the pinned PK with **the SELECTED instance** as the provisional convener — **B2's SELECTION rule, in order: (1) prefer an eligible ari instance whose instance row is a TREE ROOT (`parent_id IS NULL`); (2) tie-break by `created_at ASC`, then `instance_id ASC`; (3) if no root is eligible, the earliest-created eligible ari (possibly a child) — in that case the owner-ancestry read-leg widening is DISCLOSED and guarded per M-8.** (idempotent; the loser path is **S14**). **NO placeholder owner is ever created** — §4.4 stands unamended.

- **Two different things produce a row at the pinned id — do not conflate them (B2):** a row **re-opened by the migration** (the **R-A sub-arm (ii)** branch-3 UPDATE — an `ari_room` row at the pinned id that was **closed**, flipped back to `active` with its **message log intact**) is **NOT** a row **created by the materialisation pass** (the **T-3.6** INSERT). The re-open happens **in the migration**, once, before any boot pass; the materialisation pass then **finds** the re-opened row and adopts it — it never re-creates it, and it needs no eligible owner to do so.
- **Zero eligible ari at boot ⇒ the boot pass logs `no-eligible-convener` and materialises nothing.** That is the only absence window (the empty-nest case): **T-5.1's identity-scoped GC immunity keeps the row alive once created**, and the **spawn path is the documented fallback** — the **first ari to spawn** materialises the room and joins it, via the existing hook #1 + **S14**. Spec 1's "stable identity across daemon restarts and instance churn" holds because the identity is the pinned id, which never changes; spec 2 holds because every ari that exists at boot is adopted, and every ari that spawns later joins.
- **A-14 — position relative to the room-delivery boot pass:** the materialisation pass runs **AFTER** the room-delivery boot pass (`daemon/manager.py:5277-5287`) and **BEFORE** `await self._maintenance_service.start()` (`daemon/manager.py:5289`), i.e. it is the **last** of the room boot passes.
- **W-6 — the same kill-switch gates the boot pass:** the materialisation + adoption pass consults **`resolve_auto_join_enabled()`** (`daemon/services/joined_room_context.py:145-151`) — with the switch **off**, the room is **neither created nor adopted at boot**, and the "the room exists from boot" statement is **false while the switch is off** (the room then materialises at the first Ari spawn once the switch is back on — the C-1 empty-nest fallback).
- **The named seam:** `InstanceManager.initialize()` — `daemon/manager.py:4649-5338` (the class is `InstanceManager`, defined at `daemon/manager.py:665`; **NA-1** — the earlier "EnsembleManager" was a class name that does not exist. The **seam** and the **ordering** are unchanged and verified) — immediately **after the room boot passes** (the boot-regeneration pass ending at `daemon/manager.py:5268`, then the room-delivery pass ending at `:5287`) and **before** `await self._maintenance_service.start()` at `daemon/manager.py:5289`. By that point the instance repository (`daemon/manager.py:2068`) and the room chat service (`daemon/manager.py:2552`) already exist (both built in `__init__`), the maintenance jobs are already registered (`daemon/manager.py:4903-4907`), and **no dispatch has run yet**. The pass uses the house boot-pass shape: best-effort, never raises into boot.

**(b) ADOPTION OF THE ELIGIBLE POPULATION (C-2, RULED 2026-12-04; R-C).** At that same boot pass, adopt every ari instance that is **non-terminal AND FRESH(i)** — the **one predicate of §Q3.2**, normalised per **M-6 / T-4.8** — into the room. A **stale-but-alive ari pruned by the 7-day sweep is NOT re-adopted at the next boot** (otherwise the boot would silently undo the prune). **ORDERING IS PART OF THE FIX: T-4.2 (the activity read) and T-4.8 (the normaliser) precede T-3.7.**
- **NF-W12 — the empty-nest case:** if the boot pass created **no** room (zero eligible ari ⇒ C-1's `no-eligible-convener`), the adoption sweep is a **no-op — 0 candidates**; the first ari spawn materialises the room and joins it (the C-1 fallback). Adoption never creates a room on its own.
- **A-2 — the adoption's lock discipline:** the sweep reuses the **real join path**, so it holds the **same per-room lock** the join holds — the **PINNED nest-room lock accessor** (the dedicated, non-evictable attribute of **W-4/T-3.5**; **NF-C6/NF-W13**: *not* the evictable `get_room_lock` registry) — **per member**, re-evaluating eligibility inside the lock exactly as the prune does (M-5) — never a bulk insert outside the lock.

> ⚠️ **The adoption MUST be a Python-side sweep, not a SQL migration DML.** An `INSERT … SELECT` backfill cannot mint collision-free member names: the names come from `short_id_member_name` (8→12→16 ladder, `joined_room_context.py:154-160`) and `resolve_member_name`'s tier-4 suffix registry (`membership.py:361`), both Python-side, and the room carries `UNIQUE(room_id, member_name)` (`models.py:287-299`). The backfill must reuse the **real join path** (the three-state upsert of **S11**) so the constraints, the naming registry and the `room_join` event are identical to an organic join.

**(c) RE-ARM ON REVIVE — BOTH revival paths (**B3-authority** — the attribution corrected).** The revive path (`send_message` → terminal instance → RUNNING) re-enters the auto-join, so a revived Ari rejoins. The seam: `daemon/services/instance_messaging.py` contains **zero** `auto_join`/`joined_room` references today (grep count = 0 at HEAD `d9db17884`), so the re-arm is a **NEW** call into `auto_join_best_effort` on the revive path. **The `send_message` revival is the terminal→RUNNING flip at `daemon/services/instance_messaging.py:2975`, INSIDE `_prepare_enqueued_message` (def `:2531`)** — the earlier text in this file attributed it to `daemon/manager.py:12790-12796`, which is a **different lane**: `_revive_terminal_instance` (`daemon/manager.py:12702` — the deferred-row-resume / report-delivery / turn-start lane; its status→RUNNING flip is `:12790-12796`). **B3 — the enqueue leg does NOT route through the manager helper** (the manager-helper callers are `daemon/manager.py:15761`, `report_delivery_recovery.py:1820`, `daemon/services/instance_messaging.py:4306-4312`) ⇒ **BOTH** sites need the re-arm, and `plan-overview.md` §4.2, §5 and §6 (T-3.8) now name both. This text is the **authority** the overview cites and never re-decides.

**Acceptance gate (C-2):** after the backfill, `COUNT(active members of the nest room) == COUNT(non-terminal AND fresh ari instances)`.

---

## Q3. The seven-day prune — membership only, never an instance delete


**(Q3.1) MEMBERSHIP ONLY — binding.** The prune removes an instance **from the room**. It never deletes an instance.

- The removal mechanism is `RoomChatService.leave_room` → membership `state='left'` (`daemon/repositories/room/service.py:396-411`; `daemon/repositories/room/membership.py:464-536`). The row is **never deleted**; LEFT rows are free against the member cap (`membership.py:282-295`).
- The owner row is **exempt** from `leave_room` (`membership.py:504-508` → `RoomLeaveOwnerError`) → a stale owner is **not** removed by `leave_room`. Two paths, one per case: with an eligible successor, the **convener handover** (§4.3) transfers the ownership; with **no** eligible successor, the **T-3.4a-owned combined write `demote_owner_and_leave`** removes the stale owner (demote + `state='left'` in ONE transaction) so it **leaves the room** (B1 — the removal is explicit, never implied).
- **No instance-deletion path is reachable**: `repository.delete` (`daemon/repositories/instance/repository.py:3406-3421`), `hard_delete_tree` (`:3423+`), the project delete (`daemon/repositories/project/repository.py:1552-1554`) and the terminate cascade (`daemon/services/instance_lifecycle.py:5419+`, which only sets `status='terminated'`) are **not** called by the sweep. The house precedent is `_reclaim_dead_members` (`joined_room_context.py:517-573`) — a membership-only reclaim, run on every auto-join attempt.
- **M-16 — the stricter predicate governs.** The nest roster is governed by the **stricter** of (terminal-status reclaim on every auto-join, 7-day activity prune). The two predicates disagree in **both directions**: a just-completed instance (fresh `updated_at`) is **kept** by the prune but **removed** by the next spawn's reclaim; a non-terminal instance stale 8 days is **removed** by the prune and **kept** by the reclaim. The prune alone does not determine membership.
- **A-13 — the unbounded roster vs the reclaim's bind-parameter ceiling (disclosed + addressed).** With the cap exemption (R-1) the nest roster is unbounded, and the reclaim's batched instance fetch uses one `IN (…)` clause over every active member id (`joined_room_context.py:548-553`). Past the driver's bind-parameter ceiling (SQLite 999 / PG 32766) that query **faults**, the fault is **caught and logged** by the caller, and the sweep proceeds as if there were nothing to reclaim — a **silent no-reclaim**. The sweep (and the boot adoption read) must therefore **batch the id list** (≤ 500 ids per query) so the ceiling is unreachable.
- **M-1 — the prune's LEFT rows are re-joinable.** The prune must not retire a row the join path cannot revive: the three-state upsert (**S11**) re-activates a LEFT row in place, so a pruned Ari can return (revive, next spawn, backfill) instead of being excluded for good.

**(Q3.2) The activity predicate — ACCEPTED DEFAULT 2026-12-04 (d3).** The union below is the accepted predicate: a member is pruned **only when ALL signals are stale** (> 7 days).

Three candidate signals, and what each one actually means:

| Signal | What it really measures | Evidence | Verdict |
|---|---|---|---|
| `instances.last_activity_at` | **Sparse.** Bumped on child reports, revivals and WAITING_CHILDREN discharges — **not** on every message. | `daemon/repositories/instance/models.py:72`; write sites: `daemon/manager.py:12790-12796`, `daemon/services/child_reports.py:1950-1953`, `:4977-4987`, `:6186-6188`; `research-findings-autojoin-gc.md` §5 | **Necessary but NOT sufficient** — alone it would prune a working instance |
| `instances.updated_at` | **Broad.** Auto-stamped by an ORM listener on **every** update of the instance row, plus explicit stamps on status transitions. | `models.py:87`, listener `:199-201`; `daemon/repositories/instance/repository.py:1947` (`transition_status_if`), `:1915`, `:2139`, … | **In the union** — it is what covers "ran a turn" (idle→running→idle). Caveat: it is also bumped by metadata writes (the auto-join skip stamp, `joined_room_context.py:576-586`; the `working_tags` write) → a false-positive liveness → we **under-prune**, never over-prune. Accepted — **but only if a re-entry path exists** (the rewritten premise below). |
| `task.last_heartbeat_at` | **The true liveness signal** — refreshed by the worker on every heartbeat; an instance executing a turn keeps it fresh. | `daemon/repositories/task/models.py:284`; refreshed at `daemon/repositories/report_injection/repository.py:2220-2232`; read by the recovery service `daemon/repositories/task/repository.py:2985-3010` | **In the union** — without it, a long-running instance could be pruned mid-work |

**The predicate:**

```
last_activity(i) = MAX( instances.last_activity_at,
                        instances.updated_at,
                        MAX(task.last_heartbeat_at) for i's tasks )
                   , falling back to instances.created_at when all are NULL
prune(i)  ⟺  now - last_activity(i) > 7 days
```

**FRESH(i) — the one definition (R-C, character-for-character):** `FRESH(i) ⟺ now - last_activity(i) <= 7 days` — the exact **negation** of `prune(i)` above, computed from the **same normalised inputs** (the per-signal normaliser of M-6 / T-4.8, the same fallback to `instances.created_at`, the same UTC comparison). **Every** eligibility question in the lane uses this one definition: the **boot convener** (T-3.6), the **boot adoption** (T-3.7) and the **owner eligibility** (C-2, §4.2) all read **"non-terminal AND FRESH(i)"** — one predicate, no drift.

**Why a union, and why "every signal stale":** the prune's dangerous error is removing a **live** instance from the room; its harmless error is keeping a dead one for one extra cycle. A union-of-signals prunes only when **all three** are stale, so it can never prune a working instance. It can keep an idle one slightly longer than necessary — the accepted cost of the safe direction.

**The rewritten premise (M-1 — review §7, verbatim):**

> *"the failure mode is benign **only if** a re-entry path exists. As of HEAD there is none: membership is INSERT-only (a `LEFT` row collides on the composite PK and the collision is re-typed to a base `RoomError`), the auto-join runs only at spawn, and the revive path has no join. Therefore the lane must ship (i) a three-state membership upsert (M-1), (ii) a boot-time materialisation + adoption of the live population (M-2), and (iii) a revive re-arm (M-2) — or the 7-day prune becomes a **one-way door** that silently removes Aries from the nest forever."*

**NULL handling + format normalisation (M-6, corrected per council W-8):** the three signals arrive in **three physical formats** — **aware ISO-8601 TEXT** (`instances.updated_at`: a **`str`** column with `default_factory = datetime.now(timezone.utc).isoformat()`, `daemon/repositories/instance/models.py:87`, re-stamped by the ORM listener `:199-201` — **not** a datetime column); `instances.last_activity_at` is written **naive** (`now_utc_naive()`, `daemon/manager.py:12792-12793`) and is tz-naive on PG (`daemon/repositories/instance/models.py:72`); `task.last_heartbeat_at` is a datetime column (`daemon/repositories/task/models.py:284`). A **per-signal normaliser** is therefore mandatory: a datetime object → **attach UTC when naive**; a string → `_parse_iso` (`daemon/services/room_gc.py:112-121` — which accepts **strings only**); NULL → **skip** that component. The predicate is evaluated **in Python per member**, with per-member try/except — **never** as a cross-backend SQL expression, and **never** via the GC's `_parse_iso` alone: it returns `None` for every datetime component (so the sweep would silently never prune), and comparing raw strings across formats would sort a space-separated naive stamp before an ISO-`T` cutoff of the same date (the prune-everything-on-first-sweep failure). A NULL component is simply not a max-contributor. If **every** component is NULL (or unparseable), fall back to `instances.created_at`; if that is also unusable, the member is **NOT pruned** (unknown ⇒ fail-safe keep).

**Threshold:** strictly greater than 7 days (`> ARI_ROOM_PRUNE_INACTIVITY_DAYS`). The comparison is done in UTC against the same aware-datetime convention the room GC uses (`daemon/services/room_gc.py:112-118` `_parse_iso`).

**(Q3.3) The sweep vehicle — ACCEPTED DEFAULT 2026-12-04 (d1: the 24 h interval).**

The house pattern to copy is **`RoomGcSweeper`** (`daemon/services/room_gc.py:131-544`):

| Aspect | The house shape | The new sweeper |
|---|---|---|
| Class | `daemon/services/room_gc.py:131` | **NEW** `daemon/services/ari_room_prune.py` → `AriRoomPruneSweeper` (interval **24 h** — d1) |
| Construction | `daemon/manager.py:2602-2605` — `RoomGcSweeper(manager=self, logger=logger)`, **exactly once** | `daemon/manager.py` — **exactly once**, same shape |
| Registration | `daemon/manager.py:4903-4907` — `self._maintenance_service.register("room_gc_sweep", ROOM_GC_INTERVAL_HOURS, self._room_gc_sweeper.execute)` | `register("ari_room_prune", ARI_ROOM_PRUNE_INTERVAL_HOURS, self._ari_room_prune_sweeper.execute)`, **exactly once**, beside it |
| Loop | none of its own — `MaintenanceService` owns the `while` + `sleep` (`maintenance.py:689`, `:709-726`; 15-minute check, `:531`) | same |
| Entry point | `execute()` never raises; a durable dry-run latch | same, with its **own** KV context key + `dry_run_completed` key (mirroring `room_gc.py:102-105`) |
| Body | `sweep(dry_run=False)` → scan → decide → act, per-item independence, summary dict | same, `{dry_run, candidates, pruned, skipped, errors, unavailable}` |
| Per-member lock + re-check (M-5) | the GC's purge is lock-free (`room_gc.py:438`) | **each prune takes the PINNED nest-room lock accessor (NF-C6/NF-W13 — the dedicated non-evictable attribute of W-4/T-3.5, NOT the evictable `get_room_lock` registry) PER MEMBER and re-evaluates the activity predicate INSIDE the lock, immediately before `leave_room`**; a member whose activity changed, or whose membership row was re-activated, is skipped. `leave_room` writes `state='left'` **unconditionally** — there is no CAS (`membership.py:510-516`) — so the in-lock re-check **is** the CAS. Pin with a test that **interleaves a join between scan and act**. Lands at `plan-overview.md` **T-4.7** (the lock + re-check) and **T-7.5** (the interleaving pin) |
| Logging | `room gc: sweep complete — %d candidate(s), %d purged, %d skipped` (`room_gc.py:318-324`) | `ari room prune: sweep complete — %d candidate(s), %d pruned, %d skipped` |
| Idle policy | `"room_gc_sweep": IdlePolicy.UN_GATED` (`maintenance.py:285`) | `"ari_room_prune": IdlePolicy.UN_GATED` — **required**, because an absent name resolves to `IDLE_GATED` (`maintenance.py:602-611`) |
| Wiring pin | `tests/unit/services/test_room_p6_wiring_pin.py:96-144` | a new case in the same shape |
| Kill-switch | none today | **`ENSEMBLE_ROOM_ARI_PRUNE_ENABLED`** — ENV-only, default ON, read at call time through `env_flag_enabled` (`daemon/_env_flag.py:57-64`, `:88`), the extended disable set `{"0","false","no","off","disabled"}` (the D-AR-6 shape, `ari-room/decisions.md:48`) |

**Scope of the sweep: the nest room only** (`room_id == ARI_ROOM_ID`). Ordinary rooms are untouched — their dead-member reclaim stays with `_reclaim_dead_members`.

## 4. The owner strategy (the convener)

### 4.1 The problem

The code assumes the room owner is a **live instance**:

| Path | Site | What a nil/sentinel owner does |
|---|---|---|
| `room_close` owner gate | `daemon/tools/room.py:1315-1325` | nobody can close the room |
| `room_task_decision` owner gate | `daemon/tools/room.py:1207-1216` | nobody can decide a proposal |
| SSE room channel | `daemon/routers/messages.py:1040-1053` | the room channel resolves to a **non-existent** instance's event stream |
| terminal-outcome proposals | `daemon/services/room_delivery.py:503`, `:737`, `:909`, `:1439` | the proposal is addressed to `parent_iid = room["owner_instance_id"]` — a dead/nil target → the proposal is never delivered |
| GC liveness | `daemon/services/room_gc.py:488-497` | the owner contributes nothing to the liveness set |

`research-findings-autojoin-gc.md` "Related Experience" states the hazard directly: *"the code assumes 'the room owner is a LIVE instance'; a SYSTEM-owned (sentinel/nil-UUID) room silently loses the terminal-member proposal notice, room_task_decision, and the room's SSE anchor."*

### 4.2 The decision

**The nest room's owner is the CONVENER — always a live Ari instance.**

**F-15 — id disambiguation (the two `C-n` families are DIFFERENT rules):** the `C-n` labels in the table below are the **OWNER-STRATEGY** rules (**C-1(owner) … C-5(owner)**) and appear in **this table only**. They are **NOT** the leader's **council rulings C-1 / C-2** (the boot-materialisation owner subject and the boot-adoption eligibility — recorded at the top of this file and cited everywhere else as **C-1 (ruling)** / **C-2 (ruling)**). Where one paragraph carries both, the family is written out.

| Rule | Statement |
|---|---|
| C-1 (owner) | At **materialization**, the materialising Ari instance is the **provisional convener** (`owner_instance_id = <materialiser>`; the seeded owner membership row, `repository.py:547-557`). It is live at that instant. **B2 — at BOOT there is no materialising instance** (the boot pass is not an instance), so the boot convener is the **SELECTED** instance of **C-2**, not "the materialiser". |
| C-2 (owner) | The **invariant, with its fallback (M-8)**: the convener is the earliest-joined ACTIVE member **whose instance row is a tree root** (`parent_id IS NULL`); **when no root member exists** — the acceptance fixture is exactly that shape — the convener is the earliest-joined ACTIVE member and **its ancestors gain read**. That is the **d4** consequence (the frozen predicate is untouched), **not** a widening of it. **B2 — the BOOT SELECTION rule (the leader's ruling, 2026-12-04), in order: (1) prefer an eligible ari instance that is a TREE ROOT; (2) tie-break by `created_at`, then `instance_id`; (3) if no root is eligible, the earliest-created eligible ari (possibly a child) — with the owner-ancestry read-leg widening DISCLOSED and guarded per M-8. The boot pass applies this rule to the eligible population (non-terminal AND FRESH(i)); it is the ONLY place the convener is chosen from a population rather than from the members already in the room.** |
| C-3 (owner) | **NO DISPLACEMENT WHILE HEALTHY (B2 — the leader's ruling, 2026-12-04):** a healthy convener is **NEVER** displaced by a later-arriving root, by a later joiner, or by any re-selection — ownership changes **only on ineligibility** (the S13 self-promotion path). Stability is the ground: ownership flapping creates races and churn. **This resolves the §4.4 contradiction: "prefer a tree root" is the SELECTION rule (C-2) and "recomputed only on ineligibility" is the MAINTENANCE rule — both are now true in their respective roles.** **Why "prefer a root" (ACCEPTED DEFAULT 2026-12-04 — d4: the owner-ancestry read leg is unchanged and never widened; M-8 adds the fallback):** the read predicate's second leg is *owner-ancestry* (`repository.py:842-863`, `:898-901`) — the owner and every ancestor of the owner. If the convener is a **tree root**, that chain is `{convener}` and **nobody else** gains read access. If the convener is a child, its ancestors (typically Ari, but possibly the leader) gain read access. Preferring a root keeps the read scope tight without touching the frozen predicate. It also matches the dominant production shape: job/schedule-spawned Ari instances are roots (`repository.py:840-858`). **M-8 — the fallback, stated:** when **no root member exists**, the convener is the earliest-joined ACTIVE member and **its ancestors gain read**; the read leg is **not** widened, it is merely the frozen predicate applied to a child convener. |
| C-4 (owner) | **Owner ELIGIBILITY (M-4; R-C)** = ACTIVE membership row **∧** non-terminal instance **∧** **FRESH(i)** — the one predicate of §Q3.2 (the exact negation of the prune condition), so the boot convener, the boot adoption and the owner eligibility can never drift apart. **Maintenance** (the prune sweep, and the auto-join's S13): recompute the convener when the current owner is **ineligible** (its instance row is missing or terminal, its membership row is not ACTIVE, or it is stale > 7 days). The handover is **bounded**: under the room lock, one transaction that demotes the old owner's membership row to `role='child'`, promotes the new owner's row to `role='owner'`, and sets `chatrooms.owner_instance_id = :new`. It writes **no instance row**. The successor is chosen by **C-2's rule WITH its fallback (M-8)**: the earliest-joined **eligible** member whose instance row is a **tree root**, or — when no root member is eligible — the earliest-joined eligible member (whose ancestors then gain read, per d4). |
| C-5 (owner) | **No eligible successor (M-4)** — the deadlock is broken by a **DEMOTE-THEN-REMOVE in ONE transaction** (**B1-residue + B1-atomicity — the fix: the stale owner must actually LEAVE the room, not merely be demoted; `leave_room` refuses the owner BEFORE any state write — `daemon/repositories/room/membership.py:503-508` — so the order is **(1) demote** the owner row to `role='child'`, **(2) then remove the member**, both inside ONE transaction, so the member row ends `state='left'` and the sweep never re-enters the same idempotent path. **A-3 — disclosed interim state:** the write leaves `chatrooms.owner_instance_id` pointing at the **removed** instance until the next joiner self-promotes, so during that window the removed instance's **ancestors still gain read** through the frozen owner-ancestry leg; the room is otherwise ownerless and owner-gated paths fail closed): when the owner is ineligible and **no eligible successor exists**, the sweep calls the **T-3.4a-owned combined membership write** — **the T-3.4a-owned COMBINED membership write `demote_owner_and_leave(room_id, instance_id)`** (NEW, `daemon/repositories/room/membership.py` — the module that owns `leave_room`): ONE `Session`/transaction (the repository's single-Session pattern, `daemon/repositories/room/repository.py:566`/`:664`/`:700`) that **(1) demotes** the owner row (`role='child'`) **and then (2) removes the member** (`state='left'` — the same durable membership write `leave_room` performs, `daemon/repositories/room/membership.py:528`) and commits **ONCE**. **The ordering is forced, and factually correct (NA-8):** the owner refusal keys on the **row's** `role` (`member.role == RoomMemberRole.OWNER.value`, `membership.py:504-508`) — **NOT** on `chatrooms.owner_instance_id` ⇒ demote-first is exactly what unlocks the removal. **The atomicity is forced (leader ruling, 2026-12-04):** `leave_room` opens **its own** `Session` and commits internally (`:492`, `:528`) and the service facade is a plain `asyncio.to_thread` passthrough (`daemon/repositories/room/service.py:396-411`) ⇒ demote-then-`leave_room` would be **TWO transactions**, and the demote would commit even if the removal then failed. **`leave_room` is UNCHANGED** (its "No change" pin holds) — the combined write neither modifies nor calls it. — so **S13's precondition ("no ACTIVE owner row whose instance is eligible") is reachable** and the next Ari to arrive self-promotes inside its locked transaction. **There is NO demote-only mechanism in this plan** (B1): a demote alone leaves the stale owner IN the room. (The old text of this rule asserted a state no code path produced: the owner row stayed `state='active', role='owner'` forever, every owner-gated path failed closed for everyone, and terminal-outcome proposals parked on a dead owner — `room_delivery.py:503`, `:737`, `:909`, `:1439`.) Until a successor arrives, owner-gated paths **fail closed** with their existing typed refusal (`not the owner`); terminal-outcome proposals remain durable pending rows (the room domain's one-hop proposal machinery) — they are not lost, and the room is never closed and never purged. |

### 4.3 The consequence per owner-gated path (each stated)

| Path | Consequence |
|---|---|
| `room_close` (`tools/room.py:1315-1325`) | **NOT CLOSABLE in v1 (RULED 2026-12-04 — R-2)**: a typed refusal ("the system room is not closable"); no close lever ships. Rationale: under a pinned id a closed nest room could never be re-created (the row still holds the id) and the auto-join would then be unable to admit anybody → the nest would be permanently shut. The refusal is decided **before** the owner gate — **W-11: that ordering is a NEW pin** (the existing pin, `tests/unit/tools/test_room_registration.py:330-384`, asserts only that `_gate(...)` is the first executable statement), with the intended order **existence → system-room refusal → owner gate → membership gate** asserted explicitly. The convener therefore cannot close the nest room — that is the price of a stable id. **Future F-1 — nest-room operator close lever:** requires its own commission and either (a) a non-pinned room id, so a closed room can be replaced, or (b) an explicit purge-and-rematerialise path. A **NAMED FUTURE**, not an open question. |
| `room_task_decision` (`tools/room.py:1207-1216`) | **Works unchanged** — the convener is a live instance and is the only member the owner gate admits. |
| terminal-outcome proposals (`room_delivery.py:503`, `:737`, `:909`, `:1439`) | Addressed to `room["owner_instance_id"]` = the convener → the convener receives them. After a handover, the new convener does. |
| SSE room channel (`routers/messages.py:1040-1053`) | Rides the owner's event stream → the convener's stream (after a handover, the new convener's). **Stated limitation:** the live SSE overlay of the nest room is anchored to the convener; the durable, authoritative record is the `room_messages` log, read through `room_read`. No code change. |
| GC liveness (`room_gc.py:488-497`) | **W-14 — restated:** the **identity-scoped immunity is the ONLY guarantee**; the convener-liveness argument is conditional and **does not hold in the C-5 no-owner window** (after the direct demote there is no owner row, and the liveness set can be empty ⇒ P-idle **can** fire). The immunity is load-bearing, not incidental (§Q2.7). |

### 4.4 Why not a sentinel / nil owner

Rejected explicitly: a sentinel owner (a constant string in `owner_instance_id`) breaks all five paths in §4.1 **silently** — no error, just a room nobody can close, no proposals delivered, and an SSE channel pointing at nothing. The convener keeps every one of those paths pointed at a live instance, at the cost of one bounded handover transaction.

---

## 5. Q4 — the disposition of the existing per-tree `ari_room` rows (**N10** — a **set predicate**; the count is not load-bearing)

**Full text, PG mirror and rollback: [`migration-and-rollback.md`](migration-and-rollback.md).** The decision summary:

| Disposition | Count | Which rows | Why |
|---|---|---|---|
| **ADOPT** | **0** | — | The nest room is a **new** row under the **pinned id**. Adopting a legacy row would mean re-keying its primary key — a parent-key UPDATE with NO-ACTION FK children (`models.py:31-36`, `:311-318`; `research-findings-rooms-core.md` §2) — which SQLite and PG both refuse; the house's heaviest precedent (a full table rebuild, `20260402_000001`) is not justified for rooms whose log is, in practice, empty. |
| **RETIRE** (ACCEPTED DEFAULT 2026-12-04 — d2: close, **not** delete) | **17** | every row with `system_kind='ari_room'` AND `state='active'` AND `room_id <> ARI_ROOM_ID` | The legacy rows are **artifacts of the defect**: one per tree root, one member each, and no Ari can reach a sibling through them. Retiring is a **state transition** (`state='closed'` + a stamped `closed_at`) — **no message is deleted**; the ordinary P-close arm purges them 14 days later (they are NOT the nest room, so the Phase 5.1 immunity does not shield them). |
| **LEAVE ACTIVE** | **0** | — | A left-active legacy room would keep appearing in its tree's room list, keep the reserved name occupied, and (under a marker-scoped immunity) become a zombie. |

**Disposition is per-row uniform** because all 17 share the same shape: `system_kind='ari_room'`, `name='ari-room'`, `tree_root_id == owner_instance_id`, one ACTIVE member. The migration's predicate is therefore a **set predicate**, not a per-row list — and it is **idempotent** (`state='active'` guard ⇒ a re-run touches 0 rows).

**Identity note (carried from the tester gate):** `chatrooms.name` has **NO UNIQUE** constraint — identity is `room_id` only (`.agents/tester/RESULTS/2026-11-15-group-chat-p1-tester-gate.md:29`). The migration therefore never reasons about name uniqueness; it keys on `(system_kind, state, room_id)`.

---

## 6. Q5 — posting to a short id or a tag inside the nest-wide room

### 6.1 The binding facts

| Fact | Evidence |
|---|---|
| Rooms resolve by **exact UUID PK only**. There is **no** short-id/prefix room resolver and **no** room-name lookup for agents. | `research-findings-mig-ids.md` §2; verified in the worktree — no prefix/short-id logic in `daemon/repositories/room/`, `daemon/tools/room.py`, `daemon/services/room_delivery.py` (the only "prefix" hit is a comment about a SQL index) |
| The "short id" is a **MEMBER NAME**: `short_id_member_name(instance_id, existing_member_names)` — the hex prefix of the *instance* id, 8 → 12 → 16 chars on collision, deduped against the room's existing member names. | `daemon/services/joined_room_context.py:154-160` |
| `tag:` is **working-tag member addressing**, author-excluded, fail-soft. | `daemon/services/room_delivery.py:174-205` (`expand_tag_tokens`); member-target resolution `resolve_room_targets` `:208-248` (exact case-sensitive `member_name` match + a UUID fallback `_is_uuid_like` `:128-156`; unresolvable ⇒ a durable warning, the post still succeeds) |
| Tags are **per-instance** (`instance_metadata.working_tags`), and they resolve in **every** room the caller belongs to — `room_id` is an *authorization witness*, not a tag scope. | `ari-room/decisions.md` D-AR-2; `ari-room/decisions.md:245` |

### 6.2 The decision

**Nothing in the resolution code changes.** Stated precisely:

| Surface | Behaviour | Change |
|---|---|---|
| `room_post(room_id="<short id>")` | **NOT a room reference.** It fails with the existing typed refusal `room-not-found` — "room {id} does not exist (absent or purged)" (`daemon/tools/room.py:696-697`). | **NONE** |
| `room_post(room_id=<the exact UUID>)` | Works as today: existence → membership gate → append. The membership gate is what a cross-tree caller hits (`not-a-member`, `tools/room.py:704-711`) — and after this change, the Ari **is** a member, so it posts. | The gate itself is unchanged; the *membership* is what changed |
| `tagged=["<short id>"]` / `addressed_to=["tag:<t>"]` | Unchanged semantics: exact member-name match, UUID fallback, `tag:` expands to the ACTIVE carriers **excluding the author**, an unknown tag is a durable warning and the post still succeeds, a malformed tag is a post refusal. | **NONE** |
| The **namespace** widens | The short-id space is now **nest-wide** (the roster spans trees). The 8 → 12 → 16 collision ladder already handles it, and the ladder is fed by the **real** member-name set fetched from the room (`joined_room_context.py:337-354`, `:410` — the empty-set bug is already fixed). The 8-hex collision probability at 50 members is ~3 × 10⁻⁷. | **NONE** (the ladder is exercised by the existing pin, `tests/unit/tools/test_instance_auto_join.py:100-107`) |
| The room **id** | **Stable and well-known** (the pinned id). The auto-join result line already carries it (`room join: room={rid} member_name='{name}'`), and the joined-room context block injects the roster + the room id into the agent's system message. | the id stops changing per tree |

**What DOES change, in one sentence:** the *roster* behind those addresses becomes nest-wide, and the room id becomes a constant — so a tag now reaches a nest-wide cohort and a short id now names a nest-wide peer, with **zero** new resolution code.

### 6.3 The one thing that must not be confused with a room reference

`resolve_room_targets` is **fail-soft**: an unresolvable target produces a durable warning and the post still succeeds (`room_delivery.py:221-246`). Inside the nest room this now covers cross-tree peers (they are members) and peers that have been pruned (their row is LEFT ⇒ not an ACTIVE carrier ⇒ the target does not resolve ⇒ a warning). **This is the desired behaviour**: a pruned Ari is addressed by nobody until it re-joins.

---

## 7. The spec mapping (the five points, one line each)

| # | Spec point | How this plan satisfies it |
|---|---|---|
| 1 | ONE predefined Ari Room per **nest**, stable identity | The pinned `room_id` + the `NEST_SCOPE_ID` sentinel + the `system_kind` marker; resolved by one machinery-only read (Q1) |
| 2 | EVERY ari instance auto-joins it — the ONE room it auto-joins | The same 5 hook sites + the job path through `spawn_instance_with_mcp`; the admission is tree-agnostic for the nest scope; the member cap does not bind it; the explicit `join_room` remains an explicit act (Q2) |
| 3 | MEMBERSHIP IS **ari-only** | Conjunct 3a at admission, fail-closed on an unknown agent id; the read/post paths stay membership-gated (Q2.5, Q5) |
| 4 | AUTO-PRUNE inactive Ari > 7 days — membership only | The union activity predicate + the maintenance-seam sweeper + `leave_room`; the instance row is never touched (Q2.7) |
| 5 | The ONE shared surface; instances otherwise **independent** | The room adds **no coupling**: no shared state beyond the room log and the roster; the convener is a **pointer** (a role on a membership row + one column), not a hierarchy, not an authority over other instances; the membership does not change any instance's task routing, tool grants, or tree structure |

---

## 8. Decision index

| ID | Question | Decision (one line) | Primary evidence |
|---|---|---|---|
| Q1 | Identity / scope | Pinned well-known `room_id` + `NEST_SCOPE_ID` sentinel in `tree_root_id`; resolved by a new machinery-only `get_system_room_by_id`; owner = the convener | `models.py:217-231`, `:267-271`; `repository.py:149-150`, `:501`, `:522`, `:704-735`; `20261115_080000…sql:87-88` |
| Q2 | Auto-join | The same 5 hooks + the job path; the scope stops being the tree root; the lock becomes global; the admission becomes scope-aware + ari-only; the member cap is exempted for the nest room | `joined_room_context.py:191-476`; `membership.py:236-314`, `:126`; `manager.py:12302-12308`; `job_processor.py:1296-1304`, `:1402-1410`, `:1683-1694` |
| Q3 | Prune | Membership-only, via `leave_room`; the activity predicate is the union of `last_activity_at`, `updated_at` and `task.last_heartbeat_at`; `> 7 days`; the house `RoomGcSweeper` + `MaintenanceService.register` shape; a new ENV kill-switch | `service.py:396-411`; `membership.py:464-536`, `:504-508`; `models.py:72`, `:87`, `:199-201`; `task/models.py:284`; `room_gc.py:131-544`; `manager.py:2602-2605`, `:4903-4907`; `maintenance.py:566-614` |
| Q4 | The legacy per-tree `ari_room` rows (a **set predicate** — the count is not load-bearing) | RETIRE them all (close + stamp); ADOPT none; LEAVE none active; one guarded idempotent DML migration (**three UP branches**: the retirement, the **R-A(i) child-first DELETE trio**, the **re-open** sub-arm) + the byte-identical PG mirror; a real DOWN — **the retired per-tree rows are re-opened exactly; the M-10(i) self-heal row is irreversibly deleted (disclosed — **B3**)** | `research-findings-mig-ids.md` §1; `runner.py:837-842`; `manager.py:9562-9573`; `20260811_000001…sql:12-45` |
| Q5 | Short id / tag | Nothing changes: rooms resolve by exact UUID only; the short id is a member name; `tag:` is unchanged; only the roster's composition widens and the room id becomes constant | `research-findings-mig-ids.md` §2; `joined_room_context.py:154-160`, `:337-354`; `room_delivery.py:128-156`, `:174-205`, `:208-248` |
| OWNER | The owner strategy | The **convener**: always a live Ari instance; preferred to be a tree root (so the owner-ancestry read leg stays empty); maintained by a bounded handover | `tools/room.py:1207-1216`, `:1315-1325`; `routers/messages.py:1040-1053`; `room_delivery.py:503`, `:737`, `:909`, `:1439`; `room_gc.py:488-497`; `repository.py:842-863` |
| R-1 | Room cap (RULED 2026-12-04) | The nest room is **EXEMPT** from `ROOM_MAX_MEMBERS=16` — identity-scoped (pinned id + nest scope), NOT marker-scoped; ari membership unbounded, bounded by the 7-day prune; a larger cap **REJECTED** (silent-drop ceiling) | Leader ruling 2026-12-04; §Q2.4; `membership.py:126`, `:282-295` |
| R-2 | Close lever (RULED 2026-12-04) | The nest room is **NOT closable in v1**; no close lever ships. **Future F-1**: an operator close lever needs its own commission + a non-pinned id or a purge-and-rematerialise path | Leader ruling 2026-12-04; §4.3; `tools/room.py:1315-1325` |
| d1–d4 | Accepted defaults (2026-12-04) | d1 24 h sweep interval · d2 legacy rows retired by close (not delete) · d3 union activity predicate, prune only when ALL stale · d4 owner-ancestry read leg unchanged and never widened | Leader ruling 2026-12-04; §Q3.3, §5, §Q3.2, §4.2 (C-3) |
