#!/bin/bash
# ============================================================================
# scripts/upgrade/remove_legacy_views_unit.sh — idempotent, journaled REMOVAL
# helper for the pre-cutover legacy public-views unit (satellites cutover §4a)
# ============================================================================
# Removes the FOUR placement objects of the legacy standalone public-views
# satellite IF PRESENT (docs/runbooks/satellites-cutover.md §3/§4a; placement
# documented in docs/runbooks/ensemble-views-standalone.md):
#
#   1. /etc/systemd/system/ensemble-views.service                  (unit file)
#   2. /etc/systemd/system/ensemble-views.service.d/               (drop-in dir,
#        incl. its override.conf — every regular file inside, then the dir)
#   3. /etc/systemd/system/ensemble-main.service.wants/
#        ensemble-views.service                                    (enablement
#        symlink — usually a symlink; a regular file is handled too)
#   4. <INSTALL_DIR>/scripts/systemd/ensemble-views                (install-root
#        wrapper copy)
#
# TOUCHES NOTHING ELSE. NO stop, NO disable, NO kill: the orphan satellite
# process KEEPS SERVING through the removal (systemd does not kill a running
# unit whose file vanished; the cgroup is retained). The runbook sequences
# the pid-guarded process stop and the graceful main restart SEPARATELY
# (satellites-cutover.md §4a (c)/(d)) — this helper deliberately does not.
#
# USAGE:
#   bash scripts/upgrade/remove_legacy_views_unit.sh --dry-run
#   bash scripts/upgrade/remove_legacy_views_unit.sh --apply
#   bash scripts/upgrade/remove_legacy_views_unit.sh --apply \
#        --root <fake-root> --install-dir <fake-install-dir>   (tests/sandbox)
#
# Invocation contract: bash — `bash scripts/upgrade/remove_legacy_views_unit.sh …` (bashisms: `${BASH_SOURCE[0]}`, `local`); NOT POSIX-sh portable.
#
# FLAGS:
#   --dry-run      DEFAULT. Print the plan (what is present, what would be
#                  backed up where, what would be removed) and TOUCH NOTHING.
#   --apply        Back up, then remove. Refuses (exit 78) unless uid 0 when
#                  running on the REAL root (/); on the REAL root a LIVE-SHAPED
#                  install dir additionally requires the explicit operator
#                  acknowledgment --yes-i-am-root-on-live-host (the operator
#                  fence). A FAKE root (--root <dir>) is the tests/sandbox
#                  shape and runs unprivileged BY DESIGN (it never touches the
#                  real host).
#   --root <dir>   The systemd root the placement objects are resolved under
#                  (default / — the real host). A NON-"/" root is the fake
#                  root used by tests/sandboxes: the daemon-reload step NEVER
#                  runs against it (the would-run command is printed
#                  instead) and --install-dir becomes REQUIRED.
#   --install-dir <dir>  The install dir. Default: the house resolution
#                  (mirrors lib.sh _install_dir_candidates +
#                  _resolve_install_root for the canonical LIVE install name
#                  agents-ensemble: $HOME when it ends in /agents-ensemble,
#                  then $HOME/agents-ensemble, then the sibling candidate;
#                  first candidate carrying .env or releases/ wins; the
#                  $HOME/agents-ensemble fallback is used only if it exists —
#                  otherwise the helper REFUSES and asks for --install-dir).
#   --yes-i-am-root-on-live-host
#                  Explicit operator acknowledgment for --apply on the real
#                  root against a live-shaped install dir (basename
#                  agents-ensemble). Present so a fat-fingered sudo run from
#                  a checkout cannot mutate the live host unnoticed.
#   -h|--help      Print this header.
#
# ENV (TEST SEAM only): RMVU_BACKUP_TS / RMVU_BACKUP_SUFFIX override the backup
# dir's timestamp / suffix so the suite can force a collision deterministically;
# production runs use the UTC timestamp and the PID.
#
# EXIT CODES: 0 ok (including the idempotent nothing-to-remove re-run)
#             1 partial failure (an object could not be backed up or removed;
#               the journal/upgrade.log entry records result=partial)
#             78 config refusal (bad flags, non-root --apply, live-shaped
#               --apply without the acknowledgment, unresolvable install dir,
#               fake root without --install-dir)
#
# BACKUP: every object is backed up BEFORE removal into
#   <INSTALL_DIR>/data/legacy-views-unit-backup/<UTC ts>/
# preserving relative paths (system objects relative to --root, the wrapper
# relative to the install dir) and modes (cp -p / cp -P for symlinks).
# The RESTORE MANIFEST printed by --apply names the backup dir, every
# original path + mode (+ symlink target), and the exact restore commands —
# the rollback procedure consumes exactly that output
# (satellites-cutover.md §4a.4).
#
# JOURNAL MECHANISM (chosen; see the report for the justification): the
# typed write is scripts/upgrade/journal_splice.py append-history — the SAME
# typed slot lib.sh's journal_history_append (lib.sh:2509/:2534) delegates
# to (_splice_journal → "python3 journal_splice.py <journal_path>
# append-history <event> <detail>"), against the EXISTING upgrade journal
# <INSTALL_DIR>/releases/state.json (lib.sh journal_path :1789) with the
# distinct action verb `legacy-views-unit-removed`. lib.sh is NOT sourced:
# it is ~13.8k lines with source-time state (numeric-knob resolution, the
# watchdog RT entry hook), and this helper needs exactly ONE typed write.
# Calling the helper directly is the smallest correct reuse — the entry
# shape {ts,event,detail} is byte-identical to journal_history_append's.
#
# DOCUMENTED FALLBACK (deliberate, not silent): the typed journal write is
# BEST-EFFORT and falls back to the house upgrade log
#   <INSTALL_DIR>/data/upgrade.log   (append-only, timestamped, the same
#   `_log_tsl` shape as lib.sh:856/:919)
# when (a) no journal exists yet (the journal is the ceremony's artifact —
# journal_init is stage/rollback's job; this helper never creates one), (b)
# python3/journal_splice.py is unavailable, or (c) the splice helper REFUSES
# — in particular its live-install fence (journal_splice.py:91-105, :1318):
# a write under ~/agents-ensemble is refused unless the promote/rollback
# pipeline lock is held by a live owner. This helper NEVER takes the
# pipeline lock (it must not collide with, or be ordered behind, a promote
# ceremony), so ON THE LIVE INSTALL the typed entry is expected to land in
# the upgrade.log fallback, with a loud explanation on stdout/stderr. Nothing
# is invented: both destinations are the pipeline's existing surfaces.
#
# BEST-EFFORT daemon-reload: AFTER a successful --apply on the REAL root
# only (never with a fake root, never on --dry-run) the helper runs
# `systemctl daemon-reload` (the unit becomes not-found; the orphan keeps
# serving). It is guarded by command -v systemctl and never fatal. The
# helper NEVER runs stop/disable/kill/reset-failed — the two stale FAILED
# transient units named in the REMINDER below are the OPERATOR's
# systemctl reset-failed afterwards (satellites-cutover.md §4a.5).
# ============================================================================

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ── constants ────────────────────────────────────────────────────────────────
EVENT_VERB="legacy-views-unit-removed"
LIVE_INSTALL_NAME="agents-ensemble"          # the canonical LIVE install name (lib.sh _resolve_install_root agents-ensemble)
UNIT_FILE="etc/systemd/system/ensemble-views.service"
DROPIN_DIR="etc/systemd/system/ensemble-views.service.d"
WANTS_LINK="etc/systemd/system/ensemble-main.service.wants/ensemble-views.service"
INSTALL_WRAPPER="scripts/systemd/ensemble-views"
STALE_TRANSIENT_UNITS="ensemble-upgrade-r-20261219-103311-7fea.service ensemble-upgrade-r-20261219-185105-b50b.service"

