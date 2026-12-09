#!/usr/bin/env bash
# test/packs/ram_guard_kill_ordering_unit_test.sh
#
# Pack: ram_guard_kill_ordering_unit_test
# Internal watchdog (Layer 2): 120s — unit-type limit per test-pack skill.
# Layer 1 (outer) is the dispatcher's `timeout 300` wrap.
# Exit codes: 0=PASS, 1=FAIL, 124=TIMEOUT.
#
# The tool-level RAM guard's KILL ORDERING (fix item 4d): the durable
# containment-kill record is WRITTEN AND FSYNCED **BEFORE** the kill is
# issued, and OUTSIDE the lock.  A dropped trip is an INVISIBLE LANE DEATH —
# the in-process bus stays a fast path, but it is never the only surface.
# The legs pin THE ORDER (a recording spy proves append+fsync precedes the
# kill), THE READ-BACK (after a real kill the event file carries the exact
# metadata-only key set), and THE FAILURE PATH (a failed write still kills,
# still counts, still logs — the ORDER is the guarantee, not the write).
# The ladder's signals are fenced by the house `kill_census` double: no
# signal ever reaches a real process group.
#
# THE FENCES ARE CARRIED IN-SCRIPT, so a bare `bash <this script>` is
# already fenced:
#   * the DB env is scrubbed PER VARIABLE (never the `env -u POSTGRES_*`
#     glob — it is a silent no-op);
#   * ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 is pinned EXPLICITLY (never
#     `env -u` on it — that strips the ambient guard and the boot sweep then
#     kills LIVE processes);
#   * PYTHONDONTWRITEBYTECODE=1;
#   * the scratch root is NON-VOLATILE (the publisher refuses volatile paths
#     BY DESIGN, so a /tmp basetemp would fail the publisher-sensitive legs
#     for the wrong reason).
#
# The pack is HERMETIC: no daemon, no DB, no network, no unit file.
#
# Ref: agents-ensemble test-pack skill (dual-layer timeout, explicit RESULT).

PACK_NAME="ram_guard_kill_ordering_unit_test"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

TARGET="tests/unit/services/test_ram_guard_kill_ordering.py"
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
