# HANDOFF — disk6-guard-fix-cut (release cut v0.33.13, stage-only, NO promote)

HANDOFF_PATH = .agents/shared/planning/sonic-team/disk6-guard-fix-cut/HANDOFF.md
ABSOLUTE_PATH = /home/nea/ensemble-src-wt-cut-v0.33.13/.agents/shared/planning/sonic-team/disk6-guard-fix-cut/HANDOFF.md

## THE SHAS (every one of them, named)

- CUT BASE (what was merged ONTO): `origin/latest` @ `b1d965075414f475a1add71f09b38c44954d815b`
  (re-read live immediately before the merge — it was still `b1d965075`; the brief's
  `9caf5cc9b` / `e78dcf3cc` were both stale by the time this lane ran).
- CONTENT MERGE COMMIT (M): `0d0adb8e32a366ae6c29fb2d227507c840b1953e`
  — `git merge --no-ff sonic/disk6-repair-head-guard` (branch tip `fe3715fbf`;
  the CONTENT tip inside it is `a508e360b`; `fe3715fbf` adds only the prior lane's
  HANDOFF doc commit on top). CLEAN ort merge, 3 files, no conflict.
- BUMP COMMIT (B) — the TAG TARGET: `892cef08cb82504a1f0bcaa23ffc5b4b870f272c`
  — `git merge --no-ff feature/v0.33.13-guard-fix-cut-release-vehicle`
  (module commit `dcae47128c34b268546b41add77e57e40e9ca974`).
- TAG NAME: `v0.33.13` — annotated, unsigned, tagger `giter <giter@ensemble.local>`.
  Annotated tag object `20a4ede9615c436f3f30be5a749c89553bb8ec99`;
  PEELED REF -> `892cef08cb82504a1f0bcaa23ffc5b4b870f272c` (= B).
