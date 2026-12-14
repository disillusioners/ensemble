#!/bin/bash
# ============================================================================
# scripts/upgrade/restart.sh — intentional-restart executor payload
# (P2.2 T7 / phase2-plan D2 / architecture D-FA1.3)
# ============================================================================
# FIRED BY (in order of likelihood):
#   1. the post-turn callback (PRIMARY — daemon.tools drain fires this
#      daemonized at exact turn-end after system_restart armed the op);
#   2. manual / fallback invocation (daemon died between tool-return and
#      the callback — the journal pending_op is the durable authority and
#      this script completes it; boot sweep converges the rest, D-FA5.4).
#
# SEQUENCE:
#   0 preflight   resolve env (lib.sh) · live guard · journal + pending_op
#                validation (kind=restart, run_id match) · lock ADOPTION
#                (owner → this pid; run_id must match the armed op)
#   1 grace      bounded courtesy wait for turn-completion flush (the
#                primary trigger fires post-turn, so the default is short;
#                SINGLE-TERM's own graceful drain does the real work)
#   2 stop       scripts/stop-ensemble.sh (D6: SIGTERM-bounded, ownership-
#                scoped, NEVER a raw kill — SINGLE-TERM contract)
#   3 start      detached launcher re-exec (restart_via_launcher — the
#                launcher does NOT respawn on clean exit, so the executor's
#                detached re-exec is REQUIRED, not optional)
#   4 gate       /livez (LIVEZ_BUDGET_S) + /readyz (READYZ_BUDGET_S, NEW
#                for this lane — required when
#                ENSEMBLE_RESTART_GATE_REQUIRE_READY=1, default) + version
#                verify = IDENTITY assertion vs the CURRENT release
#                manifest binary_version (ADR-027; skipped with a warning
#                when no current manifest resolves). A ``restart_gate``
#                detail event (per-gate pass/fail + latency + budget) is
#                journaled ALONGSIDE the existing terminal in BOTH
#                directions (§3.3 rev-5 mapping — never a replacement
#                terminal).
#   5 journal    history 'restart' event · close the restart txn
#                (in_flight=null) · clear pending_restart + pending_op ·
#                lock release
#
# LOCK PROTOCOL (D-FA5.1 — the protocol is the contract): the tool acquired
# rollback.lock.d at ARM time (owner = the arming daemon's pid). This
# script ADOPTS it: the lock's run_id file must equal --run-id (external
# interference otherwise → refusal), then owner is rewritten to this pid so
# the ownership-guarded heartbeat/release work for the executor. If the
# lock is absent or mismatches, REFUSE (halt event; the pending_op remains
# for the boot sweep / operator).
#
# USAGE:
#   bash scripts/upgrade/restart.sh <demo|live|sandbox> --run-id <r-...> \
#        [--reason "<text>"] [--grace-s <n>]
#   (sandbox also needs INSTALL_DIR=<dir> PORT=<port> [POSTGRES_DB=<db>])
#   The target is REQUIRED (positional arg or TARGET env) — no silent
#   default; absent/invalid → exit 78 before anything else.
#
# EXIT CODES: 0 restarted + gated · 1 gate failed (markers still cleared —
# the launcher's own burst protection owns a crash-looping daemon) ·
# 78 refusal (env / journal / lock-adoption / live guard / stop-script
# sibling probe).
#
# NO raw kills anywhere in this script: the stop is ALWAYS
# stop-ensemble.sh (SINGLE-TERM ownership-scoped contract).
# ============================================================================

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_TAG="upgrade-restart"

TARGET_ARG=""
RUN_ID=""
REASON=""
GRACE_S=15
args=("$@")
i=0
while [ $i -lt ${#args[@]} ]; do
    arg="${args[$i]}"
    case "$arg" in
        demo|live|sandbox) TARGET_ARG="$arg" ;;
        --run-id)   i=$((i + 1)); RUN_ID="${args[$i]:-}" ;;
        --reason)   i=$((i + 1)); REASON="${args[$i]:-}" ;;
        --grace-s)  i=$((i + 1)); GRACE_S="${args[$i]:-}" ;;
        -h|--help)  sed -n '2,53p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;; # NIT-3 (P2.3): include the ==== closer (banner-parity)
        *) echo "restart: unknown flag '$arg' — see --help" >&2; exit 78 ;;
    esac
    i=$((i + 1))
done

# shellcheck source=scripts/upgrade/lib.sh
. "$SCRIPT_DIR/lib.sh"

