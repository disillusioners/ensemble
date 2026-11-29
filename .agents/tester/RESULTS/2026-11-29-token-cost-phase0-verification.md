# Phase 0 (Quick Wins) — Token Cost Optimization & Reduction — Verification Report

- **Date**: 2026-11-29 (UTC)
- **Lane**: `feature/token-cost-opt-phase0`
- **Worktree**: `/home/nea/ensemble-src-wt-token-cost-opt-phase0`
- **HEAD at verification start**: `3163f81d7cb6ebe8657c8a5241f92dfa8aa9c001` (= merge-base with origin/latest; **all Phase-0 work is UNCOMMITTED working-tree state**)
- **Tier**: **Tier 1** (scoped dual-side FAILED-digest leg) — no Tier-2 core seam touched, no architecture change
- **Plan refs**: `.agents/shared/planning/token-cost-optimization/plan-overview.md` §4.0; `architecture-recommendation.md`
- **Tester instances**: preflight `452384d8`, packs `4078447c`/`55c57465`/`736730be`/`d15c69f9`/`02132c97`/`d994b94c`, harness `26817e77`, kill-switch probe `a20fe50c`, blast-radius ID `d99cbd63`, Tier-1 leg `85a6270d`, quick-fix `f44146c9`

---

## 0. VERDICT

**READY — Phase 0 exit criteria met on the declared blast radius**, with one test-contract defect found and fixed (commit `8d79ab060`), and the standing caveats in §9.

| Gate | Result |
|---|---|
| 6/6 quick wins present behind kill switches, both modes | ✅ PASS (unit pins + 18 direct probes) |
| QW1 docstring reduction ≥ 3,800 tokens | ✅ **MET — 3,969** (baseline 4,182 → 213; margin +169) |
| Per-role schema reduction + FC9 | ✅ −4,384 tok each role (−17.8 … −22.2 %); FC9 PASS all 4 roles |
| Zero tool-contract regressions (QW0b golden) | ✅ 11/11 ×2 deterministic; parameter sha256 frozen in both switch states |
| FC9 baseline snapshot (QW0c) | ✅ 6/6, baseline-vs-itself rule PASS |
| Mandated unit/integration suites | ✅ P1 32/32, P2 6/6, P3 11/11, P4 23/23, P5 207/209 (2 quarantined), P8 94P/5F/74S (5 quarantined) |
| Tier-1 dual-side NET-NEW | ✅ **∅** — BARE-ID digest byte-identical to BASE after the fix |
| ensure.md Core Critical | ✅ 4/4 |
| ensure.md Core Important | ✅ 2/2 |
| ensure.md Nice-to-have | ✅ (informational) |
| Flaky behaviour | ✅ none observed (all diff/red nodes deterministic under 3× isolation where applicable) |

---

## 1. Scope Decision

**Full suite NOT run.** Change set = 10 modified + 8 untracked paths confined to **6 production modules** (`daemon/services/context_messages.py`, `daemon/services/skill_identity_dedupe.py`, `daemon/tools/_schema_registry.py`, `daemon/tools/bash.py`, `daemon/tools/instance.py`, `daemon/tools/proc_tools.py` + new `daemon/tools/_tail_truncate.py`). **None of the six Tier-2 core-seam paths is touched** (`daemon/graph.py`, `daemon/manager.py`, `daemon/api.py`, `daemon/services/instance_messaging.py`, `daemon/services/task_processor.py`, `daemon/services/job_queue_service.py`). → **Tier 1** selected (scoped dual-side FAILED-digest leg) + the 5 mandated files + ensure.md Core. **Release Gate not warranted** (no core seam, no cross-module architecture change).

**Declared blast radius (tester-owned).**
- **D1 — HEAD-only pins (absent at BASE by construction; must PASS at HEAD):** 3 new files = 49 nodes (32 + 6 + 11).
- **D2 — dual-side comparable set:** 16 files = **540 nodes** (counts identical on both legs):

