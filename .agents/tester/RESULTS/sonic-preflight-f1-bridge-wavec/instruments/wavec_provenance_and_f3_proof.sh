#!/usr/bin/env bash
# SONIC WAVE-C provenance + hygiene + F3 proof
set -uo pipefail
R3=/home/nea/ensemble-src-wt-sonic-preflight-f1-bridge-r3
PY=/home/nea/ensemble-src/.venv/bin/python
OUT=/tmp/wavec_j7_provenance
rm -rf "$OUT"; mkdir -p "$OUT"

echo "=== 1) F3 PROOF: a FOREIGN ENSEMBLE_CONFIG must NOT redirect the pack's config load ==="
cat > /tmp/wavec_foreign_config.yaml <<'YAML'
sonic_preflight:
  enabled: false
openai:
  selectable_models: ["nonsense-model-that-must-not-be-used"]
YAML
# per-variable scrub of everything EXCEPT ENSEMBLE_CONFIG, which is deliberately
# LEFT pointing at a foreign file: the driver must scrub it in-process.
(
  cd "$R3"
  unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
  unset DATABASE_URL ENSEMBLE_DB_DSN
  unset ENSEMBLE_SONIC_PREFLIGHT_ENABLED ENSEMBLE_SONIC_PREFLIGHT_AGENTS \
        ENSEMBLE_SONIC_PREFLIGHT_DEADLINE_S ENSEMBLE_SONIC_PREFLIGHT_PROBE_TIMEOUT_S \
        ENSEMBLE_SONIC_PREFLIGHT_MAX_TOKENS ENSEMBLE_SONIC_PREFLIGHT_PROBE_MAX_TOKENS \
        ENSEMBLE_SONIC_PREFLIGHT_FAILURE_CACHE_TTL_S ENSEMBLE_SONIC_PREFLIGHT_CATALOG_CACHE_TTL_S \
        ENSEMBLE_SONIC_PREFLIGHT_MEMBER_MAP ENSEMBLE_SONIC_PREFLIGHT_VISION_CAPABLE_MODELS
  unset OPENAI_SELECTABLE_MODELS OPENAI_MODEL OPENAI_API_KEY OPENAI_BASE_URL
  export ENSEMBLE_CONFIG=/tmp/wavec_foreign_config.yaml
  export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_SELF_ENV=dev PYTHONDONTWRITEBYTECODE=1
  timeout 300 "$PY" test/packs/sonic_preflight_loop_blocking.py "$R3"
) >"$OUT/f3_foreign_config.log" 2>&1
echo "exit_code=$?"
grep -E "^  T0|^  T1|^LEG T[01] |^RESULT" "$OUT/f3_foreign_config.log"
echo

echo "=== 2) new-test-count arithmetic (r3) ==="
( cd "$R3" && "$PY" -m pytest -q -p no:cacheprovider --collect-only \
    tests/unit/test_spawn_instance_async_facade.py 2>/dev/null | tail -2 )
( cd "$R3" && "$PY" -m pytest -q -p no:cacheprovider --collect-only \
    tests/unit/services/test_sonic_preflight_cache_thread_safety.py 2>/dev/null | tail -2 )
echo

echo "=== 3) hygiene: the developer's trees must be UNMUTATED ==="
for d in /home/nea/ensemble-src-wt-sonic-preflight-f1-basecheck \
         /home/nea/ensemble-src-wt-sonic-preflight-f1-basecheck-new \
         /home/nea/ensemble-src-wt-sonic-preflight-f1-basecheck-tip \
         /home/nea/ensemble-src-wt-sonic-preflight-f1-bridge \
         /home/nea/ensemble-src-wt-sonic-preflight-verify; do
  printf '%-62s HEAD=%s porcelain_lines=%s\n' "$(basename "$d")" \
    "$(git -C "$d" rev-parse --short HEAD 2>/dev/null)" \
    "$(git -C "$d" status --porcelain 2>/dev/null | wc -l)"
done
echo

echo "=== 4) hygiene: the tree under test must still be CLEAN ==="
printf 'r3 HEAD=%s  porcelain_lines=%s\n' \
  "$(git -C "$R3" rev-parse HEAD)" "$(git -C "$R3" status --porcelain | wc -l)"
echo

echo "=== 5) provenance: my git-archive base scratch == commit 7f2aaf960c (byte identity) ==="
for f in daemon/manager.py daemon/tools/instance.py daemon/services/sonic_preflight.py config.yaml; do
  a=$(git -C "$R3" show 7f2aaf960c:"$f" | sha256sum | cut -c1-16)
  b=$(sha256sum "/tmp/sonic-wavec-base-7f2aaf96/$f" | cut -c1-16)
  printf '  %-45s commit=%s scratch=%s %s\n' "$f" "$a" "$b" "$([ "$a" = "$b" ] && echo MATCH || echo MISMATCH)"
done
echo "J7_DONE"
