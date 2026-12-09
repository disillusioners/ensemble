#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# credential_literal_scan_ephemeral_test.sh — the EPHEMERAL leg (I4).
#
# WHAT IT RUNS: the ephemeral-enumeration census test (the second leg) —
# `tests/unit/test_credential_literal_scan.py::
# TestGate1NoCredentialLiteralInAPasswordPosition::
# test_scanned_population_census_is_visible` — which asserts that the
# ephemeral enumeration (the rglob under .ephemeral/) RAN and reports the
# separate census counters.  This is the SECOND leg of the credential
# gate; it is registered SEPARATELY from the pre-merge (tracked-files)
# leg so the 300 s house cap is enforced on each leg independently.
#
# USAGE:
#   bash test/packs/credential_literal_scan_ephemeral_test.sh
#   PYTHON_BIN=<canonical-venv>/bin/python bash test/packs/credential_literal_scan_ephemeral_test.sh
# ---------------------------------------------------------------------------
set -euo pipefail
set -o pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
TREE="$(cd -P "$REPO_ROOT" && pwd)"
cd "$TREE"

echo "=== Test Pack: credential_literal_scan_ephemeral_test ==="

PY="${PYTHON_BIN:-$TREE/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  CANONICAL="/home/nea/ensemble-src/.venv/bin/python"
  if [ -x "$CANONICAL" ]; then
    PY="$CANONICAL"
  else
    echo "RESULT: FAIL — interpreter not found: $PY"
    exit 1
  fi
fi
export PYTHONDONTWRITEBYTECODE=1

echo "[pack-fence] tree=$TREE"
echo "[pack-fence] interpreter=$PY"

GATES="tests/unit/test_credential_literal_scan.py"
for g in $GATES; do
  if [ ! -f "$TREE/$g" ]; then
    echo "FAIL: gate target missing: $g"
    echo "RESULT: FAIL"; exit 1
  fi
done

if timeout 300 env PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" \
    "$PY" -m pytest $GATES --override-ini="addopts=" --timeout=290 -q -p no:cacheprovider \
    -k "test_scanned_population_census_is_visible"; then
  echo "RESULT: PASS"
  exit 0
else
  EXIT_CODE=$?
  if [ "$EXIT_CODE" -eq 124 ]; then echo "RESULT: TIMEOUT"; exit 124; fi
  echo "RESULT: FAIL"; exit 1
fi
