#!/usr/bin/env bash
# workers_busy_seam_unit_test.sh
#
# GATE PACK — workers-busy seam (repaired read + pins). Ships the
# gate-verifiable pack for the repaired `ensemble_workers_busy` seam and
# registers it in the shared pack registry (LEG 4, in PACKS.md, same commit).
#
# WHAT THE PACK PROVES (and the fences it carries):
#   The gauge `ensemble_workers_busy` ("The number of workers currently
#   holding a task") was structurally 0 forever: the two readers asked the
#   WORKER for `_current_task_id`, but the binding lives on
#   `worker._heartbeat._current_task_id` (`Worker.__init__` builds
#   `self._heartbeat = TaskHeartbeat(...)`; `TaskHeartbeat.set_task(task.id)`
#   / `set_task(None)` bracket the claim->complete span in `Worker.run`).
#   The production `Worker` has NO `_current_task_id`. The repair is a READ
#   repair: `daemon/services/worker_busy.py::count_busy_workers(workers)`
#   reads `worker._heartbeat._current_task_id` DIRECTLY (no defaulting
#   getattr), and both call sites delegate —
#   `daemon/services/metrics_query/wiring/w2.py::_busy_count` (the gauge)
#   and `daemon/tools/instance_read.py::_build_capacity_summary`
#   (fleet_capacity_summary's worker_pool.busy). Loud failure: `adapt_f11`
#   logs at ERROR and REFUSES to publish the series; the tool payload sets
#   busy/idle/saturated to None (unknown). `daemon/services/worker_pool.py`
#   is BYTE-IDENTICAL to base (no production Worker change).
#   LONG-STANDING structural fault, not a regression: identical in v0.33.6,
#   so the flat `observed: 0.0` receipts SPAN THE PROMOTION BOUNDARY.
#   Label-blindness: `_ALLOWED_KEYS` rejects extra keys; `Metric.get()` with
#   no labels SUMS every series — so this unlabelled gauge is the only
#   bindable instrument for the schedule condition. NO arming-provenance
#   field exists anywhere (the receipt proves FRESHNESS, not CONDITION
#   CURRENCY).
#
# LEGS.
#   LEG 1 — the shipped acceptance pins, GREEN at the tree under test:
#           tests/unit/metrics/test_workers_busy_production_binding.py
#           tests/unit/metrics/test_worker_fake_attribute_parity.py
#           tests/unit/metrics/test_metrics_family_w2.py
#           tests/unit/metrics/test_workers_busy_published_at_boot.py
#           (36 tests, all pass at this base)
#   LEG 2 — COUNTER-MUTATION matrix (5 mutants in a DETACHED worktree in a
#           scratch dir OUTSIDE the tree under test; the tree under test is
#           NEVER mutated). A leg that STAYS GREEN is a FAIL.
#           M1 REPOINT THE READ: w2._busy_count answers from the old
#              misdirected source (getattr(worker, "_current_task_id", None))
#              -> the MOVEMENT pin and the ONE-DERIVATION pin MUST go RED.
#           M2 TRAP ONE LEVEL DOWN: worker_busy.count_busy_workers uses the
#              defaulting form getattr(worker, "_heartbeat", None) ->
#              getattr(hb, "_current_task_id", None)
#              -> the LOUD-FAILURE pins MUST go RED.
#           M3 PARITY ANTI-PATTERN: one reconciled double sets
#              self._current_task_id DIRECTLY on the worker again
#              (test_metrics_family_w2.py::_FakeWorker)
#              -> the TREE-WIDE PARITY pin MUST go RED naming it.
#           M4 REMOVE LOUD CONTAINMENT: tool call site reports busy: 0 when
#              the binding is unreadable
#              -> the TOOL loud-failure pin MUST go RED.
#           M5 GAUGE-SITE FABRICATED ZERO: w2.adapt_f11's failure branch
#              PUBLISHES a fabricated 0 instead of refusing (so
#              workers_busy.set(0, pool=<lane>) runs on the failure path)
#              -> the GAUGE loud-failure pin MUST go RED. Anchored by the
#              SYMBOL NAME adapt_f11, never a line number.
#   LEG 3 — BASE-vs-TIP FAIL-SET IDENTITY (net-new reds 0). Scoped suite:
#           tests/unit/metrics/
#           tests/message_queue_redesign/test_worker_pool.py
#           tests/unit/test_instance_read_shakedown_defects.py
#           tests/unit/services/test_empress_lovely_care_schedule.py
#           Measured at BASE c55cf0ef0a839e23413cc431a32ebbbf2d677398 and at
#           the tree under test; both N failed / M passed counts AND the
#           sorted FAILED-id set difference printed. NET-NEW must be 0.
#   LEG 4 — REGISTRATION in .agents/tester/PACKS.md (same commit as the
#           pack) — performed by the committer, not by this script.
#
# FENCES (carried by this pack, not by the caller):
#   * per-VARIABLE env scrub — `env -u POSTGRES_*` is a SILENT NO-OP in bash
#     (bash does not glob env names), so each name is scrubbed individually.
#     Scrub POSTGRES_* / PG* / DATABASE_URL* / ENSEMBLE_CONFIG /
#     ENSEMBLE_DATA_DIR / OPENAI_API_KEY / PLANE* one variable at a time.
#   * ENSEMBLE_SELF_ENV=dev
#   * ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 AND ENSEMBLE_RAM_GUARD=0
#     (the RamGuard boot sweep kills every live ensemble-exec unit when left
#     at default from a daemon-child shell)
#   * PYTHONDONTWRITEBYTECODE=1
#   * PYTHONPATH="$PWD" (the tree under test wins over the shared venv's
#     editable .pth)
#   * IMPORT GUARD — `daemon.__file__` must resolve under the tree under
#     test (and under the scratch mutant worktree for LEG 2).
#   * pytest scratch root OUTSIDE the tree (`--basetemp` under a mktemp) with
#     `-p no:cacheprovider`.
#   * F4 — the scoped-suite legs (LEG 3a at BASE and LEG 3b at TIP) each run
#     under a FRESH PER-RUN TMPDIR (a dedicated dir the pack creates for that
#     leg and removes afterwards — NEVER the global /tmp, and a DIFFERENT dir
#     per leg so a dir leaked by the base leg is invisible to the tip leg).
#     `tempfile.gettempdir()` honours TMPDIR, so the
#     test_instance_read_shakedown_defects leak-detector's
#     `shakedown-fleet-*` glob becomes per-run and foreign global-/tmp state
#     (a concurrent lane, a leftover dir) can no longer flake the gate.
#   * HERMETIC: no daemon boot, no live DB, no network, no systemctl, no
#     live-shaped paths.
#
# TRANSIENT ENVIRONMENT: the fleet RAM guard refuses bash with
#   code=ram_limit_exceeded / reason=budget-reservation-saturated. It is NOT
#   a failure of this work — prefix the command with `sleep 20` and retry.
#   (Call this out so the NEXT runner does not mistake it for a pack failure.)
#
# CONTRACT. Prints `RESULT: PASS` / `RESULT: FAIL` / `RESULT: TIMEOUT`;
# exit 0 / 1 / 124. A missing registered target => loud `RESULT: FAIL`.
# No pytest summary line => `RESULT: FAIL (VACUOUS)`. Zero tests passed =>
# `RESULT: FAIL (VACUOUS)`. A mutation leg that stays GREEN =>
# `RESULT: FAIL (the mutant did not discriminate)`.
#
# Usage:  cd $WT && timeout 900 bash test/packs/workers_busy_seam_unit_test.sh
# Env:    WT (default $PWD), PYTHON_BIN (default /home/nea/ensemble-src/.venv/bin/python),
#         BASE_SHA (default c55cf0ef0a839e23413cc431a32ebbbf2d677398),
#         MUT_SCRATCH (default a mktemp dir under /tmp), INNER_TIMEOUT (240),
#         LEG3_TIMEOUT (300).

