#!/bin/bash
# ============================================================================
# tests/packs/journal_write_hardening_unit_test.sh — the WRITE-SIDE
# HARDENING pins for the SHELL lanes (slice 2a: lib.sh journal_write + the
# splice helper's durable write op + journal_warn_loud).
# ============================================================================
# Self-asserting bash (no bats). Throwaway INSTALL_DIR per section
# (mktemp, registry-trapped). No daemon, no network, no live contact.
#
# Run:
#   bash tests/packs/journal_write_hardening_unit_test.sh
#
# Pins (the letters are the slice brief's pin ids):
#   (b-lib)  the short-write/byte-count check on lib.sh's bash atomic
#            fallback path — a short write refuses + the target is
#            byte-identical (STATIC shape pin + a live refusal via a
#            failing-mv shim)
#   (a-lib)  the fsync ordering on the bash fallback path (STATIC order
#            pin: fsync-file BEFORE the rename, fsync-dir AFTER) — the
#            DYNAMIC order pin lives in the python pack
#            (test_upgrade_journal_write_hardening.py, pin (a))
#   (c-lib)  a torn candidate through lib.sh journal_write is REFUSED and
#            the live journal stays byte-identical
#   (h)      journal_warn_loud NEVER exits: under `set -e`, from a
#            function/subshell, the caller SURVIVES and $? is non-zero
#   (j)      the tmp-name uniqueness shape — `$jp.tmp.$$.$BASHPID.$RANDOM`
#            (row 9: `$$` alone collides across subshells)
#   (p-31)   launcher purity is untouched by the shell lane (the P-31 pack
#            itself is run separately; see the launcher pack)
# ============================================================================

set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
. "$REPO_ROOT/tests/upgrade_test_lib.sh"

UPGRADE_DIR="$REPO_ROOT/scripts/upgrade"
HELPER="$UPGRADE_DIR/journal_splice.py"

PASS=0
FAIL=0
FAILED_TESTS=""

