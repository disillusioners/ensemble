# Tier-2 gate — PHASE B: fix leg + house gate — tool-pairing-empty-id @ `f8e02205d`

Date: 2026-12-18 (fix leg 05:10Z → 08:57Z sweep + T-8 to ~11:40Z; HEAD-side legs 12:00Z → 13:36Z)
Lane: `feature/tool-pairing-empty-id` @ FINAL TIP `f8e02205d0fb21972799681a9f07246e1f1fd48b` (61 commits over base `f7149382f813725f63fcd339fa36940b70b636d9`); asserted == HEAD before and after every leg.
Plan: `.agents/shared/planning/tool-pairing-empty-id/` — `gate-and-release.md` T-2…T-16, `phase5-plan.md` T5.x, `test-plan.md` §4, `decisions.md` D46–D51 (D50 §11, D49 §10b), `research/mutation-matrix.md`.
Tier: **Tier 2 (whole-tree dual-side)**, chosen before the run (diff touches `daemon/graph.py`). Phase A (BASE leg): `RESULTS/2026-12-17-tool-pairing-empty-id-base-leg.md`.
Tester: `f1d15d5b-423f-42c1-893d-1638a930cb31` · Workers: fix leg `c996c6a7-b1b6-43eb-be71-00736d8add5a` (`pf:tester:whole-tree-base-proven-diff`), mutation `8f20c156-c02c-4d48-a787-b356dcb3b318`, base+HEAD side `75ef7126-1d85-41ce-a62c-1212f3ad7874`.

## Verdict: **FAIL — T-7 net-new after adjudication = 2 reds, both caused by the lane's committed `research/base-collected-nodes.txt`. Every other gate leg PASSES. Overall: NOT READY.**

The failing nodes (RED 3/3 in isolation at the tip, GREEN 3/3 at base):
```
tests/unit/test_no_env_flag_remnants.py::test_env_flag_remains_in_historical_planning_with_supersession_note[CHECKPOINT_BLOB_PRUNE_DESTRUCTIVE]
tests/unit/test_no_env_flag_remnants.py::test_env_flag_remains_in_historical_planning_with_supersession_note[CHECKPOINT_BLOB_PRUNE_DRY_RUN]
  Failed: .agents/shared/planning/tool-pairing-empty-id/research/base-collected-nodes.txt references the retired env flag
  'CHECKPOINT_BLOB_PRUNE_*' without a dated supersession note.
```
Root cause (verified by `git grep` at the tip): the hygiene pin scans tracked `.agents/shared/planning/**` text for retired env-flag names; the lane's committed P0 node list (`research/base-collected-nodes.txt`, 5.4 MB, commit `6e332f02f`) is the **only** lane file mentioning `CHECKPOINT_BLOB_PRUNE` — lines 34279–34282 are the pin's own parametrized node ids. No product code is involved. **Fix (developer/leader; tip is frozen):** remove the node list from the tracked planning dir (it is regenerable — collection + `mkshards.py`) or move it to `.ephemeral/` evidence; alternatively add the dated supersession note the pin asks for. A docs-only change under `.agents/` ⇒ re-gate = re-run `tests/unit/test_no_env_flag_remnants.py` + the `.agents/`-scanning pins at the new tip and refresh the fix digest (no whole-tree re-run needed).

### Per-leg table

