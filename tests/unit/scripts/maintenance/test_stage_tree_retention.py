"""Unit suite for ``scripts/maintenance/stage_tree_retention.py``.

The Emperor's 24 h stage-tree retention rule as an executable runner.  Every
test builds a FAKE build host under ``tmp_path`` (a bare remote, a canonical
clone carrying ``origin/latest``, an install root with ``releases/state.json``
and stage trees made with ``git worktree add --detach`` / ``git clone``) and
invokes the script as a SUBPROCESS with explicit ``--install-root`` /
``--repo`` / ``--archive-root``.

FENCES: no real host paths, no network, no DB, no live install root; ``--apply``
only ever runs against a ``tmp_path`` tree.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]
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
    """``{tree-name: (verdict, reason)}`` parsed out of the receipt lines."""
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


def fields(stdout: str, name: str):
    """``{key: value}`` for one tree's receipt line (``archived=``, ``head=``...)."""
    for line in stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] in VERDICTS and parts[1] == name:
            out = {}
            for token in parts[2:]:
                key, _sep, value = token.partition("=")
                out[key] = value
            return out
    raise AssertionError(f"no receipt line for {name} in:\n{stdout}")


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

    def clone_tree(self, version):
        """A NON-registered stage tree (a standalone clone with its own .git)."""
        path = self.dir / f"ensemble-src-wt-stage-{version}"
        subprocess.run(
            [GIT, "clone", str(self.remote), str(path)],
            check=True, capture_output=True,
        )
        for key, value in (
            ("user.email", "tester@example.invalid"),
            ("user.name", "tester"),
            ("commit.gpgsign", "false"),
        ):
            git(path, "config", key, value)
        self.trees[version] = path
        return path

    def state(self, current="v0.32.200", previous="v0.32.199", staged=(),
              quarantined=(), raw=None):
        """Write ``releases/state.json`` (or a raw string when ``raw`` is given).

        The real journal ALWAYS carries the ``quarantined`` key (lib.sh writes
        it on every journal write); the fixture mirrors that shape.
        """
        releases = self.install / "releases"
        releases.mkdir(parents=True, exist_ok=True)
        path = releases / "state.json"
        if raw is not None:
            path.write_text(raw, encoding="utf-8")
            return path
        events = [{
            "ts": "2026-12-20T00:00:00Z",
            "event": "staged",
            "detail": (
                f"release {version} staged at "
                f"/home/nea/agents-ensemble/releases/{version} "
                "(rollback_safe=true source=explicit=true) — awaiting ceremony"
            ),
        } for version in staged]
        path.write_text(
            json.dumps({"current": current, "previous": previous,
                        "quarantined": list(quarantined), "history": events}),
            encoding="utf-8",
        )
        return path

    def journal_history(self, content, name="2026-12-01T00:00:00Z.000000.json"):
        """Write a ROTATED journal-history file (``content`` verbatim)."""
        folder = self.install / "releases" / "journal-history"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path

    # -- invocation -------------------------------------------------------
    def shim_env(self, extra_body=""):
        """A PATH shim: every ``git`` argv is logged, then the real git runs."""
        shim_dir = self.tmp / "shim"
        shim_dir.mkdir(exist_ok=True)
        log = self.tmp / "git-argv.log"
        shim = shim_dir / "git"
        shim.write_text(
            "#!/bin/sh\n"
            f'printf "%s\\n" "$*" >> "{log}"\n'
            + extra_body
            + f'exec "{GIT}" "$@"\n',
            encoding="utf-8",
        )
        shim.chmod(0o755)
        env = os.environ.copy()
        env["PATH"] = f"{shim_dir}{os.pathsep}{env.get('PATH', '')}"
        return env, log

    def run(self, *extra, env=None, apply=False, json_out=False, timeout=240):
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
            cmd, capture_output=True, text=True, env=env, timeout=timeout,
        )

    def day_dir(self):
        """The archive directory the pass wrote into."""
        found = sorted(self.archive.glob("stage-tree-purge-*"))
        assert found, f"no archive day directory under {self.archive}"
        return found[-1]


