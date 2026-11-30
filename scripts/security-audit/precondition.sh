#!/usr/bin/env bash
# precondition.sh — DISPATCHER-side precondition probe for an air-gapped
# security-audit commission. Run this BEFORE dispatching the audit lane
# (the anti-silent-degradation rule: refuse the dispatch, never degrade).
#
# STRICTLY READ-ONLY: never installs, never downloads, never writes.
#
# Exit codes (FROZEN CONTRACT):
#   0 = READY — every check passed
#   1 = NOT READY — prints one [FAIL] line per unmet check with the reason
#   2 = usage error
#
# Checks:
#   go           present, version >= 1.26.1
#   govulncheck  present, version == v1.10.0
#   gitleaks     present, version == 8.30.1
#   trivy        present, version == 0.76.2
#   osv-snapshot dir present with >= 1000 <ID>.json entries
#   freshness stamp present and age <= SECURITY_AUDIT_MAX_AGE_HOURS (168)
#                AND tool_versions == the LIVE toolchain (freshness-stamp-tools)
#                AND trivy_db_next_update in the future (freshness-stamp-expiry)
#   trivy-db     present AND its NextUpdate is in the future (expiry check)
#                — the ARTIFACT gate; independent of the stamp's expiry field
#
# Output: human report on stdout; `--json` emits one JSON object.
#
# Overridable paths (for testability — every read is overridable):
#   SECURITY_AUDIT_GO_BIN SECURITY_AUDIT_GOVULNCHECK_BIN
#   SECURITY_AUDIT_GITLEAKS_BIN SECURITY_AUDIT_TRIVY_BIN
#   SECURITY_AUDIT_OSV_DIR       default $HOME/.cache/osv-go-db
#   SECURITY_AUDIT_TRIVY_DB_DIR  default $HOME/.cache/trivy-db
#   SECURITY_AUDIT_STAMP         default $HOME/.cache/security-audit/freshness.json
#   SECURITY_AUDIT_MIN_OSV_ENTRIES   default 1000
#   SECURITY_AUDIT_MAX_AGE_HOURS     default 168

set -euo pipefail

OSV_DIR="${SECURITY_AUDIT_OSV_DIR:-$HOME/.cache/osv-go-db}"
TRIVY_DB_DIR="${SECURITY_AUDIT_TRIVY_DB_DIR:-$HOME/.cache/trivy-db}"
STAMP="${SECURITY_AUDIT_STAMP:-$HOME/.cache/security-audit/freshness.json}"
MIN_ENTRIES="${SECURITY_AUDIT_MIN_OSV_ENTRIES:-1000}"
MAX_AGE_HOURS="${SECURITY_AUDIT_MAX_AGE_HOURS:-168}"

PIN_GITLEAKS="${SECURITY_AUDIT_PIN_GITLEAKS:-8.30.1}"
PIN_TRIVY="${SECURITY_AUDIT_PIN_TRIVY:-0.76.2}"
PIN_GOVULNCHECK="${SECURITY_AUDIT_PIN_GOVULNCHECK:-v1.10.0}"
PIN_GO_MIN="${SECURITY_AUDIT_PIN_GO_MIN:-1.26.1}"

JSON_MODE=0
case "${1:-}" in
    "") ;;
    --json) JSON_MODE=1 ;;
    -h|--help)
        sed -n '2,40p' "$0" | sed 's/^# \{0,1\}//'
        exit 2
        ;;
    *) echo "usage: $0 [--json]" >&2; exit 2 ;;
esac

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
json_escape() {
    printf '%s' "${1:-}" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' | tr -d '\n\r\t'
}