| Leg | Command (shape) | Collected / failed | Digest (form, sha256, n) | Verdict |
|---|---|---|---|---|
| BASE `f7149382f` (Phase A, git-archive export + root conftest, SW=1, 16 shards, `-n 4`) | Phase A `commands.txt` §S4/S5 | 48,603 / 693F+139E | NODE-ID-ONLY `c664bba54a9f431e2b6560a58d3e88680fdd8a2d7265ce2d8879de06b5c3a291` n=832 (9 entries carry glued LOG suffixes — see canonicalization) · GREP-FULL `272b69f7…` 857 · BARE-ID `0157a111…` 857 | COMPLETE (reference) |
| **FIX `f8e02205d` SW=1 (T-5/T-6/T-13)** — 17 shards: base shards ∩ HEAD (3300/3300/3295/3293/3242/3289/3300/3264/3294/3296/3296/3281/3255/1972/3158/766) + head-only shard_016 (109); `timeout 1750 env -u <51 names> … ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS=1 ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY=1 … .venv/bin/python -m pytest -p no:cacheprovider -p no:randomly "${NODEIDS[@]}" -q --tb=short -rEf -n $NPAR --basetemp=…`; driver via `proc_run`, janitor on | **48,710** / 47,506 passed, 690F, 139E, 367S, 8 xfail; closure Σ == 48,710 (residual 0) | NODE-ID-ONLY `4a945bfd69868a94021b0ff83341efc1c1e5f530fc6ab595ab863a8938367a23` n=829 · GREP-FULL `4bb9fcabfc209f6dccd1c603e6882e0525b62d6038e773dbc455f87f30152f7f` n=851 · BARE-ID `8f372bbd94fd0f72728a36f4d71a67f1cc92df414e7fcaf483f513d8970ca9eb` n=851 (shas recomputed by the tester) | Leg COMPLETE; elapsed **3 h 23 m** (90-min advisory BREACHED — reported); peak RSS 2,273 MB (primary tree only); NPAR 4→2→1 (RAM-guard OOM-kill of the driver unit 05:48Z + shard_005 SIGTERM rc=143) |
| **comm (T-7)** `LC_ALL=C` both legs, canonical node-id sets | raw: net-new 100 / fixed 103 / both 729 → canonical (prefix-mapped to the collected set): **net-new 83 / fixed 86 / both 746**; `cmp` rc=1; `sweep_digest_verdict.sh` rc=1 (bareid NET-NEW = 102 raw) | — | — | **FAIL** (after T-8: 2 net-new reds remain) |
| **T-8 (HEAD side, 3× isolated, `-n 0`)** | 83 net-new nodes: **2 RED 3/3 (lane)**, 3 RED 3/3 (environment), 1 RED/GREEN/GREEN (load), **77 GREEN 3/3 (sweep-only)**; 103 fixed nodes: batch 3× green (105 batch-confirmed + 3 isolated green), 7 base reds still red in isolation (not regressions) | — | — | classified per node (table below) |
| **T-8 (base side)** | the 2 FAIL nodes → GREEN 3/3 at base (6/6 `1 passed`); T-16 (ii) base-only nodes 3× at base | — | — | confirms the 2 reds are genuine net-new |
| **STAY-GREEN T-9** (SW=1) | 17 named pins **17 passed**; 11 stay-green files **377 passed**; PASSED set vs base 377: differs only by the 2 renamed classifier ids | — | — | **PASS** |
| **MUTATION T-10** (gitless tip copy; 25 rows: M2 M14 M21 M23 M26 M27 M30 M41–M49 M50 M51 M52 M53 M54 M55 M56 M57 M58) | **25/25 RED-as-stated**; measured `sha.before == sha.after` (full 64-hex == tip shas: graph `8dd2f79a…`, tph `7fe80caa…`, classifier `7e01f392…`), `sha.mutated ≠ before`; 26 diffs; re-run GREEN rc=0 on every row | — | — | **PASS** (first pass had 24/25 diffs missing + matrix-copied sha cells → evidence repaired and re-verified) |
| **PRE-FIX RED REPRO** (`9b33306b4`'s 4 `daemon/` files overlaid on the tip copy; tip's tests) | `TestAssemblyArms` 6F/1P + `test_w4_reid_fresh_path` 3F/15P = 9 failed / 16 passed: `assert 4 < 3`, `assert 2 == 1` ×2, `assert 1 == 0` (+5 more pre-fix failures); overlay shas == `git show 9b33306b4:<path>`; restore == tip; re-run **25 passed** | — | — | **PASS** |
| **ORIGINAL SYMPTOM** — `tests/unit/tool_pairing_history/test_reid_fails_at_base.py`, 3 shapes × {payload, arity, wire} | base (overlay in the base export): **9/9 FAILED on the empty-id / arity assertions** (no import/collection error); tip (SW=1): **9/9 PASSED**, the 9 ids identical | — | — | **PASS** (RED at base → GREEN at tip) |
| **T-14 scoped OFF** (11 lane files, SW1=SW2=0) | **107 passed**; five OFF behaviours mapped to 5 green nodes; harvest WARN with an UNMATCHED tool-ish body: PRESENT with SW2 OFF **and** PRESENT with SW2 ON (ungated); a MATCHED body is typed before the harvest branch (short-circuit, by design) | — | — | **PASS** (lane-suite scoped; no whole-tree OFF identity claimed) |
| **T-16 (i) corpus SW=0** (9 files) | collected **222 == 222** (> 0); HEAD 222 passed (`--timeout=0`: `test_apply_ceiling_rule_matches_reference[12]` runs 28.3–30.3 s, over the 30 s default); base re-run with the same flag 222 passed; corpus sha256 identical 9/9 | digests ∅ == ∅ (`e3b0c442…`), `cmp` rc=0 | **PASS** (non-vacuous by counts; the plan's "1 base red" is a composition artefact — Phase A's shard run, see `off-legs/base/adjudication/`) |
| **T-16 (ii) composition-matched shard_000 SW=0 `-n 2`** (because (i) is ∅==∅) | HEAD 71F/11E; canonical 82 vs 82; common 77; head-only 5 / base-only 5 — ladder 3×: 4 head-only GREEN 3/3, 1 (`test_wc_wake_pure_hang…`) RED(error) 3/3 on BOTH sides (langgraph `Checkpoint` ImportError — environment); base-only: 3 RED 3/3 at base (git-less export: `git rev-parse`/`git diff` unavailable), 1 GREEN 3/3, 1 (`…ae_anchors`) RED 3/3 at base (git access) | — | — | **PASS** — no diff attributable to the lane or to D50 (1)–(5)/N4; all 10 are unrelated infra tests, environment/composition class. The lane's s1 node is red on both sides under SW=0 (OFF reproduces base). |
| **PACKS T-2** | 3 rows registered in `.agents/tester/PACKS.md` (`tool_pairing_lane_unit_test` 84 nodes, `tool_pairing_lane_integration_test` 23, `llm_error_classifier_unit_test` 125); group 232 passed in 7.17 s | — | — | **PASS** (rows applied; one earlier application was lost to a worker post-run restore race and re-applied — verified persisted) |
| **W5 belt reachability** (execution) | healthy 4-message payload returned as the SAME object, no raise; `[]` and `None` raise `ValueError` naming the caller site; mixed no-AIMessage payload pin green; W4 fresh-path marker write covered by M52 (RED-verified) | — | — | **PASS** |

