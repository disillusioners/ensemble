#!/usr/bin/env bash
set -euo pipefail

cd /home/nea/ensemble-src-wt-liveness-truth

unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
export ENSEMBLE_SELF_ENV=dev

set +e
timeout 240 /home/nea/ensemble-src-wt-liveness-truth/.venv/bin/pytest \
  tests/unit/services/test_liveness_truth_classifier_pins.py \
  tests/unit/repositories/test_task_witness_primitives_pins.py \
  tests/unit/services/test_mission_obligation_predicate_pins.py \
  tests/unit/services/test_watchdog_truth_convergence_pins.py \
  tests/unit/services/test_watchdog_wedge_ratchet_pins.py \
  tests/unit/services/test_mission_obligation_parity_pins.py \
  tests/unit/services/test_witness_anchored_recency_pins.py \
  tests/unit/services/test_resume_error_status_write_pins.py \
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
