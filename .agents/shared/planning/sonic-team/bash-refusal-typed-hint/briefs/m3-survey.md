SONIC-MODULE-BRIEF — bashref-survey

TASK: Enumerate EVERY refusal branch on the bash tool surface that emits a DESTRUCTIVE-SOUNDING hint for a BENIGN cause. The commission says this survey is worth more than the fix — it is a first-class deliverable, not a side note. Deliver it as a written artifact.

FILES (create ONLY this file — you edit NO other file):
.agents/shared/planning/sonic-team/bash-refusal-typed-hint/SURVEY.md  (NEW)

READ-ONLY everywhere else: daemon/**, tests/** — you may READ them all. Do NOT edit any daemon/ or tests/ file. No daemon restart, no promote, no git write outside your worktree.

WORKTREE: /home/nea/ensemble-src-wt-bashref-survey (absolute path), branch sonic/bashref-survey, base fc1a077fcfca937db9f96cf3cba80337c3953254
MERGE ORDER: slot 3 of 3 — merge after bashref-envelope, after bashref-tests.

=== THE SURFACE (sweep it ALL) ===
daemon/tools/bash.py, daemon/services/ephemeral_leak_gate.py, daemon/tools/proc_tools.py, daemon/tools/service_tools.py, daemon/services/doc_commit_service.py, daemon/services/ephemeral_bash/* — plus any OTHER module that can emit a refusal that reaches an agent through the bash/proc/service surfaces (find them yourself; do not assume this list is complete).

=== WHAT COUNTS AS A HIT ===
A refusal branch (a) that emits destructive-sounding advice ("relocate with mv", "rm", "discard", "git reset --hard", "git rm --cached", "delete", "wipe", "force", "stash drop", …) AND (b) whose CAUSE is benign — i.e. the cause does not itself require a destructive remedy. A destructive advice attached to a cause it does not describe IS the defect class.

=== ALREADY CONFIRMED (re-derive and cite them — do not take them on faith) ===
- daemon/services/ephemeral_leak_gate.py:952 — the UNCONDITIONAL tail `parts.append("relocate with mv, do NOT rm/discard.")` rides on EVERY refusal. Benign-cause branches that carry it: :1098 (root-unverified — the effective cwd is not a repo), :1117 (manifest unresolvable), :1079 (GIT_DIR redirect) and :1172 (env redirect), :1494 (work-tree redirected), :1558 (generic delta error).
- The genuinely relocated-path class: `_fix_for` at :894, its fix lines at :906, :912-915 — the CORRECT home for "mv".
- :1162 — the mass-deletion fix line "restore the index (git reset --hard HEAD) before committing": a GENUINE cause (the commit would delete the entire .agents tree). Judge and label it explicitly (destructive-on-benign / correct-for-its-cause).
- :1436 — the stash-arm fix "git rm --cached -- <path> && git stash": a genuine cause. Label it.
- The reconciler's POST-call note — daemon/tools/bash.py:2121-2127 and daemon/services/ephemeral_bash/ — it tells the agent to RELOCATE; check whether it can attach that advice to a benign cause.

=== METHOD (binding — the sibling queue lane's template) ===
Every candidate reference MUST be checked against EVERY definition in ALL FORMS — functions, classes AND assignment-form aliases (a `def <name>` grep misses the assignment form `x = y`) — across the WHOLE tree, not just one file. Bit BOTH ways in one lane: report a false "this is broken" AND the gap evidence, so an absence is never reported from a narrow pattern. A negative from a pattern that never covered the surface is NOT evidence of absence (the killing service's name may not contain the word you searched for).

=== THE ARTIFACT (SURVEY.md) ===
For EVERY hit: file:line — the branch/cause — the EXACT emitted advice string — the verdict (destructive-on-benign / correct-for-its-cause / informational) — the recommended remedy — and a suggested per-cause CODE name (the vocabulary module 1 uses: git_root_unverified, git_path_unexpanded, git_manifest_unresolvable, git_work_tree_redirected, git_repository_redirected, git_index_unverifiable, git_ephemeral_path — propose NEW names in the same style for causes that have none).
Plus a "CHECKED AND FOUND CLEAN" section: the surfaces and the patterns you swept, so the ABSENCE is evidenced (which file, which pattern, what the result was) — an absence with no evidence is not a finding.
Plus the METHOD note (the all-forms sweep, the surfaces, the patterns) so a reviewer can reproduce it.

=== FENCES (binding) ===
- Do not fix anything you find — name it. A separate commission owns any fix; mixing them makes the finding unreviewable.
- If you find a grant-registration path that can be created and never released (the RAM-guard LEAK SEAM) while you are in daemon/tools/bash.py or daemon/tools/proc_tools.py: DO NOT FIX IT — name it with file:line and say a separate commission owns it. (Note: v0.32.49 documents the ledger-first release at daemon/tools/bash.py:1074-1081 — the `register-returns-None` / `register-raises` shapes claim to be closed there. VERIFY that claim and report what you actually find.)
- The tool shell is /bin/sh (dash): POSIX-only; no process substitution `<(...)`.
- `grep -c` exits 1 on a zero count — count the MATCHES, not the exit status.
- Do not touch scripts/maintenance/**, daemon/services/job_queue*, daemon/repositories/task/repository.py.
- Commit in your worktree ONLY, pathspec-limited: `git add -- .agents/shared/planning/sonic-team/bash-refusal-typed-hint/SURVEY.md` then `git commit -m "..." -- .agents/shared/planning/sonic-team/bash-refusal-typed-hint/SURVEY.md`. NEVER `git add -A`, NEVER `git stash`, NEVER push, NEVER touch another worktree.

REPORT: reply to sonic-developer with the FROZEN [sonic-module-report-v2] shape — exactly: STATUS; FILES CHANGED (the one file); WHAT CHANGED (the survey's finding count, the one-line verdict per hit); TESTS/VERIFICATION (the sweeps you ran and their command lines + counts); WHAT IS UNTESTED; KNOWN RISKS; and the FULL hit table inline in the report (file:line + cause + advice + verdict) so the integration does not have to open the artifact to see the findings.
