# Plan Overview — Ari Room + Working Tags (top-level synthesis)

**Commission:** Ari Room + Working Tags (`ari-room-working-tags`) — a tree-scoped predefined "Ari Room", a `working_tags` addressing vocabulary, tag-addressed posting, a tag channel view, and roster tag carriage.
**Lane:** worktree `/home/nea/ensemble-src-wt-ari-room-working-tags`, branch `feature/ari-room-working-tags`, base `origin/latest` = `855d94cf75c7e21b8a8fac23e66e4d27f03ba09d`.
**Planned:** 2026-12-03 (UTC) by the planner dispatch tree (3 explorers + 4 phase workers, partitioned by shared context).
**Status:** PLANNING ONLY. No source edited, no build run, no test run, no tag cut, **no live promote**.
**Authority:** design answers and the `## TOOL-SURFACE CONTRACT (v1, FROZEN)` live in [`decisions.md`](decisions.md) — FROZEN v1 (D-AR-1..8 + T-1..T-7). This overview and the phase files **cite** that text; they never re-decide it.

---

## 1. Objective

Give every agent tree a **canonical, self-provisioning "Ari Room"** — lazily materialized per tree root and auto-joined best-effort at spawn by **every Ari instance** (`agent_id == "ari"`), whichever surface created it — and a **`working_tags` addressing vocabulary** so teammates can be reached by *what they are working on* (`tag:<t>`) instead of only by name, with the tag channel view, roster carriage, and kill-switches all decided and frozen. The plan is complete when three phase files and this overview form one coherent, id-unique plan set whose every claim cites `file:line` at this worktree and whose every behaviour string matches `decisions.md` character-for-character.

**Mandate (Emperor, verbatim):**

> "The Ari group chat is a STANDING HABIT, not a probe or an optional extra. Every Ari instance speaks there as part of doing its work: what it is working on, what changed, what it needs, what is next. MILESTONES ONLY — one post per milestone, never a stream of consciousness."

> "ONE SYSTEM-PREDEFINED ROOM. All Ari instances join ONE predefined Ari room. An Ari instance NEVER creates its own room for Ari-to-Ari work."

> "IDENTITY = SHORT UUID / INSTANCE ID. There is NO nickname and NO slug."

> "WORKING_TAGS ARE THE CORE … Each instance SELF-SIGNS dynamic working_tags … A tag IS a dynamic sub-channel inside the one Ari room."

> "ADDRESSING: @short-id interrupts (only when the work genuinely needs them now); to: short-id routes without interrupting. Addressing a WORKING TAG reaches every instance currently carrying that tag — the cohort channel."

> "THE ROSTER IS THE CHANNEL MAP: members carry their short id plus their current working_tags … A tag dies when no live instance carries it."

---

## 2. Scope

### In scope

- **Phase 1 — prompt + docs (agent-facing surface):** `agents/ari/tools_note.md` room family + Which-Tool-When (new verb, `tag:` grammar), a spawn/auto-join paragraph, a guardrail sentence naming both env vars; the sealed-artifact re-pins the edits force (workflow.md/rule.md rows, same commit); baseline manifest regeneration.
- **Phase 2 — daemon (five lanes, D-AR-8):** lane (a) Ari-only auto-join, reclaim-every-attempt, short-id member names; lane (b) `room_set_working_tags` (witness + fail-closed audit); lane (c) tag addressing with author-excluded expansion; lane (d) tag channel view (mandatory dialect-branched SQL); lane (e) roster tags with liveness and 3-tag/`+N` render; the D-AR-7 migration (two nullable columns, live DOWN on both); the registration-pin fan-out; 3 NEW test files + 10 EXISTING files extended.
- **Phase 3 — release cut (stage only):** slot re-derivation, integration-tip advance, post-tip bump commit, annotated tag at the bump, explicit-refspec push, DETACHED stage at the tag, freshness-guard verification, `ENSEMBLE_ROLLBACK_SAFE=1` disclosure.
- The program-wide **plan-set integrity gate `G0.1`** (this overview, §10).

### Out of scope

- **NO LIVE PROMOTE.** The live promote ceremony (nonce, 3-factor attestation, `current` flip, rollback decision) is the Emperor's/operator's ceremony and is never performed by this lane (decisions.md hard constraint 7). Phase 3 ends at a ceremony-ready **staged** release.
- **Re-cutting any applied migration.** The base `20261115_080000` migration is not touched; no new table; no backfill (D-AR-7).
- **A runtime (no-restart) kill-switch.** ENV-only by decision (D-AR-6); a restart flip is acceptable for v1.
- **`_room_readable` widening/duplication** (decisions.md hard constraint 1), any new auth surface (constraint 2), any agent-facing room lookup that could leak unreadable rooms (constraint 3).
- **Base-red chases** — the four pre-existing reds in §9 are documented and NOT to be fixed here.

---

## 3. The eight design answers (one row per decision — no fused cells)

Decision strings below are copied **character-for-character** from `decisions.md` §1; that file is the sole authority.

