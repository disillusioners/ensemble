#!/usr/bin/env bash
# Test Pack: sonic_contract_v13_integration_gate
#
# Lane: sonic/contract-v13 (integration gate — sonic tester) · base a3c10b9ce · tip 2d3474541
#
# WHAT IT PINS (the C5 re-verify obligations, made OBSERVABLE + re-runnable):
#
#   L1 STATIC          — the v1.3 contract surface is GREEN: the assertions
#                         A12 (C4 knowledge-write contract, pinned BOTH ways),
#                         A24 (C1 explore-retry gate), A25 (C2 closed verdict
#                         vocabulary), A26 (C3 maintenancer invocation contract)
#                         and A27 (C5 re-verify gate) all PASS on the tree.
#   L2 SELF-TEST       — ASSERTION-LEVEL SENSITIVITY: every counter-mutation leg
#                         goes RED and NO leg is VACUOUS (a leg that stays GREEN
#                         under its own counter-mutation is a green that cannot
#                         fail — the C5 bar). Also: the good fixture produces no
#                         VACUOUS-FIXTURE line.
#   L3 BULK MUTATION   — TREE-LEVEL SENSITIVITY: restoring the PRE-EDIT artifacts
#                         (leader rule+workflow, developer rule+workflow+tools_note,
#                         reviewer rule+workflow, the spec) must drive A12, A24, A25,
#                         A26 and A27 ALL RED. A harness that cannot go red here
#                         is INERT and this leg fails loudly.
#   L4 POSITIVE CONTROL— after the restore the tree is clean and the static leg is
#                         byte-identical to L1's output.
#   L5 A/B IDENTITY    — the PRE-EXISTING reds are the SAME set before and after the
#                         commission: the base tree's FAIL set == the tip tree's FAIL
#                         set. A new red inside the range shows up as a SET DIFFERENCE
#                         (this is how A3/A9 stay attributed as pre-existing).
#
# The tree under test is NEVER mutated: the pack clones it (read-only on the source)
# and mutates the CLONE.
#
# Dual-layer timeout: outer `timeout 300` at invocation + inner 240 s guards.
# NO network, NO DB, NO daemon boot, NO live-install contact.
set -u

PACK="sonic_contract_v13_integration_gate"
TREE_UNDER_TEST="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
BASE_SHA="${SONIC_V13_BASE_SHA:-4d173f652}"       # A/B comparison base (range base)
PRE_EDIT_SHA="${SONIC_V13_PRE_EDIT_SHA:-a3c10b9ce}"  # pre-edit artifacts (bulk mutation)

# The v1.3 assertions that MUST be green on the tree under test.
REQUIRED_GREEN="A12 A24 A25 A26 A27"
# The paths the bulk mutation restores to their pre-edit state.
MUT_PATHS=(
  agents/sonic-leader/rule.md
  agents/sonic-leader/workflow.md
  agents/sonic-developer/rule.md
  agents/sonic-developer/workflow.md
  agents/sonic-developer/tools_note.md
  agents/sonic-reviewer/rule.md
  agents/sonic-reviewer/workflow.md
  .agents/shared/planning/sonic-team/phase1-implementation-spec-v1.1.md
)

echo "=== Test Pack: ${PACK} ==="
echo "tree under test : ${TREE_UNDER_TEST}"
echo "A/B base sha    : ${BASE_SHA}"
echo "pre-edit sha    : ${PRE_EDIT_SHA}"
START=$(date +%s)
FAILED=0

fail() { echo "FAIL ${PACK}: $*"; FAILED=1; }
pass() { echo "PASS ${PACK}: $*"; }

# --- preconditions (never degrade to a vacuous green) -------------------------
if [ ! -d "$TREE_UNDER_TEST/.git" ] && [ ! -f "$TREE_UNDER_TEST/.git" ]; then
  echo "RESULT: FAIL (the tree under test is not a git tree: ${TREE_UNDER_TEST})"
  exit 1
fi
for SHA in "$BASE_SHA" "$PRE_EDIT_SHA"; do
  if ! git -C "$TREE_UNDER_TEST" cat-file -e "${SHA}^{commit}" 2>/dev/null; then
    echo "RESULT: FAIL (NOT VERIFIABLE — commit ${SHA} is not reachable from the tree under test;"
    echo "                   this pack never reports a degraded reading as a pass)"
    exit 1
  fi
done
TIP_SHA="$(git -C "$TREE_UNDER_TEST" rev-parse HEAD)"

# --- clone the tree under test (read-only on the source) ----------------------
WORK="$(mktemp -d /tmp/sonic_v13_gate.XXXXXX)" || { echo "RESULT: FAIL (mktemp)"; exit 1; }
cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT
CLONE="${WORK}/clone"
git clone --quiet --shared --no-checkout "$TREE_UNDER_TEST" "$CLONE" >/dev/null 2>&1 \
  || { echo "RESULT: FAIL (clone of the tree under test failed)"; exit 1; }
git -C "$CLONE" checkout --quiet --detach "$TIP_SHA" \
  || { echo "RESULT: FAIL (checkout of ${TIP_SHA} in the clone)"; exit 1; }

run_static() {  # $1 = clone dir, $2 = output file
  ( cd "$1" && timeout 240 python3 test/packs/sonic_agent_defs_checks.py --static ) >"$2" 2>&1
  return $?
}

