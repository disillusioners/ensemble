#!/usr/bin/env bash
# scan-offline.sh — LANE-side runner for the air-gapped security audit.
# Encodes the exact hermetic recipe: the network is hard-blocked, the Go
# module cache must be warm, the advisory mirror is the local file:// OSV
# snapshot, and the target repo's go.mod/go.sum are asserted UNCHANGED.
#
# Scans run: govulncheck (source mode), gitleaks (secrets), trivy fs
# (vulns + secrets). Artifacts land in --out (default: a fresh mktemp dir
# OUTSIDE the scanned repo).
#
# Exit codes (FROZEN CONTRACT):
#   0 = scan completed, no findings signal from any tool
#   1 = findings present (artifacts carry the actual findings either way)
#   2 = usage/tool error (also: target or toolchain unusable)
#   3 = precondition unmet — toolchain missing/mismatched, snapshot
#       missing/stale: refuse rather than degrade silently
#   4 = the target repo was MUTATED during the scan (never expected)
#
# SECRET DISCIPLINE: gitleaks runs with --redact; trivy runs --format json
# and its secret match lines are REDACTED out of every artifact (findings
# are reported by rule id + file:line fingerprint only); nothing secret is
# printed to stdout.
#
# Overridable paths:
#   SECURITY_AUDIT_GO_BIN SECURITY_AUDIT_GOVULNCHECK_BIN
#   SECURITY_AUDIT_GITLEAKS_BIN SECURITY_AUDIT_TRIVY_BIN
#   SECURITY_AUDIT_OSV_DIR       default $HOME/.cache/osv-go-db
#   SECURITY_AUDIT_TRIVY_DB_DIR  default $HOME/.cache/trivy-db
#   SECURITY_AUDIT_STAMP         default $HOME/.cache/security-audit/freshness.json
#   SECURITY_AUDIT_MIN_OSV_ENTRIES   default 1000
#   SECURITY_AUDIT_MAX_AGE_HOURS     default 168
#   plus the pin overrides documented in provision.sh

set -euo pipefail

OSV_DIR="${SECURITY_AUDIT_OSV_DIR:-$HOME/.cache/osv-go-db}"
TRIVY_DB_DIR="${SECURITY_AUDIT_TRIVY_DB_DIR:-$HOME/.cache/trivy-db}"
STAMP="${SECURITY_AUDIT_STAMP:-$HOME/.cache/security-audit/freshness.json}"
MIN_ENTRIES="${SECURITY_AUDIT_MIN_OSV_ENTRIES:-1000}"
MAX_AGE_HOURS="${SECURITY_AUDIT_MAX_AGE_HOURS:-168}"

# --- helpers (mirrored across the lane scripts; scripts stay standalone) ---

tool_lookup() {
    _tl_env="${1:-}"; _tl_name="${2:-}"; _tl_default="${3:-}"
    if [ -n "$_tl_env" ]; then
        # An EXPLICIT override that does not resolve is a HARD MISS: falling
        # back silently would ignore the operator's pin (the exact
        # silent-degradation this lane exists to prevent).
        if [ -x "$_tl_env" ]; then
            printf '%s\n' "$_tl_env"; return 0
        fi
        return 1
    fi
    if [ -n "$_tl_default" ] && [ -x "$_tl_default" ]; then
        printf '%s\n' "$_tl_default"; return 0
    fi
    command -v "$_tl_name" 2>/dev/null || return 1
}

