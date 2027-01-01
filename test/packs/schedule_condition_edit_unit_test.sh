#!/usr/bin/env bash
# =============================================================================
# Test Pack: schedule_condition_edit_unit_test
#
# Lane: feature/op-instruments-schedule (schedule-condition-edit) — base
#       c55cf0ef0a839e23413cc431a32ebbbf2d677398.
#
# WHAT IT PINS
#   The schedule FIRE-CONDITION update channel — the FIRST-CLASS condition
#   channel on all three surfaces (the agent tool / the canonical service
#   payload / the REST request model), the ONE validation path, the VERB
#   derivation (a condition edit is fenced as the condition-edit family, not
#   the looser update family), the SYSTEM-ROW fence inherited by the agent
#   tool, and the DURABILITY of an agent-owned condition across the boot
#   seeder.
#
#   LEG 1 (the lane's own acceptance legs)
#     tests/unit/test_schedule_condition_edit.py                      39 nodes
#   LEG 2 (the pre-existing scheduling pins — the regression set)
#     tests/unit/routers/test_schedules_condition_rest.py
#     tests/unit/test_system_owned_write_guard.py
#     tests/unit/tools/test_tool_full_doc_scheduling.py
#     tests/unit/tools/test_module_level_inputs_a.py                   83 nodes
#
#   Total: 122 nodes (mechanical --collect-only census at this freeze —
#   re-verified at this base: 122 collected, RC=0, 0 collection errors;
#   per-leg 39 / 83; slicing proof OK).
#
# CONTRACT (house shape)
#   - Dual-layer timeout: inner timeout 280; caller wraps with 300.
#   - Serial + deterministic: -p no:xdist -p no:randomly.
#   - PER-VARIABLE env scrub (a POSTGRES_* glob is a SILENT NO-OP in bash).
#   - ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 + ENSEMBLE_RAM_GUARD=0 pinned
#     EXPLICITLY (from a daemon-child shell either sweep kills live tool
#     execs).
#   - PYTHONDONTWRITEBYTECODE=1 + PYTHONPATH="$PWD" + the pytest scratch
#     root OUTSIDE the tree (-p no:cacheprovider leaves NO scratch inside).
#   - The IMPORT GUARD: daemon.__file__ must start with the tree under test.
#   - SLICING PROOF: re-derives the node count with --collect-only, FAILS on
#     drift (a pack that silently runs a different node set is inadmissible).
#   - TIMEOUT (exit 124) is checked BEFORE the vacuous-verdict guard.
#   - VACUOUS-VERDICT GUARD: zero passed or no summary line = FAIL.
#   - Output: RESULT: PASS|FAIL|TIMEOUT. Exit: 0/1/124.
#
# HERMETIC: no daemon boot, no live DB, no network, no systemctl, no
# live-shaped path, no env write.  The fixture is AGENT-OWNED (its config
# carries NO system_key); the LIVE system row is never read or asserted on.
# =============================================================================
set -u

PACK_NAME="schedule_condition_edit_unit_test"
EXPECTED_NODES=122

echo "=== Test Pack: ${PACK_NAME} ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (cannot cd to ${PROJECT_DIR})"; exit 1; }

PYTHON_BIN="${PYTHON_BIN:-$PROJECT_DIR/.venv/bin/python}"
if [ ! -x "$PYTHON_BIN" ]; then
  echo "FATAL: python not found at $PYTHON_BIN" >&2
  echo "RESULT: FAIL"
  exit 1
fi

ACCEPTANCE_FILES=(
  tests/unit/test_schedule_condition_edit.py
)

REGRESSION_FILES=(
  tests/unit/routers/test_schedules_condition_rest.py
  tests/unit/test_system_owned_write_guard.py
  tests/unit/tools/test_tool_full_doc_scheduling.py
  tests/unit/tools/test_module_level_inputs_a.py
)

ALL_FILES=("${ACCEPTANCE_FILES[@]}" "${REGRESSION_FILES[@]}")

for f in "${ALL_FILES[@]}"; do
  if [ ! -f "$f" ]; then
    echo "FATAL: required test file missing: $f" >&2
    echo "RESULT: FAIL"
    exit 1
  fi
done

# PER-VARIABLE scrub — every name spelled out (the `env -u POSTGRES_*`
# family glob is a SILENT NO-OP in bash: bash does not glob env names).
SCRUB=(
  -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_USER -u POSTGRES_PASSWORD
  -u POSTGRES_DB -u POSTGRES_URL -u DATABASE_URL -u ENSEMBLE_DB_DSN
  -u SSL_CERT_FILE -u SSL_CERT_DIR
  -u OPENAI_API_KEY
  -u ENSEMBLE_AUTH_ENABLED -u ENSEMBLE_AUTH_ISSUER -u ENSEMBLE_AUTH_CLIENT_ID
  -u ENSEMBLE_AUTH_CLIENT_SECRET -u ENSEMBLE_AUTH_DISCOVERY_URL
  -u ENSEMBLE_AUTH_ALLOWED_ORIGINS -u ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE
  -u ENSEMBLE_BASH_TRACKING_ID
  -u ENSEMBLE_SELF_ENV
)

# NORMALISE, never refuse: the host's ambient ENSEMBLE_SELF_ENV is `live`
# (measured on this host) and every PACKS.md Invocation cell runs
# `cd $WT && timeout 300 bash test/packs/<script>.sh` with NO prefix.
export ENSEMBLE_SELF_ENV=dev
if [ "${ENSEMBLE_SELF_ENV:-}" != "dev" ]; then
  echo "FENCE FAILURE: ENSEMBLE_SELF_ENV='${ENSEMBLE_SELF_ENV:-<unset>}' — this pack requires 'dev'." >&2
  echo "RESULT: FAIL (env fence)"
  exit 1
