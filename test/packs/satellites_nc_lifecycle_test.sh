#!/usr/bin/env bash
# test/packs/satellites_nc_lifecycle_test.sh
#
# Pack:    satellites_nc_lifecycle_test  (group: lifecycle)
# Type:    proof / real-rig (NOT unit; boots a FENCED main + satellite)
# Limit:   Layer-2 `timeout 280` around the harness; caller wraps `timeout 300`.
# Scope:   L1/L2 + NC1/NC9/NC2 + ENV-SAT/ENV-MAIN + V5 + NC13(corroboration).
#
# This is a THIN wrapper: all logic lives in test/packs/satellites_phase1_proof.py.
#
# ---------------------------------------------------------------- FENCE FACTS
# * Interpreter: /home/nea/ensemble-src/.venv/bin/python (CPython 3.13.15,
#   READ-ONLY use). The worktree .venv is a uv STUB (3.14, no deps). Override
#   with SATELLITES_TEST_PYTHON; the script ASSERTS the chosen interpreter
#   imports THIS worktree's daemon package (daemon.__file__ under $ROOT).
# * The harness itself refuses to run if any config names 9850/9851/9852 or
#   8088, refuses a live-shaped rig root, never touches /tmp/satellites_phase1,
#   never modifies product/test/agent files, and mutates no git state.
# * Ports: satellite FIXED 19872; fenced MAIN 8079; mock LLM 11501-11510.
# * systemctl/systemd-run only from Python (the bash tool refuses a unit spawn
#   as a bash token); only --user; only the allowed verb/unit matrix.
# * Boot-sweep pins are set on every child the harness starts:
#   ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0.
#
# ------------------------------------------------------------ DUAL-LAYER TIMEOUT
#   Layer 2 (this script): `timeout 280` around the harness (group deadline 270).
#   Layer 1 (caller):      wrap this script with `timeout 300`.
#   rc map: 124 -> "RESULT: TIMEOUT" (exit 124); 0 -> "RESULT: PASS" (exit 0);
#           anything else -> "RESULT: FAIL" (exit 1).
#
# Exactly ONE `RESULT: PASS|FAIL|TIMEOUT` line is always printed.
# `set -e` is deliberately NOT used (an unguarded EXIT_CODE=$? would make the
# RESULT line unreachable on a non-zero rc).
#
# Usage:
#   bash test/packs/satellites_nc_lifecycle_test.sh [--help]
#   timeout 300 bash test/packs/satellites_nc_lifecycle_test.sh

set -u

GROUP="lifecycle"
PACK_NAME="satellites_nc_lifecycle_test"

usage() {
    cat <<'EOF'
Usage: satellites_nc_lifecycle_test.sh [--help] [harness args...]

Runs the SATELLITES Phase-1 PROOF group `lifecycle` (L1/L2, NC1, NC9, NC2,
ENV-SAT, ENV-MAIN, V5, NC13 corroboration) on the FENCED real rig.

Environment:
  SATELLITES_TEST_PYTHON   Interpreter (default /home/nea/ensemble-src/.venv/bin/python).
                           Must import THIS worktree's daemon package.

Extra args pass through to the harness (e.g. --only NC1 --keep --max-seconds 270).
Timeouts: Layer-2 280s (harness deadline 270s); caller should wrap `timeout 300`.
Exit codes: 0 PASS, 1 FAIL, 124 TIMEOUT.
EOF
}

case "${1:-}" in
    --help|-h)
        usage
        exit 0
        ;;
esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)" || {
    echo "RESULT: FAIL"
    echo "reason: cannot resolve repo root from script location"
    exit 1
}
cd "$ROOT" || {
    echo "RESULT: FAIL"
    echo "reason: cannot cd to $ROOT"
    exit 1
}
# ONE source of truth for the harness: the tree THIS wrapper lives in — the
# same root the daemon-import guard below checks, and the same root the
# harness derives from its own location (<repo>/test/packs/<harness> → parents[2]).
# A caller's deliberate cross-tree SATELLITES_PROOF_WT override is preserved.
export SATELLITES_PROOF_WT="${SATELLITES_PROOF_WT:-$ROOT}"

PY="${SATELLITES_TEST_PYTHON:-/home/nea/ensemble-src/.venv/bin/python}"
if [ ! -x "$PY" ]; then
    echo "RESULT: FAIL"
    echo "reason: interpreter '$PY' is missing or not executable"
    exit 1
fi
DAEMON_FILE="$("$PY" -c 'import daemon; print(daemon.__file__)' 2>/dev/null)"
case "$DAEMON_FILE" in
    "$ROOT"/daemon/__init__.py|"$ROOT"/daemon/__init__.pyc) ;;
    *)
        echo "RESULT: FAIL"
        echo "reason: '$PY' imports daemon from '$DAEMON_FILE' (expected under $ROOT)"
        exit 1
        ;;
esac

HARNESS="$ROOT/test/packs/satellites_phase1_proof.py"
if [ ! -f "$HARNESS" ]; then
    echo "RESULT: FAIL"
    echo "reason: harness missing: $HARNESS"
    exit 1
fi

echo "[$PACK_NAME] group=$GROUP interpreter=$PY timeout=280s proof_wt=$SATELLITES_PROOF_WT"
timeout --kill-after=10 280 "$PY" "$HARNESS" --group "$GROUP" "$@"
RC=$?

if [ "$RC" -eq 124 ]; then
    echo "RESULT: TIMEOUT"
    exit 124
fi
if [ "$RC" -eq 0 ]; then
    echo "RESULT: PASS"
    exit 0
fi
echo "RESULT: FAIL"
exit 1
