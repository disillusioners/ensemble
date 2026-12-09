# Independent verification — PM `plane_create_project` grant

- **Date:** 2026-12-07 (UTC)
- **Lane:** `feature/pm-plane-create-project` (worktree `/home/nea/ensemble-src-wt-pm-plane-create-project`, task `wi-dacd9111`)
- **Tip / parent:** `2928dbb4f11302e9cab3340d6643c509a40eb7e2` / `1308f8c5f715a18851e881cdd4173a8b07160287` (= `origin/latest` at commission)
- **Role:** independent verification lane — developer and reviewer had both claimed PASS; this lane proves it from bytes and output. Report-only on the product; the only persistent edits are tester-owned (this file, `PACKS.md`, `LESSONS/`).
- **Workers:** W1 state/scope/payload `4468ad75-8769-4c69-a1b7-017b028e9bcb` (no skill) · W2 mutation legs `7bf156f8-ec36-4b6b-aa30-e4294d81a151` (`test-pack-execution`) · W3 dual-side collateral `8f49cba7-ae61-4ff2-8981-6a8a3c04f9f4` (`test-pack-execution`) · W4 owning pack + TTQA `688a18ee-e63a-440d-8a43-d5eb44d94b51` (`test-pack-execution`).
- **Method:** canonical venv Python 3.13.15 / pytest 9.0.2 for the mutation and dual-side legs (same interpreter on both legs of every comparison); parity re-run on the lane's own worktree-local `.venv` Python 3.14.7 / pytest 9.0.2 (the interpreter the owning pack's `uv run` selects). Per-variable `POSTGRES_*` / `DATABASE_URL*` / `ENSEMBLE_CONFIG` scrub asserted per invocation (`FENCE_OK`); `ENSEMBLE_SELF_ENV=dev`; `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`; `ENSEMBLE_PYTEST_SCRATCH_ROOT` outside the tree; `PYTHONDONTWRITEBYTECODE=1`; `-p no:cacheprovider --tb=short -q -rfE`; outer `timeout 300`; never `-x`; import origin proven by `os.path.realpath(daemon.__file__)` under the tree under test on every leg.

## Verdict

**PASS — the grant is exactly what the lane says it is, the new pin has teeth in both directions, the swap blind-spot is real and covered by two other vehicles, and the change causes zero net-new reds on a dual-side Tier-1 leg.** No product defect found. One CRITICAL finding against the **owning pack** (pre-existing over-cap `regression_unit_loose_m_r`, not lane-caused) and a set of OPTIONAL notes.

## Scope decision

Full suite not requested and not warranted: the change is 4 files / 1 production line (`agents/project-manager/meta.json:53`). Gate tier chosen BEFORE execution: **Tier 1** (production file touched under `agents/`, no core-seam path from the ensure.md list) — scoped dual-side FAILED-list diff over the declared blast radius, recipe `.agents/tester/skills/blast-radius-leg/` (read before dispatch). Declared set (tester-owned):

