# HANDOFF — v03316-comparator-guard-cut (release cut v0.33.16, the CORRECTIVE cut, stage-only, NO promote)

HANDOFF_PATH = .agents/shared/planning/sonic-team/v03316-comparator-guard-cut/HANDOFF.md
ABSOLUTE_PATH (as authored, inside the task worktree) = /home/nea/ensemble-src-wt-cut-v0.33.16/.agents/shared/planning/sonic-team/v03316-comparator-guard-cut/HANDOFF.md
DURABLE_PATH (this file is COMMITTED and ON THE TRUNK) = .agents/shared/planning/sonic-team/v03316-comparator-guard-cut/HANDOFF.md
  -> read it with:  git show origin/latest:.agents/shared/planning/sonic-team/v03316-comparator-guard-cut/HANDOFF.md
  The task worktree named above is CLOSED by this lane's Close Gate (a scoped resource with a stated end);
  the HANDOFF lives on in the trunk, and the verify recipe below creates its own throwaway tree.

## THE SHAS (every one of them, named)

- CUT BASE (what was built ONTO): `origin/latest` @ `645525fbbed52fe4ea0f1500f6cd7c84b66ba554` — RE-READ LIVE; the
  trunk moved twice under this lane (the v0.33.14 lane merged the v0.33.15 cut in as `7abbb3402`, and the tester landed
  the compact-tag re-verify artefact as `645525fbb`).
- DOCS COMMIT (D) — the **v0.33.15 HANDOFF's in-place CORRECTION** (the commission's F2(ii)):
  `c6cae6f58be7b4b0b96a731e59f294f35c0a1ef7`. It corrects the v0.33.15 handoff's Known-risks entry, which asserted the
  exotic-digit crash was "PRE-EXISTING in the base, unchanged by this cut" — true ONLY for PLAIN numeric tags, FALSE for
  v-prefixed ones. It also versions the reviewer's RESULTS artefact. **It touches NO release-content path** (the v0.33.15
  tag is SPENT and its staged payload must equal the tag target).
- CONTENT MERGE COMMIT (M) — **THE FLOOR**: `f4f9a50a8e83cb8edd53828ad6ed4cbff028528e`
  — `git merge --no-ff sonic/comparator-guard-v03316` (module commit `787c87e808375fe10c16837eb9223ee72257f120`).
  CLEAN ort merge, 4 files, +103/-7 (2 code files +77 lines of the 2 docs files).
- BUMP COMMIT (B) — **THE TAG TARGET**: `ac08df3c58fee19d83034cc16decb01214c64125`
  — `git merge --no-ff sonic/vehicle-v03316` (the combined vehicle branch tip `a2462ffee869b1ec4e1f4d9b0e3d1f6f2b4c8e4a`,
  itself the merge of `sonic/vehicle-core-v03316` @ `2b11d72b04ce63623bda7213b20efb7cbdd4ae1b` and
  `sonic/changelog-v03316` @ `b64a94c7cf82bdc30bf6edc3a009c97f3fe968f9`). CLEAN ort merge, 7 files, +20/-6.
