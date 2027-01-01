# HANDOFF — v03314-comparator-fix-cut (release cut v0.33.15, stage-only, NO promote)

HANDOFF_PATH = .agents/shared/planning/sonic-team/v03314-comparator-fix-cut/HANDOFF.md
ABSOLUTE_PATH (as authored, inside the task worktree) = /home/nea/ensemble-src-wt-cut-v0.33.15/.agents/shared/planning/sonic-team/v03314-comparator-fix-cut/HANDOFF.md
DURABLE_PATH (this file is COMMITTED and ON THE TRUNK) = .agents/shared/planning/sonic-team/v03314-comparator-fix-cut/HANDOFF.md
  -> read it with:  git show origin/latest:.agents/shared/planning/sonic-team/v03314-comparator-fix-cut/HANDOFF.md
  The task worktree named above was CLOSED by this lane's Close Gate (it is a scoped resource with a stated end);
  the HANDOFF lives on in the trunk, and the verify recipe below creates its own throwaway tree.

## THE SHAS (every one of them, named)

- CUT BASE (what was merged ONTO): `origin/latest` @ `2dab552978736998df750e05215ee8ab92869143` — the trunk's
  v0.33.14 release-cut leg. RE-READ LIVE immediately before the content merge: the commission's `d9985fb48` was the
  trunk at plan-open, and the concurrent lane pushed `2dab55297` while this lane was measuring. It was merged IN
  (`--no-ff`, clean ort) as `23910c85e0de0e987cc3aac2e7d7a65734445ef4`.
- CONTENT MERGE COMMIT (M) — **THE FLOOR**: `109ccb934cdbd0a806ae529fa5e5c38129d84ae9`
  — `git merge --no-ff sonic/comparator-fix-v03315` (module commit `23a5fda8bf18a3edc0105690e50ee80537ad071f`).
  CLEAN ort merge, 2 files, +96/-11.
- BUMP COMMIT (B) — **THE TAG TARGET**: `9d6613f8fe81011e76a5635152cd93cb6f08f80b`
  — `git merge --no-ff sonic/vehicle-v03315` (the combined vehicle branch tip `2e22e0a8692a9c349077ad1ef730e75ba9c58ed6`,
  itself the merge of `sonic/vehicle-core-v03315` @ `a50b8f7092862488307226e44fc93c8b97c05f1d` and
  `sonic/changelog-v03315` @ `f35b3365fffcba4943a707c354d31a6f66e11b3d`). CLEAN ort merge, 7 files, +18/-6.
