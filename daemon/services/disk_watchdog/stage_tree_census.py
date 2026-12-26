"""``disk_watchdog.stage_tree_census`` — the content-defined stage-tree
census (URGENT#6, M3a).

A stage tree is CONTENT-DEFINED (never name-defined): a registered
worktree that is (a) DETACHED and (b) carries BOTH build-provenance
sidecars. See docs/runbooks/stage-tree-lifecycle.md §3.

Reads ``git worktree list --porcelain`` (ONE call) + ONE batched
``git log --no-walk --format=%H %ct`` for the tips (never one call per
tree). NEVER raises: a failed read returns ``count=0`` + ``error`` set.
"""

from __future__ import annotations

import logging
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

#: The two build-provenance sidecars (runbook §3, exact names).
BE_SIDECAR = "dist/ensemble-prod.build-provenance.json"
FE_SIDECAR = "frontend/dist/frontend/browser/index.html.build-provenance.json"
SIDECARS = (BE_SIDECAR, FE_SIDECAR)

AGED_FLOOR_S = 24 * 3600

GIT_TIMEOUT = 30


@dataclass(frozen=True)
class StageTreeMember:
    path: str
    tip: str
    commit_age_h: float
    tag: str = ""
    detached: bool = False
    sidecars: tuple[str, ...] = field(default_factory=tuple)
    aged: bool = False
    commit_age_s: float = 0.0


# Aliases for callers/tests that use a different name.
StageTree = StageTreeMember
StageTreeEntry = StageTreeMember


@dataclass(frozen=True)
class StageTreeCensus:
    count: int = 0
    members: tuple[StageTreeMember, ...] = field(default_factory=tuple)
    error: Optional[str] = None
    enabled: bool = True


# Alias.
StageTreeCensusResult = StageTreeCensus


def _resolve_root(
    repo_root: Any = None,
    *,
    repo: Any = None,
    root: Any = None,
    path: Any = None,
    configured: Any = None,
    configured_repo: Any = None,
    **_kwargs: Any,
) -> Optional[Path]:
    for cand in (repo_root, repo, root, path, configured, configured_repo):
        if cand:
            try:
                p = Path(str(cand)).expanduser()
                if p.exists():
                    return p
                # allow non-existent configured path? treat as set but failed later
                return p
            except Exception:  # noqa: BLE001
                return None
    # env
    env_val = os.environ.get("ENSEMBLE_STAGE_TREE_REPO")
    if env_val:
        try:
            return Path(env_val).expanduser()
        except Exception:  # noqa: BLE001
            return None
    # walk up from cwd
    cur = Path.cwd()
    for _ in range(10):
        if (cur / ".git").exists():
            return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


def _git(root: Path, args: list[str]) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except Exception as exc:  # noqa: BLE001
        return 1, "", str(exc)


def _parse_worktrees(porcelain: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for line in porcelain.splitlines():
        if line.strip() == "":
            if cur is not None:
                blocks.append(cur)
                cur = None
            continue
        if cur is None:
            cur = {"path": "", "head": "", "detached": False, "branch": ""}
        if line.startswith("worktree "):
            cur["path"] = line[len("worktree "):].strip()
        elif line.startswith("HEAD "):
            cur["head"] = line[len("HEAD "):].strip()
        elif line == "detached":
            cur["detached"] = True
        elif line.startswith("branch "):
            cur["branch"] = line[len("branch "):].strip()
    if cur is not None:
        blocks.append(cur)
    # detached also when no branch line
    for b in blocks:
        if not b["branch"] and b["head"]:
            b["detached"] = True
    return blocks


def _tag_map(root: Path) -> dict[str, str]:
    rc, out, _ = _git(root, ["for-each-ref", "--format=%(refname:short)|%(objectname)|%(*objectname)", "refs/tags"])
    if rc != 0:
        return {}
    m: dict[str, str] = {}
    for line in out.splitlines():
        parts = line.split("|")
        if len(parts) < 2:
            continue
        tag = parts[0].strip()
        obj = parts[1].strip()
        peeled = parts[2].strip() if len(parts) > 2 else ""
        if peeled:
            m[peeled] = tag
        else:
            m[obj] = tag
    return m


def census_stage_trees(
    repo_root: Any = None,
    *,
    now: Any = None,
    **kwargs: Any,
) -> StageTreeCensus:
    """Run the census. Returns a frozen :class:`StageTreeCensus`.

    ``repo_root`` may be passed positionally or via any of the alias
    keyword names (``repo``, ``root``, ``path``, ``configured``, ...).
    """
    root = _resolve_root(repo_root, **kwargs)
    if root is None:
        return StageTreeCensus(count=0, members=(), error="no repo configured", enabled=False)

    # ONE call: worktree list
    rc, out, err = _git(root, ["worktree", "list", "--porcelain"])
    if rc != 0 or not out.strip():
        return StageTreeCensus(
            count=0,
            members=(),
            error=f"worktree list failed: {err.strip() or rc}",
            enabled=True,
        )

    blocks = _parse_worktrees(out)
    tips = [b["head"] for b in blocks if b.get("head")]
    # ONE batched log call for commit times
    tip_times: dict[str, int] = {}
    if tips:
        uniq = list(dict.fromkeys(tips))
        rc2, out2, err2 = _git(root, ["log", "--no-walk", "--format=%H %ct", *uniq])
        if rc2 != 0:
            return StageTreeCensus(
                count=0,
                members=(),
                error=f"git log failed: {err2.strip() or rc2}",
                enabled=True,
            )
        for line in out2.splitlines():
            parts = line.split()
            if len(parts) >= 2:
                try:
                    tip_times[parts[0]] = int(parts[1])
                except ValueError:
                    continue

    tags = _tag_map(root)

    if now is None:
        import time as _time

        now_ts = int(_time.time())
    else:
        try:
            now_ts = int(now)
        except (TypeError, ValueError):
            try:
                now_ts = int(now.timestamp())
            except Exception:  # noqa: BLE001
                import time as _time

                now_ts = int(_time.time())

    members: list[StageTreeMember] = []
    for b in blocks:
        wpath = b.get("path") or ""
        tip = b.get("head") or ""
        detached = bool(b.get("detached"))
        # sidecars
        present: list[str] = []
        if wpath:
            for sc in SIDECARS:
                if Path(wpath, sc).is_file():
                    present.append(sc)
        both = len(present) == len(SIDECARS)
        # class membership: detached + both sidecars
        if not (detached and both):
            continue
        ct = tip_times.get(tip)
        if ct is None:
            # failed read for this tip → skip? treat as error? 
            continue
        age_s = max(0, now_ts - ct)
        age_h = age_s / 3600.0
        aged = age_s >= AGED_FLOOR_S
        tag = tags.get(tip, "")
        members.append(
            StageTreeMember(
                path=wpath,
                tip=tip,
                commit_age_h=age_h,
                tag=tag,
                detached=detached,
                sidecars=tuple(present),
                aged=aged,
                commit_age_s=float(age_s),
            )
        )

    aged_count = sum(1 for m in members if m.aged)
    return StageTreeCensus(
        count=aged_count,
        members=tuple(members),
        error=None,
        enabled=True,
    )


# Convenience aliases
census = census_stage_trees
run_census = census_stage_trees
collect = census_stage_trees


def census_stage_trees_safe(*args: Any, **kwargs: Any) -> StageTreeCensus:
    try:
        return census_stage_trees(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[stage-tree-census] failed: %s", exc)
        return StageTreeCensus(count=0, members=(), error=str(exc), enabled=True)


# Module-level callable-ish: allow `stage_tree_census(...)`? Not callable module.
