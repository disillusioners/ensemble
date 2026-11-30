# Phase 1b — Pure-Python Output Compactor — Verification Report

- **Date**: 2026-11-30 (UTC)
- **Lane**: `feature/token-cost-p1b-output-compactor` (Token Cost Optimization, Phase 1b)
- **Worktree**: `<worktree>` (the 1b lane)
- **Tip at verification**: `d09bcac86f18762b4687bbfeb4920491daf7e59b` · **Base**: `bc54655419d9d99c62a3bf8e538e3694207c2c71` (= the Phase-1a merge)
- **Range**: 27 commits, 79 files changed (base→tip)
- **Tier**: **Tier 1** — mechanically confirmed: **0 of 6** Tier-2 core-seam paths touched (`daemon/graph.py`, `daemon/manager.py`, `daemon/api.py`, `daemon/services/instance_messaging.py`, `daemon/services/task_processor.py`, `daemon/services/job_queue_service.py`). Release Gate **not warranted**.
- **Plan**: `.agents/shared/planning/token-cost-optimization/phase1b-plan.md` (AC1–AC8; §2 must-survive contract; §3 marker + strict `never_worse`; §4 switches; §6.4 M1–M6; §7.2 ACs)
- **Method receipts**: the 1a cycle `.agents/tester/RESULTS/2026-11-30-token-cost-phase1a-verification.md` (540-node D2 set, BARE-ID digest, FC9 rule)
- **Tester instances**: G1 `380f6590` · G2 `122b2c85` · G3/G10/G11 `116d3d47` · G4 `3fdffe6e` · G5 `18b147f9` · G6 `95bd0d75` · G7 `8b42d59d` · G8 `4e4d8831` · ensure `92229626` · scrub `72431426` · commit `65c926b7`
- **Evidence**: `.agents/tester/RESULTS/2026-11-30-token-cost-phase1b-verification/` (logs `*.txt`, probes `probes/*.py`)

---

## 0. VERDICT

**READY — all gates PASS on the measured tip `d09bcac86`. No defect found in the 1b code.** Two plan-pin staleness items and one harness-artifact note are recorded (§12).

| Gate | Result | Receipt (short) |
|---|---|---|
| G1 Tier-1 dual-side NET-NEW | ✅ **∅** | 540/540 both legs; BARE-ID digest BASE = HEAD = `889a7507…7d4e` (`cmp` rc=0); D1 44/44 |
| G2 golden suite unchanged | ✅ PASS | 11/11 both legs ×2; fingerprints `b8f3730c…`/`1f3e2ab8…` unchanged; file `faac4131…` unchanged |
| G3 FC9 growth | ✅ PASS | **0 tok / 0.0000 %** on all 4 roles, both legs |
| G4 new lever in both states | ✅ PASS | truth table 18/18; list parser 10/10 + 6/6; **OFF byte-identical 186/186 vs the base tree** |
| G5 cross-lane | ✅ PASS | 1a per-cell shas + 4 column digests MATCH; 7 receipts byte-identical; Phase-0 truth table 108/108 vs 108/108, mismatches 0 |
| G6 acceptance instrument (M4) | ✅ PASS | 186 renders · **9,180 marker assertions · 0 violations**; kill-run mutation-proved; CRLF; never_worse 0 grew |
| G7 plain clone | ✅ PASS | 44/44 suite + 20/20 harness from a plain clone; harness rc=0 with import guard ok; ORDER mutation RED→GREEN |
| G8 Emperor's sweep + over-redaction | ✅ PASS | 0 real hits in 8 classes; over-redaction gone; corpus re-derivation **changed=0** |
| G9 pack registry | ✅ done | 1b suite (44) + harness tests (20) + companions registered |
| G10 harness | ✅ PASS | both bases; import guard ok; baseline compactor-independent (stubbed, figures unchanged); current == fresh run |
| G11 band (CORPUS-RELATIVE) | ✅ PASS | every count matches the developer's (count deltas 0); no worst case grew; 31 compacted / 31 no-op |
| ensure.md Core | ✅ PASS | Critical 4/4 · Important 2/2; concurrency 173 → 94 P / 5 F / 74 S, 5 reds = QUARANTINE row 154 ⇒ net-new ∅; 0 of 13 pack files changed |

