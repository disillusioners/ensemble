#!/usr/bin/env bash
# Test Pack: sonic_preflight_loop_blocking
set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
if [ -n "${1:-}" ]; then
  PROJECT_DIR="$1"
else
  PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
fi

unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset DATABASE_URL ENSEMBLE_DB_DSN
unset IMAGE_GEN_MODEL
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export PYTHONDONTWRITEBYTECODE=1

PY="${PYTHON_BIN:-/home/nea/ensemble-src/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  echo "RESULT: FAIL (no python at $PY)"
  exit 1
fi

LOG="/tmp/sonic_preflight_loop_blocking.log"
FAILED=0

echo "=== sonic_preflight_loop_blocking — base run ==="
timeout 300 "$PY" "$SCRIPT_DIR/sonic_preflight_loop_blocking.py" "$PROJECT_DIR" >"$LOG" 2>&1
RC=$?
grep -E '^  |^LEG |^RESULT|^FAIL' "$LOG"
if [ "$RC" -ne 0 ]; then
  echo "BASE RUN FAILED (rc=$RC) — see $LOG"
  FAILED=1
fi

echo
echo "=== sonic_preflight_loop_blocking — counter-mutation matrix ==="
LEGS="$(timeout 120 "$PY" "$SCRIPT_DIR/sonic_preflight_loop_blocking.py" --list-legs 2>/dev/null)"
if [ -z "$LEGS" ]; then
  echo "could not enumerate the legs — the checker is broken"
  echo "RESULT: FAIL"
  exit 1
fi
for LEG in $LEGS; do
  MLOG="/tmp/sonic_preflight_loop_blocking_mutation_${LEG}.log"
  SONIC_LOOP_BLOCKING_MUTATION="$LEG" timeout 300 "$PY" "$SCRIPT_DIR/sonic_preflight_loop_blocking.py" "$PROJECT_DIR" >"$MLOG" 2>&1
  MRC=$?
  if [ "$MRC" -eq 0 ]; then
    echo "MUTATION ${LEG}: VACUOUS — the mutated run still PASSED (the leg has no teeth)"
    FAILED=1
  else
    echo "MUTATION ${LEG}: RED (mutated run exited ${MRC} as required)"
  fi
done

echo
echo "=== sonic_preflight_loop_blocking — M1 source mutation (clone) ==="
MUT_DIR="$(mktemp -d /tmp/sonic_preflight_loop_blocking_mutant.XXXXXX)"
trap 'rm -rf "$MUT_DIR"' EXIT
cp -r "$PROJECT_DIR/daemon" "$PROJECT_DIR/agents" "$PROJECT_DIR/config.yaml" "$MUT_DIR/" 2>/dev/null
"$PY" - "$MUT_DIR" <<'PYMUT'
import sys
from pathlib import Path
root = Path(sys.argv[1])
p = root / "daemon" / "manager.py"
s = p.read_text(encoding="utf-8")
old = "        return await asyncio.to_thread(\n            self.spawn_instance,"
new = "        return self.spawn_instance("
if old not in s:
    sys.stderr.write("MUTATION M1 FAILED TO APPLY: anchor moved\n")
    sys.exit(3)
s = s.replace(old, new, 1)
p.write_text(s, encoding="utf-8")
print("MUTATION M1 APPLIED: facade no longer off-loads to the executor")
PYMUT
if [ $? -ne 0 ]; then
  echo "MUTATION M1: COULD NOT BE APPLIED"
  FAILED=1
else
  MLOG="/tmp/sonic_preflight_loop_blocking_mutation_M1.log"
  timeout 300 "$PY" "$SCRIPT_DIR/sonic_preflight_loop_blocking.py" "$MUT_DIR" >"$MLOG" 2>&1
  MRC=$?
  if [ "$MRC" -eq 0 ]; then
    echo "MUTATION M1: VACUOUS — the mutated run still PASSED"
    FAILED=1
  else
    echo "MUTATION M1: RED (mutated run exited ${MRC} as required)"
  fi
fi

echo
if [ "$FAILED" -eq 0 ]; then
  echo "RESULT: PASS"
  exit 0
fi
echo "RESULT: FAIL (see $LOG and /tmp/sonic_preflight_loop_blocking_mutation_*.log)"
exit 1
