#!/usr/bin/env bash
# test/packs/ram_guard_reservation_unit_test.sh
#
# Pack: ram_guard_reservation_unit_test
# Internal watchdog (Layer 2): 120s — unit-type limit per test-pack skill.
# Layer 1 (outer) is the dispatcher's `timeout 300` wrap.
# Exit codes: 0=PASS, 1=FAIL, 124=TIMEOUT.
#
# The tool-level RAM guard's MEASURED-ANCHORED RESERVATION LEDGER
# (v0.32.49, the ram-gate-reservation fix): the reservation is NOT the
# ceiling — it is re-derived per tick from what the execution actually
# measures, clamp(measured + M, F, min(ceiling, RC)), with a fresh
# execution holding only min(F, PAPER_FLOOR_CAP_BYTES) — 64 MiB at this
# tip, the admission floor F (256 MiB) being the floor it is derived from
# — until its first sample.  Two files:
#
#   tests/unit/services/test_ram_guard_reservation_ledger.py — the
#   RED→GREEN regression shapes (two 4 GiB grants saturating a 6 GiB
#   fleet ⇒ the third exec REFUSED at the pre-fix tree, ADMITTED after;
#   the same-lane starvation), the reason split (budget-exhausted ONLY
#   for the genuine measured shortage; budget-reservation-saturated for
#   the projection paper), the unmeasured-exposure cap U, the derived-
#   paper accounting (a growing execution never frees paper), and the
#   UNCHANGED fleet formula (no re-base — the live usage is not added
#   back).
#
#   tests/unit/services/test_ram_guard_reservation_leaks.py — the THREE
#   register shapes closed ledger-first (register-None / register-raises
#   / register-never-called), the TTL safety net (5 s) + its counter,
#   the tick reconciliation (lane.reserved_bytes DERIVED, never
#   accumulated; a live record's ceiling/MemoryMax/kill threshold never
#   moves), the admission OFF short-circuits (no ledger entry), and the
#   ONE MemAvailable read per admission.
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
# The pack is HERMETIC: no daemon, no DB, no network, no unit file, no
# subprocess of the guard's own.
#
# Ref: agents-ensemble test-pack skill (dual-layer timeout, explicit RESULT).

PACK_NAME="ram_guard_reservation_unit_test"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

TARGET="tests/unit/services/test_ram_guard_reservation_ledger.py tests/unit/services/test_ram_guard_reservation_leaks.py"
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
