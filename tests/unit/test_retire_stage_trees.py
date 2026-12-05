"""Tests for the SELF-RETIRING retire_stage_trees.sh (Emperor ruling).

The ruling: the release-stage-tree class is RELEASED FROM G3 — a superseded
tree is retired BY RULE.  KEEP by ROLE — THREE roles (current + rollback
target + STAGED-but-not-promoted); ABSOLUTE exceptions (D4 protect: content
exists nowhere else; unpushed commits: per-tree count > 0); dirty is
reported and refused by default; the whole-class pass is non-interactive and
drivable by the promote-success event; `git worktree remove` ONLY (no
--force, no rm -rf, no prune); dry-run is the default.

THE TWO BLOCKERS THIS SUITE PINS (re-dispatch #1):

BLOCKER 1 — the staged, unpromoted release is a KEEP ROLE, and retirement
requires POSITIVE PROOF that a LATER release was promoted (the release
journal must show a successful promote newer than the tree's tag).  Under
the pre-fix code a clean+pushed+unheld STAGED tree classified RETIRE and a
pre-ceremony --apply destroyed it; test_staged_tree_...  is RED against that
code by construction.

BLOCKER 2 — the executor fails CLOSED on the axis that protects live lanes:
an ownership verdict of LIVE or UNKNOWN refuses (the canonical vocabulary is
IMPORTED from scripts/maintenance/disk_reclaim_eligibility.py, never
re-declared); an UNREADABLE /proc/<pid>/cwd is UNKNOWN-HELD, never unheld;
a PARTIAL process census refuses exactly as the core refuses on a partial
ProcessTable.

Synthetic fixtures build a THROWAWAY git repo in pytest tmp — the real host
trees are NEVER touched (dry-run only against the real repo; --apply runs
ONLY against the throwaway fixture).  The real-inventory canary asserts the
PARTITION BY ROLE — never a candidate count, so it stays green as the host
grows.
"""
import json
import os
import re
import subprocess

import pytest

SCRIPT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..",
                 "scripts", "maintenance", "retire_stage_trees.sh")
)
REAL_REPO = "/home/nea/ensemble-src"
REAL_INSTALL_ROOT = "/home/nea/agents-ensemble"
SIDECAR_REL = "dist/ensemble-prod.build-provenance.json"

#: terminal SUCCESS event names (the executor's set — a rollback/abort/fail
#: never proves a promotion).  Duplicated here ON PURPOSE: this is the test's
#: independent oracle for the journal walk; a drift between the two walks is
#: a finding, not a convenience.
_SUCCESS_EVENTS = frozenset({
    "commit", "committed", "promote", "promoted", "success", "succeeded",
    "completed", "complete", "done", "finished", "finish",
})


def run(*args, timeout=300):
    return subprocess.run([SCRIPT, *args], capture_output=True,
                          text=True, timeout=timeout)


def verdicts(out):
    """Parse `VERDICT path ... reasons=...` lines into {path: line}."""
    parsed = {}
    for line in out.splitlines():
        parts = line.split()
        if parts and parts[0] in ("KEEP", "REFUSE", "RETIRE") and len(parts) >= 2:
            parsed[parts[1]] = line
    return parsed


def fields(line):
    """The key=value tokens after `VERDICT path`."""
    out = {}
    for token in line.split()[2:]:
        if "=" in token:
            k, v = token.split("=", 1)
            out[k] = v
    return out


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


def state_json(current, previous, history):
    return {"current": current, "previous": previous,
            "in_flight": None, "history": history}


def write_state(root, doc):
    os.makedirs(os.path.join(str(root), "releases"), exist_ok=True)
    with open(os.path.join(str(root), "releases", "state.json"), "w") as f:
        json.dump(doc, f)


