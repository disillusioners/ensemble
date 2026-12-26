> **Retraction banner (added by adaptive-fix/C, 2026-12-25).** This is the v1 plan of the retracted design. The mechanical dispatch gate described herein was withdrawn by the Emperor on 2026-12-25 (policy only, carried in the Ari prompts; no mechanical enforcement). The current plan is `plan-v2.md`. Retained verbatim as the dated run record at the superseded tip.

# Adaptive-Team Commission — Implementation Record Plan

**Scope:** documents and stress-tests the three already-merged parts of the adaptive-team commission. Plan only; no implementation. Critical parts flagged `needs council` per the adaptive-reviewer's rule (security, auth, credentials, data loss, schema, release/upgrade pipeline, cross-cutting behaviour).

---

## Part 1 — Retirement fence: expert team is manual-only

### (a) Mechanism (file anchors)
- Single home: `daemon/services/expert_team_fence.py`
  - `EXPERT_TEAM_AGENT_ID = "leader"`, `EXPERT_TEAM_REFUSAL_TOKEN = "expert-team-user-only"`.
  - `canonical_expert_agent_id(agent_id)` resolves through `daemon.registry.resolve_pure_id` so alias/path spellings cannot bypass; raw spelling still fences when registry unavailable.
  - `evaluate_expert_team_dispatch(manager, target_agent_id, caller_agent_id, caller_instance_id, action)` → `None` (allow) or typed `ExpertTeamFenceRefusal`.
  - `expert_team_fence_enabled(manager)` reads managed key `expert_team_fence_enabled` (DB/ENV-ONLY, `config_path=None`, env `EXPERT_TEAM_FENCE_ENABLED`), default **ARMED** (`True`), read per dispatch, fail-closed to ARMED on any read failure.
  - User-origin predicate delegates to house SSOT `daemon.tools.provenance.restart_provenance` (no second definition). Caller identity is factory-closed `current_instance_id`.