- **B^1 == M** — the tag's first parent IS the content merge: `git rev-parse v0.33.15^{commit}^1` == `109ccb934...`.
  That is what makes the shipped CHANGELOG's recipe (`the merge that introduced this content is
  git rev-parse v0.33.15^{commit}^1`) literally true.
- TAG NAME: `v0.33.15` — annotated, unsigned, tagger `giter <giter@ensemble.local>`, tagger date 2027-01-01T19:19:50Z.
  Annotated tag object `3dfa6643a875d0ba7ddb9982ebd56f83f173651f`; PEELED REF -> `9d6613f8fe81011e76a5635152cd93cb6f08f80b` (= B).
  The remote carries BOTH the annotated object and the peeled ref (`git ls-remote --tags origin`).
- MODULE BRANCHES: `sonic/comparator-fix-v03315` @ `23a5fda8b` · `sonic/vehicle-core-v03315` @ `a50b8f709` ·
  `sonic/changelog-v03315` @ `f35b3365f` · the combined vehicle branch `sonic/vehicle-v03315` @ `2e22e0a86`.
- CUT BRANCH: `feature/v0.33.15-comparator-fix-cut`.
- POST-TAG, ON THE CUT BRANCH (the tag is SPENT and UNAFFECTED by both): the trunk merge
  `e7509fe33` ("merge(origin/latest): the trunk advanced to 2da0aa423"), then this HANDOFF's own docs commit.
  Neither is a release-content commit; the tag still binds B, and `origin/latest` has since moved past it.
- STAGED RELEASE: `/home/nea/agents-ensemble/releases/v0.33.15` — `manifest.source_commit = 9d6613f8fe81011e76a5635152cd93cb6f08f80b`
  (= the tag target), `manifest.version = v0.33.15`, `manifest.binary_version = 0.33.15`, `manifest.staged_at = 2027-01-01T19:41:37Z`,
  `manifest.scripts_pin_commit = 9d6613f8f`, `manifest.pipeline_scripts_floor_commit = 109ccb934...`,
  `manifest.pipeline_scripts_rev = 109ccb934...`, `manifest.rollback_safe = true` (source `explicit`).
- THE TAG IS AT THE BUMP COMMIT — not the content merge, not a docs commit (relgotcha-03: a tag on a pre-bump commit is
  the identity trap).

## Files touched across modules

- module `comparator-fix` (merged IN at M):
  - `daemon/tools/upgrade_tools.py` (+34/-11) — the function `_version_sort_key` + its docstring + the 3-line comment
    above it (it described the old two-rank layout and would have been false after the change).
  - `tests/unit/tools/test_upgrade_tools.py` (+73/-0 — **ADDITIONS ONLY**; the existing `TestDefaultVersionPick` is
    byte-identical, so no existing assertion was edited or weakened).
- module `vehicle-core` (merged IN at B):
  - `daemon/__init__.py` (+1/-1) — version site.
  - `pyproject.toml` (+1/-1) — version site.
  - `uv.lock` (+1/-1) — version site (**ONE line**; `uv lock` / `uv sync` was NEVER run on it).
  - `tests/test_api.py` (+1/-1) — version site.
  - `daemon/tools/upgrade_tools.py` (+1/-1) — `PIPELINE_SCRIPTS_FLOOR_COMMIT` **only**.
  - `scripts/upgrade/lib.sh` (+1/-1) — `PIPELINE_SCRIPTS_REV` **only**.
- module `changelog` (merged IN at B):
  - `CHANGELOG.md` (+12/-0) — the `## [v0.33.15]` entry, placed ABOVE `## [v0.33.14]`.
- integration (this lane, the only file this lane authored):
  - `.agents/shared/planning/sonic-team/v03314-comparator-fix-cut/HANDOFF.md` (this file).

TOTAL: 8 release-content paths + this handoff = 9. No other file was touched by this cut.

## What changed

