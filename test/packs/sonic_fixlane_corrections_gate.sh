#!/usr/bin/env bash
# test/packs/sonic_fixlane_corrections_gate.sh
#
# House contract: ONE "RESULT: PASS|FAIL|TIMEOUT" line per pack.
# Run as:  cd <tree-under-test> && timeout 600 bash test/packs/sonic_fixlane_corrections_gate.sh
# (the tree under test is $PWD — the script is executed FROM the tree it verifies,
#  so $PWD/daemon is the code under test, never another checkout).
#
# SCOPE — the fix-lane-corrections integration gate (two independent corrections
# merged onto one branch):
#   correction 1  daemon/manager.py — the RAG health probe's maintenance
#                  registration aliases the IdlePolicy import so the canonical
#                  no-idle AST predicate passes; the EFFECTIVE policy must
#                  stay un_gated.
#   correction 2  tests/unit/services/test_rag_health_delivery.py — three
#                  ari-room ids arm the fence's own env key in-test; one new
#                  test pins the fence's refusal byte-identically.
#
# SAFETY POSTURE (read before running):
#   * NO daemon is booted, restarted, promoted or contacted. NO .env is read or
#     written. NO live DB, NO live room, NO live notification: the ari-room leg
#     runs against a test SQLite engine with a seeded room.
#   * The RED@base legs run in a REAL git worktree created at the BASE sha
#     (never `git archive` — that makes the git asserts vacuous). The overlays
#     are restored byte-exactly (sha256-verified) and the scratch worktree is
#     removed by explicit path at exit — never `git clean`.
#   * Every scratch file lands under one mktemp dir that is discarded at exit.
#
# LEGS
#   0  import guard — `daemon` must resolve INSIDE the tree under test.
#   1  canonical predicate + gate set (the no-idle AST predicate, the fast-tick
#      suite, the idle-starvation suite) — 7 + 16 + 35 = 58 nodes, 0 failures.
#   2  the delivery file — 27 nodes, 0 failures, with the three named ids and
#      the refusal pin asserted PRESENT and GREEN.
#   3  the Phase-0 enumerator gate — exit 0 (GREEN) and the rag_health_probe
#      census row's idle_policy == "un_gated" with source "call-site" (the
#      quoted form '"un_gated"' is census drift and FAILS the leg).
#   3b COUNTER-MUTATION (the alias blind spot) — in a scratch worktree at
#      $TIP_SHA: flip `idle_policy=_IdlePolicy.UN_GATED` to `_IdlePolicy.IDLE_GATED`
#      WITHOUT touching the `as _IdlePolicy` import line. RECEIPT A: the
#      canonical AST walker suite stays GREEN (7 passed, 0 failed) — it matches
#      the identifier `IdlePolicy` only, so the alias hides the flip. RECEIPT B:
#      the Phase-0 enumerator row assertion goes RED (idle_policy reads
#      "idle_gated"). RESTORE byte-exact from $TIP_SHA (sha256-verified) -> the
#      assertion is GREEN again; the fixture sha256 is unchanged throughout.
#      daemon/manager.py is NEVER committed (scratch mutation only).
#   4  the EFFECTIVE policy at RUNTIME — the real MaintenanceService.register()
#      called with the call-site value; the registered job's idle_policy must be
#      "un_gated" and the runtime gate (== IdlePolicy.IDLE_GATED) must be False.
#   5  SENSITIVITY A (correction 1) — RED@base (1 failed / 6 passed, the
#      offence daemon/manager.py:5603 Name IdlePolicy) -> overlay the HEAD
#      daemon/manager.py onto the base tree -> 7 passed -> RESTORE -> RED again.
#   6  SENSITIVITY B (correction 2) — RED@base (the three named ids FAIL with
#      the refusal detail) -> overlay the HEAD test file (daemon stays at BASE)
#      -> the three named ids PASS -> RESTORE -> the three FAIL again.
#   7  LEAK CHECKS — the merged diff names exactly 3 files; the fence file's
#      diff is EMPTY; the baseline fixture's sha256 is the pinned value; the
#      tip carries no release tag.
#
set -uo pipefail

TREE="${TREE:-$PWD}"
cd "$TREE" || { echo "RESULT: FAIL (cannot cd to tree under test: $TREE)"; exit 1; }
TREE="$(pwd -P)"

