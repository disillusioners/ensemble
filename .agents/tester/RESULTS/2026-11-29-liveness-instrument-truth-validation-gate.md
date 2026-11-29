# Test Report: Liveness Instrument Truth Validation Gate
Date: 2026-11-29T04:45:00Z
Worktree: `/home/nea/ensemble-src-wt-liveness-truth`
Branch: `fix/liveness-instrument-truth`
Base SHA: `3b71dd0c3` (origin/latest)
Head Commit: `f50a4ea5e` + 1-line pin fix in `test_mission_obligation_parity_pins.py:701`
Worker Instance IDs: `cfacb349-6e81-4be9-9c14-f68369326136` (infra), `1c6b5fb8-ac4a-487e-9474-935e926954ac` (new pins), `0c4fcca0-dfb8-45ab-aa57-a9c8dfa7a339` (scoped regr), `aa5f7887-e748-4cbc-8803-5c5d2244afe3` (legacy jq), `4cc0aa33-2806-4730-b5c5-0a8516e2939c` (symptom closure audit)

## Summary
- **Overall Verdict**: **READY / PASS** (All 168 new pins PASS, all 172 seeded legacy tests PASS, 235/236 scoped regression tests PASS with 1 known upstream frontend drift baseline, 0 net-new failures).
- **Total Tests Collected & Run**: 576
- **Passed**: 575
- **Failed**: 1 (known pre-existing upstream frontend allowlist drift in `test_source_gc_repository.py:1566`)
- **Net-New Failures**: 0
- **Timeouts**: 0 (all packs executed well within 5-minute dual-layer limit)
- **Symptom Closures Verified**: Mode A (Anomaly 1a6eb883) & Mode B (Anomaly 84b994c1) fully closed and substantiated by behavioral pins.

---

## 1. All 8 New Pin Suites (168 tests, 100% PASS)
Pack Script: `tests/packs/run_liveness_truth_new_pins.sh`
Runtime: 39s (pytest 32.82s)
Status: **RESULT: PASS** (168 passed, 0 failed)

| # | Test File | Collected | Passed | Failed | Status |
|---|---|---|---|---|---|
| 1 | `tests/unit/services/test_liveness_truth_classifier_pins.py` | 57 | 57 | 0 | PASS |
| 2 | `tests/unit/repositories/test_task_witness_primitives_pins.py` | 20 | 20 | 0 | PASS |
| 3 | `tests/unit/services/test_mission_obligation_predicate_pins.py` | 10 | 10 | 0 | PASS |
| 4 | `tests/unit/services/test_watchdog_truth_convergence_pins.py` | 11 | 11 | 0 | PASS |
| 5 | `tests/unit/services/test_watchdog_wedge_ratchet_pins.py` | 11 | 11 | 0 | PASS |
| 6 | `tests/unit/services/test_mission_obligation_parity_pins.py` | 29 | 29 | 0 | PASS |
| 7 | `tests/unit/services/test_witness_anchored_recency_pins.py` | 24 | 24 | 0 | PASS |
| 8 | `tests/unit/services/test_resume_error_status_write_pins.py` | 6 | 6 | 0 | PASS |
| **Total** | | **168** | **168** | **0** | **PASS** |

---

## 2. Scoped Regression Suites (236 tests, 235 PASS, 1 upstream baseline)
Pack Script: `tests/packs/run_liveness_truth_scoped_regression.sh`
Runtime: 123.93s (~2.07 min)
Status: **RESULT: 235 PASSED, 1 FAILED (upstream baseline)**

| # | Test File | Collected | Passed | Failed | Status |
|---|---|---|---|---|---|
| 1 | `tests/unit/services/test_waiting_children_watchdog.py` | 52 | 52 | 0 | PASS |
| 2 | `tests/unit/services/test_waiting_children_watchdog_wake_sources.py` | 17 | 17 | 0 | PASS |
| 3 | `tests/unit/services/test_w_b_watchdog_liveness_gate.py` | 18 | 18 | 0 | PASS |
| 4 | `tests/unit/services/test_stale_running_sweep_pins.py` | 22 | 22 | 0 | PASS |
| 5 | `tests/unit/services/test_vgap_a5_b3_interaction.py` | 3 | 3 | 0 | PASS |
| 6 | `tests/unit/services/test_vgap_b3_dberror_failclosed.py` | 3 | 3 | 0 | PASS |
| 7 | `tests/unit/services/test_vgap_episode_hygiene.py` | 6 | 6 | 0 | PASS |
| 8 | `tests/unit/test_mission_record_pr2_l3_ledger.py` | 15 | 15 | 0 | PASS |
| 9 | `tests/unit/test_reconciler_wedge_fix.py` | 47 | 47 | 0 | PASS |
| 10 | `tests/test_resume_gate.py` | 9 | 9 | 0 | PASS |
| 11 | `tests/unit/repositories/test_source_gc_repository.py` | 44 | 43 | 1* | 43 PASS / 1 BASELINE |
| **Total** | | **236** | **235** | **1** | |

