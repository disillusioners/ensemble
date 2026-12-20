#!/bin/bash
# ============================================================================
# stop-ensemble.sh — ownership-scoped stop for an Ensemble install
# ============================================================================
# INCIDENT FIX (2026-08-16): `make stop` / `make install` used to SIGTERM
# whatever listened on the prod port (lsof -ti:PORT | kill). On a dev+prod
# coexistence host that can kill a daemon owned by a DIFFERENT install (it
# did: a repo-side verification killed the real prod on 9797, and even a
# Chrome network-service client sharing that port was a potential victim).
#
# This script is structurally incapable of that: it NEVER selects processes
# by port. A process is stopped only when THIS install OWNS it:
#
#   Tier 1a — anchored executable path in the command line:
#             <INSTALL_DIR>/launcher.sh, <INSTALL_DIR>/ensemble-prod, or
#             <INSTALL_DIR>/current/ensemble-prod, each followed by a space
#             or end-of-line (so `tail -f <DIR>/launcher.sh.log`, editors
#             on other files, and mere directory mentions never match).
#   Tier 1b — ensemble-shaped process whose working directory IS the
#             install dir: catches the relative form `./ensemble-prod`
#             (launchd/manual starts rewrite the cmdline relative; the real
#             prod today runs exactly as `./ensemble-prod` with cwd =
#             ~/agents-ensemble — pgrep -f alone cannot identify it).
#   Satellite carve-out (C4, satellites plan; NC12) — a pid whose cgroup
#             leaf is a satellite unit declaring PartOf= our unit is NOT
#             ours for these pid-scoped shapes: never signalled (no TERM
#             on its pid — it survives the stop/swap). Carved by cgroup
#             leaf, never path-based; the census (lib.sh
#             _supervision_owned_pids) carves the SAME predicate.
#
# Port lookup is REPORTING ONLY (echo which pids hold the port). The old
# behavior remains available behind an explicit opt-in:
#
#     STOP_BY_PORT=1 bash scripts/stop-ensemble.sh <dir> [port]
#
# with a loud warning that it can kill unrelated listeners on coexistence
# hosts.
#
# Signal hygiene (ADR-009): SIGTERM first, bounded wait, SIGKILL last resort.
#
# UNIT-AWARE STOP (P2, ownership-mode commission 2026-09-29): when the
# caller hands the P1 supervision classification over as env
# ENSEMBLE_SUPERVISION_RESULT=UNIT_MANAGED:<unit> (scripts/upgrade/lib.sh
# stop_via_stop_script does), the stop routes through `systemctl stop
# <unit>` + a UNIT-STATE poll instead of pid TERMs — see the P2 section
# in the main flow. Every other shape (no classification, SCRIPT_NOHUP,
# SCOPE_SURVIVOR, non-Linux) keeps the pid-scoped path below,
# byte-identical.
#
# SINGLE-TERM CONTRACT (review M2, 2026-08-16): when a launcher owns the
# daemon, ONLY the launcher is TERMed. The launcher trap forwards SIGTERM
# to its child exactly once, waits bounded, and exits with the child's
# exit code — so uvicorn receives exactly ONE SIGTERM and runs its full
# graceful lifespan teardown. A second TERM to the daemon pid would trip
# uvicorn's force_exit and skip manager.shutdown() entirely (crash-
# equivalent). Direct-TERM of daemon pids happens ONLY in the no-launcher
# pass (plain installs, or a launcher that died without reaping).
#
# WAIT budget (review M3): the daemon's graceful drain is ~60s by default
# (DaemonConfig.graceful_shutdown_timeout_seconds, env
# DAEMON_GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS). WAIT_S defaults to
# graceful+10 (70) and prefers the value parsed from the TARGET's staged
# INSTALL_DIR/.env so the budget stays single-source; explicit WAIT_S
# always wins. Clamp 10..600 — malformed env can never produce garbage
# sleeps or 0s kills.
#
# SETTLE + LOCK PREFlight (commission v0.16.6 component 2, Layer i+ii,
# incident r-20260929-170301-0cb2): the upgrade pipeline's only mutex is
# the lib.sh mkdir-lock (rollback.lock.d). stop-ensemble.sh now takes
# that lock around its mutate window (the operator lane), with two
# escape paths:
#   PIPELINE_LOCK_HELD_BY_CALLER=1  — the caller (lib.sh stop_via_stop_script
#                                     inside promote/rollback) already
#                                     holds the lock; stop-ensemble.sh
#                                     MUST skip its own acquire (otherwise
#                                     every promote deadlocks 15s on the
#                                     busy-lock wait).
#                                     ⚠️  TRUST ASSUMPTION: ONLY lib.sh
#                                     stop_via_stop_script (the in-pipeline
#                                     caller) may set this. Any external
#                                     caller is equivalent to --force —
#                                     a LOUD stderr WARN fires at the
#                                     honor site. Prefer --force for any
#                                     operator emergency (auditable in
#                                     shell history; the env var is not).
#   --force                         — operator emergency: bypass both the
#                                     settle-check AND the lock-check with
#                                     a LOUD warning. Use case: the
#                                     daemon is wedged under a live
#                                     promote and the operator must stop
#                                     it anyway (adopt-unit.sh needs no
#                                     override — it already refuses on
#                                     live pids).
# The preflight ALSO refuses when the pipeline is unsettled (open txn,
# journal/symlink drift, pending_op, or another lock holder) — that
# kills the racy "current == X + health" anti-pattern; the runbook
# documents the FORBIDDEN pattern with the incident citation.
#
# Usage:
#   bash scripts/stop-ensemble.sh [INSTALL_DIR]           (default ~/agents-ensemble)
#   bash scripts/stop-ensemble.sh <dir> <port>            (port = reporting hint)
#   DRY_RUN=1 bash scripts/stop-ensemble.sh <dir>         (print the stop plan; never signal)
#   bash scripts/stop-ensemble.sh <dir> <port> --force    (operator emergency; bypass settle/lock)
#
# Bash 3.2 / BSD tools compatible. Exit 0 when the install is stopped
# (or nothing was owned); exit 2 on usage errors; exit 78 on settle/lock refusal.
# ============================================================================

set -u

# WAIT_S resolution (M3), in precedence order:
#   1. explicit WAIT_S (CLI `WAIT_S=... bash ...` or exported env) — wins
#   2. DAEMON_GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS from INSTALL_DIR/.env + 10
#      (parsed below once INSTALL_DIR is resolved; clamped)
#   3. default 70 (60s graceful + 10s margin)
DEFAULT_WAIT_S=70
WAIT_S_FLOOR=10
WAIT_S_CAP=600
WAIT_S_EXPLICIT="${WAIT_S:-}"
DRY_RUN="${DRY_RUN:-0}"
SELF_PID=$$
STOP_FORCE="${STOP_FORCE:-0}"        # --force flag (set by CLI parser)
PIPELINE_LOCK_HELD="${PIPELINE_LOCK_HELD_BY_CALLER:-0}"   # lib.sh stop_via_stop_script sets this
STOP_LOCK_HELD_BY_ME=0               # set if this invocation acquired the lock itself
_die() { echo "stop-ensemble: $*" >&2; exit 2; }

# 2026-10-12: install dir deleted twice by agent-authored test code; immediate
# cause (test-script defect) fixed same day by user; this change is part of
# the Layer 1 ownership-separation backstop.
#
# _default_install_dir — PINNED MIRROR of the lib.sh Layer-1-tolerant install
# root resolution (stop-ensemble.sh is an entry script and deliberately does
# not source lib.sh; same pin discipline as lib.sh _supervision_derive_unit_name).
# Legacy shape (operator user) → $HOME/agents-ensemble — byte-identical to the
# historical default. Post-Layer-1 service user (Environment=HOME=<install
# dir>) → $HOME itself; the naive $HOME/agents-ensemble would WRONGLY NEST.
_default_install_dir() {
    local home="${HOME%/}"
    case "$(basename "$home")" in
        agents-ensemble|agents-ensemble-demo) printf '%s' "$home" ;;
        *) printf '%s' "$home/agents-ensemble" ;;
    esac
}

