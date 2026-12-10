#!/usr/bin/env bash
# sched-fire-watch acceptance pack (merge gate — NO xfail/skip parking).
#
# Runs the discriminating pins for the sched-fire-watch commission:
#   tests/unit/services/test_schedule_fire_watch.py  (23 nodes)
#   (15 original + 8 revision-bounce pins F1-a..d / F2-a..d, sfw-fix-f1-f2)
#
# EXPECTED RED SEMANTICS (read before treating a red as a defect): the pins
# target the SIBLING modules of the SAME commission —
#   * daemon/services/schedule_fire_watch.py            (module 2, NEW)
#   * daemon/services/instance_messaging.py + manager.py (module 1, work_id)
#   * daemon/sources/adapters/scheduler.py               (module 3, call site)
# Until those merge, 13 of the 15 nodes are RED BY CONSTRUCTION
# (ModuleNotFoundError on the sibling module / TypeError on the missing
# `work_id` kwarg) and the 2 stay-GREEN nets pass. The pack is GREEN ONLY on
# the merged tree. The module-1 default path and the fire-delivery net are
# the two legs that must be green on BOTH trees.
#
# HERMETIC: no live DB, no prod contact, no daemon, no promote. Every write
# lands inside the pytest tmp_path. The ambient environment is scrubbed PER
# VARIABLE — NEVER `env -u POSTGRES_*`, bash does not glob env names (a
# silent no-op) — and HOME is fenced to a mktemp FAKE_HOME so no live-shaped
# path is ever resolved. Never include
# tests/unit/test_scheduler_deferred_delivery_pin.py in this run: that file
# is a STANDING QUARANTINE (hangs at node 17 in a multi-file run) and this
# pack deliberately runs a SINGLE file.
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

FAKE_HOME="$(mktemp -d /tmp/sfw-pack-home.XXXXXX)"
LOG="$FAKE_HOME/pack-run.log"
trap 'rm -rf "$FAKE_HOME"' EXIT

PY="${PYTHON_BIN:-.venv/bin/python}"
if [ ! -x "$PY" ]; then
  echo "RESULT: FAIL — interpreter not found: $PY (set PYTHON_BIN=<canonical-venv>/bin/python)"
  exit 1
fi

# Tree-resolution guard: the pins must import THE TREE THIS PACK RUNS FROM.
# The venv's editable install points at the MAIN checkout — a stale tree.
RESOLVED="$("$PY" -c 'import daemon; print(daemon.__file__)')"
case "$RESOLVED" in
  "$TREE"/daemon/*) ;;
  *)
    echo "RESULT: FAIL — daemon resolves OUTSIDE this tree: $RESOLVED (tree=$TREE)"
    exit 1
    ;;
esac

echo "[pack-fence] ENSEMBLE_AUTH_ENABLED=$ENSEMBLE_AUTH_ENABLED ENSEMBLE_SELF_ENV=$ENSEMBLE_SELF_ENV ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=$ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES"
echo "[pack-fence] tree=$TREE daemon=$RESOLVED FAKE_HOME=$FAKE_HOME"
echo "[pack-fence] node census: $("$PY" -m pytest tests/unit/services/test_schedule_fire_watch.py --collect-only -q -p no:cacheprovider 2>/dev/null | grep -E "collected|no tests ran" | tail -n 1)"

RC=0
env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD \
    -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES \
    -u ENSEMBLE_CONFIG -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD \
    HOME="$FAKE_HOME" \
    GOMODCACHE=/home/nea/go/pkg/mod \
    GOCACHE=/home/nea/.cache/go-build \
    timeout 300 "$PY" -m pytest \
    tests/unit/services/test_schedule_fire_watch.py \
    --tb=short -q -rA -p no:cacheprovider \
    2>&1 | tee "$LOG" || RC=1

echo ""
echo "--- pack summary (sched_fire_watch_acceptance) ---"
tail -n 4 "$LOG"
if [ "$RC" -eq 0 ]; then
  echo "RESULT: PASS"
else
  echo "RESULT: FAIL (rc=$RC)"
fi
exit "$RC"
