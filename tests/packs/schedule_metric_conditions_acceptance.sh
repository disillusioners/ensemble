#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# schedule_metric_conditions_acceptance.sh — schedule metric-condition feature
# acceptance pack (merge gate — NO xfail/skip parking).
#
# WHAT IT RUNS (four sibling-module node files; each lands in a parallel
# module and exists only on the integration tip):
#   tests/unit/services/test_schedule_condition.py        (module sched-metric-condition)
#   tests/unit/sources/test_scheduler_condition_gate.py   (module sched-metric-gate)
#   tests/unit/metrics/test_metrics_family_w6.py          (the F25 host-resource family, host-resource-metrics-alerts lane; landed on origin/latest)
#   tests/unit/routers/test_schedules_condition_rest.py   (module sched-metric-rest)
#
# PRE-MERGE POSTURE (this module tree): all four files are ABSENT, so every
# node prints a VISIBLE, LOUD SKIP naming the missing path. The pack is
# therefore COLLECTION-ONLY here: the behavioural verdict belongs to the
# INTEGRATION TIP, never to this row. A SKIP is not a pass and not a fail —
# it is an honest "not yet present" marker. Never silently treat a SKIP as
# coverage.
#
# Hard requirements (house rules):
#   * Per-variable env scrub (NEVER `env -u POSTGRES_*` — bash does not glob
#     env names, so that idiom unsets NOTHING and leaves a live DB reachable).
#   * `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned EXPLICITLY (stripping
#     it via `env -u` removes the ambient guard and a boot sweep from a
#     daemon-child shell KILLS LIVE PROCESSES).
#   * `ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)"` (never `--basetemp`).
#   * `PYTHONPATH="$PWD"` so `import daemon` resolves from THIS tree.
#   * Outer `timeout 600`; pytest's own `--timeout=300`.
#   * pytest `-q -rfE -p no:cacheprovider`.
#
# Never print secrets, never touch a live DB, never start a daemon.
# Run:  cd <worktree> && timeout 600 bash tests/packs/schedule_metric_conditions_acceptance.sh
# ---------------------------------------------------------------------------
set -uo pipefail
set -o pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
TREE="$(cd -P "$REPO_ROOT" && pwd)"
cd "$TREE"

echo "=== Test Pack: schedule_metric_conditions_acceptance ==="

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

echo "[pack-fence] tree=$TREE daemon=$RESOLVED"
echo "[pack-fence] ENSEMBLE_AUTH_ENABLED=$ENSEMBLE_AUTH_ENABLED ENSEMBLE_SELF_ENV=$ENSEMBLE_SELF_ENV ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=$ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES"

GATES="tests/unit/services/test_schedule_condition.py tests/unit/sources/test_scheduler_condition_gate.py tests/unit/metrics/test_metrics_family_w6.py tests/unit/routers/test_schedules_condition_rest.py"

SKIP_COUNT=0
RUN_FILES=""
for g in $GATES; do
  if [ ! -f "$TREE/$g" ]; then
    echo "SKIP (LOUD): $g — feature test file ABSENT in this module tree (lands in a parallel module); behavioural verdict belongs to the INTEGRATION TIP"
    SKIP_COUNT=$((SKIP_COUNT + 1))
  else
    RUN_FILES="$RUN_FILES $g"
  fi
done

echo "[pack-fence] skip_count=$SKIP_COUNT run_count=$((4 - SKIP_COUNT))"

if [ -z "${RUN_FILES// }" ]; then
  echo ""
  echo "--- pack summary (schedule_metric_conditions_acceptance) ---"
  echo "RESULT: COLLECTION-ONLY — $SKIP_COUNT/4 SKIP (all feature test files absent in this module tree); 0 ran. Behavioural PASS belongs to the INTEGRATION TIP."
  exit 0
fi

FAKE_HOME="$(mktemp -d /tmp/smc-pack-home.XXXXXX)"
LOG="$FAKE_HOME/pack-run.log"
trap 'rm -rf "$FAKE_HOME"' EXIT

RC=0
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \
    -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES \
    -u ENSEMBLE_CONFIG -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD \
    HOME="$FAKE_HOME" \
    ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" \
    PYTHONPATH="$TREE" \
    timeout 600 "$PY" -m pytest $RUN_FILES \
    --tb=short -q -rfE -p no:cacheprovider --timeout=300 \
    2>&1 | tee "$LOG" || RC=${PIPESTATUS[0]}

echo ""
echo "--- pack summary (schedule_metric_conditions_acceptance) ---"
tail -n 4 "$LOG" 2>/dev/null || true
if [ "$RC" -eq 0 ]; then
  echo "RESULT: PASS ($((4 - SKIP_COUNT)) ran, $SKIP_COUNT SKIP)"
else
  echo "RESULT: FAIL (rc=$RC) — $((4 - SKIP_COUNT)) ran, $SKIP_COUNT SKIP"
fi
exit "$RC"
