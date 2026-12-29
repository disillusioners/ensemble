#!/usr/bin/env bash
# Test Pack: empress_lovely_care_unit_test
set -u

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (cannot cd)"; exit 1; }

PYTHON_BIN=""
for cand in "$PROJECT_DIR/.venv/bin/python" "/home/nea/ensemble-src/.venv/bin/python"; do
  if [ -x "$cand" ]; then PYTHON_BIN="$cand"; break; fi
done
if [ -z "$PYTHON_BIN" ]; then
  echo "FATAL: no python found" >&2
  echo "RESULT: FAIL"
  exit 1
fi

export ENSEMBLE_RAM_GUARD=0
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export PYTHONDONTWRITEBYTECODE=1
export ENSEMBLE_PYTEST_SCRATCH_ROOT="${ENSEMBLE_PYTEST_SCRATCH_ROOT:-/home/nea/ensemble-scratch/pytest-empress-love}"

"$PYTHON_BIN" -c 'import daemon; print(daemon.__file__)' >/tmp/emp_import_proof.txt 2>&1
if ! grep -Fq "$PROJECT_DIR" /tmp/emp_import_proof.txt; then
  echo "IMPORT PROOF FAILED:"; cat /tmp/emp_import_proof.txt
  echo "RESULT: FAIL"
  exit 1
fi
"$PYTHON_BIN" -c 'from daemon.services.ari_managing_empyrea import is_ari_managing_empyrea_enabled' >/tmp/emp_sym_proof.txt 2>&1
if [ $? -ne 0 ]; then
  echo "TIP-ONLY SYMBOL IMPORT FAILED:"; cat /tmp/emp_sym_proof.txt
  echo "RESULT: FAIL"
  exit 1
fi

echo "=== Test Pack: empress_lovely_care_unit_test ==="

if [ ! -x "scripts/run_tests_scrubbed.sh" ]; then
  echo "RESULT: FAIL (no scripts/run_tests_scrubbed.sh)"
  exit 1
fi

TARGETS="tests/unit/agents/test_front_door_resolved_surface.py tests/unit/services/test_empress_lovely_care_flag.py tests/unit/services/test_empress_lovely_care_context_block.py tests/unit/test_persistence_context_kind_empress_lovely_care.py tests/unit/routers/test_settings_empress_auth_off.py tests/unit/routers/test_ari_managing_empyrea.py tests/unit/tools/test_settings_tools.py tests/unit/tools/test_upgrade_empress_arm.py tests/unit/tools/test_upgrade_restart_empress.py tests/unit/tools/test_upgrade_journal.py tests/unit/services/test_env_write_service.py tests/unit/tools/test_settings_env_set_tool.py tests/unit/services/test_empress_lovely_care_schedule.py tests/unit/metrics/test_workers_busy_published_at_boot.py tests/unit/services/futurer_sweep/ tests/unit/agents/test_futurer_consult_profile.py tests/unit/agents/test_futurer_agent.py tests/unit/agents/test_ba_agent.py tests/unit/services/test_system_locked_settings_unit.py tests/test_settings_resolution.py tests/unit/test_board_registration.py tests/unit/tools/test_supersession_census.py tests/unit/tools/test_tool_category_artifact.py tests/unit/test_pok_grant_pins.py tests/unit/metrics/test_metrics_vocabulary_amendment.py tests/unit/metrics/test_metrics_family_adjudication.py tests/test_prompt_artifact_baseline.py"

for t in $TARGETS; do
  if [ ! -e "$t" ]; then
    echo "FAIL: missing test module '$t'"
    echo "RESULT: FAIL"
    exit 1
  fi
done

LOG="$(mktemp -t empress_lovely_care.XXXXXX)"
set +e
# Inner timeout 280 under the house outer cap 300 (PACKS.md rows: "inner timeout 280 on the pytest leg"); -p no:cacheprovider keeps .pytest_cache out of the worktree (run_tests_scrubbed.sh forwards args verbatim).
env -u Empress_Lovely_Care -u Empress_Love -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
  timeout 280s ./scripts/run_tests_scrubbed.sh \
  $TARGETS \
  -q --tb=short -rs -p no:cacheprovider >"$LOG" 2>&1
RC="$?"
set -e

cat "$LOG"

if [ "$RC" -eq 124 ]; then
  echo "RESULT: TIMEOUT"
  rm -f "$LOG"
  exit 124
fi

SUMMARY="$(grep -E '[0-9]+ (passed|failed|error|skipped)' "$LOG" | tail -1 || true)"
rm -f "$LOG"

if [ -z "$SUMMARY" ]; then
  echo "RESULT: FAIL (no summary line)"
  exit 1
fi
echo "SUMMARY: $SUMMARY"

PASSED="$(echo "$SUMMARY" | grep -Eo '[0-9]+ passed' | grep -Eo '[0-9]+' || echo 0)"
if [ "$PASSED" -eq 0 ]; then
  echo "RESULT: FAIL (zero passed)"
  exit 1
fi

if [ -d scripts/upgrade/__pycache__ ]; then
  rm -f scripts/upgrade/__pycache__/* 2>/dev/null || true
  rmdir scripts/upgrade/__pycache__ 2>/dev/null || true
fi

if [ "$RC" -eq 0 ]; then
  echo "RESULT: PASS"
  exit 0
else
  echo "RESULT: FAIL"
  exit 1
fi
