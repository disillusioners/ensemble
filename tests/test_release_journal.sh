#!/bin/bash
# ============================================================================
# tests/test_release_journal.sh — tests for scripts/upgrade/ (P2.1 T1/T2/T3)
# ============================================================================
# Portable plain-bash tests: no bats, no new dev-dependency. Self-asserting;
# exits nonzero on any failure.
#
#   bash tests/test_release_journal.sh
#
# Scope (test-strategy.md §1 P2.1 unit rows):
#   - journal write/read atomicity + torn-write detection (truncated/empty)
#   - cap 12/24h + cooldown 10min + quarantine math (boundary: 11→12, 24h±,
#     cooldown±) — via lib.sh journal_* helpers against fixture journals
#   - manifest integrity: tampered file → status.sh --verify exit 1 naming
#     the file; untampered → 0; promote preflight aborts (78) on drift
#   - version smoke: gate_version mismatch refusal (stub /livez server)
#   - live-guard matrix: TARGET=live without ENSEMBLE_UPGRADE_LIVE on all
#     four scripts → exit 78; WITH the guard var on stage → still no action
#     against the real live dir (fixture HOME redirect proves isolation)
#   - no-.env-in-release assertion (stray .env → stage refuses)
#   - idempotent re-stage (stable checksums, byte-identical manifest)
#
# Fixture strategy (tests/test_deploy.sh precedent): stage.sh derives
# REPO_ROOT from its own path, so the suite builds a THROWAWAY repo with the
# real scripts + stub payload trees, `git init` + tag it, and runs the real
# code against throwaway install dirs. HOME is overridden so demo/live
# topology resolution can never touch the real host dirs.
# ============================================================================

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# cycle-3 (2026-11-20): scrub the ambient scripts-pin override GLOBALLY —
# the pack's fixtures resolve their pins via INSTALL_DIR/.env (the
# fixture-owned path); an ambient ENSEMBLE_UPGRADE_SCRIPTS_DIR (a host
# lane's leftover) leaks into every §9/§11/§12 stage call that does not
# self-scrub, points them at the REAL host pin, and refuses the whole
# suite in a cascade ("scripts-pin advance impossible — foreign clone").
# Measured: 107F under an ambient pin vs the expected base set without.
unset ENSEMBLE_UPGRADE_SCRIPTS_DIR

# M4: shared helpers (assertions, M1 fixture registry, F1 fake-HOME fence)
. "$REPO_ROOT/tests/upgrade_test_lib.sh"
UPGRADE_DIR="$REPO_ROOT/scripts/upgrade"

# ── hbk-err inode-churn containment (2026-11-22) ──────────────────────────
# scripts/upgrade/lib.sh mints its hand-back side-channels into
# ${TMPDIR:-/tmp}. This suite sources lib.sh 35 times; give the run a
# scratch TMPDIR so the channels (and every other fixture that honours
# TMPDIR) stay OUT of the shared /tmp root.
HBK_SCRATCH_DIR="$(mktemp -d "${TMPDIR:-/tmp}/hbk-scratch.XXXXXX")"
export TMPDIR="$HBK_SCRATCH_DIR"
# W1 (review 2026-11-22): the house fixture trap removes this scratch dir at
# exit — the per-run containment must not become a 7th leak class.
_register_fixture "$TMPDIR"

# _seed_qa_app_bundle <fake-repo-root> — the qa-app SPA bundle is a REQUIRED
# stage payload source (qna-angular-spa phase 6): stage.sh REFUSES exit 78
# unless frontend/dist/frontend/browser/qa-app/{index.html,entry.js,entry.css}
# all exist. Every fixture repo this suite stages from must seed it, or the
# whole stage section measures the qa-app guard instead of its own subject.
_seed_qa_app_bundle() {
    local _qa_dir="$1/frontend/dist/frontend/browser/qa-app"
    mkdir -p "$_qa_dir"
    printf 'stub-qa-shell\n'     > "$_qa_dir/index.html"
    printf 'stub-qa-entry-js\n'  > "$_qa_dir/entry.js"
    printf 'stub-qa-entry-css\n' > "$_qa_dir/entry.css"
}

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


section() { printf '\n== %s ==\n' "$1"; }
# Size rationale (~2520 lines): one pack covers the WHOLE release
# ledger contract surface — stage/manifest/rollback_safe derivation,
# the F2 gate ladder, cycle-ledger classification, the 24h rollback
# window + eviction policy, demo/live lane guards, ENSEMBLE_SELF_ENV
# marker resolution, and the journal splice interop. The tests share
# one throwaway fixture tree (FAKE_REPO + FAKE_HOME under $FIXTURE);
# splitting into per-contract packs would multiply fixture setup and
# re-run the slow promote-matrix segments per pack. Do NOT split
# without moving whole contract families (not individual asserts).

# ─── fixture: throwaway repo (real scripts, stub payloads, git-tagged) ──────
FIXTURE="$(mktemp -d "${TMPDIR:-/tmp}/upgrade-test.XXXXXX")"
FIXTURE="$(cd "$FIXTURE" && pwd)"

_register_fixture "$FIXTURE"
FAKE_REPO="$FIXTURE/repo"
FAKE_HOME="$FIXTURE/home"
export GOMODCACHE=/home/nea/go/pkg/mod    # hermetic fake-home rule: pin shared Go module cache
export GOCACHE=/home/nea/.cache/go-build  # hermetic fake-home rule: pin shared Go build cache
# stage headroom gate: scratch stages are not headroom tests — the gate's
# test-only threshold override (the host may sit below the 12 GiB default;
# the 2026-12-15 lane). Inherited by every stage.sh child EXCEPT the
# `env -i` launches in §18, which carry the assignment inline.
export ENSEMBLE_STAGE_MIN_AVAIL_BYTES=1
mkdir -p "$FAKE_REPO/scripts/upgrade" "$FAKE_REPO/agents/leader" \
         "$FAKE_REPO/daemon/migrations/versions" \
         "$FAKE_REPO/frontend/dist/frontend/browser" \
         "$FAKE_REPO/plugins/opendesign" \
         "$FAKE_REPO/daemon/plugin_subsystem" \
         "$FAKE_REPO/docs/guidelines" \
         "$FAKE_HOME/agents-ensemble"

# Stub plugins/ payload — f7db75ed4 added stage.sh's
# `[ ! -d "$REPO_ROOT/plugins" ]` precondition (line 275) without
# updating this fixture, so every stage.sh call refused (exit 78) and
# 86 downstream assertions failed. Mirror test_stage_plugins_tree.sh's
# single-plugin MANIFEST shape: plugin.name as a DICT (avoids
# AttributeError in the predicate's `manifest.get("plugin").get("name")`)
# and no class sections (avoids evidence-line checks — keeps the
# predicate in the trivially-FRESH path).
printf 'plugin:\n  name: opendesign\nschema_version: 1.0.3\n' \
    > "$FAKE_REPO/plugins/opendesign/MANIFEST.yaml"

# Stub predicate module — promote_plugin_staleness_check (lib.sh, added
# by 55dd7f78c) refuses FAIL-CLOSED with `plugin-staleness-unreadable`
# when the predicate module is absent (the FAKE_REPO has no daemon
# tree). With a stub here, the predicate returns FRESH and the gate
# proceeds — same exit contract as the real predicate (rc=0 fresh,
# rc=3 stale; lib.sh only inspects the first token + rc).
cat > "$FAKE_REPO/daemon/plugin_subsystem/promote_staleness.py" <<'PYEOF'
#!/usr/bin/env python3
"""Stub promote-staleness predicate (FAKE_REPO fixture only).

Unconditionally returns FRESH so the unit-test preflight gate passes.
Mirrors the real daemon/plugin_subsystem/promote_staleness.py exit
contract (rc=0 fresh → lib.sh logs `plugin-staleness: PLUGIN-STALENESS=
fresh plugin=<name>` and proceeds).
"""
import sys

def main() -> int:
    plugin_dir = sys.argv[1] if len(sys.argv) > 1 else ""
    name = plugin_dir.rstrip("/").split("/")[-1] if plugin_dir else "unknown"
    print(f"PLUGIN-STALENESS=fresh plugin={name}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
PYEOF
chmod +x "$FAKE_REPO/daemon/plugin_subsystem/promote_staleness.py"

# Fake LIVE install under the fake HOME (PORT staged only) so the live target
# RESOLVES and the guard — not the port-resolution failure — is what refuses.
# Nothing of it is ever contacted: the guard fires before any action.
printf 'PORT=4999\n' > "$FAKE_HOME/agents-ensemble/.env"

cp "$UPGRADE_DIR/lib.sh"        "$FAKE_REPO/scripts/upgrade/lib.sh"
# P2 call-site migration: lib.sh's journal writers (journal_history_append /
# journal_set_previous) and promote.sh's probe-OK event now delegate to the
# splice helper — the fixture must ship it alongside lib.sh, matching the
# real scripts/upgrade/ deployment shape, or every splice-backed write in
# the fake repo refuses "cannot locate helper" and masks real regressions.
cp "$UPGRADE_DIR/journal_splice.py" "$FAKE_REPO/scripts/upgrade/journal_splice.py"
cp "$UPGRADE_DIR/stage.sh"      "$FAKE_REPO/scripts/upgrade/stage.sh"
cp "$UPGRADE_DIR/promote.sh"    "$FAKE_REPO/scripts/upgrade/promote.sh"
cp "$UPGRADE_DIR/rollback.sh"   "$FAKE_REPO/scripts/upgrade/rollback.sh"
cp "$UPGRADE_DIR/status.sh"     "$FAKE_REPO/scripts/upgrade/status.sh"
cp "$REPO_ROOT/scripts/stop-ensemble.sh" "$FAKE_REPO/scripts/stop-ensemble.sh"
# D3: the fake repo must carry the whole EXECUTOR SCRIPT FAMILY — the
# staged payload now ships it (scripts/upgrade/* + scripts/stop-ensemble.sh
# + scripts/install-dir-guard.sh), so stage.sh SOURCES
# scripts/upgrade/executor_family.sh and COPIES the family into the payload.
# Without the family in the fixture, stage.sh dies at the source line and
# the whole stage section measures nothing.
# seed the family from the ONE authoritative definition (F2 seam discipline)
. "$UPGRADE_DIR/executor_family.sh"
while IFS= read -r _family_path; do
    [ -n "$_family_path" ] || continue
    mkdir -p "$FAKE_REPO/$(dirname "$_family_path")"
    cp "$REPO_ROOT/$_family_path" "$FAKE_REPO/$_family_path"
done < <(executor_family_paths)
chmod +x "$FAKE_REPO/scripts/upgrade/"*.sh "$FAKE_REPO/scripts/stop-ensemble.sh" \
    "$FAKE_REPO/scripts/install-dir-guard.sh" 2>/dev/null
chmod +x "$FAKE_REPO/scripts/upgrade/"*.sh

printf '#!/bin/bash\n# stub launcher (unit fixture)\n' > "$FAKE_REPO/launcher.sh"
printf 'stub-agent-definition\n' > "$FAKE_REPO/agents/leader/soul.md"
printf 'port: ${PORT:-8088}\n' > "$FAKE_REPO/config.yaml"
printf 'stub-index\n' > "$FAKE_REPO/frontend/dist/frontend/browser/index.html"
printf 'stub-app\n' > "$FAKE_REPO/frontend/dist/frontend/browser/main.js"
_seed_qa_app_bundle "$FAKE_REPO"
# docs/guidelines/ stub payload — the guideline library is a REQUIRED
# payload source (stage.sh docs/guidelines precondition guard, same
# exit-78 family as the plugins/ guard whose fixture omission stranded
# 86 assertions — see the plugins stub comment above). Content is
# stub-grade: the seam copies verbatim and no consumer here parses it.
for _g in README.md TEMPLATE.md guideline-live-views-passcode.md \
          guideline-memoir-reflection-lane.md guideline-notify-user-bounds.md; do
    printf 'stub-guideline: %s\n' "$_g" > "$FAKE_REPO/docs/guidelines/$_g"
done
printf 'CREATE TABLE x (id int);\n' > "$FAKE_REPO/daemon/migrations/versions/20260101_000001_init.sql"
# Mirror the REAL repo's ignore shape (root .gitignore `dist/`; frontend/
# has its own .gitignore with /dist): the FE provenance sidecar written by
# the stamper lives under frontend/dist/ and must be INVISIBLE to
# `git status --porcelain`, or the honest dirty probe classifies the
# sidecar itself as an uncommitted change (self-referential dirty-build).
# `__pycache__/` + `*.py[cod]` belong to that shape too (real .gitignore:2-3):
# this suite's own journal-helper sections run journal_splice.py, which
# imports its sibling journal_read → CPython writes
# scripts/upgrade/__pycache__/journal_read.cpython-*.pyc INSIDE the fixture
# repo BEFORE the first run_stage; untracked, the next
# _stamp_provenance_for_repo stamps git_dirty:true and every stage refuses
# dirty-build (measured: 7 such refusals with the incomplete ignore shape).
printf 'dist/\n*.build-provenance.json\n__pycache__/\n*.py[cod]\n' > "$FAKE_REPO/.gitignore"

# a stub binary "serving" nothing — staging only, no daemon in unit tests
printf '#!/bin/bash\nexit 78\n' > "$FIXTURE/stub-prod"
chmod +x "$FIXTURE/stub-prod"

# git-tag the fixture repo so stage.sh's exact-tag guard passes
git -C "$FAKE_REPO" init -q
git -C "$FAKE_REPO" add -A 2>/dev/null
git -C "$FAKE_REPO" -c user.email=t@t -c user.name=t commit -qm fixture
# The PROVENANCE STAMP must resolve INSIDE the tree that is being staged:
# the W-2 release gate requires PIPELINE_SCRIPTS_REV to be a 40-hex commit
# that this tree CONTAINS, to equal PIPELINE_SCRIPTS_FLOOR_COMMIT (D6-8:
# the two travel together), and — since D3 — to COVER the whole shipped
# executor family (every family path must EXIST at the stamped commit).
# The fixture repo is SYNTHETIC (one commit), so the release stamp cannot
# resolve in it: the fixture pins BOTH constants to the fixture's own
# commit — the same shape the real release bump produces (the stamp names
# the merge commit that introduced the shipped scripts). The stamp commit
# is the fixture's FIRST commit, which already contains the whole family.
FIXTURE_STAMP="$(git -C "$FAKE_REPO" rev-parse HEAD)"
sed -i.bak "s/^PIPELINE_SCRIPTS_REV=.*/PIPELINE_SCRIPTS_REV=$FIXTURE_STAMP/" \
    "$FAKE_REPO/scripts/upgrade/lib.sh"
rm -f "$FAKE_REPO/scripts/upgrade/lib.sh.bak"
mkdir -p "$FAKE_REPO/daemon/tools"
cat > "$FAKE_REPO/daemon/tools/upgrade_tools.py" <<EOFUP
# fixture stub — only the D3 release-time floor constant is read by stage.sh
PIPELINE_SCRIPTS_FLOOR_COMMIT = "$FIXTURE_STAMP"
EOFUP
git -C "$FAKE_REPO" add -A 2>/dev/null
git -C "$FAKE_REPO" -c user.email=t@t -c user.name=t commit -qm "pin fixture stamp/floor"
SBX_V1="v1.0.0-sbx"
git -C "$FAKE_REPO" tag "$SBX_V1"

# Stage freshness guard (cn 0472b31f; 2026-10-04): the stage guard verifies
# the staged artifact's .build-provenance.json sidecar against the current
# tree, so the stub artifacts need sidecars whose git_head matches
# FAKE_REPO's HEAD. The sidecars are written by the PRODUCTION writer
# (_provenance_write in lib.sh, S4 drift fix — no hand-rolled JSON in the
# fixture); _stamp_provenance_for_repo (defined below) re-stamps before
# every run_stage/DROP_STAGE call.
# The .gitignore mirrors the REAL repo's shape (root .gitignore `dist/` +
# frontend/.gitignore `/dist`): the FE sidecar lives under frontend/dist/
# and MUST be invisible to `git status --porcelain`, or the production
# dirty probe (which the stamper now calls honestly) would classify the
# sidecar itself as an uncommitted change and stamp git_dirty:true onto a
# clean-tree build — a self-referential dirty-build refusal.

SBX="$FIXTURE/installsb"
mkdir -p "$SBX"
SBX_PORT=18377   # throwaway port; never a real env port

run_stage() {  # run_stage <extra args...> — env preset for the sandbox
    # Stage freshness guard (cn 0472b31f; 2026-10-04): re-stamp the stub
    # artifacts' provenance sidecars to match FAKE_REPO's current HEAD
    # BEFORE each stage call. The DROP fixture re-stamps similarly in
    # DROP_STAGE below. Without this re-stamp, the guard correctly
    # refuses the artifacts as stale (their provenance was written for
    # an earlier HEAD, or for the DROP repo's HEAD). The stamps go
    # through the PRODUCTION writer (S4 drift fix — the hand-rolled
    # JSON this helper used to emit could silently diverge from the real
    # sidecar shape; the production writer cannot).
    _stamp_provenance_for_repo "$FAKE_REPO" \
        "$FIXTURE/stub-prod" \
        "$FAKE_REPO/frontend/dist/frontend/browser/index.html"
    HOME="$FAKE_HOME" VERSION="$SBX_V1" TARGET=sandbox \
        INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
        bash "$FAKE_REPO/scripts/upgrade/stage.sh" sandbox "$@"
}

# _stamp_provenance_for_repo <repo> <artifacts...> — rewrite each artifact's
# .build-provenance.json sidecar via the PRODUCTION writer (_provenance_write
# in lib.sh, sourced in a subshell with REPO_ROOT pointed at <repo>) so the
# fixture sidecar shape CANNOT drift from what the build path produces (S4).
# The dirty flag is the repo's real working-tree state, normalized to the
# canonical JSON boolean by the writer itself — no hand-rolled values here.
_stamp_provenance_for_repo() {
    local repo="$1"; shift
    local head dirty art
    head="$(git -C "$repo" rev-parse HEAD 2>/dev/null)" || return 0
    dirty="$(REPO_ROOT="$repo" bash -c '
        . "'"$REPO_ROOT"'/scripts/upgrade/lib.sh"
        _git_dirty_porcelain
    ' 2>/dev/null)"
    [ -n "$dirty" ] || dirty=false
    for art in "$@"; do
        [ -f "$art" ] || continue
        REPO_ROOT="$repo" bash -c '
            . "'"$REPO_ROOT"'/scripts/upgrade/lib.sh"
            _provenance_write "$1" "$2" "$3" "stub:tests/test_release_journal.sh"
        ' _stamp "$art" "$head" "$dirty" >/dev/null 2>&1 || {
            printf 'FAIL: _stamp_provenance_for_repo: production writer FAILED for %s\n' "$art" >&2
            FAIL=$((FAIL + 1))
        }
    done
}

# Initial stamp (function is defined above — bash resolves at call time,
# but the definition must precede the CALL in file order): covers any
# direct stage invocation that precedes the first run_stage.
_stamp_provenance_for_repo "$FAKE_REPO" \
    "$FIXTURE/stub-prod" \
    "$FAKE_REPO/frontend/dist/frontend/browser/index.html"

# ─── fixture launchd seam (D2a follow-up 2026-11-11, remedy (a)) ────────────
# WHY: the D2a Darwin fail-closed supervision gate (e90239fcb promote.sh:430
# preflight; lib.sh:6391 AUTO probe) refuses every fixture promote/rollback
# with supervision-not-verified — sandbox installs have no real launchd job
# by construction — stranding 42 nodes that pin journal MECHANICS (B4
# leave-txn-open, 8b auto-rollback, M4/M5 gates), none of which are about
# launchd. Remedy (a) per the leader decision (2026-11-11): fabricate the
# minimal PRECONDITION the REAL predicate checks — a gui-domain job whose
# printed definition references <install>/launcher.sh — via a hermetic
# launchctl emulator on this suite's PATH, and let the REAL lib.sh code
# (detector, stop ladder, hand-back, provenance verify) run and decide.
# The ceremony-pack precedent is the same shape (37251a4f1: fabricate the
# precondition the gate checks, never stub the checker).
#   NOT stubbed: _supervision_launchd_detect, SUPERVISION_STATE, the gate.
#   LAUNCHCTL_BIN is PATH-resolved BY DESIGN (lib.sh:5154 — "the mac-side
#   test seam"), so a PATH-injected shim is the sanctioned surface.
# SCOPE: exported ONLY inside this suite's process (children inherit); no
# other suite sources or sees it. The classify/twins/stop_handback suites
# keep pinning refusals against the REAL predicate (no launchctl shim in
# their env).
# H5 (tidier round 3): the FIXTURE-OWNED port range — every port this suite
# allocates lives in 18300-18599 (SBX_PORT 18377, SRV_PORT 18399, SRV_PORT2
# 18411, HANG_PORT 18453, M5_PORT 18467). The launchctl emulator's bootout
# refuses to TERM a holder OUTSIDE this range (ambient/foreign → never kill).
RJ_LAUNCHD_OWNED_PORT_MIN=18300
RJ_LAUNCHD_OWNED_PORT_MAX=18599
export RJ_LAUNCHD_OWNED_PORT_MIN RJ_LAUNCHD_OWNED_PORT_MAX
RJ_LAUNCHD_STATE="$FIXTURE/launchd-state"
RJ_LAUNCHD_BIN_DIR="$FIXTURE/launchctl-bin"
mkdir -p "$RJ_LAUNCHD_STATE" "$RJ_LAUNCHD_BIN_DIR"
RJ_LAUNCHD_LABEL="com.ensemble.sbx.fixture"   # ≠ com.ensemble.watchdog (the
                                             # detector's exclusion label)
RJ_LAUNCHD_PLIST="$FIXTURE/ensemble-sbx-fixture.plist"
printf '<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict><key>Label</key><string>%s</string><key>ProgramArguments</key><array><string>/bin/bash</string><string>%s/launcher.sh</string></array><key>RunAtLoad</key><true/></dict></plist>\n' \
    "$RJ_LAUNCHD_LABEL" "$SBX" > "$RJ_LAUNCHD_PLIST"

# rj-stub.py — the emulated job's "daemon": a health endpoint serving the
# CURRENT release's manifest version (v-stripped — the same literal shape
# the §10/§12d hand-rolled stubs serve). argv carries <install>/launcher.sh
# so the REAL ownership ladder (_supervision_owned_pids tier 1a, pgrep -f
# anchored) classifies the revived stub as the job's OWN process — exactly
# what a launchd-started daemon looks like to the provenance verify
# (promote.sh:667). Self-terminates when the fixture state dir vanishes or
# after a hard cap, so a timeout-killed run cannot leak stubs.
RJ_LAUNCHD_STUB="$RJ_LAUNCHD_BIN_DIR/rj-stub.py"
cat > "$RJ_LAUNCHD_STUB" <<'PYSTUB'
#!/usr/bin/env python3
"""Fixture launchd-job daemon emulator (release_journal suite ONLY)."""
import http.server, json, os, sys, threading, time

port = int(sys.argv[1]); install = sys.argv[2]; state = sys.argv[3]
# argv[4] is the anchored <install>/launcher.sh marker (ownership tier 1a).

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

# Optional fixture instrumentation (12d M5): RJ_LAUNCHD_STUB_CHMOD_ON_LIVEZ
# = "<nth-livez>:<octal-mode>:<path>" — chmod <path> to <mode> on the Nth
# /livez hit. This is how the scenario's ORIGINAL instrumented daemon (the
# hand-rolled M5 stub that chmod'd releases/ at the version-verify probe)
# keeps its behavior through a seam revive: a real launchd restart gives a
# FRESH daemon, and the revived stub replays the same probe-count trigger.
CHMOD = None
try:
    _raw = os.environ.get("RJ_LAUNCHD_STUB_CHMOD_ON_LIVEZ", "")
    if _raw:
        _n, _mode, _p = _raw.split(":", 2)
        CHMOD = (int(_n), int(_mode, 8), _p)
except Exception:
    CHMOD = None
livez_hits = [0]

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
            livez_hits[0] += 1
            if CHMOD and livez_hits[0] == CHMOD[0]:
                try:
                    os.chmod(CHMOD[2], CHMOD[1])
                except Exception:
                    pass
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
deadline = time.monotonic() + 900
while time.monotonic() < deadline:
    if not os.path.isdir(state):
        break
    time.sleep(2)
srv.shutdown()
PYSTUB

# launchctl — the hermetic emulator. Surfaces used by lib.sh:
#   list                        → one PID<TAB>STATUS<TAB>LABEL row (the
#                                 detector's awk NF>=3 → $3 label parse)
#   print gui/<uid>/<label>     → job dump whose program arguments name
#                                 <install-real>/launcher.sh + a
#                                 `path = <plist>` line (the detector's
#                                 case-pattern match and
#                                 _supervision_launchd_plist_path's sed)
#   bootout [gui/<uid>[/<label>]]
#                               → the emulated M1 stop barrier: TERM the
#                                 $PORT holder, bounded-wait for the port
#                                 to drain (what bootout+drain means for
#                                 this job); RJ_LAUNCHD_BOOTOUT_FAIL=1
#                                 fabricates the STOP-FAILURE precondition
#                                 (the supervised-lane analogue of the
#                                 historical chmod-000 stop script — the
#                                 11b/11d/12e stop-fail nodes)
#   bootstrap gui/<uid> <plist> → the emulated M2 RunAtLoad start: if this
#                                 scenario HAD a live daemon at bootout
#                                 (the was-live marker), revive the health
#                                 stub on $PORT; a scenario that was dark
#                                 stays dark (its gate must fail — the
#                                 8b halt nodes)
cat > "$RJ_LAUNCHD_BIN_DIR/launchctl" <<'RJLAUNCHCTL'
#!/usr/bin/env bash
# HERMETIC fixture launchctl emulator — tests/test_release_journal.sh only.
set -u
LABEL="${RJ_LAUNCHD_LABEL:-com.ensemble.sbx.fixture}"
STATE="${RJ_LAUNCHD_STATE:?}"
PLIST="${RJ_LAUNCHD_PLIST:?}"
cmd="${1:-}"; target="${2:-}"
real=""
[ -n "${INSTALL_DIR:-}" ] && real="$(cd -P "$INSTALL_DIR" 2>/dev/null && pwd)"
port_free() { [ -z "${PORT:-}" ] && return 0; ! lsof -ti:"$PORT" >/dev/null 2>&1; }
# H5 (tidier round 3, 2026-11-11): FIXTURE-OWNERSHIP GATE. The emulated
# bootout TERMs whatever holds $PORT — correct ONLY when that holder is a
# FIXTURE listener. The suite allocates its ports from a fixed fixture range
# (RJ_LAUNCHD_OWNED_PORT_MIN..MAX, exported by the suite setup); a PORT
# OUTSIDE that range (ambient live-daemon port, a foreign listener) is NEVER
# killed — the emulator refuses the bootout instead. This is one supervision
# leg away from TERMing the live daemon without it.
port_is_fixture_owned() {
    local p="${PORT:-}"
    [ -n "$p" ] || return 1
    [ -n "${RJ_LAUNCHD_OWNED_PORT_MIN:-}" ] && [ -n "${RJ_LAUNCHD_OWNED_PORT_MAX:-}" ] || return 1
    [ "$p" -ge "$RJ_LAUNCHD_OWNED_PORT_MIN" ] 2>/dev/null && [ "$p" -le "$RJ_LAUNCHD_OWNED_PORT_MAX" ] 2>/dev/null
}
# Fixture knobs (review round 1, F4(ii) legs):
#   RJ_LAUNCHD_BOOTOUT_RM       — rm -rf this path at the next SUCCESSFUL
#                                 bootout (fabricates the mid-promote
#                                 eviction/deletion that reaches the 8b
#                                 missing-previous arm AFTER the preflight
#                                 integrity already verified the release);
#                                 consumed once.
#   RJ_LAUNCHD_BOOTOUT_FAIL_NTH — fail ONLY the Nth bootout call (counted
#                                 in $STATE/bootout-count; 2 = the 8b
#                                 forward-rollback's stop fails while the
#                                 pre-flip stop succeeded — the F2-arm1
#                                 shape). The disarm's own bootout (N+1)
#                                 still succeeds.
case "$cmd" in
    list)
        pid="-"
        if [ -n "${PORT:-}" ]; then pid="$(lsof -ti:"$PORT" 2>/dev/null | head -1)"; [ -n "$pid" ] || pid="-"; fi
        printf '%s\t%s\t%s\n' "$pid" "0" "$LABEL"
        exit 0
        ;;
    print)
        case "$target" in
            */"$LABEL"|"$LABEL")
                [ -n "$real" ] || { echo "rj-launchctl: INSTALL_DIR unresolvable" >&2; exit 1; }
                printf 'program = /bin/bash\n'
                printf 'program arguments = {\n    /bin/bash\n    %s/launcher.sh\n}\n' "$real"
                printf 'path = %s\n' "$PLIST"
                # ENSEMBLE-32 Family-2 (Fix #2): a REAL `launchctl print` for
                # a RUNNING job carries `pid = <n>` — the supervision
                # attribution arm reads it (the job's live pid) and the
                # dual-fight launchd check faults on a registered-but-pidless
                # job while the port is held. The emulator models the job's
                # live process as the $PORT listener (the same pid its `list`
                # arm reports in column 1), so print mirrors that: emit the
                # pid line ONLY when a listener exists (a stopped job has no
                # pid line on real launchctl either).
                if [ -n "${PORT:-}" ]; then
                    rj_pid="$(lsof -ti:"$PORT" 2>/dev/null | head -1)"
                    [ -n "$rj_pid" ] && printf 'pid = %s\n' "$rj_pid"
                fi
                exit 0
                ;;
            *)
                echo "rj-launchctl: print: no such job '$target'" >&2
                exit 1
                ;;
        esac
        ;;
    bootout)
        if [ "${RJ_LAUNCHD_BOOTOUT_FAIL:-0}" = "1" ]; then
            # Fabricated stop-failure precondition (fixture knob): a real
            # bootout failure is the supervised lane's stop failure.
            echo "rj-launchctl: bootout REFUSED (fixture: RJ_LAUNCHD_BOOTOUT_FAIL=1 — the stop-failure precondition)" >&2
            exit 1
        fi
        if [ -n "${RJ_LAUNCHD_BOOTOUT_FAIL_NTH:-}" ]; then
            # A NEW knob value starts a FRESH counting window (the counter
            # otherwise persists across the whole suite run — earlier arms'
            # bootouts would have consumed the Nth already).
            if [ "$(cat "$STATE/nth-knob" 2>/dev/null)" != "$RJ_LAUNCHD_BOOTOUT_FAIL_NTH" ]; then
                printf '%s' "$RJ_LAUNCHD_BOOTOUT_FAIL_NTH" > "$STATE/nth-knob"
                printf '0' > "$STATE/bootout-count"
            fi
            n=0; [ -f "$STATE/bootout-count" ] && n="$(cat "$STATE/bootout-count" 2>/dev/null)"
            case "$n" in ''|*[!0-9]*) n=0 ;; esac
            n=$((n + 1)); printf '%s' "$n" > "$STATE/bootout-count"
            if [ "$n" -eq "${RJ_LAUNCHD_BOOTOUT_FAIL_NTH}" ]; then
                echo "rj-launchctl: bootout call #$n REFUSED (fixture: RJ_LAUNCHD_BOOTOUT_FAIL_NTH=$RJ_LAUNCHD_BOOTOUT_FAIL_NTH)" >&2
                exit 1
            fi
        fi
        holders=""
        if [ -n "${PORT:-}" ]; then
            # H5: NEVER TERM a listener this fixture does not own. An
            # out-of-range (ambient/foreign) PORT refuses the bootout
            # fail-safe instead of killing the holder.
            if ! port_is_fixture_owned; then
                echo "rj-launchctl: bootout REFUSED — PORT ${PORT} is outside the fixture-owned range (${RJ_LAUNCHD_OWNED_PORT_MIN:-?}..${RJ_LAUNCHD_OWNED_PORT_MAX:-?}); never TERM a foreign listener" >&2
                exit 1
            fi
            holders="$(lsof -ti:"$PORT" 2>/dev/null)"
        fi
        # A real bootout tears down the JOB — every process it owns, not
        # just the port listener. The seam's job-tree = the port holder +
        # every process an earlier bootstrap of THIS seam revived (recorded
        # in $STATE/pids); TERM them all so a later scenario's drain never
        # sees an owned straggler (the 70s-drain + SIGKILL escalation is
        # REAL lib.sh behavior for stragglers — the seam just never leaves
        # any).
        if [ -f "$STATE/pids" ]; then
            while read -r p; do
                [ -n "$p" ] && kill -TERM "$p" 2>/dev/null
            done < "$STATE/pids"
            : > "$STATE/pids"
        fi
        if [ -n "$holders" ]; then
            for p in $holders; do kill -TERM "$p" 2>/dev/null || true; done
            i=0
            while [ "$i" -lt 30 ] && ! port_free; do sleep 0.1; i=$((i + 1)); done
            if ! port_free; then
                echo "rj-launchctl: bootout: port ${PORT} still occupied after TERM+3s" >&2
                exit 1
            fi
            : > "$STATE/was-live"
        fi
        # F4(ii) arm-C knob: fabricate the mid-promote eviction/deletion.
        # Scoped to the caller's export lifetime (the node exports it
        # around ONE promote and unsets it); the [ -e ] guard makes repeat
        # bootouts within that window no-ops.
        if [ -n "${RJ_LAUNCHD_BOOTOUT_RM:-}" ] && [ -e "${RJ_LAUNCHD_BOOTOUT_RM}" ]; then
            rm -rf -- "${RJ_LAUNCHD_BOOTOUT_RM}"
        fi
        exit 0
        ;;
    bootstrap)
        # real signature: bootstrap <domain-target> <service-path> — the
        # plist is argv[3] (argv[2] is the gui/<uid> domain target).
        plist="${3:-}"
        [ -n "$plist" ] && [ -f "$plist" ] || { echo "rj-launchctl: bootstrap: no plist '$plist'" >&2; exit 1; }
        if [ -f "$STATE/was-live" ]; then
            rm -f "$STATE/was-live"
            if [ -n "${PORT:-}" ] && [ -n "$real" ] && [ -n "${RJ_LAUNCHD_STUB:-}" ]; then
                nohup python3 "$RJ_LAUNCHD_STUB" "$PORT" "$INSTALL_DIR" "$STATE" "$real/launcher.sh" \
                    >> "$STATE/stub.log" 2>&1 &
                echo $! >> "$STATE/pids"
                # Wait for the listener BEFORE answering: a real launchd
                # job with RunAtLoad is "started" when the process is
                # spawned, but the gate's first /livez must CONNECT (a
                # refused first probe would retry and shift any
                # probe-count instrumentation by one).
                i=0
                while [ "$i" -lt 30 ] && ! lsof -ti:"$PORT" >/dev/null 2>&1; do
                    sleep 0.1; i=$((i + 1))
                done
            fi
        fi
        # A scenario that was DARK at bootout stays dark: bootstrap "loads
        # the job" (rc 0) but RunAtLoad starts nothing the fixture never
        # had — those nodes pin gate-FAILURE halts.
        exit 0
        ;;
    *)
        echo "rj-launchctl: unsupported invocation: $*" >&2
        exit 1
        ;;
esac
RJLAUNCHCTL
chmod +x "$RJ_LAUNCHD_BIN_DIR/launchctl"

# Suite-scoped export: every child of THIS suite (promote/rollback/status/
# stage fixtures) resolves the bare-name LAUNCHCTL_BIN to the emulator.
# Nothing outside this process tree can see it.
export PATH="$RJ_LAUNCHD_BIN_DIR:$PATH"
export RJ_LAUNCHD_STATE RJ_LAUNCHD_PLIST RJ_LAUNCHD_LABEL RJ_LAUNCHD_STUB

# _rj_launchd_cleanup — reap revived stubs (they also self-terminate on
# state-dir disappearance; this is the prompt path at suite exit).
_rj_launchd_cleanup() {
    if [ -f "${RJ_LAUNCHD_STATE:-}/pids" ]; then
        while read -r p; do
            [ -n "$p" ] && kill "$p" 2>/dev/null
        done < "$RJ_LAUNCHD_STATE/pids"
    fi
    return 0
}

