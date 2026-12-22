#!/usr/bin/env bash
# test/packs/satellites_unit_test.sh
#
# Pack:    satellites_unit_test
# Type:    unit
# Limit:   2 minutes  (script-internal `timeout 110`; caller wraps `timeout 300`)
# Scope:   SATELLITES Phase-1 pure-unit suites:
#            - tests/unit/satellites/                    (8 test modules)
#            - tests/unit/test_satellites_env_assembly.py
#          Pure unit only: no DB, no network, no daemon, no systemctl.
#
#          NODE COUNT — the AUTHORITATIVE command (this pack's own
#          collect-only mode; it prints "COLLECT: <n> tests collected"):
#            SATELLITES_TEST_COLLECT_ONLY=1 \
#              SATELLITES_TEST_PYTHON=/home/nea/ensemble-src/.venv/bin/python \
#              bash test/packs/satellites_unit_test.sh
#          MEASURED 2026-12-22 at the final tree: 512 nodes (the previous "510
#          nodes" line was a stale snapshot of an earlier tree — do NOT write
#          another bare snapshot; re-measure with the command above and cite
#          the date).
#
# Registered in .agents/tester/PACKS.md by the tester.
#
# ---------------------------------------------------------------- FENCE FACTS
# * Worktree /home/nea/ensemble-src-wt-satellites-build has a uv STUB .venv:
#   .venv/bin/python cannot `import pytest`, and there is NO .venv/bin/pytest
#   entrypoint. The deps interpreter is /home/nea/ensemble-src/.venv/bin/python
#   (pytest 9.0.2, xdist 3.8.0, pytest-timeout 2.4.0 — READ-ONLY use).
#   This script therefore ASSERTS at run time that the chosen interpreter
#   imports THIS worktree's daemon package (daemon.__file__ under $ROOT).
# * SCRUB PATH (runtime branch): scripts/run_tests_scrubbed.sh HARDCODES
#   `exec .venv/bin/pytest "$@"` (line 370) with NO interpreter override, so
#   it cannot run under the stub .venv. Branch rule below: use the wrapper only
#   when $ROOT/.venv/bin/pytest exists and works and no interpreter override is
#   given; otherwise SELF-SCRUB — unset EXACTLY the literal variable names the
#   wrapper unsets (never a glob: `env -u POSTGRES_*` is a SILENT no-op) and
#   assert in-child that no POSTGRES_* name survived (fail loud FENCE BREACH).
# * Boot-sweep pins are set for the child: ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
#   ENSEMBLE_RAM_GUARD=0 (in a daemon-child shell either one at its default
#   kills live tool-exec processes).
# * Never touches port 8088, 9850/9851/9852, .env contents, product code, or
#   existing tests/packs. Creates nothing outside a mktemp scratch dir.
#
# ------------------------------------------------------------ DUAL-LAYER TIMEOUT
#   Layer 2 (this script): `timeout 110` around pytest (unit limit 2 min).
#   Layer 1 (caller):      wrap this script with `timeout 300`.
#   rc map: 124 -> "RESULT: TIMEOUT" (exit 124); 0 -> "RESULT: PASS" (exit 0);
#           anything else -> "RESULT: FAIL" (exit 1).
#
# Exactly ONE `RESULT: PASS|FAIL|TIMEOUT` line is always printed.
# NOTE: `set -e` is deliberately NOT used — the documented pack defect
# (PACKS.md, concurrency_atomic_unit_test) is that `set -e` + an unguarded
# `EXIT_CODE=$?` makes the RESULT line unreachable on a non-zero pytest rc.
#
# Usage:
#   bash test/packs/satellites_unit_test.sh [--help]
#   SATELLITES_TEST_COLLECT_ONLY=1 bash test/packs/satellites_unit_test.sh
#   SATELLITES_TEST_PYTHON=/path/to/python bash test/packs/satellites_unit_test.sh
#   timeout 300 bash test/packs/satellites_unit_test.sh   # intended caller form

set -u

usage() {
    cat <<'EOF'
Usage: satellites_unit_test.sh [--help]

Runs the SATELLITES Phase-1 pure-unit suites:
    tests/unit/satellites/
    tests/unit/test_satellites_env_assembly.py

Environment:
  SATELLITES_TEST_PYTHON        Interpreter to use. Must be able to
                                `import pytest` and resolve `import daemon`
                                to THIS worktree. When empty, the script
                                tries $ROOT/.venv/bin/python (stub here) and
                                falls back to /home/nea/ensemble-src/.venv/bin/python.
  SATELLITES_TEST_COLLECT_ONLY  1 = collection only (--collect-only -q),
                                prints the collected node count.

Timeouts: script-internal 110s (Layer 2); caller should wrap with
          `timeout 300` (Layer 1).
Exit codes: 0 PASS, 1 FAIL, 124 TIMEOUT.
EOF
}

