#!/usr/bin/env bash
# provision.sh — host-side provisioning/verification of the air-gapped
# security-audit scanner toolchain (gitleaks, trivy, govulncheck, go).
#
# Exit codes (FROZEN CONTRACT):
#   probe (default): 0 = READY (toolchain present, versions match pins)
#                    1 = NOT READY (prints exactly what is missing)
#                    2 = usage error
#   install:         0 = provisioned (probe READY after install)
#                    1 = still NOT READY after install
#                    2 = usage error
#                    3 = no egress (install REQUIRES host network)
#                    4 = a repo go.mod/go.sum changed during the run
#   warm-cache:      0 = module cache warmed, repo untouched
#                    2 = usage error
#                    3 = module download failed (needs egress or warm cache)
#                    4 = the repo's go.mod/go.sum changed
#
# FENCES:
#   - NEVER writes inside any git repo: installs go to Homebrew's prefix,
#     $GOPATH ($HOME/go) and the Go build cache. After every mutating run
#     the sha256 of ./go.mod and ./go.sum is asserted unchanged (exit 4).
#   - NEVER edits go.mod / go.sum / go.work. `go install pkg@version` and
#     `go mod download` run OUTSIDE the repo (temp dir for the download).
#   - Idempotent: a warm host takes the verify-only fast path.
#
# Overridable paths (no absolute host paths are baked in):
#   SECURITY_AUDIT_GO_BIN           default /usr/local/go/bin/go, then PATH
#   SECURITY_AUDIT_GOVULNCHECK_BIN  default $HOME/go/bin/govulncheck, then PATH
#   SECURITY_AUDIT_GITLEAKS_BIN     default /opt/homebrew/bin/gitleaks, then PATH
#   SECURITY_AUDIT_TRIVY_BIN        default /opt/homebrew/bin/trivy, then PATH

set -euo pipefail

PIN_GITLEAKS="${SECURITY_AUDIT_PIN_GITLEAKS:-8.30.1}"
PIN_TRIVY="${SECURITY_AUDIT_PIN_TRIVY:-0.76.2}"
PIN_GOVULNCHECK="${SECURITY_AUDIT_PIN_GOVULNCHECK:-v1.10.0}"
PIN_GO_MIN="${SECURITY_AUDIT_PIN_GO_MIN:-1.26.1}"
GOVULNCHECK_MODULE="golang.org/x/vuln/cmd/govulncheck"

# --- helpers ---------------------------------------------------------------

sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | cut -d' ' -f1
    else
        shasum -a 256 "$1" | cut -d' ' -f1
    fi
}

# tool_lookup <env-var-value> <name> <default-path>
# Resolves a tool: explicit env override > documented default path > PATH.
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

# version_ge <a> <b> — dotted numeric comparison, bash-3.2 safe.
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

# go_version <go-bin> -> "1.26.1" (empty on failure)
go_version_of() {
    "$1" version 2>/dev/null | sed -n 's/^go version go\([0-9][0-9.]*\) .*/\1/p'
}

# govulncheck_version <bin> -> "v1.10.0" (from `-version` "Scanner:" line)
govulncheck_version_of() {
    "$1" -version 2>/dev/null | sed -n 's/^Scanner: govulncheck@\([^ ]*\)$/\1/p'
}

# gitleaks_version <bin> -> "8.30.1"
gitleaks_version_of() {
    "$1" version 2>/dev/null | tail -n 1 | tr -d '[:space:]'
}

# trivy_version <bin> -> "0.76.2" (from "Version:" line)
trivy_version_of() {
    "$1" --version 2>/dev/null | sed -n 's/^Version: \([0-9][0-9.]*\)$/\1/p'
}

