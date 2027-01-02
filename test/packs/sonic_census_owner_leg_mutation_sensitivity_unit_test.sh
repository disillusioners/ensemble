#!/usr/bin/env bash
# ============================================================================
# test/packs/sonic_census_owner_leg_mutation_sensitivity_unit_test.sh
#
# THE GATE-VERIFIABLE PACK for the disk-watchdog rule-3 in-flight census's
# OWNER LEG — the v0.33.20 revision cut (the census's owner leg re-aligned
# with the house's APPROVED rule 3).
#
# WHAT THIS PACK PROVES (and nothing else):
#   LEG 1 — POSITIVE CONTROL: the shipped census pins are GREEN on the tree
#           under test, in-tree and UNMUTATED. Every mutant below is
#           attributable ONLY because this leg is green.
#   LEG 2 — SENSITIVITY (the counter-mutation matrix): each of the three
#           owner-leg seams, neutralised one at a time, MUST turn the shipped
#           pins RED — including THE ACCEPTANCE NODE, which is the COUNT
#           oracle (it re-derives the census's COUNT from the SAME carriers
#           the census reads, via the census lane's own count SQL).
#   LEG 3 — PRE-FIX RED: the PRE-revision storage.py (the base's) under the
#           HEAD's pins MUST turn the new pins RED — so the pins really pin
#           the FIX and are not vacuous.
#
# THE THREE SEAMS (each is a distinct, load-bearing rule of the house's
# approved leg A):
#   M1 — DROP THE AGE PREDICATE (`Instance.last_activity_at >= cutoff`):
#        a STALE engaged owner would count again (the v0.33.18 "unbounded in
#        time" defect, half-returned).
#   M2 — WIDEN THE OWNER SET with waiting/queued: the v0.33.18 defect in
#        full — a waiting/queued owner is NOT engaged and must never count.
#   M3 — DROP `paused` FROM THE ENGAGED SET: the house's A1 branch ("a
#        paused owner holds the claim whatever its stamp says") is lost.
#
# FENCES:
#   * per-variable env scrub of the POSTGRES_*/PG*/DATABASE_URL*/ENSEMBLE_*/
#     OPENAI_API_KEY/PLANE* family — NEVER the `env -u POSTGRES_*` GLOB
#     idiom (bash does not glob env names: it is a SILENT NO-OP);
#   * ENSEMBLE_SELF_ENV=dev + ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 +
#     ENSEMBLE_RAM_GUARD=0 (the RamGuard boot sweep kills every live tool
#     exec when left at default from a daemon-child shell);
#   * PYTHONDONTWRITEBYTECODE=1 + PYTHONPATH="$WT" (the tree under test wins
#     over the shared venv's editable .pth) + an IMPORT GUARD on
#     `daemon.__file__`;
#   * the pytest scratch root pinned OUTSIDE the worktree
#     (ENSEMBLE_PYTEST_SCRATCH_ROOT) + -p no:cacheprovider;
#   * THE TREE UNDER TEST IS NEVER MUTATED: every mutant is planted in a
#     SCRATCH COPY under a mktemp dir, and the copy carries NO .git, so no
#     git command in the scratch can touch the real worktree registry;
#   * HERMETIC: in-memory SQLite only — no daemon boot, no live DB, no
#     network, no systemctl, no live-shaped path, no env write.
#
# A mutation leg that STAYS GREEN is a FAIL. A leg producing NO summary line
# is a FAIL (VACUOUS). A timeout is 124.
#
# Run:
#   cd $WT && timeout 900 bash test/packs/sonic_census_owner_leg_mutation_sensitivity_unit_test.sh
# ============================================================================
set -u

WT="${WT:-$PWD}"
PYTHON_BIN="${PYTHON_BIN:-/home/nea/ensemble-src/.venv/bin/python}"
BASE_SHA="${BASE_SHA:-4a85305dfc5591cd417aa8cf934d4c9de39ff019}"
MUT_SCRATCH="${MUT_SCRATCH:-$(mktemp -d /tmp/sonic-census-owner-leg-XXXXXX)}"
OUTER_TIMEOUT="${OUTER_TIMEOUT:-900}"

CENSUS_TEST="tests/unit/services/disk_watchdog/test_census_carriers.py"
STORAGE_REL="daemon/services/disk_watchdog/storage.py"

PASS=0
FAIL=0
FAILED_LEGS=""
SCRATCH_CLEANED=0

_pass() { PASS=$((PASS + 1)); printf 'PASS: %s\n' "$1"; }
_fail() { FAIL=$((FAIL + 1)); FAILED_LEGS="${FAILED_LEGS}\n  - $1"; printf 'FAIL: %s\n' "$1"; }

