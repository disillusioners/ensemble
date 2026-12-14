#!/usr/bin/env bash
# =============================================================================
# Test Pack: chat_bound_supersession_fence
#
# Lane: feature/chat-bound-instance-lifecycle (PHASE 8 — the tests + the pack
#       registration). Registered in `.agents/tester/PACKS.md` as SEVEN rows
#       (§10.4), each naming its legs; this ONE script runs the lane.
#
# WHAT IT PINS (the twelve PHASE-8 pin files)
#   tests/unit/test_supersession_fence.py
#   tests/unit/test_supersession_enumeration.py
#   tests/unit/test_supersession_refusal.py
#   tests/unit/test_supersession_standing_duty.py
#   tests/unit/test_supersession_model_ddl.py
#   tests/unit/test_supersession_record.py
#   tests/unit/test_supersession_release.py
#   tests/unit/test_supersession_reconcile.py
#   tests/unit/test_supersession_new_race.py
#   tests/unit/test_supersession_healer_isolation.py
#   tests/unit/test_supersession_kill_switch.py
#   tests/unit/test_supersession_metrics.py
#   + the lane-local helper `tests/unit/_supersession_testkit.py` (never
#     collected — it is a module, not a test).
#
# LANE: in-memory SQLite; NO DB, NO NETWORK, NO DAEMON BOOT. The single
#   `-m postgres` test (`test_supersession_model_ddl.py::TestPostgresJsonbRoundTrip`)
#   is EXCLUDED by the repo addopts; it is the PG lane's own leg.
#
# CONTRACT (doc 03 §Q7.5 + the PHASE-8 brief — the fences are CARRIED HERE)
#   - PER-VARIABLE env scrub (a `POSTGRES_*` glob in `env -u` is a SILENT
#     NO-OP — bash does not glob env-var names).
#   - ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 pinned EXPLICITLY (never
#     `env -u` on it: stripping the ambient guard makes the frozen-binary
#     boot sweep SIGTERM/SIGKILL live processes).
#   - PYTHONDONTWRITEBYTECODE=1, a NON-VOLATILE scratch root, PYTHONPATH="$PWD",
#     PYTHON_BIN overridable, SERIAL (`-p no:xdist -p no:randomly`).
#   - SLICING PROOF: every declared file must collect ≥1 node; a pack that
#     silently runs a different (or empty) node set is inadmissible.
#   - VACUOUS-VERDICT GUARD: zero passed tests or no summary line = FAIL.
#   - Output: header, pytest body, `RESULT: PASS|FAIL|TIMEOUT`.
#   - Exit: 0 PASS / 1 FAIL / 124 TIMEOUT.
# =============================================================================
set -u

PACK_NAME="chat_bound_supersession_fence"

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
  tests/unit/test_supersession_fence.py
  tests/unit/test_supersession_enumeration.py
  tests/unit/test_supersession_refusal.py
  tests/unit/test_supersession_standing_duty.py
  tests/unit/test_supersession_model_ddl.py
  tests/unit/test_supersession_record.py
  tests/unit/test_supersession_release.py
  tests/unit/test_supersession_reconcile.py
  tests/unit/test_supersession_new_race.py
  tests/unit/test_supersession_healer_isolation.py
  tests/unit/test_supersession_kill_switch.py
  tests/unit/test_supersession_metrics.py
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
  -u PG_TEST_HOST -u PG_TEST_PORT -u PG_TEST_USER -u PG_TEST_PASSWORD
  -u PG_TEST_DB
  -u SSL_CERT_FILE -u SSL_CERT_DIR
  -u OPENAI_API_KEY -u OPENAI_BASE_URL -u OPENAI_MODEL
  -u ENSEMBLE_AUTH_ENABLED -u ENSEMBLE_AUTH_ISSUER -u ENSEMBLE_AUTH_CLIENT_ID
  -u ENSEMBLE_AUTH_CLIENT_SECRET -u ENSEMBLE_AUTH_DISCOVERY_URL
  -u ENSEMBLE_AUTH_ALLOWED_ORIGINS -u ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE
  -u ENSEMBLE_BASH_TRACKING_ID
)

# ── a NON-VOLATILE scratch root (never a HOME-derived live-shaped path) ───
SCRATCH_ROOT="${PACK_SCRATCH_ROOT:-/tmp/chat-bound-supersession-fence-pack}"
mkdir -p "$SCRATCH_ROOT" || { echo "RESULT: FAIL (cannot create $SCRATCH_ROOT)"; exit 1; }
FAKE_HOME="$SCRATCH_ROOT/fake-home"
mkdir -p "$FAKE_HOME" && chmod 700 "$FAKE_HOME"

echo "--- interpreter: $PYTHON_BIN"
echo "--- scratch root: $SCRATCH_ROOT"

# ── SLICING PROOF: every declared file must collect ≥1 node ──────────────
echo "--- collect-only slicing proof ---"
COLLECT_OUT="$SCRATCH_ROOT/collect.txt"
timeout 120 env \
  "${SCRUB[@]}" \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  PYTHONDONTWRITEBYTECODE=1 \
  HOME="$FAKE_HOME" \
  PYTHONPATH="$PWD" \
  "$PYTHON_BIN" -m pytest --collect-only -q -p no:xdist -p no:randomly \
    "${UNIT_FILES[@]}" > "$COLLECT_OUT" 2>&1
COLLECT_RC=$?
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
echo "--- slicing proof OK (12 files collected) ---"

echo
echo "--- chat-bound supersession fence: the twelve pin files ---"
OUT="$SCRATCH_ROOT/run.txt"
timeout 600 env \
  "${SCRUB[@]}" \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_SELF_ENV=dev \
  PYTHONDONTWRITEBYTECODE=1 \
  HOME="$FAKE_HOME" \
  PYTHONPATH="$PWD" \
  PYTEST_TIMEOUT=300 \
  "$PYTHON_BIN" -m pytest \
    -q \
    -p no:xdist \
    -p no:randomly \
    --tb=short \
    "${UNIT_FILES[@]}" 2>&1 | tee "$OUT"

EXIT_CODE=${PIPESTATUS[0]}

if [ "$EXIT_CODE" -eq 124 ]; then
  echo "RESULT: TIMEOUT"
  exit 124
fi

# ── VACUOUS-VERDICT GUARD ────────────────────────────────────────────────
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

if [ "$EXIT_CODE" -eq 0 ]; then
  echo "RESULT: PASS"
  exit 0
fi

echo "RESULT: FAIL"
exit 1
