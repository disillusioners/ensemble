#!/usr/bin/env bash
# test/packs/satellites_promote_handback_test.sh
#
# Pack:    satellites_promote_handback_test  (group: handback)
# Type:    unit / fence-pack (pure-shell; NO daemon boot, NO DB, NO live acts)
# Limit:   Layer-2 `timeout 240 --kill-after=10` around the inner body; the
#          caller wraps `timeout 300`. rc map: 0 PASS · 1 FAIL · 124 TIMEOUT.
# Scope:   G7 / DD10 — the promote hand-back check (`satellite_handback_check`,
#          scripts/upgrade/lib.sh): the verdict shapes (ok / the named FAILED
#          reasons / the UNDETERMINED host-unresolved verdict) + the named
#          skip rows (manager disabled / check disabled / not armed for env /
#          no targets) + the NON-FATAL exit-code contract + the .env
#          secret-hygiene fence.
# Receipt (counts, tree sha): .agents/tester/RESULTS/2026-12-23-satellites-roll-repair-cycle4.md
#
# ---------------------------------------------------------------- FENCE FACTS
# * NO live acts: promote.sh / stage.sh / restart.sh / rollback.sh are NEVER
#   executed; no daemon boots; no DB access; no live ports. The check under
#   test is exercised by SOURCING scripts/upgrade/lib.sh into this pack shell.
# * The REAL systemctl is NEVER invoked: the check is pointed at an ABSOLUTE
#   stub path (ENSEMBLE_SATELLITES_HANDBACK_SYSTEMCTL) AND the stub dir
#   shadows PATH; the stub TRIPWIRES (exit 99 + a TRIPWIRE log line) on any
#   verb other than `--user show` and on any unit other than the pack's fake
#   unit (`ensemble-satellite-views@handback-pack.service`) — the live unit
#   name is unreachable by construction and the pack asserts the tripwire
#   stayed silent.
# * Ports: ONE scratch port picked from 10000–19999 (asserted free, asserted
#   outside the forbidden set 9850/9851/9852/8088/9797/9799/7979/8079/8080);
#   the fake listener is a scratch python http.server bound to 127.0.0.1 —
#   NEVER a live port. `ss` is the host's real binary (the check's own
#   listener-census path) — read-only usage.
# * Fake HOME (mktemp); INSTALL_DIR = <scratch>/install-<case> (NOT the fake
#   live-install root <fakehome>/agents-ensemble, so the journal splice's
#   live-install refusal never fires); per-variable `env -u` POSTGRES scrub
#   on every child (never `env -u POSTGRES_*` — a silent no-op); both sweep
#   pins exported on the pack and inherited by every child:
#   ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0.
# * The install .env fixture carries a FAKE sentinel secret; the pack asserts
#   the sentinel NEVER appears in the check's output (read-without-printing).
# * Cleanup trap: kills the fake listeners, rm -rf the scratch root (guarded:
#   only the /tmp/satellites_handback_pack_* dir this run created).
# * `set -e` is deliberately NOT used (an unguarded EXIT_CODE=$? would make
#   the RESULT line unreachable on a non-zero rc).
#
# ------------------------------------------------------------ DUAL-LAYER TIMEOUT
#   Layer 2 (this script): the outer shell re-invokes itself under
#     `timeout --kill-after=10 240` (SATHB_INNER=1) and maps 124/137 →
#     "RESULT: TIMEOUT" (exit 124).
#   Layer 1 (caller): wrap this script with `timeout 300`.
#
# Exactly ONE `RESULT: PASS|FAIL|TIMEOUT` line is always printed (the inner
# prints it on any completed run; the outer prints TIMEOUT when the inner was
# killed before it could).
#
# Usage:
#   bash test/packs/satellites_promote_handback_test.sh [--help]
#   timeout 300 bash test/packs/satellites_promote_handback_test.sh

set -u

PACK_NAME="satellites_promote_handback_test"

usage() {
    cat <<'EOF'
Usage: satellites_promote_handback_test.sh [--help]

Runs the SATELLITES promote hand-back check pack (G7 / DD10 of the
roll-silent-exit fix plan): the verdict cases against a stubbed systemctl
and a scratch fake listener, the UNDETERMINED host-unresolved verdict, the
named skip rows, the non-fatal exit-code contract and the .env
secret-hygiene fence.

Environment:
  SATHB_KEEP      keep the scratch dir (default: removed by the cleanup trap).

Timeouts: Layer-2 240s (kill-after 10s); caller should wrap `timeout 300`.
Exit codes: 0 PASS, 1 FAIL, 124 TIMEOUT.
EOF
}

case "${1:-}" in
    --help|-h)
        usage
        exit 0
        ;;
esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)" || {
    echo "RESULT: FAIL"
    echo "reason: cannot resolve repo root from script location"
    exit 1
}

# Fence pins — exported BEFORE the re-exec so every layer and every child
# carries them.
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export ENSEMBLE_RAM_GUARD=0

# ── Layer 2: run the body under `timeout 240` ────────────────────────────────
if [ "${SATHB_INNER:-}" != "1" ]; then
    OUT_RC=0
    SATHB_INNER=1 timeout --kill-after=10 240 bash "$0" "$@" || OUT_RC=$?
    if [ "$OUT_RC" -eq 124 ] || [ "$OUT_RC" -eq 137 ]; then
        echo "RESULT: TIMEOUT"
        exit 124
    fi
    # the inner already printed its single RESULT line — propagate its rc
    exit "$OUT_RC"
fi

# ═══════════════════════════ INNER BODY ══════════════════════════════════════

FAIL=0
PASS_COUNT=0
SCRATCH="$(mktemp -d /tmp/satellites_handback_pack_XXXXXX)" || SCRATCH=""
if [ -z "$SCRATCH" ]; then
    echo "RESULT: FAIL"
    echo "reason: cannot create the scratch root"
    exit 1
fi
LISTENER_PIDS=""
LISTEN_PORT=""

cleanup() {
    if [ -n "$LISTENER_PIDS" ]; then
        # kill our own recorded child pids ONLY (no pattern kill)
        for _p in $LISTENER_PIDS; do
            kill "$_p" 2>/dev/null || true
        done
        wait 2>/dev/null || true
    fi
    if [ -n "$SCRATCH" ] && [ "${SATHB_KEEP:-0}" != "1" ]; then
        case "$SCRATCH" in
            /tmp/satellites_handback_pack_*) rm -rf "$SCRATCH" && echo "[cleanup] scratch removed: $SCRATCH" ;;
            *) echo "[cleanup] SCRATCH ESCAPE-GUARD: '$SCRATCH' not a pack scratch dir — NOT removed" ;;
        esac
    fi
}
trap cleanup EXIT

echo "[$PACK_NAME] scratch=$SCRATCH root=$ROOT"

# ── fences ───────────────────────────────────────────────────────────────────
# Fake HOME: the journal splice's live-install refusal resolves the live root
# from Path.home() — under the fake HOME the pack's INSTALL_DIR
# (<scratch>/install-<case>) is never under it.
HOME="$SCRATCH/home"
export HOME
mkdir -p "$HOME"

# Scrubbed python invoker: per-variable POSTGRES unset (never `env -u
# POSTGRES_*` — a silent no-op), sweep pins are already exported above.
PYSCRUB=(env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT)

# ── scratch port pick: 10000–19999, free, outside the forbidden set ─────────
pick_port() {
    local cand i=0
    while [ "$i" -lt 50 ]; do
        cand="$(( ( ( $$ + i * 7919 + RANDOM ) % 9000 ) + 10500 ))"
        case " $cand " in
            *" 9850 "*|*" 9851 "*|*" 9852 "*|*" 8088 "*|*" 9797 "*|*" 9799 "*|*" 7979 "*|*" 8079 "*|*" 8080 "*)
                i=$((i+1)); continue ;;
        esac
        if [ "$cand" -lt 10000 ] || [ "$cand" -gt 19999 ]; then
            i=$((i+1)); continue
        fi
        if [ "$("${PYSCRUB[@]}" ss -H -ltn 2>/dev/null | awk -v p=":$cand" '$1 == "LISTEN" && $4 ~ p"$" {c++} END {printf "%d", c+0}')" = "0" ]; then
            printf '%s' "$cand"
            return 0
        fi
        i=$((i+1))
    done
    return 1
}
LISTEN_PORT="$(pick_port)" || {
    echo "RESULT: FAIL"
    echo "reason: no free scratch port in 10000-19999"
    exit 1
}
echo "[fence] scratch port: $LISTEN_PORT (10000-19999, free, outside the forbidden set)"

