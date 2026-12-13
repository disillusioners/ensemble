# LESSONS — restart-executor poison-row verification method (2026-12-13)

## 1. Bash packs that invoke pytest INTERNALLY need the class-3 fences at the OUTER env
`tests/packs/journal_defer_kind_nonterminal_unit_test.sh`, `test/packs/release_journal_unit_test.sh`, and `test/packs/upgrade_alerting_unit_test.sh` call pytest inside the pack. Without `ENSEMBLE_PYTEST_SCRATCH_ROOT=<mktemp>` + `PYTEST_ADDOPTS="-p no:cacheprovider"` on the OUTER invocation, session dirs and `.pytest_cache` land in the worktree (observed: `.pytest-scratch/session-*` + `.pytest_cache/v/cache/lastfailed`). All four artifacts were gitignored, so `git status` stayed clean and the violation was only visible on a bounded mtime sweep.
**Rule:** for any bash pack whose body calls pytest, pass both fences through the outer env; verify with an in-window mtime sweep, not `git status` alone.

## 2. `git archive` scratch repos break rev-pinned packs — fetch the one pinned object
`preflight_census_test.sh` and `upgrade_tool_interlock_unit_test.sh` resolve a pinned BASE rev with `git cat-file -e "$REV^{commit}"`. A single-commit scratch repo fails with `FATAL: rev … not in the object store` (or a loud "the pin did NOT run — a skipped guard is not a guard").
**Fix:** `git -C <scratch> fetch --no-tags /home/nea/ensemble-src <full-sha>` (abbreviated shas fail with `couldn't find remote ref`). Local object transfer only — no push, no merge, no commit.

## 3. `.venv`-hardcoded packs in a venv-less worktree
`upgrade_tool_interlock_unit_test.sh` hardcodes `timeout 110s .venv/bin/pytest` with no fallback → rc=127 environment failure. A transient gitignored `.venv` symlink to `/home/nea/ensemble-src/.venv` restores the canonical interpreter (3.13.15 / pytest 9.0.2); remove it after the leg. `upgrade_alerting_unit_test.sh` has a `|| python3` fallback and resolves via the venv-first PATH instead.

## 4. The §20 selector exists — do not run the whole 234 KB suite
`RJ_ONLY=restart-executor bash tests/test_release_journal.sh` runs only the restart-executor family (65 assertions, 72 s) and bypasses §1–§19. Use it for lane work on that section; the whole suite exceeds 300 s (`== stage ==` alone ≈ 200 s) and needs a ~1200 s budget for a full dual-side.

## 5. Dual-side of a CHANGED test file must use the BASE version at base
For `preflight_census_test.sh` the lane version asserts a total of 40 while base asserts 39. Running the lane pack against base product produces 15 expected "missing addition" fails that are NOT product reds. Swap in `git show <base>:<path>` for the base leg, run, then restore the overlay — and verify the restored file is byte-identical to the lane copy.

## 6. Net-new-reds discipline caught two wrong expectations
- The 2 new `test_t3b_*` write-hardening tests are GREEN at base — they pin writer primitives that already existed (`_journal_executor_exit` call sites). RED evidence for the lane lives in §20 + the classifier family.
- The classifier file has 25 `def test_` functions → 26 nodes (one parametrized ×2). Static "27 functions" inventories over-count by one.
**Rule:** always reconcile collected nodes to the function/parametrize structure before quoting a count.

## 7. Pre-existing reds discovered are not automatically quarantined
census SC3, watchdog D13a, supervision_stop_handback ×33, tool-interlock `INSTALL_DIR` — all byte-identical base↔lane, none present in QUARANTINE.md. They currently red their packs. Under ensure.md, pre-existing failures must be quarantined (or registry-pinned) rather than left to permanently red a gate. Recommend a small follow-up quarantine entry per pack, with the base-vs-lane byte-identity evidence above as the attribution.

## 8. Harness-artifact adjudication before filing a defect
A full-flow leg reported `candidate-refused: … Extra data` on the clear path. Adjudication: the product writer compacts JSON to a single line (`_compact_json`), the clear path uses the untouched `update` verb, and feeding the same fixture to base and lane produced byte-identical malformed candidates (`Extra data (char 832)`) from a synthetic nested `"pending_op"` key in the hand-built fixture. Classified HARNESS ARTIFACT.
**Rule:** before filing an extraction/splice defect, prove the fixture is writer-produced (or reproduce identically at base).
