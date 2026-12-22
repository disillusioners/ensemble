#!/usr/bin/env bash
# =============================================================================
# Test Pack: rag_health_probe_engine_migration_unit_test
#
# Lane: feature/rag-health-probe-engine-migration (PHASE 2, STAGE 2b — the
#       mutation matrix + the metrics/events seam).
#
# WHAT IT PINS (the five Phase-2 test files + the lane's M3/M4 pins):
#   tests/unit/services/test_maintenance_fast_tick.py     (M1, M1b, P1, I1b,
#                                                         M5, A4, A8, A1, the
#                                                         registration-order
#                                                         pin, the committed
#                                                         Phase-0 gate, the
#                                                         fast-tick
#                                                         UNIQUENESS pin)
#   tests/unit/services/test_rag_health_job.py            (the adapter: the
#                                                         one-request rule, the
#                                                         offload, the
#                                                         save-before-deliver,
#                                                         the clearing write,
#                                                         the heartbeat, the
#                                                         engine, M6 + its
#                                                         forced re-lock arm,
#                                                         N3, the events, the
#                                                         capture-only warning,
#                                                         the never-raises
#                                                         contract, the busy
#                                                         skip, the dangling
#                                                         marker, the corrupt
#                                                         pending_since)
#   tests/unit/scripts/test_rag_health_probe_ownership.py (M2, M2b, M2c, the
#                                                         receipt reasons, the
#                                                         pending re-delivery +
#                                                         clearing)
#   tests/unit/rag/test_rag_health_probe.py               (M3, M4 — the
#                                                         sanitiser pins the
#                                                         fold-ins a/b added)
#   tests/unit/scripts/test_rag_health_probe_env.py       (the runner's env
#                                                         file semantics: the
#                                                         allowlist, the
#                                                         precedence, the
#                                                         refusal contract)
#
# PLUS the COMMITTED Phase-0 cadence gate (reused, never re-implemented):
#   tests/unit/services/_enumerate_maintenance_jobs.py --check <fixture>
#     --expect-added rag_health_probe   ⇒ exit 0, 10 rules GREEN, A = 16,
#     B = 15, and the committed fixture's sha256 unchanged.
#
# THE RED/GREEN CEREMONY (design §6 + §9.4 item 3 — 17 legs)
#   M1, M1b, M5, I1b (the maintenance seam) · M2, M2b, M2c (the lease/lock) ·
#   M6, M6b (the clearing write + its forced re-lock arm) · the corrupt
#   pending_since · the dangling marker · M3, M4 (the sanitiser) ·
#   I1c, I1c-sibling, I1d, I1E (the committed enumerator's own mutation
#   recipes).  Every mutation is PLANTED IN PLACE, the pinned test (or the
#   gate) is run and MUST go RED, the source is RESTORED, and the same
#   check MUST go GREEN again.  A pin that is not mutation-proven proves
#   nothing, so a leg that does not turn RED is a PACK FAILURE (not a
#   skip).
#
# PLUS the LEG 8 HARNESS LEG (leg 2 of this pack): the DEPLOYED unit's own
#   ExecStart path, against a synthetic owner heartbeat, must return
#   skipped=true + reason=owner_lease with ZERO RAG requests and NO state
#   write.  A LEG 8 THAT CANNOT BE PROVEN IS A LOUD PACK FAILURE — a pack
#   that cannot show the stand-down must not read as GREEN.
#   LEG 9 (the REAL send to a TEST room + the operator's ari-seat DM) stays
#   OPERATOR-GATED and is NOT discharged by this pack: it needs the
#   checkout the unit names to be ADVANCED (§9.5 step 2), a test-room
#   target and the dev DB.  THE GATE MUST NEVER CLOSE ON LEG 1–8 ALONE.
#
# ⚠️ THE PACK MUTATES THE SOURCE IN PLACE (and restores it).  Run it in an
#    EXCLUSIVE worktree — never concurrently with another lane.
#
# CONTRACT (the fences are CARRIED HERE)
#   - PER-VARIABLE env scrub (a `POSTGRES_*` glob in `env -u` is a SILENT
#     NO-OP — bash does not glob env-var names).
#   - ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 + ENSEMBLE_RAM_GUARD=0 pinned
#     EXPLICITLY (the boot sweep kills live ensemble-exec units).
#   - A FENCE SELF-TEST (the discriminating pair: the same child WITH and
#     WITHOUT the scrub — a leg that passes identically proves nothing).
#   - PYTHONDONTWRITEBYTECODE=1, a NON-VOLATILE scratch root, a FAKE_HOME
#     (never a HOME-derived live-shaped path), PYTHONPATH="$PWD",
#     PYTHON_BIN overridable, SERIAL (-p no:xdist -p no:randomly).
#   - F11: the PYTEST scratch root is pinned to a fresh mktemp OUTSIDE the
#     worktree (ENSEMBLE_PYTEST_SCRATCH_ROOT) and pytest's cache provider is
#     disabled (-p no:cacheprovider), so the pack leaves NO gitignored
#     scratch inside the tree.  The residue leg at the end is EXECUTED, not
#     asserted by comment: it diffs `git status --porcelain --ignored`
#     against a baseline taken before the pack's own work (the default
#     porcelain view cannot see a gitignored artefact).
#   - SLICING PROOF: every declared file must collect >=1 node.
#   - VACUOUS-VERDICT GUARD: zero passed tests or no summary line = FAIL.
#   - Output: header, the legs, `RESULT: PASS|FAIL|TIMEOUT|INTERRUPTED`.
#   - Exit: 0 PASS / 1 FAIL / 124 TIMEOUT / 130 INTERRUPTED.
#     (F15: an external signal — SIGTERM/SIGINT, a timeout, an empty output
#     — is an INTERRUPT: LOUD and NON-GREEN, never a PASS and never
#     counted as a pin failure.  See the F15 block below the restore trap.)
#
# LANE: no DB, no daemon boot, no systemd action, NO live RAG load (the
#       probes are faked; the runner leg talks to a LOCAL fake host).
#
# Expected runtime: < 10 min (the mutation ceremony dominates — the three
#                     enumerator legs re-run the ~24 s gate twice each).
# =============================================================================
set -u

PACK_NAME="rag_health_probe_engine_migration_unit_test"

echo "=== Test Pack: ${PACK_NAME} ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (cannot cd to ${PROJECT_DIR})"; exit 1; }

# ── the interpreter (overridable; the worktree carries no .venv) ─────────
if [ -z "${PYTHON_BIN:-}" ]; then
  if [ -x "$PROJECT_DIR/.venv/bin/python" ]; then
    PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"
  elif [ -x "/home/nea/ensemble-src/.venv/bin/python" ]; then
    PYTHON_BIN="/home/nea/ensemble-src/.venv/bin/python"
  else
    echo "FATAL: no python interpreter found (set PYTHON_BIN)" >&2
    echo "RESULT: FAIL"
    exit 1
  fi
