HANDOFF_PATH = .agents/shared/planning/sonic-team/v03317-disk-watchdog-settle-cut/HANDOFF.md

# HANDOFF — v03317-disk-watchdog-settle-cut (release cut v0.33.17, the settle-defect cut, stage-only, NO promote)

## THE SHAS (every one of them, named)

- CUT BASE: `origin/latest` @ `e42b189fed60d2a3ef465ab06fad11683168726a` — the lane base, and the trunk did NOT move
  under the lane (`git fetch origin latest` re-read it before the push: `origin/latest` was still `e42b189f`).
- CONTENT MERGE COMMIT (M) — **THE FLOOR**: `0699843937c2d8bd489ea5f20c89017e4c1ccf3e`
  — `git merge --no-ff sonic/settle-fix-v03317` (module commit `a15a8dcf8f64ee412b9b6db346e0acc526fec67d`).
  Clean ort merge, 2 files, +109/-3.
- COMBINED VEHICLE TIP: `c28054a6e9de9ba2a0eabedc9540ff7326416dde` — `sonic/vehicle-combined-v03317`, itself
  M -> merge(`sonic/vehicle-v03317` @ `0d02b95b3`) -> merge(`sonic/changelog-v03317` @ `1447b3832`).
- BUMP COMMIT (B) — **THE TAG TARGET**: `1e24a5f873f596128e72e9efc5ba112226c10562`
  — `git merge --no-ff sonic/vehicle-combined-v03317` in the task worktree. Clean ort merge, 7 files, +18/-6.
- **B^1 == M** — the tag's first parent IS the content merge: `git rev-parse v0.33.17^{commit}^1` ==
  `0699843937c2d8bd489ea5f20c89017e4c1ccf3e`. That is what makes the shipped CHANGELOG's recipe (the merge that
  introduced this content is `git rev-parse v0.33.17^{commit}^1`) literally true.
- TAG NAME: `v0.33.17` — annotated, unsigned, tagger `giter <giter@ensemble.local>`. Annotated tag object
  `c07d93d833aa4691f21f5237c417dfc751a1a40b`; PEELED REF -> `1e24a5f873f596128e72e9efc5ba112226c10562` (= B).
  The remote carries BOTH: `git ls-remote --tags origin refs/tags/v0.33.17 refs/tags/v0.33.17^{}` prints both.
- MODULE BRANCHES: `sonic/settle-fix-v03317` @ `a15a8dcf8` · `sonic/vehicle-v03317` @ `0d02b95b3` ·
  `sonic/changelog-v03317` @ `1447b3832` · `sonic/vehicle-combined-v03317` @ `c28054a6e`.
- CUT BRANCH: `fix/disk-watchdog-stage-tree-settle-v03317`.
- STAGED RELEASE: `/home/nea/agents-ensemble/releases/v0.33.17` — `manifest.source_commit =
  1e24a5f873f596128e72e9efc5ba112226c10562` (= the tag target), `manifest.scripts_pin_commit =
  1e24a5f873f596128e72e9efc5ba112226c10562`, `manifest.version = v0.33.17`, `manifest.binary_version = 0.33.17`,
  `manifest.staged_at = 2027-01-02T09:28:10Z`, `manifest.pipeline_scripts_floor_commit =
  0699843937c2d8bd489ea5f20c89017e4c1ccf3e`, `manifest.pipeline_scripts_rev = 0699843937c2d8bd489ea5f20c89017e4c1ccf3e`,
  `manifest.rollback_safe = true` (source `explicit`, per the stage log), `manifest.known_schema_gen =
  20261221_000001_add_live_view_interactive_view_renderer.sql`, `manifest.contains_contract_phase = true`,
  `manifest.binary_sha256 = 21ad857274c56e49c3da1e382be8512d7265f6c3121abc4c528c41b4f8e5c6dc`.
- **v0.33.16 IS UNTOUCHED**: its tag still binds `ac08df3c58fee19d83034cc16decb01214c64125` (object
  `e61167010a000bba7bbeebb7a8176b801c4198ee`), its staged payload is byte-identical to the v0.33.16 cut's recorded
  baseline, and `releases/current` STILL points at **v0.33.16** — this cut performed NO flip.

## Files touched across modules

- module `settle-fix` (merged IN at M):
  - `daemon/services/disk_watchdog/service.py` (+45/-1) — FIX 1 (the kind-aware settle) + FIX 2 (the two
    observability fields). **No other daemon file is touched.**
  - `tests/unit/services/disk_watchdog/test_self_check_void.py` (+67/-0) — 3 new tests.