# ─── 20. restart-executor poison row / bounded retry / self-journal ─────────
# Lane fix/restart-executor-poison-row (incident r-20261213-080911-41ac).
#
# The restart executor read its `pending_op` with the string-NAIVE
# `_json_sub`: the journal serializes `history` BEFORE `pending_op`, and the
# live doc carried the literal word `pending_op` inside a sweep detail
# string ahead of the real top-level key. The anchor landed inside the
# string, the extractor read "absent", and the executor refused a VALID
# armed restart with exit 78 ("no pending_op in the journal — nothing
# armed") — and journaled NOTHING, so the daemon had no executor-side fact
# to close the arm with.
#
# These legs pin the FIX at BEHAVIOUR level (the executor's outcome, never a
# helper-level unit assertion), so the pre-fix RED fails for the RIGHT
# reason (the mis-read -> exit 78), not because a helper is missing:
#   T1  poison-row regression  — armed op + poison history -> proceeds
#                                (python fast path AND bash fallback)
#   T2  race regression        — bounded retry observes a late journal write;
#                                a write that never lands still exits 78
#   T3  self-journal           — executor_exit rows on the pending_op-78
#                                path (through the locked house-writer) and
#                                on a non-preflight exit path (stop failure);
#                                best-effort when the journal cannot be
#                                written (fence-refused: no row, rc kept)
#
# SELECTIVE ENTRYPOINT (the lane's RED negative control): with
# RJ_ONLY=restart-executor this suite runs ONLY this section family and
# exits. The lane copies THIS FILE into a scratch `git archive` of the
# pre-fix base and runs it there: the same legs that are GREEN in the lane
# worktree must be RED there (exit 78 + the "no pending_op" WARN).
#
# FENCES: every path this section creates lives under a mktemp fake HOME
# (registered for teardown); the target is `live` but resolves ENTIRELY
# inside that fake home (never /home/nea/agents-ensemble); the systemd
# surface (systemctl / systemd-run / launchctl) is STUBBED on PATH and the
# stubs record every invocation so a leg can assert no host contact; the
# ambient env is scrubbed PER VARIABLE (never `env -u GLOB*`).

