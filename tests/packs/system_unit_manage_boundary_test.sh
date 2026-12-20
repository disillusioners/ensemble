#!/usr/bin/env bash
# ============================================================================
# tests/packs/system_unit_manage_boundary_test.sh — the SYSTEM-UNIT manage
# route's SUDO BOUNDARY (review cycle 2, C2-W1/W3/W4/W6).
#
# The route is `sc_manage` / `sc_manage_exec` in scripts/upgrade/lib.sh (plus
# the standalone twin `_adopt_manage` in adopt-unit.sh and the Python twin
# `_python_system_manage_argv`). Cycle 2 found the boundary pinned by GREP
# only: no behavioural test of the refusal classes, of the `sudo -n` argv, of
# the lane-marker gate, or of the binary guard. This pack pins it
# BEHAVIOURALLY and HERMETICALLY.
#
# ZERO HOST CONTACT. The bash-tool live-pattern guard blocks behavioural runs
# of the manage helper against the live host (expected). So:
#   * `sudo` is a SHELL FUNCTION in every leg (it records its argv and returns
#     0 — no real sudo is ever executed), EXCEPT the exec-path leg: bash
#     cannot `exec` a function, so that leg gets a REAL executable `sudo`
#     stub in its own PATH dir (records argv, rc 0 — still no real sudo);
#   * `mktemp` is a SHELL FUNCTION (returns /dev/null — no /tmp churn);
#   * the DIRECT legs point SYSTEMCTL_BIN at /bin/echo (a real binary that
#     just prints its argv), and the EXEC leg points it at a throwaway
#     `sleep` stub under a registered fixture dir;
#   * no live unit name is ever passed to the host: every unit in this pack is
#     a NON-LIVE fixture name (ensemble-smbfixture.service,
#     ensemble-smbtimer.timer, ensemble-smbfixture-run-1.service,
#     ensemble-slow.service), and no real systemctl process is spawned (a
#     stubbed sudo is the only escalation path; the DIRECT legs run /bin/echo
#     or a registered fixture stub — never a host client);
#   * W3 (review cycle 3, HOST-SAFETY): tripwire FUNCTIONS `sudo()` and
#     `systemctl()` (log to TRIPWIRE_LOG, rc 97) are defined in the `nosudo`
#     legs AND `systemctl()` is defined in the DEFAULT `fn` mode too
#     (defense-in-depth: `fn` was the one mode with no `systemctl` tripwire).
#     Today the marked lane refuses with rc 70 BEFORE any client runs — the
#     tripwires exist so a REGRESSION in that path forks a logged no-op
#     instead of a REAL `systemctl stop ensemble-…` as uid 1000. Every
#     `nosudo` leg asserts the tripwire log is EMPTY, and the escalated `fn`
#     legs do too (nothing may fall through to a direct function call).
#
# Legs:
#   B1  marker absent + non-root ⇒ DIRECT argv (no sudo)
#   B2  marker present + non-root + host systemctl ⇒ `sudo -n <proven
#       systemctl> <verb> <unit>` EXACTLY (C2-W3 + the C3 exact-path fold)
#   B3  refusal classes (extra unit, leading option, non-family unit, '/' in
#       the unit, empty verb, glob/non-ASCII unit charset) ⇒ rc 64 + message,
#       NOTHING executed
#   B4  binary guard: a non-host SYSTEMCTL_BIN never escalates even with the
#       marker present (C2-W3)
#   B5  `sc_manage_exec` under `_run_bounded` DIES with the budget (C2-W4):
#       rc 124 and no surviving client; and it refuses a top-level call
#   B5B `sc_manage_exec` in the MARKED lane escalates the PROVEN path exactly
#       (`sudo -n <proven> <verb> <fixture>`, R5)
#   B6  the marked lane with NO sudo fails CLOSED (rc 70) for the host binary
#       — proven by an EMPTY tripwire log (no direct fork reached a client)
#   B7  a shadowing `systemctl` FUNCTION + a PATH stub never escalate to the
#       real host client (C3-W1: the identity proof is file-based, never the
#       function-name string equality `command -v` would answer)
#   B8  the escalated sudo client is the PROVEN ABSOLUTE PATH, not the bare
#       name sudo would re-resolve via secure_path (C3 exact-path fold)
#
# Run:   timeout 120 bash tests/packs/system_unit_manage_boundary_test.sh
# ============================================================================
set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LIBSH="$REPO_ROOT/scripts/upgrade/lib.sh"