- **B^1 == M** — the tag's first parent IS the content merge: `git rev-parse v0.33.16^{commit}^1` ==
  `f4f9a50a8...`. That is what makes the shipped CHANGELOG's recipe (`the merge that introduced this content is
  git rev-parse v0.33.16^{commit}^1`) literally true.
- TAG NAME: `v0.33.16` — annotated, unsigned, tagger `giter <giter@ensemble.local>`, tagger date 2027-01-01T21:10:41Z.
  Annotated tag object `e61167010a000bba7bbeebb7a8176b801c4198ee`; PEELED REF -> `ac08df3c58fee19d83034cc16decb01214c64125` (= B).
  The remote carries BOTH the annotated object and the peeled ref.
- MODULE BRANCHES: `sonic/comparator-guard-v03316` @ `787c87e80` · `sonic/vehicle-core-v03316` @ `2b11d72b0` ·
  `sonic/changelog-v03316` @ `b64a94c7c` (TWO commits: `1edcf9395` the entry, then `b64a94c7c` the THE SLOT
  re-phrase) · the combined `sonic/vehicle-v03316`.
- CUT BRANCH: `feature/v0.33.16-comparator-guard-cut`.
- STAGED RELEASE: `/home/nea/agents-ensemble/releases/v0.33.16` — `manifest.source_commit = ac08df3c58fee19d83034cc16decb01214c64125`
  (= the tag target), `manifest.version = v0.33.16`, `manifest.binary_version = 0.33.16`, `manifest.staged_at = 2027-01-01T21:23:12Z`,
  `manifest.scripts_pin_commit = ac08df3c5`, `manifest.pipeline_scripts_floor_commit = f4f9a50a8...`,
  `manifest.pipeline_scripts_rev = f4f9a50a8...`, `manifest.rollback_safe = true` (source `explicit`),
  `manifest.binary_sha256 = 9cc55e3f0e011c3c1cac5417bd63949b1ece2f8d8af5c0f7a2ea83a99b498d84`.
- **v0.33.15 IS UNTOUCHED**: its tag still binds `9d6613f8f` (object `3dfa6643`), its staged payload is byte-identical
  (`910a5659bb9d26ad` / 174604027 B / 5592 files), and its stage tree `/home/nea/ensemble-src-wt-stage-v0.33.15` is LEFT OPEN.
  It was NOT re-staged, evicted, retired or deleted.

## Files touched across modules

- module `comparator-guard` (merged IN at M):
  - `daemon/tools/upgrade_tools.py` (+3/-3) — the v-branch's segment test, the 3-line comment above the function, the
    docstring's rank-1 wording. **The PLAIN branch is byte-unchanged.**
  - `tests/unit/tools/test_upgrade_tools.py` (+23/-1) — the new regression test + the F4 citation fix. **`TestDefaultVersionPick`
    is BYTE-IDENTICAL** (sha256 `feab5adf8908109e00cccf171152a3efe43f83c58658fa8c929b664ba282674e` over lines 5359-5407
    in the base AND in this tree — the reviewer's cited value, reproduced).**
- docs (D, merged IN at M's first parent):
  - `.agents/shared/planning/sonic-team/v03314-comparator-fix-cut/HANDOFF.md` (+15/-3) — the v0.33.15 handoff's
    Known-risks correction (F2(ii)).
  - `.agents/reviewer/RESULTS/sonic-v03314-comparator-fix-cut-review.md` (+62/-0) — the v0.33.15 REVIEW verdict,
    versioned as a durable artefact of record. **Copied BYTE-IDENTICALLY from the canonical checkout:
    source sha256 `dd81d6e1525be9ac9c7d88faa4c6aab58561bc032af523335eb646f17852b469` == the copy's sha256, and
    `cmp` reports them IDENTICAL.** The copy in the canonical checkout is LEFT UNTRACKED and in place — it is not ours
    to remove.
- module `vehicle-core` (merged IN at B):
  - `daemon/__init__.py` (+1/-1) · `pyproject.toml` (+1/-1) · `uv.lock` (+1/-1 — **ONE line**; `uv lock`/`uv sync` was
    NEVER run) · `tests/test_api.py` (+1/-1) — the four version sites.
  - `daemon/tools/upgrade_tools.py` (+1/-1) — `PIPELINE_SCRIPTS_FLOOR_COMMIT` **only**.
  - `scripts/upgrade/lib.sh` (+1/-1) — `PIPELINE_SCRIPTS_REV` **only**.
- module `changelog` (merged IN at B):
  - `CHANGELOG.md` (+14/-0) — the `## [v0.33.16]` entry, placed ABOVE `## [v0.33.15]`. A SINGLE hunk (`@@ -8,0 +9,14 @@`),
    ZERO deletions, no other line of the file touched.
- integration (this lane, the only file this lane authored):
  - `.agents/shared/planning/sonic-team/v03316-comparator-guard-cut/HANDOFF.md` (this file).

TOTAL: 10 release-content paths + this handoff = 11. No other file was touched by this cut.

## What changed