- module `vehicle-core` (merged IN at B, via the combined vehicle branch):
  - `daemon/__init__.py` (+1/-1) · `pyproject.toml` (+1/-1) · `uv.lock` (+1/-1 — **ONE line**; `uv lock`/`uv sync`
    was NEVER run on the lock) · `tests/test_api.py` (+1/-1) — the four version sites.
  - `daemon/tools/upgrade_tools.py` (+1/-1) — `PIPELINE_SCRIPTS_FLOOR_COMMIT` **only**.
  - `scripts/upgrade/lib.sh` (+1/-1) — `PIPELINE_SCRIPTS_REV` **only**.
- module `changelog` (merged IN at B, via the combined vehicle branch):
  - `CHANGELOG.md` (+12/-0) — the `## [v0.33.17]` entry, placed ABOVE `## [v0.33.16]`. A SINGLE contiguous
    insertion, **ZERO deletions**: the file's head (lines 1-8) and its tail (from the `## [v0.33.16]` heading
    onward) both hash byte-identically to the base file.
- integration (this lane, the only file this lane authored):
  - `.agents/shared/planning/sonic-team/v03317-disk-watchdog-settle-cut/HANDOFF.md` (this file).

TOTAL: 9 release-content paths + this handoff = 10. No other file was touched by this cut.

## What changed

1. **THE FIX (module `settle-fix`, landed at M) — the caller-side settle is now KIND-AWARE.**
   `daemon/services/disk_watchdog/service.py::_settle_completed_lane` credited ONLY the PD-4a shape:
   `lane_state.parse_reclaimed_bytes` (lane_state.py:444) reads `bytes_deleted` / `bytes_reclaimed` /
   `bytes_archived` and **never `bytes_freed`**. The stage-tree leg's OWN receipt shape —
   `wt-stage-close: path=… bytes_freed=N`, parsed by `stage_tree_leg.parse_stage_tree_receipt` — was therefore
   invisible to the settle, so a **SUCCESSFUL stage-tree close settled `"no-op"` and GREW the consecutive-void
   streak**. The streak resets only on a productive settle, so the productive leg could not lift the cap and the
   automatic reclaim was sealed.
   THE FIX: `_settle_completed_lane` takes a new keyword parameter `kind: str = ""`, and the ONE call site
   (service.py:1530, inside `_check_lane_outcome`, which already holds the anchor row) passes
   `kind=str(getattr(anchor, "kind", "") or "")` — the rule-6 anchor's own `kind` column
   (`daemon/models/disk_watchdog.py:159`). **ONLY when `parse_reclaimed_bytes` finds NOTHING (`reclaimed is None`)
   AND `kind == "stage-tree"`** does the settle fall back to `stage_tree_leg.parse_stage_tree_receipt`, crediting
   `receipt.bytes_freed` (the DELETED bytes, never the archived ones) with one action per retired verdict
   (`receipt.retired` — one entry per `wt-stage-close:` tree path) so `classify_outcome` sees a real action.
   The classification then uses the SAME `lane_state.classify_outcome(reclaimed, actions,
   noop_threshold_bytes=self.config.noop_threshold_bytes)`.
   **THE PD-4a PATH IS FIRST AND UNCHANGED** — every existing lane shape is behaviourally identical. The fallback
   is wrapped in try/except: a parse failure never kills the tick and falls through to today's behaviour.
   **`daemon/services/disk_watchdog/fences.py` is UNTOUCHED** — the cap's trigger set stays exactly as it is (the
   "exclude `unknown` from the cap's trigger set" change is DEFERRED to an operator ruling; it would un-do the
   deliberate FIX-1b rule at fences.py:1088-1097). **The UNREADABLE-result path is UNCHANGED**: a lane whose result
   content is None still settles `"unknown"` with 0 bytes and its anchor is NOT voided.
2. **THE OBSERVABILITY FIX (module `settle-fix`) — READ-ONLY, no behaviour change.**
   `service.py::_spacing_view` now carries `void_streak_cap` (the configured cap, read from the SAME source
   `fences` uses — `fences.py:1072` reads `int(getattr(self._config, "void_streak_cap", 3) or 0)`; the service
   reads the same expression off `self.fences._config`) and `void_streak_cap_engaged` (a bool mirroring
   `fences._void_streak_cap_reason(mode="auto")` — `True` when that method returns a non-None reason). A read
   failure NEVER raises: the status view never raises (existing posture) and falls back to the defaults
   `void_streak_cap=3`, `void_streak_cap_engaged=False`. `_spacing_view` feeds `status()["spacing"]`, which the
   read-only `disk_watchdog_status` tool returns — so the operator can finally SEE the cap that is actually
   barring the dispatch (the status view previously read "overdue / not in backoff" while the CAP was the bar).
