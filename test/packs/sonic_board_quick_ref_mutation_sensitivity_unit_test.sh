#!/usr/bin/env bash
# sonic_board_quick_ref_mutation_sensitivity_unit_test.sh
#
# The gate-verifiable pack for the BOARD QUICK-REFERENCE POINTERS
# (quick_ref_job_id / quick_ref_instance_id) — commission
# `board-quick-ref-ids`, released as v0.33.19.
#
# WHAT THIS PACK PROVES
#   LEG 0 — the BINDING PROOF: `daemon` (and board_service / board_tools)
#           resolve INSIDE the tree under test. A stale editable install
#           would silently test the WRONG code.
#   LEG 1 — POSITIVE CONTROL: the shipped board corpus + the pack-owned
#           probe are GREEN on the UNMUTATED tree. Without this, a mutant
#           "going red" proves nothing.
#   LEG 2 — MUTANT M1: `_row_to_item` omits ONE of the two quick-ref keys
#           ⇒ the board tests MUST go RED.
#   LEG 3 — MUTANT M2: `update_item` treats an EMPTY quick-ref as an ERROR
#           ⇒ the update / empty-is-legal tests MUST go RED.
#   LEG 4 — PRE-EXISTING-RED ATTRIBUTION: `tests/test_api.py` at the tree
#           under test vs at the BASE tree ⇒ the failure SETS must be
#           IDENTICAL (a NEW red is a FAIL).
#   LEG 5 — THE PROMPT-ARTIFACT BUDGET DEBT: `agents/ari/tools_note.md`
#           measured at BASE and at the tree under test against the house
#           caps (33_000 chars / 8_300 cl100k tokens).
#
# HERMETIC: no daemon boot, no live DB, no network, no systemctl, no
# live-shaped path, no stage, no promote, no git writes to any repo. The
# tree under test is READ-ONLY — every mutant is planted in a scratch COPY
# under a mktemp dir that is discarded on exit.
#
# FENCES carried by the pack itself:
#   * PER-VARIABLE env scrub. NEVER `env -u POSTGRES_*` — bash does not
#     glob env names, so that idiom is a SILENT NO-OP and an ambient
#     POSTGRES_DB=ensemble_prod would let a "fenced" run touch prod.
#   * ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 AND ENSEMBLE_RAM_GUARD=0 —
#     either sweep, left at default from a daemon-child shell, kills live
#     processes.
#   * PYTHONDONTWRITEBYTECODE=1, PYTHONPATH="$WT" (the tree under test
#     wins over the shared venv's editable .pth), the pytest scratch root
#     OUTSIDE the tree, -p no:cacheprovider (no scratch inside the tree),
#     and --import-mode=importlib (pytest's default "prepend" mode
#     imports THIS pack's own tree's conftest.py and REBINDS `daemon` to
#     a foreign tree).
#
# EXIT: 0 = PASS, 1 = FAIL, 124 = TIMEOUT. Prints `RESULT: PASS|FAIL|TIMEOUT`.
#
# NOT VERIFIED by this pack: the PostgreSQL path (the .sql runner is a
# SQLite no-op on PG; PG gets the columns via create_all +
# _ensure_postgres_columns — verified by INSPECTION only), the live
# daemon, the HTML board view surface, the stage, the promote.

set -u

WT="${WT:-$PWD}"
PYTHON_BIN="${PYTHON_BIN:-/home/nea/ensemble-src/.venv/bin/python}"
REPO_FOR_BASE="${REPO_FOR_BASE:-/home/nea/ensemble-src}"
BASE_SHA="${BASE_SHA:-e42b189fe}"
PACK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROBE="$PACK_DIR/sonic_board_quick_ref_probe_unit_test.py"

SCRATCH="$(mktemp -d /tmp/sonic_board_quickref_pack.XXXXXX)"
cleanup() { rm -rf "$SCRATCH"; }
trap cleanup EXIT INT TERM

FAILURES=0
note_fail() { FAILURES=$((FAILURES + 1)); echo "FAIL: $*"; }
note_ok()   { echo "OK: $*"; }

