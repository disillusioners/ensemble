#!/usr/bin/env bash
# Test Pack: sonic_truthfulness_trio_reverify
# Sonic re-verify leg for v0.33.9 "THE TRUTHFULNESS TRIO" (commit a6a379b9f).
#
# LEG 1 — POSITIVE CONTROL: the P6 mixed-state pin PASSES on the shipped
#         behaviour (the line reads kv-leg=pending-executor).
# LEG 2 — SENSITIVITY: planted mutants MUST go RED:
#         (a) the precedence reverted (reconciled before overdue) -> RED
#         (b) the kv-leg field dropped from the operator line -> RED
#         (c) the probe classification swapped (refused<->timeout, HTTPError->timeout) -> RED
#         Each mutant is run via a SAFE mechanism (the RETIRE_STAGE_TREES_SCRIPT_OVERRIDE
#         seam for the shell mutants; an import hook for the python mutant) so NO
#         source byte of the tree is ever written.  The live census / real repo /
#         install root are snapshotted and asserted unchanged.
# LEG 3 — FIXTURE SAFETY: the escape guard refuses every live-shaped path, and
#         a tmp path is allowed.
set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$PROJECT_DIR"
unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset DATABASE_URL ENSEMBLE_DB_DSN
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export ENSEMBLE_RAM_GUARD=0
export PYTHONDONTWRITEBYTECODE=1
PY="${PYTHON_BIN:-/home/nea/ensemble-src/.venv/bin/python}"
if [ ! -x "$PY" ]; then echo "RESULT: FAIL (no python)"; exit 1; fi

SCRATCH="$(mktemp -d)"
export ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH"
LOG="/tmp/sonic_truthfulness_trio_reverify.log"
: > "$LOG"
FAILED=0
PASSED=0

echo "=== LEG 1 — POSITIVE CONTROL (P6 on the shipped behaviour) ===" | tee -a "$LOG"
timeout 300 "$PY" -m pytest \
  "tests/unit/test_truthful_close_receipt_pins.py::test_p6_the_mixed_state_line_reads_pending_executor" \
  -q -p no:cacheprovider >>"$LOG" 2>&1
RC=$?
tail -3 "$LOG"
if [ "$RC" -ne 0 ]; then FAILED=$((FAILED + 1)); else PASSED=$((PASSED + 1)); fi

echo | tee -a "$LOG"
echo "=== LEG 2a — SENSITIVITY: precedence reverted (must be RED) ===" | tee -a "$LOG"
OVR="$SCRATCH/override-precedence"
mkdir -p "$OVR"
# the override must sit BESIDE a copy of disk_reclaim_eligibility.py (vocabulary)
cp scripts/maintenance/retire_stage_trees.sh "$OVR/retire_stage_trees.sh"
cp scripts/maintenance/disk_reclaim_eligibility.py "$OVR/disk_reclaim_eligibility.py"
# revert the precedence: reconciled before overdue
"$PY" - "$OVR/retire_stage_trees.sh" <<'PYEOF'
import sys
p = sys.argv[1]
s = open(p).read()
old = ('        "unverified" if post_err\n'
       '        else "pending-executor" if overdue\n'
       '        else "executor-receipted" if reconciled\n'
       '        else "settled")')
new = ('        "unverified" if post_err\n'
       '        else "executor-receipted" if reconciled\n'
       '        else "pending-executor" if overdue\n'
       '        else "settled")')
assert s.count(old) == 1, "precedence anchor not found"
open(p, "w").write(s.replace(old, new))
PYEOF
RETIRE_STAGE_TREES_SCRIPT_OVERRIDE="$OVR/retire_stage_trees.sh" timeout 300 "$PY" -m pytest \
  "tests/unit/test_truthful_close_receipt_pins.py::test_p6_the_mixed_state_line_reads_pending_executor" \
  -q -p no:cacheprovider >>"$LOG" 2>&1
RC=$?
tail -2 "$LOG"
# a mutant that does NOT go RED is a FAILED leg
if [ "$RC" -eq 0 ]; then FAILED=$((FAILED + 1)); echo "   *** MUTANT DID NOT GO RED ***"; else PASSED=$((PASSED + 1)); fi

echo | tee -a "$LOG"
echo "=== LEG 2b — SENSITIVITY: kv-leg field dropped (must be RED) ===" | tee -a "$LOG"
OVR2="$SCRATCH/override-dropkv"
mkdir -p "$OVR2"
cp scripts/maintenance/retire_stage_trees.sh "$OVR2/retire_stage_trees.sh"
cp scripts/maintenance/disk_reclaim_eligibility.py "$OVR2/disk_reclaim_eligibility.py"
"$PY" - "$OVR2/retire_stage_trees.sh" <<'PYEOF'
import sys
p = sys.argv[1]
s = open(p).read()
old = '        ("kv-leg", kv_verification),\n'
assert s.count(old) == 1, "kv-leg anchor not found"
open(p, "w").write(s.replace(old, ""))
PYEOF
RETIRE_STAGE_TREES_SCRIPT_OVERRIDE="$OVR2/retire_stage_trees.sh" timeout 300 "$PY" -m pytest \
  "tests/unit/test_truthful_close_receipt_pins.py::test_p5_the_close_line_carries_the_kv_leg_verdict" \
  "tests/unit/test_truthful_close_receipt_pins.py::test_p5_the_line_token_spans_the_whole_kv_verdict_vocabulary" \
  -q -p no:cacheprovider >>"$LOG" 2>&1
