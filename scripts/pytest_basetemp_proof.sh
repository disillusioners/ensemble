#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# scripts/pytest_basetemp_proof.sh
#
# MEASURED PROOF that the pytest-root tap is CLOSED on a clean worktree.
#
# THE TAP
#   pytest honours PYTEST_DEBUG_TEMPROOT (_pytest/tmpdir.py:155-156): when
#   it is set, TempPathFactory.getbasetemp() roots the numbered basetemp
#   dirs at <PYTEST_DEBUG_TEMPROOT>/pytest-of-<user>/pytest-<N> instead of
#   /tmp/pytest-of-<user>/pytest-<N>.  Whoever exports the variable decides
#   where the fleet's pytest scratch lands; on a shared host that root is
#   /tmp/pytest-of-nea, and it accumulates numbered roots (13 roots / 14G
#   measured on this host while authoring this script).
#
# THE CLOSURE (merge slot 1: scripts/pytest_scratch.py + the conftest hook)
#   re-roots pytest's basetemp into a per-session scratch dir under
#   <worktree>/.pytest-scratch/session-<...>/, so a caller's export is
#   IGNORED: the numbered roots land in the worktree, never in the shared
#   /tmp/pytest-of-nea and never under a caller-chosen root.
#
# THE PROOF (this script, merge slot 4) MEASURES that closure:
#   PHASE 0  inventory the REAL /tmp/pytest-of-nea          (informational)
#   PHASE 1  the fix, measured TWICE under a HERMETIC SANDBOX: the sandbox
#            must gain ZERO numbered roots after EACH run, the suite must
#            have actually run (a COMPLETED run with collected > 0 -- a
#            killed/crashed run is a FAIL, never a pass), and the worktree
#            must hold exactly one session dir per run
#   PHASE 2  the CONTROL: the same measurement with the mechanism ENABLED
#            (a standalone pytest run that DOES honour PYTEST_DEBUG_TEMPROOT)
#            must gain >= 1 numbered root -- without it PHASE 1 proves
#            nothing, so this phase guards the MEASUREMENT, not the fix
#   PHASE 3  the sweep, proven against a SANDBOX root ONLY: the live session
#            is kept, the newest-3 dead sessions are kept, older dead
#            sessions are deleted, and a planted pytest-999 dir plus a canary
#            OUTSIDE the sweep root are untouched
#   PHASE 4  the REAL /tmp/pytest-of-nea is re-counted: it must NOT have
#            shrunk (the proof deletes nothing outside its own sandboxes)
#
# HARD FENCES (the proof is sandbox-hermetic)
#   * the ONLY sweep invocation targets $SW (a mktemp -d sandbox)
#   * /tmp/pytest-of-nea is NEVER written, swept or pruned by this script
#   * every pytest run that can honour PYTEST_DEBUG_TEMPROOT is pointed at a
#     mktemp -d sandbox, never at the real root
#
# A FAILING TEST does not fail the proof (it is recorded); a failing ROOT
# ASSERTION does.
#
# ONE DEVIATION FROM THE COMMISSION BRIEF, ON PURPOSE: the PHASE 1 pytest
# command carries --continue-on-collection-errors.  tests/e2e/
# test_context_injection_hybrid.py does an import-time HTTP GET against
# localhost:8079; with the daemon down, pytest INTERRUPTS the session at
# collection and no test runs at all, which would make the "collected > 0"
# assertion fail for a reason unrelated to the tap.  The flag changes
# nothing about the ROOT measurement (the numbered roots under the sandbox);
# it only keeps the run a real measurement.
#
# WORKER COUNT: the PHASE 1 suite runs are parameterised (--workers N,
# default 4).  -n auto is NOT the default: on this host (11 GB RAM) the RAM
# guard kills the tree with 16 workers (a worker segfault followed by a
# tree-wide SIGTERM), and a killed run must never be read as a proof.  A
# run that did not COMPLETE (no summary line, or pytest exit 2/3/4/5, or
# killed by a signal) FAILS PHASE 1 -- "0 roots" from a dead run is not a
# pass.
#
# THE VEHICLE (--vehicle, default: packs).  MEASURED FACTS ON THIS HOST
# (as measured 2026-12-04 by the commission + the 21:58Z->22:30Z proof run
# at the release tip 0fd0f3e28, full log /tmp/pbt-proof-run.log):
#   * the UNSCOPED suite collects 43,850 tests (g7 pack ignored);
#   * the house's EFFECTIVE default is 4,988, because
#     tests/packs/g7_unique_index_smoke_test.py calls sys.exit(0) at IMPORT
#     time and ABORTS collection mid-way (not merely a 1-error report);
#   * at -n auto the unscoped suite dies (roving worker "Fatal Python error:
#     Segmentation fault" + RAM-guard kill) and at -n 4 it dies too;
#     it CANNOT be the default proof vehicle;
#   * the HOUSE SHARD PACKS work perfectly: test/packs/ab/
#     unit_root_a_b_unit_test.sh ran 1,765 tests in 52s at -n auto,
#     COMPLETED, and minted exactly 1 sandbox root pre-fix.  The leader's
#     own 24->24 proof was a PACK run.
#   So the default vehicle is a BUDGET-SAFE set of 7 house shard packs,
#   run TWICE (round 1, round 2).  Each pack child inherits
#   PYTEST_DEBUG_TEMPROOT=$SANDBOX; the packs do NOT run
#   run_tests_scrubbed.sh, so the real /tmp/pytest-of-nea is never written
#   by them.
#
# PACK SET CALIBRATION (2026-12-04 proof run; every pack carries its own
# hard-coded `timeout 240`):
#   * unit_root_s EXCEEDED its own 240s ceiling in BOTH rounds (wall_s=240.3
#     and 240.5) -- a PRE-EXISTING pack-calibration property of that slice on
#     this contended host (its header estimates ~~2 min for 877 tests), NOT a
#     tap problem: the sandbox stayed 0-root during those 240s in both
#     rounds.  The harness correctly refused to count it (rc 124 = not
#     completed).
#   * unit_root_m_o ran 224.4s / 182.3s against the same 240s ceiling -- only
#     ~16s of headroom in round 1, so it can tip over on a re-run.
#   * REPLACEMENT: unit_root_s and unit_root_m_o are DROPPED; unit_routers
#     (tests/unit/routers, 474 tests, est ~~2 min) and top_tools (tests/tools,
#     274 tests, est ~~1.5 min) are ADDED -- new scope coverage with >= ~80s
#     of measured headroom against their own 240s ceiling.
#   * NEW SET (in order): unit_root_a_b, unit_root_c_e, unit_root_f_l,
#     unit_root_p_r, unit_root_t_z, unit_routers, top_tools.
#     Proof result at the release tip: the budget-safe set ran 14/14 completed
#     with roots_under_sandbox=0 on every run -- the tap is CLOSED.
#
# COMPLETION RULE (the vehicle differs, the rule does not): a pack that
# produced a pytest SUMMARY line counts as COMPLETED even when it prints
# "RESULT: FAIL" -- pre-existing failures on this host (live-daemon/DB
# dependent tests) are NOT the proof's concern, the proof asserts ROOTS, not
# greenness.  A summary line ALONE is not enough, though: the pack must have
# actually EXECUTED tests (passed+failed+skipped+xfailed+xpassed > 0); a
# pack that dies at collection (only "N errors") executed zero tests and is
# NOT completed.  A pack that TIMES OUT (rc 124) or yields NO summary line
# counts as NOT completed -> the round is incomplete -> PHASE 1 FAILS.  The
# pack's own rc/RESULT line is NOT the completion criterion.
#
# SESSION LEDGER: the sweep keeps only the newest-3 dead + the live session
# dirs, so the ON-DISK session-dir count hovers at ~4.  The harness keeps
# an in-memory ledger of the DISTINCT session dir names it observes
# (newest-by-mtime after each pack) and reports SESSIONS_OBSERVED (expect
# 14 for 7 packs x 2 rounds) -- the "many sessions ran, ZERO roots grew"
# shape.
#
# USAGE: scripts/pytest_basetemp_proof.sh [worktree-dir] [--vehicle packs|pytest]
#        [--workers N] [--scope PATH] [--dry-run]
#   exit 0 = PROOF PASS, 1 = PROOF FAIL, 2 = fence failure
# ---------------------------------------------------------------------------
# NOTE: no `set -e` on purpose -- a failing pytest run must be RECORDED, not
# abort the harness; every other error path is handled explicitly.
set -uo pipefail

