"""Remediation matrix — the guard must NEVER refuse its own fix line.

Round-3 A1/A15: a tracked ephemeral-class ``.agents/`` file (or a tracked
``.ephemeral/`` path) that is modified made the tree UNCOMMITTABLE — the
guard refused the commit AND refused every un-stage verb, including the
``git rm --cached`` it printed as the fix.

This matrix pins BOTH halves:
  * every remediation / un-stage verb on an ephemeral-class ``.agents/``
    path and on an ``.ephemeral/`` path ⇒ ALLOWED;
  * a pathspec commit EXCLUDING the stray ⇒ ALLOWED;
  * a tracked+modified stray ⇒ REFUSED, and the printed fix line —
    extracted VERBATIM from the refusal — EXECUTED in a temp repo must
    succeed and unblock the commit (the META-TEST).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from daemon.services import ephemeral_leak_gate as ELG  # noqa: E402
from tests.unit.tools.ephemeral_guard_matrix_helpers import (  # noqa: E402
    git,
    make_repo,
    stage,
)

#: An EPHEMERAL-CLASS path under ``.agents/`` (the manifest's
#: ``tester_results_raw`` class).
EPHEMERAL_CLASS_AGENTS_PATH = ".agents/tester/RESULTS/raw/x.txt"
#: A path in the ``.ephemeral/`` mirror.
EPHEMERAL_MIRROR_PATH = ".ephemeral/tester/RESULTS/raw/x.txt"

#: The seven un-stage / remediation verbs (A1's remediation family).
REMEDIATION_VERBS = [
    "git rm --cached -- {p}",
    "git rm --cached -r .agents",
    "git reset",
    "git reset HEAD -- {p}",
    "git restore --staged {p}",
    "git checkout -- {p}",
    "git update-index --force-remove {p}",
]


def _seed(repo, path: str) -> None:
    """Create + TRACK + modify + STAGE ``path`` (the tracked+modified stray).

    The modification is STAGED — that is the shape the F1 delta rule sees
    (a tracked ephemeral-class file in the commit delta).
    """
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("v1\n", encoding="utf-8")
    git(repo, "add", "-f", path)
    git(repo, "commit", "-q", "-m", "track it")
    target.write_text("v2-modified\n", encoding="utf-8")
    git(repo, "add", "-f", path)


def _extract_fix(refusal: str) -> str:
    """The fix line, VERBATIM, out of a refusal string."""
    for part in refusal.split(" — "):
        if part.startswith("fix: "):
            return part[len("fix: "):]
    raise AssertionError(f"the refusal carries no fix line: {refusal}")


@pytest.mark.parametrize("verb", REMEDIATION_VERBS)
@pytest.mark.parametrize("path", [EPHEMERAL_CLASS_AGENTS_PATH, EPHEMERAL_MIRROR_PATH])
def test_every_remediation_verb_is_allowed(tmp_path, verb, path):
    """A1/A15: the un-stage family is ALLOWED on both path families."""
    repo = make_repo(tmp_path)
    _seed(repo, path)
    command = verb.format(p=path)
    refusal = ELG.check(command, cwd=str(repo))
    assert refusal is None, (
        f"RED signature: the remediation verb was REFUSED: {command} -> {refusal}"
    )


def test_a_pathspec_commit_excluding_the_stray_is_allowed(tmp_path):
    """A1(iii): ``git commit -- <other path>`` does not carry the stray."""
    repo = make_repo(tmp_path)
    _seed(repo, EPHEMERAL_CLASS_AGENTS_PATH)
    stage(repo, ".agents/shared/context.md")
    refusal = ELG.check(
        "git commit -m y -- .agents/shared/context.md", cwd=str(repo)
    )
    assert refusal is None, (
        f"RED signature: a pathspec commit excluding the stray was REFUSED: {refusal}"
    )


def test_the_tracked_modified_stray_is_refused(tmp_path):
    """The stray itself is still refused (the rule did not weaken)."""
    repo = make_repo(tmp_path)
    _seed(repo, EPHEMERAL_CLASS_AGENTS_PATH)
    refusal = ELG.check("git commit -m x", cwd=str(repo))
    assert refusal is not None, (
        "RED signature: the tracked+modified ephemeral-class stray was ALLOWED"
    )
    assert "class: tester_results_raw" in refusal, refusal


def test_the_printed_fix_line_unblocks_the_commit(tmp_path):
    """META-TEST: the fix line, executed VERBATIM, succeeds and unblocks."""
    repo = make_repo(tmp_path)
    _seed(repo, EPHEMERAL_CLASS_AGENTS_PATH)
    stage(repo, ".agents/shared/context.md")

    refusal = ELG.check("git commit -m x", cwd=str(repo))
    assert refusal is not None, "the stray must be refused to have a fix line"
    fix = _extract_fix(refusal)
    assert fix, f"the refusal carries an EMPTY fix line: {refusal}"

    # EXECUTE THE FIX LINE VERBATIM, in the repo it names.
    proc = subprocess.run(
        fix, cwd=str(repo), shell=True, capture_output=True, text=True
    )
    assert proc.returncode == 0, (
        f"RED signature: the printed fix line FAILED to execute: {fix}\n"
        f"rc={proc.returncode} stderr={proc.stderr}"
    )

    # ... and the commit now proceeds.
    after = ELG.check("git commit -m x", cwd=str(repo))
    assert after is None, (
        f"RED signature: the commit is STILL refused after the fix line ran: {after}"
    )


def test_the_printed_fix_line_moves_the_file_to_the_mirror(tmp_path):
    """The fix line's own effect: the file lands in the mirror, the index
    entry is gone (a plain ``mv`` would leave the path tracked)."""
    repo = make_repo(tmp_path)
    _seed(repo, EPHEMERAL_CLASS_AGENTS_PATH)
    refusal = ELG.check("git commit -m x", cwd=str(repo))
    assert refusal is not None
    fix = _extract_fix(refusal)
    proc = subprocess.run(
        fix, cwd=str(repo), shell=True, capture_output=True, text=True
    )
    assert proc.returncode == 0, f"{fix}\n{proc.stderr}"
    mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw" / "x.txt"
    assert mirror.is_file(), (
        "RED signature: the fix line did not place a FILE in the mirror — "
        f"the A7-class tamper (mkdir -p on the FILE path) creates a "
        f"DIRECTORY there and the file lands INSIDE it: {mirror}"
    )
    assert mirror.read_text(encoding="utf-8") == "v2-modified\n", (
        "RED signature: the mirror copy does not carry the file's content"
    )
    assert not (repo / EPHEMERAL_CLASS_AGENTS_PATH).exists()
    in_index = git(repo, "ls-files", "--", EPHEMERAL_CLASS_AGENTS_PATH).stdout
    assert EPHEMERAL_CLASS_AGENTS_PATH not in in_index, (
        "RED signature: the fix line left the path tracked in the index"
    )


#: The reset SIDE forms (the path is given) — the addendum's propagation
#: residual: a side-form reset that touches an ephemeral-class / .ephemeral
#: path is REMEDIATION.
RESET_SIDE_FORMS = [
    "git reset --hard -- {p}",
    "git reset --mixed -- {p}",
    "git reset --soft -- {p}",
]

#: The four remediation verbs the leader's ruling scopes OUT of the N2
#: refusal (``read-tree -m -u HEAD`` is the guard's OWN index-wipe
#: remedy).
RECONCILIATION_VERBS = [
    "git stash pop",
    "git read-tree -m -u HEAD",
    "git checkout-index -f -a",
    "git checkout -b remediation-branch",
]


@pytest.mark.parametrize("verb", RESET_SIDE_FORMS)
@pytest.mark.parametrize("path", [EPHEMERAL_CLASS_AGENTS_PATH, EPHEMERAL_MIRROR_PATH])
def test_every_reset_side_form_is_allowed(tmp_path, verb, path):
    """A side-form reset that touches an ephemeral-class / .ephemeral path
    is REMEDIATION (ALLOW) — it never commits."""
    repo = make_repo(tmp_path)
    _seed(repo, path)
    command = verb.format(p=path)
    refusal = ELG.check(command, cwd=str(repo))
    assert refusal is None, (
        f"RED signature: the reset side form was REFUSED: {command} -> {refusal}"
    )


@pytest.mark.parametrize("verb", RECONCILIATION_VERBS)
def test_the_reconciliation_verbs_are_allowed_with_a_mirror_in_the_index(tmp_path, verb):
    """The four remediation verbs are ALLOWED even when the index carries
    the mirror (they remove or rewrite residue — they never commit it)."""
    repo = make_repo(tmp_path)
    _seed(repo, EPHEMERAL_MIRROR_PATH)
    refusal = ELG.check(verb, cwd=str(repo))
    assert refusal is None, (
        f"RED signature: the reconciliation verb was REFUSED: {verb} -> {refusal}"
    )


def test_the_stash_family_that_creates_a_stash_is_still_refused(tmp_path):
    """The scoping must not reopen the N2 leak: the CREATING forms with
    -a/--all are still REFUSED."""
    repo = make_repo(tmp_path)
    _seed(repo, EPHEMERAL_MIRROR_PATH)
    for command in ("git stash -a", "git stash push --all"):
        refusal = ELG.check(command, cwd=str(repo))
        assert refusal is not None, (
            f"RED signature: the stash-creating form was ALLOWED: {command}"
        )
