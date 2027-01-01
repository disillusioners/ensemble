#!/bin/bash
# ============================================================================
# scripts/upgrade/status.sh — read-only status of a staged install (P2.1 T1/T3)
# ============================================================================
# Prints the resolved env triple (D-FA4.6), the journal (releases/state.json)
# state, the release inventory, lock state, and (when the daemon answers) the
# running version vs the current manifest's binary_version.
#
# USAGE:
#   bash scripts/upgrade/status.sh [demo|live|sandbox] [--verify]
#   TARGET=sandbox INSTALL_DIR=/tmp/ens-sbx PORT=8377 bash scripts/upgrade/status.sh
#
# --verify: integrity mode — verify the CURRENTLY POINTED release against its
# manifest (per-file sha256, D-FA4.4), the current symlink resolution, the
# no-.env invariant, and (if the daemon is up) the /livez version smoke
# (D2/ADR-027). Exit 0 clean; exit 1 naming the offending file(s) on mismatch.
#
# NEVER mutates anything (read-only — no lock, no journal write). Live target
# requires ENSEMBLE_UPGRADE_LIVE=1 else exit 78 (observation-only would be
# safe, but one rule for the whole suite is simpler to audit).
#
# EXIT CODES: 0 ok · 1 verification mismatch · 78 config refuse (unknown
# target / unresolved sandbox / unconfirmed live).
# ============================================================================

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_TAG="upgrade-status"

TARGET_ARG=""
VERIFY=0
for arg in "$@"; do
    case "$arg" in
        demo|live|sandbox) TARGET_ARG="$arg" ;;
        --verify) VERIFY=1 ;;
        -h|--help) sed -n '2,30p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "status: unknown flag '$arg' — usage: status.sh [demo|live|sandbox] [--verify]" >&2; exit 78 ;;
    esac
done

# shellcheck source=scripts/upgrade/lib.sh
. "$SCRIPT_DIR/lib.sh"

resolve_env "${TARGET_ARG:-${TARGET:-demo}}"
require_live_guard "$UP_TARGET"
echo_env_triple

# ── journal state ───────────────────────────────────────────────────────────
JOURNAL_PATH="$(journal_path)"
if [ -f "$JOURNAL_PATH" ]; then
    if J="$(journal_read)"; then
        _log "journal ($JOURNAL_PATH):"
        _logv "$J"
    else
        _warn "journal exists but is UNREADABLE/TORN — treat as halt-for-human (pipeline mutations will refuse)"
        VERIFY_RC_NOTE=1
    fi
else
    _log "journal: none at $JOURNAL_PATH (staged mode not initialized — run stage.sh)"
fi

# ── release inventory ───────────────────────────────────────────────────────
# Protocol/working artifacts under releases/ are listed SEPARATELY and
# labelled — they must not read as releases (Batch C doc item): the D5
# rollback.lock.d (plus its stale-break leftovers rollback.lock.d.stale.*)
# and stage.sh's .staging.* temp assemblies. NOTE: no *.torn artifacts
# exist — torn-write detection is content-based (see lib.sh journal_read).
REL_DIR="$INSTALL_DIR/releases"
if [ -d "$REL_DIR" ]; then
    _log "releases:"
    # .staging.* are dot-dirs — invisible to the plain */ glob; glob them
    # explicitly so they show up labelled (unmatched literal is filtered
    # by the -d check).
    for d in "$REL_DIR"/*/ "$REL_DIR"/.staging.*/; do
        [ -d "$d" ] || continue
        name="${d%/}"; name="${name##*/}"
        case "$name" in
            rollback.lock.d|rollback.lock.d.stale.*)
                printf '    %-24s [protocol artifact — pipeline lock, not a release]\n' "$name"
                continue
                ;;
            .staging.*)
                printf '    %-24s [protocol artifact — stage temp assembly, not a release]\n' "$name"
                continue
                ;;
        esac
        rb="$(manifest_field "$name" rollback_safe 2>/dev/null)"
        q=""; journal_is_quarantined "$name" 2>/dev/null && q=" [QUARANTINED]"
        printf '    %-24s rollback_safe=%s%s\n' "$name" "${rb:-?}" "$q"
    done | sort