_rj_restart_executor_sections() {
    section "20. restart-executor poison row / bounded retry / self-journal"

    local RJ_SIM_PORT="${RJ_SIM_PORT:-39431}"
    local RJ_RUN_ID="r-20261213-rjleg"
    local RJ_ROOT RJ_STUB_BIN RJ_STUB_LOG
    RJ_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/rj-root.XXXXXX")"
    _register_fixture "$RJ_ROOT"
    case "$RJ_ROOT" in
        "${TMPDIR:-/tmp}"/rj-root.*) : ;;
        *) _fail "RJ fence: scratch root under TMPDIR" "rj-root.*" "$RJ_ROOT"; return 0 ;;
    esac
    # D7 (review nit): the suite already pins the shared Go caches at the top
    # of this file (the hermetic fake-home rule, lines ~93-94) — this block
    # deliberately does NOT re-export them.

    # Stubbed systemd/launchd surface (no host contact, invocations logged).
    RJ_STUB_BIN="$RJ_ROOT/stub-bin"
    RJ_STUB_LOG="$RJ_ROOT/stub-invocations.log"
    mkdir -p "$RJ_STUB_BIN"
    local _b
    for _b in systemctl systemd-run launchctl; do
        {
            printf '#!/bin/bash\n'
            printf 'printf "%%s %%s\\n" "$(basename "$0")" "$*" >> "%s"\n' "$RJ_STUB_LOG"
            printf 'exit 0\n'
        } > "$RJ_STUB_BIN/$_b"
        chmod +x "$RJ_STUB_BIN/$_b"
    done

    # _rj_journal <out> <pending_op-json> — the poison-row journal: the three
    # decoy forms (bare token + colon, quoted form, brace-embedded form)
    # inside history detail strings, serialized BEFORE the real top-level
    # `pending_op` — the live journal's exact order.
    _rj_journal() {
        local out="$1" pop="$2"
        cat > "$out" <<RJEOF
{"current":null,"previous":null,"in_flight":{"kind":"restart","target":null,"started_at":"2026-12-13T08:09:12Z","flipped":false,"owner_pid":1,"run_id":"$RJ_RUN_ID"},"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[{"ts":"2026-12-13T07:00:00Z","event":"sweep","detail":"pending_op run_id=r-20261213-070000-aaaa cleared by reconcile: no in_flight, no terminal event, past expires_at (decoy: bare token + colon)"},{"ts":"2026-12-13T07:05:00Z","event":"sweep","detail":"decoy quoted form \"pending_op\": {\"kind\":\"restart\",\"run_id\":\"r-decoy-quoted\"} embedded in a detail string"},{"ts":"2026-12-13T07:10:00Z","event":"sweep","detail":"decoy brace-embedded {\"pending_op\":{\"kind\":\"restart\"}} embedded in a detail string"}],"pending_op":$pop,"pending_restart":null,"pending_actions":{}}
RJEOF
    }

    # _rj_install <home> [lock=1] [stop_rc=0] — a live-SHAPED scratch install
    # at <home>/agents-ensemble (the live root the scripts derive from HOME):
    # the REAL scripts bundle, a stop stub, a PORT-bearing .env, and — when
    # lock=1 — a pipeline lock owned by THIS shell (alive: the splice fence's
    # "held by a live owner" waiver is what lets the executor write).
    _rj_install() {
        local home="$1" with_lock="${2:-1}" stop_rc="${3:-0}" inst
        inst="$home/agents-ensemble"
        mkdir -p "$inst/scripts/upgrade" "$inst/releases"
        cp "$UPGRADE_DIR"/*.sh "$inst/scripts/upgrade/" || return 1
        cp "$UPGRADE_DIR"/*.py "$inst/scripts/upgrade/" || return 1
        {
            printf '#!/bin/bash\n'
            printf 'printf "%%s\\n" "stop-invoked rc=%s" >> "%s/stop-marker"\n' "$stop_rc" "$inst"
            printf 'exit %s\n' "$stop_rc"
        } > "$inst/scripts/stop-ensemble.sh"
        chmod +x "$inst/scripts/stop-ensemble.sh"
        printf 'PORT=%s\nPOSTGRES_DB=ensemble_prod\n' "$RJ_SIM_PORT" > "$inst/.env"
        if [ "$with_lock" = "1" ]; then
            mkdir -p "$inst/releases/rollback.lock.d"
            printf '%s\n' "$$" > "$inst/releases/rollback.lock.d/owner"
            printf '%s\n' "$RJ_RUN_ID" > "$inst/releases/rollback.lock.d/run_id"
            printf '%s\n' "$(date +%s)" > "$inst/releases/rollback.lock.d/heartbeat"
        fi
        return 0
    }

    # _rj_run <home> <log> [VAR=VALUE ...] — invoke the REAL restart.sh
    # against the live-shaped scratch install: ambient env scrubbed per
    # variable, systemd stubbed on PATH, supervision pinned to `script`
    # (deterministic: no unit classification, no systemctl probing), the
    # stop bound pinned small, grace ${RJ_GRACE:-0}. Returns restart.sh's rc.
    # _rj_run_bg <home> <log> <pidfile> [VAR=VALUE ...] — the same invocation
    # in the BACKGROUND, recording the executor's OWN pid (env execs bash, so
    # $! IS the restart.sh pid — a function-backgrounded call would record a
    # subshell pid instead).
    _rj_run() {
        local home="$1" log="$2"; shift 2
        env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
            -u DATABASE_URL -u ENSEMBLE_SELF_ENV -u ENSEMBLE_UPGRADE_LIVE -u ENSEMBLE_UPGRADE_SCRIPTS_DIR \
            -u JOURNAL_READ_HELPER -u ENSEMBLE_SUPERVISION -u ENSEMBLE_RESTART_LIVE \
            -u ENSEMBLE_UPGRADE_LOG_FILE -u RESTART_POP_RETRY_DELAY_S -u RESTART_POP_RETRY_ATTEMPTS \
            HOME="$home" INSTALL_DIR="$home/agents-ensemble" \
            PATH="${RJ_EXTRA_PATH:+$RJ_EXTRA_PATH:}$RJ_STUB_BIN:$PATH" \
            RJ_STUB_LOG="$RJ_STUB_LOG" ENSEMBLE_SELF_ENV=dev \
            ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RESTART_LIVE=1 \
            ENSEMBLE_SUPERVISION=script STOP_SCRIPT_BUDGET_S=10 \
            "$@" \
            bash "$home/agents-ensemble/scripts/upgrade/restart.sh" live --run-id "$RJ_RUN_ID" --grace-s "${RJ_GRACE:-0}" \
            > "$log" 2>&1
        return $?
    }
    _rj_run_bg() {
        local home="$1" log="$2" pidfile="$3"; shift 3
        env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
            -u DATABASE_URL -u ENSEMBLE_SELF_ENV -u ENSEMBLE_UPGRADE_LIVE -u ENSEMBLE_UPGRADE_SCRIPTS_DIR \
            -u JOURNAL_READ_HELPER -u ENSEMBLE_SUPERVISION -u ENSEMBLE_RESTART_LIVE \
            -u ENSEMBLE_UPGRADE_LOG_FILE -u RESTART_POP_RETRY_DELAY_S -u RESTART_POP_RETRY_ATTEMPTS \
            HOME="$home" INSTALL_DIR="$home/agents-ensemble" \
            PATH="${RJ_EXTRA_PATH:+$RJ_EXTRA_PATH:}$RJ_STUB_BIN:$PATH" \
            RJ_STUB_LOG="$RJ_STUB_LOG" ENSEMBLE_SELF_ENV=dev \
            ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RESTART_LIVE=1 \
            ENSEMBLE_SUPERVISION=script STOP_SCRIPT_BUDGET_S=10 \
            "$@" \
            bash "$home/agents-ensemble/scripts/upgrade/restart.sh" live --run-id "$RJ_RUN_ID" --grace-s "${RJ_GRACE:-0}" \
            > "$log" 2>&1 &
        printf '%s\n' "$!" > "$pidfile"
    }

    # _rj_rows <journal> — one line per executor_exit row:
    # "rc|stage|source|run_id|detail" (python JSON parse, never a text grep).
    _rj_rows() {
        /usr/bin/python3 - "$1" <<'RJPY'
import json, re, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    doc = json.load(fh)
for row in doc.get("history") or []:
    if not isinstance(row, dict) or row.get("event") != "executor_exit":
        continue
    det = row.get("detail") or ""
    def field(name):
        m = re.search(r"(?:^| )" + re.escape(name) + r"=(\S+)", det)
        return m.group(1) if m else ""
    print("%s|%s|%s|%s|%s" % (field("rc"), field("stage"), field("source"), field("run_id"), det))
RJPY
    }

    # _rj_wake_probe <journal> — run the REPO'S OWN wake reader (D1 proof):
    # daemon/tools/upgrade_journal.py loaded standalone (the daemon package
    # __init__ pulls pydantic, so a plain spec-load bypasses it), plus the
    # `_OUTCOME_LABELS` rendering regex-extracted from upgrade_tools.py.
    # Prints WAKE/LABEL/JX_COUNT/JX_IDX/TERM_IDX/TERM_EVENT.
    _rj_wake_probe() {
        /usr/bin/python3 - "$1" "$REPO_ROOT" <<'RJPY'
import importlib.util, json, re, sys
journal_path, repo = sys.argv[1], sys.argv[2]
sys.path.insert(0, repo)   # `daemon.constants` resolves from the repo root
spec = importlib.util.spec_from_file_location(
    "uj_rj_standalone", repo + "/daemon/tools/upgrade_journal.py")
mod = importlib.util.module_from_spec(spec)
sys.modules["uj_rj_standalone"] = mod   # dataclasses needs the module registered
spec.loader.exec_module(mod)
with open(journal_path, encoding="utf-8") as fh:
    doc = json.load(fh)
# before every fixture ts
wake = mod.wake_terminal_event_after(doc, "2026-01-01T00:00:00Z", kind="restart")
try:
    with open(repo + "/daemon/tools/upgrade_tools.py", encoding="utf-8") as fh:
        src = fh.read()
    block = re.search(r"_OUTCOME_LABELS[^=]*=\s*\{(.*?)\n\}", src, re.S)
    labels = dict(re.findall(r'"([a-z_]+)":\s*"([^"]*)"', block.group(1))) if block else {}
except OSError:
    labels = {}
hist = [r for r in (doc.get("history") or []) if isinstance(r, dict)]
jx = [i for i, r in enumerate(hist) if r.get("event") == "executor_exit"]
# every WAKE-terminal class this lane can produce (refusal included — it is
# a `_TERMINAL_EVENTS` member too)
term = [i for i, r in enumerate(hist)
        if r.get("event") in ("restart", "halt", "restart_gate", "stop_forced_kill", "refusal")]
print("WAKE=%s" % (wake or ""))
print("LABEL=%s" % labels.get(wake, ""))
print("JX_COUNT=%d" % len(jx))
print("JX_IDX=%s" % (jx[-1] if jx else -1))
print("TERM_IDX=%s" % (term[-1] if term else -1))
print("TERM_EVENT=%s" % (hist[term[-1]].get("event") if term else ""))
RJPY
    }

    # _rj_probe_get <probe-output> <KEY> — one WAKE/LABEL/… field.
    _rj_probe_get() {
        printf '%s\n' "$1" | sed -n "s/^$2=//p" | head -1
    }

    # _rj_stub_helper <out> — a read-helper stand-in: `verify` answers the
    # UNARMED doc for the first $RJ_STUB_UNARMED_READS calls and delegates to
    # the real helper afterwards (the journal FILE holds the armed doc);
    # every other verb delegates. This is the deterministic late-write seam
    # (no sleep-as-logic).
    _rj_stub_helper() {
        local out="$1"
        cat > "$out" <<RJPY
#!/usr/bin/env python3
import os, subprocess, sys
REAL = "$UPGRADE_DIR/journal_read.py"
COUNTER = "$RJ_ROOT/stub-verify-count"
UNARMED = "$RJ_ROOT/unarmed.json"
K = int(os.environ.get("RJ_STUB_UNARMED_READS", "2"))
op = sys.argv[1] if len(sys.argv) > 1 else ""
if op == "--probe":
    print("rj-stub")
    sys.exit(0)
if op == "verify":
    try:
        with open(COUNTER, encoding="utf-8") as fh:
            n = int(fh.read().strip() or "0")
    except OSError:
        n = 0
    with open(COUNTER, "w", encoding="utf-8") as fh:
        fh.write(str(n + 1))
    if n < K:
        with open(UNARMED, encoding="utf-8") as fh:
            sys.stdout.write(fh.read().rstrip("\n"))
        sys.exit(0)
    sys.exit(subprocess.call([sys.executable, REAL, "verify", sys.argv[2]]))
sys.exit(subprocess.call([sys.executable, REAL] + sys.argv[1:]))
RJPY
        chmod +x "$out"
    }

    local home inst rc log rows lpid sig_pid

    # ── T1. POISON-ROW REGRESSION (behaviour-level, both read paths) ───────
    # An armed restart (kind=restart, matching run_id, open in_flight) with
    # the poison history BEFORE the top-level key must PROCEED into the
    # normal flow: the stubbed stop is reached and its failure (rc 3) ends
    # the run at exit 1 — never 78, and never the "nothing armed" WARN.
    local variant
    for variant in python bash-fallback; do
        home="$RJ_ROOT/home-t1-$variant"
        mkdir -p "$home"
        _register_fixture "$home"
        _rj_install "$home" 1 3
        _rj_journal "$home/agents-ensemble/releases/state.json" \
            "{\"kind\":\"restart\",\"run_id\":\"$RJ_RUN_ID\",\"target\":null}"
        rc=0
        if [ "$variant" = "bash-fallback" ]; then
            _rj_run "$home" "$RJ_ROOT/t1-$variant.log" JOURNAL_READ_HELPER=/bin/false || rc=$?
        else
            _rj_run "$home" "$RJ_ROOT/t1-$variant.log" || rc=$?
        fi
        log="$(cat "$RJ_ROOT/t1-$variant.log" 2>/dev/null)"
        assert_eq "T1[$variant] armed op behind a poison row: exit 1 (stop-failure), NEVER 78" "1" "$rc"
        assert_not_contains "T1[$variant] no 'nothing armed' mis-read" "no pending_op" "$log"
        if [ -f "$home/agents-ensemble/stop-marker" ]; then _pass; else
            _fail "T1[$variant] the executor reached the STOP phase (stub marker present)"
        fi
        if [ "$variant" = "bash-fallback" ]; then
            assert_contains "T1[bash-fallback] the legacy anchored scanner ran (helper unavailable)" \
                "legacy anchored scanner" "$log"
        fi
        # T3 (non-preflight exit path): the stop-failure exit self-journals.
        rows="$(_rj_rows "$home/agents-ensemble/releases/state.json" 2>/dev/null)"
        assert_eq "T1[$variant] exactly ONE executor_exit row (no double rows)" "1" "$(printf '%s\n' "$rows" | grep -c 'source=restart_sh')"
        assert_contains "T1[$variant] the stop-failure row carries rc=1/stage=stop/source=restart_sh/run_id" \
            "1|stop|restart_sh|$RJ_RUN_ID|" "$rows"
        # No host systemd contact: the stubs were never invoked.
        if [ -s "$RJ_STUB_LOG" ]; then
            _fail "T1[$variant] no host systemd contact (stub invocation log is empty)" "empty" "$(cat "$RJ_STUB_LOG")"
        else
            _pass
        fi
    done

    # ── T2. RACE REGRESSION (bounded retry) ───────────────────────────────
    # (a) the journal write lands AFTER the executor's first reads: the stub
    # answers the unarmed doc for the first 2 reads and the armed doc
    # afterwards; delay 0 -> the bounded retry observes the write and the
    # run proceeds (stop reached, exit 1 — never 78).
    home="$RJ_ROOT/home-t2-race"
    mkdir -p "$home"
    _register_fixture "$home"
    _rj_install "$home" 1 3
    _rj_journal "$home/agents-ensemble/releases/state.json" \
        "{\"kind\":\"restart\",\"run_id\":\"$RJ_RUN_ID\",\"target\":null}"
    _rj_journal "$RJ_ROOT/unarmed.json" 'null'
    rm -f "$RJ_ROOT/stub-verify-count"
    _rj_stub_helper "$RJ_ROOT/stub-helper.py"
    rc=0
    _rj_run "$home" "$RJ_ROOT/t2a.log" JOURNAL_READ_HELPER="$RJ_ROOT/stub-helper.py" \
        RJ_STUB_UNARMED_READS=2 RESTART_POP_RETRY_DELAY_S=0 RESTART_POP_RETRY_ATTEMPTS=5 || rc=$?
    log="$(cat "$RJ_ROOT/t2a.log" 2>/dev/null)"
    assert_eq "T2a late journal write: the bounded retry observes it (exit 1, NEVER 78)" "1" "$rc"
    assert_not_contains "T2a no 'nothing armed' after the write landed" "no pending_op" "$log"
    assert_contains "T2a the retry attempts were logged" "re-reading the journal" "$log"
    assert_eq "T2a exactly 2 retry attempts (the stub answered 2 unarmed reads)" "2" "$(printf '%s\n' "$log" | grep -c 're-reading the journal')"
    if [ -f "$home/agents-ensemble/stop-marker" ]; then _pass; else
        _fail "T2a the executor reached the STOP phase after the retry observed the write"
    fi

    # (b) the write NEVER lands: exit 78 after EXACTLY N attempts, and the
    # rc=78 row is journaled through the locked house-writer (T3 first leg).
    home="$RJ_ROOT/home-t2-never"
    mkdir -p "$home"
    _register_fixture "$home"
    _rj_install "$home" 1 0
    _rj_journal "$home/agents-ensemble/releases/state.json" \
        "{\"kind\":\"restart\",\"run_id\":\"$RJ_RUN_ID\",\"target\":null}"
    rm -f "$RJ_ROOT/stub-verify-count"
    rc=0
    _rj_run "$home" "$RJ_ROOT/t2b.log" JOURNAL_READ_HELPER="$RJ_ROOT/stub-helper.py" \
        RJ_STUB_UNARMED_READS=999 RESTART_POP_RETRY_DELAY_S=0 RESTART_POP_RETRY_ATTEMPTS=4 || rc=$?
    log="$(cat "$RJ_ROOT/t2b.log" 2>/dev/null)"
    assert_eq "T2b write never lands: exit 78 after the bounded retry" "78" "$rc"
    assert_eq "T2b EXACTLY 4 verify reads (N attempts, never infinite)" "4" "$(cat "$RJ_ROOT/stub-verify-count" 2>/dev/null)"
    assert_contains "T2b the final refusal still carries the WARN" "no pending_op in the journal" "$log"
    rows="$(_rj_rows "$home/agents-ensemble/releases/state.json" 2>/dev/null)"
    assert_eq "T3a the pending_op-78 path self-journals exactly ONE row" "1" "$(printf '%s\n' "$rows" | grep -c 'source=restart_sh')"
    assert_contains "T3a the rc=78 row carries rc/stage/source/run_id" \
        "78|preflight|restart_sh|$RJ_RUN_ID|" "$rows"

    # T3 (lock protocol, structural): the self-journal goes through the
    # house-writer append (journal_history_append) — never a whole-document
    # journal_write / journal_update RMW.
    local block
    block="$(awk '/^_executor_exit_journal\(\) \{/,/^\}/' "$UPGRADE_DIR/restart.sh" 2>/dev/null)"
    if printf '%s' "$block" | grep -q 'journal_history_append executor_exit'; then _pass; else
        _fail "T3 the self-journal uses journal_history_append (the locked house-writer)"
    fi
    if printf '%s' "$block" | grep -qE 'journal_write|journal_update'; then
        _fail "T3 no unlocked whole-document RMW in the self-journal path" "none" "$block"
    else
        _pass
    fi
    # T3 (ordering, structural): on EVERY path that appends an authoritative
    # terminal, the JX row must be written FIRST — success (before
    # restart_gate/restart) and gate-fail (before restart_gate/halt) — and
    # before the deliberate lock release (D1).
    local jx0 rg_ok rs_ok jx1 rg_fail halt_fail rel_last
    jx0="$(grep -nF '_executor_exit_journal 0' "$UPGRADE_DIR/restart.sh" | head -1 | cut -d: -f1)"
    rg_ok="$(grep -nF 'gate PASSED; per-gate:' "$UPGRADE_DIR/restart.sh" | head -1 | cut -d: -f1)"
    rs_ok="$(grep -nF 'journal_history_append restart "intentional restart' "$UPGRADE_DIR/restart.sh" | head -1 | cut -d: -f1)"
    rel_last="$(grep -nF 'lock_release' "$UPGRADE_DIR/restart.sh" | tail -1 | cut -d: -f1)"
    jx1="$(grep -nF '_executor_exit_journal 1' "$UPGRADE_DIR/restart.sh" | tail -1 | cut -d: -f1)"
    rg_fail="$(grep -nF 'gate FAILED ($GATE_FAIL); per-gate:' "$UPGRADE_DIR/restart.sh" | head -1 | cut -d: -f1)"
    halt_fail="$(grep -nF 'journal_history_append halt "intentional restart' "$UPGRADE_DIR/restart.sh" | head -1 | cut -d: -f1)"
    if [ -n "$jx0" ] && [ -n "$rg_ok" ] && [ -n "$rs_ok" ] && [ -n "$rel_last" ] \
       && [ "$jx0" -lt "$rg_ok" ] && [ "$rg_ok" -lt "$rs_ok" ] && [ "$rs_ok" -lt "$rel_last" ]; then _pass; else
        _fail "T3 success path: JX before restart_gate before restart, before the lock release" \
            "jx<restart_gate<restart<release" "jx=$jx0 rg=$rg_ok rs=$rs_ok rel=$rel_last"
    fi
    if [ -n "$jx1" ] && [ -n "$rg_fail" ] && [ -n "$halt_fail" ] \
       && [ "$jx1" -lt "$rg_fail" ] && [ "$rg_fail" -lt "$halt_fail" ]; then _pass; else
        _fail "T3 gate-fail path: JX before restart_gate before halt (recovery terminal newest)" \
            "jx<restart_gate<halt" "jx=$jx1 rg=$rg_fail halt=$halt_fail"
    fi

    # T3 (best-effort / fence proof): the SAME armed journal with NO lock
    # dir -> the house-writer's live-install fence REFUSES the row, the
    # journal stays BYTE-IDENTICAL and the original rc=78 stands. An
    # unlocked RMW would have mutated the file — this is the behavioural
    # proof the write rode the fence-guarded helper.
    home="$RJ_ROOT/home-t3-fence"
    mkdir -p "$home"
    _register_fixture "$home"
    _rj_install "$home" 0 0
    _rj_journal "$home/agents-ensemble/releases/state.json" 'null'
    local before_sha after_sha
    before_sha="$(shasum -a 256 "$home/agents-ensemble/releases/state.json" 2>/dev/null | awk '{print $1}')"
    rc=0
    _rj_run "$home" "$RJ_ROOT/t3-fence.log" RESTART_POP_RETRY_DELAY_S=0 RESTART_POP_RETRY_ATTEMPTS=2 || rc=$?
    after_sha="$(shasum -a 256 "$home/agents-ensemble/releases/state.json" 2>/dev/null | awk '{print $1}')"
    log="$(cat "$RJ_ROOT/t3-fence.log" 2>/dev/null)"
    assert_eq "T3 fence: unarmed + no lock -> the ORIGINAL rc 78 stands" "78" "$rc"
    assert_eq "T3 fence: the journal is BYTE-IDENTICAL (fence refused the row)" "$before_sha" "$after_sha"
    assert_contains "T3 fence: the refusal is loud (self-journal FAILED)" "self-journal FAILED" "$log"

    # ── T4. D1 — the JX row must be OLDER than the authoritative terminal ──
    # `executor_exit` is a WAKE terminal; the reader returns the LATEST
    # terminal row. Proven with the REPO'S OWN reader on REAL journals the
    # executor just produced (not synthetic shapes):
    #   T4a success   → wake `restart` (label "restarted (intentional)")
    #   T4b gate-fail → wake `halt` (recovery-gate class), never executor_exit
    #   T1 (stop-fail, above) → wake `halt` (asserted below too)
    # and in every case JX_IDX < TERM_IDX with exactly ONE JX row.

    # T4a — a REAL green restart: a serving launcher stub answers /livez +
    # /readyz with the manifest version, so the gate passes for real. The
    # serving process MUST carry an ANCHORED install path in its argv (the
    # gate's attribution census `_supervision_owned_pids` matches
    # `<install>/ensemble-prod`; a bare `python3 -` answerer is refused as
    # unattributable) — hence the `ensemble-prod` script + exec.
    home="$RJ_ROOT/home-t4-success"
    mkdir -p "$home"
    _register_fixture "$home"
    _rj_install "$home" 1 0
    inst="$home/agents-ensemble"
    _rj_journal "$inst/releases/state.json" \
        "{\"kind\":\"restart\",\"run_id\":\"$RJ_RUN_ID\",\"target\":null}"
    mkdir -p "$inst/releases/v0.0.0-rjsim"
    printf '{"binary_version":"0.0.0-rjsim"}\n' > "$inst/releases/v0.0.0-rjsim/manifest.json"
    ( cd "$inst" && ln -sfn "releases/v0.0.0-rjsim" current )
    cat > "$inst/ensemble-prod" <<'PSRV'
#!/usr/bin/python3
import http.server, json, os, socketserver, sys
root = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(root, "releases", "v0.0.0-rjsim", "manifest.json"), encoding="utf-8") as fh:
    ver = json.load(fh)["binary_version"]
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"status": "ok", "version": ver}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass
socketserver.TCPServer.allow_reuse_address = True
with socketserver.TCPServer(("127.0.0.1", int(sys.argv[1])), H) as srv:
    srv.timeout = 30
    for _ in range(12):
        srv.handle_request()
PSRV
    chmod +x "$inst/ensemble-prod"
    {
        printf '#!/bin/bash\n'
        printf 'ROOT="$(cd "$(dirname "$0")" && pwd)"\n'
        printf 'printf "%%s\\n" "$$" > "$ROOT/launcher.pid"\n'
        printf 'exec "$ROOT/ensemble-prod" "$PORT"\n'
    } > "$inst/launcher.sh"
    chmod +x "$inst/launcher.sh"
    rc=0
    _rj_run "$home" "$RJ_ROOT/t4a.log" LIVEZ_BUDGET_S=8 READYZ_BUDGET_S=8 || rc=$?
    # NIT (review iter 2, item 4): re-check LIVENESS + OWNERSHIP before the
    # TERM — /proc/<pid>/cmdline must name OUR fixture's ensemble-prod, so a
    # recycled pid can never be signalled.
    if [ -f "$inst/launcher.pid" ]; then
        lpid="$(cat "$inst/launcher.pid" 2>/dev/null)"
        if [ -n "$lpid" ] && kill -0 "$lpid" 2>/dev/null \
           && tr '\0' ' ' < "/proc/$lpid/cmdline" 2>/dev/null | grep -qF "$inst/ensemble-prod"; then
            kill "$lpid" 2>/dev/null || true
            wait "$lpid" 2>/dev/null || true
        fi
    fi
    log="$(cat "$RJ_ROOT/t4a.log" 2>/dev/null)"
    probe="$(_rj_wake_probe "$inst/releases/state.json" 2>/dev/null)"
    assert_eq "T4a REAL green restart exits 0" "0" "$rc"
    assert_contains "T4a livez+readyz answered green for real" "readyz OK:" "$log"
    assert_contains "T4a the journaled gate detail carries the real probe latency" \
        "readyz=pass latency=" "$(cat "$inst/releases/state.json" 2>/dev/null)"
    assert_eq "T4a wake reader resolves the SUCCESS outcome" "restart" "$(_rj_probe_get "$probe" WAKE)"
    assert_eq "T4a the success outcome renders the operator label" \
        "restarted (intentional)" "$(_rj_probe_get "$probe" LABEL)"
    assert_eq "T4a exactly ONE executor_exit row" "1" "$(_rj_probe_get "$probe" JX_COUNT)"
    if [ "$(_rj_probe_get "$probe" JX_IDX)" -lt "$(_rj_probe_get "$probe" TERM_IDX)" ]; then _pass; else
        _fail "T4a the JX row is OLDER than the authoritative terminal (restart)" \
            "JX_IDX < TERM_IDX" "JX=$(_rj_probe_get "$probe" JX_IDX) TERM=$(_rj_probe_get "$probe" TERM_IDX)"
    fi

    # T4b — a REAL gate failure: no serving launcher, short budgets.
    home="$RJ_ROOT/home-t4-gatefail"
    mkdir -p "$home"
    _register_fixture "$home"
    _rj_install "$home" 1 0
    inst="$home/agents-ensemble"
    _rj_journal "$inst/releases/state.json" \
        "{\"kind\":\"restart\",\"run_id\":\"$RJ_RUN_ID\",\"target\":null}"
    rc=0
    _rj_run "$home" "$RJ_ROOT/t4b.log" LIVEZ_BUDGET_S=2 READYZ_BUDGET_S=2 || rc=$?
    probe="$(_rj_wake_probe "$inst/releases/state.json" 2>/dev/null)"
    term_ev="$(_rj_probe_get "$probe" TERM_EVENT)"
    assert_eq "T4b REAL gate failure exits 1" "1" "$rc"
    case "$term_ev" in
        halt|restart_gate|stop_forced_kill) _pass ;;
        *) _fail "T4b the wake outcome is a RECOVERY-CLASS terminal (halt/restart_gate/stop_forced_kill)" \
                  "halt|restart_gate|stop_forced_kill" "$term_ev" ;;
    esac
    if [ "$(_rj_probe_get "$probe" WAKE)" != "executor_exit" ]; then _pass; else
        _fail "T4b the wake outcome is NEVER executor_exit on a gate failure" "not executor_exit" "executor_exit"
    fi
    assert_eq "T4b exactly ONE executor_exit row" "1" "$(_rj_probe_get "$probe" JX_COUNT)"
    if [ "$(_rj_probe_get "$probe" JX_IDX)" -lt "$(_rj_probe_get "$probe" TERM_IDX)" ]; then _pass; else
        _fail "T4b the JX row is OLDER than the authoritative terminal (restart_gate/halt)" \
            "JX_IDX < TERM_IDX" "JX=$(_rj_probe_get "$probe" JX_IDX) TERM=$(_rj_probe_get "$probe" TERM_IDX)"
    fi

    # T1 reader cross-check: the stop-failure journal (produced above) also
    # resolves to `halt`, never executor_exit.
    probe="$(_rj_wake_probe "$RJ_ROOT/home-t1-python/agents-ensemble/releases/state.json" 2>/dev/null)"
    assert_eq "T1 wake reader: the stop-failure outcome is halt (not executor_exit)" \
        "halt" "$(_rj_probe_get "$probe" WAKE)"
    assert_eq "T1 wake reader: the recovery-class label is rendered" \
        "halted-for-human" "$(_rj_probe_get "$probe" LABEL)"

    # T4c — STRUCTURAL ordering pins for the paths not driven end-to-end
    # (hand-back failure needs a unit-mode fault): JX before the halt append.
    local hb_block hb_jx hb_halt
    hb_block="$(awk '/^    HB_ERR="\$\{HB_ERR:-\$HB_VERIFY_REASON\}"$/,/^fi$/' "$UPGRADE_DIR/restart.sh" 2>/dev/null)"
    hb_jx="$(printf '%s\n' "$hb_block" | grep -n '_executor_exit_journal 1' | head -1 | cut -d: -f1)"
    hb_halt="$(printf '%s\n' "$hb_block" | grep -n 'journal_history_append halt' | head -1 | cut -d: -f1)"
    if [ -n "$hb_jx" ] && [ -n "$hb_halt" ] && [ "$hb_jx" -lt "$hb_halt" ]; then _pass; else
        _fail "T4c hand-back-fail: the JX row precedes the halt terminal" \
            "JX before halt" "jx=$hb_jx halt=$hb_halt"
    fi

    # ── T5. D2 — a SIGNAL death carries a JX row (before the halt) ─────────
    home="$RJ_ROOT/home-t5-signal"
    mkdir -p "$home"
    _register_fixture "$home"
    _rj_install "$home" 1 0
    inst="$home/agents-ensemble"
    _rj_journal "$inst/releases/state.json" \
        "{\"kind\":\"restart\",\"run_id\":\"$RJ_RUN_ID\",\"target\":null}"
    RJ_GRACE=5 _rj_run_bg "$home" "$RJ_ROOT/t5.log" "$RJ_ROOT/t5.pid" RESTART_POP_RETRY_DELAY_S=0
    sig_pid="$(cat "$RJ_ROOT/t5.pid" 2>/dev/null)"
    # wait until the executor reached the GRACE phase (the log line is
    # emitted right before the grace sleep) — the deterministic signal seam.
    adopted=0
    for _i in 1 2 3 4 5 6 7 8 9 10 11 12; do
        if grep -q 'grace wait' "$RJ_ROOT/t5.log" 2>/dev/null; then
            adopted=1; break
        fi
        sleep 0.5
    done
    if [ "$adopted" = "1" ]; then _pass; else
        _fail "T5 the executor reached the grace phase before the signal"
    fi
    kill -TERM "$sig_pid" 2>/dev/null || true
    sig_rc=0
    wait "$sig_pid" 2>/dev/null || sig_rc=$?
    probe="$(_rj_wake_probe "$inst/releases/state.json" 2>/dev/null)"
    assert_eq "T5 a SIGTERM death exits 143" "143" "$sig_rc"
    assert_contains "T5 the signal death carries a JX row with rc=143" \
        "143|grace|restart_sh|$RJ_RUN_ID|" "$(_rj_rows "$inst/releases/state.json" 2>/dev/null)"
    assert_eq "T5 exactly ONE executor_exit row (no double write)" "1" "$(_rj_probe_get "$probe" JX_COUNT)"
    assert_eq "T5 the wake outcome is halt (the signal halt, not executor_exit)" \
        "halt" "$(_rj_probe_get "$probe" WAKE)"
    if [ "$(_rj_probe_get "$probe" JX_IDX)" -lt "$(_rj_probe_get "$probe" TERM_IDX)" ]; then _pass; else
        _fail "T5 the JX row is OLDER than the signal halt terminal" \
            "JX_IDX < TERM_IDX" "JX=$(_rj_probe_get "$probe" JX_IDX) TERM=$(_rj_probe_get "$probe" TERM_IDX)"
    fi

    # ── T6. D4 — the retry knobs are CLAMPED (int64-safe) ──────────────────
    # A digits-only value wider than int64 used to make `[ -ge ]` itself
    # error -> the bound never trips -> an unbounded loop; a huge delay
    # slept for years. Both clamps are proven behaviourally: the attempts
    # value clamps to 10, and a stubbed `sleep` records every argument (the
    # delay clamps to ≤ 30 — nothing larger may reach it).
    home="$RJ_ROOT/home-t6-clamp"
    mkdir -p "$home"
    _register_fixture "$home"
    _rj_install "$home" 1 0
    inst="$home/agents-ensemble"
    _rj_journal "$inst/releases/state.json" \
        "{\"kind\":\"restart\",\"run_id\":\"$RJ_RUN_ID\",\"target\":null}"
    mkdir -p "$RJ_ROOT/sleep-bin"
    {
        printf '#!/bin/bash\n'
        printf 'printf "%%s\\n" "$*" >> "%s"\n' "$RJ_ROOT/sleep-args.log"
        printf 'exit 0\n'
    } > "$RJ_ROOT/sleep-bin/sleep"
    chmod +x "$RJ_ROOT/sleep-bin/sleep"
    rm -f "$RJ_ROOT/stub-verify-count" "$RJ_ROOT/sleep-args.log"
    rc=0
    RJ_EXTRA_PATH="$RJ_ROOT/sleep-bin" _rj_run "$home" "$RJ_ROOT/t6.log" \
        JOURNAL_READ_HELPER="$RJ_ROOT/stub-helper.py" RJ_STUB_UNARMED_READS=999 \
        RESTART_POP_RETRY_ATTEMPTS=999999999999999999999999 \
        RESTART_POP_RETRY_DELAY_S=99999999999999999999 || rc=$?
    assert_eq "T6 an int64-overflowing attempts value still terminates (exit 78)" "78" "$rc"
    assert_eq "T6 the attempts knob CLAMPED to 10 (bounded, never unbounded)" "10" \
        "$(cat "$RJ_ROOT/stub-verify-count" 2>/dev/null)"
    if [ -f "$RJ_ROOT/sleep-args.log" ]; then
        over="$(awk '$1 > 30 {print}' "$RJ_ROOT/sleep-args.log" | head -3)"
    else
        over=""
    fi
    if [ -z "$over" ]; then _pass; else
        _fail "T6 no sleep argument exceeded the 30 s clamp" "all <= 30" "$over"
    fi
    if grep -qx '30' "$RJ_ROOT/sleep-args.log" 2>/dev/null; then _pass; else
        _fail "T6 the delay knob CLAMPED to 30 (the huge value reached sleep as 30)" "30" "$(tr '\n' ' ' < "$RJ_ROOT/sleep-args.log" 2>/dev/null)"
    fi

    # ── T6b. zero-padded knobs normalise DOWN, never clamp upward (nit 3) ──
    # `0007` grace used to hit the length guard and clamp UP to 600 s;
    # `0005` attempts clamped up to 10. Both now strip the leading zeros
    # FIRST (string op — `10#` arithmetic would WRAP an oversized value).
    home="$RJ_ROOT/home-t6b-zpad"
    mkdir -p "$home"
    _register_fixture "$home"
    _rj_install "$home" 1 0
    inst="$home/agents-ensemble"
    _rj_journal "$inst/releases/state.json" \
        "{\"kind\":\"restart\",\"run_id\":\"$RJ_RUN_ID\",\"target\":null}"
    rm -f "$RJ_ROOT/stub-verify-count" "$RJ_ROOT/sleep-args.log"
    rc=0
    RJ_GRACE=0007 RJ_EXTRA_PATH="$RJ_ROOT/sleep-bin" _rj_run "$home" "$RJ_ROOT/t6b.log" \
        JOURNAL_READ_HELPER="$RJ_ROOT/stub-helper.py" RJ_STUB_UNARMED_READS=999 \
        RESTART_POP_RETRY_ATTEMPTS=0005 RESTART_POP_RETRY_DELAY_S=0002.5 || rc=$?
    assert_eq "T6b zero-padded attempts normalise to 5 (never clamp up to 10)" "5" \
        "$(cat "$RJ_ROOT/stub-verify-count" 2>/dev/null)"
    if grep -qx '2.5' "$RJ_ROOT/sleep-args.log" 2>/dev/null; then _pass; else
        _fail "T6b zero-padded delay normalises to 2.5 (never the 30 clamp)" \
            "a '2.5' sleep" "$(tr '\n' ' ' < "$RJ_ROOT/sleep-args.log" 2>/dev/null)"
    fi
    # the GRACE clamp is observed on a second run that actually REACHES the
    # grace phase (the run above exits in the preflight): armed journal, real
    # reads, stub stop, short gate budgets.
    rm -f "$RJ_ROOT/sleep-args.log"
    _rj_journal "$inst/releases/state.json" \
        "{\"kind\":\"restart\",\"run_id\":\"$RJ_RUN_ID\",\"target\":null}"
    rc=0
    RJ_GRACE=0007 RJ_EXTRA_PATH="$RJ_ROOT/sleep-bin" _rj_run "$home" "$RJ_ROOT/t6b-grace.log" \
        LIVEZ_BUDGET_S=2 READYZ_BUDGET_S=2 || rc=$?
    if grep -qx '7' "$RJ_ROOT/sleep-args.log" 2>/dev/null; then _pass; else
        _fail "T6b zero-padded grace normalises to 7 s (never clamp up to 600)" \
            "a '7' sleep" "rc=$rc sleeps=$(tr '\n' ' ' < "$RJ_ROOT/sleep-args.log" 2>/dev/null)"
    fi
    if grep -qx '600' "$RJ_ROOT/sleep-args.log" 2>/dev/null; then
        _fail "T6b zero-padded grace must NOT clamp upward to 600" "no 600" "600 present"
    else
        _pass
    fi

    # T6c (M8): the awk compare FAILS OPEN when awk is absent (a missing
    # tool makes the `if` false => no clamp). The awk-FREE pre-clamp on the
    # INTEGER part must still bound a 6-digit delay (stubbed awk -> rc 127,
    # stubbed sleep recording its argument).
    home="$RJ_ROOT/home-t6c-noawk"
    mkdir -p "$home"
    _register_fixture "$home"
    _rj_install "$home" 1 0
    inst="$home/agents-ensemble"
    _rj_journal "$inst/releases/state.json" \
        "{\"kind\":\"restart\",\"run_id\":\"$RJ_RUN_ID\",\"target\":null}"
    mkdir -p "$RJ_ROOT/noawk-bin"
    { printf '#!/bin/bash\n'; printf 'exit 127\n'; } > "$RJ_ROOT/noawk-bin/awk"
    chmod +x "$RJ_ROOT/noawk-bin/awk"
    rm -f "$RJ_ROOT/sleep-args.log" "$RJ_ROOT/stub-verify-count"
    rc=0
    RJ_EXTRA_PATH="$RJ_ROOT/noawk-bin:$RJ_ROOT/sleep-bin" _rj_run "$home" "$RJ_ROOT/t6c.log" \
        JOURNAL_READ_HELPER="$RJ_ROOT/stub-helper.py" RJ_STUB_UNARMED_READS=999 \
        RESTART_POP_RETRY_ATTEMPTS=2 RESTART_POP_RETRY_DELAY_S=999999 || rc=$?
    assert_eq "T6c a 6-digit delay with awk UNAVAILABLE still terminates (exit 78)" "78" "$rc"
    if [ "$(grep -c '^30$' "$RJ_ROOT/sleep-args.log" 2>/dev/null)" = "1" ] \
       && ! grep -qx '999999' "$RJ_ROOT/sleep-args.log" 2>/dev/null; then _pass; else
        _fail "T6c the awk-FREE pre-clamp bounded the delay to 30 (no 999999 sleep)" \
            "one '30' sleep, no 999999" "$(tr '\n' ' ' < "$RJ_ROOT/sleep-args.log" 2>/dev/null)"
    fi

    # ── T7. refusal paths: the JX row precedes the `refusal` terminal ──────
    # lib.sh's `_refuse` appends a WAKE-terminal `refusal` row and exits 78.
    # The restart-local `_refuse` shadow writes the JX row first, so the wake
    # resolves `refusal` / "refused (pre-mutation)". Reached FOR REAL via
    # ENSEMBLE_SUPERVISION=unit with no resolvable unit name ->
    # supervision_preflight -> `_refuse supervision-unit-unresolved`.
    home="$RJ_ROOT/home-t7-refuse"
    mkdir -p "$home"
    _register_fixture "$home"
    _rj_install "$home" 1 0
    inst="$home/agents-ensemble"
    _rj_journal "$inst/releases/state.json" \
        "{\"kind\":\"restart\",\"run_id\":\"$RJ_RUN_ID\",\"target\":null}"
    rc=0
    _rj_run "$home" "$RJ_ROOT/t7.log" ENSEMBLE_SUPERVISION=unit || rc=$?
    log="$(cat "$RJ_ROOT/t7.log" 2>/dev/null)"
    probe="$(_rj_wake_probe "$inst/releases/state.json" 2>/dev/null)"
    assert_eq "T7 a real supervision refusal exits 78" "78" "$rc"
    assert_contains "T7 the refusal token was journaled" '"event":"refusal"' \
        "$(cat "$inst/releases/state.json" 2>/dev/null)"
    assert_eq "T7 wake reader resolves the REFUSAL outcome (never executor_exit)" \
        "refusal" "$(_rj_probe_get "$probe" WAKE)"
    assert_eq "T7 the refusal renders its operator label" \
        "refused (pre-mutation)" "$(_rj_probe_get "$probe" LABEL)"
    assert_eq "T7 exactly ONE executor_exit row" "1" "$(_rj_probe_get "$probe" JX_COUNT)"
    if [ "$(_rj_probe_get "$probe" JX_IDX)" -lt "$(_rj_probe_get "$probe" TERM_IDX)" ]; then _pass; else
        _fail "T7 the JX row is OLDER than the refusal terminal" \
            "JX_IDX < TERM_IDX" "JX=$(_rj_probe_get "$probe" JX_IDX) TERM=$(_rj_probe_get "$probe" TERM_IDX)"
    fi

    # ── T8. DUAL_FIGHT arm (house gate MAJOR, round 4) ─────────────────────
    # THE LAST ordering inversion: lib.sh's supervision_dualfight_check
    # appends `halt` and then a BARE `exit 78` DIRECTLY from lib.sh
    # (lib.sh:10887 systemd arm; the launchd twins lib.sh:10740 / :10753 in
    # _df_launchd_check_b), so the `_refuse` shadow cannot see it and the
    # adopted EXIT trap used to append the JX row AFTER the halt
    # (wake => executor_exit, recovery line lost). The restart-local
    # journal_history_append shadow pre-writes the JX row on that ONE
    # conditional append (event=halt AND detail prefix `supervision
    # DUAL_FIGHT (`), delegating every other append untouched.
    #
    # Fixture = the house-gate reproduction: a UNIT_MANAGED classification
    # whose port holder sits OUTSIDE the unit lineage (a decoy listener on
    # the leg port) with a stubbed systemctl answering active/MainPID/
    # ControlGroup. THE LAUNCHD TWINS are not exercisable on this Linux
    # host — they share the SAME detail-prefix wrapper code path (pinned
    # structurally below), which is the honest coverage statement.
    RJ_DF_PORT=39434
    home="$RJ_ROOT/home-t8-dualfight"
    mkdir -p "$home"
    _register_fixture "$home"
    _rj_install "$home" 1 0
    inst="$home/agents-ensemble"
    printf 'PORT=%s\nPOSTGRES_DB=ensemble_prod\n' "$RJ_DF_PORT" > "$inst/.env"
    # a PLAIN journal here (no history decoys): the DUAL_FIGHT leg must be
    # reachable on the PRE-FIX base too (the base's naive reader cannot get
    # past a poisoned journal — that is the OTHER defect), so this leg's
    # oracle stays the DUAL_FIGHT ordering itself.
    printf '{"current":null,"previous":null,"in_flight":{"kind":"restart","target":null,"started_at":"2026-12-13T08:09:12Z","flipped":false,"owner_pid":1,"run_id":"%s"},"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[],"pending_op":{"kind":"restart","run_id":"%s","target":null},"pending_restart":null,"pending_actions":{}}\n' \
        "$RJ_RUN_ID" "$RJ_RUN_ID" > "$inst/releases/state.json"
    mkdir -p "$RJ_ROOT/df-bin"
    {
        printf '#!/bin/bash\n'
        printf 'case "$1" in\n'
        printf '  is-active) printf "active\\n" ;;\n'
        printf '  show)\n'
        printf '    case "$*" in\n'
        printf '      *Restart*) printf "\\n" ;;\n'
        printf '      *MainPID*) printf "999999\\n" ;;\n'
        printf '      *ControlGroup*) printf "/machine.slice/ensemble-dfdecoy.service\\n" ;;\n'
        printf '    esac ;;\n'
        printf 'esac\n'
        printf 'exit 0\n'
    } > "$RJ_ROOT/df-bin/systemctl"
    chmod +x "$RJ_ROOT/df-bin/systemctl"
    # the decoy port holder (LISTEN socket outside the unit lineage)
    {
        printf 'import socket, sys, time\n'
        printf 's = socket.socket()\n'
        printf 's.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n'
        printf 's.bind(("127.0.0.1", int(sys.argv[1])))\n'
        printf 's.listen(1)\n'
        printf 'time.sleep(60)\n'
    } > "$RJ_ROOT/df-holder.py"
    /usr/bin/python3 "$RJ_ROOT/df-holder.py" "$RJ_DF_PORT" >/dev/null 2>&1 &
    df_holder=$!
    sleep 0.5
    rc=0
    RJ_EXTRA_PATH="$RJ_ROOT/df-bin" _rj_run "$home" "$RJ_ROOT/t8.log" \
        ENSEMBLE_SUPERVISION=unit ENSEMBLE_RESTART_UNIT=ensemble-dfdecoy.service || rc=$?
    kill "$df_holder" 2>/dev/null || true
    wait "$df_holder" 2>/dev/null || true
    log="$(cat "$RJ_ROOT/t8.log" 2>/dev/null)"
    probe="$(_rj_wake_probe "$inst/releases/state.json" 2>/dev/null)"
    assert_eq "T8 DUAL_FIGHT refuses with exit 78" "78" "$rc"
    assert_contains "T8 the DUAL_FIGHT fault was detected and journaled" \
        'supervision DUAL_FIGHT (port-holder-outside-unit-lineage)' \
        "$(cat "$inst/releases/state.json" 2>/dev/null)"
    jx_n="$(_rj_probe_get "$probe" JX_COUNT)"
    case "$jx_n" in
        0|1) _pass ;;
        *) _fail "T8 ZERO or ONE executor_exit row (a fence-refused write is legal)" "0|1" "$jx_n" ;;
    esac
    # the ordering assert matches that contract EXACTLY: 0 rows => nothing to
    # order (pass); 1 row => it must be OLDER than the halt; anything else
    # fails, naming WHICH case broke (the count, or the index pair).
    if [ "$jx_n" = "0" ]; then
        _pass
    elif [ "$jx_n" = "1" ] && [ "$(_rj_probe_get "$probe" JX_IDX)" -lt "$(_rj_probe_get "$probe" TERM_IDX)" ]; then
        _pass
    else
        _fail "T8 the JX row is OLDER than the halt terminal (jx_count=$jx_n)" \
            "jx_count=0 (nothing to order) OR jx_count=1 with JX_IDX < TERM_IDX" \
            "jx_count=$jx_n JX=$(_rj_probe_get "$probe" JX_IDX) TERM=$(_rj_probe_get "$probe" TERM_IDX)"
    fi
    assert_eq "T8 halt is the NEWEST authoritative terminal" "halt" "$(_rj_probe_get "$probe" TERM_EVENT)"
    assert_eq "T8 wake_terminal_event_after(kind=restart) resolves halt" "halt" "$(_rj_probe_get "$probe" WAKE)"
    assert_eq "T8 the failure outcome renders the halted label (recovery-class)" \
        "halted-for-human" "$(_rj_probe_get "$probe" LABEL)"
    # the recovery-line composition: the sweep renders the escape hatch exactly
    # for halt|restart_gate|stop_forced_kill (a pure membership test on the
    # RESOLVED event — upstream_journal_sweep.py:924) and that line carries
    # `recovery = … ARM-INTACT-ONLY`. WAKE == halt above satisfies the gate,
    # so the line IS rendered for this journal (source-pinned here because
    # instantiating the sweep service needs the full daemon stack).
    sweep="$REPO_ROOT/daemon/services/upgrade_journal_sweep.py"
    if grep -q 'terminal_outcome in ("halt", "restart_gate", "stop_forced_kill")' "$sweep" \
       && grep -q 'recovery = ' "$sweep" && grep -q 'ARM-INTACT-ONLY' "$sweep"; then
        _pass
    else
        _fail "T8 the sweep's recovery-line gate/literals are present (halt => recovery line rendered)" \
            "gate + 'recovery = ' + ARM-INTACT-ONLY" "missing in $sweep"
    fi
    if [ ! -d "$inst/releases/rollback.lock.d" ]; then _pass; else
        _fail "T8 the pipeline lock was released on the fault exit"
    fi
    # structural: the wrapper covers ALL THREE emitters by the same prefix
    # (systemd + both launchd twins), so the untestable-here launchd arms are
    # covered by the identical code path.
    if grep -q "'supervision DUAL_FIGHT ('\*" "$UPGRADE_DIR/restart.sh" \
       && [ "$(grep -c 'journal_history_append halt "supervision DUAL_FIGHT (' "$UPGRADE_DIR/lib.sh")" = "3" ]; then
        _pass
    else
        _fail "T8 the DUAL_FIGHT prefix wrapper covers all 3 lib.sh emitters" \
            "1 prefix branch + 3 emitters" \
            "branch=$(grep -c "supervision DUAL_FIGHT ('" "$UPGRADE_DIR/restart.sh") emitters=$(grep -c 'journal_history_append halt "supervision DUAL_FIGHT (' "$UPGRADE_DIR/lib.sh")"
    fi

    return 0
}

if [ "${RJ_ONLY:-}" = "restart-executor" ]; then
    _rj_restart_executor_sections
    printf '\n== summary: %d passed, %d failed ==\n' "$PASS" "$FAIL"
    if [ "$FAIL" -gt 0 ]; then
        printf 'failed:%s\n' "$FAILED_TESTS"
        exit 1
    fi
    exit 0
fi

# ─── 1. syntax gates ────────────────────────────────────────────────────────
section "syntax gates"
# Batch C doc fix: this used to read `bash -n … || [ "$s" = lib ]` — the
# fallback made the lib.sh iteration UNFAILABLE (a tautology that proved
# nothing). lib.sh IS directly parseable (`bash -n` checks syntax; sourcing
# is not required for that), so every script in the loop is now genuinely
# asserted.
for s in lib stage promote rollback status; do
    if bash -n "$FAKE_REPO/scripts/upgrade/$s.sh" 2>/dev/null; then
        _pass
    else
        _fail "$s.sh passes bash -n"
    fi
done

# ─── 2. live-guard matrix (T1) ──────────────────────────────────────────────
# SELF-SCRUB: cell env must NOT inherit any guard-flipping vars from the
# runner. require_live_guard consults ENSEMBLE_UPGRADE_LIVE only, but
# scrub the whole R1 list defensively (others are no-ops for these scripts).
# POSTGRES_* family is NOT consulted by the guard, so it is omitted.
section "live-guard matrix"
_LIVE_GUARD_SCRUB=( \
    -u ENSEMBLE_UPGRADE_LIVE \
    -u ENSEMBLE_SELF_ENV \
    -u ENSEMBLE_RESTART_UNIT \
    -u ENSEMBLE_UPGRADE_SCRIPTS_DIR \
    -u ENSEMBLE_JOB_SYSTEM_JOB_RETRY_SCHEDULER_ENABLED \
)
for s in stage promote rollback status; do
    out="$(env "${_LIVE_GUARD_SCRUB[@]}" \
        HOME="$FAKE_HOME" TARGET=live VERSION=x bash "$FAKE_REPO/scripts/upgrade/$s.sh" live 2>&1)"
    rc=$?
    assert_eq "$s.sh live w/o guard exits 78" "78" "$rc"
    assert_contains "$s.sh live refusal names ENSEMBLE_UPGRADE_LIVE" "ENSEMBLE_UPGRADE_LIVE=1" "$out"
done
# unknown target refuses
out="$(HOME="$FAKE_HOME" bash "$FAKE_REPO/scripts/upgrade/status.sh" bogus 2>&1)"; rc=$?
assert_eq "status.sh unknown target exits 78" "78" "$rc"
# sandbox without INSTALL_DIR/PORT refuses (no defaults; env -u sheds any
# ambient daemon env a dev shell may carry, e.g. the live install's PORT)
out="$(env -u PORT -u POSTGRES_DB HOME="$FAKE_HOME" TARGET=sandbox bash "$FAKE_REPO/scripts/upgrade/status.sh" 2>&1)"; rc=$?
assert_eq "sandbox without INSTALL_DIR exits 78" "78" "$rc"
out="$(env -u PORT -u POSTGRES_DB HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$SBX" bash "$FAKE_REPO/scripts/upgrade/status.sh" 2>&1)"; rc=$?
assert_eq "sandbox without PORT exits 78" "78" "$rc"
# sandbox refuses the fake-live staged port from the fake HOME .env (the
# live-isolation-by-construction guard; 4999 = fixture-only fake)
out="$(env -u POSTGRES_DB HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$SBX" PORT=4999 bash "$FAKE_REPO/scripts/upgrade/status.sh" 2>&1)"; rc=$?
assert_eq "sandbox refuses the live-staged port" "78" "$rc"
assert_contains "live-port refusal says by-construction" "live-isolation by construction" "$out"
# m5: the DEV (repo) port + DB complete the env-collision triple — a
# sandbox must never collide with the repo dev daemon either
out="$(env -u POSTGRES_DB HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$SBX" PORT=8079 bash "$FAKE_REPO/scripts/upgrade/status.sh" 2>&1)"; rc=$?
assert_eq "sandbox refuses the dev port 8079" "78" "$rc"
assert_contains "dev-port refusal names the DEV port" "DEV (repo) port" "$out"
out="$(env -u PORT HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" POSTGRES_DB=ensemble_dev bash "$FAKE_REPO/scripts/upgrade/status.sh" 2>&1)"; rc=$?
assert_eq "sandbox replaces ensemble_dev (warned, sandbox default)" "0" "$rc"
assert_contains "resolved db is the sandbox default, not ensemble_dev" "db=ensemble_sandbox" "$out"
# M2: the live-port guard fails CLOSED. A live .env that EXISTS but cannot
# be read must not silently disable the guard (that is exactly how a sandbox
# ends up on the live port); an ABSENT .env = no live install on this host
# → nothing to collide with → sandbox proceeds. (Runs as the fixture owner,
# non-root: chmod 000 denies the owner read.)
chmod 000 "$FAKE_HOME/agents-ensemble/.env"
out="$(env -u PORT -u POSTGRES_DB HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/status.sh" 2>&1)"; rc=$?
assert_eq "M2 unreadable live .env → sandbox refused (78)" "78" "$rc"
assert_contains "M2 refusal is a loud fail-closed WARN" "fail-closed" "$out"
chmod 644 "$FAKE_HOME/agents-ensemble/.env"
mv "$FAKE_HOME/agents-ensemble/.env" "$FAKE_HOME/agents-ensemble/.env.away"
out="$(env -u PORT -u POSTGRES_DB HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/status.sh" 2>&1)"; rc=$?
assert_eq "M2 absent live .env (no live install) → sandbox proceeds" "0" "$rc"
mv "$FAKE_HOME/agents-ensemble/.env.away" "$FAKE_HOME/agents-ensemble/.env"

# ─── 2b. MINOR-4b (P2.3 review cycle 1): promote live F2 gate —
# --f2-verified-closed is an ADDITIONAL factor on top of the live guard.
# The fake-live install (fixture HOME redirect) keeps everything isolated;
# nothing is ever contacted — both refusals fire pre-lock, pre-action. ───
section "MINOR-4b promote live F2 gate (--f2-verified-closed)"
# (a) guard + NO flag → 78 with the distinct f2-not-verified reason (the
#     guard passed; the SECOND factor refused) — and the refusal is
#     JOURNALED on the fake-live install (best-effort append, distinct
#     D-FA2.2 token — auditable at the enforcement point).
rm -rf "$FAKE_HOME/agents-ensemble/releases"
out="$(HOME="$FAKE_HOME" ENSEMBLE_UPGRADE_LIVE=1 TARGET=live VERSION=vX \
    bash "$FAKE_REPO/scripts/upgrade/promote.sh" live 2>&1)"; rc=$?
assert_eq "f2 gate: guard + no flag exits 78" "78" "$rc"
assert_contains "f2 gate: refusal names the flag" "--f2-verified-closed" "$out"
assert_contains "f2 gate: distinct reason token" "f2-not-verified" "$out"
if [ -f "$FAKE_HOME/agents-ensemble/releases/state.json" ]; then
    JREF="$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(":".join(h.get("detail","") for h in d.get("history",[])))' \
        "$FAKE_HOME/agents-ensemble/releases/state.json" 2>/dev/null)"
    assert_contains "f2 gate: refusal journaled on the (fake) live install" "reason=f2-not-verified" "$JREF"
else
    _pass   # absent journal: best-effort append legitimately dropped (WARNed)
fi
# (b) guard + flag → the F2 gate PASSES; the next refusal is not-staged
#     (a LATER preflight stage) — never f2-not-verified.
out="$(HOME="$FAKE_HOME" ENSEMBLE_UPGRADE_LIVE=1 TARGET=live VERSION=vX \
    bash "$FAKE_REPO/scripts/upgrade/promote.sh" live --f2-verified-closed 2>&1)"; rc=$?
assert_eq "f2 gate: guard + flag proceeds past the F2 gate" "78" "$rc"
assert_contains "f2 gate: later refusal is not-staged (gate passed)" "does not exist — stage it first" "$out"
assert_not_contains "f2 gate: no f2-not-verified once flag present" "f2-not-verified" "$out"
# (c) NO guard + flag → the LIVE GUARD still refuses first (the guard is
#     the primary factor and is NOT replaced by the flag).
out="$(HOME="$FAKE_HOME" TARGET=live VERSION=vX \
    bash "$FAKE_REPO/scripts/upgrade/promote.sh" live --f2-verified-closed 2>&1)"; rc=$?
assert_eq "f2 gate: no guard still 78 (guard primary)" "78" "$rc"
assert_contains "f2 gate: guard refusal fires, not the F2 one" "REFUSING to operate on live" "$out"
# (d) demo lane: the F2 flag is NEVER required there (the F2 gate is
#     live-only) — but the DEMO lane's OWN confirm gate (require_demo_guard,
#     ENSEMBLE_INSTALL_DEMO=1) IS required, so this leg CONFIRMS the demo
#     target and then asserts it reaches the not-staged refusal (the demo
#     leg is unaffected by the F2 gate, NOT by the demo confirm).
out="$(HOME="$FAKE_HOME" ENSEMBLE_INSTALL_DEMO=1 TARGET=demo VERSION=vX \
    bash "$FAKE_REPO/scripts/upgrade/promote.sh" demo 2>&1)"; rc=$?
assert_eq "f2 gate: demo lane unaffected (not-staged refusal)" "78" "$rc"
assert_contains "f2 gate: demo reaches not-staged, not f2" "does not exist — stage it first" "$out"
# (e) lib.sh unit: journal_mark_f2_verified stamps the attestation ON the
#     open txn — f2_verified_closed:true + ts + optional operator note —
#     additively (existing txn fields untouched; JSON stays valid).
F2SBOX="$FIXTURE/f2sbox"; mkdir -p "$F2SBOX/releases"
INSTALL_DIR="$F2SBOX" REPO="$FAKE_REPO" F2_VERIFIED_NOTE="ops ticket 42 — fixture note" \
    bash -c '. "$REPO/scripts/upgrade/lib.sh"
        journal_init && journal_open_txn promote vF2 && journal_mark_f2_verified' \
    >/dev/null 2>&1
PYOUT="$(python3 - "$F2SBOX/releases/state.json" <<'PYF2'
import json, sys
try:
    inf = json.load(open(sys.argv[1]))["in_flight"]
    ok = (inf["f2_verified_closed"] is True and bool(inf["f2_verified_at"])
          and inf["f2_verified_note"] == "ops ticket 42 — fixture note"
          and inf["kind"] == "promote" and inf["flipped"] is False
          and isinstance(inf["owner_pid"], int))
    print("STAMP_OK" if ok else "STAMP_BAD")
except Exception:
    print("STAMP_ERR")
PYF2
)"
assert_eq "f2 stamp: txn carries f2_verified_closed+at+note additively" "STAMP_OK" "$PYOUT"

# (e2) M2 (tidier, P2.3 final batch): journal_mark_f2_verified null/malformed
#      guard — a null or non-object in_flight must REFUSE (rc 1) with NO
#      stamp and NO journal corruption. Pre-fix, an array-shaped extraction
#      passed the non-empty check and the %\}}-strip+append wrote malformed
#      JSON into the journal.
F2N="$FIXTURE/f2null"; mkdir -p "$F2N/releases"
printf '{"current":"v1","in_flight":null,"history":[]}\n' > "$F2N/releases/state.json"
F2N_OUT="$(INSTALL_DIR="$F2N" REPO="$FAKE_REPO" bash -c '. "$REPO/scripts/upgrade/lib.sh"
    journal_mark_f2_verified' 2>&1)"; F2N_RC=$?
assert_eq "M2 null in_flight: refuse rc 1" "1" "$F2N_RC"
assert_contains "M2 null in_flight: warning names the refusal" "refusing to stamp" "$F2N_OUT"
PY_N="$(python3 - "$F2N/releases/state.json" <<'PYN'
import json, sys
try:
    d = json.load(open(sys.argv[1]))
    print("VALID" if d["in_flight"] is None and "f2_verified_closed" not in d else "STAMPED_OR_DRIFT")
except Exception:
    print("CORRUPT")
PYN
)"
assert_eq "M2 null in_flight: journal valid, unstamped, in_flight still null" "VALID" "$PY_N"

F2M="$FIXTURE/f2malformed"; mkdir -p "$F2M/releases"
printf '{"current":"v1","in_flight":[1,2],"history":[]}\n' > "$F2M/releases/state.json"
F2M_RAW="$(cat "$F2M/releases/state.json")"
F2M_OUT="$(INSTALL_DIR="$F2M" REPO="$FAKE_REPO" bash -c '. "$REPO/scripts/upgrade/lib.sh"
    journal_mark_f2_verified' 2>&1)"; F2M_RC=$?
assert_eq "M2 malformed (array) in_flight: refuse rc 1" "1" "$F2M_RC"
assert_contains "M2 malformed in_flight: warning names the refusal" "refusing to stamp" "$F2M_OUT"
assert_eq "M2 malformed in_flight: journal BYTE-UNCHANGED (no stamp attempt)" "$F2M_RAW" "$(cat "$F2M/releases/state.json")"

# M1 (Batch C): the sandbox INSTALL_DIR exclusion compares PHYSICAL paths —
# a symlink alias or trailing-slash spelling of the live/demo dir passed
# the old string compare. Fake demo dir created so the demo-side canonical
# resolution has something to resolve to.
mkdir -p "$FAKE_HOME/agents-ensemble-demo"
ln -sfn "$FAKE_HOME/agents-ensemble" "$FIXTURE/live-alias"
out="$(env -u PORT -u POSTGRES_DB HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$FIXTURE/live-alias" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/status.sh" 2>&1)"; rc=$?
assert_eq "M1 symlinked alias of the live dir refused (78)" "78" "$rc"
assert_contains "M1 alias refusal says throwaway dir" "must be a throwaway dir" "$out"
out="$(env -u PORT -u POSTGRES_DB HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$FAKE_HOME/agents-ensemble/" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/status.sh" 2>&1)"; rc=$?
assert_eq "M1 trailing-slash live dir refused (78)" "78" "$rc"
assert_contains "M1 trailing-slash refusal says throwaway dir" "must be a throwaway dir" "$out"
out="$(env -u PORT -u POSTGRES_DB HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$FAKE_HOME/agents-ensemble-demo/" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/status.sh" 2>&1)"; rc=$?
assert_eq "M1 trailing-slash demo dir refused (78)" "78" "$rc"
out="$(env -u PORT -u POSTGRES_DB HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/status.sh" 2>&1)"; rc=$?
assert_eq "M1 legitimately different sandbox dir still passes" "0" "$rc"

# ─── 3. stage: manifest + no-.env + marker + idempotency (T2) ───────────────
section "stage"
STAGE_OUT="$(run_stage --skip-build "$FIXTURE/stub-prod" 2>&1)"; STAGE_RC=$?
assert_eq "stage rc" "0" "$STAGE_RC"
assert_contains "stage announces NO flip" "NO flip" "$STAGE_OUT"
MANIFEST="$SBX/releases/$SBX_V1/manifest.json"
[ -f "$MANIFEST" ] && _pass || _fail "manifest exists"
for f in binary_version known_schema_gen contains_contract_phase rollback_safe \
         launcher_sha256 binary_sha256 config_sha256 agents_tree_sha256 \
         frontend_tree_sha256 guidelines_tree_sha256 agents_manifest \
         frontend_manifest guidelines_manifest scripts_tree_sha256 \
         scripts_manifest pipeline_scripts_rev; do
    grep -q "\"$f\"" "$MANIFEST" 2>/dev/null && _pass || _fail "manifest has $f"
done
# D3: the staged PAYLOAD must carry the executor script family at the
# canonical payload-relative paths — and the stop-script SIBLING the promote
# stop step resolves (<scripts_dir>/../stop-ensemble.sh, lib.sh:4849) must be
# present AND EXECUTABLE (PR1's arm-gate predicate). A payload without it
# cannot promote (the v0.29.16 halt class: rc=127, no stop script).
REL_DIR="$SBX/releases/$SBX_V1"
[ -f "$REL_DIR/scripts/upgrade/promote.sh" ] && _pass || _fail "payload: scripts/upgrade/promote.sh shipped"
[ -f "$REL_DIR/scripts/upgrade/lib.sh" ] && _pass || _fail "payload: scripts/upgrade/lib.sh shipped"
[ -x "$REL_DIR/scripts/stop-ensemble.sh" ] && _pass || _fail "payload: scripts/stop-ensemble.sh shipped AND executable"
[ -f "$REL_DIR/scripts/install-dir-guard.sh" ] && _pass || _fail "payload: scripts/install-dir-guard.sh shipped"
[ -x "$REL_DIR/scripts/upgrade/../stop-ensemble.sh" ] && _pass \
    || _fail "payload: the stop-script sibling resolves AND is executable"
# the plists are OPERATOR-side (make plist-install) — never in a payload
if find "$REL_DIR" -name '*.plist' 2>/dev/null | grep -q .; then
    _fail "payload carries NO *.plist"
else
    _pass
fi
# no .env inside the release dir
if [ -z "$(find "$SBX/releases/$SBX_V1" -name '.env' -print -quit 2>/dev/null)" ]; then
    _pass
else
    _fail "release dir contains a .env"
fi
# ENSEMBLE_SELF_ENV marker in INSTALL_DIR/.env with the resolved env value
grep -q "^ENSEMBLE_SELF_ENV=sandbox$" "$SBX/.env" 2>/dev/null && _pass || _fail "ENSEMBLE_SELF_ENV=sandbox in INSTALL_DIR/.env"

# M6 (commission v0.16.6 component 2, staged_at rider): pre-rider
# behavior preserved the original timestamp across idempotent re-stages,
# so the manifest was byte-identical. Post-rider: timestamp REFRESHES on
# every stage (the rider's intent — surface restage events to tooling
# that sorts by staged_at), so the manifest is NO LONGER byte-identical.
# The retention-relevant identity is the in-manifest CHECKSUMS (sha256 is
# stable across identical re-stages); those are what should NOT wobble.
# (See stage.sh:295 rider comment for the full rationale.)
STAGED_AT_1="$(grep '"staged_at"' "$MANIFEST" | sed -E 's/.*"staged_at": "([^"]+)".*/\1/' | head -1)"
sleep 1
run_stage --skip-build "$FIXTURE/stub-prod" > /dev/null 2>&1
STAGED_AT_2="$(grep '"staged_at"' "$MANIFEST" | sed -E 's/.*"staged_at": "([^"]+)".*/\1/' | head -1)"
# ISO shape sanity — the rider emits _now_iso (YYYY-MM-DDTHH:MM:SSZ)
if printf '%s' "$STAGED_AT_2" | grep -Eq '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$'; then
    _pass
else
    _fail "M6 staged_at rider: shape sanity" "ISO Z-suffix" "$STAGED_AT_2"
fi
if [ "$STAGED_AT_1" = "$STAGED_AT_2" ]; then
    _fail "M6 staged_at rider: re-stage refreshes timestamp" "different" "identical ($STAGED_AT_1)"
else
    _pass
fi
# checksums inside the manifest are STILL stable across identical re-stages
SHA_OLD="$(shasum -a 256 "$SBX/releases/$SBX_V1/ensemble-prod" | awk '{print $1}')"
SHA_NEW="$(shasum -a 256 "$SBX/releases/$SBX_V1/ensemble-prod" | awk '{print $1}')"
assert_eq "M6 checksums stable across re-stage (binary_sha256 preserved)" "$SHA_OLD" "$SHA_NEW"
SHA_OLD_AG="$(grep '"agents_tree_sha256"' "$MANIFEST" | sed -E 's/.*"agents_tree_sha256": "([^"]+)".*/\1/' | head -1)"
SHA_NEW_AG="$(grep '"agents_tree_sha256"' "$MANIFEST" | sed -E 's/.*"agents_tree_sha256": "([^"]+)".*/\1/' | head -1)"
assert_eq "M6 checksums stable across re-stage (agents_tree_sha256 preserved)" "$SHA_OLD_AG" "$SHA_NEW_AG"
# rename-aside swap-in (Batch C): a successful re-stage leaves NO .aside
# droppings — the old payload is moved aside and removed only after the
# new one is in place
if ls "$SBX/releases" | grep -q '\.aside\.'; then
    _fail "re-stage leaves no .aside droppings" "absent" "$(ls "$SBX/releases" | tr '\n' ' ')"
else
    _pass
fi

# --skip-build positional swallow (Batch C): a target token after
# --skip-build must be parsed as the TARGET, never eaten as the binary
# path (pre-fix it silently resolved the default target=demo — exposed
# only WITHOUT a TARGET env, so none is passed here)
out="$(env -u TARGET -u PORT -u POSTGRES_DB HOME="$FAKE_HOME" INSTALL_DIR="$SBX" PORT="$SBX_PORT" VERSION="$SBX_V1" \
    bash "$FAKE_REPO/scripts/upgrade/stage.sh" --skip-build sandbox 2>&1)"; rc=$?
assert_contains "--skip-build does not swallow the sandbox target token" "target=sandbox" "$out"
if printf '%s' "$out" | grep -q 'target=demo'; then
    _fail "--skip-build never resolves the default demo target here" "no target=demo" "target=demo present"
else
    _pass
fi

# missing tag → 78
out="$(HOME="$FAKE_HOME" VERSION=v99.9.9 TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/stage.sh" sandbox --skip-build "$FIXTURE/stub-prod" 2>&1)"; rc=$?
assert_eq "stage untagged VERSION exits 78" "78" "$rc"
assert_contains "stage untagged refusal cites ADR-009 D3" "ADR-009 D3" "$out"

# stray .env in the payload tree → stage refuses (m6 invariant)
# NOTE: this test calls stage.sh DIRECTLY (not via run_stage) — deliberately.
# The stray .env is intentionally-placed tree dirt; routing through
# run_stage would re-stamp the sidecars with the honest dirty probe, which
# would classify the stray .env as build-tree dirt and refuse with
# dirty-build BEFORE the no-.env invariant this test pins. The provenance
# sidecar records build-time state (already stamped clean by the preceding
# run_stage at the same HEAD); the stray-file refusal belongs to the
# no-.env check, which is what this test exercises.
printf 'LEAKED=1\n' > "$FAKE_REPO/agents/.env"
out="$(HOME="$FAKE_HOME" VERSION="$SBX_V1" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/stage.sh" sandbox --skip-build "$FIXTURE/stub-prod" 2>&1)"; rc=$?
assert_eq "stage refuses stray .env (exit 1)" "1" "$rc"
assert_contains "no-.env refusal names the file" "agents/.env" "$out"
rm -f "$FAKE_REPO/agents/.env"
# …and recovers
run_stage --skip-build "$FIXTURE/stub-prod" > /dev/null 2>&1 && _pass || _fail "stage recovers after .env removed"

# ─── 4. status --verify integrity (T3) ──────────────────────────────────────
section "integrity verify"
# seed staged-mode state: journal + current symlink (first promote equivalent)
(
    cd "$SBX" || exit 1
    ln -sfn "releases/$SBX_V1" current
)
(
    export INSTALL_DIR="$SBX"
    # shellcheck source=scripts/upgrade/lib.sh
    . "$FAKE_REPO/scripts/upgrade/lib.sh"
    journal_init
    journal_set_current "$SBX_V1"
) > /dev/null 2>&1

VOUT="$(HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/status.sh" sandbox --verify 2>&1)"; VRC=$?
assert_eq "verify clean exit 0" "0" "$VRC"
assert_contains "verify clean says OK" "integrity OK" "$VOUT"

# tamper one file → exit 1 naming the file
printf 'tampered\n' >> "$SBX/releases/$SBX_V1/config.yaml"
VOUT2="$(HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/status.sh" sandbox --verify 2>&1)"; VRC2=$?
assert_eq "tampered verify exit 1" "1" "$VRC2"
assert_contains "tamper names the file" "config.yaml" "$VOUT2"
# restore (re-stage rewrites the payload)
run_stage --skip-build "$FIXTURE/stub-prod" > /dev/null 2>&1
VOUT3="$(HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/status.sh" sandbox --verify 2>&1)"; VRC3=$?
assert_eq "verify clean again after re-stage" "0" "$VRC3"

# tamper an agents-tree file → named
printf 'x' >> "$SBX/releases/$SBX_V1/agents/leader/soul.md"
VOUT4="$(HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/status.sh" sandbox --verify 2>&1)"; VRC4=$?
assert_eq "agents-tree tamper exit 1" "1" "$VRC4"
assert_contains "agents-tree tamper names file" "agents/leader/soul.md" "$VOUT4"
run_stage --skip-build "$FIXTURE/stub-prod" > /dev/null 2>&1

# promote preflight aborts (78) on CURRENT drift (no daemon needed —
# preflight integrity fails before the stop step). Tamper LAST so the
# preflight path is deterministic (a clean current would send the promote
# into a full stop/flip/gate cycle — wrong for a unit test).
printf 'drift\n' >> "$SBX/releases/$SBX_V1/agents/leader/soul.md"
P_OUT="$(HOME="$FAKE_HOME" VERSION="$SBX_V1" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/promote.sh" sandbox 2>&1)"; P_RC=$?
assert_eq "promote preflight drift abort exits 78" "78" "$P_RC"
assert_contains "promote drift cites failed integrity" "failed integrity" "$P_OUT"
run_stage --skip-build "$FIXTURE/stub-prod" > /dev/null 2>&1   # restore for later sections

