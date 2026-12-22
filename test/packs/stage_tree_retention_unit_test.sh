#!/usr/bin/env bash
# Test Pack: stage_tree_retention — the retention runner's DECLARATION census
#             (stage-tree-retention commission, 2026-12-22; registered by the
#              DEVELOPER lane as a THIN WRAPPER — zero test logic lives here;
#              the assertions are owned by the suites named below).
#
# Runs:
#   1. tests/unit/scripts/maintenance/test_stage_tree_retention.py (pytest)
#      — module A's unit suite for scripts/maintenance/stage_tree_retention.py.
#      If that file is absent from the tree under test the leg FAILS with a
#      clear "NOT PRESENT" line — it never passes vacuously.
#   2. the declaration + lifecycle-docs suites (pytest):
#      tests/unit/test_executor_family_declarations.py
#      tests/unit/test_disk_executor_family_declaration.py
#      tests/unit/test_stage_tree_lifecycle_docs.py
#   3. the BUILD-TIME anti-drift census:
#      bash scripts/upgrade/executor_family.sh --working-tree-census "$WT"
#      — rc 0 AND empty output. The scripts/maintenance/ census is STRICT with
#      NO non-shipped allow-list: an undeclared file there refuses EVERY
#      release staged from this tree.
#
# Fences: no PG, no live DB, no live install paths, no network; the census leg
# is READ-ONLY over the tree under test (it never writes, never stages).
# Every leg is explicitly bounded (long-tool advisory: stdin redirected,
# timeout per leg).
set -uo pipefail

unset SSL_CERT_FILE
unset SSL_CERT_DIR

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
WT="$PROJECT_DIR"

# The venv: the canonical checkout carries one, a scratch worktree does not
# (it is gitignored and lives in the canonical checkout). READ-ONLY use of the
# main checkout's .venv; overridable so the independent tester lane can point
# at its own. Nothing is linked, written or removed.
PY_BIN="python"
if [ -x "$PROJECT_DIR/.venv/bin/python" ]; then
  PY_BIN="$PROJECT_DIR/.venv/bin/python"
elif [ -x "${SHARED_VENV:-/home/nea/ensemble-src/.venv}/bin/python" ]; then
  PATH="${SHARED_VENV:-/home/nea/ensemble-src/.venv}/bin:$PATH"
  export PATH
  PY_BIN="python"
elif command -v python3 >/dev/null 2>&1; then
  PY_BIN="python3"
  echo "note: no shared .venv found — falling back to $PY_BIN on PATH"
fi

echo "=== Test Pack: stage_tree_retention ==="
echo "tree under test: $PROJECT_DIR"
echo "interpreter: $($PY_BIN --version 2>&1)"

cd "$PROJECT_DIR"

RC=0

echo "--- leg 1: tests/unit/scripts/maintenance/test_stage_tree_retention.py ---"
if [ ! -f tests/unit/scripts/maintenance/test_stage_tree_retention.py ]; then
  echo "NOT PRESENT: tests/unit/scripts/maintenance/test_stage_tree_retention.py is absent from the tree under test"
  RC=1
else
  timeout 300s "$PY_BIN" -m pytest \
    tests/unit/scripts/maintenance/test_stage_tree_retention.py \
    -q -p no:randomly --tb=short < /dev/null 2>&1
  LEG1=$?
  if [ $LEG1 -eq 124 ]; then
    echo "RESULT: TIMEOUT (leg 1)"
    exit 124
  elif [ $LEG1 -ne 0 ]; then
    RC=1
  fi
fi

echo "--- leg 2: the declaration + lifecycle-docs suites ---"
timeout 600s "$PY_BIN" -m pytest \
  tests/unit/test_executor_family_declarations.py \
  tests/unit/test_disk_executor_family_declaration.py \
  tests/unit/test_stage_tree_lifecycle_docs.py \
  -q -p no:randomly --tb=short < /dev/null 2>&1
LEG2=$?
if [ $LEG2 -eq 124 ]; then
  echo "RESULT: TIMEOUT (leg 2)"
  exit 124
elif [ $LEG2 -ne 0 ]; then
  RC=1
fi

echo "--- leg 3: the build-time working-tree census (anti-drift) ---"
CENSUS_OUT="$(timeout 300s bash scripts/upgrade/executor_family.sh --working-tree-census "$WT" 2>&1)"
LEG3=$?
if [ $LEG3 -eq 124 ]; then
  echo "RESULT: TIMEOUT (leg 3)"
  exit 124
elif [ $LEG3 -ne 0 ]; then
  RC=1
fi
if [ -n "$CENSUS_OUT" ]; then
  echo "the census printed output (expected EMPTY):"
  printf '%s\n' "$CENSUS_OUT"
  RC=1
else
  echo "the census printed NO offending path (expected)"
fi

if [ $RC -eq 0 ]; then
  echo "RESULT: PASS"
  exit 0
else
  echo "RESULT: FAIL"
  exit 1
fi
