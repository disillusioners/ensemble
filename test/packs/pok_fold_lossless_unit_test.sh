#!/usr/bin/env bash
# =============================================================================
# Test Pack: pok_fold_lossless_unit_test
#
# Lane: fix/pok-gate-fold-lossless (worktree ensemble-src-wt-pok-gate-fold-20261222,
#       base 01b791659, tester-owned legs commit). The POK write-gate LOSSLESS
#       INTENTIONAL-SUPERSEDE (fold) commission, anomaly 90dd8f71.
#
# WHAT IT RUNS (exactly seven modules, in one pytest session):
#   tests/unit/tools/test_pok_gate_tool_unit.py     (the developer's fold pack, L1..L9 + C1-GROWN/C1b + W4/AUTO)
#   tests/unit/tools/test_slim_docstrings_pok.py    (the slim-docstring pins the fold prose rides under)
#   tests/unit/services/test_pok_service_unit.py    (the service-level pack)
#   tests/unit/tools/test_pok_fold_lossless_tester.py  (the tester-owned (a)-(f) discrimination legs)
#   tests/unit/tools/test_pok_fold_original_scenario_tester.py  (the tester-owned round-2 ORIGINAL SCENARIO legs: RED/GREEN/NEVER)
#   tests/unit/tools/test_pok_fold_byte_for_byte_tester.py  (the tester-owned round-3 DISCRIMINATING byte-for-byte legs: BB-A/BB-B/BB-C)
#   tests/unit/tools/test_pok_fold_craft_cycle3_tester.py  (the tester-owned cycle-3 craft legs: A7 service+tool, A1, A4)
#
# CONTRACT (house shape — mirrors test/packs/pok_gate_prompt_mutations_scratch_unit_test.sh)
#   - Dual-layer timeout: the caller wraps this script in `timeout 300`;
#     the script wraps pytest in `timeout 280` (command-level) and pytest
#     itself runs with `--timeout=180` (per-test, thread method).
#   - Serial + deterministic: NO xdist (`-n` forbidden), `-p no:xdist`.
#   - PER-VARIABLE env scrub (a `POSTGRES_*` glob is a SILENT NO-OP in bash
#     — bash does not glob env-var names in `env -u`).
#   - FAKE_HOME: HOME is a mktemp dir (never the operator's live HOME).
#   - ENSEMBLE_PYTEST_SCRATCH_ROOT under a mktemp dir (the repo conftest
#     pins pytest's basetemp under it — the worktree stays clean).
#   - ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 AND ENSEMBLE_RAM_GUARD=0
#     pinned EXPLICITLY (a daemon-child shell's default sweeps would kill
#     live processes; no daemon boot happens here anyway).
#   - PYTHONDONTWRITEBYTECODE=1 on the child; `-p no:cacheprovider`.
#   - Repo addopts KEPT (the marker filter) — NO `-o addopts=` override.
#   - `-s` so the module's session fixture prints its
#     `[IMPORT-PROOF] daemon=<realpath>` line into THIS pack's output.
#   - Worktree isolation: the shared venv's editable `.pth` points at a DEAD
#     worktree, so `cd <worktree>` + `PYTHONPATH=<worktree>` are the only
#     reasons `daemon` resolves inside THIS tree. The tester module asserts
#     that in every leg (fail loud with AssertionError) and prints the proof
#     line; this wrapper ALSO refuses to run when the resolution is foreign.
#   - VACUOUS-VERDICT GUARD: zero passed tests or no summary line = FAIL.
#   - The TIMEOUT verdict (exit 124) is checked BEFORE the vacuous guard.
#   - `set -u` only (no `-e`): the pytest exit code is read from
#     `PIPESTATUS[0]` immediately after the `tee` pipeline — errexit-safe.
#   - Output: header, pytest body, `RESULT: PASS|FAIL|TIMEOUT`.
#   - Exit: 0 PASS / 1 FAIL / 124 TIMEOUT.
#
# NOTE (bash parsing — READ BEFORE EDITING): NO comment may sit INSIDE a
#   backslash-continued command. A `#` line inside `env \` TERMINATES the
#   command — the `timeout 280 env …` prefix then has NO command to run and
#   `env` PRINTS THE ENTIRE ENVIRONMENT (live credentials included) — and the
#   pytest invocation after the comment runs as a SEPARATE command with NO
#   scrub and NO inner timeout. Every NOTE in this file stays OUTSIDE the
#   continuations; `tests/shell_continuation_scan.py` pins it.
# =============================================================================
set -u

PACK_NAME="pok_fold_lossless_unit_test"

echo "=== Test Pack: ${PACK_NAME} ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (cannot cd to ${PROJECT_DIR})"; exit 1; }