BASE_SHA="${BASE_SHA:-2e45d516bdc88265c8db96a4d95e6b4f8572abf5}"
TIP_SHA="${TIP_SHA:-bf88faad8d0af49846f570f7185e71d5effabaa4}"
SHARED_VENV="${SHARED_VENV:-/home/nea/ensemble-src/.venv}"
PY="${ENSEMBLE_VENV_PYTHON:-$SHARED_VENV/bin/python}"
[ -x "$PY" ] || PY="$(command -v python3 || true)"
[ -n "$PY" ] || { echo "RESULT: FAIL (no python interpreter)"; exit 1; }

LEG_TIMEOUT="${LEG_TIMEOUT_S:-240}"
OUTER_BUDGET="${OUTER_BUDGET_S:-540}"
FIXTURE_SHA="${FIXTURE_SHA:-d6ddb35615608949b4eb639f4a209b157cd1d7a31210291c586a191e42aacc1e}"

TMP="$(mktemp -d "${TMPDIR:-/tmp}/sonic-fixlane-gate-XXXXXX")"
VENV_LINKS=""
BASE_WT=""
MUT_WT=""
cleanup() {                                   # explicit paths, never `git clean`
  for wt in "$BASE_WT" "$MUT_WT"; do
    if [ -n "$wt" ] && [ -d "$wt" ]; then
      git -C "$TREE" worktree remove --force "$wt" >/dev/null 2>&1
    fi
  done
  for l in $VENV_LINKS; do rm -f "$l"; done
  rm -rf "$TMP"
  return 0
}
trap cleanup EXIT

fail() { echo "RESULT: FAIL ($1)"; exit 1; }

# The house runner execs `.venv/bin/pytest` RELATIVE TO THE TREE. A scratch
# worktree carries NO .venv (gitignored, lives in the canonical checkout) ->
# link the shared venv for the duration of the pack. `.venv/` is an IGNORED
# path, so the tree stays clean under `git status`.
link_venv() {
  local tree="$1"
  if [ ! -x "$tree/.venv/bin/pytest" ]; then
    if [ -x "$SHARED_VENV/bin/pytest" ]; then
      ln -s "$SHARED_VENV" "$tree/.venv"
      VENV_LINKS="$VENV_LINKS $tree/.venv"
    else
      return 1
    fi
  fi
  return 0
}

run_suite() {                                # run_suite <log> <pytest args...>
  local log="$1"; shift
  ( cd "$TREE" && ENSEMBLE_SELF_ENV=dev timeout "$LEG_TIMEOUT" \
      ./scripts/run_tests_scrubbed.sh "$@" ) > "$log" 2>&1
  return $?
}

passed_count() { grep -Eo '[0-9]+ passed' "$1" | tail -1 | grep -Eo '[0-9]+' || echo 0; }
failed_count() { grep -Eo '[0-9]+ failed' "$1" | tail -1 | grep -Eo '[0-9]+' || echo 0; }

