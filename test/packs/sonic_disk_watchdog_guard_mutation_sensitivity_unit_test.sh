#!/usr/bin/env bash
# sonic_disk_watchdog_guard_mutation_sensitivity_unit_test.sh
#
# GATE PACK — ledger item ENSEMBLE-79: "Follow-up (c) — re-register a test
# pack for the disk fix's two guard seams". The tester's pack that should have
# mutation-tested the two seams was dropped, and it only ever targeted a
# None-object check. This pack re-registers the sensitivity proof for BOTH
# seams, confirmed from the CODE (not from prose):
#
#   SEAM A — the fail-closed HEAD guard on the reclaim lane.
#     `daemon/services/disk_watchdog/skill_head_guard.py::check_skill_head`
#     compares the LOADABLE body's frontmatter version against the LINEAGE
#     HEAD's version: `compare_versions(loadable_version, head_version) >= 0`
#     ⇒ OK, otherwise the verdict is STALE_SKILL_HEAD. The dispatch path
#     (`daemon/services/disk_watchdog/actuation.py`, step 1.5) refuses on any
#     non-OK verdict BEFORE a token burn, an anchor reservation, a census or
#     an rm — so a stale body never reaches the lane. Fail-closed, always.
#     MUTANT A weakens the comparison to `>= -1`: every comparison result
#     (older / equal / newer) is accepted, so a STALE body is served as OK
#     and the guard FAILS OPEN.
#     The shipped pin `test_skill_head_guard.py::test_before` MUST go RED.
#
#   SEAM B — the WINDOW RELEASE on a self-check stop.
#     `daemon/services/disk_watchdog/service.py::_settle_self_check_stop`
#     VOIDs the lane's rule-6 anchor (`storage.void_anchor_by_lane_ref`) so
#     a lane that hard-stopped at its own STEP-0 self-check (0 B, no census,
#     no rm — the disk problem is untouched) RELEASES the 24 h rule-6 window
#     instead of spending it.
#     MUTANT B voids the EMPTY lane ref (`self.engine, ""`), which deletes
#     nothing: the anchor survives and the no-op lane SPENDS the window.
#     The shipped pin `test_self_check_void.py::test_self_check_stop_lane_releases_the_anchor`
#     MUST go RED.
#
# WHY THIS PACK EXISTS. A pin that cannot distinguish a working tree from a
# broken one is not evidence. Each mutant is planted in a DETACHED git
# worktree in a scratch dir OUTSIDE the tree under test; the targeted node
# is run there; a leg that STAYS GREEN is a FAIL (never a skip, never a
# silent pass). A mutant the shipped tests do NOT catch is a FINDING to
# report — never a reason to weaken a test.
#
# LEGS.
#   LEG 1 — CONTROL: the two guard test files, in-tree and unmutated. Every
#           node GREEN (zero reds). This is the unmutated control leg: the
#           legs below are only meaningful because these nodes are green
#           here.
#   LEG 2 — MUTANT A (SEAM A): the targeted node MUST go RED.
#   LEG 3 — MUTANT B (SEAM B): the targeted node MUST go RED.
#   Every mutant is REVERTED and the mutated file is proven byte-identical
#   (sha256) to its pre-mutation bytes after each leg.
#
# FENCES (carried by this pack, not by the caller).
#   * per-VARIABLE env scrub — `env -u POSTGRES_*` is a SILENT NO-OP in bash
#     (bash does not glob env names), so each name is scrubbed individually.
#   * ENSEMBLE_SELF_ENV=dev, ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 and
#     ENSEMBLE_RAM_GUARD=0 (the RamGuard boot sweep kills every live
#     ensemble-exec unit when left at default from a daemon-child shell).
#   * DISK_SWEEP_FENCE_HOST=nea — MEASURED REQUIRED: without it the host-
#     facts guard refuses with "host facts unresolved" and TWO nodes
#     (`test_actuator_hook_no_spend`, `test_dispatch_seam_pin_raising_lister`)
#     are RED for a reason that has NOTHING to do with the mutants. The
#     control leg is green only with it set.
#   * PYTHONDONTWRITEBYTECODE=1, PYTHONPATH="$WT" so the tree under test
#     wins over the shared venv's editable .pth.
#   * IMPORT GUARD — `daemon.__file__` must resolve under the tree under
#     test (LEG 1) AND under the scratch mutant worktree (LEG 2/3); a
#     foreign `daemon` is a FAIL, never a pass. BOTH are ASSERTED.
#   * pytest scratch root OUTSIDE the tree (`--basetemp` under a mktemp,
#     `ENSEMBLE_PYTEST_SCRATCH_ROOT`) and `-p no:cacheprovider`, so the run
#     leaves NO scratch inside the tree.
#   * NO daemon boot, NO live DB, NO network, NO systemctl, NO live-shaped
#     path. The only tree under test that is MUTATED is a DETACHED worktree
#     in the scratch dir; the tree under test itself is never written.
#
# CONTRACT. Prints `RESULT: PASS` / `RESULT: FAIL` / `RESULT: TIMEOUT`;
# exit 0 / 1 / 124. A missing registered target => loud `RESULT: FAIL`. A
# pytest leg with no summary line => `RESULT: FAIL (VACUOUS)`. Zero tests
# passed => `RESULT: FAIL (VACUOUS)`. A mutation leg that stays GREEN =>
# `RESULT: FAIL (the mutant did not discriminate)`.
#
# Usage:  cd $WT && timeout 300 bash test/packs/sonic_disk_watchdog_guard_mutation_sensitivity_unit_test.sh
# Env:    PYTHON_BIN (default /home/nea/ensemble-src/.venv/bin/python),
#         WT (default $PWD), MUT_SHA (default: the tree under test's HEAD),
#         DISK_SCRATCH (default: a mktemp dir under /tmp).

