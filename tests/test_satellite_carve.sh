#!/bin/bash
# ============================================================================
# tests/test_satellite_carve.sh — commission promote-supervised-satellites
# (2026-12-19; binding redesign: satellites plan C4 "carve-out by cgroup leaf",
# decisions.md:114; plan.md:181 "Single carve point (G)"; NC12; adjudication
# memo §7.3 "no split brain at base" + §6.4 Finding A).
# ============================================================================
# A SUPERVISED SATELLITE (a unit whose cgroup leaf is in the satellite leaf
# set — default only `ensemble-views.service` — and whose BASE unit file
# declares PartOf=<our unit>) is carved OUT of the owned set at BOTH carve
# points, by cgroup leaf, never path-based:
#     (a) the census  — `_supervision_owned_pids` (scripts/upgrade/lib.sh)
#     (b) the stop    — `_classify` (scripts/stop-ensemble.sh)
# Every refusal (no unit file, masked, unreadable, PartOf only in a drop-in,
# a drop-in assigning a relationship key, malformed grammar, wrong target,
# leaf not in the set) simply LEAVES the pid owned ⇒ the existing stray path
# (unchanged token `owned-pids-outside-unit-cgroup` / the pid-scoped stop).
#
#   A  census carve-out — explicit target, AUTO target (core-leaf rule),
#      ENSEMBLE_RESTART_UNIT target.
#   B  refusals stay owned — missing unit, masked, PartOf-in-drop-in,
#      drop-in relationship key, quote/continuation grammar, PartOf to a
#      non-core unit, unknown leaf, user-named leaf under an UNRESOLVED or
#      mismatched self-env (fail closed).
#   C  the one-line leaf-list extension works (`ENSEMBLE_SUPERVISION_SATELLITE_
#      LEAVES`) and still requires PartOf.
#   D  stop-side carve — DRY_RUN: the satellite pid is never "would signal",
#      the main pid is; no-relationship variant stays owned.
#   E  structural pins — two carve points exist, ONE predicate, default leaf
#      set is exactly `ensemble-views.service`, non-Linux reads nothing.
#   G  SHAPE B (extension 2026-12-19; devops 992dc578, build lane c339af7d):
#      the user-bus transient satellite `ensemble-satellite-views@<self-env>
#      .service` (cgroup leaf in
#      user.slice/user-1000.slice/user@1000.service/app.slice/...). Anchored
#      leaf match against the RESOLVED self-env; tier-1b census admission
#      (releases/<ver>/ensemble-prod satellite-exec + cwd=install); census +
#      stop-side carve-out; self-env source ladder (explicit env / .env rung
#      / auto-derive); user manager leaf + portal + prefix/suffix variants
#      never matched; unresolved/opt-out ⇒ stays owned; DUAL_FIGHT preflight
#      `conforming` with a live user-bus satellite and exit 78 when the env
#      is mismatched (stray path unchanged). No `user.slice` rule.
#   H  review punch-list (2026-12-19): W2 — the carve REFUSAL diagnostic is
#      stderr-only, exact shape, once per refused pid, never for ordinary
#      leaves, never on stdout; W3 — the EFFECTIVE drop-in dir set (type-level
#      `service.d`, dash-truncated `ensemble-.service.d`) is parsed under the
#      same strict rule ([Service]-only ⇒ still qualified; PartOf ⇒ refused);
#      hard pins (fault token line, bare exit 78, emitters, Check A untouched);
#      W1 — the proc-root knob reaches ONLY the carve; S7 — the glob-shaped
#      leaf list never pathname-expands.
#   I  third pass (2026-12-19): Obs-1 — an EMPTY `PartOf=` RESET is honoured
#      (set-then-reset ⇒ NOT a satellite ⇒ pid stays owned ⇒ DUAL_FIGHT exit
#      78 with the unchanged token; empty-then-set / set-reset-set re-add ⇒
#      qualified); RECENCY INDEPENDENCE — unit/drop-in mtime 2019 and 2031 ×
#      a fake "last promote" journal mark newer AND older ⇒ still qualified
#      and preflight conforming, plus the ABSENCE assertion (zero code-line
#      recency comparisons across the carve family) with a planted-mutation
#      leg; shape-A preflight e2e (rc 0 + conforming); auto-derive → census
#      (sandbox / dev; complement leaf stays owned); plain-stray DUAL_FIGHT
#      e2e (exit 78 + token, 3 emitters).
#
# FENCES (all load-bearing):
#   * FAKE_HOME under /tmp + POSTGRES_* scrubbed per-variable (never the
#     silent `env -u POSTGRES_*` no-op); ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
#     and ENSEMBLE_RAM_GUARD=0;
#   * every path is a mktemp fixture under /tmp (never a live-shaped path):
#     INSTALL_DIR fixture, unit dir via ENSEMBLE_SUPERVISION_UNIT_DIRS /
#     SUPERVISION_UNIT_DIR (Q1 ruling), synthetic /proc via the deliberate
#     ENSEMBLE_SUPERVISION_PROC_ROOT seam (lib.sh `_supervision_pid_cgroup_path`);
#   * candidates are REAL fixture processes (`exec -a` argv under the fixture
#     install dir) so pgrep/ps/awk resolve them exactly as in production; the
#     cgroup row comes from the injected proc root, never the live cgroup;
#   * cleanup: only fixtures under /tmp (escape guard), decoys killed -9.
#
# Run:
#   bash tests/test_satellite_carve.sh
# ============================================================================

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LIB="$REPO_ROOT/scripts/upgrade/lib.sh"
STOP="$REPO_ROOT/scripts/stop-ensemble.sh"

PASS=0
FAIL=0
FAILED_TESTS=""
_p() { PASS=$((PASS + 1)); }
_f() {
    FAIL=$((FAIL + 1))
    FAILED_TESTS="$FAILED_TESTS
  ✗ $1"
    printf 'FAIL: %s\n' "$1" >&2
}

TMP="$(mktemp -d /tmp/ae-satcarve.XXXXXX)" || { echo "mktemp failed" >&2; exit 2; }
case "$TMP" in
    /tmp/ae-satcarve.*) ;;
    *) echo "REFUSING: fixture dir $TMP is not under /tmp" >&2; exit 2 ;;
esac
DECOYS=""
cleanup() {
    local p
    for p in $DECOYS; do kill -9 "$p" 2>/dev/null || true; done
    case "$TMP" in
        /tmp/ae-satcarve.*) rm -rf "$TMP" 2>/dev/null || true ;;
    esac
}
trap cleanup EXIT

# ── env fence ───────────────────────────────────────────────────────────────
mkdir -p "$TMP/home"
export HOME="$TMP/home"
unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT POSTGRES_URL DATABASE_URL
unset SUPERVISION_UNIT ENSEMBLE_RESTART_UNIT ENSEMBLE_SUPERVISION_SATELLITE_LEAVES 2>/dev/null || true
unset ENSEMBLE_SELF_ENV 2>/dev/null || true
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export ENSEMBLE_RAM_GUARD=0

INSTALL="$TMP/install"
UNITS="$TMP/units"
PROC="$TMP/proc"
mkdir -p "$INSTALL/current" "$UNITS" "$PROC"
PORT=19987

export ENSEMBLE_SUPERVISION_PROC_ROOT="$PROC"
export ENSEMBLE_SUPERVISION_UNIT_DIRS="$UNITS"
export SUPERVISION_UNIT_DIR="$UNITS"

# ── fixture helpers ─────────────────────────────────────────────────────────
# mkunit <name> <partof-tokens or ''> — base unit file with a clean shape.
mkunit() {
    local name="$1" partof="${2:-}"
    {
        printf '[Unit]\n'
        printf 'Description=fixture %s\n' "$name"
        [ -n "$partof" ] && printf 'PartOf=%s\n' "$partof"
        printf '[Service]\n'
        printf 'Type=simple\n'
        printf 'ExecStart=/bin/true\n'
        printf '[Install]\n'
        printf 'WantedBy=multi-user.target\n'
    } > "$UNITS/$name"
}

