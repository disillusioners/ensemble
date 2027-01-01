"""THE TRUTHFUL CLOSE RECEIPT — FOUR FAILABLE PINS (v0.33.9, item 1).

WHAT THIS SUITE PINS
--------------------
The house stage-tree close executor (``scripts/maintenance/retire_stage_trees.sh``)
writes a machine close receipt (``close-receipt.json``, schema
``stage-close-receipt-v1``).  The receipt is the ONLY durable record of what
a close actually did — and the belief that it LIED spread once already: a
receipt whose ``ownership_leg`` was null, and an attestation whose build
identity disagreed with the receipt's, were both believed to be broken
long after they were fixed.

So this suite is a PIN, not a second implementation: every invariant below
ALREADY HOLDS on trunk, and each pin is written so that it can FAIL — a
regression cannot pass silently.

  P1  RECEIPT TRUTH — the close receipt's ``ownership_leg`` is NON-NULL and
      EQUALS ``ownership_leg_receipt`` (the SAME resolved token).  The house
      rule for a leg is "never null, never `-`": a receipt without a leg is
      a bug, not a receipt.  Pinned on BOTH legs (the ordinary ``S2-O2``
      close and the creator-gone ``S2-O3(owner=…,registry=…)`` close).

  P2  ONE BUILD IDENTITY — the close receipt's ``build_identity`` EQUALS the
      ``s6-attestation.json``'s ``build_identity``.  The identity is resolved
      ONCE (in the attestation capture, from the JUST-CAPTURED sidecar
      fields) and the receipt READS that resolution: two writes of one
      resolution, so they can never disagree.

  P3  THE ASYMMETRY IS BY DESIGN — the RECEIPT-ATTACH record's
      ``build_identity`` is ALWAYS ``UNPROVEN`` (its sidecar set is EMPTY by
      construction: ``build_identity(tag, {})`` can never match a manifest),
      while a close receipt for the SAME tree can carry ``PROVEN``.  The two
      records are NOT contradictory: they are two different record kinds with
      two different inputs.  This pin exists so nobody "fixes" the attach
      record into a lie, and so nobody reads the pair as a contradiction.

  P4  THE PENDING LEG IS VISIBLE — a close whose census row for the closed
      path is STILL ``active`` with NO executor receipt ends with ``rc == 0``
      (the REMOVAL succeeded) and MUST carry
      ``kv_retire_verification == "pending-executor"``,
      ``kv_retire_overdue is True`` and ``kv_actions[].status ==
      "pending-executor"``.  ``rc == 0`` means "the removal succeeded", NOT
      "every leg closed" — a close that hid the pending leg behind a green
      rc would be the lie this pin kills.

FIXTURE DISCIPLINE
------------------
Every fixture is a THROWAWAY git repo under pytest's ``tmp_path`` — the real
host trees are NEVER touched, and a close only ever removes a synthetic tree.
The escape guard below refuses any path argument that resolves into a
LIVE-SHAPED root (the real repo / the real install root / the live
``ensemble-src-wt-*`` sibling family): the 2026-10-12 incident (two live
installs deleted by an unfenced fixture) is the precedent.  The guard is
copied from ``tests/unit/test_stage_tree_s2o3_leg.py`` — the discipline is
reused verbatim, and strengthened with the ``--attach-receipt`` flag.

THE OLD-RED SEAM
----------------
``RETIRE_STAGE_TREES_SCRIPT_OVERRIDE`` points the suite at a DIFFERENT
executor — the pre-invariant one — so a pin can be proven RED against the
tree that broke the invariant:

    git -C <repo> show d291cc65a^:scripts/maintenance/retire_stage_trees.sh \\
        > <dir>/retire_stage_trees.sh

(the executor imports its canonical vocabulary from ``script_dir``, so the
override script must sit BESIDE a copy of ``disk_reclaim_eligibility.py``
or the import fails closed and the close refuses for the WRONG reason).
"""
import json
import os
import subprocess

import pytest

#: THE CHECKOUT THIS SUITE LIVES IN — the executor under test is the one in
#: THIS tree (never a sibling's), unless an explicit override is in force.
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPT_OVERRIDE = os.environ.get("RETIRE_STAGE_TREES_SCRIPT_OVERRIDE")
SCRIPT = SCRIPT_OVERRIDE or os.path.join(REPO_ROOT, "scripts", "maintenance",
                                         "retire_stage_trees.sh")

REAL_REPO = "/home/nea/ensemble-src"
REAL_INSTALL_ROOT = "/home/nea/agents-ensemble"
SIDECAR_REL = "dist/ensemble-prod.build-provenance.json"
FE_SIDECAR_REL = ("frontend/dist/frontend/browser/"
                  "index.html.build-provenance.json")

#: the LIVE-SHAPED roots a synthetic test must never resolve
LIVE_SHAPED_ROOTS = tuple(
    os.path.realpath(p) for p in (REAL_REPO, REAL_INSTALL_ROOT)
)