case "${1:-}" in
    --help|-h)
        usage
        exit 0
        ;;
    "")
        ;;
    *)
        echo "unknown argument: $1" >&2
        usage >&2
        echo "RESULT: FAIL"
        exit 1
        ;;
esac

# ------------------------------------------------------------------ 1. ROOT
# Script lives at <root>/test/packs/satellites_unit_test.sh => repo root is
# two levels up from the script's own directory (same as the other packs'
# `cd "$(dirname "$0")/../.."`).
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)" || {
    echo "RESULT: FAIL"
    echo "reason: cannot resolve repo root from script location"
    exit 1
}
cd "$ROOT" || {
    echo "RESULT: FAIL"
    echo "reason: cannot cd to $ROOT"
    exit 1
}

# ------------------------------------------------------- 2. INTERPRETER
PY="${SATELLITES_TEST_PYTHON:-}"
if [ -n "$PY" ]; then
    # Explicit override: honour it, but validate it loudly (no silent fallback).
    if ! "$PY" -c 'import pytest' >/dev/null 2>&1; then
        echo "RESULT: FAIL"
        echo "reason: SATELLITES_TEST_PYTHON='$PY' cannot import pytest"
        exit 1
    fi
else
    cand="$ROOT/.venv/bin/python"
    if [ -x "$cand" ] && "$cand" -c 'import pytest' >/dev/null 2>&1; then
        PY="$cand"
    fi
fi
if [ -z "$PY" ]; then
    cand="/home/nea/ensemble-src/.venv/bin/python"
    if [ -x "$cand" ] && "$cand" -c 'import pytest' >/dev/null 2>&1; then
        PY="$cand"
    fi
fi
if [ -z "$PY" ]; then
    echo "RESULT: FAIL"
    echo "reason: no pytest-capable interpreter found"
    echo "  tried: \$ROOT/.venv/bin/python (uv stub here), /home/nea/ensemble-src/.venv/bin/python"
    echo "  set SATELLITES_TEST_PYTHON to a working interpreter"
    exit 1
fi

# Assert the interpreter's `daemon` package is THIS worktree's (never a foreign install).
DAEMON_FILE="$(cd "$ROOT" && "$PY" -c 'import daemon, os; print(os.path.abspath(daemon.__file__))' 2>&1)"
DAEMON_RC=$?
if [ "$DAEMON_RC" -ne 0 ]; then
    echo "RESULT: FAIL"
    echo "reason: interpreter cannot import daemon ($DAEMON_FILE)"
    exit 1
