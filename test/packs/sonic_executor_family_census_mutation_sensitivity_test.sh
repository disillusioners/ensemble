#!/usr/bin/env bash
# ============================================================================
# test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh
#   sonic — the executor-family CENSUS declaration is LOAD-BEARING (M1/M2/M3)
#   plus an INDEPENDENT POSITIVE CONTROL.
# ============================================================================
# WHAT THIS PACK PROVES (and what it refuses to claim):
#   The build-time working-tree census
#   (scripts/upgrade/executor_family.sh :: executor_family_verify_working_tree_census,
#   the function scripts/upgrade/stage.sh:804 calls before it assembles the
#   payload) is STRICT over scripts/maintenance/: every regular file that
#   EXISTS must be a DECLARED member of executor_family_paths.  A declaration
#   that is present-but-unload-bearing is a SILENT build-time hole; this pack
#   MEASURES that load-bearingness by MUTATION on scratch copies.
#
#   LEGS (each on its OWN scratch copy of the tip — the tree under test is
#   READ ONLY; the mutants are never committed and never touch the tree):
#     PC  POSITIVE CONTROL — an UNTOUCHED scratch copy must be GREEN on the
#        same legs every mutant is judged against.  Without it, a mutant that
#        "goes red" because the HARNESS is broken proves nothing.
#     M1  remove ONLY the executor_family_paths() entry  -> the CENSUS must go
#        RED naming the file, and the declaration pytest must go RED.
#     M2  remove ONLY the Python-mirror entry
#        (EXECUTOR_FAMILY_PATHS in daemon/tools/upgrade_journal.py) -> the
#        BYTE-PARITY leg must go RED.  The census is EXPECTED to stay GREEN:
#        it reads the SHELL list only.  A RED census here would mean the
#        census and the mirror are not what they claim to be.
#     M3  remove ONLY the executor_family_exec_paths() entry -> the
#        EXEC_NEW named-declaration node must go RED.  The census is EXPECTED
#        to stay GREEN (same reason as M2).
#
#   A MUTANT THAT DOES NOT GO RED IS A FINDING (non-zero exit), never a
#   papering-over.  So is a POSITIVE CONTROL that is not green.
#
# FENCES:
#   * scratch copies only (mktemp + git archive); the tree under test is READ
#     ONLY — the pack writes NOTHING into it and runs NO git write anywhere
#     (no commit, no tag, no worktree add, no stash);
#   * NO daemon, NO live-install dir, NO network, NO prod DB, NO version bump,
#     NO tag, NO stage, NO promote;
#   * the pack it drives is the HERMETIC repo pack (it builds its own mktemp
#     fixtures);
#   * every invocation is timeout-wrapped (dual layer: outer timeout here,
#     inner timeout per pack/pytest call);
#   * the environment is NEVER printed (no bare `env`), and no `#` comment
#     ever sits inside a backslash-continued command.
#
# USAGE:
#   cd $WT && timeout 900 bash test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh
#   PYTHON_BIN=/path/to/python WT=/path/to/tree bash .../sonic_executor_family_census_mutation_sensitivity_test.sh
# ============================================================================
set -u

PACK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WT="${WT:-$(cd "$PACK_DIR/../.." && pwd)}"
TIMEOUT_BIN="${TIMEOUT_BIN:-timeout}"