# stamp_epoch — freshness stamp -> epoch seconds (empty if undecidable).
# v2 schema: reads the verified_at_epoch key the refresher writes; falls
# back to parsing verified_at (GNU date, then BSD date). NO mtime fallback:
# a stamp with no verified-fresh time is not a v2 stamp (its refresher
# predates the verified/downloaded split) — the check must FAIL, not guess.
stamp_epoch() {
    _se_stamp="$STAMP"
    [ -f "$_se_stamp" ] || return 1
    _se_e="$(sed -n 's/.*"verified_at_epoch":[ ]*\([0-9][0-9]*\).*/\1/p' "$_se_stamp" | head -n 1)"
    if [ -n "$_se_e" ]; then
        printf '%s\n' "$_se_e"; return 0
    fi
    _se_iso="$(sed -n 's/.*"verified_at":[ ]*"\([^"]*\)".*/\1/p' "$_se_stamp" | head -n 1)"
    if [ -n "$_se_iso" ]; then
        _se_t="$(date -u -d "$_se_iso" +%s 2>/dev/null)" && { printf '%s\n' "$_se_t"; return 0; }
        _se_t="$(date -j -u -f "%Y-%m-%dT%H:%M:%SZ" "$_se_iso" +%s 2>/dev/null)" && { printf '%s\n' "$_se_t"; return 0; }
    fi
    return 1
}

# rfc3339_epoch <ts> -> epoch seconds on stdout (empty on parse failure).
# Trivy's metadata.json carries NextUpdate as an RFC3339 timestamp that may
# include fractional seconds; strip them before asking the local date(1).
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

# --- checks ----------------------------------------------------------------

# Results accumulate IN MEMORY only — this probe writes nothing, anywhere.
RESULTS=""
add_result() { RESULTS="$RESULTS$1"$'\t'"$2"$'\t'"$3"$'\n'; }

check_go() {
    _c_bin="$(tool_lookup "${SECURITY_AUDIT_GO_BIN:-}" go /usr/local/go/bin/go || true)"
    if [ -z "$_c_bin" ]; then
        add_result 0 "go" "not found (set SECURITY_AUDIT_GO_BIN, expected /usr/local/go/bin/go or on PATH)"
        return 0
    fi
    _c_v="$(go_version_of "$_c_bin")"
    if [ -n "$_c_v" ] && version_ge "$_c_v" "$PIN_GO_MIN"; then
        add_result 1 "go" "$_c_bin (go$_c_v >= $PIN_GO_MIN)"
    else
        add_result 0 "go" "found ${_c_v:-unparseable} at $_c_bin, need >= $PIN_GO_MIN"
    fi
}

check_govulncheck() {
    _c_bin="$(tool_lookup "${SECURITY_AUDIT_GOVULNCHECK_BIN:-}" govulncheck "$HOME/go/bin/govulncheck" || true)"
    if [ -z "$_c_bin" ]; then
        add_result 0 "govulncheck" "not found (set SECURITY_AUDIT_GOVULNCHECK_BIN, expected $HOME/go/bin/govulncheck)"
        return 0
    fi
    _c_v="$(govulncheck_version_of "$_c_bin")"
    if [ "$_c_v" = "$PIN_GOVULNCHECK" ]; then
        add_result 1 "govulncheck" "$_c_bin ($_c_v)"
    else
        add_result 0 "govulncheck" "found ${_c_v:-unparseable} at $_c_bin, need $PIN_GOVULNCHECK"
    fi
}

check_gitleaks() {
    _c_bin="$(tool_lookup "${SECURITY_AUDIT_GITLEAKS_BIN:-}" gitleaks /opt/homebrew/bin/gitleaks || true)"
    if [ -z "$_c_bin" ]; then
        add_result 0 "gitleaks" "not found (set SECURITY_AUDIT_GITLEAKS_BIN, expected /opt/homebrew/bin/gitleaks)"
        return 0
    fi
    _c_v="$(gitleaks_version_of "$_c_bin")"
    if [ "$_c_v" = "$PIN_GITLEAKS" ]; then
        add_result 1 "gitleaks" "$_c_bin ($_c_v)"
    else
        add_result 0 "gitleaks" "found ${_c_v:-unparseable} at $_c_bin, need $PIN_GITLEAKS"
    fi
}

check_trivy() {
    _c_bin="$(tool_lookup "${SECURITY_AUDIT_TRIVY_BIN:-}" trivy /opt/homebrew/bin/trivy || true)"
    if [ -z "$_c_bin" ]; then
        add_result 0 "trivy" "not found (set SECURITY_AUDIT_TRIVY_BIN, expected /opt/homebrew/bin/trivy)"
        return 0
    fi
    _c_v="$(trivy_version_of "$_c_bin")"
    if [ "$_c_v" = "$PIN_TRIVY" ]; then
        add_result 1 "trivy" "$_c_bin ($_c_v)"
    else
        add_result 0 "trivy" "found ${_c_v:-unparseable} at $_c_bin, need $PIN_TRIVY"
    fi
}

check_osv_snapshot() {
    if [ ! -d "$OSV_DIR" ]; then
        add_result 0 "osv-snapshot" "missing dir $OSV_DIR (set SECURITY_AUDIT_OSV_DIR)"
        return 0
    fi
    _c_n=0
    for _f in "$OSV_DIR"/*.json; do
        if [ -e "$_f" ]; then
            _c_n=$((_c_n + 1))
        fi
    done
    if [ "$_c_n" -ge "$MIN_ENTRIES" ]; then
        add_result 1 "osv-snapshot" "$OSV_DIR ($_c_n entries >= $MIN_ENTRIES)"
    else
        add_result 0 "osv-snapshot" "$OSV_DIR has $_c_n entries (< $MIN_ENTRIES)"
    fi
}

check_stamp() {
    if [ ! -f "$STAMP" ]; then
        add_result 0 "freshness-stamp" "missing $STAMP — run mirror-refresh.sh on the HOST (set SECURITY_AUDIT_STAMP)"
        return 0
    fi
    _c_epoch="$(stamp_epoch)" || {
        add_result 0 "freshness-stamp" "$STAMP unreadable (no verified_at(_epoch) — not a v2 stamp; re-run mirror-refresh.sh on the HOST)"
        return 0
    }
    _c_now="$(date -u +%s)"
    _c_age=$((_c_now - _c_epoch))
    _c_max=$((MAX_AGE_HOURS * 3600))
    if [ "$_c_age" -lt 0 ]; then
        add_result 0 "freshness-stamp" "$STAMP is in the FUTURE ($_c_age s) — clock skew, refusing"
    elif [ "$_c_age" -le "$_c_max" ]; then
        _c_h=$((_c_age / 3600))
        add_result 1 "freshness-stamp" "$STAMP fresh (age ${_c_h}h <= ${MAX_AGE_HOURS}h)"
    else
        _c_h=$((_c_age / 3600))
        add_result 0 "freshness-stamp" "$STAMP STALE (age ${_c_h}h > ${MAX_AGE_HOURS}h) — re-run mirror-refresh.sh on the HOST"
    fi
}

# check_stamp_tools — the stamp's tool_versions must match the LIVE
# toolchain (parsed with the SAME anchored parsers the refresher uses), NOT
# the pins: go is a floor upstream, but a stamp is a snapshot of the run
# that wrote it, so stamp == live for all four. The poisoned live shape
# this closes: go "64" / govulncheck "10.0" / gitleaks "30.1" / trivy
# "76.2" (the greedy digit-run parser the pre-v2 refresher used).
check_stamp_tools() {
    if [ ! -f "$STAMP" ]; then
        add_result 0 "freshness-stamp-tools" "missing $STAMP — run mirror-refresh.sh on the HOST (set SECURITY_AUDIT_STAMP)"
        return 0
    fi
    _cst_go="$(sed -n 's/.*"go":[ ]*"\([^"]*\)".*/\1/p' "$STAMP" | head -n 1)"
    _cst_gv="$(sed -n 's/.*"govulncheck":[ ]*"\([^"]*\)".*/\1/p' "$STAMP" | head -n 1)"
    _cst_gl="$(sed -n 's/.*"gitleaks":[ ]*"\([^"]*\)".*/\1/p' "$STAMP" | head -n 1)"
    _cst_tv="$(sed -n 's/.*"trivy":[ ]*"\([^"]*\)".*/\1/p' "$STAMP" | head -n 1)"
    _cst_go_bin="$(tool_lookup "${SECURITY_AUDIT_GO_BIN:-}" go /usr/local/go/bin/go || true)"
    _cst_gv_bin="$(tool_lookup "${SECURITY_AUDIT_GOVULNCHECK_BIN:-}" govulncheck "$HOME/go/bin/govulncheck" || true)"
    _cst_gl_bin="$(tool_lookup "${SECURITY_AUDIT_GITLEAKS_BIN:-}" gitleaks /opt/homebrew/bin/gitleaks || true)"
    _cst_tv_bin="$(tool_lookup "${SECURITY_AUDIT_TRIVY_BIN:-}" trivy /opt/homebrew/bin/trivy || true)"
    _cst_live_go="$([ -n "$_cst_go_bin" ] && go_version_of "$_cst_go_bin" || true)"
    _cst_live_gv="$([ -n "$_cst_gv_bin" ] && govulncheck_version_of "$_cst_gv_bin" || true)"
    _cst_live_gl="$([ -n "$_cst_gl_bin" ] && gitleaks_version_of "$_cst_gl_bin" || true)"
    _cst_live_tv="$([ -n "$_cst_tv_bin" ] && trivy_version_of "$_cst_tv_bin" || true)"
    if [ "${_cst_go:-}" = "${_cst_live_go:-}" ] && [ "${_cst_gv:-}" = "${_cst_live_gv:-}" ] \
       && [ "${_cst_gl:-}" = "${_cst_live_gl:-}" ] && [ "${_cst_tv:-}" = "${_cst_live_tv:-}" ] \
       && [ -n "${_cst_go:-}" ] && [ -n "${_cst_gv:-}" ] && [ -n "${_cst_gl:-}" ] && [ -n "${_cst_tv:-}" ]; then
        add_result 1 "freshness-stamp-tools" "stamp tool_versions == live {go=$_cst_live_go, govulncheck=$_cst_live_gv, gitleaks=$_cst_live_gl, trivy=$_cst_live_tv}"
    else
        add_result 0 "freshness-stamp-tools" "stamp tool_versions {go=${_cst_go:-absent}, govulncheck=${_cst_gv:-absent}, gitleaks=${_cst_gl:-absent}, trivy=${_cst_tv:-absent}} != live {go=${_cst_live_go:-absent}, govulncheck=${_cst_live_gv:-absent}, gitleaks=${_cst_live_gl:-absent}, trivy=${_cst_live_tv:-absent}} — re-run mirror-refresh.sh on the HOST"
    fi
}

# check_stamp_expiry — the STAMP's trivy_db_next_update must be present,
# parseable, and in the future. Independent of the ARTIFACT gate
# (check_trivy_db decides on the artifact's metadata.json, never on the
# stamp): a stamp that claims an expired artifact is not a v2 stamp.
check_stamp_expiry() {
    if [ ! -f "$STAMP" ]; then
        add_result 0 "freshness-stamp-expiry" "missing $STAMP — run mirror-refresh.sh on the HOST (set SECURITY_AUDIT_STAMP)"
        return 0
    fi
    _cse_next="$(sed -n 's/.*"trivy_db_next_update":[ ]*"\([^"]*\)".*/\1/p' "$STAMP" | head -n 1)"
    if [ -z "$_cse_next" ]; then
        add_result 0 "freshness-stamp-expiry" "stamp records trivy_db_next_update=<absent> which is MISSING — re-run mirror-refresh.sh on the HOST"
        return 0
    fi
    _cse_epoch="$(rfc3339_epoch "$_cse_next" || true)"
    if [ -z "$_cse_epoch" ]; then
        add_result 0 "freshness-stamp-expiry" "stamp records trivy_db_next_update=$_cse_next which is UNPARSEABLE — re-run mirror-refresh.sh on the HOST"
        return 0
    fi
    _cse_now="$(date -u +%s)"
    if [ "$_cse_epoch" -le "$_cse_now" ]; then
        add_result 0 "freshness-stamp-expiry" "stamp records trivy_db_next_update=$_cse_next which is in the PAST — re-run mirror-refresh.sh on the HOST"
    else
        add_result 1 "freshness-stamp-expiry" "stamp records trivy_db_next_update=$_cse_next (in the future)"
    fi
}

check_trivy_db() {
    _ctd_meta="$TRIVY_DB_DIR/db/metadata.json"
    if [ ! -f "$_ctd_meta" ]; then
        add_result 0 "trivy-db" "missing $_ctd_meta (set SECURITY_AUDIT_TRIVY_DB_DIR)"
        return 0
    fi
    _ctd_next="$(sed -n 's/.*"NextUpdate":"\([^"]*\)".*/\1/p' "$_ctd_meta" | head -n 1)"
    if [ -z "$_ctd_next" ]; then
        add_result 0 "trivy-db" "$_ctd_meta has no \"NextUpdate\" field — DB expired/unverifiable; re-run mirror-refresh.sh on the HOST"
        return 0
    fi
    _ctd_epoch="$(rfc3339_epoch "$_ctd_next" || true)"
    if [ -z "$_ctd_epoch" ]; then
        add_result 0 "trivy-db" "$_ctd_meta NextUpdate=\"$_ctd_next\" is unparseable — DB expired/unverifiable; re-run mirror-refresh.sh on the HOST"
        return 0
    fi
    _ctd_now="$(date -u +%s)"
    if [ "$_ctd_epoch" -le "$_ctd_now" ]; then
        add_result 0 "trivy-db" "trivy DB EXPIRED: NextUpdate=$_ctd_next <= now; re-run mirror-refresh.sh on the HOST"
    else
        add_result 1 "trivy-db" "$TRIVY_DB_DIR/db present (NextUpdate=$_ctd_next)"
    fi
}

check_go
check_govulncheck
check_gitleaks
check_trivy
check_osv_snapshot
check_stamp
check_stamp_tools
check_stamp_expiry
check_trivy_db

# --- report ----------------------------------------------------------------

n_ok=0; n_fail=0
while IFS="$(printf '\t')" read -r r_ok r_name r_detail; do
    [ -n "$r_name" ] || continue
    if [ "$r_ok" = "1" ]; then
        n_ok=$((n_ok + 1))
    else
        n_fail=$((n_fail + 1))
    fi
done <<< "$RESULTS"

if [ "$JSON_MODE" -eq 1 ]; then
    printf '{\n  "ready": %s,\n  "checks": [\n' "$([ "$n_fail" -eq 0 ] && echo true || echo false)"
    _first=1
    while IFS="$(printf '\t')" read -r r_ok r_name r_detail; do
        [ -n "$r_name" ] || continue
        [ "$_first" -eq 1 ] || printf ',\n'
        _first=0
        printf '    {"name": "%s", "ok": %s, "detail": "%s"}' \
            "$(json_escape "$r_name")" \
            "$([ "$r_ok" = "1" ] && echo true || echo false)" \
            "$(json_escape "$r_detail")"
    done <<< "$RESULTS"
    printf '\n  ]\n}\n'
else
    echo "security-audit precondition probe (READ-ONLY):"
    while IFS="$(printf '\t')" read -r r_ok r_name r_detail; do
        [ -n "$r_name" ] || continue
        if [ "$r_ok" = "1" ]; then
            echo "[OK]   $r_name: $r_detail"
        else
            echo "[FAIL] $r_name: $r_detail"
        fi
    done <<< "$RESULTS"
    if [ "$n_fail" -eq 0 ]; then
        echo "READY ($n_ok checks passed) — safe to dispatch an offline audit commission"
    else
        echo "NOT READY ($n_ok passed, $n_fail unmet) — do NOT dispatch; fix the [FAIL] items above"
    fi
fi

[ "$n_fail" -eq 0 ]
