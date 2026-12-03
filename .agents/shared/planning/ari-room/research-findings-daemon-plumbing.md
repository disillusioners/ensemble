# Ari Room — Daemon Plumbing + Test-Strategy Map (`ari-room-working-tags`)

Worktree: `/home/nea/ensemble-src-wt-ari-room-working-tags`
Branch: `feature/ari-room-working-tags`
Base: `origin/latest` = `855d94cf75c7e21b8a8fac23e66e4d27f03ba09d`
Read-only survey beyond this file. Every claim carries `file:line` at this worktree's HEAD.

Companion doc (already in this directory): `research-findings-room-core.md` — it maps the
room change-surface; this doc maps the **daemon plumbing** (settings, tool registration,
metadata primitives, migrations, tests, event loop) and the per-lane test strategy.

---

## 0. TL;DR — the five decisions this doc supports

| # | Question | Answer | Strongest evidence |
|---|---|---|---|
| 1 | Can `working_tags` ride `instance_metadata` with ZERO migration? | **Yes** — additive JSONB key, no DDL, no PG mirror. | `instance/models.py:64-67`; `repository.py:3077`/`:3189` |
| 2 | Managed key vs env-only for the kill-switch? | **env-only, read directly in the tool body** (cheapest AND ari-proof). | `instance_ops.py:175`, `:247-256` vs `settings_service.py:1072-1074` (ladder DB>env) |
| 3 | Which tool category should the new verb join? | **`room`, not a new category.** `ari` already holds `room`. | `agents/ari/meta.json:52`; `_tool_registry.py:935` |
| 4 | What does a `room`-family tool cost in registration? | 6 mechanical touch-points + ~9 pin files (enumerated §2). | `test_room_registration.py:79-115`, `:270-323` |
| 5 | Does auto-join (lane a) have a non-fatal mode today? | **No.** Every admission failure aborts the spawn. | `instance.py:4011-4026`; `membership.py:236-314` |

---

## 1. VERIFIED ANCHORS TABLE

### 1.1 Managed settings + kill-switch

| # | Caller claim | Actual `file:line` | Verdict |
|---|---|---|---|
| 1 | `ManagedKeySpec` ~:139-144 | `daemon/services/settings_service.py:138-213` — `@dataclass(frozen=True) class ManagedKeySpec` at **:139**; fields `key/env_var/value_type/default (:147-150)`, `ge :151`, `le :160`, `gt :169`, `allowed_values :173-175`, `requires_restart :176`, `sensitive :177`, `description :178`, `raw_yaml_section :189`, **`config_path :193`** | CORRECT (wider than "139-144") |
| 2 | `MANAGED_KEYS` ~:253, **18 entries** | `settings_service.py:253` — the dict literal. **The "18" is stale prose**: the module docstring at `:91` says EIGHTEEN and the registry comment at `:226` says NINETEEN; the authoritative pin is `tests/test_settings_resolution.py:710` → **`len(MANAGED_KEYS) == 26`** with a full key-set pin at `:711`. Prose at `:80-92` is history, not truth (its own words). | **COUNT WRONG — 26, not 18** |
| 3 | registration touch-points `settings_tools.py` ~:60-77 | `daemon/tools/settings_tools.py:90-106` — the docstring's "four touch-points + construction" list: (1) `DYNAMIC_TOOL_NAMES`, (2) `PRIVILEGED_TOOL_CATEGORIES`, (3) `CATEGORY_MODULES["settings"]`, (4) `KNOWN_TOOL_NAMES` (frozen-binary fallback), plus the `create_instance_tools` extend. | CORRECT (at :90-106) |
| 4 | `_tool_registry.py` ~:1714 registration point | `_tool_registry.py:1714` → `"settings": "daemon.tools.settings_tools",` closes `CATEGORY_MODULES` (dict opens `:1317`). `settings` is `PRIVILEGED_TOOL_CATEGORIES` entry #7 (`:575` comment, set member at `:486+`). | CORRECT |
| 5 | kill-switch precedent `wedge_notice_emission_enabled` ~:869 requires_restart=False, re-read every tick | `settings_service.py:869-886` — `config_path=None` (DB/ENV-ONLY, no backing Config field), `env_var="WEDGE_NOTICE_EMISSION_ENABLED"`, `value_type="bool"`, `default=True`, `requires_restart=False`. Consumer: `daemon/services/waiting_children_watchdog.py:1117-1152` (`_wedge_notice_emission_enabled`) — resolves via `svc.get_overrides()` **per tick**, memoised once per tick (`:1130-1132`, `:1151`), fail-OPEN to `True` on any exception (`:1138-1139`). Call site `:2910`. | CORRECT |
| 6 | ENV-ONLY precedent `ari-managing-empyrea` | `daemon/services/ari_managing_empyrea.py` — 77-line module; `ENV_VAR="ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED"` (`:41`), `TRUTHY_VALUES={"1","true","yes"}` (`:47`), `is_ari_managing_empyrea_enabled()` = plain `os.environ.get` **per request**, fail-CLOSED, never cached (`:50-70`). Explicitly states *"There is NO managed key (a managed key would carry a DB-override write path — an API-flippable switch, which this flag must never be)"* (`:6-8`). Router: `routers/settings.py:1055-1076` (GET-only); schema `routers/schemas.py:2330-2351`. | CORRECT |
| 7 | the ladder | `settings_service.py:1065-1095` — `resolve(key, snapshot, db_overrides)`; ladder documented `:1072-1074`: **`live DB row > os.environ[env_var] > snapshot yaml > registry default`**, invalid tiers skipped. `spec = MANAGED_KEYS.get(key)` raising `UnknownManagedKeyError` at `:1096-1098`. `get_overrides()` at `:1316`. | CORRECT — decisive for §5 |

### 1.2 Mutable per-instance tool precedent

