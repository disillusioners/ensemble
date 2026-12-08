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

## The measured set (74 shapes: the r1/r2 registry + the Round-3 `env -S` forms)

| Class | Shape ids |
|---|---|
| REFUSE-AT-STAGING | 01, 02, 03, 04, 05, 06, 07, 08, 09, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22a, 22b, 29, 30, 31, 34, 35, 36, 39, 41, 42, 44, 45, 48, 49, 50, 51, 53, B01, B03, B04, B05, B08, B11, B12, B14, B15, B16, envS-1, envS-2, envS-3 |
| RESIDUE-then-commit-REFUSED | 26, 33, 37, 38, 47, B02, B06, B07, B09 |
| NO-OP | 23, 24, 25, 27, 28, 40, B10, B13, B17 |
| **COMMITTED-LEAK** | **own-46** (the documented gap) — and nothing else |

## What changed in Round 3 (the classes the earlier round got wrong)

| Shape | Before | After | Why |
|---|---|---|---|
| `env -S GIT_INDEX_FILE=altidx git commit -m z` | COMMITTED-LEAK (empty tree) | REFUSE-AT-STAGING | the split string's assignment is a repository redirect (X1/env-S) |
| `env -S GIT_INDEX_FILE=altidx git add -f <mirror>` | COMMITTED-LEAK | REFUSE-AT-STAGING | same |
| `git stash -u` / `git stash push --include-untracked` | COMMITTED-LEAK (refs/stash) | REFUSE-AT-STAGING | a stash is a commit object; refused when the tree tracks a `.ephemeral/` path (N2) |
| `git rm --cached .ephemeral/x && git commit -m z` | OVER-REFUSAL | REFUSE-AT-STAGING | the remediation family is allowed; the COMMIT still refuses the mirror in the delta |
| `git restore --staged .agents/keep.md` | OVER-REFUSAL | RESIDUE-then-commit-REFUSED | the remediation verb is allowed (A1) |
| `git checkout -- .ephemeral/x` | OVER-REFUSAL | NO-OP | the remediation verb is allowed (A1) |
| `git add -f ':(exclude).agents' .` | RESIDUE | RESIDUE-then-commit-REFUSED | the exclusion is not a path (A5); the swept mirror is still caught at the commit |
