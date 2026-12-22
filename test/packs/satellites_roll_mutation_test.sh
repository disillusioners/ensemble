#!/usr/bin/env bash
# test/packs/satellites_roll_mutation_test.sh
#
# Pack:    satellites_roll_mutation_test
# Type:    mutation
# Limit:   no internal timeout — the caller MUST wrap `timeout 420`;
#          MEASURED 2026-12-22 at the final tree: 172 s (11 legs: M1–M4,
#          M20–M22, M28, M29, M30; RESULT: PASS, rc 0); the pack has NO
#          internal timeout, so a too-tight caller cap turns a slow run into
#          a false red.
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
#   M20 drop the emitter's outcome LOG LINE (G1's LOG half — the audit row
#       survives, the log line does not)
#   M21 drop the DD6 UNIT half of the `started:ok` gate on the ROLL path
#       (the roll trusts the release half alone)
#   M22 restore the "an absent `replacement_verified` key IS a proof" default
#   M28 revert the ROLL-path `no-occupant` loudness (level back to the global
#       INFO class + no alarm)            => P1 (approver iteration 002) RED
#   M29 make the ROLL path's `port-still-occupied` stay QUIET (the cold path
#       still alarms)                     => P2 (same outcome ⇒ same alarm set) RED
#   M30 drop the two runtime-READ `occupant-*` tails from the CLOSED refusal
#       vocabulary                        => P3 (vocabulary closure) RED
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
  # The M28/M29/M30 legs run the IN-TREE unit pins (tests/unit/satellites/
  # test_ensure.py + test_refusals.py) against the overlay, so the overlay
  # needs just those files + the three empty __init__.py (the tests/ tree is
  # 76 MB; the same justification as the monitor pins pack).
  rm -rf "$MUT/tests"
  mkdir -p "$MUT/tests/unit/satellites"
  cp "$ROOT/tests/__init__.py" "$MUT/tests/__init__.py"
  cp "$ROOT/tests/unit/__init__.py" "$MUT/tests/unit/__init__.py"
  cp "$ROOT/tests/unit/satellites/__init__.py" "$MUT/tests/unit/satellites/__init__.py"
  cp "$ROOT/tests/unit/satellites/test_ensure.py" "$MUT/tests/unit/satellites/test_ensure.py"
  cp "$ROOT/tests/unit/satellites/test_refusals.py" "$MUT/tests/unit/satellites/test_refusals.py"
}

run_pin() {
  # runs INSIDE the overlay so the overlay daemon shadows the worktree's
  ( cd "$MUT" && PYTHONPATH="$MUT" "$PY" -m pytest satellites_roll_mutation_pin.py -q -p no:cacheprovider 2>&1 )
  return $?
}

run_pin_file() {
  # run ONE pin file INSIDE the overlay (the rest of the args are extra
  # pytest args, e.g. a -k filter). The overlay's daemon shadows the
  # worktree's; --asyncio-mode=auto because the in-tree pins are async.
  local pin="$1"
  shift
  ( cd "$MUT" && PYTHONPATH="$MUT" "$PY" -m pytest "$pin" -q -p no:cacheprovider --asyncio-mode=auto "$@" 2>&1 )
  return $?
}

expect_red_file() {
  # expect_red_file <mid> <pin_file> [extra pytest args...]
  # The RED run stops at the FIRST failure (-x): the proof is the non-zero rc.
  # A filter that matches nothing is refused loudly — it is not a RED.
  local mid="$1" log="$EVID/M${1}.red.txt"
  local pin="$2"
  shift 2
  local out rc
  out="$(run_pin_file "$pin" -x "$@")"; rc=$?
  printf '%s\n' "$out" > "$log"
  if [ "$rc" -eq 0 ]; then
    echo "MUTATION $mid: FAIL (expected RED, got GREEN)"
    return 1
  fi
  if ! printf '%s\n' "$out" | grep -qE "[0-9]+ (passed|failed|error)"; then
    echo "MUTATION $mid: FAIL (the pin run collected NO test — a filter that matches nothing is not a RED)"
    printf '%s\n' "$out" | tail -5
    return 1
  fi
  echo "MUTATION $mid: RED (rc=$rc)"
  printf '%s\n' "$out" | grep -E "^FAILED" | sed 's/^/  /'
  return 0
}

expect_green_file() {
  # expect_green_file <mid> <pin_file> [extra pytest args...]
  local mid="$1" log="$EVID/M${1}.green.txt"
  local pin="$2"
  shift 2
  local out rc
  out="$(run_pin_file "$pin" "$@")"; rc=$?
  printf '%s\n' "$out" > "$log"
  if [ "$rc" -ne 0 ]; then
    echo "MUTATION $mid: FAIL (restore not GREEN, rc=$rc)"
    printf '%s\n' "$out" | tail -5
    return 1
  fi
  echo "MUTATION $mid: GREEN"
  return 0
}

