#!/bin/bash
# ============================================================================
# tests/test_rollback_vehicle_direction.sh — promote-rollback-accounting
# (Emperor 2026-12-25: "First, fix problem on the rollback count of promote.
# Also increase rollback limit to 12 per 24h") — the shell-vehicle module.
# ============================================================================
# Portable plain-bash tests (no bats): self-asserting, exits nonzero on any
# failure. Run:  bash tests/test_rollback_vehicle_direction.sh
#
#   (a) lib.sh _release_direction matrix (forward / backward / unknown)
#   (b) lib.sh _provenance_build: every key always present; argv verbatim
#       (a token with a space and a quote); ENV-DUMP FENCE (an exported
#       sentinel must NOT appear — the block captures named fields only);
#       manifest-missing → the <unavailable: manifest field missing> token;
#       required-field failure (a PATH stub whose `id` exits 1) → rc 1 and
#       EMPTY stdout
#   (c) END-TO-END on a throwaway sandbox install (TARGET=sandbox,
#       INSTALL_DIR=<sbx>, PORT=<free port>, a stub daemon + stub
#       stop-ensemble.sh — NO systemctl, NO live paths): a FORWARD flip
#       (--to a NEWER release) → history event `promote` with the forward
#       detail, NO event `rollback`, rollback_window_count UNCHANGED (24h
#       AND window_start), no `halt`, current/previous moved, the row's
#       provenance (argv verbatim, direction forward, binary_sha_match true);
#       then a TRUE rollback (--to the older release) → event `rollback`,
#       count +1, provenance direction backward
#   (d) MUTATION LEG on a scratch copy OUTSIDE the worktree
#       (/home/nea/.ens-scratch/pra/mut-shell): the classifier is mutated to
#       always print `backward` → the forward-flip assertion MUST go RED;
#       the RED line is printed verbatim (MUTATION-RED: …)
#   (e) EXPIRY BY CONSTRUCTION: window_start 25h old → count reads 0;
#       {"24h":12, now} → promote_entry_check refuses reason=cap exit 78
#       naming 12/24h; {"24h":11, now} → no cap refusal
#   (f) journal_mark_operator_attested: stamps the 4 fields + the embedded
#       provenance on an open in_flight; refuses (rc 1, journal byte-
#       identical) when in_flight is null; never downgrades a prior
#       f2_verified_closed:true
#
# Fixture pattern: tests/test_release_journal.sh — a FAKE_REPO with the real
# scripts copied (lib.sh, rollback.sh, journal_splice.py, journal_read.py) +
# stub payloads, `git init` + tag, mktemp under TMPDIR, HOME overridden
# (F1 fake-HOME fence). The stub daemon's argv carries <install>/launcher.sh
# so the REAL ownership ladder classifies it as the install's own process.
# ============================================================================

set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$REPO_ROOT/tests/upgrade_test_lib.sh"
UPGRADE_DIR="$REPO_ROOT/scripts/upgrade"
LIBSH="$UPGRADE_DIR/lib.sh"

PASS=0
FAIL=0
FAILED_TESTS=""