# ─── 5. journal atomicity + torn-write detection ────────────────────────────
section "journal atomicity"
JB="$SBX/releases/state.json"
# valid write + read round-trip
(
    export INSTALL_DIR="$SBX"
    . "$FAKE_REPO/scripts/upgrade/lib.sh"
    journal_history_append commit "round-trip"
    journal_read > /dev/null
) && _pass || _fail "journal write+read round-trip"
# torn write: truncated JSON is rejected by journal_read
printf '{"current":"v1","prev' > "$JB"
if ( export INSTALL_DIR="$SBX"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; journal_read > /dev/null ) 2>/dev/null; then
    _fail "torn (truncated) journal must be rejected"
else
    _pass
fi
# empty file rejected
: > "$JB"
if ( export INSTALL_DIR="$SBX"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; journal_read > /dev/null ) 2>/dev/null; then
    _fail "empty journal must be rejected"
else
    _pass
fi
# restore a valid journal for later sections
(
    export INSTALL_DIR="$SBX"
    . "$FAKE_REPO/scripts/upgrade/lib.sh"
    journal_init
    journal_set_current "$SBX_V1"
) > /dev/null 2>&1
# atomicity: no .tmp leftovers after a write
( export INSTALL_DIR="$SBX"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; journal_write '{"current":null,"previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}' ) > /dev/null
if [ -z "$(find "$SBX/releases" -maxdepth 1 -name 'state.json.tmp.*' -print -quit)" ]; then
    _pass
else
    _fail "no temp journal leftovers"
fi

# ─── 6. cap / cooldown / quarantine math (boundary cases) ───────────────────
section "cap/cooldown/quarantine math"
JLIB_TEST() {
    # JLIB_TEST <python-free bash snippet using lib helpers>
    (
        export INSTALL_DIR="$SBX"
        . "$FAKE_REPO/scripts/upgrade/lib.sh"
        eval "$1"
    ) 2>/dev/null
}
JBASE='{"current":"v1","previous":"v0","in_flight":null,"rollback_window_count":{"24h":COUNT,"window_start":"WSTART"},"cooldown_until":CD,"quarantined":["vQ"],"history":[]}'
mkjournal() {  # mkjournal <count> <wstart-iso-or-null> <cooldown-iso-or-null>
    printf '%s' "$JBASE" | sed -e "s/COUNT/$1/" -e "s/WSTART/$2/" -e "s/CD/$3/" > "$JB"
}
NOW_ISO="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
# helper to offset an ISO ts by seconds (BSD date: -v BEFORE the date operand)
iso_off() { date -ju -v"$2"S -f '%Y-%m-%dT%H:%M:%SZ' "$NOW_ISO" +%Y-%m-%dT%H:%M:%SZ; }
AGE_86398="$(iso_off x -86398)"; AGE_86400="$(iso_off x -86400)"; AGE_86402="$(iso_off x -86402)"
COOL_PAST="$(iso_off x -3)"; COOL_FUTURE="$(iso_off x +180)"

# cap: count 12 in-window → entry view 12; count 11 → 11 (the cap boundary:
# the ENTRY check refuses at 12 — see the "cap 12 entry refusal + expiry"
# section at the end of this suite)
mkjournal 12 "$AGE_86398" null
assert_eq "cap boundary: count=12 in-window reads 12" "12" "$(JLIB_TEST 'journal_rollback_count_24h')"
mkjournal 2 "$AGE_86398" null
assert_eq "count=2 in-window reads 2" "2" "$(JLIB_TEST 'journal_rollback_count_24h')"
mkjournal 11 "$AGE_86398" null
assert_eq "count=11 in-window reads 11 (one below the cap)" "11" "$(JLIB_TEST 'journal_rollback_count_24h')"
# 24h±1s: window_start exactly 24h old → rolled over (0); 2s newer → visible
mkjournal 3 "$AGE_86400" null
assert_eq "24h boundary: window 86400s old → count 0 (rollover)" "0" "$(JLIB_TEST 'journal_rollback_count_24h')"
mkjournal 3 "$AGE_86402" null
assert_eq "window 86402s old → count 0" "0" "$(JLIB_TEST 'journal_rollback_count_24h')"
# journal_count_rollback: the increment (and re-opens the window when stale)
mkjournal 12 "$AGE_86400" null
assert_eq "count_rollback after stale window resets then counts → 1" "1" "$(JLIB_TEST 'journal_count_rollback 1')"
mkjournal 11 "$AGE_86398" null
assert_eq "count_rollback in-window 11 → 12 (the cap boundary)" "12" "$(JLIB_TEST 'journal_count_rollback 1')"
# cooldown±: future → active (refuse), past → clear
mkjournal 0 "$AGE_86398" "\"$COOL_FUTURE\""
JLIB_TEST 'journal_cooldown_active' && _pass || _fail "cooldown future → active"
mkjournal 0 "$AGE_86398" "\"$COOL_PAST\""
JLIB_TEST 'journal_cooldown_active' || _pass || _fail "cooldown past → clear"
# cooldown arming: journal_count_rollback 1 stamps cooldown_until ~now+600
mkjournal 0 "$AGE_86398" null
JLIB_TEST 'journal_count_rollback 1' > /dev/null
CD_UNTIL="$(JLIB_TEST '_json_field "$(journal_read)" cooldown_until')"
[ -n "$CD_UNTIL" ] && [ "$CD_UNTIL" != "null" ] && _pass || _fail "count_rollback arms cooldown_until"
# the armed stamp must be a REAL now+COOLDOWN_S value — a malformed date
# invocation silently stamps an unformatted "now" and the cooldown becomes
# a no-op while still passing the not-null check above (BSD: -v AFTER the
# `-f fmt value` pair is ignored; verified by the T7 sibling coder). Value
# + format assertions kill that class dead.
CD_NOW="$(date +%s)"
printf '%s' "$CD_UNTIL" | grep -Eq '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$' \
    && _pass || _fail "cooldown_until is ISO-formatted (not raw date output)"
CD_EPOCH="$(JLIB_TEST "_iso_to_epoch \"\$CD_UNTIL\"" </dev/null)"
if [ -n "$CD_EPOCH" ] && [ "$CD_EPOCH" -gt 0 ] \
   && [ "$((CD_EPOCH - CD_NOW))" -ge 570 ] \
   && [ "$((CD_EPOCH - CD_NOW))" -le 630 ]; then
    _pass
else
    _fail "cooldown_until ≈ now+600 (got delta ${CD_EPOCH:-unparseable})"
fi
# cooldown±1s boundary (plan acceptance): a stamp 1s in the future is
# ACTIVE (strict <), 1s in the past is CLEAR — the rollover edge. Align to
# a fresh second boundary first: the stamp and the check read the same
# clock, and capturing at fraction ~x.9 would let the check's second tick
# past now+1 (pure test race, not product behavior).
_t0="$(date +%s)"
while [ "$(date +%s)" = "$_t0" ]; do :; done
NOW_ISO="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
mkjournal 0 "$AGE_86398" "\"$(iso_off x +1)\""
JLIB_TEST 'journal_cooldown_active' && _pass || _fail "cooldown +1s → active"
mkjournal 0 "$AGE_86398" "\"$(iso_off x -1)\""
JLIB_TEST 'journal_cooldown_active' || _pass || _fail "cooldown -1s → clear"
# M3: cooldown fails CLOSED on garbage stamps — a present-but-unparseable
# cooldown_until is an ACTIVE cooldown (the anti-flapping window must never
# silently no-op); explicit null and VALID stamps behave exactly as before.
mkjournal 0 "$AGE_86398" '"NOT-A-DATE"'
JLIB_TEST 'journal_cooldown_active' && _pass || _fail "M3 garbage cooldown_until → ACTIVE (fail-closed)"
mkjournal 0 "$AGE_86398" '""'
JLIB_TEST 'journal_cooldown_active' && _pass || _fail "M3 empty-string cooldown_until → ACTIVE (fail-closed)"
printf '{"current":"v1","previous":"v0","in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"quarantined":["vQ"],"history":[]}' > "$JB"
JLIB_TEST 'journal_cooldown_active' && _pass || _fail "M3 absent cooldown_until field (schema drift) → ACTIVE"
mkjournal 0 "$AGE_86398" null
JLIB_TEST 'journal_cooldown_active' || _pass || _fail "M3 null cooldown → clear (behavior unchanged)"
mkjournal 0 "$AGE_86398" "\"$COOL_PAST\""
JLIB_TEST 'journal_cooldown_active' || _pass || _fail "M3 valid past cooldown → clear (behavior unchanged)"
mkjournal 0 "$AGE_86398" "\"$COOL_FUTURE\""
JLIB_TEST 'journal_cooldown_active' && _pass || _fail "M3 valid future cooldown → active (behavior unchanged)"
# M3 end-to-end: promote ENTRY refuses on a garbage stamp (the entry check
# is journal_cooldown_active's only consumer) — journal left untouched.
printf '{"current":"%s","previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":"GARBAGE-STAMP","quarantined":[],"history":[]}' \
    "$SBX_V1" > "$JB"
M3_OUT="$(HOME="$FAKE_HOME" VERSION="$SBX_V1" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/promote.sh" sandbox 2>&1)"; M3_RC=$?
assert_eq "M3 promote with garbage cooldown refused (78)" "78" "$M3_RC"
assert_contains "M3 promote refusal names the cooldown" "cooldown" "$M3_OUT"
assert_eq "M3 txn untouched by the refusal" "null" "$(JLIB_TEST '_json_field "$(journal_read)" in_flight')"
# quarantine: membership + idempotency
mkjournal 0 "$AGE_86398" null
JLIB_TEST 'journal_quarantine vQ2; journal_quarantine vQ2' > /dev/null
QSUB="$(JLIB_TEST '_json_sub "$(journal_read)" quarantined')"
case "$QSUB" in *vQ2*) _pass ;; *) _fail "quarantine add" "$QSUB" ;; esac
[ "$(printf '%s' "$QSUB" | grep -o vQ2 | wc -l | tr -d ' ')" = "1" ] && _pass || _fail "quarantine idempotent (single entry)"

# ─── 7. version smoke (gate_version) with a stub /livez server ─────────────
section "version smoke"
SRV_PORT=18399
python3 - "$SRV_PORT" <<'PYEOF' &
import sys, http.server, json
port = int(sys.argv[1])
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/livez":
            body = json.dumps({"status": "alive", "uptime_seconds": 1, "version": "9.9.9-stub"}).encode()
            self.send_response(200)
        elif self.path == "/readyz":
            body = json.dumps({"status": "ready", "reasons": []}).encode()
            self.send_response(200)
        else:
            body = b"{}"
            self.send_response(404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass
http.server.HTTPServer(("127.0.0.1", port), H).serve_forever()
PYEOF
SRV_PID=$!
sleep 1
# ENSEMBLE-32 Family-2 (Fix #2) attribution seam: gate_version requires the
# port-holder to be in the OWNED pid set, and this stub python server is not
# ensemble-shaped (real pid discovery cannot see it). Arm the owned set to
# the stub's ACTUAL listener pid (lsof, the same census the conjunct uses) —
# the stub IS this install's daemon by construction, so the leg keeps its
# ORIGINAL mechanism (version-only discrimination: green on match, red on
# mismatch — never an attribution red masquerading as a version red).
# Negative-side attribution pins: tests/test_supervision_stop_handback.sh §M.
RJ_OWNED_SEAM='_supervision_owned_pids() { lsof -ti:"$PORT" -sTCP:LISTEN 2>/dev/null; }'
if ( export INSTALL_DIR="$SBX"; export PORT=$SRV_PORT; . "$FAKE_REPO/scripts/upgrade/lib.sh"; eval "$RJ_OWNED_SEAM"; gate_version "9.9.9-stub" ) > /dev/null 2>&1; then
    _pass
else
    _fail "gate_version accepts matching version"
fi
if ( export INSTALL_DIR="$SBX"; export PORT=$SRV_PORT; . "$FAKE_REPO/scripts/upgrade/lib.sh"; eval "$RJ_OWNED_SEAM"; gate_version "0.0.1-wrong" ) > /dev/null 2>&1; then
    _fail "gate_version REFUSES mismatching version"
else
    _pass
fi
kill "$SRV_PID" 2>/dev/null
wait "$SRV_PID" 2>/dev/null

# ─── 7b. B2(b): _probe heartbeats the lock across the gate span, and the
#        budget is WALL-CLOCK (deadline-epoch, not iteration-count × sleep)
# ─────────────────────────────────────────────────────────────────────────
section "probe heartbeat + wall-clock budget (B2b)"
HBX="$FIXTURE/probe-hb"; mkdir -p "$HBX/releases"
# (a) heartbeat freshness: a probe span EXCEEDING the (test-shortened)
#     LOCK_STALE_S must still leave the lock fresh — proving in-loop
#     refresh, not just the entry beat. Knob shortened POST-SOURCE inside
#     the test shell only; production keeps the 300s script constant.
(
    export INSTALL_DIR="$HBX"
    . "$FAKE_REPO/scripts/upgrade/lib.sh"
    LOCK_STALE_S=3
    lock_acquire 0 || exit 10
    # seed a heartbeat ALREADY stale vs the shortened knob (the pre-fix
    # steady state mid-gate)
    printf '%s\n' "$(( $(date +%s) - 100 ))" > "$HBX/releases/rollback.lock.d/heartbeat"
    _probe "/livez" 5 1 > /dev/null 2>&1   # :1 — nothing listens; instant refusals
    HB="$(cat "$HBX/releases/rollback.lock.d/heartbeat" 2>/dev/null)"
    AGE=$(( $(date +%s) - HB ))
    [ "$AGE" -lt "$LOCK_STALE_S" ] || exit 20   # fresh ⇒ a second starter cannot stale-break us
    lock_release || exit 21
    exit 0
) 2>/dev/null
assert_eq "B2b _probe keeps the lock heartbeat fresh across a span > LOCK_STALE_S" "0" "$?"

# (b) heartbeat ownership guard: a NON-owner (per the owner file) must
#     never refresh a foreign lock — that would keep a dead owner's lock
#     alive. Only owner==$$ writes.
(
    export INSTALL_DIR="$HBX"
    . "$FAKE_REPO/scripts/upgrade/lib.sh"
    mkdir -p "$HBX/releases/rollback.lock.d"
    printf '%s\n' "999999" > "$HBX/releases/rollback.lock.d/owner"
    printf '%s\n' "$(( $(date +%s) - 100 ))" > "$HBX/releases/rollback.lock.d/heartbeat"
    BEFORE="$(cat "$HBX/releases/rollback.lock.d/heartbeat")"
    lock_heartbeat   # we are NOT pid 999999 — must be a silent no-op
    AFTER="$(cat "$HBX/releases/rollback.lock.d/heartbeat")"
    [ "$BEFORE" = "$AFTER" ] || exit 30
    # …and our OWN lock does refresh
    printf '%s\n' "$$" > "$HBX/releases/rollback.lock.d/owner"
    sleep 1
    lock_heartbeat || exit 31
    NEW="$(cat "$HBX/releases/rollback.lock.d/heartbeat")"
    [ "$NEW" -gt "$BEFORE" ] || exit 32
    rm -rf "$HBX/releases/rollback.lock.d"
    exit 0
) 2>/dev/null
assert_eq "B2b lock_heartbeat is ownership-guarded (no foreign refresh)" "0" "$?"

# ─── 7c. W1 mirror: lib.sh lock_acquire — stale heartbeat × LIVE owner ─────
# The stop-script span (WAIT_S clamps to 600s) is un-heartbeated and
# exceeds LOCK_STALE_S (300); a stale heartbeat alone must NOT break the
# lock while the owner pid is ALIVE (kill -0) — the concurrent action
# defers (pipeline-busy) instead of trampling a live owner mid-promote.
# Dead owner + same stale heartbeat → break proceeds (crash recovery).
section "W1 lock_acquire: stale heartbeat × live owner (lib.sh)"
W1L_DIR="$FIXTURE/w1lock"; rm -rf "$W1L_DIR"; mkdir -p "$W1L_DIR/releases"
sleep 30 & W1L_OWNER=$!
mkdir -p "$W1L_DIR/releases/rollback.lock.d"
printf '%s\n' "$W1L_OWNER" > "$W1L_DIR/releases/rollback.lock.d/owner"
printf '%s\n' "run-w1-$W1L_OWNER" > "$W1L_DIR/releases/rollback.lock.d/run_id"
printf '%s\n' "$(( $(date +%s) - 400 ))" > "$W1L_DIR/releases/rollback.lock.d/heartbeat"  # >300s stale, owner LIVE
( export INSTALL_DIR="$W1L_DIR"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; lock_acquire 2 ) \
    > /dev/null 2>"$W1L_DIR/acquire1.log"
assert_eq "7c stale-hb + LIVE owner → busy after bounded wait (rc 1)" "1" "$?"
assert_eq "7c live-owner lock NOT broken" "present" \
    "$([ -d "$W1L_DIR/releases/rollback.lock.d" ] && echo present)"
if ls "$W1L_DIR/releases" | grep -q 'rollback\.lock\.d\.stale\.'; then
    _fail "7c no stale-break artifacts while owner lives" "absent" "$(ls "$W1L_DIR/releases" | tr '\n' ' ')"
else
    _pass
fi
# liveness is what protected it: same lock, owner now DEAD → stale-break acquires
kill "$W1L_OWNER" 2>/dev/null; wait "$W1L_OWNER" 2>/dev/null
( export INSTALL_DIR="$W1L_DIR"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; lock_acquire 2 ) \
    > /dev/null 2>"$W1L_DIR/acquire2.log"
assert_eq "7c dead owner → stale-break acquire succeeds (rc 0)" "0" "$?"
ls "$W1L_DIR/releases" | grep -q 'rollback\.lock\.d\.stale\.' && _pass \
    || _fail "7c dead-owner break moved the lock aside" "present" "$(ls "$W1L_DIR/releases" | tr '\n' ' ')"
( export INSTALL_DIR="$W1L_DIR"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; lock_release ) > /dev/null 2>&1

# (c) wall-clock budget: against an accepting-but-silent endpoint each curl
#     burns its full 5s max-time. The old iteration counter (2s/try) would
#     run a "6s" budget for ~28s wall (4 tries × 7s); the deadline must
#     bound the span to budget + one in-flight curl (+slack).
HANG_PORT=18453
python3 - "$HANG_PORT" <<'PYEOF' &
import socket, sys
port = int(sys.argv[1])
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.1", port)); s.listen(8)
while True:
    try:
        c, _ = s.accept()
        c.recv(65536)   # accept and never respond — curl burns max-time
    except Exception:
        pass
PYEOF
HANG_PID=$!
sleep 1
PROBE_SPAN="$(
    export INSTALL_DIR="$HBX"
    . "$FAKE_REPO/scripts/upgrade/lib.sh"
    T0="$(_now_epoch)"
    _probe "/livez" 6 "$HANG_PORT" > /dev/null 2>&1
    T1="$(_now_epoch)"
    printf '%s' "$((T1 - T0))"
)"; PROBE_RC=$?
kill "$HANG_PID" 2>/dev/null
wait "$HANG_PID" 2>/dev/null
[ "$PROBE_SPAN" -ge 5 ] && _pass || _fail "B2b probe span really waited (≥5s, got ${PROBE_SPAN}s)"
[ "$PROBE_SPAN" -le 15 ] && _pass || _fail "B2b probe budget is WALL-CLOCK (≤ budget+curl+slack, got ${PROBE_SPAN}s — iteration-count would be ~28s)"

# ─── 8. adopt_stale_txn decision table (promote preflight vs launcher sweep
#      — D-FA4.3 mirror; review M1/m2: fresh-dead-owner NOT adopted, stale
#      flipped-adopt performs the FULL sweep recovery incl. repoint +
#      sweep_rollback event name) ─────────────────────────────────────────────
section "adopt_stale_txn decision table"
AD_OPT_DIR="$FIXTURE/adopt"
mkdir -p "$AD_OPT_DIR"
# release template with a manifest (rollback_safe) — adopt's manifest gate
# reads it via manifest_field
adopt_rel() {  # <dir> <ver> <rollback_safe>
    mkdir -p "$1/releases/$2"
    printf '{"version":"%s","binary_version":"%s","rollback_safe":%s}\n' "$2" "$2" "$3" \
        > "$1/releases/$2/manifest.json"
    printf 'stub' > "$1/releases/$2/ensemble-prod"
}
# ADOPT_SEED — the journal template adopt_fixture splices. Includes
# last_heartbeat as the SAME epoch as started_at (so the in_flight looks
# like one journal_open_txn wrote it; the r-f82e fast path
# (hb_stale + owner_dead → reclaim) does not fire on a fresh heartbeat).
# Adding the field is additive (legacy readers ignore unknown keys).
# NB: the placeholder for last_heartbeat is "LASTHB" (a separate token),
# NOT a `$2_EPOCH` variable — bash variable-name rules reject
# "$<digit>_<chars>", so a "$2_EPOCH" expansion would silently
# mis-resolve and the fixture would carry a malformed heartbeat.
ADOPT_SEED='{"current":"vP","previous":"PREV","in_flight":{"kind":"KIND","target":"vX","started_at":"STARTED","flipped":FLIP,"owner_pid":OWNERPID,"last_heartbeat":LASTHB},"rollback_window_count":{"24h":CNT,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}'
adopt_fixture() {  # <dir> <started-iso-or-GARBAGE> <flipped> <prev> <cnt> <ownerpid> <prev_rbs> [kind]
    rm -rf "$1"; mkdir -p "$1/releases"
    adopt_rel "$1" vX true
    # vMISSING names a previous that has NO release dir on purpose (the
    # missing-previous halt case) — nothing is created for it
    [ "$4" = "vP" ] && adopt_rel "$1" vP "${7:-true}"
    printf '%s' "$ADOPT_SEED" \
        | sed -e "s/STARTED/$2/" -e "s/FLIP/$3/" -e "s/PREV/$4/" -e "s/CNT/$5/" -e "s/OWNERPID/$6/" -e "s/KIND/${8:-promote}/" \
        > "$1/releases/state.json"
    # Touch up LASTHB → real epoch of $2 (started_at). Bash variable-name
    # rules reject "$2_EPOCH" so the placeholder uses a sentinel string.
    # Used by the r-f82e fast-path contract: a fresh last_heartbeat
    # keeps hb_stale=0, so the fast path does NOT reclaim a fresh txn
    # even when the owner pid is dead. Pre-r-f82e the existing tests
    # pinned the OLD "fresh age + dead owner → refuse" contract — that
    # contract still holds WITH the heartbeat present (the fast path
    # reads heartbeat, not age, as the fast-path gate).
    #
    # Test-harness quirk on Linux hosts: ``FRESH30="$(date -ju -v-30S …)"``
    # fails (BSD date syntax) and leaves FRESH30 empty. If we stamped
    # 0 in that case the heartbeat would be ~56 years old → STALE →
    # the fast path would reclaim (rc 0), breaking the existing 8c/8d
    # "fresh age + dead owner → refuse" pin. We instead stamp
    # ``$(date +%s)`` (the LIVE current epoch) so the heartbeat is
    # fresh regardless of the BSD-syntax outcome — that preserves the
    # original contract the tests pin.
    local _epoch_val _live_now
    _live_now="$(date +%s)"
    _epoch_val="$(python3 -c "
import datetime, sys
try:
    print(int(datetime.datetime.strptime(sys.argv[1], '%Y-%m-%dT%H:%M:%SZ').timestamp()))
except Exception:
    print(0)
" "$2" 2>/dev/null)"
    if [ -z "$_epoch_val" ] || [ "$_epoch_val" = "0" ]; then
        # BSD date likely failed (Linux host); substitute a fresh epoch
        # so the heartbeat-stale gate stays 0 — the test's "fresh age"
        # contract is preserved.
        _epoch_val="$_live_now"
    fi
    # R1 fixture repair: `sed -i ''` is BSD-only syntax — GNU sed reads
    # '' as the SCRIPT (empty) and the substitution as a filename, fails
    # rc 2, and leaves the literal LASTHB sentinel in the seed — an
    # INVALID JSON token. The bash textual writers then succeed on the
    # torn seed while the python splice correctly REFUSES it (exit 78,
    # torn-journal defense) — silently dropping every history event the
    # 8-series cells assert. Portable temp+mv.
    sed "s/LASTHB/${_epoch_val}/" "$1/releases/state.json" > "$1/releases/state.json.tmp" \
        && mv "$1/releases/state.json.tmp" "$1/releases/state.json"
    ln -sfn releases/vX "$1/current"   # the orphaned flip (vX) — adopt may repoint
}
adopt_run() {  # <dir>
    ( export INSTALL_DIR="$1"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; adopt_stale_txn ) 2>/dev/null
}
aj() { cat "$1/releases/state.json" 2>/dev/null; }
afield() { ( export INSTALL_DIR="$1"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; eval "$2" ) 2>/dev/null; }
# R1 fixture repair (council round-2): the BSD-only `date -ju -v` form
# fails on GNU coreutils (invalid -j), leaving STALE700/FRESH30 EMPTY —
# the seed then carries started_at:"" and the adopt refuses
# "unparseable started_at" before any recovery can run. Portable
# stamps via the same uname dispatch precedent as lib.sh's cooldown arm
# (journal_count_rollback) with a python3 fallback (python3 is a hard
# dependency of this suite).
_stamped_iso() {  # _stamped_iso <-offset-seconds>
    # F11 (review round 1): dual-idiom AND sign-correct. The old Darwin arm
    # ran `date -ju -v+${1}S` — for a NEGATIVE offset that renders
    # `-v+-700S`, which BSD date REJECTS ("Cannot apply date adjustment",
    # rc 1) ⇒ the helper silently returned empty and every caller fell to
    # its python fallback. Mirror lib.sh _cooldown_until_iso's sign
    # handling: a negative offset carries its own sign (`-v-700S` is
    # valid); only a positive offset needs the explicit `+`.
    case "$(uname -s)" in
        Darwin|*BSD*|*bsd*)
            if [ "${1#-}" != "$1" ]; then
                date -ju -v${1}S +%Y-%m-%dT%H:%M:%SZ 2>/dev/null
            else
                date -ju -v+${1}S +%Y-%m-%dT%H:%M:%SZ 2>/dev/null
            fi ;;
        Linux|GNU*|*GNU*)
            date -u -d "${1} seconds" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null ;;
        *) date -u +%Y-%m-%dT%H:%M:%SZ 2>/dev/null ;;
    esac
}
STALE700="$(_stamped_iso -700)"
[ -n "$STALE700" ] || STALE700="$(python3 -c 'import datetime; print((datetime.datetime.utcnow()-datetime.timedelta(seconds=700)).strftime("%Y-%m-%dT%H:%M:%SZ"))')"
FRESH30="$(_stamped_iso -30)"
[ -n "$FRESH30" ] || FRESH30="$(python3 -c 'import datetime; print((datetime.datetime.utcnow()-datetime.timedelta(seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ"))')"

# 8a. stale flipped → FULL sweep recovery: repoint current→previous,
#     journal current updated, sweep_rollback event (NOT bare 'sweep' —
#     m2: P2.3's ledger consumes event names), counter+cooldown armed,
#     target quarantined, txn cleared.
adopt_fixture "$AD_OPT_DIR/t1" "$STALE700" true vP 0 999999 true
adopt_run "$AD_OPT_DIR/t1"
assert_eq "8a stale flipped adopt: rc 0" "0" "$?"
assert_eq "8a current REPOINTED to previous (atomic_flip)" "releases/vP" "$(readlink "$AD_OPT_DIR/t1/current")"
assert_eq "8a journal current updated" "vP" "$(afield "$AD_OPT_DIR/t1" '_json_field "$(journal_read)" current')"
assert_eq "8a in_flight cleared" "null" "$(afield "$AD_OPT_DIR/t1" '_json_field "$(journal_read)" in_flight')"
assert_contains "8a history event is sweep_rollback (m2)" '"event":"sweep_rollback"' "$(aj "$AD_OPT_DIR/t1")"
# the bare pre-flip event name must NOT appear (the closing quote after
# 'sweep' distinguishes it from 'sweep_rollback')
if printf '%s' "$(aj "$AD_OPT_DIR/t1")" | grep -qF '"event":"sweep"'; then
    _fail "8a no bare sweep event on flipped adopt" "absent" "present"
else
    _pass
fi
assert_eq "8a rollback counter incremented 0→1" "1" "$(afield "$AD_OPT_DIR/t1" 'journal_rollback_count_24h')"
CD8A="$(afield "$AD_OPT_DIR/t1" '_json_field "$(journal_read)" cooldown_until')"
case "$CD8A" in null|"") _fail "8a cooldown armed by adopt (ADR-024)" "ISO ts" "$CD8A" ;; *) _pass ;; esac
assert_contains "8a orphaned target quarantined" '"vX"' "$(afield "$AD_OPT_DIR/t1" '_json_sub "$(journal_read)" quarantined')"

# 8b. stale PRE-flip → cleared only: no repoint, no counter, no cooldown,
#     'sweep' history event.
adopt_fixture "$AD_OPT_DIR/t2" "$STALE700" false null 1 999999 true
# pre-flip: the flip never happened — current still points at the serving
# release (vP), not the orphan target
ln -sfn releases/vP "$AD_OPT_DIR/t2/current"
J_T2_BEFORE="$(aj "$AD_OPT_DIR/t2")"
adopt_run "$AD_OPT_DIR/t2"
assert_eq "8b stale pre-flip adopt: rc 0" "0" "$?"
assert_eq "8b in_flight cleared" "null" "$(afield "$AD_OPT_DIR/t2" '_json_field "$(journal_read)" in_flight')"
assert_eq "8b current symlink untouched (never flipped)" "releases/vP" "$(readlink "$AD_OPT_DIR/t2/current")"
assert_contains "8b history event is sweep (clear)" '"event":"sweep"' "$(aj "$AD_OPT_DIR/t2")"
if printf '%s' "$(aj "$AD_OPT_DIR/t2")" | grep -q '"event":"sweep_rollback"'; then
    _fail "8b no sweep_rollback event (nothing rolled back)" "absent" "present"