# ── the fake satellite listener (scratch; 200/503 by mode file; reuseport
#    variant for the two-listener case) ──────────────────────────────────────
cat > "$SCRATCH/fake_sat.py" <<'PY'
import sys, socket, http.server, socketserver
port=int(sys.argv[1]); modef=sys.argv[2]
variant = sys.argv[3] if len(sys.argv)>3 else ""
reuse = variant=="reuseport"
wildcard = variant=="wildcard"
bind_host = variant[5:] if variant.startswith("host:") else "127.0.0.1"
class H(http.server.BaseHTTPRequestHandler):
    protocol_version="HTTP/1.0"
    def do_GET(self):
        code=200
        try: code=int(open(modef).read().strip())
        except Exception: pass
        body=b'{"status":"ok","role":"public-surface","enabled":true,"serving":true}'
        self.send_response(code)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self,*a): pass
if wildcard:
    # TWO wildcard sockets on the same port (0.0.0.0:P + [::]:P, v6only=1) —
    # the deterministic two-row shape on every kernel: ss prints BOTH rows.
    # Semantically ONE logical listener, so the collapse must count it as 1.
    import threading
    class Srv4(socketserver.ThreadingTCPServer):
        allow_reuse_address=True
        daemon_threads=True
    class Srv6(socketserver.ThreadingTCPServer):
        address_family=socket.AF_INET6
        allow_reuse_address=True
        daemon_threads=True
        def server_bind(self):
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            super().server_bind()
    s4 = Srv4(("0.0.0.0",port),H)
    s6 = Srv6(("::",port),H)
    threading.Thread(target=s4.serve_forever, daemon=True).start()
    s6.serve_forever()
else:
    class Srv(socketserver.ThreadingTCPServer):
        allow_reuse_address=True
        daemon_threads=True
        def server_bind(self):
            if reuse:
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            super().server_bind()
    Srv((bind_host,port),H).serve_forever()
PY

start_listener() {   # $1 = mode ("200"/"503"), $2 = "" | "reuseport" | "wildcard" | "host:<addr>"
    local mode="$1" variant="${2:-}"
    echo "$mode" > "$SCRATCH/livez_mode"
    "${PYSCRUB[@]}" python3 "$SCRATCH/fake_sat.py" "$LISTEN_PORT" "$SCRATCH/livez_mode" "$variant" &
    LISTENER_PIDS="$LISTENER_PIDS $!"
}

stop_listeners() {
    local _p
    for _p in $LISTENER_PIDS; do
        kill "$_p" 2>/dev/null || true
    done
    LISTENER_PIDS=""
    local waited=0
    while [ "$waited" -lt 20 ]; do
        if [ "$("${PYSCRUB[@]}" ss -H -ltn 2>/dev/null | awk -v p=":$LISTEN_PORT" '$1 == "LISTEN" && $4 ~ p"$" {c++} END {printf "%d", c+0}')" = "0" ]; then
            return 0
        fi
        sleep 0.2; waited=$((waited+1))
    done
    echo "[fence] WARN: scratch port $LISTEN_PORT still shows listeners after cleanup wait"
    return 1
}

# ── the systemctl stub (absolute path; TRIPWIRE on any foreign verb/unit) ────
mkdir -p "$SCRATCH/bin"
FAKE_UNIT="ensemble-satellite-views@handback-pack.service"
cat > "$SCRATCH/bin/systemctl" <<'STUB'
#!/bin/bash
# pack systemctl stub — the ONLY thing the hand-back check may talk to.
# TRIPWIRE: any verb other than `--user show`, or any unit other than the
# pack's fake unit (esp. the live unit) → exit 99 + a TRIPWIRE log line.
LOG="${SATHB_STUB_LOG:?SATHB_STUB_LOG unset}"
printf '%s\n' "$*" >> "$LOG"
case " $* " in
    *" --user "*) : ;;
    *) printf 'TRIPWIRE stub: non-user-bus invocation: %s\n' "$*" >> "$LOG"; exit 99 ;;
esac
case " $* " in
    *" show "*) : ;;
    *) printf 'TRIPWIRE stub: non-show verb: %s\n' "$*" >> "$LOG"; exit 99 ;;
esac
prev=""; unit=""
for a in "$@"; do
    if [ "$prev" = "show" ]; then unit="$a"; break; fi
    prev="$a"
done
allowed="$(cat "${SATHB_STUB_UNIT:?SATHB_STUB_UNIT unset}" 2>/dev/null)"
if [ "$unit" != "$allowed" ]; then
    printf 'TRIPWIRE stub: foreign unit shown: %s\n' "$unit" >> "$LOG"
    exit 99
fi
# `-p Environment` read (the livez bind-host derivation): prints the pack's
# canned Environment line from SATHB_STUB_ENV (empty file ⇒ no line, the
# caller then falls through to the manifest default).
case " $* " in
    *" -p Environment "*)
        if [ -n "${SATHB_STUB_ENV:-}" ] && [ -s "$SATHB_STUB_ENV" ]; then
            printf 'Environment=%s\n' "$(cat "$SATHB_STUB_ENV")"
        fi
        exit 0
        ;;
esac
mode="$(cat "${SATHB_STUB_MODE:?SATHB_STUB_MODE unset}" 2>/dev/null || printf 'unreadable')"
case "$mode" in
    active)     printf 'ActiveState=active\nMainPID=%s\n' "${SATHB_STUB_PID:-4242}" ;;
    inactive)   printf 'ActiveState=inactive\nMainPID=0\n' ;;
    activating) printf 'ActiveState=activating\nMainPID=0\n' ;;
    pid0)       printf 'ActiveState=active\nMainPID=0\n' ;;
    unreadable) exit 1 ;;
    # R2 shape: the FIRST state read is concrete (active), every LATER read is
    # UNREADABLE — deterministic (no timing race), so the deadline verdict has
    # a PRIOR observation to contradict.
    active_once)
        n="$(cat "${SATHB_STUB_ONCE_COUNT:?SATHB_STUB_ONCE_COUNT unset}" 2>/dev/null || printf '0')"
        n=$((n + 1))
        printf '%s' "$n" > "$SATHB_STUB_ONCE_COUNT"
        if [ "$n" -le 1 ]; then
            printf 'ActiveState=active\nMainPID=%s\n' "${SATHB_STUB_PID:-4242}"
        else
            exit 1
        fi
        ;;
    *)          printf 'ActiveState=failed\nMainPID=0\n' ;;
esac
STUB
chmod +x "$SCRATCH/bin/systemctl"
FAKE_UNIT="ensemble-satellite-views@handback-pack.service"
echo active > "$SCRATCH/mode"
echo 200 > "$SCRATCH/livez_mode"
SATHB_STUB_MODE="$SCRATCH/mode"
SATHB_STUB_UNIT="$SCRATCH/unit_allowed"
SATHB_STUB_ONCE_COUNT="$SCRATCH/stub_once_count"
printf '0' > "$SATHB_STUB_ONCE_COUNT"
printf '%s\n' "$FAKE_UNIT" > "$SATHB_STUB_UNIT"
SATHB_STUB_LOG="$SCRATCH/stub.log"
: > "$SATHB_STUB_LOG"
# The unit's Environment line (the livez bind-host derivation, tier 2). The
# default carries the fake listener's own bind (127.0.0.1) so the classic
# cases are unaffected; per-case overrides rewrite the file.
SATHB_STUB_ENV="$SCRATCH/unit_env"
printf 'ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST=127.0.0.1\n' > "$SATHB_STUB_ENV"
export SATHB_STUB_MODE SATHB_STUB_UNIT SATHB_STUB_LOG SATHB_STUB_ENV SATHB_STUB_ONCE_COUNT

# ── the fake /proc tree (the release-of-pid SEAM) ──────────────────────────
# ENSEMBLE_PROC_ROOT points the hand-back's release read at a FAKE proc tree:
# the pack's fake satellite (pid 4242) "runs" releases/<ver>/ensemble-prod.
# The REAL /proc is never read (the pack must not depend on a live pid 4242 —
# and without this seam the release read is not exercisable at all).
FAKE_PROC="$SCRATCH/proc"
FAKE_RELEASE_ROOT="$SCRATCH/releases"
mkdir -p "$FAKE_PROC/4242" "$FAKE_RELEASE_ROOT/v0.32.131" "$FAKE_RELEASE_ROOT/v0.32.114"
printf 'fake-payload-new\n' > "$FAKE_RELEASE_ROOT/v0.32.131/ensemble-prod"
printf 'fake-payload-old\n' > "$FAKE_RELEASE_ROOT/v0.32.114/ensemble-prod"
ln -sf "$FAKE_RELEASE_ROOT/v0.32.131/ensemble-prod" "$FAKE_PROC/4242/exe"

