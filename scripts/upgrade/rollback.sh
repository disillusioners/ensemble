#!/bin/bash
# ============================================================================
# scripts/upgrade/rollback.sh — manual rollback to a staged release (P2.1 T6)
# ============================================================================
# Manual, explicit rollback: lock → manifest gate on the target → stop →
# launcher swap from the target release → repoint current → restart →
# short re-gate → journal event → lock release.
#
# DIRECTION-AWARE (promote-rollback-accounting, Emperor 2026-12-25: "First,
# fix problem on the rollback count of promote. Also increase rollback limit
# to 12 per 24h"). The vehicle flips `current` to whatever --to names, and
# on this host it is the ONLY working live flip lane — so it has carried
# FORWARD flips too (three of them exhausted the old 3/24h cap on
# 2026-12-25 because every flip was journaled `rollback` and counted). The
# direction is now derived from the two release identifiers (target vs the
# displaced on-disk `current`, lib.sh _release_direction) and the journal
# row follows it:
#   forward  → event `promote`  — a forward flip is NOT a rollback: the 24h
#              count does NOT move (read-only), no cap halt, no cooldown.
#   backward → event `rollback` — a TRUE rollback, COUNTED toward the
#              ROLLBACK_CAP_24H/24h cap (ADR-005; 12 since 2026-12-25).
#   unknown  → the backward path, counted (conservative): a non-release-
#              shaped version, no `current` symlink, or target == displaced.
# BOTH rows carry a PROVENANCE block (lib.sh _provenance_build: user/uid/
# sudo/invocation/unit/tty, the verbatim argv, the release identity
# receipts) through the journal splice helper's additive extra-fields door.
# A flip whose REQUIRED provenance (uid/argv/ts) cannot be captured is
# REFUSED before any stop (exit 78) — no provenance, no flip.
#
# Target selection: the journal's `previous` by default; an explicit version
# via --to <ver> (or VERSION=<ver>). A QUARANTINED target requires --force
# and prints a warning (the quarantine exists because that version already
# failed a gate).
#
# Differences from the AUTO-rollback (T5) by design:
#   - no cooldown is armed (cooldown is the auto-path anti-flapping response;
#     the cap count still applies to TRUE rollbacks — ROLLBACK_CAP_24H
#     rollbacks/24h of ANY kind arm halt)
#   - manual rollback is NOT subject to cooldown/cap entry refusal itself
#     (D-FA4.2 entry-side ruling: the recovery never refuses on cap/cooldown)
#   - the forward arm is NOT the commit ceremony: no soak, no nonce, no F2
#     claim — the short re-gate is the whole verdict (stated on the row)
#
# USAGE:
#   bash scripts/upgrade/rollback.sh demo                    # → previous
#   bash scripts/upgrade/rollback.sh sandbox --to v3         # explicit
#   bash scripts/upgrade/rollback.sh sandbox --to v3 --force # quarantined
#   (sandbox needs INSTALL_DIR=<dir> PORT=<port>)
#
# EXIT CODES: 0 rolled back · 1 failure (rollback did not complete) ·
# 78 refusal (no target / manifest gate / quarantined without --force /
# unknown target / unconfirmed live / busy / stop-script sibling probe).
# ============================================================================

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_TAG="upgrade-rollback"

TO_VERSION="${VERSION:-}"
FORCE=0
TARGET_ARG=""
args=("$@")
i=0
while [ $i -lt ${#args[@]} ]; do
    arg="${args[$i]}"
    case "$arg" in
        demo|live|sandbox) TARGET_ARG="$arg" ;;
        --to)
            i=$((i + 1))
            TO_VERSION="${args[$i]:-}"
            ;;
        --force) FORCE=1 ;;
        -h|--help) sed -n '2,53p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "rollback: unknown flag '$arg' — see --help" >&2; exit 78 ;;
    esac
    i=$((i + 1))
done

# shellcheck source=scripts/upgrade/lib.sh
. "$SCRIPT_DIR/lib.sh"

resolve_env "${TARGET_ARG:-${TARGET:-demo}}"
require_live_guard "$UP_TARGET"
require_demo_guard "$UP_TARGET" upgrade-rollback
echo_env_triple