# ═══════════════════ EXECUTOR SELF-JOURNAL (JX row contract) ════════════════
# Fix 2, shell half (incident r-20261213-080911-41ac): the executor used to
# journal NOTHING on its refusal paths — the pending_op-78 exit was SILENT,
# so the daemon had no executor-side fact to classify/close the arm with.
# EVERY exit from here on appends exactly ONE history row through the
# EXISTING locked shell house-writer (journal_history_append -> the python
# splice helper, the shell twin of the daemon's journal_history_append):
#
#   event="executor_exit"
#   detail="run_id=<RUN_ID> stage=<stage> rc=<int> source=restart_sh [reason=…]"
#
# APPEND-ONLY by construction: the helper's append-history op can only add a
# history row — it never mutates pending_op / in_flight and never takes or
# releases the arm. The helper's OWN live-install fence is the lock protocol:
# on a live install the write is granted only while rollback.lock.d is held
# by a live owner (the arming daemon, or this executor after adoption) — so
# the append never happens OUTSIDE a held lock. What that does NOT prove
# (M1, house gate): the fence only asserts that a holder EXISTS; the
# helper's own read-modify-write still races that holder's writes (no
# mutual exclusion between two writers that both see a live owner). The
# ordering invariants below are what keep the rows meaningful, not the
# fence. BEST-EFFORT: a journal that cannot be written (torn, missing,
# fence-refused, no interpreter) never masks the original rc, never hangs
# and never loops — it warns and the original exit code stands.
#
# ORDERING — THE JX ROW IS ALWAYS OLDER THAN THE AUTHORITATIVE TERMINAL
# (MAJOR review D1): `executor_exit` is a member of the daemon's
# `_TERMINAL_EVENTS` / `WAKE_TERMINAL_EVENTS`, and the wake reader
# (`upgrade_journal.wake_terminal_event_after`, ~:5299) returns the LATEST
# matching row. A JX row appended AFTER the authoritative terminal would
# therefore BECOME the wake outcome — every successful restart would render
# "executor exited (pre-mutation)" instead of "restarted (intentional)", and
# every FAILED restart would lose the operator recovery line (the sweep's
# escape-hatch gate keys on halt|restart_gate|stop_forced_kill). So the JX
# row is appended BEFORE the authoritative terminal on EVERY path that
# appends one — stop-fail, hand-back-fail, gate-fail (restart_gate+halt),
# success (restart_gate+restart) — while the lock is still held (the splice
# fence grants the write; lock_release removes the dir). On the remaining
# exits (pre-mutation refusals, signal deaths) the JX row IS the newest
# terminal, which is the correct "executor exited (pre-mutation)" rendering.
# Exactly once is enforced by _EXECUTOR_EXIT_JOURNALED (explicit calls set
# it; the trap then skips).
#
# EXIT-TRAP MECHANISM (deliberate): the trap covers every `exit` — including
# the ones taken INSIDE lib.sh helpers (resolve_env, require_live_guard_*,
# _budget_breach, _refuse, journal_fail_loud) that a call-site sprinkling of
# self-journal calls would miss. NO path of this script `exec`s the main
# shell (grep-pinned: the launcher re-exec inside restart_via_launcher runs
# in child processes), so the trap cannot be bypassed across exec.
#
# NOT journaled (documented decisions): the argparse exits (--help, unknown
# flag) and the missing-target refusal run BEFORE any env resolution — there
# is no journal path to resolve (INSTALL_DIR unset) and no run to report;
# resolve_env's own internal refusals before it assigns INSTALL_DIR are in
# the same class. RUN_ID absent (cannot happen after the argparse check) is
# likewise skipped rather than writing a row with no run identity.
_EXECUTOR_STAGE="argparse"
_EXECUTOR_EXIT_REASON=""
_EXECUTOR_EXIT_JOURNALED=0

# _executor_exit_journal <rc> — append the JX executor_exit row (once).
_executor_exit_journal() {
    local rc="$1" detail out
    [ "${_EXECUTOR_EXIT_JOURNALED:-0}" = "1" ] && return 0
    _EXECUTOR_EXIT_JOURNALED=1
    [ -n "${RUN_ID:-}" ] || return 0
    [ -n "${INSTALL_DIR:-}" ] || return 0
    detail="run_id=$RUN_ID stage=${_EXECUTOR_STAGE:-unknown} rc=$rc source=restart_sh"
    [ -n "${_EXECUTOR_EXIT_REASON:-}" ] && detail="$detail reason=$_EXECUTOR_EXIT_REASON"
    if ! out="$(journal_history_append executor_exit "$detail" 2>&1)"; then
        _warn "executor_exit self-journal FAILED (best-effort — original rc=$rc preserved): $out"
    fi
    return 0
}

# _executor_fail_loud <what> <rc> — the journal_fail_loud sibling that keeps
# the JX row OLDER than journal_fail_loud's halt terminal (D1): the JX write
# runs first (lock still held), then the lib.sh primitive appends its halt
# row and exits. Used at every `|| journal_fail_loud` site in this script.
_executor_fail_loud() {
    local what="$1" rc="${2:-1}"
    _executor_exit_journal "$rc"
    journal_fail_loud "$what" "$rc"
}

# ── _refuse SHADOW (review iter 2, item 1 — same class as D1) ───────────────
# lib.sh's `_refuse` appends a `refusal` WAKE-terminal row and exits 78. The
# reachable refusal sites on THIS script's paths live INSIDE lib.sh
# (supervision_preflight's classify→refuse arms + restart_via_launcher's
# supervision refusals), so a call-site edit is impossible: the only
# interception point is the function NAME. Capture the lib.sh body under a
# private name, then shadow `_refuse` with a wrapper that writes the JX row
# FIRST (same rc: `_refuse` exits 78 on BOTH arms — re-derived at
# lib.sh:12688-12705, which is a hard-coded literal `exit 78`, not
# parameterized) and delegates to the captured original. The exactly-once
# guard then makes the EXIT trap a no-op. Result: the wake resolves
# `refusal` / "refused (pre-mutation)" (as it did before the JX row existed),
# never `executor_exit`.
#
# The capture uses `declare -f` + a line-1 rename (no recursion, no
# duplication of lib.sh logic, byte-identical body). Restart-local only —
# promote/rollback keep the plain lib.sh `_refuse`.
if declare -f _refuse >/dev/null 2>&1; then
    eval "$(declare -f _refuse | sed '1s/^_refuse /_executor_refuse_lib /')"
    # CAPTURE ASSERTION (house-gate suggestion): the shadow's whole purpose is
    # "JX row, then the refusal row". If a future rename/refactor ever drops
    # the refusal append from the captured body, delegating would exit 78
    # WITHOUT the refusal terminal — so fail CLOSED and LOUDLY instead: the
    # delegate becomes a bare exit 78 (the JX row is already written by the
    # wrapper; no row is lost silently, no path falls through).
    if ! declare -f _executor_refuse_lib | grep -q 'journal_history_append'; then
        _warn "restart: the captured _refuse body no longer appends a journal row (lib.sh refactor?) — the refusal shadow FAILS CLOSED (JX row first, then exit 78; no refusal row)"
        _executor_refuse_lib() { exit 78; }
    fi
