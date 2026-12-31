"""THE S2-O3 CREATOR-GONE LEG + THE SINGLE-TREE CLOSE PATH (2026-12-27).

WHAT THIS SUITE PINS
--------------------
The house stage-tree close executor (``scripts/maintenance/retire_stage_trees.sh``)
gained two things, and this suite is the oracle for both.

1. **S2-O3 — THE CREATOR-GONE OWNERSHIP LEG.**  The Close Gate's S2 has two
   ownership legs (S2-O1 the creation receipt, S2-O2 the claim row) and
   NEITHER can hold for a tree whose creating lane is GONE and which wrote NO
   claim row: the devops cut lanes write no ``wt.claim.*`` row (none since
   2026-12-26), the census read is INCOMPLETE (a partition-scoped read is not
   a whole-table read), so the executor classified such trees
   ``ownership=OWNERSHIP_UNKNOWN`` and refused them forever.  S2-O3 answers
   the SAME question from the other side — the creator's INSTANCE is
   TERMINAL, the registry attributes the tree to that creator's row, the
   version's promote COMPLETED and nothing holds the tree — and it does so
   only when ALL FOUR legs hold.  Every failing leg refuses with its OWN
   DISTINCT token, never conflated with the existing S2 reasons
   (``no-claim-row`` / ``claim-row-lacks-release`` / ``claim-row-stale``):

   ==================================  =============================
   leg                                 token
   ==================================  =============================
   (i)   REGISTRY ATTRIBUTION          ``registry-attribution-absent``
   (ii)  CREATOR INSTANCE TERMINAL     ``creator-not-terminal``
   (iii) S1 DONE-PURPOSE               ``purpose-not-done``
   (iv)  S4 UNOCCUPIED                 ``tree-occupied`` /
                                        ``occupancy-unknown``
   ==================================  =============================

   A tree with NO owner-bearing census row at all is the EXISTING S2 reason
   ``no-claim-row`` (the cure is the creation-time claim row, not a guess).

   The leg is consulted ONLY when the ordinary ownership gate refused with
   ``OWNERSHIP_UNKNOWN``: a LIVE lane's claim is never overridden by it.

2. **THE SINGLE-TREE CLOSE PATH (``--close <path>``).**  The same ladder
   (S1-S6, the same gate, the same refusal vocabulary) for ONE tree, so ANY
   lane — not only the executor's own whole-class ``--apply`` pass — closes a
   stage tree with the SAME evidence: the pre-apply S6 attestation (always),
   the house ``wt-stage-close:`` receipt line (with a RESOLVED symbolic
   ``git_head`` — POK wt-receipt-01), the registry before/after counts and
   the PRINTED KV row action (the RETIRE-EXECUTOR ``jsonb_set`` shape with
   the row KEPT — POK wt-claim-01 — never the git lane's delete shape).

FIXTURE DISCIPLINE
------------------
Every fixture is a THROWAWAY git repo under pytest's ``tmp_path`` — the real
host trees are NEVER touched, and the close path only ever removes a
synthetic tree.  The escape guard below refuses any path argument that
resolves into a LIVE-SHAPED root (the real repo / the real install root /
the live ``ensemble-src-wt-*`` sibling family): the 2026-10-12 incident
(two live installs deleted by an unfenced fixture) is the precedent.
"""
import ast
import json
import os
import re
import subprocess

import pytest

SCRIPT = (
    # OLD-RED SEAM: point this at the BASE script (`git show
    # 026d518ed:scripts/maintenance/retire_stage_trees.sh > /tmp/old-retire.sh`)
    # to prove a new pin is RED against the pre-fix executor.
    os.environ.get("RETIRE_STAGE_TREES_SCRIPT_OVERRIDE")
    or os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..",
                     "scripts", "maintenance", "retire_stage_trees.sh")
    )
)
REAL_REPO = "/home/nea/ensemble-src"
REAL_INSTALL_ROOT = "/home/nea/agents-ensemble"
SIDECAR_REL = "dist/ensemble-prod.build-provenance.json"
FE_SIDECAR_REL = ("frontend/dist/frontend/browser/"
                  "index.html.build-provenance.json")

#: the LIVE-SHAPED roots a synthetic test must never resolve
LIVE_SHAPED_ROOTS = tuple(
    os.path.realpath(p) for p in (REAL_REPO, REAL_INSTALL_ROOT)
)

#: the flags whose NEXT argument is a path the escape guard inspects
_PATH_FLAGS = ("--repo", "--install-root", "--proc-root", "--census",
               "--instance-status", "--evidence-dir", "--close")


def _assert_not_live_shaped(args):
    """THE ESCAPE GUARD — no path argument may resolve into a live root."""
    args = list(args)
    for i, arg in enumerate(args):
        if arg in _PATH_FLAGS and i + 1 < len(args):
            resolved = os.path.realpath(args[i + 1])
            for root in LIVE_SHAPED_ROOTS:
                assert not (
                    resolved == root or resolved.startswith(root + os.sep)
                ), (
                    f"ESCAPE GUARD: {arg} resolves to a LIVE-SHAPED path "
                    f"({resolved}) — synthetic tests must pass a tmp path"
                )
            parts = resolved.split(os.sep)
            live_sibling = (
                len(parts) == 4
                and parts[1] == "home" and parts[2] == "nea"
                and parts[3].startswith("ensemble-src-wt-")
            )
            assert not live_sibling, (
                f"ESCAPE GUARD: {arg} resolves to a live sibling worktree "
                f"({resolved}) — synthetic tests must pass a tmp path"
            )


def run(*args, timeout=300, fence=True, env=None):
    """Run the executor.  ``fence=True`` enforces the escape guard."""
    if fence:
        _assert_not_live_shaped(args)
    environ = dict(os.environ)
    if env:
        environ.update(env)
    return subprocess.run([SCRIPT, *args], capture_output=True, text=True,
                          timeout=timeout, env=environ)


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


def rich_sidecar(kind):
    """A sidecar carrying the SEVEN recorded keys (the house key set)."""
    return json.dumps({
        "artifact_path": f"dist/ensemble-prod" if kind == "be"
        else "frontend/dist/frontend/browser/index.html",
        "artifact_sha256": f"{'be' if kind == 'be' else 'fe'}" * 64,
        "build_at": "2026-12-27T10:00:00Z",
        "build_tool": "fixture-tool",
        "git_dirty": False,
        "git_head": "0" * 40,
        "git_head_short": "0" * 8,
    })


def write_sidecars(tree):
    """BOTH build-provenance sidecars, at their EXACT depths."""
    be = os.path.join(str(tree), SIDECAR_REL)
    os.makedirs(os.path.dirname(be), exist_ok=True)
    with open(be, "w") as f:
        f.write(rich_sidecar("be"))
    fe = os.path.join(str(tree), *FE_SIDECAR_REL.split("/"))
    os.makedirs(os.path.dirname(fe), exist_ok=True)
    with open(fe, "w") as f:
        f.write(rich_sidecar("fe"))


def fresh_stage_tree(fr, tmp_path, name):
    """A DISPOSABLE class-member stage tree (detached at v9.9.6).

    ``git worktree remove`` is destructive, so every close test spends its
    OWN tree: the module fixture's tree stays for the read-only assertions.
    """
    path = os.path.join(str(tmp_path), name)
    subprocess.run(["git", "-C", fr["src"], "worktree", "add", "--detach",
                    path, "v9.9.6"], check=True, capture_output=True)
    write_sidecars(path)
    return path


def write_state(root, current, previous, history, release_dirs=()):
    releases = os.path.join(str(root), "releases")
    os.makedirs(releases, exist_ok=True)
    with open(os.path.join(releases, "state.json"), "w") as f:
        json.dump({"current": current, "previous": previous,
                   "in_flight": None, "history": history}, f)
    for name in release_dirs:
        os.makedirs(os.path.join(releases, name), exist_ok=True)


def write_census(root, name, rows, context_keys=None, ambiguous_keys=None):
    """A WHOLE-TABLE census read (the shape the executor requires)."""
    doc = {"scope": "whole-table", "rows": rows}
    if context_keys is not None:
        doc["context_keys"] = context_keys
    if ambiguous_keys is not None:
        doc["ambiguous_keys"] = ambiguous_keys
    path = os.path.join(str(root), name)
    with open(path, "w") as f:
        json.dump(doc, f)
    return path


def write_instance_status(root, name, statuses, read_at=None):
    path = os.path.join(str(root), name)
    with open(path, "w") as f:
        json.dump({"read_at": read_at or "2026-12-27T09:00:00Z",
                   "source": "instances", "statuses": statuses}, f)
    return path


def write_proc_entry(root, pid, cwd):
    """A fake /proc/<pid> entry whose cwd is inside the tree (a HOLDER)."""
    d = os.path.join(str(root), str(pid))
    os.makedirs(d)
    uid = os.getuid()
    with open(os.path.join(d, "status"), "w") as f:
        f.write(f"Name:\tsleeper\nState:\tS (sleeping)\n"
                f"Uid:\t{uid}\t{uid}\t{uid}\t{uid}\n")
    with open(os.path.join(d, "cmdline"), "wb") as f:
        f.write(b"sleeper\x00")
    os.symlink(cwd, os.path.join(d, "cwd"))
    with open(os.path.join(d, "stat"), "w") as f:
        f.write(f"{pid} (sleeper) R " + " ".join(["1"] * 19) + " 999999\n")
    return d