3. **THE RELEASE VEHICLE (modules `vehicle-core` + `changelog`, landed at B).**
   Four version sites `0.33.16 -> 0.33.17` (`daemon/__init__.py:3`, `pyproject.toml:3`, `uv.lock:482`,
   `tests/test_api.py:231` — all four agree, MEASURED by grep at the merged tree), and the FLOOR PAIR re-pinned
   TOGETHER to the SAME sha — the merge commit that INTRODUCED this content, `0699843937c2d8bd489ea5f20c89017e4c1ccf3e`:
   `daemon/tools/upgrade_tools.py:5600` `PIPELINE_SCRIPTS_FLOOR_COMMIT` and `scripts/upgrade/lib.sh:108`
   `PIPELINE_SCRIPTS_REV` are EQUAL to each other (as lib.sh's own gate compares them) and that sha IS an ancestor
   of the release commit. The pair was re-pinned by the house SINGLE WRITER `scripts/bump-pipeline-floor.sh`
   (exit 0 = bumped), which makes a half-applied pair impossible. Plus the `## [v0.33.17]` CHANGELOG entry.
4. **THE MEASURED RANGE.** Trunk base `e42b189f` -> the tag target `1e24a5f87`: **9 files changed, +127/-9**. Of
   that, the CONTENT range (base -> M) is **2 files, +109/-3** and the VEHICLE range (M -> B) is
   **7 files, +18/-6**. Recipe: `git diff --shortstat e42b189f..v0.33.17^{commit}` and
   `git diff --shortstat e42b189f..v0.33.17^{commit}^1`. **A RECIPE CANNOT GO STALE; A VALUE CAN.**
5. **THE MIGRATION DELTA IS EMPTY** — 0 files under `daemon/migrations/versions/` between the `v0.33.16` tag peel
   (`ac08df3c5`) and the tag target (`1e24a5f87`), MEASURED before the stage. The explicit
   `ENSEMBLE_ROLLBACK_SAFE=1` adjudication at stage is therefore sanctioned, and it was taken as a PER-INVOCATION
   guard var on the stage command line, never as an env write.
6. **THE STAGE'S OWN GATES, VERBATIM.**
   `floor validated: PIPELINE_SCRIPTS_FLOOR_COMMIT=0699843937c2d8bd489ea5f20c89017e4c1ccf3e is an ancestor of the
   built tree (T6.15)` · `stamp validated: PIPELINE_SCRIPTS_REV=0699843937c2d8bd489ea5f20c89017e4c1ccf3e is a
   resolvable commit sha == the floor (W-2/T6.4/D6-8)` · `stamp coverage validated: ... contains every shipped
   executor-family path` · `prompt-artifact baseline clean for v0.33.17 (PROMPT-BASELINE: OK — 253 versioned
   artifact(s) match .prompt-artifacts.sha256)` · `staging assertion: staleness predicate entry-check PASS` ·
   `staged release v0.33.17 at /home/nea/agents-ensemble/releases/v0.33.17 (rollback_safe=true source=explicit=true
   known_schema_gen=20261221_000001_add_live_view_interactive_view_renderer.sql contains_contract_phase=true) —
   NO flip performed (promote.sh owns current)`.
7. **THE PROVENANCE, 4-WAY IDENTICAL.** The backend binary sha256 is the SAME in all four places —
   `21ad857274c56e49c3da1e382be8512d7265f6c3121abc4c528c41b4f8e5c6dc`: the release copy
   (`releases/v0.33.17/ensemble-prod`), the stage-tree copy (`dist/ensemble-prod`), the BE sidecar
   (`dist/ensemble-prod.build-provenance.json`), and `manifest.binary_sha256`. The BE sidecar reads
   `git_head 1e24a5f873f596128e72e9efc5ba112226c10562`, `git_dirty false`, `build_at 2027-01-02T09:25:53Z`,
   `build_tool "pyinstaller:ensemble.spec"`. The FE sidecar reads `git_head 1e24a5f87…`, `git_dirty false`,
   `build_at 2027-01-02T09:21:02Z`, `build_tool "npm run build:frontend"`,
   `artifact_sha256 3b56cfba7c30d7b3adb9d870a3f9a0a4491a0ee3151f12a59276d33959c6a071` — **BYTE-IDENTICAL to
   v0.33.13's / v0.33.15's / v0.33.16's FE artifact**, because the frontend source did not change in this cut.
   Expected; named so it is not later read as a stale-artifact defect. `manifest.frontend_tree_sha256 =
   173135f5c2513dcafdafcbbba9d3acea2067b0ba50eeffbfa3ae936369208c6d` (106 entries).
8. **THE STAGE'S BYTE COST, MEASURED.** Stage tree `1,671,872,512` B + payload `191,037,440` B =
   **1,862,909,952 B (~1.86 GB)** — BELOW the commission's ~3 GB stop threshold, so the stage proceeded. The
   v0.33.16 baseline was tree `1,680,957,440` B + payload `193,781,760` B, so this cut is **9,084,928 B SMALLER in
   the tree and 2,744,320 B smaller in the payload**; the payload carries 5,592 files, the same count as
   v0.33.15's. Root volume after the stage: `228,307,161,088` used / `246,918,062,080` total /
   `18,594,123,776` free (used_ratio ~0.925) — the free figure is LOWER than the commission's dispatch-time
   projection (~22.4 GB) because other lanes consumed disk concurrently during this lane; the measured cost of
   THIS cut is what is reported above, and it is not material.
9. **THE EVERY PROTECTED STAGED RELEASE IS UNCHANGED.** `v0.33.9` `c72133fc48d47b18` · `v0.33.11`
   `a6f6e4833ab0d348` · `v0.33.13` `6ee53ffa6674f7b3` · `v0.33.15` `910a5659bb9d26ad` — the manifest shas are
   byte-identical to the v0.33.16 cut's recorded baseline. (`v0.33.8`'s release directory is GONE — evicted by
   another lane, NOT by this one; this cut re-staged, evicted, retired and deleted nothing.)

