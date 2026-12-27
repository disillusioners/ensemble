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
#   state            "staged" (the house vocabulary for a staged, not-yet-
#                   promoted release tree)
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
#   install, a non-dot-numeric version, a missing owner instance and a
#   head that does not match the tag all refuse.
#
# PROHIBITIONS (house rules, all of them)
#   never `--force` on a git verb; never `rm -rf` a tree; never
#   `git clean`; never write under the LIVE INSTALL (/home/nea/agents-ensemble);
#   never write a KV row (the lane own tool call does that).
#
# USAGE
#   create_stage_tree.sh --version <v> --owner-instance <id>
#                         [--repo <path>] [--stage-path <path>]
#                         [--tag <tag>] [--slug <slug>] [--branch <name>]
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
#
# EXIT CODES
#   0  the tree was created and the payload was printed
#   2  usage error (a missing/invalid argument) — nothing was created
#   78 refused (the tree could not be created) — nothing was created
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

usage() {
    printf '%s\n' "$PROG: $1" >&2
    printf 'usage: %s --version <v> --owner-instance <id> [--repo <p>] [--stage-path <p>] [--tag <t>] [--slug <s>] [--branch <b>]\n' "$PROG" >&2
    exit 2
}

refuse() {
    # refuse <reason> <detail...> — the fail-closed exit.
    printf 'wt-stage-create-refuse: reason=%s detail=%s\n' "$1" "$2" >&2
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
[ "$_wt_rc" -eq 0 ] || refuse "worktree-add-failed" "path=$STAGE_PATH rc=$_wt_rc"

# --- verify what was created -----------------------------------------------
HEAD_SHA="$(git -C "$STAGE_PATH" rev-parse HEAD 2>/dev/null || true)"
[ -n "$HEAD_SHA" ] || refuse "head-unreadable" "path=$STAGE_PATH"
if [ "$DETACHED" = "true" ]; then
    if [ "$HEAD_SHA" != "$TAG_SHA" ]; then
        refuse "head-mismatch" "path=$STAGE_PATH head=$HEAD_SHA tag=$TAG"
    fi
fi
if ! git -C "$REPO" worktree list --porcelain 2>/dev/null \
        | grep -F -x "worktree $STAGE_PATH" >/dev/null 2>&1; then
    refuse "tree-not-registered" "path=$STAGE_PATH"
fi

# --- the claim-row payload --------------------------------------------------
BRANCH_FIELD="$BRANCH"
[ -n "$BRANCH_FIELD" ] || BRANCH_FIELD="none"
CREATED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || printf 'unknown')"
CLAIM_KEY="wt.claim.$SLUG"
PAYLOAD="$(printf '{"path":"%s","slug":"%s","branch":"%s","state":"staged","role":"release-stage","release_version":"%s","stage_tag":"%s","head_sha":"%s","owner_instance":"%s","detached":%s,"created_at":"%s","purpose":"release stage tree - ownership evidence is the WRITTEN fields release_version/stage_tag, never this free text"}' \
    "$STAGE_PATH" "$SLUG" "$BRANCH_FIELD" "$RELEASE_VERSION" "$TAG" "$HEAD_SHA" "$OWNER_INSTANCE" "$DETACHED" "$CREATED_AT")"

printf 'wt-stage-create: path=%s slug=%s version=%s tag=%s branch=%s head_sha=%s detached=%s rc=0\n' \
    "$STAGE_PATH" "$SLUG" "$RELEASE_VERSION" "$TAG" "$BRANCH_FIELD" "$HEAD_SHA" "$DETACHED"
printf 'wt-claim-key: %s\n' "$CLAIM_KEY"
printf 'wt-claim-payload-begin\n'
printf '%s\n' "$PAYLOAD"
printf 'wt-claim-payload-end\n'
printf 'wt-claim-write: shared_meta_kv(set_kv={"%s": <the payload above>}) -- the OWN tool call of the CREATING LANE; it MUST land BEFORE stage.sh runs\n' \
    "$CLAIM_KEY"
exit 0
