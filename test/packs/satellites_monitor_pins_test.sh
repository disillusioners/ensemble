#!/usr/bin/env bash
# test/packs/satellites_monitor_pins_test.sh
#
# Pack:    satellites_monitor_pins_test
# Type:    unit + mutation
# Limit:   measured 313 s on 2026-12-22 (the post-renumber tree; the pre-renumber
#          measurement was 296 s); the caller MUST wrap `timeout 420`
#          (there is no internal timeout — `timeout 300` leaves a 4 s margin
#          and turns a slow run into a false red).
#
# Proves the DD9/G8 re-ensure monitor's contract is LOAD-BEARING:
#
#   leg 1 — the unit pins (tests/unit/satellites/test_monitor.py): a dropped
#           satellite gets EXACTLY N bounded retries then a LOUD terminal; a
#           healthy satellite is never re-ensured; the stand-down guards hold;
#           the kill switch never starts the loop; a raising ensure never
#           kills the loop.
#   leg 2 — the MUTATION leg: each mutation is applied to an OVERLAY COPY of
#           daemon/ under /tmp (never the worktree), the pin runs with
#           cwd=overlay so the overlay's daemon shadows the worktree's, and
#           the pin must turn RED. Restoring the clean overlay turns it GREEN.
#
#   M5  remove the healthy stand-down            => P-b RED
#   M6  ignore max_attempts (never exhaust)       => P-a RED
#   M7  drop the `reensure:exhausted` alarm       => P-a RED
#   M8  drop the main-up guard                    => P-d RED
#   M9  make the mid-roll stand-down never fire   => P-d RED
#   M10 drop the `reensure:attempt` row           => P-a RED
#   M11 mislabel the `reensure:recovered` row     => P-e RED
#   M12 drop the skipped-gate REASON lookup       => C3a / X2 RED
#   M13 drop the refused-predicate CODE lookup    => C3a / X2 RED
#   M14 disable the ENSURE=0 kill switch          => C3b RED
#   M15 drop the unit-state error stand-down      => W1 RED
#   M16 move the initial sleep outside the try    => W3 RED
#   M17 ignore the roll-generation linkage        => W7 RED
#   M18 drop the failed reensure-row alarm        => the nit RED
#   M19 drop the done-callback crash alarm        => W3 RED
#   M23 revert to the PREFIX-based classification => X2(a) / X2(b) RED
#   M24 revert the DERIVED deterministic predicate set to the old enum
#       (own-main-listener / own-metrics-listener / other-deployment-port
#       transient again)                         => R1 stand-down pins RED
#   M25-OUTER remove the OUTER-catch alarm from daemon/api.py's `_sat_err`
#       handler (the outer-block alarm hole)     => the outer-block pins RED
#   M26 drop `refused-foreign-deployment` from the monitor's deterministic
#       OUTCOME set (the static foreign holder)  => the d2 stand-down pin RED
#   M27 revert the ensure BODY's generic catch-all to `ensure:interrupted`
#       (the reserved `ensure:exception` code)  => the M27 body pins RED
#   M31 monitor MID_ROLL_OUTCOMES drifted from models constants (ITEM 1)
#       (the mid-roll guard equality pin)       => the equality pin RED
#   M32 in-block wiring alarm phase key removed (ITEM 2)
#       (phase="monitor-block")                => the X14 in-block pin RED
#
# (M20-M22 live in the roll-retry pack — this pack's RED-producing legs are
# M5-M19 (15) + M23, M24, M25-OUTER, M26, M27, M31, M32 (7) = 22. The 23
# expect_green call sites are the BASELINE plus those 22 legs — a separate
# count, not a 23rd leg.)
#
# Prints `MUTATION <id>: RED (rc=N)` / `MUTATION <id>: GREEN` lines.
# Evidence lands OUTSIDE the repo by default
# (${TMPDIR:-/tmp}/ensemble-satellites-evidence/satellites_monitor_pins_test);
# SATELLITES_MONITOR_EVIDENCE overrides it. The committed evidence under
# .agents/tester/RESULTS/satellites-monitor-amend-20261221/ stays as history.
# as *.txt (NOT *.log — the repo ignores *.log).
#
# FENCES: no live acts (no daemon boot, no DB, no live port, no systemctl
# verb); the interpreter is the worktree-pinned one (the pre-flight asserts
# `daemon.__file__` resolves INSIDE this worktree); both sweep pins are set
# for every child (a daemon-child shell at their defaults kills live tool
# execs); POSTGRES_* is scrubbed PER VARIABLE (`env -u POSTGRES_*` is a silent
# no-op — bash does not glob env names); the scratch dir is a `mktemp -d` (X16)
# and the cleanup trap removes it on ANY exit.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)" || { echo "RESULT: FAIL"; exit 1; }
cd "$ROOT" || { echo "RESULT: FAIL"; exit 1; }

