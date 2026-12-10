"""C3 — the ROOT PROBE failure must fail CLOSED (no fail-open at a subdir cwd).

``git rev-parse --show-toplevel`` failing (a timeout, a locked index, a
``GIT_DIR`` oddity) made the guard fall back to the CWD, evaluate adoption
against a SUBDIRECTORY, find it non-adopting and ALLOW — a transient probe
failure silently disabled the only daemon-side leak-prevention layer
(code-review C3).  The design table requires a REFUSE when the root cannot
be determined; the ONE exception is a cwd that is ITSELF an adopting root
(there the activation predicate can still be evaluated).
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
    spec = importlib.util.spec_from_file_location("ephemeral_leak_gate_under_test_c3", GATE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mod = _load()


def _git(repo: Path, *args) -> None:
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
    assert proc.returncode == 0, proc.stderr


def _adopting_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "latest")
    (repo / ".agents").mkdir()
    (repo / ".agents" / "x.md").write_text("hi\n", encoding="utf-8")
    (repo / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
    _git(repo, "add", ".agents/x.md", ".gitignore")
    _git(repo, "config", "user.email", "t@t.com")
    _git(repo, "config", "user.name", "t")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


@pytest.fixture
def failing_probe(monkeypatch):
    """Make the ROOT PROBE fail (the other git calls behave normally)."""
    original = mod._run_git

    def _failing(args, cwd, env=None, timeout=mod.GIT_TIMEOUT_S):
        if list(args)[1:3] == ["rev-parse", "--show-toplevel"]:
            return mod.GitResult(returncode=-1, error="probe-timeout")
        return original(args, cwd, env, timeout)

    monkeypatch.setattr(mod, "_run_git", _failing)
    return _failing


def test_a_failing_probe_at_a_subdir_cwd_refuses(tmp_path, failing_probe):
    """The measured bypass: cwd=<repo>/sub with a failing probe ALLOWED."""
    repo = _adopting_repo(tmp_path)
    sub = repo / "sub"
    sub.mkdir()
    refusal = mod.check("git commit -m x", cwd=str(sub))
    assert refusal is not None, (
        "the guard ALLOWED with an unverified root — the fail-open is back"
    )
    assert "cannot verify index" in refusal


def test_a_failing_probe_at_the_adopting_root_is_pinned_to_the_table(tmp_path, failing_probe):
    """The ONE exception: the cwd IS an adopting root — the activation
    predicate can be evaluated, so the guard proceeds normally."""
    repo = _adopting_repo(tmp_path)
    mirror = repo / ".ephemeral" / "raw"
    mirror.mkdir(parents=True)
    (mirror / "x.txt").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "-f", ".ephemeral/raw/x.txt")
    refusal = mod.check("git commit -m x", cwd=str(repo))
    # the guard evaluated the delta and refused on the MERGED path — NOT with
    # "cannot verify index" (the root was the adopting root itself)
    assert refusal is not None, "the staged mirror path was committed"
    assert "cannot verify index" not in refusal, (
        "the adopting-root case took the unverified-root refusal"
    )


def test_red_proof_the_refusal_can_be_removed(tmp_path, monkeypatch):
    """RED: with the C3 refusal removed the subdir case ALLOWS again."""
    repo = _adopting_repo(tmp_path)
    sub = repo / "sub"
    sub.mkdir()
    original = mod._run_git

    def _failing(args, cwd, env=None, timeout=mod.GIT_TIMEOUT_S):
        if list(args)[1:3] == ["rev-parse", "--show-toplevel"]:
            return mod.GitResult(returncode=-1, error="probe-timeout")
        return original(args, cwd, env, timeout)

    monkeypatch.setattr(mod, "_run_git", _failing)
    # the mutation: the unverified-root refusal removed
    source = GATE_PATH.read_text(encoding="utf-8")
    mutated = source.replace(
        "    if ctx.root_unverified and not _adopting_root and not _repo_creating:",
        "    if False:  # MUTATION: the C3 refusal removed",
        1,
    )
    assert mutated != source, "the C3 refusal anchor moved"
    import types

    mutant = types.ModuleType("leak_gate_mutant_c3")
    mutant.__file__ = str(GATE_PATH)
    sys.modules["leak_gate_mutant_c3"] = mutant
    exec(compile(mutated, str(GATE_PATH), "exec"), mutant.__dict__)
    # the mutant shares the ORIGINAL module's _run_git patch? no — patch it
    original_run = mutant._run_git

    def _mutant_failing(args, cwd, env=None, timeout=mod.GIT_TIMEOUT_S):
        if list(args)[1:3] == ["rev-parse", "--show-toplevel"]:
            return mutant.GitResult(returncode=-1, error="probe-timeout")
        return original_run(args, cwd, env, timeout)

    mutant._run_git = _mutant_failing
    refusal = mutant.check("git commit -m x", cwd=str(sub))
    assert refusal is None, (
        "the mutation no longer allows — the RED proof is stale"
    )