def git_shim(tmp_path, name, body):
    """A `git` shim placed FIRST on PATH for ONE script subprocess.

    Everything passes through to /usr/bin/git except what the body
    intercepts.  The shim is never on the test's own PATH.
    """
    bin_dir = os.path.join(str(tmp_path), name)
    os.makedirs(bin_dir, exist_ok=True)
    shim = os.path.join(bin_dir, "git")
    with open(shim, "w") as f:
        f.write("#!/usr/bin/env bash\n" + body)
    os.chmod(shim, 0o755)
    return bin_dir


def owner_row(tree, *, head_sha=None, branch=None, state="active",
              instance="inst-creator", release_fields=True):
    """A `wt.claim.<slug>` owner row for the tree.

    The WRITTEN field contract (`release_version` = the tag without its
    leading `v`, `stage_tag` = the tag) rides by default — the close path
    re-reads it and refuses `claim-row-lacks-release` without it.
    """
    row = {"path": str(tree), "state": state, "slug": "house-lane",
           "task": "house-reliability-pack", "owner_instance": instance}
    if release_fields:
        row["release_version"] = "9.9.6"
        row["stage_tag"] = "v9.9.6"
    if head_sha is not None:
        row["head_sha"] = head_sha
    if branch is not None:
        row["branch"] = branch
    return row


@pytest.fixture(scope="module")
def fixture_repo(tmp_path_factory):
    """Throwaway repo + origin/latest + a stage-tree class member.

      src                 the canonical checkout (never a candidate)
      wt-stage-v9.9.6     @ v9.9.6  detached, both sidecars — THE candidate
      feature/house-lane  the owner lane's branch, AT v9.9.6's commit

    Install roots:
      install-full       the journal proves v9.9.6's AND v9.9.9's promote
      install-nopurpose  the journal proves ONLY v9.9.9's promote (S1 fails)
      install-proven     like install-full + a surviving release manifest
                         whose binary_sha256 matches the sidecar (S2a)
    """
    base = tmp_path_factory.mktemp("s2o3-fixture")
    origin = base / "origin.git"
    src = base / "src"
    subprocess.run(["git", "init", "--bare", "-b", "latest", str(origin)],
                   check=True, capture_output=True)
    subprocess.run(["git", "init", "-b", "main", str(src)],
                   check=True, capture_output=True)
    git("config", "user.email", "t@example.test", cwd=src)
    git("config", "user.name", "fixture", cwd=src)
    git("remote", "add", "origin", str(origin), cwd=src)
    # the real class ignores the build output (the FE sidecar lives under
    # frontend/dist/) — the fixture mirrors that
    commit_file(src, ".gitignore", "dist/\nfrontend/dist/\n", "base")
    git("push", "origin", "HEAD:refs/heads/latest", cwd=src)
    head6 = commit_file(src, "app.txt", "6\n", "v9.9.6 content")
    git("tag", "v9.9.6", cwd=src)
    git("push", "origin", "HEAD:refs/heads/latest", cwd=src)
    commit_file(src, "app.txt", "7\n", "v9.9.7 content")
    git("tag", "v9.9.7", cwd=src)
    git("push", "origin", "HEAD:refs/heads/latest", cwd=src)
    commit_file(src, "app.txt", "9\n", "v9.9.9 content")
    git("tag", "v9.9.9", cwd=src)
    git("push", "origin", "HEAD:refs/heads/latest", cwd=src)
    # the owner lane's branch, AT the stage tree's commit — the third form
    # of the S2-O3 registry tie (a DETACHED tree sitting AT the owner
    # branch's tip)
    git("branch", "feature/house-lane", head6, cwd=src)
    tree = base / "wt-stage-v9.9.6"
    subprocess.run(["git", "-C", str(src), "worktree", "add", "--detach",
                    str(tree), "v9.9.6"], check=True, capture_output=True)
    write_sidecars(tree)

    staged_ev = {"ts": "2026-12-27T08:00:00Z", "event": "staged",
                 "detail": f"release v9.9.6 staged at {base}/releases/v9.9.6 "
                           "(rollback_safe=true source=stage.sh) — awaiting "
                           "ceremony"}
    promote6 = {"ts": "2026-12-27T08:30:00Z", "event": "commit",
                "detail": "promote v9.9.6 committed (gate+soak green)"}
    promote9 = {"ts": "2026-12-27T09:30:00Z", "event": "commit",
                "detail": "promote v9.9.9 committed (gate+soak green)"}
    install_full = base / "install-full"
    write_state(install_full, "v9.9.9", "v9.9.7",
                [staged_ev, promote6, promote9])
    install_nopurpose = base / "install-nopurpose"
    write_state(install_nopurpose, "v9.9.9", "v9.9.7",
                [staged_ev, promote9])
    install_proven = base / "install-proven"
    write_state(install_proven, "v9.9.9", "v9.9.7",
                [staged_ev, promote6, promote9])
    manifest_dir = os.path.join(str(install_proven), "releases", "v9.9.6")
    os.makedirs(manifest_dir, exist_ok=True)
    with open(os.path.join(manifest_dir, "manifest.json"), "w") as f:
        json.dump({"binary_sha256": "be" * 64,
                   "stage_provenance": {"be": {"git_head": head6}}}, f)

    proc_empty = base / "proc-empty"
    os.makedirs(proc_empty, exist_ok=True)
    proc_holder = base / "proc-holder"
    os.makedirs(proc_holder, exist_ok=True)
    write_proc_entry(proc_holder, 42421, str(tree))

    yield {"base": str(base), "src": str(src), "tree": str(tree),
           "head6": head6,
           "install_full": str(install_full),
           "install_nopurpose": str(install_nopurpose),
           "install_proven": str(install_proven),
           "proc_empty": str(proc_empty),
           "proc_holder": str(proc_holder)}


# ── the shared permissive context for the close-path tests ─────────────────

def creator_gone_census(tmp_path, fr, tree, *, name="census-s2o3.json",
                        head_sha=None, branch=None, state="active"):
    """THE LIVE SHAPE: a creator-gone tree's owner row + an INCOMPLETE read.

    The garbage row makes the census read INCOMPLETE (a whole-table read
    whose rows do not all parse) — which is what the ownership core calls
    ``census_read_incomplete`` => OWNERSHIP_UNKNOWN => the S2-O3 leg is
    consulted.  A partition-scoped read (the live devops-lane shape) is
    refused by the executor for the same reason.
    """
    return write_census(
        tmp_path, name,
        {"wt.claim.house-lane": owner_row(tree, head_sha=head_sha,
                                           branch=branch, state=state),
         "wt.claim.garbage": "not-an-object"},
        context_keys={"wt.claim.house-lane": "ctx-partition-1"})


def base_args(fr, install="install_full", proc="proc_empty"):
    return ["--repo", fr["src"], "--install-root", fr[install],
            "--proc-root", fr[proc]]


# ── S2-O3 — the leg's four legs ────────────────────────────────────────────

def test_s2o3_establishes_ownership_when_all_four_legs_hold(
        fixture_repo, tmp_path):
    """THE ACCEPTANCE: a creator-gone tree is RETIRE-able through S2-O3.

    All four legs hold: the registry attributes the tree to the owner row
    (head_sha equality), the owner INSTANCE is confirmed TERMINAL by the
    read-only instance-status input, the version's promote COMPLETED and
    nothing holds the tree.  The ownership gate is CLEARED — and the
    CANONICAL verdict is never rewritten by the leg.
    """
    fr = fixture_repo
    tree = fr["tree"]
    census = creator_gone_census(tmp_path, fr, tree, head_sha=fr["head6"])
    ist = write_instance_status(tmp_path, "is-ok.json",
                                 {"inst-creator": "completed"})
    r = run(*base_args(fr), "--census", census, "--instance-status", ist)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[tree]
    assert "RETIRE" in line, f"the creator-gone tree must be retirable: {line}"
    # (N2) the candidate line names the RECEIPT token, not the raw leg record
    assert fields(line)["ownership-leg"] == \
        f"S2-O3(owner=inst-cre,registry={tree})", line
    # the canonical verdict is recorded, not rewritten
    assert "ownership=OWNERSHIP_UNKNOWN" in line, line
    # no refusal token rode along
    assert "s2o3-refuse" not in line, line
    assert "wt-stage-refuse" not in r.stderr, r.stderr


def test_s2o3_refuses_when_the_registry_attribution_is_absent(
        fixture_repo, tmp_path):
    """LEG (i) — the registered HEAD does not tie to the owner row.

    The owner row names a head_sha the registry does not record (and no
    branch to tie by), so the tree cannot be attributed to its creator:
    ``registry-attribution-absent`` — DISTINCT from every other S2 reason.
    """
    fr = fixture_repo
    tree = fr["tree"]
    census = creator_gone_census(tmp_path, fr, tree, head_sha="0" * 40,
                                  name="census-registry.json")
    ist = write_instance_status(tmp_path, "is-registry.json",
                                 {"inst-creator": "completed"})
    r = run(*base_args(fr), "--census", census, "--instance-status", ist)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[tree]
    assert "REFUSE" in line, line
    assert "s2o3-refuse(S2:registry-attribution-absent)" in line, line
    assert (f"wt-stage-refuse: path={tree} guard=S2 "
            f"reason=registry-attribution-absent") in r.stderr, r.stderr
    # never conflated with the existing S2 reasons
    for banned in ("no-claim-row", "claim-row-lacks-release",
                   "claim-row-stale"):
        assert banned not in line, line
        assert banned not in r.stderr, r.stderr


