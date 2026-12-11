#!/usr/bin/env bash
# test/packs/instance_recency_truth_unit_test.sh

PACK_NAME="instance_recency_truth_unit_test"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

TARGET="tests/unit/test_instance_list_recency_truth.py"
PYTHON_BIN="${PYTHON_BIN:-${REPO_ROOT}/.venv/bin/python}"
if [ ! -x "${PYTHON_BIN}" ]; then
    PYTHON_BIN="$(command -v python3)"
fi
SCRATCH_ROOT="${REPO_ROOT}/.pytest-scratch"
BASETEMP="${SCRATCH_ROOT}/${PACK_NAME}"
PLUGINS="${SCRATCH_ROOT}/gate/plugins"

unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset POSTGRES_URL DATABASE_URL DATABASE_URL_POSTGRES PG_TEST_USER PG_TEST_PASSWORD
export PYTHONDONTWRITEBYTECODE=1
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0

echo "=== Test Pack: ${PACK_NAME} ==="
echo "Target: ${TARGET}"
echo "Python: ${PYTHON_BIN}"
echo "Basetemp: ${BASETEMP} (NON-VOLATILE)"
echo

for target in ${TARGET}; do
    if [ ! -f "${target}" ]; then
        echo "RESULT: FAIL (the registered target ${target} is missing)"
        exit 1
    fi
done

mkdir -p "${BASETEMP}" "${PLUGINS}" || {
    echo "RESULT: FAIL (cannot create scratch roots)"
    exit 1
}

set +e
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
    -u POSTGRES_URL -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_DB_DSN \
    -u PG_TEST_DB -u PG_TEST_HOST -u PG_TEST_MAINT_DB -u PG_TEST_PASSWORD -u PG_TEST_PORT \
    -u PG_TEST_URL -u PG_TEST_USER -u PG_TEST_ALLOWED_DBS -u PGHOST -u PGPORT -u PGDATABASE \
    -u PGUSER -u PGPASSWORD -u ENSEMBLE_CONFIG -u PLANE_API_KEY -u PLANE_BASE_URL \
    -u PLANE_MCP_API_KEY -u PLANE_MCP_URL -u PLANE_MCP_WORKSPACE_SLUG -u ENSEMBLE_BASH_TRACKING_ID \
    ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH="${REPO_ROOT}:${PLUGINS}" WT_EXPECT_ROOT="${REPO_ROOT}" \
    timeout 120 "${PYTHON_BIN}" -m pytest ${TARGET} \
        -p no:cacheprovider -q --timeout=60 --basetemp="${BASETEMP}"
exit_code=$?
set -e

echo
if [ "${exit_code}" -eq 124 ]; then
    echo "RESULT: TIMEOUT (internal 120s cap exceeded)"
    exit 124
elif [ "${exit_code}" -eq 0 ]; then
    echo "RESULT: PASS"
    exit 0
else
    echo "RESULT: FAIL (pytest exit=${exit_code})"
    exit 1
fi
