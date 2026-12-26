"""Smoke tests for the stage-tree census (M3a)."""

from __future__ import annotations

import time

import pytest

from daemon.services.disk_watchdog import liveness
from daemon.services.disk_watchdog.stage_tree_census import census_stage_trees


def test_content_defined(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    import subprocess, os
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
    (repo / "README").write_text("hi")
    subprocess.run(["git", "add", "README"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=repo, check=True)
    subprocess.run(["git", "tag", "v1.0.0"], cwd=repo, check=True)
    subprocess.run(["git", "checkout", "-q", "--detach", "v1.0.0"], cwd=repo, check=True)
    (repo / "dist").mkdir(parents=True)
    (repo / "frontend/dist/frontend/browser").mkdir(parents=True)
    (repo / "dist/ensemble-prod.build-provenance.json").write_text("{}")
    (repo / "frontend/dist/frontend/browser/index.html.build-provenance.json").write_text("{}")
    r = census_stage_trees(repo_root=repo)
    assert len(r.members) == 1
    assert r.members[0].detached is True
    assert r.members[0].sidecars


def test_aged_floor(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    import subprocess
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
    (repo / "README").write_text("hi")
    subprocess.run(["git", "add", "README"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=repo, check=True)
    subprocess.run(["git", "tag", "v1.0.0"], cwd=repo, check=True)
    subprocess.run(["git", "checkout", "-q", "--detach", "v1.0.0"], cwd=repo, check=True)
    (repo / "dist").mkdir(parents=True)
    (repo / "frontend/dist/frontend/browser").mkdir(parents=True)
    (repo / "dist/ensemble-prod.build-provenance.json").write_text("{}")
    (repo / "frontend/dist/frontend/browser/index.html.build-provenance.json").write_text("{}")
    now = int(time.time()) + 25 * 3600
    r = census_stage_trees(repo_root=repo, now=now)
    assert r.count == 1
    r2 = census_stage_trees(repo_root=repo, now=int(time.time()) + 23 * 3600)
    assert r2.count == 0


def test_failed_read():
    r = census_stage_trees(repo_root="/tmp/does-not-exist-xyz")
    assert r.count == 0
    assert r.error


def test_roster():
    assert "ensemble_disk_watchdog_aged_stage_trees" in liveness.GAUGE_ROSTER
    assert "ensemble_disk_watchdog_work_due" in liveness.GAUGE_ROSTER
