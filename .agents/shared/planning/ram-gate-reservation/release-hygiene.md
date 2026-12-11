# Release hygiene — the rule and the taken slots

A sibling note to `followups.md` (the ram-gate-reservation ledger). The ledger's
markers are version-neutral (SHA-only); this note carries the release-slot facts
that DO name versions, so they live here and not in the ledger.

## 1. The rule

**AN UNRELEASED BRANCH MUST NEVER CARRY A VERSION STRING THAT AN EXISTING TAG
ALREADY CLAIMS.**

A version number in a tree is a CLAIM about a release. Until the release exists
the claim is empty or false — and false claims about releases are how two
releases end up sharing a number, and how a tag ends up pointing at something
that disagrees with its own manifest. A version string is a guess at write time
and has already been wrong once; a SHA is unambiguous and durable (the reader
asks WHICH TAG CONTAINS THAT COMMIT).

## 2. The taken-slot ledger (measured at write time)

`git ls-remote --tags origin 'refs/tags/v0.32.5*'` and `git ls-remote origin
refs/heads/latest`:

| slot | commit | status |
|---|---|---|
| v0.32.5 | `907737319` | taken (older release) |
| v0.32.49 | `fc1a077fc` | taken — this branch's base, the shipped tip ensemble-vm ran against. (The `v0.32.49` tag currently resolves to `0387f052e`, an ancestor of `fc1a077fc`; `fc1a077fc` is the commit this branch was cut from. Re-verify before claiming.) |
| v0.32.50 | `c8bd757b4` | taken — the bg-queue-peak-gate release |
| v0.32.51 | `69fca014b` | taken |
| v0.32.52 | `0d55c111f` | taken |
| v0.32.53 | `d81e7bf9` | taken (`origin/latest` = `d81e7bf9`) |
| v0.32.54 | — | **NEXT FREE SLOT** at write time |

Slots TAKEN: v0.32.5, v0.32.49, v0.32.50, v0.32.51, v0.32.52, v0.32.53.
The next free slot at write time is **0.32.54**. The number is re-verified at
integration time by the releaser, not fixed by the writer.

## 3. The worked example (this incident)

This lane's branch was cut from `fc1a077fcf` and carried `version = "0.32.50"`
in `pyproject.toml` / `daemon/__init__.py` / `tests/test_api.py` and
`## [v0.32.50]` in the CHANGELOG — while `v0.32.50` had ALREADY been cut as
`c8bd757b4` by another lane. Had it shipped, two different trees would have
claimed the same release number and the newest tag would have been numerically
OLDER than the trunk.

What caught it: a read-only remote check of the tag slots
(`git ls-remote --tags origin 'refs/tags/v0.32.5*'`).

What fixed it: the release-claim pins moved to 0.32.54 (the next free slot) and
the provenance comments that named v0.32.50 as the carrying release were
repointed — ONE line at a time, never a repo-wide sweep, because another lane's
release notes and provenance comments legitimately name v0.32.50.

## 4. How to check before you claim a number

1. Run `git ls-remote --tags origin 'refs/tags/v<next>*'` (and
   `git ls-remote origin refs/heads/latest`).
2. Read the taken slots. Pick the next free one.
3. Re-verify the slot at integration time — the releaser owns the number, not
   the writer. A slot that was free at write time may be taken by the time the
   branch lands.
4. A version in an unreleased tree is a CLAIM, not a fact. Prefer a SHA
   (unambiguous, durable — the reader asks WHICH TAG CONTAINS THAT COMMIT) over
   a version string (a guess at write time that has already been wrong once).

## 5. Pointer from the ledger

The ledger (`followups.md`) is version-neutral: its markers are SHA-only. The
ledger's header carries a one-line pointer to this note.