set -uo pipefail

WT="${WT:-$PWD}"
PYTHON_BIN="${PYTHON_BIN:-/home/nea/ensemble-src/.venv/bin/python}"
BASE_SHA="${BASE_SHA:-c55cf0ef0a839e23413cc431a32ebbbf2d677398}"
MUT_SCRATCH="${MUT_SCRATCH:-}"
INNER_TIMEOUT="${INNER_TIMEOUT:-240}"
LEG3_TIMEOUT="${LEG3_TIMEOUT:-300}"

FAILURES=0
say() { printf '%s\n' "$*"; }
fail() { say "  [FAIL] $*"; FAILURES=$((FAILURES + 1)); }
pass() { say "  [PASS] $*"; }

cleanup() {
  for _wt in "${MUT_WT:-}" "${BASE_WT:-}"; do
    if [ -n "$_wt" ] && [ -d "$_wt" ]; then
      # make the scratch tree clean so a PLAIN `worktree remove` (never
      # --force) succeeds even when the tree under test carried an
      # uncommitted delta that was synced in.
      git -C "$_wt" reset --hard HEAD >/dev/null 2>&1 || true
      git -C "$_wt" clean -fdx >/dev/null 2>&1 || true
      if git -C "$WT" worktree remove "$_wt" >/dev/null 2>&1; then
        echo "REMOVED WORKTREE: $_wt"
      else
        echo "WORKTREE REMOVE FAILED: $_wt"
      fi
    fi
  done
  if [ -n "${SCRATCH:-}" ] && [ -d "$SCRATCH" ]; then
    rm -rf "$SCRATCH"
    echo "REMOVED SCRATCH: $SCRATCH"
  fi
}
trap cleanup EXIT