else
    # FAIL-CLOSED (final review): a refusal path must never fall through.
    # The fallback delegate EXITS 78 (the same rc `_refuse` uses on both arms)
    # after the JX row — a `return` here would let a caller continue past a
    # refusal (fail-open by construction). No refusal row is written on this
    # (unreachable-while-lib.sh-defines-_refuse) arm; the LOUD warn says so.
    _warn "restart: lib.sh _refuse not defined at source time — the refusal delegation is UNAVAILABLE; the shadow FAILS CLOSED (JX row first, then exit 78 — no refusal row is written)"
    _executor_refuse_lib() { exit 78; }
fi
_executor_refuse() {
    _executor_exit_journal 78
    _executor_refuse_lib "$@"
}
_refuse() {
    _executor_refuse "$@"
}

# ── journal_history_append SHADOW — the DUAL_FIGHT halt emitters ───────────
# (house-gate MAJOR, round 4: the LAST D1 inversion). lib.sh's
# supervision_dualfight_check appends `halt` and then a BARE `exit 78`
# DIRECTLY from lib.sh (lib.sh:10887 systemd arm; the launchd twins
# lib.sh:10740 and lib.sh:10753 in _df_launchd_check_b) — it does not go
# through `_refuse`, so the refusal shadow above cannot see it, and the EXIT
# trap would append the JX row AFTER the halt (wake => "executor exited
# (pre-mutation)", recovery line lost).
#
# The interception point is the APPEND itself. `supervision_dualfight_check`
# RETURNS 0 on the normal path, so the pre-write MUST be conditional on the
# fault: the wrapper writes the JX row (rc 78 — the bare exit's rc, the same
# on all three emitters) ONLY when the appended event is the DUAL_FIGHT halt
# (event == halt AND the detail starts with `supervision DUAL_FIGHT (`),
# then delegates. Every other append — including the JX writer's own
# `executor_exit` row — is delegated untouched, so a NORMAL restart emits no
# spurious JX row and the true exit rc is never suppressed. The pre-write
# fires while the pipeline lock is held (the check runs after adoption).
#
# Capture: `declare -f` + line-1 rename (byte-identical body, no recursion —
# the wrapper never calls itself for `executor_exit`). Absent symbol at
# capture time => the delegate exits 78 (fail-closed doctrine: a journal
# append we cannot perform must not let a refusal path continue).
if declare -f journal_history_append >/dev/null 2>&1; then
    eval "$(declare -f journal_history_append | sed '1s/^journal_history_append /_executor_journal_history_append_lib /')"
else
    _warn "restart: lib.sh journal_history_append not defined at source time — the JX/history writes are UNAVAILABLE; the shadow FAILS CLOSED (exit 78 on the first append)"
    _executor_journal_history_append_lib() { exit 78; }
fi
journal_history_append() {
    if [ "${1:-}" = "halt" ]; then
        case "${2:-}" in
            'supervision DUAL_FIGHT ('*)
                _EXECUTOR_EXIT_REASON="supervision DUAL_FIGHT (two masters) — pre-txn refusal"
                _executor_exit_journal 78
                ;;
        esac
    fi
    _executor_journal_history_append_lib "$@"
}

# The pre-adoption trap: nothing is held yet (no lock adoption before the
# preflight below), so this is journal-only.
_executor_exit_trap() {
    local rc=$?
    _executor_exit_journal "$rc"
}

# The post-adoption trap (installed after _trap_install_signal_handlers
# REPLACES the EXIT trap with _trap_safe_exit): journal FIRST (the splice
# fence wants the lock still held), then the lib.sh safe-exit body (lock
# release + watchdog hold + channel cleanup).
_executor_exit_trap_adopted() {
    local rc=$?
    _executor_exit_journal "$rc"
    _trap_safe_exit || true
}

trap '_executor_exit_trap' EXIT

# M6 (P2.2 fix pass 2026-08-23): the target must be EXPLICIT — the old
# silent ${TARGET:-demo} default let a no-arg invocation operate on the
# REAL demo install. Require the positional target arg or a TARGET env;
# absent → refusal 78 (resolve_env's own 78 handles invalid values).
UP_TARGET_SEL="${TARGET_ARG:-${TARGET:-}}"
if [ -z "$UP_TARGET_SEL" ]; then
    _warn "explicit target required — pass <demo|live|sandbox> as the first arg or set TARGET (no silent default)"
    exit 78
fi
resolve_env "$UP_TARGET_SEL"
require_live_guard_restart "$UP_TARGET"
echo_env_triple
# M2 (house gate): stage marker EARLY — the env is resolved from here on, so
# the refusal/exits between this line and the journal preflight (the python
# floor probe, the stop-sibling probe) journal as `stage=preflight`, not as
# the argparse stage they do not belong to.
_EXECUTOR_STAGE="preflight"

if [ -z "$RUN_ID" ]; then
    _warn "explicit --run-id required (the armed pending_op's run id)"
    exit 78
fi
case "$GRACE_S" in
    ''|*[!0-9]*) _warn "invalid --grace-s='$GRACE_S' (digits only)"; exit 78 ;;