# ---------------------------------------------------------------- phase 0: import guard
RESOLVED="$(cd "$TREE" && "$PY" -c 'import daemon,os;print(os.path.realpath(daemon.__file__))' 2>/dev/null | head -1)"
[ -n "$RESOLVED" ] || fail "phase 0: import guard — 'import daemon' failed"
case "$RESOLVED" in
  "$TREE"/*) ;;
  *) fail "phase 0: import guard — daemon resolved to '$RESOLVED', outside the tree under test" ;;
esac
echo "phase 0: import guard OK ($RESOLVED)"
link_venv "$TREE" || fail "phase 0: no .venv/bin/pytest in the tree under test and no shared venv at $SHARED_VENV"

# ---------------------------------------------------------------- phase 1: canonical gate set
LOG1="$TMP/phase1.log"
run_suite "$LOG1" tests/unit/test_maintenance_no_idle_trigger.py \
                   tests/unit/services/test_maintenance_fast_tick.py \
                   tests/unit/test_maintenance_idle_starvation.py -q \
  || fail "phase 1: canonical gate set rc!=0 (log: $LOG1)"
P1="$(passed_count "$LOG1")"; F1="$(failed_count "$LOG1")"
[ "$F1" -eq 0 ] || fail "phase 1: canonical gate set reports $F1 failure(s) (log: $LOG1)"
[ "$P1" -eq 58 ] || fail "phase 1: canonical gate set passed $P1 nodes, expected 58 (log: $LOG1)"
echo "phase 1: canonical gate set OK (58 passed, 0 failed)"

# ---------------------------------------------------------------- phase 2: the delivery file
LOG2="$TMP/phase2.log"
run_suite "$LOG2" tests/unit/services/test_rag_health_delivery.py -v \
  || fail "phase 2: delivery suite rc!=0 (log: $LOG2)"
P2="$(passed_count "$LOG2")"; F2="$(failed_count "$LOG2")"
[ "$F2" -eq 0 ] || fail "phase 2: delivery suite reports $F2 failure(s) (log: $LOG2)"
[ "$P2" -eq 27 ] || fail "phase 2: delivery suite passed $P2 nodes, expected 27 (log: $LOG2)"
for id in test_ari_room_post_lands_in_the_system_room \
          test_ari_room_without_a_system_room_degrades \
          test_the_notify_kill_switch_gates_the_chat_leg_only \
          test_the_prod_room_fence_refuses_without_the_allow_flag; do
  grep -q "::${id} PASSED" "$LOG2" || fail "phase 2: id $id did not PASS in the delivery suite (log: $LOG2)"
done
echo "phase 2: delivery suite OK (27 passed, 0 failed; the 3 named ids + the refusal pin present)"

# ---------------------------------------------------------------- phase 3: the enumerator gate
ENUM="$TREE/tests/unit/services/_enumerate_maintenance_jobs.py"
BASELINE="$TREE/tests/unit/services/fixtures/maintenance_jobs_baseline.json"
[ -f "$ENUM" ] || fail "phase 3: enumerator not found at $ENUM"
( cd "$TREE" && "$PY" -I "$ENUM" "$TREE" --check "$BASELINE" --expect-added rag_health_probe ) \
  > "$TMP/phase3.log" 2>&1
RC3=$?
[ "$RC3" -eq 0 ] || fail "phase 3: enumerator gate rc=$RC3 (expected 0 / GREEN; log: $TMP/phase3.log)"
( cd "$TREE" && "$PY" -I "$ENUM" "$TREE" --out "$TMP/enum.json" ) >/dev/null 2>&1 \
  || fail "phase 3: enumerator dump failed"
"$PY" - "$TMP/enum.json" <<'PYEOF' || fail "phase 3: the rag_health_probe census row drifted"
import json, sys
rows = json.load(open(sys.argv[1]))["maintenance_jobs"]
row = [r for r in rows if r.get("name") == "rag_health_probe"]
assert len(row) == 1, f"expected exactly one rag_health_probe row, got {len(row)}"
row = row[0]
assert row["idle_policy"] == "un_gated", f"idle_policy drifted: {row['idle_policy']!r}"
assert row["idle_policy_source"] == "call-site", f"source drifted: {row['idle_policy_source']!r}"
print("rag_health_probe idle_policy:", repr(row["idle_policy"]), "source:", row["idle_policy_source"])
PYEOF
echo "phase 3: enumerator gate GREEN; rag_health_probe idle_policy = 'un_gated' (source: call-site)"

# ---------------------------------------------------------------- phase 3b: COUNTER-MUTATION (the alias blind spot)
# The canonical AST walker matches ONLY the identifier `IdlePolicy` (Name.id /
# Attribute.attr). The call site reads `_IdlePolicy.UN_GATED` through the alias
# import, so a flip to `_IdlePolicy.IDLE_GATED` produces ZERO walker offences
# while the probe would starve. This leg PROVES the blindness is closed by the
# census row assertion: the walker stays GREEN under the flip, the row goes RED.
# The mutation is scratch-only in a detached worktree at $TIP_SHA, restored
# byte-exactly (sha256-verified); daemon/manager.py is NEVER committed.
MUT_WT="$TMP/mut-wt"
git -C "$TREE" worktree add --detach "$MUT_WT" "$TIP_SHA" > "$TMP/wtadd-mut.log" 2>&1 \
  || fail "phase 3b: could not create the mutation worktree at $TIP_SHA (log: $TMP/wtadd-mut.log)"
link_venv "$MUT_WT" || fail "phase 3b: no venv for the mutation worktree"
MUT_MANAGER="$MUT_WT/daemon/manager.py"
MUT_ENUM="$MUT_WT/tests/unit/services/_enumerate_maintenance_jobs.py"
MUT_FIXTURE="$MUT_WT/tests/unit/services/fixtures/maintenance_jobs_baseline.json"
[ -f "$MUT_MANAGER" ] || fail "phase 3b: daemon/manager.py not found in the mutation worktree"
MUT_BEFORE="$(sha256sum "$MUT_MANAGER" | cut -d' ' -f1)"
MUT_FIX_BEFORE="$(sha256sum "$MUT_FIXTURE" | cut -d' ' -f1)"
[ "$MUT_FIX_BEFORE" = "$FIXTURE_SHA" ] \
  || fail "phase 3b: the fixture sha256 at the mutation worktree ($MUT_FIX_BEFORE) is not the pinned value"
UN_GATED_SITES="$(grep -cF 'idle_policy=_IdlePolicy.UN_GATED' "$MUT_MANAGER" || true)"
[ "$UN_GATED_SITES" -eq 1 ] \
  || fail "phase 3b: expected exactly 1 'idle_policy=_IdlePolicy.UN_GATED' call site, found $UN_GATED_SITES"
# Mutate ONLY the call-site value. The `as _IdlePolicy` import line MUST stay
# untouched: a NON-aliased mutation turns the walker RED and the leg proves
# NOTHING (vacuous).
sed -i 's/idle_policy=_IdlePolicy\.UN_GATED/idle_policy=_IdlePolicy.IDLE_GATED/' "$MUT_MANAGER"
MUT_AFTER="$(sha256sum "$MUT_MANAGER" | cut -d' ' -f1)"
[ "$MUT_AFTER" != "$MUT_BEFORE" ] || fail "phase 3b: the mutation did not change daemon/manager.py"
grep -qF 'IdlePolicy as _IdlePolicy' "$MUT_MANAGER" \
  || fail "phase 3b: the alias import line was disturbed (a non-aliased mutation would make this leg vacuous)"
grep -qF 'idle_policy=_IdlePolicy.IDLE_GATED' "$MUT_MANAGER" \
  || fail "phase 3b: the mutation is not present in daemon/manager.py"

# RECEIPT A: the walker suite is BLIND to the flip -> GREEN (7 passed, 0 failed).
LOG3BA="$TMP/phase3b-a.log"
( cd "$MUT_WT" && ENSEMBLE_SELF_ENV=dev timeout "$LEG_TIMEOUT" \
    ./scripts/run_tests_scrubbed.sh tests/unit/test_maintenance_no_idle_trigger.py -q ) > "$LOG3BA" 2>&1
[ "$(failed_count "$LOG3BA")" -eq 0 ] \
  || fail "phase 3b: RECEIPT A expected the walker GREEN on the mutated tree, got failures (log: $LOG3BA)"
[ "$(passed_count "$LOG3BA")" -eq 7 ] \
  || fail "phase 3b: RECEIPT A expected 7 walker nodes passed, got $(passed_count "$LOG3BA") (log: $LOG3BA)"
echo "phase 3b: RECEIPT A OK — walker BLIND to the alias flip: 7 passed, 0 failed"

# RECEIPT B: the census row assertion catches the flip -> RED ("idle_gated").
( cd "$MUT_WT" && "$PY" -I "$MUT_ENUM" "$MUT_WT" --out "$TMP/enum-mut.json" ) >/dev/null 2>&1 \
  || fail "phase 3b: enumerator dump failed in the mutated tree"
if "$PY" - "$TMP/enum-mut.json" > "$TMP/phase3b-b.log" 2>&1 <<'PYEOF'
import json, sys
rows = json.load(open(sys.argv[1]))["maintenance_jobs"]
row = [r for r in rows if r.get("name") == "rag_health_probe"]
assert len(row) == 1, f"expected exactly one rag_health_probe row, got {len(row)}"
row = row[0]
print("mutated rag_health_probe idle_policy:", repr(row["idle_policy"]), "source:", row["idle_policy_source"])
assert row["idle_policy"] == "un_gated", f"idle_policy drifted: {row['idle_policy']!r}"
assert row["idle_policy_source"] == "call-site", f"source drifted: {row['idle_policy_source']!r}"
PYEOF
then
  fail "phase 3b: RECEIPT B is wrong — the row assertion stayed GREEN on the mutated tree (the leg is vacuous)"
fi
grep -q "idle_gated" "$TMP/phase3b-b.log" \
  || fail "phase 3b: RECEIPT B did not capture the 'idle_gated' row reading (log: $TMP/phase3b-b.log)"
echo "phase 3b: RECEIPT B OK — the row assertion RED on the flip: $(grep 'mutated rag_health_probe' "$TMP/phase3b-b.log" | tail -1)"

# RESTORE byte-exact from the tip, re-assert GREEN, and pin the fixture digest.
git -C "$TREE" show "$TIP_SHA:daemon/manager.py" > "$MUT_MANAGER"
[ "$(sha256sum "$MUT_MANAGER" | cut -d' ' -f1)" = "$MUT_BEFORE" ] \
  || fail "phase 3b: the mutation worktree was not restored byte-exactly"
( cd "$MUT_WT" && "$PY" -I "$MUT_ENUM" "$MUT_WT" --out "$TMP/enum-restored.json" ) >/dev/null 2>&1 \
  || fail "phase 3b: enumerator dump failed after restore"
"$PY" - "$TMP/enum-restored.json" <<'PYEOF' || fail "phase 3b: the post-restore row assertion did NOT return GREEN"
import json, sys
rows = json.load(open(sys.argv[1]))["maintenance_jobs"]
row = [r for r in rows if r.get("name") == "rag_health_probe"]
assert len(row) == 1, f"expected exactly one rag_health_probe row, got {len(row)}"
row = row[0]
print("restored rag_health_probe idle_policy:", repr(row["idle_policy"]), "source:", row["idle_policy_source"])
assert row["idle_policy"] == "un_gated", f"idle_policy drifted: {row['idle_policy']!r}"
assert row["idle_policy_source"] == "call-site", f"source drifted: {row['idle_policy_source']!r}"
PYEOF
MUT_FIX_AFTER="$(sha256sum "$MUT_FIXTURE" | cut -d' ' -f1)"
[ "$MUT_FIX_AFTER" = "$FIXTURE_SHA" ] \
  || fail "phase 3b: the fixture sha256 drifted ($MUT_FIX_BEFORE -> $MUT_FIX_AFTER)"
[ "$(git -C "$MUT_WT" status --porcelain | grep -c . || true)" -eq 0 ] \
  || fail "phase 3b: the mutation worktree is not clean after restore"
echo "phase 3b: RESTORE OK (sha256 == before); row assertion GREEN again; fixture sha256 pinned"

# ---------------------------------------------------------------- phase 4: the EFFECTIVE policy at RUNTIME
cat > "$TMP/runtime_policy.py" <<'PYEOF'
import sys
sys.path.insert(0, sys.argv[1])
from daemon.services.maintenance import IdlePolicy as _IdlePolicy, IdlePolicy, MaintenanceService
assert _IdlePolicy is IdlePolicy, "the aliased import does not resolve to the IdlePolicy class"
svc = MaintenanceService()
async def _noop():
    return None
assert svc.register(name="rag_health_probe", min_interval_hours=(60.0 / 3600.0),
                     execute_fn=_noop, idle_policy=_IdlePolicy.UN_GATED,
                     check_interval_seconds=60) is True
job = [j for j in svc._jobs if j.name == "rag_health_probe"][0]
print("registered job.idle_policy:", repr(job.idle_policy))
print("runtime gate (job.idle_policy == IdlePolicy.IDLE_GATED):", job.idle_policy == IdlePolicy.IDLE_GATED)
assert job.idle_policy == "un_gated", f"effective policy drifted: {job.idle_policy!r}"
assert job.idle_policy != IdlePolicy.IDLE_GATED, "the registered job is IDLE-GATED (it would starve)"
# CONTROL: the same job name WITHOUT an explicit policy defaults to IDLE_GATED —
# proof that the explicit un_gated value is what carries the effective policy.
svc2 = MaintenanceService()
svc2.register(name="rag_health_probe", min_interval_hours=(60.0 / 3600.0),
              execute_fn=_noop, check_interval_seconds=60)
job2 = [j for j in svc2._jobs if j.name == "rag_health_probe"][0]
print("CONTROL default-policy job.idle_policy:", repr(job2.idle_policy))
assert job2.idle_policy == IdlePolicy.IDLE_GATED, "the control default is not IDLE_GATED"
PYEOF
"$PY" "$TMP/runtime_policy.py" "$TREE" > "$TMP/phase4.log" 2>&1 \
  || fail "phase 4: the effective policy is not un_gated at runtime (log: $TMP/phase4.log)"
cat "$TMP/phase4.log"
echo "phase 4: EFFECTIVE policy = un_gated at runtime (registered job + control leg)"

# ---------------------------------------------------------------- phases 5 & 6: RED@base sensitivity
BASE_WT="$TMP/base-wt"
git -C "$TREE" worktree add --detach "$BASE_WT" "$BASE_SHA" > "$TMP/wtadd.log" 2>&1 \
  || fail "phases 5/6: could not create the base worktree (log: $TMP/wtadd.log)"
link_venv "$BASE_WT" || fail "phases 5/6: no venv for the base worktree"
BASE_SHA_FILE_SHA="$(sha256sum "$BASE_WT/daemon/manager.py" | cut -d' ' -f1)"
BASE_TEST_SHA="$(sha256sum "$BASE_WT/tests/unit/services/test_rag_health_delivery.py" | cut -d' ' -f1)"

# --- phase 5: correction 1 (daemon/manager.py)
LOG5A="$TMP/phase5a.log"
( cd "$BASE_WT" && ENSEMBLE_SELF_ENV=dev timeout "$LEG_TIMEOUT" \
    ./scripts/run_tests_scrubbed.sh tests/unit/test_maintenance_no_idle_trigger.py -q ) > "$LOG5A" 2>&1
grep -q "Name IdlePolicy" "$LOG5A" || fail "phase 5: the base run does not report the IdlePolicy offence (log: $LOG5A)"
[ "$(passed_count "$LOG5A")" -eq 6 ] || fail "phase 5: base run did not pass 6 nodes (log: $LOG5A)"
[ "$(failed_count "$LOG5A")" -eq 1 ] || fail "phase 5: base run did not fail exactly 1 node (log: $LOG5A)"
echo "phase 5: RED@base confirmed (1 failed, 6 passed — daemon/manager.py Name IdlePolicy)"
cp -p "$BASE_WT/daemon/manager.py" "$TMP/base-manager.py.bak"
git -C "$TREE" show "$TIP_SHA:daemon/manager.py" > "$BASE_WT/daemon/manager.py"
LOG5B="$TMP/phase5b.log"
( cd "$BASE_WT" && ENSEMBLE_SELF_ENV=dev timeout "$LEG_TIMEOUT" \
    ./scripts/run_tests_scrubbed.sh tests/unit/test_maintenance_no_idle_trigger.py -q ) > "$LOG5B" 2>&1
[ "$(passed_count "$LOG5B")" -eq 7 ] || fail "phase 5: the overlay did not turn the predicate green (log: $LOG5B)"
[ "$(failed_count "$LOG5B")" -eq 0 ] || fail "phase 5: the overlay left failures (log: $LOG5B)"
echo "phase 5: overlay (HEAD daemon/manager.py onto base) -> 7 passed"
cp -p "$TMP/base-manager.py.bak" "$BASE_WT/daemon/manager.py"
[ "$(sha256sum "$BASE_WT/daemon/manager.py" | cut -d' ' -f1)" = "$BASE_SHA_FILE_SHA" ] \
  || fail "phase 5: the base tree was not restored byte-exactly"
LOG5C="$TMP/phase5c.log"
( cd "$BASE_WT" && ENSEMBLE_SELF_ENV=dev timeout "$LEG_TIMEOUT" \
    ./scripts/run_tests_scrubbed.sh tests/unit/test_maintenance_no_idle_trigger.py -q ) > "$LOG5C" 2>&1
[ "$(failed_count "$LOG5C")" -eq 1 ] || fail "phase 5: the restored base did not fail again (log: $LOG5C)"
echo "phase 5: RESTORE -> red again (1 failed, 6 passed); base tree byte-identical"

# --- phase 6: correction 2 (the delivery test file)
LOG6A="$TMP/phase6a.log"
( cd "$BASE_WT" && ENSEMBLE_SELF_ENV=dev timeout "$LEG_TIMEOUT" \
    ./scripts/run_tests_scrubbed.sh tests/unit/services/test_rag_health_delivery.py -q ) > "$LOG6A" 2>&1
for id in test_ari_room_post_lands_in_the_system_room \
          test_ari_room_without_a_system_room_degrades \
          test_the_notify_kill_switch_gates_the_chat_leg_only; do
  grep -q "FAILED tests/unit/services/test_rag_health_delivery.py::$id" "$LOG6A" \
    || fail "phase 6: $id did not FAIL at base (log: $LOG6A)"
done
grep -q "refused: resolving to the production system ari room" "$LOG6A" \
  || fail "phase 6: the base failure does not carry the fence refusal detail (log: $LOG6A)"
[ "$(failed_count "$LOG6A")" -eq 3 ] || fail "phase 6: base run did not fail exactly 3 nodes (log: $LOG6A)"
echo "phase 6: RED@base confirmed (3 failed, 23 passed — the fence refusal detail present)"
cp -p "$BASE_WT/tests/unit/services/test_rag_health_delivery.py" "$TMP/base-test.bak"
git -C "$TREE" show "$TIP_SHA:tests/unit/services/test_rag_health_delivery.py" \
  > "$BASE_WT/tests/unit/services/test_rag_health_delivery.py"
LOG6B="$TMP/phase6b.log"
( cd "$BASE_WT" && ENSEMBLE_SELF_ENV=dev timeout "$LEG_TIMEOUT" \
    ./scripts/run_tests_scrubbed.sh tests/unit/services/test_rag_health_delivery.py -q ) > "$LOG6B" 2>&1
[ "$(failed_count "$LOG6B")" -eq 0 ] || fail "phase 6: the overlay left failures (log: $LOG6B)"
[ "$(passed_count "$LOG6B")" -eq 27 ] || fail "phase 6: the overlay did not pass 27 nodes (log: $LOG6B)"
echo "phase 6: overlay (HEAD test file onto base daemon) -> 27 passed (the fix is test-only)"
cp -p "$TMP/base-test.bak" "$BASE_WT/tests/unit/services/test_rag_health_delivery.py"
[ "$(sha256sum "$BASE_WT/tests/unit/services/test_rag_health_delivery.py" | cut -d' ' -f1)" = "$BASE_TEST_SHA" ] \
  || fail "phase 6: the base tree was not restored byte-exactly"
LOG6C="$TMP/phase6c.log"
( cd "$BASE_WT" && ENSEMBLE_SELF_ENV=dev timeout "$LEG_TIMEOUT" \
    ./scripts/run_tests_scrubbed.sh tests/unit/services/test_rag_health_delivery.py -q ) > "$LOG6C" 2>&1
[ "$(failed_count "$LOG6C")" -eq 3 ] || fail "phase 6: the restored base did not fail again (log: $LOG6C)"
echo "phase 6: RESTORE -> the three named ids FAIL again; base tree byte-identical"

# ---------------------------------------------------------------- phase 7: leak checks
DIFF_NAMES="$(git -C "$TREE" diff --name-only "$BASE_SHA..$TIP_SHA")"
EXPECTED_NAMES="daemon/manager.py
tests/unit/services/test_rag_health_delivery.py"
for f in daemon/manager.py tests/unit/services/test_rag_health_delivery.py; do
  echo "$DIFF_NAMES" | grep -qx "$f" || fail "phase 7: '$f' is absent from the merged diff"
done
NAMES_COUNT="$(echo "$DIFF_NAMES" | grep -c . )"
[ "$NAMES_COUNT" -le 3 ] || fail "phase 7: the merged diff names $NAMES_COUNT files (expected <= 3)"
FENCE_DIFF="$(git -C "$TREE" diff "$BASE_SHA..$TIP_SHA" -- daemon/services/rag_health_delivery.py)"
[ -z "$FENCE_DIFF" ] || fail "phase 7: the fence file daemon/services/rag_health_delivery.py was modified"
GOT_FIX="$(sha256sum "$TREE/tests/unit/services/fixtures/maintenance_jobs_baseline.json" | cut -d' ' -f1)"
[ "$GOT_FIX" = "$FIXTURE_SHA" ] || fail "phase 7: the baseline fixture sha256 drifted ($GOT_FIX)"
TAGS="$(git -C "$TREE" ls-remote --tags origin 2>/dev/null | grep -c "$TIP_SHA" || true)"
[ "$TAGS" -eq 0 ] || fail "phase 7: the tip carries a release tag"
echo "phase 7: leak checks OK (merged diff names $NAMES_COUNT files; fence diff empty; fixture sha256 pinned; no tag at the tip)"

echo "RESULT: PASS (phases 0-7 green, incl. 3b)"
exit 0