# record_repo_hashes — snapshot ./go.mod ./go.sum digests of the CWD repo.
_REPO_HASHES_FILE=""
record_repo_hashes() {
    _rrf="$(mktemp "${TMPDIR:-/tmp}/sec-audit-hashes.XXXXXX")"
    _REPO_HASHES_FILE="$_rrf"
    : > "$_rrf"
    for _f in go.mod go.sum; do
        if [ -f "$_f" ]; then
            printf '%s %s\n' "$(sha256_of "$_f")" "$_f" >> "$_rrf"
        else
            printf 'ABSENT %s\n' "$_f" >> "$_rrf"
        fi
    done
}

# assert_repo_unchanged — exit 4 (FROZEN) if a tracked digest changed.
assert_repo_unchanged() {
    _au_bad=0
    for _f in go.mod go.sum; do
        if [ -f "$_f" ]; then
            _au_now="$(sha256_of "$_f")"
        else
            _au_now="ABSENT"
        fi
        _au_then="$(grep " $_f\$" "$_REPO_HASHES_FILE" | cut -d' ' -f1)"
        if [ "$_au_now" != "$_au_then" ]; then
            echo "REFUSAL: $_f changed during the run (was ${_au_then:-?}, now $_au_now) — exit 4"
            _au_bad=1
        fi
    done
    if [ "$_au_bad" -ne 0 ]; then
        exit 4
    fi
}

cleanup() {
    if [ -n "$_REPO_HASHES_FILE" ] && [ -f "$_REPO_HASHES_FILE" ]; then
        rm -f "$_REPO_HASHES_FILE"
    fi
}
trap cleanup EXIT

# --- probe -----------------------------------------------------------------

check_ok=0; check_fail=0

probe_check() { # <name> <ok:0/1> <detail>
    if [ "$2" -eq 0 ]; then
        echo "[OK]   $1: $3"
        check_ok=$((check_ok + 1))
    else
        echo "[FAIL] $1: $3"
        check_fail=$((check_fail + 1))
    fi
}

cmd_probe() {
    check_ok=0; check_fail=0
    _p_go_env="${SECURITY_AUDIT_GO_BIN:-}"
    _p_gv_env="${SECURITY_AUDIT_GOVULNCHECK_BIN:-}"
    _p_gl_env="${SECURITY_AUDIT_GITLEAKS_BIN:-}"
    _p_tv_env="${SECURITY_AUDIT_TRIVY_BIN:-}"

    _p_go="$(tool_lookup "$_p_go_env" go /usr/local/go/bin/go || true)"
    _p_gv="$(tool_lookup "$_p_gv_env" govulncheck "$HOME/go/bin/govulncheck" || true)"
    _p_gl="$(tool_lookup "$_p_gl_env" gitleaks /opt/homebrew/bin/gitleaks || true)"
    _p_tv="$(tool_lookup "$_p_tv_env" trivy /opt/homebrew/bin/trivy || true)"

    if [ -n "$_p_go" ]; then
        _p_gover="$(go_version_of "$_p_go")"
        if [ -n "$_p_gover" ] && version_ge "$_p_gover" "$PIN_GO_MIN"; then
            probe_check "go" 0 "$_p_go (go$_p_gover >= $PIN_GO_MIN)"
        else
            probe_check "go" 1 "found ${_p_gover:-unparseable} at $_p_go, need >= $PIN_GO_MIN"
        fi
    else
        probe_check "go" 1 "not found (set SECURITY_AUDIT_GO_BIN, expected /usr/local/go/bin/go or on PATH)"
    fi

    if [ -n "$_p_gv" ]; then
        _p_gvver="$(govulncheck_version_of "$_p_gv")"
        if [ "$_p_gvver" = "$PIN_GOVULNCHECK" ]; then
            probe_check "govulncheck" 0 "$_p_gv ($_p_gvver)"
        else
            probe_check "govulncheck" 1 "found ${_p_gvver:-unparseable} at $_p_gv, need $PIN_GOVULNCHECK"
        fi
    else
        probe_check "govulncheck" 1 "not found (set SECURITY_AUDIT_GOVULNCHECK_BIN, expected $HOME/go/bin/govulncheck)"
    fi

    if [ -n "$_p_gl" ]; then
        _p_glver="$(gitleaks_version_of "$_p_gl")"
        if [ "$_p_glver" = "$PIN_GITLEAKS" ]; then
            probe_check "gitleaks" 0 "$_p_gl ($_p_glver)"
        else
            probe_check "gitleaks" 1 "found ${_p_glver:-unparseable} at $_p_gl, need $PIN_GITLEAKS"
        fi
    else
        probe_check "gitleaks" 1 "not found (set SECURITY_AUDIT_GITLEAKS_BIN, expected /opt/homebrew/bin/gitleaks)"
    fi

    if [ -n "$_p_tv" ]; then
        _p_tvver="$(trivy_version_of "$_p_tv")"
        if [ "$_p_tvver" = "$PIN_TRIVY" ]; then
            probe_check "trivy" 0 "$_p_tv ($_p_tvver)"
        else
            probe_check "trivy" 1 "found ${_p_tvver:-unparseable} at $_p_tv, need $PIN_TRIVY"
        fi
    else
        probe_check "trivy" 1 "not found (set SECURITY_AUDIT_TRIVY_BIN, expected /opt/homebrew/bin/trivy)"
    fi

    if [ "$check_fail" -eq 0 ]; then
        echo "READY ($check_ok checks passed)"
        return 0
    fi
    echo "NOT READY ($check_ok passed, $check_fail missing/mismatched) — see [FAIL] lines above"
    return 1
}