scrub() {
  env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \
      -u POSTGRES_HOST -u POSTGRES_PORT \
      -u PGDATABASE -u PGUSER -u PGPASSWORD -u PGHOST -u PGPORT \
      -u PG_TEST_DATABASE_URL -u PG_TEST_URL \
      -u DATABASE_URL -u DATABASE_URL_SYNC -u TEST_DATABASE_URL \
      -u ENSEMBLE_CONFIG -u ENSEMBLE_DATA_DIR \
      -u OPENAI_API_KEY -u PLANE_API_KEY -u PLANE_MCP_API_KEY \
      -u ENSEMBLE_TEST_PG_URL \
      ENSEMBLE_SELF_ENV=dev \
      ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
      ENSEMBLE_RAM_GUARD=0 \
      PYTHONDONTWRITEBYTECODE=1 \
      "$@"
}

if [ ! -x "$PYTHON_BIN" ]; then
  say "RESULT: FAIL (PYTHON_BIN $PYTHON_BIN is not executable)"
  exit 1
fi
if [ ! -d "$WT/daemon" ]; then
  say "RESULT: FAIL (the tree under test $WT has no daemon/ package)"
  exit 1
fi

if [ -z "$MUT_SCRATCH" ]; then
  MUT_SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/workers-busy-pack-XXXXXX")"
fi
SCRATCH="$MUT_SCRATCH"
BASETEMP="$SCRATCH/basetemp"
mkdir -p "$BASETEMP"
MUT_WT="$SCRATCH/wt-mut"
BASE_WT="$SCRATCH/wt-base"

# ── registered targets (a missing target is a LOUD fail) ──────────────────
LEG1_PINS=(
  "tests/unit/metrics/test_workers_busy_production_binding.py"
  "tests/unit/metrics/test_worker_fake_attribute_parity.py"
  "tests/unit/metrics/test_metrics_family_w2.py"
  "tests/unit/metrics/test_workers_busy_published_at_boot.py"
)
MUT_TARGETS=(
  "daemon/services/metrics_query/wiring/w2.py"
  "daemon/services/worker_busy.py"
  "tests/unit/metrics/test_metrics_family_w2.py"
  "daemon/tools/instance_read.py"
)
SCOPED_SUITE=(
  "tests/unit/metrics/"
  "tests/message_queue_redesign/test_worker_pool.py"
  "tests/unit/test_instance_read_shakedown_defects.py"
  "tests/unit/services/test_empress_lovely_care_schedule.py"
)
for t in "${LEG1_PINS[@]}" "${MUT_TARGETS[@]}"; do
  if [ ! -f "$WT/$t" ]; then
    say "RESULT: FAIL (the registered target $t is missing)"
    exit 1
  fi
done

