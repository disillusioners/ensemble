"""Contract pins for the stage-tree CLOSE GATE's KEEP-SET.

``scripts/maintenance/stage_tree_retention.py`` is the Emperor's 24 h
stage-tree retention rule as an executable runner.  This file pins the
keep-set rules that decide which stage trees SURVIVE a pass:

  (a) ``keep-role:staged`` — a version the journal shows STAGED and NOT
      PROMOTED keeps its tree, EVEN when it is older than the 24 h age gate
      (the live v0.33.9 / v0.33.11 case: two staged trees the age gate
      would have eaten).  A version a ``promote`` event names as its target
      is promoted and does NOT keep its tree.
  (b) ``keep-role:quarantined`` — a version the journal's ``quarantined``
      set names keeps its tree while it is younger than the 48 h quarantine
      floor; past the floor it falls through to the normal ladder.
  (c) ``held-by-name`` — a tree the HOUSE HOLD MARKERS name keeps its tree.
      The markers live in ``<repo>/.agents/shared/maintenance/holds/`` and
      the structured form is ``path: <absolute path>``.  A README/``.md``
      file is documentation, never a marker, and a bare path in prose is
      not a hold.
  (d) A MISSING or unparsable ``quarantined`` key is a JOURNAL PROBLEM: the
      keep-set is incomplete, the run deletes NOTHING and exits non-zero.
  (e) ``--tree`` (absolute path OR basename) scopes the population to the
      named trees only; a blanket ``--apply`` with NO selector prints a
      LOUD banner naming every tree it is about to delete.

FENCES (load-bearing)
---------------------
* EVERY fixture is a SYNTHETIC throwaway build host under pytest's
  ``tmp_path``: a bare remote, a canonical clone carrying ``origin/latest``,
  an install root whose ``releases/state.json`` is written by this file, and
  stage trees built with ``git worktree add --detach``.  The runner is
  ALWAYS invoked with EXPLICIT ``--install-root`` / ``--repo`` /
  ``--archive-root`` — its defaults point at the real host and are never
  used here.
* NO real tree is ever deleted: the apply-mode legs run against a
  ``tmp_path`` build host only.
* The hold-marker directory is created INSIDE the fixture's canonical
  repo; the repository's own ``.agents/shared/maintenance/holds/`` is never
  written by this file.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "maintenance" / "stage_tree_retention.py"
#: The script targets the 3.12 stdlib; use it when the host has it.
PYTHON = "/usr/bin/python3.12" if os.path.exists("/usr/bin/python3.12") else sys.executable
GIT = shutil.which("git") or "git"

VERDICTS = ("DELETED", "WOULD-DELETE", "KEPT", "SKIPPED", "FAILED")


def git(cwd, *args, env=None, check=True):
    """Run a git command; raise on failure so a broken fixture is loud."""
    proc = subprocess.run(
        [GIT, "-C", str(cwd), *[str(a) for a in args]],
        capture_output=True, text=True, env=env,
    )
    if check and proc.returncode != 0:
        raise AssertionError(
            f"git {' '.join(str(a) for a in args)} failed rc={proc.returncode}: {proc.stderr}"
        )
    return proc


def dated_env(when: datetime):
    """An env that pins the AUTHOR/COMMITTER date of the next git call."""
    env = os.environ.copy()
    stamp = when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    env["GIT_AUTHOR_DATE"] = stamp
    env["GIT_COMMITTER_DATE"] = stamp
    env["GIT_AUTHOR_NAME"] = "tester"
    env["GIT_AUTHOR_EMAIL"] = "tester@example.invalid"
    env["GIT_COMMITTER_NAME"] = "tester"
    env["GIT_COMMITTER_EMAIL"] = "tester@example.invalid"
    return env


def verdicts(stdout: str):
    """``{tree-name: (verdict, reason)}`` parsed out of the runner's lines."""
    out = {}
    for line in stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] in VERDICTS:
            reason = ""
            for token in parts[2:]:
                if token.startswith("reason="):
                    reason = token[len("reason="):]
            out[parts[1]] = (parts[0], reason)
    return out


