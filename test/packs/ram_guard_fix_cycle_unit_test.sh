#!/usr/bin/env bash
# test/packs/ram_guard_fix_cycle_unit_test.sh
#
# Pack: ram_guard_fix_cycle_unit_test
# Internal watchdog (Layer 2): 120s — unit-type limit per the test-pack skill.
# Layer 1 (outer) is the dispatcher's `timeout 300` wrap.
# Exit codes: 0=PASS, 1=FAIL, 124=TIMEOUT.
#
# The tool-level RAM guard's FIX-CYCLE pins (2026-12-08): the four
# review-driven clusters, each pinned so it DISCRIMINATES against the
# pre-fix behaviour:
#   A — the containment is REAL (the handle carries the enforcer) and the
#       reservation ledger DRAINS;
#   B — the tripwire covers BOTH command shapes and the fence knobs REACH
#       the enforcer;
#   C1 — the tripwire keys on COMMAND POSITION, the release is
#       containment-aware, the tracked union kill is alive, the kill
#       follows the containment;
#   C2 — the doc falsehoods, the ExecStart disclosure and the minor
#       correctness items;
#   D — the test gaps (the admission race, the limit-value TOCTOU and the
#       failed-kill budget retention).
#
# The pack is HERMETIC: no daemon, no DB, no network, no unit file.
#
# The scratch root is NON-VOLATILE (the house rule): the publisher
# refuses volatile paths BY DESIGN, so a /tmp basetemp would fail the
# publisher-sensitive legs for the wrong reason.
#
# Ref: the repository test-pack skill (dual-layer timeout, explicit RESULT).

PACK_NAME="ram_guard_fix_cycle_unit_test"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

TARGETS="tests/unit/services/test_ram_guard_fix_cycle_a.py tests/unit/services/test_ram_guard_fix_cycle_b.py tests/unit/services/test_ram_guard_fix_cycle_c1.py tests/unit/services/test_ram_guard_fix_cycle_c2.py tests/unit/services/test_ram_guard_fix_cycle_d.py tests/unit/services/test_ram_guard_d_baseline.py tests/unit/services/test_ram_guard_fix_cycle_e.py tests/unit/services/test_ram_guard_fix_cycle_f1.py tests/unit/services/test_ram_guard_channel_4e.py tests/unit/services/test_ram_guard_fix_cluster_g.py tests/unit/services/test_ram_guard_root_scan.py tests/unit/services/test_ram_guard_payload_grammar.py tests/unit/services/test_ram_guard_payload_grammar_fuzz.py tests/unit/services/test_ram_guard_payload_grammar_mutations.py"
# ── the interpreter (overridable; a worktree carries no .venv) ──────────
# The old fallback was `command -v python3` — a pytest-LESS interpreter on
# a .venv-less worktree, so the pack failed for the wrong reason (the
# approver's note N7).  The house's canonical interpreter is the daemon's
# own venv; the same two-step fallback is used by
# test/packs/edit_file_flexibility_unit_test.sh and
# test/packs/chat_bound_supersession_fence.sh.
if [ -z "${PYTHON_BIN:-}" ]; then
    if [ -x "${REPO_ROOT}/.venv/bin/python" ]; then
        PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"
    elif [ -x "/home/nea/ensemble-src/.venv/bin/python" ]; then
        PYTHON_BIN="/home/nea/ensemble-src/.venv/bin/python"
    else
        echo "RESULT: FAIL (no usable python interpreter found — set PYTHON_BIN)" >&2
        exit 1
    fi
fi
SCRATCH_ROOT="${REPO_ROOT}/.pytest-scratch"
BASETEMP="${SCRATCH_ROOT}/${PACK_NAME}"

echo "=== Test Pack: ${PACK_NAME} ==="
echo "Targets: ${TARGETS}"
echo "Python: ${PYTHON_BIN}"
echo "Basetemp: ${BASETEMP} (NON-VOLATILE — the publisher refuses volatile paths by design)"
echo

for target in ${TARGETS}; do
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
timeout 180 "${PYTHON_BIN}" -m pytest ${TARGETS} \
    -p no:cacheprovider -q --timeout=60 --basetemp="${BASETEMP}"
exit_code=$?
set -e

echo
if [ "${exit_code}" -eq 124 ]; then
    echo "RESULT: TIMEOUT (internal 180s cap exceeded)"
    exit 124
elif [ "${exit_code}" -eq 0 ]; then
    echo "RESULT: PASS"
    exit 0
else
    echo "RESULT: FAIL (pytest exit=${exit_code})"
    exit 1
fi