### T-8 net-new classification (83 nodes)
| Nodes | 3× | Class | Evidence |
|---|---|---|---|
| `test_no_env_flag_remnants…[CHECKPOINT_BLOB_PRUNE_DESTRUCTIVE]`, `[…_DRY_RUN]` | RED/RED/RED | **NET-NEW RED (lane)** | lane-committed node list names the retired flag; green 3/3 at base |
| `test_source_gc_repository…test_the_frontend_ui_lane_drift_is_confined_to_the_allowlist_at_the_tree_level` | RED 3/3 | environment artifact | shells `git diff 858a85e31..HEAD -- frontend/`: vacuously green in the gitless base export; the drift set is identical at base (81 files, set-diff 0); lane touches no `frontend/` path (renamed upstream vs the base-red sibling `…sanctioned_lane_hunks`) |
| `test_nest_report_rest_route…test_the_metrics_router_source_is_untouched_by_this_lane` | RED 3/3 | environment artifact | same gitless class — already QUARANTINED as a vacuous-base pin; lane touches no `daemon/routers/` path |
| `test_husk_recovery_observed_dedup…test_ac_c31f_the_prune_runs_at_most_once_per_interval` | RED 3/3 | environment artifact | host-uptime dependent (host rebooted 2026-12-17T22:34Z between the legs) |
| `test_compaction…test_apply_ceiling_rule_matches_reference[12]` | RED/GREEN/GREEN | load | ~30 s test at the default-timeout boundary; `test_compaction.py` byte-identical base→tip |
| 77 others (`test_retire_stage_trees.py` ×25, `routers/test_slash_commands_router.py` ×13, `routers/test_work_router.py` ×7, `test_vscode_routing_e2e.py` ×7, …) | GREEN 3/3 | sweep-only (composition/load) | no FAILED/ERROR in any isolated run |

