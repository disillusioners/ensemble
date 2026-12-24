# HANDOFF — sonic-team `ari-wedge-hotfix`

**Commission:** production hotfix for the `ari` `waiting_children` chat wedge on live v0.32.142
(source_commit `adde416fc`, host ensemble-vm) **plus a full release cycle** (merge -> push latest -> tag -> stage).

- **Lane:** `fix/ari-wedge-hotfix`, base `ddfb9a903645e6b9160e31b25e45f5e53c12ac62` (= `origin/latest` at plan-open).
- **Merged + pushed + tagged tip:** `f65b23954c79ca4985c273c351a32652b5c93d98` = annotated tag **`v0.32.143`**
  (tag object `91a77c1d9465a0fd7b42f6048be119fe74109c79`, peeled `f65b23954c79…`, tagger `giter <giter@ensemble.local>`).
- **Diff range for the verification wave:** `ddfb9a903645e6b9160e31b25e45f5e53c12ac62..f65b23954c79ca4985c273c351a32652b5c93d98`
- **Staged release:** `/home/nea/agents-ensemble/releases/v0.32.143` — **STAGE ONLY, NO PROMOTE** (`releases/state.json`
  `current` is still `v0.32.142`; the flip is the operator's manual lane).

## Files touched across modules

**ari-m1-mission-live (D2, merge `2486e19d8`, slot 1 — branch tip `777c9f3a2`)**
- `daemon/services/job_recovery_service.py`
- `tests/job_queue/test_zombie_active_close_job_scope.py` (NEW)
- `tests/job_queue/test_zombie_active_close_static.py`
- `tests/job_queue/test_zombie_active_close_negatives.py` (a pre-existing pin of the OLD tree-scoped hold, rewritten)

**ari-m2-dispatch (D1, merge `996b86746`, slot 2 — branch tip `9ddc2fe06`)**
- `daemon/repositories/task/repository.py`
- `tests/unit/repositories/test_auto_continue_candidates.py`
- `tests/unit/services/test_auto_continue_interleaving.py` (a pre-existing pin of the OLD exclusion, rewritten)
- `tests/unit/test_supersession_fence.py` (the **B6 census ledger row**, exactly 1 line: the 6-member set -> the 5-member set)

**ari-m3-mapper (D5, merge `3cc169788`, slot 3 — branch tip `c2667f32f`)**
- `daemon/sources/mapper.py`
- `tests/test_sources_mapper.py`

**ari-m4-terminate (D4, merge `eec7f37fe`, slot 4 — branch tip `7b79d3c36`)**
- `daemon/routers/instances.py`
- `daemon/services/instance_lifecycle.py`
- `tests/unit/routers/test_instances_terminate_outcome.py` (NEW)
- `tests/test_api.py` (dependent: the mock manager + the new response body)
- `tests/test_instance_hard_delete.py` (dependent: the exact-body assertion)

**ari-m5-revive (D6 + assertion 7, merge `1d729f2bf`, slot 5 — branch tip `56fb36dc2`)**
- `tests/job_queue/test_revive_no_stale_claim.py` (NEW — test-only module, no production file)

**ari-m6-pack (merge `99def27e7`, slot 6 — branch tip `6c40dda59`)**
- `test/packs/ari_wedge_hotfix_regression_unit_test.sh` (NEW)
- `.agents/tester/PACKS.md` (**9 insertions / 0 deletions** — append-only, no existing row modified)

**ari-m7-release-bump (bump `f65b23954` — the lane tip; the house 5-file bump-commit convention)**
- `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py` (the version literal only), `uv.lock`, `CHANGELOG.md`

**Union across the six modules:** 18 paths (6 production files, 11 test files of which 4 are NEW, 1 pack + 1 registry row).

## What changed

1. **D2 — the pattern-(h) mission-live hold is JOB-scoped, not tree-scoped** (`job_recovery_service.py`,
   `_pattern_h_zombie_active_close()` Leg 4). The hold now fires only when the tree-scoped verdict is live **AND the job's
   OWN task is still live** — the added conjunct is `cand.task_status` (the candidate SQL joins the job to *its own* task,
   so a candidate whose own task is terminal is an orphan BY DEFINITION). Before: one long-lived child made every orphaned
   claim in that tree immortal (`examined=4 age_qualified=4 mission_live_holds=4 finalized=0` continuously from
   2026-12-22T02:58Z; jobs `cd15198f`/`dadfc166`/`03a35f87`/`4c410ae8` stuck `active` for 31 h+). **The guard call is kept** —
   it still supplies the fail-closed leg (an unprovable verdict — `error`/`timed_out` — still SKIPS and never finalises), and
   the leg ORDER, Legs 3/5/6 and the counters are untouched. `daemon/services/mission_live_guard.py` is **not modified**
   (it is shared by f2, the boot sweeps, the emission gate, the orphan release, the pre-stamp gate and the running-zombie
   healer — changing it there would have global blast radius).
2. **D1 — `waiting_children` is no longer excluded from dispatch selection** (`task/repository.py`,
   `find_auto_continue_candidates()`). ONLY that one entry was removed from the `NOT IN` list; the other five
   (PAUSED/TERMINATED/COMPLETED/ERROR/FAILED) are byte-identical. The status stays INFORMATIONAL — it is still WRITTEN
   (`child_reports.py:2147`) and still read by the waiting_children_watchdog, the scheduler's active-instance probe and the
   metrics vocabulary. **The claim-gate belt is untouched** — the bus remains the authority.
3. **D5 — a terminal instance counts as DEAD for the source mapper** (`sources/mapper.py`,
   `_mapping_instance_exists()`). The predicate now asks "row present AND status not dead" instead of mere row presence, so
   soft-terminated / `error` / `failed` instances stop swallowing messages ("Instance not found"; 66 dangling bindings on
   2026-12-24) and the next message mints a FRESH instance. The dead set is derived from
   `daemon.constants.TERMINAL_INSTANCE_STATUSES` **with `completed` deliberately excluded** (see Known risks). The
   fail-closed `except` branch (transient DB error -> trust the mapping) is preserved verbatim.
4. **D4 — `DELETE /api/instances/{id}` reports the TRUE per-node outcome** (`routers/instances.py` +
   `instance_lifecycle.py`). The soft path now returns `{terminated, terminated_ids, skipped_ids}` (the house shape of the
   sibling pause/resume endpoints in the same router); `terminated` is **False** when the requested instance was skipped as
   already-terminal. The per-node outcome rides an **optional keyword-only out-collector** on
   `terminate_instance(...)`, so the bool return type and all 10+ existing call sites are unchanged; the terminal-skip rule
   is preserved (a skipped root still terminates its live descendants). The hard-delete path is byte-identical.
5. **D6 — subsumed by D2, with its own assertion** (`tests/job_queue/test_revive_no_stale_claim.py`). A revived instance
   can only re-inherit a claim the reconciler has already finalised. This suite was **RED at its own base** (by design) and is
   **GREEN on the merged tree** — the proof that D2's fix is what closes D6.
6. **The acceptance contract is now ONE command** — the registered pack
   `test/packs/ari_wedge_hotfix_regression_unit_test.sh` runs the five acceptance suites (assertions 1, 2, 4, 5, 6 and the
   mandatory no-double-drive guard 7) and is registered in `.agents/tester/PACKS.md`.

**Gate measurements (developer's own, on the merged tree, NOT a whole-tree certification):**

| leg | result |
|---|---|
| the registered pack, at merged tip `99def27e7` | `RESULT: PASS` — **78 passed** in 33.75 s |
| the registered pack, re-run at the release tip `f65b23954` | `RESULT: PASS` — **78 passed** in 32.76 s (the bump is version-literals-only) |
| the wider blast-radius gate (16 files over the affected families) | **277 passed, 1 failed** |
| `tests/test_api.py` (M4's dependent set) | **11 pre-existing failures**, identical set at base (`11F/115P`) and at the module tip (`11F/121P`) |
| per-module, on each branch before merge | M1 42 passed; M2 210 passed / 2 pre-existing; M3 36 passed; M4 121 passed / 11 pre-existing; M5 3 passed / 1 RED-by-design; M6 pack contract probes PASS |

The **single** failure in the wide gate is **PRE-EXISTING at base** and is NOT this lane's:
`tests/unit/test_supersession_fence.py::TestP8iiShadowTerminalSetCensus::test_no_unregistered_shadow_copy_exists` —
`daemon/repositories/room/models.py:258` (`RECLAIMABLE_INSTANCE_STATUSES_FOR_ROOMS`) and
`daemon/services/disk_watchdog/owner_tap.py:93` (`TERMINAL_STATUSES`) are unregistered shadow sites **at base**; neither file
is touched by this cut. The other M2-surfaced red
(`test_auto_continue_boot_pass.py::TestLifespanEnvelope::test_api_py_wraps_pass_in_try_except`) reads only
`daemon/api.py`, which this cut does not touch — base-identical by construction.

## What is UNTESTED

- **The independent reviewer + tester wave has NOT run.** It verifies the PUSHED tip
  (`ddfb9a903..f65b23954`) after this cut. Every number above is the developer's own measurement.
- **The PG pack `tests/postgres/test_zombie_active_close_pg.py` was NOT run** — no PostgreSQL is configured in this lane
  (no `PG_TEST_*` in the environment, nothing listening on 127.0.0.1:15000-19999). The D2 change is **unexercised against a
  real PG** — only the SQLite-backed suites cover it.
- **D3 (the claim-gate staleness escape, `daemon/services/job_queue_service.py:5209`) is deliberately UNTOUCHED and therefore
  NOT covered** — the belt keeps its no-double-drive property (proven in both directions by the pack), and report §11.5
  requires it to stay untouched until D1/D2 are proven in production. **Assertion 3 of report §11.4 is N/A by design.**
- **D7 (per-queue head-of-line blocking) is NOT implemented and NOT claimed.** It is a separate P1 defect found
  2026-12-24 19:01Z, outside this commission's scope — filed as nest anomaly **`6794a930`**. The pack explicitly says so in a
  "WHAT IT DOES NOT CLAIM" block.
- **M4's service-level single-node cases** were verified by the coder via a manual script, not a pytest (the router-level
  suite covers the response contract).
- **M5's production revive path is modelled**, not exercised end-to-end (the TERMINATED->RUNNING flip plus the end-state
  assertion; the belt blocker is modelled via the `concurrency_limit=1` queue slot).
- **No live behaviour was observed.** Nothing was run against the live daemon, the live DB or `ensemble_prod`. The staged
  release has NOT been booted, smoke-tested or promoted.
- **The FE build and the PyInstaller build were run for the stage only** — no boot smoke, no `boot_smoke.sh`.

## Known risks

- **D1 + D2 change DISPATCH ELIGIBILITY.** This is the concentrated risk of the release. The claim-gate belt is the thing that
  stops two turns driving one instance, and it is untouched; assertion 7 proves both directions. But the belt is the ONLY
  guard left — if a future change relaxes it, D1/D2 widen the exposure.
- **D2's behavioural edge:** the (h) arm now finalises an orphan whose own task is terminal **even if a sibling child is
  mid-work**. That is the mandated contract; it is bounded by the 2 h age bound, the instance-scoped inflight recheck, the bus
  gate and the fail-closed guard leg.
- **D5's `completed` carve-out is a documented deviation from the commission's literal "terminal => dead" wording.** The
  coder kept `completed` ALIVE because normal end-of-mission / chat continuity / `reuse_instance` depend on revival; the house
  revive-on-send machinery explicitly revives COMPLETED instances (`instance_messaging.py:3261,3370`). **Ruling: accepted** —
  it fixes the incident's actual damage (terminated/error/failed) without shipping a user-visible continuity regression for
  every completed mission. **One line flips it** (`_DEAD_INSTANCE_STATUSES`) if the house rules otherwise.
- **D5's E1 side effect (OPERATOR-FACING, newly surfaced):** a mapping BOUND to a caller instance
  (`metadata.bound_to_caller` — the self-alarm shape) whose caller is now TERMINAL takes the **E1 fail-closed refusal**
  ("E1 refused stranger spawn") instead of returning a mapping. Fail-closed and it prevents a stranger spawn, BUT recurring
  self-alarms whose creator instance died will not fire for their intended target — **the operator must confirm this after
  re-arming the 11 stopped schedules** (report §11.6).
- **D5 performance:** the in-memory `manager.instances` fast path is no longer consulted (it carries no status), so the warm
  path now pays one indexed PK read per source-message resolution — synchronously, on the event loop, matching the file's
  existing style. Human-scale volume, but the house's `to_thread` convention for DB reads in async paths was NOT applied
  (a follow-up could convert it).
- **`test_api.py` carries 11 pre-existing failures** (async fixture / event-loop drift) and the supersession census carries 1.
  Both sets are base-identical. **They are inherited debt, not this lane's** — but the release bump touches
  `tests/test_api.py`, so a by-id comparison must be used, never a bare count.
- **The floor pair was NOT re-pinned** (deviation from the commission's literal instruction, disclosed):
  `PIPELINE_SCRIPTS_FLOOR_COMMIT` / `PIPELINE_SCRIPTS_REV` both remain `31f2a63b3537c25799427042f6dc74383d40ae38`. The stamp
  names "the merge commit that introduced the current ceremony-relevant scripts/upgrade semantics" and its documented cadence
  (D6-8) is "per release that **touches** those semantics"; this cut touches no `scripts/upgrade/**` file at all
  (`git diff --name-only` shows none), and the house precedent is unambiguous — v0.32.141 (`be79a1200`) AND v0.32.142
  (`adde416fc`) both carry the SAME value, and v0.32.142 even merged `origin/latest` into its lane (`a362781fc`) without
  re-pinning. **All three stage gate legs validated the kept value** (floor-is-an-ancestor T6.15, stamp==floor W-2/T6.4/D6-8,
  stamp-coverage). Re-pinning to this lane's merge sha would have made the stamp claim a FALSE provenance.
- **`rollback_safe=true` was set EXPLICITLY, not silently derived.** The stage refused to derive it (destructive DDL exists in
  `daemon/migrations/versions`) and required an explicit choice; the migration delta `v0.32.142..v0.32.143` is **EMPTY**
  (0 files; this cut touches no migration file), which is exactly the condition the script names for
  `ENSEMBLE_ROLLBACK_SAFE=1`. **If a future cut DOES add migrations, that choice must be re-derived, not copied.**
- **`origin/latest` is one docs commit past the tag** (this handoff, pushed after the stage). The tag stays at `f65b23954`;
  the staged release is unaffected. A future re-stage of this exact version would need a fresh tag or
  `--allow-stale-stage` (never the normal path).
- **A `#` comment inside a `\`-continued command, and `env -u POSTGRES_*`, remain the two live transcript hazards** on this
  host (both are pinned in the project's critical notes). No secret was printed and no `.env` was read in this lane.

## How to verify

Run everything on the MERGED tree (a worktree at `f65b23954c79ca4985c273c351a32652b5c93d98`, or the tag `v0.32.143`).
The ONLY working venv in this lane is the worktree `.venv` (pytest 9.0.2 / CPython 3.13.15) - the shared canonical `.venv`'s
editable `.pth` points at a FOREIGN worktree, so `import daemon` binds the wrong tree silently (POK `els-venv-01`).
Export `ENSEMBLE_SELF_ENV=dev` (the worktree carries no `.env`), pin both sweep guards from a daemon-child shell
(`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`, `ENSEMBLE_RAM_GUARD=0`), and **never** run a bare full-suite pytest
(`tests/packs/g7_unique_index_smoke_test.py` calls `sys.exit(0)` at import and aborts collection) - always
`--ignore=tests/packs` with explicit paths.

**LEG 1 - THE ACCEPTANCE CONTRACT, one command (assertions 1,2,4,5,6 + the no-double-drive guard 7):**

    PYTHON_BIN=$PWD/.venv/bin/python timeout 300 bash test/packs/ari_wedge_hotfix_regression_unit_test.sh
    # expect: RESULT: PASS, 78 passed

**LEG 2 - the wider blast-radius gate** (the 16 files listed in "What changed" measurements):
`tests/job_queue/test_zombie_active_close_{negatives,static,tokens_watchers}.py`,
`tests/job_queue/test_pattern_f_mission_live_gate.py`, `tests/unit/services/test_auto_continue_interleaving.py`,
`tests/unit/test_supersession_fence.py`, `tests/unit/services/test_boot_orphan_sweep.py`,
`tests/unit/services/test_discard_on_startup_dependency_bus_race.py`, `tests/unit/tools/test_promote_txn_hold.py`,
`tests/test_instance_hard_delete.py`, `tests/services/test_instance_lifecycle_terminate.py`,
`tests/services/test_terminate_enumerate_first.py`, `tests/unit/test_pause_resume_terminate_tree_fix_p1.py`,
`tests/unit/routers/test_stop_instance_subtree.py` -> expect **277 passed, 1 failed** (the pre-existing census debt).

**LEG 3 - the D1/D2 dispatch surface alone:** `tests/unit/repositories/test_auto_continue_candidates.py` +
`tests/job_queue/test_zombie_active_close_job_scope.py`.

**LEG 4 - by-id comparison for `tests/test_api.py`** (NEVER a bare count - 11 reds are inherited debt): run at base
`ddfb9a903` and at the tip, then compare the failure-ID SETS, not the counts.

**LEG 5 - the release artifacts:**

    git ls-remote --tags origin refs/tags/v0.32.143 'refs/tags/v0.32.143^{}'   # BOTH refs must show
    python3 -c "import json;m=json.load(open('/home/nea/agents-ensemble/releases/v0.32.143/manifest.json'));print(m['version'],m['source_commit'],m['rollback_safe'],m['binary_sha256'][:12])"
    sha256sum /home/nea/agents-ensemble/releases/v0.32.143/ensemble-prod   # must equal the manifest binary_sha256

**Release facts (for the operator):**
- **push order actually used:** `git push origin fix/ari-wedge-hotfix:latest` (fast-forward `ddfb9a903..f65b23954`)
  **FIRST**, then `git push origin v0.32.143` - explicit refspecs, never `--tags`, never force.
- **binary provenance sidecar:** `git_head=f65b23954c79ca4985c273c351a32652b5c93d98`, `git_dirty=false`,
  `build_at=2026-12-24T20:56:43Z`, `build_tool=pyinstaller:ensemble.spec`,
  `artifact_sha256=3ff586231058cf0a2340b8dbd3cbba691ba24d7132fe270be8e239328fceeb07`.
- **FE provenance sidecar:** `git_head=f65b23954c79ca4985c273c351a32652b5c93d98` (**== the bump commit, as required**),
  `git_dirty=false`, `build_at=2026-12-24T20:53:55Z`, `build_tool=npm run build:frontend`,
  `artifact_sha256=3b56cfba7c30d7b3adb9d870a3f9a0a4491a0ee3151f12a59276d33959c6a071`
  (which is also the manifest's `frontend_manifest` entry for `index.html` - cross-checked).
- **manifest:** `version=v0.32.143`, `source_commit=f65b23954...`, `binary_version=0.32.143`,
  `rollback_safe=true` (**source=explicit**, see Known risks), `known_schema_gen=20261221_000001_...`,
  `pipeline_scripts_floor_commit == pipeline_scripts_rev == 31f2a63b3...`, `scripts_pin_commit=f65b23954...`,
  and the **computed** binary sha256 **matches** the manifest.
- **The live flip is the OPERATOR's manual lane - NOT performed here.**
  `rollback.sh live --to v0.32.143` from the release-staged bundle, inside a `systemd-run` transient unit so the
  executor sits outside the daemon cgroup; procedure
  `/home/nea/agents-ensemble/.agents/shared/manual-flip-v0318-RUNBOOK.md` +
  `docs/runbooks/promote-handback-serving-green-closer.md`. Budget ~4 min of degraded startup.
  `promote.sh live` requires `--f2-verified-closed` and F2 is OPEN BY DESIGN - **never fabricate that attestation.**
- **Re-arm list (report §11.6) - do NOT re-arm from this lane:** the 11 stopped operator-level schedules, the RAM
  standing orders (`self-alarm:ram-arm-first-corrected-fire`), and the 63+ paused instances - one at a time, watching
  `readyz` and the claim counts. **Read the D5/E1 risk above BEFORE re-arming the schedules.**

## Bash-raises used

- **FE build** (`scripts/upgrade/_build_frontend.sh`: `npm ci --prefer-offline` + `ng build frontend` +
  `npm run build:qa-app`): ~190 s under an explicit 1500 s cap.
- **PyInstaller build + stage** (`scripts/upgrade/stage.sh live`, which runs `uv run python -m PyInstaller
  ensemble.spec` then the payload assembly + checksum walks over 458 agents / 106 frontend / 4930 plugins files):
  ~200 s under an explicit 1700 s cap, run TWICE - the first stopped at the `rollback_safe` derivation refusal
  (see Known risks), the second with `ENSEMBLE_ROLLBACK_SAFE=1` succeeded.
- **One command consumed the 1800 s tool-layer hard cap by MY OWN ERROR** - a diagnostic that globbed
  `/proc/*/fd/*` blocked on a FIFO. Not a sanctioned raise; it produced no evidence. Recorded because it is a raise
  consumed. (Lesson: never glob `/proc/*/fd/*`; the Close Gate occupancy scan reads `/proc/*/cwd` only.)
- Everything else stayed well under the 600 s default (the longest single test leg was 177 s).

## Complexity self-assessment

**MEDIUM** - assessed at plan-open, AFTER the one `explore()` read and the plan, BEFORE any coder was dispatched
(order: explore -> plan -> complexity verdict -> dispatch). No handover was raised and no override was needed.

Why MEDIUM and not high: each of the four production changes is small and precisely located (D2 one conjunct, D1 one
list entry, D5 one predicate, D4 one response shape + an optional out-collector), the module file sets were disjoint, and
the release cycle is standard house procedure with a known-good shape. Why not LOW: D1+D2 change **dispatch eligibility**
(the belt is the only remaining guard), D5 changes routing semantics for every source message, D4 touches a service with
10+ call sites, and the release had real contention hazards (version slot, floor-pair cadence, `rollback_safe`
derivation). The complexity was concentrated in **behaviour and judgement**, not in code volume - and four of the seven
modules needed a correction bounce (M6's pack over-claimed D3/D7; M4's contract change broke two pre-existing tests;
M1's and M2's fixes each invalidated a pre-existing pin of the old behaviour).
