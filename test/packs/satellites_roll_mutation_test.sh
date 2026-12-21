#!/usr/bin/env bash
# test/packs/satellites_roll_mutation_test.sh
#
# Pack:    satellites_roll_mutation_test
# Type:    mutation
# Limit:   5 minutes internal (caller wraps timeout 300)
#
# Proves the roll-silent-exit fix is LOAD-BEARING: each mutation is applied to
# an OVERLAY COPY of daemon/ under /tmp (never the worktree), the pin runs with
# cwd=overlay so the overlay's daemon shadows the worktree's, and the pin must
# turn RED. Restoring the clean overlay must turn it GREEN again.
#
#   M1  restore the silent lost-race return (no emitter: no log, no row)
#   M2  swallow a raising query_state_fn and treat the unknown collider as a
#       benign peer  (silent END)
#   M3  remove the done-callback registration in api.py
#   M4  retry cap ignored (backoff never exhausts / never returns None)
#
# Prints `MUTATION <id>: RED (rc=N)` / `MUTATION <id>: GREEN` lines.
#
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)" || { echo "RESULT: FAIL"; exit 1; }

PY="${SATELLITES_TEST_PYTHON:-/home/nea/ensemble-src/.venv/bin/python}"
MUT="/tmp/satellites-roll-mut-$$"
PIN_SRC="$ROOT/test/packs/satellites_roll_mutation_pin.py"
EVID="${SATELLITES_MUTATION_EVIDENCE:-/tmp/satellites-roll-mutation-evidence-$$}"
mkdir -p "$MUT" "$EVID" || { echo "RESULT: FAIL"; exit 1; }
trap 'rm -rf "$MUT"' EXIT

restore_overlay() {
  rm -rf "$MUT/daemon"
  cp -r "$ROOT/daemon" "$MUT/daemon"
  cp "$PIN_SRC" "$MUT/satellites_roll_mutation_pin.py"
}

run_pin() {
  # runs INSIDE the overlay so the overlay daemon shadows the worktree's
  ( cd "$MUT" && PYTHONPATH="$MUT" "$PY" -m pytest satellites_roll_mutation_pin.py -q -p no:cacheprovider 2>&1 )
  return $?
}

expect_red() {
  local mid="$1" log="$EVID/M${1}.red.log"
  local out rc
  out="$(run_pin)"; rc=$?
  printf '%s\n' "$out" > "$log"
  if [ "$rc" -eq 0 ]; then
    echo "MUTATION $mid: FAIL (expected RED, got GREEN)"
    return 1
  fi
  echo "MUTATION $mid: RED (rc=$rc)"
  printf '%s\n' "$out" | grep -E "^FAILED" | sed 's/^/  /'
  return 0
}

expect_green() {
  local mid="$1" log="$EVID/M${1}.green.log"
  local out rc
  out="$(run_pin)"; rc=$?
  printf '%s\n' "$out" > "$log"
  if [ "$rc" -ne 0 ]; then
    echo "MUTATION $mid: FAIL (restore not GREEN, rc=$rc)"
    printf '%s\n' "$out" | tail -5
    return 1
  fi
  echo "MUTATION $mid: GREEN"
  return 0
}

FAIL=0
restore_overlay
expect_green BASELINE || FAIL=1

# ── M1: silent lost-race return ────────────────────────────────────────────
restore_overlay
python3 - "$MUT/daemon/satellites/ensure.py" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = '''            await auditor.finish(
                OUTCOME_STARTED_LOST_RACE,
                to_thread=deps.to_thread,
                deployment=deployment,
                probe_outcome=probe_detail,
                detail=detail,
                alarm=alarm,
                fire_alarm=False,
            )
            return _CollisionOutcome(False, OUTCOME_STARTED_LOST_RACE, detail)'''
new = '''            # MUTATION M1: silent return, no emitter (no log, no row)
            return _CollisionOutcome(False, OUTCOME_STARTED_LOST_RACE, detail)'''
assert old in s, "M1 anchor missing"
open(p, "w").write(s.replace(old, new, 1))
PY
expect_red 1 || FAIL=1
restore_overlay
expect_green 1 || FAIL=1

# ── M2: raising query_state_fn swallowed -> silent END ────────────────────
restore_overlay
python3 - "$MUT/daemon/satellites/ensure.py" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = '''    except Exception as exc:  # noqa: BLE001 — surface the failure
        return None, f"{type(exc).__name__}: {exc}"'''
new = '''    except Exception:  # noqa: BLE001 - MUTATION M2: swallow the query failure
        return None, None'''
assert old in s, "M2 anchor missing"
s = s.replace(old, new, 1)
old2 = '''    if state is None or _get(state, "error") is not None:
        detail["reason"] = "state-unavailable-or-error"
        return False, detail'''
new2 = '''    if state is None or _get(state, "error") is not None:
        # MUTATION M2: unknown collider treated as a benign peer
        return True, {"reason": "mutated-peer"}'''
assert old2 in s, "M2 anchor2 missing"
s = s.replace(old2, new2, 1)
open(p, "w").write(s)
PY
expect_red 2 || FAIL=1
restore_overlay
expect_green 2 || FAIL=1

# ── M3: done-callback removed ──────────────────────────────────────────────
restore_overlay
python3 - "$MUT/daemon/api.py" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = "        _sat_task.add_done_callback("
new = "        # MUTATION M3: done-callback registration removed\n        if False: _sat_task.add_done_callback("
assert old in s, "M3 anchor missing"
open(p, "w").write(s.replace(old, new, 1))
PY
expect_red 3 || FAIL=1
restore_overlay
expect_green 3 || FAIL=1

# ── M4: retry cap ignored (unbounded) ──────────────────────────────────────
restore_overlay
python3 - "$MUT/daemon/satellites/ensure.py" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = '''        if attempt >= int(roll_retry.max_attempts):
            break
        wait = backoff.grant()'''
new = '''        # MUTATION M4: the attempt cap is ignored (backoff budget still bounds)
        wait = backoff.grant()'''
assert old in s, "M4 anchor missing"
open(p, "w").write(s.replace(old, new, 1))
PY
expect_red 4 || FAIL=1
restore_overlay
expect_green 4 || FAIL=1

echo "EVIDENCE: $EVID"
if [ "$FAIL" -eq 0 ]; then
  echo "RESULT: PASS"
  exit 0
fi
echo "RESULT: FAIL"
exit 1