1. **THE FIX (module `comparator-fix`, landed at M).**
   `daemon/tools/upgrade_tools.py::_version_sort_key` — the key was semantic ONLY for fully-numeric dot tags; every
   other tag fell back to LEXICAL. Every release tag in this house starts with "v" (v0.33.8, v0.33.9, v0.33.11,
   v0.33.13), so they ALL landed in the lexical rank and the LEXICALLY-GREATEST won: **"v0.33.9" beat "v0.33.13"**.
   The key is now ONE shape `(rank: int, int-segments: tuple[int, ...], tag: str)` on EVERY return path — the old
   union-of-two-shapes signature is gone (it was itself a hazard once a third branch existed). Three ranks:
   **2** = plain fully-numeric dot tags, compared as a tuple of ints; **1** = "v"-prefixed fully-numeric dot tags,
   compared NUMERICALLY on the segments AFTER the "v" (the major stays: `v0.33.8` keys on `(0, 33, 8)`); **0** = the
   lexical fallback. A plain numeric tag outranks its v-prefixed sibling (`1.2.3` > `v1.2.3`), and different lengths
   compare prefix-first (`1.2` < `1.2.0` < `1.2.10`). The docstring was rewritten to describe the new behaviour truthfully.
   **Measured key ordering** (printed from the merged tree, `daemon.tools.upgrade_tools.__file__` resolved under the
   worktree): `v0.33.8 -> (1, (0, 33, 8), 'v0.33.8')` · `v0.33.9 -> (1, (0, 33, 9), 'v0.33.9')` ·
   `v0.33.11 -> (1, (0, 33, 11), 'v0.33.11')` · `v0.33.13 -> (1, (0, 33, 13), 'v0.33.13')` ·
   `v0.33.14 -> (1, (0, 33, 14), 'v0.33.14')` · `1.2.9 -> (2, (1, 2, 9), '1.2.9')` · `1.2.10 -> (2, (1, 2, 10), '1.2.10')` ·
   `1.2.3 -> (2, (1, 2, 3), '1.2.3')` · `v1.2.3 -> (1, (1, 2, 3), 'v1.2.3')` · `1.2.3-rc1 -> (0, (), '1.2.3-rc1')` ·
   `1.2 -> (2, (1, 2), '1.2')` · `1.2.0 -> (2, (1, 2, 0), '1.2.0')` · `alpha -> (0, (), 'alpha')` ·
   `aardvark -> (0, (), 'aardvark')`. `sorted([v0.33.8, v0.33.9, v0.33.11, v0.33.13, v0.33.14])` ==
   `['v0.33.8', 'v0.33.9', 'v0.33.11', 'v0.33.13', 'v0.33.14']`, and `max(house_tags, key=_version_sort_key)` ==
   `v0.33.14` — the NEWEST wins, which is the case that was broken.
   New test class `TestVersionSortKeyVPrefix` (9 tests) at `tests/unit/tools/test_upgrade_tools.py:5410-5480`, between
   the untouched `TestDefaultVersionPick` and `TestRefusalTaxonomy`.
   **WHY IT MATTERS:** the promote tool's Empress-basis target rule is "the newest staged-not-current release ONLY"
   (`max(staged_versions, key=_version_sort_key)` at `daemon/tools/upgrade_tools.py:2699` and `:4239`), and its
   explicit-target refusal (`empress-lovely-care-explicit-target-refused`) claims "no autonomous downgrade". With the
   old key the rule could only ever name the lexically-greatest v-prefixed tag — so once v0.33.13 was live, the
   lexically-greatest was "v0.33.9", i.e. OLDER than live: **the rule could AUTHORISE A DOWNGRADE**. That is the hazard
   this release closes.
2. **THE RELEASE VEHICLE (modules `vehicle-core` + `changelog`, landed at B).**
   Four version sites `0.33.14 -> 0.33.15` (`daemon/__init__.py:3`, `pyproject.toml:3`, `uv.lock:482`,
   `tests/test_api.py:231` — all four agree, MEASURED by grep at the merged tree), and the FLOOR PAIR re-pinned
   TOGETHER to the SAME sha — the merge commit that INTRODUCED this content, `109ccb934cdbd0a806ae529fa5e5c38129d84ae9`:
   `daemon/tools/upgrade_tools.py:5600` `PIPELINE_SCRIPTS_FLOOR_COMMIT` and `scripts/upgrade/lib.sh:108`
   `PIPELINE_SCRIPTS_REV` are EQUAL to each other (as lib.sh's own gate compares them) and that sha IS an ancestor of
   the release commit (`git merge-base --is-ancestor 109ccb934... HEAD` exits 0). Plus the new `## [v0.33.15]`
   CHANGELOG entry.
3. **THE SLOT — 0.33.15, DERIVED LIVE, NOT ASSUMED.**
   **0.33.14 WAS NOT FREE.** It was HELD by a live concurrent release-cut lane (project 83da04de): its branch
   `release/v0.33.14` @ `142c263e5` carried all four version sites at 0.33.14, and it pushed to `origin/latest` as
   `2dab55297` (tagged nowhere, staged nowhere). At the moment of derivation `git ls-remote --tags origin` showed
   only `v0.33.11` and `v0.33.13`, and NO `v0.33.14` tag existed — but the SLOT was held by a live lane, which is
   exactly the case the house rule names: *"A slot another lane holds is not free, and a gap in the line is cheaper
   than a collision."* This cut therefore took the next free slot, **0.33.15** (measured free across three surfaces:
   no tag, no branch, no worktree). Also held: `v0.33.10` (the grep-honesty lane), `v0.33.11` and `v0.33.13`
   (TAGGED AND STAGED — a pushed tag is NEVER re-cut).