MODE="dry-run"
ROOT="/"
INSTALL_DIR_ARG=""
LIVE_ACK="0"

# ── tiny helpers ─────────────────────────────────────────────────────────────
_info()  { printf 'remove-legacy-views-unit: %s\n' "$*"; }
_warn()  { printf 'remove-legacy-views-unit: WARN: %s\n' "$*" >&2; }
_die()   { printf 'remove-legacy-views-unit: REFUSED: %s\n' "$*" >&2; exit 78; }

# _stat_mode <path> — the octal permission bits of a regular file (GNU stat
# -c on Linux, BSD stat -f on Darwin; this helper's target hosts are systemd
# hosts, i.e. Linux, but the pipeline keeps BSD dispatch so the suite runs
# on the macOS checkout too).
_stat_mode() {
    case "$(uname -s)" in
        Darwin | *BSD*) stat -f '%Lp' "$1" 2>/dev/null ;;
        *)              stat -c '%a' "$1" 2>/dev/null ;;
    esac
}

# _present <path> — exists OR is a (possibly dangling) symlink.
_present() { [ -e "$1" ] || [ -L "$1" ]; }

# _is_symlink <path>
_is_symlink() { [ -L "$1" ]; }

# _now_iso — the UTC timestamp used for the backup dir and the log lines
# (the _log_tsl shape: date -u +'%Y-%m-%dT%H:%M:%SZ', lib.sh:856).
_now_iso() { date -u +'%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || printf '-'; }

usage() { awk 'NR==1{next} /^set -u$/{exit} {sub(/^# ?/,""); print}' "$0"; }

# ── argv ─────────────────────────────────────────────────────────────────────
while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) MODE="dry-run" ;;
        --apply)   MODE="apply" ;;
        --root)    [ $# -ge 2 ] || _die "--root requires a value"; ROOT="$2"; shift ;;
        --install-dir) [ $# -ge 2 ] || _die "--install-dir requires a value"; INSTALL_DIR_ARG="$2"; shift ;;
        --yes-i-am-root-on-live-host) LIVE_ACK="1" ;;
        -h|--help) usage; exit 0 ;;
        *) _die "unknown argument '$1' (try --help)" ;;
    esac
    shift
