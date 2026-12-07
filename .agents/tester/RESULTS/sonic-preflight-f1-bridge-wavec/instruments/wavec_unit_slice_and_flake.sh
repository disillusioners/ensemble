#!/usr/bin/env bash
# SONIC WAVE-C step 6: unit evidence.
#  (a) cache thread-safety x3 (flake probe)
#  (b) the two census pin tests
#  (c) the 17-file slice on the frame and on the pre-fix base (same 5 node ids)
set -uo pipefail
PY=/home/nea/ensemble-src/.venv/bin/python
R3=/home/nea/ensemble-src-wt-sonic-preflight-f1-bridge-r3
BASE=/home/nea/ensemble-src-wt-sonic-wavec-base-7f2aaf96
OUT=/tmp/wavec_j6_unit
rm -rf "$OUT"; mkdir -p "$OUT"

unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset DATABASE_URL ENSEMBLE_DB_DSN ENSEMBLE_CONFIG
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export ENSEMBLE_SELF_ENV=dev
export PYTHONDONTWRITEBYTECODE=1

SLICE=(
  tests/test_council_tools.py
  tests/test_governor_recursion_acceptance_walk.py
  tests/test_snapshot_behavior_spot.py
  tests/unit/services/test_sonic_preflight_cache_thread_safety.py
  tests/unit/services/test_spawn_intent_txn.py
  tests/unit/sources/test_mint_site_census.py
  tests/unit/test_spawn_instance_async_facade.py
  tests/unit/test_spawn_lane_mcp_preload.py
  tests/unit/tools/test_instance_auto_join.py
  tests/unit/tools/test_question_tool_root_gate.py
  tests/unit/tools/test_send_message_status_prose.py
  tests/unit/tools/test_snapshot_tools.py
  tests/unit/tools/test_snapshot_v3.py
  tests/unit/tools/test_spawn_councilor_default_version.py
  tests/unit/tools/test_spawn_instance_default_version.py
  tests/unit/tools/test_spawn_room_join.py
  tests/unit/tools/test_version_tag_tool_resolution.py
)

# (a) flake probe x3 on the frame
for i in 1 2 3; do
  ( cd "$R3" && timeout 600 "$PY" -m pytest -q -p no:cacheprovider \
      tests/unit/services/test_sonic_preflight_cache_thread_safety.py ) >"$OUT/flake_$i.log" 2>&1
  echo "### FLAKE RUN $i -> exit_code=$? :: $(tail -1 "$OUT/flake_$i.log")"
done
echo

# (b) the two census pin tests on the frame
( cd "$R3" && timeout 600 "$PY" -m pytest -q -p no:cacheprovider \
    tests/unit/sources/test_mint_site_census.py tests/unit/tools/test_instance_auto_join.py ) \
    >"$OUT/census_pins_r3.log" 2>&1
echo "### CENSUS PINS (r3) -> exit_code=$? :: $(tail -1 "$OUT/census_pins_r3.log")"
echo

# (c1) the 17-file slice on the frame
( cd "$R3" && timeout 900 "$PY" -m pytest -q -p no:cacheprovider "${SLICE[@]}" ) \
    >"$OUT/slice_r3.log" 2>&1
echo "### SLICE (r3, 17 files) -> exit_code=$?"
tail -2 "$OUT/slice_r3.log"
grep -E "^(FAILED|ERROR)" "$OUT/slice_r3.log" | sort > "$OUT/slice_r3_failures.txt"
echo "--- failing node ids (r3) ---"; cat "$OUT/slice_r3_failures.txt"
echo

# (c2) the same slice on the pre-fix base (the NEW facade test file does not exist there)
BASE_SLICE=()
for f in "${SLICE[@]}"; do
  [ -f "$BASE/$f" ] && BASE_SLICE+=("$f")
done
echo "base slice file count: ${#BASE_SLICE[@]}"
( cd "$BASE" && timeout 900 "$PY" -m pytest -q -p no:cacheprovider "${BASE_SLICE[@]}" ) \
    >"$OUT/slice_base.log" 2>&1
echo "### SLICE (base 7f2aaf960c, ${#BASE_SLICE[@]} files) -> exit_code=$?"
tail -2 "$OUT/slice_base.log"
grep -E "^(FAILED|ERROR)" "$OUT/slice_base.log" | sort > "$OUT/slice_base_failures.txt"
echo "--- failing node ids (base) ---"; cat "$OUT/slice_base_failures.txt"
echo
echo "### DIFF of the failing sets (base vs r3) ###"
diff "$OUT/slice_base_failures.txt" "$OUT/slice_r3_failures.txt" && echo "IDENTICAL failing sets"
echo "J6_DONE"