#: THE SESSION'S OWN SCRATCH ROOT — the throwaway fixture home this repo's
#: root conftest pins pytest's basetemp under (``<checkout>/.pytest-scratch``,
#: overridable with ``ENSEMBLE_PYTEST_SCRATCH_ROOT``).  It lives INSIDE a
#: live-shaped sibling path, so the escape guard names it as the ONE
#: permitted fixture root: a fixture there is disposable by construction,
#: while every OTHER live sibling worktree stays refused.
SCRATCH_ROOT = os.path.realpath(
    os.environ.get("ENSEMBLE_PYTEST_SCRATCH_ROOT")
    or os.path.join(REPO_ROOT, ".pytest-scratch")
)

#: the flags whose NEXT argument is a path the escape guard inspects
_PATH_FLAGS = ("--repo", "--install-root", "--proc-root", "--census",
               "--instance-status", "--evidence-dir", "--close",
               "--attach-receipt")


def _under(path, root):
    """``path`` is ``root`` or lives under it."""
    return path == root or path.startswith(root + os.sep)


def _assert_not_live_shaped(args):
    """THE ESCAPE GUARD — no path argument may resolve into a live root."""
    args = list(args)
    for i, arg in enumerate(args):
        if arg in _PATH_FLAGS and i + 1 < len(args):
            resolved = os.path.realpath(args[i + 1])
            for root in LIVE_SHAPED_ROOTS:
                assert not _under(resolved, root), (
                    f"ESCAPE GUARD: {arg} resolves to a LIVE-SHAPED path "
                    f"({resolved}) — synthetic tests must pass a tmp path"
                )
            parts = resolved.split(os.sep)
            live_sibling = (
                len(parts) >= 4
                and parts[1] == "home" and parts[2] == "nea"
                and parts[3].startswith("ensemble-src-wt-")
            )
            if live_sibling:
                # the session's OWN scratch root is the throwaway fixture
                # home; every OTHER live sibling worktree is refused.
                assert _under(resolved, SCRATCH_ROOT), (
                    f"ESCAPE GUARD: {arg} resolves into a live sibling "
                    f"worktree ({resolved}) — synthetic tests must pass a "
                    f"tmp path under {SCRATCH_ROOT}"
                )


def run(*args, timeout=300, env=None):
    """Run the executor.  The escape guard is always enforced."""
    _assert_not_live_shaped(args)
    environ = dict(os.environ)
    # the ambient LSOF-fixture seam is a HARD-REFUSE on an action path
    # (rc 78) — scrub it so a caller's environment can never colour a
    # verdict; the fixture drives occupancy through --proc-root instead.
    environ.pop("ENSEMBLE_LSOF_FIXTURE", None)
    if env:
        environ.update(env)
    return subprocess.run([SCRIPT, *args], capture_output=True, text=True,
                          timeout=timeout, env=environ)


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
        "build_at": "2027-01-01T00:00:00Z",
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
    OWN tree — the module fixture's tree stays for the read-only assertions.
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
        json.dump({"read_at": read_at or "2027-01-01T00:00:00Z",
                   "source": "instances", "statuses": statuses}, f)
    return path


@pytest.fixture(scope="module")
def fixture_repo(tmp_path_factory):
    """Throwaway repo + origin/latest + a stage-tree class member.

      src                 the canonical checkout (never a candidate)
      wt-stage-v9.9.6     @ v9.9.6  detached, both sidecars — THE candidate
      feature/house-lane  the owner lane's branch, AT v9.9.6's commit

    Install roots:
      install-full       the journal proves v9.9.6's AND v9.9.9's promote
      install-proven     like install-full + a SURVIVING release manifest
                         whose binary_sha256 MATCHES the tree's sidecar —
                         the ONLY shape in which the build identity can be
                         PROVEN (the manifest is evicted by retention in most
                         closes, so UNPROVEN is the common case)
    """
    base = tmp_path_factory.mktemp("truthful-close-fixture")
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
    git("branch", "feature/house-lane", head6, cwd=src)
    tree = base / "wt-stage-v9.9.6"
    subprocess.run(["git", "-C", str(src), "worktree", "add", "--detach",
                    str(tree), "v9.9.6"], check=True, capture_output=True)
    write_sidecars(tree)

    staged_ev = {"ts": "2027-01-01T00:00:00Z", "event": "staged",
                 "detail": f"release v9.9.6 staged at {base}/releases/v9.9.6 "
                           "(rollback_safe=true source=stage.sh) — awaiting "
                           "ceremony"}
    promote6 = {"ts": "2027-01-01T00:30:00Z", "event": "commit",
                "detail": "promote v9.9.6 committed (gate+soak green)"}
    promote9 = {"ts": "2027-01-01T01:30:00Z", "event": "commit",
                "detail": "promote v9.9.9 committed (gate+soak green)"}
    install_full = base / "install-full"
    write_state(install_full, "v9.9.9", "v9.9.7", [staged_ev, promote6, promote9])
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

    yield {"base": str(base), "src": str(src), "tree": str(tree),
           "head6": head6,
           "install_full": str(install_full),
           "install_proven": str(install_proven),
           "proc_empty": str(proc_empty)}


def base_args(fr, install="install_full", proc="proc_empty"):
    return ["--repo", fr["src"], "--install-root", fr[install],
            "--proc-root", fr[proc]]


