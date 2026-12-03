#!/usr/bin/env bash
# N2: this pack deliberately omits `set -e` — negative fixtures capture
# expected non-zero RCs; adding `-e` would silently disarm every negative
# leg. `set -u` stays.
set -u

PACK_NAME="learning_engine_registry_unit_test"
echo "=== Test Pack: ${PACK_NAME} ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (cannot cd)"; exit 1; }

# B9 (headline): portable selection — env override > tree-local .venv.
# House shape: NO python3 fallback — a bare invocation FATAL-aborts with
# ONE remedy line before any leg runs (a silent python3 fallback produces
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

FAIL=0
SKIP=0
pass() { echo "  PASS: $1"; }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL+1)); }
# a SKIP is surfaced in the final verdict — never a silent PASS and never
# counted as a green containment check.
skip() { echo "  SKIP: $1"; SKIP=$((SKIP+1)); }

# N2 crash guard: distinguish an EXPECTED assertion RED (the leg's own
# assertion failing on the mutated behavior) from a HARNESS CRASH
# (ImportError / ModuleNotFoundError / SyntaxError / NameError — i.e. the
# mutated module did not even load). The guard FAILS the leg on a harness
# crash and accepts the expected assertion RED.
guard_crash() {
    local out="$1" leg="$2"
    if grep -qE "ModuleNotFoundError|ImportError|SyntaxError" "$out"; then
        fail "$leg harness crash (import/syntax) - not a valid RED"
        return 1
    fi
    return 0
}

# --- Leg 1: pytest (hard legs) ---
echo "--- Leg 1: pytest ---"
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_URL -u DATABASE_URL -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD PYTHONDONTWRITEBYTECODE=1 timeout 120 "$PYTHON_BIN" -m pytest tests/unit/services/learning_engine/ --override-ini="addopts=" --tb=short -q -p no:cacheprovider 2>&1 | tail -15
RC=${PIPESTATUS[0]}
if [ "$RC" -eq 0 ]; then pass "pytest all green"; else fail "pytest rc=$RC"; fi

# --- Leg 2: AC6 ---
echo "--- Leg 2: AC6 ---"
if grep -q "task_schedule_list" daemon/services/learning_engine/census.py; then
    fail "AC6: task_schedule_list found"
else
    pass "AC6: zero task_schedule_list hits"
fi

