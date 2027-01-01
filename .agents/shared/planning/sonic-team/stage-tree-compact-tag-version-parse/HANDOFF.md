# HANDOFF — stage-tree-compact-tag-version-parse (RELEASE VEHICLE v0.33.14)

This handoff describes the MERGED surface: the compact stage-tag version-parse fix, merged into the trunk and
carried as the **v0.33.14** release vehicle. It supersedes the branch-only handoff that described
`fix/stage-tree-compact-tag-version-parse` in isolation.

**RELEASE TIP — NAMED BY RECIPE, NEVER BY A SPELLED-OUT SHA.** The version carrier is
`git log --reverse --oneline -S'0.33.14' -- daemon/__init__.py | head -1`, and the merge below it is
`git rev-parse <that-commit>^`. **A RECIPE CANNOT GO STALE; A VALUE CAN — AND A RECIPE CAN GO STALE TOO, WHICH IS WHY THIS ONE IS WRITTEN THE WAY IT IS:** the plain newest-match form `git log --oneline -1 -S'0.33.14' -- daemon/__init__.py` now resolves to the **v0.33.15** vehicle commit, because a bump that REPLACES `0.33.14` with `0.33.15` changes that string's count just as much as the bump that INTRODUCED it. Taking the **OLDEST** match (`--reverse ... | head -1`) selects the bump that introduced `0.33.14` and is stable by construction.
The version carrier is `45109e61a` (`chore(release): bump version 0.33.13 -> 0.33.14`); the merge below it
is `94ca7c2eb` (`merge(fix/stage-tree-compact-tag-version-parse): ...`).

**THE SLOT WAS SKIPPED — READ THIS FIRST.** `v0.33.14` was derived free across five occupancy surfaces and
built, but while it was verifying, a CONCURRENT lane measured the same surfaces, found `v0.33.14` HELD by
this lane's own unpushed branch, and took the next free slot: **`v0.33.15`, which is TAGGED AND PUSHED**
(`refs/tags/v0.33.15` -> `9d6613f8`). **THIS CUT HAS NO `v0.33.14` TAG AND WILL NEVER HAVE ONE.** Its
vehicle and its CHANGELOG entry live on the trunk as a SKIPPED slot's release vehicle — the shape `v0.33.12`
already has (a full entry, no tag). Its CONTENT rides in `v0.33.15` and later: `94ca7c2eb` IS an ancestor of
`v0.33.15^{}`.

**THE LEG-1 COMMIT LEDGER (integration branch `release/v0.33.14`, oldest first).** Every sha below is a FIXED
anchor — none of them is a tip that moves:

| role | commit | subject |
|---|---|---|
| content merge (M) | `94ca7c2eb` | `merge(fix/stage-tree-compact-tag-version-parse): the compact stage-tag version parse ...` |
| version bump (B) | `45109e61a` | `chore(release): bump version 0.33.13 -> 0.33.14` |
| floor pair | `0e68045e3` | `chore(release): bump PIPELINE_SCRIPTS_REV + PIPELINE_SCRIPTS_FLOOR_COMMIT to 94ca7c2eb... (single-writer pair bump)` |
| evidence artifact | `3fcf6dfa1` | `docs(tester): the compact stage-tag parse verification artefact - the artifact of record for the PASS` |
| changelog | `142c263e5` | `docs(changelog): the v0.33.14 entry - ...` |
| handoff (leg 1) | `2dab55297` | `docs(handoff): the v0.33.14 release-vehicle handoff ...` |
| trunk merge | `3499b2505` | `merge(origin/latest): the trunk advanced to 9d6613f8 (the v0.33.15 cut ...) - merged IN, never rebased` |
| record-precision fix | (this commit) | `docs(changelog): the v0.33.14 entry's corpus count, the identity claim, and the slot-occupancy wording are re-measured against THIS tree` |

**SCOPE: NO TAG CUT, NO STAGE, NO PROMOTE.** Also: no arming, no nonce, no `.env` write, no DB write, no KV
write, no release-dir write, no FE rebuild, no daemon restart, no code change. The trunk merge was required
because `origin/latest` had ADVANCED to the `v0.33.15` cut and a push to `latest` must be a fast-forward; the
trunk was merged IN (never rebased) and no earlier commit was amended or rebased.

