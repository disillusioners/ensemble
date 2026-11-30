#!/usr/bin/env bash
# mirror-refresh.sh — HOST-side refresh of the local advisory snapshot:
# the OSV Go advisory zip -> $HOME/.cache/osv-go-db (flat <ID>.json layout),
# the trivy DB via `trivy image --download-db-only`, and a freshness stamp.
#
# Exit codes:
#   0 = verified and stamped (a no-op refresh — nothing downloaded — still
#       exits 0: the artifact was verified fresh)
#   2 = usage / environment error (curl or unzip missing)
#   3 = download failed / no egress / snapshot implausible / trivy refresh
#       failed / trivy DB not fresh after the refresh — NOTHING is swapped
#       and NO stamp is written (loud, never a half-written snapshot)
#
# FENCES:
#   - This script is HOST-side: it REFUSES without egress (exit 3). It must
#     NEVER be used to give an agent lane network access, and it never
#     opens egress itself — it only uses whatever the invoking host has.
#   - Writes ONLY inside the cache dirs: the OSV dir, the stamp dir and the
#     staging dir under $HOME/.cache/security-audit. NEVER the trivy
#     metadata.json itself — trivy alone writes it, and a no-op refresh
#     must leave that artifact BYTE-IDENTICAL.
#     Download -> temp dir -> validate -> ATOMIC SWAP -> stamp.
#
# PROVEN 2026-11-30 (live host refresh under the deployed plist PATH; the
# trivy download leg under the module-F scoped DOCKER_CONFIG): the DEFAULT
# OSV URL downloaded its bundle, the bundle unpacked to a FLAT <ID>.json
# layout (no nested directory), all 10,077 entries validated, and the swap
# was atomic (live stamp: osv_entry_count 10077, osv_sha256 af38a170…).
#
# Overridable paths:
#   SECURITY_AUDIT_OSV_URL      default https://osv-vulnerabilities.storage.googleapis.com/Go/all.zip
#                               (default-URL bundle PROVEN 2026-11-30 — see above)
#   SECURITY_AUDIT_OSV_DIR      default $HOME/.cache/osv-go-db
#   SECURITY_AUDIT_TRIVY_DB_DIR default $HOME/.cache/trivy-db
#   SECURITY_AUDIT_STAMP        default $HOME/.cache/security-audit/freshness.json
#   SECURITY_AUDIT_MIN_OSV_ENTRIES  default 1000
#   plus the four *_BIN tool overrides documented in provision.sh

set -euo pipefail

OSV_URL="${SECURITY_AUDIT_OSV_URL:-https://osv-vulnerabilities.storage.googleapis.com/Go/all.zip}"
OSV_DIR="${SECURITY_AUDIT_OSV_DIR:-$HOME/.cache/osv-go-db}"
TRIVY_DB_DIR="${SECURITY_AUDIT_TRIVY_DB_DIR:-$HOME/.cache/trivy-db}"
STAMP="${SECURITY_AUDIT_STAMP:-$HOME/.cache/security-audit/freshness.json}"
MIN_ENTRIES="${SECURITY_AUDIT_MIN_OSV_ENTRIES:-1000}"
STAGING_BASE="${SECURITY_AUDIT_STAGING_DIR:-$HOME/.cache/security-audit}"

# --- helpers (mirrored from provision.sh; scripts stay standalone) ---------

tool_lookup() {
    _tl_env="${1:-}"; _tl_name="${2:-}"; _tl_default="${3:-}"
    if [ -n "$_tl_env" ] && [ -x "$_tl_env" ]; then
        printf '%s\n' "$_tl_env"; return 0
    fi
    if [ -n "$_tl_default" ] && [ -x "$_tl_default" ]; then
        printf '%s\n' "$_tl_default"; return 0
    fi
    command -v "$_tl_name" 2>/dev/null || return 1
}

sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | cut -d' ' -f1
    else
        shasum -a 256 "$1" | cut -d' ' -f1
    fi
}

# json_escape — minimal JSON string escaping for values we emit.
json_escape() {
    printf '%s' "${1:-}" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' | tr -d '\n\r\t'
}

fail3() {
    echo "REFUSAL (exit 3): $1" >&2
    exit 3
}

