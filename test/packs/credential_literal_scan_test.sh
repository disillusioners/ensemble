#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# credential_literal_scan_test.sh
#
# The REGRESSION GATE for the credential-literal sweep: it proves that no
# credential literal sits in a PASSWORD position anywhere in the tracked
# tree.
#
# WHAT IT RUNS:
#   tests/unit/test_credential_literal_scan.py
#     - the tree-wide positional scan (the dev password literal must have
#       ZERO hits in a credential position; database-name and prose
#       positions are NOT failures)
#     - the PINNED known-credential digest check (a password-position value
#       whose SHA-256 matches a pinned digest REDs the gate)
#     - the controls: a synthetic offender MUST be reported (the gate can
#       RED), the S1 / S2 / S3 password shapes MUST be detected, the
#       scheme-less `user:TOKEN@host` shape MUST be reported as a PASSWORD
#       position (while the bare `TOKEN@host` stays a NAME), the
#       PINNED-digest check MUST harvest the S1 / S2 positional shapes
#       and all NINE enumerated shapes through the real scan_tree() path,
#       with a negative proving the widened admission invents nothing, and
#       the sqlite-file-path and bare-name-at-host false-positive guards
#       MUST stay GREEN
#     - the census of what the verdict measured (tracked file count)
#
# USAGE:
#   bash test/packs/credential_literal_scan_test.sh
#   PYTHON_BIN=<canonical-venv>/bin/python bash test/packs/credential_literal_scan_test.sh
#
# The repo root is located from THIS FILE's own location — no worktree path
# is hardcoded. A worktree has no .venv, so PYTHON_BIN is honoured and the
# canonical interpreter is the fallback.
#
# FENCES (house rules):
#   HERMETIC — read-only over the tree it runs from: no live DB, no prod
#   contact, no daemon, no network, no env reads of the live secret source.
#   The gate pins the SHA-256 of a known-leaked credential, never the
#   credential itself. Dual-layer timeouts (the per-leg `timeout` wrapper
#   plus the outer pack timeout). No credential literal appears contiguously
#   in this script.
# ---------------------------------------------------------------------------
set -euo pipefail
set -o pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
TREE="$(cd -P "$REPO_ROOT" && pwd)"
cd "$TREE"

echo "=== Test Pack: credential_literal_scan_test ==="

# ── the interpreter ────────────────────────────────────────────────────────
PY="${PYTHON_BIN:-$TREE/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  # A worktree has no .venv of its own — fall back to the canonical
  # interpreter on this host.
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

# ephemeral-split UPDATE (Phase 6 T6.1): the gate now ALSO runs the
# module-parity file — the sweep IMPORTS the daemon classifier
# daemon/services/credential_literal_scan.py (one truth, M8 API) and
# tests/unit/test_credential_literal_scan_module.py pins that parity.
# The outer `timeout 900` documented override in PACKS.md is KEPT.
GATES="tests/unit/test_credential_literal_scan.py tests/unit/test_credential_literal_scan_module.py"
for g in $GATES; do
  if [ ! -f "$TREE/$g" ]; then
    echo "FAIL: gate target missing: $g (the scan-gate module is NOT in this tree)"
    echo "RESULT: FAIL"
    exit 1
  fi
done

echo "[pack-fence] node census: $(timeout 120 "$PY" -m pytest $GATES --collect-only -q -p no:cacheprovider 2>/dev/null | grep -E "collected|no tests ran" | tail -n 1)"

# The gate walks the whole tracked tree twice — it needs a longer budget than
# the repo-wide 30s ini pin.
# I4: the pre-merge (TRACKED) leg runs every credential test EXCEPT the
# ephemeral census (the second leg — its own registered pack).  This keeps the
# pre-merge gate under the 300 s house cap.
if timeout 300 "$PY" -m pytest $GATES \
      --override-ini="addopts=" --timeout=290 -q -p no:cacheprovider \
      -k "not test_scanned_population_census_is_visible"; then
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