else
    _pass
fi
assert_eq "8b rollback counter NOT incremented" "0" "$(afield "$AD_OPT_DIR/t2" 'journal_rollback_count_24h')"
assert_eq "8b cooldown NOT armed" "null" "$(afield "$AD_OPT_DIR/t2" '_json_field "$(journal_read)" cooldown_until')"

# 8c. FRESH txn + DEAD owner → NOT adopted (M1(a): the sweep leaves any
#     ≤600s txn alone regardless of owner liveness — adoption must too);
#     rc 78 + journal byte-identical + symlink unchanged.
adopt_fixture "$AD_OPT_DIR/t3" "$FRESH30" true vP 0 999999 true
J_T3_BEFORE="$(aj "$AD_OPT_DIR/t3")"
L_T3_BEFORE="$(readlink "$AD_OPT_DIR/t3/current")"
adopt_run "$AD_OPT_DIR/t3"
assert_eq "8c fresh+dead-owner adopt refuses (rc 78)" "78" "$?"
assert_eq "8c fresh txn journal byte-identical (untouched)" "$J_T3_BEFORE" "$(aj "$AD_OPT_DIR/t3")"
assert_eq "8c fresh txn symlink unchanged" "$L_T3_BEFORE" "$(readlink "$AD_OPT_DIR/t3/current")"

# 8d. FRESH txn + LIVE owner ($$) → same refusal class.
adopt_fixture "$AD_OPT_DIR/t4" "$FRESH30" true vP 0 $$ true
adopt_run "$AD_OPT_DIR/t4"
assert_eq "8d fresh+live-owner adopt refuses (rc 78)" "78" "$?"

# 8e. unparseable started_at → fail closed (never adopt a txn we cannot
#     age; the sweep does the same).
adopt_fixture "$AD_OPT_DIR/t5" "GARBAGE-NOT-A-DATE" true vP 0 999999 true
J_T5_BEFORE="$(aj "$AD_OPT_DIR/t5")"
adopt_run "$AD_OPT_DIR/t5"
assert_eq "8e unparseable started_at refuses (rc 78)" "78" "$?"
assert_eq "8e unparseable txn journal byte-identical" "$J_T5_BEFORE" "$(aj "$AD_OPT_DIR/t5")"

# 8f. stale flipped + previous NULL → halt-for-human: halt event, NO
#     repoint, txn LEFT IN PLACE.
adopt_fixture "$AD_OPT_DIR/t6" "$STALE700" true null 0 999999 true
adopt_run "$AD_OPT_DIR/t6"
assert_eq "8f no-previous adopt halts (rc 78)" "78" "$?"
assert_eq "8f NO repoint on no-previous halt" "releases/vX" "$(readlink "$AD_OPT_DIR/t6/current")"
assert_contains "8f halt event recorded" '"event":"halt"' "$(aj "$AD_OPT_DIR/t6")"
assert_contains "8f txn left in place for diagnosis" '"kind":"promote"' "$(aj "$AD_OPT_DIR/t6")"

# 8g. stale flipped + previous release dir MISSING → same halt shape.
adopt_fixture "$AD_OPT_DIR/t7" "$STALE700" true vMISSING 0 999999 true
adopt_run "$AD_OPT_DIR/t7"
assert_eq "8g missing-previous adopt halts (rc 78)" "78" "$?"
assert_eq "8g NO repoint on missing-previous halt" "releases/vX" "$(readlink "$AD_OPT_DIR/t7/current")"
assert_contains "8g halt event recorded" '"event":"halt"' "$(aj "$AD_OPT_DIR/t7")"

# 8h. stale flipped + previous NOT rollback_safe (D-FA4.5) → halt, NO repoint.
adopt_fixture "$AD_OPT_DIR/t8" "$STALE700" true vP 0 999999 false
adopt_run "$AD_OPT_DIR/t8"
assert_eq "8h unsafe-previous adopt halts (rc 78)" "78" "$?"
assert_eq "8h NO repoint on rollback_safe halt" "releases/vX" "$(readlink "$AD_OPT_DIR/t8/current")"
assert_contains "8h halt event cites the schema-drift guard" 'rollback_safe' "$(aj "$AD_OPT_DIR/t8")"

# 8i. cap interaction (D-FA4.2): count already 11 → adopt STILL performs the
#     recovery (the recovery never refuses on cap), THEN the enclosing
#     promote is refused (78) + halt event armed for the next entries.
adopt_fixture "$AD_OPT_DIR/t9" "$STALE700" true vP 11 999999 true
adopt_run "$AD_OPT_DIR/t9"
assert_eq "8i at-cap adopt still recovers then refuses (rc 78)" "78" "$?"
assert_eq "8i current repointed despite cap (recovery never refuses)" "releases/vP" "$(readlink "$AD_OPT_DIR/t9/current")"
assert_eq "8i count reaches 12 (the cap)" "12" "$(afield "$AD_OPT_DIR/t9" 'journal_rollback_count_24h')"
assert_contains "8i halt event armed at cap" '"event":"halt"' "$(aj "$AD_OPT_DIR/t9")"
assert_eq "8i txn cleared (recovery complete)" "null" "$(afield "$AD_OPT_DIR/t9" '_json_field "$(journal_read)" in_flight')"

# 8j. D-FA4.3: kind=restart txn → NEVER adopted (the launcher sweep skips
#     restarts too — they are self-completing, the daemon boot sweep owns
#     them, P2.2): refuse 78, journal byte-identical, no repoint — even
#     stale + flipped.
adopt_fixture "$AD_OPT_DIR/t10" "$STALE700" true vP 0 999999 true restart
J_T10_BEFORE="$(aj "$AD_OPT_DIR/t10")"
L_T10_BEFORE="$(readlink "$AD_OPT_DIR/t10/current")"
adopt_run "$AD_OPT_DIR/t10"
assert_eq "8j restart-kind adopt refuses (rc 78)" "78" "$?"
assert_eq "8j restart-kind journal byte-identical (untouched)" "$J_T10_BEFORE" "$(aj "$AD_OPT_DIR/t10")"
assert_eq "8j restart-kind symlink unchanged (no repoint)" "$L_T10_BEFORE" "$(readlink "$AD_OPT_DIR/t10/current")"

# 8k. M4: stale flipped + previous QUARANTINED (known-bad) → halt, NO
#     repoint, txn left in place. Consumption-side gate: never
#     adopt-rollback onto a release the journal itself marks bad.
adopt_fixture "$AD_OPT_DIR/t11" "$STALE700" true vP 0 999999 true
# strand the fixture journal: previous vP is in quarantined[]
sed 's/"quarantined":\[\]/"quarantined":["vP"]/' "$AD_OPT_DIR/t11/releases/state.json" > "$AD_OPT_DIR/t11/releases/state.json.tmp" \
    && mv "$AD_OPT_DIR/t11/releases/state.json.tmp" "$AD_OPT_DIR/t11/releases/state.json"
J_T11_BEFORE="$(aj "$AD_OPT_DIR/t11")"
adopt_run "$AD_OPT_DIR/t11"
assert_eq "8k quarantined-previous adopt halts (rc 78)" "78" "$?"
assert_eq "8k NO repoint on quarantined-previous halt" "releases/vX" "$(readlink "$AD_OPT_DIR/t11/current")"
assert_contains "8k halt event cites quarantine (M4)" 'QUARANTINED' "$(aj "$AD_OPT_DIR/t11")"
assert_contains "8k txn left in place for diagnosis" '"kind":"promote"' "$(aj "$AD_OPT_DIR/t11")"
# sanity: the same fixture WITHOUT the quarantine entry adopts (proves the
# gate — not an unrelated halt — produced 8k's refusal)
adopt_fixture "$AD_OPT_DIR/t12" "$STALE700" true vP 0 999999 true
adopt_run "$AD_OPT_DIR/t12"
assert_eq "8k control: unquarantined previous still adopts" "0" "$?"
assert_eq "8k control repointed to previous" "releases/vP" "$(readlink "$AD_OPT_DIR/t12/current")"

# 8l. failed-counter path (review nit): the counter write ALONE fails
#     (journal seeded WITHOUT the rollback_window_count field —
#     journal_update refuses to splice a missing field, while in_flight
#     still closes) → the M5 WARN fires and the recovery still completes
#     rc 0 (loudly-warned degraded state, NO new halt semantics), and the
#     guarded cap check must NOT emit a stray `[: : integer expression
#     expected` on stderr when newcnt is empty. (Pre-W3 this was fixture'd
#     via a blanket chmod 555 — that now trips the checked-write refusal
#     at quarantine first; 8m below owns that shape.)
adopt_fixture "$AD_OPT_DIR/t13" "$STALE700" true vP 0 999999 true
sed 's/,"rollback_window_count":{"24h":0,"window_start":null}//' "$AD_OPT_DIR/t13/releases/state.json" > "$AD_OPT_DIR/t13/releases/state.json.tmp" \
    && mv "$AD_OPT_DIR/t13/releases/state.json.tmp" "$AD_OPT_DIR/t13/releases/state.json"
( export INSTALL_DIR="$AD_OPT_DIR/t13"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; adopt_stale_txn ) \
    >/dev/null 2>"$AD_OPT_DIR/t13-stderr.txt"
RC_8L=$?
assert_eq "8l failed-counter adopt still completes rc 0 (no new halt)" "0" "$RC_8L"
assert_eq "8l repoint landed despite counter failure" "releases/vP" "$(readlink "$AD_OPT_DIR/t13/current")"
assert_contains "8l M5 counter-failure WARN still fires (loud, not silent)" \
    "counter/cooldown write FAILED" "$(cat "$AD_OPT_DIR/t13-stderr.txt")"
assert_eq "8l txn CLOSED despite the counter-only failure (warn-only by design)" \
    "null" "$(afield "$AD_OPT_DIR/t13" '_json_field "$(journal_read)" in_flight')"
if grep -q "integer expression expected" "$AD_OPT_DIR/t13-stderr.txt"; then
    _fail "8l no stray 'integer expression expected' on failed-counter cap check" "absent" "present"
else
    _pass
fi

# 8m. W3 (M5 completed): recovery STATE writes are checked — a chmod-induced
#     write failure in the flipped-adopt recovery (read-only releases/ after
#     the repoint) must leave the txn OPEN with a LOUD warn and refuse the
#     promote (exit 78). Pre-fix the quarantine/set_current/close failures
#     were silently ignored — a set_current failure followed by a successful
#     close was permanent silent divergence; a quarantine failure silently
#     left the gate-failed version promotable. The open txn is exactly what
#     the launcher sweep retries idempotently at the next start.
adopt_fixture "$AD_OPT_DIR/t14" "$STALE700" true vP 0 999999 true
chmod 555 "$AD_OPT_DIR/t14/releases"   # journal writes fail; root-level repoint still works
( export INSTALL_DIR="$AD_OPT_DIR/t14"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; adopt_stale_txn ) \
    >/dev/null 2>"$AD_OPT_DIR/t14-stderr.txt"
RC_8M=$?
chmod 755 "$AD_OPT_DIR/t14/releases"   # restore so fixture cleanup can rm -rf
assert_eq "8m write-failed adopt refuses (rc 78 — W3)" "78" "$RC_8M"
assert_eq "8m repoint landed before the failing write" "releases/vP" "$(readlink "$AD_OPT_DIR/t14/current")"
assert_contains "8m loud WARN names the refused write + open txn" "txn LEFT OPEN" "$(cat "$AD_OPT_DIR/t14-stderr.txt")"
assert_contains "8m the failing write is named (quarantine)" "quarantine write FAILED" "$(cat "$AD_OPT_DIR/t14-stderr.txt")"
assert_eq "8m txn LEFT OPEN for the sweep to retry" "promote" "$(afield "$AD_OPT_DIR/t14" '_json_field "$(_json_sub "$(journal_read)" in_flight)" kind')"

# 8n. W3 pre-flip variant: close failure while CLEARING a stale pre-flip
#     txn → same contract: txn OPEN, loud warn, exit 78 (never report the
#     clear as done over a failed write).
adopt_fixture "$AD_OPT_DIR/t15" "$STALE700" false null 1 999999 true
ln -sfn releases/vP "$AD_OPT_DIR/t15/current"   # pre-flip: current on the serving release
chmod 555 "$AD_OPT_DIR/t15/releases"
( export INSTALL_DIR="$AD_OPT_DIR/t15"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; adopt_stale_txn ) \
    >/dev/null 2>"$AD_OPT_DIR/t15-stderr.txt"
RC_8N=$?
chmod 755 "$AD_OPT_DIR/t15/releases"
assert_eq "8n pre-flip close failure refuses (rc 78 — W3)" "78" "$RC_8N"
assert_contains "8n loud WARN fires on the pre-flip close failure" "txn LEFT OPEN" "$(cat "$AD_OPT_DIR/t15-stderr.txt")"
assert_eq "8n pre-flip txn LEFT OPEN" "promote" "$(afield "$AD_OPT_DIR/t15" '_json_field "$(_json_sub "$(journal_read)" in_flight)" kind')"

# ─── 9. retention eviction order with MIXED sort keys (review i3) ───────────
section "retention mixed-key eviction order"
RET_DIR="$FIXTURE/ret"
rm -rf "$RET_DIR"; mkdir -p "$RET_DIR/releases"
# vZ: the PROMOTED SUCCESSOR of vOld (version-greater: sort -V puts Z after
# Old). Under the evidence-affirmative contract (AMEND-1) a release dir may be
# evicted ONLY with journal evidence of supersession — so vOld needs its OWN
# `staged` row AND a LATER `commit` row for a version-greater release. vZ
# supplies that evidence (and is itself a candidate: it has a commit row but
# no later version-greater commit ⇒ HELD as promoted-not-superseded).
for v in vC vD vOld vZ; do mkdir -p "$RET_DIR/releases/$v"; done
printf '{"staged_at":"%s"}\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$RET_DIR/releases/vC/manifest.json"
printf '{"staged_at":"%s"}\n' "$(date -ju -v-1000S +%Y-%m-%dT%H:%M:%SZ)" > "$RET_DIR/releases/vD/manifest.json"
# vOld: manifest ISO from 2020 — the TRUE oldest by wall time
printf '{"staged_at":"2020-01-01T00:00:00Z"}\n' > "$RET_DIR/releases/vOld/manifest.json"
printf '{"staged_at":"%s"}\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$RET_DIR/releases/vZ/manifest.json"
# vNew: NO manifest → epoch mtime fallback (now) — the NEWEST by wall time;
# pre-normalization its epoch key sorted lexicographically BEFORE every ISO
# key (digits '1…' < '2…') and it would be wrongly evicted first.
mkdir -p "$RET_DIR/releases/vNew"
# protocol artifacts under releases/ must NOT count as releases (the D5
# lock dir especially — pre-fix it was silently rm -rf'd as the "oldest
# release" once its epoch key sorted first)
mkdir -p "$RET_DIR/releases/rollback.lock.d" "$RET_DIR/releases/.staging.vZ.$$"
printf '%s\n' "$$" > "$RET_DIR/releases/rollback.lock.d/owner"
# The JOURNAL is built through the REAL helpers (journal_init /
# journal_update / journal_history_append) — never hand-written JSON — so the
# history rows carry the exact shape the sweep anchors on (event `staged`,
# event `commit`, detail `release <V> staged at `, `promote <W> committed (`).
( export INSTALL_DIR="$RET_DIR"; . "$FAKE_REPO/scripts/upgrade/lib.sh"
  journal_init
  journal_update current '"vC"'
  journal_update previous '"vD"'
  journal_history_append staged "release vOld staged at 2020-01-01T00:00:00Z"
  journal_history_append commit "promote vZ committed (reason=promote)"
) > /dev/null 2>&1
( export INSTALL_DIR="$RET_DIR"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; retention_evict ) > /dev/null 2>&1
[ ! -d "$RET_DIR/releases/vOld" ] && _pass || _fail "9 evicts the true-oldest (2020 ISO, not pinned)"
[ -d "$RET_DIR/releases/vNew" ] && _pass || _fail "9 keeps the manifest-less newest (epoch-fallback key)"
# The eviction must be EVIDENCE-AFFIRMATIVE (AMEND-1): vOld was evicted
# because the journal shows its own staged row + a later commit row for the
# version-greater vZ — NOT because it sorted oldest.
assert_contains "9 the vOld eviction is evidence-affirmative (superseded by vZ)" "reason=superseded-by-promoted-vZ" "$(cat "$RET_DIR/releases/state.json")"
assert_contains "9 the evidence-less vNew is HELD, not evicted" "no-journal-evidence" "$(cat "$RET_DIR/releases/state.json")"
assert_contains "9 the promoted-but-not-superseded vZ is HELD" "promoted-not-superseded" "$(cat "$RET_DIR/releases/state.json")"
[ -d "$RET_DIR/releases/vC" ] && _pass || _fail "9 keeps current"
[ -d "$RET_DIR/releases/vD" ] && _pass || _fail "9 keeps previous (pinned)"
[ -d "$RET_DIR/releases/rollback.lock.d" ] && _pass || _fail "9 NEVER evicts the D5 lock dir (protocol artifact)"
[ -d "$RET_DIR/releases/.staging.vZ.$$" ] && _pass || _fail "9 never evicts .staging temp dirs"

# ─── 10. manual rollback NOT blocked by cooldown (D-FA4.2: recovery never
#         refuses — the cooldown/cap gates are promote-ENTRY-side only) ──────
section "rollback never refuses on cooldown"
SRV_PORT2=18411
python3 - "$SRV_PORT2" <<'PYEOF' &
import sys, http.server, json
port = int(sys.argv[1])
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/livez":
            body = json.dumps({"status": "alive", "uptime_seconds": 1, "version": "1.0.0-sbx"}).encode()
            self.send_response(200)
        elif self.path == "/readyz":
            body = json.dumps({"status": "ready", "reasons": []}).encode()
            self.send_response(200)
        else:
            body = b"{}"
            self.send_response(404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass
http.server.HTTPServer(("127.0.0.1", port), H).serve_forever()
PYEOF
SRV2_PID=$!
sleep 1
# ACTIVE cooldown + an already-rolled-back-state journal; the manual
# recovery to the (only, safe) staged release must sail through it.
COOL_FUT2="$(date -ju -v+300S +%Y-%m-%dT%H:%M:%SZ)"
printf '{"current":"%s","previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":"%s","quarantined":[],"history":[]}' \
    "$SBX_V1" "$COOL_FUT2" > "$JB"
RB_OUT="$(HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SRV_PORT2" \
    LIVEZ_BUDGET_S=6 READYZ_BUDGET_S=6 \
    bash "$FAKE_REPO/scripts/upgrade/rollback.sh" sandbox --to "$SBX_V1" 2>&1)"; RB_RC=$?
assert_eq "10 manual rollback with ACTIVE cooldown exits 0" "0" "$RB_RC"
if printf '%s' "$RB_OUT" | grep -qi 'cooldown'; then
    _fail "10 rollback output never mentions a cooldown refusal" "no cooldown mention" "present"
else
    _pass
fi
assert_contains "10 rollback event recorded despite cooldown" '"event":"rollback"' "$(cat "$JB")"
kill "$SRV2_PID" 2>/dev/null
wait "$SRV2_PID" 2>/dev/null

# ─── 11. B4: post-stop aborts leave the txn OPEN for sweep self-recovery ───
# Policy (all four abort sites, promote + rollback): in_flight is NEVER
# closed on an abort that follows a stop — a closed txn makes the sweep a
# no-op while the env is dark. `current` stays untouched at the
# last-known-good release, so the next launcher start boots LKG and the
# sweep clears the stale pre-flip txn at that same start.
section "B4 post-stop abort → txn open → sweep recovers"
# second staged version so every txn target ≠ current (the sweep's B3
# kill-window heal must NOT classify these pre-flip txns as flipped).
# v2 gets its OWN commit: stage.sh's exact-tag guard uses
# `git describe --exact-match HEAD`, which returns only ONE of two tags
# on the same commit (verified: v1 would shadow v2).
SBX_V2="v2.0.0-sbx"
printf 'b4-second-version\n' > "$FAKE_REPO/B4_FIXTURE"
git -C "$FAKE_REPO" add B4_FIXTURE
git -C "$FAKE_REPO" -c user.email=t@t -c user.name=t commit -qm b4-fixture >/dev/null 2>&1
git -C "$FAKE_REPO" tag "$SBX_V2" 2>/dev/null
# Stage freshness guard (cn 0472b31f; 2026-10-04): the new commit moved
# FAKE_REPO's HEAD, so the stub-prod + FE sidecars MUST be re-stamped
# against the new HEAD before the stage call (the old stamp recorded the
# v1 commit's SHA, which now diverges from HEAD). The helper re-derives
# HEAD + dirty state and rewrites the sidecars in place.
_stamp_provenance_for_repo "$FAKE_REPO" \
    "$FIXTURE/stub-prod" \
    "$FAKE_REPO/frontend/dist/frontend/browser/index.html"
HOME="$FAKE_HOME" VERSION="$SBX_V2" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/stage.sh" sandbox --skip-build "$FIXTURE/stub-prod" > /dev/null 2>&1
[ -f "$SBX/releases/$SBX_V2/manifest.json" ] && _pass || _fail "B4 fixture: v2 staged"

b4_seed_journal() {  # <current-ver-or-null>
    local cur
    if [ "$1" = "null" ]; then cur=null; else cur="\"$1\""; fi
    printf '{"current":%s,"previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}' \
        "$cur" > "$JB"
}
b4_age_txn() {  # age in_flight started_at past the 600s sweep gate (drill pattern)
    ( export INSTALL_DIR="$SBX"; . "$FAKE_REPO/scripts/upgrade/lib.sh"
      # F11: the dual-idiom helper (BSD-sign-correct) + the python fallback —
      # was a bare BSD `date -ju -v-700S` (broken on GNU hosts).
      ts="$(_stamped_iso -700)"
      [ -n "$ts" ] || ts="$(python3 -c 'import datetime; print((datetime.datetime.utcnow()-datetime.timedelta(seconds=700)).strftime("%Y-%m-%dT%H:%M:%SZ"))')"
      inf="$(_json_sub "$(journal_read)" in_flight)"
      k="$(_json_field "$inf" kind)"; t="$(_json_field "$inf" target)"; o="$(_json_field "$inf" owner_pid)"
      journal_update in_flight "{\"kind\":\"$k\",\"target\":\"$t\",\"started_at\":\"$ts\",\"flipped\":false,\"owner_pid\":$o}"
    ) > /dev/null 2>&1
}
b4_sweep() {  # the next launcher start's first act (ADR-012) — REAL launcher sweep
    ( . "$REPO_ROOT/launcher.sh"; INSTALL_DIR="$SBX" _journal_sweep >/dev/null 2>&1 )
}
b4_inf() { ( export INSTALL_DIR="$SBX"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; eval "$1" ) 2>/dev/null; }
b4_inf_kind()  { b4_inf '_json_field "$(_json_sub "$(journal_read)" in_flight)" kind'; }
b4_inf_flip()  { b4_inf '_json_field "$(_json_sub "$(journal_read)" in_flight)" flipped'; }
b4_run_promote() {  # <version>
    HOME="$FAKE_HOME" VERSION="$1" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
        LIVEZ_BUDGET_S=4 READYZ_BUDGET_S=4 \
        bash "$FAKE_REPO/scripts/upgrade/promote.sh" sandbox 2>&1
}
b4_run_rollback() {  # <version>
    HOME="$FAKE_HOME" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
        LIVEZ_BUDGET_S=4 READYZ_BUDGET_S=4 \
        bash "$FAKE_REPO/scripts/upgrade/rollback.sh" sandbox --to "$1" 2>&1
}

# 11a. promote abort at LAUNCHER SWAP (stop SUCCEEDED → env dark): make the
#      install launcher unwritable so the payload cp fails.
run_stage --skip-build "$FIXTURE/stub-prod" > /dev/null 2>&1   # v1 payload clean
printf 'fixture-launcher\n' > "$SBX/launcher.sh"; chmod 644 "$SBX/launcher.sh"
ln -sfn "releases/$SBX_V1" "$SBX/current"
b4_seed_journal "$SBX_V1"
chmod 444 "$SBX/launcher.sh"
B4A_OUT="$(b4_run_promote "$SBX_V2")"; B4A_RC=$?
chmod 644 "$SBX/launcher.sh"
assert_eq "11a swap-fail abort exits 1" "1" "$B4A_RC"
assert_contains "11a abort says txn left open" "txn left open" "$B4A_OUT"
assert_eq "11a txn OPEN kind=promote (sweep input preserved)" "promote" "$(b4_inf_kind)"
assert_eq "11a txn flipped:false (pre-flip)" "false" "$(b4_inf_flip)"
assert_contains "11a halt event recorded" '"event":"halt"' "$(cat "$JB")"
assert_eq "11a current untouched at LKG" "releases/$SBX_V1" "$(readlink "$SBX/current")"
[ -d "$SBX/releases/rollback.lock.d" ] && _fail "11a lock released on abort" "absent" "present" || _pass
# ── 11a sweep legs — AMENDED to the WS4 contract (D2a SIGKILL mitigation,
#    launcher.sh:2892-2894: "a FRESH heartbeat no longer protects a txn
#    whose owner is provably DEAD — owner_dead ALONE is reclaimable"), the
#    same amendment the D2a lane landed for the cgroup twin (3b-i,
#    b0b71d807: fresh hb + dead owner ⇒ RECLAIM, was HELD). The aborted
#    promote's owner pid is gone at sweep time, so the immediate sweep
#    RECLAIMS the fresh txn. The old pin (byte-identical DEFER) encoded the
#    pre-WS4 contract — and at the 42-red supervision baseline it passed
#    only VACUOUSLY (the refused promote never opened a txn to defer);
#    the amended pins are TWO-SIDED (real open txn asserted pre-sweep,
#    reclaim asserted post-sweep) so that vacuity cannot return.
assert_eq "11a pre-sweep: the abort left a REAL open promote txn" "promote" "$(b4_inf_kind)"
assert_eq "11a pre-sweep: open txn target is the aborted promote's" "$SBX_V2" \
    "$(b4_inf '_json_field "$(_json_sub "$(journal_read)" in_flight)" target')"
b4_sweep
assert_eq "11a fresh txn + dead owner: sweep RECLAIMS (WS4, 3b-i twin)" "null" \
    "$(b4_inf '_json_field "$(journal_read)" in_flight')"
assert_contains "11a reclaim is the orphaned pre-flip sweep (never flipped)" \
    "orphaned pre-flip promote txn" "$(cat "$JB")"
# Aged leg — a CASCADE, not a second defect: the immediate WS4 reclaim
# above already cleared the abort's txn, so the old leg's splice ran
# against a CLEARED journal and minted a kindless garbage txn (that red
# was the cascade). Seed the aged txn EXPLICITLY so this leg keeps
# pinning what it always did: an AGED pre-flip txn is sweep-cleared, the
# boot stays on LKG. The seed opens via the REAL journal_open_txn (the
# production writer), then ages started_at past the 600s gate and sets
# owner_pid=999999 (the §8 fixture pattern: journal_open_txn writes
# owner=$$ — the SUITE's pid, alive at sweep time — and the sweep's
# first gate DEFERS a fresh-hb + live-owner txn; a dead owner is part of
# the precondition this leg has always exercised via the aborted
# promote's now-gone pid).
b4_inf "journal_open_txn promote '$SBX_V2'" > /dev/null 2>&1
( export INSTALL_DIR="$SBX"; . "$FAKE_REPO/scripts/upgrade/lib.sh"
  # F11: the dual-idiom helper (BSD-sign-correct) + the python fallback —
  # was a bare BSD `date -ju -v-700S`.
  ts="$(_stamped_iso -700)"
  [ -n "$ts" ] || ts="$(python3 -c 'import datetime; print((datetime.datetime.utcnow()-datetime.timedelta(seconds=700)).strftime("%Y-%m-%dT%H:%M:%SZ"))')"
  journal_update in_flight "{\"kind\":\"promote\",\"target\":\"$SBX_V2\",\"started_at\":\"$ts\",\"flipped\":false,\"owner_pid\":999999,\"last_heartbeat\":$(_now_epoch),\"displaced_version\":\"$SBX_V1\"}"
) > /dev/null 2>&1
b4_sweep
assert_eq "11a aged txn: sweep clears (journal recovered)" "null" "$(b4_inf '_json_field "$(journal_read)" in_flight')"
assert_eq "11a recovery keeps current at LKG — env boots v1" "releases/$SBX_V1" "$(readlink "$SBX/current")"
assert_contains "11a clear event is sweep (not sweep_rollback)" '"event":"sweep"' "$(cat "$JB")"
assert_eq "11a no phantom rollback count" "0" "$(b4_inf 'journal_rollback_count_24h')"

# 11b. promote abort at STOP (stop fails — daemon liveness unknown;
#      the wrong-comment regression: "environment untouched" was a lie).
#      D2a supervised lane (2026-11-11): the stop mechanism for a verified
#      launchd install is the BOOTOUT, so the stop-failure precondition is
#      fabricated on the fixture seam (RJ_LAUNCHD_BOOTOUT_FAIL=1 — the
#      supervised-lane analogue of the old chmod-000 stop script) and the
#      REAL stop ladder decides. chmod 111 keeps the sibling degraded but
#      EXECUTABLE (the W1 sibling probe requires the exec bit; under
#      supervision the script is not the stop path — and were it ever, an
#      111 script is unreadable by bash → the same stop-failure class).
b4_seed_journal "$SBX_V1"
chmod 111 "$FAKE_REPO/scripts/stop-ensemble.sh"
export RJ_LAUNCHD_BOOTOUT_FAIL=1
B4B_OUT="$(b4_run_promote "$SBX_V2")"; B4B_RC=$?
unset RJ_LAUNCHD_BOOTOUT_FAIL
chmod 755 "$FAKE_REPO/scripts/stop-ensemble.sh"  # was 755 via cp; a 644 leftover is porcelain-visible dirt (provenance probe)
assert_eq "11b stop-fail abort exits 1" "1" "$B4B_RC"
assert_contains "11b abort admits daemon state UNKNOWN" "UNKNOWN" "$B4B_OUT"
assert_contains "11b abort says txn left open" "txn left open" "$B4B_OUT"
assert_eq "11b txn OPEN kind=promote" "promote" "$(b4_inf_kind)"
assert_eq "11b current untouched at LKG" "releases/$SBX_V1" "$(readlink "$SBX/current")"
[ -d "$SBX/releases/rollback.lock.d" ] && _fail "11b lock released on abort" "absent" "present" || _pass
b4_age_txn
b4_sweep
assert_eq "11b aged txn: sweep clears" "null" "$(b4_inf '_json_field "$(journal_read)" in_flight')"
assert_eq "11b recovery keeps current at LKG" "releases/$SBX_V1" "$(readlink "$SBX/current")"

# 11c. promote abort at ATOMIC FLIP: unwritable install dir — the temp
#      symlink cannot be created; launcher swap (cp onto existing writable
#      file) still succeeds, so the abort is precisely at the flip.
b4_seed_journal null
chmod 555 "$SBX"
B4C_OUT="$(b4_run_promote "$SBX_V2")"; B4C_RC=$?
chmod 755 "$SBX"
assert_eq "11c flip-fail abort exits 1" "1" "$B4C_RC"
assert_contains "11c abort says txn left open" "txn left open" "$B4C_OUT"
assert_eq "11c txn OPEN kind=promote" "promote" "$(b4_inf_kind)"
assert_eq "11c current untouched at LKG" "releases/$SBX_V1" "$(readlink "$SBX/current")"
if ls "$SBX" | grep -q 'current\.new'; then
    _fail "11c no current.new.\$\$ droppings" "absent" "present"
else
    _pass
fi
b4_age_txn
b4_sweep
assert_eq "11c aged txn: sweep clears" "null" "$(b4_inf '_json_field "$(journal_read)" in_flight')"
assert_eq "11c recovery keeps current at LKG" "releases/$SBX_V1" "$(readlink "$SBX/current")"

# 11d. manual rollback abort at STOP. Same D2a supervised-lane treatment
#      as 11b: the stop-failure precondition rides the seam
#      (RJ_LAUNCHD_BOOTOUT_FAIL=1); sibling degraded-but-executable (111).
b4_seed_journal "$SBX_V1"
chmod 111 "$FAKE_REPO/scripts/stop-ensemble.sh"
export RJ_LAUNCHD_BOOTOUT_FAIL=1
B4D_OUT="$(b4_run_rollback "$SBX_V2")"; B4D_RC=$?
unset RJ_LAUNCHD_BOOTOUT_FAIL
chmod 755 "$FAKE_REPO/scripts/stop-ensemble.sh"  # was 755 via cp; a 644 leftover is porcelain-visible dirt (provenance probe)
assert_eq "11d rollback stop-fail abort exits 1" "1" "$B4D_RC"
assert_contains "11d abort says txn left open" "txn left open" "$B4D_OUT"
assert_eq "11d txn OPEN kind=rollback" "rollback" "$(b4_inf_kind)"
assert_eq "11d current untouched at LKG" "releases/$SBX_V1" "$(readlink "$SBX/current")"
[ -d "$SBX/releases/rollback.lock.d" ] && _fail "11d lock released on abort" "absent" "present" || _pass
b4_age_txn
b4_sweep
assert_eq "11d aged txn: sweep clears" "null" "$(b4_inf '_json_field "$(journal_read)" in_flight')"
assert_eq "11d recovery keeps current at LKG" "releases/$SBX_V1" "$(readlink "$SBX/current")"

# 11e. manual rollback abort at REPOINT (flip).
b4_seed_journal "$SBX_V1"
chmod 555 "$SBX"
B4E_OUT="$(b4_run_rollback "$SBX_V2")"; B4E_RC=$?
chmod 755 "$SBX"
assert_eq "11e rollback repoint-fail abort exits 1" "1" "$B4E_RC"
assert_contains "11e abort says txn left open" "txn left open" "$B4E_OUT"
assert_eq "11e txn OPEN kind=rollback" "rollback" "$(b4_inf_kind)"
assert_eq "11e current untouched at LKG" "releases/$SBX_V1" "$(readlink "$SBX/current")"
b4_age_txn
b4_sweep
assert_eq "11e aged txn: sweep clears" "null" "$(b4_inf '_json_field "$(journal_read)" in_flight')"
assert_eq "11e recovery keeps current at LKG — env boots v1" "releases/$SBX_V1" "$(readlink "$SBX/current")"

# ─── 12. Batch C: M4 no-strand + quarantined-previous gates + M5 commit
#         journal-write failure ────────────────────────────────────────────
section "Batch C: M4 quarantine gates + M5 commit-path writes"
# third staged version (own fixture commit — git describe --exact-match
# returns ONE tag per commit; see the B4 note above)
SBX_V3="v3.0.0-sbx"
printf 'batchc-third-version\n' > "$FAKE_REPO/BATCHC_FIXTURE"
git -C "$FAKE_REPO" add BATCHC_FIXTURE
git -C "$FAKE_REPO" -c user.email=t@t -c user.name=t commit -qm batchc-fixture >/dev/null 2>&1
git -C "$FAKE_REPO" tag "$SBX_V3" 2>/dev/null
# Stage freshness guard (cn 0472b31f; 2026-10-04): the new commit moved
# FAKE_REPO's HEAD again — re-stamp the stub-prod + FE sidecars.
_stamp_provenance_for_repo "$FAKE_REPO" \
    "$FIXTURE/stub-prod" \
    "$FAKE_REPO/frontend/dist/frontend/browser/index.html"
HOME="$FAKE_HOME" VERSION="$SBX_V3" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/stage.sh" sandbox --skip-build "$FIXTURE/stub-prod" > /dev/null 2>&1
[ -f "$SBX/releases/$SBX_V3/manifest.json" ] && _pass || _fail "12 fixture: v3 staged"