INSTALL_DIR="${1:-$(_default_install_dir)}"
REPORT_PORT="${2:-}"
# Pre-parse --force in ANY position, REMOVING it from the positional list.
# Walks the full argv; each non-flag arg is copied into the remaining
# positional list, so INSTALL_DIR=$1 / REPORT_PORT=$2 below resolve from
# the dir/port only. Accepted orders (documented at usage below):
#   <dir> --force | <dir> <port> --force | --force <dir> | --force <dir> <port>
# The legacy <dir> <port> form (no flag) leaves STOP_FORCE=0 and both
# remaining slots intact — prior test 16a semantics preserved.
# STOP_FORCE is declared with the WAIT_S knobs at the top of the file;
# the argv walk below is the only site that sets it.
REMAINING=()
for arg in "$@"; do
    if [ "$arg" = "--force" ]; then
        STOP_FORCE=1
    else
        REMAINING+=("$arg")
    fi
done
INSTALL_DIR="${REMAINING[0]:-$(_default_install_dir)}"
REPORT_PORT="${REMAINING[1]:-}"

# ── guard-02 (2026-11-09): a BARE invocation must not stop the live/demo ──
# install by accident. Without a positional INSTALL_DIR the target is
# _default_install_dir() — and that default can ONLY ever be a live or a
# demo install, never a sandbox:
#   * normal HOME                          → $HOME/agents-ensemble   (LIVE)
#   * Layer-1 HOME (basename agents-ensemble)      → $HOME   (LIVE)
#   * Layer-1 HOME (basename agents-ensemble-demo)  → $HOME   (DEMO)
# So the bare form is the ONE shape that always aims at a running install —
# and it aims at it silently (pre-change: `bash scripts/stop-ensemble.sh`
# with no args stopped $HOME/agents-ensemble with no confirmation at all).
#
# PLACEMENT: HERE — after the positional parse, before ANY side effect: the
# lib.sh source, the Layer (i) settle-check, the Layer (ii) pipeline lock
# acquire (which WRITES <dir>/releases/rollback.lock.d), and every lsof/pid
# lookup that could lead to a signal. The gate exits 78 before all of them.
#
# PIN RELATIONSHIP: the live/demo classification below mirrors the
# install-dir-guard's protected set (scripts/install-dir-guard.sh
# _cand_class — $HOME/agents-ensemble is LIVE, $HOME/agents-ensemble-demo is
# DEMO) and lib.sh's _install_dir_candidates mirror. stop-ensemble.sh is an
# entry script that deliberately does NOT source lib.sh (:125-131) — and it
# does not source install-dir-guard.sh either: the classification is
# INLINED here, minimal, covering exactly the three shapes
# _default_install_dir can produce.
#
# SCOPE: the EXPLICIT form (<dir> ...) is NOT touched — an explicit dir is
# accepted exactly as before (the Makefile's guard fronts the live dir;
# this script keeps that scope discipline — no double-gating here).
BARE_DEFAULT=""
BARE_CLASS=""
if [ -z "${REMAINING[0]:-}" ]; then
    BARE_DEFAULT="$(_default_install_dir)"
    BARE_CLASS="live"
    case "$(basename "${HOME%/}")" in
        agents-ensemble-demo) BARE_CLASS="demo" ;;
    esac
    # resolved form for the message (logical pwd, like the script's own
    # INSTALL_DIR resolution at :164; raw text when the dir does not exist)
    BARE_RESOLVED="$(cd "$BARE_DEFAULT" 2>/dev/null && pwd)" || BARE_RESOLVED="$BARE_DEFAULT"
    if [ "$BARE_CLASS" = "live" ] && [ "${ENSEMBLE_INSTALL_LIVE:-0}" != "1" ]; then
        cat >&2 <<EOF
stop-ensemble: REFUSING — a bare invocation resolves to the LIVE install dir (${BARE_RESOLVED}).
  Without a positional INSTALL_DIR the target is the LIVE production install
  (\$HOME/agents-ensemble — or \$HOME itself under the Layer-1 service-user
  HOME). Stopping it by accident is the incident class this gate exists for
  (2026-11-09).
  To stop it deliberately:
    bash scripts/stop-ensemble.sh '${BARE_RESOLVED}' --force
    ENSEMBLE_INSTALL_LIVE=1 bash scripts/stop-ensemble.sh
  --force is the operator-emergency flag (it bypasses the pipeline
  settle-check and the pipeline lock) — it is NOT an intent confirm. The
  canonical runbook form adds the install's own port as a reporting hint:
    bash scripts/stop-ensemble.sh '${BARE_RESOLVED}' <port> --force
EOF
        exit 78
    fi
    if [ "$BARE_CLASS" = "demo" ] && [ "${ENSEMBLE_INSTALL_DEMO:-0}" != "1" ]; then
        cat >&2 <<EOF
stop-ensemble: REFUSING — a bare invocation resolves to the DEMO install dir (${BARE_RESOLVED}).
  Without a positional INSTALL_DIR the target is the DEMO install
  (\$HOME/agents-ensemble-demo — or \$HOME itself under the Layer-1 demo HOME).
  A demo install runs a real demo daemon; the same explicit confirm applies.
  To stop it deliberately:
    bash scripts/stop-ensemble.sh '${BARE_RESOLVED}' --force
    ENSEMBLE_INSTALL_DEMO=1 bash scripts/stop-ensemble.sh
  --force is the operator-emergency flag (it bypasses the pipeline
  settle-check and the pipeline lock) — it is NOT an intent confirm. The
  canonical runbook form adds the install's own port as a reporting hint:
    bash scripts/stop-ensemble.sh '${BARE_RESOLVED}' <port> --force
EOF
        exit 78
    fi
fi

[ -n "$INSTALL_DIR" ] || _die "empty INSTALL_DIR"

# Absolute, no trailing slash — cwd comparisons are exact.
# GUARD-1 (2026-11-10): the resolution failure used to die through `_die`
# with the message "cannot resolve INSTALL_DIR '$1'" — under `set -u` a BARE
# invocation (no positional dir) that reached this line (i.e. one that
# carried the confirm var) died with a bash `unbound variable` error (rc 1)
# instead of a clean, named refusal. Refuse in the guard family's shape
# (exit 78 — the repo's config-refuse code, the same code the demo/live
# confirm gates use) and name the exact command to run.
if ! _resolved_install_dir="$(cd "$INSTALL_DIR" 2>/dev/null && pwd)"; then
    cat >&2 <<EOF
stop-ensemble: REFUSING — the install dir cannot be resolved (${INSTALL_DIR}).
  The stop path resolves the install dir physically (cd + pwd) BEFORE the
  ownership scan; an unresolvable dir would scan NOTHING and read as a
  silent no-op stop ("nothing running") when the truth is "no such install".
  Pass an existing, readable install dir:
    bash scripts/stop-ensemble.sh '<install-dir>' <port> --force
EOF
    exit 78
fi
INSTALL_DIR="$_resolved_install_dir"
# Physical (symlink-free) form too: lsof reports PHYSICAL cwds (/tmp →
# /private/tmp on macOS), while launchd/cmdlines may carry the logical
# path. Ownership checks accept either form.
PHYS_DIR="$(cd -P "$INSTALL_DIR" 2>/dev/null && pwd)"
[ -n "$PHYS_DIR" ] || PHYS_DIR="$INSTALL_DIR"