# --- Leg 3: AC12 ---
echo "--- Leg 3: AC12 ---"
if grep -En "set_override|set_metadata|\bUPDATE\b|\bINSERT\b|\bDELETE\b" daemon/services/learning_engine/*.py >/dev/null 2>&1; then
    fail "AC12: mutation verb found"
    grep -En "set_override|set_metadata|\bUPDATE\b|\bINSERT\b|\bDELETE\b" daemon/services/learning_engine/*.py
else
    pass "AC12: no mutation verbs"
fi

# --- Leg 4: AC13 ---
echo "--- Leg 4: AC13 ---"
if git merge-base --is-ancestor 4bf02c122a901333321b704fd7abe1b8ebcfac0b HEAD; then
    pass "AC13: ancestry holds"
else
    fail "AC13: ancestry broken"
fi

# --- Leg 5: artifacts present ---
echo "--- Leg 5: artifacts ---"
for f in registry.json census.json self_audit.json seed_diff.md; do
    if [ -f ".agents/shared/planning/learning-engine/artifacts/$f" ]; then
        pass "artifact $f present"
    else
        fail "artifact $f missing"
    fi
done

# --- Leg 6: freshness (regen into tmp + diff) ---
echo "--- Leg 6: freshness ---"
TMPF=$(mktemp -d)
env PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" -m daemon.services.learning_engine --output "$TMPF" >/dev/null 2>&1
rc=$?
if [ "$rc" -ne 0 ]; then fail "freshness regen failed rc=$rc"; else
    # HOME-INDEPENDENT comparison (freshness.py): strict when the install is
    # reachable on both sides, normalized (with an explicit line) otherwise.
    env PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" -m daemon.services.learning_engine \
        --compare ".agents/shared/planning/learning-engine/artifacts" "$TMPF" >"$TMPF/verdict.txt" 2>&1
    cmprc=$?
    sed 's/^/  /' "$TMPF/verdict.txt"
    if [ "$cmprc" -eq 0 ]; then pass "freshness comparison IDENTICAL"; else fail "freshness comparison DIFFERS (rc=$cmprc)"; fi
    # HOME-INDEPENDENCE: under a fake HOME the install is unreachable; the
    # comparison must normalize the install-derived fields and say so.
    TMPF2=$(mktemp -d)
    FAKEHOME=$(mktemp -d)
    env HOME="$FAKEHOME" ENSEMBLE_RELEASES_DIR="$FAKEHOME/agents-ensemble/releases" \
        PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" -m daemon.services.learning_engine \
        --output "$TMPF2" >/dev/null 2>&1
    env PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" -m daemon.services.learning_engine \
        --compare ".agents/shared/planning/learning-engine/artifacts" "$TMPF2" >"$TMPF2/verdict.txt" 2>&1
    cmprc2=$?
    sed 's/^/  fake-home: /' "$TMPF2/verdict.txt"
    if [ "$cmprc2" -eq 0 ]; then pass "freshness HOME-independent (fake HOME)"; else fail "freshness fake-HOME DIFFERS (rc=$cmprc2)"; fi
    rm -rf "$TMPF2" "$FAKEHOME"
fi
rm -rf "$TMPF"

# --- Leg 7: T1.14 PACKS.md registration ---
echo "--- Leg 7: PACKS registration ---"
if grep -q "learning_engine_registry_unit_test" .agents/tester/PACKS.md; then
    pass "PACKS.md registers learning_engine_registry_unit_test"
else
    fail "PACKS.md missing registration"
fi

# --- Leg 8: REAL mutation legs (temp copies, mutated, destroyed) ---
echo "--- Leg 8: mutation legs ---"
TMPM=$(mktemp -d)
# N2: per-variable POSTGRES_* scrub for every hermetic leg
PGSCRUB=(env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_URL -u DATABASE_URL -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD)

# (a) unknown -> off: mutate metrics.py
mkdir -p "$TMPM/a" && cp -r daemon/services/learning_engine "$TMPM/a/"
sed -i 's/in OFF_STATES)/in OFF_STATES or r.get("gate_effective_state") == "unknown")/' "$TMPM/a/learning_engine/metrics.py"
cat > "$TMPM/a/run.py" <<'PYEOF'
import sys
sys.path.insert(0, "PROJECTDIR")
sys.path.insert(0, "REPLACEME/a")
from learning_engine.metrics import compute_metrics
import learning_engine.metrics as _m
assert _m.__file__.startswith("REPLACEME/a"), _m.__file__
m = compute_metrics([{"gate_effective_state": "unknown", "has_gate": True}])
assert m["switches_off_count"] == 0, m
print("mutation-a-FAIL-no-red")
PYEOF
sed -i "s#REPLACEME#$TMPM#" "$TMPM/a/run.py"; sed -i "s#PROJECTDIR#$PROJECT_DIR#" "$TMPM/a/run.py"
"${PGSCRUB[@]}" PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" "$TMPM/a/run.py" >"$TMPM/a/out.txt" 2>&1
if guard_crash "$TMPM/a/out.txt" "mutation (a)"; then
  if grep -q "mutation-a-FAIL-no-red" "$TMPM/a/out.txt"; then fail "mutation (a) no RED"; else pass "mutation (a) unknown->off RED"; fi
fi

# (b) UNKNOWN cell -> 'stopped'
mkdir -p "$TMPM/b" && cp -r daemon/services/learning_engine "$TMPM/b/"
sed -i '/if (not legacy_on) and spec_registered:/{n;s/.*/        return "stopped"/}' "$TMPM/b/learning_engine/census.py"
cat > "$TMPM/b/run.py" <<'PYEOF'
import sys
sys.path.insert(0, "PROJECTDIR")
sys.path.insert(0, "REPLACEME/b")
from learning_engine.census import classify_census_state
import learning_engine.census as _c
assert _c.__file__.startswith("REPLACEME/b"), _c.__file__
assert classify_census_state(False, True, True) != "stopped", "no red"
print("mutation-b-FAIL-no-red")
PYEOF
sed -i "s#REPLACEME#$TMPM#" "$TMPM/b/run.py"; sed -i "s#PROJECTDIR#$PROJECT_DIR#" "$TMPM/b/run.py"
"${PGSCRUB[@]}" PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" "$TMPM/b/run.py" >"$TMPM/b/out.txt" 2>&1
if guard_crash "$TMPM/b/out.txt" "mutation (b)"; then
  if grep -q "mutation-b-FAIL-no-red" "$TMPM/b/out.txt"; then fail "mutation (b) no RED"; else pass "mutation (b) unknown-cell->stopped RED"; fi