else
    _log "releases: none (install dir not in staged mode)"
fi

# ── current symlink ─────────────────────────────────────────────────────────
if [ -L "$INSTALL_DIR/current" ]; then
    cur_target="$(readlink "$INSTALL_DIR/current")"
    _log "current -> $cur_target"
    if [ ! -d "$REL_DIR/${cur_target##*/}" ]; then
        _warn "current symlink DANGLING (target release missing — layout divergence, mutations frozen per D-FA5.3)"
    fi
else
    _log "current symlink: none"
fi

# ── lock state ──────────────────────────────────────────────────────────────
LOCK="$(lock_dir_path)"
if [ -d "$LOCK" ]; then
    _log "pipeline lock: HELD (owner=$(cat "$LOCK/owner" 2>/dev/null) run_id=$(cat "$LOCK/run_id" 2>/dev/null) heartbeat=$(cat "$LOCK/heartbeat" 2>/dev/null))"
else
    _log "pipeline lock: free"
fi

# ── running version smoke (informational in plain mode) ────────────────────
# Probe-outcome truthfulness (v0.33.9 item 3): the OLD
# `LIVEZ="$(_probe_once "/livez" "$PORT")"` ran the house classifier inside
# a $( ) SUBSHELL — _PROBE_STATUS/_PROBE_CODE/_PROBE_CURL_RC never reached
# this shell, so a TIMEOUT, a CONNECTION-REFUSED and an HTTP 503 all
# flattened into one ambiguous flat verdict below. Call the classifier
# DIRECTLY and read its published globals instead. The "answered" gate is
# `_probe_once`'s VERBATIM class list (green|busy-amnesty|boot-grace-
# suppressed) — a 503 never becomes "answered".
cur_name=""
[ -L "$INSTALL_DIR/current" ] && cur_name="$(readlink "$INSTALL_DIR/current")" && cur_name="${cur_name##*/}"
LIVEZ=""
_probe_once_classified "/livez" "$PORT" || true  # rc redundant with the globals
case "${_PROBE_STATUS:-}" in
    green|busy-amnesty|boot-grace-suppressed)
        [ -n "${_PROBE_BODY:-}" ] && LIVEZ="$_PROBE_BODY"
        ;;
esac
# Fix #2 (ENSEMBLE-32 repair lane; incident 2026-11-14 §5.1): the smoke's
# answer is only meaningful if the port-holder is THIS install's daemon
# (ensemble-vm: :9797 held by kubectl port-forward + monitor + code-server
# child while the daemon serves :9798). Plain mode: loud WARN (status is a
# read-only diagnostic). --verify mode: the mismatch HARDENS into a
# failure below (same posture as the version-smoke mismatch).
STATUS_ATTR_MISMATCH=""
if [ -n "$LIVEZ" ]; then
    __status_attr_rc=0
    _gate_serving_attribution "status smoke" || __status_attr_rc=$?
    case "$__status_attr_rc" in
        0) : ;;
        2)
            # ROW 20 (T7e): a TRANSIENT attribution deferral is NOT a verify
            # failure — it is "attribution deferred (transient)". The note is
            # informational and --verify must NOT fail on a transient.
            STATUS_ATTR_MISMATCH=""
            _warn "status: serving-process attribution DEFERRED (transient — budget expired) — the smoke answer below may be from an unattributed answerer; re-run --verify once the deferral window clears"
            ;;
        *)
            STATUS_ATTR_MISMATCH="${GATE_ATTRIBUTION_DETAIL:-unattributed answerer on :$PORT}"
            _warn "status: serving-process attribution MISMATCH — $STATUS_ATTR_MISMATCH (the answer below may be from the WRONG process)"
            ;;
    esac
    # The original `if !` consumer collapsed the transient `2` into the
    # mismatch branch; the explicit capture above keeps the two classes apart.

    running_ver="$(_json_field "$LIVEZ" version)"
    [ -n "$running_ver" ] || running_ver="(no version field)"
    _log "daemon :$PORT /livez version=$running_ver"
    if [ -n "$cur_name" ] && [ -f "$(manifest_path "$cur_name")" ]; then
        want_ver="$(manifest_field "$cur_name" binary_version 2>/dev/null)"
        if [ "$running_ver" = "$want_ver" ]; then
            _log "version smoke: OK ($running_ver == manifest binary_version)"
        else
            _warn "version smoke MISMATCH: running=$running_ver manifest=$want_ver (D2/ADR-027)"
        fi
    fi