def write_proc_entry(root, pid, *, cwd=None, unreadable=False, exe=None):
    """A fake /proc/<pid> entry.

    ``unreadable=True`` models the root-owned blind spot: the entry is
    PRESENT in the listing but its links cannot be inspected (mode 000 on
    the pid dir) — the shape 233-of-261 entries have on the real host.
    """
    d = os.path.join(str(root), str(pid))
    os.makedirs(d)
    with open(os.path.join(d, "cmdline"), "wb") as f:
        f.write(b"sleeper\x00arg\x00")
    if cwd:
        os.symlink(cwd, os.path.join(d, "cwd"))
    if exe:
        os.symlink(exe, os.path.join(d, "exe"))
    with open(os.path.join(d, "stat"), "w") as f:
        f.write(f"{pid} (sleeper) R " + " ".join(["1"] * 19) + " 999999\n")
    if unreadable:
        os.chmod(d, 0o000)
    return d


def write_census(root, name, rows):
    path = os.path.join(str(root), name)
    with open(path, "w") as f:
        json.dump(rows, f)
    return path


def journal_walk(state):
    """The test's OWN oracle for the release journal (independent of the
    script's walk): staged tags minus later successful promotes."""
    staged, promoted = [], []
    for ev in (state or {}).get("history") or []:
        name = str(ev.get("event", "")).strip().lower()
        detail = str(ev.get("detail", ""))
        m = re.search(r"release\s+(v[\w.+-]+)\s+staged\b", detail)
        if name == "staged" and m:
            staged.append(m.group(1))
            continue
        if name in _SUCCESS_EVENTS:
            m = (re.search(r"promote\s+(v[\w.+-]+)\s+committed\b", detail)
                 or re.search(r"release\s+(v[\w.+-]+)\s+promoted\b", detail))
            if m:
                promoted.append(m.group(1))
                if m.group(1) in staged:
                    staged.remove(m.group(1))
    return staged, promoted


