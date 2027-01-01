# HANDOFF — sweep-constant-cut (the Empress_Lovely_Care sweep's two ordered constants)

HANDOFF_PATH = .agents/shared/planning/sonic-team/sweep-constant-cut/HANDOFF.md
TASK = sweep-constant-cut
BASE (anchored on) = c55cf0ef0a839e23413cc431a32ebbbf2d677398  (origin/latest at cut-open = the v0.33.7 tag commit)
MERGED TIP (pre-handoff) = 4144c0204ed8bf5ae256a65b45a260cd2691b58f
DIFF RANGE (base..merged) = 6 commits, 7 files, +158/-49
INTEGRATION BRANCH = feature/sweep-constant-cut-int
MODULE BRANCHES = feature/sweep-constant-cut-m1 (6a191ffee), -m2 (aaf14caca), -m3 (1d3073a1e)
RELEASE STATE = HELD — NOT released, NOT tagged, NOT staged, NOT pushed to origin/latest. Derivation in "Known risks" #1.

## Files touched across modules

Union = 7 files. Per-module file sets are DISJOINT (no file is owned by two modules).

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

### The two new acceptance legs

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

### What was NOT changed

The metric, the selector, the op, the trigger kind, the enabled_resolver; member #1;
the seeder's drift logic; the `SchedulerAdapter`'s condition parsing and arming; the
boot seeder's wholesale repair; `daemon/services/futurer_sweep/**`; the tool registry;
`daemon/tools/instance.py`; `daemon/services/schedule_condition.py`;
`daemon/services/metrics_query/wiring/w2.py`. No migration file was touched, so the
migration delta is EMPTY.

## What is UNTESTED

- NO daemon boot, NO live DB, NO live schedule fire, NO daemon restart, NO arming, NO
  env write, NO schedule mutation. The convergence leg runs in-process against a REAL
  file-backed SQLite `source_configs` table — it never converged a LIVE row.
- The cron `"0 */2 * * *"` was NEVER exercised through a croniter/scheduler FIRE. The pin
  asserts the payload STRING; no next-fire instant was computed or asserted.
- The boot path's wholesale repair (`config={**config, **defn.expected_config()}`) was
  NOT exercised end-to-end through a real boot — only `_converge_existing` was driven
  directly.
- The §8 runbook edits and the two docstring edits were verified by diff + tree-wide
  grep only; no doc linter ran.
- The full repo suite was NOT run. Only the registered pack
  `empress_loovy_care_unit_test` (28 target paths) was run. No lint ran (ruff is not
  installed in the venv and the repo has no configured lint target).
- The M3 byte-count pins were re-pointed to MEASURED values, but no LIVE context-block
  delivery to Ari was exercised.
- INTEGRATION SEAMS THIS CUT DID NOT EXERCISE: the merge against the in-flight v0.33.8
  and v0.33.9 cuts was never performed (they touch none of these 7 files, but the merge
  itself is unexercised); the release/promote path was never run; the staged artifact was
  never built.

## Known risks

1. **THE RELEASE IS HELD — this cut is NOT in `origin/latest`.** The derivation, measured
   live at the close of this lane: `origin/latest` = `c55cf0ef0a839e23413cc431a32ebbbf2d677398`
   (the v0.33.7 tag commit); newest tag on origin = `v0.33.7`; newest live release dir =
   `v0.33.7`; `daemon/__init__.py:3` at origin/latest = `0.33.7`. The v0.33.8 consult
   bundle is STILL IN FLIGHT on a LOCAL-ONLY branch
   (`feature/v0.33.8-futurer-consult-bundle`, tip `a77bed112` at the close — it moved
   twice while this lane ran) and is NOT an ancestor of `origin/latest`; v0.33.9 is not
   landed either. The commission's merge order is v0.33.8 FIRST, then v0.33.9, then this
   cut, and the newest landed version is STILL v0.33.7 — so this lane HELD: it did NOT
   take v0.33.8, did NOT merge into `origin/latest`, did NOT bump the version, did NOT
   write a CHANGELOG entry, did NOT tag, and did NOT stage. **To land it: wait for
   v0.33.8 and v0.33.9 to land, then merge `feature/sweep-constant-cut-int` on top of the
   NEW base (re-derive the anchors), bump the four version sites to the then-current slot
   (v0.33.10 if v0.33.9 is the newest landed), add the CHANGELOG entry, push
   `origin latest` with an explicit refspec, THEN the tag, THEN stage.**
2. **The busy gate is now STRICTER AND the window is NARROWER.** `lt 1` fires only when
   the house is TRULY idle (`ensemble_workers_busy` is a GAUGE summed across the `pool`
   label, so `lt 1` means zero busy workers), and the row now fires every TWO hours
   instead of hourly. A busy system at a 2-hour boundary SKIPS that window, so the
   realised sweep rate can be materially below one sweep per two hours. This is the
   Emperor's order as given; it is recorded here because it is an operational
   consequence, not a defect.
