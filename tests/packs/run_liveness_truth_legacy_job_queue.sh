#!/usr/bin/env bash
set -euo pipefail

cd /home/nea/ensemble-src-wt-liveness-truth

unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
export ENSEMBLE_SELF_ENV=dev

set +e
timeout 240 /home/nea/ensemble-src-wt-liveness-truth/.venv/bin/pytest \
  tests/job_queue/test_running_zombie_sweep.py \
  tests/job_queue/test_mission_live_guard.py \
  tests/job_queue/test_u7_s15_wave3_pins.py \
  tests/job_queue/test_watcher_loss_terminal_strand_gap.py \
  tests/job_queue/test_watcher_loss_terminal_strand.py \
  tests/job_queue/test_pattern_f_mission_live_gate.py \
  tests/job_queue/test_retry_supersede_watch_recovery.py \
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