# The two ids subtracted below were DETERMINISTIC PRE-EXISTING reds in
# tests/unit/test_executor_family_retention_elements.py: the SAME two node ids
# (test_assertion_names_have_no_duplicates_or_losses and
# test_line_accounting_reconciles) at base 59c2771af (2F/22P) and at base
# 17a8b410ad (2F/22P) — the house-reliability pack grew
# tests/test_executor_family_payload.sh without the retention file's accounting
# constants being re-derived.  They were NOT caused by the declaration and were
# recorded as a quarantine row in .agents/tester/QUARANTINE.md.
#
# RESOLVED by the OWNING RE-PIN (module commit 879e6c75e, merged into the lane
# as efb7d45ff), which re-derived EXPECTED_LABEL_COUNTS 75 -> 88 and the line
# accounting 968 -> 1139.  Those two nodes are GREEN on this tree and the
# QUARANTINE row now lives under "## Resolved (history)" — it is no longer an
# active quarantine.
#
# The subtraction list below is RETAINED DELIBERATELY and is a NO-OP on this tree:
#   * the F2 SYNTH leg's exact-subtraction discrimination needs a POPULATED list
#     — the near-miss ::test_line_accounting_reconciles_v2 must SURVIVE the
#     subtraction while the two exact ids are removed — and that discrimination is
#     only meaningful against a list that actually subtracts something;
#   * the two nodes' verdicts are PROVABLY INVARIANT under this pack's mutants:
#     M1/M2/M3 touch the executor-family DECLARATION files only
#     (scripts/upgrade/executor_family.sh and the daemon/tools/upgrade_journal.py
#     mirror), never the retention-elements file nor its input
#     (tests/test_executor_family_payload.sh) — so a retained list can never mask
#     a mutant signal.
#
# RESIDUAL, stated honestly: if either of the two nodes ever goes RED again it
# would be SUBTRACTED here, i.e. it would NOT surface as a "new red" in this
# pack's own signal.  It does surface in the declaration pytest output the pack
# already captures, and it needs a NEW quarantine row: a row for a red that is no
# longer red is a stale row, and the inverse — a red with no row — is the same
# defect.
PREEXISTING_REDS="tests/unit/test_executor_family_retention_elements.py::test_assertion_names_have_no_duplicates_or_losses
tests/unit/test_executor_family_retention_elements.py::test_line_accounting_reconciles"

PASS=0
FAIL=0
FAILED_TESTS=""
_pass() { PASS=$((PASS + 1)); }
_fail() {
    FAIL=$((FAIL + 1))
    FAILED_TESTS="$FAILED_TESTS
  x $1"
    printf 'FAIL: %s\n' "$1" >&2
    if [ "$#" -gt 1 ]; then
        printf '      expected: %s\n      actual:   %s\n' "$2" "$3" >&2
    fi
    return 0
}
assert_eq() {
    local name="$1" expected="$2" actual="$3"
    if [ "$expected" = "$actual" ]; then _pass; else _fail "$name" "$expected" "$actual"; fi
}
assert_contains() {
    local name="$1" needle="$2" haystack="$3"
    case "$haystack" in
        *"$needle"*) _pass ;;
        *) _fail "$name" "contains '$needle'" "$haystack" ;;
    esac
}
assert_nonempty() {
    local name="$1" actual="$2"
    if [ -n "$actual" ]; then _pass; else _fail "$name" "non-empty" "$actual"; fi
}
section() { printf '\n== %s ==\n' "$1"; }

# ── the interpreter the daemon-side mirror is imported with ───────────────
# The payload pack's parity leg (7b) resolves its interpreter from
# $REPO_ROOT/.venv/bin/python.  A scratch copy has no .venv, so the pack
# symlinks the canonical venv into it; otherwise 7b would fail for a
# HARNESS reason (no interpreter) in EVERY leg and the mutants would look
# "red" for free.  The positive control is what catches exactly that.
VENV_SRC=""
for _cand in "$WT/.venv" "/home/nea/ensemble-src/.venv"; do
    if [ -x "$_cand/bin/python" ]; then VENV_SRC="$_cand"; break; fi
done
if [ -n "${PYTHON_BIN:-}" ]; then
    PY="$PYTHON_BIN"
elif [ -n "$VENV_SRC" ]; then
    PY="$VENV_SRC/bin/python"
else
    PY="$(command -v python3 || true)"
fi
if [ -z "$PY" ] || [ ! -x "$PY" ]; then
    printf 'FATAL: no usable python interpreter (set PYTHON_BIN)\n' >&2
    exit 2
fi