# ── Source lib.sh (commission v0.16.6 component 2) ──────────────────────────
# Sourced ONLY for pipeline_settled + lock_acquire/lock_release — no other
# pipeline semantics are reached by the stop path. Sourced AFTER INSTALL_DIR
# resolution because pipeline_settled reads INSTALL_DIR/current + the
# journal path. lib.sh has no sourcing side effects beyond defining helpers
# (no journal_init / lock_acquire auto-fire on source). log tag pinned to
# stop-ensemble so _log/_warn don't print "[lib]" tags.
SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_TAG="stop-ensemble"
UP_TARGET="${UP_TARGET:-stop}"
# shellcheck source=scripts/upgrade/lib.sh
. "$SELF_DIR/upgrade/lib.sh" || _die "cannot source scripts/upgrade/lib.sh"

# ── EXIT trap: release the lock on every exit path (Layer ii) ────────────────
# Mirrors lib.sh's _trap_safe_exit discipline; idempotent (lock_release is
# ownership-guarded — a non-owner's release is a no-op). When the caller
# already holds the lock (PIPELINE_LOCK_HELD_BY_CALLER=1) we skip our own
# acquire below AND the exit trap must NOT touch the lock (the caller
# owns the release; double-release would race the caller's cleanup).
# NOTE (fix-back cycle 2): when the acquire below SUCCEEDS (operator
# lane), _trap_install_signal_handlers REPLACES this EXIT trap with
# _trap_safe_exit + installs TERM/HUP/INT handlers — see the lock-acquire
# block. This trap remains the active net only for exits BEFORE the
# acquire (where it no-ops: STOP_LOCK_HELD_BY_ME=0) and for the
# caller-held lane (where it also no-ops).
_stop_ensemble_exit_trap() {
    if [ "$STOP_LOCK_HELD_BY_ME" = "1" ]; then
        lock_release || true
    fi
}
trap '_stop_ensemble_exit_trap' EXIT

# ── Layer (i) preflight — pipeline_settled (commission v0.16.6 component 2) ─
# Refuses 78 when the upgrade pipeline is not in a quiescent state. Bypassed
# by --force (operator emergency — loud warning below). PIPELINE_LOCK_HELD_BY_CALLER=1
# callers (lib.sh stop_via_stop_script inside promote/rollback) SKIP this
# check too: they were called BY the lock holder, so the pipeline is
# manifestly not settled (the lock holder IS the mutation in flight). The
# settle-check is for the OPERATOR lane where the script is a top-level
# invocation.
#
# PIPELINE_LOCK_HELD_BY_CALLER=1 is --force-equivalent in safety: any caller
# can set the env var and bypass BOTH Layer (i) settle-check AND Layer (ii)
# lock acquire. Emit a loud WARN (commission v0.16.6 c2 fix-back) so a
# misconfigured / foreign caller cannot silently sidestep the gates.
# Trusted set: ONLY lib.sh stop_via_stop_script (the only legitimate
# lock-holding caller; everything else is an operator emergency and should
# pass --force explicitly).
if [ "$PIPELINE_LOCK_HELD" = "1" ]; then
    echo "stop-ensemble: ⚠️  PIPELINE_LOCK_HELD_BY_CALLER=1 — BOTH Layer (i) settle-check AND Layer (ii) lock-acquire are being SKIPPED (equivalent to --force). This flag is ONLY for lib.sh stop_via_stop_script (in-pipeline promote/rollback/restart); any external caller can race a live flip." >&2
    echo "stop-ensemble: ⚠️  if you intended an operator emergency, prefer passing --force explicitly — the flag is auditable in shell history; the env var is not." >&2
fi
if [ "$PIPELINE_LOCK_HELD" != "1" ]; then
    if ! SETTLE_OUT="$(pipeline_settled)"; then
        if [ "$STOP_FORCE" = "1" ]; then
            echo "stop-ensemble: ⚠️  --force OVERRIDE: bypassing settle refusal ($SETTLE_OUT)" >&2
            echo "stop-ensemble: ⚠️  --force can break a running promote (the pipeline is by definition in flight). Use only for emergency recovery when the operator intends to proceed despite a half-completed promote." >&2
        else
            # Structured refusal (fix-back cycle 2, mirrors adopt-unit.sh
            # _step_pre_settle): Layer-tagged prefix + best-effort refusal
            # journal append (_refuse's ADR-034 pattern — a torn/absent
            # journal must never block the refusal itself).
            _warn "REFUSED (Layer i): pipeline is not settled ($SETTLE_OUT) — the install cannot be safely stopped while the upgrade pipeline is in flight; wait for it to settle or pass --force for operator emergencies"
            journal_history_append refusal "stop refused: pipeline not settled ($SETTLE_OUT) (reason=layer-i-pipeline-unsettled)" >/dev/null 2>&1 || true
            exit 78
        fi
    fi
fi

# ── Layer (ii) — acquire the pipeline lock around the mutate window ────────
# Skipped when PIPELINE_LOCK_HELD_BY_CALLER=1 (lib.sh stop_via_stop_script
# already holds the lock). Otherwise: acquire the same mkdir-lock the
# promote/rollback/stage scripts use (D5/D-FA5.1). Bounded wait (15s) —
# a longer hold by a concurrent action is the correct refusal. --force
# bypasses with a LOUD warning. STOP_LOCK_HELD_BY_ME arms the EXIT trap.
if [ "$PIPELINE_LOCK_HELD" != "1" ]; then
    if ! lock_acquire; then
        if [ "$STOP_FORCE" = "1" ]; then
            echo "stop-ensemble: ⚠️  --force OVERRIDE: bypassing lock-busy refusal (the lock is held by another pipeline action)" >&2
            echo "stop-ensemble: ⚠️  --force can race a live promote; expect journal divergence / sweep recovery / restart thrash" >&2
        else
            # Structured refusal (fix-back cycle 2, mirrors adopt-unit.sh
            # _step_lock): Layer-tagged prefix + best-effort refusal journal
            # append (the concurrent holder owns the mutation window — the
            # append is atomic temp+mv and best-effort by contract).
            _warn "REFUSED (Layer ii): pipeline lock busy (another promote/stage/rollback in flight) — stop-ensemble serializes on the same rollback.lock.d; wait for it to settle or pass --force for operator emergencies"
            journal_history_append refusal "stop refused: pipeline lock busy (reason=layer-ii-lock-busy)" >/dev/null 2>&1 || true
            exit 78
        fi
    else
        STOP_LOCK_HELD_BY_ME=1
        # Signal trap discipline (component 2 of r-20260928-005506-f82e,
        # fix-back cycle 2): the EXIT-only trap above does NOT fire on
        # untrapped TERM/HUP/INT — a systemd cgroup teardown of THIS
        # stop invocation would orphan the rollback.lock.d it just
        # acquired (up to LOCK_STALE_S) with no terminal journal event.
        # Install the lib.sh handlers: TERM/HUP/INT → halt journal event +
        # idempotent lock release + signal exit. Installed ONLY when this
        # invocation owns the lock: in the PIPELINE_LOCK_HELD_BY_CALLER=1
        # lane the lock belongs to the parent promote/rollback/restart,
        # whose OWN handlers already cover it — a child-side release is a
        # non-owner no-op (lock_release ownership guard) and a child-side
        # halt event would double-count against the rollback cap while
        # the parent continues live.
        _trap_install_signal_handlers "stop:lock"
        lock_heartbeat
    fi
fi

