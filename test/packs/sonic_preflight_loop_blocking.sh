#!/usr/bin/env bash
# Test Pack: sonic_preflight_loop_blocking
#
# THE TIMING PIN for the sonic pre-flight event-loop block: during a sonic
# spawn the event loop must not block beyond a STATED bound of 1.0 s.
#
# THE CONTRACT:
#   * NO network, NO DB, NO daemon boot, NO live-install contact.
#   * the GATE-RELEVANT env is scrubbed PER VARIABLE (NEVER the glob form
#     `env -u POSTGRES_*` — bash does not glob env names, so that idiom is a
#     silent NO-OP): the sonic gate's own knobs (kill-switch, agent set,
#     deadlines, member map, vision set, cache TTLs) and the provider
#     coordinates the gate reads (OPENAI_SELECTABLE_MODELS / OPENAI_MODEL /
#     OPENAI_API_KEY / OPENAI_BASE_URL) are unset ONE BY ONE, so the ambient
#     environment cannot change what the gate does.  ENSEMBLE_CONFIG is in
#     that list for a specific reason: it is the ONE variable that REDIRECTS
#     the config load (it points `load_config()` at another config
#     file/path) — scrubbed PER VARIABLE, so the load resolves to the TREE
#     UNDER TEST's ./config.yaml.  The driver repeats the same scrub
#     IN-PROCESS (it must stay hermetic when the driver is run directly,
#     without this wrapper).
#   * the driver CHDIR's into the TREE UNDER TEST, so `load_config()` reads
#     THAT tree's config.yaml (never the caller's).  This wrapper also cd's
#     into the tree under test for the same reason.
#   * the counter-mutation matrix: every leg carries ONE planted
#     counter-mutation; a mutated run that still passes is VACUOUS and fails
#     this pack loudly.  M1 and M5-drop-await are SOURCE mutations applied to
#     a mktemp CLONE of the tree (the tree under test is never mutated).
#
# A worktree has NO .venv of its own — the canonical venv is used and the pack
# runs FROM THE WORKTREE ROOT, so the daemon package resolves from the tree
# under test.
set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
if [ -n "${1:-}" ]; then
  if ! cd "$1"; then
    echo "RESULT: FAIL (cannot enter the tree under test: $1)"
    exit 1
  fi
  PROJECT_DIR="$(pwd)"
else
  PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
fi

# Per-variable POSTGRES_* scrub — NEVER the glob form `env -u POSTGRES_*`
# (bash does not glob env names, so that idiom is a silent NO-OP).
unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset DATABASE_URL ENSEMBLE_DB_DSN
# Pin the image-generation purpose model so the pack is hermetic.
unset IMAGE_GEN_MODEL
# GATE-RELEVANT env — scrubbed PER VARIABLE (one unset per name).
# ENSEMBLE_CONFIG is in this list because it is the ONE variable that
# REDIRECTS the config load (it points load_config() at another config
# file/path); with it scrubbed, the load resolves to the TREE UNDER TEST's
# ./config.yaml (the driver chdir's there, the wrapper cd's there).
unset ENSEMBLE_CONFIG
unset ENSEMBLE_SONIC_PREFLIGHT_ENABLED
unset ENSEMBLE_SONIC_PREFLIGHT_AGENTS
unset ENSEMBLE_SONIC_PREFLIGHT_DEADLINE_S
unset ENSEMBLE_SONIC_PREFLIGHT_PROBE_TIMEOUT_S
unset ENSEMBLE_SONIC_PREFLIGHT_MAX_TOKENS
unset ENSEMBLE_SONIC_PREFLIGHT_PROBE_MAX_TOKENS
unset ENSEMBLE_SONIC_PREFLIGHT_FAILURE_CACHE_TTL_S
unset ENSEMBLE_SONIC_PREFLIGHT_CATALOG_CACHE_TTL_S
unset ENSEMBLE_SONIC_PREFLIGHT_MEMBER_MAP
unset ENSEMBLE_SONIC_PREFLIGHT_VISION_CAPABLE_MODELS
unset OPENAI_SELECTABLE_MODELS
unset OPENAI_MODEL
unset OPENAI_API_KEY
unset OPENAI_BASE_URL
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export PYTHONDONTWRITEBYTECODE=1