# --- egress preflight ------------------------------------------------------

# require_egress — install/warm paths run HOST-side; refuse loudly offline.
require_egress() {
    if ! command -v curl >/dev/null 2>&1; then
        echo "REFUSAL: curl is required for the egress preflight — install it first" >&2
        exit 3
    fi
    if ! curl -fsS --max-time 15 -o /dev/null "https://proxy.golang.org/" 2>/dev/null; then
        echo "REFUSAL (exit 3): no egress — provisioning needs the HOST network;" >&2
        echo "  an agent lane must not gain egress. Run this yourself with network access." >&2
        exit 3
    fi
}

# --- install ---------------------------------------------------------------

cmd_install() {
    # Idempotent fast path: a warm host is verify-only.
    if cmd_probe_fast; then
        echo "already provisioned — verify-only fast path, nothing installed"
        return 0
    fi

    require_egress

    record_repo_hashes

    if ! command -v brew >/dev/null 2>&1; then
        echo "REFUSAL: Homebrew (brew) not found on PATH — install it first" >&2
        return 1
    fi
    _i_gl="$(tool_lookup "${SECURITY_AUDIT_GITLEAKS_BIN:-}" gitleaks /opt/homebrew/bin/gitleaks || true)"
    if [ -z "$_i_gl" ] || [ "$(gitleaks_version_of "$_i_gl")" != "$PIN_GITLEAKS" ]; then
        echo "brew install gitleaks (pin $PIN_GITLEAKS)"
        brew install gitleaks
    fi
    _i_tv="$(tool_lookup "${SECURITY_AUDIT_TRIVY_BIN:-}" trivy /opt/homebrew/bin/trivy || true)"
    if [ -z "$_i_tv" ] || [ "$(trivy_version_of "$_i_tv")" != "$PIN_TRIVY" ]; then
        echo "brew install trivy (pin $PIN_TRIVY)"
        brew install trivy
    fi

    _i_go="$(tool_lookup "${SECURITY_AUDIT_GO_BIN:-}" go /usr/local/go/bin/go || true)"
    if [ -z "$_i_go" ]; then
        echo "REFUSAL: go not found — install Go (>= $PIN_GO_MIN) first (default /usr/local/go/bin/go)" >&2
        return 1
    fi
    _i_gv="$(tool_lookup "${SECURITY_AUDIT_GOVULNCHECK_BIN:-}" govulncheck "$HOME/go/bin/govulncheck" || true)"
    if [ -z "$_i_gv" ] || [ "$(govulncheck_version_of "$_i_gv")" != "$PIN_GOVULNCHECK" ]; then
        echo "go install $GOVULNCHECK_MODULE@$PIN_GOVULNCHECK (via $_i_go, GOFLAGS=-mod=readonly GOTOOLCHAIN=local)"
        # `go install pkg@version` runs in module-aware mode with NO module:
        # it downloads to $GOPATH/pkg/mod and writes only $GOPATH/bin — it
        # never edits any go.mod/go.sum/go.work.
        env GOFLAGS=-mod=readonly GOTOOLCHAIN=local "$_i_go" install "${GOVULNCHECK_MODULE}@${PIN_GOVULNCHECK}"
    fi

    assert_repo_unchanged

    if cmd_probe_fast; then
        echo "provision COMPLETE — toolchain READY"
        return 0
    fi
    echo "install finished but the probe is still NOT READY — see probe output above" >&2
    return 1
}