fail_ids() { grep '^FAIL' "$1" | awk '{print $2}' | sort | tr '\n' ' ' | sed 's/ *$//'; }
pass_ids() { grep '^PASS' "$1" | awk '{print $2}' | sort | tr '\n' ' ' | sed 's/ *$//'; }

# --- L1 STATIC: the v1.3 contract surface is green ---------------------------
echo
echo "=== L1 static — v1.3 assertions green ==="
run_static "$CLONE" "${WORK}/static_tip.txt"
L1_RC=$?
TIP_FAIL="$(fail_ids "${WORK}/static_tip.txt")"
TIP_PASS="$(pass_ids "${WORK}/static_tip.txt")"
echo "tip FAIL set: [${TIP_FAIL}]"
echo "tip PASS set: [${TIP_PASS}]"
for A in $REQUIRED_GREEN; do
  case " $TIP_PASS " in
    *" $A "*) : ;;
    *) fail "L1 required-green assertion ${A} is NOT green on the tree under test" ;;
  esac
done
[ "$L1_RC" -eq 0 ] && pass "L1 static leg exits 0 (no red at all)" \
  || echo "NOTE ${PACK}: L1 static leg exits ${L1_RC} (the pre-existing reds below are carried, not swallowed)"

# --- L2 SELF-TEST: assertion-level sensitivity -------------------------------
echo
echo "=== L2 self-test — counter-mutation sensitivity ==="
( cd "$CLONE" && timeout 240 python3 test/packs/sonic_agent_defs_checks.py --self-test ) \
  >"${WORK}/selftest.txt" 2>&1
L2_RC=$?
RED_LEGS="$(grep -c '^ *RED ' "${WORK}/selftest.txt" || true)"
VACUOUS="$(grep -c 'VACUOUS' "${WORK}/selftest.txt" || true)"
VAC_FIXTURE="$(grep -c 'VACUOUS-FIXTURE' "${WORK}/selftest.txt" || true)"
echo "RED legs: ${RED_LEGS}   VACUOUS lines: ${VACUOUS}   good-fixture failures: ${VAC_FIXTURE}"
if [ "$VACUOUS" -ne 0 ] || [ "$VAC_FIXTURE" -ne 0 ]; then
  fail "L2 the self-test reports a VACUOUS leg (a green that cannot fail) — see ${WORK}/selftest.txt"
else
  pass "L2 self-test: 0 VACUOUS legs, good fixture fully green"
fi
if [ "$L2_RC" -ne 0 ]; then fail "L2 self-test leg exits ${L2_RC} (expected 0)"; fi

# --- L3 BULK MUTATION: tree-level sensitivity --------------------------------
echo
echo "=== L3 bulk mutation — the pre-edit artifacts must drive A12/A24/A25/A26/A27 RED ==="
git -C "$CLONE" checkout --quiet "${PRE_EDIT_SHA}" -- "${MUT_PATHS[@]}" \
  || { echo "RESULT: FAIL (checkout of the pre-edit artifacts)"; exit 1; }
run_static "$CLONE" "${WORK}/static_mutant.txt"
MUT_FAIL="$(fail_ids "${WORK}/static_mutant.txt")"
echo "mutant FAIL set: [${MUT_FAIL}]"
for A in $REQUIRED_GREEN; do
  case " $MUT_FAIL " in
    *" $A "*) pass "L3 ${A} went RED under the pre-edit artifacts (the harness has teeth)" ;;
    *) fail "L3 ${A} stayed GREEN under the pre-edit artifacts — the harness is INERT" ;;
  esac
done

# --- L4 POSITIVE CONTROL: restore and go green again -------------------------
echo
echo "=== L4 positive control — restore, clean tree, green again ==="
git -C "$CLONE" checkout --quiet HEAD -- "${MUT_PATHS[@]}" \
  || { echo "RESULT: FAIL (restore of the tree)"; exit 1; }
DIRTY="$(git -C "$CLONE" status --porcelain)"
if [ -n "$DIRTY" ]; then fail "L4 the tree is not clean after the restore: ${DIRTY}"; else
  pass "L4 the tree is clean after the restore"; fi
run_static "$CLONE" "${WORK}/static_restored.txt"
if diff -q "${WORK}/static_tip.txt" "${WORK}/static_restored.txt" >/dev/null 2>&1; then
  pass "L4 the restored run is byte-identical to the L1 run (the green is real)"
else
  fail "L4 the restored run differs from the L1 run — the harness is not deterministic"
fi

# --- L5 A/B IDENTITY: the pre-existing reds are the same set before/after -----
echo
echo "=== L5 A/B identity — pre-existing FAIL set unchanged across the range ==="
git -C "$CLONE" checkout --quiet --detach "${BASE_SHA}" \
  || { echo "RESULT: FAIL (checkout of ${BASE_SHA})"; exit 1; }
run_static "$CLONE" "${WORK}/static_base.txt"
BASE_FAIL="$(fail_ids "${WORK}/static_base.txt")"
echo "base FAIL set: [${BASE_FAIL}]"
if [ "$BASE_FAIL" = "$TIP_FAIL" ]; then
  pass "L5 the FAIL set is IDENTICAL before and after the commission (${TIP_FAIL} — pre-existing, attributed)"
else
  fail "L5 the FAIL set CHANGED across the range: base [${BASE_FAIL}] vs tip [${TIP_FAIL}]"
fi

END=$(date +%s)
echo
echo "Pack inner runtime: $((END-START))s"
if [ "$FAILED" -eq 0 ]; then
  echo "RESULT: PASS"
  exit 0
fi
echo "RESULT: FAIL"
exit 1
