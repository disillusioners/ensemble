# HANDOFF — ba-agent (sonic lane) — FIX ROUND 1 — v0.32.123 (supersedes v0.32.121 AND v0.32.122)

Commission: Emperor (Discord 2026-12-21, verbatim) — "Add new BA (business analysis) agent, can work
independently or inside 2 team as a member under leader management." Board `wi-25d0d3c5`.
Addendum #2 (2026-12-21 ~21:20Z) applied: DB surface, repo-file prompt edits, staged-release delivery,
release-slot coordination, ceremony gate.

**Delivery: STAGED RELEASE ONLY — v0.32.123. NO PROMOTE, NO LIVE RESTART** (the front door owns the
ceremony + the nonce). Branch `feature/ba-agent`.
**Diff ranges**: commission `45376a676..feature/ba-agent` · fix delta `7b0a37346..feature/ba-agent`.

**Fix round 1 (the max-1 code re-dispatch, now SPENT).** The one-wave verification returned
`REVIEW: NEEDS-REVISION` (reviewer D1 blocking, D2 wording) + `TEST: PASS`. D1 was REAL: BA's
`"innate_skills": ["todo", "chart"]` made the innate `chart` skill a TOOL GRANT in effect —
`INNATE_SKILL_TOOL_CATEGORIES["chart"] = ["chart"]` (daemon/tools/instance.py:208) is expanded by
`expand_allow_for_innate_skills` (instance.py:217) at loader time (daemon/loader.py:735) and at instance
build (instance.py:8308) → `generate_chart` (daemon/tools/chart_tools.py:785-787) →
`invoke_agent_and_wait(agent_id="charter", …)` (chart_tools.py:931-938) with NO team gate in the tool, and
the injected skill body (agents/_prompt_system/innate-skills/chart/skill.md:3-5) tells the agent to call
`generate_chart()` for process flows. The leaf identity ("I spawn nobody") and the previous handoff's
"chart category deliberately NOT granted" were NOT reproducible from the merged runtime, and the old pin
could not see it (it fed the RAW allow + a fictional stub map `"chart": ["chart_render"]` straight into
`resolve_tool_filter`, bypassing the innate-skill expansion).

**What the fix changed (no `.md` byte moved — the 221-row baseline stays valid, re-proved):**
- `agents/ba/meta.json`: `innate_skills` → `["todo"]`; version `1.0.0` → `1.0.1`.
- `tests/unit/agents/test_ba_agent.py` (49 nodes, 13 mutation legs): the chart ABSENCE REASON now states
  the truth (the category carries the charter spawn right AND the innate `chart` skill IS that grant —
  which is why neither is held; diagrams are inline diagram syntax drawn by the agent itself); the
  fictional stub map is replaced by the registry's REAL category ownership
  (`scan_category_module_sources_by_category()` merged with the live map — `list_tools_by_category()` is
  EMPTY in a unit env, it is populated at instance build; deviation from the brief's literal code,
  anomaly `5f7bac91`); a NEW runtime-path leg `test_runtime_path_no_chart_grant_through_innate_expansion`
  runs `expand_allow_for_innate_skills(allow, innate_skills)` → `resolve_tool_filter(...)` on the REAL
  map and asserts `generate_chart` and every chart-category tool are ABSENT (with a live in-leg positive
  control: re-adding `chart` yields the category); M13 `test_M13_reinstating_the_innate_chart_skill_goes_red`
  re-plants the innate `chart` skill into the in-memory fixture and the runtime-path checker REDs
  (predicted-RED / observed-RED).
- `.agents/tester/PACKS.md`: the `ba_agent_unit_test` row re-worded (no false premise) and the
  `ba-agent-contract` block header counts corrected to (49 nodes) / (13 legs).
- Release: version `0.32.122` at the four house sites (the v0.32.121 tag is NEVER re-cut).

**D2 (non-blocking, wording) — corrected in this handoff:** `edit_file` is DENIED for BA, but
`write_file` stays granted and OVERWRITES an existing file by default (daemon/tools/filesystem.py:2258-2263).
"Create-only" is therefore PROMPT DISCIPLINE (Cardinal 3 / Guideline 7: write only new documents under the
planning dir; versioned suffix on collision), NOT a structural guarantee. The previous handoff overstated it.

