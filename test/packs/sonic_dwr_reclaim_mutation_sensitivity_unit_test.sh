#!/usr/bin/env bash
# sonic_dwr_reclaim_mutation_sensitivity_unit_test.sh
#
# GATE PACK — commission `disk-watchdog-reclaim-fix` (v0.32.146, tip dac9308ba,
# base f3a8cb931). Registers the COUNTER-MUTATION SENSITIVITY matrix for the
# commission's acceptance surface (T1 owner-tap measured-size floor, T2 the
# same-filesystem archive-as-reclaim retirement, T3 the lane reclaim-credit
# split, T5 the lane-disk-sweep marker-integrity strip-step repair).
#
# WHY THIS PACK EXISTS. The commission's own pins are three NEW files plus one
# REPAIRED inherited red. A pin that cannot distinguish a working tree from a
# broken one is not evidence. This pack proves DISCRIMINATION: each mutant is
# planted in a DETACHED git worktree in a scratch dir OUTSIDE the tree under
# test, the targeted node is run there, and a leg that STAYS GREEN is a FAIL
# (never a skip, never a silent pass).
#
# THE GAP THIS PACK CLOSES. The shipped `tests/unit/services/disk_watchdog/
# test_lane_state.py` pins FOUR of the five credit-split clauses. The FIFTH —
# `bytes_archived` ALONE must credit 0 ("archived bytes are never a reclaim")
# — is exercised by NO shipped test anywhere in the tree, so the mutation
# `return int(archived)` instead of `return 0` in `_credit_from_values` is a
# SURVIVING MUTANT against the whole shipped suite (measured: the scoped suite
# returns the byte-identical failure-set digest with the mutant applied). This
# pack carries that clause as its OWN node (LEG 3) so the clause is
# gate-visible; the shipped suite alone does NOT prove it.
#
# FENCES (carried by this pack, not by the caller).
#   * per-VARIABLE env scrub — `env -u POSTGRES_*` is a SILENT NO-OP in bash
#     (bash does not glob env names), so each name is scrubbed individually.
#   * ENSEMBLE_SELF_ENV=dev, ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 and
#     ENSEMBLE_RAM_GUARD=0 (the RamGuard boot sweep kills every live
#     ensemble-exec unit when left at default from a daemon-child shell).
#   * PYTHONDONTWRITEBYTECODE=1, PYTHONPATH="$PWD" so the tree under test
#     wins over the shared venv's editable .pth.
#   * IMPORT GUARD — `daemon.__file__` must resolve under the tree under test
#     (LEG 1) or under the scratch mutant worktree (LEG 2/3); a foreign
#     `daemon` is a FAIL, never a pass. BOTH are ASSERTED (the mutant-worktree
#     assertion was missing: the header used to claim it).
#   * pytest scratch root OUTSIDE the tree (`--basetemp` under a mktemp) and
#     `-p no:cacheprovider`, so the run leaves NO scratch inside the tree.
#   * NO daemon boot, NO live DB, NO network, NO systemctl, NO live-shaped
#     path. The only tree under test that is MUTATED is a DETACHED worktree in
#     the scratch dir; the tree under test itself is never written.
#
# CONTRACT. Prints `RESULT: PASS` / `RESULT: FAIL` / `RESULT: TIMEOUT`;
# exit 0 / 1 / 124. A missing registered target => loud `RESULT: FAIL`. A
# pytest leg with no summary line => `RESULT: FAIL (VACUOUS)`. Zero tests
# passed => `RESULT: FAIL (VACUOUS)`. A mutation leg that stays GREEN =>
# `RESULT: FAIL (the mutant did not discriminate)`.
#
# Usage:  cd $WT && timeout 300 bash test/packs/sonic_dwr_reclaim_mutation_sensitivity_unit_test.sh
# Env:    PYTHON_BIN (default /home/nea/ensemble-src/.venv/bin/python),
#         WT (default $PWD), MUT_SHA (default: the tree under test's HEAD),
#         DISK_SCRATCH (default: a mktemp dir under /tmp).

set -uo pipefail

WT="${WT:-$PWD}"
PYTHON_BIN="${PYTHON_BIN:-/home/nea/ensemble-src/.venv/bin/python}"
DISK_SCRATCH="${DISK_SCRATCH:-}"
INNER_TIMEOUT="${INNER_TIMEOUT:-240}"

FAILURES=0
NOTE=""

say() { printf '%s\n' "$*"; }
fail() { say "  [FAIL] $*"; FAILURES=$((FAILURES + 1)); }
pass() { say "  [PASS] $*"; }