1. **THE FIX (module `comparator-guard`, landed at M) — the v-branch now FAILS CLOSED.**
   `daemon/tools/upgrade_tools.py::_version_sort_key` — the v0.33.15 key converted every `isdigit()`-true segment, and
   `str.isdigit()` is true for **128 code points `int()` REJECTS** (superscripts, Ethiopic digits, ...), so a v-prefixed
   tag carrying one RAISED `ValueError: invalid literal for int() with base 10: '²'` where the BASE returned a rank-0
   key (the base never converted v-tags: its first segment `"v0"` fails `isdigit`). The v-branch now parses with
   **`isdecimal()`** — true only for the code points `int()` accepts — so such a tag returns the **rank-0 lexical key
   `(0, (), tag)`** instead of raising. The key's SHAPE is unchanged on every return path; only the parse is fail-closed.
   **THE SCOPE BOUNDARY IS EXPLICIT: the PLAIN branch's `isdigit()` is UNCHANGED** — its crash on `0.33.²` is
   PRE-EXISTING (the base raises too) and is a NAMED RESIDUAL for a future commission, not a defect this cut introduced.
   **Measured key ordering (printed from the TAGGED tree):** `v0.33.8 -> (1, (0, 33, 8), 'v0.33.8')` ·
   `v0.33.9 -> (1, (0, 33, 9), 'v0.33.9')` · `v0.33.11 -> (1, (0, 33, 11), 'v0.33.11')` ·
   `v0.33.13 -> (1, (0, 33, 13), 'v0.33.13')` · `v0.33.14 -> (1, (0, 33, 14), 'v0.33.14')` ·
   `v0.33.15 -> (1, (0, 33, 15), 'v0.33.15')` · `v0.33.16 -> (1, (0, 33, 16), 'v0.33.16')` ·
   `1.2.9 -> (2, (1, 2, 9), '1.2.9')` · `1.2.10 -> (2, (1, 2, 10), '1.2.10')` · `1.2.3 -> (2, (1, 2, 3), '1.2.3')` ·
   `v1.2.3 -> (1, (1, 2, 3), 'v1.2.3')` · `v1.2.9 -> (1, (1, 2, 9), 'v1.2.9')` · `1.2.3-rc1 -> (0, (), '1.2.3-rc1')` ·
   `v0.33.² -> (0, (), 'v0.33.²')` (NO RAISE) · `0.33.² -> ValueError` (the plain branch, the named residual).
   `max` over the house set (v0.33.8/9/11/13/14/15/16) == **v0.33.16**, and every key is a 3-tuple of ONE shape.
   **The reviewer found the crash REACHABLE** — the call sites (`:2699`, `:4239`) take
   `max(staged_versions, key=_version_sort_key)` over release-DIRECTORY names, with no name-validation gate between the
   listing and that `max()`.
2. **THE DISCLOSURE CORRECTIONS (F2/F3/F4/F5), all carried in this cut.**
   (F2) The `## [v0.33.15]` entry's sentence **"Public behaviour for every existing input is unchanged" is OVER-BROAD** —
   it held for every input the base and v0.33.15 treated identically, but it is FALSE for a v-prefixed tag carrying a
   non-decimal digit: v0.33.15 RAISED where the base returned a rank-0 key, i.e. v0.33.15 DID change public behaviour for
   that input class, by making it worse. **v0.33.16 closes it**, and the v0.33.16 CHANGELOG entry says so plainly; the
   v0.33.15 entry is inside a SPENT tag's payload and is NOT edited in place.
   (F2-ii) The **v0.33.15 HANDOFF**'s Known-risks entry is corrected IN PLACE by commit `c6cae6f58` (a docs commit, no
   release-content path).
   (F3) The v0.33.15 entry's slot paragraph says "no tag (`git ls-remote --tags origin` shows no `v0.33.15`)" — TRUE at
   DERIVATION time, FALSE as SHIPPED. It is inside the spent payload and is NOT edited; the v0.33.16 entry carries the
   correction AND does not repeat the defect (its own slot paragraph is explicitly anchored to "AT DERIVATION TIME").
   (F4) The stale call-site citation in the test file (`:2687`/`:4227` -> `:2699`/`:4239`) is corrected in the new tree;
   the v0.33.15 payload keeps the stale citation.
   (F5) The 3-line comment above the function no longer claims a rank-0 `(tag,)` payload (rank 0 returns `(0, (), tag)`).
   (F6) The post-tag merge commits on the v0.33.15 cut's tip are disclosed — the house pattern, touching no
   release-content path.
3. **THE RELEASE VEHICLE (modules `vehicle-core` + `changelog`, landed at B).**
   Four version sites `0.33.15 -> 0.33.16` (`daemon/__init__.py:3`, `pyproject.toml:3`, `uv.lock:482`,
   `tests/test_api.py:231` — all four agree, MEASURED by grep at the merged tree), and the FLOOR PAIR re-pinned TOGETHER
   to the SAME sha — the merge commit that INTRODUCED this content, `f4f9a50a8e83cb8edd53828ad6ed4cbff028528e`:
   `daemon/tools/upgrade_tools.py:5600` `PIPELINE_SCRIPTS_FLOOR_COMMIT` and `scripts/upgrade/lib.sh:108`
   `PIPELINE_SCRIPTS_REV` are EQUAL to each other (as lib.sh's own gate compares them) and that sha IS an ancestor of the
   release commit. The house's own floor-stamp pack passes **48/48** on the live tree, and the REAL stage-time gate
   functions (`_pipeline_scripts_floor_verdict`, `_pipeline_scripts_stamp_verdict`) both return **rc=0 with EMPTY refusal
   output**. Plus the new `## [v0.33.16]` CHANGELOG entry.
4. **THE SLOT — 0.33.16, DERIVED LIVE, NOT ASSUMED.**
   **0.33.15 is TAGGED AND STAGED** (`refs/tags/v0.33.15` object `3dfa6643`, peel `9d6613f8f`) — a pushed tag is NEVER
   re-cut. **0.33.14 was a concurrent lane's SKIPPED slot** (its vehicle rides the trunk with NO tag and never will have
   one). **0.33.16 was FREE at derivation time** across no-tag/no-branch/no-worktree — and it is STILL free of any
   competing claim. House rule, verbatim from the trunk's own CHANGELOG: *"A slot another lane holds is not free, and a
   gap in the line is cheaper than a collision."*