_pass() { PASS=$((PASS + 1)); }
_fail() {
    FAIL=$((FAIL + 1))
    FAILED_TESTS="$FAILED_TESTS
  ✗ $1"
    printf 'FAIL: %s\n' "$1" >&2
    [ $# -gt 2 ] && printf '      expected: %s\n      actual:   %s\n' "$2" "$3" >&2
}
assert_eq() {
    local name="$1" expected="$2" actual="$3"
    if [ "$expected" = "$actual" ]; then _pass; else _fail "$name" "$expected" "$actual"; fi
}
section() { printf '\n== %s ==\n' "$1"; }

# ─── fixture: throwaway repo (real scripts, stub payloads, git-tagged) ──────
FIXTURE="$(mktemp -d "${TMPDIR:-/tmp}/pra-rvd.XXXXXX")"
FIXTURE="$(cd "$FIXTURE" && pwd)"
_register_fixture "$FIXTURE"
FAKE_REPO="$FIXTURE/repo"
FAKE_HOME="$FIXTURE/home"
export HOME="$FAKE_HOME"            # F1 fake-HOME fence — never the real home
PRA_STUB_STATE="$FIXTURE"           # the stub daemon self-terminates when this vanishes
mkdir -p "$FAKE_REPO/scripts/upgrade" "$FAKE_HOME"

cp "$UPGRADE_DIR/lib.sh"        "$FAKE_REPO/scripts/upgrade/lib.sh"
cp "$UPGRADE_DIR/rollback.sh"   "$FAKE_REPO/scripts/upgrade/rollback.sh"
cp "$UPGRADE_DIR/journal_splice.py" "$FAKE_REPO/scripts/upgrade/journal_splice.py"
cp "$UPGRADE_DIR/journal_read.py"   "$FAKE_REPO/scripts/upgrade/journal_read.py"

# STUB stop-ensemble.sh — the sibling one level up of scripts/upgrade/ (the
# W4 single source of truth lib.sh probes for). Stops = TERM the LISTEN
# holder of $PORT whose cmdline names the fixture INSTALL_DIR. NEVER
# systemctl, never a foreign holder.
cat > "$FAKE_REPO/scripts/stop-ensemble.sh" <<'STOPEOF'
#!/bin/bash
# STUB (tests/test_rollback_vehicle_direction.sh fixture) — stop = TERM the
# fixture-owned LISTEN holder on $2 (PORT) whose cmdline names $1 (INSTALL_DIR).
set -u
install_dir="$1"; port="$2"
for pid in $(lsof -ti TCP:"$port" -sTCP:LISTEN 2>/dev/null); do
    if tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -qF -- "$install_dir/"; then
        kill -TERM "$pid" 2>/dev/null || true
    fi
done
exit 0
STOPEOF
chmod +x "$FAKE_REPO/scripts/stop-ensemble.sh"

# STUB daemon — serves the CURRENT release's manifest version on /livez +
# /readyz; argv[2] carries <install>/launcher.sh (ownership tier 1a anchor);
# self-terminates when the fixture state dir vanishes or after a hard cap.
STUB_DAEMON="$FIXTURE/pra-stub-daemon.py"
cat > "$STUB_DAEMON" <<'PYSTUB'
#!/usr/bin/env python3
"""Fixture daemon emulator (rollback_vehicle_direction suite ONLY)."""
import http.server, json, os, sys, threading, time
port = int(sys.argv[1]); install = sys.argv[2]; state = sys.argv[4]  # argv[3] = <install>/launcher.sh ownership anchor
def _version():
    try:
        cur = os.path.basename(os.readlink(os.path.join(install, "current")))
        with open(os.path.join(install, "releases", cur, "manifest.json")) as fh:
            m = json.load(fh)
        v = m.get("binary_version") or m.get("version") or "unknown"
        return v[1:] if v.startswith("v") else v
    except Exception:
        return "unknown"
VER = _version()
class H(http.server.BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.path == "/livez":
            self._send(200, {"status": "alive", "uptime_seconds": 1, "version": VER})
        elif self.path == "/readyz":
            self._send(200, {"status": "ready", "reasons": []})
        else:
            self._send(404, {})
    def log_message(self, *a):
        pass
http.server.HTTPServer.allow_reuse_address = True
srv = http.server.HTTPServer(("127.0.0.1", port), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
deadline = time.monotonic() + 300
while time.monotonic() < deadline:
    if not os.path.isdir(state):
        break
    time.sleep(1)
srv.shutdown()
PYSTUB

printf '__pycache__/\n*.py[cod]\n' > "$FAKE_REPO/.gitignore"
git -C "$FAKE_REPO" init -q
git -C "$FAKE_REPO" add -A 2>/dev/null
git -C "$FAKE_REPO" -c user.email=t@t -c user.name=t commit -qm fixture >/dev/null 2>&1
git -C "$FAKE_REPO" tag v1.0.0 2>/dev/null
FIXTURE_HEAD="$(git -C "$FAKE_REPO" rev-parse HEAD)"

# ─── helpers ───────────────────────────────────────────────────────────────
# _pra_free_port — an ephemeral free port (bound to port 0, released).
_pra_free_port() {
    python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])'
}

# _pra_make_sandbox <sbx> <port> — a throwaway install dir with two staged
# releases (serve mode: rollback_safe true, manifest binary_sha256 /
# launcher_sha256 matching the stub files), current → v1.0.0, PORT in .env.
_pra_make_sandbox() {
    local sbx="$1" port="$2" v bs ls
    mkdir -p "$sbx/releases/v1.0.0" "$sbx/releases/v2.0.0" "$sbx/data"
    printf 'PORT=%s\n' "$port" > "$sbx/.env"
    for v in v1.0.0 v2.0.0; do
        printf '#!/bin/bash\n# stub binary %s (fixture)\nexit 78\n' "$v" > "$sbx/releases/$v/ensemble-prod"
        chmod +x "$sbx/releases/$v/ensemble-prod"
        # STUB launcher — the restart hand-back runs `nohup ./launcher.sh` from
        # the install dir; this one execs the fixture daemon (argv anchored on
        # <install>/launcher.sh so the REAL ownership ladder owns it).
        printf '#!/bin/bash\n# STUB launcher %s (fixture)\nset -u\nDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"\nPORT="${PORT:-$(sed -n "s/^PORT=//p" "$DIR/.env" | head -1)}"\nexec python3 "%s" "$PORT" "$DIR" "$DIR/launcher.sh" "%s"\n' \
            "$v" "$STUB_DAEMON" "$PRA_STUB_STATE" > "$sbx/releases/$v/launcher.sh"
        chmod +x "$sbx/releases/$v/launcher.sh"
        bs="$(shasum -a 256 "$sbx/releases/$v/ensemble-prod" | awk '{print $1}')"
        ls="$(shasum -a 256 "$sbx/releases/$v/launcher.sh" | awk '{print $1}')"
        local ver="${v#v}"
        printf '{"version":"%s","binary_version":"%s","rollback_safe":true,"binary_sha256":"%s","launcher_sha256":"%s"}\n' \
            "$v" "$ver" "$bs" "$ls" > "$sbx/releases/$v/manifest.json"
    done
    ln -sfn releases/v1.0.0 "$sbx/current"
}

# _pra_seed_journal <sbx> <current> <previous-json> <count> <window_start>
_pra_seed_journal() {
    printf '{"current":"%s","previous":%s,"in_flight":null,"rollback_window_count":{"24h":%s,"window_start":"%s"},"cooldown_until":null,"quarantined":[],"history":[]}\n' \
        "$2" "$3" "$4" "$5" > "$1/releases/state.json"
}

# _pra_start_daemon <sbx> <port> — start the "serving" stub for the current
# release and wait for the listener.
PRA_DAEMON_PIDS=""
_pra_start_daemon() {
    local sbx="$1" port="$2" i
    nohup python3 "$STUB_DAEMON" "$port" "$sbx" "$sbx/launcher.sh" "$PRA_STUB_STATE" >/dev/null 2>&1 &
    PRA_DAEMON_PIDS="$PRA_DAEMON_PIDS $!"
    for i in 1 2 3 4 5 6 7 8 9 10 11 12; do
        if curl -sS --max-time 2 "http://localhost:$port/livez" >/dev/null 2>&1; then return 0; fi
        sleep 1
    done
    return 1
}

# _pra_kill_stub <port> <sbx> — TERM only a LISTEN holder whose cmdline names
# the fixture install dir (never a foreign listener).
_pra_kill_stub() {
    local port="$1" sbx="$2" pid
    for pid in $(lsof -ti TCP:"$port" -sTCP:LISTEN 2>/dev/null); do
        if tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -qF -- "$sbx/"; then
            kill -TERM "$pid" 2>/dev/null || true
        fi
    done
}

_pra_cleanup() {
    local pid
    for pid in ${PRA_DAEMON_PIDS:-}; do kill -TERM "$pid" 2>/dev/null || true; done
    _cleanup_fixtures
}
trap _pra_cleanup EXIT

# _pra_run_rollback <repo> <sbx> <port> <to-ver> — the vehicle, sandbox lane.
# Captured through a FILE, never a `$( )` pipe: lib.sh's nohup hand-back
# (`( cd … && nohup ./launcher.sh … & )`) leaves a background bash in
# do_wait for the launched daemon's lifetime, and that bash INHERITS the
# caller's stdout — a pipe capture would block until the daemon exits.
PRA_RUN_OUT=""
PRA_RUN_SEQ=0
_pra_run_rollback() {
    PRA_RUN_SEQ=$((PRA_RUN_SEQ + 1))
    local outf="$FIXTURE/run.$PRA_RUN_SEQ.out"
    HOME="$FAKE_HOME" \
    ENSEMBLE_SUPERVISION=script \
    ENSEMBLE_RAM_GUARD=0 \
    ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
    TARGET=sandbox INSTALL_DIR="$2" PORT="$3" LIVEZ_BUDGET_S=30 READYZ_BUDGET_S=30 \
        bash "$1/scripts/upgrade/rollback.sh" sandbox --to "$4" > "$outf" 2>&1
    local rc=$?
    PRA_RUN_OUT="$(cat "$outf")"
    return "$rc"
}

# _pra_j <state.json> <python-expr over d> — JSON read for assertions.
_pra_j() {
    python3 - "$1" "$2" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
v = eval(sys.argv[2])
print(json.dumps(v) if isinstance(v, (list, dict, bool, type(None))) else v)
PY
}
_pra_js() {  # [-|json-string] <python-expr over d> — parse a JSON STRING (stdin when "-")
    local blob="$1"; shift
    [ "$blob" = "-" ] && blob="$(cat)"
    PRA_JSON_BLOB="$blob" python3 -c '
import json, os, sys
d = json.loads(os.environ["PRA_JSON_BLOB"])
v = eval(sys.argv[1])
print(json.dumps(v) if isinstance(v, (list, dict, bool, type(None))) else v)
' "$1"
}
_pra_serving_version() {  # <port>
    curl -sS --max-time 3 "http://localhost:$1/livez" 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin).get("version"))' 2>/dev/null
}
NOW_ISO="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
ISO_RE='^[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]Z$'