# ── import guard (tree under test) ────────────────────────────────────────
IMPORT_OUT="$(scrub PYTHONPATH="$WT" "$PYTHON_BIN" -c 'import daemon; print(daemon.__file__)' 2>&1)"
case "$IMPORT_OUT" in
  "$WT"/*) : ;;
  *) say "RESULT: FAIL (import guard: daemon resolved OUTSIDE the tree under test: $IMPORT_OUT)"; exit 1 ;;
esac
say "IMPORT GUARD: $IMPORT_OUT"

# LEG_TMPDIR — when non-empty, the pytest leg runs under this per-run TMPDIR
# (F4: tempfile.gettempdir() honours TMPDIR, so the shakedown leak-detector's
# glob becomes per-run and foreign global-/tmp state is invisible). Empty for
# the legs that do not need it (LEG 1 / LEG 2 run the metrics pins only).
LEG_TMPDIR=""
run_pytest() {  # run_pytest <worktree> <pythonpath> <timeout> <target...>
  local wt="$1"; shift
  local pp="$1"; shift
  local to="$1"; shift
  local -a tmp_args=()
  if [ -n "$LEG_TMPDIR" ]; then tmp_args=(TMPDIR="$LEG_TMPDIR"); fi
  ( cd "$wt" && scrub "${tmp_args[@]}" PYTHONPATH="$pp" ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH" \
      timeout "$to" "$PYTHON_BIN" -m pytest -p no:cacheprovider \
        --basetemp="$BASETEMP" -q --timeout=90 -rfs "$@" 2>&1 )
}

# ════════════════════════════════════════════════════════════════════════
# LEG 1 — the shipped acceptance pins, GREEN at the tree under test
# ════════════════════════════════════════════════════════════════════════
say ""
say "LEG 1 — the shipped acceptance pins (unmutated tree under test)"
LEG1_OUT="$(run_pytest "$WT" "$WT" "$INNER_TIMEOUT" "${LEG1_PINS[@]}")"
LEG1_RC=$?
printf '%s\n' "$LEG1_OUT"
if ! printf '%s' "$LEG1_OUT" | grep -qE '[0-9]+ (passed|failed)'; then
  say "RESULT: FAIL (VACUOUS — LEG 1 produced no pytest summary line)"
  exit 1
fi
if [ "$LEG1_RC" -eq 124 ]; then say "RESULT: TIMEOUT"; exit 124; fi
LEG1_PASSED="$(printf '%s' "$LEG1_OUT" | grep -oE '[0-9]+ passed' | tail -1 | grep -oE '[0-9]+')"
LEG1_FAILED="$(printf '%s' "$LEG1_OUT" | grep -oE '[0-9]+ failed' | tail -1 | grep -oE '[0-9]+')"
LEG1_FAILED="${LEG1_FAILED:-0}"
LEG1_PASSED="${LEG1_PASSED:-0}"
if [ "$LEG1_PASSED" -lt 1 ]; then
  fail "LEG 1 — VACUOUS (zero tests passed)"
elif [ "$LEG1_FAILED" -ne 0 ]; then
  fail "LEG 1 — RED at the unmutated tip: $LEG1_FAILED failed"
else
  pass "LEG 1 — GREEN: $LEG1_PASSED passed, 0 failed"
fi

# ════════════════════════════════════════════════════════════════════════
# LEG 2 — counter-mutation matrix (detached worktree in scratch dir)
# ════════════════════════════════════════════════════════════════════════
say ""
say "LEG 2 — COUNTER-MUTATION MATRIX (detached worktree in scratch dir)"

MUT_SHA="$(git -C "$WT" rev-parse HEAD 2>/dev/null)"
if [ -z "$MUT_SHA" ] || ! git -C "$WT" worktree add --detach "$MUT_WT" "$MUT_SHA" >/dev/null 2>&1; then
  say "RESULT: FAIL (could not create the scratch mutant worktree at $MUT_WT from $MUT_SHA)"
  exit 1
fi

# sync tree under test into mutant worktree
sync_tree_under_test() {
  local rel dst
  {
    git -C "$WT" diff --name-only -z HEAD
    git -C "$WT" ls-files -o --exclude-standard -z
  } | sort -zu | while IFS= read -r -d '' rel; do
    [ -n "$rel" ] || continue
    [ -f "$WT/$rel" ] || continue
    dst="$MUT_WT/$rel"
    mkdir -p "$(dirname "$dst")"
    cp -p "$WT/$rel" "$dst"
  done
}
sync_tree_under_test
say "SYNC: mutant worktree carries the tree under test's uncommitted delta"

MUT_WT_REAL="$(cd "$MUT_WT" && pwd -P)"
MUT_IMPORT_OUT="$(cd "$MUT_WT" && scrub PYTHONPATH="$MUT_WT" "$PYTHON_BIN" -c 'import daemon; print(daemon.__file__)' 2>&1)"
case "$MUT_IMPORT_OUT" in
  "$MUT_WT_REAL"/*) : ;;
  *) say "RESULT: FAIL (import guard: daemon resolved OUTSIDE the scratch mutant worktree: $MUT_IMPORT_OUT)"; exit 1 ;;
esac
say "IMPORT GUARD (mutant worktree): $MUT_IMPORT_OUT"

MUTDIR="$SCRATCH/mut"
mkdir -p "$MUTDIR"

# helper: apply a python mutation script, run pytest node(s), assert targeted red, revert
# expects_red_multi <label> <target-file-rel> <mutation-script> <node1> [node2 ...]
expects_red_multi() {
  local label="$1" target="$2" script="$3"; shift 3
  local nodes=("$@")
  local abs="$MUT_WT/$target"
  local before after out red_count=0
  before="$(sha256sum "$abs" | cut -d' ' -f1)"
  cp "$abs" "$abs.bak"
  if ! "$PYTHON_BIN" "$script" "$abs"; then
    fail "$label — the mutation script FAILED (the mutant was NOT applied)"
    mv "$abs.bak" "$abs"
    return 1
  fi
  if [ "$(sha256sum "$abs" | cut -d' ' -f1)" = "$before" ]; then
    fail "$label — the mutation script changed NOTHING (the anchor did not match)"
    mv "$abs.bak" "$abs"
    return 1
  fi
  out="$(run_pytest "$MUT_WT" "$MUT_WT" "$INNER_TIMEOUT" "${nodes[@]}")"
  printf '%s\n' "$out"
  if ! printf '%s' "$out" | grep -qE '[0-9]+ (passed|failed)'; then
    fail "$label — VACUOUS (the mutant leg produced no pytest summary line)"
  else
    local targeted_red=""
    for n in "${nodes[@]}"; do
      local node_name="${n##*::}"
      if printf '%s' "$out" | grep -E '^FAILED ' | sed 's/^FAILED //; s/ - .*$//' | grep -qE "::${node_name}\$"; then
        targeted_red="${targeted_red} ${node_name}"
        red_count=$((red_count+1))
      fi
    done
    if [ "$red_count" -eq "${#nodes[@]}" ]; then
      pass "$label — the mutant REDS all targeted nodes:$targeted_red"
    elif printf '%s' "$out" | grep -qE '(^| )[1-9][0-9]* failed'; then
      fail "$label — SOME node went red but not ALL targeted nodes ($red_count/${#nodes[@]})"
    else
      fail "$label — the mutant did NOT discriminate (the targeted nodes stayed GREEN)"
    fi
  fi
  mv "$abs.bak" "$abs"
  after="$(sha256sum "$abs" | cut -d' ' -f1)"
  if [ "$after" = "$before" ]; then
    pass "$label — the mutant was REVERTED byte-identically (sha256 $before)"
  else
    fail "$label — the mutant was NOT reverted byte-identically (sha256 $before -> $after)"
  fi
}

# M1 — REPOINT THE READ (w2._busy_count -> old misdirected source)
cat > "$MUTDIR/m1.py" <<'PYEOF'
import sys
p = sys.argv[1]; s = open(p).read()
old = ("    from daemon.services.worker_busy import count_busy_workers\n\n"
       "    return count_busy_workers(workers)\n")
new = ("    busy = 0\n"
       "    for worker in workers:\n"
       "        if getattr(worker, \"_current_task_id\", None) is not None:\n"
       "            busy += 1\n"
       "    return busy\n")
assert s.count(old) == 1, "M1 anchor missing (%d)" % s.count(old)
open(p, "w").write(s.replace(old, new))
PYEOF

expects_red_multi "LEG 2 M1 — REPOINT THE READ (w2._busy_count -> getattr(worker,_current_task_id))" \
  "daemon/services/metrics_query/wiring/w2.py" \
  "$MUTDIR/m1.py" \
  "tests/unit/metrics/test_workers_busy_production_binding.py::test_the_busy_count_moves_with_the_production_worker" \
  "tests/unit/metrics/test_workers_busy_production_binding.py::test_the_two_call_sites_agree_on_one_derivation"

# M2 — TRAP ONE LEVEL DOWN (worker_busy.count_busy_workers -> defaulting form)
cat > "$MUTDIR/m2.py" <<'PYEOF'
import sys
p = sys.argv[1]; s = open(p).read()
old = ("    busy = 0\n"
       "    for worker in workers:\n"
       "        if worker._heartbeat._current_task_id is not None:\n"
       "            busy += 1\n"
       "    return busy\n")
new = ("    busy = 0\n"
       "    for worker in workers:\n"
       "        hb = getattr(worker, \"_heartbeat\", None)\n"
       "        if getattr(hb, \"_current_task_id\", None) is not None:\n"
       "            busy += 1\n"
       "    return busy\n")
assert s.count(old) == 1, "M2 anchor missing (%d)" % s.count(old)
open(p, "w").write(s.replace(old, new))
PYEOF

expects_red_multi "LEG 2 M2 — TRAP ONE LEVEL DOWN (count_busy_workers defaulting getattr)" \
  "daemon/services/worker_busy.py" \
  "$MUTDIR/m2.py" \
  "tests/unit/metrics/test_workers_busy_production_binding.py::test_the_metric_read_is_loud_when_the_binding_is_unreadable" \
  "tests/unit/metrics/test_workers_busy_production_binding.py::test_the_capacity_payload_does_not_fabricate_a_zero"

# M3 — PARITY ANTI-PATTERN (one reconciled double sets self._current_task_id)
cat > "$MUTDIR/m3.py" <<'PYEOF'
import sys
p = sys.argv[1]; s = open(p).read()
old = ("    def __init__(self, task_id: Any = None) -> None:\n"
       "        self._heartbeat = _FakeHeartbeat(task_id)\n")
new = ("    def __init__(self, task_id: Any = None) -> None:\n"
       "        self._heartbeat = _FakeHeartbeat(task_id)\n"
       "        self._current_task_id = task_id\n")
assert s.count(old) == 1, "M3 anchor missing (%d)" % s.count(old)
open(p, "w").write(s.replace(old, new))
PYEOF

expects_red_multi "LEG 2 M3 — PARITY ANTI-PATTERN (_FakeWorker sets self._current_task_id)" \
  "tests/unit/metrics/test_metrics_family_w2.py" \
  "$MUTDIR/m3.py" \
  "tests/unit/metrics/test_worker_fake_attribute_parity.py::test_no_worker_stand_in_out_defines_the_production_worker"

# M4 — REMOVE LOUD CONTAINMENT (tool call site reports busy: 0)
# ANCHOR BY SYMBOL NAME (_build_capacity_summary), never a line number: the
# function body is located by its `def _build_capacity_summary(` header and
# sliced to the next top-level def, and the except-branch anchor is matched
# ONLY inside that slice. (F3 restructured this call site — the
# absent/empty-_workers-is-UNKNOWN read — so the anchor tracks the CURRENT
# shape: the except arm inside the `if workers:` guard.)
cat > "$MUTDIR/m4.py" <<'PYEOF'
import sys
p = sys.argv[1]
s = open(p).read()
start = s.index("def _build_capacity_summary(")
_nxt = s.find("\ndef ", start)
end = _nxt if _nxt != -1 else len(s)
body = s[start:end]
old = ("                    logger.error(\n"
       "                        \"instance_read: worker-pool busy derivation failed: %s\",\n"
       "                        exc,\n"
       "                    )\n"
       "                    busy = None\n")
new = ("                    logger.error(\n"
       "                        \"instance_read: worker-pool busy derivation failed: %s\",\n"
       "                        exc,\n"
       "                    )\n"
       "                    busy = 0\n")
assert body.count(old) == 1, "M4 anchor missing (%d)" % body.count(old)
open(p, "w").write(s[:start] + body.replace(old, new) + s[end:])
PYEOF

expects_red_multi "LEG 2 M4 — REMOVE LOUD CONTAINMENT (_build_capacity_summary busy: 0)" \
  "daemon/tools/instance_read.py" \
  "$MUTDIR/m4.py" \
  "tests/unit/metrics/test_workers_busy_production_binding.py::test_the_capacity_payload_does_not_fabricate_a_zero"

# M5 — GAUGE-SITE FABRICATED ZERO (adapt_f11's failure branch publishes a 0)
cat > "$MUTDIR/m5.py" <<'PYEOF'
# ANCHOR BY SYMBOL NAME (adapt_f11), never a line number: the function body
# is located by its `def adapt_f11(` header and sliced to the next top-level
# def, and the except-branch anchor is matched ONLY inside that slice.
import sys
p = sys.argv[1]
s = open(p).read()
start = s.index("def adapt_f11(")
_nxt = s.find("\ndef ", start)
end = _nxt if _nxt != -1 else len(s)
body = s[start:end]
old = ("        except Exception:  # noqa: BLE001 — a broken binding degrades the family\n"
       "            logger.error(\"metrics wiring: F11 busy derivation failed\", exc_info=True)\n"
       "        if busy is not None:\n")
new = ("        except Exception:  # noqa: BLE001 — a broken binding degrades the family\n"
       "            logger.error(\"metrics wiring: F11 busy derivation failed\", exc_info=True)\n"
       "            busy = 0\n"
       "        if busy is not None:\n")
assert body.count(old) == 1, "M5 anchor missing (%d)" % body.count(old)
open(p, "w").write(s[:start] + body.replace(old, new) + s[end:])
PYEOF

expects_red_multi "LEG 2 M5 — GAUGE-SITE FABRICATED ZERO (adapt_f11 publishes a 0 on the failure path)" \
  "daemon/services/metrics_query/wiring/w2.py" \
  "$MUTDIR/m5.py" \
  "tests/unit/metrics/test_workers_busy_production_binding.py::test_the_metric_read_is_loud_when_the_binding_is_unreadable"

# restore confirmation: re-run LEG 1 pins in the (reverted) mutant worktree
say ""
say "LEG 2 — RESTORE CONFIRMATION (LEG 1 pins re-run in the reverted mutant worktree)"
RESTORE_OUT="$(run_pytest "$MUT_WT" "$MUT_WT" "$INNER_TIMEOUT" "${LEG1_PINS[@]}")"
printf '%s\n' "$RESTORE_OUT"
if printf '%s' "$RESTORE_OUT" | grep -qE '[0-9]+ (passed|failed)'; then
  RP="$(printf '%s' "$RESTORE_OUT" | grep -oE '[0-9]+ passed' | tail -1 | grep -oE '[0-9]+')"
  RF="$(printf '%s' "$RESTORE_OUT" | grep -oE '[0-9]+ failed' | tail -1 | grep -oE '[0-9]+')"
  RF="${RF:-0}"; RP="${RP:-0}"
  if [ "$RF" -eq 0 ] && [ "$RP" -ge 1 ]; then
    pass "LEG 2 RESTORE — mutant worktree is clean again ($RP passed, 0 failed)"
  else
    fail "LEG 2 RESTORE — reverted mutant worktree is NOT green ($RP passed, $RF failed)"
  fi
else
  fail "LEG 2 RESTORE — VACUOUS (no pytest summary line)"
fi

# ════════════════════════════════════════════════════════════════════════
# LEG 3 — base-vs-tip fail-set identity (net-new reds 0)
# ════════════════════════════════════════════════════════════════════════
say ""
say "LEG 3 — BASE-vs-TIP FAIL-SET IDENTITY (net-new reds 0)"

# create base worktree
if ! git -C "$WT" worktree add --detach "$BASE_WT" "$BASE_SHA" >/dev/null 2>&1; then
  say "RESULT: FAIL (could not create the base scratch worktree at $BASE_WT from $BASE_SHA)"
  exit 1
fi
say "BASE WORKTREE: $BASE_WT @ $BASE_SHA"

BASE_FAIL_FILE="$SCRATCH/base_fail.txt"
TIP_FAIL_FILE="$SCRATCH/tip_fail.txt"
: > "$BASE_FAIL_FILE"
: > "$TIP_FAIL_FILE"

# F4 — FRESH PER-RUN TMPDIR per scoped-suite leg (a DIFFERENT dir per leg, so
# a dir leaked by the base leg is invisible to the tip leg). The pack owns and
# removes ONLY this directory — the global /tmp is never touched.
LEG_TMPDIR="$SCRATCH/tmp-leg3a-base"
rm -rf "$LEG_TMPDIR"; mkdir -p "$LEG_TMPDIR"
say ""
say "LEG 3a — scoped suite at BASE $BASE_SHA (per-run TMPDIR: $LEG_TMPDIR)"
BASE_OUT="$(run_pytest "$BASE_WT" "$BASE_WT" "$LEG3_TIMEOUT" "${SCOPED_SUITE[@]}")"
BASE_RC=$?
rm -rf "$LEG_TMPDIR"; LEG_TMPDIR=""
printf '%s\n' "$BASE_OUT" | tail -3
if ! printf '%s' "$BASE_OUT" | grep -qE '[0-9]+ (passed|failed)'; then
  say "RESULT: FAIL (VACUOUS — LEG 3 base run produced no pytest summary line)"
  exit 1
fi
if [ "$BASE_RC" -eq 124 ]; then say "RESULT: TIMEOUT"; exit 124; fi
BASE_PASSED="$(printf '%s' "$BASE_OUT" | grep -oE '[0-9]+ passed' | tail -1 | grep -oE '[0-9]+')"
BASE_FAILED="$(printf '%s' "$BASE_OUT" | grep -oE '[0-9]+ failed' | tail -1 | grep -oE '[0-9]+')"
BASE_PASSED="${BASE_PASSED:-0}"; BASE_FAILED="${BASE_FAILED:-0}"
printf '%s' "$BASE_OUT" | grep '^FAILED ' | sed 's/^FAILED //; s/ - .*$//' | sort > "$BASE_FAIL_FILE"
say "BASE: $BASE_FAILED failed / $BASE_PASSED passed"

LEG_TMPDIR="$SCRATCH/tmp-leg3b-tip"
rm -rf "$LEG_TMPDIR"; mkdir -p "$LEG_TMPDIR"
say ""
say "LEG 3b — scoped suite at TIP (tree under test) (per-run TMPDIR: $LEG_TMPDIR)"
TIP_OUT="$(run_pytest "$WT" "$WT" "$LEG3_TIMEOUT" "${SCOPED_SUITE[@]}")"
TIP_RC=$?
rm -rf "$LEG_TMPDIR"; LEG_TMPDIR=""
printf '%s\n' "$TIP_OUT" | tail -3
if ! printf '%s' "$TIP_OUT" | grep -qE '[0-9]+ (passed|failed)'; then
  say "RESULT: FAIL (VACUOUS — LEG 3 tip run produced no pytest summary line)"
  exit 1
fi
if [ "$TIP_RC" -eq 124 ]; then say "RESULT: TIMEOUT"; exit 124; fi
TIP_PASSED="$(printf '%s' "$TIP_OUT" | grep -oE '[0-9]+ passed' | tail -1 | grep -oE '[0-9]+')"
TIP_FAILED="$(printf '%s' "$TIP_OUT" | grep -oE '[0-9]+ failed' | tail -1 | grep -oE '[0-9]+')"
TIP_PASSED="${TIP_PASSED:-0}"; TIP_FAILED="${TIP_FAILED:-0}"
printf '%s' "$TIP_OUT" | grep '^FAILED ' | sed 's/^FAILED //; s/ - .*$//' | sort > "$TIP_FAIL_FILE"
say "TIP: $TIP_FAILED failed / $TIP_PASSED passed"

say ""
say "LEG 3 — FAILED-id set difference (net-new must be 0)"
say "  base failed ids:"
sed 's/^/    /' "$BASE_FAIL_FILE"
say "  tip failed ids:"
sed 's/^/    /' "$TIP_FAIL_FILE"
NEW_REDS="$(comm -13 "$BASE_FAIL_FILE" "$TIP_FAIL_FILE")"
FIXED="$(comm -23 "$BASE_FAIL_FILE" "$TIP_FAIL_FILE")"
if [ -n "$NEW_REDS" ]; then
  fail "LEG 3 — NET-NEW REDS present:"
  printf '%s\n' "$NEW_REDS" | sed 's/^/    /'
else
  pass "LEG 3 — NET-NEW REDS: 0 (no new failures at tip)"
fi
if [ -n "$FIXED" ]; then
  say "  (fixed at tip, not a regression — informational):"
  printf '%s\n' "$FIXED" | sed 's/^/    /'
fi
say "  base: $BASE_FAILED failed / $BASE_PASSED passed"
say "  tip:  $TIP_FAILED failed / $TIP_PASSED passed"

# ════════════════════════════════════════════════════════════════════════
# verdict
# ════════════════════════════════════════════════════════════════════════
say ""
if [ "$FAILURES" -eq 0 ]; then
  say "RESULT: PASS"
  exit 0
fi
say "RESULT: FAIL ($FAILURES failing leg(s))"
exit 1
