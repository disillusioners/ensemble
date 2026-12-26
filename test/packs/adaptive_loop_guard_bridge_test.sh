#!/usr/bin/env bash
# Test Pack: adaptive_loop_guard_bridge
# Scope: mechanical guard for adaptive team plan->review loop, incl. the
# report-vs-recorded-state bridge (F1/F10).
#   - tests/unit/test_adaptive_loop_guard.py (guard + bridge pins)
#   - shipped evidence cross-check: loop-rerun.md excerpt vs
#     loop-terminal-state-recorded.json must AGREE.
set -u
cd "$(dirname "$0")/../.."

if [ -x /home/nea/ensemble-src/.venv/bin/python ]; then PY=/home/nea/ensemble-src/.venv/bin/python; elif [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi
OUT="$(mktemp)"
set -o pipefail

{
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" "$PY" -m pytest \
    tests/unit/test_adaptive_loop_guard.py -q -p no:cacheprovider
} 2>&1 | tee "$OUT"
RC=${PIPESTATUS[0]}

# Shipped evidence cross-check (hermetic: read-only inputs).
PYTHONPATH="$PWD" "$PY" - <<'PY'
import importlib, sys
from pathlib import Path
sys.path.insert(0, ".")
m = importlib.import_module("daemon.services.adaptive_loop_guard")
report = Path(".agents/shared/planning/sonic-team/adaptive-team/loop-rerun.md").read_text()
state = Path(".agents/shared/planning/sonic-team/adaptive-team/loop-terminal-state-recorded.json")
d = m.evaluate_report_against_state(report, state)
assert d.well_formed is True, d.errors
assert d.may_proceed is True, d.errors
assert d.errors == [], d.errors
print("SHIPPED-EVIDENCE-CROSS-CHECK: AGREE")
PY
RC2=$?
if [ "$RC2" -ne 0 ]; then RC=1; fi

SUMMARY="$(grep -E '[0-9]+ (passed|failed|error|skipped|deselected)' "$OUT" | tail -1)"
rm -f "$OUT"
if [ -n "$SUMMARY" ]; then echo "SUMMARY: $SUMMARY"; fi
if [ "$RC" -eq 0 ]; then
  echo "RESULT: PASS"
  exit 0
else
  echo "RESULT: FAIL"
  exit 1
fi