fi

UNIT_FILES=(
  tests/unit/services/test_maintenance_fast_tick.py
  tests/unit/services/test_rag_health_job.py
  tests/unit/scripts/test_rag_health_probe_ownership.py
  tests/unit/rag/test_rag_health_probe.py
  tests/unit/scripts/test_rag_health_probe_env.py
)

for f in "${UNIT_FILES[@]}"; do
  if [ ! -f "$f" ]; then
    echo "FATAL: required test file missing: $f" >&2
    echo "RESULT: FAIL"
    exit 1
  fi
done

# ── the per-variable env scrub (never a POSTGRES_* glob) ─────────────────
SCRUB=(
  -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_USER -u POSTGRES_PASSWORD
  -u POSTGRES_DB -u POSTGRES_URL -u DATABASE_URL -u ENSEMBLE_DB_DSN
  -u PGHOST -u PGPORT -u PGUSER -u PGPASSWORD -u PGDATABASE
  -u SSL_CERT_FILE -u SSL_CERT_DIR
  -u OPENAI_API_KEY
  # the lane's own names — the child must NOT inherit an armed switch
  -u RAG_HEALTH_STATE_FILE -u RAG_HEALTH_CAPTURE_FILE -u RAG_HEALTH_CAPTURE_ONLY
  -u LIGHTRAG_HOST -u LIGHTRAG_API_KEY -u LIGHTRAG_WORKSPACE -u LIGHTRAG_TIMEOUT
)

# ── a NON-VOLATILE scratch root (never a HOME-derived live-shaped path) ───
SCRATCH_ROOT="${PACK_SCRATCH_ROOT:-/tmp/rag-health-probe-engine-migration-pack}"
rm -rf "$SCRATCH_ROOT" 2>/dev/null
mkdir -p "$SCRATCH_ROOT/mutations" "$SCRATCH_ROOT/backup" || {
  echo "RESULT: FAIL (cannot create $SCRATCH_ROOT)"; exit 1; }
FAKE_HOME="$SCRATCH_ROOT/fake-home"
mkdir -p "$FAKE_HOME" && chmod 700 "$FAKE_HOME"

# ── the F11 baseline (BEFORE the pack's own work starts) ─────────────────
# The EXECUTED residue leg at the end diffs against this: `git status
# --porcelain --ignored` is the only view that sees a GITIGNORED artefact, and
# a baseline taken now means the leg blames only what THIS run leaves behind.
F11_BASELINE="$SCRATCH_ROOT/f11-status-baseline.txt"
git status --porcelain --ignored > "$F11_BASELINE" 2>&1

# ── the PYTEST scratch root (F11): OUTSIDE the worktree, VOLATILE ────────
# WHY (F11 — the fresh-tester's Class-3 fence failure): the repo's root
# conftest pins pytest's basetemp to <repo>/.pytest-scratch unless
# ENSEMBLE_PYTEST_SCRATCH_ROOT says otherwise, and pytest's cache provider
# writes <repo>/.pytest_cache.  Both are GITIGNORED, so `git status
# --porcelain` stays clean — but an in-tree scratch hit attributable to the
# run is still a no-write violation (a bounded mtime sweep found exactly
# that: 3 scratch session dirs + the cache, inside the worktree).
#
# THE CURE: pin the scratch root to a fresh mktemp OUTSIDE the tree for
# EVERY pytest invocation, export it to the children, and disable pytest's
# cache provider so no .pytest_cache is written either.  The pack's own
# logs stay in $SCRATCH_ROOT (also outside the tree).
PYTEST_SCRATCH_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/rag-health-probe-pytest-XXXXXX")" || {
  echo "RESULT: FAIL (cannot create the pytest scratch root)"; exit 1; }
export ENSEMBLE_PYTEST_SCRATCH_ROOT="$PYTEST_SCRATCH_ROOT"

echo "--- interpreter: $PYTHON_BIN"
echo "--- scratch root: $SCRATCH_ROOT"
echo "--- pytest scratch root (OUTSIDE the worktree): $PYTEST_SCRATCH_ROOT"

# ── the FENCE SELF-TEST (the discriminating pair) ────────────────────────
SENTINEL="SENTINEL-$$-must-not-reach-the-child"
PROBE='import os,sys; sys.exit(0 if os.environ.get("OPENAI_API_KEY") is None else 1)'
export OPENAI_API_KEY="$SENTINEL"
if env "${SCRUB[@]}" "$PYTHON_BIN" -c "$PROBE"; then
  echo "fence self-test: SCRUBBED child sees no OPENAI_API_KEY  [OK]"
  FENCE_LEG="OK"
else
  echo "fence self-test: SCRUBBED child still sees OPENAI_API_KEY  [FAIL]"
  FENCE_LEG="FAIL"
fi
if "$PYTHON_BIN" -c "$PROBE"; then
  echo "fence self-test: CONTROL child (no scrub) does NOT see the sentinel  [FAIL]"
  FENCE_LEG="FAIL"
else
  echo "fence self-test: CONTROL child (no scrub) sees the sentinel  [OK — the scrub leg is meaningful]"
fi
unset OPENAI_API_KEY
if [ "$FENCE_LEG" != "OK" ]; then
  echo "RESULT: FAIL (the env fence is not proven)"
  exit 1
fi

# ── the common pytest invocation ─────────────────────────────────────────
run_pytest() {  # run_pytest <out-file> <args...>
  local out="$1"; shift
  timeout 300 env \
    "${SCRUB[@]}" \
    ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
    ENSEMBLE_RAM_GUARD=0 \
    ENSEMBLE_SELF_ENV=dev \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME="$FAKE_HOME" \
    PYTHONPATH="$PWD" \
    PYTEST_TIMEOUT=280 \
    ENSEMBLE_PYTEST_SCRATCH_ROOT="$PYTEST_SCRATCH_ROOT" \
    "$PYTHON_BIN" -m pytest \
      -q \
      -p no:xdist \
      -p no:randomly \
      -p no:cacheprovider \
      --tb=short \
      --color=no \
      --override-ini="addopts=" \
      --override-ini="timeout=280" \
      "$@" > "$out" 2>&1
  return $?
}

# ── the COMMITTED Phase-0 gate (reused, never re-implemented) ────────────
run_gate() {  # run_gate <out-file>  — the committed enumerator's --check
  local out="$1"
  timeout 300 env \
    "${SCRUB[@]}" \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME="$FAKE_HOME" \
    PYTHONPATH="$PWD" \
    "$PYTHON_BIN" -I tests/unit/services/_enumerate_maintenance_jobs.py . \
      --check tests/unit/services/fixtures/maintenance_jobs_baseline.json \
      --expect-added rag_health_probe > "$out" 2>&1
  return $?
}

