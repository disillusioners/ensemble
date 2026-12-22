# Sonic tester results — stage-tree-retention

## Verdict
TEST: PASS

## Packs run
- test/packs/stage_tree_retention_unit_test.sh: RESULT: PASS — leg1 16 passed (7.74s), leg2 89 passed (1.38s), leg3 census NO offending path.
- tests/test_executor_family_payload.sh: 134 passed, 0 failed (with shared venv on PATH; 133/1 failure without venv is an environment candidate-resolution issue, not a code failure — import works under /home/nea/ensemble-src/.venv).
- bash scripts/upgrade/executor_family.sh --working-tree-census <wt>: rc=0, empty output.

## Sensitivity mutants (scratch copies under /home/nea/.ens-scratch/, reverted+deleted)
- m1 dry-run executes removal path: 1 FAILED (test_dry_run_deletes_nothing_and_writes_nothing); 15 passed.
- m2 source age from directory mtime: 10 FAILED incl. test_source_age_comes_from_the_commit_time_not_the_mtime; 6 passed.
Both reverted; scratch copies deleted.

## Positive control
- Unmutated pack: 16/89 passed, census empty (green).
- Fake build-host probe: kept set correct (live kept, staged-newer kept, under-24h kept, older+rollback deleted); dry-run deletes nothing/writes no archive; apply rc=0; archive-first verified by test_archive_first_writes_manifest_and_receipt_before_removal (dirty file archived + MANIFEST.sha256 + RECEIPT.txt + archived=1); prune once per test_worktree_prune_is_called_exactly_once.
- agents/maintenaver/skills-template/lane-disk-sweep.md untouched in range (git diff empty).

## NOT-VERIFIABLE
- --apply against real host (forbidden fence); real-host dry-run not re-run (dev's evidence).
- prune count in manual probe not re-verified (budget); unit test covers it.