### The two renamed classifier tests (D51 expected churn) — exact classification
`test_2013_invalid_params_terminal` → `test_2013_invalid_params_typed_pairing_invalid`; `test_invalid_params_2013_stays_untyped_terminal` → `test_invalid_params_2013_typed_not_usage_limit`. Old ids: ABSENT from the HEAD collection (`removed_or_renamed.txt`, dropped from shard_009 — never passed to pytest). New ids: collected (shard_016), GREEN in the fix sweep, GREEN isolated (2 passed), GREEN in T-9 (SW=1). They are **renamed**, not net-new red. Hygiene finding (non-blocking): under an ambient `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY=0` they go RED (they assert the ON behaviour and carry no explicit SW2 pin — test-plan §5.3 asks switch-dependent tests to pin the getter).

### Digest canonicalization (new trap, recorded as POK `digestglue-01-canonicalize-vs-collected`)
pytest glued newline-less daemon LOG lines onto the next `FAILED` line (e.g. `…::test_root_serves_index_html` + `message_processing_errors: could not import …`): 9 entries in the Phase A base NODE-ID-ONLY digest and 8 in the fix digest carried such suffixes; 9 raw base ids aborted the first fixed-set batch at collection (rc=4). Both digests were prefix-mapped against the collected node-id sets (`fix-leg/run/canon_compare.py`) BEFORE `comm`; raw counts (100/103/729) and canonical counts (83/86/746) are both recorded.

### Deviations / budget (reported, not acted on silently)
- Elapsed 3 h 23 m vs the 90-min Tier-2 advisory: the fleet RAM guard OOM-killed the proc driver at 05:48Z (NPAR 4→2) and SIGTERMed shard_005 (rc=143, → NPAR 1); the per-node bisection of a 3,289-node shard (~3.3 h) was abandoned for a second runner that re-ran the dead shard whole; ~40 min of polling was refused by `budget-reservation-saturated`. `progress.tsv` was reconciled to 17 rows afterwards (005–016 had `CLAIMED` rows).
- Peak RSS is measured for the primary tree only (2,273 MB at NPAR=4); shards 005–016 ran unsampled (ledger cells 0 = unmeasured).
- The base leg ran in a GIT-LESS export (commissioned shape, POK base-leg-01/02): git-shelling pins are vacuously green at base and appear as net-new at HEAD in a worktree — 2 of the 3 artifact reds. For corpora with git-dependent pins the base side should be a detached worktree (T-3) or those pins pre-excluded (POK `base-leg-03-gitless-export-vacuous-git-pins`).
- HEAD T-16 (i) needed `--timeout=0` (one 30 s-boundary test); base re-run with the identical flag for parity (222 passed).
- The first mutation pass lacked 24/25 diffs and carried matrix-copied sha cells; the evidence was regenerated (26 diffs, measured shas) and M53/M56/M57 re-run RED→restore→GREEN before acceptance.
- The s1 base red (`test_tool_pairing_original_symptom.py::…test_s1_symptom_reproduction_w1_disabled`) is composition-dependent: red only when shard_000's files span both halves (prime suspect `…_v2.py`, cross-half interaction; not uniquely pinpointed); green alone and in the 9-file corpus on both legs.