done

# Normalize the root: exactly "/" stays "/", anything else loses a trailing
# slash so the joins below read "<root>/etc/...".
ROOT="${ROOT%/}"
[ -n "$ROOT" ] || ROOT="/"
if [ "$ROOT" != "/" ] && [ ! -d "$ROOT" ]; then
    _die "--root '$ROOT' is not a directory"
fi
FAKE_ROOT="0"
[ "$ROOT" = "/" ] || FAKE_ROOT="1"

# ── INSTALL_DIR resolution (house shape) ─────────────────────────────────────
# Mirror of lib.sh _install_dir_candidates(:1005) + _resolve_install_root(:1024)
# for the canonical LIVE install name: the explicit --install-dir wins; with a
# fake root the install dir is REQUIRED (no ambient $HOME-derived resolution —
# a test must never resolve the real install); on the real root the house
# candidate walk applies and an UNRESOLVABLE (non-existent) result refuses.
resolve_install_dir() {
    if [ -n "$INSTALL_DIR_ARG" ]; then
        printf '%s' "$INSTALL_DIR_ARG"
        return 0
    fi
    if [ "$FAKE_ROOT" = "1" ]; then
        return 1   # caller turns this into the loud refusal
    fi
    local home base cand resolved=""
    home="${HOME%/}"
    for cand in \
        "$(case "$home" in */"$LIVE_INSTALL_NAME") printf '%s' "$home" ;; esac)" \
        "$home/$LIVE_INSTALL_NAME"; do
        [ -n "$cand" ] || continue
        if [ -f "$cand/.env" ] || [ -d "$cand/releases" ]; then
            resolved="$cand"
            break
        fi
    done
    if [ -z "$resolved" ]; then
        base="$(basename "$home")"
        case "$base" in
            agents-ensemble|agents-ensemble-demo)
                cand="$(dirname "$home")/$LIVE_INSTALL_NAME"
                if [ -f "$cand/.env" ] || [ -d "$cand/releases" ]; then
                    resolved="$cand"
                fi
                ;;
        esac
    fi
    if [ -z "$resolved" ]; then
        # the lib.sh fallback shape — used ONLY if it actually exists
        if [ -d "$home/$LIVE_INSTALL_NAME" ]; then
            resolved="$home/$LIVE_INSTALL_NAME"
        fi
    fi
    [ -n "$resolved" ] || return 1
    printf '%s' "$resolved"
}

INSTALL_DIR="$(resolve_install_dir)" || {
    if [ "$FAKE_ROOT" = "1" ]; then
        _die "a fake root (--root '$ROOT') requires an explicit --install-dir <dir> (no ambient \$HOME-derived resolution under a fake root)"
    fi
    _die "cannot resolve the install dir (no candidate with .env or releases/) — pass --install-dir <dir> explicitly"
}
[ -d "$INSTALL_DIR" ] || _die "install dir '$INSTALL_DIR' does not exist — pass --install-dir <dir> explicitly"