_cleanup() {
  if [ "$SCRATCH_CLEANED" -eq 0 ]; then
    SCRATCH_CLEANED=1
    rm -rf "$MUT_SCRATCH"
    printf 'REMOVED SCRATCH: %s\n' "$MUT_SCRATCH"
  fi
}
trap _cleanup EXIT

printf '=== sonic_census_owner_leg_mutation_sensitivity_unit_test ===\n'
printf 'WT=%s\n' "$WT"
printf 'PYTHON_BIN=%s\n' "$PYTHON_BIN"
printf 'BASE_SHA=%s\n' "$BASE_SHA"
printf 'MUT_SCRATCH=%s\n' "$MUT_SCRATCH"

if [ ! -d "$WT" ]; then
  printf 'RESULT: FAIL (the tree under test does not exist: %s)\n' "$WT"
  exit 1
fi
if [ ! -x "$PYTHON_BIN" ]; then
  printf 'RESULT: FAIL (PYTHON_BIN is not executable: %s)\n' "$PYTHON_BIN"
  exit 1
fi

# ── the fence: run pytest INSIDE the tree under test, with every fence set ──
# NOTE: no backslash continuations anywhere in this file — a `#` comment
# inside a backslash-continued command SPLITS it and the leg degenerates.
run_pytest() {
  # $1 = root dir, $2 = target path, $3 = output file
  local root="$1"
  local target="$2"
  local out="$3"
  ( cd "$root" && env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u PGDATABASE -u PGUSER -u PGPASSWORD -u PGHOST -u PGPORT -u PG_TEST_DB -u PG_TEST_USER -u PG_TEST_PASSWORD -u DATABASE_URL -u DATABASE_URL_SYNC -u ENSEMBLE_CONFIG -u ENSEMBLE_DATA_DIR -u OPENAI_API_KEY -u PLANE_API_KEY -u PLANE_MCP_API_KEY ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$root" ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d /tmp/sonic-pytest-scratch-XXXXXX)" timeout 300 "$PYTHON_BIN" -m pytest "$target" -q -p no:cacheprovider ) > "$out" 2>&1
  printf '%s' "$?"
}

