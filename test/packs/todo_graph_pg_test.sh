#!/usr/bin/env bash
# Test Pack: todo_graph_pg_test — real-PostgreSQL materialization proof
# for the durable per-instance todo store (todo-store-core module).
#
# Purpose: proves the ``instance_todo_graphs`` table materializes via
# ``SQLModel.metadata.create_all`` on the sanctioned scratch PG database
# (the shared ``pg_engine`` fixture), that the .sql audit DDL and the PG
# table agree column-for-column (logical parity: TEXT<->String — the
# model's ``String`` resolves to ``character varying`` on PG; JSON must
# land as jsonb, INTEGER as integer), that the table carries NO foreign
# key (rollback-inert posture), that the manager registration seam is
# present BEFORE create_all in daemon/manager.py, and that the real
# repository's CAS save/load/delete sequence round-trips the frozen
# seven-key graph through the PG JSONB column.
#
# Notes:
# - Real PostgreSQL engine required. The ``pg_engine`` fixture in
#   ``tests/postgres/conftest.py`` skips the entire module cleanly when
#   PostgreSQL is not reachable. Runs SERIAL (no -n): the xdist guard
#   in the shared conftest skips postgres tests under workers anyway.
# - The credential is ENVIRONMENT-ONLY (no committed default): the
#   canonical helper prints the one canonical error message and returns
#   78 (EX_CONFIG) when PG_TEST_PASSWORD is unset.
#
# Expected test count: 6 tests
# Timeout: 3 minutes (180s) — small pack, 3-min wrapper for margin.
# Marker: -m postgres (tests/postgres/conftest.py auto-applies via
#         pytest_collection_modifyitems).
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"

echo "=== Test Pack: todo_graph_pg_test ==="

cd "$PROJECT_DIR"

# PostgreSQL connection — sanctioned scratch DB (see .env +
# tests/postgres/conftest.py). Defaults match the established pattern in
# test/packs/admittable_work_pg_test.sh (localhost:5432/ensemble_test as
# role ``ensemble``); a value already present in the environment WINS so
# a deployment whose scratch role differs can override without editing
# the pack (this deployment's scratch role is ``ensemble_dev_app``).
if [ -z "$(printenv PG_TEST_HOST)" ]; then PG_TEST_HOST=localhost; fi
if [ -z "$(printenv PG_TEST_PORT)" ]; then PG_TEST_PORT=5432; fi
if [ -z "$(printenv PG_TEST_DB)" ]; then PG_TEST_DB=ensemble_test; fi
if [ -z "$(printenv PG_TEST_USER)" ]; then PG_TEST_USER=ensemble; fi
export PG_TEST_HOST PG_TEST_PORT PG_TEST_DB PG_TEST_USER
# ── the PostgreSQL credential: ENVIRONMENT-ONLY (no committed default) ──
# The canonical helper is the ONE source of truth: it prints the one
# canonical error message and returns 78 (EX_CONFIG) when PG_TEST_PASSWORD
# is unset. There is NO fallback literal here.
# shellcheck source=/dev/null
. "$PROJECT_DIR/tests/helpers/pg_test_credentials.sh"
PG_TEST_PASSWORD="$(pg_test_password)" || exit 78
export PG_TEST_PASSWORD

# Resolve pytest: the worktree's own venv first, then the canonical
# checkout's venv (the frozen-binary fallback the other packs use).
if [ -x "$PROJECT_DIR/.venv/bin/pytest" ]; then
  PYTEST_BIN="$PROJECT_DIR/.venv/bin/pytest"
else
  PYTEST_BIN="/home/nea/ensemble-src/.venv/bin/pytest"
fi

# No `set -e` here on purpose: the RESULT mapping below must see the
# pytest exit code (timeout 124 / pass 0 / fail anything else).
timeout 180s "$PYTEST_BIN" \
  tests/postgres/test_todo_graph_tables_pg.py \
  --override-ini="addopts=" -m postgres --tb=short -q 2>&1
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