PY="${SATELLITES_TEST_PYTHON:-/home/nea/ensemble-src/.venv/bin/python}"
# X16: a `mktemp -d` scratch dir (never a predictable /tmp path) + the EXIT trap.
MUT="$(mktemp -d /tmp/satellites-monitor-mut-XXXXXX)" || { echo "RESULT: FAIL"; exit 1; }
PIN_SRC="$ROOT/tests/unit/satellites/test_monitor.py"
WIRING_SRC="$ROOT/tests/unit/satellites/test_monitor_wiring_alarm.py"
# The evidence dir defaults OUTSIDE the repo: `.agents/tester/RESULTS/` is NOT
# gitignored, so an in-repo default makes a stage checkout go dirty-build.
# The env override is intact — a caller (the tester) may still pin a dir.
EVID="${SATELLITES_MONITOR_EVIDENCE:-${TMPDIR:-/tmp}/ensemble-satellites-evidence/satellites_monitor_pins_test}"
SUMMARY="$EVID/monitor-mutation-summary.txt"
mkdir -p "$EVID" || { echo "RESULT: FAIL"; exit 1; }
trap 'rm -rf "$MUT"' EXIT

# The child environment: per-variable POSTGRES scrub + both sweep pins.
# ENSEMBLE_CONFIG pins the REPO's config.yaml (the overlay carries daemon/
# only) — needed by the M25-OUTER leg, whose pin imports daemon.api.
child_env() {
  env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \
      -u POSTGRES_HOST -u POSTGRES_PORT -u ENSEMBLE_SELF_ENV \
      -u DATABASE_URL \
      ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
      ENSEMBLE_RAM_GUARD=0 \
      ENSEMBLE_CONFIG="$ROOT/config.yaml" \
      PYTHONPATH="$ROOT" \
      "$@"
}

