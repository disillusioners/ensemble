# Research Findings — Migrations, Room-ID Resolution, Prior Art, Config, Tests

> **Provenance:** verbatim report of explorer instance `plan-explorer-mig-ids` (`8c0c2d38-bbe3-48c0-9ab3-1037baeb5759`), delivered 2026-12-04. Staged by the planner for the plan-creation worker. Content is the explorer's own, unedited; all citations are `file:line` at worktree HEAD `d9db17884` (branch `feature/ari-nest-room`).

## Confidence: HIGH

## Concise
Rooms are exact-UUID, tree-root-scoped 3-table substrate (chatrooms/chatroom_members/room_messages) with a landed per-tree `ari_room` system-room precedent (D-AR-1..8, migration 20261203_000000); the migration system is SQLite-file + PG-mirror dual-driver with strong DML backfill precedents, and the room test harness is `tests/helpers/room_harness.py` + `tests/helpers/migration_execution.py`. The nest-wide singleton plan must supersede the documented "one room = per tree root" ruling and reuse the DML-migration + auto-join-harness precedents cited below.

---

# 1. MIGRATION CONVENTIONS

**Runner**: `daemon/migrations/runner.py` (894 lines). No alembic — hand-rolled file runner.

### File naming & parsing
- Naming: `{YYYYMMDD}_{HHMMSS}_{description}.sql`; version = regex `^(\d{8}_\d{6})` from the stem (`runner.py:108-111`), name = rest with `_`→space (`:114-115`). Invalid files are skipped with a WARNING, never applied (`:329-330`).
- Header (optional) comments: `-- Migration:`, `-- Created:`, `-- Author:`, `-- Description:` (`daemon/migrations/README.md:74-82`).
- Header markers: `-- MANUAL: TRUE` (auto-apply skips; `runner.py:127-133`) and `-- PRECONDITION: sqlite>=3.35.0` (`runner.py:144-147`; grammar `<engine>>=<semver>`, unknown engines fail CLOSED `:474, :497-501`; malformed marker warns `:161-173`).
- Sections: `-- UP` **required** (regex `:118-122`; missing ⇒ ValueError), `-- DOWN` recommended. Parsing rules: everything before `-- UP` is header; statements separated by `;` (`README.md:128-135`).

### Checksum
- Computed by **the runner**: `MigrationFile.checksum` property = SHA-256 of the raw file bytes (`runner.py:86-90`). Stored on the `schema_migrations` ledger row (`checksum` column, `runner.py:231-241`; written in `_add_ledger_row` `:581-589`) at apply time. Ledger columns: `version (PK), name, applied_at, execution_time_ms, checksum, precondition, skip_reason` (`:232-241`).

### Ordering & duplicate guard
- Discovery: all `*.sql` glob, **sorted by version string** (`runner.py:325, :362`). Pending = version not in ledger (`:422-430`).
- Duplicate version prefix (two files sharing `YYYYMMDD_HHMMSS`) ⇒ `DuplicateMigrationVersionError` naming BOTH files, raised in `discover_migrations` BEFORE any apply (`:305-360, :364-420`). Precedent: two files shipped under `20261018_000001` and `20260628_000002` deadlocked boots (`:41-45`).
- Boot application: `run_pending_migrations` (`:809-876`). **PostgreSQL is a NO-OP** (`:837-842`): fresh PG gets schema from `SQLModel.metadata.create_all` (manager init), existing PG evolves via `EnsembleManager._ensure_postgres_columns` in `daemon/manager.py` — **every .sql that adds schema must also extend `_ensure_postgres_columns` with an idempotent statement** (`:823-836`). The PG early-return MUST stay ahead of the duplicate guard (`:844-851`).

### Apply semantics (`apply_migration`, `runner.py:619-740`)
- Precondition evaluated before any SQL; failure ⇒ skip-ledger row with `skip_reason`, WARNING, never fails boot, never re-fires (`:639-645, :592-617`; `README.md:92-113`).
- One transaction per migration (`engine.begin()`, `:659`); full-line `--` comments stripped before the `;` split (`:670-673` — defensive, see `20260627_000003` in-comment semicolon); idempotent skip branches for `duplicate column name` / `no such table` (CREATE-only) / `already exists` / `no column` / `has no column` (`:678-721`); **ledger row persists inside the same txn** (`:728-735`).
- Rollback (`rollback_migration`, `:742-807`): requires non-empty DOWN (`:761-762`); DOWN-side precondition failure skips the SQL but still clears the ledger row (`:767-803`) — the cleared ledger is load-bearing for re-apply (`README.md:119-126`).

