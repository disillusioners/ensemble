"""C2 — the DELTA-LEG PARSER (paths with spaces, non-ASCII, absolute/`..`
pathspecs and rename records) + the root-relative normalisation.

The parser used to split a ``git diff --name-status`` record on whitespace
and take the LAST token as the path — so a path carrying a SPACE lost its
prefix (``"A  .ephemeral/my file.md"`` parsed as ``("A", "file.md")``) and a
C-quoted path stayed quoted.  The hard rule reads a path's FIRST SEGMENT, so
the parser defeated it (code-review C2).

The legs now run with ``-z`` (raw, NUL-separated records — git never quotes
there) and the fallback slices the tab-separated columns and unquotes.  The
pathspec side is re-normalized against the REPO ROOT (and the call's cwd)
before the first-segment test.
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


def _load():
    spec = importlib.util.spec_from_file_location("ephemeral_leak_gate_under_test_c2", GATE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mod = _load()


# ---------------------------------------------------------------------------
# The pure parser
# ---------------------------------------------------------------------------
def test_nul_record_keeps_a_path_with_a_space():
    records = "A\0.ephemeral/my file.md\0"
    pairs = mod._parse_name_status(records, nul=True)
    assert pairs == [("A", ".ephemeral/my file.md")], (
        "the space path lost its prefix — the hard rule cannot fire"
    )


def test_nul_record_keeps_a_non_ascii_path():
    records = "A\0.ephemeral/résumé.md\0"
    pairs = mod._parse_name_status(records, nul=True)
    assert pairs == [("A", ".ephemeral/résumé.md")]


def test_nul_rename_record_takes_the_new_path():
    records = "R100\0.agents/old.md\0.ephemeral/new.md\0"
    pairs = mod._parse_name_status(records, nul=True)
    assert pairs == [("R100", ".ephemeral/new.md")], (
        "a rename's NEW path is the live one — the old path is not the leak"
    )


def test_fallback_slices_the_columns_and_unquotes():
    # git's C-quoting (non-ASCII) in the non-`-z` form
    records = 'A\t"\\346\\226\\207.md"\n'
    pairs = mod._parse_name_status(records)
    # \346\226\207 is the UTF-8 encoding of U+6587
    assert pairs == [("A", "\u6587.md")], "the C-quoted path was not unquoted"


def test_red_proof_the_whitespace_split_parser():
    """RED: the pre-C2 parser (``line.split()``) loses the space path."""
    legacy = 'A  .ephemeral/my file.md'
    pairs = mod._parse_name_status(legacy)
    # the legacy behaviour is exactly what the pre-C2 parser produced
    legacy_pairs = []
    for line in legacy.splitlines():
        parts = line.split()
        if parts:
            legacy_pairs.append((parts[0], parts[-1]))
    assert legacy_pairs == [("A", "file.md")], "the legacy shape changed"
    assert legacy_pairs != pairs, (
        "the fallback now handles the space path too — the RED proof is stale"
    )


# ---------------------------------------------------------------------------
# The pathspec normalisation (root-relative + cwd-relative)
# ---------------------------------------------------------------------------
def test_absolute_pathspec_is_normalized_against_the_root():
    root = "/tmp/fake-repo-root"
    assert mod._path_relative_to_root(f"{root}/.ephemeral/a.md", root) == ".ephemeral/a.md"
    assert mod._path_relative_to_root("./.ephemeral/a.md", root) == ".ephemeral/a.md"
    assert mod._path_relative_to_root("a/../.ephemeral/a.md", root) == ".ephemeral/a.md"


def test_pathspec_outside_the_root_keeps_its_escape():
    root = "/tmp/fake-repo-root"
    escaped = mod._path_relative_to_root("../sibling/.ephemeral/a.md", root)
    assert escaped.startswith(".."), "an escaping path must not read as inside the root"


def test_resolve_pathspec_applies_the_call_cwd():
    root = "/repo"
    assert mod._resolve_pathspec("../.ephemeral/a.md", "/repo/sub", root) == ".ephemeral/a.md"
    # a path relative to the call's cwd resolves UNDER that cwd
    assert mod._resolve_pathspec(".ephemeral/a.md", "/repo/sub", root) == "sub/.ephemeral/a.md"
    assert mod._resolve_pathspec("/repo/.ephemeral/a.md", "/repo/sub", root) == ".ephemeral/a.md"


# ---------------------------------------------------------------------------
# The live gate — a staged path with a space / non-ASCII / a rename
# ---------------------------------------------------------------------------
def _adopting_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": str(repo / ".gitconfig"),
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "HOME": str(repo),
        "GOMODCACHE": "/home/nea/go/pkg/mod",
        "GOCACHE": "/home/nea/.cache/go-build",
    }

    def git(*args):
        proc = subprocess.run(
            ["git", *args], cwd=str(repo), capture_output=True, text=True, env=env, check=False
        )
        assert proc.returncode == 0, proc.stderr
        return proc.stdout

    git("init", "-q", "-b", "latest")
    (repo / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
    (repo / ".agents" / "shared").mkdir(parents=True)
    (repo / ".agents" / "shared" / "ephemeral-manifest.yaml").write_text(
        'version: "1.0.0"\nclasses:\n'
        '  - id: tester_results_raw\n    class: ephemeral\n    description: raw\n'
        '    path_pattern: "tester/RESULTS/raw/**"\n    regenerability_test: "re-run"\n',
        encoding="utf-8",
    )
    git("add", "-A")
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "c0"],
        cwd=str(repo), capture_output=True, check=True, env=env,
    )
    return repo


def _git(repo: Path, *args) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": str(repo / ".gitconfig"),
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "HOME": str(repo),
        "GOMODCACHE": "/home/nea/go/pkg/mod",
        "GOCACHE": "/home/nea/.cache/go-build",
    }
    return subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, env=env)


def test_a_staged_path_with_a_space_is_refused(tmp_path):
    repo = _adopting_repo(tmp_path)
    mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw"
    mirror.mkdir(parents=True)
    (mirror / "my file.md").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "-f", ".ephemeral/tester/RESULTS/raw/my file.md")
    refusal = mod.check("git commit -m x", cwd=str(repo))
    assert refusal is not None, "a staged path with a SPACE was committed"
    assert ".ephemeral/tester/RESULTS/raw/my file.md" in refusal, (
        "the offending path must be named verbatim"
    )


def test_a_staged_non_ascii_path_is_refused(tmp_path):
    repo = _adopting_repo(tmp_path)
    mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw"
    mirror.mkdir(parents=True)
    (mirror / "résumé.md").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "-f", ".ephemeral/tester/RESULTS/raw/résumé.md")
    refusal = mod.check("git commit -m x", cwd=str(repo))
    assert refusal is not None, "a staged non-ASCII path was committed"
    assert "résumé.md" in refusal


def test_an_absolute_pathspec_is_refused(tmp_path):
    repo = _adopting_repo(tmp_path)
    mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw"
    mirror.mkdir(parents=True)
    target = mirror / "abs.txt"
    target.write_text("x\n", encoding="utf-8")
    refusal = mod.check(f"git add -f {target}", cwd=str(repo))
    assert refusal is not None, "an ABSOLUTE .ephemeral pathspec was allowed"
    assert ".ephemeral" in refusal


def test_a_dotdot_pathspec_from_a_subdir_is_refused(tmp_path):
    repo = _adopting_repo(tmp_path)
    mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw"
    mirror.mkdir(parents=True)
    (mirror / "up.txt").write_text("x\n", encoding="utf-8")
    sub = repo / "sub"
    sub.mkdir()
    refusal = mod.check("git add -f ../.ephemeral/tester/RESULTS/raw/up.txt", cwd=str(sub))
    assert refusal is not None, "a '..' pathspec into .ephemeral was allowed"


def test_a_rename_into_the_mirror_is_refused(tmp_path):
    repo = _adopting_repo(tmp_path)
    live = repo / ".agents" / "tester" / "RESULTS" / "raw" / "r.txt"
    live.parent.mkdir(parents=True)
    live.write_text("v1\n", encoding="utf-8")
    _git(repo, "add", "-f", ".agents/tester/RESULTS/raw/r.txt")
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "track"],
        cwd=str(repo), capture_output=True, check=True,
    )
    mirror = repo / ".ephemeral" / "tester" / "RESULTS" / "raw"
    mirror.mkdir(parents=True)
    _git(repo, "mv", ".agents/tester/RESULTS/raw/r.txt", ".ephemeral/tester/RESULTS/raw/r.txt")
    refusal = mod.check("git commit -m x", cwd=str(repo))
    assert refusal is not None, "a rename INTO the mirror was committed"
    assert ".ephemeral/tester/RESULTS/raw/r.txt" in refusal, (
        "the rename's NEW path must be named verbatim"
    )


# ---------------------------------------------------------------------------
# F7 — the pathspec MAGIC (:(glob) / :(top) / :(icase)), the '..'
# normalisation, and a relative pathspec from INSIDE the mirror
# ---------------------------------------------------------------------------
class TestF7PathspecMagic:
    def _adopting_repo(self, tmp_path: Path) -> Path:
        repo = tmp_path / "repo"
        repo.mkdir()
        env = {
            "GIT_CONFIG_GLOBAL": str(tmp_path / ".gitconfig"),
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "HOME": str(tmp_path),
        "GOMODCACHE": "/home/nea/go/pkg/mod",
        "GOCACHE": "/home/nea/.cache/go-build",
        }
        subprocess.run(["git", "init", "-q", "-b", "latest"], cwd=str(repo),
                       capture_output=True, check=True, env=env)
        (repo / ".agents").mkdir()
        (repo / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
        mirror = repo / ".ephemeral" / "raw"
        mirror.mkdir(parents=True)
        (mirror / "x.txt").write_text("x\n", encoding="utf-8")
        sub = repo / "sub"
        sub.mkdir()
        return repo, sub, env

    @pytest.mark.parametrize(
        "cwd_rel,command",
        [
            (".", "git add -f ':(glob).ephemeral/raw/x.txt'"),
            (".", "git add -f ':(top).ephemeral/raw/x.txt'"),
            (".", "git add -f ':(icase).EPHEMERAL/raw/x.txt'"),
            ("sub", "git add -f ../.ephemeral/raw/x.txt"),
            (".ephemeral", "git add -f ."),
            (".", "git add -f .agents/../.ephemeral/raw/x.txt"),
            ("sub", "cd ../.ephemeral/raw && git add -f ."),
        ],
    )
    def test_pathspec_magic_shapes_are_refused(self, tmp_path, cwd_rel, command):
        repo, sub, env = self._adopting_repo(tmp_path)
        cwd = repo / cwd_rel
        refusal = mod.check(command, cwd=str(cwd))
        assert refusal is not None, (
            f"F7 RED signature: {command!r} (cwd={cwd_rel!r}) was ALLOWED"
        )
        assert ".ephemeral" in refusal