def test_s2o3_refuses_when_the_creator_instance_is_not_terminal(
        fixture_repo, tmp_path):
    """LEG (ii) — the creator's INSTANCE was never confirmed TERMINAL.

    Three shapes, one token:
      (a) the owner instance is UNRESOLVED — the instance-status input does
          not carry it, so nothing confirms the creator's terminal status
          (the row's state is not LIVE either, so the ownership verdict is
          UNKNOWN and the leg is consulted at all);
      (b) the instance-status entry carries a status OUTSIDE both the LIVE
          and the TERMINAL vocabulary (unreadable, not dead);
      (c) the row's state says "closed" (the DEAD vocabulary) but no
          instance-status entry confirms the creator's terminal status — a
          DEAD-BY-STATE row is NOT a terminal creator instance.
    """
    fr = fixture_repo
    tree = fr["tree"]
    census = creator_gone_census(tmp_path, fr, tree, head_sha=fr["head6"],
                                  state="staged", name="census-creator-a.json")
    ist = write_instance_status(tmp_path, "is-creator-a.json",
                                 {"someone-else": "completed"})
    r = run(*base_args(fr), "--census", census, "--instance-status", ist)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[tree]
    assert "REFUSE" in line, line
    assert "s2o3-refuse(S2:creator-not-terminal)" in line, line
    assert (f"wt-stage-refuse: path={tree} guard=S2 "
            f"reason=creator-not-terminal") in r.stderr, r.stderr

    census_b = creator_gone_census(tmp_path, fr, tree, head_sha=fr["head6"],
                                   name="census-creator-b.json")
    ist_b = write_instance_status(tmp_path, "is-creator-b.json",
                                   {"inst-creator": "mystery"})
    rb = run(*base_args(fr), "--census", census_b, "--instance-status", ist_b)
    assert rb.returncode == 0, rb.stderr
    line_b = verdicts(rb.stdout)[tree]
    assert "REFUSE" in line_b, line_b
    assert "s2o3-refuse(S2:creator-not-terminal)" in line_b, line_b

    census_c = creator_gone_census(tmp_path, fr, tree, head_sha=fr["head6"],
                                   state="closed", name="census-creator-c.json")
    ist_c = write_instance_status(tmp_path, "is-creator-c.json",
                                   {"someone-else": "completed"})
    rc_ = run(*base_args(fr), "--census", census_c, "--instance-status", ist_c)
    assert rc_.returncode == 0, rc_.stderr
    line_c = verdicts(rc_.stdout)[tree]
    assert "REFUSE" in line_c, line_c
    assert "s2o3-refuse(S2:creator-not-terminal)" in line_c, line_c


def test_s2o3_refuses_a_tree_with_no_owner_bearing_row(fixture_repo, tmp_path):
    """NO owner-bearing row at all is the EXISTING S2 reason `no-claim-row`.

    The cure is the creation-time claim row — never a guess, and never one
    of the leg's own tokens (the leg's tokens are for a tree that HAS a
    creator row).
    """
    fr = fixture_repo
    tree = fr["tree"]
    census = write_census(tmp_path, "census-no-row.json", {
        "wt.claim.somebody-else": {"path": "/elsewhere/other-tree",
                                    "state": "active", "slug": "other"},
        "wt.claim.garbage": "not-an-object",
    })
    ist = write_instance_status(tmp_path, "is-no-row.json",
                                 {"inst-creator": "completed"})
    r = run(*base_args(fr), "--census", census, "--instance-status", ist)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[tree]
    assert "REFUSE" in line, line
    assert "s2o3-refuse(S2:no-claim-row)" in line, line
    assert (f"wt-stage-refuse: path={tree} guard=S2 "
            f"reason=no-claim-row") in r.stderr, r.stderr
    # the leg's OWN tokens stay distinct from the existing S2 reasons
    for banned in ("creator-not-terminal", "registry-attribution-absent",
                   "purpose-not-done"):
        assert banned not in line, line


def test_s2o3_takes_the_creator_from_the_wt_active_row(fixture_repo, tmp_path):
    """THE CREATOR COMES FROM WHICHEVER OWNER-BEARING ROW NAMES THE PATH.

    The tree's ``wt.active.<branch>.<task-id>`` row (not only its
    ``wt.claim.<slug>`` row) carries the creator's instance id, and the
    census reads both families.
    """
    fr = fixture_repo
    tree = fr["tree"]
    census = write_census(tmp_path, "census-active-family.json", {
        "wt.active.feature/house-lane.house-reliability-pack": {
            "path": str(tree), "state": "staged", "slug": "house-lane",
            "owner_instance": "inst-creator"},
        "wt.claim.garbage": "not-an-object",
    }, context_keys={
        "wt.active.feature/house-lane.house-reliability-pack":
            "ctx-partition-1"})
    ist = write_instance_status(tmp_path, "is-active-family.json",
                                 {"inst-creator": "completed"})
    r = run(*base_args(fr), "--census", census, "--instance-status", ist)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[tree]
    assert "RETIRE" in line, f"the wt.active row must carry the creator: {line}"
    # (N2) the candidate line names the RECEIPT token, not the raw leg record
    assert fields(line)["ownership-leg"] == \
        f"S2-O3(owner=inst-cre,registry={tree})", line


def test_s2o3_refuses_when_the_purpose_is_not_done(fixture_repo, tmp_path):
    """LEG (iii) — that version's promote did NOT complete.

    The journal proves a NEWER release (v9.9.9) but never the tree's own
    version (v9.9.6): the S1 DONE-PURPOSE leg fails with its OWN token.
    """
    fr = fixture_repo
    tree = fr["tree"]
    census = creator_gone_census(tmp_path, fr, tree, head_sha=fr["head6"],
                                  name="census-purpose.json")
    ist = write_instance_status(tmp_path, "is-purpose.json",
                                 {"inst-creator": "completed"})
    r = run(*base_args(fr, install="install_nopurpose"),
            "--census", census, "--instance-status", ist)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[tree]
    assert "REFUSE" in line, line
    assert "s2o3-refuse(S2:purpose-not-done)" in line, line
    assert (f"wt-stage-refuse: path={tree} guard=S2 "
            f"reason=purpose-not-done") in r.stderr, r.stderr


def test_s2o3_refuses_when_the_tree_is_occupied(fixture_repo, tmp_path):
    """LEG (iv) — a live process holds the tree.

    The holder census (the merged two-leg occupancy verdict) says HELD, so
    the creator-gone attribution does not hold: the tree is occupied.
    """
    fr = fixture_repo
    tree = fr["tree"]
    census = creator_gone_census(tmp_path, fr, tree, head_sha=fr["head6"],
                                  name="census-occupied.json")
    ist = write_instance_status(tmp_path, "is-occupied.json",
                                 {"inst-creator": "completed"})
    r = run(*base_args(fr, proc="proc_holder"),
            "--census", census, "--instance-status", ist)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[tree]
    assert "REFUSE" in line, line
    assert "s2o3-refuse(S4:tree-occupied)" in line, line
    assert (f"wt-stage-refuse: path={tree} guard=S4 "
            f"reason=tree-occupied") in r.stderr, r.stderr


def test_s2o3_never_overrides_a_live_lane(fixture_repo, tmp_path):
    """A LIVE lane's claim is NEVER answered by the creator-gone leg.

    The owner instance is confirmed LIVE: the ordinary ownership gate
    refuses (OWNED_BY_LIVE_LANE) and the S2-O3 leg is not even consulted —
    no S2-O3 token may appear.
    """
    fr = fixture_repo
    tree = fr["tree"]
    census = creator_gone_census(tmp_path, fr, tree, head_sha=fr["head6"],
                                  name="census-live.json")
    ist = write_instance_status(tmp_path, "is-live.json",
                                 {"inst-creator": "running"})
    r = run(*base_args(fr), "--census", census, "--instance-status", ist)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[tree]
    assert "REFUSE" in line, line
    assert "ownership=OWNED_BY_LIVE_LANE" in line, line
    assert "s2o3-refuse" not in line, line
    assert "wt-stage-refuse" not in r.stderr, r.stderr


def test_s2o3_json_mode_carries_the_leg_record(fixture_repo, tmp_path):
    """The --json machine contract carries the leg's own record."""
    fr = fixture_repo
    tree = fr["tree"]
    census = creator_gone_census(tmp_path, fr, tree, head_sha=fr["head6"],
                                  name="census-json.json")
    ist = write_instance_status(tmp_path, "is-json.json",
                                 {"inst-creator": "completed"})
    r = run(*base_args(fr), "--census", census, "--instance-status", ist,
            "--json")
    assert r.returncode == 0, r.stderr
    doc = json.loads(r.stdout)
    cand = [c for c in doc["retire"] if c["path"] == tree]
    assert cand, doc["retire"]
    assert cand[0]["ownership_leg"] == "s2o3-creator-gone", cand[0]
    assert cand[0]["s2o3"]["established"] is True, cand[0]
    assert cand[0]["s2o3"]["detail"]["creator"] == "owner_terminal:completed", \
        cand[0]


# ── THE SINGLE-TREE CLOSE PATH ─────────────────────────────────────────────

def close_census(tmp_path, tree, name="census-close.json", *, head_sha=None,
                 release_fields=True):
    """A COMPLETE, permissive census that names the tree's claim rows.

    The ``wt.claim.*`` row carries the WRITTEN FIELDS the close-time re-read
    demands (``release_version``/``stage_tag``/``head_sha`` — the tree's own
    HEAD, the tag WITHOUT its leading ``v`` as the version) so the close is
    not refused on the field contract.  ``release_fields=False`` strips them
    for the refusal tests.
    """
    if head_sha is None:
        head_sha = git("rev-parse", "HEAD", cwd=tree, check=False) or ""
    claim = {"path": str(tree), "state": "closed", "slug": "house-lane"}
    if release_fields:
        claim.update({"release_version": "9.9.6", "stage_tag": "v9.9.6",
                      "head_sha": head_sha})
    return write_census(
        tmp_path, name,
        {"wt.claim.house-lane": claim,
         "wt.active.feature/house-lane.house-reliability-pack": {
             "path": str(tree), "state": "closed", "slug": "house-lane"}},
        context_keys={
            "wt.claim.house-lane": "ctx-partition-1",
            "wt.active.feature/house-lane.house-reliability-pack":
                "ctx-partition-1"})


