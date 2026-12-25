#!/usr/bin/env bash
# test/packs/promote_operator_attested_unit_test.sh
#
# Pack: promote_operator_attested_unit_test
# Scope: promote-rollback-accounting — the live-lane operator-attestation
#   gate (Outcome C): `promote.sh live --operator-attested` is an argv-only
#   operator flag that satisfies the live F2 gate WITHOUT claiming F2
#   closed (the journal keeps operator_attested:true /
#   f2_verified_closed:false + a provenance block). Plus the 24h
#   rollback-cap pins (cap 3 → 12) in launcher.sh / scripts/upgrade/lib.sh.
#   Wraps exactly one suite: tests/test_promote_operator_attested.sh.
#   The suite builds a throwaway fixture HOME (fake live install) and runs
#   the REAL promote.sh against it — every leg refuses pre-lock/pre-action,
#   so no daemon, no DB, no live contact, no mutation.
# Internal watchdog (Layer 2): 280s — unit-type limit per test-pack skill.
# Layer 1 (outer) is the dispatcher's `timeout 300` wrap.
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

PACK_NAME="promote_operator_attested_unit_test"
echo "=== Test Pack: ${PACK_NAME} ==="
echo "Repo:    $(pwd)"
echo "Started: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo

OUT="$(mktemp)"
set -o pipefail
timeout 280s bash tests/test_promote_operator_attested.sh 2>&1 | tee "$OUT"
RC=$?

SUMMARY="$(grep -E '== summary: [0-9]+ passed' "$OUT" | tail -1)"
rm -f "$OUT"
if [ -n "$SUMMARY" ]; then echo "SUMMARY: $SUMMARY"; fi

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