_pass() { PASS=$((PASS + 1)); }
_fail() {
    FAIL=$((FAIL + 1))
    FAILED_TESTS="$FAILED_TESTS
  ✗ $1"
    printf 'FAIL: %s\n' "$1" >&2
    [ $# -gt 1 ] && printf '      expected: %s\n      actual:   %s\n' "$2" "$3" >&2
}

section() { printf '\n── %s\n' "$1"; }

# a fenced INSTALL_DIR per section
new_install() {
    local d
    d="$(mktemp -d -t jwh.XXXXXX)" || return 1
    _register_fixture "$d"
    mkdir -p "$d/install/releases"
    INSTALL_DIR="$d/install"
    export INSTALL_DIR
    JP="$INSTALL_DIR/releases/state.json"
}

# ===========================================================================
section "(a-lib) the bash fallback's fsync ORDER (static shape pin)"

line_fsync_file="$(grep -n '"$tmp" fsync-file' "$REPO_ROOT/scripts/upgrade/lib.sh" | head -1 | cut -d: -f1)"
line_mv="$(grep -n 'if ! mv -f "$tmp" "$jp"' "$REPO_ROOT/scripts/upgrade/lib.sh" | head -1 | cut -d: -f1)"
line_fsync_dir="$(grep -n '"$(dirname "$jp")" fsync-dir' "$REPO_ROOT/scripts/upgrade/lib.sh" | head -1 | cut -d: -f1)"
if [ -n "$line_fsync_file" ] && [ -n "$line_mv" ] && [ -n "$line_fsync_dir" ] \
   && [ "$line_fsync_file" -lt "$line_mv" ] && [ "$line_fsync_dir" -gt "$line_mv" ]; then
    _pass
else
    _fail "(a-lib) fsync(tmp) BEFORE the rename and fsync(dir) AFTER it (lib.sh bash fallback)" \
        "fsync-file@<mv and fsync-dir@>mv" "fsync-file@$line_fsync_file mv@$line_mv fsync-dir@$line_fsync_dir"
fi

# ===========================================================================
section "(b-lib) the byte-count (short-write) check on the bash fallback"

grep -q 'SHORT WRITE CHECK MARKER' "$REPO_ROOT/scripts/upgrade/lib.sh" \
    && _fail "(b-lib) marker cleanup" "no marker" "marker found"
grep -q 'short write:' "$REPO_ROOT/scripts/upgrade/lib.sh" && _pass \
    || _fail "(b-lib) the short-write check exists on the bash fallback" \
        "a 'short write:' refusal" "absent"
grep -q 'wc -c < "$tmp"' "$REPO_ROOT/scripts/upgrade/lib.sh" && _pass \
    || _fail "(b-lib) the temp's byte count is measured (wc -c, G14)" \
        "wc -c < \"\$tmp\"" "absent"

# LIVE: a failing `mv` shim makes the write fail AFTER the temp is written
# and BEFORE the rename ⇒ the journal stays byte-identical and the LEFTOVER
# TMP NAME exposes the uniqueness shape (pin (j) behavioral half).
new_install
printf '{"current":null,"previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}\n' > "$JP"
before="$(wc -c < "$JP")"
SHIM="$(mktemp -d -t jwh-shim.XXXXXX)"; _register_fixture "$SHIM"
LINKS="$(mktemp -d -t jwh-links.XXXXXX)"; _register_fixture "$LINKS"
printf '#!/bin/sh\nexit 1\n' > "$SHIM/mv"
chmod +x "$SHIM/mv"
# a restricted PATH with NO python3 ⇒ journal_write takes the BASH ATOMIC
# FALLBACK (the primary path renames inside the python helper, which the
# shim cannot observe).  The fallback needs exactly: mv(shim), wc, tr,
# mkdir, dirname, rm.  The wc shim CAPTURES the releases dir listing at
# the byte-count moment — the only instant the tmp exists (the write
# removes it on the failing rename), which is what exposes its NAME.
CAPTURE="$(mktemp -d -t jwh-cap.XXXXXX)/listing.txt"
_register_fixture "$(dirname "$CAPTURE")"
REAL_WC="$(command -v wc)"
REAL_LS="$(command -v ls)"
cat > "$LINKS/wc" <<WCSHIM
#!/bin/sh
if [ -n "\${JWH_RELEASES:-}" ]; then
    $REAL_LS "\$JWH_RELEASES" > "\$JWH_CAPTURE" 2>/dev/null || true
fi
exec $REAL_WC "\$@"
WCSHIM
chmod +x "$LINKS/wc"
for tool in tr mkdir dirname rm grep ls awk; do
    ln -s "$(command -v "$tool")" "$LINKS/$tool"
done
(
    PATH="$SHIM:$LINKS"
    JWH_RELEASES="$INSTALL_DIR/releases"
    JWH_CAPTURE="$CAPTURE"
    export PATH JWH_RELEASES JWH_CAPTURE
    source_lib="$REPO_ROOT/scripts/upgrade/lib.sh"
    # shellcheck disable=SC1090
    . "$source_lib"
    journal_write '{"current":"v1","previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}'
) >/dev/null 2>&1
rc=$?
after="$(wc -c < "$JP")"
if [ "$rc" -ne 0 ] && [ "$before" = "$after" ]; then
    _pass
else
    _fail "(b-lib/j) a failing rename refuses + the journal stays byte-identical" \
        "rc!=0 and size $before" "rc=$rc size=$after"
fi
leftover="$(grep -o 'state\.json\.tmp\.[0-9]*\.[0-9]*\.[0-9]*' "$CAPTURE" 2>/dev/null | head -1 || true)"
case "$leftover" in
    state.json.tmp.*.*.*)
        _pass
        ;;
    '')
        _fail "(j) the tmp name exposes the uniqueness shape" \
            "state.json.tmp.<pid>.<bashpid>.<random>" "no tmp observed at the byte-count instant (the capture: $(cat "$CAPTURE" 2>/dev/null || echo MISSING))"
        ;;
    *)
        _fail "(j) the leftover tmp name exposes the uniqueness shape" \
            "state.json.tmp.<pid>.<bashpid>.<random> (3 variable parts)" "$leftover"
        ;;
esac
grep -q 'tmp="$jp.tmp.\$\$\.${BASHPID}.${RANDOM}"\|tmp="$jp.tmp.$$.$BASHPID.$RANDOM"' "$REPO_ROOT/scripts/upgrade/lib.sh" \
    && _pass || _fail "(j) the tmp name is \$jp.tmp.\$\$.\$BASHPID.\$RANDOM (row 9)" \
        'tmp="$jp.tmp.$$.$BASHPID.$RANDOM"' "absent"
grep -q 'tmp="$jp.tmp.$$' "$REPO_ROOT/launcher.sh" \
    && _fail "(j-launcher) the OLD \$jp.tmp.\$\$ shape is retired" "no \$jp.tmp.\$\$ alone" "found" \
    || _pass

# ===========================================================================
section "(c-lib) a torn candidate is REFUSED, the journal byte-identical"

new_install
printf '{"current":"v0","previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[{"ts":"2026-12-01T00:00:00Z","event":"sweep","detail":"d"}]}\n' > "$JP"
before="$(wc -c < "$JP")"
# T8 — EOF inside a string: the candidate's last string never closes
torn='{"current":"v1","previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[{"ts":"2026-12-01T00:00:00Z","event":"sweep","detail":"unterminated}'
journal_write "$torn" >/dev/null 2>&1
rc=$?
after="$(wc -c < "$JP")"
if [ "$rc" -ne 0 ] && [ "$before" = "$after" ]; then
    _pass
else
    _fail "(c-lib) the torn candidate is refused + the journal byte-identical" \
        "rc!=0 and size $before" "rc=$rc size=$after"
fi

# ===========================================================================
section "(D2) the bash fallback refuses a structurally dirty candidate"

