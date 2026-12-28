#!/usr/bin/env bash
# sonic_ari_room_prompt_surface_integration_gate.sh
#
# INTEGRATION gate for the ari-room-rejoin-prompt-bullet lane: Ari's `## Room`
# prompt surface is pinned against the REGISTERED room_* verbs.
#
# WHY THIS PACK EXISTS (independent oracle, not a re-run of the shipped test):
# the shipped leg tests/unit/agents/test_ari_room_tools_note_completeness.py
# exercises its mutation matrix over SYNTHETIC documents only. This pack plants
# the mutants in the REAL `agents/ari/tools_note.md` and asserts the SHIPPED
# test goes RED on each — so a future edit that WEAKENS the shipped test (drops
# the section scoping, drops a verb, empties the matrix) makes THIS pack red
# instead of silently green.
#
# FENCES (all inside this script; the tree under test is NEVER mutated):
#   - every mutant is planted in a scratch COPY under a mktemp dir (outside the
#     tree); the source tree's files are read-only to this pack;
#   - the scratch copy's `.git` pointer file is removed so no git command run
#     inside the scratch can touch the real repository's worktree registry;
#   - per-variable env scrub (never the `env -u POSTGRES_*` glob idiom, which
#     is a silent NO-OP in bash);
#   - ENSEMBLE_SELF_ENV=dev, ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 and
#     ENSEMBLE_RAM_GUARD=0 (the boot-sweep pins; either sweep left at default
#     from a daemon-child shell kills live tool execs);
#   - PYTHONDONTWRITEBYTECODE=1 and PYTHONPATH="$PWD";
#   - pytest cache/basetemp root OUTSIDE the tree (-p no:cacheprovider +
#     --basetemp="$SCRATCH/basetemp" + ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH"),
#     so the tree under test is NEVER mutated (no .pytest-scratch/ appears in it);
#   - dual-layer timeout, BOTH ENFORCED: an OUTER wall-clock bound of 300 s over
#     the WHOLE run (the script re-execs itself once under `timeout`, so the
#     LEG-2 staging copy and the LEG-3 heredoc are bounded too) + a 240 s inner
#     timeout per leg;
#   - no daemon boot, no DB, no network, no live contact.
#
# USAGE:
#   bash test/packs/sonic_ari_room_prompt_surface_integration_gate.sh [TREE_UNDER_TEST]
#
#   TREE_UNDER_TEST  default: $PWD
#   PYTHON_BIN       default: /home/nea/ensemble-src/.venv/bin/python
#   SCRATCH          default: a mktemp dir under /tmp (removed on exit)
#
# OUTCOMES (exactly three, identical to the registry row):
#   RESULT: PASS                        exit 0   — every leg green
#   RESULT: FAIL — N failure(s) failed  exit 1   — N FAILURE INSTANCES (a leg
#                                                  may contribute more than one)
#   RESULT: TIMEOUT                     exit 124 — the ENFORCED outer bound
#                                                  expired, or a leg's inner
#                                                  timeout fired

set -u
set -o pipefail

TREE_UNDER_TEST="${1:-$PWD}"
PYTHON_BIN="${PYTHON_BIN:-/home/nea/ensemble-src/.venv/bin/python}"
OUTER_TIMEOUT="${OUTER_TIMEOUT:-300}"
INNER_TIMEOUT="${INNER_TIMEOUT:-240}"

# --- ENFORCED OUTER BOUND ---------------------------------------------------
# Every step below — including the LEG-2 staging copy and the LEG-3 heredoc —
# runs under ONE enforced wall-clock bound. The script re-execs itself once
# under `timeout`, so a hang ANYWHERE has a bounded outcome: the wrapper turns
# the expiry (rc 124/137) into `RESULT: TIMEOUT` + exit 124.
if [ "${_SONIC_ARI_ROOM_GATE_OUTER:-0}" != "1" ]; then
  _SONIC_ARI_ROOM_GATE_OUTER=1 timeout --kill-after=10 "$OUTER_TIMEOUT" \
      bash "$0" "$@"
  _outer_rc=$?
  if [ "$_outer_rc" -eq 124 ] || [ "$_outer_rc" -eq 137 ]; then
    echo "RESULT: TIMEOUT — the ENFORCED outer bound of ${OUTER_TIMEOUT}s expired"
    exit 124
  fi
  exit "$_outer_rc"