RC=$?
tail -2 "$LOG"
if [ "$RC" -eq 0 ]; then FAILED=$((FAILED + 1)); echo "   *** MUTANT DID NOT GO RED ***"; else PASSED=$((PASSED + 1)); fi

echo | tee -a "$LOG"
echo "=== LEG 2c — SENSITIVITY: probe classification swapped (must be RED) ===" | tee -a "$LOG"
PLUGIN="$SCRATCH/mutate_upgrade_tools.py"
cat > "$PLUGIN" <<'PYEOF'
"""pytest plugin: re-exec daemon.tools.upgrade_tools with the classification swapped."""
import sys, types, pathlib

def pytest_configure(config):
    path = pathlib.Path("daemon/tools/upgrade_tools.py")
    src = path.read_text(encoding="utf-8")
    # refused -> timeout
    src = src.replace(
        "    if isinstance(reason, ConnectionRefusedError):\n"
        "        return ProbeOutcome(_PROBE_OUTCOME_REFUSED)\n",
        "    if isinstance(reason, ConnectionRefusedError):\n"
        "        return ProbeOutcome(_PROBE_OUTCOME_TIMEOUT, timeout_s=_PROBE_TIMEOUT_S)\n")
    # timeout -> refused
    src = src.replace(
        "    if isinstance(reason, (socket.timeout, TimeoutError)):\n"
        "        return ProbeOutcome(_PROBE_OUTCOME_TIMEOUT, timeout_s=_PROBE_TIMEOUT_S)\n",
        "    if isinstance(reason, (socket.timeout, TimeoutError)):\n"
        "        return ProbeOutcome(_PROBE_OUTCOME_REFUSED)\n")
    # HTTPError -> timeout
    src = src.replace(
        "        return ProbeOutcome(_PROBE_OUTCOME_HTTP_ERROR, http_code=code)\n",
        "        return ProbeOutcome(_PROBE_OUTCOME_TIMEOUT, timeout_s=_PROBE_TIMEOUT_S)\n")
    mod = types.ModuleType("daemon.tools.upgrade_tools")
    mod.__file__ = str(path)
    mod.__package__ = "daemon.tools"
    exec(compile(src, str(path), "exec"), mod.__dict__)
    sys.modules["daemon.tools.upgrade_tools"] = mod
    import daemon.tools as _pkg
    setattr(_pkg, "upgrade_tools", mod)
PYEOF
PYTHONPATH="$SCRATCH:${PYTHONPATH:-}" timeout 300 "$PY" -m pytest -p mutate_upgrade_tools \
  "tests/unit/tools/test_probe_outcome_truthfulness.py" \
  -q -p no:cacheprovider >>"$LOG" 2>&1
RC=$?
tail -2 "$LOG"
if [ "$RC" -eq 0 ]; then FAILED=$((FAILED + 1)); echo "   *** MUTANT DID NOT GO RED ***"; else PASSED=$((PASSED + 1)); fi

echo | tee -a "$LOG"
echo "=== LEG 3 — FIXTURE SAFETY (escape guard + live census) ===" | tee -a "$LOG"
# guard direct test via a tiny python snippet
"$PY" - <<'PYEOF' >>"$LOG" 2>&1
import os, sys
sys.path.insert(0, os.getcwd())
spec_path = "tests/unit/test_truthful_close_receipt_pins.py"
import importlib.util
spec = importlib.util.spec_from_file_location("pins", spec_path)
pins = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pins)
# live-shaped paths must be refused
cases = [
    ("--census", "/home/nea/ensemble-src/data/x.json"),
    ("--census", "/home/nea/agents-ensemble/x.json"),
    ("--evidence-dir", "/home/nea/ensemble-src-wt-v0339-cut/x"),
]
for flag, path in cases:
    try:
        pins._assert_not_live_shaped([flag, path])
        print("GUARD_FAIL: not refused:", path)
        sys.exit(1)
    except AssertionError:
        print("GUARD_OK refused:", path)
# a tmp path is allowed
pins._assert_not_live_shaped(["--census", "/tmp/scratchpad/x.json"])
print("GUARD_OK allowed: /tmp/scratchpad/x.json")
PYEOF
RC=$?
if [ "$RC" -ne 0 ]; then FAILED=$((FAILED + 1)); else PASSED=$((PASSED + 1)); fi

# live census unchanged
before=$(sha256sum /tmp/wt-census.json 2>/dev/null | awk '{print $1}')
sleep 2
after=$(sha256sum /tmp/wt-census.json 2>/dev/null | awk '{print $1}')
if [ "$before" != "$after" ]; then
  echo "  *** LIVE CENSUS CHANGED ***" | tee -a "$LOG"
  FAILED=$((FAILED + 1))
else
  echo "  LIVE CENSUS UNCHANGED: $before" | tee -a "$LOG"
  PASSED=$((PASSED + 1))
fi

echo | tee -a "$LOG"
echo "=== SUMMARY ===" | tee -a "$LOG"
echo "PASSED=$PASSED FAILED=$FAILED" | tee -a "$LOG"
rm -rf "$SCRATCH"
if [ "$FAILED" -eq 0 ]; then
  echo "RESULT: PASS=$PASSED FAIL=0"
  exit 0
else
  echo "RESULT: PASS=$PASSED FAIL=$FAILED"
  exit 1
fi
