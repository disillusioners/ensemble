# HANDOFF — stage-tree-compact-tag-version-parse (RELEASE VEHICLE v0.33.14)

This handoff now describes the MERGED surface: the compact stage-tag version-parse fix, merged into the
trunk, carried as the **v0.33.14** release vehicle. It supersedes the branch-only handoff that described
`fix/stage-tree-compact-tag-version-parse` in isolation.

**RELEASE TIP — NAMED BY RECIPE, NEVER BY A SPELLED-OUT SHA.** The version carrier is
`git log --oneline -1 -S'0.33.14' -- daemon/__init__.py`, and the merge below it is
`git rev-parse <that-commit>^`. **A RECIPE CANNOT GO STALE; A VALUE CAN.**
The version carrier is `45109e61a` (`chore(release): bump version 0.33.13 -> 0.33.14`); the merge below it
is `94ca7c2eb` (`merge(fix/stage-tree-compact-tag-version-parse): ...`).

**THE LEG-1 COMMIT LEDGER (integration branch `release/v0.33.14`, oldest first):**

| role | commit | subject |
|---|---|---|
| content merge (M) | `94ca7c2eb` | `merge(fix/stage-tree-compact-tag-version-parse): the compact stage-tag version parse ...` |
| version bump (B) | `45109e61a` | `chore(release): bump version 0.33.13 -> 0.33.14` |
| floor pair | `0e68045e3` | `chore(release): bump PIPELINE_SCRIPTS_REV + PIPELINE_SCRIPTS_FLOOR_COMMIT to 94ca7c2eb... (single-writer pair bump)` |
| evidence artifact | `3fcf6dfa1` | `docs(tester): the compact stage-tag parse verification artefact - the artifact of record for the PASS` |
| changelog | `142c263e5` | `docs(changelog): the v0.33.14 entry - the compact stage tag decides, and the residual is stated, not fixed` |
| this handoff | (the tip) | `docs(handoff): the v0.33.14 release-vehicle handoff ...` |

**SCOPE OF THIS LEG: NO TAG CUT, NO STAGE, NO PROMOTE.** Also: no arming, no nonce, no `.env` write, no DB
write, no KV write, no release-dir write, no FE rebuild, no daemon restart, no worktree closed. The tag and
the disk-gated stage are a SEPARATE leg, and they run only after the leader's verification wave clears this
merged surface. The promote queue was NOT touched (it takes NO promote slot).

Worktree: `/home/nea/ensemble-src-wt-cut-v03314` (branch `release/v0.33.14`, cut from `origin/latest` @
`d9985fb48`). The dirty checkout at `/home/nea/ensemble-src` was NEVER worked in — it is on
`maint/reattach-20261222T064816Z` with a dirty tree, and cutting from a stale main checkout fails silently.

## Files touched across modules

UNION across modules — **5 files, +384/-6** against `origin/latest` @ `d9985fb48` (recipe:
`git diff --shortstat d9985fb48..94ca7c2eb`). NO file outside the commissioned scope.

- module `m1-python-site` (branch `fix/stage-tree-compact-tag-version-parse-m1`)
  - `scripts/maintenance/worktree_retire.py` (+25 / -2)
  - `tests/unit/test_worktree_retire.py` (+67 / -0)
- module `m2-shell-site` (branch `fix/stage-tree-compact-tag-version-parse-m2`)
  - `scripts/maintenance/retire_stage_trees.sh` (+24 / -4)
  - `tests/unit/test_retire_stage_trees.py` (+146 / -0)
- the commission's own handoff (this file)
  - `.agents/shared/planning/sonic-team/stage-tree-compact-tag-version-parse/HANDOFF.md` (+122 / -0 at the merge; rewritten here for the merged surface)

THE RELEASE VEHICLE — **8 further paths**, added by THIS leg on top of the content delta:

- the four version sites (all four now read **0.33.14**)
  - `daemon/__init__.py:3`
  - `pyproject.toml:3`
  - `uv.lock:482` (the `name = "ensemble"` block — a bare `0.33` grep on `uv.lock` also matches third-party versions)
  - `tests/test_api.py:231`
- the floor pair (BOTH re-pinned to the merge commit, in ONE commit)
  - `daemon/tools/upgrade_tools.py:5588` `PIPELINE_SCRIPTS_FLOOR_COMMIT`
  - `scripts/upgrade/lib.sh:108` `PIPELINE_SCRIPTS_REV`