# ═══ (a) _release_direction matrix ══════════════════════════════════════════
section "(a) lib.sh _release_direction — the classification matrix"
dir_of() {  # <target> <displaced>
    ( export INSTALL_DIR="$FIXTURE/dirlib"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; _release_direction "$1" "$2" ) 2>/dev/null
}
assert_eq "a1 v0.32.147 over v0.32.145 → forward"  "forward"  "$(dir_of v0.32.147 v0.32.145)"
assert_eq "a2 swapped → backward"                  "backward" "$(dir_of v0.32.145 v0.32.147)"
assert_eq "a3 equal → unknown (same version is not a flip)" "unknown" "$(dir_of v0.32.147 v0.32.147)"
assert_eq "a4 v6 vs v5 → unknown (not release-shaped)"       "unknown" "$(dir_of v6 v5)"
assert_eq "a5 garbage vs x → unknown"              "unknown" "$(dir_of garbage x)"
assert_eq "a6 displaced absent → unknown"          "unknown" "$(dir_of v0.32.147 '')"
assert_eq "a7 non-numeric field (v1.0.0-sbx) → unknown" "unknown" "$(dir_of v1.0.0-sbx v1.0.0)"
assert_eq "a8 numeric compare (1.2.10 > 1.2.9)"    "forward"  "$(dir_of 1.2.10 1.2.9)"
assert_eq "a9 fewer fields is smaller (v1.2 < v1.2.3)" "backward" "$(dir_of v1.2.3 v1.2.3.1)"
assert_eq "a10 the cap constant is 12"             "ROLLBACK_CAP_24H=12" "$(grep '^ROLLBACK_CAP_24H=' "$FAKE_REPO/scripts/upgrade/lib.sh" | awk '{print $1}')"

# ═══ (b) _provenance_build ══════════════════════════════════════════════════
section "(b) lib.sh _provenance_build — keys, argv, fence, tokens, refusal"
PBX="$FIXTURE/pbx"
_pra_make_sandbox "$PBX" "$(_pra_free_port)"
# ENV-DUMP FENCE: an exported sentinel must never reach the block.
export PRA_SENTINEL=pra-sentinel-7731
PROV_OUT="$( ( export INSTALL_DIR="$PBX"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; \
    _provenance_build "$FAKE_REPO/scripts/upgrade/rollback.sh" v2.0.0 v1.0.0 forward -- sandbox --to v2.0.0 "two words" 'has"quote' ) 2>/dev/null )"
PROV_RC=$?
assert_eq "b1 _provenance_build rc 0" "0" "$PROV_RC"
if printf '%s' "$PROV_OUT" | python3 -c 'import json,sys; json.load(sys.stdin)' 2>/dev/null; then _pass; else _fail "b2 the block is ONE valid JSON object" "json" "$PROV_OUT"; fi
PRA_KEYS="user uid sudo_user sudo_uid invocation_id unit tty argv scripts_repo_head scripts_repo_dirty ts direction target displaced binary_sha256 launcher_sha256 binary_sha_receipt launcher_sha_receipt binary_sha_match launcher_sha_match rollback_safe_receipt"
GOT_KEYS="$(printf '%s' "$PROV_OUT" | python3 -c 'import json,sys; print(" ".join(json.load(sys.stdin).keys()))' 2>/dev/null)"
assert_eq "b3 EVERY key always present (21, in order)" "$PRA_KEYS" "$GOT_KEYS"
assert_eq "b4 argv verbatim incl. a token with a space and a quote" \
    '["sandbox", "--to", "v2.0.0", "two words", "has\"quote"]' \
    "$(printf '%s' "$PROV_OUT" | _pra_js - 'd["argv"]' 2>/dev/null)"
assert_eq "b5 ENV-DUMP FENCE: the exported sentinel is NOT in the block" "0" "$(printf '%s' "$PROV_OUT" | grep -c 'pra-sentinel-7731' || true)"
assert_eq "b6 ENV-DUMP FENCE: the sentinel's NAME is NOT in the block" "0" "$(printf '%s' "$PROV_OUT" | grep -c 'PRA_SENTINEL' || true)"
assert_eq "b7 uid is the numeric id -u" "$(id -u)" "$(printf '%s' "$PROV_OUT" | _pra_js - 'd["uid"]')"
assert_eq "b8 user is id -un" "$(id -un)" "$(printf '%s' "$PROV_OUT" | _pra_js - 'd["user"]')"
assert_eq "b9 sudo_user null when SUDO_USER unset" "null" "$(printf '%s' "$PROV_OUT" | _pra_js - 'd["sudo_user"]')"
assert_eq "b10 ts is an ISO Z stamp" "1" "$(printf '%s' "$PROV_OUT" | _pra_js - 'd["ts"]' | grep -Ec "$ISO_RE")"
assert_eq "b11 direction/target/displaced" "forward|v2.0.0|v1.0.0" \
    "$(printf '%s' "$PROV_OUT" | python3 -c 'import json,sys; d=json.load(sys.stdin); print("%s|%s|%s" % (d["direction"], d["target"], d["displaced"]))')"