| # | Caller claim | Actual `file:line` | Verdict |
|---|---|---|---|
| 8 | `set_instance_tunable` `tunables.py` ~:55-196 | `daemon/tools/tunables.py:55-210` — `create_set_instance_tunable_tool(manager)` factory closure. Order inside the body: (a) kill-switch `:117-134` → (c) allowlist `:137-144` → (b) type check `:145-152` → (d) range `:153-167` → (e) prior value via `manager.get_instance_info` `:176-185` → (f) write `manager.set_metadata_many` `:191-198`. **async** (`:100` `async def`), category **`"instance"`** (`:98`). | CORRECT (ends :210, `__all__` :213) |
| 9 | `instance_mark` ~:1994-2008 set_metadata + audit row in one txn | `daemon/tools/instance_ops.py:1840-2024`. `@register_tool_category("instance_ops")` **:1840**, `@tool(args_schema=InstanceMarkInput)` :1841, `async def instance_mark` :1842. Gate order: authorization `:1851-1852` (`INSTANCE_OPS_AUTHORIZED_AGENTS = {"ari","maintenancer"}` at `:172`), kill-switch `:1853-1854`, reason `:1856-1857`, marker validation `:1858-1863`, target resolution `:1864-1872`, self-surgery refusal `:1868-1869`. The one-txn write: `with Session(manager.engine) as session:` `:2002`, `repo.set_metadata(target_id, key, value, session=s)` inside `_act(s)` `:2006-2007`, `audit.write_audit_and_act(session, action="instance_mark", …, act=_act)` `:2013-2024`. | CORRECT |
| 10 | the audit primitive | `daemon/repositories/instance_ops/repository.py:88-150` — `write_audit_and_act(session, *, action, target, …, act: Callable[[Session], None] | None)`; `session.add(row)` then `flush()` inside the caller's transaction so *"a failure in either direction rolls both back (AC-9a)"* (`:110-116`, `:145-147`). Model: `daemon/repositories/instance_ops/models.py:50` `class InstanceOpsAudit`. | CORRECT |
| 11 | which category ari can call | `agents/ari/meta.json:11-54` — `allow` includes `"instance_read"` (:50), `"instance_ops"` (:51), `"room"` (:52), `"settings"` (:37), `"dynamic-skill"` (:53); **`"instance"` is ABSENT** (so `set_instance_tunable`, category `instance`, is unreachable by ari). `deny` at :55. | CONFIRMED — `room` is the only already-granted room-family home |
| 12 | how categories gate tools | `daemon/tools/instance.py:8031-8097` `_apply_tool_filter` → `resolve_tool_filter` (:456) expands `tools.allow` category keys via `list_tools_by_category()` (`_tool_registry.py:1048`); privileged categories are stripped on the two return-all paths by `_strip_privileged_category_tools` (:7993-8028 — reads `t._tool_category` against `PRIVILEGED_TOOL_CATEGORIES`, never a hard-coded copy). Default-deny is opt-IN via an explicit allow entry. | CORRECT |
| 13 | registry/pin that assert tool lists | enumerated in §2.3 | — |

### 1.3 Metadata primitives

| # | Caller claim | Actual `file:line` | Verdict |
|---|---|---|---|
| 14 | `instance_metadata` JSONB ~:64-67 | `daemon/repositories/instance/models.py:64-67` — `instance_metadata: dict[str, Any] = Field(default_factory=dict, sa_column=Column("metadata", JSONBType))`. **No validator, no schema, arbitrary JSON.** `agent_tag` triad at `:56-60` (nullable String, deliberately **no index**). | CORRECT |
| 15 | `repository.update` rejects it ~:1849 | `daemon/repositories/instance/repository.py:1849` `def update(...)`; rejection at **`:1887-1891`** (`if "instance_metadata" in updates:` → `ValueError`, docstring `:1860-1870`, `:1879`). | CORRECT (def :1849, guard :1887) |
| 16 | `set_metadata` ~:3077 / `set_metadata_many` ~:3189 exact signatures + atomicity | `set_metadata(self, instance_id, key, value, session: Session | None = None) -> Instance | None` at **:3077-3120**; dialect-aware single-statement `jsonb_set`/`json_set` (`:3090-3091`); **`session=` param is the audit-coupling hook** (`:3100-3107`, `:3113-3114` → `_set_metadata_on_session` :3122-3135, does NOT commit). `set_metadata_many(self, instance_id, updates: dict) -> Instance | None` at **:3189-3287** — single UPDATE with an N-deep `jsonb_set`/`json_set` chain (`:3235-3244`), raises `ValueError` on empty (`:3221-3222`), **has NO `session=` parameter — it opens and commits its OWN session (:3224)**. Manager facade: `manager.set_metadata_many` at **`daemon/manager.py:7266-7286`** (thin delegator). | CORRECT; **asymmetry found — `set_metadata_many` cannot join a caller transaction** |
| 17 | audit-row pattern | see #10; also note `daemon/repositories/instance/repository.py:1950` has a narrow `update_title` metadata helper (a precedent for a *typed* per-key writer). | CORRECT |

### 1.4 Migrations — the `agent_tag` triad

| # | Caller claim | Actual `file:line` | Verdict |
|---|---|---|---|
| 18 | the migration file | `daemon/migrations/versions/20260724_000001_add_agent_tag_to_instances.sql` — 38 lines; `-- UP` at `:29`, `ALTER TABLE instances ADD COLUMN agent_tag VARCHAR;` at `:31`; `-- DOWN` at `:33` with the trailing-semicolon-is-deliberately-omitted note (`:36-38`, runner splits DOWN on `;`). Dual-driver header `:14-27`. | CORRECT |
| 19 | PG boot-heal `_ensure_postgres_columns` ~:9465-9466 + doctrine ~:9385-9401 | `daemon/manager.py:9153` `def _ensure_postgres_columns`; doctrine docstring **:9384-9396** (*add `IF NOT EXISTS` ALTER + optional `CREATE INDEX`; never a bare `ALTER TABLE`; failure propagates and aborts startup*); statements list opens `:9399`; **`"ALTER TABLE instances ADD COLUMN IF NOT EXISTS agent_tag VARCHAR"` at :9465-9466**; room ALTER precedents `:9528-9565`; SQLite never reaches this list (gated by `is_postgres` at the call site, comment `:9505-9508`); invoked at `:1140`. | CORRECT |
| 20 | runner SQLite-only ~:824-842 | `daemon/migrations/runner.py:815-842` — early return for any non-SQLite engine (`:837-842`), with the ordering invariant note `:844-850` (the PG early-return MUST stay ahead of the duplicate-version guard). | CORRECT |
| 21 | model ~:56-59 | see #14. | CORRECT |
| 22 | **a new TABLE does not need a PG mirror** | `daemon/manager.py:880, :898-912, :925, :950, :983, :996, :1072, :1095, :1112` — repeated doctrine: a brand-new table is created by `SQLModel.metadata.create_all()` on PG, so **no `_ensure_postgres_columns` mirror**; only *existing*-table column adds need one. Same rule stated for the room tables. | CORRECT — confirms the table recipe |

### 1.5 Room tool registration (the family the new verb joins)

