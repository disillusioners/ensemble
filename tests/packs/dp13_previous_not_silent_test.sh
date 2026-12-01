#!/bin/bash
# ============================================================================
# tests/packs/dp13_previous_not_silent_test.sh — SLICE 2b NEW pack
# (upgrade-journal-tearproof plan §5.3 pin 16 — the D-P1.3 PIN)
#
# THE PIN: `journal.previous` is NEVER a silent fallback.  A READABLE
# journal whose `previous` IS set + NO caller target (no --to / VERSION= /
# ROLLBACK_TARGET=) ⇒ rollback.sh exits 78, repoints NOTHING, records NO
# rollback, and the refusal NAMES the D-P1.3 contract.
#
# RED PROOF (the evidence discipline — a pin that cannot fail is not a
# pin): against a MUTANT scratch copy of the pre-2b tree (ae655b635) with
# the `TO_VERSION="$JOURNAL_PREV"` fallback re-added after the drift-notice
# block, this pack goes RED (the mutant silently follows `previous` ⇒ no
# exit-78 and the repoint happens); the UNMUTATED copy of the same tree is GREEN
# (D-P1.3 landed before slice 2b — the pin PINS an existing behaviour, the
# mutant proves the pin has teeth).
#
# Bounded: ONE sandbox rollback invocation (timeout 60) — the whole pack
# is ≤ 120 s by construction (dispatcher item 4: a bounded standalone leg,
# not an extension of the 3400-line test_release_journal.sh).
#
# FENCE (plan §4 G5): FAKE_HOME + the escape guard; a scratch-named
# throwaway install; the live install is NEVER touched.
#
# Run:   timeout 120 env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \
#            -u POSTGRES_HOST -u POSTGRES_PORT -u ENSEMBLE_SELF_ENV \
#            ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
#            bash tests/packs/dp13_previous_not_silent_test.sh
# ============================================================================

set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
. "$REPO_ROOT/tests/upgrade_test_lib.sh"

ROLLBACK="$REPO_ROOT/scripts/upgrade/rollback.sh"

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
assert_eq() {
    local name="$1" expected="$2" actual="$3"
    if [ "$expected" = "$actual" ]; then _pass; else _fail "$name" "$expected" "$actual"; fi
}

setup_fake_home
preflight_guard

DP_FIX="$(mktemp -d "${TMPDIR:-/tmp}/dp13-scratch.XXXXXX")"
_register_fixture "$DP_FIX"
mkdir -p "$DP_FIX/releases"
for v in vPrev vCur; do
    mkdir -p "$DP_FIX/releases/$v"
    printf '{"manifest_version":"1.0.0","binary_version":"%s","rollback_safe":true}\n' "$v" \
        > "$DP_FIX/releases/$v/manifest.json"
done
ln -sfn "releases/vCur" "$DP_FIX/current"
printf 'PORT=19999\nENSEMBLE_UPGRADE_LIVE=1\nENSEMBLE_SELF_ENV=test\nENSEMBLE_SANDBOX_GUARD=1\n' > "$DP_FIX/.env"
# a READABLE journal whose `previous` IS set (the poisoned fallback the
# pin forbids following) — NO caller target is supplied below.
printf '%s\n' \
'{"current":"vCur","previous":"vPrev","in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}' \
    > "$DP_FIX/releases/state.json"

printf '== D-P1.3: journal.previous is never a silent fallback ==\n'
DP_OUT="$(HOME="$DP_FIX" TARGET=sandbox INSTALL_DIR="$DP_FIX" PORT=19999 \
    timeout 60 bash "$ROLLBACK" sandbox 2>&1)"
DP_RC=$?
assert_eq "rollback.sh with NO caller target: exit 78 (the caller MUST supply the target)" "78" "$DP_RC"
case "$DP_OUT" in
    *"no rollback target supplied"*) _pass ;;
    *) _fail "the refusal NAMES the D-P1.3 contract" \
        "*no rollback target supplied*" "$(printf '%s' "$DP_OUT" | tail -3)" ;;
esac
DP_LINK="$(readlink "$DP_FIX/current" 2>/dev/null || true)"
assert_eq "NO repoint happened (current unchanged)" "releases/vCur" "$DP_LINK"
DP_J="$(cat "$DP_FIX/releases/state.json")"
case "$DP_J" in
    *'"event":"rollback"'*) _fail "the journal records NO rollback (never silently followed)" \
        "no rollback event" "a rollback event landed" ;;
    *) _pass ;;
esac
DP_INFLIGHT="$(printf '%s' "$DP_J" | grep -c '"in_flight":{"kind"' || true)"
assert_eq "no open txn was left behind" "0" "$DP_INFLIGHT"

printf '\n== summary ==\n'
printf 'PASS=%s FAIL=%s\n' "$PASS" "$FAIL"
if [ "$FAIL" -gt 0 ]; then
    printf 'FAILED:%s\n' "$FAILED_TESTS"
    exit 1
fi
printf '=== ALL TESTS PASSED ===\n'
exit 0
