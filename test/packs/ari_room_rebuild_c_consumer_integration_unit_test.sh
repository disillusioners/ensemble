#!/usr/bin/env bash
# =============================================================================
# Test Pack: ari_room_rebuild_c_consumer_integration_unit_test
#
# ARI ROOM REBUILD M5 — pack C of 3: legacy pins + consumer + router +
# integration + created broadcast.
#
# WHAT IT PINS (per-file node counts = mechanical `--collect-only` census)
#   tests/unit/repositories/test_room_repository.py                   (all)
#   tests/unit/repositories/test_room_system_room_global.py           (all)
#   tests/unit/test_router_scope_manifest.py                         (all)
#   tests/unit/tools/test_room_tools.py                              (all)
#   tests/unit/tools/test_room_default_system_room.py                 (all)
#   tests/unit/tools/test_room_rejoin.py                             (all)
#   tests/unit/tools/test_module_level_inputs_c.py                    (all)
#   tests/unit/tools/test_pok_gate_tool_unit.py::TestToolRegistration (all)
#   tests/unit/routers/test_room_seat_inventory_api.py               (all)
#   tests/unit/services/test_ari_room_rebuild_integration.py          (all)
#   tests/unit/repositories/test_room_created_broadcast.py            (all)
#   Total: 243 nodes.
# =============================================================================
set -u

PACK_NAME="ari_room_rebuild_c_consumer_integration_unit_test"
EXPECTED_NODES=243

echo "=== Test Pack: ${PACK_NAME} ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (cannot cd to ${PROJECT_DIR})"; exit 1; }

PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"
if [ ! -x "$PYTHON_BIN" ]; then
  echo "FATAL: .venv/bin/python not found at $PYTHON_BIN" >&2
  echo "RESULT: FAIL"
  exit 1
fi

UNIT_FILES=(
  tests/unit/repositories/test_room_repository.py
  tests/unit/repositories/test_room_system_room_global.py
  tests/unit/test_router_scope_manifest.py
  tests/unit/tools/test_room_tools.py
  tests/unit/tools/test_room_default_system_room.py
  tests/unit/tools/test_room_rejoin.py
  tests/unit/tools/test_module_level_inputs_c.py
  "tests/unit/tools/test_pok_gate_tool_unit.py::TestToolRegistration"
  tests/unit/routers/test_room_seat_inventory_api.py
  tests/unit/services/test_ari_room_rebuild_integration.py
  tests/unit/repositories/test_room_created_broadcast.py
)

for f in "${UNIT_FILES[@]}"; do
  # Node selectors (file::TestClass) are not files; strip the selector.
  base="${f%%::*}"
  if [ ! -f "$base" ]; then
    echo "FATAL: required test file missing: $base" >&2
    echo "RESULT: FAIL"
    exit 1
  fi
done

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

export ENSEMBLE_SELF_ENV=dev
if [ "${ENSEMBLE_SELF_ENV:-}" != "dev" ]; then
  echo "FENCE FAILURE: ENSEMBLE_SELF_ENV='${ENSEMBLE_SELF_ENV:-<unset>}' — this pack requires 'dev'." >&2
  echo "RESULT: FAIL (env fence)"
  exit 1
fi

FAKE_HOME="$(mktemp -d)"
IMPORT_GUARD_LOG="$FAKE_HOME/import-guard.log"
env "${SCRUB[@]}" HOME="$FAKE_HOME" PYTHONPATH="$PROJECT_DIR" PYTHONDONTWRITEBYTECODE=1 \
  "$PYTHON_BIN" - "$PROJECT_DIR" >"$IMPORT_GUARD_LOG" 2>&1 <<'GUARDEOF'
import os, sys
project_dir = os.path.realpath(sys.argv[1])
try:
    import daemon
except Exception as exc:
    sys.stderr.write(f"IMPORT GUARD: FAIL - 'import daemon' raised: {exc!r}\n")
    sys.exit(1)
pkg_dir = os.path.realpath(os.path.dirname(daemon.__file__))
expected = os.path.join(project_dir, "daemon")
if pkg_dir != expected:
    sys.stderr.write(f"IMPORT GUARD: FAIL - daemon resolved to {pkg_dir}, expected {expected}\n")
    sys.exit(1)
sys.stderr.write(f"IMPORT GUARD: PASS - import daemon resolved under {project_dir}\n")
GUARDEOF
IMPORT_GUARD_RC=$?
if [ "$IMPORT_GUARD_RC" -ne 0 ]; then
  echo "IMPORT GUARD FAILED (rc=$IMPORT_GUARD_RC)"
  cat "$IMPORT_GUARD_LOG" >&2
  rm -rf "$FAKE_HOME"
  echo "RESULT: FAIL (import guard)"
  exit 1
