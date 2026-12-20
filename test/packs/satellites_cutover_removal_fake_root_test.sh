#!/usr/bin/env bash
# test/packs/satellites_cutover_removal_fake_root_test.sh
#
# Pack:    satellites_cutover_removal_fake_root_test
# Type:    fenced real-helper proof against a FAKE ROOT (never /etc)
# Limit:   internal `timeout 240` around the proof body; caller wraps `timeout 300`.
#
# VERIFIES (cutover v2 brief, item 2) the operator removal helper
# scripts/upgrade/remove_legacy_views_unit.sh against a fake root:
#   * the five placement objects are built under a mktemp root + fake install,
#     with decoys that must stay byte-identical;
#   * a PATH tripwire (systemctl/systemd-run/kill/pkill/killall) proves the
#     helper stops/disables/signals/reloads NOTHING;
#   * --dry-run touches nothing (sha256 manifest before == after);
#   * --apply removes the five, backs them up (modes + symlinks), prints the
#     RESTORE MANIFEST, and journals the typed `legacy-views-unit-removed`;
#   * a second --apply is a no-op (exit 0);
#   * the manifest's restore commands really restore (sha256 set equal).
#
# NOTATION: __VIEWS__ = the legacy unit/wrapper name; __MAIN__ = the main unit
# name; __INSTALL__ = the live install dir name. The real names appear ONLY in
# this file and in the fake-root layout it builds.
#
# FENCES: never /etc; never the live satellite / the legacy unit; no REAL
# systemctl verbs (tripwire); no product edits; no commits; .env never read.
# Every rm sits behind the exact-prefix escape guard.
#
# Usage: bash test/packs/satellites_cutover_removal_fake_root_test.sh [--help]

set -u

PROD_VIEWS_UNIT="ensemble-views.service"
PROD_MAIN_UNIT="ensemble-main.service"
PROD_INSTALL_NAME="agents-ensemble"

if [ "${1:-}" = "--help" ] || [ "${1:-}" = "-h" ]; then
    sed -n '2,40p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
fi

ROOT_WT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)" || { echo "RESULT: FAIL"; exit 1; }
WT="$ROOT_WT"
HELPER="$WT/scripts/upgrade/remove_legacy_views_unit.sh"
EVID="$WT/.ephemeral/tester/EVIDENCE/2026-12-19-satellites-cutover-verify/removal"

MARKER="${NC12_RESULT_MARKER:-/tmp/satellites_cutover_result_marker.$$}"
PASS=0
FAIL=0
R=""
I=""
OUT=""
SHIM=""
TRIP_LOG=""

say()  { printf '%s\n' "$*"; }
check() {  # check <label> <0|1>
    if [ "$2" -eq 0 ]; then PASS=$((PASS + 1)); say "  PASS: $1"; else FAIL=$((FAIL + 1)); say "  FAIL: $1"; fi
}
escape_guard() {
    case "$1" in
        /tmp/satellites_cutover_*) rm -rf "$1" ;;
        *) echo "[fence] REFUSED rm of $1" >&2 ;;
    esac
}
sha_of() { sha256sum "$1" 2>/dev/null | awk '{print $1}'; }
mode_of() { stat -c '%a' "$1" 2>/dev/null; }
manifest_of() {  # sha256 manifest over a tree (paths relative), sorted
    ( cd "$1" 2>/dev/null && find . \( -type f -o -type l \) -print0 2>/dev/null \
        | sort -z | xargs -0 -r sha256sum 2>/dev/null )
}

do_cleanup() {
    if [ -n "$SHIM" ]; then escape_guard "$SHIM"; fi
    if [ -n "$R" ]; then escape_guard "$R"; fi
    if [ -n "$I" ]; then escape_guard "$I"; fi
    if [ -n "$OUT" ]; then escape_guard "$OUT"; fi
    local units
    units="$(XDG_RUNTIME_DIR="/run/user/$(id -u)" \
             DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus" \
             /usr/bin/systemctl --user list-units 'ensemble-satellite-*' --all --no-legend --plain 2>/dev/null | grep -c . || true)"
    say "CLEANUP: $([ "${units:-0}" = "0" ] && echo CLEAN || echo "DIRTY loaded-satellite-units=$units") fake-root-and-shim-removed"
}