### House rules (stated in-tree)
- **Additive-only / rollback_safe**: new columns are nullable ADD COLUMN; "Rollback = drop the 3 tables + delete the migration row (additive-only; `rollback_safe=true`)" (`daemon/repositories/room/models.py:38-48`). D-AR-7: "**ONE migration, TWO nullable columns** ... live DOWN on both (PRECONDITION `sqlite>=3.35.0`) ... **no new table; no backfill**"; **re-cutting an applied migration is rejected** ("widening the base migration `20261115_080000` breaks every DB that already ran it") (`.agents/shared/planning/ari-room/decisions.md:62`; `plan-overview.md:43`).
- **No destructive DDL / no data rewrite in column-add migrations**: "additive-only, no data rewrite" is stated in the header of `20261203_000000_add_room_tags_and_chatroom_system_kind.sql:5` and `20261116_083000_add_room_resolution_warnings.sql:35-37`.
- **Old-binary compatibility**: the PRECONDITION mechanism (skip-ledger, never boot-fail) — canonical example `20260915_120001_drop_projects_critical_notes_json.sql` (`README.md:115-117`).
- **DOWN content**: real inverse SQL (child-table drops BEFORE parent for NO-ACTION FKs, `20261115_080000:76-80`) OR an explicit documented forward-only no-op (`SELECT 1;` — `20260811_000001_reconcile_stuck_tasks...sql:41-45`). A "commented/inert DOWN" is **explicitly rejected**: "a passive rollback under `rollback_safe=1` is a false disclosure — the ledger row clears while the column persists" (`decisions.md:62`).
- **IF NOT EXISTS mandatory** on boot-applied CREATEs — create_all runs first on the boot path, so a bare CREATE would silently no-op through the runner's idempotent branch (`20261115_080000:60-68`).
- **No semicolons inside comments** (splitter hazard) (`20261115_080000:70-74`; `runner.py:662-668`).
- **Column-type conventions**: every string column TEXT on both drivers (never VARCHAR), ISO-8601 TEXT timestamps, JSON via `JSONBType`, BigInteger for seq (`models.py:50-54`; `20261115_080000:42-45`).
- **Dual-driver notes block is house style**: every room migration carries a "DUAL-DRIVER NOTES" section naming the SQLite runner path and the PG `_ensure_postgres_columns`/create_all path (`20261116_083000:27-37`; PG mirror at `manager.py:9562-9573` for `tags`/`system_kind`).
- **Model lockstep is TESTED**: `tests/unit/repositories/test_room_models_and_migration.py` executes the real files through the real runner and pins columns/FK shape/DOWN order/index lockstep on the LIVE schema (docstring `:9-16, :28-35`); runner mechanics pins live in `test_room_migration_runner_execution.py` (`:14-16`).

### CRITICAL — DATA migration (DML) precedents
The house sanctions DML inside migrations; several shipped examples:

1. **Guarded idempotent UPDATE backfill** — `daemon/migrations/versions/20260424_000001_backfill_null_project_ids.sql:73-127`: "`-- Idempotent: UPDATE with WHERE ... IS NULL affects 0 rows on subsequent runs`" then `UPDATE job_queue_items ...` / `UPDATE dead_letter_items ...`.
2. **Portable cross-driver row repair** — `20260811_000001_reconcile_stuck_tasks_with_terminal_jobitems.sql:12-45`: "The UPDATE uses the portable ANSI `WHERE EXISTS` subquery form so the same SQL works on both SQLite and PostgreSQL. The `status IN ('paused','pending')` guard makes the migration idempotent ... DUAL-DRIVER NOTES: ... Existing PostgreSQL databases receive the equivalent UPDATE statement from `EnsembleManager._ensure_postgres_columns` ... **The statement is kept byte-identical so the two paths converge on the same final state**" — UP is one UPDATE `:28-39`; DOWN is the documented no-op `SELECT 1;` `:41-45`. Its PG counterpart and test: `tests/migration/test_reconcile_stuck_tasks.py`; sibling `20260810_000001_fix_idle_gate_stuck_task_flags.sql:27` ("UPDATE statements from `EnsembleManager._ensure_postgres_columns`").
3. **NULL backfill via computed value** — `20260627_000001_virtual_job_work_id.sql:54`: `UPDATE task SET work_id = lower(hex(randomblob(16))) WHERE work_id IS NULL;`.
4. **Normalization UPDATE as idempotent pre-step before a unique index** — `20261025_140000_add_mission_open_epoch_unique_index.sql:23-49`: "The normalization UPDATE below is the IDEMPOTENT pre-step for ... (no destructive DDL). The normalization UPDATE only moves rows from ...".
5. **Cutover-bounded seed UPDATE** — `20261109_021154_create_memoir_v2_tables.sql:195-196`: `UPDATE memoir_episodes SET poignancy_status = 'legacy' WHERE poignancy_status IS NULL AND created_at < '2026-11-09 00:00:00';`.
6. **Dedupe-DELETE before unique index** — `20260619_000003_add_unique_instance_mappings.sql:35-46` and `20260619_000004_add_unique_job_watchers.sql:49-57`: "The DELETE must run before the index".
7. **Table-rebuild row carry** (heaviest precedent) — `20260402_000001_rename_session_to_instance.sql` creates `_new` tables and carries rows: `INSERT INTO instances (...) SELECT ...` `:53`, `instance_mappings :80`, `schedule_executions_new :108`, `projects_new :138`, `job_queue_items_new :173`, `message_queue_new :206`; DOWN back-inserts (`20260627_000002_drop_job_watchers_fk.sql:132, :183`).
8. **Boot-time repair code path** (row repair outside SQL): the room boot regen pass — "Best-effort by contract ... the caller (manager boot hook) wraps failures in try/except per the house boot-pass shape (maintenance_boot_sweep precedent)" (`daemon/repositories/room/boot.py:22-24`); and the auto-join's `_stamp_skip` metadata write at boot (`daemon/services/joined_room_context.py:576-586`).
9. **ORM-layer row movement** — `daemon/migrations/data_migrator.py:1-37` (SQLite→PG copy, `ON CONFLICT DO NOTHING` idempotent, topological FK order) — precedent that row rewrites prefer idempotent, re-runnable shapes.