# ── the check's env: exported ONCE here (array-expanded assignment prefixes
#    before a function name are NOT reliable in bash — a quoted `V=x` word is
#    not treated as an assignment — so the pack exports instead). Every
#    invocation of satellite_handback_check in this pack therefore runs with:
#      - the short-wait overrides (pack speed),
#      - the ABSOLUTE stub systemctl path,
#      - the target pinned to the pack's FAKE unit + scratch port (the live
#        default target is never in play; the stub's TRIPWIRE would refuse it
#        anyway).
#    Per-case overrides use the classic direct `VAR=val satellite_handback_check`
#    prefix form (single assignments, no array expansion).
ENSEMBLE_SATELLITES_HANDBACK_WAIT_S=2
ENSEMBLE_SATELLITES_HANDBACK_POLL_S=1
ENSEMBLE_SATELLITES_HANDBACK_LIVEZ_TIMEOUT_S=3
ENSEMBLE_SATELLITES_HANDBACK_SYSTEMCTL="$SCRATCH/bin/systemctl"
ENSEMBLE_SATELLITES_HANDBACK_TARGETS="$FAKE_UNIT|$LISTEN_PORT|/views/livez"
# The W5 env-scope gate: self-env resolves LIVE for the classic cases (the
# manifest's only armed deployment), so the check runs. The env-scope pin
# (caseP3) overrides this to dev inside a subshell.
ENSEMBLE_SELF_ENV=live
# The PROMOTED release the verdict is compared against (the check is
# release-aware: a satellite serving another release is a NAMED FAILED
# verdict, never a release-blind ok). A per-case override unsets it
# (the release-unknown verdict).
ENSEMBLE_SATELLITES_HANDBACK_PROMOTED="v0.32.131"
# The proc-root SEAM for the release read (default /proc — UNCHANGED in
# production; the pack points it at the fake tree).
ENSEMBLE_PROC_ROOT="$FAKE_PROC"
# The TEST-MODE marker (M3): the proc-root seam is honoured ONLY with it — a
# stray ENSEMBLE_PROC_ROOT in production is IGNORED with a loud warn, so a
# redirected read can never fabricate a production verdict.
ENSEMBLE_SATELLITES_HANDBACK_TESTMODE=1
export ENSEMBLE_SATELLITES_HANDBACK_WAIT_S ENSEMBLE_SATELLITES_HANDBACK_POLL_S \
       ENSEMBLE_SATELLITES_HANDBACK_LIVEZ_TIMEOUT_S ENSEMBLE_SATELLITES_HANDBACK_SYSTEMCTL \
       ENSEMBLE_SATELLITES_HANDBACK_TARGETS ENSEMBLE_SELF_ENV \
       ENSEMBLE_SATELLITES_HANDBACK_PROMOTED ENSEMBLE_PROC_ROOT \
       ENSEMBLE_SATELLITES_HANDBACK_TESTMODE

# PATH shadowing (belt-and-braces on top of the absolute SYSTEMCTL override):
PATH="$SCRATCH/bin:$PATH"
export PATH
if [ "$(command -v systemctl)" != "$SCRATCH/bin/systemctl" ]; then
    echo "RESULT: FAIL"
    echo "reason: PATH shadowing failed — systemctl does not resolve to the stub"
    exit 1
fi

# ── source the library under test (INSTALL_DIR set first: journal_path) ──────
# SATELLITES_HANDBACK_LIB lets the mutation pack exercise a MUTATED COPY of
# lib.sh (planted under /tmp, never in-tree); the default is the real file.
# A copied lib resolves the journal splice helper via REPO_ROOT (the copy
# sits outside the repo, so BASH_SOURCE-anchoring misses), so REPO_ROOT is
# exported whenever the lib is a copy — without it every journal append
# silently falls to the bash atomic path and the journal-row assertions
# turn RED for the wrong reason.
HAND_BACK_LIB="${SATELLITES_HANDBACK_LIB:-$ROOT/scripts/upgrade/lib.sh}"
if [ ! -f "$HAND_BACK_LIB" ]; then
    echo "RESULT: FAIL"
    echo "reason: lib under test not found: $HAND_BACK_LIB"
    exit 1
fi
if [ "$HAND_BACK_LIB" != "$ROOT/scripts/upgrade/lib.sh" ]; then
    export REPO_ROOT="$ROOT"
fi
fresh_install() {   # $1 = case tag
    INSTALL_DIR="$SCRATCH/install-$1"
    export INSTALL_DIR
    rm -rf "$INSTALL_DIR"
    mkdir -p "$INSTALL_DIR"
    journal_init || { echo "[fence] journal_init FAILED for $INSTALL_DIR"; FAIL=1; }
}
INSTALL_DIR="$SCRATCH/install-bootstrap"
export INSTALL_DIR
# shellcheck source=scripts/upgrade/lib.sh
. "$HAND_BACK_LIB" >/dev/null 2>&1
if ! command -v satellite_handback_check >/dev/null 2>&1; then
    echo "RESULT: FAIL"
    echo "reason: lib.sh does not define satellite_handback_check"
    exit 1
fi

# ── case harness ─────────────────────────────────────────────────────────────
OUT=""
RC=0
run_check() {   # $1 = case tag (uses fresh INSTALL_DIR; env is exported above)
    fresh_install "$1"
    # the self-env resolver caches per process; a case may have left a value
    # in this shell (case9 runs bare) — reset so each case resolves afresh
    unset _SAT_SELF_ENV_DONE _SAT_SELF_ENV
    OUT="$(satellite_handback_check 2>&1)"
    RC=$?
}

assert_contains() {   # $1 = case tag, $2 = haystack, $3 = needle
    case "$2" in
        *"$3"*)
            PASS_COUNT=$((PASS_COUNT+1))
            echo "[$1] OK: '$3'"
            ;;
        *)
            echo "[$1] FAIL: missing '$3'"
            echo "[$1] ---- output ----"
            printf '%s\n' "$2"
            echo "[$1] ----------------"
            FAIL=1
            ;;
    esac
}

assert_absent() {   # $1 = case tag, $2 = haystack, $3 = needle
    case "$2" in
        *"$3"*)
            echo "[$1] FAIL: FORBIDDEN string present: '$3'"
            FAIL=1
            ;;
        *)
            PASS_COUNT=$((PASS_COUNT+1))
            echo "[$1] OK: absent '$3'"
            ;;
    esac
}

journal_last_detail() {   # $1 = event name; prints the LAST matching detail
    "${PYSCRUB[@]}" python3 - "$INSTALL_DIR/releases/state.json" "$1" <<'PY'
import json, sys
try:
    j = json.load(open(sys.argv[1]))
except Exception:
    print("")
    raise SystemExit(0)
rows = [e for e in j.get("history", []) if e.get("event") == sys.argv[2]]
print(rows[-1].get("detail", "") if rows else "")
PY
}

assert_journal() {   # $1 = case tag, $2 = event, $3 = expected detail prefix
    local got
    got="$(journal_last_detail "$2")"
    case "$got" in
        "$3"*)
            PASS_COUNT=$((PASS_COUNT+1))
            echo "[$1] OK journal [$2]: $got"
            ;;
        *)
            echo "[$1] FAIL journal [$2]: expected prefix '$3' got '$got'"
            FAIL=1
            ;;
    esac
}

echo "=== case 1: active + one listener + 200 => satellite rolled: ok ==="
start_listener 200
sleep 0.5
run_check "case1"
assert_contains "case1" "$OUT" "satellite rolled: ok (unit=$FAKE_UNIT port=$LISTEN_PORT pid=4242"
assert_contains "case1" "$OUT" "release=v0.32.131"
assert_contains "case1" "$OUT" "elapsed="
# P1b (cycle 4): the EFFECTIVE knobs are asserted — the pack's shared budget
# is WAIT_S=2 POLL_S=1; a rejected knob would show the documented default
# (90 / 2) here instead of the pack's values.
assert_contains "case1" "$OUT" "satellite handback: budget wait_s=2s poll_s=1s"
assert_journal "case1" "satellite_rolled" "satellite rolled: ok (unit=$FAKE_UNIT port=$LISTEN_PORT"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[case1] OK: rc=0 (non-fatal contract)"; else echo "[case1] FAIL: rc=$RC (must be 0)"; FAIL=1; fi
stop_listeners || FAIL=1

