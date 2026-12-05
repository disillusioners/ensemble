#!/usr/bin/env bash
# SELF-RETIRING release-stage-tree retire path (Emperor ruling: the class is
# RELEASED FROM G3 — a superseded stage tree is retired BY RULE, not by
# per-event human ruling).
#
# KEEP SET (by ROLE, not by name):
#   - the CURRENT release's tree
#   - the ROLLBACK TARGET's tree
#   (auto-detected from the install root: `current` symlink + releases/state.json
#    `previous`; overridable via --current / --rollback)
#
# ABSOLUTE EXCEPTIONS — hard refusals, never overridable by a flag:
#   (a) D4 PROTECT: the tree's HEAD commit is reachable from NO local branch,
#       NO tag, and NO remote-tracking ref — its content exists NOWHERE ELSE.
#   (b) UNPUSHED: `git rev-list --count origin/latest..HEAD` > 0 (PER-TREE
#       truth — never a repo-global count; every tree shares one object store).
#
# PER-TREE VERIFICATION, all four axes recorded per candidate:
#   clean/dirty  (git status --porcelain)   — dirty is REPORTED and REFUSED
#               by default (dirt may be the only copy of someone's work)
#   pushed/unpushed (per-tree count, named in the refusal)
#   held/unheld  (a live process cwd under the path — /proc/*/cwd scan,
#               own pid excluded; cwd leg only, the exe leg is unreliable
#               for venv interpreters)
#   D4           (content exists elsewhere: reachable from branch/tag/remote)
#
# TAG-LINEAGE (POK disk-03) STANDS: reachable-from-a-tag IS exists-elsewhere,
# so a superseded tree may be retired even if UNMERGED — the rule never
# refuses on "unmerged into latest" alone.
#
# MECHANICS: enumeration is `git worktree list --porcelain` (EXACT registered
# paths).  Removal is `git worktree remove <path>` ONLY — never `rm -rf`,
# never bare, NEVER `git worktree prune`.  No `--force`.
#
# SELF-RETIRING: the whole-class pass is non-interactive and drivable by an
# event.  DEFAULT IS DRY-RUN; --apply makes it act.  --ceremony-closed is
# accepted as a legacy no-op — it is NOT required to act (the real hazard
# guard is the held check, not the ceremony handshake).
#
# EVENT THAT SHOULD CALL IT: a successful promote that supersedes a tree.
# Resolve the outcome with promote_outcome.py (TERMINAL event — Fixture 7)
# and on terminal `commit` run:
#     scripts/maintenance/retire_stage_trees.sh --apply
#
# Usage:
#   retire_stage_trees.sh [--repo PATH] [--install-root PATH]
#                         [--current TAG] [--rollback TAG]
#                         [--apply] [--json] [--ceremony-closed]
set -euo pipefail

REPO="${ENSEMBLE_REPO:-/home/nea/ensemble-src}"
INSTALL_ROOT="${ENSEMBLE_INSTALL_ROOT:-/home/nea/agents-ensemble}"
CURRENT=""
ROLLBACK=""
APPLY=0
JSON=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo) REPO="$2"; shift 2 ;;
    --install-root) INSTALL_ROOT="$2"; shift 2 ;;
    --current) CURRENT="$2"; shift 2 ;;
    --rollback) ROLLBACK="$2"; shift 2 ;;
    --apply) APPLY=1; shift ;;
    --json) JSON=1; shift ;;
    --ceremony-closed) shift ;;   # legacy no-op — NOT required to act
    --help|-h) sed -n '1,58p' "$0"; exit 0 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$CURRENT" ]]; then
  if [[ -L "$INSTALL_ROOT/current" ]]; then
    CURRENT="$(basename "$(readlink -f "$INSTALL_ROOT/current")")"
  elif [[ -f "$INSTALL_ROOT/releases/state.json" ]]; then
    CURRENT="$(python3 -c "import json;print(json.load(open('$INSTALL_ROOT/releases/state.json')).get('current',''))")"
  fi
fi
if [[ -z "$ROLLBACK" && -f "$INSTALL_ROOT/releases/state.json" ]]; then
  ROLLBACK="$(python3 -c "import json;print(json.load(open('$INSTALL_ROOT/releases/state.json')).get('previous',''))")"
fi

python3 - "$REPO" "$CURRENT" "$ROLLBACK" "$APPLY" "$JSON" <<'PYEOF'
import json, os, subprocess, sys

repo, current, rollback = sys.argv[1], sys.argv[2].strip(), sys.argv[3].strip()
apply_mode, json_mode = sys.argv[4] == "1", sys.argv[5] == "1"
SIDECAR = ("dist", "ensemble-prod.build-provenance.json")


def git(*args, cwd=None, check=True):
    cmd = ["git"] + (["-C", cwd] if cwd else ["-C", repo]) + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"{cmd} failed: {r.stderr.strip()}")
    return r.stdout.strip()


# ---- enumerate EXACT registered paths -------------------------------------
blocks, cur = [], {}
for line in subprocess.check_output(
    ["git", "-C", repo, "worktree", "list", "--porcelain"], text=True
).splitlines():
    if line.strip() == "":
        if cur:
            blocks.append(cur); cur = {}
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
if cur:
    blocks.append(cur)


