#!/usr/bin/env bash
# =============================================================================
# Test Pack: edit_file_flexibility_unit_test
#
# Lane: feature/edit-file-flexibility (base `3b71dd0c3`) — Phase A + B of the
#       edit_file flexibility + reliability commission.
#
# WHAT IT PINS
#   tests/unit/test_edit_file_flexibility.py  (120 nodes)
#   tests/unit/test_filesystem_write_race_fix.py (42 nodes)
#   tests/unit/test_filesystem_absolute_path.py (31 nodes)
#   tests/test_prompt_artifact_guards.py (36 nodes)
#   Total: 229 nodes (mechanical `--collect-only` census at this freeze).
#
# CONTRACT (house shape — mirrors pok_gate_prompt_mutations_scratch_unit_test.sh)
#   - Dual-layer timeout: inner `timeout 280`; caller wraps with 300.
#   - Serial + deterministic: `-p no:xdist -p no:randomly`.
#   - PER-VARIABLE env scrub.
#   - ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 pinned EXPLICITLY.
#   - ENSEMBLE_SELF_ENV normalised to `dev`.
#   - PYTHONDONTWRITEBYTECODE=1 on every child.
#   - This worktree has NO venv; the main checkout's venv is the fallback.
#     `import daemon` from the worktree still resolves to the WORKTREE daemon/.
#   - SLICING PROOF: --collect-only counting `::` node-id lines.
#   - VACUOUS-VERDICT GUARD.
#   - Exit: 0 PASS / 1 FAIL / 124 TIMEOUT.
# =============================================================================
set -u

PACK_NAME="edit_file_flexibility_unit_test"
EXPECTED_NODES=229

echo "=== Test Pack: ${PACK_NAME} ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (cannot cd to ${PROJECT_DIR})"; exit 1; }

PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="/home/nea/ensemble-src/.venv/bin/python"
fi
if [ ! -x "$PYTHON_BIN" ]; then
  echo "FATAL: no usable .venv/bin/python found" >&2
  echo "RESULT: FAIL"
  exit 1
fi

"$PYTHON_BIN" -c 'import daemon, os, sys; sys.exit(0 if os.path.realpath(daemon.__file__).startswith(os.path.realpath(sys.argv[1]) + os.sep) else 1)' "$PROJECT_DIR" || { echo "FENCE FAILURE: import daemon does not resolve under ${PROJECT_DIR} (foreign tree)" >&2; echo "RESULT: FAIL (import fence)"; exit 1; }

UNIT_FILES=(
  tests/unit/test_edit_file_flexibility.py
  tests/unit/test_filesystem_write_race_fix.py
  tests/unit/test_filesystem_absolute_path.py
  tests/test_prompt_artifact_guards.py
)

for f in "${UNIT_FILES[@]}"; do
  if [ ! -f "$f" ]; then
    echo "FATAL: required input missing: $f" >&2
    echo "RESULT: FAIL"
    exit 1
  fi
done

SCRUB=(
  -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_USER -u POSTGRES_PASSWORD
  -u POSTGRES_DB -u POSTGRES_URL -u DATABASE_URL -u ENSEMBLE_DB_DSN
  -u SSL_CERT_FILE -u SSL_CERT_DIR
  -u OPENAI_API_KEY
  -u SYSTEM_ENCRYPTION_KEY
  -u PLANE_MCP_API_KEY
  -u EMBEDDING_API_KEY
  -u SKILL_EVOLUTION_EMBEDDING_API_KEY
  -u BLUEPRINT_EMBEDDING_API_KEY
  -u LIGHTRAG_API_KEY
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

echo
echo "--- slicing proof: --collect-only over the declared file set ---"
COLLECT_OUT="$(mktemp)"
timeout 120 env \
  "${SCRUB[@]}" \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_SELF_ENV=dev \
  PYTHONDONTWRITEBYTECODE=1 \
  "$PYTHON_BIN" -m pytest \
    -p no:randomly \
    -p no:xdist \
    --collect-only \
    -q \
    --color=no \
    "${UNIT_FILES[@]}" > "$COLLECT_OUT" 2>&1
COLLECT_EXIT="$?"
COLLECTED="$(grep -c '::' "$COLLECT_OUT" || true)"
COLLECT_SUMMARY="$(grep -oE '^[0-9]+ tests? collected' "$COLLECT_OUT" | head -1 | grep -oE '^[0-9]+')"

if [ "$COLLECT_EXIT" -ne 0 ]; then
  echo "SLICING PROOF: FAIL (collection exit=$COLLECT_EXIT)"
  tail -25 "$COLLECT_OUT"
  rm -f "$COLLECT_OUT"
  echo "RESULT: FAIL (slicing proof)"
  exit 1
fi
if [ -z "$COLLECTED" ] || [ "$COLLECTED" -eq 0 ]; then
  echo "SLICING PROOF: FAIL (VACUOUS — zero '::' node-id lines in the census)"
  tail -25 "$COLLECT_OUT"
  rm -f "$COLLECT_OUT"
  echo "RESULT: FAIL (slicing proof)"
  exit 1
fi
if [ -n "$COLLECT_SUMMARY" ] && [ "$COLLECT_SUMMARY" -ne "$COLLECTED" ]; then
  echo "SLICING PROOF: FAIL (census disagreement: $COLLECTED node-id lines vs pytest's '$COLLECT_SUMMARY collected')"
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

echo
OUT="$(mktemp)"
timeout 280 env \
  "${SCRUB[@]}" \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_SELF_ENV=dev \
  PYTHONDONTWRITEBYTECODE=1 \
  PYTEST_TIMEOUT=280 \
  "$PYTHON_BIN" -m pytest \
    -q \
    -p no:randomly \
    -p no:xdist \
    --tb=short \
    --ff \
    --color=no \
    --override-ini="timeout=120" \
    "${UNIT_FILES[@]}" 2>&1 | tee "$OUT"
PYTEST_EXIT="${PIPESTATUS[0]}"

SUMMARY="$(grep -E '[0-9]+ (passed|failed|error|skipped|deselected)' "$OUT" | tail -1)"
PASSED="$(printf '%s\n' "$SUMMARY" | grep -oE '[0-9]+ passed' | head -1 | grep -oE '^[0-9]+')"
rm -f "$OUT"

if [ "$PYTEST_EXIT" -eq 124 ]; then
  echo
  echo "RESULT: TIMEOUT"
  exit 124
fi

if [ -z "$SUMMARY" ]; then
  echo
  echo "RESULT: FAIL (VACUOUS — pytest produced NO summary: the suite did not run)"
  exit 1
fi
if [ -z "$PASSED" ] || [ "$PASSED" -eq 0 ]; then
  echo
  echo "RESULT: FAIL (VACUOUS — zero tests passed: '${SUMMARY}')"
  exit 1
fi
echo "SUMMARY: ${SUMMARY}"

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
