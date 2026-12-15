#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# fresh_install_disk_watchdog_acceptance.sh — COMPONENT 3 pack wrapper.
#
# Runs the fresh-install acceptance harness for the disk-watchdog system
# schedule row class:
#   tests/integration/test_fresh_install_disk_watchdog_acceptance.py
#
# WHAT IT PROVES (see the harness module docstring): a fresh payload seeds
# the protected system row, the sampler really samples, a sustained breach
# authorises + dispatches a reclaim lane (typed `kind=` token), the reclaim
# agent + skill load from the shipped payload, and EVERY agent mutation
# (cancel / stop / update / condition / settings_set / run-now) is refused
# with its TYPED reason code, while GC/retention skips the row.
#
# HOUSE RULES (binding):
#   * Per-variable env scrub (NEVER `env -u POSTGRES_*` — bash does not glob
#     env names, so that idiom unsets NOTHING and leaves a live DB reachable).
#   * `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned EXPLICITLY (stripping
#     it via `env -u` removes the ambient guard and a boot sweep from a
#     daemon-child shell KILLS LIVE PROCESSES).
#   * `ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)"` (never `--basetemp`).
#   * `PYTHONPATH="$TREE"` so `import daemon` resolves from THIS tree.
#   * Outer `timeout 600`; pytest's own `--timeout=180` per node.
#   * pytest `-m integration` (the harness is an integration-marked file;
#     pyproject's default addopts excludes that marker).
#   * `-n 3` max (xdist optional; serial is the default when absent).
#
# HERMETIC: fake HOME + temp SQLite only. NO live DB, NO live schedule is
# touched, NO daemon boot, NO destructive disk action (the cleanup itself
# is simulated inside temp fixtures — nothing is ever deleted).
#
# Never print secrets.
# Run:  cd <worktree> && timeout 600 bash tests/packs/fresh_install_disk_watchdog_acceptance.sh
# ---------------------------------------------------------------------------
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
TREE="$(cd -P "$REPO_ROOT" && pwd)"
cd "$TREE" || exit 1

echo "=== Test Pack: fresh_install_disk_watchdog_acceptance ==="

PY="${PYTHON_BIN:-}"
if [ -z "$PY" ]; then
  if [ -x "$TREE/.venv/bin/python" ]; then
    PY="$TREE/.venv/bin/python"
  else
    for CANDIDATE in "/home/nea/ensemble-src/.venv/bin/python"; do
      if [ -x "$CANDIDATE" ]; then PY="$CANDIDATE"; break; fi
    done
  fi
fi
if [ -z "$PY" ] || [ ! -x "$PY" ]; then
  echo "RESULT: FAIL — interpreter not found (set PYTHON_BIN=<canonical-venv>/bin/python)"
  exit 1
fi

export PYTHONDONTWRITEBYTECODE=1
export ENSEMBLE_AUTH_ENABLED=false
export ENSEMBLE_SELF_ENV=dev
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0

RESOLVED="$(PYTHONPATH="$TREE" "$PY" -c 'import daemon; print(daemon.__file__)')"
case "$RESOLVED" in
  "$TREE"/daemon/*) ;;
  *)
    echo "RESULT: FAIL — daemon resolves OUTSIDE this tree: $RESOLVED (tree=$TREE)"
    exit 1
    ;;
esac

echo "[pack-fence] tree=$TREE"
echo "[pack-fence] daemon=$RESOLVED"
echo "[pack-fence] ENSEMBLE_AUTH_ENABLED=$ENSEMBLE_AUTH_ENABLED ENSEMBLE_SELF_ENV=$ENSEMBLE_SELF_ENV ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=$ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES"

GATE="tests/integration/test_fresh_install_disk_watchdog_acceptance.py"
if [ ! -f "$TREE/$GATE" ]; then
  echo "RESULT: FAIL — harness ABSENT: $GATE"
  exit 1
fi

FAKE_HOME="$(mktemp -d /tmp/fidwa-pack-home.XXXXXX)"
SCRATCH="$(mktemp -d /tmp/fidwa-pack-scratch.XXXXXX)"
LOG="$FAKE_HOME/pack-run.log"
cleanup() { rm -rf "$FAKE_HOME" "$SCRATCH"; }
trap cleanup EXIT

RC=0
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \
    -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES \
    -u ENSEMBLE_CONFIG -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD \
    -u ENSEMBLE_SYSTEM_OWNED_WRITE_OVERRIDE -u ENSEMBLE_DISK_WATCHDOG_DRY_RUN \
    HOME="$FAKE_HOME" \
    ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH" \
    PYTHONPATH="$TREE" \
    timeout 600 "$PY" -m pytest "$GATE" \
    -m integration \
    --tb=short -q -rfE -p no:cacheprovider --timeout=180 \
    2>&1 | tee "$LOG" || RC=${PIPESTATUS[0]}

echo ""
echo "--- pack summary (fresh_install_disk_watchdog_acceptance) ---"
tail -n 6 "$LOG" 2>/dev/null || true
if [ "$RC" -eq 0 ]; then
  echo "RESULT: PASS (fresh-install acceptance harness green)"
else
  echo "RESULT: FAIL (rc=$RC) — see the log above"
fi
exit "$RC"