PY="${PYTHON_BIN:-/home/nea/ensemble-src/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  echo "RESULT: FAIL (no python at $PY)"
  exit 1
fi

# Run from the TREE UNDER TEST so the daemon package resolves from it and
# `load_config()` (./config.yaml) reads ITS config.
cd "$PROJECT_DIR" || {
  echo "RESULT: FAIL (cannot enter the tree under test: $PROJECT_DIR)"
  exit 1
}

LOG="/tmp/sonic_preflight_loop_blocking.log"
FAILED=0
MUTATIONS=0

echo "=== sonic_preflight_loop_blocking — base run (tree under test: $PROJECT_DIR) ==="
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
  MUTATIONS=$((MUTATIONS + 1))
  if [ "$MRC" -eq 0 ]; then
    echo "MUTATION ${LEG}: VACUOUS — the mutated run still PASSED (the leg has no teeth)"
    FAILED=1
  else
    echo "MUTATION ${LEG}: RED (mutated run exited ${MRC} as required)"
  fi
done

echo
echo "=== sonic_preflight_loop_blocking — M1 source mutation (clone): the hop removed ==="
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
print("MUTATION M1 APPLIED: the facade no longer off-loads to the executor")
PYMUT
if [ $? -ne 0 ]; then
  echo "MUTATION M1: COULD NOT BE APPLIED"
  FAILED=1
else
  MLOG="/tmp/sonic_preflight_loop_blocking_mutation_M1.log"
  timeout 300 "$PY" "$SCRIPT_DIR/sonic_preflight_loop_blocking.py" "$MUT_DIR" >"$MLOG" 2>&1
  MRC=$?
  MUTATIONS=$((MUTATIONS + 1))
  if [ "$MRC" -eq 0 ]; then
    echo "MUTATION M1: VACUOUS — the mutated run still PASSED"
    FAILED=1
  else
    echo "MUTATION M1: RED (mutated run exited ${MRC} as required)"
  fi
fi

echo
echo "=== sonic_preflight_loop_blocking — M5-drop-await source mutation (clone) ==="
DROP_DIR="$(mktemp -d /tmp/sonic_preflight_loop_blocking_dropawait.XXXXXX)"
trap 'rm -rf "$MUT_DIR" "$DROP_DIR"' EXIT
cp -r "$PROJECT_DIR/daemon" "$PROJECT_DIR/agents" "$PROJECT_DIR/config.yaml" "$DROP_DIR/" 2>/dev/null
"$PY" - "$DROP_DIR" <<'PYMUT'
import sys
from pathlib import Path
root = Path(sys.argv[1])
p = root / "daemon" / "sources" / "adapters" / "slack" / "thread_manager.py"
s = p.read_text(encoding="utf-8")
old = "= await self._manager.spawn_instance_async("
new = "= self._manager.spawn_instance_async("
if old not in s:
    sys.stderr.write("MUTATION M5-drop-await FAILED TO APPLY: anchor moved\n")
    sys.exit(3)
s = s.replace(old, new, 1)
p.write_text(s, encoding="utf-8")
print("MUTATION M5-drop-await APPLIED: the slack call site no longer awaits "
      "spawn_instance_async()")
PYMUT
if [ $? -ne 0 ]; then
  echo "MUTATION M5-drop-await: COULD NOT BE APPLIED"
  FAILED=1
else
  MLOG="/tmp/sonic_preflight_loop_blocking_mutation_M5-drop-await.log"
  timeout 300 "$PY" "$SCRIPT_DIR/sonic_preflight_loop_blocking.py" "$DROP_DIR" >"$MLOG" 2>&1
  MRC=$?
  MUTATIONS=$((MUTATIONS + 1))
  if [ "$MRC" -eq 0 ]; then
    echo "MUTATION M5-drop-await: VACUOUS — the mutated run still PASSED"
    FAILED=1
  else
    echo "MUTATION M5-drop-await: RED (mutated run exited ${MRC} as required)"
    grep -E '^LEG T5 |^    .*NOT awaited' "$MLOG" | head -3
  fi
fi

echo
echo "mutations exercised: ${MUTATIONS}"
if [ "$FAILED" -eq 0 ]; then
  echo "RESULT: PASS"
  exit 0
fi
echo "RESULT: FAIL (see $LOG and /tmp/sonic_preflight_loop_blocking_mutation_*.log)"
exit 1