version_ge() {
    _vg_a="${1:-}"; _vg_b="${2:-}"
    IFS='.' read -r _vg_a1 _vg_a2 _vg_a3 <<EOF
$_vg_a
EOF
    IFS='.' read -r _vg_b1 _vg_b2 _vg_b3 <<EOF
$_vg_b
EOF
    : "${_vg_a1:=0}"; : "${_vg_a2:=0}"; : "${_vg_a3:=0}"
    : "${_vg_b1:=0}"; : "${_vg_b2:=0}"; : "${_vg_b3:=0}"
    case "$_vg_a1$_vg_a2$_vg_a3$_vg_b1$_vg_b2$_vg_b3" in *[!0-9]*) return 1 ;; esac
    if [ "$_vg_a1" -ne "$_vg_b1" ]; then [ "$_vg_a1" -gt "$_vg_b1" ]; return $?; fi
    if [ "$_vg_a2" -ne "$_vg_b2" ]; then [ "$_vg_a2" -gt "$_vg_b2" ]; return $?; fi
    [ "$_vg_a3" -ge "$_vg_b3" ]
}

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

sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | cut -d' ' -f1
    else
        shasum -a 256 "$1" | cut -d' ' -f1
    fi
}

# file_url <dir> — file:// URL for govulncheck -db, percent-encoding the
# characters that break URL parsing (spaces, #, ?, %).
file_url() {
    _fu="${1:-}"
    _fu="${_fu//%/%25}"
    _fu="${_fu// /%20}"
    _fu="${_fu//#/%23}"
    _fu="${_fu//\?/%3F}"
    printf 'file://%s\n' "$_fu"
}

# rfc3339_epoch <ts> -> epoch seconds on stdout (empty on parse failure).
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

die() { # <code> <message>
    echo "REFUSAL (exit $1): $2" >&2
    exit "$1"
}

# --- args ------------------------------------------------------------------

MODULE_DIR_ARG=""
OUT_ARG=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --out)
            [ "$#" -ge 2 ] || die 2 "--out requires a directory argument"
            OUT_ARG="$2"; shift 2 ;;
        -h|--help)
            sed -n '2,44p' "$0" | sed 's/^# \{0,1\}//'
            exit 2 ;;
        --*)
            die 2 "unknown option: $1" ;;
        *)
            if [ -n "$MODULE_DIR_ARG" ]; then
                die 2 "exactly one <module-dir> is required (got both '$MODULE_DIR_ARG' and '$1')"
            fi
            MODULE_DIR_ARG="$1"; shift ;;
    esac
done
[ -n "$MODULE_DIR_ARG" ] || die 2 "usage: scan-offline.sh <module-dir> [--out DIR]"

MODULE_DIR="$(cd "$MODULE_DIR_ARG" 2>/dev/null && pwd -P)" || \
    die 2 "module dir not accessible: $MODULE_DIR_ARG"
[ -d "$MODULE_DIR" ] || die 2 "not a directory: $MODULE_DIR_ARG"

# --- precondition (refuse rather than degrade silently) ---------------------

GO_BIN="$(tool_lookup "${SECURITY_AUDIT_GO_BIN:-}" go /usr/local/go/bin/go || true)"
[ -n "$GO_BIN" ] || die 3 "go not found (set SECURITY_AUDIT_GO_BIN)"
GO_VER="$(go_version_of "$GO_BIN")"
version_ge "$GO_VER" "${SECURITY_AUDIT_PIN_GO_MIN:-1.26.1}" || \
    die 3 "go is ${GO_VER:-unparseable}, need >= ${SECURITY_AUDIT_PIN_GO_MIN:-1.26.1}"

GOVULN_BIN="$(tool_lookup "${SECURITY_AUDIT_GOVULNCHECK_BIN:-}" govulncheck "$HOME/go/bin/govulncheck" || true)"
[ -n "$GOVULN_BIN" ] || die 3 "govulncheck not found (set SECURITY_AUDIT_GOVULNCHECK_BIN)"
[ "$(govulncheck_version_of "$GOVULN_BIN")" = "${SECURITY_AUDIT_PIN_GOVULNCHECK:-v1.10.0}" ] || \
    die 3 "govulncheck version mismatch at $GOVULN_BIN (need ${SECURITY_AUDIT_PIN_GOVULNCHECK:-v1.10.0})"

