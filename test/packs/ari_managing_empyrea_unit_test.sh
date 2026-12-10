#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# ari_managing_empyrea_unit_test.sh
#
# ari-managing-empyrea lane acceptance pack (merge gate), 2026-12-02.
#
# Runs, IN ORDER:
#   leg a  the backend pins   tests/unit/routers/test_ari_managing_empyrea.py
#   leg b  the lane fence     tests/unit/test_frontend_lane_agents_fence.py
#          (house generator --check on the real tree + the LANE_BASE pin that
#           the lane diff 4bf02c122a..HEAD touches no agents/ path + the
#           armed-ness frontend census + the negative control)
#   leg b2 the token-purity gate tests/unit/test_ari_managing_empyrea_token_purity.py
#          (the lane's env-var token contract: the BARE form has ZERO hits
#           across the lane's touched files; the _ENABLED form is PRESENT
#           at its four expected sites; the .env.example entry stays
#           COMMENTED (shipped default OFF); the FE names the token NEVER)
#   leg c  the FE specs via jest (from frontend/):
#            src/app/pages/settings/settings.component.spec.ts
#            src/app/services/settings.service.spec.ts
#            src/app/pages/chat/chat.component.spec.ts
#            src/app/pages/chat/chat.chatrooms.spec.ts
#            src/app/pages/chat/chat-send-error.spec.ts
#            src/app/components/chat-interface/chat-interface.component.spec.ts
#
# USAGE (outer timeout recommended over the whole pack):
#   timeout 600 env PYTHON_BIN=<canonical-venv>/bin/python \
#     bash test/packs/ari_managing_empyrea_unit_test.sh
#
# The repo root is located from THIS FILE's own location — no worktree path
# is hardcoded. A missing frontend/node_modules SKIPS leg c with an explicit
# reason line (never a silent pass); the RESULT line always discloses it.
# A missing pytest target (module not merged into this tree) FAILs loudly.
#
# FENCES (house rules):
#   HERMETIC — no live DB, no prod contact, no daemon, no promote. HOME is
#   fenced to a mktemp FAKE_HOME; the ambient env is scrubbed PER VARIABLE
#   (NEVER `env -u POSTGRES_*` — bash does not glob env names, a silent
#   no-op); ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 is pinned EXPLICITLY
#   (stripping the ambient guard would let the boot sweep KILL LIVE
#   processes); umask 077; dual-layer timeouts (per-leg `timeout` + the
#   outer pack timeout you pass above); jest leg has its own inner
#   TERM-then-KILL timeout. No comment ever sits inside a backslash
#   continuation (a `#` there SPLITS the command).
# ---------------------------------------------------------------------------
set -euo pipefail
set -o pipefail
umask 077

export ENSEMBLE_AUTH_ENABLED=false
export ENSEMBLE_SELF_ENV=dev
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export PYTHONDONTWRITEBYTECODE=1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
TREE="$(cd -P "$REPO_ROOT" && pwd)"
cd "$TREE"

FAKE_HOME="$(mktemp -d /tmp/ari-empyrea-pack-home.XXXXXX)"
trap 'rm -rf "$FAKE_HOME"' EXIT

PY="${PYTHON_BIN:-.venv/bin/python}"
if [ ! -x "$PY" ]; then
  echo "RESULT: FAIL — interpreter not found: $PY (set PYTHON_BIN=<canonical-venv>/bin/python)"
  exit 1
fi
export PYTHONPATH="$TREE"

