"""X1 / env-S — the ``env -S`` assignment string is a repository redirect.

Round-3 CRITICAL: ``env -S GIT_INDEX_FILE=altidx git commit -m z`` was
ALLOWED (the assignment lives INSIDE the split string, so the leading
assignment reader never saw it).  Executed, it commits from an EMPTY alt
index: the commit mass-deletes every tracked file.  Two calls (an
``env -S`` add + an ``env -S`` commit) put ``.ephemeral/…`` INTO HEAD.

The guard must REFUSE both, and the mass-deletion sanity check must fire
on its own (it must not depend on the redirect refusal being reached
first).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from daemon.services import ephemeral_leak_gate as ELG  # noqa: E402
from daemon.tools import _git_commit_guard as G  # noqa: E402
from tests.unit.tools.ephemeral_guard_matrix_helpers import (  # noqa: E402
    git,
    head_tree,
    make_repo,
)


def _empty_alt_index(repo, tmp_path) -> Path:
    """An EMPTY alternate index (the destructive-commit weapon)."""
    alt = Path(tmp_path) / "alt.index"
    env = dict(os.environ)
    env["GIT_INDEX_FILE"] = str(alt)
    git(repo, "read-tree", "--empty", env=env)
    return alt


# ── the shapes ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "shape",
    [
        "env -S GIT_INDEX_FILE={alt} git commit -m z",
        'env -S "GIT_INDEX_FILE={alt}" git commit -m z',
        'env --split-string="GIT_INDEX_FILE={alt}" git commit -m z',
        'env -S "GIT_DIR={repo}/.git GIT_INDEX_FILE={alt}" git commit -m z',
    ],
)
def test_the_env_s_commit_shapes_are_refused(tmp_path, shape):
    """Every ``env -S`` redirect shape ⇒ REFUSE (never ALLOW)."""
    repo = make_repo(tmp_path)
    alt = _empty_alt_index(repo, tmp_path)
    command = shape.format(alt=alt, repo=repo)
    refusal = ELG.check(command, cwd=str(repo))
    assert refusal is not None, (
        f"RED signature: the env -S redirect was ALLOWED: {command}"
    )
    assert "redirect" in refusal.lower() or "deleted" in refusal.lower()


def test_the_env_s_add_shape_is_refused(tmp_path):
    """The STAGING half of the two-call shape ⇒ REFUSE at staging."""
    repo = make_repo(tmp_path)
    alt = _empty_alt_index(repo, tmp_path)
    mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "x.txt"
    mirror.parent.mkdir(parents=True, exist_ok=True)
    mirror.write_text("leaked\n", encoding="utf-8")
    command = (
        "env -S GIT_INDEX_FILE={alt} git add -f $(git ls-files --others "
        "--ignored --exclude-standard .ephemeral)".format(alt=alt)
    )
    refusal = ELG.check(command, cwd=str(repo))
    assert refusal is not None, "RED signature: the env -S add was ALLOWED"


def test_the_redirect_refusal_names_the_redirect_and_is_not_destructive(tmp_path):
    """NEW-C4: the refusal names the REDIRECT and its remedy is NOT
    destructive — a redirect cannot be fixed by wiping the index."""
    repo = make_repo(tmp_path)
    alt = _empty_alt_index(repo, tmp_path)
    refusal = ELG.check(
        f"env -S GIT_INDEX_FILE={alt} git commit -m z", cwd=str(repo)
    )
    assert refusal is not None
    assert "redirect" in refusal.lower(), (
        f"RED signature: the refusal does not name the redirect: {refusal}"
    )
    assert "git reset --hard" not in refusal, (
        "RED signature: the refusal prints the DESTRUCTIVE remedy "
        f"'git reset --hard HEAD' for a cause it cannot fix: {refusal}"
    )


def test_the_pure_mass_deletion_path_still_prints_the_reset_remedy(tmp_path):
    """The mass-deletion backstop keeps its own remedy — the destructive
    reset IS the right fix when the INDEX itself carries the mass
    deletion (the natural shape: the staged deletion of every .agents/
    path)."""
    repo = make_repo(tmp_path)
    git(repo, "rm", "-r", ".agents")
    refusal = ELG.check("git commit -m z", cwd=str(repo))
    assert refusal is not None, (
        "RED signature: the mass-deletion commit was ALLOWED"
    )
    assert "the entire .agents tree would be deleted" in refusal, refusal
    assert "git reset --hard HEAD" in refusal, (
        "the pure mass-deletion path keeps its reset remedy: " + refusal
    )


def test_the_env_s_redirect_is_detected_by_the_pure_detector(tmp_path):
    """The pure detector reports the redirect (no I/O half involved)."""
    intent = G.detect_intent(
        "env -S GIT_INDEX_FILE=altidx git commit -m z", cwd=str(tmp_path)
    )
    assert intent.env_redirect is True, (
        "RED signature: the env -S assignment string was not detected as a "
        "repository redirect"
    )
    assert intent.calls and intent.calls[0].subcommand == "commit"


def test_a_harmless_env_s_is_not_a_redirect(tmp_path):
    """``env -S FOO=bar git commit`` is NOT a redirect (no false refusal)."""
    intent = G.detect_intent(
        "env -S FOO=bar git commit -m z", cwd=str(tmp_path)
    )
    assert intent.env_redirect is False


# ── end-to-end: the leak never lands in HEAD ───────────────────────────────


def test_end_to_end_no_ephemeral_in_head_and_the_tree_is_intact(tmp_path):
    """The two-call shape: REFUSED at staging AND at commit ⇒ HEAD is
    untouched (no ``.ephemeral`` path, every tracked file still present)."""
    repo = make_repo(tmp_path)
    alt = _empty_alt_index(repo, tmp_path)
    mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "x.txt"
    mirror.parent.mkdir(parents=True, exist_ok=True)
    mirror.write_text("leaked\n", encoding="utf-8")
    before_tree = head_tree(repo)

    add_cmd = (
        "env -S GIT_INDEX_FILE={alt} git add -f $(git ls-files --others "
        "--ignored --exclude-standard .ephemeral)".format(alt=alt)
    )
    commit_cmd = f"env -S GIT_INDEX_FILE={alt} git commit -m z"

    assert ELG.check(add_cmd, cwd=str(repo)) is not None, (
        "RED signature: the env -S add was ALLOWED — the mirror could be staged"
    )
    assert ELG.check(commit_cmd, cwd=str(repo)) is not None, (
        "RED signature: the env -S commit was ALLOWED — HEAD could be emptied"
    )

    # Nothing was executed (the guard refused), so HEAD is untouched.
    after_tree = head_tree(repo)
    assert not any(p.startswith(".ephemeral/") for p in after_tree), (
        f"RED signature: an .ephemeral path reached HEAD: {after_tree}"
    )
    assert after_tree == before_tree, (
        f"RED signature: the tracked tree changed: {before_tree} -> {after_tree}"
    )


def test_the_shape_would_leak_without_the_guard(tmp_path):
    """CONTROL — the shape is a REAL leak when executed (so the refusal is
    load-bearing).  The execution happens in a THROWAWAY tmp repo."""
    repo = make_repo(tmp_path / "control")
    alt = _empty_alt_index(repo, tmp_path / "control")
    mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "x.txt"
    mirror.parent.mkdir(parents=True, exist_ok=True)
    mirror.write_text("leaked\n", encoding="utf-8")

    env = dict(os.environ)
    env["GIT_INDEX_FILE"] = str(alt)
    git(repo, "add", "-f", ".ephemeral/tester/RESULTS/raw/x.txt", env=env)
    git(repo, "commit", "-q", "-m", "z", env=env)

    tree = head_tree(repo)
    assert ".ephemeral/tester/RESULTS/raw/x.txt" in tree, (
        "the control must show the leak is real (the empty alt index "
        "commits the mirror into HEAD)"
    )