esac
# Zero-pad normalisation FIRST (review iter 2, nit 3): `0007` used to hit the
# length guard as a 4-char value and clamp UP to 600 s. Strip the leading-zero
# run as a STRING (never `10#` arithmetic — a value wider than int64 would
# WRAP instead of clamping), then the D4 length guard, then the clamp.
_zpad="${GRACE_S%%[!0]*}"
[ -n "$_zpad" ] && GRACE_S="${GRACE_S#$_zpad}"
[ -z "$GRACE_S" ] && GRACE_S=0
# D4 companion (same defect class as the retry knobs): a digits-only value
# wider than int64 makes `-gt` itself error, leaving the clamp DISARMED and
# `sleep` running for years. Length guard first, then the existing clamp.
[ "${#GRACE_S}" -gt 3 ] && GRACE_S=600
[ "$GRACE_S" -gt 600 ] && GRACE_S=600

# 0-pre. python3 ≥ 3.7 floor probe (P2 / C-7 — mirrors promote.sh's
# preflight probe): the P2 call-site migration moved
# journal_history_append / journal_set_previous onto the splice helper
# (python3 stdlib); the halt events in the lock-adoption checks below
# are splice writes, so a working interpreter is required BEFORE the
# first journal write. Fail-closed: missing / below-floor python3 →
# _warn + exit 78 (the same refusal code the helper itself returns).
# The lock is not adopted yet at this point — the release stays as a
# defensive no-op for pattern parity with promote.sh.
if ! _splice_python_floor_probe; then
    _warn "python3 ≥ 3.7 unavailable on PATH — refusing restart (journal splice helper requires it)"
    lock_release 2>/dev/null || true
    exit 78
fi

# ── Stop-script sibling probe (W2, 2026-11-11; H1 tidier round 3) ───────────
# The ONE implementation lives in lib.sh (_upgrade_stop_script_sibling_usable,
# sourced above): the SIBLING one level up of the CALLING script's dir — the
# W4 single source of truth (the old $(pwd)/scripts fallback is DELETED; it
# was dead in the install layout and masked a missing sibling with rc=127).
# Refuses BEFORE any mutation (no lock adopted, no txn opened, no stop). The
# exec-bit requirement is conservative hardening (every consumer invokes
# `bash stop-ensemble.sh`).
if ! _upgrade_stop_script_sibling_usable "${BASH_SOURCE[0]}"; then
    _warn "stop-script sibling not usable at ${_UPGRADE_STOP_SCRIPT_SIBLING:-<unresolved>} (must exist AND carry the exec bit — conservative hardening: every consumer invokes 'bash stop-ensemble.sh') — refusing BEFORE any lock/txn/stop (the stop step would abort rc=127: bash: No such file or directory)"
    exit 78
fi

# ═══════════════════════════ 0. PREFLIGHT ══════════════════════════════════
_log "preflight: env triple · journal · pending_op run_id=$RUN_ID · lock adoption"
_EXECUTOR_STAGE="preflight"

if ! journal_init; then
    _EXECUTOR_EXIT_REASON="cannot initialize journal at $(journal_path)"
    _warn "cannot initialize journal at $(journal_path)"
    exit 78
fi
if ! J="$(journal_read)"; then
    _EXECUTOR_EXIT_REASON="journal unreadable/TORN — halt-for-human"
    _warn "journal unreadable/TORN — halt-for-human (repair before any pipeline action)"
    exit 78
fi

# pending_op must exist, be kind=restart, and match the run id.
#
# ANCHORED READ (the 2026-12-13 poison-row fix): _json_sub_quoted matches the
# key ONLY as a direct member of the ROOT object (depth 1, outside strings),
# so a `pending_op` token embedded in a history detail STRING can never
# hijack the anchor. The naive _json_sub anchored inside the live journal's
# sweep-detail string (byte 3395, ahead of the real top-level key at byte
# 56354), read "absent", and refused a VALID armed restart with exit 78.
#
# BOUNDED RETRY (defense-in-depth for GENUINE ordering hazards — e.g. an
# identity-stamper rewrite window between the arm write and this read): an
# absent/null pending_op is re-read POP_RETRY_ATTEMPTS times, spaced
# POP_RETRY_DELAY_S apart, BEFORE the refusal. Bounded — never infinite —
# and it does NOT mask a genuinely unarmed journal: the final attempt still
# exits 78 with the WARN (and now journals the executor_exit row). The
# delay knob and the journal read are both overridable, so the race is
# pinned deterministically by tests (RESTART_POP_RETRY_DELAY_S=0 + a
# JOURNAL_READ_HELPER stub answering the unarmed doc for the first k
# reads) — no sleep-as-logic.
POP_RETRY_ATTEMPTS="${RESTART_POP_RETRY_ATTEMPTS:-5}"
POP_RETRY_DELAY_S="${RESTART_POP_RETRY_DELAY_S:-2.5}"
# D4 (review minor): CLAMP both knobs. A digits-only value wider than int64
# makes `[ -ge ]` itself error ("integer expression expected") — the bound
# then never trips and the loop runs forever; a huge delay sleeps for years.
# The zero-pad normalisation comes FIRST (review iter 2, nit 3: `0005` used to
# clamp UP to 10), as a STRING — `10#` arithmetic would WRAP an oversized
# value instead of clamping it. Then the length guard (which makes the numeric
# comparison safe), then the clamp mirroring the GRACE_S pattern.
case "$POP_RETRY_ATTEMPTS" in ''|*[!0-9]*|0) POP_RETRY_ATTEMPTS=5 ;; esac
_zpad="${POP_RETRY_ATTEMPTS%%[!0]*}"
[ -n "$_zpad" ] && POP_RETRY_ATTEMPTS="${POP_RETRY_ATTEMPTS#$_zpad}"
[ -z "$POP_RETRY_ATTEMPTS" ] && POP_RETRY_ATTEMPTS=5
[ "${#POP_RETRY_ATTEMPTS}" -gt 2 ] && POP_RETRY_ATTEMPTS=10
[ "$POP_RETRY_ATTEMPTS" -gt 10 ] && POP_RETRY_ATTEMPTS=10
case "$POP_RETRY_DELAY_S" in ''|*[!0-9.]*|*.*.*|.) POP_RETRY_DELAY_S=2.5 ;; esac
_zpad="${POP_RETRY_DELAY_S%%[!0]*}"
[ -n "$_zpad" ] && POP_RETRY_DELAY_S="${POP_RETRY_DELAY_S#$_zpad}"
[ -z "$POP_RETRY_DELAY_S" ] && POP_RETRY_DELAY_S=0
[ "${#POP_RETRY_DELAY_S}" -gt 6 ] && POP_RETRY_DELAY_S=30
# M8 (house gate): the awk compare below FAILS OPEN when awk is absent (a
# missing tool makes the `if` false => no clamp => a 6-digit delay sleeps for
# days). Close the unbounded case with an awk-FREE pre-clamp on the INTEGER
# part (digits-only, length <= 6, so `[ -gt ]` is int64-safe); the awk leg
# then only refines the fractional edge (e.g. 30.5).
_dint="${POP_RETRY_DELAY_S%%.*}"
[ -n "$_dint" ] && [ "$_dint" -gt 30 ] && POP_RETRY_DELAY_S=30
if awk -v d="$POP_RETRY_DELAY_S" 'BEGIN{exit !(d > 30)}' 2>/dev/null; then
    POP_RETRY_DELAY_S=30