class Host:
    """A FAKE build host: bare remote + canonical repo + install root + trees."""

    def __init__(self, tmp_path):
        self.tmp = Path(tmp_path)
        self.dir = self.tmp / "host"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.remote = self.tmp / "remote.git"
        self.repo = self.dir / "ensemble-src"
        self.install = self.dir / "agents-ensemble"
        self.archive = self.tmp / "archive"
        self.trees = {}

    @staticmethod
    def now():
        return datetime.now(timezone.utc)

    # -- fixture construction --------------------------------------------
    def build(self):
        subprocess.run(
            [GIT, "init", "--bare", "-b", "main", str(self.remote)],
            check=True, capture_output=True,
        )
        subprocess.run(
            [GIT, "clone", str(self.remote), str(self.repo)],
            check=True, capture_output=True,
        )
        for key, value in (
            ("user.email", "tester@example.invalid"),
            ("user.name", "tester"),
            ("commit.gpgsign", "false"),
        ):
            git(self.repo, "config", key, value)
        (self.repo / "README.md").write_text("seed\n", encoding="utf-8")
        git(self.repo, "add", "README.md")
        git(self.repo, "commit", "-m", "seed",
            env=dated_env(self.now() - timedelta(days=10)))
        git(self.repo, "push", "origin", "main")
        git(self.repo, "branch", "latest")
        git(self.repo, "push", "origin", "latest")
        return self

    def commit(self, *, age_hours=240.0, name="c"):
        """A commit whose TIME is ``age_hours`` old; returns its sha."""
        when = self.now() - timedelta(hours=age_hours)
        (self.repo / f"{name}.txt").write_text(name, encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", name, env=dated_env(when))
        return git(self.repo, "rev-parse", "HEAD").stdout.strip()

    def worktree(self, version, sha):
        """A REGISTERED stage tree (a real worktree of the canonical repo)."""
        path = self.dir / f"ensemble-src-wt-stage-{version}"
        git(self.repo, "worktree", "add", "--detach", str(path), sha)
        self.trees[version] = path
        return path

    def state(self, current="v0.33.17", previous="v0.33.16", staged=(),
               promoted=(), quarantined=(), raw=None):
        """Write ``releases/state.json`` (or a raw string when ``raw`` is given)."""
        releases = self.install / "releases"
        releases.mkdir(parents=True, exist_ok=True)
        path = releases / "state.json"
        if raw is not None:
            path.write_text(raw, encoding="utf-8")
            return path
        events = [{
            "ts": "2027-01-01T14:51:35Z",
            "event": "staged",
            "detail": (
                f"release {version} staged at "
                f"/home/nea/agents-ensemble/releases/{version} "
                "(rollback_safe=true source=explicit=true) — awaiting ceremony"
            ),
        } for version in staged]
        events += [{
            "ts": "2027-01-02T07:11:35Z",
            "event": "promote",
            "detail": (
                f"forward flip via rollback vehicle → {version} "
                "(displaced v0.33.9; short re-gate green)"
            ),
            "provenance": {"target": version},
        } for version in promoted]
        path.write_text(
            json.dumps({
                "current": current, "previous": previous,
                "quarantined": list(quarantined), "history": events,
            }),
            encoding="utf-8",
        )
        return path

    def hold_marker(self, name, body):
        """Write a hold marker into the FIXTURE's hold directory."""
        directory = self.repo / ".agents" / "shared" / "maintenance" / "holds"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        path.write_text(body, encoding="utf-8")
        return path

    # -- invocation -------------------------------------------------------
    def run(self, *extra, apply=False, json_out=False, timeout=240):
        cmd = [
            PYTHON, str(SCRIPT),
            "--install-root", str(self.install),
            "--repo", str(self.repo),
            "--archive-root", str(self.archive),
        ]
        if apply:
            cmd.append("--apply")
        if json_out:
            cmd.append("--json")
        cmd.extend(str(a) for a in extra)
        return subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
        )


@pytest.fixture()
def host(tmp_path):
    return Host(tmp_path).build()


# -- (a) keep-role:staged ----------------------------------------------------

def test_staged_not_promoted_keeps_its_tree_even_past_the_age_gate(host):
    """The live case: two staged trees the 24 h age gate would have eaten."""
    old = host.commit(age_hours=240, name="old")
    host.worktree("v0.33.9", old)
    host.worktree("v0.33.11", old)
    host.state(current="v0.33.17", previous="v0.33.16",
               staged=["v0.33.9", "v0.33.11"])
    proc = host.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = verdicts(proc.stdout)
    assert got["ensemble-src-wt-stage-v0.33.9"] == ("KEPT", "keep-role:staged")
    assert got["ensemble-src-wt-stage-v0.33.11"] == ("KEPT", "keep-role:staged")
    assert "keep_versions=" in proc.stdout
    assert "v0.33.9" in proc.stdout.split("keep_versions=")[1].splitlines()[0]