# ── WAIT_S resolution (review M3) ────────────────────────────────────────────
# Single-source-of-truth: the SAME staged INSTALL_DIR/.env the launcher
# exports (ADR-014) also carries DAEMON_GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS.
# We read it directly from the file (not the environment): deploy.sh and
# the Makefile invoke this script WITHOUT exporting the daemon's env
# first (verified), so the staged file is the only reliable source.
# Budget = graceful timeout + 10s margin (launcher's CHILD_STOP_WAIT_S
# uses the same formula). Digits-only validation; clamp to floor/cap.
_resolve_wait_s() {
    # $1 = env file path (may not exist)
    local env_file="$1" raw="" val=""
    raw="$(sed -n 's/^[[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}DAEMON_GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS[[:space:]]*=[[:space:]]*//p' "$env_file" 2>/dev/null | head -1)"
    raw="${raw%$'\r'}"
    # strip optional surrounding quotes
    case "$raw" in
        \"*\") raw="${raw#\"}"; raw="${raw%\"}" ;;
        \'*\') raw="${raw#\'}"; raw="${raw%\'}" ;;
    esac
    printf '%s' "$raw" | grep -Eq '^[0-9]+$' || raw=""
    if [ -z "$raw" ]; then
        printf '%s\n' "$DEFAULT_WAIT_S"
        return 0
    fi
    val=$((raw + 10))
    if [ "$val" -lt "$WAIT_S_FLOOR" ]; then val="$WAIT_S_FLOOR"; fi
    if [ "$val" -gt "$WAIT_S_CAP" ]; then val="$WAIT_S_CAP"; fi
    printf '%s\n' "$val"
}

WAIT_SOURCE="default (70 = 60s graceful + 10s margin)"
if [ -n "$WAIT_S_EXPLICIT" ]; then
    if printf '%s' "$WAIT_S_EXPLICIT" | grep -Eq '^[0-9]+$'; then
        WAIT_S="$WAIT_S_EXPLICIT"
        WAIT_SOURCE="explicit WAIT_S=$WAIT_S_EXPLICIT (override wins)"
    else
        WAIT_S="$DEFAULT_WAIT_S"
        WAIT_SOURCE="malformed WAIT_S='$WAIT_S_EXPLICIT' — fell back to $DEFAULT_WAIT_S"
    fi
else
    WAIT_S="$(_resolve_wait_s "$INSTALL_DIR/.env")"
    if [ "$WAIT_S" = "$DEFAULT_WAIT_S" ]; then
        WAIT_SOURCE="default (70 = 60s graceful + 10s margin)"
    else
        WAIT_SOURCE="derived from $INSTALL_DIR/.env (graceful + 10s, clamped ${WAIT_S_FLOOR}..${WAIT_S_CAP})"
    fi
fi

# ── ERE-escape the install dir for pgrep patterns ──────────────────────────
_ere_escape() {
    printf '%s' "$1" | sed -e 's/[][\.*^$()+?{}|\\]/\\&/g'
}
ESC_DIR="$(_ere_escape "$INSTALL_DIR")"
ESC_PHYS="$(_ere_escape "$PHYS_DIR")"

_log() { printf 'stop-ensemble: %s\n' "$*"; }

# _run_bounded <budget_s> [--] <cmd> [args...] — same algorithm as
# scripts/upgrade/lib.sh:2573 (2.2b, upgrade-resilience 2026-10-07):
# background the command, race a TERM→KILL watchdog, collapse 137/143
# to 124 (GNU `timeout(1)` convention). Stop-ensemble.sh is a LEAF
# script and intentionally does NOT source lib.sh (no journal access,
# no `set -e` script-wide discipline, no system-defaults), so the
# helper is duplicated locally rather than refactoring the script to
# source lib.sh. Identical contract: NEVER aborts the script on a 124;
# caller-side MUST capture with `|| rc=$?` so a bounded timeout falls
# THROUGH to the next recovery step.
#
# Cite: §9 manual-push reproduction + incident ④ — the unbounded
# `systemctl stop` at line ~530 was the ④ culprit (pre-flip freeze).
_run_bounded() {
    local timeout_s="$1"; shift
    [ "${1:-}" = "--" ] && shift
    local pid watcher rc=0 TERM_GRACE_S=5
    "$@" &
    pid=$!
    (
        sleep "$timeout_s" 2>/dev/null
        kill -TERM "$pid" 2>/dev/null
        sleep "$TERM_GRACE_S" 2>/dev/null
        kill -KILL "$pid" 2>/dev/null
    ) >/dev/null 2>&1 &
    watcher=$!
    if wait "$pid" 2>/dev/null; then
        rc=0
    else
        rc=$?
    fi
    case "$rc" in
        137|143) rc=124 ;;
    esac
    kill -KILL "$watcher" 2>/dev/null || true
    wait "$watcher" 2>/dev/null || true
    return "$rc"
}

# STOP_SCRIPT_BUDGET_S — bound for the `systemctl stop` invocation
# below (2.2b). stop-ensemble.sh has no journal access (it is a leaf
# script with no daemon side-channel); on timeout we log loudly to
# stderr + continue. Default 120s is generous; a healthy unit stop
# completes in <2s. Env-overridable for sandbox drills + tests.
STOP_SCRIPT_BUDGET_S="${STOP_SCRIPT_BUDGET_S:-120}"

# ── Candidate collection ────────────────────────────────────────────────────
# pids are printed one per line, deduped, SELF and our parent excluded.

_list_candidates() {
    # Tier 1a: anchored executable paths via pgrep -f (ERE, anchored token).
    pgrep -f "${ESC_DIR}/launcher\.sh( |$)" 2>/dev/null
    pgrep -f "${ESC_DIR}/ensemble-prod( |$)" 2>/dev/null
    pgrep -f "${ESC_DIR}/current/ensemble-prod( |$)" 2>/dev/null

    # Tier 1b: ps-based sweep for ensemble-shaped processes (catches the
    # relative `./ensemble-prod` form pgrep cannot anchor, and processes
    # pgrep refuses to see). Bracketed pattern so this sweep's own grep
    # line never matches itself. Postgres workers say "ensemble_prod"
    # (underscore) and autovacuum says "launcher" without ".sh" — both
    # are excluded by the literal shapes below.
    ps -axo pid=,comm=,args= 2>/dev/null | grep -E '[e]nsemble-prod|[l]auncher\.sh' \
        | awk '{pid=$1; comm=$2; $1=""; $2=""; args=$0; sub(/^  */, "", args)
                if (args ~ /(ensemble-prod)( |$)/ || comm ~ /ensemble-prod/ || \
                    args ~ /(^|\/)launcher\.sh( |$)/)
                    print pid}'
}

# cwd of a pid (empty string when unresolvable).
_cwd_of() {
    lsof -a -p "$1" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1
}

_alive() { kill -0 "$1" 2>/dev/null; }

# ── Ownership classification ────────────────────────────────────────────────
# A candidate is OWNED when its command line carries an anchored executable
# path under INSTALL_DIR, or it is ensemble-shaped AND its cwd IS the
# install dir. Everything else — foreign installs, dev daemons in the repo,
# editors, tails, Chrome — is NOT ours and is never signaled.

