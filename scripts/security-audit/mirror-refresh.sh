#!/usr/bin/env bash
# mirror-refresh.sh — HOST-side refresh of the local advisory snapshot:
# the OSV Go advisory zip -> $HOME/.cache/osv-go-db (flat <ID>.json layout),
# the trivy DB via `trivy image --download-db-only`, and a freshness stamp.
#
# Exit codes:
#   0 = refreshed and stamped
#   2 = usage / environment error (curl or unzip missing)
#   3 = download failed / no egress / snapshot implausible / trivy refresh
#       failed — NOTHING is swapped and NO stamp is written (loud, never
#       a half-written snapshot)
#
# FENCES:
#   - This script is HOST-side: it REFUSES without egress (exit 3). It must
#     NEVER be used to give an agent lane network access, and it never
#     opens egress itself — it only uses whatever the invoking host has.
#   - Writes ONLY inside the cache dirs: the OSV dir, the trivy DB dir, the
#     stamp dir and the staging dir under $HOME/.cache/security-audit.
#     Download -> temp dir -> validate -> ATOMIC SWAP -> stamp.
#
# UNVERIFIED ASSUMPTION (documented in README + runbook): the default OSV
# URL has never been fetched from this offline host. Override it with
# SECURITY_AUDIT_OSV_URL after checking the real bundle location.
#
# Overridable paths:
#   SECURITY_AUDIT_OSV_URL      default (UNVERIFIED)
#                               https://osv-vulnerabilities.storage.googleapis.com/Go/all.zip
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

tool_version_or_null() { # <bin> <probe-arg...>
    _tv_bin="$1"; shift
    if [ -z "$_tv_bin" ]; then
        printf 'null'; return 0
    fi
    _tv_v="$("$_tv_bin" "$@" 2>/dev/null | sed -n 's/.*\([0-9][0-9][0-9.]*\).*/\1/p' | head -n 1)"
    if [ -n "$_tv_v" ]; then printf '"%s"' "$(json_escape "$_tv_v")"; else printf 'null'; fi
}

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
if ! DOCKER_CONFIG="$TRIVY_DOCKER_CONFIG" "$TRIVY_BIN" image --cache-dir "$TRIVY_DB_DIR" --download-db-only; then
    fail3 "trivy DB refresh failed — no network, or the registry is unreachable. State unchanged; nothing stamped."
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

# --- 3. unpack + validate EVERY entry is an <ID>.json OSV JSON --------------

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

# --- 4. atomic swap into the OSV cache dir -----------------------------------

if [ -d "$OSV_DIR" ]; then
    mv "$OSV_DIR" "$WORK/osv-previous" || fail3 "could not move the old snapshot aside — nothing swapped"
fi
mv "$UNPACKED" "$OSV_DIR" || {
    if [ -d "$WORK/osv-previous" ]; then
        mv "$WORK/osv-previous" "$OSV_DIR"
    fi
    fail3 "swap into $OSV_DIR failed — old snapshot restored"
}

# --- 5. freshness stamp --------------------------------------------------------

mkdir -p "$(dirname "$STAMP")"
STAMP_TMP="$STAMP.tmp.$$"
NOW_ISO="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
NOW_EPOCH="$(date -u +%s)"
TRIVY_META="$TRIVY_DB_DIR/db/metadata.json"
if [ -f "$TRIVY_META" ]; then
    TRIVY_UPDATED="$(sed -n 's/.*"UpdatedAt":"\([^"]*\)".*/\1/p' "$TRIVY_META" | head -n 1)"
    TRIVY_NEXT_UPDATE="$(sed -n 's/.*"NextUpdate":"\([^"]*\)".*/\1/p' "$TRIVY_META" | head -n 1)"
else
    TRIVY_UPDATED=""
    TRIVY_NEXT_UPDATE=""
fi
if [ -n "$TRIVY_UPDATED" ]; then
    TRIVY_JSON="\"$(json_escape "$TRIVY_UPDATED")\""
else
    TRIVY_JSON="null"
fi
if [ -n "$TRIVY_NEXT_UPDATE" ]; then
    TRIVY_NEXT_JSON="\"$(json_escape "$TRIVY_NEXT_UPDATE")\""
else
    TRIVY_NEXT_JSON="null"
fi

{
    printf '{\n'
    printf '  "refreshed_at": "%s",\n' "$(json_escape "$NOW_ISO")"
    printf '  "refreshed_at_epoch": %s,\n' "$NOW_EPOCH"
    printf '  "osv_source": "%s",\n' "$(json_escape "$OSV_URL")"
    printf '  "osv_sha256": "%s",\n' "$(json_escape "$OSV_SHA")"
    printf '  "osv_entry_count": %d,\n' "$entry_count"
    printf '  "trivy_db_updated_at": %s,\n' "$TRIVY_JSON"
    printf '  "trivy_db_next_update": %s,\n' "$TRIVY_NEXT_JSON"
    printf '  "tool_versions": {\n'
    printf '    "go": %s,\n' "$(tool_version_or_null "$GO_BIN" version)"
    printf '    "govulncheck": %s,\n' "$(tool_version_or_null "$GOVULNCHECK_BIN" -version)"
    printf '    "gitleaks": %s,\n' "$(tool_version_or_null "$GITLEAKS_BIN" version)"
    printf '    "trivy": %s\n' "$(tool_version_or_null "$TRIVY_BIN" --version)"
    printf '  }\n'
    printf '}\n'
} > "$STAMP_TMP"
mv "$STAMP_TMP" "$STAMP"

echo "snapshot refreshed: $entry_count OSV entries -> $OSV_DIR"
echo "trivy DB updated: $TRIVY_DB_DIR"
echo "freshness stamp: $STAMP (osv_sha256 $OSV_SHA)"