fi

# (c) bare integer in census output
mkdir -p "$TMPM/c" && cp -r daemon/services/learning_engine "$TMPM/c/"
sed -i '/"dangling_aliases": dangling,/a\        "armed_one_shot_count": armed_count,' "$TMPM/c/learning_engine/census.py"
cat > "$TMPM/c/run.py" <<'PYEOF'
import sys
sys.path.insert(0, "PROJECTDIR")
sys.path.insert(0, "REPLACEME/c")
from learning_engine.census import run_census
import learning_engine.census as _c
assert _c.__file__.startswith("REPLACEME/c"), _c.__file__
r = run_census({"schedules": [{"id": "a"}]})
assert "armed_one_shot_count" not in r, "no red"
print("mutation-c-FAIL-no-red")
PYEOF
sed -i "s#REPLACEME#$TMPM#" "$TMPM/c/run.py"; sed -i "s#PROJECTDIR#$PROJECT_DIR#" "$TMPM/c/run.py"
"${PGSCRUB[@]}" PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" "$TMPM/c/run.py" >"$TMPM/c/out.txt" 2>&1
if guard_crash "$TMPM/c/out.txt" "mutation (c)"; then
  if grep -q "mutation-c-FAIL-no-red" "$TMPM/c/out.txt"; then fail "mutation (c) no RED"; else pass "mutation (c) bare-integer RED"; fi
fi

# (d) declared id == read id: disable the validator check
mkdir -p "$TMPM/d" && cp -r daemon/services/learning_engine "$TMPM/d/"
sed -i 's/^    if rm == drm:$/    if False:/' "$TMPM/d/learning_engine/schema.py"
cat > "$TMPM/d/run.py" <<'PYEOF'
import sys
sys.path.insert(0, "PROJECTDIR")
sys.path.insert(0, "REPLACEME/d")
from learning_engine.schema import make_row, RegistryValidationError
import learning_engine.schema as _s
assert _s.__file__.startswith("REPLACEME/d"), _s.__file__
raised = False
try:
    make_row(instance_id="x", read_site="f:2", read_method_id="R1", declared_read_method_id="R1",
             gate_effective_state="off", verification_state="verified-at-read-site")
except RegistryValidationError:
    raised = True
assert raised, "validator disabled: equal ids accepted (RED observed)"
print("mutation-d-UNEXPECTED-no-red")
PYEOF
sed -i "s#REPLACEME#$TMPM#" "$TMPM/d/run.py"; sed -i "s#PROJECTDIR#$PROJECT_DIR#" "$TMPM/d/run.py"
"${PGSCRUB[@]}" PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" "$TMPM/d/run.py" >"$TMPM/d/out.txt" 2>&1
if guard_crash "$TMPM/d/out.txt" "mutation (d)"; then
  if grep -q "mutation-d-UNEXPECTED-no-red" "$TMPM/d/out.txt"; then fail "mutation (d) no RED"; else pass "mutation (d) declared==read RED"; fi
fi

# (e) prefix-dropped key: behavior assertion (calls the REAL reader)
"${PGSCRUB[@]}" PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" -c "
from daemon.services.learning_engine.read_methods import read_managed_key
from daemon.services.settings_service import UnknownManagedKeyError
short='semantic_enforcement'
try:
    read_managed_key(short)
    print('mutation-e-FAIL-no-red')
except UnknownManagedKeyError:
    print('mutation-e-ok')