@pytest.fixture(scope="module")
def fixture_repo(tmp_path_factory):
    """Throwaway repo + origin/latest + stage-tree fixtures + install roots.

      wt-stage-v9.9.9     @ v9.9.9  clean, pushed      -> KEEP current-release
      wt-stage-v9.9.7     @ v9.9.7  DIRTY              -> KEEP rollback-target
                                                         (role beats dirty)
      wt-stage-v9.9.10    @ v9.9.10 clean, pushed, UNHELD,
                                    journal says STAGED-> KEEP staged-release
                                    (THE BLOCKER-1 REGRESSION: the pre-fix
                                    code classified it RETIRE)
      wt-stage-v9.9.6     @ v9.9.6  clean, pushed      -> RETIRE (superseded,
                                    successor proven, permissive census)
      wt-stage-v9.9.8     @ never-pushed commit        -> REFUSE unpushed=1
      wt-stage-v9.9.5-d4  @ orphan commit              -> REFUSE D4-protect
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
    # the STAGED, NOT-YET-PROMOTED release: newer than everything, pushed
    # (the stage lane pushes the release tag), and its tree is clean+unheld —
    # hygiene alone would classify RETIRE; only the staged ROLE protects it.
    g = commit_file(src, "app.txt", "g\n", "v9.9.10 content (staged)")
    git("tag", "v9.9.10", cwd=src)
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
    # UNPUSHED commit C — branches off B, NEVER pushed: origin/latest (at G)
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
    wts["current"] = str(add_stage_worktree(src, base / "wt-stage-v9.9.9", b))
    wts["unpushed"] = str(add_stage_worktree(src, base / "wt-stage-v9.9.8", c))
    wts["rollback"] = str(add_stage_worktree(src, base / "wt-stage-v9.9.7", d, dirt=True))
    wts["d4"] = str(add_stage_worktree(src, base / "wt-stage-v9.9.5-d4", e))
    wts["retire"] = str(add_stage_worktree(src, base / "wt-stage-v9.9.6", f))
    wts["staged"] = str(add_stage_worktree(src, base / "wt-stage-v9.9.10", g))

    # ---- install roots ----------------------------------------------------
    staged_ev = {"ts": "2026-12-06T09:00:00Z", "event": "staged",
                 "detail": f"release v9.9.10 staged at {base}/releases/v9.9.10 "
                           "(rollback_safe=true) — awaiting ceremony"}
    commit_ev = {"ts": "2026-12-06T08:00:00Z", "event": "commit",
                 "detail": "promote v9.9.9 committed (gate+soak green; "
                           "previous=v9.9.7; verify_elapsed_s=44s)"}
    rollback_ev = {"ts": "2026-12-06T07:00:00Z", "event": "rollback",
                   "detail": "promote v9.9.8 rolled_back (gate red) — proves nothing"}

    install_full = base / "install-full"           # staged + a SUCCESSFUL promote
    write_state(install_full,
                state_json("v9.9.9", "v9.9.7", [commit_ev, staged_ev, rollback_ev]))
    install_no_commit = base / "install-nocommit"  # staged, NOTHING promoted
    write_state(install_no_commit, state_json("v9.9.9", "v9.9.7", [staged_ev]))
    install_old_commit = base / "install-oldcommit"  # promote of v9.9.6 only
    write_state(install_old_commit, state_json(
        "v9.9.9", "v9.9.7",
        [{"ts": "2026-12-06T06:00:00Z", "event": "commit",
          "detail": "promote v9.9.6 committed (gate+soak green)"}]))
    install_empty = base / "install-empty"         # NO journal at all
    os.makedirs(install_empty, exist_ok=True)

    # ---- fake /proc roots -------------------------------------------------
    proc_empty = base / "proc-empty"               # complete census, no holder
    os.makedirs(proc_empty, exist_ok=True)
    proc_holder = base / "proc-holder"             # complete, one cwd holder
    os.makedirs(proc_holder, exist_ok=True)
    write_proc_entry(proc_holder, 42421, cwd=wts["retire"])
    proc_unreadable = base / "proc-unreadable"     # PARTIAL: one blind entry
    os.makedirs(proc_unreadable, exist_ok=True)
    blind = write_proc_entry(proc_unreadable, 42499, cwd=wts["retire"],
                             unreadable=True)
    # a second holder OUTSIDE any candidate tree — must not refuse them
    write_proc_entry(proc_holder, 42420, cwd=str(src))

    yield {"base": base, "src": str(src), "wts": wts,
           "install_full": str(install_full),
           "install_no_commit": str(install_no_commit),
           "install_old_commit": str(install_old_commit),
           "install_empty": str(install_empty),
           "proc_empty": str(proc_empty),
           "proc_holder": str(proc_holder),
           "proc_unreadable": str(proc_unreadable)}

    # restore perms so tmp cleanup can remove the blind entry
    os.chmod(blind, 0o755)


# --------------------------------------------------------------------------
# shared permissive context: complete proc census, permissive ownership
# census, proving journal — so each per-axis test isolates ITS axis.
# --------------------------------------------------------------------------

def permissive_args(fr, tmp_path, *, install="install_full", census=None):
    args = ["--repo", fr["src"], "--install-root", fr[install],
            "--proc-root", fr["proc_empty"]]
    if census is None:
        census = write_census(tmp_path, "census-permissive.json",
                              {"wt.active.closed-elsewhere": {
                                  "path": "/elsewhere/other-tree",
                                  "state": "closed", "slug": "closed-lane",
                                  "task": "a-lane-that-is-not-here"}})
    args += ["--census", census]
    return args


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


def test_cold_run_fails_closed_names_the_missing_proof(fixture_repo, tmp_path):
    """NO --staged, NO journal, NO census: nothing retires.

    A tree is not retired merely because it is clean, pushed and unheld —
    the refusal must NAME the missing proof (no release journal => the
    successor-promoted requirement cannot be satisfied).  The install root
    is pointed at an EMPTY dir: the default install root belongs to the
    real host and must never leak into a synthetic verdict.
    """
    fr = fixture_repo
    empty = os.path.join(str(tmp_path), "install-cold-empty")
    os.makedirs(empty, exist_ok=True)
    r = run("--repo", fr["src"], "--install-root", empty)
    assert r.returncode == 0, r.stderr
    assert "staged-source=none" in r.stdout
    v = verdicts(r.stdout)
    for key in ("retire", "staged", "current"):
        line = v[fr["wts"][key]]
        assert "REFUSE" in line, f"fail-closed expected for {key}: {line}"
        assert "successor-unproven(no-release-journal)" in line, line


def test_whole_class_partition(fixture_repo, tmp_path):
    """The synthetic partition under a fully permissive context."""
    fr = fixture_repo
    r = run(*permissive_args(fr, tmp_path))
    assert r.returncode == 0, r.stderr
    v = verdicts(r.stdout)
    assert "KEEP" in v[fr["wts"]["current"]] and "current-release" in v[fr["wts"]["current"]]
    assert "KEEP" in v[fr["wts"]["rollback"]] and "rollback-target" in v[fr["wts"]["rollback"]]
    assert "KEEP" in v[fr["wts"]["staged"]] and "staged-release" in v[fr["wts"]["staged"]]
    assert "RETIRE" in v[fr["wts"]["retire"]]
    assert "REFUSE" in v[fr["wts"]["unpushed"]]
    assert "REFUSE" in v[fr["wts"]["d4"]]


# --------------------------------------------------------------------------
# BLOCKER 1 — the staged, unpromoted release is a KEEP ROLE
# --------------------------------------------------------------------------

def fresh_retire_tree(fr, tmp_path, name):
    """A DISPOSABLE clean+pushed superseded tree for an --apply test.

    `git worktree remove` is destructive, so apply tests never spend the
    module-scoped fixture's own v9.9.6 tree — each builds a fresh one at the
    same (already pushed, already tagged) commit.
    """
    path = os.path.join(str(tmp_path), name)
    subprocess.run(["git", "-C", fr["src"], "worktree", "add", "--detach",
                    path, "v9.9.6"], check=True, capture_output=True)
    os.makedirs(os.path.join(path, "dist"), exist_ok=True)
    with open(os.path.join(path, SIDECAR_REL), "w") as f:
        f.write('{"artifact_sha256": "fixture"}\n')
    return path


def test_staged_tree_classifies_keep_when_clean_pushed_unheld(fixture_repo, tmp_path):
    """THE BLOCKER-1 REGRESSION (RED against the pre-fix code).

    The staged tree is clean, pushed, unheld, D4-elsewhere — hygiene alone
    classified it RETIRE and a pre-ceremony --apply destroyed the release.
    The staged-release ROLE keeps it.
    """
    fr = fixture_repo
    args = permissive_args(fr, tmp_path)
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["staged"]]
    assert "KEEP" in line, f"staged tree must KEEP, got: {line}"
    assert "staged-release" in line, line
    assert "dirty=0" in line and "unpushed=0" in line and "held=no" in line, line
    # auto-detection agrees with the journal the state file records
    assert "staged-source=journal" in r.stdout


def test_explicit_staged_flag_protects_without_a_journal(fixture_repo, tmp_path):
    """--staged <tag> is sufficient: a caller that KNOWS the tag MUST pass it."""
    fr = fixture_repo
    census = write_census(tmp_path, "census-permissive.json",
                          {"wt.active.closed-elsewhere": {
                              "path": "/elsewhere/other", "state": "closed"}})
    r = run("--repo", fr["src"], "--install-root", fr["install_empty"],
            "--proc-root", fr["proc_empty"], "--census", census,
            "--staged", "v9.9.10")
    assert r.returncode == 0, r.stderr
    assert "staged-source=cli" in r.stdout
    line = verdicts(r.stdout)[fr["wts"]["staged"]]
    assert "KEEP" in line and "staged-release" in line, line


# --------------------------------------------------------------------------
# BLOCKER 1 — successor-promoted proof (fail closed, named)
# --------------------------------------------------------------------------

def test_no_journal_and_no_staged_refusal_names_the_missing_proof(fixture_repo, tmp_path):
    """Empty install root: the refusal NAMES the missing journal."""
    fr = fixture_repo
    r = run("--repo", fr["src"], "--install-root", fr["install_empty"],
            "--proc-root", fr["proc_empty"])
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line
    assert "successor-unproven(no-release-journal)" in line, line


def test_staged_but_never_promoted_tree_not_retired(fixture_repo, tmp_path):
    """A journal with NO successful promote proves no successor: refuse."""
    fr = fixture_repo
    r = run("--repo", fr["src"], "--install-root", fr["install_no_commit"],
            "--proc-root", fr["proc_empty"])
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line
    assert "successor-unproven(no-successful-promotion-in-journal)" in line, line


def test_promoted_but_not_newer_refused(fixture_repo, tmp_path):
    """The newest proven promote is the tree's OWN release: not a successor."""
    fr = fixture_repo
    r = run("--repo", fr["src"], "--install-root", fr["install_old_commit"],
            "--proc-root", fr["proc_empty"])
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line
    assert "successor-unproven(no-promoted-release-newer-than:v9.9.6)" in line, line