4. **THE MEASURED RANGE.** Trunk tip `2dab55297` -> the tag target `9d6613f8f`: **8 files changed, +114/-17**. Of that,
   the CONTENT delta ALONE (trunk tip -> M) is **2 files, +96/-11** (`daemon/tools/upgrade_tools.py` +34/-11,
   `tests/unit/tools/test_upgrade_tools.py` +73/-0), and the VEHICLE delta (M -> B) is **7 files, +18/-6**.
   Recipe: `git diff --shortstat 2dab55297..v0.33.15^{}` and `git diff --shortstat 2dab55297..v0.33.15^{}^1`.
   **A RECIPE CANNOT GO STALE; A VALUE CAN.**
5. **THE MIGRATION DELTA IS EMPTY** — 0 files under `daemon/migrations/versions/` between the `v0.33.13` tag peel
   (`892cef08c`) and the tag target (`9d6613f8f`), MEASURED before the stage. The explicit `ENSEMBLE_ROLLBACK_SAFE=1`
   adjudication at stage is therefore sanctioned, and it was taken as a PER-INVOCATION guard var, never as an env write.
6. **THE PIN ADVANCE IS A STAGE-TIME ACTION, NOT A COMMIT.** The stage advanced the scripts pin
   `T_old=892cef08c -> T_new=9d6613f8f` in `/home/nea/ensemble-src-wt-scripts-pin` (a separate worktree). The tagged
   bump commit contains NO pin-advance change — verified before the tag was cut: `git diff B^1 B -- scripts/upgrade/lib.sh
   daemon/tools/upgrade_tools.py` shows ONLY the two floor-constant lines, and the whole commit is exactly the 7
   release-vehicle files.
