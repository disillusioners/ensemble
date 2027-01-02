#!/bin/bash
# ============================================================================
# scripts/upgrade/stage.sh — build + assemble a release (P2.1 T2, ADR-004/009)
# ============================================================================
# Assembles $INSTALL_DIR/releases/<VERSION>/ — the staged payload (D-FA4.1):
#
#   releases/<ver>/ensemble-prod        (bare PyInstaller build, or
#                                        --skip-build <path> prebuilt binary)
#   releases/<ver>/agents/              (repo agents/ tree, clean copy)
#   releases/<ver>/frontend/dist/       (repo frontend build, clean copy)
#   releases/<ver>/launcher.sh          [ARCHITECT AMENDMENT 2026-08-22 — the
#                                        launcher joins the staged payload; the
#                                        manifest gains launcher_sha256; promote
#                                        swaps it in the stopped window]
#   releases/<ver>/config.yaml
#   releases/<ver>/scripts/upgrade/*    [D3 — the EXECUTOR SCRIPT FAMILY
#                                        (promote.sh, lib.sh, stage.sh,
#                                        restart.sh, rollback.sh, status.sh,
#                                        adopt-unit.sh, ledger_check.py,
#                                        journal_read.py, journal_splice.py,
#                                        _build_frontend.sh) plus
#                                        scripts/stop-ensemble.sh and
#                                        scripts/install-dir-guard.sh. The
#                                        canonical list + the placement
#                                        primitives live in
#                                        scripts/upgrade/executor_family.sh
#                                        (ONE definition for the payload and
#                                        the flat install). PAYLOAD-RELATIVE
#                                        paths, so the promote stop step's
#                                        sibling leg (<scripts_dir>/../stop-
#                                        ensemble.sh) resolves INSIDE the
#                                        payload — the v0.29.16 halt class
#                                        (rc=127, no stop script) was
#                                        possible only because NO packaging
#                                        lane shipped these trees.]
#   releases/<ver>/daemon/plugin_subsystem/
#                                       [Fix #3, ENSEMBLE-32 — the
#                                        plugin-staleness predicate SLICE
#                                        (promote_staleness.py), so the
#                                        promote-time gate's
#                                        <lib.sh-dir>/../../daemon/…
#                                        resolution holds INSIDE a
#                                        release-staged payload too; the
#                                        v0.30.5/v0.30.9 release-staged
#                                        promotes refused FAIL-CLOSED
#                                        without it (incident §3.3/§7
#                                        defect #3). Stage REFUSES (exit 78)
#                                        when the staged predicate fails
#                                        its entry check.]
#   releases/<ver>/manifest.json        (ADR-004 M5 fields + D-FA4.4 checksums
#                                        + scripts_tree_sha256 /
#                                        scripts_manifest — the shipped
#                                        family is under the release's
#                                        integrity contract, like the other
#                                        trees)
#
# NO PLIST EVER (property, not accident): the launchd plists
# (scripts/com.ensemble.prod.plist, scripts/com.ensemble.watchdog.plist) are
# OPERATOR-side (make plist-install stages them into <install>/data/) and are
# NOT part of any release payload. The family list is an explicit
# enumeration, so a plist cannot ride along; the layout pin test
# (tests/test_executor_family_payload.sh) enforces the property over the
# whole staged tree.
#
# NO `.env` EVER inside the release dir (ADR-014/m6) — the env marker
# ENSEMBLE_SELF_ENV=<dev|demo|live|sandbox> is staged into INSTALL_DIR/.env
# (D-FA2.3 RATIFIED). The marker stays the HIGHEST-PRIORITY signal — the
# tool layer reads it first (P2.2 env self-match consumes it). 2026-09-22
# supersession (user directive): the marker is OPTIONAL with explicit
# opt-out; a marker-absent daemon auto-derives the env from launch
# evidence (multi-signal — frozen-binary + releases/ for sandbox;
# install-dir + POSTGRES_DB cross-check for live/demo; dev-shape
# POSTGRES_DB for dev). Stage.sh still stages the marker so the
# operator's staging intent overrides any ambient host evidence
# (e.g. the LIVE daemon at port 9797 which pre-dates P2.1 had no
# marker; re-staging now seeds the explicit marker on a fresh promote).
#
# NO FLIP: staging never touches `current` (that is promote.sh).
#
# VERSION discipline (ADR-009 D3): explicit VERSION required; HEAD must be
# exactly tagged VERSION (git describe --tags --exact-match) else exit 78 —
# no auto pull, no network fetch ANYWHERE in this pipeline (local checkout
# only). NEVER `make build`/`make pyinstaller` from here: the ensure-latest
# chain would yank the feature branch (deploy.sh:19-22 rationale).
#
# USAGE:
#   VERSION=v0.10.6 bash scripts/upgrade/stage.sh demo
#   bash scripts/upgrade/stage.sh demo --version v0.10.6
#   bash scripts/upgrade/stage.sh sandbox --version v1 --skip-build ./stub-prod
#   (sandbox also needs INSTALL_DIR=<dir> PORT=<port> [POSTGRES_DB=<db>])
#
# FRESHNESS GUARD (cn 0472b31f trap family; 2026-10-04): a structural
# fail-closed check refuses stage when (a) the staging tree is not at the
# integration tip (catches the v0.16.13 payload case — tag placed on a
# non-tip commit, actual fixes landed later on the tip), or (b) the
# prebuilt artifact at dist/ensemble-prod (or frontend/dist/frontend/
# browser) has no build provenance sidecar, has a malformed sidecar
# (missing/empty/unrecognized load-bearing field — no value ever skips a
# check), was built on a dirty tree, was built at a different commit, or
# no longer matches its recorded sha256. The override is argv-only:
# --allow-stale-stage (mirrors --f2-verified-closed; journaled DURABLY on
# the install dir — the journal is created if absent — and audited at
# accept). See docs/runbooks/upgrade-drills.md §A (Stage freshness guard)
# for the operator remedy per refusal token.
#
# ROLLBACK SAFETY DERIVATION (D-FA4.5): `rollback_safe` defaults to the
# release author's call via ENSEMBLE_ROLLBACK_SAFE={0,1}; when unset it is
# DERIVED — false iff the staged migration set contains destructive DDL
# (DROP TABLE / DROP COLUMN → contains_contract_phase=true), else true.
# known_schema_gen = migration head at stage time (informational only).
#
# EXIT CODES: 0 staged (or idempotently re-staged) · 1 stage failure ·
# 78 config refuse (missing VERSION / tag mismatch / missing binary / unknown
# target / unconfirmed live / pipeline-busy / disk-headroom refusal — the
# stage headroom gate, below, refuses when the fs that will hold the staged
# release has less than the minimum avail, default 12 GiB).
# ============================================================================

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
LOG_TAG="upgrade-stage"

VERSION="${VERSION:-}"
SKIP_BUILD=0
BINARY_SRC=""
TARGET_ARG=""
# STAGE_FRESHNESS_OVERRIDE — argv-only override flag (--allow-stale-stage;
# mirrors the --f2-verified-closed pattern from promote.sh: 2026-10-04
# cn 0472b31f trap family). Unlocks BOTH the tip-identity check
# (non-tip-tree) AND the artifact provenance check (provenance-* + dirty-
# build), and journals the override on the install dir's state.json so
# the operator's acceptance is auditable. NEVER set as a side effect of
# any other argv (a leading '-' ends the value per the --skip-build
# pattern; the flag is a STICKY BOOL, no value).
STAGE_FRESHNESS_OVERRIDE=0
args=("$@")
i=0
while [ $i -lt ${#args[@]} ]; do
    arg="${args[$i]}"
    case "$arg" in
        demo|live|sandbox) TARGET_ARG="$arg" ;;
        --version)
            i=$((i + 1))
            VERSION="${args[$i]:-}"
            ;;
        --skip-build)
            SKIP_BUILD=1
            # optional following arg = prebuilt binary path. NEVER swallow a
            # target token (demo|live|sandbox) — `stage.sh --skip-build
            # sandbox --version v1` used to eat "sandbox" as BINARY_SRC and
            # silently default the target to demo (Batch C, council 🟢
            # suggestion taken). A leading '-' also ends the option value.
            nxt=$((i + 1))
            if [ $nxt -lt ${#args[@]} ]; then
                case "${args[$nxt]}" in
                    -*) ;;
                    "") ;;
                    demo|live|sandbox) ;;
                    *) BINARY_SRC="${args[$nxt]}"; i=$nxt ;;
                esac
            fi
            ;;
        --allow-stale-stage)
            # argv-only override: unlocks BOTH the tip-identity check AND
            # the artifact provenance check. Journaled on the install dir
            # by the verify helpers (one entry per reason token, with
            # operator_accepted=true). Mirrors --f2-verified-closed (argv-
            # only, refused at the gate, audited on accept).
            STAGE_FRESHNESS_OVERRIDE=1
            ;;
        -h|--help) sed -n '2,57p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "stage: unknown flag '$arg' — see --help" >&2; exit 78 ;;
    esac
    i=$((i + 1))
done

# shellcheck source=scripts/upgrade/lib.sh
. "$SCRIPT_DIR/lib.sh"

# D3: the executor script family (canonical list + the install/manifest/
# stamp-coverage primitives). Sourced so the payload copy, the manifest
# map/aggregate and the stamp-coverage gate all use the SAME family
# definition the installer CLI (--install) uses — one definition of "what
# ships and where it lands", no drift between the payload, the flat
# install and the layout pin test.
# shellcheck source=scripts/upgrade/executor_family.sh
. "$SCRIPT_DIR/executor_family.sh"

resolve_env "${TARGET_ARG:-${TARGET:-demo}}"
require_live_guard "$UP_TARGET"
require_demo_guard "$UP_TARGET" upgrade-stage
echo_env_triple

# ── VERSION discipline (ADR-009 D3) ─────────────────────────────────────────
if [ -z "$VERSION" ]; then
    _warn "explicit VERSION required — e.g. VERSION=v0.10.6 bash scripts/upgrade/stage.sh demo (no default, no auto pull)"
    exit 78
