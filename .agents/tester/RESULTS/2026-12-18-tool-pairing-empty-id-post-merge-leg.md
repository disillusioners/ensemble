# POST-MERGE SCOPED LEG — tool-pairing-empty-id @ merge `e1584466a` (2026-12-18)

Merge tip: `e1584466a37fe8c0340701494472eeaf832227ed` (P1 `dfaa03ab5135c2c4fa351ed429a2dedf27106b11` = origin/latest v0.32.88; P2 `772a0f8037915935d8b828372ff2f500f8938593` = lane tip; gate tip `604420fc0` is an ancestor). Merge worktree `/home/nea/ensemble-src-wt-merge-tool-pairing-empty-id` (detached, clean before and after; own venv `uv venv --python 3.13` + `uv sync --frozen`, 3.13.15 / pytest 9.0.2, `daemon.__file__` under the merge tree). Giter proofs re-verified by the tester (read-only): `git diff --numstat origin/latest HEAD -- daemon/ tests/` = 16 files, +6305/−58; the 9 T-16 corpus files 0-line vs base `f7149382f`.
Tester `f1d15d5b-423f-42c1-893d-1638a930cb31` · worker `8f20c156-c02c-4d48-a787-b356dcb3b318`. Evidence: `.ephemeral/tester/RESULTS/evidence/tool-pairing-empty-id/post-merge/` (43 files: commands.txt, df/free before/after, integrity.txt, s2a–s5 outputs, s3-* packs, s4-* smokes, rows/{M27,M30,M50}/{mutation.diff,red.out,green.out,sha.before,sha.after}). Config: canonical 51-name fence (per-variable, ONE line, no `#`), SW1=SW2=1 unless stated, `-p no:cacheprovider -p no:randomly -q --tb=short -rEf -n 0`, scratch under `/home/nea/.ens-scratch/tool-pairing-empty-id/post-merge/`.

## VERDICT: **PASS** for merge tip `e1584466a` — no red in any overlap suite, pack, pin, smoke or mutation row; nothing to attribute (lane / latest / interaction).

| Leg | Command (shape) | Collected / failed | Verdict |
|---|---|---|---|
| HEAD/status integrity | `git rev-parse HEAD`; `git status --porcelain --untracked-files=no` before AND after | `e1584466a37fe8c0340701494472eeaf832227ed` / 0 modified, 0 untracked outside `.venv`+`.ephemeral` | PASS |
| 2a merged `tests/unit/test_llm_error_classifier.py` (latest's els tests + lane family tests + SW2-ON pins) | fenced `pytest <file>`, timeout 300 | **127 passed**, rc=0; both lane ids present (`test_2013_invalid_params_typed_pairing_invalid`, `test_invalid_params_2013_typed_not_usage_limit`; `s2a.ids.txt` = 2 hits) | PASS |
| 2b latest's config tests + the lane's switch pin | `tests/unit/config/` + `tests/unit/tool_pairing_history/test_switch_resolvers_boot_line.py`, timeout 600 | **93 passed**, rc=0 (config file list in `s2b.config-files.txt`) | PASS |
| 2c the lane's 12 test files | one invocation, timeout 600 | **234 passed**, rc=0 (232 at `604420fc0` + latest's 2 classifier tests) | PASS |
| 2d `tests/unit/test_no_env_flag_remnants.py` | timeout 300 | **10 passed**, rc=0 | PASS |
| 2e the 9 T-16 corpus files | sha256 vs `git show f7149382f:<path>`; run at SW=1 and SW=0 (`--timeout=0`, timeout 900) | **9/9 byte-identical**; **222 passed** at SW=1 and **222 passed** at SW=0; collected **222** (`s2e.collect.count`) | PASS |
| 3 PACKS — house runner | `grep -rl 'PACKS.md' test/packs scripts .agents/tester` → no standalone parse/validate/dry-run runner exists (rows are run via their registered scripts/invocations) | `s3-runner.txt` | n/a (reported) |
| 3 PACKS — lane rows (invocation text verbatim) | `tool_pairing_lane_unit_test` · `tool_pairing_lane_integration_test` · `llm_error_classifier_unit_test` | **148 passed** (84 lane + 64 pre-existing nodes in the same directory) rc=0 · **23 passed** rc=0 · **127 passed** rc=0 → `RESULT: PASS` ×3 | PASS |
| 3 PACKS — latest's preserved rows | `sonic_pok_gate_embedded_stream_migration_unit_test` (registered script) · `sonic_ram_guard_orphan_mutants` (registered script) · `todo_graph_pg_test` | `RESULT: PASS` (20 passed, rc=0) · `RESULT: PASS` (positive control + 3 mutants exact, rc=0) · **SKIPPED** — requires live PostgreSQL (`PG_TEST_USER`/`PG_TEST_PASSWORD`; exit 78 when unset); no live PG in this fenced environment (`s3-skipped.txt`) | PASS / skipped-by-name |
| 4 import-cycle pin + daemon import smoke | `test_pairing_classifier_signatures.py::test_classifier_config_import_cycle_free_both_orders`; `python -c 'import daemon.config, daemon.llm_error_classifier, daemon.graph, daemon.tool_pairing_history'` and the reverse order, under the fence | **1 passed** rc=0; smoke1 rc=0 (`daemon/__init__.py` under the merge tree, 3.13.15); smoke2 rc=0 "both orders OK" | PASS |
| 5 T-9 stay-green pins (17 named) | `EVH/t9.named_nodes.txt` ids, SW=1 | **17 passed**, rc=0 | PASS |
| 6 mutation smoke M27 (SW2 gate broken) | in place, anchor by symbol `daemon/llm_error_classifier.py:664` | RED `ToolPairingInvalidError: …duplicate tool call id (family)` under OFF; sha before == after `41c7e1d68d72bfab…`; re-run **1 passed** | PASS |
| 6 mutation smoke M30 (pairing block above transient/usage-limit) | anchor `daemon/llm_error_classifier.py:1260/:1268` | RED `assert 59788 < 58549` (ordering); sha before == after `41c7e1d68d72…`; re-run **1 passed** | PASS |
| 6 mutation smoke M50 (collapse call dropped) | anchor `daemon/graph.py:12189` | RED `assert 2 == 1`; sha before == after `8dd2f79aa790…` (== lane-tip graph.py, untouched by latest); re-run **1 passed** | PASS |
| 6 resource hygiene | `df` before/after; venv kept | 81.58 GB → 81.57 GB free (−4.7 MB visible; venv inside the merge tree, gitignored) | PASS |