INSTALL_DIR_CANON="$(cd "$INSTALL_DIR" 2>/dev/null && pwd)" || INSTALL_DIR_CANON="$INSTALL_DIR"

# ── the object paths under this root ─────────────────────────────────────────
P_UNIT="$ROOT/$UNIT_FILE"
P_DROPIN="$ROOT/$DROPIN_DIR"
P_WANTS="$ROOT/$WANTS_LINK"
P_WRAPPER="$INSTALL_DIR_CANON/$INSTALL_WRAPPER"

# _dropin_members — every member of the drop-in dir, NUL-separated on stdout
# (consumed by `while IFS= read -r -d ''` loops, so names with spaces are
# safe). find, NOT the shell glob: "$P_DROPIN"/* silently SKIPS dotfiles, so
# a hidden member (.override.conf) would be neither backed up nor removed,
# rmdir would fail, and --apply would exit 1 "partial" (fix round F1).
_dropin_members() {
    [ -d "$P_DROPIN" ] || return 0
    find "$P_DROPIN" -mindepth 1 -maxdepth 1 -print0 2>/dev/null
}

# ── fences (apply mode) ──────────────────────────────────────────────────────
# uid 0 is required on the REAL root only: the placement objects live under
# /etc/systemd (root-owned) and the live host IS the real root. A FAKE root
# (--root <dir>) is the tests/sandbox shape BY DESIGN — it runs unprivileged
# and never touches the real host (its objects are user-owned scratch).
if [ "$MODE" = "apply" ] && [ "$FAKE_ROOT" = "0" ]; then
    _uid="$(id -u 2>/dev/null || printf '?')"
    if [ "$_uid" != "0" ]; then
        _die "--apply on the real root needs uid 0: the placement objects live under /etc/systemd (root-owned); this run is uid=$_uid. Re-run under sudo/root, or use --dry-run first."
    fi
    case "$(basename "$INSTALL_DIR_CANON")" in
        "$LIVE_INSTALL_NAME")
            if [ "$LIVE_ACK" != "1" ]; then
                _die "live-shaped --apply refused: install dir '$INSTALL_DIR_CANON' is the canonical live install ($LIVE_INSTALL_NAME) on the real root. This mutates the LIVE host's systemd placement. Re-run with --yes-i-am-root-on-live-host after the dry-run review (satellites-cutover.md §4a)."
            fi
            ;;
    esac
fi

# ── the plan: what is present ────────────────────────────────────────────────
plan_lines=""
present_count=0
for p in "$P_UNIT" "$P_WANTS" "$P_WRAPPER"; do
    if _present "$p"; then
        present_count=$((present_count + 1))
        plan_lines="${plan_lines}present: $p\n"
    else
        plan_lines="${plan_lines}absent: $p\n"
    fi
done
if [ -d "$P_DROPIN" ]; then
    present_count=$((present_count + 1))
    plan_lines="${plan_lines}present: $P_DROPIN/ (drop-in dir)\n"
    while IFS= read -r -d '' f; do
        plan_lines="${plan_lines}present: $f (drop-in member)\n"
    done < <(_dropin_members)
else
    plan_lines="${plan_lines}absent: $P_DROPIN/ (drop-in dir)\n"
fi

printf '%b' "$plan_lines"

# ── journal / upgrade.log writers ────────────────────────────────────────────
JOURNAL_PATH="$INSTALL_DIR_CANON/releases/state.json"
UPGRADE_LOG="$INSTALL_DIR_CANON/data/upgrade.log"

# journal_append_typed <detail> — the LEAST-INVASIVE typed write: the same
# journal_splice.py append-history op lib.sh journal_history_append delegates
# to (lib.sh:2534 → _splice_journal:2613 → "python3 journal_splice.py
# <journal_path> append-history <event> <detail>"). Best-effort: rc 0 on
# success; ANY failure (no journal / no python3 / splice refusal incl. the
# live-install fence) returns 1 so the caller takes the documented fallback.
journal_append_typed() {
    local detail="$1"
    [ -f "$JOURNAL_PATH" ] || return 1
    command -v python3 >/dev/null 2>&1 || return 1
    [ -f "$SCRIPT_DIR/journal_splice.py" ] || return 1
    python3 "$SCRIPT_DIR/journal_splice.py" "$JOURNAL_PATH" append-history "$EVENT_VERB" "$detail" >/dev/null 2>&1 || return 1
    return 0
}