### ensure.md status (scoped to the change set)
- Core/Critical "No regressions in changed packs — every pack in the blast-radius change set PASS": the three lane packs PASS (PACKS rows above). **PASS.**
- Core/Critical `concurrency_atomic_unit_test` / "No sync DB calls on the event loop": out of this change set's blast radius (the lane touches `daemon/{graph,config,llm_error_classifier,tool_pairing_history}.py` + tests); their test files were inside the whole-tree fix leg with no net-new reds among them. Not run as packs.
- Core/Critical `dev.sh --timeout-graceful-shutdown 10`: static item, `dev.sh` untouched by the lane. Not run.
- Release Gate: not applicable (no release; staging/promote are not this gate's).
- Improvement notice: the pre-exclusion registry names `tests/performance/test_message_api_cost.py` (>300 s solo) but the whole-tree collection INCLUDES it (6 `ERROR` nodes on both legs — identical, so harmless here). Either exclude it at collection or update the registry so the gate's slicing proof matches the registry.

### Not run / not verified
- Base-side isolation for the 77 sweep-only and 3 artifact net-new nodes (base export is gitless; the artifact classification rests on HEAD-side 3× isolation + static git evidence).
- Final `halfA + v2-only` confirmation of the s1 cross-half interferer (budget; the cross-half classification stands on the completed bisection rounds).
- M29 (PIN-DID-NOT-TRIP) and the matrix's 37 other rows were not re-executed (25 of 62 commissioned: 4 required + M14/M27 + M41–M49 + 10 sampled).
- No reviewer verdict (`T-15`/`AC5.10`) — the reviewer gate is a separate artifact owned by the reviewer, not by the tester.

### Action needed
- [ ] **Developer/leader:** remove `research/base-collected-nodes.txt` from the tracked planning dir (or add the dated supersession note) → new tip → tester re-runs `tests/unit/test_no_env_flag_remnants.py` + the `.agents/`-scanning pins and refreshes the fix digest (no whole-tree re-run: docs-only under `.agents/`).
- [ ] Hygiene (nice-to-have): pin SW2 ON in the two renamed classifier tests.
- [ ] Record `test_apply_ceiling_rule_matches_reference[12]` (~30 s) as a default-timeout-boundary test (flaky under load).
- [ ] Pre-existing (not lane): `test_wc_wake_pure_hang…` ImportError on `langgraph.checkpoint.base.Checkpoint` in isolation.

### Evidence (ephemeral split — `tester/RESULTS/evidence/**` is routed to `.ephemeral/`)
- Fix leg: `.ephemeral/tester/RESULTS/evidence/tool-pairing-empty-id/fix-leg/` (commands, fences, driver/parallel runner, nodes, shards 000–016, progress ledgers, digest 3 forms + sha256sums, comm.* + canon.*, sweep verdict, t8 classifications + batch/isolate outputs, ram-notes, projection, df/free); full `.out` in `/home/nea/.ens-scratch/tool-pairing-empty-id/fix-leg/run/`.
- Mutation: `…/mutation/` (results TSV, rows/<M>/{mutation.diff, red.out, green.out}, prefix/{red*,green}.out + sha256.txt, tip-sha256.txt, fence).
- Base side: `…/off-legs/base/` (pristine, t16.*, t9.*, symptom.*, corpus.sha256, adjudication/).
- HEAD side: `…/off-legs/head/` (t16.*, adj.* + ladder + cross, t14.* incl. harvest unmatched, t9.*, symptom.tip.*, w5.*, t8base.*, packs.tsv, durations.*).
- PACKS: `.agents/tester/PACKS.md` block `tool-pairing-empty-id-packs-20261218`.

### Code changes summary
None to product/test code. Tester writes (uncommitted, untracked/modified in the lane worktree): this document, `LESSONS/2026-12-18-tool-pairing-empty-id-gate.md`, the `.agents/tester/PACKS.md` block, the `.ephemeral/…` evidence trees; Phase A RESULTS path correction. No git writes anywhere; the tip is unchanged (`f8e02205d0fb…`, tracked status clean apart from the PACKS.md block). Throwaway tip copies removed; the base export + venv are KEPT (pristine) until the re-gate is done.

### Overall status
- Fix leg sweep: ✅ COMPLETE · T-7 net-new: ❌ **FAIL (2 lane-caused reds)** · T-8: ✅ classified · T-9: ✅ · T-10: ✅ 25/25 · T-14: ✅ · T-16: ✅ (i)+(ii) · T-2: ✅ · Original symptom: ✅ RED→GREEN · Pre-fix repro: ✅ · W5 belt: ✅
- **Gate: NOT READY** — one docs-only fix (the committed node list) stands between the tip and a PASS.

---

# ADDENDUM — SCOPED RE-GATE on NEW TIP `604420fc0` (2026-12-18, ~14:00Z–14:40Z)

New tip: `604420fc015f86795d1af9ac9c501dbc56d2f18d` (frozen; asserted == HEAD before and after the leg; tracked status EMPTY before/after). Worker: `c996c6a7-b1b6-43eb-be71-00736d8add5a` (revived with the fix-leg context). Evidence: `.ephemeral/tester/RESULTS/evidence/tool-pairing-empty-id/fix-leg/regate-604420fc0/` (41 files).

## Delta `f8e02205d..604420fc0` — EXACTLY 4 files (tester-verified `git diff --name-status`)
| Status | File | Effect on the gate |
|---|---|---|
| D | `.agents/shared/planning/tool-pairing-empty-id/research/base-collected-nodes.txt` (48,603 lines) | removes the retired-flag-carrying node list → the T-7 FAIL cause |
| M | `…/research/base-digest-meta.md` (+10/−) | pointer to the regeneration command + evidence copy, written without the flag stem |
| M | `…/research/mutation-matrix.md` (2 lines) | top block → 62 rows / 61 RED / M29 sole PIN-DID-NOT-TRIP (stale-summary note resolved) |
| M | `tests/unit/test_llm_error_classifier.py` (+18/−) | §5.3 SW2-ON monkeypatch pin on the two renamed 2013 tests |

## Re-gate per-leg table (FIX-LEG config: SW1=SW2=1, canonical 51-name fence, `$WT/.venv`, `-p no:cacheprovider -p no:randomly -q --tb=short -rEf`)
| Re-run leg | Collected / failed | Verdict |
|---|---|---|
| `tests/unit/test_no_env_flag_remnants.py` whole file (`-n 0`) | 10 / 0 (10 passed, rc=0) | **PASS** |
| `[…CHECKPOINT_BLOB_PRUNE_DESTRUCTIVE]` 3× isolated | 3 runs / 0 | **GREEN 3/3** |
| `[…CHECKPOINT_BLOB_PRUNE_DRY_RUN]` 3× isolated | 3 runs / 0 | **GREEN 3/3** |
| `tests/unit/test_llm_error_classifier.py` whole file (SW=1) | 125 / 0 (125 passed) | **PASS** |
| the two pinned ids `test_2013_invalid_params_typed_pairing_invalid`, `test_invalid_params_2013_typed_not_usage_limit` 3× isolated | 6 runs / 0 | **GREEN 3/3** each |
| classifier file at ambient **SW=0** (`…REID_EMPTY_IDS=0 …SIGNATURE_FAMILY=0`) | 125 / 0 (125 passed) | **PASS** (hygiene claim verified: ambient sensitivity removed) |
| classifier collected ids vs the f8e02205d collection | `g2.ids.diff` = 0 bytes; old ids absent (0 hits), new ids present (2) | **PASS** — node set identical; PACKS count stays 125 |
| ALL 184 test files referencing `.agents/shared/planning`, ONE invocation (`-n 2`, `timeout 1750`, proc_run) | 7,046 passed / 42 failed / 78 errors / 36 skipped in 1,065 s; comparison population = the 22 files with ≥1 red at f8e02205d (123 ids): **NEW reds = ∅**; GONE = the 2 env-flag nodes + `tests/unit/agents/test_aegis_security_family.py::…test_t38_three_cwd_byte_identical` (environment-dependent: asserts the live-install releases root; passes in isolation) | **PASS** |
| `tests/packs/ram_guard_phase6_mutation_matrix.py` (names the modified research files) | under `tests/packs`, excluded from collection by the gate's ignore | recorded, not run |

## Refreshed FIX-LEG digest (same grep→sed→`LC_ALL=C sort -u` pipelines; f8e02205d lines of re-run files replaced by the new runs' lines)
| Form | sha256 | n |
|---|---|---|
| GREP-FULL | `da5c5a56424c5540c822ee1b34a0c7a525d56fc6ab76cdb4b318a4b129b88562` | 850 |
| BARE-ID | `1a74cfd46cd0fc13c2390d1984b2ade5033f85f0bde62629657a11d80899c738` | 850 |
| **NODE-ID-ONLY** | **`2320851f7f98f712c357ddb6bcbfdf3cf21beb8e23f15452898a8480541e0742`** | **826** |

`comm -13 base fix.v2`: raw 98 / **canonical 81** (fixed 87, both 745). Tester re-check: canonical 81 == the adjudicated set — 3 environment (`…frontend_ui_lane_drift…`, `…metrics_router_source_is_untouched…`, `…husk_recovery…c31f…`) + 1 load (`…apply_ceiling_rule_matches_reference[12]`) + 77 sweep-only GREEN 3/3 — **set difference ∅ both ways ⇒ ZERO unadjudicated reds ⇒ T-7 PASS**.

## Carry-over proof
The delta is the 4 files above; every other test file is byte-identical between `f8e02205d` and `604420fc0`, so every node's f8e02205d whole-tree result carries over. The only nodes whose inputs could change are (i) the classifier file's 125 nodes — re-run above; (ii) readers of the deleted node list and the two modified research docs — covered by the 184-file re-run (NEW = ∅). Corpus boundary: `git diff --stat f7149382f..604420fc0` over the nine T-16 files = 0 lines ⇒ T-16 (i)/(ii), T-14, T-9, the original-symptom proof, the W5 belt check and the mutation leg's 24 non-classifier rows carry over unchanged (the mutation rows touch `daemon/` only; the classifier test file change does not alter any mutation row's test node set — M10/M11/M26/M27/M30/M36/M39/M57 target `tests/unit/tool_pairing_history/test_pairing_classifier_signatures.py` and `tests/integration/test_tool_pairing_new_signature_e2e.py`, byte-identical between the tips).

