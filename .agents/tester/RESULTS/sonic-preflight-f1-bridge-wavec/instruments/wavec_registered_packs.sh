#!/usr/bin/env bash
# SONIC WAVE-C step 4: the two REGISTERED packs (killswitch KS1-KS4, census R1-R6)
# on the FIXED tree (r3) and on PRE-FIX bases (the census must RED).
set -uo pipefail
R3=/home/nea/ensemble-src-wt-sonic-preflight-f1-bridge-r3
PY=/home/nea/ensemble-src/.venv/bin/python
ART="$R3/.agents/tester/RESULTS/sonic-preflight-f1-bridge-artifacts"
OUT=/tmp/wavec_j4_registered
rm -rf "$OUT"; mkdir -p "$OUT"

unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset DATABASE_URL ENSEMBLE_DB_DSN ENSEMBLE_CONFIG
unset ENSEMBLE_SONIC_PREFLIGHT_ENABLED ENSEMBLE_SONIC_PREFLIGHT_AGENTS \
      ENSEMBLE_SONIC_PREFLIGHT_DEADLINE_S ENSEMBLE_SONIC_PREFLIGHT_PROBE_TIMEOUT_S \
      ENSEMBLE_SONIC_PREFLIGHT_MAX_TOKENS ENSEMBLE_SONIC_PREFLIGHT_PROBE_MAX_TOKENS \
      ENSEMBLE_SONIC_PREFLIGHT_FAILURE_CACHE_TTL_S ENSEMBLE_SONIC_PREFLIGHT_CATALOG_CACHE_TTL_S \
      ENSEMBLE_SONIC_PREFLIGHT_MEMBER_MAP ENSEMBLE_SONIC_PREFLIGHT_VISION_CAPABLE_MODELS
unset OPENAI_SELECTABLE_MODELS OPENAI_MODEL OPENAI_API_KEY OPENAI_BASE_URL
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export ENSEMBLE_SELF_ENV=dev
export PYTHONDONTWRITEBYTECODE=1

run() {
  local label="$1"; shift
  local log="$OUT/$label.log"
  timeout 300 "$@" >"$log" 2>&1
  local rc=$?
  echo "### $label -> exit_code=$rc"
  grep -E "^(CHECK|FAIL|CENSUS|KILL-SWITCH|RESULT|  \[)|RESULT|failures" "$log" | tail -25
  echo
}

run "killswitch_FIXED_r3"      "$PY" "$ART/f1t_killswitch_behaviour.py" "$R3"
run "killswitch_PREFIX_7f2aaf96" "$PY" "$ART/f1t_killswitch_behaviour.py" /tmp/sonic-wavec-base-7f2aaf96
run "killswitch_PREFIX_b47351d9f" "$PY" "$ART/f1t_killswitch_behaviour.py" /home/nea/ensemble-src-wt-sonic-preflight-f1-basecheck
run "census_FIXED_r3"          "$PY" "$ART/f1t_route_census.py" "$R3"
run "census_PREFIX_7f2aaf96"   "$PY" "$ART/f1t_route_census.py" /tmp/sonic-wavec-base-7f2aaf96
run "census_PREFIX_b47351d9f"   "$PY" "$ART/f1t_route_census.py" /home/nea/ensemble-src-wt-sonic-preflight-f1-basecheck
run "census_PREFIX_6cd769948c" "$PY" "$ART/f1t_route_census.py" /home/nea/ensemble-src-wt-sonic-preflight-f1-basecheck-new
run "census_PREFIX_917c0bd52"   "$PY" "$ART/f1t_route_census.py" /home/nea/ensemble-src-wt-sonic-preflight-f1-basecheck-tip
echo "J4_DONE"