## What is UNTESTED

- **THE END-TO-END PATH THROUGH A REAL DISPATCHED STAGE-TREE LANE AGAINST THE LIVE DAEMON IS NOT EXERCISED.**
  The fix is proven at UNIT level only — the settle, the classifier, the streak reset and the cap lift. No live
  lane was dispatched, and the watchdog was NOT triggered at all (a `disk_watchdog_run_now` today would settle
  `no-op` and grow the streak 3 -> 4 — the very trap this cut removes — so the commission forbade it and it was
  not done). **THE REAL SEQUENCE THAT LIFTS THE CAP IS THEREFORE UNPROVEN IN PRODUCTION.**
- **THE `unknown`-OUTCOME CLASS IS STILL UN-CHANGED AND STILL COUNTS.** The live cap is engaged on
  `last_outcome='unknown'`, and this cut deliberately does NOT touch that class (the unreadable path is
  unchanged; `fences.py`'s trigger set is unchanged). Fix 3 — excluding `unknown` from the cap's trigger set — is
  DEFERRED to an operator ruling and is NOT in this cut.
- **THE FULL REPOSITORY TEST SUITE WAS NOT RUN AT THIS RELEASE.** What ran on the merged tree is
  `tests/unit/services/disk_watchdog/` (the whole directory) and `tests/test_api.py::test_health_check`.
- **THE 3 PRE-EXISTING REDS WERE NOT DIAGNOSED.** On the merged tree the disk-watchdog suite is
  **3 failed / 796 passed**; on a CLEAN BASE worktree at the trunk base `e42b189f` the SAME suite is
  **3 failed / 793 passed** — the SAME three node ids, so this cut introduced **ZERO new reds** (793 + 3 new = 796).
  The three: `test_measurement_age_chain.py::test_pin_c_the_operator_override_mint_carries_the_samples_stamp`,
  `test_service_no_fake_zero.py::test_pin7a_the_operator_override_mint_carries_the_samples_reading`,
  `test_service_no_fake_zero.py::test_pin7b_the_work_due_mint_carries_the_samples_reading`. Their cause was NOT
  investigated — they are a pre-existing property of the base, reproduced identically there.
- **THE MUTATION PROOFS WERE MEASURED, NOT ASSUMED — and re-measured INDEPENDENTLY by this lane.** (a) forcing
  `parse_stage_tree_receipt` to return `bytes_freed=None` (`daemon/services/disk_watchdog/stage_tree_leg.py:737`,
  `bytes_freed=bytes_freed,` -> `bytes_freed=None,`) turns `test_stage_tree_lane_settles_productive_and_lifts_cap`
  RED with `AssertionError: assert 'no-op' == 'productive'` at
  `tests/unit/services/disk_watchdog/test_self_check_void.py:818` (1 failed in 1.42 s); (b) making
  `classify_outcome` ignore the actions list (`daemon/services/disk_watchdog/lane_state.py:541`,
  `actions = list(actions_taken or [])` -> `actions = []`) turns the SAME node RED with the SAME assertion
  (1 failed in 1.34 s). Both mutations were applied to the module worktree's working tree (never committed),
  reverted with `git checkout -- <path>`, and the files restored BYTE-IDENTICALLY — sha256
  `281cdff101518631bcd3100f156744b46bd44a6953b599ef7aea2dd9431dd196` and
  `9749c92e8760ab3472eb69d445f8d39fdf7d070b611e067c1f25a54a6de29a50` before and after — with the re-run GREEN
  (1 passed) and `git status --porcelain` empty.
- **`uv lock` / `uv sync` were NEVER run on `uv.lock`** (fenced): the lock's ONE version line was hand-edited, so
  its consistency with a freshly-resolved lock is UNVERIFIED by tooling.
- **THE FE ARTIFACT IS BYTE-IDENTICAL TO v0.33.13's / v0.33.15's / v0.33.16's** (`artifact_sha256 3b56cfba…` in
  all four) — the frontend source did not change in this release. Expected; named so it is not later read as a
  stale-artifact defect.
