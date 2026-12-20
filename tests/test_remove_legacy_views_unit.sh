#!/bin/bash
# ============================================================================
# tests/test_remove_legacy_views_unit.sh — the legacy public-views unit
# REMOVAL helper's test suite (satellites-cutover, 2026-12-20)
# ============================================================================
# Plain bash, self-asserting (the house shape: tests/test_dev_sh_exit_trap_scope.sh,
# tests/test_ensemble_views_wrapper.sh). Exits non-zero on ANY failed node.
#
#   bash tests/test_remove_legacy_views_unit.sh
#
# W9-FENCED: mktemp fake root + fake install dir; NEVER /etc; never the real
# systemctl. The escape guard verifies every scratch path sits under $TMPDIR
# and OUTSIDE the REAL home (captured before the FAKE_HOME override) — the
# 2026-10-12 live-path-hazard convention. Leg (h) INTENTIONALLY builds a
# live-SHAPED install dir (basename agents-ensemble) UNDER the fake HOME so
# journal_splice.py's live-install fence fires — that fence is exactly what
# keeps the helper from splicing the real journal out-of-pipeline; the helper
# must take its documented upgrade.log fallback there.
#
# NODES:
#   (a) SYNTAX — bash -n on the helper
#   (b) STATIC — the four placement paths, the uid gate, the live-shape ack
#       fence, and the systemctl surface: the ONLY executed systemctl verb is
#       the guarded `daemon-reload`; stop/disable/kill/reset-failed appear
#       ONLY inside print strings (the helper never touches units)
#   (c) FUNCTIONAL — --dry-run prints the plan and touches NOTHING
#   (d) FUNCTIONAL — --apply (fake root) removes exactly the four objects,
#       writes backups with modes preserved, emits the journal entry
#       (typed append-history via the shipped journal_splice.py) + the
#       RESTORE MANIFEST; daemon-reload is NOT run against a fake root
#   (e) FUNCTIONAL — a second --apply is a no-op: exit 0, "nothing to
#       remove", still journaled (result=noop)
#   (f) FUNCTIONAL — non-root --apply on the real-root shape is REFUSED (78)
#       before anything is touched
#   (g) FUNCTIONAL — a fake root without --install-dir is REFUSED (78)
#   (h) FUNCTIONAL — the live-install fence + documented fallback: a
#       live-shaped install dir with a VALID journal under the fake HOME →
#       the splice REFUSES (no pipeline lock) → the upgrade.log fallback
#       lands, the typed journal does NOT gain the entry
#   (i) FUNCTIONAL — the wants enablement object is a SYMLINK: the backup
#       preserves the link itself (not the target content)
#   (j) FUNCTIONAL — a drop-in dir with MULTIPLE members: every member
#       backed up + removed, then the dir itself gone
#   (k) FUNCTIONAL — drop-in DOTFILE + spaced-name members: find-based
#       enumeration backs both up (modes preserved), fully removes the dir,
#       result=removed, exit 0 (a glob would skip the dotfile ⇒ "partial")
#   (l) FUNCTIONAL — the backup dir never reuses an existing dir: with the
#       timestamp/suffix forced (documented test seam) onto a pre-seeded path,
#       the run picks a NEW suffixed dir and leaves the seeded one untouched;
#       plus the default-run dir NAME shape <UTC ts>-<suffix>
# ============================================================================

set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HELPER="$REPO_ROOT/scripts/upgrade/remove_legacy_views_unit.sh"
SPLICE="$REPO_ROOT/scripts/upgrade/journal_splice.py"

PASS=0
FAIL=0
ok()  { PASS=$((PASS + 1)); printf '  PASS: %s\n' "$*"; }
bad() { FAIL=$((FAIL + 1)); printf '  FAIL: %s\n' "$*"; }

mode_of() { stat -c '%a' "$1" 2>/dev/null || stat -f '%Lp' "$1" 2>/dev/null || printf '?'; }