echo "=== case 1b: dual-stack WILDCARD bind => ONE listener => satellite rolled: ok (F4) ==="
start_listener 200 wildcard
sleep 0.5
RAW_ROWS="$("${PYSCRUB[@]}" ss -H -ltn 2>/dev/null | awk -v p=":$LISTEN_PORT" '$1 == "LISTEN" && substr($4, length($4) - length(p) + 1) == p {c++} END {printf "%d", c+0}')"
echo "[case1b] raw ss rows for the wildcard pair: $RAW_ROWS (2 = the two wildcard rows; the collapse must count it as 1)"
if [ "$RAW_ROWS" -lt 2 ]; then echo "[case1b] FAIL: the two-row wildcard shape was not exercised (raw rows=$RAW_ROWS)"; FAIL=1; fi
run_check "case1b"
assert_contains "case1b" "$OUT" "satellite rolled: ok (unit=$FAKE_UNIT port=$LISTEN_PORT"
assert_journal "case1b" "satellite_rolled" "satellite rolled: ok (unit=$FAKE_UNIT port=$LISTEN_PORT"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[case1b] OK: rc=0 (non-fatal contract)"; else echo "[case1b] FAIL: rc=$RC (must be 0)"; FAIL=1; fi
stop_listeners || FAIL=1

# The release-verdict legs (R1/R2/R3/R4/R5) and the shell-source text pins
# (S1/S2/S3) run at the END of this pack: the R-legs start and stop the
# scratch listener, and a listener killed mid-pack starves a later case of its
# census (the state-undetermined case needs one alive). The ORIGINAL case
# sequence (case 1 … caseP7) therefore runs UNTOUCHED — and is RESTORED
# VERBATIM (2026-12-23: the first relocation cut a line range that swallowed
# case 2's setup, so case 2 never ran and its leftover assertion compared the
# PREVIOUS case's journal against unit-inactive — the same clobber class as
# the F1 test-file overwrite; recovered with `git show 7ba8078fb`).
echo "=== case 2: unit inactive => FAILED unit-inactive ==="
echo inactive > "$SCRATCH/mode"
run_check "case2"
assert_contains "case2" "$OUT" "satellite rolled: FAILED unit-inactive (unit=$FAKE_UNIT port=$LISTEN_PORT"
assert_contains "case2" "$OUT" "last_state=inactive"
assert_journal "case2" "satellite_rolled" "satellite rolled: FAILED unit-inactive (unit=$FAKE_UNIT port=$LISTEN_PORT"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[case2] OK: rc=0 (non-fatal contract)"; else echo "[case2] FAIL: rc=$RC (must be 0)"; FAIL=1; fi

echo "=== case 3: active with MainPID=0 => FAILED no-mainpid ==="
echo pid0 > "$SCRATCH/mode"
run_check "case3"
assert_contains "case3" "$OUT" "satellite rolled: FAILED no-mainpid (unit=$FAKE_UNIT port=$LISTEN_PORT"
assert_contains "case3" "$OUT" "last_state=active"
assert_journal "case3" "satellite_rolled" "satellite rolled: FAILED no-mainpid (unit=$FAKE_UNIT port=$LISTEN_PORT"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[case3] OK: rc=0 (non-fatal contract)"; else echo "[case3] FAIL: rc=$RC (must be 0)"; FAIL=1; fi

echo "=== case 4: two listeners => FAILED listener-count=2 ==="
echo active > "$SCRATCH/mode"
start_listener 200 reuseport
sleep 0.3
start_listener 200 reuseport
sleep 0.5
run_check "case4"
assert_contains "case4" "$OUT" "satellite rolled: FAILED listener-count=2 (unit=$FAKE_UNIT port=$LISTEN_PORT"
assert_journal "case4" "satellite_rolled" "satellite rolled: FAILED listener-count=2 (unit=$FAKE_UNIT port=$LISTEN_PORT"

# Emission site 6 (the deadline verdict) carries the testmode=1 disclosure (B1(ii), 2026-12-23):
# the seam was armed for this target, so its row can never read like a production verdict.
assert_contains "case4" "$(journal_last_detail satellite_rolled)" "testmode=1"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[case4] OK: rc=0 (non-fatal contract)"; else echo "[case4] FAIL: rc=$RC (must be 0)"; FAIL=1; fi
stop_listeners || FAIL=1

echo "=== case 5: listener answering 503 => FAILED livez=503 ==="
start_listener 503
sleep 0.5
run_check "case5"
assert_contains "case5" "$OUT" "satellite rolled: FAILED livez=503 (unit=$FAKE_UNIT port=$LISTEN_PORT"
assert_journal "case5" "satellite_rolled" "satellite rolled: FAILED livez=503 (unit=$FAKE_UNIT port=$LISTEN_PORT"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[case5] OK: rc=0 (non-fatal contract)"; else echo "[case5] FAIL: rc=$RC (must be 0)"; FAIL=1; fi
stop_listeners || FAIL=1

echo "=== case 6: state never readable within the budget => FAILED timeout ==="
echo unreadable > "$SCRATCH/mode"
run_check "case6"
assert_contains "case6" "$OUT" "satellite rolled: FAILED timeout (unit=$FAKE_UNIT port=$LISTEN_PORT"
assert_contains "case6" "$OUT" "waited=2s"
assert_journal "case6" "satellite_rolled" "satellite rolled: FAILED timeout (unit=$FAKE_UNIT port=$LISTEN_PORT"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[case6] OK: rc=0 (non-fatal contract)"; else echo "[case6] FAIL: rc=$RC (must be 0)"; FAIL=1; fi

echo "=== case 7: manager disabled => satellite handback: skipped (manager disabled) ==="
fresh_install "case7"
# .env fixture: the kill switch + a FAKE sentinel secret that must NEVER leak
printf 'ENSEMBLE_SATELLITES_ENSURE=0\nFAKE_SENTINEL_SECRET=pack-sentinel-x9f2\n' > "$INSTALL_DIR/.env"
OUT="$(satellite_handback_check 2>&1)"
RC=$?
assert_contains "case7" "$OUT" "satellite handback: skipped (manager disabled"
assert_absent "case7" "$OUT" "pack-sentinel-x9f2"
assert_absent "case7" "$OUT" "FAKE_SENTINEL_SECRET"
assert_journal "case7" "satellite_handback" "satellite handback: skipped (manager disabled)"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[case7] OK: rc=0"; else echo "[case7] FAIL: rc=$RC (must be 0)"; FAIL=1; fi
# ambient-env precedence: a false token in the AMBIENT env wins over a
# non-false .env value
fresh_install "case7b"
printf 'ENSEMBLE_SATELLITES_ENSURE=1\n' > "$INSTALL_DIR/.env"
OUT="$(ENSEMBLE_SATELLITES_ENSURE=false satellite_handback_check 2>&1)"
assert_contains "case7b" "$OUT" "satellite handback: skipped (manager disabled"
# and a NON-false .env value with no ambient override ⇒ the check RUNS (the
# disabled skip is NOT taken) — active stub + live listener ⇒ ok
fresh_install "case7c"
printf 'ENSEMBLE_SATELLITES_ENSURE=1\n' > "$INSTALL_DIR/.env"
echo active > "$SCRATCH/mode"
start_listener 200
sleep 0.5
OUT="$(satellite_handback_check 2>&1)"
assert_contains "case7c" "$OUT" "satellite rolled: ok"
stop_listeners || FAIL=1

echo "=== case 8: check-disabled escape hatch => skipped (check disabled) ==="
fresh_install "case8"
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_CHECK=0 satellite_handback_check 2>&1)"
assert_contains "case8" "$OUT" "satellite handback: skipped (check disabled"
assert_journal "case8" "satellite_handback" "satellite handback: skipped (check disabled)"