- **NOTHING WAS PROMOTED AND THE DAEMON WAS NOT RESTARTED.** `releases/current` still points at **v0.33.16**; the
  staged v0.33.17 payload is INERT until the operator's promote.
- **A `tool-usage-artifacts` DRIFT WARN was emitted by the stage** (informational, per the stage's own wording):
  the committed dev-mode artifact differs from the stage-time regeneration in the payload key `agents`. The
  shipped payload is regenerated from the tree being staged, so it is correct by construction; the drift was NOT
  investigated.

## Known risks

- **THE CAP DOES NOT LIFT ON THE PROMOTE — IT LIFTS ON THE FIRST SUCCESSFUL STAGE-TREE CLOSE.** The live
  `disk_watchdog_lane_state` for `host:/` reads `consecutive_noop_lanes=3, last_outcome='unknown'` (measured by
  the coordinating lane) and the cap is ENGAGED. This cut does NOT change the `unknown` class and does NOT change
  `fences.py`'s trigger set, so the promote ALONE leaves the cap engaged. The cap lifts only when a stage-tree
  lane **actually runs, closes successfully, and its receipt carries `wt-stage-close:` lines whose `bytes_freed`
  clears the no-op threshold (1 GiB default) with at least one retired verdict**. The operator should read the
  stand-down as becoming load-bearing at THAT moment, not at the promote.
- **THE ORDERING INTERACTION WITH THE CONCURRENT `fix/watchdog-census-liveness` LANE (a DIFFERENT defect, NOT in
  this cut).** That lane fixes rule 3's census liveness: the census can read "no lane" while a live reclaim lane
  runs, because the lane's job row stays `admission_state='active'` and the only kind-bearing carrier was a
  message_queue row that was CONSUMED. When this cut's fix lands AND a productive lane settles, the automatic
  paths (`auto` / `timer` / `auto-critical`) RE-OPEN while rule 3 is still blind to a live lane whose kind died.
  **THAT IS THE TWO-WRITER WINDOW, AND IT OPENS ON THE FIRST SUCCESSFUL STAGE-TREE CLOSE, NOT ON THE PROMOTE.**
  The concurrent lane's branch is deliberately NOT folded into v0.33.17 (its change alters rule 3's NAME
  RESOLUTION and deserves its own review and its own release note). The operator owns this decision at promote
  time; this lane does not and did not touch it.
- **A MECHANISM CORRECTION worth carrying forward:** the defect is NOT "a lane dispatched outside the actuation
  path cannot settle". The stage-tree lane IS dispatched through the actuation path (`kind=stage-tree` ->
  `giter`); it is the SETTLE that never read its receipt shape. The operational consequence is that the lane
  shape which can lift the cap is specifically a **stage-tree close carrying a readable `wt-stage-close:` receipt**,
  not "some lane dispatched outside the actuation path".
- **THE TAG IS SPENT.** `v0.33.17` is pushed (annotated object `c07d93d8`, peel `1e24a5f87`). If the promote
  ceremony rejects it, the remedy is a NEW slot (v0.33.18+) — never a re-cut of a pushed tag.
- **`origin/latest` MAY MOVE PAST THE TAG TARGET** before the promote. That is the house pattern (the v0.33.11 and
  v0.33.13 precedents). The STAGED PAYLOAD's `source_commit` is the tag target and the promote does NOT require
  `origin/latest == <staged source_commit>`. **A RE-STAGE OF v0.33.17 WOULD NOW REFUSE `non-tip-tree`** — the
  expected tag-drift path; `--allow-stale-stage` must NOT be reached for: the remedy is a NEW slot, never a
  re-cut of a pushed tag.
