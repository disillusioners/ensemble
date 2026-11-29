# Test Report: Never-Dispatched Husk Recovery Functional Gate

**Date:** 2026-11-29
**Worktree:** `/home/nea/ensemble-src-wt-husk-recovery`
**Branch:** `fix/never-dispatched-husk-recovery`
**Commit:** `db2db6a5f01de1a683c23a03448f9cb83f2b019f`
**Base:** `5cc5912f706fda7cc2793973aaf8521aceec19d1`
**Authority:** `.agents/shared/planning/never-dispatched-husk-recovery/test-strategy-tester-gate-brief.md`

---

## 1. Executive Summary & Verdict

### Overall Verdict: ✅ GO (All 6 Packs Green, Proofs 1–18 Verified, Fences Clean)

- **Total Test Packs:** 6 (5 unit/integration + 1 mutation legs)
- **Total Test Nodes Executed:** 398 unit/integration nodes + 8 mutation discrimination legs
- **Passed:** 398/398 (100%)
- **Failed:** 0
- **Mutation Legs Verified:** 8/8 (RED-then-GREEN confirmed via strict single-point mutations)
- **Original Symptoms:**
  - Proof 1 (4ae353b5 shape): Resolved. Gate 0 classifies as `BY_DESIGN_IDLE_INFERRED`, excluded from husk count.
  - Proof 10 (375b80f3 shape): Resolved. Root task failure conditionally transitions instance from `running` to `error`, logs full ids, files anomaly report. Proven RED at BASE by `AssertionError` (`assert 'running' == 'error'`).
- **Safety & Fences:** All 5 diff gates against `origin/latest` verified 100% clean. Live specimens `4ae353b5` and `375b80f3` never touched. Scratch PG tests used disposable databases with zero live contact.

---

## 2. Test Pack Results

| Pack | Location | Scope | Result | Runtime |
|---|---|---|---|---|
| `husk_recovery_d1_intake_unit_test` | `test/packs/husk_recovery_d1_intake_unit_test.sh` | 13 files, 143 nodes | ✅ PASS (143/143) | 17.81s |
| `husk_recovery_d2_detector_unit_test` | `test/packs/husk_recovery_d2_detector_unit_test.sh` | 3 files, 24 nodes | ✅ PASS (24/24) | 28.20s |
| `husk_recovery_d3_lane_unit_test` | `test/packs/husk_recovery_d3_lane_unit_test.sh` | 13 files, 190 nodes | ✅ PASS (190/190) | 19.95s |
| `husk_recovery_seam_e_unit_test` | `test/packs/husk_recovery_seam_e_unit_test.sh` | 6 files, 29 nodes | ✅ PASS (29/29) | 3.29s |
| `husk_recovery_pg_integration` | `test/packs/husk_recovery_pg_integration_test.sh` | 1 file, 12 nodes (scratch PG) | ✅ PASS (12/12) | 4.55s |
| `husk_recovery_mutation_legs` | `test/packs/husk_recovery_mutation_legs.sh` | 8 key mutation legs | ✅ PASS (8/8 RED-then-GREEN) | 26.40s |

---

## 3. Detailed Verification of Proofs 1–18