else
    # STRUCTURED probe outcome (v0.33.9 item 3) — the failure state is
    # rendered DISTINCTLY; the flat ambiguous verdict is BANNED here (same
    # frozen contract as the python sibling: upgrade_tools.py). Outcome
    # CLASS must agree with the python surface; the seconds may differ
    # (this surface's budget is curl --max-time _PROBE_MAX_TIME_S).
    _livez_outcome=""
    case "${_PROBE_STATUS:-}" in
        green)
            # 2xx that answered with an unusable/empty body — still
            # "answered" (the daemon IS alive); the body is the defect.
            _livez_outcome="answered but the body was not valid JSON"
            ;;
        *)
            if [ -n "${_PROBE_CODE:-}" ] && [ "${_PROBE_CODE:-}" != "000" ]; then
                # an HTTP error LANDED (4xx/5xx, incl. the classifier's
                # transient 503) — the daemon IS answering, with that code
                _livez_outcome="answered with HTTP $_PROBE_CODE"
            else
                case "${_PROBE_CURL_RC:-}" in
                    7)  _livez_outcome="not reachable (connection refused)" ;;
                    28) _livez_outcome="did not answer in ${_PROBE_MAX_TIME_S:-5}s" ;;
                    *)  _livez_outcome="probe failed (curl rc ${_PROBE_CURL_RC:-unknown})" ;;
                esac
            fi
            ;;
    esac
    _log "daemon :$PORT /livez: $_livez_outcome"
fi

# ── --verify: hard integrity mode ───────────────────────────────────────────
if [ "$VERIFY" = "1" ]; then
    _log "verify: integrity check of the currently-pointed release (D-FA4.4)"
    rc=0
    if [ -z "$cur_name" ] || [ ! -L "$INSTALL_DIR/current" ]; then
        _warn "verify: no current symlink to verify against"
        rc=1
    elif verify_current_release; then
        _log "verify: integrity OK — release '$cur_name' matches its manifest (trio + launcher + config + trees)"
    else
        _warn "verify: integrity FAILED for release '$cur_name' (see MISMATCH lines above — the file is named there)"
        rc=1
    fi
    # version smoke hardens into a failure when the daemon IS answering
    if [ -n "$LIVEZ" ] && [ -n "$cur_name" ] && [ -f "$(manifest_path "$cur_name")" ]; then
        running_ver="$(_json_field "$LIVEZ" version)"
        want_ver="$(manifest_field "$cur_name" binary_version 2>/dev/null)"
        if [ -n "$running_ver" ] && [ "$running_ver" != "$want_ver" ]; then
            _warn "verify: version smoke MISMATCH is a verify failure (running=$running_ver manifest=$want_ver)"
            rc=1
        fi
    fi
    # Fix #2: an attribution mismatch hardens into a verify failure too —
    # "the supervised daemon answers" is part of integrity, not cosmetics
    # (the v0.30.3 commit validated the WRONG daemon's answers).
    if [ -n "$LIVEZ" ] && [ -n "$STATUS_ATTR_MISMATCH" ]; then
        _warn "verify: serving-process attribution MISMATCH is a verify failure ($STATUS_ATTR_MISMATCH)"
        rc=1
    fi
    if [ "${VERIFY_RC_NOTE:-0}" = "1" ]; then rc=1; fi
    if [ "$rc" = "0" ]; then
        _log "verify: PASS"
        exit 0
    fi
    _warn "verify: FAIL"
    exit 1
fi

# D2-6/SC4b (promote-preflight-hang phase 2): a breached or unreadable
# journal read is a DIAGNOSTIC failure — in plain (non---verify) mode too,
# status.sh exits 1 (never 78: a read-only tool never files itself as a
# pipeline refusal; never a journal mutation: the unlocked path cannot and
# must not write rows). The warn already went to stderr/the per-run log.
if [ "${VERIFY_RC_NOTE:-0}" = "1" ]; then
    exit 1
fi
exit 0