- **THE VEHICLE WAS BUILT ACROSS TWO PARALLEL MODULES, SO B IS TWO MERGES ABOVE THE MODULE COMMITS.** The release
  chain is B (tag target) -> the combined vehicle branch tip -> (the vehicle-core merge | the changelog merge) ->
  the two module commits -> M (content merge) -> the settle-fix module commit -> the trunk base `e42b189f`.
  **B^1 == M** is what the CHANGELOG's recipe depends on, and it holds. The recipes in `How to verify` are written
  against the TAG, so they do not go stale.
- **`stage.sh` REWROTE THE LIVE INSTALL's `/home/nea/agents-ensemble/.env`** to stage the `ENSEMBLE_SELF_ENV=live`
  marker. That is `stage.sh`'s OWN documented behaviour (D-FA2.3: the marker lives in `INSTALL_DIR/.env`, NEVER
  inside the release dir) and is what the v0.33.16 stage did too. **This lane wrote NO env key and NO DB setting by
  hand** — the two guard vars (`ENSEMBLE_UPGRADE_LIVE=1`, `ENSEMBLE_ROLLBACK_SAFE=1`) were PER-INVOCATION env
  vars on the stage command line, not writes.
- **`stage.sh` ADVANCED THE HOUSE SCRIPTS-PIN TREE** (`scripts pin advanced: T_old=ac08df3c5 T_new=1e24a5f87` at
  `/home/nea/ensemble-src-wt-scripts-pin/scripts/upgrade`). That tree is a PROTECTED class and is NOT closed by
  this lane.
- **THE COMMISSION'S PROSE DISAGREED WITH THE CODE ON ONE CONSTANT.** The commission stated the test file's
  `NOOP_THRESHOLD` is `1,073,741,824` B; the file at `tests/unit/services/disk_watchdog/test_self_check_void.py:77`
  reads **`NOOP_THRESHOLD = 1024`**. The test was written against the FILE's own value (the constant was NOT
  changed) — the commission's prose was wrong about the constant, not about the mechanism. Named here rather than
  quietly worked around.
- **DISK WAS AT ~93% USED** after the stage (18.6 GB free measured). The stage's 12 GiB headroom gate PASSED.
- **A PRE-EXISTING STAGING DIR** `/home/nea/agents-ensemble/releases/.staging.v0.32.53.2708416` (dated
  2026-12-11) was present before this lane and is NOT this lane's. It was NOT touched. This lane's OWN staging dir
  (`.staging.v0.33.17.948574`) was cleaned up by the stage itself.
- **THE CANONICAL CHECKOUT IS DIRTY** with other lanes' artefacts. This cut was built in FRESH WORKTREES; the
  canonical tree at `/home/nea/ensemble-src` was NOT read as a worktree, NOT written to, NOT swept, reverted or
  cleaned, and NONE of those artefacts was let into any commit.

## How to verify

Every command below is runnable on the MERGED tree. **The shas are derived FROM THE TAG** (immutable, already
spent), never positionally. **A RECIPE CANNOT GO STALE; A VALUE CAN.**