# Tree-resolution guard: the pytest legs must import THIS tree, not the
# canonical venv's editable install (which points at the main checkout).
RESOLVED="$("$PY" -c 'import daemon; print(daemon.__file__)')"
case "$RESOLVED" in
  "$TREE"/daemon/*) ;;
  *)
    echo "RESULT: FAIL — daemon resolves OUTSIDE this tree: $RESOLVED (tree=$TREE)"
    exit 1
    ;;
esac

echo "[pack-fence] tree=$TREE"
echo "[pack-fence] ENSEMBLE_AUTH_ENABLED=$ENSEMBLE_AUTH_ENABLED ENSEMBLE_SELF_ENV=$ENSEMBLE_SELF_ENV ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=$ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES"
echo "[pack-fence] FAKE_HOME=$FAKE_HOME daemon=$RESOLVED"

# Per-variable scrub runner (the scrub list is explicit — never a glob).
run_py() {
  env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG HOME="$FAKE_HOME" GOMODCACHE=/home/nea/go/pkg/mod GOCACHE=/home/nea/.cache/go-build timeout 300 "$PY" "$@"
}

RC=0
LEG_STATUS=()

# ── leg a: backend pins ────────────────────────────────────────────────────
BACKEND_PINS="tests/unit/routers/test_ari_managing_empyrea.py"
echo ""
echo "=== leg-a: backend pins ($BACKEND_PINS) ==="
if [ ! -f "$TREE/$BACKEND_PINS" ]; then
  echo "FAIL: leg-a target missing: $BACKEND_PINS (backend module NOT merged into this tree)"
  LEG_STATUS+=("a:FAIL(target-missing)")
  RC=1
else
  echo "[pack-fence] node census: $(env HOME="$FAKE_HOME" GOMODCACHE=/home/nea/go/pkg/mod GOCACHE=/home/nea/.cache/go-build timeout 60 "$PY" -m pytest "$BACKEND_PINS" --collect-only -q -p no:cacheprovider 2>/dev/null | grep -E "collected|no tests ran" | tail -n 1)"
  LEG_A_LOG="$FAKE_HOME/leg-a.log"
  if run_py -m pytest "$BACKEND_PINS" --tb=short -q -rA -p no:cacheprovider 2>&1 | tee "$LEG_A_LOG"; then
    LEG_STATUS+=("a:PASS")
  else
    LEG_STATUS+=("a:FAIL")
    RC=1
  fi
  echo "--- leg-a tail ---"
  tail -n 4 "$LEG_A_LOG"
fi

# ── leg b: the lane fence ──────────────────────────────────────────────────
FENCE_TEST="tests/unit/test_frontend_lane_agents_fence.py"
echo ""
echo "=== leg-b: lane fence ($FENCE_TEST) ==="
if [ ! -f "$TREE/$FENCE_TEST" ]; then
  echo "FAIL: leg-b target missing: $FENCE_TEST (fence module NOT merged into this tree)"
  LEG_STATUS+=("b:FAIL(target-missing)")
  RC=1
else
  echo "[pack-fence] node census: $(env HOME="$FAKE_HOME" GOMODCACHE=/home/nea/go/pkg/mod GOCACHE=/home/nea/.cache/go-build timeout 60 "$PY" -m pytest "$FENCE_TEST" --collect-only -q -p no:cacheprovider 2>/dev/null | grep -E "collected|no tests ran" | tail -n 1)"
  LEG_B_LOG="$FAKE_HOME/leg-b.log"
  if run_py -m pytest "$FENCE_TEST" --tb=short -q -rs -p no:cacheprovider 2>&1 | tee "$LEG_B_LOG"; then
    LEG_STATUS+=("b:PASS")
  else
    LEG_STATUS+=("b:FAIL")
    RC=1
  fi
  echo "--- leg-b tail ---"
  tail -n 4 "$LEG_B_LOG"
fi

# ── leg b2: the token-purity gate ──────────────────────────────────────────
TOKEN_GATE="tests/unit/test_ari_managing_empyrea_token_purity.py"
echo ""
echo "=== leg-b2: token-purity gate ($TOKEN_GATE) ==="
if [ ! -f "$TREE/$TOKEN_GATE" ]; then
  echo "FAIL: leg-b2 target missing: $TOKEN_GATE (fence module NOT merged into this tree)"
  LEG_STATUS+=("b2:FAIL(target-missing)")
  RC=1
else
  echo "[pack-fence] node census: $(env HOME="$FAKE_HOME" GOMODCACHE=/home/nea/go/pkg/mod GOCACHE=/home/nea/.cache/go-build timeout 60 "$PY" -m pytest "$TOKEN_GATE" --collect-only -q -p no:cacheprovider 2>/dev/null | grep -E "collected|no tests ran" | tail -n 1)"
  LEG_B2_LOG="$FAKE_HOME/leg-b2.log"
  if run_py -m pytest "$TOKEN_GATE" --tb=short -q -rs -p no:cacheprovider 2>&1 | tee "$LEG_B2_LOG"; then
    LEG_STATUS+=("b2:PASS")
  else
    LEG_STATUS+=("b2:FAIL")
    RC=1
  fi
  echo "--- leg-b2 tail ---"
  tail -n 4 "$LEG_B2_LOG"
fi

# ── leg c: FE specs via jest ───────────────────────────────────────────────
FE_SPECS=(
  "src/app/pages/settings/settings.component.spec.ts"
  "src/app/services/settings.service.spec.ts"
  "src/app/pages/chat/chat.component.spec.ts"
  "src/app/pages/chat/chat.chatrooms.spec.ts"
  "src/app/pages/chat/chat-send-error.spec.ts"
  "src/app/components/chat-interface/chat-interface.component.spec.ts"
)
echo ""
echo "=== leg-c: FE specs via jest (${#FE_SPECS[@]} spec files, from frontend/) ==="
if [ ! -x "$TREE/frontend/node_modules/.bin/jest" ]; then
  echo "SKIP: leg-c FE jest — frontend/node_modules missing (fresh worktree; run npm install in frontend/ to arm this leg). NOT counted as a pass; the FE half is UNVERIFIED by this run."
  LEG_STATUS+=("c:SKIP(node_modules-missing)")
else
  MISSING_SPECS=()
  for spec in "${FE_SPECS[@]}"; do
    if [ ! -f "$TREE/frontend/$spec" ]; then
      MISSING_SPECS+=("$spec")
    fi
  done
  if [ "${#MISSING_SPECS[@]}" -gt 0 ]; then
    echo "FAIL: leg-c spec file(s) missing from frontend/: ${MISSING_SPECS[*]} (FE module NOT merged into this tree)"
    LEG_STATUS+=("c:FAIL(spec-missing)")
    RC=1
  else
    LEG_C_LOG="$FAKE_HOME/leg-c.log"
    if (cd "$TREE/frontend" && timeout -k 10 240 npx jest --no-cache "${FE_SPECS[@]}") 2>&1 | tee "$LEG_C_LOG"; then
      LEG_STATUS+=("c:PASS")
    else
      LEG_STATUS+=("c:FAIL")
      RC=1
    fi
    echo "--- leg-c tail ---"
    tail -n 8 "$LEG_C_LOG"
  fi
fi

echo ""
echo "--- pack summary (ari_managing_empyrea_unit_test) ---"
printf '  %s\n' "${LEG_STATUS[@]}"
if [ "$RC" -eq 0 ]; then
  echo "RESULT: PASS (${LEG_STATUS[*]})"
else
  echo "RESULT: FAIL (${LEG_STATUS[*]})"
fi
exit "$RC"
