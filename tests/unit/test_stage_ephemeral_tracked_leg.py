"""T7.3 — the STAGE-time standing-L2 leg: a TRACKED `.ephemeral/` path
refuses the stage (exit 78).

The `.ephemeral/` mirror is ignored by construction, but an ignore rule
neither untracks nor prevents a later force-add (the `test-results/` trap:
40 tracked files despite `.gitignore:68`).  The mirror is regenerable
evidence, not release payload — so the stage REFUSES when a `.ephemeral/`
path is tracked.  This is the stage-time half of the standing L2 leg (the
pytest half runs on every gate run).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
STAGE = REPO_ROOT / "scripts" / "upgrade" / "stage.sh"
UPGRADE_DIR = REPO_ROOT / "scripts" / "upgrade"


def _scratch_repo(tmp_path: Path) -> Path:
    """A scratch checkout with the stage scripts copied in (REPO_ROOT = it)."""
    repo = tmp_path / "repo"
    (repo / "scripts" / "upgrade").mkdir(parents=True)
    for name in ("stage.sh", "lib.sh", "executor_family.sh"):
        shutil.copy2(UPGRADE_DIR / name, repo / "scripts" / "upgrade" / name)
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

    git("init", "-q", "-b", "latest")
    (repo / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
    git("add", ".gitignore")
    git("config", "user.email", "t@t.com")
    git("config", "user.name", "t")
    git("commit", "-q", "-m", "init")
    git("tag", "v0.0.1")
    return repo


def _stage(repo: Path, version: str = "v0.0.1") -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": str(repo / ".gitconfig"),
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "HOME": str(repo),
        "GOMODCACHE": "/home/nea/go/pkg/mod",
        "GOCACHE": "/home/nea/.cache/go-build",
    }
    return subprocess.run(
        ["bash", str(repo / "scripts" / "upgrade" / "stage.sh"), "--skip-build"],
        cwd=str(repo),
        capture_output=True,
        text=True,
        # the scratch tree IS the demo target by default — acknowledge it
        # (the guard that refuses the demo target runs before our leg)
        # ENSEMBLE_STAGE_MIN_AVAIL_BYTES=1 — the leg under test is the
        # tracked-.ephemeral refusal, NOT the stage headroom gate (which
        # would otherwise refuse this host at ~10 GiB free, below the
        # 12 GiB default); set explicitly so the arm exercises past the
        # gate exactly as before the gate existed.
        env={**env, "VERSION": version, "ENSEMBLE_INSTALL_DEMO": "1",
             "ENSEMBLE_STAGE_MIN_AVAIL_BYTES": "1"},
        check=False,
        timeout=60,
    )


def test_a_tracked_ephemeral_path_refuses_the_stage(tmp_path):
    repo = _scratch_repo(tmp_path)
    mirror = repo / ".ephemeral" / "raw"
    mirror.mkdir(parents=True)
    (mirror / "canary.txt").write_text("canary\n", encoding="utf-8")
    # force-add it — the ignore rule does not prevent a tracked mirror
    subprocess.run(
        ["git", "add", "-f", ".ephemeral/raw/canary.txt"],
        cwd=str(repo),
        capture_output=True,
        check=True,
        env={
            **os.environ,
            "GIT_CONFIG_GLOBAL": str(repo / ".gitconfig"),
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "HOME": str(repo),
        "GOMODCACHE": "/home/nea/go/pkg/mod",
        "GOCACHE": "/home/nea/.cache/go-build",
        },
    )
    result = _stage(repo)
    assert result.returncode == 78, (
        f"the stage did not refuse the tracked mirror (rc={result.returncode})"
    )
    assert "tracked .ephemeral/" in (result.stdout + result.stderr), (
        "the refusal must name the tracked mirror"
    )
    assert ".ephemeral/raw/canary.txt" in (result.stdout + result.stderr), (
        "the refusal must name the offending path verbatim"
    )


def test_a_clean_tree_passes_the_leg(tmp_path):
    repo = _scratch_repo(tmp_path)
    result = _stage(repo)
    combined = result.stdout + result.stderr
    assert "tracked .ephemeral/" not in combined, (
        "the standing-L2 leg fired on a clean tree"
    )
    # the stage may refuse LATER (the tip-identity guard on a scratch repo) —
    # what matters is that the L2 leg did not fire
    assert result.returncode != 78 or "tracked .ephemeral/" not in combined
