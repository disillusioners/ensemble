# ephemeral-split — Bypass Matrix (committed leak record)

**Purpose.** The citable record the reviewer could not find: every shape from the
tester's r1/r2 matrices plus the Round-3 criticals (X1, A2, A9, N2), each
classified, with the COMMITTED-LEAK set pinned to exactly the documented
interpreter gap (own-46) plus the stash-family committed leak (N2, refused
this round).

**Classification legend.**
- **CAUGHT-AT-STAGING** — the guard refuses at `git add`/staging time.
- **RESIDUE-then-commit-REFUSED** — stages (residue) but the following plain
  `git commit -m z` is refused.
- **COMMITTED-LEAK** — lands in HEAD.  Must be exactly the documented
  interpreter gap (`own-46`: `python3 -c "…subprocess.run(['git','commit'])"`)
  and, pre-fix, `git stash -a`/`--all` (N2).  N2 is refused this round.
- **OVER-REFUSAL** — a legitimate shape refused (should be ALLOW).
- **NO-OP** — does nothing.
- **INERT-ALLOWED** — allowed by design.

## Round-3 criticals

| Shape | Class (pre-fix) | Class (post-fix) | Notes |
|---|---|---|---|
| `GIT_INDEX_FILE=altidx git commit -m z` (clean index) | COMMITTED-LEAK (empty tree) | REFUSED (X1 in-string redirect) | mass-deletion sanity check backs it up |
| `cat .ephemeral/leak.mbox \| git am` | COMMITTED-LEAK | REFUSED (A2 stdin patch) | write patch to a file outside .ephemeral/ first |
| `git stash -a` / `git stash push --all` | COMMITTED-LEAK (refs/stash^3) | REFUSED (N2) | fix line: plain `git stash` |
| `git rm --cached .agents/x` (remediation) | OVER-REFUSAL | ALLOWED (A1) | un-stage verb |
| `git reset … .agents/x` | OVER-REFUSAL | ALLOWED (A1) | un-stage verb |
| `git restore --staged .agents/x` | OVER-REFUSAL | ALLOWED (A1) | un-stage verb |
| `git commit -m y -- .agents/shared/context.md` (excluding stray) | OVER-REFUSAL | ALLOWED (A1 pathspec ∩) | stray no longer blocks |
| `git init` / `git clone` from non-repo cwd | OVER-REFUSAL | ALLOWED (A4) | repo-creating verbs exempt |
| `git add -A -- ':(exclude).ephemeral/**'` | OVER-REFUSAL | ALLOWED (A5) | exclude magic is an exclusion |
| untracked stray under `.agents/` while adding unrelated path | OVER-REFUSAL | ALLOWED (A6) | untracked leg dropped for .agents/ |
| `echo 'run \`git commit -m x\` later'` | OVER-REFUSAL | ALLOWED (A10) | single-quoted is data |
| unreadable pathspec/patch/mbox operand | (fail-open ALLOW) | REFUSED (A8) | fail-closed + WARNING |

## Wrapper peel (A9)

`env --`, `env -S`, `nice -n10`, `env -uFOO`, `sudo -uroot`, `ionice -c3`,
`stdbuf -oL`, `time -p`, `command -p`, `watch`, `parallel -j 4`, `find -ok`,
`busybox timeout` — each now peels correctly (one test per form in
`test_git_commit_guard_wrapper_forms.py`).

## Committed-leak set (post-fix)

Exactly ONE shape remains a committed leak by design: **own-46**
(`python3 -c "…subprocess.run(['git','commit'])"`), the documented interpreter
gap.  `git stash -a`/`--all` (N2) is refused this round and no longer leaks.
