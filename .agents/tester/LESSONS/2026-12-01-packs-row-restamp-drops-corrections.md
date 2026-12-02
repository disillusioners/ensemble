# PACKS row re-stamp dropped a prior correction (2026-12-01, lane feature/disk-cleanup-skills)

**What happened.** Commit C (`91e624bc4`) corrected the fence PACKS row's census citation: the node that goes RED when the `gitdir:` fallback is removed is `test_m3_gitdir_fallback_resolves_when_git_C_fails`, not `test_m3_census_linked_worktree_repo_derived` (whose fixture is served by `git -C rev-parse` first). Commit E (`c3eb9c004`) re-stamped the same row to commit D — and in doing so re-introduced the pre-C wording. The tip row once again asserts a RED that the mutation disproves (the node stays GREEN).

**Root cause.** The re-stamp was authored against the row as it existed at B (or an older base), not against the latest revision of the row. SHA-cited commits are immutable, so the correction lived only in the row's text at C; re-writing the row from an older copy silently discarded it.

**Rule going forward.** Before re-stamping any `.agents/tester/PACKS.md` row, `git diff <last-rev-that-touched-the-row> HEAD -- .agents/tester/PACKS.md` and carry every correction forward; a re-stamp must be a diff against the *latest* revision, never a rewrite from the commit being cited. Verify each "X — RED when Y is removed" clause against the mutation record before publishing.

**Detection recipe that caught it (reusable).** `git archive <tip>` → scratch tree; remove the cited block from the fence (parse-check, non-empty diff); run the census nodes from the scratch tree (the test resolves the fence via `Path(__file__)…parents[2]`, so the scratch copy is exercised directly); compare the RED set with the row's claims.