# spawn_decoy <leaf> [write-cgroup 1|0] — a real process whose argv is the
# anchored tier-1a shape under the FIXTURE install dir; cgroup row synthetic.
spawn_decoy() {
    local leaf="$1" write="${2:-1}" p
    bash -c 'exec -a "$1" sleep 900' _ "$INSTALL/current/ensemble-prod" >/dev/null 2>&1 &
    p=$!
    DECOYS="$DECOYS $p"
    if [ "$write" = "1" ]; then
        mkdir -p "$PROC/$p"
        printf '0::/system.slice/%s\n' "$leaf" > "$PROC/$p/cgroup"
    fi
    sleep 0.2
    printf '%s\n' "$p"
}

# set_leaf <pid> <leaf> — rewrite the synthetic cgroup row of a decoy.
set_leaf() {
    mkdir -p "$PROC/$1"
    printf '0::/system.slice/%s\n' "$2" > "$PROC/$1/cgroup"
}

# census — runs the REAL `_supervision_owned_pids` with the fixture env.
census() {
    bash -c 'export INSTALL_DIR="$1"; . "$2" >/dev/null 2>&1; _supervision_owned_pids' _ "$INSTALL" "$LIB" 2>/dev/null
}

# stop_dry — runs the REAL stop-ensemble.sh in DRY_RUN against the fixture.
stop_dry() {
    DRY_RUN=1 WAIT_S=3 bash "$STOP" "$INSTALL" "$PORT" 2>&1
}

# census_err <errfile> — the census with stdout as the pid list and stderr
# captured to <errfile> (the W2 diagnostic is stderr-only).
census_err() {
    bash -c 'export INSTALL_DIR="$1"; . "$2" >/dev/null 2>&1; _supervision_owned_pids' _ "$INSTALL" "$LIB" 2>"$1"
}

# carve_verdict <pid> <core> — the carve predicate directly → "rc|reason".
carve_verdict() {
    bash -c '. "$1" >/dev/null 2>&1; export INSTALL_DIR="$4"; _SAT_CACHE=""; _supervision_satellite_carve "$2" "$3" >/dev/null 2>/dev/null; rc=$?; printf "%s|%s\n" "$rc" "${_SAT_REASON:-}"' _ "$LIB" "$1" "${2:-}" "$INSTALL"
}

# census_in <install_dir> — the census anchored at another fixture install
# (env prefix assignments reach the child: POSTGRES_DB etc.).
census_in() {
    bash -c 'export INSTALL_DIR="$1"; . "$2" >/dev/null 2>&1; _supervision_owned_pids' _ "$1" "$LIB" 2>/dev/null
}

# spawn_sat_a <install_dir> <proc_root> <leaf> — a SHAPE-A satellite decoy:
# tier-1a argv <install>/current/ensemble-prod, cwd = <install>, synthetic
# leaf in <proc_root>.
spawn_sat_a() {
    local inst="$1" pdir="$2" leaf="$3" p
    mkdir -p "$inst/current"
    ( cd "$inst" && exec -a "$inst/current/ensemble-prod" sleep 900 ) >/dev/null 2>&1 &
    p=$!
    DECOYS="$DECOYS $p"
    mkdir -p "$pdir/$p"
    printf '0::/system.slice/%s\n' "$leaf" > "$pdir/$p/cgroup"
    sleep 0.3
    printf '%s\n' "$p"
}

# preflight_in <install_dir> <proc_root> <unit_dirs|-> <selfenv|-> — the REAL
# supervision_preflight (systemctl stub from §G5 on PATH; fresh journal row
# lands in <install_dir>/releases/state.json).
preflight_in() {
    ENSEMBLE_SUPERVISION=unit ENSEMBLE_RESTART_UNIT=ensemble-main.service ENSEMBLE_SUPERVISION_PROC_ROOT="$2" PATH="$TMP/bin:$PATH" bash -c '
        export INSTALL_DIR="$1" ENSEMBLE_SUPERVISION_PROC_ROOT="$2" PORT="$3"
        if [ "$4" != "-" ]; then export ENSEMBLE_SUPERVISION_UNIT_DIRS="$4"; else unset ENSEMBLE_SUPERVISION_UNIT_DIRS; fi
        unset SUPERVISION_UNIT_DIR
        if [ "$5" != "-" ]; then export ENSEMBLE_SELF_ENV="$5"; else unset ENSEMBLE_SELF_ENV; fi
        . "$6" >/dev/null 2>&1
        supervision_preflight
    ' _ "$1" "$2" "$PORT" "$3" "$4" "$LIB" 2>&1
}

fresh_journal() { printf '{"current":"v0.99.0","previous":null,"in_flight":null,"history":[]}\n' > "$1/releases/state.json"; }

in_list() { # in_list <needle> <newline-list>
    printf '%s\n' "$2" | grep -qx "$1"
}

# ── A. census carve-out ─────────────────────────────────────────────────────
mkunit ensemble-main.service ""
mkunit ensemble-views.service "ensemble-main.service"
MAIN="$(spawn_decoy ensemble-main.service)"
VIEWS="$(spawn_decoy ensemble-views.service)"
STRAY="$(spawn_decoy unrelated.service)"

echo "== A: census carve-out (main=$MAIN views=$VIEWS stray=$STRAY) =="

# A1 — explicit target
OUT="$(SUPERVISION_UNIT=ensemble-main.service census)"
in_list "$MAIN" "$OUT" && _p || _f "A1 explicit: main pid missing from owned set"
in_list "$STRAY" "$OUT" && _p || _f "A1 explicit: stray pid missing from owned set"
in_list "$VIEWS" "$OUT" && _f "A1 explicit: satellite pid NOT carved out" || _p

# A2 — AUTO (the live condition): PartOf target = cgroup leaf of an OTHER
# owned candidate (ensemble-main.service)
OUT="$(census)"
in_list "$MAIN" "$OUT" && _p || _f "A2 AUTO: main pid missing"
in_list "$VIEWS" "$OUT" && _f "A2 AUTO: satellite pid NOT carved out" || _p
in_list "$STRAY" "$OUT" && _p || _f "A2 AUTO: stray pid missing"

# A3 — ENSEMBLE_RESTART_UNIT is the explicit target when SUPERVISION_UNIT unset
OUT="$(ENSEMBLE_RESTART_UNIT=ensemble-main.service census)"
in_list "$VIEWS" "$OUT" && _f "A3 restart-unit target: satellite pid NOT carved" || _p

# A4 — output stays numerically sorted (the two-pass collect preserves order)
OUT="$(census)"
SORTED="$(printf '%s\n' "$OUT" | sort -n)"
[ "$OUT" = "$SORTED" ] && _p || _f "A4 census output not numerically sorted"

# ── B. refusals stay owned ──────────────────────────────────────────────────
echo "== B: refusals stay owned =="

# B1 — no PartOf= at all
mkunit ensemble-views.service ""
OUT="$(census)"
in_list "$VIEWS" "$OUT" && _p || _f "B1 no-PartOf: satellite pid carved without PartOf (must stay owned)"

# B2 — PartOf only in a drop-in (base file has none) ⇒ refused
mkunit ensemble-views.service ""
mkdir -p "$UNITS/ensemble-views.service.d"
printf '[Unit]\nPartOf=ensemble-main.service\n' > "$UNITS/ensemble-views.service.d/10-partof.conf"
OUT="$(census)"
in_list "$VIEWS" "$OUT" && _p || _f "B2 PartOf-in-drop-in: pid carved (must refuse, stays owned)"
rm -rf "$UNITS/ensemble-views.service.d"

