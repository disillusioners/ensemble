# Phase 1a — Blueprint scope-trimming for roles WITHOUT `blueprint_get` — Verification Report

- **Date**: 2026-11-30 (UTC)
- **Lane**: `feature/token-cost-p1a-blueprint-scope` (Token Cost Optimization, Phase 1a)
- **Worktree**: `<worktree>`
- **HEAD at verification**: `d1b7b0f8e98c8999888b4e2b4341ef86becc6970` (round 1) · **round-3 re-run: commissioned tip `83b9a7b4ba9f7dd2ce032b2b84d0ec865921fa7a`, verdict carried forward to `ad5c6342665ed962eb8dacef45807920eb482c03`** (docs-only drift — see §14) · **round-4 re-run: commissioned tip `05330d86f7bb2d4de9cb3deb993a1b00c4d94b9e`** (see §15)
- **Base**: `10f4a0261ae36d4c45f89af8c7006846d11a0e49` (= `origin/latest`)
- **Range**: 28 commits, 61 files changed, +20,361 / −103 (the developer's handoff said "17 implementation/test commits" — **stale**; all 28 are `giter`-authored lane commits, contiguous 03:29→08:14 UTC, `origin/latest == base` exactly)
- **Tier**: **Tier 1** (blast-radius dual-side FAILED-digest leg) — mechanically confirmed: **0** of the 6 Tier-2 core-seam paths appear in the diff. Release Gate **not warranted**.
- **Plan**: `.agents/shared/planning/token-cost-optimization/phase1a-plan.md` (AC1–AC17; sha pins re-pinned in the committed plan — every sha below taken from **committed artifacts**, never plan prose)
- **Method receipt**: `.agents/tester/RESULTS/2026-11-29-token-cost-phase0-verification.md` §7 (540-node D2 set, BARE-ID digest, FC9 rule)
- **Tester instances**: G1 `380f6590` · G2 `a587705d` · G3/G6b `116d3d47` · G4 `3fdffe6e` · G5 `18b147f9` · G6a `95bd0d75` · G7 `8b42d59d` · G8 `4e4d8831` · ensure `92229626`
- **Evidence**: `.agents/tester/RESULTS/2026-11-30-token-cost-phase1a-verification/` (logs `*.txt`, probes `probes/*.py`)

---

## 0. VERDICT

**READY — all 9 gates PASS on the declared blast radius; no Phase-1a defect found.** Two out-of-T3 production observations and one pre-existing pack-script defect are recorded (§7).

| Gate | Result | Receipt (short) |
|---|---|---|
| G1 Tier-1 dual-side NET-NEW | ✅ **∅** | 540 nodes both legs; digests byte-identical `889a7507…7d4e`; D1 41/41 |
| G2 golden suite unchanged | ✅ PASS | 11/11 both legs ×2; file sha `faac4131…` unchanged |
| G3 FC9 unchanged (both legs) | ✅ PASS | BASE→HEAD growth **0 tok / 0.0000 %** on all 4 roles |
| G4 new lever in both states (2×2) | ✅ PASS | 4 column digests; scope-OFF cells == BASE 51/51; AC15 artefact re-derived byte-identical |
| G5 Phase-0 levers re-verified | ✅ PASS | 126 HEAD / 108 BASE truth cells, **mismatches 0**; quick_wins 32/32, fc9_baseline 6/6 |
| G6 AC1–AC17 matrix | ✅ PASS | AC1/4/5/6/7 (1,344 renders, 0 violations) + AC10/11/13/14/16/17 |
| G7 plain-clone reproducibility | ✅ PASS | 41/41 in a true `git clone`; AC8 mutation RED→restore→GREEN on both rule sides |
| G8 absolute-host-path sweep | ✅ PASS | evidence set: C1–C5 = **0**; C4 = 0 tree-wide |
| G9 pack registration | ✅ done | `token_cost_phase1a_blueprint_scope_unit_test` (41 nodes) + 6 companion legs |
| ensure.md Core | ✅ PASS | Critical 4/4 · Important 2/2 · net-new ∅ |

---

## 1. Scope Decision

**Full suite NOT run.** Change set = 61 files: 20 `daemon/` (+1,403/−64), 33 `tests/` (30 new fixtures + harness + new suite), 8 `.agents/` (plan set, approver tracker, 3 new receipts). No core seam touched ⇒ **Tier 1** + the changed packs + ensure.md Core. This is the same scope discipline the Phase-0 cycle used (its D2 comparable set is reused verbatim), so the NET-NEW comparison is against a proven baseline.

---

## 2. G1 — Tier-1 dual-side leg (BASE `10f4a0261` vs HEAD `d1b7b0f8e`)

| Leg | Tree | Collected | Passed | Failed | Skipped | rc | Runtime |
|---|---|---|---|---|---|---|---|
| BASE | detached `<scratch>` @ `10f4a0261` | **540** | 534 | 5 | 1 | 1 | 64 s |
| HEAD | worktree @ `d1b7b0f8e` | **540** | 534 | 5 | 1 | 1 | 64 s |
| HEAD (D1) | `tests/unit/test_blueprint_scope.py` | **41** | 41 | 0 | 0 | 0 | 7 s |

Per-file node counts identical on both legs (540 = 209 + 83 + 49 + 23 + 17 + 17 + 15 + 14 + 14 + 12 + 9 + 9 + 5 + 5 + 5 + 14; slicing proof in `G1_*_collect.txt`).

**BARE-ID FAILED digest** (`^(FAILED|ERROR)`, prefix+suffix stripped, sorted): BASE `889a75075a90c88aff71adce4ac8c15bea16ec0eac91d3a0c29283856f0b7d4e` · HEAD `889a75075a90c88aff71adce4ac8c15bea16ec0eac91d3a0c29283856f0b7d4e` → `cmp` rc=0.
**NET-NEW = ∅ · BASE-only = ∅.** The identical digest is also the Phase-0 post-fix baseline (`889a7507…7d4e`) — the debt set is unchanged from the prior cycle.

**Baseline debt (both legs, all 5 QUARANTINED):**
1. `tests/tools/test_bash_spawn_stamp.py::TestStampContract::test_explicit_off_byte_identical_env_no_row`
2. `tests/tools/test_bash_spawn_stamp.py::TestWriterUnsetOrdering::test_instance_id_none_never_stamps`
3. `tests/tools/test_proc_secret_env.py::TestProcZeroChange::test_no_overlay_byte_identical_to_p1`
4. `tests/unit/tools/test_instance_tools.py::TestRegistration::test_planner_and_tester_resolve_subtree_messages_via_registry`
5. `tests/unit/tools/test_instance_tools.py::TestSubtreeStatusRegistration::test_leader_planner_tester_opt_in_via_production_seam`

Mode: serial (no `-n` ⇒ no `no_xdist` skip trap), default `addopts -m 'not integration and not postgres and not slow'`, `--tb=short -q -p no:cacheprovider`, per-leg `timeout 300`. Provenance asserted per leg (`<scratch>…` and `<worktree>/…`). Teardown proven: worktree removed, `worktree list` count 0, dir gone, FAKE_HOME removed, worktree porcelain unchanged.

---

## 3. G4 — 2×2 kill-switch matrix (51 receivers; column digest = sha256 over the sorted 51 per-role sha256)

| Cell (HEAD) | Column sha256 | Composition | vs BASE |
|---|---|---|---|
| PROG=unset × SCOPE=unset | `c11d11a2155d54b0003f57e1b4fd11b9f82f344326060d76d8bcc1eaceb74fd9` | 3 compact + 47 scoped (9,092 ch = 33.07 % of 27,494) + 1 full (`watcher`) | the only behavioural delta |
| PROG=unset × SCOPE=0 | `b1069c8465a1fd1e5b66791c6da9b5e233a41011063d5ff611229881ad59b54c` | 3 compact + 48 full | == BASE prog-unset, **51/51** |
| PROG=0 × SCOPE=unset | `50788a083c8c4cdae9624f63837ffe1edbe16c2de39139384c630be1a94adf88` | 51 full | == BASE prog-0, **51/51** (AC15) |
| PROG=0 × SCOPE=0 | `50788a083c8c4cdae9624f63837ffe1edbe16c2de39139384c630be1a94adf88` | 51 full | == BASE prog-0, **51/51** |

- **(a) tool-bearing (AC2/GR3) PASS** — explorer/tester/wanderer match BASE in every like-progressive cell; the scope lever is a no-op for them (C1==C2, C3==C4). *Adjudication:* a literal "byte-identical in EVERY cell" reading fails **by design** — `ENSEMBLE_BLUEPRINT_PROGRESSIVE=0` is the plan's documented master restore of the full block for **every** role (§4.7 rows 2/4). The plan's own AC2 wording ("before and after the change, in scope ON and scope OFF states") is the governing form and it PASSES.
- **(b) scope OFF ⇒ today (AC3/GR4) PASS** — 0/51 differ in both scope-OFF cells.
- **(c) PROG=0 × SCOPE=ON ⇒ today (AC15) PASS** — 0/51 differ.
- **(d) only behavioural delta PASS** — 47 roles scoped; 4 identical: `watcher` (§4.5 rule 7, capability ambiguous) + the 3 tool-bearing (routed to the unchanged compact index).
- **AC15 artefact** — committed `.agents/shared/planning/token-cost-optimization/phase1a_progressive_off_tokens.json` sha `23c356d27ddc7945a123c07f84713cf75e8fdc6b8e710f5ee53a142d890d1f27`; independent re-run `--current --blueprint-legs-progressive 0 --output <scratch>…` (rc=0) **byte-identical**; 51/51 chars match BASE prog-0 renders. All committed receipts byte-identical before/after the re-run.
- Population census: 57 `meta.json` − **4** `_`-prefixed dirs − 2 opt-outs (`blueprinter`, `kb-writer`) = **51** (3 tool-bearing + 47 scannable + `watcher`).
- Cross-check: probe C1 scope-on shas == the developer's committed `phase1a_current_tokens.json` scope-on shas **51/51**.

---

## 4. G6a — scoped-render content matrix (AC1/4/5/6/7), 1,344 renders = 48 tool-less roles × 28 corpus texts

| AC | Verdict | Evidence |
|---|---|---|
| AC1 | ✅ | `blueprint_get` **0**, fixture row ids **0**, UUID shapes **0**, long-hex **0** (the fixture carries 5 `<blueprint-id-N>` placeholders ⇒ the check is non-vacuous) |
| AC4 | ✅ | 216 fail-open renders, **all byte-identical** to the full-verbatim reference; per-rule: rule 1 (task-text floor) 192, rule 7 (ambiguous capability) 24, rules 2/3/4/5/6/8 **0** |
| AC5 | ✅ | 0 violations — one `✓ {name} (score, source) — {k} sections omitted` per omitted blueprint (k == its paragraph count), one `- {title}` per omitted paragraph, titles ≤ 101 ch, header retained/total consistent, `For more detail read:` kept for retained / absent for omitted |
| AC6 | ✅ | 0 violations — every retained paragraph a **whole** member of `split_paragraphs(source)`; every other paragraph **absent** (no partial / front-slice) |
| AC7 | ✅ | Core body byte-identical in **all 1,128** scoped renders |

`watcher` is the only role never scoped (rule 7). Fallback = 4/28 corpus texts (floor rule) — independently matches the developer's 14.29 %.

---

## 5. G3/G6b — FC9 (both legs) and the AC13 band

**FC9** (`growth_tokens ≤ max(10,000, 0.25·baseline)` ∧ `growth_pct ≤ 0.25`):

| role | BASE | HEAD | growth | pct | verdict | within-tree base→current |
|---|---:|---:|---:|---:|:--:|---:|
| leader | 20,203 | 20,203 | 0 | 0.0000 % | ✅ | −4,384 (−17.83 %) |
| developer | 15,391 | 15,391 | 0 | 0.0000 % | ✅ | −4,384 (−22.17 %) |
| reviewer | 17,678 | 17,678 | 0 | 0.0000 % | ✅ | −4,384 (−19.87 %) |
| tester | 19,829 | 19,829 | 0 | 0.0000 % | ✅ | −4,384 (−18.11 %) |

**AC13 band — independently re-measured** (harness renderer + both tiktoken encoders, 28 corpus texts):

| basis | mean | median | worst | best | fallback | developer record | band | verdict |
|---|---:|---:|---:|---:|---|---|---|:--:|
| o200k_base | **3,314.464** | 2,716.5 | 6,903 | 1,501 | 4/28 = 14.29 % | 3,314.464 / 2,716.5 / 6,903 / 14.29 % | ≤ 3,452 ⇒ 137.5 tok headroom; 51.999 % smaller than 6,905 | ✅ |
| cl100k_base | **3,293.107** | 2,696.0 | 6,862 | 1,484 | 4/28 | 3,293.107 / 2,696.0 / 6,862 | — | ✅ |

Exact agreement with the committed snapshot, the calibration file and the re-pinned plan (`τ=.70 → 3,314.5 HIT`). The 11 headline tool-less roles are role-invariant (query-gated, per AC13 ii). Frozen τ = **0.70** (ratified deviation from the plan's 0.40).

**Receipt integrity:** default `--baseline`/`--current` wrote **nothing** ("no output path requested"); all 8 committed JSONs byte-identical before/after — `phase0_baseline faa029a1…`, `phase0_current 54ca0c07…`, `phase1a_baseline 5354852c…`, `phase1a_current 83ec6227…`, `phase1a_progressive_off 23c356d2…`, fixture `1bb0b335…`, calibration `791b164d…`, corpus manifest `53115781…`. Two fresh `--output <scratch>` runs both reproduce `83ec6227…` byte-for-byte (139,998 B) ⇒ deterministic and equal to the committed receipt.

**AC10** — base harness sha `a6814a58fbfd9a00157b75f24bee0ebacc064461d40a23b053654385e2543e68` ✓; synthetic full-verbatim render 25,161 ch / `6879cd192a8e7bd583ae001af062eab5c90b9ea9e52f7a7e13139a996cb54353` ✓ (4,464 cl100k / 4,463 o200k); sibling keys present in all three 1a snapshots and absent from both phase-0 receipts; phase-0 top-level key sets BASE == HEAD (6 keys).
**AC11** — import guard PASS (`context_messages=<worktree>/…`); trap demonstrated (neutral CWD, venv python, no `PYTHONPATH` ⇒ stale `<abs-path>/…`); 4 import-guard tests PASS / 37 deselected; snapshots carry both encodings + basis + the scrubbed tree path.
**AC14** — compact-renderer source sha BASE == HEAD `edc6ba0d…` (1,086 ch); rendered output sha BASE == HEAD `566fa7e3…` (369 ch / 83 tok); no hunk alters the compact renderer body or the tool-bearing branch.
**AC17** — fixture blob `1bb0b335a9ca14749594fdf69901bc1cbe9da7bddf91d743bfbbaa219336d8fd` (36,774 B, row_count 5, export_time 2026-11-30T02:59:58Z, content 22,691 ch, scrub `tc-p1a-fixture-scrub-v1` 9 replaced / 0 remaining / 1 exempt header digest); verified in-code by `load_real_set_fixture()` on every harness run. `PENDING_REPIN` occurs **zero** times tree-wide ⇒ re-pin closed.

---

## 6. G7 — plain-clone reproducibility + AC8 mutation proof

Plain `git clone` (git-dir `.git`, absent from `worktree list`) at `d1b7b0f8e`: **41 collected / 41 passed** in 3.27 s (serial, default addopts, 0 deselected, no `no_xdist` marks), `context_messages.__file__` under `<scratch>`. Suite absent at BASE (`git show` rc=128). 0 `<abs-path>` / `ensemble-src-wt` dependencies in the suite or the scoper.

**AC8 mutation proofs** (clone only; file `daemon/services/_blueprint_scope.py`, pre/post sha `a690db20…`):

| Mutation | RED | Restore | GREEN |
|---|---|---|---|
| rule 2 (scorer side) `:583` `if flat and max(scores) < threshold:` → `if False:` | `test_rule2_zero_paragraphs_clear_tau` (outcome flipped to rule 6) | sha equal to pre-mutation | 41/41 |
| rule 6 (render side) `:586` `if area and retained_trimmable == 0:` → `if False:` | `test_ac8_zero_contribution_full_block`, `test_rule6_zero_contribution` (render flipped full→scoped) | sha equal to pre-mutation | 41/41 |

Both AC8 pins are **load-bearing**; the zero-contribution rule is mutation-proved, not merely asserted.

---

## 7. G8 — absolute-host-path / identifier sweep

| class | S1 tip tree (total; dominated by pre-existing `.agents/` noise) | S2 diff added lines | S3 evidence set (36 files) |
|---|---:|---|---:|
| C1 worktree prefix `ensemble-src\-wt-` | 7,141 | **3** (2 plan prose + harness `STALE_TREE_PREFIXES` `measure_tokens.py:170`) | **0** |
| C2 any `<abs-path>` | 18,249 | **6** (3 plan prose + harness code) | **0** |
| C3 host:port / `:<pg-port>` `:<pg-port>` | 6,549 | **1** (plan prose — the M3 scrub spec) | **0** |
| C4 UUID shape (incl. `83da04de-…`) | 28,319 | **0** | **0** |
| C5 `blueprint_get` in content | 151 | **40** (plan prose 21, daemon code 10, test code 9 — all legitimate) | **0** |
| C6 blueprint row ids | 5 | 5 (test code) | 5 = the **placeholder definitions** `"id": "<blueprint-id-1..5>"` at `real-matched-set.json:116/175/256/282/335`; 0 real-id literals elsewhere |

Evidence set = 2 fixture JSON + 29 corpus files (28 `task-NN.txt` + `manifest.json`) + 5 planning receipts (incl. the AC15 snapshot). **Emperor's condition met.** Exempt by rule: sha256 digests in `_provenance`/receipt headers; `<scratch>` (tiktoken's generic cache dir, no username); repo-relative `file_refs` vocabulary (retained deliberately as the measurement signal).

---

## 8. G5 — Phase-0 levers re-verified after the env-flag swaps (AC9)

7 switches × 18 env values = **126/126** HEAD cells (isolated subprocess each) and **108/108** BASE cells; comparable HEAD-vs-BASE cells **108, mismatches 0**. Only `{0, false, no, off}` (case- and whitespace-insensitive, incl. `" 0 "`, `"0 "`, `" 0"`) disables; unset/empty/unknown ⇒ ON. Each of the six Phase-0 sites is the pure swap form (`os.environ.get(VAR,"1")…not in _DISABLE_VALUES` → `env_flag_enabled(VAR)`), each still reading its own constant; all six PUBLIC names import from the worktree (`ALL_OK, fail=0`); the 7 named pre-existing copies are untouched. Packs: `test_phase0_quick_wins.py` 32/32 (2.90 s), `test_phase0_fc9_baseline.py` 6/6 (0.42 s).

---

## 9. ensure.md validation (Core — scoped)

| Requirement | Priority | Result |
|---|---|:--:|
| No regressions in changed packs | Critical | ✅ G1 NET-NEW ∅ · D1 41/41 · golden 11/11 |
| Deadlock / concurrency integrity — `concurrency_atomic_unit_test` | Critical | ✅ 173 collected / 94 P / 5 F / 74 S (114.9 s) — 5 reds = QUARANTINE row 154 (`test_instance_metadata_atomic.py` ×5, `DetachedInstanceError`), net-new ∅ |
| No sync DB calls on the asyncio event loop | Critical | ✅ same pack (thread-identity tests) |
| `dev.sh` includes `--timeout-graceful-shutdown 10` | Critical | ✅ `dev.sh:159` (comment `:156`) |
| Converted-async callers await | Important | ✅ 0 non-awaited call sites (comment-only hit at `daemon/services/message_processing_pipeline.py:504`) |
| Original deadlock scenario without blocking | Important | ✅ covered by the concurrency pack |

**Improvement notices (ensure.md is user-owned; not modified).** None of the requirement methods contradicts the pack/timeout/scoping rules. One adjacent defect is in the **pack script**, not in ensure.md — see §10.

---

## 10. Defects & observations

**D1 (🟠 important, PRE-EXISTING, not lane-caused) — `test/packs/concurrency_atomic_unit_test.sh` cannot print its RESULT line on failure.**
*Repro:* `cd $WT && bash test/packs/concurrency_atomic_unit_test.sh` (with the canonical pytest binary substituted) → pytest exits 1 → the script aborts under `set -euo pipefail` at the `EXIT_CODE=$?` capture, so `RESULT: FAIL` is never emitted; the caller sees raw rc=1 with no RESULT line. *Impact:* the pack's PASS/FAIL/TIMEOUT convention breaks whenever quarantined reds are present (fail-loud is preserved by rc≠0, so no green is masked). *Fix (developer/tester, ~3 lines):* capture the status before `set -e` bites — e.g. `set +e; timeout 280 … ; EXIT_CODE=$?; set -e`, or `EXIT_CODE=0; timeout 280 … || EXIT_CODE=$?`. Not fixed here: this lane is verification-only (no test-code edits).

**O1 (🟢) — 13 `daemon/` files changed outside the plan's T3 ownership list.** 7 match T3 exactly (`_env_flag.py`, `_blueprint_scope.py`, `context_messages.py`, `skill_identity_dedupe.py`, `_schema_registry.py`, `_tail_truncate.py`, `proc_tools.py`). Of the other 13: **2 are runtime-bearing** — `daemon/_token_encoder.py` (new, +200) and `daemon/loader.py` (`publish_encoder` call), the offline-safe-encoder work the plan mandates in §4.5/§4.7 but never names in T3; **11 are pure host-literal/docstring/example scrubs with zero runtime behaviour change** (e.g. `daemon/services/maintenance.py:62` — inside a docstring; no constant, host value or connection string consumes it; commit `510f22e4a chore(token-cost): scrub absolute host paths from daemon sources`). *Ask:* name `_token_encoder.py` + `loader.py` in the plan's T3 list so the ownership record matches the diff.

**O2 (🟢) — plan-text drift (no behavioural impact).** §9 says `_env_flag.py` is a "pure `os` import"; it also imports stdlib `logging` for the `warn_unknown` path — the neutral-leaf/no-cycle intent holds (zero daemon-layer imports) and the truth table proves the default policy is preserved. The helper signature also adds additive `truthy_values` / `default_value` keywords. F5 counts "2 `_`-prefixed template dirs"; 4 exist on disk (same 51 total). F1's live figures (6,905 / 6,864) differ by 2 tokens from the committed post-scrub fixture (6,903 / 6,862) — the placeholder substitutions.

**O3 (🟢) — the handoff's "17 implementation/test commits" is stale:** the range holds 28 (`d1b7b0f8e`). `origin/latest == base` exactly, so no other lane's commits are interleaved.

---

## 11. Residuals

1. **AC13 margin is thin** — mean 3,314.464 vs the 3,452 ceiling (137.5 tok) and 52.0 % vs the 50 % floor. A future fixture/scorer change can breach the band without any behavioural regression; consider pinning the band as a test.
2. **Compact-role per-role figures are not in `phase0_current_tokens.json`** (only the synthetic `context_block_tokens.blueprint` = 79 tok). Compact-role "unchanged" is therefore evidenced by scope-on == scope-off digests, the AC14 source/output shas, and the identical BASE synthetic figure — not by a per-role phase-0 field.
3. **§4.5 rules 3/4/5/8 are not exercised** by the corpus (only rules 1 and 7 fire); rule 2 / rule 6 are exercised by the AC8 mutation. An explicit fail-open case per rule would close this.
4. **The scoped render is role-invariant** for the committed corpus (query-gated, per AC13 ii) — the 2×2 matrix does not exercise per-role divergence.
5. **POK is at its 1024-active cap** — worker lanes can no longer land operating knowledge (`pok_active_cap`); the worker fell back to the RAG store. Needs a leader/curator pass (not lane-owned).
6. **Verdict binds to `d1b7b0f8e`.** If the tip moves: `.agents/`-only commits ⇒ Tier 0 (no re-run); any code/test movement ⇒ re-run G1 (and G4/G6a if the scoper or fixtures changed).

---

## 12. Documentation updated

- `.agents/tester/PACKS.md` — new Phase-1a block (newest-first): `token_cost_phase1a_blueprint_scope_unit_test` (41 nodes) + `token_cost_phase1a_tier1_dual_side_leg` + `token_cost_phase1a_harness_bench` + `token_cost_phase1a_render_matrix_probe` + `token_cost_phase1a_content_matrix_probe` + `token_cost_phase1a_env_flag_truth_table` + `token_cost_phase1a_absolute_path_sweep` + `token_cost_phase1a_ensure_core_concurrency` (re-verified), with run mode + marker selection for each.
- `.agents/tester/RESULTS/2026-11-30-token-cost-phase1a-verification.md` — this report.
- `.agents/tester/RESULTS/2026-11-30-token-cost-phase1a-verification/` — evidence (logs `*.txt`, probes `probes/*.py`, `G8_committed_blob_shas.txt`).
- `.agents/tester/rules/ensure.md` — **not modified** (user-owned).

## 13. Action needed

- [ ] **Developer** — D1: fix the `concurrency_atomic_unit_test.sh` `set -e` / `EXIT_CODE=$?` capture (~3 lines) so the pack prints its `RESULT:` line; it is pre-existing and currently masks the pack's own verdict convention.
- [ ] **Planner** — O1: add `daemon/_token_encoder.py` + `daemon/loader.py` to the plan's T3 ownership list; O2: correct the "pure `os` import", F5 template-dir count, and the F1 live-token figures to the committed post-scrub fixture values.
- [ ] (Nice-to-have) — pin the AC13 band as a test (residual 1); add per-rule fail-open cases for §4.5 rules 3/4/5/8 (residual 3).

---

# 14. ROUND-3 RE-RUN (fix round 3) — 2026-11-30

- **Commissioned tip**: `83b9a7b4ba9f7dd2ce032b2b84d0ec865921fa7a` · **live HEAD at verification**: `ad5c6342665ed962eb8dacef45807920eb482c03` (41 commits vs base; round 1 was 28)
- **Fix round 3** closed the two blocking defects (total full-block builder + rule-4 outer seam; conservative estimator + offline `_MEASURED_CL100K_TABLE`), added rule-5 counting + atomic counters, removed dead code, reverted the 11 unrelated files (`fa8609afd`), and fixed the harness/manifest/tests.
- **VERDICT: READY — all gates PASS on the new tip. No gate-blocking defect.** One non-blocking observation (O4), one upstream-resolved wording drift (O6), one tester-owned note (O7).

## 14.0 Tip-drift classification (read-only git forensics — the binding decision)

`83b9a7b4b..ad5c63426` = **2 commits**, both `giter`, both **docs-only**: `phase1a-plan.md` + `architecture-recommendation.md` (+22/−13). Blob-identity over the **whole gate surface** — `daemon/tools/_tail_truncate.py`, `daemon/tools/_schema_registry.py`, `daemon/services/context_messages.py`, `tests/benchmarks/measure_tokens.py`, `tests/unit/test_blueprint_scope.py`, all 5 receipts, the calibration, the corpus manifest, the fixture — is **IDENTICAL** at both tips; no uncommitted change to any of them. Second independent proof: `git diff --quiet 83b9a7b4 HEAD -- daemon/ tests/` → **rc=0**; third: `git diff --stat 83b9a7b4..HEAD -- tests/ daemon/ agents/` → EMPTY. ⇒ **the verdict at `83b9a7b4b` carries forward to `ad5c63426`.**

## 14.1 Per-gate receipts on the new tip

| Gate | Result | Receipt |
|---|---|---|
| **G1** Tier-1 dual-side | ✅ **NET-NEW = ∅** | 540/540 both legs, per-file counts identical (programmatically compared); BARE-ID digest **BASE = HEAD = `889a75075a90c88aff71adce4ac8c15bea16ec0eac91d3a0c29283856f0b7d4e`** (`cmp` rc=0) — **the same digest as round 1**; `comm -13` = ∅, `comm -23` = ∅; 534P/5F/1S both legs; all 5 reds quarantined (QUARANTINE rows :10, :11, :22×2), **0 un-quarantined reds**; D1 grew 41 → **43 collected / 43 passed** (rc=0, 8 s) and still absent at BASE (`git show` rc=128); 149 files changed vs base, **0 of 6** core seams touched ⇒ Tier 1 stands |
| **G2** golden | ✅ PASS | 11 collected / 11 passed on HEAD and BASE, ×2 runs each (rc=0, **0 deselected / 0 skipped**); timing-stripped `cmp` identical per leg; cross-leg node-id sets identical; fingerprints `b8f3730c…` / `1f3e2ab8…` **unchanged** (16/16 lines equal); suite file sha `faac4131…` equal at base / `83b9a7b4b` / `ad5c63426` / worktree; `diff --stat` empty |
| **G3** FC9 (both legs) | ✅ PASS | BASE→HEAD growth **0 tok / 0.0000 %** on all four schema roles — leader 20,203 · developer 15,391 · reviewer 17,678 · tester 19,829 (allowed 10,000); within-tree baseline→current −4,384 each (−17.8 … −22.2 %) |
| **G4** 2×2 matrix | ✅ PASS | column digests **UNCHANGED**: `c11d11a2155d54b0…` (PROG unset × SCOPE unset) · `b1069c8465a1fd1e…` (PROG unset × SCOPE 0) · `50788a083c8c4cda…` (PROG 0 × SCOPE unset) · `50788a083c8c4cda…` (PROG 0 × SCOPE 0); BASE digests unchanged. The developer's per-cell shas **reproduced independently**: scoped `9ab83b80e7993b4c…` · compact `efb15f7223546f1d…` · full `7e4eb8171c8a908a…`. AC3 scope-OFF == BASE **51/51**; AC15 (PROG 0 × SCOPE ON) == BASE prog-0 **51/51**; committed AC15 artefact `544853ff…` re-derived **byte-identical**; population still 51 (3 tool-bearing + 47 scannable + `watcher`) |
| **G4 DELTA** (the round-3 no-op proof) | ✅ **0 of 306 (role, cell) pairs moved** | the new per-role table was diffed against the **committed round-1** `G4_matrix.json` (blob `d8b82f8aa`), column digests verified against the round-1 report before comparing. The bytes-per-token 2→1 estimator change flipped **no** §4.5 decision — the largest retained paragraph is ≤ 2,338 bytes, so rule 8 stays untripped |
| **G5** env-flag surface | ✅ PASS | env-flag surface **UNMOVED**: `daemon/_env_flag.py` blob identical; `proc_tools.py` −1 line = **whitespace only**; `context_messages.py`'s 8 hunks touch **no** Phase-0 wrapper (the two Phase-0 names appear only as call sites); `_schema_registry.py` / `_tail_truncate.py` / `skill_identity_dedupe.py` unchanged. Truth table re-run anyway: **126 HEAD / 108 BASE cells**, `comparable_cells=108, mismatches=0` → IDENTICAL; all 6 PUBLIC names + the 7th import from the tree under test (`fail=0`); `quick_wins` 32/32 (4.22 s), `fc9_baseline` 6/6 (0.37 s); the 7 named pre-existing copies still untouched |
| **G6** content matrix | ✅ PASS | 1,344 renders (48 tool-less roles × 28 corpus texts) re-derived identically to round 1: AC1 **0** `blueprint_get` / **0** row ids / **0** UUIDs / **0** long-hex; AC4 216 fail-open renders **all byte-identical** to the full reference (rule 1 floor 192 · rule 7 ambiguous 24 · rules 2/3/4/5/6/8 = 0); AC5/AC6 **0 violations**; AC7 Core byte-identical in all **1,128** scoped renders; `watcher` the only never-scoped role; **full-verbatim reference `7e4eb8171c8a908a…` UNCHANGED** (the TOTAL hardening changed builder code, not rendered bytes for well-formed rows) |
| **G6 NEW** malformed rows | ✅ (1 🟢 obs O4) | `file_refs=5` → ignored, no exception, render produced · `file_refs=None` → ignored · `content=None` → full block via rule 6 · no real row id leaks in any case |
| **G6 NEW** rule-4 outer seam | ✅ PASS | faults injected into the scoped builder and the full builder: **no exception escapes**, **no blueprint markers**, **no partial render**; the outer seam ERROR-logs `type(exc).__name__` (`[ContextMessages] Blueprint block render failed (ChosenRenderFault); omitting the blueprint block`); inner+outer logs both carry the type name; **no secret text** in logs or output |
| **G6 NEW** estimator | ✅ PASS | divisor 1, offline (`network_fetch=False`, cache pinned), **0 skips**; `est ≥ true` on **both** encoders for all 8 cases (ASCII 4.33×, ASCII+punct 2.40×, CJK 3.00×, emoji 1.44×, flags 1.33×, emoji-ZWJ 1.39×, mixed 2.19×, empty 0/0); across the 48 fixture paragraphs **0 under-counts** (est 22,784 vs true 5,755 cl / 5,784 o200k ≈ 3.96×) ⇒ the band cannot be optimistic. `_MEASURED_CL100K_TABLE` is a **test-only** oracle (`tests/unit/test_blueprint_scope.py:104`); production is pure byte-length |
| **G7** plain clone | ✅ PASS | true `git clone` (git-dir `.git`, absent from `worktree list`) pinned to `83b9a7b4b`: **43 collected / 43 passed** in 2.70 s (rc=0, 0 deselected / 0 skipped / 0 xfailed); provenance under the clone; suite **absent at BASE** (rc=128); 0 `<abs-path>` / `ensemble-src-wt` literals in the suite, scoper or context module |
| **G7 AC8** re-proof | ✅ load-bearing | the predicates **moved** (583/586 → **647/650**) and were found by reading the file, not by line number. Rule 2 → RED `test_rule2_zero_paragraphs_clear_tau` (1F/42P; the rule-6 tests correctly stayed green — the two sides are distinct). Rule 6 → RED **4 nodes** (`test_ac8_zero_contribution_full_block`, `test_ac8_rule_is_load_bearing_in_memory_mutation`, `test_m1_malformed_row_degrades_to_the_full_block_and_never_drops_context`, `test_rule6_zero_contribution`; 4F/39P). Both restores byte-identical to sha `f8cf65c50a0b8ee95e7d3327971c2313690a7f8cbf1000cf47532f2aff439160`; both re-runs **GREEN 43/43**. No named test failed to go red |
| **G8** sweep | ✅ PASS | evidence set (36 files) **C1–C5 = 0**; C6 = **5**, all scrubbed placeholder definitions (`real-matched-set.json:116/175/256/282/335`); **all 11 reverted files byte-identical to base** (base blob == tip blob for each; the revert set's symmetric difference against the daemon/ diff = **0**; daemon/ 20 → 9 files); the hits they contribute (C2 5 · C3 7 · C4 1) are **base-attributed** (e.g. `maintenance.py:378` UUID, `cookie.py:258` `http://<host>:<port>`); fixture sha `1bb0b335…`, `<blueprint-id-` count 5, row_count 5, corpus 29 files 0 hits; 7 receipt shas match; core seams 0 |
| **ensure.md** Core | ✅ PASS | concurrency pack 173 → **94P/5F/74S** (124.9 s, no timeout); the round-3 FAILED set is **byte-identical** to round 1 (diff empty), all 5 = QUARANTINE row 154 ⇒ **net-new ∅**; `dev.sh:159`; 10/10 converted-async call sites awaited; delta check: **0 of the pack's 13 test files** and **0 of the directly-exercised daemon modules** changed in round 3 (`context_messages.py` hunks confined to blueprint helpers) |
| **G9** pack registry | ✅ updated | `token_cost_phase1a_blueprint_scope_unit_test` re-counted to **43 nodes** (worktree + plain clone) |

## 14.2 New committed receipt shas (verified at the live HEAD, 8/8)

`phase1a_baseline_tokens.json e1f47a35…56e` · `phase1a_current_tokens.json fa6c6737…107` · `phase1a_progressive_off_tokens.json 544853ff…621` · `scope-trim-calibration.json 93bbb235…451` · `task_texts/manifest.json ff950bf0…377` · `real-matched-set.json 1bb0b335…` · **`phase0_baseline_tokens.json faa029a1…` UNCHANGED** · **`phase0_current_tokens.json 54ca0c07…` UNCHANGED**.
AC16: a default `--baseline` (27 s) and `--current` (17 s) each printed *"no output path requested — nothing was written"*; all receipts byte-identical before→after; two `--current --output <scratch>…` runs both = `fa6c6737d6cf23473c5e4268bf4b9d9c1a83f97958d6bac62a024e6d110f4107` (139,988 B) = the committed receipt.
AC10: base harness sha `a6814a58…` ✓; synthetic pin 25,161 ch / `6879cd19…` / 4,464 cl100k ✓; the three sibling keys present in all 3 1a snapshots and absent from both phase-0 receipts; phase-0 top-level key sets BASE == HEAD.

## 14.3 AC11 — the NEW stamp shape (PASS)

`context_messages_module_path = "daemon/services/context_messages.py"` (**repo-relative**) · `context_messages_sha256 = ac47b5220f2b24dad7c387c997a9811809e2ca86bc66f8f5eec02daece9bba8a` (== the working-tree module) · `tree_under_test_is_worktree = true` · `import_guard_passed = true` · `encodings = [cl100k_base, o200k_base]` · `calibration_sha256` / `corpus_manifest_sha256` / `fixture_sha256` · `mode` · `blueprint_legs_progressive` · `scope_query_sha256`. The **baseline** snapshot carries the BASE module sha `103488b18e93…` — correct for a baseline capture, not drift. Absolute-path grep over all 3 committed 1a snapshots + a freshly emitted one: `/home/` **0**, `<scratch>` **0**, `ensemble-src-wt` **0**. Import-guard / fixture-integrity pins: 3 passed / 40 deselected (rc=0).

## 14.4 AC13 band — independently re-measured, both bases: **UNMOVED**

| basis | mean | median | worst | best | fallback | Δ vs round 1 |
|---|---:|---:|---:|---:|---|---:|
| o200k_base | **3,314.464** | 2,716.5 | 6,903 | 1,501 | 4/28 = **14.2857 %** | **0.000** |
| cl100k_base | **3,293.107** | 2,696.0 | 6,862 | 1,484 | 4/28 | **0.000** |

All eight figures match the developer record and the calibration exactly. **Margin:** 3,314.464 vs the ratified ceiling **3,452** ⇒ **137.536 tok headroom (3.984 %)**; the mean is **96.016 %** of the ceiling; reduction vs the 6,905 denominator = **51.999 %** (≥ 50 %); fallback 14.29 % (≤ 20 %). τ frozen at **0.70**; the 11 headline roles remain role-invariant (query-gated). The estimator change moved the band by **zero** — the measurement uses the shared cl100k/o200k encoders (`source=loader`), and rule 8 never trips (largest fixture paragraph 1,614 bytes < the 2,338 budget).

## 14.5 Defects & observations (round 3)

**D1 (🟠 important, PRE-EXISTING, still open)** — `test/packs/concurrency_atomic_unit_test.sh` cannot print its `RESULT:` line when pytest exits non-zero (`set -euo pipefail` + unguarded `EXIT_CODE=$?`). *Repro:* run the script with the canonical pytest binary → pytest rc=1 → the script aborts before the `RESULT:` echo; the caller sees raw rc=1. *Impact:* the pack's PASS/FAIL convention breaks whenever quarantined reds exist (fail-loud survives via rc≠0). *Fix (≈3 lines, developer/tester):* `set +e; timeout 280 … ; EXIT_CODE=$?; set -e` or `EXIT_CODE=0; timeout 280 … || EXIT_CODE=$?`. Not fixed here — this lane is verification-only.

**O4 (🟢 new, NOT a gate defect)** — a **non-str element inside a valid `file_refs` list** is stringified. *Repro:* a blueprint row with `file_refs=["ok", 7]` renders `For more detail read: ok, 7` in BOTH the full and the scoped render (the container is type-checked; the element is coerced by `[str(ref) for ref in refs]`). No exception escapes, no row id leaks, no secret. The commissioned assertion ("wrong-typed `file_refs=5` degrades gracefully") is **met** — `5` and `None` are both ignored — and no ratified AC requires element-level filtering ⇒ **accepted as-is**; one-line fix if the leader wants strictness: `[ref for ref in refs if isinstance(ref, str)]`.

**O5 (🟢)** — the estimator change is a no-op **only by corpus accident**: bytes-per-token 2→1 moved no rule-8 decision because every retained paragraph is ≤ 2,338 bytes; a retained paragraph in the **2,339–4,676-byte band would flip rule 8** to fail-open. The band is unaffected in this corpus, but a corpus/fixture edit can move it ⇒ re-measure the band whenever the fixture or corpus changes.

**O6 (🟢 resolved upstream)** — plan §9's "pure `os` import" wording was already corrected by commit `c011a7b91` ("imports `logging` + `os`"); the helper blob is unchanged. The round-1 observation is closed.

**O7 (🟢, tester-owned)** — my **own committed round-1 receipts** quote base host/UUID literals verbatim as audit excerpts (e.g. `maintenance.py:378`'s UUID, `cookie.py:258`'s `http://<host>:<port>`). That is why G8's S2 added-line counts are large (C1 335 · C2 602 · C3 762 · C4 678) — the bulk sits in 31–36 **tester receipt** files, not in lane code. **Production-code lane-introduced counts: C1–C4 = 0**, C5 = 10 legitimate `blueprint_get` code references, C6 = 0. If the Emperor's condition is read as "no host/UUID literal anywhere in the committed tree", the receipts need redaction — a tester-owned follow-up on request.

## 14.6 Residuals (carry-forward)

1. **Band headroom is 137.536 tok (3.984 %)** — pin the band as a test so a fixture edit cannot silently erode it.
2. `phase0_current_tokens.json` carries no per-role compact figures — compact-role "unchanged" rests on digests + the AC14 source/output shas.
3. §4.5 rules 3/5/8 are still not exercised by the corpus (rules 1 and 7 fire; rules 2 and 6 by the AC8 mutation; rule 4 by the injected-fault probe).
4. The scoped render is role-invariant for the committed corpus (query-gated) ⇒ per-role divergence remains untested.
5. **POK is at its 1024-active cap** — worker lanes can no longer land operating knowledge (`pok_active_cap`); needs a leader/curator pass (not lane-owned).
6. **The verdict binds to `83b9a7b4b` and carries forward to `ad5c63426`** (docs-only drift, proven). Any further code/test movement ⇒ re-run G1 (and G4/G6 if the scoper or the fixtures changed).

## 14.7 Round-3 documentation updated

- `.agents/tester/PACKS.md` — the `token_cost_phase1a_blueprint_scope_unit_test` row re-counted to **43 nodes** (worktree + plain clone + AC8 mutation proof) with the R3 run recorded; the round-3 legs added to the block.
- `.agents/tester/RESULTS/2026-11-30-token-cost-phase1a-verification.md` — §14 added; §0–§13 remain the round-1 record at `d1b7b0f8e`.
- Evidence — `R3_G1_*`, `R3_G2_*`, `R3_G6b_*` (FC9/receipts/band/AC11), `R3_G4_*`, `R3_G5_*`, `R3_G6a_*`, `R3_G7_*`, `R3_G8_*`, `R3_G9_*` in the same dated folder; round-1 files untouched.

---

# 15. ROUND-4 RE-RUN (fix round 4) — 2026-11-30

- **Commissioned tip**: `05330d86f7bb2d4de9cb3deb993a1b00c4d94b9e` · **live HEAD at verification**: `adccbbe135f7eb734adb402b4b26881399c8726b` (docs-only drift — §15.9).
- **Round 4** (developer's report, verified independently): None-row one-liner (rows filtered before partitioning; `_render_scoped` receives the filtered list); `assert_import_guard` moved BEFORE the `--slim-existing` branch; receipts writer redacts absolute paths / host:port / UUIDs; duplicated file-refs helper deduped into a public `safe_file_refs` (non-str elements filtered); `row_is_malformed` / `BlueprintRowProtocol` exported; one ERROR log + a `full_block_render_failed` counter at the seam; raw counter export dropped; `Any`→`object`; imports sorted; `STALE_TREE_PREFIXES` now derived from the worktree's `gitdir:`.
- **VERDICT: READY — all gates PASS on the new tip; no gate-blocking defect.** Additionally, the tester lane was **scrubbed to strict zero** for the absolute-host-path / identifier sweep (§15.9), closing the round-1 finding O7.

## 15.1 Per-gate receipts on the new tip

| Gate | Result | Receipt |
|---|---|---|
| **G1** Tier-1 dual-side | ✅ **NET-NEW = ∅** | 540/540 both legs, per-file counts identical (programmatic compare); BARE-ID digest **BASE = HEAD = `889a75075a90c88aff71adce4ac8c15bea16ec0eac91d3a0c29283856f0b7d4e`** (`cmp` rc=0) — **unchanged across rounds 1 / 3 / 4**; `comm -13` = ∅, `comm -23` = ∅; 534P/5F/1S both legs; all 5 reds quarantined (rows :10, :11, :22×2), **0 un-quarantined**; D1 re-counted **46 collected / 46 passed** (43 → 46), absent at BASE (rc=128); **0 of 6** core seams ⇒ Tier 1 stands; no drift off the stated tip (`diff --name-status` empty) |
| **G2** golden | ✅ PASS | 11 collected / 11 passed on HEAD and BASE, ×2 runs each (rc=0, 0 deselected); determinism identical per leg; cross-leg node-id sets identical; fingerprints `b8f3730c…` / `1f3e2ab8…` **UNCHANGED**; suite file byte-identical (`faac4131…`, `diff --stat` empty) |
| **G3** FC9 (both legs) | ✅ PASS | BASE→HEAD growth **0 tok / 0.0000 %** on leader 20,203 · developer 15,391 · reviewer 17,678 · tester 19,829; within-tree −4,384 each |
| **G4** 2×2 matrix | ✅ PASS | column digests **UNCHANGED across rounds 1/3/4**: `c11d11a2…` / `b1069c84…` / `50788a08…` / `50788a08…`; BASE digests unchanged; the three per-cell shas **reproduced**: scoped `9ab83b80e7993b4c…` (leader + task-01, 9,092 ch, "10 of 48 sections retained") · compact `efb15f7223546f1d…` (explorer, 1,571 ch) · full `7e4eb8171c8a908a…` (watcher, 27,494 ch); AC3 0/51 differ · AC15 0/51 differ; AC15 artefact `96c605fd…` (138,680 B) re-derived byte-for-byte (6 B smaller than R3 — the writer's redaction; rendered bytes unchanged); population 51 |
| **G4 DELTA** | ✅ **0 of 306 (role, cell) pairs moved** | diffed against **both** the committed round-1 table (blob `d8b82f8aa`) and the round-3 table (`R3_G4_head_probe.json`, verified byte-identical to its committed blob `3c3c776dc`): **0 changes on both baselines** — the R4 None-row fix is a provable no-op here (the committed fixture's 5 rows are all well-formed ⇒ the drop-list is empty) |
| **G5** env-flag | ✅ carried forward | R4 touched no env-flag file (`_env_flag.py` blob unchanged; `proc_tools.py` −1 line = whitespace only; `context_messages.py` hunks touch no Phase-0 wrapper); the R3 truth table stands (126 HEAD / 108 BASE cells, 108 comparable, **0 mismatches**; quick_wins 32/32, fc9_baseline 6/6) |
| **G6** AC matrix | ✅ PASS | 1,344 renders (48 × 28) identical to rounds 1/3: AC1 **0** `blueprint_get` / **0** row ids / **0** UUIDs / **0** long-hex; AC4 216 fail-open renders byte-identical to the full reference (rule 1 floor 192 · rule 7 ambiguous 24); AC5/AC6 **0 violations**; AC7 Core byte-identical in all **1,128** scoped renders; `watcher` the only never-scoped role; full-verbatim reference `7e4eb817…` and scoped `9ab83b80…` **unchanged** |
| **G6 NEW** None-row | ✅ PASS — with a real before/after proof | the **pre-fix source** (`git show 83b9a7b4:…/_blueprint_scope.py`, sha `f8cf65c5…`) was loaded in-process from a regenerated shim and compared against the new tip. **Before:** direct scoper raises **KeyError** → seam swallows it → `[ContextMessages] Blueprint scope-trim failed (KeyError), using the full block`; `rule4_scoper_exception` **+1**; render silently == the full block (12,722 ch). **After:** **no exception**, render is SCOPED (`… 10 of 20 sections retained`, 8,837 ch, sha `7152ca43…`), `rule4_scoper_exception` **+0**, `full_block_render_failed` **+0**. **Inflation demo:** injecting a None row into every corpus render gives **28/28 = 100 %** fallbacks before vs **4/28 = 14.2857 %** after — the fix removes the inflation |
| **G6 NEW** AC13 instrument honesty | ✅ PASS | corpus fallback **188/1,316 = 14.2857 %** before **and** after the fix (unmoved); the reported metric is **4/28 = 14.2857 %** (texts `task-23…task-26`); per-rule rule 1 = 192 · rule 7 = 24 · rules 2/3/4/5/6/8 = 0 — **not masked, not moved** |
| **G6 NEW** malformed rows | ✅ 4/4 — **and R3's O4 is FIXED** | `file_refs=5` → no refs line; `file_refs=None` → no refs line; `file_refs=["ok", 7]` → the int is now **filtered**, rendering `For more detail read: ok` (R3 stringified it); `content=None` → empty body, rule-6 fail-open, no `None` leak; no exception escapes, no row-id leak in any case; `safe_file_refs` is public and the two duplicated helpers are gone (`cm.safe_file_refs is bs.safe_file_refs` → True) |
| **G6 NEW** estimator | ✅ PASS | divisor 1, offline (`network_fetch=False`, cache pinned), **0 skips**; `est ≥ true` on **both** encoders for all 8 cases (ASCII 4.33×, ASCII+punct 2.40×, CJK 3.00×, emoji 1.44×, flags 1.33×, emoji-ZWJ 1.39×, mixed 2.19×, empty 0/0); across the 48 fixture paragraphs **0 under-counts** (est 22,784 vs true 5,755 cl / 5,784 o200k ≈ 3.96×). Stale chars/3 fallback grep = **0 hits**. **Correction to the developer's framing:** `daemon/_token_encoder.py` is **byte-unchanged** R3→R4 — the bytes/1 divisor landed *before* R3; R4's estimator change is the **calibration artefact** (`estimator.divisor=1` + divisor-2 failure evidence) |
| **G6** rule-4 / outer seam | ✅ PASS | injected faults in the scoped and full builders: no exception escapes, no blueprint markers, no partial render, no secret in logs; **exactly one** ERROR log per path carrying `type(exc).__name__`; counter delta exactly **1** |
| **G6b** receipts | ✅ 8/8 | `phase1a_baseline 6fee5a7e…` 138,779 B · `phase1a_current c507e99e…` 139,992 B · `phase1a_progressive_off 96c605fd…` 138,680 B · `scope-trim-calibration cefdc24d…` 21,093 B · `task_texts/manifest ff950bf0…` 12,494 B · fixture `1bb0b335…` 36,774 B (row_count 5, content 22,691 ch, scrub `tc-p1a-fixture-scrub-v1`, 9 replaced / 0 remaining / 1 exempt header digest) · **`phase0_baseline faa029a1…` UNCHANGED** (1,525 B) · **`phase0_current 54ca0c07…` UNCHANGED** (1,556 B); working-tree copies == blob bytes for all 8; τ frozen 0.7 |
| **G6b** redaction | ✅ **0 / 0 / 0** | across all three 1a receipts **and** the calibration: absolute paths **0** (no leading-slash path survives — the `home`, `tmp` and `opt` prefixes are all gone), host:port **0** (the established C3 patterns: a host token followed by a port, and the two PostgreSQL port literals), UUID **0**; **215 digests intact** per receipt; placeholders in use: `<tree-root>`, `<blueprint-id>`, `<port>`, `<project-uuid>`, `<worktree>` |
| **G6b** guard-before-slim | ✅ PASS | `assert_import_guard` at `measure_tokens.py:1539` precedes the `--slim-existing` branch at `:1545`; a wrong `--expect-prefix` ⇒ **rc=3** with "IMPORT GUARD FAILED … you are measuring a DIFFERENT tree than the harness you invoked" and **no file written** (target absent; the in-place `--slim-existing` target byte-unchanged); the correct prefix ⇒ rc=0 and the snapshot written |
| **G6b** AC11 stamp + per-receipt stamping | ✅ PASS | all three receipts: `context_messages_module_path` **repo-relative**, `context_messages_sha256` present, `tree_under_test_is_worktree = true`, `import_guard_passed = true`, both encodings, `primary_encoding`, fixture/corpus/calibration shas, `scope_query_sha256`, all 7 forced switches stamped — **no absolute path in any stamp**. **Per-receipt rule confirmed:** the **baseline** stamps the pre-1a module `103488b18e93…` (with `scope_constants_source = "harness fallback (pre-1a tree — scoper not importable)"`); **current + progressive-off** stamp the tip's module `040404891ae8e38…` == the actual file == the HEAD blob — each receipt stamps the tree it measured |
| **G6b** band | ✅ PASS, **UNCHANGED** | see §15.6 |
| **G6b** AC10 | ✅ PASS | base harness sha `a6814a58…`; synthetic pin re-derived every run (25,161 ch / `6879cd19…` / 4,464 cl100k, `passed=true`); the three sibling keys present in all 3 1a snapshots and absent from both phase-0 receipts; phase-0 top-level key sets BASE == HEAD |
| **G7** plain clone | ✅ PASS | true `git clone` pinned to the commissioned tip: **46 collected / 46 passed** in 2.71 s (rc=0, 0 deselected / 0 skipped / 0 xfailed); provenance under the clone; suite absent at BASE (rc=128); **0** path literals in the suite, scoper or context module; the derived `STALE_TREE_PREFIXES` evaluates to `()` in a plain clone (no host literal embedded) |
| **G7** AC8 re-proof | ✅ load-bearing | the predicates **moved again** (647/650 → **653/656**) and were located by reading the file. Rule 2 → RED `test_rule2_zero_paragraphs_clear_tau` (1F/45P; the rule-6 tests correctly stayed green). Rule 6 → RED **4 nodes** (`test_ac8_zero_contribution_full_block`, `test_ac8_rule_is_load_bearing_in_memory_mutation`, `test_m1_malformed_row_degrades_to_the_full_block_and_never_drops_context`, `test_rule6_zero_contribution`; 4F/42P). Both restores byte-identical to sha `483dede6…`; both re-runs **GREEN 46/46** |
| **G8** sweep at the tip | ✅ PASS | evidence set (36 files) **C1–C5 = 0**; C6 = **5** scrubbed placeholder definitions only; independent redaction verdict on the developer's receipts **0/0/0**; core seams 0; the 11 reverted files remain byte-identical to base |
| **ensure.md** Core | ✅ carried forward | delta check: **0 of the pack's 13 test files** and **0 of the directly-exercised daemon modules** changed in round 4 ⇒ the R3 outcome (173 collected / 94 P / 5 F / 74 S, all 5 reds = QUARANTINE row 154, net-new ∅) could not have moved |
| **G9** pack registry | ✅ updated | `token_cost_phase1a_blueprint_scope_unit_test` re-counted to **46 nodes** |

## 15.2 Note on the commissioned receipt sha (transcription defect, not a receipt defect)

The commissioned expected sha for `phase1a_baseline_tokens.json` was given as a **62-hex string** (`…8585220a0` — the `45` was dropped from the tail `522405a0`). The canonical 64-hex digest is `6fee5a7eb40e83a2e64124bca1d1b36d9e3dc67aa55d4acae81da858522405a0`; the first 56 characters and the byte size (138,779 B) match the commissioned value exactly. Recorded so the next cycle does not chase a phantom mismatch.

## 15.3–15.5 Redaction, guard and stamp verdicts

See the G6b rows in §15.1 — all three PASS with 0/0/0 on the developer's receipts, the guard ordering proven by rc=3 + no file written, and the per-receipt stamping rule verified against the actual module shas.

## 15.6 AC13 band — independently re-measured, both bases: **UNMOVED**

| basis | mean | median | worst | best | fallback | Δ vs rounds 1/3 |
|---|---:|---:|---:|---:|---|---:|
| o200k_base | **3,314.464** | 2,716.5 | 6,903 | 1,501 | 4/28 = **14.2857 %** | **0.000** |
| cl100k_base | **3,293.107** | 2,696.0 | 6,862 | 1,484 | 4/28 | **0.000** |

**Margin:** 3,314.464 vs the ratified ceiling **3,452** ⇒ **137.536 tok headroom (3.984 %)**; the mean is **96.016 %** of the ceiling; reduction vs the 6,905 denominator = **51.999 %** (≥ 50 %); fallback 14.29 % (≤ 20 %).

**Fallback-count verdict: DID NOT MOVE.** The corpus fallback rate is **4/28 before and after** the None-row fix (188/1,316 = 14.2857 % on the expanded matrix), and the inflation demo shows the fix removes the *spurious* fallbacks (28/28 = 100 % → 4/28) without touching the genuine ones. τ frozen at 0.70; the 11 headline roles remain role-invariant.

## 15.7–15.8 Estimator and estimator-adjacent facts

Estimator unchanged in production code since before round 3 (byte/1 divisor, offline table, 0 skips, never under-counts); round 4's change is the **calibration artefact**. The rule-8 guard therefore remains un-tripped for the committed corpus (largest fixture paragraph 1,614 B < the 2,338-token budget).

## 15.9 G8 at the tip + **the tester lane scrub** (my lane — now strict zero)

**Sweep at the tip:** S3 evidence set **C1–C5 = 0** (C6 = 5 placeholder definitions); the developer's receipts redaction verified **0/0/0**; core seams 0; 11 reverted files still byte-identical to base; tip drift = **docs-only** (`.md` planning prose), so the verdict carries forward.

**My lane's own hits (round-1 finding O7):** the inventory found **54,482** hits under `.agents/tester/**` — 54,375 in prose/evidence receipts (quoting base-attributed literals as audit excerpts) and **107 hard-coded literals across 44 probe scripts** (including the known `probes/G5_truth_table_driver.py:25` → a hard-coded canonical-interpreter path).

**Scrub performed (tester-owned files only):**
- Prose/evidence (.md/.txt/.json/.tsv/.path) → literals replaced by placeholders, with the class, file and line preserved; digests, node-ids and relative paths untouched; a redaction-convention note added at the top of touched markdown/text receipts.
- Probe scripts (.py) → **derived**, never placeholdered: repo/worktree roots from the script's own location; the canonical interpreter from an env var with a sibling-derived default and a safe `sys.executable` fallback (so a probe still runs without the canonical checkout). Assertions, inputs and pass/fail criteria unchanged.
- **Verification:** the five class regexes over every file under `.agents/tester/**` ⇒ **C1 0 · C2 0 · C3a 0 · C3b 0 · C4 0 · C5b 0** (files with any hit: **0**). All 27 probe scripts `py_compile`-clean; derived constants import-verified.
- **Scope proof:** 1,945 changed paths, **all** under `.agents/tester/`; 1 path outside (`.agents/tidier/notes.md`) is a pre-existing foreign modification that was not touched. No commits, stages, stashes or checkouts by the scrub leg.
- **Redaction convention (recorded):** *absolute host paths / ports / UUIDs redacted to placeholders; class and location preserved. Probe scripts derive paths from their own location instead. Placeholders: `<worktree>`, `<canonical-venv>`, `<abs-path>`, `<host>`, `<port>`, `:<pg-port>`, `<uuid>`, `<scratch>`.*

**After this commit, the tester lane contributes 0 to the tree-wide added-line counts** (they were 0 for the fixtures/corpus/snapshots/calibration all along; the added-line bulk was my own receipts).

## 15.10 Defects & observations (round 4)

**D1 (🟠 important, PRE-EXISTING, still open — developer's lane)** — `test/packs/concurrency_atomic_unit_test.sh` cannot print its `RESULT:` line when pytest exits non-zero (`set -euo pipefail` + unguarded `EXIT_CODE=$?`). *Repro:* run the script with the canonical pytest binary ⇒ pytest rc=1 ⇒ the script aborts before the `RESULT:` echo; the caller sees raw rc=1. *Impact:* the pack's PASS/FAIL convention breaks whenever quarantined reds exist (fail-loud survives via rc≠0). *Fix (≈3 lines):* `set +e; timeout 280 … ; EXIT_CODE=$?; set -e` or `EXIT_CODE=0; timeout 280 … || EXIT_CODE=$?`.

**O4 (🟢, FIXED in round 4 — verified)** — the non-str element inside a valid `file_refs` list was stringified (`For more detail read: ok, 7`). Round 4 filters it: the line now reads `For more detail read: ok`.

**O8 (🟢, new, not a defect)** — `row_is_malformed` classifies at **container** level, so `file_refs=['ok', 7]` reports `malformed=False` even though the render filters the non-str element. The end state is correct; that shape simply will not surface in the malformed counter.

**O9 (🟢, developer's lane)** — the harness still contains a guarded `sibling = REPO_ROOT.parent / "ensemble-src"` probe line. It embeds no absolute host literal (the broad path-literal sweep is clean) and is inert when the sibling is absent, but it keeps that sweep non-byte-empty. Removing it would make the sweep byte-clean.

**O10 (🟢, commission hygiene)** — the commissioned baseline receipt sha was a malformed 62-hex string (§15.2).

## 15.11 Residuals (carry-forward)

1. **Band headroom is 137.536 tok (3.984 %)** — pin the band as a test.
2. §4.5 rules 3/5/8 remain unexercised by the corpus (rules 1 and 7 fire; rules 2 and 6 by the AC8 mutation; rule 4 by the injected-fault probe).
3. The scoped render is role-invariant for the committed corpus (query-gated) ⇒ per-role divergence untested.
4. The R4 None-row path is **not** exercised by the committed fixture (no None rows) — it is covered by the constructed probe, not by a corpus-driven regression.
5. POK is at its 1024-active cap — worker lanes cannot land operating knowledge; needs a leader/curator pass.
6. **The verdict binds to `05330d86f` and carries forward to `adccbbe13`** (docs-only drift, proven). Any further code/test movement ⇒ re-run G1 (and G4/G6 if the scoper or the fixtures changed).

## 15.12 Round-4 documentation updated

- `.agents/tester/PACKS.md` — the Phase-1a unit-pack row re-counted to **46 nodes** (worktree + plain clone + AC8 mutation proof) with the R4 run recorded; the tier-1, harness and render-matrix rows updated with their R4 receipts.
- `.agents/tester/RESULTS/2026-11-30-token-cost-phase1a-verification.md` — §15 added; §0–§14 remain the round-1/round-3 record.
- `.agents/tester/**` — **lane scrubbed to strict zero** for the absolute-host-path / identifier classes (§15.9), with the redaction convention recorded in the touched receipts.
- Evidence — `R4_G1_*`, `R4_G2_*`, `R4_G4_*`, `R4_G6a_*`, `R4_G6b_*`, `R4_G7_*`, `R4_G8_*`, `R4_scrub_manifest.txt`; round-1 and round-3 evidence retained (redacted in place).