if ! git -C "$WT" rev-parse --git-dir >/dev/null 2>&1; then
    printf 'FATAL: %s is not a git tree (git archive builds the scratch copies)\n' "$WT" >&2
    exit 2
fi
TIP="$(git -C "$WT" rev-parse HEAD)"

SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/sonic-exec-family.XXXXXX")"
cleanup() { rm -rf "$SCRATCH"; }
trap cleanup EXIT

# make_scratch <name> -> echoes the path
make_scratch() {
    local name="$1" dst="$SCRATCH/$1"
    mkdir -p "$dst"
    git -C "$WT" archive "$TIP" | tar -x -C "$dst"
    if [ -n "$VENV_SRC" ]; then
        ln -sfn "$VENV_SRC" "$dst/.venv"
    fi
    printf '%s\n' "$dst"
}

# extract_failed_nodeids — read lines on stdin; emit the FAILED node id from
# each, stripping an optional trailing " - <reason>" suffix (pytest's
# untrimmed reprcrash form).  Shared by the real run_legs path and the
# synthetic self-check below, so both exercise identical code.
#   Input:  "FAILED <nodeid>"  or  "FAILED <nodeid> - <reason>"
#   Output: "<nodeid>" (one per line)
extract_failed_nodeids() {
    sed -n 's/^FAILED[[:space:]]\{1,\}//p' \
        | sed 's/ - [A-Za-z_][A-Za-z0-9_.]*:.*//' \
        | sed 's/[[:space:]]*$//'
}

# run_legs <root> — writes the per-leg results into <root>:
#   .res_census_rc   the census exit code
#   .res_census_err  the census stderr
#   .res_newreds     the pytest FAILED set MINUS the two documented pre-existing reds
#   .res_packfail    the number of payload-pack failures
run_legs() {
    local root="$1" census_rc packfails
    ( cd "$root" && bash scripts/upgrade/executor_family.sh \
        --working-tree-census "$root" >"$root/.census.out" 2>"$root/.census.err" )
    census_rc=$?
    printf '%s\n' "$census_rc" > "$root/.res_census_rc"
    ( cd "$root" && PYTHONDONTWRITEBYTECODE=1 "$TIMEOUT_BIN" 300 "$PY" -m pytest \
        tests/unit/test_executor_family_declarations.py \
        tests/unit/test_disk_executor_family_declaration.py \
        tests/unit/test_executor_family_retention_elements.py \
        -q -p no:cacheprovider --tb=no ) >"$root/.pytest.out" 2>&1
    ( cd "$root" && "$TIMEOUT_BIN" 600 bash tests/test_executor_family_payload.sh ) \
        >"$root/.pack.out" 2>&1
    grep '^FAILED' "$root/.pytest.out" 2>/dev/null \
        | extract_failed_nodeids \
        | grep -v -x -F "$PREEXISTING_REDS" | sort -u > "$root/.res_newreds" || true
    packfails="$(grep -c '^FAIL:' "$root/.pack.out" 2>/dev/null || true)"
    [ -z "$packfails" ] && packfails=0
    printf '%s\n' "$packfails" > "$root/.res_packfail"
}

printf 'sonic executor-family census mutation-sensitivity pack\n'
printf 'tree=%s\ntip=%s\npython=%s\n' "$WT" "$TIP" "$PY"

# ── PC: the POSITIVE CONTROL (an UNTOUCHED scratch copy) ──────────────────
section "POSITIVE CONTROL (untouched scratch copy)"
CTRL="$(make_scratch ctrl)"
run_legs "$CTRL"
C_RC="$(cat "$CTRL/.res_census_rc")"
C_ERR="$(cat "$CTRL/.census.err" 2>/dev/null)"
C_NEWRED="$(cat "$CTRL/.res_newreds")"
C_PACKFAIL="$(cat "$CTRL/.res_packfail")"
assert_eq "PC: the census is GREEN on the untouched tree" "0" "$C_RC"
assert_eq "PC: the census prints no offending path" "" "$C_ERR"
assert_eq "PC: the declaration pytest has NO new red" "" "$C_NEWRED"
assert_eq "PC: the payload pack has NO failure" "0" "$C_PACKFAIL"
if [ "$C_PACKFAIL" != "0" ]; then
    printf 'HARNESS PROBLEM — the positive control is red; the mutant legs below would prove nothing:\n' >&2
    grep '^FAIL:' "$CTRL/.pack.out" 2>/dev/null >&2
