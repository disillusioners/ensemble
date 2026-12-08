"""The MISSING PINS for round-3's test-free fixes (A2, A8, A17, N2).

The round-3 council's diagnosis: four guard fixes shipped test-free —
exactly where the new Criticals slipped through.  Every shape below is
pinned here, and every leg was shown RED against the pre-fix code.

  A2 — the stdin-fed patch (an uninspectable body must be REFUSED);
  A8 — the unreadable / mis-resolved operand (fail CLOSED, never []);
  A17 — the two staging seams (update-index --cacheinfo, read-tree
        --prefix, in both the ``=`` and the space form);
  N2 — the stash family (-a / --all carry the mirror into the stash
        commit).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from daemon.services import ephemeral_leak_gate as ELG  # noqa: E402
from tests.unit.tools.ephemeral_guard_matrix_helpers import (  # noqa: E402
    git,
    make_repo,
)


def _stage_raw(repo) -> None:
    mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "x.txt"
    mirror.parent.mkdir(parents=True, exist_ok=True)
    mirror.write_text("raw evidence\n", encoding="utf-8")
    git(repo, "add", "-f", ".ephemeral/tester/RESULTS/raw/x.txt")


# ── A2 — the stdin-fed patch ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "command",
    [
        "git am",
        "git apply --index",
        "git apply --index -",
        "git apply -",
    ],
)
def test_a2_the_stdin_fed_patch_is_refused(tmp_path, command):
    """A2: no inspectable operand ⇒ REFUSE (the body would land in HEAD)."""
    repo = make_repo(tmp_path)
    refusal = ELG.check(command, cwd=str(repo))
    assert refusal is not None, (
        f"RED signature: the stdin-fed patch was ALLOWED: {command}"
    )
    assert "stdin" in refusal.lower() or "not inspectable" in refusal.lower(), refusal


def test_a2_the_pipe_form_is_refused(tmp_path):
    """A2: the shell pipe form (``cat <mbox> | git am``) is the same shape."""
    repo = make_repo(tmp_path)
    refusal = ELG.check("cat .ephemeral/leak.mbox | git am", cwd=str(repo))
    assert refusal is not None, (
        "RED signature: the piped mbox was ALLOWED — the leak lands in HEAD"
    )


# ── A8 — the unreadable / mis-resolved operand ─────────────────────────────


def test_a8_a_missing_pathspec_file_is_refused(tmp_path):
    repo = make_repo(tmp_path)
    refusal = ELG.check(
        "git add --pathspec-from-file=.ephemeral/missing.txt", cwd=str(repo)
    )
    assert refusal is not None, (
        "RED signature: an unreadable pathspec operand was ALLOWED (the "
        "guard read [] and failed open)"
    )
    assert "cannot read" in refusal.lower(), refusal


def test_a8_a_directory_as_a_pathspec_file_is_refused(tmp_path):
    repo = make_repo(tmp_path)
    (repo / ".ephemeral" / "dir").mkdir(parents=True, exist_ok=True)
    refusal = ELG.check(
        "git add --pathspec-from-file=.ephemeral/dir", cwd=str(repo)
    )
    assert refusal is not None, (
        "RED signature: a directory operand was ALLOWED"
    )


def test_a8_a_missing_patch_file_is_refused(tmp_path):
    repo = make_repo(tmp_path)
    refusal = ELG.check("git apply --index .ephemeral/missing.patch", cwd=str(repo))
    assert refusal is not None, (
        "RED signature: an unreadable patch operand was ALLOWED"
    )
    assert "cannot read" in refusal.lower(), refusal


def test_a8_a_missing_mbox_is_refused(tmp_path):
    repo = make_repo(tmp_path)
    refusal = ELG.check("git am .ephemeral/missing.mbox", cwd=str(repo))
    assert refusal is not None, (
        "RED signature: an unreadable mbox operand was ALLOWED"
    )
    assert "cannot read" in refusal.lower(), refusal


# ── A17 — the two staging seams ───────────────────────────────────────────


@pytest.mark.parametrize(
    "command",
    [
        "git update-index --add --cacheinfo 100644,deadbeef,.ephemeral/c.txt",
        "git update-index --add --cacheinfo 100644 deadbeef .ephemeral/c.txt",
        "git read-tree --prefix=.ephemeral/sub/ HEAD",
        "git read-tree --prefix .ephemeral/sub/ HEAD",
    ],
)
def test_a17_the_staging_seams_carry_their_path(tmp_path, command):
    """A17: both seams carry their PATH operand into the staging set."""
    repo = make_repo(tmp_path)
    refusal = ELG.check(command, cwd=str(repo))
    assert refusal is not None, (
        f"RED signature: the staging seam was ALLOWED: {command}"
    )


# ── N2 — the stash family ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "command",
    [
        "git stash -a",
        "git stash --all",
        "git stash push -a",
        "git stash push --all",
    ],
)
def test_n2_the_stash_family_is_refused(tmp_path, command):
    """N2: a stash CREATES A COMMIT OBJECT — the mirror must not ride in."""
    repo = make_repo(tmp_path)
    _stage_raw(repo)
    refusal = ELG.check(command, cwd=str(repo))
    assert refusal is not None, (
        f"RED signature: the stash form was ALLOWED: {command}"
    )
    assert "stash" in refusal.lower(), refusal