# --------------------------------------------------------------------------
# per-axis refusals (each isolated by the permissive context)
# --------------------------------------------------------------------------

def test_unpushed_tree_refused_and_count_named(fixture_repo, tmp_path):
    fr = fixture_repo
    r = run(*permissive_args(fr, tmp_path))
    line = verdicts(r.stdout)[fr["wts"]["unpushed"]]
    assert "REFUSE" in line
    assert "unpushed=1" in line, f"count must be NAMED: {line}"


def test_d4_nowhere_else_refused_and_reason_named(fixture_repo, tmp_path):
    fr = fixture_repo
    r = run(*permissive_args(fr, tmp_path))
    line = verdicts(r.stdout)[fr["wts"]["d4"]]
    assert "REFUSE" in line
    assert "D4-protect" in line, f"D4 reason must be NAMED: {line}"
    assert "nowhere-else" in line


def test_dirty_tree_reported_dirty_and_refused_by_default(fixture_repo, tmp_path):
    fr = fixture_repo
    r = run(*permissive_args(fr, tmp_path))
    line = verdicts(r.stdout)[fr["wts"]["unpushed"]]  # untouched tree
    assert "dirty=0" in line
    r2 = run("--repo", fr["src"], "--install-root", fr["install_full"],
             "--proc-root", fr["proc_empty"])
    line = verdicts(r2.stdout)[fr["wts"]["rollback"]]
    # the rollback tree is dirty yet KEPT (role = never retired): role beats
    # dirty, and the dirt is still VISIBLE on the line.
    assert "KEEP" in line and "rollback-target" in line and "dirty=1" in line, line