fi
# Compare real paths inside the interpreter cwd'd at $ROOT.
if ! ( cd "$ROOT" && "$PY" -c 'import daemon, os, sys
p = os.path.realpath(os.path.abspath(daemon.__file__))
exp = os.path.realpath(os.path.join(os.getcwd(), "daemon", "__init__.py"))
sys.exit(0 if p == exp else 5)' ); then
    echo "RESULT: FAIL"
    echo "reason: interpreter imports a foreign daemon package"
    echo "  daemon.__file__ = $DAEMON_FILE"
    echo "  expected under  = $ROOT/daemon/"
    exit 1
fi

# --------------------------------------------------- 5(branch). SCRUB PATH DECISION
# The house wrapper hardcodes .venv/bin/pytest; it is usable only when that
# entrypoint exists AND works AND no explicit interpreter override conflicts.
USE_WRAPPER=0
WRAPPER="$ROOT/scripts/run_tests_scrubbed.sh"
if [ -z "${SATELLITES_TEST_PYTHON:-}" ] \
   && [ -x "$ROOT/.venv/bin/pytest" ] \
   && [ -f "$WRAPPER" ] \
   && "$ROOT/.venv/bin/pytest" --version >/dev/null 2>&1; then
    USE_WRAPPER=1
fi

# ------------------------------------------------------------- 3. SCRATCH ROOT
S="$(mktemp -d)" || {
    echo "RESULT: FAIL"
    echo "reason: mktemp -d failed"
    exit 1
}
trap 'rm -rf "$S"' EXIT
LOG="$S/pytest.log"

COLLECT_ONLY="${SATELLITES_TEST_COLLECT_ONLY:-0}"

echo "=== Test Pack: satellites_unit_test ==="
echo "Root:        $ROOT"
echo "Interpreter: $PY"
echo "daemon:      $DAEMON_FILE"
if [ "$USE_WRAPPER" -eq 1 ]; then
    echo "Scrub path:  scripts/run_tests_scrubbed.sh (its .venv/bin/pytest is usable)"
else
    echo "Scrub path:  SELF-SCRUB (wrapper hardcodes .venv/bin/pytest; stub/override => named unset list)"
fi
echo "Mode:        $([ "$COLLECT_ONLY" = "1" ] && echo 'COLLECT-ONLY' || echo 'FULL')"
echo "Scratch:     $S"
echo "Started:     $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo

# --------------------------------------------------------------- 5. ARGS + RUN
TARGETS=( tests/unit/satellites tests/unit/test_satellites_env_assembly.py )
COMMON=( -p no:randomly -p no:cacheprovider -n 0 --basetemp="$S/pytest" --timeout=100 )
if [ "$COLLECT_ONLY" = "1" ]; then
    PYTEST_ARGS=( "${TARGETS[@]}" --collect-only -q "${COMMON[@]}" )
else
    PYTEST_ARGS=( "${TARGETS[@]}" -q --tb=short -rfE "${COMMON[@]}" )
fi

# Child env (house form): dev self-env + boot-sweep pins + no bytecode + scratch root.
(
    export ENSEMBLE_SELF_ENV=dev
    export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
    export ENSEMBLE_RAM_GUARD=0
    export PYTHONDONTWRITEBYTECODE=1
    export ENSEMBLE_PYTEST_SCRATCH_ROOT="$S"

    if [ "$USE_WRAPPER" -eq 1 ]; then
        exec timeout 110 "$WRAPPER" "${PYTEST_ARGS[@]}"
    fi

    # --- SELF-SCRUB: EXACT literal names scripts/run_tests_scrubbed.sh unsets ---
    # (Deliberately enumerated, never a glob: `env -u POSTGRES_*` is a silent no-op.)
    unset POSTGRES_HOST
    unset POSTGRES_DB
    unset POSTGRES_USER
    unset POSTGRES_PASSWORD
    unset POSTGRES_PORT
    unset POSTGRES_URL
    unset DATABASE_URL_POSTGRES
    unset PGHOST PGPORT PGDATABASE PGUSER PGPASSWORD PGPASSFILE
    unset PGSSLMODE PGSERVICE PGSERVICEFILE
    unset PLANE_MCP_WORKSPACE_SLUG PLANE_BASE_URL
    unset PORT

    # --- IN-CHILD FENCE GUARD (runs in the exact env the pytest child inherits) ---
    if [ "${POSTGRES_DB+set}" = "set" ] && [ "$POSTGRES_DB" = "ensemble_prod" ]; then
        echo "FENCE BREACH: POSTGRES_DB=ensemble_prod reached the pytest child env" >&2
        exit 78
    fi
    for _v in $(compgen -v POSTGRES_); do
        echo "FENCE BREACH: ${_v} survived the scrub" >&2
        exit 78
    done

    exec timeout 110 "$PY" -m pytest "${PYTEST_ARGS[@]}"
) 2>&1 | tee "$LOG"

EXIT_CODE="${PIPESTATUS[0]}"

# ---------------------------------------------------------- 6. COLLECT/SHAPES
if [ "$COLLECT_ONLY" = "1" ]; then
    NODE_LINE="$(grep -aE '[0-9]+ (test|tests|node|nodes|item|items)? ?(collected|selected)' "$LOG" | tail -1)"
    if [ -z "$NODE_LINE" ]; then
        NODE_LINE="$(tail -n 1 "$LOG")"
    fi
    echo "COLLECT: ${NODE_LINE:-<no collected line found>}"
fi

SUMMARY="$(grep -aE '[0-9]+ (passed|failed|error|errors|skipped|deselected)' "$LOG" | tail -1)"
if [ -n "$SUMMARY" ]; then
    echo "SUMMARY: $SUMMARY"
fi

echo
if [ "$EXIT_CODE" -eq 124 ]; then
    echo "RESULT: TIMEOUT"
    exit 124
elif [ "$EXIT_CODE" -eq 0 ]; then
    echo "RESULT: PASS"
    exit 0
else
    echo "exit code: $EXIT_CODE"
    echo "--- FAILED/ERROR lines ---"
    grep -aE '^(FAILED|ERROR)' "$LOG" || echo "(none matched; see log tail below)"
    echo "--- log tail ---"
    tail -n 8 "$LOG"
    echo "RESULT: FAIL"
    exit 1
fi
