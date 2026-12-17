#!/usr/bin/env bash
# Test Pack: sonic_embedded_llm_stream_unit_test
#
# Closes the GATE-COVERAGE GAP the fresh tester found on the
# embedded-llm-streaming commission: two suites shipped by the migration
# belonged to NO registered pack ("a pack that is not registered is not
# gate-verifiable").
#
#   tests/unit/test_embedded_llm_stream.py              (53 nodes)
#   tests/unit/test_skill_embedded_stream_migration.py  ( 4 nodes)
#   tests/unit/test_llm_stream_watchdog.py              (56 nodes)
#
# WHY THESE THREE. `test_embedded_llm_stream.py` is the helper suite itself
# (the wire flag, the heartbeat-interleaved SSE aggregation, the deadline
# separation, the retry budget, the daemon worker thread, the in-suite
# mutation leg, the observability line, the cap-cancellation and the
# response-shape sink). `test_skill_embedded_stream_migration.py` is the
# parameter-contract pin for the three migrated skill chat paths PLUS the
# negative pin that no raw-SDK chat construction survives on
# `skill_search_service` / `skill_evolution_service`.
# `test_llm_stream_watchdog.py` is the vehicle the helper's total-cap
# CANCELLATION rides on (the cancel scope, the socket-shutdown vehicle, the
# W2 membership re-check and the daemon-wide sweep). It used to belong to
# NO registered pack — "a pack that is not registered is not
# gate-verifiable" — so it is registered here, next to the caller that
# depends on it. Together they are the per-site half of the proof whose
# WIRE half lives in `sonic_embedded_llm_stream_wire_unit_test.sh`.
#
# NETWORK-FREE / DB-FREE. No daemon boot, no DB, no live LLM call. The
# helper is mocked at the module seam or driven through an httpx
# MockTransport.
#
# INTERPRETER RESOLUTION (the house rule — fail LOUD, never a silent
# fallback to a bare `python3`):
#   1) <repo>/.venv/bin/python        — the worktree's OWN interpreter;
#   2) SONIC_ELS_PACK_PYTHON          — an EXPLICIT operator override
#      (a worktree without its own `.venv` symlinks or points at the
#      canonical one);
#   3) otherwise FAIL LOUD.
#
# FENCES (carried IN-SCRIPT, so a bare `bash test/packs/<this>.sh` is
# already fenced):
#   * the DB env is scrubbed PER VARIABLE — NEVER the `env -u POSTGRES_*`
#     GLOB form (bash does not glob env names, so the glob form is a
#     SILENT NO-OP and a "fenced" run can still see the ambient
#     POSTGRES_* of a live install);
#   * `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` is PINNED EXPLICITLY
#     (never `env -u` on it — stripping the ambient guard lets the boot
#     sweep classify LIVE processes as orphans and kill them);
#   * the pytest scratch root is a `mktemp -d` OUTSIDE the repo
#     (`--basetemp`), never a HOME-derived live install path;
#   * `PYTHONDONTWRITEBYTECODE=1`, and an IMPORT GUARD that proves
#     `import daemon` resolves under THIS checkout (realpath-exact) —
#     a pack that silently tests another tree is worse than no pack;
#   * DUAL-LAYER TIMEOUT: the caller's `timeout 300` plus the
#     script-internal 240 s cap;
#   * a COLLECTED-COUNT guard, and `-p no:randomly` for a stable order.
#     GREEN-AT-ZERO IS A FAILURE: a selection that collects nothing must
#     not report PASS.
#
# The node counts below are MEASURED at the registering tip
# (`sonic/els-fix`, v0.32.79). If a node appears or disappears, move the
# constant DELIBERATELY — a silent drift must go RED.
#
# Exit codes: 0=PASS, 1=FAIL, 124=TIMEOUT.
set -uo pipefail

PACK_NAME="sonic_embedded_llm_stream_unit_test"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "${REPO_ROOT}" || exit 1

echo "=== Test Pack: ${PACK_NAME} ==="
echo "Repo: ${REPO_ROOT}"

BUDGET_S="${SONIC_ELS_UNIT_BUDGET_S:-240}"
START_TS=$(date +%s)
check_budget() {
  local now elapsed
  now=$(date +%s)
  elapsed=$((now - START_TS))
  if [ "${elapsed}" -gt "${BUDGET_S}" ]; then
    echo "RESULT: TIMEOUT (internal timer: wall ${elapsed}s > ${BUDGET_S}s)"
    exit 124
  fi
}

# ── the interpreter (fail LOUD; no silent python3 fallback) ──────────────────
PY=""
if [ -x "${REPO_ROOT}/.venv/bin/python" ]; then
  PY="${REPO_ROOT}/.venv/bin/python"
elif [ -n "${SONIC_ELS_PACK_PYTHON:-}" ] && [ -x "${SONIC_ELS_PACK_PYTHON}" ]; then
  PY="${SONIC_ELS_PACK_PYTHON}"