| file | nodes |
|---|---|
| tests/unit/test_blueprint_injection.py | 14 |
| tests/unit/tools/test_instance_tools.py | 209 |
| tests/unit/tools/test_schema_registry.py | 17 |
| tests/unit/test_context_messages.py | 83 |
| tests/unit/services/test_pok_metadata_cap_unit.py | 23 |
| tests/unit/services/test_context_messages_stable_id.py | 17 |
| tests/services/test_skill_identity_dedupe.py | 14 |
| tests/tools/test_bash.py | 5 |
| tests/tools/test_bash_registry.py | 15 |
| tests/tools/test_bash_secret_env.py | 12 |
| tests/tools/test_bash_spawn_stamp.py | 9 |
| tests/tools/test_bash_cancel.py | 5 |
| tests/tools/test_proc_tools.py | 49 |
| tests/tools/test_proc_secret_env.py | 9 |
| tests/unit/tools/test_pause_resume_instance_tools.py | 32 |
| tests/unit/test_instance_ops_registration.py | 27 |

**Recorded drops (with reason).**
- 92 of 118 module-referencing files fell outside the name-keyword priority cap (cap 30 → 26 kept).
- Heavy guard-path (not truncation-path) suites dropped for cost/relevance: `tests/tools/test_bash_ram_guard.py` (83), `tests/tools/test_proc_ram_guard.py` (60), `tests/unit/services/test_bash_spawn_reaper.py` (136), `tests/unit/services/test_bash_spawn_reaper_boot.py` (14).
- 36 files matching only `_full_doc_`/`convert_to_openai_tool` deferred — **justified by the `_full_doc_` census (§7.2): the swap is allowlist-only, so non-target tools' serialized descriptions are unchanged between BASE and HEAD.**

---

## 2. Verification Mandate 1 — Kill switches (all 6 levers)

### 2.1 Unit-pin coverage (`tests/unit/test_phase0_quick_wins.py`, 32/32 PASS, 2.94 s)

Both modes exercised for **6/6** levers (enabled = `1` and/or UNSET; disabled = `0`):

| Lever | env var | enabled leg asserts | disabled (`0`) leg asserts |
|---|---|---|---|
| QW1 | `ENSEMBLE_SLIM_TOOL_DOCSTRINGS` | `slim_docstrings_enabled()` true; desc < 800 chars; `tool_help(` present | false; spawn desc = legacy opener; send desc > 5,000 chars; `REVIVE`/`PAUSED` present |
| QW2 | `ENSEMBLE_BASH_COMPACT` | true; ANSI stripped; ends `EXIT CODE: 1` | false; `\x1b[` retained; tail/exit retained |
| QW3 | `ENSEMBLE_BLUEPRINT_PROGRESSIVE` | true; compact index + `blueprint_get` + `Summary:`; len < 1,000 | false; `Matched Project Blueprints:` + `--- Core Architecture ---`; len > 20,000 |
| QW4 | `ENSEMBLE_SKILL_DEDUP_TURN1` | true; duplicate body removed | false; `_dedupe_turn1_skills(...) == text` (identity) |
| QW5 | `ENSEMBLE_METADATA_ABSOLUTE_CAP` | true; len ≤ 16,384; `_omitted_metadata_keys` present; priority keys survive | false; len > cap; shed allowlisted keys present again (hatch reopened) |
| QW6 | `ENSEMBLE_PROC_LOGS_BOUND` | true; `proc_logs_line_cap() == 500` | false; `proc_logs_line_cap() == 5000` |

### 2.2 Direct behavioural probe matrix (18 isolated subprocesses, rc=0 each; `/tmp/phase0-verify/killswitch_probe.py`, sha256 `52a15593…92bdf`)

| Lever | enabled (`=1`) | default (UNSET) | disabled (`=0`) | default == enabled | disabled == legacy |
|---|---|---|---|---|---|
| QW1 | spawn 506c/109t, send 455c/104t; `equals_full_doc=False` | identical | spawn 7,292c/1,674t, send 10,683c/2,508t; `equals_full_doc=True` | ✅ | ✅ |
| QW2 | 2,002 lines / 20,861c / **0** ANSI; head+tail+marker | identical | 2,390 lines / 27,026c / **474** ANSI; head+tail+marker | ✅ | ⚠️ **cosmetics only** (by design*) |
| QW3 | 370c/74t; `blueprint_get`✓, `Summary:`✓, body✗ | identical | 2,144c/339t; get✗, summary✗, full body✓ | ✅ | ✅ |
| QW4 | auto `[a,b,c]` vs BM25 `[a,b,c,d]` → result `[d]` (1) | identical | result `[a,b,c,d]` (4) | ✅ | ✅ |
| QW5 | 13,805c ≤ 16,384; 3 priority keys survive; omitted=6 | identical | 31,943c > 16,384; all 7 allowlisted keys; omitted=2 | ✅ | ✅ |
| QW6 | cap **500**; 6,000 → 502 shaped lines | identical | cap **5,000**; 6,000 → 5,002 shaped lines | ✅ | ✅ |