fi
rm -rf "$FAKE_HOME"

echo
echo "--- slicing proof: --collect-only over the declared file set ---"
COLLECT_OUT="$(mktemp)"
SCRATCH_ROOT="$(mktemp -d)"
timeout 120 env \
  "${SCRUB[@]}" \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_RAM_GUARD=0 \
  ENSEMBLE_SELF_ENV=dev \
  PYTHONDONTWRITEBYTECODE=1 \
  PYTHONPATH="$PROJECT_DIR" \
  "$PYTHON_BIN" -m pytest \
    -p no:cacheprovider \
    -p no:randomly \
    -p no:xdist \
    --collect-only \
    -q \
    --color=no \
    --basetemp="$SCRATCH_ROOT/bt" \
    "${UNIT_FILES[@]}" > "$COLLECT_OUT" 2>&1
COLLECT_EXIT="$?"
COLLECTED="$(grep -oE '^[0-9]+ tests? collected' "$COLLECT_OUT" | head -1 | grep -oE '^[0-9]+')"

if [ "$COLLECT_EXIT" -ne 0 ]; then
  echo "SLICING PROOF: FAIL (collection exit=$COLLECT_EXIT)"
  tail -25 "$COLLECT_OUT"
  rm -f "$COLLECT_OUT"; rm -rf "$SCRATCH_ROOT"
  echo "RESULT: FAIL (slicing proof)"
  exit 1
fi
if [ -z "$COLLECTED" ]; then
  echo "SLICING PROOF: FAIL (VACUOUS - no 'collected' summary line)"
  tail -25 "$COLLECT_OUT"
  rm -f "$COLLECT_OUT"; rm -rf "$SCRATCH_ROOT"
  echo "RESULT: FAIL (slicing proof)"
  exit 1
fi
if [ "$COLLECTED" -ne "$EXPECTED_NODES" ]; then
  echo "SLICING PROOF: FAIL (node-count drift: expected $EXPECTED_NODES, collected $COLLECTED)"
  rm -f "$COLLECT_OUT"; rm -rf "$SCRATCH_ROOT"
  echo "RESULT: FAIL (slicing proof)"
  exit 1
fi
echo "SLICING PROOF: OK ($COLLECTED nodes collected, expected $EXPECTED_NODES)"
rm -f "$COLLECT_OUT"

echo
echo "--- pack C: legacy pins + consumer + router + integration ---"
OUT="$(mktemp)"
timeout 280 env \
  "${SCRUB[@]}" \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_RAM_GUARD=0 \
  ENSEMBLE_SELF_ENV=dev \
  PYTHONDONTWRITEBYTECODE=1 \
  PYTHONPATH="$PROJECT_DIR" \
  "$PYTHON_BIN" -m pytest \
    -q \
    -p no:cacheprovider \
    -p no:randomly \
    -p no:xdist \
    --tb=short \
    --color=no \
    --basetemp="$SCRATCH_ROOT/bt" \
    "${UNIT_FILES[@]}" 2>&1 | tee "$OUT"
PYTEST_EXIT="${PIPESTATUS[0]}"

SUMMARY="$(grep -E '[0-9]+ (passed|failed|error|skipped|deselected)' "$OUT" | tail -1)"
PASSED="$(printf '%s\n' "$SUMMARY" | grep -oE '[0-9]+ passed' | head -1 | grep -oE '^[0-9]+')"
rm -f "$OUT"

if [ "$PYTEST_EXIT" -eq 124 ]; then
  rm -rf "$SCRATCH_ROOT"
  echo
  echo "RESULT: TIMEOUT"
  exit 124
fi
if [ -z "$SUMMARY" ]; then
  rm -rf "$SCRATCH_ROOT"
  echo
  echo "RESULT: FAIL (VACUOUS - pytest produced NO summary: the suite did not run)"
  exit 1
fi
if [ -z "$PASSED" ] || [ "$PASSED" -eq 0 ]; then
  rm -rf "$SCRATCH_ROOT"
  echo
  echo "RESULT: FAIL (VACUOUS - zero tests passed: '${SUMMARY}')"
  exit 1
fi
echo "SUMMARY: ${SUMMARY}"

rm -rf "$SCRATCH_ROOT"

case "$PYTEST_EXIT" in
  0)
    echo "RESULT: PASS"
    exit 0
    ;;
  124)
    echo "RESULT: TIMEOUT"
    exit 124
    ;;
  *)
    echo "RESULT: FAIL (pytest exit=$PYTEST_EXIT)"
    exit 1
    ;;
esac
