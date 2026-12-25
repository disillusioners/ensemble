#!/bin/bash
# ============================================================================
# tests/test_install_snapshot_scope.sh — Step-1 SCOPE contract for
# scripts/protection/ensemble-install-snapshot.sh (install-snapshot-scope)
# ============================================================================
#
# What this pack pins (NO hard-coded copy of the exclude or the rsync lines —
# everything is extracted from the SHIPPED script by line-anchored sed, so a
# copy cannot drift):
#
#   §1 STRUCTURE — the shipped script still matches the line-anchored
#      contract: the EXCLUDES=( ... ) array (exactly ONE --exclude arg, the
#      commissioned release-payload glob '/releases/v0.32.*/'), the
#      RETAIN="${RETAIN:-N}" default (N == 7, the Step-1 96 → 7 change), and
#      the if/fi rsync block with BOTH branches referencing "${EXCLUDES[@]}".
#      An EMPTY extraction FAILS LOUDLY (never silently passes).
#
#   §1b RETAIN>=1 GUARD PIN — the shipped script keeps the RETAIN guard
#      (refuses non-integers and integers < 1 BEFORE the flock and BEFORE
#      the prune): removing the guard, or moving it below the lock/prune,
#      goes RED (review fix F6).
#
#   §2 FIXTURE — a small synthetic install tree under ONE mktemp dir:
#      releases/v0.32.100 + releases/v0.32.147 payload dirs, releases/state.json,
#      releases/current → v0.32.147 symlink, releases/journal-history (the
#      RULING-3 residual probe), data/, .env, .agents/shared/.
#
#   §3 BEHAVIOUR — the extracted contract is RUN, not re-typed: the first-
#      snapshot branch (prev="") into snap-1, then the link-dest branch
#      (prev=snap-1) into snap-2. For snap-1, snap-2 AND a restore copy
#      (rsync -aHAX snap-2/ → a second scratch dir):
#        - releases/state.json SURVIVES
#        - releases/current survives as a symlink and is DANGLING (readlink
#          resolves to the expected payload name; the target is absent)
#        - the release payload dirs (releases/v0.32.*) are ABSENT
#        - data/, .env, .agents/shared/ SURVIVE
#        - (RULING-3 residual probe) releases/journal-history SURVIVES — the
#          exclude must NOT be broader than commissioned
#      plus: the link-dest branch HARDLINKS an unchanged file (same inode,
#      link count ≥ 2) — --link-dest is honoured.
#
#   §4 MUTATION SENSITIVITY — the same assertion logic is run against a
#      MUTATED copy of the shipped script with the --exclude line removed;
#      the payload-absent assertions MUST go RED there (a scope test that
#      stays green with the exclude removed is a FAIL). The RED lines are
#      printed as RED-EVIDENCE.
#
# SANDBOX discipline: hermetic pure bash — every fixture lives under ONE
# mktemp dir, NOTHING is written outside it, cleanup on exit. No sudo, no
# systemd, no live install path: the shipped script's own SNAP_ROOT/SRC
# constants are NEVER executed — only the EXCLUDES array and the if/fi rsync
# block are eval'd, with SRC/prev/tmp supplied by this pack.
#
#   bash tests/test_install_snapshot_scope.sh        (or via the pack wrapper)
# ============================================================================

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPT="$REPO_ROOT/scripts/protection/ensemble-install-snapshot.sh"

PASS=0
FAIL=0
FAILED_TESTS=""

_pass() { PASS=$((PASS + 1)); return 0; }

_fail() {
    FAIL=$((FAIL + 1))
    FAILED_TESTS="$FAILED_TESTS
  ✗ $1"
    printf 'FAIL: %s\n' "$1" >&2
    [ $# -gt 1 ] && printf '      expected: %s\n      actual:   %s\n' "$2" "$3" >&2
    return 0
}

assert_eq() {
    local name="$1" expected="$2" actual="$3"
    if [ "$expected" = "$actual" ]; then _pass; else _fail "$name" "$expected" "$actual"; fi
}

assert_contains() {
    local name="$1" needle="$2" haystack="$3"
    case "$haystack" in
        *"$needle"*) _pass ;;
        *) _fail "$name" "contains '$needle'" "$haystack" ;;
    esac
}