owned_pids=""
_classify() {
    local pid="$1" args="" comm="" cwd="" kind=""
    args="$(ps -o args= -p "$pid" 2>/dev/null)" || return 1
    comm="$(ps -o comm= -p "$pid" 2>/dev/null)"
    [ -n "$args" ] || return 1

    # Tier 1a: anchored executable path token in the command line.
    if printf '%s\n' "$args" | grep -Eq "${ESC_DIR}/launcher\.sh( |$)"; then
        kind="launcher-path"
    elif printf '%s\n' "$args" | grep -Eq "(${ESC_DIR}|${ESC_PHYS})/(current/)?ensemble-prod( |$)"; then
        kind="binary-path"
    fi

    # Tier 1b: ensemble-shaped + cwd is the install dir (logical OR
    # physical form — lsof reports physical paths). Launcher-shaped
    # processes get their own kind: deploy starts the launcher as
    # `./launcher.sh` (relative argv — Tier 1a's absolute anchor cannot
    # match it), and the launcher must still stop LAUNCHER-FIRST so the
    # daemon gets its single TERM via the trap forward (review M2).
    if [ -z "$kind" ] \
        && { printf '%s\n' "$args" | grep -Eq '(ensemble-prod)( |$)' \
             || printf '%s\n' "$comm" | grep -Eq 'ensemble-prod' \
             || printf '%s\n' "$args" | grep -Eq '(^| )([^ ]*/)?launcher\.sh( |$)'; }; then
        cwd="$(_cwd_of "$pid")"
        if [ "$cwd" = "$INSTALL_DIR" ] || [ "$cwd" = "$PHYS_DIR" ]; then
            if printf '%s\n' "$args" | grep -Eq '(^| )([^ ]*/)?launcher\.sh( |$)'; then
                kind="cwd-launcher"
            else
                kind="cwd"
            fi
        fi
    fi
    [ -n "$kind" ] || return 1

    # ── C4 satellite carve-out by cgroup leaf (satellites plan; NC12) ──────
    # THE SECOND CARVE POINT (plan.md:181 "Single carve point (G)"): the
    # census (lib.sh _supervision_owned_pids) and this Tier-1b comm tier
    # are two independent realisations of the same ownership predicate —
    # carving only one would be a split brain. A pid recognised by the
    # carve predicate is NOT ours for the pid-scoped stop shapes: it is
    # never signalled (no TERM on its pid — E2, NC12). TWO-GATE (S3/W2 —
    # order stated exactly): GATE 1 is the tier filter above (tier-1a
    # anchored argv, tier-1b ensemble-shaped + cwd == the install dir) —
    # the pid must already be OURS for the carve to be consulted, exactly as
    # in the census (`_supervision_owned_pids` applies the same predicate
    # AFTER its tiers + cwd gate). GATE 2 is the cgroup LEAF: shape A (leaf ∈
    # the satellite leaf set + base-file PartOf=<our unit>) and shape B
    # (user-bus transient: anchored leaf ==
    # `ensemble-satellite-views@<self-env>.service`). The predicate is
    # lib.sh's _supervision_satellite_carve (sourced above): by cgroup leaf,
    # never path-based; strict and fail-closed — any refusal leaves the pid
    # owned, so a genuinely stray `current/ensemble-prod` pid is still TERMed.
    # A FOREIGN pid (tier/cwd rejected) never reaches the carve ⇒ no
    # diagnostic noise about pids that were never ours. _SAT_CORE_LEAVES (the
    # AUTO rule's target set) is prepared by the pre-pass in the main flow;
    # _SAT_CARVE_SKIP=1 disables the carve for that pre-pass's own ownership
    # probes. Nothing is read off Linux.
    if [ -z "${_SAT_CARVE_SKIP:-}" ] && _supervision_satellite_carve "$pid" "${_SAT_CORE_LEAVES:-}"; then
        _sat_leaf="$(_supervision_pid_cgroup_leaf "$pid" "${ENSEMBLE_SUPERVISION_PROC_ROOT:-/proc}" 2>/dev/null)" || _sat_leaf="?"
        printf 'stop-ensemble: satellite carve-out (C4): pid %s sits in satellite cgroup leaf %s — NOT ours for the pid-scoped stop; no TERM on its pid (NC12)\n' "$pid" "$_sat_leaf" >&2
        return 1
    fi
    echo "$kind"
    return 0
}

# ── Port reporting (NEVER a kill selector) ──────────────────────────────────
_report_port() {
    local port="$1" pids=""
    [ -n "$port" ] || return 0
    pids="$(lsof -ti:"$port" 2>/dev/null | tr '\n' ' ')"
    if [ -n "$pids" ]; then
        _log "port $port is held by: $pids (REPORT ONLY — ports are not a kill selector)"
    else
        _log "port $port is free"
    fi
}

# ── Bounded stop: TERM, wait, KILL ──────────────────────────────────────────
# Fix #5 (ENSEMBLE-32 Family-3; incident docs/incidents/
# 2026-11-14-macos-launchd-handback-halt.md §7 defect #7): SELF-EXCLUSION is
# applied INSIDE _stop_pids so EVERY call site (port-kill opt-in, the
# launcher pass, the straggler pass) is covered uniformly. The exclusion is
# BY EXACT PID IDENTITY — $$ (this sweep) and $PPID (the immediate executor
# shell) ONLY. The never-exclude-the-TARGET hard guard makes a false
# "stopped" declaration IMPOSSIBLE (a sweep candidate is signalled even when
# it is literally $PPID), so the all-filtered refusal branch inside
# _stop_pids is STRUCTURALLY UNREACHABLE with this shape — it is kept as
# defense-in-depth for any future filter that could empty the candidate set.
# A pgid/ancestry filter (and the removed in-tree ancestor walk) would drop
# the daemon itself (it shares the launchd job's group / is an ancestor) and
# make the sweep signal NOTHING while claiming success (observed live, the
# 16d TERM pin class) — deliberately NOT used. Defense-in-depth alongside
# the promote executor's self-detach (lib.sh _executor_detach_self) — the
# pinned-mirror discipline: stop-ensemble.sh is a leaf (sourcing lib.sh
# would run its stop machinery), so the exclusion shape is mirrored here
# rather than shared.
# _stop_pids — MAJOR #3 (review round 2, ENSEMBLE-32): EXECUTOR-IDENTITY-ONLY
# self-exclusion, daemon-never-excluded. The previous shape excluded $$,
# $PPID AND — in-tree — $PPID's PARENT (via the removed
# _stop_self_excluded_in_tree ancestor walk). When the sweep runs IN-TREE
# the daemon itself is the executor's ancestor, so the walk excluded the
# TARGET: the daemon was classified, handed to this function, filtered out,
# nothing signalled — and the caller declared the install stopped while the
# daemon lived (reproduced live with DRY_RUN=1: sweep as the daemon's
# grandchild, "self-exclusion: pid <daemon> is this sweep or its promote
# executor", "done — ... is stopped", daemon alive). The 16d TERM-pin
# regression (a blanket own-pgid filter dropped the daemon the same way)
# is the same class: any group- or ancestor-based identity provably matches
# the target in-tree. Shipped shape:
#   1. identity candidates: $$ and $PPID ONLY (this sweep + the immediate
#      executor shell — invocation artifacts, never the daemon by intent);
#   2. HARD GUARD (never-exclude-the-daemon): a pid that is a TARGET of
#      this sweep ($@) is NEVER excludable — the daemon must die even when
#      it is literally $PPID (a daemon-spawned sweep);
#   3. NO ancestor walk, NO own-pgid filter (see above — both provably
#      match the target in-tree); the ownership scan is the only
#      candidate source.
# ALL-FILTERED REFUSAL: numeric candidates existed but every one was
# filtered => return 1 — the CALLERS honor this rc and refuse loudly.
# TRUTHFULNESS (review round 3): with the never-exclude-the-TARGET guard
# above, a sweep candidate can NEVER match the exclusion set, so this
# branch is STRUCTURALLY UNREACHABLE dead code as shipped — kept as
# defense-in-depth for any future filter change that could empty the set
# (the callers' rc-honoring makes the failure loud if it ever fires).
_stop_pids() {
    local filtered="" _fpid _c _excl_id _is_target _numeric=0
    for _fpid in "$@"; do
        case "$_fpid" in ''|*[!0-9]*) continue ;; esac
        _numeric=$((_numeric + 1))
    done
    if [ "$_numeric" -eq 0 ]; then
        return 0   # nothing numeric was ever handed in: peaceful no-op
    fi
    local _excluded="$$ $PPID"
    local _excluded_new=""
    for _excl_id in $_excluded; do
        _is_target=0
        for _c in "$@"; do
            case "$_c" in ''|*[!0-9]*) continue ;; esac
            [ "$_c" = "$_excl_id" ] || continue
            _is_target=1
            break
        done
        if [ "$_is_target" = "1" ]; then
            _log "never-exclude guard: pid $_excl_id is BOTH executor-identity and a TARGET of this sweep — the target wins (it will be signalled; MAJOR #3)"
        else
            _excluded_new="$_excluded_new $_excl_id"
        fi
    done
    _excluded="$_excluded_new"
    for _fpid in "$@"; do
        case "$_fpid" in
            ''|*[!0-9]*) continue ;;
        esac
        case " $_excluded " in *" $_fpid "*)
            _log "self-exclusion: pid $_fpid is this sweep process or its immediate executor shell — never a signal target (MAJOR #3: executor identity only; the daemon target is NEVER excludable)"
            continue ;;
        esac
        filtered="$filtered $_fpid"
    done
    # shellcheck disable=SC2086  # intentional word-split of the filtered list
    set -- $filtered
    if [ "$#" -eq 0 ]; then
        _log "REFUSAL: every stop candidate was filtered as executor-identity and NONE remain — the stop is NOT confirmed (MAJOR #3: all-filtered is a loud failure, never a silent success)"
        return 1
    fi
    if [ "$DRY_RUN" = "1" ]; then
        local p
        for p in "$@"; do
            _log "DRY_RUN: would signal $p ($(ps -o comm= -p "$p" 2>/dev/null))"
        done
        return 0
    fi
    local pid
    for pid in "$@"; do
        if _alive "$pid"; then
            _log "SIGTERM $pid ($(ps -o comm= -p "$pid" 2>/dev/null))"
            kill "$pid" 2>/dev/null || true
        fi
    done
    local waited=0
    while [ "$waited" -lt "$WAIT_S" ]; do
        local still=""
        for pid in "$@"; do
            _alive "$pid" && still="$still $pid"
        done
        [ -z "$still" ] && return 0
        sleep 1
        waited=$((waited + 1))
    done
    for pid in $still; do
        _log "SIGKILL $pid (still alive after ${WAIT_S}s)"
        # agent-restart §3.3 (rev-5 wording: a NEW event this commission
        # ADDS — it existed nowhere before): a forced KILL voids the
        # in-flight checkpoint write (uvicorn's graceful lifespan teardown
        # never ran), so the stop lane journals the escalation for the
        # wake sweep's kind-aware reader (RESTART_TERMINAL_EVENTS member —
        # completes restart-kind wakes; NEVER closes a promote op). The
        # append is best-effort lock-free: a stop in progress has no lock
        # guarantees and must NEVER block the KILL itself.
        journal_history_append stop_forced_kill "stop-ensemble: pid=$pid survived TERM + ${WAIT_S}s wait — SIGKILL escalated (graceful checkpoint write VOIDED; resumed turns may replay from the last committed node boundary)" >/dev/null 2>&1 || true
        kill -9 "$pid" 2>/dev/null || true
    done
}

