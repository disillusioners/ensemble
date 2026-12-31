#!/bin/sh
# ============================================================================
# create_stage_tree.sh — CREATE a release-stage worktree AND EMIT the
#                          wt.claim.<slug> row payload AT CREATION.
# ============================================================================
# PURPOSE
#   Stage-tree OWNERSHIP BY CONSTRUCTION.  Until now the release lane
#   created its stage tree with a bare `git worktree add --detach ...` and
#   (usually) never wrote a `wt.claim.*` row at all, so the Close Gate's
#   S2-O2 ownership-transfer leg had nothing to read and the tree was
#   classified OWNERSHIP_UNKNOWN by the house retire executor.  This helper
#   makes the claim row part of the CREATION:
#
#     1. it creates the stage worktree at the sanctioned path;
#     2. it captures the tree's head_sha;
#     3. it PRINTS the exact `wt.claim.<slug>` row payload (the WRITTEN
#        fields the Close Gate reads) so the LANE writes it with its OWN
#        shared_meta_kv tool call BEFORE stage.sh runs.
#
# WHY IT CANNOT WRITE THE ROW ITSELF
#   `shared_meta_kv` is PARTITIONED by an auto-resolved `context_key` (the
#   tree-root instance id of the CALLER).  A row written by any other
#   process lands in THAT process's partition and is invisible to the
#   lane that owns the tree — so only the LANE OWN tool call lands in the
#   lane partition.  This helper therefore PRINTS the exact call instead of
#   performing it.  The lane copies it verbatim.
#
# THE PAYLOAD REQUIRED FIELDS (S2-O2 reads EXACTLY release_version and
# stage_tag, by EQUALITY — never a substring of `purpose`):
#
#   path             the tree absolute path
#   slug             the claim row slug (the KV key is wt.claim.<slug>)
#   branch           the tree branch, or the literal "none" when detached
#   state            "active" — THE HOUSE LIVE-CLAIM VOCABULARY.  The
#                   ownership census reads the row's `state` against TWO
#                   closed vocabularies: live = {active, claimed, running,
#                   open} and dead = {closed, released, done, retired,
#                   merged} (scripts/maintenance/disk_reclaim_eligibility.py).
#                   A state in NEITHER (the old "staged") is OUT OF
#                   VOCABULARY: on the owner-unresolved fallback path it
#                   yields `state_nonlive_owner_unresolved:<state>` ->
#                   UNKNOWN -> the tree is classified OWNERSHIP_UNKNOWN and
#                   REFUSED — the exact defect this helper exists to fix.
#                   So the row carries the LIVE vocabulary every live claim
#                   row carries, and the STAGED-ness of the release is
#                   carried by the `stage_tag` FIELD (S2-O2 reads it), never
#                   by the `state` value.
#   role             "release-stage"
#   release_version  the version the tree stages (<v>, dot-numeric)
#   stage_tag        the release tag the tree is detached at (<tag>)
#   head_sha         the tree HEAD (40 hex) — the S2-O2 re-read compares it
#                   against the live HEAD (claim-row-stale)
#   owner_instance   the creating lane instance id — the retire executor
#                   owner-liveness leg resolves the owner from it (a
#                   TERMINAL owner makes the claim DEAD, so a dead lane
#                   tree stops blocking the housekeeping path)
#
# FAIL CLOSED
#   Any doubt is a REFUSAL with a named reason and rc=78; nothing is
#   created, no payload is printed.  In particular: an unknown tag, an
#   existing target path, a non-repo --repo, a path inside the live
#   install, a non-dot-numeric version, a missing owner instance, a repo
#   whose HEAD is BEHIND origin/latest (see the stale-base fence) and a
#   head that does not match the tag all refuse.
#
# THE STALE-BASE FENCE (2026-12-27)
#   The default --repo is the CANONICAL CHECKOUT, which the house records as
#   CHRONICALLY BEHIND origin/latest — a stage tree created from it stages a
#   STALE base.  When the repo has an `origin/latest` AND the repo's HEAD is a
#   STRICT ancestor of it, this helper REFUSES with the named reason
#   `repo-behind-origin-latest`.  The escape is EXPLICIT: the caller passes
#   `--allow-behind` (the release lane may legitimately stage from a pinned
#   worktree / a pinned commit) and the receipt then carries
#   `allow-behind=yes`.  **THE HELPER NEVER FETCHES AND NEVER FAST-FORWARDS
#   THE REPO** — it reads the LOCAL origin/latest ref and refuses; it never
#   syncs a checkout in place.
#
# WHAT A REFUSAL AFTER A CREATION LEAVES BEHIND (2026-12-27)
#   A refusal can happen AFTER `git worktree add` succeeded (the tree exists)
#   and a FAILED `git worktree add` can leave a PARTIAL DIRECTORY.  Every
#   post-create refusal therefore emits a LEFT-BEHIND line that says so:
#
#     wt-stage-create-left-behind: path=<path> state=<TREE-EXISTS|
#       PARTIAL-DIR-EXISTS> claim-row=NONE removal=BY-HAND hint=git
#       worktree remove <path> (NEVER --force, NEVER rm -rf; this script
#       removes nothing)
#
#   The tree EXISTS, carries NO claim row, and MUST BE REMOVED BY HAND.  The
#   helper removes nothing, ever: never `--force`, never `rm -rf`, never
#   `git clean`.
#
# PROHIBITIONS (house rules, all of them)
#   never `--force` on a git verb; never `rm -rf` a tree; never
#   `git clean`; never write under the LIVE INSTALL (/home/nea/agents-ensemble);
#   never write a KV row (the lane own tool call does that); never fetch or
#   fast-forward the source repo.
#
# USAGE
#   create_stage_tree.sh --version <v> --owner-instance <id>
#                         [--repo <path>] [--stage-path <path>]
#                         [--tag <tag>] [--slug <slug>] [--branch <name>]
#                         [--allow-behind]
#
#   --version <v>          REQUIRED.  The release version, dot-numeric
#                          (0.33.1).  A leading "v" is accepted and stripped.
#   --owner-instance <id>  REQUIRED (or $ENSEMBLE_OWNER_INSTANCE).  The
#                          creating lane instance id.
#   --repo <path>          The source repo.  Default:
#                          $ENSEMBLE_STAGE_TREE_REPO or /home/nea/ensemble-src.
#   --stage-path <path>    Where the tree is created.  Default:
#                          <repo>-wt-stage-<tag> next to the repo.
#   --tag <tag>            The release tag.  Default: v<version>.
#   --slug <slug>          The claim-row slug.  Default: stage-<version>.
#   --branch <name>        Create the tree ATTACHED to this branch instead of
#                          detached at the tag.  Default: detached (the class
#                          predicate in the runbooks is DETACHED at a tag).
#   --allow-behind         EXPLICIT escape from the stale-base fence: stage
#                          from a base that is behind origin/latest.  Without
#                          it the helper REFUSES (`repo-behind-origin-latest`).
#
# EXIT CODES
#   0  the tree was created and the payload was printed
#   2  usage error (a missing/invalid argument) — nothing was created
#   78 refused (the tree could not be created) — nothing was created, or a
#      post-create refusal that names what it left behind
#
# CHANNELS
#   stdout carries ONLY the receipt and the payload.  Every refusal line and
#   every left-behind notice goes to STDERR.
#
# pipefail is NOT POSIX — /bin/sh on this host is dash, which REJECTS
# `set -o pipefail`.  The use is therefore CONDITIONAL.
# ============================================================================