fi

# ── M1: the SHIPPED-SET entry is load-bearing ─────────────────────────────
section "M1 (shipped-set entry removed -> the census must refuse)"
M1="$(make_scratch m1)"
python3 - "$M1/scripts/upgrade/executor_family.sh" <<'PYEOF'
import sys
path = sys.argv[1]
needle = "scripts/maintenance/create_stage_tree.sh"
with open(path, "r", encoding="utf-8") as f:
    lines = f.readlines()
hits = [i for i, ln in enumerate(lines) if ln.rstrip("\n") == needle]
if len(hits) < 2:
    sys.exit("M1 SETUP FAILED: expected the name in BOTH the shipped set and the exec list")
del lines[hits[0]]  # the executor_family_paths() entry only
with open(path, "w", encoding="utf-8") as f:
    f.writelines(lines)
PYEOF
if [ "$?" -ne 0 ]; then
    _fail "M1: the mutant could not be applied" "applied" "setup failure"
else
    run_legs "$M1"
    M1_RC="$(cat "$M1/.res_census_rc")"
    M1_ERR="$(cat "$M1/.census.err" 2>/dev/null)"
    M1_NEWRED="$(cat "$M1/.res_newreds")"
    M1_PACKFAIL="$(cat "$M1/.res_packfail")"
    assert_eq "M1: the census refuses (rc != 0)" "1" "$M1_RC"
    assert_contains "M1: the refusal NAMES the undeclared file" \
        "scripts/maintenance/create_stage_tree.sh" "$M1_ERR"
    assert_nonempty "M1: the declaration pytest went RED" "$M1_NEWRED"
    if [ "$M1_PACKFAIL" -gt 0 ]; then _pass; else
        _fail "M1: the payload pack went RED" ">=1 failure" "0 failures"
    fi
fi

# ── M2: the PYTHON MIRROR entry is load-bearing (byte parity) ────────────
section "M2 (python-mirror entry removed -> the parity leg must refuse)"
M2="$(make_scratch m2)"
python3 - "$M2/daemon/tools/upgrade_journal.py" <<'PYEOF'
import sys
path = sys.argv[1]
needle = '    "scripts/maintenance/create_stage_tree.sh",'
with open(path, "r", encoding="utf-8") as f:
    lines = f.readlines()
hits = [i for i, ln in enumerate(lines) if ln.rstrip("\n") == needle]
if len(hits) != 1:
    sys.exit("M2 SETUP FAILED: expected exactly 1 mirror entry")
del lines[hits[0]]
with open(path, "w", encoding="utf-8") as f:
    f.writelines(lines)
PYEOF
if [ "$?" -ne 0 ]; then
    _fail "M2: the mutant could not be applied" "applied" "setup failure"
else
    run_legs "$M2"
    M2_RC="$(cat "$M2/.res_census_rc")"
    M2_NEWRED="$(cat "$M2/.res_newreds")"
    M2_PACKFAIL="$(cat "$M2/.res_packfail")"
    assert_eq "M2: the census stays GREEN (it reads the SHELL list only)" "0" "$M2_RC"
    assert_nonempty "M2: the declaration pytest went RED (mirror pins)" "$M2_NEWRED"
    if [ "$M2_PACKFAIL" -gt 0 ]; then _pass; else
        _fail "M2: the payload pack's byte-parity leg went RED" ">=1 failure" "0 failures"
    fi
    assert_contains "M2: the failing pack leg IS the byte-parity leg" \
        "the python family mirror equals the shell list" \
        "$(grep '^FAIL:' "$M2/.pack.out" 2>/dev/null)"
