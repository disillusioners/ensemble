# Migration & Rollback — Retiring the Legacy Per-Tree Ari Rooms

**Lane:** `/home/nea/ensemble-src-wt-ari-nest-room` · branch `feature/ari-nest-room` · worktree HEAD `2ff135c74dd4f9fd120f0dfca7c192b317226058` (**A-5** — one commit above `d9db17884cb…`, touching two prompt-versioning test files only; no plan-cited seam differs — see `plan-overview.md` §11).
**Status:** PLANNING ONLY. **No migration file is created by this document.** What follows is the *specification* of the file, the exact statement shapes, the PG mirror, and the rollback procedure — the implementer writes the file.
**Companion:** [`design-decisions.md`](design-decisions.md) Q4 (the disposition) and Q1 (the identity scheme the migration must be consistent with).

---

## 1. Schema: there is NO schema change

**Ruling: this lane adds no column, no table, no index, and no constraint.**

| Would-be change | Why it is unnecessary |
|---|---|
| A `scope_kind` / `scope_id` column on `chatrooms` | The nest scope is a **value** in the existing `tree_root_id TEXT NOT NULL` column (`daemon/repositories/room/models.py:217-223`; `daemon/migrations/versions/20261115_080000_create_chatroom_tables.sql:87`). The sentinel `NEST_SCOPE_ID` fits it as-is. |
| A nullable `owner_instance_id` (for a sentinel owner) | The owner is a **live Ari instance** (the convener — `design-decisions.md` §4). No sentinel, no NULL. |
| A unique index on `(system_kind, name)` for the singleton | The singleton is keyed by its **pinned `room_id`** — the primary key already guarantees uniqueness. A unique index would also be wrong: `chatrooms.name` has no UNIQUE today (`.agents/tester/RESULTS/2026-11-15-group-chat-p1-tester-gate.md:29`) and adding one would fail on the 17 legacy rows that share the name `ari-room`. |
| A `nest_room` flag column | `system_kind` already marks system rooms (`models.py:267-271`); the pinned id identifies the nest room exactly. |

**Consequences of "no schema change"** (all favourable):

- **`PINNED_COLUMNS` is untouched** — `tests/unit/repositories/test_room_migration_runner_execution.py:88-92` pins `chatrooms`' columns as an exact-ordered `==` compare; the column set and order do not move.
- **No model↔SQL lockstep work** — `tests/unit/repositories/test_room_models_and_migration.py` pins the model's columns/FK shape against the executed schema; both sides are unchanged.
- **No `ALTER TABLE` PG mirror** — `_ensure_postgres_columns` (`daemon/manager.py:9562-9573`) gets a **data** statement only (see §4).
- **No old-binary incompatibility** — the column set is identical, so a binary that predates this lane runs against the migrated database without a schema error.

---

## 2. The data to migrate: the legacy per-tree `ari_room` rows (**N10** — a **set predicate**; the count is not load-bearing)

### 2.1 What they are (**A-4**: the SHAPE is measured in-tree; the COUNT is the commission's direct DB read, not the planner's — **N10**: the retirement below is a **set predicate**, so the count is **not** load-bearing)

Every one of the 17 rows has the same shape:

| Field | Value |
|---|---|
| `system_kind` | `'ari_room'` |
| `name` | `'ari-room'` |
| `tree_root_id` | `== owner_instance_id` (the tree root that materialised it) |
| `owner_instance_id` | the tree root instance id |
| `state` | `'active'` |
| membership | exactly one ACTIVE row (the owner) |

They exist because the current auto-join materialises **one room per tree root** (`daemon/services/joined_room_context.py:276-283`) and because every job/schedule fire is its own tree root (`parent_id NULL` → `daemon/repositories/instance/repository.py:840-858`).

### 2.2 The disposition (uniform across the set — **N10**)

| Disposition | Count | Rationale |
|---|---|---|
| **ADOPT** | 0 | The nest room is a **new row** under the **pinned `room_id`**. Adopting a legacy row would require re-keying its primary key while NO-ACTION FK children reference it (`daemon/repositories/room/models.py:31-36`, `:311-318`) — a parent-key UPDATE that both SQLite and PostgreSQL refuse. The house's heaviest precedent (a full table-rebuild carry, `20260402_000001_rename_session_to_instance.sql`) is not justified for rooms whose log is in practice empty. |
| **RETIRE** | 17 | A **state transition**, not a deletion: `state → 'closed'` with a stamped `closed_at`. No message is destroyed. The ordinary P-close arm (14 days, `daemon/services/room_gc.py:360-373`) then purges them — and because the purge immunity (plan-overview Phase 5.1) is scoped to the **pinned nest id**, the retired rooms are **not** shielded and do disappear. |
| **LEAVE ACTIVE** | 0 | A left-active legacy room would keep appearing in its tree's room list, keep the reserved name occupied, and be a second "the Ari room" in the operator's nest-wide browser. |

**Why the disposition is a set predicate, not a per-row list:** all 17 share the same shape, and the predicate is **idempotent** (`state='active'` ⇒ a re-run matches 0 rows). A per-row list of 17 ids would be brittle (it would not cover a legacy row created by an old binary after the migration ran) and would not be re-runnable.

**Identity note:** `chatrooms.name` has **NO UNIQUE** constraint — identity is `room_id` only. The migration therefore never reasons about name uniqueness; it keys on `(system_kind, state, room_id, tree_root_id)`.

---

## 3. The migration file (specification)

**File:** `daemon/migrations/versions/20261204_000000_retire_per_tree_ari_rooms.sql`

> The version prefix must be **confirmed unique** before the file is committed — `discover_migrations` raises `DuplicateMigrationVersionError` naming BOTH files, **before** any apply (`daemon/migrations/runner.py:305-360`, `:364-420`; two files shipped under `20261018_000001` and `20260628_000002` deadlocked boots, `:41-45`). The latest version in the tree at HEAD is `20261203_000000`.

### 3.1 The header (house style)

Required elements, in the shape of the reference DML migration `20260811_000001_reconcile_stuck_tasks_with_terminal_jobitems.sql:1-25`:

```
-- Migration: retire the per-tree Ari rooms
-- Created: 2026-12-04
-- Author: system
-- Description:
--   <what it does, why, and what it does NOT do>
--
--   DUAL-DRIVER NOTES:
--   <the SQLite runner path + the PG _ensure_postgres_columns path>
```

- `-- UP` is **required** (the runner raises `ValueError` without it — `runner.py:118-122`).
- `-- DOWN` is **required and must be a real inverse** (see §3.4).
- **`-- PRECONDITION` is deliberately ABSENT from this file (W-15)** — the house's DML precedent (`20260811_000001_reconcile_stuck_tasks_with_terminal_jobitems.sql`) carries no PRECONDITION line, and §3.4's rollback mechanics assume none. The precondition machinery itself is documented at `runner.py:144-147` (the grammar regex at `:474`; an unknown engine fails **closed** at `:497-501`) — it exists, and this file simply does not use it: both UPDATE arms are plain ANSI SQL, so there is no engine-version gate this data migration needs.
- **No semicolons inside comments** — the statement splitter strips full-line `--` comments (`runner.py:670-673`) but a `;` inside a comment is the documented hazard (`20261115_080000…sql:70-74`). Write "and" instead of ";" in prose.
- **B4 — NO PROSE LINE MAY END WITH THE LITERAL `-- UP` OR `-- DOWN`.** The runner finds the two sections with **free-text regexes** — `re.search(r"--\s*UP\s*\n(.*?)(?=--\s*DOWN|$)", content, re.DOTALL)` and `re.search(r"--\s*DOWN\s*\n(.*?)$", content, re.DOTALL)` (`runner.py:118-121`) — so the markers are matched **wherever they appear**, not as structure. The approver **reproduced both hazards by execution**: (a) a header prose line **ending** with the literal `-- DOWN` ⇒ the DOWN match starts **inside the header**, so `down_sql` swallows the **entire UP body** — a rollback would then execute the UP's irreversible **DELETE trio** before the real DOWN; (b) a header prose line **ending** with the literal `-- UP`, immediately before the `-- DOWN` marker ⇒ `up_sql` parses to **EMPTY** ⇒ **zero statements execute** while the ledger row is still written (`runner.py:728-735`) ⇒ the migration is **recorded as applied while retiring nothing**, and the file's SHA-256 (`:90`) is sealed so it can **never** re-run. **THE RULE (binding on the file under test):** the only two lines that may consist of the marker text are the marker lines themselves; **no other line — header, prose, comment — may END with `-- UP` or `-- DOWN`** (write "the UP section" / "the DOWN section" instead). **NC-10 — this stays BLOCKING:** variant (b) is a silent no-op on the live database with the SHA sealed, and variant (a) would execute the irreversible DELETE trio during a rollback.
- The stamp literal must be written **identically** in the UP, the DOWN and the PG mirror (see §3.3).

### 3.2 The UP statement (shape + exact predicate)

One guarded, idempotent, portable UPDATE. Portable ANSI SQL — no SQLite-only or PG-only construct, so the **same text** works on both drivers.

```
UPDATE chatrooms
   SET state = 'closed',
       closed_at = '<STAMP>',
       updated_at = '<STAMP>'
 WHERE system_kind = 'ari_room'
   AND state = 'active'
   AND room_id <> '<ARI_ROOM_ID>'
   AND tree_root_id <> '<NEST_SCOPE_ID>';
```

**M-10 — the AND-ed exclusions and the poisoned pinned-id row.** The two exclusions are **AND-ed**: any row carrying `room_id = ARI_ROOM_ID` is **exempt from retirement whatever its `tree_root_id`**. The machinery read filters `state='active'` **and** `system_kind` (`daemon/repositories/room/repository.py:704-719`) ⇒ a row under the pinned id that is closed, or that carries another `system_kind`, is **invisible** to `get_system_room_by_id`; the materialisation then INSERTs the pinned id ⇒ PK collision ⇒ the base `RoomError` (`repository.py:271-275`) ⇒ **every Ari is stamped `skipped`**. The poison is therefore permanent unless a remedy is named. **Remedy (the implementation pins which one it ships):**
1. **Operator remedy** — purge the poisoned row **child-first** (messages → members → room; NO-ACTION FKs) so the next materialisation re-creates the room;
2. **re-point the constant** `ARI_ROOM_ID` to a free id; or
3. **OR the exclusions** in the UP predicate so a pinned-id row with `system_kind <> 'ari_room'` **is** retired (the retirement then re-opens the pinned id for materialisation).

**RULED 2026-12-04 (round 2, R-A; NF-C4 / NF-A5): remedy (a) — the operator remedy — PLUS a re-open sub-arm.** The remedy is an **identity-scoped self-heal with TWO sub-arms**, covering **both** invisibility modes of the pinned id:

| Sub-arm | Condition (the row under `ARI_ROOM_ID`) | Action | DOWN inverse |
|---|---|---|---|
| **(i) FOREIGN squat** | the row at the pinned id that is **NOT the nest room by identity** — `system_kind IS NULL OR system_kind <> 'ari_room'` (the recorded **R-A(i)** condition) **OR** `tree_root_id <> '<NEST_SCOPE_ID>'` (**N5** — a **non-sentinel** row at the pinned id is routed here) — **ANY state** (`active` or `closed`) | **child-first DELETE — the SQL TRIO** (UP branch 2, below): `DELETE FROM room_messages` → `DELETE FROM chatroom_members` → `DELETE FROM chatrooms`, **ONE transaction**, identity-scoped to the pinned id — it **reproduces `RoomRepository.purge_room`'s child-first order** (messages → members → room; NO-ACTION FKs) — the PK is freed and materialisation proceeds. **A `.sql` migration cannot call the Python repository method** — the trio **IS** the ruled mechanism (leader ruling **B1-MIG**, quoted below). The PG mirror carries the trio **byte-identically** (§4) | **NONE — BY CONSTRUCTION** (it removes a corrupt/foreign row; the rollback cannot resurrect it). **Irreversibility DISCLOSED** below. |
| **(ii) CLOSED `ari_room`** | `system_kind = 'ari_room'` **AND** `tree_root_id = '<NEST_SCOPE_ID>'` (**N5** — the scope guard: the re-open arm touches **only** the **nest-scoped** row; a row at the pinned id that is **not** nest-scoped is routed to the **DELETE** arm (i), never re-opened) **AND** `state <> 'active'` (reachable only via an old binary or a manual close — the new binary never closes it per R-2) | **RE-OPEN to active**: `state='active'`, `closed_at=NULL` — the **message log is preserved** | **re-close** — a **second DOWN statement** (§3.4): `state='closed'` + `closed_at='<STAMP>'`. The **original `closed_at` is unrecoverable** (the UP set it to NULL) and that is **DISCLOSED**; the row's **STATE** is restored exactly, its **TIMESTAMP** is not |