. "$REPO_ROOT/tests/upgrade_test_lib.sh"

PASS=0
FAIL=0
FAILED_TESTS=""
_pass() { PASS=$(( PASS + 1 )); }
_fail() {
    FAIL=$(( FAIL + 1 ))
    FAILED_TESTS="$FAILED_TESTS
  ✗ $1"
    printf 'FAIL: %s\n' "$1" >&2
    [ $# -gt 1 ] && printf '      expected: %s\n      actual:   %s\n' "$2" "$3" >&2
    return 0
}
assert_eq() {
    local name="$1" expected="$2" actual="$3"
    if [ "$expected" = "$actual" ]; then _pass "$name"; else _fail "$name" "$expected" "$actual"; fi
}
assert_contains() {
    local name="$1" needle="$2" haystack="$3"
    case "$haystack" in
        *"$needle"*) _pass ;;
        *) _fail "$name" "contains '$needle'" "$haystack" ;;
    esac
}
assert_not_contains() {
    local name="$1" needle="$2" haystack="$3"
    case "$haystack" in
        *"$needle"*) _fail "$name" "absent '$needle'" "$haystack" ;;
        *) _pass ;;
    esac
}
assert_empty() {
    local name="$1" actual="$2"
    if [ -z "$actual" ]; then _pass; else _fail "$name" "empty" "$actual"; fi
}
section() { printf '\n== %s ==\n' "$1"; }

# ── fences (house rules) ────────────────────────────────────────────────────
if [ "${POSTGRES_DB:-}" = "ensemble_prod" ]; then
    echo "FENCE ABORT: ambient POSTGRES_DB=ensemble_prod (prod-poisoned env; scrub per-variable and re-run)" >&2
    exit 78
fi
setup_fake_home
preflight_guard

WORK="$(mktemp -d -t smb-fix.XXXXXX)"; _register_fixture "$WORK"
SUDO_LOG="$WORK/sudo.log"
SM_LOG="$WORK/sm.log"
TRIPWIRE_LOG="$WORK/tripwire.log"
: > "$SUDO_LOG"
: > "$SM_LOG"
: > "$TRIPWIRE_LOG"

# The slow client for the budget leg (a real executable: exec needs one).
SLOW="$WORK/slow-client"
cat > "$SLOW" <<'STUB'
#!/bin/bash
printf '%s\n' "$$" > "$SLOW_PIDFILE"
sleep 20
STUB
chmod +x "$SLOW"
SLOW_PIDFILE="$WORK/slow.pid"

# A PATH stub named `systemctl` for the W1 leg (B7).  With a shadowing FUNCTION
# ALSO present, `command -v systemctl` answers the FUNCTION (the old shape:
# bogus host proof ⇒ escalate the BARE name ⇒ a real root systemctl), while
# `type -P systemctl` answers THIS file (the new shape: not the host binary ⇒
# no escalation).  Lives OUTSIDE $WORK's root so only legs that opt in via the
# run_sm <extra-path> parameter see it.
POISON="$WORK/poison-path"
mkdir -p "$POISON"
cat > "$POISON/systemctl" <<'STUB'
#!/bin/bash
printf 'stub-systemctl %s\n' "$*"
exit 0
STUB
chmod +x "$POISON/systemctl"

# R5: a REAL `sudo` executable for the exec-path leg (bash cannot `exec` a
# shell function).  Records its argv and returns 0 — no real sudo runs.  Lives
# in its own dir, opt-in via run_sm's extra-path, so no other leg sees it.
EXECBIN="$WORK/execbin"
mkdir -p "$EXECBIN"
cat > "$EXECBIN/sudo" <<'STUB'
#!/bin/bash
printf '%s\n' "$*" >> "$SUDO_LOG"
exit 0
STUB
chmod +x "$EXECBIN/sudo"

# The absolute host client the guard PROVES and escalates (lib.sh runs
# `type -P systemctl` through the caller's PATH and passes THAT path to sudo —
# the cheap fold — so the exact-argv pins below stay host-portable: /usr/bin on
# usrmerge hosts, /bin on old split-/usr hosts).
PRISTINE_SYSTEMCTL="$(PATH="$WORK:$PATH" type -P systemctl 2>/dev/null)"
[ -n "$PRISTINE_SYSTEMCTL" ] || PRISTINE_SYSTEMCTL="systemctl"

