"""F2 (first half) — the STAGING verbs: a staged `.ephemeral/` path must be
refused AT STAGING, even when the commit verb is not in the same command.

The tester CRITICAL: ``git update-index --add .ephemeral/...`` was ALLOWED —
the detector is lexical and ``update-index`` / ``apply --index`` /
``read-tree --prefix`` / ``add --pathspec-from-file`` contribute no paths, so
a full committed leak took two guard-silent calls.  These verbs are now
INDEX-MUTATING and their paths are read from the files they name.

``commit-tree`` is already refused outright (the plumbing rule);
``update-ref`` is recorded in the ledger (it writes a REF, not an index).
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
GATE_PATH = REPO_ROOT / "daemon" / "services" / "ephemeral_leak_gate.py"
GUARD_PATH = REPO_ROOT / "daemon" / "tools" / "_git_commit_guard.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mod = _load("ephemeral_leak_gate_under_test_f2", GATE_PATH)
guard = _load("git_commit_guard_under_test_f2", GUARD_PATH)


def _git(repo: Path, *args, check: bool = True) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": str(repo / ".gitconfig"),
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "HOME": str(repo),
        "GOMODCACHE": "/home/nea/go/pkg/mod",
        "GOCACHE": "/home/nea/.cache/go-build",
    }
    proc = subprocess.run(
        ["git", *args], cwd=str(repo), capture_output=True, text=True, env=env, check=False
    )
    if check:
        assert proc.returncode == 0, proc.stderr
    return proc


def _adopting_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "latest")
    (repo / ".agents" / "shared").mkdir(parents=True)
    (repo / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
    (repo / ".agents" / "shared" / "ephemeral-manifest.yaml").write_text(
        'version: "1.0.0"\nclasses:\n'
        '  - id: tester_results_raw\n    class: ephemeral\n    description: raw\n'
        '    path_pattern: "tester/RESULTS/raw/**"\n    regenerability_test: "re-run"\n',
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "config", "user.email", "t@t.com")
    _git(repo, "config", "user.name", "t")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


def test_update_index_add_is_refused_at_staging(tmp_path):
    repo = _adopting_repo(tmp_path)
    mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw"
    mirror.mkdir(parents=True)
    (mirror / "x.txt").write_text("x\n", encoding="utf-8")
    refusal = mod.check(
        "git update-index --add .ephemeral/tester/RESULTS/raw/x.txt", cwd=str(repo)
    )
    assert refusal is not None, "update-index --add staged a mirror path"
    assert ".ephemeral" in refusal


def test_read_tree_prefix_is_refused_at_staging(tmp_path):
    repo = _adopting_repo(tmp_path)
    refusal = mod.check("git read-tree --prefix=.ephemeral/tester/RESULTS/raw/", cwd=str(repo))
    assert refusal is not None, "read-tree --prefix wrote into the mirror"
    assert ".ephemeral" in refusal


def test_add_pathspec_from_file_is_refused_at_staging(tmp_path):
    repo = _adopting_repo(tmp_path)
    listing = repo / "listing.txt"
    listing.write_text(".ephemeral/tester/RESULTS/raw/y.txt\n", encoding="utf-8")
    refusal = mod.check(f"git add --pathspec-from-file={listing}", cwd=str(repo))
    assert refusal is not None, "a --pathspec-from-file staged a mirror path"
    assert ".ephemeral" in refusal


def test_apply_index_is_refused_at_staging(tmp_path):
    repo = _adopting_repo(tmp_path)
    mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw"
    mirror.mkdir(parents=True)
    (mirror / "z.txt").write_text("z\n", encoding="utf-8")
    patch = repo / "leak.patch"
    patch.write_text(
        "diff --git a/.ephemeral/tester/RESULTS/raw/z.txt b/.ephemeral/tester/RESULTS/raw/z.txt\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        "+++ b/.ephemeral/tester/RESULTS/raw/z.txt\n"
        "@@ -0,0 +1 @@\n"
        "+z\n",
        encoding="utf-8",
    )
    refusal = mod.check(f"git apply --index {patch}", cwd=str(repo))
    assert refusal is not None, "apply --index staged a mirror path"
    assert ".ephemeral" in refusal


def test_commit_tree_is_refused_outright(tmp_path):
    """The plumbing verb is refused outright (rule 6)."""
    repo = _adopting_repo(tmp_path)
    refusal = mod.check("git commit-tree HEAD -m x", cwd=str(repo))
    assert refusal is not None
    assert "commit-tree" in refusal or "fast-import" in refusal


def test_the_staging_verbs_are_index_mutating():
    """The detector's own classification: the staging verbs mutate the index."""
    for command in (
        "git update-index --add .agents/x.md",
        "git read-tree --prefix=.agents/",
        "git apply --index patch.diff",
        "git add --pathspec-from-file=list.txt",
    ):
        intent = guard.detect_intent(command)
        assert intent.calls, f"no call detected for {command!r}"
        assert intent.calls[0].index_mutating, f"{command!r} is not index-mutating"


