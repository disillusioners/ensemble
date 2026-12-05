#!/usr/bin/env bash
# Retire superseded release-stage worktrees BY RULE.
#
# A release-stage tree is a registered worktree that is:
#   - detached at an exact release tag (v*), AND
#   - carries the build-provenance sidecar (dist/ensemble-prod.build-provenance.json)
#
# The retire rule:
#   - PROTECT the CURRENT release's tree, the ROLLBACK TARGET's tree, and any
#     tree carrying build-provenance sidecars for a release that is still served
#     (current or rollback target).
#   - PROTECT any tree whose `git worktree list --porcelain` entry is `locked`.
#   - RETIRE every other registered stage tree (superseded).
#   - A superseded stage tree's release tag preserves its content, so it may be
#     retired even if UNMERGED (tag-lineage precedent, POK disk-03).
#
# Removal uses `git worktree remove <path>` ONLY.  Never `rm -rf`, never bare.
# Never `git worktree prune`.
#
# DEFAULT IS DRY-RUN.  Passing --apply enables removal, and removal still
# requires --ceremony-closed (or CEREMONY_CLOSED=1) so this script never races
# the ceremony lane that closes a stage tree after a promote.
#
# Usage:
#   retire_stage_trees.sh [--repo PATH] [--install-root PATH]
#                         [--current TAG] [--rollback TAG]
#                         [--ceremony-closed] [--apply] [--json]
set -euo pipefail

REPO="${ENSEMBLE_REPO:-/home/nea/ensemble-src}"
INSTALL_ROOT="${ENSEMBLE_INSTALL_ROOT:-/home/nea/agents-ensemble}"
CURRENT=""
ROLLBACK=""
CEREMONY_CLOSED="${CEREMONY_CLOSED:-0}"
APPLY=0
JSON=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo) REPO="$2"; shift 2 ;;
    --install-root) INSTALL_ROOT="$2"; shift 2 ;;
    --current) CURRENT="$2"; shift 2 ;;
    --rollback) ROLLBACK="$2"; shift 2 ;;
    --ceremony-closed) CEREMONY_CLOSED=1; shift ;;
    --apply) APPLY=1; shift ;;
    --json) JSON=1; shift ;;
    --help|-h)
      sed -n '1,60p' "$0"; exit 0 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

# Auto-detect current / rollback from install root if not given.
if [[ -z "$CURRENT" ]]; then
  if [[ -L "$INSTALL_ROOT/current" ]]; then
    CURRENT="$(basename "$(readlink -f "$INSTALL_ROOT/current")")"
  elif [[ -f "$INSTALL_ROOT/releases/state.json" ]]; then
    CURRENT="$(python3 -c "import json,sys;print(json.load(open('$INSTALL_ROOT/releases/state.json')).get('current',''))")"
  fi
fi
if [[ -z "$ROLLBACK" && -f "$INSTALL_ROOT/releases/state.json" ]]; then
  ROLLBACK="$(python3 -c "import json,sys;print(json.load(open('$INSTALL_ROOT/releases/state.json')).get('previous',''))")"
fi

# Enumerate registered worktrees from porcelain output (exact paths).
PORCELAIN="$(git -C "$REPO" worktree list --porcelain)"

python3 - "$REPO" "$CURRENT" "$ROLLBACK" "$CEREMONY_CLOSED" "$APPLY" "$JSON" <<'PYEOF'
import json, os, subprocess, sys

repo = sys.argv[1]
current = sys.argv[2].strip()
rollback = sys.argv[3].strip()
ceremony_closed = sys.argv[4] == "1"
apply_mode = sys.argv[5] == "1"
json_mode = sys.argv[6] == "1"

# Re-read porcelain via git (exact registered paths).
out = subprocess.check_output(
    ["git", "-C", repo, "worktree", "list", "--porcelain"],
    text=True,
)
# Parse blocks separated by blank lines.
blocks = []
cur = {}
for line in out.splitlines():
    line = line.rstrip("\n")
    if line.strip() == "":
        if cur:
            blocks.append(cur)
            cur = {}
        continue
    if line.startswith("worktree "):
        cur["path"] = line[len("worktree "):].strip()
    elif line.startswith("HEAD "):
        cur["head"] = line[len("HEAD "):].strip()
    elif line == "detached":
        cur["detached"] = True
    elif line.startswith("branch "):
        cur["branch"] = line[len("branch "):].strip()
    elif line.startswith("locked"):
        cur["locked"] = True
    elif line.startswith("prunable"):
        cur["prunable"] = True
    else:
        # unknown key, keep
        pass
if cur:
    blocks.append(cur)

served = {t for t in (current, rollback) if t}

candidates = []
for b in blocks:
    path = b.get("path", "")
    if not path:
        continue
    # Never treat the canonical checkout (the repo root itself) as a stage tree.
    if os.path.realpath(path) == os.path.realpath(repo):
        continue
    if not b.get("detached"):
        continue
    # exact tag?
    try:
        tag = subprocess.check_output(
            ["git", "-C", path, "describe", "--tags", "--exact-match"],
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
    except subprocess.CalledProcessError:
        tag = ""
    if not tag.startswith("v"):
        continue
    sidecar = os.path.join(path, "dist", "ensemble-prod.build-provenance.json")
    if not os.path.isfile(sidecar):
        continue
    # stage tree predicate met.
    locked = bool(b.get("locked"))
    protected = False
    reasons = []
    if tag == current and current:
        protected = True
        reasons.append("current-release")
    if tag == rollback and rollback:
        protected = True
        reasons.append("rollback-target")
    if tag in served:
        protected = True
        if "served-release-sidecar" not in reasons:
            reasons.append("served-release-sidecar")
    if locked:
        protected = True
        reasons.append("locked")
    # ceremony-closed precondition: if not closed, no removal allowed at all
    if not ceremony_closed:
        protected = True
        if "ceremony-not-closed" not in reasons:
            reasons.append("ceremony-not-closed")
    candidates.append({
        "path": path,
        "tag": tag,
        "protected": protected,
        "reasons": reasons,
    })

retire = [c for c in candidates if not c["protected"]]
protect = [c for c in candidates if c["protected"]]

if json_mode:
    print(json.dumps({"current": current, "rollback": rollback,
                      "ceremony_closed": ceremony_closed, "apply": apply_mode,
                      "retire": retire, "protect": protect}, indent=2))
else:
    print(f"current={current} rollback={rollback} ceremony_closed={ceremony_closed} apply={apply_mode}")
    print(f"registered stage trees: {len(candidates)}  retire={len(retire)} protect={len(protect)}")
    for c in protect:
        print(f"PROTECT {c['path']} tag={c['tag']} reason={','.join(c['reasons'])}")
    for c in retire:
        print(f"RETIRE  {c['path']} tag={c['tag']}")

if apply_mode:
    if not ceremony_closed:
        print("REFUSE: --apply requires --ceremony-closed (ceremony lane must close the tree first).", file=sys.stderr)
        sys.exit(3)
    if not retire:
        print("nothing to retire.")
        sys.exit(0)
    for c in retire:
        path = c["path"]
        print(f"removing: git worktree remove {path}")
        subprocess.run(["git", "-C", repo, "worktree", "remove", path], check=True)
    print(f"retired {len(retire)} tree(s).")
PYEOF
chmod +x /home/nea/ensemble-src-wt-diskmgmt-m6/scripts/maintenance/retire_stage_trees.sh
echo written