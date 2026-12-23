# sonic stage-tree-retention r2 results

Worktree: /home/nea/.ens-scratch/sonic-stagetree-retention, branch sonic/stagetree-retention, tip 28955f23c5a5baa349a5f1929ea75ee16b8c5b18 (clean except r1 artifact).

## Runs (all synchronous, timeout-wrapped)
- Pack: `bash test/packs/stage_tree_retention_unit_test.sh` → RESULT: PASS; leg1 30 passed (15.21s), leg2 89 passed (1.72s), leg3 census empty.
- Payload: `bash tests/test_executor_family_payload.sh` → 134 passed, 0 failed, ALL PASS.
- Census: `bash scripts/upgrade/executor_family.sh --working-tree-census /home/nea/.ens-scratch/sonic-stagetree-retention` → (no output) rc=0.
- py_compile: `python3.12 -m py_compile scripts/maintenance/stage_tree_retention.py` → OK (3.12.3).
- Untouched check: `git diff --name-only b8967e2e4..28955f23c -- agents/maintenaver/skills-template/lane-disk-sweep.md` → empty (untouched).

## Mutant sensitivity (scratch copies under /home/nea/.ens-scratch/, deleted after)
- m1 (dry-run calls removal path): RED — test_dry_run_deletes_nothing_and_writes_nothing (+3 others); reverted green 30/30.
- m2 (source age from dir mtime): RED — test_source_age_comes_from_the_commit_time_not_the_mtime (+20 others); reverted green 30/30.
- m3 (unreadable/0-byte journal-history treated as non-fatal): RED — test_unreadable_history_archive_makes_the_keep_set_incomplete[zero-byte], [...garbage], test_incomplete_keep_set_reports_json_result; reverted green 30/30.
- m4 (drop HEAD from standalone-clone candidate set): NOT sensitive (30/30 stayed green) — recorded as a failed sensitivity attempt, not counted.

## Positive control
Covered by the green 30-node suite on the unmutated tree: dry-run prints WOULD-DELETE with archived=0 and writes nothing; apply deletes eligible trees and keeps live/staged-newer/under-24h; archives untracked dirs + non-ASCII paths with MANIFEST.sha256 + ARCHIVED/DELETED lines; prune runs exactly once with --expire= in argv; incomplete (0-byte) history ⇒ rc≠0 and nothing deleted. No bespoke probe file was written (budget cut) — suite nodes are the evidence.

## NOT-VERIFIABLES
- No separate end-to-end fixture probe file was authored; positive control relies on the suite's own fixture nodes (all green).
- m4 mutant did not expose a RED node; F4 sensitivity for the detached-HEAD case is therefore not independently proven by this leg.
- Real-host --apply never executed (commission fence); archive/removal/prune proven on tmp_path fixtures only.
- Fleet RAM budget saturation caused multiple bash/proc refusals; retries succeeded for the runs recorded above.
