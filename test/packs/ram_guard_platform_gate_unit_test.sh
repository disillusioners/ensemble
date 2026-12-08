#!/usr/bin/env bash
# test/packs/ram_guard_platform_gate_unit_test.sh
#
# Pack: ram_guard_platform_gate_unit_test
# Internal watchdog (Layer 2): 120s — unit-type limit per the test-pack skill.
# Layer 1 (outer) is the dispatcher's `timeout 300` wrap.
# Exit codes: 0=PASS, 1=FAIL, 124=TIMEOUT.
#
# The tool-level RAM guard's PLATFORM GATE (fix cluster D): the seam's
# per-platform refusal (a platform with NO enforcer is REFUSED, naming the
# platform and the missing enforcer) + the platform's capability probe.
#
# The pack is HERMETIC: no daemon, no DB, no network, no unit file.
#
# The scratch root is NON-VOLATILE (the house rule): the publisher
# refuses volatile paths BY DESIGN, so a /tmp basetemp would fail the
# publisher-sensitive legs for the wrong reason.
#
# Ref: the repository test-pack skill (dual-layer timeout, explicit RESULT).

PACK_NAME="ram_guard_platform_gate_unit_test"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

TARGET="tests/unit/services/test_ram_guard_platform_gate.py"
PYTHON_BIN="${PYTHON_BIN:-${REPO_ROOT}/.venv/bin/python}"
if [ ! -x "${PYTHON_BIN}" ]; then
    PYTHON_BIN="$(command -v python3)"
fi
SCRATCH_ROOT="${REPO_ROOT}/.pytest-scratch"
BASETEMP="${SCRATCH_ROOT}/${PACK_NAME}"

echo "=== Test Pack: ${PACK_NAME} ==="
echo "Target: ${TARGET}"
echo "Python: ${PYTHON_BIN}"
echo "Basetemp: ${BASETEMP} (NON-VOLATILE — the publisher refuses volatile paths by design)"
echo

if [ ! -f "${TARGET}" ]; then
    echo "RESULT: FAIL (the registered target ${TARGET} is missing)"
    exit 1
fi

mkdir -p "${BASETEMP}" || {
    echo "RESULT: FAIL (cannot create the scratch root ${BASETEMP})"
    exit 1
}

set +e
timeout 120 "${PYTHON_BIN}" -m pytest "${TARGET}" \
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
