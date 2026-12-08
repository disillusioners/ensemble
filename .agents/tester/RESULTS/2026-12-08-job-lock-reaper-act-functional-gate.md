# Functional Gate — seam `job-lock-reaper-act` (branch `feature/job-lock-reaper-act`)

**Date:** 2026-12-08 (UTC) · **Gate tier:** 2 (diff touches `daemon/api.py`) · **Tester instance:** `c6da309e`
**Dispatched HEAD:** `93697c920` · **Base:** `e0f840878ad6dad4179b8d47ef5d0301a4bb88cc` · **Gate tip at close:** `db67f29d4`
**Tip composition:** `93697c920` (lane) + 3 TEST-ONLY commits added by this gate: `c4c292be9` (behaviour gap proofs), `706c2da89` (§10 residual pin), `db67f29d4` (PG fixture repair). Zero production-code lines changed by the gate.

## VERDICT: PASS-WITH-DISCLOSURES — merge at tip `db67f29d4`, NOT at `93697c920` alone

**Why not bare `93697c920`:** its PG parity file was RED on a real PostgreSQL instance (2 failed / 2 passed). The gate repaired it test-only (`db67f29d4`) → 4/4 passed on PG 16.15 ×3 runs, with assertions strengthened, never weakened.

### Merge conditions
1. Merge the tip `db67f29d4` (or cherry-pick the three test-only commits onto whatever lands). A merge of `93697c920` alone ships a PG suite that is red on real PostgreSQL.
2. The holder-derived leg ships REPORT-ONLY (knob default `False`). The destructive flip is an **ARMING BLOCKER**, not a ship blocker — see §5.
3. Pre-existing hygiene debts listed in §8 are NOT this seam's and are routed, not blocking.

## 1. Node counts per leg

| Leg | Result | Counts | Notes |
|---|---|---|---|
| PG parity `tests/postgres/test_joblock_holder_derived_reclaim_pg.py` | dispatched `93697c920`: **FAIL 2/4** → repaired `db67f29d4`: **PASS 4/4** ×3 | 4 collected / 4 passed / 0 failed / 0 skipped (repaired) | real PostgreSQL 16.15, isolated cluster, `current_database=ensemble_test`; see §3 |
| New unit suite `tests/unit/job_queue/test_joblock_holder_derived_reclaim.py` | **PASS** | 37 collected / 37 passed / 0 failed / 0 skipped | 108.48s standalone |
| Legacy terminality sweep `tests/job_queue/test_lock_repository.py -k TestClearStaleJobLocks` | **PASS** | 8 selected (28 deselected) / 8 passed | always-on sweep, no regression |
| Registered pack `test/packs/claim_guard_locks_unit_test.sh` | **PASS** rc=0 | 215 passed / 0 failed / 0 skipped / 0 deselected | 104.78s under host contention; per-file 74/36/68/37 |
| Gate-behaviour pin file `test_joblock_reaper_gate_behaviours.py` (new, `c4c292be9`) | **PASS** | 4 / 4 | behaviours 2, 4, 6 |
| Residual pin file `test_joblock_reaper_residual_revived_before_enumeration.py` (new, `706c2da89`) | **PASS** | 6 / 6 | §10 named residual |
| `concurrency_atomic_unit_test` (ensure.md Core) | raw **rc=1** → quarantine-adjudicated **PASS** | 5 failed / 94 passed / 74 skipped | all 5 reds PRE-EXISTING, base-proven; see §6 |
| Tier-2 whole-tree census | **NET-NEW = 0** (post-ladder) | 44903 collected; HEAD 43810P/566F/103E/406S/6xfail; reds 669 HEAD vs 558 BASE; head-only 111 → 0 after ladder | see §7 |

## 2. The 7 required behaviours — each with its negative case

