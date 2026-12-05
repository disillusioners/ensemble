"""Tests for the SELF-RETIRING retire_stage_trees.sh (Emperor ruling).

The ruling: the release-stage-tree class is RELEASED FROM G3 — a superseded
tree is retired BY RULE.  KEEP by ROLE (current + rollback target); two
ABSOLUTE exceptions (D4 protect: content exists nowhere else; unpushed
commits: per-tree count > 0); dirty is reported and refused by default;
held trees are refused; the whole-class pass is non-interactive and
drivable by the promote-success event; `git worktree remove` ONLY (no
--force, no rm -rf, no prune); dry-run is the default.

Synthetic fixtures below build a THROWAWAY git repo in pytest tmp — the
real host trees are NEVER touched (dry-run only against the real repo).
"""
import os
import subprocess
import time

import pytest

SCRIPT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..",
                 "scripts", "maintenance", "retire_stage_trees.sh")
)
REAL_REPO = "/home/nea/ensemble-src"
SIDECAR_REL = "dist/ensemble-prod.build-provenance.json"


def run(*args, timeout=300):
    return subprocess.run([SCRIPT, *args], capture_output=True,
                          text=True, timeout=timeout)


def verdicts(out):
    """Parse `VERDICT path ... reasons=...` lines."""
    parsed = {}
    for line in out.splitlines():
        parts = line.split()
        if parts and parts[0] in ("KEEP", "REFUSE", "RETIRE") and len(parts) >= 2:
            parsed[parts[1]] = line
    return parsed