set -uo pipefail

WT="${WT:-$PWD}"
PYTHON_BIN="${PYTHON_BIN:-/home/nea/ensemble-src/.venv/bin/python}"
DISK_SCRATCH="${DISK_SCRATCH:-}"
INNER_TIMEOUT="${INNER_TIMEOUT:-240}"

FAILURES=0

say() { printf '%s\n' "$*"; }
fail() { say "  [FAIL] $*"; FAILURES=$((FAILURES + 1)); }
pass() { say "  [PASS] $*"; }

cleanup() {
  if [ -n "${MUT_WT:-}" ] && [ -d "$MUT_WT" ]; then
    # The mutant worktree carries the tree under test's uncommitted delta
    # (see sync_tree_under_test), so it is DIRTY and a plain
    # `worktree remove` refuses it — which leaked a registration into the
    # shared repo on every run. The worktree lives in this pack's OWN
    # scratch dir (removed right below), so removing it is in scope.
    git -C "$WT" worktree remove --force "$MUT_WT" >/dev/null 2>&1 || true
  fi
  if [ -n "${SCRATCH:-}" ] && [ -d "$SCRATCH" ]; then
    rm -rf "$SCRATCH"
  fi
}
trap cleanup EXIT

# ── fences ────────────────────────────────────────────────────────────────
scrub() {
  env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \
      -u POSTGRES_HOST -u POSTGRES_PORT \
      -u PGDATABASE -u PGUSER -u PGPASSWORD -u PGHOST -u PGPORT \
      -u DATABASE_URL -u DATABASE_URL_SYNC -u TEST_DATABASE_URL \
      -u ENSEMBLE_CONFIG -u ENSEMBLE_DATA_DIR \
      -u OPENAI_API_KEY -u PLANE_API_KEY -u PLANE_MCP_API_KEY \
      -u ENSEMBLE_TEST_PG_URL \
      ENSEMBLE_SELF_ENV=dev \
      ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
      ENSEMBLE_RAM_GUARD=0 \
      DISK_SWEEP_FENCE_HOST=nea \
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

if [ -z "$DISK_SCRATCH" ]; then
  DISK_SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/sonic-dwg-mut-XXXXXX")"
fi
SCRATCH="$DISK_SCRATCH"
BASETEMP="$SCRATCH/basetemp"
mkdir -p "$BASETEMP"
MUT_WT="$SCRATCH/wt-mut"

# ── the registered targets (a missing target is a LOUD fail) ─────────────
HEAD_GUARD_PIN="tests/unit/services/disk_watchdog/test_skill_head_guard.py"
WINDOW_RELEASE_PIN="tests/unit/services/disk_watchdog/test_self_check_void.py"
SEAM_A_SRC="daemon/services/disk_watchdog/skill_head_guard.py"
SEAM_B_SRC="daemon/services/disk_watchdog/service.py"
for t in "$HEAD_GUARD_PIN" "$WINDOW_RELEASE_PIN" "$SEAM_A_SRC" "$SEAM_B_SRC"; do
  if [ ! -f "$WT/$t" ]; then
    say "RESULT: FAIL (the registered target $t is missing)"
    exit 1
  fi
done

# ── import guard (LEG 1) ─────────────────────────────────────────────────
IMPORT_OUT="$(scrub PYTHONPATH="$WT" "$PYTHON_BIN" -c 'import daemon; print(daemon.__file__)' 2>&1)"
case "$IMPORT_OUT" in
  "$WT"/*) : ;;
  *) say "RESULT: FAIL (import guard: daemon resolved OUTSIDE the tree under test: $IMPORT_OUT)"
     exit 1 ;;
esac
say "IMPORT GUARD: $IMPORT_OUT"

run_pytest() {  # run_pytest <worktree> <extra-pythonpath> <target...>
  local wt="$1"; shift
  local extra="$1"; shift
  # `-rfs` (ONE flag, three report chars). `-rf -rs` is NOT equivalent: the
  # second `-r` OVERRIDES the first, so only the SKIPPED summary was ever
  # emitted and the FAILED node ids were silently absent.
  ( cd "$wt" && scrub PYTHONPATH="$extra" ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH" \
      timeout "$INNER_TIMEOUT" "$PYTHON_BIN" -m pytest -p no:cacheprovider \
        --basetemp="$BASETEMP" -q --timeout=90 -rfs "$@" 2>&1 )
}

# ══ LEG 1 — the unmutated CONTROL ════════════════════════════════════════
say ""
say "LEG 1 — CONTROL: the two guard test files, in-tree and UNMUTATED"
LEG1_OUT="$(run_pytest "$WT" "$WT" "$HEAD_GUARD_PIN" "$WINDOW_RELEASE_PIN")"
LEG1_RC=$?
printf '%s\n' "$LEG1_OUT"
if ! printf '%s' "$LEG1_OUT" | grep -qE '[0-9]+ (passed|failed)'; then
  say "RESULT: FAIL (VACUOUS — LEG 1 produced no pytest summary line)"
  exit 1
fi
if [ "$LEG1_RC" -eq 124 ]; then
  say "RESULT: TIMEOUT"
  exit 124
fi
LEG1_PASSED="$(printf '%s' "$LEG1_OUT" | grep -oE '[0-9]+ passed' | tail -1 | grep -oE '[0-9]+')"
LEG1_RED="$(printf '%s' "$LEG1_OUT" | grep -E '^FAILED ' | sed 's/^FAILED //; s/ - .*$//' | sort -u)"
if [ -z "${LEG1_PASSED:-}" ] || [ "$LEG1_PASSED" -lt 1 ]; then
  fail "LEG 1 — VACUOUS (zero tests passed)"
elif [ -n "$LEG1_RED" ]; then
  fail "LEG 1 — RED at the unmutated tip (the control must be green): $(printf '%s' "$LEG1_RED" | tr '\n' ' ')"
else
  pass "LEG 1 — CONTROL GREEN: $LEG1_PASSED nodes passed, 0 red (the mutants below are attributable)"
fi

# ══ LEG 2/3 — the counter-mutation matrix ════════════════════════════════
say ""
say "LEG 2/3 — COUNTER-MUTATION MATRIX (detached worktree in the scratch dir)"

MUT_SHA="${MUT_SHA:-}"
if [ -z "$MUT_SHA" ]; then
  MUT_SHA="$(git -C "$WT" rev-parse HEAD 2>/dev/null)"
fi
if [ -z "$MUT_SHA" ] || ! git -C "$WT" worktree add --detach "$MUT_WT" "$MUT_SHA" >/dev/null 2>&1; then
  say "RESULT: FAIL (could not create the scratch mutant worktree at $MUT_WT from $MUT_SHA)"
  exit 1
fi

# ── sync the TREE UNDER TEST into the mutant worktree ────────────────────
# LEG 1 measures the tree under test; LEG 2/3 must measure the SAME tree, or
# a leg can pass/fail for reasons unrelated to its mutation. The mutant
# worktree is therefore HEAD + the tree under test's uncommitted delta
# (modified/staged tracked files + untracked, non-ignored files). Nothing
# else is copied and the tree under test itself is never written.
sync_tree_under_test() {
  local rel dst
  {
    git -C "$WT" diff --name-only -z HEAD
    git -C "$WT" ls-files -o --exclude-standard -z
  } | sort -zu | while IFS= read -r -d '' rel; do
    [ -n "$rel" ] || continue
    [ -f "$WT/$rel" ] || continue          # a deleted file stays deleted
    dst="$MUT_WT/$rel"
    mkdir -p "$(dirname "$dst")"
    cp -p "$WT/$rel" "$dst"
  done
}
sync_tree_under_test
say "SYNC: the mutant worktree carries the tree under test's uncommitted delta"

# ── import guard for the MUTANT worktree (LEG 2/3) ────────────────────────
# `python -c` puts the CURRENT DIRECTORY first on sys.path, so the probe must
# run FROM the mutant worktree (that is what the pytest legs do). The
# comparison uses the RESOLVED path (the scratch dir may be a symlink).
MUT_WT_REAL="$(cd "$MUT_WT" && pwd -P)"
MUT_IMPORT_OUT="$(cd "$MUT_WT" && scrub PYTHONPATH="$MUT_WT" "$PYTHON_BIN" -c 'import daemon; print(daemon.__file__)' 2>&1)"
case "$MUT_IMPORT_OUT" in
  "$MUT_WT_REAL"/*) : ;;
  *) say "RESULT: FAIL (import guard: daemon resolved OUTSIDE the scratch mutant worktree: $MUT_IMPORT_OUT)"
     exit 1 ;;
esac
say "IMPORT GUARD (mutant worktree): $MUT_IMPORT_OUT"

# expects_red <label> <mutated-file-rel> <pytest-node> <mutation-script>
# The mutation MUST be reverted byte-identically (sha256) before the leg
# returns; the leg asserts that the TARGETED node went RED (not merely that
# some node went red).
expects_red() {
  local label="$1" target="$2" node="$3" script="$4"
  local node_name="${node##*::}"
  local abs="$MUT_WT/$target"
  local before after out red_targeted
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
  out="$(run_pytest "$MUT_WT" "$MUT_WT" "$node")"
  printf '%s\n' "$out"
  if ! printf '%s' "$out" | grep -qE '[0-9]+ (passed|failed)'; then
    fail "$label — VACUOUS (the mutant leg produced no pytest summary line)"
  else
    red_targeted="$(printf '%s' "$out" | grep -E '^FAILED ' | sed 's/^FAILED //; s/ - .*$//' | grep -E "::${node_name}\$" || true)"
    if [ -n "$red_targeted" ]; then
      pass "$label — the mutant REDS the targeted node $node_name (discriminates)"
    elif printf '%s' "$out" | grep -qE '(^| )[1-9][0-9]* failed'; then
      fail "$label — SOME node went red but NOT the targeted node $node_name (the pin does not cover this seam)"
    else
      fail "$label — the mutant did NOT discriminate (the targeted node stayed GREEN)"
    fi
  fi
  # ── revert: byte-identical, then the .bak is dropped ──────────────────
  mv "$abs.bak" "$abs"
  after="$(sha256sum "$abs" | cut -d' ' -f1)"
  if [ "$after" = "$before" ]; then
    pass "$label — the mutant was REVERTED byte-identically (sha256 $before)"
  else
    fail "$label — the mutant was NOT reverted byte-identically (sha256 $before -> $after)"
  fi
}

MUTDIR="$SCRATCH/mut"
mkdir -p "$MUTDIR"

cat > "$MUTDIR/m1.py" <<'PYEOF'
# MUTANT A (SEAM A — the fail-closed HEAD guard): the loadable-vs-head
# comparison is weakened from `>= 0` to `>= -1`, so EVERY comparison result
# (older, equal, newer) is accepted and a STALE body is served as OK. The
# guard fails OPEN.
import sys
p = sys.argv[1]; s = open(p).read()
old = "        if compare_versions(loadable_version, head_version) >= 0:\n"
new = "        if compare_versions(loadable_version, head_version) >= -1:\n"
assert s.count(old) == 1, "M1 anchor missing (%d)" % s.count(old)
open(p, "w").write(s.replace(old, new))
PYEOF

cat > "$MUTDIR/m2.py" <<'PYEOF'
# MUTANT B (SEAM B — the WINDOW RELEASE on a self-check stop): the settle
# voids the EMPTY lane ref, which deletes nothing. The lane's rule-6 anchor
# survives, so the 0 B self-check-stop lane SPENDS the 24 h window.
# The anchor is context-anchored (the self-check-stop settle) because the
# same call also appears in the `removed-nothing` settle.
import sys
p = sys.argv[1]; s = open(p).read()
lines = s.split("\n")
idx = None
for i, ln in enumerate(lines):
    if "release the window this no-op lane holds." in ln:
        idx = i
        break
assert idx is not None, "M2 marker missing"
assert "void_anchor_by_lane_ref" in lines[idx + 3], "M2 call line moved"
assert "settle + alert still run" in lines[idx + 4], "M2 context changed"
assert "self.engine, lane_ref" in lines[idx + 3], "M2 call changed"
lines[idx + 3] = lines[idx + 3].replace("self.engine, lane_ref", 'self.engine, ""')
open(p, "w").write("\n".join(lines))
PYEOF

expects_red "LEG 2 SEAM A — the fail-closed HEAD guard refuses a STALE body" \
  "$SEAM_A_SRC" \
  "$HEAD_GUARD_PIN::test_before" \
  "$MUTDIR/m1.py"

expects_red "LEG 3 SEAM B — a self-check-stop lane RELEASES the rule-6 window" \
  "$SEAM_B_SRC" \
  "$WINDOW_RELEASE_PIN::test_self_check_stop_lane_releases_the_anchor" \
  "$MUTDIR/m2.py"

# ── verdict ───────────────────────────────────────────────────────────────
say ""
if [ "$FAILURES" -eq 0 ]; then
  say "RESULT: PASS"
  exit 0
fi
say "RESULT: FAIL ($FAILURES failing leg(s))"
exit 1
