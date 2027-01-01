# HANDOFF — sweep-constant-cut (the Empress_Lovely_Care sweep's two ordered constants)

HANDOFF_PATH = .agents/shared/planning/sonic-team/sweep-constant-cut/HANDOFF.md
TASK = sweep-constant-cut
BASE (anchored on) = c55cf0ef0a839e23413cc431a32ebbbf2d677398  (origin/latest at cut-open = the v0.33.7 tag commit)
MERGED TIP (pre-handoff) = 1304c8274d3778c31ece781b8c40a19349730a04
DIFF RANGE (base..merged) = 9 commits, 9 files, +647/-51
INTEGRATION BRANCH = feature/sweep-constant-cut-int
MODULE BRANCHES = feature/sweep-constant-cut-m1 (6a191ffee), -m2 (aaf14caca), -m3 (1d3073a1e), -m4 (0ee5ca8c7)
FIX PASS = leader re-dispatch #1 (reviewer findings F1/F2/F3). F2 = the truthfulness
  correction in "Known risks" #2 (this was the reason for the pass). F1 = the boot-chain
  leg (module M4). F3 = the Ari-room guideline prose (module M4).
RELEASE STATE = HELD — NOT released, NOT tagged, NOT staged, NOT pushed to origin/latest.
  Derivation in "Known risks" #1.

## Files touched across modules

Union = 9 files (8 code/doc + this HANDOFF). Module file sets were DISJOINT within the
dispatch wave. NOTE the one deliberate SEQUENTIAL overlap: M2 owned the schedule test file
first; the fix-pass module M4 extended that SAME file after M2 had merged — never
concurrently.

- M1 `sweep-member-values` (tip 6a191ffee) — 2 files:
  - daemon/services/system_schedules/registry.py
  - docs/runbooks/empress-lovely-care.md
- M2 `sweep-pin-repoint` (tip aaf14caca) — 1 file:
  - tests/unit/services/test_empress_lovely_care_schedule.py
- M3 `sweep-residual-prose` (tip 1d3073a1e) — 4 files:
  - daemon/services/empress_lovely_care.py
  - tests/unit/services/test_empress_lovely_care_flag.py
  - tests/unit/services/test_empress_lovely_care_context_block.py
  - tests/unit/metrics/test_workers_busy_published_at_boot.py
- M4 `sweep-boot-chain-leg` (tip 0ee5ca8c7, fix pass) — 2 files:
  - tests/unit/services/test_empress_lovely_care_schedule.py  (extended, on top of M2)
  - docs/guidelines/guideline-ari-room.md

## What changed

### The two ordered values — ONE member definition

