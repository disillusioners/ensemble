#!/usr/bin/env bash
# =============================================================================
# Test Pack: sonic_spa_catchall_trailing_dot_family_unit_test
#
# Lane: sonic-tester (commission spa-catchall-path-containment) - the
#       TRAILING-DOT FAMILY coverage that the registered developer pack
#       (spa_catchall_path_containment_unit_test) does NOT carry.
#
# WHAT IT PINS
#   test/packs/sonic_spa_catchall_trailing_dot_family_unit_test.py - 21 nodes:
#     TRAILING-DOT FAMILY at the REAL URL boundary (raw ASGI, NO URL
#     normalisation - httpx/TestClient collapses dot segments, uvicorn does
#     not): "/.", "/..", "/assets/", "/assets/.", "/assets/..", "/assets/./",
#     "/escape/" - each must be refused or fall through to the SPA fallback,
#     NEVER a directory body, NEVER a 500 (the base crash), NEVER a leak of
#     the outside MARKER. The same shapes are driven straight at the seam
#     (daemon.api._resolve_spa_asset) where the verdict is deterministic
#     (404 + {"error": "Asset not found"}), plus "/index.html/" which names a
#     FILE and must be SERVED, not refused.
#     POSITIVE CONTROLS (200 + content-type + exact bytes / the unchanged
#     skip-list 404 body): P1 a real in-dist asset, P2 index.html, P3 the
#     SPA fallback, P4 the api/ws/vscode/views skip-list, P5 the
#     over-rejection control ("a..b.js" must NOT be refused).
#     COUNTER-MUTATION: M1 the PRE-FIX helper planted in memory -> the
#     trailing-dot legs must stop being clean refusals (a leg that stays
#     clean is a FAIL, never a skip) while every positive control stays
#     GREEN.
#
# EXPECTED RESULT AT BASE (097237f4a, UNFIXED): RED BY DESIGN. The base
#   un-normalized join answers a directory candidate with a crash-shaped 500
#   (FileResponse on a directory), so the trailing-dot legs FAIL and the
#   positive controls PASS. That split IS the sensitivity proof.
#
# CONTRACT (house shape)
#   - Dual-layer timeout: inner timeout 280; the caller wraps with 300.
#   - Serial + deterministic: -p no:xdist -p no:randomly.
#   - PER-VARIABLE env scrub (a POSTGRES_* glob is a SILENT NO-OP in bash).
#   - ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 and ENSEMBLE_RAM_GUARD=0 pinned
#     EXPLICITLY (the RamGuard boot sweep kills live tool execs by default).
#   - HERMETIC: no daemon boot, no live DB, no network, no systemctl; the dist
#     tree is a tmp_path fixture and the app is driven WITHOUT its lifespan.
#   - A MISSING pytest target = loud FAIL, never a silent pass.
#   - VACUOUS-VERDICT GUARD: no summary line = FAIL.
#   - TIMEOUT (exit 124) checked BEFORE the vacuous guard.
#   - PYTHON_BIN overridable (default: THIS tree .venv); PYTHONPATH="$PWD".
#   - Output: RESULT: PASS|FAIL|TIMEOUT. Exit: 0/1/124.
# =============================================================================
set -u
PACK_NAME="sonic_spa_catchall_trailing_dot_family_unit_test"
echo "=== Test Pack: ${PACK_NAME} ==="
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${PROJECT_DIR}" || { echo "RESULT: FAIL (cannot cd to ${PROJECT_DIR})"; exit 1; }
PYTHON_BIN="${PYTHON_BIN:-$PROJECT_DIR/.venv/bin/python}"
if [ ! -x "$PYTHON_BIN" ]; then
  echo "FATAL: python interpreter not found at $PYTHON_BIN (set PYTHON_BIN=<venv>/bin/python)" >&2
  echo "RESULT: FAIL"
  exit 1
fi
TARGET="test/packs/sonic_spa_catchall_trailing_dot_family_unit_test.py"
if [ ! -f "$TARGET" ]; then
  echo "FATAL: required test file missing: $TARGET" >&2
  echo "RESULT: FAIL"
  exit 1
fi
SCRUB=(
  -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_USER -u POSTGRES_PASSWORD
  -u POSTGRES_DB -u POSTGRES_URL -u DATABASE_URL -u ENSEMBLE_DB_DSN
  -u PGHOST -u PGPORT -u PGUSER -u PGPASSWORD -u PGDATABASE
  -u ENSEMBLE_DATA_DIR
  -u OPENAI_API_KEY
  -u ENSEMBLE_AUTH_ENABLED -u ENSEMBLE_AUTH_ISSUER -u ENSEMBLE_AUTH_CLIENT_ID
  -u ENSEMBLE_AUTH_CLIENT_SECRET -u ENSEMBLE_AUTH_DISCOVERY_URL
  -u ENSEMBLE_AUTH_ALLOWED_ORIGINS -u ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE
  -u ENSEMBLE_BASH_TRACKING_ID
)
export ENSEMBLE_SELF_ENV=dev
if [ "${ENSEMBLE_SELF_ENV:-}" != "dev" ]; then
  echo "FENCE FAILURE: ENSEMBLE_SELF_ENV=${ENSEMBLE_SELF_ENV:-<unset>} - this pack requires dev." >&2
  echo "RESULT: FAIL (env fence)"
  exit 1
fi
START=$(date +%s)
OUT="$(mktemp)"
echo
echo "--- LEG 1: trailing-dot family + positive controls + counter-mutation ---"
timeout 280 env \
  "${SCRUB[@]}" \
  ENSEMBLE_SELF_ENV=dev \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_RAM_GUARD=0 \
  PYTHONDONTWRITEBYTECODE=1 \
  PYTHONPATH="$PWD" \
  "$PYTHON_BIN" -m pytest \
    -q \
    -p no:randomly \
    -p no:xdist \
    --tb=short \
    --color=no \
    -rfE \
    --timeout=120 \
    -p no:cacheprovider \
    "$TARGET" 2>&1 | tee "$OUT"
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
  echo "RESULT: FAIL (VACUOUS - pytest produced NO summary: the suite did not run)"
  exit 1
fi
if [ -z "$PASSED" ] || [ "$PASSED" -eq 0 ]; then
  echo
  echo "RESULT: FAIL (VACUOUS - zero tests passed: '${SUMMARY}')"
  exit 1
fi
echo "SUMMARY: ${SUMMARY}"
END=$(date +%s)
echo "Pack inner runtime: $((END-START))s"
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