# B3 — a drop-in assigning a relationship key on an otherwise-good unit ⇒ refused
mkunit ensemble-views.service "ensemble-main.service"
mkdir -p "$UNITS/ensemble-views.service.d"
printf '[Unit]\nAfter=other.service\n' > "$UNITS/ensemble-views.service.d/10-after.conf"
OUT="$(census)"
in_list "$VIEWS" "$OUT" && _p || _f "B3 drop-in After: pid carved (must refuse, stays owned)"
printf '[Service]\nExecStart=/bin/false\n' > "$UNITS/ensemble-views.service.d/10-after.conf"
OUT="$(census)"
in_list "$VIEWS" "$OUT" && _p || _f "B3 drop-in ExecStart: pid carved (must refuse, stays owned)"
# a BENIGN drop-in does not disqualify
printf '[Service]\nEnvironment=X=1\n' > "$UNITS/ensemble-views.service.d/10-after.conf"
OUT="$(census)"
in_list "$VIEWS" "$OUT" && _f "B3 benign drop-in: satellite pid NOT carved" || _p
rm -rf "$UNITS/ensemble-views.service.d"

# B4 — grammar: quoted value / trailing continuation ⇒ unit-unparsable ⇒ owned
mkunit ensemble-views.service '"ensemble-main.service"'
OUT="$(census)"
in_list "$VIEWS" "$OUT" && _p || _f "B4 quoted PartOf: pid carved (must stay owned)"
{
    printf '[Unit]\n'
    printf 'Description=bad continuation\n'
    printf 'PartOf=ensemble-main.service \\\n'
    printf 'Wants=x.service\n'
    printf '[Service]\nType=simple\nExecStart=/bin/true\n'
} > "$UNITS/ensemble-views.service"
OUT="$(census)"
in_list "$VIEWS" "$OUT" && _p || _f "B4 continuation line: pid carved (must stay owned)"

# B5 — PartOf a unit that is NOT a core leaf (AUTO) and not the explicit target
mkunit ensemble-views.service "ensemble-other.service"
OUT="$(census)"
in_list "$VIEWS" "$OUT" && _p || _f "B5 non-core PartOf (AUTO): pid carved (must stay owned)"
OUT="$(SUPERVISION_UNIT=ensemble-main.service census)"
in_list "$VIEWS" "$OUT" && _p || _f "B5 wrong target (explicit main): pid carved (must stay owned)"
OUT="$(SUPERVISION_UNIT=ensemble-other.service census)"
in_list "$VIEWS" "$OUT" && _f "B5 explicit other target: satellite pid NOT carved" || _p

# B6 — masked (symlink to /dev/null)
mkunit ensemble-views.service "ensemble-main.service"
rm -f "$UNITS/ensemble-views.service"
ln -s /dev/null "$UNITS/ensemble-views.service"
OUT="$(census)"
in_list "$VIEWS" "$OUT" && _p || _f "B6 masked unit: pid carved (must stay owned)"
rm -f "$UNITS/ensemble-views.service"

# B7 — unit missing entirely
OUT="$(census)"
in_list "$VIEWS" "$OUT" && _p || _f "B7 unit missing: pid carved (must stay owned)"

# B8 — unreadable unit file (skipped for root: root reads 000)
if [ "$(id -u)" != "0" ]; then
    mkunit ensemble-views.service "ensemble-main.service"
    chmod 000 "$UNITS/ensemble-views.service"
    OUT="$(census)"
    in_list "$VIEWS" "$OUT" && _p || _f "B8 unreadable unit: pid carved (must stay owned)"
    chmod 644 "$UNITS/ensemble-views.service"
fi

# B9 — unknown cgroup leaf is never carved
mkunit ensemble-views.service "ensemble-main.service"
set_leaf "$VIEWS" unrelated.service
OUT="$(census)"
in_list "$VIEWS" "$OUT" && _p || _f "B9 unknown leaf: pid carved (must stay owned)"
set_leaf "$VIEWS" ensemble-views.service

# B10 — post-cutover leaf is NOT in the default set (R6: cannot land before
# the Phase-1 --unit= guard; the leaf-name pattern is a self-grantable
# whitelist until then)
SAT="$(spawn_decoy 'ensemble-satellite-views@live.service')"
mkunit 'ensemble-satellite-views@live.service' "ensemble-main.service"
OUT="$(census)"
in_list "$SAT" "$OUT" && _p || _f "B10 post-cutover leaf: pid carved by DEFAULT (must be out of scope, R6)"

# B11 — no cgroup row for the pid (unreadable) ⇒ owned
NOPROC="$(spawn_decoy unrelated.service 0)"
OUT="$(census)"
in_list "$NOPROC" "$OUT" && _p || _f "B11 no proc row: pid missing from owned set (must stay owned)"

# ── C. one-line leaf-list extension still requires PartOf ───────────────────
echo "== C: leaf-list extension =="
OUT="$(ENSEMBLE_SUPERVISION_SATELLITE_LEAVES='ensemble-views.service ensemble-satellite-*@*.service' census)"
in_list "$SAT" "$OUT" && _f "C1 overridden leaf list: satellite-leaf pid NOT carved" || _p
mkunit 'ensemble-satellite-views@live.service' ""
OUT="$(ENSEMBLE_SUPERVISION_SATELLITE_LEAVES='ensemble-views.service ensemble-satellite-*@*.service' census)"
in_list "$SAT" "$OUT" && _p || _f "C2 overridden leaf list without PartOf: pid carved (must require PartOf)"

# restore the default fixture shape
mkunit ensemble-views.service "ensemble-main.service"
set_leaf "$VIEWS" ensemble-views.service

# ── D. stop-side carve (the SECOND carve point, DRY_RUN) ────────────────────
echo "== D: stop-side carve =="
OUT="$(stop_dry)"
printf '%s\n' "$OUT" | grep -q "satellite carve-out (C4)" && _p || _f "D1 stop: carve log line missing"
printf '%s\n' "$OUT" | grep -q "would signal $VIEWS" && _f "D1 stop: satellite pid would be signalled (NC12 violated)" || _p
printf '%s\n' "$OUT" | grep -q "would signal $MAIN" && _p || _f "D1 stop: main pid NOT selected (owned main must be signalled)"
printf '%s\n' "$OUT" | grep -q "pid $VIEWS sits in satellite cgroup leaf ensemble-views.service" && _p || _f "D1 stop: carve-out note missing the leaf"

# D2 — satellite unit without PartOf ⇒ still owned (stray is still signalled)
mkunit ensemble-views.service ""
OUT="$(stop_dry)"
printf '%s\n' "$OUT" | grep -q "would signal $VIEWS" && _p || _f "D2 stop no-PartOf: satellite pid NOT selected (must stay owned)"

# D3 — explicit ENSEMBLE_RESTART_UNIT target carves the same
mkunit ensemble-views.service "ensemble-main.service"
OUT="$(ENSEMBLE_RESTART_UNIT=ensemble-main.service stop_dry)"
printf '%s\n' "$OUT" | grep -q "would signal $VIEWS" && _f "D3 stop explicit target: satellite pid would be signalled" || _p

# D4 — no candidate in a satellite leaf ⇒ no carve note (pass not taken)
OUT="$(ENSEMBLE_SUPERVISION_SATELLITE_LEAVES='no-such-leaf.service' stop_dry)"
printf '%s\n' "$OUT" | grep -q "satellite carve-out (C4)" && _f "D4 stop: carve note emitted without any satellite-leaf candidate" || _p
printf '%s\n' "$OUT" | grep -q "would signal $VIEWS" && _p || _f "D4 stop: candidate in non-satellite leaf not selected"