echo "=== case 9: non-fatal exit-code contract (static + dynamic) ==="
# static: promote.sh's call site must be the `|| true` form (exactly once)
HB_CALLS="$(grep -c 'satellite_handback_check || true' "$ROOT/scripts/upgrade/promote.sh")"
if [ "$HB_CALLS" = "1" ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[case9] OK: promote.sh carries 'satellite_handback_check || true' exactly once"; else echo "[case9] FAIL: promote.sh call-site count=$HB_CALLS (expected 1)"; FAIL=1; fi
# dynamic: the FAILED verdict leaves the CALLING shell alive and rc 0 (this is
# a BARE call in the pack shell — a function that exited would kill the pack)
fresh_install "case9"
echo inactive > "$SCRATCH/mode"
satellite_handback_check >/dev/null 2>&1
BARE_RC=$?
if [ "$BARE_RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[case9] OK: bare FAILED call returned 0 and the pack shell survived"; else echo "[case9] FAIL: bare call rc=$BARE_RC"; FAIL=1; fi

echo "=== case 10: malformed target spec => skipped, non-fatal ==="
fresh_install "case10"
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_TARGETS='just-a-unit-name' satellite_handback_check 2>&1)"
assert_contains "case10" "$OUT" "malformed target"
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_TARGETS='u|notaport|/x' satellite_handback_check 2>&1)"
assert_contains "case10" "$OUT" "malformed target"

# ── C1 (host derivation) + W5 (env scope) pins ─────────────────────────────
run_check_reset() {   # $1 = case tag; the caller pre-sets per-case env files
    fresh_install "$1"
    unset _SAT_SELF_ENV_DONE _SAT_SELF_ENV
    OUT="$(satellite_handback_check 2>&1)"
    RC=$?
}

echo "=== caseP1: DERIVED-HOST — the unit Environment host (127.0.0.2) is the livez target: a SPECIFIC bind address, not the default 127.0.0.1 ==="
echo active > "$SCRATCH/mode"
printf 'ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST=127.0.0.2\n' > "$SATHB_STUB_ENV"
start_listener 200 "host:127.0.0.2"
sleep 0.5
run_check_reset "caseP1"
# the listener answers ONLY on 127.0.0.2 — a DIFFERENT address than the
# default 127.0.0.1: a probe at any other address can never be 200, so `ok`
# proves the URL was built from the derived host. (127.0.0.2 IS loopback —
# the mechanism pinned here is "the derived SPECIFIC bind address vs a
# different address", never "non-loopback".)
assert_contains "caseP1" "$OUT" "satellite rolled: ok (unit=$FAKE_UNIT port=$LISTEN_PORT"
assert_journal "caseP1" "satellite_rolled" "satellite rolled: ok (unit=$FAKE_UNIT port=$LISTEN_PORT"
# precedence tier 1: a literal ENSEMBLE_SATELLITES_HANDBACK_HOST wins over the
# unit Environment (same host here, so the verdict stays ok; the stub env is
# retargeted to a dead host to prove tier 1 wins)
printf 'ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST=192.0.2.1\n' > "$SATHB_STUB_ENV"
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_HOST=127.0.0.2 satellite_handback_check 2>&1)"
assert_contains "caseP1" "$OUT" "satellite rolled: ok"
stop_listeners || FAIL=1

echo "=== caseP1c: manifest fallback (tier 3) — no override, no unit Environment, @dev unit => 127.0.0.1 ==="
printf '%s\n' "ensemble-satellite-views@dev.service" > "$SATHB_STUB_UNIT"
: > "$SATHB_STUB_ENV"
start_listener 200
sleep 0.5
fresh_install "caseP1c"
unset _SAT_SELF_ENV_DONE _SAT_SELF_ENV
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_TARGETS="ensemble-satellite-views@dev.service|$LISTEN_PORT|/views/livez" satellite_handback_check 2>&1)"
assert_contains "caseP1c" "$OUT" "satellite rolled: ok (unit=ensemble-satellite-views@dev.service port=$LISTEN_PORT"
stop_listeners || FAIL=1
printf '%s\n' "$FAKE_UNIT" > "$SATHB_STUB_UNIT"
printf 'ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST=127.0.0.1\n' > "$SATHB_STUB_ENV"

echo "=== caseP2: NEGATIVE — specific-bind listener (127.0.0.2) + livez URL forced to a DIFFERENT address (the default 127.0.0.1) => FAILED livez=000, never a false ok ==="
echo active > "$SCRATCH/mode"
start_listener 200 "host:127.0.0.2"
sleep 0.5
fresh_install "caseP2"
unset _SAT_SELF_ENV_DONE _SAT_SELF_ENV
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_TARGETS="$FAKE_UNIT|$LISTEN_PORT|http://127.0.0.1:$LISTEN_PORT/views/livez" satellite_handback_check 2>&1)"
assert_contains "caseP2" "$OUT" "satellite rolled: FAILED livez=000 (unit=$FAKE_UNIT port=$LISTEN_PORT"
assert_absent "caseP2" "$OUT" "satellite rolled: ok"
assert_journal "caseP2" "satellite_rolled" "satellite rolled: FAILED livez=000 (unit=$FAKE_UNIT port=$LISTEN_PORT"
stop_listeners || FAIL=1

echo "=== caseP3: ENV-SCOPE SKIP — self-env=dev => named skip row, no wait, no FAILED ==="
echo inactive > "$SCRATCH/mode"
fresh_install "caseP3"
unset _SAT_SELF_ENV_DONE _SAT_SELF_ENV
P3_START="$(_now_epoch 2>/dev/null || date +%s)"
OUT="$(ENSEMBLE_SELF_ENV=dev satellite_handback_check 2>&1)"
RC=$?
P3_WALL="$(( $(_now_epoch 2>/dev/null || date +%s) - P3_START ))"
assert_contains "caseP3" "$OUT" "satellite handback: skipped (not armed for env=dev)"
assert_absent "caseP3" "$OUT" "FAILED"
assert_journal "caseP3" "satellite_handback" "satellite handback: skipped (not armed for env=dev)"
if [ "$P3_WALL" -lt 5 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseP3] OK: skipped in ${P3_WALL}s (no wait budget burned)"; else echo "[caseP3] FAIL: skip took ${P3_WALL}s (the 2s wait budget was polled)"; FAIL=1; fi
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseP3] OK: rc=0"; else echo "[caseP3] FAIL: rc=$RC"; FAIL=1; fi
echo active > "$SCRATCH/mode"
unset _SAT_SELF_ENV_DONE _SAT_SELF_ENV

echo "=== caseP4: UNRESOLVED bind host => UNDETERMINED verdict, FAIL FAST (no wait budget burned) ==="
# No ENSEMBLE_SATELLITES_HANDBACK_HOST override, no
# ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST in the unit Environment, and no
# manifest row for the unit's @env (sandbox) ⇒ NO bind host resolves at all.
printf '%s\n' "ensemble-satellite-views@sandbox.service" > "$SATHB_STUB_UNIT"
: > "$SATHB_STUB_ENV"
fresh_install "caseP4"
unset _SAT_SELF_ENV_DONE _SAT_SELF_ENV
P4_START="$(_now_epoch 2>/dev/null || date +%s)"
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_TARGETS="ensemble-satellite-views@sandbox.service|$LISTEN_PORT|/views/livez" satellite_handback_check 2>&1)"
RC=$?
P4_WALL="$(( $(_now_epoch 2>/dev/null || date +%s) - P4_START ))"
assert_contains "caseP4" "$OUT" "satellite rolled: UNDETERMINED host-unresolved (unit=ensemble-satellite-views@sandbox.service port=$LISTEN_PORT"
assert_absent "caseP4" "$OUT" "FAILED"
assert_absent "caseP4" "$OUT" "satellite rolled: ok"
assert_journal "caseP4" "satellite_rolled" "satellite rolled: UNDETERMINED host-unresolved (unit=ensemble-satellite-views@sandbox.service port=$LISTEN_PORT"
if [ "$P4_WALL" -lt 5 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseP4] OK: undetermined verdict in ${P4_WALL}s (no wait budget burned)"; else echo "[caseP4] FAIL: took ${P4_WALL}s (the wait budget was polled)"; FAIL=1; fi

# Emission site 1 (host-unresolved) carries the testmode=1 disclosure (B1(ii), 2026-12-23):
# the seam was armed for this target, so its row can never read like a production verdict.
assert_contains "caseP4" "$(journal_last_detail satellite_rolled)" "testmode=1"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseP4] OK: rc=0 (non-fatal contract)"; else echo "[caseP4] FAIL: rc=$RC (must be 0)"; FAIL=1; fi
# restore the pack's default stub shape for the legs that follow
printf '%s\n' "$FAKE_UNIT" > "$SATHB_STUB_UNIT"
printf 'ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST=127.0.0.1\n' > "$SATHB_STUB_ENV"