fi

# The pytest scratch root lives OUTSIDE the tree under test.
SCRATCH_ROOT="$(mktemp -d)"
trap 'rm -rf "$SCRATCH_ROOT"' EXIT

# IMPORT GUARD: the tree under test must be the one that answers.
IMPORT_OUT="$(mktemp)"
env "${SCRUB[@]}" \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_RAM_GUARD=0 \
  ENSEMBLE_SELF_ENV=dev \
  PYTHONDONTWRITEBYTECODE=1 \
  PYTHONPATH="$PROJECT_DIR" \
  "$PYTHON_BIN" -c 'import daemon; print(daemon.__file__)' > "$IMPORT_OUT" 2>&1
if ! grep -q "^${PROJECT_DIR}/" "$IMPORT_OUT"; then
  echo "IMPORT GUARD FAILURE: daemon.__file__ is not under ${PROJECT_DIR}:" >&2
  cat "$IMPORT_OUT" >&2
  rm -f "$IMPORT_OUT"
  echo "RESULT: FAIL (import guard)"
  exit 1
fi
rm -f "$IMPORT_OUT"
echo "IMPORT GUARD: OK"

echo
echo "--- slicing proof: --collect-only over the declared file set ---"
COLLECT_OUT="$(mktemp)"
timeout 120 env \
  "${SCRUB[@]}" \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_RAM_GUARD=0 \
  ENSEMBLE_SELF_ENV=dev \
  PYTHONDONTWRITEBYTECODE=1 \
  ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH_ROOT" \
  PYTHONPATH="$PROJECT_DIR" \
  "$PYTHON_BIN" -m pytest \
    -p no:randomly \
    -p no:xdist \
    --collect-only \
    -q \
    --color=no \
    "${ALL_FILES[@]}" > "$COLLECT_OUT" 2>&1
COLLECT_EXIT="$?"
COLLECTED="$(grep -oE '^[0-9]+ tests? collected' "$COLLECT_OUT" | head -1 | grep -oE '^[0-9]+')"

if [ "$COLLECT_EXIT" -ne 0 ]; then
  echo "SLICING PROOF: FAIL (collection exit=$COLLECT_EXIT)"
  tail -25 "$COLLECT_OUT"
  rm -f "$COLLECT_OUT"
  echo "RESULT: FAIL (slicing proof)"
  exit 1
fi
if [ -z "$COLLECTED" ]; then
  echo "SLICING PROOF: FAIL (VACUOUS — no 'collected' summary line)"
  tail -25 "$COLLECT_OUT"
  rm -f "$COLLECT_OUT"
  echo "RESULT: FAIL (slicing proof)"
  exit 1
fi
if [ "$COLLECTED" -ne "$EXPECTED_NODES" ]; then
  echo "SLICING PROOF: FAIL (node-count drift: expected $EXPECTED_NODES, collected $COLLECTED)"
  rm -f "$COLLECT_OUT"
  echo "RESULT: FAIL (slicing proof)"
  exit 1
fi
echo "SLICING PROOF: OK ($COLLECTED nodes collected, expected $EXPECTED_NODES)"
rm -f "$COLLECT_OUT"

run_leg () {
  local label="$1"; shift
  echo
  echo "--- ${label} ---"
  local out
  out="$(mktemp)"
  timeout 280 env \
    "${SCRUB[@]}" \
    ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
    ENSEMBLE_RAM_GUARD=0 \
    ENSEMBLE_SELF_ENV=dev \
    PYTHONDONTWRITEBYTECODE=1 \
    ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH_ROOT" \
    PYTHONPATH="$PROJECT_DIR" \
    "$PYTHON_BIN" -m pytest \
      -q \
      -p no:randomly \
      -p no:xdist \
      --tb=short \
      --color=no \
      "$@" 2>&1 | tee "$out"
  local code="${PIPESTATUS[0]}"
  local summary
  summary="$(grep -E '[0-9]+ (passed|failed|error|skipped|deselected)' "$out" | tail -1)"
  local passed
  passed="$(printf '%s\n' "$summary" | grep -oE '[0-9]+ passed' | head -1 | grep -oE '^[0-9]+')"
  rm -f "$out"

  # TIMEOUT wins over the vacuous-verdict guard (a killed pytest produces NO
  # summary line at all, so the vacuous guard would mask a real timeout).
  if [ "$code" -eq 124 ]; then
    echo "LEG ${label}: TIMEOUT"
    return 124
  fi
  if [ -z "$summary" ]; then
    echo "LEG ${label}: FAIL (VACUOUS — pytest produced NO summary: the suite did not run)"
    return 1
  fi
  if [ -z "$passed" ] || [ "$passed" -eq 0 ]; then
    echo "LEG ${label}: FAIL (VACUOUS — zero tests passed: '${summary}')"
    return 1
  fi
  echo "LEG ${label}: ${summary}"
  if [ "$code" -ne 0 ]; then
    return 1
  fi
  return 0
}

LEG1_RC=0
LEG2_RC=0
run_leg "1 (acceptance)" "${ACCEPTANCE_FILES[@]}" || LEG1_RC=$?
run_leg "2 (regression)" "${REGRESSION_FILES[@]}" || LEG2_RC=$?

if [ "$LEG1_RC" -eq 124 ] || [ "$LEG2_RC" -eq 124 ]; then
  echo
  echo "RESULT: TIMEOUT"
  exit 124
fi
if [ "$LEG1_RC" -ne 0 ] || [ "$LEG2_RC" -ne 0 ]; then
  echo
  echo "RESULT: FAIL (leg1 rc=$LEG1_RC, leg2 rc=$LEG2_RC)"
  exit 1
fi

echo
echo "RESULT: PASS"
exit 0
