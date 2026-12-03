#!/usr/bin/env bash
# Phase 2 — THE REPORT CONTRACT GATE PACK (T2.9).
#
# ONE registered run that makes EVERY Phase 2 gate (G2.1–G2.14)
# falsifiable: the hard pytest legs, a real mutation leg per gate family
# EXCEPT G2.12 (the static pins) — 14 legs in all, G2.14 carrying two —
# each PROVING that the mutated copy (or, for G2.13, the plan COPY) was
# the one read, the static pins, the marker censuses, the secret-free
# checks (Leg 20 mid-pack + Leg 24 full-scope), the change-set containment
# check, and the LABELLED deviations printed as NOTE lines (never a
# silent pass).
#
# N2: this pack deliberately omits `set -e` — the mutation legs capture
# EXPECTED non-zero RCs (a mutation leg that stays GREEN is a FAILURE of
# that leg, not a reason to abort the script). `set -u` stays.
set -u

PACK_NAME="learning_engine_report_contract_unit_test"
PACK_START=$SECONDS
echo "=== Test Pack: ${PACK_NAME} ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (cannot cd)"; exit 1; }

# B9 (headline): portable selection — env override > tree-local .venv.
# House shape: NO python3 fallback — a bare invocation FATAL-aborts with
# ONE remedy line BEFORE any leg runs (a silent python3 fallback produces
# obscure import failures instead of an actionable message).
if [ -n "${ENSEMBLE_PYTEST_BIN:-}" ] && [ -x "${ENSEMBLE_PYTEST_BIN}" ]; then
    PYTHON_BIN="$ENSEMBLE_PYTEST_BIN"
elif [ -x "$PROJECT_DIR/.venv/bin/python" ]; then
    PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"
else
    echo "FATAL: no pytest interpreter — set ENSEMBLE_PYTEST_BIN=<canonical-venv>/bin/python or install $PROJECT_DIR/.venv" >&2
    exit 2
fi

# T-B1: fail LOUDLY with the REMEDY before any leg runs
if ! "$PYTHON_BIN" -c "import pytest, sqlalchemy" >/dev/null 2>&1; then
    echo "FATAL: $PYTHON_BIN lacks pytest/sqlalchemy — set ENSEMBLE_PYTEST_BIN=<canonical-venv>/bin/python (or install a tree-local .venv)" >&2
    exit 2
fi

# Every temporary artefact lives under ONE mktemp root, removed by the
# EXIT trap — a run leaves no residue behind.
TMPM="$(mktemp -d)"
cleanup() { rm -rf "$TMPM"; }
trap cleanup EXIT

# The pack's OWN output is captured so the G2.7 leg can grep it for the
# fixture's distinctive fake-key substring (which must be ABSENT).
#
# fd 9 preserves the ORIGINAL stdout: the final scan (Leg 24) may close the
# capture's write ends to force `tee` to drain, then restores fd 1/2 from
# fd 9 so the verdict still reaches the terminal.
PACK_LOG="$TMPM/pack_output.txt"
exec 9>&1
exec > >(tee "$PACK_LOG") 2>&1

FAIL=0
SKIP=0
pass() { echo "  PASS: $1"; }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }
# a SKIP is surfaced in the final verdict — never a silent PASS and never
# counted as a green containment check.
skip() { echo "  SKIP: $1"; SKIP=$((SKIP + 1)); }
note() { echo "  NOTE: $1"; }

# N2 crash guard: distinguish an EXPECTED assertion RED (the leg's own
# assertion failing on the mutated behaviour) from a HARNESS CRASH
# (ImportError / ModuleNotFoundError / SyntaxError / NameError — i.e. the
# mutated module did not even load). The guard FAILS the leg on a harness
# crash and accepts the expected assertion RED.
guard_crash() {
    local out="$1" leg="$2"
    if grep -qE "ModuleNotFoundError|ImportError|SyntaxError|NameError" "$out"; then
        fail "$leg harness crash (import/syntax/name) - not a valid RED"
        return 1
    fi
    return 0
}

# N2: per-variable POSTGRES_* scrub for every hermetic leg. NEVER
# `env -u POSTGRES_*` — bash does not glob env names, so that idiom
# silently unsets NOTHING.
PGSCRUB=(env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_URL -u DATABASE_URL -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD)

# The phase's static baseline (the commit Phase 2 started from).
LANE_BASE=a6d80a8d6

# The seven Phase 2 test files — ONE pytest invocation (Leg 1).
P2_TESTS=(
    "tests/unit/services/learning_engine/test_report_contract_schema.py"
    "tests/unit/services/learning_engine/test_report_contract_labels.py"
    "tests/unit/services/learning_engine/test_report_contract_signals.py"
    "tests/unit/services/learning_engine/test_report_contract_tables.py"
    "tests/unit/services/learning_engine/test_report_contract_plan_audit.py"
    "tests/unit/services/learning_engine/test_classifier.py"
    "tests/unit/services/learning_engine/test_classifier_table.py"
)