\* **QW2 design note (not a defect):** the switch reverts ONLY the two *cosmetic* legs (ANSI strip + 2,000-line cap). Head+tail truncation is deliberately unswitchable — the legacy front-slice `content[:150000]` **was the bug** and has no restore path (`_tail_truncate.py:24-27`; plan §QW2 “Kill switch”). The verification-mandate wording “reverting to legacy behaviour when disabled” is satisfied for the switchable legs; full legacy restore is intentionally impossible.

---

## 3. Verification Mandate 2 — Empirical token measurement (QW0a harness)

`tests/benchmarks/measure_tokens.py` (cl100k_base, `sort_keys`+compact, tiktoken 0.12.0, py3.13.15) run from the **worktree** with `PYTHONPATH` + provenance proof (all five modules resolved inside the worktree; zero canonical-tree leaks). `--baseline` = all six switches forced `"0"` (legacy behaviour) on the same tree; `--current` = all forced `"1"`.

| metric | baseline | current | delta | target | verdict |
|---|---|---|---|---|---|
| docstring `spawn_instance` | 1,674 | 109 | −1,565 | — | — |
| docstring `send_message` | 2,508 | 104 | −2,404 | — | — |
| **docstring SUM (QW1)** | **4,182** | **213** | **−3,969** | **≥ 3,800** | ✅ **MET** (+169, 4.4 % margin) |
| full schema `spawn_instance` | 3,097 | 1,365 | −1,732 (−55.9 %) | — | — |
| full schema `send_message` | 3,015 | 363 | −2,652 (−88.0 %) | — | — |
| role `leader` | 24,587 | 20,203 | −4,384 (−17.8 %) | FC9 | ✅ PASS |
| role `developer` | 19,775 | 15,391 | −4,384 (−22.2 %) | FC9 | ✅ PASS |
| role `reviewer` | 22,062 | 17,678 | −4,384 (−19.9 %) | FC9 | ✅ PASS |
| role `tester` | 24,213 | 19,829 | −4,384 (−18.1 %) | FC9 | ✅ PASS |
| context `blueprint` (QW3) | 4,464 tok / 25,161 ch | 79 / 370 | −4,385 / −24,791 | — | — |
| context `metadata` (QW5) | 5,172 / 31,943 | 2,250 / 13,805 | −2,922 / −18,138 | — | — |
| context `skills_turn1` (QW4) | 1,249 / 5,948 | 242 / 1,147 | −1,007 / −4,801 | — | — |

- **FC9 rule** (`growth_tokens ≤ max(10,000, 0.25·baseline)` ∧ `growth_pct ≤ 0.25`): all four roles PASS (growth −4,384; pct −0.178 / −0.222 / −0.199 / −0.181).
- **Determinism**: two consecutive `--current` runs → logs identical, JSON sha256 identical (`54ca0c07…c9abbec`).
- **Drift vs the developer's recorded snapshots**: 0 differing leaves; both files **byte-identical** (baseline `faa029a1…cabe748`) → the recorded numbers reproduce exactly.
- **QW2/QW6 are not measured as context blocks** by this harness (no such keys) — their effect is covered by unit pins + §2.2 probes.
- Observation: the full-schema delta (−4,384) exceeds the raw-docstring delta (−3,969) by 415 tokens while `function.parameters` is byte-identical (golden pin) — attributable to JSON escaping of the description inside the serialized schema, not to parameter changes.

---

## 4. Verification Mandate 3 — Golden prompt / tool-selection suite (QW0b)

`tests/unit/test_tool_selection_golden.py` — **11/11 PASS**, run twice (4.97 s / 5.06 s), logs byte-identical after timing-line removal.

