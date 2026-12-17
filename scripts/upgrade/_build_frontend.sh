#!/bin/bash
# ============================================================================
# scripts/upgrade/_build_frontend.sh — build the Angular FE and stamp
# provenance (cn 0472b31f trap family; 2026-10-04)
# ============================================================================
#
# THE TRAP. The stage.sh staleness trap family has materialized TWICE on
# dist/ensemble-prod and once on frontend/dist (2026-10-02: 21 files would
# have shipped v0.16.9-era under v0.16.10 label). The structural fix is
# provenance verification at stage time, which requires a provenance
# sidecar to exist next to the build. This script IS the wrapper that
# produces that sidecar for the FE: it runs the D4c install+build chain
# (`corepack enable && npm ci --prefer-offline && npm run build`) in
# frontend/, then writes the sidecar NEXT TO the file the stage verifier
# hashes — frontend/dist/frontend/browser/index.html.build-provenance
# .json (sibling-of-artifact per the _provenance_path convention; NOT a
# bare frontend/dist/.build-provenance.json).
#
# USAGE:
#   bash scripts/upgrade/_build_frontend.sh
#
# NO argv. NO env override of the BUILD COMMAND — the script is a
# single-purpose operator gesture: build FE + write provenance, atomically.
# It exits 0 on success, 1 on build failure, 78 on env refusal (missing
# npm/corepack, or the D7b disk-headroom refusal below). The build step
# itself is the SAME `npm run build` the project has always used
# (`ng build frontend && npm run build:qa-app`); D4c adds only the pinned
# install chain in front of it.
#
# D7b/E7 (qna-angular-spa): a delivery-time disk re-check runs BEFORE the
# npm build — 12 GiB floor, fail-closed, exit 78. The two env knobs it reads
# are the house disk knobs, shared with the stage leg:
# ENSEMBLE_STAGE_MIN_AVAIL_BYTES (test-only threshold) and
# ENSEMBLE_STAGE_ALLOW_LOW_DISK=1 (explicit, LOUD bypass). Neither can
# change WHAT is built.
#
# This script is a HELPER, not a gate — it does not refuse stale state
# (that's stage.sh's job). The operator runs it after every meaningful
# frontend/ change; stage.sh verifies the sidecar exists + matches the
# current tree at stage time.
#
# BSD/macOS safety: git-native primitives only (git rev-parse, git
# status --porcelain) — no stat/date/sha-tool gymnastics. This matches
# the lib.sh portability discipline.
# ============================================================================

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

LOG_TAG="upgrade-build-fe"

# shellcheck source=scripts/upgrade/lib.sh
. "$SCRIPT_DIR/lib.sh"

# Initialize UP_TARGET so the lib.sh _log/_warn helpers have a target
# label. This is a build helper, not a stage; we pick a stable label
# ("fe") so the journal history (if any) is greppable.
UP_TARGET="${UP_TARGET:-fe}"
export UP_TARGET

# Find the FE root. The convention: <REPO_ROOT>/frontend (the only
# supported layout — the spec, package.json, and angular.json all live
# there). Refuse if missing.
FE_ROOT="$REPO_ROOT/frontend"
if [ ! -d "$FE_ROOT" ]; then
    _warn "no frontend/ directory at $FE_ROOT — refusing (this script is a build helper, not a stage; the operator must be in the agents-ensemble checkout)"
    exit 78
fi

# Verify node/npm is on PATH (we cannot rely on a hard path the way
# stage.sh does for `uv`, because the FE build's toolchain is per-host;
# the operator's session is the right place to fix their PATH). HARD
# refuse with remedy text if npm is missing.
if ! command -v npm >/dev/null 2>&1; then
    _warn "npm not found on PATH — refusing to build. Remedies, in order:"
    _warn "  1) install Node + npm per https://nodejs.org/ (or your platform's package manager)"
    _warn "  2) source your shell rc to put npm on PATH (bash: 'source ~/.bashrc'; zsh: 'source ~/.zshrc')"
    _warn "  3) invoke this script from a session that already has npm on PATH"
    exit 78
fi

# D4c: corepack is what makes `npm` resolve to the PINNED packageManager
# (package.json packageManager: npm@10.9.4) instead of whatever npm the
# host happens to ship — a build on an unpinned toolchain is not a
# reproducible build. Same refuse-loud-with-remedy shape as the npm check.
if ! command -v corepack >/dev/null 2>&1; then
    _warn "corepack not found on PATH — refusing to build (D4c pins the npm version via packageManager: npm@10.9.4; without corepack the build would run on whatever npm the host ships). Remedies, in order:"
    _warn "  1) use the Node version pinned by frontend/.nvmrc (v24) — corepack ships with it: 'nvm use' in frontend/"
    _warn "  2) source your shell rc / re-enter the session so corepack is on PATH"
    _warn "  3) invoke this script from a session that already has corepack on PATH"
    exit 78
