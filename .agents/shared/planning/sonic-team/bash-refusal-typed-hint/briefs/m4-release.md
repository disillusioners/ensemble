SONIC-MODULE-BRIEF — bashref-release

TASK: Release metadata for v0.32.50 — bump the version in the four version-bearing files, write the CHANGELOG section, and re-stamp the `ephemeral_commit_guard_test` PACKS.md row (it currently carries a 🟡 SPLIT verdict from before the merge; at your tip the pack is fully green).

FILES (edit ONLY these six):
daemon/__init__.py
pyproject.toml
uv.lock
tests/test_api.py
CHANGELOG.md
.agents/tester/PACKS.md            (ONLY the `ephemeral_commit_guard_test` row — no other row may change)

DO NOT TOUCH: daemon/services/ephemeral_leak_gate.py (landed), daemon/tools/bash.py, daemon/tools/proc_tools.py, daemon/tools/service_tools.py, daemon/services/ram_guard/**, daemon/tools/_git_commit_guard.py, tests/packs/**, tests/unit/tools/**, scripts/maintenance/**, daemon/services/job_queue*, daemon/repositories/task/repository.py.

WORKTREE: /home/nea/ensemble-src-wt-bashref-release (absolute path), branch sonic/bashref-release, base 4d159d1b3eaa5b0d4c0a3a5b1a3f1e0e6d4b8c22 (the MERGED tip — your worktree is ALREADY cut from it; verify with `git rev-parse HEAD` and report the sha you actually find)
MERGE ORDER: slot 4 of 4 — merge after bashref-envelope, after bashref-tests, after bashref-survey. This module is the LAST thing before the release.

=== 1. THE VERSION BUMP (0.32.49 -> 0.32.50) ===
The house shape is the "! New version X" commit — five files, one line each:
- daemon/__init__.py      : `__version__ = "0.32.50"`
- pyproject.toml          : `version = "0.32.50"`
- uv.lock                : the `name = "ensemble"` entry's `version = "0.32.50"`
- tests/test_api.py      : the version assertion (around line 227) `assert data["version"] == "0.32.50"`
- CHANGELOG.md           : the new section (below)
Read each site before editing; do not reformat neighbouring lines.

WHY IT IS MANDATORY (not cosmetic): scripts/upgrade/stage.sh:447-454 derives the manifest's binary_version from the TAG and compares it against the daemon's self-reported `__version__` — "the release flow RELIES on the tag matching daemon/__init__.py __version__; if they drift, the gate fails closed at promote (version-verify mismatch)". The staged binary carries the daemon source, so the bump MUST be in the tagged tree.

=== 2. THE CHANGELOG SECTION ===
Add a new section at the TOP of the changelog (immediately under the "Keep a Changelog" header block, above the existing `## [v0.32.49] — 2026-12-10` section), shaped exactly like the existing ones:
```
## [v0.32.50] — 2026-12-11

### Fixed — <one-line claim>
```
then 4-8 bullets in the house voice (dense, factual, honest; no marketing adjectives). Cover, in this order:
- WHAT changed: the ephemeral commit-intent guard's refusal now returns TWO lines — LINE 1 the legacy "REFUSED: ..." human text, LINE 2 a typed JSON envelope `{ok, code, surface, reason, detail, hint, message}` (surface "bash.exec"); the code is machine-matchable (13 codes: git_root_unverified, git_path_unexpanded, git_manifest_unresolvable, git_work_tree_redirected, git_repository_redirected, git_index_unverifiable, git_mass_deletion, git_operand_unreadable, git_patch_uninspectable, git_commit_paired_index_mutation, git_pull_refused, git_plumbing_refused, git_ephemeral_path).
- THE DEFECT that was closed: daemon/services/ephemeral_leak_gate.py `refusal_text()` appended "relocate with mv, do NOT rm/discard." UNCONDITIONALLY to every refusal, so 14 BENIGN-cause branches (root probe failed, manifest unresolvable, GIT_DIR/env redirect, work-tree redirected, unreadable pathspec/patch/mbox operand, `git am`/`git apply` stdin patch, commit paired with an index-mutating verb, `git pull`, plumbing verbs, the generic delta error, and the manifest-unreadable legs) told the agent to RELOCATE a file for a cause that has nothing to do with relocation — a destructive instruction attached to a trivial cause. The clause is now attached ONLY to the genuinely relocated-path class (the 8 `git_ephemeral_path` sites, whose own `_fix_for` advice it is).
- THE PER-CAUSE HINT: each benign refusal now names ITS OWN remedy (e.g. the root-probe failure names `workdir=<repo path>` and states the effective cwd; an unexpanded `$VAR` in a git path names the expansion remedy; `git pull` names fetch+merge; plumbing verbs name the porcelain path) — and no benign hint contains "mv" or "rm".
- THE SURVEY (a first-class deliverable, not a footnote): every refusal branch on the bash/proc/service surfaces was re-derived — 23 branches in the gate, 14 destructive-on-benign (now 0), 9 correct-for-its-cause (the relocation advice stays where it belongs: the ephemeral-class path, stash and mass-deletion arms), and the reconciler's post-call notes were checked and found correct. The artifact: .agents/shared/planning/sonic-team/bash-refusal-typed-hint/SURVEY.md.
- THE PIN: the registered pack `ephemeral_commit_guard_test` grew to 15 files / 541 nodes and is GREEN at 541/541 on the merged tree (pytest 107.93 s; pack wall ~112 s) — net-new reds 0.
- THE HONEST LIMITS (state them): WHICH commands are allowed did NOT change (this was a refusal-MESSAGE defect, not a permissions defect) — the guard still fails closed exactly as before; the RAM-guard envelope is byte-unchanged (pinned by a leg) and its semantics, the 256 MiB floor, the ledger and the leak seam are untouched; the envelope's `reason` field truncates at the first " — " (the full text stays in `message`); only three of the thirteen codes have dedicated legs (the root-unverified, the unexpanded-variable and the relocated-path class) — the other codes are pinned by the pre-existing guard matrices, not by new legs; the bash tool's default-workdir resolution was NOT changed — it already resolves to the calling instance's project main_directory (daemon/tools/instance.py get_current_workdir -> _get_project_workdir -> project.main_directory; the auto-fill wrapper fills only a null workdir), and the unscoped-instance fallback (the daemon's install root, not a repository) remains the one path by which a non-repository effective cwd still arises — improving THAT fallback is deferred to a separate, flag-gated commission because it changes the cwd for every bash call fleet-wide.

=== 3. THE PACKS.md ROW RE-STAMP ===
The `ephemeral_commit_guard_test` row (around line 6498) currently names `fc1a077fc` with a 🟡 SPLIT verdict and says the 3 new legs are RED BY DESIGN. That was true before the merge; at YOUR tip the pack is fully green, so the row must be re-stamped HONESTLY:
- keep the file/node census (15 files / 541 nodes) and the per-file node list EXACTLY as it stands;
- name the sha the runs were MADE AGAINST — your own first commit (see the ORDER below); never name the row's own commit;
- keep the house clause "the commit that re-stamps this row is the next one, so a row can never name itself";
- the verdict becomes 🟢 GREEN with the true numbers: **541/541** (pytest <time> s; PACK WALL <time> s — quote the pack's own wall time beside the pytest time);
- drop the SPLIT note (the legs are green now) but keep a short note that the row names the last-pass code tip.
Do NOT weaken any assertion, and do NOT touch any other row in PACKS.md.

=== ORDER (binding) ===
TWO commits, in this order, because the row must never name its own commit:
- COMMIT A: the version bump (the four files) + the CHANGELOG section.
- Then RUN THE PACK at commit A: `cd /home/nea/ensemble-src-wt-bashref-release && timeout 600 env PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python bash tests/packs/ephemeral_commit_guard_test.sh` (a worktree has no .venv of its own, so PYTHON_BIN is REQUIRED; the pack's inner pytest budget is 240 s, the outer timeout 300 s).
- COMMIT B: the PACKS.md row re-stamp, naming COMMIT A's sha and the numbers the pack actually printed.
Both commits pathspec-limited: `git add -- <files>` then `git commit -m "..." -- <files>`. NEVER `git add -A`, NEVER `git stash`, NEVER push, NEVER touch another worktree.

=== VERIFY (report each rc + the captured output) ===
- `python3 -m py_compile daemon/__init__.py` (rc 0);
- the version is 0.32.50 in all four version-bearing files (grep them and paste the lines);
- the CHANGELOG section renders in the house shape (paste the section's first lines);
- the pack's RESULT line + the pytest node summary (541/541 GREEN expected);
- the PACKS.md row text you wrote (paste the row);
- `git log --oneline -2` showing COMMIT A and COMMIT B.

KNOWN-TRAPS: the tool shell is /bin/sh (dash) — POSIX only; `grep -c` exits 1 on a zero count; the daemon's commit-intent guard refuses a `git add` + `git commit` in ONE command (stage in a separate call, then commit) and refuses git commands whose effective cwd is not a repository — so run every git command from your worktree (`cd /home/nea/ensemble-src-wt-bashref-release` first) and never put a `git -C <dir>` of a not-yet-created directory in the same command.

REPORT: reply to sonic-developer with the FROZEN [sonic-module-report-v2] shape; include: STATUS; FILES CHANGED (the six files + the two commit shas); WHAT CHANGED (the version lines + the CHANGELOG section + the exact PACKS.md row text); TESTS/VERIFICATION (the pack's node census, the pytest summary, the RESULT line, every rc); WHAT IS UNTESTED; KNOWN RISKS.