# ── Main ────────────────────────────────────────────────────────────────────
_log "scoping to INSTALL_DIR=$INSTALL_DIR"

# Reporting hints only.
if [ -n "${PROD_PORT_HINT:-}" ]; then
    _report_port "$PROD_PORT_HINT"
fi
_report_port "$REPORT_PORT"

# Optional legacy escape hatch — explicit opt-in, loud warning.
if [ "${STOP_BY_PORT:-0}" = "1" ] && [ -n "$REPORT_PORT" ]; then
    echo "stop-ensemble: ⚠️  STOP_BY_PORT=1 — KILLING BY PORT can terminate unrelated" >&2
    echo "stop-ensemble: ⚠️  listeners on dev+prod coexistence hosts. You opted in." >&2
    pids="$(lsof -ti:"$REPORT_PORT" 2>/dev/null)"
    if [ -n "$pids" ]; then
        if _stop_pids $pids; then
            _log "port-based stop done (opt-in)"
        else
            _log "port-based stop REFUSED: every pid on :$REPORT_PORT filtered as executor-identity — stop NOT confirmed (MAJOR #3)"
            exit 1
        fi
    else
        _log "nothing on port $REPORT_PORT"
    fi
    exit 0
fi

# ── P2 unit-aware stop (ownership-mode commission, 2026-09-29) ───────────────
# b″ DEFECT FIXED HERE: the pid poll in _stop_pids watches TODAY'S pids; a
# unit-respawned replacement pid is INVISIBLE to that poll, so the old stop
# path false-succeeds while a daemon is still alive under the unit. When
# the P1 seam classifies this install UNIT_MANAGED with a resolvable unit,
# the stop goes through the UNIT instead: `systemctl stop` (an INTENTIONAL
# stop — systemd suppresses Restart= for it, which is also why this path
# does not race the port) and verification polls UNIT STATE (is-active not
# running AND MainPID=0 AND port free), never pids.
#
# SEAM CONTRACT (P1 reuse — classification is CONSUMED, never re-derived
# here): scripts/upgrade/lib.sh stop_via_stop_script (the P1 stop site)
# hands the machine-line VALUE over as env ENSEMBLE_SUPERVISION_RESULT,
# exact machine-line grammar '<state>[:<unit>]'. ABSENT (every direct
# invocation: deploy.sh / Makefile / start.sh / operator / the ownership
# tests) → today's pid-scoped path below, byte-identical — and ZERO new
# /proc or /run/systemd reads on ANY platform: the guard short-circuits
# on the env var BEFORE the uname check (P1 guard discipline).
#
# STUB SEAM (P5): every systemctl interaction routes through SYSTEMCTL_BIN
# (default 'systemctl' — PATH-resolved, so PATH-injected stubs work exactly
# like the comp7 suite's systemctl stubs); point SYSTEMCTL_BIN at a script
# to drive scripted is-active / MainPID sequences (incl. the b″ respawn
# simulation: old pids dead, unit still active). lsof (port-free conjunct)
# is PATH-stubbable the same way; the poll budget is WAIT_S (explicit
# WAIT_S=2 keeps stub runs fast) and UNIT_KILL_GRACE_S bounds the
# post-escalation re-verify.
SYSTEMCTL_BIN="${SYSTEMCTL_BIN:-systemctl}"
UNIT_KILL_GRACE_S="${UNIT_KILL_GRACE_S:-10}"

_unit_stopped() {
    # $1 = unit, $2 = poll port ('' = unknown). True when the unit is NOT
    # running AND MainPID is 0 AND (port unknown OR port free).
    # 'inactive' AND 'failed' both count as not-running — we verify
    # GONE-ness, not health; 'activating'/'reloading' keep waiting (a
    # unit mid-activate can hold the port). Empty is-active/MainPID
    # (D-Bus hiccup) counts as NOT stopped — fail-closed, keep polling.
    local unit="$1" port="$2" isact mp
    isact="$("$SYSTEMCTL_BIN" is-active "$unit" 2>/dev/null || true)"
    case "$isact" in
        active|activating|reloading) return 1 ;;
    esac
    mp="$("$SYSTEMCTL_BIN" show "$unit" -p MainPID --value 2>/dev/null || true)"
    [ "$mp" = "0" ] || return 1
    if [ -n "$port" ] && command -v lsof >/dev/null 2>&1; then
        lsof -ti:"$port" >/dev/null 2>&1 && return 1
    fi
    return 0
}