def test_a_promoted_version_does_not_keep_its_tree(host):
    """A ``promote`` event names its target — that version is promoted."""
    old = host.commit(age_hours=240, name="old")
    host.worktree("v0.33.16", old)
    host.worktree("v0.33.9", old)
    host.state(current="v0.33.17", previous="v0.33.16",
               staged=["v0.33.16", "v0.33.9"], promoted=["v0.33.16"])
    proc = host.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = verdicts(proc.stdout)
    assert got["ensemble-src-wt-stage-v0.33.16"] == ("WOULD-DELETE", "retention-24h")
    assert got["ensemble-src-wt-stage-v0.33.9"] == ("KEPT", "keep-role:staged")


def test_the_displaced_release_of_a_forward_flip_is_not_promoted(host):
    """``-> v0.33.16 (displaced v0.33.9)`` promotes v0.33.16 ONLY."""
    old = host.commit(age_hours=240, name="old")
    host.worktree("v0.33.9", old)
    host.state(current="v0.33.17", previous="v0.33.16",
               staged=["v0.33.9"], promoted=["v0.33.16"])
    proc = host.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = verdicts(proc.stdout)
    assert got["ensemble-src-wt-stage-v0.33.9"] == ("KEPT", "keep-role:staged")


# -- (b) keep-role:quarantined ----------------------------------------------

def test_quarantined_version_keeps_its_tree_below_the_floor(host):
    """Under the 48 h quarantine floor the tree is kept."""
    sha = host.commit(age_hours=30, name="q")
    host.worktree("v0.33.18", sha)
    host.state(current="v0.33.17", previous="v0.33.16", quarantined=["v0.33.18"])
    proc = host.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = verdicts(proc.stdout)
    assert got["ensemble-src-wt-stage-v0.33.18"] == ("KEPT", "keep-role:quarantined")


def test_quarantined_version_falls_through_above_the_floor(host):
    """Past the 48 h floor the quarantine stops pinning the tree."""
    sha = host.commit(age_hours=60, name="q")
    host.worktree("v0.33.18", sha)
    host.state(current="v0.33.17", previous="v0.33.16", quarantined=["v0.33.18"])
    proc = host.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = verdicts(proc.stdout)
    assert got["ensemble-src-wt-stage-v0.33.18"] == ("WOULD-DELETE", "retention-24h")


# -- (c) held-by-name --------------------------------------------------------

def test_a_hold_marker_keeps_its_tree(host):
    """A marker naming the tree keeps it (``held path: <abs>``)."""
    sha = host.commit(age_hours=240, name="old")
    tree = host.worktree("v0.33.11", sha)
    host.state(current="v0.33.17", previous="v0.33.16")
    host.hold_marker("hold-v0.33.11.txt",
                     f"held path: {tree}\nheld until: 2027-02-01T00:00:00Z\n")
    proc = host.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = verdicts(proc.stdout)
    assert got["ensemble-src-wt-stage-v0.33.11"] == ("KEPT", "held-by-name")


def test_documentation_and_prose_assert_no_hold(host):
    """A README/``.md`` is documentation; a bare path in prose is not a hold."""
    sha = host.commit(age_hours=240, name="old")
    tree = host.worktree("v0.33.11", sha)
    host.state(current="v0.33.17", previous="v0.33.16")
    host.hold_marker("README.md", f"held path: {tree}\n")
    host.hold_marker("notes.md", f"the tree {tree} is under investigation\n")
    proc = host.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = verdicts(proc.stdout)
    assert got["ensemble-src-wt-stage-v0.33.11"] == ("WOULD-DELETE", "retention-24h")


# -- (d) the quarantine key is a journal problem ----------------------------