# log_append_fallback <detail> — the house upgrade log, append-only,
# timestamped (the _log_tsl shape, lib.sh:856). One physical line.
log_append_fallback() {
    local detail="$1"
    mkdir -p "$(dirname "$UPGRADE_LOG")" 2>/dev/null || true
    printf '%s remove-legacy-views-unit: %s %s\n' "$(_now_iso)" "$EVENT_VERB" "$detail" >> "$UPGRADE_LOG" 2>/dev/null
}

# journal_record <detail> — typed write first, documented fallback second,
# loud about which destination landed.
journal_record() {
    local detail="$1"
    if journal_append_typed "$detail"; then
        _info "journaled: $JOURNAL_PATH history[] += {event:$EVENT_VERB detail:\"$detail\"}"
        return 0
    fi
    if log_append_fallback "$detail"; then
        if [ ! -f "$JOURNAL_PATH" ]; then
            _warn "no upgrade journal at $JOURNAL_PATH (journal_init is stage/rollback's job — this helper never creates one); recorded to the house upgrade log $UPGRADE_LOG instead"
        else
            _warn "typed journal write REFUSED for $JOURNAL_PATH (python3/journal_splice.py unavailable, or the splice helper's live-install fence — an out-of-pipeline write under ~/agents-ensemble without the pipeline lock is refused by design, journal_splice.py:91-105; this helper never takes the pipeline lock); recorded to the house upgrade log $UPGRADE_LOG instead"
        fi
        return 0
    fi
    _warn "BOTH journal destinations failed — the action is NOT journaled (typed: $JOURNAL_PATH; fallback: $UPGRADE_LOG)"
    return 1
}

# ── backup + removal ─────────────────────────────────────────────────────────
BACKUP_TS="${RMVU_BACKUP_TS:-$(_now_iso | tr -d ':' | sed 's/-//g')}"   # e.g. 20261220T091011Z — colon-free (filesystem-safe)
BACKUP_SUFFIX="${RMVU_BACKUP_SUFFIX:-$$}"
BACKUP_BASE="$INSTALL_DIR_CANON/data/legacy-views-unit-backup"
BACKUP_DIR="$BACKUP_BASE/$BACKUP_TS-$BACKUP_SUFFIX"
# Never reuse an existing dir: two --apply runs in the same second would
# otherwise share one dir (mixing backups + RESTORE MANIFESTs). RMVU_BACKUP_TS /
# RMVU_BACKUP_SUFFIX are TEST SEAMS only (header) to force that collision.
_n=0
while [ -e "$BACKUP_DIR" ]; do
    _n=$((_n + 1))
    BACKUP_DIR="$BACKUP_BASE/$BACKUP_TS-$BACKUP_SUFFIX-$_n"
done

# backup_object <src> <rel-under-backup> — copies a regular file (cp -p, mode
# preserved) or a symlink (cp -P, the LINK is preserved, never dereferenced)
# into the backup dir. Prints the mode for the manifest. rc 1 on failure.
backup_object() {
    local src="$1" rel="$2" dst mode
    dst="$BACKUP_DIR/$rel"
    mkdir -p "$(dirname "$dst")" || return 1
    if _is_symlink "$src"; then
        cp -P "$src" "$dst" || return 1
    else
        cp -p "$src" "$dst" || return 1
    fi
    mode="$(_stat_mode "$src")"
    [ -n "$mode" ] || mode="?"
    printf '%s\n' "$mode"
}

restore_cmd_for() {
    # <src> <rel-under-backup> — print the restore command pair for one object
    local src="$1" rel="$2"
    local dst="$BACKUP_DIR/$rel"
    if _is_symlink "$src"; then
        local target
        target="$(readlink "$src" 2>/dev/null || printf '?')"
        printf 'sudo cp -a "%s" "%s"   # restores the symlink itself (target: %s)\n' "$dst" "$src" "$target"
    else
        printf 'sudo cp -a "%s" "%s"\n' "$dst" "$src"
    fi
}

# remove_one <path> — remove a regular file or symlink (rm -f removes the
# LINK, never its target). Loud on failure.
remove_one() {
    local p="$1"
    rm -f -- "$p" 2>/dev/null || { _warn "could not remove $p"; return 1; }
    return 0
}