# ── the python (absolute shared venv; the worktree has no .venv) ─────────
SHARED_PYTHON="/home/nea/ensemble-src/.venv/bin/python"
if [ -x "$PROJECT_DIR/.venv/bin/python" ]; then
  PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"
elif [ -x "$SHARED_PYTHON" ]; then
  PYTHON_BIN="$SHARED_PYTHON"
else
  echo "FATAL: no usable python (looked for $PROJECT_DIR/.venv/bin/python and $SHARED_PYTHON)" >&2
  echo "RESULT: FAIL"
  exit 1
fi

UNIT_FILES=(
  tests/unit/tools/test_pok_gate_tool_unit.py
  tests/unit/tools/test_slim_docstrings_pok.py
  tests/unit/services/test_pok_service_unit.py
  tests/unit/tools/test_pok_fold_lossless_tester.py
  tests/unit/tools/test_pok_fold_original_scenario_tester.py
  tests/unit/tools/test_pok_fold_byte_for_byte_tester.py
  tests/unit/tools/test_pok_fold_craft_cycle3_tester.py
)

for f in "${UNIT_FILES[@]}"; do
  if [ ! -f "$f" ]; then
    echo "FATAL: required module missing: $f" >&2
    echo "RESULT: FAIL"
    exit 1
  fi
done

# ── the per-variable env scrub (never a POSTGRES_* glob) ─────────────────
SCRUB=(
  -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_USER -u POSTGRES_PASSWORD
  -u POSTGRES_DB -u DATABASE_URL
)

FAKE_HOME="$(mktemp -d)"
SCRATCH_ROOT="$(mktemp -d)"

# ── the worktree import proof (the pack's own pre-flight) ────────────────
PROOF="$("$PYTHON_BIN" -c 'import daemon, os; print(os.path.realpath(daemon.__file__))' 2>/dev/null)"
if [ -z "$PROOF" ]; then
  echo "FATAL: 'import daemon' failed under $PYTHON_BIN with cwd=$PROJECT_DIR" >&2
  echo "RESULT: FAIL (import proof)"
  exit 1
fi
case "$PROOF" in
  "$PROJECT_DIR"/*)
    echo "[IMPORT-PROOF] daemon=$PROOF"
    ;;
  *)
    echo "FATAL: daemon resolved OUTSIDE this worktree: $PROOF (expected under $PROJECT_DIR/)" >&2
    echo "RESULT: FAIL (import proof)"
    exit 1
    ;;
esac

# NOTE: this comment block sits OUTSIDE the `env \` continuation below on
#   purpose — see the header NOTE. Nothing may be inserted between the
#   `timeout 280 env \` line and the pytest invocation.
OUT="$(mktemp)"
START_TS="$(date +%s)"
timeout 280 env \
  "${SCRUB[@]}" \
  HOME="$FAKE_HOME" \
  PYTHONPATH="$PROJECT_DIR" \
  ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH_ROOT" \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_RAM_GUARD=0 \
  PYTHONDONTWRITEBYTECODE=1 \
  "$PYTHON_BIN" -m pytest \
    -q \
    -p no:cacheprovider \
    -p no:xdist \
    --timeout=180 \
    --tb=short \
    -rA \
    -s \
    --color=no \
    "${UNIT_FILES[@]}" 2>&1 | tee "$OUT"
PYTEST_EXIT="${PIPESTATUS[0]}"
ELAPSED_S=$(( $(date +%s) - START_TS ))

# ── the VACUOUS-VERDICT GUARD (after the TIMEOUT check) ──────────────────
SUMMARY="$(grep -E '[0-9]+ (passed|failed|error|skipped|deselected)' "$OUT" | tail -1)"
PASSED="$(printf '%s\n' "$SUMMARY" | grep -oE '[0-9]+ passed' | head -1 | grep -oE '^[0-9]+')"
rm -f "$OUT"

if [ "$PYTEST_EXIT" -eq 124 ]; then
  echo
  echo "RESULT: TIMEOUT (elapsed ${ELAPSED_S}s)"
  exit 124
fi

if [ -z "$SUMMARY" ]; then
  echo
  echo "RESULT: FAIL (VACUOUS — pytest produced NO summary: the suite did not run)"
  exit 1
fi
if [ -z "$PASSED" ] || [ "$PASSED" -eq 0 ]; then
  echo
  echo "RESULT: FAIL (VACUOUS — zero tests passed: '${SUMMARY}')"
  exit 1
fi
echo "SUMMARY: ${SUMMARY} (elapsed ${ELAPSED_S}s)"

case "$PYTEST_EXIT" in
  0)
    echo "RESULT: PASS"
    exit 0
    ;;
  124)
    echo "RESULT: TIMEOUT"
    exit 124
    ;;
  *)
    echo "RESULT: FAIL (pytest exit=$PYTEST_EXIT)"
    exit 1
    ;;
esac
