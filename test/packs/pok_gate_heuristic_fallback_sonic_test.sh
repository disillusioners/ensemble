#!/usr/bin/env bash
# Test Pack: pok_gate_heuristic_fallback_sonic
# Sonic tester verification for commission pok-gate-heuristic-fallback.
set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$PROJECT_DIR"
unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset DATABASE_URL ENSEMBLE_DB_DSN
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export PYTHONDONTWRITEBYTECODE=1
PY="${PYTHON_BIN:-/home/nea/ensemble-src/.venv/bin/python}"
if [ ! -x "$PY" ]; then echo "RESULT: FAIL (no python)"; exit 1; fi
FAILED=0
timeout 300 "$PY" -m pytest \
  tests/unit/services/test_pok_gate_unit.py \
  tests/unit/tools/test_pok_gate_tool_unit.py \
  tests/unit/tools/test_pok_tools_unit.py \
  -q -p no:cacheprovider >/tmp/pok_gate_heuristic_fallback_sonic.log 2>&1
RC=$?
tail -3 /tmp/pok_gate_heuristic_fallback_sonic.log
if [ "$RC" -ne 0 ]; then FAILED=1; fi
if [ "$FAILED" -eq 0 ]; then echo "RESULT: PASS"; exit 0; fi
echo "RESULT: FAIL"; exit 1