fi
# _retry_sleep <seconds> — the injectable delay seam (tests set 0).
_retry_sleep() { sleep "$1" 2>/dev/null || true; }

_pop_attempt=0
POP=""
while :; do
    _pop_attempt=$((_pop_attempt + 1))
    POP="$(_json_sub_quoted "$J" '"pending_op":')"
    if [ -n "$POP" ] && [ "$POP" != "null" ]; then
        break
    fi
    if [ "$_pop_attempt" -ge "$POP_RETRY_ATTEMPTS" ]; then
        _EXECUTOR_EXIT_REASON="no pending_op in the journal — nothing armed after $_pop_attempt attempt(s)"
        _warn "no pending_op in the journal — nothing armed (checked $_pop_attempt time(s) across the bounded retry window; run stage/arm via system_restart or check the run id)"
        exit 78
    fi
    _log "pending_op absent/null on read attempt ${_pop_attempt}/${POP_RETRY_ATTEMPTS} — re-reading the journal in ${POP_RETRY_DELAY_S}s (bounded arm-write race window)"
    _retry_sleep "$POP_RETRY_DELAY_S"
    if ! _pop_reread="$(journal_read)"; then
        _warn "journal re-read FAILED during the pending_op retry (attempt ${_pop_attempt}/${POP_RETRY_ATTEMPTS}) — keeping the last readable document"
    else
        J="$_pop_reread"
    fi
done
POP_KIND="$(_json_field "$POP" kind)"
POP_RUN="$(_json_field "$POP" run_id)"
if [ "$POP_KIND" != "restart" ]; then
    _EXECUTOR_EXIT_REASON="pending_op kind=$POP_KIND is not a restart"
    _warn "pending_op kind=$POP_KIND is not a restart — refusing (this script completes restart ops only)"
    exit 78
fi
if [ "$POP_RUN" != "$RUN_ID" ]; then
    _EXECUTOR_EXIT_REASON="pending_op run_id=$POP_RUN does not match --run-id $RUN_ID"
    _warn "pending_op run_id=$POP_RUN does not match --run-id $RUN_ID — refusing (external interference?)"
    exit 78
fi

# The restart txn must be open (kind=restart). ANCHORED read — same fix.
INF="$(_json_sub_quoted "$J" '"in_flight":')"
INF_KIND="$(_json_field "$INF" kind)"
if [ "$INF_KIND" != "restart" ]; then
    _EXECUTOR_EXIT_REASON="journal in_flight kind='${INF_KIND:-none}' is not a restart txn"
    _warn "journal in_flight kind='${INF_KIND:-none}' is not a restart txn — refusing (state divergence; inspect $(journal_path))"
    exit 78
fi

# ── Lock ADOPTION (D-FA5.1; see header) ─────────────────────────────────────
LOCK="$(lock_dir_path)"
if [ ! -d "$LOCK" ]; then
    _EXECUTOR_EXIT_REASON="pipeline lock MISSING at adoption"
    _executor_exit_journal 78
    journal_history_append halt "restart executor run_id=$RUN_ID: pipeline lock MISSING at adoption — refusing (manual cleanup?); pending_op left for boot sweep"
    _warn "pipeline lock missing at adoption — refusing; pending_op left in place"
    exit 78
fi
LOCK_RUN="$(cat "$LOCK/run_id" 2>/dev/null)"
if [ "$LOCK_RUN" != "$RUN_ID" ]; then
    _EXECUTOR_EXIT_REASON="lock run_id='${LOCK_RUN:-?}' mismatch at adoption"
    _executor_exit_journal 78
    journal_history_append halt "restart executor run_id=$RUN_ID: lock run_id='${LOCK_RUN:-?}' mismatch — refusing (another owner?); pending_op left for boot sweep"
    _warn "lock run_id='${LOCK_RUN:-?}' ≠ --run-id $RUN_ID — refusing"
    exit 78
fi
printf '%s\n' "$$" > "$LOCK/owner" 2>/dev/null || {
    _EXECUTOR_EXIT_REASON="lock adoption failed (cannot write owner)"
    _warn "lock adoption failed (cannot write owner) — refusing"
    exit 78
}
lock_heartbeat
_log "pipeline lock adopted (run_id=$RUN_ID, owner pid $$)"

