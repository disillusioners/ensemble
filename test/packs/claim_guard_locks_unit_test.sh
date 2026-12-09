#!/usr/bin/env bash
# Test Pack: claim_guard_locks_unit_test — claim-side guard + job lock primitives
# + seam invariants
#
# Purpose: Single-pack regression over the three primitives that back the
# JobProcessor admission path. The claim-side NOT EXISTS guard
# (``TaskRepository.claim_pending_task``) interacts with job-locks and
# admission-state transitions, so the three test files are run together as
# one repo-layer blast-radius pack.
#
# Files covered:
#   1. tests/message_queue_redesign/test_task_repository.py
#      — claim_pending_task guard semantics, queue-admission guarantee
#        (the ``NOT EXISTS queued JobItem WHERE job_id = task.work_id``
#        predicate that refuses every claim when queued JobItems exist).
#   2. tests/job_queue/test_lock_repository.py
#      — JobLock primitives (acquire/release/observe/serial integrity).
#   3. tests/job_queue/test_seam_invariants.py
#      — cross-component seam invariants (admission/lock/task boundaries).
#   4. tests/unit/job_queue/test_joblock_holder_derived_reclaim.py
#      — the HOLDER-DERIVED job-lock reclaim criterion (seam
#        ``job-lock-reaper-act``): the ported Pattern-(h) liveness
#        verdict (the discounted mission-live guard + the (h)
#        instance-inflight probe), LEG 1 / LEG 2, the DELETE-only
#        transaction (the CRUX: a LEG-2 reclaim never finalizes the
#        JobItem), the in-transaction TOCTOU re-check, idempotency, the
#        slot-release visibility to the REAL admission check
#        (``JobRepository.start_job_atomic_with_lock``), report-only
#        mode, queue scoping and the fail-closed census gate.
#   5. tests/unit/job_queue/test_joblock_holder_derived_reclaim_refusals.py
#      — the criterion's FAIL-CLOSED REFUSAL VOCABULARY (seam
#        ``job-lock-reaper-act``): one named token per failure mode —
#        the holder-side refusals (``holder_state_missing``,
#        ``holder_not_recorded``, ``holder_state_unreadable``,
#        ``inflight_probe_unreadable``, ``holder_liveness_error``,
#        ``holder_liveness_timed_out``, ``holder_liveness_unwired``),
#        the job-side refusals (``backing_task_missing``,
#        ``backing_task_not_terminal``, ``backing_task_unreadable``,
#        ``job_owner_missing``, ``job_owner_mismatch``,
#        ``job_state_unknown``, ``lock_queue_mismatch``), the bus
#        refusals (``bus_pending``, ``bus_unavailable``) and the
#        census-error tokens. Split out of file 4 on 2026-12-09 (the
#        37-node file ran 108.48 s against the house's 120 s per-file
#        cap — a 10 % margin that becomes a flake on the next node).
#   6. tests/unit/job_queue/test_joblock_reaper_gate_behaviours.py
#      — the GATE-BEHAVIOUR gap-fills (seam ``job-lock-reaper-act``):
#        the report-only negative arm for SET A, the repository-level
#        ``rowcount == 0`` stale-target branch, the SET A positive log
#        signal, and the tri-layer arming default (config Field /
#        manager / evaluator all default to REPORT-ONLY).
#   7. tests/unit/job_queue/test_joblock_reaper_residual_revived_before_enumeration.py
#      — the §10 RESIDUAL and its CLOSURE (seam
#        ``job-lock-reaper-act``): a holder revived BEFORE the
#        enumeration reads PROVEN DEAD, and the STATUS-FREE FRESHNESS
#        GUARD refuses it by name when the lane is armed
#        (``holder_row_fresh``) while staying INERT while it is
#        report-only (the soak's ``holder_status=running`` signal
#        survives).
#
# POSTGRESQL PARITY LANE (named here, NOT executed by this pack —
# this is a repo-layer SQLite pack):
#   tests/postgres/test_joblock_holder_derived_reclaim_pg.py
#      — the PG-dialect parity of the same criterion: the reclaim
#        COMMITS under the PROD-shape deferred constraint triggers
#        (``trg_job_locks_active_guard``,
#        ``trg_job_queue_items_active_lock_guard``), the released slot
#        is visible to the REAL admission check, and the A5 forward
#        hazard (a re-arm to ``active`` after a LEG-2 reclaim is
#        REJECTED by the active-lock guard). It runs under
#        ``-m postgres`` with the canonical PG credential
#        (``PG_TEST_PASSWORD``) against the ``ensemble_test`` scratch
#        database; it is registered by its OWN PACKS.md row (a PG leg
#        with no pack script), not by this one.
#
# This pack is the single-source-of-truth for the claim-side blast radius of
# the admission-starvation fix. If ``claim_pending_task`` semantics or the
# lock/admission seam drifts, this pack fails.
#
# Expected test count: across the seven files (varies by file; do not pin).
# Timeout: 5 minutes (300s) — repo-layer pack (no PG, no live daemon).
#   Raised from 180s on 2026-12-09: the pack's file list grew from 4 to
#   7 files (215 → 233 nodes) and the seven-file run measures 108.84 s
#   on an idle host (143.35 s under host contention) — the 180 s wrapper
#   was ~1.5× away from timing out on a loaded host.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"

echo "=== Test Pack: claim_guard_locks_unit_test ==="

cd "$PROJECT_DIR"

timeout 300s .venv/bin/pytest \
  tests/message_queue_redesign/test_task_repository.py \
  tests/job_queue/test_lock_repository.py \
  tests/job_queue/test_seam_invariants.py \
  tests/unit/job_queue/test_joblock_holder_derived_reclaim.py \
  tests/unit/job_queue/test_joblock_holder_derived_reclaim_refusals.py \
  tests/unit/job_queue/test_joblock_reaper_gate_behaviours.py \
  tests/unit/job_queue/test_joblock_reaper_residual_revived_before_enumeration.py \
  --override-ini="addopts=" --tb=short -q 2>&1

EXIT_CODE=$?

if [ $EXIT_CODE -eq 124 ]; then
  echo "RESULT: TIMEOUT"
  exit 124
elif [ $EXIT_CODE -eq 0 ]; then
  echo "RESULT: PASS"
  exit 0
else
  echo "RESULT: FAIL"
  exit 1
fi
