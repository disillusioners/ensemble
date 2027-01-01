# RESULTS — sonic re-verify leg: stage-tree-compact-tag-version-parse (v0.33.14 vehicle / T' = 2da0aa4236)

Re-dispatched SONIC RE-VERIFY — TEST LEG (fresh instance). Tree under test: scratch worktree
`/home/nea/ensemble-src-wt-sonic-verify-v03315` @ `2da0aa4236af118396379846b4f69c28f7ffcac9`
(= origin/latest; confirmed `git ls-remote origin refs/heads/latest` = 2da0aa4236). Range:
2dab552978736998df750e05215ee8ab92869143..2da0aa4236af118396379846b4f69c28f7ffcac9.
Merged content merge M = 94ca7c2ebc779d0f5f2e8c0490cfa3741586dee0; v0.33.14 bump B = 45109e61a;
v0.33.15 comparator-fix merge = 109ccb934; v0.33.15 vehicle tag = 9d6613f8 (staged, NOT promoted).
Staged release under test: /home/nea/agents-ensemble/releases/v0.33.15 (source_commit 9d6613f8,
staged_at 2027-01-01T19:41:37Z); releases/current = v0.33.7.

All runs: `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0`, timeout-wrapped,
per-variable env scrub (no `env -u POSTGRES_*` glob). Scratch worktree created and CLOSED
(plain `git worktree remove`, no --force) — net-zero disk footprint.

VERDICT: TEST: PASS.

## Check 1 — the targeted suite, independently, on T'

- `tests/unit/test_worktree_retire.py` + `tests/unit/test_retire_stage_trees.py`:
  - 85 collected + 119 collected = 204; **203 passed, 1 skipped** (pytest 277.01s; wall 286s; exit 0).
  - CONFIRMS the developer's claim (203 passed / 1 skipped / 278.56s / exit 0) — counts identical,
    duration within 1.5s.
  - The 1 skip = the pre-existing opt-in read-only canary `tests/unit/test_worktree_retire.py:2392`
    (`WORKTREE_RETIRE_REAL_CANARY=1`); unrelated to the change.