section() { printf '\n== %s ==\n' "$1"; }

die_loud() {
    printf 'RESULT: FAIL\n' >&2
    printf 'FAIL LOUD: %s\n' "$1" >&2
    exit 1
}

SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/instsnap-scope.XXXXXX")"
SCRATCH="$(cd "$SCRATCH" && pwd)"
cleanup() { rm -rf "$SCRATCH"; }
trap cleanup EXIT INT TERM

# ─── line-anchored extraction helpers (the contract readers) ────────────────
extract_excludes() { sed -n '/^EXCLUDES=(/,/^)/p' "$1"; }
extract_retain()   { sed -n 's/^RETAIN="\${RETAIN:-\([0-9]\{1,\}\)}".*/\1/p' "$1" | head -n 1; }
extract_rsync()    { sed -n '/^if \[ -n "\$prev" \]; then$/,/^fi$/p' "$1"; }

run_snapshots() {
    # run_snapshots <script-path> <snap-root>
    # Extracts EXCLUDES + the if/fi rsync block from <script-path> (NO
    # hard-coded copy) and runs BOTH branches into <snap-root>/snap-1 (first
    # snapshot, prev="") and <snap-root>/snap-2 (link-dest, prev=snap-1).
    # rc 0 = both snapshots published; rc 2 = extraction empty; rc 1 = rsync failed.
    local script_path="$1" snap_root="$2"
    local excludes block
    excludes="$(extract_excludes "$script_path")"
    [ -n "$excludes" ] || { printf 'FAIL LOUD: EXCLUDES extraction is EMPTY from %s\n' "$script_path" >&2; return 2; }
    block="$(extract_rsync "$script_path")"
    [ -n "$block" ] || { printf 'FAIL LOUD: rsync if/fi extraction is EMPTY from %s\n' "$script_path" >&2; return 2; }
    EXCLUDES=()   # defined even if the extraction leaves it empty (set -u safe)
    if ! eval "$excludes"; then
        printf 'FAIL LOUD: EXCLUDES extraction failed to eval from %s\n' "$script_path" >&2
        return 2
    fi
    SRC="$FIXTURE_TREE"
    prev=""
    tmp="$snap_root/.incoming-first"
    mkdir -p "$tmp"
    if ! eval "$block"; then
        printf 'FAIL LOUD: first-snapshot rsync (else-branch) failed\n' >&2
        return 1
    fi
    mv "$tmp" "$snap_root/snap-1"
    prev="$snap_root/snap-1"
    tmp="$snap_root/.incoming-second"
    mkdir -p "$tmp"
    if ! eval "$block"; then
        printf 'FAIL LOUD: link-dest rsync (then-branch) failed\n' >&2
        return 1
    fi
    mv "$tmp" "$snap_root/snap-2"
    return 0
}