SCRIPT_NAME="$(basename -- "${BASH_SOURCE[0]:-pytest_basetemp_proof.sh}")"

DRY_RUN=0
WT_ARG=""
FAILURES=0
LIVE_PID=""
LIVE_DIR=""
LIVE_HOLDER=""

REAL_ROOT="/tmp/pytest-of-nea"
SANDBOX=""
CONTROL_DIR=""
SWEEP_ROOT=""
CANARY_DIR=""
WORKTREE=""
PY=""
TOOL=""

# ---------------------------------------------------------------------------
# output helpers
# ---------------------------------------------------------------------------
say()  { printf '%s\n' "$*"; }
note() { printf 'INFO: %s\n' "$*"; }
fail() { printf '%s: FAIL %s\n' "$1" "$2"; FAILURES=$((FAILURES + 1)); }
ok()   { printf '%s: PASS %s\n' "$1" "$2"; }
die()  { printf 'FENCE: FAIL %s\n' "$*" >&2; exit 2; }

usage() {
  cat <<EOF
usage: $SCRIPT_NAME [worktree-dir] [--vehicle packs|pytest] [--workers N] [--scope PATH] [--dry-run]

  worktree-dir   clean git worktree to prove (default: cwd)
  --vehicle       packs (default): the 7 house AB unit shard packs, TWICE.
                  pytest: the whole-suite pytest command, TWICE (as built).
  --workers N    xdist workers for the PYTEST vehicle (default: 4).  -n auto
                 is NOT the default on purpose: this host has 11 GB RAM and
                 the RAM guard kills the tree with 16 workers.
  --scope PATH   optional path argument for the pytest vehicle (scoped run).
  --dry-run      print the plan + fence verdicts; run NOTHING (no mktemp,
                 no pytest, no sweep, no writes of any kind)

env:
  PBT_PROOF_PHASES  comma list of phases to run (default: 1,2,3,4).  A phase
                 that does not run makes the verdict INCOMPLETE -> never PASS.

exit codes: 0 = PROOF PASS, 1 = PROOF FAIL, 2 = fence failure
EOF
}

cleanup() {
  if [ -n "${LIVE_HOLDER:-}" ] && kill -0 "$LIVE_HOLDER" 2>/dev/null; then
    kill "$LIVE_HOLDER" 2>/dev/null || true
  fi
  if [ -n "${LIVE_PID:-}" ] && kill -0 "$LIVE_PID" 2>/dev/null; then
    kill "$LIVE_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

# ---------------------------------------------------------------------------
# argument parsing
# ---------------------------------------------------------------------------
WORKERS=4            # default: this host has 11 GB RAM and the RAM guard
                     # kills the tree when the suite runs with -n auto (16
                     # workers); 4 is the measured-safe default.
VEHICLE="packs"      # packs (default) | pytest
SCOPE=""             # optional path argument for the pytest vehicle
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --vehicle)
      [ $# -ge 2 ] || die "--vehicle needs a value (packs|pytest)"
      VEHICLE="$2"; shift 2 ;;
    --vehicle=*)
      VEHICLE="${1#--vehicle=}"; shift ;;
    --scope)
      [ $# -ge 2 ] || die "--scope needs a path"
      SCOPE="$2"; shift 2 ;;
    --scope=*)
      SCOPE="${1#--scope=}"; shift ;;
    --workers)
      [ $# -ge 2 ] || die "--workers needs a value"
      WORKERS="$2"; shift 2 ;;
    --workers=*)
      WORKERS="${1#--workers=}"; shift ;;
    -h|--help) usage; exit 0 ;;
    --) shift; break ;;
    -*) printf 'unknown option: %s\n' "$1" >&2; usage >&2; exit 2 ;;
    *)  WT_ARG="$1"; shift ;;
  esac
done

case "$VEHICLE" in
  packs|pytest) : ;;
  *) die "--vehicle must be 'packs' or 'pytest' (got: '$VEHICLE')" ;;
esac
case "$WORKERS" in
  ''|*[!0-9]*) die "--workers must be a positive integer (got: '$WORKERS')" ;;
esac
[ "$WORKERS" -ge 1 ] || die "--workers must be >= 1 (got: '$WORKERS')"

[ -n "$WT_ARG" ] || WT_ARG="$PWD"
if [ ! -d "$WT_ARG" ]; then
  die "worktree dir does not exist: $WT_ARG"
fi
WORKTREE="$(cd -- "$WT_ARG" && pwd)"
cd "$WORKTREE" || die "cannot enter worktree: $WORKTREE"

# ---------------------------------------------------------------------------
# FENCES (exit 2 unless every one of them holds)
# ---------------------------------------------------------------------------
FENCE_GIT=0
FENCE_CLEAN=0
FENCE_TOOL=0
FENCE_PY=0

if git rev-parse --is-inside-work-tree >/dev/null 2>&1 &&
   [ "$(git rev-parse --is-inside-work-tree 2>/dev/null)" = "true" ]; then
  FENCE_GIT=1
else
  FENCE_GIT=0
fi

TRACKED_MODS="$(git status --porcelain --untracked-files=no 2>/dev/null)"
if [ -z "$TRACKED_MODS" ]; then
  FENCE_CLEAN=1
fi

if [ -f "$WORKTREE/scripts/pytest_scratch.py" ]; then
  FENCE_TOOL=1
fi

# FENCE python (availability, in the briefed order): PYTHON_BIN, else
# python3, else .venv/bin/python.
if [ -n "${PYTHON_BIN:-}" ] && [ -x "${PYTHON_BIN:-}" ]; then
  PY="$PYTHON_BIN"
elif command -v python3 >/dev/null 2>&1; then
  PY="$(command -v python3)"
elif [ -x "$WORKTREE/.venv/bin/python" ]; then
  PY="$WORKTREE/.venv/bin/python"
else
  PY=""
fi
[ -n "$PY" ] && FENCE_PY=1

# EXEC python: the phases need a python that can import pytest.  The
# availability fence above may land on a system python3 that has no pytest
# (on this host /usr/bin/python3 has none), so the interpreter that RUNS
# pytest is the first candidate that can actually import it.
PY_EXEC=""
for cand in "${PYTHON_BIN:-}" "$WORKTREE/.venv/bin/python" "$(command -v python3 2>/dev/null)"; do
  [ -n "$cand" ] || continue
  [ -x "$cand" ] || continue
  if "$cand" -c "import pytest" >/dev/null 2>&1; then
    PY_EXEC="$cand"
    break
  fi