7. **THE STAGE'S OWN GATES, VERBATIM.** `floor validated: PIPELINE_SCRIPTS_FLOOR_COMMIT=109ccb934... is an ancestor of
   the built tree (T6.15)` · `stamp validated: PIPELINE_SCRIPTS_REV=109ccb934... is a resolvable commit sha == the floor
   (W-2/T6.4/D6-8)` · `stamp coverage validated: ... contains every shipped executor-family path` ·
   `staged release v0.33.15 ... (rollback_safe=true source=explicit=true ...) — NO flip performed (promote.sh owns current)`.

## What is UNTESTED

- **The end-to-end upgrade-arm path through `system_upgrade` with real v-prefixed staged releases is NOT exercised.**
  No such harness test exists; the pick itself is proven at UNIT level (the call-site `max()` test) and the module
  states this explicitly. Whether the armed ceremony would now name the newest v-prefixed release was NOT run.
- **THE THREE PRE-EXISTING REDS were NOT diagnosed by this lane.** On the merged tree
  `tests/unit/tools/test_upgrade_tools.py` is **3 failed / 276 passed / 0 skipped / 0 errors**; on a CLEAN base worktree
  at the trunk base `2dab55297` the SAME file is **3 failed / 267 passed** — the same three node ids, so this merge
  introduced ZERO new reds (267 + 9 new = 276). The three: `TestArmPreflightDbPreflight::test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks`,
  `TestArmPreflightStopScriptSibling::test_passes_present_executable_sibling_arms`,
  `TestScriptsPinSelfAdvance::test_ac_d4_3_non_git_pin_is_never_eligible`. None touches `_version_sort_key`.
  The changelog module additionally diagnosed that TWO of the three are LOCATION-DEPENDENT (they assert that a
  non-git scripts dir must ARM, so they go red whenever the suite's scratch dir sits INSIDE a git repository; the same
  base tree run outside one is 1 failed / 269 passed). The THIRD is red in every location and remains UNDIAGNOSED.
- **The full repository test suite was NOT run at this release.** What ran on the merged tree is
  `tests/unit/tools/test_upgrade_tools.py` (276 passed / 3 pre-existing failed) and `tests/test_api.py::test_health_check`
  (1 passed — the version-asserting test, which is therefore an EXECUTABLE gate on the bump). `tests/test_api.py` as a
  whole is 11 failed / 36 passed, all pre-existing and unrelated (instances/projects, not the version).
- **The mutant proof was measured by the comparator-fix module, not re-run by this lane.** Reverting the "v"-stripping
  in a scratch copy of the tree turned **4 of the 9 new tests RED** (the chain, the rc case, the non-numeric fallback,
  and the call-site max); the whole file under the mutant was 7 failed / 272 passed; the scratch copy was restored
  byte-identically (sha256 `e930106e70bb0d88d8e57bd5afad2685f81e17c8babf93ea0f8a5464571b014f`).
- **Nothing was promoted and the daemon was NOT restarted.** `releases/current` still points at `v0.33.7`; the staged
  v0.33.15 payload is INERT until the operator's promote.
- **The FE artifact is byte-identical to v0.33.13's** (`artifact_sha256 3b56cfba...` in both) — the frontend source did
  not change in this release. Expected; noted so it is not later read as a stale-artifact defect.
- **The `wt.claim.stage-0.33.15` row's `head_sha` was written at tree creation** (`9d6613f8f`, the tree's HEAD) and is
  NOT refreshed by this lane — the house rule is that the row is never silently refreshed.

## Known risks

- **THE TAG IS SPENT.** `v0.33.15` is pushed (annotated object `3dfa6643`, peel `9d6613f8f`). If the promote ceremony
  rejects it, the remedy is a NEW slot (v0.33.16+) — never a re-cut of a pushed tag.
- **`origin/latest` HAS ALREADY MOVED PAST THE TAG TARGET** (it is now past `2da0aa423`). That is the house pattern
  (the v0.33.11 precedent: its tag is at `ba0241473` and the trunk moved on since). The STAGED PAYLOAD's `source_commit`
  is the tag target and the promote does NOT require `origin/latest == <staged source_commit>`. **A RE-STAGE OF
  v0.33.15 WOULD NOW REFUSE `non-tip-tree`** — that is the expected tag-drift path, and `--allow-stale-stage` must NOT
  be reached for: the remedy is a NEW slot, never a re-cut of a pushed tag.
- **THE VEHICLE WAS BUILT ACROSS TWO PARALLEL MODULES, SO B IS TWO MERGES ABOVE THE MODULE COMMITS.** The release chain
  is B (tag target) -> `sonic/vehicle-v03315` tip `2e22e0a86` -> (`1f706fcea` vehicle-core | `2e22e0a86` changelog) ->
  the two module commits -> M (content merge) -> the module commit -> the trunk merge -> the trunk tip at M's base.
  **B^1 == M** is what the CHANGELOG's recipe depends on, and it holds. A reader who expects the template's
  single-vehicle-module shape will find one extra merge level; the recipes in `How to verify` are written against the
  TAG, so they do not go stale.
- **THE COMPETITOR LANE'S OWN v0.33.14 SLOT WAS SKIPPED, NOT CLAIMED BY A TAG.** The v0.33.14 lane's vehicle and its
  CHANGELOG entry ride on the trunk as a SKIPPED slot's release vehicle — there is NO `v0.33.14` tag and there never
  will be one. Its content rides in v0.33.15 (this release) and later.
- **THE DOCSTRING NAMES THIS RELEASE** (`v0.33.15:` inside `_version_sort_key`'s docstring). It is factual today and
  will age; it is not a behaviour, and it is called out here rather than left to be rediscovered.
- **THE COMPARATOR CRASHES ON EXOTIC DIGIT SEGMENTS — CORRECTED IN v0.33.16, AND THE CLAIM THIS ENTRY USED TO MAKE
  WAS OVER-BROAD.** `str.isdigit()` is true for characters `int()` rejects (e.g. superscripts), so such a tag raises.
  **CORRECTION (reviewer finding F2, 2027-01-01, fixed in the v0.33.16 corrective cut): this entry previously claimed
  the crash was "PRE-EXISTING in the base, unchanged by this cut". That was TRUE ONLY FOR PLAIN numeric tags** —
  `0.33.²` raised in the base too, and still does. **It WAS FALSE FOR v-PREFIXED TAGS:** the BASE never converted them
  (its first segment `"v0"` fails `isdigit`, so `v0.33.²` fell to the lexical rank 0 unconverted and returned
  `(0, ('v0.33.²',))`), while **v0.33.15's v-branch CONVERTED every `isdigit()`-true segment** — so under v0.33.15
  `v0.33.²` raises `ValueError: invalid literal for int() with base 10: '²'`, a NEW crash surface this cut introduced.
  The reviewer found the path REACHABLE: the two call sites (`daemon/tools/upgrade_tools.py:2699` and `:4239`) take
  `max(staged_versions, key=_version_sort_key)` over release-DIRECTORY names, and no name-validation gate sits between
  the listing and that `max()`. **v0.33.16 CLOSES IT:** the v-branch now parses with `isdecimal()` (true only for code
  points `int()` accepts), so a v-prefixed tag whose segments are not all int()-parseable returns the rank-0 lexical key
  `(0, (), tag)` instead of raising, and a regression test pins it. **THE PLAIN BRANCH'S CRASH ON `0.33.²` REMAINS
  PRE-EXISTING AND DELIBERATELY UNCHANGED** — a NAMED RESIDUAL for a future commission, out of the v0.33.16 scope
  (changing it would alter public behaviour for plain exotic tags, which the base also raised on).
- **LEADING ZEROS WITHIN A RANK NOW RESOLVE BY THE TAG TIE-BREAKER** (e.g. `v01.2`). Deterministic, but new vs the base.
- **`v1` IS NOW RANK 1 NUMERIC** (the base ranked it lexically). No existing assertion covers it.
- **DISK WAS AT 91% USED** (22.4 GB free measured at stage entry). The stage's 12 GiB headroom gate PASSED.
- **`stage.sh` REWROTE THE LIVE INSTALL'S `/home/nea/agents-ensemble/.env`** (mtime 2027-01-01T19:42:19Z) to stage the
  `ENSEMBLE_SELF_ENV=live` marker. That is `stage.sh`'s OWN documented behaviour (D-FA2.3: the marker lives in
  `INSTALL_DIR/.env`, NEVER inside the release dir) and is what the v0.33.13 stage did too. **This lane wrote NO env key
  and NO DB setting by hand** — the two guard vars (`ENSEMBLE_UPGRADE_LIVE=1`, `ENSEMBLE_ROLLBACK_SAFE=1`) were
  PER-INVOCATION env vars on the stage command line, not writes.
- **THE STAGE TREE REMAINS** at `/home/nea/ensemble-src-wt-stage-v0.33.15` (detached at the tag, clean, carrying its own
  real-directory `.venv`). It is a release-stage tree: it is closed by the CEREMONY LANE after the promote, NOT by this
  lane's Close Gate.
- **A PRE-EXISTING STALE STAGING DIR** `/home/nea/agents-ensemble/releases/.staging.v0.32.53.2708416` (dated
  2026-12-11) is present. It is NOT this lane's (this lane's own staging dir `.staging.v0.33.15.326225` was cleaned up by
  the stage). It was NOT touched — retire-not-delete.

## How to verify

Every command below is runnable on the MERGED tree. **The shas are derived FROM THE TAG** (immutable, already spent),
never positionally — the trunk moved after the stage, so HEAD/HEAD^ are no longer the release chain.
**A RECIPE CANNOT GO STALE; A VALUE CAN.**

```
# MAKE A THROWAWAY TREE AT THE TAG. The task worktree is closed (the Close Gate removes it),
# so the recipe creates its own. Every command below runs inside it.
git worktree add --detach /tmp/wt-verify-v03315 v0.33.15^{commit}
cd /tmp/wt-verify-v03315