def close_census(tmp_path, tree, name="census-close.json", *, head_sha=None):
    """A COMPLETE, permissive census that names the tree's claim rows.

    The ``wt.claim.*`` row carries the WRITTEN FIELDS the close-time re-read
    demands (``release_version`` / ``stage_tag`` / ``head_sha`` — the tree's
    own HEAD, the tag WITHOUT its leading ``v`` as the version) so the close
    is not refused on the field contract.
    """
    if head_sha is None:
        head_sha = git("rev-parse", "HEAD", cwd=tree, check=False) or ""
    return write_census(
        tmp_path, name,
        {"wt.claim.house-lane": {"path": str(tree), "state": "closed",
                                 "slug": "house-lane",
                                 "release_version": "9.9.6",
                                 "stage_tag": "v9.9.6",
                                 "head_sha": head_sha},
         "wt.active.feature/house-lane.house-reliability-pack": {
             "path": str(tree), "state": "closed", "slug": "house-lane"}},
        context_keys={
            "wt.claim.house-lane": "ctx-partition-1",
            "wt.active.feature/house-lane.house-reliability-pack":
                "ctx-partition-1"})


def creator_gone_census(tmp_path, tree, *, name, head_sha, instance="inst-creator"):
    """THE CREATOR-GONE SHAPE — the S2-O3 leg's census.

    The garbage row makes the census read INCOMPLETE (a whole-table read
    whose rows do not all parse) — which is what the ownership core calls
    ``census_read_incomplete`` => OWNERSHIP_UNKNOWN => the S2-O3 leg is
    consulted.  The owner instance is TERMINAL (per the instance-status
    input), so the creator-gone leg can establish the ownership.
    """
    return write_census(
        tmp_path, name,
        {"wt.claim.house-lane": {"path": str(tree), "state": "active",
                                 "slug": "house-lane",
                                 "owner_instance": instance,
                                 "release_version": "9.9.6",
                                 "stage_tag": "v9.9.6",
                                 "head_sha": head_sha},
         "wt.claim.garbage": "not-an-object"},
        context_keys={"wt.claim.house-lane": "ctx-partition-1"})


def _close_record(ev, tree):
    """The machine-written close receipt for a closed tree."""
    base = os.path.basename(tree)
    path = os.path.join(ev, base, "close-receipt.json")
    assert os.path.isfile(path), os.listdir(os.path.join(ev, base))
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _attestation(ev, tree):
    """The S6 pre-apply attestation for a closed tree."""
    base = os.path.basename(tree)
    path = os.path.join(ev, base, "s6-attestation.json")
    assert os.path.isfile(path), os.listdir(os.path.join(ev, base))
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _close_fields(out):
    """The key=value tokens of the house `wt-stage-close:` receipt line."""
    lines = [ln for ln in out.splitlines() if ln.startswith("wt-stage-close:")]
    assert len(lines) == 1, out
    return dict(t.split("=", 1) for t in lines[0].split()[1:] if "=" in t)


def _attach_fields(out):
    """The key=value tokens of the house `wt-stage-attach:` receipt line."""
    lines = [ln for ln in out.splitlines() if ln.startswith("wt-stage-attach:")]
    assert len(lines) == 1, out
    return dict(t.split("=", 1) for t in lines[0].split()[1:] if "=" in t)


# ── THE SEAM ────────────────────────────────────────────────────────────────

def test_the_executor_under_test_is_the_one_in_this_checkout():
    """THE EXECUTOR UNDER TEST IS THIS CHECKOUT'S (or an explicit override).

    The suite pins the house executor; a stale copy silently under test
    would make every pin vacuous.  The override is the OLD-RED seam and is
    named in the environment, so it is visible rather than implicit.
    """
    assert os.path.isfile(SCRIPT), SCRIPT
    if SCRIPT_OVERRIDE:
        assert os.path.realpath(SCRIPT) != os.path.realpath(
            os.path.join(REPO_ROOT, "scripts", "maintenance",
                         "retire_stage_trees.sh")), SCRIPT
        return
    assert os.path.realpath(SCRIPT) == os.path.realpath(
        os.path.join(REPO_ROOT, "scripts", "maintenance",
                     "retire_stage_trees.sh")), SCRIPT


# ── P1 — THE RECEIPT NAMES THE LEG THAT CARRIED THE CLOSE ──────────────────