5. **THE MEASURED RANGE.** Trunk tip `645525fb` -> the tag target `ac08df3c5`: **10 files changed, +123/-13**. Of that,
   the CONTENT range (trunk tip -> M) is **4 files, +103/-7** — of which the CODE is **2 files, +26/-4**
   (`daemon/tools/upgrade_tools.py` +3/-3, `tests/unit/tools/test_upgrade_tools.py` +23/-1) and the DOCS are **2 files,
   +77/-3** (the v0.33.15 handoff correction + the reviewer's RESULTS artefact); the VEHICLE range (M -> B) is
   **7 files, +20/-6**. Recipe: `git diff --shortstat 645525fb..v0.33.16^{commit}` and
   `git diff --shortstat 645525fb..v0.33.16^{commit}^1`. **A RECIPE CANNOT GO STALE; A VALUE CAN.**
6. **THE MIGRATION DELTA IS EMPTY** — 0 files under `daemon/migrations/versions/` between the `v0.33.15` tag peel
   (`9d6613f8f`) and the tag target (`ac08df3c5`), MEASURED before the stage. The explicit `ENSEMBLE_ROLLBACK_SAFE=1`
   adjudication at stage is therefore sanctioned, and it was taken as a PER-INVOCATION guard var, never as an env write.
7. **THE STAGE'S OWN GATES, VERBATIM.** `floor validated: PIPELINE_SCRIPTS_FLOOR_COMMIT=f4f9a50a8... is an ancestor of
   the built tree (T6.15)` · `stamp validated: PIPELINE_SCRIPTS_REV=f4f9a50a8... is a resolvable commit sha == the floor
   (W-2/T6.4/D6-8)` · `stamp coverage validated: ... contains every shipped executor-family path` ·
   `staged release v0.33.16 ... (rollback_safe=true source=explicit=true ...) — NO flip performed (promote.sh owns current)`.
8. **BOTH INHERITED FIXES ARE IN THE TAGGED TREE — PROVEN FROM IT, NOT ASSERTED.**
   (i) **THE DISK-WATCHDOG DISPATCH REPAIR** — `daemon/services/disk_watchdog/actuation.py:590` imports
   `SQLModelProjectRepository` and `:593` constructs `SQLModelProjectRepository(self._engine)` (the class that actually
   exists; the live v0.33.7 tree still imports the NONEXISTENT `ProjectRepository` and refuses EVERY disk-watchdog dispatch
   with `SKILL_HEAD_UNKNOWN`). (ii) **THE COMPARATOR FIX** — `daemon/tools/upgrade_tools.py:2388` is
   `if all(p.isdecimal() for p in body):` in the v-branch. Both read out of the tagged tree at `ac08df3c5`.

## What is UNTESTED

- **The end-to-end upgrade-arm path through `system_upgrade` with real v-prefixed staged releases is NOT exercised.** No
  such harness test exists; the pick itself is proven at UNIT level (the call-site `max()` test) and the module states
  this explicitly. Whether an armed ceremony would now name the newest v-prefixed release was NOT run.
- **THE PLAIN BRANCH'S EXOTIC-DIGIT CRASH IS NOT FIXED.** `0.33.²` still raises `ValueError` under v0.33.16, exactly as
  it did in the base. That is the DELIBERATE scope boundary (changing it would alter public behaviour for plain exotic
  tags, which the base also raised on) and it is a NAMED RESIDUAL for a future commission.
- **THE FULL repository test suite was NOT run at this release.** What ran on the merged tree is
  `tests/unit/tools/test_upgrade_tools.py` (**277 passed / 3 failed**) and `tests/test_api.py::test_health_check`
  (**1 passed** — the version-asserting test, an EXECUTABLE gate on the bump). `tests/test_api.py` as a whole is
  11 failed / 36 passed, all pre-existing and unrelated (instances/projects, not the version).
- **The 3 PRE-EXISTING REDS were NOT diagnosed.** On the merged tree the module file is **277 passed / 3 failed**; on a
  CLEAN BASE worktree at the trunk base `645525fb` the SAME file is **276 passed / 3 failed** — the same three node ids,
  so this cut introduced **ZERO new reds** (276 + 1 new = 277). The three:
  `TestArmPreflightDbPreflight::test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks`,
  `TestArmPreflightStopScriptSibling::test_passes_present_executable_sibling_arms`,
  `TestScriptsPinSelfAdvance::test_ac_d4_3_non_git_pin_is_never_eligible`. TWO of them are LOCATION-DEPENDENT (they assert
  that a non-git scripts dir must ARM, so they go red whenever the suite's scratch dir sits INSIDE a git repository); the
  THIRD is red in every location and remains UNDIAGNOSED.
- **THE MUTANT PROOF WAS MEASURED, NOT ASSUMED — and re-measured INDEPENDENTLY by this lane.** Reverting
  `isdecimal()` -> `isdigit()` in a scratch copy of the merged tree turns the new regression test RED: the class is
  **1 failed / 9 passed (10 collected)**, the failure being `ValueError: invalid literal for int() with base 10: '²'`
  at `daemon/tools/upgrade_tools.py:2389`. The scratch was restored BYTE-IDENTICALLY: sha256
  `4dd332439e2bb6c30917a8bf4f58867c287c130728399efe65bea9f9128e2653` (before) -> `e1ef76f8a4e55246b1c07f40804e436b3a447af8c6caff9654eb2cb4967033ae`
  (mutant) -> `4dd332439e2bb6c30917a8bf4f58867c287c130728399efe65bea9f9128e2653` (after), `git status` empty.
- **`uv lock` / `uv sync` were NEVER run on `uv.lock`** (fenced): the lock's ONE version line was hand-edited, so its
  consistency with a freshly-resolved lock is UNVERIFIED by tooling.
- **Nothing was promoted and the daemon was NOT restarted.** `releases/current` still points at `v0.33.7`; the staged
  v0.33.16 payload is INERT until the operator's promote.
- **The FE artifact is byte-identical to v0.33.13's and v0.33.15's** (`artifact_sha256 3b56cfba...` in all three) — the
  frontend source did not change in this release. Expected; noted so it is not later read as a stale-artifact defect.

## Known risks

- **THE TAG IS SPENT.** `v0.33.16` is pushed (annotated object `e6116701`, peel `ac08df3c5`). If the promote ceremony
  rejects it, the remedy is a NEW slot (v0.33.17+) — never a re-cut of a pushed tag.
- **`origin/latest` MAY MOVE PAST THE TAG TARGET** before the promote. That is the house pattern (the v0.33.11 and
  v0.33.13 precedents). The STAGED PAYLOAD's `source_commit` is the tag target and the promote does NOT require
  `origin/latest == <staged source_commit>`. **A RE-STAGE OF v0.33.16 WOULD NOW REFUSE `non-tip-tree`** — the expected
  tag-drift path; `--allow-stale-stage` must NOT be reached for: the remedy is a NEW slot, never a re-cut of a pushed tag.
- **THE VEHICLE WAS BUILT ACROSS TWO PARALLEL MODULES, SO B IS TWO MERGES ABOVE THE MODULE COMMITS.** The release chain is
  B (tag target) -> the vehicle branch tip -> (the vehicle-core merge | the changelog merge) -> the two module commits ->
  M (content merge) -> the comparator-guard module commit -> D (the docs commit) -> the trunk tip `645525fb`.
  **B^1 == M** is what the CHANGELOG's recipe depends on, and it holds. A reader who expects the template's
  single-vehicle-module shape will find one extra merge level; the recipes in `How to verify` are written against the
  TAG, so they do not go stale.
- **THE POST-TAG MERGE COMMITS ON THE v0.33.15 CUT (F6) ARE THE HOUSE PATTERN, NOT A DEFECT.** `3499b2505` and
  `e7509fe33` (and the trunk's own `7abbb3402`) follow the v0.33.15 tag; NONE touches a release-content path — measured at
  the trunk base, `git diff --name-only 9d6613f8f origin/latest` is 4 files, all docs, and the release-content paths
  return **0 files**. **THE COUNT MOVES as the trunk advances; the SUBSTANCE does not.** The v0.33.15 TAGGED PAYLOAD is
  unaffected.
- **THE PLAIN BRANCH'S EXOTIC-DIGIT CRASH IS A NAMED RESIDUAL** (see `What is UNTESTED`): `0.33.²` still raises, as it
  did in the base. It is reachable from the same release-DIRECTORY listing that made the v-branch crash reachable, so it
  is a REAL (pre-existing) crash surface that this cut deliberately did not touch. **RECOMMENDED FOR A FUTURE COMMISSION,
  NOT URGENT** — changing the plain branch would alter public behaviour for plain exotic tags.
- **THE NEW REGRESSION TEST IS ADJACENT TO A COSMETIC STYLE NIT**: three blank lines precede
  `test_key_v_prefix_fail_closed_on_non_decimal_segment` in `tests/unit/tools/test_upgrade_tools.py` (PEP 8 wants one
  inside a class body). There is NO lint gate for this file in the house (no ruff/flake8, no lint pack) and the module
  suite is green, so it was NOT bounced — the one allowed fix-turn budget was spent on the F2/F3 disclosure instead. It is
  called out here rather than left to be discovered.
- **THE DOCSTRING NAMES THE v0.33.15 RELEASE** (`v0.33.15:` inside `_version_sort_key`'s docstring, from the previous cut).
  Factual today, ages like any release note; not a behaviour.
- **DISK WAS AT 92% USED** (21.8 GB free measured at stage entry; 20.2 GB after). The stage's 12 GiB headroom gate
  PASSED.
- **`stage.sh` REWROTE THE LIVE INSTALL's `/home/nea/agents-ensemble/.env`** to stage the `ENSEMBLE_SELF_ENV=live`
  marker. That is `stage.sh`'s OWN documented behaviour (D-FA2.3: the marker lives in `INSTALL_DIR/.env`, NEVER inside the
  release dir) and is what the v0.33.15 stage did too. **This lane wrote NO env key and NO DB setting by hand** — the two
  guard vars (`ENSEMBLE_UPGRADE_LIVE=1`, `ENSEMBLE_ROLLBACK_SAFE=1`) were PER-INVOCATION env vars on the stage command
  line, not writes.
- **A PRE-EXISTING STALE STAGING DIR** `/home/nea/agents-ensemble/releases/.staging.v0.32.53.2708416` (dated
  2026-12-11) is present. It is NOT this lane's (this lane's own staging dir was cleaned up by the stage). It was NOT
  touched — retire-not-delete.
- **THE CANONICAL CHECKOUT IS DIRTY** with other lanes' artefacts (the tester's pack files, the appended
  `.agents/tester/PACKS.md` row, a RESULTS file, and several modified `.agents/` docs). This cut was built in FRESH
  WORKTREES; the canonical tree was NOT read as a worktree, NOT written to, NOT swept, reverted or cleaned, and NONE of
  those artefacts was let into any commit.

## How to verify

Every command below is runnable on the MERGED tree. **The shas are derived FROM THE TAG** (immutable, already spent),
never positionally. **A RECIPE CANNOT GO STALE; A VALUE CAN.**

```
# MAKE A THROWAWAY TREE AT THE TAG. The task worktree is closed (the Close Gate removes it),
# so the recipe creates its own. Every command below runs inside it.
git worktree add --detach /tmp/wt-verify-v03316 v0.33.16^{commit}
cd /tmp/wt-verify-v03316

# 0. the shas - derived FROM THE TAG (immutable, and already spent), never positionally:
git rev-parse v0.33.16^{commit}        # ac08df3c5 = the bump commit = THE TAG TARGET
git rev-parse v0.33.16^{commit}^1      # f4f9a50a8 = the content merge commit (M) = THE FLOOR
git log --oneline -1 origin/latest     # the current trunk tip (this cut's own handoff commit)

# 1. the tag: annotated object AND peeled ref, and the tag target IS the bump commit
git ls-remote --tags origin refs/tags/v0.33.16 refs/tags/v0.33.16^{}
git cat-file -t v0.33.16               # -> tag  (annotated, not lightweight)

# 2. the four version sites agree
grep -n '__version__' daemon/__init__.py   # 0.33.16
grep -n '^version' pyproject.toml          # 0.33.16
sed -n '482p' uv.lock                      # 0.33.16
sed -n '231p' tests/test_api.py            # 0.33.16

# 3. the floor pair agrees, is EQUAL to each other, and points at the content merge commit
grep -n '^PIPELINE_SCRIPTS_FLOOR_COMMIT' daemon/tools/upgrade_tools.py   # f4f9a50a8...
grep -n '^PIPELINE_SCRIPTS_REV=' scripts/upgrade/lib.sh                  # f4f9a50a8...
git merge-base --is-ancestor f4f9a50a8e83cb8edd53828ad6ed4cbff028528e v0.33.16^{commit} && echo ANCESTOR-OK

# 4. THE FIX - the exact key ordering, printed from THIS tree, and the F1 probe
cd /tmp/wt-verify-v03316 && PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 \
  /home/nea/ensemble-src/.venv/bin/python -c "
from daemon.tools import upgrade_tools as ut
K = ut._version_sort_key
print(ut.__file__)
for t in ['v0.33.8','v0.33.9','v0.33.11','v0.33.13','v0.33.14','v0.33.15','v0.33.16','1.2.9','1.2.10','1.2.3','1.2.3-rc1','v1.2.3','v1.2.9','v0.33.\u00b2']:
    print('%-12s -> %r' % (t, K(t)))
print('max    :', max(['v0.33.8','v0.33.9','v0.33.11','v0.33.13','v0.33.14','v0.33.15','v0.33.16'], key=K))
try:
    K('0.33.\u00b2'); print('plain 0.33.\u00b2 -> NO RAISE')
except Exception as e:
    print('plain 0.33.\u00b2 ->', type(e).__name__, '(the NAMED RESIDUAL, deliberately unchanged)')
"
#   -> v-prefixed numeric tags compare NUMERICALLY; 'v0.33.\u00b2' returns the rank-0 key and does
#      NOT raise; the PLAIN branch still raises (the residual).

# 5. BOTH INHERITED FIXES, read out of the TAGGED tree
grep -n "SQLModelProjectRepository" daemon/services/disk_watchdog/actuation.py | head -3
grep -n "isdecimal" daemon/tools/upgrade_tools.py

# 6. THE TESTS - the module's file, and the version-asserting API test
cd /tmp/wt-verify-v03316 && PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 \
  /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/tools/test_upgrade_tools.py \
  tests/test_api.py::test_health_check -q -p no:cacheprovider
#   -> 3 failed, 278 passed  (the 3 are the PRE-EXISTING base reds; 277 of the 278 are this file,
#      1 is test_health_check)

# 6b. the 3 PRE-EXISTING base reds REPRODUCE on a clean base worktree (so they are NOT this cut's)
git worktree add --detach /tmp/wt-base-v03316 645525fbbed52fe4ea0f1500f6cd7c84b66ba554
cd /tmp/wt-base-v03316 && PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 \
  /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/tools/test_upgrade_tools.py -q -p no:cacheprovider
#   -> 3 failed, 276 passed  (the SAME three nodes)

# 7. the MUTANT PROOF - revert the guard in a scratch copy and watch the new test go RED
git worktree add --detach /tmp/wt-mutant-v03316 v0.33.16^{commit}
cd /tmp/wt-mutant-v03316 && sed -i 's/p.isdecimal() for p in body/p.isdigit() for p in body/' daemon/tools/upgrade_tools.py
PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/tools/test_upgrade_tools.py::TestVersionSortKeyVPrefix -q -p no:cacheprovider
#   -> 1 failed, 9 passed  (the failure is test_key_v_prefix_fail_closed_on_non_decimal_segment,
#      ValueError: invalid literal for int() with base 10: '²')
cd /home/nea/ensemble-src && git worktree remove /tmp/wt-mutant-v03316

# 8. the diffstats - the whole release, the content range, and the vehicle range
git diff --shortstat 645525fbbed52fe4ea0f1500f6cd7c84b66ba554..v0.33.16^{commit}    # 10 files, +123/-13
git diff --shortstat 645525fbbed52fe4ea0f1500f6cd7c84b66ba554..v0.33.16^{commit}^1  # 4 files, +103/-7
git diff --shortstat v0.33.16^{commit}^1..v0.33.16^{commit}                          # 7 files, +20/-6

# 9. the migration delta that sanctions ENSEMBLE_ROLLBACK_SAFE=1
git diff --name-only 9d6613f8fe81011e76a5635152cd93cb6f08f80b..v0.33.16^{commit} -- daemon/migrations/versions/ | wc -l   # 0

# 10. the STAGED release (stage-only; NO flip)
python3 -c "import json;m=json.load(open('/home/nea/agents-ensemble/releases/v0.33.16/manifest.json'));print(m['version'],m['binary_version'],m['source_commit'],m['scripts_pin_commit'],m['pipeline_scripts_floor_commit'],m['pipeline_scripts_rev'],m['rollback_safe'],m['staged_at'],m['binary_sha256'])"
ls -l /home/nea/agents-ensemble/releases/current      # STILL v0.33.7 - the promote owns the flip
# the two provenance sidecars (manifest.stage_provenance):
#   BE: git_head ac08df3c5  git_dirty false  build_tool "pyinstaller:ensemble.spec"
#       build_at 2027-01-01T21:20:56Z  artifact_sha256 9cc55e3f0e011c3c1cac5417bd63949b1ece2f8d8af5c0f7a2ea83a99b498d84
#   FE: git_head ac08df3c5  git_dirty false  build_tool "npm run build:frontend"
#       build_at 2027-01-01T21:14:22Z  artifact_sha256 3b56cfba7c30d7b3adb9d870a3f9a0a4491a0ee3151f12a59276d33959c6a071
# the 4-way binary provenance (release copy / sidecar / tree dist copy / manifest.binary_sha256) is IDENTICAL:
#   9cc55e3f0e011c3c1cac5417bd63949b1ece2f8d8af5c0f7a2ea83a99b498d84

# 11. the protected staged releases are UNCHANGED (byte-identical to the pre-stage baseline)
cd /home/nea/agents-ensemble/releases && for v in v0.33.8 v0.33.9 v0.33.11 v0.33.13 v0.33.15; do
  printf '%-10s %s %s %s\n' "$v" "$(sha256sum $v/manifest.json | cut -c1-16)" "$(du -sb $v | cut -f1)" "$(find $v -type f | wc -l)"; done
#   v0.33.8    0a943cb77ef92862 174611013 5592
#   v0.33.9    c72133fc48d47b18 174588928 5592
#   v0.33.11   a6f6e4833ab0d348 174581255 5592
#   v0.33.13   6ee53ffa6674f7b3 174603345 5592
#   v0.33.15   910a5659bb9d26ad 174604027 5592   <- UNTOUCHED by this cut
readlink -f /home/nea/agents-ensemble/releases/current    # v0.33.7

# 12. the v0.33.15 handoff's in-place CORRECTION (the docs commit), and the reviewer's artefact
git show origin/latest:.agents/shared/planning/sonic-team/v03314-comparator-fix-cut/HANDOFF.md | grep -n "CORRECTED IN v0.33.16"
git show origin/latest:.agents/reviewer/RESULTS/sonic-v03314-comparator-fix-cut-review.md | head -3
sha256sum /home/nea/ensemble-src/.agents/reviewer/RESULTS/sonic-v03314-comparator-fix-cut-review.md   # dd81d6e1... (the canonical copy)

# 13. close the throwaway verify trees
cd /home/nea/ensemble-src && git worktree remove /tmp/wt-verify-v03316
cd /home/nea/ensemble-src && git worktree remove /tmp/wt-base-v03316
```

## Bash-raises used

**none.** No bash command was issued with a raised bound and no raise was requested from sonic-leader. The long legs ran
as BACKGROUND PROC processes with explicit `timeout` wrappers (the prescribed path for long work, not a blocking bash
call): `uv sync --frozen` in the stage tree (900 s), the frontend build `scripts/upgrade/_build_frontend.sh` (1700 s),
and the stage `scripts/upgrade/stage.sh live` incl. the PyInstaller build (1700 s), plus the mutant-measurement pytest
(600 s). Every blocking bash call stayed far under the default 600 s bound (the longest were the pytest runs at ~50 s
and ~69 s).

## Complexity self-assessment

**medium** — the depth of the change, not the number of paths, set the band. The CODE delta is ONE segment test in one
function (`isdigit()` -> `isdecimal()` in the v-branch) plus a 3-line comment and one docstring clause; the TEST delta is
ONE new regression test plus a one-line citation fix; the release vehicle is four version sites, the floor pair and one
CHANGELOG entry, every one of them a one-line mechanical edit; the disclosure corrections are docs; and the ceremony
(tag, push in the load-bearing order, stage, close gate) is templated with enumerated gates. **The one real coupling —
the floor pair cannot be pinned until the content merge exists — was handled by a PHASE BOUNDARY (the vehicle modules
were based at M and merged in a second wave) rather than by a guess.** No handover was raised; the plan was assessed
MEDIUM before any dispatch and proceeded normally. **The slot was NOT 0.33.15 (that slot is TAGGED AND STAGED) and NOT
0.33.14 (a concurrent lane's SKIPPED slot): it is 0.33.16, derived live.**