3. **A DB-tier `condition` write stays inert.** The `SchedulerAdapter` parses the
   condition ONCE at construction and the tick evaluates the captured object, so a
   hand-written row is not repaired until the adapter is rebuilt; the boot seeder repairs
   wholesale, so the next boot converges a live row onto the new values. NOT cured by
   this cut — filed as anomaly `2fdadb23`; the cure belongs to the tool cut `0f529bef`.
   This cut did NOT touch the adapter, the condition parser, or the seeder's drift logic.
4. **A live row changes on the NEXT BOOT, not at the merge.** The seeder's wholesale
   repair rewrites the row's `condition` and `schedule` — an operator-visible change
   timed by the next daemon boot, not by this merge.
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

## How to verify

    cd /home/nea/ensemble-src-wt-sweep-int        # the integration worktree (branch feature/sweep-constant-cut-int)
    git log --oneline -8
    git diff --stat c55cf0ef0a839e23413cc431a32ebbbf2d677398..HEAD

1. The two values, read out of the live member (no test needed):

    /home/nea/ensemble-src/.venv/bin/python -c "from daemon.services.system_schedules import registry as r; m=r.EMPRESS_LOVELY_CARE_SWEEP; print(m.condition); print(m.payload['schedule']); print(m.payload['message']); print(m.description[:60]); print('MEMBER1', r.SYSTEM_SCHEDULES[0].payload['schedule'], r.SYSTEM_SCHEDULES[0].condition)"

   EXPECT: `threshold` 1; `schedule` `0 */2 * * *`; the "every two hours" message;
   MEMBER1 STILL `0 * * * *` with its own metric and threshold 1.

2. The schedule file's own nodes (M2's re-points + the two new legs):

    /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/services/test_empress_lovely_care_schedule.py -q --tb=short -p no:cacheprovider

   EXPECT: 30 passed.

3. The registered pack, and the net-new-reds gate. The pack needs a `.venv` in the
   worktree (`run_tests_scrubbed.sh` execs `.venv/bin/pytest` relative to the worktree):

    ln -sfn /home/nea/ensemble-src/.venv .venv
    timeout 300 bash test/packs/empress_lovely_care_unit_test.sh

   EXPECT: `RESULT: FAIL` with exactly the 7 REGISTERED base reds and 906 passed /
   1 skipped. That is the PASS for this pack: the pack's own contract is "net-new reds
   must be EMPTY".

   The net-new-reds proof, measured by this lane on the merged tree (base leg measured by
   restoring this cut's files to the base and re-running the same pack):

    BASE   leg: 7 failed, 904 passed, 1 skipped
    MERGED leg: 7 failed, 906 passed, 1 skipped   (+2 = the two new legs)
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

4. The RED evidence (the non-vacuity proof), reproduced by reverting the values in the
   merged tree: the base leg was run with this cut's files at their base state and
   produced 7 failed / 23 passed on the schedule file alone, exit code 1:
   - `test_the_drift_contract_carries_the_ordered_threshold` — `assert expected["condition"]["threshold"] == 1` -> `E assert 3 == 1`
   - `test_the_order_reaches_a_live_row_through_the_drift_path` — `assert "condition" in drift, drift` -> `E assert 'condition' in []`
   - plus the re-pointed pins (`test_the_condition_is_the_council_binding`,
     `test_the_payload_is_the_bi_hourly_ari_pass`,
     `test_the_condition_parses_with_the_real_parser`,
     `test_the_row_skips_at_one_busy_worker[1]`, `[2]`).

5. The mutation proof (both directions), from the module report:
   - threshold 1 -> 3: 6 nodes RED, including the drift-convergence leg (drift became
     `['schedule']`, so `'condition' in ['schedule']` fails).
   - cron "0 */2 * * *" -> "0 * * * *": 2 nodes RED, including the drift-convergence leg
     (drift became `['condition']`, so `'schedule' in ['condition']` fails).
   - M3's bullet reverted alone: 4 nodes RED (the ON_TEXT byte-exact equality, the byte
     cap, the normal-block byte identity, and the sweep bullet's verb-coverage leg).

## Bash-raises used

NONE. Every bash call stayed inside the default 600 s ceiling. The two long legs (the
registered pack at the base and at the merged tip, ~185 s and ~147 s each) ran as
background `proc` processes, never as blocking bash calls. The tool layer refused several
calls outright under fleet RAM pressure (anomaly `d4ca8076`) — those were retried, not
raised; no raise was consumed, so this section is empty by design and not by omission.

## Complexity self-assessment

**medium** — the two-value change itself is small and well-fenced, but the commission was
not a one-line edit: the member's prose had to travel with the values across three
surfaces (the registry member, the operator runbook, and the context block the Empress
flag feeds to Ari), a pin FILE of ~1093 lines had to be re-pointed without weakening a
single guard (including a byte-count pin family whose numbers move when prose moves), and
the two new acceptance legs had to be proven NON-VACUOUS by running them RED on the
pre-fix tree and then mutation-proving them in both directions. The blast radius had to
be censused before the split (which is how the residual-prose module M3 came to exist at
all). No escalation was warranted: the coupling was bounded, the seeder was driven rather
than changed, and no fenced file was touched.