| # | Behaviour | Proof (node ids) | Negative case | Verdict |
|---|---|---|---|---|
| 1 | ALIVE holder NOT reaped — both legs | `test_alive_holder_is_not_reaped_on_leg1` (:382), `…_on_leg2` (:420), `test_holder_with_a_live_descendant_is_not_reaped` (:450) | row survives + exact HOLD token (`HOLDER_HAS_LIVE_WORK` / `HOLDER_MISSION_LIVE`); real (h) inflight probe, no mock of the thing under test | PROVEN |
| 2 | Holder JobItem terminal → reclaimed (LEG 1) | `test_terminal_job_with_dead_holder_is_reclaimed` (:538); report-only negative arm gap-filled `test_gate2_report_only_enumerates_set_a_and_frees_nothing` | report-only → row survives; holder ALIVE → survives (behaviour 1) | PROVEN (1 gap filled) |
| 3 | Holder dead + JobItem `active` → reclaimed (LEG 2) | `test_leg2_wedge_with_dead_holder_is_reclaimed` (:566) — synthetic wedge: `admission_state='active'`, holder RUNNING-stalled (own status discounted), no live task row, backing task ORGANIC terminal, bus quiet via the REAL gate; death proven by a REAL `evaluate_mission_live` walk (guard NOT monkeypatched) | alive holder → survives; backing task not terminal → exact `REFUSAL_BACKING_TASK_NOT_TERMINAL` (:1096); bus pending/unavailable, owner mismatch, missing backing task each refused by name | PROVEN |
| 4 | Idempotent — second pass frees nothing | `test_reclaim_is_idempotent` (:720) + rowcount-0 stale-target branch gap-filled `test_gate4_second_pass_over_stale_targets_is_a_noop` (real `reclaim_locks(targets)` again → `reclaimed==0`, `slots_verified==0`) | phantom `reclaimed==1` / phantom slot-verify / raise on stale target → RED | PROVEN (1 gap filled) |
| 5 | Slot release VISIBLE to the admission check | `test_slot_release_is_visible_to_the_admission_check` (:741) — the REAL `JobRepository.start_job_atomic_with_lock` (repository.py:3746; `INSERT … ON CONFLICT DO NOTHING` / `INSERT OR IGNORE`, wins on `rowcount==1` at :3858): pre-reclaim `acquired is False`, post-reclaim `acquired is True`, `admission_state==ACTIVE` | a reclaim that failed to free the slot → the post-arm INSERT conflicts → RED; on PG the repaired node adds a negative control (probe also refuses a NON-reclaimed lock row) | PROVEN |
| 6 | REPORT-ONLY reclaims nothing but LOGS SET A and SET B | SET B `test_report_only_sweep_logs_the_enumeration` (:827); SET A + default pin gap-filled `test_gate6_report_only_sweep_logs_set_a_and_frees_nothing` (`mode=report_only`, `set_a=1`, `leg=terminal_job`, lock_id, holder, `reclaimed=0` in caplog) + `test_gate6_arming_knob_defaults_false_at_all_three_layers` | positive log signal asserted, not absence of delete; zero rows freed asserted | PROVEN (1 gap filled) |
| 7 | No lock in another queue's population touched | `test_scoped_reclaim_never_touches_another_queue` (:866), `test_unscoped_reclaim_never_frees_another_queues_alive_lock` (:903) | q2's lock survives in both scoped and unscoped modes | PROVEN — see disclosure D4 |

## 3. PG parity — the verification gap (detail)

**Dispatched state (`93697c920`): 2 failed / 2 passed, rc=1, deterministic ×2.**
- `test_leg2_dead_holder_reclaim_commits_under_prod_triggers_pg` FAILED at test line 322 (`try_acquire_slot("probe-after")`) — AFTER every reclaim assertion (lines 313–321) passed: the reclaim COMMITTED under the PROD-shape deferred triggers (`reclaimed==1`, `slots_verified==1`, lock row deleted). The post-reclaim probe's fixture was invalid: `job_locks row requires admission_state=active (instance_id=other-inst)` from `job_locks_active_guard()`.
- `test_rearm_after_leg2_reclaim_is_rejected_by_the_active_lock_guard_pg` FAILED at line 455 (seed commit) — the documented hazard fires (`admission_state=active requires a job_locks row` from `job_queue_items_active_lock_guard()`) but during SEEDING, before the node's `pytest.raises` block.
Both reds = the lane's own PG test-file fixture shapes violating the prod-shape triggers, NOT the criterion.