---

## 1. Scope Decision

**Full suite NOT run.** Change set = 79 files: the compactor `daemon/tools/_output_compactor.py` (new), the two seams `daemon/tools/bash.py` + `daemon/tools/proc_tools.py`, the harness `tests/benchmarks/measure_output_tokens.py` + `_harness_common.py`, the builder `tests/benchmarks/build_output_corpus.py`, the new suites `tests/unit/test_output_compactor.py` + `tests/unit/test_output_compactor_harness.py`, the 64-file corpus, and the two receipts. No core seam touched ⇒ **Tier 1** + the changed packs + the cross-lane checks (the 1b diff edits SHARED seams, so the 1a and Phase-0 levers were re-verified — G5).

---

## 2. G1 — Tier-1 dual-side leg (BASE `bc5465541` vs HEAD `d09bcac86`)

| Leg | Collected | Passed | Failed | Skipped | rc | Runtime |
|---|---|---|---|---|---|---|
| BASE (detached scratch @ `bc5465541`) | **540** | 534 | 5 | 1 | 1 | 67 s |
| HEAD (worktree @ `d09bcac86`) | **540** | 534 | 5 | 1 | 1 | 65 s |
| HEAD D1 (`test_output_compactor.py`) | **44** | 44 | 0 | 0 | 0 | 13 s |

Per-file node counts identical on both legs (programmatic compare): 209 + 83 + 49 + 32 + 27 + 23 + 17 + 17 + 15 + 14 + 14 + 12 + 9 + 9 + 5 + 5 = 540. Mode: serial, default addopts, `--tb=short -q -p no:cacheprovider`, `timeout 300` per leg, per-variable env scrub.

**BARE-ID digest** (`^(FAILED|ERROR)`, prefix+suffix stripped, sorted): BASE `889a75075a90c88aff71adce4ac8c15bea16ec0eac91d3a0c29283856f0b7d4e` · HEAD `889a75075a90c88aff71adce4ac8c15bea16ec0eac91d3a0c29283856f0b7d4e` → `cmp` rc=0. **NET-NEW = ∅ · BASE-only = ∅** — the same digest string as every Phase-0/1a round. The compactor seams introduced **no regression** in the D2 set.

**Baseline debt (both legs, all QUARANTINED):** `test_bash_spawn_stamp.py` ×2 (row :10) · `test_proc_secret_env.py` ×1 (row :11) · `test_instance_tools.py` planner-allow ×2 (row :22). **0 un-quarantined reds.** *Harness artifact (noted in QUARANTINE row 159):* the two `test_bash_spawn_stamp` reds are caused by the ambient `ENSEMBLE_BASH_TRACKING_ID` leaking into the pytest env; the fence was kept unchanged to preserve digest comparability with the Phase-0/1a baselines.

**D1:** `tests/unit/test_output_compactor.py` 44 collected / 44 passed (rc=0); `tests/benchmarks/measure_output_tokens.py` contributes **0 pytest nodes** (a CLI harness — its 20 harness tests live in `tests/unit/test_output_compactor_harness.py`, see G7). Both absent at BASE (`git show bc5465541:<path>` rc=128).

---

## 3. G2 golden + G3 FC9

**G2** — `tests/unit/test_tool_selection_golden.py`: 11 collected / 11 passed on HEAD and BASE, ×2 runs each (rc=0, 0 deselected ⇒ non-vacuous); per-leg determinism identical after timing-strip; cross-leg node-id sets and sanitized output identical; `function.parameters` fingerprints **unchanged** vs the 1a pins — spawn_instance `b8f3730c31c0d9df…`, send_message `1f3e2ab8a1b77428…` (both switch states, HEAD == BASE); suite file byte-identical across base / tip / working tree (`faac4131002647a7…`, `diff --stat` empty).

**G3 FC9** (`growth_tokens ≤ max(10,000, 0.25·baseline)` ∧ `growth_pct ≤ 0.25`) — the 1a harness `--current` on both legs:

| role | BASE | HEAD | growth | pct | verdict | within-tree base→current |
|---|---:|---:|---:|---:|:--:|---:|
| leader | 20,789 | 20,789 | 0 | 0.0000 % | ✅ | −4,384 (−17.42 %) |
| developer | 15,977 | 15,977 | 0 | 0.0000 % | ✅ | −4,384 (−21.53 %) |
| reviewer | 18,264 | 18,264 | 0 | 0.0000 % | ✅ | −4,384 (−19.36 %) |
| tester | 20,415 | 20,415 | 0 | 0.0000 % | ✅ | −4,384 (−17.68 %) |

**FC9 growth 0 tok on every role, both legs** — the 1b seam edits did not change any tool schema.

---

## 4. G4 — THE NEW LEVER IN BOTH STATES

**Truth table — `ENSEMBLE_OUTPUT_COMPACTOR`** (18 values, one isolated subprocess per cell): UNSET/`1`/`""`/`yes`/`on`/`true`/`2` ⇒ **enabled**; `0`/`false`/`FALSE`/`False`/`no`/`NO`/`off`/`OFF`/`" 0 "`/`"0 "`/`" 0"` ⇒ **disabled**. Default ON; only `{0,false,no,off}` case/whitespace-insensitively disables; unknown/empty ⇒ ON.
**Delegation proven:** the global boolean has **no own env-flag copy** — `env_flag_enabled(GLOBAL_SWITCH)` at `daemon/tools/_output_compactor.py:194` (imported from `.._env_flag`); the module's only `os.environ.get` is the dedicated list parser at `:204`; zero `_DISABLE_VALUES`-style constants.

**List parser — `ENSEMBLE_OUTPUT_COMPACTOR_FAMILIES`** (list-valued DISABLE list): empty/whitespace ⇒ `{}`; comma split with whitespace strip; case-insensitive (`PYTEST_COLLECT` → `pytest_collect`); duplicates collapse; unknown name ⇒ ignored with **exactly one WARN** ("ignoring unknown family name(s)… bogus (known: git_diff, grep, ls, ls_find, pytest, pytest_collect)"). **Semantics 6/6:** disabling one family leaves the others compacting — nothing disables more than intended. *Caveat (measured):* grep/ls/ls_find have **no compacting representative** on the committed corpus (all 24 of their files are strict `never_worse` no-ops), so for those three the per-family disable is byte-identical in both states by construction.

**OFF byte-identity — the strongest check: 186/186 comparisons, 0 mismatches.** With `ENSEMBLE_OUTPUT_COMPACTOR=0` (read at call time — the module was imported with the var absent, so a baked switch would have compacted), all 62 corpus files through 3 call shapes — bash seam, proc_logs seam, direct — were compared against a **`bc5465541` scratch tree** running the pre-1b seams. OFF ⇒ **0 of 186** `compacted:` markers; the direct shape is 62/62 byte-equal to input; the seam shapes drop lines only via Phase 0's unconditional tail net — today's behaviour, identical on both trees.

---

## 5. G5 — CROSS-LANE: the 1a lever and the Phase-0 levers are UNMOVED