GITLEAKS_BIN="$(tool_lookup "${SECURITY_AUDIT_GITLEAKS_BIN:-}" gitleaks /opt/homebrew/bin/gitleaks || true)"
[ -n "$GITLEAKS_BIN" ] || die 3 "gitleaks not found (set SECURITY_AUDIT_GITLEAKS_BIN)"
[ "$(gitleaks_version_of "$GITLEAKS_BIN")" = "${SECURITY_AUDIT_PIN_GITLEAKS:-8.30.1}" ] || \
    die 3 "gitleaks version mismatch at $GITLEAKS_BIN (need ${SECURITY_AUDIT_PIN_GITLEAKS:-8.30.1})"

TRIVY_BIN="$(tool_lookup "${SECURITY_AUDIT_TRIVY_BIN:-}" trivy /opt/homebrew/bin/trivy || true)"
[ -n "$TRIVY_BIN" ] || die 3 "trivy not found (set SECURITY_AUDIT_TRIVY_BIN)"
[ "$(trivy_version_of "$TRIVY_BIN")" = "${SECURITY_AUDIT_PIN_TRIVY:-0.76.2}" ] || \
    die 3 "trivy version mismatch at $TRIVY_BIN (need ${SECURITY_AUDIT_PIN_TRIVY:-0.76.2})"

command -v python3 >/dev/null 2>&1 || \
    die 2 "python3 required to redact trivy findings — refusing to keep unredacted artifacts"