**Repair (`db67f29d4`, test file only, +173/−26):** `_seed_probe_contender()` (live Instance + ACTIVE message-kind JobItem, exempt from the mirror guard so it commits alone and keeps the probe inside the production `try_acquire_slot` path); `_seed_active_task_job_with_lock()` (task-kind ACTIVE JobItem + lock row in ONE transaction — the two guards are mutual and deferred, so two separate commits can never satisfy the pair); 3 read-only proof helpers. AST-level assertion census: 18 → 22 asserts; the only 2 "replaced" are the same two probes with a trigger-valid contender; +4 strengthens (losing admission leaves no row / winning creates one; JobItem still `active` after the reclaim; rejection names `job_queue_items_active_lock_guard`). Negative control (scratch script, importing the test's own helpers): with the flag OFF the probe still refuses (`probe-before=False probe-after=False lock_still_present=True`); with the reclaim ON `probe-after=True lock_deleted=True` → the probe cannot be faked by a broken reclaim.

**Environment disclosure (deviation from the gate instruction, sanctioned):** the instruction "assert `current_database() == ensemble_dev`" could NOT be honoured — `tests/postgres/conftest.py` FORBIDDEN_DB_NAMES forbids `ensemble_dev` and the session-scoped `pg_engine` runs `drop_all → create_all → drop_all` ON ITS TARGET; following it literally would have destroyed the dev DB. The dev server's app role also cannot own the trigger functions (`InsufficientPrivilege: must be owner of function job_queue_items_active_lock_guard`; the dev server's `ensemble_test` carries role-`ensemble`-owned leftovers). The run therefore used a disposable PG 16.15 cluster (`initdb -A trust -U ensemble`, `createdb ensemble_test`, port 55432), triggers created fresh by the harness from the repo DDL, same major version as the dev server. Teardown proven (`dropdb` rc=0, `pg_ctl stop` rc=0, PGDATA removed, `pg_isready` rc=2, no listener; the pre-existing system cluster untouched).

## 4. Rulings and code-shape audit (static, read-only)

| Check | Verdict | Evidence |
|---|---|---|
| K-1 no engine tier / no maintenance tier | PROVEN | `daemon/manager.py`, `daemon/services/maintenance.py`, `daemon/services/engine/` ABSENT from the diff; the one `USE_ENGINE` hit is a docstring sentence (job_lock_reclaim.py:25) |
| K-2 no ManagedKeySpec; config knob, default False, read once at boot | PROVEN | managed-key census `== 26` (tests/test_settings_resolution.py:710); knob `daemon/config.py:2855` `default=False`, env `SERVICES_JOB_LOCK_SWEEP_HOLDER_DERIVED_RECLAIM_ENABLED`; exactly ONE functional read `daemon/api.py:1338–1340` inside `lifespan` (boot); plumbing manager:78 → :104 → reclaim.py:514 |
| K-3 terminality DELETE byte-identical + ALWAYS-ON | PROVEN | lock_repository.py diff = 2 hunks, only `−` lines are 2 import lines; `clear_stale_job_locks` :307–342 and `_ACTIVE_JOB_IDS_SUBQUERY` :70–74 untouched; api.py 1 hunk (ctor only); `JobLockSweepService(...)`+`.start()` unconditional :2270–2274 |
| No `DELETE … RETURNING` | PROVEN | 8 `RETURNING` hits all docstring prose; count via `rowcount` :482–486 → :508–509 |
| Dialect branching | PROVEN | `dialect = self.engine.dialect.name` :463; `" FOR UPDATE" if dialect == "postgresql"` :564–571; ONE `engine.begin()` :464; slot guard `SELECT COUNT(*) … (project_id, queue_id, lock_slot)` raises `JobLockSlotNotReleased` :487–506; txn = 3 SELECT + 1 DELETE + 1 SELECT COUNT (DELETE-only) |
| Admission site shape | PROVEN | repository.py:3746; PG `ON CONFLICT … DO NOTHING` :3819–3830 / SQLite `INSERT OR IGNORE` :3831–3841; win `rowcount==1` :3858; no count-then-admit precheck |
| Report-only log signal | PROVEN | one INFO call per candidate, sweep.py:307–322: `reclaim candidate leg=%s lock_id=%s job_id=%s instance_id=%s slot=%s queue=%s/%s admission_state=%s holder_status=%s — %s`; summary :294–306; gate-off early return reclaim.py:1177–1180 and :1260–1270 |
| dev.sh graceful shutdown; no sync DB on loop | PROVEN | dev.sh:159 `--timeout-graceful-shutdown 10`; every async→DB hop `await asyncio.to_thread(...)` (reclaim.py :663/:687/:829/:857/:1024/:1230; manager :179–:432); 0 raw engine calls inside any `async def` |

## 5. The §10 named residual — pinned, adjudicated