# run_sm <systemctl-bin> <marker 0|1> <setup> [mode] — run a snippet in a child
# bash with lib.sh sourced and everything it could escalate to stubbed as
# SHELL FUNCTIONS (zero host contact).
#   mode="fn"     (default) `sudo` is a recording function; `mktemp` → /dev/null;
#                 `systemctl` is a TRIPWIRE function (defense-in-depth so a
#                 regression that forks the bare name is logged, never real)
#   mode="nosudo" NO sudo at all: `command -v sudo` is shadowed to fail while
#                 every other `command` answer stays real (the host client still
#                 resolves); `sudo`/`systemctl` are TRIPWIRE functions (W3)
#   mode="fnpoison" `sudo` records; a shadowing `systemctl` FUNCTION is the
#                 tripwire (W1 — a direct call must hit it, never a host binary)
#   mode="execsudo" `sc_manage_exec` EXECs its client, and bash cannot `exec` a
#                 shell function (rc 127), so this mode provides NO sudo
#                 function: the `sudo` that answers `command -v` and is exec'd
#                 is the REAL executable stub in the extra PATH dir. A
#                 `systemctl` tripwire is still defined.
# extra-path (5th arg) prefixes PATH for the leg (the W1 PATH-stub leg and the
#             R5 exec leg only).
run_sm() {
    local scbin="$1" marker="$2" setup="$3" mode="${4:-fn}" extra="${5:-}"
    : > "$SUDO_LOG"
    : > "$SM_LOG"
    : > "$TRIPWIRE_LOG"
    PATH="${extra:+$extra:}$WORK:$PATH" bash -c '
        export INSTALL_DIR="'"$WORK"'"
        export UP_TARGET=sandbox
        export SYSTEMCTL_BIN="'"$scbin"'"
        export ENSEMBLE_SYSTEM_MANAGE_VIA_SUDO="'"$marker"'"
        export SUDO_LOG="'"$SUDO_LOG"'"
        export SM_LOG="'"$SM_LOG"'"
        export TRIPWIRE_LOG="'"$TRIPWIRE_LOG"'"
        export SLOW_PIDFILE="'"$SLOW_PIDFILE"'"
        # ── the stubs: SHELL FUNCTIONS (a function shadows the host binary;
        # `command -v` still finds it, which is exactly what the helper probes).
        mktemp() { printf "%s" "/dev/null"; }
        _tripwire() {
            printf "%s %s\n" "$1" "${*:2}" >> "'"$TRIPWIRE_LOG"'"
            return 97
        }
        if [ "'"$mode"'" = "nosudo" ]; then
            # "no sudo on this host" — WITHOUT hiding systemctl: only the
            # exact `command -v sudo` probe is refused.
            command() {
                if [ "${1:-}" = "-v" ] && [ "${2:-}" = "sudo" ]; then return 1; fi
                builtin command "$@"
            }
            # W3 (review cycle 3, HOST-SAFETY) — tripwires.  If the rc-70
            # fail-closed path regressed, the manage route would fall through
            # to a DIRECT invocation of the bare client.  These functions
            # intercept that fork: they log and fail (rc 97) so the pack can
            # never fork a REAL host sudo/systemctl.  Asserted EMPTY below.
            sudo() { _tripwire sudo "$@"; }
            systemctl() { _tripwire systemctl "$@"; }
        elif [ "'"$mode"'" = "fnpoison" ]; then
            sudo() { printf "%s\n" "$*" >> "'"$SUDO_LOG"'"; return 0; }
            systemctl() { _tripwire systemctl "$@"; }
        elif [ "'"$mode"'" = "execsudo" ]; then
            # R5: `sc_manage_exec` `exec`s its client; bash cannot `exec` a
            # shell function (rc 127), so the sudo this mode relies on is the
            # REAL executable stub in the extra PATH dir — `command -v sudo`
            # finds it and `exec sudo …` runs it. It records argv, rc 0.
            systemctl() { _tripwire systemctl "$@"; }
        else
            sudo() { printf "%s\n" "$*" >> "'"$SUDO_LOG"'"; return 0; }
            # W3 defense-in-depth: `fn` was the one mode with NO systemctl
            # tripwire. A regression in the escalation gate that fell through
            # to a DIRECT bare-name call now hits this logged no-op (rc 97)
            # instead of the real host client.
            systemctl() { _tripwire systemctl "$@"; }
        fi
        . "'"$LIBSH"'" >/dev/null 2>&1
        '"$setup"'
    ' 2>&1
}