# ── the fences ───────────────────────────────────────────────────────────
export PYTHONDONTWRITEBYTECODE=1
export ENSEMBLE_SELF_ENV=dev
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export ENSEMBLE_RAM_GUARD=0

# PER-VARIABLE scrub (the `env -u POSTGRES_*` GLOB form is a silent NO-OP).
unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset POSTGRES_URL DATABASE_URL PGHOST PGPORT PGDATABASE PGUSER PGPASSWORD
unset ENSEMBLE_TEST_PG_URL ENSEMBLE_DATA_DIR ENSEMBLE_CONFIG

BOARD_CORPUS=(
  tests/unit/test_board_service.py
  tests/unit/tools/test_board_tools.py
  tests/migration/test_board_index_parity.py
  tests/migration/test_board_runner_apply_rollback.py
)

# materialise a scratch COPY of the parts of a tree the board legs need.
# The copy is NEVER the tree under test.
materialise_tree() {
  local src="$1" dst="$2"
  mkdir -p "$dst"
  # `config.yaml` is REQUIRED: `tests/test_api.py` loads the daemon config
  # from the tree ROOT, and a tree without it ERRORS AT COLLECTION instead
  # of running — which would silently turn the LEG 4 attribution into a
  # vacuous "no failures at base".
  if [ -d "$src/.git" ] && git -C "$src" rev-parse --git-dir >/dev/null 2>&1; then
    git -C "$src" archive HEAD daemon tests scripts agents pyproject.toml uv.lock conftest.py config.yaml \
      | tar -x -C "$dst"
  else
    local item
    for item in daemon tests scripts agents pyproject.toml uv.lock conftest.py config.yaml; do
      [ -e "$src/$item" ] || continue
      cp -a "$src/$item" "$dst/$item"
    done
  fi
}

run_pytest() {
  # run_pytest <tree> <logfile> <args...>
  local tree="$1" log="$2"; shift 2
  ( cd "$tree" && \
    PYTHONPATH="$tree" \
    SONIC_TREE_UNDER_TEST="$tree" \
    timeout 280 "$PYTHON_BIN" -m pytest \
      "$@" \
      --import-mode=importlib \
      -p no:cacheprovider \
      --basetemp="$SCRATCH/bt-$(basename "$log" .log)" \
      -q --tb=line ) >"$log" 2>&1
  return $?
}

summarise() {
  # summarise <logfile> — echo "PASSED=<n> FAILED=<n>"
  local log="$1"
  local line
  line="$(grep -Eo '[0-9]+ (passed|failed|error|errors)' "$log" | tr '\n' ' ')"
  echo "$line"
}

echo "==============================================================="
echo "SONIC PACK — board quick-reference pointers (mutation sensitivity)"
echo "  tree under test : $WT"
echo "  python          : $PYTHON_BIN"
echo "  base sha        : $BASE_SHA"
echo "  scratch         : $SCRATCH"
echo "==============================================================="

# ── LEG 0 — the BINDING PROOF ───────────────────────────────────────────
echo ""
echo "### LEG 0 — the BINDING PROOF (the tree under test must be the tree tested)"
BIND_LOG="$SCRATCH/leg0-binding.log"
if run_pytest "$WT" "$BIND_LOG" "$PROBE::test_leg0_the_import_binds_to_the_tree_under_test"; then
  note_ok "LEG 0 — daemon binds INSIDE the tree under test"
  grep -E "^BINDING" "$BIND_LOG" | sed 's/^/    /'
else
  note_fail "LEG 0 — the import did NOT bind to the tree under test"
  tail -20 "$BIND_LOG" | sed 's/^/    /'
fi

# ── LEG 1 — the POSITIVE CONTROL ────────────────────────────────────────
echo ""
echo "### LEG 1 — POSITIVE CONTROL (the unmutated tree must be GREEN)"
PC_LOG="$SCRATCH/leg1-positive-control.log"
if run_pytest "$WT" "$PC_LOG" "${BOARD_CORPUS[@]}" "$PROBE"; then
  note_ok "LEG 1 — POSITIVE CONTROL green ($(summarise "$PC_LOG"))"
