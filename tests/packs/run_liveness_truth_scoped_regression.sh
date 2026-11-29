#!/usr/bin/env bash
set -euo pipefail

cd /home/nea/ensemble-src-wt-liveness-truth

unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
export ENSEMBLE_SELF_ENV=dev

set +e
timeout 240 /home/nea/ensemble-src-wt-liveness-truth/.venv/bin/pytest \
  tests/unit/services/test_waiting_children_watchdog.py \
  tests/unit/services/test_waiting_children_watchdog_wake_sources.py \
  tests/unit/services/test_w_b_watchdog_liveness_gate.py \
  tests/unit/services/test_stale_running_sweep_pins.py \
  tests/unit/services/test_vgap_a5_b3_interaction.py \
  tests/unit/services/test_vgap_b3_dberror_failclosed.py \
  tests/unit/services/test_vgap_episode_hygiene.py \
  tests/unit/test_mission_record_pr2_l3_ledger.py \
  tests/unit/test_reconciler_wedge_fix.py \
  tests/test_resume_gate.py \
  tests/unit/repositories/test_source_gc_repository.py \
  --ignore=tests/packs/g7_unique_index_smoke_test.py \
  --ignore=tests/e2e/test_context_injection_hybrid.py \
  --tb=short -q
rc=$?
set -e

if [ "$rc" -eq 0 ]; then
  echo "RESULT: PASS"
  exit 0
elif [ "$rc" -eq 124 ]; then
  echo "RESULT: TIMEOUT"
  exit 124
else
  echo "RESULT: FAIL"
  exit 1
fi