@pytest.fixture()
def host(tmp_path):
    return Host(tmp_path).build()


# -- the build-host gate -----------------------------------------------------

def test_not_a_build_host_without_state_json(host):
    sha = host.commit(age_hours=240, name="a")
    host.worktree("v0.32.100", sha)
    proc = host.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "not-a-build-host" in proc.stdout
    assert not host.archive.exists()


def test_not_a_build_host_without_stage_trees(host):
    host.state(current="v0.32.200")
    proc = host.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "not-a-build-host" in proc.stdout
    assert not host.archive.exists()


# -- the dry run -------------------------------------------------------------

def test_dry_run_deletes_nothing_and_writes_nothing(host):
    sha = host.commit(age_hours=240, name="old")
    tree = host.worktree("v0.32.100", sha)
    (tree / "dirty.txt").write_text("dirty", encoding="utf-8")
    host.state(current="v0.32.200", previous="v0.32.199")
    proc = host.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert tree.exists(), "dry-run deleted a tree"
    assert not host.archive.exists(), "dry-run wrote under the archive root"
    name = "ensemble-src-wt-stage-v0.32.100"
    assert verdicts(proc.stdout)[name] == ("WOULD-DELETE", "retention-24h")
    # F1: a dry-run never claims a side effect it did not perform.
    got = fields(proc.stdout, name)
    assert got["archived"] == "0"
    assert got["would_archive"] == "1"


# -- the keep-set ------------------------------------------------------------

def test_keep_set_live_staged_rollback_and_fresh(host):
    live = host.commit(age_hours=240, name="live")
    newer = host.commit(age_hours=240, name="newer")
    older = host.commit(age_hours=240, name="older")
    prev = host.commit(age_hours=240, name="prev")
    fresh = host.commit(age_hours=1, name="fresh")
    host.worktree("v0.32.200", live)          # the LIVE release
    host.worktree("v0.32.201", newer)         # staged, NEWER than live
    host.worktree("v0.32.150", older)         # staged, OLDER than live
    host.worktree("v0.32.199", prev)          # the rollback target
    host.worktree("v0.32.202", fresh)         # younger than 24 h
    host.state(current="v0.32.200", previous="v0.32.199",
               staged=["v0.32.201", "v0.32.150"])
    proc = host.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = verdicts(proc.stdout)
    assert got["ensemble-src-wt-stage-v0.32.200"] == ("KEPT", "live-current")
    assert got["ensemble-src-wt-stage-v0.32.201"] == ("KEPT", "keep-role:staged")
    assert got["ensemble-src-wt-stage-v0.32.150"] == ("KEPT", "keep-role:staged")
    assert got["ensemble-src-wt-stage-v0.32.199"] == ("WOULD-DELETE", "retention-24h")
    assert got["ensemble-src-wt-stage-v0.32.202"] == ("KEPT", "under-24h")