def git(*args, cwd, check=True):
    r = subprocess.run(["git", "-C", str(cwd), *args],
                       capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {args} failed: {r.stderr}")
    return r.stdout.strip()


def commit_file(repo, rel, content, msg):
    p = os.path.join(str(repo), rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(content)
    git("add", rel, cwd=repo)
    git("commit", "-m", msg, cwd=repo)
    return git("rev-parse", "HEAD", cwd=repo)


def add_stage_worktree(src, path, commitish, *, sidecar=True, dirt=False):
    """A THROWAWAY stage-tree fixture: sidecar-carrying registered worktree."""
    subprocess.run(["git", "-C", str(src), "worktree", "add", "--detach",
                    str(path), commitish], check=True, capture_output=True)
    if sidecar:
        os.makedirs(os.path.join(str(path), "dist"), exist_ok=True)
        with open(os.path.join(str(path), SIDECAR_REL), "w") as f:
            f.write('{"artifact_sha256": "fixture"}\n')
    if dirt:
        with open(os.path.join(str(path), "scratch-uncommitted.txt"), "w") as f:
            f.write("uncommitted dirt — the only copy\n")
    return path


@pytest.fixture(scope="module")
def fixture_repo(tmp_path_factory):
    """Throwaway repo + origin/latest + 6 stage-tree fixtures:
      wt-retire   v9.9.9 (clean, pushed, superseded)   -> RETIRE
      wt-unpushed v9.9.8 (clean, UNPUSHED=1)           -> REFUSE unpushed=1
      wt-dirty    v9.9.7 (pushed, dirty=1)             -> REFUSE dirty=1
      wt-d4       orphan commit (no branch/tag/remote) -> REFUSE D4-protect
      wt-held     v9.9.9 (process cwd inside)          -> REFUSE held
      wt-apply    v9.9.6 (clean, pushed, superseded)   -> RETIRE in --apply
    """
    base = tmp_path_factory.mktemp("retire-fixture")
    origin = base / "origin.git"
    src = base / "src"
    subprocess.run(["git", "init", "--bare", "-b", "latest", str(origin)],
                   check=True, capture_output=True)
    subprocess.run(["git", "init", "-b", "main", str(src)],
                   check=True, capture_output=True)
    git("config", "user.email", "t@example.test", cwd=src)
    git("config", "user.name", "fixture", cwd=src)
    git("remote", "add", "origin", str(origin), cwd=src)
    # .gitignore ignores dist/ — mirrors the real class (ignored build output)
    commit_file(src, ".gitignore", "dist/\n", "base")
    git("push", "origin", "HEAD:refs/heads/latest", cwd=src)

    b = commit_file(src, "app.txt", "b\n", "v9.9.9 content")
    git("tag", "v9.9.9", cwd=src)
    git("push", "origin", "HEAD:refs/heads/latest", cwd=src)
    d = commit_file(src, "app.txt", "d\n", "v9.9.7 content")
    git("tag", "v9.9.7", cwd=src)
    git("push", "origin", "HEAD:refs/heads/latest", cwd=src)
    f = commit_file(src, "app.txt", "f\n", "v9.9.6 content")
    git("tag", "v9.9.6", cwd=src)
    git("push", "origin", "HEAD:refs/heads/latest", cwd=src)

    def _blob(content):
        return subprocess.run(["git", "-C", str(src), "hash-object", "-w", "--stdin"],
                              input=content, capture_output=True, text=True,
                              check=True).stdout.strip()

    def _tree(*entries):
        return subprocess.run(["git", "-C", str(src), "mktree"],
                              input="".join(entries), capture_output=True,
                              text=True, check=True).stdout.strip()

    ignore_blob = _blob("dist/\n")
    # UNPUSHED commit C — branches off B, NEVER pushed: origin/latest (at F)
    # does not contain it, so per-tree `origin/latest..HEAD` = 1.
    tree_c = _tree(f"100644 blob {ignore_blob}\t.gitignore\n",
                   f"100644 blob {_blob('c\n')}\tapp.txt\n")
    c = subprocess.run(["git", "-C", str(src), "commit-tree", tree_c, "-p", b,
                        "-m", "v9.9.8 content (never pushed)"],
                       capture_output=True, text=True, check=True).stdout.strip()
    git("tag", "v9.9.8", c, cwd=src)
    # orphan commit E — exists NOWHERE ELSE (no branch/tag/remote covers it)
    tree_e = _tree(f"100644 blob {ignore_blob}\t.gitignore\n")
    e = subprocess.run(["git", "-C", str(src), "commit-tree", tree_e,
                        "-m", "orphan D4"],
                       capture_output=True, text=True, check=True).stdout.strip()

    wts = {}
    wts["retire"] = str(add_stage_worktree(src, base / "wt-stage-v9.9.9", b))
    wts["unpushed"] = str(add_stage_worktree(src, base / "wt-stage-v9.9.8", c))
    wts["dirty"] = str(add_stage_worktree(src, base / "wt-stage-v9.9.7", d, dirt=True))
    wts["d4"] = str(add_stage_worktree(src, base / "wt-stage-v9.9.5-d4", e))
    wts["held"] = str(add_stage_worktree(src, base / "wt-stage-v9.9.9-held", b))
    wts["apply"] = str(add_stage_worktree(src, base / "wt-stage-v9.9.6", f))
    return {"base": base, "src": str(src), "wts": wts}


# --------------------------------------------------------------------------
# dry-run default + the whole-class partition on the synthetic inventory
# --------------------------------------------------------------------------

def test_dry_run_is_default_and_removes_nothing(fixture_repo):
    fr = fixture_repo
    r = run("--repo", fr["src"])
    assert r.returncode == 0, r.stderr
    assert "apply=False" in r.stdout
    assert "removing:" not in r.stdout
    registered = git("worktree", "list", "--porcelain", cwd=fr["src"])
    for w in fr["wts"].values():
        assert os.path.isdir(w), f"DRY-RUN MUST NOT REMOVE: {w} gone"
        assert str(w) in registered, f"DRY-RUN MUST NOT DEREGISTER: {w}"


def test_whole_class_partition(fixture_repo):
    fr = fixture_repo
    r = run("--repo", fr["src"])
    assert r.returncode == 0, r.stderr
    v = verdicts(r.stdout)
    assert "RETIRE" in v[fr["wts"]["retire"]]
    assert "REFUSE" in v[fr["wts"]["unpushed"]]
    assert "REFUSE" in v[fr["wts"]["dirty"]]
    assert "REFUSE" in v[fr["wts"]["d4"]]
    # wt-held has NO live process in this test — the held axis is covered by
    # test_held_tree_refused; here it is simply RETIRE.
    assert "RETIRE" in v[fr["wts"]["held"]]
    assert "RETIRE" in v[fr["wts"]["apply"]]


def test_unpushed_tree_refused_and_count_named(fixture_repo):
    fr = fixture_repo
    r = run("--repo", fr["src"])
    line = verdicts(r.stdout)[fr["wts"]["unpushed"]]
    assert "REFUSE" in line
    assert "unpushed=1" in line, f"count must be NAMED: {line}"


def test_d4_nowhere_else_refused_and_reason_named(fixture_repo):
    fr = fixture_repo
    r = run("--repo", fr["src"])
    line = verdicts(r.stdout)[fr["wts"]["d4"]]
    assert "REFUSE" in line
    assert "D4-protect" in line, f"D4 reason must be NAMED: {line}"
    assert "nowhere-else" in line


def test_dirty_tree_reported_dirty_and_refused_by_default(fixture_repo):
    fr = fixture_repo
    r = run("--repo", fr["src"])
    line = verdicts(r.stdout)[fr["wts"]["dirty"]]
    assert "REFUSE" in line
    assert "dirty=1" in line, f"dirty must be REPORTED: {line}"


def test_held_tree_refused(fixture_repo):
    fr = fixture_repo
    proc = subprocess.Popen(["sleep", "60"], cwd=fr["wts"]["held"])
    try:
        time.sleep(0.5)
        r = run("--repo", fr["src"])
        line = verdicts(r.stdout)[fr["wts"]["held"]]
        assert "REFUSE" in line
        assert "held=yes" in line, f"held must be NAMED with pid: {line}"
    finally:
        proc.kill()
        proc.wait()


def test_keep_set_by_role_never_retired_even_when_named(fixture_repo):
    fr = fixture_repo
    r = run("--repo", fr["src"], "--current", "v9.9.9", "--rollback", "v9.9.7")
    v = verdicts(r.stdout)
    assert "KEEP" in v[fr["wts"]["retire"]] and "current-release" in v[fr["wts"]["retire"]]
    # role beats dirty: the rollback tree is dirty yet KEPT (role = never retired)
    assert "KEEP" in v[fr["wts"]["dirty"]] and "rollback-target" in v[fr["wts"]["dirty"]]


def test_apply_retires_only_the_clean_pushed_superseded_tree(fixture_repo):
    fr = fixture_repo
    r = run("--repo", fr["src"], "--apply",
            "--current", "v9.9.9", "--rollback", "v9.9.7")
    assert r.returncode == 0, r.stderr
    # EXACT command discipline: git worktree remove, no --force
    assert f"removing: git worktree remove {fr['wts']['apply']}" in r.stdout
    assert "--force" not in r.stdout and "rm -rf" not in r.stdout
    assert "prune" not in r.stdout
    # the retired tree is gone AND deregistered
    assert not os.path.exists(fr["wts"]["apply"])
    registered = git("worktree", "list", "--porcelain", cwd=fr["src"])
    assert str(fr["wts"]["apply"]) not in registered
    # KEEP trees survive even though they were named explicitly
    for w in (fr["wts"]["retire"], fr["wts"]["dirty"]):
        assert os.path.isdir(w), f"KEEP tree must survive: {w}"
    # refused trees survive
    for key in ("unpushed", "d4"):
        assert os.path.isdir(fr["wts"][key]), f"REFUSED tree must survive: {key}"


# --------------------------------------------------------------------------
# real-inventory canary (READ-ONLY: dry-run against /home/nea/ensemble-src)
# --------------------------------------------------------------------------

def test_real_inventory_partition_canary():
    """The real 15-tree class. KEEP 2 (v0.32.25 current, v0.32.23 rollback).

    DRIFT NOTE: sonic-developer measured v0.32.15 dirty=0; at re-measure it
    carries the SAME 2 modified prompt-test files as v0.32.11/12/13, so the
    live partition is KEEP 2 / REFUSE 6 / RETIRE 7 (15 moved from RETIRE to
    REFUSE dirty=2).  This canary asserts the LIVE truth; dry-run removes
    nothing.
    """
    r = run("--repo", REAL_REPO)
    assert r.returncode == 0, r.stderr
    v = verdicts(r.stdout)
    assert len(v) == 15, f"expected 15 candidates, saw {len(v)}"
    p = "/home/nea/ensemble-src-wt-stage-"
    assert "KEEP" in v[p + "v0.32.25"] and "current-release" in v[p + "v0.32.25"]
    assert "KEEP" in v[p + "v0.32.23"] and "rollback-target" in v[p + "v0.32.23"]
    assert "unpushed=1" in v[p + "v0.32.16"]
    for t in ("v0.32.11", "v0.32.12", "v0.32.13", "v3214"):
        assert "dirty=2" in v[p + t], f"{t} must be reported dirty"
    for t in ("v0.32.17", "v0.32.18", "v0.32.19-dec5", "v0.32.20",
              "v0.32.21", "v0.32.22", "v0.32.24"):
        assert "RETIRE" in v[p + t], f"{t} must be RETIRE, got: {v[p + t]}"
    # nothing removed
    registered = git("worktree", "list", "--porcelain", cwd=REAL_REPO)
    assert p + "v0.32.24" in registered
    assert p + "v0.32.11" in registered