new_install
printf '{"current":null,"previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}\n' > "$JP"
before="$(wc -c < "$JP")"
# a restricted PATH with NO python3 forces the BASH ATOMIC FALLBACK (the
# only path where the old code renamed with no validation); the candidate
# is UNBALANCED (its history array never closes)
LINKS2="$(mktemp -d -t jwh-links2.XXXXXX)"; _register_fixture "$LINKS2"
for tool in wc tr mkdir dirname rm grep awk mv; do
    ln -s "$(command -v "$tool")" "$LINKS2/$tool"
done
(
    PATH="$LINKS2"
    source_lib="$REPO_ROOT/scripts/upgrade/lib.sh"
    # shellcheck disable=SC1090
    . "$source_lib"
    journal_write '{"current":"v1","previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[{"ts":"2026-12-01T00:00:00Z","event":"sweep","detail":"unbalanced'
) >/dev/null 2>&1
rc=$?
after="$(wc -c < "$JP")"
if [ "$rc" -ne 0 ] && [ "$before" = "$after" ]; then
    _pass
else
    _fail "(D2) the bash fallback refuses an unbalanced candidate (target byte-identical)" \
        "rc!=0 and size $before" "rc=$rc size=$after"
fi
# the control: a CLEAN candidate through the SAME fallback LANDS
(
    PATH="$LINKS2"
    source_lib="$REPO_ROOT/scripts/upgrade/lib.sh"
    # shellcheck disable=SC1090
    . "$source_lib"
    journal_write '{"current":"v2","previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}'
) >/dev/null 2>&1
rc2=$?
nowc="$(grep -o '"current":"[^"]*"' "$JP" | head -1 || true)"
if [ "$rc2" -eq 0 ] && [ "$nowc" = '"current":"v2"' ]; then
    _pass
else
    _fail "(D2 control) a clean candidate through the fallback lands" "rc=0 current=v2" "rc=$rc2 got=$nowc"
fi

# ===========================================================================
section "(h) journal_warn_loud NEVER exits (the N5 contract)"

hl_fix="$(mktemp -d -t jwh-hl.XXXXXX)"; _register_fixture "$hl_fix"
mkdir -p "$hl_fix/install/releases"
printf '{"current":null,"previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}\n' > "$hl_fix/install/releases/state.json"
cat > "$hl_fix/caller.sh" <<EOF
set -e
INSTALL_DIR="$hl_fix/install"
source_lib="$REPO_ROOT/scripts/upgrade/lib.sh"
# shellcheck disable=SC1090
. "\$source_lib"
survived=0
caller_fn() {
    journal_warn_loud "test-divergence" 7 || rc=\$?
    survived=1
}
caller_fn
if [ "\$survived" -eq 1 ] && [ "\${rc:-0}" -eq 7 ]; then
    echo "SURVIVED rc=7"
else
    echo "DID-NOT-SURVIVE survived=\$survived rc=\${rc:-none}"
fi
EOF
hl_out="$(bash "$hl_fix/caller.sh" 2>&1)"
case "$hl_out" in
    *SURVIVED\ rc=7*) _pass ;;
    *) _fail "(h) the caller survives under set -e and \$? is non-zero" \
        "SURVIVED rc=7" "$hl_out" ;;
esac
# the history row landed (best-effort append, never raising)
if grep -q "journal write FAILED (test-divergence)" "$hl_fix/install/releases/state.json" 2>/dev/null; then
    _pass
else
    _fail "(h) the best-effort history entry landed" \
        "a halt row naming the divergence" "absent"
fi
# the default rc is non-zero too
cat > "$hl_fix/caller2.sh" <<EOF
set -e
INSTALL_DIR="$hl_fix/install"
source_lib="$REPO_ROOT/scripts/upgrade/lib.sh"
# shellcheck disable=SC1090
. "\$source_lib"
survived=0
caller_fn() {
    journal_warn_loud "default-rc-check" || rc=\$?
    survived=1
}
caller_fn
if [ "\$survived" -eq 1 ] && [ "\${rc:-0}" -ne 0 ]; then
    echo "SURVIVED nonzero"
else
    echo "DID-NOT-SURVIVE survived=\$survived rc=\${rc:-none}"
fi
EOF
hl_out2="$(bash "$hl_fix/caller2.sh" 2>&1)"
case "$hl_out2" in
    *SURVIVED\ nonzero*) _pass ;;
    *) _fail "(h) the default return is non-zero" "SURVIVED nonzero" "$hl_out2" ;;
esac
# the sibling contrast: journal_fail_loud EXITS (the contract's "contrast
# in one clause" is pinned so the pair cannot silently converge)
grep -B 22 '^journal_warn_loud()' "$REPO_ROOT/scripts/upgrade/lib.sh" | grep -q 'NEVER exits' \
    && _pass || _fail "(h) the contract is stated in the code" \
        "the NEVER-exits contract in the docstring" "absent"

# ===========================================================================
printf '\n═══ %s: %d passed, %d failed ═══\n' "journal_write_hardening (shell lanes)" "$PASS" "$FAIL"
if [ "$FAIL" -ne 0 ]; then
    printf 'failed:%s\n' "$FAILED_TESTS" >&2
    exit 1
fi
exit 0
