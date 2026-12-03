# Phase 2 Plan — DAEMON CAPABILITY (deliverable C): Ari Room + Working Tags

Worktree: `/home/nea/ensemble-src-wt-ari-room-working-tags`
Branch: `feature/ari-room-working-tags`
Base: `origin/latest` = `855d94cf75c7e21b8a8fac23e66e4d27f03ba09d`
Date: 2026-12-03
Author: phase2 planner worker
Status: Draft for review — AMENDED (AMD-AR-4..13 / L-1..L-7 / architecture §10 folded)
Authority: implements `.agents/shared/planning/ari-room/decisions.md` (FROZEN v1 + Amendments, AMD-AR-1..13) by citation — this plan re-decides NOTHING. The amended `architecture-recommendation.md` §10 is paste-ready and its ratified clauses (L-1..L-7) outrank §4-§6; where L-3 extends §10.2 and L-5 replaces ARC-5/ARC-16, this plan cites the ratified reading. Every `file:line` below was re-verified in THIS worktree before use. Predicate and behaviour strings are quoted character-for-character. Counts carry their unit.
Discipline: read-only except this file; no source edits; no test runs; no builds.

---

## 0. RE-HOMED EDIT + SCHEMA AMENDMENT NOTES (explicit, per commission)

1. **Re-homed edit (AMD-AR-1).** The joined-room system-message tag vocabulary — `ROOM_GUIDELINES_TEXT` at `daemon/services/joined_room_context.py:116-127` — is RE-HOMED to **Phase 2 lane (c)** (task T2.17). The decisions citation map routed this edit to phase1; the phase grouping rules make it daemon source. Phase1 workers must NOT edit `joined_room_context.py`.
2. **Migration rename + second column (L-1 / corrected anchor C-7 / AMD-AR-10).** The migration is NOT the single-column file `20261203_000000_add_room_message_tags.sql` any more. It is **`20261203_000000_add_room_tags_and_chatroom_system_kind.sql`** — ONE file/version carrying **TWO nullable columns**: `room_messages.tags` (D-AR-4) and `chatrooms.system_kind TEXT` (the durable system-room marker, D-AR-1). Any downstream reference to the old single-column filename is a defect. The marker is required to make the Ari Room unhijackable (a pre-existing user room can never be adopted); the DOWN is LIVE for both columns under `-- PRECONDITION: sqlite>=3.35.0` (an inert DOWN under `rollback_safe=1` would be a false disclosure).
   **Both properties stated:** this lane's migration is clean — 0 `DROP TABLE`, 2 live `DROP COLUMN`, two nullable ADD COLUMNs, PRECONDITION-gated; the repo-wide destructive-DDL grep is a FULL-HISTORY count (119/144 pre-existing) and is NOT the delta gate for this lane.
3. **Amended scope facts this plan carries:** auto-join is **Ari-only** (`agent_id == "ari"`) through ONE helper at FIVE hook insertions (the spawn-site table in T2.3 — second amendment B5); the 16-member cap is a LIFETIME cap so **reclaim runs on EVERY auto-join attempt** (L-3 extends §10.2); `member_name` is the **short id** (no LLM naming, L-5); author is **excluded from tag expansion** in both lanes (L-4/§10.8); roster tags are **liveness-gated** and render at **3 tags + `+N`** (L-6/ARC-12); the read filter is **dialect-branched** (ARC-11); the audit act **fails closed on a no-op** (ARC-10).

---

## 1. Objective

Deliver the complete daemon capability for the Ari Room + working-tags feature — all
five lanes of the frozen contract, amended in place by L-1..L-7:

- **(a)** a tree-scoped predefined "Ari Room" (`ari-room`), identified by the durable
  `chatrooms.system_kind='ari_room'` marker (never adoptable), lazily materialized per
  tree root, **auto-joined best-effort by every Ari instance** through ONE helper at five
  hook insertions covering every Ari-creating surface (the T2.3 spawn-site table) —
  reclaiming dead members on every attempt, naming by short id, never aborting a spawn;
- **(b)** a `room_set_working_tags` verb storing `working_tags` in `instance_metadata`
  (zero migration; one instance-global set; `room_id` = authorization witness), audit-coupled
  in one transaction that fails closed on a no-op write;
- **(c)** `tag:<t>` addressing inside the existing `tagged`/`addressed_to` lists of
  `room_post`, expanding to every OTHER current carrier (author excluded), persisted as
  BOTH resolved member names (delivery truth) and bare tag tokens (intent/channel truth);
- **(d)** a `room_messages.tags` column + `room_read(tag=)` channel view with a MANDATORY
  dialect branch, the frozen guard order, and the `if messages and tag is None` cursor gate;
- **(e)** roster tag carriage through ONE batched liveness join, with the `name[t1,t2,t3]` /
  `+N` member-boundary-capped joined-room render;

plus the two env kill-switches through ONE shared resolver (D-AR-6), ONE migration with TWO
columns and LIVE DOWNs (D-AR-7), the full registration-pin fan-out, and the per-lane test
matrix with the §6.5 cases (D-AR-8). **No live promote** — release mechanics are stage-only
and belong to phase3.

---

## 2. Scope

### 2.1 In scope (one row per item)

| # | Item | Anchor |
|---|---|---|
| I-1 | Module-level constants in `daemon/services/joined_room_context.py`: `ARI_ROOM_NAME = "ari-room"`, `SYSTEM_ROOM_KIND_ARI = "ari_room"`, `ARI_ROOM_JOIN_AGENT_IDS = frozenset({"ari"})`; ONE shared `_env_flag(name, default=True)` resolver (the house helper is `env_flag_enabled` in `daemon/_env_flag.py` — same semantics; the implementer uses the house helper) + thin `resolve_working_tags_enabled()` / `resolve_auto_join_enabled()`; ONE async helper `maybe_auto_join_tree_room(manager, *, instance_id, agent_id)` with the gate INSIDE it | D-AR-1, D-AR-6 |
| I-2 | Machinery-only repository read `get_system_room(tree_root_id, system_kind, name)` (§10.1 WHERE incl. `system_kind` + `owner_instance_id`), plus a miss-path owner-less marker probe distinguishing foreign-owned-marker (skip) from absent (materialize) | D-AR-1 |
| I-3 | Ari-only best-effort auto-join through the ONE helper at FIVE hook insertions (T2.3 spawn-site table: 4 surfaces + `spawn_councilor`, every direct site classified hooked or whitelisted); §10.6 control flow (two `except Exception` blocks; result always begins `Successfully spawned instance: <id>`; ≤1 auto-join OUTCOME line; two room join lines possible (explicit + auto)); reclaim on EVERY attempt; short-id member_name (no LLM); `notify_spawn_join` broadcast; conflict matrix; tree-scoped materialization lock | D-AR-1, D-AR-6 |
| I-4 | `room_create` refusal token `reserved-room-name` (exact match, checked BEFORE `_is_valid_room_name`, TOOL body only) as defence-in-depth beside the marker | D-AR-1 |
| I-5 | New verb `room_set_working_tags` in `daemon/tools/room.py`, category `room`, module-level `RoomSetWorkingTagsInput`, gate-first, ACTIVE-membership gate before write, typed validation, replace-set; `room_id` is an authorization witness, not a tag scope | D-AR-2, T-2 |
| I-6 | One-transaction write in a new `RoomChatService` method: `set_metadata(..., session=s)` + `write_audit_and_act(action="room_set_working_tags", ...)`, with the act failing closed on a no-op (`_require_written`) | D-AR-2 |
| I-7 | Tag grammar (`^[a-z0-9]+(-[a-z0-9]+)*$`, 1-32 chars, ≤8 after dedupe, sorted) + `expand_tag_tokens(..., author_instance_id)` in `daemon/services/room_delivery.py`; `room_post` partition + wiring; warning `name` carries the FULL token | D-AR-3, T-5 |
| I-8 | ONE migration with TWO nullable columns: `room_messages.tags` + `chatrooms.system_kind TEXT`; live DOWNs under `PRECONDITION sqlite>=3.35.0`; TWO PG mirror lines; TWO model fields; `create_room(..., system_kind=None)` | D-AR-4, D-AR-7 |
| I-9 | `room_read` optional `tag` filter: mandatory dialect branch (PG cast `.contains`; SQLite `json_each` + `json_type='array'`), SQL containment before `limit`, frozen guard order, cursor gate `if messages and tag is None`, PG drift pin | D-AR-4, T-4 |
| I-10 | Roster carriage: `member_payload` optional `working_tags` param; ONE batched instance fetch with liveness (tags only for non-terminal instances; orphan row → `[]`); `_member_dict` key; render `name[t1,t2,t3]` or `[+N]` with member-boundary truncation inside 600 chars | D-AR-5, T-6 |
| I-11 | Two env kill-switches read in-body through ONE shared `_env_flag` resolver: `ENSEMBLE_ROOM_WORKING_TAGS_ENABLED`, `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED`, both default ON | D-AR-6, T-7 |
| I-12 | Registration literals + pin fan-out: `ROOM_TOOLS`, `DYNAMIC_TOOL_NAMES`, `KNOWN_TOOL_NAMES` (+1 → 272), hoist census + fixture, `TOOL_COUNTS` 5→6, count pins | D-AR-2, D-AR-8 |
| I-13 | Test matrix: 3 NEW files + 11 EXTEND files (D-AR-8 §2.8 Files line) + the fan-out census file (`test_module_level_inputs_c.py`) + its fixture + both pack scripts and PACKS.md rows | D-AR-8 |

### 2.2 Out of scope (one row per item)

