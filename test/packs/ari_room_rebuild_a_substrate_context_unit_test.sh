#!/usr/bin/env bash
# =============================================================================
# Test Pack: ari_room_rebuild_a_substrate_context_unit_test
#
# ARI ROOM REBUILD M5 — pack A of 3: substrate + context.
#
# WHAT IT PINS (per-file node counts = mechanical `--collect-only` census at
# the measured sha, under the repo addopts)
#   tests/unit/repositories/test_room_default_channel_substrate.py      32
#   tests/unit/services/test_ari_room_default_channel_silence.py       13
#   tests/unit/services/test_joined_room_context.py                  (all)
#   tests/unit/services/test_joined_room_for_you.py                  (all)
#   tests/unit/services/test_room_nudge.py                           (all)
#   tests/unit/services/test_ari_room_seat_recovery.py                (all)
#   Total: 139 nodes.
#
# CONTRACT (house shape — mirrors the engine-arc lane packs + the brief's
# required additions: import guard, ENSEMBLE_RAM_GUARD=0, PYTHONPATH=$PWD,
# no:cacheprovider, scratch root OUTSIDE the worktree)
#   - Dual-layer timeout: inner `timeout 280`; caller wraps with 300.
#   - Serial + deterministic: `-p no:xdist -p no:randomly -p no:cacheprovider`.
#   - PER-VARIABLE env scrub (a `POSTGRES_*` glob is a SILENT NO-OP in
#     bash — bash does not glob env-var names in `env -u`).
#   - ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 AND ENSEMBLE_RAM_GUARD=0
#     pinned EXPLICITLY (either sweep, left at default from a daemon-child
#     shell, kills live processes — see the boot-sweep / ram-guard fences).
#   - Repo addopts KEPT.
#   - SLICING PROOF: the pack re-derives its own node count with
#     `--collect-only` and FAILS if it drifts from the declared 139.
#   - VACUOUS-VERDICT GUARD: zero passed tests or no summary line = FAIL.
#   - Output: header, pytest body, `RESULT: PASS|FAIL|TIMEOUT`.
#   - Exit: 0 PASS / 1 FAIL / 124 TIMEOUT.
#
# FENCE (M2 non-hermetic suite): `test_ari_room_default_channel_silence.py`
# writes its SQLite engines to FIXED paths under /tmp. The pack pre-cleans
# those known fixtures so the run is deterministic; this does not touch any
# module source (the defect is owned by M2 and is reported separately).
# =============================================================================
set -u

PACK_NAME="ari_room_rebuild_a_substrate_context_unit_test"
EXPECTED_NODES=139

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
  tests/unit/repositories/test_room_default_channel_substrate.py
  tests/unit/services/test_ari_room_default_channel_silence.py
  tests/unit/services/test_joined_room_context.py
  tests/unit/services/test_joined_room_for_you.py
  tests/unit/services/test_room_nudge.py
  tests/unit/services/test_ari_room_seat_recovery.py
)

for f in "${UNIT_FILES[@]}"; do
  base="${f%%::*}"
  if [ ! -f "$base" ]; then
    echo "FATAL: required test file missing: $base" >&2
    echo "RESULT: FAIL"
    exit 1
  fi
done

# ── the per-variable env scrub (never a POSTGRES_* glob) ─────────────────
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

# NORMALISE, never refuse.
export ENSEMBLE_SELF_ENV=dev
if [ "${ENSEMBLE_SELF_ENV:-}" != "dev" ]; then
  echo "FENCE FAILURE: ENSEMBLE_SELF_ENV='${ENSEMBLE_SELF_ENV:-<unset>}' — this pack requires 'dev'." >&2
  echo "RESULT: FAIL (env fence)"
  exit 1
fi

# M2 non-hermetic suite fence: pre-clean the fixed /tmp fixtures it creates.
rm -f /tmp/silence_*.db /tmp/silence_*.db-wal /tmp/silence_*.db-shm

# ── phase 0: the IMPORT GUARD (pin-spec §H) ──────────────────────────────
FAKE_HOME="$(mktemp -d)"
IMPORT_GUARD_LOG="$FAKE_HOME/import-guard.log"
env "${SCRUB[@]}" \
  HOME="$FAKE_HOME" \
  PYTHONPATH="$PROJECT_DIR" \
  PYTHONDONTWRITEBYTECODE=1 \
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

# ── the SLICING PROOF ────────────────────────────────────────────────────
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

# ── the run ──────────────────────────────────────────────────────────────
echo
echo "--- pack A: substrate + context ---"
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

# ── the VACUOUS-VERDICT GUARD ───────────────────────────────────────────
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