# Anchored version parsers (mirrored from provision.sh/precondition.sh) —
# each binds the tool's OWN output shape, never a greedy digit run (the
# greedy `s/.*\([0-9][0-9][0-9.]*\).*/\1/p` grabbed the RIGHTMOST digit run
# per line and mis-stamped go "64" / govulncheck "10.0" / gitleaks "30.1" /
# trivy "76.2").
go_version_of() {
    "$1" version 2>/dev/null | sed -n 's/^go version go\([0-9][0-9.]*\) .*/\1/p'
}
govulncheck_version_of() {
    "$1" -version 2>/dev/null | sed -n 's/^Scanner: govulncheck@\([^ ]*\)$/\1/p'
}
gitleaks_version_of() {
    "$1" version 2>/dev/null | tail -n 1 | tr -d '[:space:]'
}
trivy_version_of() {
    "$1" --version 2>/dev/null | sed -n 's/^Version: \([0-9][0-9.]*\)$/\1/p'
}

# tool_version_or_null <bin> <go|govulncheck|gitleaks|trivy> — anchored
# parse via the mirrored parsers; null when the bin is empty or the parser
# yields nothing.
tool_version_or_null() {
    _tv_bin="${1:-}"; _tv_kind="${2:-}"
    if [ -z "$_tv_bin" ]; then
        printf 'null'; return 0
    fi
    case "$_tv_kind" in
        go)          _tv_v="$(go_version_of "$_tv_bin" || true)" ;;
        govulncheck) _tv_v="$(govulncheck_version_of "$_tv_bin" || true)" ;;
        gitleaks)    _tv_v="$(gitleaks_version_of "$_tv_bin" || true)" ;;
        trivy)       _tv_v="$(trivy_version_of "$_tv_bin" || true)" ;;
        *)           _tv_v="" ;;
    esac
    if [ -n "$_tv_v" ]; then printf '"%s"' "$(json_escape "$_tv_v")"; else printf 'null'; fi
}

# rfc3339_epoch <ts> -> epoch seconds on stdout (empty on parse failure).
# Trivy's metadata.json carries NextUpdate as an RFC3339 timestamp that may
# include fractional seconds; strip them before asking the local date(1).
# (Mirrored from precondition.sh; the `|| true` guards keep a parse failure
# from aborting under set -euo pipefail BEFORE the guard can speak.)
rfc3339_epoch() {
    _re_ts="${1:-}"
    [ -n "$_re_ts" ] || return 1
    _re_base="${_re_ts%%.*}"
    _re_base="${_re_base%Z}"
    _re_e="$(date -u -d "$_re_base" +%s 2>/dev/null || true)"
    if [ -n "$_re_e" ]; then printf '%s\n' "$_re_e"; return 0; fi
    _re_e="$(date -j -u -f "%Y-%m-%dT%H:%M:%S" "$_re_base" +%s 2>/dev/null || true)"
    if [ -n "$_re_e" ]; then printf '%s\n' "$_re_e"; return 0; fi
    return 1
}

# --- preflight -------------------------------------------------------------

command -v curl >/dev/null 2>&1 || {
    echo "REFUSAL: curl is required for the snapshot download" >&2
    exit 2
}
command -v unzip >/dev/null 2>&1 || {
    echo "REFUSAL: unzip is required to unpack the OSV bundle" >&2
    exit 2
}

TRIVY_BIN="$(tool_lookup "${SECURITY_AUDIT_TRIVY_BIN:-}" trivy /opt/homebrew/bin/trivy || true)"
[ -n "$TRIVY_BIN" ] || fail3 "trivy not found — set SECURITY_AUDIT_TRIVY_BIN (a snapshot refresh refreshes BOTH halves)"

GO_BIN="$(tool_lookup "${SECURITY_AUDIT_GO_BIN:-}" go /usr/local/go/bin/go || true)"
GITLEAKS_BIN="$(tool_lookup "${SECURITY_AUDIT_GITLEAKS_BIN:-}" gitleaks /opt/homebrew/bin/gitleaks || true)"
GOVULNCHECK_BIN="$(tool_lookup "${SECURITY_AUDIT_GOVULNCHECK_BIN:-}" govulncheck "$HOME/go/bin/govulncheck" || true)"

mkdir -p "$STAGING_BASE"
WORK="$(mktemp -d "$STAGING_BASE/refresh.XXXXXX")"
cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT

# --- 1. trivy DB refresh FIRST: a failure here leaves BOTH halves stale
#        (a consistent old state), never a half-refreshed snapshot pair -----