assert_eq "b12 binary_sha_match true (file sha == manifest receipt)" "true" "$(printf '%s' "$PROV_OUT" | _pra_js - 'd["binary_sha_match"]')"
assert_eq "b13 launcher_sha_match true" "true" "$(printf '%s' "$PROV_OUT" | _pra_js - 'd["launcher_sha_match"]')"
assert_eq "b14 rollback_safe_receipt reads the manifest" "true" "$(printf '%s' "$PROV_OUT" | _pra_js - 'd["rollback_safe_receipt"]')"
assert_eq "b15 scripts_repo_head is the fixture repo's HEAD" "$FIXTURE_HEAD" "$(printf '%s' "$PROV_OUT" | _pra_js - 'd["scripts_repo_head"]')"
assert_eq "b16 scripts_repo_dirty false on the clean fixture tree" "false" "$(printf '%s' "$PROV_OUT" | _pra_js - 'd["scripts_repo_dirty"]')"
# argv WITHOUT the `--` separator still parses (tolerant): argv starts at $5.
PROV_NOSEP="$( ( export INSTALL_DIR="$PBX"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; _provenance_build "$FAKE_REPO/scripts/upgrade/rollback.sh" v2.0.0 v1.0.0 backward live ) 2>/dev/null )"
assert_eq "b17 argv without the -- separator" '["live"]' "$(printf '%s' "$PROV_NOSEP" | _pra_js - 'd["argv"]')"
# displaced empty → the no-current-symlink token; no git checkout → the token.
PROV_NOCUR="$( ( export INSTALL_DIR="$PBX"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; _provenance_build "/nonexistent/dir/rollback.sh" v2.0.0 "" unknown -- x ) 2>/dev/null )"
assert_eq "b18 displaced '' → <unavailable: no current symlink>" "<unavailable: no current symlink>" "$(printf '%s' "$PROV_NOCUR" | _pra_js - 'd["displaced"]')"
assert_eq "b19 not a git checkout → the head token" "<unavailable: not a git checkout>" "$(printf '%s' "$PROV_NOCUR" | _pra_js - 'd["scripts_repo_head"]')"
assert_eq "b20 not a git checkout → dirty carries the SAME token" "<unavailable: not a git checkout>" "$(printf '%s' "$PROV_NOCUR" | _pra_js - 'd["scripts_repo_dirty"]')"
# manifest missing → the receipt tokens + sha_match unavailable (files still hash).
rm -f "$PBX/releases/v2.0.0/manifest.json"
PROV_NOMANI="$( ( export INSTALL_DIR="$PBX"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; _provenance_build "$FAKE_REPO/scripts/upgrade/rollback.sh" v2.0.0 v1.0.0 forward -- x ) 2>/dev/null )"
assert_eq "b21 manifest missing → binary_sha_receipt token" "<unavailable: manifest field missing>" "$(printf '%s' "$PROV_NOMANI" | _pra_js - 'd["binary_sha_receipt"]')"
assert_eq "b22 manifest missing → launcher_sha_receipt token" "<unavailable: manifest field missing>" "$(printf '%s' "$PROV_NOMANI" | _pra_js - 'd["launcher_sha_receipt"]')"
assert_eq "b23 manifest missing → rollback_safe_receipt token" "<unavailable: manifest field missing>" "$(printf '%s' "$PROV_NOMANI" | _pra_js - 'd["rollback_safe_receipt"]')"
assert_eq "b24 manifest missing → binary_sha_match unavailable" "unavailable" "$(printf '%s' "$PROV_NOMANI" | _pra_js - 'd["binary_sha_match"]')"
assert_eq "b25 manifest missing but file present → the real sha" "$(shasum -a 256 "$PBX/releases/v2.0.0/ensemble-prod" | awk '{print $1}')" "$(printf '%s' "$PROV_NOMANI" | _pra_js - 'd["binary_sha256"]')"
# file missing → the file token.
rm -f "$PBX/releases/v2.0.0/ensemble-prod"
PROV_NOFILE="$( ( export INSTALL_DIR="$PBX"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; _provenance_build "$FAKE_REPO/scripts/upgrade/rollback.sh" v2.0.0 v1.0.0 forward -- x ) 2>/dev/null )"
assert_eq "b26 binary file missing → <unavailable: file missing>" "<unavailable: file missing>" "$(printf '%s' "$PROV_NOFILE" | _pra_js - 'd["binary_sha256"]')"
# REQUIRED-field failure: a PATH stub whose `id` exits 1 → rc 1, EMPTY stdout, loud warn.
IDSTUB="$FIXTURE/idstub"; mkdir -p "$IDSTUB"
printf '#!/bin/bash\nexit 1\n' > "$IDSTUB/id"; chmod +x "$IDSTUB/id"
ID_OUT="$( ( export INSTALL_DIR="$PBX"; PATH="$IDSTUB:$PATH"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; _provenance_build "$FAKE_REPO/scripts/upgrade/rollback.sh" v2.0.0 v1.0.0 forward -- x ) 2>"$FIXTURE/id-warn.txt" )"; ID_RC=$?
assert_eq "b27 id-failing → rc 1 (the caller refuses)" "1" "$ID_RC"
assert_eq "b28 id-failing → NOTHING printed on stdout" "" "$ID_OUT"
assert_eq "b29 id-failing → loud WARN names the required field" "1" "$(grep -c 'REQUIRED provenance field unavailable' "$FIXTURE/id-warn.txt")"
# empty argv → refuse (argv is REQUIRED).
ARGV_OUT="$( ( export INSTALL_DIR="$PBX"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; _provenance_build "$FAKE_REPO/scripts/upgrade/rollback.sh" v2.0.0 v1.0.0 forward -- ) 2>/dev/null )"; ARGV_RC=$?
assert_eq "b30 empty argv → rc 1" "1" "$ARGV_RC"
assert_eq "b31 empty argv → empty stdout" "" "$ARGV_OUT"
unset PRA_SENTINEL

