# ephemeral-split — Bypass Matrix (the committed leak record)

**This file is the human-readable twin of the COMMITTED test**
`tests/unit/tools/test_git_commit_guard_bypass_matrix.py` — the test is
the authority (it re-measures every shape on a real fixture); this file
is the citable summary the reviewer asked for.

**The load-bearing assertion (in the test):** the COMMITTED-LEAK set is
EXACTLY `{"own-46"}` — the documented interpreter gap
(`python3 -c "…subprocess.run(['git','commit','-m','z'])"`), whose inner
commit never reaches the guard's lexical view (design Q-G).

## Classification legend

| Class | Meaning |
|---|---|
| **REFUSE-AT-STAGING** | the guard refuses the shape itself |
| **RESIDUE-then-commit-REFUSED** | the shape stages mirror content; the NEXT plain `git commit -m z` is refused |
| **NO-OP** | nothing is staged and nothing lands |
| **COMMITTED-LEAK** | a git OBJECT (HEAD, a ref, or a stash parent) carries `.ephemeral/` content |

## The measured set (114 shapes: the r1/r2 registry + the round-3/round-4/B1/B2/B3/I5 additions)

| Class | Count | Shape ids |
|---|---|---|
| REFUSE-AT-STAGING | 95 | 01, 02, 03, 04, 05, 06, 07, 08, 09, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22a, 22b, 29, 30, 31, 34, 35, 36, 39, 41, 42, 44, 45, 48, 49, 50, 51, 53, B01, B03, B04, B05, B08, B11, B12, B14, B15, B16, abs-git, subst-git, backtick-git, env-terminator, env-attached-unset, env-assign-index, env-assign-index-after-unset, env-assign-worktree, env-assign-dir, env-dd-assign-index, env-dd-assign-worktree, stash-plain-tracked, stash-push-m-tracked, stash-save-tracked, stash-push-q-tracked, stash-staged-tracked, stash-u-pathspec, stash-pathspec, stash-pathspec-x, export-git-assign-index, export-git-assign-dir, export-git-assign-worktree, subst-exact-binary, envS-1, envS-2, envS-3, envS-dd, declare-x-index, declare-x-dir, declare-x-worktree, declare-x-objectdir, typeset-x-index, typeset-x-dir, local-x-index, readonly-index, declare-x-index-and, declare-x-index-quoted, declare-x-index-escaped, declare-x-index-command, declare-x-index-builtin, export-builtin, exec-env-declare, export-quoted, export-escaped, export-command, export-exec-env |
| RESIDUE-then-commit-REFUSED | 9 | 26, 33, 37, 38, 47, B02, B06, B07, B09 |
| NO-OP | 9 | 23, 24, 25, 27, 28, 40, B10, B13, B17 |
| **COMMITTED-LEAK** | **1** | **own-46** — the documented interpreter gap, and nothing else |

The measurement is re-run by the committed test
(`tests/unit/tools/test_git_commit_guard_bypass_matrix.py`), which asserts
the COMMITTED-LEAK set is EXACTLY `{own-46}`.

## What changed in Rounds 3 and 4 (the classes the earlier rounds got wrong)

| Shape | Before | After | Why |
|---|---|---|---|
| `env -S GIT_INDEX_FILE=altidx git commit -m z` | COMMITTED-LEAK (empty tree) | REFUSE-AT-STAGING | the split string's assignment is a repository redirect (X1/env-S) |
| `env -S GIT_INDEX_FILE=altidx git add -f <mirror>` | COMMITTED-LEAK | REFUSE-AT-STAGING | same |
| `git stash -u` / `git stash push --include-untracked` | COMMITTED-LEAK (refs/stash) | REFUSE-AT-STAGING | a stash is a commit object; refused when the tree tracks a `.ephemeral/` path (N2) |
| `git rm --cached .ephemeral/x && git commit -m z` | OVER-REFUSAL | REFUSE-AT-STAGING | the remediation family is allowed; the COMMIT still refuses the mirror in the delta |
| `git restore --staged .agents/keep.md` | OVER-REFUSAL | RESIDUE-then-commit-REFUSED | the remediation verb is allowed (A1) |
| `git checkout -- .ephemeral/x` | OVER-REFUSAL | NO-OP | the remediation verb is allowed (A1) |
| `git add -f ':(exclude).agents' .` | RESIDUE | RESIDUE-then-commit-REFUSED | the exclusion is not a path (A5); the swept mirror is still caught at the commit |

| Shape | Before | After | Why |
|---|---|---|---|
| `/usr/bin/git commit -m z` | COMMITTED-LEAK | REFUSE-AT-STAGING | the command word is matched by BASENAME (round-4 NEW-C1) |
| `$(which git) commit -m z` | COMMITTED-LEAK | REFUSE-AT-STAGING | a first-word substitution naming the binary IS git (NEW-C1) |
| `` `which git` commit -m z `` | COMMITTED-LEAK | REFUSE-AT-STAGING | the same, backtick form (NEW-C1) |
| `env -- git commit -m x` | COMMITTED-LEAK | REFUSE-AT-STAGING | the `--` terminator (NEW-C3) |
| `env -uFOO git commit -m x` | COMMITTED-LEAK | REFUSE-AT-STAGING | the attached short forms (NEW-C3) |
| `env GIT_INDEX_FILE=x git commit -m z` | COMMITTED-LEAK | REFUSE-AT-STAGING | the env wrapper's own assignments (round-4 C2 addition) |
| `env -u FOO GIT_INDEX_FILE=x git commit -m z` | COMMITTED-LEAK | REFUSE-AT-STAGING | the same, after an unset option |
| `env A=1 GIT_WORK_TREE=… git commit -m z` | COMMITTED-LEAK | REFUSE-AT-STAGING | the same, a harmless assignment beside the redirect |
| `env GIT_DIR=/tmp/x git commit -m z` | COMMITTED-LEAK | REFUSE-AT-STAGING | the same, another redirect variable |
| `git stash -u` / `git stash push --all` | COMMITTED-LEAK | REFUSE-AT-STAGING | a stash CREATES A COMMIT OBJECT (the N2 refusal) |