done

HEAD_SHA="$(git rev-parse HEAD 2>/dev/null || echo unknown)"
TOOL="$WORKTREE/scripts/pytest_scratch.py"

# ---------------------------------------------------------------------------
# header
# ---------------------------------------------------------------------------
say "PROOF-HARNESS: $SCRIPT_NAME"
say "worktree: $WORKTREE"
say "head: $HEAD_SHA"
say "python (fence): ${PY:-<none>}"
say "python (exec): ${PY_EXEC:-<none>}"
say "sweep-tool: $TOOL"

# fence reporting (dry-run reports verdicts but never fails on them)
if [ "$FENCE_GIT" = 1 ]; then
  say "FENCE: PASS git-worktree"
else
  say "FENCE: FAIL not-a-git-worktree"
fi
if [ "$FENCE_CLEAN" = 1 ]; then
  say "FENCE: PASS tracked-tree-clean (untracked/ignored allowed)"
else
  say "FENCE: FAIL tracked-modifications-present:"
  printf '%s\n' "$TRACKED_MODS" | sed 's/^/    /'
fi
if [ "$FENCE_TOOL" = 1 ]; then
  say "FENCE: PASS dependency scripts/pytest_scratch.py present"
else
  say "FENCE: FAIL missing dependency scripts/pytest_scratch.py (merge slot 1: class-fix owns it)"
fi
if [ "$FENCE_PY" = 1 ]; then
  say "FENCE: PASS python available"
else
  say "FENCE: FAIL no python available (PYTHON_BIN / python3 / .venv/bin/python)"
fi
say "workers: $WORKERS"

# The EXACT PHASE 1 pytest command (the pytest vehicle), printed everywhere
# it is used.  -n auto is NOT used: on this host (11 GB RAM) the RAM guard
# kills the tree with 16 workers, so the worker count is a parameter
# (default 4).
PYTEST_CMD=(uv run --frozen --no-sync --no-config python3 -m pytest
            -n "$WORKERS" -q --continue-on-collection-errors
            --ignore=tests/packs/g7_unique_index_smoke_test.py)
[ -n "$SCOPE" ] && PYTEST_CMD+=("$SCOPE")
print_cmd() {
  local prefix="$1"; shift
  printf '%s' "$prefix"
  printf ' %q' "$@"
  printf '\n'
}

# The BUDGET-SAFE house pack set (amendment 3).  unit_root_s and
# unit_root_m_o were dropped: both sit at/near their own hard-coded
# `timeout 240` ceiling on this contended host (unit_root_s hit it in BOTH
# rounds of the 2026-12-04 proof run; m_o ran 224.4s/182.3s, ~16s of
# headroom), while the sandbox stayed 0-root the whole time.  unit_routers
# (tests/unit/routers) and top_tools (tests/tools) replace them -- new scope
# coverage with >= ~80s of measured headroom against their own 240s ceiling.
PHASE1_PACK_NAMES="unit_root_a_b unit_root_c_e unit_root_f_l unit_root_p_r unit_root_t_z unit_routers top_tools"

if [ "$DRY_RUN" = 1 ]; then
  say ""
  say "DRY-RUN: plan only -- nothing below is executed."
  say ""
  say "PLAN:"
  say "  PHASE 0  count numbered roots + du -sh under $REAL_ROOT (read-only, informational)"
  if [ "$VEHICLE" = "packs" ]; then
    say "  PHASE 1  VEHICLE=packs -- the 7 house AB unit shard packs, TWICE (round 1, round 2)."
    say "           SANDBOX=\$(mktemp -d); each pack child inherits PYTEST_DEBUG_TEMPROOT=\$SANDBOX;"
    say "           after EACH pack assert 0 numbered roots under \$SANDBOX, record its pytest"
    say "           summary line (node counts) + duration, and require a COMPLETED pack"
    say "           (a summary line; rc 124 / no summary line = NOT completed = FAIL)."
    say "           keep an in-memory ledger of DISTINCT session dir names -> SESSIONS_OBSERVED"
    say "           (expect 14 for 7 packs x 2 rounds; the on-disk count hovers at ~4;"
    say "            informational -- the proof asserts ROOTS, not session counts)."
    say "           packs:"
    for _p in $PHASE1_PACK_NAMES; do
      say "             - test/packs/ab/${_p}_unit_test.sh"
    done
  else
    say "  PHASE 1  VEHICLE=pytest -- the whole-suite command, TWICE, with"
    say "             PYTEST_DEBUG_TEMPROOT=\$SANDBOX, timing each run; after EACH run"
    say "             assert 0 numbered roots under \$SANDBOX (find -maxdepth 2 -name 'pytest-[0-9]*')"
    say "             and that the suite really ran (a COMPLETED run with collected > 0;"
    say "             a killed/crashed run is a FAIL, never a pass);"
    say "             after both runs assert exactly 2 <worktree>/.pytest-scratch/session-* dirs"
    print_cmd "           cmd: PYTEST_DEBUG_TEMPROOT=\$SANDBOX" "${PYTEST_CMD[@]}"
  fi
  say "  PHASE 2  CONTROL: CS=\$(mktemp -d); PYTEST_DEBUG_TEMPROOT=\$CS/troot \$PY_EXEC -m pytest -q \\"
  say "             -p no:cacheprovider --noconftest --rootdir=\$CS \$CS/test_control.py"
  say "           assert >= 1 numbered root under \$CS/troot (the tap IS detectable)"
  say "  PHASE 3  SWEEP: SW=\$(mktemp -d); 6 fake session-* dirs (staggered mtimes;"
  say "             5 provably-dead pids, 1 live pid); plant \$SW/pytest-999 and an"
  say "             OUTSIDE canary; run:"
  say "           cmd: \$PY_EXEC scripts/pytest_scratch.py sweep --root \"\$SW\" --keep 3"
  say "           assert live kept, newest-3 dead kept, older dead deleted,"
  say "                  pytest-999 untouched, canary untouched"
  say "  PHASE 4  re-count $REAL_ROOT; assert the count did NOT decrease (informational delta)"
  say ""
  say "DRY-RUN: nothing executed."
  exit 0
fi

# ---- hard fences (a dry run above only reports them) ----------------------
[ "$FENCE_GIT" = 1 ]   || die "not a git worktree: $WORKTREE"
[ "$FENCE_CLEAN" = 1 ] || die "tracked modifications present in $WORKTREE (untracked/ignored are allowed)"
[ "$FENCE_TOOL" = 1 ]  || die "missing dependency scripts/pytest_scratch.py (merge slot 1: class-fix owns it)"
[ "$FENCE_PY" = 1 ]    || die "no python available (set PYTHON_BIN, or install python3, or provide .venv/bin/python)"

if [ -z "$PY_EXEC" ]; then
  die "no pytest-capable python found (tried PYTHON_BIN, $WORKTREE/.venv/bin/python, python3)"
fi
if ! "$PY_EXEC" -m pytest --version >/dev/null 2>&1; then
  die "python at $PY_EXEC cannot import pytest (PHASE 1/2/3 need it)"