# ═══ (c) END-TO-END on a throwaway sandbox install ══════════════════════════
section "(c) end-to-end: the vehicle on a sandbox install"
SBX="$FIXTURE/sbx"
SBX_PORT="$(_pra_free_port)"
_pra_make_sandbox "$SBX" "$SBX_PORT"
SEED_WS="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
_pra_seed_journal "$SBX" v1.0.0 null 2 "$SEED_WS"
if _pra_start_daemon "$SBX" "$SBX_PORT"; then _pass; else _fail "c0 fixture daemon listening on :$SBX_PORT"; fi
assert_eq "c0 fixture serves v1.0.0 before the flip" "1.0.0" "$(_pra_serving_version "$SBX_PORT")"

# ── c-forward: --to v2.0.0 over current v1.0.0 → event promote, count UNCHANGED ──
_pra_run_rollback "$FAKE_REPO" "$SBX" "$SBX_PORT" v2.0.0; FWD_RC=$?; FWD_OUT="$PRA_RUN_OUT"
assert_eq "c1 forward flip exits 0" "0" "$FWD_RC"
if printf '%s' "$FWD_OUT" | grep -q 'flip direction: forward'; then _pass; else _fail "c2 the vehicle classified the flip forward" "flip direction: forward" "$FWD_OUT"; fi
J="$SBX/releases/state.json"
EVENTS="$(_pra_j "$J" '[h["event"] for h in d["history"]]')"
assert_eq "c3 NO event rollback in the history" "0" "$(printf '%s' "$EVENTS" | grep -c '"rollback"' || true)"
assert_eq "c4 NO event halt in the history" "0" "$(printf '%s' "$EVENTS" | grep -c '"halt"' || true)"
assert_eq "c5 the history carries exactly one promote row" "1" "$(printf '%s' "$EVENTS" | grep -c '"promote"' || true)"
# Select the LAST `promote` row (retention_evict may append its own row
# after the event row — never pin "the absolute last row").
FWD_ROW='[h for h in d["history"] if h["event"] == "promote"][-1]'
assert_eq "c6 the promote row is present as a history row" "promote" "$(_pra_j "$J" "$FWD_ROW"'["event"]')"
FWD_DETAIL="$(_pra_j "$J" "$FWD_ROW"'["detail"]')"
case "$FWD_DETAIL" in
    "forward flip via rollback vehicle → v2.0.0"*) _pass ;;
    *) _fail "c7 promote detail starts 'forward flip via rollback vehicle → v2.0.0'" "forward flip via rollback vehicle → v2.0.0…" "$FWD_DETAIL" ;;
esac
case "$FWD_DETAIL" in
    *"prev="*|*"captured_previous="*) _fail "c8 promote detail free of prev=/captured_previous= prose" "absent" "$FWD_DETAIL" ;;
    *) _pass ;;
esac
assert_eq "c9 window count UNCHANGED (24h still 2 — a forward flip is not counted)" "2" "$(_pra_j "$J" 'd["rollback_window_count"]["24h"]')"
assert_eq "c10 window_start UNCHANGED (not re-stamped)" "$SEED_WS" "$(_pra_j "$J" 'd["rollback_window_count"]["window_start"]')"
assert_eq "c11 journal current = v2.0.0" "v2.0.0" "$(_pra_j "$J" 'd["current"]')"
assert_eq "c12 journal previous = v1.0.0 (the displaced)" "v1.0.0" "$(_pra_j "$J" 'd["previous"]')"
assert_eq "c13 on-disk current → releases/v2.0.0" "releases/v2.0.0" "$(readlink "$SBX/current")"
assert_eq "c14 the restarted daemon serves 2.0.0" "2.0.0" "$(_pra_serving_version "$SBX_PORT")"
assert_eq "c15 in_flight closed (null)" "null" "$(_pra_j "$J" 'd["in_flight"]')"
assert_eq "c16 the row's provenance.argv is the VERBATIM invocation" '["sandbox", "--to", "v2.0.0"]' "$(_pra_j "$J" "$FWD_ROW"'["provenance"]["argv"]')"
assert_eq "c17 provenance.direction == forward" "forward" "$(_pra_j "$J" "$FWD_ROW"'["provenance"]["direction"]')"
assert_eq "c18 provenance.binary_sha_match == true" "true" "$(_pra_j "$J" "$FWD_ROW"'["provenance"]["binary_sha_match"]')"
assert_eq "c19 provenance.launcher_sha_match == true" "true" "$(_pra_j "$J" "$FWD_ROW"'["provenance"]["launcher_sha_match"]')"
assert_eq "c20 provenance.displaced == v1.0.0" "v1.0.0" "$(_pra_j "$J" "$FWD_ROW"'["provenance"]["displaced"]')"
assert_eq "c21 provenance.scripts_repo_head is the fixture HEAD" "$FIXTURE_HEAD" "$(_pra_j "$J" "$FWD_ROW"'["provenance"]["scripts_repo_head"]')"
assert_eq "c22 provenance.uid is numeric" "1" "$(_pra_j "$J" "$FWD_ROW"'["provenance"]["uid"]' | grep -Ec '^[0-9]+$')"
assert_eq "c23 the lock was released" "absent" "$([ -d "$SBX/releases/rollback.lock.d" ] && echo present || echo absent)"
if printf '%s' "$FWD_OUT" | grep -qi 'cap reached\|cooldown'; then _fail "c24 no cap-halt / cooldown talk on the forward arm" "absent" "$FWD_OUT"; else _pass; fi

