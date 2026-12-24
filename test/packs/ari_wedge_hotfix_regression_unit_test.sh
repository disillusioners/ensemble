#!/usr/bin/env bash
# =============================================================================
# Test Pack: ari_wedge_hotfix_regression_unit_test
#
# Lane: ari-m6-pack (commission ari-wedge hotfix) - the SINGLE-COMMAND
#       verification wave for the ari chat-wedge hotfix (live incident
#       2026-12-24 on release v0.32.142: an `ari` instance stuck in
#       status=waiting_children never drains its own queue, every new
#       message job for it is DEFERRED, the Discord chat dies and the
#       daemon event loop starves). Authority report:
#       /home/nea/ari-wedge-handoff-20261224/REPORT-ari-chat-wedge-2026-12-24.md
#       section 11.4 - the regression assertions; this pack exercises a SUBSET
#       of them (see WHAT IT PINS and WHAT IT DOES NOT CLAIM below).
#
# WHAT IT PINS - the five regression suites that carry the hotfix's
# acceptance assertions. The assertions this pack ACTUALLY carries are:
# D1 (dispatch eligibility), D2 (pattern-(h) job-scoped finalisation),
# D4 (the true terminate outcome), D5 (the mapper's dead-instance rule),
# D6 (a revived instance inherits no stale claim) and the regression guard
# that TWO TURNS NEVER DRIVE ONE INSTANCE:
#   1. tests/job_queue/test_zombie_active_close_job_scope.py    (ari-m1-mission-live)
#      D2 - the (h) close's JOB-SCOPED mission-live hold: a job whose OWN
#      task is completed/cancelled IS finalised by the pattern-(h)
#      reconciler even while a sibling tree member holds a live task
#      (`finalized >= 1`, not `mission_live_holds`). The dispatchability
#      assertion is NOT here - it lives in file 2.
#   2. tests/unit/repositories/test_auto_continue_candidates.py (ari-m2-dispatch)
#      D1 - the WAITING_CHILDREN exclusion removal: an instance in
#      status='waiting_children' with a pending own-queue message IS selected
#      by find_auto_continue_candidates (the status is INFORMATIONAL, the bus
#      owns liveness), while the other five excluded statuses
#      (PAUSED/TERMINATED/COMPLETED/ERROR/FAILED) stay excluded.
#   3. tests/test_sources_mapper.py                            (ari-m3-mapper)
#      D5 - a soft-terminated instance is treated as dead by the mapper: a
#      new message for that source creates a FRESH instance.
#   4. tests/unit/routers/test_instances_terminate_outcome.py   (ari-m4-terminate)
#      D4 - DELETE /api/instances/{id} on a status='error' instance reports
#      the TRUE OUTCOME (the response body, not just the HTTP code).
#   5. tests/job_queue/test_revive_no_stale_claim.py            (ari-m5-revive)
#      D6 + the regression guard - a revived instance does NOT inherit a
#      stale claim, and two turns never drive one instance.
#
# WHAT IT DOES NOT CLAIM (read before citing this pack as evidence):
#   - D3 (the claim-gate staleness escape) is DELIBERATELY NOT COVERED. The
#     claim-gate belt stays untouched in this release (authority report
#     section 11.5: ship the dispatch-eligibility change with the belt
#     untouched) - this pack proves nothing about it.
#   - D7 (per-queue head-of-line blocking - the candidate selection must
#     ADVANCE past a job that cannot start) is a SEPARATE defect, outside
#     this commission's scope, implemented by no module in this release and
#     covered by none of the five target files. This pack does NOT claim it.
#
# EXPECTED RESULT AT BASE (ddfb9a903, PRE-MERGE): RED BY DESIGN. The five
#   target files land with modules ari-m1..ari-m5 (merge slots 1-5, BEFORE
#   this pack's slot 6), so at this base the pack MUST print
#   "RESULT: FAIL (the registered target <path> is missing)" and exit 1 -
#   LOUD, never a silent pass. The pack goes GREEN only after slots 1-5
#   merge. Do NOT weaken the pack to go green at the base.
#
# CONTRACT (house shape)
#   - PYTHON_BIN overridable, default $WT/.venv/bin/python; PYTHONPATH="$PWD"
#     so the tree under test wins over the shared venv's editable .pth.
#   - PER-VARIABLE env scrub. `env -u POSTGRES_*` is a SILENT NO-OP (bash
#     does not glob env names) - every name is unset ONE BY ONE, together
#     with the PG* / DATABASE_URL* / ENSEMBLE_CONFIG / ENSEMBLE_DATA_DIR
#     family. The PG partition reads PG_TEST_{HOST,PORT,DB,USER,PASSWORD}
#     and NEVER POSTGRES_*; the postgres-marked tests are deselected by the
#     repo's own addopts, so this run never reaches a database.
#   - ENSEMBLE_SELF_ENV=dev, ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 and
#     ENSEMBLE_RAM_GUARD=0 are pinned EXPLICITLY (from a daemon-child shell
#     the RamGuard boot sweep kills every live tool exec).
#   - The pytest scratch root is pinned OUTSIDE the worktree
#     (ENSEMBLE_PYTEST_SCRATCH_ROOT=$(mktemp -d)) and the cache provider is
#     disabled (-p no:cacheprovider), so the run leaves NO gitignored
#     scratch inside the tree.
#   - HERMETIC: no daemon boot, no live DB, no network, no systemctl, no
#     live-shaped path.
#   - EXPLICIT target paths + --ignore=tests/packs (a bare full-suite run
#     INTERNALERRORs: tests/packs/g7_unique_index_smoke_test.py sys.exit(0)
#     at import aborts the collection).
#   - A MISSING target = loud FAIL, never a silent pass.
#   - VACUOUS-VERDICT GUARD: no pytest summary line = FAIL.
#   - TIMEOUT (exit 124) is checked BEFORE the vacuous guard.
#   - Output: RESULT: PASS|FAIL|TIMEOUT. Exit: 0/1/124.
# =============================================================================
set -uo pipefail