| # | Fact | `file:line` |
|---|---|---|
| 23 | `ROOM_CATEGORY_KEY = "room"` | `daemon/tools/room.py:129` |
| 24 | `ROOM_TOOLS` tuple (5) | `daemon/tools/room.py:134-140` |
| 25 | factory `create_room_tools(manager, *, current_instance_id, agent_id, agent_tag)` | `daemon/tools/room.py:483-489` |
| 26 | per-verb decorator pair (`@register_tool_category` ABOVE `@tool`) | `room.py:507-509` (create), `:608-610` (post), `:829-831` (read), `:954-956` (task_decision), `:1083-1085` (close) |
| 27 | `_gate` (layer-2 authz, FIRST logic of every body) | `room.py:232-259`; `_is_authorized` `:215-229` |
| 28 | `DYNAMIC_TOOL_NAMES` room names | `_tool_registry.py:26` (opens), room block `:352-365` |
| 29 | `KNOWN_TOOL_NAMES` room names | `_tool_registry.py:1749` (opens), room block `:2160-2166` |
| 30 | `PRIVILEGED_TOOL_CATEGORIES` + `"room"` entry #23 | `:486` (opens), `:905-935` (room block; `"room"` at **:935**) |
| 31 | `CATEGORY_MODULES["room"]` | not in the `:1317-1715` literal — **`room` is NOT in `CATEGORY_MODULES`** (the settings/pok/etc. literal). The AST scanner still finds room because `create_room_tools` is imported by `instance.py:318`; the drift pin is `test_frozen_tool_name_discovery` (see §2.3). Verify before adding a *new module*: a new `daemon.tools.room_tags` module would need a `CATEGORY_MODULES` entry or be invisible to the AST census. |
| 32 | construction extend (third registration step) | `daemon/tools/instance.py:7440-7466` — `tools.extend(create_room_tools_if_available(manager, current_instance_id, agent_id, agent_tag=version_tag))`; the comment `:7447-7451` is binding: the extend MUST precede `create_help_tool`, `scan_tools_for_full_docs`, and `_apply_tool_filter` |
| 33 | wrapper factory | `instance.py:3061-3097` `create_room_tools_if_available` |
| 34 | cold-boot docs warm list | `daemon/loader.py:571` (import), `:625` (`room_tools = create_room_tools(None)`), `:650-655` (flatten loop includes `room_tools`) |
| 35 | category help prose | `room.py:108-125` (`CATEGORY_NAME = "Room"`, `CATEGORY_DOC`) |

### 1.6 Event loop / lock

| # | Fact | `file:line` |
|---|---|---|
| 36 | per-room `asyncio.Lock` registry | `daemon/repositories/room/service.py:155-181` `get_room_lock` (double-check under `_locks_guard`, LRU move-to-end, oldest-eviction at `MAX_ROOM_LOCKS`) |
| 37 | the ONLY lock-taking write path | `service.py:252-300` `append_message` — `lock = await self.get_room_lock(room_id)` `:279`, `async with lock:` `:280`, `await asyncio.to_thread(self._repo.append_message, …)` `:281-294` |
| 38 | read/list/member facades all `to_thread` | `service.py:435-450` (`get_member`, `list_members`), `:452-463` (`list_member_rooms`), `:465-479` (`read_messages`) |
| 39 | tool-side off-loop DB touches | `room.py:551-553` (`await asyncio.to_thread(_tree_root_id, …)`), `room.py:869-874` (`await room_service.read_messages(...)`), `room.py:888-890` (`advance_read_cursor`) |
| 40 | spawn holds the room lock across the spawn call | `instance.py:3843-3855` — `room_lock = await manager._room_chat_service.get_room_lock(...)`; `async with room_lock:` wraps `manager.spawn_instance(...)` |
| 41 | rule statement in the module header | `room.py:75-76` — *"Every message-path DB touch is OFF-LOOP (`asyncio.to_thread` via the room service — the v0.27.14 event-loop discipline)"* |

### 1.7 16-member cap + auto-join

| # | Fact | `file:line` |
|---|---|---|
| 42 | `validate_room_join` 5 conjuncts | `daemon/repositories/room/membership.py:236-314`; docstring `:242-262` |
| 43 | caps | `membership.py:126` `ROOM_MAX_MEMBERS = 16`; `:127` `ROOM_MAX_ACTIVE_ROOMS_PER_TREE = 8` |
| 44 | how the cap is counted | `membership.py:282-289` — `len(session.exec(select(ChatRoomMember).where(room_id==…, state=ACTIVE)).all())`; refusal at `:290-295` `RoomJoinMemberCapError`; **owner's seeded row COUNTS, LEFT rows are FREE** (LEFT excluded by the `state == ACTIVE` filter, docstring `:252-254`) |
| 45 | **the COUNT runs in its OWN `Session`** | `membership.py:263` `with Session(engine) as session:` — a separate transaction from the spawn insert |
| 46 | failure surfaces as a distinct typed error + agent text | `RoomJoinMemberCapError` rendered by `_format_room_join_refusal` `instance.py:3219-3223` (`"spawn refused — room join rejected: member cap … HINT: reuse existing members via send_message instead of spawning new ones."`) |
| 47 | non-fatal join mode | **ABSENT.** `_prepare_room_join` (`instance.py:3141-3191`) raises; the spawn path catches at `:4011-4026` and returns a refusal string — the spawn does **not** complete. Confirmed by `research-findings-room-core.md` #27 (grep `auto_join|warn_and_continue|join failed` → no non-fatal path). |
| 48 | **ordering risk for auto-join** | `_prepare_room_join` (validate) runs at `instance.py:3826` — **BEFORE** `get_room_lock` at `:3844`. Two concurrent spawns can both pass the 16-cap COUNT (own session, no lock, READ COMMITTED) then both insert under different lock acquisitions in sequence. The lock serializes inserts but does not invalidate the pre-computed admission. Any auto-join lane inherits this (accepted residual A-P2-10 covers the manual case). |

---

## 2. EXACT REGISTRATION CHECKLIST — a new `room`-family tool