build_fixture() {  # build_fixture <root> <install>
    local root="$1" install="$2"
    mkdir -p "$root/etc/systemd/system/$PROD_VIEWS_UNIT.d" \
             "$root/etc/systemd/system/$PROD_MAIN_UNIT.wants" \
             "$install/scripts/systemd" "$install/releases" "$install/data"
    # ── the five placement objects ──────────────────────────────────
    printf '# legacy unit fixture\n[Unit]\nDescription=fake-root fixture\n' >"$root/etc/systemd/system/$PROD_VIEWS_UNIT"
    chmod 644 "$root/etc/systemd/system/$PROD_VIEWS_UNIT"
    printf '# override fixture\n[Service]\nEnvironment=X=1\n' >"$root/etc/systemd/system/$PROD_VIEWS_UNIT.d/override.conf"
    chmod 644 "$root/etc/systemd/system/$PROD_VIEWS_UNIT.d/override.conf"
    printf '# second drop-in\n[Service]\nEnvironment=Y=2\n' >"$root/etc/systemd/system/$PROD_VIEWS_UNIT.d/10-extra.conf"
    chmod 600 "$root/etc/systemd/system/$PROD_VIEWS_UNIT.d/10-extra.conf"
    # (a) DOTFILE drop-in member: the shell glob "$dir"/* would SKIP it — the
    # helper's find -print0 loop must list/back-up/remove it like the others.
    DOTFILE_CONTENT='# hidden drop-in (dotfile)\n[Service]\nEnvironment=DOT=1\n'
    printf '%b' "$DOTFILE_CONTENT" >"$root/etc/systemd/system/$PROD_VIEWS_UNIT.d/.override.conf"
    chmod 600 "$root/etc/systemd/system/$PROD_VIEWS_UNIT.d/.override.conf"
    ln -s "$root/etc/systemd/system/$PROD_VIEWS_UNIT" "$root/etc/systemd/system/$PROD_MAIN_UNIT.wants/$PROD_VIEWS_UNIT"
    printf '#!/bin/bash\n# wrapper fixture\nexec /bin/true\n' >"$install/scripts/systemd/ensemble-views"
    chmod 755 "$install/scripts/systemd/ensemble-views"
    # ── decoys: must stay untouched ─────────────────────────────────
    printf '# unrelated unit\n[Unit]\nDescription=decoy\n' >"$root/etc/systemd/system/ensemble-unrelated.service"
    mkdir -p "$root/etc/systemd/system/ensemble-unrelated.service.d"
    printf '# unrelated drop-in\n' >"$root/etc/systemd/system/ensemble-unrelated.service.d/unrelated.conf"
    ln -s "$root/etc/systemd/system/ensemble-unrelated.service" "$root/etc/systemd/system/$PROD_MAIN_UNIT.wants/ensemble-unrelated.service"
    printf '#!/bin/bash\n# unrelated wrapper\n' >"$install/scripts/systemd/unrelated-wrapper"
    # the unit COPY under the install: NOT targeted by the helper → a decoy
    printf '# install-side copy of the unit (decoy: not targeted)\n' >"$install/scripts/systemd/$PROD_VIEWS_UNIT"
    printf 'marker-payload-0123456789\n' >"$install/MARKER.txt"
    # a VALID journal at the helper's typed destination (the journal_init shape)
    printf '%s\n' '{"current":null,"previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}' \
        >"$install/releases/state.json"
}

build_tripwire() {  # shims that LOG their argv and exit 97
    SHIM="$(mktemp -d /tmp/satellites_cutover_shim_XXXXXX)"
    TRIP_LOG="$OUT/tripwire.log"
    : >"$TRIP_LOG"
    local name
    for name in systemctl systemd-run kill pkill killall; do
        cat >"$SHIM/$name" <<EOF
#!/bin/bash
printf '%s %s\n' "$name" "\$*" >>"$TRIP_LOG"
exit 97
EOF
        chmod 755 "$SHIM/$name"
    done
}