# 0. the shas - derived FROM THE TAG (immutable, and already spent), never positionally:
git rev-parse v0.33.15^{commit}        # 9d6613f8f = the bump commit = THE TAG TARGET
git rev-parse v0.33.15^{commit}^1      # 109ccb934 = the content merge commit (M) = THE FLOOR
git rev-parse v0.33.15^{commit}^2      # 2e22e0a86 = the combined vehicle branch tip
git log --oneline -1 origin/latest     # the current trunk tip (a LATER lane's docs commits)

# 1. the tag: annotated object AND peeled ref, and the tag target IS the bump commit
git ls-remote --tags origin refs/tags/v0.33.15 refs/tags/v0.33.15^{}
git cat-file -t v0.33.15               # -> tag  (annotated, not lightweight)

# 2. the four version sites agree
grep -n '__version__' daemon/__init__.py   # 0.33.15
grep -n '^version' pyproject.toml          # 0.33.15
sed -n '482p' uv.lock                      # 0.33.15
sed -n '231p' tests/test_api.py            # 0.33.15

# 3. the floor pair agrees, is EQUAL to each other, and points at the content merge commit
grep -n '^PIPELINE_SCRIPTS_FLOOR_COMMIT' daemon/tools/upgrade_tools.py   # 109ccb934...
grep -n '^PIPELINE_SCRIPTS_REV=' scripts/upgrade/lib.sh                  # 109ccb934...
git merge-base --is-ancestor 109ccb934cdbd0a806ae529fa5e5c38129d84ae9 v0.33.15^{commit} && echo ANCESTOR-OK