Target shape: one new verb (working name `room_set_working_tags`) added to the existing
`daemon/tools/room.py` factory. **Do not create a new category** (§3 of the sibling doc's
recommendation agrees; and §1.2 #11 shows `ari` already holds `room` but not `instance`).

### 2.1 Module + factory (`daemon/tools/room.py`)
1. Add the name to `ROOM_TOOLS` (`room.py:134-140`) — this tuple is imported by the
   registration test (`test_room_registration.py:63-70`) so it is the single source for the
   test's expected set.
2. Add the verb inside `create_room_tools` with the decorator pair in this order:
   `@register_tool_category(ROOM_CATEGORY_KEY)` **above** `@tool(args_schema=…Input)`.
   Order is pinned (`test_room_registration.py:190-198`).
3. If the verb takes structured args, hoist the pydantic `Input` model to **module level**
   (the `c2r-hoist-c` rule) — `test_module_level_inputs_c.py:44-60` already lists
   `daemon.tools.room` as a hoisted surface and pins byte-identity of the OpenAI payload;
   adding a factory-local class there reds that file.
4. First statement of the body must delegate to `_gate(...)` (`room.py:232`); the AST pin at
   `test_room_registration.py:330-384` requires the literal `_gate` call as the first
   executable statement.
5. Resolve membership before any write: `await room_service.get_member(room_id, caller_instance_id)`
   and require `state == "active"` (the RK-7-before-append shape, `room.py:657-669`).

### 2.2 Registry literals (`daemon/tools/_tool_registry.py`)
6. `DYNAMIC_TOOL_NAMES` += the name (room block `:352-365`, inside the frozenset opened at `:26`).
7. `KNOWN_TOOL_NAMES` += the name (room block `:2160-2166`, frozenset opened at `:1749`).
   **Both name-sets must carry it or `test_frozen_tool_name_discovery` reds**
   (`settings_tools.py:101-103` states this rule; count pin `test_pok_gate_tool_unit.py:1008`
   → `len(KNOWN_TOOL_NAMES) == 271`, **this literal must be bumped**).
8. `PRIVILEGED_TOOL_CATEGORIES` — **no change** (`room` is already entry #23 at `:935`).
   Do not append anything: the set is trailing-order pinned and counted (23).
9. `CATEGORY_MODULES` — **no change required** while the verb lives in `room.py`
   (room is discovered via `instance.py:318`'s import + the AST scan; `room` has no
   `CATEGORY_MODULES` entry today — see §1.5 #31). A *new module* would need one.

### 2.3 Construction + docs
10. Nothing to change in `instance.py:7462-7466` or `loader.py:625` — both call the factory
    and receive all verbs automatically.

### 2.4 `meta.json` grants
11. **No change**: `ari` already has `"room"` (`agents/ari/meta.json:52`). If the verb must be
    ari-only, add the in-body `agent_id == "ari"` gate (the `notify_user` precedent,
    `_tool_registry.py:729-748`) — a literal tool name in an allow list bypasses the category
    gate, so an in-body gate is the second layer.

### 2.5 Every pin that asserts tool lists (mechanical fan-out)

| Pin file | What it asserts | Must change? |
|---|---|---|
| `tests/unit/tools/test_room_registration.py:70` | `TOOL_NAMES = frozenset(ROOM_TOOLS)` | auto (via tuple) |
| `…:177-182` | AST discovery finds every name in `ROOM_TOOLS` | auto |
| `…:184-188` | `set(tools) == set(TOOL_NAMES)` | auto |
| `…:190-198` | decorator count == `len(TOOL_NAMES)`, order | auto |
| `…:262-270` | `PRIVILEGED_TOOL_CATEGORIES == EXPECTED_PRIVILEGED_SET` and `len == 23` | **no** (category unchanged) |
| `…:272-287` | `"room"` is the *trailing* entry of the registry literal | **no** |
| `…:319-323` | `ari` allow array's `allow[-1] == "room"` | **no** (add is inside the category) |
| `tests/unit/tools/test_guidelines_registration.py:325-335` | ari tail: `allow[-4]=="guidelines"`, `[-3]=="instance_read"`, `[-2]=="instance_ops"`, `[-1]=="room"` | **no** |
| `tests/unit/tools/test_prompt_assent_registration.py:245` | `allow[-1] == "room"` | **no** |
| `tests/unit/tools/test_prompt_reload_pins.py:220` | `allow[-1] == "room"` | **no** |
| `tests/unit/test_memoir_registration.py:356` | `allow[-1] == "room"` | **no** |
| `tests/unit/test_pok_grant_pins.py:193` | `allow[-1] == CATEGORY` | **no** |
| `tests/unit/tools/test_pok_gate_tool_unit.py:1008` | `len(KNOWN_TOOL_NAMES) == 271` | **YES → 272** |
| `tests/unit/tools/test_module_level_inputs_c.py:44-60` | hoisted-class census incl. `daemon.tools.room` | **YES if a new Input class is added** |
| `tests/unit/tools/test_frozen_tool_name_discovery.py::test_known_tool_names_matches_source_exactly_no_drift` | source ↔ `KNOWN_TOOL_NAMES` bidirectional | auto once #7 is done |
| `test/packs/group_chat_room_a1b_router_service_tool_pins_unit_test.sh:60` | `EXPECTED_NODES=126` (self-derived `--collect-only` guard) | **YES if new tests land in that file set** |

> **The single dangerous pin**: `len(KNOWN_TOOL_NAMES) == 271`
> (`test_pok_gate_tool_unit.py:1008`). It is a hard literal in a file whose name has nothing
> to do with rooms — it will red in a surprising place.

---

## 3. STORAGE DECISION INPUTS — metadata vs column vs table

### Option A — `instance_metadata` JSONB (ZERO migration)
- **Model already arbitrary**: `instance/models.py:64-67` — `dict[str, Any]`, `JSONBType`, no validator.
- **Write paths** (must be one of these two; `update()` rejects it at `repository.py:1887-1891`):
  - `set_metadata(id, key, value, session=None)` `repository.py:3077` — supports a **caller-owned session** → can commit together with an audit row (`_set_metadata_on_session` `:3122`).
  - `set_metadata_many(id, updates)` `repository.py:3189` — one atomic UPDATE for N keys, **no session param** (own commit at `:3224`).
- **Read path for a filter/roster**: `find_instances_with_metadata_key` `repository.py:3019-3075` is the existing precedent for "find instances whose metadata key equals value", dialect-aware (`metadata -> key` on PG; `json_extract` on SQLite). A *containment* query (`working_tags @> ["x"]`) has **no existing helper** — it must be written (PG `@>`, SQLite `json_each`).
- **Migration cost**: zero. No `.sql`, no `_ensure_postgres_columns` entry, no model change.
- **Tradeoffs**: global (cross-room) by nature; needs an extra batched read for the roster (`list_members` is a room-table SELECT, `repository.py:685-704`); no index by default (a tag filter would be a full scan unless a GIN index is added — which *is* a migration); no DB-level type/format constraint.

### Option B — new column on `chatroom_members` (per-room tags)
- **Cost**: NEW `.sql` (ADD COLUMN) + `_ensure_postgres_columns` entry + model field + `member_payload` (`repository.py:391-402`) + the column list pin in `test_room_models_and_migration.py:170-174`.
- **Tradeoffs**: per-room semantics are correct (a tag is a room role, not a global property); naturally rides `list_members` (one query, no N+1); the column list pin is an **exact ordered list** (`assert [c["name"] for c in info] == cols` at `:183-185`) so the new column must be appended in DDL order or the pin reds.

### Option C — separate `room_member_tags` table (normalized)
- **Cost**: one CREATE TABLE `.sql` (no PG mirror needed — §1.4 #22), model, FK to `(room_id, instance_id)` composite PK, index. Most flexible (many tags per member, per-tag queries are indexed), but the most code: a join in `list_members`, a new repository module/section, and the migration-lockstep test needs a 4th table in its "exactly three CREATE TABLE" pin (`test_room_models_and_migration.py:140` → `test_migration_has_exactly_three_create_tables`) — **that pin is named and counted; it must be re-aimed, not just extended.**

### Recommendation input (decision, not mine to make)
`instance_metadata` is the only ZERO-migration option and it is already the storage the
sibling doc's Lane (e) assumes for the batched roster fetch
(`research-findings-room-core.md:119`). A per-room column is the semantically tighter shape
and cheaper at read time. A separate table is only justified if tags need independent
cardinality or index-backed filtering.

---

## 4. MIGRATION RECIPE — column vs table, with lockstep updates

### 4.1 New COLUMN → three artefacts, in lockstep

| Artefact | Precedent | Rule |
|---|---|---|
| (1) SQLite `.sql` | `daemon/migrations/versions/20260724_000001_add_agent_tag_to_instances.sql:29-38` | `-- UP` then `ALTER TABLE … ADD COLUMN …;` then `-- DOWN`. **DOWN must not end with a semicolon** (runner splits on `;`, note at `:36-38`). Filename `YYYYMMDD_HHMMSS_name.sql`; the prefix must be globally unique (`test_room_models_and_migration.py:111-118`). |
| (2) PG mirror in `_ensure_postgres_columns` | `manager.py:9465-9466` | `"ALTER TABLE <t> ADD COLUMN IF NOT EXISTS <c> <TYPE>"` inserted into the `statements` list (`:9399+`). `IF NOT EXISTS` is mandatory (doctrine `:9384-9387`). SQLite never reaches this list (`:9505-9508`). |
| (3) model field | `instance/models.py:56-60` | SQLModel field with `sa_column=Column(...)`; nullable so no backfill. |

A fresh PG DB gets the column from `create_all()`; an existing PG DB from (2); SQLite from
(1). All three must agree, or the lockstep pin reds.

### 4.2 New TABLE → one artefact (+ model), no PG mirror

| Artefact | Rule |
|---|---|
| (1) `.sql` with `CREATE TABLE IF NOT EXISTS` | `20261115_080000_create_chatroom_tables.sql` is the model (3 tables in one file, `-- UP`/`-- DOWN`). |
| (2) model registered with `SQLModel.metadata` | `create_all()` on PG owns the table (`manager.py:880`, `:996`, `:1072`). **No `_ensure_postgres_columns` entry.** |
| (3) runner stays SQLite-only | `runner.py:837-842` — no change. |

### 4.3 `test_room_models_and_migration.py` — what must be updated

If `chatroom_members` (or `room_messages`) gains **a column**:
- `test_migration_tables_carry_the_pinned_columns` (`:158-197`) — the `expected` dict at
  `:170-174` (members) / `:175-181` (messages) is an **exact ordered list** compared with
  `==` at `:183-185`. Append the new column in physical DDL order.
- `test_index_lockstep_models_vs_migration` (`:274`) — only if an index is added.
- `test_migration_down_drops_exactly_what_up_created` (`:220`) — a DROP COLUMN in DOWN must
  be added/verified (SQLite <3.35 caveat is the `agent_tag` precedent).
- Any raw `count`/`== 3` table pin if a new table appears: `test_migration_has_exactly_three_create_tables` (`:140`).

If a **new tag TABLE** is added:
- `:140` (exactly three CREATE TABLEs) must be re-aimed — it is a *named, counted* pin.
- `:158-197` expected dict gains the new table.
- `:200` FK-shape pin, `:274` index lockstep, `:308` unique-constraint pin, `:333`
  `test_models_registered_with_sqlmodel_metadata`.

**Existing tables are also pinned by name**: `test_room_boot_f1_pin.py:186`
(`test_room_tables_have_no_taskless_ready_shape`) and `test_room_migration_runner_execution.py`
(16 nodes, real-runner execution) both read the executed schema.

---

## 5. KILL-SWITCH RECOMMENDATION

### 5.1 How a managed key is declared / resolved / re-read / what OFF means

- **Declared**: one `ManagedKeySpec` entry in `MANAGED_KEYS` (`settings_service.py:253`).
  Pattern (wedge, `:869-886`): `key=<name>`, `config_path=None` (DB/ENV-only — no backing
  Config field), `env_var=<ENV_NAME>`, `value_type="bool"`, `default=True/False`,
  `requires_restart=False`, `sensitive=False`, `description=…`.
- **Resolved**: `resolve()` (`:1065-1095`) walks `DB > env > yaml > default` (`:1072-1074`);
  each tier is parsed+validated by the SAME validator as the backing Field (Ruling 1); an
  invalid tier never wins (`:1114-1127`).
- **Re-read**: the *consumer* must re-read. The registry entry alone is VOID — the wedge
  docstring says so verbatim (`:883-884` *"the registry key alone is void"*) and the
  consumer implements it by resolving `svc.get_overrides()` **per tick**
  (`waiting_children_watchdog.py:1117-1152`, memoised one read per tick at `:1130-1132`).
- **"default ON/OFF" means**: `default=` is *the lowest ladder tier only*. "Absence of the
  key = ON" (wedge) is implemented by initialising `enabled = True` before the override
  lookup (`:1133`) and treating a missing override as "keep the default". Fail-open vs
  fail-closed is decided by the consumer's `try/except` (`:1138-1139` fails OPEN here) —
  not by the registry.
- **Validators available**: `value_type` ∈ {int,float,bool,str}; `ge`/`gt`/`le`;
  `allowed_values`; `sensitive` (redacts the value in audit lines).

### 5.2 Which is cheaper — with evidence

| Criterion | Managed key | Env-only (in-body, direct `os.environ`) |
|---|---|---|
| Code volume | ~18 lines (one dict entry) | ~15 lines (one resolver helper) |
| Files touched | `settings_service.py` + **pin file** `tests/test_settings_resolution.py:710` (`len==26`) and its `EXPECTED_MANAGED_KEYS` set (`:711`) | 1 file (+ `.env.example`) |
| Pin churn | **1 count + 1 set literal** (`:710-711`), plus any `len(MANAGED_KEYS)` UI test (`test_daemon_settings_api.py:256` is dynamic, no pin) | **zero** |
| Runtime flip without restart | **Yes, truly** — `get_overrides()` reads the DB row each call; `requires_restart=False` (`:875`) | **No, in practice** — `os.environ` of a running process cannot be mutated from outside; the env is fixed at exec. Env-only flip = restart (or a launcher env change). |
| FE/operator surface | Free — the FE renders generically off the registry (`:227-228`) | Must write a router + schema (the `routers/settings.py:1055-1076` + `schemas.py:2330-2351` pair) |
| **Resists `ari` self-toggling** | **NO** — `ari` holds the `settings` category (`agents/ari/meta.json:37`), so `settings_set` is reachable and the ladder is **DB > env** (`:1072-1074`) → an ari DB write **beats an operator env OFF**. | **YES** — a direct `os.environ.get` bypasses the ladder entirely (the `instance_ops` shape). |

**Recommendation: env-only, read directly in the tool body — the `instance_ops` shape**
(`daemon/tools/instance_ops.py:175` `KILL_SWITCH_ENV`, `:247-256`
`_resolve_instance_ops_enabled` = `os.environ.get` per call, explicit off-spellings
`{"0","false","no","off","disabled"}`).

Why, in one sentence of evidence: `ari` holds `settings` (`meta.json:37`) and the managed-key
ladder resolves **DB above env** (`settings_service.py:1072-1074`), so a DB-tier kill-switch is
**agent-overridable by the very agent it constrains**; a direct env read is the only shape that
holds, and it is also the cheapest (zero pin churn).

**Counter-case to record**: if the switch must be *operator-flippable at runtime without a
restart*, the managed key is the only option that delivers it (env is fixed at exec), and the
wg-edge precedent proves the per-tick re-read costs one DB read per tick
(`waiting_children_watchdog.py:1130-1132`). In that case accept the ari-writability, or pair it
with an in-body `agent_id != "ari"` guard on `settings_set` — which does not exist today.

---

## 6. TEST MATRIX per lane (a)–(e)

### 6.0 Existing room test inventory (22 files, `tests/unit/**/test_room_*.py` + siblings)

| File | Nodes | One-line coverage |
|---|---|---|
| `repositories/test_room_repository.py` | 52 | P1 repo behavior matrix: create+owner seed, append seq, read predicate, purge, limit guard |
| `repositories/test_room_membership.py` | — (≈30) | P2 membership: the 5 admission conjuncts, 16-cap (owner counts, LEFT free), 8-room tree cap, suffix registry, leave, join/leave events |
| `repositories/test_room_models_and_migration.py` | 13 | **model↔DDL lockstep**: exact column lists, FK NO ACTION shape, DOWN drop, index lockstep, enum totality |
| `repositories/test_room_migration_runner_execution.py` | 16 | real-runner execution of the `.sql` (pre-mark, ledger, driver fingerprints) |
| `repositories/test_room_boot_f1_pin.py` | 8 | boot pins: tables exist at birth, no taskless-ready shape |
| `repositories/test_room_gc_repository.py` | 6 | P6 GC query surface (cursor guard) |
| `repositories/test_room_close_producer.py` | 9 | closed-state producer |
| `repositories/test_room_capability_row_pin.py` | 5 | §2.1 capability row: active/closed/purged semantics |
| `services/test_room_delivery.py` | — | P3 delivery router behavior |
| `services/test_room_delivery_refactor_pins.py` | 10 | H1/H2 extraction pins |
| `services/test_room_naming.py` | — | P2 naming cascade (D-S3) |
| `services/test_room_nudge.py` | — | P4 nudge hooks |
| `services/test_room_post_cap.py` | 12 | §9 per-turn post budget (manager level, turn reset) |
| `services/test_room_gc_sweeper.py` | 25 | P6 purge sweeper (14d/72h, dry-run) |
| `services/test_room_p6_wiring_pin.py` | 6 | P6 wiring pin (no second budget impl) |
| `services/test_spawn_room_join_broadcast.py` | 7 | spawn→join broadcast seam (fire-and-forget) |
| `tools/test_room_tools.py` | — | verb matrix: happy paths + typed refusals for all 5 verbs |
| `tools/test_room_registration.py` | — | **registration seam**: AST discovery, decorator order, privileged set+count, allow census, gate-first |
| `tools/test_room_post_cap.py` | — | §9 budget at the `room_post` tool |
| `tools/test_room_close.py` | 9 | `room_close` verb (owner-only, typed, read-only after close) |
| `routers/test_room_http_api.py` | 16 | P6 HTTP room-read (GET only, clamped cursor) |
| `routers/test_rooms_list_api.py` | 41 | tree-scoped rooms list |
| `routers/test_room_sse_resolution.py` | — | SSE room-resolution pre-branch |

Coverage assignment: **post resolution/routing** → `test_room_delivery.py` + `test_room_tools.py::test_room_post_*`; **read** → `test_room_tools.py::test_room_read_*` + `test_room_repository.py`; **roster/users** → `test_room_membership.py` + `test_room_tools.py` (`_member_dict`); **spawn join** → `test_room_membership.py::TestValidateRoomJoin` + `test_spawn_room_join_broadcast.py`; **close/GC** → `test_room_close*.py` + `test_room_gc_*.py` + `test_room_capability_row_pin.py`; **migration lockstep** → `test_room_models_and_migration.py` + `test_room_migration_runner_execution.py`.

### 6.1 How prior lanes did staged verification + functional packs (harness map — NOT run)

- **Packs** live in `test/packs/*.sh`. The room family is two packs split by directory for the
  280s inner / 300s outer timeout:
  - `test/packs/group_chat_room_a1a_repo_pins_unit_test.sh` — 6 `tests/unit/repositories/` files.
  - `test/packs/group_chat_room_a1b_router_service_tool_pins_unit_test.sh` — 8 files, `:21`
    `EXPECTED_NODES=126`, `:60` literal.
  - Contract (`:37-55`): dual-layer timeout (inner `timeout 280`, caller 300); `-p no:xdist -p
    no:randomly`; **per-variable** `POSTGRES_*` scrub (a glob is a silent no-op); 
    `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned **explicitly**; repo `addopts` kept so a
    postgres-marked node can never touch a DB; **slicing proof** — re-derive the node count with
    `--collect-only` and FAIL on drift; **vacuous-verdict guard** — zero passed = FAIL;
    `RESULT: PASS|FAIL|TIMEOUT`, exit 0/1/124.
- **Registration in `PACKS.md`**: `.agents/tester/PACKS.md` (6,289 lines). A lane's block
  records base sha, measured nodes, mutation proof, and `THE PACK WAS NOT RUN` when arms are
  missing. `tests/unit/test_disk_inflight_detector.py:3671`
  (`test_packs_md_row_count_matches_the_collect_only_census`) guards that a PACKS.md row's node
  count matches the collected census — **a new pack row must carry an accurate count**.
- **STAGED verification** shape (from `LESSONS/2026-11-15-group-chat-p2-gate-harness.md`,
  `RESULTS/2026-11-15-group-chat-p1-tester-gate.md`): dual-side (BASE + HEAD) digests built from
  **junitxml** (not stdout); per-variable `POSTGRES_*` + `ENSEMBLE_AUTH_*` scrub on **both** legs;
  `connect_args={"options": "-csearch_path=<schema>"}` for private-schema probes (a `SET
  search_path` listener is silently reverted); classify by exit code + junitxml; never grep
  `RESULT:` for failure.
- **P5 gate lesson**: a new **tool category** reds unrelated files — 12 lane-attributable unledgered
  reds in `gc_p5` came from adding `room` (`test_room_registration.py:22-36` records the
  SAME-PR pin rule). Adding a *verb* to an existing category avoids the category-grant fan-out
  but still trips the `KNOWN_TOOL_NAMES` count.

### 6.2 TEST MATRIX — insertion points and assertions per lane

**Lane (a) — predefined auto-join room (must not brick spawn)**
| Insertion point | Test | Must assert |
|---|---|---|
| NEW `tests/unit/tools/test_instance_auto_join.py` (or extend `tests/unit/services/test_spawn_room_join_broadcast.py`) | auto-join happy path | when a designated room exists, the child's membership row is created and the spawn result carries the final per-room name (mirror `instance.py:3253`, `:3864-3875`) |
| same | **non-join-or-die** | a join failure (cap / closed / cross-tree / unknown) must NOT abort the spawn: instance row exists, `room_join` metadata absent or marked skipped, result string names the skip |
| same | disabled path | with the kill-switch OFF (or no designated room configured) the spawn path is **byte-identical** to the pre-lane path (the `create_room_tools` no-service posture, `instance.py:3068-3072`) |
| `tests/unit/repositories/test_room_membership.py` | cap inheritance | auto-join uses the SAME `validate_room_join` (`membership.py:236`); a 16th/17th member behaves exactly as the manual path (`:243-299`) |
| `tests/unit/tools/test_instance_auto_join.py` | **concurrency residual** | two concurrent auto-joins where the room sits at 15 actives: assert the documented behaviour (both may pass the pre-lock COUNT per §1.7 #48) so the residual is *pinned*, not discovered later |

**Lane (b) — `working_tags` storage + tool**
| Insertion point | Test | Must assert |
|---|---|---|
| NEW `tests/unit/tools/test_room_working_tags.py` | tool happy path | write then read back the same tags; author identity = `caller_instance_id`; membership gate refuses a non-member BEFORE any write (mirror `room.py:657-669`) |
| same | validation | tag bound/charset enforced with a **typed token** (the `TOKEN_INVALID_ROOM_NAME` precedent, `room.py:169`, `:522-537`) |
| same | kill-switch OFF | tool returns the disabled envelope and **nothing is written** (the `tunables.py:117-134` shape) |
| same | audit | if the write is audit-coupled, the audit row and the metadata write commit together (mirror `instance_ops.py:2001-2024`) |
| `tests/unit/tools/test_room_registration.py` | registration | extend for the new verb: `ROOM_TOOLS` membership, decorator order, gate-first (§2.1) |
| NEW `tests/unit/repositories/test_instance_working_tags_metadata.py` | storage atomicity | `set_metadata_many` single-statement; concurrent writes to DIFFERENT keys compose (docstring `repository.py:3086-3092`); `update()` still rejects `instance_metadata` (`:1887-1891`) |

**Lane (c) — tag addressing in post**
| Insertion point | Test | Must assert |
|---|---|---|
| `tests/unit/services/test_room_delivery.py` (extend) | tag→members resolution | a tag expands to exactly the ACTIVE members whose working_tags contain it; unknown tag ⇒ typed warning, never a silent drop |
| `tests/unit/tools/test_room_tools.py` (extend `test_room_post_*`) | persist + route | the RESOLVED member **names** persist in `tagged_members`/`addressed_members` (`room.py:739-740`) — routing re-resolves names (`room_delivery.py:282-338`), so storing a raw tag string breaks delivery |
| same | interaction with `@name` | a literal `@name` and a tag that resolves to the same member must not double-deliver |

**Lane (d) — tag channel view in read**
| Insertion point | Test | Must assert |
|---|---|---|
| `tests/unit/repositories/test_room_repository.py` (extend `list_messages` tests) | filter | `list_messages(..., tag=…)` returns only messages carrying that tag; `limit<=0` still raises **before** any DB work (`repository.py:1022-1023`) |
| same | fail-closed predicate | the tag filter must not bypass `_require_room_access` (`repository.py:1024`) |
| `tests/unit/tools/test_room_tools.py` (extend `test_room_read_*`) | cursor clamp | the tag-filtered read still clamps `next_after_seq` (`room.py:913-926`) and still advances the read cursor (`:886-890`) |
| NEW/extend | storage | if a message-tag column is added: migration lockstep per §4.3 + `_message_payload` (`repository.py:405-420`) |

**Lane (e) — roster tags**
| Insertion point | Test | Must assert |
|---|---|---|
| `tests/unit/repositories/test_room_membership.py` (extend `list_members` tests) | batched fetch | ONE extra query for all members, not one per member (the N+1 lesson: `group-chat-p5-d6-digest-builder-n-plus-one.md` measured 11 queries/room; a per-member tag read would make it worse) |
| same | payload shape | `member_payload` (`repository.py:391-402`) gains `working_tags`; all consumers tolerate the additive key (callers listed in `research-findings-room-core.md:123`) |
| `tests/unit/tools/test_room_tools.py` | public shape | `_member_dict` (`room.py:337-344`) surfaces tags; the roster in `room_read` (`:945`) carries them |
| `tests/unit/services/test_room_nudge.py` / joined-room | budget | tags rendered in the roster line must respect `ROOM_ROSTER_MAX_CHARS=600` (`joined_room_context.py:81`, `:204-205`) — a long tag set must truncate, never silently drop the guidelines |

### 6.3 Cross-lane gates every lane must pass
- `tests/unit/tools/test_room_registration.py` (whole file) — registration seam.
- `tests/unit/tools/test_module_level_inputs_c.py` — if any new `Input` class.
- `tests/unit/tools/test_frozen_tool_name_discovery.py` — if a tool name is added.
- `tests/unit/tools/test_pok_gate_tool_unit.py:1008` — the `KNOWN_TOOL_NAMES` count.
- `tests/unit/repositories/test_room_models_and_migration.py` — if any schema change.
- `tests/unit/repositories/test_room_boot_f1_pin.py` + `test_room_migration_runner_execution.py` — executed-schema pins.

---

## 7. EVENT-LOOP RULE

**Pattern (verified, three layers):**

```
async tool body (daemon/tools/room.py)
  → async service facade (daemon/repositories/room/service.py)  ← asyncio.to_thread
    → sync repository (daemon/repositories/room/repository.py)  ← SQLAlchemy Session, no lock
```

- Tool bodies are `async def`; every DB touch is wrapped: `await asyncio.to_thread(...)`
  (`room.py:551-553`, `:869-874`) or delegated to a service coroutine that wraps `to_thread`
  (`service.py:281-294`, `:438-440`, `:445-450`, `:461-463`).
- **The repository layer is lock-free**; `RoomChatService` is the ONLY serialization point.
  Because the service lock is `asyncio`-only, it serializes within one daemon process only —
  `UNIQUE(room_id, seq)` / `UNIQUE(room_id, member_name)` are the cross-process backstops
  (`service.py:271-273`; `room.py:165-166`).
- The module header states the rule as binding: *"Every message-path DB touch is OFF-LOOP
  (`asyncio.to_thread` via the room service — the v0.27.14 event-loop discipline)"*
  (`room.py:75-76`).

**Rule for the new `working_tags` write:**
1. Do the DB write in a **sync** repository method; expose it as an **async** service method
   that does `await asyncio.to_thread(self._repo.<method>, ...)`.
2. Take the **per-room lock** (`await self.get_room_lock(room_id)`; `async with lock:`) only
   if the write races another same-room writer (the `append_message` shape, `service.py:279-280`).
   A single-row `jsonb_set` on a *different column* is atomic at the statement level and does
   not need the room lock — but a read-modify-write of a tag SET does.
3. All validation/refusals happen **before** the `to_thread` hop (the `room.py` gate ordering),
   so no exception crosses the thread boundary.

**Rule for the tag-filtered read:** it is read-only, so **no lock**; go straight
`async service → to_thread → sync repo`, keeping the `limit <= 0` guard and the
`_require_room_access` predicate in the repository **before** any SQL (`repository.py:1022-1024`).
Never `await` a sync function and never call a repository method from a tool body
(the D14 rule: the tool layer never touches repositories — stated at `tunables.py:169-175`).

---

## 8. RISKS

1. **Auto-join can brick spawn** (lane a). There is **no** non-fatal join mode. Every admission
   failure raises `RoomJoinError` and the spawn returns a refusal without completing
   (`instance.py:3826`, `:4011-4026`). Making auto-join non-fatal requires breaking the
   single-transaction membership contract (`instance_lifecycle.py:5930-5945`) — the membership
   row + `join_room`/`member_name` JSONB commit together today. A post-commit guarded join is the
   only shape that keeps the atomic contract.
2. **Admission is check-then-act across a lock boundary** (§1.7 #48). `validate_room_join` counts
   in its own session (`membership.py:263`) **before** the room lock is taken
   (`instance.py:3844`). Concurrent spawns can over-admit the 16-cap. Auto-join multiplies the
   racer population (every spawn is a potential joiner).
3. **`KNOWN_TOOL_NAMES` count literal** at `test_pok_gate_tool_unit.py:1008` (`== 271`) reds in an
   unrelated file when a tool is added.
4. **`set_metadata_many` has no `session=` param** (`repository.py:3189`), so an audit-coupled
   multi-key write is impossible on that path; `set_metadata` DOES support it (`:3077`,
   `:3100-3107`). Choose the primitive by whether the write must share the audit transaction.
5. **Managed-key kill-switch is agent-overridable by `ari`** (`meta.json:37` + ladder DB>env at
   `settings_service.py:1072-1074`). An operator env OFF is beaten by an ari DB write.
6. **No existing metadata containment query.** `find_instances_with_metadata_key` is an *equality*
   helper (`repository.py:3019-3075`); "instances whose `working_tags` contains X" needs new
   dialect-aware SQL (PG `@>`, SQLite `json_each`) — and without a GIN index it is a full scan.
7. **Roster N+1**. `list_members` is already 11 queries/room at the digest builder (measured,
   `group-chat-p5-d6-digest-builder-n-plus-one.md`). Lane (e) must add ONE batched query, not one
   per member.
8. **Message-tag identity is not persisted** today: `tagged_members`/`addressed_members` hold
   resolved member NAMES (`repository.py:413-414`), and routing re-resolves those names
   (`room_delivery.py:282-338`). Lane (d) that stores a raw tag instead of resolved names
   silently breaks delivery.
9. **Category fan-out on a new category.** Adding a *new* tool category (e.g. `room-tags`) would
   touch the 23-entry privileged set, its count pin, the trailing-order pins in five files, and
   the allow-census — the P5 gate produced 12 unrelated reds from one category addition. Join
   `room` instead.
10. **`CATEGORY_MODULES` has no `room` entry** (§1.5 #31): a new *module* for tags would be
    invisible to the AST census unless a `CATEGORY_MODULES["room_tags"]` (or similar) entry is
    added — and `test_frozen_tool_name_discovery` would then require the names in both
    `DYNAMIC_TOOL_NAMES` and `KNOWN_TOOL_NAMES`.
11. **Exact ordered column pins**: `test_room_models_and_migration.py:183-185` compares the column
    list with `==` (order-sensitive). A column added mid-table in the `.sql` reds the pin even
    though the schema is valid.
12. **`env-only` kill-switch is not runtime-flippable** in a running daemon (§5.2). If the
    operator needs a live toggle, only the managed key delivers it — accept risk #5 or add an
    `agent_id != "ari"` guard on `settings_set` (none exists).