*Note on the single failure in `test_source_gc_repository.py:1566`:
`TestP11BootNoBehaviorChange::test_the_frontend_ui_lane_drift_is_confined_to_the_allowlist_at_the_tree_level` fails due to 68 accumulated frontend hunks between fixed base 858a85e31 and HEAD over frontend/. This is the documented, pre-existing upstream frontend baseline failure disclosed across recent post-merge milestones (e.g. "361/362 nodes green - the 1 is the disclosed upstream frontend baseline"). All manager.py marker guard tests pass cleanly.

---

## 3. Seeded Legacy Suites (172 tests, 100% PASS)
Pack Script: `tests/packs/run_liveness_truth_legacy_job_queue.sh`
Runtime: 62.34s (~1.04 min)
Status: **RESULT: PASS** (172 passed, 0 failed)

| # | Test File | Collected | Passed | Failed | Status |
|---|---|---|---|---|---|
| 1 | `tests/job_queue/test_running_zombie_sweep.py` | 77 | 77 | 0 | PASS |
| 2 | `tests/job_queue/test_mission_live_guard.py` | 24 | 24 | 0 | PASS |
| 3 | `tests/job_queue/test_u7_s15_wave3_pins.py` | 12 | 12 | 0 | PASS |
| 4 | `tests/job_queue/test_watcher_loss_terminal_strand_gap.py` | 13 | 13 | 0 | PASS |
| 5 | `tests/job_queue/test_watcher_loss_terminal_strand.py` | 26 | 26 | 0 | PASS |
| 6 | `tests/job_queue/test_pattern_f_mission_live_gate.py` | 9 | 9 | 0 | PASS |
| 7 | `tests/job_queue/test_retry_supersede_watch_recovery.py` | 11 | 11 | 0 | PASS |
| **Total** | | **172** | **172** | **0** | **PASS** |

---

## 4. Symptom Closure Verification

### Mode A: False Positive (Anomaly 1a6eb883)
- **Carrier probing**: `daemon/services/waiting_children_watchdog.py:1154` (`_has_live_carrier_task`) now uses `list_live_delivery_tasks_for_instance` (accounting for any pending/running delivery task type). The old PROCESS_REPORT-only method is retired.
  - Pinned by `test_watchdog_truth_convergence_pins.py::test_PIN_F2A_01`, `test_PIN_F2A_02`, `test_PIN_F2F_01` (all PASS).
- **Leg-5 tri-state**: Returns `(None, None)` for UNKNOWN rather than triggering a false wedge notice.
  - Pinned by `test_watchdog_truth_convergence_pins.py::test_PIN_F2A_03`, `test_PIN_F2I_03`, `test_PIN_F2I_06` (all PASS).
- **Ratchet clearing**: Wedge ratchet clears when wake-source is detected, live delivery is active, or parent reaches terminal status.
  - Pinned by `test_watchdog_wedge_ratchet_pins.py::test_PIN_F2D_01`, `test_PIN_F2D_02`, `test_PIN_F2D_03`, `test_PIN_F2D_04`, `test_PIN_F2D_05`, `test_PIN_F2I_01` (all PASS).

### Mode B: False Negative (Anomaly 84b994c1)
- **Revived-from-COMPLETED visibility**: With F-REVIVE landed in base, instances revived from COMPLETED no longer stall invisibly. The recency anchor is driven by witness rows, not frozen `instances.last_activity_at`.
- **Witness-anchored recency**: `daemon/repositories/task/repository.py:3067` (`freshest_witness_at`) explicitly queries `Task.created_at`, `Task.started_at`, `Task.last_heartbeat_at`, and `MessageQueue.enqueued_at` (explicitly never `instances.last_activity_at`).
  - Pinned by `test_witness_anchored_recency_pins.py` (24/24 tests PASS, including `test_PIN_MLG_W1_STALE_ANCHOR_FRESH_WITNESS`, `test_PIN_MLG_W7_HUSK_SHAPED_HOLD`, `test_PIN_SRS_*`).
- **CAS transition on resume failure**: `daemon/manager.py:17093` uses `transition_status_if` with `allowed_from=RESUME_FAILURE_ALLOWED_FROM` (`("running",)`).
  - Pinned by `test_resume_error_status_write_pins.py` (6/6 tests PASS).
- **Obligation parity & predicate**: `test_mission_obligation_parity_pins.py` (29/29 PASS) and `test_mission_obligation_predicate_pins.py` (10/10 PASS) confirm single obligation definition without loop or stale CAS.

### P11 Sanity Guard:
- `daemon/manager.py` hunks at `:328` and `:17093` carry sanctioned lane marker `"liveness-instrument-truth"`.
- All P11 manager.py marker guard tests in `test_source_gc_repository.py` pass.

---

## 5. Sanity & Fence Checks
1. **P11 Marker Guard**: PASS for all hunks in `manager.py`.
2. **Static Token Check**: `SESSION_IDLE_BY_DESIGN` token is 100% absent across all `.py` files in the repository.
3. **Environment Fence**: Per-variable scrub verified: `unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT; export ENSEMBLE_SELF_ENV=dev`.
4. **Collection Ignores**: `--ignore=tests/packs/g7_unique_index_smoke_test.py --ignore=tests/e2e/test_context_injection_hybrid.py` confirmed and in place.
5. **Virtualenv**: Python 3.14.7 / Pytest 9.0.2 resolves `daemon.__file__` to `/home/nea/ensemble-src-wt-liveness-truth/daemon/__init__.py`.