def test_keep_set_by_role_never_retired_even_when_named(fixture_repo, tmp_path):
    fr = fixture_repo
    r = run(*permissive_args(fr, tmp_path),
            "--current", "v9.9.9", "--rollback", "v9.9.7")
    v = verdicts(r.stdout)
    assert "KEEP" in v[fr["wts"]["current"]] and "current-release" in v[fr["wts"]["current"]]
    assert "KEEP" in v[fr["wts"]["rollback"]] and "rollback-target" in v[fr["wts"]["rollback"]]
    assert "KEEP" in v[fr["wts"]["staged"]] and "staged-release" in v[fr["wts"]["staged"]]


# --------------------------------------------------------------------------
# BLOCKER 2 — the process census: unknown-held and completeness
# --------------------------------------------------------------------------

def test_unreadable_proc_entry_is_unknown_held_and_refused(fixture_repo, tmp_path):
    """An UNREADABLE /proc/<pid>/cwd is UNKNOWN-HELD — never unheld."""
    fr = fixture_repo
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = fr["proc_unreadable"]
    r = run(*args)
    assert r.returncode == 0, r.stderr
    assert "proc-census=partial(" in r.stdout
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line
    assert "proc-census-partial(" in line, line
    assert "unknown-held" in line, line


def test_partial_proc_census_refuses_even_with_no_holder(fixture_repo, tmp_path):
    """Incompleteness ALONE refuses: a blind entry may hold the tree."""
    fr = fixture_repo
    root = os.path.join(str(tmp_path), "proc-blind-only")
    os.makedirs(root)
    blind = write_proc_entry(root, 42500, unreadable=True)  # cwd unreadable
    try:
        args = permissive_args(fr, tmp_path)
        args[args.index("--proc-root") + 1] = root
        r = run(*args)
        assert r.returncode == 0, r.stderr
        line = verdicts(r.stdout)[fr["wts"]["retire"]]
        assert "REFUSE" in line
        assert "proc-census-partial(" in line and "unknown-held" in line, line
    finally:
        os.chmod(blind, 0o755)  # let tmp cleanup remove the entry