**Superseded stages (never promote either):**
- `v0.32.121` was staged from `7b0a37346` BEFORE the fix and carries the D1 defect. Its stage tree
  `/home/nea/ensemble-src-wt-stage-v0.32.121` is G3-protected (detached at the tag + both sidecars) and is
  NOT touched by this lane — the ceremony lane owns its closure; its claim row
  `wt.claim.ba-agent-stage-v032121` carries `release_version=v0.32.121` / `stage_tag=v0.32.121` for that close.
- `v0.32.122` was tagged and pushed at `2ac4002ba` (the first fix-round cut) but the stage REFUSED with
  exit 78 `non-tip-tree`: the ram-guard lane landed on `origin/latest` (`04337ad8d`) between the push and the
  stage, so the tagged commit was no longer the integration tip. A pushed tag is NEVER re-cut → the release
  re-cut as v0.32.123 from the re-synced tip. NO `releases/v0.32.122/` payload exists (the L1 guard fires
  before any build/assembly). Its tree `/home/nea/ensemble-src-wt-stage-v0.32.122` carries only the FE
  sidecar (glob-protected class; left in place, claim row `wt.claim.ba-agent-stage-v032122` reports it).

**Re-syncs before each cut** (FINALIZE rule; never force-pushed): `c4df79491`, `f411f1ee6` (ram-guard
runbook/HANDOFF + two comment-only daemon files) before the first cut; `49ec0ae1b` (ram-guard HANDOFF
round-3, docs-only) before the first fix cut; `04337ad8d` (ram-guard round-4: runbook/HANDOFF + comment-only
`daemon/config.py` description + `daemon/services/ram_guard/ceiling.py` comments) before the v0.32.123 re-cut.
None moved an `agents/` byte, a pin, or the baseline.

**This file is committed BEFORE the tag**, so the staged tip == the pushed tip == `origin/latest`. The STAGE
receipts (binary sha256, both sidecars, manifest fields) ride the lane's RELEASE REPORT to sonic-leader and
the sidecars in the stage tree.

## Files touched across modules

- **Module 1 — `feature/ba-agent-m1` @ c8bb47196**: `agents/ba/meta.json`, `agents/ba/soul.md`,
  `agents/ba/rule.md`, `agents/ba/workflow.md`, `agents/ba/tools_note.md`, `docs/agents.md`,
  `tests/unit/test_pok_grant_pins.py`, `tests/unit/test_anomaly_report_grant_pins.py`,
  `tests/unit/test_anomaly_report_duty_prompts.py`, `tests/unit/agents/test_aegis_security_family.py`
- **Module 2 — `feature/ba-agent-m2` @ caabdf8ba**: `agents/leader/meta.json`,
  `agents/leader/workflow.md`, `agents/sonic-leader/meta.json`, `agents/sonic-leader/rule.md`,
  `agents/sonic-leader/tools_note.md`, `test/packs/sonic_agent_defs_checks.py`,
  `tests/unit/test_sonic_leader_agent.py`, `tests/unit/test_sonic_leader_dedupe_pins.py`
- **Module 2b (revision bounce) — `feature/ba-agent-m2b` @ b0959d67d**:
  `test/packs/sonic_agent_defs_checks.py` (A8 baseline-row count 217 → 221)
- **Module 3 — `feature/ba-agent-m3` @ af0a91c9b**: `agents/ari/rule.md`, `agents/ari/workflow.md`,
  `tests/test_chart_image_delivery_e2e.py` (the two `agents/ari/*` seal rows)
- **Module 4 — `feature/ba-agent-m4` @ 1c1a308b2** (baseline regen `cd8f5fac5`):
  `agents/.prompt-artifacts.sha256`, `tests/unit/test_maintenancer_agent.py`,
  `tests/unit/test_blueprint_scope.py`, `tests/unit/agents/test_ba_agent.py` (NEW),
  `test/packs/ba_agent_unit_test.sh` (NEW), `.agents/tester/PACKS.md` (one registry row)
- **Module 5 — `feature/ba-agent-bump` @ 11ee583f7**: `pyproject.toml`, `daemon/__init__.py`,
  `tests/test_api.py`, `uv.lock` (0.32.120 → 0.32.121, the superseded cut)
