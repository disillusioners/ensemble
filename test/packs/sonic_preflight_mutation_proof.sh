#!/usr/bin/env bash
# Test Pack: sonic_preflight_mutation_proof
#
# THE SONIC TESTER'S OWN INSTRUMENT for the sonic pre-flight provider-
# permission gate (commission `sonic-model-pin-preflight`, merged tip
# 91f99cdbd).  It is INDEPENDENT of the commission's own pack
# (`sonic_model_preflight_checks.py`): a different fake provider, a
# different config construction (the REAL `daemon.config.SonicPreflightConfig`,
# so the SHIPPED member map is the object under test), and its own network
# tripwire.  A pack that grades itself is not evidence.
#
# The contract:
#   * NO network, NO DB, NO daemon boot, NO live-install contact.
#   * every leg is proven GREEN on the fake provider and proven RED by
#     ONE planted counter-mutation (SONIC_PREFLIGHT_PROOF_MUTATION=<leg-id>).
#     A mutated run that still passes is VACUOUS and fails this pack loudly.
#
# A worktree has NO .venv of its own — the canonical venv is used and the
# pack runs FROM THE WORKTREE ROOT, so the daemon package resolves from
# the CWD (this exercises the WORKTREE's code, not the canonical checkout).
set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$PROJECT_DIR"

# Per-variable POSTGRES_* scrub — NEVER the glob form `env -u POSTGRES_*`
# (bash does not glob env names, so that idiom is a silent NO-OP).
unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset DATABASE_URL ENSEMBLE_DB_DSN
# Pin the image-generation purpose model so the pack is hermetic.
unset IMAGE_GEN_MODEL
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export PYTHONDONTWRITEBYTECODE=1

PY="${PYTHON_BIN:-/home/nea/ensemble-src/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  echo "RESULT: FAIL (no python at $PY)"
  exit 1
fi

LOG="/tmp/sonic_preflight_mutation_proof.log"
FAILED=0

echo "=== sonic_preflight_mutation_proof — base run (every leg green) ==="
timeout 300 "$PY" test/packs/sonic_preflight_mutation_proof_checks.py >"$LOG" 2>&1
RC=$?
grep -E '^LEG |^RESULT' "$LOG"
if [ "$RC" -ne 0 ]; then
  echo "BASE RUN FAILED (rc=$RC) — see $LOG"
  FAILED=1
fi

echo
echo "=== sonic_preflight_mutation_proof — counter-mutation matrix ==="
LEGS="$(timeout 120 "$PY" test/packs/sonic_preflight_mutation_proof_checks.py --list-legs 2>/dev/null)"
if [ -z "$LEGS" ]; then
  # The checker has no --list-legs; enumerate from the source instead.
  LEGS="$(grep -oE 'Leg\("[A-Za-z0-9]+"' test/packs/sonic_preflight_mutation_proof_checks.py \
          | sed 's/Leg("//; s/"//' | tr '\n' ' ')"
fi
if [ -z "$LEGS" ]; then
  echo "could not enumerate the legs — the checker is broken"
  echo "RESULT: FAIL"
  exit 1
fi
for LEG in $LEGS; do
  MLOG="/tmp/sonic_preflight_proof_mutation_${LEG}.log"
  SONIC_PREFLIGHT_PROOF_MUTATION="$LEG" timeout 300 "$PY" \
    test/packs/sonic_preflight_mutation_proof_checks.py >"$MLOG" 2>&1
  MRC=$?
  if [ "$MRC" -eq 0 ]; then
    echo "MUTATION ${LEG}: VACUOUS — the mutated run still PASSED (the leg has no teeth)"
    FAILED=1
  else
    echo "MUTATION ${LEG}: RED (mutated run exited ${MRC} as required)"
    grep -E "^LEG ${LEG} " "$MLOG" | head -2
  fi
done

echo
if [ "$FAILED" -eq 0 ]; then
  echo "RESULT: PASS"
  exit 0
fi
echo "RESULT: FAIL (see $LOG and /tmp/sonic_preflight_proof_mutation_*.log)"
exit 1