def test_close_path_writes_the_attestation_the_receipt_and_the_kv_action(
        fixture_repo, tmp_path):
    """EVERY CLOSE EMITS THE ATTESTATION + the house receipt + the KV action.

    The attestation (schema s6-attestation-v1) is written for EVERY close —
    not only for a receipt-absent tree — together with BOTH sidecar copies
    at their tree-relative paths.  The receipt is the house §6 line, and the
    KV row action is the RETIRE-EXECUTOR shape (jsonb_set, the row KEPT),
    printed for the owning partition and never the delete shape.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-close")
    census = close_census(tmp_path, tree)
    ev = os.path.join(str(tmp_path), "close-evidence")
    r = run(*base_args(fr), "--census", census, "--close", tree,
            "--evidence-dir", ev)
    assert r.returncode == 0, r.stderr
    # the tree is closed
    assert not os.path.exists(tree), "the close must remove the tree"
    registered = git("worktree", "list", "--porcelain", cwd=fr["src"])
    assert tree not in registered, registered
    # the attestation + BOTH sidecar copies
    base = os.path.basename(tree)
    rec_path = os.path.join(ev, base, "s6-attestation.json")
    assert os.path.isfile(rec_path), os.listdir(os.path.join(ev, base))
    with open(rec_path, encoding="utf-8") as f:
        doc = json.load(f)
    assert doc["schema"] == "s6-attestation-v1"
    assert doc["tree"] == tree
    assert doc["tag"] == "v9.9.6"
    assert doc["head"] == fr["head6"], doc["head"]
    for label, rel in (("be", SIDECAR_REL), ("fe", FE_SIDECAR_REL)):
        entry = doc["sidecars"][label]
        assert entry["status"] == "captured", entry
        assert os.path.isfile(entry["copy"]), entry
        assert entry["copy"].endswith(rel), entry
    # the house receipt line
    close_lines = [ln for ln in r.stdout.splitlines()
                   if ln.startswith("wt-stage-close:")]
    assert len(close_lines) == 1, r.stdout
    receipt = dict(t.split("=", 1) for t in close_lines[0].split()[1:]
                   if "=" in t)
    assert receipt["path"] == tree
    assert receipt["version"] == "v9.9.6"
    assert receipt["tag"] == "v9.9.6"
    assert re.fullmatch(r"[0-9a-f]{40}", receipt["git_head"]), receipt
    assert receipt["tip"] == receipt["git_head"][:8], receipt
    assert receipt["git_dirty"] == "false", receipt
    assert receipt["build_at"] == "2026-12-27T10:00:00Z", receipt
    assert receipt["build_tool"] == "fixture-tool", receipt
    assert receipt["binary_sha256"] == "be" * 64, receipt
    assert receipt["fe_sha256"] == "fe" * 64, receipt
    assert receipt["rb_source"] == "stage.sh", receipt
    assert receipt["rc"] == "0", receipt
    assert receipt["build-identity"] == "UNPROVEN", receipt
    # the registry before/after counts
    registry = [ln for ln in r.stdout.splitlines()
                if ln.startswith("registry:")]
    assert len(registry) == 1, r.stdout
    before, after = (int(part.split("=")[1])
                     for part in registry[0].split()[1:])
    assert after == before - 1, registry[0]
    # the KV row action: the RETIRE-EXECUTOR shape, printed per key
    kv_lines = [ln for ln in r.stdout.splitlines()
                if ln.startswith("wt-stage-kv:")]
    assert len(kv_lines) == 2, r.stdout
    keys = {ln.split("key=")[1].split()[0] for ln in kv_lines}
    assert keys == {"wt.claim.house-lane",
                     "wt.active.feature/house-lane.house-reliability-pack"}, keys
    for ln in kv_lines:
        # (N3) the rows carry NO id, so the PRINTED statement is the
        # resolution SELECT ALONE — one executable statement, labeled
        assert "SELECT id FROM shared_context_metadata" in ln, ln
        assert "statement-kind=resolution-select" in ln, ln
        # never the concatenated (non-executable) pair
        assert "jsonb_set" not in ln, ln
        assert "partition=ctx-partition-1" in ln, ln
        assert "action=retire-claim-row" in ln, ln
    # NEVER the git lane's delete shape, never a bulk delete
    assert "DELETE" not in r.stdout.upper(), r.stdout
    # the machine-written close record (never a hand-written RECEIPT.md)
    record_path = os.path.join(ev, base, "close-receipt.json")
    assert os.path.isfile(record_path)
    with open(record_path, encoding="utf-8") as f:
        record = json.load(f)
    assert record["schema"] == "stage-close-receipt-v1"
    assert record["rc"] == 0
    assert record["registry"]["after"] == record["registry"]["before"] - 1
    assert len(record["kv_actions"]) == 2
    for action in record["kv_actions"]:
        # the printed statement is the SELECT; the shape-B UPDATE rides the
        # record as the followup — never concatenated into the statement
        assert action["statement_kind"] == "resolution-select", action
        assert action["statement"] == action["resolution"], action
        assert "jsonb_set" in action["followup_statement"], action
        assert "jsonb_set" not in action["statement"], action


def test_close_path_fails_closed_when_the_evidence_dir_is_unwritable(
        fixture_repo, tmp_path):
    """FAIL CLOSED: an attestation that cannot be WRITTEN removes NOTHING.

    The evidence dir is a FILE, so the capture cannot create its directory:
    the close refuses (rc=4) and the tree SURVIVES.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-unwritable")
    census = close_census(tmp_path, tree, name="census-unwritable.json")
    not_a_dir = os.path.join(str(tmp_path), "evidence-is-a-file")
    with open(not_a_dir, "w") as f:
        f.write("not a directory\n")
    r = run(*base_args(fr), "--census", census, "--close", tree,
            "--evidence-dir", not_a_dir)
    assert r.returncode == 4, (r.returncode, r.stdout, r.stderr)
    assert (f"wt-stage-refuse: path={tree} guard=S6 "
            f"reason=attestation-unwritable") in r.stdout, r.stdout
    assert "REFUSE(now-attestation-unwritable)" in r.stderr, r.stderr
    assert os.path.isdir(tree), "a refused close must not remove the tree"
    registered = git("worktree", "list", "--porcelain", cwd=fr["src"])
    assert tree in registered


def test_close_receipt_resolves_a_symbolic_head(fixture_repo, tmp_path):
    """A stage tree's recorded HEAD may be a SYMBOLIC ref (POK wt-receipt-01).

    The registry block records `HEAD ref: refs/heads/feature/house-lane` — a
    ref, NOT a sha.  The receipt must carry the RESOLVED 40-hex sha (and
    the 8-char tip), never the raw ref.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-symbolic")
    census = close_census(tmp_path, tree, name="census-symbolic.json")
    ev = os.path.join(str(tmp_path), "symbolic-evidence")
    shim = git_shim(
        tmp_path, "symbolic-git-bin",
        'if [[ "$1" == "-C" && "$3" == "worktree" && "$4" == "list" ]]; then\n'
        '  /usr/bin/git "$@" | awk -v target="$SYM_TARGET" '
        '-v branch="$SYM_BRANCH" \'\n'
        '    $1=="worktree" { inblock = ($2 == target) }\n'
        '    inblock && $1=="HEAD" { print "HEAD ref: " branch; inblock=0; '
        'next }\n'
        '    { print }\n'
        "  '\n"
        "  exit 0\n"
        "fi\n"
        'exec /usr/bin/git "$@"\n')
    r = run(*base_args(fr), "--census", census, "--close", tree,
            "--evidence-dir", ev,
            env={"PATH": shim + os.pathsep + os.environ["PATH"],
                 "SYM_TARGET": tree,
                 "SYM_BRANCH": "refs/heads/feature/house-lane"})
    assert r.returncode == 0, (r.stdout, r.stderr)
    close_lines = [ln for ln in r.stdout.splitlines()
                   if ln.startswith("wt-stage-close:")]
    assert len(close_lines) == 1, r.stdout
    receipt = dict(t.split("=", 1) for t in close_lines[0].split()[1:]
                   if "=" in t)
    assert "ref:" not in receipt["git_head"], receipt
    assert re.fullmatch(r"[0-9a-f]{40}", receipt["git_head"]), receipt
    assert receipt["git_head"] == fr["head6"], receipt
    assert receipt["tip"] == fr["head6"][:8], receipt


def test_resolve_head_sha_resolves_a_symbolic_ref(fixture_repo, tmp_path):
    """FUNCTION-LEVEL: `resolve_head_sha` resolves a symbolic ref to a sha.

    A raw "ref: …" is NOT a sha: the receipt must never carry one, and an
    unresolvable ref must yield None (never a guess).
    """
    fr = fixture_repo
    py = embedded_python()
    parsed = ast.parse(py)
    wanted = None
    for node in parsed.body:
        if isinstance(node, ast.FunctionDef) and node.name == "resolve_head_sha":
            wanted = ast.get_source_segment(py, node)
    assert wanted, "resolve_head_sha is missing from the embedded python"
    ns = {"re": re, "git": lambda *a, **k: _git_stub(fr, *a, **k)}
    exec(compile(wanted, "<resolve-head-extract>", "exec"), ns)
    resolve = ns["resolve_head_sha"]
    assert resolve(fr["head6"]) == fr["head6"]
    assert resolve("ref: refs/heads/feature/house-lane") == fr["head6"]
    assert resolve("ref: refs/heads/does-not-exist") is None
    assert resolve("") is None
    assert resolve(None) is None


def _git_stub(fr, *args, **kwargs):
    """The `git()` helper's stand-in for the extracted function."""
    cwd = kwargs.get("cwd")
    argv = list(args)
    if argv and argv[0] == "rev-parse":
        out = subprocess.run(["git", "-C", cwd or fr["src"], *argv],
                             capture_output=True, text=True)
        return out.stdout.strip()
    raise AssertionError(f"unexpected git call in the stub: {argv}")