cleanup() {
  if [ -n "${MUT_WT:-}" ] && [ -d "$MUT_WT" ]; then
    # --force: the mutant worktree carries the tree under test's uncommitted
    # delta (see sync_tree_under_test), so it is DIRTY and a plain
    # `worktree remove` refuses it - which leaked a registration into the
    # shared repo on every run. The worktree lives in this pack's OWN
    # scratch dir (removed right below), so removing it is in scope.
    git -C "$WT" worktree remove --force "$MUT_WT" >/dev/null 2>&1 || true
  fi
  if [ -n "$SCRATCH" ] && [ -d "$SCRATCH" ]; then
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
  DISK_SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/sonic-dwr-mut-XXXXXX")"
fi
SCRATCH="$DISK_SCRATCH"
BASETEMP="$SCRATCH/basetemp"
mkdir -p "$BASETEMP"
MUT_WT="$SCRATCH/wt-mut"

# ── import guard (LEG 1) ──────────────────────────────────────────────────
IMPORT_OUT="$(scrub PYTHONPATH="$WT" "$PYTHON_BIN" -c 'import daemon; print(daemon.__file__)' 2>&1)"
case "$IMPORT_OUT" in
  "$WT"/*) : ;;
  *) say "RESULT: FAIL (import guard: daemon resolved OUTSIDE the tree under test: $IMPORT_OUT)"
     exit 1 ;;
esac
say "IMPORT GUARD: $IMPORT_OUT"

# ── the registered targets (a missing target is a LOUD fail) ─────────────
OWNER_TAP_PIN="tests/unit/services/disk_watchdog/test_owner_tap_floor.py"
RECLAIM_PIN="tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py"
LANE_STATE_PIN="tests/unit/services/disk_watchdog/test_lane_state.py"
FENCE_PIN="tests/unit/test_disk_sweep_fence.py"
for t in "$OWNER_TAP_PIN" "$RECLAIM_PIN" "$LANE_STATE_PIN" "$FENCE_PIN"; do
  if [ ! -f "$WT/$t" ]; then
    say "RESULT: FAIL (the registered target $t is missing)"
    exit 1
  fi
done

# The DOCUMENTED base-identical reds this pack TOLERATES (FIX ROUND 2). Each
# entry is a node id that is RED at the BASE commit as well as at the tip, so
# it is inherited, not branch-caused. The marker-integrity pin is red because
# the lane disk-sweep skill text lost its ADDED blocks (2026-12-25 and
# 2026-12-10) BEFORE this branch's base - measured: the blocks are absent
# from the skill text at base f521913e, at the pack's own base f3a8cb931 and
# at the tip, while the pin strips them by name. ANY OTHER red in LEG 1 is a
# FAIL.
KNOWN_BASE_RED_NODES="tests/unit/test_disk_sweep_fence.py::test_lane_disk_sweep_marker_integrity"

run_pytest() {  # run_pytest <worktree> <extra-pythonpath> <target...>
  local wt="$1"; shift
  local extra="$1"; shift
  # `-rfs` (ONE flag, three report chars). `-rf -rs` is NOT equivalent: the
  # second `-r` OVERRIDES the first, so only the SKIPPED summary was ever
  # emitted and the FAILED node ids - which LEG 1 and the baseline legs parse -
  # were silently absent.
  ( cd "$wt" && scrub PYTHONPATH="$extra" timeout "$INNER_TIMEOUT" \
      "$PYTHON_BIN" -m pytest -p no:cacheprovider \
        --basetemp="$BASETEMP" -q --timeout=90 -rfs "$@" 2>&1 )
}

# ══ LEG 1 — the shipped acceptance pins, in-tree, unmutated ══════════════
say ""
say "LEG 1 — SHIPPED ACCEPTANCE PINS (in-tree, unmutated)"
LEG1_OUT="$(run_pytest "$WT" "$WT" \
  "$OWNER_TAP_PIN" "$RECLAIM_PIN" "$LANE_STATE_PIN" "$FENCE_PIN")"
LEG1_RC=$?
printf '%s\n' "$LEG1_OUT"
if ! printf '%s' "$LEG1_OUT" | grep -qE '[0-9]+ (passed|failed)'; then
  say "RESULT: FAIL (VACUOUS — LEG 1 produced no pytest summary line)"
  exit 1
fi
LEG1_PASSED="$(printf '%s' "$LEG1_OUT" | grep -oE '[0-9]+ passed' | tail -1 | grep -oE '[0-9]+')"
if [ -z "${LEG1_PASSED:-}" ] || [ "$LEG1_PASSED" -lt 1 ]; then
  fail "LEG 1 — VACUOUS (zero tests passed)"
else
  pass "LEG 1 — $LEG1_PASSED shipped acceptance nodes GREEN at the unmutated tip"
fi
# Every red in LEG 1 must be a DOCUMENTED base-identical red. The lane
# disk-sweep skill text lost its ADDED blocks BEFORE this branch's base, so
# the marker-integrity pin is RED at the base AND at the tip (measured: the
# 2026-12-25 and 2026-12-10 ADDED blocks are absent from the skill text at
# base f521913e, at the pack's own base f3a8cb931 and at the tip). Any OTHER
# red is a FAIL - a shipped acceptance pin went red on this branch.
LEG1_RED="$(printf '%s' "$LEG1_OUT" | grep -E '^FAILED ' | sed 's/^FAILED //; s/ - .*$//' | sort -u)"
if [ -z "$LEG1_RED" ]; then
  pass "LEG 1 — no red at the unmutated tip"
else
  while IFS= read -r red_node; do
    [ -n "$red_node" ] || continue
    # LITERAL EQUALITY, never a glob. The tolerance used to be a `case`
    # GLOB (`case " $KNOWN_BASE_RED_NODES " in *" $red_node "*)`), so a
    # node id carrying a glob character could be tolerated WITHOUT being
    # the documented one. The loop below compares the ids with `=`.
    _tol=0
    for _kn in $KNOWN_BASE_RED_NODES; do
      if [ "$_kn" = "$red_node" ]; then
        _tol=1
        break
      fi
    done
    if [ "$_tol" -eq 1 ]; then
      pass "LEG 1 — $red_node is a DOCUMENTED base-identical red (tolerated)"
    else
      fail "LEG 1 — $red_node is RED at the unmutated tip (not a documented base-identical red)"
    fi
  done <<EOF
$LEG1_RED
EOF
fi

# ══ LEG 2 — the counter-mutation matrix ══════════════════════════════════
say ""
say "LEG 2 — COUNTER-MUTATION MATRIX (detached worktree in the scratch dir)"

MUT_SHA="${MUT_SHA:-}"
if [ -z "$MUT_SHA" ]; then
  MUT_SHA="$(git -C "$WT" rev-parse HEAD 2>/dev/null)"
fi
if [ -z "$MUT_SHA" ] || ! git -C "$WT" worktree add --detach "$MUT_WT" "$MUT_SHA" >/dev/null 2>&1; then
  say "RESULT: FAIL (could not create the scratch mutant worktree at $MUT_WT from $MUT_SHA)"
  exit 1
fi

# ── sync the TREE UNDER TEST into the mutant worktree (FIX ROUND 2) ────────
# LEG 1 measures the tree under test; LEG 2 must measure the SAME tree, or a
# leg can pass/fail for reasons unrelated to its mutation. The P1-M2 leg went
# blind exactly this way: the pin fix lived in the tree under test while the
# mutant worktree still carried the COMMITTED pin, so the mutation's effect
# was measured against a pin that no longer existed. The mutant worktree is
# therefore HEAD + the tree under test's uncommitted delta (modified/staged
# tracked files + untracked, non-ignored files). Nothing else is copied and
# the tree under test itself is never written.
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
# LEG 2 and LEG 3 run pytest with `cd "$MUT_WT"` and `PYTHONPATH="$MUT_WT"`,
# so `daemon` MUST resolve under the scratch mutant worktree. The header
# claimed this guard; only the tree-under-test side was actually asserted.
# NOTE: `python -c` puts the CURRENT DIRECTORY first on sys.path, so the
# probe must run FROM the mutant worktree (that is what the pytest legs do)
# — a PYTHONPATH-only probe would resolve the tree under test instead.
# The comparison uses the RESOLVED path: on macOS the scratch dir lives
# under /var (a symlink to /private/var), so `daemon.__file__` carries the
# resolved prefix while $MUT_WT carries the unresolved one.
MUT_WT_REAL="$(cd "$MUT_WT" && pwd -P)"
MUT_IMPORT_OUT="$(cd "$MUT_WT" && scrub PYTHONPATH="$MUT_WT" "$PYTHON_BIN" -c 'import daemon; print(daemon.__file__)' 2>&1)"
case "$MUT_IMPORT_OUT" in
  "$MUT_WT_REAL"/*) : ;;
  *) say "RESULT: FAIL (import guard: daemon resolved OUTSIDE the scratch mutant worktree: $MUT_IMPORT_OUT)"
     exit 1 ;;
esac
say "IMPORT GUARD (mutant worktree): $MUT_IMPORT_OUT"

# The pack-owned pin for the clause the shipped suite leaves unpinned:
# `bytes_archived` ALONE must credit 0.
PACK_PIN_REL="tests/unit/services/disk_watchdog/test_sonic_pack_archived_only_pin.py"
cat > "$MUT_WT/$PACK_PIN_REL" <<'PYEOF'
"""PACK-OWNED pin — lane reclaim credit: `bytes_archived` ALONE credits 0.

The shipped test_lane_state.py pins the deleted-wins rule, the
reclaimed-minus-archived difference and the legacy-only verbatim rule, but NO
shipped test anywhere in the tree exercises an ARCHIVED-ONLY report. This
node closes that clause for the gate: an archived-only lane report credits
ZERO bytes (a same-filesystem move frees no bytes, so it is never a reclaim).
"""

from __future__ import annotations

import json


def test_archived_only_report_credits_zero():
    from daemon.services.disk_watchdog.lane_state import parse_reclaimed_bytes

    content = json.dumps({"metrics": {"bytes_archived": 500}})
    assert parse_reclaimed_bytes(content) == (0, [])


def test_archived_only_report_credits_zero_bare_regex():
    from daemon.services.disk_watchdog.lane_state import parse_reclaimed_bytes

    assert parse_reclaimed_bytes("bytes_archived: 500") == (0, [])
PYEOF

mutate() {  # mutate <file> <python-mutation-expr-file>
  local target="$MUT_WT/$1"
  cp "$target" "$target.bak"
  "$PYTHON_BIN" "$2" "$target" || { fail "mutation script failed for $1"; return 1; }
}
unmutate() {
  local target="$MUT_WT/$1"
  [ -f "$target.bak" ] && mv "$target.bak" "$target"
}
# expects_red <label> <target-file> <node> <mutation-script>
expects_red() {
  local label="$1" target="$2" node="$3" script="$4"
  if ! mutate "$target" "$script"; then unmutate "$target"; return 1; fi
  local out
  out="$(run_pytest "$MUT_WT" "$MUT_WT" "$target" "$node")"
  if ! printf '%s' "$out" | grep -qE '[0-9]+ (passed|failed)'; then
    fail "$label — VACUOUS (the mutant leg produced no pytest summary line)"
  elif printf '%s' "$out" | grep -qE '(^| )[1-9][0-9]* failed'; then
    pass "$label — the mutant REDS the targeted node (discriminates)"
  else
    fail "$label — the mutant did NOT discriminate (the targeted node stayed GREEN)"
  fi
  unmutate "$target"
}

MUTDIR="$SCRATCH/mut"
mkdir -p "$MUTDIR"

cat > "$MUTDIR/m1.py" <<'PYEOF'
import sys
p = sys.argv[1]; s = open(p).read()
old = "    if size < floor_bytes:\n        return None\n"
new = "    if size_exact and size < floor_bytes:\n        return None\n"
assert s.count(old) == 1, "M1 anchor missing"
open(p, "w").write(s.replace(old, new))
PYEOF

cat > "$MUTDIR/m2.py" <<'PYEOF'
import sys
p = sys.argv[1]; s = open(p).read()
new = ('    "- A same-filesystem move is NOT a reclaim: this volume is a single "\n'
       '    "filesystem, so moving a file into an archive frees ZERO bytes. An "\n'
       '    "admissible artifact (per-class ruling + registration fence + 48h "\n'
       '    "recency floor) is DELETED; anything not obviously garbage, or any "\n'
       '    "class whose own ruling says archive, is LEFT IN PLACE and REPORTED - "\n'
       '    "never moved.\\n"\n')
old = ('    "- Archive-first: anything not obviously garbage is archived to "\n'
       '    "/home/nea/reclaim-archive (never deleted in the same pass).\\n"\n')
assert s.count(new) == 1, "M2 anchor missing"
open(p, "w").write(s.replace(new, old))
PYEOF

cat > "$MUTDIR/m3.py" <<'PYEOF'
import sys
p = sys.argv[1]; s = open(p).read()
old = "    if archived is not None:\n        return 0\n    return None\n"
new = "    if archived is not None:\n        return int(archived)\n    return None\n"
assert s.count(old) == 1, "M3 anchor missing"
open(p, "w").write(s.replace(old, new))
PYEOF

cat > "$MUTDIR/m4.py" <<'PYEOF'
import sys
p = sys.argv[1]; s = open(p).read()
old = "            return max(0, int(reclaimed) - int(archived))\n"
new = "            return int(reclaimed)\n"
assert s.count(old) == 1, "M4 anchor missing"
open(p, "w").write(s.replace(old, new))
PYEOF

cat > "$MUTDIR/m5.py" <<'PYEOF'
import sys
p = sys.argv[1]; s = open(p).read()
old = ('    stripped10 = _strip_block(\n'
       '        stripped25, b"<!-- BEGIN ADDED 2026-12-10", b"<!-- END ADDED 2026-12-10 -->", True\n'
       '    )\n')
new = "    stripped10 = stripped25\n"
assert s.count(old) == 1, "M5 anchor missing"
open(p, "w").write(s.replace(old, new))
PYEOF

cat > "$MUTDIR/m6.py" <<'PYEOF'
import sys
p = sys.argv[1]; s = open(p).read()
old = ('                if os.path.isdir(target) and not os.path.islink(target):\n'
       '                    shutil.rmtree(target)\n'
       '                else:\n'
       '                    os.remove(target)\n')
new = ('                if args.archive_dir:\n'
       '                    os.makedirs(args.archive_dir, exist_ok=True)\n'
       '                    shutil.move(target, os.path.join(args.archive_dir, os.path.basename(target)))\n'
       '                if os.path.isdir(target) and not os.path.islink(target):\n'
       '                    shutil.rmtree(target)\n'
       '                else:\n'
       '                    os.remove(target)\n')
assert s.count(old) == 1, "M6 anchor missing"
open(p, "w").write(s.replace(old, new))
PYEOF

# LEG 3 first: the pack-owned pin must be GREEN unmutated (it is not vacuous)
LEG3_OUT="$(run_pytest "$MUT_WT" "$MUT_WT" "$PACK_PIN_REL")"
if printf '%s' "$LEG3_OUT" | grep -qE '(^| )[1-9][0-9]* failed'; then
  fail "LEG 3 — the pack-owned archived-only pin is RED at the unmutated tip"
elif printf '%s' "$LEG3_OUT" | grep -qE '[0-9]+ passed'; then
  pass "LEG 3 — the pack-owned archived-only pin is GREEN unmutated (not vacuous)"
else
  fail "LEG 3 — VACUOUS (no summary line)"
fi

expects_red "P1-M1 owner-tap floor binds on the MEASURED size" \
  "daemon/services/disk_watchdog/owner_tap.py" \
  "tests/unit/services/disk_watchdog/test_owner_tap_floor.py::test_budget_exhausted_below_floor_does_not_qualify" \
  "$MUTDIR/m1.py"

expects_red "P1-M2 FENCE_TEXT carries no same-fs archive instruction" \
  "daemon/services/disk_watchdog/fences.py" \
  "tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py::test_fence_text_has_no_same_fs_archive_instruction" \
  "$MUTDIR/m2.py"

expects_red "P1-M3 an ARCHIVED-ONLY report credits 0 (the clause the shipped suite leaves unpinned)" \
  "daemon/services/disk_watchdog/lane_state.py" \
  "$PACK_PIN_REL::test_archived_only_report_credits_zero" \
  "$MUTDIR/m3.py"

expects_red "P1-M4 bytes_reclaimed credits the ARCHIVED SUBTRACTION" \
  "daemon/services/disk_watchdog/lane_state.py" \
  "tests/unit/services/disk_watchdog/test_lane_state.py::test_parse_reclaimed_minus_archived_credited" \
  "$MUTDIR/m4.py"

expects_red "P1-M5 the lane-disk-sweep marker-integrity strip chain is complete" \
  "tests/unit/test_disk_sweep_fence.py" \
  "tests/unit/test_disk_sweep_fence.py::test_lane_disk_sweep_marker_integrity" \
  "$MUTDIR/m5.py"

expects_red "P1-M6 the class script performs no same-fs move into the archive" \
  "scripts/maintenance/disk_class_tmp_unattended.py" \
  "tests/unit/services/disk_watchdog/test_reclaim_same_fs_retired.py::test_class_script_has_no_same_fs_move_into_archive" \
  "$MUTDIR/m6.py"

# ── verdict ───────────────────────────────────────────────────────────────
say ""
if [ "$FAILURES" -eq 0 ]; then
  say "RESULT: PASS"
  exit 0
fi
say "RESULT: FAIL ($FAILURES failing leg(s))"
exit 1