```
# MAKE A THROWAWAY TREE AT THE TAG. The task worktree is closed (the Close Gate removes it),
# so the recipe creates its own. Every command below runs inside it.
git worktree add --detach /tmp/wt-verify-v03317 v0.33.17^{commit}
cd /tmp/wt-verify-v03317

# 0. the shas - derived FROM THE TAG (immutable, and already spent), never positionally:
git rev-parse v0.33.17^{commit}        # 1e24a5f87 = the bump commit = THE TAG TARGET
git rev-parse v0.33.17^{commit}^1      # 0699843937 = the content merge commit (M) = THE FLOOR
git log --oneline -1 origin/latest     # the current trunk tip

# 1. the tag: annotated object AND peeled ref, and the tag target IS the bump commit
git ls-remote --tags origin refs/tags/v0.33.17 refs/tags/v0.33.17^{}
git cat-file -t v0.33.17               # -> tag  (annotated, not lightweight)

# 2. the four version sites agree
grep -n '__version__' daemon/__init__.py   # 0.33.17
grep -n '^version' pyproject.toml          # 0.33.17
sed -n '482p' uv.lock                      # 0.33.17
sed -n '231p' tests/test_api.py            # 0.33.17

# 3. the floor pair agrees, is EQUAL to each other, and points at the content merge commit
grep -n '^PIPELINE_SCRIPTS_FLOOR_COMMIT' daemon/tools/upgrade_tools.py   # 0699843937...
grep -n '^PIPELINE_SCRIPTS_REV=' scripts/upgrade/lib.sh                  # 0699843937...
git merge-base --is-ancestor 0699843937c2d8bd489ea5f20c89017e4c1ccf3e v0.33.17^{commit} && echo ANCESTOR-OK

# 4. THE FIX - read out of the TAGGED tree
grep -n 'kind: str = ""' daemon/services/disk_watchdog/service.py
grep -n 'parse_stage_tree_receipt' daemon/services/disk_watchdog/service.py
grep -n 'void_streak_cap' daemon/services/disk_watchdog/service.py
grep -n 'PIPELINE_SCRIPTS' daemon/services/disk_watchdog/fences.py | head -3   # fences.py UNTOUCHED

# 5. the BEHAVIOURAL PROOF - the settle credits a stage-tree receipt
cd /tmp/wt-verify-v03317 && PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 \
  /home/nea/ensemble-src/.venv/bin/python -c "
from daemon.services.disk_watchdog import lane_state, stage_tree_leg
text = 'wt-stage-close: path=/home/nea/ensemble-src-wt-stage-v0.33.15 bytes_freed=1662836736\nregistry: before=61 after=60\n'
print('PD-4a parse      :', lane_state.parse_reclaimed_bytes(text))
r = stage_tree_leg.parse_stage_tree_receipt(text)
print('receipt bytes    :', r.bytes_freed, ' retired:', [(v.path, v.verdict) for v in r.retired])
print('classify+actions :', lane_state.classify_outcome(r.bytes_freed, [v.path for v in r.retired], noop_threshold_bytes=1073741824))
print('classify no-action:', lane_state.classify_outcome(r.bytes_freed, [], noop_threshold_bytes=1073741824))
"
#   -> PD-4a parse (None, []); receipt bytes 1662836736; classify+actions 'productive';
#      classify WITHOUT actions 'no-op' (both mutations are load-bearing).

# 6. THE TESTS - the whole disk-watchdog suite + the version gate
cd /tmp/wt-verify-v03317 && PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 \
  /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/services/disk_watchdog/ \
  tests/test_api.py::test_health_check -q -p no:cacheprovider
#   -> 3 failed, 797 passed  (the 3 are the PRE-EXISTING base reds; 796 of the 797 are the suite)

# 6b. the 3 PRE-EXISTING base reds REPRODUCE on a clean base worktree (so they are NOT this cut's)
git worktree add --detach /tmp/wt-base-v03317 e42b189fed60d2a3ef465ab06fad11683168726a
cd /tmp/wt-base-v03317 && PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 \
  /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/services/disk_watchdog/ -q -p no:cacheprovider
#   -> 3 failed, 793 passed  (the SAME three nodes)

# 7. the MUTANT PROOFS - revert each leg in a scratch copy and watch the new test go RED
git worktree add --detach /tmp/wt-mutant-v03317 v0.33.17^{commit}
cd /tmp/wt-mutant-v03317
# (a) parse_stage_tree_receipt returns bytes_freed=None
sed -i 's/^        bytes_freed=bytes_freed,$/        bytes_freed=None,/' daemon/services/disk_watchdog/stage_tree_leg.py
PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/disk_watchdog/test_self_check_void.py::test_stage_tree_lane_settles_productive_and_lifts_cap \
  -q -p no:cacheprovider --tb=line
#   -> 1 failed  (AssertionError: assert 'no-op' == 'productive' at test_self_check_void.py:818)
git checkout -- daemon/services/disk_watchdog/stage_tree_leg.py
# (b) classify_outcome ignores the actions list
sed -i 's/^    actions = list(actions_taken or \[\])$/    actions = []/' daemon/services/disk_watchdog/lane_state.py
PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/disk_watchdog/test_self_check_void.py::test_stage_tree_lane_settles_productive_and_lifts_cap \
  -q -p no:cacheprovider --tb=line
#   -> 1 failed  (the SAME assertion)
cd /home/nea/ensemble-src && git worktree remove /tmp/wt-mutant-v03317

# 8. the diffstats - the whole release, the content range, and the vehicle range
git diff --shortstat e42b189fed60d2a3ef465ab06fad11683168726a..v0.33.17^{commit}    # 9 files, +127/-9
git diff --shortstat e42b189fed60d2a3ef465ab06fad11683168726a..v0.33.17^{commit}^1  # 2 files, +109/-3
git diff --shortstat v0.33.17^{commit}^1..v0.33.17^{commit}                          # 7 files, +18/-6

# 9. the migration delta that sanctions ENSEMBLE_ROLLBACK_SAFE=1
git diff --name-only ac08df3c58fee19d83034cc16decb01214c64125..v0.33.17^{commit} -- daemon/migrations/versions/ | wc -l   # 0

# 10. the STAGED release (stage-only; NO flip)
python3 -c "import json;m=json.load(open('/home/nea/agents-ensemble/releases/v0.33.17/manifest.json'));print(m['version'],m['binary_version'],m['source_commit'],m['scripts_pin_commit'],m['pipeline_scripts_floor_commit'],m['pipeline_scripts_rev'],m['rollback_safe'],m['staged_at'],m['binary_sha256'])"
ls -l /home/nea/agents-ensemble/releases/current      # STILL v0.33.16 - the promote owns the flip
# the two provenance sidecars (manifest.stage_provenance):
#   BE: git_head 1e24a5f87  git_dirty false  build_tool "pyinstaller:ensemble.spec"
#       build_at 2027-01-02T09:25:53Z  artifact_sha256 21ad857274c56e49c3da1e382be8512d7265f6c3121abc4c528c41b4f8e5c6dc
#   FE: git_head 1e24a5f87  git_dirty false  build_tool "npm run build:frontend"
#       build_at 2027-01-02T09:21:02Z  artifact_sha256 3b56cfba7c30d7b3adb9d870a3f9a0a4491a0ee3151f12a59276d33959c6a071
# the 4-way binary provenance (release copy / sidecar / tree dist copy / manifest.binary_sha256) is IDENTICAL:
#   21ad857274c56e49c3da1e382be8512d7265f6c3121abc4c528c41b4f8e5c6dc
du -s -B1 /home/nea/ensemble-src-wt-stage-v0.33.17   # 1671872512  (the stage tree)
du -s -B1 /home/nea/agents-ensemble/releases/v0.33.17  # 191037440  (the payload)

# 11. the protected staged releases are UNCHANGED (byte-identical to the pre-stage baseline)
cd /home/nea/agents-ensemble/releases && for v in v0.33.9 v0.33.11 v0.33.13 v0.33.15; do
  printf '%-10s %s %s %s\n' "$v" "$(sha256sum $v/manifest.json | cut -c1-16)" "$(du -sb $v | cut -f1)" "$(find $v -type f | wc -l)"; done
#   v0.33.9    c72133fc48d47b18 174588928 5592
#   v0.33.11   a6f6e4833ab0d348 174581255 5592
#   v0.33.13   6ee53ffa6674f7b3 174603345 5592
#   v0.33.15   910a5659bb9d26ad 174604027 5592
readlink -f /home/nea/agents-ensemble/releases/current    # v0.33.16  (NO flip)

# 12. the CHANGELOG entry is ONE insertion with ZERO deletions
cd /tmp/wt-verify-v03317 && git diff --numstat e42b189fed60d2a3ef465ab06fad11683168726a..v0.33.17^{commit} -- CHANGELOG.md
#   -> 12  0  CHANGELOG.md

# 13. close the throwaway verify trees
cd /home/nea/ensemble-src && git worktree remove /tmp/wt-verify-v03317
cd /home/nea/ensemble-src && git worktree remove /tmp/wt-base-v03317
```

