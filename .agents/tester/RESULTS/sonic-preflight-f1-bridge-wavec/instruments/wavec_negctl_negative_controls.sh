#!/usr/bin/env bash
# SONIC WAVE-C negative control: the timing pin's driver against PRE-FIX trees.
# Each MUST exit 1 with a measured pre-fix block ABOVE the 1.0 s bound.
set -uo pipefail
R3=/home/nea/ensemble-src-wt-sonic-preflight-f1-bridge-r3
PY=/home/nea/ensemble-src/.venv/bin/python
DRV="$R3/test/packs/sonic_preflight_loop_blocking.py"
OUT=/tmp/wavec_j3_negctl

rm -rf "$OUT"; mkdir -p "$OUT"

# per-variable POSTGRES_* scrub — NEVER the glob form `env -u POSTGRES_*`
unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset DATABASE_URL ENSEMBLE_DB_DSN
unset ENSEMBLE_CONFIG
unset ENSEMBLE_SONIC_PREFLIGHT_ENABLED ENSEMBLE_SONIC_PREFLIGHT_AGENTS \
      ENSEMBLE_SONIC_PREFLIGHT_DEADLINE_S ENSEMBLE_SONIC_PREFLIGHT_PROBE_TIMEOUT_S \
      ENSEMBLE_SONIC_PREFLIGHT_MAX_TOKENS ENSEMBLE_SONIC_PREFLIGHT_PROBE_MAX_TOKENS \
      ENSEMBLE_SONIC_PREFLIGHT_FAILURE_CACHE_TTL_S ENSEMBLE_SONIC_PREFLIGHT_CATALOG_CACHE_TTL_S \
      ENSEMBLE_SONIC_PREFLIGHT_MEMBER_MAP ENSEMBLE_SONIC_PREFLIGHT_VISION_CAPABLE_MODELS
unset OPENAI_SELECTABLE_MODELS OPENAI_MODEL OPENAI_API_KEY OPENAI_BASE_URL
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export ENSEMBLE_SELF_ENV=dev
export PYTHONDONTWRITEBYTECODE=1

run_one() {
  local label="$1"; local tree="$2"
  echo "=== NEGATIVE CONTROL ${label} :: ${tree} ==="
  echo "--- tree HEAD (git) ---"
  if [ -e "$tree/.git" ]; then
    git -C "$tree" rev-parse HEAD
  else
    echo "(no .git — my own git-archive scratch tree; content sha recorded separately)"
  fi
  local log="${OUT}/${label}.log"
  ( cd "$tree" && timeout 300 "$PY" "$DRV" "$tree" ) >"$log" 2>&1
  local rc=$?
  echo "exit_code=${rc}"
  grep -E '^  T0|^RESULT' "$log"
  echo "---"
}

run_one "b47351d9f" "/home/nea/ensemble-src-wt-sonic-preflight-f1-basecheck"
run_one "6cd769948c" "/home/nea/ensemble-src-wt-sonic-preflight-f1-basecheck-new"
run_one "917c0bd52" "/home/nea/ensemble-src-wt-sonic-preflight-f1-basecheck-tip"
run_one "7f2aaf960c" "/tmp/sonic-wavec-base-7f2aaf96"
echo "NEGCTL_DONE"