fi
if ! command -v uv >/dev/null 2>&1; then
  die "uv not on PATH (PHASE 1 runs the suite via 'uv run --frozen --no-sync --no-config')"
fi

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

# count_roots <dir> <maxdepth> -- number of pytest numbered roots under <dir>
count_roots() {
  local dir="$1" depth="$2" n
  n="$(find "$dir" -maxdepth "$depth" -name 'pytest-[0-9]*' 2>/dev/null | wc -l | tr -d ' ')"
  printf '%s' "${n:-0}"
}

# The scratch root the root conftest.py mints its session dirs into:
# $ENSEMBLE_PYTEST_SCRATCH_ROOT when set, else <worktree>/.pytest-scratch
# (conftest.py: _scratch_root()).
# The house packs SCRUB every ENSEMBLE_* variable before running pytest
# (test/packs/ab/*: the live-DB fence), so under the packs vehicle the
# effective scratch root is ALWAYS <worktree>/.pytest-scratch.
if [ "$VEHICLE" = "packs" ]; then
  SCRATCH_ROOT="$WORKTREE/.pytest-scratch"
else
  SCRATCH_ROOT="${ENSEMBLE_PYTEST_SCRATCH_ROOT:-$WORKTREE/.pytest-scratch}"
fi

# count_session_dirs <scratch-root> -- number of session-* dirs
count_session_dirs() {
  local root="$1" n
  n="$(find "$root" -maxdepth 1 -name 'session-*' -type d 2>/dev/null | wc -l | tr -d ' ')"
  printf '%s' "${n:-0}"
}

# real_root_count -- numbered roots directly under /tmp/pytest-of-nea
real_root_count() {
  local n
  n="$(find "$REAL_ROOT" -maxdepth 1 -name 'pytest-[0-9]*' -type d 2>/dev/null | wc -l | tr -d ' ')"
  printf '%s' "${n:-0}"
}

# real_root_snapshot <file> -- name + mtime of every numbered root (for the
# PHASE 4 attribution: WHICH root vanished, and how old it was)
real_root_snapshot() {
  local out="$1"
  find "$REAL_ROOT" -maxdepth 1 -name 'pytest-[0-9]*' -type d \
    -printf '%f %TY-%Tm-%TdT%TH:%TM:%TS\n' 2>/dev/null | sort >"$out" 2>/dev/null || true
  [ -s "$out" ] || : >"$out"
}

# parse_summary <log> -- fill the SUM_* / N_* globals from the pytest summary
# line.  Under -q pytest suppresses the "collected N items" line
# (_pytest/terminal.py:809-811 returns early when verbose < 0), so the node
# count is derived from the outcome counts of the final summary line.
SUM_COLLECTED=0; SUM_PASSED=0; SUM_FAILED=0; SUM_ERRORS=0; SUM_SKIPPED=0
SUM_XFAILED=0; SUM_XPASSED=0; SUM_DESELECTED=0; SUM_DURATION="unknown"
SUMMARY_FOUND=0
parse_summary() {
  local log="$1" line n
  SUM_COLLECTED=0; SUM_PASSED=0; SUM_FAILED=0; SUM_ERRORS=0; SUM_SKIPPED=0
  SUM_XFAILED=0; SUM_XPASSED=0; SUM_DESELECTED=0; SUM_DURATION="unknown"
  SUMMARY_FOUND=0
  [ -r "$log" ] || return 0
  line="$(grep -E '[0-9]+ (passed|failed|error|errors|skipped|xfailed|xpassed|deselected)' "$log" 2>/dev/null | tail -1)"
  [ -n "$line" ] || return 0
  SUMMARY_FOUND=1
  n="$(printf '%s' "$line" | grep -oE '[0-9]+ passed' | grep -oE '[0-9]+' | head -1)"
  SUM_PASSED="${n:-0}"
  n="$(printf '%s' "$line" | grep -oE '[0-9]+ failed' | grep -oE '[0-9]+' | head -1)"
  SUM_FAILED="${n:-0}"
  n="$(printf '%s' "$line" | grep -oE '[0-9]+ errors?' | grep -oE '[0-9]+' | head -1)"
  SUM_ERRORS="${n:-0}"
  n="$(printf '%s' "$line" | grep -oE '[0-9]+ skipped' | grep -oE '[0-9]+' | head -1)"
  SUM_SKIPPED="${n:-0}"
  n="$(printf '%s' "$line" | grep -oE '[0-9]+ xfailed' | grep -oE '[0-9]+' | head -1)"
  SUM_XFAILED="${n:-0}"
  n="$(printf '%s' "$line" | grep -oE '[0-9]+ xpassed' | grep -oE '[0-9]+' | head -1)"
  SUM_XPASSED="${n:-0}"
  n="$(printf '%s' "$line" | grep -oE '[0-9]+ deselected' | grep -oE '[0-9]+' | head -1)"
  SUM_DESELECTED="${n:-0}"
  SUM_DURATION="$(printf '%s' "$line" | grep -oE 'in [0-9]+(\.[0-9]+)?s' | head -1 | sed 's/^in //')"
  [ -n "$SUM_DURATION" ] || SUM_DURATION="unknown"
  SUM_COLLECTED=$((SUM_PASSED + SUM_FAILED + SUM_ERRORS + SUM_SKIPPED + SUM_XFAILED + SUM_XPASSED))
}

# ---------------------------------------------------------------------------
# PHASE 0 -- inventory the REAL root (informational only)
# ---------------------------------------------------------------------------
PHASE0_BEFORE=0
PHASE0_SIZE="n/a"
PHASE0_SNAP="$(mktemp "${TMPDIR:-/tmp}/pbt-proof-realroot-before.XXXXXX")"
if [ -d "$REAL_ROOT" ]; then
  PHASE0_BEFORE="$(real_root_count)"
  PHASE0_SIZE="$(du -sh "$REAL_ROOT" 2>/dev/null | cut -f1)"
  [ -n "$PHASE0_SIZE" ] || PHASE0_SIZE="n/a"
else
  PHASE0_SIZE="absent"
fi
real_root_snapshot "$PHASE0_SNAP"
say "PHASE0: INFO real-root=$REAL_ROOT numbered_roots=$PHASE0_BEFORE du=$PHASE0_SIZE"

# ---------------------------------------------------------------------------
# phase selector (iteration aid; it can never turn a partial run into a PASS)
# ---------------------------------------------------------------------------
PBT_PROOF_PHASES="${PBT_PROOF_PHASES:-1,2,3,4}"
phase_enabled() {
  case ",${PBT_PROOF_PHASES}," in
    *",$1,"*) return 0 ;;
    *) return 1 ;;
  esac
}
SKIPPED_PHASES=""
note "phases enabled: $PBT_PROOF_PHASES (a phase that does not run makes the verdict INCOMPLETE -- never PASS)"

# ---------------------------------------------------------------------------
# PHASE 1 -- the fix, measured twice, under a hermetic sandbox
# ---------------------------------------------------------------------------
if ! phase_enabled 1; then
  SKIPPED_PHASES="$SKIPPED_PHASES 1"
  say "PHASE1: SKIPPED (not enabled)"
else
SANDBOX="$(mktemp -d "${TMPDIR:-/tmp}/pbt-proof-sandbox.XXXXXX")" || die "mktemp -d failed"
note "PHASE1 sandbox: $SANDBOX (pre-created: pytest does not create PYTEST_DEBUG_TEMPROOT's parent)"