# 0a-pre. python3 ≥ 3.7 floor probe (P2 / C-7 — mirrors promote.sh's
# preflight probe): the P2 call-site migration moved
# journal_history_append / journal_set_previous onto the splice helper
# (python3 stdlib), so every journal write below requires a working
# interpreter. Fail-closed BEFORE the first journal write: missing /
# below-floor python3 → _warn + exit 78 (the same refusal code the
# helper itself returns). The lock is not held yet at this point —
# the release stays as a defensive no-op for pattern parity with
# promote.sh.
if ! _splice_python_floor_probe; then
    _warn "python3 ≥ 3.7 unavailable on PATH — refusing rollback (journal splice helper requires it)"
    lock_release 2>/dev/null || true
    exit 78
fi

REL="$INSTALL_DIR/releases"

# The LIVE pointer (the on-disk `current`) — the input of the ON-DISK POINTER
# IDENTITY rule (plan §3.5.1d (i)).  EMPTY on a fresh install (no `current`
# symlink) — the identity test is then vacuous.
LIVE_LINK="$(readlink "$INSTALL_DIR/current" 2>/dev/null)" || LIVE_LINK=""
case "$LIVE_LINK" in releases/*) LIVE_LINK="${LIVE_LINK#releases/}" ;; esac
# The in-memory capture (R0).  rollback.sh takes no capture of its own — a
# caller MAY supply one through the environment; empty ⇒ ABSENT.
CAPTURED_PREVIOUS="${CAPTURED_PREVIOUS:-}"

# ── Target resolution ───────────────────────────────────────────────────────
# Decision (g) D-P1.3: the caller MUST supply the target explicitly —
# via --to <ver>, the VERSION= env, or the ROLLBACK_TARGET= env (the
# ROLLBACK_TARGET env. The journal's `previous` field is no longer the
# silent fallback (it can be stale whenever the previous run halted
# AFTER the flip and BEFORE commit — the N-2 walk bug). The caller's
# intent is the source of truth; rollback.sh trusts the caller, not
# the journal's `previous`.
# ── §3.5.2 C-5 — the RECORD gates DEGRADE; the TARGET gates survive ────────
# JREAD = 1 while the journal PARSES (it remains THE RECORD) · 0 when it
# cannot be parsed (DEGRADED MODE: the journal's INTENT is unavailable and
# the supply set widens to the sidecar → R-ARCH → R-DISK).
JREAD=1
J=""
journal_init || _warn "journal init FAILED — DEGRADED MODE (plan §3.5.2 C-5: an uncreatable journal is 'no record', not an error); the rollback continues"
J="$(journal_read 2>/dev/null)" || { JREAD=0; J=""; _warn "journal unreadable — DEGRADED MODE per plan §3.5.2 C-5: journal intent unavailable; supply = caller target → sidecar → R-ARCH → R-DISK"; }

# Resolve ROLLBACK_TARGET env as an additional supply mechanism
# (the caller-captured value, e.g. captured at a flip-prep moment in
# a different script, can be passed through env to honor the new
# contract without requiring a wrapper).
if [ -z "$TO_VERSION" ] && [ -n "${ROLLBACK_TARGET:-}" ]; then
    TO_VERSION="$ROLLBACK_TARGET"
fi

# W7 (council 2026-10-12): the positional-$1 fallback was REMOVED — it
# was dead/misleading (the arg parser already routes non-flag tokens to
# the structured unknown-flag refusal, so a bare version-shaped $1
# never reached the target resolution; the comment promised a supply
# mechanism that could not fire). Remaining mechanisms: --to <ver>,
# VERSION= env, ROLLBACK_TARGET= env.

if [ -z "$TO_VERSION" ]; then
    if [ "$JREAD" = "1" ]; then
        # No caller-supplied target. The previous fallback to
        # `journal.previous` is intentionally REMOVED — that field can be
        # stale (N-2 walk bug) and the caller's intent must drive the
        # rollback. Refuse with exit 78 and a clear pointer to the new
        # contract.  (D-P1.3: `journal.previous` is NEVER a silent
        # fallback — the refusal above is VERBATIM.)
        _warn "no rollback target supplied — caller MUST pass --to <ver> (or the VERSION= / ROLLBACK_TARGET= env) per the D-P1.3 contract; the journal's previous field is no longer the silent fallback"
        exit 78
    fi
    # ── DEGRADED MODE (JREAD=0) — the supply set WIDENS ──
    # (plan §3.5.2 C-5: the widening is CONDITIONED on the journal being
    # UNREADABLE.  While the journal parses the supply set is UNCHANGED —
    # no sidecar, no R-DISK, and `journal.previous` is never a silent
    # fallback.)  The supply path: caller target → sidecar → R-ARCH →
    # R-DISK.
    _LINE="$(_rollback_target_resolve "$REL" "" "$LIVE_LINK" "${CAPTURED_PREVIOUS:-null}" null null null null 0 "$(journal_sidecar_read || printf -)" "$(journal_archive_facts || printf -)" null)"
    # ── THE HALT VOCABULARY THIS GATE RELAYS (round-4 W-7 closure) ──
    # This gate RELAYS the resolver's halt line VERBATIM — it never spells
    # the token in code.  The degraded-mode resolver can answer
    # `halt <token>`; among its tokens is `sidecar_unknown` (the sidecar's
    # facts are unreadable — the fail-closed halt).  The token is NAMED
    # here so that a reader grepping this engine finds the vocabulary:
    # the slice-2b halt tokens are carried by lib.sh, launcher.sh and the
    # python resolver, and this caller relays them unchanged.
    case "$_LINE" in
        resolve\ *)
            TO_VERSION="${_LINE#resolve }"
            TO_VERSION="${TO_VERSION%% *}"
            _SUPPLY_SRC="${_LINE##* }"
            case "$_SUPPLY_SRC" in
                sidecar) _SUPPLY="the sidecar $INSTALL_DIR/releases/rollback.facts.json" ;;
                archive) _SUPPLY="the newest journal-history archive ($INSTALL_DIR/releases/journal-history)" ;;
                disk)    _SUPPLY="the on-disk release inference ($REL)" ;;
                *)       _SUPPLY="the in-memory capture (R0)" ;;
            esac
            _log "target (DEGRADED MODE — the journal is unreadable): resolved $TO_VERSION from $_SUPPLY (the supply path: caller target → sidecar → R-ARCH → R-DISK)"
            ;;
        *)
            _warn "target resolution halted in DEGRADED MODE (the journal is unreadable): ${_LINE#halt }"
            exit 78
            ;;
    esac
fi

# Gate-entry assertion (D-P1.3): the caller's target is the source of
# truth. If the journal's `previous` is also set AND differs from the
# caller's TO_VERSION, that's a drift signal — the journal record and
# the caller's captured intent disagree. Log a journaled warning so the
# forensic record captures the drift, but PROCEED with the caller's
# value (caller knows best; the warning is the audit trail, not a
# refusal — refusing on drift would re-introduce the halt-for-human
# failure class on legitimate flows per R-07 / T-AC5c).
if [ "$JREAD" = "1" ]; then
    JOURNAL_PREV="$(_json_field_quoted "$J" '"previous":' 2>/dev/null)" || JOURNAL_PREV=""
    [ "$JOURNAL_PREV" = "null" ] && JOURNAL_PREV=""
    if [ -n "$JOURNAL_PREV" ] && [ "$JOURNAL_PREV" != "$TO_VERSION" ]; then
        journal_history_append warn "rollback target drift: caller target=$TO_VERSION but journal.previous=$JOURNAL_PREV — proceeding with caller target (audit trail)" \
            || true
        _log "target drift notice: caller target=$TO_VERSION differs from journal.previous=$JOURNAL_PREV — proceeding with caller target"
    fi
    _log "target: caller-supplied $TO_VERSION"
else
    # DEGRADED MODE: the drift audit reads the journal's `previous` — an
    # UNREADABLE journal carries NO drift verdict (a torn journal is not a
    # drift verdict), so the audit is SKIPPED, never failed.
    _log "target: $TO_VERSION (DEGRADED MODE — the journal is unreadable; the drift audit is SKIPPED: a torn journal is not a drift verdict)"
fi

if [ ! -d "$REL/$TO_VERSION" ]; then
    _warn "target release $REL/$TO_VERSION does not exist"
    exit 78
fi

# ── Stop-script sibling probe (W2, 2026-11-11; H1 tidier round 3) ───────────
# The ONE implementation lives in lib.sh (_upgrade_stop_script_sibling_usable,
# sourced above): the SIBLING one level up of the CALLING script's dir — the
# W4 single source of truth (the old $(pwd)/scripts fallback is DELETED; it
# was dead in the install layout and masked a missing sibling with rc=127).
# Refuses BEFORE the lock is taken and the txn opened (no lock, no txn, no
# stop). The exec-bit requirement is conservative hardening (every consumer
# invokes `bash stop-ensemble.sh`).
if ! _upgrade_stop_script_sibling_usable "${BASH_SOURCE[0]}"; then
    _warn "stop-script sibling not usable at ${_UPGRADE_STOP_SCRIPT_SIBLING:-<unresolved>} (must exist AND carry the exec bit — conservative hardening: every consumer invokes 'bash stop-ensemble.sh') — refusing BEFORE any lock/txn/stop (the stop step would abort rc=127: bash: No such file or directory)"
    exit 78
fi

# ── Lock (D5) ───────────────────────────────────────────────────────────────
if ! lock_acquire; then
    exit 78   # pipeline-busy (structured, logged)
fi
# Signal trap discipline (component 2 of r-20260928-005506-f82e): see
# lib.sh _trap_install_signal_handlers. Installs TERM/HUP/INT handlers
# that journal halt + release the lock; EXIT trap is swapped to the
# safe variant to avoid double-release.
_trap_install_signal_handlers "rollback:preflight"
lock_heartbeat

# Supervision preflight (ownership-mode P1, 2026-09-29): classify + ONE
# machine-readable ENSEMBLE_SUPERVISION_RESULT line + explicit-unit
# exit-78 refusal + the §6 DUAL_FIGHT fault check — PRE-TXN (the rollback
# txn opens below at the Transaction section; before any stop/flip).
supervision_preflight

# Re-read the journal under the lock (state may have moved since).
# §3.5.2 C-5: a torn journal is NOT a drift verdict — a failed re-read
# DEGRADES (warn + keep the PRE-LOCK facts), it never aborts the rollback.
_J2="$(journal_read 2>/dev/null)" || _J2=""
if [ -n "$_J2" ]; then
    J="$_J2"
else
    _warn "the under-lock journal re-read FAILED — a torn journal is not a drift verdict; the pre-lock facts are kept and the rollback continues (DEGRADED MODE per plan §3.5.2 C-5)"
    JREAD=0
fi

# ── Manifest gate (ADR-005 M5 / D-FA4.5) ────────────────────────────────────
SAFE="$(manifest_field "$TO_VERSION" rollback_safe 2>/dev/null)"
if [ "$SAFE" != "true" ]; then
    _warn "manifest gate: target $TO_VERSION has rollback_safe=${SAFE:-<missing>} — refusing (halt-for-human; rolling back into schema drift is worse than staying)"
    journal_history_append halt "manual rollback to $TO_VERSION refused: rollback_safe=${SAFE:-missing}"
    exit 78
fi

# ── Quarantine gate ─────────────────────────────────────────────────────────
# THE THREE-STATE READ (plan §3.5.2 C-5 / ruling C-1): rc 0 = quarantined ·
# rc 1 = not quarantined · rc 3 = UNKNOWN.  UNKNOWN ⇒ HALT (fail closed):
# never roll back into a possibly-quarantined release.  (The old
# journal_is_quarantined reads "not quarantined" on a torn journal — that
# reading is exactly what made D5-8 unimplementable.)
#
# rc 3 HAS THREE CAUSES (B5) — this gate names WHICH one, from the global
# JQUARANTINE_UNKNOWN_REASON that journal_is_quarantined_or_unknown
# publishes: (a) the journal parsed but its quarantined[] is not a list;
# (b) the journal is unreadable AND the sidecar could not be read;
# (c) the journal is unreadable AND the sidecar carries no quarantined[]
# list (absent or null).  The rc CONTRACT (0 / 1 / 3) is unchanged; only
# the cause is now named.
QSTATE=1
journal_is_quarantined_or_unknown "$TO_VERSION" || QSTATE=$?
case "$QSTATE" in
    0)
        if [ "$FORCE" = "1" ]; then
            _warn "FORCING rollback onto QUARANTINED $TO_VERSION (--force) — it failed a gate before; you own what happens next"
            journal_history_append rollback "manual rollback to quarantined $TO_VERSION FORCED (--force)"
        else
            _warn "target $TO_VERSION is QUARANTINED — rollback refused. Re-run with --force if you really mean it."
            exit 78
        fi
        ;;
    3)
        _warn "quarantine_unknown: the quarantine state of $TO_VERSION is UNKNOWN — ${JQUARANTINE_UNKNOWN_REASON:-the journal is unreadable and no parseable sidecar carries the quarantined set} — refusing (fail closed; ruling C-1: never roll back into a possibly-quarantined release)"
        exit 78
        ;;
esac

TO_BIN_VERSION="$(manifest_field "$TO_VERSION" binary_version 2>/dev/null)"

# D2 containment (c) / AC-D2-5 / the P-5 blind pin: the hand-back's version
# FAST-FAIL was INACTIVE on the rollback path — PROMOTE_EXPECTED_VERSION was
# never set here, so the serving conjunct degraded to "2xx, no version
# comparison" and a WRONG-VERSION daemon was accepted as SUCCESS. The
# expected version is the TARGET's manifest binary_version (the same value
# the re-gate compares below) — thread it through the SAME plain-variable
# channel promote.sh uses (never exported; the child scripts must not
# inherit it).
#
# An unresolvable manifest field ⇒ the fast-fail stays INACTIVE for this
# run (the degraded-but-known posture of the pre-existing contract) — the
# re-gate's own version comparison below is the second line of defence.
if [ -n "$TO_BIN_VERSION" ]; then
    PROMOTE_EXPECTED_VERSION="$TO_BIN_VERSION"
    _log "rollback: the hand-back version fast-fail is ARMED (expected=$PROMOTE_EXPECTED_VERSION) — a wrong-version daemon can no longer be accepted as success"
else
    PROMOTE_EXPECTED_VERSION=""
    _warn "rollback: no binary_version in the target manifest — the hand-back version fast-fail stays INACTIVE (degraded-but-known); the re-gate's version comparison remains the defence"
fi

# ── Direction + provenance (promote-rollback-accounting, Emperor 2026-12-25) ─
# UNDER THE LOCK: the DISPLACED version is read from the FILESYSTEM (`current`
# symlink, normalized exactly like the pre-lock LIVE_LINK read above — a
# leading releases/ stripped); absent/empty ⇒ "" (direction unknown). The
# pre-lock LIVE_LINK is NOT reused here on purpose — the pointer may have
# moved between the pre-lock read and the acquire; the under-lock read is
# the one the row records. (The journal's `previous` is never consulted for
# direction — D-P1.3: it can be stale, the N-2 walk bug.)
DISPLACED="$(readlink "$INSTALL_DIR/current" 2>/dev/null)" || DISPLACED=""
case "$DISPLACED" in releases/*) DISPLACED="${DISPLACED#releases/}" ;; esac
DIRECTION="$(_release_direction "$TO_VERSION" "$DISPLACED")"
# The provenance block is built BEFORE the stop and BEFORE the txn opens:
# a flip whose REQUIRED provenance (uid/argv/ts) cannot be captured is
# refused here — no stop, no flip, no open txn. `args` is the VERBATIM argv
# captured at entry (argv[0..] of this invocation, no shift) — the row
# records exactly what the operator typed.
PROVENANCE_JSON=""
if ! PROVENANCE_JSON="$(_provenance_build "$0" "$TO_VERSION" "$DISPLACED" "$DIRECTION" -- ${args[@]+"${args[@]}"})"; then
    PROVENANCE_JSON=""
    _warn "manual flip to $TO_VERSION refused: required provenance field unavailable (uid/argv/ts) — no stop, no flip"
    journal_history_append halt "manual flip to $TO_VERSION refused: required provenance field unavailable (uid/argv/ts) — no stop, no flip" || true
    lock_release
    exit 78
fi
# The journal rows carry the block NESTED under `provenance`: the splice
# helper's additive extra-fields door refuses a TOP-LEVEL `ts` (a reserved
# entry key — ts/event/detail/tag/version/release); inside the object the
# block's own `ts` is just a field. (journal_mark_operator_attested nests
# its argument the same way — the one shape every reader expects.)
PROVENANCE_ROW_JSON="{\"provenance\":$PROVENANCE_JSON}"
_log "flip direction: $DIRECTION (target=$TO_VERSION displaced=${DISPLACED:-<none>}); provenance captured (argv tokens=${#args[@]})"
case "$DIRECTION" in
    forward) _log "forward flip: this run journals event promote and does NOT move the rollback_window_count (a forward flip is not a rollback)" ;;
    backward) _log "true rollback: this run journals event rollback and COUNTS toward the $ROLLBACK_CAP_24H/24h window (ADR-005)" ;;
    *)
        _warn "DIRECTION-UNKNOWN: target=$TO_VERSION displaced=${DISPLACED:-<none>} — counted as a rollback (conservative)"
        ;;
esac

# ── Transaction (D4) ────────────────────────────────────────────────────────
#
# THE displaced_version INVARIANT (B6): the txn record's `displaced_version`
# is stamped ONCE, by journal_open_txn (lib.sh) — the journal's `current`
# captured BEFORE the txn is opened on top of it (the blueprint rule: it is
# journal.current AT TXN-OPEN).  This script writes NO displaced_version of
# its own — the field appears nowhere in this script's EXECUTABLE lines — and the failure exits below
# write ONLY a `halt` HISTORY row (an audit row; it makes no version claim)
# while LEAVING THE TXN OPEN (the B4 policy), so the stamped value
# survives untouched and nothing can contradict it.  Re-stamping it on a
# failure exit would read `current` AFTER the stop/flip and would therefore
# DISAGREE with the txn-open value — that is why it is not filled here.
# The DEGRADED path (the journal is unreadable ⇒ no txn at all) publishes
# the sidecar with displaced_version=null (UNKNOWN) — the fail-closed
# direction, and there is no in_flight to disagree with.
if ! journal_open_txn "rollback" "$TO_VERSION"; then
    if [ "$JREAD" = "0" ]; then
        # §3.5.2 C-4/C-5: an UNREADABLE journal must NOT read as
        # pipeline-busy — `in_flight` is then UNKNOWN and the absence of
        # evidence is not evidence of a live txn.  The liveness proof is
        # the ON-DISK LOCK this script already holds (the lock_acquire
        # above).  The rollback continues WITHOUT a journal txn; the
        # sidecar + the loud history rows carry the record.
        _warn "DEGRADED MODE (plan §3.5.2 C-4/C-5): the rollback txn could not be opened because the journal is UNREADABLE — an unreadable journal must NOT read as pipeline-busy (the on-disk lock this script holds IS the liveness proof); continuing WITHOUT a journal txn (the sidecar + the loud history rows carry the record)"
        journal_warn_loud "manual rollback to $TO_VERSION: the journal txn could not be opened (the journal is unreadable) — the disposition is carried OUT-OF-BAND on the sidecar" || true
        journal_sidecar_publish_txn "$TO_VERSION" "" || true
    else
        _warn "an in_flight txn is open — pipeline-busy (resolve it or wait for the sweep)"
        exit 78
    fi
fi
# P1 §5: stamp supervision additively on the open txn (advisory — a stamp
# failure never aborts the rollback).
journal_mark_supervision || _warn "supervision txn stamp failed (advisory — continuing)"

# ── Stop → launcher swap → repoint → restart (D6 + amendment) ───────────────
lock_heartbeat
# 2.2b (upgrade-resilience 2026-10-07) — stop_via_stop_script is now
# BOUNDED internally (lib.sh:2629 wraps the fork-exec at
# STOP_SCRIPT_BUDGET_S=120s with a SIGTERM→SIGKILL watchdog). A hung
# child (incident ④ freeze) can no longer wedge this caller — the
# bound falls THROUGH to the B4 leave-txn-open policy below. The
# `if ! stop_via_stop_script` shape is preserved: a real stop failure
# (non-zero non-124 rc) still surfaces here for the B4 path.
if ! stop_via_stop_script; then
    # B4 policy (leave-txn-open, same as promote's four abort sites): the
    # txn stays OPEN for sweep self-recovery. `current` is untouched at the
    # serving release, so the next launcher start boots it (LKG) and the
    # sweep clears the stale pre-flip txn then. The dark window is bounded,
    # not instant: watchdog-watcher is NOTIFY-ONLY (launchd hands off after
    # its exit-0; it never restarts anything), so recovery rides the
    # watcher notify (~600-900s) and then the next operator/launchd start.
    # No restart here either — a FAILED stop leaves daemon liveness
    # unknown (double-boot risk).
    _warn "stop FAILED — daemon state UNKNOWN (may be down); aborting rollback before any flip (current untouched; txn left open for sweep recovery)"
    journal_history_append halt "manual rollback to $TO_VERSION aborted: stop failed — txn left open for sweep recovery (current untouched)"
    exit 1
fi
launcher_swap "$TO_VERSION" || { _warn "launcher swap failed — keeping current launcher"; }
if ! atomic_flip "$TO_VERSION"; then
    # B4 leave-txn-open: env is dark (stop succeeded) and current is
    # untouched at the pre-rollback release (LKG) — the next launcher start
    # boots it and the sweep clears this stale pre-flip txn.
    _warn "repoint FAILED — current untouched; halting (txn left open — the sweep clears it at the next launcher start, which boots the untouched current = LKG)"
    journal_history_append halt "manual rollback repoint to $TO_VERSION failed (current untouched) — txn left open for sweep recovery"
    exit 1
fi
journal_mark_flipped
lock_heartbeat
# P3: supervision-aware hand-back — the P1 classification (consumed from
# the stop-site globals, never re-derived here) selects the mode. A
# unit-path hand-back failure returns nonzero (NO nohup fallback —
# Amendment #1): halt journal event + B4 leave-txn-open (the open
# flipped txn makes the next launcher start sweep-ROLL-BACK again).
# 2.2b — restart_via_launcher's unit hand-back is BOUNDED internally
# (lib.sh:2873 wraps `systemctl start` at HANDBACK_START_BUDGET_S=60s
# with a SIGTERM→SIGKILL watchdog — the §9 reproduction site). A hung
# child no longer wedges the post-flip window; the bound falls
# THROUGH to the existing halt arm below. The `if !` shape is
# preserved: a real hand-back failure (non-zero non-124 rc) still
# surfaces here for the B4 leave-txn-open policy.
if ! restart_via_launcher; then
    _warn "unit hand-back FAILED — halting rollback (txn left open for sweep recovery; NO nohup fallback, never a false success)"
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
    journal_history_append halt "manual rollback to $TO_VERSION: unit hand-back failed — halt-for-human, txn left open for sweep recovery (no nohup fallback — Amendment #1; hand-back error: ${HB_ERR:-none captured})" \
                              || true   # history is advisory; the open txn IS the B4 contract
    exit 1
fi

# ── Short re-gate (livez + readyz + version; no soak) ───────────────────────
REGATE_FAIL=""
if RG_LIVEZ="$(gate_livez)"; then
    _log "livez OK"; _logv "$RG_LIVEZ"
else
    REGATE_FAIL="/livez unreachable"
fi
if [ -z "$REGATE_FAIL" ] && RG_READY="$(gate_readyz)"; then
    _log "readyz OK"; _logv "$RG_READY"
elif [ -z "$REGATE_FAIL" ]; then
    REGATE_FAIL="/readyz unreachable"
fi
if [ -z "$REGATE_FAIL" ] && [ -n "$TO_BIN_VERSION" ]; then
    gate_version "$TO_BIN_VERSION" > /dev/null || REGATE_FAIL="version mismatch"
fi

# ── Journal bookkeeping: the count follows the DIRECTION (ADR-005); NO
#    cooldown arm — M5: the writes below are checked; a failure must not exit
#    0 "rolled back" with the journal diverged from the repointed symlink.
#    current/previous are written for BOTH directions (previous := the
#    displaced release — the journal's pre-flip `current`). The 24h count:
#      forward  → READ-ONLY (journal_rollback_count_24h — the number must NOT
#                 move; no journal_count_rollback, no cooldown);
#      backward/unknown → journal_count_rollback 0 (counted; unknown is the
#                 conservative arm).
OLD_CUR="$(_json_field "$J" current)"
[ "$OLD_CUR" = "null" ] && OLD_CUR=""
# ── §3.5.2 C-5 — the RECORD gate DEGRADES: after a COMMITTED repoint a
# journal divergence must stay LOUD but must NOT abort the rollback (loud ≠
# fatal).  The disposition is recorded OUT-OF-BAND on the sidecar (the
# closure block) so the txn stays closable without the journal.
#
# INVARIANT (plan §3.5.1c-1 — VERBATIM):
#   NO OPEN TXN MAY DEPEND ON A JOURNAL THAT CANNOT BE PARSED.
JOURNAL_DEGRADED=0
journal_set_current "$TO_VERSION"        || { journal_warn_loud "manual rollback: set_current $TO_VERSION"; JOURNAL_DEGRADED=1; }
journal_set_previous "${OLD_CUR:-null}"  || { journal_warn_loud "manual rollback: set_previous ${OLD_CUR:-null}"; JOURNAL_DEGRADED=1; }
if [ "$DIRECTION" = "forward" ]; then
    NEW_COUNT="$(journal_rollback_count_24h)" || { journal_warn_loud "forward flip: window count read (anti-flapping view lost — repair the journal)"; JOURNAL_DEGRADED=1; }
else
    NEW_COUNT="$(journal_count_rollback 0)" || { journal_warn_loud "manual rollback: counter (anti-flapping count lost — repair the journal)"; JOURNAL_DEGRADED=1; }
fi
journal_close_txn                        || { journal_warn_loud "manual rollback: close_txn"; JOURNAL_DEGRADED=1; }
if [ "$JOURNAL_DEGRADED" = "1" ] || [ "$JREAD" = "0" ]; then
    _CLOSURE_VERDICT="green"
    [ -n "${REGATE_FAIL:-}" ] && _CLOSURE_VERDICT="unhealthy"
    journal_sidecar_publish_closure "$_CLOSURE_VERDICT" "$TO_VERSION" "rollback" "rollback.sh.record_closure" \
        || _warn "the rollback disposition could NOT be recorded on the sidecar (the closure block) — the journal divergence is not recorded out-of-band"
fi

# The re-gate-fail halt precedes the event row for EVERY direction.
if [ -n "$REGATE_FAIL" ]; then
    journal_history_append halt "manual rollback to $TO_VERSION landed but re-gate FAILED ($REGATE_FAIL) — halt-for-human (ADR-028)" "$PROVENANCE_ROW_JSON"
    _warn "HALT-FOR-HUMAN: rolled back to $TO_VERSION but re-gate failed ($REGATE_FAIL) — human picks the next step"
    lock_release
    exit 78
fi

if [ "$DIRECTION" = "forward" ]; then
    # ── FORWARD flip: a promote through the vehicle — NOT a rollback ──────
    # Event `promote` (the retirement census's version evidence is carried by
    # the entry's own fields, never by this prose — the detail stays free of
    # prev=/captured_previous= shaped text, which the archive-fact regexes
    # read). The count did NOT move; there is NO cap halt on this arm (a
    # forward flip cannot arm the anti-flapping halt). NOT the commit
    # ceremony — no soak, no nonce, no F2 claim; the short re-gate above is
    # the whole verdict, and the row says so.
    journal_history_append promote "forward flip via rollback vehicle → $TO_VERSION (displaced ${DISPLACED:-<none>}; short re-gate green; NOT the commit ceremony — no soak, no nonce; window count unchanged $NEW_COUNT/$ROLLBACK_CAP_24H)" "$PROVENANCE_ROW_JSON" \
        || _warn "forward flip to $TO_VERSION is COMMITTED but its promote history row (with provenance) could NOT be appended — the journal diverges from the repointed symlink; repair the journal (current/previous were written)"
    retention_evict
    lock_release
    _log "forward flip complete: current=$TO_VERSION serving ${TO_BIN_VERSION:-?}; window count unchanged $NEW_COUNT/$ROLLBACK_CAP_24H (NOT counted — a forward flip is not a rollback)"
    exit 0
fi

# ── TRUE rollback / unknown direction (counted as a rollback) ──────────────
if [ "$DIRECTION" = "unknown" ]; then
    _RB_DETAIL="direction=unknown (conservative: counted as rollback) — manual rollback → $TO_VERSION (re-gate green; window count $NEW_COUNT/$ROLLBACK_CAP_24H)"
else
    _RB_DETAIL="manual rollback → $TO_VERSION (re-gate green; window count $NEW_COUNT/$ROLLBACK_CAP_24H)"
fi
journal_history_append rollback "$_RB_DETAIL" "$PROVENANCE_ROW_JSON"
if [ "$NEW_COUNT" -ge "$ROLLBACK_CAP_24H" ]; then
    journal_history_append halt "rollback cap $ROLLBACK_CAP_24H/24h reached via manual rollback (count=$NEW_COUNT) — promotes refused until the window resets"
    _warn "rollback complete (serving $TO_BIN_VERSION on :$PORT) BUT cap reached — subsequent promotes will refuse (halt-for-human)"
    lock_release
    exit 0
fi

retention_evict
lock_release
_log "rollback complete: current=$TO_VERSION serving ${TO_BIN_VERSION:-?}; window count $NEW_COUNT/$ROLLBACK_CAP_24H"
exit 0