### What this leg proves
- The three disjoint-hunk overlaps coexist: `daemon/config.py` (latest's live-views/els/disk-watchdog config + the lane's switch getters/resolvers/boot INFO) — 93 config tests green, both-import-orders cycle-free; `daemon/llm_error_classifier.py` (latest's +19/−2 + the lane's +210) — 127 classifier tests green and the three lane mutation rows still bite at the merge tip; `tests/unit/test_llm_error_classifier.py` (latest's +32/−1 + the lane's +30/−10) — all green with the lane's ids intact.
- The lane's core files are byte-identical to the gated tip: `daemon/tool_pairing_history.py` `7fe80caa4adbe…`, `daemon/graph.py` `8dd2f79aa790…` (so the T-10 rows and the whole-tree sweep result carry over); the 9 T-16 corpus files are byte-identical to BASE (so T-16 (i)/(ii), T-14 and the original-symptom proof carry over).
- The PACKS registry merge (keep-both) preserved both the lane's block and latest's rows; the lane's three rows run green by their own invocation text.

### Not run / not verified
- `todo_graph_pg_test` — live PostgreSQL required (named above). The giter's Close Gate / Release Gate owns the PG family.
- No whole-tree leg at the merge tip (out of scope of this scoped leg; the lane's whole-tree result carries over by the byte-identity above, latest's own 190 commits were gated by their own lanes).

### PACKS row precision (one-line correction for the giter, not blocking)
The lane's `tool_pairing_lane_unit_test` row states 84 nodes (the lane's 8 unit files), but its invocation runs the whole `tests/unit/tool_pairing_history/` directory, which at the merge tip collects **148** (84 lane + 64 pre-existing `test_full_history_heal.py`/`test_w2_wiring.py` nodes). Either list the 8 files explicitly in the invocation or re-state the scope/count as "directory, 148 nodes (84 lane + 64 pre-existing)". Everything else in the block is accurate at the merge tip.

### Integrity
HEAD `e1584466a37fe8c0340701494472eeaf832227ed` before and after; tracked status EMPTY before and after (this report is the only untracked file the tester adds; the worker wrote only under `.venv/` and `.ephemeral/`); no git writes, no process killed, no credential value printed, live install untouched, nothing under `/tmp`.

**Gate chain: Phase A base leg (PASS) → Phase B Tier-2 gate @ `f8e02205d` (FAIL, 2 lane-caused docs reds) → scoped re-gate @ `604420fc0` (PASS) → post-merge scoped leg @ `e1584466a` (PASS). Ready for the push go.**