" >"$TMPM/e_out.txt" 2>&1
if grep -q "mutation-e-ok" "$TMPM/e_out.txt"; then pass "behavior (e) prefix-drop raises UnknownManagedKeyError"; else fail "behavior (e)"; cat "$TMPM/e_out.txt"; fi

# (f) AC7 negative shape: mutate SOURCE_ID_SHAPE map to accept uuid for engine_job
mkdir -p "$TMPM/f" && cp -r daemon/services/learning_engine "$TMPM/f/"
sed -i 's/"engine_job": "name",/"engine_job": "uuid",/' "$TMPM/f/learning_engine/census.py"
cat > "$TMPM/f/run.py" <<'PYEOF'
import sys
sys.path.insert(0, "PROJECTDIR")
sys.path.insert(0, "REPLACEME/f")
from learning_engine.census import validate_source_id_shape
import learning_engine.census as _c
assert _c.__file__.startswith("REPLACEME/f"), _c.__file__
import uuid
u = str(uuid.uuid4())
# on the MUTATED copy the map says engine_job accepts uuid, so this returns True
assert validate_source_id_shape("engine_job", u) is False, "map still rejects uuid (RED observed)"
print("mutation-f-FAIL-no-red")
PYEOF
sed -i "s#REPLACEME#$TMPM#" "$TMPM/f/run.py"; sed -i "s#PROJECTDIR#$PROJECT_DIR#" "$TMPM/f/run.py"
"${PGSCRUB[@]}" PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" "$TMPM/f/run.py" >"$TMPM/f/out.txt" 2>&1
if guard_crash "$TMPM/f/out.txt" "mutation (f)"; then
  if grep -q "mutation-f-FAIL-no-red" "$TMPM/f/out.txt"; then fail "mutation (f) no RED"; else pass "mutation (f) AC7 shape-map RED"; fi
fi

# (g) AC6 real-read path
mkdir -p "$TMPM/g" && cp -r daemon/services/learning_engine "$TMPM/g/"
# T-B2-aware mutation: kill the table read itself (attempted=False) so the
# census reports state=no_engine and the schedule rows never arrive.
sed -i 's/        read_rows, att, reason = read_source_configs_table(engine)/        read_rows, att, reason = ([], False, "disabled by mutation")/' "$TMPM/g/learning_engine/census.py"
sed -i 's/        read_rows, _att, _reason = read_source_configs_table(engine)/        read_rows, _att, _reason = ([], False, "disabled by mutation")/' "$TMPM/g/learning_engine/census.py"
cat > "$TMPM/g/run.py" <<'PYEOF'
import sys
sys.path.insert(0, "PROJECTDIR")
sys.path.insert(0, "REPLACEME/g")
from learning_engine.census import run_census, read_source_configs_table
import learning_engine.census as _c
assert _c.__file__.startswith("REPLACEME/g"), _c.__file__

class _FakeResult:
    def __init__(self, rows): self._rows = rows
    def __iter__(self): return iter(self._rows)
class _FakeConn:
    def __init__(self, rows): self._rows = rows
    def execute(self, stmt): return _FakeResult(self._rows)
    def __enter__(self): return self
    def __exit__(self, *a): return False
class _FakeEngine:
    def __init__(self, rows): self._rows = rows
    def connect(self): return _FakeConn(self._rows)

table_rows = [{"id": str(i), "source_type": "scheduler", "agent": "a"} for i in range(12)]
fake_rows = [type("R", (), {"_mapping": r})() for r in table_rows]
engine = _FakeEngine(fake_rows)
res = run_census(engine=engine)
assert res["source_status"]["schedule"]["rows"] == 12, res
print("mutation-g-FAIL-no-red")
PYEOF
sed -i "s#REPLACEME#$TMPM#" "$TMPM/g/run.py"; sed -i "s#PROJECTDIR#$PROJECT_DIR#" "$TMPM/g/run.py"
"${PGSCRUB[@]}" PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" "$TMPM/g/run.py" >"$TMPM/g/out.txt" 2>&1
if guard_crash "$TMPM/g/out.txt" "mutation (g)"; then
  if grep -q "mutation-g-FAIL-no-red" "$TMPM/g/out.txt"; then fail "mutation (g) no RED"; else pass "mutation (g) AC6 real-read RED"; fi
