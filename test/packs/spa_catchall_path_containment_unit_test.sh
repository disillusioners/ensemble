#!/usr/bin/env bash
# =============================================================================
# Test Pack: spa_catchall_path_containment_unit_test
#
# Lane: feature/spa-containment-pack (base 097237f4a) - the REGISTERED,
#       mutation-proven pack for the SPA catch-all path containment fix in
#       daemon/api.py (module 1 of commission spa-catchall-path-containment).
#
# WHAT IT PINS
#   tests/unit/test_spa_catchall_path_containment.py - 18 nodes:
#     NEGATIVE (each asserts 404 + {"error": "Asset not found"} + no outside
#     MARKER in the body): N1 traversal, N1b the /etc sibling form, N1c an
#     in-dist ".." segment (the shape guard owns it), N2 the DECODED form,
#     N2b the percent-encoded URL driven through the ASGI app WITHOUT the
#     lifespan, N3 backslash, N4 a DIRECTORY, N5 a symlink escape, N6 an
#     absolute path, N7 the over-rejection control ("a..b.js" -> SPA).
#     POSITIVE (200 + content-type + exact bytes): P1 app.js, P2 index.html,
#     P3 the SPA fallback, P4 the unchanged api/ws/vscode/views skip-list.
#     COUNTER-MUTATION matrix (in memory, monkeypatch, auto-restored; a leg
#     that stays GREEN is a FAIL, never a skip; every positive control stays
#     green under every mutation):
#       M1 the fix reverted at the seam (un-normalized join + bare exists)
#          -> N1/N2/N4/N5 RED
#       M2 the ".." segment rejection removed -> N1c RED
#       M3 the directory guard removed       -> N4  RED
#       M4 the is_relative_to check removed  -> N5  RED
#
# EXPECTED RESULT AT BASE (097237f4a, UNFIXED): the pack is RED BY DESIGN.
#   The negative legs and the mutation legs FAIL (the defect is present and
#   the seam daemon.api._resolve_spa_asset does not exist yet); the positive
#   controls PASS. That split IS the sensitivity proof. On the merged fixed
#   tip every node must be GREEN; reverting the containment turns N5 RED
#   (verified on a source overlay, see LEG 2).
#
# LEG 2 (source-overlay mutation, house precedent: the satellites pack):
#   runs ONLY when LEG 1 is RED and the tree still has a containment check to
#   strip (i.e. the seam is absent under the expected name but the fix is
#   there under another name). It copies daemon/ + config.yaml to a temp dir,
#   copies THIS test next to it, strips the containment from the copy, and
#   runs pytest with cwd=overlay so the overlay daemon shadows the worktree
#   one. The overlay RED is the sensitivity proof; the overlay is never
#   written back. On the base tree there is no containment check at all, so
#   LEG 2 reports NOT APPLICABLE.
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
PACK_NAME="spa_catchall_path_containment_unit_test"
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
TARGET="tests/unit/test_spa_catchall_path_containment.py"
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
  -u ENSEMBLE_SELF_ENV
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
echo "--- LEG 1: containment pack (in-memory mutation matrix) ---"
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

# ---- LEG 2: source-overlay mutation (only when LEG 1 is RED) ----
CONTAINMENT_PRESENT=$("$PYTHON_BIN" - <<'PY'
import pathlib
src = pathlib.Path("daemon/api.py").read_text()
print("1" if "(FRONTEND_DIST / path).resolve()" in src else "0")
PY
)
if [ "$PYTEST_EXIT" -ne 0 ] && [ "$CONTAINMENT_PRESENT" = "1" ]; then
  echo
  echo "--- LEG 2: source-overlay mutation (containment present, seam absent) ---"
  OVERLAY="$(mktemp -d)"
  cp -r "$PROJECT_DIR/daemon" "$OVERLAY/daemon"
  cp "$PROJECT_DIR/config.yaml" "$OVERLAY/config.yaml"
  cp "$TARGET" "$OVERLAY/test_spa_overlay.py"
  python3 - "$OVERLAY/daemon/api.py" <<'PY'
import sys
path = sys.argv[1]
text = open(path).read()
needle = "        candidate = (FRONTEND_DIST / path).resolve()"
assert needle in text, "containment line not found in the overlay"
open(path, "w").write(text.replace(needle, "        candidate = FRONTEND_DIST / path"))
PY
  OVERLAY_OUT="$(mktemp)"
  ( cd "$OVERLAY" && timeout 280 env \
      "${SCRUB[@]}" \
      ENSEMBLE_SELF_ENV=dev \
      ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
      ENSEMBLE_RAM_GUARD=0 \
      PYTHONDONTWRITEBYTECODE=1 \
      PYTHONPATH="$OVERLAY" \
      "$PYTHON_BIN" -m pytest \
        -q \
        -p no:randomly \
        -p no:xdist \
        --tb=line \
        --color=no \
        -rfE \
        --timeout=120 \
        -p no:cacheprovider \
        test_spa_overlay.py ) 2>&1 | tee "$OVERLAY_OUT"
  OVERLAY_EXIT="${PIPESTATUS[0]}"
  OVERLAY_SUMMARY="$(grep -E '[0-9]+ (passed|failed|error|skipped|deselected)' "$OVERLAY_OUT" | tail -1)"
  echo "OVERLAY: ${OVERLAY_SUMMARY} (exit=${OVERLAY_EXIT})"
  rm -rf "$OVERLAY" "$OVERLAY_OUT"
else
  echo
  echo "LEG 2: NOT RUN (LEG 1 green, or no containment check in this tree to strip)"
fi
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
