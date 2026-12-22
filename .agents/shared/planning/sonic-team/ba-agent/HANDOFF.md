# HANDOFF — ba-agent (sonic lane) — new Business Analyst agent, both teams, front-door routing

Commission: Emperor (Discord 2026-12-21, verbatim) — "Add new BA (business analysis) agent, can work
independently or inside 2 team as a member under leader management." Board `wi-25d0d3c5`.
Addendum #2 (2026-12-21 ~21:20Z) applied: DB surface, repo-file prompt edits, staged-release delivery,
release-slot coordination, ceremony gate.

**Delivery: STAGED RELEASE ONLY — v0.32.121. NO PROMOTE, NO LIVE RESTART** (the front door owns the
ceremony + the nonce). Feature branch `feature/ba-agent`; diff range **`45376a676..feature/ba-agent`**
(base = intake `origin/latest`).

**Re-syncs before the cut** (the FINALIZE rule: `git fetch origin latest` before the push; the tip
moved twice and was merged, never force-pushed): `c4df79491` (docs-only ram-guard runbook advance)
and `f411f1ee6` (ram-guard round-3 text corrections: runbook + HANDOFF + `daemon/config.py` +
`daemon/services/ram_guard/ceiling.py` COMMENTS). Neither moved an `agents/` byte, a pin, or the
baseline, so the regenerated 221-row manifest stays valid — re-proved on the final tip by
`generate_prompt_artifact_baseline.py --check` → `PROMPT-BASELINE: OK — 221`.

**This file is committed BEFORE the tag**, so the staged tip == the pushed tip == `origin/latest`
(the house re-cut trap — a post-stage commit would force a new version). The STAGE receipts
(staged version, tag, binary sha256, both provenance sidecars) ride the lane's RELEASE REPORT to
sonic-leader and the sidecars themselves in the stage tree.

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
  `tests/test_api.py`, `uv.lock` (version 0.32.120 → 0.32.121)
- **Integration (this file)**: `.agents/shared/planning/sonic-team/ba-agent/HANDOFF.md`

## What changed

- **New agent `ba` — "Business Analyst (BA)"** (`agents/ba/`): requirements elicitation + analysis,
  business-process mapping, user stories with acceptance criteria, feasibility / impact / risk
  analysis, stakeholder-ready requirement documents. It ANALYSES and SPECIFIES: never implements
  product code, never fabricates a requirement (unknowns ride the report as open questions).
  Canonical artifact: `requirements.md` under `.agents/shared/planning/<feature>/` (versioned suffix
  on collision — architect precedent).
- **Tools granted**: `filesystem` (read codebase/docs for context + `write_file` to CREATE new
  analysis documents only; `edit_file` DENIED so no existing file can be modified), `explore` as the
  BARE tool name (one knowledge read at intake, no research loop, no knowledge WRITE),
  `todo`, `context`, `self`, `help`, `time`, `pok`, `nest-report` (the two house grant categories;
  `pok` immediately before `nest-report`, `nest-report` LAST). Leaf: `team_members: []`.
  **Deliberately NOT granted**: `chart` category (it carries the charter spawn right — diagrams are
  inline mermaid via the innate chart skill), `question` (a job-dispatched root has no chat surface,
  so the elicitation tool is unreachable; unknowns become open questions in the report),
  `knowledge` (would add the write half), `bash`/`proc` (never executes anything), `instance`
  (leaf), `mcp`/`plane` (no PM/product surface), and **`db`/`ens-db` — see Known risks**.
- **Both teams, under leader management**: `leader.team_members` and `sonic-leader.team_members`
  both END with `"ba"` (append-only, historical rows never reordered; leader meta 1.2.0 → 1.2.1,
  sonic-leader 1.1.2 → 1.1.3). Doctrine: leader gains "Business Analyst Enrichment (Conditional)"
  in the Planning Workflow (when to invoke / dispatch contract / receive contract, mirroring the
  architect block; BA's document becomes the Planner's input); sonic-leader gains rule 13
  (requirements-before-code: a pure-analysis commission dispatches `ba` DIRECTLY, a code commission
  with a requirements gap dispatches `ba` FIRST and passes the document path into the developer's
  commission; open questions go back to the requester; BA never implements, reviews code or
  substitutes for the reviewer/tester verdicts) plus the roster line in its tools note.
- **Front-door routing (independent mode)**: `agents/ari/rule.md` Default Delegation Targets gains
  ONE `ba` row (business analysis → `ba`); `agents/ari/workflow.md` Triage Decision Matrix gains ONE
  business-analysis row that bypasses the mode ladder and routes per Default Delegation Targets.
  Terminology contract preserved: ari `rule.md` still carries EXACTLY ONE "Plane" (the backing
  note), `workflow.md` ZERO (23/23 terminology pins green).