# D5 — nothing was signalled under DRY_RUN (the decoys are still alive)
if kill -0 "$VIEWS" 2>/dev/null && kill -0 "$MAIN" 2>/dev/null; then _p; else _f "D5 decoy died under DRY_RUN"; fi

# ── F. per-process verdict cache + explicit-target short-circuit ────────────
echo "== F: cache + short circuit =="
F_OUT="$(SUPERVISION_UNIT=ensemble-main.service bash -c '
  export INSTALL_DIR="$1"; . "$2" >/dev/null 2>&1
  _SAT_CACHE=""
  _supervision_satellite_carve "$3" ""; r1=$?
  ENSEMBLE_SUPERVISION_UNIT_DIRS="/nonexistent-dir-xyz"; export ENSEMBLE_SUPERVISION_UNIT_DIRS
  _supervision_satellite_carve "$3" ""; r2=$?; reason2="$_SAT_REASON"
  echo "r1=$r1 r2=$r2 reason2=$reason2 lines=$(printf "%s\n" "$_SAT_CACHE" | grep -c "^[01]|")"
' _ "$INSTALL" "$LIB" "$VIEWS" 2>&1)"
printf '%s\n' "$F_OUT" | grep -q 'r1=0 r2=0 reason2=qualified lines=1' \
    && _p || _f "F1 cache: second carve did not answer from _SAT_CACHE ($F_OUT)"
# AUTO with an empty core set short-circuits (no core candidate ⇒ nothing carved)
G_OUT="$(bash -c '
  export INSTALL_DIR="$1"; . "$2" >/dev/null 2>&1
  _SAT_CACHE=""
  _supervision_satellite_carve "$3" ""; r=$?; echo "r=$r reason=$_SAT_REASON lines=$(printf "%s\n" "$_SAT_CACHE" | grep -c "^[01]|")"
' _ "$INSTALL" "$LIB" "$VIEWS" 2>&1)"
printf '%s\n' "$G_OUT" | grep -q 'r=1 reason=no-core-leaves lines=0' \
    && _p || _f "F2 short-circuit: AUTO with empty core did not refuse before cache/reads ($G_OUT)"

# Q1 — an explicitly set SUPERVISION_UNIT_DIR is the whole unit-dir list
# (the fixture dir), with ENSEMBLE_SUPERVISION_UNIT_DIRS unset: the carve
# still resolves the fixture unit and never reads a live-shaped default.
Q1_OUT="$( ( unset ENSEMBLE_SUPERVISION_UNIT_DIRS; census ) )"
in_list "$MAIN" "$Q1_OUT" && _p || _f "Q1 override: main missing when only SUPERVISION_UNIT_DIR is set"
in_list "$VIEWS" "$Q1_OUT" && _f "Q1 override: satellite NOT carved when only SUPERVISION_UNIT_DIR is set" || _p

# ── E. structural pins ──────────────────────────────────────────────────────
echo "== E: structural pins =="
DEF_LINE="$(grep -n 'ENSEMBLE_SUPERVISION_SATELLITE_LEAVES:-' "$LIB" | head -1)"
printf '%s\n' "$DEF_LINE" | grep -q 'ENSEMBLE_SUPERVISION_SATELLITE_LEAVES:-ensemble-views.service}' \
    && _p || _f "E1 default satellite leaf set is not exactly ensemble-views.service: $DEF_LINE"
printf '%s\n' "$DEF_LINE" | grep -q 'ensemble-satellite' \
    && _f "E1 default leaf set names a post-cutover leaf (R6: out of scope)" || _p

grep -q '^_supervision_satellite_carve() {' "$LIB" && _p || _f "E2 lib.sh carve predicate missing"
CNT="$(grep -c '_supervision_satellite_carve "' "$STOP")"
[ "$CNT" = "1" ] && _p || _f "E2 stop-ensemble.sh carve call count=$CNT (want exactly 1 in _classify)"
grep -q '_supervision_satellite_carve "\$cpid" "\$core_leaves"' "$LIB" && _p || _f "E2 census carve call missing in _supervision_owned_pids"
# the census tier rules stay byte-identical (base 1ffdb75c2) — the carve is a
# post-filter step, never a tier edit
BASE_TIER="$(git -C "$REPO_ROOT" show 1ffdb75c2:scripts/upgrade/lib.sh 2>/dev/null \
    | sed -n '/pgrep -f "${esc}\/launcher\\.sh( |\$)" 2>\/dev\/null$/,/awk .!seen\[\$0\]++./p' | sed 's/ \\$//')"
CUR_TIER="$(sed -n '/pgrep -f "${esc}\/launcher\\.sh( |\$)" 2>\/dev\/null$/,/awk .!seen\[\$0\]++./p' "$LIB" | sed 's/ \\$//')"
if [ -n "$BASE_TIER" ]; then
    [ "$BASE_TIER" = "$CUR_TIER" ] && _p || _f "E3 census tier block drifted from base 1ffdb75c2"
else
    _f "E3 base extraction failed (1ffdb75c2 not in the repo object store)"
fi

# ── G. shape B: user-bus transient satellite (extension 2026-12-19) ────────
echo "== G: user-bus transient satellite shape (shape B) =="

# spawn_userbus <leaf> [install_dir] [proc_dir] — a REAL fixture process in
# the user-bus satellite's argv shape: argv0 <install>/releases/v0.99.0/
# ensemble-prod + `satellite-exec`, cwd = <install> (so the census admits it
# via TIER 1b — the token + cwd gate — never tier 1a's current/ensemble-prod).
mkdir -p "$INSTALL/releases/v0.99.0"
spawn_userbus() {
    local leaf="$1" inst="${2:-$INSTALL}" pdir="${3:-$PROC}" p
    ( cd "$inst" && exec -a "$inst/releases/v0.99.0/ensemble-prod" \
        python3 -c 'import time; time.sleep(900)' satellite-exec ) >/dev/null 2>&1 &
    p=$!
    DECOYS="$DECOYS $p"
    mkdir -p "$pdir/$p"
    printf '0::/user.slice/user-1000.slice/user@1000.service/app.slice/%s\n' "$leaf" > "$pdir/$p/cgroup"
    sleep 0.4
    printf '%s\n' "$p"
}

UBD="$(spawn_userbus 'ensemble-satellite-views@dev.service')"
UBL="$(spawn_userbus 'ensemble-satellite-views@live.service')"

# G0 — tier-1b census admission (not tier 1a): argv token + cwd = INSTALL
pgrep -f "${INSTALL}/current/ensemble-prod( |$)" 2>/dev/null | grep -qx "$UBD" \
    && _f "G0 user-bus decoy matched TIER 1A (unexpected argv shape)" || _p
ps -o args= -p "$UBD" 2>/dev/null | grep -Eq '(ensemble-prod)( |$)' && _p || _f "G0 user-bus argv lacks the ensemble-prod token"
lsof -a -p "$UBD" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | grep -qx "$(cd -P "$INSTALL" && pwd)" && _p || _f "G0 user-bus cwd is not the install dir"

# G1 — census carve-out: resolved self-env = dev, leaf @dev ⇒ carved;
# under self-env = live the @dev leaf is NOT matched (stays owned — and the
# @live leaf IS the one matched)
OUT="$(ENSEMBLE_SELF_ENV=dev census)"
in_list "$UBD" "$OUT" && _f "G1 census: user-bus @dev NOT carved (self-env=dev)" || _p
in_list "$MAIN" "$OUT" && _p || _f "G1 census: main pid lost"
OUT="$(ENSEMBLE_SELF_ENV=live census)"
in_list "$UBD" "$OUT" && _p || _f "G1 census: @dev pid NOT owned under self-env=live (fail closed ⇒ stays owned)"
in_list "$UBL" "$OUT" && _f "G1 census: @live pid NOT carved under self-env=live" || _p
OUT="$(ENSEMBLE_SELF_ENV=dev census)"
in_list "$UBL" "$OUT" && _p || _f "G1 census: @live pid not owned under self-env=dev"