fi
case "$VERSION" in
    */*|.*|*" "*) _warn "invalid VERSION '$VERSION' (must be a plain version token)"; exit 78 ;;
esac

GIT_DESCRIBE="$(git -C "$REPO_ROOT" describe --tags --exact-match HEAD 2>/dev/null)" || GIT_DESCRIBE=""
if [ "$GIT_DESCRIBE" != "$VERSION" ]; then
    _warn "VERSION '$VERSION' does not match the exact tag at HEAD (git describe: '${GIT_DESCRIBE:-<untagged>}') — refusing (ADR-009 D3: stage what was built, no auto pull / no network fetch)"
    exit 78
fi

# ── Standing L2 AT STAGE: no `.ephemeral/` path may be TRACKED ───────────────
# The `.ephemeral/` mirror is IGNORED by construction (the anchored
# `/.ephemeral/` rule) — but an ignore rule NEITHER untracks nor prevents a
# later force-add (the `test-results/` trap: 40 tracked files despite
# `.gitignore:68`).  The mirror is regenerable evidence, not release
# payload: a TRACKED `.ephemeral/` path must never ship, so the stage
# REFUSES (exit 78 — the stage-time half of the standing L2 leg; the pytest
# half, `git ls-files -- .ephemeral` empty, runs on EVERY gate run).
# The check runs BEFORE the build: a tracked mirror is a repository defect,
# not a build artifact, and refusing early keeps the refusal cheap.
_ls_err="$(mktemp)"; _TRACKED_EPHEMERAL="$(git -C "$REPO_ROOT" ls-files -- .ephemeral 2>"$_ls_err")"
_ls_rc=$?
if [ "$_ls_rc" -ne 0 ]; then
    _warn "git ls-files failed (rc=$_ls_rc) while checking for tracked .ephemeral/ paths — refusing to stage (fail-closed)"
    exit 78
fi
_TRACKED_EPHEMERAL="$(printf '%s\n' "$_TRACKED_EPHEMERAL" | head -n 5)"
rm -f "$_ls_err"
if [ -n "$_TRACKED_EPHEMERAL" ]; then
    _warn "tracked .ephemeral/ path(s) present — refusing to stage (the mirror is ignored, never tracked; remove with: git rm --cached <path>)"
    printf '%s\n' "$_TRACKED_EPHEMERAL" >&2
    exit 78
fi

# ── Stage headroom gate (MECHANISM, not procedure — 2026-12-15 incident) ────
# On 2026-12-15 a release was staged at ~11.0 GiB free and nothing could
# refuse it: the 12 GiB disk gate existed only as lane procedure. This is
# the MECHANISM. ENTRY placement, deliberately EARLY:
#   * BEFORE the freshness guard below (whose --allow-stale-stage path
#     JOURNALS on the install dir) — a refusal here is side-effect free;
#   * BEFORE any build/frontend work, before the lock, before ANY mkdir and
#     before any journal write;
#   * after the tracked-.ephemeral leg above, which is read-only (its
#     refusal semantics are pinned by tests/unit/test_stage_ephemeral_tracked_leg.py).
# Measurement derives the fs from the stage/releases TARGET PATH (no
# hardcoded device); threshold default 12 GiB; overrides are documented on
# _stage_disk_headroom_gate in lib.sh. The measured avail is exported for
# the `staged` journal row (additive field root_avail_bytes).
_stage_disk_headroom_gate "$INSTALL_DIR/releases" || exit 78
export STAGE_ROOT_AVAIL_BYTES

# ── Stage freshness guard — L1: tip-identity (cn 0472b31f; 2026-10-04) ──────
# Computed ONCE here, after the VERSION discipline, so both the tip-identity
# check and the per-artifact provenance check see the same HEAD. The tip
# is `origin/latest` (or local `latest` fallback) — a non-tip staging tree
# either missed a merge (stale tip behind the tag) or is on a feature
# branch (intentional, but explicit override required for the v0.16.13
# payload case where the tag was placed BEFORE the merges that included
# the actual fixes). The check runs BEFORE the build, BEFORE the lock —
# a structural fail-closed that refuses on bad trees, not a soft warning.
HEAD_SHA="$(git -C "$REPO_ROOT" rev-parse HEAD 2>/dev/null || true)"
export HEAD_SHA STAGE_FRESHNESS_OVERRIDE
_verify_tip_identity

# ── Build (bare PyInstaller — deploy.sh:195-197 pattern) ────────────────────
BINARY="$REPO_ROOT/dist/ensemble-prod"
if [ "$SKIP_BUILD" = "0" ]; then
    NEED_BUILD=0
    if [ ! -x "$BINARY" ]; then
        NEED_BUILD=1
        _log "no binary at $BINARY — building"
    fi
    if [ "$NEED_BUILD" = "1" ]; then
        # M6 (commission v0.16.6 component 2, uv PATH hardening): `uv` is
        # NOT always on PATH — the executor session that prompted this
        # rider had no `~/.local/bin` on PATH, so `uv: command not found`
        # failed the build at stage.sh:131. Resolve via `command -v`
        # first, then fall back to the conventional pip user-install
        # location; HARD refuse (no silent degradation, no PATH mutation)
        # with remedy text if BOTH miss — the operator's session is the
        # right place to fix their PATH, never this script. WHY NOT
        # MUTATE PATH: a stage.sh PATH prepend would silently change the
        # operator's shell environment on exit (well-behaved scripts
        # don't write export-side-effects), and a shell-local export
        # would not survive the subshell `cd && rm -rf && uv run …` form
        # below.
        _uv_bin=""
        if command -v uv >/dev/null 2>&1; then
            _uv_bin="$(command -v uv)"
        elif [ -x "$HOME/.local/bin/uv" ]; then
            _uv_bin="$HOME/.local/bin/uv"
        else
            _warn "uv not found on PATH and no $HOME/.local/bin/uv — refusing to build (motivating failure: executor session PATH lacked ~/.local/bin → 'uv: command not found' at stage.sh:131 → build-failed exit 1). Remedies, in order:"
            _warn "  1) source your shell rc (bash: 'source ~/.bashrc'; zsh: 'source ~/.zshrc') — most installs put uv on PATH via ~/.local/bin"
            _warn "  2) install uv per https://docs.astral.sh/uv/ (curl -LsSf https://astral.sh/uv/install.sh | sh)"
            _warn "  3) invoke stage.sh from a session that already has uv on PATH (systemd user units, tmux server, etc.)"
            exit 78
        fi
        # DIVERGENCE AWARENESS (commission v0.16.6 c2 fix-back): when both
        # PATH-resolved `uv` AND $HOME/.local/bin/uv exist but resolve to
        # different binaries (different inodes / sizes / mtimes), surface
        # a non-blocking WARN. The PATH-resolved one wins (it was resolved
        # first), but the operator should know their session has two
        # installs. Skipped silently if only one resolves (the common case).
        if command -v uv >/dev/null 2>&1 && [ -x "$HOME/.local/bin/uv" ]; then
            _uv_path="$(command -v uv)"
            if [ "$_uv_path" != "$HOME/.local/bin/uv" ] \
                && ! cmp -s "$_uv_path" "$HOME/.local/bin/uv" 2>/dev/null; then
                _warn "uv DIVERGENCE: PATH=$_uv_path and \$HOME/.local/bin/uv resolve to DIFFERENT binaries (byte-different via cmp). Using PATH version; reconcile your install if this is unintentional."
            fi
        fi
        _log "PyInstaller build (bare, branch-safe — NEVER make build/pyinstaller: ensure-latest would yank the branch)"
        # _uv_bin is the absolute path resolved above — never rely on PATH
        # resolution at the subshell's exec time.
        if ! (cd "$REPO_ROOT" && rm -rf build/ && "$_uv_bin" run python -m PyInstaller ensemble.spec); then
            _warn "PyInstaller build FAILED"
            exit 1
        fi
        [ -x "$BINARY" ] || { _warn "build produced no $BINARY"; exit 78; }
        # Stage freshness guard — write provenance sidecar (cn 0472b31f; 2026-10-04).
        # The build JUST produced the binary, so we own its provenance. The
        # sidecar records HEAD + dirty + artifact_sha256 — a later stage from
        # a different tree (or a dirty tree) will refuse with stale-provenance
        # / dirty-build. git_dirty is the WORKING-TREE state at the moment of
        # the build, NOT at the moment of stage (which can be later); a build
        # on a clean tree stays clean for the lifetime of the binary.
        _provenance_write "$BINARY" "$HEAD_SHA" "$(_git_dirty_porcelain)" "pyinstaller:ensemble.spec" \
            || { _warn "provenance write FAILED for $BINARY — refusing to stage an unprovenanced build (cn 0472b31f trap family)"; exit 78; }
    else
        _log "using existing binary at $BINARY (pass --skip-build to force-bypass a rebuild check, or rm dist/)"
    fi
    BINARY_SRC="$BINARY"
else
    if [ -z "$BINARY_SRC" ]; then
        BINARY_SRC="$BINARY"
    fi
    if [ ! -f "$BINARY_SRC" ]; then
        _warn "--skip-build: binary '$BINARY_SRC' not found"
        exit 78
    fi
    _log "build skipped (--skip-build) — binary source: $BINARY_SRC"
fi

# ── Stage freshness guard — L2: verify binary provenance (cn 0472b31f) ──────
# The build path wrote provenance for the just-built binary (above). The
# --skip-build path and the "existing binary, no rebuild" path both
# require verification: the artifact's sidecar must match the current
# tree's HEAD + dirty state, and the artifact's sha256 must match the
# recorded one. Refusal tokens (provenance-missing / stale-provenance /
# dirty-build / provenance-hash-mismatch) are journaled on the install
# dir when STAGE_FRESHNESS_OVERRIDE=1; otherwise they exit 78.
_verify_artifact_provenance "$BINARY_SRC"

# ── Payload sources must exist ──────────────────────────────────────────────
for req in "$REPO_ROOT/agents" "$REPO_ROOT/config.yaml" "$REPO_ROOT/launcher.sh"; do
    if [ ! -e "$req" ]; then
        _warn "missing payload source: $req"
        exit 78
    fi
done
# plugins/ tree (tier-2 plugin subsystem) is a REQUIRED payload source.
# The plugin registry boot-scans $CWD/plugins/<name>/MANIFEST.yaml at
# daemon startup; an empty/absent plugins/ dir means the native lane
# ships with zero plugin-skill(s). The v0.18.0 live regression bit
# because stage.sh copied the agents/ + frontend/ payloads but omitted
# the plugins/ tree — the v0.17.2 MCP lane's 10 od tools were
# retired (slice ⑦) and the replacement native lane shipped empty
# (live boot: "Plugin registry boot-scan: 0 plugin(s) (none), 0
# plugin-skill(s)"). REFUSE to stage a release without the plugins/
# tree — same exit-78 family as the agents/+config.yaml+launcher.sh
# precondition above; a fresh-state promote on a repo with no
# plugins/ (a pre-plugin-subsystem release) is the only legit
# pass-through and that's a deliberate operator's-call to add later
# (the subsystem landed on latest via slice ② commit ea1242201).
if [ ! -d "$REPO_ROOT/plugins" ]; then
    _warn "missing payload source: $REPO_ROOT/plugins (plugin subsystem tree required for native lane — refusing to stage a release that would ship with an empty plugin registry; the v0.18.0 regression was caused by this exact omission)"
    exit 78
fi
# docs/guidelines/ tree (the agent guideline library) is a REQUIRED payload
# source. The runtime guideline reader resolves <exe-dir>/guidelines — the
# FLAT tree shipped at the release root — so a release whose docs/guidelines/
# cannot ship boots with zero guideline files and the guideline surface
# refuses wholesale at runtime. REFUSE to stage a release without the
# docs/guidelines/ source — same exit-78 family as the plugins/ guard above
# (the same regression class as v0.18.0: a payload source whose absence
# would otherwise stage a silently-empty tree).
if [ ! -d "$REPO_ROOT/docs/guidelines" ]; then
    _warn "missing payload source: $REPO_ROOT/docs/guidelines (guideline library required — refusing to stage a release that would ship with an empty guideline surface; the guideline reader resolves <exe-dir>/guidelines at runtime)"
    exit 78
fi
if [ ! -d "$REPO_ROOT/frontend/dist/frontend/browser" ]; then
    # FE absent → the operator must build it (unchanged from the pre-guard
    # behavior). The FE provenance sidecar is written by the FE build
    # wrapper scripts/upgrade/_build_frontend.sh (which runs the same
    # `npm run build` then stamps the sidecar); stage.sh itself never
    # builds the FE — it VERIFIES the sidecar the wrapper produced.
    _warn "no frontend build at frontend/dist/frontend/browser — run 'bash scripts/upgrade/_build_frontend.sh' (wraps 'npm run build' + stamps the provenance sidecar; refusing to stage a UI-less release)"
    exit 78
fi
# qa-app bundle (qna-angular-spa; D4=W + R-ASSET-PIN) is a REQUIRED payload
# source — same exit-78 family as the plugins/ + docs/guidelines/ guards
# above. The SPA shell is published at PUBLISH time (D5a) with its asset
# URLs baked absolute under /views/public/qa-app/, and the daemon's runtime
# discovery resolves <BASE_DIR>/frontend/dist/frontend/browser/qa-app/
# (daemon/api.py:183-188) — so a release staged WITHOUT the bundle ships a
# shell whose entry assets 404 at serve time. That is the v0.18.0 plugins/
# regression class (a payload source whose absence ships a silently-empty
# tree), not a cosmetic gap: REFUSE rather than stage a broken SPA.
# The guard keys on the qa-app output's OWN html plus the R-ASSET-PIN stable
# entry pair. Why all three: `deleteOutputPath` defaults true and the qa-app
# outputPath sits UNDER the frontend project's output tree (parent/child
# paths — NOT a shared outputPath), so a clean of the parent can delete the
# qa-app output with no other symptom; and under outputHashing:"all" the
# entry files are hashed, so the post-build stable-entry step (hashed entry
# JS/CSS → unhashed entry.js/entry.css, shell html rewritten to absolute
# URLs) is what makes a published shell survive a promote. The build gate
# fails when that step is absent; this is the stage-time half.
# NO second copy path and NO duplicate tree-hash leg (plan §6.3): the bundle
# rides the EXISTING FE copy block below (`cp -R .../browser`, which is
# recursive) and the EXISTING frontend_tree_sha256 / frontend_manifest
# integrity loop — a second hash over the same bytes would be duplicated
# machinery.
_QA_APP_DIR="$REPO_ROOT/frontend/dist/frontend/browser/qa-app"
for _qa_req in "$_QA_APP_DIR/index.html" "$_QA_APP_DIR/entry.js" "$_QA_APP_DIR/entry.css"; do
    if [ ! -f "$_qa_req" ]; then
        _warn "missing qa-app payload source: $_qa_req (the published SPA shell references /views/public/qa-app/ absolute asset URLs and the daemon resolves the bundle at <BASE_DIR>/frontend/dist/frontend/browser/qa-app/ — refusing to stage a release whose SPA bundle is absent or whose R-ASSET-PIN stable entry pair is incomplete; rebuild with 'bash scripts/upgrade/_build_frontend.sh', which runs 'ng build frontend && npm run build:qa-app' incl. the post-build stable-entry step)"
        exit 78
    fi
done
# Stage freshness guard — L2: verify FE provenance (same trap family; the
# 2026-10-02 catch was a 21-file v0.16.9-era FE under a v0.16.10 label).
# The FE provenance sidecar lives NEXT TO the file the verifier hashes:
# frontend/dist/frontend/browser/index.html.build-provenance.json (the
# sidecar is a SIBLING of its artifact per the _provenance_path convention
# — NOT a bare frontend/dist/.build-provenance.json). The wrapper
# _build_frontend.sh writes it; this block only VERIFIES it.
FE_DIST_DIR="$REPO_ROOT/frontend/dist"
if [ -d "$FE_DIST_DIR" ]; then
    # The verifier target is the FE entry point: index.html when present,
    # else the first file under browser/ (shape-tolerant). A sha256
    # mismatch on this file catches a stale FE build even when the
    # directory shape is unchanged.
    _FE_TARGET=""
    if [ -f "$FE_DIST_DIR/frontend/browser/index.html" ]; then
        _FE_TARGET="$FE_DIST_DIR/frontend/browser/index.html"
    elif [ -n "$(find "$FE_DIST_DIR/frontend/browser" -maxdepth 1 -type f 2>/dev/null | head -1)" ]; then
        _FE_TARGET="$(find "$FE_DIST_DIR/frontend/browser" -maxdepth 1 -type f 2>/dev/null | head -1)"
    fi
    if [ -n "$_FE_TARGET" ]; then
        _verify_artifact_provenance "$_FE_TARGET"
    fi
fi

# ── Schema generation facts (manifest informational fields) ────────────────
KNOWN_SCHEMA_GEN="$(ls "$REPO_ROOT/daemon/migrations/versions" 2>/dev/null | sort | tail -1)"
[ -n "$KNOWN_SCHEMA_GEN" ] || KNOWN_SCHEMA_GEN="unknown"
if grep -liE 'DROP[[:space:]]+TABLE|DROP[[:space:]]+COLUMN' \
     "$REPO_ROOT"/daemon/migrations/versions/*.sql >/dev/null 2>&1; then
    CONTAINS_CONTRACT_PHASE=true
else
    CONTAINS_CONTRACT_PHASE=false
fi
# stage.sh:172-180 REPLACED — D-FA4.5 v0.15.3 supersession.
# GNU-debt sites OUT OF SCOPE (fence): lib.sh:84-89 _iso_to_epoch (BSD-only),
# lib.sh:706-712 cooldown arm (BSD date -v order), lib.sh:1238-1295 retention
# eviction (BSD stat -f). Fix family = uname dispatch; backlog, NOT this mission.
ROLLBACK_SAFE_SRC="unset"
ROLLBACK_SAFE="${ENSEMBLE_ROLLBACK_SAFE:-}"
case "$ROLLBACK_SAFE" in
    1|true)  ROLLBACK_SAFE=true ; ROLLBACK_SAFE_SRC="explicit=true" ;;
    0|false) ROLLBACK_SAFE=false; ROLLBACK_SAFE_SRC="explicit=false" ;;
    "")
        # unset: the full-history destructive-DDL grep (stage.sh:163-171) is
        # INFORMATIONAL — it is not delta-scoped and fires on DDL applied
        # before the previous release tag too. When it matches AND the
        # operator has not affirmed safety, refuse (D-FA4.5 supersession;
        # the silent-false path bit v0.14.2 on 2026-09-25 and v0.15.1 on
        # 2026-09-26). Override legitimacy: only set ENSEMBLE_ROLLBACK_SAFE=1
        # when the migration delta between the previous release tag and
        # $VERSION is EMPTY (no schema drift introduced by $VERSION itself).
        if [ "$CONTAINS_CONTRACT_PHASE" = "true" ]; then
            _warn "destructive DDL detected in daemon/migrations/versions (DROP TABLE|DROP COLUMN match) — refusing to derive rollback_safe silently (v0.15.3 D-FA4.5 supersession; the silent-false path bit v0.14.2 on 2026-09-25 and v0.15.1 on 2026-09-26). Re-run with an EXPLICIT choice:" \
                  "  ENSEMBLE_ROLLBACK_SAFE=1   ... ONLY if the migration delta between the previous release tag and $VERSION is EMPTY (no schema drift introduced by $VERSION — the destructive DDL was already applied before $VERSION)" \
                  "  ENSEMBLE_ROLLBACK_SAFE=0   ... otherwise (the delta is real and $VERSION genuinely cannot roll back)" \
                  "See ADR-035 in .agents/shared/planning/self-restart-upgrade-phase2/decisions.md and runbook docs/runbooks/upgrade-drills.md §2."
            exit 78
        else
            ROLLBACK_SAFE=true
            ROLLBACK_SAFE_SRC="default=true"
            _log "rollback_safe defaulted to true (no destructive DDL detected in migration history; no ENSEMBLE_ROLLBACK_SAFE override needed)"
        fi
        ;;
esac

# binary_version: the string the RUNNING daemon self-reports on /livez —
# daemon/api.py serves `from daemon import __version__` (daemon/__init__.py),
# and the manifest's binary_version is what gate_version compares that
# self-report against (D2). DERIVATION: the tag with the leading "v"
# stripped (tag v0.10.6 → "0.10.6") — i.e. the release flow RELIES on the
# tag matching daemon/__init__.py __version__; if they drift, the gate
# fails closed at promote (version-verify mismatch) even though the binary
# is fine. ENSEMBLE_BINARY_VERSION overrides for odd cases (stubs, drills).
BINARY_VERSION="${ENSEMBLE_BINARY_VERSION:-${VERSION#v}}"

# ── Lock (D5: stage mutates releases/ — serialize with promote/rollback) ────
if ! lock_acquire; then
    exit 78   # pipeline-busy already logged (structured, not an error)
fi
# WHY HERE: the freshness gates (and the --allow-stale-stage override rows
# they journal) run BEFORE this lock is acquired, and the live install's
# journal fence (journal_splice.py) refuses a write there unless the
# pipeline lock is held — so the pre-lock override append was REFUSED and
# the audit row was LOST (the v0.33.20 stage journaled ZERO
# stage_freshness_override rows; the override survived only as a stage-log
# WARN). The helper QUEUED the row; flush it NOW, while the lock is held.
# The fence itself is NOT relaxed — only the WRITE moves.
_stage_freshness_journal_override_flush
# Signal trap discipline (component 2 of r-20260928-005506-f82e): see
# lib.sh _trap_install_signal_handlers. Installs TERM/HUP/INT handlers
# that journal halt + release the lock; EXIT trap is swapped to the
# safe variant to avoid double-release. Stage holds this lock through
# LONG assembly phases (tree copies + sha256 walks can exceed
# LOCK_STALE_S=300s on big trees) — heartbeat at every phase boundary
# so a concurrent promote/sweep never stale-breaks the lock of a LIVE
# owner (review m3; promote/rollback heartbeat the same way)
_trap_install_signal_handlers "stage:lock"
lock_heartbeat

# ── Install dir (demo/sandbox created on demand; live must pre-exist) ───────
if [ ! -d "$INSTALL_DIR" ]; then
    if [ "$UP_TARGET" = "live" ]; then
        _warn "live install dir $INSTALL_DIR does not exist — stage does not bootstrap live (USER-GATED migration, P2.3)"
        exit 78
    fi
    mkdir -p "$INSTALL_DIR" || { _warn "cannot create $INSTALL_DIR"; exit 1; }
fi
mkdir -p "$INSTALL_DIR/releases"

# ── the stage's python interpreter (ONE resolution, TWO consumers) ──────────
# The interpreter every DERIVED payload artifact is produced with: the D-2
# config-compat CONTRACT (minted below, after the payload assembly) and the
# tool-usage-artifacts/ payload generator (the sibling payload site below).
#
# The RESOLUTION lives HERE (before the payload assembly) because the
# tool-usage-artifacts/ payload is DERIVED at stage time and needs the SAME
# interpreter (A4: NEVER a hardcoded `python3` — the venv interpreter is the
# one the rest of the stage machinery uses, and a hardcoded python3 would run
# the generator under a DIFFERENT interpreter than the rest of the stage, and
# could fail outright on a host whose python3 lacks the generator's
# dependencies).
_stage_cc_py=""
if [ -x "$REPO_ROOT/.venv/bin/python" ]; then
    _stage_cc_py="$REPO_ROOT/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
    _stage_cc_py="python3"
fi

# ── tool-usage-artifacts/ payload (the tool-usage digest's READ side) ──────
#
# The digest's read side ships as a PAYLOAD beside the other release trees:
#   releases/<ver>/tool-usage-artifacts/allowlists.json    (schema-2 allow-lists)
#   releases/<ver>/tool-usage-artifacts/tool-weights.json   (weight artifact)
#
# The allow-lists are DERIVED at stage time from the tree being staged
# (F1 — never copied: a stale committed file can never reach a release);
# the weight artifact is copied VERBATIM (it is data, not derived). The
# payload dir carries ONLY those two files — no digests/, no scratch, no
# writable output (the digest's WRITE side lives under the install root's
# .agents/, a different subtree from the release payload).
#
# The four functions below are the WHOLE seam. They are delimited by
# explicit BEGIN/END markers so the hermetic stage-level suite
# (tests/test_tool_usage_artifacts_payload.sh) can exercise the SHIPPED
# LOGIC IN ISOLATION — the same bytes stage.sh runs, never a fork ("one
# walker, one source of truth", architecture-recommendation-digest-fix.md
# §8.5). The suite MUST NOT run the whole stage.sh (it assembles a release
# layout); it extracts this block and calls the same functions.
#
# >>> TOOL-USAGE-ARTIFACTS-BLOCK-BEGIN
# _stage_tool_usage_artifacts_generate <repo_root> <stage_tmp> <python>
#   Build the payload tree. DERIVES allowlists.json from <repo_root>/agents
#   (the tree being staged) and copies tool-weights.json verbatim.
#   Returns 0 on success, 78 for a REFUSAL (a payload that cannot be
#   derived must never ship half-built), 1 for an I/O failure.
_stage_tool_usage_artifacts_generate() {
    local repo_root="$1" stage_tmp="$2" py="$3"
    local payload_dir="$stage_tmp/tool-usage-artifacts"
    local src_dir="$repo_root/.agents/shared/planning/tool-usage-metrics-p1"
    local generator="$repo_root/scripts/gen_tool_usage_allowlists.py"
    local weights="$src_dir/tool-weights.json"
    local committed="$src_dir/allowlists.json"
    if [ ! -f "$generator" ]; then
        if [ -f "$committed" ]; then
            _warn "tool-usage-artifacts: the generator is missing ($generator) but the committed dev-mode artifact is present ($committed) — refusing to stage (the shipped allow-lists are DERIVED; a tree that ships the committed artifact must ship a derived payload, and this tree cannot produce one)"
            return 78
        fi
        # This tree carries NO tool-usage lane at all (no producer, no
        # committed artifact): there is nothing to derive and nothing to
        # ship. The payload dir is staged EMPTY so the manifest map, the tree
        # aggregate and the re-hash leg keep ONE uniform shape across every
        # tree. NOT silent — the stage says so.
        _warn "tool-usage-artifacts: no generator ($generator) and no committed dev-mode artifact — this tree carries NO tool-usage lane, so NO payload is staged (the digest's read side is a feature of the trees that HAVE the lane)"
        mkdir -p "$payload_dir" || { _warn "tool-usage-artifacts: cannot create $payload_dir"; return 1; }
        return 0
    fi
    if [ -z "$py" ]; then
        _warn "tool-usage-artifacts: no python interpreter available — refusing to stage (the allow-lists are GENERATED at stage time, never copied; a payload without them is a half-built payload and the digest's allow-list dimension would silently degrade)"
        return 78
    fi
    if [ ! -f "$weights" ]; then
        _warn "tool-usage-artifacts: weight artifact missing ($weights) — refusing to stage"
        return 78
    fi
    mkdir -p "$payload_dir" || { _warn "tool-usage-artifacts: cannot create $payload_dir"; return 1; }
    cp "$weights" "$payload_dir/tool-weights.json" || { _warn "tool-usage-artifacts: cannot copy the weight artifact into $payload_dir"; return 1; }
    if ! "$py" "$generator" --agents-dir "$repo_root/agents" --out "$payload_dir/allowlists.json"; then
        _warn "tool-usage-artifacts: allow-list GENERATION FAILED — refusing to stage (the shipped artifact is derived from the tree being staged; shipping a stale copy is not an option)"
        return 78
    fi
    _log "tool-usage-artifacts: payload staged at $payload_dir (allowlists.json derived from $repo_root/agents; tool-weights.json copied verbatim)"
    return 0
}

# _stage_tool_usage_artifacts_drift_report <repo_root> <python>
#   F3 — the stage-time regeneration is compared against the COMMITTED
#   dev-mode artifact. A mismatch is REPORTED (warn + journaled event),
#   NEVER a stage refusal: the committed file is the dev-mode READ source
#   (its enforcement is the CI freshness test, F6), while the shipped
#   payload is regenerated from the tree being staged and is therefore
#   correct by construction. Refusing here would re-arm the "one unrelated
#   lane's meta.json edit blocks the next release" failure class.
#   The comparison is the generator's OWN --verify (the SEPARATED
#   semantic-payload/provenance comparison) — NEVER a whole-file byte
#   compare: a committed artifact can never equal the regeneration of the
#   tree that carries it, so a byte compare would be RED from the first
#   commit onward.
_stage_tool_usage_artifacts_drift_report() {
    local repo_root="$1" py="$2"
    local generator="$repo_root/scripts/gen_tool_usage_allowlists.py"
    local committed="$repo_root/.agents/shared/planning/tool-usage-metrics-p1/allowlists.json"
    local out rc summary
    if [ -z "$py" ] || [ ! -f "$generator" ]; then
        _log "tool-usage-artifacts drift report: skipped (no interpreter or no generator) — non-fatal"
        return 0
    fi
    if [ ! -f "$committed" ]; then
        _warn "tool-usage-artifacts drift report: committed dev-mode artifact absent ($committed) — informational only, staging continues (the committed artifact is the dev-mode read source; its enforcement is the CI freshness test)"
        return 0
    fi
    out="$("$py" "$generator" --agents-dir "$repo_root/agents" --out "$committed" --verify 2>&1)"
    rc=$?
    summary="$(printf '%s\n' "$out" | head -1)"
    if [ "$rc" -ne 0 ]; then
        _warn "tool-usage-artifacts DRIFT between the committed dev-mode artifact and the stage-time regeneration (informational — the shipped payload is regenerated from the tree being staged, so it is correct by construction; staging continues): $summary"
        if command -v journal_history_append >/dev/null 2>&1; then
            journal_init >/dev/null 2>&1 || true
            journal_history_append warn "tool-usage-artifacts drift at stage: committed dev-mode artifact differs from the stage-time regeneration: $summary" \
                || _warn "tool-usage-artifacts drift report: journal append failed (non-fatal)"
        fi
    else
        _log "tool-usage-artifacts: committed dev-mode artifact matches the stage-time regeneration ($summary)"
    fi
    return 0
}

# _stage_tool_usage_artifacts_rehash <stage_tmp> <expected_tree_sha256>
#   The stage-local fail-closed re-hash leg — the guidelines/ precedent:
#   lib.sh's integrity_verify loop covers agents+frontend ONLY, so WITHOUT
#   this leg the tool-usage-artifacts/ tree would be verified NOWHERE. The
#   aggregate hash is the tree's identity; a mismatch means the copy
#   glitched (rsync truncation, ENOSPC mid-write) and must abort BEFORE
#   the rename-aside swap. Returns 0 on match, 1 on mismatch.
_stage_tool_usage_artifacts_rehash() {
    local stage_tmp="$1" want="$2"
    local got_lines got_tree
    got_lines="$(_tree_manifest "$stage_tmp/tool-usage-artifacts" "")"
    got_tree="$(_tree_hash_of_lines "$got_lines")"
    if [ "$got_tree" != "$want" ]; then
        _warn "post-stage tool-usage-artifacts/ tree hash MISMATCH (want ${want:0:12}… got ${got_tree:0:12}…) — refusing to swap in a payload whose tool-usage-artifacts/ tree cannot be re-hashed to the manifest stamp (likely a copy glitch; the integrity check is local because lib.sh's integrity_verify doesn't cover tool-usage-artifacts/ — the same open escalation item as plugins/ and guidelines/)"
        return 1
    fi
    return 0
}
# _stage_tool_usage_artifacts_map <stage_tmp> <walk_lines>
#   The per-file map — the SAME flat {path:sha256,…} shape as the
#   agents/frontend/plugins/guidelines maps, with TREE-RELATIVE keys
#   ("allowlists.json", "tool-weights.json"), so it composes with lib.sh's
#   _manifest_map_lines verifier exactly like the other trees. It consumes the
#   ALREADY-computed walk lines (one walk per tree feeds BOTH the aggregate
#   hash and the per-file map — the second-walk shape is the 2026-10-28
#   stage-SIGTERM family). The fragment file lives INSIDE the stage tmp dir so
#   every existing `rm -rf "$STAGE_TMP"` failure path cleans it.
_stage_tool_usage_artifacts_map() {
    local stage_tmp="$1" lines="$2"
    local frag sha rel map
    frag="$stage_tmp/.map_frag.tool_usage_artifacts"
    : > "$frag" || return 1
    while IFS= read -r line; do
        [ -n "$line" ] || continue
        sha="${line%%  *}"; rel="${line#*  }"
        printf '"%s":"%s"\n' "$(_json_escape "$rel")" "$sha" >> "$frag"
    done <<EOF
$lines
EOF
    map="$(_stage_join_map "$frag")" || { rm -f "$frag"; return 1; }
    rm -f "$frag"
    printf '%s' "$map"
    return 0
}
# <<< TOOL-USAGE-ARTIFACTS-BLOCK-END

# ── Assemble into a temp dir, verify, then swap in (idempotent re-stage) ────
REL="$INSTALL_DIR/releases/$VERSION"
STAGE_TMP="$INSTALL_DIR/releases/.staging.$VERSION.$$"
rm -rf "$STAGE_TMP"
mkdir -p "$STAGE_TMP" || exit 1

_log "assembling release $VERSION → $STAGE_TMP"
cp "$BINARY_SRC" "$STAGE_TMP/ensemble-prod" || { rm -rf "$STAGE_TMP"; exit 1; }
chmod +x "$STAGE_TMP/ensemble-prod"
cp -R "$REPO_ROOT/agents" "$STAGE_TMP/agents" || { rm -rf "$STAGE_TMP"; exit 1; }
mkdir -p "$STAGE_TMP/frontend/dist/frontend"
cp -R "$REPO_ROOT/frontend/dist/frontend/browser" "$STAGE_TMP/frontend/dist/frontend/browser" || { rm -rf "$STAGE_TMP"; exit 1; }
# plugins/ tree — tier-2 plugin subsystem payload. Carried verbatim
# (each <name>/MANIFEST.yaml is the boot-scan source of truth; per-
# plugin dirs are reference resources). The aggregate lands in the
# manifest as `plugins_tree_sha256` and the per-file map as
# `plugins_manifest` so an integrity check can prove the staged
# tree matches what was on disk at stage time. Mirrors the
# agents/ + frontend/ copy pattern above.
cp -R "$REPO_ROOT/plugins" "$STAGE_TMP/plugins" || { rm -rf "$STAGE_TMP"; exit 1; }
# docs/guidelines/ tree — the agent guideline library. Carried verbatim as
# the FLAT guidelines/ tree at the release root (NOT docs/guidelines/):
# the runtime guideline reader resolves <exe-dir>/guidelines, so the
# payload layout mirrors how plugins/ rides at the root. The aggregate
# lands in the manifest as `guidelines_tree_sha256` and the per-file map
# as `guidelines_manifest`, with a stage-local re-hash leg below —
# lib.sh's integrity_verify loop does NOT cover this tree (same open
# escalation as plugins/; see that leg's comment). Mirrors the plugins/
# verbatim copy pattern above. .md-only content is safe under the
# _no_env_in_release whole-tree walk (no build artifacts in the tree).
cp -R "$REPO_ROOT/docs/guidelines" "$STAGE_TMP/guidelines" || { rm -rf "$STAGE_TMP"; exit 1; }
# tool-usage-artifacts/ tree — the tool-usage digest's READ side. Unlike the
# trees above it is NOT a verbatim copy: the allow-lists are DERIVED at stage
# time from the tree being staged (F1 — a stale committed file can never reach
# a release) and the weight artifact is copied verbatim. The aggregate lands
# in the manifest as `tool_usage_artifacts_tree_sha256` and the per-file map
# as `tool_usage_artifacts_manifest`, with a stage-local re-hash leg below —
# lib.sh's integrity_verify loop does NOT cover this tree (same open
# escalation as plugins/ and guidelines/; see that leg's comment). Mirrors the
# guidelines/ sibling pattern above; the payload carries ONLY the two JSON
# files (no digests/, no scratch, no writable output).
_stage_tool_usage_artifacts_generate "$REPO_ROOT" "$STAGE_TMP" "$_stage_cc_py"
_tua_gen_rc=$?
if [ "$_tua_gen_rc" -ne 0 ]; then
    rm -rf "$STAGE_TMP"
    exit "$_tua_gen_rc"
fi
# F3 — the stage-time regeneration vs the COMMITTED dev-mode artifact:
# REPORTED (warn + journaled event), NEVER a stage refusal. The committed
# file is the dev-mode read source and its enforcement is the CI freshness
# test; the shipped payload is regenerated from the tree being staged, so it
# is correct by construction. Refusing here would re-arm the "one unrelated
# lane's meta.json edit blocks the next release" failure class.
_stage_tool_usage_artifacts_drift_report "$REPO_ROOT" "$_stage_cc_py"
# G3 (review round 2): EXCLUDE the FE provenance sidecar from the release
# payload (it is web-servable: the front-end container serves every file
# under browser/). The sidecar is BUILD-TIME state, not a runtime
# artifact — shipping it would expose a per-deployment hash + git HEAD
# to any client that can fetch /assets/index.html.build-provenance.json.
# The verifier (in _verify_artifact_provenance) reads the sidecar from
# the SOURCE tree ($REPO_ROOT), not from the staged payload, so exclusion
# does not affect stage-time checks. The manifest per-file map is
# computed AFTER this rm and therefore does not include the sidecar →
# the sidecar is not part of the release's integrity contract either.
rm -f "$STAGE_TMP/frontend/dist/frontend/browser/index.html.build-provenance.json" || {
    _warn "stage: FAILED to remove the FE provenance sidecar from $STAGE_TMP/.../browser/ (FE sidecar would ship inside the web-servable payload and perturb the FE tree hash). Aborting stage to keep the release payload consistent with the verifier's expectations; the assemble-into-temp + rename-aside swap is atomic only as long as the assembly is clean."
    rm -rf "$STAGE_TMP"
    exit 1
}
cp "$REPO_ROOT/config.yaml" "$STAGE_TMP/config.yaml" || { rm -rf "$STAGE_TMP"; exit 1; }
cp "$REPO_ROOT/launcher.sh" "$STAGE_TMP/launcher.sh" || { rm -rf "$STAGE_TMP"; exit 1; }
chmod +x "$STAGE_TMP/launcher.sh"
# D3: the EXECUTOR SCRIPT FAMILY joins the payload. The install dir's
# scripts/ trees were out-of-band copies — NO packaging lane shipped them:
# the staged payload carried no scripts/ at all and `make install` shipped
# only scripts/watchdog-watcher.sh into <install_dir>/scripts/
# (Makefile:375-377). The promote stop step resolves its stop script as the
# SIBLING one level up of the calling script's dir (lib.sh
# stop_via_stop_script — the W4 single source of truth:
# <scripts_dir>/../stop-ensemble.sh; the old $(pwd)/scripts fallback is
# DELETED). A missing sibling aborts mid-stop ⇒ bash: No such file or
# directory ⇒ rc=127 ⇒ the promote aborts before the flip (the v0.29.16
# halt class). The family lands at PAYLOAD-RELATIVE paths
# (scripts/upgrade/* + scripts/stop-ensemble.sh + scripts/install-dir-guard.sh
# + scripts/maintenance/disk_sweep_fence.sh)
# so the sibling relation the stop step resolves holds INSIDE the payload
# as well as inside a flat install (docs/deployment.md:800 anticipates
# exactly releases/<ver>/scripts/upgrade/promote.sh).

# ── WORKING-TREE CENSUS GATE (build-time anti-drift) ────────────────────────
# WHY IT LIVES IN THE PAYLOAD BUILDER: the family list is a per-FILE
# enumeration (the one-transport ruling), so an undeclared file simply never
# ships — a silent omission that used to surface only weeks later as a
# mechanism that does not run. Censusing the WORKING TREE here, immediately
# BEFORE the payload is assembled, turns that omission into a BUILD failure:
# every regular file under scripts/upgrade/ (declared or its two explicit
# NON_SHIPPED siblings) and scripts/maintenance/ (STRICT — no allow-list)
# must be a declared family member, or staging REFUSES. The tree censused is
# explicitly the tree being staged ($REPO_ROOT). A declared member ABSENT
# from the tree is not this gate's concern — executor_family_install below
# is already fail-closed on that direction.
if ! executor_family_verify_working_tree_census "$REPO_ROOT"; then
    _warn "executor script family CENSUS FAILED — refusing to stage a payload whose working tree carries an UNDECLARED scripts/ file (the offending path(s) are listed above; declare each in executor_family_paths or remove it)"
    rm -rf "$STAGE_TMP"
    exit 1
fi

executor_family_install "$REPO_ROOT" "$STAGE_TMP" || {
    _warn "executor script family staging FAILED — refusing to stage a payload that carries no executor scripts (the v0.29.16 promote-halt class: the stop step would resolve no stop script)"
    rm -rf "$STAGE_TMP"
    exit 1
}

# The maintenance/ member (scripts/maintenance/disk_sweep_fence.sh) ships
# THROUGH THE FAMILY LIST: executor_family_install above already copied it
# to its payload-relative path (<payload>/scripts/maintenance/disk_sweep_fence.sh).
#
# ONE TRANSPORT, ONE LIST: the executor family ships through the LIST only -
# executor_family_install iterates executor_family_paths and copies each
# member to its payload-relative path. There is NO directory-shaped second
# transport: a directory copy is fail-OPEN (it ships every file under the
# directory, including files nobody declared or stamped), while the
# list-iterating transport is fail-CLOSED (an undeclared file simply does not
# ship, and a declared file that is missing aborts with the path named).
# scripts/maintenance/disk_sweep_fence.sh therefore travels in BOTH the
# staged payload AND the flat install - it is a declared family member, and
# the stamp covers it.
#
# RECORDED, NOT RE-VERIFIED: the maintenance/ member's integrity is RECORDED
# by the stage manifest (manifest.scripts_manifest per-file sha256 map +
# manifest.scripts_tree_sha256 aggregate), but it is NOT re-verified at
# promote - lib.sh's integrity_verify walks agents + frontend only. Adding
# scripts/ to integrity_verify would widen the promote's integrity gate,
# which is the Emperor's ceremony surface, and is outside this commission's
# scope.

# D-2 (ENSEMBLE-32 repair lane, E2E round 1): mint the config-compat
# CONTRACT into the staged daemon slice — the TARGET tree's real config
# model key-shape as JSON, consumed by the payload's
# config_compat_check.py at promote ENTRY (validating the install's
# config.yaml against the target BEFORE any stop/flip — the demo
# rollback crash-looped on a refreshed config with a deterministic
# pydantic extra_forbidden AFTER the flip). BEST-EFFORT at stage: a
# host without an importable pydantic/pydantic_settings mints nothing
# and this stage WARNS — the promote gate then REFUSES fail-closed on
# the absent contract (never warns-and-passes; D-2 mandate).
#
# The INTERPRETER is resolved ABOVE (with the payload assembly) — one
# resolution, two consumers: this contract and the tool-usage-artifacts/
# payload generator (A4: never a hardcoded `python3` at a call site).
if [ -z "$_stage_cc_py" ]; then
    _warn "config-compat contract NOT minted: no python interpreter found — the promote gate will REFUSE this payload at entry (fail-closed; D-2)"
else
    if "$_stage_cc_py" "$STAGE_TMP/daemon/plugin_subsystem/config_compat_contract.py" \
        --repo-root "$REPO_ROOT" \
        > "$STAGE_TMP/daemon/plugin_subsystem/config_compat_contract.json" 2> "$STAGE_TMP/.ens-cc-err.$$"; then
        _log "config-compat contract minted into the payload ($(wc -c < "$STAGE_TMP/daemon/plugin_subsystem/config_compat_contract.json") bytes) — promote entry will validate the install config against THIS release's model"
    else
        _warn "config-compat contract NOT minted (emit failed: $(head -c 200 "$STAGE_TMP/.ens-cc-err.$$" 2>/dev/null)) — the promote gate will REFUSE this payload at entry (fail-closed; D-2)"
    fi
    rm -f "$STAGE_TMP/.ens-cc-err.$$"
fi
lock_heartbeat   # payload copies done; checksum walks start (long phase)

# ADR-014/m6 invariant — NO .env of any kind inside a release dir (catches a
# stray repo-side .env before it can ever be staged).
if ! _no_env_in_release "$STAGE_TMP"; then
    rm -rf "$STAGE_TMP"
    exit 1
fi

# ── Manifest (ADR-004 M5 + D-FA4.4) ─────────────────────────────────────────
_log "computing manifest checksums (per-file sha256 + tree aggregates)"
BIN_SHA="$(_sha256 "$STAGE_TMP/ensemble-prod")"
LAUNCHER_SHA="$(_sha256 "$STAGE_TMP/launcher.sh")"
CONFIG_SHA="$(_sha256 "$STAGE_TMP/config.yaml")"
# one walk per tree feeds BOTH the aggregate hash and the per-file map.
# D1 (promote-preflight-hang): each walk is now BOUNDED (STAGE_TREE_BUDGET_S),
# heartbeats DURING the walk, and logs before/after -- an unbounded, unlogged
# early-phase walk is the shape that produced the 2026-10-28 stage SIGTERMs.
AGENTS_LINES="$(_stage_tree_walk agents "$STAGE_TMP/agents")" || { rm -rf "$STAGE_TMP"; exit 1; }
FRONTEND_LINES="$(_stage_tree_walk frontend "$STAGE_TMP/frontend")" || { rm -rf "$STAGE_TMP"; exit 1; }
PLUGINS_LINES="$(_stage_tree_walk plugins "$STAGE_TMP/plugins")" || { rm -rf "$STAGE_TMP"; exit 1; }
AGENTS_TREE="$(_tree_hash_of_lines "$AGENTS_LINES")"
FRONTEND_TREE="$(_tree_hash_of_lines "$FRONTEND_LINES")"
PLUGINS_TREE="$(_tree_hash_of_lines "$PLUGINS_LINES")"
# D3: the shipped executor family gets the SAME coverage as the other
# trees — a per-file sha256 map (manifest.scripts_manifest) + a tree
# aggregate (manifest.scripts_tree_sha256). The lines are BYTE-COMPATIBLE
# with lib.sh's _tree_manifest (same find|sort order, same shasum -a 256
# output, same two-space separator), so a lib.sh-side verifier computes the
# identical aggregate for the identical tree — the layout pin test pins that
# byte-compat.
# NOT small-and-fixed-size any more: the family walk is a WHOLE-TREE recursive
# walk over $STAGE_TMP/scripts (executor_family.sh's executor_family_manifest_lines
# - `find . -type f`), so it now also covers the maintenance/ member
# (scripts/maintenance/disk_sweep_fence.sh) that lands in the same tree. Unlike the
# agents/frontend/plugins walks above (_stage_tree_walk -> _run_bounded in
# lib.sh), THIS walk is NOT bounded by _run_bounded / STAGE_TREE_BUDGET_S - it
# is a KNOWN, RECORDED bound (this branch: scripts/maintenance/ holds one
# file, scripts/maintenance/disk_sweep_fence.sh), not a bounded one.
SCRIPTS_LINES="$(executor_family_manifest_lines "$STAGE_TMP/scripts")" || { rm -rf "$STAGE_TMP"; exit 1; }
SCRIPTS_TREE="$(executor_family_tree_hash "$SCRIPTS_LINES")"
# Fix #3 (ENSEMBLE-32): the family's daemon/ SLICE gets the same integrity
# contract as the scripts/ tree. The slice members live OUTSIDE scripts/ (the
# whole-tree walker above cannot see them), so the explicit per-path walker
# drives them: the payload's plugin-staleness predicate module
# (daemon/plugin_subsystem/promote_staleness.py) is what makes a
# RELEASE-STAGED promote able to run its own staleness gate (incident
# 2026-11-14 §3.3/§7 defect #3 — the v0.30.5/v0.30.9 release-staged promotes
# refused FAIL-CLOSED without it). The slice is small and fixed-size (a
# filtered projection of the canonical family list), so the unbounded-walk
# budget concern does not apply — same rationale as the executor family note
# above. rc discipline: manifest_lines_for fails CLOSED per path; its rc is
# checked per iteration (a pipeline would swallow the subshell exit — the
# silent-short-slice class).
_daemon_slice_frag="$STAGE_TMP/.map_frag.daemon_slice"
: > "$_daemon_slice_frag"
while IFS= read -r _slice_rel; do
    [ -n "$_slice_rel" ] || continue
    if ! executor_family_manifest_lines_for "$STAGE_TMP" "$_slice_rel" >> "$_daemon_slice_frag"; then
        rm -rf "$STAGE_TMP"
        exit 1
    fi
done < <(executor_family_daemon_slice_paths)
DAEMON_SLICE_LINES="$(sort -k2 "$_daemon_slice_frag")"
rm -f "$_daemon_slice_frag"
DAEMON_SLICE_TREE="$(executor_family_tree_hash "$DAEMON_SLICE_LINES")"
# guidelines/ tree — same one-walk-feeds-both shape as the other trees
# (the walk feeds BOTH the aggregate hash and the per-file map below).
# The tree is small and fixed-shape (a handful of .md files), so the
# plugins-tree unbounded-walk budget concern does not apply — same
# rationale as the executor family note above.
GUIDELINES_LINES="$(_stage_tree_walk guidelines "$STAGE_TMP/guidelines")" || { rm -rf "$STAGE_TMP"; exit 1; }
GUIDELINES_TREE="$(_tree_hash_of_lines "$GUIDELINES_LINES")"
# tool-usage-artifacts/ tree — same one-walk-feeds-both shape as the other
# trees (the walk feeds BOTH the aggregate hash and the per-file map below).
# The tree is small and fixed-shape (exactly two JSON files), so the
# plugins-tree unbounded-walk budget concern does not apply — same
# rationale as the executor family note above.
TOOL_USAGE_ARTIFACTS_LINES="$(_stage_tree_walk tool-usage-artifacts "$STAGE_TMP/tool-usage-artifacts")" || { rm -rf "$STAGE_TMP"; exit 1; }
TOOL_USAGE_ARTIFACTS_TREE="$(_tree_hash_of_lines "$TOOL_USAGE_ARTIFACTS_LINES")"

# ── per-file maps (linear streaming — 2026-10-07 O(n²) fix) ─────────────────
# The previous construct appended each entry to a growing bash string
# (map="$map, …") — quadratic copy cost per iteration, 140s measured on the
# real 4929-file plugins/ tree (the same anti-pattern lib.sh documents at
# :1597-1600 for its own JSON parser). Now: per-entry "\"path\":\"sha\""
# fragments stream to a temp file under $STAGE_TMP (linear), then
# _stage_join_map assembles the final map string with ONE python3 pass per
# tree. Byte-compat with the old output: the fragment loop keeps the same
# per-line parse (sha␠␠rel) and calls _json_escape verbatim, fragments land
# in _tree_manifest's pre-sorted order, the separator is the same ", ", and
# an empty tree produces an empty frag file → empty join → the same "{}"
# the manifest heredoc below renders. Frag files live INSIDE $STAGE_TMP so
# every existing `rm -rf "$STAGE_TMP"` failure path cleans them, and each
# is removed right after its join — before the manifest heredoc + the
# post-stage integrity phases ever see the tree root.
_stage_join_map() {
    python3 -c '
import sys
with open(sys.argv[1], "rb") as fh:
    frags = fh.read().split(b"\n")
if frags and frags[-1] == b"":
    frags.pop()
sys.stdout.buffer.write(b", ".join(frags))
' "$1"
}
_agents_frag="$STAGE_TMP/.map_frag.agents"
: > "$_agents_frag"
while IFS= read -r line; do
    [ -n "$line" ] || continue
    sha="${line%%  *}"; rel="${line#*  }"
    printf '"%s":"%s"\n' "$(_json_escape "$rel")" "$sha" >> "$_agents_frag"
done <<EOF
$AGENTS_LINES
EOF
agents_map="$(_stage_join_map "$_agents_frag")" || { rm -rf "$STAGE_TMP"; exit 1; }
rm -f "$_agents_frag"
_frontend_frag="$STAGE_TMP/.map_frag.frontend"
: > "$_frontend_frag"
while IFS= read -r line; do
    [ -n "$line" ] || continue
    sha="${line%%  *}"; rel="${line#*  }"
    printf '"%s":"%s"\n' "$(_json_escape "$rel")" "$sha" >> "$_frontend_frag"
done <<EOF
$FRONTEND_LINES
EOF
frontend_map="$(_stage_join_map "$_frontend_frag")" || { rm -rf "$STAGE_TMP"; exit 1; }
rm -f "$_frontend_frag"
# plugins/ per-file map — same shape as agents/frontend (flat
# {path:sha256,…}); the per-file map lets a verifier pinpoint
# any tampered/missing/extra file. Same linear streaming construct as
# the agents/frontend blocks above (the old growing-string loop was the
# plugins-tree wedge; see the map-block header for the byte-compat
# argument and the 2026-10-07 fix rationale).
_plugins_frag="$STAGE_TMP/.map_frag.plugins"
: > "$_plugins_frag"
while IFS= read -r line; do
    [ -n "$line" ] || continue
    sha="${line%%  *}"; rel="${line#*  }"
    printf '"%s":"%s"\n' "$(_json_escape "$rel")" "$sha" >> "$_plugins_frag"
done <<EOF
$PLUGINS_LINES
EOF
plugins_map="$(_stage_join_map "$_plugins_frag")" || { rm -rf "$STAGE_TMP"; exit 1; }
rm -f "$_plugins_frag"
# guidelines/ per-file map — same shape as the agents/frontend/plugins
# blocks above (flat {path:sha256,…}); the keys are TREE-relative
# ("README.md", "TEMPLATE.md", …), so the map composes with lib.sh's
# _manifest_map_lines verifier exactly like the other trees.
_guidelines_frag="$STAGE_TMP/.map_frag.guidelines"
: > "$_guidelines_frag"
while IFS= read -r line; do
    [ -n "$line" ] || continue
    sha="${line%%  *}"; rel="${line#*  }"
    printf '"%s":"%s"\n' "$(_json_escape "$rel")" "$sha" >> "$_guidelines_frag"
done <<EOF
$GUIDELINES_LINES
EOF
guidelines_map="$(_stage_join_map "$_guidelines_frag")" || { rm -rf "$STAGE_TMP"; exit 1; }
rm -f "$_guidelines_frag"
# tool-usage-artifacts/ per-file map — same shape as the agents/frontend/
# plugins/guidelines blocks above (flat {path:sha256,…}; the keys are
# TREE-relative, so the map composes with lib.sh's _manifest_map_lines
# verifier exactly like the other trees). The construction itself lives in
# the TOOL-USAGE-ARTIFACTS-BLOCK above (the same bytes the stage-level suite
# exercises — one implementation, no fork); it consumes the SAME walk lines
# as the aggregate above (one walk per tree feeds both).
tool_usage_artifacts_map="$(_stage_tool_usage_artifacts_map "$STAGE_TMP" "$TOOL_USAGE_ARTIFACTS_LINES")" || { rm -rf "$STAGE_TMP"; exit 1; }
# scripts/ per-file map — the shipped executor family, same shape as the
# agents/frontend/plugins blocks above (flat {path:sha256,…}; the keys are
# TREE-relative, i.e. "upgrade/promote.sh" + "stop-ensemble.sh", so the
# map composes with lib.sh's _manifest_map_lines verifier exactly like the
# other trees).
_scripts_frag="$STAGE_TMP/.map_frag.scripts"
: > "$_scripts_frag"
while IFS= read -r line; do
    [ -n "$line" ] || continue
    sha="${line%%  *}"; rel="${line#*  }"
    printf '"%s":"%s"\n' "$(_json_escape "$rel")" "$sha" >> "$_scripts_frag"
done <<EOF
$SCRIPTS_LINES
EOF
scripts_map="$(_stage_join_map "$_scripts_frag")" || { rm -rf "$STAGE_TMP"; exit 1; }
rm -f "$_scripts_frag"
# daemon/ slice per-file map — same shape as the other trees (flat
# {path:sha256,…}), but the keys are PAYLOAD-relative
# ("daemon/plugin_subsystem/promote_staleness.py") because the slice is
# addressed from the payload root, not from a tree subdir. Same linear
# streaming construct as the blocks above.
_daemon_slice_map_frag="$STAGE_TMP/.map_frag.daemon_slice_map"
: > "$_daemon_slice_map_frag"
while IFS= read -r line; do
    [ -n "$line" ] || continue
    sha="${line%%  *}"; rel="${line#*  }"
    printf '"%s":"%s"\n' "$(_json_escape "$rel")" "$sha" >> "$_daemon_slice_map_frag"
done <<EOF
$DAEMON_SLICE_LINES
EOF
daemon_slice_map="$(_stage_join_map "$_daemon_slice_map_frag")" || { rm -rf "$STAGE_TMP"; exit 1; }
rm -f "$_daemon_slice_map_frag"

# staged_at: REFRESHED on every stage (M6, commission v0.16.6 component 2).
# Pre-rider behavior preserved the original timestamp across idempotent
# re-stages, so the manifest was byte-identical — and tooling that
# sorts by `staged_at` (or surfaces "last re-stage was N days ago")
# could not tell the operator's restage event apart from a no-op.
# The motivating bug: 16:22:32Z survived a 17:50 re-stage, masking the
# restage event. Write the FRESH now-iso unconditionally (idempotency
# is preserved by the per-file checksums, which DO stay stable across
# identical re-stages — operators wanting identity compare can diff
# manifest.json checksums before/after; those ARE stable).
#
# EVICTION IDENTITY (lib.sh:2839-2853, retention): the key the retention
# sort uses is the `staged_at` EPOCH (manifest-stamped ISO converted via
# _iso_to_epoch; dir mtime fallback when the manifest is missing). NOT
# the checksums — checksums are wobble-prevention for IDENTITY (re-stage
# of the same payload stays at the same retention position because
# staged_at moves with the restage event, not because checksums are
# stable). The TWO roles do NOT conflict: checksums gate IDENTITY (you
# can trust the binary); staged_at EPOCH sorts the EVICTION list (oldest
# staged_at = first to evict).
STAGED_AT="$(_now_iso)"

# ── T6.15/AC15 (promote-preflight-hang phase 6): release-time SET-AND-VALIDATE
# of PIPELINE_SCRIPTS_FLOOR_COMMIT — the daemon-side arm-time guard compares a
# pinned scripts dir's HEAD against this floor by git ancestry (D6-10/Q1).
# A wrong shipped value converts the lane's failure mode from "stale scripts
# run" into "NO arm can ever succeed" with nothing able to detect it — so the
# value must be provably correct at BUILD time, never hand-copied:
#   SET       — the release bump (the merge commit that introduces the
#               ceremony-relevant scripts/upgrade semantics) writes the
#               constant in daemon/tools/upgrade_tools.py, at the SAME cadence
#               as the PIPELINE_SCRIPTS_REV stamp in lib.sh (D6-8 — the two
#               travel together; this step refuses to ship an unset floor);
#   VALIDATE  — the value must resolve AND be an ANCESTOR of the built tree
#               (git merge-base --is-ancestor <floor> HEAD): the floor names a
#               commit the release itself contains, so a daemon built from
#               this tree can never demand a fix commit its own history lacks.
# The manifest carries the same value (daemon constant == manifest, AC15) so
# a staged artifact is self-describing about the floor it will enforce.
FLOOR_SRC="$REPO_ROOT/daemon/tools/upgrade_tools.py"
FLOOR_COMMIT="$(sed -n 's/^PIPELINE_SCRIPTS_FLOOR_COMMIT = "\([0-9a-f][0-9a-f]\{6,39\}\)"$/\1/p' "$FLOOR_SRC" 2>/dev/null || true)"
if ! FLOOR_REFUSAL="$(_pipeline_scripts_floor_verdict "$FLOOR_COMMIT" "$REPO_ROOT")"; then
    _warn "REFUSING TO STAGE: ${FLOOR_REFUSAL}"
    rm -rf "$STAGE_TMP"
    exit 78
fi
_log "floor validated: PIPELINE_SCRIPTS_FLOOR_COMMIT=$FLOOR_COMMIT is an ancestor of the built tree (T6.15)"

# ── W-2 (verifier 2026-10-30): the STAMP half of the same gate ──────────────
# The floor above is the DAEMON-side input (ancestry). The lib.sh stamp is the
# OTHER provenance channel: on a NON-GIT pinned dir the stamp IS the whole
# provenance (Q2/D6-11), so a meaningless value (the pre-release placeholder
# `unreleased-<lane>`, which the daemon's `_STAMP_RE` happily parses) would
# ARM with nothing able to detect it. The release bump sets the real value
# (D-F7/D6-8); this gate refuses to ship anything else. Three conditions, all
# mechanical:
#   1. the stamp is a 40-hex commit sha (a placeholder is NOT);
#   2. the sha RESOLVES in this tree (git cat-file -e <rev>^{commit});
#   3. when the floor is set it IS the floor commit — D6-8's "the two travel
#      together": the stamp names the same merge commit the daemon demands.
STAMP_SRC="$REPO_ROOT/scripts/upgrade/lib.sh"
STAMP_REV="$(sed -n 's/^PIPELINE_SCRIPTS_REV="\{0,1\}\([0-9A-Za-z._/-]*\)"\{0,1\}[[:space:]]*$/\1/p' "$STAMP_SRC" 2>/dev/null | head -1 || true)"
if ! STAMP_REFUSAL="$(_pipeline_scripts_stamp_verdict "$STAMP_REV" "$FLOOR_COMMIT" "$REPO_ROOT")"; then
    _warn "REFUSING TO STAGE: ${STAMP_REFUSAL}"
    rm -rf "$STAGE_TMP"
    exit 78
fi
_log "stamp validated: PIPELINE_SCRIPTS_REV=$STAMP_REV is a resolvable commit sha == the floor (W-2/T6.4/D6-8)"

# ── D3: the stamp must COVER the SHIPPED set (truthfulness) ─────────────────
# PIPELINE_SCRIPTS_REV is the commit the shipped scripts claim to contain
# (D6-8/D6-10/D6-11 — on a NON-GIT pinned dir the stamp IS the whole
# provenance: the arm-time guard reads it out of <scripts_dir>/lib.sh and
# arms on it). The payload now ships MORE than the scripts/upgrade subtree
# — the stop-script sibling and the install-dir guard travel with it — so
# the stamp's scope must cover the WHOLE shipped set: a family member that
# did not exist at the stamped commit makes the stamp a LIE about what it
# vouches for (the operator would read "commit X" for a set X never
# contained). Fail-closed, same class as the floor/stamp gates above.
# REMEDY: the release obligation that already exists — re-pin
# PIPELINE_SCRIPTS_REV (scripts/upgrade/lib.sh) AND
# PIPELINE_SCRIPTS_FLOOR_COMMIT (daemon/tools/upgrade_tools.py) to a merge
# commit that contains the shipped family (D6-8: the two travel together).
_scripts_coverage_missing="$(executor_family_verify_stamp_coverage "$REPO_ROOT" "$STAMP_REV")"
if [ -n "$_scripts_coverage_missing" ]; then
    _warn "REFUSING TO STAGE: PIPELINE_SCRIPTS_REV=$STAMP_REV does not COVER the shipped executor family. Not present at the stamped commit:"
    printf '%s\n' "$_scripts_coverage_missing" | while IFS= read -r p; do
        [ -n "$p" ] || continue
        _warn "  $p"
    done
    _warn "  the stamp is the commit the shipped scripts claim to contain — re-pin PIPELINE_SCRIPTS_REV (scripts/upgrade/lib.sh) AND PIPELINE_SCRIPTS_FLOOR_COMMIT (daemon/tools/upgrade_tools.py) to a merge commit that contains the WHOLE shipped family (D6-8: the two travel together), then re-stage. The stamp is NOT hand-editable to a non-commit value: the arm-time guard parses it as a commit sha and the W-2 gate above requires it to equal the floor."
    rm -rf "$STAGE_TMP"
    exit 78
fi
_log "stamp coverage validated: PIPELINE_SCRIPTS_REV=$STAMP_REV contains every shipped executor-family path"

# ── D4 (self-service-promote Wave 5, §2.6): source_commit + the STAGE-TIME
# scripts-pin advance — the WRITER half of the pin self-advance (the arm-time
# READER is daemon/tools/upgrade_tools.py scripts_pin_self_advance). The
# guarded advance itself lives in executor_family.sh (sourceable + pinned);
# this block owns the manifest fields, the journal rows and the fail-closed
# refusal (a configured pin that cannot be advanced refuses the stage — the
# arm would refuse pre-nonce anyway; a host with NO pin configured skips and
# records scripts_pin_commit = source_commit as the release lane's intent).
# The scripts-pin ownership TRANSFER (operator-owned → release-lane-written)
# is JOURNALED here (stage-scripts-advance rows + manifest.scripts_pin_commit)
# and auditable via reflog.
SOURCE_COMMIT="$(git -C "$REPO_ROOT" rev-parse HEAD 2>/dev/null || true)"
if ! printf '%s' "$SOURCE_COMMIT" | grep -Eq '^[0-9a-f]{40}$'; then
    _warn "REFUSING TO STAGE: the staging tree has no resolvable HEAD commit — manifest.source_commit (D4/AC-D4-5) names the release's own source; a non-git staging tree cannot make that claim"
    rm -rf "$STAGE_TMP"
    exit 78
fi

_stage_scripts_pin_journal() { # best-effort row (journal may not exist yet pre-swap)
    [ -d "${INSTALL_DIR:-}" ] && journal_init >/dev/null 2>&1 || true
    journal_history_append "$1" "$2" >/dev/null 2>&1 \
        || _warn "$1 journal append failed (best-effort)"
}

PIN_SCRIPTS_DIR="$(scripts_pin_from_env "${INSTALL_DIR:-}")"
if [ -n "$PIN_SCRIPTS_DIR" ] && [ -d "$PIN_SCRIPTS_DIR" ]; then
    if _adv_out="$(stage_scripts_pin_advance "$PIN_SCRIPTS_DIR" "$SOURCE_COMMIT" "$FLOOR_COMMIT" "$REPO_ROOT")"; then
        SCRIPTS_PIN_COMMIT="$SOURCE_COMMIT"
        _stage_scripts_pin_journal stage-scripts-advance "stage advanced the scripts pin: $_adv_out floor=$FLOOR_COMMIT coverage=empty(17 paths) scripts_pin=$(cd "$PIN_SCRIPTS_DIR/../.." && pwd -P) ownership=release-lane-written (version=$VERSION)"
        _log "scripts pin advanced: $_adv_out ($PIN_SCRIPTS_DIR)"
    else
        _warn "REFUSING TO STAGE: scripts-pin advance impossible — $_adv_out"
        rm -rf "$STAGE_TMP"
        exit 78
    fi
else
    # No pin dir configured (dev lanes): record the intent; the arm-time
    # reader advances whatever pin the daemon resolves at arm time.
    SCRIPTS_PIN_COMMIT="$SOURCE_COMMIT"
    if [ -n "$PIN_SCRIPTS_DIR" ]; then
        _warn "configured scripts pin '$PIN_SCRIPTS_DIR' is not a directory — recording scripts_pin_commit=source_commit only"
    fi
    _stage_scripts_pin_journal stage-scripts-advance "stage recorded scripts_pin_commit=$SOURCE_COMMIT (intent; no pin dir configured at stage time; version=$VERSION)"
fi

# ── Stage provenance receipt (durable) ──────────────────────────────────────
# Capture BOTH build-provenance sidecars into a durable receipt in the
# manifest, so a release's provenance survives loss of its stage tree
# (the v0.32.56 loss class). Read from the SOURCE tree (never the staged
# payload). Values are COPIED VERBATIM from the sidecars; no fabrication,
# re-stamp, refresh or defaulting. A missing / unreadable / malformed
# sidecar (any required key absent) REFUSES the stage (exit 78) BEFORE
# the payload is swapped in — never a half receipt, never empty values.
BE_PROV_ARTIFACT="$BINARY_SRC"
# NOTE (receipt capture): the receipt captures the sidecar of
# frontend/dist/frontend/browser/index.html specifically. stage.sh's FE
# VERIFIER (above, _verify_artifact_provenance "$_FE_TARGET") falls back
# to the FIRST file under browser/ when index.html is absent. The two
# only DIVERGE in that fallback case, and the divergence is safe: the FE
# build wrapper scripts/upgrade/_build_frontend.sh REFUSES to write a
# sidecar for a build that produced no browser/index.html, so the
# fallback branch is unreachable in a sanctioned build. Do NOT "fix" this
# by generalising the receipt to the verifier's target — the receipt's
# contract is pinned to index.html.build-provenance.json.
FE_PROV_ARTIFACT="$REPO_ROOT/frontend/dist/frontend/browser/index.html"
BE_PROV_SIDECAR="$(_provenance_path "$BE_PROV_ARTIFACT")"
FE_PROV_SIDECAR="$(_provenance_path "$FE_PROV_ARTIFACT")"

# BE sidecar
_be_pr_tmp="$(mktemp -t ens-prov-read.XXXXXX)"
if _provenance_read "$BE_PROV_ARTIFACT" > "$_be_pr_tmp" 2>/dev/null; then
    _be_pr_status="ok"
    _be_pr_json="$(cat "$_be_pr_tmp")"
else
    _be_pr_status="$_PROVENANCE_READ_STATUS"
    _be_pr_json=""
fi
rm -f "$_be_pr_tmp"
case "$_be_pr_status" in
    absent)
        _warn "stage: missing build-provenance sidecar for BE: $BE_PROV_SIDECAR"
        rm -rf "$STAGE_TMP"; exit 78 ;;
    unreadable)
        _warn "stage: unreadable build-provenance sidecar for BE: $BE_PROV_SIDECAR"
        rm -rf "$STAGE_TMP"; exit 78 ;;
    malformed)
        _warn "stage: malformed build-provenance sidecar for BE: $BE_PROV_SIDECAR ()"
        rm -rf "$STAGE_TMP"; exit 78 ;;
esac
BE_GIT_HEAD="$(_json_field_quoted "$_be_pr_json" '"git_head":' 2>/dev/null)" || BE_GIT_HEAD=""
BE_GIT_DIRTY="$(_json_field_quoted "$_be_pr_json" '"git_dirty":' 2>/dev/null)" || BE_GIT_DIRTY=""
BE_ARTIFACT_SHA256="$(_json_field_quoted "$_be_pr_json" '"artifact_sha256":' 2>/dev/null)" || BE_ARTIFACT_SHA256=""
BE_BUILD_AT="$(_json_field_quoted "$_be_pr_json" '"build_at":' 2>/dev/null)" || BE_BUILD_AT=""
BE_BUILD_TOOL="$(_json_field_quoted "$_be_pr_json" '"build_tool":' 2>/dev/null)" || BE_BUILD_TOOL=""
BE_ARTIFACT_PATH="$(_json_field_quoted "$_be_pr_json" '"artifact_path":' 2>/dev/null)" || BE_ARTIFACT_PATH=""
if [ -z "$BE_GIT_HEAD" ] || [ -z "$BE_ARTIFACT_SHA256" ] || [ -z "$BE_BUILD_AT" ] || [ -z "$BE_BUILD_TOOL" ] || [ -z "$BE_ARTIFACT_PATH" ]; then
    _warn "stage: malformed build-provenance sidecar for BE: $BE_PROV_SIDECAR (missing required key)"
    rm -rf "$STAGE_TMP"; exit 78
fi
case "$BE_GIT_DIRTY" in true|false) ;; *)
    _warn "stage: malformed build-provenance sidecar for BE: $BE_PROV_SIDECAR (git_dirty not a boolean)"
    rm -rf "$STAGE_TMP"; exit 78 ;;
esac

# FE sidecar
_fe_pr_tmp="$(mktemp -t ens-prov-read.XXXXXX)"
if _provenance_read "$FE_PROV_ARTIFACT" > "$_fe_pr_tmp" 2>/dev/null; then
    _fe_pr_status="ok"
    _fe_pr_json="$(cat "$_fe_pr_tmp")"
else
    _fe_pr_status="$_PROVENANCE_READ_STATUS"
    _fe_pr_json=""
fi
rm -f "$_fe_pr_tmp"
case "$_fe_pr_status" in
    absent)
        _warn "stage: missing build-provenance sidecar for FE: $FE_PROV_SIDECAR"
        rm -rf "$STAGE_TMP"; exit 78 ;;
    unreadable)
        _warn "stage: unreadable build-provenance sidecar for FE: $FE_PROV_SIDECAR"
        rm -rf "$STAGE_TMP"; exit 78 ;;
    malformed)
        _warn "stage: malformed build-provenance sidecar for FE: $FE_PROV_SIDECAR ()"
        rm -rf "$STAGE_TMP"; exit 78 ;;
esac
FE_GIT_HEAD="$(_json_field_quoted "$_fe_pr_json" '"git_head":' 2>/dev/null)" || FE_GIT_HEAD=""
FE_GIT_DIRTY="$(_json_field_quoted "$_fe_pr_json" '"git_dirty":' 2>/dev/null)" || FE_GIT_DIRTY=""
FE_ARTIFACT_SHA256="$(_json_field_quoted "$_fe_pr_json" '"artifact_sha256":' 2>/dev/null)" || FE_ARTIFACT_SHA256=""
FE_BUILD_AT="$(_json_field_quoted "$_fe_pr_json" '"build_at":' 2>/dev/null)" || FE_BUILD_AT=""
FE_BUILD_TOOL="$(_json_field_quoted "$_fe_pr_json" '"build_tool":' 2>/dev/null)" || FE_BUILD_TOOL=""
FE_ARTIFACT_PATH="$(_json_field_quoted "$_fe_pr_json" '"artifact_path":' 2>/dev/null)" || FE_ARTIFACT_PATH=""
if [ -z "$FE_GIT_HEAD" ] || [ -z "$FE_ARTIFACT_SHA256" ] || [ -z "$FE_BUILD_AT" ] || [ -z "$FE_BUILD_TOOL" ] || [ -z "$FE_ARTIFACT_PATH" ]; then
    _warn "stage: malformed build-provenance sidecar for FE: $FE_PROV_SIDECAR (missing required key)"
    rm -rf "$STAGE_TMP"; exit 78
fi
case "$FE_GIT_DIRTY" in true|false) ;; *)
    _warn "stage: malformed build-provenance sidecar for FE: $FE_PROV_SIDECAR (git_dirty not a boolean)"
    rm -rf "$STAGE_TMP"; exit 78 ;;
esac

# Build the durable receipt object (values copied verbatim, re-escaped for JSON).

# JSON-escaped copies of the verbatim sidecar values (for safe heredoc interpolation).
BE_GIT_HEAD_E="$(_json_escape "$BE_GIT_HEAD")"
BE_ARTIFACT_SHA256_E="$(_json_escape "$BE_ARTIFACT_SHA256")"
BE_BUILD_AT_E="$(_json_escape "$BE_BUILD_AT")"
BE_BUILD_TOOL_E="$(_json_escape "$BE_BUILD_TOOL")"
BE_ARTIFACT_PATH_E="$(_json_escape "$BE_ARTIFACT_PATH")"
FE_GIT_HEAD_E="$(_json_escape "$FE_GIT_HEAD")"
FE_ARTIFACT_SHA256_E="$(_json_escape "$FE_ARTIFACT_SHA256")"
FE_BUILD_AT_E="$(_json_escape "$FE_BUILD_AT")"
FE_BUILD_TOOL_E="$(_json_escape "$FE_BUILD_TOOL")"
FE_ARTIFACT_PATH_E="$(_json_escape "$FE_ARTIFACT_PATH")"

cat > "$STAGE_TMP/manifest.json" <<EOF
{
  "version": "$VERSION",
  "binary_version": "$BINARY_VERSION",
  "staged_at": "$STAGED_AT",
  "source_commit": "$SOURCE_COMMIT",
  "scripts_pin_commit": "$SCRIPTS_PIN_COMMIT",
  "pipeline_scripts_floor_commit": "$FLOOR_COMMIT",
  "pipeline_scripts_rev": "$STAMP_REV",
  "known_schema_gen": "$KNOWN_SCHEMA_GEN",
  "contains_contract_phase": $CONTAINS_CONTRACT_PHASE,
  "rollback_safe": $ROLLBACK_SAFE,
  "launcher_sha256": "$LAUNCHER_SHA",
  "binary_sha256": "$BIN_SHA",
  "config_sha256": "$CONFIG_SHA",
  "agents_tree_sha256": "$AGENTS_TREE",
  "frontend_tree_sha256": "$FRONTEND_TREE",
  "plugins_tree_sha256": "$PLUGINS_TREE",
  "scripts_tree_sha256": "$SCRIPTS_TREE",
  "guidelines_tree_sha256": "$GUIDELINES_TREE",
  "tool_usage_artifacts_tree_sha256": "$TOOL_USAGE_ARTIFACTS_TREE",
  "daemon_slice_tree_sha256": "$DAEMON_SLICE_TREE",
  "agents_manifest": {$agents_map},
  "frontend_manifest": {$frontend_map},
  "plugins_manifest": {$plugins_map},
  "guidelines_manifest": {$guidelines_map},
  "tool_usage_artifacts_manifest": {$tool_usage_artifacts_map},
  "scripts_manifest": {$scripts_map},
  "daemon_slice_manifest": {$daemon_slice_map},
  "stage_provenance": {"be": {"git_head": "$BE_GIT_HEAD_E", "git_dirty": $BE_GIT_DIRTY, "artifact_sha256": "$BE_ARTIFACT_SHA256_E", "build_at": "$BE_BUILD_AT_E", "build_tool": "$BE_BUILD_TOOL_E", "artifact_path": "$BE_ARTIFACT_PATH_E"}, "fe": {"git_head": "$FE_GIT_HEAD_E", "git_dirty": $FE_GIT_DIRTY, "artifact_sha256": "$FE_ARTIFACT_SHA256_E", "build_at": "$FE_BUILD_AT_E", "build_tool": "$FE_BUILD_TOOL_E", "artifact_path": "$FE_ARTIFACT_PATH_E"}}
}
EOF

# verify the TEMP tree against the manifest we just wrote (T3: after stage).
# The temp dir lives at $INSTALL_DIR/releases/.staging.<ver>.$$ so the
# standard integrity_verify path resolution works unchanged.
lock_heartbeat   # full-tree verify walk (long phase)
if ! integrity_verify ".staging.$VERSION.$$"; then
    _warn "post-stage integrity check FAILED on the temp assembly — not swapping in"
    rm -rf "$STAGE_TMP"
    exit 1
fi
# Local fail-closed re-hash for the plugins/ tree. lib.sh's
# integrity_verify loops `for tree in agents frontend` (lib.sh:4102)
# and does NOT yet know about the plugins/ tree — extending it
# touches lib.sh which is fenced behind a concurrent dev1 commit.
# The structural fix in lib.sh is an escalation item; the local
# re-hash here closes the gap for this stage by re-walking the
# staged plugins/ tree and refusing if the aggregate does not match
# the manifest stamp. A copy glitch (rsync truncation, ENOSPC
# mid-write, etc.) trips this immediately and aborts before the
# rename-aside swap — never a silent ship with a half-staged
# plugins/ tree. Pattern mirrors the agents/frontend check above:
# the aggregate hash is the tree's identity; a mismatch on this
# second walk is a hard fail.
got_plugins_lines="$(_tree_manifest "$STAGE_TMP/plugins" "")"
got_plugins_tree="$(_tree_hash_of_lines "$got_plugins_lines")"
if [ "$got_plugins_tree" != "$PLUGINS_TREE" ]; then
    _warn "post-stage plugins/ tree hash MISMATCH (want ${PLUGINS_TREE:0:12}… got ${got_plugins_tree:0:12}…) — refusing to swap in a payload whose plugins/ tree cannot be re-hashed to the manifest stamp (likely a copy glitch; the integrity check is local because lib.sh's integrity_verify doesn't yet cover plugins/ — that extension is an open escalation item)"
    rm -rf "$STAGE_TMP"
    exit 1
fi

# Local fail-closed re-hash for the guidelines/ tree — same shape as the
# plugins/ leg above (the aggregate is the tree's identity; a mismatch
# means the copy glitched — rsync truncation, ENOSPC mid-write — and must
# abort BEFORE the rename-aside swap). lib.sh's integrity_verify loop
# covers agents+frontend only, so WITHOUT this leg a guidelines/ copy
# glitch would ship silently — the manifest stamp would name a tree
# nobody verifies.
got_guidelines_lines="$(_tree_manifest "$STAGE_TMP/guidelines" "")"
got_guidelines_tree="$(_tree_hash_of_lines "$got_guidelines_lines")"
if [ "$got_guidelines_tree" != "$GUIDELINES_TREE" ]; then
    _warn "post-stage guidelines/ tree hash MISMATCH (want ${GUIDELINES_TREE:0:12}… got ${got_guidelines_tree:0:12}…) — refusing to swap in a payload whose guidelines/ tree cannot be re-hashed to the manifest stamp (likely a copy glitch; the integrity check is local because lib.sh's integrity_verify doesn't cover guidelines/ — the same open escalation item as plugins/)"
    rm -rf "$STAGE_TMP"
    exit 1
fi

# Local fail-closed re-hash for the tool-usage-artifacts/ tree — same shape
# as the plugins/ + guidelines/ legs above (the aggregate is the tree's
# identity; a mismatch means the copy glitched — rsync truncation, ENOSPC
# mid-write — and must abort BEFORE the rename-aside swap). lib.sh's
# integrity_verify loop covers agents+frontend only, so WITHOUT this leg a
# tool-usage-artifacts/ copy glitch would ship silently — the manifest stamp
# would name a tree nobody verifies. The leg itself lives in the
# TOOL-USAGE-ARTIFACTS-BLOCK above (the same bytes the stage-level suite
# exercises — one implementation, no fork).
if ! _stage_tool_usage_artifacts_rehash "$STAGE_TMP" "$TOOL_USAGE_ARTIFACTS_TREE"; then
    rm -rf "$STAGE_TMP"
    exit 1
fi

# D3: local fail-closed re-hash for the shipped executor family — same
# shape as the plugins/ leg above (the aggregate is the tree's identity; a
# mismatch means the copy glitched — rsync truncation, ENOSPC mid-write —
# and must abort BEFORE the rename-aside swap). The per-file diff names
# the offending member instead of only the aggregate.
got_scripts_lines="$(executor_family_manifest_lines "$STAGE_TMP/scripts")"
got_scripts_tree="$(executor_family_tree_hash "$got_scripts_lines")"
if [ "$got_scripts_tree" != "$SCRIPTS_TREE" ]; then
    _warn "post-stage executor-family tree hash MISMATCH (want ${SCRIPTS_TREE:0:12}… got ${got_scripts_tree:0:12}…) — refusing to swap in a payload whose executor scripts cannot be re-hashed to the manifest stamp (likely a copy glitch)"
    diff <(printf '%s\n' "$SCRIPTS_LINES") <(printf '%s\n' "$got_scripts_lines") 2>/dev/null | head -20 >&2
    rm -rf "$STAGE_TMP"
    exit 1
fi

# Fix #3 (ENSEMBLE-32): local fail-closed re-hash for the daemon/ slice —
# the same shape as the plugins/guidelines/scripts legs (the aggregate is
# the tree's identity; a mismatch means the copy glitched and must abort
# BEFORE the rename-aside swap). lib.sh's integrity_verify loop covers
# agents+frontend only, so without this leg a slice copy glitch would ship
# silently — the manifest stamp would name a tree nobody verifies (the same
# open-escalation-item rationale as the plugins/ leg above).
got_daemon_slice_lines="$(executor_family_daemon_slice_paths | while IFS= read -r _slice_rel; do
    [ -n "$_slice_rel" ] || continue
    executor_family_manifest_lines_for "$STAGE_TMP" "$_slice_rel" || exit 1
done | sort -k2)"
got_daemon_slice_tree="$(executor_family_tree_hash "$got_daemon_slice_lines")"
if [ "$got_daemon_slice_tree" != "$DAEMON_SLICE_TREE" ]; then
    _warn "post-stage daemon-slice tree hash MISMATCH (want ${DAEMON_SLICE_TREE:0:12}… got ${got_daemon_slice_tree:0:12}…) — refusing to swap in a payload whose plugin-staleness slice cannot be re-hashed to the manifest stamp (likely a copy glitch)"
    diff <(printf '%s\n' "$DAEMON_SLICE_LINES") <(printf '%s\n' "$got_daemon_slice_lines") 2>/dev/null | head -20 >&2
    rm -rf "$STAGE_TMP"
    exit 1
fi

# ── Fix #3 (ENSEMBLE-32): the FAIL-CLOSED STAGING ASSERTION ─────────────────
# Before signing the manifest, prove the staged payload's OWN promote could
# run its plugin-staleness predicate: resolve the module at the exact
# payload-relative path the promote-time gate walks, resolve an interpreter
# with PyYAML (the gate's ladder), and EXECUTE the staged module against a
# scratch plugin dir expecting a fresh verdict. Any failure refuses the
# stage (exit 78) — NEVER a warning: the v0.30.5/v0.30.9 release-staged
# promotes both halted at the gate (incident 2026-11-14 §3.3 + §7
# 00:49:01 recurrence, defect #3) because the payload lacked the slice, and
# a warn-only check here would let the next incomplete payload through.
lock_heartbeat   # the entry check forks the predicate interpreter (long step)
if ! _staleness_entry_pass="$(executor_family_staleness_entry_check "$STAGE_TMP")"; then
    _warn "REFUSING TO STAGE: ${_staleness_entry_pass}"
    _warn "  a payload whose promote would fail its own plugin-staleness predicate must never ship (fail-closed staging assertion; incident docs/incidents/2026-11-14-macos-launchd-handback-halt.md §3.3/§7 defect #3)"
    rm -rf "$STAGE_TMP"
    exit 78
fi
_log "staging assertion: ${_staleness_entry_pass}"

# swap in — RENAME-ASIDE, not rm-then-mv (Batch C, council 🟢 suggestion
# taken): the old `rm -rf "$REL"; mv …` left a window with NEITHER the old
# nor the new release dir — a crash there destroyed the rollback target.
# Rename-aside keeps the old payload on disk until the new one is in place;
# a crash mid-swap leaves either the aside dir (recoverable/evictable) or
# both, never neither. No flip — `current` is untouched throughout.
if [ -e "$REL" ]; then
    REL_ASIDE="$REL.aside.$$"
    if ! mv "$REL" "$REL_ASIDE"; then
        _warn "failed to move the existing $REL aside — keeping it in place"
        rm -rf "$STAGE_TMP"
        exit 1
    fi
    if mv "$STAGE_TMP" "$REL"; then
        rm -rf "$REL_ASIDE"
    else
        _warn "failed to move staged release into place — restoring the previous payload"
        mv "$REL_ASIDE" "$REL" || _warn "RESTORE FAILED: $REL_ASIDE must be moved back to $REL by hand"
        rm -rf "$STAGE_TMP"
        exit 1
    fi
else
    if ! mv "$STAGE_TMP" "$REL"; then
        _warn "failed to move staged release into place"
        rm -rf "$STAGE_TMP"
        exit 1
    fi
fi

# ── Journal init (staged mode begins) ───────────────────────────────────────
journal_init
# a re-staged version is a REBUILT artifact — a prior quarantine verdict no
# longer describes it (the operator explicitly rebuilt + re-verified it)
journal_quarantine_clear "$VERSION"

# ── Prompt-artifact drift leg (S9/T13 — D-BASH-ESCAPE accepted-risk control) ─
#
# READ-ONLY re-hash of the staged agents/ tree against the committed baseline
# (agents/.prompt-artifacts.sha256 — shipped INSIDE the release payload since
# stage.sh copies the repo agents/ tree verbatim). NON-BLOCKING BY DESIGN
# (allow-stale policy, agent-prompt-immutability decisions.md D-BASH-ESCAPE +
# architecture-recommendation.md S9): drift is VISIBLE at stage — logged +
# journaled — and NEVER gates staging (no exit-nonzero on drift, on checker
# failure, or on a missing baseline/pre-generation tree). The versioned set +
# depth-2 matcher + path conventions are single-sourced in
# daemon/tools/prompt_artifacts.py; this leg only invokes the checker CLI.
prompt_artifact_drift_leg() {
    local rel_dir="$1" version="$2"
    local baseline="$rel_dir/agents/.prompt-artifacts.sha256"
    local checker="$SCRIPT_DIR/../protection/generate_prompt_artifact_baseline.py"
    if [ ! -f "$checker" ]; then
        _log "prompt-artifact drift leg: checker missing ($checker) — skipping (non-fatal)"
        return 0
    fi
    if ! command -v python3 >/dev/null 2>&1; then
        _log "prompt-artifact drift leg: python3 unavailable — skipping (non-fatal)"
        return 0
    fi
    if [ ! -f "$baseline" ]; then
        _log "prompt-artifact drift leg: baseline absent ($baseline) — skipping (fresh tree before first baseline generation; non-fatal)"
        return 0
    fi
    local leg_out leg_rc summary details
    leg_out="$(python3 "$checker" --check --tree "$rel_dir" 2>&1)"
    leg_rc=$?
    if [ "$leg_rc" -ne 0 ]; then
        summary="$(printf '%s\n' "$leg_out" | head -1)"
        details="$(printf '%s\n' "$leg_out" | grep '^PROMPT-DRIFT-FILE:' | head -5 | tr '\n' '; ')"
        _warn "prompt-artifact DRIFT in staged release $version (informational — allow-stale, staging continues): $summary"
        printf '%s\n' "$leg_out" | while IFS= read -r line; do _warn "  $line"; done
        if command -v journal_history_append >/dev/null 2>&1; then
            journal_history_append warn \
                "prompt-artifact-drift at stage of $version: $summary files: $details" \
                || _warn "prompt-artifact drift leg: journal append failed (non-fatal)"
        fi
    else
        _log "prompt-artifact baseline clean for $version ($leg_out)"
    fi
    return 0
}
prompt_artifact_drift_leg "$REL" "$VERSION"

# ── ENSEMBLE_SELF_ENV marker → INSTALL_DIR/.env (D-FA2.3; HIGHEST-PRIORITY) ─
#
# 2026-09-22 supersession: the marker is OPTIONAL (operator opt-out via
# ``ENSEMBLE_SELF_ENV=0|false|no|off`` preserves today's fail-closed
# contract verbatim). Auto-derivation (frozen-binary + releases/ for
# sandbox; install-dir + POSTGRES_DB cross-check for live/demo; dev-
# shape POSTGRES_DB for dev) covers installs that never had a marker
# (e.g. the LIVE daemon at port 9797 which pre-dates P2.1). Stage.sh
# still stages the marker so an explicit staging intent overrides any
# ambient host evidence AND so older daemons pick it up on the next
# stage. The marker is consumed first by ``_self_env_marker`` (P2.2
# tool layer).
ENV_FILE="$INSTALL_DIR/.env"
MARKER="ENSEMBLE_SELF_ENV=$UP_TARGET"
# unit-secret-exposure P5 (umask fence): the two update paths below
# materialise the FULL .env content (incl. POSTGRES_PASSWORD) into a temp
# file created at a typical 022 umask (mode 0644 → world-readable for the
# write WINDOW); the fresh-creation path writes only the marker +
# PORT/POSTGRES_DB directly to the file. Fence the block with umask 077 and
# restore it right after — the explicit chmod 600 statements below remain
# the pinned posture (they cover the file AFTER the mv, which replaces
# the inode).
_PREV_UMASK="$(umask)"
umask 077
if [ -f "$ENV_FILE" ]; then
    if grep -qE '^[[:space:]]*(export[[:space:]]+)?ENSEMBLE_SELF_ENV=' "$ENV_FILE"; then
        tmp="$ENV_FILE.tmp.$$"
        sed -E "s/^[[:space:]]*(export[[:space:]]+)?ENSEMBLE_SELF_ENV=.*/$MARKER/" "$ENV_FILE" > "$tmp" \
            && mv -f "$tmp" "$ENV_FILE" || { rm -f "$tmp"; _warn "failed to update $ENV_FILE marker"; exit 1; }
        # mode-0600 (P5) — must FOLLOW the mv (inode replacement). Stage must
        # run as the install owner (N3) — see runbook §3(d) PRECONDITION.
        chmod 600 "$ENV_FILE" || { _warn "failed to chmod 600 $ENV_FILE"; exit 1; }
        # The cross-uid case is NOT loud HERE: under root/sudo the mv re-owns
        # the live .env to root and the chmod SUCCEEDS (root bypasses the
        # permission check) → this stage exits 0 SILENTLY, and the failure
        # surfaces only POST-restart — as the unreadable-.env boot-block
        # family (exit-75 retry loop; the unit stays "active"; the journal is
        # the only signal). A cross-uid NON-root stage USUALLY fails loudly
        # one step earlier (at the temp-file create or the mv — both need
        # write permission on the install DIR, not ownership of the file),
        # but this is NOT guaranteed: a group/other-writable install dir
        # lets the mv succeed SILENTLY and re-own the .env. The ONLY guard
        # is the documented stage-ownership precondition (runbook §3(d)) —
        # there is no mechanical check.
    else
        tmp="$ENV_FILE.tmp.$$"
        { cat "$ENV_FILE"; printf '%s\n' "$MARKER"; } > "$tmp" \
            && mv -f "$tmp" "$ENV_FILE" || { rm -f "$tmp"; _warn "failed to append marker to $ENV_FILE"; exit 1; }
        # mode-0600 hygiene (unit-secret-exposure P5) — must FOLLOW the mv
        # (the mv replaces the inode; a chmod before it would be discarded).
        chmod 600 "$ENV_FILE" || { _warn "failed to chmod 600 $ENV_FILE"; exit 1; }
        # Same stage-ownership caveat as the rewrite path above: under
        # root/sudo the chmod SUCCEEDS and this stage exits 0 SILENTLY —
        # see runbook §3(d) PRECONDITION (stage ownership).
    fi