# ── dry-run ──────────────────────────────────────────────────────────────────
if [ "$MODE" = "dry-run" ]; then
    _info "DRY RUN — nothing has been touched (no backup, no removal, no journal write, no daemon-reload)."
    _info "install dir: $INSTALL_DIR_CANON"
    _info "root:        $ROOT"
    _info "backup dir (would be): $BACKUP_DIR"
    _info "journal (typed write, best-effort): $JOURNAL_PATH history[] += {event:$EVENT_VERB}"
    _info "journal fallback (when the journal is absent or the splice refuses): $UPGRADE_LOG"
    _info "post-apply step (real root only): systemctl daemon-reload   # best-effort; NOT run on a dry-run or a fake root"
    printf '\nremove-legacy-views-unit: REMINDER (operator action, NOT done by this helper):\n'
    printf '  systemctl reset-failed %s\n' "$STALE_TRANSIENT_UNITS"
    printf '  (the two stale FAILED transient units from the 2026-12-19 halted promotes — satellites-cutover.md §4a.5; this helper never touches them)\n'
    exit 0
fi

# ── apply ────────────────────────────────────────────────────────────────────
if [ "$present_count" -eq 0 ]; then
    _info "nothing to remove — all four placement objects are already absent (idempotent re-run)."
    _info "backup dir (not created): $BACKUP_DIR"
    journal_record "result=noop objects=0 root=$ROOT install_dir=$INSTALL_DIR_CANON" \
        || _warn "the no-op run could not be journaled (see the warnings above)"
    exit 0
fi

mkdir -p "$BACKUP_DIR" || _die "cannot create the backup dir $BACKUP_DIR"
_info "backup dir: $BACKUP_DIR"

MANIFEST_FILE="$BACKUP_DIR/RESTORE-MANIFEST.txt"
: > "$MANIFEST_FILE" || MANIFEST_FILE=""

# append_manifest <line>
append_manifest() {
    printf '%s\n' "$1" >> "$MANIFEST_FILE" 2>/dev/null || true
    printf '%s\n' "$1"
}

failures=0
removed=0

append_manifest "RESTORE MANIFEST — legacy public-views unit removal"
append_manifest "generated: $(_now_iso)   root: $ROOT   install_dir: $INSTALL_DIR_CANON"
append_manifest "backup dir: $BACKUP_DIR"
append_manifest ""

# object 1 — the unit file
if _present "$P_UNIT"; then
    if mode="$(backup_object "$P_UNIT" "$UNIT_FILE")"; then
        append_manifest "object: $P_UNIT  type=$(_is_symlink "$P_UNIT" && printf symlink || printf file) mode=$mode backup=$BACKUP_DIR/$UNIT_FILE"
        restore_cmd_for "$P_UNIT" "$UNIT_FILE" >> "$MANIFEST_FILE" 2>/dev/null || true
        restore_cmd_for "$P_UNIT" "$UNIT_FILE"
        if remove_one "$P_UNIT"; then removed=$((removed + 1)); else failures=$((failures + 1)); fi
    else
        _warn "BACKUP FAILED for $P_UNIT — the object is NOT removed (fail-closed per object)"
        failures=$((failures + 1))
    fi
fi

# object 2 — the drop-in dir (every member backed up first, then the dir)
if [ -d "$P_DROPIN" ]; then
    dropin_ok=1
    while IFS= read -r -d '' f; do
        rel="$DROPIN_DIR/$(basename "$f")"
        if mode="$(backup_object "$f" "$rel")"; then
            append_manifest "object: $f  type=$(_is_symlink "$f" && printf symlink || printf file) mode=$mode backup=$BACKUP_DIR/$rel"
            restore_cmd_for "$f" "$rel" >> "$MANIFEST_FILE" 2>/dev/null || true
            restore_cmd_for "$f" "$rel"
        else
            _warn "BACKUP FAILED for $f — the drop-in dir is NOT removed (fail-closed per object)"
            dropin_ok=0
            failures=$((failures + 1))
        fi
    done < <(_dropin_members)
    if [ "$dropin_ok" = "1" ]; then
        _rm_ok=1
        while IFS= read -r -d '' f; do
            rm -f -- "$f" 2>/dev/null || { _warn "could not remove drop-in member $f"; _rm_ok=0; }
        done < <(_dropin_members)
        if [ "$_rm_ok" = "1" ] && rmdir "$P_DROPIN" 2>/dev/null; then
            removed=$((removed + 1))
            append_manifest "dir removed: $P_DROPIN (restore: sudo mkdir -p \"$P_DROPIN\" then cp -a each backed-up member back)"
        else
            _warn "could not fully remove the drop-in dir $P_DROPIN (a non-file member may remain — nothing was force-deleted recursively)"
            failures=$((failures + 1))
        fi
    fi