| # | Proof Description | Verification & Evidence | Status |
|---|---|---|---|
| 1 | **Original Symptom (4ae353b5 shape)** | `tests/unit/tools/test_instance_read_by_design_split.py`: Gate 0 classifies unstamped discord-root idle session as `BY_DESIGN_IDLE_INFERRED`, excluded from husks (`count == 0`), placed in `by_design_inferred`. Twin without source_type is treated as WORK husk. Stamped `none-by-design` exempt on both kinds. | ✅ PASS |
| 2 | **Simulated Inbound Loss Recovery** | `tests/unit/sources/test_registry_loss_envelope.py` & `tests/unit/services/test_dispatch_loss.py`: Loud error recorded, loss ledger row (`actor='intake'`), spool `state='lost'`. Armed re-dispatch: `RECOVERABLE_REDISPATCHABLE`, spool `enqueued`, idempotency key `inbound:{source_id}:{external_msg_id}`. Re-tick yields `echo`. | ✅ PASS |
| 3 | **Refusal on Identity-Lost (T4)** | `tests/unit/services/test_husk_recovery_instance_side.py`: Row without stamp, mapping, parent, or schedule key is refused (`refused:identity-lost`). Zero MQ/Task/JobItem rows created, status unchanged. | ✅ PASS |
| 4 | **Double-Tick Idempotency (T5)** | `tests/unit/services/test_husk_recovery_tick_acts.py`: Second tick on same row produces `echo`. Single JobItem and single act ledger row. | ✅ PASS |
| 5 | **Protected-Target Refusal (T6)** | `tests/unit/services/test_husk_recovery_instance_side.py`: chat-root, leader, and protect-marker instances yield `refused:protected`. Status and mapping unchanged, operator command rendered in detail. | ✅ PASS |
| 6 | **Lockstep Pin Green with Zero Diff** | `git diff --stat origin/latest -- tests/unit/test_pause_never_dispatched_ghosts.py` is empty (0 hunks). 8/8 tests pass. `test_never_dispatched_state_expr_fingerprint.py` (8/8) green. | ✅ PASS |
| 7 | **Mutation Legs Discriminate** | `test/packs/husk_recovery_mutation_legs.sh` drives 8 key mutation legs (M-C38, M-E1, M-E5, M-C40, M-C24c, M-C29, M-B12, M-C35) and confirms RED-then-GREEN under strict revert. | ✅ PASS |
| 8 | **Class-4 Zombie Terminalize-to-Match** | `tests/unit/services/test_husk_recovery_class4.py`: 375b80f3 shape detected and classified as `ZOMBIE_TERMINALIZE_TO_MATCH`. Observe mode is surface-only. Armed mode flips to `error` (`task_terminal_mismatch_failed`) or `terminated` (`task_terminal_mismatch_cancelled`). Completed tasks are NEVER terminalized (`SESSION_IDLE_BY_DESIGN` / `COMPLETED_NOT_LANDED_CHILD`). | ✅ PASS |
| 9 | **Gate 0 Order of Evaluation** | `tests/unit/services/test_husk_recovery_gate0.py`: Stamp present decides first (stamped `none-by-design` exempt; `inbound-message` on conversation root is candidate). Structural analysis only applies when stamp is absent. | ✅ PASS |
| 10 | **Root Failure Loud & Terminal (Seam E)** | `tests/unit/services/test_error_report_root_branch.py` (8/8) + `test_root_failure_anomaly.py` (7/7) + `test_task_failure_log_ids.py` (5/5): Root task failure flips instance to `error`, logs full ids text-free, reports anomaly. Proven RED at BASE by `AssertionError: assert 'running' == 'error'`. | ✅ PASS |
| 11 | **Torn Pairs Refuse + Surface (R10)** | `tests/unit/services/test_husk_recovery_torn.py`: T2 (instance without mapping) -> `refused:torn-instance-without-mapping`; T5 (spool payload null) -> `refused:torn-spool-payload`; T6 (stamp without spool) -> `refused:torn-stamp-without-spool`; T7 (stamp contradiction) surfaced. | ✅ PASS |
| 12 | **Manager Facade Forwards (B1)** | `tests/unit/services/test_dispatch_intent.py`: `spawn_instance` and `spawn_instance_with_mcp` forward `dispatch_intent` intact to lifecycle service, persisting in `instance_metadata`. | ✅ PASS |
| 13 | **Class-4 Does Not Ride Stranded Classifier (B2)** | `tests/unit/repositories/test_husk_recovery_class4_feed.py`: `find_terminal_task_on_non_terminal_instances` finds class-4 rows without boot_epoch short-circuit. `classify_stranded_running_instances` diff vs origin/latest is 0 hunks (byte-identical). | ✅ PASS |
| 14 | **Act Preserves Evidence & Reports Verdict (B4)** | `tests/unit/services/test_husk_recovery_terminate_evidence.py`: Terminal task row is retained. SSE `stream_status_change` and lifecycle events both emit verdict status (`error` or `terminated`). `terminate_instance` facade forwards guard params. | ✅ PASS |
| 15 | **Boot-Wiring Type Pin (A2-1)** | `tests/unit/services/test_husk_recovery_diff_gates.py`: `compose_boot_specs` cleanly combines `observer_specs` (tuple) with `native_specs` (list). Spec registered at v1; dependencies resolvable without `TypeError`. | ✅ PASS |
| 16 | **Class-4 Reachable from Canonical Tick in Both Modes (A2-2)** | `tests/unit/services/test_husk_recovery_class4.py` & `tests/unit/repositories/test_husk_recovery_class4_feed.py`: All 6 task status variants processed. Armed mode terminates failed/cancelled, ignores completed. Population pressure test with `CLASS4_CAP_PER_TICK + 1` healthy rows returns zombie. | ✅ PASS |
| 17 | **Ledger Kind Vocabulary == Design (A2-3)** | `tests/unit/repositories/husk_recovery/test_ledger_migration.py` & `test_husk_b4_residue_and_vocabulary.py` & `tests/integration/test_husk_recovery_ledger_pg.py`: 8 valid kinds, 18 classification codes verified. CHECK constraints enforced on SQLite and real PostgreSQL. | ✅ PASS |
| 18 | **Act Row Written Inside Act Transaction + Dedup (Final Fix)** | `tests/unit/services/test_husk_recovery_tick_acts.py` & `test_husk_recovery_observed_dedup.py`: In-transaction sink records append before commit. Concurrent race drops act row on rollback, allowing re-attempt. 1 observed row per boot_id. Retention pruning verified. | ✅ PASS |

---

## 4. Safety Fences & Diff Gate Verification

1. `daemon/services/engine/`: **0 hunks** (clean / empty vs origin/latest).
2. `tests/unit/test_pause_never_dispatched_ghosts.py`: **0 hunks** (byte-identical vs origin/latest).
3. `daemon/services/child_reports.py`: **0 lane hunks** in report-mint regions (4677-4705, 4901-4917, 4967, 5270-5332). Single-home ghost-state predicate refactor @ ~3577 only.
4. `daemon/services/job_feedback_observer.py`: **0 executable hunks** in failure-path region (only Seam A1 `dispatch_intent=` kwarg @ :4864).
5. `daemon/repositories/task/repository.py`: `classify_stranded_running_instances` is **byte-identical** vs origin/latest.
6. Live specimens `4ae353b5` and `375b80f3` were never contacted or targeted.

---

## 5. Artifacts Created & Committed

- `test/packs/husk_recovery_d1_intake_unit_test.sh` (mode 755)
- `test/packs/husk_recovery_d2_detector_unit_test.sh` (mode 755)
- `test/packs/husk_recovery_d3_lane_unit_test.sh` (mode 755)
- `test/packs/husk_recovery_seam_e_unit_test.sh` (mode 755)
- `test/packs/husk_recovery_pg_integration_test.sh` (mode 755)
- `test/packs/husk_recovery_mutation_legs.sh` (mode 755)
- `tests/integration/test_husk_recovery_ledger_pg.py`
- `.agents/tester/PACKS.md` (updated with measured run results)
- `.agents/tester/LESSONS/2026-11-29-husk-recovery-gate-findings.md`
- `.agents/tester/RESULTS/2026-11-29-husk-recovery-gate.md`
