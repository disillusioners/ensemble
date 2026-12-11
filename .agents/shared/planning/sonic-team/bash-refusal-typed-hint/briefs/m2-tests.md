SONIC-MODULE-BRIEF — bashref-tests

TASK: Add the regression legs that PIN the typed refusal envelope and the per-cause hints (the tests module 1's fix is written against), register the new file in the `ephemeral_commit_guard_test` pack, and re-pin that pack's PACKS.md row honestly. The legs assert the POSITIVE — never the absence of an error.

FILES (edit ONLY these three):
tests/unit/tools/test_git_refusal_envelope.py            (NEW)
tests/packs/ephemeral_commit_guard_test.sh               (add the new file to the GATES list + the header's GATE FILES comment)
.agents/tester/PACKS.md                                 (re-pin the `ephemeral_commit_guard_test` row)

DO NOT TOUCH: daemon/** (module bashref-envelope owns daemon/services/ephemeral_leak_gate.py), scripts/maintenance/**, daemon/services/job_queue*, daemon/repositories/task/repository.py, any other PACKS.md row.

WORKTREE: /home/nea/ensemble-src-wt-bashref-tests (absolute path), branch sonic/bashref-tests, base fc1a077fcfca937db9f96cf3cba80337c3953254
MERGE ORDER: slot 2 of 3 — merge after bashref-envelope, before bashref-survey.

=== THE CONTRACT YOU TEST AGAINST (frozen) ===
Read it first: /home/nea/ensemble-src-wt-bash-refusal-hint/.agents/shared/planning/sonic-team/bash-refusal-typed-hint/briefs/m1-envelope.md — the "THE CONTRACT" section is binding (the envelope shape, the code table, the hint literals, the two-line return).

YOU DO NOT HAVE MODULE 1's CODE. Your new legs are EXPECTED TO BE RED in your own worktree (they go GREEN once module 1 is merged into the tree). Report the pre-existing legs' result and your new legs' result SEPARATELY and honestly — never fold a red into a "green" claim. A net-new red among the PRE-EXISTING legs is a FAILURE of this module.

=== THE LEGS ===
L1 TYPED ENVELOPE + HINT (the root-unverified cause): call `daemon.services.ephemeral_leak_gate.check(...)` with a non-repo cwd (a mktemp dir) and a non-inert git command (e.g. `git add -A`) -> the returned string's SECOND line parses as JSON with ok == false, code == "git_root_unverified", surface == "bash.exec", and non-empty reason, detail and hint. The hint must EQUAL the pinned literal (build the expected string from the cwd you used) — assert EQUALITY against the literal, not a substring of the old text — and it must name `workdir`. The hint must contain NEITHER "mv" NOR "rm" (assert on the exact literal; do not assert on a substring of the old clause).
L2 THE SAME COMMAND WITH a workdir pointing at a REAL repository -> `check()` returns None (no refusal).
L3 THE RELOCATED-PATH CLASS keeps its own advice: in an ADOPTING checkout (your worktree is adopting — it carries the .agents/ anchor and the /.ephemeral/ ignore line), a commit carrying a .ephemeral pathspec -> the refusal's code is "git_ephemeral_path" AND the refusal still carries the relocation advice (the fix line and the "relocate with mv, do NOT rm/discard." clause).
L4 THE RAM-GUARD ENVELOPE IS BYTE-UNCHANGED: import `daemon.services.ram_guard.errors.build_refusal_envelope` and pin its output for a FIXED input against a pinned literal (a byte-for-byte regression pin). Do NOT change anything under daemon/services/ram_guard/.
L5 NON-GIT COMMANDS AND INERT VERBS UNAFFECTED: `check("ls -la")` -> None; `check("git status --porcelain")` -> None (the inert read-only verbs stay allowed — daemon/tools/_git_commit_guard.py:134-140 `INERT_SUBCOMMANDS`).
L6 THE UNEXPANDED-VARIABLE CASE: a git command whose path operand holds an unexpanded shell variable (e.g. `git -C $REPO commit -m x`, literally) -> code == "git_path_unexpanded", the hint names the EXPANSION remedy, and the refusal carries NO destructive tail.
L7 REGRESSION PIN ON THE EXISTING DEFAULT-WORKDIR RESOLUTION (do NOT "fix" it away — it already exists): daemon/tools/instance.py:3557 `get_current_workdir()` -> `_get_project_workdir` (:1538) -> instance.project_id -> project.main_directory; the wrapper `_make_workdir_aware` (:2422) fills `workdir` ONLY when it is null/empty (`_is_null_workdir`, :1559); the wiring at :6860. Pin BOTH: (i) a PROJECT-SCOPED instance with no workdir resolves to the project's main_directory, and (ii) an EXPLICIT workdir is NOT overridden by the wrapper.

=== THE PACK ===
- tests/packs/ephemeral_commit_guard_test.sh: the GATES list is ONE line (a space-separated string) plus the header comment block listing the gate files — add `tests/unit/tools/test_git_refusal_envelope.py` to BOTH, keeping the existing style and order.
- RUN IT (a worktree has no .venv of its own, so PYTHON_BIN is REQUIRED):
  `cd /home/nea/ensemble-src-wt-bashref-tests && timeout 300 env PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python bash tests/packs/ephemeral_commit_guard_test.sh`
  The pack prints its own node census and ends with `RESULT: PASS` / `RESULT: FAIL` / `RESULT: TIMEOUT`; its inner pytest budget is 240 s.
- RE-PIN THE ROW honestly in .agents/tester/PACKS.md (the `ephemeral_commit_guard_test` row): the new file count, the new node count, the sha the runs were MADE against (never the row's own commit — the house rule: the row names the LAST-PASS code tip; the commit that re-stamps the row is the next one), the pytest time and the pack wall time, and the GREEN numbers. If a pack assertion must change, change it HONESTLY and say so in your report — DO NOT weaken an assertion.

=== FENCES (binding) ===
- A refusal message that embeds a backticked command in DOUBLE quotes can EXECUTE it at refusal time — the pinned hint literals are data.
- The tool shell is /bin/sh (dash): POSIX-only; no process substitution `<(...)`.
- `grep -c` exits 1 on a zero count — count the MATCHES.
- The guard refuses some of your own bash commands: a `git -C <dir>` whose directory is not a repository refuses the whole command — keep your verification commands' effective cwd a real repository.
- HERMETIC: your unit tests use tmp fixtures (mktemp); never touch a live install path, never resolve HOME-derived install dirs.
- Commit in your worktree ONLY, pathspec-limited: `git add -- <your three files>` then `git commit -m "..." -- <your three files>`. NEVER `git add -A`, NEVER `git stash`, NEVER push, NEVER touch another worktree.

REPORT: reply to sonic-developer with the FROZEN [sonic-module-report-v2] shape — exactly: STATUS; FILES CHANGED (path + what changed); WHAT CHANGED; TESTS RUN (the pack's node census, the pass/fail counts SPLIT into pre-existing legs vs your new legs, the pack's RESULT line, the rc); WHAT IS UNTESTED; KNOWN RISKS; the exact PACKS.md row text you wrote.