- Fingerprinted tools: `spawn_instance` (`b8f3730c…8e72`), `send_message` (`1f3e2ab8…deb38`) — sha256 of canonical `function.parameters`, captured from the **pre-QW1 baseline**.
- Fixtures are INLINE (no external file).
- **Both kill-switch states checked**: `ENSEMBLE_SLIM_TOOL_DOCSTRINGS=1` → slim desc + params captured; `=0` → full desc + params; asserts params byte-identical, full desc strictly longer, and the full-state param hash re-equals the frozen baseline.
- Golden cases: 4 prompts × role sets (spawn/create → `spawn_instance`; send/wake → `send_message`), plus frozen-params, slim-keyword retention (`spawn`, `instance_id`, `task`, `send_message`; `message`, `instance`, `reviv`, `paused`), kill-switch swap, and all-4-roles exposure.
- **ZERO schema regressions: Y.** No fingerprint mismatch in either run.

---

## 5. Verification Mandate 4 — Unit & integration suites

| # | Pack (invocation) | Collected | Result | Runtime | Notes |
|---|---|---|---|---|---|
| P1 | `tests/unit/test_phase0_quick_wins.py` (ad-hoc) | 32 | ✅ **32 passed** — rc 0 | 2.94 s | kill-switch map §2.1 |
| P2 | `tests/unit/test_phase0_fc9_baseline.py` (ad-hoc) | 6 | ✅ **6 passed** — rc 0 | 0.36 s | FC9 baseline rule PASS (baseline-vs-itself by design) |
| P3 | `tests/unit/test_tool_selection_golden.py` (ad-hoc) | 11 | ✅ **11 passed ×2** | 4.97 / 5.06 s | deterministic |
| P4 | `test/packs/blueprint_injection_unit_test.sh` (registered; canonical-interpreter fallback†) | 23 | ✅ **23 passed** | 1.79 s | 14 injection + 9 sidecar; developer pinned `ENSEMBLE_BLUEPRINT_PROGRESSIVE=0` in the one legacy-render test |
| P5 | `test/packs/instance_tools_unit_test.sh` (registered; fallback†) | 209 | ✅ **PASS quarantine-aware** — 207 passed / 2 failed | 8.39 s | 2 reds = QUARANTINE row (planner `meta.json` allow drift, now `:4555`/`:5441`); **0 net-new**; 7 QW1 `_full_doc_` pins green |
| P8 | `test/packs/concurrency_atomic_unit_test.sh` (registered; fallback†) | 173 | ✅ **PASS quarantine-adjudicated** — 94 P / 5 F / 74 S | 116.8 s | 5 reds = QUARANTINE row 154 (`test_instance_metadata_atomic.py` `DetachedInstanceError`, base-proven `f49006b92`); **0 net-new** |

† The three registered pack scripts hardcode `.venv/bin/pytest` (no env override). This worktree has **no `.venv`**, so the scripts exit 127; each run used the sanctioned fallback: extract the script's exact pytest invocation and run it verbatim with the **provenance-verified** canonical binary `/home/nea/ensemble-src/.venv/bin/pytest` from the worktree CWD, keeping both timeout layers and the per-variable env scrubs. Intended and executed commands are recorded in the worker logs. No symlink/file was created in the worktree.

**Provenance** (every pack): `PROVENANCE /home/nea/ensemble-src-wt-token-cost-opt-phase0/daemon/__init__.py` — pytest rootdir insertion wins over the canonical venv `.pth` pin. (Scripts/harnesses are different — see §7.3.)

---

## 6. Tier-1 dual-side leg (BASE vs HEAD) — see §7

---

## 7. Tier-1 blast-radius gate

### 7.1 Legs, digests, verdict

| Leg | Tree | Collected | Result | Wall |
|---|---|---|---|---|
| BASE | clean detached `/tmp/phase0-base-3163f81d7` @ `3163f81d7` (porcelain 0) | **540** | 5 failed / 534 passed / 1 skipped (`21.37 s` in-pytest) | 30 s |
| HEAD pre-fix | phase0 worktree (uncommitted) | **540** | 8 failed / 531 passed / 1 skipped (`18.68 s`) | 25 s |
| HEAD post-fix | phase0 worktree | **540** | 5 failed / 534 passed / 1 skipped (`57.01 s` serial) | 58 s |

- Slicing proof: 540 collected on **both** legs, 0 ERRORS; per-file counts identical (no node-count delta). (Dispatch predicted 537 at BASE; measured 540 — the blueprint test edit is body-only, node-id lists identical 14/14.)
- Digest form **BARE-ID** (`^(FAILED|ERROR)`, prefix + ` - <message>` suffix stripped):
  - BASE `889a75075a90c88aff71adce4ac8c15bea16ec0eac91d3a0c29283856f0b7d4e`
  - HEAD pre-fix `50a70d40…6347f` → `comm -13` = **3 NET-NEW**
  - HEAD post-fix `889a7507…7d4e` → **byte-identical to BASE** (cmp rc 0) → **NET-NEW = ∅**; BASE-only = ∅.