| # | Item | Ruling |
|---|---|---|
| O-1 | prompt artifacts (`tools_note.md`, `workflow.md`, `rule.md`), their seals and baseline | phase1 owns them (incl. the ARC-16 wording: full instance id or roster name) |
| O-2 | `plan-overview.md` and `phase1-plan.md` / `phase3-plan.md` | other workers own them |
| O-3 | promote ceremony, release dirs, version bump | phase3; this plan is STAGE-ONLY (D-AR-7, hard constraint 7) |
| O-4 | `PRIVILEGED_TOOL_CATEGORIES`, `CATEGORY_MODULES`, `meta.json` grants | UNTOUCHED (room is entry #23, `_tool_registry.py:935`; the verb lives in `room.py`, discovered via the `instance.py:318` import + AST scan; ari already holds `room` at `agents/ari/meta.json:52`) |
| O-5 | `room_close` semantics, GC exemption for the reserved room | UNCHANGED by decision: close stays owner-only and is NOT an opt-out (the next Ari spawn re-materializes); GC stays UNIFORM (no name/kind exemption); a terminated-root room with one live member is active/unclosable/unpurgeable until that member terminates (ARC-8) |
| O-6 | backfill of `tags`/`system_kind`, multi-tag reads, wildcards, HTTP projection of `tags` | NONE / v1 rejection (D-AR-4, T-6); HTTP projection asymmetry is deliberate (R-15) |
| O-7 | managed-settings kill-switch tier, runtime-live toggle | REJECTED (D-AR-6: ari holds `settings` at `agents/ari/meta.json:37` and the ladder resolves DB > env at `settings_service.py:1072-1074`; env-only, restart-flip acceptable for v1) |
| O-8 | frontend surfaces | no FE lane in this commission |
| O-9 | zero-schema system-room identity variants (owner-conjunct only; metadata pointer; colon-namespaced name) | REJECTED (L-1/§10.1: each fails the "cannot be hijacked" bar; the marker column is the ratified mechanism) |

---

## 3. ONE-DEVELOPER-LANE ASSESSMENT

### 3.1 Ruling: ONE lane for deliverable C is feasible — take it (re-confirmed against the enlarged file set)

The ruling prefers one lane; the enlarged set still supports it. The amendment adds two
call-site files (`daemon/routers/mappings.py`, `daemon/sources/adapters/slack/thread_manager.py`)
and one spawn-wrapper call site in `daemon/manager.py` — each is a few lines calling the SAME
helper (`maybe_auto_join_tree_room`), so the new surface adds no shared mutable state and no
new module boundary. The five lanes remain one vertical slice through a small, heavily shared
core.

**Shared-surface census** (unit = lane-incidence over the 10 edited production files; the new
migration file is listed separately):

| File | Lanes touching it | Incidence |
|---|---|---|
| `daemon/tools/room.py` | a (reserved refusal), b (verb), c (post wiring), d (read param), e (`_member_dict`) | 5 of 5 |
| `daemon/repositories/room/repository.py` | a (`get_system_room` + probe), d (bind + filter + payload), e (payload + batched liveness fetch) | 3 of 5 |
| `daemon/services/joined_room_context.py` | a (constants + resolvers + helper + short-id), c (guidelines vocabulary), e (roster render) | 3 of 5 |
| `daemon/repositories/room/service.py` | b (tags write method), d (append/read pass-throughs), e (`include_working_tags` opt-in) | 3 of 5 |
| `daemon/tools/instance.py` | a (helper call before `_auto_dispatch_first_turn`) | 1 of 5 |
| `daemon/manager.py` | a (helper call in `spawn_instance_with_mcp`), d (TWO PG mirror lines — disjoint regions) | 2 of 5 |
| `daemon/repositories/room/models.py` | d (`RoomMessage.tags`), a (`ChatRoom.system_kind`) | 2 of 5 |
| `daemon/services/room_delivery.py` | c (grammar + author-excluded expansion) | 1 of 5 |
| `daemon/routers/mappings.py` | a (helper call after :119) | 1 of 5 |
| `daemon/sources/adapters/slack/thread_manager.py` | a (helper call after :219) | 1 of 5 |

Production-file lane-incidences total **22** (5+3+3+3+1+2+2+1+1+1); the top four files
(`room.py`, `repository.py`, `joined_room_context.py`, `service.py`) carry 14 of 22 (lane (c)
persists in `room.py` only). The
registration-pin fan-out (`KNOWN_TOOL_NAMES` 271→272, hoist census + fixture, packs census)
is still ONE atomic commit set that must land with the verb. The migration lockstep must land
in the same commit window as BOTH model fields, the `append_message` bind and the marker's
`create_room` param. Cross-lane test invariants (c+d: names AND tokens in one row; e+c: roster
carries `working_tags` consumed by post-time expansion; a+e: liveness gates the render while
history stays readable) cannot be green until both sides land. Estimated size: ~600-800
changed/new production LOC + ~1,400-2,000 test LOC; comparable to the room subsystem's
P2/P3/P5/P6 single-lane precedents.

### 3.2 Contingency boundary (recorded for capacity planning; NOT recommended)

If the dispatcher must split despite the above, the ONLY precise boundary that keeps commits
independently green is:

| Sub-lane | Production files (disjoint methods) | Test files |
|---|---|---|
| C1 = lane (a) | `daemon/tools/instance.py` (spawn-tool auto-join block + the `spawn_councilor` hook); `daemon/repositories/room/repository.py` (ONLY `get_system_room` + the marker probe); `daemon/services/joined_room_context.py` (constants + resolvers + helper + short-id — C2 extends the same file); `daemon/tools/room.py` (ONLY the token constant + `room_create` refusal block); `daemon/manager.py` (ONLY the helper call inside `spawn_instance_with_mcp`); `daemon/routers/mappings.py`; `daemon/sources/adapters/slack/thread_manager.py`; `daemon/repositories/room/models.py` (ONLY `ChatRoom.system_kind`) | NEW `test_instance_auto_join.py`; EXTEND `test_room_membership.py` (cap/reclaim), `test_room_repository.py` (`get_system_room`), `test_room_tools.py` (`room_create` refusal), `test_spawn_room_join_broadcast.py` |
| C2 = lanes (b)+(c)+(d)+(e) | everything else: `room.py` (verb + post + read + `_member_dict`), `room_delivery.py`, `room/service.py`, `room/models.py` (`RoomMessage.tags`), `manager.py` (PG mirrors), new `.sql`, `joined_room_context.py` (guidelines + render) | NEW `test_room_working_tags.py`, `test_instance_working_tags_metadata.py`; EXTEND the remaining files + registration fan-out + packs |

C1 carries NO new verb, so it moves zero registration pins (no `KNOWN_TOOL_NAMES` churn).
C1 must land FIRST (C2's guidelines vocabulary renders the reserved name). One lane remains
the recommendation.

---

## 4. Frozen decisions this plan implements by citation

This plan implements decisions.md D-AR-1..D-AR-8 by citation and re-decides nothing. The authority is decisions.md §1 (decision table) + its TOOL-SURFACE CONTRACT T-1..T-7 (both amended by AMD-AR-4..13 and the ratified L-1..L-7); the per-task mapping is §9 below and the per-gate mapping is §6. A divergence between this plan and decisions.md is a defect in this plan, fixed by superseding decisions.md first.

---

## 5. Tasks

Ordering note: T2.1 precedes everything (constants + helper are imported by lanes a/b/c/e);
lane (d) tasks (T2.5-T2.11) precede lane (c) wiring (T2.16) because the persist writes the
`tags` column; **T2.18 precedes T2.16** (T2.16 step 1 passes the `include_working_tags=`
opt-in that only T2.18 adds to `list_members` — second amendment N2); T2.27 lands with
T2.3 (the naming it supplies). Each task names the test/pin it must keep green.

### Lane (a) — Predefined, marked, Ari-only auto-join room

**T2.1 — Constants + ONE resolver + the auto-join helper (ONE home)**
- File: `daemon/services/joined_room_context.py` (new module-level block after
  `ROOM_GUIDELINES_TEXT`, :116-127).
- Edit:
  1. `ARI_ROOM_NAME = "ari-room"` (satisfies `ROOM_NAME_PATTERN` at `room.py:185`);
     `SYSTEM_ROOM_KIND_ARI = "ari_room"`; `ARI_ROOM_JOIN_AGENT_IDS: frozenset[str] =
     frozenset({"ari"})`.
  2. ONE shared resolver `_env_flag(name: str, default: bool = True) -> bool` —
     `raw = os.environ.get(name)`; `raw is None` → `default`; else
     `str(raw).strip().lower() not in {"0","false","no","off","disabled"}` — plus the two
     thin callers `resolve_working_tags_enabled()` /
     `resolve_auto_join_enabled()` over `ENSEMBLE_ROOM_WORKING_TAGS_ENABLED` /
     `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED`. Read per call, never cached. **Do NOT copy the
     inverse-default `ari_managing_empyrea.py:9-31` precedent** (absence ⇒ OFF — a
     copy-paste would silently flip both switches OFF, ARC-13).
  3. `async def maybe_auto_join_tree_room(manager, *, instance_id, agent_id) -> dict | None`
     with the gate INSIDE, in this order: `resolve_auto_join_enabled()` OFF → `None`;
     `agent_id not in ARI_ROOM_JOIN_AGENT_IDS` → `None` (THE Ari-only line, §10.3);
     `getattr(manager, "_room_chat_service", None) is None` → `None`; then the ARC-4
     blocks (T2.3). The helper NEVER raises.
- Home justification (cited): decisions D-AR-1 names this module as the home; the
  guidelines vocabulary (T2.17), the roster render (T2.19) and all helper consumer imports
  live tools-or-services side; the module's import set (verified: `context_block` + stdlib
  + langchain only) keeps `daemon/tools/room.py` and `daemon/tools/instance.py` imports
  acyclic.
- D-AR citation: D-AR-1, D-AR-6 (§10.3, ARC-13).
- Test/pin: exercised by T2.20 (non-Ari zero work, disabled byte-identity) and T2.21
  (`feature-disabled` refusals); no new pin (pure additive imports).

**T2.2 — `get_system_room` (marker-scoped machinery read) + miss-path marker probe**
- File: `daemon/repositories/room/repository.py` (new reads beside `list_members`
  :685-704).
- Edit:
  1. `def get_system_room(self, tree_root_id: str, system_kind: str, name: str) ->
     dict[str, Any] | None` — the §10.1 predicate verbatim:
     `WHERE tree_root_id = :tree AND name = :name AND state = 'active' AND system_kind =
     :kind AND owner_instance_id = :tree_root ORDER BY created_at DESC, room_id ASC LIMIT 1`.
     Returns `room_payload(room)` UNCHANGED in shape — `room_payload` (`:364`) is
     deliberately NOT extended (the marker is a WHERE clause, not a returned field).
  2. A miss-path probe `def find_system_room_any_owner(self, tree_root_id, system_kind,
     name)` — the SAME predicate WITHOUT the owner conjunct, used ONLY when
     `get_system_room` misses, to distinguish a foreign-owned marker (SKIP — never
     materialize a second claimant) from absent (materialize). One extra read on the miss
     path only.
- Scope guard: machinery-only, never exposed to agents (hard constraint 3); does NOT widen
  `_room_readable` (`:379-388`; two callers `:796`/`:1491`); called as
  `asyncio.to_thread`-wrapped through the service facade (never a direct repository call
  from a tool body); conflict-matrix log lines carry IDs only — never a foreign room's
  title or content. `tree_root_id` is indexed
  (`idx_chatrooms_tree_root_id`, `test_room_migration_runner_execution.py:111-115`).
  Case-sensitivity: exact equality; `Ari-Room` stays a legal user room.
- D-AR citation: D-AR-1 (§10.1, hard constraints 1 and 3).
- Test/pin: extend `tests/unit/repositories/test_room_repository.py` — tie-break
  (newest active, `room_id ASC`, closed excluded); owner conjunct (foreign-owner same-name
  row NOT returned); probe distinguishes foreign-owned from absent.

**T2.3 — Ari-only auto-join: 5 hook insertions, §10.6 control flow, reclaim-every-attempt, short-id, broadcast**
- Files: `daemon/tools/instance.py` (hook 1, the spawn tool before `_auto_dispatch_first_turn` :3928);
  `daemon/manager.py` (`spawn_instance_with_mcp` :12230, hook 2 after the sync spawn
  ~:12285 — the funnel, covers its callers); `daemon/routers/mappings.py` (hook 3
  after :119); `daemon/sources/adapters/slack/thread_manager.py` (hook 4 after :219);
  `daemon/tools/instance.py` `spawn_councilor` (hook 5 after :4331 — fail-closed, see the
  table). **Do NOT edit `instance_lifecycle.py`** — its `_broadcast_spawn_room_join` is gated on
  `room_join is not None` (`:2508`) and the first-occurrence pin
  `test_spawn_room_join_broadcast.py:266-289` would red; the broadcast lives in the helper.
- **Authority note (second amendment B5 / AMD-AR-14):** decisions.md D-AR-1 now carries the
  ENUMERATION PREDICATE (every direct `spawn_instance(` site ∈ hooked ∪ whitelisted; no
  fixed call-site count). This plan's T2.3 SPAWN-SITE TABLE is the classification of
  record: 15 sites = 12 HOOKED (5 hook insertions, one funnel) + 3 WHITELISTED.
- **SPAWN-SITE TABLE (complete; unit = call sites; grep-verified at this HEAD; comments and
  docstring mentions excluded):**
  | Site (file:line) | Creator (function) | agent_id source | Classification | Reason |
  |---|---|---|---|---|
  | `daemon/tools/instance.py:3848/:3857` | `spawn_instance` tool (two branches: room-locked / plain) | caller's schema field | **HOOKED** — hook 1 | THE agent-facing spawn surface; renders the join/skip line from the read-back |
  | `daemon/tools/instance.py:4331` | `spawn_councilor` (def :4205) | `registry.resolve_to_id(councilor_agent_id)` — registry-resolved | **HOOKED** — hook 5 (fail-closed) | NOT proven unable to produce `"ari"` (team-gated registry resolution); the helper gate makes the hook free for non-Ari councilors |
  | `daemon/tools/instance.py:4533` | `convene_council` (def :4437) | literal `agent_id="governor"` | **WHITELISTED** | fixed agent id `"governor"` — can never create `"ari"` |
  | `daemon/tools/instance.py:4745` | `convene_council_with_skill` (def :4596) | literal `agent_id="governor"` | **WHITELISTED** | fixed agent id `"governor"` — can never create `"ari"` |
  | `daemon/routers/mappings.py:119` | mappings router | caller-supplied | **HOOKED** — hook 3 | direct surface (not the funnel); the human-facing root can originate here |
  | `daemon/sources/adapters/slack/thread_manager.py:219` | Slack adapter | caller-supplied | **HOOKED** — hook 4 | direct surface (not the funnel); the human-facing root can originate here |
  | `daemon/manager.py:12143` | `manager.spawn_instance` itself | passthrough | **WHITELISTED** | the shared lifecycle delegate (`self._lifecycle_service.spawn_instance`) — not an entry point of its own; hooking it would double-fire every funnel caller; sync shape (the helper is async) |
  | `daemon/manager.py:12285` | inside `spawn_instance_with_mcp` (:12230) | passthrough | **HOOKED** — hook 2 (the funnel) | ONE hook covers ALL funnel callers (rows below); fires after the sync spawn returns |
  | `daemon/routers/instances.py:407` | POST /instances handler | `instance_create.agent_id` — operator-supplied | **HOOKED via funnel** (hook 2) | operator can pass `"ari"`; funnel hook fires |
  | `daemon/sources/mapper.py:488` | source mapper | mapper-resolved | **HOOKED via funnel** (hook 2) | funnel hook fires |
  | `daemon/utils.py:756` | sync-subagent completion helper | `agent_id` parameter | **HOOKED via funnel** (hook 2) | parameter is unbounded — funnel hook fires |
  | `daemon/services/job_feedback_observer.py:4954` | job observer | `started_job.agent_id` — persisted job row (can be `"ari"`) | **HOOKED via funnel** (hook 2) | funnel hook fires |
  | `daemon/services/job_processor.py:1296` | orphan-PROCESSING recovery | `proc_job.agent_id` (can be `"ari"`; reuses the job's UUID) | **HOOKED via funnel** (hook 2) | funnel hook fires |
  | `daemon/services/job_processor.py:1402` | orphan resume | `proc_job.agent_id` (can be `"ari"`) | **HOOKED via funnel** (hook 2) | funnel hook fires |
  | `daemon/services/job_processor.py:1686` | task-path job spawn | `job.agent_id` (can be `"ari"`) | **HOOKED via funnel** (hook 2) | funnel hook fires |
- **R2.13 predicate (restated):** every direct `spawn_instance(` / `spawn_instance_with_mcp(`
  call site in `daemon/` must be ∈ **hooked** (hook 1-5, directly or via funnel) ∪
  **whitelisted** (the three listed rows with proven reasons). The guard test (T2.20)
  re-greps the tree and FAILS on any site absent from the classification.
- Edit — §10.6 control flow verbatim:
  1. **PATH 1 — pre-spawn resolve/materialize**, UNCONDITIONAL for every Ari spawn
     (AMD-AR-16: runs regardless of an explicit `join_room` — the `else` of `if join_room:`
       scoping is REMOVED). The blank-string guard :3814-3821 keeps its malformed refusal
     byte-identical. In its OWN `try/except Exception` (`OperationalError` included):
     `async with await room_svc.get_room_lock(f"ari-materialize:{tree_root}"):` around
     resolve → (`get_system_room` → miss → probe → materialize via `create_room(...,
     system_kind=SYSTEM_ROOM_KIND_ARI)`, owner = tree ROOT from
     `get_tree_root_id` at instance.py:3179-3182); lock released BEFORE the spawn call;
     ANY exception → `room_id_or_none = None`, one warning, spawn proceeds.
  2. **The spawn call is UNCHANGED** — `room_join_spec` stays `None` on the auto path; the
     one-tx contract for the explicit path (`instance_lifecycle.py:5930-5941`) is preserved
     verbatim. The spawn commits at `:3848`/`:3857`.
  **Unconditional (AMD-AR-16):** PATH 1 + PATH 2 run for EVERY Ari spawn regardless of an
  explicit `join_room`. The explicit `join_room` path stays BYTE-IDENTICAL (strict, unchanged)
  and ADDS a second membership in a second room; the spawn result may carry TWO `room join:`
  lines (explicit + auto). No `ari_room_auto_join` skip stamp is written on success; the
  auto-join remains post-commit best-effort — a failure never refuses a committed spawn.

  3. **PATH 2 — post-commit guarded join**, in its OWN `try/except Exception`, AFTER the
     spawn returns and BEFORE `:3928`: `async with await room_svc.get_room_lock(room_id):`
     → reclaim (§10.2, L-3 — EVERY attempt) → `validate_room_join` ONCE →
     `join_room_in_session(session, room_id=..., instance_id=new_instance_id,
     base_name=<short-id>, role=ROLE_CHILD, agent_id=...)` in a fresh `Session` —
     **never `join_room`**
     (non-reentrant `asyncio.Lock`, R-2 wedge) → commit; then `notify_spawn_join`
     (`service.py:360`) in a NESTED `try/except` (ARC-6).
  4. **Failure (any exception, `RoomJoinError` included)**: stamp
     `instance_metadata["ari_room_auto_join"] = {"status": "skipped", "reason":
     "<ExceptionClassName>"}` in a nested `try/except`; ONE WARNING log line `ari-room
     auto-join outcome=joined|skipped reason=<class> room=<id> tree=<id> instance=<id>`
     (R-12); result line `auto-join: skipped (<ExceptionClassName>)` (`foreign-owned-system-room`
     for the marker conflict — a sanctioned fixed token). Nothing is stamped on success
     (the membership ROW is the truth). The result ALWAYS begins `Successfully spawned
     instance: <id>`; at most ONE auto-join OUTCOME line; two `room join:` lines are
     possible (explicit + auto — AMD-AR-16).
  5. **Reclaim (L-3, extends §10.2 — EVERY auto-join attempt, not only on cap error)**:
     under the per-room lock, OUTSIDE the spawn transaction — one LEFT-JOIN read
     (`SELECT m.instance_id FROM chatroom_members m LEFT JOIN instances i ON
     i.instance_id = m.instance_id WHERE m.room_id = :room_id AND m.state = 'active' AND
     m.role <> 'owner' AND (i.instance_id IS NULL OR i.status IN
     ('completed','error','terminated','failed'))`; status set =
     `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS`, `room/models.py:161-166`); one
     `room_service.leave_room` per selected member (each its own session/commit,
     `service.py:387-405`; owner double-excluded by `role <> 'owner'` and the
     `RoomLeaveOwnerError` raise, `membership.py:505-512`); each leave in its own
     `try/except Exception`; the whole reclaim in an outer `try/except Exception` → fall
     through to validate; ONE pass, then skip if the cap still holds. Never selects a live
     member (`idle`/`running`/`waiting`/`paused`/`queued`/`waiting_children` are
     non-terminal by construction, `room/models.py:173-177`), never the owner.
  6. **Naming (L-5)**: `member_name` = the short id supplied by T2.27 as
     `provided=<short-id>` — the cascade short-circuits at tier 1; **NO tier-2/LLM naming**
     (`ROOM_NAME_MODEL_TIMEOUT_S = 3.0`, `room_naming.py:71` never fires); the existing
     collision-suffix registry stays the last-resort backstop.
- **Conflict matrix (fail-closed: never adopt, never mutate a room the machinery did not
  create)** — mirroring decisions §2 D-AR-1/§10.1:
  | Case | Action | Spawn result |
  |---|---|---|
  | Marker row found (active, tree root, name, kind, owner = root) | Join it | join line with the final member name |
  | Same-name row with `system_kind IS NULL` (pre-existing user room) | Invisible — materialize the machinery row BESIDE it | join line (new room); INFO `reason=foreign-same-name-room-ignored` (ids only) |
  | Marker row `state='closed'` | Not selected; materialize a NEW marker row | join line (new row, empty log); INFO `reason=rematerialized` |
  | `system_kind='ari_room'` row owned by a non-root (corrupt/legacy) | SKIP — never materialize, never adopt | `auto-join: skipped (foreign-owned-system-room)`; WARNING |
  | Two active marker rows | Newest wins (`created_at DESC, room_id ASC`) | join line; INFO `reason=duplicate-marker` |
  | No row, materialization fails (8-room cap / DB error / IntegrityError) | Skip (`create_room` is ONE transaction — nothing survives) | `auto-join: skipped (<ExceptionClassName>)` |
  | Materialization races (two first-spawns) | Tree-scoped synthetic lock serializes resolve→create; the loser re-reads and joins the same row | join line, SAME `room_id`; INFO per racer |
- Residuals (stated, accepted): (i) bounded no-membership window between spawn commit and
  join — posts in the window are backfill-visible once joined (digest is last-N,
  `joined_room_context.py:358-373`); (ii) the explicit path's check-then-act cap race
  (A-P2-10) is untouched — the auto path narrows it by validating under the lock but does
  not fix it; (iii) the membership ROW is the truth, the stamp is diagnostic; (iv) a failed
  PRE-commit spawn still leaves the (empty, owned) materialized room; (v) a reclaimed-then-
  revived instance honestly gets `not-a-member` from `room_post`, and `leave_room` gains its
  first production caller (each reclaimed member emits one `room_leave` event,
  `membership.py:517-532`).
- D-AR citation: D-AR-1, D-AR-6 (§10.3, §10.6, §10.2 + L-3, L-5, ARC-6, ARC-7).
- Test/pin: NEW `tests/unit/tools/test_instance_auto_join.py` (T2.20); extend
  `tests/unit/repositories/test_room_membership.py` (reclaim/cap counting); extend
  `tests/unit/services/test_spawn_room_join_broadcast.py` (auto-join case; the :266-289 pin
  untouched).

**T2.4 — `room_create` reserved-name refusal (defence-in-depth)**
- File: `daemon/tools/room.py` (token block :144-169; `room_create` body :522-537).
- Edit: add `TOKEN_RESERVED_ROOM_NAME = "reserved-room-name"`; refuse `name ==
  ARI_ROOM_NAME` (exact string) BEFORE `_is_valid_room_name` (:522), before any DB touch,
  in the `_refusal` shape (:210-214). The marker is the REAL invariant; this refusal is
  defence-in-depth (T-1 amended). The spawn-path materializer is exempt (service call, not
  tool). `room_close` UNCHANGED (owner-only, `repository.py:606-668`); close is NOT an
  opt-out (the next Ari spawn re-materializes).
- D-AR citation: D-AR-1 (ARC-8).
- Test/pin: extend `tests/unit/tools/test_room_tools.py` (reserved-name case before the
  name-shape check; `invalid-room-name` unchanged).

### Lane (d) — Channel view (implemented before lane (c) wiring)

**T2.5 — Migration file (artefact 1 of 3, TWO columns, LIVE DOWN)**
- File (NEW): `daemon/migrations/versions/20261203_000000_add_room_tags_and_chatroom_system_kind.sql`
  (renamed per L-1 / corrected anchor C-7; timestamp prefix globally unique,
  `test_room_models_and_migration.py:111-118`).
- Content — §10.4 text exactly: header comment block (migration name, created date,
  `-- PRECONDITION: sqlite>=3.35.0`, both columns described, dual-driver notes incl.
  "Rollback: both columns are removed live on both drivers, gated by the precondition above; additive-only, no data rewrite."); then:
  `-- UP` → `ALTER TABLE room_messages ADD COLUMN tags JSON;` AND
  `ALTER TABLE chatrooms ADD COLUMN system_kind TEXT;`;
  `-- DOWN` →
  `ALTER TABLE room_messages DROP COLUMN tags;` AND
  `ALTER TABLE chatrooms DROP COLUMN system_kind;` — TWO **live** statements (each
  `;`-terminated; `runner.py:788-795` strips full-line comments then splits on `;`, and the
  P5 precedent `20261116_083000...sql:43-45` is the live-DOWN shape). A commented/inert
  DOWN is FORBIDDEN: it would delete the ledger row while executing nothing (the
  `down_sql` non-empty guard `runner.py:765` passes) and make `rollback_safe=1` a false
  disclosure. PRECONDITION parsed at `runner.py:144-147`, gates the DOWN at `:767-786`.
- D-AR citation: D-AR-7 (§10.4, ARC-14, L-1).
- Test/pin: `tests/unit/repositories/test_room_migration_runner_execution.py` full file
  green after T2.11.

**T2.6 — TWO PG mirror lines (artefact 2 of 3)**
- File: `daemon/manager.py` (`_ensure_postgres_columns` def :9153; statements list opens
  :9399; room ALTER precedents :9528-9565).
- Edit: TWO entries appended after the `resolution_warnings` entry (:9558-9564 region), each
  with a comment naming this lane and the SQLite counterpart:
  `"ALTER TABLE room_messages ADD COLUMN IF NOT EXISTS tags JSONB"` and
  `"ALTER TABLE chatrooms ADD COLUMN IF NOT EXISTS system_kind TEXT"`. `IF NOT EXISTS`
  mandatory (doctrine :9384-9396); JSONB for `tags` because the model column is `JSONBType`
  (the P5 `resolution_warnings JSONB` precedent); `system_kind TEXT` nullable. SQLite never
  reaches this list (gated `is_postgres`, comment :9505-9508).
- D-AR citation: D-AR-7 (L-1).
- Test/pin: `test_room_boot_f1_pin.py:186` verify-only green.

**T2.7 — TWO model fields + `create_room(system_kind=)` (artefact 3 of 3)**
- File: `daemon/repositories/room/models.py` (`RoomMessage` class :369, the
  `resolution_warnings` field precedent :523-526; `ChatRoom` class :193, `__tablename__`
  :196).
- Edit: `RoomMessage.tags: list[str] | None = Field(default=None, sa_column=Column("tags",
  JSONBType))`; `ChatRoom.system_kind: str | None = Field(default=None,
  sa_column=Column("system_kind", Text, nullable=True))` — both nullable, no DB default, no
  index (so `test_index_lockstep_models_vs_migration` at :274 is untouched). Plus
  `create_room(..., system_kind: str | None = None)` and the row construction
  (`repository.py:469-571`; the owner seed stays :521-531). `room_payload` (`:364`)
  deliberately NOT extended.
- D-AR citation: D-AR-4, D-AR-7 (L-1).
- Test/pin: the new per-column runner-execution test (T2.11); base-file pin NOT touched
  (corrected anchor C-6).

**T2.8 — `append_message` tags bind**
- Files: `daemon/repositories/room/repository.py` (`append_message` def :898; INSERT
  `_APPEND_MESSAGE_STMT` :340-358, JSONBType binds :350-351, `resolution_warnings` bind as
  the last precedent); `daemon/repositories/room/service.py` (facade :254-294 — the ONLY
  lock-taking path).
- Edit: repository gains `tags: list[str] | None = None` param + `:tags` bindparam with
  `type_=JSONBType`; service facade gains the same param inside the existing lock block
  (:279-294). Append-only discipline untouched (no UPDATE path, `repository/models.py:373-376`).
- D-AR citation: D-AR-4.
- Test/pin: extend `tests/unit/repositories/test_room_repository.py` (append stores tokens;
  `tags=None` stores NULL).

**T2.9 — `list_messages` tag filter (MANDATORY dialect branch, frozen guard order)**
- Files: `daemon/repositories/room/repository.py` (`list_messages` :1006-1035);
  `daemon/repositories/room/service.py` (`read_messages` :465-479); `_message_payload`
  (:405-421) gains `"tags": list(message.tags or [])`.
- Edit — branch on `self._engine.dialect.name` BEFORE building the statement (the
  `snapshot/repository.py:726-745` Blocker-1 precedent), §10.5 exactly:
  - **PostgreSQL:** `stmt.where(cast(RoomMessage.tags, postgresql.JSONB).contains([tag]))`
    → `CAST(room_messages.tags AS JSONB) @> :p::JSONB`. **Never** uncast
    `RoomMessage.tags.contains([tag])` (renders `LIKE '%' || :p::JSONB || '%'` — invalid).
  - **SQLite:** `text("EXISTS (SELECT 1 FROM json_each(room_messages.tags) WHERE
    json_each.value = :tag AND json_type(room_messages.tags) = 'array')").bindparams(tag=tag)`
    — the `json_type` guard stops a scalar-JSON row from matching. **Never** build the cast
    form for SQLite (raises `AttributeError: SQLiteTypeCompiler has no attribute visit_JSONB`
    at compile time — the branch is mandatory, not stylistic).
  Guard order FROZEN: `limit <= 0` ValueError FIRST (:1022-1023), then
  `_require_room_access` (:1024), then the filter, then `.limit()`. No GIN index (the read
  is already `UNIQUE(room_id, seq)`-scoped). `_room_readable` (:379-388; two callers
  :796/:1491) NOT widened or duplicated. Unknown tag → empty page; legacy NULL never
  matches. A Python post-filter is FORBIDDEN (breaks cursor paging).
- D-AR citation: D-AR-4 (§10.5, ARC-11, hard constraint 1).
- Test/pin: extend `tests/unit/repositories/test_room_repository.py` — filter returns only
  carrying rows; `limit<=0` raises BEFORE any DB work and BEFORE the filter;
  `_require_room_access` still gates; unknown tag → empty page; scalar-JSON row NOT matched.
  (The PG drift pin is a test task, T2.24.)

**T2.10 — `room_read` tool surface (dialect branch, cursor gate, history-vs-live)**
- File: `daemon/tools/room.py` (`RoomReadInput` :419-442; handler :831-952).
- Edit: `RoomReadInput` gains `tag: Annotated[str | None, Field(default=None, …)]` (bare
  tag name, NO prefix). Handler, after `_gate` (:839 — gate-first AST pin), when `tag` is
  present: (1) `resolve_working_tags_enabled()` OFF ⇒ refusal `feature-disabled`
  (fail-closed); (2) tag-grammar violation ⇒ refusal `invalid-tag`; (3) pass `tag=` to
  `read_messages`; (4) the cursor gate is `if messages and tag is None:` around
  `advance_read_cursor` (:886-890) — a tag-filtered read NEVER advances `last_read_seq`;
  the clamp (:913-926) is unchanged. **History vs live (L-6)**: a tag read returns thread
  HISTORY for any ACTIVE member; liveness is a ROSTER rule only, so messages carried by a
  now-terminal member stay readable. **R-11 stated**: a channel-only reader accumulates
  unread counts until ONE unfiltered read acknowledges (guideline/tools_note rule, phase1).
  Response additions: message objects gain `"tags"` via `_message_payload`; roster rows
  gain `"working_tags"` via `_member_dict` (T2.19).
- D-AR citation: D-AR-4, D-AR-6 (T-4 amendment).
- Test/pin: extend `tests/unit/tools/test_room_tools.py` (`test_room_read_*`): the three
  refusals; filtered read does not advance the cursor; unfiltered read still advances;
  clamp unchanged; tag read returns history after the author/member turns terminal.

**T2.11 — Migration lockstep tests for BOTH tables (C-6 recipe, §10.4 assertion)**
- Files: `tests/helpers/migration_execution.py` (:31-35 filename constants, :60-62
  `__all__`); `tests/unit/repositories/test_room_migration_runner_execution.py`
  (`PINNED_COLUMNS` :86-105; `executed_engine` apply chain :287-289; ordered version lists
  :228/:233; the P5 per-column test precedent :414-427).
- Edit: add
  `TAGS_SYSTEM_KIND_MIGRATION_FILENAME = "20261203_000000_add_room_tags_and_chatroom_system_kind.sql"`
  beside `RESOLUTION_WARNINGS_MIGRATION_FILENAME` and to `__all__`;
  `PINNED_COLUMNS["room_messages"]` — append `"tags"` AFTER `"resolution_warnings"`;
  `PINNED_COLUMNS["chatrooms"]` — append `"system_kind"` AFTER `"updated_at"` (both pins
  compare `==`, exact-ordered, :294-297; executed columns: room_messages 14 → 15,
  chatrooms 10 → 11; unit = columns); apply the new file LAST in the fixture chain; add
  `"20261203_000000"` after `"20261116_083000"` in BOTH ordered lists; the §10.4
  REPLACEMENT rollback assertion (`test_the_tags_and_system_kind_columns_execute_and_roll_back`):
  both columns land on the executed schema, `rollback_migration("20261203_000000")` drops
  exactly both (LIVE DOWN), `resolution_warnings` (room_messages) and `updated_at`
  (chatrooms) survive.
- NOT touched (corrected anchor C-6, verified: `test_room_models_and_migration.py:170-185`
  pins the BASE migration's columns only — its `room_messages` list ends at `"member"`):
  the base-file pin, `:140` exactly-three-CREATE-TABLEs (no new table), `:220` DOWN test,
  `:274` index lockstep (no index).
- Verify-only, must pass unchanged: `test_room_boot_f1_pin.py:186`,
  `test_room_migration_runner_execution.py` full file, `test_room_models_and_migration.py`
  full file (13 nodes).
- D-AR citation: D-AR-7 (§10.4, AMD-AR-10).
- Test/pin: this task IS the pin update.

### Lane (b) — `room_set_working_tags`

**T2.12 — Service write method (one transaction, fails closed on a no-op)**
- File: `daemon/repositories/room/service.py` (`RoomChatService.__init__` :108-112 stores
  `self._repo` only — add `self._engine = engine`, additive).
- Edit: new async method `set_member_working_tags(self, room_id: str, instance_id: str,
  tags: list[str]) -> dict[str, Any]`. Body: `await asyncio.to_thread(...)` over a sync
  core that lazily constructs `InstanceRepository(self._engine)` and
  `InstanceOpsAuditRepository(self._engine)` (the `_audit_repo_for` precedent,
  instance_ops.py:414-420), opens `Session(self._engine)`, reads the member's previous tags
  for the audit `before` snapshot, and calls `audit.write_audit_and_act(session,
  action="room_set_working_tags", target=instance_id, before=…,
  after={"working_tags": tags}, outcome="committed", actor_instance_id=caller_instance_id,
  actor_agent_id=caller_agent_id — both threaded from the TOOL body into the service
  write (second amendment N4). `_require_written` has its NAMED HOME in
  `daemon/repositories/instance/repository.py` (adjacent to `set_metadata`, which returns
  None without raising at :3184-3187) — the act is
  `lambda s: _require_written(instance_repo.set_metadata(instance_id, "working_tags",
  tags, session=s))` (stated once; AMD-AR-10). act=lambda s: _require_written(instance_repo.set_metadata(
  instance_id, "working_tags", tags, session=s)))` then `session.commit()`. **ARC-10 — the
  act fails closed**: `set_metadata` returns `None` WITHOUT raising when the instance row is
  absent (`instance/repository.py:3184-3187`) and orphan membership rows are legal (no FK),
  while `write_audit_and_act` flushes the audit row BEFORE the act
  (`instance_ops/repository.py:145-151`) — so a 0-row update would commit
  `outcome="committed"` with nothing written. `_require_written(r)` raises when `r is None`;
  the raise rolls both halves back (AC-9a, `instance_ops/repository.py:110-116/:145-147`).
  No room lock (single-row `jsonb_set` on a different table — statement-atomic; hard
  constraint 4). Ledger widening stated, not silent: `instance_ops_audit` is scoped to
  instance-ops act tools (`instance_ops/models.py:6-26`); reuse is sanctioned (free-form
  `action`, no allow-list).
- D-AR citation: D-AR-2 (ARC-10, §6.4).
- Test/pin: NEW `tests/unit/repositories/test_instance_working_tags_metadata.py` (T2.22).

**T2.13 — The verb body**
- File: `daemon/tools/room.py` (module level for the Input class; decorator pair :507-509,
  order pinned `test_room_registration.py:190-198`; gate-first :330-384; membership-gate
  shape :657-669; refusal envelope :210-214).
- Edit:
  1. Module-level `class RoomSetWorkingTagsInput(BaseModel)`: `room_id: str` (required),
     `tags: list[str]` (required) — LOOSE `list[str]`, mirroring `RoomPostInput.tagged:
     list[str]` with NO per-item pattern/length/count constraint, so pydantic never refuses
     before the body: non-string / non-list inputs are schema-rejected (type-only), while
     pattern/length/count are enforced in the BODY and emit the typed tokens `invalid-tag`
     / `tag-too-long` / `too-many-tags` (T-2, T2.21 asserts the same tokens in the same
     order: `invalid-tag` → `tag-too-long` → `too-many-tags` → `feature-disabled`).
  2. Register in `ROOM_TOOLS` (:134-140) and inside `create_room_tools` with
     `@register_tool_category(ROOM_CATEGORY_KEY)` ABOVE `@tool(args_schema=RoomSetWorkingTagsInput)`.
  3. Body order: `_gate` FIRST → `resolve_working_tags_enabled()` OFF ⇒ refusal
     `feature-disabled`, NOTHING written → pure tag validation (dedupe, sort, per-tag
     `^[a-z0-9]+(-[a-z0-9]+)*$` and 1-32 chars, ≤8 after dedupe) with typed refusals
     `invalid-tag` / `tag-too-long` / `too-many-tags` → ACTIVE-membership gate via
     `room_service.get_member(room_id, caller_instance_id)`, `state == "active"` (the
     RK-7-before-append shape; non-member or unknown room refuses BEFORE any write) →
     `await room_service.set_member_working_tags(room_id, caller_instance_id,
     sorted_tags)` → JSON `{"room_id", "member_name", "instance_id", "working_tags":
     [<sorted tags>]}`. **`room_id` is an AUTHORIZATION WITNESS, not a tag scope** (ARC-9):
     the set is instance-global and resolves in EVERY room the caller belongs to;
     membership in any one room suffices. Target is ALWAYS the caller's own instance.
- D-AR citation: D-AR-2, D-AR-6 (T-2 amended, ARC-9, hard constraint 2).
- Test/pin: NEW `tests/unit/tools/test_room_working_tags.py` (T2.21); extend
  `tests/unit/tools/test_room_registration.py`.

**T2.14 — Registration literals + pin fan-out (ONE commit set)**
- Files and exact edits (D-AR-2, D-AR-8):
  1. `daemon/tools/room.py`: `ROOM_TOOLS` gains `"room_set_working_tags"` (tuple 5 → 6;
     unit = tools).
  2. `daemon/tools/_tool_registry.py`: `DYNAMIC_TOOL_NAMES` room block (:352-365) and
     `KNOWN_TOOL_NAMES` room block (:2160-2166) EACH gain `"room_set_working_tags"`.
     `PRIVILEGED_TOOL_CATEGORIES` UNTOUCHED (23 entries; `room` trailing at :935).
     `CATEGORY_MODULES` UNTOUCHED (the verb lives in `room.py`).
  3. `tests/unit/tools/test_pok_gate_tool_unit.py:1008`: `len(KNOWN_TOOL_NAMES) == 271`
     → `272` (unit = tool names; THE dangerous literal).
  4. `tests/unit/tools/test_module_level_inputs_c.py`: append
     `"RoomSetWorkingTagsInput"` to `HOISTED["daemon.tools.room"]["classes"]` (:60-67) and
     bump `TOOL_COUNTS["daemon.tools.room"]` 5 → 6 (:95-100).
  5. `tests/unit/tools/fixtures/module_level_inputs_c_base.json`: regenerate the `room` factory entry
     (new tool payload; `room_post`/`room_read` schema descriptions updated per T2.16/T2.10)
     in the SAME commit as the schema change.
  6. `meta.json` UNTOUCHED (`agents/ari/meta.json:52` already grants `room`).
- D-AR citation: D-AR-2, D-AR-8.
- Test/pin: `test_room_registration.py` whole file; `test_frozen_tool_name_discovery`;
  `test_module_level_inputs_c.py`; `test_pok_gate_tool_unit.py:1008`.

### Lane (c) — Tag addressing in `room_post`

**T2.15 — Tag grammar + author-excluded expansion helper**
- File: `daemon/services/room_delivery.py` (beside `resolve_room_targets` :155-195 and
  `_is_uuid_like` :124-140).
- Edit: module-level `TAG_NAME_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"` + compiled regex +
  `TAG_NAME_MAX_CHARS = 32`; `def validate_tag_name(name: str) -> bool`;
  `def expand_tag_tokens(members: list[dict[str, Any]], tokens: list[str], *, kind: str,
  author_instance_id: str) -> tuple[list[dict[str, Any]], list[dict[str, str]]]` — for each
  token, the resolved carrier set is `{m ∈ ACTIVE roster | token ∈ m.working_tags AND
  m.instance_id != author_instance_id}` (L-4/§10.8). THREE outcomes per token: (i) ≥1 other
  carrier → resolved; (ii) zero other carriers but the author carries it → resolved to
  nobody, NO warning; (iii) zero carriers at all → warning `{"kind": <kind>, "name":
  "tag:<t>", "reason": "unknown-tag"}` — the `name` carries the **FULL token** (matches how
  `unresolvable` echoes raw input, `room_delivery.py:190`) — and continue (post succeeds;
  fail-soft delivery, fail-closed observability, persisted via `resolution_warnings`,
  A-P3-16). Malformed tokens never reach this function (refused at T2.16). Explicit
  name/UUID addressing is NOT author-excluded (`@self` still resolves to the author).
- D-AR citation: D-AR-3 (§10.8, ARC-15, T-5).
- Test/pin: extend `tests/unit/services/test_room_delivery.py` (expansion exactness;
  author exclusion; author-only tag → no warning; full-token warning; `tag:` never falls
  through to name/UUID; non-prefixed token never reads as a tag).

**T2.16 — `room_post` wiring (partition → expand → union → persist names AND intent)**
- File: `daemon/tools/room.py` (`RoomPostInput` :381-417 — `tagged`/`addressed_to` Field
  DESCRIPTIONS gain the `tag:<t>` grammar sentence; handler :619-810).
- Edit, in the frozen T-5 order (gate :619 → membership :662-669 → budget peek :693-713 →
  roster fetch :714 → partition → resolve → append :739-742):
  1. Roster fetch (:714) passes `include_working_tags=resolve_working_tags_enabled()` —
     this parameter EXISTS only after T2.18 lands: **T2.18 → T2.16 is a hard ordering
     dependency** (second amendment N2).
  2. Partition each entry of `tagged` and `addressed_to`: `tag:`-prefixed → tag set; else →
     name set (prefix dispatch TOTAL: a `tag:` token NEVER falls through to name/UUID; a
     non-prefixed token is NEVER read as a tag).
  3. Kill-switch at partition: any `tag:` token AND OFF ⇒ POST refusal `feature-disabled` —
     this check SHORT-CIRCUITS FIRST, before any tag grammar validation (a disabled switch
     never runs the grammar checks).
  4. Grammar check each `tag:` remainder (empty, uppercase, >32 chars, charset violation ⇒
     POST refusal `invalid-tag`, never persisted).
  5. Tag set → `expand_tag_tokens(roster, tags, kind=…, author_instance_id=
     caller_instance_id)` for BOTH lists (L-4); name set → `resolve_room_targets` UNCHANGED
     (:721-726; exact member_name :182, UUID fallback :183, misses ⇒ `unresolvable`, skip).
  6. Union each list by `instance_id` (order-stable; same-list name+tag = one resolution;
     cross-list co-presence stays a DELIVERY-time rule — `tag_dominates`,
     `room_delivery.py:325-334`, UNCHANGED).
  7. Persist in ONE append (:739-742): resolved member NAMES → `tagged_members`/
     `addressed_members` (delivery truth — `route_post` :282-338 and the nudge path
     :1440-1470 consume names ONLY and never reference `.tags`); the BARE tag tokens (from
     both lists, deduped, sorted, grammar-valid — INCLUDING unknown and author-only tokens:
     intent/channel truth) → `tags=` (T2.8); warnings (full-token `unknown-tag` rows) →
     `resolution_warnings` (:742). `tags` (intent) and the name columns (delivery) differ
     exactly when a tag was unknown or author-only at post time. Consequence: a member
     joining AFTER the post is not retro-targeted; a LATER carrier reaches the history via
     `room_read(tag=)`.
- D-AR citation: D-AR-3, D-AR-4, D-AR-6 (T-3/T-5 amended, ARC-15, L-4).
- Test/pin: extend `tests/unit/services/test_room_delivery.py` + `tests/unit/tools/
  test_room_tools.py` (`test_room_post_*`): tag expands to exactly the ACTIVE carriers
  MINUS the author (both lanes); author-only tag persists with NO warning and delivers to
  nobody; unknown tag → durable full-token warning + post succeeds; malformed → `invalid-tag`
  refusal; names and tokens persist in one row; name+tag same member = no double-deliver;
  delivery re-resolution name-only; `feature-disabled` posture.

**T2.17 — Guidelines tag vocabulary (THE RE-HOMED EDIT — see §0.1)**
- File: `daemon/services/joined_room_context.py` (`ROOM_GUIDELINES_TEXT` :116-127; rendered
  by `_render_joined_room_block` :220-289).
- Edit: extend the guidelines prose with the addressing convention: `tag:<t>` targets every
  ACTIVE carrier of `t` other than the author (interrupt inside `tagged`, route inside
  `addressed_to`), matching the frozen T-5 vocabulary. Pure prose; no logic.
- D-AR citation: D-AR-3 (+ §0.1 re-homing note).
- Test/pin: none new (daemon-source prose, not a sealed prompt artifact); block-budget pins
  untouched (`ROOM_BLOCK_MAX_CHARS = 4000` at :78).

### Lane (e) — Roster tags

**T2.18 — `member_payload` param + ONE batched liveness fetch**
- Files: `daemon/repositories/room/repository.py` (`member_payload` :391-402;
  `list_members` :685-704); `daemon/repositories/room/service.py` (`list_members` :442-450).
- Edit: `member_payload(member, working_tags: list[str] | None = None)` — when None the key
  is OMITTED (all 6 existing caller sites keep their byte-shape; unit = sites,
  grep-verified: `membership.py:509`; `repository.py:538/:683/:702/:731/:861`).
  `list_members` (repo + service) gains `include_working_tags: bool = False`; when True,
  inside the SAME session immediately after the roster SELECT, ONE batched
  `SELECT instance_id, status, instance_metadata FROM instances WHERE instance_id IN (:ids)`
  (≤16 rows, unit = rows; the `get_instance_records` shape, :1510-1529; `Instance` already
  imported at :84) merged in Python. **Liveness (L-6)**: a member's `working_tags` is
  surfaced ONLY when its instance status is non-terminal (`NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS`,
  `room/models.py:173-177`); a terminal instance's tags are `[]`/omitted ("a tag dies with
  its last live carrier"); an ORPHAN member row (no FK — `instance_id` absent from the map)
  degrades to `[]` — never an exception, never a None dereference. NOT one query per member
  (the digest builder already ~11 queries/room; delta +1 per roster read). Tags read from
  `metadata.get("working_tags")`, coerced to sorted unique lower-kebab.
  Kill-switch insertion point: the THREE opt-in call sites pass
  `include_working_tags=resolve_working_tags_enabled()` — `room.py:714` (post),
  `room.py:900` (read roster), `joined_room_context.py:332` (digest); OFF ⇒ False ⇒ the key
  is omitted everywhere and the render reverts to names only; routing callers
  (`room_delivery.py:278`, `:1453`) keep the default and never fetch tags.
- D-AR citation: D-AR-5, D-AR-6 (L-6, AMD-AR-8).
- Test/pin: extend `tests/unit/repositories/test_room_membership.py` — ONE extra query
  (statement-count listener); payload key present only on opted-in surfaces; (liveness
  cases: T2.28).

**T2.19 — Public shape + joined-room roster render (3 tags + `+N`, member-boundary truncation)**
- Files: `daemon/tools/room.py` (`_member_dict` :337-344, used at :945);
  `daemon/services/joined_room_context.py` (roster render :190-207).
- Edit: `_member_dict` gains `"working_tags": member.get("working_tags")` with the key
  OMITTED when None. Render (ARC-12): each member renders `name[t1,t2,t3]` when it holds
  ≤3 tags, else `name[t1,t2,t3,+N]` (N = count − 3); names render at ≤24 chars; tags are
  lower-kebab (no escaping needed — none of `&`/`<`/`>`; the grammar is DEFINED in T2.13 / T-5, not in the room-name constants at `room.py:178-186`). If
  the line still overflows `ROOM_ROSTER_MAX_CHARS = 600` (:81), cut at a **MEMBER boundary**
  and append `…+N more` — never mid-name, never mid-tag. No new per-entry budget;
  `ROOM_BLOCK_MAX_CHARS = 4000` (:78) untouched. Honest residual: 600 chars cannot hold 16
  maximum-length member names even today (814 measured — R-9), so the roster is inherently
  partial; what matters is it never fabricates a truncated name and never displaces the
  guidelines.
- D-AR citation: D-AR-5 (ARC-12, T-6).
- Test/pin: extend `tests/unit/tools/test_room_tools.py` (`_member_dict` shape); extend
  `tests/unit/services/test_room_nudge.py` / the joined-room budget test (3-tag cap, `+N`,
  member-boundary truncation inside 600, guidelines never displaced).

### Test matrix + harness (D-AR-8, incl. the §6.5 deltas)

**T2.20 — NEW `tests/unit/tools/test_instance_auto_join.py` + extensions**
- Assertions (D-AR-8 lane (a) row + §6.5): happy path (marker room → child joined, join
  line); skip matrix (cap still held after reclaim / closed marker re-materialized /
  cross-tree / 8-room cap / DB error / unexpected → spawn SUCCEEDS, instance row exists,
  skip-reason stamped, result names the skip); **raise-injection** (`_join_in_session`
  raises → `"Successfully spawned instance"` present, row exists, `_auto_dispatch_first_turn`
  RAN, result carries `auto-join: skipped (<Class>)`); **non-Ari spawn = ZERO room work**
  (query-count zero); **tier-1 naming** (spy on the tier-2 model call NEVER invoked);
  **reclaim matrix incl. the EVERY-attempt trigger** (terminal members reclaimed with no
  cap error present; missing rows reclaimed; live members never; owner never; all-live at
  cap → skip; leave failure → fall through to skip); **conflict matrix** (foreign-same-name
  invisible/materialize-beside; foreign-owned marker skip; closed marker re-materialize;
  duplicate markers newest-wins); **materialization race convergence** (two racers → same
  `room_id`); **broadcast called once**; **spawn-site guard** (enumeration + classification
  test per the T2.3 table: every direct `\.spawn_instance\(` match in `daemon/` — the
  prefix-free pattern catches `self.spawn_instance(`, `self._lifecycle_service.spawn_instance(`,
  and `manager.spawn_instance(` alike; `spawn_instance_with_mcp(` call sites are checked
  separately — the guard reconciles the raw hit count against the 15 classified rows per the
  on-disk census: `grep -rnE 'spawn_instance\(' daemon --include='*.py'` = 21 non-def refs,
  of which 9 are classified creation call lines (mappings.py:119; slack/thread_manager.py:219;
  manager.py:12143, :12285; instance.py:3848, :3857, :4331, :4533, :4745) and 12 are
  documented non-call refs (comments/docstrings/f-strings: config.py:529, :554, :7789;
  manager.py:12241, :12254, :12262; instance.py:3687, :4198; instance_lifecycle.py:1360, :2198;
  long_tool_nudge.py:1139, :1174). Separately: `spawn_instance_with_mcp(` has 8 refs = 1 def
  + 7 funnel callers (routers/instances.py:407; sources/mapper.py:488; utils.py:756;
  job_feedback_observer.py:4954; job_processor.py:1296, :1402, :1686), all classified. The 15
  table rows cover 16 classified lines (row 1 = two branches). The guard asserts (i) every
  `spawn_instance(` hit ∈ {9 classified} ∪ {7 funnel callers} ∪ {12 documented non-call refs};
  (ii) every `\.spawn_instance\(` hit ∈ {9 classified} ∪ {2 documented dot-docstrings:
  instance.py:4198, instance_lifecycle.py:1360}; (iii) the 15 classified rows are present;
  (iv) it FAILS on any NEW unlisted hit — second amendment B5, R2.13.
  must be classified HOOKED (hook 1-5, directly or via funnel) or WHITELISTED — a NEW
  unclassified site reds, second amendment B5); **N1 join-primitive spy** (assert the post-commit join calls `join_room_in_session`
  and NEVER `room_service.join_room` on the auto path — the non-reentrant-lock wedge, R-2);
  line
  order (join before `_auto_dispatch_first_turn`).
- **AMD-AR-16 pinning test:** explicit-join Ari spawn → **exactly two `room join:` lines** in
  the result, membership rows in BOTH rooms, and **no `ari_room_auto_join` skip stamp** —
  keeps the existing non-join-or-die and two-membership assertions.
- Extends: `tests/unit/repositories/test_room_membership.py` (cap/reclaim counting);
  `tests/unit/services/test_spawn_room_join_broadcast.py` (auto-join case; the :266-289 pin
  untouched).
- D-AR citation: D-AR-1, D-AR-6, D-AR-8.

**T2.21 — NEW `tests/unit/tools/test_room_working_tags.py` + extend `test_room_registration.py`**
- Assertions: write-then-read-back; author identity = caller; **`room_id` witness** (one set
  visible in a SECOND room the caller belongs to); membership gate refuses BEFORE any
  write; typed tokens `invalid-tag` / `tag-too-long` / `too-many-tags` / `feature-disabled`;
  replace-set + `[]` clears; kill-switch OFF → refusal envelope, NOTHING written; audit row
  + metadata write commit together; **instance-row-absent ⇒ NO audit row** (ARC-10).
  Registration: new verb in `ROOM_TOOLS` (:70), AST discovery (:177-182), decorator order
  (:190-198), gate-first (:330-384).
- D-AR citation: D-AR-2, D-AR-6, D-AR-8.

**T2.22 — NEW `tests/unit/repositories/test_instance_working_tags_metadata.py`**
- Assertions: `set_metadata(session=)` atomicity with the audit ledger (commit together /
  roll back together, AC-9a); `_require_written` fail-closed act (no audit row when the
  instance row is absent); `update()` STILL rejects `instance_metadata`
  (`instance/repository.py:1887-1891`); replace-set at the storage layer.
- D-AR citation: D-AR-2, D-AR-8.

**T2.23 — Extend `tests/unit/services/test_room_delivery.py` + `tests/unit/tools/test_room_tools.py` (post)**
- Assertions: per T2.15/T2.16 above, incl. **author excluded from BOTH lanes**
  (`tagged` and `addressed_to`) while other carriers are still expanded; author-only tag →
  persists, no warning, delivers to nobody; full-token `unknown-tag` warning; intent
  persistence; `grep -c "\.tags" daemon/services/room_delivery.py` == 0 (name-only
  delivery).
- D-AR citation: D-AR-3, D-AR-4, D-AR-6, D-AR-8.

**T2.24 — Extend `tests/unit/repositories/test_room_repository.py` + `test_room_tools.py` (read)**
- Assertions: `get_system_room` tie-break/owner conjunct/probe (T2.2); `list_messages(tag=)`
  filter, frozen guard order, empty-page posture, scalar-JSON suppression; **PG drift pin**
  (compile the PG builder against `postgresql.dialect()` with no live connection — the
  `TestTagFilterPGDriftPin` idiom — assert `"@>" in sql and "LIKE" not in sql`); tool-level
  read refusals + no-cursor-advance; append bind.
- D-AR citation: D-AR-1, D-AR-4, D-AR-8.

**T2.25 — Extend `tests/unit/repositories/test_room_membership.py` + `tests/unit/services/test_room_nudge.py`**
- Assertions: auto-lane cap inheritance (SAME `validate_room_join` semantics, owner counts /
  LEFT free, `membership.py:282-295`); batched-fetch query count (ONE extra query,
  statement-count listener); joined-room roster render budget (T2.19).
- D-AR citation: D-AR-1, D-AR-5, D-AR-8.

**T2.26 — Packs, PACKS.md, census re-derivation**
- Files: `test/packs/group_chat_room_a1a_repo_pins_unit_test.sh` (6 repositories files;
  `EXPECTED_NODES=101` at :57); `test/packs/group_chat_room_a1b_router_service_tool_pins_unit_test.sh`
  (8 routers/services/tools files — already includes `test_spawn_room_join_broadcast.py`;
  `EXPECTED_NODES=126` at :21 and :60); `.agents/tester/PACKS.md` (the two room pack rows).
- Edit: add the NEW files by directory — `test_instance_working_tags_metadata.py` → a1a;
  `test_instance_auto_join.py` + `test_room_working_tags.py` → a1b — so the staged harness
  covers them under the pack contract. Re-derive BOTH `EXPECTED_NODES` values via
  `--collect-only` at implementation time (the plan states the METHOD, never an invented
  number — the new files AND the added cases in the shared broadcast file move them);
  update each pack's header per-file count comments; move BOTH `PACKS.md` rows (guard:
  `tests/unit/test_disk_inflight_detector.py:3671`
  `test_packs_md_row_count_matches_the_collect_only_census`).
- Harness contract (binding, D-AR-8): dual-side (BASE + HEAD) verdicts from **junitxml**
  digests, never stdout; **per-variable** scrub on BOTH legs — `POSTGRES_DB/USER/PASSWORD/HOST/PORT`
  one by one (`env -u POSTGRES_*` is a silent NO-OP) plus `ENSEMBLE_AUTH_*`;
  `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned EXPLICITLY in any daemon-child smoke
  (never `env -u` on it); pack contract `a1a:37-55` (dual-layer timeout inner 280 / outer
  300, `-p no:xdist -p no:randomly`, repo `addopts` kept, slicing proof, vacuous-verdict
  guard, `RESULT: PASS|FAIL|TIMEOUT` exit 0/1/124).
- D-AR citation: D-AR-8.

**T2.27 — NEW: short-id member naming (L-5; no LLM on the auto-join path)**
- File: `daemon/services/joined_room_context.py` (module-level helper beside
  `maybe_auto_join_tree_room`, e.g. `def short_id_member_name(instance_id: str,
  existing_member_names: set[str]) -> str`).
- Edit: compute `hexid = instance_id.replace("-", "")` (lowercase hex); for `L in (8, 12,
  16)`: `prefix = hexid[:L]`; return the FIRST `prefix` not in `existing_member_names`.
  If even 16 collides, return the 16-char prefix anyway and let the existing collision-suffix
  registry (`resolve_member_name`) provide the last-resort backstop. The helper passes the
  result as `provided=<short-id>` into the naming cascade (T2.3 step 6) so tier 1
  short-circuits — **NO tier-2/LLM call** (`ROOM_NAME_MODEL_TIMEOUT_S = 3.0`,
  `room_naming.py:71`, never fires). `@<short-id>` / `to:<short-id>` resolve through the
  EXISTING exact member_name path (`room_delivery.py:182`) — no new grammar. The explicit
  `join_room` path keeps its current naming behaviour.
- D-AR citation: D-AR-1 (L-5, §10.3; replaces ARC-5/ARC-16 naming on the auto path).
- Test/pin: uniqueness (two instances → distinct prefixes); collision extension
  (8 → 12 → 16 deterministic); suffix-backstop case (16 collides); **spy on the tier-2
  naming model call asserting ZERO invocations** on the auto-join path.

**T2.28 — NEW cases: roster liveness + history-vs-live (L-6)**
- Files: extend `tests/unit/repositories/test_room_membership.py` (liveness join) and
  `tests/unit/tools/test_room_tools.py` (render + history).
- Assertions: a TERMINAL instance's tags do NOT appear in the roster payload/render
  (`[]`/omitted — "a tag dies with its last live carrier"); a LIVE instance's tags DO; an
  ORPHAN member row degrades to `[]` (never an exception); a tag-filtered
  `room_read(tag=)` by an ACTIVE member STILL returns the thread's history, including
  messages carried by a now-terminal member (history access is D-AR-4's rule; liveness is
  roster-only).
- D-AR citation: D-AR-4, D-AR-5 (L-6, AMD-AR-8).

---

## 6. Gates (each names functional tester evidence AND staged verification evidence)

**G2.1 — Lane (a) functional**
- Evidence: `.venv/bin/python -m pytest tests/unit/tools/test_instance_auto_join.py
  tests/unit/repositories/test_room_membership.py
  tests/unit/services/test_spawn_room_join_broadcast.py -p no:xdist -p no:randomly` green;
  in junitxml: the skip matrix, raise-injection (spawn success + first-turn dispatch +
  `auto-join: skipped (<Class>)`), non-Ari zero-work, tier-1 spy, reclaim (every-attempt),
  the four conflict-matrix cases, race convergence, broadcast, the spawn-site
  enumeration+classification guard (T2.3 table), and the N1 join-primitive spy
  (`join_room_in_session` used; `room_service.join_room` never).
- Staged evidence: a1a + a1b pack runs (T2.26 contract) PASS on HEAD; BASE leg green
  without the new cases.

**G2.2 — Lane (b) functional**
- Evidence: `.venv/bin/python -m pytest tests/unit/tools/test_room_working_tags.py
  tests/unit/repositories/test_instance_working_tags_metadata.py
  tests/unit/tools/test_room_registration.py -p no:xdist -p no:randomly` green; refusal
  token cases present; the one-txn commit/rollback pair AND the "instance-row-absent ⇒ no
  audit row" case present; the room_id-witness case present.
- Staged evidence: pack legs PASS both sides (BASE 5 verbs / HEAD 6 — the dual-side digest
  proves the pin moved exactly once).

**G2.3 — Lane (c) functional**
- Evidence: `.venv/bin/python -m pytest tests/unit/services/test_room_delivery.py
  tests/unit/tools/test_room_tools.py -p no:xdist -p no:randomly` green; author-excluded
  expansion in BOTH lanes; author-only tag (persists, no warning, delivers to nobody); the
  durable full-token `unknown-tag` row; names AND tokens in one row; `tag_dominates`
  unchanged; `grep -c "\.tags" daemon/services/room_delivery.py` → `0`.
- Staged evidence: pack legs PASS both sides.

**G2.4 — Lane (d) functional + migration lockstep**
- Evidence: `.venv/bin/python -m pytest tests/unit/repositories/
  test_room_migration_runner_execution.py tests/unit/repositories/test_room_repository.py
  -p no:xdist -p no:randomly` green; the §10.4 replacement rollback test present; the PG
  drift pin present (`"@>" in sql and "LIKE" not in sql`); the `json_type='array'` case
  present; `PINNED_COLUMNS["room_messages"]` ends `…, "resolution_warnings", "tags"`;
  `PINNED_COLUMNS["chatrooms"]` ends `…, "updated_at", "system_kind"`.
- Staged evidence: `.venv/bin/python -m pytest tests/unit/repositories/test_room_boot_f1_pin.py
  tests/unit/repositories/test_room_models_and_migration.py -p no:xdist -p no:randomly`
  green UNCHANGED on HEAD (verify-only set); a1a pack PASS both sides.

**G2.5 — Lane (e) functional**
- Evidence: `.venv/bin/python -m pytest tests/unit/repositories/test_room_membership.py
  tests/unit/tools/test_room_tools.py tests/unit/services/test_room_nudge.py
  -p no:xdist -p no:randomly` green; statement-count listener proves exactly ONE extra
  query; liveness (terminal → no tags; orphan → `[]`); 3-tag/`+N` render with
  member-boundary truncation inside 600 and an undisplaced guidelines section; tag read
  still returns history (T2.28).
- Staged evidence: pack legs PASS both sides.

**G2.6 — Registration / pin fan-out**
- Evidence (grep + import probes, exact commands):
  - `grep -c '"room_set_working_tags"' daemon/tools/_tool_registry.py` → `2`
    (DYNAMIC + KNOWN blocks; unit = occurrences).
  - `.venv/bin/python -c "from daemon.tools._tool_registry import KNOWN_TOOL_NAMES;
    print(len(KNOWN_TOOL_NAMES))"` → `272`.
  - `.venv/bin/python -m pytest tests/unit/tools/test_pok_gate_tool_unit.py
    tests/unit/tools/test_module_level_inputs_c.py
    tests/unit/tools/test_frozen_tool_name_discovery.py -p no:xdist -p no:randomly` green.
  - `grep -n '"room"' daemon/tools/_tool_registry.py | grep -c ':935'` → the privileged
    literal UNMOVED; `PRIVILEGED_TOOL_CATEGORIES` count still 23.
- Staged evidence: covered by a1b legs (the registration files are in the a1b set).

**G2.7 — Migration artefact parity (§10.4 shape)**
- Evidence: `grep -c "DROP COLUMN" daemon/migrations/versions/
  20261203_000000_add_room_tags_and_chatroom_system_kind.sql` → **2, uncommented**
  (`DROP COLUMN tags`, `DROP COLUMN system_kind`); `grep -c "CREATE TABLE" <same file>` →
  **0** (no new table; unit = statements); `grep -n "ADD COLUMN IF NOT EXISTS tags JSONB"
  daemon/manager.py` → exactly **1**; `grep -n "ADD COLUMN IF NOT EXISTS system_kind TEXT"
  daemon/manager.py` → exactly **1** (2 PG mirror lines total).
- Staged evidence: G2.4 legs.

**G2.8 — Staged verification harness (dual-side)**
- Evidence: BASE leg at `855d94cf75c7e21b8a8fac23e66e4d27f03ba09d` (clean baseline
  worktree) and HEAD leg, each run per pack with the per-variable scrub and the explicit
  boot-sweep pin, verdicts classified from junitxml (exit code + summary), vacuous guard
  enforced (zero passed = FAIL). Pack invocation shape:
  `cd $WT && timeout 300 bash test/packs/group_chat_room_a1a_repo_pins_unit_test.sh`.
  **PG read path:** the stage soak must exercise the PG `@>` branch once (compilation-only
  verification is not execution — architecture §8).
- FAIL criteria: any unledgered red attributable to the lane; node-count drift between
  `--collect-only` and the pack declaration; verdict built from stdout instead of junitxml.

**G2.9 — Phase boundary (no live promote)**
- Evidence: the lane's change set contains NO promote invocation, no
  `scripts/upgrade/promote.sh` call, no release-dir mutation; the migration is
  `ENSEMBLE_ROLLBACK_SAFE=1`-honest (nullable ADD COLUMNs, 2 live DROP COLUMNs, PRECONDITION-gated). This lane's delta is clean (0 DROP TABLE); the repo-wide destructive-DDL grep is full-history (119/144 pre-existing) and is NOT the delta gate.
  and the stage recipe (two columns + the honest-disclosure wording) is handed to phase3 in
  the handoff note.

---

## 7. Risks

| ID | Risk | Likelihood | Impact | Mitigation (task refs; R-1..R-17 = architecture §5) |
|---|---|---|---|---|
| R2.1 | Spawn-abort regression: an auto-join failure escapes the guarded block and refuses a spawn / skips the first turn | Low | High — breaks spawning | §10.6 two `except Exception` blocks (ARC-4 / R-1); T2.20 raise-injection + line-order pins |
| R2.2 | Bounded no-membership window between spawn commit and join; posts in the window are backfill-visible | Certain (by design) | Low — accepted residual | D-AR-1 residual (i); digest is last-N (`joined_room_context.py:358-373`) |
| R2.3 | Check-then-act cap race on the explicit path (A-P2-10) | Medium | Medium — occasional over-admit | Untouched by decision; the auto path narrows it by validating under the lock (D-AR-1 residual ii); T2.20 pins the racer behavior |
| R2.4 | Tag-identity persistence mistake — only names (channel view impossible) or only tokens (delivery breaks) | Medium | High — routing corruption | T2.16 persists BOTH; T2.23 asserts both in one row; delivery name-only (R-15-adjacent pin: `.tags` grep 0) |
| R2.5 | `KNOWN_TOOL_NAMES` literal at `test_pok_gate_tool_unit.py:1008` reds in an unrelated file | Certain if missed | Medium — surprise red | T2.14 enumerates it; G2.6 probes `272` (R-17) |
| R2.6 | Kill-switch shaped as a managed key would be overridable by ari | Avoided by decision | High if it happened | D-AR-6 env-only; T2.1's ONE `_env_flag` (never the inverse-default precedent, ARC-13); residual: no runtime flip without restart |
| R2.7 | Migration ordering / exact-ordered pins — `tags`/`system_kind` in the wrong position reds `PINNED_COLUMNS` | Medium | Medium — lockstep red | T2.11 pins BOTH appends; G2.4 asserts both tails |
| R2.8 | **Materialization split-brain** — duplicate rooms, split population, 8-slot burn, block overflow (supersedes the old race text) | Medium (ARC-4: Low → Medium) | Medium | Tree-scoped synthetic lock around resolve→create (§10.6 PATH 1, R-7); race-convergence test (T2.20) |
| R2.9 | GC/close lifecycle — GC purges the room (no exemption); close is NOT an opt-out; a terminated root + live member = active/unclosable/unpurgeable; one undelivered tagged row blocks P-idle regardless of age | Certain on idle trees | Low — by design (R-13) | D-AR-1 ARC-8 statements; operator guideline note; T2.20 documents re-materialization; `room-not-found` unchanged |
| R2.10 | Hoist miss: a factory-local `RoomSetWorkingTagsInput` reds the census AND rebuilds per assembly | Medium if missed | Medium — warm-path cost returns | T2.13 hoists; T2.14 updates `HOISTED` + `TOOL_COUNTS` 5→6 + fixture |
| R2.11 | Fused-row hazard in THIS plan | Low | Medium — plan-body/ledger drift | House discipline: one fact per row; per-task D-AR citation; §5 lane order states the (d)-before-(c) dependency |
| R2.12 | SQLite/PG containment drift — the two filter dialects diverge or the PG form regresses to LIKE | Low | Medium — driver-specific read bug | T2.9 §10.5 branch-before-build (R-4); T2.24 PG drift pin (`"@>" in sql and "LIKE" not in sql`); G2.8 PG-branch soak read |
| R2.13 | **Spawn-path coverage drift** — a FUTURE spawn surface bypasses `maybe_auto_join_tree_room`, leaving that Ari outside the room (silent gap; the amendment widened the surface to FIVE hook insertions over 4 files) | Medium | Medium — "zero operator action" silently false for the new path | **Predicate (B5):** on-disk census (verified): `grep -rnE 'spawn_instance\(' daemon --include='*.py'` = 21 non-def refs = 9 classified creation call lines (mappings.py:119; slack/thread_manager.py:219; manager.py:12143, :12285; instance.py:3848, :3857, :4331, :4533, :4745) + 12 documented non-call refs (comments/docstrings/f-strings: config.py:529, :554, :7789; manager.py:12241, :12254, :12262; instance.py:3687, :4198; instance_lifecycle.py:1360, :2198; long_tool_nudge.py:1139, :1174). Separately, `spawn_instance_with_mcp(` = 8 refs = 1 def + 7 funnel callers (routers/instances.py:407; sources/mapper.py:488; utils.py:756; job_feedback_observer.py:4954; job_processor.py:1296, :1402, :1686), all classified. The 15 table rows cover 16 classified call-site lines (row 1 = two branches). Guard: every `spawn_instance(` hit ∈ {9 classified} ∪ {7 funnel callers} ∪ {12 documented non-call refs}; every `\.spawn_instance\(` hit ∈ {9 classified} ∪ {2 documented dot-docstrings (instance.py:4198, instance_lifecycle.py:1360)}; FAILS on a NEW unlisted hit (ARC-7); uncertain sites classify HOOKED, never whitelisted without proof. |
---

## 8. Success criteria

1. All five lanes behave per the amended contract: T2.1-T2.28 landed; every refusal token
   matches decisions T-5 character-for-character (`reserved-room-name`, `invalid-tag`,
   `tag-too-long`, `too-many-tags`, `feature-disabled`, warning reason `unknown-tag` — 6 new
   vocabulary strings, unit = strings); auto-join skip reasons are exception class names
   (`foreign-owned-system-room` the one fixed token).
2. Schema: ONE migration file/version with TWO columns; `chatrooms` executes at 11 columns
   (10 → 11) and `room_messages` at 15 (14 → 15) — unit = columns — with `system_kind`
   physically after `updated_at` and `tags` after `resolution_warnings`; LIVE DOWNs for both
   under `PRECONDITION sqlite>=3.35.0`; no new table; no backfill; base-file pins untouched
   (C-6); TWO PG mirror lines.
3. `KNOWN_TOOL_NAMES` = 272; `ROOM_TOOLS` = 6 verbs; `PRIVILEGED_TOOL_CATEGORIES` = 23
   entries (unchanged); `CATEGORY_MODULES` and `meta.json` byte-unchanged.
4. Ari-only auto-join through the ONE helper at FIVE hook insertions (T2.3 spawn-site
   table: every direct site classified HOOKED or WHITELISTED); non-Ari spawn performs
   ZERO room work; explicit `join_room` byte-identical; reclaim runs on EVERY auto-join
   attempt (terminal/missing only, never live/owner); member_name = short id with NO LLM
   call; the spawn result ALWAYS begins `Successfully spawned instance: <id>` with ≤1
   auto-join line; the marker prevents adoption of a pre-existing user room.
5. Roster carriage adds exactly ONE query per roster read (unit = queries, statement-count
   listener); liveness-gated ("a tag dies with its last live carrier"); render at 3 tags +
   `+N` with member-boundary truncation inside 600 chars.
6. G2.1-G2.9 all green, including the dual-side staged harness (junitxml verdicts,
   per-variable scrubs, explicit boot-sweep pin, PG `@>` branch exercised once); both pack
   node counts re-derived via `--collect-only` and the two `PACKS.md` rows moved (guard
   `test_disk_inflight_detector.py:3671` green).
7. No live promote occurred; the stage-only handoff note exists for phase3.
8. Mint counts: T2.1-T2.28 (28 task ids), G2.1-G2.9 (9 gate ids), R2.1-R2.13 (13 risk ids).

---

## 9. Downstream citation table (task → D-AR id)

| Task | Cites (verbatim basis) |
|---|---|
| T2.1 | D-AR-1, D-AR-6 |
| T2.2 | D-AR-1 |
| T2.3 | D-AR-1, D-AR-6 |
| T2.4 | D-AR-1 |
| T2.5 | D-AR-7 |
| T2.6 | D-AR-7 |
| T2.7 | D-AR-4, D-AR-7 |
| T2.8 | D-AR-4 |
| T2.9 | D-AR-4 |
| T2.10 | D-AR-4, D-AR-6 |
| T2.11 | D-AR-7 |
| T2.12 | D-AR-2 |
| T2.13 | D-AR-2, D-AR-6 |
| T2.14 | D-AR-2, D-AR-8 |
| T2.15 | D-AR-3 |
| T2.16 | D-AR-3, D-AR-4, D-AR-6 |
| T2.17 | D-AR-3 (+ §0.1 re-homing note) |
| T2.18 | D-AR-5, D-AR-6 |
| T2.19 | D-AR-5 |
| T2.20 | D-AR-1, D-AR-6, D-AR-8 |
| T2.21 | D-AR-2, D-AR-6, D-AR-8 |
| T2.22 | D-AR-2, D-AR-8 |
| T2.23 | D-AR-3, D-AR-4, D-AR-6, D-AR-8 |
| T2.24 | D-AR-1, D-AR-4, D-AR-8 |
| T2.25 | D-AR-1, D-AR-5, D-AR-8 |
| T2.26 | D-AR-8 |
| T2.27 | D-AR-1 |
| T2.28 | D-AR-4, D-AR-5 |
| G2.1-G2.5 | D-AR-8 (per-lane gate rows) |
| G2.6 | D-AR-2, D-AR-8 |
| G2.7 | D-AR-7 |
| G2.8 | D-AR-8 |
| G2.9 | D-AR-7 (stage-only), hard constraint 7 |