## Cleanup
`out-bisect/`, `pytest-tmp/`, `pytest-tmp2/`, `regate/pytest-tmp/` removed from the fix-leg run tree (1.6 G → 128 M); the base export + venv and all evidence trees are KEPT.

## OVERALL GATE VERDICT for tip `604420fc0`: **PASS**
- T-7 net-new after adjudication = **∅ unadjudicated** (the 2 lane-caused reds are fixed: GREEN 3/3 at the tip, and the whole `.agents/shared/planning`-reading population shows no new red) ✅
- Carried over from `f8e02205d` (byte-identical files): T-5/T-6/T-13 sweep + closure (48,710 nodes) ✅ · T-8 classification (3 env + 1 load + 77 sweep-only) ✅ · T-9 stay-green (17/17 pins, 377 passed) ✅ · T-10 mutation 25/25 RED-as-stated with measured restore shas ✅ · pre-fix RED repro ✅ · original symptom RED@base → GREEN@tip (9/9) ✅ · T-14 scoped OFF (107 passed, 5 OFF behaviours, harvest WARN ungated) ✅ · T-16 (i) 222==222 + (ii) composition-matched, no lane/D50-attributable diff ✅ · T-2 PACKS rows ✅ · W5 belt ✅
- Re-verified at `604420fc0`: env-flag file 10/10 ✅ · classifier 125/125 at SW=1 and SW=0, id set unchanged ✅ · 184-file planning-reader population NEW=∅ ✅
- Disclosed, non-blocking: 3 environment-class reds exist only because the Phase A base export is gitless (2) / the host rebooted between legs (1); 1 load-boundary test (~30 s); `test_wc_wake_pure_hang…` ImportError (`langgraph.checkpoint.base.Checkpoint`) in isolation on both sides (pre-existing); the reviewer verdict (T-15) is the reviewer's artifact, outside this gate report.
- **READY for the reviewer gate / next step (not for the tester to merge, push, bump or stage).**

Process note: the PACKS.md registration was reverted twice by concurrent worktree operations on the frozen-tip lane (13:36Z, 13:45Z — the developer's T-7 fix commit); a durable copy of the block is kept at `RESULTS/2026-12-18-tool-pairing-empty-id-packs-block.md` and the block was re-applied after the re-gate.