journal_last_event() {
    # <journal-path> — the LAST history entry's event, empty when none/unreadable
    python3 - "$1" <<'PYEOF'
import json, sys
try:
    with open(sys.argv[1], "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    hist = doc.get("history") or []
    print(hist[-1].get("event", "") if hist else "")
except Exception:
    print("")
PYEOF
}

journal_event_count() {
    # <journal-path> — how many history entries carry the removal verb
    python3 - "$1" <<'PYEOF'
import json, sys
try:
    with open(sys.argv[1], "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    hist = doc.get("history") or []
    print(sum(1 for e in hist if e.get("event") == "legacy-views-unit-removed"))
except Exception:
    print("0")
PYEOF
}

# --- live-path fence: capture REAL home BEFORE the FAKE_HOME override ------
REAL_HOME="${HOME%/}"
FAKE_HOME="$(mktemp -d "${TMPDIR:-/tmp}/legacy-views-removal-home.XXXXXX")"
SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/legacy-views-removal-scratch.XXXXXX")"
export HOME="$FAKE_HOME"
escape_guard_ok=1
for p in "$FAKE_HOME" "$SCRATCH"; do
    case "$p" in
        # the allowed zone: under TMPDIR (or /tmp), never under the REAL home,
        # never the real repo checkout / real install shape outside the fake home
        "${TMPDIR:-/tmp}"/*|/tmp/*) ;;
        *) escape_guard_ok=0 ;;
    esac
    case "$p" in
        "$REAL_HOME"|"$REAL_HOME"/*) escape_guard_ok=0 ;;
    esac
done
if [ "$escape_guard_ok" -ne 1 ]; then
    echo "FATAL: scratch escaped the fence (not under TMPDIR, or under the REAL home) — refusing to run" >&2
    exit 78
fi
guard_cleanup() { rm -rf "$SCRATCH" "$FAKE_HOME"; }
trap guard_cleanup EXIT

if [ ! -f "$HELPER" ]; then
    echo "FATAL: helper not found at $HELPER" >&2
    exit 1
fi

# the canonical empty journal (the journal_init shape, lib.sh:1798)
JOURNAL_EMPTY='{"current":null,"previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}'

# build_fixture <root> <install-dir> — the four placement objects
#   unit file 0644, drop-in dir with override.conf (0644) + a second member
#   (0600), wants SYMLINK → the unit file, wrapper 0755; plus a valid journal
#   in the install dir so the typed splice path is exercised
build_fixture() {
    local root="$1" install="$2"
    mkdir -p "$root/etc/systemd/system/ensemble-main.service.wants" \
             "$root/etc/systemd/system/ensemble-views.service.d" \
             "$install/scripts/systemd" \
             "$install/releases"
    printf '# archived unit fixture\n[Unit]\nDescription=fixture\n' > "$root/etc/systemd/system/ensemble-views.service"
    chmod 644 "$root/etc/systemd/system/ensemble-views.service"
    printf '# override fixture\n[Service]\nEnvironment=X=1\n' > "$root/etc/systemd/system/ensemble-views.service.d/override.conf"
    chmod 644 "$root/etc/systemd/system/ensemble-views.service.d/override.conf"
    printf '# second member fixture\n[Service]\nEnvironment=Y=2\n' > "$root/etc/systemd/system/ensemble-views.service.d/10-extra.conf"
    chmod 600 "$root/etc/systemd/system/ensemble-views.service.d/10-extra.conf"
    ln -s "$root/etc/systemd/system/ensemble-views.service" \
          "$root/etc/systemd/system/ensemble-main.service.wants/ensemble-views.service"
    printf '#!/bin/bash\n# wrapper fixture\nexec /bin/true\n' > "$install/scripts/systemd/ensemble-views"
    chmod 755 "$install/scripts/systemd/ensemble-views"
    printf '%s\n' "$JOURNAL_EMPTY" > "$install/releases/state.json"
}

printf '\n== (a) syntax gate ==\n'
if bash -n "$HELPER" 2>/dev/null; then
    ok "(a) bash -n remove_legacy_views_unit.sh — syntax OK"
else
    bad "(a) bash -n remove_legacy_views_unit.sh — syntax error"
fi

printf '\n== (b) static pins ==\n'
for needle in \
    "etc/systemd/system/ensemble-views.service" \
    "etc/systemd/system/ensemble-views.service.d" \
    "etc/systemd/system/ensemble-main.service.wants/ensemble-views.service" \
    "scripts/systemd/ensemble-views"; do
    if grep -Fq "$needle" "$HELPER"; then
        ok "(b1) helper names the placement object $needle"
    else
        bad "(b1) helper does not name the placement object $needle"
    fi
done
if grep -Eq 'id -u' "$HELPER"; then
    ok "(b2) helper gates --apply on uid (id -u)"
else
    bad "(b2) helper has no uid gate"
fi
if grep -Fq -- "--yes-i-am-root-on-live-host" "$HELPER"; then
    ok "(b3) helper carries the live-shape operator acknowledgment fence"
else
    bad "(b3) helper missing the --yes-i-am-root-on-live-host fence"
fi
# the ONLY executed systemctl verb is the guarded daemon-reload; every other
# verb appears ONLY inside print strings (the helper never stops,
# disables, kills, or reset-faileds anything). Static filter: drop comment
# lines and print helper lines first, then inspect what remains.
_exec_sysctl="$(grep -nE 'systemctl[[:space:]]' "$HELPER" | sed 's/^[0-9]*://' | grep -vE '(command -v)' | grep -vE '^[[:space:]]*(#|printf|echo|_info|_warn|_die)' || true)"
if printf '%s\n' "$_exec_sysctl" | grep -Eq 'daemon-reload' && \
   [ "$(printf '%s\n' "$_exec_sysctl" | grep -c . || true)" -le 1 ]; then
    ok "(b4) the only executable systemctl surface is the guarded daemon-reload"
else
    bad "(b4) unexpected executable systemctl surface:
$(printf '%s\n' "$_exec_sysctl" | head -5)"
fi
_verb_hits="$(grep -En 'systemctl[[:space:]]+(stop|disable|kill|reset-failed)' "$HELPER" | sed 's/^[0-9]*://' | grep -vE '^[[:space:]]*(#|printf|echo|_info|_warn|_die)' || true)"
if [ -z "$_verb_hits" ]; then
    ok "(b5) stop/disable/kill/reset-failed appear ONLY inside print strings (reminder text)"
else
    bad "(b5) helper executes a forbidden unit verb:
$_verb_hits"
fi

printf '\n== (c) dry-run touches nothing ==\n'
R="$SCRATCH/dry-root"; I="$SCRATCH/dry-install"
build_fixture "$R" "$I"
OUT="$(bash "$HELPER" --dry-run --root "$R" --install-dir "$I" 2>&1)"
RC=$?
[ "$RC" -eq 0 ] && ok "(c1) dry-run exits 0" || bad "(c1) dry-run rc=$RC (want 0); output: $(printf '%s' "$OUT" | head -3)"
for p in "$R/etc/systemd/system/ensemble-views.service" \
         "$R/etc/systemd/system/ensemble-views.service.d/override.conf" \
         "$R/etc/systemd/system/ensemble-main.service.wants/ensemble-views.service" \
         "$I/scripts/systemd/ensemble-views"; do
    if [ -e "$p" ] || [ -L "$p" ]; then ok "(c2) dry-run left in place: $p"; else bad "(c2) dry-run REMOVED $p"; fi
done
[ ! -d "$I/data/legacy-views-unit-backup" ] && ok "(c3) dry-run created NO backup dir" || bad "(c3) dry-run created a backup dir"
[ ! -f "$I/releases/state.json.bak" ] && ok "(c4) no stray journal artifacts" || bad "(c4) stray journal artifact"
_entry="$(journal_last_event "$I/releases/state.json")"
[ -z "$_entry" ] && ok "(c5) dry-run wrote NO journal entry" || bad "(c5) dry-run journaled ($_entry)"
printf '%s\n' "$OUT" | grep -q "ensemble-views.service" && ok "(c6) dry-run plan names the unit file" || bad "(c6) dry-run plan missing the unit file"
printf '%s\n' "$OUT" | grep -q "legacy-views-unit-backup" && ok "(c7) dry-run plan names the backup dir" || bad "(c7) dry-run plan missing the backup dir"
printf '%s\n' "$OUT" | grep -q "reset-failed" && ok "(c8) dry-run prints the stale-transient-units reminder" || bad "(c8) dry-run missing the reset-failed reminder"

printf '\n== (d) apply removes exactly the four objects (fake root) ==\n'
R="$SCRATCH/apply-root"; I="$SCRATCH/apply-install"
build_fixture "$R" "$I"
OUT="$(bash "$HELPER" --apply --root "$R" --install-dir "$I" 2>&1)"
RC=$?
[ "$RC" -eq 0 ] && ok "(d1) apply exits 0" || bad "(d1) apply rc=$RC (want 0); output: $(printf '%s' "$OUT" | head -6)"
for p in "$R/etc/systemd/system/ensemble-views.service" \
         "$R/etc/systemd/system/ensemble-views.service.d" \
         "$R/etc/systemd/system/ensemble-main.service.wants/ensemble-views.service" \
         "$I/scripts/systemd/ensemble-views"; do
    if [ ! -e "$p" ] && [ ! -L "$p" ]; then ok "(d2) removed: $p"; else bad "(d2) NOT removed: $p"; fi
done
BK="$(ls -1d "$I"/data/legacy-views-unit-backup/* 2>/dev/null | head -1)"
if [ -n "$BK" ] && [ -d "$BK" ] && printf '%s\n' "$OUT" | grep -q "legacy-views-unit-backup"; then ok "(d3) apply names + creates the backup dir: $BK"; else bad "(d3) backup dir missing or unnamed (got: $BK)"; fi
if [ -d "$I/data/legacy-views-unit-backup" ]; then ok "(d4) backup dir created under the install dir"; else bad "(d4) backup dir missing"; fi
if [ -f "$BK/etc/systemd/system/ensemble-views.service" ]; then ok "(d5) unit file backed up"; else bad "(d5) unit file NOT backed up at $BK/etc/systemd/system/ensemble-views.service"; fi
if [ "$(mode_of "$BK/etc/systemd/system/ensemble-views.service" 2>/dev/null)" = "644" ]; then ok "(d6) unit backup mode preserved (644)"; else bad "(d6) unit backup mode is $(mode_of "$BK/etc/systemd/system/ensemble-views.service" 2>/dev/null) (want 644)"; fi
if [ -f "$BK/etc/systemd/system/ensemble-views.service.d/override.conf" ] && [ "$(mode_of "$BK/etc/systemd/system/ensemble-views.service.d/override.conf" 2>/dev/null)" = "644" ]; then ok "(d7) drop-in override.conf backed up (644)"; else bad "(d7) drop-in override.conf backup missing/wrong mode"; fi
if [ -f "$BK/etc/systemd/system/ensemble-views.service.d/10-extra.conf" ] && [ "$(mode_of "$BK/etc/systemd/system/ensemble-views.service.d/10-extra.conf" 2>/dev/null)" = "600" ]; then ok "(d8) second drop-in member backed up (600)"; else bad "(d8) second drop-in member backup missing/wrong mode"; fi
if [ -L "$BK/etc/systemd/system/ensemble-main.service.wants/ensemble-views.service" ]; then ok "(d9) wants object backed up AS A LINK (cp -P, not dereferenced)"; else bad "(d9) wants backup is not a symlink"; fi
if [ -f "$BK/install/scripts/systemd/ensemble-views" ] && [ "$(mode_of "$BK/install/scripts/systemd/ensemble-views" 2>/dev/null)" = "755" ]; then ok "(d10) wrapper backed up under install/ with exec bit (755)"; else bad "(d10) wrapper backup missing/wrong mode"; fi
if [ -f "$BK/RESTORE-MANIFEST.txt" ] && grep -q "ensemble-views.service" "$BK/RESTORE-MANIFEST.txt"; then ok "(d11) RESTORE MANIFEST written and names the objects"; else bad "(d11) RESTORE MANIFEST missing or empty"; fi
if grep -q "cp -a" "$BK/RESTORE-MANIFEST.txt" 2>/dev/null; then ok "(d12) manifest carries the exact restore commands"; else bad "(d12) manifest has no restore commands"; fi
_ev="$(journal_last_event "$I/releases/state.json")"
if [ "$_ev" = "legacy-views-unit-removed" ]; then ok "(d13) typed journal entry landed (event=legacy-views-unit-removed)"; else bad "(d13) journal last event is '$_ev' (want legacy-views-unit-removed)"; fi
_cnt="$(journal_event_count "$I/releases/state.json")"
[ "$_cnt" = "1" ] && ok "(d14) exactly one removal entry in the journal" || bad "(d14) removal entries: $_cnt (want 1)"
if printf '%s\n' "$OUT" | grep -q "daemon-reload NOT run"; then ok "(d15) fake root does NOT run daemon-reload (prints the would-run command)"; else bad "(d15) fake-root apply ran or mis-reported daemon-reload"; fi
printf '%s\n' "$OUT" | grep -q "systemctl reset-failed ensemble-upgrade-r-20261219-103311-7fea.service" && ok "(d16) apply prints the stale-transient-units reminder verbatim" || bad "(d16) apply missing the reset-failed reminder"

printf '\n== (e) second apply is a no-op ==\n'
OUT2="$(bash "$HELPER" --apply --root "$R" --install-dir "$I" 2>&1)"
RC2=$?
[ "$RC2" -eq 0 ] && ok "(e1) second apply exits 0" || bad "(e1) second apply rc=$RC2 (want 0)"
printf '%s\n' "$OUT2" | grep -q "nothing to remove" && ok "(e2) second apply says nothing to remove" || bad "(e2) second apply missing the nothing-to-remove message"
_cnt2="$(journal_event_count "$I/releases/state.json")"
[ "$_cnt2" = "2" ] && ok "(e3) the no-op run is still journaled (2 removal entries)" || bad "(e3) removal entries after re-run: $_cnt2 (want 2)"
_noop="$(python3 - "$I/releases/state.json" <<'PYEOF'
import json, sys
doc = json.load(open(sys.argv[1]))
hist = [e for e in (doc.get("history") or []) if e.get("event") == "legacy-views-unit-removed"]
print(hist[-1].get("detail", "") if hist else "")
PYEOF
)"
printf '%s\n' "$_noop" | grep -q "result=noop" && ok "(e4) the no-op entry records result=noop" || bad "(e4) no-op entry detail lacks result=noop: $_noop"

printf '\n== (f) non-root --apply on the real-root shape is refused ==\n'
MYUID="$(id -u 2>/dev/null || printf '?')"
if [ "$MYUID" = "0" ]; then
    # NEVER execute an apply against the real root from the suite: the leg is
    # skipped (not failed) on a root run — the uid gate itself cannot be
    # exercised without the real /etc placement, and the suite must not go
    # near it (W9 fence).
    ok "(f1) SKIPPED (root run): the non-root refusal leg must not execute against the real /etc placement"
    ok "(f2) SKIPPED (root run): same leg"
else
    mkdir -p "$SCRATCH/f-uid-install"
    OUTF="$(bash "$HELPER" --apply --install-dir "$SCRATCH/f-uid-install" 2>&1)"
    RCF=$?
    if [ "$RCF" -eq 78 ]; then ok "(f1) non-root apply on the real-root shape refused (78)"; else bad "(f1) rc=$RCF (want 78); output: $(printf '%s' "$OUTF" | head -3)"; fi
    printf '%s\n' "$OUTF" | grep -Eq "uid 0" && ok "(f2) refusal prints why (uid 0)" || bad "(f2) refusal lacks the uid reason: $(printf '%s' "$OUTF" | head -3)"
fi

printf '\n== (g) fake root without --install-dir is refused ==\n'
mkdir -p "$SCRATCH/no-install-root"
OUTG="$(bash "$HELPER" --dry-run --root "$SCRATCH/no-install-root" 2>&1)"
RCG=$?
[ "$RCG" -eq 78 ] && ok "(g1) fake root without --install-dir refused (78)" || bad "(g1) rc=$RCG (want 78)"
printf '%s\n' "$OUTG" | grep -q -- "--install-dir" && ok "(g2) refusal asks for --install-dir" || bad "(g2) refusal does not mention --install-dir"

printf '\n== (h) live-install fence → documented upgrade.log fallback ==\n'
# a live-SHAPED install dir (basename agents-ensemble) UNDER THE FAKE HOME:
# journal_splice.py's live-install fence refuses the out-of-pipeline splice
# (no pipeline lock) — the helper must take the documented fallback and must
# NOT write the typed entry.
I_H="$FAKE_HOME/agents-ensemble"
R_H="$SCRATCH/fence-root"
build_fixture "$R_H" "$I_H"
OUTH="$(bash "$HELPER" --apply --root "$R_H" --install-dir "$I_H" 2>&1)"
RCH=$?
[ "$RCH" -eq 0 ] && ok "(h1) apply with the live-shaped install dir exits 0 (removal still succeeded)" || bad "(h1) rc=$RCH (want 0)"
_fch="$(journal_event_count "$I_H/releases/state.json")"
[ "$_fch" = "0" ] && ok "(h2) the typed journal did NOT gain the entry (the live-install fence held)" || bad "(h2) typed entry landed despite the fence ($_fch entries)"
[ -f "$I_H/data/upgrade.log" ] && ok "(h3) the house upgrade log exists (the documented fallback)" || bad "(h3) upgrade.log fallback missing"
grep -q "legacy-views-unit-removed" "$I_H/data/upgrade.log" 2>/dev/null && ok "(h4) the fallback line carries the action verb" || bad "(h4) fallback line lacks the verb"
printf '%s\n' "$OUTH" | grep -q "live-install fence" && ok "(h5) the fallback is LOUD (the warning names the live-install fence)" || bad "(h5) fallback warning does not name the live-install fence"

printf '\n== (i) symlink wants-object preserves the link target ==\n'
R_I="$SCRATCH/link-root"; I_I="$SCRATCH/link-install"
build_fixture "$R_I" "$I_I"
TARGET_BEFORE="$(readlink "$R_I/etc/systemd/system/ensemble-main.service.wants/ensemble-views.service")"
bash "$HELPER" --apply --root "$R_I" --install-dir "$I_I" >/dev/null 2>&1
TARGET_BACKUP="$(readlink "$I_I/data/legacy-views-unit-backup"/*/etc/systemd/system/ensemble-main.service.wants/ensemble-views.service 2>/dev/null)"
[ "$TARGET_BEFORE" = "$TARGET_BACKUP" ] && ok "(i1) the backed-up link resolves to the SAME target" || bad "(i1) link target changed: '$TARGET_BEFORE' → '$TARGET_BACKUP'"

printf '\n== (j) drop-in dir with multiple members is fully cleared ==\n'
if [ ! -d "$SCRATCH/apply-root/etc/systemd/system/ensemble-views.service.d" ]; then
    ok "(j1) the drop-in dir itself is gone (both members were backed up first)"
else
    bad "(j1) the drop-in dir still exists"
fi
MEMBERS_BK="$(find "$I/data/legacy-views-unit-backup"/*/etc/systemd/system/ensemble-views.service.d -type f 2>/dev/null | grep -c . || true)"
[ "$MEMBERS_BK" = "2" ] && ok "(j2) both drop-in members backed up" || bad "(j2) drop-in members backed up: $MEMBERS_BK (want 2)"

printf '\n== (k) drop-in dotfile + spaced-name members ==\n'
R_K="$SCRATCH/dot-root"; I_K="$SCRATCH/dot-install"
build_fixture "$R_K" "$I_K"
printf 'hidden\n' > "$R_K/etc/systemd/system/ensemble-views.service.d/.override.conf"
chmod 640 "$R_K/etc/systemd/system/ensemble-views.service.d/.override.conf"
printf 'spaced\n' > "$R_K/etc/systemd/system/ensemble-views.service.d/99 with space.conf"
chmod 604 "$R_K/etc/systemd/system/ensemble-views.service.d/99 with space.conf"
OUTK="$(bash "$HELPER" --apply --root "$R_K" --install-dir "$I_K" 2>&1)"
RCK=$?
[ "$RCK" -eq 0 ] && ok "(k1) apply with a dotfile member exits 0 (was: exit 1 partial)" || bad "(k1) rc=$RCK (want 0); output: $(printf '%s' "$OUTK" | grep -E 'WARN|partial|removed objects' | head -4)"
if [ ! -d "$R_K/etc/systemd/system/ensemble-views.service.d" ]; then ok "(k2) the drop-in dir is fully removed (rmdir succeeded)"; else bad "(k2) the drop-in dir still exists"; fi
BK_K="$(ls -1d "$I_K"/data/legacy-views-unit-backup/* 2>/dev/null | head -1)"
_kmode="$(mode_of "$BK_K/etc/systemd/system/ensemble-views.service.d/.override.conf" 2>/dev/null)"
[ "$_kmode" = "640" ] && ok "(k3) dotfile .override.conf backed up with mode preserved (640)" || bad "(k3) dotfile backup missing/wrong mode (got '$_kmode', want 640)"
_smode="$(mode_of "$BK_K/etc/systemd/system/ensemble-views.service.d/99 with space.conf" 2>/dev/null)"
[ "$_smode" = "604" ] && ok "(k4) spaced-name member backed up with mode preserved (604)" || bad "(k4) spaced-name member backup missing/wrong mode (got '$_smode', want 604)"
_kcnt="$(find "$BK_K/etc/systemd/system/ensemble-views.service.d" -maxdepth 1 -type f 2>/dev/null | grep -c . || true)"
[ "$_kcnt" = "4" ] && ok "(k5) all four drop-in members backed up (2 fixture + dotfile + spaced)" || bad "(k5) drop-in members backed up: $_kcnt (want 4)"
_kdetail="$(python3 - "$I_K/releases/state.json" <<'PYEOF'
import json, sys
doc = json.load(open(sys.argv[1]))
hist = [e for e in (doc.get("history") or []) if e.get("event") == "legacy-views-unit-removed"]
print(hist[-1].get("detail", "") if hist else "")
PYEOF
)"
printf '%s\n' "$_kdetail" | grep -q "result=removed" && ok "(k6) the journal entry records result=removed" || bad "(k6) journal detail lacks result=removed: $_kdetail"

