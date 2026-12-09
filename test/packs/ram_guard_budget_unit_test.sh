#!/usr/bin/env bash
# test/packs/ram_guard_budget_unit_test.sh
#
# Pack: ram_guard_budget_unit_test
# Internal watchdog (Layer 2): 120s — unit-type limit per test-pack skill.
# Layer 1 (outer) is the dispatcher's `timeout 300` wrap.
# Exit codes: 0=PASS, 1=FAIL, 124=TIMEOUT.
#
# The tool-level RAM guard's FLEET-BUDGET algebra (the 2026-12-08
# corrected form) + the DURABLE publisher:
#   fleet_budget = max(0, min(0.6 x A, A - D - R, 6 GiB))
#     A = MemAvailable at spawn, D = the daemon's ANON footprint,
#     R = the safety reserve; the "+ sum(live usage)" term is GONE.
#
# The pack is HERMETIC: no daemon, no DB, no network, no unit file, no
# subprocess of the guard's own — the publisher's own temp file is the
# only thing it writes (and it is removed by the test).
#
# Ref: agents-ensemble test-pack skill (dual-layer timeout, explicit RESULT).

PACK_NAME="ram_guard_budget_unit_test"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

TARGET="tests/unit/services/test_ram_guard_budget.py"
PYTHON_BIN="${PYTHON_BIN:-${REPO_ROOT}/.venv/bin/python}"
if [ ! -x "${PYTHON_BIN}" ]; then
    PYTHON_BIN="$(command -v python3)"
fi

echo "=== Test Pack: ${PACK_NAME} ==="
echo "Target: ${TARGET}"
echo "Python: ${PYTHON_BIN}"
echo

if [ ! -f "${TARGET}" ]; then
    echo "RESULT: FAIL (the registered target ${TARGET} is missing)"
    exit 1
fi

set +e
timeout 120 "${PYTHON_BIN}" -m pytest "${TARGET}" \
    -p no:cacheprovider -q --timeout=60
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