# ── c-backward: --to v1.0.0 over current v2.0.0 → event rollback, count 3 ──
_pra_run_rollback "$FAKE_REPO" "$SBX" "$SBX_PORT" v1.0.0; RB_RC=$?; RB_OUT="$PRA_RUN_OUT"
assert_eq "c25 true rollback exits 0" "0" "$RB_RC"
# The LAST `rollback` row (retention_evict may append its own row after the
# event row — never pin "the absolute last row").
RB_ROW='[h for h in d["history"] if h["event"] == "rollback"][-1]'
assert_eq "c26 the true rollback is journaled as event rollback" "rollback" "$(_pra_j "$J" "$RB_ROW"'["event"]')"
assert_eq "c27 its detail is today's wording (no unknown prefix)" "1" "$(_pra_j "$J" "$RB_ROW"'["detail"]' | grep -c '^manual rollback → v1.0.0 (re-gate green; window count 3/12)$')"
assert_eq "c28 count moved 2 → 3" "3" "$(_pra_j "$J" 'd["rollback_window_count"]["24h"]')"
assert_eq "c29 window_start re-stamped (differs from the seed)" "1" "$([ "$(_pra_j "$J" 'd["rollback_window_count"]["window_start"]')" != "$SEED_WS" ] && echo 1 || echo 0)"
assert_eq "c30 provenance.direction == backward" "backward" "$(_pra_j "$J" "$RB_ROW"'["provenance"]["direction"]')"
assert_eq "c31 provenance present on the rollback row" '["sandbox", "--to", "v1.0.0"]' "$(_pra_j "$J" "$RB_ROW"'["provenance"]["argv"]')"
assert_eq "c32 journal current = v1.0.0 / previous = v2.0.0" "v1.0.0|v2.0.0" "$(_pra_j "$J" 'd["current"] + "|" + d["previous"]')"
assert_eq "c33 the daemon serves 1.0.0 again" "1.0.0" "$(_pra_serving_version "$SBX_PORT")"
assert_eq "c34 the entry's reserved keys are intact (ts/event/detail + additive provenance)" \
    "detail event provenance ts" "$(_pra_j "$J" '" ".join(sorted(d["history"][-1].keys()))')"

# ── c-unknown: --to a non-release-shaped target with current == it → unknown →
#    conservative rollback row with the prefix. (current v1.0.0; target == current.)
_pra_run_rollback "$FAKE_REPO" "$SBX" "$SBX_PORT" v1.0.0; UNK_RC=$?; UNK_OUT="$PRA_RUN_OUT"
assert_eq "c35 equal versions → still exits 0 (counted conservatively)" "0" "$UNK_RC"
# retention_evict appends its own row AFTER the event — select the LAST
# `rollback` row, not the absolute last row.
UNK_ROW='[h for h in d["history"] if h["event"] == "rollback"][-1]'
assert_eq "c36 the unknown flip is journaled as event rollback" "rollback" "$(_pra_j "$J" "$UNK_ROW"'["event"]')"
case "$(_pra_j "$J" "$UNK_ROW"'["detail"]')" in
    "direction=unknown (conservative: counted as rollback) — manual rollback → v1.0.0"*) _pass ;;
    *) _fail "c37 unknown-direction detail carries the conservative prefix" "direction=unknown (conservative: counted as rollback) — …" "$(_pra_j "$J" 'd["history"][-1]["detail"]')" ;;
esac
if printf '%s' "$UNK_OUT" | grep -q 'DIRECTION-UNKNOWN: target=v1.0.0 displaced=v1.0.0 — counted as a rollback (conservative)'; then _pass; else _fail "c38 loud DIRECTION-UNKNOWN warn" "DIRECTION-UNKNOWN: …" "$UNK_OUT"; fi
assert_eq "c39 the unknown flip counted (3 → 4)" "4" "$(_pra_j "$J" 'd["rollback_window_count"]["24h"]')"
assert_eq "c40 provenance.direction == unknown on that row" "unknown" "$(_pra_j "$J" "$UNK_ROW"'["provenance"]["direction"]')"
_pra_kill_stub "$SBX_PORT" "$SBX"

# ── c-refusal: a REQUIRED provenance field unavailable → exit 78, no stop, no
#    flip. The `id` stub rides PATH; the daemon must keep serving untouched.
section "(c-cont) required provenance unavailable → refused before any stop"
REF_PORT="$(_pra_free_port)"
REFX="$FIXTURE/refx"
_pra_make_sandbox "$REFX" "$REF_PORT"
_pra_seed_journal "$REFX" v1.0.0 null 2 "$SEED_WS"
if _pra_start_daemon "$REFX" "$REF_PORT"; then _pass; else _fail "c41 refusal-fixture daemon listening on :$REF_PORT"; fi
REF_OUTF="$FIXTURE/run.ref.out"
HOME="$FAKE_HOME" ENSEMBLE_SUPERVISION=script ENSEMBLE_RAM_GUARD=0 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
    PATH="$IDSTUB:$PATH" TARGET=sandbox INSTALL_DIR="$REFX" PORT="$REF_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/rollback.sh" sandbox --to v2.0.0 > "$REF_OUTF" 2>&1; REF_RC=$?
REF_OUT="$(cat "$REF_OUTF")"
assert_eq "c42 required provenance unavailable → exit 78" "78" "$REF_RC"
if printf '%s' "$REF_OUT" | grep -q 'manual flip to v2.0.0 refused: required provenance field unavailable (uid/argv/ts) — no stop, no flip'; then _pass; else _fail "c43 the refusal text names the cause" "manual flip to v2.0.0 refused: …" "$REF_OUT"; fi
assert_eq "c44 no stop: the daemon still serves 1.0.0" "1.0.0" "$(_pra_serving_version "$REF_PORT")"
assert_eq "c45 no flip: current untouched" "releases/v1.0.0" "$(readlink "$REFX/current")"
assert_eq "c46 the refusal is journaled as a halt row (audit — no version claim)" "1" "$(_pra_j "$REFX/releases/state.json" 'sum(1 for h in d["history"] if h["event"] == "halt" and "required provenance field unavailable" in h["detail"])')"
assert_eq "c47 no txn was opened (in_flight null)" "null" "$(_pra_j "$REFX/releases/state.json" 'd["in_flight"]')"
assert_eq "c48 the lock was released" "absent" "$([ -d "$REFX/releases/rollback.lock.d" ] && echo present || echo absent)"
assert_eq "c49 the count did NOT move" "2" "$(_pra_j "$REFX/releases/state.json" 'd["rollback_window_count"]["24h"]')"
_pra_kill_stub "$REF_PORT" "$REFX"

# ── c-help: the header's help range covers the USAGE/EXIT CODES tail ──
assert_eq "c50 --help prints through the EXIT CODES section" "1" "$(bash "$FAKE_REPO/scripts/upgrade/rollback.sh" --help 2>/dev/null | grep -c '^EXIT CODES:')"