PHASE1_OK=1
SESSIONS_BEFORE="$(count_session_dirs "$SCRATCH_ROOT")"
note "PHASE1 scratch root: $SCRATCH_ROOT (session dirs before the proof: $SESSIONS_BEFORE)"
note "PHASE1 vehicle: $VEHICLE"

# in-memory ledger of the DISTINCT session dir names observed (the sweep
# keeps only the newest-3 dead + the live ones, so the ON-DISK count hovers
# at ~4 and cannot be used as the session counter)
declare -A SESSION_LEDGER 2>/dev/null || true
declare -A SESSION_BASELINE 2>/dev/null || true
ledger_sessions() {
  local root="$1" line name
  while IFS= read -r line; do
    [ -n "$line" ] || continue
    name="${line#* }"
    [ -n "$name" ] || continue
    SESSION_LEDGER["$name"]=1
  done < <(find "$root" -maxdepth 1 -name 'session-*' -type d -printf '%T@ %f\n' 2>/dev/null | sort -rn)
}
# the dirs that already existed when the proof started are NOT counted as
# proof sessions (another lane may have used this worktree before us)
seed_baseline() {
  local name
  for name in "${!SESSION_LEDGER[@]}"; do SESSION_BASELINE["$name"]=1; done
}
sessions_observed() {
  local n=0 name
  for name in "${!SESSION_LEDGER[@]}"; do
    case "${SESSION_BASELINE[$name]:-}" in
      1) continue ;;
    esac
    n=$((n + 1))
  done
  printf '%s' "$n"
}
ledger_sessions "$SCRATCH_ROOT"
seed_baseline

if [ "$VEHICLE" = "packs" ]; then
  # -------------------------------------------------------------------------
  # VEHICLE: packs -- the 7 house AB unit shard packs, TWICE (round 1, round 2)
  # -------------------------------------------------------------------------
  PACK_DIR_REL="test/packs/ab"
  # the pack set + its calibration rationale are declared above (see
  # PHASE1_PACK_NAMES); see also the header's PACK SET CALIBRATION table.
  PACKS="$PHASE1_PACK_NAMES"
  PACK_TIMEOUT="${PBT_PROOF_PACK_TIMEOUT:-600}"
  COMPLETED_PACKS=0
  TOTAL_PACKS=0
  ROUND=0
  for ROUND in 1 2; do
    for pack in $PACKS; do
      TOTAL_PACKS=$((TOTAL_PACKS + 1))
      script="$WORKTREE/$PACK_DIR_REL/${pack}_unit_test.sh"
      if [ ! -x "$script" ]; then
        fail "PHASE1" "house pack script missing or not executable: $script"
        PHASE1_OK=0
        continue
      fi
      LOG="$SANDBOX/pack-${pack}-round${ROUND}.log"
      START="$(date +%s.%N 2>/dev/null || date +%s)"
      print_cmd "PHASE1-PACK-r${ROUND}-${pack}-CMD: PYTEST_DEBUG_TEMPROOT=$SANDBOX" "$script"
      ( cd "$WORKTREE" && PYTEST_DEBUG_TEMPROOT="$SANDBOX" \
          timeout "$PACK_TIMEOUT" "$script" ) >"$LOG" 2>&1
      PACK_RC=$?
      END="$(date +%s.%N 2>/dev/null || date +%s)"
      ELAPSED="$(awk -v a="$START" -v b="$END" 'BEGIN { printf "%.1f", (b - a) }' 2>/dev/null)"
      [ -n "$ELAPSED" ] || ELAPSED="unknown"

      ROOTS="$(count_roots "$SANDBOX" 2)"
      parse_summary "$LOG"
      ledger_sessions "$SCRATCH_ROOT"

      # --- COMPLETION RULE --------------------------------------------------
      # A pack that produced a pytest SUMMARY line counts as COMPLETED even
      # when it prints "RESULT: FAIL" (pre-existing live-daemon/DB failures
      # are not the proof's concern -- the proof asserts ROOTS, not
      # greenness).  A summary line ALONE is not enough: the pack must have
      # actually EXECUTED tests (passed+failed+skipped+xfailed+xpassed > 0);
      # a pack that dies at collection (only "N errors") executed zero tests
      # and is NOT completed.  A pack that TIMED OUT (rc 124) or produced NO
      # summary line counts as NOT completed -> the round is incomplete ->
      # PHASE 1 FAILS.  The pack's own rc/RESULT line is NOT the criterion.
      COMPLETED=1
      INCOMPLETE_REASON=""
      if [ "$PACK_RC" = "124" ]; then
        COMPLETED=0
        INCOMPLETE_REASON="pack timed out (rc 124)"
      fi
      if [ "$SUMMARY_FOUND" != "1" ]; then
        COMPLETED=0
        INCOMPLETE_REASON="${INCOMPLETE_REASON:+$INCOMPLETE_REASON; }no pytest summary line in the pack output"
      fi
      EXECUTED=$((SUM_PASSED + SUM_FAILED + SUM_SKIPPED + SUM_XFAILED + SUM_XPASSED))
      if [ "${EXECUTED:-0}" -le 0 ]; then
        COMPLETED=0
        INCOMPLETE_REASON="${INCOMPLETE_REASON:+$INCOMPLETE_REASON; }the pack executed no tests (collection died or nothing ran)"
      fi
      if [ "$COMPLETED" = "1" ]; then
        COMPLETED_PACKS=$((COMPLETED_PACKS + 1))
      fi
      SESSIONS_ON_DISK="$(count_session_dirs "$SCRATCH_ROOT")"
      say "PHASE1-PACK-r${ROUND}-${pack}: roots_under_sandbox=$ROOTS collected=$SUM_COLLECTED passed=$SUM_PASSED failed=$SUM_FAILED errors=$SUM_ERRORS skipped=$SUM_SKIPPED xfailed=$SUM_XFAILED deselected=$SUM_DESELECTED pytest_duration=$SUM_DURATION wall_s=$ELAPSED pack_rc=$PACK_RC completed=$COMPLETED sessions_on_disk=$SESSIONS_ON_DISK sessions_observed=$(sessions_observed) log=$LOG"

      if [ "$ROOTS" != "0" ]; then
        fail "PHASE1-PACK-r${ROUND}-${pack}" "the sandbox gained $ROOTS numbered root(s) -- the tap is OPEN (the caller's PYTEST_DEBUG_TEMPROOT was honoured)"
        PHASE1_OK=0
      fi
      if [ "$COMPLETED" != "1" ]; then
        fail "PHASE1-PACK-r${ROUND}-${pack}" "pack did not complete ($INCOMPLETE_REASON); a partial run is never a pass"
        PHASE1_OK=0
        say "    tail of $LOG:"
        tail -n 30 "$LOG" 2>/dev/null | sed 's/^/    | /'
      fi
      if [ "${SUM_COLLECTED:-0}" -le 0 ] 2>/dev/null; then
        fail "PHASE1-PACK-r${ROUND}-${pack}" "the pack ran no tests (collected=0 from the pytest summary; see $LOG)"
        PHASE1_OK=0
      fi
    done
  done

  SESSIONS_OBSERVED="$(sessions_observed)"
  SESSIONS_TOTAL="$(count_session_dirs "$SCRATCH_ROOT")"
  say "PHASE1-SESSIONS: distinct_session_dirs_observed=$SESSIONS_OBSERVED expected=$TOTAL_PACKS on_disk=$SESSIONS_TOTAL (the sweep keeps only the newest-3 dead + the live ones, so the on-disk count hovers at ~4)"
  if [ "${SESSIONS_OBSERVED:-0}" -lt "${TOTAL_PACKS:-0}" ] 2>/dev/null; then
    note "PHASE1-SESSIONS: only $SESSIONS_OBSERVED distinct session dirs were observed for $TOTAL_PACKS expected pack sessions -- informational; the proof asserts ROOTS, and a session-less pack would already show as a non-zero sandbox root"
  fi
  if [ "$PHASE1_OK" = 1 ]; then
    ok "PHASE1" "$TOTAL_PACKS house pack runs gained ZERO numbered roots under the sandbox; $COMPLETED_PACKS completed; $SESSIONS_OBSERVED distinct session dirs observed"
  fi