Pin file `tests/unit/job_queue/test_joblock_reaper_residual_revived_before_enumeration.py` (6/6, `706c2da89`): a holder revived BEFORE enumeration (non-terminal status, post-revival `updated_at`, no task row, no descendant) **IS judged PROVEN DEAD**, is enumerated in report-only (log carries `holder_status=running`), and IS reclaimed when armed; control: same freshness WITH a live task → HELD; the `updated_at` change detector is blind (snapshot == txn-time value).
- **Q: can report-only flag a LIVE holder as reclaimable? YES** — status-live holder, `holder_status=running` in the candidate log. It is COUNTABLE: the soak counts candidates with non-terminal `holder_status`.
- **Revival lane that produces the shape:** `daemon/manager.py:13036 _revive_terminal_instance` — bare row write, NO task row (the `send_message` lane creates the task in the same txn and is caught by the inflight probe).
- **No guard catches it:** PHASE A recomputes the same verdict; PHASE B change detector compares a post-revival snapshot; inflight/descendant probes find nothing.
- **Adjudication: ARMING BLOCKER, not a ship blocker.** Report-only frees nothing (early return before `reclaim()`); LEG-1 exposure is duplicated by the always-on legacy sweep (`clear_stale_job_locks` reads `instances` nowhere); LEG-2 requires an organically terminal backing task; the txn is DELETE-only. Before ANY arming: soak and count non-terminal `holder_status` (note D3); the status-free mitigation (an `updated_at`-freshness race guard in the `strand_past_race_guard` idiom, seconds-scale, zero new queries) is implementable without reading `Instance.status`.

## 6. ensure.md Core

| Requirement | Status | Evidence |
|---|---|---|
| No regressions in changed packs | PASS | `claim_guard_locks_unit_test` 215/0 |
| Deadlock / concurrency integrity (`concurrency_atomic_unit_test`) | PASS — quarantine-adjudicated; raw rc=1 | 5 reds = `tests/test_instance_metadata_atomic.py` ×5, QUARANTINE.md row 156 (QUARANTINED, not RESOLVED); **base-proven**: 3/3 FAIL at `e0f840878`, `93697c920`, `706c2da89`, FAILED-set digest `4d03eb47c076c5c8` identical across 3 legs × 4 loading shapes; introducing commit `5260bfa37` (2026-10-21, `commit()` moved after `get()` → expire-on-commit detachment) is an ancestor of the lane's base; lane diff reach into `daemon/repositories/instance/` = EMPTY |
| No sync DB calls on the loop | PASS by construction; coverage gap D7 | §4 last row |
| `dev.sh` `--timeout-graceful-shutdown 10` | PASS | dev.sh:159 |

## 7. Tier-2 net-new census

Collection `44903/46207 tests collected (1304 deselected)`; `grep '::'` = 44903 → counts agree (non-vacuous). Shards 14 pshards (13×3300 + 1913) + 78 serial = 44891; + 12 excluded (`test_message_api_cost.py`, pin `regression_performance`) = 44903. Closure exact. INTERNALERROR 0, HARD ABORT 0 both legs. Comparator `sweep_digest_verdict.sh` exit **1** (raw head-only 114 bare-id / 126 grep-full; non-vacuous digests). BASE leg = all 669 HEAD-red ids re-run at `e0f840878` with the same mapping → 558 reproduce; base-only 0. **3× ladder (111 ids × 3 × 2 sides = 666 runs):** 108 order/load flakes (3× PASS at HEAD alone), 2 flaky both sides, 1 pre-existing `ImportError: cannot import name 'Checkpoint'` both legs, **NET-NEW = 0**. Root cause of the sweep-level reds: `RuntimeError: … got Future attached to a different loop` from `daemon/services/db_offload.py:188` under xdist — present on BOTH legs (230 head / 34 base occurrences); `db_offload.py` untouched by the diff. Fence identical both legs; `POSTGRES_DB=ensemble_dev_test_only` (the 4 `_test_only` fixtures allow only that or `ensemble_test_only`, with no host/port exported). Runtime ≈95 min (over the 90-min advisory — fail-loud).

## 8. Disclosures (none owned by this seam unless stated)