fi

# ── D7b/E7 — delivery-time disk re-check for the BUILD leg ──────────────────
# The release-lane disk floor (12 GiB) is a DELIVERY-TIME re-check at two
# points: before the npm build (HERE) and before stage.sh (the stage leg).
# E7's default-if-silent is "no build until >= 12 GiB", so this REFUSES
# (exit 78, fail-closed) rather than building into a full disk.
#
# The constant is named FE_BUILD_* on purpose: lib.sh on origin/latest
# carries STAGE_DISK_MIN_AVAIL_BYTES_DEFAULT + _stage_disk_headroom_gate
# (the stage leg, landed by the disk-instrument lane), and a same-named
# constant here would collide at merge time. The VALUE is the same 12 GiB
# (12884901888) and the env knobs are the SAME house names
# (ENSEMBLE_STAGE_MIN_AVAIL_BYTES = test-only; ENSEMBLE_STAGE_ALLOW_LOW_DISK=1
# = explicit LOUD bypass) — one operator knob for both delivery points,
# never two floors. Measurement derives the fs from the TARGET DIR (the
# deepest existing ancestor), never a hardcoded device.
FE_BUILD_DISK_MIN_AVAIL_BYTES_DEFAULT=12884901888

_fe_build_disk_min_avail_bytes() {
    local raw="${ENSEMBLE_STAGE_MIN_AVAIL_BYTES:-}"
    case "$raw" in
        "") printf '%s\n' "$FE_BUILD_DISK_MIN_AVAIL_BYTES_DEFAULT"; return 0 ;;
    esac
    # digits only, 1..15 digits, numerically >= 1 — anything else is an
    # INVALID override and yields the DEFAULT (never a silent zero-gate).
    if printf '%s' "$raw" | grep -Eq '^[0-9]{1,15}$' \
        && [ "$(awk -v v="$raw" 'BEGIN{print (v + 0 >= 1) ? 1 : 0}')" = "1" ]; then
        printf '%s\n' "$raw"
    else
        printf '%s\n' "$FE_BUILD_DISK_MIN_AVAIL_BYTES_DEFAULT"
    fi
}

# _fe_build_disk_gate <target-dir> — rc 0 = PASS (or loud bypass); rc 1 = REFUSE.
_fe_build_disk_gate() {
    local target="${1:-}" probe threshold df_row avail mount kernel is_low avail_gib min_gib
    if [ -z "$target" ]; then
        _warn "fe-build disk headroom: no target dir given — refusing (fail-closed)"
        return 1
    fi
    threshold="$(_fe_build_disk_min_avail_bytes)"
    probe="$target"
    while [ ! -d "$probe" ]; do
        probe="$(dirname "$probe")"
        [ "$probe" = "/" ] && break
    done
    if [ ! -d "$probe" ]; then
        _warn "fe-build disk headroom: no existing ancestor of '$target' to measure — refusing (fail-closed; escape: ENSEMBLE_STAGE_ALLOW_LOW_DISK=1)"
        return 1
    fi
    # ONE df call; uname dispatch keeps the lib.sh shell contract (Bash 3.2 /
    # BSD tools, macOS included). -P is LOAD-BEARING on the BSD arm: without
    # it a long filesystem name WRAPS onto its own line and NR==2 becomes the
    # name-only row -> $4 empty -> a fabricated "avail=0" refusal instead of
    # the honest measurement-unavailable one.
    kernel="$(uname -s 2>/dev/null || printf 'unknown')"
    case "$kernel" in
        Darwin|*BSD*)
            df_row="$(LC_ALL=C df -kP "$probe" 2>/dev/null \
                | awk 'NR==2{printf "%s\t%s", $4 * 1024, $NF}')"
            ;;
        *)
            df_row="$(LC_ALL=C df -B1 --output=avail,target "$probe" 2>/dev/null \
                | awk 'NR==2{printf "%s\t%s", $1, $2}')"
            ;;
    esac
    avail="${df_row%%$'\t'*}"
    mount="${df_row#*$'\t'}"
    case "$avail" in
        ''|*[!0-9]*)
            if [ "${ENSEMBLE_STAGE_ALLOW_LOW_DISK:-}" = "1" ]; then
                _log "fe-build disk headroom: BYPASSED — measurement UNAVAILABLE (df failed for '$probe') and ENSEMBLE_STAGE_ALLOW_LOW_DISK=1 was set EXPLICITLY: proceeding WITHOUT a headroom verdict (operator-accepted risk)"
                return 0
            fi
            _warn "fe-build disk headroom: REFUSED — available space could NOT be measured (df failed for '$probe') — refusing fail-closed (escape: fix df, or set ENSEMBLE_STAGE_ALLOW_LOW_DISK=1 explicitly)"
            return 1
            ;;
    esac
    is_low="$(awk -v a="$avail" -v t="$threshold" 'BEGIN{print (a + 0 < t + 0) ? 1 : 0}')"
    avail_gib="$(awk -v b="$avail" 'BEGIN{printf "%.2f", b / 1073741824}')"
    min_gib="$(awk -v b="$threshold" 'BEGIN{printf "%.2f", b / 1073741824}')"
    if [ "$is_low" = "0" ]; then
        _log "fe-build disk headroom: PASS — avail=${avail} B (${avail_gib} GiB) >= min=${threshold} B (${min_gib} GiB) on fs '${mount}' holding ${target}"
        return 0
    fi
    if [ "${ENSEMBLE_STAGE_ALLOW_LOW_DISK:-}" = "1" ]; then
        _log "fe-build disk headroom: BYPASSED — avail=${avail} B (${avail_gib} GiB) < min=${threshold} B (${min_gib} GiB) on fs '${mount}' and ENSEMBLE_STAGE_ALLOW_LOW_DISK=1 was set EXPLICITLY: proceeding (operator-accepted risk)"
        return 0
    fi
    _warn "fe-build disk headroom: REFUSED — avail=${avail} B (${avail_gib} GiB) < min=${threshold} B (${min_gib} GiB) on fs '${mount}' holding ${target} (D7b/E7: no build until >= the 12 GiB floor; reclaim first — the stage-tree close-gate census legs refuse every candidate, so do NOT assume that lane clears space — or set ENSEMBLE_STAGE_ALLOW_LOW_DISK=1 to proceed on operator-accepted risk)"
    return 1
}

