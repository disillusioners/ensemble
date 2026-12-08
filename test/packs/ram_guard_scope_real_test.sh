#!/usr/bin/env bash
# test/packs/ram_guard_scope_real_test.sh
#
# Pack: ram_guard_scope_real_test
# Internal watchdog (Layer 2): 300s — the leg creates a REAL transient
# unit and runs a REAL (64 MiB) memory hog inside it.
# Layer 1 (outer) is the dispatcher's `timeout 420` wrap.
# Exit codes: 0=PASS, 1=FAIL, 124=TIMEOUT.
#
# The tool-level RAM guard's REAL containment scope: a transient unit
# with MemoryMax=64M runs a 64 MiB hog ⇒ the kernel's cap stops it ⇒
# the unit's OWN state (Result=oom-kill) attributes the exit.
#
# THE RAILS: the hog is ≤ 64 MiB (never the Dec-7 OOM shape), it runs
# INSIDE the capped unit, the payload carries its own `timeout 20`, and
# the leg SKIPS CLEANLY when the capability is absent (no systemd-run /
# no bus / no authorization ⇒ a skip, never a failure).
#
# The pack runs ONCE, in a quiet window, on the tester's schedule — it
# is NOT part of the ordinary gate.

PACK_NAME="ram_guard_scope_real_test"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

TARGET="tests/unit/services/test_ram_guard_scope_real.py"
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
ENSEMBLE_RAM_GUARD_REAL_SCOPE=1 timeout 300 "${PYTHON_BIN}" -m pytest "${TARGET}" \
    -p no:cacheprovider -q -rs --timeout=180
exit_code=$?
set -e

echo
if [ "${exit_code}" -eq 124 ]; then
    echo "RESULT: TIMEOUT (internal 300s cap exceeded)"
    exit 124
elif [ "${exit_code}" -eq 0 ]; then
    echo "RESULT: PASS"
    exit 0
else
    echo "RESULT: FAIL (pytest exit=${exit_code})"
    exit 1
fi
