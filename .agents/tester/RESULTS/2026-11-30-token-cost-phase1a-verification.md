# Phase 1a — Blueprint scope-trimming for roles WITHOUT `blueprint_get` — Verification Report

- **Date**: 2026-11-30 (UTC)
- **Lane**: `feature/token-cost-p1a-blueprint-scope` (Token Cost Optimization, Phase 1a)
- **Worktree**: `/home/nea/ensemble-src-wt-tc-p1a`
- **HEAD at verification**: `d1b7b0f8e98c8999888b4e2b4341ef86becc6970` · **Base**: `10f4a0261ae36d4c45f89af8c7006846d11a0e49` (= `origin/latest`)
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
| BASE | detached `/tmp/tc-p1a-base` @ `10f4a0261` | **540** | 534 | 5 | 1 | 1 | 64 s |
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

Mode: serial (no `-n` ⇒ no `no_xdist` skip trap), default `addopts -m 'not integration and not postgres and not slow'`, `--tb=short -q -p no:cacheprovider`, per-leg `timeout 300`. Provenance asserted per leg (`/tmp/tc-p1a-base/…` and `/home/nea/ensemble-src-wt-tc-p1a/…`). Teardown proven: worktree removed, `worktree list` count 0, dir gone, FAKE_HOME removed, worktree porcelain unchanged.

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
- **AC15 artefact** — committed `.agents/shared/planning/token-cost-optimization/phase1a_progressive_off_tokens.json` sha `23c356d27ddc7945a123c07f84713cf75e8fdc6b8e710f5ee53a142d890d1f27`; independent re-run `--current --blueprint-legs-progressive 0 --output /tmp/…` (rc=0) **byte-identical**; 51/51 chars match BASE prog-0 renders. All committed receipts byte-identical before/after the re-run.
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

**Receipt integrity:** default `--baseline`/`--current` wrote **nothing** ("no output path requested"); all 8 committed JSONs byte-identical before/after — `phase0_baseline faa029a1…`, `phase0_current 54ca0c07…`, `phase1a_baseline 5354852c…`, `phase1a_current 83ec6227…`, `phase1a_progressive_off 23c356d2…`, fixture `1bb0b335…`, calibration `791b164d…`, corpus manifest `53115781…`. Two fresh `--output /tmp` runs both reproduce `83ec6227…` byte-for-byte (139,998 B) ⇒ deterministic and equal to the committed receipt.

**AC10** — base harness sha `a6814a58fbfd9a00157b75f24bee0ebacc064461d40a23b053654385e2543e68` ✓; synthetic full-verbatim render 25,161 ch / `6879cd192a8e7bd583ae001af062eab5c90b9ea9e52f7a7e13139a996cb54353` ✓ (4,464 cl100k / 4,463 o200k); sibling keys present in all three 1a snapshots and absent from both phase-0 receipts; phase-0 top-level key sets BASE == HEAD (6 keys).
**AC11** — import guard PASS (`context_messages=/home/nea/ensemble-src-wt-tc-p1a/…`); trap demonstrated (neutral CWD, venv python, no `PYTHONPATH` ⇒ stale `/home/nea/ensemble-src/…`); 4 import-guard tests PASS / 37 deselected; snapshots carry both encodings + basis + the scrubbed tree path.
**AC14** — compact-renderer source sha BASE == HEAD `edc6ba0d…` (1,086 ch); rendered output sha BASE == HEAD `566fa7e3…` (369 ch / 83 tok); no hunk alters the compact renderer body or the tool-bearing branch.
**AC17** — fixture blob `1bb0b335a9ca14749594fdf69901bc1cbe9da7bddf91d743bfbbaa219336d8fd` (36,774 B, row_count 5, export_time 2026-11-30T02:59:58Z, content 22,691 ch, scrub `tc-p1a-fixture-scrub-v1` 9 replaced / 0 remaining / 1 exempt header digest); verified in-code by `load_real_set_fixture()` on every harness run. `PENDING_REPIN` occurs **zero** times tree-wide ⇒ re-pin closed.

---

## 6. G7 — plain-clone reproducibility + AC8 mutation proof

Plain `git clone` (git-dir `.git`, absent from `worktree list`) at `d1b7b0f8e`: **41 collected / 41 passed** in 3.27 s (serial, default addopts, 0 deselected, no `no_xdist` marks), `context_messages.__file__` under `/tmp/tc-p1a-clone/`. Suite absent at BASE (`git show` rc=128). 0 `/home/nea` / `ensemble-src-wt` dependencies in the suite or the scoper.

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
| C1 worktree prefix `ensemble-src-wt-` | 7,141 | **3** (2 plan prose + harness `STALE_TREE_PREFIXES` `measure_tokens.py:170`) | **0** |
| C2 any `/home/nea/` | 18,249 | **6** (3 plan prose + harness code) | **0** |
| C3 host:port / `:5432` `:5433` | 6,549 | **1** (plan prose — the M3 scrub spec) | **0** |
| C4 UUID shape (incl. `83da04de-…`) | 28,319 | **0** | **0** |
| C5 `blueprint_get` in content | 151 | **40** (plan prose 21, daemon code 10, test code 9 — all legitimate) | **0** |
| C6 blueprint row ids | 5 | 5 (test code) | 5 = the **placeholder definitions** `"id": "<blueprint-id-1..5>"` at `real-matched-set.json:116/175/256/282/335`; 0 real-id literals elsewhere |

Evidence set = 2 fixture JSON + 29 corpus files (28 `task-NN.txt` + `manifest.json`) + 5 planning receipts (incl. the AC15 snapshot). **Emperor's condition met.** Exempt by rule: sha256 digests in `_provenance`/receipt headers; `/tmp/data-gym-cache` (tiktoken's generic cache dir, no username); repo-relative `file_refs` vocabulary (retained deliberately as the measurement signal).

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