- MODULE BRANCH: `feature/v0.33.13-guard-fix-cut-release-vehicle` @ `dcae47128`
- CUT BRANCH: `feature/v0.33.13-guard-fix-cut`
- TRUNK MOVEMENT AFTER THE STAGE: another lane pushed `95f1e1dd1` (the op-instruments
  cut's final docs commit) to `origin/latest` AFTER this cut's stage had already
  completed. It was MERGED IN (`--no-ff`, CLEAN — verified with `git merge-tree` before
  touching the tree) into this cut's branch, and this HANDOFF commit rides on top of it.
  The tag and the staged payload are UNAFFECTED: both still name the tag target
  `892cef08c`, and the promote does not require `origin/latest == <staged source_commit>`
  (the `v0.33.11` precedent: its tag is at `ba0241473` and the trunk moved on since).
- STAGED RELEASE: `/home/nea/agents-ensemble/releases/v0.33.13`,
  `manifest.source_commit = 892cef08cb82504a1f0bcaa23ffc5b4b870f272c` (= the tag target),
  `manifest.version = v0.33.13`, `manifest.binary_version = 0.33.13`,
  `manifest.staged_at = 2027-01-01T17:08:48Z`.
- THE TAG IS AT THE BUMP COMMIT — not the content merge, not a docs commit
  (relgotcha-03: a tag on a pre-bump commit is the identity trap).

## Files touched across modules

- module `disk6-head-guard-import` (the PRIOR lane's module, merged IN unchanged at M):
  - `daemon/services/disk_watchdog/actuation.py` (+3/-2)
  - `tests/unit/services/disk_watchdog/test_skill_head_guard.py` (+62/-0)
  - (doc artifact of that lane, rode along:) `.agents/shared/planning/sonic-team/disk6-repair-head-guard/HANDOFF.md` (+193/-0)
- module `v03313-release-vehicle` (this lane's ONE coder module, merged IN at B):
  - `daemon/__init__.py` (+1/-1)  — the version site
  - `pyproject.toml` (+1/-1)  — the version site
  - `uv.lock` (+1/-1)  — the version site (ONE line; never `uv lock`)
  - `tests/test_api.py` (+1/-1)  — the version site
  - `daemon/tools/upgrade_tools.py` (+1/-1) — `PIPELINE_SCRIPTS_FLOOR_COMMIT`
  - `scripts/upgrade/lib.sh` (+1/-1) — `PIPELINE_SCRIPTS_REV`
  - `CHANGELOG.md` (+14/-0) — the new `## [v0.33.13]` entry (pure addition, above `## [v0.33.12]`)
- integration (this lane, the only file this lane authored):
  - `.agents/shared/planning/sonic-team/disk6-guard-fix-cut/HANDOFF.md` (this file)

TOTAL: 11 paths. No other file was touched by this cut.

## What changed

1. **THE FIX (module `disk6-head-guard-import`, landed unchanged at M).**
   `daemon/services/disk_watchdog/actuation.py:589-593` — the default import/construction
   branch named the NONEXISTENT `ProjectRepository`; it now names the REAL class
   `SQLModelProjectRepository` (`daemon/repositories/project/repository.py:196`,
   `__init__(self, engine)`), constructed as `SQLModelProjectRepository(self._engine)`.
   `actuation.py:594-595` — the previously SILENT `except Exception:` now calls
   `logger.exception("skill-head repo build failed")` before the UNCHANGED fail-closed
   `_refusing(...)`. Before the fix the ImportError was swallowed with ZERO logging and
   every dispatch returned `SKILL_HEAD_UNKNOWN` / "skill-head repo build failed".
   New test `test_default_import_branch_does_not_refuse_repo_build_failed`
   (`test_skill_head_guard.py:594-653`), hardened against the ambient
   `ENSEMBLE_SKILL_HEAD_GUARD_REQUIRED` opt-out (`monkeypatch.delenv` + explicit `True` +
   a precondition pin — `actuation.py:322` ANDs the flag with the env, so `True` alone was
   insufficient; the unhardened test was VACUOUS on broken code).
   **WHY IT MATTERS:** the disk-watchdog's remediation has been a 100% refusal since
   v0.33.0 (born broken at `2b427da72`) — which is why the house has sat over its 90%
   disk cap with no working cure.
2. **THE RELEASE VEHICLE (module `v03313-release-vehicle`, landed at B).**
   Four version sites `0.33.12 -> 0.33.13` (`daemon/__init__.py:3`, `pyproject.toml:3`,
   `uv.lock:482`, `tests/test_api.py:231` — all four agree), and the FLOOR PAIR re-pinned
   together to the CONTENT MERGE COMMIT: `PIPELINE_SCRIPTS_FLOOR_COMMIT` (upgrade_tools.py:5588)
   and `PIPELINE_SCRIPTS_REV` (lib.sh:108) both `= 0d0adb8e32a366ae6c29fb2d227507c840b1953e`,
   equal to each other as lib.sh's own gate compares them, and an ancestor of B
   (`git merge-base --is-ancestor 0d0adb8e3 B` exits 0). Plus the new `## [v0.33.13]`
   CHANGELOG entry.
3. **THE SLOT — 0.33.13, DERIVED LIVE.** `v0.33.10` is HELD by a live in-flight lane
   (the grep-honesty cut, worktree `/home/nea/ensemble-src-wt-grep-honesty` @ `e7d1af7fa`,
   branch not pushed, HANDOFF written, not staged, not tagged). `v0.33.11` is TAGGED AND
   STAGED (tag `d275989ab` -> `ba0241473`, staged 2027-01-01T13:38:21Z) — a pushed tag is
   NEVER re-cut. `v0.33.12` is CLAIMED AND MERGED (the op-instruments cut is an ancestor of
   origin/latest; its four version sites already read 0.33.12 and its CHANGELOG entry
   exists) — taking it would collide with a live merged claim. House rule, verbatim from
   the trunk's own CHANGELOG: "A slot another lane holds is not free, and a gap in the
   line is cheaper than a collision."
   RE-CHECKED immediately before tagging: `git ls-remote --tags origin | grep -E 'v0\.33\.1[0-9]'`
   returned ONLY `v0.33.11` (object + peeled) — `v0.33.12` and `v0.33.13` were both free.
4. **THE MEASURED RANGE.** Measured at the content endpoint `0d0adb8e3` (= `git rev-parse
   <the bump commit>^`): **113 commits** over `v0.33.11` (`ba0241473`), **58 files changed,
   +7500/-261**; of which CONTENT is **53 files, +7458/-257** with FIVE release-vehicle
   artifacts excluded (`daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py`,
   `CHANGELOG.md`). The range carries OTHER lanes' content because the trunk carried it —
   the op-instruments cut's v0.33.12 content (merged, untagged), the pack-registry module,
   the truthfulness-trio doc commits, and this cut's fix.
5. **THE MIGRATION DELTA IS EMPTY** — 0 files under `daemon/migrations/versions/` between
   `v0.33.11` and `v0.33.13` (re-measured against three bases: `ba0241473`, `9caf5cc9b`,
   `c55cf0ef0` — all 0). The full history carries destructive DDL in 139 migration files,
   which is why the auto-derivation would refuse; the EXPLICIT `ENSEMBLE_ROLLBACK_SAFE=1`
   adjudication at stage is sanctioned by the empty delta.
6. **THE PIN ADVANCE IS A STAGE-TIME ACTION, NOT A COMMIT.** The stage advanced the scripts
   pin `T_old=9caf5cc9b -> T_new=892cef08c` in `/home/nea/ensemble-src-wt-scripts-pin`
   (a SEPARATE worktree). The tagged bump commit contains NO pin-advance change — verified
   before the tag was cut: `git diff HEAD^1 HEAD -- scripts/upgrade/lib.sh
   daemon/tools/upgrade_tools.py` shows ONLY the two floor-constant lines, and the whole
   commit is exactly the 7 release-vehicle files.

## What is UNTESTED

- **NO LIVE-DISPATCH RUN.** The fix is exercised only through `_run_skill_head_guard` and
  the in-process dispatch-seam tests — NOT against a running daemon. Whether the guard now
  CLEARS the real live skill-head comparison (live skill repo/bank rows, the actually
  loaded skill version) is UNVERIFIED.
- **The end-to-end dispatch after the guard passes is not exercised**: token mint,
  job-queue enqueue, the actual reclaim lane.
- **The AUTO-DISPATCH path is NOT exercised and is still barred**: the M2 consecutive-void
  cap (streak 3 == cap 3) blocks it; only MANUAL mode bypasses it. No MANUAL live cycle was
  run by this lane.
- **The full repository test suite was NOT run on this tip.** What ran on the tag tip is the
  registered mutation-sensitivity pack and the `tests/unit/services/disk_watchdog/`
  directory (see `How to verify`). Every other suite in the repo is unrun at v0.33.13.
- **The three PRE-EXISTING disk_watchdog failures are still red on the merged tree** and
  were NOT diagnosed by this lane.
- **Nothing was promoted and the live daemon was NOT restarted.** `releases/current` still
  points at `v0.33.7`; the staged v0.33.13 payload is inert until the operator's promote.
- The module coder did NOT independently re-verify the slot-occupancy facts (they were
  carried verbatim from the commission's brief); the integration re-verified the tag-slot
  half live via `git ls-remote --tags origin`.

## Known risks

- **THE TAG IS SPENT.** `v0.33.13` is pushed. If the promote ceremony rejects it, the
  remedy is a NEW slot (v0.33.14+) — never a re-cut of a pushed tag.
- **AUTO-DISPATCH STAYS BLOCKED after this fix lands** until a productive lane settles (the
  M2 consecutive-void cap is NOT time-based). A MANUAL lane (`mode=manual`) bypasses the
  cap and, if productive, resets the streak. This is a SECOND, independent blocker beside
  the import bug that this cut fixes.
- **THE 3 PRE-EXISTING disk_watchdog unit failures remain red on the merged tree** (not
  caused by this merge; reproduced identically on a clean base worktree at `b1d965075`).
- The 5 `keep-role:in-pipeline` stage trees stay KEPT (mis-classified by the compact-tag
  version parse) until that third fault is fixed in its own commission — the "reclaimable
  stock" is NOT unlocked by this diff.
- The new log line emits one ERROR-level entry (with traceback) per repo-build failure —
  expected, not noise.
- The hardening depends on the PRIVATE attribute name `_skill_head_guard_required`
  (`actuation.py:320`): a future rename fails the new precondition pin loudly (intended
  tripwire).
- **The trunk advanced past the tag AFTER the stage** (another lane pushed `95f1e1dd1`
  at ~17:1xZ), so `origin/latest` no longer equals the tag target — the house pattern, as
  `v0.33.11` shows (its tag is at `ba0241473` and the trunk has moved on since). The
  STAGED PAYLOAD's `source_commit` is the tag target (`892cef08c`) and the promote does NOT
  require `origin/latest == <staged source_commit>`. The trunk commit was MERGED IN
  (`--no-ff`, clean) into this cut's branch so the handoff lands on the current trunk.
  **A RE-STAGE OF v0.33.13 WOULD NOW REFUSE `non-tip-tree`** — that is the expected
  tag-drift path, and `--allow-stale-stage` must NOT be reached for: the remedy is a NEW
  slot, never a re-cut of a pushed tag.
- **The FE artifact is byte-identical to v0.33.11's** (`artifact_sha256 3b56cfba...` in
  both) — the frontend source did not change in this release. Expected; noted so it is not
  later read as a stale-artifact defect.
- **DISK IS AT 92% USED** (21 GiB free / 22.7 GB measured in bytes at stage entry). The
  house's 90% cap line is crossed — the disk-watchdog's own remediation is the subject of
  this cut. The stage's 12 GiB headroom gate PASSED with 21,866,041,344 B free.
- **The brief's "no network" premise was stale.** The host's network IS up (re-measured:
  pypi 200, npm ping PONG) — the brief's claim rested on a 5-second probe that timed out.
  Consequently `scripts/bump_version.py`'s `uv sync` RAN and succeeded. Its `uv.lock` delta
  was verified to be EXACTLY one line against a pre-bump backup (`/tmp/uv.lock.v03313.bak`).
- **THE SHIPPED CHANGELOG ENTRY'S TIP RECIPE IS IMPRECISE, AND IT IS NOT FIXED.** The
  `## [v0.33.13]` entry tells the reader that "the commit that carries this entry is
  `git log --oneline -1 -S'0.33.13' -- daemon/__init__.py`". That pickaxe resolves to
  `dcae47128` (the MODULE commit that edited the version site), NOT to the tag target
  `892cef08c` — because the bump landed through a `--no-ff` MERGE and git's history
  simplification skips a merge that is TREESAME to a parent for that path. A reader
  following the CHANGELOG's recipe lands one step BELOW the tag and will not find the tag
  there. **It is NOT corrected here:** the tag is SPENT and the staged payload must equal
  the tag target, so `CHANGELOG.md` cannot be edited after the tag. The CORRECT recipe is
  the tag-anchored one published in `How to verify` (`git rev-parse v0.33.13^{commit}`),
  and the imprecision is disclosed here rather than silently left in the shipped file.
- The module worktree carries a gitignored `.venv/` (~202 MB) and `.pytest-scratch/` created
  by the module's own `uv sync` and pytest run — inert, not in any commit.

## How to verify

Every command below is runnable on the MERGED tree.

```
# 0. the shas - derived FROM THE TAG (immutable, and already spent), never positionally:
#    the trunk moved after the stage, so HEAD/HEAD^ are no longer the release chain.
#    A RECIPE CANNOT GO STALE; A VALUE CAN.
cd /home/nea/ensemble-src-wt-cut-v0.33.13
git rev-parse v0.33.13^{commit}        # 892cef08c = the bump commit = THE TAG TARGET
git rev-parse v0.33.13^{commit}^1     # 0d0adb8e3 = the content merge commit (the disk6 merge)
git rev-parse v0.33.13^{commit}^1^1   # b1d965075 = the cut base (= origin/latest at merge time)
git log --oneline -1 origin/latest     # the current trunk tip (a LATER lane's docs commit)
#
#    CAUTION, stated once so a reader is not misled: the pickaxe recipe
#    `git log --oneline -1 -S'0.33.13' -- daemon/__init__.py` resolves to dcae47128 — the
#    MODULE commit that edited the version site — NOT to the tag target 892cef08c, because
#    the bump landed through a --no-ff MERGE and git's history simplification skips a merge
#    that is TREESAME to one of its parents for that path. The tag-anchored recipe above is
#    the correct one. (The shipped CHANGELOG entry carries the pickaxe form - see Known
#    risks. It was NOT corrected: the tag is spent and the payload must equal the tag.)

# 1. the tag: annotated object AND peeled ref, and the tag target IS the bump commit
git ls-remote --tags origin refs/tags/v0.33.13 refs/tags/v0.33.13^{}
git -C /home/nea/ensemble-src-wt-cut-v0.33.13 show v0.33.13:daemon/__init__.py | sed -n '3p'   # 0.33.13

# 2. the four version sites agree
grep -n '__version__' /home/nea/ensemble-src-wt-cut-v0.33.13/daemon/__init__.py   # 0.33.13
grep -n '^version' /home/nea/ensemble-src-wt-cut-v0.33.13/pyproject.toml           # 0.33.13
sed -n '482p' /home/nea/ensemble-src-wt-cut-v0.33.13/uv.lock                      # 0.33.13
sed -n '231p' /home/nea/ensemble-src-wt-cut-v0.33.13/tests/test_api.py           # 0.33.13

# 3. the floor pair agrees and points at the content merge commit
grep -n '^PIPELINE_SCRIPTS_FLOOR_COMMIT' /home/nea/ensemble-src-wt-cut-v0.33.13/daemon/tools/upgrade_tools.py  # 0d0adb8e3
grep -n '^PIPELINE_SCRIPTS_REV=' /home/nea/ensemble-src-wt-cut-v0.33.13/scripts/upgrade/lib.sh                # 0d0adb8e3
git -C /home/nea/ensemble-src-wt-cut-v0.33.13 merge-base --is-ancestor 0d0adb8e32a366ae6c29fb2d227507c840b1953e HEAD && echo ANCESTOR-OK

# 4. THE GATES (as run ON THE TAG TIP 892cef08c; re-running them on the current branch
#    tip is also sound - the trunk commit that landed afterwards is DOCS-ONLY)
cd /home/nea/ensemble-src-wt-cut-v0.33.13
PYTHONDONTWRITEBYTECODE=1 timeout 400 bash test/packs/sonic_disk_watchdog_guard_mutation_sensitivity_unit_test.sh
#   -> RESULT: PASS  (LEG 1 CONTROL: 47 nodes passed, 0 red; LEG 2 SEAM A: the mutant REDS
#      test_before; LEG 3 SEAM B: the mutant REDS test_self_check_stop_lane_releases_the_anchor)
PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/disk_watchdog/ -q -p no:cacheprovider
#   -> 793 passed, 3 failed  (the 3 are the PRE-EXISTING base reds, listed below)

# 5. the 3 pre-existing base reds REPRODUCE on a clean base worktree (so they are NOT this cut's)
git worktree add --detach /tmp/wt-base-check b1d965075414f475a1add71f09b38c44954d815b
cd /tmp/wt-base-check && PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/disk_watchdog/test_measurement_age_chain.py \
  tests/unit/services/disk_watchdog/test_service_no_fake_zero.py -q -p no:cacheprovider
#   -> 3 failed, 14 passed  (the SAME three nodes)
#   the three node ids:
#     tests/unit/services/disk_watchdog/test_measurement_age_chain.py::test_pin_c_the_operator_override_mint_carries_the_samples_stamp
#     tests/unit/services/disk_watchdog/test_service_no_fake_zero.py::test_pin7a_the_operator_override_mint_carries_the_samples_reading
#     tests/unit/services/disk_watchdog/test_service_no_fake_zero.py::test_pin7b_the_work_due_mint_carries_the_samples_reading

# 6. the fix itself (the content tip inside the content merge)
cd /home/nea/ensemble-src-wt-cut-v0.33.13
git diff 0d0adb8e32a366ae6c29fb2d227507c840b1953e^1 0d0adb8e32a366ae6c29fb2d227507c840b1953e -- \
  daemon/services/disk_watchdog/actuation.py
/home/nea/ensemble-src/.venv/bin/python -c \
  "from daemon.repositories.project.repository import SQLModelProjectRepository; print('OK')"

# 7. the staged release (stage-only; NO flip)
python3 -c "import json;m=json.load(open('/home/nea/agents-ensemble/releases/v0.33.13/manifest.json'));print(m['version'],m['source_commit'],m['rollback_safe'],m['scripts_pin_commit'])"
ls -l /home/nea/agents-ensemble/releases/current      # STILL v0.33.7 — the promote owns the flip
# the two provenance sidecars (recorded in manifest.stage_provenance):
#   BE: git_head 892cef08c  git_dirty false  build_tool "pyinstaller:ensemble.spec"
#       build_at 2027-01-01T17:06:32Z  artifact_sha256 af842532b2b3534b212e8af1d2e66acd34569dca522b754f71d1c6e4ef744634
#   FE: git_head 892cef08c  git_dirty false  build_tool "npm run build:frontend"
#       build_at 2027-01-01T16:58:48Z  artifact_sha256 3b56cfba7c30d7b3adb9d870a3f9a0a4491a0ee3151f12a59276d33959c6a071

# 8. the migration delta that sanctions ENSEMBLE_ROLLBACK_SAFE=1
cd /home/nea/ensemble-src-wt-cut-v0.33.13
git diff --name-only ba0241473..892cef08cb82504a1f0bcaa23ffc5b4b870f272c -- daemon/migrations/versions/ | wc -l   # 0
```

## Bash-raises used

**none.** No bash command was issued with a raised bound and no raise was requested from
sonic-leader. The long legs ran as BACKGROUND PROC processes with explicit `timeout`
wrappers (the prescribed path for long work, not a blocking bash call): `uv sync` (900 s),
the frontend build (1700 s), the stage incl. the PyInstaller build (1700 s), the mutation
pack (400 s), the disk_watchdog pytest directory (900 s). Every blocking bash call stayed
far under the default 600 s bound.

## Complexity self-assessment

**medium** — one already-written, already-reviewed code module (a two-token import
correction plus one logging line in `daemon/services/disk_watchdog/actuation.py`, plus one
new test, already carried through a fix turn by the prior lane) landed onto the trunk by
ONE clean `--no-ff` merge; plus ONE release-vehicle module (four version sites, the floor
pair, one CHANGELOG entry); plus a mechanical ceremony (tag, push in the load-bearing
order, stage, close gate). The depth of the change, not the number of paths, set the band:
the code delta is two tokens and one log line, and every ceremony step had a known,
enumerated failure mode. No handover was raised; the plan was assessed MEDIUM before any
dispatch and proceeded normally. The commission's own module reported `complexity: low`.