def embedded_python():
    """The executor's embedded python (the decision core)."""
    with open(SCRIPT, encoding="utf-8") as fh:
        text = fh.read()
    assert "<<'PYEOF'" in text, "the embedded python heredoc moved"
    return text.split("<<'PYEOF'", 1)[1].split("\nPYEOF", 1)[0]


def test_close_path_reports_a_git_removal_refusal(fixture_repo, tmp_path):
    """git's own refusal is a REFUSAL: report it, never escalate.

    The removal subprocess refuses with rc=128 (git's own code for a dirty
    tree): the close reports the refusal, the tree SURVIVES, and the
    attestation written BEFORE the removal is still on disk.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-rc128")
    census = close_census(tmp_path, tree, name="census-rc128.json")
    ev = os.path.join(str(tmp_path), "rc128-evidence")
    shim = git_shim(
        tmp_path, "rc128-git-bin",
        'if [[ "$1" == "-C" && "$3" == "worktree" && "$4" == "remove" ]]; then\n'
        "  echo \"fatal: '$5' contains modified or untracked files, "
        "use --force to delete it\" >&2\n"
        "  exit 128\n"
        "fi\n"
        'exec /usr/bin/git "$@"\n')
    r = run(*base_args(fr), "--census", census, "--close", tree,
            "--evidence-dir", ev,
            env={"PATH": shim + os.pathsep + os.environ["PATH"]})
    assert r.returncode == 4, (r.returncode, r.stdout, r.stderr)
    assert (f"wt-stage-refuse: path={tree} guard=S5 "
            f"reason=remove-refused-rc128") in r.stdout, r.stdout
    assert os.path.isdir(tree), "a refused removal must leave the tree"
    base = os.path.basename(tree)
    assert os.path.isfile(os.path.join(ev, base, "s6-attestation.json")), \
        "the attestation is captured BEFORE the removal"


def test_close_path_refuses_an_unregistered_tree(fixture_repo, tmp_path):
    """A tree that is not REGISTERED is never closed.

    The close gate's trigger rule: a tree that is no longer registered is
    not re-created, not touched and not re-closed.  The refusal names the
    S2-O3 registry reason.
    """
    fr = fixture_repo
    ghost = os.path.join(str(tmp_path), "wt-stage-not-registered")
    os.makedirs(ghost)
    census = close_census(tmp_path, ghost, name="census-ghost.json")
    r = run(*base_args(fr), "--census", census, "--close", ghost)
    assert r.returncode == 4, (r.returncode, r.stdout, r.stderr)
    assert (f"wt-stage-refuse: path={ghost} guard=S2 "
            f"reason=registry-attribution-absent") in r.stdout, r.stdout
    assert os.path.isdir(ghost)


def test_close_path_never_uses_a_forceful_verb(fixture_repo, tmp_path):
    """`git worktree remove` WITHOUT --force — never rm -rf, never git clean.

    The shim records the removal argv: the executor must call the verb
    WITHOUT the force flag.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-verb")
    census = close_census(tmp_path, tree, name="census-verb.json")
    ev = os.path.join(str(tmp_path), "verb-evidence")
    recorder = os.path.join(str(tmp_path), "verb-argv.txt")
    shim = git_shim(
        tmp_path, "verb-git-bin",
        'if [[ "$1" == "-C" && "$3" == "worktree" && "$4" == "remove" ]]; then\n'
        '  printf "%s\\n" "$*" >> "$VERB_ARGV"\n'
        "fi\n"
        'exec /usr/bin/git "$@"\n')
    r = run(*base_args(fr), "--census", census, "--close", tree,
            "--evidence-dir", ev,
            env={"PATH": shim + os.pathsep + os.environ["PATH"],
                 "VERB_ARGV": recorder})
    assert r.returncode == 0, (r.stdout, r.stderr)
    with open(recorder, encoding="utf-8") as f:
        argv = f.read()
    assert "worktree remove" in argv, argv
    assert "--force" not in argv, argv
    assert "-f" not in argv.split(), argv
    assert "clean" not in argv, argv


# ── THE CLOSE RECEIPT — THE OWNERSHIP LEG AND THE KV RETIRE (2026-12-28) ───
#
# The reviewer round (BLOCKING-1 / BLOCKING-2) pinned four things the close
# path did NOT do:
#   * the printed KV action named NO executor, NO verb and NO receipt;
#   * the printed predicate was the runbook's OLD form (meta_key +
#     context_key), not the runbook's SHAPE B (the row's OWN id);
#   * the close receipt carried NO `ownership-leg=` — a receipt without a leg;
#   * the KV debt was SILENT: the executor never ran the jsonb_set and
#     nothing said so.
#
# Every test below is MUTATION-MEANINGFUL: the mutant is named in the
# docstring, and the test goes RED against it.

def _close_record(ev, tree):
    """The machine-written close receipt for a closed tree."""
    base = os.path.basename(tree)
    path = os.path.join(ev, base, "close-receipt.json")
    assert os.path.isfile(path), os.listdir(os.path.join(ev, base))
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _kv_lines(out):
    return [ln for ln in out.splitlines() if ln.startswith("wt-stage-kv:")]


def _close_fields(out):
    lines = [ln for ln in out.splitlines() if ln.startswith("wt-stage-close:")]
    assert len(lines) == 1, out
    return dict(t.split("=", 1) for t in lines[0].split()[1:] if "=" in t)


def shape_b(row_id, key):
    """THE RUNBOOK'S SHAPE B PREDICATE (docs/runbooks/stage-tree-lifecycle.md,
    THE TWO RETIRE SHAPES) — the row's OWN id, never a meta_key+context_key
    pair."""
    return ("UPDATE shared_context_metadata SET meta_value = "
            "jsonb_set(meta_value,'{state}','\"retired\"') "
            "WHERE id = " + str(row_id) + " AND meta_key = '" + str(key) + "';")


def resolution_select(key, partition):
    """THE RESOLUTION SELECT — the statement the applying lane runs FIRST to
    learn the row's id when the census row carries none."""
    return ("SELECT id FROM shared_context_metadata WHERE meta_key = '"
            + str(key) + "' AND context_key = '" + str(partition) + "';")


