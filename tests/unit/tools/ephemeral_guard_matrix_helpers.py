"""Shared fixtures for the ephemeral-split guard MATRIX tests.

The three mandatory matrices (remediation / false-refusal / bypass) share
one fixture family: an ADOPTING project checkout (the ``.agents/`` anchor +
the root-anchored ``/.ephemeral/`` ignore line) in a tmp dir, plus helpers
to stage, force-add and inspect it.

No helper writes OUTSIDE ``tmp_path`` (house rule; I-B1).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def git(repo, *args, env=None, input=None):
    """Run one git command in ``repo`` and return the CompletedProcess."""
    return subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        env=env,
        input=input,
    )


def make_repo(tmp_path, name: str = "repo", adopting: bool = True) -> Path:
    """A project checkout (adopting by default — BL-1's ONE activation)."""
    repo = Path(tmp_path) / name
    repo.mkdir(parents=True, exist_ok=True)
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@t.com")
    git(repo, "config", "user.name", "t")
    (repo / ".agents").mkdir(exist_ok=True)
    (repo / ".agents" / "x.md").write_text("hi\n")
    (repo / ".gitignore").write_text(
        "/.ephemeral/\n" if adopting else "*.pyc\n", encoding="utf-8"
    )
    git(repo, "add", ".agents/x.md", ".gitignore")
    git(repo, "commit", "-q", "-m", "init")
    return repo


def force_add(repo, path: str, content: str = "secret\n") -> None:
    """Force-add a path to the INDEX (the mirror is gitignored)."""
    blob = git(repo, "hash-object", "-w", "--stdin", input=content).stdout.strip()
    git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}")


def stage(repo, path: str, content: str = "durable\n") -> None:
    """Create + stage a DURABLE path (``.agents/…`` is not ephemeral-class)."""
    target = Path(repo) / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    git(repo, "add", path)


def head_tree(repo) -> list[str]:
    """The paths in HEAD's tree."""
    out = git(repo, "ls-tree", "-r", "--name-only", "HEAD").stdout
    return [ln for ln in out.splitlines() if ln.strip()]


def tracked_agents(repo) -> list[str]:
    """The ``.agents/`` paths in HEAD's tree."""
    return [p for p in head_tree(repo) if p.startswith(".agents/")]