Worktree: `/home/nea/ensemble-src-wt-cut-v03314` (branch `release/v0.33.14`, cut from `origin/latest` @
`d9985fb48`). The dirty checkout at `/home/nea/ensemble-src` was NEVER worked in.

## Files touched across modules

UNION across modules — **5 files, +384/-6** against the FIXED anchor `origin/latest` @ `d9985fb48` (recipe:
`git diff --shortstat d9985fb48..94ca7c2eb`). NO file outside the commissioned scope.

- module `m1-python-site` (branch `fix/stage-tree-compact-tag-version-parse-m1`)
  - `scripts/maintenance/worktree_retire.py` (+25 / -2)
  - `tests/unit/test_worktree_retire.py` (+67 / -0)
- module `m2-shell-site` (branch `fix/stage-tree-compact-tag-version-parse-m2`)
  - `scripts/maintenance/retire_stage_trees.sh` (+24 / -4)
  - `tests/unit/test_retire_stage_trees.py` (+146 / -0)
- the commission's own handoff (this file)
  - `.agents/shared/planning/sonic-team/stage-tree-compact-tag-version-parse/HANDOFF.md` (+122 / -0 at the merge; rewritten for the merged surface; refreshed again by the record-precision fix)

THE RELEASE VEHICLE — **8 further paths**, added by the v0.33.14 leg on top of the content delta:

- the four version sites (the v0.33.14 vehicle bumped them to **0.33.14**; they read **0.33.15** in the current trunk, which is the v0.33.15 vehicle's business)
  - `daemon/__init__.py:3`
  - `pyproject.toml:3`
  - `uv.lock:482` (the `name = "ensemble"` block — a bare `0.33` grep on `uv.lock` also matches third-party versions)
  - `tests/test_api.py:231`
- the floor pair (the v0.33.14 vehicle re-pinned BOTH to the merge commit, in ONE commit)
  - `daemon/tools/upgrade_tools.py` `PIPELINE_SCRIPTS_FLOOR_COMMIT` (**:5588 at the vehicle's floor commit `0e68045e3`; :5600 in the current trunk** — the line number DRIFTS)
  - `scripts/upgrade/lib.sh:108` `PIPELINE_SCRIPTS_REV`
- the evidence artifact of record (NEW file — it was absent from the repo's canonical versioned dir)
  - `.agents/tester/RESULTS/sonic-stage-tree-compact-tag-version-parse-results.md` (+98)
- the changelog
  - `CHANGELOG.md` (+14 for the `## [v0.33.14]` entry, above the v0.33.13 entry; plus the record-precision fix)

THE RECORD-PRECISION FIX (this leg) — **2 paths, and ONLY these two**:
  - `CHANGELOG.md` (the v0.33.14 entry)
  - `.agents/shared/planning/sonic-team/stage-tree-compact-tag-version-parse/HANDOFF.md` (this file)

## What changed

**THE FIX — a COMPACT stage tag now DECIDES.** `v032143` parses as `(0, 32, 143)` (major = 1 digit,
minor = 2 digits, patch = 3 digits) instead of `(32143,)`, so it compares as **LOWER** than the live current
`(0, 33, 7)` instead of higher-than-everything.

**THE ONE NORMALISATION, IN BOTH INSTRUMENTS — STATEMENT-IDENTICAL, NOT AST-IDENTICAL.**
`normalize_version_core()` — `scripts/maintenance/worktree_retire.py:281` and
`scripts/maintenance/retire_stage_trees.sh:1133`. Measured on the merged tree with `ast.parse`: the RAW
`ast.dump` equality is **False**, and the reason is exactly two — the docstring's final clause differs
("BLOCKED, never retired" in the `.py`, "refused, never retired" in the `.sh`; each speaks its own
instrument's language) and the `.py` carries type annotations (`core: str`, `-> tuple[int, ...] | None`) the
`.sh` lacks. **Every EXECUTABLE statement IS identical** (4 statements each; the executable-statement lists
compare equal). The cross-instrument agreement is enforced by a TEST over a **22-entry** shared corpus
(21 quoted strings + 1 `None`), not by import (the shell's embedded python is deliberately self-contained: the
standalone-exec harness `exec`s the extracted functions with an explicit namespace). Each instrument keeps its
OWN front-end — and `parse_version` itself **DIFFERS in statements BY DESIGN** (the `.py` searches anywhere in
a text, the `.sh` requires a `v`-prefixed tag), so the shell's acceptance is NOT widened.

**MEASURED, ON THE MERGED TREE.** Compact **digit**-widths 1, 2, 3, 4, 5, 7, 8 and 9 all read `None`; only
width 6 reads a tuple. `version_newer('v0.33.7','v032143')` is `True` (the compact tag reads OLDER) and the
reverse is `False`.

**THE RELEASE VEHICLE (what the v0.33.14 leg added on top of the fix).** The four version sites were bumped to
**0.33.14**; the two floor constants were re-pinned **to the merge commit** and were **equal to each other**;
the evidence artifact of record now ships in the repo; the `## [v0.33.14]` CHANGELOG entry is on the trunk.

**THE FLOOR NAMES THE MERGE, NEVER THE BUMP.** At the vehicle's floor commit `0e68045e3`, BOTH constants read
`94ca7c2ebc779d0f5f2e8c0490cfa3741586dee0` — the merge commit that INTRODUCED this content, which IS an
ancestor of the vehicle's tip. A commit cannot contain its own sha. **READ THE PAIR AT THE VEHICLE:** the
trunk has since moved on to the v0.33.15 vehicle, whose pair names `109ccb934` and whose
`PIPELINE_SCRIPTS_FLOOR_COMMIT` sits at `:5600` — a line number and a value that DRIFT, which is why this
handoff cites the constant NAMES and the commit rather than a spelled-out value.

**THE SLOT WAS DERIVED LIVE, ACROSS FIVE OCCUPANCY SURFACES** (not inherited from a version number):
(a) `git ls-remote --tags origin` showed NO `v0.33.14`; (b) `releases/v0.33.14` did not exist; (c) no
`.staging.v0.33.14*` (the only `.staging.*` present is `.staging.v0.32.53.2708416`); (d) NO `v0.33.14` row in
the release journal — `releases/upgrade.log` does not exist at this install, and the live journal
`data/upgrade.log` carries no `v0.33.14` row; (e) the LOCAL `origin/latest` tip was `d9985fb48`, and at that
moment NO local branch, NO local tag and NO origin ref resolved to `v0.33.14` — the only ref that resolves to
it is THIS CUT'S OWN local, UNPUSHED `release/v0.33.14`, and NO other lane claimed the slot. Lower
free-looking slots are HELD: `v0.33.12` CLAIMED+MERGED, `v0.33.13` TAGGED+STAGED, `v0.33.10` held by a live
lane.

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
- **THE NEW AGREEMENT TEST PINS `parse_version` OUTPUTS ONLY — NOT THE COMPARISON HELPERS' None-CONTRACT,
  NOR WIDTHS 1/3/8+.** This is the RESIDUAL, stated and NOT fixed. `version_gt`
  (`scripts/maintenance/worktree_retire.py:321`) **RAISES** `TypeError: object of type 'NoneType' has no
  len()` on a `None` operand (measured), while `version_newer` (`scripts/maintenance/retire_stage_trees.sh:1164`)
  **RETURNS `None`** (measured). The agreement corpus covers compact DIGIT-widths 2, 4, 5, 6 and 7 — width 1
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
- **THE STAGE-TIME GATES FOR `v0.33.15` ARE UNEXERCISED, AND ONE IS NOW KNOWN TO BE ARMED** — see Known
  risks.
- The 1 skipped test in this leg's run is PRE-EXISTING and unrelated to this change:
  `tests/unit/test_worktree_retire.py:2392` — the opt-in read-only canary
  (`WORKTREE_RETIRE_REAL_CANARY=1`), deliberately NOT run because it targets the LIVE repo. No new skips.

## Known risks

- **THE `v0.33.15` STAGE'S L1 TIP-IDENTITY GUARD IS NOW ARMED BY THIS LEG'S PUSH.** `stage.sh`'s
  `_verify_tip_identity` (`scripts/upgrade/lib.sh:6805`) compares the staging tree's `HEAD` against
  `origin/latest` and REFUSES on a mismatch (exit 78) unless `--allow-stale-stage` is passed (which is
  JOURNALED on the install dir). This leg's push moves `origin/latest` PAST the `v0.33.15` tag, so a
  `v0.33.15` stage run from a worktree DETACHED AT THAT TAG will now see `HEAD != origin/latest` and will
  REFUSE without the override. **THIS IS NOT A NEW CLASS OF RISK** — the house already stages a tag whose
  trunk has moved on (the `v0.33.13` tag had 32 trunk commits land after it and is still staged) — but the
  next leg must know it. The alternatives are the journalled `--allow-stale-stage`, or staging from a
  worktree at the current tip.
- **THE TWO NORMALISATION BODIES ARE TWO COPIES (shape (c)).** The agreement is enforced by ONE test, not by
  construction — a future edit that updates one file and not the other is caught by
  `test_shell_and_python_instruments_normalize_identically`, but only if that test is run.
- **THE MULTI-COMMIT VEHICLE DIFFERS FROM THE v0.33.13 SINGLE-COMMIT SHAPE.** The v0.33.13 cut folded its
  bump, its floor pair and its CHANGELOG into ONE release-vehicle commit. THIS cut's vehicle is SIX commits
  (merge -> bump -> floor pair -> artifact -> changelog -> handoff), because
  `scripts/bump-pipeline-floor.sh` is a self-committing single writer and the commission prescribed the
  artifact, the CHANGELOG and the handoff as their own steps. **CONSEQUENCE FOR ANY LATER LEG:** the tag
  would name the branch HEAD at tag time, NOT the version carrier; the house recipe above still identifies
  the carrier and its merge parent exactly.
- **THE v0.33.14 SLOT IS GONE.** No `v0.33.14` tag will be cut. The vehicle's content is carried by
  `v0.33.15` and later. Any plan that expects a `v0.33.14` release (a stage tree, a promote slot, a ledger
  card) is stale.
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
- **THE PUSHED TIP IS NOT TAGGED AND NOT STAGED.** Until a tag is cut and the stage runs, `origin/latest` is a
  MERGED, UNRELEASED tip: the live daemon runs `v0.33.7` and nothing in this leg changes that.

## How to verify

On the MERGED tree `/home/nea/ensemble-src-wt-cut-v03314` (branch `release/v0.33.14`):

```
cd /home/nea/ensemble-src-wt-cut-v03314
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0
.venv/bin/python -m pytest tests/unit/test_worktree_retire.py tests/unit/test_retire_stage_trees.py -q -rs -p no:cacheprovider
bash -n scripts/maintenance/retire_stage_trees.sh
```

Both pins are REQUIRED from a daemon-child shell: either sweep left at default kills live processes.

**MEASURED RESULT ON THE MERGED TREE (with the `v0.33.15` trunk content merged in): `203 passed, 1 skipped,
1 warning in 278.56s` (exit 0)** — identical to the count the leg-1 merged tree produced and to the counts the
reviewer's artifact of record recorded (84 passed / 1 skipped and 119 passed). The skip is the pre-existing
opt-in canary.

THE MEASUREMENTS (recipes, so they cannot go stale; FIXED anchors only — no moving tip):

```
# the four version sites - READ AT THE VEHICLE, not at the trunk
git show 45109e61a:daemon/__init__.py | grep -n '__version__'
git show 45109e61a:pyproject.toml    | grep -n '^version = '
git show 45109e61a:uv.lock           | sed -n '482p'
git show 45109e61a:tests/test_api.py | sed -n '231p'

# the floor pair - READ AT THE VEHICLE's floor commit, not at the trunk
git show 0e68045e3:scripts/upgrade/lib.sh | grep -n '^PIPELINE_SCRIPTS_REV='
git show 0e68045e3:daemon/tools/upgrade_tools.py | grep -n '^PIPELINE_SCRIPTS_FLOOR_COMMIT = '

# the executor-family coverage gate (the check stage.sh runs) - must be EMPTY
bash -c '. scripts/upgrade/executor_family.sh; executor_family_verify_stamp_coverage "$(pwd)" 94ca7c2ebc779d0f5f2e8c0490cfa3741586dee0'

# the migration delta that licenses ENSEMBLE_ROLLBACK_SAFE=1 - must be EMPTY
git diff --name-only v0.33.13^{} 94ca7c2eb -- daemon/migrations/versions/
git diff --name-only v0.33.13^{} v0.33.15^{} -- daemon/migrations/versions/

# the evidence artifact - byte-identical to the installed copy
sha256sum .agents/tester/RESULTS/sonic-stage-tree-compact-tag-version-parse-results.md
cmp /home/nea/agents-ensemble/.agents/tester/RESULTS/sonic-stage-tree-compact-tag-version-parse-results.md \
    .agents/tester/RESULTS/sonic-stage-tree-compact-tag-version-parse-results.md

# the release tip, by RECIPE
git log --reverse --oneline -S'0.33.14' -- daemon/__init__.py | head -1
git rev-parse $(git log --reverse --oneline -S'0.33.14' -- daemon/__init__.py | head -1 | cut -d' ' -f1)^

# the corpus count (F1) and the identity claim (F2) - both MEASURED, not asserted
grep -n 'corpus = (' -A 6 tests/unit/test_retire_stage_trees.py
```

**NOT A VERIFICATION STEP (this leg's fences forbid it):** do NOT cut the tag, do NOT run the stage, do NOT
run `retire_stage_trees.sh --apply` / `--close` or `worktree_retire.py --execute`, do NOT arm, do NOT
promote, do NOT write `.env` / DB / KV / the release dir.

## Bash-raises used

**none.** No command exceeded the 600 s bash default; the long ones were BACKGROUND processes, not blocking
bash calls: `proc-30b62431` (`uv sync`, the venv build), `proc-06c73f6e` (the two touched test files on the
leg-1 merged tree, 282.34 s) and `proc-8e5b7054` (the same two test files on the trunk-merged tree, 278.56 s).
No `git stash`, no `git add -A`, no force-push, no tag, no `--tags` push, no `git worktree remove --force`.

## Complexity self-assessment

`medium` — NOT softened. Reasons from the plan: the CONTENT fix is small (5 files, +384/-6) and was already
reviewed and tested green before the release vehicle began; the RELEASE VEHICLE is what set the band, because
it is a nine-step ritual in which each step carries a measured trap — a slot collision across five occupancy
surfaces, a floor pair that must be written by ONE single writer and must name the MERGE (never the bump), a
bumper whose changelog fold would otherwise ship a stale prior body, a CHANGELOG whose every number had to be
RE-MEASURED against this base rather than copied, and a vehicle shape that had to be reconciled with the
v0.33.13 single-commit precedent. It was NOT `high`: nothing was invented, the blast radius is the version
comparison plus a patch bump, no claim/close-gate semantics moved, no DB/KV/env/release-dir write, no tag, no
stage, no promote, and the fail-closed direction is strictly safer than the status quo. No handover was
raised; the commission proceeded at the `medium` band.

**THE RECORD-PRECISION RE-DISPATCH (max-1) — `low`, and the verdict is NOT softened.** Three prose defects and
one trunk-movement fact, all in the RECORD, none in the code: a corpus count that could not be reproduced
(21 -> 22), a literal overstatement ("AST-identical" -> "statement-identical"), a slot-occupancy sentence
that was false in the very tree it shipped in, and the trunk advancing to a `v0.33.15` cut that turned
several tree-state figures into release-scoped ones. It was NOT `medium`: no code path was touched, the
executor-family coverage and the migration delta were unchanged, the test result was RE-RUN and reproduced
(203 passed / 1 skipped), and the fix touched exactly two documentation files.