fi
if [ -z "${PY}" ]; then
  echo "RESULT: FAIL (MISSING-INTERPRETER — neither ${REPO_ROOT}/.venv/bin/python nor SONIC_ELS_PACK_PYTHON is executable)"
  exit 1
fi
echo "Interpreter: ${PY}"

# ── the per-variable env scrub (never the glob form) ─────────────────────────
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="${REPO_ROOT}"
SCRUB=(
  -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_HOST -u POSTGRES_PORT
  -u POSTGRES_PASSWORD -u DATABASE_URL -u DATABASE_URL_POSTGRES
  -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD
  -u PGPASSFILE -u PGSSLMODE -u PGSERVICE -u PGSERVICEFILE
  -u PORT -u DAEMON_PORT
)

# ── the declared targets (a missing module must FAIL, not vanish) ────────────
TARGET=(tests/unit/test_embedded_llm_stream.py tests/unit/test_skill_embedded_stream_migration.py tests/unit/test_llm_stream_watchdog.py)
MISSING=0
for t in "${TARGET[@]}"; do
  if [ ! -f "${t}" ]; then
    echo "FAIL: missing test module '${t}'"
    MISSING=1
  fi
done
if [ "${MISSING}" -ne 0 ]; then
  echo "RESULT: FAIL (a declared test module is missing — the leg would be vacuous)"
  exit 1
fi

# MEASURED at this tip: 53 (helper) + 4 (migration pins) + 56 (watchdog
# vehicle + cancel scope) = 113.
EXPECTED_PASSED_N=113

SCRATCH="$(mktemp -d -t sonic-els-unit-XXXXXX)"
LOG="$(mktemp -t sonic-els-unit-log-XXXXXX)"
cleanup() { rm -rf "${SCRATCH}"; rm -f "${LOG}"; }
trap cleanup EXIT
trap 'cleanup; exit 130' INT TERM

check_budget "after the preflight"

# ── the import guard (phase 0) ──────────────────────────────────────────────
echo "--- phase 0: the import guard ---"
if ! "${PY}" - <<'PY_GUARD'
import os, sys
sys.path.insert(0, os.getcwd())
import daemon
here = os.path.realpath(os.getcwd())
got = os.path.realpath(daemon.__file__)
if not got.startswith(here + os.sep):
    print("daemon.__file__=%s does not resolve under %s" % (got, here))
    raise SystemExit(1)
print("daemon.__file__=%s" % got)
PY_GUARD
then
  echo "RESULT: FAIL (phase 0: import guard)"
  exit 1
fi
echo "IMPORT GUARD: PASS"
check_budget "after phase 0"

# ── phase 1: the two unregistered suites ────────────────────────────────────
echo "--- phase 1: the helper suite + the migration pins ---"
timeout "${BUDGET_S}" env "${SCRUB[@]}" "${PY}" -m pytest "${TARGET[@]}" \
  -q --tb=short -rfE -p no:randomly \
  --override-ini="addopts=" \
  --basetemp="${SCRATCH}" >"${LOG}" 2>&1
RC=$?
cat "${LOG}"

if [ "${RC}" -eq 124 ]; then
  echo "RESULT: TIMEOUT (${BUDGET_S}s cap exceeded)"
  exit 124
fi

SUMMARY="$(grep -Eo '[0-9]+ passed' "${LOG}" | tail -1 || true)"
case "${SUMMARY}" in
  [0-9]*) PASSED_N="${SUMMARY%% *}" ;;
  *)      PASSED_N="" ;;
esac
if [ -z "${PASSED_N}" ]; then
  echo "RESULT: FAIL (rc=${RC}, collected-count check: no \"N passed\" in the summary — GREEN-AT-ZERO IS A FAILURE)"
  exit 1
fi

# Per-file counts, so a suite that silently loses nodes cannot hide behind
# the other one's green.
for t in "${TARGET[@]}"; do
  N="$("${PY}" -m pytest "${t}" -q --collect-only --override-ini="addopts=" 2>/dev/null \
        | grep -Eo '^[0-9]+ tests? collected' | grep -Eo '^[0-9]+' || true)"
  echo "[collect] ${t}: ${N:-?} node(s)"
done

if [ "${PASSED_N}" -ne "${EXPECTED_PASSED_N}" ]; then
  echo "RESULT: FAIL (rc=${RC}, passed=${PASSED_N} != EXPECTED_PASSED_N=${EXPECTED_PASSED_N} — the node count moved without the pin moving)"
  exit 1
fi
if [ "${RC}" -ne 0 ]; then
  echo "RESULT: FAIL (rc=${RC}, ${PASSED_N} passed before the failure)"
  exit 1
fi

check_budget "after phase 1"
echo "RESULT: PASS (${PASSED_N} passed, rc=${RC})"
exit 0