else
    {
        printf 'ENSEMBLE_SELF_ENV=%s\n' "$UP_TARGET"
        printf 'PORT=%s\n' "$PORT"
        printf 'POSTGRES_DB=%s\n' "$POSTGRES_DB"
    } > "$ENV_FILE" || { _warn "failed to create $ENV_FILE"; exit 1; }
    # mode-0600 hygiene (unit-secret-exposure P5): fresh creation lands at
    # 0600 via the umask fence above — pin 0600 explicitly.
    chmod 600 "$ENV_FILE" || { _warn "failed to chmod 600 $ENV_FILE"; exit 1; }
    _log "created $ENV_FILE (self-env marker + resolved port/db; operator completes secrets per .env.prod.example)"
fi
umask "$_PREV_UMASK"
_log "ENSEMBLE_SELF_ENV marker staged: $MARKER (in $ENV_FILE — never inside the release dir)"

# ── Final post-stage verification on the swapped-in release ─────────────────
lock_heartbeat   # second full-tree verify walk (long phase)
if ! integrity_verify "$VERSION"; then
    _warn "post-swap integrity check FAILED — release staged but DAMAGED; do not promote"
    exit 1
fi

_log "staged release $VERSION at $REL (rollback_safe=$ROLLBACK_SAFE source=$ROLLBACK_SAFE_SRC known_schema_gen=$KNOWN_SCHEMA_GEN contains_contract_phase=$CONTAINS_CONTRACT_PHASE) — NO flip performed (promote.sh owns current)"

