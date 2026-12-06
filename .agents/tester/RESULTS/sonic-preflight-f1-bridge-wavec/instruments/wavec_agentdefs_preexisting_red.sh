#!/usr/bin/env bash
# SONIC WAVE-C step 5c: sonic_agent_defs_unit_test — expected PRE-EXISTING red
# {A3, A9} on BOTH the frame (r3 tip) and the pre-fix base (7f2aaf960c).
# The full pack runs in MY OWN scratch worktrees (the pack may create .venv);
# the static layer ALSO runs directly in the read-only r3 tree.
set -uo pipefail
OUT=/tmp/wavec_j5c_agentdefs
rm -rf "$OUT"; mkdir -p "$OUT"
PY=/home/nea/ensemble-src/.venv/bin/python

unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset DATABASE_URL ENSEMBLE_DB_DSN
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export ENSEMBLE_SELF_ENV=dev
export PYTHONDONTWRITEBYTECODE=1

run_full() {
  local label="$1"; local tree="$2"
  local log="$OUT/pack_$label.log"
  ( cd "$tree" && timeout 300 bash test/packs/sonic_agent_defs_unit_test.sh ) >"$log" 2>&1
  local rc=$?
  echo "### FULL PACK ${label} (tree=${tree}) -> exit_code=${rc}"
  grep -E "^(CHECK|FAIL|LEG|RESULT)|A3|A9|FAIL:" "$log" | head -20
  echo "--- failing-leg ids ---"
  grep -oE "\bA[0-9]+\b" "$log" | sort -u | tr '\n' ' '; echo
  echo
}

run_static_only() {
  local label="$1"; local tree="$2"
  local log="$OUT/static_$label.log"
  ( cd "$tree" && timeout 300 python3 test/packs/sonic_agent_defs_checks.py --static --self-test ) >"$log" 2>&1
  local rc=$?
  echo "### STATIC LAYER ${label} (tree=${tree}) -> exit_code=${rc}"
  tail -12 "$log"
  echo
}

# (1) static layer directly in the READ-ONLY frame tree (no mutation: no .venv, no bytecode)
run_static_only "r3_FRAME_readonly" /home/nea/ensemble-src-wt-sonic-preflight-f1-bridge-r3
# (2) full pack in my scratch worktree at the r3 tip
run_full "r3_scratch" /home/nea/ensemble-src-wt-sonic-wavec-r3
# (3) full pack in my scratch worktree at the pre-fix base
run_full "base_7f2aaf96_scratch" /home/nea/ensemble-src-wt-sonic-wavec-base-7f2aaf96
echo "J5C_DONE"