fi

# object 3 — the enablement wants link
if _present "$P_WANTS"; then
    if mode="$(backup_object "$P_WANTS" "$WANTS_LINK")"; then
        append_manifest "object: $P_WANTS  type=$(_is_symlink "$P_WANTS" && printf symlink || printf file) mode=$mode backup=$BACKUP_DIR/$WANTS_LINK"
        restore_cmd_for "$P_WANTS" "$WANTS_LINK" >> "$MANIFEST_FILE" 2>/dev/null || true
        restore_cmd_for "$P_WANTS" "$WANTS_LINK"
        if remove_one "$P_WANTS"; then removed=$((removed + 1)); else failures=$((failures + 1)); fi
    else
        _warn "BACKUP FAILED for $P_WANTS — the object is NOT removed (fail-closed per object)"
        failures=$((failures + 1))
    fi
fi

# object 4 — the install-root wrapper copy
if _present "$P_WRAPPER"; then
    if mode="$(backup_object "$P_WRAPPER" "install/$INSTALL_WRAPPER")"; then
        append_manifest "object: $P_WRAPPER  type=file mode=$mode backup=$BACKUP_DIR/install/$INSTALL_WRAPPER"
        restore_cmd_for "$P_WRAPPER" "install/$INSTALL_WRAPPER" >> "$MANIFEST_FILE" 2>/dev/null || true
        restore_cmd_for "$P_WRAPPER" "install/$INSTALL_WRAPPER"
        if remove_one "$P_WRAPPER"; then removed=$((removed + 1)); else failures=$((failures + 1)); fi
    else
        _warn "BACKUP FAILED for $P_WRAPPER — the object is NOT removed (fail-closed per object)"
        failures=$((failures + 1))
    fi
fi

append_manifest ""
append_manifest "rollback procedure: docs/runbooks/satellites-cutover.md §4a.4 (satellite-first; restore → daemon-reload → enable --now → verify)"
if [ -n "$MANIFEST_FILE" ] && [ -f "$MANIFEST_FILE" ]; then
    _info "RESTORE MANIFEST written: $MANIFEST_FILE"
fi

_info "removed objects: $removed   failures: $failures"

# ── journal the action ───────────────────────────────────────────────────────
if [ "$failures" -eq 0 ]; then
    result="removed"
else
    result="partial"
fi
journal_record "result=$result objects=$removed failures=$failures backup_dir=$BACKUP_DIR root=$ROOT install_dir=$INSTALL_DIR_CANON" \
    || _warn "the removal landed but is NOT journaled (see the warnings above)"

# ── best-effort daemon-reload (REAL ROOT ONLY — never a fake root) ──────────
if [ "$FAKE_ROOT" = "0" ]; then
    if command -v systemctl >/dev/null 2>&1; then
        if systemctl daemon-reload >/dev/null 2>&1; then
            _info "systemctl daemon-reload: ok (the unit is now not-found; the orphan satellite process keeps serving)"
        else
            _warn "systemctl daemon-reload FAILED (best-effort; the unit file is already removed — run it by hand)"
        fi
    else
        _warn "systemctl not found — daemon-reload NOT run (best-effort step; run it by hand)"
    fi
else
    _info "fake root in effect (--root '$ROOT') — daemon-reload NOT run. Would run on the real host: systemctl daemon-reload"
fi

printf '\nremove-legacy-views-unit: REMINDER (operator action, NOT done by this helper):\n'
printf '  systemctl reset-failed %s\n' "$STALE_TRANSIENT_UNITS"
printf '  (the two stale FAILED transient units from the 2026-12-19 halted promotes — satellites-cutover.md §4a.5; this helper never touches them)\n'
printf '  NEXT per the runbook (views stay UP until then): pid-guarded orphan process stop §4a(c), then the graceful main restart §4a(d).\n'

[ "$failures" -eq 0 ] || exit 1
exit 0