## Bash-raises used

**none.** No bash command was issued with a raised bound and no raise was requested from sonic-leader. The long legs
ran as BACKGROUND PROC processes with explicit `timeout` wrappers (the prescribed path for long work, not a
blocking bash call): `uv sync --frozen` in the stage tree (900 s), the frontend build
`scripts/upgrade/_build_frontend.sh` (1700 s), and the stage `scripts/upgrade/stage.sh live` incl. the PyInstaller
build (1700 s). Every blocking bash call stayed far under the default 600 s bound (the longest were the pytest
runs at ~97 s and ~90 s).

## Complexity self-assessment

**medium** — the depth of the change, not the number of paths, set the band. The CODE delta is one extra keyword
parameter plus one guarded fallback in one function and one call site, and two dict fields in one status view; the
TEST delta is three new tests in one existing file plus two measured mutation proofs; the release vehicle is six
mechanical one-line edits (four version sites + the floor pair, re-pinned by the house single-writer bumper) and
one CHANGELOG entry; the ceremony (tag, push in the load-bearing order, stage, close gate) is templated with
enumerated gates. **The one real coupling — the floor pair cannot be pinned until the content merge exists — was
handled by a PHASE BOUNDARY (the vehicle modules were based at M and merged in a second wave) rather than by a
guess**, and the vehicle was built across two PARALLEL modules merged through a combined branch so that
**B^1 == M** holds and the shipped CHANGELOG's recipe stays literally true. No handover was raised; the plan was
assessed MEDIUM before any dispatch and proceeded normally. **The slot was NOT 0.33.16 (that slot is TAGGED, STAGED
and PROMOTED) and NOT 0.33.15 (tagged and staged): it is 0.33.17, derived live.**