fi

# (h) B2(d): the source_id/config_id id-chain FALLBACK is covered —
# removing the fallback branch must make the fixture leg RED.
mkdir -p "$TMPM/h" && cp -r daemon/services/learning_engine "$TMPM/h/"
sed -i 's/        sid = r.get("id") or r.get("source_id") or r.get("config_id")/        sid = r.get("id")/' "$TMPM/h/learning_engine/census.py"
cat > "$TMPM/h/run.py" <<'PYEOF'
import sys
sys.path.insert(0, "PROJECTDIR")
sys.path.insert(0, "REPLACEME/h")
from learning_engine.census import run_census
import learning_engine.census as _c
assert _c.__file__.startswith("REPLACEME/h"), _c.__file__
res = run_census({"schedules": [{"source_id": "sid-only"}, {"config_id": "cid-only"}]})
ids = [s["source_id"] for s in res["surfaces"] if s["source_kind"] == "schedule"]
assert "sid-only" in ids, ids
assert "cid-only" in ids, ids
print("mutation-h-FAIL-no-red")
PYEOF
sed -i "s#REPLACEME#$TMPM#" "$TMPM/h/run.py"; sed -i "s#PROJECTDIR#$PROJECT_DIR#" "$TMPM/h/run.py"
"${PGSCRUB[@]}" PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" "$TMPM/h/run.py" >"$TMPM/h/out.txt" 2>&1
if guard_crash "$TMPM/h/out.txt" "mutation (h)"; then
  if grep -q "mutation-h-FAIL-no-red" "$TMPM/h/out.txt"; then fail "mutation (h) no RED"; else pass "mutation (h) id-chain fallback RED"; fi
fi

# (i) D1: the TABLE-READ path must yield surfaces — neuter the append guard
# in a temp copy (the original D1 bug: the surfaces block was skipped) and
# the new assertions must go RED.
# HONEST SCOPE (item 6): this leg proves the NEUTERED-APPEND mutant is
# observable (surfaces 0 vs 12).  The "append in both branches" mutant is
# NOT observable — it is absorbed by the (source_kind, source_id) dedup key
# and is not a mutation of observable behaviour.
mkdir -p "$TMPM/i" && cp -r daemon/services/learning_engine "$TMPM/i/"
sed -i 's/    if rec\["attempted"\] and sched_rows:/    if False and rec["attempted"] and sched_rows:/' "$TMPM/i/learning_engine/census.py"
cat > "$TMPM/i/run.py" <<'PYEOF'
import sys
sys.path.insert(0, "PROJECTDIR")
sys.path.insert(0, "REPLACEME/i")
from learning_engine.census import run_census
import learning_engine.census as _c
assert _c.__file__.startswith("REPLACEME/i"), _c.__file__

class _R:
    def __init__(self, m): self._mapping = m
class _Res:
    def __init__(self, rows): self._rows = rows
    def __iter__(self): return iter(self._rows)
class _Conn:
    def __init__(self, rows): self._rows = rows
    def execute(self, stmt): return _Res(self._rows)
    def __enter__(self): return self
    def __exit__(self, *a): return False
class _Engine:
    def __init__(self, rows): self._rows = rows
    def connect(self): return _Conn(self._rows)

table_rows = [{"id": str(i), "source_type": "scheduler"} for i in range(12)]
engine = _Engine([_R(r) for r in table_rows])
res = run_census(engine=engine)
assert len(res["surfaces"]) == 12, res["surfaces"]
assert res["counts"]["total_surfaces"]["value"] == 12, res["counts"]["total_surfaces"]
print("mutation-i-FAIL-no-red")
PYEOF
sed -i "s#REPLACEME#$TMPM#" "$TMPM/i/run.py"; sed -i "s#PROJECTDIR#$PROJECT_DIR#" "$TMPM/i/run.py"
"${PGSCRUB[@]}" PYTHONDONTWRITEBYTECODE=1 "$PYTHON_BIN" "$TMPM/i/run.py" >"$TMPM/i/out.txt" 2>&1
if guard_crash "$TMPM/i/out.txt" "mutation (i)"; then
  if grep -q "mutation-i-FAIL-no-red" "$TMPM/i/out.txt"; then fail "mutation (i) no RED"; else pass "mutation (i) table-read surfaces RED"; fi