run_helper() {  # run_helper <tag> <args...>  → stdout+stderr in $R/out.<tag>
    local tag="$1"; shift
    PATH="$SHIM:/usr/local/bin:/usr/bin:/bin" \
    HOME="$R/fakehome" \
    timeout 120 bash "$HELPER" "$@" >"$OUT/out.$tag" 2>&1
    local rc=$?
    echo "$rc" >"$OUT/rc.$tag"
    return "$rc"
}

proof_body() {
    trap 'do_cleanup' EXIT
    trap 'do_cleanup; touch "$MARKER" 2>/dev/null; exit 124' TERM INT
    export XDG_RUNTIME_DIR="/run/user/$(id -u)"
    export DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus"
    mkdir -p "$EVID"
    say "[cutover] WT=$WT"
    say "[cutover] HELPER=$HELPER"
    if [ ! -f "$HELPER" ]; then say "RESULT: FAIL"; say "reason: helper missing"; touch "$MARKER"; exit 1; fi

    R="$(mktemp -d /tmp/satellites_cutover_fake_XXXXXX)" || { say "RESULT: FAIL"; exit 1; }
    OUT="$(mktemp -d /tmp/satellites_cutover_out_XXXXXX)" || { say "RESULT: FAIL"; exit 1; }
    I="$R/$PROD_INSTALL_NAME-fake-install"
    mkdir -p "$R/fakehome" "$R/etc/systemd/system"
    build_fixture "$R" "$I"
    build_tripwire

    # ── OBJECTS ──────────────────────────────────────────────────────
    say "OBJECTS:"
    local objects_count
    objects_count="$(find "$R" -mindepth 1 -maxdepth 1 2>/dev/null | wc -l)"
    find "$R" -path "$R/fakehome" -prune -o \( -type f -o -type l \) -print 2>/dev/null \
        | sed "s|$R|<R>|" | sort | tee "$EVID/objects.txt" | while IFS= read -r ln; do say "  $ln"; done
    say "OBJECTS-COUNT: files+links under <R> = $(grep -c . "$EVID/objects.txt")  dotfile_listed=$(grep -c '\.override\.conf' "$EVID/objects.txt")"
    local dotfile_sha_before
    dotfile_sha_before="$(sha_of "$R/etc/systemd/system/$PROD_VIEWS_UNIT.d/.override.conf")"
    local target_manifest_before
    target_manifest_before="$(manifest_of "$R/etc/systemd/system")"
    local install_manifest_before
    install_manifest_before="$(manifest_of "$I")"

    # ── DRY-RUN ──────────────────────────────────────────────────────
    run_helper dry --dry-run --root "$R" --install-dir "$I"
    local dry_rc; dry_rc="$(cat "$OUT/rc.dry")"
    local after_manifest
    after_manifest="$(manifest_of "$R/etc/systemd/system")"
    local install_after
    install_after="$(manifest_of "$I")"
    say "NOCHANGE: dry_run_rc=$dry_rc etc_manifest_unchanged=$([ "$target_manifest_before" = "$after_manifest" ] && echo yes || echo NO) install_manifest_unchanged=$([ "$install_manifest_before" = "$install_after" ] && echo yes || echo NO) backup_dir_created=$([ -d "$I/data/legacy-views-unit-backup" ] && echo YES || echo no)"
    check "dry-run exits 0 (rc=$dry_rc)" "$([ "$dry_rc" = 0 ] && echo 0 || echo 1)"
    check "dry-run changed nothing under the fake root" "$([ "$target_manifest_before" = "$after_manifest" ] && echo 0 || echo 1)"
    check "dry-run changed nothing under the fake install" "$([ "$install_manifest_before" = "$install_after" ] && echo 0 || echo 1)"
    check "dry-run created NO backup dir" "$([ ! -d "$I/data/legacy-views-unit-backup" ] && echo 0 || echo 1)"
    check "dry-run tripwire log EMPTY" "$([ ! -s "$TRIP_LOG" ] && echo 0 || echo 1)"

    # ── (b) BACKUP-DIR COLLISION seeding ─────────────────────────────
    # The helper names the backup dir <UTC ts>-<suffix> (RMVU_BACKUP_TS /
    # RMVU_BACKUP_SUFFIX are TEST SEAMS, header lines ~60) and BUMPS past any
    # existing dir (…-1, …-2, …). Seed EXACTLY the would-be dir with a sentinel:
    # --apply must bump to …-1 and leave the seeded dir byte-identical.
    local SEEDED="$I/data/legacy-views-unit-backup/20260101T000000Z-777"
    mkdir -p "$SEEDED"
    printf 'sentinel\n' >"$SEEDED/SENTINEL"
    local seeded_sha; seeded_sha="$(sha_of "$SEEDED/SENTINEL")"

    # ── APPLY (with the seam; the collision makes the helper bump) ────
    PATH="$SHIM:/usr/local/bin:/usr/bin:/bin" \
    HOME="$R/fakehome" \
    RMVU_BACKUP_TS=20260101T000000Z RMVU_BACKUP_SUFFIX=777 \
    timeout 120 bash "$HELPER" --apply --root "$R" --install-dir "$I" \
        >"$OUT/out.apply" 2>&1
    echo "$?" >"$OUT/rc.apply"
    local apply_rc; apply_rc="$(cat "$OUT/rc.apply")"
    say "APPLY: rc=$apply_rc"
    check "apply exits 0 (rc=$apply_rc)" "$([ "$apply_rc" = 0 ] && echo 0 || echo 1)"
    local BK_EXPECTED="$I/data/legacy-views-unit-backup/20260101T000000Z-777"
    local BK_BUMPED="$I/data/legacy-views-unit-backup/20260101T000000Z-777-1"
    # five gone
    local gone_ok=1 p gone_notes=""
    for p in "$R/etc/systemd/system/$PROD_VIEWS_UNIT" \
             "$R/etc/systemd/system/$PROD_VIEWS_UNIT.d" \
             "$R/etc/systemd/system/$PROD_MAIN_UNIT.wants/$PROD_VIEWS_UNIT" \
             "$I/scripts/systemd/ensemble-views"; do
        if [ -e "$p" ] || [ -L "$p" ]; then gone_ok=0; gone_notes="$gone_notes still-present:$p"; fi
    done
    [ -z "$gone_notes" ] || say "  $gone_notes"
    if [ "$gone_ok" -eq 1 ]; then check "the five placement objects are gone" 0; else check "the five placement objects are gone" 1; fi
    # decoys intact
    local decoy_ok=1 decoy_notes=""
    for p in "$R/etc/systemd/system/ensemble-unrelated.service" \
             "$R/etc/systemd/system/ensemble-unrelated.service.d/unrelated.conf" \
             "$R/etc/systemd/system/$PROD_MAIN_UNIT.wants/ensemble-unrelated.service" \
             "$I/scripts/systemd/unrelated-wrapper" \
             "$I/scripts/systemd/$PROD_VIEWS_UNIT" \
             "$I/MARKER.txt"; do
        if [ ! -e "$p" ] && [ ! -L "$p" ]; then decoy_ok=0; decoy_notes="$decoy_notes missing:$p"; fi
    done
    [ -z "$decoy_notes" ] || say "  $decoy_notes"
    if [ "$decoy_ok" -eq 1 ]; then check "all decoys intact (incl. the install-side unit copy)" 0; else check "all decoys intact (incl. the install-side unit copy)" 1; fi
    check "decoy marker byte-identical" \
        "$([ "$(sha_of "$I/MARKER.txt")" = "$(printf 'marker-payload-0123456789\n' | sha256sum | awk '{print $1}')" ] && echo 0 || echo 1)"
    # backup dir + modes + symlinks (+ the collision bump verdict)
    local BK
    BK="$(ls -1d "$I"/data/legacy-views-unit-backup/*/ 2>/dev/null | head -1)"
    say "BACKUP: $BK"
    say "COLLISION: seeded_dir=$SEEDED bumped_to=$BK bump_observed=$([ "$BK" = "$BK_BUMPED/" ] && echo yes || echo NO) marker_untouched=$([ "$(sha_of "$SEEDED/SENTINEL")" = "$seeded_sha" ] && [ "$(ls -1A "$SEEDED")" = "SENTINEL" ] && echo yes || echo NO)"
    check "collision: the seeded dir was NOT reused" "$([ "$(basename "$BK")" != "20260101T000000Z-777" ] && echo 0 || echo 1)"
    check "collision: the helper bumped to …-1" "$([ "$(basename "$BK")" = "20260101T000000Z-777-1" ] && echo 0 || echo 1)"
    check "collision: the seeded sentinel is untouched (sha + only member)"         "$([ "$(sha_of "$SEEDED/SENTINEL")" = "$seeded_sha" ] && echo 0 || echo 1)"
    check "collision: the seeded dir holds ONLY the sentinel"         "$([ "$(ls -1A "$SEEDED" | grep -c .)" = "1" ] && echo 0 || echo 1)"
    if [ -n "$BK" ]; then
        ( cd "$BK" && find . \( -type f -o -type l \) -exec stat -c '%a %F %n' {} \; 2>/dev/null | sort ) \
            | tee "$EVID/backup-stat.txt" | while IFS= read -r ln; do say "  $ln"; done
        ( ls -laR "$BK" 2>/dev/null ) >"$EVID/backup-ls.txt"
    fi
    check "backup dir created" "$([ -n "$BK" ] && [ -d "$BK" ] && echo 0 || echo 1)"
    check "backup: unit file mode preserved (644)" \
        "$([ "$(mode_of "$BK/etc/systemd/system/$PROD_VIEWS_UNIT")" = "644" ] && echo 0 || echo 1)"
    check "backup: 10-extra.conf mode preserved (600)" \
        "$([ "$(mode_of "$BK/etc/systemd/system/$PROD_VIEWS_UNIT.d/10-extra.conf")" = "600" ] && echo 0 || echo 1)"
    local dotfile_listed backup_mode restored_sha
    dotfile_listed="$(grep -c '\.override\.conf' "$EVID/objects.txt")"
    backup_mode="$(mode_of "$BK/etc/systemd/system/$PROD_VIEWS_UNIT.d/.override.conf" 2>/dev/null)"
    restored_sha="$(sha_of "$BK/etc/systemd/system/$PROD_VIEWS_UNIT.d/.override.conf")"
    say "DOTFILE: object_listed=$([ "$dotfile_listed" -ge 1 ] && echo yes || echo no) backup_mode=${backup_mode:-<missing>} backup_sha=$restored_sha"
    check "backup: DOTFILE .override.conf present with mode 600" \
        "$([ "$backup_mode" = "600" ] && echo 0 || echo 1)"
    check "backup: wants object preserved AS A SYMLINK" \
        "$([ -L "$BK/etc/systemd/system/$PROD_MAIN_UNIT.wants/$PROD_VIEWS_UNIT" ] && echo 0 || echo 1)"
    check "backup: wrapper mode preserved (755)" \
        "$([ "$(mode_of "$BK/install/scripts/systemd/ensemble-views")" = "755" ] && echo 0 || echo 1)"
    # RESTORE MANIFEST verbatim
    say "MANIFEST (verbatim from $BK/RESTORE-MANIFEST.txt):"
    if [ -f "$BK/RESTORE-MANIFEST.txt" ]; then
        cat "$BK/RESTORE-MANIFEST.txt" | tee "$EVID/restore-manifest.txt" | while IFS= read -r ln; do say "  | $ln"; done
    fi
    check "RESTORE MANIFEST exists and names the objects" \
        "$([ -f "$BK/RESTORE-MANIFEST.txt" ] && grep -q "$PROD_VIEWS_UNIT" "$BK/RESTORE-MANIFEST.txt" && echo 0 || echo 1)"
    # JOURNAL verbatim
    say "JOURNAL: typed destination $I/releases/state.json"
    local jline
    jline="$("$WT/.venv/bin/python" - "$I/releases/state.json" <<'PYEOF' 2>/dev/null
import json, sys
doc = json.load(open(sys.argv[1]))
hist = doc.get("history") or []
for e in hist:
    if e.get("event") == "legacy-views-unit-removed":
        print(json.dumps(e, sort_keys=True))
PYEOF
)"
    [ -n "$jline" ] || jline="$(python3 - "$I/releases/state.json" <<'PYEOF' 2>/dev/null