echo "=== caseP5: EMPTY target spec => named skip row (no targets), no probe, no wait ==="
fresh_install "caseP5"
unset _SAT_SELF_ENV_DONE _SAT_SELF_ENV
P5_START="$(_now_epoch 2>/dev/null || date +%s)"
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_TARGETS=';;' satellite_handback_check 2>&1)"
RC=$?
P5_WALL="$(( $(_now_epoch 2>/dev/null || date +%s) - P5_START ))"
assert_contains "caseP5" "$OUT" "satellite handback: skipped (no targets)"
assert_absent "caseP5" "$OUT" "satellite rolled"
assert_journal "caseP5" "satellite_handback" "satellite handback: skipped (no targets)"
if [ "$P5_WALL" -lt 5 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseP5] OK: skipped in ${P5_WALL}s (no wait budget burned)"; else echo "[caseP5] FAIL: skip took ${P5_WALL}s"; FAIL=1; fi
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseP5] OK: rc=0"; else echo "[caseP5] FAIL: rc=$RC (must be 0)"; FAIL=1; fi

echo "=== caseP6: R2 listener census UNDETERMINABLE (ss+lsof unusable) with the unit ACTIVE => FAILED listener-undetermined (never unit-inactive), rc 0 ==="
fresh_install "caseP6"
unset _SAT_SELF_ENV_DONE _SAT_SELF_ENV
echo active > "$SCRATCH/mode"
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_SS=/nonexistent/ss-r2 \
       ENSEMBLE_SATELLITES_HANDBACK_LSOF=/nonexistent/lsof-r2 \
       satellite_handback_check 2>&1)"
RC=$?
assert_contains "caseP6" "$OUT" "satellite rolled: FAILED listener-undetermined (unit=$FAKE_UNIT port=$LISTEN_PORT"
assert_absent "caseP6" "$OUT" "unit-inactive"
# R2 regression: no stale verdict masquerades as the reason
assert_absent "caseP6" "$OUT" "last_state=active"
assert_journal "caseP6" "satellite_rolled" "satellite rolled: FAILED listener-undetermined (unit=$FAKE_UNIT port=$LISTEN_PORT"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseP6] OK: rc=0 (non-fatal contract)"; else echo "[caseP6] FAIL: rc=$RC (must be 0)"; FAIL=1; fi

echo "=== caseP7: R2 unit-state read UNDETERMINABLE after a concrete read => FAILED state-undetermined (never a stale reason), rc 0 ==="
fresh_install "caseP7"
unset _SAT_SELF_ENV_DONE _SAT_SELF_ENV
# S3 (2026-12-23 cycle 3): caseP7 is SELF-CONTAINED — it must not depend on
# an earlier case's listener state (the latent ordering dependency that made
# this case the certification-flake mechanism: a mid-pack leg that left a
# listener alive flipped this verdict). The case's PREMISE is a PRIOR
# observation of listener-count=0 (the count read happens BEFORE the failing
# state read), so the case OWNS its port state: it stops every listener that
# may be alive (the explicit cleanup) and leaves none behind. A listener left
# UP here would make the check read `ok` (count=1 + livez 200) and the case
# would pass for the WRONG reason — measured, 2026-12-23.
stop_listeners || FAIL=1
# The stub's `active_once` mode answers the FIRST state read concretely
# (active) and every LATER read with "unreadable" ⇒ the deadline verdict has
# a PRIOR observation (listener-count=0) that the failed read must NOT let
# stand as the reason (the stale-reason shape).
echo active_once > "$SCRATCH/mode"
printf '0' > "$SATHB_STUB_ONCE_COUNT"
# The host override keeps the livez stage RESOLVED (an unresolvable host
# would take the earlier UNDETERMINED host-unresolved exit).
# The verdict needs TWO polls: poll 1 records an observation (the listener
# census is 0 with no listener up), poll 2's unit state read is UNREADABLE ⇒
# state-undetermined (the R2 shape: the stale reason must NOT stand). With
# the shared 2 s budget and a 1 s poll interval the SECOND poll is a
# WALL-CLOCK RACE: a slow census read (>1 s under a load spike) pushes poll 2
# past the deadline and the verdict becomes poll 1's `listener-count=0` — the
# certification-flake mechanism (measured 2026-12-23).
# DELIVERED numbers (P1, cycle 4): _numeric_knob accepts decimal INTEGERS
# only — the earlier POLL_S=0.2 was REJECTED and the check silently ran at
# the 2 s default (its ERROR went to stderr, swallowed into $OUT, matching no
# assertion — invisible in a green run). So the case sets INTEGER knobs:
# WAIT_S=8 POLL_S=1 ⇒ poll 2 lands at T_census + 1 s against an 8 s deadline
# ⇒ the verdict holds iff T_census < 7 s. MEASURED on this host: the census
# helper ~40 ms (ss -H -ltn 19–30 ms at load 6.2); the pack's own fence
# tolerates a 4 s read — 7 s covers it with margin. The case costs 8 s (the
# loop runs to its deadline).
# The EFFECTIVE knobs are ASSERTED (P1b): lib.sh states them in its own
# output, so a rejected knob can never again hide inside a green run.
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_HOST=127.0.0.1 ENSEMBLE_SATELLITES_HANDBACK_WAIT_S=8 ENSEMBLE_SATELLITES_HANDBACK_POLL_S=1 satellite_handback_check 2>&1)"
RC=$?
assert_contains "caseP7" "$OUT" "satellite handback: budget wait_s=8s poll_s=1s"
assert_contains "caseP7" "$OUT" "satellite rolled: FAILED state-undetermined (unit=$FAKE_UNIT port=$LISTEN_PORT"
assert_absent "caseP7" "$OUT" "listener-count=0"
assert_absent "caseP7" "$OUT" "unit-inactive"
assert_journal "caseP7" "satellite_rolled" "satellite rolled: FAILED state-undetermined (unit=$FAKE_UNIT port=$LISTEN_PORT"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseP7] OK: rc=0 (non-fatal contract; self-contained listener)"; else echo "[caseP7] FAIL: rc=$RC (must be 0)"; FAIL=1; fi
echo active > "$SCRATCH/mode"
stop_listeners || FAIL=1

# The tripwire + syntax legs run LAST (cycle 4): the S-legs and the R-legs
# follow the original case sequence, and a tripwire that ran BEFORE them
# covered only the earlier cases — a TRIPWIRE line produced by a late leg
# would have gone unseen.

echo "=== case S1: the shell-source text pins (b1) — the release-aware verdict ==="
LIB_TEXT="$(cat "$ROOT/scripts/upgrade/lib.sh")"
case "$LIB_TEXT" in
    *_satellite_handback_release_of_pid*)
        case "$LIB_TEXT" in
            *stale-release*)
                case "$LIB_TEXT" in
                    *'release=$running_release'*)
                        PASS_COUNT=$((PASS_COUNT+1))
                        echo "[caseS1] OK: lib.sh carries the release-aware verdict (the helper, the named verdict, the release in the ok line)"
                        ;;
                    *)
                        echo "[caseS1] FAIL: lib.sh lost the release in the ok line"; FAIL=1
                        ;;
                esac
                ;;
            *)
                echo "[caseS1] FAIL: lib.sh lost the named stale-release verdict"; FAIL=1
                ;;
        esac
        ;;
    *)
        echo "[caseS1] FAIL: lib.sh lost the release-of-pid helper"; FAIL=1
        ;;
esac

echo "=== case S2: the shell-source text pin (b2) — the check precedes lock_release ==="
PROMOTE_TEXT="$(cat "$ROOT/scripts/upgrade/promote.sh")"
i_check="$(printf '%s\n' "$PROMOTE_TEXT" | grep -n 'satellite_handback_check || true' | head -1 | cut -d: -f1)"
i_rel=""
if [ -n "$i_check" ]; then
    i_rel="$(printf '%s\n' "$PROMOTE_TEXT" | tail -n +"$i_check" | grep -n '^    lock_release$' | head -1 | cut -d: -f1)"
fi
if [ -n "$i_check" ] && [ -n "$i_rel" ]; then
    PASS_COUNT=$((PASS_COUNT+1))
    echo "[caseS2] OK: the hand-back check precedes lock_release (the C4 waiver needs the lock HELD)"
else
    echo "[caseS2] FAIL: the hand-back check must precede lock_release (check_line=$i_check release_offset=$i_rel)"; FAIL=1
fi

