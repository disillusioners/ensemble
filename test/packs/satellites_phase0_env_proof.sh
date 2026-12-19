#!/usr/bin/env bash
# satellites_phase0_env_proof.sh — Deliverable 4 proof: satellite-exec env assembly.
#
# Spawns the fenced sidecar via daemon.satellites.satellite_exec, waits for
# /views/livez, reads /proc/<pid>/environ (names only), verifies the main
# process env is untouched, checks argv for secret leakage, runs the unit test.
#
# FENCES: binds 127.0.0.1:19872 only. NEVER touches 9850/9851/9852 or the
# live sidecar. Pins ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 and
# ENSEMBLE_RAM_GUARD=0. Cleans up every process it starts.

set -u

WORKTREE="${WORKTREE:-/home/nea/ensemble-src-wt-satellites-build}"
PYTHON="${PYTHON:-/home/nea/ensemble-src/.venv/bin/python}"
PORT=19872
BIND=127.0.0.1
INSTALL_DIR="$WORKTREE"

export ENSEMBLE_INSTALL_DIR="$INSTALL_DIR"
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export ENSEMBLE_RAM_GUARD=0

# tier-1 ensemble.json so the DB guard passes without ambient-allow
mkdir -p "$WORKTREE/data"
if [ ! -f "$WORKTREE/data/ensemble.json" ]; then
  printf '{\n  "database": "postgres"\n}\n' > "$WORKTREE/data/ensemble.json"
fi

LOG=/tmp/satellites_phase0_env_proof.log
: > "$LOG"

# Launch satellite-exec (execs into `python -m daemon`).
"$PYTHON" -m daemon.satellites.satellite_exec --install-dir "$INSTALL_DIR" \
  >>"$LOG" 2>&1 &
LAUNCHER_PID=$!
echo "launcher pid: $LAUNCHER_PID"

# Wait for the daemon process to appear (it execs, same pid chain).
SAT_PID=""
for i in $(seq 1 40); do
  sleep 0.5
  SAT_PID=$(pgrep -f "python.*-m daemon" | head -1)
  if [ -n "$SAT_PID" ]; then
    if curl -s --max-time 1 "http://$BIND:$PORT/views/livez" >/dev/null 2>&1; then
      break
    fi
  fi
done

if [ -z "$SAT_PID" ]; then
  echo "FAIL: satellite process did not start"; cat "$LOG"; exit 1
fi
echo "satellite pid: $SAT_PID"

# Wait for /views/livez to answer.
for i in $(seq 1 60); do
  if curl -s --max-time 2 "http://$BIND:$PORT/views/livez" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
echo "health: $(curl -s --max-time 3 "http://$BIND:$PORT/views/livez")"

# 1. /proc/<pid>/environ names subset check.
echo "--- environ names ---"
tr '\0' '\n' < /proc/$SAT_PID/environ | sed 's/=.*//' | sort > /tmp/scratchpad/env_names.txt
cat /tmp/scratchpad/env_names.txt

# Assert subset of allow-list ∪ unit-owned (python).
"$PYTHON" - "$SAT_PID" <<'PY'
import sys
pid = sys.argv[1]
names = set()
with open(f"/proc/{pid}/environ","rb") as f:
    for entry in f.read().split(b"\0"):
        if entry:
            names.add(entry.split(b"=",1)[0].decode())
allow = {
 "SYSTEM_ENCRYPTION_KEY","POSTGRES_DB","POSTGRES_USER","POSTGRES_PASSWORD",
 "POSTGRES_HOST","POSTGRES_PORT","ENSEMBLE_POSTGRES_ENV_OVERRIDE","PATH","HOME",
 "LANG","MALLOC_ARENA_MAX","FORWARDED_ALLOW_IPS",
 "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE","ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST",
 "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT","ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT",
 "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES","ENSEMBLE_RAM_GUARD",
 "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL",
}
unit_owned = {
 "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE","ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST",
 "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT","ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES",
 "ENSEMBLE_RAM_GUARD","ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL",
 "MALLOC_ARENA_MAX","FORWARDED_ALLOW_IPS",
}
union = allow | unit_owned
assert names.issubset(union), f"NOT subset: {names - union}"
print("SUBSET OK: /proc/<pid>/environ names ⊆ allow ∪ unit-owned")
PY

# 2. main env untouched (assemble call byte-identical /proc/self/environ).
"$PYTHON" - <<'PY'
import os, hashlib
before = open("/proc/self/environ","rb").read()
from daemon.satellites import env_assembly as EA
EA.assemble_child_env("/home/nea/ensemble-src-wt-satellites-build")
after = open("/proc/self/environ","rb").read()
assert before == after, "main environ changed"
print("MAIN ENV UNTOUCHED: /proc/self/environ byte-identical")
PY

# 3. argv secret check.
SECRET=$( "$PYTHON" -c "from daemon.satellites.env_assembly import load_env_file_house; print(load_env_file_house('/home/nea/ensemble-src-wt-satellites-build/.env').get('POSTGRES_PASSWORD',''),end='')" )
LEAK=0
for pid in "$SAT_PID" "$LAUNCHER_PID"; do
  if [ -r /proc/$pid/cmdline ] && tr '\0' '\n' < /proc/$pid/cmdline | grep -qF "$SECRET"; then
    LEAK=1; echo "LEAK in pid $pid cmdline"
  fi
done
if [ "$LEAK" = "0" ]; then echo "ARGV SECRET CHECK: no secret material in any argv"; fi

# 4. unit test.
cd "$WORKTREE"
"$PYTHON" -m pytest tests/unit/test_satellites_env_assembly.py -q
TEST_RC=$?

# Cleanup.
kill -TERM "$SAT_PID" 2>/dev/null
sleep 2
kill -KILL "$SAT_PID" 2>/dev/null
wait "$LAUNCHER_PID" 2>/dev/null

echo "=== DONE (pytest rc=$TEST_RC) ==="
exit $TEST_RC