- **D1** Branch as dispatched shipped a red PG test file; fixed test-only (`db67f29d4`). Merge at tip.
- **D2** PG parity measured on an isolated PG 16.15 cluster with harness-created triggers, not the dev server's own instance (role ownership). The dev server's trigger copies were not exercised; the `ensemble_dev` table count could not be directly confirmed (probe role auth failed) — structural assurance only (`PG_TEST_DB=ensemble_test`, port 55432, fence refuses `ensemble_dev`/`ensemble_prod` by name, dev cluster uptime continuous).
- **D3** **SET A is masked in production:** inside a real `sweep_once` the always-on legacy terminality lane frees a SET A row BEFORE the holder-derived lane enumerates it, so the report-only soak's SET A count will systematically under-report. SET B (the wedge) is the measurable signal. The SET A log test stubs the legacy lane to isolate the lane under test (the legacy deletion is separately pinned).
- **D4** Queue scoping (behaviour 7) is a constructor capability; the SHIPPED wiring (api.py:1336–1341 → manager:102–105) constructs the evaluator WITHOUT a scope → production runs unscoped over the whole `job_locks` table (same population as the legacy terminality DELETE). The production invariant is "never free an ALIVE holder's lock in ANY queue" (test :903).
- **D5** §10 residual = ARMING BLOCKER (§5).
- **D6** `concurrency_atomic_unit_test` cannot go raw-green until the out-of-scope session-boundary fix lands (`daemon/repositories/instance/repository.py` `set_metadata`/`update_title`); the pack has NO skip/deselect mechanism and its `RESULT:` line is unreachable (`set -euo pipefail` + unguarded `EXIT_CODE=$?` at :75/:84) — both pre-existing.
- **D7** Thread-identity coverage gap: the concurrency pack's thread-identity tests enumerate a HARDCODED list of 5+1 historical call sites; the new modules are NOT covered. The "no sync DB on loop" requirement holds by construction but would not be caught if regressed.
- **D8** Sweep: raw 114 → 0 post-ladder; 3 of the raw 114 are same-node suffix-pairs classified pre-existing by same-node-in-both-legs evidence (not 3× isolation — worktrees were torn down before the extra ladder). `-n 8` instead of `-n auto` (host safety). The serial shard ran `-n 8` (driver basename mismatch; 0F/0E/31S, harmless). The sweep ran concurrently with 3 small legs (load coupling; ladder decides).
- **D9** New unit file runtime 108.48s standalone (120s cap → ~10% margin) and dominates the registered pack; the pack's internal cap is 180s. Maintenance: split or trim per-test cost before it grows.
- **D10** Doc defects (pre-existing): `PACKS.md:186` cites "QUARANTINE row 154" — the dedicated row is **156** (154 is an unrelated `mcps_gateway` row); `PACKS.md:4557` per-file scope counts stale (`66/36/66/37 = 205` vs actual `74/36/68/37 = 215`); `criterion-and-arming.md` anchors the `send_message` revival at `instance_messaging.py:1486-1510` — in this tree it is `:2956-2975`.
- **D11** pytest 9.0.2 `--collect-only -q` was observed to emit zero `::` lines on one invocation (unit census; recovered with `-v`) and to work on another (sweep). Doctrine maintenance: the recipe's `grep '::'` extraction should assert node-id count == the collected summary.
- **D12** The 60–76 min worker-pool claim latency cited in the gate instruction is commission-provided, not re-derived in-tree.
- **D13** In-tree gitignored writes: `.pytest-scratch/` in the gated worktree (concurrency pack, no `ENSEMBLE_PYTEST_SCRATCH_ROOT`) and in the sweep's HEAD worktree (removed). Tracked tree stayed clean in every leg; `install-audit.jsonl` did NOT move.

## 9. Could not verify (OPEN RISKS — not passes)
- PG behaviour on the dev server's own PG instance (role-owned trigger copies) — measured on an isolated 16.15 cluster only.
- `ensemble_dev` table count after the gate — not directly confirmable (role auth); structural assurance only.
- 3 raw head-only sweep ids classified without 3× isolation (same-node-in-both-legs evidence).
- `concurrency_atomic_unit_test` script rc / `RESULT:`-line behaviour not re-verified by the base-leg worker (taken from the first measurement + QUARANTINE row 156).
- The gate-behaviour / residual / PG pin files are outside the Tier-2 sweep's HEAD (`93697c920`) by construction; each ran green on its own (4/4, 6/6, 4/4).

## 10. Worker instances
`20315318` sweep · `10dbca30` PG (first run; wedged on follow-up, retired) · `8c79d6eb` PG repair · `14f86ac3` registered pack · `ed3b760e` unit census · `2c3e431d` static · `79c49d09` behaviours · `ae465e1d` residual · `e8d4171a` concurrency pack (wedged on follow-up, retired) · `97a0e01a` concurrency base-leg proof.

## 11. Code changes made by this gate (all test-only, all committed)
- `c4c292be9` — `tests/unit/job_queue/test_joblock_reaper_gate_behaviours.py` (+283) — discriminating proofs for behaviours 2, 4, 6.
- `706c2da89` — `tests/unit/job_queue/test_joblock_reaper_residual_revived_before_enumeration.py` (+687) — the §10 residual pin.
- `db67f29d4` — `tests/postgres/test_joblock_holder_derived_reclaim_pg.py` (+173/−26) — trigger-valid PG fixtures, assertions strengthened.
- This RESULTS file + the PACKS.md row-4557 gate note.
