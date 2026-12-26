# HANDOFF — adaptive-builders-split (FROZEN [sonic-handoff-v2])

Commission: give the adaptive team its OWN builders as COPIES of the four sonic lanes
(Emperor, Discord 2026-12-26 ~12:1xZ: *"split adaptive builders: i want you copy, don't reuse
(although they will the same right now), this give us room for future update"*), plus Addendum A
(*"use the name adaptive-plan-reviewer if they using for the plan"*), plus the front-door change
*"change adaptive-planner use agentic"*.

Branches `feature/adaptive-builders-split` (wave 1) → `feature/adaptive-comment-residue` (wave 2,
Addendum B + C) · wave-1 merged_onto `72797808e680c223600c26e8a96e4efe0fdb6a39` (= `origin/latest` at
that push; the concurrent REPAIR lane had not moved the trunk) · wave-1 tip
`8c056ffef9fc47f522755b1c4e0102c595dd9e7d` · **wave-2 merged_onto `8c056ffef9fc47f522755b1c4e0102c595dd9e7d`**
(= `origin/latest` when wave 2 started; `git fetch origin latest` + `git ls-remote --heads origin latest`
re-confirmed it unmoved) · **tip = the commit that carries THIS HANDOFF** (wave-2 parity/comment commits:
`a43ff514f` Addendum B + C, `75363408c` the discriminating pre-flight pin) · verification range
`72797808e..<tip>`. NO release tag, NO stage, NO promote (fence).
**Wave 3 (the commission's ONE fix attempt — reviewer `REVIEW: NEEDS-REVISION`, tester `TEST: PASS`):** merged_onto
`327c85243bf49224e8cb126185e1aeeac31975b9` (= `origin/latest` when the fix wave started; `git fetch` +
`ls-remote` re-confirmed the trunk unmoved) · fix commits `27609986b` (A30 counter-mutation legs + the two
comment ledgers) and the HANDOFF commit that carries this file · verification range `72797808e..<tip>`.`

**READ THE HANDOFF WITHOUT A WORKTREE** (the canonical checkout sits on a maintenance branch and the task
worktree is closed by the Close Gate): `git -C /home/nea/ensemble-src show <tip>:.agents/shared/planning/sonic-team/adaptive-builders-split/HANDOFF.md`

Modules (disjoint file sets, merged `--no-ff` in dependency order): M1 `adaptive-agents` (slot 1) →
M2 `adaptive-pins` (slot 2) → M3 `adaptive-docs` (slot 3) → M2b `adaptive-pins` bounce fix (slot 2b).

## Files touched across modules

Union at the FINAL tip: **56 files** (`git diff --name-only 72797808e..<tip>`, measured) = wave 1's 49
(48 source/test files + this HANDOFF) + wave 2's 9 (`git diff --name-only 8c056ffef..<tip>`), two of which
re-touch wave-1 files (the pack + the aegis test) and seven of which are new. The wave-2 diff against its
own base is 9 files + this HANDOFF (10).

- **M1 adaptive-agents** (`agents/**` only) — **34 files** (20 new + 5 renamed + 4 leader + 4 planner + 1 baseline): `agents/adaptive-developer/{meta.json,rule.md,soul.md,tools_note.md,workflow.md}` (NEW), `agents/adaptive-coder/{…}` (NEW), `agents/adaptive-tester/{…}` (NEW), `agents/adaptive-code-reviewer/{…}` (NEW), `agents/adaptive-reviewer/*` → `agents/adaptive-plan-reviewer/*` (git-tracked rename, 5 files), `agents/adaptive-leader/{meta.json,rule.md,tools_note.md,workflow.md}`, `agents/adaptive-planner/{meta.json,rule.md,soul.md,workflow.md}`, `agents/.prompt-artifacts.sha256` (re-stamped by the HOUSE generator in the SAME commit).
- **M2 adaptive-pins** (8 files) — `tests/unit/agents/test_adaptive_team.py`, `test/packs/sonic_agent_defs_checks.py`, `tests/unit/test_anomaly_report_duty_prompts.py`, `tests/unit/test_anomaly_report_grant_pins.py`, `tests/unit/test_pok_grant_pins.py`, `tests/unit/agents/test_aegis_security_family.py`, `tests/unit/tools/test_job_tool_resolution_loss.py`, `.agents/tester/PACKS.md`.
- **M2b adaptive-pins bounce fix** (5 files) — `tests/unit/test_anomaly_report_duty_prompts.py`, `tests/unit/agents/test_futurer_agent.py`, `tests/unit/agents/test_ba_agent.py`, `tests/unit/test_snapshot_agent_spaces.py`, `tests/unit/tools/test_snapshot_tools.py`.
- **M3 adaptive-docs** (2 files) — `docs/guidelines/guideline-three-team-routing.md`, `.agents/shared/planning/sonic-team/adaptive-team/HANDOFF.md` (APPEND-ONLY truth section).
- **Wave 2 (Addendum B + Addendum C parity)** — 9 source/test files + this HANDOFF:
  `config.yaml` (+4 pre-flight agents) · `daemon/config.py` (the `sonic_preflight.agents` default_factory, same nine in the same order) · `daemon/services/sonic_preflight.py` (the RUNTIME FALLBACK literal in `is_preflight_agent`, same nine) · `daemon/services/pok_injection.py` (`DEFAULT_AUDIENCE_SETS` + its two prose restatements) · `daemon/tools/pok.py` (the `pok_upsert._full_doc_` audience bullet — the model-facing slim `__doc__` was NOT touched) · `test/packs/sonic_agent_defs_checks.py` (the `EXPECTED_POK_AUDIENCE` pin + the Addendum B comment) · `tests/unit/agents/test_aegis_security_family.py` (the Addendum B comment) · `tests/unit/services/test_pok_injection_unit.py` (4 new POK audience parity tests) · `tests/unit/services/test_sonic_preflight_agents_parity.py` (NEW: the discriminating shipped-pre-flight-set pin).

Nothing else: `daemon/**`, `config.yaml`, `scripts/**`, `agents/ari/**`, `agents/project-manager/**`,
`agents/leader/**`, `agents/sonic-*/**` are untouched (proved below).

## What changed

1. **Four builder COPIES** (identity-only difference; byte-copy of each source modulo the normalised token map): `adaptive-developer` ← `sonic-developer` (model agentic, team_members `["adaptive-coder","giter"]`), `adaptive-coder` ← `sonic-coder` (coding), `adaptive-tester` ← `sonic-tester` (coding), `adaptive-code-reviewer` ← `sonic-reviewer` (agentic). Same tools allow/deny, innate_skills, `skill_injection`, `no_force_explore`, `recursion_limit_multiplier` (7 on the developer copy), `snapshot_enabled` (tester + code-reviewer), `context_injection`, `default_queue`, icon, colour, version.
2. **Plan-reviewer rename** — `git mv agents/adaptive-reviewer agents/adaptive-plan-reviewer`; id/name/description/titles renamed; behaviour identical (tools allow/deny, team_members `["governor"]`, llm_model agentic). The copied CODE reviewer is `adaptive-code-reviewer`.
3. **adaptive-leader re-pointed** — team_members is exactly 21, in order: `adaptive-planner, adaptive-plan-reviewer, adaptive-developer, adaptive-coder, adaptive-tester, adaptive-code-reviewer, giter, devops, maintenancer, ba, futurer, explorer, worker, wanderer, kb-writer, architect, approver, tester, tidier, governor, aegis`; its prose now says "the adaptive implementers" / "adaptive-tester" / "adaptive-plan-reviewer" where it named the sonic lanes. **Recorded decision:** the three "sonic handover reports" mentions (`adaptive-leader/soul.md:7`, `adaptive-leader/meta.json:4`, `adaptive-leader/rule.md:13`) STAY "sonic" — that is the SONIC TEAM's handover INTO adaptive-leader (the sonic team is unchanged); they are not builder-lane references.
4. **adaptive-planner `llm_model` coding → agentic** (that one field only) + its cross-references to `adaptive-plan-reviewer`.
5. **Prompt-artifact baseline re-stamped** by `scripts/protection/generate_prompt_artifact_baseline.py` (house generator, venv-free) in the same commit: **233 → 249 rows** (+4 dirs × 4 depth-2 `.md`; the `adaptive-reviewer` rows become `adaptive-plan-reviewer` rows). `--check` exits 0.
6. **Pins re-pinned** (values only, no gate weakened): duty walk 59→63 / 57→61 · anomaly-report explicit grants 57→61 · pok explicit grants 56→60 · meta-bearing dirs 59→63 (×3 files) · job/mission zero-count 52→56 · job census dirs 59→63 · baseline rows 233→249 (×4 files) · adaptive-leader frozen 21-list · `ADAPTIVE_AGENTS` → `adaptive-plan-reviewer` · snapshot-enabled agent set → the 11 true entries (×2 files) · NEW model pin for `adaptive-planner` / `adaptive-plan-reviewer` == `agentic`.
7. **New A30 TWIN group** in `test/packs/sonic_agent_defs_checks.py` — applies the house agent-definition CONTRACT to the four copies (meta parses, allow non-empty, `nest-report` last, `pok` immediately before it, llm_model in the allowed set, duty block byte-identical and last). Deliberately NOT a copy-vs-source equality pin: the copies must stay free to diverge.
8. **`.agents/tester/PACKS.md`** — the adaptive-team block updated (planner is agentic; reviewer renamed) and a new NEWEST-FIRST block registers the four new agents + the census.
9. **Wave 3 (fix attempt) — the pack's A30 assertion now HAS counter-mutation legs.** The reviewer's blocking
   defect: A30 (`a30_twin_copies`) was registered in `ASSERTIONS` but had NO leg in `_mutation_legs()` — the only
   one of 28 assertions without one, which made the pack's `--self-test` contract (every assertion proven RED under
   a planted mutation; a GREEN leg is a FAIL, never a skip) vacuous for A30. Fix in `27609986b`: two legs added on
   the self-test's own synthetic TWIN fixture — `A30-twin-drop-pok` (drops `pok` from one twin's `tools.allow` so
   `nest-report` is no longer immediately preceded by it → A30 raises "'pok' must immediately precede 'nest-report'")
   and `A30-twin-corrupt-duty-block` (appends trailing text to one twin's `rule.md` → A30 raises "duty block must be
   byte-identical and last"). Both proven RED by `--self-test`; the negative demonstration below proves they are
   A30's own. The same commit added the two dated comment-ledger lines (233 → 249) above `EXPECTED_BASELINE_ROWS`
   in `test/packs/sonic_agent_defs_checks.py` and `tests/unit/agents/test_aegis_security_family.py` (comments only).
10. **Docs** — `docs/guidelines/guideline-three-team-routing.md`: the 21-member bench list rewritten to the new roster + a dated 2026-12-26 roster-update note (copies identical by construction, free to diverge later). `.agents/shared/planning/sonic-team/adaptive-team/HANDOFF.md`: APPEND-ONLY dated "ROSTER UPDATE — 2026-12-26" section that explicitly supersedes earlier roster statements. **No dated history record was rewritten** (plan-v1/v2, loop-rerun, PROOF-PLAN-REVIEW-LOOP, verdict-cycle1/2, DISPATCHER-MAP, decisions.md, CHANGELOG, releases/ — byte-identical).

### Normalised token list (the identity proof's contract)

Global (all four copies, in this order): `sonic-developer→adaptive-developer` · `sonic-coder→adaptive-coder` · `sonic-tester→adaptive-tester` · `sonic-reviewer→adaptive-code-reviewer` · `sonic-leader→adaptive-leader` · `Sonic Developer→Adaptive Developer` · `Sonic Coder→Adaptive Coder` · `Sonic Tester→Adaptive Tester` · `Sonic Reviewer→Adaptive Code Reviewer` · `the sonic lane→the adaptive lane` · `sonic work→adaptive work` · `A sonic commission→An adaptive commission`.
Per pair the DESCRIPTION is its own named token: `adaptive-developer` "Adaptive planning/integration layer — …" · `adaptive-coder` "Adaptive one-shot module executor — …" · `adaptive-tester` "Adaptive integration test leaf — …" · `adaptive-code-reviewer` "Adaptive read-only integration reviewer — …" · rename pair `adaptive-reviewer→adaptive-plan-reviewer`, `Adaptive Reviewer→Adaptive Plan Reviewer`, description "Adaptive-team reviewer — …" → "Adaptive-team plan reviewer — …".

**Kept VERBATIM on purpose** (house contract vocabulary — renaming them would break "everything outside the token list is byte-identical" and detach the copies from the contracts they serve): `[sonic-bash-rule-v1]`, `[sonic-module-brief-v2]`, `[sonic-module-report-v2]`, `[sonic-merge-strategy-v1]`, `[sonic-handoff-v2]`, `SONIC-MODULE-BRIEF`, `SONIC-INTEGRATION:`, `SONIC-VERDICT:`, the path `.agents/shared/planning/sonic-team/<task>/HANDOFF.md`, `.agents/tester/RESULTS/sonic-…`, the PACKS.md `sonic` tag.

## What is UNTESTED

- **No live daemon was booted and no live change was made** (commission fence). Boot-time registry discovery of the copies, a real spawn of an adaptive copy and the DB-versioned prompt path were NOT exercised at runtime — the proofs here are static / resolved-surface only.
- **The fresh reviewer + fresh tester legs are the leader's leg** — this lane ships the evidence they consume; it does not substitute for them.
- **The identity proof and the resolved-surface proof are recorded artifacts, not permanent pins** (deliberate: a permanent copy-vs-source test would freeze the divergence the Emperor asked for). They live outside the repo (`/home/nea/.ens-scratch/adaptive-proof/`) and their output is pasted below; they are NOT re-runnable from the committed tree.
- **No new pack script was registered** for this lane. The PACKS.md block registers the census and the pins; the identity proof is a recorded artifact by design.
- **NO LIVE BOOT — the pre-flight config change reaches the daemon by CODE READING ONLY.** `config.yaml` is
  read at BOOT by `load_config` (`daemon/config.py:11627-11628` passes the `sonic_preflight` block into the
  model) → `SonicPreflightConfig.agents` (`daemon/config.py:9154-9165`); the ENV tier
  `ENSEMBLE_SONIC_PREFLIGHT_AGENTS` WINS over the yaml tier (env prefix `daemon/config.py:9126`, precedence
  `(env_settings, dotenv_settings, file_secret_settings, init_settings)` in
  `SonicPreflightConfig.settings_customise_sources`, `daemon/config.py:9129-9152`); the DB settings store does
  NOT reach this section (no `sonic_preflight` in `daemon/services/settings_service.py` / `daemon/routers/settings.py`);
  and the yaml tier is a **BOOT-TIME SNAPSHOT with NO hot-reload path** (`daemon/services/settings_service.py:90-92`)
  → the change lands at the **next daemon restart**. Spawn-path consumer: `daemon/services/instance_lifecycle.py:2284`
  → `daemon/services/sonic_preflight.py:405-425`. The same applies to the POK audience sets (code constants read
  in-process; the registry and POK sets are import-time/boot-time objects).
- `test/packs/sonic_agent_defs_checks.py --static` stays RED on its five base-red legs (A9/A12/A25/A26/A27 — Known risks); the new A30 leg is GREEN.
- `tests/unit/agents/test_aegis_security_family.py::TestWorkerUntouched::test_worker_untouched` shells out to `git diff` — it is RED in a disposable `git archive` copy (no `.git`) and GREEN in a real git tree. The base numbers below are measured in a real git clone, so the two environments are never mixed.

## Known risks

1. **What a RUNNING daemon does with the old id `adaptive-reviewer` after the cut** (file:line evidence, read-only — `daemon/` was NOT touched by this lane):
   - (a) **Boot / agent scan** — `daemon/registry.py:872` `discover()` is a boot-time directory scan of `agents/*`; a dir with no `meta.json` is skipped with a warning (`daemon/registry.py:899`). A REMOVED `agents/adaptive-reviewer/` therefore never registers: `get_resolved()` → None (`daemon/registry.py:1097`), `resolve_to_id()` → None (`:1145`). The registry is an import-time singleton → the new roster appears on the next daemon RESTART, never in-process.
   - (b) **`spawn_instance` naming the old id** — denied fail-closed at the team gate (`daemon/tools/instance.py:3715` `_check_team_membership`, deny-by-default → `"ERROR: …"`); the meta lookup cannot resolve (`daemon/tools/instance.py:399-401`, `:1031-1045`).
   - (c) **`send_message` to an instance whose `agent_id` is the old id** — the instance row keeps the string, but the agent meta lookup (`daemon/services/instance_messaging.py:1619`, `get_version` → `get_resolved`) returns None → the turn cannot build the agent: a fail-closed error, never a silent success.
   - (d) **A queued job whose target agent is the old id** — `daemon/services/instance_lifecycle.py:1944` (`resolve_to_id(agent_id) or agent_id`) → `:1964` `get_resolved(...)` → None → `:1966-1967` raises `ValueError("Agent not found: adaptive-reviewer")` at dispatch; the job is then retried or dead-lettered by the retry engine (`daemon/services/job_state_machine.py:53-60`: ACTIVE→QUEUED retry, ACTIVE→DEAD dead-letter, DEAD→QUEUED replay from the DLQ). UNDISPATCHABLE, never silently dropped.
   - (e) **DB rows that stored the old id** — NONE: no `daemon/**` or `scripts/**` file names `adaptive-reviewer` (the registry is a filesystem scan; there is no agent registry table to migrate, no seeded skill row, no prompt-artifact version row keyed by agent id). **No data migration is needed for the next boot** — the dir simply stops being discoverable. Instance rows created before the cut keep the old id as an inert string and their DB-versioned prompts keep working until they are re-created.
2. **RESOLVED (wave 2, Addendum C-B) — the four copies now get the same provider-permission probe as their
   sonic twins.** The shipped set is now NINE: `sonic-leader, sonic-developer, sonic-coder, sonic-reviewer,
   sonic-tester, adaptive-developer, adaptive-coder, adaptive-tester, adaptive-code-reviewer` — identical
   (same elements, same order) in all three literals: `config.yaml:669-677`, the
   `daemon/config.py:9154-9165` default_factory, and the RUNTIME FALLBACK literal in
   `daemon/services/sonic_preflight.py:405-418` (`_cfg(config, "sonic_preflight", "agents", [...])` — a runtime
   fallback used whenever a config object carries no `sonic_preflight.agents`, so it had to move identically).
   Proof: the new pin `tests/unit/services/test_sonic_preflight_agents_parity.py` asserts yaml == code default
   == fallback literal == the exact nine (and that `adaptive-leader` is NOT in it) — removing any one copy
   turns it RED (mutation-proven in the coder's throwaway copy). Pack runs: `sonic_model_preflight_checks`
   RESULT: PASS (20 legs green) · `sonic_preflight_loop_blocking.sh` RESULT: PASS · `sonic_preflight_mutation_proof.sh`
   RESULT: PASS (17 legs green). `adaptive-leader` is deliberately NOT added (it is not a copy — see the named
   follow-up below).
3. **RESOLVED (wave 2, Addendum C-A) — the four copies now resolve the same POK audiences as their sonic twins.**
   `daemon/services/pok_injection.py:150-153` `DEFAULT_AUDIENCE_SETS` now reads
   operation = {ari, leader, devops, sonic-leader, sonic-developer, **adaptive-developer**} and
   implementation = {leader, developer, sonic-developer, **adaptive-developer**} — `adaptive-developer` joins
   BOTH because its twin `sonic-developer` is in both. `sonic-coder` / `sonic-tester` / `sonic-reviewer` are in
   NEITHER set, so `adaptive-coder` / `adaptive-tester` / `adaptive-code-reviewer` join NEITHER — stated
   explicitly, and pinned by the negative-control test. The two prose restatements were updated with them
   (`daemon/services/pok_injection.py:15-17` module docstring and `:145-151` dated comment) and the
   `pok_upsert` audience bullet (`daemon/tools/pok.py:2683-2687`, inside `_full_doc_`). The MODEL-FACING slim
   docstring lists only the enum and was deliberately NOT changed, so no schema/token-cost pin moved.
   Proof: 4 new tests in `tests/unit/services/test_pok_injection_unit.py` (positive twin-equality through the
   real `row_is_visible` path, the ∅ negative control for the other three copies, and a no-other-agent-changed
   pin) + the updated `EXPECTED_POK_AUDIENCE` pin in `test/packs/sonic_agent_defs_checks.py` (A23 GREEN; it
   asserts the exact sets, so a removed copy turns it RED).
4. **NAMED FOLLOW-UP for the tool-usage-metrics lane (NOT this lane's work, deliberately untouched):** the
   tool-usage-digest allow-list artifact `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json:78`
   still keys `"adaptive-reviewer"` and carries no entry for the four copies (it is a dated planning artifact
   read at runtime by `daemon/services/tool_usage_digest.py:271-274`; its pin `len(src.agents) == 55` is RED at
   base, 59 ≠ 55). Until the tool-usage-metrics lane refreshes THAT artifact, the digest's allow-list
   dimension stays incomplete for the adaptive roster. No live change and no migration was improvised here.
5. **NAMED FOLLOW-UP for the front door (one line):** `adaptive-leader` is in NEITHER the POK audience sets
   NOR the sonic pre-flight agent set. That is PRE-EXISTING (it is not one of the four copies, and adding it
   would be new behaviour for a different agent) — but it is now the only adaptive-team agent without the
   parity its builder twins have. Decide whether `adaptive-leader` should join the pre-flight set (it holds no
   shell and resolves NO `bash`/`proc`, so the gate's vision rule would treat it like `adaptive-tester`).
6. **The copies inherit their sources' pre-existing "bare `.md` filename token" violations** — 6 of the 16 new prompt files trip the same guard their source trips (`adaptive-developer/{rule,tools_note,workflow}.md` ← `sonic-developer/*`; `adaptive-tester/{rule,workflow}.md` ← `sonic-tester/*`; `adaptive-code-reviewer/workflow.md` ← `sonic-reviewer/workflow.md`), with IDENTICAL token sets (verified). Same class, no new class — but a reviewer may want them fixed in BOTH lanes later.
7. **The pack's A9 fence leg stays RED** (`AGENTS_FENCE_BASE = 3f45cd6dd`) — pre-existing at base and structurally unsatisfiable for any lane that edits `agents/`. Not weakened, not fixed, disclosed.
8. **Pre-existing reds that remain** (measured, not introduced here): the duty/grant seal maps, the POK vocabulary artifact pair + ari-tail ordering, `test_skill_roster_manifest` (3), the `tool_usage_digest` allow-list pin, `test_blueprint_scope` (2), the persona-lore non-vacuity assertion, `test_agents_api` (2), `test_skill_keeper_read_scope` (2), `test_ephemeral_bash_tripwire::test_exactly_11_bash_only_writers`, and the A9/A12/A25/A26/A27 pack legs.
   **Undisclosed drift now recorded (reviewer finding):** that tripwire was ALREADY red at base, and this lane's
   copies ENLARGE its bash-only writer roster by two — measured on the tip it is
   `['adaptive-code-reviewer', 'adaptive-developer', 'aegis', 'approver', 'approver[v2]', 'ari', 'canary', 'cracker',
   'hacker', 'sonic-developer', 'sonic-reviewer', 'sweeper']` against the pinned `DESIGN_BASH_ONLY` (11). Both copies
   hold `bash` and no write path, so they belong to that roster by the same rule as their sonic twins. Same class,
   pre-existing red, enlarged roster — NOT introduced here, and NOT re-pinned (the pin belongs to the
   ephemeral-bash lane; re-pinning it here would hide that lane's own drift).
9. **One pre-existing red was CLEARED as a side effect** (disclosed, strict improvement): `tests/unit/test_snapshot_agent_spaces.py::TestEnumerationStability::test_pinned_expected_set` was RED at base (the pin listed 5 of the 9 real snapshot-enabled agents — the video-team omission). Re-pinning it to the 11 true entries (base 9 + `adaptive-code-reviewer` + `adaptive-tester`) made it GREEN. The sibling pin `tests/unit/tools/test_snapshot_tools.py::…::test_gate_flag_enabled_on_targets` was GREEN at base with 9 entries and had to move to the same 11.
10. **House contract labels are deliberately retained inside the copies** — if the house renames `[sonic-bash-rule-v1]`, `SONIC-INTEGRATION:`, `SONIC-VERDICT:` or the `sonic-team/` planning path, the adaptive copies must move in the same change.
11. **FIXED (wave 2, Addendum B).** The two stale comments that still named the old id are gone: commit
   `a43ff514f` renamed `test/packs/sonic_agent_defs_checks.py:649` ("…adaptive-plan-reviewer) adds 3 x 4") and
   `tests/unit/agents/test_aegis_security_family.py:2640` ("…adaptive-plan-reviewer — soul / rule / workflow /
   tools_note each) ="). Both are identity-only COMMENT edits — no assertion, parametrize, regex, constant or
   logic change in either file. (The stale test NAMES, e.g. `test_baseline_row_count_is_225`, are still left
   alone on purpose — node ids are referenced by the pack registry.)
12. **The docs' other dated records still describe the old roster** (`plan-v1.md`, `plan-v2.md`, `loop-rerun.md`, `PROOF-PLAN-REVIEW-LOOP.md`, `verdict-cycle1/2.md`, `DISPATCHER-MAP.md`, `.agents/tester/RESULTS/sonic-adaptive-team-results.md`) — by design (history); the living truth is carried by the guideline + the appended HANDOFF section.
13. **The guideline keeps dated sentences that name `sonic-tester` / `adaptive-reviewer`** — M3 left the dated history sentences and added the dated roster note beside them, so a reader may see both.

## How to verify

Run on the merged tree (`feature/adaptive-builders-split`, merged_onto `72797808e`):

1. **adaptive-leader's resolved team == the new 21** — `get_registry().get_resolved("adaptive-leader").team_members` → `adaptive-planner, adaptive-plan-reviewer, adaptive-developer, adaptive-coder, adaptive-tester, adaptive-code-reviewer, giter, devops, maintenancer, ba, futurer, explorer, worker, wanderer, kb-writer, architect, approver, tester, tidier, governor, aegis` (21). **Before (base):** `adaptive-planner, adaptive-reviewer, sonic-developer, sonic-coder, sonic-tester, sonic-reviewer, giter, …` — the count stayed 21; the four builder slots were re-pointed.
2. **sonic-leader's resolved 9 unchanged** — `sonic-developer, sonic-coder, sonic-reviewer, sonic-tester, giter, devops, maintenancer, futurer, ba` (9), identical to base.
3. **The expert leader + the four sonic lanes + every other agent are byte-identical** — `git diff 72797808e..feature/adaptive-builders-split -- agents/sonic-developer agents/sonic-coder agents/sonic-tester agents/sonic-reviewer agents/sonic-leader agents/leader agents/ari agents/project-manager` → EMPTY; the same diff over ALL of `agents/` lists ONLY the four new copy dirs, the renamed reviewer dir, `adaptive-leader`, `adaptive-planner` and `agents/.prompt-artifacts.sha256`.
4. **Each copy's resolved tools == its source's** (resolved through the REAL category census, `daemon.tools._tool_registry` + `daemon.tools.instance.resolve_tool_filter`): `adaptive-developer` 50 == `sonic-developer` 50 (model agentic == agentic) · `adaptive-coder` 29 == `sonic-coder` 29 (coding == coding) · `adaptive-tester` 25 == `sonic-tester` 25 (coding == coding) · `adaptive-code-reviewer` 21 == `sonic-reviewer` 21 (agentic == agentic); `tools.allow` and `tools.deny` equal per pair. **adaptive-plan-reviewer's resolved tools == the PRE-RENAME adaptive-reviewer's** (43 == 43, read from `72797808e:agents/adaptive-reviewer/meta.json`; model agentic == agentic; team_members `["governor"]` == `["governor"]`).
5. **adaptive-planner model: coding → agentic** (`agents/adaptive-planner/meta.json`), pinned by `tests/unit/agents/test_adaptive_team.py::test_adaptive_planner_and_plan_reviewer_llm_model_agentic`. The adaptive-team model map after this lane: adaptive-leader agentic · adaptive-planner agentic · adaptive-plan-reviewer agentic · adaptive-developer agentic · adaptive-code-reviewer agentic · adaptive-coder coding · adaptive-tester coding.
6. **The adaptive plan → review loop's own tests still pass with the copies** — `pytest tests/unit/test_adaptive_loop_guard.py tests/unit/agents/test_adaptive_team.py` → **36 passed**; `bash test/packs/adaptive_loop_guard_bridge_test.sh` → **RESULT: PASS (19 passed)**, SHIPPED-EVIDENCE-CROSS-CHECK: AGREE.
7. **Structural identity diffs** — the scratch artifact applies the normalised token list to each source text and asserts byte-identity with the copy: `python3 /home/nea/.ens-scratch/adaptive-proof/identity_proof.py <tree> 72797808e` → **IDENTITY PROOF: PASS** — 5 pairs × 5 files, every one OK: `sonic-developer→adaptive-developer` OK meta.json/rule.md/soul.md/tools_note.md/workflow.md · `sonic-coder→adaptive-coder` OK ×5 · `sonic-tester→adaptive-tester` OK ×5 · `sonic-reviewer→adaptive-code-reviewer` OK ×5 · `adaptive-reviewer→adaptive-plan-reviewer` OK ×5. The normalised token list is the one printed in "What changed".
8. **Net-new reds — stated in BOTH forms (never a bare "0"):**
   (i) **Normalised failing-CLASS diff** (parametrisation collapsed) = **0 new classes / 1 fixed class**.
   (ii) **Raw parametrised NODE ids** (path-level normalisation) = **+6 new nodes / 1 fixed node** — all six are
   `test_prompt_section_reference_integrity.py::test_no_bare_md_filename_tokens_in_prompts[…]` on
   `agents/adaptive-code-reviewer/workflow.md`, `agents/adaptive-developer/{rule,tools_note,workflow}.md`,
   `agents/adaptive-tester/{rule,workflow}.md`; each trips the SAME guard with the IDENTICAL token set
   `['HANDOFF.md']` as its already-red sonic source — **inherited-by-construction**, same class, no new class
   (Known risks #6). The one fixed node is
   `test_snapshot_agent_spaces.py::TestEnumerationStability::test_pinned_expected_set` (Known risks #9).
   Numbers over the broad affected set (21 test paths; measured in REAL git trees — a `--shared` clone at
   `72797808e` for the base, the merged tree for the after): BASE **37 failed / 3206 passed / 8 skipped** → FINAL
   **42 failed / 3298 passed / 8 skipped**; the +5 = **+6 inherited nodes − 1 fixed node**. The persona-lore failure
   body is byte-identical in both runs (488 = 488 occurrences).
9. **The pack** — `python3 test/packs/sonic_agent_defs_checks.py --static` → FAIL on the SAME five legs as base (A9 fence drift, A12, A25, A26, A27) with **A30 (the new TWIN group) PASS**; `--self-test` → PASS; `--real` → PASS (A2-real: discovery + sonic-leader spawns its 9 + developer spawns its coder + deny-by-default).
10. **Baseline** — `python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .` → `PROMPT-BASELINE: OK — 249 versioned artifact(s) match .prompt-artifacts.sha256`, rc=0.
11. **Every pin re-pinned** (file → node → before → after):
    - `tests/unit/test_anomaly_report_duty_prompts.py` → `EXPECTED_TOTAL` 59 → **63**; `EXPECTED_WALK` 57 → **61**; `BASELINE_EXPECTED_ENTRIES` 233 → **249**
    - `tests/unit/test_anomaly_report_grant_pins.py` → `EXPECTED_EXPLICIT` 57 → **61**; `EXPECTED_TOTAL_META` 59 → **63**
    - `tests/unit/test_pok_grant_pins.py` → `EXPECTED_EXPLICIT` 56 → **60**; `EXPECTED_TOTAL_META` 59 → **63**
    - `tests/unit/agents/test_aegis_security_family.py` → `EXPECTED_BASELINE_ROWS` 233 → **249**
    - `tests/unit/agents/test_futurer_agent.py` → `BASELINE_EXPECTED_ENTRIES` 233 → **249**
    - `tests/unit/agents/test_ba_agent.py` → `BASELINE_EXPECTED_ENTRIES` 233 → **249**
    - `tests/unit/tools/test_job_tool_resolution_loss.py` → `len(agent_dirs) == 59` → **63**; `zero_count == 52` → **56**
    - `tests/unit/test_snapshot_agent_spaces.py` → snapshot-enabled set → the **11** true entries
    - `tests/unit/tools/test_snapshot_tools.py` → `test_gate_flag_enabled_on_targets` → the **11** true entries
    - `test/packs/sonic_agent_defs_checks.py` → `EXPECTED_BASELINE_ROWS` 233 → **249**; `ADAPTIVE_AGENTS` → `adaptive-plan-reviewer`; **NEW** A30 TWIN group
    - `tests/unit/agents/test_adaptive_team.py` → every `adaptive-reviewer` literal → `adaptive-plan-reviewer` (parametrize lists, council-tools test, docstring); `FROZEN_ADAPTIVE_LEADER_TEAM` → the new 21; **NEW** `test_adaptive_planner_and_plan_reviewer_llm_model_agentic`
    - `.agents/tester/PACKS.md` → adaptive-team block updated; **NEW** `adaptive-builders-split` block (census)
12. **`git grep -n -w adaptive-reviewer <tip>`** → the two stale COMMENTS are **FIXED** (commit `a43ff514f`),
    so only DATED HISTORY records remain:
    `.agents/shared/planning/sonic-team/adaptive-team/{HANDOFF.md:14,:30,:65, PROOF-PLAN-REVIEW-LOOP.md:6,:11,:31,:38,:47, loop-rerun.md:12,:40,:52,:129, plan-v1.md:5,:87,:93,:101,:106,:120,:139, plan-v2.md:3,:95,:97,:102,:107,:114,:133}` (that lane's dated record) ·
    `.agents/tester/RESULTS/sonic-adaptive-team-results.md:50` (that lane's measured prompt cost) ·
    `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json:78` (the dated digest artifact — the named follow-up) ·
    `.agents/tester/PACKS.md:37` (the adaptive-builders registry block, which RECORDS the rename "adaptive-reviewer → adaptive-plan-reviewer") ·
    `.agents/shared/planning/sonic-team/adaptive-builders-split/HANDOFF.md` (THIS file — it documents the rename and the old-id evidence, so it names the old id on purpose).
    **No live reference to the old id remains in `agents/**`, `daemon/**`, `config.yaml`, any assertion, or any
    comment** (the two comments that did were fixed in wave 2).
13. **Docs updated** — `docs/guidelines/guideline-three-team-routing.md` (21-member bench roster + the dated roster-update note) · `.agents/shared/planning/sonic-team/adaptive-team/HANDOFF.md` (append-only dated "ROSTER UPDATE — 2026-12-26" section; the `adaptive-reviewer` mention count is unchanged at 3, proving no dated line was rewritten).
14. **Peak worktrees + bytes** — the commission's ≤2 fence held at all times: **2 worktrees alive** (`/home/nea/ensemble-src-wt-adaptive-agents` 453 MB — the integration tree; and the second tree, reused across waves for M2 then M3, 453 MB) ⇒ **906 MB peak tree footprint**; wave 2 added **1 tree (453 MB)** for the parity work and the cumulative
peak stayed **≤2 trees / 906 MB live at any moment** (wave 1's second tree was closed before wave 2 opened); wave 3 added **1 tree (453 MB)** and closed it — the cumulative peak is still **≤2 trees / 906 MB live at any moment**. Disposable scratch outside the worktrees: a `git archive` base copy (454 MB) and a `--shared` base clone (455 MB), both deleted at close. pytest `--basetemp` was always outside the worktrees (`/home/nea/.ens-scratch/pytest-*`).

15. **Parity (wave 2) — the before/after resolved sets.**
    POK audiences: BEFORE operation={ari, leader, devops, sonic-leader, sonic-developer} /
    implementation={leader, developer, sonic-developer} → AFTER operation={ari, leader, devops, sonic-leader,
    sonic-developer, **adaptive-developer**} / implementation={leader, developer, sonic-developer,
    **adaptive-developer**} (`daemon/services/pok_injection.py:150-153`); the other three copies are in NEITHER
    set, exactly like their twins.
    Sonic pre-flight set: BEFORE **5** → AFTER **9** (`sonic-leader, sonic-developer, sonic-coder,
    sonic-reviewer, sonic-tester, adaptive-developer, adaptive-coder, adaptive-tester, adaptive-code-reviewer`),
    identical (elements AND order) in `config.yaml`, the `daemon/config.py` default and the
    `daemon/services/sonic_preflight.py` runtime fallback — pinned by
    `tests/unit/services/test_sonic_preflight_agents_parity.py` (3 tests, mutation-proven: removing a copy
    turns the pin RED).
16. **Wave-2 net-new reds: 0.** The affected set (8 files: the 2 comment-touched files + the POK/pre-flight unit
    tests), measured in a REAL git tree (a `--shared` clone checked out at the wave-2 base for the base leg):
    BASE `8c056ffef` **1 failed / 681 passed** → FINAL **1 failed / 688 passed**, and the failing-node SET is
    IDENTICAL — one node only: `tests/unit/tools/test_instance_auto_join.py::test_spawn_site_enumeration`,
    a **pre-existing** red (its 8 flagged `spawn_instance(` sites exist at the base commit in
    `daemon/manager.py` and `daemon/tools/instance.py`, files this wave never touched — verified line-by-line at
    `8c056ffef`). The +7 passes are the 4 new POK parity tests + the 3 new pre-flight parity tests.
    Pack legs: `sonic_agent_defs_checks --static` FAILs on the SAME five base-red legs (A9/A12/A25/A26/A27) with
    A23 (POK audience) and A30 (twin group) GREEN; `--self-test` PASS; `--real` PASS; `sonic_model_preflight_checks`
    RESULT: PASS (20 legs); `sonic_preflight_loop_blocking.sh` RESULT: PASS; `sonic_preflight_mutation_proof.sh`
    RESULT: PASS (17 legs green).
17. **Byte-identity re-proved on the final tip**: `git diff 72797808e..<tip> -- agents/` lists ONLY the four copy
    dirs, the renamed reviewer dir, `adaptive-leader`, `adaptive-planner` and `agents/.prompt-artifacts.sha256`;
    `git diff 8c056ffef..<tip> -- agents/` (wave 2) is EMPTY — the four sonic lanes, sonic-leader, the expert
    leader, ari and project-manager are byte-identical.

18. **A30's counter-mutation legs (wave 3)** — `python3 test/packs/sonic_agent_defs_checks.py --self-test` →
    `SELF-TEST: PASS` and these two lines RED:
    `RED    A30-twin-drop-pok: FAIL A30 agents/adaptive-developer/meta.json: 'pok' must immediately precede 'nest-report'`
    `RED    A30-twin-corrupt-duty-block: FAIL A30 adaptive-developer/rule.md: duty block must be byte-identical and last`
    (the unmutated good fixture still prints `GREEN A30 (TWIN group: …)`).
19. **Negative demonstration — the legs are A30's OWN** (performed IN MEMORY, tree untouched): import the pack module,
    remove the A30 entry from its `ASSERTIONS` tuple at runtime and call `run_self_test()` → it RAISES
    `KeyError('A30')` (the leg-target lookup `dict(ASSERTIONS)[leg_id.split('-',1)[0]]` finds nothing) ⇒ the
    self-test FAILS, proving neither leg can be satisfied by another assertion. `git status --porcelain` stays EMPTY.
    Reproduce with: `PYTHONPATH=$PWD python3 -c "import importlib.util,pathlib,sys; s=importlib.util.spec_from_file_location('m',pathlib.Path('test/packs/sonic_agent_defs_checks.py')); m=importlib.util.module_from_spec(s); sys.modules['m']=m; s.loader.exec_module(m); m.ASSERTIONS=tuple(x for x in m.ASSERTIONS if x[0]!='A30'); m.run_self_test()"` → KeyError.
20. **Wave-3 before/after on the touched files**: `tests/unit/agents/test_aegis_security_family.py` BASE
    `327c85243` **556 passed / 0 failed** → FIX **556 passed / 0 failed** (identical); pack `--static` FAIL on the
    SAME five legs (A9/A12/A25/A26/A27) before and after, with A23 + A30 GREEN; `--self-test` PASS (before: without
    A30 legs; after: with both A30 legs RED); `--real` PASS before and after.

## Bash-raises used

**NONE — wave 1, wave 2 and wave 3 (the fix attempt).** Every blocking command ran inside the default ≤600 s bound. The two 143 s broad pytest sweeps and the base-tree pack run were executed as BACKGROUND processes (`proc_*`), not as blocking bash calls and not as raises; no raise was requested from sonic-leader. Wave 2 (the two broad parity sweeps, 87 s each) likewise ran inside
the bound; the 4 pack runs and the mutation legs stayed under 400 s each.

## Complexity self-assessment

**medium** — the band assessed before dispatch (§2.5), unchanged. Reasons from the plan: the change is broad (48 files across 4 modules) but every edit is mechanical and enumerated (4 copies, 1 git-tracked rename, 1 model flip, 13 re-pins, 2 doc updates); the module file sets were disjoint, so all merges were clean (`--no-ff`, no conflicts, no file-overlap bounces); the real risk sat in the PIN SURFACE, not in coupling — met by measuring the census in the merged tree (not assuming the requester's arithmetic) and by running a broad before/after sweep in a real git tree, which caught five missed pins (three baseline-row pins + two snapshot-enabled-set pins) and one defect in the new A30 group before the push. No handover was raised; no override was applied.
