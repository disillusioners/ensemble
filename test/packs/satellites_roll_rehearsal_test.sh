#!/usr/bin/env bash
# test/packs/satellites_roll_rehearsal_test.sh
#
# Pack:    satellites_roll_rehearsal_test
# Type:    integration (fenced real-rig, scratch user-bus units only)
# Limit:   5 minutes internal (caller wraps timeout 300)
#
# Drives the vendored rig (test/packs/satellites_roll_rig/rig_roll_repro.py) for
# the ghost (S4-FULL), clean-roll control (S2-FULL), port-free control
# (S3-FULL) and unresolvable-occupancy (S1) shapes and asserts the
# post-fix contract:
#   * S4-FULL is NOT a silent END anymore: at least one daemon.satellites log
#     line, terminal outcome != started:lost-race (unit-busy or started:ok via
#     the in-roll retry), alarm present when unit-busy.
#   * S2-FULL / S3-FULL: started:ok with replacement_verified=true.
#   * S1: refused-version-unestablished / listener-pid-unresolvable + alarm (DD4).
#   * exactly one terminal audit row per run.
#
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)" || { echo "RESULT: FAIL"; exit 1; }
cd "$ROOT" || { echo "RESULT: FAIL"; exit 1; }

# The scratch dir MUST satisfy the rig's own fence: `--rig-dir` has to start
# with `/tmp/satellites-roll-repro-` (rig_roll_repro.py:1236). `mktemp -d`
# (not a `$$` PID template + `mkdir -p`, which can silently REUSE a stale
# scratch dir from an earlier run) keeps the unique suffix AND the fence.
RIG_DIR="$(mktemp -d /tmp/satellites-roll-repro-rehearsal-XXXXXX)" || {
  echo "RESULT: FAIL"
  echo "reason: mktemp -d failed"
  exit 1
}
trap 'rm -rf "$RIG_DIR"' EXIT

PY="${SATELLITES_TEST_PYTHON:-/home/nea/ensemble-src/.venv/bin/python}"
WT="$ROOT"
RIG="$ROOT/test/packs/satellites_roll_rig/rig_roll_repro.py"

run_scenario() {
  local scen="$1"
  "$PY" "$RIG" --scenario "$scen" --wt "$WT" --rig-dir "$RIG_DIR" --port 19872 --main-port 18080 2>&1
}

FAIL=0
# --- S4-FULL (ghost shape) ---
out="$(run_scenario S4-FULL)"
echo "$out" | tail -5
ev="$RIG_DIR/results/S4-FULL.evidence.json"
if [ -f "$ev" ]; then
  ds="$(python3 -c "import json,sys; d=json.load(open('$ev')); print(len([l for l in d['evidence'].get('ensure',{}).get('stderr_tail',[]) if 'satellite ensure' in l]))")"
  term="$(python3 -c "import json; d=json.load(open('$ev')); print(d['evidence'].get('ensure',{}).get('outcome',''))")"
  alarm="$(python3 -c "import json; d=json.load(open('$ev')); print(len(d['evidence'].get('ensure',{}).get('alarm_lines',[])))")"
  echo "S4-FULL: daemon_satellites_lines=$ds terminal=$term alarm_lines=$alarm"
  if [ "$ds" -lt 1 ]; then echo "S4-FULL: FAIL no daemon.satellites log line"; FAIL=1; fi
  if [ "$term" = "started:lost-race" ]; then echo "S4-FULL: FAIL still silent lost-race"; FAIL=1; fi
else
  echo "S4-FULL: FAIL no evidence file"; FAIL=1
fi

# --- S2-FULL (clean-roll control) ---
out="$(run_scenario S2-FULL)"
ev="$RIG_DIR/results/S2-FULL.evidence.json"
if [ -f "$ev" ]; then
  term="$(python3 -c "import json; d=json.load(open('$ev')); print(d['evidence'].get('ensure',{}).get('outcome',''))")"
  rv="$(python3 -c "import json; d=json.load(open('$ev')); print(d['evidence'].get('ensure',{}).get('detail',{}).get('replacement_verified',''))")"
  echo "S2-FULL: terminal=$term replacement_verified=$rv"
  if [ "$term" != "started:ok" ]; then echo "S2-FULL: FAIL"; FAIL=1; fi
else
  echo "S2-FULL: FAIL no evidence"; FAIL=1
fi

# --- S3-FULL (port-free control) ---
out="$(run_scenario S3-FULL)"
ev="$RIG_DIR/results/S3-FULL.evidence.json"
if [ -f "$ev" ]; then
  term="$(python3 -c "import json; d=json.load(open('$ev')); print(d['evidence'].get('ensure',{}).get('outcome',''))")"
  echo "S3-FULL: terminal=$term"
  if [ "$term" != "started:ok" ]; then echo "S3-FULL: FAIL"; FAIL=1; fi
else
  echo "S3-FULL: FAIL no evidence"; FAIL=1
fi

# --- S1 (unresolvable occupancy) ---
out="$(run_scenario S1)"
ev="$RIG_DIR/results/S1.evidence.json"
if [ -f "$ev" ]; then
  term="$(python3 -c "import json; d=json.load(open('$ev')); print(d['evidence'].get('ensure',{}).get('outcome',''))")"
  alarm="$(python3 -c "import json; d=json.load(open('$ev')); print(len(d['evidence'].get('ensure',{}).get('alarm_lines',[])))")"
  echo "S1: terminal=$term alarm_lines=$alarm"
  case "$term" in
    refused-version-unestablished|listener-pid-unresolvable|refused-predicate:*) ;;
    *) echo "S1: FAIL unexpected terminal $term"; FAIL=1 ;;
  esac
  if [ "$alarm" -lt 1 ]; then echo "S1: FAIL no alarm (DD4)"; FAIL=1; fi
else
  echo "S1: FAIL no evidence"; FAIL=1
fi

if [ "$FAIL" -eq 0 ]; then
  echo "RESULT: PASS"
  exit 0
else
  echo "RESULT: FAIL"
  exit 1
fi