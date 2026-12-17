#!/usr/bin/env bash
# Test Pack: sonic_pok_gate_embedded_stream_migration_unit_test
#
# Registers tests/unit/test_pok_gate_embedded_stream_migration.py as a
# GATE-VERIFIABLE pack.
#
# NETWORK-FREE / DB-FREE. No daemon boot, no DB, no live LLM call.
#
# INTERPRETER RESOLUTION (fail LOUD, never a silent fallback to bare python3):
#   1) <repo>/.venv/bin/python
#   2) SONIC_POKGATE_PACK_PYTHON (explicit override)
#   3) otherwise FAIL LOUD.
#
# FENCES (carried IN-SCRIPT):
#   * DB env scrubbed PER VARIABLE (never the env -u POSTGRES_* glob)
#   * ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 pinned EXPLICITLY
#   * PYTHONDONTWRITEBYTECODE=1; realpath import guard
#   * mktemp scratch root OUTSIDE the repo
#   * DUAL-LAYER TIMEOUT (caller 300 + script 240)
#   * LOUD COLLECTED-COUNT guard: EXACTLY 20 collected AND 20 passed
#   * SELF-TEST leg: defect-class module must RED the collection gate
#
# Exit codes: 0=PASS, 1=FAIL, 124=TIMEOUT.
set -uo pipefail

PACK_NAME="sonic_pok_gate_embedded_stream_migration_unit_test"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "${REPO_ROOT}" || exit 1

echo "=== Test Pack: ${PACK_NAME} ==="
echo "Repo: ${REPO_ROOT}"

BUDGET_S="${SONIC_POKGATE_UNIT_BUDGET_S:-240}"
START_TS=$(date +%s)
check_budget() {
  local now elapsed
  now=$(date +%s)
  elapsed=$((now - START_TS))
  if [ "${elapsed}" -gt "${BUDGET_S}" ]; then
    echo "RESULT: TIMEOUT (internal timer: wall ${elapsed}s > ${BUDGET_S}s)"
    exit 124
  fi
}

PY=""
if [ -x "${REPO_ROOT}/.venv/bin/python" ]; then
  PY="${REPO_ROOT}/.venv/bin/python"
elif [ -n "${SONIC_POKGATE_PACK_PYTHON:-}" ] && [ -x "${SONIC_POKGATE_PACK_PYTHON}" ]; then
  PY="${SONIC_POKGATE_PACK_PYTHON}"
fi
if [ -z "${PY}" ]; then
  echo "RESULT: FAIL (MISSING-INTERPRETER)"
  exit 1
fi
echo "Interpreter: ${PY}"

export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="${REPO_ROOT}"
SCRUB=(
  -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_HOST -u POSTGRES_PORT
  -u POSTGRES_PASSWORD -u DATABASE_URL -u DATABASE_URL_POSTGRES
  -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD
  -u PGPASSFILE -u PGSSLMODE -u PGSERVICE -u PGSERVICEFILE
  -u PORT -u DAEMON_PORT
)

TARGET="tests/unit/test_pok_gate_embedded_stream_migration.py"
if [ ! -f "${TARGET}" ]; then
  echo "FAIL: missing test module ${TARGET}"
  echo "RESULT: FAIL (missing module)"
  exit 1
fi

EXPECTED_COLLECTED_N=20
EXPECTED_PASSED_N=20

SCRATCH="$(mktemp -d -t sonic-pokgate-unit-XXXXXX)"
LOG="$(mktemp -t sonic-pokgate-unit-log-XXXXXX)"
SELF_SCRATCH=""
cleanup() { rm -rf "${SCRATCH}"; rm -f "${LOG}"; rm -rf "${SELF_SCRATCH:-}"; }
trap cleanup EXIT
trap 'cleanup; exit 130' INT TERM

check_budget "after preflight"

echo "--- phase 0: import guard ---"
if ! "${PY}" - <<'PY_GUARD'
import os, sys
sys.path.insert(0, os.getcwd())
import daemon
here = os.path.realpath(os.getcwd())
got = os.path.realpath(daemon.__file__)
if not got.startswith(here + os.sep):
    print("daemon.__file__=%s does not resolve under %s" % (got, here))
    raise SystemExit(1)
print("daemon.__file__=%s" % got)
PY_GUARD
then
  echo "RESULT: FAIL (phase 0 import guard)"
  exit 1
fi
echo "IMPORT GUARD: PASS"
check_budget "after phase 0"