fi

if [ ! -d "$TREE_UNDER_TEST" ]; then
  echo "RESULT: FAIL — tree under test not found: $TREE_UNDER_TEST"
  exit 1
fi
TREE="$(cd "$TREE_UNDER_TEST" && pwd)"

if [ ! -x "$PYTHON_BIN" ]; then
  echo "RESULT: FAIL — PYTHON_BIN not executable: $PYTHON_BIN"
  exit 1
fi

SCRATCH="${SCRATCH:-$(mktemp -d /tmp/sonic-ari-room-gate-XXXXXX)}"
mkdir -p "$SCRATCH"
cleanup() {
  rm -rf "$SCRATCH"
}
trap cleanup EXIT

FAILURES=0
note_fail() {
  FAILURES=$((FAILURES + 1))
  echo "  !! FAIL: $1"
}
# A leg whose OWN inner timeout fired (rc 124) is a TIMEOUT, not a FAIL — the
# three-outcome contract is enforced at EVERY leg, not only at the outer wrapper.
say_timeout() {
  echo "RESULT: TIMEOUT — $1"
  exit 124
}

# --- env fences -------------------------------------------------------------
# Per-variable scrub. `env -u POSTGRES_*` is a silent NO-OP (bash does not glob
# env names) — never trust that idiom as a prod fence.
scrubbed_env=(
  env
  -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD
  -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL
  -u PGHOST -u PGPORT -u PGUSER -u PGPASSWORD -u PGDATABASE
  -u DATABASE_URL_SYNC -u TEST_DATABASE_URL -u ENSEMBLE_TEST_PG_URL
  -u ENSEMBLE_CONFIG -u ENSEMBLE_DATA_DIR
  -u OPENAI_API_KEY -u PLANE_API_KEY -u PLANE_MCP_API_KEY
  -u ENSEMBLE_SELF_ENV
  ENSEMBLE_SELF_ENV=dev
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
  ENSEMBLE_RAM_GUARD=0
  ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH"
  PYTHONDONTWRITEBYTECODE=1
)
run_py() {
  local dir="$1"; shift
  ( cd "$dir" && "${scrubbed_env[@]}" PYTHONPATH="$dir" timeout "$INNER_TIMEOUT" "$PYTHON_BIN" "$@" )
}
run_pytest() {
  local dir="$1"; shift
  ( cd "$dir" && "${scrubbed_env[@]}" PYTHONPATH="$dir" timeout "$INNER_TIMEOUT" \
      "$PYTHON_BIN" -m pytest "$@" -q -p no:cacheprovider \
      --basetemp="$SCRATCH/basetemp" --timeout=120 2>&1 )
}

echo "=== sonic_ari_room_prompt_surface_integration_gate ==="
echo "TREE_UNDER_TEST : $TREE"
echo "PYTHON_BIN      : $PYTHON_BIN"
echo "SCRATCH         : $SCRATCH"
echo

# ---------------------------------------------------------------------------
# LEG 1 — the SHIPPED pins, in-tree and unmutated.
# ---------------------------------------------------------------------------
echo "--- LEG 1: shipped pins green (unmutated) ---"

BASE_OUT="$(cd "$TREE" && "${scrubbed_env[@]}" PYTHONPATH="$TREE" timeout "$INNER_TIMEOUT" \
  "$PYTHON_BIN" scripts/protection/generate_prompt_artifact_baseline.py --check --tree . 2>&1)"
BASE_RC=$?
[ "$BASE_RC" -eq 124 ] && say_timeout "LEG 1a (prompt-artifact baseline check) hit its ${INNER_TIMEOUT}s inner timeout"
echo "$BASE_OUT" | tail -3
if [ "$BASE_RC" -ne 0 ] || ! echo "$BASE_OUT" | grep -q "PROMPT-BASELINE: OK"; then
  note_fail "L1a prompt-artifact baseline check is not green (rc=$BASE_RC)"
fi

L1B="$(run_pytest "$TREE" tests/unit/agents/test_ari_room_tools_note_completeness.py)"
L1B_RC=$?
[ "$L1B_RC" -eq 124 ] && say_timeout "LEG 1b (shipped completeness leg) hit its ${INNER_TIMEOUT}s inner timeout"
echo "$L1B" | tail -2
if [ "$L1B_RC" -ne 0 ]; then
  note_fail "L1b the shipped completeness leg is not green (rc=$L1B_RC)"