def held_pids(path):
    """Live processes whose cwd is under `path` (own pid excluded)."""
    real = os.path.realpath(path).rstrip("/")
    me = os.getpid()
    pids = []
    for e in os.listdir("/proc"):
        if not e.isdigit():
            continue
        pid = int(e)
        if pid == me:
            continue
        try:
            cwd = os.readlink(f"/proc/{e}/cwd")
        except OSError:
            continue
        if cwd == real or cwd.startswith(real + "/"):
            pids.append(pid)
    return pids


candidates = []
for b in blocks:
    path = b.get("path", "")
    if not path:
        continue
    if os.path.realpath(path) == os.path.realpath(repo):
        continue  # canonical checkout is never a candidate
    if not os.path.isfile(os.path.join(path, *SIDECAR)):
        continue  # no build-provenance sidecar -> not in the class
    try:
        tag = git("describe", "--tags", "--exact-match", cwd=path, check=False) or ""
    except Exception:
        tag = ""
    if not tag.startswith("v"):
        tag = ""
    head = b.get("head", "")
    # AXIS 1: clean/dirty
    dirty = len(git("status", "--porcelain", cwd=path).splitlines())
    # AXIS 2: pushed/unpushed — PER-TREE, never repo-global
    if subprocess.run(["git", "-C", path, "rev-parse", "--verify",
                       "refs/remotes/origin/latest"],
                      capture_output=True).returncode != 0:
        unpushed = None
    else:
        unpushed = int(git("rev-list", "--count", "origin/latest..HEAD", cwd=path))
    # AXIS 3: held/unheld
    pids = held_pids(path)
    # AXIS 4: D4 — content exists elsewhere?
    d4_count = int(git("rev-list", "--count", head,
                       "--not", "--branches", "--tags", "--remotes", cwd=path))
    d4_elsewhere = d4_count == 0

    # ---- verdict -----------------------------------------------------------
    reasons = []
    role = None
    if current and tag == current:
        role = "current-release"
    if rollback and tag == rollback and role is None:
        role = "rollback-target"
    if role:
        verdict = "KEEP"
        reasons.append(role)
    else:
        if not d4_elsewhere:
            reasons.append(f"D4-protect(commits-nowhere-else:{d4_count})")
        if unpushed is None:
            reasons.append("unpushed=unknown(cannot-verify-origin/latest)")
        elif unpushed > 0:
            reasons.append(f"unpushed={unpushed}")
        if dirty > 0:
            reasons.append(f"dirty={dirty}")
        if pids:
            reasons.append("held=pids:" + ",".join(map(str, pids)))
        verdict = "REFUSE" if reasons else "RETIRE"

    candidates.append({
        "path": path, "tag": tag or None, "head": head[:12],
        "detached": bool(b.get("detached")), "locked": bool(b.get("locked")),
        "dirty": dirty, "unpushed": unpushed, "held_pids": pids,
        "d4_elsewhere": d4_elsewhere, "d4_uncovered": d4_count,
        "verdict": verdict, "reasons": reasons, "role": role,
    })

keep = [c for c in candidates if c["verdict"] == "KEEP"]
refuse = [c for c in candidates if c["verdict"] == "REFUSE"]
retire = [c for c in candidates if c["verdict"] == "RETIRE"]


def fmt(c):
    return (f"{c['verdict']:<6} {c['path']} tag={c['tag'] or '-'} head={c['head']} "
            f"dirty={c['dirty']} unpushed={c['unpushed'] if c['unpushed'] is not None else 'unknown'} "
            f"held={'yes:' + ','.join(map(str, c['held_pids'])) if c['held_pids'] else 'no'} "
            f"d4={'elsewhere' if c['d4_elsewhere'] else 'nowhere-else'} "
            f"reasons={','.join(c['reasons']) or '-'}")


if json_mode:
    print(json.dumps({"current": current, "rollback": rollback,
                      "apply": apply_mode,
                      "keep": keep, "refuse": refuse, "retire": retire}, indent=2))
else:
    print(f"current={current or '-'} rollback={rollback or '-'} apply={apply_mode} "
          f"candidates={len(candidates)} keep={len(keep)} refuse={len(refuse)} retire={len(retire)}")
    for c in keep + refuse + retire:
        print(fmt(c))

if apply_mode:
    rc = 0
    for c in retire:
        # re-check the real hazard immediately before acting
        pids = held_pids(c["path"])
        if pids:
            print(f"REFUSE(now-held) {c['path']} held=pids:{','.join(map(str, pids))}", file=sys.stderr)
            rc = 4
            continue
        print(f"removing: git worktree remove {c['path']}")
        r = subprocess.run(["git", "-C", repo, "worktree", "remove", c["path"]],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print(f"FAILED removing {c['path']}: {r.stderr.strip()}", file=sys.stderr)
            rc = 5
        else:
            print(f"removed {c['path']}")
    print(f"applied: removed={len(retire) if rc == 0 else 'partial'} "
          f"keep={len(keep)} refuse={len(refuse)}")
    sys.exit(rc)
PYEOF
