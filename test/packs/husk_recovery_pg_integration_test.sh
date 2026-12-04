#!/usr/bin/env bash
# =============================================================================
# Test Pack: husk_recovery_pg_integration_test
#
# Lane: fix/never-dispatched-husk-recovery (base 5cc5912f7).
#
# WHAT IT PINS
#   tests/integration/test_husk_recovery_ledger_pg.py  (12 integration tests)
#   — both A-ledger migrations on real PG, CHECK/UNIQUE constraints, column
#     nullability parity, HuskRecoveryLedgerRepository round-trip, and the
#     class-4 detection query on the PG dialect.
#
# SAFETY: the target database is CREATED by the test module itself as
#   ``husk_recovery_scratch_<pid>`` and DROPPED at module teardown. This
#   wrapper additionally drops any leftover ``husk_recovery_scratch_*`` DB at
#   exit as a belt-and-braces cleanup. ENSEMBLE_PROD / ENSEMBLE_DEV are never
#   touched — the test module refuses them via assert_scratch_db_name.
#
# CONTRACT (house shape — mirrors ladder_pg_test.sh + por_b4 preamble)
#   - Dual-layer timeout: inner `timeout 280`; caller wraps with 300.
#   - PER-VARIABLE env scrub (a `POSTGRES_*` glob is a SILENT NO-OP).
#   - Repo addopts CLEARED (`--override-ini="addopts="`) so the integration
#     marker is selectable; `-m integration` selects this module.
#   - VACUOUS-VERDICT GUARD: zero passed tests or no summary line = FAIL.
#   - Output: header, pytest body, `RESULT: PASS|FAIL|TIMEOUT`.
#   - Exit: 0 PASS / 1 FAIL / 124 TIMEOUT.
# =============================================================================
set -euo pipefail

PACK_NAME="husk_recovery_pg_integration_test"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (cannot cd to ${PROJECT_DIR})"; exit 1; }

# ── the PostgreSQL credential: ENVIRONMENT-ONLY (no committed default) ──
# The canonical helper is the ONE source of truth: it prints the one
# canonical error message and returns 78 (EX_CONFIG) when PG_TEST_PASSWORD
# is unset. There is NO fallback literal here.
# shellcheck source=/dev/null
. "$PROJECT_DIR/tests/helpers/pg_test_credentials.sh"
PG_TEST_PASSWORD="$(pg_test_password)" || exit 78
export PG_TEST_PASSWORD

PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"
if [ ! -x "$PYTHON_BIN" ]; then
  echo "FATAL: .venv/bin/python not found at $PYTHON_BIN" >&2
  echo "RESULT: FAIL"
  exit 1
fi

TEST_FILE="tests/integration/test_husk_recovery_ledger_pg.py"
if [ ! -f "$TEST_FILE" ]; then
  echo "FATAL: required test file missing: $TEST_FILE" >&2
  echo "RESULT: FAIL"
  exit 1
fi

# ── per-variable env scrub (never a POSTGRES_* glob) ─────────────────────
SCRUB=(
  -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_USER -u POSTGRES_PASSWORD
  -u POSTGRES_DB -u POSTGRES_URL -u DATABASE_URL -u ENSEMBLE_DB_DSN
  -u SSL_CERT_FILE -u SSL_CERT_DIR
  -u OPENAI_API_KEY
  -u ENSEMBLE_AUTH_ENABLED -u ENSEMBLE_AUTH_ISSUER -u ENSEMBLE_AUTH_CLIENT_ID
  -u ENSEMBLE_AUTH_CLIENT_SECRET -u ENSEMBLE_AUTH_DISCOVERY_URL
  -u ENSEMBLE_AUTH_ALLOWED_ORIGINS -u ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE
  -u ENSEMBLE_BASH_TRACKING_ID
)

# ── scratch-DB cleanup (belt-and-braces; the test module drops its own) ──
cleanup_scratch() {
  local rc=$?
  # terminate + drop every leftover husk_recovery_scratch_* database
  PGPASSWORD="$PG_TEST_PASSWORD" psql -h 127.0.0.1 -p 5432 -U ensemble -d postgres -tAc \
    "SELECT datname FROM pg_database WHERE datname LIKE 'husk_recovery_scratch_%'" 2>/dev/null \
  | sed '/^$/d' | while read -r db; do
      PGPASSWORD="$PG_TEST_PASSWORD" psql -h 127.0.0.1 -p 5432 -U ensemble -d postgres -c \
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${db}' AND pid <> pg_backend_pid();" >/dev/null 2>&1 || true
      PGPASSWORD="$PG_TEST_PASSWORD" psql -h 127.0.0.1 -p 5432 -U ensemble -d postgres -c \
        "DROP DATABASE IF EXISTS \"${db}\" WITH (FORCE);" >/dev/null 2>&1 || true
    done
  return $rc
}
trap cleanup_scratch EXIT INT TERM

echo "=== Test Pack: ${PACK_NAME} ==="

# ── PG setup: pin env to the local scratch PG ────────────────────────────
export PG_TEST_HOST=127.0.0.1
export PG_TEST_PORT=5432
export PG_TEST_USER=ensemble
# PG_TEST_DB is set by the test module to husk_recovery_scratch_<pid>; default
# keeps the conftest-compatible name 'ensemble_test' out of the way.
export PG_TEST_DB=ensemble_test

if ! pg_isready -h 127.0.0.1 -p 5432 >/dev/null 2>&1; then
  echo "FATAL: PostgreSQL not listening on 127.0.0.1:5432" >&2
  echo "RESULT: FAIL"
  exit 1
fi

echo
echo "--- husk_recovery PG integration: real scratch DB ---"
OUT="$(mktemp)"
timeout 280 env \
  "${SCRUB[@]}" \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_SELF_ENV=dev \
  PYTHONDONTWRITEBYTECODE=1 \
  PYTEST_TIMEOUT=280 \
  PG_TEST_HOST=127.0.0.1 \
  PG_TEST_PORT=5432 \
  PG_TEST_USER=ensemble \
  PG_TEST_PASSWORD="$PG_TEST_PASSWORD" \
  "$PYTHON_BIN" -m pytest \
    -q \
    -p no:randomly \
    -p no:xdist \
    --tb=short \
    --ff \
    --color=no \
    --override-ini="addopts=" \
    -m integration \
    --override-ini="timeout=120" \
    "$TEST_FILE" 2>&1 | tee "$OUT"
PYTEST_EXIT="${PIPESTATUS[0]}"

# ── the VACUOUS-VERDICT GUARD (token-anchored) ───────────────────────────
SUMMARY="$(grep -E '[0-9]+ (passed|failed|error|skipped|deselected)' "$OUT" | tail -1)"
PASSED="$(printf '%s\n' "$SUMMARY" | grep -oE '[0-9]+ passed' | head -1 | grep -oE '^[0-9]+')"
rm -f "$OUT"

if [ -z "$SUMMARY" ]; then
  echo
  echo "RESULT: FAIL (VACUOUS — pytest produced NO summary: the suite did not run)"
  exit 1
fi
if [ -z "$PASSED" ] || [ "$PASSED" -eq 0 ]; then
  echo
  echo "RESULT: FAIL (VACUOUS — zero tests passed: '${SUMMARY}')"
  exit 1
fi
echo "SUMMARY: ${SUMMARY}"

case "$PYTEST_EXIT" in
  0)
    echo "RESULT: PASS"
    exit 0
    ;;
  124)
    echo "RESULT: TIMEOUT"
    exit 124
    ;;
  *)
    echo "RESULT: FAIL (pytest exit=$PYTEST_EXIT)"
    exit 1
    ;;
esac