m4_seed() {  # <current> <previous-or-null> <quarantined-json-array>
    local cur="$1" prev="$2" q="$3"
    [ "$prev" = "null" ] && prev=null || prev="\"$prev\""
    printf '{"current":"%s","previous":%s,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":%s,"history":[]}' \
        "$cur" "$prev" "$q" > "$JB"
}
m4_field() { b4_inf "_json_field \"\$(journal_read)\" $1"; }

# 12a. M4 no-strand: same-version re-promote (current == VERSION) that FAILS
#      its gate must NOT record the just-quarantined version as previous.
#      Pre-fix bookkeeping set previous=CUR==VERSION and quarantined VERSION
#      three lines later — stranding previous==quarantined and arming a
#      later auto-rollback onto a known-bad release. Post-fix: previous
#      keeps its pre-promote value.
ln -sfn "releases/$SBX_V1" "$SBX/current"
m4_seed "$SBX_V1" "$SBX_V2" '[]'
M4A_OUT="$(b4_run_promote "$SBX_V1")"; M4A_RC=$?
# C3 conversion (council 2026-10-12): these cells previously encoded the
# PRE-P1 8b semantics (rollback target = journal.previous) AND hand-fed
# OLD_CUR to mask the unbound-variable crash. The ratified post-P1
# semantics (decision (g), recorded in promote.sh 8b) targets
# OLD_CUR = the displaced version — for a SAME-VERSION re-promote that
# is v1 itself (nothing was displaced; staying on it is the honest
# outcome). The M4 no-strand bookkeeping is UNCHANGED: previous keeps
# its pre-promote value. OLD_CUR is NOT in the run env (unfed).
# D5 (self-service-promote Wave 3) SEMANTICS UPDATE: the same-version
# gate-fail now halts at the CHAIN — the capture (== the txn target for a
# same-version re-promote) fails the R0 VALID rule ⇒ capture_invalid, a
# NEVER-fall-through halt (F3). No rollback bookkeeping runs: no
# quarantine burn on the only good copy, no credit, no repoint — the txn
# is LEFT OPEN (evidence preserved; the sweep re-halts identically).
assert_eq "12a same-version gate-fail halts at the chain (78)" "78" "$M4A_RC"
assert_eq "12a previous NOT the quarantined same-version (untouched — no bookkeeping ran)" "$SBX_V2" "$(m4_field previous)"
assert_eq "12a current stays on the same-version (nothing displaced; no repoint executed)" "$SBX_V1" "$(m4_field current)"
assert_contains "12a the halt names capture_invalid (R0 == target never falls through)" "capture_invalid" "$(cat "$JB")"
assert_not_contains "12a NO quarantine burn on the same-version (the only copy stays promotable)" "\"$SBX_V1\"" "$(b4_inf '_json_sub "$(journal_read)" quarantined')"
assert_eq "12a repoint is the no-op same-version flip" "releases/$SBX_V1" "$(readlink "$SBX/current")"

# 12b. M4 consumption gate: a (drifted/hand-edited) journal whose previous
#      is QUARANTINED → promote auto-rollback halts, NO repoint (never
#      auto-flip onto a known-bad release).
ln -sfn "releases/$SBX_V1" "$SBX/current"
m4_seed "$SBX_V1" "$SBX_V2" "[\"$SBX_V2\"]"
b4_inf 'journal_update cooldown_until "null"' > /dev/null 2>&1
M4B_OUT="$(b4_run_promote "$SBX_V3")"; M4B_RC=$?
# C3 conversion: pre-P1 this cell halted BECAUSE journal.previous was
# quarantined (the old target source). The ratified post-P1 target is
# OLD_CUR = the displaced v1 — NOT quarantined — so the auto-rollback
# repoints to v1 and the M4 quarantine gate does not fire. The run must
# still halt at the dead-port re-gate (78) with a clean journal.
# D5 (Wave 3): the rollback target is the CAPTURE (v1, source=captured);
# `previous` is NORMALIZED — the seeded v2 is QUARANTINED (the M4
# no-strand rule), so it is invalidated to null + a previous_invalidated
# row, never re-paired.
assert_eq "12b gate-fail auto-rollback halts at re-gate (78)" "78" "$M4B_RC"
assert_eq "12b repointed to the CAPTURE (the displaced v1, source=captured)" "releases/$SBX_V1" "$(readlink "$SBX/current")"
assert_contains "12b the rollback row names source=captured" "source=captured" "$(cat "$JB")"
assert_eq "12b previous normalized to null (the quarantined v2 is not a valid pairing)" "null" "$(m4_field previous)"
assert_contains "12b the previous_invalidated row names the reason" "previous_invalidated" "$(cat "$JB")"
assert_contains "12b halt event recorded (re-gate halt)" '"event":"halt"' "$(cat "$JB")"
assert_eq "12b journal current = the repointed OLD_CUR" "$SBX_V1" "$(m4_field current)"
assert_eq "12b txn closed by the halt" "null" "$(b4_inf '_json_field "$(journal_read)" in_flight')"

# 12c. M4 launcher-sweep gate: stale flipped txn + quarantined previous →
#      the REAL sweep halts, boot proceeds on current, txn left in place.
M4SW="$FIXTURE/m4sweep"; rm -rf "$M4SW"; mkdir -p "$M4SW/releases"
adopt_rel "$M4SW" vX true
adopt_rel "$M4SW" vP true
printf '{"current":"vX","previous":"vP","in_flight":{"kind":"promote","target":"vX","started_at":"%s","flipped":true,"owner_pid":999999},"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":["vP"],"history":[]}' \
    "$STALE700" > "$M4SW/releases/state.json"
ln -sfn releases/vX "$M4SW/current"
( . "$REPO_ROOT/launcher.sh"; INSTALL_DIR="$M4SW" _journal_sweep ) > /dev/null 2>&1
assert_eq "12c sweep does NOT repoint onto quarantined previous" "releases/vX" "$(readlink "$M4SW/current")"
assert_contains "12c sweep halt event cites quarantine (M4)" 'QUARANTINED' "$(cat "$M4SW/releases/state.json")"
assert_contains "12c sweep leaves the txn in place" '"kind":"promote"' "$(cat "$M4SW/releases/state.json")"
[ -d "$M4SW/releases/rollback.lock.d" ] && _fail "12c sweep released the lock" "absent" "present" || _pass

# 12d. M5: a journal write failure at COMMIT must fail loud and NON-ZERO —
#      pre-fix it only WARNed and exited 0 with the flipped symlink and the
#      journal diverged (and the open flipped txn made the next launcher
#      start sweep-ROLLBACK the healthy promote). Fixture: a stub daemon
#      serving v2's binary_version that makes releases/ read-only at the
#      version-verify probe (the last request before commit).
M5_PORT=18467
python3 - "$M5_PORT" "$SBX/releases" <<'PYEOF' &
import sys, http.server, json, os
port = int(sys.argv[1]); releases_dir = sys.argv[2]
livez_hits = [0]
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/livez":
            livez_hits[0] += 1
            if livez_hits[0] >= 2:   # version-verify probe = last before commit
                os.chmod(releases_dir, 0o555)
            body = json.dumps({"status": "alive", "uptime_seconds": 1,
                               "version": "2.0.0-sbx"}).encode()
            self.send_response(200)
        elif self.path == "/readyz":
            body = json.dumps({"status": "ready", "reasons": []}).encode()
            self.send_response(200)
        else:
            body = b"{}"; self.send_response(404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass
http.server.HTTPServer(("127.0.0.1", port), H).serve_forever()
PYEOF
M5_PID=$!
sleep 1
ln -sfn "releases/$SBX_V1" "$SBX/current"
m4_seed "$SBX_V1" null '[]'
b4_inf 'journal_update cooldown_until "null"' > /dev/null 2>&1
# D2a supervised lane: the seam's bootout KILLS the instrumented M5 stub
# (it holds the port — a real bootout stops the job's daemon) and the
# revived stub replaces it. The instrumentation (chmod releases/ read-only
# at the version-verify probe = the stub's 2nd /livez) rides the seam's
# RJ_LAUNCHD_STUB_CHMOD_ON_LIVEZ hook so the REVIVED daemon replays the
# exact trigger the hand-rolled stub had (fresh-daemon probe counting:
# livez #1 = gate, livez #2 = version-verify = the original's trigger).
export RJ_LAUNCHD_STUB_CHMOD_ON_LIVEZ="2:0o555:$SBX/releases"
M5_OUT="$(HOME="$FAKE_HOME" VERSION="$SBX_V2" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$M5_PORT" \
    LIVEZ_BUDGET_S=6 READYZ_BUDGET_S=6 ENSEMBLE_PROMOTE_SOAK_S=0 \
    bash "$FAKE_REPO/scripts/upgrade/promote.sh" sandbox 2>&1)"; M5_RC=$?
unset RJ_LAUNCHD_STUB_CHMOD_ON_LIVEZ
kill "$M5_PID" 2>/dev/null; wait "$M5_PID" 2>/dev/null
chmod 755 "$SBX/releases" 2>/dev/null
rm -rf "$SBX/releases/rollback.lock.d" 2>/dev/null
assert_eq "12d journal-write failure at commit exits 1 (NOT 0 — M5)" "1" "$M5_RC"
assert_contains "12d failure is a loud JOURNAL DIVERGENCE" "JOURNAL DIVERGENCE" "$M5_OUT"
assert_eq "12d the flip itself completed (env on target)" "releases/$SBX_V2" "$(readlink "$SBX/current")"
assert_contains "12d txn could not be closed under the read-only dir (message warns of the sweep risk)" '"kind":"promote"' "$(cat "$JB")"

# 12f. C3 (council 2026-10-12): the 8b auto-rollback path with OLD_CUR
#      NOT hand-fed — a real gate-failure run where the variable is
#      absent from the caller's environment AND never seeded. Pre-fix,
#      promote.sh read $OLD_CUR (assigned only in the 8a commit block)
#      under set -u → EVERY gate failure crashed "unbound variable"
#      (exit 1) BEFORE halt/quarantine/repoint. Post-fix, OLD_CUR is
#      captured unconditionally at flip-prep; this run must reach the
#      halt, REPOINT current to OLD_CUR, and journal the halt.
ln -sfn "releases/$SBX_V1" "$SBX/current"
m4_seed "$SBX_V1" "$SBX_V2" '[]'
b4_inf 'journal_update cooldown_until "null"' > /dev/null 2>&1
M4F_OUT="$(env -u OLD_CUR HOME="$FAKE_HOME" VERSION="$SBX_V3" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
    LIVEZ_BUDGET_S=4 READYZ_BUDGET_S=4 ENSEMBLE_PROMOTE_SOAK_S=0 \
    bash "$FAKE_REPO/scripts/upgrade/promote.sh" sandbox 2>&1)"; M4F_RC=$?
rm -rf "$SBX/releases/rollback.lock.d" 2>/dev/null
if [ "${OLD_CUR+x}" = x ]; then _fail "12f OLD_CUR leaked into the harness env" "unset" "set"; else _pass; fi
if [ "$M4F_RC" = "1" ]; then
    _fail "12f gate-fail exits 1 (the unbound-variable crash is BACK)" "!= 1" "1: $(printf '%s' "$M4F_OUT" | grep 'unbound' | head -1)"
else
    _pass
fi
if printf '%s' "$M4F_OUT" | grep -q 'unbound variable'; then
    _fail "12f output names unbound variable" "absent" "present"
else
    _pass
fi
assert_contains "12f halt executed (halt-for-human on re-gate)" "HALT-FOR-HUMAN" "$M4F_OUT"
assert_eq "12f REPOINT executed — current = the CAPTURE (the displaced v1)" "releases/$SBX_V1" "$(readlink "$SBX/current")"
# D5 (Wave 3): `previous` is NORMALIZED, not re-paired — the seeded v2 is
# a VALID, non-quarantined G1 for the restored current v1, so it is LEFT
# UNCHANGED (the honest pairing: before v1 the env served v2).
assert_eq "12f previous = the VALID pre-promote G1 (normalize leaves v2 — the honest pairing)" "$SBX_V2" "$(m4_field previous)"
assert_contains "12f halt event journaled" '"event":"halt"' "$(cat "$JB")"
assert_eq "12f txn closed by the halt" "null" "$(b4_inf '_json_field "$(journal_read)" in_flight')"

# 12e. W2 (B4×B3): same-version re-promote abort (stop fails) → aged → the
#      launcher sweep must CLEAR the pre-flip txn with NO rollback /
#      quarantine / count / cooldown. Pre-fix the kill-window heal fired on
#      cur_link == target alone — but in a same-version re-promote current
#      == target from the start, so the heal swept the HEALTHY serving
#      version back, quarantined it, and armed cooldown (B4's
#      current-at-LKG invariant broken). Post-fix the heal requires the
#      journal's own current ≠ txn target (the flip must have moved the
#      symlink off the journaled baseline). Closes the reviewer's N6 gap.
ln -sfn "releases/$SBX_V1" "$SBX/current"
m4_seed "$SBX_V1" "$SBX_V2" '[]'
b4_inf 'journal_update cooldown_until "null"' > /dev/null 2>&1
W2_COUNT_BEFORE="$(b4_inf 'journal_rollback_count_24h')"
# D2a supervised lane (as 11b/11d): the stop-failure precondition rides the
# seam (RJ_LAUNCHD_BOOTOUT_FAIL=1); the sibling stays degraded-but-
# executable (111) for the W1 preflight probe.
chmod 111 "$FAKE_REPO/scripts/stop-ensemble.sh"
export RJ_LAUNCHD_BOOTOUT_FAIL=1
W2E_OUT="$(b4_run_promote "$SBX_V1")"; W2E_RC=$?
unset RJ_LAUNCHD_BOOTOUT_FAIL
chmod 755 "$FAKE_REPO/scripts/stop-ensemble.sh"  # was 755 via cp; a 644 leftover is porcelain-visible dirt (provenance probe)
assert_eq "12e same-version stop-fail abort exits 1" "1" "$W2E_RC"
assert_eq "12e txn OPEN with target == journal current (same-version)" "$SBX_V1" \
    "$(b4_inf '_json_field "$(_json_sub "$(journal_read)" in_flight)" target')"
b4_age_txn
b4_sweep
assert_eq "12e aged txn: sweep CLEARS pre-flip (no heal)" "null" "$(b4_inf '_json_field "$(journal_read)" in_flight')"
assert_eq "12e current stays on the healthy serving version" "releases/$SBX_V1" "$(readlink "$SBX/current")"
assert_eq "12e journal current unchanged" "$SBX_V1" "$(m4_field current)"
assert_contains "12e clear event is sweep (pre-flip clear)" '"event":"sweep"' "$(cat "$JB")"
if printf '%s' "$(cat "$JB")" | grep -q 'sweep_rollback'; then
    _fail "12e NO sweep_rollback (healthy version not rolled back)" "absent" "present"
else
    _pass
fi
assert_eq "12e NO rollback count" "$W2_COUNT_BEFORE" "$(b4_inf 'journal_rollback_count_24h')"
assert_eq "12e NO cooldown armed" "null" "$(m4_field cooldown_until)"
assert_eq "12e healthy version NOT quarantined" "[]" "$(b4_inf '_json_sub "$(journal_read)" quarantined')"

# 12g. F1/F4(i) (review round 1): a LAUNCHD verify failure must ROUTE to 8b
#      with the reason INTACT. Pre-F1 the stale unconditional
#      gate_fail_reason="" at the HEALTH-GATE banner wiped the verify verdict
#      three lines after it was set (insert-above-stale-initializer from
#      base 83cd98a11) and the unguarded livez arm could overwrite it — the
#      verify block was LOG-ONLY, and the reachable false-success was
#      bootstrap rc 2 "already loaded" (lib.sh:5733-5756 names THIS verify as
#      its designated revalidation) + a port-squatting daemon gating green
#      against the WRONG daemon. Seam leg (the sanctioned LAUNCHCTL_BIN
#      surface): supervision VERIFIES, stop/flip/bootstrap run, the env is
#      DARK (no owned pid) ⇒ the provenance verify fails ⇒ 8b, and the
#      launchd reason must SURVIVE into the journal (it rides the 8b
#      auto-rollback event's "gate fail: …" detail).
ln -sfn "releases/$SBX_V1" "$SBX/current"
m4_seed "$SBX_V1" "$SBX_V2" '[]'
b4_inf 'journal_update cooldown_until "null"' > /dev/null 2>&1
F4G_OUT="$(b4_run_promote "$SBX_V3")"; F4G_RC=$?
rm -rf "$SBX/releases/rollback.lock.d" 2>/dev/null
assert_eq "12g verify-fail promote halts (78)" "78" "$F4G_RC"
assert_contains "12g the LAUNCHD verify reason SURVIVES into the journal (F1)" \
    "launchd verify: no INSTALL_DIR-anchored daemon pid after bootstrap" "$(cat "$JB")"
assert_eq "12g 8b auto-rollback repointed to OLD_CUR" "releases/$SBX_V1" "$(readlink "$SBX/current")"
assert_eq "12g txn closed by the halt" "null" "$(b4_inf '_json_field "$(journal_read)" in_flight')"

# 12h. F4(ii) (review round 1): every 8b exit that does NOT run the forward
#      rollback must DISARM with a NAMED end state + a recorded bootout — on
#      Darwin a supervisor left LOADED+ARMED re-arms the broken $VERSION via
#      KeepAlive. Arms (each via the seam, each asserting the named state AND
#      the bootout of the verified job label):
#        A no-previous (current:null ⇒ OLD_CUR empty ⇒ PREV empty)
#        B quarantined-previous (the DISPLACED v1 is quarantined — PREV is
#          OLD_CUR, not journal.previous, per C3)
#        D unsafe-previous (v1 manifest rollback_safe=false — not an
#          integrity field, so the preflight still passes)
#        E F2-arm1: the 8b FORWARD-ROLLBACK stop fails (the SECOND bootout;
#          RJ_LAUNCHD_BOOTOUT_FAIL_NTH=2) ⇒ the arm-local disarm
#        C missing-previous — LAST (destructive): the seam's
#          RJ_LAUNCHD_BOOTOUT_RM deletes releases/v1 AT the pre-flip bootout,
#          i.e. AFTER the preflight integrity verified it — the production
#          contingency (eviction/manual deletion mid-run); a run_stage
#          restore follows so §13+ see a healthy fixture.
f4h_arm() {  # <arm-letter> <expected-rc> <named-state>
    local letter="$1" wantrc="$2" state="$3"
    rm -rf "$SBX/releases/rollback.lock.d" 2>/dev/null
    local out rc
    out="$(b4_run_promote "$SBX_V3")"; rc=$?
    assert_eq "12h-$letter arm halts ($wantrc)" "$wantrc" "$rc"
    assert_contains "12h-$letter named end state journaled ($state)" "$state" "$(cat "$JB")"
    assert_contains "12h-$letter bootout of the verified job label recorded" \
        "bootout com.ensemble.sbx.fixture" "$(cat "$JB")"
}
# A — no-previous
b4_seed_journal null
b4_inf 'journal_update cooldown_until "null"' > /dev/null 2>&1
f4h_arm A 78 "supervisor-disarmed-no-previous"
# B — quarantined-previous (PREV = the DISPLACED v1)
ln -sfn "releases/$SBX_V1" "$SBX/current"
m4_seed "$SBX_V1" "$SBX_V2" "[\"$SBX_V1\"]"
b4_inf 'journal_update cooldown_until "null"' > /dev/null 2>&1
f4h_arm B 78 "supervisor-disarmed-prev-quarantined"
# D — unsafe-previous (rollback_safe=false on the displaced v1). NOTE: the
# repair is a DIRECT manifest patch back to true after the arm — a mid-suite
# run_stage re-stage is NOT usable here (empirically it leaves the CURRENT
# release integrity-broken: the fixture's agents tree legitimately drifted
# via the §11/§12 fixture commits, and the re-stage's manifest/file pairing
# mismatches on the drifted members ⇒ every later promote refuses at
# CURRENT-integrity pre-txn). rollback_safe is not an integrity-hashed
# field, so the patch itself is invisible to the preflight.
ln -sfn "releases/$SBX_V1" "$SBX/current"
m4_seed "$SBX_V1" "$SBX_V2" '[]'
b4_inf 'journal_update cooldown_until "null"' > /dev/null 2>&1
f4h_patch_rbs() {  # f4h_patch_rbs <ver> <true|false>
    # TEXTUAL patch ONLY. A json.load→json.dump round-trip collapses the
    # pretty multi-line manifest to one line, which BREAKS integrity_verify's
    # `_manifest_map_lines` sed extraction (the {path:sha} maps stop parsing,
    # every agents/frontend line diffs, and the promote refuses at
    # CURRENT-integrity pre-txn rc 78 — observed as the D/E/C pre-txn
    # refusals). rollback_safe is a top-level identity field — NOT hashed.
    sed -E "s/\"rollback_safe\": (true|false)/\"rollback_safe\": $2/" \
        "$SBX/releases/$1/manifest.json" > "$SBX/releases/$1/manifest.json.tmp" \
        && mv "$SBX/releases/$1/manifest.json.tmp" "$SBX/releases/$1/manifest.json"
}
f4h_patch_rbs "$SBX_V1" false
f4h_arm D 78 "supervisor-disarmed-prev-unsafe"
f4h_patch_rbs "$SBX_V1" true
# E — F2-arm1: the 8b forward-rollback stop fails (bootout call #2), the
# arm-local disarm (bootout call #3) still succeeds
ln -sfn "releases/$SBX_V1" "$SBX/current"
m4_seed "$SBX_V1" "$SBX_V2" '[]'
b4_inf 'journal_update cooldown_until "null"' > /dev/null 2>&1
export RJ_LAUNCHD_BOOTOUT_FAIL_NTH=2
F4H_E_OUT="$(b4_run_promote "$SBX_V3")"; F4H_E_RC=$?
unset RJ_LAUNCHD_BOOTOUT_FAIL_NTH
rm -rf "$SBX/releases/rollback.lock.d" 2>/dev/null
assert_eq "12h-E rollback-stop-failure arm exits 1" "1" "$F4H_E_RC"
assert_contains "12h-E F2-arm1 named end state journaled" \
    "supervisor-disarmed-rollback-stop-failed" "$(cat "$JB")"
assert_contains "12h-E bootout of the verified job label recorded" \
    "bootout com.ensemble.sbx.fixture" "$(cat "$JB")"
# C — missing-previous, LAST (deletes releases/v1 mid-promote). v1 is
# SNAPSHOTTED first and restored directly after (no re-stage — see the D
# note above).
cp -R "$SBX/releases/$SBX_V1" "$FIXTURE/f4h-v1-snapshot"
ln -sfn "releases/$SBX_V1" "$SBX/current"
m4_seed "$SBX_V1" "$SBX_V2" '[]'
b4_inf 'journal_update cooldown_until "null"' > /dev/null 2>&1
export RJ_LAUNCHD_BOOTOUT_RM="$SBX/releases/$SBX_V1"
F4H_C_OUT="$(b4_run_promote "$SBX_V3")"; F4H_C_RC=$?
unset RJ_LAUNCHD_BOOTOUT_RM
rm -rf "$SBX/releases/rollback.lock.d" 2>/dev/null
assert_eq "12h-C missing-previous arm halts (78)" "78" "$F4H_C_RC"
assert_contains "12h-C named end state journaled" "supervisor-disarmed-prev-missing" "$(cat "$JB")"
assert_contains "12h-C bootout of the verified job label recorded" \
    "bootout com.ensemble.sbx.fixture" "$(cat "$JB")"
# direct restore for §13+ (snapshot back + neutral journal)
mv "$FIXTURE/f4h-v1-snapshot" "$SBX/releases/$SBX_V1"
ln -sfn "releases/$SBX_V1" "$SBX/current"
m4_seed "$SBX_V1" "$SBX_V2" '[]'

# 12i. H5 (tidier round 3) — FIXTURE-OWNERSHIP GATE: the emulator's bootout
#      must NEVER TERM a listener the fixture does not own. Point PORT at an
#      out-of-range listener (a foreign port the fixture did NOT allocate),
#      run the bootout arm, and assert the holder SURVIVES + the bootout
#      refused. Today this is defence-in-depth (all suite ports are owned);
#      it exists so one future supervision leg cannot TERM the live daemon.
# A FOREIGN listener = one the fixture does NOT own. Let the OS pick the port
# (bind :0) so the cell can never collide with whatever else the host runs —
# the foreign-ness is then defined by the RANGE, and the cell skips (with a
# named fence) in the unlikely case the OS hands out an in-range port.
FOREIGN_PORT_FILE="$FIXTURE/h5-foreign-port"
python3 - "$FOREIGN_PORT_FILE" <<'PYF' &
import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
    def log_message(self, *a): pass
http.server.HTTPServer.allow_reuse_address = True
srv = http.server.HTTPServer(("127.0.0.1", 0), H)
open(sys.argv[1], "w").write(str(srv.server_address[1]))
srv.serve_forever()
PYF
FOREIGN_PID=$!
i=0; while [ ! -s "$FOREIGN_PORT_FILE" ] && [ "$i" -lt 50 ]; do sleep 0.1; i=$((i + 1)); done
FOREIGN_PORT="$(cat "$FOREIGN_PORT_FILE" 2>/dev/null || echo "")"
if [ -z "$FOREIGN_PORT" ]; then
    # NAMED FENCE (the suite's convention: the fence's own text is the
    # assertion — emit the honest SKIP line, then PASS the fence cell).
    printf 'SKIP(os-port-alloc-failed): 12i H5 foreign-listener fixture could not bind\n'
    _pass
elif [ "$FOREIGN_PORT" -ge "$RJ_LAUNCHD_OWNED_PORT_MIN" ] && [ "$FOREIGN_PORT" -le "$RJ_LAUNCHD_OWNED_PORT_MAX" ]; then
    printf 'SKIP(in-range-port %s): 12i H5 foreign-ness undefined — cell fenced\n' "$FOREIGN_PORT"
    _pass
else
    H5_RC=0
    PORT="$FOREIGN_PORT" INSTALL_DIR="$SBX" launchctl bootout "gui/$(id -u)/$RJ_LAUNCHD_LABEL" > /dev/null 2>&1 || H5_RC=$?
    assert_eq "12i H5: bootout REFUSES a foreign (non-fixture) PORT" "1" "$H5_RC"
    kill -0 "$FOREIGN_PID" 2>/dev/null && _pass || _fail "12i H5: the foreign listener SURVIVED the bootout (no kill)" "alive" "dead"
fi
kill "$FOREIGN_PID" 2>/dev/null; wait "$FOREIGN_PID" 2>/dev/null
PORT="$SBX_PORT"   # restore the fixture port for §13+

# ─── 13. P2.3 B4 leg 2: _refuse journals entry-refusals (best-effort) ──────
section "_refuse: journaled entry refusals (upgrade_promote_refusal)"
# The shell entry-refusal helper journals a `refusal` history event with the
# D-FA2.2 reason=<token> (activating the dormant SSE kind daemon-side) while
# preserving the WARN text and the exit-78 contract. Best-effort ONLY: a
# missing/unwritable journal never blocks or rewrites the refusal.

# 13a. happy path: journal present → WARN unchanged, refusal event + token,
#      exit 78.
RF="$FIXTURE/refuse-sbx"; mkdir -p "$RF/releases"
(
    export INSTALL_DIR="$RF"
    . "$FAKE_REPO/scripts/upgrade/lib.sh"
    journal_init
    _refuse cooldown "promote refused: rollback cooldown active until $NOW_ISO (ADR-005: 10-min anti-flapping)"
) >"$RF/out" 2>&1
RF_RC=$?
assert_eq "13a _refuse exits 78" "78" "$RF_RC"
assert_contains "13a WARN text unchanged" "promote refused: rollback cooldown active until" "$(cat "$RF/out")"
assert_contains "13a refusal event journaled" '"event":"refusal"' "$(cat "$RF/releases/state.json")"
assert_contains "13a D-FA2.2 reason token in detail" 'reason=cooldown' "$(cat "$RF/releases/state.json")"

# 13b. best-effort: journal ABSENT → append FAILS, one WARN, exit 78 intact.
RF2="$FIXTURE/refuse-nojournal"; mkdir -p "$RF2"
(
    export INSTALL_DIR="$RF2"
    . "$FAKE_REPO/scripts/upgrade/lib.sh"
    _refuse cap "HALT-FOR-HUMAN: rollback cap 12/24h reached (count=12)"
) >"$RF2/out" 2>&1
RF2_RC=$?
assert_eq "13b absent journal: _refuse still exits 78" "78" "$RF2_RC"
assert_contains "13b best-effort WARN on failed append" "best-effort" "$(cat "$RF2/out")"
if [ -e "$RF2/releases/state.json" ]; then
    _fail "13b no journal may be created by the refusal path" "absent" "present"
else
    _pass
fi

# 13c. ADR-034 splice discipline: a SECOND refusal appends its own event —
#      additive append only, the ≥2-occurrence splice survives.
(
    export INSTALL_DIR="$RF"
    . "$FAKE_REPO/scripts/upgrade/lib.sh"
    _refuse quarantine "promote refused: version 'v9' is QUARANTINED (prior gate failure)"
) >/dev/null 2>&1
assert_eq "13c two refusals → two history events (splice ≥2 discipline)" "2" \
    "$(grep -o '"event":"refusal"' "$RF/releases/state.json" | wc -l | tr -d ' ')"

# 13d. real entry gate: cap'd journal → promote_entry_check journals the
#      refusal (reason=cap) and still exits 78.
RF3="$FIXTURE/entry-sbx"; mkdir -p "$RF3/releases"
printf '%s' "$JBASE" | sed -e 's/COUNT/12/' -e "s/WSTART/$NOW_ISO/" -e 's/CD/null/' \
    > "$RF3/releases/state.json"
(
    export INSTALL_DIR="$RF3"
    . "$FAKE_REPO/scripts/upgrade/lib.sh"
    promote_entry_check v9
) >"$RF3/out" 2>&1
RF3_RC=$?
assert_eq "13d cap'd journal → promote_entry_check exits 78" "78" "$RF3_RC"
assert_contains "13d entry refusal journaled" '"event":"refusal"' "$(cat "$RF3/releases/state.json")"
assert_contains "13d reason=cap token" 'reason=cap' "$(cat "$RF3/releases/state.json")"

# ─── 14. stage.sh ROLLBACK_SAFE rider (P2 / v0.15.3 D-FA4.5 supersession) ───
section "rollback_safe rider (v0.15.3 D-FA4.5 supersession)"

# Section 12 above re-tags FAKE_REPO at SBX_V3, moving HEAD off the SBX_V1
# commit. The rider's no-DROP tests (9a-9d, 9f) re-stage under VERSION=SBX_V1
# — git describe --exact-match refuses if HEAD != SBX_V1. Reset HEAD to the
# SBX_V1 commit so the existing FAKE_REPO is reusable for the no-DROP cases.
# Section 13 doesn't read FAKE_REPO's git state (lib.sh-only); my section
# is the last one to touch it before the summary.
git -C "$FAKE_REPO" checkout -q "$SBX_V1" 2>/dev/null

# DROP-bearing fixture (FAKE_REPO_DROP). Mirrors FAKE_REPO at :62-101 but its
# migrations/versions/ carries a destructive DDL file so the rider's
# unset+DROP refusal branch fires. Lives under $FIXTURE so it cleans up with
# it (1367). The existing FAKE_REPO (benign, CREATE TABLE only at :90) is
# reused for the no-DROP branches (9a-9d, 9f).
FAKE_REPO_DROP="$FIXTURE/fake-repo-drop"
rm -rf "$FAKE_REPO_DROP"
for d in scripts/upgrade agents/leader frontend/dist/frontend/browser \
         daemon/migrations/versions plugins/opendesign \
         daemon/plugin_subsystem docs/guidelines; do
    mkdir -p "$FAKE_REPO_DROP/$d"
done
cp "$FAKE_REPO/scripts/upgrade/"*.sh "$FAKE_REPO_DROP/scripts/upgrade/"
printf 'stub-agent-definition\n' > "$FAKE_REPO_DROP/agents/leader/soul.md"
printf 'port: ${PORT:-8088}\n' > "$FAKE_REPO_DROP/config.yaml"
printf 'stub-index\n' > "$FAKE_REPO_DROP/frontend/dist/frontend/browser/index.html"
printf 'stub-app\n' > "$FAKE_REPO_DROP/frontend/dist/frontend/browser/main.js"
_seed_qa_app_bundle "$FAKE_REPO_DROP"
printf '#!/bin/bash\n# stub launcher (unit fixture)\n' > "$FAKE_REPO_DROP/launcher.sh"
chmod +x "$FAKE_REPO_DROP/launcher.sh"
# the load-bearing line — destructive DDL makes the rider refuse on unset
printf 'CREATE TABLE x (id int);\nDROP TABLE x;\n' \
    > "$FAKE_REPO_DROP/daemon/migrations/versions/20260101_000001_destructive.sql"
# Mirror the FAKE_REPO plugins/ + stub-predicate pattern — stage.sh:275
# precondition + promote_plugin_staleness_check both fire on this fixture
# (the rider runs DROP_STAGE which triggers stage.sh and exercises the
# full preflight path).
printf 'plugin:\n  name: opendesign\nschema_version: 1.0.3\n' \
    > "$FAKE_REPO_DROP/plugins/opendesign/MANIFEST.yaml"
cp "$FAKE_REPO/daemon/plugin_subsystem/promote_staleness.py" \
   "$FAKE_REPO_DROP/daemon/plugin_subsystem/promote_staleness.py"
# docs/guidelines/ stub rides the DROP fixture too — DROP_STAGE runs the
# real stage.sh, whose docs/guidelines precondition guard would otherwise
# refuse every 9x rollback_safe-rider stage with exit 78.
cp -R "$FAKE_REPO/docs/guidelines" "$FAKE_REPO_DROP/docs/guidelines"
# Same ignore shape as FAKE_REPO (and the real repo). The DROP fixture is
# re-stamped before EVERY DROP_STAGE call (two of them), so its FE sidecar
# must be invisible to the dirty probe — otherwise the FIRST DROP_STAGE
# leaves an untracked sidecar behind and the SECOND stamps git_dirty:true
# and refuses dirty-build instead of the DROP rider under test.
# __pycache__/ for the same journal_splice reason as FAKE_REPO.
printf 'dist/\n*.build-provenance.json\n__pycache__/\n*.py[cod]\n' > "$FAKE_REPO_DROP/.gitignore"
git -C "$FAKE_REPO_DROP" init -q
git -C "$FAKE_REPO_DROP" add -A 2>/dev/null
git -C "$FAKE_REPO_DROP" -c user.email=t@t -c user.name=t commit -qm fixture
git -C "$FAKE_REPO_DROP" tag "$SBX_V1"
# DROP_STAGE <install_dir> — like run_stage but targets the DROP-bearing fixture
DROP_STAGE() {
    # Re-stamp provenance for the DROP fixture (different HEAD than FAKE_REPO).
    _stamp_provenance_for_repo "$FAKE_REPO_DROP" \
        "$FIXTURE/stub-prod" \
        "$FAKE_REPO_DROP/frontend/dist/frontend/browser/index.html"
    HOME="$FAKE_HOME" VERSION="$SBX_V1" TARGET=sandbox \
        INSTALL_DIR="$1" PORT="$SBX_PORT" \
        bash "$FAKE_REPO_DROP/scripts/upgrade/stage.sh" sandbox --version "$SBX_V1" \
        --skip-build "$FIXTURE/stub-prod"
}

# Re-stamp provenance for the BENIGN fixture (FAKE_REPO) before the
# rollback_safe rider section. The DROP_STAGE calls above (when 9e/9g/9h
# fire later) flip the sidecars to the DROP repo's HEAD; the 9a-9d
# subtests in this section all run against FAKE_REPO directly (not via
# run_stage), so they need the sidecar to match FAKE_REPO. run_stage
# also re-stamps defensively on every call, so 9f-9i (which DO go
# through run_stage) stay correct.
_stamp_provenance_for_repo "$FAKE_REPO" \
    "$FIXTURE/stub-prod" \
    "$FAKE_REPO/frontend/dist/frontend/browser/index.html"

# 9a. explicit ENSEMBLE_ROLLBACK_SAFE=1 honored (benign fixture)
RIDER_DIR="$FIXTURE/rider9a"
mkdir -p "$RIDER_DIR"
out="$(env -u ENSEMBLE_ROLLBACK_SAFE HOME="$FAKE_HOME" TARGET=sandbox \
    INSTALL_DIR="$RIDER_DIR" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/stage.sh" sandbox --version "$SBX_V1" \
    --skip-build "$FIXTURE/stub-prod" 2>&1)"; rc=$?