SU_UNIT=""
case "${ENSEMBLE_SUPERVISION_RESULT:-}" in
    UNIT_MANAGED:?*) SU_UNIT="${ENSEMBLE_SUPERVISION_RESULT#UNIT_MANAGED:}" ;;
esac
if [ -n "$SU_UNIT" ] \
   && { [ "$(uname -s)" != "Linux" ] || ! command -v "$SYSTEMCTL_BIN" >/dev/null 2>&1; }; then
    # Non-Linux or no systemctl: today's TERM shapes stay authoritative
    # (design item 2 — BSD/macOS arms byte-identical). Degrade LOUD.
    _log "unit classification UNIT_MANAGED:$SU_UNIT present but unit path unavailable on this host — falling back to pid-scoped stop (degraded)"
    SU_UNIT=""
fi
if [ -n "$SU_UNIT" ]; then
    UNIT_POLL_PORT="$REPORT_PORT"
    [ -n "$UNIT_POLL_PORT" ] || UNIT_POLL_PORT="${PROD_PORT_HINT:-}"
    if [ "$DRY_RUN" = "1" ]; then
        _log "DRY_RUN: would systemctl stop $SU_UNIT, then poll unit state (is-active not running + MainPID=0 + port ${UNIT_POLL_PORT:-unknown} free) bounded by ${WAIT_S}s, escalating to systemctl kill"
        exit 0
    fi
    _log "unit-owned stop: systemctl stop $SU_UNIT (intentional stop — Restart= respawn suppressed; verifying UNIT STATE, not pids — b″)"
    SC_ERR="$(mktemp /tmp/.ensemble-stop-sc.XXXXXX)"
    # 2.2b (upgrade-resilience 2026-10-07) — bound the `systemctl stop`
    # (incident ④ culprit — the pre-flip freeze on this site is what
    # first surfaced the unbounded-wait family). Bounded at
    # STOP_SCRIPT_BUDGET_S (default 120s); on timeout: loud stderr +
    # fall through to the EXISTING bounded re-verify loop (the
    # `WAITED=0 … while … done` block right below) and the SIGKILL
    # escalation (`sc_manage kill`, which carries its own post-kill
    # re-verify loop) — that machinery already handles a still-running
    # unit. The daemon must never sit stopped forever: if everything
    # fails, the final `exit 1` after the post-kill re-verify beats an
    # infinite stall. DRY_RUN (the `would systemctl stop` branch above)
    # stays untouched.
    if _run_bounded "$STOP_SCRIPT_BUDGET_S" -- sc_manage_exec stop "$SU_UNIT" 2>"$SC_ERR"; then
        :  # success — fall through to the bounded re-verify loop below
    else
        ssbrc=$?
        SC_FIRST="$(head -n1 "$SC_ERR" 2>/dev/null)"
        rm -f "$SC_ERR"
        if [ "$ssbrc" = "124" ]; then
            printf 'stop-ensemble: WARN: systemctl stop %s TIMED OUT (budget=%ss); child SIGTERM->SIGKILL sent — falling through to the bounded re-verify loop (an undying unit will then escalate to kill + exit 1)\n' \
                "$SU_UNIT" "$STOP_SCRIPT_BUDGET_S" >&2
        else
            _log "systemctl stop $SU_UNIT FAILED (${SC_FIRST:-no stderr}) — NOT falling back to pid TERMs under a live unit (a respawn would false-succeed the stop; b″) — failing loud"
            exit 1
        fi
    fi
    rm -f "$SC_ERR"
    WAITED=0
    while [ "$WAITED" -lt "$WAIT_S" ]; do
        if _unit_stopped "$SU_UNIT" "$UNIT_POLL_PORT"; then
            _log "unit $SU_UNIT stopped (unit not running + MainPID=0${UNIT_POLL_PORT:+ + port $UNIT_POLL_PORT free})"
            _log "done — $INSTALL_DIR is stopped (unit path)"
            exit 0
        fi
        sleep 1
        WAITED=$((WAITED + 1))
    done
    _log "unit $SU_UNIT not confirmed stopped after ${WAIT_S}s — escalating: systemctl kill (SIGKILL to the unit's cgroup)"
    # The escalation's refusal must be VISIBLE (review cycle-2 fold-in): the
    # old shape discarded stderr (`2>/dev/null || true`), so a `sudo -n`
    # refusal ("a password is required", "interactive authentication
    # required") vanished and the operator saw only the downstream "STILL not
    # confirmed" line.  The rc is still NOT fatal here — the bounded re-verify
    # loop below owns the verdict (its exit 1 stays).
    SC_K_ERR="$(mktemp /tmp/.ensemble-stop-kill.XXXXXX 2>/dev/null)" || SC_K_ERR=""
    if ! sc_manage kill "$SU_UNIT" 2>"${SC_K_ERR:-/dev/null}"; then
        printf 'stop-ensemble: WARN: systemctl kill %s FAILED (%s) — the escalation did not reach systemd; the bounded re-verify below still decides\n' \
            "$SU_UNIT" "$(head -n1 "${SC_K_ERR:-/dev/null}" 2>/dev/null)" >&2
    fi
    [ -n "$SC_K_ERR" ] && rm -f "$SC_K_ERR" 2>/dev/null
    SC_K_ERR=""
    # re-verify after escalation: short bounded grace (cgroup teardown
    # post-SIGKILL is fast) — deliberately NOT another WAIT_S, so the
    # total window stays ~WAIT_S + UNIT_KILL_GRACE_S.
    WAITED=0
    while [ "$WAITED" -lt "$UNIT_KILL_GRACE_S" ]; do
        if _unit_stopped "$SU_UNIT" "$UNIT_POLL_PORT"; then
            _log "unit $SU_UNIT stopped after SIGKILL escalation"
            _log "done — $INSTALL_DIR is stopped (unit path)"
            exit 0
        fi
        sleep 1
        WAITED=$((WAITED + 1))
    done
    _log "unit $SU_UNIT STILL not confirmed stopped after systemctl kill — stop NOT confirmed; failing loud (caller aborts; its txn policy owns recovery)"
    exit 1
fi

# Collect + classify.
raw="$(_list_candidates)"
# ── C4 satellite carve-out — the AUTO rule's core leaves (plan.md:181; NC12).
# Under the pid-scoped shapes the supervision unit is not handed over, so
# lib.sh's carve predicate resolves the satellite's PartOf target the AUTO
# way: the cgroup leaf of at least one OTHER candidate that is itself owned
# (the unit we actually own pids in). This pre-pass runs ONLY when some raw
# candidate already sits in a satellite leaf — shape A (leaf list) OR shape
# B (the user-bus transient `ensemble-satellite-views@<self-env>.service`,
# `_supervision_satellite_leaf_candidate`; a shape-B pid qualifies by name
# alone and never needs the core leaves). The detection loop does one
# -r-guarded /proc/<pid>/cgroup read per raw candidate on Linux and ZERO
# unit-file reads when no candidate sits in a satellite leaf; the other
# candidates' ownership is probed with the carve disabled (_SAT_CARVE_SKIP=1
# — no recursion), and the unit-file verdict is cached per unit by lib.sh.
# Off Linux nothing is read at all.
_SAT_CORE_LEAVES=""
_SAT_CARVE_PRESENT=0
if [ "$(uname -s)" = "Linux" ]; then
    _sat_leaves="$(_supervision_satellite_leaves)"
    for pid in $raw; do
        _sat_leaf="$(_supervision_pid_cgroup_leaf "$pid" "${ENSEMBLE_SUPERVISION_PROC_ROOT:-/proc}" 2>/dev/null)" || _sat_leaf=""
        if [ -n "$_sat_leaf" ] && _supervision_satellite_leaf_candidate "$_sat_leaf" "$_sat_leaves"; then
            _SAT_CARVE_PRESENT=1
            break
        fi
    done
    if [ "$_SAT_CARVE_PRESENT" = 1 ]; then
        _SAT_CACHE=""
        for pid in $raw; do
            _sat_leaf="$(_supervision_pid_cgroup_leaf "$pid" "${ENSEMBLE_SUPERVISION_PROC_ROOT:-/proc}" 2>/dev/null)" || _sat_leaf=""
            [ -n "$_sat_leaf" ] || continue
            _supervision_satellite_leaf_candidate "$_sat_leaf" "$_sat_leaves" && continue
            _SAT_CARVE_SKIP=1 _classify "$pid" >/dev/null 2>&1 || continue
            case " $_SAT_CORE_LEAVES " in
                *" $_sat_leaf "*) ;;
                *) _SAT_CORE_LEAVES="$_SAT_CORE_LEAVES $_sat_leaf" ;;
            esac
        done
        # No log line on purpose: the operator-visible note is the per-pid
        # stderr line emitted by _classify when a pid is actually carved (or
        # refused); the pre-pass itself stays silent so an unrelated stop on
        # a host with a live satellite keeps its stdout byte-identical.
    fi
