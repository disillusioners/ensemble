#!/usr/bin/env bash
set -u

PACK_NAME="learning_engine_pointer_check_unit_test"
echo "=== Test Pack: ${PACK_NAME} ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (cannot cd)"; exit 1; }

PYTHON_BIN="$(command -v python3)"
if [ -z "$PYTHON_BIN" ]; then
    echo "FATAL: no python3"; echo "RESULT: FAIL"; exit 1
fi

SCRIPT="scripts/audit/plan_pointer_check.py"
if [ ! -f "$SCRIPT" ]; then
    echo "FATAL: missing $SCRIPT"; echo "RESULT: FAIL"; exit 1
fi

PASS=0
FAIL=0
check() {
    local label="$1" exp="$2" act="$3"
    if [ "$exp" = "$act" ]; then
        echo "  PASS: $label (rc=$act)"
        PASS=$((PASS+1))
    else
        echo "  FAIL: $label (expected rc=$exp, got rc=$act)"
        FAIL=$((FAIL+1))
    fi
}

make_fixture() {
    local dir="$1" pointer="$2"
    mkdir -p "$dir"
    cat > "$dir/architecture-recommendation.md" <<EOF
### 5.1 The landing table

| AMD | lands in | body text superseded | edit | STATUS |
|---|---|---|---|---|
| **AMD-X** | **P1** · T1.1 · G1.1 | $pointer | DONE | LANDED |

### 5.2 Residuals
EOF
    printf 'line1\nhello world\nline3\n' > "$dir/foo.md"
}

run_script() {
    "$PYTHON_BIN" "$SCRIPT" "$1" >/tmp/ptr_out.txt 2>&1
    echo $?
}

echo
echo "--- Part 1: fixture assertions ---"

D=$(mktemp -d)
make_fixture "$D" 'foo.md:2 — "hello world"'
RC=$(run_script "$D")
check "positive (line holds quote)" 0 "$RC"
rm -rf "$D"

D=$(mktemp -d)
make_fixture "$D" 'foo.md:3 — "hello world"'
RC=$(run_script "$D")
check "negative (a) shifted line" 1 "$RC"
rm -rf "$D"

D=$(mktemp -d)
make_fixture "$D" 'foo.md:2 — "hello WORLD"'
RC=$(run_script "$D")
check "negative (b) non-substring quote" 1 "$RC"
rm -rf "$D"

D=$(mktemp -d)
make_fixture "$D" 'bar.md:2 — "hello world"'
RC=$(run_script "$D")
check "negative (c) missing file" 1 "$RC"
rm -rf "$D"

D=$(mktemp -d)
make_fixture "$D" 'foo.md:99 — "hello world"'
RC=$(run_script "$D")
check "negative (c) out-of-range line" 1 "$RC"
rm -rf "$D"

# Negative (d): genuine wrong-row (AMD-4 style)
D=$(mktemp -d)
mkdir -p "$D"
cat > "$D/architecture-recommendation.md" <<'EOF'
### 5.1 The landing table

| AMD | lands in | body text superseded | edit | STATUS |
|---|---|---|---|---|
| **AMD-4** | **P4** · T4.1 + T4.8 · **G4.3** + G4.11 | phase4.md:97 — "(instance_id, candidate_slug, created_at)"; phase4.md:246 — "(instance_id, candidate_slug, created_at)" | DONE | LANDED |

### 5.2 Residuals
EOF
"$PYTHON_BIN" - "$D" <<'PY'
import sys
d=sys.argv[1]
lines=[""]*246
lines[96]="| T4.9 | pack reg row mentioning (instance_id, candidate_slug, created_at) |"
lines[245]="| G4.3 | join answers (instance_id, candidate_slug, created_at) |"
open(d+"/phase4.md","w").write("\n".join(lines)+"\n")
PY
RC=$("$PYTHON_BIN" "$SCRIPT" "$D" >/tmp/ptr_out.txt 2>&1; echo $?)
if grep -q "wrong-row" /tmp/ptr_out.txt; then
    check "negative (d) wrong-row task row" 1 "$RC"
else
    check "negative (d) wrong-row task row" 1 0
fi
rm -rf "$D"

# Negative (e): emphasis-only advisory holds (bold quote, unbolded line)
D=$(mktemp -d)
make_fixture "$D" 'foo.md:2 — "hello **world**"'
RC=$(run_script "$D")
# should HOLD (exit 0) but print advisory
if [ "$RC" = "0" ] && grep -q "ADVISORY (emphasis-only)" /tmp/ptr_out.txt; then
    check "negative (e) emphasis-only advisory holds" 0 "$RC"
else
    check "negative (e) emphasis-only advisory holds" 0 1
fi
rm -rf "$D"

echo
echo "Part 1 summary: PASS=$PASS FAIL=$FAIL"

echo
echo "--- Part 2: real plan set ---"
REAL_OUT=$("$PYTHON_BIN" "$SCRIPT" ".agents/shared/planning/learning-engine" 2>&1)
REAL_RC=$?
echo "$REAL_OUT"
echo "real exit code: $REAL_RC"

REAL_TOTAL=$(echo "$REAL_OUT" | grep -oE '^[0-9]+ total' | grep -oE '^[0-9]+')
echo "real total: ${REAL_TOTAL:-<none>}"
if [ "${REAL_TOTAL:-0}" -ge 41 ] 2>/dev/null; then
    echo "  PASS: real total magnitude (>=41, got ${REAL_TOTAL})"
    PASS=$((PASS+1))
else
    echo "  FAIL: real total magnitude (expected >=41, got ${REAL_TOTAL:-none})"
    FAIL=$((FAIL+1))
fi

# Assert 0 FAIL on real set now
REAL_FAIL=$(echo "$REAL_OUT" | grep -oE '/ [0-9]+ FAIL' | grep -oE '[0-9]+' | tail -1)
if [ "${REAL_FAIL:-99}" = "0" ]; then
    echo "  PASS: real set has 0 FAIL"
    PASS=$((PASS+1))
else
    echo "  FAIL: real set has ${REAL_FAIL} FAIL (expected 0)"
    FAIL=$((FAIL+1))
fi

echo
echo "== summary =="
echo "PASS=$PASS FAIL=$FAIL"
if [ "$FAIL" -eq 0 ]; then
    echo "RESULT: PASS"
    exit 0
else
    echo "RESULT: FAIL"
    exit 1
fi
