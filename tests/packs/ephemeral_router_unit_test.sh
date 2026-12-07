#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# ephemeral_router_unit_test.sh — ephemeral-split lane pack (Phase 6, T6.1)
#
# WHAT IT RUNS: the classification router + manifest overlay + doc parity + the FS write sites
#
# GATE FILES:
#   tests/unit/services/test_ephemeral_router.py
#   tests/unit/services/test_ephemeral_manifest_overlay.py
#   tests/unit/test_ephemeral_default_manifest_doc_parity.py
#   tests/unit/tools/test_ephemeral_router_write_sites.py
#
# USAGE:
#   cd <worktree> && timeout 300 env PYTHON_BIN=<canonical-venv>/bin/python bash tests/packs/ephemeral_router_unit_test.sh
#
# A worktree has no .venv of its own, so PYTHON_BIN is REQUIRED there (this
# tree happens to carry a .venv — the fallback chain covers it). The repo
# root is located from THIS FILE's own location — no worktree path hardcoded.
#
# FENCES (house rules):
#   HERMETIC — the gates are unit tests over tmp fixtures (the gitignore-proof
#   legs read the REAL tree read-only: git status/ls-files/check-ignore only).
#   Dual-layer timeout (the outer pack timeout per the USAGE line + the inner
#   pytest budget of 240s below; pyproject's per-item 30 s cap stays in
#   force). PYTHONDONTWRITEBYTECODE=1. Postgres env vars are scrubbed and the
#   pytest scratch root is pointed at a fresh mktemp dir on every run.
# ---------------------------------------------------------------------------
set -euo pipefail
set -o pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
TREE="$(cd -P "$REPO_ROOT" && pwd)"
cd "$TREE"

echo "=== Test Pack: ephemeral_router_unit_test ==="

# -- the interpreter --------------------------------------------------------
PY="${PYTHON_BIN:-$TREE/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  CANONICAL="/home/nea/ensemble-src/.venv/bin/python"
  if [ -x "$CANONICAL" ]; then
    PY="$CANONICAL"
  else
    echo "RESULT: FAIL — interpreter not found: $PY (set PYTHON_BIN=<canonical-venv>/bin/python)"
    exit 1
  fi
fi
export PYTHONDONTWRITEBYTECODE=1

echo "[pack-fence] tree=$TREE"
echo "[pack-fence] interpreter=$PY"

GATES="tests/unit/services/test_ephemeral_router.py tests/unit/services/test_ephemeral_manifest_overlay.py tests/unit/test_ephemeral_default_manifest_doc_parity.py tests/unit/tools/test_ephemeral_router_write_sites.py"
for g in $GATES; do
  if [ ! -f "$TREE/$g" ]; then
    echo "FAIL: gate target missing: $g (the gate module is NOT in this tree)"
    echo "RESULT: FAIL"
    exit 1
  fi
done

echo "[pack-fence] node census: $(timeout 120 "$PY" -m pytest $GATES --collect-only -q -p no:cacheprovider 2>/dev/null | tail -n 1)"

if timeout 240 env -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_URL -u DATABASE_URL \
    ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" \
    "$PY" -m pytest $GATES --tb=short -q -rs -p no:cacheprovider; then
  echo "RESULT: PASS"
  exit 0
else
  EXIT_CODE=$?
  if [ "$EXIT_CODE" -eq 124 ]; then
    echo "RESULT: TIMEOUT"
    exit 124
  fi
  echo "RESULT: FAIL"
  exit 1
fi