def test_visible_holder_refused_with_pid_named(fixture_repo, tmp_path):
    fr = fixture_repo
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = fr["proc_holder"]
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line
    assert "held=pids:42421" in line, f"holder pid must be NAMED: {line}"


def test_holder_elsewhere_does_not_refuse(fixture_repo, tmp_path):
    """The holder's cwd is the SOURCE checkout, not the candidate tree."""
    fr = fixture_repo
    root = os.path.join(str(tmp_path), "proc-elsewhere")
    os.makedirs(root)
    write_proc_entry(root, 42420, cwd=fr["src"])  # holder OUTSIDE the tree
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = root
    r = run(*args)
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "RETIRE" in line, f"a holder outside the tree must not refuse: {line}"
    assert "held=no" in line


# --------------------------------------------------------------------------
# BLOCKER 2 — the ownership census gate (canonical vocabulary, imported)
# --------------------------------------------------------------------------

def test_ownership_live_lane_refused(fixture_repo, tmp_path):
    fr = fixture_repo
    census = write_census(tmp_path, "census-live.json", {
        "wt.claim.live-lane": {"path": fr["wts"]["retire"], "state": "active",
                               "slug": "live-lane", "task": "running-commission"}})
    r = run(*permissive_args(fr, tmp_path, census=census))
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line
    assert "ownership=OWNED_BY_LIVE_LANE" in line, line


def test_ownership_unknown_state_refused(fixture_repo, tmp_path):
    """A census row whose state cannot be established refuses — fail closed.

    `state: staged` (the ceremony lane's own claim shape) is deliberately in
    the neither-alive-nor-dead set: a staged claim is not proof of death.
    """
    fr = fixture_repo
    census = write_census(tmp_path, "census-staged.json", {
        "wt.claim.stage-lane": {"path": fr["wts"]["retire"], "state": "staged",
                                "slug": "stage-lane", "stage_tag": "v9.9.6"}})
    r = run(*permissive_args(fr, tmp_path, census=census))
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line
    assert "ownership=OWNERSHIP_UNKNOWN" in line, line


def test_ownership_closed_lane_permissive(fixture_repo, tmp_path):
    fr = fixture_repo
    census = write_census(tmp_path, "census-dead.json", {
        "wt.claim.done-lane": {"path": fr["wts"]["retire"], "state": "closed",
                               "slug": "done-lane", "task": "closed-commission"}})
    r = run(*permissive_args(fr, tmp_path, census=census))
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "RETIRE" in line, f"a CLOSED lane releases the tree: {line}"
    assert "ownership=OWNED_BY_DEAD_LANE" in line


def test_ownership_not_owned_permissive(fixture_repo, tmp_path):
    """A COMPLETE census that claims nothing else: NOT_OWNED, may proceed."""
    fr = fixture_repo
    r = run(*permissive_args(fr, tmp_path))
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "RETIRE" in line, line
    assert "ownership=NOT_OWNED" in line
    # NOT_APPLICABLE rides the same permissive membership (the executor never
    # declares the class not-applicable — stage trees ARE lane-ownable — so
    # it is not reachable from KV rows; NOT_OWNED and DEAD_LANE cover the
    # permissive end-to-end surface).


def test_empty_census_is_incomplete_and_refused(fixture_repo, tmp_path):
    """`{}` is the documented failure shape of a census read — NOT a clear."""
    fr = fixture_repo
    census = write_census(tmp_path, "census-empty.json", {})
    r = run(*permissive_args(fr, tmp_path, census=census))
    assert "ownership-census=incomplete(empty-read)" in r.stdout
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line
    assert "ownership=OWNERSHIP_UNKNOWN" in line and "census_read_incomplete" in line, line


def test_missing_census_source_refused(fixture_repo, tmp_path):
    fr = fixture_repo
    args = ["--repo", fr["src"], "--install-root", fr["install_full"],
            "--proc-root", fr["proc_empty"]]
    r = run(*args)
    assert "ownership-census=unavailable(no-census-source)" in r.stdout
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line
    assert "ownership=OWNERSHIP_UNKNOWN" in line, line