fi
owned_launchers=""
owned_rest=""
seen=""
for pid in $raw; do
    case " $seen " in *" $pid "*) continue ;; esac
    seen="$seen $pid"
    [ "$pid" = "$SELF_PID" ] && continue
    # MAJOR #3 (review round 2): the OLD blanket `$PPID` skip dropped the
    # DAEMON itself whenever the sweep was spawned BY the daemon (in-tree
    # executor) — the daemon was never classified, "no processes owned"
    # was declared, exit 0: the false-success family again. Classification
    # decides ownership, not ancestry: PPID is classified like any other
    # candidate (a plain executor shell classifies out; the daemon-as-PPID
    # is owned and must die). The executor-identity exclusion that remains
    # lives in _stop_pids with the never-exclude-the-TARGET guard.
    kind="$(_classify "$pid")" || continue
    case "$kind" in
        launcher-path|cwd-launcher) owned_launchers="$owned_launchers $pid" ;;
        *) owned_rest="$owned_rest $pid" ;;
    esac
done

_log "WAIT_S resolved to ${WAIT_S}s — ${WAIT_SOURCE}"

if [ -z "$(printf '%s' "$owned_launchers$owned_rest" | tr -d ' ')" ]; then
    _log "no processes owned by $INSTALL_DIR — nothing to stop"
    exit 0
fi

# SINGLE-TERM STOP (review M2): when launchers are present, TERM ONLY the
# launcher(s). The launcher trap (launcher.sh run_loop) forwards SIGTERM
# to its daemon child exactly once, waits bounded (CHILD_STOP_WAIT_S),
# and exits with the child's real exit code — uvicorn gets exactly ONE
# TERM and runs its full graceful lifespan teardown (manager.shutdown()).
# TERMs in this same pass as well would be the SECOND TERM from uvicorn's
# point of view → force_exit → teardown skipped → every stop of a healthy
# daemon becomes crash-equivalent. The daemon pids are therefore deferred
# to the straggler pass below, which runs only for what is STILL alive
# after the launcher(s) finished (launcher died without reaping, or plain
# no-launcher installs where owned_rest IS the daemon set).
STOP_SWEEP_REFUSED=0
if [ -n "$(printf '%s' "$owned_launchers" | tr -d ' ')" ]; then
    _log "launcher-owned stop: TERMinG launcher(s) ONLY (single TERM, forwarded to daemon):$owned_launchers"
    if ! _stop_pids $owned_launchers; then
        STOP_SWEEP_REFUSED=1
        _log "launcher stop sweep REFUSED (all candidates executor-identity-filtered) — the launcher was NOT signalled (MAJOR #3)"
    fi
fi

# Straggler / no-launcher pass — direct daemon TERM. Descendants of a
# launcher we just stopped were TERMed via the trap's forward (the
# launcher's bounded reap waits for its direct child; PyInstaller's
# bootloader waits for ITS child in turn, so the tree drains through
# the launcher). They get a short grace re-check here instead of an
# immediate second TERM; only what is STILL alive after that (launcher
# died without reaping → orphan) or was never under a launcher (plain
# install) gets the direct TERM→wait→KILL.
_descendants_of() {
    # $@ = root pids → prints all live descendants (recursive), one/line
    # Single ps snapshot (pid+ppid from the SAME line) so the two columns
    # can never misalign across separate ps calls.
    local roots="$*" out=" $* " changed=1 line pid ppid
    while [ "$changed" = "1" ]; do
        changed=0
        while read -r line; do
            pid="${line%% *}"; ppid="${line##* }"
            case " $out " in *" $ppid "*) ;; *) continue ;; esac
            case " $out " in *" $pid "*) continue ;; esac
            out="$out $pid "
            changed=1
        done < <(ps -axo pid=,ppid= 2>/dev/null | sed 's/  */ /g; s/^ //')
    done
    for pid in $out; do
        [ "$pid" = "$SELF_PID" ] && continue
        _alive "$pid" && printf '%s\n' "$pid"
    done
    return 0
}

if [ -n "$(printf '%s' "$owned_rest" | tr -d ' ')" ]; then
    LAUNCHER_DESC=""
    if [ -n "$(printf '%s' "$owned_launchers" | tr -d ' ')" ]; then
        LAUNCHER_DESC="$(_descendants_of $owned_launchers | tr '\n' ' ')"
    fi
    STRAGGLERS=""
    for pid in $owned_rest; do
        _alive "$pid" || continue
        case " $LAUNCHER_DESC " in
            *" $pid "*)
                if [ "$DRY_RUN" = "1" ]; then
                    _log "DRY_RUN: $pid (launcher descendant) would be grace-checked post-launcher — no second TERM while draining"
                    continue
                fi
                # was TERMed via the launcher's forward — brief grace
                # re-check before any second TERM (never double-TERM a
                # daemon still inside its graceful teardown)
                DRAINED=0
                for _ in 1 2 3; do
                    _alive "$pid" || { DRAINED=1; break; }
                    sleep 1
                done
                if [ "$DRAINED" = "1" ]; then
                    _log "$pid drained via launcher forward — no second TERM"
                    continue
                fi
                _log "$pid still alive after launcher stopped + grace (orphan) — direct TERM"
                ;;
        esac
        STRAGGLERS="$STRAGGLERS $pid"
    done
    if [ -n "$(printf '%s' "$STRAGGLERS" | tr -d ' ')" ]; then
        _log "stopping owned daemon process(es) directly (no live launcher):$STRAGGLERS"
        if ! _stop_pids $STRAGGLERS; then
            STOP_SWEEP_REFUSED=1
            _log "daemon stop sweep REFUSED (all candidates executor-identity-filtered) — the daemon was NOT signalled (MAJOR #3)"
        fi
    fi
fi

# MAJOR #3: an all-filtered sweep is a LOUD failure — the script must never
# exit 0 having signalled nothing while candidates existed.
if [ "${STOP_SWEEP_REFUSED:-0}" = "1" ]; then
    _log "done-REFUSED: $INSTALL_DIR stop DID NOT complete (every candidate was filtered as executor-identity) — exit 1; resolve the invocation shape (run the sweep OUT of the daemon's tree — the detached-executor lanes) and re-run"
    exit 1
fi
_log "done — $INSTALL_DIR is stopped"
exit 0