# 4. the FIX - the exact new key ordering, printed from THIS tree
cd /tmp/wt-verify-v03315 && PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 \
  /home/nea/ensemble-src/.venv/bin/python -c "
from daemon.tools import upgrade_tools as ut
K = ut._version_sort_key
print(ut.__file__)
for t in ['v0.33.8','v0.33.9','v0.33.11','v0.33.13','v0.33.14','1.2.9','1.2.10','1.2.3','1.2.3-rc1','v1.2.3','1.2','1.2.0']:
    print('%-12s -> %r' % (t, K(t)))
print('sorted:', sorted(['v0.33.8','v0.33.9','v0.33.11','v0.33.13','v0.33.14'], key=K))
print('max    :', max(['v0.33.8','v0.33.9','v0.33.11','v0.33.13','v0.33.14'], key=K))
"
#   -> the house tags sort numerically (v0.33.14 is the greatest), the plain-numeric cases
#      keep rank 2, and every key is a 3-tuple of the SAME shape.

# 5. THE TESTS - the module's file, and the version-asserting API test
cd /tmp/wt-verify-v03315 && PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 \
  /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/tools/test_upgrade_tools.py \
  tests/test_api.py::test_health_check -q -p no:cacheprovider
#   -> 3 failed, 277 passed  (the 3 are the PRE-EXISTING base reds, listed below; 276 of the
#      277 are this file, 1 is test_health_check)

# 5b. the 3 PRE-EXISTING base reds REPRODUCE on a clean base worktree (so they are NOT this cut's)
git worktree add --detach /tmp/wt-base-v03315 2dab552978736998df750e05215ee8ab92869143
cd /tmp/wt-base-v03315 && PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 \
  /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/tools/test_upgrade_tools.py -q -p no:cacheprovider
#   -> 3 failed, 267 passed  (the SAME three nodes)
cd /home/nea/ensemble-src && git worktree remove /tmp/wt-base-v03315
#   the three node ids:
#     tests/unit/tools/test_upgrade_tools.py::TestArmPreflightDbPreflight::test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks
#     tests/unit/tools/test_upgrade_tools.py::TestArmPreflightStopScriptSibling::test_passes_present_executable_sibling_arms
#     tests/unit/tools/test_upgrade_tools.py::TestScriptsPinSelfAdvance::test_ac_d4_3_non_git_pin_is_never_eligible

# 6. the CONTENT delta alone, and the whole release delta
git diff --shortstat 2dab552978736998df750e05215ee8ab92869143..v0.33.15^{commit}^1   # 2 files, +96/-11
git diff --shortstat 2dab552978736998df750e05215ee8ab92869143..v0.33.15^{commit}     # 8 files, +114/-17