# G2 — self-env source ladder: explicit env / .env rung / auto-derive
RES() { env -u ENSEMBLE_SELF_ENV -u POSTGRES_DB "$@" bash -c '. "$1" >/dev/null 2>&1; _supervision_self_env 2>/dev/null || echo "<none>"' _ "$LIB"; }
[ "$(RES ENSEMBLE_SELF_ENV=dev)" = "dev" ] && _p || _f "G2 explicit env dev"
[ "$(RES ENSEMBLE_SELF_ENV=off)" = "<none>" ] && _p || _f "G2 opt-out off ⇒ unresolved"
[ "$(RES ENSEMBLE_SELF_ENV=bogus)" = "<none>" ] && _p || _f "G2 garbage + no signal ⇒ unresolved"
mkdir -p "$TMP/inst_dotenv"
printf 'ENSEMBLE_SELF_ENV=live\n' > "$TMP/inst_dotenv/.env"
[ "$(RES INSTALL_DIR="$TMP/inst_dotenv")" = "live" ] && _p || _f "G2 .env rung (INSTALL_DIR/.env) ⇒ live"
[ "$(RES ENSEMBLE_SELF_ENV=demo INSTALL_DIR="$TMP/inst_dotenv")" = "demo" ] && _p || _f "G2 env var wins over .env"
mkdir -p "$TMP/sbx/releases"
[ "$(RES INSTALL_DIR="$TMP/sbx")" = "sandbox" ] && _p || _f "G2 auto-derive sandbox (releases/, non-canonical basename)"
[ "$(RES INSTALL_DIR="$TMP/devwork" POSTGRES_DB=ensemble_dev)" = "dev" ] && _p || _f "G2 auto-derive dev (POSTGRES_DB=ensemble_dev)"
mkdir -p "$TMP/devwork" "$TMP/agents-ensemble" "$TMP/agents-ensemble-demo"
printf 'POSTGRES_DB=ensemble_prod\n' > "$TMP/agents-ensemble/.env"
[ "$(RES INSTALL_DIR="$TMP/agents-ensemble")" = "live" ] && _p || _f "G2 auto-derive live (canonical dir + .env ensemble_prod)"
printf 'POSTGRES_DB=ensemble_demo\n' > "$TMP/agents-ensemble-demo/.env"
[ "$(RES INSTALL_DIR="$TMP/agents-ensemble-demo")" = "demo" ] && _p || _f "G2 auto-derive demo (canonical dir + .env ensemble_demo)"
[ "$(RES ENSEMBLE_SELF_ENV=oops INSTALL_DIR="$TMP/devwork" POSTGRES_DB=ensemble_dev)" = "dev" ] && _p || _f "G2 garbage marker falls through to auto-derive (dev)"

# G3 — .env rung end-to-end through the census: self-env=live staged in
# $INSTALL/.env (no env var) ⇒ the @live user-bus leaf is carved
printf 'ENSEMBLE_SELF_ENV=live\n' > "$INSTALL/.env"
OUT="$(census)"
in_list "$UBL" "$OUT" && _f "G3 census: .env-rung self-env=live did NOT carve user-bus @live" || _p
in_list "$UBD" "$OUT" && _p || _f "G3 census: @dev pid not owned under .env self-env=live"
rm -f "$INSTALL/.env"

# G4 — stop-side carve-out (DRY_RUN): the user-bus @dev satellite is never
# "would signal"; under self-env=live it stays owned and IS selected
OUT="$(ENSEMBLE_SELF_ENV=dev stop_dry)"
printf '%s\n' "$OUT" | grep -q "would signal $UBD" && _f "G4 stop: user-bus @dev pid would be signalled (must be carved; NC12)" || _p
printf '%s\n' "$OUT" | grep -q "satellite carve-out (C4): pid $UBD sits in satellite cgroup leaf ensemble-satellite-views@dev.service" && _p || _f "G4 stop: carve-out note missing for the user-bus leaf"
printf '%s\n' "$OUT" | grep -q "would signal $MAIN" && _p || _f "G4 stop: main pid not selected"
OUT="$(ENSEMBLE_SELF_ENV=live stop_dry)"
printf '%s\n' "$OUT" | grep -q "would signal $UBD" && _p || _f "G4 stop: user-bus @dev pid NOT selected under self-env=live (fail closed ⇒ stays owned)"

# G5 — DUAL_FIGHT + supervision_preflight with a live user-bus satellite.
# A second install fixture (INSTALL2) + private proc root keep the census
# scoped to ONE user-bus decoy (the earlier decoys sit under $INSTALL, so
# the INSTALL2-anchored census tiers + cwd gate exclude them).
mkdir -p "$TMP/install2/current" "$TMP/install2/releases/v0.99.0" "$TMP/proc2" "$TMP/bin"
printf '{"current":"v0.99.0","previous":null,"in_flight":null,"history":[]}\n' > "$TMP/install2/releases/state.json"
cat > "$TMP/bin/systemctl" <<'STUB'
#!/bin/bash
case "$1" in
    is-active) echo active ;;
    show)
        case "$*" in
            *Restart*) echo no ;;
            *MainPID*) echo 1 ;;
            *ControlGroup*) echo "${STUB_CG:-/system.slice/ensemble-main.service}" ;;
        esac ;;
esac
exit 0
STUB
chmod +x "$TMP/bin/systemctl"
UB2="$(spawn_userbus 'ensemble-satellite-views@dev.service' "$TMP/install2" "$TMP/proc2")"
preflight() { # <selfenv>
    ENSEMBLE_SUPERVISION=unit ENSEMBLE_RESTART_UNIT=ensemble-main.service \
    ENSEMBLE_SELF_ENV="$1" PATH="$TMP/bin:$PATH" \
    bash -c '
        export INSTALL_DIR="$1" ENSEMBLE_SUPERVISION_PROC_ROOT="$2" PORT="$3"
        unset ENSEMBLE_SUPERVISION_UNIT_DIRS SUPERVISION_UNIT_DIR
        . "$4" >/dev/null 2>&1
        supervision_preflight
    ' _ "$TMP/install2" "$TMP/proc2" "$PORT" "$LIB" 2>&1
}
OUT="$(preflight dev)"; PRC=$?
[ "$PRC" = "0" ] && _p || _f "G5 preflight with user-bus satellite (self-env=dev) rc=$PRC (want 0)"
printf '%s\n' "$OUT" | grep -q 'ENSEMBLE_SUPERVISION_OUTCOME=conforming' && _p || _f "G5 preflight outcome not conforming with a live user-bus satellite: $(printf '%s' "$OUT" | tail -3 | tr '\n' ' ')"
OUT="$(preflight live)"; PRC=$?
[ "$PRC" = "78" ] && _p || _f "G5 preflight mismatch (self-env=live vs @dev leaf) rc=$PRC (want 78 — stray stays a halt)"
grep -q 'supervision DUAL_FIGHT (owned-pids-outside-unit-cgroup)' "$TMP/install2/releases/state.json" && _p || _f "G5 preflight mismatch: halt row with the unchanged Check-A fault token not journaled"
grep -q '"event":"halt"' "$TMP/install2/releases/state.json" && _p || _f "G5 preflight mismatch: no halt row in the journal"
grep -q 'owned-pids-outside-unit-cgroup' "$LIB" && _p || _f "G5 token missing"