fi

# ── M3: the EXEC-LIST entry is load-bearing (the EXEC_NEW pin) ───────────
section "M3 (exec-list entry removed -> the EXEC_NEW pin must refuse)"
M3="$(make_scratch m3)"
python3 - "$M3/scripts/upgrade/executor_family.sh" <<'PYEOF'
import sys
path = sys.argv[1]
needle = "scripts/maintenance/create_stage_tree.sh"
with open(path, "r", encoding="utf-8") as f:
    lines = f.readlines()
hits = [i for i, ln in enumerate(lines) if ln.rstrip("\n") == needle]
if len(hits) < 2:
    sys.exit("M3 SETUP FAILED: expected the name in BOTH the shipped set and the exec list")
del lines[hits[-1]]  # the executor_family_exec_paths() entry only
with open(path, "w", encoding="utf-8") as f:
    f.writelines(lines)
PYEOF
if [ "$?" -ne 0 ]; then
    _fail "M3: the mutant could not be applied" "applied" "setup failure"
else
    run_legs "$M3"
    M3_RC="$(cat "$M3/.res_census_rc")"
    M3_NEWRED="$(cat "$M3/.res_newreds")"
    assert_eq "M3: the census stays GREEN (it reads the SHIPPED SET, not the exec list)" "0" "$M3_RC"
    assert_contains "M3: the EXEC_NEW named-declaration node went RED" \
        "test_new_exec_member_in_exec_list" "$M3_NEWRED"
fi

# ── F2: both-forms + synthetic self-check (suffix handling) ──────────────
section "F2 (both-forms + synthetic self-check)"
BF="$(make_scratch bf)"
# hermetic fixture (scratch copy ONLY): a parametrized node id containing " - " that FAILS
HERM_FILE="tests/unit/test_hermetic_fixture_f2.py"
cat > "$BF/$HERM_FILE" <<'HERM_PYEOF'
import pytest

@pytest.mark.parametrize("x", [0], ids=["census: hermetic - fixture id"])
def test_hermetic_fails(x):
    assert False, "msg"
HERM_PYEOF
( cd "$BF" && PYTHONDONTWRITEBYTECODE=1 "$TIMEOUT_BIN" 300 "$PY" -m pytest \
    tests/unit/test_executor_family_declarations.py \
    tests/unit/test_disk_executor_family_declaration.py \
    tests/unit/test_executor_family_retention_elements.py \
    -q -p no:cacheprovider --tb=no ) >"$BF/.pytest_tbno.out" 2>&1
( cd "$BF" && CI=1 PYTHONDONTWRITEBYTECODE=1 "$TIMEOUT_BIN" 300 "$PY" -m pytest \
    tests/unit/test_executor_family_declarations.py \
    tests/unit/test_disk_executor_family_declaration.py \
    tests/unit/test_executor_family_retention_elements.py \
    -q -p no:cacheprovider ) >"$BF/.pytest_notb.out" 2>&1
BF_EXT_TBNO="$(grep '^FAILED' "$BF/.pytest_tbno.out" 2>/dev/null | extract_failed_nodeids | sort -u)"
BF_EXT_NOTB="$(grep '^FAILED' "$BF/.pytest_notb.out" 2>/dev/null | extract_failed_nodeids | sort -u)"
BF_NR_TBNO="$(grep '^FAILED' "$BF/.pytest_tbno.out" 2>/dev/null | extract_failed_nodeids | grep -v -x -F "$PREEXISTING_REDS" | sort -u)"
BF_NR_NOTB="$(grep '^FAILED' "$BF/.pytest_notb.out" 2>/dev/null | extract_failed_nodeids | grep -v -x -F "$PREEXISTING_REDS" | sort -u)"
assert_eq "F2: extracted FAILED sets identical across forms" "$BF_EXT_TBNO" "$BF_EXT_NOTB"
assert_eq "F2: post-subtraction newreds identical across forms" "$BF_NR_TBNO" "$BF_NR_NOTB"
assert_eq "F2: post-subtraction newreds empty (with --tb=no)" "" "$BF_NR_TBNO"
assert_eq "F2: post-subtraction newreds empty (without --tb=no)" "" "$BF_NR_NOTB"