LAST_COLLECTED=""
LAST_COLLECT_RC=0
LAST_COLLECT_OUTPUT=""
collect_rc() {
  local f="$1"
  local out rc n
  out="$(env "${SCRUB[@]}" "${PY}" -m pytest "${f}" -q -p no:cacheprovider --collect-only \
        --override-ini="addopts=" 2>&1)"
  rc=$?
  n="$(printf '%s\n' "${out}" | grep -Eo '^[0-9]+ tests? collected' | grep -Eo '^[0-9]+' | tail -1 || true)"
  if [ -z "${n}" ]; then
    n="0"
  fi
  LAST_COLLECTED="${n}"
  LAST_COLLECT_RC="${rc}"
  LAST_COLLECT_OUTPUT="${out}"
  return "${rc}"
}

echo "--- phase 1: collection gate ---"
set +e
collect_rc "${TARGET}"
COLLECT_RC=$?
set -e
echo "${LAST_COLLECT_OUTPUT}" | tail -20
echo "[collect] ${TARGET}: ${LAST_COLLECTED} node(s) (rc=${COLLECT_RC})"
if [ "${COLLECT_RC}" -ne 0 ]; then
  echo "RESULT: FAIL (collection error on ${TARGET}: rc=${COLLECT_RC})"
  exit 1
fi
if [ "${LAST_COLLECTED}" != "${EXPECTED_COLLECTED_N}" ]; then
  echo "RESULT: FAIL (collected=${LAST_COLLECTED} != ${EXPECTED_COLLECTED_N})"
  exit 1
fi
echo "COLLECTION GATE: PASS (${LAST_COLLECTED} nodes)"
check_budget "after phase 1"

echo "--- phase 2: the suite ---"
set +e
timeout "${BUDGET_S}" env "${SCRUB[@]}" "${PY}" -m pytest "${TARGET}" \
  -q --tb=short -rfE -p no:randomly -p no:cacheprovider \
  --override-ini="addopts=" \
  --basetemp="${SCRATCH}" >"${LOG}" 2>&1
RC=$?
set -e
cat "${LOG}"

if [ "${RC}" -eq 124 ]; then
  echo "RESULT: TIMEOUT (${BUDGET_S}s cap exceeded)"
  exit 124
fi

SUMMARY="$(grep -Eo '[0-9]+ passed' "${LOG}" | tail -1 || true)"
case "${SUMMARY}" in
  [0-9]*) PASSED_N="${SUMMARY%% *}" ;;
  *)      PASSED_N="" ;;
esac
if [ -z "${PASSED_N}" ]; then
  echo "RESULT: FAIL (no passed count in summary)"
  exit 1
fi

if [ "${PASSED_N}" -ne "${EXPECTED_PASSED_N}" ]; then
  echo "RESULT: FAIL (passed=${PASSED_N} != ${EXPECTED_PASSED_N})"
  exit 1
fi
if [ "${RC}" -ne 0 ]; then
  echo "RESULT: FAIL (rc=${RC}, ${PASSED_N} passed before failure)"
  exit 1
fi
check_budget "after phase 2"

echo "--- self-test: collection gate must RED a defect-class module ---"
SELF_SCRATCH="$(mktemp -d -t sonic-pokgate-selftest-XXXXXX)"
SELF_MOD="${SELF_SCRATCH}/defect_class_module.py"
cat > "${SELF_MOD}" <<'PY_DEFECT'
_POK_GATE_SOURCE = open("/nonexistent/absolute/path/that/does/not/exist/pok_gate.py").read()

def test_scratch():
    assert True
PY_DEFECT

set +e
collect_rc "${SELF_MOD}"
SELF_COLLECT_RC=$?
set -e
SELF_RED=0
if [ "${SELF_COLLECT_RC}" -ne 0 ]; then
  SELF_RED=1
elif [ "${LAST_COLLECTED}" != "${EXPECTED_COLLECTED_N}" ]; then
  SELF_RED=1
fi
rm -rf "${SELF_SCRATCH}"
SELF_SCRATCH=""
if [ "${SELF_RED}" -ne 1 ]; then
  echo "RESULT: FAIL (self-test: gate did not red the defect-class module)"
  exit 1
fi
echo "SELF-TEST: PASS (rc=${SELF_COLLECT_RC}, collected=${LAST_COLLECTED})"

check_budget "after self-test"
echo "RESULT: PASS (${PASSED_N} passed, rc=${RC})"
exit 0