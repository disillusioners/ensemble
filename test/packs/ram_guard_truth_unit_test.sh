#!/usr/bin/env bash
# test/packs/ram_guard_truth_unit_test.sh
#
# Pack: ram_guard_truth_unit_test
# Internal watchdog (Layer 2): 120s — unit-type limit per test-pack skill.
# Layer 1 (outer) is the dispatcher's `timeout 300` wrap.
# Exit codes: 0=PASS, 1=FAIL, 124=TIMEOUT.
#
# The RAM guard's TRUTH surfaces (v0.32.50) — two files, two concerns:
#
#   tests/unit/services/test_ram_guard_spawn_truth.py — the SPAWN LOG
#   LINE carries the truth keys (ts_iso, reservation_bytes,
#   measured_bytes, admission_floor_bytes, budget_kind — at TOP LEVEL,
#   the kind CLAMPED to the closed vocabulary) and the ADMITTED path's
#   budget_kind is truthful ("projection" — the grant's paper is
#   min(F, ceiling) with samples == 0).  Plus the refusal clamp: a
#   NON-BUDGET refusal never claims a budget term.  The kill envelope is
#   untouched (the both-GREEN fence: its kind stays "measured", the
#   36-key ENVELOPE_KEYS set and its order are unchanged).
#
#   tests/unit/services/test_ram_guard_reconcile_fence.py — the reconcile
#   FENCE is LATCHED + COUNTED: the counter
#   (ram_budget_reconcile_failures) is bumped on EVERY failure, the
#   WARNING is emitted once per fault signature, the re-arm needs BOTH
#   >= 10 consecutive successes AND >= 60 s, a flapping fault never
#   re-warns, and a CHANGED signature re-warns once.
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

PACK_NAME="ram_guard_truth_unit_test"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

TARGET="tests/unit/services/test_ram_guard_spawn_truth.py tests/unit/services/test_ram_guard_reconcile_fence.py"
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