else
  # -------------------------------------------------------------------------
  # VEHICLE: pytest -- the whole-suite pytest command, TWICE (as built)
  # -------------------------------------------------------------------------
  RUN_INDEX=0
  for RUN_INDEX in 1 2; do
    LOG="$SANDBOX/pytest-run${RUN_INDEX}.log"
    START="$(date +%s.%N 2>/dev/null || date +%s)"
    # --continue-on-collection-errors is ADDED to the briefed command on
    # purpose: tests/e2e/test_context_injection_hybrid.py performs an
    # import-time HTTP GET to localhost:8079, so with the daemon DOWN the
    # whole session is INTERRUPTED at collection ("1 error during
    # collection") and NOT A SINGLE TEST RUNS.  Without the flag the
    # "collected > 0" assertion would fail for a reason that has nothing to
    # do with the tap (a false negative that hides the measurement).  The
    # flag does not touch the ROOT measurement -- PHASE 1 asserts on the
    # numbered roots under the sandbox -- it only keeps the rest of the
    # suite alive so the run is a real measurement.
    print_cmd "PHASE1-RUN${RUN_INDEX}-CMD: PYTEST_DEBUG_TEMPROOT=$SANDBOX" "${PYTEST_CMD[@]}"
    ( cd "$WORKTREE" && PYTEST_DEBUG_TEMPROOT="$SANDBOX" \
        "${PYTEST_CMD[@]}" ) >"$LOG" 2>&1
    PYTEST_RC=$?
    END="$(date +%s.%N 2>/dev/null || date +%s)"
    ELAPSED="$(awk -v a="$START" -v b="$END" 'BEGIN { printf "%.1f", (b - a) }' 2>/dev/null)"
    [ -n "$ELAPSED" ] || ELAPSED="unknown"

    ROOTS="$(count_roots "$SANDBOX" 2)"
    SESSIONS="$(count_session_dirs "$SCRATCH_ROOT")"
    parse_summary "$LOG"
    ledger_sessions "$SCRATCH_ROOT"

    # --- did the suite actually COMPLETE? ------------------------------------
    # A killed/crashed run (RAM-guard SIGTERM/SIGKILL, a worker segfault, an
    # INTERNALERROR) leaves NO summary line.  Such a run MUST NOT be read as
    # "0 roots = pass": the measurement never happened.  pytest's exit codes
    # (pytest.main): 0 ok, 1 tests failed, 2 INTERRUPTED, 3 INTERNALERROR,
    # 4 USAGEERROR, 5 no tests collected, >=128 killed by a signal.
    COMPLETED=1
    INCOMPLETE_REASON=""
    if [ "$SUMMARY_FOUND" != "1" ]; then
      COMPLETED=0
      INCOMPLETE_REASON="no pytest summary line in the output"
    fi
    case "$PYTEST_RC" in
      0|1) : ;;
      2) COMPLETED=0; INCOMPLETE_REASON="${INCOMPLETE_REASON:+$INCOMPLETE_REASON; }pytest exit 2 (INTERRUPTED)" ;;
      3) COMPLETED=0; INCOMPLETE_REASON="${INCOMPLETE_REASON:+$INCOMPLETE_REASON; }pytest exit 3 (INTERNALERROR)" ;;
      4) COMPLETED=0; INCOMPLETE_REASON="${INCOMPLETE_REASON:+$INCOMPLETE_REASON; }pytest exit 4 (USAGEERROR)" ;;
      5) COMPLETED=0; INCOMPLETE_REASON="${INCOMPLETE_REASON:+$INCOMPLETE_REASON; }pytest exit 5 (no tests collected)" ;;
      *) if [ "$PYTEST_RC" -ge 128 ] 2>/dev/null; then
           COMPLETED=0
           INCOMPLETE_REASON="${INCOMPLETE_REASON:+$INCOMPLETE_REASON; }pytest killed by signal (exit $PYTEST_RC)"
         fi ;;
    esac

    say "PHASE1-RUN${RUN_INDEX}: roots_under_sandbox=$ROOTS collected=$SUM_COLLECTED passed=$SUM_PASSED failed=$SUM_FAILED errors=$SUM_ERRORS skipped=$SUM_SKIPPED xfailed=$SUM_XFAILED xpassed=$SUM_XPASSED deselected=$SUM_DESELECTED pytest_duration=$SUM_DURATION wall_s=$ELAPSED pytest_rc=$PYTEST_RC completed=$COMPLETED session_dirs=$SESSIONS log=$LOG"

    if [ "$COMPLETED" != "1" ]; then
      fail "PHASE1-RUN${RUN_INDEX}" "suite did not complete -- killed or crashed ($INCOMPLETE_REASON); root counts are not a pass"
      PHASE1_OK=0
      say "    tail of $LOG:"
      tail -n 30 "$LOG" 2>/dev/null | sed 's/^/    | /'
    fi
    if [ "$ROOTS" != "0" ]; then
      fail "PHASE1-RUN${RUN_INDEX}" "the sandbox gained $ROOTS numbered root(s) -- the tap is OPEN (the caller's PYTEST_DEBUG_TEMPROOT was honoured)"
      PHASE1_OK=0
    fi
    if [ "${SUM_COLLECTED:-0}" -le 0 ] 2>/dev/null; then
      fail "PHASE1-RUN${RUN_INDEX}" "the suite did not run (collected=0 from the pytest summary; see $LOG)"
      PHASE1_OK=0
    fi
    if [ "$PYTEST_RC" -ne 0 ] 2>/dev/null; then
      note "PHASE1-RUN${RUN_INDEX}: pytest exited $PYTEST_RC -- recorded, NOT a proof failure on its own (failing tests are not root assertions)"
    fi
  done

  SESSIONS_TOTAL="$(count_session_dirs "$SCRATCH_ROOT")"
  SESSIONS_DELTA=$((SESSIONS_TOTAL - SESSIONS_BEFORE))
  if [ "$SESSIONS_DELTA" != "2" ]; then
    fail "PHASE1" "expected ONE new session-* dir per run (2 in total for 2 runs) under $SCRATCH_ROOT, but the count went $SESSIONS_BEFORE -> $SESSIONS_TOTAL (delta $SESSIONS_DELTA)"
    PHASE1_OK=0
  else
    ok "PHASE1" "two hermetic suite runs gained ZERO numbered roots under the sandbox; one session dir per run under $SCRATCH_ROOT (delta +2, absolute $SESSIONS_TOTAL); both runs COMPLETED with collected>0"
  fi