**For the 17-row `chatrooms` merge**: the house-sanctioned shape is a **single versioned migration whose UP carries idempotent, guarded UPDATE/INSERT statements** (precedents 1/2/4/6) with a DOWN that restores the invariant or is the documented forward-only no-op (precedent 2), plus the byte-identical statement mirrored into `_ensure_postgres_columns` if PG rows can also need repair (precedent 2's dual-driver note), and a migration-execution test pin in the `test_room_models_and_migration.py` / `tests/migration/` style. Caution from the census: PG fresh boots never replay .sql (`runner.py:815-842`), so PG-side row repair must ride `_ensure_postgres_columns` or a boot pass (precedent 8).

### Representative migration files (structure, trimmed)
- `20261203_000000_add_room_tags_and_chatroom_system_kind.sql` (13 lines, the D-AR-7 migration): header with `PRECONDITION: sqlite>=3.35.0` + "additive-only, no data rewrite" (`:1-5`); `-- UP`: two `ALTER TABLE ... ADD COLUMN` (`:8-9`); `-- DOWN`: two `DROP COLUMN` (`:12-13`).
- `20261116_083000_add_room_resolution_warnings.sql` (45 lines): header with PRECONDITION + decision rationale + DUAL-DRIVER NOTES (`:1-37`); UP one ADD COLUMN (`:41`); DOWN one DROP COLUMN (`:45`).
- `20261115_080000_create_chatroom_tables.sql` (150 lines): multi-table single file (ratified exception to own-.sql-per-table; precedents board `20261020_060000`, memoir-v2 `20261109_021154`) (`:8-11`); 3 `CREATE TABLE IF NOT EXISTS` + index lockstep with model `__table_args__` (`:46-49, :84-104`); NO ACTION FK shape rationale (`:51-58`); child-first DOWN (`:76-80`).
- DML template: `20260811_000001_reconcile_stuck_tasks_with_terminal_jobitems.sql` (full text quoted above).

# 2. ROOM ID RESOLUTION

**Rooms resolve by EXACT room_id (the UUID PK). There is NO short-id/prefix lookup and NO room-name lookup for agents.** The only name-keyed lookups are machinery-only system-room queries.

- Existence read: `RoomRepository.get_room` — `session.get(ChatRoom, room_id)`, payload or None, "existence WITHOUT any ACL predicate" (`daemon/repositories/room/repository.py:698-702`).
- THE read predicate: `_require_room_access` (`repository.py:865-911`) — resolution order: (1) row exists (no row ⇒ typed `RoomNotFoundError` "room={id} not found (absent or purged — R2: purged rooms are nonexistent)" `:882-886`); (2) caller has membership row `state=active` (`:887-891`); (3) caller ∈ owner-ancestry chain via `instances.parent_id`, bound `_ANCESTRY_WALK_DEPTH` (`:842-863, :898-901`); miss ⇒ "room={id} not found for caller={caller} (fail-closed: not an active member and not in the owner-ancestry chain)" (`:907-911`). Two callers only: `_require_room_access` and `list_readable_rooms_for_caller` (pinned in `decisions.md:212`, hard constraint 1: `_room_readable` is NEVER widened).
- **`tag:` = working-tag member addressing, NOT a room reference.** `expand_tag_tokens(members, tokens, *, kind, author_instance_id)` (`daemon/services/room_delivery.py:174-205`): strips `tag:` prefix (`:184`), carriers = active roster rows with the tag in `working_tags`, **author excluded** (`:185-190`); zero carriers ⇒ warning `{"kind": kind, "name": "tag:<t>", "reason": "unknown-tag"}` (`:204`). Grammar `^[a-z0-9]+(-[a-z0-9]+)*$`, ≤32 chars (`:161-171`). Dispatch is total: a `tag:`-prefixed token never falls through to name resolution (`decisions.md:45`).
- Member-target resolution (the `tagged`/`addressed_to` name lists): `resolve_room_targets` (`room_delivery.py:208-248`) — "exact, case-sensitive per-room `member_name` match, plus the UUID fallback against `instance_id`"; UUID fallback `_is_uuid_like` accepts 32-hex undashed OR 36-char dashed (`:128-156`); unresolvable is **fail-soft** — warning `reason: "unresolvable"` and the post still succeeds (`:221-246`).
- **The "short id" concept is a MEMBER NAME, not a room resolver**: `short_id_member_name(instance_id, existing_member_names)` (`daemon/services/joined_room_context.py:154-160`) — hex prefix of the instance id, length 8 → 12 → 16 on collision, deduped against the room's EXISTING member names. Emperor mandate: "IDENTITY = SHORT UUID / INSTANCE ID. There is NO nickname and NO slug." (`plan-overview.md:22`).

Per-verb resolution sites (all in `daemon/tools/room.py`):
- `room_post` (`:649-934`): `room_service.get_room(room_id)` first — not-found refusal token `room-not-found`, "room {id} does not exist (absent or purged)" (`:692-698`); membership gate BEFORE append, "you are not an active member of room {id} — posting is refused (fail-closed)" (`:699-711`); tag/`tag:` expansion `:760-835`.
- `room_read` (`:938-1072`): same get_room refusal (`:965-971`); tag filter param validated `:973-982`; history read behind `_require_room_access` via `read_messages` → `RoomNotFoundError` refusal "room {id} is not available to you (not a member, or it was purged)" (`:986-999`).
- `room_set_working_tags` (`:1076-1152`): kill-switch → tag validation → `get_member` membership gate ("you are not an active member of room {id}", `:1125-1131`). Note the frozen semantics: `room_id` is an **authorization witness, not a tag scope** (`decisions.md:85, :245`).
- `room_task_decision` (`:1156-1281`): get_room refusal (`:1200-1206`); **owner gate** (only `owner_instance_id` decides) `:1207-1216`; membership gate `:1217-1223`; unknown proposal ⇒ `no proposal at seq {n} in room {id}` (`:1233-1238`); closed-room ⇒ `room-closed` (`:1239-1258`).
- `room_close` (`:1285-1381`): get_room refusal (`:1306-1314`); owner gate "only the room owner (the parent) can close a chat-room" (`:1315-1325`); membership gate (`:1326-1335`); already-closed ⇒ `room {id} is already closed — a closed room is read-only" (`:1356-1364`).
- Spawn-time admission (join): `validate_room_join` (`daemon/repositories/room/membership.py:236-318`) — 5 conjuncts with typed errors: unknown room `:266`, closed `:271`, **cross-tree** `:275-279` ("joiner tree root {X!r} != room tree root {Y!r} for room={id} (rooms are tree-scoped)" — fail-closed when joiner root is None), member cap `:290-294`, tree room cap `:305-310`.
- **Ambiguity is structurally impossible**: room PK exact match; `UNIQUE(room_id, member_name)` name-registry backstop (`models.py:291-299`); `UNIQUE(room_id, seq)` on messages.

**Machinery system-room lookups (the only name-keyed room queries — never agent-facing, `decisions.md:214`):**
- `get_system_room(tree_root_id, system_kind, name)` — WHERE `tree_root_id == :1 AND name == :2 AND state == 'active' AND system_kind == :3 AND owner_instance_id == tree_root`, newest-first tie-break (`repository.py:704-719`).
- `find_system_room_any_owner(...)` — same minus the owner conjunct (`:721-735`).
- **What must change for a nest-wide room**: (a) the lookup must not key on `tree_root_id` (a new query keyed on `system_kind`+`name`, or a pinned singleton identity); (b) join admission conjunct 3 (`membership.py:275-279`) is THE tree gate — cross-tree members are refused there, so a nest room needs an exemption (or the room's `tree_root_id` redefined as a nest sentinel); (c) read/post paths need NO change — `_require_room_access` is membership/ancestry-based and tree-agnostic; (d) the per-tree caps (`ROOM_MAX_MEMBERS=16`, `ROOM_MAX_ACTIVE_ROOMS_PER_TREE=8`, `membership.py:126-127`) count by `tree_root_id` and need a ruling for a nest-wide row.

# 3. PRIOR ART (decisions already ruled)

- **`.agents/shared/planning/ari-room/`** — the LANDED predecessor lane (planned 2026-12-03; code is present at this HEAD). Frozen decisions D-AR-1..8 + T-1..T-7 (`decisions.md:223` "TOOL-SURFACE CONTRACT (v1, FROZEN)"); the sole authority text (`plan-overview.md:7`).
  - D-AR-1: reserved name `ARI_ROOM_NAME="ari-room"` + durable marker `chatrooms.system_kind='ari_room'`; **lazy materialization per tree_root; owner = tree ROOT**; unconditional Ari auto-join post-commit best-effort through ONE helper `maybe_auto_join_tree_room`; short-id member names (`plan-overview.md:56`; implemented `joined_room_context.py:131-133, :191-303`).
  - **HARD CONSTRAINTS bind every downstream task** (`decisions.md:210-219`): (1) `_room_readable` never widened; (2) no new auth surface (`_gate` + `_is_authorized` + membership gate stay the ONLY authorization); (3) never leak unreadable rooms' titles/messages — `get_system_room` is machinery-only; (4) event-loop discipline (`asyncio.to_thread` → sync repo; per-room lock only for same-room RMW; auto-join uses `join_room_in_session`, never `join_room`); (5) anything that could spawn/loop is fail-closed or kill-switched; (6) rule.md tail byte-frozen; (7) **no live promote**; (8) prompt-artifact hygiene (manifest exactly 217 rows; zero new forbidden tokens).
  - **Tree scoping was an EXPLICIT ruling**: `docs/guidelines/guideline-ari-room.md:37` — "**Tree scoping is the technical limit of 'one room'.** 'One predefined room' is one room *per tree root* ... An operator who expects one room across every tree on a host will be surprised; that expectation is wrong." A nest-wide singleton **supersedes this sentence** (and the state diagram `:47-72` and close/GC notes built on it). Also relevant: R-AR-20 "Close is not an opt-out: `get_system_room` filters `state='active'`, so a closed room re-materializes on the next spawn" (`plan-overview.md:191`).
  - Migration ruling D-AR-7 (landed): ONE migration, two nullable columns, live DOWN both drivers, lockstep `PINNED_COLUMNS`, **no backfill** (`plan-overview.md:62`).
- **`.agents/shared/planning/group-chat/`** — the ratified substrate design (user-ratified 2026-11-15, `plan-overview.md:7`): 3 tables in ONE .sql (`:63`); join predicate = **tree-root equality**, caps count ACTIVE rows only, owner counts, LEFT free (`:64`); RULING B naming cascade (parent-provided → quick-model → agent-id → suffix registry) (`:31`); **R2: archived rooms are PURGED FROM THE DATABASE, no tombstone** (`:38`); D5 two-conjunct restore; one-hop proposals; boot regen pinned pair (`:63-68`); RK-9 authz scope: "Room clause + join predicate + D5 restore" (`:82`).
- **`.agents/shared/planning/nest-ops/`** — instance_ops category for the maintenancer; relevant only as the precedent for a *privileged machinery category* and for the "facts-verified-in-tree gate" style (`plan-overview.md:17-25`). No room scoping decisions.
- **`.agents/shared/planning/group-chat-release/`** — release mechanics only; grep found no room-scope decisions.
- **`.agents/tester/RESULTS`** (room constraints observed at gates): `2026-11-15-group-chat-p1-tester-gate.md:29` — "`chatrooms.name` has NO UNIQUE constraint (identity = `room_id`; P2 naming lane may want per-tree uniqueness)" (never enforced — identity is room_id only); `:22` room-create same-tx both-or-neither proven; `:42` collision surfaces via named-constraint FINGERPRINT (`uq_chatroom_members_room_member_name`), not substring. `2026-11-16-group-chat-p6-tester-gate.md:46` — GC purge is **dry-run-first, armed by a durable KV flag**, then purges all 3 tables + exactly ONE content-free `room_purged` event; post-purge reads are typed not-found. No room lessons in `.agents/tester/LESSONS` (only incidental "headroom" matches).
- **docs**: `docs/guidelines/guideline-ari-room.md` (draft) — the full operator/agent contract incl. the three-surface doctrine (Board ALWAYS / notify_user MAY / Ari Room MILESTONE, `:27-35`), the tree-scoping ruling (`:37`), and "a tag is a dynamic sub-channel, not a directory" (`:39`).

# 4. CONFIG + FLAGS

Room knobs live in **module constants**, not `daemon/config.py`:
- Caps: `ROOM_MAX_MEMBERS = 16`, `ROOM_MAX_ACTIVE_ROOMS_PER_TREE = 8`, `MEMBER_NAME_MAX_LEN = 48` (`daemon/repositories/room/membership.py:126-132`).
- Read window: `ROOM_READ_DEFAULT_LIMIT = 50`, `ROOM_READ_MAX_LIMIT = 200` (`daemon/repositories/room/models.py:186-187`).
- Post surface: `ROOM_POST_MAX_CHARS = 4000` (`daemon/tools/room.py:180`); room name bound `ROOM_NAME_MAX_CHARS = 64` + `ROOM_NAME_PATTERN` (`room.py:190-193`); per-turn budget `ROOM_POSTS_PER_TURN = 4` (`daemon/services/room_post_cap.py:59`).
- GC: `ROOM_GC_CLOSE_AGE_DAYS = 14`, `ROOM_GC_IDLE_AGE_HOURS = 72`, `ROOM_GC_INTERVAL_HOURS = 6.0`, `ROOM_GC_KV_CONTEXT_KEY = "room_gc_sweeper"`, `ROOM_GC_KV_DRY_RUN_KEY` (`daemon/services/room_gc.py:82-105`).
- Naming: `ROOM_NAME_MODEL_TIMEOUT_S = 3.0` (`daemon/services/room_naming.py:71`; the purpose-bound quick model `model_quick` is in `config.py:190-198`, override `OPENAI_MODEL_QUICK`, never consults `allowed_models`).
- Context block: `ROOM_DIGEST_MAX_CHARS=2000`, `ROOM_BLOCK_MAX_CHARS=4000`, `ROOM_ROSTER_MAX_CHARS=600`, `ROOM_LABEL_MAX_CHARS=384`, `ROOM_LABEL_MIN_CHARS=16`, `ROOM_DIGEST_LAST_N=3`, `ROOM_DIGEST_LINE_MAX_CHARS=160` (`daemon/services/joined_room_context.py:72-105`).
- **Env flags (default ON, read per call, never cached)**: `ENSEMBLE_ROOM_WORKING_TAGS_ENABLED` and `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` through the house helper `env_flag_enabled` with disable set `{"0","false","no","off","disabled"}` (`joined_room_context.py:136-151`; `daemon/_env_flag.py:43, :53-106`). D-AR-6: ENV-only, no managed key (`plan-overview.md:61`).
- **Ari identification**: `ARI_ROOM_JOIN_AGENT_IDS = frozenset({"ari"})` — the auto-join gates solely on `agent_id ∈ {"ari"}` (`joined_room_context.py:133, :201`); skip reason stamped to `instance_metadata.ari_room_auto_join` (`:576-586`). `room_create` refuses the reserved name "ari-room" (`room.py:547-554`). There is no other ari marker in the room path.

# 5. ROOM TESTS (harness reference)

**Shared harness — `tests/helpers/room_harness.py`** (plain functions; fixtures stay in test files and delegate, `:14-16`):
- `make_room_engine(tmp_path, name) -> Engine` — real **file-backed SQLite** (NOT StaticPool/:memory:) with per-connection `PRAGMA foreign_keys=ON / WAL / busy_timeout=10000`, all room+instance+event models via `create_all`; caller owns disposal (`:49-70`).
- `seed_instance(eng, instance_id, parent_id=None, status="idle")` — one Instance row, **agent "ari" default** (`:73-90`). Use this to build TREE ROOTS (`parent_id=None`) and children.
- `join_member(eng, room_id, instance_id, member_name)` — direct membership-row insert bypassing the registry (`:93-111`).
- `count_rows(eng, model, **filters)` (`:114-120`).
- `make_room(repo, *, tree_root, owner, name="alpha", owner_member_name="owner") -> room_id` — room birth through the repository (`:123-138`).
- `seed_raw_room(engine, tree_root, name) -> rid` — raw `chatrooms` insert bypassing `create_room` **specifically to build over-budget trees** ("raw seeding is exactly that means", `:141-169`).
- `_make_spawn_sim(engine, calls, *, commit_backstop=False)` — stub `manager.spawn_instance` replicating the lifecycle's ONE-transaction join (membership row via `join_room_in_session` + Instance row with `join_room`/`member_name` JSONB, committed together; IntegrityError → typed collision with backstop) (`:172-233`).
- `resolve_tree_root_id(engine, instance_id)` — the shared parent-chain walk (`:236-256`).

**Migration-test harness — `tests/helpers/migration_execution.py`**:
- `make_migration_engine(tmp_path, name, *, busy_timeout_ms)` — fresh file-backed SQLite, FK pragma ON, **NO create_all** ("everything the migration-execution tests see is what the RUNNER's execution built", `:81-119`).
- `apply_migration_file(engine, filename)` — parse + real `MigrationRunner.apply_migration` (`:127-139`); filename constants incl. `TAGS_SYSTEM_KIND_MIGRATION_FILENAME = "20261203_000000_add_room_tags_and_chatroom_system_kind.sql"` (`:31-40`); PRAGMA inspectors `sqlite_columns/indexes/foreign_keys` (`:142+`).

**Most relevant test files:**
- Migration/model pins: `tests/unit/repositories/test_room_models_and_migration.py` (423 lines) — asserts **exactly ONE** chatroom migration file (`:98-100`), applies real files and pins live schema (columns, NO-ACTION FK, DOWN child-first proven under FK pragma, index lockstep, 10-state enum partition) (`:9-45`); `test_room_migration_runner_execution.py` (runner mechanics, ledger rows, fingerprints). `tests/migration/` has per-migration parity/shadow tests (e.g. `test_reconcile_stuck_tasks.py`, `test_migration_dup_prefix_guard.py`, `test_migration_legacy_ledger_shadow.py`).
- Membership matrix: `tests/unit/repositories/test_room_membership.py` (898 lines) — the 5-conjunct matrix; **the multi-tree fixture** to copy: `tree` seeds grand-1 (root) → parent-1 (owner) → child-1/child-2 **plus `other-root`** and returns `{"root","owner","child1","child2","foreign_root"}` (`:87-100`); cross-tree typed refusal uses `joiner_tree_root=tree["foreign_root"]` (`:167-171`); unresolvable root fails closed (`:173-176`).
- Auto-join (the Ari-room acceptance surface): `tests/unit/tools/test_instance_auto_join.py` (858 lines) — **spawn-site enumeration guard**: AST census of every `spawn_instance(` call in `daemon/`, HOOKED/FUNNEL/WHITELISTED frozensets keyed `(rel_path, lineno)` with per-site enclosing-function drift alarm, `assert len(hits) == 9` (`:12-68, :195-232`); happy path asserts the EXACT owner line `room join: room={rid} member_name='owner' (naming: tier 1 parent-provided)` and exactly one OWNER row (`:133-175`); the manager is a `MagicMock` carrying `_room_chat_service = RoomChatService(engine)` + `_instance_repository = SQLModelInstanceRepository(engine)` (`:114-125, :146-148`).
- Real-seam join: `tests/unit/services/test_lifecycle_room_join.py` — drives the actual `InstanceLifecycleService._spawn_instance_db_sync` on real file-backed SQLite, proves one-tx commit/rollback (`:1-19, :66-90`); `CALLER`/`TREE_ROOT` uuid constants (`:55-56`).
- Tools: `tests/unit/tools/test_room_tools.py`, `test_room_post_cap.py`, `test_room_working_tags.py`, `test_room_close.py`, `test_room_registration.py` (AST pins of gate-first ordering, `:330-384` cited by `decisions.md:213`), `test_spawn_room_join.py`.
- Services/repos/routers: `tests/unit/services/test_spawn_room_join_broadcast.py`, `test_room_nudge.py`, `test_room_p6_wiring_pin.py`, `test_room_naming.py`, `test_room_gc_sweeper.py`, `test_room_delivery.py`, `test_room_delivery_refactor_pins.py`, `test_joined_room_context.py`, `test_lifecycle_room_join.py`, `test_room_post_cap.py`; `tests/unit/repositories/test_room_repository.py`, `test_room_close_producer.py`, `test_room_gc_repository.py`, `test_room_capability_row_pin.py`, `test_room_boot_f1_pin.py`; `tests/unit/routers/test_rooms_list_api.py`, `test_room_sse_resolution.py`, `test_room_http_api.py`.
- Packs: `test/packs/group_chat_room_a1a_repo_pins_unit_test.sh`, `group_chat_room_a1b_router_service_tool_pins_unit_test.sh`, `group_chat_room_mutation_matrix_test.py`.
- Root conftest: `tests/conftest.py` provides `clean_env` (autouse env scrub, `:688-723`), `mock_config` (`:576-583`), the live-path fence `_fence_install_audit_lane` (`:856+`). There is **no room-specific fixture in root conftest** — room tests build engines via the helpers above.

**The acceptance-test shape (A under tree X, B under tree Y, ONE room)**: no such test exists today (cross-tree join is refused by conjunct 3, `test_room_membership.py:167-171`). The reusable harness: `make_room_engine` → `seed_instance("root-x", None)` + `seed_instance("root-y", None)` (+ children with `parent_id`) → materialize ONE system room (`RoomRepository.create_room(..., system_kind=...)` or the raw seed) → `join_member` for both principals → drive `maybe_auto_join_tree_room` with a MagicMock manager (`test_instance_auto_join.py:146-148` shape) → assert A's post is in B's `room_read`. Registration/gate-order pins must be updated in the same change (the D-AR-8 "registration-pin fan-out must be enumerated up front" ruling, `plan-overview.md:63`).

# HOUSE RULES THE PLAN MUST OBEY

**Migrations**
- [ ] One file `YYYYMMDD_HHMMSS_<slug>.sql`, unique version prefix (dup ⇒ boot-failing `DuplicateMigrationVersionError`); sorted-by-version apply; never re-cut `20261115_080000`/`20261203_000000`.
- [ ] `-- UP` required; `-- DOWN` must be real inverse SQL (live DROP COLUMN under `PRECONDITION: sqlite>=3.35.0`) or an explicitly-documented forward-only no-op — never a commented/inert DOWN while claiming `rollback_safe`.
- [ ] DML in UP must be **idempotent + guarded** (`WHERE ... IS NULL` / status-guard / `WHERE EXISTS`), portable across drivers, stated in a DUAL-DRIVER NOTES header; PG counterpart byte-identical into `_ensure_postgres_columns` (`manager.py`, room cols at `:9562-9573`) since PG never replays .sql.
- [ ] Additive-only, no destructive DDL, no data loss; model↔SQL↔PG-mirror three-way lockstep; every string column TEXT, ISO-8601 TEXT stamps, JSONBType, BigInteger seq; `IF NOT EXISTS` on CREATEs; no semicolons in comments.
- [ ] Test pins: execute the real file via `tests/helpers/migration_execution.py` and assert on the live schema (`test_room_models_and_migration.py` style); extend `PINNED_COLUMNS`-style lockstep pins.
- [ ] Migrating the 17 `chatrooms` rows: one guarded idempotent UPDATE/merge (precedents §1-DML 1/2/4/6), DOWN restores or documents forward-only; keep `system_kind`/`name` identity rules (identity = room_id; `chatrooms.name` has NO UNIQUE constraint — don't rely on name uniqueness).
- [ ] No live promote; stage only (hard constraint 7).

**Membership / room semantics**
- [ ] Supersede the tree-scope ruling in `docs/guidelines/guideline-ari-room.md:37` + `decisions.md` D-AR-1 explicitly (supersede the authority text first, never drift downstream — `decisions.md:225`).
- [ ] Identity = room UUID; member identity = short-id (8→12→16 hex prefix) or full UUID; no nickname/slug; `tag:` stays member-working-tag grammar (author-excluded).
- [ ] Membership: one row per participant incl. owner (seeded, role=owner, cursors 0); LEFT rows persist; owner row retired only with the room; caps 16 members / 8 active rooms per tree — rule the nest-wide row's cap accounting.
- [ ] `_room_readable`/`_require_room_access` never widened; `get_system_room`-style lookup stays machinery-only (no agent-facing leak); no new auth surface; kill-switch any auto-joining behavior (`ENSEMBLE_ROOM_*` env flags, default ON via `env_flag_enabled`); auto-join must use `join_room_in_session`, never `join_room`, and never adopt a foreign-owned room.
- [ ] Closed room = read-only, close forward-only, purge = full transactional delete (no tombstone); GC dry-run-first KV arming.

**Test harness entry points**
- [ ] `tests/helpers/room_harness.py` (engine/seed/join/make_room/seed_raw_room/spawn-sim/tree-root walk) + `tests/helpers/migration_execution.py` (real-runner execution + PRAGMA inspectors).
- [ ] Two-tree fixture pattern: `test_room_membership.py:87-100` (`foreign_root`); auto-join acceptance shape: `test_instance_auto_join.py` (MagicMock manager + `_room_chat_service`/`_instance_repository`, exact-line assertions, spawn-site census `len(hits)==9` re-derived).
- [ ] Enumerate registration-pin fan-out up front (D-AR-8); packs live in `test/packs/group_chat_room_*`.

## Related Experience
⚠️ **group-chat P1 tester gate**: `chatrooms.name` has NO UNIQUE constraint — room identity is `room_id` only; name-based migration logic must dedupe on (`tree_root_id`,`name`,`system_kind`) semantics, not name uniqueness (`.agents/tester/RESULTS/2026-11-15-group-chat-p1-tester-gate.md:29`)
⚠️ **Ari-room close is not an opt-out**: `get_system_room` filters `state='active'`, so a closed system room re-materializes on the next spawn — the kill-switch is the only opt-out (`.agents/shared/planning/ari-room/plan-overview.md:191`)
⚠️ **Ledger-shadow hazard**: a pre-marked `schema_migrations` row silently shadows a same-version file (the `20261018_000001` incident, pinned by `tests/migration/test_migration_legacy_ledger_shadow.py`, `runner.py:340-359`) — relevant when pre-marking around the 17-row migration
📋 **Tree scoping was a ruled limit**: "one room per tree root ... a new root is a new tree — therefore a new, empty room" (`docs/guidelines/guideline-ari-room.md:37`) — the nest-wide singleton supersedes a recorded ruling, not just code

## Sources
- Files (worktree `/home/nea/ensemble-src-wt-ari-nest-room`, branch `feature/ari-nest-room` @ d9db17884): `daemon/migrations/runner.py`, `daemon/migrations/README.md`, `daemon/migrations/data_migrator.py`, `daemon/migrations/versions/` (20261115_080000, 20261116_083000, 20261203_000000, 20260424_000001, 20260701_000001, 20260810_000001, 20260811_000001, 20260619_000003/4, 20260627_000001/2, 20261025_140000, 20261109_021154, 20260402_000001), `daemon/repositories/room/{models,repository,membership,service,boot}.py`, `daemon/tools/room.py`, `daemon/services/{joined_room_context,room_delivery,room_gc,room_post_cap,room_naming}.py`, `daemon/_env_flag.py`, `daemon/config.py`, `daemon/manager.py`, `daemon/repositories/instance/repository.py`, `.agents/shared/planning/{ari-room,group-chat,nest-ops}/`, `.agents/tester/RESULTS/`, `docs/guidelines/guideline-ari-room.md`, `tests/helpers/{room_harness,migration_execution}.py`, `tests/unit/**` room test files, `test/packs/group_chat_room_*`
- All citations are `file:line` at the worktree HEAD; shared-context/pre-loaded notes were consistent with these findings (no conflicts observed)
