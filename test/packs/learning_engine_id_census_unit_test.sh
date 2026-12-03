#!/usr/bin/env bash
# Test Pack: learning_engine_id_census_unit_test
# NOTE: `set -e` is DELIBERATELY absent — the negative fixtures below
#       capture non-zero RCs; enabling it would abort the pack on the first
#       RED case and defeat the negatives.
set -u

PACK_NAME="learning_engine_id_census_unit_test"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL"; exit 1; }

# interpreter (used in run_census)
PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"
[ -x "$PYTHON_BIN" ] || PYTHON_BIN="$(command -v python3)"
CENSUS="scripts/audit/plan_set_id_census.py"

echo "=== Test Pack: ${PACK_NAME} ==="

# temp-file cleanup (RUN_OUT files + copies)
_CLEANUP_FILES=()
trap 'rm -f "${_CLEANUP_FILES[@]}" 2>/dev/null; rm -rf "$TMPROOT" 2>/dev/null' EXIT

PASS=0
FAIL=0
fail() { echo "  FAIL: $1"; FAIL=$((FAIL+1)); }
pass() { echo "  PASS: $1"; PASS=$((PASS+1)); }

run_census() {
    # $1 = dir; sets RUN_RC and RUN_OUT (stdout file, tracked for cleanup)
    RUN_OUT="$(mktemp)"
    _CLEANUP_FILES+=("$RUN_OUT")
    "$PYTHON_BIN" "$CENSUS" "$1" >"$RUN_OUT" 2>&1
    RUN_RC=$?
}

TMPROOT="$(mktemp -d)"

# ---------- Part 1: fixtures ----------
# 1. FUSED first cell with + (undeclared) -> RED
D="$TMPROOT/fused_plus"; mkdir -p "$D"
cat > "$D/phase1-plan.md" <<'EOF'
# phase1
| ID | x |
|---|---|
| D1.1 + D2.2 | fused |
EOF
run_census "$D"
if [ "$RUN_RC" -ne 0 ] && grep -q "undeclared=[1-9]" "$RUN_OUT"; then pass "fused + detected"; else fail "fused + not detected (rc=$RUN_RC)"; fi

# 2. FUSED first cell with , glue -> RED
D="$TMPROOT/fused_comma"; mkdir -p "$D"
cat > "$D/phase1-plan.md" <<'EOF'
# phase1
| ID | x |
|---|---|
| D3.3 , D4.4 | fused |
EOF
run_census "$D"
if [ "$RUN_RC" -ne 0 ] && grep -q "undeclared=[1-9]" "$RUN_OUT"; then pass "fused , detected"; else fail "fused , not detected"; fi

# 3. FUSED first cell with || glue (escaped) -> RED
D="$TMPROOT/fused_pipe"; mkdir -p "$D"
cat > "$D/phase1-plan.md" <<'EOF'
# phase1
| ID | x |
|---|---|
| D5.5 \|\| D6.6 | fused |
EOF
run_census "$D"
if [ "$RUN_RC" -ne 0 ] && grep -q "undeclared=[1-9]" "$RUN_OUT"; then pass "fused || detected"; else fail "fused || not detected"; fi

# 4. DUPLICATED id -> RED
D="$TMPROOT/dup"; mkdir -p "$D"
cat > "$D/phase1-plan.md" <<'EOF'
# phase1
| ID | x |
|---|---|
| D1.1 | a |
| D1.1 | b |
EOF
run_census "$D"
if [ "$RUN_RC" -ne 0 ] && grep -q "duplicate: [1-9]" "$RUN_OUT"; then pass "duplicate detected"; else fail "duplicate not detected"; fi

# 5. MISSING row (orphan) -> RED
D="$TMPROOT/orphan"; mkdir -p "$D"
cat > "$D/phase1-plan.md" <<'EOF'
# phase1
| ID | x |
|---|---|
| D1.1 | references D9.9 |
EOF
run_census "$D"
if [ "$RUN_RC" -ne 0 ] && grep -q "orphan: [1-9]" "$RUN_OUT"; then pass "orphan detected"; else fail "orphan not detected"; fi

# 6. SCOPING POSITIVE: non-table line with || quoted -> GREEN (no fusion)
D="$TMPROOT/scope"; mkdir -p "$D"
cat > "$D/phase1-plan.md" <<'EOF'
# phase1
Some prose: any fused `||` row is bad.

| ID | x |
|---|---|
| D1.1 | x |
EOF
run_census "$D"
if [ "$RUN_RC" -eq 0 ] && grep -q "undeclared=0" "$RUN_OUT"; then pass "scoping positive (no fusion)"; else fail "scoping positive failed (rc=$RUN_RC)"; fi