set -eu

# --- constants --------------------------------------------------------------
PROG="create_stage_tree.sh"
DEFAULT_REPO="/home/nea/ensemble-src"
LIVE_INSTALL_ROOT="/home/nea/agents-ensemble"

# --- arguments --------------------------------------------------------------
REPO="${ENSEMBLE_STAGE_TREE_REPO:-$DEFAULT_REPO}"
VERSION_RAW=""
TAG=""
STAGE_PATH=""
SLUG=""
OWNER_INSTANCE="${ENSEMBLE_OWNER_INSTANCE:-}"
BRANCH=""
ALLOW_BEHIND="no"

usage() {
    printf '%s\n' "$PROG: $1" >&2
    printf 'usage: %s --version <v> --owner-instance <id> [--repo <p>] [--stage-path <p>] [--tag <t>] [--slug <s>] [--branch <b>] [--allow-behind]\n' "$PROG" >&2
    exit 2
}

refuse() {
    # refuse <reason> <detail...> — the fail-closed exit (nothing was created).
    printf 'wt-stage-create-refuse: reason=%s detail=%s\n' "$1" "$2" >&2
    exit 78
}

refuse_after_create() {
    # refuse_after_create <reason> <detail> <left-behind-state>
    # A refusal AFTER something was created: the left-behind notice is
    # PART OF THE REFUSAL — the tree exists, carries NO claim row, and must
    # be removed BY HAND.  This script removes nothing.
    printf 'wt-stage-create-refuse: reason=%s detail=%s\n' "$1" "$2" >&2
    printf 'wt-stage-create-left-behind: path=%s state=%s claim-row=NONE removal=BY-HAND hint=git worktree remove %s (NEVER --force, NEVER rm -rf; this script removes nothing)\n' \
        "$STAGE_PATH" "$3" "$STAGE_PATH" >&2
    exit 78
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --version)         [ "$#" -ge 2 ] || usage "--version needs a value"; VERSION_RAW="$2"; shift 2 ;;
        --tag)             [ "$#" -ge 2 ] || usage "--tag needs a value"; TAG="$2"; shift 2 ;;
        --repo)            [ "$#" -ge 2 ] || usage "--repo needs a value"; REPO="$2"; shift 2 ;;
        --stage-path)      [ "$#" -ge 2 ] || usage "--stage-path needs a value"; STAGE_PATH="$2"; shift 2 ;;
        --slug)            [ "$#" -ge 2 ] || usage "--slug needs a value"; SLUG="$2"; shift 2 ;;
        --owner-instance)  [ "$#" -ge 2 ] || usage "--owner-instance needs a value"; OWNER_INSTANCE="$2"; shift 2 ;;
        --branch)          [ "$#" -ge 2 ] || usage "--branch needs a value"; BRANCH="$2"; shift 2 ;;
        --allow-behind)    ALLOW_BEHIND="yes"; shift ;;
        -h|--help)         usage "help requested" ;;
        *)                 usage "unknown argument: $1" ;;
    esac