echo "trivy DB refresh: $TRIVY_BIN image --download-db-only (cache-dir $TRIVY_DB_DIR)"
# NOTE: `--download-db-only` is a SCAN-SUBCOMMAND flag in trivy 0.76.2 — the
# bare global form `trivy --download-db-only` does not parse (verified on
# this host: "Error: unknown flag"). The subcommand form is the refresh.
#
# Credential-store isolation: the trivy DB is a PUBLIC artifact and needs no
# credentials, but trivy's OCI client consults the host docker credential
# store (~/.docker/config.json "credsStore"), which on this host points at
# docker-credential-desktop, a helper that is NOT installed -> the download
# aborts with "error getting credentials". Scope an EMPTY DOCKER_CONFIG to
# THIS trivy process only (host config file untouched, other consumers
# unaffected); the operator may override via SECURITY_AUDIT_DOCKER_CONFIG or
# DOCKER_CONFIG. Fails loudly (exit 3) if the download genuinely fails.
if [ -n "${SECURITY_AUDIT_DOCKER_CONFIG:-}" ]; then
    TRIVY_DOCKER_CONFIG="$SECURITY_AUDIT_DOCKER_CONFIG"
elif [ -n "${DOCKER_CONFIG:-}" ]; then
    TRIVY_DOCKER_CONFIG="$DOCKER_CONFIG"
else
    TRIVY_DOCKER_CONFIG="$WORK/trivy-docker-config"
    mkdir -p "$TRIVY_DOCKER_CONFIG"
fi
mkdir -p "$TRIVY_DB_DIR"
TRIVY_META="$TRIVY_DB_DIR/db/metadata.json"
# The download evidence is the ARTIFACT, not trivy's stdout: hash the
# metadata.json BEFORE and AFTER the leg. trivy itself skips the download
# when the DB is fresh (leaving metadata.json BYTE-IDENTICAL) — a no-op
# must be recorded as "verified, not downloaded", never "updated".
if [ -f "$TRIVY_META" ]; then
    META_BEFORE="$(sha256_of "$TRIVY_META")"
else
    META_BEFORE=""
fi
if ! DOCKER_CONFIG="$TRIVY_DOCKER_CONFIG" "$TRIVY_BIN" image --cache-dir "$TRIVY_DB_DIR" --download-db-only; then
    fail3 "trivy DB refresh failed — no network, or the registry is unreachable. State unchanged; nothing stamped."
fi
if [ -f "$TRIVY_META" ]; then
    META_AFTER="$(sha256_of "$TRIVY_META")"
else
    META_AFTER=""
fi
if [ "$META_BEFORE" != "$META_AFTER" ]; then
    TRIVY_DB_DOWNLOADED=true
else
    TRIVY_DB_DOWNLOADED=false
fi

# Post-trivy guard (defensive): never write a stamp its own consumer would
# refuse. The artifact must carry a parseable NextUpdate that is still in
# the future AFTER the refresh leg.
if [ ! -f "$TRIVY_META" ]; then
    fail3 "trivy DB not fresh after the refresh (metadata.json missing at $TRIVY_META) — nothing stamped"
