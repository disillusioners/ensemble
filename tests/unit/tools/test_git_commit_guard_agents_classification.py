"""F1 — the guard must CLASSIFY every `.agents/` path against the ACTIVE
manifest classes (and refuse the ephemeral-class ones with their class id).

The tester CRITICAL: ``check()`` never called the classifier — the manifest
was consumed only for the refusal TOKEN and the fail-closed flag, and rule
(8) was a literal first-segment test.  So an ephemeral-shaped file under
``.agents/`` was ALLOWED and landed in HEAD while the classifier called it
ephemeral.

The rules here:
  * the tester's exact repro — ``git add .agents/tester/RESULTS/2026-12-08-
    foo/raw/y.txt`` ⇒ REFUSED, with the class id in the refusal;
  * a DURABLE `.agents/` path ⇒ allowed;
  * a PENDING-class path ⇒ allowed (a pending row never refuses);
  * an UNPARSEABLE manifest ⇒ fail CLOSED for `.agents/` too (rule 9);
  * the `.ephemeral/**` hard rule stays MANIFEST-INDEPENDENT.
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
    spec = importlib.util.spec_from_file_location("ephemeral_leak_gate_under_test_f1", GATE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mod = _load()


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


def _adopting_repo(tmp_path: Path, *, project_manifest: str | None = None) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "latest")
    (repo / ".agents" / "shared").mkdir(parents=True)
    (repo / ".agents" / "tester").mkdir(parents=True)
    (repo / ".agents" / "tester" / "PACKS.md").write_text("packs\n", encoding="utf-8")
    (repo / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
    if project_manifest is None:
        # a project layer that RE-CLASSIFIES one class (the overlay surface)
        project_manifest = (
            'version: "1.0.0"\nclasses:\n'
            "  - id: tester_results_raw\n"
            "    class: durable\n"
            "    description: overridden by the project layer\n"
        )
    (repo / ".agents" / "shared" / "ephemeral-manifest.yaml").write_text(
        project_manifest, encoding="utf-8"
    )
    _git(repo, "add", "-A")
    _git(repo, "config", "user.email", "t@t.com")
    _git(repo, "config", "user.name", "t")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


def test_the_tester_repro_is_refused(tmp_path):
    """F1's exact repro: the staged ephemeral-shaped path is refused and the
    refusal names the CLASS."""
    repo = _adopting_repo(tmp_path, project_manifest=None)
    target = repo / ".agents" / "tester" / "RESULTS" / "2026-12-08-foo" / "raw"
    target.mkdir(parents=True)
    (target / "y.txt").write_text("y\n", encoding="utf-8")
    refusal = mod.check("git add .agents/tester/RESULTS/2026-12-08-foo/raw/y.txt", cwd=str(repo))
    assert refusal is not None, "the tester's repro was ALLOWED — F1 is open"
    assert "class:" in refusal, "the refusal must carry the class id"
    # the class id is the CLASSIFIER's own verdict for that path
    from daemon.services.ephemeral_manifest import (
        classify_path_detailed,
        load_default_manifest,
    )
    durability, class_id, _pending = classify_path_detailed(
        str(target / "y.txt"), load_default_manifest()
    )
    assert durability == "ephemeral", "the fixture path is not ephemeral-class"
    assert class_id in refusal, (
        f"the offending class must be named verbatim (expected {class_id!r})"
    )
    assert "y.txt" in refusal, "the offending path must be named verbatim"


def test_a_durable_agents_path_is_allowed(tmp_path):
    """A DURABLE `.agents/` path (the pack registry) is not a leak."""
    repo = _adopting_repo(tmp_path, project_manifest=None)
    refusal = mod.check("git add .agents/tester/PACKS.md", cwd=str(repo))
    assert refusal is None, f"a durable path was refused: {refusal}"


def test_a_pending_class_path_is_allowed(tmp_path):
    """A PENDING class row never refuses (it is durable + pending)."""
    repo = _adopting_repo(tmp_path, project_manifest=None)
    pending = repo / ".agents" / "shared" / "metrics" / "tool-categories.json"
    pending.parent.mkdir(parents=True, exist_ok=True)
    pending.write_text("{}\n", encoding="utf-8")
    refusal = mod.check("git add .agents/shared/metrics/tool-categories.json", cwd=str(repo))
    assert refusal is None, f"a pending-class path was refused: {refusal}"


def test_an_unparseable_manifest_fails_closed_for_agents_too(tmp_path):
    """Rule 9 kept: a manifest that cannot be read leaves no vocabulary, so
    an anchored commit DELTA is refused."""
    repo = _adopting_repo(tmp_path, project_manifest="version: \"1.0.0\"\nclasses: [ this is not yaml\n")
    # stage the path with the REAL git (the guard would refuse the add) so
    # the DELTA carries an anchored path
    target = repo / ".agents" / "tester" / "RESULTS" / "raw"
    target.mkdir(parents=True)
    (target / "y.txt").write_text("y\n", encoding="utf-8")
    _git(repo, "add", "-f", ".agents/tester/RESULTS/raw/y.txt")
    refusal = mod.check("git commit -m x", cwd=str(repo))
    assert refusal is not None, "an unparseable manifest was allowed"
    assert "manifest" in refusal.lower()


def test_the_ephemeral_hard_rule_stays_manifest_independent(tmp_path):
    """The `.ephemeral/**` hard rule does not depend on the manifest."""
    repo = _adopting_repo(tmp_path, project_manifest=None)
    mirror = repo / ".ephemeral" / "raw"
    mirror.mkdir(parents=True)
    (mirror / "x.txt").write_text("x\n", encoding="utf-8")
    refusal = mod.check("git add .ephemeral/raw/x.txt", cwd=str(repo))
    assert refusal is not None, "the manifest-independent hard rule did not fire"
    assert "class: ephemeral" in refusal


def test_the_project_layer_override_is_honoured(tmp_path):
    """The overlay is the ACTIVE vocabulary: a class the project layer
    re-classifies as DURABLE is not refused."""
    repo = _adopting_repo(tmp_path)  # the project layer overrides tester_results_nonmd
    target = repo / ".agents" / "tester" / "RESULTS" / "raw"
    target.mkdir(parents=True)
    (target / "y.txt").write_text("y\n", encoding="utf-8")
    refusal = mod.check("git add .agents/tester/RESULTS/raw/y.txt", cwd=str(repo))
    assert refusal is None, (
        f"the project layer's DURABLE override was ignored: {refusal}"
    )