- `tests/test_pipeline_scripts_floor_stamp.sh`: **PASS=48 FAIL=0, exit 0, 4s**
  (floor=stamp=109ccb934cdbd0a806ae529fa5e5c38129d84ae9 = T' pair, equal).
- `tests/test_api.py::test_health_check` (the version assertion at :231): **1 passed, exit 0, 5.46s**
  (asserts `data["version"] == "0.33.15"`).

## Check 2 — SENSITIVITY (the leg proves it can go RED)

Positive control (unmutated T') for the compact-tag family (11 nodes): **11 passed, exit 0**.

Mutant A — BOTH instruments reverted (normalize_version_core -> dot-split, compact "032143" -> (32143,)):
  - focused 11 nodes: **7 failed, 4 passed, exit 1** (7 RED: compact parse, unexpandable width,
    keep-role, equivalents, plus 3 shell-side); failure line `assert (32143,) == (0, 32, 143)`.
  - FULL two-file suite: **7 failed, 196 passed, 1 skipped, exit 1** (same 7 node ids; no new reds).

Mutant B — ONLY the .py reverted:
  - **5 failed, 6 passed, exit 1**; the cross-instrument agreement test
    `test_shell_and_python_instruments_normalize_identically` is RED (fork from the python side).

Mutant C — ONLY the .sh reverted:
  - **4 failed, 7 passed, exit 1**; the agreement test is RED (fork from the shell side).

Restore: pristine sha256 verified (5a99ba5b… / f26e3550…), `git diff --stat` EMPTY, `git status --porcelain`
empty, then the focused 11 nodes re-run: **11 passed, exit 0** (green again). Full two-file suite
re-run after restore: **203 passed, 1 skipped, exit 0** (270.11s). The scratch tree was clean at close.

## Check 3 — the release gates, re-verified on T'

a. Version sites:
   - at the VEHICLE commit 45109e61a: all four = 0.33.14 (daemon/__init__.py:3, pyproject.toml:3,
     uv.lock:482, tests/test_api.py:231) — AGREE.
   - in the TRUNK (T'): all four = 0.33.15 — AGREE.
b. Floor pair:
   - at the v0.33.14 vehicle's floor commit 0e68045e3: scripts/upgrade/lib.sh:108
     PIPELINE_SCRIPTS_REV=94ca7c2eb… AND upgrade_tools.py:5588 PIPELINE_SCRIPTS_FLOOR_COMMIT="94ca7c2eb…"
     (== M); M is an ancestor of T' (verified).
   - in the TRUNK: both = 109ccb934cdbd0a806ae529fa5e5c38129d84ae9 (lib.sh:108 and upgrade_tools.py:5600) — EQUAL.
c. Migration delta = 0 files at all three fixed anchors (v0.33.13^{}..M, ..2dab55297, ..v0.33.15^{}) —
   verified by `git diff --name-only … daemon/migrations/versions/` (0 each).
d. Executor-family coverage: `executor_family_verify_stamp_coverage` EMPTY / exit 0 at M (94ca7c2e),
   at T', and at v0.33.15^{} (9d6613f8).
e. Artifact: committed blob .agents/tester/RESULTS/sonic-stage-tree-compact-tag-version-parse-results.md
   sha256 = 80b498eef4be70e6b1b02c8790d3778dcef945a864873aeb5de7c7f817de9c48, byte-identical to the
   installed-tree original /home/nea/agents-ensemble/.agents/tester/RESULTS/… (cmp exit 0) — UNCHANGED
   by the re-dispatch.
f. Lane code UNCHANGED: `git diff --stat 2dab55297..2da0aa4236 -- scripts/maintenance/worktree_retire.py
   scripts/maintenance/retire_stage_trees.sh tests/unit/test_retire_stage_trees.py
   tests/unit/test_worktree_retire.py` = EMPTY.
   Release tip by recipe: `git log --reverse --oneline -S'0.33.14' -- daemon/__init__.py | head -1`
   => 45109e61a (carrier); merge parent = 94ca7c2eb (= M).

## Check 4 — the staged payload carries the fix

- /home/nea/agents-ensemble/releases/v0.33.15/scripts/maintenance/worktree_retire.py defines the FIXED
  normalize_version_core: a compact core expands ONLY at exactly six digits -> (0,32,143); other widths -> None.
- /home/nea/agents-ensemble/releases/v0.33.15/scripts/maintenance/retire_stage_trees.sh carries the SAME rule
  in its embedded python (both byte-identical to the tree at M and at T', sha256 5a99ba5b… / f26e3550…).
- manifest: version=v0.33.15, source_commit=9d6613f8fe81011e76a5635152cd93cb6f08f80b,
  staged_at=2027-01-01T19:41:37Z, binary_version=0.33.15, rollback_safe=True,
  contains_contract_phase=True, pipeline_scripts_rev=pipeline_scripts_floor_commit=109ccb934…,
  scripts_pin_commit=9d6613f8.
- releases/current -> v0.33.7 (v0.33.15 is STAGED, NOT promoted).
- The five compact-tag stage trees are still registered and untouched (clean, 0 dirty lines):
  v0.32.143 @ f65b23954, v0.32.144 @ 0422378dc, v0.32.145 @ f3a8cb931,
  v0.32.146-dwr @ dac9308ba, v0.32.147-dwr @ f9552a29c.
- The LIVE installed executor (current -> v0.33.7) still carries the OLD dot-split parse (no
  normalize_version_core), confirming the trees stay pinned until a release carrying this fix is promoted
  AND installed.

## Check 5 — the disk (MEASUREMENT only)

- Data dir /home/nea/agents-ensemble, daemon formula (os.statvfs):
  f_blocks=60282730 f_bfree=5562942 f_bavail=5558846 f_frsize=4096;
  size=246918062080 used=224132251648 avail=22769033216 ratio=0.907719 (OVER 0.90).
- `df -h /`: 230G size, 209G used, 22G avail, Use% 91% (the rounding trap: df rounds up; the daemon
  formula is the metric).
- Worktree registrations: before creating scratch tree = 70; after closing it = 69
  (net -1, reflecting concurrent activity by other lanes; my own scratch tree was added and closed
  with zero net). Scratch tree fully removed (no such directory).
- The scratch tree's size was ~486M; the directory is gone (ls exit 2).

## Pre-existing reds attributed (NOT counted against the change)

- 3 nodes in tests/unit/tools/test_upgrade_tools.py are RED at T' but are PRE-EXISTING, not range-caused:
  1. TestArmPreflightStopScriptSibling::test_passes_present_executable_sibling_arms — RED only because
     the repo-root conftest.py pins pytest's basetemp INSIDE the git worktree, so the fixture's "non-git
     scripts dir" premise is violated (causal isolation: same commit/code, scratch root moved OUTSIDE the
     tree => the node goes GREEN). Location red, not commit red.
  2. TestScriptsPinSelfAdvance::test_ac_d4_3_non_git_pin_is_never_eligible — same cause.
  3. TestArmPreflightDbPreflight::test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks —
     base-attributed scope pin (promote.sh diff over the fixed base 2a734280b is BYTE-IDENTICAL at the
     range base 2dab55297 and at T'); the range only touches _version_sort_key and the floor constant.
- The 9 new comparator tests (TestVersionSortKeyVPrefix) all pass (9/9), and the comparator suite totals
  278 passed / 1 failed (the one failure is the pre-existing scope pin above).

## NOT-VERIFIED (volunteered)

- No end-to-end retire/close pass over the five real trees (fence forbids); classification change proven
  at function level only.
- No registered PACKS.md gate row for this surface (only the RESULTS artifact) — a house-rule gap worth
  a follow-up (gate-verifiable = registered).
- The live installed executor still carries the old parse (v0.33.7); the fix reaches live only after a
  release carrying it is promoted AND installed.
- The cross-instrument agreement test pins parse_version OUTPUTS only, not the None-contract of the
  comparison helpers nor widths 1/3/8+ (residual documented in the handoff).

## Fence compliance

No commits, no pushes, no tag, no stage, no promote, no arming, no nonce, no .env/DB/KV/release-dir write.
The protected worktree /home/nea/ensemble-src-wt-cut-v03314 was NOT touched. The scratch tree was created and
closed with plain `git worktree remove` (no --force); no other worktree was closed or removed. The venv
symlink was unlinked (not the target), and the target venv at /home/nea/ensemble-src/.venv is intact.
RESULT: PASS.