# hermetic fixture run: non-vacuity proof that the two forms differ byte-for-byte
( cd "$BF" && PYTHONDONTWRITEBYTECODE=1 "$TIMEOUT_BIN" 300 "$PY" -m pytest \
    "$HERM_FILE" -q -p no:cacheprovider --tb=no ) >"$BF/.herm_tbno.out" 2>&1
( cd "$BF" && CI=1 PYTHONDONTWRITEBYTECODE=1 "$TIMEOUT_BIN" 300 "$PY" -m pytest \
    "$HERM_FILE" -q -p no:cacheprovider ) >"$BF/.herm_notb.out" 2>&1
HERM_EXPECTED="$(cd "$BF" && "$PY" -m pytest "$HERM_FILE" --collect-only -q 2>/dev/null | grep -F "$HERM_FILE" | head -n 1)"
HERM_RAW_TBNO="$(grep '^FAILED' "$BF/.herm_tbno.out" 2>/dev/null | head -n 1)"
HERM_RAW_NOTB="$(grep '^FAILED' "$BF/.herm_notb.out" 2>/dev/null | head -n 1)"
assert_eq "F2 hermetic: form A raw FAILED line has no suffix" "FAILED ${HERM_EXPECTED}" "$HERM_RAW_TBNO"
case "$HERM_RAW_NOTB" in
    "FAILED ${HERM_EXPECTED} - "*) _pass ;;
    *) _fail "F2 hermetic: form B raw FAILED line has a suffix" "FAILED <id> - <reason>" "$HERM_RAW_NOTB" ;;
esac
HERM_EXT_TBNO="$(grep '^FAILED' "$BF/.herm_tbno.out" 2>/dev/null | extract_failed_nodeids)"
HERM_EXT_NOTB="$(grep '^FAILED' "$BF/.herm_notb.out" 2>/dev/null | extract_failed_nodeids)"
assert_eq "F2 hermetic: extracted ids identical across forms" "$HERM_EXT_TBNO" "$HERM_EXT_NOTB"
assert_eq "F2 hermetic: extracted id equals full expected id" "$HERM_EXPECTED" "$HERM_EXT_TBNO"
HERM_NR_TBNO="$(grep '^FAILED' "$BF/.herm_tbno.out" 2>/dev/null | extract_failed_nodeids | grep -v -x -F "$PREEXISTING_REDS" | sort -u)"
HERM_NR_NOTB="$(grep '^FAILED' "$BF/.herm_notb.out" 2>/dev/null | extract_failed_nodeids | grep -v -x -F "$PREEXISTING_REDS" | sort -u)"
assert_eq "F2 hermetic: survives PREEXISTING_REDS (form A)" "$HERM_EXPECTED" "$HERM_NR_TBNO"
assert_eq "F2 hermetic: survives PREEXISTING_REDS (form B)" "$HERM_EXPECTED" "$HERM_NR_NOTB"

