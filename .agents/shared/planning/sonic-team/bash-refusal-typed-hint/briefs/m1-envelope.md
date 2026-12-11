SONIC-MODULE-BRIEF — bashref-envelope

TASK: Make the ephemeral commit-intent gate's refusal carry a TYPED envelope (ok/code/surface/reason/detail/hint) plus a per-cause HINT that names the ACTUAL remedy, and CONTAIN the destructive "relocate with mv, do NOT rm/discard." clause so it rides ONLY on the genuinely relocated-path class. This is a refusal-MESSAGE fix: WHICH commands are allowed does NOT change.

FILES (edit ONLY this file):
daemon/services/ephemeral_leak_gate.py

DO NOT TOUCH (other lanes own them): daemon/tools/bash.py, daemon/tools/proc_tools.py, daemon/tools/service_tools.py, daemon/services/ram_guard/**, daemon/tools/_git_commit_guard.py (READ ONLY — import from it, never edit it), tests/** (module bashref-tests owns the tests), scripts/maintenance/**, daemon/services/job_queue*, daemon/repositories/task/repository.py.

WORKTREE: /home/nea/ensemble-src-wt-bashref-envelope (absolute path), branch sonic/bashref-envelope, base fc1a077fcfca937db9f96cf3cba80337c3953254
MERGE ORDER: slot 1 of 3 — merge after none, before bashref-tests, before bashref-survey.

=== THE DEFECT (measured on the base SHA fc1a077fc) ===
- daemon/services/ephemeral_leak_gate.py:918 `refusal_text(...)` builds the refusal; :952 appends the UNCONDITIONAL tail `parts.append("relocate with mv, do NOT rm/discard.")` — it rides on EVERY refusal, including benign causes.
- :1094/:1098 — the root-unverified branch (`if ctx.root_unverified and not _adopting_root and not _repo_creating:`) refuses with "cannot verify index — the repository root could not be determined (the root probe failed)" AND the SAME destructive tail, for a TRIVIAL cause: the effective cwd is not a git repository (or the git path holds an unexpanded shell variable, so the root probe failed).
- The other benign-cause branches: :1079 (GIT_DIR redirect), :1117 (manifest unresolvable), :1172 (env redirect), :1494 (work-tree redirected), :1558 (generic delta error).

=== THE CONTRACT (implement EXACTLY — module bashref-tests writes its tests against it) ===

1. `refusal_text()` gains these keyword-only parameters:
   - `code: str = ""` — the machine-matchable code (every call site MUST pass one).
   - `detail: str | None = None`
   - `hint: str | None = None`
   - `relocate_tail: bool = False` — when True the legacy clause "relocate with mv, do NOT rm/discard." is appended (as today); when False it is NOT.
2. `_refuse()` (at :956) gains the same four keyword-only params and forwards them to `refusal_text()`.
3. THE RETURN VALUE of `refusal_text()` becomes TWO lines separated by a single "\n":
   - LINE 1 — the legacy human text, built exactly as today (same parts, same order, the same " — " join, the same "REFUSED: " prefix) EXCEPT that the tail clause is appended ONLY when `relocate_tail=True`.
   - LINE 2 — a JSON object, keys in THIS EXACT ORDER:
     {"ok": false, "code": "<code>", "surface": "bash.exec", "reason": "<reason>", "detail": "<detail>", "hint": "<hint>", "message": "<LINE 1 verbatim>"}
     - "ok" is always false; "surface" is always "bash.exec".
     - "reason" = the legacy reason string (the text after "REFUSED: " up to the first " — ").
     - "detail" = a compact specifics string, NEVER empty: "path: <p> — class: <c>" for path-bearing refusals; "cwd: <cwd>" (plus " — workdir: <w>" when a workdir was supplied) for the cwd-bearing ones.
     - "hint" = the remedy string (see the table).
     - "message" = LINE 1 verbatim.
     Serialize with `json.dumps(payload, ensure_ascii=False)` (add `import json` at module level if absent).
4. THE CODE TABLE (every branch — the code is how a lane or an operator matches mechanically). Use EXACTLY these codes:
   - root probe failed / effective cwd is not a git repository -> `git_root_unverified`
   - the git path holds an UNEXPANDED shell variable -> `git_path_unexpanded`
   - the ephemeral manifest could not be resolved -> `git_manifest_unresolvable`
   - the work tree is redirected -> `git_work_tree_redirected`
   - the repository is redirected (GIT_DIR / GIT_WORK_TREE / GIT_INDEX_FILE / GIT_OBJECT_DIRECTORY; env overlay, in-string assignment, or env -S) -> `git_repository_redirected`
   - the generic delta/index leg failed -> `git_index_unverifiable`
   - the genuinely relocated-path class (the .ephemeral pathspec / force-add / delta-path / mirror / fix branches) -> `git_ephemeral_path`
5. THE HINTS (verbatim — a lane greps for these). For every BENIGN cause the hint MUST NOT contain the substrings "mv" or "rm" (beware ordinary English words that contain them: "perform", "confirm", "remove", "destructive", "firm" all contain "rm") — use the strings below verbatim:
   - `git_root_unverified`, NO workdir supplied:
     "no `workdir` was supplied and the effective cwd (`<cwd>`) is not a git repository — pass `workdir=<repo path>`"
   - `git_root_unverified`, a workdir WAS supplied:
     "the supplied `workdir` (`<cwd>`) is not a git repository — pass `workdir=<repo path>`"
     (`<cwd>` = the effective cwd that failed the probe — the daemon cwd, the supplied workdir, or the `-C` directory.)
   - `git_path_unexpanded`:
     "the git path holds an unexpanded shell variable — the guard reads the raw command string and does not expand it; use a literal path (or pass `workdir=<repo path>`)"
   - `git_manifest_unresolvable`:
     "the ephemeral manifest could not be resolved in this checkout — run the command in a checkout whose root .gitignore carries the /.ephemeral/ line"
   - `git_work_tree_redirected`:
     "the work tree is redirected to a different directory than the repository — run the command without the redirect"
   - `git_repository_redirected`:
     "the repository is redirected (GIT_DIR / GIT_WORK_TREE / GIT_INDEX_FILE / GIT_OBJECT_DIRECTORY) — run the command WITHOUT the redirect"
   - `git_index_unverifiable`:
     "the index could not be verified for this command — re-run it in the project checkout (pass `workdir=<repo path>`)"
   - `git_ephemeral_path`: the RELOCATION advice — keep the existing fix line ("mkdir -p <dir> && mv <path> <mirror>" / the index-entry form) AND the tail clause "relocate with mv, do NOT rm/discard." This is the ONE class where the destructive advice belongs.
6. DETECTING THE UNEXPANDED-VARIABLE CAUSE: the guard parses the RAW command string (no shell expansion), so an operand like `$REPO`, ``, or `git -C $REPO` makes the root probe fail. In the root-unverified branch, BEFORE choosing `git_root_unverified`, inspect the intent's git calls for an operand holding an unexpanded shell variable — a "$" inside `call.paths`, `call.cwd` (the `-C` directory), `call.git_dir`, `call.work_tree`, `call.index_file` or `call.operand` (GitCall is the frozen dataclass at daemon/tools/_git_commit_guard.py:171-189 — READ it, do not edit it). If such an operand exists -> code `git_path_unexpanded`, its hint, and a detail naming the operand (e.g. "operand: $REPO — cwd: <cwd>"). Otherwise -> `git_root_unverified`.
7. WHICH COMMANDS ARE ALLOWED MUST NOT CHANGE. Only the refusal TEXT/STRUCTURE changes. Do not add, remove or reorder any check; do not change `_checkout_is_adopting`, `_effective_repo`, the manifest resolution, the delta legs, the remediation verbs, the repo-creating exemption, the GIT_DIR refusal's ordering, or the `_OFF_REFUSAL_JOURNAL` behaviour.
8. The refusal is returned verbatim by three seams — you touch NONE of them (they pick the change up for free): daemon/tools/bash.py:1524 `_elg.check(command, cwd=workdir, env=env, input=input, workdir=workdir)` (returned as the tool output at :1539-1540); daemon/tools/proc_tools.py:2856 `_elg.check(command, workdir=workdir)`; daemon/tools/service_tools.py:262 `_elg.check(command, cwd=cwd, workdir=cwd)` -> {"status": "refused", "message": <refusal>}.
9. The legacy "REFUSED" prefix MUST survive: existing tests assert `r.startswith("REFUSED")` (tests/unit/tools/test_git_commit_guard.py:114, :150, :682, :743, :889). LINE 1 keeps that prefix.
10. THE DESTRUCTIVE TAIL MUST BE GONE FROM EVERY BENIGN CAUSE. No test pins that tail string today (it appears only in the source docstring at :932-934 and the append at :952), so removing it from the benign branches creates NO red.
11. Keep the DOCSTRING truthful: :928-938 currently claims the tail is carried verbatim — rewrite it to describe the two-line envelope and the conditional tail.

=== MEASURED FACTS (do not re-derive; measured on the base SHA) ===
- The refusal is produced at daemon/services/ephemeral_leak_gate.py:918 (`refusal_text`); the tail at :952; the root-unverified branch at :1094 (refusal at :1098); `_refuse` at :956; `_effective_repo` at :483 (the `root_unverified` assignment at :539); `_fix_for` at :894; the manifest branch at :1117; the work-tree branch at :1494; the generic-error branch at :1558; the GIT_DIR branch at :1079; the env-redirect branch at :1172.
- `git status --porcelain` is ALLOWED (read-only/inert) on v0.32.49 — the claim that "status is refused" does NOT reproduce. The inert allowlist is daemon/tools/_git_commit_guard.py:134-140 (`INERT_SUBCOMMANDS`).
- `git add -A`, `git commit -m x`, `git stash`, `git merge --no-ff origin/latest` are REFUSED (with the envelope) when the effective cwd is not a repo; `git init` / `git clone` are ALLOWED (the repo-creating exemption); with a real repo as the effective cwd everything is allowed.
- ONE non-inert call poisons the chain: `git status --porcelain && git add -A` is refused as a whole.
- A THIRD benign cause, measured live during this commission: the guard takes the LAST git call's cwd, so a `git -C <dir>` whose directory is not a repository (not yet created, or not a checkout) makes the root probe fail and yields the SAME refusal with the SAME destructive tail. Do NOT invent a new code for it — it stays `git_root_unverified`, and its hint must stay truthful about the effective cwd.

=== VERIFY (mandatory; report each rc) ===
- `python3 -m py_compile daemon/services/ephemeral_leak_gate.py` (rc 0).
- An IN-PROCESS proof (python3 snippet calling `ephemeral_leak_gate.check(...)`):
  (a) a non-repo cwd (a mktemp dir) + `git add -A` -> LINE 2 parses as JSON with code "git_root_unverified" and the hint equal to the form-A string with the cwd substituted;
  (b) the same command with cwd = a real repository -> returns None;
  (c) a literal `git -C $REPO commit -m x` operand -> code "git_path_unexpanded";
  (d) a .ephemeral pathspec commit in an ADOPTING checkout -> code "git_ephemeral_path" AND the tail clause present.
  NOTE: an ADOPTING checkout carries the .agents/ anchor AND the /.ephemeral/ ignore line — your worktree IS adopting (it is cut from v0.32.49), so leg (d) works there; legs (a)-(c) need a mktemp dir that is NOT a repo.
- Commit in your worktree ONLY, pathspec-limited: `git add -- daemon/services/ephemeral_leak_gate.py` then `git commit -m "..." -- daemon/services/ephemeral_leak_gate.py`. NEVER `git add -A`, NEVER `git stash`, NEVER push, NEVER touch another worktree.

=== KNOWN-TRAPS (from the stored experience) ===
- The tool shell is /bin/sh (dash): POSIX-only scripts; no process substitution `<(...)`.
- `grep -c` exits 1 on a zero count — count the MATCHES, not the exit status.
- A refusal message that embeds a backticked command in DOUBLE quotes can EXECUTE it at refusal time — the hint strings are data, never code.
- The guard refuses some of your own bash commands: a `git -C <dir>` whose directory is not a repository refuses the whole command. Keep your verification commands free of that shape (use a real repository as the effective cwd).

REPORT: reply to sonic-developer with the FROZEN [sonic-module-report-v2] shape — exactly: STATUS; FILES CHANGED (path + the file:line of every edit); WHAT CHANGED (the exact new envelope shape with a real captured example, and the implemented code+hint table for every branch); TESTS/VERIFICATION (each leg, its rc, and its captured output); WHAT IS UNTESTED; KNOWN RISKS; the file:line where the refusal is produced AFTER your edit.
