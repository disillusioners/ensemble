#!/usr/bin/env bash
# sched-fire-watch REAL-POSTGRESQL acceptance pack (merge gate — NO xfail/skip parking).
#
# Runs the REAL-PostgreSQL coverage the v0.32.3 lane left UNTESTED
# (.agents/shared/planning/sonic-team/sched-fire-watch/HANDOFF.md:169 —
# "The PostgreSQL dialect of the add_watch upsert — SQLite only") and pins
# the LIVE-SHAPED out-of-tree creator (job 6642780f, 2026-12-02: the schedule
# fired into a scheduler-spawned instance and armed a watch for the
# schedule's CREATOR — a DIFFERENT root session, OUTSIDE the fired job's
# instance tree).
#
#   tests/e2e/test_sched_fire_watch_pg_out_of_tree.py   (4 nodes)
#
#   * PIN 1 — the PG dialect of add_watch: the upsert is ONE statement
#     (INSERT ... ON CONFLICT (job_id, instance_id) DO UPDATE) and a second
#     call with a different event set UPDATES the same row.
#   * PIN 2 — the settle-lookup key/scope: get_watchers_for_job(<the fire's
#     OWN work id>) FINDS the row; the scope is job_id equality with NO
#     instance-tree filter; an OUT-OF-TREE creator is still found.
#   * PIN 3 — the terminal fire over PG: the REAL notify_work_watchers CAS-
#     claims the row and enqueues the [JOB_EVENT] to the out-of-tree creator;
#     a SECOND terminal carrier for the same work finds ZERO rows.
#
# This is COVERAGE, NOT bug reproduction: the "failing test" the commission
# demands does NOT fail on current code. The pack PROVES that on real
# PostgreSQL and PINS it.
#
# FENCES:
#   * REAL PostgreSQL only — the URL is built like
#     tests/e2e/test_u7s15_realseat_acceptance.py (E2E_PG_* override,
#     POSTGRES_* fallback) and reuses that file's prod-refusal guard.
#   * NEVER the live/prod DB. This pack is STRICTER than the test's guard:
#     a prod-like E2E_PG_DB (ensemble_prod / ensemble_live / ensemble_demo) is
#     REFUSED here even when explicitly set — the lane writes nothing to a
#     production database, ever.
#   * The ambient environment is scrubbed PER VARIABLE — NEVER `env -u
#     POSTGRES_*`, bash does not glob env names (a silent no-op) — and HOME is
#     fenced to a mktemp FAKE_HOME so no live-shaped path is ever resolved.
#   * The tree-resolution guard asserts daemon.__file__ resolves INSIDE this
#     tree (the venv's editable install points at the MAIN checkout — a
#     stale tree). The worktree carries NO .venv: the canonical venv is used
#     with PYTHONPATH=$PWD so the daemon resolves from the worktree.
#   * Every row the test creates lives in a DEDICATED PG schema that is
#     dropped at teardown — the shared dev database's public schema is never
#     written to.
set -euo pipefail
set -o pipefail

# W1 AUTH FENCE: daemon-child shells can carry ENSEMBLE_AUTH_ENABLED=true,
# which 302-fails every client-fixture test. The surface under test assumes
# the OFF-state middleware; force the fence INSIDE the pack.
export ENSEMBLE_AUTH_ENABLED=false
export ENSEMBLE_SELF_ENV=dev
# ⛔ Frozen-binary boot sweep: pin the guard EXPLICITLY. Stripping it (`env -u`)
# would remove the ambient =0 guard and the sweep would KILL LIVE processes.
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export PYTHONDONTWRITEBYTECODE=1

cd "$(dirname "$0")/../.."
cd -P . >/dev/null 2>&1 || true
TREE="$PWD"

FAKE_HOME="$(mktemp -d /tmp/sfw-pg-pack-home.XXXXXX)"
LOG="$FAKE_HOME/pack-run.log"
trap 'rm -rf "$FAKE_HOME"' EXIT