# G6 — structural pins for shape B
[ "$(grep -c 'journal_history_append halt "supervision DUAL_FIGHT (' "$LIB")" = "3" ] && _p || _f "G6 DUAL_FIGHT emitter count != 3"
grep -q '^_supervision_satellite_userbus_leaf() {' "$LIB" && _p || _f "G6 userbus leaf predicate missing"
grep -q 'qualified-user-bus' "$LIB" && _p || _f "G6 qualified-user-bus reason missing"
grep -q 'ensemble-satellite-views@\${senv}.service' "$LIB" && _p || _f "G6 anchored assignment form missing"
# NO broad user.slice rule in the shape-B predicate: the function body must
# not test the path / `user.slice` at all (leaf-segment equality only)
UB_BODY="$(sed -n '/^_supervision_satellite_userbus_leaf() {/,/^}/p' "$LIB")"
printf '%s\n' "$UB_BODY" | grep -q 'user\.slice' \
    && _f "G6 a user.slice test appears in _supervision_satellite_userbus_leaf (forbidden — leaf-only match)" || _p
printf '%s\n' "$UB_BODY" | grep -qF 'ensemble-satellite-views@' && _p || _f "G6 anchored full-leaf equality missing (unit-name prefix)"
printf '%s\n' "$UB_BODY" | grep -qF '{senv}.service" ]' && _p || _f "G6 anchored full-leaf equality missing (resolved-env suffix)"

# ── H. review punch-list (2026-12-19) ───────────────────────────────────────
echo "== H: refusal diagnostic (W2) + effective drop-in dirs (W3) + hard pins =="

# W3 — the EFFECTIVE drop-in dir set: type-level `service.d` and the
# dash-truncated `ensemble-.service.d` are parsed under the SAME strict rule
mkunit ensemble-views.service "ensemble-main.service"
mkdir -p "$UNITS/service.d"
printf '[Service]\nEnvironment=X=1\n' > "$UNITS/service.d/10-svc.conf"
V="$(SUPERVISION_UNIT=ensemble-main.service carve_verdict "$VIEWS" "")"
[ "$V" = "0|qualified" ] && _p || _f "H1 service.d [Service]-only must keep shape A qualified (got $V)"
printf '[Unit]\nPartOf=ensemble-main.service\n' > "$UNITS/service.d/10-svc.conf"
V="$(SUPERVISION_UNIT=ensemble-main.service carve_verdict "$VIEWS" "")"
[ "$V" = "1|partof-in-dropin" ] && _p || _f "H1 service.d PartOf must refuse with partof-in-dropin (got $V)"
rm -rf "$UNITS/service.d"
mkdir -p "$UNITS/ensemble-.service.d"
printf '[Service]\nEnvironment=X=1\n' > "$UNITS/ensemble-.service.d/10-svc.conf"
V="$(SUPERVISION_UNIT=ensemble-main.service carve_verdict "$VIEWS" "")"
[ "$V" = "0|qualified" ] && _p || _f "H1 ensemble-.service.d [Service]-only must keep shape A qualified (got $V)"
printf '[Unit]\nPartOf=ensemble-main.service\n' > "$UNITS/ensemble-.service.d/10-svc.conf"
V="$(SUPERVISION_UNIT=ensemble-main.service carve_verdict "$VIEWS" "")"
[ "$V" = "1|partof-in-dropin" ] && _p || _f "H1 ensemble-.service.d PartOf must refuse (got $V)"
rm -rf "$UNITS/ensemble-.service.d"
# end-to-end: with a benign host-wide service.d the census still carves
mkdir -p "$UNITS/service.d"
printf '[Service]\nEnvironment=X=1\n' > "$UNITS/service.d/10-svc.conf"
OUT="$(census)"
in_list "$VIEWS" "$OUT" && _f "H1 census: benign service.d defeated shape A (pid owned)" || _p
rm -rf "$UNITS/service.d"

# W2 — the refusal diagnostic: stderr ONLY, exact shape, ONCE per refused pid
mkunit ensemble-views.service ""
mkdir -p "$UNITS/ensemble-views.service.d"
printf '[Unit]\nPartOf=ensemble-main.service\n' > "$UNITS/ensemble-views.service.d/10-p.conf"
OUT="$(census_err "$TMP/err_h2")"
in_list "$VIEWS" "$OUT" && _p || _f "H2 partof-in-dropin: pid must stay owned"
N="$(grep -c "supervision: satellite carve-out REFUSED pid $VIEWS (leaf ensemble-views.service): partof-in-dropin — pid stays owned" "$TMP/err_h2")"
[ "$N" = "1" ] && _p || _f "H2 diagnostic exact line not emitted exactly once (count=$N)"
printf '%s\n' "$OUT" | grep -q 'REFUSED' && _f "H2 diagnostic leaked into STDOUT (census output must stay a clean pid list)" || _p
grep -q "REFUSED pid $STRAY " "$TMP/err_h2" && _f "H2 diagnostic emitted for an ordinary (non-satellite-looking) leaf — spam" || _p
grep -q "REFUSED pid $MAIN " "$TMP/err_h2" && _f "H2 diagnostic emitted for the main pid" || _p
# a user-bus-SHAPED leaf with a mismatched / opted-out env is still handed to
# the predicate and its refusal is diagnosable
rm -rf "$UNITS/ensemble-views.service.d"
mkunit ensemble-views.service "ensemble-main.service"
OUT="$(ENSEMBLE_SELF_ENV=dev census_err "$TMP/err_h2b")"
in_list "$UBL" "$OUT" && _p || _f "H2 @live under self-env=dev must stay owned"
grep -q "REFUSED pid $UBL (leaf ensemble-satellite-views@live.service): leaf-not-satellite — pid stays owned" "$TMP/err_h2b" && _p || _f "H2 user-bus env-mismatch refusal not diagnosed"
grep -q "REFUSED pid $UBD " "$TMP/err_h2b" && _f "H2 a CARVED pid wrongly diagnosed as refused" || _p
OUT="$(ENSEMBLE_SELF_ENV=off census_err "$TMP/err_h2c")"
in_list "$UBD" "$OUT" && _p || _f "H2 opt-out self-env: @dev must stay owned"
grep -q "REFUSED pid $UBD (leaf ensemble-satellite-views@dev.service): leaf-not-satellite — pid stays owned" "$TMP/err_h2c" && _p || _f "H2 opt-out refusal not diagnosed"
# ONCE per refused pid per PROCESS: two predicate calls in one shell → one line
rm -f "$TMP/err_h2d"
ENSEMBLE_SELF_ENV=off bash -c '. "$1" >/dev/null 2>&1; export INSTALL_DIR="$2"; _SAT_CACHE=""; _supervision_satellite_carve "$3" "" >/dev/null 2>>"$4"; _supervision_satellite_carve "$3" "" >/dev/null 2>>"$4"; true' _ "$LIB" "$INSTALL" "$UBD" "$TMP/err_h2d"
N="$(grep -c "REFUSED pid $UBD " "$TMP/err_h2d")"
[ "$N" = "1" ] && _p || _f "H2 diagnostic not once-per-pid-per-process (count=$N)"

# hard pins — the refusal path is byte-identical: token line, bare exit 78,
# emitters, Check A untouched by the diagnostic
[ "$(grep -c 'fault="owned-pids-outside-unit-cgroup"' "$LIB")" = "1" ] && _p || _f "H3 fault token assignment count != 1"
DF_BODY="$(sed -n '/^supervision_dualfight_check() {/,/^}/p' "$LIB")"
[ "$(printf '%s\n' "$DF_BODY" | grep -c '^ *exit 78$')" = "1" ] && _p || _f "H3 bare exit 78 count in supervision_dualfight_check != 1"
[ "$(printf '%s\n' "$DF_BODY" | grep -c 'journal_history_append halt "supervision DUAL_FIGHT (')" = "1" ] && _p || _f "H3 DUAL_FIGHT emitter count in supervision_dualfight_check != 1"
[ "$(grep -c 'journal_history_append halt "supervision DUAL_FIGHT (' "$LIB")" = "3" ] && _p || _f "H3 DUAL_FIGHT emitter total != 3"
printf '%s\n' "$DF_BODY" | grep -q '_sat_refuse' && _f "H3 the W2 diagnostic is wired into Check A (must stay byte-identical)" || _p
SATREF_BODY="$(sed -n '/^_sat_refuse() {/,/^}/p' "$LIB")"
printf '%s\n' "$SATREF_BODY" | grep -q 'journal_history_append' && _f "H3 _sat_refuse must NOT be a journal emitter" || _p
printf '%s\n' "$SATREF_BODY" | grep -q '>&2' && _p || _f "H3 _sat_refuse does not write to stderr"
# W1 — the proc-root seam reaches ONLY the carve: the shared parser defaults
# to /proc and the other consumers pass no root
grep -q 'root="${2:-/proc}"' "$LIB" && _p || _f "H4 shared cgroup parser lost its /proc default"
PATH_BODY="$(sed -n '/^_supervision_pid_cgroup_path() {/,/^}/p' "$LIB")"
LEAF_BODY="$(sed -n '/^_supervision_pid_cgroup_leaf() {/,/^}/p' "$LIB")"
printf '%s\n' "$PATH_BODY" | grep -q 'ENSEMBLE_SUPERVISION_PROC_ROOT' && _f "H4 the shared cgroup parser still reads the proc-root knob (radius not scoped)" || _p
printf '%s\n' "$LEAF_BODY" | grep -q 'ENSEMBLE_SUPERVISION_PROC_ROOT' && _f "H4 the shared leaf wrapper still reads the proc-root knob (radius not scoped)" || _p
[ "$(sed -n '/^_supervision_satellite_carve() {/,/^}/p' "$LIB" | grep -c 'ENSEMBLE_SUPERVISION_PROC_ROOT')" = "1" ] && _p || _f "H4 the carve predicate must pass the knob exactly once"
# S7 — the glob-shaped leaf list never pathname-expands
mkdir -p "$TMP/globcwd" && printf 'x\n' > "$TMP/globcwd/ensemble-satellite-zzz@live.service"
( cd "$TMP/globcwd" && ENSEMBLE_SUPERVISION_SATELLITE_LEAVES='ensemble-satellite-*@*.service' bash -c '. "$1" >/dev/null 2>&1; _supervision_satellite_leaves' _ "$LIB" ) | grep -qFx 'ensemble-satellite-*@*.service' \
    && _p || _f "S7 leaf list expanded against the cwd (pattern replaced by a filename)"

# ── I. third pass (2026-12-19) ──────────────────────────────────────────────
echo "== I: PartOf reset / recency / shape-A preflight / auto-derive / stray =="
kill -9 "$UB2" 2>/dev/null || true           # the §G5 user-bus decoy would
rm -rf "$TMP/proc2/$UB2" 2>/dev/null || true # pollute the shape-A cells below

# I1 — Obs-1: `PartOf=` EMPTY RESET ⇒ never a satellite (both twins, both orders)
printf '[Unit]\nDescription=reset\nPartOf=ensemble-main.service\nPartOf=\n[Service]\nType=simple\nExecStart=/bin/true\n' > "$UNITS/ensemble-views.service"
V="$(SUPERVISION_UNIT=ensemble-main.service carve_verdict "$VIEWS" "")"
[ "$V" = "1|partof-target-mismatch" ] && _p || _f "I1 set-then-RESET must refuse with the empty-PartOf reason (got $V)"
V="$(carve_verdict "$VIEWS" " ensemble-main.service")"
[ "$V" = "1|no-core-partof" ] && _p || _f "I1 set-then-RESET under AUTO must refuse no-core-partof (got $V)"
OUT="$(census)"
in_list "$VIEWS" "$OUT" && _p || _f "I1 set-then-RESET: pid must stay OWNED"
printf '[Unit]\nDescription=readd\nPartOf=\nPartOf=ensemble-main.service\n[Service]\nType=simple\nExecStart=/bin/true\n' > "$UNITS/ensemble-views.service"
V="$(SUPERVISION_UNIT=ensemble-main.service carve_verdict "$VIEWS" "")"
[ "$V" = "0|qualified" ] && _p || _f "I1 empty-then-SET re-adds ⇒ qualified (reset over-applied?) (got $V)"
printf '[Unit]\nDescription=srs\nPartOf=ensemble-main.service\nPartOf=\nPartOf=ensemble-main.service\n[Service]\nType=simple\nExecStart=/bin/true\n' > "$UNITS/ensemble-views.service"
V="$(SUPERVISION_UNIT=ensemble-main.service carve_verdict "$VIEWS" "")"
[ "$V" = "0|qualified" ] && _p || _f "I1 set-reset-SET re-adds ⇒ qualified (got $V)"
printf '[Unit]\nDescription=ssr\nPartOf=ensemble-main.service\nPartOf=ensemble-other.service\nPartOf=\n[Service]\nType=simple\nExecStart=/bin/true\n' > "$UNITS/ensemble-views.service"
V="$(SUPERVISION_UNIT=ensemble-main.service carve_verdict "$VIEWS" "")"
[ "$V" = "1|partof-target-mismatch" ] && _p || _f "I1 two-sets-then-RESET must refuse (got $V)"
# e2e: set-then-RESET shape-A satellite through the REAL preflight ⇒ exit 78
printf '[Unit]\nDescription=reset\nPartOf=ensemble-main.service\nPartOf=\n[Service]\nType=simple\nExecStart=/bin/true\n' > "$UNITS/ensemble-views.service"
SA="$(spawn_sat_a "$TMP/install2" "$TMP/proc2" ensemble-views.service)"
fresh_journal "$TMP/install2"
OUT="$(preflight_in "$TMP/install2" "$TMP/proc2" "$UNITS" -)"; PRC=$?
[ "$PRC" = "78" ] && _p || _f "I1 set-then-RESET through supervision_preflight rc=$PRC (want 78)"
grep -q 'supervision DUAL_FIGHT (owned-pids-outside-unit-cgroup)' "$TMP/install2/releases/state.json" && _p || _f "I1 halt row with the unchanged token missing"
printf '%s\n' "$OUT" | grep -q "REFUSED pid $SA (leaf ensemble-views.service): partof-target-mismatch" && _p || _f "I1 refusal diagnostic for the reset unit missing"

# I2 — shape-A preflight e2e: base PartOf + [Service]-only drop-in ⇒ conforming
printf '[Unit]\nDescription=a\nPartOf=ensemble-main.service\n[Service]\nType=simple\nExecStart=/bin/true\n' > "$UNITS/ensemble-views.service"
mkdir -p "$UNITS/ensemble-views.service.d"
printf '[Service]\nEnvironment=X=1\n' > "$UNITS/ensemble-views.service.d/10-svc.conf"
fresh_journal "$TMP/install2"
OUT="$(preflight_in "$TMP/install2" "$TMP/proc2" "$UNITS" -)"; PRC=$?
[ "$PRC" = "0" ] && _p || _f "I2 shape-A preflight rc=$PRC (want 0)"
printf '%s\n' "$OUT" | grep -q 'ENSEMBLE_SUPERVISION_OUTCOME=conforming' && _p || _f "I2 shape-A preflight outcome not conforming: $(printf '%s' "$OUT" | tail -2 | tr '\n' ' ')"
printf '%s\n' "$OUT" | grep -q 'REFUSED' && _f "I2 a healthy shape-A satellite produced a refusal diagnostic" || _p

# I2b — RECENCY INDEPENDENCE: mtime ±years × fake "last promote" mark newer
# AND older ⇒ still qualified / conforming in every combination
for mt in '2019-01-01 00:00:00' '2031-01-01 00:00:00'; do
    touch -d "$mt" "$UNITS/ensemble-views.service" "$UNITS/ensemble-views.service.d/10-svc.conf"
    for mark in '2025-06-01T00:00:00Z' '2020-01-01T00:00:00Z'; do
        printf '{"current":"v0.99.0","previous":null,"in_flight":null,"history":[{"event":"commit","detail":"promote v0.99.0 committed","ts":"%s"}]}\n' "$mark" > "$INSTALL/releases/state.json"
        V="$(SUPERVISION_UNIT=ensemble-main.service carve_verdict "$VIEWS" "")"
        [ "$V" = "0|qualified" ] && _p || _f "I2b recency: mtime $mt / last-promote $mark ⇒ carve refused ($V)"
        OUT="$(census)"
        in_list "$VIEWS" "$OUT" && _f "I2b recency: mtime $mt / last-promote $mark ⇒ census owned the satellite" || _p
        printf '{"current":"v0.99.0","previous":null,"in_flight":null,"history":[{"event":"commit","detail":"promote v0.99.0 committed","ts":"%s"}]}\n' "$mark" > "$TMP/install2/releases/state.json"
        OUT="$(preflight_in "$TMP/install2" "$TMP/proc2" "$UNITS" -)"; PRC=$?
        [ "$PRC" = "0" ] && _p || _f "I2b recency: preflight rc=$PRC for mtime $mt / last-promote $mark"
        printf '%s\n' "$OUT" | grep -q 'ENSEMBLE_SUPERVISION_OUTCOME=conforming' && _p || _f "I2b recency: outcome not conforming for mtime $mt / last-promote $mark"
        printf '%s\n' "$OUT" | grep -q 'owned-pids-outside-unit-cgroup' && _f "I2b recency: fault token fired for mtime $mt / last-promote $mark" || _p
    done
done
# I2c — ABSENCE assertion: zero recency comparisons in the carve-family CODE.
# The family is the commission's definition, by glob: `_supervision_satellite_*`,
# `_supervision_self_env*`, `_supervision_unit_*` (incl. _serving/_from_dotenv),
# `_su_parse_file`, `_sat_refuse`, plus the GATE-2 leaf reader and the two
# .env / realpath helpers the predicate calls.
CARVE_FNS="_supervision_satellite_leaves _supervision_satellite_leaf_match _supervision_satellite_userbus_leaf _supervision_satellite_leaf_candidate _supervision_satellite_qualifies _supervision_satellite_carve _supervision_self_env_raw _supervision_self_env_auto _supervision_self_env _supervision_unit_serving _supervision_unit_dirs _supervision_unit_effective _supervision_unit_from_dotenv _su_parse_file _sat_refuse _supervision_pid_cgroup_leaf _supervision_dotenv_value _supervision_realpath"
PYMOD="$REPO_ROOT/daemon/tools/upgrade_journal.py"
carve_code() { # <lib.sh> → carve-family CODE (comment lines dropped)
    local fn
    for fn in $CARVE_FNS; do
        sed -n "/^${fn}() {/,/^}/p" "$1"
    done | grep -v '^[[:space:]]*#'
    sed -n '/C4 satellite carve-out by cgroup leaf (satellites plan; NC12)/,/^    fi$/p' "$STOP" | grep -v '^[[:space:]]*#'
    sed -n '/^# ── C4 satellite carve-out — PYTHON TWIN/,/^def _supervision_launchd_detect(/p' "$PYMOD" | grep -v '^[[:space:]]*#'
}
RECENCY_PAT='stat .*mtime|mtime|-newer|%Y|\bdate\b|last.?promote|ActiveEnter'
HITS="$(carve_code "$LIB" | grep -nE "$RECENCY_PAT" || true)"
[ -z "$HITS" ] && _p || _f "I2c recency comparison present in carve code: $HITS"
[ -n "$(carve_code "$LIB")" ] && _p || _f "I2c carve-family extraction is EMPTY (assertion vacuous)"
# per-function non-vacuity: a typo'd fn name would silently drop that function
# out of the grep while the aggregate above stayed non-empty
EMPTY_FNS=""
for fn in $CARVE_FNS; do
    [ -n "$(sed -n "/^${fn}() {/,/^}/p" "$LIB")" ] || EMPTY_FNS="$EMPTY_FNS $fn"
done
[ -z "$EMPTY_FNS" ] && _p || _f "I2c carve-family extraction EMPTY for:$EMPTY_FNS (assertion vacuous for those fns)"
MUT="$TMP/lib_mut.sh"; cp "$LIB" "$MUT"
sed -i '/^_supervision_satellite_leaves() {/a\    _="$(_stat_mtime "$leaf" 2>/dev/null)"' "$MUT"
MHITS="$(carve_code "$MUT" | grep -cE "$RECENCY_PAT" || true)"
[ "${MHITS:-0}" -ge 1 ] && _p || _f "I2c mutation leg: a planted mtime comparison was NOT detected (assertion vacuous)"
kill -9 "$SA" 2>/dev/null || true
rm -rf "$TMP/proc2/$SA" 2>/dev/null || true

# I3 — auto-derive → census (NO ENSEMBLE_SELF_ENV, no .env marker)
UBS="$(spawn_userbus 'ensemble-satellite-views@sandbox.service')"
OUT="$(census)"   # INSTALL has releases/ + a non-canonical basename ⇒ sandbox
in_list "$UBS" "$OUT" && _f "I3 auto-derive sandbox: @sandbox NOT carved" || _p
in_list "$UBL" "$OUT" && _p || _f "I3 auto-derive sandbox: complement @live not owned"
mkdir -p "$TMP/install_dev"
UBD2="$(spawn_userbus 'ensemble-satellite-views@dev.service' "$TMP/install_dev" "$PROC")"
UBL2="$(spawn_userbus 'ensemble-satellite-views@live.service' "$TMP/install_dev" "$PROC")"
OUT="$(POSTGRES_DB=ensemble_dev census_in "$TMP/install_dev")"   # no releases/ ⇒ dev via POSTGRES_DB
in_list "$UBD2" "$OUT" && _f "I3 auto-derive dev: @dev NOT carved" || _p
in_list "$UBL2" "$OUT" && _p || _f "I3 auto-derive dev: complement @live not owned"
OUT="$(census_in "$TMP/install_dev")"                              # no signal ⇒ unresolved
in_list "$UBD2" "$OUT" && _p || _f "I3 unresolved self-env: @dev must stay owned"

# I4 — plain-stray DUAL_FIGHT e2e: <INSTALL>/current/ensemble-prod in a
# non-satellite cgroup, no backing unit ⇒ exit 78 + unchanged token
STRAY2="$(spawn_sat_a "$TMP/install2" "$TMP/proc2" unrelated.service)"
fresh_journal "$TMP/install2"
OUT="$(preflight_in "$TMP/install2" "$TMP/proc2" "$UNITS" -)"; PRC=$?
[ "$PRC" = "78" ] && _p || _f "I4 plain stray through supervision_preflight rc=$PRC (want 78)"
grep -q 'supervision DUAL_FIGHT (owned-pids-outside-unit-cgroup)' "$TMP/install2/releases/state.json" && _p || _f "I4 plain stray: halt row token missing"
[ "$(grep -c 'journal_history_append halt "supervision DUAL_FIGHT (' "$LIB")" = "3" ] && _p || _f "I4 DUAL_FIGHT emitter total != 3"
printf '%s\n' "$OUT" | grep -q "REFUSED pid $STRAY2 " && _f "I4 plain stray: refusal diagnostic emitted for a non-satellite leaf (spam)" || _p

# ── summary ─────────────────────────────────────────────────────────────────
echo
echo "PASS=$PASS FAIL=$FAIL"
if [ "$FAIL" -ne 0 ]; then
    printf 'FAILED:%s\n' "$FAILED_TESTS"
    exit 1
fi
echo "ALL SATELLITE CARVE TESTS PASSED"
exit 0