# D-FA5.1 safety net: every failure path AFTER adoption (stop failure exit 1,
# journal_fail_loud exits) must not leave the adopted lock dangling. Signal
# trap discipline (component 2 of r-20260928-005506-f82e): the helper
# installs TERM/HUP/INT handlers that journal a halt event and release
# the lock idempotently (no double-release — see _trap_safe_exit), and
# also swaps the EXIT trap to the safe variant. lock_release is still a
# silent no-op when the dir is already gone (normal paths release
# deliberately before exit), so the deliberate releases below stay
# quiet either way.
_trap_install_signal_handlers "restart:adopt"
# The helper above REPLACED the EXIT trap with _trap_safe_exit; re-install
# the self-journaling wrapper so exits from here on still carry the
# executor_exit row (journal first — the splice fence wants the lock held —
# then the lib.sh safe-exit body).
trap '_executor_exit_trap_adopted' EXIT
_EXECUTOR_STAGE="adopt"

# D2 (review minor): SIGNAL deaths get a JX row too. The shared
# `_signal_handler` journals its halt, sets _LOCK_RELEASED, releases the
# lock and exits — so the EXIT trap's write would be fence-refused (the
# lock is gone). A restart-LOCAL hook writes the JX row FIRST (lock still
# held), then delegates to the unchanged lib.sh handler: halt stays the
# newest terminal (the handler's halt append follows), the lock/lock-release
# ordering is untouched, and lib.sh's generic semantics for promote/rollback
# are unchanged (this is a per-script trap override, exactly like the EXIT
# wrapper above).
_executor_signal_hook() {
    local sig="$1" rc=143
    case "$sig" in
        HUP) rc=129 ;;
        INT) rc=130 ;;
        *)   sig=TERM; rc=143 ;;
    esac
    _executor_exit_journal "$rc"
    _signal_handler "$sig"
}
trap '_executor_signal_hook TERM' TERM
trap '_executor_signal_hook HUP'  HUP
trap '_executor_signal_hook INT'  INT

# Supervision preflight (ownership-mode P1, 2026-09-29): classify + ONE
# machine-readable ENSEMBLE_SUPERVISION_RESULT line + explicit-unit
# exit-78 refusal + the §6 DUAL_FIGHT fault check. The restart txn was
# armed by the tool earlier — this executor COMPLETES it — so "pre-txn"
# here means pre-mutation (before the grace/stop/start phases below).
supervision_preflight

# Re-stamp the txn owner to the executor (advisory identity in the journal).
INF_TARGET="$(_json_field "$INF" target)"
case "$INF_TARGET" in ""|null) INF_TARGET_JSON="null" ;; *) INF_TARGET_JSON="\"$INF_TARGET\"" ;; esac
journal_update "in_flight" \
    "{\"kind\":\"restart\",\"target\":$INF_TARGET_JSON,\"started_at\":\"$(_json_field "$INF" started_at)\",\"flipped\":false,\"owner_pid\":$$,\"run_id\":\"$RUN_ID\"}" \
    || _warn "could not re-stamp in_flight owner_pid (continuing — advisory field)"
# P1 §5: stamp supervision additively on the adopted txn (advisory — a
# stamp failure never aborts the restart).
journal_mark_supervision || _warn "supervision txn stamp failed (advisory — continuing)"

# ═══════════════════════════ 1. GRACE WAIT ══════════════════════════════════
# D2 containment (c) / AC-D2-5 / the P-5 blind pin: the hand-back's version
# FAST-FAIL was INACTIVE on the restart path — PROMOTE_EXPECTED_VERSION was
# never set here, so the serving conjunct degraded to "2xx, no version
# comparison" and a WRONG-VERSION daemon was accepted as SUCCESS (the same
# defect the rollback path carried). The expected version is the CURRENT
# release's manifest binary_version (ADR-027 — a restart does not change the
# release; the gate below compares against the SAME source).
#
# It is resolved HERE — BEFORE the stop — because after the stop the
# `current` symlink is still the same release (the restart never flips),
# but resolving it up-front keeps the value available to the hand-back even
# if the symlink is unreadable at that moment.
if [ -L "$INSTALL_DIR/current" ]; then
    _RESTART_CUR_NAME="$(readlink "$INSTALL_DIR/current")"
    _RESTART_CUR_NAME="${_RESTART_CUR_NAME##*/}"
    _RESTART_WANT_VER="$(manifest_field "$_RESTART_CUR_NAME" binary_version 2>/dev/null)"
    if [ -n "$_RESTART_WANT_VER" ]; then
        PROMOTE_EXPECTED_VERSION="$_RESTART_WANT_VER"
        _log "restart: the hand-back version fast-fail is ARMED (expected=$PROMOTE_EXPECTED_VERSION) — a wrong-version daemon can no longer be accepted as success"
    else
        PROMOTE_EXPECTED_VERSION=""
        _warn "restart: no binary_version in the current release $_RESTART_CUR_NAME manifest — the hand-back version fast-fail stays INACTIVE (degraded-but-known); the gate's version comparison remains the defence"
    fi
else
    PROMOTE_EXPECTED_VERSION=""
    _warn "restart: no current symlink — the hand-back version fast-fail stays INACTIVE (degraded-but-known); the gate's version comparison remains the defence"
fi

# The PRIMARY trigger (post-turn callback) fires this script at exact
# turn-end — the turn's final DB writes may still be flushing, and
# SINGLE-TERM's graceful drain (up to CHILD_STOP_WAIT_S) gives them their
# window. The grace sleep is a courtesy head-start only (bounded 0..600).
_EXECUTOR_STAGE="grace"
if [ "$GRACE_S" -gt 0 ]; then
    lock_heartbeat
    _log "grace wait ${GRACE_S}s (turn-completion flush courtesy)"
    sleep "$GRACE_S"