printf '\n== (l) backup dir collision: never reuse an existing dir ==\n'
R_L="$SCRATCH/coll-root"; I_L="$SCRATCH/coll-install"
build_fixture "$R_L" "$I_L"
SEEDED="$I_L/data/legacy-views-unit-backup/20260101T000000Z-777"
mkdir -p "$SEEDED"
printf 'sentinel\n' > "$SEEDED/SENTINEL"
OUTL="$(RMVU_BACKUP_TS=20260101T000000Z RMVU_BACKUP_SUFFIX=777 bash "$HELPER" --apply --root "$R_L" --install-dir "$I_L" 2>&1)"
RCL=$?
[ "$RCL" -eq 0 ] && ok "(l1) apply with a colliding would-be dir exits 0" || bad "(l1) rc=$RCL (want 0)"
printf '%s\n' "$OUTL" | grep -q "20260101T000000Z-777-1" && ok "(l2) the run bumped to a new dir (…-777-1), never reusing the seeded one" || bad "(l2) no bumped backup dir in the output: $(printf '%s' "$OUTL" | grep 'backup dir' | head -1)"
[ -f "$SEEDED/SENTINEL" ] && [ "$(ls -1A "$SEEDED" | grep -c . || true)" = "1" ] && ok "(l3) the pre-existing dir is untouched (sentinel only)" || bad "(l3) the pre-existing dir was written into: $(ls -1A "$SEEDED" | tr '\n' ' ')"
case "$(basename "$BK")" in
    [0-9]*T[0-9]*Z-*) ok "(l4) the default-run backup dir NAME shape is <UTC ts>-<suffix> ($(basename "$BK"))" ;;
    *)                bad "(l4) unexpected backup dir name: $(basename "$BK")" ;;
esac

printf '\n== %d passed, %d failed ==\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