def test_red_proof_the_staging_paths_are_not_read(tmp_path):
    """RED: without the file inspection the pathspec-from-file form is
    ALLOWED (the lexical view cannot see the file's contents)."""
    repo = _adopting_repo(tmp_path)
    listing = repo / "listing.txt"
    listing.write_text(".ephemeral/tester/RESULTS/raw/y.txt\n", encoding="utf-8")
    intent = guard.detect_intent(f"git add --pathspec-from-file={listing}")
    # the LEGACY behaviour: the detector saw no path at all
    assert not intent.calls[0].paths, "the legacy detector already saw the path"
    # the CURRENT behaviour: the gate reads the file and refuses
    refusal = mod.check(f"git add --pathspec-from-file={listing}", cwd=str(repo))
    assert refusal is not None, "the file inspection no longer refuses"


# ---------------------------------------------------------------------------
# I5 (code) — the pathspec commit and the `am` mbox
# ---------------------------------------------------------------------------
class TestI5PathspecCommitAndAm:
    def _adopting_repo(self, tmp_path: Path) -> Path:
        repo = tmp_path / "repo"
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "latest")
        (repo / ".agents" / "shared").mkdir(parents=True)
        (repo / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "config", "user.email", "t@t.com")
        _git(repo, "config", "user.name", "t")
        _git(repo, "commit", "-q", "-m", "init")
        return repo

    def test_a_pathspec_commit_runs_the_hard_rule_on_its_paths(self, tmp_path):
        """I5: `git commit -- .` commits the pathspec's delta — a TRACKED
        `.ephemeral/` path inside it must be refused (the worktree leg did
        not run for a pathspec commit)."""
        repo = self._adopting_repo(tmp_path)
        mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw"
        mirror.mkdir(parents=True)
        tracked = mirror / "x.txt"
        tracked.write_text("v1\n", encoding="utf-8")
        _git(repo, "add", "-f", ".ephemeral/tester/RESULTS/raw/x.txt")
        _git(repo, "commit", "-q", "-m", "track")
        tracked.write_text("v2 modified\n", encoding="utf-8")
        refusal = mod.check("git commit -- . -m x", cwd=str(repo))
        assert refusal is not None, (
            "I5 RED signature: a pathspec commit carried a tracked .ephemeral "
            "path — the pathspec delta must run the hard rule"
        )
        assert ".ephemeral" in refusal

    def test_am_inspects_the_mbox_paths(self, tmp_path):
        """I5: `git am <mbox>` — the mbox's `+++ b/<path>` lines are the
        commit's delta; a `.ephemeral/` path in the mbox is refused."""
        repo = self._adopting_repo(tmp_path)
        mbox = repo / "leak.mbox"
        mbox.write_text(
            "From nobody Mon Sep 17 00:00:00 2001\n"
            "Subject: [PATCH] leak\n"
            "\n"
            "diff --git a/.ephemeral/tester/RESULTS/raw/y.txt b/.ephemeral/tester/RESULTS/raw/y.txt\n"
            "new file mode 100644\n"
            "--- /dev/null\n"
            "+++ b/.ephemeral/tester/RESULTS/raw/y.txt\n"
            "@@ -0,0 +1 @@\n"
            "+y\n",
            encoding="utf-8",
        )
        refusal = mod.check(f"git am {mbox}", cwd=str(repo))
        assert refusal is not None, (
            "I5 RED signature: the mbox's .ephemeral path was not inspected"
        )
        assert ".ephemeral" in refusal