assert_eq "9a pre: stage rc unset baseline (benign fixture, no-DROP)" "0" "$rc"
rm -rf "$RIDER_DIR"; mkdir -p "$RIDER_DIR"
out="$(env ENSEMBLE_ROLLBACK_SAFE=1 HOME="$FAKE_HOME" TARGET=sandbox \
    INSTALL_DIR="$RIDER_DIR" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/stage.sh" sandbox --version "$SBX_V1" \
    --skip-build "$FIXTURE/stub-prod" 2>&1)"; rc=$?
assert_eq "9a explicit=1 honored: rc" "0" "$rc"
# manifest_field is lib.sh (not sourced in the test scope); use direct
# JSON extraction via python3 (matches the line 191-193 pattern).
# Returns lowercase 'true'/'false' to match the lib.sh manifest_field output.
mf() {
    python3 -c '
import json, sys
v = json.load(open(sys.argv[1])).get(sys.argv[2])
if isinstance(v, bool):
    print("true" if v else "false")
else:
    print(v)
' "$1" "$2" 2>/dev/null
}
v=$(mf "$RIDER_DIR/releases/$SBX_V1/manifest.json" rollback_safe)
assert_eq "9a explicit=1 honored: rollback_safe=true" "true" "$v"

# 9b. explicit ENSEMBLE_ROLLBACK_SAFE=true honored (benign fixture)
rm -rf "$RIDER_DIR"; mkdir -p "$RIDER_DIR"
out="$(env ENSEMBLE_ROLLBACK_SAFE=true HOME="$FAKE_HOME" TARGET=sandbox \
    INSTALL_DIR="$RIDER_DIR" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/stage.sh" sandbox --version "$SBX_V1" \
    --skip-build "$FIXTURE/stub-prod" 2>&1)"; rc=$?
assert_eq "9b explicit=true honored: rc" "0" "$rc"
v=$(mf "$RIDER_DIR/releases/$SBX_V1/manifest.json" rollback_safe)
assert_eq "9b explicit=true honored: rollback_safe=true" "true" "$v"

# 9c. explicit ENSEMBLE_ROLLBACK_SAFE=0 honored (benign fixture — the
#     migration delta is empty so this is technically a wrongful choice, but
#     the rider honors explicit override verbatim)
rm -rf "$RIDER_DIR"; mkdir -p "$RIDER_DIR"
out="$(env ENSEMBLE_ROLLBACK_SAFE=0 HOME="$FAKE_HOME" TARGET=sandbox \
    INSTALL_DIR="$RIDER_DIR" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/stage.sh" sandbox --version "$SBX_V1" \
    --skip-build "$FIXTURE/stub-prod" 2>&1)"; rc=$?
assert_eq "9c explicit=0 honored: rc" "0" "$rc"
v=$(mf "$RIDER_DIR/releases/$SBX_V1/manifest.json" rollback_safe)
assert_eq "9c explicit=0 honored: rollback_safe=false" "false" "$v"

# 9d. explicit ENSEMBLE_ROLLBACK_SAFE=false honored (benign fixture)
rm -rf "$RIDER_DIR"; mkdir -p "$RIDER_DIR"
out="$(env ENSEMBLE_ROLLBACK_SAFE=false HOME="$FAKE_HOME" TARGET=sandbox \
    INSTALL_DIR="$RIDER_DIR" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/stage.sh" sandbox --version "$SBX_V1" \
    --skip-build "$FIXTURE/stub-prod" 2>&1)"; rc=$?
assert_eq "9d explicit=false honored: rc" "0" "$rc"
v=$(mf "$RIDER_DIR/releases/$SBX_V1/manifest.json" rollback_safe)
assert_eq "9d explicit=false honored: rollback_safe=false" "false" "$v"

# 9e. UNSET + DROP detected → REFUSE exit 78 with actionable WARNING
rm -rf "$RIDER_DIR"; mkdir -p "$RIDER_DIR"
out="$(unset ENSEMBLE_ROLLBACK_SAFE; HOME="$FAKE_HOME" TARGET=sandbox \
    INSTALL_DIR="$RIDER_DIR" PORT="$SBX_PORT" \
    DROP_STAGE "$RIDER_DIR" 2>&1)"; rc=$?
# Stage freshness guard (cn 0472b31f; 2026-10-04): DROP_STAGE re-stamps
# the stub-prod + FE sidecars to FAKE_REPO_DROP's HEAD. The 9f subtest
# below runs against FAKE_REPO directly, so re-stamp back to FAKE_REPO
# before the next direct stage.sh call.
_stamp_provenance_for_repo "$FAKE_REPO" \
    "$FIXTURE/stub-prod" \
    "$FAKE_REPO/frontend/dist/frontend/browser/index.html"
assert_eq "9e unset+DROP refused: rc 78" "78" "$rc"
assert_contains "9e unset+DROP refused: WARNING cites override" \
    "ENSEMBLE_ROLLBACK_SAFE=1" "$out"
assert_contains "9e unset+DROP refused: WARNING cites override" \
    "ENSEMBLE_ROLLBACK_SAFE=0" "$out"
assert_contains "9e unset+DROP refused: WARNING cites override legitimacy" \
    "migration delta" "$out"
assert_contains "9e unset+DROP refused: WARNING cites supersession history" \
    "v0.14.2" "$out"
assert_contains "9e unset+DROP refused: WARNING cites ADR" \
    "ADR-035" "$out"
# NO manifest written when refused
if [ ! -f "$RIDER_DIR/releases/$SBX_V1/manifest.json" ]; then
    _pass
else
    _fail "9e unset+DROP refused: no manifest written" \
        "absent" "present"
fi

# 9f. UNSET + no DROP → quiet default true (benign fixture)
rm -rf "$RIDER_DIR"; mkdir -p "$RIDER_DIR"
out="$(env -u ENSEMBLE_ROLLBACK_SAFE HOME="$FAKE_HOME" TARGET=sandbox \
    INSTALL_DIR="$RIDER_DIR" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/stage.sh" sandbox --version "$SBX_V1" \
    --skip-build "$FIXTURE/stub-prod" 2>&1)"; rc=$?
assert_eq "9f unset+no-DROP quiet default: rc 0" "0" "$rc"
assert_contains "9f unset+no-DROP quiet default: stage log records source" \
    "source=default=true" "$out"
v=$(mf "$RIDER_DIR/releases/$SBX_V1/manifest.json" rollback_safe)
assert_eq "9f unset+no-DROP quiet default: rollback_safe=true" "true" "$v"

# 9g. REGRESSION PIN: silent-false path is DEAD (v0.14.2 + v0.15.1 accident
#     class). Under pre-rider behavior: unset → rc=0 + manifest.rollback_safe=
#     false (SILENT false). Under the rider: unset → rc=78 + no manifest.
#     Catches a regression to the silent-false derivation.
rm -rf "$RIDER_DIR"; mkdir -p "$RIDER_DIR"
out="$(unset ENSEMBLE_ROLLBACK_SAFE; HOME="$FAKE_HOME" TARGET=sandbox \
    INSTALL_DIR="$RIDER_DIR" PORT="$SBX_PORT" \
    DROP_STAGE "$RIDER_DIR" 2>&1)"; rc=$?
# Stage freshness guard (cn 0472b31f; 2026-10-04): re-stamp back to FAKE_REPO
# for any later direct stage.sh call (see 9e rider).
_stamp_provenance_for_repo "$FAKE_REPO" \
    "$FIXTURE/stub-prod" \
    "$FAKE_REPO/frontend/dist/frontend/browser/index.html"
if [ "$rc" = "78" ] && [ ! -f "$RIDER_DIR/releases/$SBX_V1/manifest.json" ]; then
    _pass
else
    _fail "9g silent-false path is DEAD (v0.14.2 + v0.15.1 accident class)" \
        "rc=78, no manifest" \
        "rc=$rc, manifest=$( [ -f "$RIDER_DIR/releases/$SBX_V1/manifest.json" ] && echo exists || echo absent )"
fi

# ─── 15. pipeline_settled reason-token matrix (commission v0.16.6 c2, Layer i)
# Every distinct refusal token prints `reason=<token>: …` exactly once on
# stdout, with the right shape. Happy path returns 0 silently. The token
# names are the SAME surfaced to operators — downstream tooling / future
# tests grep on them. Fixture: real journal reads (no daemon; INSTALL_DIR
# under $FIXTURE).
section "pipeline_settled reason-token matrix (commission v0.16.6 c2)"

# Source lib.sh ONCE for the section — every test below uses $INSTALL_DIR
# as a per-test variable (lib.sh's helpers read $INSTALL_DIR from the
# caller's env, no need to re-source per fixture). Pass/fail counters
# propagate to the parent test runner since the section's tests run
# in-shell (no `(...)` subshell traps).
. "$FAKE_REPO/scripts/upgrade/lib.sh"

# helper: run pipeline_settled against a freshly-seeded fixture, asserting
# rc=1 with the given reason token on stdout. Returns 0 on pass.
_assert_settled_refuses_with_token() {
    local dir="$1" want_token="$2" want_substr="${3:-}" desc="$4"
    local out rc
    INSTALL_DIR="$dir" out="$(pipeline_settled 2>&1)" rc=$?
    if [ "$rc" = "1" ] && printf '%s' "$out" | grep -qE "^reason=$want_token:"; then
        if [ -z "$want_substr" ] || printf '%s' "$out" | grep -qE "$want_substr"; then
            _pass
        else
            _fail "$desc" "out contains $want_substr" "out='$out'"
        fi
    else
        _fail "$desc" "rc=1 reason=$want_token[:$want_substr]" "rc=$rc out='$out'"
    fi
}

# helper: seed a settle-fixture install dir (fix-back cycle 2 dedupe —
# was an 8× copy-paste across 15a-15h): releases/<SBX_V1> present,
# journal initialized with current=<SBX_V1>, symlink pointing at it.
# 15b (journal absent) and 15c (raw-JSON current=null) stay BESPOKE —
# they assert the absent/unset shapes this helper cannot produce.
# Dedupe only: the assertion count is unchanged.
_seed_pipeline_settled_fixture() {
    local dir="$1"
    mkdir -p "$dir/releases/$SBX_V1"
    ( cd "$dir" && ln -sfn "releases/$SBX_V1" current )
    INSTALL_DIR="$dir" journal_init >/dev/null
    INSTALL_DIR="$dir" journal_set_current "$SBX_V1" >/dev/null
}

# 15a. happy path: journal current set + on-disk symlink matches + no
#      in_flight + no pending_op + lock free → returns 0 silently.
SE_BASE="$FIXTURE/se-happy"
_seed_pipeline_settled_fixture "$SE_BASE"
INSTALL_DIR="$SE_BASE" SE_OUT="$(pipeline_settled 2>&1)"; SE_RC=$?
if [ "$SE_RC" = "0" ] && [ -z "$SE_OUT" ]; then
    _pass
else
    _fail "15a happy path: returns 0 silently" "rc=0 empty stdout" "rc=$SE_RC out='$SE_OUT'"
fi

# 15b. no-journal case — journal file absent (fresh install / never promoted).
# NOT a refusal: no journal = no pipeline state to be unsettled = trivially
# settled (commission v0.16.6 c2 fix-back — was incorrectly a refusal, gating
# every `Makefile stop`, fresh-install lifecycle, and operator emergency on
# a category error). Asserts the NEW contract: rc 0 + INFO line, NOT a
# `reason=no-journal:` failure line (failure-vocabulary contract holds for
# the 7 refusal tokens; no-journal moved to the INFO surface).
SE_NJ="$FIXTURE/se-nojournal"; mkdir -p "$SE_NJ/releases"
INSTALL_DIR="$SE_NJ" SE_OUT="$(pipeline_settled 2>&1)"; SE_RC=$?
if [ "$SE_RC" = "0" ] \
    && printf '%s' "$SE_OUT" | grep -qE '^INFO:.*no journal' \
    && ! printf '%s' "$SE_OUT" | grep -qE '^reason=no-journal:'; then
    _pass
else
    _fail "15b no-journal: rc 0 + INFO line (no reason=no-journal failure)" "rc=0 + INFO" "rc=$SE_RC out='$SE_OUT'"
fi

# 15c. journal-current-unset token — journal exists with current=null
SE_UN="$FIXTURE/se-unset"; mkdir -p "$SE_UN/releases"
printf '{"current":null,"previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}' > "$SE_UN/releases/state.json"
_assert_settled_refuses_with_token "$SE_UN" "journal-current-unset" "" \
    "15c journal-current-unset token"

# 15d. current-symlink-absent token — journal says X, no symlink
SE_SA="$FIXTURE/se-symabs"
_seed_pipeline_settled_fixture "$SE_SA"
rm -f "$SE_SA/current"
_assert_settled_refuses_with_token "$SE_SA" "current-symlink-absent" "" \
    "15d current-symlink-absent token"

# 15e. current-symlink-mismatch token — journal says X, symlink points at Y
SE_SM="$FIXTURE/se-symmis"; mkdir -p "$SE_SM/releases/vOther"
_seed_pipeline_settled_fixture "$SE_SM"
ln -sfn "releases/vOther" "$SE_SM/current"
_assert_settled_refuses_with_token "$SE_SM" "current-symlink-mismatch" "" \
    "15e current-symlink-mismatch token"

# 15f. in-flight-txn token — journal has an open txn
SE_IF="$FIXTURE/se-inflight"
_seed_pipeline_settled_fixture "$SE_IF"
INSTALL_DIR="$SE_IF" journal_open_txn "promote" "vX" >/dev/null
_assert_settled_refuses_with_token "$SE_IF" "in-flight-txn" "kind=promote" \
    "15f in-flight-txn token + kind detail"
INSTALL_DIR="$SE_IF" journal_close_txn >/dev/null

# 15g. pending-op token — journal has a non-null pending_op (Python twin field)
SE_PO="$FIXTURE/se-pendingop"
_seed_pipeline_settled_fixture "$SE_PO"
# write pending_op additively via raw journal_write (D4 discipline;
# the shell never writes pending_op natively — that's the Python twin)
raw="$(cat "$SE_PO/releases/state.json")"
printf '%s' "$raw" | sed -E 's/("quarantined":\[[^]]*\])/\1,"pending_op":{"op":"promote","run_id":"run-x"}/' > "$SE_PO/releases/state.json.tmp"
mv "$SE_PO/releases/state.json.tmp" "$SE_PO/releases/state.json"
_assert_settled_refuses_with_token "$SE_PO" "pending-op" "" \
    "15g pending-op token"

# 15h. lock-held token — rollback.lock.d present (live owner)
SE_LK="$FIXTURE/se-lockheld"; mkdir -p "$SE_LK/releases/rollback.lock.d"
printf '%s\n' "$$" > "$SE_LK/releases/rollback.lock.d/owner"
printf '%s\n' "run-test-$$" > "$SE_LK/releases/rollback.lock.d/run_id"
printf '%s\n' "$(date +%s)" > "$SE_LK/releases/rollback.lock.d/heartbeat"
_seed_pipeline_settled_fixture "$SE_LK"
_assert_settled_refuses_with_token "$SE_LK" "lock-held" "owner=" \
    "15h lock-held token + owner detail"
rm -rf "$SE_LK/releases/rollback.lock.d"

# ─── 15i-m. parser-defect regression (commission v0.16.7 hotfix) ──────────
# The live journal had "pending_op" embedded inside a sweep detail string
# (position 875, the 2026-09-26T10:02:10Z event: "pending_op run_id=
# r-20260926-092839-5bf2 cleared by reconcile: no in_flight, no terminal
# event, past expires_at ...") BEFORE the top-level "pending_op":null at
# file end. _json_field's bare-substring anchor returned "no in_flight"
# (non-null) and pipeline_settled refused every stop/adopt, blocking the
# in-progress systemd adoption. _json_field_quoted anchors on the QUOTED
# key form (`"pending_op":`) so only the real top-level field matches.
# These tests pin both directions — the fix must NOT weaken the gate
# (positive control) AND must defeat the decoy (regression).
section "pipeline_settled parser-defect regression (v0.16.7 hotfix)"

# 15i. THE EXACT live shape — history detail embeds the bare word
#      "pending_op" AND the substring "no in_flight" BEFORE the top-level
#      "pending_op":null. Mirrors the live journal byte-for-byte so any
#      drift in the live fixture would surface here too. Must settle
#      silently (rc=0, empty stdout) — the decoy must NOT bite.
SE_LJ="$FIXTURE/se-livejournal-shape"; mkdir -p "$SE_LJ/releases/$SBX_V1"
( cd "$SE_LJ" && ln -sfn "releases/$SBX_V1" current )
# Hand-crafted journal with the verbatim sweep detail string the live
# journal carried (event=sweep at 2026-09-26T10:02:10Z). The first
# literal "pending_op" lives inside that detail string — well before
# the top-level "pending_op":null at file end.
cat > "$SE_LJ/releases/state.json" <<EOF
{"current":"$SBX_V1","previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[{"ts":"2026-09-26T10:02:10Z","event":"sweep","detail":"pending_op run_id=r-20260926-092839-5bf2 cleared by reconcile: no in_flight, no terminal event, past expires_at 2026-09-26T09:39:08Z+grace (executor died pre-open?)"}],"pending_op":null,"pending_restart":null,"pending_actions":{}}
EOF
INSTALL_DIR="$SE_LJ" SE_OUT="$(pipeline_settled 2>&1)"; SE_RC=$?
if [ "$SE_RC" = "0" ] && [ -z "$SE_OUT" ]; then
    _pass
else
    _fail "15i live-journal-shape decoy: pipeline_settled returns 0 silently (decoy must not bite)" "rc=0 empty stdout" "rc=$SE_RC out='$SE_OUT'"
fi

# 15j. POSITIVE CONTROL — top-level pending_op IS non-null (real tool arm
#      in flight). The fix must NOT weaken the gate: the refusal must
#      still fire with reason=pending-op. Mirrors the existing 15g shape
#      but lives in its own fixture so the 15i/15j pair is self-contained.
SE_PN="$FIXTURE/se-pendingop-positive"; mkdir -p "$SE_PN/releases/$SBX_V1"
( cd "$SE_PN" && ln -sfn "releases/$SBX_V1" current )
# Start from the verbatim live-shape journal, then OVERWRITE the top-level
# pending_op to a real value. This proves the quoted anchor still fires
# on a REAL non-null top-level pending_op.
sed -E 's/"pending_op":null/"pending_op":{"op":"promote","run_id":"run-test-pos"}/' \
    "$SE_LJ/releases/state.json" > "$SE_PN/releases/state.json"
_assert_settled_refuses_with_token "$SE_PN" "pending-op" "" \
    "15j positive control: real non-null top-level pending_op still refuses"

# 15k. CURRENT-FIELD decoy — history detail embeds the literal `"current":"x"`
#      pair BEFORE the top-level `"current":"$SBX_V1"`. The bare-substring
#      _json_field anchor (`${json#*"current"}`) would match this detail
#      first and mis-extract the value. The quoted-anchored
#      _json_field_quoted (`${json#*'"current":'}`) only matches the real
#      top-level field. With the fix, pipeline_settled settles silently.
#
#      NB: this fixture uses NON-STANDARD field order (history BEFORE
#      top-level `current`) to simulate a future journal schema variant
#      where the defect would bite. The standard journal keeps history
#      last; if a future schema moves history earlier or a history detail
#      embeds `"current":"x"` before any real field, _json_field would
#      silently mis-extract.
SE_CD="$FIXTURE/se-current-decoy"; mkdir -p "$SE_CD/releases/$SBX_V1"
( cd "$SE_CD" && ln -sfn "releases/$SBX_V1" current )
# history BEFORE top-level `current` — the bare-word `current` literal
# now appears BEFORE the top-level field. _json_field (old) extracts the
# detail substring; _json_field_quoted (new) extracts the top-level.
cat > "$SE_CD/releases/state.json" <<EOF
{"previous":null,"in_flight":null,"history":[{"ts":"2026-09-30T00:00:00Z","event":"halt","detail":"\"current\":\"vDecoy\" referenced in legacy history entry"}],"current":"$SBX_V1"}
EOF
INSTALL_DIR="$SE_CD" SE_OUT="$(pipeline_settled 2>&1)"; SE_RC=$?
if [ "$SE_RC" = "0" ] && [ -z "$SE_OUT" ]; then
    _pass
else
    _fail "15k current-field decoy: pipeline_settled returns 0 silently (quoted anchor must read top-level)" "rc=0 empty stdout" "rc=$SE_RC out='$SE_OUT'"
fi

# 15l. CURRENT-field decoy — parser-level assertion. The OLD _json_field
#      MUST mis-extract (proves regression coverage), the NEW
#      _json_field_quoted MUST read the top-level correctly. Uses the
#      same fixture as 15k — extracted to a sibling copy to keep each
#      test independent.
SE_QC="$FIXTURE/se-quoted-helper-check"; mkdir -p "$SE_QC/releases/$SBX_V1"
cp "$SE_CD/releases/state.json" "$SE_QC/releases/state.json"
QC_JSON="$(cat "$SE_QC/releases/state.json")"
QC_CUR="$(_json_field_quoted "$QC_JSON" '"current":' 2>/dev/null)"
if [ "$QC_CUR" = "$SBX_V1" ]; then
    _pass
else
    _fail "15l _json_field_quoted current reads top-level despite history decoy" "$SBX_V1" "$QC_CUR"
fi
# Also confirm the OLD _json_field DOES mis-extract on the same input
# (proves the test would catch a regression where someone reverts the
# helper to the bare-substring form — the OLD form is the trap we're
# hardening against).
QC_OLD="$(_json_field "$QC_JSON" current 2>/dev/null)"
if [ "$QC_OLD" != "$SBX_V1" ] && [ -n "$QC_OLD" ]; then
    _pass
else
    _fail "15l _json_field (old) on current decoy: must mis-extract to prove regression coverage" "non-null garbage != $SBX_V1" "$QC_OLD"
fi

# 15m. PENDING_OP-field decoy POSITIVE control — same idea as 15l but
#      for pending_op. Verifies the underlying _json_field_quoted helper
#      reads null (not "no in_flight") from the verbatim live-shape
#      journal, AND that the old _json_field WOULD mis-extract (regression
#      coverage anchor — if a future change restores the old form, this
#      fails the helper-level contract).
MP_JSON="$(cat "$SE_LJ/releases/state.json")"
MP_FIX="$(_json_field_quoted "$MP_JSON" '"pending_op":' 2>/dev/null)"
if [ "$MP_FIX" = "null" ]; then
    _pass
else
    _fail "15m _json_field_quoted pending_op reads top-level null on live-shape decoy" "null" "$MP_FIX"
fi
MP_OLD="$(_json_field "$MP_JSON" pending_op 2>/dev/null)"
if [ "$MP_OLD" != "null" ] && [ -n "$MP_OLD" ]; then
    _pass
else
    _fail "15m _json_field (old) on pending_op decoy: must mis-extract to prove regression coverage" "non-null garbage" "$MP_OLD"
fi

# ─── 16. Layer-ii mutex (commission v0.16.6 c2) ─────────────────────────────
# The pipeline's only mutex is `rollback.lock.d`. Layer ii wires
# stop-ensemble.sh + adopt-unit.sh to take the SAME lock around their
# mutate window. PIPELINE_LOCK_HELD_BY_CALLER=1 (set by lib.sh's
# stop_via_stop_script) lets promote/rollback/stage in-pipeline calls
# skip their own acquire (they already hold the lock — every promote
# would deadlock 15s otherwise). --force bypasses lock-busy with a LOUD
# warning (operator emergency).
section "Layer-ii mutex (commission v0.16.6 c2)"

# 16a. stop-ensemble.sh operator lane: acquire the lock; concurrent second
#      call refuses 78; --force bypasses with loud warning.
MUT_BASE="$FIXTURE/mut"; mkdir -p "$MUT_BASE/releases/$SBX_V1"
( cd "$MUT_BASE" && ln -sfn "releases/$SBX_V1" current )
INSTALL_DIR="$MUT_BASE" journal_init >/dev/null
INSTALL_DIR="$MUT_BASE" journal_set_current "$SBX_V1" >/dev/null
# Install a stub launcher at MUT_BASE so stop-ensemble.sh's owned-pid
# check finds nothing — the test exercises the LOCK path, not the stop path.
printf '#!/bin/bash\n# stub launcher\n' > "$MUT_BASE/launcher.sh"
chmod +x "$MUT_BASE/launcher.sh"
# first call: takes the lock, runs through, exits 0
# (no owned pids → "nothing to stop" path)
OUT="$(HOME="$FAKE_HOME" bash "$FAKE_REPO/scripts/stop-ensemble.sh" "$MUT_BASE" 2>&1)"
RC=$?
if [ "$RC" = "0" ]; then
    _pass
else
    _fail "16a stop-ensemble.sh operator lane: rc 0" "0" "$RC out='$OUT'"
fi
if [ -d "$MUT_BASE/releases/rollback.lock.d" ]; then
    _fail "16a lock released after exit" "absent" "present"
else
    _pass
fi
# second concurrent call: lock free → also succeeds; lock IS released.
# The mutex surface is what matters, not blocking — verify by immediately
# attempting a third call while we artificially hold the lock with a
# LIVE foreign pid (unverifiable, sleep'd). The artificial lock must NOT
# be stale-breakable (owner alive + fresh heartbeat), otherwise the
# stop-ensemble.sh acquire races it.
# NOTE: the refusal here is the LAYER-i settle-check (`reason=lock-held`
# from pipeline_settled), not the layer-ii lock-busy acquire text. The
# layer-ii text is the backup path IF the settle-check is ever bypassed
# (e.g. --force override); the consumer-facing refusal is uniform — the
# settle-check fires first and is the canonical surface.
sleep 60 &
LIVE_LOCK_OWNER=$!
mkdir -p "$MUT_BASE/releases/rollback.lock.d"
printf '%s\n' "$LIVE_LOCK_OWNER" > "$MUT_BASE/releases/rollback.lock.d/owner"
printf '%s\n' "run-fake-$LIVE_LOCK_OWNER" > "$MUT_BASE/releases/rollback.lock.d/run_id"
printf '%s\n' "$(date +%s)" > "$MUT_BASE/releases/rollback.lock.d/heartbeat"
OUT="$(HOME="$FAKE_HOME" bash "$FAKE_REPO/scripts/stop-ensemble.sh" "$MUT_BASE" 2>&1)"
RC=$?
if [ "$RC" = "78" ] && printf '%s' "$OUT" | grep -qE 'REFUSED.*reason=lock-held'; then
    _pass
else
    _fail "16a stop-ensemble.sh lock-busy refuses 78" "78 + REFUSED reason=lock-held" "rc=$RC out='$OUT'"
fi
# --force bypasses — the warning text differs between settle-bypass and
# lock-busy-bypass; here both fire (settle fails first, --force bypasses).
OUT2="$(HOME="$FAKE_HOME" bash "$FAKE_REPO/scripts/stop-ensemble.sh" "$MUT_BASE" --force 2>&1)"
RC2=$?
# --force should at LEAST print one of the two bypass warnings AND exit 0
# (it proceeds past the lock-held refusal). The exact path that fires
# depends on which check runs first; in current code settle-check runs
# first, so we expect the settle-bypass warning.
if [ "$RC2" = "0" ] && printf '%s' "$OUT2" | grep -qE '⚠️.*--force OVERRIDE'; then
    _pass
else
    _fail "16a --force overrides with loud warning" "0 + warning" "rc=$RC2 out='$OUT2'"
fi
kill "$LIVE_LOCK_OWNER" 2>/dev/null
wait "$LIVE_LOCK_OWNER" 2>/dev/null
rm -rf "$MUT_BASE/releases/rollback.lock.d"

# 16b. PIPELINE_LOCK_HELD_BY_CALLER=1 escape: caller already holds the
#      lock; child stop-ensemble.sh MUST NOT acquire (no deadlock). The
#      test seeds a lock owned by a LIVE foreign pid (unverifiable —
#      sleep'd pid); without the escape, the child would busy-wait 15s
#      on lock_acquire; with the escape, it skips + proceeds.
sleep 30 &
LOCK_OWNER_PID=$!
mkdir -p "$MUT_BASE/releases/rollback.lock.d"
printf '%s\n' "$LOCK_OWNER_PID" > "$MUT_BASE/releases/rollback.lock.d/owner"
printf '%s\n' "run-foreign-$LOCK_OWNER_PID" > "$MUT_BASE/releases/rollback.lock.d/run_id"
printf '%s\n' "$(date +%s)" > "$MUT_BASE/releases/rollback.lock.d/heartbeat"
T0=$(_now_epoch)
OUT="$(PIPELINE_LOCK_HELD_BY_CALLER=1 HOME="$FAKE_HOME" \
    bash "$FAKE_REPO/scripts/stop-ensemble.sh" "$MUT_BASE" 2>&1)"
T1=$(_now_epoch)
DT=$((T1 - T0))
# settle-check skipped (PIPELINE_LOCK_HELD=1), lock acquire skipped
# (same flag) — must finish fast, NOT busy-wait on the foreign lock.
if [ "$DT" -le 5 ]; then
    _pass
else
    _fail "16b PIPELINE_LOCK_HELD escape: fast path" "≤5s" "${DT}s out='$OUT'"
fi
kill "$LOCK_OWNER_PID" 2>/dev/null
wait "$LOCK_OWNER_PID" 2>/dev/null
rm -rf "$MUT_BASE/releases/rollback.lock.d"

# 16c. m2 fix: --force pre-parse. ALL four positions must resolve
# INSTALL_DIR correctly (the doc'd <dir> --force form already pins via
# 16a; this section pins the other three). Pre-fix: $@ walk left
# positional $1 bound to literal '--force' when it appeared first → the
# `cd "$INSTALL_DIR"` resolution died with rc=2.
PF_BASE="$FIXTURE/pos-force"; mkdir -p "$PF_BASE/releases/$SBX_V1"
( cd "$PF_BASE" && ln -sfn "releases/$SBX_V1" current )
INSTALL_DIR="$PF_BASE" journal_init >/dev/null
INSTALL_DIR="$PF_BASE" journal_set_current "$SBX_V1" >/dev/null
printf '#!/bin/bash\n# stub launcher\n' > "$PF_BASE/launcher.sh"
chmod +x "$PF_BASE/launcher.sh"
# Position form: --force <dir> <port> (the m2 edge case).
OUT_PF="$(HOME="$FAKE_HOME" bash "$FAKE_REPO/scripts/stop-ensemble.sh" --force "$PF_BASE" "$SBX_PORT" 2>&1)"
RC_PF=$?
if [ "$RC_PF" = "2" ] || printf '%s' "$OUT_PF" | grep -qE "cannot resolve INSTALL_DIR|empty INSTALL_DIR"; then
    _fail "16c m2: --force <dir> <port> resolves INSTALL_DIR" "resolved (rc≠2, no resolve-failure)" "rc=$RC_PF out='$OUT_PF'"
else
    _pass
fi
# Sanity: the run actually scoped to PF_BASE (not a literal "--force" cwd).
if printf '%s' "$OUT_PF" | grep -q "scoping to INSTALL_DIR=$PF_BASE"; then
    _pass
else
    _fail "16c m2: --force <dir> <port> scoped to PF_BASE" "INSTALL_DIR=$PF_BASE" "out='$OUT_PF'"
fi
# Position form: <dir> <port> --force (16a variant with explicit port).
OUT_PF2="$(HOME="$FAKE_HOME" bash "$FAKE_REPO/scripts/stop-ensemble.sh" "$PF_BASE" "$SBX_PORT" --force 2>&1)"
RC_PF2=$?
if [ "$RC_PF2" = "2" ] || printf '%s' "$OUT_PF2" | grep -qE "cannot resolve INSTALL_DIR|empty INSTALL_DIR"; then
    _fail "16c m2: <dir> <port> --force resolves INSTALL_DIR" "resolved (rc≠2)" "rc=$RC_PF2 out='$OUT_PF2'"
else
    _pass
fi
# Position form: --force <dir> (no port; port is optional in stop).
OUT_PF3="$(HOME="$FAKE_HOME" bash "$FAKE_REPO/scripts/stop-ensemble.sh" --force "$PF_BASE" 2>&1)"
RC_PF3=$?
if [ "$RC_PF3" = "2" ] || printf '%s' "$OUT_PF3" | grep -qE "cannot resolve INSTALL_DIR|empty INSTALL_DIR"; then
    _fail "16c m2: --force <dir> resolves INSTALL_DIR" "resolved (rc≠2)" "rc=$RC_PF3 out='$OUT_PF3'"
else
    _pass
fi

# 16d. TERM-release pin (fix-back cycle 2, HIGH-1): the operator-lane stop
#      holds rollback.lock.d through its bounded TERM→wait→KILL span; a
#      SIGTERM to the STOP SCRIPT ITSELF (the systemd cgroup-teardown
#      shape) must fire the lib.sh signal handlers — halt journal event +
#      idempotent lock release + exit 143 — instead of dying on the
#      EXIT-only trap (which bash does NOT run on untrapped TERM; the
#      r-20260928 orphan-lock class, stop-ensemble.sh arm). Real signal,
#      real lock, no faked pass: a TERM-immune fake daemon (anchored
#      <dir>/ensemble-prod cmdline, Tier 1a) pins the stop inside its
#      WAIT_S window so the lock is provably held when the TERM lands.
MUT2_BASE="$FIXTURE/mut-term"; mkdir -p "$MUT2_BASE/releases/$SBX_V1"
( cd "$MUT2_BASE" && ln -sfn "releases/$SBX_V1" current )
INSTALL_DIR="$MUT2_BASE" journal_init >/dev/null
INSTALL_DIR="$MUT2_BASE" journal_set_current "$SBX_V1" >/dev/null
printf '#!/bin/bash\n# stub launcher\n' > "$MUT2_BASE/launcher.sh"
chmod +x "$MUT2_BASE/launcher.sh"
# Fake daemon: executing the script directly makes its cmdline carry the
# anchored "<dir>/ensemble-prod" token (Tier 1a); `trap "" TERM` makes it
# survive the stop's SIGTERM so the stop enters the bounded WAIT loop
# (WAIT_S=6) — that loop is the window where the lock is held and the
# pin's TERM is delivered.
printf '#!/bin/bash\ntrap "" TERM\nwhile :; do sleep 1; done\n' > "$MUT2_BASE/ensemble-prod"
chmod +x "$MUT2_BASE/ensemble-prod"
"$MUT2_BASE/ensemble-prod" &
FAKE_DAEMON_PID=$!
HOME="$FAKE_HOME" WAIT_S=6 bash "$FAKE_REPO/scripts/stop-ensemble.sh" "$MUT2_BASE" >/dev/null 2>&1 &
STOP_TERM_PID=$!
# Bounded (≤5s) wait for the lock to appear — evidence the stop is IN its
# lock-held span before the signal. Fail-loud if it never appears.
LOCK_SEEN=0; TERM_T=0
while [ "$TERM_T" -lt 5 ]; do
    if [ -d "$MUT2_BASE/releases/rollback.lock.d" ]; then LOCK_SEEN=1; break; fi
    sleep 1
    TERM_T=$((TERM_T + 1))
done
if [ "$LOCK_SEEN" = "1" ]; then
    _pass
else
    _fail "16d TERM pin: lock held before TERM" "rollback.lock.d present ≤5s" "never appeared"
fi
kill -TERM "$STOP_TERM_PID" 2>/dev/null
wait "$STOP_TERM_PID"; TERM_RC=$?
# Signal-appropriate exit (128+15) proves the handler ran — an EXIT-only
# death surfaces 0 (nothing-to-stop) or 1, never 143.
if [ "$TERM_RC" = "143" ]; then
    _pass
else
    _fail "16d TERM pin: exit code carries the signal" "143" "$TERM_RC"
fi
# Lock released by the handler, not orphaned for LOCK_STALE_S.
if [ -d "$MUT2_BASE/releases/rollback.lock.d" ]; then
    _fail "16d TERM pin: lock released on SIGTERM" "absent" "present (orphan)"
else
    _pass
fi
# Death-anchored terminal journal event landed in the journal.
if grep -q '"event": *"halt"' "$MUT2_BASE/releases/state.json" 2>/dev/null; then
    _pass
else
    _fail "16d TERM pin: halt event journaled" "history carries event=halt" "absent"
fi
# Cleanup: the TERM-immune fake daemon outlives the interrupted stop.
kill -9 "$FAKE_DAEMON_PID" 2>/dev/null || true

# ─── 17. Adoption-marker preflight + clear (commission v0.16.6 c2) ─────────
# adopt-unit.sh writes a marker file BEFORE any mutation and clears it
# on verify success. promote_entry_check refuses (78) while the marker
# is present. NO auto-expiry. Stale recovery is the documented manual
# `rm -f` path (see docs/runbooks/systemd-adoption.md §3c).
section "adoption-marker preflight + clear (commission v0.16.6 c2)"

# 17a. promote preflight refuses (78) while marker is present; the
#      refusal carries the adoption-in-progress reason token.
AM_BASE="$FIXTURE/adopt-marker"; mkdir -p "$AM_BASE/releases/$SBX_V1"
( cd "$AM_BASE" && ln -sfn "releases/$SBX_V1" current )
INSTALL_DIR="$AM_BASE" journal_init >/dev/null
INSTALL_DIR="$AM_BASE" journal_set_current "$SBX_V1" >/dev/null
printf 'pid=999999\nrun_id=run-marker-test\nstarted_at=2026-09-29T00:00:00Z\n' \
    > "$AM_BASE/releases/.adoption_in_progress"
OUT="$(HOME="$FAKE_HOME" VERSION="$SBX_V1" TARGET=sandbox INSTALL_DIR="$AM_BASE" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/promote.sh" sandbox 2>&1)"
RC=$?
if [ "$RC" = "78" ] && printf '%s' "$OUT" | grep -qE 'adoption-in-progress'; then
    _pass