# 7. the migration delta that sanctions ENSEMBLE_ROLLBACK_SAFE=1
git diff --name-only 892cef08cb82504a1f0bcaa23ffc5b4b870f272c..v0.33.15^{commit} -- daemon/migrations/versions/ | wc -l   # 0

# 8. the STAGED release (stage-only; NO flip)
python3 -c "import json;m=json.load(open('/home/nea/agents-ensemble/releases/v0.33.15/manifest.json'));print(m['version'],m['binary_version'],m['source_commit'],m['scripts_pin_commit'],m['pipeline_scripts_floor_commit'],m['pipeline_scripts_rev'],m['rollback_safe'],m['staged_at'])"
ls -l /home/nea/agents-ensemble/releases/current      # STILL v0.33.7 - the promote owns the flip
# the two provenance sidecars (manifest.stage_provenance):
#   BE: git_head 9d6613f8f  git_dirty false  build_tool "pyinstaller:ensemble.spec"
#       build_at 2027-01-01T19:39:21Z  artifact_sha256 365fb666d1de5d946859791c9e670fc2c0f1ae0ad08839720bc8311c61b59f81
#   FE: git_head 9d6613f8f  git_dirty false  build_tool "npm run build:frontend"
#       build_at 2027-01-01T19:23:33Z  artifact_sha256 3b56cfba7c30d7b3adb9d870a3f9a0a4491a0ee3151f12a59276d33959c6a071
# the 4-way binary provenance (release copy / sidecar / tree dist copy / manifest.binary_sha256) is IDENTICAL:
#   365fb666d1de5d946859791c9e670fc2c0f1ae0ad08839720bc8311c61b59f81

# 9. the protected staged releases are UNCHANGED (byte-identical to the pre-stage baseline)
cd /home/nea/agents-ensemble/releases && for v in v0.33.8 v0.33.9 v0.33.11 v0.33.13; do
  printf '%-10s %s %s %s\n' "$v" "$(sha256sum $v/manifest.json | cut -c1-16)" "$(du -sb $v | cut -f1)" "$(find $v -type f | wc -l)"; done
#   v0.33.8    0a943cb77ef92862 174611013 5592
#   v0.33.9    c72133fc48d47b18 174588928 5592
#   v0.33.11   a6f6e4833ab0d348 174581255 5592
#   v0.33.13   6ee53ffa6674f7b3 174603345 5592
readlink -f /home/nea/agents-ensemble/releases/current    # v0.33.7

# 10. close the throwaway verify tree (and the base tree from 5b, if still present)
cd /home/nea/ensemble-src && git worktree remove /tmp/wt-verify-v03315
```

## Bash-raises used

**none.** No bash command was issued with a raised bound and no raise was requested from sonic-leader. The long legs
ran as BACKGROUND PROC processes with explicit `timeout` wrappers (the prescribed path for long work, not a blocking
bash call): `uv sync --frozen` in the stage tree (900 s), the frontend build `scripts/upgrade/_build_frontend.sh`
(1700 s), and the stage `scripts/upgrade/stage.sh live` incl. the PyInstaller build (1700 s). Every blocking bash call
stayed far under the default 600 s bound (the longest were the pytest runs at ~50 s and ~69 s).

## Complexity self-assessment

**medium** — the depth of the change, not the number of paths, set the band. The code delta is ONE function body plus
its docstring (a three-rank comparator normalised to a single tuple shape); the test delta is ONE new focused class
(9 tests) plus a MEASURED mutant proof; the release vehicle is four version sites, the floor pair and one CHANGELOG
entry, every one of them a one-line mechanical edit; and the ceremony (tag, push in the load-bearing order, stage,
close gate) was templated with enumerated gates and every refusal documented. The one real coupling — the floor pair
cannot be pinned until the content merge exists — was handled by a PHASE BOUNDARY (the vehicle modules were based at M
and merged in a second wave) rather than by a guess. No handover was raised; the plan was assessed MEDIUM before any
dispatch and proceeded normally. **The commission named MEDIUM and the sonic lane is sanctioned for it.**
Handover suggestion: none. The slot was NOT 0.33.14: it was HELD by a live concurrent lane, so this cut took 0.33.15.