echo "=== case S3: the ceremony-scoped C4 waiver (f) ==="
S3_OUT="$("${PYSCRUB[@]}" python3 - "$ROOT/scripts/upgrade/journal_splice.py" <<'PY'
import importlib.util, os, sys, tempfile
from pathlib import Path
spec = importlib.util.spec_from_file_location("journal_splice_pack_pin", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
sys.modules["journal_splice_pack_pin"] = mod
spec.loader.exec_module(mod)
with tempfile.TemporaryDirectory() as td:
    releases = Path(td) / "releases"
    releases.mkdir()
    lock = releases / "rollback.lock.d"
    lock.mkdir()
    (lock / "owner").write_text("999999999")   # a DEAD owner pid
    (lock / "run_id").write_text("run-123")
    journal = releases / "state.json"
    journal.write_text("{}")
    os.environ["ENSEMBLE_PIPELINE_RUN_ID"] = "run-123"
    first = mod._pipeline_lock_held(journal)
    os.environ["ENSEMBLE_PIPELINE_RUN_ID"] = "run-other"
    second = mod._pipeline_lock_held(journal)
print("WAIVER_OK" if (first is True and second is False) else f"WAIVER_BAD first={first} second={second}")
PY
)"
case "$S3_OUT" in
    *WAIVER_OK*)
        PASS_COUNT=$((PASS_COUNT+1))
        echo "[caseS3] OK: the waiver accepts this ceremony's run id and refuses a foreign one"
        ;;
    *)
        echo "[caseS3] FAIL: $S3_OUT"; FAIL=1
        ;;
esac

echo "=== case R1: the satellite serves an OLDER release => FAILED stale-release ==="
ln -sf "$FAKE_RELEASE_ROOT/v0.32.114/ensemble-prod" "$FAKE_PROC/4242/exe"
start_listener 200
sleep 0.5
run_check "caseR1"
assert_contains "caseR1" "$OUT" "satellite rolled: FAILED stale-release (running=v0.32.114 promoted=v0.32.131"
assert_journal "caseR1" "satellite_rolled" "satellite rolled: FAILED stale-release (running=v0.32.114 promoted=v0.32.131"

# Emission site 4 (stale-release) carries the testmode=1 disclosure (B1(ii), 2026-12-23):
# the seam was armed for this target, so its row can never read like a production verdict.
assert_contains "caseR1" "$(journal_last_detail satellite_rolled)" "testmode=1"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseR1] OK: rc=0 (non-fatal contract)"; else echo "[caseR1] FAIL: rc=$RC (must be 0)"; FAIL=1; fi
stop_listeners || FAIL=1

echo "=== case R2: the running release cannot be read => UNDETERMINED release-unresolved ==="
rm -f "$FAKE_PROC/4242/exe"
start_listener 200
sleep 0.5
run_check "caseR2"
assert_contains "caseR2" "$OUT" "satellite rolled: UNDETERMINED release-unresolved"
assert_journal "caseR2" "satellite_rolled" "satellite rolled: UNDETERMINED release-unresolved"

# Emission site 3 (release-unresolved) carries the testmode=1 disclosure (B1(ii), 2026-12-23):
# the seam was armed for this target, so its row can never read like a production verdict.
assert_contains "caseR2" "$(journal_last_detail satellite_rolled)" "testmode=1"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseR2] OK: rc=0 (non-fatal contract)"; else echo "[caseR2] FAIL: rc=$RC (must be 0)"; FAIL=1; fi
stop_listeners || FAIL=1

echo "=== case R3: the PROMOTED version is unknown => UNDETERMINED release-unknown ==="
ln -sf "$FAKE_RELEASE_ROOT/v0.32.131/ensemble-prod" "$FAKE_PROC/4242/exe"
start_listener 200
sleep 0.5
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_PROMOTED= satellite_handback_check 2>&1)"
RC=$?
assert_contains "caseR3" "$OUT" "satellite rolled: UNDETERMINED release-unknown"
assert_journal "caseR3" "satellite_rolled" "satellite rolled: UNDETERMINED release-unknown"

# Emission site 2 (release-unknown) carries the testmode=1 disclosure (B1(ii), 2026-12-23):
# the seam was armed for this target, so its row can never read like a production verdict.
assert_contains "caseR3" "$(journal_last_detail satellite_rolled)" "testmode=1"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseR3] OK: rc=0 (non-fatal contract)"; else echo "[caseR3] FAIL: rc=$RC (must be 0)"; FAIL=1; fi
stop_listeners || FAIL=1

echo "=== case R4: the PROMOTED version carries a TRAILING SPACE => trimmed => ok (never a false stale-release) ==="
ln -sf "$FAKE_RELEASE_ROOT/v0.32.131/ensemble-prod" "$FAKE_PROC/4242/exe"
start_listener 200
sleep 0.5
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_PROMOTED='v0.32.131 ' satellite_handback_check 2>&1)"
RC=$?
assert_contains "caseR4" "$OUT" "satellite rolled: ok (unit=$FAKE_UNIT port=$LISTEN_PORT "
assert_contains "caseR4" "$OUT" "release=v0.32.131 elapsed="
assert_absent "caseR4" "$OUT" "stale-release"
assert_journal "caseR4" "satellite_rolled" "satellite rolled: ok (unit=$FAKE_UNIT port=$LISTEN_PORT "
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseR4] OK: rc=0 (the trailing space is trimmed — M4)"; else echo "[caseR4] FAIL: rc=$RC (must be 0)"; FAIL=1; fi
stop_listeners || FAIL=1

echo "=== case R5: the PROMOTED version carries a SUFFIX (not a release name) => UNDETERMINED release-unknown (never a stale-release alarm) ==="
ln -sf "$FAKE_RELEASE_ROOT/v0.32.131/ensemble-prod" "$FAKE_PROC/4242/exe"
start_listener 200
sleep 0.5
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_PROMOTED='v0.32.131-rc1' satellite_handback_check 2>&1)"
RC=$?
assert_contains "caseR5" "$OUT" "satellite rolled: UNDETERMINED release-unknown"
assert_absent "caseR5" "$OUT" "stale-release"
assert_absent "caseR5" "$OUT" "satellite rolled: ok"
assert_journal "caseR5" "satellite_rolled" "satellite rolled: UNDETERMINED release-unknown"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseR5] OK: rc=0 (a suffix is not a release name — release-unknown, M4/S2)"; else echo "[caseR5] FAIL: rc=$RC (must be 0)"; FAIL=1; fi
stop_listeners || FAIL=1

echo "=== case R6: the proc-root SEAM is TEST-ONLY — without the marker the fake tree cannot influence the verdict, and the ignore is LOUD ==="
ln -sf "$FAKE_RELEASE_ROOT/v0.32.131/ensemble-prod" "$FAKE_PROC/4242/exe"
start_listener 200
sleep 0.5
# The marker is NOT 1 ⇒ the seam is ignored: the release read uses /proc, so
# the fake tree (ENSEMBLE_PROC_ROOT) cannot fabricate a verdict, and the
# ignore is announced LOUDLY (cycle 4: the seam's gate was unpinned). The
# announce is asserted in the NARRATIVE LOG: the release read runs in a
# subshell whose stderr the check swallows (`2>/dev/null` — a pre-existing,
# DEFERRED gap), so the warn is invisible in the check's output.
rm -f "$SCRATCH/hb-log-r6"
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_TESTMODE=0 ENSEMBLE_UPGRADE_LOG_FILE="$SCRATCH/hb-log-r6" satellite_handback_check 2>&1)"
RC=$?
R6_LOG="$(cat "$SCRATCH/hb-log-r6" 2>/dev/null || true)"
# The evidence is the check's output PLUS the narrative log: with a log file
# set, _log writes there ONLY (the verdict leaves stdout), so an absence
# checked against stdout alone would be vacuous.
R6_EVIDENCE="$OUT$R6_LOG"
assert_contains "caseR6" "$R6_LOG" "IGNORED — the proc-root seam is TEST-ONLY"
assert_contains "caseR6" "$R6_LOG" "reading /proc"
assert_absent "caseR6" "$R6_EVIDENCE" "release=v0.32.131"
assert_absent "caseR6" "$R6_EVIDENCE" "satellite rolled: ok"
assert_journal "caseR6" "satellite_rolled" "satellite rolled: UNDETERMINED"
# The seam was NOT used here ⇒ the row carries NO testmode disclosure.
assert_absent "caseR6" "$(journal_last_detail satellite_rolled)" "testmode=1"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseR6] OK: rc=0 (the seam ignored without the marker — the fake tree could not influence the verdict)"; else echo "[caseR6] FAIL: rc=$RC (must be 0)"; FAIL=1; fi
stop_listeners || FAIL=1