# ── Staged-release journal row (retention protection — FAIL-LOUD) ──────────
#
# FORMAT IS FROZEN: the release-retention sweep (lib.sh `retention_evict`)
# greps this row by EVENT TOKEN `staged` and by a DETAIL that begins
# exactly `release <VERSION> staged at ` — do not reword the prefix, do not
# change the token.
#
# WHY THIS ROW IS FAIL-LOUD while `_stage_scripts_pin_journal` (above) is
# deliberately BEST-EFFORT — the two rows are not the same kind of record:
#   * scripts-pin row (`_stage_scripts_pin_journal`) — records an INTENT
#     about a pin directory that may not even exist yet; losing it costs an
#     audit detail and nothing else. Best-effort is correct there.
#   * THIS row — is the ONLY durable record that a release dir under
#     releases/ was staged and is AWAITING the promote ceremony. The
#     retention sweep reads it to decide whether a staged-but-not-yet-
#     promoted release may be evicted. A silently-missing row lets the
#     sweep treat an awaiting-ceremony release as an ordinary release and
#     delete it — the ceremony then refuses to promote a release that no
#     longer exists (the `not-staged` refusal in promote.sh). A best-effort
#     append would turn that into a silent data-loss window.
# => A failed append is LOUD: warn + exit non-zero. The release dir is
#    already swapped in, but it is NOT durably recorded; re-running
#    stage.sh is the (idempotent) remediation.
#
# NOTE: `journal_fail_loud` (lib.sh) is deliberately NOT used here — its
# message is flip-specific ("journal diverged from the flipped current
# symlink", "a surviving open flipped txn makes the sweep roll back a
# healthy promote"). The stage seat performs NO flip (promote.sh owns
# `current`), so that wording would misdescribe this seat. The equivalent
# fail-loud contract is spelled out inline instead: warn loudly + exit 1.
#
# ADDITIVE FIELDS (2026-12-15 stage headroom lane; round 2): the measured
# entry-gate avail rides this row as `root_avail_bytes`, and when the
# ENSEMBLE_STAGE_ALLOW_LOW_DISK=1 override ran the gate exported
# STAGE_HEADROOM_BYPASSED=1, so the row also carries the additive
# `headroom_bypassed:true` (house discipline: overrides are journaled,
# never silent — mirrors stage_freshness_override / plugin_staleness_
# override operator_accepted=true). The FORMAT IS FROZEN contract above is
# untouched: the event token and the detail prefix are byte-identical, and
# the retention sweep's grep (event token + detail prefix) matches
# unchanged. NON-BYPASS rows keep the ROUND-1 SHAPE EXACTLY (no new key —
# byte-compatible for existing readers). The fields are OMITTED when no
# measurement exists (only possible on the loud measurement-failure bypass).
_STAGED_DETAIL="release $VERSION staged at $REL (rollback_safe=$ROLLBACK_SAFE source=$ROLLBACK_SAFE_SRC) — awaiting ceremony (promote.sh owns current)"
_STAGE_EXTRA=""
if [ -n "${STAGE_ROOT_AVAIL_BYTES:-}" ]; then
    case "$STAGE_ROOT_AVAIL_BYTES" in
        *[!0-9]*) : ;;   # defensive — the gate only ever sets digits
        *) _STAGE_EXTRA="\"root_avail_bytes\":$STAGE_ROOT_AVAIL_BYTES" ;;
    esac