# ═══ (d) MUTATION LEG — scratch copy OUTSIDE the worktree ══════════════════
section "(d) mutation leg: classifier → always backward ⇒ the forward assertion MUST go RED"
MUT_ROOT="/home/nea/.ens-scratch/pra/mut-shell"
mkdir -p "$MUT_ROOT" 2>/dev/null || true
MUT="$(mktemp -d "$MUT_ROOT/run.XXXXXX" 2>/dev/null || mktemp -d "${TMPDIR:-/tmp}/pra-mut.XXXXXX")"
_register_fixture "$MUT"
mkdir -p "$MUT/scripts/upgrade"
cp "$UPGRADE_DIR/lib.sh" "$MUT/scripts/upgrade/lib.sh"
cp "$UPGRADE_DIR/rollback.sh" "$MUT/scripts/upgrade/rollback.sh"
cp "$UPGRADE_DIR/journal_splice.py" "$MUT/scripts/upgrade/journal_splice.py"
cp "$UPGRADE_DIR/journal_read.py" "$MUT/scripts/upgrade/journal_read.py"
cp "$FAKE_REPO/scripts/stop-ensemble.sh" "$MUT/scripts/stop-ensemble.sh"
# THE MUTATION: _release_direction's first statement becomes an unconditional
# `backward` — every flip (forward included) is classified a TRUE rollback.
sed -i.bak 's/^_release_direction() {$/_release_direction() { printf "backward"; return 0/' "$MUT/scripts/upgrade/lib.sh"
rm -f "$MUT/scripts/upgrade/lib.sh.bak"
assert_eq "d0 the mutation landed in the COPY (never the worktree)" "1" "$(grep -c '^_release_direction() { printf "backward"; return 0' "$MUT/scripts/upgrade/lib.sh")"
assert_eq "d1 the worktree's classifier is UNMUTATED" "0" "$(grep -c '^_release_direction() { printf "backward"' "$UPGRADE_DIR/lib.sh")"
bash -n "$MUT/scripts/upgrade/lib.sh" && _pass || _fail "d2 the mutated copy still parses"

# Re-run the forward-flip e2e against the mutated copy in a SUBSHELL with its
# own counters; its FAIL lines are captured to a file (the RED evidence).
MUT_SBX="$FIXTURE/mut-sbx"
MUT_PORT="$(_pra_free_port)"
_pra_make_sandbox "$MUT_SBX" "$MUT_PORT"
_pra_seed_journal "$MUT_SBX" v1.0.0 null 2 "$SEED_WS"
if _pra_start_daemon "$MUT_SBX" "$MUT_PORT"; then _pass; else _fail "d3 mutation-fixture daemon listening on :$MUT_PORT"; fi
MUT_RED="$FIXTURE/mut-red.txt"; : > "$MUT_RED"
MUT_CNT="$FIXTURE/mut-cnt.txt"
(
    PASS=0; FAIL=0; FAILED_TESTS=""
    _pra_run_rollback "$MUT" "$MUT_SBX" "$MUT_PORT" v2.0.0; MRC=$?; MOUT="$PRA_RUN_OUT"
    MJ="$MUT_SBX/releases/state.json"
    assert_eq "MUT forward flip exits 0" "0" "$MRC"
    assert_eq "MUT forward flip recorded as event promote (NOT rollback)" "promote" "$(_pra_j "$MJ" 'd["history"][-1]["event"]')"
    assert_eq "MUT forward flip did NOT count (24h still 2)" "2" "$(_pra_j "$MJ" 'd["rollback_window_count"]["24h"]')"
    assert_eq "MUT NO event rollback in the history" "0" "$(_pra_j "$MJ" 'sum(1 for h in d["history"] if h["event"] == "rollback")')"
    assert_eq "MUT provenance.direction == forward" "forward" "$(_pra_j "$MJ" "$FWD_ROW"'["provenance"]["direction"]')"
    printf '%s' "$FAIL" > "$MUT_CNT"
) 2>"$MUT_RED"
MUT_FAILS="$(cat "$MUT_CNT" 2>/dev/null || echo 0)"
_pra_kill_stub "$MUT_PORT" "$MUT_SBX"
assert_eq "d4 the mutated forward flip went RED (failures > 0 — the mutation is CAUGHT)" "1" "$([ "${MUT_FAILS:-0}" -ge 1 ] && echo 1 || echo 0)"
MUT_RED_LINE="$(grep -m1 'FAIL: MUT forward flip recorded as event promote' "$MUT_RED" || true)"
if [ -n "$MUT_RED_LINE" ]; then
    _pass
    printf '\nMUTATION-RED: %s\n' "$MUT_RED_LINE"
    printf 'MUTATION-RED-EXPECTED/ACTUAL: %s\n' "$(grep -A2 -m1 'FAIL: MUT forward flip recorded as event promote' "$MUT_RED" | tail -2 | tr '\n' ' ')"
    printf 'MUTATION-RED-COUNT: %s assertion(s) red under the mutated classifier\n' "$MUT_FAILS"
else
    _fail "d5 the RED line names the forward-flip assertion" "FAIL: MUT forward flip recorded as event promote …" "$(head -3 "$MUT_RED")"
fi

# ═══ (e) EXPIRY BY CONSTRUCTION ═════════════════════════════════════════════
section "(e) expiry by construction: stale window → 0; 12/now → cap refusal 78; 11/now → clear"
EXP="$FIXTURE/exp"; mkdir -p "$EXP/releases"
OLD_WS="$(case "$(uname -s)" in
    Darwin|*BSD*) date -ju -v-25H +%Y-%m-%dT%H:%M:%SZ ;;
    *)            date -u -d '25 hours ago' +%Y-%m-%dT%H:%M:%SZ ;;
esac)"
_pra_seed_journal "$EXP" v1.0.0 null 11 "$OLD_WS"
assert_eq "e1 window_start 25h old → journal_rollback_count_24h prints 0" "0" \
    "$( ( export INSTALL_DIR="$EXP"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; journal_rollback_count_24h ) 2>/dev/null )"