fi

L1C="$(run_pytest "$TREE" tests/test_prompt_artifact_baseline.py)"
L1C_RC=$?
[ "$L1C_RC" -eq 124 ] && say_timeout "LEG 1c (prompt-baseline suite) hit its ${INNER_TIMEOUT}s inner timeout"
echo "$L1C" | tail -2
if [ "$L1C_RC" -ne 0 ]; then
  note_fail "L1c the prompt-baseline suite is not green (rc=$L1C_RC)"
fi

L1D="$(run_pytest "$TREE" tests/unit/tools/test_room_registration.py)"
L1D_RC=$?
[ "$L1D_RC" -eq 124 ] && say_timeout "LEG 1d (registry-side room check) hit its ${INNER_TIMEOUT}s inner timeout"
echo "$L1D" | tail -2
if [ "$L1D_RC" -ne 0 ]; then
  note_fail "L1d the registry-side room check is not green (rc=$L1D_RC)"
fi
echo

# ---------------------------------------------------------------------------
# LEG 2 — the COUNTER-MUTATION matrix, planted in the REAL prompt surface.
# The tree under test is NEVER mutated: every mutant lives in the scratch copy.
# ---------------------------------------------------------------------------
echo "--- LEG 2: counter-mutation matrix on the REAL agents/ari/tools_note.md ---"

SCRATCH_TREE="$SCRATCH/tree"
echo "copying tree under test -> $SCRATCH_TREE (this is the only copy; the source is never mutated)"
if ! cp -a --reflink=auto "$TREE" "$SCRATCH_TREE" 2>/dev/null; then
  rm -rf "$SCRATCH_TREE"
  cp -a "$TREE" "$SCRATCH_TREE"
fi
if [ ! -d "$SCRATCH_TREE" ]; then
  note_fail "L2 could not stage the scratch copy of the tree"
else
  # Neuter git inside the scratch copy: its .git is a POINTER into the real
  # repository's worktree registry, and no command in this pack may touch that.
  if [ -f "$SCRATCH_TREE/.git" ]; then
    rm -f "$SCRATCH_TREE/.git"
  fi
  TOOLS_NOTE_REL="agents/ari/tools_note.md"
  PRISTINE="$SCRATCH/tools_note.md.pristine"
  cp "$SCRATCH_TREE/$TOOLS_NOTE_REL" "$PRISTINE"

  cat > "$SCRATCH/mutate.py" <<'PYEOF'
import pathlib
import sys

TARGET = pathlib.Path(sys.argv[1])
MUTANT = sys.argv[2]

text = TARGET.read_text(encoding="utf-8")
lines = text.splitlines(keepends=True)

heading_idx = None
for i, line in enumerate(lines):
    if line.strip() == "## Room":
        heading_idx = i
        break
if heading_idx is None:
    raise SystemExit("MUTATE-ERROR: no '## Room' heading in the target")


def bullet_block(verb):
    """The bullet block for `verb`: its '- **`verb`**' line plus continuations."""
    start = None
    for i, line in enumerate(lines):
        if line.startswith("- **`" + verb + "`**"):
            start = i
            break
    if start is None:
        raise SystemExit("MUTATE-ERROR: no bullet for " + verb)
    end = start + 1
    while end < len(lines):
        ln = lines[end]
        if ln.startswith("- **") or ln.startswith("## ") or ln.strip() == "":
            break
        end += 1
    return start, end


if MUTANT == "M-A":
    s, e = bullet_block("room_rejoin")
    del lines[s:e]
elif MUTANT == "M-B":
    s, e = bullet_block("room_join")
    del lines[s:e]
elif MUTANT == "M-C":
    s, e = bullet_block("room_rejoin")
    block = lines[s:e]
    del lines[s:e]
    lines[heading_idx:heading_idx] = block
elif MUTANT == "M-D":
    del lines[heading_idx]
else:
    raise SystemExit("MUTATE-ERROR: unknown mutant " + MUTANT)

