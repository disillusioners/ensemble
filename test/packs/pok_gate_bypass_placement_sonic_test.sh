#!/usr/bin/env bash
# Test Pack: pok_gate_bypass_placement_sonic
# Sonic tester verification for commission pok-gate-bypass-routing.
#
# THE PLACEMENT HARNESS — "the write was admitted" is NOT the test. This
# pack asserts WHERE the fact LANDED (the POK store vs the board vs the
# park receipt) under an UNAVAILABLE judge, on a SCRATCH in-memory
# SQLite engine. Never the live DB, never a live POK/board write, never
# a daemon restart, never a promote, never a schedule row.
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
timeout 300 "$PY" test/packs/pok_gate_bypass_placement_sonic_test.py \
  >/tmp/pok_gate_bypass_placement_sonic.log 2>&1
RC=$?
tail -6 /tmp/pok_gate_bypass_placement_sonic.log
if [ "$RC" -ne 0 ]; then FAILED=1; fi
if [ "$FAILED" -eq 0 ]; then echo "RESULT: PASS"; exit 0; fi
echo "RESULT: FAIL"; exit 1