# --------------------------------------------------------------------------
# --apply: exact command discipline (DESTRUCTIVE — these run LAST: the
# whole-class pass retires every fully-proven tree in the fixture, including
# the module fixture's own v9.9.6 tree, so no dry-run test may follow them
# and each apply test builds its OWN disposable retire target).
# --------------------------------------------------------------------------

def test_json_mode_carries_roles_and_census_status(fixture_repo, tmp_path):
    fr = fixture_repo
    r = run(*permissive_args(fr, tmp_path), "--json")
    assert r.returncode == 0, r.stderr
    doc = json.loads(r.stdout)
    assert doc["staged"] == ["v9.9.10"]
    assert doc["staged_source"] == "journal"
    assert "v9.9.9" in doc["promoted_journal"]
    assert doc["proc_census"]["complete"] is True
    assert doc["ownership_census"]["complete"] is True
    assert doc["ownership_vocabulary"]["imported"] is True
    roles = {c["role"] for c in doc["keep"]}
    assert roles == {"current-release", "rollback-target", "staged-release"}


def test_apply_retires_only_the_fully_proven_tree(fixture_repo, tmp_path):
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-apply-b")
    r = run(*permissive_args(fr, tmp_path), "--apply")
    assert r.returncode == 0, r.stderr
    # EXACT command discipline: git worktree remove, no --force
    assert f"removing: git worktree remove {target}" in r.stdout
    assert "--force" not in r.stdout and "rm -rf" not in r.stdout
    assert "prune" not in r.stdout
    # TWO trees are fully proven in this class: the disposable target AND the
    # module fixture's own v9.9.6 tree (every earlier dry-run test shows it
    # RETIRE).  Both go; nothing else does.
    assert "applied: removed=2" in r.stdout
    assert not os.path.exists(target)
    assert not os.path.exists(fr["wts"]["retire"])
    registered = git("worktree", "list", "--porcelain", cwd=fr["src"])
    assert target not in registered
    assert fr["wts"]["retire"] not in registered
    # every KEEP-by-role and REFUSED-by-axis tree survives
    for key in ("current", "rollback", "staged", "unpushed", "d4"):
        assert os.path.isdir(fr["wts"][key]), f"{key} tree must survive"
        assert fr["wts"][key] in registered


def test_apply_staged_role_survives_that_retires_the_superseded_tree(fixture_repo, tmp_path):
    """A pre-ceremony --apply removes the SUPERSEDED tree — NEVER the staged one."""
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-apply-a")
    r = run(*permissive_args(fr, tmp_path), "--apply")
    assert r.returncode == 0, r.stderr
    assert f"removing: git worktree remove {target}" in r.stdout
    assert os.path.isdir(fr["wts"]["staged"]), "STAGED TREE MUST SURVIVE --apply"
    assert not os.path.exists(target)
    registered = git("worktree", "list", "--porcelain", cwd=fr["src"])
    assert fr["wts"]["staged"] in registered
    assert target not in registered


def test_apply_with_cold_context_removes_nothing(fixture_repo, tmp_path):
    """--apply without a census / journal / proc seam refuses, removes nothing."""
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-apply-c")
    empty = os.path.join(str(tmp_path), "install-cold-empty")
    os.makedirs(empty, exist_ok=True)
    survivors = [w for k, w in fr["wts"].items() if k != "retire"]
    before = git("worktree", "list", "--porcelain", cwd=fr["src"])
    r = run("--repo", fr["src"], "--install-root", empty, "--apply")
    registered = git("worktree", "list", "--porcelain", cwd=fr["src"])
    for w in survivors:
        assert os.path.isdir(w), f"COLD --apply MUST NOT REMOVE: {w}"
        assert w in registered and w in before
    assert os.path.isdir(target), "COLD --apply MUST NOT REMOVE the proven tree either"
    assert target in registered
    assert "removing:" not in r.stdout


# --------------------------------------------------------------------------
# real-inventory canary (READ-ONLY: dry-run against the real repo)
# --------------------------------------------------------------------------