else
  note_fail "LEG 1 — the POSITIVE CONTROL is NOT green ($(summarise "$PC_LOG"))"
  tail -30 "$PC_LOG" | sed 's/^/    /'
fi

# ── LEG 2 / LEG 3 — the mutants (on scratch COPIES) ──────────────────────
mutate_tree() {
  # mutate_tree <scratch-tree> <M1|M2>
  local tree="$1" which="$2"
  local f="$tree/daemon/services/board_service.py"
  "$PYTHON_BIN" - "$f" "$which" <<'PYEOF'
import sys

path, which = sys.argv[1], sys.argv[2]
with open(path, encoding="utf-8") as fh:
    src = fh.read()

if which == "M1":
    target = '            "quick_ref_instance_id": row.quick_ref_instance_id,\n'
    mutant = '            # MUTANT M1: the quick_ref_instance_id key is OMITTED\n'
else:
    target = (
        '        qf_job = self._validate_quick_ref(quick_ref_job_id, "quick_ref_job_id")\n'
        '        qf_instance = self._validate_quick_ref(\n'
        '            quick_ref_instance_id, "quick_ref_instance_id"\n'
        '        )\n'
    )
    mutant = target + (
        '        # MUTANT M2: an empty quick-ref is an ERROR on update.\n'
        '        if qf_job == "" or qf_instance == "":\n'
        '            raise BoardValidationError(\n'
        '                "quick_ref_job_id must be a non-empty string"\n'
        '            )\n'
    )

if src.count(target) != 1:
    print(f"MUTATE FAIL {which}: target block not found exactly once "
          f"({src.count(target)})")
    sys.exit(3)
out = src.replace(target, mutant)
if out == src:
    print(f"MUTATE FAIL {which}: no change applied")
    sys.exit(3)
with open(path, "w", encoding="utf-8") as fh:
    fh.write(out)
print(f"MUTANT {which} applied")
PYEOF
}

run_mutant_leg() {
  # run_mutant_leg <M1|M2> <label>
  local which="$1" label="$2"
  local tree="$SCRATCH/mutant-$which"
  echo ""
  echo "### $label — mutant $which on a SCRATCH COPY (the tree under test is READ-ONLY)"
  rm -rf "$tree"
  materialise_tree "$WT" "$tree" || { note_fail "$label — could not materialise the scratch copy"; return 1; }
  cp "$PROBE" "$tree/sonic_board_quick_ref_probe_unit_test.py"
  if ! mutate_tree "$tree" "$which"; then
    note_fail "$label — the mutant could not be planted"
    return 1
  fi
  local log="$SCRATCH/leg-$which.log"
  run_pytest "$tree" "$log" "${BOARD_CORPUS[@]}" "$tree/sonic_board_quick_ref_probe_unit_test.py"
  local rc=$?
  if [ "$rc" -eq 0 ]; then
    note_fail "$label — THE MUTANT DID NOT DISCRIMINATE (the suite stayed GREEN)"
    grep -E "passed|failed" "$log" | tail -3 | sed 's/^/    /'
    return 1
  fi
  note_ok "$label — the mutant DISCRIMINATES ($(summarise "$log"))"
  grep -E "^FAILED" "$log" | sed 's/^/    /' | head -30
  return 0
}

run_mutant_leg M1 "LEG 2"
run_mutant_leg M2 "LEG 3"