`_empress_lovely_care_sweep_member()` in `daemon/services/system_schedules/registry.py`
(system schedule member #2, key `empress_lovely_care_sweep_v1`). The cron lives in the
SAME member definition (`payload["schedule"]`) — there is no env var and no config file
for it. The Emperor's orders, 2027-01-01: "Reduce the threshold to 1." and "change to
2h per sweep, reduce the sweep rate."

The member's fields VERBATIM at the base (c55cf0ef):

    key            = "empress_lovely_care_sweep_v1"
    label          = "empress-lovely-care-futurer-sweep"
    owner          = "daemon.services.futurer_sweep"
    trigger_kind   = "metric"
    condition      = {"type": "metric", "metric": "ensemble_workers_busy",
                      "op": "lt", "threshold": 3, "on_no_data": "closed"}
    payload        = {"agent": "ari",
                      "message": "Empress_Lovely_Care hourly sweep — call futurer_sweep_tick "
                                 "exactly once; if it reports UNARMED or DEFERRED stop; "
                                 "otherwise read the returned status and stop.",
                      "timezone": "UTC", "recurrence": "cron", "local_time": "",
                      "instance_mode": "new_instance", "schedule": "0 * * * *"}
    description    = "Hourly while ensemble_workers_busy < 3 — the Empress_Lovely_Care flag
                      gates the row through the member's enabled_resolver (the seeder reads
                      the flag's cache, so a disarmed flag keeps the row disabled). The fired
                      Ari makes ONE tool call (futurer_sweep_tick); the daemon does the rest."

After this cut (the ONLY two value changes):

    condition      = {..., "threshold": 1, ...}        (type / metric / op / on_no_data UNCHANGED)
    payload        = {..., "schedule": "0 */2 * * *",   (every two hours)
                      "message": "Empress_Lovely_Care sweep every two hours — call
                                  futurer_sweep_tick exactly once; if it reports UNARMED or
                                  DEFERRED stop; otherwise read the returned status and stop."}
    description    = "Every two hours while ensemble_workers_busy < 1 — ..." (rest verbatim)

**WHICH OF THE TWO IS THE LIVE EFFECT:** the CRON reduction. The threshold change is
ordered but currently INERT — read "Known risks" #2 before believing any claim about the
busy gate.

`type`, `metric`, `op`, `on_no_data`, `trigger_kind`, `key`, `label`, `owner`, `agent`,
`timezone`, `recurrence`, `local_time`, `instance_mode` and `enabled_resolver` are
UNCHANGED. The metric, its selector and its op were NOT touched (settled upstream).

### The prose that names those two values moved with them

Leaving prose that names the old values would make the member lie about itself — the
exact defect class this cut exists to cure. Every such site was moved; the tree-wide
sweep for `hourly` / `< 3` / `lt 3` / `threshold: 3` / `0 * * * *` over the member's
surface now returns ZERO hits for member #2.

- member #2 docstring: "hourly" -> "every-two-hours"; "ONCE an hour" -> "ONCE every two
  hours"; "(``ensemble_workers_busy`` < 3" -> "(``ensemble_workers_busy`` < 1".
- member #2 `payload["message"]`: ONLY the rate word moved. The operational instruction
  ("call futurer_sweep_tick exactly once; if it reports UNARMED or DEFERRED stop;
  otherwise read the returned status and stop.") is byte-identical, and the message
  still names `futurer_sweep_tick` exactly ONCE.
- member #2 `description`: "Hourly while ensemble_workers_busy < 3" -> "Every two hours
  while ensemble_workers_busy < 1".
- the module-level comment above `EMPRESS_LOVELY_CARE_SWEEP`.
- `docs/runbooks/empress-lovely-care.md` — 7 sites: the scope line, the §1 advice bullet,
  the §4 readiness gate (`< 3` -> `< 1`), the §5 row (cron + condition JSON), the §8
  "Fidelity loss (verbatim)" block ("3 = three concurrently-held tasks..." -> "1 = one
  concurrently-held task..." and '"less than 3 job"' -> '"less than 1 job"'), and the
  dated §10 arming-hold bullet (the DATE and the substance kept).
- `daemon/services/empress_lovely_care.py` — the POLICY BLOCK the Empress flag shows to
  Ari ("- Read the hourly futurer sweep's advice — ..." -> "... the every-two-hours
  futurer sweep's advice ..."). This is the surface the flag actually feeds to Ari, so
  leaving "hourly" there would have been the loudest remaining lie.
- `tests/unit/metrics/test_workers_busy_published_at_boot.py` — module DOCSTRING only
  ("gates its fire on ... (``lt 3``)" -> "(``lt 1``)"). That file has NO assertion on the
  threshold; none was added.
- `docs/guidelines/guideline-ari-room.md` (fix pass, F3) — the two rate phrases that name
  the sweep (the `@tag` exception bullet at ~L41 and the "the sweep is the proof" bullet at
  ~L192): "the hourly futurer sweep" -> "the every-two-hours futurer sweep". Nothing else
  in that file changed; `git grep -i hourly` on it now returns ZERO hits.

### The pins — re-pointed, never deleted, never weakened

`tests/unit/services/test_empress_lovely_care_schedule.py`:

- `EMPRESS_CONDITION` threshold 3 -> 1; its comment now names the Emperor's 2027-01-01
  order. Guard meaning kept: "the member ships EXACTLY this condition".
- `EMPRESS_MESSAGE` re-pointed byte-for-byte to the new payload message. Guard meaning
  kept: "the payload carries the fired Ari's ONE tool call".
- `test_the_condition_is_the_council_binding` — the WHOLE-condition assertion and every
  `on_no_data` / `metric` / `trigger_kind` / `type` assertion are KEPT; only the threshold
  moved.
- `test_the_payload_is_the_hourly_ari_pass` RENAMED
  `test_the_payload_is_the_bi_hourly_ari_pass`; `schedule == "0 */2 * * *"`; the
  ONE-tool-call count assertion KEPT.
- `test_the_condition_parses_with_the_real_parser` — `threshold == 3.0` -> `1.0`; every
  other assertion KEPT.
- `test_the_row_fires_while_the_system_is_idle` — re-pointed to the new boundary: busy=0
  => "fire" and `observed == float(busy)`.
- `test_the_row_skips_at_three_busy_workers` RENAMED
  `test_the_row_skips_at_one_busy_worker` and PARAMETRIZED over [1, 2, 3] — TIGHTER than
  the old single case at 3: each => "skip" with `reason == "comparison_false"`.
  Net coverage at the boundary went from (fires 0,1,2 / skips 3) to (fires 0 / skips 1,2,3).
- The module docstring was re-pointed too (`lt 3` -> `lt 1`, the hourly payload, "fires
  below 3, skips at 3").

MEMBER #1's pins DID NOT MOVE: `test_the_frozen_snapshot_is_intact`,
`test_member_one_matches_the_frozen_snapshot`, `test_member_one_carries_no_resolver`,
`test_the_member_one_source_is_untouched`, `BASE_MEMBER_ONE_SNAPSHOT_JSON` /
`BASE_MEMBER_ONE_SNAPSHOT_SHA256`, the boot-order pins and the reconcile / drift-fight
legs are untouched. `BASE_MEMBER_ONE_SNAPSHOT_JSON` contains `"threshold": 1` and
`"schedule": "0 * * * *"` — those are MEMBER #1's own values (the disk watchdog) and were
deliberately NOT "fixed". Verified: member #1's diff is ZERO hunks.

M3's re-points in the flag/context-block files are byte-count pins whose NUMBERS move
because the policy text got 9 bytes longer: the ON body 1163 -> 1172 and the wrapped ON
block 1202 -> 1211, plus the three prose lines that carried those same numbers (they
would otherwise have been the self-lying-prose defect again). Every guard meaning is
preserved: the ON body is still pinned to an EXACT byte count, and the sweep bullet still
has to declare the verbs it names. The rendered ON block measures 1211 bytes against the
2048-byte `EMPRESS_LOVELY_CARE_BLOCK_MAX_BYTES` — 837 bytes of headroom.

### The three acceptance legs

(a) RED-on-pre-fix — `test_the_drift_contract_carries_the_ordered_threshold` reads the
condition out of `reg.EMPRESS_LOVELY_CARE_SWEEP.expected_config()` and asserts
`threshold == 1`. It is RED on any tree whose registry still carries the pre-order `3`.

(b) THE BOOT-CONVERGENCE LEG — `test_the_order_reaches_a_live_row_through_the_drift_path`
builds a row that still carries the pre-order threshold and the pre-order cron, asks the
seeder's OWN drift path which keys drifted, then drives the seeder's OWN repair path and
reads the REPAIRED row back. `config_json()` is a FLAT dict (payload fields + "condition"
+ "system_key"), so the nested threshold drifts under the TOP-LEVEL key `"condition"` and
the cron under `"schedule"`; both are asserted by MEMBERSHIP (`in`), not exact-list
equality. The seeder was DRIVEN AS IT IS — never changed to make the leg pass.

(c) THE BOOT-CHAIN LEG (fix pass, F1) — `TestTheBootChainArmsFromThePostSeedRow` in the
SAME file (no new file, no new pack). It pins that the ADAPTER is armed from the POST-SEED
row:
  - `test_the_adapter_arms_from_the_post_seed_row`: creates a PRE-ORDER row (threshold 3,
    cron `0 * * * *`), drives the REAL boot pass in its exact order (seeder first with
    `start=False`, then the reconcile) with its OWN recorder on
    `scheduling_service._rebuild_register_start` that CAPTURES the `row` argument, then
    constructs the REAL `SchedulerAdapter(config=captured_row, on_message=<noop>)` and
    asserts `_condition.threshold == 1.0`, `_condition.op == "lt"`,
    `_condition.metric == "ensemble_workers_busy"`, `_condition.on_no_data == "closed"`,
    `_cron_expression == "0 */2 * * *"` and `_schedule_type == SCHEDULE_TYPE_CRON`. Plus:
    the seeder never arms (`captured == []`), the arm runs exactly ONCE, the captured row
    is the re-read POST-SEED row (threshold 1, the armed cron, `system_key`), and the
    stored row ends `enabled is True`.
  - `test_the_reconcile_re_reads_the_row_before_the_arm_call`: SOURCE ORDER inside
    `_reconcile_empress_lovely_care_schedule` — `find_system_row` appears BEFORE
    `_ensure_empress_lovely_care_adapter_started`, so the adapter can only ever be armed
    from the POST-SEED row.
  The existing `test_the_boot_order_is_seed_then_reconcile` pin is UNTOUCHED (verified: no
  diff hunk touches it). The adapter, the condition parser, the seeder and the manager
  were NOT changed — the leg drives them as they are.

### What was NOT changed

The metric, the selector, the op, the trigger kind, the enabled_resolver; member #1;
the seeder's drift logic; the `SchedulerAdapter`'s condition parsing and arming; the
boot seeder's wholesale repair; `daemon/services/futurer_sweep/**`; the tool registry;
`daemon/tools/instance.py`; `daemon/services/schedule_condition.py`;
`daemon/services/metrics_query/wiring/w2.py`; `daemon/manager.py`; `daemon/services/scheduling_service.py`.
No migration file was touched, so the migration delta is EMPTY. The four version sites are
still `0.33.7` — no version bump, no CHANGELOG entry, no tag, no stage (release HELD).

## What is UNTESTED

- NO daemon boot, NO live DB, NO live schedule fire, NO daemon restart, NO arming, NO
  env write, NO schedule mutation. The convergence leg runs in-process against a REAL
  file-backed SQLite `source_configs` table — it never converged a LIVE row.
- The cron `"0 */2 * * *"` was NEVER exercised through a croniter/scheduler FIRE. The pins
  assert the payload string and `_cron_expression`; no next-fire instant was computed or
  asserted.
- The boot path's wholesale repair (`config={**config, **defn.expected_config()}`) was
  NOT exercised end-to-end through a real daemon boot — only `_converge_existing` and the
  in-process boot pass were driven.
- The registry's `_create_adapter_from_config` builder itself is NOT directly driven: the
  boot-chain leg's recorder replaces `_rebuild_register_start` and the leg constructs the
  real `SchedulerAdapter` from the CAPTURED row (the same object that builder receives).
- The §8 runbook edits, the guideline edits and the two docstring edits were verified by
  diff + tree-wide grep only; no doc linter ran.
- The full repo suite was NOT run. Only the registered pack
  `empress_lovely_care_unit_test` (28 target paths) was run. No lint ran (ruff is not
  installed in the venv and the repo has no configured lint target).
- The M3 byte-count pins were re-pointed to MEASURED values, but no LIVE context-block
  delivery to Ari was exercised.
- INTEGRATION SEAMS THIS CUT DID NOT EXERCISE: the merge against the in-flight v0.33.8
  and v0.33.9 cuts was never performed (they touch none of these files, but the merge
  itself is unexercised); the release/promote path was never run; the staged artifact was
  never built.

## Known risks

1. **THE RELEASE IS HELD — this cut is NOT in `origin/latest`.** The derivation, measured
   live at the close of this lane: `origin/latest` = `c55cf0ef0a839e23413cc431a32ebbbf2d677398`
   (the v0.33.7 tag commit); newest tag on origin = `v0.33.7`; newest live release dir =
   `v0.33.7`; `daemon/__init__.py:3` at origin/latest = `0.33.7`. The v0.33.8 consult
   bundle is now PUSHED to origin (`feature/v0.33.8-futurer-consult-bundle`, tip
   `7d75b9802`) but is NOT an ancestor of `origin/latest`; v0.33.9 is not landed either.
   The commission's merge order is v0.33.8 FIRST, then v0.33.9, then this cut, and the
   newest landed version is STILL v0.33.7 — so this lane HELD: it did NOT take v0.33.8,
   did NOT merge into `origin/latest`, did NOT bump the version, did NOT write a CHANGELOG
   entry, did NOT tag, and did NOT stage. **To land it: wait for v0.33.8 and v0.33.9 to
   land, then merge `feature/sweep-constant-cut-int` on top of the NEW base (re-derive the
   anchors), bump the four version sites to the then-current slot (v0.33.10 if v0.33.9 is
   the newest landed), add the CHANGELOG entry, push `origin latest` with an explicit
   refspec, THEN the tag, THEN stage.**
2. **THE THRESHOLD LEG IS ORDERED, HARMLESS, AND CURRENTLY INERT — THE CRON REDUCTION IS
   THE LIVE EFFECT.** `lt 1` cannot change WHICH ticks fire today: the gauge it gates on
   always publishes 0. `w2._busy_count(pool)` counts
   `getattr(worker, "_current_task_id", None) is not None` over `pool._workers`;
   `WorkerPool._workers` is a `list[Worker]` (`daemon/services/worker_pool.py:1431`) and
   `_current_task_id` exists ONLY on `TaskHeartbeat` (`worker_pool.py:94`) — `Worker` is a
   plain `threading.Thread` with no such attribute. So every worker reads as free,
   `ensemble_workers_busy` publishes 0, and `lt 1` and `lt 3` BOTH evaluate TRUE. The
   threshold change therefore has NIL EFFECT until the dead seam is fixed (cut `59d5ba8f`,
   in flight). **CORRECTION (leader review F2): an earlier draft of this handoff claimed
   the busy gate is now "stricter and the window narrower" and that a busy system would
   skip a 2-hour boundary — that effect CANNOT occur while the gauge reads 0, and the
   claim is withdrawn.** When the seam IS fixed, the ordered `lt 1` becomes the stricter
   gate (fire only when truly idle) — a FUTURE consequence, not a present one. This cut
   is NOT credited with an effect it did not have.
3. **A DB-tier `condition` write stays inert.** The `SchedulerAdapter` parses the
   condition ONCE at construction and the tick evaluates the captured object, so a
   hand-written row is not repaired until the adapter is rebuilt; the boot seeder repairs
   wholesale, so the next boot converges a live row onto the new values. NOT cured by
   this cut — filed as anomaly `2fdadb23`; the cure belongs to the tool cut `0f529bef`.
   This cut did NOT touch the adapter, the condition parser, or the seeder's drift logic.
4. **A live row changes on the NEXT BOOT, not at the merge.** The seeder's wholesale
   repair rewrites the row's `condition` and `schedule` — an operator-visible change
   timed by the next daemon boot, not by this merge. The boot-chain leg (F1) now PINS that
   the adapter is armed from the post-seed row, so "the effect arrives at the next boot —
   no separate restart, no env write" is pinned rather than asserted.
5. **CHANGELOG text conflict with v0.33.9.** `feature/v0.33.9-truthfulness-trio` and
   `feature/v0.33.9-changelog` both touch `CHANGELOG.md`. The release lane must merge
   v0.33.9 FIRST and add this cut's entry ON TOP, or the two entries will conflict.
6. **The context-block byte pins are EXACT.** Any further prose edit to
   `POLICY_BLOCKS` must re-point the 1172 / 1211 pins and their prose carriers, or the
   flag's own context-block tests go red.
7. **The 7 pack base reds remain OPEN upstream.** They are pre-existing and identical at
   the base and at the merged tip (see "How to verify"); this cut neither caused nor
   fixed any of them. In particular
   `test_the_daemon_diff_is_confined_to_the_allowed_files` is RED at both trees — the
   daemon diff grew by one file (`registry.py`) and the pin did not flip.
8. **Lane infrastructure incident (no effect on the cut):** the fleet RAM budget was
   fully saturated for a window early in the lane and refused every `bash.exec` /
   `proc.exec` — anomaly `d4ca8076`. It cost setup time only; no worktree was created
   half-formed and no measurement was skipped.
9. **The boot-chain leg's harness ordering (test-level, not a product defect).** Arming
   the flag notifies the write-path callback, which schedules ONE reconcile task; if the
   empress row already existed, that task would flip the row's `enabled` (and, on an
   ordered registry, repair its config) mid-await and race the explicit boot pass. The new
   leg therefore arms the flag BEFORE the row exists and drains
   `manager._empress_lovely_care_reconcile_tasks` first. Existing legs avoid the race only
   by call ORDER. Any future leg that creates the empress row before an in-process flag
   transition will trip it.

## How to verify

    cd /home/nea/ensemble-src-wt-sweep-int        # the integration worktree (branch feature/sweep-constant-cut-int)
    git log --oneline -12
    git diff --stat c55cf0ef0a839e23413cc431a32ebbbf2d677398..HEAD

1. The two values, read out of the live member (no test needed):

    /home/nea/ensemble-src/.venv/bin/python -c "from daemon.services.system_schedules import registry as r; m=r.EMPRESS_LOVELY_CARE_SWEEP; print(m.condition); print(m.payload['schedule']); print(m.payload['message']); print(m.description[:60]); print('MEMBER1', r.SYSTEM_SCHEDULES[0].payload['schedule'], r.SYSTEM_SCHEDULES[0].condition)"

   EXPECT: `threshold` 1; `schedule` `0 */2 * * *`; the "every two hours" message;
   MEMBER1 STILL `0 * * * *` with its own metric and threshold 1.

2. The schedule file's own nodes (the re-points, the two new legs, and the boot-chain leg):

    /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/services/test_empress_lovely_care_schedule.py -q --tb=short -p no:cacheprovider

   EXPECT: **32 passed** (30 before the fix pass + the 2 boot-chain nodes).

3. The registered pack, and the net-new-reds gate. The pack needs a `.venv` in the
   worktree (`run_tests_scrubbed.sh` execs `.venv/bin/pytest` relative to the worktree):

    ln -sfn /home/nea/ensemble-src/.venv .venv
    timeout 300 bash test/packs/empress_lovely_care_unit_test.sh

   EXPECT: `RESULT: FAIL` with exactly the 7 REGISTERED base reds and **908 passed /
   1 skipped**. That is the PASS for this pack: the pack's own contract is "net-new reds
   must be EMPTY".

   The net-new-reds proof, measured by this lane (base leg measured by restoring this
   cut's files to the base and re-running the same pack):

    BASE        leg: 7 failed, 904 passed, 1 skipped
    MERGED      leg: 7 failed, 908 passed, 1 skipped   (+4 = the two new legs + the two boot-chain nodes)
    SET DIFF (failing node ids, merged minus base): EMPTY
    SET DIFF (failing node ids, base minus merged): EMPTY

   The 7 failing node ids, identical at both trees:
   - tests/unit/test_pok_grant_pins.py::TestThePokGrantOrdering::test_ari_tail_is_preserved_after_the_grant
   - tests/unit/metrics/test_metrics_family_adjudication.py::TestNoProducerInstrumentation::test_the_daemon_diff_is_confined_to_the_allowed_files
   - tests/unit/metrics/test_metrics_family_adjudication.py::TestTheBudget::test_each_family_stays_inside_its_declared_band
   - tests/unit/metrics/test_metrics_family_adjudication.py::TestThePlanningProjectionIsNeverEnforced::test_the_f21_release_vocabulary_is_bounded
   - tests/unit/metrics/test_metrics_family_adjudication.py::TestTheF24Family::test_the_f24_metric_declares_the_closed_label_space
   - tests/unit/metrics/test_metrics_family_adjudication.py::TestTheF24Family::test_the_f24_band_is_134_plus_26_headroom
   - tests/unit/metrics/test_metrics_family_adjudication.py::TestTheF24Family::test_the_measured_total_is_646_under_the_cap

   That is EXACTLY the registered in-scope base set (6x test_metrics_family_adjudication
   + 1x test_pok_grant_pins ari tail).

4. The RED evidence (the non-vacuity proof). Measured by this lane at the merged tip:
   (a) The threshold leg — the base leg was run with this cut's files at their base state
   and produced 7 failed / 23 passed on the schedule file alone, exit code 1:
   - `test_the_drift_contract_carries_the_ordered_threshold` — `assert expected["condition"]["threshold"] == 1` -> `E assert 3 == 1`
   - `test_the_order_reaches_a_live_row_through_the_drift_path` — `assert "condition" in drift, drift` -> `E assert 'condition' in []`
   - plus the re-pointed pins (`test_the_condition_is_the_council_binding`,
     `test_the_payload_is_the_bi_hourly_ari_pass`,
     `test_the_condition_parses_with_the_real_parser`,
     `test_the_row_skips_at_one_busy_worker[1]`, `[2]`).
   (b) The BOOT-CHAIN leg — with `daemon/services/system_schedules/registry.py` restored to
   the base (member carries threshold 3), the new class measures **1 failed, 1 passed**:
   `TestTheBootChainArmsFromThePostSeedRow::test_the_adapter_arms_from_the_post_seed_row`
   fails on `assert adapter._condition.threshold == 1.0` -> `AssertionError:
   ScheduleCondition(... threshold=3.0 ...) assert 3.0 == 1.0` (pytest exit 1); the
   source-order sibling passes on both trees by design (it pins ORDER, not value).

5. The mutation proof (both directions):
   - threshold 1 -> 3: 6 nodes RED, including the drift-convergence leg (drift became
     `['schedule']`, so `'condition' in ['schedule']` fails) and the boot-chain leg.
   - cron "0 */2 * * *" -> "0 * * * *": 2 nodes RED, including the drift-convergence leg
     (drift became `['condition']`, so `'schedule' in ['condition']` fails).
   - M3's bullet reverted alone: 4 nodes RED (the ON_TEXT byte-exact equality, the byte
     cap, the normal-block byte identity, and the sweep bullet's verb-coverage leg).
   - ARM STEP broken (`_ensure_empress_lovely_care_adapter_started` made to return early):
     the boot-chain leg REDs on `assert len(captured) == 1` -> `AssertionError: []`.

## Bash-raises used

NONE. Every bash call stayed inside the default 600 s ceiling. The long legs (the
registered pack at the base and at the merged tips, ~150-190 s each) ran as background
`proc` processes, never as blocking bash calls. The tool layer refused several calls
outright under fleet RAM pressure (anomaly `d4ca8076`) and refused a paired
stage+commit — those were split or retried, not raised; no raise was consumed, so this
section is empty by design and not by omission.

## Complexity self-assessment

**medium** — the two-value change itself is small and well-fenced, but the commission was
not a one-line edit: the member's prose had to travel with the values across four surfaces
(the registry member, the operator runbook, the context block the Empress flag feeds to
Ari, and the Ari-room guideline), a pin FILE of ~1093 lines had to be re-pointed without
weakening a single guard (including a byte-count pin family whose numbers move when prose
moves), and the acceptance legs had to be proven NON-VACUOUS by running them RED on the
pre-fix tree and then mutation-proving them in both directions — including the fix-pass
boot-chain leg that drives the REAL `SchedulerAdapter` from the row the arm path actually
receives. The blast radius had to be censused before the split (which is how the
residual-prose module M3 came to exist at all). One fix pass was spent on a leader review
(one truthfulness correction to this file plus the boot-chain leg); no escalation was
warranted: the coupling was bounded, the seeder and the adapter were driven rather than
changed, and no fenced file was touched.