fi
fi

# ---------------------------------------------------------------------------
# PHASE 2 -- CONTROL: the measurement is valid (the tap IS detectable)
# ---------------------------------------------------------------------------
if ! phase_enabled 2; then
  SKIPPED_PHASES="$SKIPPED_PHASES 2"
  say "PHASE2: SKIPPED (not enabled)"
else
CONTROL_DIR="$(mktemp -d "${TMPDIR:-/tmp}/pbt-proof-control.XXXXXX")" || die "mktemp -d failed"
cat >"$CONTROL_DIR/test_control.py" <<'PYEOF'
def test_x(tmp_path):
    (tmp_path / "f").write_text("x")
PYEOF
mkdir -p "$CONTROL_DIR/troot"
CONTROL_ROOTS=0
CONTROL_RC=0
CONTROL_LOG="$CONTROL_DIR/control.log"
( cd "$CONTROL_DIR" && PYTEST_DEBUG_TEMPROOT="$CONTROL_DIR/troot" \
    "$PY_EXEC" -m pytest -q -p no:cacheprovider --noconftest \
    --rootdir="$CONTROL_DIR" "$CONTROL_DIR/test_control.py" ) >"$CONTROL_LOG" 2>&1
CONTROL_RC=$?
CONTROL_ROOTS="$(count_roots "$CONTROL_DIR/troot" 2)"
say "PHASE2-CONTROL: roots_under_control_root=$CONTROL_ROOTS pytest_rc=$CONTROL_RC log=$CONTROL_LOG"
if [ "${CONTROL_ROOTS:-0}" -ge 1 ] 2>/dev/null; then
  ok "PHASE2" "control run gained $CONTROL_ROOTS numbered root(s) under its own root -- the PYTEST_DEBUG_TEMPROOT mechanism IS detectable, so PHASE 1 is a real measurement"
else
  fail "PHASE2" "control run gained 0 numbered roots -- the mechanism was not detectable, so PHASE 1 would prove nothing (see $CONTROL_LOG)"
fi
fi

# ---------------------------------------------------------------------------
# PHASE 3 -- the sweep, proven against a SANDBOX root ONLY
# ---------------------------------------------------------------------------
if ! phase_enabled 3; then
  SKIPPED_PHASES="$SKIPPED_PHASES 3"
  say "PHASE3: SKIPPED (not enabled)"
else
SWEEP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/pbt-proof-sweep.XXXXXX")" || die "mktemp -d failed"
CANARY_DIR="$(mktemp -d "${TMPDIR:-/tmp}/pbt-proof-canary.XXXXXX")" || die "mktemp -d failed"
printf 'canary-%s\n' "$(date +%s)" >"$CANARY_DIR/canary.txt"