import_guard() {
  # $1 = root dir, $2 = output file
  ( cd "$1" && env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$1" "$PYTHON_BIN" -c "import daemon,sys; sys.stderr.write('daemon_file=' + daemon.__file__ + chr(10))" ) > "$2" 2>&1
  printf '%s' "$?"
}

# ── the scratch copy: the tree's CODE, never the tree itself ───────────────
# The copy carries NO .git: no git command inside the scratch can touch the
# real worktree registry.
make_scratch() {
  # $1 = destination root
  local dest="$1"
  mkdir -p "$dest"
  cp -a "$WT/daemon" "$dest/daemon"
  cp -a "$WT/tests" "$dest/tests"
  cp -a "$WT/scripts" "$dest/scripts"
  cp -a "$WT/agents" "$dest/agents"
  cp -a "$WT/conftest.py" "$dest/conftest.py"
  cp -a "$WT/config.yaml" "$dest/config.yaml"
  cp -a "$WT/pyproject.toml" "$dest/pyproject.toml"
  rm -rf "$dest/.git"
  find "$dest" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null
  printf '%s' "$?"
}

# ── the mutant applier: an EXACT string replacement, asserted exactly once ──
apply_mutant() {
  # $1 = root, $2 = mutant name, $3 = output file
  ( cd "$1" && "$PYTHON_BIN" - "$STORAGE_REL" "$2" <<'PYEOF'
import hashlib, sys
from pathlib import Path

rel, name = sys.argv[1], sys.argv[2]
target = Path(rel)

MUT = {
    "M1": (
        "                        Instance.last_activity_at.is_not(None),\n"
        "                        Instance.last_activity_at >= owner_cutoff,\n",
        "                        Instance.last_activity_at.is_not(None),\n",
    ),
    "M2": (
        'CENSUS_ENGAGED_INSTANCE_STATES: tuple[str, ...] = (\n'
        '    "running",\n'
        '    "waiting_children",\n'
        '    "idle",\n'
        '    "paused",\n'
        ')',
        'CENSUS_ENGAGED_INSTANCE_STATES: tuple[str, ...] = (\n'
        '    "running",\n'
        '    "waiting_children",\n'
        '    "idle",\n'
        '    "paused",\n'
        '    "waiting",\n'
        '    "queued",\n'
        ')',
    ),
    "M3": (
        'CENSUS_ENGAGED_INSTANCE_STATES: tuple[str, ...] = (\n'
        '    "running",\n'
        '    "waiting_children",\n'
        '    "idle",\n'
        '    "paused",\n'
        ')',
        'CENSUS_ENGAGED_INSTANCE_STATES: tuple[str, ...] = (\n'
        '    "running",\n'
        '    "waiting_children",\n'
        '    "idle",\n'
        ')',
    ),
}

if name not in MUT:
    sys.stderr.write("unknown mutant: %s\n" % name)
    raise SystemExit(2)
needle, replacement = MUT[name]
text = target.read_text()
n = text.count(needle)
if n != 1:
    sys.stderr.write("REFUSE: needle occurs %dx (expected exactly 1)\n" % n)
    raise SystemExit(2)
target.write_text(text.replace(needle, replacement))
sys.stderr.write(
    "applied %s sha256=%s\n"
    % (name, hashlib.sha256(target.read_bytes()).hexdigest())
)
PYEOF
  ) > "$3" 2>&1
  printf '%s' "$?"
}

sha_of() {
  ( cd "$1" && "$PYTHON_BIN" -c "import hashlib,sys; sys.stdout.write(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$STORAGE_REL" )
}

restore_storage() {
  # $1 = scratch root, $2 = source file (the pristine tree's storage.py)
  cp -a "$2" "$1/$STORAGE_REL"
  printf '%s' "$?"
}

# ════════════════════════════════════════════════════════════════════════════
# LEG 1 — POSITIVE CONTROL: the shipped census pins, in-tree and UNMUTATED.
# ════════════════════════════════════════════════════════════════════════════
printf '\n=== LEG 1 — POSITIVE CONTROL (in-tree, unmutated) ===\n'
OUT="$MUT_SCRATCH/leg1.out"
RC=$(run_pytest "$WT" "$CENSUS_TEST" "$OUT")
printf 'LEG1 rc=%s\n' "$RC"
tail -3 "$OUT"

if [ "$RC" != "0" ]; then
  _fail "LEG 1 (positive control) — the shipped census pins are NOT green on the tree under test (rc=$RC)"
elif ! grep -qE '[0-9]+ passed' "$OUT"; then
  _fail "LEG 1 (positive control) — VACUOUS: pytest produced no 'N passed' summary"
elif grep -qE '[0-9]+ failed' "$OUT"; then
  _fail "LEG 1 (positive control) — the shipped census pins are RED on the tree under test"
else
  _pass "LEG 1 (positive control) — the shipped census pins are GREEN on the tree under test"
fi

# the IMPORT GUARD: the tree under test must be the one that answered
OUT="$MUT_SCRATCH/guard.out"
RC=$(import_guard "$WT" "$OUT")
if [ "$RC" != "0" ] || ! grep -q "daemon_file=$WT/daemon/__init__.py" "$OUT"; then
  _fail "IMPORT GUARD — the tree under test did NOT win the import (daemon.__file__ is not under $WT)"
  printf '%s\n' "$(cat "$OUT")"
else
  _pass "IMPORT GUARD — daemon resolved INSIDE the tree under test"
fi

# ════════════════════════════════════════════════════════════════════════════
# LEG 2 — SENSITIVITY: the three owner-leg seams, one at a time.
# ════════════════════════════════════════════════════════════════════════════
printf '\n=== LEG 2 — SENSITIVITY (the counter-mutation matrix) ===\n'

# the acceptance node is the COUNT oracle — it MUST be red under every mutant
ACCEPT_NODE="test_census_count_equals_the_handoff_count_instrument"

mutant_expectations() {
  case "$1" in
    M1) printf '%s' "test_census_stale_engaged_owner_never_counts" ;;
    M2) printf '%s' "test_census_non_engaged_owner_never_counts" ;;
    M3) printf '%s' "test_census_paused_owner_counts_whatever_the_stamp" ;;
  esac
}