fi
if [ "${STAGE_HEADROOM_BYPASSED:-}" = "1" ]; then
    if [ -n "$_STAGE_EXTRA" ]; then
        _STAGE_EXTRA="${_STAGE_EXTRA},\"headroom_bypassed\":true"
    else
        _STAGE_EXTRA='"headroom_bypassed":true'
    fi
fi
case "$_STAGE_EXTRA" in
    "")
        if ! journal_history_append staged "$_STAGED_DETAIL"; then
            _warn "journal append FAILED (staged row for $VERSION at $REL) — the staged release is NOT durably recorded and the retention sweep may evict a staged release that carries no 'staged' row. REFUSING to report a successful stage: re-stage to retry (stage.sh $UP_TARGET --version $VERSION)."
            exit 1
        fi
        ;;
    *)
        if ! journal_history_append staged "$_STAGED_DETAIL" "{$_STAGE_EXTRA}"; then
            _warn "journal append FAILED (staged row for $VERSION at $REL) — the staged release is NOT durably recorded and the retention sweep may evict a staged release that carries no 'staged' row. REFUSING to report a successful stage: re-stage to retry (stage.sh $UP_TARGET --version $VERSION)."
            exit 1
        fi
        ;;
esac

# D4(a)/T4.3 (phase 4): EXPLICIT success-path release. The lock's lifetime
# no longer depends on the EXIT trap surviving (a trap-bypassing death is
# the D4(a) orphan class; a NORMAL stage already released via the trap).
# lock_release is owner-guarded and idempotent -- the belt is free: the
# EXIT trap's second release is a no-op (dir gone => rc 0).
# D3-10/T3.11 (R8): per-run log retention, owner = THIS shell under the
# lock -- this is the stage seat (the promote seat is promote.sh's commit).
_run_log_retention
lock_release
exit 0