def test_p1_close_receipt_leg_is_non_null_and_equals_the_leg_receipt(
        fixture_repo, tmp_path):
    """P1 — THE CLOSE RECEIPT'S `ownership_leg` IS THE RESOLVED LEG.

    House rule: a receipt's leg is NEVER null and NEVER `-` — a receipt
    without a leg is a bug, not a receipt.  The receipt carries the leg
    TWICE (``ownership_leg`` and ``ownership_leg_receipt``) and the two
    must be the SAME token, because they are one resolution written twice.

    RED before the fix: `ownership_leg` was the RAW CANDIDATE — null on the
    ordinary S2-O2 close, and the internal `s2o3-creator-gone` marker (NOT
    receipt vocabulary) on the creator-gone close.

    MUTANT (must be RED): write `"ownership_leg": fresh.get("ownership_leg")`
    back into the close record.
    """
    fr = fixture_repo

    # (a) THE ORDINARY S2-O2 CLOSE
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-p1-s2o2")
    census = close_census(tmp_path, tree, name="census-p1-s2o2.json")
    ev = os.path.join(str(tmp_path), "p1-s2o2-evidence")
    r = run(*base_args(fr), "--census", census, "--close", tree,
            "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)
    record = _close_record(ev, tree)
    assert record["ownership_leg"] is not None, record
    assert record["ownership_leg"] != "-", record
    assert record["ownership_leg"] == "S2-O2", record
    assert record["ownership_leg"] == record["ownership_leg_receipt"], record
    # the stdout receipt line names the SAME leg
    assert _close_fields(r.stdout)["ownership-leg"] == record["ownership_leg"], \
        (r.stdout, record)

    # (b) THE CREATOR-GONE S2-O3 CLOSE — the same two keys, the same token
    tree3 = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-p1-s2o3")
    census3 = creator_gone_census(tmp_path, tree3, name="census-p1-s2o3.json",
                                  head_sha=fr["head6"])
    ist = write_instance_status(tmp_path, "is-p1-s2o3.json",
                                 {"inst-creator": "completed"})
    ev3 = os.path.join(str(tmp_path), "p1-s2o3-evidence")
    r3 = run(*base_args(fr), "--census", census3, "--instance-status", ist,
             "--close", tree3, "--evidence-dir", ev3)
    assert r3.returncode == 0, (r3.stdout, r3.stderr)
    record3 = _close_record(ev3, tree3)
    expected3 = f"S2-O3(owner=inst-cre,registry={tree3})"
    assert record3["ownership_leg"] is not None, record3
    assert record3["ownership_leg"] == expected3, record3
    assert record3["ownership_leg"] == record3["ownership_leg_receipt"], record3
    assert _close_fields(r3.stdout)["ownership-leg"] == expected3, \
        (r3.stdout, record3)


# ── P2 — ONE BUILD IDENTITY, TWO WRITES ────────────────────────────────────

def test_p2_close_receipt_and_attestation_agree_on_the_build_identity(
        fixture_repo, tmp_path):
    """P2 — THE RECEIPT'S `build_identity` IS THE ATTESTATION'S.

    The build identity is resolved ONCE — in the S6 attestation capture,
    from the JUST-CAPTURED sidecar fields — and the close receipt READS
    that resolution.  Two writes of ONE resolution: they can never
    disagree.

    The fixture's install root keeps a SURVIVING release manifest whose
    ``binary_sha256`` MATCHES the tree's sidecar — the only shape in which
    the identity is PROVEN at all (retention evicts the manifest in most
    closes, so UNPROVEN is the common case).

    RED before the fix: the attestation hardcoded ``"UNPROVEN"`` while the
    receipt derived its OWN identity — so the two records of the SAME close
    said different things.

    MUTANT (must be RED): hardcode the ATTESTATION's `build_identity` to
    "UNPROVEN" while the close receipt READS the attestation's — so the
    receipt's PROVEN identity disagrees with the attestation's UNPROVEN and
    the pin fires.  (The "re-derive in the close path" mutant is NOT
    valid: re-deriving is the SAME function of the SAME inputs — a no-op by
    construction — which is exactly why it cannot fail.)
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-p2-identity")
    census = close_census(tmp_path, tree, name="census-p2.json")
    ev = os.path.join(str(tmp_path), "p2-evidence")
    r = run(*base_args(fr, install="install_proven"), "--census", census,
            "--close", tree, "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)
    attestation = _attestation(ev, tree)
    record = _close_record(ev, tree)
    # THE INVARIANT: one resolution, two writes — they can never disagree
    assert record["build_identity"] == attestation["build_identity"], (
        f"the close receipt says {record['build_identity']!r} and the "
        f"attestation says {attestation['build_identity']!r} — one "
        f"resolution must be written twice, never derived twice")
    # … and in THIS fixture the resolution IS PROVEN (the surviving manifest
    # matches the captured sidecar), so the equality is not vacuous.
    assert attestation["build_identity"] == "PROVEN", attestation
    assert record["build_identity"] == "PROVEN", record
    # the stdout receipt line carries the same identity
    assert _close_fields(r.stdout)["build-identity"] == record["build_identity"], \
        (r.stdout, record)


# ── P3 — THE ATTACH/CLOSE ASYMMETRY IS BY DESIGN ───────────────────────────

def test_p3_attach_record_is_unproven_by_design_while_a_close_can_be_proven(
        fixture_repo, tmp_path):
    """P3 — THE ATTACH RECORD'S `build_identity` IS `UNPROVEN` BY DESIGN.

    THE ASYMMETRY IS BY DESIGN — THE TWO RECORDS ARE NOT CONTRADICTORY.

    The RECEIPT-ATTACH mode writes a receipt for an ALREADY-GONE tree: it
    never captures the tree's build-provenance sidecars, so its identity is
    computed from an EMPTY sidecar set (``build_identity(tag, {})``), which
    can never match a manifest and is therefore ALWAYS ``UNPROVEN``.  A
    CLOSE receipt for the SAME tree captures the sidecars and can carry
    ``PROVEN``.

    Two different record kinds, two different inputs — the same tree, two
    honest values.  Reading them as a contradiction is the mistake this
    docstring exists to prevent; "fixing" the attach record into a PROVEN
    lie is the mistake this pin exists to prevent.

    MUTANT (must be RED): feed the attach record a non-empty sidecar set
    (``build_identity(tag, {"artifact_sha256": ...})``) so the attach
    receipt claims PROVEN — a claim the mode never verified.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-p3-asymmetry")
    census = close_census(tmp_path, tree, name="census-p3.json")
    ev = os.path.join(str(tmp_path), "p3-evidence")

    # (a) THE CLOSE — the tree's sidecars ARE captured -> the identity can
    #     be PROVEN (the surviving manifest matches the sidecar).
    r = run(*base_args(fr, install="install_proven"), "--census", census,
            "--close", tree, "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)
    close_record = _close_record(ev, tree)
    assert close_record["build_identity"] == "PROVEN", close_record

    # (b) THE ATTACH — the SAME tree's path, the SAME evidence dir.  The
    #     attach mode never captures sidecars: its identity is UNPROVEN.
    ra = run(*base_args(fr, install="install_proven"), "--census", census,
             "--attach-receipt", tree, "--ownership-leg", "S2-O2",
             "--version", "9.9.6", "--git-head", fr["head6"],
             "--evidence-dir", ev)
    assert ra.returncode == 0, (ra.stdout, ra.stderr)
    attach_path = os.path.join(ev, os.path.basename(tree), "attach-receipt.json")
    assert os.path.isfile(attach_path), os.listdir(
        os.path.join(ev, os.path.basename(tree)))
    with open(attach_path, encoding="utf-8") as f:
        attach_record = json.load(f)
    assert attach_record["record_kind"] == "attach-receipt", attach_record
    assert attach_record["build_identity"] == "UNPROVEN", attach_record
    assert _attach_fields(ra.stdout)["build-identity"] == "UNPROVEN", ra.stdout
    # … and the SAME tree's close receipt says PROVEN: the asymmetry, named
    assert close_record["build_identity"] == "PROVEN", close_record
    assert attach_record["path"] == close_record["path"], (
        attach_record["path"], close_record["path"])


# ── P4 — THE PENDING LEG IS VISIBLE ON A ZERO-RC CLOSE ─────────────────────

def test_p4_a_pending_kv_leg_is_visible_even_when_the_close_returns_zero(
        fixture_repo, tmp_path):
    """P4 — `rc == 0` IS NOT "EVERY LEG CLOSED".

    The executor is DB-free: it never ran the retire verb, so the census row
    for the closed path is STILL ``active`` with NO executor receipt behind
    it.  The REMOVAL succeeded, so ``rc`` is 0 — and the pending leg MUST
    still be visible on the receipt:
      * ``kv_retire_verification == "pending-executor"``,
      * ``kv_retire_overdue is True``,
      * every ``kv_actions[].status == "pending-executor"``.

    A close that hid the pending leg behind a green rc would be the lie this
    pin kills: the reader would read "0" and believe every leg closed.

    MUTANT (must be RED): force ``kv_retire_verification`` to ``"settled"``
    (or drop the post-close verification leg) — the receipt then reads as
    a fully-settled close.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-p4-pending")
    census = write_census(
        tmp_path, "census-p4-pending.json",
        {"wt.claim.house-lane": {"path": str(tree), "state": "active",
                                 "slug": "house-lane",
                                 "owner_instance": "inst-creator",
                                 "release_version": "9.9.6",
                                 "stage_tag": "v9.9.6",
                                 "head_sha": fr["head6"]}},
        context_keys={"wt.claim.house-lane": "ctx-partition-1"})
    ist = write_instance_status(tmp_path, "is-p4-pending.json",
                                 {"inst-creator": "completed"})
    ev = os.path.join(str(tmp_path), "p4-evidence")
    r = run(*base_args(fr), "--census", census, "--instance-status", ist,
            "--close", tree, "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)
    record = _close_record(ev, tree)
    # the REMOVAL succeeded — rc 0 says NOTHING about the kv leg
    assert record["rc"] == 0, record
    # … and the pending leg is VISIBLE anyway
    assert record["kv_retire_verification"] == "pending-executor", record
    assert record["kv_retire_overdue"] is True, record
    assert record["kv_retire_overdue_keys"] == ["wt.claim.house-lane"], record
    assert record["kv_actions"], record
    for action in record["kv_actions"]:
        assert action["status"] == "pending-executor", action
    # the debt is also NAMED on stderr, so an operator reading the stream
    # (not the JSON) sees it too
    overdue = [ln for ln in r.stderr.splitlines()
               if ln.startswith("wt-stage-kv-overdue:")]
    assert len(overdue) == 1, r.stderr
    assert "key=wt.claim.house-lane" in overdue[0], overdue[0]
    assert "reason=kv-retire-overdue" in overdue[0], overdue[0]


# ── P5 — THE OPERATOR-FACING LINE CARRIES THE KV LEG VERDICT ──────────────

#: THE HOUSE FIELDS the `wt-stage-close:` line carries — every one of them
#: is READ by another consumer, so none may ever be removed or renamed.
#: The pin is a SUPERSET check: a later ADDITIVE field is fine, a removed
#: or renamed one is not.
HOUSE_CLOSE_FIELDS = {
    "path", "version", "tag", "tip", "git_head", "git_dirty", "build_at",
    "build_tool", "binary_sha256", "fe_sha256", "rb_source", "rc",
    "build-identity", "ownership-leg",
}

#: THE RECORD'S VERDICT VOCABULARY — the line's token is one of these and
#: never anything else (never null, never `-`).
KV_VERIFICATION_VOCABULARY = {
    "settled", "pending-executor", "executor-receipted", "unverified",
}


def _line_kv_leg(stdout):
    """THE PRODUCED LINE'S `kv-leg` TOKEN — an ABSENT token is named as such.

    The absence is the failure this pin exists to catch, so it is reported
    as an absence (never as a bare KeyError).
    """
    fields = _close_fields(stdout)
    assert "kv-leg" in fields, (
        "the wt-stage-close: line carries NO kv-leg token — the kv verdict "
        f"must be visible on the operator-facing surface: {stdout}")
    return fields["kv-leg"]


def _pending_census(tmp_path, tree, head_sha, name):
    """A census whose row for the tree is STILL `active` (no retire yet)."""
    return write_census(
        tmp_path, name,
        {"wt.claim.house-lane": {"path": str(tree), "state": "active",
                                 "slug": "house-lane",
                                 "owner_instance": "inst-creator",
                                 "release_version": "9.9.6",
                                 "stage_tag": "v9.9.6",
                                 "head_sha": head_sha}},
        context_keys={"wt.claim.house-lane": "ctx-partition-1"})


def test_p5_the_close_line_carries_the_kv_leg_verdict(fixture_repo, tmp_path):
    """P5 — THE HOUSE LINE CARRIES THE KV LEG VERDICT.

    `rc` on the `wt-stage-close:` line is the REMOVAL's rc — "the removal
    succeeded", NOT "every leg closed".  The kv verdict used to live ONLY in
    the JSON record (and in a STDERR notice), so the line — the surface the
    house actually greps — read as an unqualified success while a leg was
    still pending.  ONE truth, two surfaces: the line now carries the SAME
    token the record carries (`kv-leg=` == `kv_retire_verification`).

    THE PIN IS ON THE PRODUCED LINE, never on the script's source text.

    MUTANT (must be RED): drop the `kv-leg=` field from the line, or let the
    line report `settled` while the record says `pending-executor`.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-p5-pending")
    census = _pending_census(tmp_path, tree, fr["head6"], "census-p5.json")
    ist = write_instance_status(tmp_path, "is-p5.json",
                                 {"inst-creator": "completed"})
    ev = os.path.join(str(tmp_path), "p5-evidence")
    r = run(*base_args(fr), "--census", census, "--instance-status", ist,
            "--close", tree, "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)

    # ── THE PRODUCED LINE ──
    lines = [ln for ln in r.stdout.splitlines()
             if ln.startswith("wt-stage-close:")]
    assert len(lines) == 1, r.stdout
    line = lines[0]
    receipt = dict(t.split("=", 1) for t in line.split()[1:] if "=" in t)

    # (a) THE LINE CARRIES THE KV-LEG TOKEN
    assert "kv-leg" in receipt, (
        f"the wt-stage-close: line carries NO kv-leg token — the kv verdict "
        f"must be visible on the operator-facing surface: {line}")
    token = receipt["kv-leg"]
    assert token not in ("", "-", "None", "null"), line
    assert token in KV_VERIFICATION_VOCABULARY, line

    # (b) THE TOKEN EQUALS THE PRODUCED RECORD'S VERDICT — one resolution,
    #     two writes; the line and the record can never disagree.
    record = _close_record(ev, tree)
    assert token == record["kv_retire_verification"], (token, record)

    # (c) THE LINE IS NOT AN UNQUALIFIED SUCCESS: the REMOVAL's rc says the
    #     removal succeeded, and the verdict beside it says the LEG is still
    #     pending.  A reader of the line alone sees BOTH.
    assert receipt["rc"] == "0", line
    assert token == "pending-executor", line
    assert record["kv_retire_overdue"] is True, record

    # every house field survives — nothing removed, nothing renamed
    assert HOUSE_CLOSE_FIELDS <= set(receipt), (sorted(receipt), line)

    # the STREAM ORDER is the house order: the close line FIRST, `registry:`
    # right after it, the `wt-stage-kv:` action lines after that.
    stdout_lines = r.stdout.splitlines()
    close_at = stdout_lines.index(line)
    registry_at = next(i for i, ln in enumerate(stdout_lines)
                       if ln.startswith("registry:"))
    kv_at = next(i for i, ln in enumerate(stdout_lines)
                 if ln.startswith("wt-stage-kv:"))
    assert close_at < registry_at < kv_at, (close_at, registry_at, kv_at)


def test_p5_the_line_token_spans_the_whole_kv_verdict_vocabulary(
        fixture_repo, tmp_path):
    """P5 — THE LINE'S TOKEN SPANS THE RECORD'S WHOLE VOCABULARY.

    Four scenarios, four verdicts, and in EVERY one the line's token is the
    record's `kv_retire_verification` — the line never carries a token the
    JSON record does not, and never a token outside the vocabulary:

      settled            the rows are not `active` — nothing is owed
      pending-executor  a row is still `active` and no receipt is behind it
      executor-receipted the row is still `active` but a receipt covers it
      unverified        the census re-read itself failed (the debt is
                        UNKNOWN, never silently "fine")

    The `unverified` scenario puts the census FILE inside the stage tree
    (at an ignored path): the decision pass reads it BEFORE the removal and
    the post-close re-read finds it GONE — the honest verdict for a debt
    that could not be checked.
    """
    fr = fixture_repo

    # (1) SETTLED — no `active` row for the closed path.
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-p5-settled")
    census = close_census(tmp_path, tree, name="census-p5-settled.json")
    ev = os.path.join(str(tmp_path), "p5-settled-evidence")
    r = run(*base_args(fr), "--census", census, "--close", tree,
            "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)
    record = _close_record(ev, tree)
    assert record["kv_retire_verification"] == "settled", record
    assert _line_kv_leg(r.stdout) == "settled", r.stdout

    # (2) PENDING-EXECUTOR — a row still `active`, no receipt.
    tree2 = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-p5-pending")
    census2 = _pending_census(tmp_path, tree2, fr["head6"], "census-p5-pend.json")
    ist2 = write_instance_status(tmp_path, "is-p5-pend.json",
                                  {"inst-creator": "completed"})
    ev2 = os.path.join(str(tmp_path), "p5-pending-evidence")
    r2 = run(*base_args(fr), "--census", census2, "--instance-status", ist2,
             "--close", tree2, "--evidence-dir", ev2)
    assert r2.returncode == 0, (r2.stdout, r2.stderr)
    record2 = _close_record(ev2, tree2)
    assert record2["kv_retire_verification"] == "pending-executor", record2
    assert _line_kv_leg(r2.stdout) == "pending-executor", r2.stdout

    # (3) EXECUTOR-RECEIPTED — the same still-`active` row, but a receipt
    #     covers it: RECONCILED, never overdue.
    tree3 = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-p5-receipted")
    census3 = _pending_census(tmp_path, tree3, fr["head6"], "census-p5-rec.json")
    ist3 = write_instance_status(tmp_path, "is-p5-rec.json",
                                  {"inst-creator": "completed"})
    ev3 = os.path.join(str(tmp_path), "p5-receipted-evidence")
    r3 = run(*base_args(fr), "--census", census3, "--instance-status", ist3,
             "--close", tree3, "--evidence-dir", ev3, "--kv-receipt",
             "repair-log-77")
    assert r3.returncode == 0, (r3.stdout, r3.stderr)
    record3 = _close_record(ev3, tree3)
    assert record3["kv_retire_verification"] == "executor-receipted", record3
    assert _line_kv_leg(r3.stdout) == "executor-receipted", r3.stdout

    # (4) UNVERIFIED — the census FILE lives inside the tree: the decision
    #     pass reads it, the removal takes it away, and the post-close
    #     re-read cannot be performed.  The debt is UNKNOWN, never "fine".
    tree4 = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-p5-unverified")
    inner = os.path.join(tree4, "dist")
    os.makedirs(inner, exist_ok=True)
    census4 = os.path.join(inner, "census-inside-the-tree.json")
    with open(census4, "w") as f:
        json.dump({"scope": "whole-table", "rows": {
            "wt.claim.house-lane": {"path": str(tree4), "state": "active",
                                    "slug": "house-lane",
                                    "owner_instance": "inst-creator",
                                    "release_version": "9.9.6",
                                    "stage_tag": "v9.9.6",
                                    "head_sha": fr["head6"]}},
            "context_keys": {"wt.claim.house-lane": "ctx-partition-1"}}, f)
    ist4 = write_instance_status(tmp_path, "is-p5-unver.json",
                                  {"inst-creator": "completed"})
    ev4 = os.path.join(str(tmp_path), "p5-unverified-evidence")
    r4 = run(*base_args(fr), "--census", census4, "--instance-status", ist4,
             "--close", tree4, "--evidence-dir", ev4)
    assert r4.returncode == 0, (r4.stdout, r4.stderr)
    record4 = _close_record(ev4, tree4)
    assert record4["kv_retire_verification"] == "unverified", record4
    assert _line_kv_leg(r4.stdout) == "unverified", r4.stdout


# ── P6 — THE MIXED-STATE LINE PIN ─────────────────────────────────────────

def _start_mixed_state_helper(evidence_dir, census_path, extra_row_key,
                              extra_row, timeout=60):
    """A DETERMINISTIC (non-race) census modifier.

    The close reads the census TWICE: once at the decision pass (`Ctx()`,
    before the removal) and once after it.  This path writes NO census (only
    the evidence dir and the close receipt), but the census is a SHARED
    export: another lane, or a re-armed claim, CAN change it between the two
    reads — and THAT is the state where `reconciled` and `overdue` can both
    be non-empty (P6).  To exercise the precedence fix the helper injects
    exactly that: it waits for the evidence dir to appear (which is created
    AFTER the decision pass, during the S6 attestation capture) and ONLY THEN
    appends the second row.  The decision pass therefore sees ONE row; the
    post-close re-read sees TWO.  The ordering is guaranteed by the
    executor's own pipeline (ctx read → attestation → removal → re-read),
    never by a sleep race: the helper keys off the evidence dir, which cannot
    appear before the ctx read.
    """
    import json as _json
    import subprocess as _sp
    import sys as _sys
    row_file = os.path.join(os.path.dirname(census_path),
                            "mixed-extra-row.json")
    with open(row_file, "w") as f:
        _json.dump({"key": extra_row_key, "row": extra_row}, f)
    code = (
        "import json, os, sys, time\n"
        "ev, census, row_file = sys.argv[1], sys.argv[2], sys.argv[3]\n"
        "while not os.path.isdir(ev):\n"
        "    time.sleep(0.01)\n"
        "with open(row_file) as f:\n"
        "    extra = json.load(f)\n"
        "with open(census) as f:\n"
        "    doc = json.load(f)\n"
        "doc['rows'][extra['key']] = extra['row']\n"
        "with open(census, 'w') as f:\n"
        "    json.dump(doc, f)\n"
    )
    return _sp.Popen([_sys.executable, "-c", code, evidence_dir, census_path,
                      row_file])


def test_p6_the_mixed_state_line_reads_pending_executor(fixture_repo, tmp_path):
    """P6 — THE MIXED-STATE LINE PIN.

    THE DEFECT THIS KILLS: `reconciled` and `overdue` are built from the
    SAME loop over the SAME read, but they are NOT mutually exclusive when
    the census is SHARED and changes between the two reads — a row that is
    `active` in the POST-CLOSE READ but ABSENT from the decision-pass read
    lands in `overdue` while a row that was already there and is covered by
    an executor receipt lands in `reconciled`.  With `reconciled` checked
    first the line read `rc=0 kv-leg=executor-receipted` (success-sounding)
    while a leg was genuinely PENDING — the exact lie this cut exists to
    kill, now on the line the cut created.  `overdue` must DOMINATE.

    THE PIN IS ON THE PRODUCED LINE, never on the source text.

    MUTANT (must be RED): revert the precedence to `reconciled` before
    `overdue` — the mixed-state line then reads `kv-leg=executor-receipted`.
    """
    fr = fixture_repo
    tree = fresh_stage_tree(fr, tmp_path, "wt-stage-v9.9.6-p6-mixed")
    census = write_census(
        tmp_path, "census-p6.json",
        {"wt.claim.house-lane": {"path": str(tree), "state": "active",
                                 "slug": "house-lane",
                                 "owner_instance": "inst-creator",
                                 "release_version": "9.9.6",
                                 "stage_tag": "v9.9.6",
                                 "head_sha": fr["head6"]}},
        context_keys={"wt.claim.house-lane": "ctx-partition-1"})
    extra_row = {"path": str(tree), "state": "active", "slug": "house-lane",
                 "owner_instance": "inst-creator", "release_version": "9.9.6",
                 "stage_tag": "v9.9.6", "head_sha": fr["head6"]}
    ist = write_instance_status(tmp_path, "is-p6.json",
                                 {"inst-creator": "completed"})
    ev = os.path.join(str(tmp_path), "p6-evidence")
    helper = _start_mixed_state_helper(
        ev, census, "wt.active.feature/house-lane.house-reliability-pack",
        extra_row)
    try:
        r = run(*base_args(fr), "--census", census, "--instance-status", ist,
                "--close", tree, "--evidence-dir", ev, "--kv-receipt",
                "repair-log-77")
    finally:
        try:
            helper.wait(timeout=10)
        except Exception:
            helper.kill()
    assert r.returncode == 0, (r.stdout, r.stderr)

    # ── THE PRODUCED LINE ──
    receipt = _close_fields(r.stdout)
    record = _close_record(ev, tree)
    assert "kv-leg" in receipt, (
        "the wt-stage-close: line carries NO kv-leg token: " + r.stdout)
    # (a) THE LINE READS pending-executor — NOT executor-receipted.
    assert receipt["kv-leg"] == "pending-executor", r.stdout
    # (b) THE RECORD INHERITS THE SAME RESOLUTION.
    assert receipt["kv-leg"] == record["kv_retire_verification"], (
        receipt["kv-leg"], record["kv_retire_verification"])
    assert record["kv_retire_verification"] == "pending-executor", record
    # (c) THE DEBT IS STILL VISIBLE — overdue is True, and BOTH keys
    #     are still named (the overdue row in overdue_keys, the reconciled
    #     row in reconciled_keys): the fix does not LOSE the reconciled
    #     leg's information.
    assert record["kv_retire_overdue"] is True, record
    assert "wt.active.feature/house-lane.house-reliability-pack" in (
        record["kv_retire_overdue_keys"]), record
    assert "wt.claim.house-lane" in record["kv_retire_reconciled_keys"], record