assert_snapshot_scope() {
    # assert_snapshot_scope <snapshot-or-restore-dir> <label>
    # The survival/absence shape EVERY snapshot and restore copy must have.
    local d="$1" label="$2"
    local tgt

    if [ -f "$d/releases/state.json" ]; then _pass
    else _fail "$label: releases/state.json SURVIVES" "present" "missing"; fi

    if [ -L "$d/releases/current" ]; then _pass
    else _fail "$label: releases/current symlink SURVIVES" "symlink" \
        "$(ls -ld "$d/releases/current" 2>/dev/null || echo missing)"; fi

    tgt="$(readlink "$d/releases/current" 2>/dev/null || true)"
    assert_eq "$label: releases/current readlink resolves to the payload name" "v0.32.147" "$tgt"

    if [ ! -e "$d/releases/current" ]; then _pass
    else _fail "$label: releases/current DANGLING (target payload absent)" "dangling" "target exists"; fi

    if [ ! -e "$d/releases/v0.32.100" ]; then _pass
    else _fail "$label: payload dir releases/v0.32.100 ABSENT" "absent" "present"; fi

    if [ ! -e "$d/releases/v0.32.147" ]; then _pass
    else _fail "$label: payload dir releases/v0.32.147 ABSENT" "absent" "present"; fi

    if ls -d "$d"/releases/v0.32.* >/dev/null 2>&1; then
        _fail "$label: NO releases/v0.32.* payload in snapshot" "glob empty" "glob matches"
    else
        _pass
    fi

    if [ -f "$d/data/app.db" ]; then _pass
    else _fail "$label: data/ SURVIVES" "data/app.db present" "missing"; fi

    if [ -f "$d/.env" ]; then _pass
    else _fail "$label: .env SURVIVES" "present" "missing"; fi

    if [ -f "$d/.agents/shared/note.md" ]; then _pass
    else _fail "$label: .agents/shared/ SURVIVES" "present" "missing"; fi

    if [ -f "$d/releases/journal-history/rotated.log" ]; then _pass
    else _fail "$label: RULING-3 residual releases/journal-history SURVIVES (exclude not broader than commissioned)" \
        "present" "missing"; fi
    return 0
}

inode_of() { stat -c '%i' "$1" 2>/dev/null || stat -f '%i' "$1" 2>/dev/null || echo unreadable; }
nlink_of() { stat -c '%h' "$1" 2>/dev/null || stat -f '%l' "$1" 2>/dev/null || echo 0; }

# ─── §1 structure: read the SHIPPED script (line-anchored, no copies) ───────
section "§1 shipped-script contract (line-anchored extraction)"

[ -f "$SCRIPT" ] || die_loud "shipped script missing: $SCRIPT"

EXCL_SRC="$(extract_excludes "$SCRIPT")"
[ -n "$EXCL_SRC" ] || die_loud "EXCLUDES extraction is EMPTY from $SCRIPT — the line-anchored contract broke; refusing to silently pass"
RETAIN_N="$(extract_retain "$SCRIPT")"
[ -n "$RETAIN_N" ] || die_loud "RETAIN default extraction is EMPTY from $SCRIPT — refusing to silently pass"
RSYNC_BLOCK="$(extract_rsync "$SCRIPT")"
[ -n "$RSYNC_BLOCK" ] || die_loud "rsync if/fi extraction is EMPTY from $SCRIPT — refusing to silently pass"

printf '%s\n' "$EXCL_SRC"
printf 'RETAIN default: %s\n' "$RETAIN_N"

EXCLUDES=()
eval "$EXCL_SRC" || die_loud "EXCLUDES extraction failed to eval"

assert_eq "RETAIN default is 7 (Step 1: 96 -> 7)" "7" "$RETAIN_N"
assert_eq "EXCLUDES is the flag+pattern pair (flag and glob are SEPARATE elements)" \
    "2" "${#EXCLUDES[@]}"
assert_eq "EXCLUDES[0] is the --exclude flag" "--exclude" "${EXCLUDES[0]:-}"
assert_eq "EXCLUDES[1] is the commissioned release-payload glob" \
    "/releases/v0.32.*/" "${EXCLUDES[1]:-}"

n_refs="$(printf '%s\n' "$RSYNC_BLOCK" | grep -cF '"${EXCLUDES[@]}"' || true)"
assert_eq "BOTH rsync branches reference \"\${EXCLUDES[@]}\"" "2" "$n_refs"
assert_contains "link-dest branch keeps --link-dest" '--link-dest="$prev"' "$RSYNC_BLOCK"
assert_contains "link-dest branch keeps --delete" '--delete' "$RSYNC_BLOCK"

# ─── §1b RETAIN>=1 guard (structural pin — review fix F6) ───────────────────
# The shipped script must keep the RETAIN guard: it refuses non-integers and
# integers < 1 BEFORE the lock and BEFORE the retention prune (RETAIN=0 would
# delete EVERY snapshot — `head -n -0` prints all lines ⇒ rm -rf of every
# snap-*). A future removal of the guard — or a move of it below the flock or
# the prune — goes RED here.
section "§1b RETAIN>=1 guard pin (structural)"