# ── B1 — marker absent ⇒ DIRECT (no sudo) ──────────────────────────────────
section "B1 — marker absent + non-root ⇒ direct argv, no escalation"
B1_OUT="$(run_sm /bin/echo 0 'sc_manage stop ensemble-smbfixture.service; echo "rc=$?"')"
assert_contains "B1 the direct client received the argv" "stop ensemble-smbfixture.service" "$B1_OUT"
assert_contains "B1 rc is the client's rc" "rc=0" "$B1_OUT"
assert_empty "B1 sudo was NEVER called" "$(cat "$SUDO_LOG" 2>/dev/null)"

# ── B2 — marker present + host client ⇒ `sudo -n <proven systemctl> <v> <u>` ─
section "B2 — marker present + host systemctl ⇒ sudo -n argv EXACTLY"
B2_OUT="$(run_sm systemctl 1 'sc_manage stop ensemble-smbfixture.service; echo "rc=$?"')"
assert_eq "B2 the sudo argv is exactly 'sudo -n <proven systemctl> stop <unit>'" \
    "-n $PRISTINE_SYSTEMCTL stop ensemble-smbfixture.service" "$(cat "$SUDO_LOG" 2>/dev/null)"
assert_contains "B2 the call succeeded" "rc=0" "$B2_OUT"
assert_empty "B2 nothing fell through to a direct systemctl (tripwire empty)" \
    "$(cat "$TRIPWIRE_LOG" 2>/dev/null)"

B2B_OUT="$(run_sm systemctl 1 'sc_manage reset-failed ensemble-smbfixture-run-1.service; echo "rc=$?"')"
assert_eq "B2 reset-failed rides the same exact argv" \
    "-n $PRISTINE_SYSTEMCTL reset-failed ensemble-smbfixture-run-1.service" "$(cat "$SUDO_LOG" 2>/dev/null)"

B2C_OUT="$(run_sm systemctl 1 'sc_manage start ensemble-smbtimer.timer; echo "rc=$?"')"
assert_eq "B2 a timer is inside the family (watchdog re-arm path)" \
    "-n $PRISTINE_SYSTEMCTL start ensemble-smbtimer.timer" "$(cat "$SUDO_LOG" 2>/dev/null)"

# ── B3 — the refusal classes: rc 64, message, NOTHING executed ─────────────
section "B3 — refusal classes (rc 64 + message, zero execution)"

_refusal_leg() {
    local name="$1" setup="$2" expect_msg="$3"
    local out
    out="$(run_sm /bin/echo 1 "$setup")"
    assert_contains "$name — rc is 64" "rc=64" "$out"
    assert_contains "$name — the reason is stated" "$expect_msg" "$out"
    assert_empty "$name — NOTHING was executed (no sudo)" "$(cat "$SUDO_LOG" 2>/dev/null)"
    case "$out" in
        *"stop ensemble-smbfixture.service"*|*"kill ensemble-"*)
            _fail "$name — a direct invocation leaked through" "no client argv" "$out" ;;
    esac
}

_refusal_leg "B3a extra unit (stop other.service ensemble-smbfixture.service)" \
    'sc_manage stop other.service ensemble-smbfixture.service; echo "rc=$?"' \
    "takes exactly ONE unit"
_refusal_leg "B3b leading option (stop --host=root@h ensemble-smbfixture.service)" \
    'sc_manage stop --host=root@h ensemble-smbfixture.service; echo "rc=$?"' \
    "option '--host=root@h' is not accepted"
_refusal_leg "B3c non-family unit (stop other.service)" \
    'sc_manage stop other.service; echo "rc=$?"' \
    "outside the ensemble-*.service|ensemble-*.timer family"
_refusal_leg "B3d path in the unit (stop /etc/ensemble-smbfixture.service)" \
    'sc_manage stop /etc/ensemble-smbfixture.service; echo "rc=$?"' \
    "must be a bare unit name"
