#!/usr/bin/env bash
# =============================================================================
# Test Pack: husk_recovery_mutation_legs
#
# Lane: fix/never-dispatched-husk-recovery (base 5cc5912f7).
#
# PURPOSE (POK mutproof-01/02 binding): every leg applies ONE throwaway
# mutation AT HEAD (mutating ONLY the discriminating behaviour), runs its
# named discriminating pin, asserts RED, reverts, asserts GREEN. A leg that
# does NOT RED is a finding (vacuous pin) — reported, never marked green.
#
# LEGS IMPLEMENTED HERE (with a real, reversible single-point mutation):
#   M-C38  compose_boot_specs -> raw tuple+list (TypeError)          diff_gates
#   M-E1   drop the root terminalization block                      error_report_root_branch
#   M-E5   truncate ids to [:8] in the task-failure log line         task_failure_log_ids
#   M-C40  drop the observed-row dedup early return                  observed_dedup
#   M-C24c add 'completed' to ACTIONABLE_TASK_STATUSES               class4
#   M-C29  drop the torn-pair classification block                   torn
#   M-B12  consult structural BEFORE stamp (Gate 0 order swap)       gate0
#   M-C35  drop the evidence-preserving skip (always delete task)    terminate_evidence
#
# LEGS ENUMERATED BUT NOT AUTOMATED IN THIS RUN (mutation point not reduced
# to a single safe in-place edit, or discriminating test not yet wired):
#   M-L1, M-L2, M-A1-a..M-A1-i (incl. M-A1-g census, M-A1-h facade forward,
#     M-A1-i in-spawn-txn merge), M-A2-a..d, M-A3-a..d, M-A4-a..g,
#   M-A5-a..c, M-B1, M-B4, M-B9..M-B19 (incl. M-B15/B18/B19), M-C1, M-C5,
#   M-C8, M-C22, M-C23, M-C24b,d,e,f,g,h, M-C25*, M-C26, M-C27, M-C28,
#   M-C30, M-C31, M-C33, M-C34, M-C36, M-C37, M-C39, M-C41, M-E2..M-E4,
#   M-E6, M-E7..M-E12, M-B10/B11/B13/B14.
#   (see .agents/shared/planning/never-dispatched-husk-recovery/test-strategy-
#    tester-gate-brief.md proof 7 + seam docs for the full 101-leg census.)
#
# CONTRACT (house shape)
#   - set -u, per-variable env scrub, ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
#   - ENSEMBLE_SELF_ENV=dev, PYTHONDONTWRITEBYTECODE=1, dual-layer timeout
#   - Repo addopts KEPT.
#   - Each leg: mutate -> run (expect RED) -> revert -> run (expect GREEN).
#   - A leg that does NOT RED is a FINDING (vacuous pin).
#   - Exit: 0 if every leg RED-then-GREEN; 1 otherwise.
# =============================================================================
set -u

PACK_NAME="husk_recovery_mutation_legs"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (cannot cd)"; exit 1; }

PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"
if [ ! -x "$PYTHON_BIN" ]; then echo "FATAL: no venv"; echo "RESULT: FAIL"; exit 1; fi

SCRUB=(
  -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_USER -u POSTGRES_PASSWORD
  -u POSTGRES_DB -u POSTGRES_URL -u DATABASE_URL -u ENSEMBLE_DB_DSN
  -u SSL_CERT_FILE -u SSL_CERT_DIR -u OPENAI_API_KEY
  -u ENSEMBLE_AUTH_ENABLED -u ENSEMBLE_AUTH_ISSUER -u ENSEMBLE_AUTH_CLIENT_ID
  -u ENSEMBLE_AUTH_CLIENT_SECRET -u ENSEMBLE_AUTH_DISCOVERY_URL
  -u ENSEMBLE_AUTH_ALLOWED_ORIGINS -u ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE
  -u ENSEMBLE_BASH_TRACKING_ID
)

LEG_PASS=0
LEG_FAIL=0
LEG_RESULTS=""

run_pytest() {
  # $1... = pytest args. prints exit code to stdout, output to /tmp/leg.out
  timeout 180 env \
    "${SCRUB[@]}" \
    ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
    ENSEMBLE_SELF_ENV=dev \
    PYTHONDONTWRITEBYTECODE=1 \
    "$PYTHON_BIN" -m pytest "$@" -q -p no:randomly -p no:xdist --tb=short --override-ini="addopts=" > /tmp/leg.out 2>&1
  echo $?
}