# cmd_probe_fast — probe WITHOUT the READY/NOT-READY verdict line; rc only.
cmd_probe_fast() {
    cmd_probe
    [ "$check_fail" -eq 0 ]
}

# --- warm-cache ------------------------------------------------------------

cmd_warm_cache() { # <module-dir>
    _w_dir="${1:-}"
    if [ -z "$_w_dir" ] || [ ! -d "$_w_dir" ]; then
        echo "usage: $0 warm-cache <module-dir>" >&2
        exit 2
    fi
    if [ ! -f "$_w_dir/go.mod" ]; then
        echo "REFUSAL: $_w_dir has no go.mod — warm-cache warms a Go MODULE" >&2
        exit 2
    fi
    _w_go="$(tool_lookup "${SECURITY_AUDIT_GO_BIN:-}" go /usr/local/go/bin/go || true)"
    if [ -z "$_w_go" ]; then
        echo "REFUSAL: go not found (default /usr/local/go/bin/go)" >&2
        exit 2
    fi

    record_repo_hashes

    # Copy go.mod/go.sum into a temp dir and download THERE: the repo is
    # never a write target and `go mod download` cannot touch its manifest.
    _w_tmp="$(mktemp -d "${TMPDIR:-/tmp}/sec-audit-warm.XXXXXX")"
    cp "$_w_dir/go.mod" "$_w_tmp/go.mod"
    if [ -f "$_w_dir/go.sum" ]; then
        cp "$_w_dir/go.sum" "$_w_tmp/go.sum"
    fi
    echo "warming module cache for $(sed -n 's/^module //p' "$_w_tmp/go.mod") (via $_w_go)"
    if ! (cd "$_w_tmp" && env GOFLAGS=-mod=readonly GOTOOLCHAIN=local "$_w_go" mod download); then
        rm -rf "$_w_tmp"
        echo "REFUSAL (exit 3): go mod download failed — this needs HOST egress" >&2
        echo "  (or a warm module cache). An agent lane must not gain egress." >&2
        exit 3
    fi
    rm -rf "$_w_tmp"

    assert_repo_unchanged
    echo "module cache warmed; repo go.mod/go.sum unchanged"
}

# --- dispatch --------------------------------------------------------------

usage() {
    cat >&2 <<EOF
usage: $0 [probe]              verify the toolchain against the pins (default)
       $0 install              host-side install (NEEDS EGRESS; exit 3 offline)
       $0 warm-cache <dir>     warm the Go module cache for a module dir

pins: gitleaks=$PIN_GITLEAKS trivy=$PIN_TRIVY govulncheck=$PIN_GOVULNCHECK go>=$PIN_GO_MIN
EOF
    exit 2
}

subcmd="${1:-probe}"
case "$subcmd" in
    probe) shift || true; [ "$#" -eq 0 ] || usage; cmd_probe || exit $? ;;
    install) shift || true; [ "$#" -eq 0 ] || usage; cmd_install || exit $? ;;
    warm-cache) shift; [ "$#" -eq 1 ] || usage; cmd_warm_cache "$1" || exit $? ;;
    *) usage ;;
esac