# ---------------------------------------------------------------------------
# The FARM: a REAL copy of daemon/services/learning_engine plus symlinks
# for everything else in `daemon/`. The mutated package therefore shadows
# the worktree's — and the leg PROVES it (see the proof plugin).
#
# The farm is built ONCE; each leg restores the PRISTINE package into it
# and then mutates that copy, so the per-leg cost is one small copy rather
# than a fresh symlink farm.
# ---------------------------------------------------------------------------
build_farm() {
    local farm="$1" e b
    rm -rf "$farm"
    mkdir -p "$farm/daemon/services" || return 1
    for e in "$PROJECT_DIR"/daemon/*; do
        b="$(basename "$e")"
        [ "$b" = "services" ] && continue
        [ "$b" = "__pycache__" ] && continue
        ln -s "$e" "$farm/daemon/$b" || return 1
    done
    for e in "$PROJECT_DIR"/daemon/services/*; do
        b="$(basename "$e")"
        [ "$b" = "learning_engine" ] && continue
        [ "$b" = "__pycache__" ] && continue
        [ "$b" = "__init__.py" ] && continue
        ln -s "$e" "$farm/daemon/services/$b" || return 1
    done
    # The farm's daemon/services/__init__.py is a STUB (see the note below).
    # It lives ONLY inside the pack's temporary farm: the worktree is never
    # touched, Leg 1 runs the REAL tree, and Leg 2 proves the equivalence.
    # `rm -f` FIRST: the stub is a regular file, never a symlink — writing
    # through a symlink would land in the WORKTREE (a farm bug that the
    # containment leg caught on its first run).
    rm -f "$farm/daemon/services/__init__.py"
    cat >"$farm/daemon/services/__init__.py" <<'PYEOF'
"""FARM STUB — the mutation legs' ``daemon.services`` package initializer.

The real ``daemon/services/__init__.py`` imports the worker pool, the
instance lifecycle, the messaging bridge and ~40 exported symbols — 3.4 s
of import time PER pytest invocation, which is the whole budget of a
thirteen-leg pack. The Phase 2 learning-engine modules are PURE DATA
modules that need NONE of it: they import only their own package.

Equivalence is not assumed — it is MEASURED: Leg 1 runs the real tree and
Leg 2 runs the SAME targeted nodes on this farm and requires them GREEN.
The worktree's own ``daemon/services/__init__.py`` is untouched.
"""

__all__ = []
PYEOF
    restore_package "$farm" || return 1
    return 0
}

# Restore the PRISTINE learning_engine package into the farm.
restore_package() {
    local farm="$1"
    rm -rf "$farm/daemon/services/learning_engine"
    cp -r "$PROJECT_DIR"/daemon/services/learning_engine "$farm/daemon/services/learning_engine" || return 1
    rm -rf "$farm/daemon/services/learning_engine/__pycache__"
    return 0
}

# The in-process proof plugin. It imports the module under mutation INSIDE
# the pytest process and records where it resolved — in a FILE (immune to
# pytest's stdout capture) and on stdout. Without this, a mutation leg can
# silently test the UNMUTATED module (pytest's collection root shadows
# PYTHONPATH) — the leg then proves nothing.
cat >"$TMPM/prove_plugin.py" <<'PYEOF'
"""In-process proof that the MUTATED copy was the one imported."""
import os

EXPECTED = os.environ.get("LE_MUT_EXPECTED_PREFIX", "")
MODE = os.environ.get("LE_MUT_MODE", "module")
PROOF_FILE = os.environ.get("LE_MUT_PROOF_FILE", "")
LINES = []


def _emit(line):
    LINES.append(line)
    print(line)
    if PROOF_FILE:
        try:
            with open(PROOF_FILE, "w", encoding="utf-8") as handle:
                handle.write("\n".join(LINES) + "\n")
        except OSError:
            pass


def _under(path, prefix):
    try:
        real = os.path.realpath(str(path))
        root = os.path.realpath(str(prefix))
        return real == root or real.startswith(root + os.sep)
    except Exception:
        return False


try:
    if MODE == "module":
        import importlib

        module = importlib.import_module(os.environ["LE_MUT_MODULE"])
        path = getattr(module, "__file__", "") or ""
        _emit("MUTATED_COPY_FILE: %s" % os.path.realpath(path))
        _emit("MUTATED_COPY_PROOF: %s" % ("OK" if _under(path, EXPECTED) else "FAIL"))
    elif MODE == "attr":
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "le_mut_proof_target", os.environ["LE_MUT_MODULE_PATH"]
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        value = getattr(module, os.environ["LE_MUT_ATTR"])
        # ATTR MODE (a PLAN-COPY mutation): the test MODULE is not mutated,
        # so naming it "MUTATED_COPY_FILE" would be a lie. The MUTATED
        # artifact is the plan file under the plan COPY; the test module
        # is named separately.
        _emit("MUTATED_PLAN_FILE: %s" % os.path.realpath(os.environ.get("LE_MUT_PLAN_FILE", "")))
        _emit("TEST_MODULE_FILE: %s" % os.path.realpath(os.environ["LE_MUT_MODULE_PATH"]))
        _emit("MUTATED_COPY_ATTR: %s" % value)
        _emit("MUTATED_COPY_PROOF: %s" % ("OK" if _under(value, EXPECTED) else "FAIL"))
except Exception as exc:  # noqa: BLE001 - the proof reports, it never hides
    _emit("MUTATED_COPY_PROOF: FAIL (import error: %s)" % type(exc).__name__)
PYEOF

# The mutators: ONE deterministic edit per leg, applied to the SHADOW's
# copy of the module. Each asserts its anchor is present (a missing anchor
# is a harness error, never a silent no-op).
apply_mutation() {
    "$PYTHON_BIN" - "$1"
}

mutate_g2_1() {
    apply_mutation "$1/value_shape.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "    return isinstance(obj, dict) and all(f in obj for f in VALUE_FIELDS)"
new = '    return isinstance(obj, dict) and all(f in obj for f in ("value", "method"))'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g2_2() {
    apply_mutation "$1/posture.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = '"503s. The 503 path itself is REACHABLE and is the designed fail-closed "'
new = '"503s maybe. The 503 path itself is REACHABLE and is the designed fail-closed "'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g2_3() {
    apply_mutation "$1/labels.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = '        d["defined"] = bool(real_definition and real_example)'
new = '        d["defined"] = True'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g2_4() {
    apply_mutation "$1/classifier.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "    value = evidence.get(RECEIPT_FIELD)\n    if value is None:\n        return False\n"
new = "    value = evidence.get(RECEIPT_FIELD)\n    if value is None:\n        return True\n"
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g2_5() {
    apply_mutation "$1/classifier.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = (
    "        missing = [f for f in _required_evidence(row) if f not in evidence_map]\n"
    "        if missing:\n"
    "            return ClassificationResult(\n"
    "                bucket=UNKNOWN,\n"
    "                carrier=carrier_id,\n"
    "                attempted_bucket=bucket_id,\n"
    "                missing_evidence=tuple(missing),\n"
    "            )\n"
)
new = (
    "        missing = [f for f in _required_evidence(row) if f not in evidence_map]\n"
    "        if missing:\n"
    "            continue\n"
)
if old not in text:
    raise SystemExit("anchor not found")
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g2_6() {
    apply_mutation "$1/budgets.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = 'BUDGET_CONCLUSION = "no budget cut is observable as a structured receipt field at any seam"'
new = 'BUDGET_CONCLUSION = "no budget cut is observable at some seam"'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g2_7() {
    apply_mutation "$1/value_shape.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = '    _walk_secrets(payload, "$")'
new = '    return  # MUTATED: the secret check is skipped'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g2_8() {
    apply_mutation "$1/metric_slots.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = 'TO_FILL_MARKER = "TO FILL FROM THE REVIEW\'S SPEC — reconcile on relay"'
new = 'TO_FILL_MARKER = "TBD"'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g2_9() {
    apply_mutation "$1/classifier_table.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = 'BUCKET_STATUS_MARKER = "TO FILL FROM THE REVIEW\'S TESTS — reconcile on relay"'
new = 'BUCKET_STATUS_MARKER = "TO FILL FROM THE REVIEW\'S SPEC — reconcile on relay"'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g2_10() {
    apply_mutation "$1/signals.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = '            label="DARK",'
new = '            label="LIVE",'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g2_11() {
    apply_mutation "$1/report_schema.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "    _attach_ambiguity_ref(artifact, HEADLINE_REF)"
new = "    pass  # MUTATED: the ambiguity reference is dropped"
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g2_14() {
    apply_mutation "$1/coverage_floor.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "                    injected_stage=unknown_by_coverage(coverage_value, floor, method),"
new = '                    injected_stage=incident.get("injected_stage"),'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g2_14_floor() {
    apply_mutation "$1/coverage_floor.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = '    return "UNKNOWN-BY-COVERAGE(value=%s, floor=%s, method=%s)" % (value, floor, method)'
new = '    return "UNKNOWN-BY-COVERAGE(value=%s, floor=%s, method=%s)" % (value, 0.5, method)'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

# The value-shape mutation: disable ONLY the VALUE-SHAPE half of the
# secret-free rule (the name scan keeps running) — the renamed-key
# credential must then go through.
mutate_g2_7_valueshape() {
    apply_mutation "$1/value_shape.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "    for rule, pattern in _SECRET_VALUE_PATTERNS:"
new = "    if False:  # MUTATED: the value-shape scan is disabled (the name scan stays)"
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

# The render-shape mutation: drop ONLY the proposed_actions str check —
# a bare string then explodes into characters silently.
mutate_g2_1_render_shape() {
    apply_mutation "$1/report_schema.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "    if isinstance(proposed_actions, (str, bytes)):"
new = "    if False:  # MUTATED: the proposed_actions str check is dropped"
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

# The alias-inheritance mutation: hard-code the alias flag True instead
# of inheriting the target's — the strengthened G2.3(b) node goes RED.
mutate_g2_3b_inherit() {
    apply_mutation "$1/labels.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = '            d["defined"] = target["defined"]'
new = '            d["defined"] = True  # MUTATED: the alias hard-codes True'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

# The G2.13 mutation works on a mktemp COPY of the plan set — the REAL
# plan files are never edited.
mutate_g2_13() {
    apply_mutation "$1/phase5-plan.md" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
start = text.index("## 3. Decisions")
end = text.index("### 3.1", start + 1)
lines = text[start:end].splitlines(keepends=True)
changed = 0
for index, line in enumerate(lines):
    if line.startswith("| D5.3 |") and "relocated to P2" in line:
        lines[index] = line.replace("relocated to P2", "RETAINED IN P5", 1)
        changed += 1
        break
if changed != 1:
    raise SystemExit("anchor not found: the D5.3 relocated row in P5 section 3")
open(path, "w", encoding="utf-8").write(text[:start] + "".join(lines) + text[end:])
PYEOF
}

# ---------------------------------------------------------------------------
# The mutation leg: build the shadow, mutate ONE file, run ONLY the
# targeted node(s), PROVE the mutated copy was imported, and require a
# genuine RED (pytest rc == 1 with an "N failed" summary).
# ---------------------------------------------------------------------------
run_mutation_leg() {
    local leg="$1" gate="$2" module="$3" node="$4" mutator="$5" desc="$6"
    local farm="$FARM"
    local out="$TMPM/$leg.out"
    local proof="$TMPM/$leg.proof"
    echo "--- mutation leg $leg ($gate): $desc ---"
    rm -f "$proof"
    if ! restore_package "$farm"; then
        fail "$leg: the pristine package could not be restored into the farm"
        return
    fi
    if ! "$mutator" "$farm/daemon/services/learning_engine"; then
        fail "$leg: the mutation edit did not apply (anchor missing)"
        return
    fi
    local rc=0
    (
        cd "$farm" || exit 97
        "${PGSCRUB[@]}" \
            PYTHONPATH="$TMPM:$farm:$PROJECT_DIR" \
            PYTHONDONTWRITEBYTECODE=1 \
            LE_MUT_MODE=module \
            LE_MUT_MODULE="$module" \
            LE_MUT_EXPECTED_PREFIX="$farm" \
            LE_MUT_PROOF_FILE="$proof" \
            timeout 120 "$PYTHON_BIN" -m pytest \
                "$PROJECT_DIR/$node" \
                --override-ini="addopts=" --tb=line -q \
                -p no:cacheprovider --import-mode=importlib \
                --confcutdir="$FARM_CONFCUT" \
                -p prove_plugin
    ) >"$out" 2>&1
    rc=$?
    if ! grep -q "MUTATED_COPY_PROOF: OK" "$proof" 2>/dev/null; then
        fail "$leg: the MUTATED copy was NOT the one imported (proof failed)"
        grep -E "MUTATED_COPY_(FILE|PROOF|ATTR)" "$out" 2>/dev/null | sed 's/^/    /'
        return
    fi
    grep -E "MUTATED_COPY_FILE:" "$proof" | sed 's/^/    /'
    if ! guard_crash "$out" "$leg"; then
        return
    fi
    if [ "$rc" -ne 1 ]; then
        fail "$leg: expected a genuine RED (pytest rc=1), got rc=$rc"
        tail -5 "$out" | sed 's/^/    /'
        return
    fi
    if ! grep -qE "[0-9]+ failed" "$out"; then
        fail "$leg: rc=1 but no 'N failed' summary — not a valid RED"
        tail -5 "$out" | sed 's/^/    /'
        return
    fi
    RED_COUNT="$(grep -oE "[0-9]+ failed" "$out" | head -1 | grep -oE "[0-9]+" | head -1)"
    pass "$leg ($gate): ${RED_COUNT} node(s) went RED on the MUTATED copy"
}

# ===========================================================================
# Leg 1 — the hard pytest legs (all seven Phase 2 test files, ONE run).
# ===========================================================================
echo "--- Leg 1: pytest (the seven Phase 2 test files) ---"
PYTEST_OUT="$TMPM/leg1.out"
"${PGSCRUB[@]}" PYTHONDONTWRITEBYTECODE=1 timeout 120 "$PYTHON_BIN" -m pytest \
    "${P2_TESTS[@]}" --override-ini="addopts=" --tb=short -q -p no:cacheprovider \
    >"$PYTEST_OUT" 2>&1
LEG1_RC=$?
tail -3 "$PYTEST_OUT" | sed 's/^/  /'
LEG1_NODES="$(grep -oE "[0-9]+ passed" "$PYTEST_OUT" | head -1 | grep -oE "[0-9]+" | head -1)"
if [ "$LEG1_RC" -eq 0 ] && [ -n "$LEG1_NODES" ]; then
    pass "Leg 1: pytest all green — ${LEG1_NODES} nodes"
else
    fail "Leg 1: pytest rc=$LEG1_RC (nodes=${LEG1_NODES:-none})"
    tail -20 "$PYTEST_OUT" | sed 's/^/    /'
fi

# The node count must REPRODUCE — a second run must report the same count.
"${PGSCRUB[@]}" PYTHONDONTWRITEBYTECODE=1 timeout 120 "$PYTHON_BIN" -m pytest \
    "${P2_TESTS[@]}" --override-ini="addopts=" --tb=short -q -p no:cacheprovider \
    >"$TMPM/leg1b.out" 2>&1
LEG1B_RC=$?
LEG1B_NODES="$(grep -oE "[0-9]+ passed" "$TMPM/leg1b.out" | head -1 | grep -oE "[0-9]+" | head -1)"
if [ "$LEG1B_RC" -eq 0 ] && [ -n "$LEG1B_NODES" ] && [ "$LEG1B_NODES" = "$LEG1_NODES" ]; then
    pass "Leg 1: the node count REPRODUCES — ${LEG1_NODES} nodes on both runs"
else
    fail "Leg 1: the node count did NOT reproduce (${LEG1_NODES:-none} vs ${LEG1B_NODES:-none})"
fi

# ===========================================================================
# Leg 2 — the SHADOW BASELINE. Every targeted node must be GREEN on a
# PRISTINE shadow: a mutation leg that "went red" because the shadow
# machinery broke would otherwise be a false positive.
# ===========================================================================
echo "--- Leg 2: farm baseline (the targeted nodes are green on a pristine farm) ---"
FARM="$TMPM/farm"
# The farm legs load NO conftest above the test directory: the
# learning-engine tests need no fixture from the chain, and the chain
# costs ~3.1 s of import time per invocation. Leg 1 (the
# authoritative run) keeps the FULL chain on the real tree.
FARM_CONFCUT="$PROJECT_DIR/tests/unit/services/learning_engine"
FARM_STATUS_BEFORE="$(git status --porcelain -- daemon/ | sort)"
if build_farm "$FARM"; then
    FARM_STATUS_AFTER="$(git status --porcelain -- daemon/ | sort)"
    if [ "$FARM_STATUS_BEFORE" = "$FARM_STATUS_AFTER" ]; then
        pass "Leg 2: the farm build did NOT touch the worktree's daemon/ tree"
    else
        fail "Leg 2: the farm build CHANGED the worktree's daemon/ tree"
        printf '%s\n' "$FARM_STATUS_AFTER" | sed 's/^/    /'
    fi
    BASE_NODES=(
        "tests/unit/services/learning_engine/test_report_contract_schema.py::test_g2_1_the_value_rule_refuses_a_half_value_block"
        "tests/unit/services/learning_engine/test_report_contract_schema.py::test_g2_2_the_door_state_is_d5_12_verbatim_in_all_three_postures"
        "tests/unit/services/learning_engine/test_report_contract_labels.py::test_g2_3_c_the_emitters_set_is_exactly_the_defined_set"
        "tests/unit/services/learning_engine/test_classifier.py::test_missing_receipt_for_skills_is_unknown_never_d"
        "tests/unit/services/learning_engine/test_classifier.py::test_removing_one_required_evidence_field_refuses_and_names_it"
        "tests/unit/services/learning_engine/test_report_contract_tables.py::test_g2_6_the_conclusion_is_present_adjacent_to_the_table"
        "tests/unit/services/learning_engine/test_report_contract_schema.py::test_g2_7_the_writer_assertion_fires_on_a_leaking_payload"
        "tests/unit/services/learning_engine/test_report_contract_schema.py::test_g2_7_a_credential_under_a_renamed_key_is_refused_by_shape"
        "tests/unit/services/learning_engine/test_report_contract_schema.py::test_g2_1_a_string_proposed_actions_is_refused"
        "tests/unit/services/learning_engine/test_report_contract_labels.py::test_g2_3_b_an_alias_row_inherits_its_targets_flag"
        "tests/unit/services/learning_engine/test_report_contract_tables.py::test_g2_8_every_slot_row_carries_the_literal_marker"
        "tests/unit/services/learning_engine/test_classifier_table.py::test_every_row_carries_the_literal_status_marker"
        "tests/unit/services/learning_engine/test_report_contract_signals.py::test_g2_10_with_enforcement_off_the_gate_leg_reads_dark_with_a_reason"
        "tests/unit/services/learning_engine/test_report_contract_schema.py::test_g2_11_the_artifacts_own_numbers_carry_a_reference_to_it"
        "tests/unit/services/learning_engine/test_report_contract_plan_audit.py::test_g2_13_p5s_decision_table_no_longer_carries_the_ten_as_its_own"
        "tests/unit/services/learning_engine/test_report_contract_tables.py::test_g2_14_below_the_floor_every_incident_degrades"
        "tests/unit/services/learning_engine/test_report_contract_tables.py::test_g2_14_the_degraded_verdict_carries_the_value_the_floor_and_the_method"
    )
    BASE_ARGS=()
    for n in "${BASE_NODES[@]}"; do
        BASE_ARGS+=("$PROJECT_DIR/$n")
    done
    (
        cd "$FARM" || exit 97
        "${PGSCRUB[@]}" PYTHONPATH="$TMPM:$FARM:$PROJECT_DIR" PYTHONDONTWRITEBYTECODE=1 \
            timeout 120 "$PYTHON_BIN" -m pytest "${BASE_ARGS[@]}" \
            --override-ini="addopts=" --tb=line -q -p no:cacheprovider --import-mode=importlib \
            --confcutdir="$FARM_CONFCUT"
    ) >"$TMPM/baseline.out" 2>&1
    BASE_RC=$?
    if [ "$BASE_RC" -eq 0 ]; then
        pass "Leg 2: the ${#BASE_NODES[@]} targeted nodes are GREEN on the pristine farm"
    else
        fail "Leg 2: the pristine farm baseline is RED (rc=$BASE_RC) — the farm machinery is not sound"
        tail -20 "$TMPM/baseline.out" | sed 's/^/    /'
    fi
else
    fail "Leg 2: the farm could not be built"
fi

# ===========================================================================
# Leg 3 — G2.12 (static): no migration, no repository model, and the
# migrations directory count is unchanged.
# ===========================================================================
echo "--- Leg 3: G2.12 static pins (no migration, no model, unchanged count) ---"
if ! git merge-base --is-ancestor "$LANE_BASE" HEAD 2>/dev/null; then
    note "G2.12: lane base $LANE_BASE is not an ancestor of HEAD — the diff-based pins are NOT APPLICABLE"
    skip "G2.12: the diff-based static pins did NOT run (base $LANE_BASE is not an ancestor of HEAD)"
else
    MIG_CHANGED="$(git diff --name-only "$LANE_BASE" -- daemon/migrations/ | grep -c .)"
    MODEL_CHANGED="$(git diff --name-only "$LANE_BASE" -- 'daemon/repositories/*/models.py' | grep -c .)"
    REPO_CHANGED="$(git diff --name-only "$LANE_BASE" -- daemon/repositories/ | grep -c .)"
    echo "  G2.12: migration delta=$MIG_CHANGED repository-model delta=$MODEL_CHANGED repository delta=$REPO_CHANGED"
    if [ "$MIG_CHANGED" -eq 0 ]; then
        pass "G2.12: no daemon/migrations/ path changed since $LANE_BASE"
    else
        fail "G2.12: a migration file changed since $LANE_BASE"
        git diff --name-only "$LANE_BASE" -- daemon/migrations/ | sed 's/^/    /'
    fi
    if [ "$MODEL_CHANGED" -eq 0 ] && [ "$REPO_CHANGED" -eq 0 ]; then
        pass "G2.12: no daemon/repositories/ path changed since $LANE_BASE"
    else
        fail "G2.12: a repository path changed since $LANE_BASE"
        git diff --name-only "$LANE_BASE" -- daemon/repositories/ | sed 's/^/    /'
    fi
    BASE_SQL="$(git ls-tree -r --name-only "$LANE_BASE" -- daemon/migrations/versions/ | grep -c '\.sql$')"
    CUR_SQL="$(ls "$PROJECT_DIR"/daemon/migrations/versions/*.sql 2>/dev/null | wc -l | tr -d ' ')"
    echo "  G2.12: migration .sql files — base=$BASE_SQL current=$CUR_SQL"
    if [ "$BASE_SQL" = "$CUR_SQL" ]; then
        pass "G2.12: the migrations directory count is unchanged ($CUR_SQL .sql files)"
    else
        fail "G2.12: the migrations directory count CHANGED (base=$BASE_SQL current=$CUR_SQL)"
    fi
fi

# ===========================================================================
# Leg 4 — the marker censuses (G2.8 = 7 marked slot rows, G2.9 = 5 marked
# bucket rows), byte-exact: em-dash U+2014 and a straight apostrophe.
# ===========================================================================
echo "--- Leg 4: marker censuses (G2.8 / G2.9) ---"
CENSUS_OUT="$TMPM/census.out"
"${PGSCRUB[@]}" PYTHONPATH="$PROJECT_DIR" PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" - <<'PYEOF' >"$CENSUS_OUT" 2>&1
from daemon.services.learning_engine import classifier_table, metric_slots

SPEC = "TO FILL FROM THE REVIEW'S SPEC — reconcile on relay"
TESTS = "TO FILL FROM THE REVIEW'S TESTS — reconcile on relay"

print("G2_8_MARKED_SLOT_ROWS: %d" % metric_slots.marked_slot_rows())
print("G2_8_SLOT_ROWS_TOTAL: %d" % len(metric_slots.METRIC_SLOTS))
print("G2_8_MARKER_BYTE_EXACT: %s" % (metric_slots.TO_FILL_MARKER == SPEC))
marked_buckets = sum(
    1 for row in classifier_table.CLASSIFIER_TABLE.values()
    if row.get("status") == classifier_table.BUCKET_STATUS_MARKER
)
print("G2_9_MARKED_BUCKET_ROWS: %d" % marked_buckets)
print("G2_9_BUCKET_ROWS_TOTAL: %d" % len(classifier_table.CLASSIFIER_TABLE))
print("G2_9_MARKER_BYTE_EXACT: %s" % (classifier_table.BUCKET_STATUS_MARKER == TESTS))
print("G2_9_MARKERS_DISTINCT: %s" % (metric_slots.TO_FILL_MARKER != classifier_table.BUCKET_STATUS_MARKER))
PYEOF
sed 's/^/  /' "$CENSUS_OUT"
if grep -q "^G2_8_MARKED_SLOT_ROWS: 7$" "$CENSUS_OUT" && grep -q "^G2_8_MARKER_BYTE_EXACT: True$" "$CENSUS_OUT"; then
    pass "G2.8: exactly 7 marked slot rows carry the byte-exact SPEC marker"
else
    fail "G2.8: the slot marker census is wrong (see above)"
fi
if grep -q "^G2_9_MARKED_BUCKET_ROWS: 5$" "$CENSUS_OUT" && grep -q "^G2_9_MARKER_BYTE_EXACT: True$" "$CENSUS_OUT"; then
    pass "G2.9: exactly 5 marked bucket rows carry the byte-exact TESTS marker"
else
    fail "G2.9: the bucket marker census is wrong (see above)"
fi
if grep -q "^G2_9_MARKERS_DISTINCT: True$" "$CENSUS_OUT"; then
    pass "G2.8/G2.9: the two markers are NOT consolidated"
else
    fail "G2.8/G2.9: the two markers are the same string"
fi

# ===========================================================================
# Leg 5 — the LABELLED DEVIATIONS and the plan-text inconsistencies. They
# are ASSERTED (as implemented) and PRINTED — never a silent pass.
# ===========================================================================
echo "--- Leg 5: the labelled deviations and the plan-text inconsistencies ---"
DEV_OUT="$TMPM/deviations.out"
"${PGSCRUB[@]}" PYTHONPATH="$PROJECT_DIR" PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" - <<'PYEOF' >"$DEV_OUT" 2>&1
from daemon.services.learning_engine import budgets, report_schema, signals

print("DEV_G2_4_RIDING_BLOCKS: %d" % len(report_schema.RIDING_BLOCKS))
leg = signals.render_staleness(
    semantic_enforcement=False,
    last_verified_coverage="3/4 carriers",
    verify_count=0,
    method="m",
    timestamp="t",
)["legs"][0]
print("DEV_G2_4_STALENESS_LEG_FIELDS: %d" % len(leg))
print("DEV_G2_4_STALENESS_HAS_REASON: %s" % ("reason" in leg))
blueprint = next(
    row for row in budgets.BUDGETS if row["budget"].startswith("SCOPE_TAU")
)
print("DEV_G2_4_BLUEPRINT_CLASS: %s" % blueprint["observability_class"])
print("DEV_G2_4_BLUEPRINT_DROPS: %s" % blueprint["drops_before_admission"])
print("DEV_G2_4_OBSERVABILITY_CLASSES: %d" % len(budgets.OBSERVABILITY_CLASSES))
PYEOF
sed 's/^/  /' "$DEV_OUT"
if grep -q "^DEV_G2_4_RIDING_BLOCKS: 5$" "$DEV_OUT"; then
    note 'G2.4/plan-text (a) — D2.1 said "Four further blocks RIDE" while enumerating FIVE; RULED 2026-12-03 — matches the implementation (five ride; the enumeration wins)'
else
    fail "the as-implemented riding-block count is not 5 (deviation (a) cannot be asserted)"
fi
if grep -q "^DEV_G2_4_STALENESS_HAS_REASON: True$" "$DEV_OUT" && grep -q "^DEV_G2_4_STALENESS_LEG_FIELDS: 7$" "$DEV_OUT"; then
    note 'plan-text (b) — D2.4 fixed a SIX-field STALENESS leg; the implementation carries a SEVENTH key ("reason"); RULED 2026-12-03 — matches the implementation (seven fields incl. reason)'
else
    fail "the as-implemented STALENESS leg shape is not six fields plus reason (deviation (b) cannot be asserted)"
fi
if grep -q "^DEV_G2_4_BLUEPRINT_CLASS: needs a code change$" "$DEV_OUT" && grep -q "^DEV_G2_4_BLUEPRINT_DROPS: True$" "$DEV_OUT"; then
    note 'plan-text (c) — D2.12'"'"'s blueprint row carries the class "needs a code change" AND drops_before_admission=True; RULED 2026-12-03 — matches the implementation (six budgets, seven assignments, two blueprint classes)'
else
    fail "the as-implemented blueprint row shape is not (needs a code change + drop) (deviation (c) cannot be asserted)"
fi
note 'G2.4 "for every carrier" (D-BY-PROOF vs the no-receipt rule): RULED 2026-12-03 (D2.11 amended) — the no-receipt rule governs EVIDENTIARY classifications; D-BY-PROOF is a structural proof that consumes no receipt — matches the implementation'

# ===========================================================================
# Leg 6 — the VACUOUS-ON-SHIPPED-DATA clauses. The synthetic-row
# validators must REALLY fire; the NOTE is printed, never silent.
# ===========================================================================
echo "--- Leg 6: the vacuous-on-shipped-data clauses (synthetic rows) ---"
VAC_OUT="$TMPM/vacuous.out"
"${PGSCRUB[@]}" PYTHONPATH="$PROJECT_DIR" PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" - <<'PYEOF' >"$VAC_OUT" 2>&1
from daemon.services.learning_engine import metric_slots

print("VAC_CUT_LIST_SHIPPED_ROWS: %d" % len(metric_slots.CUT_LIST))
print("VAC_SLOTS_SHIPPED_POPULATED: %d" % sum(
    1 for row in metric_slots.METRIC_SLOTS if metric_slots.slot_is_populated(row)
))
cut_fired = False
try:
    metric_slots.validate_cut_list([{"proposal": "x", "why_cut": "y", "evidence": ""}])
except metric_slots.MetricSlotError:
    cut_fired = True
print("VAC_CUT_VALIDATOR_FIRES: %s" % cut_fired)
populated = dict(metric_slots.METRIC_SLOTS[0])
populated["name"] = "a real metric name"
prov_fired = False
try:
    metric_slots.validate_metric_slots([populated] + list(metric_slots.METRIC_SLOTS[1:]))
except metric_slots.MetricSlotError:
    prov_fired = True
print("VAC_PROVISIONAL_FROM_VALIDATOR_FIRES: %s" % prov_fired)
PYEOF
sed 's/^/  /' "$VAC_OUT"
if grep -q "^VAC_CUT_LIST_SHIPPED_ROWS: 0$" "$VAC_OUT" && grep -q "^VAC_SLOTS_SHIPPED_POPULATED: 0$" "$VAC_OUT"; then
    note "vacuous on shipped data — exercised on synthetic rows (G2.8: 'every cut row carries its evidence' and 'every populated row carries provisional_from' are vacuous on the shipped table)"
else
    fail "the shipped cut list / slot population is not empty — the vacuity NOTE would be wrong"
fi
if grep -q "^VAC_CUT_VALIDATOR_FIRES: True$" "$VAC_OUT" && grep -q "^VAC_PROVISIONAL_FROM_VALIDATOR_FIRES: True$" "$VAC_OUT"; then
    pass "G2.8: both synthetic-row validators FIRE (the mitigation is real, not decorative)"
else
    fail "G2.8: a synthetic-row validator did NOT fire — the vacuity mitigation is not real"
fi

# ===========================================================================
# Legs 7–19 — the mutation legs, ONE per gate family.
# ===========================================================================
run_mutation_leg "mutation_g2_1" "G2.1" \
    "daemon.services.learning_engine.value_shape" \
    "tests/unit/services/learning_engine/test_report_contract_schema.py::test_g2_1_the_value_rule_refuses_a_half_value_block" \
    mutate_g2_1 \
    "value_shape.is_value_block accepts a HALF value block (value+method only)"

run_mutation_leg "mutation_g2_1_render_shape" "G2.1" \
    "daemon.services.learning_engine.report_schema" \
    "tests/unit/services/learning_engine/test_report_contract_schema.py::test_g2_1_a_string_proposed_actions_is_refused" \
    mutate_g2_1_render_shape \
    "render() accepts a string proposed_actions (it would explode into characters)"

run_mutation_leg "mutation_g2_2" "G2.2" \
    "daemon.services.learning_engine.posture" \
    "tests/unit/services/learning_engine/test_report_contract_schema.py::test_g2_2_the_door_state_is_d5_12_verbatim_in_all_three_postures" \
    mutate_g2_2 \
    "posture.DOOR_STATE_TEXT is paraphrased (D5.12 verbatim lost)"

run_mutation_leg "mutation_g2_3" "G2.3" \
    "daemon.services.learning_engine.labels" \
    "tests/unit/services/learning_engine/test_report_contract_labels.py::test_g2_3_c_the_emitters_set_is_exactly_the_defined_set" \
    mutate_g2_3 \
    "labels.derive_rows makes the FD half EMITTABLE (the defined flag is dropped)"

run_mutation_leg "mutation_g2_3b_inherit" "G2.3(b)" \
    "daemon.services.learning_engine.labels" \
    "tests/unit/services/learning_engine/test_report_contract_labels.py::test_g2_3_b_an_alias_row_inherits_its_targets_flag" \
    mutate_g2_3b_inherit \
    "labels.derive_rows hard-codes the alias flag True instead of inheriting the target's"

run_mutation_leg "mutation_g2_4" "G2.4" \
    "daemon.services.learning_engine.classifier" \
    "tests/unit/services/learning_engine/test_classifier.py::test_missing_receipt_for_skills_is_unknown_never_d" \
    mutate_g2_4 \
    "classifier.receipt_present reads an ABSENT receipt as present"

run_mutation_leg "mutation_g2_5" "G2.5" \
    "daemon.services.learning_engine.classifier" \
    "tests/unit/services/learning_engine/test_classifier.py::test_removing_one_required_evidence_field_refuses_and_names_it" \
    mutate_g2_5 \
    "classifier falls THROUGH to a neighbouring bucket instead of refusing"

run_mutation_leg "mutation_g2_6" "G2.6" \
    "daemon.services.learning_engine.budgets" \
    "tests/unit/services/learning_engine/test_report_contract_tables.py::test_g2_6_the_conclusion_is_present_adjacent_to_the_table" \
    mutate_g2_6 \
    "budgets.BUDGET_CONCLUSION is reworded"

run_mutation_leg "mutation_g2_7" "G2.7" \
    "daemon.services.learning_engine.value_shape" \
    "tests/unit/services/learning_engine/test_report_contract_schema.py::test_g2_7_the_writer_assertion_fires_on_a_leaking_payload" \
    mutate_g2_7 \
    "value_shape.assert_secret_free returns WITHOUT checking"

run_mutation_leg "mutation_g2_7_valueshape" "G2.7" \
    "daemon.services.learning_engine.value_shape" \
    "tests/unit/services/learning_engine/test_report_contract_schema.py::test_g2_7_a_credential_under_a_renamed_key_is_refused_by_shape" \
    mutate_g2_7_valueshape \
    "value_shape's VALUE-SHAPE scan is disabled (the name scan stays) — the renamed-key credential goes through"

run_mutation_leg "mutation_g2_8" "G2.8" \
    "daemon.services.learning_engine.metric_slots" \
    "tests/unit/services/learning_engine/test_report_contract_tables.py::test_g2_8_every_slot_row_carries_the_literal_marker" \
    mutate_g2_8 \
    "metric_slots.TO_FILL_MARKER is paraphrased to \"TBD\""

run_mutation_leg "mutation_g2_9" "G2.9" \
    "daemon.services.learning_engine.classifier_table" \
    "tests/unit/services/learning_engine/test_classifier_table.py::test_every_row_carries_the_literal_status_marker" \
    mutate_g2_9 \
    "classifier_table.BUCKET_STATUS_MARKER is retyped to the SPEC marker"

run_mutation_leg "mutation_g2_10" "G2.10" \
    "daemon.services.learning_engine.signals" \
    "tests/unit/services/learning_engine/test_report_contract_signals.py::test_g2_10_with_enforcement_off_the_gate_leg_reads_dark_with_a_reason" \
    mutate_g2_10 \
    "signals' DARK gate leg reads LIVE"

run_mutation_leg "mutation_g2_11" "G2.11" \
    "daemon.services.learning_engine.report_schema" \
    "tests/unit/services/learning_engine/test_report_contract_schema.py::test_g2_11_the_artifacts_own_numbers_carry_a_reference_to_it" \
    mutate_g2_11 \
    "report_schema drops _attach_ambiguity_ref"

run_mutation_leg "mutation_g2_14" "G2.14" \
    "daemon.services.learning_engine.coverage_floor" \
    "tests/unit/services/learning_engine/test_report_contract_tables.py::test_g2_14_below_the_floor_every_incident_degrades" \
    mutate_g2_14 \
    "coverage_floor keeps the NEGATIVE below the floor instead of degrading"

run_mutation_leg "mutation_g2_14_floor" "G2.14" \
    "daemon.services.learning_engine.coverage_floor" \
    "tests/unit/services/learning_engine/test_report_contract_tables.py::test_g2_14_the_degraded_verdict_carries_the_value_the_floor_and_the_method" \
    mutate_g2_14_floor \
    "coverage_floor renders a WRONG floor beside the degraded value"

# --- the G2.13 mutation leg: a mktemp COPY of the plan set ---------------
echo "--- mutation leg mutation_g2_13 (G2.13): a relocated row's body is restored in P5's section 3 (on a COPY) ---"
note "LABELLED LIMIT — the plan id census cannot certify G2.13 alone: scripts/audit/plan_set_id_census.py hard-exempts exactly the ten relocated ids from its cross-phase duplicate sweep (POINTER_IDS at plan_set_id_census.py:45-46, applied at :260 and :338) — without that exemption the ten resolve as 0 -> 10 cross-phase duplicates and the instrument refuses; the census therefore certifies the NON-pointer ids' uniqueness plus the pointer table-count ceilings, and G2.13's 10+16=26 partition proof stays with the unit test's own parse (test_g2_13_p5s_decision_table_no_longer_carries_the_ten_as_its_own)"
PLAN_COPY="$TMPM/plan-copy"
rm -rf "$PLAN_COPY"
mkdir -p "$PLAN_COPY"
cp -r "$PROJECT_DIR"/.agents/shared/planning/learning-engine/. "$PLAN_COPY"/ || {
    fail "mutation_g2_13: the plan copy could not be made"
}
if mutate_g2_13 "$PLAN_COPY"; then
    MUT_G2_13_OUT="$TMPM/mutation_g2_13.out"
    MUT_G2_13_PROOF="$TMPM/mutation_g2_13.proof"
    rm -f "$MUT_G2_13_PROOF"
    (
        cd "$TMPM" || exit 97
        "${PGSCRUB[@]}" \
            PYTHONPATH="$TMPM:$PROJECT_DIR" \
            PYTHONDONTWRITEBYTECODE=1 \
            LEARNING_ENGINE_PLAN_DIR="$PLAN_COPY" \
            LE_MUT_MODE=attr \
            LE_MUT_MODULE_PATH="$PROJECT_DIR/tests/unit/services/learning_engine/test_report_contract_plan_audit.py" \
            LE_MUT_ATTR=PLAN_DIR \
            LE_MUT_EXPECTED_PREFIX="$PLAN_COPY" \
            LE_MUT_PLAN_FILE="$PLAN_COPY/phase5-plan.md" \
            LE_MUT_PROOF_FILE="$MUT_G2_13_PROOF" \
            timeout 120 "$PYTHON_BIN" -m pytest \
                "$PROJECT_DIR/tests/unit/services/learning_engine/test_report_contract_plan_audit.py::test_g2_13_p5s_decision_table_no_longer_carries_the_ten_as_its_own" \
                --override-ini="addopts=" --tb=line -q \
                -p no:cacheprovider --import-mode=importlib \
                --confcutdir="$FARM_CONFCUT" \
                -p prove_plugin
    ) >"$MUT_G2_13_OUT" 2>&1
    MUT_G2_13_RC=$?
    if ! grep -q "MUTATED_COPY_PROOF: OK" "$MUT_G2_13_PROOF" 2>/dev/null; then
        fail "mutation_g2_13: the plan COPY was NOT the one read (proof failed)"
        grep -E "MUTATED_PLAN_FILE|TEST_MODULE_FILE|MUTATED_COPY_(PROOF|ATTR)" "$MUT_G2_13_PROOF" 2>/dev/null | sed 's/^/    /'
        grep -E "MUTATED_PLAN_FILE|TEST_MODULE_FILE|MUTATED_COPY_(PROOF|ATTR)" "$MUT_G2_13_OUT" 2>/dev/null | sed 's/^/    /'
    elif guard_crash "$MUT_G2_13_OUT" "mutation_g2_13"; then
        if [ "$MUT_G2_13_RC" -eq 1 ] && grep -qE "[0-9]+ failed" "$MUT_G2_13_OUT"; then
            grep -E "MUTATED_PLAN_FILE:|TEST_MODULE_FILE:|MUTATED_COPY_ATTR:" "$MUT_G2_13_PROOF" | sed 's/^/    /'
            RED_COUNT="$(grep -oE "[0-9]+ failed" "$MUT_G2_13_OUT" | head -1 | grep -oE "[0-9]+" | head -1)"
            pass "mutation_g2_13 (G2.13): ${RED_COUNT} node(s) went RED on the mutated plan COPY"
        else
            fail "mutation_g2_13: expected a genuine RED, got rc=$MUT_G2_13_RC"
            tail -5 "$MUT_G2_13_OUT" | sed 's/^/    /'
        fi
    fi
else
    fail "mutation_g2_13: the mutation edit did not apply (anchor missing)"
fi

# ===========================================================================
# Leg 20 — G2.7 (the secret-free check over the pack's OWN captured
# output) and the fixture's sha256[:12] — the substring itself is NEVER
# printed.
# ===========================================================================
echo "--- Leg 20: G2.7 secret-free (the pack's own captured output) ---"
KEYFILE="$TMPM/g2_7_key.txt"
SECRET_OUT="$TMPM/g2_7.out"
"${PGSCRUB[@]}" PYTHONPATH="$PROJECT_DIR" PYTHONDONTWRITEBYTECODE=1 LE_PACK_KEYFILE="$KEYFILE" "$PYTHON_BIN" - <<'PYEOF' >"$SECRET_OUT" 2>&1
import hashlib
import json
import os

from daemon.services.learning_engine import report_schema as rs
from daemon.services.learning_engine.value_shape import SecretInPayloadError

key = "sk-" + ("FAKE" * 6)
fixture = {
    "section": {
        "value": {"api_key": key},
        "method": "the fixture",
        "coverage": "the fixture",
        "timestamp": "the fixture",
    },
    "encryption": {"SYSTEM_ENCRYPTION_KEY": "not-a-sha-prefix"},
}
refused = False
try:
    rs.render(sections={"dark-switch-registry": fixture})
except SecretInPayloadError:
    refused = True
print("G2_7_RENDER_REFUSED: %s" % refused)
blob = json.dumps(rs.render(posture="dormant"), ensure_ascii=False)
print("G2_7_CLEAN_ARTIFACT_CARRIES_SECRET: %s" % (key in blob))
with open(os.environ["LE_PACK_KEYFILE"], "w", encoding="utf-8") as handle:
    handle.write(key + "\n")
print("G2_7_KEY_SHA256_12: %s" % hashlib.sha256(key.encode("utf-8")).hexdigest()[:12])
PYEOF
sed 's/^/  /' "$SECRET_OUT"
if grep -q "^G2_7_RENDER_REFUSED: True$" "$SECRET_OUT"; then
    pass "G2.7: the writer REFUSES a leaking payload"
else
    fail "G2.7: the writer did NOT refuse the leaking payload"
fi
if grep -q "^G2_7_CLEAN_ARTIFACT_CARRIES_SECRET: False$" "$SECRET_OUT"; then
    pass "G2.7: the rendered artifact carries no secret"
else
    fail "G2.7: the rendered artifact carries the secret"
fi
if grep -Fq -f "$KEYFILE" "$SECRET_OUT"; then
    fail "G2.7: the secret leaked into the captured render output"
else
    pass "G2.7: the captured render output carries no secret"
fi
# The pack's OWN output (everything printed so far) must carry no secret.
sleep 0.3
if grep -Fq -f "$KEYFILE" "$PACK_LOG"; then
    fail "G2.7: the secret leaked into the PACK'S OWN captured output"
    grep -Fn -f "$KEYFILE" "$PACK_LOG" | sed 's/^/    /'
else
    pass "G2.7: the pack's captured output UP TO LEG 20 carries no secret (sha256[:12] = $(grep -oE 'G2_7_KEY_SHA256_12: [0-9a-f]{12}' "$SECRET_OUT" | grep -oE '[0-9a-f]{12}' | head -1)) — the tail legs are covered by the final scan (Leg 24)"
fi

# ===========================================================================
# Leg 21 — the CONTAINMENT check: Phase 2's DECLARED change set.
# ===========================================================================
echo "--- Leg 21: containment (Phase 2's declared change set) ---"
P2_MODULES="report_schema.py value_shape.py labels.py label_emitter.py signals.py metric_slots.py budgets.py posture.py headline.py coverage_floor.py classifier_table.py classifier.py"
P1_MODULES="__init__.py __main__.py accuracy.py alias.py census.py cli.py freshness.py metrics.py read_methods.py schema.py"
P2_TEST_FILES="test_report_contract_schema.py test_report_contract_labels.py test_report_contract_signals.py test_report_contract_tables.py test_report_contract_plan_audit.py test_classifier.py test_classifier_table.py"
P1_TEST_FILES="test_registry_schema.py"

contains_token() {
    # $1 = space-separated list, $2 = token
    local token
    for token in $1; do
        [ "$token" = "$2" ] && return 0
    done
    return 1
}

containment_check() {
    local list="$1" foreign="" p base
    while IFS= read -r p; do
        [ -z "$p" ] && continue
        case "$p" in
            daemon/services/learning_engine/*)
                base="$(basename "$p")"
                if contains_token "$P2_MODULES" "$base"; then
                    :
                elif contains_token "$P1_MODULES" "$base"; then
                    foreign="$foreign $p"
                else
                    foreign="$foreign $p"
                fi
                ;;
            tests/unit/services/learning_engine/*)
                base="$(basename "$p")"
                if contains_token "$P2_TEST_FILES" "$base"; then
                    :
                elif contains_token "$P1_TEST_FILES" "$base"; then
                    foreign="$foreign $p"
                else
                    foreign="$foreign $p"
                fi
                ;;
            test/packs/learning_engine_report_contract_unit_test.sh) ;;
            .agents/tester/PACKS.md) ;;
            # The two plan instruments — the leader's rulings (landed
            # 19:41-19:42Z), DECLARED explicitly, named exactly (no glob,
            # no exclusion, no widening).
            .agents/shared/planning/learning-engine/decisions.md) ;;
            .agents/shared/planning/learning-engine/phase2-plan.md) ;;
            # The tester lane's OWN verdict artifact for this lane (landed
            # 20:09:16Z, after the fix pass's 23-path census) — named
            # exactly, so containment still has teeth on anything else.
            .agents/tester/RESULTS/2026-12-03-learning-engine-phase2-report-contract.md) ;;
            *) foreign="$foreign $p" ;;
        esac
    done <"$list"
    if [ -n "$foreign" ]; then
        echo "  containment: FOREIGN paths (outside the declared change set):"
        for p in $foreign; do echo "    $p"; done
        return 1
    fi
    return 0
}

if ! git merge-base --is-ancestor "$LANE_BASE" HEAD 2>/dev/null; then
    echo "  containment: NOT APPLICABLE — lane base $LANE_BASE is not an ancestor of HEAD"
    skip "containment NOT APPLICABLE (lane base $LANE_BASE is not an ancestor of HEAD) — the containment check did NOT run"
else
    CHANGED_FILE="$TMPM/changed.txt"
    {
        git status --porcelain | sed 's/^...//'
        git diff --name-only "$LANE_BASE"
    } | sort -u | grep -c . >/dev/null 2>&1
    {
        git status --porcelain | sed 's/^...//'
        git diff --name-only "$LANE_BASE"
    } | sort -u >"$CHANGED_FILE"
    NCHANGED="$(grep -c . "$CHANGED_FILE" || true)"
    echo "  containment: changed paths since $LANE_BASE (committed + working tree + untracked): $NCHANGED"
    note "containment: the declared set carries the two plan instruments (.agents/shared/planning/learning-engine/decisions.md + phase2-plan.md — the leader's rulings, named exactly) AND the tester lane's own verdict file (.agents/tester/RESULTS/2026-12-03-learning-engine-phase2-report-contract.md, landed 20:09:16Z after this fix pass's 23-path census) — each DECLARED by exact name, no glob, no exclusion"
    if [ "${NCHANGED:-0}" -lt 1 ]; then
        fail "containment: the measurement did not run (0 changed paths)"
    else
        pass "containment: the measurement ran ($NCHANGED changed paths)"
    fi
    if containment_check "$CHANGED_FILE"; then
        pass "containment: every changed path is inside the DECLARED change set"
    else
        fail "containment: a FOREIGN path was modified outside the declared change set"
    fi
    # --- the TEETH proof (Phase 1 style): the containment check must be
    # able to FAIL. A dry run against a scratch list that injects one
    # foreign path must NAME it and return non-zero. Nothing is written
    # and no real file is touched — the check is a pure function of the
    # list it is handed.
    echo "  containment: teeth (a foreign path injected into a scratch list must be NAMED and FAIL)"
    TEETH_FILE="$TMPM/teeth.txt"
    {
        echo "daemon/services/learning_engine/report_schema.py"
        echo "daemon/manager.py"
    } >"$TEETH_FILE"
    TEETH_OUT="$TMPM/teeth.out"
    if containment_check "$TEETH_FILE" >"$TEETH_OUT" 2>&1; then
        fail "containment teeth: the dry run with an injected foreign path PASSED — the check is vacuous"
    elif grep -q "daemon/manager.py" "$TEETH_OUT"; then
        pass "containment teeth: the injected foreign path (daemon/manager.py) was NAMED and the check FAILED"
        sed 's/^/    /' "$TEETH_OUT"
    else
        fail "containment teeth: the check failed but did NOT name the foreign path"
        sed 's/^/    /' "$TEETH_OUT"
    fi
fi

# ===========================================================================
# Leg 22 — the pack's OWN registration (T2.9: an unregistered pack is an
# unenforced gate).
# ===========================================================================
echo "--- Leg 22: PACKS.md registration ---"
if [ -f "$PROJECT_DIR/test/packs/learning_engine_report_contract_unit_test.sh" ] && \
   grep -q "learning_engine_report_contract_unit_test" "$PROJECT_DIR/.agents/tester/PACKS.md"; then
    pass "PACKS.md registers learning_engine_report_contract_unit_test"
else
    fail "PACKS.md does NOT register learning_engine_report_contract_unit_test (an unregistered pack is an unenforced gate)"
fi

# ===========================================================================
# Leg 23 — the bare invocation self-check: no interpreter ⇒ exit 2, ONE
# FATAL remedy line, ZERO legs run.
# ===========================================================================
if [ -z "${LE_PACK_NO_SELFCHECK:-}" ]; then
    echo "--- Leg 23: the bare invocation (exit 2, ONE FATAL line, ZERO legs) ---"
    if [ -x "$PROJECT_DIR/.venv/bin/python" ]; then
        note "a tree-local .venv exists — the bare invocation would NOT abort; the self-check is skipped (surfaced, never silent)"
        skip "bare-invocation self-check skipped (a tree-local .venv exists)"
    else
        SELF_OUT="$TMPM/selfcheck.out"
        env -u ENSEMBLE_PYTEST_BIN LE_PACK_NO_SELFCHECK=1 \
            bash "$SCRIPT_DIR/learning_engine_report_contract_unit_test.sh" >"$SELF_OUT" 2>&1
        SELF_RC=$?
        SELF_FATAL="$(grep -c '^FATAL:' "$SELF_OUT" || true)"
        SELF_LEGS="$(grep -cE '^(--- Leg|  PASS:|  FAIL:|  SKIP:)' "$SELF_OUT" || true)"
        echo "  self-check: rc=$SELF_RC fatal_lines=$SELF_FATAL leg_lines=$SELF_LEGS"
        sed 's/^/    /' "$SELF_OUT"
        if [ "$SELF_RC" -eq 2 ] && [ "${SELF_FATAL:-0}" -eq 1 ] && [ "${SELF_LEGS:-0}" -eq 0 ]; then
            pass "the bare invocation exits 2 with ONE FATAL remedy line and ZERO legs run"
        else
            fail "the bare invocation did NOT exit 2 with one FATAL line and zero legs (rc=$SELF_RC fatal=$SELF_FATAL legs=$SELF_LEGS)"
        fi
    fi
fi

# ===========================================================================
# Leg 25 — the pure-data modules are NOT scripts: `python -m …report_schema`
# exits 2 with ONE usage line on stderr and no traceback. (The in-process
# runpy proof for ALL TWELVE modules lives in the pytest suite —
# test_the_pure_data_modules_exit_2_under_main — Leg 1; here the REAL
# subprocess is asserted once, for report_schema.)
# ===========================================================================
echo "--- Leg 25: python -m daemon.services.learning_engine.report_schema (rc 2, ONE line, no traceback) ---"
MOD_STDOUT="$TMPM/modmain.out"
MOD_STDERR="$TMPM/modmain.err"
"${PGSCRUB[@]}" PYTHONPATH="$PROJECT_DIR" PYTHONDONTWRITEBYTECODE=1 \
    timeout 30 "$PYTHON_BIN" -m daemon.services.learning_engine.report_schema \
    >"$MOD_STDOUT" 2>"$MOD_STDERR"
MOD_RC=$?
MOD_LINES="$(grep -c . "$MOD_STDERR" || true)"
echo "  mod-main: rc=$MOD_RC stderr_lines=$MOD_LINES line: $(head -1 "$MOD_STDERR")"
if [ "$MOD_RC" -eq 2 ] && [ "${MOD_LINES:-0}" -eq 1 ] && [ ! -s "$MOD_STDOUT" ] \
   && ! grep -q "Traceback" "$MOD_STDERR"; then
    pass "python -m …report_schema exits 2 with ONE usage line and no traceback"
else
    fail "python -m …report_schema: rc=$MOD_RC stderr_lines=$MOD_LINES (expected rc 2, ONE line, no traceback)"
    sed 's/^/    /' "$MOD_STDERR" | head -5
fi

# ===========================================================================
# The wall clock, then Leg 24 — the G2.7 FINAL SCAN over the FULL captured
# output (EVERY leg, including the tail legs that run AFTER Leg 20).
#
# The capture is an ASYNCHRONOUS process substitution (`> >(tee …)`), so
# the log LAGS the output: Leg 20's grep could only ever see the output
# emitted BEFORE it ran, and its PASS text overclaimed. This scan covers
# the WHOLE run and is made RELIABLE by a sentinel — the sentinel is
# written into the capture pipe and is the LAST byte in it, so its
# appearance in the log proves the log holds every byte of the pack's
# output up to that point. If the sentinel has not surfaced, the capture's
# write ends are CLOSED (which forces `tee` to see EOF, drain and flush)
# and the poll is repeated; a capture that STILL does not surface the
# sentinel is reported as INCONCLUSIVE — never as a pass.
# ===========================================================================
echo "  wall-clock: $((SECONDS - PACK_START))s (measured by the pack)"
echo "--- Leg 24: G2.7 final scan (the FULL captured output) ---"
G2_7_SENTINEL="G2_7_FINAL_SCAN_SENTINEL_$$"
printf '%s\n' "$G2_7_SENTINEL"
G2_7_DRAINED=0
G2_7_WAITED=0
while [ "$G2_7_WAITED" -lt 40 ]; do
    if grep -Fq "$G2_7_SENTINEL" "$PACK_LOG" 2>/dev/null; then
        G2_7_DRAINED=1
        break
    fi
    G2_7_WAITED=$((G2_7_WAITED + 1))
    sleep 0.05
done
if [ "$G2_7_DRAINED" -eq 0 ]; then
    # force the drain: closing the capture's write ends gives `tee` an EOF
    exec 1>&- 2>&-
    G2_7_WAITED=0
    while [ "$G2_7_WAITED" -lt 40 ]; do
        if grep -Fq "$G2_7_SENTINEL" "$PACK_LOG" 2>/dev/null; then
            G2_7_DRAINED=1
            break
        fi
        G2_7_WAITED=$((G2_7_WAITED + 1))
        sleep 0.05
    done
    exec 1>&9 2>&9
fi
G2_7_SHA="$(grep -oE 'G2_7_KEY_SHA256_12: [0-9a-f]{12}' "$SECRET_OUT" 2>/dev/null | grep -oE '[0-9a-f]{12}' | head -1)"
if [ "$G2_7_DRAINED" -ne 1 ]; then
    fail "G2.7: the final scan could NOT confirm the capture drained (the sentinel never reached the log) — the scan is INCONCLUSIVE, not a pass"
elif [ ! -s "$KEYFILE" ]; then
    fail "G2.7: the final scan could not read the key material ($KEYFILE is missing or empty) — the scan is INCONCLUSIVE, not a pass"
elif grep -Fq -f "$KEYFILE" "$PACK_LOG"; then
    fail "G2.7: the secret leaked into the pack's FULL captured output"
    grep -Fn -f "$KEYFILE" "$PACK_LOG" | sed 's/^/    /'
else
    pass "G2.7: the pack's FULL captured output (every leg) carries no secret (sha256[:12] = ${G2_7_SHA})"
    # --- the FULL-SCOPE enumeration: EVERY captured file under the
    # pack's temp root is scanned — every leg's .out/.err/.proof, the
    # pack log, the census outputs, the secret fixture's own output —
    # so a file the log-tail check cannot see (leg1b.out, baseline.out,
    # …) is never skipped. The KEYFILE itself is excluded BY PATH: it IS
    # the needle, not part of the haystack.
    SCAN_LIST="$TMPM/scan_files.txt"
    find "$TMPM" -type f | sort | grep -vF "$KEYFILE" >"$SCAN_LIST" || true
    echo "  Leg 24: full-scope scan over $(grep -c . "$SCAN_LIST" || true) captured file(s) under the temp root:"
    sed 's/^/    /' "$SCAN_LIST"
    G2_7_SCAN_FAIL=0
    while IFS= read -r scanned; do
        [ -z "$scanned" ] && continue
        if [ ! -r "$scanned" ]; then
            echo "  Leg 24: UNSCANNABLE (not readable): $scanned"
            fail "G2.7: a captured file could NOT be scanned (named, never skipped silently): $scanned"
            G2_7_SCAN_FAIL=1
            continue
        fi
        if ! grep -Fq -f "$KEYFILE" "$scanned" 2>/dev/null; then
            :
        else
            fail "G2.7: the secret leaked into captured file: $scanned"
            grep -Fn -f "$KEYFILE" "$scanned" | sed 's/^/    /'
            G2_7_SCAN_FAIL=1
        fi
    done <"$SCAN_LIST"
    if [ "$G2_7_SCAN_FAIL" -eq 0 ]; then
        pass "G2.7: every captured file under the pack's temp root was scanned and carries no secret"
    fi
fi

# ===========================================================================
# The verdict.
# ===========================================================================
if [ "$FAIL" -eq 0 ]; then
    if [ "$SKIP" -gt 0 ]; then
        echo "RESULT: PASS (with $SKIP SKIPPED leg(s) — see the SKIP lines above; a skipped leg is NOT a green containment check)"
    else
        echo "RESULT: PASS"
    fi
    exit 0
else
    echo "RESULT: FAIL ($FAIL failures)"
    exit 1
fi