@pytest.mark.parametrize(
    "raw",
    [
        json.dumps({"current": "v0.33.17", "previous": "v0.33.16", "history": []}),
        json.dumps({"current": "v0.33.17", "previous": "v0.33.16",
                    "quarantined": "v0.33.18", "history": []}),
    ],
    ids=["missing", "not-a-list"],
)
def test_an_unusable_quarantined_key_refuses_to_delete(host, raw):
    """A missing / unparsable ``quarantined`` key leaves the keep-set incomplete."""
    sha = host.commit(age_hours=240, name="old")
    tree = host.worktree("v0.33.11", sha)
    host.state(raw=raw)
    applied = host.run(apply=True)
    assert applied.returncode != 0, "an incomplete keep-set must exit non-zero"
    assert tree.exists(), "an incomplete keep-set still deleted a tree"
    assert "DELETED" not in applied.stdout
    assert "journal-quarantine-incomplete" in applied.stdout
    assert "quarantined" in applied.stdout
    dry = host.run()
    assert dry.returncode != 0
    assert verdicts(dry.stdout).get("ensemble-src-wt-stage-v0.33.11") == (
        "SKIPPED", "keep-set-incomplete")


# -- (e) the per-tree selector and the blanket banner ------------------------

def test_the_tree_selector_scopes_the_population_by_basename(host):
    """``--tree <basename>`` — only the named tree is in the plan."""
    old = host.commit(age_hours=240, name="old")
    host.worktree("v0.33.11", old)
    host.worktree("v0.33.13", old)
    host.state(current="v0.33.17", previous="v0.33.16")
    proc = host.run("--tree", "ensemble-src-wt-stage-v0.33.11")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = verdicts(proc.stdout)
    assert got["ensemble-src-wt-stage-v0.33.11"] == ("WOULD-DELETE", "retention-24h")
    assert "ensemble-src-wt-stage-v0.33.13" not in got
    assert "selector=ensemble-src-wt-stage-v0.33.11" in proc.stdout


def test_the_tree_selector_scopes_the_population_by_absolute_path(host):
    """``--tree <absolute path>`` — the same scoping, spoken as a path."""
    old = host.commit(age_hours=240, name="old")
    tree = host.worktree("v0.33.11", old)
    other = host.worktree("v0.33.13", old)
    host.state(current="v0.33.17", previous="v0.33.16")
    proc = host.run("--tree", str(tree))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = verdicts(proc.stdout)
    assert got["ensemble-src-wt-stage-v0.33.11"] == ("WOULD-DELETE", "retention-24h")
    assert "ensemble-src-wt-stage-v0.33.13" not in got
    assert other.exists()


def test_a_blanket_apply_prints_a_banner_naming_the_trees_it_deletes(host):
    """A blanket ``--apply`` says LOUDLY what it is about to delete."""
    old = host.commit(age_hours=240, name="old")
    tree = host.worktree("v0.33.11", old)
    host.state(current="v0.33.17", previous="v0.33.16")
    proc = host.run(apply=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "BLANKET APPLY" in proc.stdout
    assert "ensemble-src-wt-stage-v0.33.11" in proc.stdout
    banner_at = proc.stdout.index("BLANKET APPLY")
    deleted_at = proc.stdout.index("DELETED")
    assert banner_at < deleted_at, "the banner must precede the deletion"
    assert not tree.exists()


def test_a_selected_apply_prints_no_blanket_banner(host):
    """With a selector the pass is NOT blanket — no banner, no other tree."""
    old = host.commit(age_hours=240, name="old")
    tree = host.worktree("v0.33.11", old)
    other = host.worktree("v0.33.13", old)
    host.state(current="v0.33.17", previous="v0.33.16")
    proc = host.run("--tree", "ensemble-src-wt-stage-v0.33.11", apply=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "BLANKET APPLY" not in proc.stdout
    assert not tree.exists()
    assert other.exists(), "a selected apply touched a tree it was not given"


def test_the_dry_run_is_the_default(host):
    """No ``--apply`` — nothing is deleted, nothing is written."""
    old = host.commit(age_hours=240, name="old")
    tree = host.worktree("v0.33.11", old)
    host.state(current="v0.33.17", previous="v0.33.16")
    proc = host.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert tree.exists(), "the dry-run deleted a tree"
    assert not host.archive.exists(), "the dry-run wrote under the archive root"
    assert verdicts(proc.stdout)["ensemble-src-wt-stage-v0.33.11"] == (
        "WOULD-DELETE", "retention-24h")