**ID CONVENTION (NA-2 — the finding-id families do not collide):** `B<n>` denotes the approver/leader blockers of the **design / exec / test** lanes; **`B<n>-MIG`** denotes the blockers that landed in **THIS** (the migration) artifact. The two families never share a label, so `B1-MIG` (the R-A(i) child-first DELETE trio, below) is never confused with `B1` (the owner-demote fix in `plan-overview.md`) and `B3-MIG` (the M-10(i) irreversibility disclosure) is never confused with `B3` (the revive re-arm).

**LEADER RULING 2026-12-04 (B1-MIG — the R-A(i) MECHANISM; recorded as issued):** *"(a) SQL child-first DELETE trio in the migration — messages → members → room, ONE transaction, PG mirror byte-identical, reproducing purge_room's child-first order. Ground: the landing surface is a .sql migration (it cannot call a Python repository method); an equivalent trio is behaviorally identical to the ruled mechanism, keeps the migration self-contained with no new task and no ordering dependency on a Python step, and makes MC-7(a)/G-16 true as written. My ruling's intent was the MECHANISM (identity-scoped child-first delete), not the literal function name. No new task; SQL branch 2 becomes the DELETE trio; MC-7(a)/G-16 stay as written."* → **B1-MIG's landing in this document: the UP's branch 2 IS the DELETE trio (§3.2 below); the PG mirror carries it byte-identically (§4); the DOWN gains the re-close clause for sub-arm (ii) (§3.4); MC-7(b) is corrected and MC-7 gains the mis-scoped case (§7). No new task; no Python ordering dependency.**

Ground: a closed row keeps the single-column PK and is **invisible to the S14 re-read** (the `state='active'` filter) ⇒ the INSERT collides ⇒ every Ari is skipped **permanently** — the round-1 remedy could never self-heal.

**The amended UP — THREE branches, ONE transaction** (the retirement arm; the **DELETE trio** — sub-arm (i); the **re-open** sub-arm (ii)). The branch order is immaterial to correctness (the trio and the re-open touch **disjoint** rows), but the numbering is the leader's (**branch 2 = the trio**).

**Branch 1 — the retirement:**

```
UPDATE chatrooms
   SET state = 'closed',
       closed_at = '<STAMP>',
       updated_at = '<STAMP>'
 WHERE system_kind = 'ari_room'
   AND state = 'active'
   AND room_id <> '<ARI_ROOM_ID>'
   AND tree_root_id <> '<NEST_SCOPE_ID>';
```