- Pre-fix NET-NEW (all 3× deterministic, not flaky, not order-sensitive):
  1. `test_pok_metadata_cap_unit.py::TestAC6AllowlistVerbatim::test_named_allowlisted_key_renders_verbatim_untruncated` — `assert 'ari_plane_tracking_policy' in '…"metadata": {}, "_omitted_metadata_keys": 1…'`
  2. `...::TestAC6AllowlistVerbatim::test_all_exact_families_render_verbatim` — `KeyError: 'deferred_key_rotation_f7_addition'`
  3. `...::TestAC15RecoveryPath::test_allowlist_survives_block_cap_pressure` — `KeyError: 'staged_release_v0290_ceremony_notes'`
  Root cause: the QW5 absolute metadata cap **supersedes the AC6/AC15 recovery hatch by design** (allowlisted keys now shed by priority); the tests still asserted the old contract.
- **Fix (test-only, committed):** `8d79ab060` — 1 file, +12/−3: each of the 3 tests now takes `monkeypatch`, sets `ENSEMBLE_METADATA_ABSOLUTE_CAP=0` (legacy hatch branch at `context_messages.py:1396-1411`), and documents the supersession; **all assertions unchanged, no skips**. Verified: 3 nodes × 3 isolation = 9/9 PASS; whole file 23/23; D2 540-node set → 5 pre-existing reds only; `test_phase0_quick_wins.py` 32/32 (QW5 pins undisturbed); porcelain 18 → 19 → 18.
- Pre-existing reds (both legs): 2 quarantined `test_instance_tools` planner-allow nodes + `tests/tools/test_bash_spawn_stamp.py` ×2 + `tests/tools/test_proc_secret_env.py` ×1 (the last 3 are base-identical but were **not** quarantined — now registered in QUARANTINE.md, §8).
- **Teardown verified**: worktree removed (`rc 0`), pruned, `grep -c phase0-base` = 0, FAKE_HOME dirs removed, main-checkout porcelain sha unchanged (`78a47d61…6294`), HEAD worktree line-count unchanged.

### 7.2 `_full_doc_` census (blast-radius disambiguation)

- 49 modules **define** `_full_doc_` in HEAD **and** in BASE — identical sets (`comm` both directions empty); `spawn_instance._full_doc_` @ `instance.py:4067`, `send_message._full_doc_` @ `:5358` in both.
- All-refs: HEAD 53 files / BASE 52; the sole HEAD-only ref file is `daemon/tools/_schema_registry.py` (the swap logic; it defines nothing). BASE has **no swap logic** (`NO_SWAP_LOGIC_AT_BASE`).
- The swap is **allowlist-only**: `_QW1_SLIM_TARGETS = frozenset({"spawn_instance", "send_message"})`; `_full_doc_for()` returns `None` for every other tool.
- ⇒ Tools other than the two targets do **not** change serialized descriptions BASE→HEAD (their `_full_doc_` feeds `tool_help` only). The 36 deferred `_full_doc_`/`convert_to_openai_tool` files are therefore low blast radius for this change — the declared drop is justified.

### 7.3 Provenance trap (for the record)

- pytest from a worktree CWD: rootdir insertion wins → worktree tree (proven per run).
- Plain scripts (harness/probes): `sys.path[0]` = script dir → `import daemon` resolves through the canonical `.pth` to the **wrong** tree unless `PYTHONPATH=<worktree>`; both harness and probes ran under that guard + a printed `daemon.__file__` proof.
- Tool shell is `dash`: `set -o pipefail` fails — capture exit codes via redirect-not-pipe.

---

## 8. ensure.md validation

Scope: Core (always-on, scoped to the change set). **Release Gate NOT run** — not warranted (§1).