_pra_seed_journal "$EXP" v1.0.0 null 12 "$NOW_ISO"
EXP_OUT="$( ( export INSTALL_DIR="$EXP"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; promote_entry_check v9.9.9 ) 2>&1 )"; EXP_RC=$?
assert_eq "e2 {12, now} → promote_entry_check refuses exit 78" "78" "$EXP_RC"
assert_eq "e3 the refusal names the NEW cap 12/24h" "1" "$(printf '%s' "$EXP_OUT" | grep -c 'rollback cap 12/24h reached')"
assert_eq "e4 the refusal carries reason=cap" "1" "$(printf '%s' "$EXP_OUT" | grep -c 'reason=cap')"
assert_eq "e5 the refusal event is journaled (reason=cap in history)" "1" "$(_pra_j "$EXP/releases/state.json" 'sum(1 for h in d["history"] if h["event"] == "refusal" and "reason=cap" in h["detail"])')"
_pra_seed_journal "$EXP" v1.0.0 null 11 "$NOW_ISO"
EXP_OUT2="$( ( export INSTALL_DIR="$EXP"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; promote_entry_check v9.9.9 ) 2>&1 )"; EXP_RC2=$?
assert_eq "e6 {11, now} → NO cap refusal (entry proceeds)" "0" "$EXP_RC2"
assert_eq "e7 {11, now} → no cap text in the output" "0" "$(printf '%s' "$EXP_OUT2" | grep -c 'reason=cap' || true)"
assert_eq "e8 the old 3-cap literal is gone from the entry check" "0" "$(grep -c 'rollback cap 3/24h' "$FAKE_REPO/scripts/upgrade/lib.sh")"

# ═══ (f) journal_mark_operator_attested ═════════════════════════════════════
section "(f) journal_mark_operator_attested — stamps on an open txn; refuses on null"
ATT="$FIXTURE/att"; mkdir -p "$ATT/releases"
_pra_seed_journal "$ATT" v1.0.0 null 0 null
( export INSTALL_DIR="$ATT"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; journal_open_txn promote v2.0.0 ) >/dev/null 2>&1
ATT_PROV='{"user":"nea","uid":1000,"argv":["promote","live"],"direction":"forward","ts":"2026-12-25T00:00:00Z"}'
( export INSTALL_DIR="$ATT"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; journal_mark_operator_attested "$ATT_PROV" ) >/dev/null 2>&1
assert_eq "f1 operator_attested stamped true" "true" "$(_pra_j "$ATT/releases/state.json" 'd["in_flight"]["operator_attested"]')"
assert_eq "f2 operator_attested_at is an ISO Z stamp" "1" "$(_pra_j "$ATT/releases/state.json" 'd["in_flight"]["operator_attested_at"]' | grep -Ec "$ISO_RE")"
assert_eq "f3 f2_verified_closed stamped false (F2 NOT claimed closed)" "false" "$(_pra_j "$ATT/releases/state.json" 'd["in_flight"]["f2_verified_closed"]')"
assert_eq "f4 attestation_note" "operator-attested; F2 NOT claimed closed" "$(_pra_j "$ATT/releases/state.json" 'd["in_flight"]["attestation_note"]')"
assert_eq "f5 provenance embedded VERBATIM" '["promote", "live"]' "$(_pra_j "$ATT/releases/state.json" 'd["in_flight"]["provenance"]["argv"]')"
assert_eq "f6 the txn's core fields survive (kind/target)" "promote|v2.0.0" "$(_pra_j "$ATT/releases/state.json" 'd["in_flight"]["kind"] + "|" + d["in_flight"]["target"]')"
# a prior TRUE F2 attestation is never downgraded by the stamp
( export INSTALL_DIR="$ATT"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; journal_mark_f2_verified ) >/dev/null 2>&1
assert_eq "f7 precondition: f2_verified_closed now true (the F2 lane)" "true" "$(_pra_j "$ATT/releases/state.json" 'd["in_flight"]["f2_verified_closed"]')"
assert_eq "f8 precondition: exactly one f2_verified_closed key" "1" "$(grep -o '"f2_verified_closed"' "$ATT/releases/state.json" | wc -l | tr -d ' ')"
( export INSTALL_DIR="$ATT"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; journal_mark_operator_attested '{}' ) >/dev/null 2>&1
assert_eq "f9 after the operator stamp the F2 TRUE stands (no duplicate-key splice)" "1" "$(grep -o '"f2_verified_closed"' "$ATT/releases/state.json" | wc -l | tr -d ' ')"
assert_eq "f10 …and still reads true" "true" "$(_pra_j "$ATT/releases/state.json" 'd["in_flight"]["f2_verified_closed"]')"
# refuses when in_flight is null — journal byte-identical, rc 1
( export INSTALL_DIR="$ATT"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; journal_update in_flight null ) >/dev/null 2>&1
BEFORE="$(cat "$ATT/releases/state.json")"
ATT_RC=0
ATT_ERR="$( ( export INSTALL_DIR="$ATT"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; journal_mark_operator_attested "$ATT_PROV" ) 2>&1 )" || ATT_RC=$?
AFTER="$(cat "$ATT/releases/state.json")"
assert_eq "f11 in_flight null → rc 1" "1" "$ATT_RC"
assert_eq "f12 in_flight null → journal UNTOUCHED (byte-identical)" "$BEFORE" "$AFTER"
assert_eq "f13 in_flight null → loud WARN" "1" "$(printf '%s' "$ATT_ERR" | grep -c 'journal_mark_operator_attested: no in_flight txn')"
# a non-object provenance argument is refused with the journal untouched
( export INSTALL_DIR="$ATT"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; journal_open_txn promote v3.0.0 ) >/dev/null 2>&1
BEFORE="$(cat "$ATT/releases/state.json")"
NP_RC=0
NP_ERR="$( ( export INSTALL_DIR="$ATT"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; journal_mark_operator_attested '[1,2]' ) 2>&1 )" || NP_RC=$?
assert_eq "f14 non-object provenance → rc 1" "1" "$NP_RC"
assert_eq "f15 non-object provenance → journal UNTOUCHED" "$BEFORE" "$(cat "$ATT/releases/state.json")"
assert_eq "f16 non-object provenance → WARN names the shape" "1" "$(printf '%s' "$NP_ERR" | grep -c 'not a JSON object')"

# ─── summary ────────────────────────────────────────────────────────────────
printf '\n== summary: %d passed, %d failed ==\n' "$PASS" "$FAIL"
if [ "$FAIL" -gt 0 ]; then
    printf 'failed:%s\n' "$FAILED_TESTS"
    exit 1
fi
exit 0
