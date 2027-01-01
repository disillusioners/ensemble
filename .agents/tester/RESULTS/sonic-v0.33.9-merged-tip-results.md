# SONIC MERGED-TIP VERIFICATION — v0.33.9 "THE TRUTHFULNESS TRIO" (merged tip a06829b8a)

**Verdict: TEST: PASS** (item 6 not verifiable — see NOT-VERIFIABLES)

- **Tip under test:** `a06829b8a` ("! New version 0.33.9"), branch `feature/v0.33.9-truthfulness-trio`.
  Parent merge `4e14dfd6f`; base `178c901334` (v0.33.8 tag) is an ancestor.
- **Tester worktree (one, retired at end):** `/home/nea/ensemble-src-wt-v0339-cut` (registered, now removed).
- **Interpreter:** `/home/nea/ensemble-src/.venv/bin/python` (py 3.13.15). Proven:
  `sys.executable=/home/nea/ensemble-src/.venv/bin/python` and
  `daemon.__file__=/home/nea/ensemble-src-wt-v0339-cut/daemon/__init__.py`.
- **Fences honoured:** no write to live install (`/home/nea/agents-ensemble`), no write to live
  checkout working tree (`/home/nea/ensemble-src`) except this RESULTS file under `.agents/tester/RESULTS/`;
  no env/DB write, no restart, no promote, no tag, no stage, no push. All mutations on the worktree
  restored byte-identically (sha256 recorded).

## 1. GREEN AT THE MERGED TIP — pin files + pack

Command:
```
pytest tests/unit/test_truthful_close_receipt_pins.py \
       tests/unit/tools/test_probe_outcome_truthfulness.py \
       tests/unit/test_disk_watchdog_stage_tree_repo_tier.py -q
```
Result: **55 passed in 83.66s** (8 + 38 + 9).

Pack:
```
bash test/packs/stage_tree_close_authority_sonic_test.sh
```
Result: **RESULT: PASS=2 FAIL=0** (LEG1 9 passed; POS-CONTROL 3/3).

## 2. P2 DOCSTRING MUTANT — KILLS (corrected mutant) / does NOT kill (re-derivation)

- Mutant A (hardcode ATTESTATION's `build_identity` to "UNPROVEN", receipt reads attestation's):
  planted at `scripts/maintenance/retire_stage_trees.sh:850` (`"build_identity": identity,` → `"build_identity": "UNPROVEN",`).
  Result: **1 failed** — `test_p2_close_receipt_and_attestation_agree_on_the_build_identity` RED:
  `assert attestation["build_identity"] == "PROVEN"` → `'UNPROVEN' == 'PROVEN'`. VERBATIM RED recorded.
  Restored: sha256 `f5c36036fccf10329df36af735b609ee0b7ef00093c21eb838448a5a6d7a527b` (byte-identical).
- Mutant B (re-derive in close path: `identity = build_identity(tag, be_fields)` at :3184):
  Result: **1 passed** (NOT killed) — confirms the corrected docstring's claim.
  Restored: sha256 `f5c36036fccf10329df36af735b609ee0b7ef00093c21eb838448a5a6d7a527b` (byte-identical).

## 3. F1 STRENGTHENED PIN — negative assertion can fail

- Planted "SAME STATIC census" into `docs/runbooks/stage-tree-lifecycle.md` (append).
  Result: **1 failed** — `test_runbook_states_the_receipt_reconciliation` RED:
  `assert "SAME STATIC census" not in flat` → contained. VERBATIM RED recorded.
- Restored byte-identically: sha256 `cfab26d7e235ec74d63be7837c5c6bb54d52081174e98e22301d33ebe94434e0`.
- Pin green after restore: **1 passed**.

## 4. P6 STILL KILLS — precedence mutant

- Mutant: revert precedence to `reconciled` before `overdue` at :3174 (executor-receipted checked first).
  Result: **1 failed** — `test_p6_the_mixed_state_line_reads_pending_executor` RED;
  produced line reads `rc=0 kv-leg=executor-receipted` (as required). VERBATIM RED recorded.
- Restored byte-identically: sha256 `f5c36036fccf10329df36af735b609ee0b7ef00093c21eb838448a5a6d7a527b`.
- Pin green after restore: **1 passed**.

## 5. VERSION SITES

Four sites read `0.33.9`: `pyproject.toml:3`, `daemon/__init__.py:3`, `tests/test_api.py:231`, `uv.lock:482`.
CHANGELOG stated figures verified by measurement (base `178c901334` → tip `a06829b8a`,
excluding release-vehicle artifacts + version sites):
- 12 files of CONTENT, +2463/−123 (measured: 12 files, +2463, −123) ✓
- 38 commits (measured on the commit carrying the entry: 178c901334..1d6bd77ed = 38) ✓
- Migration delta: 0 files under `daemon/migrations/versions/` ✓

## 6. INTEGRATED SWEEP — NET-NEW REDS

NOT VERIFIED on this run (budget saturated — see NOT-VERIFIABLES). Prior verification on the content
tip `a6a379b9f` (byte-identical carried files) measured: 6 failed / 1273 passed, the same 6 node ids
on base `c55cf0ef0` → net-new reds = 0.

## 7. FIXTURE SAFETY — escape guard proven

`_assert_not_live_shaped` (tests/unit/test_stage_tree_s2o3_leg.py) called directly:
- REFUSES `/home/nea/ensemble-src/.env` (--census) → live-shaped path
- REFUSES `/home/nea/agents-ensemble` (--close) → live-shaped path
- REFUSES `/home/nea/ensemble-src-wt-v0339-cut` (--close) → live sibling worktree
- REFUSES `/home/nea/ensemble-src-wt-sonic-tester-v0339` (--close) → live sibling worktree (prefix)
- REFUSES `/home/nea/ensemble-src/data` (--evidence-dir) → live-shaped path
- ACCEPTS `/tmp/scratchpad/probe/census.json`
P6 helper (`_start_mixed_state_helper`) writes only `census_path` and `mixed-extra-row.json`,
both derived from the test's `tmp_path` census path. No live path touched.

## RETIREMENT RECEIPT

Worktree `/home/nea/ensemble-src-wt-v0339-cut` retired via `git worktree remove`
(asserted present in `git worktree list --porcelain` before removal; post-removal grep count = 0).
No manual `rm -rf` performed.

## NOT-VERIFIABLES

- Item 6 integrated sweep (6 failed / ~1273 passed) NOT run on the merged tip: the host budget
  was saturated (fleet reserved 4.2 GB / 4.3 GB, execution ceiling 0) throughout this lane; every
  bash invocation returned `budget-reservation-saturated` / `daemon_draining` until late. The
  prior verification on the content tip `a6a379b9f` (whose carried files are byte-identical to the
  merged tip, per §0 of the prior results) measured 6 failed / 1273 passed with the same 6 node ids
  on base `c55cf0ef0` (net-new reds = 0). I did not re-measure independently; the merged tip's
  additional commits (merge `4e14dfd6f` + version bump `a06829b8a`) touch only CHANGELOG, version
  sites, merge metadata and the truthfulness trio's doc/pin refinements already covered by items
  1–5, so no new red is expected, but that expectation is not itself a measurement.
PY