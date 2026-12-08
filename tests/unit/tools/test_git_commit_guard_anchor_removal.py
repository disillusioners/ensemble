"""NEW-C2 — removing the worktree anchor must NOT switch the guard off.

``git rm -r .agents/`` (or ``rm -rf .agents``) removes the anchor
DIRECTORY.  A worktree-only anchor predicate then reports the checkout
as NON-ADOPTING — the guard goes FULLY INERT for the very commit that
empties the committed tree (and the escalation commits ``.ephemeral/x``
at HEAD).

BL-1's condition (i) therefore counts the anchor when EITHER the
worktree directory exists (a fresh, uncommitted project) OR the
COMMITTED tree carries a ``.agents/`` entry (the anchor was removed).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from daemon.services import ephemeral_leak_gate as ELG  # noqa: E402
from tests.unit.tools.ephemeral_guard_matrix_helpers import (  # noqa: E402
    git,
    make_repo,
)


def _committed_agents_count(repo: Path) -> int:
    out = git(repo, "ls-tree", "-r", "--name-only", "HEAD").stdout
    return len([ln for ln in out.splitlines() if ln.startswith(".agents/")])


def test_the_committed_tree_keeps_the_checkout_adopting(tmp_path):
    """NEW-C2 (i): the COMMITTED tree carries the anchor."""
    repo = make_repo(tmp_path)
    assert _committed_agents_count(repo) > 0
    assert ELG.checkout_is_adopting(str(repo)) is True


def test_removing_the_worktree_anchor_does_not_switch_the_guard_off(tmp_path):
    """NEW-C2: after ``git rm -r .agents/`` the checkout is STILL adopting
    (the committed tree carries the anchor) — so the mass-deletion commit
    is REFUSED instead of emptying the tree."""
    repo = make_repo(tmp_path)
    git(repo, "rm", "-r", ".agents")
    assert not (repo / ".agents").exists(), "the fixture must remove the anchor"
    assert ELG.checkout_is_adopting(str(repo)) is True, (
        "RED signature: the checkout stopped being adopting once the anchor "
        "was removed — the guard switches OFF for the emptying commit"
    )
    refusal = ELG.check("git commit -m z", cwd=str(repo))
    assert refusal is not None, (
        "RED signature: the mass-deletion commit was ALLOWED — the committed "
        "tree can be emptied"
    )
    assert "the entire .agents tree would be deleted" in refusal, refusal


def test_the_worktree_removal_shape_is_refused_too(tmp_path):
    """NEW-C2: ``rm -rf .agents ; git add -A ; commit`` ⇒ REFUSED."""
    repo = make_repo(tmp_path)
    shutil.rmtree(repo / ".agents")
    git(repo, "add", "-A")
    refusal = ELG.check("git commit -m z", cwd=str(repo))
    assert refusal is not None, (
        "RED signature: the worktree-removal mass deletion was ALLOWED"
    )


def test_a_fresh_uncommitted_agents_project_stays_adopting(tmp_path):
    """NEW-C2: the OR keeps a FRESH project working — a worktree ``.agents/``
    with nothing committed yet is still adopting."""
    repo = make_repo(tmp_path, name="fresh")
    git(repo, "rm", "-r", ".agents")
    git(repo, "commit", "-q", "-m", "drop the anchor")
    (repo / ".agents").mkdir()
    (repo / ".agents" / "new.md").write_text("new\n", encoding="utf-8")
    assert _committed_agents_count(repo) == 0, "the fixture must have no committed anchor"
    assert ELG.checkout_is_adopting(str(repo)) is True, (
        "RED signature: a fresh uncommitted .agents/ project stopped being "
        "adopting — the OR branch is broken"
    )


def test_a_non_agents_checkout_is_still_not_adopting(tmp_path):
    """NEW-C2: the OR must not make an unrelated checkout adopting."""
    repo = tmp_path / "plain"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@t.com")
    git(repo, "config", "user.name", "t")
    (repo / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
    git(repo, "add", ".gitignore")
    git(repo, "commit", "-q", "-m", "init")
    assert ELG.checkout_is_adopting(str(repo)) is False