PACK_NAME="ari_wedge_hotfix_regression_unit_test"
echo "=== Test Pack: ${PACK_NAME} ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${PROJECT_DIR}" || { echo "RESULT: FAIL (cannot cd to ${PROJECT_DIR})"; exit 1; }
PROJECT_DIR="$(pwd)"

PYTHON_BIN="${PYTHON_BIN:-${PROJECT_DIR}/.venv/bin/python}"
if [ ! -x "${PYTHON_BIN}" ]; then
  echo "FATAL: python interpreter not found at ${PYTHON_BIN} (set PYTHON_BIN=<venv>/bin/python)" >&2
  echo "RESULT: FAIL (no python interpreter)"
  exit 1
fi

# ---------------------------------------------------------------------------
# The registered targets - the hotfix's acceptance suites (merge slots 1-5).
# ---------------------------------------------------------------------------
TARGETS=(
  "tests/job_queue/test_zombie_active_close_job_scope.py"
  "tests/unit/repositories/test_auto_continue_candidates.py"
  "tests/test_sources_mapper.py"
  "tests/unit/routers/test_instances_terminate_outcome.py"
  "tests/job_queue/test_revive_no_stale_claim.py"
)

echo "Tree under test: ${PROJECT_DIR}"
echo "Python:           ${PYTHON_BIN}"
echo "Registered targets:"
for t in "${TARGETS[@]}"; do echo "  - ${t}"; done
echo

for t in "${TARGETS[@]}"; do
  if [ ! -f "${t}" ]; then
    echo "RESULT: FAIL (the registered target ${t} is missing)"
    exit 1
  fi
done

# ---------------------------------------------------------------------------
# Scratch root OUTSIDE the worktree (the repo's root conftest.py honours
# ENSEMBLE_PYTEST_SCRATCH_ROOT for the pytest basetemp; -p no:cacheprovider
# keeps .pytest_cache out of the tree as well).
# ---------------------------------------------------------------------------
SCRATCH_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/ari-wedge-pack-scratch-XXXXXX")" || {
  echo "RESULT: FAIL (cannot mint a scratch root)"
  exit 1
}
cleanup() { rm -rf "${SCRATCH_ROOT}"; }
trap cleanup EXIT
trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM

# ---------------------------------------------------------------------------
# Import guard: the tree under test must win over the shared venv's editable
# .pth (which points at the integration worktree).
# ---------------------------------------------------------------------------
RESOLVED="$(cd "${PROJECT_DIR}" && PYTHONPATH="${PROJECT_DIR}" "${PYTHON_BIN}" -c \
  'import daemon, os; print(os.path.realpath(daemon.__file__))' 2>/dev/null | head -1)"
if [ -z "${RESOLVED}" ]; then
  echo "RESULT: FAIL (import guard - 'import daemon' failed under ${PYTHON_BIN})"
  exit 1