def test_close_kv_action_prints_the_runbook_shape_b_predicate(
        fixture_repo, tmp_path):
    """THE PREDICATE IS THE RUNBOOK'S SHAPE B — THE ROW'S OWN ID.

    MUTANT (must be RED): revert the printed statement to the OLD
    `WHERE meta_key = … AND context_key = …` form — the test then finds
    neither the id nor the SHAPE B predicate.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-shapeb")
    census = write_census(
        tmp_path, "census-shapeb.json",
        {"wt.claim.house-lane": {"path": str(tree), "state": "closed",
                                 "slug": "house-lane", "id": 4242,
                                 "release_version": "9.9.6",
                                 "stage_tag": "v9.9.6",
                                 "head_sha": fr["head6"]}},
        context_keys={"wt.claim.house-lane": "ctx-partition-1"})
    ev = os.path.join(str(tmp_path), "shapeb-evidence")
    r = run(*base_args(fr), "--census", census, "--close", tree,
            "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)
    kv = _kv_lines(r.stdout)
    assert len(kv) == 1, r.stdout
    line = kv[0]
    assert shape_b(4242, "wt.claim.house-lane") in line, line
    # the OLD form is GONE: the UPDATE never keys on the context_key
    assert "WHERE meta_key = 'wt.claim.house-lane' AND context_key" not in line, line
    # the state the row carried BEFORE is on the action
    assert "state-before=closed" in line, line
    # and the id is the row's OWN id, the statement labeled retire-update
    assert "id=4242" in line, line
    assert "statement-kind=retire-update" in line, line


def test_close_kv_action_resolves_the_row_id_when_the_census_row_carries_none(
        fixture_repo, tmp_path):
    """NO ID IN THE CENSUS ROW -> THE RESOLUTION SELECT, ALONE AND LABELED.

    (N3, 2026-12-28) The action is marked `id=unresolved` and the PRINTED
    statement is the resolution SELECT ALONE — ONE executable statement,
    labeled `statement-kind=resolution-select`.  The shape-B UPDATE (with
    the `<row id>` placeholder) rides the ACTION as `followup_statement` —
    it is never concatenated into a statement no lane can run.

    MUTANT (must be RED): print the UPDATE alone (drop the resolution
    SELECT) — the test then finds no SELECT.  The OLD script (which printed
    the SELECT+UPDATE concatenation) is RED on the `jsonb_set`-not-in-line
    and statement==resolution pins.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-unresolved")
    census = close_census(tmp_path, tree, name="census-unresolved.json")
    ev = os.path.join(str(tmp_path), "unresolved-evidence")
    r = run(*base_args(fr), "--census", census, "--close", tree,
            "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)
    kv = _kv_lines(r.stdout)
    assert len(kv) == 2, r.stdout
    for line in kv:
        key = line.split("key=")[1].split()[0]
        assert "id=unresolved" in line, line
        select = resolution_select(key, "ctx-partition-1")
        assert select in line, line
        assert "statement-kind=resolution-select" in line, line
        # ONE executable statement: the UPDATE is NOT on the line
        assert "UPDATE shared_context_metadata" not in line, line
        assert shape_b("<row id>", key) not in line, line
    # and the record says so
    record = _close_record(ev, tree)
    for action in record["kv_actions"]:
        assert action["id"] == "unresolved", action
        assert action["resolution"], action
        assert action["statement"] == action["resolution"], action
        assert action["statement_kind"] == "resolution-select", action
        assert shape_b("<row id>", action["key"]) == \
            action["followup_statement"], action


def test_close_kv_action_names_the_executor_and_the_seat_and_the_receipt_is_null(
        fixture_repo, tmp_path):
    """THE ACTION NAMES ITS VERB AND ITS SEAT; THE RECEIPT IS NULL UNTIL
    ONE EXISTS.

    `shared_meta_kv` CANNOT do this job — its `context_key` auto-resolves to
    the CALLER, so it never reaches the creator's partition.  The verb that
    can is `ens_db_repair_execute`; the only seat holding the `ens-db`
    category is `maintenancer`.

    MUTANT (must be RED): drop the `executor=` / `seat=` tokens from the
    printed action (or the action's fields from the record) — the test then
    finds no verb and no seat.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-executor")
    census = close_census(tmp_path, tree, name="census-executor.json")
    ev = os.path.join(str(tmp_path), "executor-evidence")
    r = run(*base_args(fr), "--census", census, "--close", tree,
            "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)
    kv = _kv_lines(r.stdout)
    assert len(kv) == 2, r.stdout
    for line in kv:
        assert "executor=ens_db_repair_execute" in line, line
        assert "seat=maintenancer" in line, line
        assert "status=pending-executor" in line, line
    record = _close_record(ev, tree)
    # THE EXECUTOR'S RECEIPT — null until one exists (the executor is
    # DB-free: it never runs the verb, so it never mints one).
    assert record["kv_receipt"] is None, record
    assert len(record["kv_actions"]) == 2, record
    for action in record["kv_actions"]:
        assert action["executor"] == "ens_db_repair_execute", action
        assert action["seat"] == "maintenancer", action
        assert action["status"] == "pending-executor", action
        assert action["receipt"] is None, action
        # the verb's THREE GATES are named on the action
        assert len(action["gates"]) == 3, action


def test_close_records_the_kv_receipt_when_the_executor_holds_one(
        fixture_repo, tmp_path):
    """A RECEIPT EXISTS -> `kv_receipt` is filled and the action is no
    longer pending.

    The executor never RUNS the verb (it is DB-free), so the receipt is
    handed to it by the applying lane (`--kv-receipt <token>`).
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-receipted")
    census = close_census(tmp_path, tree, name="census-receipted.json")
    ev = os.path.join(str(tmp_path), "receipted-evidence")
    r = run(*base_args(fr), "--census", census, "--close", tree,
            "--evidence-dir", ev, "--kv-receipt", "repair-log-77")
    assert r.returncode == 0, (r.stdout, r.stderr)
    for line in _kv_lines(r.stdout):
        assert "status=executor-receipted" in line, line
    record = _close_record(ev, tree)
    assert record["kv_receipt"] == "repair-log-77", record
    for action in record["kv_actions"]:
        assert action["status"] == "executor-receipted", action
        assert action["receipt"] == "repair-log-77", action


def test_close_flags_a_still_active_census_row_as_kv_retire_overdue(
        fixture_repo, tmp_path):
    """THE DEBT IS VISIBLE — A ROW THAT IS STILL `active` AFTER THE CLOSE.

    The executor is DB-free: it never ran the jsonb_set, so the census row
    for the closed path is STILL `active`.  The post-close verification leg
    names it on STDERR and records `kv_retire_overdue: true`.

    MUTANT (must be RED): remove the post-close verification leg — the test
    then finds no `wt-stage-kv-overdue:` line and no `kv_retire_overdue`.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-overdue")
    census = write_census(
        tmp_path, "census-overdue.json",
        {"wt.claim.house-lane": {"path": str(tree), "state": "active",
                                 "slug": "house-lane",
                                 "release_version": "9.9.6",
                                 "stage_tag": "v9.9.6",
                                 "head_sha": fr["head6"],
                                 "owner_instance": "inst-creator"}},
        context_keys={"wt.claim.house-lane": "ctx-partition-1"})
    ist = write_instance_status(tmp_path, "is-overdue.json",
                                 {"inst-creator": "completed"})
    ev = os.path.join(str(tmp_path), "overdue-evidence")
    r = run(*base_args(fr), "--census", census, "--instance-status", ist,
            "--close", tree, "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)
    overdue = [ln for ln in r.stderr.splitlines()
               if ln.startswith("wt-stage-kv-overdue:")]
    assert len(overdue) == 1, r.stderr
    assert f"path={tree}" in overdue[0], overdue[0]
    assert "key=wt.claim.house-lane" in overdue[0], overdue[0]
    assert "state=active" in overdue[0], overdue[0]
    assert "reason=kv-retire-overdue" in overdue[0], overdue[0]
    record = _close_record(ev, tree)
    assert record["kv_retire_overdue"] is True, record
    assert record["kv_retire_overdue_keys"] == ["wt.claim.house-lane"], record


def test_close_does_not_flag_a_settled_census_row_as_overdue(
        fixture_repo, tmp_path):
    """A row that is NOT `active` is settled — the leg stays quiet."""
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-settled")
    census = close_census(tmp_path, tree, name="census-settled.json")
    ev = os.path.join(str(tmp_path), "settled-evidence")
    r = run(*base_args(fr), "--census", census, "--close", tree,
            "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "wt-stage-kv-overdue:" not in r.stderr, r.stderr
    record = _close_record(ev, tree)
    assert record["kv_retire_overdue"] is False, record
    assert record["kv_retire_overdue_keys"] == [], record


def test_close_receipt_names_the_ownership_leg_s2_o2(fixture_repo, tmp_path):
    """THE RECEIPT NAMES THE LEG THAT CARRIED THE CLOSE — S2-O2 HERE.

    A receipt with no leg named is an incomplete receipt: the field is
    NEVER `-` and NEVER null.

    MUTANT (must be RED): drop the `ownership-leg=` field from the
    `wt-stage-close:` line — the test then finds no leg at all.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-leg")
    census = close_census(tmp_path, tree, name="census-leg.json")
    ev = os.path.join(str(tmp_path), "leg-evidence")
    r = run(*base_args(fr), "--census", census, "--close", tree,
            "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)
    receipt = _close_fields(r.stdout)
    assert receipt["ownership-leg"] == "S2-O2", receipt
    assert receipt["ownership-leg"] != "-", receipt
    record = _close_record(ev, tree)
    assert record["ownership_leg_receipt"] == "S2-O2", record


def test_close_receipt_names_the_ownership_leg_s2_o3(fixture_repo, tmp_path):
    """THE CREATOR-GONE LEG IS NAMED WITH ITS OWNER AND ITS REGISTRY.

    `ownership-leg=S2-O3(owner=<instance[:8]>,registry=<path>)` — the
    creator the leg confirmed TERMINAL and the exact registered path.

    MUTANT (must be RED): drop the `ownership-leg=` field — the test then
    finds no leg at all.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-leg-s2o3")
    census = creator_gone_census(tmp_path, fr, tree, head_sha=fr["head6"],
                                  name="census-leg-s2o3.json")
    ist = write_instance_status(tmp_path, "is-leg-s2o3.json",
                                 {"inst-creator": "completed"})
    ev = os.path.join(str(tmp_path), "leg-s2o3-evidence")
    r = run(*base_args(fr), "--census", census, "--instance-status", ist,
            "--close", tree, "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)
    receipt = _close_fields(r.stdout)
    assert receipt["ownership-leg"] == \
        f"S2-O3(owner=inst-cre,registry={tree})", receipt
    record = _close_record(ev, tree)
    assert record["ownership_leg_receipt"] == \
        f"S2-O3(owner=inst-cre,registry={tree})", record
    # the RECEIPT NAMES THE LEG THAT CARRIED THE CLOSE — the resolved token
    # (`S2-O3(owner=…,registry=…)`), never the raw internal leg record.  The
    # raw token stays observable in the `--json` CANDIDATE surface
    # (`cand[0]["ownership_leg"]`, pinned above) — it is NOT receipt
    # vocabulary: the receipt's vocabulary is the resolved leg.
    assert record["ownership_leg"] == f"S2-O3(owner=inst-cre,registry={tree})", record


# ── THE RECEIPT'S OWNERSHIP LEG AND ITS S2-O3 RECORD (v0.33.6 D1/D2) ────────
#
# The machine close receipt (`close-receipt.json`, schema
# `stage-close-receipt-v1`) carried TWO ownership-leg keys:
#   * `ownership_leg` — the RAW CANDIDATE, populated only on the S2-O3
#     creator-gone path and NULL on the ordinary S2-O2 close, so the
#     receipt's own leg field was null exactly where the header contract
#     ("NEVER `-`, NEVER null: a receipt without a leg is a bug, not a
#     receipt") says it must not be;
#   * `ownership_leg_receipt` — the RESOLVED token (`S2-O2` /
#     `S2-O3(owner=…,registry=…)`), the same token the stdout receipt line
#     carries.
# The receipt's vocabulary IS the resolved token; the raw internal leg
# record stays observable in the `--json` CANDIDATE surface.

def test_close_receipt_ownership_leg_is_the_resolved_token_never_null(
        fixture_repo, tmp_path):
    """THE RECEIPT'S `ownership_leg` NAMES THE RESOLVED LEG — NEVER NULL.

    On the ordinary S2-O2 close the receipt's leg field was NULL (the raw
    candidate was never populated on that path) while the receipt's own
    contract demanded a named leg.  It now carries the SAME resolved token
    as `ownership_leg_receipt` — the token the stdout receipt line and the
    runbook name.

    RED before the change: `ownership_leg` was null on this path.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-leg-resolved")
    census = close_census(tmp_path, tree, name="census-leg-resolved.json")
    ev = os.path.join(str(tmp_path), "leg-resolved-evidence")
    r = run(*base_args(fr), "--census", census, "--close", tree,
            "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)
    record = _close_record(ev, tree)
    assert record["ownership_leg"] is not None, record
    assert record["ownership_leg"] == "S2-O2", record
    assert record["ownership_leg"] == record["ownership_leg_receipt"], record
    # the stdout receipt line and the machine record agree on the leg
    receipt = _close_fields(r.stdout)
    assert receipt["ownership-leg"] == record["ownership_leg"], (receipt, record)


def test_close_receipt_s2o3_is_never_null_on_either_path(fixture_repo, tmp_path):
    """THE RECEIPT'S `s2o3` IS A DICT ON EVERY PATH — NEVER NULL.

    On the S2-O3 path it is the leg's OWN verdict record (established /
    reason / guard / detail).  On the S2-O2 path the leg was NEVER
    consulted — the record says so explicitly, with the SAME four keys:
    `established=false`, `reason="s2o3-not-consulted"`, `guard=null`,
    `detail={}`.

    RED before the change: `s2o3` was null on the S2-O2 path.
    """
    fr = fixture_repo
    # (a) the S2-O2 path — the leg was never consulted
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-s2o3-notconsulted")
    census = close_census(tmp_path, tree, name="census-s2o3-notconsulted.json")
    ev = os.path.join(str(tmp_path), "s2o3-notconsulted-evidence")
    r = run(*base_args(fr), "--census", census, "--close", tree,
            "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)
    record = _close_record(ev, tree)
    s2o3 = record["s2o3"]
    assert isinstance(s2o3, dict), record
    assert s2o3 == {"established": False, "reason": "s2o3-not-consulted",
                    "guard": None, "detail": {}}, record
    # (b) the S2-O3 path — the leg's OWN verdict record still rides along
    tree3 = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-s2o3-established")
    census3 = creator_gone_census(tmp_path, fr, tree3, head_sha=fr["head6"],
                                   name="census-s2o3-established.json")
    ist = write_instance_status(tmp_path, "is-s2o3-established.json",
                                 {"inst-creator": "completed"})
    ev3 = os.path.join(str(tmp_path), "s2o3-established-evidence")
    r3 = run(*base_args(fr), "--census", census3, "--instance-status", ist,
             "--close", tree3, "--evidence-dir", ev3)
    assert r3.returncode == 0, (r3.stdout, r3.stderr)
    record3 = _close_record(ev3, tree3)
    s2o3_3 = record3["s2o3"]
    assert isinstance(s2o3_3, dict), record3
    assert s2o3_3["established"] is True, record3
    assert s2o3_3["detail"]["creator"] == "owner_terminal:completed", record3


# ── THE CLOSE PATH'S OWNERSHIP AUTHORITY (2026-12-28, fix-round-2 M1) ──────
#
# The reviewer found the close path's authority UNGUARDED:
#   * `close_ownership_leg_token` returned `S2-O2` for EVERY falsy leg, and
#     on OWNERSHIP_NOT_OWNED `own_reason` stayed None (REFUSING_OWNERSHIP
#     omits NOT_OWNED) — so a LEGACY stage tree with NO wt.claim.* row
#     CLOSED with a receipt asserting the claim row carried it.  That
#     receipt was a lie, and the gate did not fail closed;
#   * the runbook's TWO claim-row refusals (claim-row-lacks-release /
#     claim-row-stale) were documented but the executor never emitted them;
#   * the post-close verification read the SAME static census, so one row
#     could read `executor-receipted` AND `kv_retire_overdue: true`.
#
# Every test below is old-RED against the base script
# (`git show 026d518ed:scripts/maintenance/retire_stage_trees.sh > /tmp/old-retire.sh`,
# run with RETIRE_STAGE_TREES_SCRIPT_OVERRIDE=/tmp/old-retire.sh) and names
# its mutant in the docstring.

def not_owned_census(tmp_path, name="census-not-owned.json"):
    """A COMPLETE census that names NO tree under test -> NOT_OWNED.

    Every row parses (the read is COMPLETE) and no row's path is within the
    candidate — exactly the legacy stage tree's shape.
    """
    return write_census(
        tmp_path, name,
        {"wt.claim.somebody-else": {"path": "/elsewhere/other-tree",
                                     "state": "closed", "slug": "other"}},
        context_keys={"wt.claim.somebody-else": "ctx-partition-9"})


def test_close_refuses_a_legacy_tree_with_no_claim_row(fixture_repo, tmp_path):
    """(B1a) NOT_OWNED NEVER CARRIES A CLOSE — reason=no-claim-row, rc=4.

    The GENERIC reclaim contract is permissive on NOT_OWNED, but a CLOSE
    asserts WHOSE claim row carried it.  A legacy stage tree with NO
    owner-bearing census row at all has NO authority to close under: the
    close refuses BEFORE the S4 gate / attestation / removal, and the tree
    SURVIVES.  The old executor closed it and printed
    `ownership-leg=S2-O2` — a claim row that does not exist.

    MUTANT M-B1b (must be RED): drop the NOT_OWNED refusal — the close then
    reaches the leg resolution and refuses `ownership-leg-undetermined`
    instead of `no-claim-row` (the pin below fails).
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-legacy")
    census = not_owned_census(tmp_path)
    r = run(*base_args(fr), "--census", census, "--close", tree)
    assert r.returncode == 4, (r.returncode, r.stdout, r.stderr)
    assert (f"wt-stage-refuse: path={tree} guard=S2 "
            f"reason=no-claim-row") in r.stdout, r.stdout
    # NOTHING was removed: the tree survives, still registered
    assert os.path.isdir(tree), "a refused close must not remove the tree"
    registered = git("worktree", "list", "--porcelain", cwd=fr["src"])
    assert tree in registered, registered
    assert "wt-stage-close:" not in r.stdout, r.stdout
    # no attestation was captured either (the refusal precedes the S6 write)
    # and the census file was NEVER silently refreshed
    with open(census, encoding="utf-8") as f:
        after = json.load(f)
    assert "wt.claim.house-lane" not in (after.get("rows") or {}), after


def test_close_refuses_a_claim_row_that_lacks_the_release_fields(
        fixture_repo, tmp_path):
    """(S2) THE CLAIM ROW'S FIELD CONTRACT IS ENFORCED — refuse-only.

    Three shapes, ONE token: the row lacks both release fields, or carries
    a release_version other than the tree's version (the tag without its
    leading `v`), or a stage_tag other than the tree's tag.  The row is
    NEVER silently refreshed.

    MUTANT M-S2 (must be RED): drop the lacks-release check — the close
    then proceeds (rc=0, the tree is REMOVED), which the rc/tree pins below
    fail.
    """
    fr = fixture_repo
    for label, mutate in (
            ("missing", lambda row: row.pop("release_version")
             or row.pop("stage_tag", None)),
            ("wrong-version", lambda row: row.update(release_version="9.9.7")),
            ("wrong-tag", lambda row: row.update(stage_tag="v9.9.7"))):
        tree = fresh_stage_tree(fr, tmp_path, f"wt-stage-v9.9.6-{label}")
        census = close_census(tmp_path, tree, name=f"census-{label}.json",
                              release_fields=False)
        with open(census, encoding="utf-8") as f:
            doc = json.load(f)
        base_row = {"release_version": "9.9.6", "stage_tag": "v9.9.6",
                    "head_sha": fr["head6"]}
        doc["rows"]["wt.claim.house-lane"].update(base_row)
        mutate(doc["rows"]["wt.claim.house-lane"])
        with open(census, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        before = open(census, "rb").read()
        r = run(*base_args(fr), "--census", census, "--close", tree)
        assert r.returncode == 4, (label, r.returncode, r.stdout, r.stderr)
        assert (f"wt-stage-refuse: path={tree} guard=S2 "
                f"reason=claim-row-lacks-release") in r.stdout, (label, r.stdout)
        assert os.path.isdir(tree), (label, "the tree must survive")
        assert "wt-stage-close:" not in r.stdout, (label, r.stdout)
        # the row was never silently refreshed to make it match
        assert open(census, "rb").read() == before, label


def test_close_refuses_a_stale_claim_row(fixture_repo, tmp_path):
    """(S2) A CLAIM ROW WHOSE head_sha IS NOT THE TREE'S HEAD IS STALE.

    The row EXISTS and names the right release, and still fails on the
    head: `reason=claim-row-stale` — a THIRD reason, distinct from both
    `no-claim-row` and `claim-row-lacks-release`.  A stale row is a fact
    about the tree's state, not a clerical error to paper over: the row is
    NEVER silently refreshed.

    MUTANT M-S2 (must be RED): drop the stale check — the close then
    proceeds (rc=0, the tree is REMOVED).
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-stale")
    census = close_census(tmp_path, tree, name="census-stale.json",
                          head_sha="0" * 40)
    before = open(census, "rb").read()
    r = run(*base_args(fr), "--census", census, "--close", tree)
    assert r.returncode == 4, (r.returncode, r.stdout, r.stderr)
    assert (f"wt-stage-refuse: path={tree} guard=S2 "
            f"reason=claim-row-stale") in r.stdout, r.stdout
    assert os.path.isdir(tree), "a refused close must not remove the tree"
    assert "wt-stage-close:" not in r.stdout, r.stdout
    assert open(census, "rb").read() == before, "the row was refreshed"


def test_close_reconciles_a_receipted_active_row_as_not_overdue(
        fixture_repo, tmp_path):
    """(S1) AN EXECUTOR-RECEIPTED ACTION IS NOT OVERDUE.

    The post-close verification re-reads the SAME STATIC census the actions
    were derived from, so one row can read `active` in it AND carry an
    executor receipt: the census file cannot see the committed jsonb_set.
    A receipted still-active row is RECONCILED (a distinct STDERR token),
    never overdue — overdue means STILL pending-executor — and the close
    receipt records WHICH it was (`kv_retire_verification`).

    MUTANT M-S1 (must be RED): re-use the stale read (flag every
    still-active row) — the record then reads `kv_retire_overdue: true`
    with an overdue STDERR line, which the pins below fail.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-reconciled")
    census = write_census(
        tmp_path, "census-reconciled.json",
        {"wt.claim.house-lane": {"path": str(tree), "state": "active",
                                  "slug": "house-lane",
                                  "release_version": "9.9.6",
                                  "stage_tag": "v9.9.6",
                                  "head_sha": fr["head6"],
                                  "owner_instance": "inst-creator"}},
        context_keys={"wt.claim.house-lane": "ctx-partition-1"})
    ist = write_instance_status(tmp_path, "is-reconciled.json",
                                 {"inst-creator": "completed"})
    ev = os.path.join(str(tmp_path), "reconciled-evidence")
    r = run(*base_args(fr), "--census", census, "--instance-status", ist,
            "--close", tree, "--evidence-dir", ev,
            "--kv-receipt", "repair-log-88")
    assert r.returncode == 0, (r.stdout, r.stderr)
    # the printed action carries the receipt
    kv = _kv_lines(r.stdout)
    assert len(kv) == 1, r.stdout
    assert "status=executor-receipted" in kv[0], kv[0]
    # NO overdue line: the receipted row is NOT debt
    assert "wt-stage-kv-overdue:" not in r.stderr, r.stderr
    reconciled = [ln for ln in r.stderr.splitlines()
                  if ln.startswith("wt-stage-kv-reconciled:")]
    assert len(reconciled) == 1, r.stderr
    assert f"path={tree}" in reconciled[0], reconciled[0]
    assert "key=wt.claim.house-lane" in reconciled[0], reconciled[0]
    assert "state=active" in reconciled[0], reconciled[0]
    assert "reason=executor-receipted(repair-log-88)" in reconciled[0], \
        reconciled[0]
    # the record says WHICH it was
    record = _close_record(ev, tree)
    assert record["kv_receipt"] == "repair-log-88", record
    assert record["kv_retire_overdue"] is False, record
    assert record["kv_retire_overdue_keys"] == [], record
    assert record["kv_retire_verification"] == "executor-receipted", record
    assert record["kv_retire_reconciled_keys"] == ["wt.claim.house-lane"], \
        record


def test_close_receipt_s2_o2_needs_an_owner_bearing_row_on_a_dead_lane(
        fixture_repo, tmp_path):
    """(B1b) THE RECEIPT'S S2-O2 IS ONLY A DEAD-LANE CLOSE ON OWNER ROWS.

    The dry-run candidate line of a NOT_OWNED tree names NO leg (`-`):
    NOT_OWNED carries no claim row, so it can never carry a close.  (The
    close path refuses such a tree — the sibling test above.)

    MUTANT M-B1a (must be RED): make the token unconditional again
    (`S2-O2` for EVERY falsy leg) — the `-` pin below then reads `S2-O2`
    for a tree with NO row behind it.
    """
    fr = fixture_repo
    tree = fr["tree"]
    census = not_owned_census(tmp_path, "census-dryrun-not-owned.json")
    r = run(*base_args(fr), "--census", census)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[tree]
    assert "RETIRE" in line, line
    assert fields(line)["ownership"] == "NOT_OWNED", line
    assert fields(line)["ownership-leg"] == "-", line
    assert "s2o3-creator-gone" not in line, line


def test_dry_run_line_names_a_dash_when_no_leg_was_established(
        fixture_repo, tmp_path):
    """(N2) `-` ONLY WHEN NO LEG WAS ESTABLISHED — a failed leg is not one.

    The creator-gone leg was CONSULTED and FAILED (creator-not-terminal):
    it never established anything, so the candidate line names `-` — never
    the raw internal record, never S2-O2.

    MUTANT M-B1a (must be RED): make the token unconditional again — the
    `-` pin then reads `S2-O2` for a tree whose leg FAILED.
    """
    fr = fixture_repo
    tree = fr["tree"]
    census = creator_gone_census(tmp_path, fr, tree, head_sha=fr["head6"],
                                  name="census-dryrun-failedleg.json")
    ist = write_instance_status(tmp_path, "is-failedleg.json",
                                 {"inst-creator": "mystery"})
    r = run(*base_args(fr), "--census", census, "--instance-status", ist)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[tree]
    assert "REFUSE" in line, line
    assert "s2o3-refuse(S2:creator-not-terminal)" in line, line
    assert fields(line)["ownership-leg"] == "-", line


def test_close_carries_the_creator_gone_shape_through_the_active_row(
        fixture_repo, tmp_path):
    """(B1b) THE CREATOR-GONE SHAPE: CLAIM ROW ABSENT + DISPATCH ROW PRESENT.

    The tree's `wt.claim.<slug>` row is ABSENT and its
    `wt.active.<branch>.<task-id>` row EXISTS with a TERMINAL creator:
      * a COMPLETE census classifies the row DEAD (the owner-liveness leg)
        and the ordinary gate CLEARS on it — the close is carried by the
        row and the receipt names `S2-O2`;
      * an INCOMPLETE census leaves the verdict UNKNOWN — the creator-gone
        leg answers it, and the receipt names
        `S2-O3(owner=<instance[:8]>,registry=<path>)`.

    MUTANT M-B1a (must be RED): make the token unconditional again — the
    DRY-RUN line pins below then read `-` / the raw record instead of the
    receipt tokens (the old script printed `-` for the DEAD-lane candidate
    and `s2o3-creator-gone` for the established leg).
    """
    fr = fixture_repo
    key = "wt.active.feature/house-lane.house-reliability-pack"

    def active_row_census(name, complete):
        rows = {key: {"path": None, "state": "active", "slug": "house-lane",
                      "owner_instance": "inst-creator"}}
        garbage = {} if complete else {"wt.claim.garbage": "not-an-object"}
        return rows, garbage

    # ── the CLOSE receipts ────────────────────────────────────────────────
    for label, complete in (("complete", True), ("incomplete", False)):
        tree = fresh_stage_tree(
            fr, tmp_path, f"wt-stage-v9.9.6-creatorgone-{label}")
        rows, garbage = active_row_census(f"census-cg-{label}.json", complete)
        rows[key]["path"] = str(tree)
        census = write_census(tmp_path, f"census-cg-{label}.json",
                              {**rows, **garbage},
                              context_keys={key: "ctx-partition-1"})
        ist = write_instance_status(tmp_path, f"is-cg-{label}.json",
                                     {"inst-creator": "completed"})
        ev = os.path.join(str(tmp_path), f"cg-{label}-evidence")
        r = run(*base_args(fr), "--census", census, "--instance-status", ist,
                "--close", tree, "--evidence-dir", ev)
        assert r.returncode == 0, (label, r.stdout, r.stderr)
        receipt = _close_fields(r.stdout)
        if complete:
            assert receipt["ownership-leg"] == "S2-O2", (label, receipt)
        else:
            assert receipt["ownership-leg"] == \
                f"S2-O3(owner=inst-cre,registry={tree})", (label, receipt)
        record = _close_record(ev, tree)
        assert record["ownership_leg_receipt"] == \
            receipt["ownership-leg"], (label, record)

    # ── the DRY-RUN candidate lines carry the SAME tokens ────────────────
    tree = fr["tree"]
    rows, garbage = active_row_census("census-cg-dryrun.json", True)
    rows[key]["path"] = str(tree)
    census = write_census(tmp_path, "census-cg-dryrun.json", dict(rows),
                          context_keys={key: "ctx-partition-1"})
    ist = write_instance_status(tmp_path, "is-cg-dryrun.json",
                                 {"inst-creator": "completed"})
    r = run(*base_args(fr), "--census", census, "--instance-status", ist)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[tree]
    assert "RETIRE" in line, line
    assert fields(line)["ownership"] == "OWNED_BY_DEAD_LANE", line
    assert fields(line)["ownership-leg"] == "S2-O2", line

    rows_i, garbage_i = active_row_census("census-cg-dryrun-inc.json", False)
    rows_i[key]["path"] = str(tree)
    census_i = write_census(tmp_path, "census-cg-dryrun-inc.json",
                            {**rows_i, **garbage_i},
                            context_keys={key: "ctx-partition-1"})
    ist_i = write_instance_status(tmp_path, "is-cg-dryrun-inc.json",
                                   {"inst-creator": "completed"})
    r = run(*base_args(fr), "--census", census_i, "--instance-status", ist_i)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[tree]
    assert "RETIRE" in line, line
    assert fields(line)["ownership"] == "OWNERSHIP_UNKNOWN", line
    assert fields(line)["ownership-leg"] == \
        f"S2-O3(owner=inst-cre,registry={tree})", line
    assert "s2o3-creator-gone" not in line, line
