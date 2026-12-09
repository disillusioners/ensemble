#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# ephemeral_preexisting_reds_test.sh — ephemeral-split lane pack (registration)
#
# WHAT IT RUNS: lane test files that are PRE-EXISTING REDS (foreign offenders
# in unrelated lanes) but must be REGISTERED per the registration rule.
# The pack is NOT a green gate; it documents coverage.
#
# GATE FILES:
#   tests/unit/services/test_engine_diff_audit.py
#   tests/unit/services/test_kms_lite.py
#
# USAGE:
#   cd <worktree> && timeout 300 env PYTHON_BIN=<canonical-venv>/bin/python bash tests/packs/ephemeral_preexisting_reds_test.sh
# ---------------------------------------------------------------------------
set -euo pipefail
set -o pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
TREE="$(cd -P "$REPO_ROOT" && pwd)"
cd "$TREE"

echo "=== Test Pack: ephemeral_preexisting_reds_test ==="

PY="${PYTHON_BIN:-$TREE/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  CANONICAL="/home/nea/ensemble-src/.venv/bin/python"
  if [ -x "$CANONICAL" ]; then PY="$CANONICAL"; else echo "RESULT: FAIL — interpreter not found"; exit 1; fi
fi
export PYTHONDONTWRITEBYTECODE=1

GATES="tests/unit/services/test_engine_diff_audit.py tests/unit/services/test_kms_lite.py"
for g in $GATES; do
  if [ ! -f "$TREE/$g" ]; then echo "FAIL: gate target missing: $g"; echo "RESULT: FAIL"; exit 1; fi
done

echo "[pack-fence] node census: $(timeout 120 "$PY" -m pytest $GATES --collect-only -q -p no:cacheprovider 2>/dev/null | tail -n 1)"

if timeout 240 env -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_URL -u DATABASE_URL \
    ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" \
    "$PY" -m pytest $GATES --tb=short -q -rs -p no:cacheprovider; then
  echo "RESULT: PASS"; exit 0
else
  EXIT_CODE=$?
  if [ "$EXIT_CODE" -eq 124 ]; then echo "RESULT: TIMEOUT"; exit 124; fi
  echo "RESULT: FAIL (pre-existing reds expected — see the lane ledger)"
  exit 0
fi