def test_keep_set_trees_survive_apply(host):
    live = host.commit(age_hours=240, name="live")
    newer = host.commit(age_hours=240, name="newer")
    fresh = host.commit(age_hours=1, name="fresh")
    live_tree = host.worktree("v0.32.200", live)
    newer_tree = host.worktree("v0.32.201", newer)
    fresh_tree = host.worktree("v0.32.202", fresh)
    host.state(current="v0.32.200", previous="v0.32.199", staged=["v0.32.201"])
    proc = host.run(apply=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    for tree in (live_tree, newer_tree, fresh_tree):
        assert tree.exists(), f"apply removed a kept tree: {tree}"
    got = verdicts(proc.stdout)
    assert got["ensemble-src-wt-stage-v0.32.200"] == ("KEPT", "live-current")
    assert got["ensemble-src-wt-stage-v0.32.201"] == ("KEPT", "keep-role:staged")
    assert got["ensemble-src-wt-stage-v0.32.202"] == ("KEPT", "under-24h")


def test_staged_event_in_rotated_journal_history_keeps_its_tree(host):
    sha = host.commit(age_hours=240, name="rot")
    host.worktree("v0.32.205", sha)
    host.state(current="v0.32.200", previous="v0.32.199")
    host.journal_history(json.dumps([{
        "ts": "2026-12-01T00:00:00Z",
        "event": "staged",
        "detail": (
            "release v0.32.205 staged at "
            "/home/nea/agents-ensemble/releases/v0.32.205 (rollback_safe=true)"
        ),
    }]))
    proc = host.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert verdicts(proc.stdout)["ensemble-src-wt-stage-v0.32.205"] == (
        "KEPT", "keep-role:staged")


def test_source_age_comes_from_the_commit_time_not_the_mtime(host):
    old_sha = host.commit(age_hours=240, name="old")
    fresh_sha = host.commit(age_hours=1, name="fresh")
    old_tree = host.worktree("v0.32.100", old_sha)
    fresh_tree = host.worktree("v0.32.101", fresh_sha)
    # A FRESH mtime on an OLD commit must not keep the tree alive ...
    now = time.time()
    os.utime(old_tree, (now, now))
    # ... and an OLD mtime on a FRESH commit must not kill it either.
    os.utime(fresh_tree, (now - 30 * 86400, now - 30 * 86400))
    host.state(current="v0.32.200", previous="v0.32.199")
    proc = host.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = verdicts(proc.stdout)
    assert got["ensemble-src-wt-stage-v0.32.100"][0] == "WOULD-DELETE"
    assert got["ensemble-src-wt-stage-v0.32.101"] == ("KEPT", "under-24h")


# -- the skip gates ----------------------------------------------------------

def test_tree_with_a_process_cwd_inside_is_skipped(host):
    sha = host.commit(age_hours=240, name="held")
    tree = host.worktree("v0.32.100", sha)
    host.state(current="v0.32.200", previous="v0.32.199")
    holder = subprocess.Popen(["sleep", "30"], cwd=str(tree))
    try:
        time.sleep(0.4)  # let the child settle into the tree
        proc = host.run()
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert verdicts(proc.stdout)["ensemble-src-wt-stage-v0.32.100"] == (
            "SKIPPED", "cwd-in-use")
    finally:
        holder.terminate()
        holder.wait(timeout=10)


def test_tree_with_an_unreachable_head_is_skipped(host):
    tree_oid = git(host.repo, "rev-parse", "HEAD^{tree}").stdout.strip()
    garbage = git(
        host.repo, "commit-tree", tree_oid, "-m", "garbage",
        env=dated_env(host.now() - timedelta(days=5)),
    ).stdout.strip()
    host.worktree("v0.32.100", garbage)
    host.state(current="v0.32.200", previous="v0.32.199")
    proc = host.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert verdicts(proc.stdout)["ensemble-src-wt-stage-v0.32.100"] == (
        "SKIPPED", "unreachable-head")


# -- archive-first -----------------------------------------------------------

def test_archive_first_writes_manifest_and_receipt_before_removal(host):
    sha = host.commit(age_hours=240, name="dirty")
    tree = host.worktree("v0.32.100", sha)
    (tree / "dirty.txt").write_text("hello", encoding="utf-8")
    host.state(current="v0.32.200", previous="v0.32.199")
    proc = host.run(apply=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not tree.exists(), "the tree was not removed"
    day = host.day_dir()
    manifest = day / "MANIFEST.sha256"
    assert manifest.exists(), "MANIFEST.sha256 was not written"
    digest = hashlib.sha256(b"hello").hexdigest()
    assert f"{digest}  ensemble-src-wt-stage-v0.32.100/dirty.txt" in manifest.read_text()
    assert (day / "ensemble-src-wt-stage-v0.32.100" / "dirty.txt").exists()
    receipt = (day / "RECEIPT.txt").read_text()
    assert "ARCHIVED ensemble-src-wt-stage-v0.32.100 files=1" in receipt
    assert "DELETED ensemble-src-wt-stage-v0.32.100" in receipt
    assert "archived=1" in receipt


def test_untracked_directory_is_archived_file_by_file(host):
    sha = host.commit(age_hours=240, name="dir")
    tree = host.worktree("v0.32.100", sha)
    (tree / "newdir").mkdir()
    (tree / "newdir" / "one.txt").write_text("one", encoding="utf-8")
    (tree / "newdir" / "two.txt").write_text("two", encoding="utf-8")
    host.state(current="v0.32.200", previous="v0.32.199")
    proc = host.run(apply=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    day = host.day_dir()
    manifest = (day / "MANIFEST.sha256").read_text()
    for name, body in (("one.txt", b"one"), ("two.txt", b"two")):
        rel = f"ensemble-src-wt-stage-v0.32.100/newdir/{name}"
        assert (day / rel).exists(), f"{rel} was not archived (directory collapse?)"
        assert f"{hashlib.sha256(body).hexdigest()}  {rel}" in manifest
    assert "files=2" in (day / "RECEIPT.txt").read_text()


def test_non_ascii_path_is_archived_at_its_literal_path(host):
    sha = host.commit(age_hours=240, name="uni")
    tree = host.worktree("v0.32.100", sha)
    name = "\u00b5-file.txt"  # a µ byte sequence in the filename
    (tree / name).write_text("micro", encoding="utf-8")
    host.state(current="v0.32.200", previous="v0.32.199")
    proc = host.run(apply=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    day = host.day_dir()
    rel = f"ensemble-src-wt-stage-v0.32.100/{name}"
    assert (day / rel).exists(), "the non-ASCII path was not archived literally"
    digest = hashlib.sha256(b"micro").hexdigest()
    assert f"{digest}  {rel}" in (day / "MANIFEST.sha256").read_text(encoding="utf-8")


def test_rename_record_archives_the_destination(host):
    sha = host.commit(age_hours=240, name="ren")
    (host.repo / "tracked.txt").write_text("tracked\n", encoding="utf-8")
    git(host.repo, "add", "tracked.txt")
    git(host.repo, "commit", "-m", "track", env=dated_env(host.now() - timedelta(days=5)))
    sha = git(host.repo, "rev-parse", "HEAD").stdout.strip()
    tree = host.worktree("v0.32.100", sha)
    # A STAGED rename (no commit): HEAD stays reachable, porcelain emits R.
    git(tree, "mv", "tracked.txt", "renamed.txt")
    host.state(current="v0.32.200", previous="v0.32.199")
    proc = host.run(apply=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert verdicts(proc.stdout)["ensemble-src-wt-stage-v0.32.100"][0] == "DELETED"
    day = host.day_dir()
    assert (day / "ensemble-src-wt-stage-v0.32.100" / "renamed.txt").exists(), (
        "the rename DESTINATION was not archived")
    manifest = (day / "MANIFEST.sha256").read_text()
    digest = hashlib.sha256(b"tracked\n").hexdigest()
    assert f"{digest}  ensemble-src-wt-stage-v0.32.100/renamed.txt" in manifest
    assert "tracked.txt" not in manifest.replace("renamed.txt", "")


def test_archived_line_survives_a_failed_removal(host):
    sha = host.commit(age_hours=240, name="stick")
    tree = host.worktree("v0.32.100", sha)
    (tree / "left.txt").write_text("left", encoding="utf-8")
    host.state(current="v0.32.200", previous="v0.32.199")
    env, _log = host.shim_env('case "$*" in *"worktree remove"*) exit 1;; esac\n')
    proc = host.run(apply=True, env=env)
    assert proc.returncode != 0, "a failed removal must exit non-zero"
    assert tree.exists(), "the shimmed removal still deleted the tree"
    day = host.day_dir()
    receipt = (day / "RECEIPT.txt").read_text()
    assert "ARCHIVED ensemble-src-wt-stage-v0.32.100 files=1" in receipt, (
        "the ARCHIVED line was not on disk before the removal attempt")
    assert "FAILED ensemble-src-wt-stage-v0.32.100" in receipt
    assert (day / "MANIFEST.sha256").exists()


# -- fail-closed -------------------------------------------------------------

def test_unparseable_journal_deletes_nothing(host):
    sha = host.commit(age_hours=240, name="old")
    tree = host.worktree("v0.32.100", sha)
    host.state(raw="{ this is not json")
    proc = host.run(apply=True)
    assert proc.returncode != 0
    assert tree.exists(), "a broken journal still deleted a tree"
    assert not host.archive.exists()
    assert "journal-unparseable" in proc.stdout


def test_journal_without_current_is_unparseable(host):
    sha = host.commit(age_hours=240, name="old")
    tree = host.worktree("v0.32.100", sha)
    host.state(raw=json.dumps({"previous": "v0.32.199", "history": []}))
    proc = host.run(apply=True)
    assert proc.returncode != 0
    assert tree.exists()


def test_dry_run_with_an_unparseable_journal_also_fails(host):
    sha = host.commit(age_hours=240, name="old")
    tree = host.worktree("v0.32.100", sha)
    host.state(raw="{ nope")
    proc = host.run()
    assert proc.returncode != 0
    assert tree.exists()


@pytest.mark.parametrize(
    "content, reason",
    [(b"", "0-byte"), ("this is not json at all", "unparsable")],
    ids=["zero-byte", "garbage"],
)
def test_unreadable_history_archive_makes_the_keep_set_incomplete(host, content, reason):
    sha = host.commit(age_hours=240, name="old")
    tree = host.worktree("v0.32.100", sha)
    host.state(current="v0.32.200", previous="v0.32.199")
    path = host.journal_history(content)

    applied = host.run(apply=True)
    assert applied.returncode != 0, "an incomplete keep-set must exit non-zero"
    assert tree.exists(), "an incomplete keep-set still deleted a tree"
    assert "WOULD-DELETE" not in applied.stdout
    assert "DELETED" not in applied.stdout
    assert verdicts(applied.stdout)["ensemble-src-wt-stage-v0.32.100"] == (
        "SKIPPED", "keep-set-incomplete")
    assert f"journal-history-incomplete: {path}" in applied.stdout
    assert reason in applied.stdout
    receipt = (host.day_dir() / "RECEIPT.txt").read_text()
    assert "DELETED" not in receipt
    assert not (host.day_dir() / "MANIFEST.sha256").exists(), "apply archived anyway"

    dry = host.run()
    assert dry.returncode != 0, "dry-run must also fail on an incomplete keep-set"
    assert verdicts(dry.stdout)["ensemble-src-wt-stage-v0.32.100"] == (
        "SKIPPED", "keep-set-incomplete")


def test_incomplete_keep_set_reports_json_result(host):
    sha = host.commit(age_hours=240, name="old")
    host.worktree("v0.32.100", sha)
    host.state(current="v0.32.200", previous="v0.32.199")
    host.journal_history(b"")
    proc = host.run(json_out=True)
    assert proc.returncode != 0
    payload = json.loads(proc.stdout)
    assert payload["result"] == "journal-history-incomplete"
    assert payload["rc"] != 0
    assert payload["trees"][0]["verdict"] == "SKIPPED"
    assert payload["trees"][0]["reason"] == "keep-set-incomplete"


def test_missing_quarantined_key_is_a_journal_problem(host):
    """A state.json without the `quarantined` key leaves the keep-set incomplete."""
    sha = host.commit(age_hours=240, name="old")
    tree = host.worktree("v0.32.100", sha)
    host.state(raw=json.dumps({"current": "v0.32.200", "previous": "v0.32.199", "history": []}))
    applied = host.run(apply=True)
    assert applied.returncode != 0, "an incomplete keep-set must exit non-zero"
    assert tree.exists(), "an incomplete keep-set still deleted a tree"
    assert "DELETED" not in applied.stdout
    assert verdicts(applied.stdout)["ensemble-src-wt-stage-v0.32.100"] == (
        "SKIPPED", "keep-set-incomplete")
    assert "journal-quarantine-incomplete" in applied.stdout
    assert "quarantined-key-missing" in applied.stdout

    dry = host.run()
    assert dry.returncode != 0
    assert verdicts(dry.stdout)["ensemble-src-wt-stage-v0.32.100"] == (
        "SKIPPED", "keep-set-incomplete")


def test_unparsable_quarantined_key_is_a_journal_problem(host):
    """A `quarantined` value that is not a list leaves the keep-set incomplete."""
    sha = host.commit(age_hours=240, name="old")
    tree = host.worktree("v0.32.100", sha)
    host.state(raw=json.dumps({"current": "v0.32.200", "previous": "v0.32.199",
                               "quarantined": "v0.33.18", "history": []}))
    applied = host.run(apply=True)
    assert applied.returncode != 0
    assert tree.exists()
    assert "journal-quarantine-incomplete" in applied.stdout
    assert "quarantined-not-a-list" in applied.stdout


# -- standalone clones -------------------------------------------------------

def test_clone_with_a_local_only_tip_is_skipped(host):
    clone = host.clone_tree("v0.32.150")
    git(clone, "checkout", "-b", "local-only")
    (clone / "local.txt").write_text("local", encoding="utf-8")
    git(clone, "add", "local.txt")
    git(clone, "commit", "-m", "local only",
        env=dated_env(host.now() - timedelta(days=5)))
    # HEAD goes back to the published tip; the local-only BRANCH stays behind.
    git(clone, "checkout", "main")
    host.state(current="v0.32.200", previous="v0.32.199")
    proc = host.run(apply=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert verdicts(proc.stdout)["ensemble-src-wt-stage-v0.32.150"] == (
        "SKIPPED", "local-only-tips")
    assert clone.exists(), "a clone with local-only tips was removed"


def test_clone_without_local_only_tips_is_removed(host):
    clone = host.clone_tree("v0.32.151")
    host.state(current="v0.32.200", previous="v0.32.199")
    proc = host.run(apply=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert verdicts(proc.stdout)["ensemble-src-wt-stage-v0.32.151"][0] == "DELETED"
    assert not clone.exists(), "the standalone clone was not removed"


def test_clone_with_a_detached_head_on_an_unreachable_commit_is_skipped(host):
    clone = host.clone_tree("v0.32.152")
    (clone / "lost.txt").write_text("lost", encoding="utf-8")
    git(clone, "add", "lost.txt")
    git(clone, "commit", "-m", "lost", env=dated_env(host.now() - timedelta(days=5)))
    lost = git(clone, "rev-parse", "HEAD").stdout.strip()
    git(clone, "checkout", "--detach", lost)
    git(clone, "checkout", "main")  # main stays at the published tip
    git(clone, "checkout", "--detach", lost)
    host.state(current="v0.32.200", previous="v0.32.199")
    proc = host.run(apply=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert verdicts(proc.stdout)["ensemble-src-wt-stage-v0.32.152"][0] == "SKIPPED"
    assert clone.exists(), "a clone detached on a lost commit was removed"


def test_clone_with_a_stash_is_skipped(host):
    clone = host.clone_tree("v0.32.153")
    (clone / "README.md").write_text("stashed change\n", encoding="utf-8")
    git(clone, "stash")
    host.state(current="v0.32.200", previous="v0.32.199")
    proc = host.run(apply=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert verdicts(proc.stdout)["ensemble-src-wt-stage-v0.32.153"] == (
        "SKIPPED", "local-only-tips")
    assert clone.exists(), "a clone holding a stash was removed"


def test_clone_with_a_local_tag_on_an_unreachable_commit_is_skipped(host):
    clone = host.clone_tree("v0.32.154")
    (clone / "tagged.txt").write_text("tagged", encoding="utf-8")
    git(clone, "add", "tagged.txt")
    git(clone, "commit", "-m", "tagged", env=dated_env(host.now() - timedelta(days=5)))
    git(clone, "tag", "-a", "local-tag", "-m", "a local annotated tag")
    git(clone, "reset", "--hard", "origin/main")  # only the TAG holds the commit
    host.state(current="v0.32.200", previous="v0.32.199")
    proc = host.run(apply=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert verdicts(proc.stdout)["ensemble-src-wt-stage-v0.32.154"] == (
        "SKIPPED", "local-only-tips")
    assert clone.exists(), "a clone holding a local tag was removed"


def test_clone_with_a_local_tag_on_a_reachable_commit_is_removed(host):
    clone = host.clone_tree("v0.32.155")
    git(clone, "tag", "reachable-tag", "origin/main")
    host.state(current="v0.32.200", previous="v0.32.199")
    proc = host.run(apply=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert verdicts(proc.stdout)["ensemble-src-wt-stage-v0.32.155"][0] == "DELETED"
    assert not clone.exists(), "a clone with only reachable tags was not removed"


# -- prune -------------------------------------------------------------------

def test_worktree_prune_is_called_exactly_once(host):
    sha = host.commit(age_hours=240, name="old")
    kept_sha = host.commit(age_hours=1, name="kept")
    host.worktree("v0.32.100", sha)
    host.worktree("v0.32.101", kept_sha)
    host.state(current="v0.32.200", previous="v0.32.199")
    env, log = host.shim_env()
    proc = host.run(apply=True, env=env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    lines = [line for line in log.read_text().splitlines() if line.strip()]
    prunes = [line for line in lines if "worktree prune" in line]
    assert len(prunes) == 1, f"expected exactly one prune, got {prunes}"
    assert "--verbose" in prunes[0]
    assert "--expire=1.week.ago" in prunes[0]


def test_no_prune_in_dry_run(host):
    sha = host.commit(age_hours=240, name="old")
    host.worktree("v0.32.100", sha)
    host.state(current="v0.32.200", previous="v0.32.199")
    env, log = host.shim_env()
    proc = host.run(env=env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    lines = log.read_text().splitlines() if log.exists() else []
    assert not [line for line in lines if "worktree prune" in line]


def test_no_prune_for_a_clone_only_pass(host):
    host.clone_tree("v0.32.160")
    host.state(current="v0.32.200", previous="v0.32.199")
    env, log = host.shim_env()
    proc = host.run(apply=True, env=env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    lines = log.read_text().splitlines() if log.exists() else []
    assert not [line for line in lines if "worktree prune" in line], (
        "a clone-only pass (0 registered removals) must not prune")


# -- machine output -----------------------------------------------------------

def test_json_output_carries_every_tree_verdict(host):
    old = host.commit(age_hours=240, name="old")
    fresh = host.commit(age_hours=1, name="fresh")
    host.worktree("v0.32.100", old)
    host.worktree("v0.32.101", fresh)
    host.state(current="v0.32.200", previous="v0.32.199")
    proc = host.run(json_out=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["mode"] == "dry-run"
    assert payload["current"] == "v0.32.200"
    got = {r["name"]: r for r in payload["trees"]}
    assert set(got) == {"ensemble-src-wt-stage-v0.32.100", "ensemble-src-wt-stage-v0.32.101"}
    for record in got.values():
        for field in ("verdict", "reason", "head", "age_h", "bytes",
                      "registered", "archived", "would_archive"):
            assert field in record, f"{field} missing from {record}"
    doomed = got["ensemble-src-wt-stage-v0.32.100"]
    assert doomed["verdict"] == "WOULD-DELETE"
    assert doomed["archived"] == 0
    assert got["ensemble-src-wt-stage-v0.32.101"]["verdict"] == "KEPT"
    assert doomed["registered"] is True
    assert doomed["bytes"] > 0
