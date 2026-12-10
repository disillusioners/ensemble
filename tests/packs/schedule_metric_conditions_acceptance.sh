#!/usr/bin/env bash
# Schedule Metric Conditions Acceptance Pack (merge gate — NO xfail/skip parking).
# Runs the four feature test files for the schedule-metric-conditions commission:
#   1. tests/unit/sources/test_scheduler_condition_gate.py          (this module: gate)
#   2. tests/unit/services/test_schedule_condition.py              (slot 1: evaluator)
#   3. tests/unit/metrics/test_metrics_family_w6.py                (slot 2: metrics)
#   4. tests/unit/routers/test_schedules_condition_rest.py         (slot 4: REST)
# PRE-MERGE POSTURE: any file absent in this tree is SKIPPED LOUDLY and named
# in the conclusion block — the behavioural verdict belongs to the INTEGRATION TIP,
# never to this module tree. NO hash-comment lines inside the continued exec below:
# a hash comment inside a backslash continuation splits the command (house
# incident — a bare env dumped the environment). Per-variable POSTGRES_*/DATABASE_URL*
# scrub — never the glob form (silent no-op). ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
# pinned explicitly (never env -u on it). Never print secrets; never touch a live DB.
set -uo pipefail
export ENSEMBLE_SELF_ENV=dev
export ENSEMBLE_AUTH_ENABLED=false
unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT DATABASE_URL DATABASE_URL_POSTGRES
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export PYTHONDONTWRITEBYTECODE=1
export ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)"
cd "$(dirname "$0")/../.."
echo "[pack-fence] ENSEMBLE_SELF_ENV=$ENSEMBLE_SELF_ENV ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=$ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES ENSEMBLE_PYTEST_SCRATCH_ROOT=$ENSEMBLE_PYTEST_SCRATCH_ROOT"

# Build the test-path list, skipping LOUDLY for any absent file (pre-merge posture).
PATHS=()
SKIPPED=()
for f in \
  "tests/unit/sources/test_scheduler_condition_gate.py" \
  "tests/unit/services/test_schedule_condition.py" \
  "tests/unit/metrics/test_metrics_family_w6.py" \
  "tests/unit/routers/test_schedules_condition_rest.py"; do
  if [ -f "$f" ]; then
    PATHS+=("$f")
  else
    SKIPPED+=("$f")
    echo "[pack-skip] ABSENT in this tree (pre-merge): $f — behavioural verdict belongs to the integration tip"
  fi
done

if [ ${#PATHS[@]} -eq 0 ]; then
  echo "RESULT: SKIP — no feature test files present in this tree"
  exit 0
fi

set +e
PYTHONPATH="$PWD" timeout 600 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  "${PATHS[@]}" \
  -q -rfE -p no:cacheprovider --timeout=300
RC=$?
set -e

echo ""
echo "===== schedule_metric_conditions conclusion ====="
echo "exit_code=$RC"
echo "ran=${#PATHS[@]} files: ${PATHS[*]}"
if [ ${#SKIPPED[@]} -gt 0 ]; then
  echo "skipped (pre-merge, absent in this tree): ${SKIPPED[*]}"
  echo "NOTE: the behavioural verdict belongs to the INTEGRATION TIP, not to this module tree."
fi
if [ $RC -eq 0 ]; then
  echo "RESULT: PASS"
else
  echo "RESULT: FAIL (rc=$RC)"
fi
exit $RC