fi
case "${RESOLVED}" in
  "${PROJECT_DIR}"/*) ;;
  *)
    echo "RESULT: FAIL (import guard - daemon resolved to '${RESOLVED}', outside the tree under test ${PROJECT_DIR})"
    exit 1
    ;;
esac
echo "import guard OK (${RESOLVED})"
echo

# ---------------------------------------------------------------------------
# PER-VARIABLE env scrub. `env -u POSTGRES_*` is a SILENT NO-OP (bash does
# not glob env names) - every name goes one by one.
# ---------------------------------------------------------------------------
SCRUB=(
  -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST
  -u POSTGRES_PORT -u POSTGRES_URL -u POSTGRES_PASSWORD_FILE
  -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_DB_DSN
  -u PGHOST -u PGPORT -u PGUSER -u PGPASSWORD -u PGDATABASE -u PGDSN
  -u PG_TEST_HOST -u PG_TEST_PORT -u PG_TEST_DB -u PG_TEST_USER
  -u PG_TEST_PASSWORD -u PG_TEST_URL -u PG_TEST_ALLOWED_DBS -u PG_TEST_MAINT_DB
  -u ENSEMBLE_CONFIG -u ENSEMBLE_DATA_DIR -u DATA_DIR
  -u OPENAI_API_KEY -u PLANE_API_KEY -u PLANE_MCP_API_KEY
)

START=$(date +%s)
OUT="${SCRATCH_ROOT}/pytest-output.log"
echo "--- LEG 1: the five ari-wedge hotfix regression suites ---"
timeout 280 env \
  "${SCRUB[@]}" \
  ENSEMBLE_SELF_ENV=dev \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_RAM_GUARD=0 \
  PYTHONDONTWRITEBYTECODE=1 \
  ENSEMBLE_PYTEST_SCRATCH_ROOT="${SCRATCH_ROOT}" \
  PYTHONPATH="${PROJECT_DIR}" \
  "${PYTHON_BIN}" -m pytest \
    -q \
    -p no:cacheprovider \
    --ignore=tests/packs \
    --tb=short \
    --color=no \
    "${TARGETS[@]}" 2>&1 | tee "${OUT}"
PYTEST_EXIT="${PIPESTATUS[0]}"
END=$(date +%s)

# The summary line is ANCHORED to the start of a line and taken from the LAST
# such line: pytest prints it last, and a passing test's captured stdout is
# not echoed - so a stray "N passed" inside the log cannot be mistaken for it.
SUMMARY="$(grep -E '^[[:space:]]*[0-9]+ (passed|failed|error|errors|skipped|deselected|xfailed|xpassed)' "${OUT}" | tail -1)"
PASSED="$(printf '%s\n' "${SUMMARY}" | grep -oE '[0-9]+ passed' | grep -oE '^[0-9]+' || true)"
FAILED="$(printf '%s\n' "${SUMMARY}" | grep -oE '[0-9]+ failed' | grep -oE '^[0-9]+' || true)"
ERRORS="$(printf '%s\n' "${SUMMARY}" | grep -oE '[0-9]+ error' | grep -oE '^[0-9]+' || true)"

if [ "${PYTEST_EXIT}" -eq 124 ]; then
  echo
  echo "RESULT: TIMEOUT (internal 280s cap exceeded)"
  exit 124
fi

if [ -z "${SUMMARY}" ]; then
  echo
  echo "RESULT: FAIL (VACUOUS - pytest produced NO summary: the suite did not run)"
  exit 1
fi

echo
echo "SUMMARY: ${SUMMARY}"
echo "Pack inner runtime: $((END-START))s"

if [ -n "${FAILED}" ] && [ "${FAILED}" -gt 0 ]; then
  echo "RESULT: FAIL (pytest reported ${FAILED} failure(s))"
  exit 1
fi
if [ -n "${ERRORS}" ] && [ "${ERRORS}" -gt 0 ]; then
  echo "RESULT: FAIL (pytest reported ${ERRORS} error(s))"
  exit 1
fi
if [ -z "${PASSED}" ] || [ "${PASSED}" -eq 0 ]; then
  echo "RESULT: FAIL (VACUOUS - zero tests passed: '${SUMMARY}')"
  exit 1
fi
if [ "${PYTEST_EXIT}" -ne 0 ]; then
  echo "RESULT: FAIL (pytest exit=${PYTEST_EXIT})"
  exit 1
fi

echo "RESULT: PASS"
exit 0