- **D1 (HEAD-only, must PASS at tip, absent at parent by construction):** `tests/unit/test_project_manager_allowlist_pins.py` (2 nodes).
- **D2 (dual-side):** `tests/unit/tools/test_plane_agent_surface_census.py`, `tests/unit/test_project_manager_agent.py`, `tests/unit/tools/test_frozen_tool_name_discovery.py`, `tests/unit/test_plane_catalog_artifact_integrity.py` (the brief's `tests/unit/tools/…` path does not exist), `tests/unit/tools/test_dynamic_toolset_expansion.py` — 114 nodes both legs.
- **D2b (dual-side; derivation-OUT files the m–r dir-glob cannot cover, a/f/t):** `tests/unit/test_ari_pm_terminology_pins.py`, `tests/unit/services/test_f1a_tools_allow_wire.py`, `tests/unit/tools/test_tool_config_validation_boot.py`, `tests/unit/services/test_tool_usage_digest_allow_semantics.py`, `tests/unit/services/test_tool_usage_digest_artifact_schema.py` — 56 nodes both legs.
- **Owning pack:** `test/packs/regression_unit_loose_m_r_test.sh` (tracked path; the brief's `tests/packs/…` does not exist) + its TTQA narrowing `tests/unit/test_p*.py`.

## Leg table

| # | Leg | Tree / interpreter | rc | Result |
|---|---|---|---|---|
| 1 | STATE: HEAD == tip, parent == `1308f8c5f`, porcelain empty | tip / — | 0 | PASS |
| 1 | STATE: `meta.json` valid JSON; `plane_create_project` ×1 (file and `tools.allow`); `plane_*` 29 (parent 28); `allow` 64 (parent 63); 64/64 resolve via the test's resolver | tip / 3.13.15 | 0 | PASS |
| 1 | STATE: raw diff vs parent = exactly `52a53 > "plane_create_project",` (line 53, inserted at index 34 of 64); `tools.deny` + every other key deep-equal | tip | 0 | PASS |
| 2 | SCOPE: numstat = 4 files; only production change = 1 added line; no other `agents/*/meta.json`, no `daemon/`, no env/credential, no `.md` | tip | 0 | PASS |
| 3 | D1 pin GREEN | real worktree / 3.13.15 | 0 | **2 passed** (0.55 s) |
| 3p | D1 + D2 parity (6 files, one invocation) | real worktree / **3.14.7** | 1 | **114 passed / 2 failed** (the quarantined pair) — identical to 3.13.15 |
| 4a | M1 REMOVE `plane_create_project` | clone / 3.13.15 | 1 | **0 passed / 2 failed** — assertion, not parse |
| 4b | M2 DUPLICATE `plane_create_project` (file proven VALID JSON first) | clone | 1 | **0 / 2 failed** — count assertion |
| 4c | M3 SWAP `plane_create_work_item`→`plane_delete_project` (count stays 29) → census pin | clone | 1 | **11 passed / 4 failed** |
| 4c | M3 same tree → allow-list pin | clone | **0** | **2 passed** — GREEN by design (docstring claim TRUE) |
| 4c | M3 same tree → `test_project_manager_agent.py` | clone | 1 | 62 / 3 = 2 quarantined + **1 swap-caused** (`test_all_allow_entries_resolve`) |
| 4c | clean-state control → `test_project_manager_agent.py` | clone | 1 | 63 / 2 (the quarantined pair only) |
| 5 | restore proof after every leg: porcelain empty + `hash-object` == committed blob `465f660b38884d62c260850381dd1705dd2ecdad`; restored pin re-run | clone | 0 | **2 passed** |
| 6 | D2 dual-side: TIP 112/2/0 ≡ PARENT 112/2/0; 114 collected both; BARE-ID digest `e64830db4e805a8d84a99b632c7ea337f06c18f73e0fa1c97849c01743aa2d0a` both legs; `comm -3` empty | tip + parent clone / 3.13.15 | 1 / 1 | **net-new 0** |
| 6 | D2b dual-side: 56/0 both legs; digest empty (`e3b0c442…`) | tip + parent clone | 0 / 0 | **net-new 0** |
| 7 | Owning pack `regression_unit_loose_m_r` (inner 280 s) | real worktree / 3.14.7 (`uv run`) | **124 / 124** | **TIMEOUT ×2** at 281 s — 6,283 nodes, pre-existing over-cap |
| 7 | TTQA narrowing `tests/unit/test_p*.py` (pack flags) | tip + parent clone / 3.14.7 | 1 / 1 | TIP **1,851/10/17** in 179 s ≡ PARENT **1,849/10/17** in 113 s; digest `bfa2b765420a9aabf12519f1089140d2cb67b673d3783ab64fb0bdc9db78cf6f` both; 1,878 vs 1,876 collected (+2); **net-new 0**; both pin nodes PASS |
| 8 | Release-payload sanity (read-only) | tip | 0 | PASS — ships (evidence below) |

## 1 STATE — `agents/project-manager/meta.json`

- Valid JSON. Token `plane_create_project`: 1 occurrence in the file, 1 in `tools.allow`. `plane_*` entries: **29** at tip, **28** at parent. `len(tools.allow)`: **64** at tip, 63 at parent.
- Resolution 64/64: resolver = the one used by `tests/unit/test_project_manager_agent.py::test_all_allow_entries_resolve` (`:567`) — `CATEGORY_MODULES` ∪ `DYNAMIC_TOOL_NAMES` ∪ `FACTORY_TOOL_NAMES` ∪ `_tool_metadata`, plus the 28-name keep-set `.agents/shared/planning/plane-pm-issue-tools/gate-i-keep-set.json` and the literal `{"plane_create_project"}` baked into the test. Nuance: the 28 keep-set plane verbs resolve in-env only via the keep-set JSON and the 29th only via the test literal — that is grant-scoping by design, not the verb's only existence proof: `plane_create_project` is attested by the committed live-recapture catalog `tests/fixtures/plane_catalog.json` (2026-11-02, 177 plane tools; bare verb `create_project` in `sorted_names` and the detail map) and by three committed planning/evidence docs.
- Byte-identity vs parent: raw `diff` = exactly one added line (`52a53 > "plane_create_project",`); structural check: `tools.deny`, `deny_spawn` and every top-level key other than `tools.allow` deep-equal; allow-set delta = {`plane_create_project`} added, nothing removed; list order preserved after removing the one element (inserted mid-list at index 34).

## 2 SCOPE

`git diff --numstat 1308f8c5f 2928dbb4f`:
```
1	0	agents/project-manager/meta.json
23	11	tests/unit/test_project_manager_agent.py
63	0	tests/unit/test_project_manager_allowlist_pins.py
35	14	tests/unit/tools/test_plane_agent_surface_census.py
```
Only production change: ONE added line, `agents/project-manager/meta.json:53`. No other `agents/*/meta.json`; nothing under `daemon/` (no tool-category / registry / MCP-lane change); no env/credential file; no `.md`.

## 3 New pin GREEN

`tests/unit/test_project_manager_allowlist_pins.py` → **2 passed** at tip in the real worktree (0.55 s, rc 0). Nodes: `test_plane_create_project_present_exactly_once`, `test_plane_verb_count_is_exactly_29`. Absent at parent (`git ls-files` empty at `1308f8c5f`) — D1 class.

## 4 Mutation evidence (throwaway clone `git clone --shared`, line-level edits, never the real worktree)

| Leg | Mutation | before → after | Vehicle | Result |
|---|---|---|---|---|
| M1 | REMOVE the `plane_create_project` line | token 1→0, `plane_*` 29→28, allow 64→63 | allow-list pin | **RED 0/2** (assertion) |
| M2 | DUPLICATE the line right after the first | token 1→2, `plane_*` 29→30, allow 64→65 | allow-list pin | **RED 0/2** (count assertion; file proven VALID JSON first) |
| M3 | SWAP `plane_create_work_item` → `plane_delete_project` | `plane_*` 29→29, allow 64→64 | census pin | **RED 11/4** |
| M3 | same tree | — | allow-list pin | **GREEN 2/0** (by design) |
| M3 | same tree | — | `test_project_manager_agent.py` | RED +1 (`test_all_allow_entries_resolve`) |

Sibling-arm matrix (every leg also run against the other two vehicles):

| Mutant | allow-list pin | census pin | agent guard |
|---|---|---|---|
| M1 REMOVE | RED (2) | RED (3) | GREEN (quarantined pair only) |
| M2 DUPLICATE | **RED (2)** | **GREEN 15/15** | GREEN (quarantined pair only) |
| M3 SWAP | GREEN (2) | RED (4) | RED (+1) |

**Division of labour:** the new file is a COUNT pin (catches add / remove / duplicate); it is the ONLY vehicle that catches a duplicate (the census compares sets, so a duplicate collapses). The EXACT-SET (swap) case is caught by the census pin and by `TestToolAllowanceSecurity::test_all_allow_entries_resolve`; the allow-list pin is blind to a swap **by design** — its docstring says so and M3(ii) proves the statement TRUE. Every mutation class is caught by ≥ 1 vehicle; the discriminating pair (M2: cited arm RED while both adjacent arms stay GREEN under the same mutant) proves the count pin is not redundant.

## 5 Failing assertion lines (quoted from the RED legs)

M1 — REMOVE (assertion failures, NOT a parse/collection error; 2 collected, 2 failed, 0 errors):
```
E   AssertionError: plane_create_project must occur exactly once in tools.allow (PM domain completion, wi-dacd9111); found 0 occurrences
E   assert 0 == 1
E   AssertionError: PM plane_* grant must be exactly 29 verbs (28-verb keep-set + plane_create_project); found 28: ['plane_complete_cycle', 'plane_count_work_items', ...]
E   assert 28 == 29
```
M2 — DUPLICATE (standalone `json.load` printed `VALID JSON` BEFORE the run; 2 collected, 2 failed, 0 errors — the RED is the count assertion, not a parse failure):
```
E   AssertionError: plane_create_project must occur exactly once in tools.allow (PM domain completion, wi-dacd9111); found 2 occurrences
E   assert 2 == 1
E   AssertionError: PM plane_* grant must be exactly 29 verbs (28-verb keep-set + plane_create_project); found 30: [... 'plane_create_project', 'plane_create_project', ...]
E   assert 30 == 29
```
M3 — SWAP, census pin (`tests/unit/tools/test_plane_agent_surface_census.py`):
```
E   AssertionError: the shipped grant drifted from the keep-set + plane_create_project — extra: ['plane_delete_project'], missing: ['plane_create_work_item']
E     Extra items in the left set:  'plane_delete_project'
E     Extra items in the right set: 'plane_create_work_item'
E   AssertionError: MINIMUM-TOOLSET VIOLATION: the narrowed grant no longer resolves the whole keep-set — missing: ['plane_create_work_item']
```
M3 — SWAP, narrowed allow-entry guard (`tests/unit/test_project_manager_agent.py::TestToolAllowanceSecurity::test_all_allow_entries_resolve`):
```
E   AssertionError: These tools.allow entries do not resolve to a known category or registered tool: ['plane_delete_project']. Valid (sample): [...]
E   assert not ['plane_delete_project']
```
Non-vacuity of M3: `plane_delete_project` is a real catalog verb (`delete_project` ∈ the committed 177-name catalog) that PM was NOT granted before the swap. (Naive `grep -c plane_create_work_item` cannot reach 0 because it is a prefix of `plane_create_work_item_comment`; the quoted token count and `allow.count(...)` are both 0 after the swap.)

Restore proof (identical after M1 / M2 / M3): `git status --porcelain` → 0 bytes; `git hash-object agents/project-manager/meta.json` = `465f660b38884d62c260850381dd1705dd2ecdad` = `git rev-parse HEAD:agents/project-manager/meta.json`. Restored-state re-run: 2 passed. Real worktree at the end of the mutation lane: HEAD = tip, porcelain empty, no tracked file touched.

## 6 No collateral red (Tier-1 dual-side)

- Slicing proof: D2 = **114** collected on both legs (census 15 + PM-agent 65 + frozen-names 7 + catalog-integrity 16 + dynamic-expansion 11); D2b = **56** on both legs; D1 = 2 at tip, file absent at parent.
- D2: TIP rc 1, 112 passed / 2 failed / 0 skipped / 0 deselected; PARENT identical. BARE-ID FAILED/ERROR digest: 2 ids, sha256 `e64830db4e805a8d84a99b632c7ea337f06c18f73e0fa1c97849c01743aa2d0a` on BOTH legs; `comm -3` empty. The 2 reds = `TestPromptComposition::test_soul_cites_rule_for_severity_framing` and `::test_workflow_cites_soul_and_rule` (QUARANTINE.md 2026-10-07, base-attributed). Signature identical side-by-side (`soul.md must cross-reference rule.md (e.g., severity framing)` / `workflow.md must reference soul.md for output templates`; only the source line numbers shifted +12 from the lane's added test lines). **Confirmed pre-existing; not chased.**
- D2b: TIP rc 0, 56/0; PARENT rc 0, 56/0; digest empty both. The specific risk (a registry-wide allow-entry validation rejecting a 29th verb outside the keep-set — `test_f1a_tools_allow_wire.py`, `test_tool_config_validation_boot.py`) did not materialise.
- Owning-pack band (TTQA, 3.14.7): TIP 1,851/10/17 ≡ PARENT 1,849/10/17, digest `bfa2b765420a9aabf12519f1089140d2cb67b673d3783ab64fb0bdc9db78cf6f` both legs, net-new 0. The 10 reds are base-pre-existing: the quarantined PM pair, `test_phase4_manager_decomposition.py::…test_manager_terminate_instance_delegates_to_lifecycle_service` (QUARANTINE.md), `test_post_restart_arm_notify_no_parallel.py::TestNoNewHttpEndpoint::test_no_new_http_endpoint_in_api_router` (QUARANTINE.md), and 6 files with NO QUARANTINE.md row (see OPTIONAL findings).

## 7 PACKS registration + owning pack

- Registration gap confirmed: the new pin was collected by the loose dir-glob (`test/packs/regression_unit_loose_m_r_test.sh` L34: `ls tests/unit/test_{m,n,o,p,q,r}*.py`, 279 files) but named by no PACKS.md row. **Row added** (tester-owned, `.agents/tester/PACKS.md` newest-first block `pm-plane-create-project-allowlist-pin-20261207`): `project_manager_allowlist_pins_unit_test` — invocation, 2-node scope, mutation → test table (PCP-M1/M2/M3), interpreter facts, status with quoted teeth. The m–r row (`regression_unit_loose_m_r`) received a 2026-12-07 addendum (TIMEOUT ×2 + TTQA band + SPLIT REQUIRED).
- Owning pack run (tracked path `test/packs/regression_unit_loose_m_r_test.sh`; flags L33–L36 `timeout 280s uv run pytest <m–r glob> -n auto --tb=short -q -rf`): **RESULT: TIMEOUT** — rc 124 on two identical runs at 281 s (inner cap), 81 % / 84 % of 6,283 nodes reached, 77 / 73 pre-timeout `F` markers with no node ids, no `-rf` summary. Reproducible, not a flake. Attribution: pre-existing over-cap — 6,283 nodes today vs the 1,890-node registration of 2026-09-07 (+232 %); the lane adds 2 nodes. The script does not scrub env nor set a scratch root; the registered env fence was applied around it (`UV_OFFLINE=1` added so `uv` cannot sync over the network). Pack script NOT edited (outside this lane's fence).
- TTQA (mandatory on timeout): narrowed to the lane-relevant `test_p*` band with the pack's own flags → completes under the cap on both legs, net-new 0 (leg table #7). The pack as a whole still needs a split before it can gate anything — carried as CRITICAL (pack, not lane) and as an open item.

## 8 Release-payload sanity (read-only; nothing staged)

- `git ls-files agents/project-manager/meta.json` → tracked.
- `scripts/upgrade/stage.sh:639`: `cp -R "$REPO_ROOT/agents" "$STAGE_TMP/agents" || { rm -rf "$STAGE_TMP"; exit 1; }` — full-tree copy, no exclusion filter on the agents leg; header `stage.sh:9` "releases/<ver>/agents/ (repo agents/ tree, clean copy)". Integrity walk `stage.sh:791` → `lib.sh:5138 _stage_tree_walk` = `find "$dir" -type f`, no skip patterns — every agents file is sha-pinned. The only payload exclusion found is the FE provenance sidecar (`stage.sh:683–696`, frontend-only). `_build_frontend.sh` is a build helper, not assembly; `boot_smoke.sh:209–218` consumes the artifact's `agents/`.
- Derived artifact: the shipped `allowlists.json` is re-derived at stage time from the staged tree (`stage.sh:534`, `scripts/gen_tool_usage_allowlists.py`), so it will carry the new verb; the committed dev-mode copy (`.agents/shared/planning/tool-usage-metrics-p1/allowlists.json`, 0 occurrences) will produce one benign drift warning (warn + journal, never refuse).
- **Conclusion: the grant ships at the next release. Evidence path: `scripts/upgrade/stage.sh:639` (+ `:534`, `:791`).**

## ensure.md status (Tier 1, Core scoped by blast radius)

- **Critical — "No regressions in changed packs": PASS (quarantine-aware).** `project_manager_allowlist_pins_unit_test` 2/2; `project_manager_agent_unit_test` 63/2 with both reds QUARANTINE.md base-attributed (A/B-identical); the census file 15/15; owning pack → TIMEOUT is a pre-existing pack-cap defect, its lane-relevant band is base-identical (net-new 0). Release Gate not triggered (no core seam, single-tool grant).
- **Critical — `concurrency_atomic_unit_test` / "no sync DB calls on the loop": scoped out** — the diff touches no concurrency, DB-helper or event-loop code (same scoping as the 2026-09-10 critical-notes gate). **Critical — `dev.sh --timeout-graceful-shutdown 10` static check: scoped out** — `dev.sh` is not in the diff.
- Tier-1 proof form: derivation (generated) → declaration (tester-owned, two classes D1/D2) → `--collect-only` slicing proof → identical command shape both legs → red-at-base ≠ net-new (digest equality) → flaky budget unspent (diff set empty).
- No `ensure.md` contradictions: the requirement text is pack-mapped and quarantine-aware; validated as scoped packs under the dual-layer timeout.
- Improvement notice (house, not this lane's files): 6 base-pre-existing red files in the `test_p*` band have no QUARANTINE.md row — ensure.md says pre-existing failures must be quarantined, not left to red the gate.

## Lane-process deviations (disclosed, no product effect)

1. **F1 breach (W2, one read-only command):** `git ls-tree -r --name-only HEAD -- daemon` was run against the MAIN checkout `/home/nea/ensemble-src`. Read-only object-db listing of committed HEAD (863 paths); no working-tree read, no write, no other lane's work touched. W2's sub-claim "0 daemon modules exist in MAIN's HEAD but not the tree's HEAD" relies on it and is non-load-bearing (import origin is proven by `daemon.__file__`). The fence wording for future lanes should say explicitly "no git command against the main checkout, read-only ones included".
2. **Bytecode written into the real worktree (W2):** an ad-hoc probe without `PYTHONDONTWRITEBYTECODE=1` created 3 gitignored `cpython-313.pyc` files under `daemon/__pycache__` and `daemon/util/__pycache__` at 20:38:57Z. Restored exactly (the 3 files removed; the pre-existing developer `cpython-314` caches untouched; porcelain empty; HEAD unchanged).
3. **Gitignored `data/logs/ensemble.log` (1.19 MB) created by the first owning-pack run** (the test session's daemon logging; dirs created 20:53:13Z, file rewritten by the second run at 21:04:37Z). Removed with a timestamp guard: both paths confirmed gitignored (`.gitignore:28`), the only file carried an in-lane mtime, nothing tracked under `data/` at HEAD (`git ls-files` / `git ls-tree` empty) → `rm -rf …/data`; afterwards `ls -d data` → No such file, HEAD unchanged. Final worktree state: ` M .agents/tester/PACKS.md` + the two untracked tester files (this report, the LESSONS file) — nothing else.
4. **Runner-template correction (tester's own template):** the import-origin probe used `sys.environ`, which raised `AttributeError: module 'sys' has no attribute 'environ'` on both W2 and W3; both corrected it to `os.environ` (same assertion). The fence held on every leg (`daemon.__file__` under the tree under test on TIP and PARENT; no editable meta-path finder present). Root cause measured separately — see addendum.
5. **Dispatch-path typos (tester's, corrected mid-lane):** `tests/unit/tools/test_plane_catalog_artifact_integrity.py` → `tests/unit/test_plane_catalog_artifact_integrity.py`; `tests/packs/regression_unit_loose_m_r_test.sh` → `test/packs/regression_unit_loose_m_r_test.sh`; `tests/unit/test_frozen_tool_name_discovery.py` → `tests/unit/tools/test_frozen_tool_name_discovery.py`.
6. **Interpreter parity:** the mutation and dual-side legs ran on the canonical venv (3.13.15), not the lane's worktree-local `.venv` (3.14.7) the brief named; closed by the parity re-run (114/2 identical) and the 3.14.7 band legs.
7. One garbled W4 message (leaked tool-call markup, no results) was treated as interim and the worker was revived once; the second delivery was clean.

## Findings

**CRITICAL**
- C1 (**pack, pre-existing, not lane-caused**) — `regression_unit_loose_m_r` is over-cap: 6,283 nodes vs its 280 s inner timeout (TIMEOUT ×2 at 281 s; no red inventory possible). The pack must be split (per-letter packs, or `test_p[a-l]*` 37 files / `test_p[m-z]*` 43 files) or it cannot gate anything. Not fixed here: the fix is outside the 4 changed files and this lane is report-only on the product. Test-architecture change (test code only) — a tester maintenance duty once authorised.

**OPTIONAL**
- O1 — The new pin's docstring names only the census pin as the swap detector; empirically a swap is also caught by `test_project_manager_agent.py::TestToolAllowanceSecurity::test_all_allow_entries_resolve` (M3(iii)). The claim about the allow-list pin is TRUE; the docstring is merely silent about the second detector.
- O2 — In-env resolution of the 29 plane verbs is keep-set + test-literal (grant-scoping). A cleaner resolver would be the committed live catalog `tests/fixtures/plane_catalog.json` (`create_project`), which would also keep the pin honest if the keep-set JSON is ever widened.
- O3 — 6 base-pre-existing red files in the `test_p*` band have no QUARANTINE.md row: `test_persona_neutrality.py`, `test_phase1_facade_signature_unchanged.py`, `test_pok_grant_pins.py`, `test_prompt_assent_designation_parser.py`, `test_prompt_assent_kill_switch.py`, `test_prompt_assent_pins.py` (identical at `1308f8c5f`). Pack debt, not this lane's.
- O4 — Brief corrections: tracked paths (`test/packs/…`, `tests/unit/test_plane_catalog_artifact_integrity.py`); the canonical venv is Python 3.13.15 (the lane's 3.14.7 is the worktree-local `.venv`); pytest 9 `--collect-only -q` prints node ids here (`-qq` prints `file: N`).
- O5 — The owning pack writes `data/logs/ensemble.log` into the tree unless `DAEMON_LOG_DIR` points outside; pack scripts should set it (or the scratch root should cover it).

## Gaps

- The owning pack as a whole has **no verdict** (TIMEOUT ×2): only its `test_p*` band was adjudicated (dual-side, net-new 0). The `m`/`n`/`o`/`q`/`r` bands were not run — none contains a lane file; they are the pack's own debt under the split obligation (C1).
- No live Plane/MCP behaviour was exercised (fence): the grant is proven at the allow-list, catalog and pin layers only; the verb's runtime presence is attested by the committed 2026-11-02 live recapture, not by this lane.

## Open questions (caller)

1. **Commit the tester-owned artifacts?** They are left UNCOMMITTED on `feature/pm-plane-create-project` to preserve the verified tip identity (`2928dbb4f`): `.agents/tester/PACKS.md` (+14/−1), this file, the LESSONS file. Say the word and they are committed as `test(packs): register project_manager_allowlist_pins_unit_test + verification evidence` — otherwise fold them into the lane's commit.
2. **Authorise the m–r pack split?** I will split it into per-letter (or half-p) packs with PACKS.md rows and dual-layer timeouts as a separate test-architecture commission if you name the granularity (default: per-letter).

## Documentation updated

- [x] `PACKS.md` — new block `pm-plane-create-project-allowlist-pin-20261207` (`project_manager_allowlist_pins_unit_test`); m–r row addendum (TIMEOUT ×2, TTQA band, SPLIT REQUIRED)
- [x] `RESULTS/2026-12-07-pm-plane-create-project-independent-verification.md` — this file
- [x] `LESSONS/pm-plane-create-project-verification-2026-12-07.md`
- [ ] `rules/ensure.md` — no changes (user-owned)
- [ ] `QUARANTINE.md` — no changes (O3 lists candidates; not ledgered here — outside the lane's change set)
- [ ] `MOCK_TESTS.md`, `COVERAGE.md` — no changes

## Code changes summary

- Product: none. Test code: none (no quick fixes applied; nothing needed fixing inside the 4 files).
- Tester-owned, uncommitted (see open question 1): `PACKS.md`, this file, the LESSONS file.

## Overall status

- STATE / SCOPE / PAYLOAD: ✅ PASS
- New pin: ✅ PASS (2/2; parity on 3.14.7)
- Mutation evidence: ✅ PASS (M1 / M2 RED by assertion; M3 census + guard RED, count pin GREEN by design; restore hash-proven)
- Collateral: ✅ PASS (D2 + D2b + p-band: net-new 0)
- Owning pack: ⛔ TIMEOUT ×2 — pre-existing over-cap (C1), band adjudicated clean by TTQA
- **Lane verdict: READY** (no product defect; C1 is a pack-maintenance obligation, not a merge blocker for this change)
