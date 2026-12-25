#!/usr/bin/env bash
# test/packs/rollback_vehicle_direction_provenance_unit_test.sh
#
# Pack: rollback_vehicle_direction_provenance_unit_test
# Scope: promote-rollback-accounting (Emperor 2026-12-25) — the shell
#   vehicle module: scripts/upgrade/rollback.sh is DIRECTION-AWARE (a
#   forward flip through the vehicle journals `promote` and does NOT count;
#   a true/unknown flip journals `rollback` and counts), every flip row
#   carries a provenance block (lib.sh _provenance_build — named fields
#   only, ENV-DUMP fence pinned), journal_mark_operator_attested stamps the
#   operator-attested posture, and ROLLBACK_CAP_24H is 12/24h (expiry by
#   construction: stale window → 0; 12/now → entry refusal 78; 11/now →
#   clear). Wraps exactly one suite: tests/test_rollback_vehicle_direction.sh.
#   The suite builds a throwaway git-tagged fixture repo + a sandbox install
#   with a stub daemon (NO systemctl, NO live paths), runs the REAL
#   rollback.sh end-to-end, and carries a MUTATION leg on a scratch copy
#   outside the worktree (the classifier → always backward MUST go RED; the
#   RED line is printed verbatim as MUTATION-RED:).
# Internal watchdog (Layer 2): 280s — the suite runs the vehicle three
#   times (each ≈20s of real stop/flip/restart/re-gate) plus the mutation
#   re-run. Layer 1 (outer) is the dispatcher's `timeout 300` wrap.
# Exit codes: 0=PASS, 1=FAIL, 124=TIMEOUT.
#
# Transparent wrapper: no test deselection, no modification; inner suite
# exit code is propagated as-is.
# Ref: agents-ensemble test-pack skill (dual-layer timeout, explicit RESULT).

set -u
cd "$(dirname "$0")/../.." || {
    echo "FAIL: cannot cd to repo root"
    echo "RESULT: FAIL"
    exit 1
}

PACK_NAME="rollback_vehicle_direction_provenance_unit_test"
echo "=== Test Pack: ${PACK_NAME} ==="
echo "Repo:    $(pwd)"
echo "Started: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo

OUT="$(mktemp)"
set -o pipefail
timeout 280 bash tests/test_rollback_vehicle_direction.sh 2>&1 | tee "$OUT"
RC=$?

SUMMARY="$(grep -E '== summary: [0-9]+ passed' "$OUT" | tail -1)"
MUT_RED="$(grep -E '^MUTATION-RED: ' "$OUT" | tail -1)"
rm -f "$OUT"
if [ -n "$SUMMARY" ]; then echo "SUMMARY: $SUMMARY"; fi
if [ -n "$MUT_RED" ]; then echo "$MUT_RED"; fi

echo
if [ "$RC" -eq 124 ]; then
    echo "RESULT: TIMEOUT"
    exit 124
elif [ "$RC" -eq 0 ]; then
    echo "RESULT: PASS"
    exit 0
else
    echo "RESULT: FAIL (exit=${RC})"
    exit 1
fi