- Enforcement (inside the action body, never outer wrapper):
  - `daemon/tools/instance.py` — `spawn_instance` (action `"spawn_instance"`) and `send_message` (action `"send_message"`, covers revive/inject/enqueue paths).
  - `daemon/tools/job_queue.py` — `job_create` (action `"job_create"`) and `job_continue` (action `"job_continue"`, target resolved from the continued job's instance agent id).
  - Refusal rendering: instance tools → `ERROR: <message>` string; job tools → `{"error": ..., "reason": <token>}`.
- F11 job-dispatch chain: `InstanceManager._inherit_provenance_window` mints an INHERITED window on the job-dispatched instance only when the job carries the daemon-minted chain (`chain={"caller_instance_id": ...}`) and the delegating instance holds a live window. Fence consumes that inherited window (choice (b)); no exempt-by-name carve-out, no new trust source.
- Known bound (documented): REST ingress `daemon/routers/jobs_crud.py` creates jobs with `agent_id="leader"` outside this tool layer; `api` source is classified user-origin, so REST is **not** fenced by this module (critical note 257488dc).

### (b) Invariants
1. Target canonicalization: only the expert root `leader` is fenced; `developer`, `sonic-coder`, `project-manager`, `worker`, etc. are never refused (negative lane).
2. A dispatch proceeds iff (fence disarmed) OR (caller instance carries a LIVE direct/inherited user-origin window). Expired/missing/empty caller instance ⇒ refuse.
3. Caller identity is factory-closed `current_instance_id`; never caller-supplied; missing/empty ⇒ no window ⇒ refuse.
4. Override read per dispatch; default ARMED; read failure ⇒ ARMED (fail-closed). DB row wins over env tier.
5. Override-driven ALLOW is audited (WARNING naming token, action, target, caller agent, caller instance, provenance) — never silent.
6. Every refusal is audited (WARNING naming token, caller, target, provenance verdict) and carries the literal token in both `token` and `message`.
7. Enforcement lives inside the action implementation; no second copy of `evaluate_expert_team_dispatch` in call sites; token appears in no prompt artifact under `agents/`.
8. F11 chain is a pointer, not authority: a chain naming an instance with no live window mints nothing; legacy job rows (no chain) mint nothing ⇒ refuse (fail-closed).
9. No exempt-by-name carve-out (a PM caller without a window is refused like any other non-user caller).

### (c) Verification
- `tests/unit/test_expert_team_fence.py` — nine pins: non-user spawn refused; live direct window allows; live inherited window allows; job_create refused without window / allowed with one; job_continue onto leader job refused; send_message to leader instance refused; override OFF re-opens; negative non-expert not refused; refusal originates in the action path (spy + structural wiring assertions + no token in prompt artifacts + single home).
- F11 chain pins in the same file: minted inherited window on job-dispatched instance; fence reads it as authorization; PM spawn allowed under chain; refused without chain; chain buys nothing without a live delegating window.
- Typed-refusal shape pin (`ExpertTeamFenceRefusal` carries token + audit fields).
- Settings census: `tests/test_settings_resolution.py` asserts `MANAGED_KEYS == 46` including `expert_team_fence_enabled` (DB/ENV-ONLY, no Config field).
- Module-surface pins: `daemon/services/expert_team_fence.py` contains `evaluate_expert_team_dispatch` + `restart_provenance`; instance.py/job_queue.py contain `evaluate_expert_team_dispatch` and `action="..."` for all four seams.

### (d) What could break it
- A new dispatch entry point (e.g. a new tool or REST route) that spawns/messages/creates/continues jobs targeting `leader` without consulting the fence — bypasses the gate. `needs council` (cross-cutting behaviour + auth).
- Registry unavailable/alias drift causing `canonical_expert_agent_id` to fall back to raw spelling only — still fences literal `leader`, but a renamed expert root could slip unless registry stays wired.
- Provenance SSOT (`restart_provenance`) change or a new inheritance mechanism introduced elsewhere that mints windows without a live delegating window — would re-open non-user dispatch. `needs council` (auth).
- Managed-key resolver change or a truthy-but-unparseable override value — must keep fail-closed-to-ARMED; a regression could disarm silently.
- REST ingress residual (`jobs_crud.py`) remains unfenced by design; any change to `classify_user_origin` that adds `"api"`-equivalent sources would widen the hole. `needs council` (security).
- Test fixtures that seed `_user_origin_windows` directly could mask a broken mint; pins must exercise the real `_inherit_provenance_window` (they do).

---

## Part 2 — Ari routing change: commissions route to sonic-leader

### (a) Mechanism (file anchors)
- `agents/ari/rule.md` — TASK TRIAGE decision tree and Default Delegation Targets table: project work (any question/exploration/modification) → `sonic-leader` by default (~80–90%); genuinely heavy/high-complexity work or a sonic handover → `leader` (expert team, ~10–20%); non-project skilled → `worker`; trivial/system/ensemble CRUD → direct; PM ops → `project-manager`; BA → `ba`; infra → `gaia`; futurer → `futurer`.
- `agents/ari/workflow.md` — Mode 2 (Project Work Delegation) dispatches `job_create(agent_id="sonic-leader", ...)`; triage matrix row; "Sonic Team (Default) — Expert Team for Genuinely Heavy Work" section (routing by complexity, not paths).
- Sonic handover: when `sonic-leader` raises a HANDOVER REPORT (developer assessed high/extremely-high complexity), Ari re-routes the commission to `leader` so the expert team takes over warm; Ari's front-door judgment sits above the recommendation (may proceed with sonic anyway, recording the original verdict). `needs council` (cross-cutting behaviour).
- Expert team gets no new commission from Ari for ordinary work — only the heavy/handover lane reaches `leader`.

### (b) Invariants
1. Default project commission target is `sonic-leader`, never `leader` or `adaptive-leader`, for ordinary scope.
2. `leader` is reachable from Ari only via the genuinely-heavy/high-complexity lane or a sonic handover report — never as a default.
3. A sonic handover report carries the developer's reasoning, sonic-leader's assessment, and work state; Ari re-routes to `leader` warm (or overrides with original verdict kept visible — never silently downgraded).
4. Ari never spawns instances directly (`instance` tools denied); commissions go through `job_create`/`job_continue` with `watch=True` (no orphan jobs).
5. Seal/hash pins in `tests/unit/agents/test_futurer_agent.py` and `tests/test_chart_image_delivery_e2e.py` protect the routing rows as sealed artifacts; editing them requires re-sealing.

### (c) Verification
- Structural: `agents/ari/rule.md` and `agents/ari/workflow.md` contain the triage rows and default-delegation rows; `test_adaptive_team.py` duty-block pin for adaptive agents; `test_futurer_agent.py` seal rows for `agents/ari/rule.md` and `agents/ari/workflow.md`.
- Hash pins in `tests/test_chart_image_delivery_e2e.py` (ari rule.md / workflow.md re-pinned rows) guard routing-surface edits.
- Team-membership: `_check_team_membership("sonic-leader", ...)` and Ari's own deny of `instance` tools (no direct spawn).

### (d) What could break it
- A future edit that re-adds `leader` as the default project target in `workflow.md` Mode 2 dispatch (currently still shows `agent_id="leader"` in the code-sample block — a live inconsistency with the triage table's `sonic-leader` default). This is a latent drift risk: the sample signature must be reconciled to `sonic-leader`. `needs council` (cross-cutting behaviour).
- Ari's seal rows going stale after any routing edit → red tests; must re-seal deliberately, not silently.
- Handover handling depending on sonic-leader emitting the report shape Ari expects; a change to the report format breaks warm take-over.
- New specialist agents added without a delegation row → Ari has no routing rule → falls through to ambiguous-scope ask.

---

## Part 3 — Three new agents' resolved tool surfaces

### (a) Mechanism (file anchors)
- `agents/adaptive-leader/meta.json`:
  - allow: `instance, filesystem, time, self, help, context, shared_meta_kv, todo, pok, nest-report, job_pause, job_resume`
  - deny: `edit_file, write_file, image_save`
  - team_members: `adaptive-planner, adaptive-reviewer, sonic-developer, sonic-coder, sonic-tester, sonic-reviewer, giter` (7)
  - category-implied backing agents: none of the allowed categories are in `TOOL_REQUIRED_AGENTS` (`daemon/tools/_auth.py`), so the effective spawn set == the 7 declared members. `instance` category does not imply any backing agent.
- `agents/adaptive-planner/meta.json`:
  - allow: `filesystem, time, self, help, context, todo, pok, nest-report, shared_meta_kv`
  - deny: `edit_file, write_file`
  - team_members: `[]` (no spawn surface; no category-implied backing agents)
- `agents/adaptive-reviewer/meta.json`:
  - allow: `instance, council, filesystem, time, self, help, context, todo, pok, nest-report, shared_meta_kv`
  - deny: `edit_file, write_file`
  - team_members: `governor` (also implied by the `council` category via `TOOL_REQUIRED_AGENTS["council"] = ["governor"]` — union, no double-authorization required)
- Resolved surface is computed by `daemon.tools.instance.resolve_tool_filter` against `daemon.tools._tool_registry` categories; census pins in `tests/unit/agents/test_adaptive_team.py`.

### (b) Invariants
1. adaptive-planner has **no** write/exec surface: resolved set must not contain `edit_file`, `write_file`, `bash`, `proc`. Planner writes plans only via hand-off text (no file writes).
2. adaptive-reviewer resolves council tools (`convene_council`, `spawn_councilor`, `clear_councilor_errors`) and has no write/exec surface (`edit_file`, `write_file`, `bash`, `proc` absent).
3. adaptive-leader's resolved team set == exactly the 7 declared members (no implied additions, since none of its categories are in `TOOL_REQUIRED_AGENTS`); must not include `leader`, `developer`, `reviewer`, `planner`, `ari`.
4. adaptive-leader never implements directly: `edit_file`/`write_file`/`image_save` denied; implementation routes through sonic implementers.
5. Duty block is byte-identical and last in each agent's canonical home (`rule.md`/`workflow.md`/`soul.md`/`tools_note.md`), with exactly one `## Reporting Anomalies` section.
6. Loop caps stated in adaptive-leader surface: "2 review cycles" and "one governor/council round" (hard caps: plan↔review max 2 cycles; at most one council round per plan, critical parts only).
7. adaptive-reviewer's `council` allow implies `governor` in the effective team set; governor must remain in `team_members`.

### (c) Verification
- `tests/unit/agents/test_adaptive_team.py`:
  - `test_meta_parses_and_allow_nonempty` (all three).
  - `test_duty_block_byte_identical_and_last` (all three).
  - `test_planner_no_write_exec_surface`.
  - `test_reviewer_council_tools_present`.
  - `test_leader_resolved_team_set` (7 members, exclusions).
  - `test_loop_caps_stated`.
- Category-implied backing agents verified via `daemon.tools._auth.TOOL_REQUIRED_AGENTS` and `_check_team_membership` union logic.

### (d) What could break it
- Widening `tools.allow` for adaptive-planner to include `edit_file`/`write_file`/`bash`/`proc` would violate the plan-only contract; the resolved-surface pin would need to be updated deliberately (and should be refused). `needs council` (cross-cutting behaviour).
- Removing `governor` from adaptive-reviewer's team_members while keeping `council` in allow would still imply governor via the category, but an explicit deny or a `TOOL_REQUIRED_AGENTS` edit could silently drop council capability. `needs council` (auth).
- Adding a new tier-B agent-backed category without an entry in `TOOL_REQUIRED_AGENTS` would require both allow and team_members to be kept in sync manually (regression risk); conversely, adding an implied agent to a category could widen spawn rights unintentionally. `needs council` (auth + cross-cutting).
- Drift between `meta.json` team_members and the implied set (the `test_leader_resolved_team_set` pin catches this for adaptive-leader; reviewers must keep the same discipline for any new adaptive agent).

---

## Cross-cutting critical parts (needs council)
- **Security/auth:** retirement fence predicate, caller-identity closure, F11 chain authority, category-implied spawn rights, REST ingress residual. `needs council`.
- **Cross-cutting behaviour:** Ari's default routing + handover path; adaptive-leader hard caps (2 review cycles, 1 council round); planner no-write surface; reviewer council gating. `needs council`.
- **Schema/release/upgrade pipeline:** managed key `expert_team_fence_enabled` registered as DB/ENV-ONLY managed key (46 managed keys); any addition/removal changes the census pin and requires a ruled registry update. `needs council`.

---

## Verification command (lean)
```
PYTHONPATH=$PWD python -m pytest tests/unit/test_expert_team_fence.py tests/unit/agents/test_adaptive_team.py -v
```
Plus the ari seal/hash pins in `tests/unit/agents/test_futurer_agent.py` and `tests/test_chart_image_delivery_e2e.py` when routing surfaces change.

**End turn.** Plan handed to adaptive-reviewer for cycle-1 review.