def test_real_inventory_partition_canary():
    """The LIVE class, asserted BY ROLE — never by a candidate count.

    The count-pin is exactly what hid Blocker 1 (a staged tree was counted
    into "the remainder").  This canary:
      1. derives current / rollback / staged tags from the install root's
         own release state (the same authority the executor reads);
      2. asserts the tree carrying each keep-role tag is KEEP *with that
         role named* — in particular THE STAGED TREE IS KEEP;
      3. asserts the partition INVARIANTS on every candidate: any failing
         axis implies REFUSE with that axis named; RETIRE implies every
         axis permissive;
      4. removes nothing.
    A host that grows (new trees, a newer staged release) stays green.
    """
    state = {}
    if os.path.isfile(os.path.join(REAL_INSTALL_ROOT, "releases", "state.json")):
        with open(os.path.join(REAL_INSTALL_ROOT, "releases", "state.json"),
                  encoding="utf-8") as fh:
            state = json.load(fh)
    staged_tags, _promoted = journal_walk(state)
    role_tags = []
    if state.get("current"):
        role_tags.append(("current-release", state["current"]))
    if state.get("previous"):
        role_tags.append(("rollback-target", state["previous"]))
    for t in staged_tags:
        role_tags.append(("staged-release", t))

    r = run("--repo", REAL_REPO)
    assert r.returncode == 0, r.stderr
    v = verdicts(r.stdout)
    assert v, "no candidates parsed — is the real class gone?"

    # (2) every keep-role tag that HAS a tree in the class is KEEP by role
    seen_roles = {}
    for path, line in v.items():
        f = fields(line)
        tag = f.get("tag")
        if tag and tag != "-":
            for role, want in role_tags:
                if tag == want:
                    seen_roles[role] = path
                    assert "KEEP" in line, f"{role} tree must KEEP: {line}"
                    assert role in line, f"role must be NAMED: {line}"
    if any(os.path.isdir(p) for p in
           ["/home/nea/ensemble-src-wt-stage-" + t for _, t in role_tags]):
        assert "staged-release" in seen_roles or not staged_tags, \
            f"the staged tree must be KEEP: {seen_roles}"

    # (3) partition invariants — per candidate, no counts
    for path, line in v.items():
        f = fields(line)
        verdict = line.split()[0]
        reasons = f.get("reasons", "-")
        if verdict == "KEEP":
            assert reasons in ("current-release", "rollback-target",
                               "staged-release"), f"KEEP needs a role: {line}"
            continue
        refuse_if = [
            # (needle, failing?, named-in-reasons?) — a failing axis must
            # produce REFUSE and the axis must be NAMED in the refusal.
            ("dirty", lambda: int(f.get("dirty", "0")) > 0,
             lambda: "dirty=" in reasons),
            ("unpushed", lambda: f.get("unpushed", "0") not in ("0", "unknown"),
             lambda: "unpushed=" in reasons),
            ("D4-protect", lambda: f.get("d4") == "nowhere-else",
             lambda: "D4-protect" in reasons),
            ("held=pids", lambda: f.get("held", "no").startswith("yes"),
             lambda: "held=pids" in reasons),
            ("held=unknown", lambda: f.get("held") == "unknown",
             lambda: "unknown-held" in reasons or "held=unknown" in reasons),
            ("proc-census", lambda: "proc-census" in reasons,
             lambda: "proc-census" in reasons),
            ("ownership=", lambda: "ownership=" in reasons,
             lambda: "ownership=" in reasons),
            ("successor-unproven", lambda: "successor-unproven" in reasons,
             lambda: "successor-unproven" in reasons),
        ]
        for needle, cond, named in refuse_if:
            if cond():
                assert verdict == "REFUSE", \
                    f"failing axis {needle} must REFUSE: {line}"
                assert named(), f"axis {needle} must be NAMED: {line}"
        if verdict == "RETIRE":
            assert int(f.get("dirty", "1")) == 0 and f.get("unpushed") == "0" \
                and f.get("held") == "no" and f.get("d4") == "elsewhere" \
                and reasons == "-", f"RETIRE must be fully permissive: {line}"

    # (4) nothing removed
    registered = git("worktree", "list", "--porcelain", cwd=REAL_REPO)
    for path in v:
        assert path in registered, f"CANARY MUST NOT DEREGISTER: {path}"
        assert os.path.isdir(path), f"CANARY MUST NOT REMOVE: {path}"