# Compute the staging-tree identity ONCE (used in the provenance
# sidecar). HEAD is the commit at the time of the build (NOT the
# artifact's modification time — we want git identity, not fs mtime).
# The dirty flag is the WORKING-TREE state at the moment of the build.
HEAD_SHA="$(git -C "$REPO_ROOT" rev-parse HEAD 2>/dev/null || true)"
GIT_DIRTY="$(_git_dirty_porcelain)"

# D7b/E7 — delivery-time disk re-check BEFORE the npm build (the build leg;
# the stage leg is stage.sh's own headroom gate). Exits 78 on refusal.
_fe_build_disk_gate "$FE_ROOT" || exit 78

# Run the build. D4c: `corepack enable` + `npm ci --prefer-offline`, then the
# package.json `build` shape — `npm run build` itself is UNCHANGED (it is
# `ng build frontend && npm run build:qa-app`, which includes the qa-app
# post-build stable-entry step). `npm ci` installs EXACTLY package-lock.json
# (it prunes node_modules first), which is the reproducibility point;
# corepack is what makes `npm` resolve to the pinned packageManager
# (npm@10.9.4). Both are FATAL on failure — a build on an unpinned
# toolchain is not a reproducible build, and a failed install must not
# reach the provenance sidecar write below.
_log "running 'corepack enable && npm ci --prefer-offline && npm run build' in $FE_ROOT (head=${HEAD_SHA:0:12} dirty=$GIT_DIRTY)"
if ! (cd "$FE_ROOT" && corepack enable && npm ci --prefer-offline && npm run build); then
    _warn "FE build FAILED (corepack enable / npm ci --prefer-offline / npm run build exited non-zero) — refusing to write a provenance sidecar for a failed build"
    exit 1
fi

# Sanity: the build must have produced the canonical entry point. The
# stage verifier points at frontend/dist/frontend/browser/index.html
# (the file the verifier hashes). If the build did not produce it, we
# cannot write a sidecar the stage verifier will accept — refuse loud.
FE_BROWSER_DIR="$FE_ROOT/dist/frontend/browser"
if [ ! -d "$FE_BROWSER_DIR" ] || [ ! -f "$FE_BROWSER_DIR/index.html" ]; then
    _warn "FE build produced no $FE_BROWSER_DIR/index.html — refusing to write provenance (the stage verifier hashes this file; a missing sidecar target means the sidecar would be lying about a build that didn't happen)"
    exit 1
fi

# Write provenance sidecar. The verifier points at the index.html
# (sibling to the sidecar — by convention, "<artifact>.build-provenance
# .json"). Same JSON shape as the backend provenance; the build_tool
# field distinguishes them for log greppability.
FE_TARGET="$FE_BROWSER_DIR/index.html"
_provenance_write "$FE_TARGET" "$HEAD_SHA" "$GIT_DIRTY" "npm run build:frontend" \
    || { _warn "provenance write FAILED for $FE_TARGET — the build succeeded but the sidecar is missing; stage will refuse as provenance-missing. Re-run this script to retry the sidecar write."; exit 1; }

_log "FE build + provenance complete (sidecar: $FE_TARGET.build-provenance.json)"
exit 0