# 7. sweep space + hyphen forms caught
D="$TMPROOT/sweep1"; mkdir -p "$D"
cat > "$D/phase1-plan.md" <<'EOF'
# phase1
This row says 20 labels retired.
This row says 20-labels retired.

| ID | x |
|---|---|
| D1.1 | x |
EOF
run_census "$D"
if [ "$RUN_RC" -ne 0 ] && grep -q "sweep_unmarked=[2-9]" "$RUN_OUT"; then pass "sweep space+hyphen caught"; else fail "sweep space+hyphen (rc=$RUN_RC)"; fi

# 8. other 11 sites caught
D="$TMPROOT/sweep2"; mkdir -p "$D"
cat > "$D/phase1-plan.md" <<'EOF'
# phase1
The other 11 sites are NAMED as the v2 extension list.

| ID | x |
|---|---|
| D1.1 | x |
EOF
run_census "$D"
if [ "$RUN_RC" -ne 0 ] && grep -q "sweep_unmarked=[1-9]" "$RUN_OUT"; then pass "sweep other-11 caught"; else fail "sweep other-11 (rc=$RUN_RC)"; fi

# 9. eight sites / NINE carriers NOT caught (strengthened: assert specific counter)
D="$TMPROOT/sweep3"; mkdir -p "$D"
cat > "$D/phase1-plan.md" <<'EOF'
# phase1
eight sites missed in injector census.
NINE carriers in brief input.

| ID | x |
|---|---|
| D1.1 | x |
EOF
run_census "$D"
if [ "$RUN_RC" -eq 0 ] && grep -q "sweep_unmarked=0" "$RUN_OUT"; then pass "sweep exclusions not caught"; else fail "sweep exclusions wrongly caught (rc=$RUN_RC)"; fi

# 10. OFF-LIST negative: non-declared id becomes multi-table -> RED
D="$TMPROOT/offlist"; mkdir -p "$D"
cp -r ".agents/shared/planning/learning-engine/." "$D/"
# mutation: add G9.9 (single-table nowhere) as a first-cell id-row into a SECOND phase body
# COLLATERAL (do NOT simplify): a G-id has NO ledger pair, so it becomes
# multi-table ONLY by appearing in TWO phase bodies -- one body leaves it
# single-table and the off-list assertion never fires. Injecting into two
# phase bodies also co-fires the DUPLICATE rule (two_phase_bodies=1) alongside
# the pairing counter this fixture asserts; that co-fire is EXPECTED and
# harmless -- the fixture's assertion targets the `multi-table ids not on list`
# counter. Do NOT reduce to one body: that would retire the off-list test
# entirely (the reviewer's warning -- minimal for the property, never simplify
# into silence).
printf '\n| G9.9 | injected off-list |\n' >> "$D/phase2-plan.md"
printf '\n| G9.9 | injected off-list |\n' >> "$D/phase4-plan.md"
run_census "$D"
if [ "$RUN_RC" -ne 0 ] && grep -q "multi-table ids not on list: [1-9]" "$RUN_OUT"; then pass "off-list multi-table detected"; else fail "off-list not detected (rc=$RUN_RC)"; cat "$RUN_OUT" | grep -i "multi-table"; fi

# 11. SIXTH-POSITION negative: D5.3 exceeds expected max 5 -> RED
D="$TMPROOT/sixth"; mkdir -p "$D"
cp -r ".agents/shared/planning/learning-engine/." "$D/"
# mutation: add a sixth occurrence of D5.3 in a new table
printf '\n| D5.3 | sixth position |\n' >> "$D/phase1-plan.md"
run_census "$D"
if [ "$RUN_RC" -ne 0 ] && grep -q "pointer expected-count violations: [1-9]" "$RUN_OUT"; then pass "sixth-position pointer violation detected"; else fail "sixth-position not detected (rc=$RUN_RC)"; cat "$RUN_OUT" | grep -i "pointer"; fi

# ---------- Part 2: real set (NOT a fixture) ----------
echo
echo "=== Part 2: real plan set (not a fixture) ==="
REAL_OUT="$(mktemp)"
_CLEANUP_FILES+=("$REAL_OUT")
"$PYTHON_BIN" "$CENSUS" ".agents/shared/planning/learning-engine" >"$REAL_OUT" 2>&1
REAL_RC=$?
cat "$REAL_OUT"
echo "REAL EXIT=$REAL_RC"
if grep -q "id_rows: [1-9]" "$REAL_OUT"; then pass "real set non-trivial (id_rows>0)"; else fail "real set trivial"; fi

echo
echo "== summary =="
echo "11 fixture assertions + 1 real-set check: PASS=$PASS FAIL=$FAIL"
if [ "$FAIL" -eq 0 ]; then echo "RESULT: PASS"; exit 0; else echo "RESULT: FAIL"; exit 1; fi