- **Prompt ceremony** (Addendum #2 — ordinary repo-file edits riding the release): the two ari
  prompt rows are re-pinned in `tests/test_chart_image_delivery_e2e.py` (seal rows) in the same
  commit as the ari bytes; `agents/.prompt-artifacts.sha256` was REGENERATED by the house generator
  (`python3 scripts/protection/generate_prompt_artifact_baseline.py --tree .`) — 217 → 221 rows
  (the four new `agents/ba/*` artifacts; the five edited artifacts re-stamped with their new
  bytes). Never hand-merged.
- **Pins re-pointed (same commit as the change, never weakened)**: agent-population counts (pok
  grant, anomaly grant, duty walk), leader roster length 21 → 22, blueprint receiver count 51 → 52,
  sonic agent-defs pack A8 baseline-row count 217 → 221, sonic-leader roster/version/last-member
  assertions, the sonic dedupe rule inventory 1..12 → 1..13.
- **Release**: version 0.32.121 at the four house sites; slot re-resolved at push time
  (`v0.32.120` was already tagged on origin by the blueprint lane → next free = v0.32.121);
  tip pushed to `origin/latest`, tag pushed, release staged. NO promote.

## What is UNTESTED

- **No live daemon boot and no real `ba` instance was ever spawned** — this lane is offline. BA's
  runtime behaviour (tool set as resolved, prompt composition in a live graph) is proven only at the
  registry/composition level by the contract pack, not by an execution.
- **`job_create(agent_id="ba")` was NOT executed.** The front-door dispatch path is proven at the
  resolution level only (`AgentRegistry.discover()` → `ba` present; `get_resolved("ba")` non-None;
  `ToolFilter` round-trips; prompt composition loads); the job service's own agent lookup was not
  driven with a live job.
- **The ari routing row's runtime effect is unverified** — it is a prompt artifact; it becomes
  live only at the promote (front door's ceremony) and needs a real request to exercise.
- **The leader / sonic-leader BA dispatch paths are unverified at runtime** for the same reason.
- **No database access exists for BA to test** — the `db` / `ens-db` grant was deliberately omitted
  (Known risks). BA's DB-backed analysis is therefore not a capability in this release.
- **The full repository pytest suite was NOT run** (fleet RAM saturation + lane scope). What ran:
  a 46-file pin scope on the merged tree (77 failed / 4027 passed / 31 skipped — the failure set is
  the 75-node base-proven list plus 2 base-proven reds outside that capture), the 3
  baseline-reading files (97 passed), and a 13-file FINAL scope on the re-synced tip
  (24 failed / 2345 passed / 31 skipped — all 24 are base-proven). The PG-backed node
  `test_anomaly_report_tool_registration::…::test_the_accept_path_works_on_postgresql` stayed
  base-red (no PG credentials in this environment) — not re-verified against a live PG.
- **The staged release was not promoted and not booted** — no promote, no live restart, by design.
- **Not run at all**: `tests/unit/test_disk_sweep_fence.py` (22 base-red, environment-bound),
  `tests/test_spawn_team_members.py` (21 base-red, stale expectations), the aegis family pack's
  non-registry legs, `tests/services/test_skill_roster_manifest.py` (base-red drift class; BA is
  NOT in `roster.md` — that manifest was left untouched).
- **No ceremony check proves a SEAL row for the edited leader/sonic-leader files** — those files are
  not in the seal map (only the two ari rows are, and those are re-pinned and green).

## Known risks

- **The DB read surface was OMITTED, deliberately** (Addendum #2 item A + board `wi-17f01176`).
  `infra_assets.attributes` holds live infrastructure credentials in cleartext and is readable by
  anything with SELECT. Neither read surface can exclude it: `db_postgres_dml_select`
  (`daemon/tools/db_tools.py`) validates SELECT-only with a KEYWORD guard and NO table denylist,
  and the ensemble databases ARE registered as external connections (`ensemble_prod`, `ensemble_dev`
  are in the `db_connections` registry), so a BA with `db` could SELECT that table. `ens-db`
  (`daemon/tools/ens_db_tools.py`) is the ensemble's own DB, privileged and maintenancer-only, with
  the same exposure plus write tools. Per the instruction, the grant is omitted and reported rather
  than made silently — **the Emperor's call**: (a) a table-denylist in the shared SELECT guard
  (a daemon source change, its own commission), or (b) a BA-scoped read-only PG role with
  `REVOKE SELECT ON infra_assets` plus a dedicated `db_connections` row (operator-side).
  Until then BA analyses documents and code, not live tables.
- **Prompt artifacts ride the release as repo-file edits** (Addendum #2). If a DB `prompt_versions`
  OVERRIDE exists for `agents/ari/rule.md`, `agents/ari/workflow.md`, `agents/leader/workflow.md` or
  `agents/sonic-leader/rule.md`, it wins over the file at runtime (the override store resolves
  selected/approved content before the on-disk fallback). This lane did NOT query the live DB, so
  the existence of such overrides is UNKNOWN.
- **The seal rows and the baseline must move together.** The two ari seal rows are re-pinned in the
  same commit as the ari bytes; a later lane that regenerates the baseline without re-pinning the
  seal hard-reds `test_the_seal_map_is_zero_stale`.
- **The `sonic_agent_defs_unit_test` pack is still RED (static)** on five BASE-PROVEN legs
  (A9 / A12 / A25 / A26 / A27 — the steady-team fence's fixed base range and missing
  sonic-leader workflow literals). This lane's A8 leg (baseline 221/20) is GREEN; the pack's
  self-test matrix stayed fully sensitive (12 counter-mutation legs, all RED as predicted).
- **`tests/unit/test_frontend_lane_agents_fence.py::…::test_lane_diff_touches_no_agents_path` is
  RED** — its fixed lane base (`4bf02c122a`) already contained 53 `agents/` paths at the commission
  base, so ANY later `agents/` edit reds it. Re-scoping `LANE_BASE` belongs to that lane's owner.
- **`tests/unit/test_persona_neutrality.py` is RED** — pre-existing lore hits in `CHANGELOG.md` and
  skill-template files (byte-identical multiset base vs merged).
- **Tool-hazard note**: one coder's `edit_file` with a RELATIVE path wrote into the MAIN checkout
  (`/home/nea/ensemble-src`); it was reverted immediately and the canonical tree was verified to
  carry none of this lane's bytes. Any sibling lane editing by relative path may have written
  outside its worktree.
- **RAM pressure** repeatedly refused bash execs fleet-wide mid-lane (anomaly `816f8fd7`); every
  refused command was retried and no verification step was silently skipped.
- **The stage worktree is left OPEN on purpose** (a release-stage tree is closed by the ceremony
  lane after the promote — `docs/runbooks/stage-tree-lifecycle.md`).

## How to verify

Run in the merged tree (`feature/ba-agent` tip):

```bash
cd <repo> && .venv/bin/python -m pytest tests/unit/agents/test_ba_agent.py -q
bash test/packs/ba_agent_unit_test.sh                      # RESULT: PASS (260 passed, 7 deselected)
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .   # OK — 221
.venv/bin/python -m pytest tests/unit/test_ari_pm_terminology_pins.py \
  tests/unit/test_anomaly_report_duty_prompts.py tests/unit/test_anomaly_report_grant_pins.py \
  tests/unit/test_pok_grant_pins.py tests/unit/test_sonic_leader_agent.py \
  tests/unit/test_maintenancer_agent.py tests/unit/test_blueprint_scope.py -q
git diff --name-only 45376a676..feature/ba-agent
```

Front-door + roster facts to read directly: `agents/ari/rule.md` (Default Delegation Targets row for
`ba`), `agents/ari/workflow.md` (Triage Decision Matrix row), `agents/leader/meta.json` +
`agents/sonic-leader/meta.json` (`"ba"` last on both rosters), `agents/ba/meta.json` (exact grant +
the denials), `agents/ba/rule.md` (duty block last), `tests/unit/agents/test_ba_agent.py` (the
contract + its counter-mutation matrix).

## Bash-raises used

- NONE of the frozen bash rule's explicit-raise kind (no command exceeded the 600 s default, hard
  cap 1800 s).
- Long operations ran as BACKGROUND processes (`proc`), never as blocking bash: the merged-tree
  pytest scopes, both pack wrappers, the frontend build (`_build_frontend.sh`) and the staged
  release (`stage.sh live`). No `--allow-stale-stage` override was used; no
  `scripts/bump-pipeline-floor.sh` was run (the pipeline floor is current at the cut).

## Complexity self-assessment

**medium** — as assessed at plan-open and unchanged by the execution. A pattern-copy agent addition
(5 prompt files + meta) with precedented pin ripples, two one-line roster edits with charter
paragraphs, two ari table rows, a generator-run baseline re-stamp, two seal re-pins, a version bump,
one new pin pack with a self-proven mutation matrix, and a staged release. No daemon code, no
migration, no new tool category, no privilege grant. The one judgement call that could have been
high — the DB read surface — was resolved by OMISSION + precise report (the Emperor's decision),
which kept the commission inside the speed lane.
