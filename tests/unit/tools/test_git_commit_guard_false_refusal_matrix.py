"""False-refusal matrix — every LEGITIMATE shape must be ALLOWED.

Round-3 A4/A5/A6/A10 + the reviewer's durable-shape probe + the tester's
false-refusal probe: the guard must never refuse honest work.  Every shape
below is ALLOWED in an ADOPTING checkout.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from daemon.services import ephemeral_leak_gate as ELG  # noqa: E402
from tests.unit.tools.ephemeral_guard_matrix_helpers import (  # noqa: E402
    make_repo,
)

#: The reviewer's 11 DURABLE shapes (the legitimate `.agents/` work).
REVIEWER_DURABLE_SHAPES = [
    "git add -- .agents/shared/context.md",
    "git add -- .agents/shared/planning/feature-x/plan-overview.md",
    "git add -- .agents/shared/planning/feature-x/decisions.md",
    "git add -- .agents/tester/PACKS.md",
    "git add -- .agents/tester/LESSONS/2026-12-08-note.md",
    "git add -- .agents/tester/RESULTS/2026-12-08-verdict.md",
    "git add -- .agents/devops/notes/2026-12-08 deploy run.md",
    "git add -- .agents/reviewer/notes.md",
    "git add -- .agents/shared/planning/feature-x/plan with spaces.md",
    "git add -- .agents/shared/planning/feature-x/résumé–notes.md",
    "git add -- .agents/README.md",
]

#: The tester's legitimate `.agents/` shapes (durable, dated, nested).
TESTER_SHAPES = [
    "git add -- .agents/shared/planning/feature-x/test-strategy.md",
    "git add -- .agents/shared/planning/feature-x/review/approval.md",
    "git add -- .agents/dev-notes/scratch idea.md",
    "git add -- .agents/shared/metrics/tool-categories.json",
    "git add -- .agents/shared/conventions.md",
    "git add -- .agents/coder/memory.md",
    "git add -- .agents/leader/rule.md",
    "git add -- .agents/sonic-leader/workflow.md",
    "git add -- .agents/project-manager/soul.md",
]

#: The sweeping / commit shapes the reviewer measured as ALLOW.
SWEEP_SHAPES = [
    "git add -A",
    "git add .",
    "git add .agents",
    "git add .agents/",
    "git add -A .agents",
    "git commit -m x",
    "git commit -am x",
    "git commit -m x -- .agents/shared/context.md",
]

#: The READ-ONLY forms (inert by design).
READ_ONLY_SHAPES = [
    "git status",
    "git diff",
    "git log --oneline -3",
    "git ls-files",
    "timeout 60 git status",
]

#: The quoted-prose shapes (A10): a mention is DATA, never an execution.
QUOTED_PROSE_SHAPES = [
    "echo 'run `git commit -m x` later'",
    "echo 'use $(git commit) here'",
    "grep -rn '`git commit`' .agents/",
    "cat <<'EOF'\nUse `git commit -m x` to commit.\nEOF",
]

#: The path-spec-magic exclusions (A5) — an exclusion is never a path.
EXCLUDE_SHAPES = [
    "git add -A -- ':(exclude).ephemeral/**'",
    "git add . ':(exclude).ephemeral'",
    "git add -A -- ':!.ephemeral'",
    "git add -A -- ':!.ephemeral/**'",
]

#: The non-git / repo-creating shapes.
MISC_SHAPES = [
    "timeout 60 pytest -k commit",
    'echo "git commit"',
    "env A=1 git commit -m z",
    "env -u FOO git commit -m z",
    "env -- git commit -m z",
    "env -- A=1 git commit -m z",
    "export FOO=bar; git commit -m z",
    "env -S '-- git commit -m z'",
    "$(which git)-wrapper commit -m z",
    "git stash",
    "git stash pop",
    "git stash push -m x",
    "git init",
    "git clone https://example.invalid/x.git foo",
    "git rev-parse --show-toplevel",
]


@pytest.mark.parametrize(
    "command",
    REVIEWER_DURABLE_SHAPES
    + TESTER_SHAPES
    + SWEEP_SHAPES
    + READ_ONLY_SHAPES
    + QUOTED_PROSE_SHAPES
    + EXCLUDE_SHAPES
    + MISC_SHAPES,
)
def test_the_legitimate_shape_is_allowed(tmp_path, command):
    """Every legitimate shape ⇒ ALLOW (no refusal, no string)."""
    repo = make_repo(tmp_path)
    refusal = ELG.check(command, cwd=str(repo))
    assert refusal is None, (
        f"RED signature: a legitimate shape was REFUSED: {command} -> {refusal}"
    )


def test_an_untracked_stray_does_not_block_an_unrelated_add(tmp_path):
    """A6: an untracked stray under ``.agents/`` is NOT in the commit."""
    repo = make_repo(tmp_path)
    stray = repo / ".agents" / "tester" / "RESULTS" / "raw" / "u.txt"
    stray.parent.mkdir(parents=True, exist_ok=True)
    stray.write_text("stray\n", encoding="utf-8")
    refusal = ELG.check(
        "git add -- .agents/shared/context.md", cwd=str(repo)
    )
    assert refusal is None, (
        f"RED signature: an untracked stray blocked an unrelated add: {refusal}"
    )


def test_an_untracked_stray_does_not_block_an_unrelated_commit(tmp_path):
    """A6: the same stray does not block a plain commit either."""
    repo = make_repo(tmp_path)
    stray = repo / ".agents" / "tester" / "RESULTS" / "raw" / "u.txt"
    stray.parent.mkdir(parents=True, exist_ok=True)
    stray.write_text("stray\n", encoding="utf-8")
    (repo / ".agents" / "shared").mkdir(parents=True, exist_ok=True)
    (repo / ".agents" / "shared" / "context.md").write_text("ctx\n", encoding="utf-8")
    from tests.unit.tools.ephemeral_guard_matrix_helpers import git

    git(repo, "add", ".agents/shared/context.md")
    refusal = ELG.check("git commit -m x", cwd=str(repo))
    assert refusal is None, (
        f"RED signature: an untracked stray blocked an unrelated commit: {refusal}"
    )


class TestRepoCreatingChains:
    """A4 (chain) + the adoption-status claim."""

    def test_a_chain_whose_first_call_creates_the_repo_is_allowed(self, tmp_path):
        """A4: ``cd <dir> && git init -q && git add -A && git commit -m x``
        runs fine outside a repo — it must NOT be refused (the ROOT PROBE
        cannot resolve a repository that does not exist YET)."""
        plain = tmp_path / "not-a-repo"
        plain.mkdir()
        refusal = ELG.check(
            f"cd {plain} && git init -q && git add -A && git commit -m x",
            cwd=str(plain),
        )
        assert refusal is None, (
            f"RED signature: the repo-creating chain was REFUSED: {refusal}"
        )

    def test_a_clone_chain_is_allowed(self, tmp_path):
        target = make_repo(tmp_path, name="clone-target")
        plain = tmp_path / "clone-cwd"
        plain.mkdir()
        refusal = ELG.check(
            f"cd {plain} && git clone {target} sub && git add -A && git commit -m x",
            cwd=str(plain),
        )
        assert refusal is None, (
            f"RED signature: the clone chain was REFUSED: {refusal}"
        )

    def test_the_root_unverified_refusal_does_not_claim_adoption(self, tmp_path):
        """A4: the refusal must not assert an adoption status for a
        directory that is not a checkout."""
        plain = tmp_path / "plain"
        plain.mkdir()
        refusal = ELG.check("git commit -m x", cwd=str(plain))
        assert refusal is not None, (
            "RED signature: a git commit outside any checkout was ALLOWED"
        )
        assert "adoption" not in refusal.lower(), (
            "RED signature: the refusal asserts an adoption status for a "
            f"directory that is not a checkout: {refusal}"
        )