import json, sys
doc = json.load(open(sys.argv[1]))
for e in (doc.get("history") or []):
    if e.get("event") == "legacy-views-unit-removed":
        print(json.dumps(e, sort_keys=True))
PYEOF
)"
    say "  | $jline"
    printf '%s\n' "$jline" >"$EVID/journal-entry.txt"
    check "typed journal line carries legacy-views-unit-removed" \
        "$(printf '%s' "$jline" | grep -q '"event": "legacy-views-unit-removed"' && echo 0 || echo 1)"
    check "typed journal detail records result=removed" \
        "$(printf '%s' "$jline" | grep -q 'result=removed' && echo 0 || echo 1)"
    if [ -f "$I/data/upgrade.log" ]; then
        say "JOURNAL: fallback upgrade.log present:"
        cat "$I/data/upgrade.log" | tee "$EVID/upgrade-log.txt" | while IFS= read -r ln; do say "  | $ln"; done
    fi
    check "tripwire log EMPTY after apply" "$([ ! -s "$TRIP_LOG" ] && echo 0 || echo 1)"
    say "TRIPWIRE: $([ ! -s "$TRIP_LOG" ] && echo 'empty (no systemctl/systemd-run/kill/pkill/killall call)' || cat "$TRIP_LOG")"

    # ── SECOND APPLY = NOOP ─────────────────────────────────────────
    run_helper apply2 --apply --root "$R" --install-dir "$I"
    local apply2_rc; apply2_rc="$(cat "$OUT/rc.apply2")"
    local noop_line
    noop_line="$(grep -E "nothing to remove" "$OUT/out.apply2" | head -1)"
    say "NOOP: rc=$apply2_rc | $noop_line"
    check "second apply exits 0" "$([ "$apply2_rc" = 0 ] && echo 0 || echo 1)"
    check "second apply says nothing to remove" "$(printf '%s' "$noop_line" | grep -q "nothing to remove" && echo 0 || echo 1)"

    # ── RESTORE really restores ─────────────────────────────────────
    local restore_ok=1 cmd
    if [ -n "$BK" ] && [ -f "$BK/RESTORE-MANIFEST.txt" ]; then
        # execute the manifest's cp -a lines (sudo stripped), plus the documented
        # drop-in dir recipe; guard: only paths under our fake root/install.
        # the manifest's dir recipe: mkdir FIRST, then the member copies
        if [ -d "$BK/etc/systemd/system/$PROD_VIEWS_UNIT.d" ]; then
            mkdir -p "$R/etc/systemd/system/$PROD_VIEWS_UNIT.d" || restore_ok=0
            cp -a "$BK/etc/systemd/system/$PROD_VIEWS_UNIT.d/." "$R/etc/systemd/system/$PROD_VIEWS_UNIT.d/" || restore_ok=0
        fi
        while IFS= read -r cmd; do
            case "$cmd" in
                *"sudo cp -a"*)
                    cmd="${cmd#*sudo }"; cmd="${cmd%%   #*}"
                    case "$cmd" in
                        *"$R"*|*"$I"*) eval "$cmd" || restore_ok=0 ;;
                        *) say "  [restore guard] refused: $cmd"; restore_ok=0 ;;
                    esac
                    ;;
            esac
        done <"$BK/RESTORE-MANIFEST.txt"
    else
        restore_ok=0
    fi
    local target_manifest_after
    target_manifest_after="$(manifest_of "$R/etc/systemd/system")"
    local install_manifest_after
    install_manifest_after="$(manifest_of "$I")"
    say "RESTORE: etc_manifest_equal=$([ "$target_manifest_before" = "$target_manifest_after" ] && echo yes || echo NO)"
    say "RESTORE: install_manifest_equal=$([ "$install_manifest_before" = "$install_manifest_after" ] && echo yes || echo NO) (backup dir excluded below)"
    # the install manifest now also contains the backup dir + upgrade.log state;
    # compare only the restored objects' sha256 against their pre-removal values.
    local obj_ok=1 p before after
    for p in "$R/etc/systemd/system/$PROD_VIEWS_UNIT" \
             "$R/etc/systemd/system/$PROD_VIEWS_UNIT.d/override.conf" \
             "$R/etc/systemd/system/$PROD_VIEWS_UNIT.d/10-extra.conf" \
             "$R/etc/systemd/system/$PROD_VIEWS_UNIT.d/.override.conf" \
             "$I/scripts/systemd/ensemble-views"; do
        after="$(sha_of "$p")"
        before="$(printf '%s\n' "$target_manifest_before" | awk -v p="${p#./}" '$2 == p {print $1}' | head -1)"
        [ -n "$before" ] || before="$(printf '%s\n' "$install_manifest_before" | awk -v p="install/${p#"$I"/}" '$2 == p {print $1}' | head -1)"
        [ -n "$after" ] && [ "$before" = "$after" ] || { obj_ok=0; say "  restore mismatch: $p before=$before after=$after"; }
    done
    check "restore: the five regular-file objects byte-identical (sha256, incl. the dotfile)" "$obj_ok"
    check "restore: wants symlink target preserved" \
        "$([ "$(readlink "$R/etc/systemd/system/$PROD_MAIN_UNIT.wants/$PROD_VIEWS_UNIT" 2>/dev/null)" = "$R/etc/systemd/system/$PROD_VIEWS_UNIT" ] && echo 0 || echo 1)"
    check "restore: drop-in modes preserved (644/600)" \
        "$([ "$(mode_of "$R/etc/systemd/system/$PROD_VIEWS_UNIT.d/override.conf")" = "644" ] && [ "$(mode_of "$R/etc/systemd/system/$PROD_VIEWS_UNIT.d/10-extra.conf")" = "600" ] && echo 0 || echo 1)"
    local dotfile_restored_sha
    dotfile_restored_sha="$(sha_of "$R/etc/systemd/system/$PROD_VIEWS_UNIT.d/.override.conf" 2>/dev/null)"
    say "DOTFILE: restored_mode=$(mode_of "$R/etc/systemd/system/$PROD_VIEWS_UNIT.d/.override.conf" 2>/dev/null) restored_sha_equal=$([ "$dotfile_restored_sha" = "$dotfile_sha_before" ] && echo yes || echo NO) (before=$dotfile_sha_before)"
    check "restore: DOTFILE .override.conf restored byte-identical with mode 600" \
        "$([ "$dotfile_restored_sha" = "$dotfile_sha_before" ] && [ "$(mode_of "$R/etc/systemd/system/$PROD_VIEWS_UNIT.d/.override.conf")" = "600" ] && echo 0 || echo 1)"

    # ── final tripwire census ──────────────────────────────────────
    say "TRIPWIRE (final): $([ ! -s "$TRIP_LOG" ] && echo empty || cat "$TRIP_LOG")"

    if [ "$FAIL" -eq 0 ]; then
        say "RESULT: PASS"
        touch "$MARKER"
        return 0
    fi
    say "RESULT: FAIL ($FAIL failed, $PASS passed)"
    touch "$MARKER"
    return 1
}

if [ "${1:-}" = "--proof-internal" ]; then
    proof_body
    exit $?
fi

NC12_RESULT_MARKER="$MARKER" timeout 240 bash "$0" --proof-internal
rc=$?
if [ "$rc" -eq 124 ] && [ ! -e "$MARKER" ]; then
    echo "RESULT: TIMEOUT"
    exit 124
fi
rm -f "$MARKER" 2>/dev/null
exit "$rc"