# ── Interpreter resolution ──────────────────────────────────────────────── #
# The worktree carries NO .venv (the house rule: a worktree NEVER reuses the
# main checkout's venv as its own — an editable install pins the MAIN tree
# and pytest would silently import the wrong branch's daemon). The canonical
# venv is used with PYTHONPATH=$PWD so `import daemon` resolves HERE.
PY="${PYTHON_BIN:-}"
if [ -z "$PY" ]; then
  if [ -x "$TREE/.venv/bin/python" ]; then
    PY="$TREE/.venv/bin/python"
  else
    MAIN_GIT_COMMON="$(git rev-parse --git-common-dir 2>/dev/null || true)"
    MAIN_ROOT=""
    if [ -n "$MAIN_GIT_COMMON" ]; then
      case "$MAIN_GIT_COMMON" in
        /*) MAIN_ROOT="$(dirname "$MAIN_GIT_COMMON")" ;;
        *)  MAIN_ROOT="$(cd "$TREE/$MAIN_GIT_COMMON/.." && pwd)" ;;
      esac
    fi
    for CANDIDATE in "$MAIN_ROOT/.venv/bin/python" "/home/nea/ensemble-src/.venv/bin/python"; do
      if [ -x "$CANDIDATE" ]; then
        PY="$CANDIDATE"
        break
      fi
    done
  fi
fi
if [ -z "$PY" ] || [ ! -x "$PY" ]; then
  echo "RESULT: FAIL — interpreter not found (set PYTHON_BIN=<canonical-venv>/bin/python)"
  exit 1
fi

# ── Tree-resolution guard ───────────────────────────────────────────────── #
# The pins must import THE TREE THIS PACK RUNS FROM.
RESOLVED="$(PYTHONPATH="$TREE" "$PY" -c 'import daemon; print(daemon.__file__)')"
case "$RESOLVED" in
  "$TREE"/daemon/*) ;;
  *)
    echo "RESULT: FAIL — daemon resolves OUTSIDE this tree: $RESOLVED (tree=$TREE)"
    exit 1
    ;;
esac

# ── PG credential resolution (NEVER echo the password) ──────────────────── #
# Resolution order for EVERY piece:
#   1. the explicit E2E_PG_* environment variable (the operator's override),
#   2. the dev checkout's .env (the DEV shape — the ambient shell may carry
#      the LIVE shape, i.e. a prod database name and a prod password),
#   3. the ambient POSTGRES_* variable,
#   4. the house default.
# The prod refusal below is the backstop for whatever the chain resolves to.
read_dotenv_value() {
  # read_dotenv_value <file> <key> — prints the value (or nothing).
  local file="$1" key="$2" line
  [ -f "$file" ] || return 0
  line="$(grep -E "^${key}=" "$file" 2>/dev/null | head -n 1 || true)"
  [ -n "$line" ] || return 0
  printf '%s' "${line#*=}"
}

DOTENV=""
for CANDIDATE in "$TREE/.env" \
                 "$(dirname "$(git rev-parse --git-common-dir 2>/dev/null || echo /nonexistent)")/.env" \
                 "/home/nea/ensemble-src/.env"; do
  if [ -f "$CANDIDATE" ]; then
    DOTENV="$CANDIDATE"
    break
  fi
done

export E2E_PG_HOST="${E2E_PG_HOST:-$(read_dotenv_value "$DOTENV" POSTGRES_HOST)}"
export E2E_PG_PORT="${E2E_PG_PORT:-$(read_dotenv_value "$DOTENV" POSTGRES_PORT)}"
export E2E_PG_DB="${E2E_PG_DB:-$(read_dotenv_value "$DOTENV" POSTGRES_DB)}"
export E2E_PG_USER="${E2E_PG_USER:-$(read_dotenv_value "$DOTENV" POSTGRES_USER)}"
E2E_PG_PASSWORD="${E2E_PG_PASSWORD:-$(read_dotenv_value "$DOTENV" POSTGRES_PASSWORD)}"
export E2E_PG_HOST="${E2E_PG_HOST:-${POSTGRES_HOST:-localhost}}"
export E2E_PG_PORT="${E2E_PG_PORT:-${POSTGRES_PORT:-5432}}"
export E2E_PG_DB="${E2E_PG_DB:-${POSTGRES_DB:-ensemble_dev}}"
export E2E_PG_USER="${E2E_PG_USER:-${POSTGRES_USER:-ensemble}}"
E2E_PG_PASSWORD="${E2E_PG_PASSWORD:-${PGPASSWORD:-${POSTGRES_PASSWORD:-}}}"
export E2E_PG_PASSWORD

# ── PROD FENCE (STRICTER than the test's guard) ─────────────────────────── #
case "$E2E_PG_DB" in
  ensemble_prod|ensemble_live|ensemble_demo)
    echo "RESULT: FAIL — refusing to run against a production-shaped database: $E2E_PG_DB"
    echo "          (this lane NEVER writes to a prod/demo database; pick a dev/scratch target)"
    exit 1
    ;;
esac

echo "[pack-fence] ENSEMBLE_AUTH_ENABLED=$ENSEMBLE_AUTH_ENABLED ENSEMBLE_SELF_ENV=$ENSEMBLE_SELF_ENV ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=$ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES"
echo "[pack-fence] tree=$TREE daemon=$RESOLVED FAKE_HOME=$FAKE_HOME"
echo "[pack-fence] python=$PY"
echo "[pack-fence] pg-target=$E2E_PG_USER@$E2E_PG_HOST:$E2E_PG_PORT/$E2E_PG_DB (password: not echoed)"
echo "[pack-fence] node census: $(PYTHONPATH="$TREE" "$PY" -m pytest tests/e2e/test_sched_fire_watch_pg_out_of_tree.py --collect-only -q -p no:cacheprovider --override-ini="addopts=" -m postgres 2>/dev/null | grep -E "collected|no tests ran" | tail -n 1)"

EXPECTED_NODES=4
RC=0
env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD \
    -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES \
    -u ENSEMBLE_CONFIG -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD \
    HOME="$FAKE_HOME" \
    GOMODCACHE=/home/nea/go/pkg/mod \
    GOCACHE=/home/nea/.cache/go-build \
    PYTHONPATH="$TREE" \
    timeout 600 "$PY" -m pytest \
    tests/e2e/test_sched_fire_watch_pg_out_of_tree.py \
    --override-ini="addopts=" -m postgres \
    --tb=short -q -rA -p no:cacheprovider \
    > "$LOG" 2>&1 || RC=1

echo ""
echo "--- pack summary (sched_fire_watch_pg_acceptance) ---"
tail -n 6 "$LOG"

# ── NON-VACUITY gate ────────────────────────────────────────────────────── #
# A green pack must be a REAL green: the expected node count must have
# PASSED. A skip (PG unreachable / prod refusal) or an error is a FAIL here —
# the lane's coverage claim must never rest on a vacuous run.
PASSED="$(grep -oE "[0-9]+ passed" "$LOG" | tail -n 1 | grep -oE "[0-9]+" || true)"
SKIPPED="$(grep -oE "[0-9]+ skipped" "$LOG" | tail -n 1 | grep -oE "[0-9]+" || true)"
if [ -z "$PASSED" ]; then
  echo "RESULT: FAIL — no 'passed' count in the pytest summary (a skip or an error is NOT a pass)"
  exit 1
fi
if [ "$PASSED" != "$EXPECTED_NODES" ]; then
  echo "RESULT: FAIL — expected $EXPECTED_NODES passed nodes, got $PASSED passed (skipped=${SKIPPED:-0})"
  exit 1
fi
if [ -n "$SKIPPED" ] && [ "$SKIPPED" != "0" ]; then
  echo "RESULT: FAIL — $SKIPPED node(s) were SKIPPED; a skipped node is not coverage"
  exit 1
fi
if [ "$RC" -ne 0 ]; then
  echo "RESULT: FAIL (rc=$RC)"
  exit "$RC"
fi
echo "RESULT: PASS"
exit 0