SCRIPT_TEXT="$(cat "$SCRIPT")"
GUARD_INT_LINE="$(grep -n 'RETAIN must be an integer >= 1' "$SCRIPT" | head -n1 | cut -d: -f1 || true)"
GUARD_MIN_LINE="$(grep -n 'refusing to prune every snapshot' "$SCRIPT" | head -n1 | cut -d: -f1 || true)"
# grep CODE lines only — a comment that quotes the construct (e.g. the guard's
# own `head -n -0` hazard note) must not satisfy the before-lock/prune pin.
LOCK_LINE="$(grep -n 'exec 9>' "$SCRIPT" | grep -v '^[0-9][0-9]*:#' | head -n1 | cut -d: -f1 || true)"
PRUNE_LINE="$(grep -n 'head -n -' "$SCRIPT" | grep -v '^[0-9][0-9]*:#' | head -n1 | cut -d: -f1 || true)"

assert_contains "guard present: non-integer RETAIN refusal" \
    "RETAIN must be an integer >= 1" "$SCRIPT_TEXT"
assert_contains "guard present: RETAIN<1 refusal names the every-snapshot hazard" \
    "refusing to prune every snapshot" "$SCRIPT_TEXT"
assert_contains "guard pattern rejects non-digits (case *[!0-9]* present)" \
    '*[!0-9]*' "$SCRIPT_TEXT"
assert_eq "guard runs BEFORE the flock (removal or move-below-lock = RED)" \
    "before" \
    "$([ -n "$GUARD_INT_LINE" ] && [ -n "$LOCK_LINE" ] && [ "$GUARD_INT_LINE" -lt "$LOCK_LINE" ] && echo before || echo after)"
assert_eq "guard runs BEFORE the retention prune (destructive action is guarded)" \
    "before" \
    "$([ -n "$GUARD_MIN_LINE" ] && [ -n "$PRUNE_LINE" ] && [ "$GUARD_MIN_LINE" -lt "$PRUNE_LINE" ] && echo before || echo after)"

# ─── §2 fixture: synthetic install tree under ONE mktemp dir ────────────────
section "§2 synthetic install tree (hermetic)"

FIXTURE_TREE="$SCRATCH/install-tree"
SNAP_ROOT="$SCRATCH/snapshots"
RESTORE="$SCRATCH/restore-copy"
MUT_SNAP_ROOT="$SCRATCH/mutated-snapshots"

mkdir -p \
    "$FIXTURE_TREE/releases/v0.32.100/payload" \
    "$FIXTURE_TREE/releases/v0.32.147/payload" \
    "$FIXTURE_TREE/releases/journal-history" \
    "$FIXTURE_TREE/data" \
    "$FIXTURE_TREE/.agents/shared" \
    "$FIXTURE_TREE/archives" "$FIXTURE_TREE/docs" "$FIXTURE_TREE/scripts"
printf 'payload-100\n' > "$FIXTURE_TREE/releases/v0.32.100/payload/app.bin"
printf 'payload-147\n' > "$FIXTURE_TREE/releases/v0.32.147/payload/app.bin"
printf '{"snapshot":"fixture-state"}\n' > "$FIXTURE_TREE/releases/state.json"
ln -s v0.32.147 "$FIXTURE_TREE/releases/current"
printf 'rotated journal line\n' > "$FIXTURE_TREE/releases/journal-history/rotated.log"
printf 'db-content\n' > "$FIXTURE_TREE/data/app.db"
printf 'ENSEMBLE_FIXTURE_SECRET=1\n' > "$FIXTURE_TREE/.env"
printf 'shared note\n' > "$FIXTURE_TREE/.agents/shared/note.md"

# ─── §3 run the extracted contract: BOTH branches, shipped script ───────────
section "§3 snapshot both branches (extracted contract, shipped script)"

mkdir -p "$SNAP_ROOT"
if run_snapshots "$SCRIPT" "$SNAP_ROOT"; then
    _pass
else
    die_loud "run_snapshots failed against the shipped script (rc=$?)"
