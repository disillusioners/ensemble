#!/usr/bin/env bash
# test/packs/ram_guard_fleet_harness_unit_test.sh
#
# Pack: ram_guard_fleet_harness_unit_test
# Internal watchdog (Layer 2): 120s — unit-type limit per test-pack skill.
# Layer 1 (outer) is the dispatcher's `timeout 300` wrap.
# Exit codes: 0=PASS, 1=FAIL, 124=TIMEOUT.
#
# The fleet-reservation lane's NUMERIC SPINE plus the two files that were
# registered in PACKS PROSE ONLY (review B1): neither had a script, so
# neither was gate-verifiable.
#
#   tests/unit/services/test_ram_guard_fleet_harness_golden.py — THE
#   HARNESS GOLDEN.  The harness (tests/helpers/ram_guard_fleet_harness.py)
#   reconciles the measured live baseline to the byte; this file asserts the
#   numbers that are TRUE ON THE SIDE UNDER TEST (the side is DERIVED FROM
#   THE CODE, never a flag): at the tip the evidence-supported Instant-A
#   split is ADMITTED (r_fleet 2,727,997,440 · ceiling 3,091,252,838), the
#   population is 3 live / 18 dead / 1 unsampled, the bounds bracket the
#   point estimate, the fail-closed case refuses `budget-exhausted`, and
#   both replay profiles refuse nothing.  The BASE golden is NOT reproducible
#   at the tip (the floor split changes the derived paper BY DESIGN) and is
#   never asserted there — the harness's own `golden_check` covers the
#   floor-INDEPENDENT fields on both sides.
#
#   tests/unit/services/test_ram_guard_events.py — the event surface and the
#   BOOT lifespan wiring (27 nodes).  This file CONTAINS the boot test, so it
#   is exactly the file the boot-sweep overlay exists for.
#
#   tests/unit/services/test_ram_guard_errors.py — the envelope producer and
#   the payload allow-list (23 nodes).
#
# THE FENCES ARE CARRIED IN-SCRIPT, so a bare `bash <this script>` is
# already fenced:
#   * the DB env is scrubbed PER VARIABLE (never the `env -u POSTGRES_*`
#     glob — it is a silent no-op);
#   * ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 is pinned EXPLICITLY (never
#     `env -u` on it — that strips the ambient guard and the boot sweep then
#     kills LIVE processes);
#   * PYTHONDONTWRITEBYTECODE=1;
#   * the scratch root is NON-VOLATILE.
#
# The pack is HERMETIC: no daemon, no DB, no network, no unit file.  The
# boot-sweep overlay (the ROOT tests/conftest.py autouse fixture, plus the
# per-file fixtures in the events file) intercepts the host-wide
# `systemctl stop ensemble-exec-*` — nothing is stopped on the host.
#
# Ref: agents-ensemble test-pack skill (dual-layer timeout, explicit RESULT).

PACK_NAME="ram_guard_fleet_harness_unit_test"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

TARGET="tests/unit/services/test_ram_guard_fleet_harness_golden.py tests/unit/services/test_ram_guard_events.py tests/unit/services/test_ram_guard_errors.py"
PYTHON_BIN="${PYTHON_BIN:-${REPO_ROOT}/.venv/bin/python}"
if [ ! -x "${PYTHON_BIN}" ]; then
    PYTHON_BIN="$(command -v python3)"
fi
SCRATCH_ROOT="${REPO_ROOT}/.pytest-scratch"
BASETEMP="${SCRATCH_ROOT}/${PACK_NAME}"

# ── THE FENCES (carried in-script) ────────────────────────────────────────
# DB env scrub, PER VARIABLE. NEVER the `env -u POSTGRES_*` glob: bash does
# not glob env names, so a "fenced" run could still see an ambient
# POSTGRES_DB=ensemble_prod and hit prod.
unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset DATABASE_URL DATABASE_URL_POSTGRES PG_TEST_USER PG_TEST_PASSWORD
export PYTHONDONTWRITEBYTECODE=1
# Pin EXPLICITLY; never `env -u` on it (the ambient guard must stay visible).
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

mkdir -p "${BASETEMP}" || {
    echo "RESULT: FAIL (cannot create the scratch root ${BASETEMP})"
    exit 1
}

set +e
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