# --- pid carriers ----------------------------------------------------------
# The sweep tool decides liveness from a pid recorded INSIDE the session dir.
# The carrier filename is the TOOL's contract, not the harness's, so the
# harness writes the same pid under every conventional carrier name and
# additionally mines the tool's own SOURCE for the carrier names it uses.
# Whichever carrier the tool reads, it reads the right pid: this harness
# measures the sweep's BEHAVIOUR, not its file-naming convention.
# The tool's --help is deliberately NOT mined: a tool that ignored --help
# could fall back to a default sweep root and sweep a REAL tree.  Reading
# the source is side-effect free.
CARRIER_NAMES=".session-pid pid session.pid .pid owner.pid pid.txt .lock lock"
discover_carriers() {
  local tool="$1" cand
  if [ -r "$tool" ]; then
    while IFS= read -r cand; do
      [ -n "$cand" ] || continue
      case "$cand" in
        */*|*'{'*|*'}'*|*.py|*" "*) continue ;;
      esac
      CARRIER_NAMES="$CARRIER_NAMES $cand"
    done < <(grep -oE '"[A-Za-z0-9._-]*(pid|lock)[A-Za-z0-9._-]*"' "$tool" 2>/dev/null |
             tr -d '"' | sort -u;
             grep -oE "'[A-Za-z0-9._-]*(pid|lock)[A-Za-z0-9._-]*'" "$tool" 2>/dev/null |
             tr -d "'" | sort -u)
  fi
}
discover_carriers "$TOOL"

# de-duplicate the carrier list (the mined names usually repeat the standard
# ones) while preserving first-occurrence order
dedupe_carriers() {
  local out="" name
  for name in $CARRIER_NAMES; do
    case " $out " in
      *" $name "*) continue ;;
    esac
    out="$out $name"
  done
  CARRIER_NAMES="$out"
}
dedupe_carriers

plant_pid() {
  local dir="$1" pid="$2" name
  for name in $CARRIER_NAMES; do
    # NO trailing newline: the house marker format is str(pid) with no
    # newline (scripts/pytest_scratch.py: SESSION_PID_FILENAME).
    printf '%s' "$pid" >"$dir/$name" 2>/dev/null || true
  done
}

# --- a provably dead pid: spawn `true`, reap it, keep its pid --------------
dead_pid() {
  local pid tries=0
  while [ "$tries" -lt 5 ]; do
    tries=$((tries + 1))
    pid="$(sh -c 'true & echo $!; wait' 2>/dev/null | head -1 | tr -dc '0-9')"
    [ -n "$pid" ] || continue
    [ "$pid" = "0" ] && continue
    if [ ! -d "/proc/$pid" ]; then
      printf '%s' "$pid"
      return 0
    fi
  done
  return 1
}

BASE_EPOCH=$(( $(date +%s) - 36000 ))
SESSION_LABELS="s1 s2 s3 s4 s5 s6"
LIVE_LABEL="s1"
declare -A SESSION_PID 2>/dev/null || true
declare -A SESSION_STAMP 2>/dev/null || true

idx=0
for label in $SESSION_LABELS; do
  idx=$((idx + 1))
  dir="$SWEEP_ROOT/session-$label"
  mkdir -p "$dir"
  if [ "$label" = "$LIVE_LABEL" ]; then
    # the LIVE session is deliberately the OLDEST one: it is the dangerous
    # case (a naive keep-3 would delete it) and it makes the expected
    # outcome identical under both plausible keep-3 readings (keep-3 over
    # all sessions, or keep-3 over dead sessions only).
    ( cd "$dir" && exec sleep 60 ) &
    LIVE_HOLDER=$!
    LIVE_PID="$LIVE_HOLDER"
    LIVE_DIR="$dir"
    SESSION_PID[$label]="$LIVE_PID"
  else
    dpid="$(dead_pid || true)"
    if [ -z "$dpid" ]; then
      fail "PHASE3" "could not obtain a provably dead pid for session $label"
      break
    fi
    SESSION_PID[$label]="$dpid"
  fi
  # ORDER MATTERS: the pid carriers are written FIRST, the staggered mtime
  # is applied LAST -- writing a file inside the dir bumps the dir's mtime.
  plant_pid "$dir" "${SESSION_PID[$label]}"
  stamp=$(( BASE_EPOCH + (idx * 3600) ))
  SESSION_STAMP[$label]="$stamp"
  touch -d "@$stamp" "$dir" 2>/dev/null || true
done

# a planted numbered-root dir INSIDE the sweep root (must survive untouched)
mkdir -p "$SWEEP_ROOT/pytest-999"
printf 'planted\n' >"$SWEEP_ROOT/pytest-999/marker.txt"

note "PHASE3 sweep-root: $SWEEP_ROOT"
note "PHASE3 carriers: $CARRIER_NAMES"
note "PHASE3 live session: $LIVE_DIR (pid $LIVE_PID)"

# re-verify the dead pids right before the sweep (a recycled pid would make
# a dead session look live) and re-plant fresh dead pids when needed.
for label in $SESSION_LABELS; do
  [ "$label" = "$LIVE_LABEL" ] && continue
  pid="${SESSION_PID[$label]:-}"
  if [ -n "$pid" ] && [ -d "/proc/$pid" ]; then
    fresh="$(dead_pid || true)"
    if [ -n "$fresh" ]; then
      plant_pid "$SWEEP_ROOT/session-$label" "$fresh"
      SESSION_PID[$label]="$fresh"
      touch -d "@${SESSION_STAMP[$label]}" "$SWEEP_ROOT/session-$label" 2>/dev/null || true
      note "PHASE3: dead pid $pid was recycled -- re-planted $fresh for session $label"
    fi
  fi
done

SWEEP_LOG="$SWEEP_ROOT/sweep.log"
( cd "$WORKTREE" && "$PY_EXEC" scripts/pytest_scratch.py sweep --root "$SWEEP_ROOT" --keep 3 ) >"$SWEEP_LOG" 2>&1
SWEEP_RC=$?
say "PHASE3-SWEEP: rc=$SWEEP_RC root=$SWEEP_ROOT log=$SWEEP_LOG"
sed 's/^/    sweep| /' "$SWEEP_LOG" 2>/dev/null | head -40

PHASE3_OK=1
# the live session must survive
if [ -n "$LIVE_DIR" ] && [ -d "$LIVE_DIR" ]; then
  ok "PHASE3-live" "kept $LIVE_DIR (pid $LIVE_PID is alive)"
else
  fail "PHASE3-live" "the LIVE session was deleted (a live session must never be swept)"
  PHASE3_OK=0
fi
# the newest-3 dead sessions (s4, s5, s6) must survive
for label in s4 s5 s6; do
  if [ -d "$SWEEP_ROOT/session-$label" ]; then
    ok "PHASE3-keep-$label" "kept $SWEEP_ROOT/session-$label (pid ${SESSION_PID[$label]:-unknown})"
  else
    fail "PHASE3-keep-$label" "$SWEEP_ROOT/session-$label was deleted but is one of the newest-3 dead sessions"
    PHASE3_OK=0
  fi
done
# the older dead sessions (s2, s3) must be gone
for label in s2 s3; do
  if [ -d "$SWEEP_ROOT/session-$label" ]; then
    fail "PHASE3-delete-$label" "$SWEEP_ROOT/session-$label survived but is an older dead session (keep-3 must prune it)"
    PHASE3_OK=0
  else
    ok "PHASE3-delete-$label" "deleted $SWEEP_ROOT/session-$label (older dead session, pid ${SESSION_PID[$label]:-unknown})"
  fi
done
# the planted pytest-999 dir must be untouched
if [ -d "$SWEEP_ROOT/pytest-999" ] && [ -f "$SWEEP_ROOT/pytest-999/marker.txt" ]; then
  ok "PHASE3-pytest999" "planted $SWEEP_ROOT/pytest-999 untouched"
else
  fail "PHASE3-pytest999" "the planted pytest-999 dir was touched by the sweep"
  PHASE3_OK=0
fi
# the canary OUTSIDE the sweep root must be untouched
if [ -f "$CANARY_DIR/canary.txt" ]; then
  ok "PHASE3-canary" "canary $CANARY_DIR untouched"
else
  fail "PHASE3-canary" "the canary OUTSIDE the sweep root was touched"
  PHASE3_OK=0
fi
if [ "$PHASE3_OK" = 1 ]; then
  ok "PHASE3" "sweep proven against a sandbox root only: live kept, newest-3 dead kept, older dead deleted, pytest-999 + outside canary untouched"
fi
fi

# ---------------------------------------------------------------------------
# PHASE 4 -- the real root must not have shrunk
# ---------------------------------------------------------------------------
if ! phase_enabled 4; then
  SKIPPED_PHASES="$SKIPPED_PHASES 4"
  say "PHASE4: SKIPPED (not enabled)"
else
PHASE4_AFTER="$(real_root_count)"
PHASE4_SIZE="$(du -sh "$REAL_ROOT" 2>/dev/null | cut -f1)"
[ -n "$PHASE4_SIZE" ] || PHASE4_SIZE="n/a"
PHASE4_DELTA=$((PHASE4_AFTER - PHASE0_BEFORE))
PHASE4_SNAP="$(mktemp "${TMPDIR:-/tmp}/pbt-proof-realroot-after.XXXXXX")"
real_root_snapshot "$PHASE4_SNAP"
VANISHED="$(comm -23 <(cut -d' ' -f1 "$PHASE0_SNAP" | sort) <(cut -d' ' -f1 "$PHASE4_SNAP" | sort) | tr '\n' ' ')"
say "PHASE4: INFO real-root=$REAL_ROOT before=$PHASE0_BEFORE after=$PHASE4_AFTER delta=$PHASE4_DELTA du_after=$PHASE4_SIZE"
note "PHASE4: a positive delta is NOT ours (other lanes add roots concurrently); only a NEGATIVE delta would mean this proof deleted something"
if [ -n "${VANISHED// /}" ]; then
  say "PHASE4: INFO roots that vanished during the proof window (name + mtime):"
  for r in $VANISHED; do
    say "    vanished: $r $(grep -m1 "^$r " "$PHASE0_SNAP" | cut -d' ' -f2-)"
  done
  note "PHASE4: a vanished root whose mtime is OLD is a concurrent lane's pytest keep-3 retention prune (pytest prunes this shared root at session exit); the proof's own sweep only ever targeted its sandbox root"
  fail "PHASE4" "root(s) vanished during the proof window ($VANISHED) -- a concurrent lane's pytest keep-3 retention prune can vanish a root; re-run to attribute. CONFOUND: a concurrent lane's pytest session prunes this same root at exit (pytest keep-3 retention)"
fi
if [ "$PHASE4_DELTA" -lt 0 ]; then
  fail "PHASE4" "the real root SHRANK by $((-PHASE4_DELTA)) numbered root(s) -- the proof must never delete outside its sandboxes. CONFOUND: a concurrent lane's pytest session prunes this same root at exit (pytest keep-3 retention), so re-run to attribute a shrink"
else
  ok "PHASE4" "the real root did not decrease (before=$PHASE0_BEFORE after=$PHASE4_AFTER delta=$PHASE4_DELTA)"
fi
fi

# ---------------------------------------------------------------------------
# verdict
# ---------------------------------------------------------------------------
say ""
say "sandbox: ${SANDBOX:-<not run>}"
say "control: ${CONTROL_DIR:-<not run>}"
say "sweep-root: ${SWEEP_ROOT:-<not run>}"
say "canary: ${CANARY_DIR:-<not run>}"
if [ -n "$SKIPPED_PHASES" ]; then
  say "PROOF: FAIL (INCOMPLETE -- phases not run:$SKIPPED_PHASES; a partial run is never a proof)"
  exit 1
fi
if [ "$FAILURES" -eq 0 ]; then
  say "PROOF: PASS"
  exit 0
fi
say "PROOF: FAIL ($FAILURES failed assertion(s))"
exit 1