fi
lock_heartbeat

# ═══════════════════════════ 2. STOP (D6 — SINGLE-TERM) ════════════════════
_EXECUTOR_STAGE="stop"
if ! stop_via_stop_script; then
    _EXECUTOR_EXIT_REASON="stop-ensemble.sh FAILED — daemon state unknown; txn left open"
    # D1: the JX row precedes the authoritative `halt` terminal (the wake
    # reader returns the LATEST terminal row — halt must win).
    _executor_exit_journal 1
    journal_history_append halt "restart run_id=$RUN_ID: stop FAILED — daemon state unknown; txn left open for boot-sweep convergence"
    _warn "stop-ensemble.sh FAILED — daemon state unknown; txn left open (boot sweep owns convergence)"
    exit 1
fi

# ═══════════════════════════ 3. START (detached launcher) ══════════════════
_EXECUTOR_STAGE="start"
lock_heartbeat
# P3: supervision-aware hand-back — the P1 classification (consumed from
# the stop-site globals, never re-derived here) selects the mode. A
# unit-path hand-back failure returns nonzero (NO nohup fallback —
# Amendment #1): halt + leave the txn open for boot-sweep convergence,
# mirroring the stop-failure arm above (never a false success).
if ! restart_via_launcher; then
    # Fix #4 (ENSEMBLE-32 repair lane; incident §5.2): the halt detail
    # carries the CAPTURED hand-back error — read through
    # _handback_last_error_text (MAJOR #1: resolver-branch diagnosis is
    # out-of-band in HANDBACK_ERROR_FILE; the bare variable read degraded
    # to "none captured" because the resolver runs inside $()).
    HB_ERR="$(_handback_last_error_text)"
    # D6-(iv) / AC-D6-6 (2026-11-19): the VERIFIER-PATH reason rides its
    # OWN channel (HB_ERR stays the launchd resolver's diagnosis — the
    # systemd path never writes it, C-9); the halt row takes it when the
    # launchd channel is empty ⇒ never "none captured" on the systemd path.
    HB_VERIFY_REASON="$(_handback_verify_reason_text)"
    # Warning #1 (review round 3): consume-then-clear — see promote.sh;
    # $$-keyed file, rm-after-read, never a cross-pid delete.
    rm -f "${HANDBACK_ERROR_FILE:-}" 2>/dev/null || true
    rm -f "${HANDBACK_VERIFY_REASON_FILE:-}" 2>/dev/null || true
    # hbk-err inode-churn fix (2026-11-22): the ELAPSED channel had no rm in
    # any ceremony script — same consume-then-clear discipline (the name
    # embeds this process id).
    rm -f "${HANDBACK_VERIFY_ELAPSED_FILE:-}" 2>/dev/null || true
    HB_ERR="${HB_ERR:-$HB_VERIFY_REASON}"
    _EXECUTOR_EXIT_REASON="unit hand-back FAILED — daemon down; txn left open (hand-back error: ${HB_ERR:-none captured})"
    # D1: JX before the authoritative `halt` terminal (see the stop arm).
    _executor_exit_journal 1
    journal_history_append halt "restart run_id=$RUN_ID: unit hand-back FAILED — daemon down; txn left open for boot-sweep convergence (no nohup fallback — Amendment #1; hand-back error: ${HB_ERR:-none captured})"
    _warn "unit hand-back FAILED — txn left open (boot sweep owns convergence)"
    exit 1
fi

# ═══════════════ 4. GATE (/livez + /readyz + version identity) ═══════════════
_EXECUTOR_STAGE="gate"
# agent-restart §4(f) rev-5: /livez (LIVEZ_BUDGET_S) always gates; /readyz
# (READYZ_BUDGET_S) is NEW for this lane — REQUIRED when
# ENSEMBLE_RESTART_GATE_REQUIRE_READY=1 (default), report-only at 0. Per-gate
# results (pass/fail, latency, budget) accumulate into GATE_DETAIL and are
# journaled in the ``restart_gate`` detail event written ALONGSIDE the
# existing terminal in BOTH directions (§3.3 — classification record, never
# a replacement terminal; append-order: restart_gate BEFORE the terminal so
# the kind-aware wake reader reports the terminal, not the detail event).
GATE_FAIL=""
GATE_DETAIL=""
_gate_latency() {
    # awk guarded (hygiene fold): a missing/failed awk renders 'n/a'
    # instead of an empty latency fragment.
    awk -v a="$1" -v b="$2" 'BEGIN{printf "%.1f", (b-a)}' 2>/dev/null || printf 'n/a'
}

LZ_T0="$(_now_epoch)"
if LIVEZ_JSON="$(gate_livez)"; then
    GATE_DETAIL="livez=pass latency=$(_gate_latency "$LZ_T0" "$(_now_epoch)")s budget=${LIVEZ_BUDGET_S}s"
    _log "livez OK:"; _logv "$LIVEZ_JSON"
else
    GATE_DETAIL="livez=FAIL latency=$(_gate_latency "$LZ_T0" "$(_now_epoch)")s budget=${LIVEZ_BUDGET_S}s"
    GATE_FAIL="/livez unreachable >${LIVEZ_BUDGET_S}s"
fi