fi

# ─── §4 the survival/absence shape: snap-1 ──────────────────────────────────
section "§4 scope shape — snap-1 (first-snapshot branch)"
assert_snapshot_scope "$SNAP_ROOT/snap-1" "snap-1"

# ─── §5 the survival/absence shape: snap-2 + the --link-dest proof ──────────
section "§5 scope shape — snap-2 (link-dest branch)"
assert_snapshot_scope "$SNAP_ROOT/snap-2" "snap-2"

section "§5b link-dest is honoured (unchanged file hardlinked)"
ino1="$(inode_of "$SNAP_ROOT/snap-1/data/app.db")"
ino2="$(inode_of "$SNAP_ROOT/snap-2/data/app.db")"
nl2="$(nlink_of "$SNAP_ROOT/snap-2/data/app.db")"
assert_eq "snap-2 reuses snap-1's inode for the unchanged file (--link-dest)" "$ino1" "$ino2"
if [ "$nl2" -ge 2 ] 2>/dev/null; then
    _pass
else
    _fail "unchanged file link count >= 2 (hardlinked)" ">=2" "$nl2"
fi

# ─── §6 the survival/absence shape: restore copy ────────────────────────────
section "§6 scope shape — restore copy (rsync -aHAX snap-2/ -> scratch dir)"
mkdir -p "$RESTORE"
rsync -aHAX "$SNAP_ROOT/snap-2/" "$RESTORE/" || die_loud "restore-copy rsync failed"
assert_snapshot_scope "$RESTORE" "restore-copy"

# ─── §7 mutation sensitivity: exclude line removed => assertions go RED ─────
section "§7 mutation sensitivity (same logic, --exclude line removed)"

MUTATED="$SCRATCH/ensemble-install-snapshot.mutated.sh"
sed '/--exclude/d' "$SCRIPT" > "$MUTATED"
mkdir -p "$MUT_SNAP_ROOT"
if run_snapshots "$MUTATED" "$MUT_SNAP_ROOT"; then
    _pass
else
    die_loud "mutated-script run failed to produce snapshots (rc=$?)"
fi

MUT_RED="$( { assert_snapshot_scope "$MUT_SNAP_ROOT/snap-1" "MUTATED-snap-1"; } 2>&1 || true )"
MUT_RED_N="$(printf '%s\n' "$MUT_RED" | grep -c '^FAIL:' || true)"

printf '%s\n' "$MUT_RED" | grep '^FAIL:' | sed 's/^/RED-EVIDENCE: /' || true

assert_contains "mutated run goes RED on payload dir v0.32.100 (the exclude was the only fence)" \
    "FAIL: MUTATED-snap-1: payload dir releases/v0.32.100 ABSENT" "$MUT_RED"
assert_contains "mutated run goes RED on payload dir v0.32.147" \
    "FAIL: MUTATED-snap-1: payload dir releases/v0.32.147 ABSENT" "$MUT_RED"
assert_contains "mutated run goes RED on the dangling releases/current" \
    "FAIL: MUTATED-snap-1: releases/current DANGLING (target payload absent)" "$MUT_RED"
assert_contains "mutated run goes RED on the releases/v0.32.* glob" \
    "FAIL: MUTATED-snap-1: NO releases/v0.32.* payload in snapshot" "$MUT_RED"
if [ "$MUT_RED_N" -ge 4 ] 2>/dev/null; then
    _pass
else
    _fail "mutation produced >= 4 RED assertions (a green mutated run = this pack is blind)" ">=4" "$MUT_RED_N"
fi

# ─── summary ────────────────────────────────────────────────────────────────
printf '\n'
if [ "$FAIL" -eq 0 ]; then
    printf 'install-snapshot scope: PASS (%s assertions)\n' "$PASS"
    printf 'RESULT: PASS\n'
    exit 0
fi
printf 'install-snapshot scope: FAIL — %s failed, %s passed\n' "$FAIL" "$PASS"
printf 'RESULT: FAIL\n'
printf 'failed:%s\n' "$FAILED_TESTS"
exit 1