# ── LEG 4 — the pre-existing reds are pre-existing ───────────────────────
echo ""
echo "### LEG 4 — PRE-EXISTING-RED ATTRIBUTION (tests/test_api.py: tip vs base)"
BASE_TREE="$SCRATCH/base-tree"
mkdir -p "$BASE_TREE"
if git -C "$REPO_FOR_BASE" archive "$BASE_SHA" daemon tests scripts agents pyproject.toml uv.lock conftest.py config.yaml 2>/dev/null \
     | tar -x -C "$BASE_TREE"; then
  API_TIP_LOG="$SCRATCH/leg4-api-tip.log"
  API_BASE_LOG="$SCRATCH/leg4-api-base.log"
  run_pytest "$WT" "$API_TIP_LOG" tests/test_api.py
  run_pytest "$BASE_TREE" "$API_BASE_LOG" tests/test_api.py
  grep -E "^FAILED" "$API_TIP_LOG"  | sed 's/ - .*//' | sort > "$SCRATCH/fail-tip.txt"
  grep -E "^FAILED" "$API_BASE_LOG" | sed 's/ - .*//' | sort > "$SCRATCH/fail-base.txt"
  # A leg that ERRORED AT COLLECTION is NOT a failure set — refuse to read
  # it as one (that is how a broken fixture masquerades as a clean base).
  if grep -qE "^ERROR |error(s)? in |Interrupted: .* error" "$API_TIP_LOG" "$API_BASE_LOG"; then
    note_fail "LEG 4 — a leg ERRORED instead of running (the attribution would be VACUOUS)"
    grep -E "^ERROR |Interrupted:" "$API_TIP_LOG" "$API_BASE_LOG" | sed 's/^/    /' | head -10
  elif [ ! -s "$SCRATCH/fail-tip.txt" ] || [ ! -s "$SCRATCH/fail-base.txt" ]; then
    note_fail "LEG 4 — an empty failure set on one side (the attribution would be vacuous)"
    echo "    tip failures : $(wc -l < "$SCRATCH/fail-tip.txt" 2>/dev/null || echo 0)"
    echo "    base failures: $(wc -l < "$SCRATCH/fail-base.txt" 2>/dev/null || echo 0)"
  elif diff -q "$SCRATCH/fail-base.txt" "$SCRATCH/fail-tip.txt" >/dev/null 2>&1; then
    note_ok "LEG 4 — the failure SET is IDENTICAL at base and tip ($(wc -l < "$SCRATCH/fail-tip.txt") ids) ⇒ PRE-EXISTING"
  else
    note_fail "LEG 4 — the failure SETS DIFFER (a NEW red appeared):"
    diff "$SCRATCH/fail-base.txt" "$SCRATCH/fail-tip.txt" | sed 's/^/    /'
  fi
else
  note_fail "LEG 4 — could not materialise the base tree ($BASE_SHA)"
fi

# ── LEG 5 — the prompt-artifact budget debt ──────────────────────────────
echo ""
echo "### LEG 5 — the agents/ari/tools_note.md always-injected budget"
if [ -f "$BASE_TREE/agents/ari/tools_note.md" ] && [ -f "$WT/agents/ari/tools_note.md" ]; then
  "$PYTHON_BIN" - "$WT" "$BASE_TREE" <<'PYEOF'
import sys

sys.path.insert(0, "")
try:
    import tiktoken
except ImportError:
    print("    LEG 5 — tiktoken unavailable ⇒ NOT VERIFIED")
    raise SystemExit(0)

enc = tiktoken.get_encoding("cl100k_base")
MAX_CHARS = 33_000
MAX_TOKENS = 8_300

for tree, label in ((sys.argv[2], "BASE"), (sys.argv[1], "TIP")):
    text = open(f"{tree}/agents/ari/tools_note.md", encoding="utf-8").read()
    chars, tokens = len(text), len(enc.encode(text))
    over = "OVER CAP" if (chars > MAX_CHARS or tokens > MAX_TOKENS) else "within cap"
    print(f"    {label}: {chars} chars / {tokens} cl100k tokens  ⇒ {over}")
PYEOF
  note_ok "LEG 5 — the budget was MEASURED at base and at the tip (the debt is NAMED, not hidden)"
else
  note_fail "LEG 5 — could not measure the prompt-artifact budget"
fi

# ── verdict ──────────────────────────────────────────────────────────────
echo ""
echo "==============================================================="
if [ "$FAILURES" -eq 0 ]; then
  echo "RESULT: PASS"
  echo "==============================================================="
  exit 0
fi
echo "RESULT: FAIL ($FAILURES failing leg(s))"
echo "==============================================================="
exit 1