# pin the real " - " ids
REAL_DASH_IDS="$(cd "$BF" && "$PY" -m pytest tests/unit/test_executor_family_retention_elements.py --collect-only -q 2>/dev/null | grep '^tests/unit/test_executor_family_retention_elements.py' | grep ' - ')"
REAL_SORTED="$(printf '%s\n' "$REAL_DASH_IDS" | sort -u)"
REAL_COUNT=0
[ -n "$REAL_DASH_IDS" ] && REAL_COUNT="$(printf '%s\n' "$REAL_DASH_IDS" | wc -l | tr -d ' ')"
assert_nonempty "F2 real dash ids: derived set is non-empty" "$REAL_DASH_IDS"
printf 'F2: real " - " ids count=%s\n' "$REAL_COUNT"
REAL_TRIMMED_SET="$(printf '%s\n' "$REAL_DASH_IDS" | while IFS= read -r r; do [ -n "$r" ] && printf 'FAILED %s\n' "$r"; done | extract_failed_nodeids | sort -u)"
REAL_UNTRIMMED_SET="$(printf '%s\n' "$REAL_DASH_IDS" | while IFS= read -r r; do [ -n "$r" ] && printf 'FAILED %s - AssertionError: msg\n' "$r"; done | extract_failed_nodeids | sort -u)"
REAL_NR_SET="$(printf '%s\n' "$REAL_DASH_IDS" | while IFS= read -r r; do [ -n "$r" ] && printf 'FAILED %s\n' "$r"; done | extract_failed_nodeids | grep -v -x -F "$PREEXISTING_REDS" | sort -u)"
assert_eq "F2 real dash ids: trimmed form extracts verbatim" "$REAL_SORTED" "$REAL_TRIMMED_SET"
assert_eq "F2 real dash ids: untrimmed form extracts verbatim" "$REAL_SORTED" "$REAL_UNTRIMMED_SET"
assert_eq "F2 real dash ids: survive PREEXISTING_REDS subtraction" "$REAL_SORTED" "$REAL_NR_SET"

SYNTH_LINES="FAILED tests/unit/test_executor_family_retention_elements.py::test_assertion_names_have_no_duplicates_or_losses - AssertionError: msg
FAILED tests/unit/test_executor_family_retention_elements.py::test_line_accounting_reconciles - AssertionError: msg
FAILED tests/unit/test_executor_family_retention_elements.py::test_line_accounting_reconciles_v2 - AssertionError: msg"
SYNTH_EXT="$(printf '%s\n' "$SYNTH_LINES" | extract_failed_nodeids | sort -u)"
SYNTH_NR="$(printf '%s\n' "$SYNTH_LINES" | extract_failed_nodeids | grep -v -x -F "$PREEXISTING_REDS" | sort -u)"
assert_eq "F2: synth extractor strips suffix (all three ids)" "tests/unit/test_executor_family_retention_elements.py::test_assertion_names_have_no_duplicates_or_losses
tests/unit/test_executor_family_retention_elements.py::test_line_accounting_reconciles
tests/unit/test_executor_family_retention_elements.py::test_line_accounting_reconciles_v2" "$SYNTH_EXT"
assert_eq "F2: synth near-miss survives subtraction" "tests/unit/test_executor_family_retention_elements.py::test_line_accounting_reconciles_v2" "$SYNTH_NR"

IDP_ID="tests/unit/test_executor_family_retention_elements.py::test_element_present_exactly_once[census: literal membership - the FAMILY list check is grep -Fqx (MUT-E class, both sides)]"
IDP_TRIMMED="FAILED ${IDP_ID}"
IDP_UNTRIMMED="FAILED ${IDP_ID} - AssertionError: msg"
IDP_EXT_TRIMMED="$(printf '%s\n' "$IDP_TRIMMED" | extract_failed_nodeids)"
IDP_EXT_UNTRIMMED="$(printf '%s\n' "$IDP_UNTRIMMED" | extract_failed_nodeids)"
assert_eq "F2: id-preserving trimmed form" "$IDP_ID" "$IDP_EXT_TRIMMED"
assert_eq "F2: id-preserving untrimmed form" "$IDP_ID" "$IDP_EXT_UNTRIMMED"
IDP_NR="$(printf '%s\n' "$IDP_UNTRIMMED" | extract_failed_nodeids | grep -v -x -F "$PREEXISTING_REDS" | sort -u)"
assert_eq "F2: id-preserving survives subtraction" "$IDP_ID" "$IDP_NR"

# ── summary ───────────────────────────────────────────────────────────────
section "summary"
printf '\nPASS=%s FAIL=%s\n' "$PASS" "$FAIL"
if [ "$FAIL" -ne 0 ]; then
    printf 'failed:%s\n' "$FAILED_TESTS" >&2
    exit 1
fi
exit 0