done

# --- the version shape (house rule: dot-numeric, >= 3 fields) ----------------
[ -n "$VERSION_RAW" ] || usage "--version is REQUIRED"
RELEASE_VERSION="${VERSION_RAW#v}"
case "$RELEASE_VERSION" in
    ''|*..*|.|.*|*.|*-*) refuse "version-not-release-shaped" "$VERSION_RAW" ;;
esac
_old_ifs="$IFS"
IFS='.'
# shellcheck disable=SC2086
set -- $RELEASE_VERSION
IFS="$_old_ifs"
[ "$#" -ge 3 ] || refuse "version-not-release-shaped" "$VERSION_RAW"
for _f in "$@"; do
    case "$_f" in
        ''|*[!0-9]*) refuse "version-not-release-shaped" "$VERSION_RAW" ;;
    esac
done

# --- the tag / slug defaults ------------------------------------------------
[ -n "$TAG" ] || TAG="v$RELEASE_VERSION"
case "$TAG" in
    *[!A-Za-z0-9._-]*) refuse "tag-shape-invalid" "$TAG" ;;
esac
[ -n "$SLUG" ] || SLUG="stage-$RELEASE_VERSION"
case "$SLUG" in
    *[!a-z0-9._-]*) refuse "slug-shape-invalid" "$SLUG" ;;
esac
[ -n "$OWNER_INSTANCE" ] || usage "--owner-instance (or \$ENSEMBLE_OWNER_INSTANCE) is REQUIRED"
case "$OWNER_INSTANCE" in
    *[!A-Za-z0-9._-]*) refuse "owner-instance-shape-invalid" "$OWNER_INSTANCE" ;;
esac
if [ -n "$BRANCH" ]; then
    case "$BRANCH" in
        *[!A-Za-z0-9._/-]*) refuse "branch-shape-invalid" "$BRANCH" ;;
    esac
fi