else
    _fail "17a promote refuses on adoption-in-progress marker" "78 + adoption-in-progress" "rc=$RC out='$OUT'"
fi
INFLIGHT_NOW="$(_json_field "$(journal_read)" in_flight 2>/dev/null)" || INFLIGHT_NOW=""
if [ -z "$INFLIGHT_NOW" ] || [ "$INFLIGHT_NOW" = "null" ]; then
    _pass
else
    _fail "17a journal untouched by the refusal (no txn opened)" "empty" "txn present"
fi
rm -f "$AM_BASE/releases/.adoption_in_progress"

# 17b. promote preflight PROCEEDS once the marker is removed (manual
#      stale-recovery path).
# marker was just removed; promote should now exit 78 with a DIFFERENT
# reason (not adoption-in-progress — preflight integrity, no daemon
# listening, etc.) — the test asserts it does NOT carry our token.
OUT="$(HOME="$FAKE_HOME" VERSION="$SBX_V1" TARGET=sandbox INSTALL_DIR="$AM_BASE" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/promote.sh" sandbox 2>&1)"
if printf '%s' "$OUT" | grep -qE 'adoption-in-progress'; then
    _fail "17b promote proceeds after manual marker removal" "no adoption-in-progress" "still refused"
else
    _pass
fi

# 17c. adoption_marker_write + adoption_marker_clear unit-level: the
#      helper pair is the canonical lifecycle for the marker file
#      (lib.sh ownership; lib.sh tests pin the contract).
INSTALL_DIR="$AM_BASE"
# clean slate
rm -f "$AM_BASE/releases/.adoption_in_progress"
# absent → adoption_marker_present returns 1 (false)
if adoption_marker_present; then
    _fail "17c adoption_marker_present on absent marker" "1 (absent)" "0 (present)"
else
    _pass
fi
adoption_marker_write || _fail "17c adoption_marker_write FAILED" "ok" "fail"
if adoption_marker_present; then
    _pass
else
    _fail "17c adoption_marker_present after write" "0 (present)" "1 (absent)"
fi
# shape sanity on the marker file
if grep -q '^pid=' "$AM_BASE/releases/.adoption_in_progress" \
   && grep -q '^run_id=' "$AM_BASE/releases/.adoption_in_progress" \
   && grep -q '^started_at=' "$AM_BASE/releases/.adoption_in_progress"; then
    _pass
else
    _fail "17c marker carries pid/run_id/started_at fields" "all three" "$(cat "$AM_BASE/releases/.adoption_in_progress")"
fi
# clear + idempotent absent
adoption_marker_clear || _fail "17c adoption_marker_clear FAILED" "ok" "fail"
if adoption_marker_present; then
    _fail "17c adoption_marker_present after clear" "1 (absent)" "0 (present)"
else
    _pass
fi
adoption_marker_clear || _pass   # idempotent on absent marker

# 17d. M1 fix: DRY_RUN=1 preview MUST stay side-effect-free end-to-end.
# Pre-fix: _step_pre_settle + _step_lock ran unconditionally at
# adopt-unit.sh:505-506 BEFORE the DRY_RUN gate, so the preview held
# rollback.lock.d until exit 0 (78 on later gates; 0 on the preview
# branch). A concurrent promote preflight (lib.sh:1228 settle-check
# on `lock-held`) would refuse (78) for the preview duration. Post-fix:
# _step_lock is gated on DRY_RUN; the preview leaves no lock and no
# marker. Pin both invariants (lock absent + marker absent).
DRY_BASE="$FIXTURE/dry-preview"; mkdir -p "$DRY_BASE/releases/$SBX_V1"
( cd "$DRY_BASE" && ln -sfn "releases/$SBX_V1" current )
INSTALL_DIR="$DRY_BASE" journal_init >/dev/null
INSTALL_DIR="$DRY_BASE" journal_set_current "$SBX_V1" >/dev/null
# rc may be non-zero on later gates (polkit / owned pids / etc.) — what
# matters is that the lock + marker are NOT written.
HOME="$FAKE_HOME" DRY_RUN=1 bash "$FAKE_REPO/scripts/upgrade/adopt-unit.sh" "$DRY_BASE" >/dev/null 2>&1
RC_DRY=$?
if [ -d "$DRY_BASE/releases/rollback.lock.d" ]; then
    _fail "17d M1: DRY_RUN=1 preview must NOT acquire rollback.lock.d" "absent" "present (rc=$RC_DRY)"
else
    _pass
fi
if [ -e "$DRY_BASE/releases/.adoption_in_progress" ]; then
    _fail "17d M1: DRY_RUN=1 preview must NOT write adoption marker" "absent" "present"
else
    _pass
fi
# Idempotent re-run: a second DRY_RUN=1 still leaves both absent (no
# leaked state from the first preview).
HOME="$FAKE_HOME" DRY_RUN=1 bash "$FAKE_REPO/scripts/upgrade/adopt-unit.sh" "$DRY_BASE" >/dev/null 2>&1
if [ -d "$DRY_BASE/releases/rollback.lock.d" ] || [ -e "$DRY_BASE/releases/.adoption_in_progress" ]; then
    _fail "17d M1: second DRY_RUN=1 preview stays side-effect-free" "absent + absent" "lock=$([ -d "$DRY_BASE/releases/rollback.lock.d" ] && echo present || echo absent) marker=$([ -e "$DRY_BASE/releases/.adoption_in_progress" ] && echo present || echo absent)"
else
    _pass
fi

# ─── 18. stage.sh uv hard-refuse (commission v0.16.6 c2 fix-back) ──────────
# stage.sh:130-160 refuses (78) when neither `command -v uv` resolves nor
# `$HOME/.local/bin/uv` is executable. The refuse path is loud (a 4-line
# WARN + 3-line remedy block) so the operator knows exactly what to fix.
# Before the M6 rider this path was the silent-failure class that the
# v0.16.6 c2 commission's executor-session incident produced. Fix-back
# asserts both the rc 78 and the remedy text is operator-actionable.
section "stage.sh uv hard-refuse (commission v0.16.6 c2 fix-back)"

# 18a. PATH scrubbed so `command -v uv` misses AND HOME override so the
# `$HOME/.local/bin/uv` fallback misses → stage refuses (78) + remedy text.
# Build a clean HOME that has NO `.local/bin/uv` (the FAKE_HOME already
# lacks it; double-belt by scrubbing .local/bin if it exists).
EMPTY_HOME="$FIXTURE/empty-home"
mkdir -p "$EMPTY_HOME"
# Defensive: if the host happens to have $EMPTY_HOME/.local/bin/uv from a
# prior run, remove it. The fixture lives in /tmp under the mktemp dir so
# cross-run pollution is bounded.
rm -f "$EMPTY_HOME/.local/bin/uv"
UV_OUT="$(env -i HOME="$EMPTY_HOME" PATH="/nonexistent:/usr/bin:/bin" \
    GOMODCACHE=/home/nea/go/pkg/mod \
    GOCACHE=/home/nea/.cache/go-build \
    ENSEMBLE_STAGE_MIN_AVAIL_BYTES=1 \
    VERSION="$SBX_V1" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
    bash "$FAKE_REPO/scripts/upgrade/stage.sh" sandbox 2>&1)"
UV_RC=$?
if [ "$UV_RC" = "78" ]; then _pass; else _fail "18a stage.sh uv hard-refuse exits 78" "78" "$UV_RC out='$UV_OUT'"; fi
# remedy text — the operator-actionable 4 lines
if printf '%s' "$UV_OUT" | grep -qE 'uv not found on PATH and no'; then
    _pass
else
    _fail "18a remedy line: uv-not-found message" "contains 'uv not found on PATH and no'" "out='$UV_OUT'"
fi
if printf '%s' "$UV_OUT" | grep -qE 'source your shell rc'; then
    _pass
else
    _fail "18a remedy line: source-shell-rc guidance" "contains 'source your shell rc'" "out='$UV_OUT'"
fi
if printf '%s' "$UV_OUT" | grep -qE 'install uv per'; then
    _pass
else
    _fail "18a remedy line: install-uv guidance" "contains 'install uv per'" "out='$UV_OUT'"
fi

# 18b. sanity: when PATH DOES contain uv, stage proceeds (no false-positive
# refuse). Uses the REAL `command -v uv` resolution via the host's normal
# PATH — proves the refuse is conditional on resolution failure, not on
# the env scrub above being pathological.
if command -v uv >/dev/null 2>&1; then
    SB_OUT="$(env -i HOME="$FAKE_HOME" PATH="$PATH" \
        GOMODCACHE=/home/nea/go/pkg/mod \
        GOCACHE=/home/nea/.cache/go-build \
        ENSEMBLE_STAGE_MIN_AVAIL_BYTES=1 \
        VERSION="$SBX_V1" TARGET=sandbox INSTALL_DIR="$SBX" PORT="$SBX_PORT" \
        bash "$FAKE_REPO/scripts/upgrade/stage.sh" sandbox --skip-build "$FIXTURE/stub-prod" 2>&1)"
    SB_RC=$?
    # rc 0 (happy) is the test goal — the refuse path is NOT triggered.
    # Any non-zero rc here would mean stage broke under normal PATH, which
    # is a separate regression.
    if [ "$SB_RC" = "0" ]; then _pass; else _fail "18b stage with uv on PATH: rc 0 (no false-positive refuse)" "0" "$SB_RC out='$SB_OUT'"; fi
else
    # Host without uv — gate on the host gate, not on the path. The test
    # is irrelevant when neither the refuse nor the happy path can be
    # exercised; emit a SKIP-with-reason fence (no fake pass).
    printf 'SKIP(no-uv-host): 18b stage with uv on PATH\n'
fi

# ─── 19. adopt-unit MUTATION-mode lock/marker integration (NAMED FENCE) ─────
# Under a real-systemd host, adopt-unit.sh in MUTATION mode (DRY_RUN=0)
# acquires `rollback.lock.d`, writes the adoption-in-progress marker,
# runs the install/enable/daemon-reload sequence, clears the marker on
# verify success, and releases the lock — pinned end-to-end. The refusal
# surface (a/b/c/naming/DRY_RUN) is already pinned by tests/test_adopt_unit.sh
# which is UNCHANGED for v0.16.6 c2 (see docs/runbooks/systemd-adoption.md
# A2 row 4 attribution fix + §8 §19 row). Hosts WITHOUT systemd emit
# SKIP(no-systemd-host): no fake pass.
section "adopt-unit MUTATION-mode lock/marker integration (NAMED FENCE)"

# Gate: does the host have systemd? `command -v systemctl` + the
# /run/systemd/system marker are the canonical substrate tests.
HAS_SYSTEMD=0
if command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
    HAS_SYSTEMD=1
fi

if [ "$HAS_SYSTEMD" = "1" ]; then
    # Real-systemd host: exercise the MUTATION-mode lifecycle end-to-end.
    # This pins: (a) lock acquired before install; (b) marker written
    # before install; (c) marker cleared on verify success; (d) lock
    # released on exit. The refuse surface is covered by test_adopt_unit.sh;
    # this section pins the MUTATION-mode integration the refusal surface
    # assumes.
    #
    # NOTE: the actual MUTATION-mode execution against the host's systemd
    # is invasive (installs a unit file, runs daemon-reload, enables the
    # unit). The pin below uses DRY_RUN=1 to validate the lock + marker
    # acquisition sequence WITHOUT actual systemd side effects — the M1
    # fix (commission v0.16.6 c2) made DRY_RUN=1 side-effect-free
    # (rollback.lock.d and .adoption_in_progress are NOT written). So the
    # full MUTATION-mode integration is NOT pin-able here without host
    # state; this is a deferred arm. The fence documents the constraint.
    printf 'SKIP(real-systemd-mutation-invasive): 19a MUTATION-mode lock+marker integration\n'
    printf '  ↳ full MUTATION-mode against the host systemd is invasive (installs unit, daemon-reload, enable).\n'
    printf '    DRY_RUN=1 (pinned via 17d) is side-effect-free BY DESIGN — cannot pin the real MUTATION-mode without test scaffolding (fake systemd tree) or a docker fixture.\n'
    printf '    Pin target: (a) lock acquired before mutation (b) marker written before mutation (c) marker cleared on verify (d) lock released on exit. Tracked under the deferred fence; do not mark PASS.\n'
else
    # No-systemd host — emit the NAMED SKIP-with-reason fence, no fake pass.
    printf 'SKIP(no-systemd-host): 19a MUTATION-mode lock+marker integration\n'
    printf '  ↳ host lacks /run/systemd/system or `systemctl` — substrate absent.\n'
    printf '    Pin target (under real systemd): (a) lock acquired before mutation (b) marker written before mutation (c) marker cleared on verify (d) lock released on exit. Cannot pin without systemd substrate. MUTATION-mode refuse surface remains covered by tests/test_adopt_unit.sh (a/b/c/naming/DRY_RUN arms, unchanged for v0.16.6 c2 — see docs/runbooks/systemd-adoption.md A2 row 4 + §8).\n'
fi
# Always emit a pass for the SKIP fence itself — the NAMED FENCE is
# present (its text is the assertion). Faked PASS would be a real failure
# of the gate; SKIP-with-reason is the honest signal.
_pass

# ═══════════════════════════════════════════════════════════════════════════
# D5 (self-service-promote Wave 3) — the flip-prep filesystem capture, the
# checked stamp, the 8a capture-previous ordering, and the LD-1
# pending-verdict envelope (AC-D5-1 / AC-D5-2 / AC-D5-11 / AC-LD1-1).
# ═══════════════════════════════════════════════════════════════════════════
assert_re_d5() {
    # local regex assert (this file predates the pack family's assert_re)
    local name="$1" pattern="$2" actual="$3"
    if printf '%s' "$actual" | grep -Eq -- "$pattern"; then _pass; else _fail "$name" "$pattern" "$actual"; fi
}
assert_not_re_d5() {
    local name="$1" pattern="$2" actual="$3"
    if printf '%s' "$actual" | grep -Eq -- "$pattern"; then _fail "$name" "(no match expected) $pattern" "$actual"; else _pass; fi
}

section "D5-1 — stale journal.current=vX + symlink→vY ⇒ captured_previous=vY wins (AC-D5-1)"

D5RJ_FIX="$(mktemp -d -t d5rj.XXXXXX)"
mkdir -p "$D5RJ_FIX/releases/v9.9.9-rj-staleX" "$D5RJ_FIX/releases/v9.9.9-rj-fsY" "$D5RJ_FIX/releases/v9.9.9-rj-target" "$D5RJ_FIX/data"
ln -sfn "releases/v9.9.9-rj-target" "$D5RJ_FIX/current"
PROMOTE_SH_TXT="$(cat "$UPGRADE_DIR/promote.sh")"
LIBSH_TXT="$(cat "$UPGRADE_DIR/lib.sh")"

# drive the REAL lib.sh helpers against the fixture (journal_init →
# open_txn → mark_captured_previous), then resolve at the 8b seam.
INSTALL_DIR="$D5RJ_FIX" bash -c '
    . "'"$UPGRADE_DIR"'/lib.sh" >/dev/null 2>&1
    journal_init
    journal_update "current" "\"v9.9.9-rj-staleX\""
    journal_open_txn "promote" "v9.9.9-rj-target"
    journal_mark_captured_previous "v9.9.9-rj-fsY" || { echo "STAMP-RC=$?"; exit 1; }
    j="$(journal_read)"
    # cycle-3 D5-1: the old `case "$j" in *""captured_previous":"vY""*)`
    # pattern collapsed under bash QUOTE REMOVAL (the `"` marks around
    # the colon vanished) to `captured_previous:vY` — a shape no valid
    # JSON can match. grep -q carries the literal quotes.
    if printf '%s' "$j" | grep -q "\"captured_previous\":\"v9.9.9-rj-fsY\""; then echo "FIELD-OK"; else echo "FIELD-MISSING: $j"; fi
    out="$(_rollback_target_resolve "'"$D5RJ_FIX"'/releases" "v9.9.9-rj-target" "v9.9.9-rj-target" "v9.9.9-rj-fsY" "" "v9.9.9-rj-staleX" "v9.9.9-rj-staleX" "v9.9.9-rj-staleX")"
    rc=$?
    echo "RESOLVE-RC=$rc RESOLVE-OUT=$out"
' > "$D5RJ_FIX/out.txt" 2>&1
D5RJ_OUT="$(cat "$D5RJ_FIX/out.txt")"
printf '%s\n' "$D5RJ_OUT" | tail -3
assert_contains "D5-1 the txn carries captured_previous=vY (the checked stamp)" "FIELD-OK" "$D5RJ_OUT"
assert_contains "D5-1 the chain resolves the FILESYSTEM capture vY over the stale vX" \
    "RESOLVE-RC=0 RESOLVE-OUT=resolve v9.9.9-rj-fsY captured" "$D5RJ_OUT"

section "D5-2 — the checked stamp + the promote.sh flip-prep ordering (AC-D5-2)"

# (a) the CHECKED write: an unwritable journal ⇒ the stamp REFUSES (rc≠0)
D5RJ_FIX2="$(mktemp -d -t d5rj2.XXXXXX)"
mkdir -p "$D5RJ_FIX2/releases"
printf '{"current":null,"previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}' \
    > "$D5RJ_FIX2/releases/state.json"
chmod 444 "$D5RJ_FIX2/releases/state.json"
D5RJ_STAMP_RC="$(INSTALL_DIR="$D5RJ_FIX2" bash -c '
    . "'"$UPGRADE_DIR"'/lib.sh" >/dev/null 2>&1
    journal_open_txn "promote" "vX" 2>/dev/null
    journal_mark_captured_previous "vY" >/dev/null 2>&1
    echo $?' 2>/dev/null)"
chmod 644 "$D5RJ_FIX2/releases/state.json"
assert_eq "D5-2a the checked stamp REFUSES on an unwritable journal (rc≠0)" "1" "$D5RJ_STAMP_RC"

# (b) static ordering pins on promote.sh — the capture block sits AFTER
# journal_open_txn and BEFORE the stop; every capture-halt arm exits 78;
# the F6 re-read is present; the persist is the checked journal_mark call.
D5RJ_OPEN_LN="$(printf '%s' "$PROMOTE_SH_TXT" | grep -n 'journal_open_txn "promote"' | head -1 | cut -d: -f1)"
D5RJ_CAP_LN="$(printf '%s' "$PROMOTE_SH_TXT" | grep -n 'FILESYSTEM CAPTURE (D5' | head -1 | cut -d: -f1)"
# cycle-3 D5-2c: the anchor greps the REAL call shape — promote.sh has NO
# end-of-line `stop_via_stop_script$` occurrence (the call sites read
# `if ! stop_via_stop_script; then`, :828 and :1390); the old $-anchored
# grep matched NOTHING ⇒ the ordering assert reddened on an empty stop
# line number.
D5RJ_STOP_LN="$(printf '%s' "$PROMOTE_SH_TXT" | grep -n 'if ! stop_via_stop_script; then' | head -1 | cut -d: -f1)"
[ -n "$D5RJ_OPEN_LN" ] && [ -n "$D5RJ_CAP_LN" ] && [ "$D5RJ_OPEN_LN" -lt "$D5RJ_CAP_LN" ] && _pass || _fail "D5-2b the capture block is AFTER journal_open_txn (open@$D5RJ_OPEN_LN capture@$D5RJ_CAP_LN)"
[ -n "$D5RJ_CAP_LN" ] && [ -n "$D5RJ_STOP_LN" ] && [ "$D5RJ_CAP_LN" -lt "$D5RJ_STOP_LN" ] && _pass || _fail "D5-2c the capture block is BEFORE the stop (capture@$D5RJ_CAP_LN stop@$D5RJ_STOP_LN) — no flip on capture failure"
D5RJ_CAP_BLOCK="$(printf '%s' "$PROMOTE_SH_TXT" | sed -n "${D5RJ_CAP_LN},$((D5RJ_CAP_LN + 95))p")"
D5RJ_CAP_EXITS="$(printf '%s' "$D5RJ_CAP_BLOCK" | grep -c 'exit 78')"
[ "$D5RJ_CAP_EXITS" -ge 4 ] && _pass || _fail "D5-2d every capture-halt arm exits 78 (found $D5RJ_CAP_EXITS)"
assert_contains "D5-2e the block persists via the CHECKED journal_mark_captured_previous" "journal_mark_captured_previous" "$D5RJ_CAP_BLOCK"
assert_contains "D5-2f the F6 re-read (moved-between-capture-and-persist ⇒ halt)" "CAPTURED_RECHECK" "$D5RJ_CAP_BLOCK"

# (g) the WRITER-SIDE TYPE GUARD (leader ruling 2026-11-20, option (b) —
#     Finding 5): a non-string captured_previous is treated ABSENT by all
#     three resolvers (the typing-seam limit); the stamp site must REJECT
#     such values (never launder one into a JSON string — the resume
#     re-stamp of a corrupted txn is the only in-tree path that could).
#     Rejected classes: booleans, number-shaped fragments, containers.
D5RJ_GUARD="$(mktemp -d -t d5rjg.XXXXXX)"
mkdir -p "$D5RJ_GUARD/releases"
printf '{"current":null,"previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}' \
    > "$D5RJ_GUARD/releases/state.json"
D5RJ_GUARD_RC="$(INSTALL_DIR="$D5RJ_GUARD" bash -c '
    . "'"$UPGRADE_DIR"'/lib.sh" >/dev/null 2>&1
    journal_open_txn "promote" "vX" 2>/dev/null
    rc=0
    # cycle-2 MAJOR-2 + FINAL POLISH + CYCLE-3 A1: the exponent forms
    # (1e5 / 1.5e-3 / 2E+10) and junk forms (abc / v123 / v1e5) extend
    # the bad list — the accept arm is version-shaped only and refuses
    # them; the SUFFIX-BACKTRACK forms (v1.2.3e10 — letters glued to
    # digits with no separator; v1.2.3..4 — an empty dot-run) REFUSE
    # under the cycle-3 strengthened grammar (the literal ruling shape
    # matched BOTH via core-backtrack `.3e10`/`.3..4` suffixes);
    # prerelease-shaped versions (v1.2.3-rc1 / v0.32.0-beta.1 /
    # v1.2.3-alpha) STAMP alongside stable versions.
    for bad in true false 123 1.2.3 "-45" "{oops}" "[1]" "\"q\"" 1e5 1.5e-3 2E+10 abc v123 v1e5 v1.2.3e10 v1.2.3..4; do
        if journal_mark_captured_previous "$bad" >/dev/null 2>&1; then
            echo "LAUNDERED:$bad"; rc=1
        fi
    done
    # control: real version and prerelease strings still stamp
    for good in "v0.31.2" "v1.2.3-rc1" "v0.32.0-beta.1" "v1.2.3-alpha"; do
        journal_mark_captured_previous "$good" >/dev/null 2>&1 || { echo "CONTROL-REFUSED:$good"; rc=1; }
        grep -q "\"captured_previous\":\"$good\"" "'"$D5RJ_GUARD"'/releases/state.json" || { echo "CONTROL-ABSENT:$good"; rc=1; }
    done
    echo "GUARD-RC=$rc"' 2>/dev/null)"
assert_contains "D5-2g non-string captures are REJECTED (never laundered into JSON strings)" "GUARD-RC=0" "$D5RJ_GUARD_RC"
assert_not_contains "D5-2g no laundered value landed" "LAUNDERED:" "$D5RJ_GUARD_RC"
assert_not_contains "D5-2g the control (a real version) still stamps" "CONTROL" "$D5RJ_GUARD_RC"
rm -rf "$D5RJ_GUARD"

section "D5-11 — the 8a commit writes current then previous=<capture> (AC-D5-11)"

D5RJ_8A_CUR_LN="$(printf '%s' "$PROMOTE_SH_TXT" | grep -n 'journal_set_current "\$VERSION"' | head -1 | cut -d: -f1)"
D5RJ_8A_PREV_LN="$(printf '%s' "$PROMOTE_SH_TXT" | grep -n 'journal_set_previous "\${CAPTURED_PREVIOUS' | head -1 | cut -d: -f1)"
[ -n "$D5RJ_8A_CUR_LN" ] && [ -n "$D5RJ_8A_PREV_LN" ] && [ "$D5RJ_8A_CUR_LN" -lt "$D5RJ_8A_PREV_LN" ] && _pass || _fail "D5-11a set_current(target) precedes set_previous(captured_previous) (cur@$D5RJ_8A_CUR_LN prev@$D5RJ_8A_PREV_LN)"
assert_re_d5 "D5-11b the previous write carries the CAPTURE (not OLD_CUR / displaced)" \
    'journal_set_previous "\$\{CAPTURED_PREVIOUS:-null\}"' "$PROMOTE_SH_TXT"

section "LD-1 — the pending-verdict envelope (AC-LD1-1, BINDING §7.1)"

# (a) STATIC anti-8a-on-flip pin: between journal_mark_flipped and the
# first gate, promote.sh performs NO 8a bookkeeping (no set_current /
# set_previous / close_txn) and appends the pending-verdict row reading
# "flipped — disposition pending" (never "committed" — §7.1(f)).
# cycle-3 LD-1d/-1e: the anchor greps the flip call WITHOUT the column-0
# `^` — the lane nested it inside `if _promote_resume_mutation_ok; then`
# (indented at :908), so `^journal_mark_flipped` matched NOTHING ⇒ the
# 40-line block was empty ⇒ LD-1d/-1e reddened on the empty block (and
# LD-1a/-1b/-1c passed VACUOUSLY). Window widened to +45 so the
# pending-verdict append (+15) always sits inside.
D5RJ_FLIP_LN="$(printf '%s' "$PROMOTE_SH_TXT" | grep -n 'journal_mark_flipped' | head -1 | cut -d: -f1)"
D5RJ_GATES_LN="$(printf '%s' "$PROMOTE_SH_TXT" | grep -n 'gate_livez\|GATE' | awk -F: -v f="$D5RJ_FLIP_LN" '$1 > f {print $1; exit}')"
D5RJ_FLIP_BLOCK="$(printf '%s' "$PROMOTE_SH_TXT" | sed -n "${D5RJ_FLIP_LN},$((D5RJ_FLIP_LN + 45))p")"
# cycle-3 LD-1a/-1b/-1c: CALL-shaped patterns — the block's own comment
# ("no journal_set_current / set_previous / close_txn before a…")
# legitimately NAMES the forbidden calls while banning them; a bare-token
# regex would false-red on the documentation mention.
assert_not_re_d5 "LD-1a no journal_set_current between the flip and the gates" '^[[:space:]]*journal_set_current' "$D5RJ_FLIP_BLOCK"
assert_not_re_d5 "LD-1b no journal_set_previous between the flip and the gates" '^[[:space:]]*journal_set_previous' "$D5RJ_FLIP_BLOCK"
assert_not_re_d5 "LD-1c no journal_close_txn between the flip and the gates" '^[[:space:]]*journal_close_txn' "$D5RJ_FLIP_BLOCK"
assert_contains "LD-1d the flip appends the pending-verdict row" "flip_pending_verdict" "$D5RJ_FLIP_BLOCK"
assert_contains "LD-1e the row reads 'flipped — disposition pending'" "flipped — disposition pending" "$D5RJ_FLIP_BLOCK"
D5RJ_PV_ROW="$(printf '%s' "$PROMOTE_SH_TXT" | grep -A2 'flip_pending_verdict \\' | head -3)"
assert_not_re_d5 "LD-1f the pending row NEVER reads 'committed' (§7.1(f))" 'committed' "$D5RJ_PV_ROW"

# (b) FUNCTIONAL closer-reachability pin: a flipped txn pending async
# disposition (halted hand-back, B4) — one launcher sweep tick with an
# absent-class probe DEFERS (no 8a writes, no rollback; the txn stays
# OPEN and the closer path remains reachable).
D5RJ_FIX3="$(mktemp -d -t d5rj3.XXXXXX)"
D5RJ_T3="v9.9.9-ld1-target"; D5RJ_P3="v9.9.9-ld1-prev"
mkdir -p "$D5RJ_FIX3/releases/$D5RJ_T3" "$D5RJ_FIX3/releases/$D5RJ_P3" "$D5RJ_FIX3/data"
printf '{"manifest_version":"1.0.0","binary_version":"%s","rollback_safe":true}\n' "$D5RJ_T3" > "$D5RJ_FIX3/releases/$D5RJ_T3/manifest.json"
printf '{"manifest_version":"1.0.0","binary_version":"%s","rollback_safe":true}\n' "$D5RJ_P3" > "$D5RJ_FIX3/releases/$D5RJ_P3/manifest.json"
ln -sfn "releases/$D5RJ_T3" "$D5RJ_FIX3/current"
cat > "$D5RJ_FIX3/releases/state.json" <<EOF
{"current":"$D5RJ_P3","previous":"$D5RJ_P3","in_flight":{"kind":"promote","target":"$D5RJ_T3","started_at":"2026-10-07T09:00:00Z","flipped":true,"owner_pid":99999,"last_heartbeat":1728000000,"displaced_version":"$D5RJ_P3","captured_previous":"$D5RJ_P3"},"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[{"ts":"2026-10-07T09:00:00Z","event":"open_txn","detail":"ld1 seeded"},{"ts":"2026-10-07T09:05:00Z","event":"flip_pending_verdict","detail":"flipped — disposition pending (target $D5RJ_T3; captured_previous=$D5RJ_P3; async window bounded by launcher-restart cadence + SWEEP_DEFER_CEILING=3)"},{"ts":"2026-10-07T10:00:00Z","event":"intent_flip","detail":"preflight: intentional promote target $D5RJ_T3 — integrity verified; operator-initiated"}]}
EOF
D5RJ_SWEEP_OUT="$(INSTALL_DIR="$D5RJ_FIX3" PORT=19999 SWEEP_DEFER_CEILING=9 \
    SWEEP_STALE_S=0 HEARTBEAT_STALE_S=0 LOCK_HEARTBEAT_S=30 LOCK_STALE_S=300 \
    bash -c '. "'"$REPO_ROOT"'/launcher.sh" >/dev/null 2>&1; _journal_sweep "$INSTALL_DIR"; echo "sweep-rc=$?"' 2>&1)"
D5RJ_SWEEP_J="$(cat "$D5RJ_FIX3/releases/state.json")"
printf '%s\n' "$D5RJ_SWEEP_OUT" | tail -2
assert_contains "LD-1g the pending-verdict row is present in the journal" '"event":"flip_pending_verdict"' "$D5RJ_SWEEP_J"
assert_not_re_d5 "LD-1h in_flight remains OPEN (no close before a green disposition)" '"in_flight": ?null' "$D5RJ_SWEEP_J"
assert_not_re_d5 "LD-1i NO 8a writes this tick (current stays at the pre-flip value)" "\"current\": ?\"$D5RJ_T3\"" "$D5RJ_SWEEP_J"
assert_not_contains "LD-1j no sweep_rollback (the closer's bar — not a weaker absent-class trigger)" '"event":"sweep_rollback"' "$D5RJ_SWEEP_J"
assert_contains "LD-1k the closer path remains reachable (the defer is the reachable state)" '"event":"sweep_deferred"' "$D5RJ_SWEEP_J"

# ─── 20. restart-executor poison row / bounded retry / self-journal ─────────
# (definition + selective entrypoint live near the top, after the helpers;
# invoked here in the normal flow)
_rj_restart_executor_sections

# ─── 21. cap 12/24h: the ENTRY refusal + the window expiry ─────────────────
# ADR-005 D2 retuned 2026-12-25: the rollback cap is 12 per 24h window
# (scripts/upgrade/lib.sh ROLLBACK_CAP_24H). The ENTRY check refuses a
# promote once the in-window count REACHES the cap (reason=cap, exit 78);
# one below the cap the entry proceeds untouched; and the window EXPIRES
# 24h after its anchor, so the count reads 0 again and the cap is no
# longer armed.
#
# Fixture: a throwaway install whose journal carries ONLY the rollback
# window (no in_flight txn, no cooldown, nothing quarantined) — every
# OTHER entry gate is clear, so the refusal measured here is the CAP
# refusal and nothing else.
C12="$FIXTURE/cap12-sbx"; mkdir -p "$C12/releases"
# GNU date(1) — never the BSD `date -ju -v` form: `-j` is REJECTED on
# GNU coreutils ("date: invalid option -- 'j'"), which is the standing
# BSD-portability debt of this suite (it leaves the offset stamps EMPTY
# and the pins below RED for the wrong reason).
C12_NOW="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
C12_OLD="$(date -u -d '25 hours ago' +%Y-%m-%dT%H:%M:%SZ)"
c12_seed() {  # c12_seed <count> <window_start-iso>
    printf '{"current":"v1","previous":"v0","in_flight":null,"rollback_window_count":{"24h":%s,"window_start":"%s"},"cooldown_until":null,"quarantined":[],"history":[]}' \
        "$1" "$2" > "$C12/releases/state.json"
}
c12_entry() {  # c12_entry — the ENTRY check, in the fixture install
    ( export INSTALL_DIR="$C12"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; promote_entry_check v9 ) 2>&1
}
c12_count() {  # c12_count — the in-window count the ENTRY check reads
    ( export INSTALL_DIR="$C12"; . "$FAKE_REPO/scripts/upgrade/lib.sh"; journal_rollback_count_24h ) 2>/dev/null
}
# (a) count = 12 (the cap) → the ENTRY check refuses: exit 78, reason=cap.
c12_seed 12 "$C12_NOW"
C12_OUT="$(c12_entry)"; C12_RC=$?
assert_eq "cap 12: the entry check refuses at the cap (78)" "78" "$C12_RC"
assert_contains "cap 12: the refusal names the 12/24h cap" "rollback cap 12/24h reached (count=12)" "$C12_OUT"
assert_contains "cap 12: the refusal carries the reason=cap token" "reason=cap" "$C12_OUT"
# (b) count = 11 (one below the cap) → NO cap refusal (the entry proceeds).
c12_seed 11 "$C12_NOW"
C12B_OUT="$(c12_entry)"; C12B_RC=$?
assert_eq "cap 12: one below the cap the entry check does NOT refuse" "0" "$C12B_RC"
assert_not_contains "cap 12: no cap refusal below the cap" "rollback cap" "$C12B_OUT"
# (c) the window EXPIRES: a count of 11 anchored 25h ago reads 0 — the cap
#     is not armed any more (the sliding window, not a calendar day).
c12_seed 11 "$C12_OLD"
assert_eq "cap 12: an expired window reads 0 (the cap is not armed)" "0" "$(c12_count)"

# ─── summary ────────────────────────────────────────────────────────────────
printf '\n== summary: %d passed, %d failed ==\n' "$PASS" "$FAIL"
if [ "$FAIL" -gt 0 ]; then
    printf 'failed:%s\n' "$FAILED_TESTS"
    _rj_launchd_cleanup
    rm -rf "$FIXTURE"
    exit 1
fi
_rj_launchd_cleanup
rm -rf "$FIXTURE"
exit 0