fi

rm -rf "$TMPM"

# --- Leg 9: AC11 zero-delta intent ---
TMPM_AC11=$(mktemp)
echo "--- Leg 9: AC11 zero-delta intent ---"
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_URL -u DATABASE_URL -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD PYTHONDONTWRITEBYTECODE=1 timeout 120 "$PYTHON_BIN" -m pytest "tests/unit/metrics/test_metrics_family_adjudication.py::TestTheAdjudicationTable" --override-ini="addopts=" -q -p no:cacheprovider >"$TMPM_AC11" 2>&1
rc=$?
echo "  adjudication-table pin rc=$rc"
if [ "$rc" -ne 0 ]; then fail "AC11: adjudication-table pin RED (rc=$rc)"; fi

# --- AC11 CONTAINMENT: nothing OUTSIDE the declared change set was modified.
# BASE = the lane base (the same sha AC13 asserts ancestry against).
LANE_BASE=4bf02c122a901333321b704fd7abe1b8ebcfac0b

# containment_check <changed-paths-file> : prints the foreign set, returns 0 when
# every changed path is inside the DECLARED change set.
containment_check() {
    local list="$1" foreign="" p
    while IFS= read -r p; do
        [ -z "$p" ] && continue
        case "$p" in
            daemon/services/learning_engine/*) ;;
            tests/unit/services/learning_engine/*) ;;
            test/packs/learning_engine_registry_unit_test.sh) ;;
            .agents/shared/planning/learning-engine/*) ;;
            .agents/tester/PACKS.md) ;;
            scripts/audit/README.md) ;;
            scripts/audit/plan_pointer_check.py) ;;
            scripts/audit/plan_set_id_census.py) ;;
            test/packs/learning_engine_pointer_check_unit_test.sh) ;;
            test/packs/learning_engine_id_census_unit_test.sh) ;;
            .agents/tester/LESSONS/*) ;;
            .agents/tester/RESULTS/*) ;;
            *) foreign="$foreign $p" ;;
        esac
    done < "$list"
    if [ -n "$foreign" ]; then
        echo "  AC11: FOREIGN paths (outside the declared change set):"
        for p in $foreign; do echo "    $p"; done
        return 1
    fi
    return 0
}

if ! git merge-base --is-ancestor "$LANE_BASE" HEAD 2>/dev/null; then
    echo "  AC11: NOT APPLICABLE — lane base $LANE_BASE is not an ancestor of HEAD; branch-hygiene containment cannot be asserted on this tree"
    skip "AC11: containment NOT APPLICABLE (lane base is not an ancestor of HEAD) — the containment check did NOT run"
else
    CHANGED_FILE=$(mktemp)
    git diff --name-only "$LANE_BASE" > "$CHANGED_FILE" 2>/dev/null
    NCHANGED=$(grep -c . "$CHANGED_FILE")
    echo "  AC11: changed paths since $LANE_BASE: $NCHANGED"
    if [ "$NCHANGED" -lt 1 ]; then
        fail "AC11: measurement did not run (0 changed paths)"
    else
        pass "AC11: measurement ran ($NCHANGED changed paths since the lane base)"
    fi
    if containment_check "$CHANGED_FILE"; then
        pass "AC11: containment holds — every changed path is inside the DECLARED change set"
    else
        fail "AC11: a FOREIGN path was modified outside the declared change set"
    fi
    MIG=$(git diff --name-only "$LANE_BASE" -- daemon/migrations/ 2>/dev/null | grep -c .)
    echo "  AC11: migration delta: $MIG"
    if [ "$MIG" -eq 0 ]; then
        pass "AC11: migration delta == 0"
    else
        fail "AC11: migration delta is $MIG (must be 0)"
    fi
    rm -f "$CHANGED_FILE"
fi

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