TARGET.write_text("".join(lines), encoding="utf-8")
print("MUTATED " + MUTANT)
PYEOF

  restore() {
    cp "$PRISTINE" "$SCRATCH_TREE/$TOOLS_NOTE_REL"
  }

  # mutant id | expected needle in the failure output
  check_mutant() {
    local mutant="$1"
    local needle="$2"
    local desc="$3"
    restore
    local plant_out plant_rc
    plant_out="$( cd "$SCRATCH_TREE" && "${scrubbed_env[@]}" PYTHONPATH="$SCRATCH_TREE" \
        timeout "$INNER_TIMEOUT" "$PYTHON_BIN" "$SCRATCH/mutate.py" \
        "$SCRATCH_TREE/$TOOLS_NOTE_REL" "$mutant" 2>&1 )"
    plant_rc=$?
    [ "$plant_rc" -eq 124 ] && say_timeout "LEG 2 $mutant (mutation planting) hit its ${INNER_TIMEOUT}s inner timeout"
    if [ "$plant_rc" -ne 0 ]; then
      note_fail "L2 $mutant: the mutation could not be planted: $plant_out"
      return
    fi
    local out rc
    out="$(run_pytest "$SCRATCH_TREE" tests/unit/agents/test_ari_room_tools_note_completeness.py)"
    rc=$?
    [ "$rc" -eq 124 ] && say_timeout "LEG 2 $mutant (mutant run) hit its ${INNER_TIMEOUT}s inner timeout"
    echo "  $mutant ($desc): rc=$rc"
    echo "$out" | grep -E "^E .*AssertionError" | head -2 | sed 's/^/      /'
    if [ "$rc" -eq 0 ]; then
      note_fail "L2 $mutant: the shipped test stayed GREEN on a broken surface (VACUOUS)"
      return
    fi
    if ! echo "$out" | grep -q "$needle"; then
      note_fail "L2 $mutant: the failure does not name '$needle'"
    fi
    restore
    local green green_rc
    green="$(run_pytest "$SCRATCH_TREE" tests/unit/agents/test_ari_room_tools_note_completeness.py)"
    green_rc=$?
    [ "$green_rc" -eq 124 ] && say_timeout "LEG 2 $mutant (restore check) hit its ${INNER_TIMEOUT}s inner timeout"
    if ! echo "$green" | grep -qE '(^|[^0-9])9 passed'; then
      note_fail "L2 $mutant: the surface did not go GREEN again after restore"
    else
      echo "      restored -> GREEN (9 passed)"
    fi
  }

  check_mutant "M-A" "room_rejoin" "room_rejoin bullet deleted from the section"
  check_mutant "M-B" "room_join"   "room_join bullet deleted from the section"
  check_mutant "M-C" "room_rejoin" "room_rejoin bullet MOVED before the '## Room' heading"
  check_mutant "M-D" "ABSENT"      "'## Room' heading removed entirely"
  restore
fi
echo

# ---------------------------------------------------------------------------
# LEG 3 — POSITIVE CONTROL for the baseline leg (the check is LIVE, not vacuous).
# ---------------------------------------------------------------------------
echo "--- LEG 3: baseline positive control (one row corrupted) ---"
if [ -d "$SCRATCH_TREE" ]; then
  BASELINE_REL="agents/.prompt-artifacts.sha256"
  cp "$SCRATCH_TREE/$BASELINE_REL" "$SCRATCH/baseline.pristine"
  "${scrubbed_env[@]}" timeout "$INNER_TIMEOUT" "$PYTHON_BIN" - "$SCRATCH_TREE/$BASELINE_REL" <<'PYEOF'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
lines = p.read_text(encoding="utf-8").splitlines()
for i, line in enumerate(lines):
    if line.endswith("  agents/ari/tools_note.md"):
        sha, path = line.split("  ", 1)
        flipped = ("0" if sha[-1] != "0" else "1")
        lines[i] = sha[:-1] + flipped + "  " + path
        print("CORRUPTED-ROW: " + lines[i])
        break
else:
    raise SystemExit("MUTATE-ERROR: no agents/ari/tools_note.md row in the baseline")