for M in M1 M2 M3; do
  printf '\n--- mutant %s (%s) ---\n' "$M" "$(mutant_expectations "$M")"
  SCR="$MUT_SCRATCH/$M"
  RC=$(make_scratch "$SCR")
  if [ "$RC" != "0" ]; then
    _fail "LEG 2 mutant $M — the scratch copy could not be built (rc=$RC)"
    continue
  fi

  OUT="$MUT_SCRATCH/${M}_apply.out"
  RC=$(apply_mutant "$SCR" "$M" "$OUT")
  if [ "$RC" != "0" ]; then
    _fail "LEG 2 mutant $M — the mutant could not be applied (rc=$RC): $(cat "$OUT")"
    continue
  fi
  MUT_SHA=$(sha_of "$SCR")
  PRI_SHA=$(sha_of "$WT")
  if [ "$MUT_SHA" = "$PRI_SHA" ]; then
    _fail "LEG 2 mutant $M — the mutant is BYTE-IDENTICAL to the pristine file: the mutation did not happen"
    continue
  fi

  OUT="$MUT_SCRATCH/${M}_run.out"
  RC=$(run_pytest "$SCR" "$CENSUS_TEST" "$OUT")
  printf 'mutant %s rc=%s\n' "$M" "$RC"
  tail -8 "$OUT"

  RED_COUNT=$(grep -cE '^FAILED ' "$OUT" || true)
  if [ "$RC" = "0" ]; then
    _fail "LEG 2 mutant $M — the mutant STAYS GREEN: the pins are INSENSITIVE to this seam"
    continue
  fi
  if ! grep -q "FAILED $CENSUS_TEST::$ACCEPT_NODE" "$OUT"; then
    _fail "LEG 2 mutant $M — the COUNT-ORACLE node ($ACCEPT_NODE) did NOT go RED: the acceptance test is not re-deriving the COUNT from the carriers"
    continue
  fi
  if ! grep -q "$(mutant_expectations "$M")" "$OUT"; then
    _fail "LEG 2 mutant $M — the seam-specific pins did NOT go RED"
    continue
  fi
  if ! grep -qE 'assert [0-9]+ == [0-9]+' "$OUT"; then
    _fail "LEG 2 mutant $M — the COUNT ORACLE did not fail on a COUNT inequality"
    continue
  fi
  _pass "LEG 2 mutant $M — RED as designed (${RED_COUNT} red nodes; the COUNT oracle red)"

  # revert byte-identically, then re-run GREEN
  OUT="$MUT_SCRATCH/${M}_revert.out"
  RC=$(restore_storage "$SCR" "$WT/$STORAGE_REL")
  REV_SHA=$(sha_of "$SCR")
  if [ "$REV_SHA" != "$PRI_SHA" ]; then
    _fail "LEG 2 mutant $M — the revert is NOT byte-identical (sha256 $REV_SHA != $PRI_SHA)"
    continue
  fi
  OUT="$MUT_SCRATCH/${M}_green.out"
  RC=$(run_pytest "$SCR" "$CENSUS_TEST" "$OUT")
  if [ "$RC" != "0" ] || ! grep -qE '[0-9]+ passed' "$OUT"; then
    _fail "LEG 2 mutant $M — the tree is NOT green again after the byte-identical revert (rc=$RC)"
  else
    _pass "LEG 2 mutant $M — reverted byte-identically (sha256 $REV_SHA) and GREEN again"
  fi
done

# ════════════════════════════════════════════════════════════════════════════
# LEG 3 — PRE-FIX RED: the BASE's storage.py under the HEAD's pins.
# ════════════════════════════════════════════════════════════════════════════
printf '\n=== LEG 3 — PRE-FIX RED (the base storage.py under the HEAD pins) ===\n'
PRE_STORAGE="$MUT_SCRATCH/base_storage.py"
if ! ( cd "$WT" && git show "$BASE_SHA:$STORAGE_REL" ) > "$PRE_STORAGE" 2>/dev/null; then
  printf 'RESULT: FAIL (the base storage.py could not be read from %s)\n' "$BASE_SHA"
  exit 1
fi
if [ ! -s "$PRE_STORAGE" ]; then
  printf 'RESULT: FAIL (the base storage.py is EMPTY — the base object is missing)\n'
  exit 1
fi

SCR="$MUT_SCRATCH/prefix"
RC=$(make_scratch "$SCR")
cp -a "$PRE_STORAGE" "$SCR/$STORAGE_REL"
OUT="$MUT_SCRATCH/prefix_run.out"
RC=$(run_pytest "$SCR" "$CENSUS_TEST" "$OUT")
printf 'PRE-FIX rc=%s\n' "$RC"
tail -8 "$OUT"

if [ "$RC" = "0" ]; then
  _fail "LEG 3 (pre-fix red) — the BASE's storage.py is GREEN under the HEAD's pins: the new pins do not pin the fix"
elif ! grep -qE '^FAILED ' "$OUT"; then
  _fail "LEG 3 (pre-fix red) — VACUOUS: pytest produced no FAILED line"
else
  PRE_RED=$(grep -cE '^FAILED ' "$OUT" || true)
  _pass "LEG 3 (pre-fix red) — the BASE's storage.py turns ${PRE_RED} of the HEAD's pins RED"
fi

# ════════════════════════════════════════════════════════════════════════════
# summary
# ════════════════════════════════════════════════════════════════════════════
printf '\n=== summary ===\n'
printf 'PASS=%s FAIL=%s\n' "$PASS" "$FAIL"
if [ -n "$FAILED_LEGS" ]; then
  printf 'FAILED LEGS:%b\n' "$FAILED_LEGS"
fi

if [ "$FAIL" -eq 0 ]; then
  printf 'RESULT: PASS\n'
  exit 0
fi
printf 'RESULT: FAIL\n'
exit 1
