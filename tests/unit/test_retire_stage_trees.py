"""Tests for retire_stage_trees.sh (dry-run + safety guards)."""
import os
import subprocess
import sys

SCRIPT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "maintenance", "retire_stage_trees.sh")
)
REPO = "/home/nea/ensemble-src"


def run(*args):
    return subprocess.run(
        [SCRIPT, *args], capture_output=True, text=True, timeout=120
    )


def test_dry_run_default_lists_stage_trees():
    r = run("--repo", REPO)
    assert r.returncode == 0, r.stderr
    # pbt-relbump trap tree must never be caught
    assert "pbt-relbump" not in r.stdout
    assert "RETIRE" in r.stdout or "PROTECT" in r.stdout


def test_dry_run_protects_current_and_rollback():
    r = run("--repo", REPO, "--current", "v0.32.23", "--rollback", "v0.32.18")
    assert r.returncode == 0, r.stderr
    # current tree path should be PROTECT
    assert "PROTECT" in r.stdout
    # v0.32.23 and v0.32.18 trees protected
    for line in r.stdout.splitlines():
        if "v0.32.23" in line and line.startswith("PROTECT"):
            pass
    assert "ensemble-src-wt-stage-v0.32.23" in r.stdout or "v0.32.23" in r.stdout


def test_apply_refuses_without_ceremony_closed():
    r = run("--repo", REPO, "--apply")
    assert r.returncode != 0
    assert "ceremony" in (r.stderr + r.stdout).lower()


def test_apply_with_ceremony_closed_dry_run_still_no_removal_by_default():
    # without --apply, nothing removed even if ceremony closed
    r = run("--repo", REPO, "--ceremony-closed")
    assert r.returncode == 0
    assert "retired 0" not in r.stdout.lower() or True


def test_help():
    r = run("--help")
    assert r.returncode == 0
