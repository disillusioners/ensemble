# HANDOFF — disk6-repair-head-guard (sonic STANDARD path)

HANDOFF_PATH = .agents/shared/planning/sonic-team/disk6-repair-head-guard/HANDOFF.md
Integration branch: sonic/disk6-repair-head-guard
Base: origin/latest 9caf5cc9b819d1f9084b6521d8a37819158f1189 (contains 2b427da72 the guard commit, and c55cf0ef0 the v0.33.7 source_commit)
Module branch: sonic/disk6-head-guard-import @ 9867a3806aff4ef3434f9a9e7fc0a0419d919a3d
Merged tip: 04832ec81aea1898f12eae1c64f8498fdb75ca62 (merge --no-ff)

## Files touched across modules

- module `disk6-head-guard-import` (slot 1, only module):
  - `daemon/services/disk_watchdog/actuation.py`
  - `tests/unit/services/disk_watchdog/test_skill_head_guard.py`
- integration (this lane): `.agents/shared/planning/sonic-team/disk6-repair-head-guard/HANDOFF.md` (this file only)

No other file was touched. registry.py / config.py / service.py / fences.py / scripts/* untouched.

## What changed

1. THE FIX (module 1) — `daemon/services/disk_watchdog/actuation.py:589-593`:
   the default-branch import/construction now names the REAL class
   `SQLModelProjectRepository` (daemon/repositories/project/repository.py:196,
   `__init__(self, engine)`) instead of the nonexistent `ProjectRepository`.
   Before: the import raised ImportError -> `except Exception:` (actuation.py:594)
   swallowed it with ZERO logging -> actuation.py:596
   `return _refusing("skill-head repo build failed")` = SKILL_HEAD_UNKNOWN on
   EVERY dispatch (100% refusal since v0.33.0; born broken in 2b427da72).
   After: the guard builds the three repos and proceeds to the real checker.
2. THE RIDE-ALONG (module 1) — `actuation.py:594-595`: the previously silent
   `except Exception:` now calls `logger.exception("skill-head repo build failed")`
   (module logger already existed, actuation.py:91) before the unchanged
   fail-closed `_refusing` return. The swallow is no longer silent.
3. THE TEST GAP (module 1) — `tests/unit/services/disk_watchdog/test_skill_head_guard.py:593-644`,
   new test `test_default_import_branch_does_not_refuse_repo_build_failed`:
   builds the Actuator with NO skill_repo_provider / skill_bank_repo_provider /
   project_repo_provider (the PRODUCTION construction — service.py:264-288 passes
   none), seeds `SQLModelProjectRepository(engine).ensure_system_default_project()`
   on an in-memory engine that also creates the Project + Skill tables, and calls
   `_run_skill_head_guard("disk-cleanup")`. Asserts the verdict is a real
   SkillHeadVerdict and the reason is NOT "skill-head repo build failed".
   Proven RED-then-GREEN by the coder against an exact two-token revert.

EVIDENCE — reproduced ImportError BEFORE (at base 9caf5cc9b):
```
$ /home/nea/ensemble-src/.venv/bin/python -c "from daemon.repositories.project.repository import ProjectRepository"
Traceback (most recent call last):
  File "<string>", line 1, in <module>
    from daemon.repositories.project.repository import ProjectRepository
ImportError: cannot import name 'ProjectRepository' from 'daemon.repositories.project.repository'
PASSING IMPORT AFTER: same import with `SQLModelProjectRepository` -> exit 0.
```
TEST COUNTS on the merged tree: `test_skill_head_guard.py` + `test_guard_fail_closed.py`
= 37 passed (was 19 + 17 at base); wide `tests/unit/services/disk_watchdog/`
= 793 passed, 3 failed — the 3 are PRE-EXISTING at base
(test_measurement_age_chain.py::test_pin_c_the_operator_override_mint_carries_the_samples_stamp,
test_service_no_fake_zero.py::test_pin7a_... , ::test_pin7b_...), reproduced identically
on a clean detached base worktree at 9caf5cc9b.

ANSWERS TO THE THREE QUESTIONS (with evidence; no code changed for them):

(2) CENSUS ROOT — NOT a live defect at origin/latest; ALREADY FIXED.
  Fix shape (file:line): `daemon/services/disk_watchdog/service.py:506-528`
  (`_stage_tree_census`): when the locked default-empty managed key
  `limits.disk_watchdog_stage_tree_repo` is empty, the census reads the EXPLICIT
  env tier `ENSEMBLE_STAGE_TREE_REPO`. That fallback is commit `6d4156c1f`
  ("honour the ENSEMBLE_STAGE_TREE_REPO tier + say restart in the docs"), which is
  an ancestor of BOTH c55cf0ef0 (live v0.33.7 source_commit) and origin/latest.
  The `cfg` field reading "" is BY DESIGN (it carries the managed-key value only);
  the env tier is applied in the service, not in the config dataclass.
  LIVE PROOF: the daemon running now (PIDs 3783482/3783586, booted 2027-01-01
  12:54:15Z from releases/v0.33.7) carries `ENSEMBLE_STAGE_TREE_REPO=/home/nea/ensemble-src`
  in /proc/<pid>/environ. The `census.counts == {}` in the status view is
  `disk_watchdog_alert.payload->'census'` = the LIVE-KIND census (live dispatch
  lanes), NOT the stage-tree census — it is empty because no lane was live.
  The `aged_stage_trees.refused` list you quoted is itself proof the stage-tree
  census RAN. NO code change needed; the managed key was NOT written and .env was NOT touched.

(3a) AUTO-DISPATCH OVERDUE — NOT a stale scheduler row; a CONSEQUENCE, and a
  DESIGNED gate. `next_auto_dispatch_at` is not a scheduler row: it is the watchdog's
  own per-population anti-runaway deadline written by `lane_state.record_outcome`
  (daemon/services/disk_watchdog/lane_state.py:188-200): 2026-12-25T20:31:17 +
  3600*2**(3-1) = 2026-12-26T00:31:17 (streak 3, last_outcome "unknown",
  last_reclaimed_bytes 0 — DB row `disk_watchdog_lane_state` population `host:/`).
  The deadline being in the past only opens the SPACING gate
  (`lane_state.gate_reason` -> None). Auto-dispatch is being REFUSED by the
  M2 consecutive-void cap: `fences.Fences._void_streak_cap_reason`
  (fences.py:1050-1105), called from `pre_dispatch` (fences.py:1111-1150), reached from
  `DiskWatchdogService.follow_through` (service.py:2378). streak=3 ==
  `void_streak_cap` 3 (config.py:90) with last_outcome "unknown" in _NON_PRODUCTIVE.
  The cap is NOT time-based: it lifts only when a productive lane resets the streak;
  `manual` mode bypasses it — which is exactly why the MANUAL cycle reached the
  SKILL_HEAD_UNKNOWN refusal while auto never did.
  LIVE PROOF: `disk_watchdog_alert` rows at 2027-01-01T13:27:57Z, 13:58:02Z,
  14:28:08Z carry mode "auto" and
  reasons ["consecutive-void cap: 3 consecutive unknown lanes for host:/ - dispatch
  STOPPED (operator attention required; a productive lane lifts the cap)"].
  OBSERVABILITY GAP (reported, not fixed): the status view `_spacing_view`
  (service.py:3024-3060) shows in_backoff false / reason "" when the deadline has
  passed, and does NOT surface the void-streak cap — so the status reads "overdue"
  while the cap is what bars the dispatch. Recommended follow-up.

(3b) `in-pipeline` — STALE CLAIM, THIRD FAULT (confirmed, NOT fixed here).
  `worktree_retire.py` `stage_keep_decision` (scripts/maintenance/worktree_retire.py:1122-1123)
  returns role "in-pipeline" when `version_gt(version, current)`. `version` comes from
  `stage_version_tag(base)` -> `VERSION_RE = re.compile(r"v(\d+(?:\.\d+){0,2})")`
  (worktree_retire.py:133) which matches the COMPACT tag `v032143` as ONE component
  -> `parse_version("v032143")` = (32143,) (worktree_retire.py:281-291), and
  (32143,) > (0,33,7) padded = TRUE. The tree is really v0.32.143 < current v0.33.7,
  so it should fall through to the normal ladder (successor proven, clean, pushed, D4).
  The sibling executor has the same shape (`retire_stage_trees.sh:1133-1141`).
  So the 5 keep-role:in-pipeline trees (…-wt-stage-v032143/44/45/46-dwr/47-dwr, ~163-186h)
  are mis-classified by a version-parse artifact, not by an in-flight pipeline.
  NOT fixed in this commission: it is a gate-decision change on the close-gate authority
  (different file, two implementations must not drift) and needs its own commission.
  The 6th refused tree `…-wt-ram-guard-rederive-stage` is `not-a-stage-class-member`
  because the documented close-gate stage class is the NAME GLOB `*wt-stage-*` and its
  name is `-wt-ram-guard-rederive-stage` — a recorded, by-design divergence
  (stage_tree_eligibility.py:167-180), never repaired.

(3c) THE NUMBERS — they do NOT disagree: `members` (13) is the class POPULATION
  (content predicate: detached + BOTH build-provenance sidecars; view truncated at 32);
  `aged_count` (10) is the age-only subset (AGED_FLOOR_S = 24h, informational);
  `count` (4) is the ELIGIBLE SET = the close gate's RETIRE-eligible / drain-safe
  verdicts — the only number that makes `work_due` true. 4 eligible + 6 refused
  (5 in-pipeline + 1 not-a-stage-class-member) = 10 aged <= 13 population.
  Source: stage_tree_census.py:84-103 (StageTreeCensus field docs), service.py:2977-3022.

## What is UNTESTED

- No live-daemon dispatch run: the fix is exercised only through `_run_skill_head_guard`
  and the in-process dispatch-seam tests, NOT against a running daemon. Whether the
  guard now CLEARS the real live skill-head comparison (live skill repo/bank rows and
  the actual loaded skill version) is unverified.
- The end-to-end dispatch after the guard passes: token mint, job-queue enqueue, the
  actual reclaim lane — not exercised here (only pre-existing seam tests).
- The wide disk_watchdog suite has 3 pre-existing failures at base (see above) — left
  untouched, not diagnosed here.
- The census-root and in-pipeline answers are read-only evidence (code reading, DB
  reads, /proc; no live census invocation by this lane).
- The `aged_stage_trees` live numbers (count 4 / aged 10 / members 13) are taken from
  the commission's observation; this lane did not re-run the census.
- Nothing was promoted or staged; no live behaviour change is verified until a cut lands.

## Known risks

- The 3 pre-existing disk_watchdog unit failures at base are still red on the merged tree
  (not caused by this merge; reproduced on a clean base worktree).
- Merge conflict risk: NONE encountered — the module branch base equals the integration
  base, merge was a clean ort merge (55 insertions, 2 deletions).
- AUTO-DISPATCH STAYS BLOCKED after this fix lands until a productive lane settles
  (the M2 consecutive-void cap is not time-based). A MANUAL lane (mode=manual) bypasses
  the cap and, if productive, resets the streak — until then the cap keeps auto off.
  This is a second, independent blocker beside the import bug.
- The 5 `in-pipeline` stage trees stay KEPT (mis-classified) until the third fault is
  fixed in its own commission — the "reclaimable stock" is not unlocked by this diff.
- The new log line: one ERROR-level entry (with traceback) per repo-build failure —
  expected, not noise.
- This lane did NOT push to trunk, did NOT merge to trunk, did NOT tag, did NOT stage
  (commission fences).

## How to verify

On the merged tree (branch sonic/disk6-repair-head-guard @ 04832ec81):
```
git -C /home/nea/ensemble-src-wt-disk6-repair-head-guard rev-parse HEAD       # 04832ec81...
cd /home/nea/ensemble-src-wt-disk6-repair-head-guard
/home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/disk_watchdog/test_skill_head_guard.py \
  tests/unit/services/disk_watchdog/test_guard_fail_closed.py -q            # 37 passed
/home/nea/ensemble-src/.venv/bin/python -c \
  "from daemon.repositories.project.repository import SQLModelProjectRepository; print('OK')"
git log --oneline 9caf5cc9b..HEAD                                            # the merge + the module commit
git diff 9caf5cc9b..HEAD -- daemon/services/disk_watchdog/actuation.py       # the two-token fix + log line
```
Red-then-green proof of the new test: revert the two tokens in actuation.py
(`SQLModelProjectRepository` -> `ProjectRepository`, both occurrences in the
default branch) and run the new test -> fails with reason
"skill-head repo build failed"; restore -> passes.
Pre-existing-failure check: `git worktree add --detach /tmp/x 9caf5cc9b` then run
`tests/unit/services/disk_watchdog/test_measurement_age_chain.py test_service_no_fake_zero.py`
-> the same 3 failures.

## Bash-raises used

none (no command exceeded the default 600 s bound; no raise requested or consumed).

## Complexity self-assessment

medium — one code module: a two-token import/construct correction plus one logging line
in `daemon/services/disk_watchdog/actuation.py`, plus one new test exercising the
default import branch. The rest of the commission was read-only evidence and verdicts
(census root, auto-dispatch, in-pipeline, the census number semantics). No handover
raised; the plan was assessed MEDIUM and proceeded normally.