[ -d "$OSV_DIR" ] || die 3 "OSV snapshot missing: $OSV_DIR (set SECURITY_AUDIT_OSV_DIR)"
osv_count=0
for _f in "$OSV_DIR"/*.json; do
    if [ -e "$_f" ]; then
        osv_count=$((osv_count + 1))
    fi
done
[ "$osv_count" -ge "$MIN_ENTRIES" ] || \
    die 3 "OSV snapshot has $osv_count entries (< $MIN_ENTRIES) — stale or broken mirror"

[ -f "$STAMP" ] || die 3 "freshness stamp missing: $STAMP — run mirror-refresh.sh on the HOST"
# v2 contract: the stamp-age gate reads verified_at_epoch (falling back to
# parsing verified_at, GNU then BSD date). NO mtime fallback — a stamp with
# no verified-fresh time is not a v2 stamp; refuse (die 3 naming
# verified_at), never guess from the file mtime.
stamp_epoch="$(sed -n 's/.*"verified_at_epoch":[ ]*\([0-9][0-9]*\).*/\1/p' "$STAMP" | head -n 1)"
if [ -z "$stamp_epoch" ]; then
    _st_iso="$(sed -n 's/.*"verified_at":[ ]*"\([^"]*\)".*/\1/p' "$STAMP" | head -n 1)"
    if [ -n "$_st_iso" ]; then
        stamp_epoch="$(date -u -d "$_st_iso" +%s 2>/dev/null || true)"
        if [ -z "$stamp_epoch" ]; then
            stamp_epoch="$(date -j -u -f "%Y-%m-%dT%H:%M:%SZ" "$_st_iso" +%s 2>/dev/null || true)"
        fi
    fi
fi
[ -n "$stamp_epoch" ] || die 3 "freshness stamp unreadable: $STAMP has no verified_at(_epoch) — not a v2 stamp — re-run mirror-refresh.sh on the HOST"
now_epoch="$(date -u +%s)"
age=$((now_epoch - stamp_epoch))
max_age=$((MAX_AGE_HOURS * 3600))
if [ "$age" -lt 0 ] || [ "$age" -gt "$max_age" ]; then
    die 3 "freshness stamp STALE (age ${age}s, max ${max_age}s) — re-run mirror-refresh.sh on the HOST"
fi

# Stamp tool_versions must equal the LIVE toolchain — the SAME anchored
# parsers the refresher (and precondition.sh) use, NOT the pins: a stamp is
# a snapshot of the run that wrote it. Closes the poisoned live shape
# (greedy digit-run parse): go "64" / govulncheck "10.0" / gitleaks "30.1"
# / trivy "76.2".
_st_go="$(sed -n 's/.*"go":[ ]*"\([^"]*\)".*/\1/p' "$STAMP" | head -n 1)"
_st_gv="$(sed -n 's/.*"govulncheck":[ ]*"\([^"]*\)".*/\1/p' "$STAMP" | head -n 1)"
_st_gl="$(sed -n 's/.*"gitleaks":[ ]*"\([^"]*\)".*/\1/p' "$STAMP" | head -n 1)"
_st_tv="$(sed -n 's/.*"trivy":[ ]*"\([^"]*\)".*/\1/p' "$STAMP" | head -n 1)"
_st_live_go="$(go_version_of "$GO_BIN" || true)"
_st_live_gv="$(govulncheck_version_of "$GOVULN_BIN" || true)"
_st_live_gl="$(gitleaks_version_of "$GITLEAKS_BIN" || true)"
_st_live_tv="$(trivy_version_of "$TRIVY_BIN" || true)"
if [ -z "${_st_go:-}" ] || [ -z "${_st_gv:-}" ] || [ -z "${_st_gl:-}" ] || [ -z "${_st_tv:-}" ] \
   || [ "$_st_go" != "$_st_live_go" ] || [ "$_st_gv" != "$_st_live_gv" ] \
   || [ "$_st_gl" != "$_st_live_gl" ] || [ "$_st_tv" != "$_st_live_tv" ]; then
    die 3 "stamp tool_versions {go=${_st_go:-absent},govulncheck=${_st_gv:-absent},gitleaks=${_st_gl:-absent},trivy=${_st_tv:-absent}} != live {go=${_st_live_go:-absent},govulncheck=${_st_live_gv:-absent},gitleaks=${_st_live_gl:-absent},trivy=${_st_live_tv:-absent}} — re-run mirror-refresh.sh on the HOST"
fi

# The STAMP's recorded trivy_db_next_update must still be in the future —
# independent of the ARTIFACT gate below (which decides on the artifact's
# metadata.json, never on the stamp). A stamp claiming an expired DB was
# written ahead of a stale artifact and must not pass.
_st_next="$(sed -n 's/.*"trivy_db_next_update":[ ]*"\([^"]*\)".*/\1/p' "$STAMP" | head -n 1)"
if [ -z "$_st_next" ]; then
    die 3 "stamp records trivy_db_next_update=<absent> which is MISSING — re-run mirror-refresh.sh on the HOST"
fi
_st_next_epoch="$(rfc3339_epoch "$_st_next" || true)"
if [ -z "$_st_next_epoch" ]; then
    die 3 "stamp records trivy_db_next_update=$_st_next which is UNPARSEABLE — re-run mirror-refresh.sh on the HOST"
fi
if [ "$_st_next_epoch" -le "$now_epoch" ]; then
    die 3 "stamp records trivy_db_next_update=$_st_next which is in the PAST — re-run mirror-refresh.sh on the HOST"
fi

_sod_meta="$TRIVY_DB_DIR/db/metadata.json"
if [ ! -f "$_sod_meta" ]; then
    die 3 "trivy DB missing: $_sod_meta (set SECURITY_AUDIT_TRIVY_DB_DIR)"
fi
_sod_next="$(sed -n 's/.*"NextUpdate":"\([^"]*\)".*/\1/p' "$_sod_meta" | head -n 1)"
if [ -z "$_sod_next" ]; then
    die 3 "trivy DB expired/unverifiable: $_sod_meta has no \"NextUpdate\" field — re-run mirror-refresh.sh on the HOST"
fi
_sod_epoch="$(rfc3339_epoch "$_sod_next" || true)"
if [ -z "$_sod_epoch" ]; then
    die 3 "trivy DB expired/unverifiable: NextUpdate=\"$_sod_next\" unparseable — re-run mirror-refresh.sh on the HOST"
fi
_sod_now="$(date -u +%s)"
if [ "$_sod_epoch" -le "$_sod_now" ]; then
    die 3 "trivy DB EXPIRED: NextUpdate=$_sod_next <= now — re-run mirror-refresh.sh on the HOST"
fi

# --- artifacts destination ---------------------------------------------------

if [ -n "$OUT_ARG" ]; then
    # Containment is checked BEFORE the dir is created: refusing --out must
    # never itself write into the scanned module.
    if [ -e "$OUT_ARG" ]; then
        OUT_CHECK="$(cd "$OUT_ARG" 2>/dev/null && pwd -P)" || \
            die 2 "--out dir not accessible: $OUT_ARG"
    else
        case "$OUT_ARG" in
            */*) _out_parent="${OUT_ARG%/*}" ;;
            *) _out_parent="." ;;
        esac
        [ -d "$_out_parent" ] || die 2 "--out parent does not exist: $OUT_ARG"
        _out_pcanon="$(cd "$_out_parent" && pwd -P)"
        OUT_CHECK="$_out_pcanon/${OUT_ARG##*/}"
    fi
    case "$OUT_CHECK" in
        "$MODULE_DIR"|"$MODULE_DIR"/*)
            die 2 "--out must live OUTSIDE the scanned module (writing artifacts into the target would mutate it)" ;;
    esac
    OUT="$(mkdir -p "$OUT_ARG" && cd "$OUT_ARG" && pwd -P)" || \
        die 2 "--out dir not creatable: $OUT_ARG"
else
    OUT="$(mktemp -d "${TMPDIR:-/tmp}/security-audit-out.XXXXXX")"
fi

# --- repo integrity snapshot (go.mod/go.sum must be UNCHANGED) ---------------

hash_state() { # <file> -> "sha256" or "ABSENT"
    if [ -f "$1" ]; then sha256_of "$1"; else echo "ABSENT"; fi
}
GOMOD_BEFORE="$(hash_state "$MODULE_DIR/go.mod")"
GOSUM_BEFORE="$(hash_state "$MODULE_DIR/go.sum")"

# --- the hermetic recipe ------------------------------------------------------

# Network hard-block: every proxy points at a dead port on loopback, the Go
# proxy is off, the toolchain is pinned local, and module resolution is
# read-only. govulncheck's DB is the local file:// OSV mirror via the -db
# FLAG (govulncheck v1.10.0 has NO GOVULNDB env var — verified in the
# x/vuln v1.10.0 source; only the -db flag selects the database).
export HTTPS_PROXY="http://127.0.0.1:9"
export HTTP_PROXY="http://127.0.0.1:9"
export ALL_PROXY="http://127.0.0.1:9"
export GOPROXY=off
export GOFLAGS=-mod=readonly
export GOTOOLCHAIN=local
export GOWORK=off
# govulncheck shells out to `go` via PATH — make the pinned go visible.
export PATH="$(dirname "$GO_BIN"):$PATH"

OSV_FILE_URL="$(file_url "$OSV_DIR")"

echo "air-gapped scan of $MODULE_DIR"
echo "  recipes: GOPROXY=off GOFLAGS=-mod=readonly GOTOOLCHAIN=local proxies=127.0.0.1:9"
echo "  govulncheck DB: $OSV_FILE_URL ($osv_count OSV entries)"
echo "  artifacts: $OUT"

rc_vuln=0; rc_gl=0; rc_tv=0

( cd "$MODULE_DIR" && "$GOVULN_BIN" -db "$OSV_FILE_URL" ./... ) \
    > "$OUT/govulncheck.txt" 2>&1 || rc_vuln=$?
echo "  govulncheck ./...            -> rc=$rc_vuln (0=clean, 3=vulns found)"

# gitleaks 8.30 prints only a summary ("leaks found: N") on stdout — the
# findings themselves go to the REPORT file. Without it the artifact would
# carry a count and no locations, so the report is written next to the
# summary and redacted into a fingerprint list below.
"$GITLEAKS_BIN" detect --source "$MODULE_DIR" --no-git --redact \
    --report-format json --report-path "$OUT/gitleaks.json" \
    > "$OUT/gitleaks.txt" 2>&1 || rc_gl=$?
echo "  gitleaks detect --no-git     -> rc=$rc_gl (0=clean, 1=secrets found)"

"$TRIVY_BIN" fs --cache-dir "$TRIVY_DB_DIR" --offline-scan --skip-db-update \
    --skip-java-db-update --format json --output "$OUT/trivy.json" "$MODULE_DIR" \
    > "$OUT/trivy-run.log" 2>&1 || rc_tv=$?
echo "  trivy fs --offline-scan      -> rc=$rc_tv"

# --- redact trivy artifacts (secrets are never kept or printed) --------------

if ! python3 - "$OUT/trivy.json" "$OUT/trivy-summary.txt" <<'PYEOF'
import json, os, sys

raw_path, summary_path = sys.argv[1], sys.argv[2]
REDACT_KEYS = {"MatchedLine", "Matched", "MatchedContent", "Extra"}

stats = {"secrets": 0, "vulns": 0, "redacted": 0}
lines = []

def redact(node):
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k in REDACT_KEYS and isinstance(v, str):
                stats["redacted"] += 1
                out[k] = "[REDACTED]"
            else:
                out[k] = redact(v)
        return out
    if isinstance(node, list):
        return [redact(x) for x in node]
    return node

with open(raw_path, "r", encoding="utf-8") as fh:
    doc = json.load(fh)

for res in doc.get("Results", []) or []:
    target = res.get("Target", "?")
    for sec in res.get("Secrets", []) or []:
        stats["secrets"] += 1
        lines.append("SECRET  %s  %s:%s-%s" % (
            sec.get("RuleID", "?"), target,
            sec.get("StartLine", "?"), sec.get("EndLine", "?")))
    for vul in res.get("Vulnerabilities", []) or []:
        stats["vulns"] += 1
        lines.append("VULN    %s  %s@%s  (%s)" % (
            vul.get("VulnerabilityID", "?"), vul.get("PkgName", "?"),
            vul.get("InstalledVersion", "?"), vul.get("Severity", "?")))

redacted = redact(doc)
with open(raw_path, "w", encoding="utf-8") as fh:
    json.dump(redacted, fh, indent=1)

with open(summary_path, "w", encoding="utf-8") as fh:
    fh.write("trivy summary (secrets reported by rule id + location only)\n")
    fh.write("secrets: %d  vulnerabilities: %d  redacted fields: %d\n" % (
        stats["secrets"], stats["vulns"], stats["redacted"]))
    for ln in sorted(lines):
        fh.write(ln + "\n")
PYEOF
then
    rm -f "$OUT/trivy.json"
    die 2 "trivy output could not be parsed/redacted — raw JSON deleted, nothing secret kept"
fi

trivy_secrets="$(sed -n 's/^secrets: \([0-9]*\).*/\1/p' "$OUT/trivy-summary.txt" | head -n 1)"
trivy_vulns="$(sed -n 's/^secrets: [0-9]*  vulnerabilities: \([0-9]*\).*/\1/p' "$OUT/trivy-summary.txt" | head -n 1)"
echo "  trivy findings: secrets=${trivy_secrets:-?} vulns=${trivy_vulns:-?} (summary: $OUT/trivy-summary.txt)"

# --- gitleaks report -> redacted fingerprint list --------------------------

if ! python3 - "$OUT/gitleaks.json" "$OUT/gitleaks-summary.txt" <<'PYEOF'
import json, os, sys

raw_path, summary_path = sys.argv[1], sys.argv[2]
REDACT_KEYS = {"Secret", "Match", "MatchedLine", "Entropy"}

stats = {"leaks": 0, "redacted": 0}
lines = []

def redact(node):
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k in REDACT_KEYS and isinstance(v, str):
                stats["redacted"] += 1
                out[k] = "[REDACTED]"
            else:
                out[k] = redact(v)
        return out
    if isinstance(node, list):
        return [redact(x) for x in node]
    return node

if not os.path.exists(raw_path):
    # no leaks -> gitleaks writes no report file
    with open(summary_path, "w", encoding="utf-8") as fh:
        fh.write("gitleaks summary (findings reported by rule id + location only)\n")
        fh.write("leaks: 0  redacted fields: 0\n")
    sys.exit(0)

with open(raw_path, "r", encoding="utf-8") as fh:
    doc = json.load(fh)

for leak in doc or []:
    stats["leaks"] += 1
    lines.append("LEAK    %s  %s:%s  (%s)" % (
        leak.get("RuleID", "?"), leak.get("File", "?"),
        leak.get("StartLine", "?"), leak.get("Commit", "")[:12] or "-"))

redacted = redact(doc)
with open(raw_path, "w", encoding="utf-8") as fh:
    json.dump(redacted, fh, indent=1)

with open(summary_path, "w", encoding="utf-8") as fh:
    fh.write("gitleaks summary (findings reported by rule id + location only)\n")
    fh.write("leaks: %d  redacted fields: %d\n" % (stats["leaks"], stats["redacted"]))
    for ln in sorted(lines):
        fh.write(ln + "\n")
PYEOF
then
    rm -f "$OUT/gitleaks.json"
    die 2 "gitleaks report could not be parsed/redacted — raw JSON deleted, nothing secret kept"
fi

gitleaks_leaks="$(sed -n 's/^leaks: \([0-9]*\).*/\1/p' "$OUT/gitleaks-summary.txt" | head -n 1)"
echo "  gitleaks findings: ${gitleaks_leaks:-?} (summary: $OUT/gitleaks-summary.txt)"

# --- repo integrity assertion -------------------------------------------------

GOMOD_AFTER="$(hash_state "$MODULE_DIR/go.mod")"
GOSUM_AFTER="$(hash_state "$MODULE_DIR/go.sum")"
if [ "$GOMOD_BEFORE" != "$GOMOD_AFTER" ] || [ "$GOSUM_BEFORE" != "$GOSUM_AFTER" ]; then
    echo "REFUSAL (exit 4): the target repo was MUTATED during the scan:" >&2
    echo "  go.mod: $GOMOD_BEFORE -> $GOMOD_AFTER" >&2
    echo "  go.sum: $GOSUM_BEFORE -> $GOSUM_AFTER" >&2
    echo "  artifacts kept at $OUT for diagnosis" >&2
    exit 4
fi

# --- verdict -------------------------------------------------------------------

findings=0
if [ "$rc_vuln" -eq 3 ]; then
    findings=1
fi
if [ "$rc_gl" -eq 1 ]; then
    findings=1
fi
if [ "${gitleaks_leaks:-0}" -gt 0 ]; then
    findings=1
fi
if [ "${trivy_secrets:-0}" -gt 0 ] || [ "${trivy_vulns:-0}" -gt 0 ]; then
    findings=1
fi

tool_error=0
case "$rc_vuln" in 0|3) ;; *) tool_error=1 ;; esac
case "$rc_gl" in 0|1) ;; *) tool_error=1 ;; esac
[ "$rc_tv" -eq 0 ] || tool_error=1

if [ "$tool_error" -eq 1 ]; then
    echo "TOOL ERROR — a scanner did not complete (see artifacts in $OUT)" >&2
    exit 2
fi

if [ "$findings" -eq 1 ]; then
    echo "VERDICT: findings present — artifacts in $OUT (govulncheck.txt, gitleaks.txt, gitleaks.json, gitleaks-summary.txt, trivy.json, trivy-summary.txt)"
    exit 1
fi
echo "VERDICT: no findings signaled — artifacts in $OUT (note: informational govulncheck entries may still exist in govulncheck.txt)"
exit 0