**Branch 2 — the R-A(i) child-first DELETE trio (sub-arm (i); leader ruling B1-MIG).** The `EXISTS` guard is **identity-scoped**: it fires **only** when the row at the pinned id is **not** the nest room (so the live nest room's own messages and members are never touched); the `COALESCE` wrappers make the test **NULL-safe** on both columns (`system_kind` may be NULL for a user room):

```
DELETE FROM room_messages
 WHERE room_id = '<ARI_ROOM_ID>'
   AND EXISTS (SELECT 1 FROM chatrooms
                WHERE chatrooms.room_id = '<ARI_ROOM_ID>'
                  AND NOT (COALESCE(chatrooms.system_kind, '') = 'ari_room'
                           AND COALESCE(chatrooms.tree_root_id, '') = '<NEST_SCOPE_ID>'));

DELETE FROM chatroom_members
 WHERE room_id = '<ARI_ROOM_ID>'
   AND EXISTS (SELECT 1 FROM chatrooms
                WHERE chatrooms.room_id = '<ARI_ROOM_ID>'
                  AND NOT (COALESCE(chatrooms.system_kind, '') = 'ari_room'
                           AND COALESCE(chatrooms.tree_root_id, '') = '<NEST_SCOPE_ID>'));

DELETE FROM chatrooms
 WHERE room_id = '<ARI_ROOM_ID>'
   AND NOT (COALESCE(system_kind, '') = 'ari_room'
            AND COALESCE(tree_root_id, '') = '<NEST_SCOPE_ID>');
```

**Branch 3 — the re-open (sub-arm (ii)); the `tree_root_id` guard is the N5 scope guard:**

```
UPDATE chatrooms
   SET state = 'active',
       closed_at = NULL,
       updated_at = '<STAMP>'
 WHERE room_id = '<ARI_ROOM_ID>'
   AND system_kind = 'ari_room'
   AND tree_root_id = '<NEST_SCOPE_ID>'
   AND state <> 'active';
```

**Idempotency:** all three branches are guarded — branch 1's `state = 'active'`, branch 2's identity-scoped `EXISTS` (after the trio the row is **gone**, so a re-run matches **0 rows**), branch 3's `state <> 'active'` — so a re-run matches **0 rows** for anything already in the target state, while a row flipped by a later writer is caught again.

**The self-heal is branch 2 (the trio); branch 3 is the re-open.** The same decision is recorded in `design-decisions.md` §Q1.2(c) and `plan-overview.md` §9 item 10.

| Clause | Why it is there |
|---|---|
| `system_kind = 'ari_room'` | Selects only the machinery-created system rooms. An agent-created room has `system_kind IS NULL` (`daemon/repositories/room/repository.py:545` writes it only when the caller passes it, and no agent-facing verb passes it) ⇒ **user rooms are never touched**. |
| `state = 'active'` | **The idempotency guard** — a second run matches 0 rows. It also means already-closed rooms keep their original `closed_at` (so the DOWN cannot re-open them — see §3.4). |
| `room_id <> '<ARI_ROOM_ID>'` | **The nest room is never retired.** Without this clause, a re-run of the migration *after* the nest room has been materialised would close the live nest room. This clause is what makes the migration safely re-runnable in a live system. |
| `tree_root_id <> '<NEST_SCOPE_ID>'` | Defence in depth: no nest-scoped row is retired even if it somehow carries a different id. |
| `SET state='closed', closed_at='<STAMP>'` | A **state transition**, not a deletion. `closed_at` is a TEXT ISO-8601 stamp, matching `_utc_now_iso()`'s format (`daemon/repositories/room/repository.py:145-146`) — the literal is written in that exact shape, e.g. `2026-12-04T00:00:00+00:00`. |
| `SET updated_at='<STAMP>'` | Keeps the row's modification stamp consistent with the transition (the room domain stamps `updated_at` on every mutation, `repository.py:680-682`). |
| `AND state <> 'active'` (branch 3) | The **re-open idempotency guard** — a second run matches 0 rows for a row the UP already re-opened. |
| `AND tree_root_id = '<NEST_SCOPE_ID>'` (branch 3) | The **N5 scope guard** — the re-open arm touches **only** the nest-scoped row at the pinned id. A row at the pinned id that is **not** nest-scoped is **never** re-opened; it is routed to the **DELETE** arm (branch 2). |
| `AND EXISTS (SELECT 1 FROM chatrooms …)` (branch 2) | The **identity scope** of the child-first trio — the child DELETEs fire **only** when the row at the pinned id is **not** the nest room, so the live nest room's own messages and memberships are never touched. The sub-select reads `chatrooms` **before** the room row is deleted (child-first order), which is why the guard is `EXISTS` and not a join. |
| `AND NOT (COALESCE(system_kind,'') = 'ari_room' AND COALESCE(tree_root_id,'') = '<NEST_SCOPE_ID>')` (branch 2) | The **NULL-safe** complement of the nest-room identity: a user room (`system_kind IS NULL`) at the pinned id **is** a foreign squat and **is** deleted; the nest room itself (by kind **and** scope) is **never** deleted. `COALESCE` keeps the predicate NULL-safe and portable across SQLite and PostgreSQL (both treat `NULL = 'x'` as NULL, not TRUE). |

**No `;` inside the statement body other than the terminator** — the runner splits on `;` after stripping comments (`runner.py:670-673`).

### 3.3 The stamp literal — deterministic, not `CURRENT_TIMESTAMP`

The reference DML migration uses `CURRENT_TIMESTAMP` (`20260811_000001…sql:28-39`). **This migration must NOT**: a `CURRENT_TIMESTAMP` value is unknowable to the DOWN, so the DOWN could not be a real inverse. The stamp is therefore a **fixed literal** written identically in:

1. the `.sql` UP,
2. the `.sql` DOWN,
3. the PG mirror in `_ensure_postgres_columns` (`daemon/manager.py:9562-9573`).

One stamp, three places, character-for-character.

### 3.4 The DOWN (a real inverse, not a documented no-op)

```
UPDATE chatrooms
SET state = 'active',
closed_at = NULL,
updated_at = '<STAMP>'
WHERE system_kind = 'ari_room'
AND state = 'closed'
AND closed_at = '<STAMP>'
AND room_id <> '<ARI_ROOM_ID>'
AND tree_root_id <> '<NEST_SCOPE_ID>';

UPDATE chatrooms
SET state = 'closed',
closed_at = '<STAMP>',
updated_at = '<STAMP>'
WHERE room_id = '<ARI_ROOM_ID>'
AND system_kind = 'ari_room'
AND tree_root_id = '<NEST_SCOPE_ID>'
AND state = 'active'
AND updated_at = '<STAMP>';
```

**The second DOWN statement is the R-A sub-arm (ii) re-close (B4).** Its discriminator is `updated_at = '<STAMP>'` — the stamp the UP's branch 3 wrote when it re-opened the row — so it re-closes **exactly** the row the UP re-opened, and it matches **0 rows** when the UP never re-opened anything. The `<STAMP>` literal is the **same** one the UP uses (§3.3: one stamp, three places, character-for-character) — no second literal is introduced.

**DISCLOSURE (B4) — the original `closed_at` is unrecoverable:** the UP's re-open sets `closed_at = NULL`, so the pre-migration timestamp of that closed `ari_room` row is **destroyed** and the DOWN cannot restore it. The DOWN restores the row's **STATE** exactly (`closed`) and writes the **migration's own stamp** in `closed_at`; the **TIMESTAMP** is not restored. This is a **lossy timestamp, not a lossy row** — and it is the only such case in the migration.

**Why this is a real inverse — RESTATED for R-A (the self-heal row is EXCLUDED):** the `closed_at = '<STAMP>'` equality re-opens **exactly** the rows this migration closed (the stamp is the discriminator) and **cannot** re-open a row that was closed before the migration (its `closed_at` differs) — so the DOWN does not resurrect a room the operator had closed on purpose. **The one exception, by construction: the sub-arm-(i) self-heal row — the FOREIGN `system_kind` squat deleted under the pinned id — has NO DOWN inverse** (it was a corrupt/foreign row; deleting it is the remedy). The DOWN therefore restores the **retired per-tree rows** exactly, and the self-heal deletion is **irreversible** — **DISCLOSED**. The sub-arm-(ii) re-open (a closed `ari_room` under the pinned id) IS reversible: its DOWN re-closes the row with its original `closed_at`.

**NC-1 — the fixed stamp literal shortens the 14-day P-close grace — GENERAL disclosure (not only the rollback + re-apply cycle):** the GC's P-close arm purges a closed room when `closed_at < now − 14 days` (`daemon/services/room_gc.py:359-373` — the `close_cutoff` comparison) ⇒ **every** row this migration retires carries the migration's own stamp, so its remaining grace is `14 days − (the age of <STAMP>)` — **ZERO** for a stamp that is already more than 14 days old (a **late apply**), and zero for every row after the wall clock passes the stamp. **This is stated generally, not only for the rollback + re-apply cycle** (which A-12 covers). The consequence is the intended retirement semantics (the legacy rooms are meant to disappear) — disclosed so the operator is never surprised by an early purge.

**A-12 — disclosed consequence of the fixed literal:** every retired row carries the **same** literal stamp, so a **rollback + re-apply** cycle re-closes those rows with that stamp and the P-close arm (`daemon/services/room_gc.py:360-373`, purge when `closed_at < now − 14 days`) treats them as **immediately purgeable** once the wall clock is more than 14 days past `<STAMP>`. That is the intended retirement semantics (the legacy rooms are meant to disappear, and their log is the per-tree log the nest replaces) — disclosed so the operator is not surprised by an early purge after a rollback + re-apply.

**Why it is not a "commented/inert DOWN":** the house rule is explicit — *"a passive rollback under `rollback_safe=1` is a false disclosure — the ledger row clears while the column persists"* (`ari-room/decisions.md:49` — **D-AR-7**, the migration/upgrade-path ruling; **NC-3** — the earlier `:62` pointer was wrong: that line is the durable-marker paragraph, not the passive-rollback rule; the forward-only no-op shape is `SELECT 1;` with an explicit statement, `20260811_000001…sql:41-45`). This file's DOWN is neither.

**Mechanics of the rollback path** (`daemon/migrations/runner.py:742-807`): a rollback requires a non-empty DOWN (`:761-762`); a DOWN-side precondition failure would skip the SQL but still clear the ledger row (`:767-803`) — the cleared ledger is what makes a re-apply possible (`daemon/migrations/README.md:119-126`). Our DOWN has no precondition, so it always runs.

### 3.5 The apply mechanics the implementer must know

- **One transaction per migration** (`engine.begin()`, `runner.py:659`) and the **ledger row is written inside the same transaction** (`:728-735`) — the retirement and its ledger entry are atomic.
- The ledger row carries the SHA-256 **of the raw file bytes** (`runner.py:86-90`, `:231-241`, `:581-589`) — **editing the file after it has been applied invalidates the fingerprint**; the house rule is to never re-cut an applied migration (`research-findings-mig-ids.md` §1; `ari-room/decisions.md:49`).
- Discovery is sorted by version string (`runner.py:325`, `:362`); pending = not in the ledger (`:422-430`).

---

## 4. The PostgreSQL mirror (mandatory)

**PG never replays `.sql`.** `run_pending_migrations` returns early for PostgreSQL (`daemon/migrations/runner.py:837-842`); a fresh PG database gets its schema from `SQLModel.metadata.create_all` at manager init, and an **existing** PG database evolves through `InstanceManager._ensure_postgres_columns` (**NA-1** — the class is `InstanceManager`, `daemon/manager.py:665`) (`daemon/manager.py`). Therefore:

> **Every `.sql` that changes data must also add the equivalent statement to `_ensure_postgres_columns`, kept BYTE-IDENTICAL, so the two paths converge on the same final state.**
>
> **B1-MIG — the mirror carries ALL THREE UP branches, including the child-first DELETE trio, byte-identically** (the trio's three `DELETE` statements are added to the mirror in the same order, with the same `EXISTS`/`COALESCE` guards and the same `<ARI_ROOM_ID>` / `<NEST_SCOPE_ID>` literals). The mirror is therefore **self-contained**: no Python step, no repository method, no ordering dependency.

This is the house's own stated convention (`20260811_000001…sql:12-45`, and its sibling `20260810_000001_fix_idle_gate_stuck_task_flags.sql:27`).

**Placement:** `daemon/manager.py`, in the room-column block that already carries the room PG mirrors (`:9562-9573` — `room_messages.resolution_warnings`, `room_messages.tags`, `chatrooms.system_kind`). The mirror is the **UP statement text**, verbatim, including the same `<STAMP>` literal.

**Idempotency on the PG path:** `_ensure_postgres_columns` runs on **every** PG boot, so the mirror is a repeated statement — the `state='active'` guard makes every run after the first a no-op ✓.

**Ordering:** the mirror must run **before** the room service is used at boot. The room columns' block already runs in the manager's schema-ensure pass, so placing the statement there preserves the ordering.

---

## 5. The rollback procedure (executable, in order)

**Rollback target:** the daemon returns to the **per-tree** behaviour, and the retired legacy rooms are re-opened.

| Step | Required daemon state | Vehicle (**W-5**) | Action | Verification |
|---|---|---|---|---|
| R-1 | daemon **restarted with the switch off** | systemd unit edit + restart | **Stop the auto-join from materialising the nest room** — set `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED=0` (read at call time — `daemon/_env_flag.py:88`; the resolver's only call site **today** is `daemon/services/joined_room_context.py:199` — **the boot pass adds a second** (NF-A3)) and restart the daemon. | The env var is present in the daemon's environment; no new `ari_room` row appears after the restart. |
| **R-2** | daemon **running with the switch off** (R-1) — or fully STOPPED; the switch-off state is sufficient because nothing can re-materialise the room | **W-5 — the vehicle**: `RoomRepository.purge_room(room_id=ARI_ROOM_ID, reason="rollback-R2")` (the existing child-first transaction, `daemon/repositories/room/repository.py:1240-1285`) **or** three explicit DELETEs (messages → members → room) in ONE transaction | **RULED (M-9, 2026-12-04) — delete the nest room row explicitly, CHILD-FIRST**: messages → memberships → room, in ONE transaction (NO-ACTION FKs ⇒ the child order is mandatory). **FIX-LOSS DISCLOSURE: every message posted to the nest room during the rolled-back window is LOST** (house doctrine: a disclosed loss beats an undisclosed one). | `SELECT COUNT(*) FROM room_messages WHERE room_id = ARI_ROOM_ID` == 0; `SELECT COUNT(*) FROM chatroom_members WHERE room_id = ARI_ROOM_ID` == 0; `SELECT COUNT(*) FROM chatrooms WHERE room_id = ARI_ROOM_ID` == 0. **Why it is explicit:** an old binary's room GC has **no immunity** for the pinned id — it scans every active room, never consults `tree_root_id`, and P-idle purges the room child-first, destroying the message log anyway; a later re-promote then re-materialises an **empty** room. An unmanaged zombie room in the old binary is worse than honest message loss. |
| R-3 | daemon **STOPPED** (the ledger write must not race a boot) | **W-5 — the vehicle**: `MigrationRunner.rollback_migration("20261204_000000")` (`daemon/migrations/runner.py:742-807`) **on SQLite only**. **PG-SPECIFIC (W-5):** the `.sql` runner is a **NO-OP** on PG (`runner.py:837-842`) and `rollback_migration` has **zero production callers** ⇒ the **DOWN is executed directly** against the PG database (the mirrored inverse UPDATE) and the **ledger line is N/A** (no `schema_migrations` row exists for this version on PG) | **Roll the migration back** — the DOWN re-opens exactly the retired rows (SQLite via the runner; PG via the direct statement). | `SELECT COUNT(*) FROM chatrooms WHERE system_kind='ari_room' AND state='active'` returns the 17 (or however many) legacy rows; on SQLite the ledger row for the version is cleared. |
| R-4 | daemon **STOPPED** during the binary swap, then restarted on the old binary | the release `current` switch | **Revert the code** to the pre-lane binary (the lane's own commit range). The old binary's `get_system_room(tree_root_id, …)` is tree-scoped, so the per-tree rooms are found again. | The old binary boots; `chatrooms.system_kind` and `chatrooms.tree_root_id` are unchanged (no schema change ⇒ **the old binary needs no schema repair**). |
| R-5 | daemon **STOPPED** for the apply, then restarted | **W-5 — the vehicle**: the SQLite runner re-applies the version (the ledger row was cleared at R-3); on **PG** the mirrored UP re-runs at the next boot via `_ensure_postgres_columns` (**B1-MIG — the mirror carries the DELETE trio byte-identically, so the self-heal re-runs on PG too**) | **Re-apply the migration** when rolling forward again: the UP re-retires the legacy rows, the guard makes the second run a no-op on the nest room, and the **M-10 self-heal arm re-retires any foreign pinned-id row**. | `SELECT COUNT(*) FROM chatrooms WHERE system_kind='ari_room' AND state='active'` returns 0 (the nest room is the only active `ari_room` row, and it is materialised at boot — M-2/T-1 — or lazily, depending on the deployed binary). |

**Roll-forward alternative (no rollback needed):** if the failure is confined to the *prune* or the *GC immunity*, disable the relevant switch instead of rolling back the migration:
- `ENSEMBLE_ROOM_ARI_PRUNE_ENABLED=0` — stops the 7-day prune (the sweep reads it at call time).
- `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED=0` — stops the auto-join entirely (no new memberships; existing ones stay).

Both are ENV-only, default ON, and read at call time — the D-AR-6 shape (`ari-room/decisions.md:48`; `daemon/services/joined_room_context.py:136-151`).

**NC-2 — in the PRESCRIBED rollback path, the DOWN's SECOND statement matches 0 ROWS.** Step **R-2** deletes the pinned-id row child-first (messages → memberships → room, by the M-9 ruling), so by the time **R-3** runs the DOWN, the row the DOWN's second (re-close) statement targets **no longer exists** ⇒ that statement matches **0 rows** in the live rollback path. The sub-arm (ii) "real inverse" is therefore exercised **only in the migration-test path** — MC-4 applies the UP and then the DOWN **without** the R-2 purge in between, so the re-close clause is proven there. The clause's job in the live path is the case R-2 does **not** cover: a row that was **re-opened but not purged** (the re-open is what the UP does; R-2's purge is the operator's separate choice).

**Data safety of the rollback:** the **retirement** destroys nothing — it is a state transition, and the DOWN is its exact inverse. **The one exception, disclosed (leader ruling B1-MIG): the M-10(i) self-heal row — and its messages and memberships — is irreversibly deleted by the child-first DELETE trio** (disclosed — **B3-MIG**)** (branch 2, §3.2); the trio has no inverse by construction. The **rollback procedure**, however, is **FIX-LOSS by ruling (M-9)**: step **R-2** deletes the nest room's messages and memberships **child-first**, and every message posted to the nest room during the rolled-back window is **LOST** — disclosed here, in the R-2 row, and in §8. Apart from that disclosed loss, a rollback is strictly *more* permissive (the 17 legacy rooms become readable again) and never destructive to an instance.

---

## 6. Rollback-safety reasoning, per house rule

| House rule | How this migration satisfies it |
|---|---|
| **One file `YYYYMMDD_HHMMSS_<slug>.sql`, unique version prefix** | §3 — one file; the prefix is confirmed unique before commit (a duplicate raises `DuplicateMigrationVersionError` **before** any apply, `runner.py:305-360`). |
| **`-- UP` required** | §3.1 — present; the runner raises `ValueError` without it (`runner.py:118-122`). |
| **`-- DOWN` must be a real inverse OR an explicitly documented forward-only no-op — never a commented/inert DOWN** | §3.4 — a **real inverse**, keyed on the migration's own stamp so it cannot re-open unrelated rooms: the retired per-tree rows are re-opened **exactly**, **and** the R-A sub-arm (ii) row is re-closed (B4). **The one exception is the M-10(i) self-heal row, which is irreversibly deleted (disclosed — **B3-MIG**)** — the DELETE trio has no inverse by construction. |
| **DML must be idempotent + guarded, portable across drivers** | §3.2 — the `state='active'` guard makes a re-run a 0-row no-op; the statement is plain ANSI UPDATE (no dialect-specific construct). |
| **A DUAL-DRIVER NOTES header; the PG counterpart byte-identical in `_ensure_postgres_columns`** | §3.1 + §4 — one stamp, three places, character-for-character. |
| **Additive-only, no destructive DDL, no data loss** | §1 — **no DDL at all**; §2.2 — the retirement is a state transition, not a delete, and it **destroys nothing**. **The one exception, disclosed: the M-10(i) self-heal row — and its messages and memberships — is irreversibly deleted by the child-first DELETE trio** (disclosed — **B3-MIG**)** (leader ruling B1-MIG); the row is a corrupt/foreign squat at the pinned id, and the rollback cannot resurrect it. |
| **Model ↔ SQL ↔ PG-mirror three-way lockstep** | §1 — nothing moves, so the lockstep is trivially preserved (`PINNED_COLUMNS` untouched). |
| **Every string column TEXT, ISO-8601 TEXT stamps** | The stamp literal is ISO-8601 TEXT in the `_utc_now_iso()` shape (`repository.py:145-146`). |
| **`IF NOT EXISTS` on CREATEs** | N/A — this file creates nothing. |
| **No semicolons in comments** | §3.1 — explicit instruction in the header spec. |
| **Test pins: execute the real file via the runner and assert on the live schema/state** | §7. |
| **Old-binary compatibility** | §1 — no schema change ⇒ an old binary reads the migrated database without error; §5 R-3. |
| **No live promote** | The lane stages only (plan-overview Phase 8); the promote ceremony is the operator's (`ari-room/decisions.md:218`). |

---

## 7. The migration test (specification)

**NEW file:** `tests/migration/test_retire_per_tree_ari_rooms.py` (the house's per-migration parity directory — precedent `tests/migration/test_reconcile_stuck_tasks.py`). **A-7:** the test-case ids below are **MC-1…MC-7** (renamed off the architecture-review **amendment-id series**, which they collided with).

**Harness:** `tests/helpers/migration_execution.py` — `make_migration_engine(tmp_path, name, *, busy_timeout_ms)` (`:81-119`, a fresh file-backed SQLite with FK pragma ON and **no** `create_all` — "everything the migration-execution tests see is what the RUNNER's execution built") and `apply_migration_file(engine, filename)` (`:127-139`, parse + the **real** `MigrationRunner.apply_migration`). Add the filename constant beside the existing ones (`:31-40`).

**B5 — THE PREREQUISITE SEQUENCE (the harness creates NO schema, so the prerequisites MUST be applied through the runner first).** `make_migration_engine` does **not** call `create_all` (`:81-119`), so the test applies the prerequisite migrations **in order, through the runner**, before the file under test:

```
apply_migration_file(eng, CHATROOM_TABLES_MIGRATION_FILENAME)    # 20261115_080000_create_chatroom_tables.sql
apply_migration_file(eng, TAGS_SYSTEM_KIND_MIGRATION_FILENAME)   # 20261203_000000_add_room_tags_and_chatroom_system_kind.sql
apply_migration_file(eng, RETIRE_PER_TREE_ARI_ROOMS_MIGRATION_FILENAME)   # the file under test
```

The first creates `chatrooms` / `chatroom_members` / `room_messages`; the **second is load-bearing** — it is the migration that adds `chatrooms.system_kind` (`ALTER TABLE chatrooms ADD COLUMN system_kind TEXT`), the column the UP's predicate reads; without it the UP hits `no such column: system_kind`. The pattern is the house precedent (`tests/unit/repositories/test_room_models_and_migration.py:90-95`, which applies its two prerequisites before asserting).

**NC-7 — the silent-skip hazard this sequence exists to avoid:** the runner's `no such column` branch (`runner.py:708-711`) **skips the statement and still writes the ledger row** (`runner.py:728-735`) ⇒ a migration applied **without** its prerequisites is **recorded as applied while retiring nothing**, and its SHA-256 (`:90`) is sealed so it can never re-run. `no such table` is skipped only for `CREATE` statements (`runner.py:689-702`) — an `UPDATE`/`DELETE` against a missing table is a **real error**, so the `chatrooms` table is a hard prerequisite too. **The prerequisite sequence is therefore part of the test's contract, not an optional convenience.**

**The cases:**

| # | Case | Assertion |
|---|---|---|
| MC-1 | The file's identity | The name matches `\d{8}_\d{6}_retire_per_tree_ari_rooms\.sql`; the version prefix is unique across `daemon/migrations/versions/` (no `DuplicateMigrationVersionError` from `discover_migrations`). |
| MC-2 | The UP retires exactly the legacy rows **and** re-opens a **nest-scoped** closed `ari_room` under the pinned id (R-A sub-arm (ii); **N5** — the re-open arm carries `AND tree_root_id = '<NEST_SCOPE_ID>'`) | Seed 3 legacy rows (`system_kind='ari_room'`, `state='active'`, `name='ari-room'`, `tree_root_id == owner_instance_id`), 1 **user** room (`system_kind IS NULL`, `state='active'`), 1 **already-closed** `ari_room` row (with a different `closed_at`), and 1 row carrying the pinned `ARI_ROOM_ID` (the nest room). Apply the file. Assert: the 3 legacy rows are `state='closed'` with `closed_at == '<STAMP>'`; the user room is **untouched**; the already-closed row keeps its **original** `closed_at`; the pinned-id row is **untouched** (still active). |
| MC-3 | **Idempotency** | Apply the file a second time (the runner skips an applied version — so instead: re-run the **statement** directly, or clear the ledger row and re-apply). Assert: 0 rows changed; the nest room is still active. |
| MC-4 | The DOWN is a real inverse **for the retired rows** — and the self-heal row is **excluded** (R-A: irreversible by construction) | Roll back the version (`runner.py:742-807`). Assert: the 3 legacy rows are `state='active'` with `closed_at IS NULL`; the already-closed row is **still closed** (its stamp differed); the user room and the pinned-id row are untouched. |
| MC-5 | The PG mirror is byte-identical | A source-level assertion that the statement text in `daemon/manager.py` equals the statement text in the `.sql` UP (whitespace-normalised), and that the `<STAMP>` literal is identical in the `.sql` UP, the `.sql` DOWN and the mirror. (The house precedent for byte-identity: `20260811_000001…sql:12-45`.) |
| MC-7 | **The pinned-id self-heal (R-A)** | **NEW (NF-W7):** (a) the pinned id occupied by a **foreign `system_kind`**, in the `active` state ⇒ the UP's self-heal arm **deletes it child-first** (the **SQL trio**, branch 2 — leader ruling **B1-MIG**) and the next materialisation succeeds (the row is gone — the DELETE has no inverse); (b) the pinned id occupied by a **pre-closed `ari_room`** ⇒ the re-open arm (branch 3) restores `state='active'` **with its messages intact**, and the DOWN **re-closes** it — **corrected (B4): the DOWN re-closes it with the migration's own stamp, and the ORIGINAL `closed_at` is unrecoverable** (the UP set it to NULL); the assertion is `state='closed'` after the DOWN, with the disclosure recorded; (c) **NEW (N5)** the pinned id occupied by a **mis-scoped `ari_room`** row (`system_kind='ari_room'` but `tree_root_id <> '<NEST_SCOPE_ID>'`) ⇒ it is **routed to the DELETE arm, not re-opened**: the row and its children are gone after the UP and the next materialisation succeeds. All three variants assert the S14 re-read path proceeds and the join lands |
| MC-6 | **The header's section markers parse correctly (B4)** — and no semicolons in comments (**leader item 6 — the MC-6 count**) | **No semicolon in any comment line** (the splitter hazard, `runner.py:670-673`) **AND the file is PARSED with the runner's OWN regexes** (`re.search(r"--\s*UP\s*\n(.*?)(?=--\s*DOWN\|$)", content, re.DOTALL)` and `re.search(r"--\s*DOWN\s*\n(.*?)\$", content, re.DOTALL)`, `runner.py:118-121`): assert `up_sql` is **non-empty** and holds **exactly** the expected UP statements — **FIVE statements in total** (leader item 6: the trio is THREE DELETEs, not two) (the retirement UPDATE, the **THREE DELETE statements** of the trio — `room_messages`, `chatroom_members`, `chatrooms` — and the re-open UPDATE, **in that order**); assert `down_sql` holds **exactly** the expected DOWN statements (the re-open UPDATE and the re-close UPDATE — in that order); assert `down_sql` does **NOT** contain the DELETE trio (the malformed-DOWN variant would execute it during a rollback); and assert that **no line of the file ends with the literal `-- UP` or `-- DOWN`** other than the two marker lines themselves |

**Do NOT** extend `tests/unit/repositories/test_room_models_and_migration.py` — its `_find_migration()` globs `*_create_chatroom_tables.sql` and asserts exactly one match (`:98-104`); the new file has a different name and does not affect that pin. **Do NOT** touch `PINNED_COLUMNS` (`test_room_migration_runner_execution.py:88-92`) — the column set is unchanged.

---

## 8. The mixed-version window (stated, not hidden)

Between the migration and the code rollout — and again after any rollback — an **old binary** can run against the migrated database:

| Situation | What happens | Why it is acceptable |
|---|---|---|
| An old binary boots after the migration | Its `get_system_room(tree_root_id, …)` is tree-scoped → it does **not** find the nest room (its scope is the sentinel) → it materialises a **per-tree** room again. | The migration is **re-runnable** (§5 **R-5** — **NC-6**: the earlier `R-4` pointer was wrong; R-4 is the **code revert**, R-5 is the **re-apply**) and re-retires those rows. **NC-6 — on SQLite the runner does NOT re-apply an applied version** (the ledger row persists and the file's SHA is sealed): the re-apply path is R-5, which clears the ledger row at R-3 first; on **PG** the mirrored UP re-runs at every boot (§4). The nest room (pinned id) is untouched by the UP's guard. |
| An old binary runs while the new binary runs | Two rooms could exist for a moment (the pinned nest room + a per-tree legacy room). | The legacy room is inert for the new code (the new code resolves **only** by the pinned id). The next migration apply or a manual retire clears it. |
| A new binary runs against a **non-migrated** database | The 17 legacy rows are still ACTIVE `ari_room` rows; the new code ignores them (it resolves by the pinned id) and materialises the nest room at boot (M-2/T-1) or on the first Ari spawn. | The legacy rows are then retired by the migration (which is applied at the next boot — `run_pending_migrations`, `runner.py:809-876`; after a rollback the re-apply is step **R-5** — **NF-A2**, this reference said R-4). No conflict: the nest room and the legacy rooms have different ids and different scopes. |
| **An old binary's GC purges the nest room during the rollback window** | The old binary's room GC has **no immunity** for the pinned-id room: it scans every active room, never consults `tree_root_id` (`daemon/services/room_gc.py:344-346`), and P-idle purges it child-first — **messages and memberships destroyed** (`daemon/repositories/room/repository.py:1255-1290`); a later re-promote re-materialises an **empty** room. | **RULED (M-9, 2026-12-04):** the rollback now **deletes the nest room row explicitly, child-first**, at step **R-2** (§5) — the loss is **disclosed** (FIX-LOSS) rather than accidental. An unmanaged zombie room in the old binary is worse than honest message loss. |

**A-11 — the SQLite/PG repair divergence (disclosed):** the SQLite runner **never re-applies an applied version** (the ledger row persists), while the PG mirror in `_ensure_postgres_columns` **re-runs on every boot** ⇒ after a rollback the two drivers diverge in *when* the retirement re-applies: SQLite waits for the ledger row to be cleared (R-5), PG self-heals at the next boot. The end state is identical — both are idempotent and converge on the same rows; only the timing differs.

**The worst case in every row of that table is "an extra inert room"** — with **one disclosed exception (M-9)**: the rollback window's **nest-room messages are LOST** (R-2 deletes them child-first, by ruling). Never a lost membership outside that room, never a deleted instance.

---

## 9. Pin fan-out for this migration (enumerated up front — D-AR-8)

| Pin / test | Action | Why |
|---|---|---|
| `tests/helpers/migration_execution.py:31-40` | **ADD** the filename constant | The house's per-migration constant home |
| `tests/migration/test_retire_per_tree_ari_rooms.py` | **NEW** | §7 |
| `tests/unit/repositories/test_room_migration_runner_execution.py:88-92` (`PINNED_COLUMNS`) | **NO CHANGE** | No schema change |
| `tests/unit/repositories/test_room_models_and_migration.py:98-104` | **NO CHANGE** | The `_find_migration()` glob does not match the new file's name |
| `daemon/manager.py:9562-9573` (`_ensure_postgres_columns`) | **ADD** the byte-identical mirror — **all three UP branches, including the child-first DELETE trio (B1-MIG)** | §4 |
| `test/packs/group_chat_room_a1b_router_service_tool_pins_unit_test.sh:62` (`EXPECTED_NODES=161` at this freeze — **NF-W2**: the residual `:21`/`:60`/`126` reference is corrected) | **RE-DERIVE** via `--collect-only` when the new test lands; the matching `PACKS.md` row moves (guard: `test_disk_inflight_detector.py:3671`) | The house pack contract (`ari-room/decisions.md:204`) |

**Prompt-artifact hygiene:** this lane edits **no** `agents/*/*.md` file, so the prompt-artifact baseline and the sealed rows are untouched (`ari-room/decisions.md:219`; the POK entry `prompt-baseline-01-edit-stales-row`). The only doc edits are `docs/guidelines/guideline-ari-room.md` (Phase 0), which is **not** a prompt artifact.