expect_red() {
  local mid="$1" log="$EVID/M${1}.red.txt"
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
  local mid="$1" log="$EVID/M${1}.green.txt"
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

# ── M20: the emitter's outcome LOG LINE dropped (G1's LOG half) ────────────
restore_overlay
python3 - "$MUT/daemon/satellites/ensure.py" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = '''        try:
            logger.log(
                resolved_level,
                "satellite ensure outcome=%s detail=%s",
                outcome,
                _json(payload),
            )
        except Exception:  # pragma: no cover — logging never breaks the ensure
            pass'''
new = '''        # MUTATION M20: the outcome LOG LINE is dropped (the audit row stays)
        pass'''
assert old in s, "M20 anchor missing"
open(p, "w").write(s.replace(old, new, 1))
PY
expect_red 20 || FAIL=1
restore_overlay
expect_green 20 || FAIL=1

# ── M21: the DD6 unit half dropped on the roll path ───────────────────────
restore_overlay
python3 - "$MUT/daemon/satellites/ensure.py" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = '''                verified = unit_ok and replacement_verified'''
new = '''                # MUTATION M21: the DD6 UNIT half is dropped — the roll trusts
                # the release half alone
                verified = replacement_verified'''
assert old in s, "M21 anchor missing"
open(p, "w").write(s.replace(old, new, 1))
PY
expect_red 21 || FAIL=1
restore_overlay
expect_green 21 || FAIL=1

# ── M22: an absent replacement_verified key read as a PROOF ───────────────
restore_overlay
python3 - "$MUT/daemon/satellites/ensure.py" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = '''                replacement_verified = bool(extra.get("replacement_verified", False))'''
new = '''                # MUTATION M22: an absent replacement_verified key is read as a
                # PROOF (the old default)
                replacement_verified = bool(extra.get("replacement_verified", True))'''
assert old in s, "M22 anchor missing"
open(p, "w").write(s.replace(old, new, 1))
PY
expect_red 22 || FAIL=1
restore_overlay
expect_green 22 || FAIL=1

# ── M28: the ROLL-path `no-occupant` loudness reverted ─────────────────────
# (P1 — approver iteration 002, blocker 1). The fix makes the roll-path
# `no-occupant` a LOUD down-leaving refusal (ERROR-or-worse + alarm + summary).
# Reverting the level override AND the alarm decision must turn P1 RED.
restore_overlay
python3 - "$MUT/daemon/satellites/ensure.py" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = '''    if roll_path and term_outcome == OUTCOME_NO_OCCUPANT:
        return logging.ERROR
    return None'''
new = '''    # MUTATION M28: the roll-path level override is dropped — `no-occupant`
    # falls back to the global INFO class on BOTH paths
    return None'''
assert old in s, "M28 anchor (level) missing"
s = s.replace(old, new, 1)
old2 = '''    if term_outcome == OUTCOME_NO_OCCUPANT:
        return bool(roll_path)
    return term_outcome in _LADDER_ALARM_OUTCOMES'''
new2 = '''    # MUTATION M28: the roll-path `no-occupant` never alarms
    return term_outcome in _LADDER_ALARM_OUTCOMES'''
assert old2 in s, "M28 anchor (alarm) missing"
open(p, "w").write(s.replace(old2, new2, 1))
PY
expect_red_file 28 tests/unit/satellites/test_ensure.py -k "roll_path_no_occupant" || FAIL=1
restore_overlay
expect_green_file 28 tests/unit/satellites/test_ensure.py -k "roll_path_no_occupant" || FAIL=1

# ── M29: the ROLL path's `port-still-occupied` stays QUIET ─────────────────
# (P2 — approver iteration 002, blocker 2). The fix shares the alarm decision
# between the two paths. Restoring the OLD shape (the roll path quiet while
# the cold path still alarms) must break the equality pin.
restore_overlay
python3 - "$MUT/daemon/satellites/ensure.py" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = '''    if term_outcome == OUTCOME_NO_OCCUPANT:
        return bool(roll_path)
    return term_outcome in _LADDER_ALARM_OUTCOMES'''
new = '''    if term_outcome == OUTCOME_NO_OCCUPANT:
        return bool(roll_path)
    # MUTATION M29: the ROLL path's port-still-occupied stays QUIET (the old
    # blocker-2 shape — the cold path still alarms, the roll path does not)
    return term_outcome in _LADDER_ALARM_OUTCOMES and not roll_path'''
assert old in s, "M29 anchor missing"
open(p, "w").write(s.replace(old, new, 1))
PY
expect_red_file 29 tests/unit/satellites/test_ensure.py -k "roll_path_port_still_occupied" || FAIL=1
restore_overlay
expect_green_file 29 tests/unit/satellites/test_ensure.py -k "roll_path_port_still_occupied" || FAIL=1

# ── M30: the two runtime-READ `occupant-*` tails dropped ───────────────────
# (P3 — approver iteration 002, blocker 3). The closed refusal vocabulary must
# cover the ensure module's own occupancy emit sites; removing the two tails
# must break the code-derived closure pin.
restore_overlay
python3 - "$MUT/daemon/satellites/refusals.py" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
old = '''    # The CALLER's two runtime-READ refusals (ensure.py's occupancy read).
    "occupant-tables-unreadable",
    "occupant-unresolvable",
)'''
new = '''    # MUTATION M30: the two runtime-READ occupant-* tails are dropped
)'''
assert old in s, "M30 anchor missing"
open(p, "w").write(s.replace(old, new, 1))
PY
expect_red_file 30 tests/unit/satellites/test_refusals.py -k "vocabulary" || FAIL=1
restore_overlay
expect_green_file 30 tests/unit/satellites/test_refusals.py -k "vocabulary" || FAIL=1

echo "EVIDENCE: $EVID"
if [ "$FAIL" -eq 0 ]; then
  echo "RESULT: PASS"
  exit 0
fi
echo "RESULT: FAIL"
exit 1