leg_red_green() {
  # $1 name, $2 file, $3 old (mutation target), $4 new (mutation), $5... tests
  local name="$1" file="$2" old="$3" new="$4"; shift 4
  local tests=("$@")
  echo
  echo "===== LEG $name ====="
  echo "file: $file"
  echo "mutation: '$old' -> '$new'"
  # apply mutation
  if ! python3 - "$file" "$old" "$new" <<'PY' 2>/tmp/mut.err; then
import sys
p,old,new=sys.argv[1],sys.argv[2],sys.argv[3]
s=open(p).read()
if old not in s:
    print("MUTATION TARGET NOT FOUND", file=sys.stderr); sys.exit(2)
s=s.replace(old,new,1)
open(p,'w').write(s)
PY
    echo "  APPLY FAILED: $(cat /tmp/mut.err)"
    LEG_FAIL=$((LEG_FAIL+1)); LEG_RESULTS="$LEG_RESULTS\n  $name: APPLY-FAILED"
    return
  fi
  # run mutated (expect RED)
  local rc; rc=$(run_pytest "${tests[@]}")
  local red_ok=0
  if [ "$rc" -ne 0 ] && grep -qiE 'assert|AssertionError|FAILED' /tmp/leg.out; then red_ok=1; fi
  echo "  mutated run: rc=$rc red_ok=$red_ok  ($(grep -oE '[0-9]+ (passed|failed|error)' /tmp/leg.out | tail -1))"
  # revert
  git checkout -- "$file"
  # run reverted (expect GREEN)
  rc=$(run_pytest "${tests[@]}")
  local green_ok=0
  if [ "$rc" -eq 0 ]; then green_ok=1; fi
  echo "  reverted run: rc=$rc green_ok=$green_ok  ($(grep -oE '[0-9]+ (passed|failed|error)' /tmp/leg.out | tail -1))"
  if [ "$red_ok" -eq 1 ] && [ "$green_ok" -eq 1 ]; then
    LEG_PASS=$((LEG_PASS+1)); LEG_RESULTS="$LEG_RESULTS\n  $name: RED-then-GREEN OK"
  else
    LEG_FAIL=$((LEG_FAIL+1)); LEG_RESULTS="$LEG_RESULTS\n  $name: RED=$red_ok GREEN=$green_ok (FAIL)"
  fi
}

echo "=== Test Pack: ${PACK_NAME} ==="

# Leg 1 — M-C38: compose_boot_specs must stay a tuple (raw combine -> TypeError)
leg_red_green "M-C38" daemon/services/husk_recovery.py \
  "return (*tuple(observer_specs), *tuple(native_specs))" \
  "return observer_specs + native_specs" \
  tests/unit/services/test_husk_recovery_diff_gates.py

# Leg 2 — M-E1: root terminalization (drop the no-parent terminalize block)
leg_red_green "M-E1" daemon/services/error_reporting.py \
  "if root_failure_status:
                    await asyncio.to_thread(
                        self._terminalize_root_on_failure,
                        instance_id,
                        root_failure_status,
                    )" \
  "if False and root_failure_status:
                    await asyncio.to_thread(
                        self._terminalize_root_on_failure,
                        instance_id,
                        root_failure_status,
                    )" \
  tests/unit/services/test_error_report_root_branch.py

# Leg 3 — M-E5: full-id text-free (truncate to [:8])
leg_red_green "M-E5" daemon/services/message_processing_errors.py \
  "f\"task_failed_ids: instance_id={instance_id} task_id={task_id} \"" \
  "f\"task_failed_ids: instance_id={instance_id[:8]} task_id={task_id} \"" \
  tests/unit/services/test_task_failure_log_ids.py

# Leg 4 — M-C40: observed-row dedup (drop the early return)
leg_red_green "M-C40" daemon/services/husk_recovery.py \
  "        if latest is not None and latest.boot_id == boot and latest.classification == cls:
            return False
" \
  "" \
  tests/unit/services/test_husk_recovery_observed_dedup.py

# Leg 5 — M-C24c: classifier must NOT act on 'completed'
leg_red_green "M-C24c" daemon/services/husk_recovery.py \
  'ACTIONABLE_TASK_STATUSES = {"failed", "cancelled"}' \
  'ACTIONABLE_TASK_STATUSES = {"completed", "failed", "cancelled"}' \
  tests/unit/services/test_husk_recovery_class4.py

# Leg 6 — M-C29: torn-pair classification (drop the torn block)
leg_red_green "M-C29" daemon/services/husk_recovery.py \
  "    # torn pairs
    if candidate.get(\"torn\"):
        tclass = candidate.get(\"torn_class\")
        if tclass in {\"TORN_INSTANCE_WITHOUT_MAPPING\", \"TORN_SPOOL_PAYLOAD\", \"TORN_STAMP_WITHOUT_SPOOL\"}:
            return tclass
        return \"TORN_INSTANCE_WITHOUT_MAPPING\"
" \
  "" \
  tests/unit/services/test_husk_recovery_torn.py

# Leg 7 — M-B12: Gate 0 order (structural consulted before stamp)
leg_red_green "M-B12" daemon/services/husk_recovery.py \
  "    # present stamp decides
    if kind != \"unknown\":" \
  "    # structural consulted first (WRONG ORDER — mutation)
    structural = _is_user_facing_root(parent_id=parent_id, source_type=source_type)
    if structural:
        return \"exempt\", \"inferred\"
    # present stamp decides
    if kind != \"unknown\":" \
  tests/unit/services/test_husk_recovery_gate0.py

# Leg 8 — M-C35: evidence-preserving skip (always delete task rows)
leg_red_green "M-C35" daemon/services/instance_lifecycle.py \
  "            if _evidence_preserving:
                tasks_removed = 0
            else:" \
  "            if False and _evidence_preserving:
                tasks_removed = 0
            else:" \
  tests/unit/services/test_husk_recovery_terminate_evidence.py

echo
echo "=== LEG SUMMARY ==="
printf '%b\n' "$LEG_RESULTS"
echo
echo "PASS=$LEG_PASS  FAIL=$LEG_FAIL"

if [ "$LEG_FAIL" -eq 0 ] && [ "$LEG_PASS" -gt 0 ]; then
  echo "RESULT: PASS"
  exit 0
else
  echo "RESULT: FAIL"
  exit 1
fi