if [ -z "$GATE_FAIL" ]; then
    RZ_T0="$(_now_epoch)"
    if READYZ_JSON="$(gate_readyz)"; then
        GATE_DETAIL="$GATE_DETAIL readyz=pass latency=$(_gate_latency "$RZ_T0" "$(_now_epoch)")s budget=${READYZ_BUDGET_S}s"
        _log "readyz OK:"; _logv "$READYZ_JSON"
    else
        GATE_DETAIL="$GATE_DETAIL readyz=FAIL latency=$(_gate_latency "$RZ_T0" "$(_now_epoch)")s budget=${READYZ_BUDGET_S}s"
        if [ "${ENSEMBLE_RESTART_GATE_REQUIRE_READY:-1}" = "1" ]; then
            GATE_FAIL="/readyz unreachable >${READYZ_BUDGET_S}s (ENSEMBLE_RESTART_GATE_REQUIRE_READY=1)"
        else
            _warn "readyz unreachable — REPORT-ONLY (ENSEMBLE_RESTART_GATE_REQUIRE_READY=0); continuing"
        fi
    fi
else
    # livez already failed — the daemon is down; a budgeted readyz probe
    # would burn its window for a foregone conclusion. ONE-SHOT probe so
    # the detail channel still records the per-gate result (§5.3).
    if READYZ_ONCE="$(_probe_once "/readyz" "$PORT" >/dev/null)"; then
        GATE_DETAIL="$GATE_DETAIL readyz=pass(one-shot)"
    else
        GATE_DETAIL="$GATE_DETAIL readyz=FAIL(one-shot; livez failed first)"
    fi
fi

# Version verify = IDENTITY assertion (agent-restart §3.3: same binary, no
# version swap). Source of the expected version: the CURRENT release
# manifest binary_version (ADR-027 — runtime truth). A restart does not
# change the release; no resolvable current manifest → warn + skip
# (degraded-but-known, ADR-033 posture).
if [ -z "$GATE_FAIL" ] && [ -L "$INSTALL_DIR/current" ]; then
    CUR_NAME="$(readlink "$INSTALL_DIR/current")"
    CUR_NAME="${CUR_NAME##*/}"
    WANT_VER="$(manifest_field "$CUR_NAME" binary_version 2>/dev/null)"
    if [ -n "$WANT_VER" ]; then
        if gate_version "$WANT_VER"; then
            GATE_DETAIL="$GATE_DETAIL version=identity-ok ver=$WANT_VER source=current-release-manifest"
        else
            GATE_FAIL="version verify mismatch (expected $WANT_VER)"
            GATE_DETAIL="$GATE_DETAIL version=IDENTITY-MISMATCH expected=$WANT_VER source=current-release-manifest"
        fi
    else
        _warn "no binary_version in current release $CUR_NAME manifest — skipping version verify (degraded)"
        GATE_DETAIL="$GATE_DETAIL version=skipped-no-manifest source=current-release-manifest"
    fi
else
    GATE_DETAIL="$GATE_DETAIL version=skipped-no-current-symlink"
fi

# ═══════════════════════════ 5. JOURNAL FINALIZE ═══════════════════════════
# Single convergence: the restart ACTION completed either way; a gate
# failure is journaled as halt and the markers clear (the launcher's burst
# budget owns a crash-looping daemon — restart-under-burst-abort refusal in
# the tool prevents masking it for FUTURE restarts).
if [ -n "$GATE_FAIL" ]; then
    journal_close_txn                     || _executor_fail_loud "restart halt: close_txn" 78
    journal_update "pending_op" "null"    || _executor_fail_loud "restart halt: clear pending_op" 78
    journal_update "pending_restart" "null" || _executor_fail_loud "restart halt: clear pending_restart" 78
    # D1: the JX row precedes BOTH authoritative terminal rows below (the
    # wake reader returns the LATEST terminal — `halt` must win, and the
    # sweep's escape-hatch gate keys on halt|restart_gate|stop_forced_kill).
    _EXECUTOR_EXIT_REASON="RESTART GATE FAILED: $GATE_FAIL"
    _EXECUTOR_STAGE="finalize"
    _executor_exit_journal 1
    # agent-restart §3.3 rev-5 mapping: ``restart_gate`` is the
    # classification/detail record written ALONGSIDE the authoritative
    # ``halt`` terminal — APPENDED BEFORE it (N-1 append-order: the
    # kind-aware wake reader returns the LATEST match, so the terminal,
    # not the detail event, is the reported outcome).
    journal_history_append restart_gate "restart run_id=$RUN_ID gate FAILED ($GATE_FAIL); per-gate: $GATE_DETAIL; expected-live-version source=current-release-manifest; outcome-mapping: halt⇒halted" \
                                             || true
    journal_history_append halt "intentional restart run_id=$RUN_ID completed but GATE FAILED ($GATE_FAIL) — daemon may be down/flapping; launcher burst budget owns recovery" \
                                             || true
    _warn "RESTART GATE FAILED: $GATE_FAIL — markers cleared; launcher burst budget owns recovery"
    lock_release
    exit 1
fi

_EXECUTOR_STAGE="finalize"
journal_close_txn                       || _executor_fail_loud "restart: close_txn"
journal_update "pending_op" "null"      || _executor_fail_loud "restart: clear pending_op"
journal_update "pending_restart" "null" || _executor_fail_loud "restart: clear pending_restart"
# D1: JX before BOTH authoritative terminal rows (restart_gate, restart).
_executor_exit_journal 0
# Success direction: ``restart_gate`` BEFORE the ``restart`` terminal (N-1
# append-order — the wake reader reports ``restart`` ⇒ outcome=applied).
journal_history_append restart_gate "restart run_id=$RUN_ID gate PASSED; per-gate: $GATE_DETAIL; live-version=identity (same binary); outcome-mapping: restart⇒applied" \
                                          || true
journal_history_append restart "intentional restart run_id=$RUN_ID complete (reason: ${REASON:-<none>}; SINGLE-TERM + launcher re-exec + /livez+/readyz gate green)" \
                                          || true
_log "RESTART COMPLETE: run_id=$RUN_ID — serving on :$PORT"
lock_release
exit 0