- the evidence artifact of record (NEW file — it was absent from the repo's canonical versioned dir)
  - `.agents/tester/RESULTS/sonic-stage-tree-compact-tag-version-parse-results.md` (+98)
- the changelog
  - `CHANGELOG.md` (+14 — the `## [v0.33.14]` entry, above the v0.33.13 entry)

## What changed

**THE FIX — a COMPACT stage tag now DECIDES.** `v032143` parses as `(0, 32, 143)` (major = 1 digit,
minor = 2 digits, patch = 3 digits) instead of `(32143,)`, so it compares as **LOWER** than the live current
`(0, 33, 7)` instead of higher-than-everything.

**THE ONE NORMALISATION, IN BOTH INSTRUMENTS.** `normalize_version_core()` —
`scripts/maintenance/worktree_retire.py:281` and `scripts/maintenance/retire_stage_trees.sh:1133`. The two
bodies are **AST-identical**; the cross-instrument agreement is enforced by a TEST over a 21-entry shared
corpus, not by import (the shell's embedded python is deliberately self-contained: the standalone-exec
harness `exec`s the extracted functions with an explicit namespace). Each instrument keeps its OWN
front-end, so the shell's acceptance is NOT widened. A dotted core keeps its parts; a compact core expands
ONLY at exactly SIX digits; every other width is INCOMPARABLE (`None`).

**MEASURED, ON THE MERGED TREE.** Widths 1, 2, 3, 4, 5, 7, 8 and 9 all read `None`; only width 6 reads a
tuple. `version_newer('v0.33.7','v032143')` is `True` (the compact tag reads OLDER) and the reverse is
`False`.

**THE RELEASE VEHICLE (what this leg added on top of the fix).** The four version sites read **0.33.14**;
the two floor constants are re-pinned **to the merge commit** and are **equal to each other**; the
evidence artifact of record now ships in the repo; the `## [v0.33.14]` CHANGELOG entry is at the top.

**THE FLOOR NAMES THE MERGE, NEVER THE BUMP.** Both constants read `94ca7c2ebc779d0f5f2e8c0490cfa3741586dee0`
— the merge commit that INTRODUCED this content, which IS an ancestor of the tip
(`git merge-base --is-ancestor 94ca7c2eb HEAD` exits 0). A commit cannot contain its own sha.

**THE SLOT WAS DERIVED LIVE, ACROSS FIVE OCCUPANCY SURFACES** (not inherited from a version number):
(a) `git ls-remote --tags origin` shows NO `v0.33.14`; (b) `releases/v0.33.14` does not exist; (c) no
`.staging.v0.33.14*` (the only `.staging.*` present is `.staging.v0.32.53.2708416`); (d) NO `v0.33.14` row in
the release journal — `releases/upgrade.log` does not exist at this install, and the live journal
`data/upgrade.log` carries no `v0.33.14` row; (e) the LOCAL `origin/latest` tip was `d9985fb48`, and NO
local branch or tag resolves to `v0.33.14`. Lower free-looking slots are HELD: `v0.33.12` CLAIMED+MERGED,
`v0.33.13` TAGGED+STAGED, `v0.33.10` held by a live lane.

## What is UNTESTED

Carried over from the module reports, PLUS the seams this merge created:

- **THE END-TO-END effect on the five real trees was NOT exercised.** No retire/close pass was run against
  them (no `--apply`, no `--close`, no tree touched). The before/after table is a FUNCTION-LEVEL
  measurement of the real code at base and at the merged tip, NOT an observed retire run.
- **THE LIVE INSTALLED EXECUTOR still carries the OLD parse.** Verified at
  `/home/nea/agents-ensemble/current/scripts/maintenance/retire_stage_trees.sh` — its `parse_version` has no
  `normalize_version_core`. The five trees (`…-wt-stage-v032143`, `-v032144`, `-v032145`, `-v032146-dwr`,
  `-v032147-dwr`) are registered and UNTOUCHED; they stay PINNED until a release carrying this fix is
  promoted AND installed.
- **THE NEW AGREEEMENT TEST PINS `parse_version` OUTPUTS ONLY — NOT THE COMPARISON HELPERS' None-CONTRACT,
  NOR WIDTHS 1/3/8+.** This is the RESIDUAL, stated and NOT fixed. `version_gt`
  (`scripts/maintenance/worktree_retire.py:321`) **RAISES** `TypeError: object of type 'NoneType' has no
  len()` on a `None` operand (measured), while `version_newer` (`scripts/maintenance/retire_stage_trees.sh:1164`)
  **RETURNS `None`** (measured). The agreement corpus covers compact widths 2, 4, 5, 6 and 7 — width 1
  appears only on the python side (`tests/unit/test_worktree_retire.py:2737`), and widths 3 and 8+ appear
  NOWHERE in either test file. **TODAY IT IS SAFE, AND THE SAFETY IS INCIDENTAL, NOT PINNED:** the
  classification site early-returns `stage-version-unparseable` at
  `scripts/maintenance/worktree_retire.py:1507` BEFORE `version_gt` is reached. (NOTE the measured line is
  **:1507**, not :1504 — the number was re-measured against THIS tree.)
- `test_worktree_retire.py` was exercised only by pytest (no `--execute` path); the instrument's
  execute/remove path is untouched by the diff and was NOT run.
- No test exists for a COMPACT-NAMED git TAG (the `.sh` reads the tag via `git describe --tags
  --exact-match`; no such tag exists in this repo today), so the `.sh`'s compact branch is proven at the
  function level only.
- The `.sh` was not run in `--apply`/`--close` mode in any form.
- **THE RELEASE VEHICLE'S OWN SEAMS, UNEXERCISED BY THIS LEG:** NO tag was cut and NO stage was run, so the
  stage-time gates (the `lib.sh` REV==FLOOR gate, the `stage.sh` executor-family coverage gate, the
  `ENSEMBLE_ROLLBACK_SAFE=1` adjudication, the provenance sidecars) are NOT exercised by this leg. The
  migration delta is MEASURED empty (the licence), but the adjudication itself is the next leg's.
- **THE FULL TEST SUITE WAS NOT RUN** in this leg — only the two touched test files (plus the executor-family
  coverage gate and the migration-delta measurement). A net-new red elsewhere in the suite is NOT excluded
  by this leg's evidence.
- The 1 skipped test in this leg's run is PRE-EXISTING and unrelated to this change:
  `tests/unit/test_worktree_retire.py:2392` — the opt-in read-only canary
  (`WORKTREE_RETIRE_REAL_CANARY=1`), deliberately NOT run because it targets the LIVE repo. No new skips.

## Known risks

- **THE FLOOR-PAIR CONTRACT IS ENFORCED MECHANICALLY, BUT THE STAGE GATES ARE EXISTENCE-ONLY.** The pair was
  written by the SINGLE WRITER `scripts/bump-pipeline-floor.sh` (one sha ⇒ BOTH constants ⇒ ONE commit,
  fail-closed, re-verified after the commit), and the two are EQUAL to each other as `lib.sh`'s own gate
  compares them. The floor names the MERGE, never the bump.
- **THE TWO NORMALISATION BODIES ARE TWO COPIES (shape (c)).** The agreement is enforced by ONE test, not by
  construction — a future edit that updates one file and not the other is caught by
  `test_shell_and_python_instruments_normalize_identically`, but only if that test is run.
- **THE MULTI-COMMIT VEHICLE DIFFERS FROM THE v0.33.13 SINGLE-COMMIT SHAPE.** The v0.33.13 cut folded its
  bump, its floor pair and its CHANGELOG into ONE release-vehicle commit. THIS cut's vehicle is FIVE commits
  (merge → bump → floor pair → artifact → changelog → handoff), because `scripts/bump-pipeline-floor.sh` is a
  self-committing single writer and this leg's commission prescribes the artifact, the CHANGELOG and the
  handoff as their own steps. **CONSEQUENCE FOR THE NEXT LEG:** the tag will name the pushed branch HEAD,
  NOT the version carrier; the house recipe above still identifies the carrier and its merge parent exactly.
- **AFTER THE FIX REACHES THE INSTALLED EXECUTOR, THE FIVE TREES DROP OUT OF `in-pipeline` AND BECOME RETIRE
  CANDIDATES** on the next pass — still gated by the successor proof, D4, cleanliness and pushed-ness. That
  is the intended effect, but it IS a live behaviour change at install time and the reclaim lane must be
  ANNOUNCED. The required order is: (1) merge, (2) promote/install a release that carries the fix, (3) THEN
  re-run the retire/close pass. That re-run belongs to the disk-reclaim / worktree-reclaim lane, NOT to this
  commission.
- **MEASURED NUANCE:** the five trees' DIRECTORY NAMES are compact (`wt-stage-v032143`) while their GIT TAGS
  are dotted (`v0.32.143`..`v0.32.147`). The `.py` derives the stage tag from the tree NAME
  (`stage_version_tag`) — so the `.py` is where the live mis-pinning is produced. The `.sh` reads the tag from
  `git describe --tags --exact-match` (dotted), so the `.sh`'s compact shape was LATENT. The `.sh` fix
  therefore closes a latent divergence; it retires nothing by itself.
- An ambiguous tag now yields `None` instead of a number: a tree tagged e.g. `v32` is REFUSED/BLOCKED rather
  than compared. No live tree is affected today.
- A compact tag that is genuinely NEWER than the current release would still be kept `in-pipeline` — the fix
  does not make compact tags retirable when they are ahead of the current release.
- A DIFFERENT "compact-tag parse" exists in the CLAIM-ROW path. It is NOT the version parse this cut fixed,
  it was NOT touched, and it must not be conflated with this fix.
- **THE PUSHED TIP IS NOT TAGGED.** Until the next leg cuts the tag and runs the stage, `origin/latest` at
  0.33.14 is a MERGED, UNRELEASED tip: the live daemon runs 0.33.7 and nothing in this leg changes that.

## How to verify

On the MERGED tree `/home/nea/ensemble-src-wt-cut-v03314` (branch `release/v0.33.14`):

```
cd /home/nea/ensemble-src-wt-cut-v03314
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0
.venv/bin/python -m pytest tests/unit/test_worktree_retire.py tests/unit/test_retire_stage_trees.py -q -rs -p no:cacheprovider
bash -n scripts/maintenance/retire_stage_trees.sh
```

Both pins are REQUIRED from a daemon-child shell: either sweep left at default kills live processes.

**MEASURED RESULT ON THIS MERGED TREE: `203 passed, 1 skipped, 1 warning in 282.34s` (exit 0).** The skip is
the pre-existing opt-in canary. These are the SAME counts the reviewer's artifact of record recorded
(84 passed / 1 skipped and 119 passed), so the merged surface reproduces the verified numbers exactly.

THE MEASUREMENTS THIS LEG RAN (recipes, so they cannot go stale):

```
# the four version sites
grep -n '__version__' daemon/__init__.py ; grep -n '^version = ' pyproject.toml
sed -n '482p' uv.lock ; sed -n '231p' tests/test_api.py

# the floor pair - both must read the merge commit, and be EQUAL to each other
grep -n '^PIPELINE_SCRIPTS_REV=' scripts/upgrade/lib.sh
grep -n '^PIPELINE_SCRIPTS_FLOOR_COMMIT = ' daemon/tools/upgrade_tools.py

# the executor-family coverage gate (the check stage.sh runs) - must be EMPTY
bash -c '. scripts/upgrade/executor_family.sh; executor_family_verify_stamp_coverage "$(pwd)" 94ca7c2ebc779d0f5f2e8c0490cfa3741586dee0'

# the migration delta that licenses ENSEMBLE_ROLLBACK_SAFE=1 - must be EMPTY
git diff --name-only v0.33.13^{} 94ca7c2ebc779d0f5f2e8c0490cfa3741586dee0 -- daemon/migrations/versions/

# the evidence artifact - byte-identical to the installed copy
sha256sum .agents/tester/RESULTS/sonic-stage-tree-compact-tag-version-parse-results.md
cmp /home/nea/agents-ensemble/.agents/tester/RESULTS/sonic-stage-tree-compact-tag-version-parse-results.md \
    .agents/tester/RESULTS/sonic-stage-tree-compact-tag-version-parse-results.md

# the release tip, by RECIPE
git log --oneline -1 -S'0.33.14' -- daemon/__init__.py
git rev-parse $(git log --oneline -1 -S'0.33.14' -- daemon/__init__.py | cut -d' ' -f1)^
```

**NOT A VERIFICATION STEP (this leg's fences forbid it):** do NOT cut the tag, do NOT run the stage, do NOT
run `retire_stage_trees.sh --apply` / `--close` or `worktree_retire.py --execute`, do NOT arm, do NOT
promote, do NOT write `.env` / DB / KV / the release dir.

## Bash-raises used

**none.** No command exceeded the 600 s bash default; the long ones were BACKGROUND processes, not blocking
bash calls: `proc-30b62431` (`uv sync`, the venv build for this tree) and `proc-06c73f6e` (the two touched
test files, 282.34 s). No `git stash`, no `git add -A`, no force-push, no tag, no `--tags` push, no
`git worktree remove` (this leg closes NO worktree — the commission fence puts the close gate in another
leg).

## Complexity self-assessment

`medium` — NOT softened. Reasons from the plan: the CONTENT fix is small (5 files, +384/-6) and was already
reviewed and tested green before this leg began; the RELEASE VEHICLE is what set the band, because it is a
nine-step ritual in which each step carries a measured trap — a slot collision across five occupancy
surfaces, a floor pair that must be written by ONE single writer and must name the MERGE (never the bump),
a bumper whose changelog fold would otherwise ship a stale prior body, a CHANGELOG whose every number had
to be RE-MEASURED against this base rather than copied, and a vehicle shape that had to be reconciled with
the v0.33.13 single-commit precedent. It was NOT `high`: nothing was invented, the blast radius is the
version comparison plus a patch bump, no claim/close-gate semantics moved, no DB/KV/env/release-dir write,
no tag, no stage, no promote, and the fail-closed direction is strictly safer than the status quo. No
handover was raised; the commission proceeded at the `medium` band.