echo "=== case R7: with the marker the seam IS honoured (the fake tree's release is read) ==="
ln -sf "$FAKE_RELEASE_ROOT/v0.32.131/ensemble-prod" "$FAKE_PROC/4242/exe"
start_listener 200
sleep 0.5
rm -f "$SCRATCH/hb-log-r7"
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_TESTMODE=1 ENSEMBLE_UPGRADE_LOG_FILE="$SCRATCH/hb-log-r7" satellite_handback_check 2>&1)"
RC=$?
R7_LOG="$(cat "$SCRATCH/hb-log-r7" 2>/dev/null || true)"
# The verdict is asserted in the NARRATIVE LOG: with a log file set, _log
# writes there ONLY (the verdict leaves stdout) — and the log is also where
# the seam's own announce lands (the release read runs in a subshell whose
# stderr the check swallows — the pre-existing, DEFERRED `2>/dev/null` gap).
assert_contains "caseR7" "$R7_LOG" "satellite rolled: ok (unit=$FAKE_UNIT port=$LISTEN_PORT "
assert_contains "caseR7" "$R7_LOG" "release=v0.32.131"
assert_contains "caseR7" "$R7_LOG" "TEST MODE — the release read is redirected to ENSEMBLE_PROC_ROOT="
assert_journal "caseR7" "satellite_rolled" "satellite rolled: ok (unit=$FAKE_UNIT port=$LISTEN_PORT "
# The seam WAS used here ⇒ the row carries the testmode=1 disclosure, so
# a redirected read can never be mistaken for a production verdict.
assert_contains "caseR7" "$(journal_last_detail satellite_rolled)" "testmode=1"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseR7] OK: rc=0 (the seam honoured with the marker — the fake tree's release is read)"; else echo "[caseR7] FAIL: rc=$RC (must be 0)"; FAIL=1; fi
stop_listeners || FAIL=1

echo "=== case R9: an UPPERCASE live token (@LIVE) is STILL live => the seam is OFF (fail closed) ==="
cp "$SATHB_STUB_UNIT" "$SCRATCH/unit_allowed.r9.bak"
printf '%s\n' "ensemble-satellite-views@LIVE.service" > "$SATHB_STUB_UNIT"
ln -sf "$FAKE_RELEASE_ROOT/v0.32.131/ensemble-prod" "$FAKE_PROC/4242/exe"
start_listener 200
sleep 0.5
rm -f "$SCRATCH/hb-log-r9"
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_TARGETS="ensemble-satellite-views@LIVE.service|$LISTEN_PORT|/views/livez" ENSEMBLE_SATELLITES_HANDBACK_HOST=127.0.0.1 ENSEMBLE_UPGRADE_LOG_FILE="$SCRATCH/hb-log-r9" satellite_handback_check 2>&1)"
RC=$?
R9_LOG="$(cat "$SCRATCH/hb-log-r9" 2>/dev/null || true)"
assert_contains "caseR9" "$R9_LOG" "the proc-root seam can never arm in a LIVE promote"
# The seam was NOT used ⇒ the fake tree cannot influence the verdict and the row
# carries NO disclosure.
assert_contains "caseR9" "$(journal_last_detail satellite_rolled)" "satellite rolled: UNDETERMINED release-unresolved"
assert_absent "caseR9" "$(journal_last_detail satellite_rolled)" "testmode=1"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseR9] OK: rc=0 (an uppercase live token is still live — the seam stays off)"; else echo "[caseR9] FAIL: rc=$RC (must be 0)"; FAIL=1; fi
stop_listeners || FAIL=1
cp "$SCRATCH/unit_allowed.r9.bak" "$SATHB_STUB_UNIT"

echo "=== case R8: a MALFORMED unit spec (no @<env>.service) => UNRESOLVED => the target is skipped (never a verdict) and the seam FAILS CLOSED ==="
fresh_install "caseR8"
unset _SAT_SELF_ENV_DONE _SAT_SELF_ENV
rm -f "$SCRATCH/hb-log-r8"
OUT="$(ENSEMBLE_SATELLITES_HANDBACK_TARGETS="ensemble-satellite-views.service|$LISTEN_PORT|/views/livez" ENSEMBLE_SATELLITES_HANDBACK_HOST=127.0.0.1 ENSEMBLE_UPGRADE_LOG_FILE="$SCRATCH/hb-log-r8" satellite_handback_check 2>&1)"
RC=$?
R8_LOG="$(cat "$SCRATCH/hb-log-r8" 2>/dev/null || true)"
assert_contains "caseR8" "$R8_LOG" "the unit name carries no @<env>.service token, so the env is unresolved"
# The skip row is written FIRST, then the loop's own "skipped (no targets)" row
# (nothing was parsed) — so the LAST row is not the skip row: assert the skip
# row EXISTS in the journal instead.
R8_SKIP_ROWS="$("${PYSCRUB[@]}" python3 -c 'import json,sys; j=json.load(open(sys.argv[1])); print(sum(1 for e in j.get("history",[]) if e.get("event")=="satellite_handback" and "no @<env>.service token" in e.get("detail","")))' "$INSTALL_DIR/releases/state.json" 2>/dev/null || printf '0')"
if [ "${R8_SKIP_ROWS:-0}" -ge 1 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseR8] OK journal [satellite_handback]: the malformed-spec skip row exists ($R8_SKIP_ROWS)"; else echo "[caseR8] FAIL journal [satellite_handback]: the malformed-spec skip row is missing"; FAIL=1; fi
# A skipped target produces NO verdict row at all — the fresh journal carries none.
assert_absent "caseR8" "$(journal_last_detail satellite_rolled)" "satellite rolled:"
if [ "$RC" -eq 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[caseR8] OK: rc=0 (a malformed spec is skipped, never a verdict; the seam fails closed)"; else echo "[caseR8] FAIL: rc=$RC (must be 0)"; FAIL=1; fi

echo "=== tripwire + syntax legs (LAST — they cover every leg above) ==="
TRIP="$(grep -c 'TRIPWIRE' "$SATHB_STUB_LOG" 2>/dev/null || true)"
if [ "${TRIP:-1}" = "0" ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[tripwire] OK: stub log clean (the real systemctl was never reachable)"; else echo "[tripwire] FAIL: $TRIP TRIPWIRE line(s) in the stub log"; FAIL=1; fi
SHOWS="$(grep -c '^--user show' "$SATHB_STUB_LOG" 2>/dev/null || true)"
if [ "${SHOWS:-0}" -gt 0 ]; then PASS_COUNT=$((PASS_COUNT+1)); echo "[tripwire] OK: stub saw $SHOWS '--user show' invocation(s) only"; else echo "[tripwire] FAIL: stub saw no show calls (check never probed the unit state?)"; FAIL=1; fi
if bash -n "$HAND_BACK_LIB" && bash -n "$ROOT/scripts/upgrade/promote.sh"; then
    PASS_COUNT=$((PASS_COUNT+1)); echo "[syntax] OK: bash -n clean on lib.sh + promote.sh"
else
    echo "[syntax] FAIL: bash -n reported an error"
    FAIL=1
fi

# (cycle 4) the assertion COUNT is ASSERTED, not merely printed: a silently
# skipped or lost case lowers it without failing the pack (the clobber class
# — a cut line range once removed case 2's body and the pack still printed a
# number). 99 = the 97 of cycle 3 + the two effective-knob assertions (case1,
# caseP7). This check adds nothing to the count; it only fails on a mismatch.
EXPECTED_ASSERTIONS=125
if [ "$PASS_COUNT" -eq "$EXPECTED_ASSERTIONS" ]; then
    echo "[count] OK: exactly $PASS_COUNT assertions passed (expected $EXPECTED_ASSERTIONS)"
else
    echo "[count] FAIL: assertions passed=$PASS_COUNT, expected $EXPECTED_ASSERTIONS — a case was skipped or lost"; FAIL=1
fi
echo "[pack] assertions passed: $PASS_COUNT; listeners: $(echo "$LISTENER_PIDS" | wc -w | tr -d ' ')"
if [ "$FAIL" -eq 0 ]; then
    echo "RESULT: PASS"
    exit 0
fi
echo "RESULT: FAIL"
exit 1