_refusal_leg "B3e traversal in the unit (stop ensemble-../x.service)" \
    'sc_manage stop ensemble-../x.service; echo "rc=$?"' \
    "must be a bare unit name"
_refusal_leg "B3f no unit at all" \
    'sc_manage stop; echo "rc=$?"' \
    "needs exactly one unit"
_refusal_leg "B3g non-allowlisted verb (restart — C2-W2 trimmed it)" \
    'sc_manage restart ensemble-smbfixture.service; echo "rc=$?"' \
    "verb 'restart' is not allowlisted"
# C3-W2 — the unit is the case SUBJECT, so a VALUE carrying glob metacharacters
# passes the family glob and systemctl would expand it across loaded units.
# Pin the charset: every one of these is rc 64 with ZERO execution.
_refusal_leg "B3h glob star in the unit (stop ensemble-*.service)" \
    'sc_manage stop "ensemble-*.service"; echo "rc=$?"' \
    "outside the allowed charset"
_refusal_leg "B3i glob bracket in the unit (stop ensemble-[a-z].service)" \
    'sc_manage stop "ensemble-[a-z].service"; echo "rc=$?"' \
    "outside the allowed charset"
_refusal_leg "B3j non-ASCII in the unit (stop ensemble-café.service)" \
    'sc_manage stop "ensemble-café.service"; echo "rc=$?"' \
    "outside the allowed charset"

# ── B4 — the binary guard: a non-host client NEVER escalates ───────────────
section "B4 — non-host SYSTEMCTL_BIN never escalates (C2-W3)"
B4_OUT="$(run_sm /bin/echo 1 'sc_manage stop ensemble-smbfixture.service; echo "rc=$?"')"
assert_contains "B4 the stub ran DIRECT" "stop ensemble-smbfixture.service" "$B4_OUT"
assert_empty "B4 the stub was NEVER escalated" "$(cat "$SUDO_LOG" 2>/dev/null)"

# ── B5 — sc_manage_exec: the budget kill reaches the client (C2-W4) ────────
section "B5 — sc_manage_exec under _run_bounded dies with the budget"
B5_TOP="$(run_sm /bin/echo 0 'sc_manage_exec stop ensemble-smbfixture.service; echo "rc=$?"')"
assert_contains "B5 a TOP-LEVEL exec is refused (it would replace the script)" "rc=64" "$B5_TOP"
assert_contains "B5 the top-level refusal says why" "must run in a child shell" "$B5_TOP"

rm -f "$SLOW_PIDFILE"
B5_OUT="$(run_sm "$SLOW" 0 '_run_bounded 1 -- sc_manage_exec stop ensemble-slow.service; echo "rc=$?"')"
assert_contains "B5 the bounded exec shape times out" "rc=124" "$B5_OUT"
B5_PID="$(cat "$SLOW_PIDFILE" 2>/dev/null)"
if [ -n "$B5_PID" ] && kill -0 "$B5_PID" 2>/dev/null; then
    _fail "B5 the wrapped client DIED with the budget" "client gone" "pid $B5_PID still alive"
    kill -KILL "$B5_PID" 2>/dev/null || true
else
    _pass
fi

# ── B5B — sc_manage_exec in the MARKED lane: the escalated argv ────────────
section "B5B — sc_manage_exec (marked lane) runs 'sudo -n <proven> <verb> <unit>'"
# R5 (review cycle 3): B5 exercises sc_manage_exec only through the marker-0
# echo/stub path; nothing pinned the `sudo -n <proven path>` argv that the
# exec route builds.  `execsudo` mode supplies a REAL `sudo` executable stub
# (exec cannot run a shell function) — hermetic, records argv, rc 0.
B5B_OUT="$(run_sm systemctl 1 '_run_bounded 5 -- sc_manage_exec stop ensemble-smbfixture.service; echo "rc=$?"' execsudo "$EXECBIN")"
assert_eq "B5B the exec route escalates the PROVEN path + verb + fixture" \
    "-n $PRISTINE_SYSTEMCTL stop ensemble-smbfixture.service" "$(cat "$SUDO_LOG" 2>/dev/null)"
assert_contains "B5B the bounded exec succeeded" "rc=0" "$B5B_OUT"
assert_empty "B5B nothing fell through to a direct systemctl (tripwire empty)" \
    "$(cat "$TRIPWIRE_LOG" 2>/dev/null)"