# --- the paths --------------------------------------------------------------
case "$REPO" in
    /*) ;;
    *)  refuse "repo-not-absolute" "$REPO" ;;
esac
[ -d "$REPO" ] || refuse "repo-missing" "$REPO"
git -C "$REPO" rev-parse --git-dir >/dev/null 2>&1 || refuse "repo-not-a-git-repo" "$REPO"

# --- THE STALE-BASE FENCE ----------------------------------------------------
# The canonical checkout is CHRONICALLY BEHIND origin/latest (house record), so
# a stage tree created from it stages a STALE base.  The fence reads the LOCAL
# origin/latest ref; it NEVER fetches and NEVER fast-forwards the repo.
if [ "$ALLOW_BEHIND" = "yes" ]; then
    :
else
    origin_sha="$(git -C "$REPO" rev-parse --verify --quiet refs/remotes/origin/latest 2>/dev/null || true)"
    if [ -n "$origin_sha" ]; then
        repo_head="$(git -C "$REPO" rev-parse HEAD 2>/dev/null || true)"
        if [ -n "$repo_head" ] && [ "$repo_head" != "$origin_sha" ]; then
            if git -C "$REPO" merge-base --is-ancestor "$repo_head" "$origin_sha" 2>/dev/null; then
                refuse "repo-behind-origin-latest" "repo=$REPO head=$repo_head origin_latest=$origin_sha (pass --allow-behind to stage from a pinned base; the helper never syncs the repo)"
            fi
        fi
    fi
fi

if [ -z "$STAGE_PATH" ]; then
    _repo_base="$(basename "$REPO")"
    _repo_parent="$(dirname "$REPO")"
    STAGE_PATH="$_repo_parent/$_repo_base-wt-stage-$TAG"
fi
case "$STAGE_PATH" in
    /*) ;;
    *)  refuse "stage-path-not-absolute" "$STAGE_PATH" ;;
esac
case "$STAGE_PATH" in
    "$LIVE_INSTALL_ROOT"|"$LIVE_INSTALL_ROOT"/*) refuse "stage-path-inside-live-install" "$STAGE_PATH" ;;
    "$REPO"|"$REPO"/*) refuse "stage-path-inside-repo" "$STAGE_PATH" ;;
esac
if [ -e "$STAGE_PATH" ]; then
    refuse "stage-path-exists" "$STAGE_PATH"
fi

# --- the tag must exist and must peel to a commit ---------------------------
TAG_SHA="$(git -C "$REPO" rev-parse --verify --quiet "refs/tags/$TAG^{commit}" 2>/dev/null || true)"
[ -n "$TAG_SHA" ] || refuse "tag-not-found" "$TAG"

# --- create the tree --------------------------------------------------------
# NEVER --force, NEVER rm -rf, NEVER git clean.
_wt_rc=0
if [ -n "$BRANCH" ]; then
    git -C "$REPO" worktree add "$STAGE_PATH" "$BRANCH" >&2 || _wt_rc=$?
    DETACHED="false"
else
    git -C "$REPO" worktree add --detach "$STAGE_PATH" "$TAG" >&2 || _wt_rc=$?
    DETACHED="true"
fi
if [ "$_wt_rc" -ne 0 ]; then
    # A FAILED `worktree add` can leave a PARTIAL DIRECTORY behind.
    if [ -e "$STAGE_PATH" ]; then
        refuse_after_create "worktree-add-failed" "path=$STAGE_PATH rc=$_wt_rc" "PARTIAL-DIR-EXISTS"
    fi
    refuse "worktree-add-failed" "path=$STAGE_PATH rc=$_wt_rc"
fi

# --- verify what was created -----------------------------------------------
HEAD_SHA="$(git -C "$STAGE_PATH" rev-parse HEAD 2>/dev/null || true)"
[ -n "$HEAD_SHA" ] || refuse_after_create "head-unreadable" "path=$STAGE_PATH" "TREE-EXISTS"
if [ "$DETACHED" = "true" ]; then
    if [ "$HEAD_SHA" != "$TAG_SHA" ]; then
        refuse_after_create "head-mismatch" "path=$STAGE_PATH head=$HEAD_SHA tag=$TAG" "TREE-EXISTS"
    fi
fi
if ! git -C "$REPO" worktree list --porcelain 2>/dev/null \
        | grep -F -x "worktree $STAGE_PATH" >/dev/null 2>&1; then
    refuse_after_create "tree-not-registered" "path=$STAGE_PATH" "TREE-EXISTS"
fi

# --- the claim-row payload --------------------------------------------------
BRANCH_FIELD="$BRANCH"
[ -n "$BRANCH_FIELD" ] || BRANCH_FIELD="none"
CREATED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || printf 'unknown')"
CLAIM_KEY="wt.claim.$SLUG"
# state=active — the house LIVE-claim vocabulary (live = {active, claimed,
# running, open}).  "staged" is in NEITHER vocabulary and would classify the
# row UNKNOWN on the owner-unresolved fallback path.
PAYLOAD="$(printf '{"path":"%s","slug":"%s","branch":"%s","state":"active","role":"release-stage","release_version":"%s","stage_tag":"%s","head_sha":"%s","owner_instance":"%s","detached":%s,"created_at":"%s","purpose":"release stage tree - ownership evidence is the WRITTEN fields release_version/stage_tag, never this free text"}' \
    "$STAGE_PATH" "$SLUG" "$BRANCH_FIELD" "$RELEASE_VERSION" "$TAG" "$HEAD_SHA" "$OWNER_INSTANCE" "$DETACHED" "$CREATED_AT")"

# --- self-check the claim-row payload (producer-side guard) -------------------
# The emitter must NEVER print a malformed payload: every required key must be
# present and non-empty, and `role` must be the non-empty string "release-stage".
# On a malformed payload we emit the LEFT-BEHIND notice (the tree exists and
# carries NO claim row) via the single emitter refuse_after_create, then ONE
# invalid-payload line, and exit non-zero, printing NO payload block (no
# begin/end markers, no wt-claim-write: line) at all.
if ! command -v python3 >/dev/null 2>&1; then
    ( refuse_after_create "payload-check-unavailable" "path=$STAGE_PATH" "TREE-EXISTS" ) || true
    printf 'wt-claim-payload-check-unavailable: key=%s reason=no-python3\n' "$CLAIM_KEY" >&2
    exit 78
fi
_MISSING_KEYS="$(python3 - "$PAYLOAD" <<'PY'
import json, sys
payload = sys.argv[1]
required = ["path", "slug", "branch", "state", "role", "release_version",
            "stage_tag", "head_sha", "owner_instance", "detached",
            "created_at", "purpose"]
missing = []
try:
    obj = json.loads(payload)
except Exception:
    missing = list(required)
else:
    for k in required:
        if k not in obj or obj.get(k) in (None, ""):
            missing.append(k)
    if obj.get("role") != "release-stage":
        if "role" not in missing:
            missing.append("role")
print(",".join(missing))
PY
)" || _MISSING_KEYS="interpreter"
if [ -n "$_MISSING_KEYS" ]; then
    ( refuse_after_create "payload-invalid" "path=$STAGE_PATH" "TREE-EXISTS" ) || true
    if [ "$_MISSING_KEYS" = "interpreter" ]; then
        printf 'wt-claim-payload-invalid: key=%s missing=interpreter\n' "$CLAIM_KEY" >&2
    else
        printf 'wt-claim-payload-invalid: key=%s missing=%s\n' "$CLAIM_KEY" "$_MISSING_KEYS" >&2
    fi
    exit 78
fi

printf 'wt-stage-create: path=%s slug=%s version=%s tag=%s branch=%s head_sha=%s detached=%s allow-behind=%s rc=0\n' \
    "$STAGE_PATH" "$SLUG" "$RELEASE_VERSION" "$TAG" "$BRANCH_FIELD" "$HEAD_SHA" "$DETACHED" "$ALLOW_BEHIND"
printf 'wt-claim-key: %s\n' "$CLAIM_KEY"
printf 'wt-claim-payload-begin\n'
printf '%s\n' "$PAYLOAD"
printf 'wt-claim-payload-end\n'
printf 'wt-claim-write: shared_meta_kv(set_kv={"%s": <the payload above>}) -- the OWN tool call of the CREATING LANE; it MUST land BEFORE stage.sh runs\n' \
    "$CLAIM_KEY"
exit 0