MUTATED_FILES=()
CREATED_FILES=()
restore_all() {
  for f in "${MUTATED_FILES[@]:-}"; do
    [ -n "$f" ] || continue
    "$PYTHON_BIN" "$SCRATCH_ROOT/restore.py" "$f" >/dev/null 2>&1 || true
  done
  for f in "${CREATED_FILES[@]:-}"; do
    [ -n "$f" ] || continue
    rm -f "$f" 2>/dev/null || true
  done
}
# F11 — the pytest scratch root lives OUTSIDE the worktree; drop it on every
# exit path (the trap) so the pack leaves nothing behind anywhere.
cleanup_scratch() {
  [ -n "${PYTEST_SCRATCH_ROOT:-}" ] || return 0
  case "$PYTEST_SCRATCH_ROOT" in
    /tmp/*|"${TMPDIR:-/tmp}"/*) rm -rf "$PYTEST_SCRATCH_ROOT" 2>/dev/null || true ;;
    *) echo "WARNING: refusing to remove a scratch root outside /tmp: $PYTEST_SCRATCH_ROOT" >&2 ;;
  esac
}

# ══════════════════════════════════════════════════════════════════════════
# F15 — the INTERRUPT FAMILY (an external signal is NEVER a pin failure)
# ══════════════════════════════════════════════════════════════════════════
# WHY (F15 — the fresh tester's D1): the pack used to install
#     trap 'restore_all; cleanup_scratch' EXIT INT TERM
# — the INT/TERM handler ran the restore but DID NOT EXIT, so the script
# CONTINUED after an external SIGTERM (a foreground exec-lane teardown
# SIGTERMs the whole cgroup).  The interrupted leg's 0-byte output was then
# counted as "MUTATION <leg>: NOT GREEN after the restore [FAIL]" ⇒ an
# EXTERNAL SIGNAL became a FALSE PIN FAILURE (RESULT: FAIL on a green
# tree; the identical invocation was green everywhere else).
#
# THE INVARIANT THAT OUTRANKS THE CURE: **NO INTERRUPT MAY LEAVE THE TREE
# MUTATED.**  A naive `exit` from the signal handler would skip the restore
# and leave a PLANTED MUTATION behind; a dirty tree silently invalidates the
# NEXT run — strictly WORSE than a false red.  So the order is fixed:
#
#   on_harness_signal (INT/TERM) → flags the interrupt and exits with the
#                                  DISTINCT interrupt code, and does NOTHING
#                                  else (a handler that touched the tree
#                                  would plant the very mutation the restore
#                                  has to undo);
#   on_pack_exit (EXIT)           → RESTORES FIRST (restore_all), then
#                                  prints the LOUD HARNESS-INTERRUPT line
#                                  on stderr and exits with the distinct
#                                  code — or with the preserved $? when the
#                                  run was NOT interrupted.
#
# The restore is TOTAL: the backup is taken BEFORE the mutation is written,
# so a signal that lands MID-MUTATION still leaves a backup to restore from.
#
# The exit code is DISTINCT from every other verdict: 0 = PASS, 1 = FAIL,
# 124 = TIMEOUT (the pack's own outer timeout), 130 = INTERRUPTED.  An
# interrupted run can NEVER be read as a PASS, and never as a pin failure.
INTERRUPT_EXIT_CODE=130
INTERRUPTED=0
HARNESS_SIGNAL=""

on_harness_signal() {
  # ONLY: flag + exit.  No other work (see the note above).
  HARNESS_SIGNAL="$1"
  INTERRUPTED=1
  exit "$INTERRUPT_EXIT_CODE"
}

on_pack_exit() {
  local rc=$?
  # THE INVARIANT: the restore runs FIRST, on EVERY exit path, before
  # anything else — and a second signal must not interrupt the restore.
  trap '' INT TERM
  restore_all
  cleanup_scratch
  if [ "$INTERRUPTED" -ne 0 ]; then
    echo "HARNESS-INTERRUPT: the pack was INTERRUPTED (SIG${HARNESS_SIGNAL:-?}) — the tree is RESTORED; this is NOT a pin failure and NOT a PASS: repeat the run" >&2
    echo "RESULT: INTERRUPTED"
    exit "$INTERRUPT_EXIT_CODE"
  fi
  exit "$rc"
}
trap on_pack_exit EXIT
trap 'on_harness_signal INT' INT
trap 'on_harness_signal TERM' TERM

# ── the INTERRUPT CLASSIFIER (F15) ───────────────────────────────────────
# The FAMILY: rc 143 (SIGTERM) / 130 (SIGINT) / 124 (the `timeout`
# wrapper's own code), an EMPTY output file (the command was cut short
# before it could write a verdict), or the shell's "Terminated" marker.
# ANY of these means "the run produced NO verdict" — which is NOT a pin
# failure.  The classifier is consulted BEFORE every leg decision, so an
# interrupt is NEVER counted as a leg failure.
#
# NOTE: the pack's OWN outer timeout (leg 0's baseline) keeps its
# `RESULT: TIMEOUT` / exit-124 verdict — that is a PACK-level verdict, not
# a leg decision, and it is already LOUD and NON-GREEN.  Everywhere a leg
# decision is made, the whole family (124 included) is an INTERRUPT.
is_harness_interrupt() {  # is_harness_interrupt <rc> <out-file>
  local rc="$1" out="${2:-}"
  case "$rc" in
    124|130|143) return 0 ;;
  esac
  if [ -n "$out" ] && [ ! -s "$out" ]; then
    return 0
  fi
  if [ -n "$out" ] && grep -q "Terminated" "$out" 2>/dev/null; then
    return 0
  fi
  return 1
}

abort_if_harness_interrupt() {  # <rc> <out-file> <context>
  # The INTERRUPT verdict: LOUD (a HARNESS-INTERRUPT line on stderr) and
  # NON-GREEN (`RESULT: INTERRUPTED` + the distinct exit code).  It is
  # NEVER a PASS and it is NEVER a leg failure — the strictness direction
  # is preserved: a REAL failure still fails (RESULT: FAIL, rc 1).
  local rc="$1" out="${2:-}" context="${3:-the run}"
  is_harness_interrupt "$rc" "$out" || return 0
  echo "HARNESS-INTERRUPT: ${context} was INTERRUPTED (rc=${rc}) — NO verdict was produced; this is NOT a pin failure: the tree is restored and the run must be repeated" >&2
  echo "RESULT: INTERRUPTED"
  exit "$INTERRUPT_EXIT_CODE"
}

# ── SLICING PROOF: every declared file must collect >=1 node ─────────────
echo "--- collect-only slicing proof ---"
COLLECT_OUT="$SCRATCH_ROOT/collect.txt"
run_pytest "$COLLECT_OUT" --collect-only "${UNIT_FILES[@]}"
COLLECT_RC=$?
# F15: an interrupt is NOT a leg failure — classify it BEFORE the verdict.
abort_if_harness_interrupt "$COLLECT_RC" "$COLLECT_OUT" "the collect-only slicing proof"
if [ "$COLLECT_RC" -ne 0 ]; then
  echo "FATAL: collect-only failed (rc=$COLLECT_RC)" >&2
  tail -40 "$COLLECT_OUT" >&2
  echo "RESULT: FAIL"
  exit 1
fi
for f in "${UNIT_FILES[@]}"; do
  if ! grep -q "$(basename "$f")" "$COLLECT_OUT"; then
    echo "FATAL: $f contributed no collected node" >&2
    echo "RESULT: FAIL"
    exit 1
  fi
done
echo "--- slicing proof OK (5 files collected) ---"

# ══════════════════════════════════════════════════════════════════════════
# LEG 0 — the GREEN baseline
# ══════════════════════════════════════════════════════════════════════════
echo
echo "--- leg 0: the GREEN baseline (5 files) ---"
OUT="$SCRATCH_ROOT/baseline.txt"
run_pytest "$OUT" "${UNIT_FILES[@]}"
BASE_RC=$?
cat "$OUT"
if [ "$BASE_RC" -eq 124 ]; then
  echo "RESULT: TIMEOUT"
  exit 124
fi
# F15: the remaining interrupt family (SIGTERM/SIGINT, an empty output, the
# shell's "Terminated" marker) is classified BEFORE the verdict below — an
# interrupted baseline is NOT "a vacuous PASS" and NOT a pin failure.
abort_if_harness_interrupt "$BASE_RC" "$OUT" "leg 0 (the GREEN baseline)"
if ! grep -qE "[0-9]+ passed" "$OUT"; then
  echo "FATAL: no pytest summary line — a vacuous PASS is refused" >&2
  echo "RESULT: FAIL"
  exit 1
fi
if grep -qE "^0 passed" "$OUT"; then
  echo "FATAL: zero tests passed — a vacuous PASS is refused" >&2
  echo "RESULT: FAIL"
  exit 1
fi
if [ "$BASE_RC" -ne 0 ]; then
  echo "RESULT: FAIL (the GREEN baseline is red)"
  exit 1
fi
echo "--- leg 0: GREEN baseline OK ---"

# ══════════════════════════════════════════════════════════════════════════
# LEG 1 — the COMMITTED Phase-0 cadence gate (reused, never re-implemented)
# ══════════════════════════════════════════════════════════════════════════
echo
echo "--- leg 1: the committed enumerator gate ---"
GATE_OUT="$SCRATCH_ROOT/gate.txt"
run_gate "$GATE_OUT"
GATE_RC=$?
# F15: an interrupt is NOT a gate failure — classify it BEFORE the verdict.
abort_if_harness_interrupt "$GATE_RC" "$GATE_OUT" "leg 1 (the committed enumerator gate)"
if [ "$GATE_RC" -ne 0 ]; then
  echo "FATAL: the committed enumerator gate is RED" >&2
  tail -40 "$GATE_OUT" >&2
  echo "RESULT: FAIL"
  exit 1
fi
echo "--- leg 1: the enumerator gate is GREEN (exit 0) ---"

# ══════════════════════════════════════════════════════════════════════════
# LEG 2 — the LEG 8 HARNESS LEG (the unit's own ExecStart path stands the
#          peer down against a synthetic owner heartbeat)
# ══════════════════════════════════════════════════════════════════════════
# WHY A LEG HERE: LEG 8 is the commission's hardest gate and it needs a
# RUNNER invocation, not a unit test.  The driver below calls ONLY the
# harness's LEG 8 — it never drives LEGS 1–7 (they probe the LIVE good
# host) and it never touches the live RAG host (LEG 8's own host is a
# local counting stub).
#
# A LEG 8 THAT CANNOT BE PROVEN IS A LOUD FAILURE, NOT A PASS: a pack
# that cannot show the stand-down must not read as GREEN.
echo
echo "--- leg 2: the LEG 8 harness leg (the unit's ExecStart path) ---"
cat > "$SCRATCH_ROOT/leg8_driver.py" <<'LEGPYEOF'
"""Drive ONLY the harness's LEG 8 (no live RAG load, no other leg).

Prints ``LEG8_STATUS=<pass|not_proven|fail>`` and the leg's checks.
"""
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

repo = Path(sys.argv[1]).resolve()
# The census rule (front door ruling): ONLY the runner stays declared under
# scripts/maintenance/; the proof harness lives at tests/manual/rag-health-probe/
# and is referenced BY PATH.  Built as components (never a concatenated
# string) so a future relocation is a one-line change here.
harness = repo / "tests" / "manual" / "rag-health-probe" / "rag_health_probe_proof.py"

spec = importlib.util.spec_from_file_location("rag_proof", harness)
mod = importlib.util.module_from_spec(spec)
sys.modules["rag_proof"] = mod
spec.loader.exec_module(mod)

tmp = Path(tempfile.mkdtemp(prefix="leg8-pack-"))
env_file = tmp / "driver.env"
env_file.write_text(
    "LIGHTRAG_HOST=http://127.0.0.1:9\n"
    "LIGHTRAG_API_KEY=pack-fenced-key\n"
    "LIGHTRAG_WORKSPACE=pack\n",
    encoding="utf-8",
)

runner = mod.Runner(
    path=repo / "scripts" / "maintenance" / mod.RUNNER_NAME,
    repo_root=repo,
    python=sys.executable,
)
runner.resolve_flags(bad_host="http://127.0.0.1:9", tmp=tmp)
ctx = mod.Ctx(
    runner=runner,
    tmp=tmp,
    good_host="http://127.0.0.1:9",
    bad_host="http://127.0.0.1:9",
    threshold=3,
    fidelity_every=3,
    api_key="pack-fenced-key",
    workspace="pack",
    env_file=env_file,
    capture_supported=bool(runner.flags.get("capture_file")),
)

leg = mod.leg8_unit_path_stands_down(ctx)
print("LEG8_STATUS=" + str(leg.status))
for check in leg.checks:
    print(f"LEG8_CHECK [{'ok' if check.ok else 'FAIL'}] {check.name} :: {check.detail}")
for note in leg.notes:
    print("LEG8_NOTE: " + note)
cycle = leg.cycles[0] if leg.cycles else {}
print("LEG8_RECEIPT=" + json.dumps(cycle.get("receipt") or {}, sort_keys=True))
print("LEG8_REQUESTS=" + str(cycle.get("requests_seen_by_the_host")))
print("LEG8_STATE_WRITTEN=" + str(cycle.get("state_file_written")))
print("LEG8_ARGV=" + " ".join(cycle.get("argv") or []))
sys.exit(0 if leg.status == "pass" else 1)
LEGPYEOF

LEG8_OUT="$SCRATCH_ROOT/leg8.txt"
timeout 300 env \
  "${SCRUB[@]}" \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_RAM_GUARD=0 \
  ENSEMBLE_SELF_ENV=dev \
  PYTHONDONTWRITEBYTECODE=1 \
  HOME="$FAKE_HOME" \
  PYTHONPATH="$PWD" \
  "$PYTHON_BIN" "$SCRATCH_ROOT/leg8_driver.py" "$PROJECT_DIR" > "$LEG8_OUT" 2>&1
LEG8_RC=$?
cat "$LEG8_OUT"
LEG8_STATUS="$(grep -m1 '^LEG8_STATUS=' "$LEG8_OUT" | cut -d= -f2- | tr -d '\r')"
if [ "$LEG8_STATUS" = "pass" ]; then
  echo "--- leg 2: LEG 8 is PROVEN (the unit's path stands the peer down) ---"
else
  echo "" >&2
  echo "!!! LEG 8 NOT PROVEN (status='${LEG8_STATUS:-<none>}') !!!" >&2
  echo "!!! The pack CANNOT read as GREEN: the commission's hardest gate" >&2
  echo "!!! (the unit's own ExecStart path returning reason=owner_lease" >&2
  echo "!!! against a synthetic heartbeat, with ZERO RAG requests and NO" >&2
  echo "!!! state write) is NOT discharged.  LEG 9 (the real send) stays" >&2
  echo "!!! OPERATOR-GATED and is NOT discharged either." >&2
  echo "RESULT: FAIL"
  exit 1
fi

# ══════════════════════════════════════════════════════════════════════════
# THE MUTATION CEREMONY (design §6 + §9.4 item 3)
# ══════════════════════════════════════════════════════════════════════════
echo
echo "--- the mutation ceremony (plant RED, restore GREEN) ---"

# the mutator: an EXACT-string replacement that MUST occur exactly once
cat > "$SCRATCH_ROOT/mutate.py" <<'PYEOF'
"""Plant a mutation: an exact-string replacement that must occur EXACTLY
once (a drifted source is a LOUD failure, never a silent no-op).

The backup is written ONLY when it does not exist yet, so several pairs can
be applied to ONE target inside a single leg (the restore then returns the
file to its pre-leg state in one step)."""
import shutil
import sys
from pathlib import Path

target, old_file, new_file = (Path(a) for a in sys.argv[1:4])
text = target.read_text(encoding="utf-8")
old = old_file.read_text(encoding="utf-8")
new = new_file.read_text(encoding="utf-8")
count = text.count(old)
if count != 1:
    sys.stderr.write(
        f"MUTATION REFUSED: {target} contains the snippet {count} time(s) "
        f"(exactly 1 required) — the source drifted\n"
    )
    raise SystemExit(2)
backup = target.with_suffix(target.suffix + ".packbak")
if not backup.exists():
    shutil.copy2(target, backup)
target.write_text(text.replace(old, new), encoding="utf-8")
print(f"mutated {target}")
PYEOF

cat > "$SCRATCH_ROOT/restore.py" <<'PYEOF'
"""Restore a mutated file from the pack's backup."""
import shutil
import sys
from pathlib import Path

target = Path(sys.argv[1])
backup = target.with_suffix(target.suffix + ".packbak")
if backup.exists():
    shutil.copy2(backup, target)
    backup.unlink()
    print(f"restored {target}")
else:
    sys.stderr.write(f"NO BACKUP for {target}\n")
    raise SystemExit(3)
PYEOF

MUTATION_FAILURES=0

# mutation_leg <leg> <target> <test-file> <k-expr> <old1> <new1> [<old2> <new2> ...]
mutation_leg() {
  local leg="$1" target="$2" testf="$3" kexpr="$4"
  shift 4
  if [ $(( $# % 2 )) -ne 0 ]; then
    echo "MUTATION ${leg}: REFUSED (the old/new pairs are not even)"
    MUTATION_FAILURES=$((MUTATION_FAILURES + 1))
    return
  fi
  local pairs=("$@")
  local red_out="$SCRATCH_ROOT/${leg}-red.txt" green_out="$SCRATCH_ROOT/${leg}-green.txt"

  MUTATED_FILES+=("$target")
  local i
  for ((i = 0; i < ${#pairs[@]}; i += 2)); do
    if ! "$PYTHON_BIN" "$SCRATCH_ROOT/mutate.py" "$target" "${pairs[$i]}" "${pairs[$((i + 1))]}"; then
      echo "MUTATION ${leg}: REFUSED (the source drifted) — the leg is INADMISSIBLE"
      MUTATION_FAILURES=$((MUTATION_FAILURES + 1))
      "$PYTHON_BIN" "$SCRATCH_ROOT/restore.py" "$target" >/dev/null 2>&1 || true
      return
    fi
  done

  run_pytest "$red_out" "$testf" -k "$kexpr"
  local red_rc=$?
  # F15: an interrupt is NOT a leg failure — classify it BEFORE the verdict.
  abort_if_harness_interrupt "$red_rc" "$red_out" "MUTATION ${leg} (the RED run)"
  if [ "$red_rc" -eq 0 ]; then
    echo "MUTATION ${leg}: NO RED — the pinned test still passes with the mutation planted  [FAIL]"
    MUTATION_FAILURES=$((MUTATION_FAILURES + 1))
  elif [ "$red_rc" -eq 124 ]; then
    echo "MUTATION ${leg}: TIMEOUT  [FAIL]"
    MUTATION_FAILURES=$((MUTATION_FAILURES + 1))
  else
    echo "MUTATION ${leg}: RED as expected (rc=$red_rc) — $(grep -E '^(FAILED|ERROR)' "$red_out" | head -2 | tr '\n' ' ')"
  fi

  "$PYTHON_BIN" "$SCRATCH_ROOT/restore.py" "$target" >/dev/null 2>&1
  run_pytest "$green_out" "$testf" -k "$kexpr"
  local green_rc=$?
  # F15: the interrupt family is classified BEFORE the "NOT GREEN after the
  # restore" decision — an interrupted leg is NEVER counted as a leg failure.
  abort_if_harness_interrupt "$green_rc" "$green_out" "MUTATION ${leg} (the GREEN run after the restore)"
  if [ "$green_rc" -ne 0 ]; then
    echo "MUTATION ${leg}: NOT GREEN after the restore (rc=$green_rc)  [FAIL]"
    tail -20 "$green_out"
    MUTATION_FAILURES=$((MUTATION_FAILURES + 1))
  else
    echo "MUTATION ${leg}: GREEN after the restore — the pin is proven"
  fi
}

# gate_mutation_leg <leg> <target> <old-snippet-file> <new-snippet-file> [rule ...]
#   plant → the committed enumerator's --check must go RED naming the
#   expected rules → restore → the gate must go GREEN again.
#   The expected rules are a VARIABLE list (a leg may turn exactly one rule
#   RED); the snippet files are the LAST two arguments, so the rule list
#   may be empty.
gate_mutation_leg() {
  local leg="$1" target="$2"; shift 2
  local old_file="$1" new_file="$2"; shift 2
  local want_rules=("$@")
  local red_out="$SCRATCH_ROOT/${leg}-red.txt" green_out="$SCRATCH_ROOT/${leg}-green.txt"

  MUTATED_FILES+=("$target")
  if ! "$PYTHON_BIN" "$SCRATCH_ROOT/mutate.py" "$target" "$old_file" "$new_file"; then
    echo "MUTATION ${leg}: REFUSED (the source drifted) — the leg is INADMISSIBLE"
    MUTATION_FAILURES=$((MUTATION_FAILURES + 1))
    "$PYTHON_BIN" "$SCRATCH_ROOT/restore.py" "$target" >/dev/null 2>&1 || true
    return
  fi

  run_gate "$red_out"
  local red_rc=$?
  # F15: an interrupt is NOT a leg failure — classify it BEFORE the verdict.
  abort_if_harness_interrupt "$red_rc" "$red_out" "MUTATION ${leg} (the RED gate run)"
  if [ "$red_rc" -eq 0 ]; then
    echo "MUTATION ${leg}: NO RED — the committed gate still passes with the mutation planted  [FAIL]"
    MUTATION_FAILURES=$((MUTATION_FAILURES + 1))
  else
    local seen=""
    local rule
    for rule in "${want_rules[@]}"; do
      if grep -q "\"rule\": \"${rule}\"" "$red_out" && grep -q "\"rule\": \"${rule}\"" "$red_out"; then
        if grep -A2 "\"rule\": \"${rule}\"" "$red_out" | grep -q '"status": "RED"'; then
          seen="${seen} ${rule}"
        fi
      fi
    done
    echo "MUTATION ${leg}: RED as expected — the gate named:${seen}"
    for rule in "${want_rules[@]}"; do
      if ! grep -A2 "\"rule\": \"${rule}\"" "$red_out" | grep -q '"status": "RED"'; then
        echo "MUTATION ${leg}: the expected rule ${rule} did NOT turn RED  [FAIL]"
        MUTATION_FAILURES=$((MUTATION_FAILURES + 1))
      fi
    done
  fi

  "$PYTHON_BIN" "$SCRATCH_ROOT/restore.py" "$target" >/dev/null 2>&1
  run_gate "$green_out"
  local green_rc=$?
  # F15: the interrupt family is classified BEFORE the "NOT GREEN after the
  # restore" decision — an interrupted leg is NEVER counted as a leg failure.
  abort_if_harness_interrupt "$green_rc" "$green_out" "MUTATION ${leg} (the GREEN gate run after the restore)"
  if [ "$green_rc" -eq 0 ]; then
    echo "MUTATION ${leg}: GREEN after the restore — the gate is proven"
  else
    echo "MUTATION ${leg}: NOT GREEN after the restore  [FAIL]"
    tail -20 "$green_out"
    MUTATION_FAILURES=$((MUTATION_FAILURES + 1))
  fi
}

# new_file_gate_leg <leg> <file> — create a registration in a NEW file, the
#   committed gate must go RED naming the expected rules, then DELETE it.
new_file_gate_leg() {
  local leg="$1" newfile="$2"
  shift 2
  local want_rules=("$@")
  local red_out="$SCRATCH_ROOT/${leg}-red.txt" green_out="$SCRATCH_ROOT/${leg}-green.txt"

  CREATED_FILES+=("$newfile")
  if [ -e "$newfile" ]; then
    echo "MUTATION ${leg}: REFUSED (${newfile} already exists)"
    MUTATION_FAILURES=$((MUTATION_FAILURES + 1))
    return
  fi
  cat > "$newfile" <<'ROGUE'
"""The I1d mutation probe — a registration in a NEW file (never imported).

This file exists ONLY inside the pack's mutation ceremony: it is created,
observed by the committed enumerator, and DELETED again.  Nothing imports
it; it only has to PARSE.
"""


class _RogueService:
    """A fake service holder (the house convention: ``_maintenance_service``)."""

    def __init__(self) -> None:
        self._maintenance_service = None

    def plant(self) -> None:
        self._maintenance_service.register(
            "rogue_probe",
            min_interval_hours=1.0,
            execute_fn=None,
        )
ROGUE

  run_gate "$red_out"
  local red_rc=$?
  # F15: an interrupt is NOT a leg failure — classify it BEFORE the verdict.
  abort_if_harness_interrupt "$red_rc" "$red_out" "MUTATION ${leg} (the RED gate run)"
  if [ "$red_rc" -eq 0 ]; then
    echo "MUTATION ${leg}: NO RED — the committed gate still passes with the rogue file present  [FAIL]"
    MUTATION_FAILURES=$((MUTATION_FAILURES + 1))
  else
    local seen=""
    local rule
    for rule in "${want_rules[@]}"; do
      if grep -A2 "\"rule\": \"${rule}\"" "$red_out" | grep -q '"status": "RED"'; then
        seen="${seen} ${rule}"
      fi
    done
    echo "MUTATION ${leg}: RED as expected — the gate named:${seen}"
    for rule in "${want_rules[@]}"; do
      if ! grep -A2 "\"rule\": \"${rule}\"" "$red_out" | grep -q '"status": "RED"'; then
        echo "MUTATION ${leg}: the expected rule ${rule} did NOT turn RED  [FAIL]"
        MUTATION_FAILURES=$((MUTATION_FAILURES + 1))
      fi
    done
  fi

  rm -f "$newfile"
  run_gate "$green_out"
  local green_rc=$?
  # F15: the interrupt family is classified BEFORE the "NOT GREEN after the
  # removal" decision — an interrupted leg is NEVER counted as a leg failure.
  abort_if_harness_interrupt "$green_rc" "$green_out" "MUTATION ${leg} (the GREEN gate run after the removal)"
  if [ "$green_rc" -eq 0 ]; then
    echo "MUTATION ${leg}: GREEN after the removal — the gate is proven"
  else
    echo "MUTATION ${leg}: NOT GREEN after the removal  [FAIL]"
    tail -20 "$green_out"
    MUTATION_FAILURES=$((MUTATION_FAILURES + 1))
  fi
}

M="$SCRATCH_ROOT/mutations"

# ── M1 — the fast lane's own task is not created ────────────────────────
cat > "$M/m1.old" <<'EOF'
                self._job_tasks[fast_job.name] = asyncio.create_task(
                    self._job_loop(fast_job)
                )
EOF
cat > "$M/m1.new" <<'EOF'
                pass  # MUTATION M1: the per-job task is never created
EOF
mutation_leg "M1" daemon/services/maintenance.py \
  tests/unit/services/test_maintenance_fast_tick.py \
  "test_m1_the_fast_lane_runs_on_its_own_tick" \
  "$M/m1.old" "$M/m1.new"

# ── M1b — the main loop no longer skips the fast jobs ───────────────────
cat > "$M/m1b.old" <<'EOF'
            if job.check_interval_seconds is not None:
                continue
EOF
cat > "$M/m1b.new" <<'EOF'
            if job.check_interval_seconds is not None:
                pass  # MUTATION M1b: the main loop no longer skips it
EOF
mutation_leg "M1b" daemon/services/maintenance.py \
  tests/unit/services/test_maintenance_fast_tick.py \
  "test_m1b_the_main_loop_never_invokes_a_fast_job" \
  "$M/m1b.old" "$M/m1b.new"

# ── M5 — the house CancelledError swallow is removed ────────────────────
cat > "$M/m5.old" <<'EOF'
            try:
                await task
            except asyncio.CancelledError:
                pass
EOF
cat > "$M/m5.new" <<'EOF'
            await task  # MUTATION M5: the house swallow is gone
EOF
mutation_leg "M5" daemon/services/maintenance.py \
  tests/unit/services/test_maintenance_fast_tick.py \
  "test_m5_stop_swallows_the_job_task_cancellation" \
  "$M/m5.old" "$M/m5.new"

# ── I1b — one more token changed in the moved body ──────────────────────
cat > "$M/i1b.old" <<'EOF'
            job.consecutive_skips = 0
EOF
cat > "$M/i1b.new" <<'EOF'
            job.consecutive_skips = 1  # MUTATION I1b: one token changed
EOF
mutation_leg "I1b" daemon/services/maintenance.py \
  tests/unit/services/test_maintenance_fast_tick.py \
  "test_i1b_the_run_one_extraction_changed_exactly_one_token" \
  "$M/i1b.old" "$M/i1b.new"

# ── M2 — the lease no longer stands the peer down ───────────────────────
cat > "$M/m2.old" <<'EOF'
    if age < OWNER_LEASE_SECONDS:
        return True, "owner_lease"
EOF
cat > "$M/m2.new" <<'EOF'
    if age < OWNER_LEASE_SECONDS:
        return False, "lease_unreadable"  # MUTATION M2: no stand-down
EOF
mutation_leg "M2" daemon/rag/health_probe_ownership.py \
  tests/unit/scripts/test_rag_health_probe_ownership.py \
  "test_m2_a_fresh_daemon_heartbeat_stands_the_peer_down" \
  "$M/m2.old" "$M/m2.new"

# ── M2b — the busy skip is removed ──────────────────────────────────────
cat > "$M/m2b.old" <<'EOF'
        except OSError:
            acquired = False  # busy — the peer holds the lock
EOF
cat > "$M/m2b.new" <<'EOF'
        except OSError:
            acquired = True  # MUTATION M2b: the busy skip is gone
EOF
mutation_leg "M2b" daemon/rag/health_probe_ownership.py \
  tests/unit/scripts/test_rag_health_probe_ownership.py \
  "test_m2b_a_held_lock_is_busy" \
  "$M/m2b.old" "$M/m2b.new"

# ── M2c — the lease reader fails CLOSED on a corrupt sidecar ─────────────
cat > "$M/m2c.old" <<'EOF'
    except (TypeError, ValueError):
        return False, "lease_unreadable"
EOF
cat > "$M/m2c.new" <<'EOF'
    except (TypeError, ValueError):
        return True, "owner_lease"  # MUTATION M2c: fail-CLOSED
EOF
mutation_leg "M2c" daemon/rag/health_probe_ownership.py \
  tests/unit/scripts/test_rag_health_probe_ownership.py \
  "test_m2c_a_corrupt_sidecar_is_unreadable" \
  "$M/m2c.old" "$M/m2c.new"

# ── M6 — the post-delivery clearing write never happens ─────────────────
cat > "$M/m6.old" <<'EOF'
                if ownership.clear_delivered_pending(
                    current,
                    (delivered_pending_kind, delivered_pending_since),
                ):
EOF
cat > "$M/m6.new" <<'EOF'
                if False:  # MUTATION M6: the clearing write is gone
EOF
mutation_leg "M6" daemon/services/rag_health_job.py \
  tests/unit/services/test_rag_health_job.py \
  "test_the_post_delivery_clear_removes_the_pending" \
  "$M/m6.old" "$M/m6.new"

# ── M6b — the writer clears the pending even when it cannot re-lock ─────
cat > "$M/m6b.old" <<'EOF'
                    deferred_clear = (
                        delivered_pending_kind,
                        delivered_pending_since,
                    )
EOF
cat > "$M/m6b.new" <<'EOF'
                    deferred_clear = (
                        delivered_pending_kind,
                        delivered_pending_since,
                    )
                    _m6b_state = health_probe.load_state(state_path)
                    ownership.clear_delivered_pending(
                        _m6b_state,
                        (delivered_pending_kind, delivered_pending_since),
                    )
                    health_probe.save_state_atomic(state_path, _m6b_state)
EOF
mutation_leg "M6b" daemon/services/rag_health_job.py \
  tests/unit/services/test_rag_health_job.py \
  "test_m6_the_forced_re_lock_failure_defers_the_clear" \
  "$M/m6b.old" "$M/m6b.new"

# ── the CORRUPT pending_since — the loader's int branch stops swallowing ──
cat > "$M/corrupt.old" <<'EOF'
                kwargs[field_name] = int(value)
EOF
cat > "$M/corrupt.new" <<'EOF'
                kwargs[field_name] = value  # MUTATION: the corrupt value survives
EOF
mutation_leg "CORRUPT_PENDING_SINCE" daemon/rag/health_probe.py \
  tests/unit/services/test_rag_health_job.py \
  "test_a_corrupt_pending_since_loads_as_zero" \
  "$M/corrupt.old" "$M/corrupt.new"

# ── the DANGLING marker — presence-only suppression (the F1 regression) ──
cat > "$M/dangling.old" <<'EOF'
    kind, since = payload
    if (getattr(state, "pending_notice", "") or "") != kind:
        return False
    try:
        current_since = int(getattr(state, "pending_since", 0) or 0)
    except (TypeError, ValueError):
        return False
    return current_since == int(since)
EOF
cat > "$M/dangling.new" <<'EOF'
    kind, since = payload
    return True  # MUTATION: presence-only (the dangling-marker regression)
EOF
mutation_leg "DANGLING_MARKER" daemon/rag/health_probe_ownership.py \
  tests/unit/services/test_rag_health_job.py \
  "test_a_dangling_marker_does_not_suppress_the_delivery" \
  "$M/dangling.old" "$M/dangling.new"

# ── M3 — the transport branch loses its detail cap (1418b5bf2's class) ───
#   TWO pairs: the CODE cut (the truncation is gone) and the DOCSTRING cut
#   (the constant's mention is gone) — together they turn BOTH pins RED:
#   the behavioural cap assertion AND the source-level tripwire that reads
#   the FUNCTION's own source (the docstring is part of it).
cat > "$M/m3-doc.old" <<'EOF'
    an ``authorization``/``bearer`` value, URL userinfo, a raw response body,
    or anything longer than :data:`MAX_REASON_DETAIL_CHARS` of detail.
EOF
cat > "$M/m3-doc.new" <<'EOF'
     an ``authorization``/``bearer`` value, URL userinfo, a raw response body,
     or anything longer than the detail cap.
EOF
cat > "$M/m3-code.old" <<'EOF'
        if len(trimmed) > MAX_REASON_DETAIL_CHARS:
            trimmed = trimmed[: MAX_REASON_DETAIL_CHARS - 3].rstrip() + "..."
        return f"{kind}: {trimmed}" if trimmed else kind
EOF
cat > "$M/m3-code.new" <<'EOF'
        return f"{kind}: {trimmed}" if trimmed else kind  # MUTATION M3: no cap
EOF
mutation_leg "M3" daemon/rag/health_probe.py \
  tests/unit/rag/test_rag_health_probe.py \
  "test_sanitize_reason_transport_branch" \
  "$M/m3-doc.old" "$M/m3-doc.new" \
  "$M/m3-code.old" "$M/m3-code.new"

# ── M4 — the sanitiser returns the RAW text (the vacuous :164 regression) ─
cat > "$M/m4.old" <<'EOF'
    text = _collapse_ws(raw)
    if not text:
        return ""

    text = _redact_secrets(text, secrets)
EOF
cat > "$M/m4.new" <<'EOF'
    text = _collapse_ws(raw)
    if not text:
        return ""
    return text  # MUTATION M4: the sanitiser returns the RAW text

    text = _redact_secrets(text, secrets)
EOF
mutation_leg "M4" daemon/rag/health_probe.py \
  tests/unit/rag/test_rag_health_probe.py \
  "test_sanitize_reason_redacts_authorization_and_bearer" \
  "$M/m4.old" "$M/m4.new"

# ── I1c — the INVISIBLE policy edit (JOB_IDLE_POLICIES, no call site) ────
cat > "$M/i1c.old" <<'EOF'
    "checkpoint_cleanup": IdlePolicy.IDLE_GATED,
EOF
cat > "$M/i1c.new" <<'EOF'
    "checkpoint_cleanup": IdlePolicy.UN_GATED,  # MUTATION I1c
EOF
gate_mutation_leg "I1c" daemon/services/maintenance.py \
  "$M/i1c.old" "$M/i1c.new" \
  "i1_a_rows" "i1_policy_tables"

# ── I1c-sibling — the INVISIBLE staleness-table edit (the old norm hid it) ─
cat > "$M/i1cs.old" <<'EOF'
    "checkpoint_cleanup": 24.0,
EOF
cat > "$M/i1cs.new" <<'EOF'
    "checkpoint_cleanup": 48.0,  # MUTATION I1c-sibling
EOF
gate_mutation_leg "I1C_SIBLING" daemon/services/maintenance.py \
  "$M/i1cs.old" "$M/i1cs.new" \
  "i1_a_rows" "i1_policy_tables"

# ── I1E — a FAST TICK planted on an EXISTING registration ────────────────
# The X-A2 blind spot: the fast-tick keyword used to be parsed at the call
# site and DISCARDED, so a fast tick planted on one of the 15 legacy rows
# left EVERY rule GREEN.  The tenth compared field
# (``check_interval_seconds``) closes it: the planted row's resolved
# interval ("none" → "60") differs from the baseline ⇒ ``i1_a_rows`` RED.
cat > "$M/i1e.old" <<'EOF'
            "malloc_trim",
            min_interval_hours=1.0,
EOF
cat > "$M/i1e.new" <<'EOF'
            "malloc_trim",
            min_interval_hours=1.0, check_interval_seconds=60,  # MUTATION I1E
EOF
gate_mutation_leg "I1E" daemon/manager.py \
  "$M/i1e.old" "$M/i1e.new" \
  "i1_a_rows"

# ── I1d — a registration in a NEW file (the discovery hole) ──────────────
new_file_gate_leg "I1D" daemon/rogue_probe.py \
  "i1_a_row_count" "i1_a_name_set" "i1_registration_files"

# ══════════════════════════════════════════════════════════════════════════
# the verdict
# ══════════════════════════════════════════════════════════════════════════
restore_all
MUTATED_FILES=()
CREATED_FILES=()

# ══════════════════════════════════════════════════════════════════════════
# F11 (EXECUTED) — the pack leaves NOTHING inside the worktree
# ══════════════════════════════════════════════════════════════════════════
# The out-of-tree scratch mechanism above is asserted here by RUNNING it, not
# by a comment: the verification view is `git status --porcelain --ignored`
# (the default porcelain view CANNOT see a GITIGNORED artefact — exactly why
# the earlier in-tree pytest scratch was invisible).  The baseline was taken
# BEFORE the pack's own work started, so this leg blames only what THIS run
# leaves behind: a mutated file not restored, a `.packbak` stray, a pytest
# cache/scratch dir, anything.
if ! git rev-parse --is-inside-work-tree > /dev/null 2>&1; then
  echo "F11: not inside a git worktree — the residue check cannot run  [FAIL]"
  echo "RESULT: FAIL"
  exit 1
fi
F11_AFTER="$SCRATCH_ROOT/f11-status-after.txt"
git status --porcelain --ignored > "$F11_AFTER" 2>&1
if ! diff -u "$F11_BASELINE" "$F11_AFTER" > "$SCRATCH_ROOT/f11-status-diff.txt"; then
  echo ""
  echo "F11: THE PACK LEFT RESIDUE INSIDE THE WORKTREE  [FAIL]" >&2
  echo "     (git status --porcelain --ignored changed during the run)" >&2
  cat "$SCRATCH_ROOT/f11-status-diff.txt" >&2
  echo "RESULT: FAIL"
  exit 1
fi
echo ""
echo "--- F11: no residue inside the worktree (git status --porcelain --ignored unchanged) ---"

if [ "$MUTATION_FAILURES" -ne 0 ]; then
  echo ""
  echo "MUTATION CEREMONY: ${MUTATION_FAILURES} leg(s) FAILED — a pin that is not mutation-proven proves nothing"
  echo "RESULT: FAIL"
  exit 1
fi

echo ""
echo "MUTATION CEREMONY: all 17 legs turned RED when planted and GREEN when restored"
echo "SUMMARY: the GREEN baseline + the committed enumerator gate + the LEG 8 harness leg + the mutation ceremony + the F11 residue leg"
echo "NOTE: LEG 9 (the REAL send to a TEST room + the operator's ari-seat DM) stays OPERATOR-GATED"
echo "      and is NOT discharged by this pack — THE GATE MUST NEVER CLOSE ON LEG 1–8 ALONE."
echo "RESULT: PASS"
exit 0