### Critical (4/4)
- ✅ **No regressions in changed packs** — P1, P2, P3, P4, P5 PASS; P8 PASS (quarantine-adjudicated); Tier-1 NET-NEW = ∅ (digest byte-identical to BASE).
- ✅ **Deadlock / concurrency integrity** — `concurrency_atomic_unit_test` 94P/5F/74S; the 5 reds are QUARANTINE row 154 (`DetachedInstanceError`, base-proven), 0 net-new.
- ✅ **No sync DB calls on the asyncio loop** — same pack (thread-identity tests).
- ✅ **`dev.sh` includes `--timeout-graceful-shutdown 10`** — grep: `dev.sh:159` (invocation) + `:156` (comment).

### Important (2/2)
- ✅ **Converted-async callers await** — grep over `daemon/`: 0 non-awaited call sites (one comment-only hit at `daemon/services/message_processing_pipeline.py:504`).
- ✅ **Original deadlock scenario (parent→child→complete) without blocking** — covered by the concurrency pack PASS.

### Nice-to-have (informational)
- ✅ **No dead code from the fix** — every touched module imports cleanly on both legs (540-node D2 collection on both trees, 0 errors); `daemon/tools/instance.py`'s −291 lines are docstring→`_full_doc_` relocations whose symbols are referenced by the registry swap and pinned by 7 passing `_full_doc_` tests.

### ensure.md Improvement Notices
None. No requirement's method contradicts the pack/timeout/scoping rules. (One non-contradiction observation — registered pack scripts hardcode `.venv/bin/pytest` with no `${PYTEST:-…}` override, so they cannot run in a `.venv`-less worktree — is recorded in `LESSONS/2026-11-29-venv-less-worktree-pack-fallback-and-provenance.md`.)

---

## 9. Caveats / observations (non-blocking)

1. **QW1 margin is thin**: 3,969 vs the 3,800 target (+169, 4.4 %). Any future growth of the slim `__doc__` text could breach it; the golden suite pins parameters but not a docstring-token ceiling. Suggest a cheap pin: docstring SUM ≤ 300 tokens (currently 213).
2. **Harness `--baseline` is a kill-switch-off behavioural baseline, not a git-base measurement.** It cannot detect a change to the “legacy” path itself (editing `_full_doc_` moves both legs). Cross-checked here against the pre-change committed tree via the Tier-1 leg + the plan's historical measurement range (16,090–18,423 chars ≈ 4,021–4,606 tokens; measured 17,975 chars / 4,182 tokens — inside).
3. **QW2 `=0` is cosmetics-only by design** (§2.2) — consistent with the plan, not a defect.
4. **Pack-script portability**: hardcoded `.venv/bin/pytest` (3 scripts) → see LESSONS file; recommend `${PYTEST:-.venv/bin/pytest}`.
5. **QUARANTINE hygiene**: added the 3 base-identical pre-existing reds (`test_bash_spawn_stamp` ×2, `test_proc_secret_env` ×1) and corrected the line drift of the planner-allow row (`:4423/:5309` → def `:4527/:5418`, assert `:4555/:5441`).
6. **Harness stderr noise** (identical in both runs, pre-existing, unrelated): `Agent 'maintenancer': deny entry 'git_commit' is neither a known category nor a known tool`; memoir default-on note.
7. **PACKS.md had zero registration** for the Phase-0 test files/harness before this cycle — now registered (§10).
8. **The Phase-0 product code remains uncommitted** in the worktree (developer's call). This cycle committed only tester-owned artifacts (2 commits: the test-contract quick fix `8d79ab060`, and the verification docs).

---

## 10. Documentation updated

- `.agents/tester/PACKS.md` — new Phase-0 block: 3 ad-hoc unit packs, harness bench, kill-switch probe, Tier-1 dual-side leg (+ the one-file quick-fix commit).
- `.agents/tester/QUARANTINE.md` — 3 new pre-existing rows; planner-allow row line-drift corrected.
- `.agents/tester/RESULTS/2026-11-29-token-cost-phase0-verification.md` — this report.
- `.agents/tester/LESSONS/2026-11-29-venv-less-worktree-pack-fallback-and-provenance.md`.
- KB: provenance-trap gotcha recorded via `experience()`.

## 11. Action needed

- [x] QW5 legacy-hatch test contract updated + committed (`8d79ab060`) — **fold into the Phase-0 lane commit**.
- [ ] Developer: commit the Phase-0 product code (currently working-tree only) and include this report's pack registrations in the lane.
- [ ] (Nice-to-have) pack scripts: add a `${PYTEST:-…}` override.
- [ ] (Nice-to-have) add a docstring-token ceiling pin for QW1.