| ID | Question | Decision | Primary evidence (file:line, this worktree) | Rejected alternative (why) |
|---|---|---|---|---|
| D-AR-1 | Predefined-room mechanism | Reserved name `ARI_ROOM_NAME = "ari-room"` + **durable marker `chatrooms.system_kind = 'ari_room'`** (constant `SYSTEM_ROOM_KIND_ARI`) identified by machinery-only `get_system_room(tree_root_id, system_kind, name)` (never agent-facing, no `_room_readable` widening); lazy materialization per tree_root, owner = tree ROOT; **UNCONDITIONAL Ari auto-join, post-commit best-effort** (every Ari spawn, `agent_id ∈ ARI_ROOM_JOIN_AGENT_IDS = frozenset({"ari"})`, auto-joins the tree's Ari room REGARDLESS of an explicit `join_room`; the explicit join stays strict/unchanged and ADDS a second membership) through ONE helper `maybe_auto_join_tree_room` with ENUMERATION-PREDICATE coverage: every direct `spawn_instance(` site in the tree is HOOKED (calls the helper) or EXPLICITLY WHITELISTED with a one-line reason (e.g. revive-of-existing-row, non-agent-creating, test-only); a funnel-level hook is acceptable only when it provably covers every Ari-creating path; the guard test asserts every direct site ∈ hooked ∪ whitelisted(list); reclaim on EVERY attempt (terminal/missing members only, never live/owner; outside the spawn txn; per-room lock; individual leave sessions; failure-tolerant); member_name = short id (shortest unique hex prefix ≥8, +4 up to 16, suffix backstop — no LLM naming); §10(f) control flow (nothing escapes to the refusal handlers; result always begins `Successfully spawned instance: <id>`; ≤1 auto-join OUTCOME line (two `room join:` lines possible when an explicit join coexists)) | §10.1 query + conflict matrix; `room.py:185` name regex; no UNIQUE(name) (`20261115_080000...sql:84-95`); `membership.py:236-314`; `instance.py:3720/4011/4020/4027/4065`; `instance_lifecycle.py:5930-5941`; `leave_room` zero production callers (`membership.py:464`, `service.py:387-405`); terminal set `room/models.py:161-166` | Zero-schema identities: owner-conjunct only (still adopts a root-created pre-lane room), agent-writable metadata pointer (ari holds `instance_ops`), colon-namespaced storage name (identity then rests on an unvalidated charset invariant) — all three fail the "cannot be hijacked" bar; every-agent auto-join (lifetime-cap saturation inside one fan-out + fleet-wide per-turn prompt tax) |
| D-AR-2 | working_tags storage + tool | `instance_metadata` JSONB key `working_tags` (zero migration; ONE instance-global set, resolves in EVERY room the caller belongs to — `room_id` is an **authorization witness, not a tag scope**); NEW verb `room_set_working_tags`, category `room`, replace-set semantics, audit-coupled write that **fails closed on a no-op** (`set_metadata` → None ⇒ raise ⇒ both halves roll back) | `instance/models.py:64-67` arbitrary JSONB; `instance/repository.py:1887-1891` update() rejects metadata; `:3077-3120` set_metadata has `session=`; `:3184-3187` returns None without raising; `instance_ops/repository.py:145-151` flushes audit before act; `agents/ari/meta.json:50-52` | `chatroom_members` column (3-artefact lockstep + exact-ordered pin churn for per-room semantics the tree-scoped room model doesn't need); separate `room_member_tags` table (most code; per-tag indexing solves a fleet-scale containment query that never happens) |
| D-AR-3 | Addressing grammar | `tag:<t>` tokens inside the EXISTING `tagged`/`addressed_to` lists; prefix dispatch total (colon illegal in member names and UUIDs); **author EXCLUDED from tag expansion in BOTH lanes** (interpretation note: ratified by the leader, flagged to the Emperor in the final report, design unchanged — see AMD-AR-15); a tag carried only by the author persists with NO warning and delivers to nobody; unknown tag (zero other carriers) = durable warning whose `name` is the FULL token `tag:<t>` + post succeeds; malformed tag = post refusal; names + tokens persisted in ONE append | §10.8 expansion predicate; `room_delivery.py:155-195` resolver (exact name :182, `_is_uuid_like` :183); member names `[a-z0-9-]{1,48}` (`membership.py:132-134`); persist `room.py:739-740`; `room_delivery.py:190` echoes raw input | New `tags` input field (duplicates the addressing surface and forks delivery lanes for no gain) |
| D-AR-4 | Channel-view persistence | NEW nullable column `room_messages.tags` (model `JSONBType`); `append_message` gains a `tags` bind; `room_read` gains optional `tag` filter via a **MANDATORY dialect branch** — PG `cast(RoomMessage.tags, postgresql.JSONB).contains([tag])` (⇒ `CAST(...) @> :p::JSONB`), SQLite `EXISTS(... json_each ... AND json_type(...)='array')`; **never** uncast `.contains`; guard order unchanged (`limit<=0` first); cursor gate `if messages and tag is None`; PG drift pin; NO backfill | Table at 14 executed cols; `_APPEND_MESSAGE_STMT` binds JSONBType (`repository.py:350-351`); guards (`repository.py:1022-1024`); `snapshot/repository.py:726-745` Blocker-1 precedent; append-only log, no UPDATE path (`repository/models.py:373-376`) | Preserved tokens elsewhere (reconstructing tag identity from resolved member names is impossible — names do not determine which tag produced them) |
| D-AR-5 | Roster tag carriage | Additive `working_tags` key on `member_payload` (key omitted when unset); ONE batched instance fetch — tags surfaced **only for LIVE (non-terminal) instances** (terminal → `[]`/omitted: "a tag dies with its last live carrier"); render caps at **3 tags + `+N`** with member-boundary truncation inside `ROOM_ROSTER_MAX_CHARS = 600` | `repository.py:391-402` member_payload; `:685-704` list_members; `get_instance_records` `:1510-1529`; `room/models.py:173-177` non-terminal set; `room.py:337-344`; `joined_room_context.py:81, :204-205`; R-9 measurement | Per-member second query inside the roster loop (N+1 — the digest builder already measures ~11 q/room); rendering all ≤8 tags per member (worst case 5,054 chars vs 600 — the B-1 crowding class) |
| D-AR-6 | Kill-switch | ENV-ONLY, both vars, default ON — through the house helper `env_flag_enabled` in `daemon/_env_flag.py` (stdlib-only leaf; identical semantics to the plan's `_env_flag(name, default=True)`), invoked via thin callers `resolve_working_tags_enabled()` / `resolve_auto_join_enabled()`; never copy the inverse-default precedent | `instance_ops.py:175` `KILL_SWITCH_ENV`, `:247-256` resolver; `ari_managing_empyrea.py:9-31` inverse default (absence ⇒ OFF) — the copy-paste trap ARC-13 names | Managed key (ari holds `settings` — `meta.json:37` — and the ladder resolves DB > env, `settings_service.py:1072-1074`, so a DB-tier switch is overridable by the agent it constrains; plus pin churn at `test_settings_resolution.py:710-711`) |
| D-AR-7 | Migration/upgrade path | **ONE migration, TWO nullable columns** (`room_messages.tags`, `chatrooms.system_kind`); exact file `20261203_000000_add_room_tags_and_chatroom_system_kind.sql`; **live DOWN on both** (PRECONDITION `sqlite>=3.35.0`); PG mirrors for BOTH (`tags JSONB`, `system_kind TEXT`); lockstep `PINNED_COLUMNS` for BOTH tables + version lists + the §10.4 replacement rollback assertion; no new table; no backfill. The marker column is required to make hijack impossible | §10.4 UP/DOWN text; live-DOWN precedent `20261116_083000…sql:43-45`; `runner.py:144-147` PRECONDITION parse, `:767-786` DOWN gate, `:788-795` comment-strip/split; `manager.py:9399+, :9528-9565`; runner-execution pins `:86-105, :228, :233, :287-289, :294-297, :414-427` | Widening the base migration `20261115_080000` (re-cutting an applied migration breaks every DB that already ran it); new table (re-aims the named count pin `test_room_models_and_migration.py:140` for zero benefit); a commented/inert DOWN (a passive rollback under `rollback_safe=1` is a false disclosure — the ledger row clears while the column persists) |
| D-AR-8 | Testing strategy | Per-lane (a)-(e) matrix (§2, D-AR-8) + the §6.5 deltas — reclaim matrix (incl. every-attempt trigger), short-id uniqueness/collision, author-excluded expansion, roster liveness, foreign-same-name/foreign-owned/closed/duplicate-marker cases, materialization race convergence, raise-injection, non-Ari spawn = zero room work, tier-1 naming spy never called, broadcast pin, PG drift pin, coverage-predicate guard test (every direct `spawn_instance(` site ∈ hooked ∪ whitelisted; the phase2 T2.3 SPAWN-SITE TABLE is the classification of record) — plus 3 NEW files, 11 EXTEND files, registration-pin fan-out, staged-verification harness; packs/PACKS.md counts re-derived | §6.5; pack contract `test/packs/group_chat_room_a1a...sh:37-55`, `a1b...sh:21,:60`; `test_disk_inflight_detector.py:3671`; `test_spawn_room_join_broadcast.py:266-289` | Ad-hoc per-PR test placement (the P5 gate produced 12 unledgered reds from one category addition — pin fan-out must be enumerated up front) |

---

## 4. TOOL-SURFACE CONTRACT — summary (authority: `decisions.md` §"TOOL-SURFACE CONTRACT (v1, FROZEN)")

**Pointer:** the contract in `decisions.md` (T-1..T-7) is the ONLY authority. Phase 1 (tools_note.md) and Phase 2 (daemon) cite it verbatim; a change is made by superseding that section first, never by drift downstream. The summary below is a navigation aid, not a second source.

### 4.1 Tool names + categories (T-1)

| Tool | Category | Status |
|---|---|---|
| `room_create` | `room` | existing; new refusal token `reserved-room-name` |
| `room_post` | `room` | existing; `tagged`/`addressed_to` gain the `tag:<t>` grammar |
| `room_read` | `room` | existing; gains optional `tag` filter param |
| `room_task_decision` | `room` | existing, unchanged |
| `room_close` | `room` | existing, unchanged |
| `room_set_working_tags` | `room` | **NEW**; one set per instance, visible in every room you belong to |
| `spawn_instance` | `instance` | existing, schema unchanged; **Ari-only**; **UNCONDITIONAL auto-join** — every Ari instance auto-joins REGARDLESS of an explicit `join_room` (an explicit `join_room` remains strict/unchanged and ADDS a second membership, so the result may carry TWO `room join:` lines); every direct spawn site is HOOKED or EXPLICITLY WHITELISTED (list in phase2/R2.13); whichever surface created the Ari instance; best-effort, non-fatal; result line on success or `auto-join: skipped (<ExceptionClassName>)` |

Categories: `PRIVILEGED_TOOL_CATEGORIES` unchanged (room is entry #23, `_tool_registry.py:935`); `CATEGORY_MODULES` unchanged; `DYNAMIC_TOOL_NAMES` + `KNOWN_TOOL_NAMES` each gain `room_set_working_tags`.

**T-2 semantics (cite verbatim):** `room_id` is the caller's **authorization witness, not a tag scope** — one instance-global set written to `instance_metadata.working_tags` resolves in EVERY room the caller belongs to; membership in any one room is sufficient. Target is ALWAYS the caller; `[]` clears. The audit act **fails closed on a no-op** (`set_metadata` → None ⇒ raise via `_require_written` ⇒ both halves roll back; no audit row when the instance row is absent).

### 4.2 Tag grammar rule (T-5)

`TAG_TOKEN := "tag:" TAG_NAME`; `TAG_NAME := ^[a-z0-9]+(-[a-z0-9]+)*$` (lower-kebab, no leading/trailing/double dash); `1 <= len(TAG_NAME) <= 32`; stored per member: ≤8 unique sorted names; storage charset forbids `:` so a stored tag can never itself parse as a `tag:` token. Prefix dispatch is TOTAL: a `tag:`-prefixed token never falls through to name/UUID resolution; a non-prefixed token never interprets as a tag. **Author excluded from expansion (BOTH lanes):** the resolution carrier set is `{m ∈ ACTIVE roster | t ∈ m.working_tags AND m.instance_id != author_instance_id}`; a tag carried only by the author persists in `tags` with NO warning and delivers to nobody; explicit name/UUID addressing is NOT author-excluded (`@self` still resolves to the author).

### 4.3 Token vocabulary (T-5, exact strings)

| Token | Surface | Failure posture |
|---|---|---|
| `unknown-tag` | `room_post` warning | grammar-valid tag matching ZERO carriers on the ACTIVE roster (author included in the count — an author-only tag does NOT warn); fail-SOFT delivery (post succeeds); fail-CLOSED observability (durable `resolution_warnings` row + return-JSON echo); `name` carries the FULL token `tag:<t>` |
| `invalid-tag` | `room_post` refusal; `room_set_working_tags` refusal | fail-CLOSED (post refused / write refused); never persisted |
| `tag-too-long` | `room_set_working_tags` refusal | fail-CLOSED |
| `too-many-tags` | `room_set_working_tags` refusal | fail-CLOSED |
| `feature-disabled` | `room_set_working_tags`, `room_post` (tag tokens), `room_read` (`tag` param) | fail-CLOSED; nothing written; never silently degraded |
| `reserved-room-name` | `room_create` refusal | fail-CLOSED before any DB touch (checked BEFORE `_is_valid_room_name`, exact string only) |

Auto-join skip reasons are **exception class names** (e.g. `RoomJoinMemberCapError`, `foreign-owned-system-room` for the marker conflict) — never free-form strings. Pre-existing tokens referenced but UNCHANGED: `invalid-room-name`, `room-not-found`, `room-closed`, `not-a-member`, `post-cap`, `room-cap`, `not-the-owner`, `invalid-input`, `room-service-unavailable`, `internal-error` (`room.py:144-169`).

### 4.4 Read-filter semantics (T-4 / T-6)

`room_read(tag=<bare tag name>)` ⇒ messages with `tags` ⊇ {tag}, seq-ordered; filter applied in SQL BEFORE `limit` through a **MANDATORY dialect branch** (decided before statement build): PG `CAST(tags AS JSONB) @> :p::JSONB`; SQLite `EXISTS (... json_each ... AND json_type(...)='array')`. **Never** uncast `.contains` (renders `LIKE … ::JSONB`); **never** build the PG cast form on SQLite (`visit_JSONB` absent ⇒ compile error). Guard order FROZEN: `limit <= 0` ValueError FIRST (`repository.py:1022-1023`), then `_require_room_access` (`:1024`), then filter, then `.limit()`. Cursor gate `if messages and tag is None` — a tag read NEVER advances `last_read_seq` (one UNFILTERED read acknowledges, R-11). Unknown tag → empty page, NOT an error. Legacy rows (`tags IS NULL`) never match. **History-vs-live:** tag reads return HISTORY; roster liveness is D-AR-5's rule (a tag dies with its last live carrier). No wildcard, no multi-tag v1; PG drift pin required.

### 4.5 Roster field (T-6)

Per member row (roster surfaces only): `"working_tags": ["<t1>", "<t2>", ...]` — sorted unique lower-kebab, ≤8, each ≤32 chars; **LIVE instances only** — a terminal instance's row shows `[]`/omitted ("a tag dies with its last live carrier"); a missing instance row ⇒ `[]`; key omitted on non-roster payloads (optional param `working_tags: list[str] | None = None`; key omitted when None). Joined-room roster render: `name[t1,t2,t3]` (≤3 tags) or `name[t1,t2,t3,+N]` (N = count − 3), names ≤24 chars, overflow cut at a MEMBER boundary with `…+N more`, inside `ROOM_ROSTER_MAX_CHARS = 600` (`joined_room_context.py:81, :204-205`); the 4000-char block cap (`ROOM_BLOCK_MAX_CHARS`, `:78`) untouched.

### 4.6 Both kill-switch env names + defaults (T-7 / D-AR-6)

| Env var | Default | OFF disables |
|---|---|---|
| `ENSEMBLE_ROOM_WORKING_TAGS_ENABLED` | ON (absent = ON) | the working-tags surface: `room_set_working_tags` (`feature-disabled`, nothing written), `tag:` tokens in `room_post` (`feature-disabled` refusal), `room_read` `tag` param (`feature-disabled`), roster `working_tags` key omitted. Plain name/UUID addressing untouched |
| `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` | ON (absent = ON) | the implicit Ari Room auto-join: spawn behaves byte-identically to pre-lane. Explicit `join_room` NEVER gated by this switch |

Parse semantics (both): **ONE shared resolver** `_env_flag(name, default=True)` with thin callers `resolve_working_tags_enabled()` / `resolve_auto_join_enabled()`: `os.environ.get(VAR)`; absent → ON; present and `strip().lower()` ∈ `{"0","false","no","off","disabled"}` → OFF; anything else → ON (`instance_ops.py:247-256` semantics, byte-for-byte; do NOT copy `ari_managing_empyrea.py` — inverse default). Read per call, never cached. ENV-only — no managed key (D-AR-6).

---

## 5. Phase breakdown

| Phase | Name | Objective | Owner file | Id namespace (minted there) | D-AR deps |
|---|---|---|---|---|---|
| 1 | Prompt + docs | Make the agent-facing surface match the frozen contract: `agents/ari/tools_note.md` room family + Which-Tool-When (new verb; one set per instance, visible in every room you belong to) + spawn/auto-join paragraph (every **Ari** instance, whichever surface; short-id member names; short-id-or-full-id addressing) + guardrail sentence naming both env vars; sealed-artifact re-pins (workflow.md/rule.md rows, same commit) + manifest regen (217 rows) | `phase1-plan.md` (sibling worker) | `G1.n` / `T1.n` / `R1.n` (reserved) | D-AR-1, D-AR-2, D-AR-3, D-AR-6 (citation map, decisions.md §Downstream) |
| 2 | Daemon — five lanes | Implement lanes (a) Ari-only auto-join (marker + `get_system_room` + reclaim-every-attempt + short-id member names), (b) `room_set_working_tags` (witness + fail-closed audit), (c) tag addressing (author-excluded expansion), (d) tag channel view (dialect branch), (e) roster tags (liveness + 3-tag/`+N`); the D-AR-7 migration (two nullable columns, live DOWN; `20261203_000000_add_room_tags_and_chatroom_system_kind.sql`); the registration-pin fan-out (`KNOWN_TOOL_NAMES` 271→272, module-level Input hoist, DYNAMIC/KNOWN blocks); 3 NEW + 11 EXTEND test files; the joined-room system-message tag vocabulary (`daemon/services/joined_room_context.py:116-126`, ROOM_GUIDELINES_TEXT) — RE-HOMED from the decisions citation map per AMD-AR-1 | `phase2-plan.md` (sibling worker) | `G2.n` / `T2.n` / `R2.n` (reserved) | D-AR-1..8 (all; lanes keyed per D-AR-8 §2.8) |
| 3 | Release cut (stage only) | Re-derive the free version slot (tags + staged dirs); advance the integration tip; post-tip bump commit; annotated tag AT THE BUMP; push explicit refspecs; stage DETACHED at the tag; verify L1/L2 freshness guards, 4-way sha identity, floor pair, journal-quiet; `ENSEMBLE_ROLLBACK_SAFE=1` disclosure. **No live promote, no nonce** | `phase3-plan.md` (this set) | `G3.1`–`G3.7`, `T3.1`–`T3.7`, `R3.1`–`R3.8` | D-AR-7 (migration in the tagged tree), D-AR-4 (citation map: "stage recipe carries the migration file") |

**Ordering:** Phase 1 and Phase 2 run in **parallel** (see §6); both merge into the integration tip (`origin/latest`); Phase 3 runs **last**, after both merges land and the tip is green.

---

## 6. Dependency & coupling map

### 6.1 Which phase work depends on which D-AR ids

| Phase | Work area | D-AR deps | Coupling kind |
|---|---|---|---|
| 1 | tools_note room family + Which-Tool-When | D-AR-2 | loose — consumes the frozen contract (T-1/T-2) |
| 1 | tools_note spawn/auto-join paragraph | D-AR-1 | loose — consumes T-1 row for `spawn_instance` |
| 2 lane (c) | joined-room system-message tag vocabulary (`joined_room_context.py:116-126`) | D-AR-3 | tight — daemon source edit + its pin tests (RE-HOMED per AMD-AR-1) |
| 1 | tools_note guardrail sentence naming both env vars | D-AR-6 | loose — names T-7 |
| 1 | sealed-artifact re-pins + manifest regen | — (house hygiene, hard constraint 8) | independent of daemon code |
| 2 lane (a) | Ari-only auto-join + `system_kind` marker + reclaim-every-attempt + short-id naming | D-AR-1, D-AR-6 | tight with the migration (`chatrooms.system_kind`) and lane (b) via roster `working_tags` (D-AR-5) |
| 2 lane (b) | `room_set_working_tags` + audit txn (witness + fail-closed) | D-AR-2, D-AR-6 | tight with lane (c)/(e) via the tag vocabulary |
| 2 lane (c) | tag addressing (post-time expansion, author-excluded) | D-AR-3, D-AR-5 (roster carries tags), D-AR-4 (persist tokens) | tight with lane (d) via the `tags` column |
| 2 lane (d) | tag channel view (dialect-branched SQL) | D-AR-4, D-AR-7 (migration) | tight with lane (c) |
| 2 lane (e) | roster tags (liveness + 3-tag/`+N` render) | D-AR-5, D-AR-2 (metadata read) | loose |
| 2 migration | TWO nullable columns (`room_messages.tags`, `chatrooms.system_kind`) | D-AR-7, D-AR-4, D-AR-1 | **hard ordering — see §6.2** |
| 3 | slot census / bump / tag / stage | D-AR-7, D-AR-4 | depends on Phase 1 + Phase 2 merged first |

### 6.2 Migration-before-code ordering (D-AR-7)

The D-AR-7 migration **must land before** the code that reads its columns: lane-(d)'s `list_messages` filter needs `room_messages.tags` in the executed-schema pin (`PINNED_COLUMNS["room_messages"]`, exact-ordered `==` at `test_room_migration_runner_execution.py:294-297`, `tags` AFTER `resolution_warnings`), and lane (a)'s `get_system_room` needs `chatrooms.system_kind` in `PINNED_COLUMNS["chatrooms"]` (base 10 → 11 columns). ONE version string, ONE file: `20261203_000000_add_room_tags_and_chatroom_system_kind.sql` — **UP adds two columns; DOWN drops the same two, SQLite-gated by `PRECONDITION: sqlite>=3.35.0`**. Recipe: `.sql` UP/DOWN → PG mirrors for BOTH (`tags JSONB`, `system_kind TEXT` in `_ensure_postgres_columns`, `manager.py:9399+`, room ALTERs :9528-9565) → two nullable model fields (`RoomMessage.tags`, `ChatRoom.system_kind`) → runner-execution pins (PINNED_COLUMNS appends for BOTH tables, fixture apply chain :287-289 LAST, ordered version lists :228/:233) → the §10.4 replacement rollback assertion (both columns land; the LIVE DOWN drops exactly them; prior columns survive). **NOT touched** (corrected anchor C-6): `test_room_models_and_migration.py:170-185` (base-file pin) and `:140` (three-create-tables count stays 3). Schema counts (unit = columns) move: `chatrooms` 10→11, `room_messages` 14→15 (AMD-AR-13).

### 6.3 Prompt ↔ daemon parallelism via the frozen contract

Phase 1 (prompt/docs) and Phase 2 (daemon) proceed **in parallel** because the TOOL-SURFACE CONTRACT (T-1..T-7) is frozen in `decisions.md` before either starts. Phase 1 writes `tools_note.md` from the contract; Phase 2 implements the contract. Neither waits on the other's code. A divergence between a phase file and the contract is a **defect**, not a negotiation — the fix is to supersede the contract section in `decisions.md` first. Re-home note: `ROOM_GUIDELINES_TEXT` is daemon source; per AMD-AR-1 (decisions.md Amendments) it lands in Phase 2 lane (c), and Phase 1 carries the tag grammar only in tools_note.md.

### 6.4 Phase 3 preconditions

Phase 3 depends on (i) Phase 1 and Phase 2 **merged into the integration tip** (`origin/latest`) first (release-01 step 1); (ii) Phase 2's migration present in the tagged tree; (iii) Phase 1's seal re-pins committed (a drifted sealed artifact at stage is advisory per `stage.sh:1293-1319` but is a plan-set red). Phase 3 never re-runs Phase 1/2 work.

---

## 7. Risks (R-AR-1..22 — deduped across phases; phase-local risks live in each phase file)

| # | Risk | Impact | Likelihood | Mitigation | Detail owner |
|---|---|---|---|---|---|
| R-AR-1 | Registration-/pin surprises: `KNOWN_TOOL_NAMES` 271→272 (`test_pok_gate_tool_unit.py:1008`) reds in a room-unrelated file; DYNAMIC/KNOWN blocks must move bidirectionally; the new Input class must be module-level hoisted (`test_module_level_inputs_c.py:44-60`); `TOOL_COUNTS` 5→6; pack `EXPECTED_NODES`; the broadcast pin (`test_spawn_room_join_broadcast.py:266-289`) | High | High (certain if missed) | D-AR-8/§6.5 enumerates the fan-out up front; Phase 2 gate asserts all pins | phase2 |
| R-AR-2 | Base-red masking: 4 stale seal rows + Sonic A9 45-path fence + guidelines README gap + canary duty-block red are red AT BASE; a single-side run cannot distinguish base-red from lane-red | High | High | Dual-side (BASE + HEAD) junitxml verdicts (D-AR-8); §9 baseline quoted verbatim | every phase gate |
| R-AR-3 | Body↔ledger predicate drift (known house failure): a phase asserts FIXED while its body still gates the old predicate | High | Medium | G0.1 census + character-for-character quotes from `decisions.md`; tester diffs body vs ledger | G0.1 + every phase |
| R-AR-4 | Prompt-artifact seal drift: workflow.md/rule.md seal rows must move in the SAME commit as the phase-1 edit, else the e2e tripwire + grant-pin zero-stale red | High | Medium | Hard constraint 6 + hard constraint 8; manifest regen to exactly 217 rows | phase1 |
| R-AR-5 | Auto-join residual extension + lifetime-cap cliff: every auto-joining spawn exercises the inherited check-then-act cap race (extends A-P2-10), and the 16-member `chatroom_members` cap is a LIFETIME cap (no LEFT producer before this lane) | Medium | Medium | Ari-only scope (D-AR-1); reclaim on EVERY attempt (terminal/missing members only, never live/owner; `leave_room` gets its first production caller); pinned concurrency + reclaim-matrix tests; residual stated, not silently fixed | phase2 lane (a) |
| R-AR-6 | Roster N+1 regression: a per-member second query inside the roster loop | Medium | Medium | ONE batched fetch (D-AR-5); engine statement-count listener in lane (e) | phase2 lane (e) |
| R-AR-7 | Release slot race / tag clobber: slot taken by another lane between census and cut; `git fetch --tags` clobber | High | Medium | G3.1 re-derive slots immediately pre-cut; G3.3 explicit refspecs only; release-03 holes-burned rule | phase3 |
| R-AR-8 | Migration re-cut temptation + inert DOWN: widening the base migration breaks every DB that already ran it; a commented/inert DOWN under `rollback_safe=1` is a false disclosure (the ledger row clears while the column persists) | High | Low (rejected by decision) | D-AR-7 single new file; LIVE DOWN on both columns under `PRECONDITION: sqlite>=3.35.0`; runner-execution lockstep pins; Phase 2 gate | phase2 + phase3 |
| R-AR-9 | Tag placement confusion: tagging the merge (M) instead of the bump (B) fails release-01 and stage L1 | High | Low | G3.2 commit-graph gate (`B^ == M`, tag == B) | phase3 |
| R-AR-10 | False-denial orphan: a post-commit raise replaces the spawn result while the child exists and never gets its first turn (`instance.py:3720/4011/4020/4027/4065`; commit :3848/:3857; dispatch :3928) | High | Medium | ARC-4/§10(f) two `except Exception` blocks; line-order + raise-injection tests assert `Successfully spawned instance` and that `_auto_dispatch_first_turn` ran | phase2 lane (a) |
| R-AR-11 | Room wedge: re-entering a non-reentrant `asyncio.Lock` hangs the spawn AND every post/join to that room for the daemon's life (`service.py:155-181`; `join_room` re-acquires :332-333) | High | Low | Call `join_room_in_session` under the manually held lock; test asserts no `join_room` call on that path — the T2.20 N1 join-primitive spy (`tests/unit/tools/test_instance_auto_join.py`) | phase2 lane (a) |
| R-AR-12 | PG read filter never matches (or errors): `JSONBType.contains` renders LIKE; the cast form cannot compile on SQLite (`snapshot/repository.py:726-745` Blocker-1) | High | Medium | Mandatory dialect branch before statement build (T-4/D-AR-4); `TestTagFilterPGDriftPin` asserts `@>` present, `LIKE` absent; `json_type='array'` case | phase2 lane (d) |
| R-AR-13 | User-room hijack: adoption of a pre-existing user room named `ari-room` (`create_room` single caller `room.py:564`; router GET-only) | High | Low | Durable `system_kind='ari_room'` marker + owner conjunct; a foreign-same-name room is invisible → materialize beside; conflict-matrix tests | phase2 lane (a) |
| R-AR-14 | Materialization split-brain: duplicate rooms, split population, 8-slot burn, block overflow (no `UNIQUE(tree_root_id, name)`; `create_room` check-then-act :548-562) | Medium | Medium | Tree-scoped materialization lock (ARC-4 §1b); race-convergence test (two first-spawns → same `room_id`) | phase2 lane (a) |
| R-AR-15 | Audit says committed, nothing written: `set_metadata` → None without raising; `write_audit_and_act` flushes before act (`instance_ops/repository.py:145-151`) | Medium | Low | `_require_written` fail-closed act (T-2/D-AR-2); test: absent instance row ⇒ no audit row | phase2 lane (b) |
| R-AR-16 | Roster crowding (B-1 class): worst case 5,054 chars vs 600; realistic 646; today 814 | Medium | Medium | Render caps at 3 tags + `+N` with member-boundary truncation (D-AR-5/ARC-12); 600-char budget test | phase2 lane (e) |
| R-AR-17 | LLM call per spawn: tier-2 naming (≤3 s) on the spawn path (`room_naming.py:71`) | Medium | Low | ARC-5: short-id member names computed WITHOUT an LLM (shortest unique hex prefix ≥8, +4 up to 16, suffix backstop); tier-1 naming spy never-called test | phase2 lane (a) |
| R-AR-18 | Unread accumulation + nudge churn for channel-only readers (a tag read never advances the cursor; `room_nudge.py:340-366`) | Medium | Medium | Guideline/tools_note rule: one unfiltered read acknowledges (stated in D-AR-4/T-4/R-11) | phase1 + phase2 lane (d) |
| R-AR-19 | Silent per-tree degradation: an operator sees successful spawns and no aggregate (one result line + one per-instance stamp only) | Medium | Medium | One INFO/WARNING log line with a stable token: `ari-room auto-join outcome=joined\|skipped reason=<class> room=<id> tree=<id> instance=<id>` | phase2 lane (a) |
| R-AR-20 | Close is not an opt-out: `get_system_room` filters `state='active'`, so a closed room re-materializes on the next spawn | Medium | Low | ARC-8 corrected close/GC statements + operator guideline; the kill-switch is the opt-out, close is documented as not-an-opt-out | phase2 + docs |
| R-AR-21 | HTTP asymmetry: `routers/rooms.py:529` projects an explicit field set, so `tags` never reaches the wire | Low | Low | Deliberate (tool-only channel view); noted so it is not "discovered" later | phase2 lane (d) |
| R-AR-22 | Fleet prompt tax if the Ari-only gate is not applied: 546-char guidelines + ≤600 roster per turn per member | Medium | Low | ARC-1/D-AR-1 Ari-only scope (`agent_id ∈ {"ari"}`) | phase2 lane (a) |

---

## 8. Success criteria

| # | Criterion | How to measure | Threshold |
|---|---|---|---|
| 1 | Plan set complete and id-unique | G0.1 census commands (§10) over `.agents/shared/planning/ari-room/` | 1 overview + 3 phase files present; zero duplicate defining ids; zero unresolved cross-file refs; zero fused table rows |
| 2 | Contract fidelity | Byte-compare the quoted decision/token strings in phase files against `decisions.md` (G0.1 spot-check) | 8/8 D-AR decision strings and 6/6 new token strings match character-for-character |
| 3 | Phase 1 prompt hygiene | e2e seal tripwire + grant-pin zero-stale + duty-prompts 217-row pin | Green; manifest exactly 217 rows; zero new forbidden-token hits |
| 4 | Phase 2 per-lane green | Dual-side junitxml verdicts per lane (a)-(e) + migration lockstep | All lanes PASS both sides; `KNOWN_TOOL_NAMES == 272`; `PINNED_COLUMNS` includes `tags` (`room_messages`) AND `system_kind` (`chatrooms`) |
| 5 | Phase 3 staged release | Freshness guards + 4-way sha identity + floor pair + journal quiet | L1+L2 green without override; `manifest == dist == sidecar == release dir` sha256; floor pair unchanged; `pending_op == null` |
| 6 | No live promote ever | `releases/state.json` inspection across the lane's lifetime | `pending_op` stays `null`; `current` unchanged from its pre-cut capture (`$C0`); no promote history row minted by this lane |

---

## 9. Base-red baseline (state VERBATIM; the tester must distinguish base-red from lane-red)

The following are **red at base** and are **NOT** to be chased or re-pinned by this lane:

1. **4 non-ari seal rows already stale at base** — `daemon/sources/registry.py`, `daemon/sources/adapters/discord/adapter.py`, `daemon/constants.py`, `agents/leader/rule.md` — do NOT re-pin them.
2. **Sonic A9 changed-agents fence already red at base** (45 residual paths vs `3f45cd6dd`).
3. **`docs/guidelines/README.md` misses `guideline-wedge-notice-kill-switch.md`** (pre-existing, out of scope, note only).
4. **The canary duty-block red is documented in-code** (`test_anomaly_report_duty_prompts.py:100-102`).

Do NOT chase these. A lane-red is a red that appears on the HEAD side but not the BASE side of the dual-side verdict.

---

## 10. Plan-set integrity gate — `G0.1 — plan-set id census + fusion check` (program-wide)

**Scope:** the whole `.agents/shared/planning/ari-room/` set (this overview + `phase1-plan.md` + `phase2-plan.md` + `phase3-plan.md` + `decisions.md` + the 3 research files). Owner: the tester at the plan-set review gate; re-run after any file lands or changes.

**Four checks, each with its unit stated:**

1. **Defining-id uniqueness** (unit = defining id). An id's DEFINING site is the table row or heading that mints it. Namespaces: `G<phase>.<n>` (gates; `G0.1` is this program gate), `T<phase>.<n>` (tasks), `R<phase>.<n>` (phase risks), `R-AR-<n>` (program risks — minted ONLY in this overview §7), `D-AR-<n>` (decisions). A D-AR row is a DEFINITION iff it is (a) a §1 decision-table row in `decisions.md`, or (b) one of the sanctioned 8 mirror rows in this overview's §3. A phase-plan row whose first cell is a D-AR id is a KEYED CITATION — allowed and exempt from the definition check — PROVIDED another cell of that row carries a task/gate reference (`T<phase>.<n>`, `G<phase>.<n>`, "implements", or "cites") and the row does NOT restate the decision text. Phase plans cite D-AR ids through task/gate-keyed rows (e.g. `phase2-plan.md` §9, `phase1-plan.md`'s downstream table); a phase-plan table keyed directly by a D-AR id is exempt only when another cell carries a task/gate reference, and no phase plan restates the decision text. No G/T/R id may be defined in two files; citations are not definitions.
2. **Cross-file reference resolution** (unit = reference). Every `D-AR-<n>` cited anywhere resolves to a defining row in `decisions.md`; every `G/T/R<phase>.<n>` cross-reference resolves to a defining row in its phase file; every `R3.x`/`R1.x`/`R2.x` "parent" column value resolves to a defined `R-AR-<n>` (or is `—`).
3. **Fusion check** (unit = table row). Every table row carries ONE fact: each row's pipe-delimited cell count equals its header's cell count (no fused name+count cell, no merged columns).
4. **Counts-with-units** (unit = stated per count). Every count in prose/tables names its unit (names enumerated N vs rows in table M vs occurrences O vs columns/files/tokens).

**Evidence commands the tester runs (from the planning dir):**

```bash
cd /home/nea/ensemble-src-wt-ari-room-working-tags/.agents/shared/planning/ari-room
# 1a) Occurrence census per id family (unit = occurrences) — state it with the total
grep -rhoE '\b(G[0-3]\.[0-9]+|T[0-3]\.[0-9]+|R[0-3]\.[0-9]+|D-AR-[1-9]|R-AR-[0-9]+)\b' *.md | wc -l
grep -rhoE '\b(G[0-3]\.[0-9]+|T[0-3]\.[0-9]+|R[0-3]\.[0-9]+|D-AR-[1-9]|R-AR-[0-9]+)\b' *.md | sort | uniq -c | sort -k2
# 1b) Defining-id uniqueness (unit = defining id). G/T/R/R-AR ids: exactly ONE defining file each (EMPTY = pass).
#     D-AR ids are EXEMPT from this loop (sanctioned two-file mirror: decisions.md defines, plan-overview §3 restates);
#     their check is: definition-shaped occurrences == {decisions.md, plan-overview.md} and nothing else.
for f in *.md; do awk -F'|' '/^\|/ {id=$2; gsub(/^ +| +$/,"",id); if (id ~ /^(G[0-3]\.[0-9]+|T[0-3]\.[0-9]+|R[0-3]\.[0-9]+|R-AR-[0-9]+)$/) print id"  "FILENAME}' "$f"; done | sort | awk '{print $1}' | uniq -d   # EMPTY = unique
#     D-AR DEFINITION-file set: a definition row is 5-cell shaped (ID|Question|Decision|Evidence|Rejected),
#     i.e. split count >= 6 with leading/trailing empties. Must be exactly decisions.md (§1, 8 rows) +
#     plan-overview.md (§3 mirror, 8 rows) — and nowhere else. 2-cell D-AR-leading rows are keyed citations.
for f in *.md; do awk -F'|' '/^\| *D-AR-[1-9] *\|/ {n=split($0,a,"|"); if (n >= 6) print FILENAME}' "$f"; done | sort | uniq -c   # expect: decisions.md 8, plan-overview.md 8
#     KEYED-CITATION check: every D-AR-leading row in phase*-plan.md must carry a task/gate reference in another
#     cell (T<phase>.<n> / G<phase>.<n> / "implements" / "cites") AND must not be definition-shaped (a 5-cell row).
for f in phase*-plan.md; do awk -F'|' '/^\| *D-AR-[1-9] *\|/ {n=split($0,a,"|"); if (n >= 6) print FILENAME": D-AR DEFINITION-SHAPED ROW IN PHASE PLAN -> "substr($0,1,90); if ($0 !~ /(T[0-3]\.[0-9]+|G[0-3]\.[0-9]+|[Ii]mplements|[Cc]ites)/) print FILENAME": KEYED-CITATION LACKING TASK/GATE REF -> "substr($0,1,90)}' "$f"; done   # EMPTY = all keyed citations carry a ref
# 2) Cross-file reference resolution: every D-AR id cited exists in decisions.md; every R-AR id cited exists in the overview
#    \b is REQUIRED on both D-AR patterns: without it, 'D-AR-[1-9]+' phantom-matches the AMD-AR-12/AMD-AR-13 tails (B1).
grep -rhoE '\bD-AR-[1-9]+\b' plan-overview.md phase*-plan.md 2>/dev/null | sort -u > /tmp/dar_cited.txt
grep -rhoE '\bD-AR-[1-9]+\b' decisions.md | sort -u > /tmp/dar_def.txt
comm -13 /tmp/dar_def.txt /tmp/dar_cited.txt   # EMPTY = all resolve
grep -rhoE '\bR-AR-[0-9]+\b' phase*-plan.md 2>/dev/null | sort -u > /tmp/rar_cited.txt
grep -rhoE '\bR-AR-[0-9]+\b' plan-overview.md | sort -u > /tmp/rar_def.txt
comm -13 /tmp/rar_def.txt /tmp/rar_cited.txt   # EMPTY = all resolve
# N-b resolution check: every G<T phase>.<n>/T<phase>.<n>/R<phase>.<n> reference must resolve to a
# defining row in its own phase file (not merely be cited). G0.1 (overview-defined) is excluded.
for ph in 1 2 3; do
  for id in $(grep -rhoE "G$ph\.[0-9]+|T$ph\.[0-9]+|R$ph\.[0-9]+" *.md | sort -u); do
    # defining site = table row whose first cell is the id  OR  a heading naming it (phase3 tasks are headings)
    if ! grep -qE "^(\| *$id([[:space:]]*\||-)|#+ *$id\b|\*\*$id\b)" "phase$ph-plan.md"; then
      echo "UNRESOLVED: $id (no defining site in phase$ph-plan.md)"
    fi
  done
done   # EMPTY = all G/T/R refs resolve to their phase file
# 3) Fusion check (unit = row): strip markdown-escaped pipes (\|) BEFORE counting, then every contiguous
#    table block must keep one cell count — a differing count inside a block is a fused cell.
for f in plan-overview.md phase3-plan.md phase1-plan.md phase2-plan.md; do
  [ -f "$f" ] || continue
  awk -F'|' '/^\|/ {l=$0; gsub(/\\\|/, "~", l); n=split(l, _, "|"); if (prev && n != prev) print FILENAME" line "NR" cells="n" prev="prev" FUSION SUSPECT: "substr($0,1,60); prev=n; next} {prev=0}' "$f"
done   # EMPTY = no fused rows
# 4) Counts-with-units spot-check: list every numeric claim missing a unit noun (manual review aid)
grep -nE '\b[0-9]+\b' plan-overview.md phase3-plan.md | grep -viE 'unit|occurrence|row|name|file|column|token|site|path|sha|line|node|byte|char|entry|minute|second|hour|day|hex|character|tag|gate|task|risk|decision|test|migration|version|slot|branch|commit|message' | head -40
```

**Write-time census (for the tester's baseline):** this overview mints **1 gate id** (`G0.1`; unit = gate id) and **22 program risk ids** (`R-AR-1`..`R-AR-22`; unit = risk id). `phase3-plan.md` mints **7 gate ids** (`G3.1`..`G3.7`), **7 task ids** (`T3.1`..`T3.7`), **8 risk ids** (`R3.1`..`R3.8`). `decisions.md` mints **8 decision ids** (`D-AR-1`..`D-AR-8`). `phase1-plan.md` mints `T1.1`–`T1.6`, `G1.1`–`G1.5`, `R1.1`–`R1.8`. `phase2-plan.md` (sibling-owned, amended under the same pass) mints `T2.1`–`T2.28`, `G2.1`–`G2.9`, `R2.1`–`R2.13`; its §4 is now prose-by-citation ("implements decisions.md D-AR-1..D-AR-8 by citation and re-decides nothing") — zero D-AR-leading rows anywhere in the phase files. **AMD-AR-16 (UNCONDITIONAL Ari auto-join) applied to this overview's D-AR-1 mirror cell + T-1 `spawn_instance` row; the decisions.md D-AR-1 row landed the same amendment — the 8-cell mirror diff is 8/8 identical.** G0.1 is the gate that proves the union is collision-free.

---

## 11. Research insights

- **`research-findings-room-core.md`** — the room change-surface: 33 verified anchors + 5 caller-fact-base corrections; lanes (a)-(e) touch-point maps. Key: the working-rules text lives in `joined_room_context.py:116-126` (NOT `room.py`); the tagged persist is `room.py:739-740`; exactly 5 `return "digest_only"` sites.
- **`research-findings-prompt-docs.md`** — the seal/pin ceremony: 35-row `SEALED_SHA_BASELINES` (`test_chart_image_delivery_e2e.py:1425`), ari workflow/rule seal rows (:1454/:1506), manifest = exactly 217 rows, `SEAL_REPINNED_BASE_VALUES` (:152-153), duty-block byte-pin (:362-462), stage drift leg non-blocking (`stage.sh:1293-1319`).
- **`research-findings-daemon-plumbing.md`** — daemon plumbing + test strategy: `MANAGED_KEYS == 26` (not 18; `test_settings_resolution.py:710-711`), the env-only kill-switch precedent, registration touch-points (~9 pin files), the per-lane test matrix and the staged-verification harness contract.
- **Corrected anchors C-1..C-6** (decisions.md §0) are the fact base this plan builds on; every phase file must use the corrected anchors, not the caller's original claim.

---

## 12. Residuals (stated, accepted — not fixed by this lane)

- **Auto-join window (D-AR-1):** (i) a bounded no-membership window between spawn commit and join completion (posts backfill-visible once joined; digest is last-N); (ii) the inherited check-then-act cap race exercised by auto-joining spawns (extends A-P2-10); (iii) a failed auto-join leaves only a best-effort skip-reason (the membership ROW is truth); (iv) materialization is not atomic with the spawn (a crash between leaves an owned empty room; GC reclaims). **Auto-join is Ari-only** (`agent_id == "ari"`): non-Ari spawns do zero room work; the fleet prompt tax is confined to Ari instances.
- **Reclaim (L-3):** runs on every auto-join attempt that meets the cap (trigger per §10.2 — cap error + Ari + switch ON), outside the spawn txn, under the per-room lock, one `leave_room` per selected dead member (own session/commit); extends A-P2-10; `leave_room` gets its first production caller and each reclaimed member emits one `room_leave` event.
- **Short-id identity (L-5):** member_name = shortest unique hex prefix ≥8, +4 up to 16, suffix backstop — NO LLM on the spawn path (R-AR-17 mitigation).
- **Roster liveness (L-6):** a tag dies with its last live carrier — terminal/missing instance rows show `[]`/omitted; tag reads still return history (T-4).
- **GC uniform + close-not-opt-out:** the Ari Room gets NO GC exemption (state/age/liveness keys unchanged); `get_system_room` filters `state='active'`, so closing the room is NOT an opt-out — the next Ari spawn re-materializes a NEW room row with an empty log; the kill-switch is the opt-out.
- **Two-column LIVE DOWN** under `PRECONDITION: sqlite>=3.35.0`: the UP adds `room_messages.tags` + `chatrooms.system_kind`; the DOWN drops the same two and is inert only on a runtime older than the stated precondition (the runner gates on it). `rollback_safe=1` is honest where the precondition holds.
- **`bump_version.py` residual:** `uv sync` runs AFTER the file edits (`scripts/bump_version.py:117`) — a post-edit death leaves a partial state; phase 3 verifies the complete 5-file commit + clean tree before tagging.
- **No runtime kill-switch toggle:** env is fixed at exec; a restart flip is acceptable for v1 (D-AR-6 counter-case recorded).
- **GNU debt** (`retention_evict` no-op, `_js_count_rollback` BSD-only) is out of scope and unchanged by this lane.

---

## 13. Open questions

- **Version slot beyond the snapshot:** `v0.32.13` is CONSUMED at plan time (tagged AND staged — live snapshot: `origin/latest` = `07c766789`, "! New version 0.32.13"; floor pair `102d3484` on both sides; prior 06:15Z snapshot `ce13f29bb`/`66a4a8b37` is SUPERSEDED). The next free slot is re-derived in T3.1 (which is the sole slot authority) and **never trusted from this plan**; other lanes are active, so the derivation runs immediately pre-cut (G3.1) and holes (`v0.31.14`, `v0.31.57`) stay burned (release-03); never re-cut.
- **Bump commit message form:** `bump_version.py` emits `! New version <ver>` (`scripts/bump_version.py` ~:150) — per N10 that script's message IS the form of record and no amend is performed; release-01 does not mandate a message form. No blocker.
- **Floor-pair values:** read LIVE at cut time (T3.1/T3.7) and asserted EQUAL (G3.6) — the snapshot values (`5fc86bebb` → `66a4a8b37`) are evidence of movement, not constants.