- **Module 6 (FIX ROUND) — `feature/ba-agent-m6-fix` @ cc46d2d18**: `agents/ba/meta.json`
  (`innate_skills` → `["todo"]`, 1.0.1), `tests/unit/agents/test_ba_agent.py` (runtime-path leg + M13 +
  real category map + truthful absence reason), `.agents/tester/PACKS.md` (the BA row's text)
- **Module 7 (fix-round release, SUPERSEDED) — `feature/ba-agent-m7-bump` @ 88c27f713**:
  `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` (0.32.121 → 0.32.122),
  `.agents/tester/PACKS.md` (block header counts 47/12 → 49/13)
- **Module 8 (re-cut release) — `feature/ba-agent-m8-bump` @ ecfcb78ba**: `pyproject.toml`,
  `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` (0.32.122 → 0.32.123)
- **Integration (this file)**: `.agents/shared/planning/sonic-team/ba-agent/HANDOFF.md`

## What changed

- **New agent `ba` — "Business Analyst (BA)"** (`agents/ba/`, meta 1.0.1): requirements elicitation +
  analysis, business-process mapping, user stories with acceptance criteria, feasibility / impact / risk
  analysis, stakeholder-ready requirement documents. It ANALYSES and SPECIFIES: never implements product
  code, never fabricates a requirement (unknowns ride the report as open questions). Canonical artifact:
  `requirements.md` under `.agents/shared/planning/<feature>/` (versioned suffix on collision).
- **Tools granted**: `filesystem` (read for context + `write_file` to create documents — see the D2
  correction above: create-only is discipline, `write_file` overwrites by default; `edit_file` DENIED),
  `explore` as the BARE tool name (one knowledge read at intake, no research loop, no knowledge WRITE),
  `todo`, `context`, `self`, `help`, `time`, `pok`, `nest-report` (`pok` immediately before `nest-report`,
  `nest-report` LAST). Innate skills: `["todo"]` ONLY. Leaf: `team_members: []`.
  **Deliberately NOT granted** (each pinned with its reason in the contract pack, on the REAL category map
  and through the REAL innate-skill expansion): `chart` (carries the charter spawn right — and the innate
  `chart` skill IS that grant, which is why the skill is withheld too; diagrams are inline diagram syntax
  drawn by the agent), `question` (unreachable for a job-dispatched root), `knowledge` (the write half),
  `bash`/`proc`, `instance`, `mcp`/`plane`, and **`db`/`ens-db` — see Known risks**.
- **Both teams, under leader management**: `leader.team_members` and `sonic-leader.team_members` both END
  with `"ba"` (append-only; leader meta 1.2.1, sonic-leader 1.1.3). Leader: "Business Analyst Enrichment
  (Conditional)" in the Planning Workflow (when / dispatch / receive; BA's document becomes the Planner's
  input). Sonic-leader: rule 13 (pure-analysis commission → `ba` DIRECTLY; code commission with a
  requirements gap → `ba` FIRST, document path into the developer's commission; open questions go back to
  the requester; BA never implements / reviews code / substitutes for verdicts) + the roster line in its
  tools note.
- **Front-door routing (independent mode)**: `agents/ari/rule.md` Default Delegation Targets gains ONE `ba`
  row; `agents/ari/workflow.md` Triage Decision Matrix gains ONE business-analysis row (bypasses the mode
  ladder). Terminology contract preserved (ari `rule.md` exactly ONE "Plane", `workflow.md` ZERO).