# ── B6 — the marked lane with no sudo FAILS CLOSED (rc 70) ─────────────────
section "B6 — marked lane + no sudo ⇒ fail closed for the host client"
B6_OUT="$(run_sm systemctl 1 'sc_manage stop ensemble-smbfixture.service; echo "rc=$?"' nosudo)"
assert_contains "B6 the marked lane with no sudo refuses (rc 70)" "rc=70" "$B6_OUT"
assert_contains "B6 the refusal names the cure" "sudo is NOT available" "$B6_OUT"
assert_empty "B6 nothing was executed" "$(cat "$SUDO_LOG" 2>/dev/null)"
# W3 (review cycle 3, HOST-SAFETY): the tripwires must NEVER fire — an empty
# log proves the rc-70 REFUSAL produced the answer (no direct fork reached a
# real host sudo/systemctl).  This is the regression tripwire.
assert_empty "B6 the tripwire log is EMPTY (rc-70 refusal, no host client)" "$(cat "$TRIPWIRE_LOG" 2>/dev/null)"

B6B_OUT="$(run_sm /bin/echo 1 'sc_manage stop ensemble-smbfixture.service; echo "rc=$?"' nosudo)"
assert_contains "B6b a STUB client still runs direct without sudo (the seam)" \
    "stop ensemble-smbfixture.service" "$B6B_OUT"
assert_contains "B6b and it succeeds" "rc=0" "$B6B_OUT"
assert_empty "B6b the tripwire log is EMPTY (the stub ran, not a host client)" "$(cat "$TRIPWIRE_LOG" 2>/dev/null)"

# ── B7 — a shadowing `systemctl` function must not hijack the identity proof ─
section "B7 — exported systemctl() function + PATH stub ⇒ NEVER escalates (C3-W1)"
# PATH carries a STUB file named `systemctl` AND the child defines a FUNCTION
# named `systemctl`.  `command -v` answers the FUNCTION (old guard: both sides
# collapse to "$PWD/systemctl" ⇒ bogus host proof ⇒ escalate the BARE name to
# the real host binary).  The fixed guard resolves via `type -P` (the STUB
# file) and proves against the host by REGULAR FILE — so this is NOT the host
# client and MUST run direct (where the caller's own function answers).
B7_OUT="$(run_sm systemctl 1 'sc_manage stop ensemble-smbfixture.service; echo "rc=$?"' fnpoison "$POISON")"
assert_empty "B7 a function + PATH stub never escalates (no real host client)" "$(cat "$SUDO_LOG" 2>/dev/null)"
assert_contains "B7 the direct call hit the caller's own function (rc 97)" "rc=97" "$B7_OUT"
assert_contains "B7 the tripwire recorded the direct function call" \
    "systemctl stop ensemble-smbfixture.service" "$(cat "$TRIPWIRE_LOG" 2>/dev/null)"

# ── B8 — the escalated client is the PROVEN absolute file, never the name ───
section "B8 — sudo runs the proven absolute path, not the bare name (C3 cheap)"
# A shadowing FUNCTION is present and the client IS the host binary.  The guard
# proves the FILE; the cheap fold then escalates THAT path rather than the bare
# name sudo would re-resolve through secure_path.  The function is never called
# (proof is file-based, and sudo cannot run a shell function anyway).
B8_OUT="$(run_sm systemctl 1 'sc_manage stop ensemble-smbfixture.service; echo "rc=$?"' fnpoison)"
assert_eq "B8 sudo ran the proven path, not the bare name" \
    "-n $PRISTINE_SYSTEMCTL stop ensemble-smbfixture.service" "$(cat "$SUDO_LOG" 2>/dev/null)"
assert_empty "B8 the shadowing function was NEVER called (proof is file-based)" "$(cat "$TRIPWIRE_LOG" 2>/dev/null)"

# ── summary ─────────────────────────────────────────────────────────────────
printf '\n== summary ==\n'
printf 'PASS=%d FAIL=%d\n' "$PASS" "$FAIL"
if [ -n "$FAILED_TESTS" ]; then
    printf 'FAILED TESTS:%s\n' "$FAILED_TESTS"
fi
[ "$FAIL" -eq 0 ] || exit 1
exit 0