p.write_text("\n".join(lines) + "\n", encoding="utf-8")
PYEOF
  CORRUPT_RC=$?
  [ "$CORRUPT_RC" -eq 124 ] && say_timeout "LEG 3 (baseline row corruption) hit its ${INNER_TIMEOUT}s inner timeout"
  PC_OUT="$(cd "$SCRATCH_TREE" && "${scrubbed_env[@]}" PYTHONPATH="$SCRATCH_TREE" timeout "$INNER_TIMEOUT" \
    "$PYTHON_BIN" scripts/protection/generate_prompt_artifact_baseline.py --check --tree . 2>&1)"
  PC_RC=$?
  [ "$PC_RC" -eq 124 ] && say_timeout "LEG 3 (corrupted-row check) hit its ${INNER_TIMEOUT}s inner timeout"
  echo "$PC_OUT" | tail -3
  if [ "$PC_RC" -eq 0 ]; then
    note_fail "L3 the baseline check stayed GREEN on a corrupted row (VACUOUS)"
  elif ! echo "$PC_OUT" | grep -q "PROMPT-DRIFT"; then
    note_fail "L3 the corrupted baseline did not report PROMPT-DRIFT"
  elif ! echo "$PC_OUT" | grep -q "agents/ari/tools_note.md"; then
    note_fail "L3 the drift report does not name the drifted artifact"
  fi
  cp "$SCRATCH/baseline.pristine" "$SCRATCH_TREE/$BASELINE_REL"
  PC2_OUT="$(cd "$SCRATCH_TREE" && "${scrubbed_env[@]}" PYTHONPATH="$SCRATCH_TREE" timeout "$INNER_TIMEOUT" \
    "$PYTHON_BIN" scripts/protection/generate_prompt_artifact_baseline.py --check --tree . 2>&1)"
  PC2_RC=$?
  [ "$PC2_RC" -eq 124 ] && say_timeout "LEG 3 (restored-baseline check) hit its ${INNER_TIMEOUT}s inner timeout"
  echo "$PC2_OUT" | tail -2
  if ! echo "$PC2_OUT" | grep -q "PROMPT-BASELINE: OK"; then
    note_fail "L3 the baseline did not return to OK after restore"
  fi
else
  note_fail "L3 skipped: no scratch tree"
fi
echo

# ---------------------------------------------------------------------------
# LEG 4 — RUNTIME CROSS-CHECK: the prompt surface's family == the live registry.
# ---------------------------------------------------------------------------
echo "--- LEG 4: registry <-> prompt-surface cross-check ---"
L4_OUT="$(cd "$TREE" && "${scrubbed_env[@]}" PYTHONPATH="$TREE" timeout "$INNER_TIMEOUT" \
  "$PYTHON_BIN" - <<'PYEOF' 2>&1
import pathlib
import re

from daemon.tools.room import ROOM_TOOLS

text = pathlib.Path("agents/ari/tools_note.md").read_text(encoding="utf-8")
lines = text.splitlines()
start = None
for i, line in enumerate(lines):
    if line.strip() == "## Room":
        start = i
        break
if start is None:
    raise SystemExit("CROSSCHECK-FAIL: no '## Room' heading")
body = []
for line in lines[start + 1:]:
    if line.startswith("## "):
        break
    body.append(line)
section = "\n".join(body)


def mentions(hay, name):
    pat = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])")
    return pat.search(hay) is not None


named = sorted(n for n in ROOM_TOOLS if mentions(section, n))
print("REGISTERED:", len(ROOM_TOOLS), sorted(ROOM_TOOLS))
print("NAMED-IN-SECTION:", len(named), named)
if named != sorted(ROOM_TOOLS):
    raise SystemExit("CROSSCHECK-FAIL: prompt surface family != live registry")
print("CROSSCHECK: OK — the ## Room section names every registered room verb")
PYEOF
)"
L4_RC=$?
[ "$L4_RC" -eq 124 ] && say_timeout "LEG 4 (registry cross-check) hit its ${INNER_TIMEOUT}s inner timeout"
echo "$L4_OUT" | tail -4
if [ "$L4_RC" -ne 0 ]; then
  note_fail "L4 the prompt surface does not name every registered room verb (rc=$L4_RC)"
fi
echo

# ---------------------------------------------------------------------------
echo "=== RESULT ==="
if [ "$FAILURES" -eq 0 ]; then
  echo "RESULT: PASS"
  exit 0
fi
echo "RESULT: FAIL — $FAILURES failure(s) failed"
exit 1