fi
TRIVY_NEXT_UPDATE="$(sed -n 's/.*"NextUpdate":"\([^"]*\)".*/\1/p' "$TRIVY_META" | head -n 1 || true)"
if [ -z "$TRIVY_NEXT_UPDATE" ]; then
    fail3 "trivy DB not fresh after the refresh (NextUpdate=absent in $TRIVY_META) — nothing stamped"
fi
TRIVY_NEXT_EPOCH="$(rfc3339_epoch "$TRIVY_NEXT_UPDATE" || true)"
if [ -z "$TRIVY_NEXT_EPOCH" ]; then
    fail3 "trivy DB not fresh after the refresh (NextUpdate=$TRIVY_NEXT_UPDATE unparseable) — nothing stamped"
fi
_NOW_S="$(date -u +%s)"
if [ "$TRIVY_NEXT_EPOCH" -le "$_NOW_S" ]; then
    fail3 "trivy DB not fresh after the refresh (NextUpdate=$TRIVY_NEXT_UPDATE <= now) — nothing stamped"
fi
TRIVY_UPDATED="$(sed -n 's/.*"UpdatedAt":"\([^"]*\)".*/\1/p' "$TRIVY_META" | head -n 1 || true)"
TRIVY_DOWNLOADED_AT="$(sed -n 's/.*"DownloadedAt":"\([^"]*\)".*/\1/p' "$TRIVY_META" | head -n 1 || true)"

if [ "$TRIVY_DB_DOWNLOADED" = "true" ]; then
    echo "trivy DB: downloaded — $TRIVY_DB_DIR (UpdatedAt=$TRIVY_UPDATED, NextUpdate=$TRIVY_NEXT_UPDATE)"
else
    echo "trivy DB: verified, not downloaded — $TRIVY_DB_DIR (metadata.json byte-identical; NextUpdate=$TRIVY_NEXT_UPDATE)"
fi

# --- 2. OSV bundle download (this IS the egress probe: any failure is a
#        loud exit 3 with nothing touched) -----------------------------------

ZIP="$WORK/osv-all.zip"
echo "OSV bundle download: $OSV_URL"
code="$(curl -fSL --max-time 1800 --connect-timeout 15 -o "$ZIP" -w '%{http_code}' "$OSV_URL" 2>"$WORK/curl.err")" || {
    sed 's/^/  curl: /' "$WORK/curl.err" >&2 || true
    fail3 "no egress — the snapshot refresh needs the HOST network; an agent lane must not gain egress. Nothing was swapped or stamped."
}
case "$code" in
    2??) : ;;
    *) fail3 "OSV download returned HTTP $code for $OSV_URL — nothing swapped" ;;
esac
[ -s "$ZIP" ] || fail3 "OSV download produced an EMPTY body — nothing swapped"

OSV_SHA="$(sha256_of "$ZIP")"

# The zip is ALWAYS fetched (the fetch is the probe), but the unpack ->
# validate -> swap path is SKIPPED when the bundle is byte-identical to the
# one the previous stamp recorded and the on-disk snapshot still holds at
# least MIN_ENTRIES entries — that is a verified no-op, not a download.
PREV_OSV_SHA=""
if [ -f "$STAMP" ]; then
    PREV_OSV_SHA="$(sed -n 's/.*"osv_sha256":[ ]*"\([^"]*\)".*/\1/p' "$STAMP" | head -n 1 || true)"
fi
OSV_DIR_COUNT=0
if [ -d "$OSV_DIR" ]; then
    for _f in "$OSV_DIR"/*.json; do
        if [ -e "$_f" ]; then
            OSV_DIR_COUNT=$((OSV_DIR_COUNT + 1))
        fi
    done
fi

if [ -n "$PREV_OSV_SHA" ] && [ "$PREV_OSV_SHA" = "$OSV_SHA" ] \
   && [ -d "$OSV_DIR" ] && [ "$OSV_DIR_COUNT" -ge "$MIN_ENTRIES" ]; then
    osv_downloaded=false
    entry_count="$OSV_DIR_COUNT"
    echo "OSV: verified, unchanged — $entry_count entries at $OSV_DIR (sha $OSV_SHA matches the previous stamp)"
else
    osv_downloaded=true

    # --- 3. unpack + validate EVERY entry is an <ID>.json OSV JSON ----------

    mkdir -p "$WORK/unpacked"
    unzip -q "$ZIP" -d "$WORK/unpacked" || fail3 "OSV bundle did not unzip cleanly — nothing swapped"

    UNPACKED="$WORK/unpacked"
    # Some bundle layouts nest the entries under one top-level directory; the
    # expected layout is FLAT (<ID>.json at the root). If the root has no .json
    # and exactly one directory, descend into it — anything else is refused.
    _n_json=0; _n_dirs=0; _only_dir=""
    for e in "$UNPACKED"/*; do
        [ -e "$e" ] || continue
        if [ -d "$e" ]; then
            _n_dirs=$((_n_dirs + 1)); _only_dir="$e"
        elif [ -f "$e" ]; then
            _n_json=$((_n_json + 1))
        fi
    done
    if [ "$_n_json" -eq 0 ] && [ "$_n_dirs" -eq 1 ]; then
        echo "  bundle nests entries under $(basename "$_only_dir")/ — using it as the snapshot root"
        UNPACKED="$_only_dir"
    fi

    entry_count=0
    bad_entries=""
    for f in "$UNPACKED"/*.json; do
        [ -e "$f" ] || fail3 "OSV bundle contains no .json entries — not the expected layout, nothing swapped"
        base="$(basename "$f")"
        case "$base" in
            [A-Za-z]*.json) : ;;
            *) bad_entries="$bad_entries $base"; continue ;;
        esac
        entry_count=$((entry_count + 1))
    done
    if [ "${#bad_entries}" -gt 0 ]; then
        echo "  rejected entries:$bad_entries" >&2
        fail3 "OSV bundle contains non-<ID>.json entries — refusing the swap"
    fi
    if [ "$entry_count" -lt "$MIN_ENTRIES" ]; then
        fail3 "OSV bundle has only $entry_count entries (< $MIN_ENTRIES) — implausible snapshot, refusing the swap"
    fi

    # Full JSON parse of every entry (python3 does it in one process; a host
    # without python3 falls back to the first-byte brace check, reported).
    if command -v python3 >/dev/null 2>&1; then
        if ! python3 - "$UNPACKED" <<'PYEOF'
import json, os, sys
root = sys.argv[1]
n = 0
for name in os.listdir(root):
    if not name.endswith(".json"):
        continue
    p = os.path.join(root, name)
    try:
        with open(p, "r", encoding="utf-8") as fh:
            json.load(fh)
    except Exception as exc:
        print(f"  invalid OSV JSON: {name}: {exc}", file=sys.stderr)
        sys.exit(1)
    n += 1
print(f"  validated {n} OSV JSON entries")
PYEOF
        then
            fail3 "OSV bundle failed JSON validation — refusing the swap"
        fi
    else
        echo "WARN: python3 absent — falling back to first-byte JSON check (weaker)" >&2
        for f in "$UNPACKED"/*.json; do
            head -c 1 "$f" | grep -q '{' || fail3 "entry $(basename "$f") is not JSON — refusing the swap"
        done
    fi

    # --- 4. atomic swap into the OSV cache dir -------------------------------

    if [ -d "$OSV_DIR" ]; then
        mv "$OSV_DIR" "$WORK/osv-previous" || fail3 "could not move the old snapshot aside — nothing swapped"
    fi
    mv "$UNPACKED" "$OSV_DIR" || {
        if [ -d "$WORK/osv-previous" ]; then
            mv "$WORK/osv-previous" "$OSV_DIR"
        fi
        fail3 "swap into $OSV_DIR failed — old snapshot restored"
    }

    echo "OSV: downloaded, swapped — $entry_count entries -> $OSV_DIR (sha $OSV_SHA)"
fi

# --- 5. freshness stamp (schema v2) -------------------------------------------
#
# Three DISTINCT fields, per the F1 ruling:
#   (1) trivy_db_updated_at     = the artifact's BUILD time (metadata.json
#                                 UpdatedAt) — unchanged on a no-op
#   (2) trivy_db_downloaded_at  = the last successful DOWNLOAD (metadata.json
#                                 DownloadedAt; null if trivy wrote none)
#   (3) verified_at(_epoch)     = the last VERIFIED-FRESH run — THE field
#                                 every stamp-age consumer reads
# A skipped download is recorded as "verified, not downloaded" / "verified,
# unchanged" — NEVER "updated".

mkdir -p "$(dirname "$STAMP")"
STAMP_TMP="$STAMP.tmp.$$"
NOW_ISO="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
NOW_EPOCH="$(date -u +%s)"
if [ -n "$TRIVY_UPDATED" ]; then
    TRIVY_JSON="\"$(json_escape "$TRIVY_UPDATED")\""
else
    TRIVY_JSON="null"
fi
if [ -n "$TRIVY_DOWNLOADED_AT" ]; then
    TRIVY_DOWNLOADED_JSON="\"$(json_escape "$TRIVY_DOWNLOADED_AT")\""
else
    TRIVY_DOWNLOADED_JSON="null"
fi
if [ -n "$TRIVY_NEXT_UPDATE" ]; then
    TRIVY_NEXT_JSON="\"$(json_escape "$TRIVY_NEXT_UPDATE")\""
else
    TRIVY_NEXT_JSON="null"
fi

{
    printf '{\n'
    printf '  "schema_version": 2,\n'
    printf '  "verified_at": "%s",\n' "$(json_escape "$NOW_ISO")"
    printf '  "verified_at_epoch": %s,\n' "$NOW_EPOCH"
    printf '  "osv_source": "%s",\n' "$(json_escape "$OSV_URL")"
    printf '  "osv_sha256": "%s",\n' "$(json_escape "$OSV_SHA")"
    printf '  "osv_entry_count": %d,\n' "$entry_count"
    printf '  "osv_downloaded": %s,\n' "$osv_downloaded"
    printf '  "trivy_db_updated_at": %s,\n' "$TRIVY_JSON"
    printf '  "trivy_db_downloaded_at": %s,\n' "$TRIVY_DOWNLOADED_JSON"
    printf '  "trivy_db_next_update": %s,\n' "$TRIVY_NEXT_JSON"
    printf '  "trivy_db_downloaded": %s,\n' "$TRIVY_DB_DOWNLOADED"
    printf '  "tool_versions": {"go": %s, "govulncheck": %s, "gitleaks": %s, "trivy": %s}\n' \
        "$(tool_version_or_null "$GO_BIN" go)" \
        "$(tool_version_or_null "$GOVULNCHECK_BIN" govulncheck)" \
        "$(tool_version_or_null "$GITLEAKS_BIN" gitleaks)" \
        "$(tool_version_or_null "$TRIVY_BIN" trivy)"
    printf '}\n'
} > "$STAMP_TMP"
mv "$STAMP_TMP" "$STAMP"

echo "freshness stamp: $STAMP (verified_at $NOW_ISO; schema_version 2)"