- **Prompt ceremony** (Addendum #2 — ordinary repo-file edits riding the release): two ari seal rows
  re-pinned in `tests/test_chart_image_delivery_e2e.py` in the same commit as the ari bytes;
  `agents/.prompt-artifacts.sha256` REGENERATED by the house generator — 217 → 221 rows (unchanged by the
  fix round: no `.md` byte moved; `--check` → `PROMPT-BASELINE: OK — 221` on the fix tip).
- **Pins re-pointed (same commit as the change, never weakened)**: agent-population counts, leader roster
  length 21 → 22, blueprint receiver count 51 → 52, sonic pack A8 baseline count 217 → 221, sonic-leader
  roster/version/last-member assertions, sonic dedupe rule inventory 1..13; the BA contract pack re-pinned
  to `["todo"]` / 1.0.1 with the runtime-path leg + M13.
- **Release**: `0.32.123` at the four house sites; slot resolved at push time (`git ls-remote --tags origin`
  showed v0.32.120 blueprint + v0.32.121 + v0.32.122 → next free = v0.32.123); tip pushed to `origin/latest`
  FIRST, annotated tag pushed, release staged back-to-back. NO promote.

## What is UNTESTED

- **No live daemon boot and no real `ba` instance was ever spawned** — this lane is offline. The D1 grant
  proof is at the RESOLUTION SEAM (`expand_allow_for_innate_skills` + `resolve_tool_filter` against the
  registry's category ownership), not a booted instance; the loader-time expansion (daemon/loader.py:735)
  and the instance-build expansion (instance.py:8308) were read, not executed.
- **`job_create(agent_id="ba")` was NOT executed** — front-door dispatch is proven at the resolution level
  only (`AgentRegistry.discover()` → `ba`; `get_resolved("ba")`; `ToolFilter` round-trip; prompt
  composition loads).
- **The ari routing row's and the leaders' BA dispatch paths' runtime effect is unverified** — prompt
  artifacts; live only after the promote, and they need a real request.
- **No database access exists for BA to test** — the `db` / `ens-db` grant was deliberately omitted.
- **The full repository pytest suite was NOT run** (fleet RAM saturation + lane scope). Measured: the
  46-file pin scope at the first cut (77 failed / 4027 passed / 31 skipped — the 75-node base-proven list
  + 2 base-proven reds outside it), the 13-file final scope (24 failed, all base-proven), and for the FIX
  DELTA: `tests/test_api.py` + `tests/test_innate_skills_refactoring.py` at the fix base `49ec0ae1b` vs the
  fix tip — base 12 failed (11 DB/event-loop-bound `test_api.py` nodes + `test_find_skill_checks_innate_first`)
  → tip 11 failed: **net-new reds = 0, and the fix turned one base-red GREEN** (`test_find_skill_checks_innate_first`,
  which had listed 14 chart-skill agents and found a 15th in BA).
- **The staged release was not promoted and not booted** — by design.
- **Not run at all**: `tests/unit/test_disk_sweep_fence.py` (22 base-red), `tests/test_spawn_team_members.py`
  (21 base-red), the aegis family pack's non-registry legs, `tests/services/test_skill_roster_manifest.py`
  (base-red drift; BA is not in `roster.md`), the full `tests/test_api.py` beyond the version node + the
  failure-set comparison above, `uv lock --check`.
- **No ceremony check proves a SEAL row for the edited leader/sonic-leader files** — not in the seal map.

## Known risks

- **The DB read surface was OMITTED, deliberately** (Addendum #2 item A + board `wi-17f01176`).
  `infra_assets.attributes` holds live infrastructure credentials in cleartext, readable by anything with
  SELECT. Neither read surface can exclude it: `db_postgres_dml_select` (daemon/tools/db_tools.py) is a
  keyword SELECT guard with NO table denylist, and `ensemble_prod`/`ensemble_dev` ARE registered external
  connections; `ens-db` (daemon/tools/ens_db_tools.py) is the ensemble's own DB, privileged and
  maintenancer-only, with the same exposure plus write tools. Reported, not granted silently — **the
  Emperor's call**: (a) a table-denylist in the shared SELECT guard (daemon source change, own commission),
  or (b) a BA-scoped read-only PG role with `REVOKE SELECT ON infra_assets` + a dedicated `db_connections`
  row (operator-side). Until then BA analyses documents and code, not live tables.
- **D1 class — innate skills are grants.** `INNATE_SKILL_TOOL_CATEGORIES` (instance.py:208) maps `chart`,
  `todo`, `dynamic-skill`, `skill-evolution`, `question` to tool categories that are APPENDED to the allow
  list at load and at instance build. Any future agent author who adds an innate skill for its PROSE is
  granting a tool surface; the BA pack now pins the effective (post-expansion) surface through the real
  expansion + the real category map, with M13 as the tripwire — copy that pattern for the next agent.
- **D2 — `write_file` overwrites.** BA's "create-only" document discipline is prompt-level (Cardinal 3 /
  Guideline 7); `edit_file` is the only structural denial. A future hardening would be a write-scope
  mechanism (none exists today — `read_scope` has no write twin).
- **Prompt artifacts ride the release as repo-file edits** (Addendum #2). If a DB `prompt_versions` OVERRIDE
  exists for `agents/ari/rule.md`, `agents/ari/workflow.md`, `agents/leader/workflow.md` or
  `agents/sonic-leader/rule.md`, it wins over the file at runtime. This lane did NOT query the live DB.
- **The superseded v0.32.121 stage** (`releases/v0.32.121/`, tree `ensemble-src-wt-stage-v0.32.121`,
  claim row `wt.claim.ba-agent-stage-v032121`) carries the D1 defect — NEVER promote it; the ceremony lane
  closes its tree after the v0.32.122 promote.
- **The seal rows and the baseline must move together** — a later baseline regen without the ari seal
  re-pin hard-reds `test_the_seal_map_is_zero_stale`.
- **The `sonic_agent_defs_unit_test` pack is RED (static)** on five BASE-PROVEN legs (A9 / A12 / A25 / A26 /
  A27); A8 green; its self-test matrix fully sensitive. `tests/unit/test_frontend_lane_agents_fence.py`
  (fixed lane base already contained 53 `agents/` paths) and `tests/unit/test_persona_neutrality.py`
  (CHANGELOG lore hits) are base-proven reds outside this lane.
- **`list_tools_by_category()` is EMPTY in a unit env** (populated at instance build) — a unit pin that
  trusts it alone is vacuous; the BA pack merges the registry's AST scan instead (anomaly `5f7bac91`).
- **Tool-hazard note**: one coder's `edit_file` with a RELATIVE path wrote into the MAIN checkout; reverted,
  canonical tree verified clean of this lane's bytes.
- **RAM pressure** refused bash execs fleet-wide throughout (anomaly `816f8fd7`); the FE build needed
  `NODE_OPTIONS=--max-old-space-size=1100` to survive the exec RAM cap; the stage's `rollback_safe`
  derivation refuses on the whole-corpus DDL scan and needs the explicit `ENSEMBLE_ROLLBACK_SAFE=1` backed
  by a proven EMPTY migration delta (`git diff --name-only <prev-tag>..<tag> -- daemon/migrations/` = 0).
- **Tip-identity race (it burned a slot this round).** `stage.sh`'s L1 guard requires the staged tree's
  HEAD == `origin/latest`. Another lane landing between the push and the stage makes the just-pushed tag
  non-tip → exit 78, and since a pushed tag is never re-cut, the only remedy is a re-sync + re-cut at the
  NEXT slot (v0.32.122 was lost exactly this way). Push and stage back-to-back; nothing else removes the race.
- **The FE build under the exec RAM ceiling** survives only with the esbuild worker pool bounded
  (`taskset -c 0-3` on this 16-CPU host) plus `NODE_OPTIONS=--max-old-space-size=1024` — two earlier
  attempts were cgroup-OOM-killed at "Building…" (ceiling 2399 MiB, summed-RSS over-counts shared pages).
- **The new stage worktree is left OPEN on purpose** (closed by the ceremony lane after the promote); the
  superseded `ensemble-src-wt-stage-v0.32.122` tree (FE sidecar only, no payload) is reported, not removed.

## How to verify

Run in the merged tree (`feature/ba-agent` tip):

```bash
cd <repo> && PYTHONPATH="$PWD" .venv/bin/python -m pytest tests/unit/agents/test_ba_agent.py -q      # 49 nodes incl. runtime-path + M13
bash test/packs/ba_agent_unit_test.sh                       # RESULT: PASS (262 passed, 7 deselected)
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .    # OK — 221
.venv/bin/python -m pytest tests/unit/test_ari_pm_terminology_pins.py tests/unit/test_sonic_leader_agent.py \
  tests/unit/test_anomaly_report_duty_prompts.py tests/unit/test_anomaly_report_grant_pins.py -q
.venv/bin/python -c "import json;from daemon.tools.instance import expand_allow_for_innate_skills as e;m=json.load(open('agents/ba/meta.json'));print(e(m['tools']['allow'],m['innate_skills']))"   # no 'chart'
git diff --name-only 7b0a37346..feature/ba-agent             # the fix delta: meta.json, test_ba_agent.py, PACKS.md, 4 version sites, this file
```

Read directly: `agents/ba/meta.json` (`innate_skills: ["todo"]`, version 1.0.1), the chart absence reason
and `test_runtime_path_no_chart_grant_through_innate_expansion` / `test_M13_…` in
`tests/unit/agents/test_ba_agent.py`, `agents/ari/rule.md` (the `ba` delegation row), both leader metas
(`"ba"` last).

## Bash-raises used

- NONE of the frozen bash rule's explicit-raise kind. Long operations ran as BACKGROUND processes (`proc`)
  or under the bash tool's own unit with the tool's computed MemoryMax: the pytest scopes, both pack
  wrappers, the FE build (`_build_frontend.sh`) and `stage.sh live`. No `--allow-stale-stage`; no
  `scripts/bump-pipeline-floor.sh` (the floor is current; the stage validated the floor/stamp pair).

## Complexity self-assessment

**medium** — as assessed at plan-open and unchanged by the fix round. The fix round was a one-file grant
correction (`meta.json`) plus a re-aimed pin (real expansion + real category map + M13) and a release
re-cut (twice — the second forced by the tip-identity race); no `.md` artifact changed. The one judgement call that could have been high — the DB read surface —
was resolved by OMISSION + precise report (the Emperor's decision).