- **1a per-cell shas MATCH** the 1a pins: scoped `9ab83b80e7993b4c…` (leader/task-01) · compact `efb15f7223546f1d…` (explorer) · full `7e4eb8171c8a908a…24c24c02` (watcher). All four 2×2 column digests MATCH: `c11d11a2…` / `b1069c84…` / `50788a08…` / `50788a08…`; kind distribution C1 = scoped 47 / compact 3 / full 1. *(The committed 1a probe's manifest constant `53115781…` is stale — the real committed manifest is `ff950bf0…`; the probe copy changed exactly that one line.)*
- **1a receipts byte-identical:** `git diff --stat bc5465541..d09bcac86 -- <7 receipts>` EMPTY; shas match the 1a pins — `phase1a_baseline 6fee5a7e…` · `phase1a_current c507e99e…` · `phase1a_progressive_off 96c605fd…` · `phase0_baseline faa029a1…` · `phase0_current 54ca0c07…` · fixture `1bb0b335…` · task_texts manifest `ff950bf0…`.
- **Phase-0 truth table after the seam edits:** HEAD 108/108 cells · BASE 108/108 cells · **comparable 108, mismatches 0 → IDENTICAL** (one isolated subprocess per cell; the first attempt hit the 300 s probe timeout at 74/108, was discarded entirely, and re-run clean under `timeout 900` — the 1a precedent). All 6 PUBLIC wrapper names import from the 1b tree; `daemon/_env_flag.py` byte-identical base↔tip (`e2e8c347…`).
- **Phase-0 pins:** `test_phase0_quick_wins.py` 32/32 (2.92 s) · `test_phase0_fc9_baseline.py` 6/6 (0.37 s).
- **The 1a switches untouched:** `git diff --stat bc5465541..d09bcac86 -- daemon/services/context_messages.py daemon/services/_blueprint_scope.py` **EMPTY**; blobs `04040489…` / `483dede6…` identical base = tip.

---

## 6. G6 — THE ACCEPTANCE INSTRUMENT (M4)

- **M4 must-survive: 186 renders (62 files × 3 shapes), 9,180 marker assertions, 0 violations** (`M4_pass=True`), using the harness's own `_extract_markers` + `check_markers`. `never_worse` 0 · `marker_wrong` 0 · `marker_placement` 0.
- **Kill-run case (the T1 blocker) PASS and mutation-proven:** the 3 developer tests are GREEN (`test_exit_code_survives_killed_run_last_captured`, `…_capped_window_inside_captured`, `…_custom_reporter`). In a `<scratch>` copy, neutralizing the `end < total` guard at `_output_compactor.py:580` turned `test_exit_code_survives_custom_reporter` **RED** — the output collapsed to `compacted: 4 lines -> 1`, dropping the unterminated block **including `EXIT CODE: 1`**; restored byte-identically to sha `88ad93f9…` → GREEN. Only header-terminated blocks are dropped.
- `--co` / `--collectonly` aliases both resolve to `pytest_collect` and compact with a marker. The collect-only ERROR block (`ERROR collecting …` + `Traceback` + `ModuleNotFoundError` + `short test summary info`) survives verbatim while the node list is replaced (never silently dropped).
- **CRLF identity:** the no-op CRLF input returns byte-identical with no marker; a compacted CRLF input keeps `\r` on surviving lines with exactly one marker; 3,000 random adversarial cases — 0 grew.
- **never_worse from the outside:** 0 outputs grew; **88 compacted / 98 no-op** (bash 31/31 · direct 31/31 · proc_logs 26/36 — the 5-file gap is the plan's R7 conservative content fallback for `proc_logs`, which has no command; never guess destructively).
- **Marker correctness:** exactly one `compacted: N lines -> M` per compacted output, N/M matching the actual counts, marker LAST, absent when not compacted.
- **M3 behavioural delta** (kept lines ⊆ input, verbatim): pytest 701→696 (progress dots) · git_diff 1302→1217 (context/payload 54, other 32) · pytest_collect/grep/ls_find/ls no-ops.

---

## 7. G7 — plain-clone reproducibility

True `git clone` (git-dir `.git`, absent from `worktree list`) at `d09bcac86`: `tests/unit/test_output_compactor.py` **44 collected / 44 passed** (7.68 s, 0 deselected) · `tests/unit/test_output_compactor_harness.py` **20 collected / 20 passed** (7.23 s) · harness `--help` rc=0 · harness `--current --output-dir <scratch> --expect-prefix <clone>` **rc=0** with the import guard `ok` for `_output_compactor` and `_tail_truncate`, `STALE_TREE_PREFIXES = ()` derived empty, M4/M5/M6 GREEN (violations=0). **ORDER mutation re-proof:** swapping the seam at `bash.py:1850-1851` so the domain compactor runs after the tail net turns `test_order_structural` (`test_output_compactor.py:448`, AST call-order) RED (1F/1P); restore sha `fe3b8c82…`; re-run GREEN 44/44. Both suites absent at BASE (rc=128); 0 path literals.

---

## 8. G8 — the Emperor's sweep + the over-redaction check

**Sweep over the committed 1b set (68 paths = 64 fixtures + 2 benchmarks + 2 receipts): 0 real hits** in IPv4 · cred-URL · AKIA/ASIA · PEM · secret-assignment · UUID · host:port · `:<pg-port>/:<pg-port>` · absolute host paths. The 8 sweep-regex matches are documentation/code vocabulary (the README quoting the patterns; `token = match.group(1)` as the non-secret example; the builder's own `SECRET = re.compile(` line; the harness's `--output-dir` docstring). **Exempt by rule:** hex ≥32 = 186 · base64 ≥32 = 989 — the git-diff family needs its blob SHAs.

**Over-redaction: GONE.** The source reference is present verbatim (real path `psycopg_binary/_psycopg/waiting.pyx:241` at `pytest/002_g1r-pg-lane.log.txt:324/:368/:387/:431`, no `<port>`); the type annotation is present verbatim at `git_diff/027_G5_site_diffs.txt.txt:731` as `+def _looks_like_path(token: str) -> bool:`, no `<secret>`. Every remaining placeholder is a legitimate redaction of a real value. **0 over-redactions.**

**Corpus re-derivation with the committed builder (run in a `<scratch>` `git-archive` export): `entries=62 changed=0`**; independent sha256 comparison **64 files, 0 mismatches, 1,735,127 B**.

**Receipts:** `phase1b_baseline_tokens.json` `9eb80692693132f2…` **15,696 B** · `phase1b_current_tokens.json` `6e02600c78eb4401…` **42,150 B** (both match); the 1a + phase-0 receipts untouched by the 1b diff.

---

## 9. G10 — the harness

- **Both token bases named** on every figure; estimator `{"bases":[cl100k_base,o200k_base],"library":"tiktoken","version":"0.12.0"}`. **Import guard:** `tree-resolution stamp: daemon.tools._output_compactor -> <worktree>/daemon/tools/_output_compactor.py (ok)` (+ `_tail_truncate`); all four module paths asserted under the worktree from a neutral CWD.
- **Baseline compactor-independence — PASS, with a precision correction.** The harness's baseline path neither imports nor constructs the importing adapter (`measure_output_tokens.py:1156/:1158`), **but** the module is transitively imported at package load (`daemon/tools/__init__.py:3` → `bash.py:27` → `._output_compactor`), so the literal "not imported" holds only for the harness's own code path. **Effective proof:** with the module importable but `compact`/`compact_output` replaced by raising stubs, baseline ran rc=0 with figures **unchanged**; committed baseline == fresh tip baseline == stubbed baseline (section-equal). Before-side totals 427,149 / 431,942 over 62 files.
- **Current receipt == fresh run:** two `--current --output` runs both `6e02600c78eb4401…` / 42,150 B = committed. Default runs print "no output requested — nothing was written".

---

## 10. G11 — the independent per-family table (**ALL FIGURES CORPUS-RELATIVE, §1.5**)

| family | o200k before→after | % saved | cl100k before→after | % saved | count Δ vs developer |
|---|---:|---:|---:|---:|---:|
| grep | 168,667→168,667 | 0.00 % | 166,512→166,512 | 0.00 % | 0 |
| pytest | 99,343→96,034 | 3.33 % | 98,604→95,283 | 3.37 % | 0 |
| pytest_collect | 94,051→38,307 | **59.27 %** | 91,981→37,395 | **59.34 %** | 0 |
| git_diff | 55,243→53,056 | 3.96 % | 55,535→53,365 | 3.91 % | 0 |
| ls_find | 13,107→13,107 | 0.00 % | 12,879→12,879 | 0.00 % | 0 |
| ls | 1,531→1,531 | 0.00 % | 1,638→1,638 | 0.00 % | 0 |
| **TOTAL** | **431,942→370,702** | **14.18 %** | **427,149→367,072** | **14.06 %** | 0 |

Every before/after count matches the developer's table exactly (all count deltas = 0; % differences are rounding only). **Worst cases (largest committed file per family): none grew** — grep 96,218→96,218 · pytest 20,169→20,114 · pytest_collect 16,991→16,991 · git_diff 14,521→13,951 · ls_find 8,679→8,679 · ls 1,531→1,531. **31 compacted / 31 byte-identical no-ops** (git_diff 8 · pytest 17 · pytest_collect 6 · grep/ls/ls_find 0); all changed rows `kept_lines_verbatim=True`; M4/M5/M6 passed across 8 states.

---

## 11. ensure.md (Core, blast-radius scoped)

| Requirement | Priority | Result |
|---|---|:--:|
| No regressions in changed packs | Critical | ✅ G1 NET-NEW ∅ · D1 44/44 + 20/20 · golden 11/11 |
| Deadlock / concurrency integrity — `concurrency_atomic_unit_test` | Critical | ✅ 173 collected / **94 P / 5 F / 74 S** (120.0 s, no timeout) — the same 5 reds = QUARANTINE row 154 (`test_instance_metadata_atomic.py` ×5, `DetachedInstanceError`) ⇒ **net-new ∅**; mode: the script clears default addopts, no xdist, 0 `no_xdist` marks; both timeout layers kept (300 s / 280 s) |
| No sync DB calls on the asyncio event loop | Critical | ✅ same pack (thread-identity tests) |
| `dev.sh` includes `--timeout-graceful-shutdown 10` | Critical | ✅ `dev.sh:159` (comment `:156`) |
| Converted-async callers await | Important | ✅ 0 non-awaited call sites (all 10 sites use `await`) |
| Original deadlock scenario without blocking | Important | ✅ covered by the concurrency pack |

**Delta check (base→tip):** 0 of the pack's 13 test files and 0 of the directly-exercised daemon modules changed — the 1b diff touches only the tool seams (`daemon/tools/_output_compactor.py` new, `daemon/tools/bash.py`, `daemon/tools/proc_tools.py`). The empirical re-run confirms the outcome could not have moved.

**Improvement notices:** none against ensure.md itself. The known **pre-existing** pack-script defect (D1 of the 1a cycles) persists: `set -euo pipefail` + unguarded `EXIT_CODE=$?` makes the `RESULT:` line unreachable when pytest exits non-zero (raw rc=1). Developer's lane (~3-line fix).

## 12. Defects & observations

**No defect in the 1b code.** Observations:
- **O1 (🟢, planner)** — plan §6.1 pins are **stale**: committed manifest `17f273bab793…` and README `a95dd28b6c85…` (your commission carried the committed values; the plan still carries the pre-re-scrub `c21b4d803ee3…` / `1eb560900d41…`); the committed set is 64 files / 1,735,127 B vs the plan's 1,732,934 B (+2,193 B from the re-scrub).
- **O2 (🟢, planner)** — plan §1.2's committed-corpus TOTAL (431,888 / 427,099) is **54 tokens stale** vs the harness/receipt (431,942 / 427,149) — the re-scrub delta; no commissioned figure differs.
- **O3 (🟢, harness artifact)** — the two `test_bash_spawn_stamp` reds are caused by the ambient `ENSEMBLE_BASH_TRACKING_ID`; QUARANTINE row 159 already tells future legs to scrub it. The fence was kept unchanged to preserve digest comparability with the Phase-0/1a baselines — a future cycle that adds `-u ENSEMBLE_BASH_TRACKING_ID` will change the baseline digest (expected).
- **O4 (🟢, by design)** — the `proc_logs` seam compacts 26/36 where the bash seam compacts 31/31: the 5-file gap is the plan's R7 conservative content fallback (no command ⇒ unrecognised bodies return unchanged).
- **O5 (🟢)** — the committed 1a render probe's manifest constant (`53115781…`) is stale vs the committed manifest (`ff950bf0…`); the 1b cross-lane probe copy changed exactly that one line.

## 13. Residuals

1. **The 65–85 % band is PARTLY SUPPORTED (pytest) / REFUTED (git)** — measured 59.27 % on `pytest_collect`, 3.33 % on `pytest`, 3.96 % on `git_diff`; **0.00 % on grep/ls/ls_find** (no cap active / no measured basis). All CORPUS-RELATIVE — no fleet-level headline (plan §1.5).
2. grep/ls/ls_find have no compacting representative on the committed corpus ⇒ their per-family disable check is vacuous by construction.
3. §4.5-style rule coverage: the kill-run path is covered by the 3 developer tests + the mutation proof; the "captured block is the LAST section" case is exercised.
4. **Verdict binds to `d09bcac86`.** Any code/test movement ⇒ re-run G1 (and G4/G6 if the compactor or the corpus changed).

## 14. Documentation updated

- `.agents/tester/PACKS.md` — new Phase-1b block (newest-first): the 1b suite (44) + the harness tests (20) + the harness bench + the Tier-1 leg + the lever probes + the M4 probe + the sweep.
- `.agents/tester/RESULTS/2026-11-30-token-cost-phase1b-verification.md` — this report.
- `.agents/tester/RESULTS/2026-11-30-token-cost-phase1b-verification/` — the evidence (scrubbed to the lane's strict-zero convention before commit).

---

## 15. ADJUDICATION (read-only follow-up, 2026-11-30) — does the corpus builder ENFORCE "writes only under the fixture dir"?

**Dispute:** tidier = UNENFORCED (citing `:149-151`, no `normpath` / reject-absolute / reject-`..` before `open(out, "wb")`); reviewer = ENFORCED (citing `:32`, `:149-153`, `:169`).

**The code (`tests/benchmarks/build_output_corpus.py`, verbatim):**
- `:13-14` — the claim: *"Never writes outside tests/benchmarks/fixtures/output_compactor/."*
- `:30-32` — the output ROOT is a fixed constant derived from `__file__`: `HERE = os.path.dirname(os.path.abspath(__file__))` · `ROOT = os.path.dirname(os.path.dirname(HERE))` · `CORPUS = os.path.join(ROOT, "tests", "benchmarks", "fixtures", "output_compactor")`.
- `:133` / `:149` — per-file target: `manifest = json.load(open(MANIFEST, …))` … `out = os.path.join(CORPUS, entry["file"])` — the name comes from the **committed manifest** (internal), not from argv/env.
- `:149-154` — the write site: `before = open(out, "rb").read() if os.path.exists(out) else None` … `with open(out, "wb") as fh: fh.write(data)`. The only `raise` in the loop (`:145-146`) is a **scrub-residual** guard, not a path guard.
- `:169-170` — the manifest write: `with open(MANIFEST, "w", …)`.
- **CLI/argv: NONE** — no `argparse`, no `sys.argv`, no `--out-dir`, no env read (`sys` is used only at `:179` for `sys.exit(main())`). **No dry-run / check mode**; README step 3 runs it in place.
- **Explicit guard before the write: NONE** (lines 132–175 inspected — no `normpath`, `resolve()`, `.relative_to(CORPUS)`, `is_absolute()`, `..` check, or reject).

**Consequence (data flow to `open(out, "wb")`):**
- an **absolute** `entry["file"]` (e.g. `/etc/x`) → `os.path.join(CORPUS, "/etc/x")` discards the prefix → **WRITTEN outside the fixture dir**;
- a **`..`-escaping** name → `CORPUS/../../x`, unnormalized, resolved by the OS outside `CORPUS` → **WRITTEN**.
- Both are **WRITTEN, not REJECTED**. The "only under the fixture dir" property holds **by construction** (fixed root + names from the internal committed manifest), not by any checked invariant.

**Test coverage:** `grep -rn build_output_corpus tests/` → only prose refs, the benchmark's import (`measure_output_tokens.py:81`, `main()` guarded — import writes nothing), and pure-function calls in `test_output_compactor_harness.py` (`CLASSES`/`rescan`/`UUID`). **0 tests execute the builder's `main()`; 0 tests exercise an escaping output path or assert rejection.**

**Verdict: DOCSTRING-ONLY (`tests/benchmarks/build_output_corpus.py:13-14`) — follow-up.** The reviewer's citations show path *construction*, not *enforcement*; the tidier's reading is correct. *Follow-up (developer's lane, ≈4 lines):* before `:153`, reject `os.path.isabsolute(out)` and require `os.path.normpath(out).startswith(CORPUS + os.sep)` (or `Path(out).resolve().relative_to(Path(CORPUS).resolve())` → raise on escape), plus one test that feeds an absolute and a `..` name and asserts rejection. Severity 🟢 — the manifest is internal, so the exposure is a repo-internal misuse, not an external input path; but the docstring's "Never writes outside" is currently a promise, not a guard.