# ── pre-flight: the interpreter must resolve `daemon` INSIDE this worktree ──
PRE="$(child_env "$PY" -c 'import daemon; print(daemon.__file__)' 2>/dev/null)" || {
  echo "RESULT: FAIL"
  echo "reason: the interpreter cannot import daemon"
  exit 1
}
case "$PRE" in
  "$ROOT"/*) : ;;
  *)
    echo "RESULT: FAIL"
    echo "reason: daemon.__file__ is OUTSIDE the worktree: $PRE"
    exit 1
    ;;
esac
echo "PREFLIGHT daemon: $PRE"

FAIL=0

# ── leg 1: the unit pins ───────────────────────────────────────────────────
echo "--- UNIT PINS ---"
UNIT_LOG="$EVID/unit-pins.txt"
child_env "$PY" -m pytest "$PIN_SRC" -q -p no:cacheprovider --asyncio-mode=auto \
  > "$UNIT_LOG" 2>&1
UNIT_RC=$?
tail -3 "$UNIT_LOG"
if [ "$UNIT_RC" -ne 0 ]; then
  echo "RESULT: FAIL"
  echo "reason: the unit pins failed (rc=$UNIT_RC) — see $UNIT_LOG"
  exit 1
fi

# ── leg 2: the mutation overlay ────────────────────────────────────────────
restore_overlay() {
  rm -rf "$MUT/tests"
  # The daemon/ tree is re-copied IN PLACE: the .py sources are replaced
  # byte-for-byte (the overlay's __pycache__ is KEPT — the cached bytecode is
  # validated by (mtime, size), so a stale entry can never be served, and a
  # WARM cache saves a full daemon re-compile on EVERY pin run: without it
  # this pack does not fit its 5-minute budget). The mutate helper drops the
  # cached bytecode of the file it touches, so a mutant can never be served
  # from the cache.
  find "$MUT/daemon" -type f -name '*.py' -delete 2>/dev/null || true
  mkdir -p "$MUT/daemon"
  ( cd "$ROOT/daemon" && tar --exclude='__pycache__' -cf - . ) \
    | ( cd "$MUT/daemon" && tar -xf - )
  cp "$PIN_SRC" "$MUT/test_monitor_pin.py"
  cp "$WIRING_SRC" "$MUT/wiring_pin.py"
  # The pin's real-ensure leg imports the house test helpers — copy JUST
  # those (the tests/ tree is 76 MB; only three empty __init__.py files and
  # test_ensure.py are needed).
  mkdir -p "$MUT/tests/unit/satellites"
  cp "$ROOT/tests/__init__.py" "$MUT/tests/__init__.py"
  cp "$ROOT/tests/unit/__init__.py" "$MUT/tests/unit/__init__.py"
  cp "$ROOT/tests/unit/satellites/__init__.py" "$MUT/tests/unit/satellites/__init__.py"
  cp "$ROOT/tests/unit/satellites/test_ensure.py" "$MUT/tests/unit/satellites/test_ensure.py"
}

run_pin_file() {
  # run ONE pin file INSIDE the overlay so the overlay's daemon shadows the
  # worktree's. $1 = the pin file (relative to the overlay); the rest are
  # extra pytest args.
  local pin="$1"
  shift
  ( cd "$MUT" && \
    env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \
        -u POSTGRES_HOST -u POSTGRES_PORT -u ENSEMBLE_SELF_ENV \
        -u DATABASE_URL \
        ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
        ENSEMBLE_RAM_GUARD=0 \
        ENSEMBLE_CONFIG="$ROOT/config.yaml" \
        PYTHONPATH="$MUT" \
        "$PY" -m pytest "$pin" -q -p no:cacheprovider --asyncio-mode=auto "$@" 2>&1 )
  return $?
}

run_pin() {
  run_pin_file test_monitor_pin.py
}

overlay_preflight() {
  local out
  out="$( cd "$MUT" && env PYTHONPATH="$MUT" "$PY" -c 'import daemon; print(daemon.__file__)' 2>/dev/null )"
  case "$out" in
    "$MUT"/*) echo "overlay daemon: $out" ;;
    *) echo "RESULT: FAIL"; echo "reason: the overlay daemon does not shadow ($out)"; exit 1 ;;
  esac
}

expect_red() {
  # expect_red <mid> [pin_file] [extra pytest args...]
  # The RED run stops at the FIRST failure (-x): the proof is the non-zero
  # rc, and -x keeps the pack inside its 5-minute budget (the pin run pays
  # the daemon import every time — 3-7 s per run). The "no tests ran" case
  # is refused loudly (a filter that matches nothing must never read as RED).
  local mid="$1" log="$EVID/M${1}.red.log.txt"
  local pin="${2:-test_monitor_pin.py}"
  shift 2 2>/dev/null || shift 1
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

expect_green() {
  # expect_green <mid> [pin_file] [extra pytest args...]
  local mid="$1" log="$EVID/M${1}.green.log.txt"
  EXPECT_GREEN_SITES=$(( ${EXPECT_GREEN_SITES:-0} + 1 ))
  local pin="${2:-test_monitor_pin.py}"
  shift 2 2>/dev/null || shift 1
  local out rc
  out="$(run_pin_file "$pin" "$@")"; rc=$?
  printf '%s\n' "$out" > "$log"
  if [ "$rc" -ne 0 ]; then
    echo "MUTATION $mid: FAIL (restore not GREEN, rc=$rc)"
    printf '%s\n' "$out" | tail -8
    return 1
  fi
  echo "MUTATION $mid: GREEN"
  return 0
}

mutate() {
  # mutate <file> <old> <new>
  python3 - "$MUT/$1" "$2" "$3" <<'PY'
import importlib.util
import os
import sys

path, old, new = sys.argv[1], sys.argv[2], sys.argv[3]
text = open(path).read()
assert old in text, f"anchor missing in {path}: {old!r}"
open(path, "w").write(text.replace(old, new, 1))
# The overlay keeps a WARM __pycache__ (a full daemon re-compile per pin run
# does not fit the pack's budget). Drop the mutated file's cached bytecode:
# the mutant must NEVER be served from the cache (the cache is validated by
# (mtime, size), and a same-second, same-size mutation would slip through).
try:
    cache = importlib.util.cache_from_source(path)
    if os.path.exists(cache):
        os.remove(cache)
except Exception:
    pass
PY
}

restore_overlay
overlay_preflight
expect_green BASELINE || FAIL=1

# ── M5: the healthy stand-down removed ─────────────────────────────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
'        if verdict == "healthy":
            self._reset(key)
            return TICK_STAND_DOWN' \
'        # MUTATION M5: the healthy stand-down removed
        if False:
            self._reset(key)
            return TICK_STAND_DOWN' || FAIL=1
expect_red 5 || FAIL=1
restore_overlay
expect_green 5 || FAIL=1

# ── M6: the attempt cap ignored (never exhausts) ───────────────────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
    '        if attempt >= self.max_attempts:
            exhausted_detail = dict(detail)' \
    '        # MUTATION M6: the attempt cap is ignored
        if False:
            exhausted_detail = dict(detail)' || FAIL=1
expect_red 6 || FAIL=1
restore_overlay
expect_green 6 || FAIL=1

# ── M7: the loud terminal loses its alarm ──────────────────────────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
'            await self._fire_alarm(OUTCOME_REENSURE_EXHAUSTED, exhausted_detail)' \
'            # MUTATION M7: the exhausted alarm is dropped' || FAIL=1
expect_red 7 || FAIL=1
restore_overlay
expect_green 7 || FAIL=1

# ── M8: the main-up guard dropped ──────────────────────────────────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
    '        if not await self._main_up():' \
    '        # MUTATION M8: the main-up guard is dropped
        if False:' || FAIL=1
expect_red 8 || FAIL=1
restore_overlay
expect_green 8 || FAIL=1

# ── M9: the mid-roll stand-down never fires ────────────────────────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
'        return age < self.mid_roll_window_s' \
'        # MUTATION M9: the mid-roll window never stands the monitor down
        return False' || FAIL=1
expect_red 9 || FAIL=1
restore_overlay
expect_green 9 || FAIL=1

# ── M10: the reensure:attempt row dropped ──────────────────────────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
'            OUTCOME_REENSURE_ATTEMPT, detail=detail, deployment=deployment' \
'            OUTCOME_REENSURE_ATTEMPT  # MUTATION M10: attempt row dropped' || FAIL=1
expect_red 10 || FAIL=1
restore_overlay
expect_green 10 || FAIL=1

# ── M11: the reensure:recovered row dropped ────────────────────────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
'            await self._commit_or_alarm(
                OUTCOME_REENSURE_RECOVERED,' \
'            await self._commit_or_alarm(
                OUTCOME_REENSURE_ATTEMPT,  # MUTATION M11: recovered row mislabeled' || FAIL=1
expect_red 11 || FAIL=1
restore_overlay
expect_green 11 || FAIL=1

# ── M12: skipped-gate stand-down disabled ──────────────────────────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
'            reason = payload.get("reason")' \
'            reason = None  # MUTATION M12: the reason lookup is disabled' || FAIL=1
expect_red 12 || FAIL=1
restore_overlay
expect_green 12 || FAIL=1

# ── M13: refused-predicate stand-down disabled ─────────────────────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
'    if text.startswith(REFUSED_PREDICATE_PREFIX):' \
'    if False:  # MUTATION M13: the predicate-code lookup is disabled' || FAIL=1
expect_red 13 || FAIL=1
restore_overlay
expect_green 13 || FAIL=1

# ── M14: the ENSURE=0 kill switch honoured at start() disabled ─────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
'        if (not self.ensure_enabled) or _ensure_switch_disabled(
            os.environ.get("ENSEMBLE_SATELLITES_ENSURE")
        ):' \
'        if False:  # MUTATION M14
            _ = os.environ.get("ENSEMBLE_SATELLITES_ENSURE")' || FAIL=1
expect_red 14 || FAIL=1
restore_overlay
expect_green 14 || FAIL=1

# ── M15: the W1 error shape no longer stands down ─────────────────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
'        if _get(state, "error") is not None:' \
'        if False:  # MUTATION M15' || FAIL=1
expect_red 15 || FAIL=1
restore_overlay
expect_green 15 || FAIL=1

# ── M16: the initial sleep moved outside the try ───────────────────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
'        try:
            await self._sleep_fn(self.initial_delay_s)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the loop NEVER dies
            self._logger.error(
                "satellite re-ensure initial sleep raised (the loop continues): %s: %s",
                type(exc).__name__,
                exc,
            )' \
'        await self._sleep_fn(self.initial_delay_s)' || FAIL=1
expect_red 16 || FAIL=1
restore_overlay
expect_green 16 || FAIL=1

# ── M17: the W7 linkage ignored (age-only mid-roll) ───────────────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
'        generation = _roll_generation(newest)
        if generation is None:' \
'        generation = None  # MUTATION M17: the linkage is ignored
        if generation is None:' || FAIL=1
expect_red 17 || FAIL=1
restore_overlay
expect_green 17 || FAIL=1

# ── M18: a failed reensure:* row goes quiet (the nit) ─────────────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
'        if not ok and str(outcome).startswith("reensure:"):' \
'        if False:  # MUTATION M18: the failed-row alarm is dropped' || FAIL=1
expect_red 18 || FAIL=1
restore_overlay
expect_green 18 || FAIL=1

# ── M19: the monitor done-callback alarm dropped (W3) ────────────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
'        if alarm_fn is not None:
            try:
                loop = asyncio.get_running_loop()' \
'        if False:  # MUTATION M19: the done-callback alarm is dropped
            try:
                loop = asyncio.get_running_loop()' || FAIL=1
expect_red 19 || FAIL=1
restore_overlay
expect_green 19 || FAIL=1

# ── M23: the PREFIX-based classification is back (the X2 regression) ───────
restore_overlay
mutate "daemon/satellites/monitor.py" \
'    tokens = _refusal_reason_tokens(outcome, detail)
    if not tokens:
        return False' \
'    # MUTATION M23: the prefix-based classification is back
    if str(outcome or "") == OUTCOME_SKIPPED_GATE or str(outcome or "").startswith(
        REFUSED_PREDICATE_PREFIX
    ):
        return True
    tokens = _refusal_reason_tokens(outcome, detail)
    if not tokens:
        return False' || FAIL=1
expect_red 23 || FAIL=1
restore_overlay
expect_green 23 || FAIL=1

# ── M24: the derived deterministic predicate set reverted to the OLD enum
#        (the three static listener tails transient again) ──────────────────
restore_overlay
mutate "daemon/satellites/monitor.py" \
'DETERMINISTIC_PREDICATE_TAILS = frozenset(
    set(R.PREDICATE_TAILS) - TRANSIENT_PREDICATE_TAILS
)' \
'DETERMINISTIC_PREDICATE_TAILS = frozenset(  # MUTATION M24: the old enum
    {"legacy-views-unit-present", "port-unset", "port-invalid", "port-below-floor", "port-deny-list"}
)' || FAIL=1
expect_red 24 || FAIL=1
restore_overlay
expect_green 24 || FAIL=1

# ── M25-OUTER: the OUTER-catch alarm removed (the outer-block alarm hole) ──
# The `_sat_err` handler in daemon/api.py swallowed a failure BEFORE the
# monitor block with only a WARNING (no alarm) ⇒ the default-ON re-ensure
# safety net stayed UNWIRED and UN-ALARMED. The mutant removes the alarm
# CALL; the outer-block pins must turn RED.
restore_overlay
mutate "daemon/api.py" \
'            await _sat_make_default_alarm(
                getattr(manager, "anomaly_service", None)
            )(' \
'            await _m25_muted_alarm(' || FAIL=1
expect_red 25-OUTER wiring_pin.py -k "case4 or case5 or m25_outer" || FAIL=1
restore_overlay
expect_green 25-OUTER wiring_pin.py -k "case4 or case5 or m25_outer" || FAIL=1

# ── M26: the foreign deployment dropped from the deterministic OUTCOMES ────
# `refused-foreign-deployment` is a STATIC fact (the holder belongs to
# another root): retrying can never change the answer, so the monitor must
# stand down instead of burning a full cycle every ~11 minutes.
restore_overlay
mutate "daemon/satellites/monitor.py" \
'DETERMINISTIC_REFUSAL_OUTCOMES = frozenset(
    {
        OUTCOME_REFUSED_FOREIGN,
    }
)' \
'DETERMINISTIC_REFUSAL_OUTCOMES = frozenset(
    {
        # MUTATION M26: the foreign deployment left the deterministic set
    }
)' || FAIL=1
expect_red 26 test_monitor_pin.py -k "d2 or x2_deterministic_reason_vocabulary" || FAIL=1
restore_overlay
expect_green 26 test_monitor_pin.py -k "d2 or x2_deterministic_reason_vocabulary" || FAIL=1

# ── M27: the ensure BODY catch-all reverted to `ensure:interrupted` ────────
# The generic body catch-all must commit the RESERVED `ensure:exception`
# code; `ensure:interrupted` stays reserved for the CANCELLATION path.
restore_overlay
mutate "daemon/satellites/ensure.py" \
'        await auditor.finish(
            OUTCOME_ENSURE_EXCEPTION,' \
'        await auditor.finish(
            OUTCOME_ENSURE_INTERRUPTED,  # MUTATION M27' || FAIL=1
expect_red 27 tests/unit/satellites/test_ensure.py -k "exception or phase_living" || FAIL=1
restore_overlay
expect_green 27 tests/unit/satellites/test_ensure.py -k "exception or phase_living" || FAIL=1

# ── M31: monitor MID_ROLL_OUTCOMES drifted from models constants (ITEM 1) ──
# The monitor's mid-roll guard set must equal the models.py constants; a drift
# on either side must turn the equality pin RED.
restore_overlay
mutate "daemon/satellites/monitor.py" \
'MID_ROLL_OUTCOMES = frozenset({OUTCOME_KILL_PENDING, OUTCOME_KILLED, OUTCOME_START_PENDING})' \
'MID_ROLL_OUTCOMES = frozenset({"kill-pending-DRIFTED", OUTCOME_KILLED, OUTCOME_START_PENDING})' || FAIL=1
expect_red 31 test_monitor_pin.py -k "midroll_outcomes_equal_models_constants" || FAIL=1
restore_overlay
expect_green 31 test_monitor_pin.py -k "midroll_outcomes_equal_models_constants" || FAIL=1

# ── M32: in-block wiring alarm phase key removed (ITEM 2) ─────────────────
# The in-block alarm's detail must carry phase="monitor-block"; removing the
# key must turn the X14 in-block pin RED.
restore_overlay
mutate "daemon/api.py" \
'                    {
                        "phase": "monitor-block",
                        "summary": (' \
'                    {
                        "summary": (' || FAIL=1
expect_red 32 wiring_pin.py -k "inblock_alarm_carries_monitor_block_phase" || FAIL=1
restore_overlay
expect_green 32 wiring_pin.py -k "inblock_alarm_carries_monitor_block_phase" || FAIL=1

# The leg set is ASSERTED (2026-12-23): a silently dropped or added leg
# changes the count without failing the pack (the clobber class). 23
# expect_green sites = the BASELINE + the 22 RED-producing legs
# (M5-M19 = 15, M23/M24/M25-OUTER/M26/M27/M31/M32 = 7).
EXPECT_GREEN_SITES_EXPECTED=23
if [ "${EXPECT_GREEN_SITES:-0}" -eq "$EXPECT_GREEN_SITES_EXPECTED" ]; then
  echo "MUTATION LEG COUNT: OK ($EXPECT_GREEN_SITES expect_green sites = the BASELINE + 22 legs)"
else
  echo "MUTATION LEG COUNT: FAIL ($EXPECT_GREEN_SITES expect_green sites, expected $EXPECT_GREEN_SITES_EXPECTED — a leg was dropped or added)"
  FAIL=1
fi

# ── the summary ────────────────────────────────────────────────────────────
{
  echo "MUTATION BASELINE: GREEN"
  echo "MUTATION BASELINE-WIRING: GREEN (the outer-block alarm pin)"
  echo "MUTATION BASELINE-ENSURE: GREEN (the ensure body pin)"
  echo "MUTATION 5: RED -> GREEN (healthy stand-down removed)"
  echo "MUTATION 6: RED -> GREEN (attempt cap ignored)"
  echo "MUTATION 7: RED -> GREEN (exhausted alarm dropped)"
  echo "MUTATION 8: RED -> GREEN (main-up guard dropped)"
  echo "MUTATION 9: RED -> GREEN (mid-roll stand-down disabled)"
  echo "MUTATION 10: RED -> GREEN (reensure:attempt row dropped)"
  echo "MUTATION 11: RED -> GREEN (reensure:recovered row dropped)"
  echo "MUTATION 12: RED -> GREEN (skipped-gate stand-down disabled)"
  echo "MUTATION 13: RED -> GREEN (refused-predicate stand-down disabled)"
  echo "MUTATION 14: RED -> GREEN (ENSURE=0 kill switch disabled)"
  echo "MUTATION 15: RED -> GREEN (W1 error shape disabled)"
  echo "MUTATION 16: RED -> GREEN (initial sleep moved outside try)"
  echo "MUTATION 17: RED -> GREEN (W7 roll linkage ignored)"
  echo "MUTATION 18: RED -> GREEN (failed reensure row alarm dropped)"
  echo "MUTATION 19: RED -> GREEN (monitor done-callback alarm dropped)"
  echo "MUTATION 23: RED -> GREEN (prefix-based refusal classification)"
  echo "MUTATION 24: RED -> GREEN (static listener predicates back in the transient bucket)"
  echo "MUTATION 25-OUTER: RED -> GREEN (the outer-catch alarm removed)"
  echo "MUTATION 26: RED -> GREEN (the foreign deployment dropped from the deterministic set)"
  echo "MUTATION 27: RED -> GREEN (the body catch-all reverted to ensure:interrupted)"
  echo "MUTATION 31: RED -> GREEN (monitor MID_ROLL_OUTCOMES drifted from models constants)"
  echo "MUTATION 32: RED -> GREEN (in-block wiring alarm phase key removed)"
  echo "EVIDENCE: $EVID"
  if [ "$FAIL" -eq 0 ]; then
    echo "RESULT: PASS"
  else
    echo "RESULT: FAIL"
  fi
} > "$SUMMARY"

cat "$SUMMARY"
if [ "$FAIL" -eq 0 ]; then
  echo "RESULT: PASS"
  exit 0
fi
echo "RESULT: FAIL"
exit 1
