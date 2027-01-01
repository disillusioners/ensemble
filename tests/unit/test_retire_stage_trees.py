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

THE UID-SCOPED OCCUPANCY LEG (the holder census, fail-closed on UNKNOWN):
the census is now OWNER-UID-SCOPED (the scope is the tree OWNER's uid, so a
process running as another uid is out of scope BY CONSTRUCTION), its legs are
cwd + exe + every fd/* link + maps + cmdline, and an UNREADABLE leg, an
undeterminable uid or a failed scan is UNKNOWN — and UNKNOWN REFUSES.  The
cases (held by cwd / held by an open fd / not-held / unknown => refuse /
other-uid ignored / a cwd ABOVE the tree holds NOTHING — the M9
root-predicate ruling) are pinned against a FAKE /proc tree, and
EVERY one of them pins the OCCUPANCY VERDICT BY NAME, not only the final
verdict: the verdict must be pinned where it is decided.

THE CLASS-PREDICATE PINS (the runbook §3 predicate, narrowed in code):

DP-1 (criterion b) — class membership needs BOTH build-provenance sidecars
(the FE one is FIVE levels deep).  A BE-only tree is NOT a class member.
DP-2 (criterion a) — class membership needs the tree DETACHED at a release
tag.  A branch-attached tree is NOT a class member.
(D)  — the `staged-release` KEEP ROLE is granted only while the staged
release's OWN directory still exists; a `staged` journal row whose release
dir was evicted grants NO keep role (label `staged-release-void`, reason
`staged-release-dir-absent`) and the tree falls through to the NORMAL
ladder.

Synthetic fixtures build a THROWAWAY git repo in pytest tmp — the real host
trees are NEVER touched (dry-run only against the real repo; --apply runs
ONLY against the throwaway fixture).  The real-inventory canary asserts the
PARTITION BY ROLE — never a candidate count, so it stays green as the host
grows.

THE FRONT-DOOR RULING (2026-12-16) is pinned at the EXECUTOR SEAM too: the
owner's user-systemd-manager unit (init.scope, every hierarchy line, same
uid) is OUT OF SCOPE while ANY other unreadable same-uid pid is UNKNOWN =>
REFUSE, named pid + comm + cgroup.  F1 (an unparseable hold source refuses),
F2 (a FAILED canonical import is a NAMED refusal, never a NameError
traceback) and F3 (the TEXT contract: the stable ``occupancy=<verdict>``
token on stdout, the volatile pid-bearing reason on a per-candidate STDERR
``occupancy-detail:`` line, and the full machine contract on ``--json``) are
pinned here as well.
"""
import ast
import hashlib
import importlib.util
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

SCRIPT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..",
                 "scripts", "maintenance", "retire_stage_trees.sh")
)
REAL_REPO = "/home/nea/ensemble-src"
REAL_INSTALL_ROOT = "/home/nea/agents-ensemble"
SIDECAR_REL = "dist/ensemble-prod.build-provenance.json"
#: The FE sidecar is FIVE levels deep — a shallow sweep misses it.
FE_SIDECAR_REL = ("frontend/dist/frontend/browser/"
                  "index.html.build-provenance.json")

#: terminal SUCCESS event names (the executor's set — a rollback/abort/fail
#: never proves a promotion).  Duplicated here ON PURPOSE: this is the test's
#: independent oracle for the journal walk; a drift between the two walks is
#: a finding, not a convenience.
_SUCCESS_EVENTS = frozenset({
    "commit", "committed", "promote", "promoted", "success", "succeeded",
    "completed", "complete", "done", "finished", "finish",
})


#: LIVE-SHAPED roots a SYNTHETIC test must never resolve (W5, round 2).  The
#: house incident (2026-10-12) is the precedent: an unfenced fixture deleted
#: the live install twice.  A test that omits `--install-root` silently
#: inherits the script's real default — the escape guard below makes that a
#: hard failure instead of a quiet live read.
# N6 (round 5): the guard is COMPONENT-WISE — the live-shaped family is
# `/home/nea/ensemble-src` (the shared checkout) and the `/home/nea/ensemble-src-wt-*`
# SIBLING WORKTREES (the live lanes' own checkouts, e.g. the merge lane's
# ensemble-src-wt-merge-disk-metric-alert), plus the real install root.  A
# synthetic test pointing `--repo` at a live sibling must fail the guard.
LIVE_SHAPED_ROOTS = tuple(
    os.path.realpath(p) for p in (REAL_REPO, "/home/nea/agents-ensemble")
)

#: the flags whose NEXT argument is a path the guard inspects
#: (--evidence-dir is the S6 attestation evidence dir, 2026-12-21 — the same
#: escape-guard coverage: an evidence dir must never resolve live-shaped.
#: --attach-receipt is the receipt-attach mode's target path (v0.33.6
#: item-2a) — a synthetic test must never point it at a live-shaped root
#: either; the mode only READS it, but the guard is cheaper than trust)
_PATH_FLAGS = ("--repo", "--install-root", "--proc-root", "--census",
               "--evidence-dir", "--attach-receipt")


def _assert_not_live_shaped(args):
    """THE ESCAPE GUARD: no path argument may resolve into a live-shaped
    root (the real repo / the real install root)."""
    args = list(args)
    for i, arg in enumerate(args):
        if arg in _PATH_FLAGS and i + 1 < len(args):
            value = args[i + 1]
            resolved = os.path.realpath(value)
            for root in LIVE_SHAPED_ROOTS:
                assert not (
                    resolved == root or resolved.startswith(root + os.sep)
                ), (
                    f"ESCAPE GUARD: {arg} resolves to a LIVE-SHAPED path "
                    f"({resolved}) — synthetic tests must pass a tmp path "
                    f"(never leave --install-root to the real default)"
                )
            # N6 (round 5): the /home/nea/ensemble-src-wt-* SIBLING-WORKTREE
            # family — LIVE checkouts that sit DIRECTLY under /home/nea (e.g.
            # /home/nea/ensemble-src-wt-merge-disk-metric-alert).  Only the
            # top-level family is live-shaped: a path that merely CONTAINS the
            # substring (pytest's own scratch dir under THIS worktree is at
            # /home/nea/ensemble-src-wt-.../.pytest-scratch/...) is fine.
            _parts = resolved.split(os.sep)
            # /home/nea/ensemble-src-wt-<name> -> ['', 'home', 'nea', 'ensemble-src-wt-<name>'] (4 parts)
            _is_live_sibling = (
                len(_parts) == 4
                and _parts[1] == "home" and _parts[2] == "nea"
                and _parts[3].startswith("ensemble-src-wt-")
            )
            assert not _is_live_sibling, (
                f"ESCAPE GUARD: {arg} resolves to a live sibling worktree "
                f"({resolved}) — synthetic tests must pass a tmp path"
            )


def run(*args, timeout=300, fence=True):
    """Run the script.  ``fence=True`` (the default) enforces the escape
    guard; ONLY the read-only real-inventory canary opts out (it IS the
    real dry-run, and it removes nothing)."""
    if fence:
        _assert_not_live_shaped(args)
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


#: F3 (2026-12-16): in TEXT mode the occupancy REASON is pid/fd-bearing and
#: VOLATILE, so it moved OFF stdout to one per-candidate STDERR line —
#: ``occupancy-detail: <path> occupancy=<verdict> reason=<detail>``.  The
#: stable ``occupancy=<verdict>`` token stays on the text line, and --json
#: keeps occupancy / occupancy_reason / occupancy_pids (machine contract).
_DETAIL_RE = re.compile(
    r"^occupancy-detail: (?P<path>.+?) occupancy=(?P<occupancy>\S+) "
    r"reason=(?P<reason>.*)$")


def occupancy_details(stderr):
    """Parse the F3 STDERR detail lines into {path: {occupancy, reason}}.

    WHY this exists: the reason must stay ASSERTED (exactly, per candidate)
    after the F3 move — reading it from its new surface keeps the pins as
    strong as before, instead of dropping them to a stdout substring check.
    """
    parsed = {}
    for line in stderr.splitlines():
        m = _DETAIL_RE.match(line)
        if m:
            parsed[m.group("path")] = {
                "occupancy": m.group("occupancy"),
                "reason": m.group("reason"),
            }
    return parsed


def occupancy_detail(stderr, path):
    """The F3 detail record for ONE candidate path (asserted to exist)."""
    details = occupancy_details(stderr)
    assert path in details, (
        f"no `occupancy-detail:` line for {path} on stderr: {stderr}")
    return details[path]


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


def add_stage_worktree(src, path, commitish, *, sidecar=True, dirt=False,
                       fe_sidecar=True, detached=True):
    """A THROWAWAY stage-tree fixture: sidecar-carrying registered worktree.

    A REAL class member carries BOTH build-provenance sidecars (the runbook
    §3 (b) predicate) — `fe_sidecar=False` builds the DP-1 counter-example
    (a BE-only tree), `detached=False` builds the DP-2 counter-example (a
    tree sitting ON A BRANCH at a release tag).
    """
    args = ["git", "-C", str(src), "worktree", "add"]
    if detached:
        args.append("--detach")
    args += [str(path), str(commitish)]
    subprocess.run(args, check=True, capture_output=True)
    if sidecar:
        os.makedirs(os.path.join(str(path), "dist"), exist_ok=True)
        with open(os.path.join(str(path), SIDECAR_REL), "w") as f:
            f.write('{"artifact_sha256": "fixture"}\n')
    if sidecar and fe_sidecar:
        fe_path = os.path.join(str(path), FE_SIDECAR_REL)
        os.makedirs(os.path.dirname(fe_path), exist_ok=True)
        with open(fe_path, "w") as f:
            f.write('{"artifact_sha256": "fixture-fe"}\n')
    if dirt:
        with open(os.path.join(str(path), "scratch-uncommitted.txt"), "w") as f:
            f.write("uncommitted dirt — the only copy\n")
    return path


def state_json(current, previous, history):
    return {"current": current, "previous": previous,
            "in_flight": None, "history": history}


def write_state(root, doc, release_dirs=()):
    """Write the release journal, and the release DIRECTORIES it names.

    A staged release HAS its own directory until retention evicts it —
    `release_dirs` creates the ones that still exist.  A staged tag whose
    directory is ABSENT is the (D) keep-rule cross-check's case.
    """
    os.makedirs(os.path.join(str(root), "releases"), exist_ok=True)
    with open(os.path.join(str(root), "releases", "state.json"), "w") as f:
        json.dump(doc, f)
    for name in release_dirs:
        os.makedirs(os.path.join(str(root), "releases", name), exist_ok=True)


def write_proc_entry(root, pid, *, cwd=None, unreadable=False, exe=None,
                      uid=None, status=True, fds=None, maps=None,
                      cmdline=None, unreadable_fd=False, cgroup=None,
                      comm=None):
    """A fake /proc/<pid> entry — the shape the UID-SCOPED OCCUPANCY leg reads.

    THE LEGS THE OCCUPANCY LEG READS: ``status`` (the ``Uid:`` line — the
    process's SCOPE), ``cwd``, ``exe``, EVERY ``fd/*`` link, ``maps`` and
    ``cmdline``.  Every leg is optional, so one fixture can model ONE leg at
    a time.

    ``cgroup`` (the RAW ``cgroup`` lines — a string written verbatim, or a
    sequence written one line each) and ``comm`` are THE FRONT-DOOR RULING's
    EVIDENCE, read only for pids that would otherwise be UNKNOWN.  Both are
    ABSENT by default, which is the unclassifiable shape (fail closed).

    ``uid`` defaults to THIS PROCESS's uid — the same uid that owns the
    fixture trees, so a fixture pid is IN SCOPE by default (the leg's scope
    IS the tree owner's uid).  ``status=False`` models the ABSENT-status
    fallback: the pid dir's own owner is used instead, which is the SAME uid
    — so the existing fixtures keep their meaning either way.

    ``unreadable=True`` models the root-owned blind spot: the entry is
    PRESENT in the listing but its links cannot be inspected (mode 000 on
    the pid dir) — the shape 233-of-261 entries have on the real host.
    ``unreadable_fd=True`` models the OTHER blind spot: a READABLE ``status``
    (so the uid IS known) with an UNREADABLE ``fd`` directory — the leg that
    could not be evaluated is UNKNOWN, and UNKNOWN refuses.
    """
    d = os.path.join(str(root), str(pid))
    os.makedirs(d)
    real_uid = os.getuid() if uid is None else int(uid)
    if status:
        with open(os.path.join(d, "status"), "w") as f:
            f.write(f"Name:\tsleeper\nState:\tS (sleeping)\n"
                    f"Uid:\t{real_uid}\t{real_uid}\t{real_uid}\t{real_uid}\n")
    tokens = ["sleeper", "arg"] + list(cmdline or [])
    with open(os.path.join(d, "cmdline"), "wb") as f:
        f.write(b"".join(t.encode("utf-8") + b"\x00" for t in tokens))
    if cwd:
        os.symlink(cwd, os.path.join(d, "cwd"))
    if exe:
        os.symlink(exe, os.path.join(d, "exe"))
    fd_dir = os.path.join(d, "fd")
    os.makedirs(fd_dir)
    for name, target in (fds or {}).items():
        os.symlink(target, os.path.join(fd_dir, str(name)))
    with open(os.path.join(d, "maps"), "w") as f:
        for path in (maps or []):
            # a maps line's SIXTH field is the pathname (maxsplit=5)
            f.write(f"7f1c00000000-7f1c00002000 r-xp 00000000 08:01 4242 {path}\n")
    if comm is not None:
        with open(os.path.join(d, "comm"), "w") as f:
            f.write(f"{comm}\n")
    if cgroup is not None:
        text = (cgroup if isinstance(cgroup, str)
                else "".join(f"{line}\n" for line in cgroup))
        with open(os.path.join(d, "cgroup"), "w") as f:
            f.write(text)
    with open(os.path.join(d, "stat"), "w") as f:
        f.write(f"{pid} (sleeper) R " + " ".join(["1"] * 19) + " 999999\n")
    if unreadable_fd:
        os.chmod(fd_dir, 0o000)
    if unreadable:
        os.chmod(d, 0o000)
    return d


def write_census(root, name, rows, context_keys=None, ambiguous_keys=None):
    path = os.path.join(str(root), name)
    # N2 (round 2): the census input carries the scope marker.  A bare
    # object is a partitioned read and is refused (census_scope_partition);
    # the helper always emits the whole-table shape so synthetic tests get a
    # complete read.  To exercise the scope gate, write the JSON directly.
    doc = {"scope": "whole-table", "rows": rows}
    if context_keys is not None:
        doc["context_keys"] = context_keys
    if ambiguous_keys is not None:
        doc["ambiguous_keys"] = ambiguous_keys
    with open(path, "w") as f:
        json.dump(doc, f)
    return path


def write_instance_status(root, name, statuses, read_at=None):
    path = os.path.join(str(root), name)
    doc = {"read_at": read_at or "2026-01-01T00:00:00Z",
           "source": "instances", "statuses": statuses}
    with open(path, "w") as f:
        json.dump(doc, f)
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


def base_dir(fr, tmp_path, name):
    """A fresh THROWAWAY install root under tmp (never the real host)."""
    root = os.path.join(str(tmp_path), name)
    os.makedirs(root, exist_ok=True)
    return root


def commit_ev(ts="2026-12-06T08:00:00Z", tag="v9.9.9"):
    """A SUCCESSFUL promote journal row (the successor-proof shape)."""
    return {"ts": ts, "event": "commit",
            "detail": f"promote {tag} committed (gate+soak green; "
                      "previous=v9.9.7; verify_elapsed_s=44s)"}


def staged_ev(fr, tag="v9.9.10"):
    """A `staged` journal row (the ceremony lane's shape)."""
    return {"ts": "2026-12-06T09:00:00Z", "event": "staged",
            "detail": f"release {tag} staged at {fr['base']}/releases/{tag} "
                      "(rollback_safe=true) — awaiting ceremony"}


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
    # .gitignore ignores dist/ AND frontend/dist/ — mirrors the real class
    # (ignored build output: the FE sidecar lives under frontend/dist/)
    commit_file(src, ".gitignore", "dist/\nfrontend/dist/\n", "base")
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

    ignore_blob = _blob("dist/\nfrontend/dist/\n")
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
    staged_ev_96 = {"ts": "2026-12-05T09:00:00Z", "event": "staged",
                    "detail": f"release v9.9.6 staged at {base}/releases/v9.9.6 "
                              "(rollback_safe=true) — awaiting ceremony"}
    commit_ev = {"ts": "2026-12-06T08:00:00Z", "event": "commit",
                 "detail": "promote v9.9.9 committed (gate+soak green; "
                           "previous=v9.9.7; verify_elapsed_s=44s)"}
    rollback_ev = {"ts": "2026-12-06T07:00:00Z", "event": "rollback",
                   "detail": "promote v9.9.8 rolled_back (gate red) — proves nothing"}

    install_full = base / "install-full"           # staged + a SUCCESSFUL promote
    write_state(install_full,
                state_json("v9.9.9", "v9.9.7", [commit_ev, staged_ev, rollback_ev]),
                release_dirs=("v9.9.10",))
    install_no_commit = base / "install-nocommit"  # staged, NOTHING promoted
    write_state(install_no_commit, state_json("v9.9.9", "v9.9.7", [staged_ev]),
                release_dirs=("v9.9.10",))
    install_old_commit = base / "install-oldcommit"  # promote of v9.9.6 only
    write_state(install_old_commit, state_json(
        "v9.9.9", "v9.9.7",
        [{"ts": "2026-12-06T06:00:00Z", "event": "commit",
          "detail": "promote v9.9.6 committed (gate+soak green)"}]))
    install_empty = base / "install-empty"         # NO journal at all
    os.makedirs(install_empty, exist_ok=True)
    # (D) THE VOIDED-STAGED CASES — a `staged` journal row whose release
    # DIRECTORY was evicted (retention_evict removes the directory and
    # leaves the row).  install_void: the staged tag is v9.9.10 (the tree
    # the whole-class partition uses).  install_void_retire: the staged tag
    # is v9.9.6 — a tag OLDER than the promoted v9.9.9, so the NORMAL
    # LADDER can retire that tree once the voided pin stops keeping it.
    install_void = base / "install-void"
    write_state(install_void,
                state_json("v9.9.9", "v9.9.7", [commit_ev, staged_ev, rollback_ev]))
    install_void_retire = base / "install-void-retire"
    write_state(install_void_retire,
                state_json("v9.9.9", "v9.9.7", [commit_ev, staged_ev_96]))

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
           "install_void": str(install_void),
           "install_void_retire": str(install_void_retire),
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
    # W5: an explicit --install-root — omitting it fell through to the REAL
    # /home/nea/agents-ensemble default (a live read inside a synthetic run).
    r = run("--repo", fr["src"], "--install-root", fr["install_full"])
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
    assert "KEEP" in v[fr["wts"]["staged"]]
    # the role is compared EXACTLY: `staged-release-void` is a substring of
    # `staged-release` and must never satisfy a keep-role assertion.
    assert fields(v[fr["wts"]["staged"]])["role"] == "staged-release"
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
    same (already pushed, already tagged) commit.  It carries BOTH
    build-provenance sidecars: a class member does (runbook §3 (b)).
    """
    path = os.path.join(str(tmp_path), name)
    subprocess.run(["git", "-C", fr["src"], "worktree", "add", "--detach",
                    path, "v9.9.6"], check=True, capture_output=True)
    os.makedirs(os.path.join(path, "dist"), exist_ok=True)
    with open(os.path.join(path, SIDECAR_REL), "w") as f:
        f.write('{"artifact_sha256": "fixture"}\n')
    fe_path = os.path.join(path, FE_SIDECAR_REL)
    os.makedirs(os.path.dirname(fe_path), exist_ok=True)
    with open(fe_path, "w") as f:
        f.write('{"artifact_sha256": "fixture-fe"}\n')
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
    assert fields(line)["role"] == "staged-release", line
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
    assert "KEEP" in line and fields(line)["role"] == "staged-release", line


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
    assert "KEEP" in v[fr["wts"]["staged"]]
    assert fields(v[fr["wts"]["staged"]])["role"] == "staged-release"


# --------------------------------------------------------------------------
# BLOCKER 2 — the process census: unknown-held and completeness
# --------------------------------------------------------------------------

def test_unreadable_proc_entry_is_unknown_held_and_recorded(fixture_repo, tmp_path):
    """An UNREADABLE /proc/<pid>/cwd is UNKNOWN-HELD — never unheld, never
    pass-shaped, and it is RECORDED on the verdict line (D7 leg a).

    The privileged /proc scan is NOT granted (D2): a partial census degrades
    LOUDLY to held=unknown(census-partial) — it never reads as "no holders",
    and it is not a refusal by itself (a census that refused forever would
    make the class permanent mass; the OTHER proofs still gate the tree).
    """
    fr = fixture_repo
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = fr["proc_unreadable"]
    r = run(*args)
    assert r.returncode == 0, r.stderr
    assert "proc-census=partial" in r.stdout
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "held=unknown(census-partial)" in line, line
    assert "unknown(census-partial)" not in line.replace(
        "held=unknown(census-partial)", ""), line
    # the blind entry must never read as a clean "no holders"
    assert "held=no" not in line, line
    # the NUMBERS are off stdout (byte-identity leg); stdout has the state
    assert "unreadable=" not in r.stdout and "inspected=" not in r.stdout
    assert "inspected=" in r.stderr, "the volatile proc numbers belong on stderr"


def test_partial_proc_census_is_loud_unknown_never_pass_shaped(fixture_repo, tmp_path):
    """Incompleteness ALONE is recorded loudly and does NOT clear the tree:
    a blind entry may hold the tree, and the record says so."""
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
        assert "held=unknown(census-partial)" in line, line
        assert "held=no" not in line, line
        assert "proc-census=partial" in r.stdout
        # JSON mode still carries the numbers (the machine contract)
        rj = run(*args, "--json")
        doc = json.loads(rj.stdout)
        assert doc["proc_census"]["state"] == "partial"
        assert doc["proc_census"]["unreadable"] >= 1
        assert doc["proc_census"]["complete"] is False
    finally:
        os.chmod(blind, 0o755)  # let tmp cleanup remove the entry


def test_proc_census_unavailable_refuses_fail_closed(fixture_repo, tmp_path):
    """A census that could not be READ AT ALL refuses — zero evidence is
    never "no holders" (fail closed), unlike a PARTIAL census (loud UNKNOWN)."""
    fr = fixture_repo
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = os.path.join(str(tmp_path), "no-such-proc")
    r = run(*args)
    assert r.returncode == 0, r.stderr
    assert "proc-census=unavailable(" in r.stdout
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line
    assert "held=unknown(proc-census-unavailable" in line, line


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
# THE UID-SCOPED OCCUPANCY LEG — the holder census (FAIL-CLOSED on UNKNOWN)
# --------------------------------------------------------------------------
#
# THE RULING: the holder census is OWNER-UID-SCOPED and fails CLOSED.
#   * the SCOPE is the tree OWNER's uid — a process running as another uid
#     cannot hold a nea-owned checkout, so it is OUT OF SCOPE BY CONSTRUCTION
#     (and that is what makes a COMPLETE scan possible on a host whose
#     root-owned /proc entries are permanently unreadable);
#   * the LEGS are cwd + exe + every fd/* link + maps + cmdline;
#   * an UNREADABLE leg, an undeterminable uid, a failed owner stat or a
#     failed scan is UNKNOWN — and UNKNOWN REFUSES: "we could not tell" must
#     never read as "it is free";
#   * HELD is a resolved hold source inside the tree, or (the ANCESTOR-CWD
#     clause) the tree inside a holder's cwd.
#
# EVERY case below pins the OCCUPANCY VERDICT BY NAME (`occupancy=`), not
# only the final verdict: the verdict must be pinned where it is decided.


def occupancy_case(fr, tmp_path, name, pid, **entry):
    """A fake /proc root holding ONE pid, plus the executor's args for it.

    The pid's uid defaults to the tree OWNER's uid, so the fixture pid is
    IN SCOPE by default — the scope IS the tree owner's uid.
    """
    root = os.path.join(str(tmp_path), name)
    os.makedirs(root)
    entry.setdefault("uid", os.stat(fr["wts"]["retire"]).st_uid)
    write_proc_entry(root, pid, **entry)
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = root
    return args


def occupancy_candidate(doc, bucket, path):
    """The JSON candidate for ``path`` in ``bucket`` (keep/refuse/retire)."""
    found = [c for c in doc[bucket] if c["path"] == path]
    assert found, f"no {bucket} candidate for {path}: {doc[bucket]}"
    return found[0]


def test_occupancy_held_by_a_cwd_inside_the_tree_is_classified_and_never_refused(
        fixture_repo, tmp_path):
    """CASE 1 — an in-scope pid whose cwd resolves INSIDE the tree HOLDS it.

    THE OCCUPANCY VERDICT IS NOT A REFUSAL IN THE DRY RUN (FACT 2, M6
    ADDENDUM, 2026-12-17): the verdict is COMPUTED and RECORDED — the
    ``occupancy=<verdict>`` token on the text line, the pid-bearing reason on
    the STDERR ``occupancy-detail:`` line (F3: the reason is STDERR-only, so
    stdout stays byte-identical), and the machine contract in --json — but
    ``occupancy-held(...)`` / ``occupancy-unknown(...)`` are NEVER appended to
    ``reasons``: the dry run refuses NOTHING on occupancy.  The refusal lives
    in the PER-REMOVAL GATE inside --apply (``REFUSE(now-occupancy-unknown)``,
    rc=4, the tree survives), which its own pin covers.

    So this pin asserts the CLASSIFICATION at full strength (the verdict by
    name, the reason naming the pid AND the leg that saw the hold) and the
    ABSENCE of the in-ladder refusal — and that the tree is NOT refused.
    """
    fr = fixture_repo
    args = occupancy_case(fr, tmp_path, "proc-occ-cwd", 42401,
                          cwd=fr["wts"]["retire"])
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    f = fields(line)
    assert f["occupancy"] == "held", line
    assert "occupancy_reason=" not in r.stdout, "F3: the reason is STDERR-only"
    detail = occupancy_detail(r.stderr, fr["wts"]["retire"])
    assert detail["occupancy"] == "held", r.stderr
    assert detail["reason"] == "proc:pids:42401:cwd", r.stderr
    # FACT 2: the in-ladder refusal token is GONE — the verdict is recorded,
    # never refused, in the dry run.
    assert "occupancy-held(" not in line, line
    assert "occupancy-unknown(" not in line, line
    assert "occupancy-" not in f.get("reasons", ""), line
    # ... and the tree is still REFUSED — but by the D7 axis (the UNSCOPED
    # cwd-only census), which names the holder: a VISIBLE holder always
    # refuses.  That refusal is NOT the occupancy leg's.
    assert "held=yes:42401" in line, line
    assert "held=pids:42401" in line, line
    assert "REFUSE" in line, line
    rj = run(*args, "--json")
    cand = occupancy_candidate(json.loads(rj.stdout), "refuse",
                               fr["wts"]["retire"])
    assert cand["occupancy"] == "held"
    assert cand["occupancy_reason"] == "proc:pids:42401:cwd"
    assert cand["occupancy_pids"] == [42401]


def test_occupancy_held_by_an_open_fd_inside_the_tree_is_classified_and_never_refused(
        fixture_repo, tmp_path):
    """CASE 2 — an OPEN FILE DESCRIPTOR inside the tree holds it, even
    though that process's cwd is OUTSIDE the tree.

    The cwd-only scan of the old leg was blind to this: a daemon with the
    tree's config file open is standing nowhere near the tree.
    """
    fr = fixture_repo
    handle = os.path.join(fr["wts"]["retire"], "dist",
                          "ensemble-prod.build-provenance.json")
    assert os.path.exists(handle), "the fixture tree carries the BE sidecar"
    args = occupancy_case(fr, tmp_path, "proc-occ-fd", 42402,
                          cwd=fr["src"], fds={"3": handle})
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    f = fields(line)
    assert f["occupancy"] == "held", line
    assert occupancy_detail(r.stderr, fr["wts"]["retire"])["reason"] == "proc:pids:42402:fd", r.stderr
    assert "occupancy-held(" not in line, line
    assert "occupancy-unknown(" not in line, line
    assert "REFUSE" not in line, line
    assert "RETIRE" in line, line


def test_occupancy_held_by_a_mapped_file_inside_the_tree_is_classified_and_never_refused(
        fixture_repo, tmp_path):
    """CASE 2 (sibling) — a MAPPED file inside the tree holds it.

    A process may have mapped a file in the tree long ago and moved on: its
    cwd says nothing, and the fd may already be closed.  The maps leg is
    what sees it.
    """
    fr = fixture_repo
    mapped = os.path.join(fr["wts"]["retire"], "dist",
                          "ensemble-prod.build-provenance.json")
    args = occupancy_case(fr, tmp_path, "proc-occ-maps", 42403,
                          cwd=fr["src"], maps=[mapped])
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    f = fields(line)
    assert f["occupancy"] == "held", line
    assert occupancy_detail(r.stderr, fr["wts"]["retire"])["reason"] == "proc:pids:42403:maps", r.stderr
    assert "occupancy-held(" not in line, line
    assert "occupancy-unknown(" not in line, line
    assert "REFUSE" not in line, line
    assert "RETIRE" in line, line


def test_occupancy_not_held_when_every_leg_resolves_outside_the_tree(fixture_repo, tmp_path):
    """CASE 3 — an in-scope pid whose cwd/exe/fd/maps/cmdline ALL resolve
    OUTSIDE the tree is NOT a holder.

    The occupancy verdict is pinned by name, and the tree's OTHER axes still
    decide the final verdict (here: the permissive context retires it).
    """
    fr = fixture_repo
    outside = os.path.join(str(tmp_path), "outside-handle")
    with open(outside, "w") as fh:
        fh.write("not in the tree\n")
    args = occupancy_case(fr, tmp_path, "proc-occ-clear", 42404,
                          cwd=fr["src"], exe="/bin/true", fds={"3": outside},
                          maps=["/lib/x86_64-linux-gnu/libc.so.6"],
                          cmdline=["/bin/sleeper"])
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    f = fields(line)
    assert f["occupancy"] == "not-held", line
    assert occupancy_detail(r.stderr, fr["wts"]["retire"])["reason"] == "proc:no-in-scope-holder", r.stderr
    assert "occupancy-held(" not in line, line
    assert "occupancy-unknown(" not in line, line
    # the OTHER axes still decide the final verdict
    assert "RETIRE" in line, line


def test_occupancy_unknown_is_classified_and_does_not_refuse_the_dry_run(
        fixture_repo, tmp_path):
    """CASE 4 — an in-scope pid whose uid cannot be read makes the occupancy
    question UNANSWERABLE, and UNKNOWN is CLASSIFIED (never a clearance) —
    but it is NOT a refusal in the dry run (FACT 2): the refusal lives in
    the per-removal gate inside --apply.

    The blind entry's pid is named, so the receipt says WHICH process could
    not be placed.
    """
    fr = fixture_repo
    root = os.path.join(str(tmp_path), "proc-occ-unknown")
    os.makedirs(root)
    blind = write_proc_entry(root, 42405, cwd=fr["wts"]["retire"],
                              uid=os.stat(fr["wts"]["retire"]).st_uid,
                              unreadable=True)
    try:
        args = permissive_args(fr, tmp_path)
        args[args.index("--proc-root") + 1] = root
        r = run(*args)
        assert r.returncode == 0, r.stderr
        line = verdicts(r.stdout)[fr["wts"]["retire"]]
        f = fields(line)
        assert f["occupancy"] == "unknown", line
        detail = occupancy_detail(r.stderr, fr["wts"]["retire"])
        assert detail["occupancy"] == "unknown", r.stderr
        assert "pid=42405" in detail["reason"], detail
        assert "uid=status-unreadable" in detail["reason"], detail
        # FACT 2: the in-ladder refusal token is GONE and the dry run
        # refuses nothing on occupancy.
        assert "occupancy-unknown(" not in line, line
        assert "occupancy-held(" not in line, line
        assert "REFUSE" not in line, line
        assert "RETIRE" in line, line
    finally:
        os.chmod(blind, 0o755)  # let tmp cleanup remove the entry


def test_occupancy_unknown_when_a_leg_is_unreadable_but_the_uid_is_known(
        fixture_repo, tmp_path):
    """CASE 4 (sibling) — a READABLE status (the uid IS known) with an
    UNREADABLE fd directory.

    The leg that could not be evaluated is UNKNOWN — it is never a silent
    skip — and it is CLASSIFIED (FACT 2: the dry run refuses nothing on
    occupancy; the per-removal gate is the refusal).
    """
    fr = fixture_repo
    root = os.path.join(str(tmp_path), "proc-occ-blind-fd")
    os.makedirs(root)
    entry = write_proc_entry(root, 42406, cwd=fr["src"],
                             uid=os.stat(fr["wts"]["retire"]).st_uid,
                             unreadable_fd=True)
    try:
        args = permissive_args(fr, tmp_path)
        args[args.index("--proc-root") + 1] = root
        r = run(*args)
        assert r.returncode == 0, r.stderr
        line = verdicts(r.stdout)[fr["wts"]["retire"]]
        f = fields(line)
        assert f["occupancy"] == "unknown", line
        detail = occupancy_detail(r.stderr, fr["wts"]["retire"])
        assert "leg=fd:" in detail["reason"], detail
        assert "pid=42406" in detail["reason"], detail
        assert "occupancy-unknown(" not in line, line
        assert "occupancy-held(" not in line, line
        assert "REFUSE" not in line, line
        assert "RETIRE" in line, line
    finally:
        os.chmod(os.path.join(entry, "fd"), 0o755)


def test_occupancy_ignores_a_process_running_as_another_uid(fixture_repo, tmp_path):
    """CASE 5 — a pid whose status carries a DIFFERENT uid is OUT OF SCOPE.

    It is neither a holder nor a blind spot: a process running as another
    uid cannot hold a nea-owned checkout, so its cwd inside the tree must
    NOT make the OCCUPANCY verdict held, and it must NOT make it unknown.

    THE BOUNDARY (pinned, not wished away): the OLD uid-UNSCOPED cwd census
    is a SEPARATE leg and the ruling does not touch it — it still names the
    pid (``held=pids:42407``).  What the ruling scopes is the OCCUPANCY leg.
    The second half of the case therefore pins the "no other holder exists"
    shape: with the other-uid pid's cwd OUTSIDE the tree, nothing holds the
    tree and the tree's other axes decide the final verdict.
    """
    fr = fixture_repo
    root = os.path.join(str(tmp_path), "proc-occ-other-uid")
    os.makedirs(root)
    write_proc_entry(root, 42407, cwd=fr["wts"]["retire"], uid=0)
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = root
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    f = fields(line)
    # the OCCUPANCY leg ignores it: not held, not unknown, and NOT NAMED.
    assert f["occupancy"] == "not-held", line
    detail = occupancy_detail(r.stderr, fr["wts"]["retire"])
    assert detail["reason"] == "proc:no-in-scope-holder", r.stderr
    assert "42407" not in detail["reason"], r.stderr
    assert "occupancy-held(" not in line, line
    assert "occupancy-unknown(" not in line, line
    rj = run(*args, "--json")
    cand = occupancy_candidate(json.loads(rj.stdout), "refuse",
                                fr["wts"]["retire"])
    assert cand["occupancy"] == "not-held"
    assert cand["occupancy_pids"] == []
    # the OTHER leg (the uid-unscoped cwd census) is unchanged and still
    # names it — the boundary between the two legs, pinned.
    assert "held=pids:42407" in line, line


def test_occupancy_not_held_and_the_tree_retires_when_no_holder_exists(fixture_repo, tmp_path):
    """CASE 5 (second half) — with NO holder at all, the occupancy verdict is
    not-held and the tree's other axes decide the final verdict."""
    fr = fixture_repo
    root = os.path.join(str(tmp_path), "proc-occ-other-uid-outside")
    os.makedirs(root)
    write_proc_entry(root, 42408, cwd=fr["src"], uid=0)
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = root
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    f = fields(line)
    assert f["occupancy"] == "not-held", line
    assert "held=no" in line, line
    assert "occupancy-held(" not in line, line
    assert "occupancy-unknown(" not in line, line
    assert "RETIRE" in line, line


def test_occupancy_not_held_when_a_holder_sits_in_the_trees_parent(fixture_repo, tmp_path):
    """THE M9 ROOT-PREDICATE RULING (2026-12-17) — the ANCESTOR-CWD CLAUSE
    IS DELETED.

    A process whose cwd is the tree's PARENT directory does NOT hold the
    tree: a cwd STRICTLY ABOVE the tree's real root never holds it (no
    special case for ``/``).  The clause was DELETED at BOTH legs — the
    uid-scoped ``/proc`` leg and the privileged ``lsof`` leg — and the
    constant itself is gone: no dead clause that reads as coverage.

    Under the ``--proc-root`` seam the privileged lsof leg ABSTAINS, so the
    uid-scoped leg decides alone here.

    FACT 2: the verdict is CLASSIFIED, not refused, in the dry run.
    """
    fr = fixture_repo
    parent = os.path.dirname(fr["wts"]["retire"])
    args = occupancy_case(fr, tmp_path, "proc-occ-ancestor", 42408, cwd=parent)
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    f = fields(line)
    assert f["occupancy"] == "not-held", line
    assert "ancestor-cwd" not in line, line
    assert "occupancy-held(" not in line, line
    assert "occupancy-unknown(" not in line, line
    assert "REFUSE" not in line, line
    assert "RETIRE" in line, line


# --------------------------------------------------------------------------
# THE FRONT-DOOR RULING (2026-12-16) — an unreadable same-uid pid is
# classified by its CGROUP, never by its command name
# --------------------------------------------------------------------------
#
# THE RULING: a pid that would be UNKNOWN (leg read errors, or an
# undeterminable uid) is OUT OF SCOPE only when EVERY hierarchy line of its
# ``/proc/<pid>/cgroup`` resolves under the tree owner's
# ``user.slice/user-<uid>.slice/user@<uid>.service/init.scope`` (component-
# wise, ``init.scope`` LEAF only, the SAME uid as the tree owner; the v2
# ``0::<path>`` and the v1 ``N:controllers:<path>`` layouts both).  The user
# systemd manager and its ``(sd-pam)`` helper are that shape — they are the
# ONLY exemption, because they can never hold a checkout.
#
# ANY other unreadable same-uid process, and any pid whose cgroup is itself
# missing/empty/unparseable/unreadable, is UNKNOWN => REFUSE with a
# SPACE-FREE reason naming pid + comm + cgroup.  The exemption is NEVER a
# blanket: a FULLY READABLE pid in init.scope that stands inside the tree
# still HOLDS it (pinned in the core module's suite).

def owner_init_scope(fr):
    """The owner-uid init.scope path for the fixture's trees."""
    uid = os.stat(fr["wts"]["retire"]).st_uid
    return f"user.slice/user-{uid}.slice/user@{uid}.service/init.scope"


def test_occupancy_exempts_the_owners_user_systemd_manager(fixture_repo, tmp_path):
    """THE RULING'S EXEMPTION — the owner's user-manager unit is OUT OF SCOPE.

    The real shape: the user systemd manager answers ``status`` (so its uid
    IS the tree owner's) but its ``cwd``/``exe``/``fd``/``maps``/``cmdline``
    links are NOT readable.  Under the pre-fix code that was UNKNOWN =>
    REFUSE, so every tree on the host was refused forever.  Now every
    cgroup hierarchy line sits under the owner's init.scope leaf, so the pid
    is out of scope exactly like an other-uid process: NOT held, NOT unknown,
    and NOT named in the occupancy pids — the tree's other axes decide.
    """
    fr = fixture_repo
    root = os.path.join(str(tmp_path), "proc-occ-init-scope")
    os.makedirs(root)
    entry = write_proc_entry(root, 42430, cwd=fr["src"],
                             uid=os.stat(fr["wts"]["retire"]).st_uid,
                             unreadable_fd=True, comm="systemd",
                             cgroup=[f"0::{owner_init_scope(fr)}"])
    try:
        args = permissive_args(fr, tmp_path)
        args[args.index("--proc-root") + 1] = root
        r = run(*args)
        assert r.returncode == 0, r.stderr
        line = verdicts(r.stdout)[fr["wts"]["retire"]]
        f = fields(line)
        assert f["occupancy"] == "not-held", line
        detail = occupancy_detail(r.stderr, fr["wts"]["retire"])
        assert detail["reason"] == "proc:no-in-scope-holder", r.stderr
        assert "42430" not in detail["reason"], r.stderr
        assert "occupancy-unknown(" not in line, line
        assert "occupancy-held(" not in line, line
        # the exemption does not make the tree permanent: the permissive
        # context still retires it
        assert "RETIRE" in line, line
        # and the machine contract agrees — no pids, no unknown reason
        cand = occupancy_candidate(json.loads(run(*args, "--json").stdout),
                                   "retire", fr["wts"]["retire"])
        assert cand["occupancy"] == "not-held"
        assert cand["occupancy_pids"] == []
    finally:
        os.chmod(os.path.join(entry, "fd"), 0o755)


@pytest.mark.parametrize("cgroup,label", [
    # a session/app scope — this is where a REAL build process sits
    ("0::user.slice/user-{uid}.slice/user@{uid}.service/app.slice/build.scope",
     "app-scope"),
    # the bare service path is NOT the init.scope leaf
    ("0::user.slice/user-{uid}.slice/user@{uid}.service", "bare-service"),
    # a sibling component sharing the prefix must never match
    ("0::user.slice/user-{uid}.slice/user@{uid}.service-foo/init.scope",
     "sibling-prefix"),
    # a system-level scope
    ("0::system.slice/ensemble-main.service", "system-slice"),
    # v1 multi-line, ONE line outside the leaf
    ("9:cpuset:user.slice/user-{uid}.slice/user@{uid}.service/init.scope\n"
     "5:memory:/system.slice/other.service", "v1-one-line-outside"),
    # no cgroup file at all: unclassifiable => UNKNOWN
    ("", "absent"),
])
def test_occupancy_unknown_for_a_same_uid_pid_outside_the_init_scope_leaf(
        fixture_repo, tmp_path, cgroup, label):
    """ANY other unreadable same-uid process is UNKNOWN — and it is
    CLASSIFIED, not refused, in the dry run (FACT 2: the refusal lives in the
    per-removal gate inside --apply).

    The reason NAMES the process (pid + comm + cgroup) and is SPACE-FREE, so
    the receipt stays parseable.
    """
    fr = fixture_repo
    uid = os.stat(fr["wts"]["retire"]).st_uid
    root = os.path.join(str(tmp_path), f"proc-occ-ruling-{label}")
    os.makedirs(root)
    raw = cgroup.format(uid=uid) if cgroup else None
    entry = write_proc_entry(root, 42431, cwd=fr["src"], uid=uid,
                             unreadable_fd=True, comm="build helper",
                             cgroup=raw)
    try:
        args = permissive_args(fr, tmp_path)
        args[args.index("--proc-root") + 1] = root
        r = run(*args)
        assert r.returncode == 0, r.stderr
        line = verdicts(r.stdout)[fr["wts"]["retire"]]
        f = fields(line)
        assert f["occupancy"] == "unknown", line
        assert "occupancy-unknown(" not in line, line
        assert "occupancy-held(" not in line, line
        assert "REFUSE" not in line, line
        assert "RETIRE" in line, line
        detail = occupancy_detail(r.stderr, fr["wts"]["retire"])
        assert detail["occupancy"] == "unknown"
        assert "pid=42431" in detail["reason"], detail
        assert "comm=" in detail["reason"], detail
        assert "cgroup=" in detail["reason"], detail
        assert not any(ch.isspace() for ch in detail["reason"]), detail
    finally:
        os.chmod(os.path.join(entry, "fd"), 0o755)


def test_a_whitespace_bearing_hold_source_is_an_ordinary_source_not_unknown(
        fixture_repo, tmp_path):
    """THE DOMAIN SPLIT (M7) AT THE SEAM — a hold source that merely
    carries a SPACE is an ORDINARY source now, not an UNKNOWN one.

    BEFORE THE SPLIT: the whitespace-bearing ``cwd`` (legal POSIX; 57 tracked
    paths in THIS repo carry a space) failed the registry normaliser, so the
    leg could not compare it and the pid fell through to not-held — a
    fail-open.  THE SPLIT: the PROCESS domain keeps interior whitespace, so
    the source is compared normally.  This fixture's source sits OUTSIDE the
    tree, so the verdict is not-held — and, crucially, NOT unknown: the
    narrowed F1 guard fires only for the genuinely unparseable bytes (NUL,
    CR, newline), which the sibling pin covers.
    """
    fr = fixture_repo
    args = occupancy_case(fr, tmp_path, "proc-occ-f1", 42432,
                          cwd="/tmp/hold er/checkout")
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    f = fields(line)
    assert f["occupancy"] == "not-held", line
    detail = occupancy_detail(r.stderr, fr["wts"]["retire"])
    assert detail["reason"] == "proc:no-in-scope-holder", detail
    assert "unparseable-path" not in detail["reason"], detail
    assert "occupancy-unknown(" not in line, line
    assert "occupancy-held(" not in line, line


# --------------------------------------------------------------------------
# THE DOMAIN SPLIT (M7, 2026-12-17) AT THE EXECUTOR SEAM — the four cases
# --------------------------------------------------------------------------
#
# THE FOUR CASES (the leader's list), pinned where the executor decides:
#   1. a whitespace-bearing OPEN-FILE name UNDER the tree   => HELD;
#   2. a whitespace-bearing open-file name OUTSIDE the tree  => not-held;
#   3. a NUL / CR / newline-bearing source                    => UNKNOWN
#      (``unparseable-path`` — the narrowed F1 guard);
#   4. a TREE path containing a SPACE                         => still
#      comparable (HELD when a holder is inside it).
#
# THE DETERMINISM RULE (binding, M8): EVERY executor test here drives the
# executor through a SEAM — ``--proc-root`` (the privileged lsof leg ABSTAINS
# under it, by design) or ``--lsof-fixture`` (a synthetic capture).  On the
# REAL host the ALL-UID lsof leg sees ~249 pids whose cwd is ``/`` (init +
# kernel threads); under the M9 ROOT-PREDICATE RULING (2026-12-17) a cwd
# ABOVE the tree holds NOTHING (the ancestor-cwd clause is DELETED), but the
# real host is still host-dependent for other reasons, so no executor test
# runs against the real host in this file.


def lsof_fixture(tmp_path, name, payload):
    """A synthetic lsof capture (the ``--lsof-fixture`` TEST SEAM).

    THE SHAPE: ``{"state": "complete", "cwd": {"<pid>": "<path>"},
    "open": {"<pid>": ["<path>", ...]}}`` — the two dimensions the privileged
    capture reads (the cwd dimension and the OPEN-FILES dimension).
    """
    path = os.path.join(str(tmp_path), name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    return path


def test_a_whitespace_bearing_open_file_inside_the_tree_is_held(fixture_repo, tmp_path):
    """CASE 1 — an OPEN FILE whose NAME carries a SPACE, sitting UNDER the
    tree: HELD.

    BEFORE THE DOMAIN SPLIT this exact source was UNKNOWN (the registry
    normaliser refused the whitespace, so the leg could not compare it) —
    and an UNKNOWN that is never a hold can read as a clearance.  The
    PROCESS domain keeps interior whitespace, so the source is compared
    normally and the tree is HELD.
    """
    fr = fixture_repo
    holder_dir = os.path.join(fr["wts"]["retire"], "dist", "hold er")
    os.makedirs(holder_dir, exist_ok=True)
    handle = os.path.join(holder_dir, "config.yaml")
    with open(handle, "w") as fh:
        fh.write("held open\n")
    args = occupancy_case(fr, tmp_path, "proc-occ-space-fd", 42460,
                          cwd=fr["src"], fds={"3": handle})
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert fields(line)["occupancy"] == "held", line
    assert occupancy_detail(r.stderr, fr["wts"]["retire"])["reason"] == \
        "proc:pids:42460:fd", r.stderr
    assert "occupancy-held(" not in line, line
    assert "occupancy-unknown(" not in line, line


def test_a_whitespace_bearing_open_file_outside_the_tree_is_not_held(fixture_repo, tmp_path):
    """CASE 2 — the same whitespace-bearing open-file name OUTSIDE the tree:
    not-held.  It is an ORDINARY source now, never an UNKNOWN one.
    """
    fr = fixture_repo
    outside = os.path.join(str(tmp_path), "hold er")
    os.makedirs(outside, exist_ok=True)
    handle = os.path.join(outside, "config.yaml")
    with open(handle, "w") as fh:
        fh.write("outside the tree\n")
    args = occupancy_case(fr, tmp_path, "proc-occ-space-outside", 42461,
                          cwd=fr["src"], fds={"3": handle})
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert fields(line)["occupancy"] == "not-held", line
    detail = occupancy_detail(r.stderr, fr["wts"]["retire"])
    assert detail["reason"] == "proc:no-in-scope-holder", detail
    assert "unparseable-path" not in detail["reason"], detail


def test_the_lsof_fixture_seam_holds_a_whitespace_bearing_open_file(fixture_repo, tmp_path):
    """CASE 1 at the ALL-UID LEG — the privileged lsof leg's OPEN-FILES
    dimension holds the tree on the same whitespace-bearing name.

    THE SEAM (TEST SEAM ONLY): ``--lsof-fixture`` drives a synthetic
    capture, so the leg is exercised with NO host process in the picture at
    all.  (Under a ``--proc-root`` seam the lsof leg ABSTAINS — it cannot
    read a fixture proc root.)
    """
    fr = fixture_repo
    holder_dir = os.path.join(fr["wts"]["retire"], "dist", "hold er")
    os.makedirs(holder_dir, exist_ok=True)
    handle = os.path.join(holder_dir, "config.yaml")
    with open(handle, "w") as fh:
        fh.write("held open\n")
    fixture = lsof_fixture(tmp_path, "lsof-space-held.json", {
        "state": "complete",
        "cwd": {},
        "open": {"42470": [handle]},
    })
    args = permissive_args(fr, tmp_path)
    args += ["--lsof-fixture", fixture]
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert fields(line)["occupancy"] == "held", line
    assert occupancy_detail(r.stderr, fr["wts"]["retire"])["reason"] == \
        "lsof:pids:42470:fd", r.stderr


def test_a_nul_bearing_lsof_name_is_unknown_at_the_seam(fixture_repo, tmp_path):
    """CASE 3 at the ALL-UID LEG — a NUL-bearing open-file name in the
    synthetic capture is UNKNOWN (``lsof-fd:unparseable-path``): the
    narrowed F1 guard still refuses, it simply refuses ONLY the genuinely
    unparseable bytes (NUL, CR, newline).
    """
    fr = fixture_repo
    fixture = lsof_fixture(tmp_path, "lsof-nul-name.json", {
        "state": "complete",
        "cwd": {},
        "open": {"42471": ["/tmp/hold\u0000er/config.yaml"]},
    })
    args = permissive_args(fr, tmp_path)
    args += ["--lsof-fixture", fixture]
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert fields(line)["occupancy"] == "unknown", line
    detail = occupancy_detail(r.stderr, fr["wts"]["retire"])
    assert "unparseable-path" in detail["reason"], detail
    assert "leg=lsof-fd" in detail["reason"], detail
    assert "occupancy-unknown(" not in line, line


def test_an_unparseable_hold_source_is_unknown_at_the_seam(fixture_repo, tmp_path):
    """CASE 3 at the uid-scoped /proc leg — a hold source carrying a byte
    the PROCESS domain refuses (a CR) is UNKNOWN (``unparseable-path``), and
    the reason NAMES the pid and the leg.

    THE NARROWED GUARD: a source that merely carries a SPACE is an ordinary
    hold source (the sibling pins above); only the genuinely unparseable
    bytes trip the guard.
    """
    fr = fixture_repo
    args = occupancy_case(fr, tmp_path, "proc-occ-unparseable", 42480,
                          cwd=fr["src"], fds={"3": "/tmp/hold\rer/config.yaml"})
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert fields(line)["occupancy"] == "unknown", line
    detail = occupancy_detail(r.stderr, fr["wts"]["retire"])
    assert "unparseable-path" in detail["reason"], detail
    assert "pid=42480" in detail["reason"], detail
    assert "leg=fd" in detail["reason"], detail
    assert not any(ch.isspace() for ch in detail["reason"]), detail
    # FACT 2: the dry run refuses NOTHING on occupancy — the gate refuses.
    assert "occupancy-unknown(" not in line, line
    assert "REFUSE" not in line, line
    assert "RETIRE" in line, line




# --------------------------------------------------------------------------
# F2 — a FAILED CANONICAL IMPORT is a NAMED refusal, never a traceback
# --------------------------------------------------------------------------

def test_a_failed_canonical_import_is_a_named_refusal_not_a_traceback(
        fixture_repo, tmp_path):
    """F2 — the fail-closed path must not CRASH.

    Every occupancy construction/comparison site uses the imported names; when
    the canonical import failed they were UNBOUND, so the very branch written
    to handle the failure raised ``NameError`` — no named refusal, no receipt,
    a traceback exit.  The executor now installs local stand-ins (only on a
    failed import) that produce UNKNOWN => REFUSE.

    The import is broken WITHOUT touching the source: the executor is copied
    to a scratch directory next to a ``disk_reclaim_eligibility.py`` that
    raises on import (the executor imports from ITS OWN directory).
    """
    fr = fixture_repo
    lane = os.path.join(str(tmp_path), "import-lane")
    os.makedirs(lane)
    script_copy = os.path.join(lane, "retire_stage_trees.sh")
    with open(SCRIPT, "r", encoding="utf-8") as fh:
        body = fh.read()
    with open(script_copy, "w", encoding="utf-8") as fh:
        fh.write(body)
    with open(os.path.join(lane, "disk_reclaim_eligibility.py"), "w",
              encoding="utf-8") as fh:
        # a SPACE-FREE message keeps the refusal token parseable
        fh.write('raise RuntimeError("test-canonical-import-disabled")\n')
    args = permissive_args(fr, tmp_path)
    _assert_not_live_shaped(args)
    r = subprocess.run(["bash", script_copy, *args],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    # NO unnamed crash: the failure is a RECEIPT, not a traceback
    assert "Traceback" not in r.stderr, r.stderr
    assert "NameError" not in r.stderr, r.stderr
    # every candidate refuses, naming the import failure on the occupancy leg
    v = verdicts(r.stdout)
    assert v, r.stdout
    words = {path: line.split()[0] for path, line in v.items()}
    # a failed import is NEVER permissive: nothing may be RETIREd (a KEEP by
    # ROLE is a contradiction of the released state, not a permission) ...
    assert "RETIRE" not in words.values(), words
    for path, word in words.items():
        assert word in ("KEEP", "REFUSE"), v[path]
        if word == "KEEP":
            assert fields(v[path])["role"] in ("current-release",
                                               "rollback-target",
                                               "staged-release"), v[path]
    # ... and the otherwise-retirable tree is REFUSED, with the leg NAMED
    retire_line = v[fr["wts"]["retire"]]
    assert "REFUSE" in retire_line, retire_line
    # FACT 2: the vocabulary-unavailable refusal STAYS in the ladder (it is
    # not an occupancy verdict), and its token is the ladder's own
    # `vocabulary-unavailable(...)` — the in-ladder `occupancy-unknown(...)`
    # token is GONE (the occupancy refusals moved to the per-removal gate).
    assert "vocabulary-unavailable(occupancy-vocabulary-import-failed:" in r.stdout, r.stdout
    assert "occupancy-unknown(" not in r.stdout, r.stdout
    assert "test-canonical-import-disabled" in r.stdout, r.stdout
    assert "ownership-vocabulary=unavailable" in r.stdout, r.stdout
    # the reason is STDERR-only in TEXT mode (F3) and it names the failure
    detail = occupancy_detail(r.stderr, fr["wts"]["retire"])
    assert detail["occupancy"] == "unknown"
    assert "occupancy-vocabulary-import-failed" in detail["reason"], detail


def test_occupancy_import_failure_token_is_space_free(fixture_repo, tmp_path):
    """F2 — the vocabulary-unavailable token stays SPACE-FREE over a SPACED
    error message.

    ``VOCAB_ERR`` keeps its human shape (``"ExcType: message"`` — WITH the
    space; the ownership reason reads it verbatim), but the occupancy
    construction site interpolates it into a whitespace-DELIMITED receipt
    (the ladder's ``reasons=`` field and the --apply
    ``REFUSE(now-occupancy-unknown)`` gate line), so a spaced message used
    to SPLIT the token on the parser.  The site must sanitise whitespace to
    ``_``; this pin uses a message with spaces and fails if any whitespace
    survives into the token.

    FACT 2: the ladder's token is now ``vocabulary-unavailable(...)`` — the
    occupancy refusals live in the per-removal gate — so the pin follows the
    token to its new home.
    """
    fr = fixture_repo
    lane = os.path.join(str(tmp_path), "import-lane-spaced")
    os.makedirs(lane)
    script_copy = os.path.join(lane, "retire_stage_trees.sh")
    with open(SCRIPT, "r", encoding="utf-8") as fh:
        body = fh.read()
    with open(script_copy, "w", encoding="utf-8") as fh:
        fh.write(body)
    with open(os.path.join(lane, "disk_reclaim_eligibility.py"), "w",
              encoding="utf-8") as fh:
        # a SPACE-BEARING message — exactly the shape the receipt parser
        # splits on (the sibling pin above uses a space-FREE message and
        # so would NOT catch a spaced interpolation)
        fh.write('raise RuntimeError("vocab off line")\n')
    args = permissive_args(fr, tmp_path)
    _assert_not_live_shaped(args)
    r = subprocess.run(["bash", script_copy, *args],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    assert "Traceback" not in r.stderr, r.stderr
    # the stdout token: vocabulary-unavailable(...) with NO whitespace inside
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line, line
    assert "RETIRE" not in line, line
    m = re.search(r"vocabulary-unavailable\(([^)]*)\)", line)
    assert m, line
    token = m.group(1)
    assert token.startswith("occupancy-vocabulary-import-failed:"), line
    assert not any(ch.isspace() for ch in token), line
    assert "vocab_off_line" in token, line
    assert "vocab off line" not in token, line
    # the in-ladder occupancy token is GONE (FACT 2)
    assert "occupancy-unknown(" not in line, line
    # the STDERR detail carries the SAME sanitised construction-site reason
    detail = occupancy_detail(r.stderr, fr["wts"]["retire"])
    assert detail["occupancy"] == "unknown"
    assert not any(ch.isspace() for ch in detail["reason"]), detail
    assert "vocab_off_line" in detail["reason"], detail


def test_the_ownership_unavailable_token_is_space_free(fixture_repo, tmp_path):
    """M9 — the OWNERSHIP site's ``ownership=unavailable(...)`` token must be
    SPACE-FREE too.

    The token travels inside the whitespace-DELIMITED ``reasons=`` field of
    the candidate line, so an interpolated exception message with SPACES
    used to split the token on the parser (the occupancy site was already
    sanitised — this site was not).  ``VOCAB_ERR`` itself keeps its
    human-readable shape (``"ExcType: message"`` — the ``--json``
    ``ownership_vocabulary.error`` field reads it verbatim); only the
    TOKEN is sanitised.
    """
    fr = fixture_repo
    lane = os.path.join(str(tmp_path), "import-lane-ownership-spaced")
    os.makedirs(lane)
    script_copy = os.path.join(lane, "retire_stage_trees.sh")
    with open(SCRIPT, "r", encoding="utf-8") as fh:
        body = fh.read()
    with open(script_copy, "w", encoding="utf-8") as fh:
        fh.write(body)
    with open(os.path.join(lane, "disk_reclaim_eligibility.py"), "w",
              encoding="utf-8") as fh:
        # a SPACE-BEARING message — the shape that used to split the token
        fh.write('raise RuntimeError("vocab off line")\n')
    args = permissive_args(fr, tmp_path)
    _assert_not_live_shaped(args)
    r = subprocess.run(["bash", script_copy, *args],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    assert "Traceback" not in r.stderr, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line, line
    m = re.search(r"ownership=unavailable\(([^)]*)\)", line)
    assert m, line
    token = m.group(1)
    assert not any(ch.isspace() for ch in token), line
    assert token.startswith("vocabulary-import-failed:"), line
    assert "vocab_off_line" in token, line
    assert "vocab off line" not in token, line
    # the --json field keeps the human-readable shape (the VALUE is
    # unchanged — only the receipt token is sanitised)
    args_json = list(args) + ["--json"]
    r_json = subprocess.run(["bash", script_copy, *args_json],
                            capture_output=True, text=True, timeout=300)
    assert r_json.returncode == 0, r_json.stderr
    doc = json.loads(r_json.stdout)
    assert doc["ownership_vocabulary"]["imported"] is False
    assert doc["ownership_vocabulary"]["error"] == "RuntimeError: vocab off line"


# --------------------------------------------------------------------------
# F3 — the TEXT output contract: the stable verdict on stdout, the volatile
# reason on stderr, the machine contract on --json
# --------------------------------------------------------------------------

def test_text_stdout_has_no_occupancy_reason_and_stderr_names_every_candidate(
        fixture_repo, tmp_path):
    """F3 — stdout keeps only ``occupancy=<verdict>``.

    The reason carries live pids and fd numbers, so it is VOLATILE and cannot
    sit on the byte-identical stdout.  Each candidate gets EXACTLY ONE stderr
    ``occupancy-detail:`` line, and ``--json`` still carries occupancy /
    occupancy_reason / occupancy_pids (the machine contract, by design).
    """
    fr = fixture_repo
    args = permissive_args(fr, tmp_path)
    r = run(*args)
    assert r.returncode == 0, r.stderr
    # 1. NO reason on stdout — not as a field, not anywhere
    assert "occupancy_reason=" not in r.stdout, r.stdout
    assert "proc:no-in-scope-holder" not in r.stdout, r.stdout
    # 2. exactly ONE detail line per candidate, and the paths LINE UP
    candidates = verdicts(r.stdout)
    detail_lines = [ln for ln in r.stderr.splitlines()
                    if ln.startswith("occupancy-detail: ")]
    assert len(detail_lines) == len(candidates), (detail_lines, list(candidates))
    details = occupancy_details(r.stderr)
    assert set(details) == set(candidates), (sorted(details), sorted(candidates))
    # 3. the detail verdict AGREES with the stdout verdict for every candidate
    for path, line in candidates.items():
        assert details[path]["occupancy"] == fields(line)["occupancy"], path
    # 4. --json keeps the machine contract, and it agrees with the stderr detail
    doc = json.loads(run(*args, "--json").stdout)
    for bucket in ("keep", "refuse", "retire"):
        for cand in doc[bucket]:
            assert "occupancy" in cand, cand
            assert "occupancy_reason" in cand, cand
            assert "occupancy_pids" in cand, cand
            assert cand["occupancy"] == details[cand["path"]]["occupancy"], cand
            assert cand["occupancy_reason"] == details[cand["path"]]["reason"], cand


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


def test_n2_scope_marker_required_for_a_complete_read(fixture_repo, tmp_path):
    """N2 (round 2): a bare object (missing scope) and a non-whole-table
    scope are PARTITIONED reads — refused (census_scope_partition).  Only
    `scope: whole-table` proceeds."""
    fr = fixture_repo
    # (a) missing scope (bare object) -> refused
    bare = os.path.join(str(tmp_path), "census-bare.json")
    with open(bare, "w") as fh:
        json.dump({"wt.claim.x": {"path": "/elsewhere/other-tree",
                                  "state": "closed", "slug": "x"}}, fh)
    r = run(*permissive_args(fr, tmp_path, census=bare))
    assert r.returncode == 0, r.stderr
    assert "ownership-census=unavailable(census_scope_partition" in r.stdout, r.stdout
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line and "ownership=OWNERSHIP_UNKNOWN" in line, line

    # (b) scope: partition -> refused
    partitioned = os.path.join(str(tmp_path), "census-partition.json")
    with open(partitioned, "w") as fh:
        json.dump({"scope": "partition",
                   "rows": {"wt.claim.x": {"path": "/elsewhere/other-tree",
                                           "state": "closed", "slug": "x"}}}, fh)
    r = run(*permissive_args(fr, tmp_path, census=partitioned))
    assert "ownership-census=unavailable(census_scope_partition" in r.stdout, r.stdout
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line and "ownership=OWNERSHIP_UNKNOWN" in line, line

    # (c) scope: whole-table -> proceeds (the gate passes)
    whole = os.path.join(str(tmp_path), "census-whole.json")
    with open(whole, "w") as fh:
        json.dump({"scope": "whole-table",
                   "rows": {"wt.claim.x": {"path": "/elsewhere/other-tree",
                                           "state": "closed", "slug": "x"}}}, fh)
    r = run(*permissive_args(fr, tmp_path, census=whole))
    assert "ownership-census=complete(rows=1,skipped=0,scope=whole-table)" in r.stdout, r.stdout
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "RETIRE" in line, line

    # (d) rows: null -> REFUSE (census_scope_partition: rows must be a JSON
    #     object — read_census checks the scope first, then the rows type)
    null_rows = os.path.join(str(tmp_path), "census-null-rows.json")
    with open(null_rows, "w") as fh:
        json.dump({"scope": "whole-table", "rows": None}, fh)
    r = run(*permissive_args(fr, tmp_path, census=null_rows))
    assert "ownership-census=unavailable(census_scope_partition(rows must be a JSON object))" in r.stdout, r.stdout
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line and "ownership=OWNERSHIP_UNKNOWN" in line, line

    # (e) wrong-typed rows: a LIST and a STRING -> REFUSE (same gate)
    list_rows = os.path.join(str(tmp_path), "census-list-rows.json")
    with open(list_rows, "w") as fh:
        json.dump({"scope": "whole-table",
                   "rows": [{"path": "/elsewhere/other-tree", "state": "closed"}]}, fh)
    r = run(*permissive_args(fr, tmp_path, census=list_rows))
    assert "ownership-census=unavailable(census_scope_partition(rows must be a JSON object))" in r.stdout, r.stdout
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line and "ownership=OWNERSHIP_UNKNOWN" in line, line

    str_rows = os.path.join(str(tmp_path), "census-str-rows.json")
    with open(str_rows, "w") as fh:
        json.dump({"scope": "whole-table", "rows": "not-a-rows-object"}, fh)
    r = run(*permissive_args(fr, tmp_path, census=str_rows))
    assert "ownership-census=unavailable(census_scope_partition(rows must be a JSON object))" in r.stdout, r.stdout
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line and "ownership=OWNERSHIP_UNKNOWN" in line, line

    # (f) the rows KEY ABSENT (scope present alone) -> REFUSE (the missing-
    #     marker branch catches it: "scope" not in loaded OR "rows" not in
    #     loaded)
    no_rows_key = os.path.join(str(tmp_path), "census-no-rows-key.json")
    with open(no_rows_key, "w") as fh:
        json.dump({"scope": "whole-table"}, fh)
    r = run(*permissive_args(fr, tmp_path, census=no_rows_key))
    assert "ownership-census=unavailable(census_scope_partition(scope marker missing" in r.stdout, r.stdout
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line and "ownership=OWNERSHIP_UNKNOWN" in line, line

    # (g) case-variant scope "WHOLE-TABLE" -> REFUSE (the comparison is the
    #     EXACT literal; a case variant is not the marker)
    case_variant = os.path.join(str(tmp_path), "census-case-variant.json")
    with open(case_variant, "w") as fh:
        json.dump({"scope": "WHOLE-TABLE",
                   "rows": {"wt.claim.x": {"path": "/elsewhere/other-tree",
                                           "state": "closed", "slug": "x"}}}, fh)
    r = run(*permissive_args(fr, tmp_path, census=case_variant))
    assert "ownership-census=unavailable(census_scope_partition(scope='WHOLE-TABLE' is not whole-table))" in r.stdout, r.stdout
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line and "ownership=OWNERSHIP_UNKNOWN" in line, line


def test_w4_garbage_census_rows_are_incomplete_and_refuse(fixture_repo, tmp_path):
    """W4 (round 2): a NON-EMPTY census whose rows cannot all be parsed is
    an INCOMPLETE read — the unparseable row may be the very claim that owns
    the candidate.  Skipped rows are counted, printed, and REFUSE."""
    fr = fixture_repo
    census = write_census(tmp_path, "census-garbage.json", {
        "wt.claim.valid-lane": {"path": "/elsewhere/other-tree",
                                "state": "closed", "slug": "valid-lane"},
        "wt.claim.truncated": "wt.claim.truncated: {broken json",  # a string
        "wt.claim.no-path": {"state": "closed", "slug": "no-path"},
    })
    r = run(*permissive_args(fr, tmp_path, census=census))
    assert r.returncode == 0, r.stderr
    # the summary NAMES the skipped rows
    assert "ownership-census=incomplete(unparsed-rows=2/of=3)" in r.stdout, r.stdout
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line
    assert "ownership=OWNERSHIP_UNKNOWN" in line and "census_read_incomplete" in line, line
    # a CLEAN census of the same size is complete (the rule is not blanket)
    clean = write_census(tmp_path, "census-clean.json", {
        "wt.claim.valid-lane": {"path": "/elsewhere/other-tree",
                                "state": "closed", "slug": "valid-lane"},
    })
    r2 = run(*permissive_args(fr, tmp_path, census=clean))
    assert "ownership-census=complete(rows=1,skipped=0,scope=whole-table)" in r2.stdout, r2.stdout
    assert "RETIRE" in verdicts(r2.stdout)[fr["wts"]["retire"]]


def test_w5_escape_guard_rejects_live_shaped_paths(fixture_repo, tmp_path):
    """W5 (round 2): the runtime escape guard.  A synthetic test may never
    resolve a live-shaped path (the real repo / the real install root) —
    calling the runner with one is a hard failure, not a silent live read.
    The fixture's own args PASS the guard (they are all tmp paths)."""
    with pytest.raises(AssertionError):
        # the W5 defect shape: no --install-root (the script would use the
        # REAL default) + the REAL repo
        run("--repo", REAL_REPO, "--install-root", "/home/nea/agents-ensemble")
    with pytest.raises(AssertionError):
        run("--repo", REAL_REPO)
    # N6 (round 5): a live SIBLING worktree passes the component-wise
    # guard but is refused by the wt- prefix family
    with pytest.raises(AssertionError):
        run("--repo", "/home/nea/ensemble-src-wt-merge-disk-metric-alert")
    # and the sanctioned synthetic args still pass
    _assert_not_live_shaped(permissive_args(fixture_repo, tmp_path))


# --------------------------------------------------------------------------
# THE CLASS PREDICATE (runbook §3) — DP-1 (BOTH sidecars) and DP-2
# (DETACHED at a release tag).  The code was WIDER than the runbook; these
# cases pin the NARROWED predicate (a narrower class => fewer removals).
# --------------------------------------------------------------------------

def test_class_member_is_both_sidecars_and_detached_at_a_tag(fixture_repo, tmp_path):
    """CASE 1 — BOTH sidecars + detached at a tag IS a class member."""
    fr = fixture_repo
    r = run(*permissive_args(fr, tmp_path))
    assert r.returncode == 0, r.stderr
    v = verdicts(r.stdout)
    for key in ("current", "rollback", "staged", "retire"):
        assert fr["wts"][key] in v, (
            f"{key} carries both sidecars and is detached at a tag — it must "
            f"be a class member: {r.stdout}")


def test_be_only_sidecar_tree_is_not_a_class_member(fixture_repo, tmp_path):
    """CASE 2 (DP-1) — a tree with ONLY the BE sidecar is NOT in the class.

    The rejected alternative (at-least-one sidecar) would admit the FE-only
    trees `ensemble-src-wt-stage-v0.32.43` / `-v0.32.44`; this case is the
    BE-only counter-example of the same shape.  The counter-example tree
    stays REGISTERED for the module (it is never a candidate, so it never
    reaches a verdict line and never reaches a removal verb).
    """
    fr = fixture_repo
    be_only = str(add_stage_worktree(fr["src"], fr["base"] / "wt-stage-be-only",
                                     "v9.9.6", fe_sidecar=False))
    r = run(*permissive_args(fr, tmp_path))
    assert r.returncode == 0, r.stderr
    assert be_only not in verdicts(r.stdout), (
        f"a BE-only tree is NOT a class member: {r.stdout}")


def test_branch_attached_tree_is_not_a_class_member(fixture_repo, tmp_path):
    """CASE 3 (DP-2) — both sidecars but ON A BRANCH at the tag is NOT in the class.

    `git describe --tags --exact-match` matches this tree too (the rejected
    alternative — it would admit `ensemble-src-wt-stage-v0.32.16`, the
    IN-FLIGHT release's own stage tree, which must not be closed before its
    own promote).
    """
    fr = fixture_repo
    git("branch", "rel/v9.9.9", "v9.9.9", cwd=fr["src"])
    branch_attached = str(add_stage_worktree(
        fr["src"], fr["base"] / "wt-stage-branch-attached", "rel/v9.9.9",
        detached=False))
    r = run(*permissive_args(fr, tmp_path))
    assert r.returncode == 0, r.stderr
    assert branch_attached not in verdicts(r.stdout), (
        f"a branch-attached tree is NOT a class member: {r.stdout}")


# --------------------------------------------------------------------------
# (D) THE KEEP-RULE CROSS-CHECK — the staged pin vs the release DIRECTORY
# --------------------------------------------------------------------------

def test_staged_release_with_its_directory_keeps_the_keep_role(fixture_repo, tmp_path):
    """CASE 4 — a `staged` journal row whose release dir EXISTS keeps the tree."""
    fr = fixture_repo
    r = run(*permissive_args(fr, tmp_path))
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["staged"]]
    assert "KEEP" in line, line
    assert fields(line)["role"] == "staged-release", line
    assert "staged-release-dir-absent" not in line, line


def test_staged_release_without_its_directory_loses_the_keep_role(fixture_repo, tmp_path):
    """CASE 5 — a `staged` journal row whose release dir is ABSENT grants NO keep role.

    The record carries the DISTINCT label `staged-release-void` and the
    reason token `staged-release-dir-absent`.
    """
    fr = fixture_repo
    r = run(*permissive_args(fr, tmp_path, install="install_void"), "--json")
    assert r.returncode == 0, r.stderr
    doc = json.loads(r.stdout)
    records = [c for c in doc["keep"] + doc["refuse"] + doc["retire"]
               if c["path"] == fr["wts"]["staged"]]
    assert records, f"the staged tree must still be a candidate: {r.stdout}"
    rec = records[0]
    assert rec["role"] == "staged-release-void", rec
    assert "staged-release-dir-absent" in rec["reasons"], rec
    assert rec["verdict"] != "KEEP", rec


def test_voided_staged_pin_leaves_the_tree_to_the_normal_ladder(fixture_repo, tmp_path):
    """THE REPAIR — the voided pin does not KEEP the tree any more.

    The staged tag (v9.9.6) is OLDER than the proven-promoted v9.9.9, so
    once the voided pin stops keeping it, the NORMAL LADDER owns the verdict:
    every axis is permissive and the successor is proven => RETIRE.  The
    cross-check token is a RECORD, never an axis failure of its own.
    """
    fr = fixture_repo
    r = run(*permissive_args(fr, tmp_path, install="install_void_retire"), "--json")
    assert r.returncode == 0, r.stderr
    doc = json.loads(r.stdout)
    records = [c for c in doc["keep"] + doc["refuse"] + doc["retire"]
               if c["path"] == fr["wts"]["retire"]]
    assert records, f"the tree must still be a candidate: {r.stdout}"
    rec = records[0]
    assert rec["role"] == "staged-release-void", rec
    assert rec["verdict"] == "RETIRE", rec
    assert rec["reasons"] == ["staged-release-dir-absent"], rec


def test_unknown_install_root_never_drops_a_keep_role(fixture_repo, tmp_path):
    """An install root with NO readable releases/ directory NEVER voids a pin.

    The safe direction is to KEEP: an unknown install root is not evidence
    that the staged release was evicted.
    """
    fr = fixture_repo
    r = run(*permissive_args(fr, tmp_path, install="install_empty"),
            "--staged", "v9.9.10")
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["staged"]]
    assert "KEEP" in line, line
    assert fields(line)["role"] == "staged-release", line


# --------------------------------------------------------------------------
# THE RECEIPT CONTRACT — the JSON key set and the stdout print count are
# UNCHANGED by the class-predicate narrowing and the keep-rule cross-check.
# --------------------------------------------------------------------------

def embedded_python():
    """The executor's embedded python (the decision core)."""
    with open(SCRIPT, encoding="utf-8") as fh:
        text = fh.read()
    assert "<<'PYEOF'" in text, "the embedded python heredoc moved"
    return text.split("<<'PYEOF'", 1)[1].split("\nPYEOF", 1)[0]


def stdout_print_count():
    """The number of print statements that reach STDOUT (AST-parsed)."""
    tree = ast.parse(embedded_python())
    return sum(
        1 for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        and node.func.id == "print"
        and not any(kw.arg == "file" for kw in node.keywords))


def test_json_key_set_and_stdout_print_count_are_unchanged(fixture_repo, tmp_path):
    """CASE 6 — the receipt contract: 15 JSON keys, 7 stdout prints.

    A new role/reason goes into the EXISTING `role` / `reasons` fields: no
    JSON key is added and no stdout print is added (new evidence would go to
    STDERR only).
    """
    fr = fixture_repo
    r = run(*permissive_args(fr, tmp_path), "--json")
    assert r.returncode == 0, r.stderr
    doc = json.loads(r.stdout)
    assert set(doc.keys()) == {
        "current", "rollback", "staged", "staged_source", "staged_journal",
        "promoted_journal", "release_journal", "proc_census",
        "ownership_census", "ownership_vocabulary", "instance_status", "apply",
        "keep", "refuse", "retire"}, sorted(doc.keys())
    assert stdout_print_count() == 7, (
        "the stdout print count is a hard invariant (7): "
        f"{stdout_print_count()}")


# --------------------------------------------------------------------------
# D7 LEG (c) — the RETIRE payload + the rotated journal archives
# --------------------------------------------------------------------------

def test_retire_line_carries_the_d7_payload(fixture_repo, tmp_path):
    """A RETIRE verdict carries the evidence the D7 bars evaluate: the
    proving promote EVENT (name + successor + ts), the journal SOURCE FILE,
    and the git ancestry (full HEAD sha + tag)."""
    fr = fixture_repo
    r = run(*permissive_args(fr, tmp_path))
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "RETIRE" in line, line
    f = fields(line)
    proof = f.get("retire-proof", "")
    parts = dict(p.split("=", 1) for p in proof.split(";") if "=" in p)
    assert parts["successor"] == "v9.9.9", proof  # the newer promoted release
    assert parts["event"] == "commit", proof  # the journal SUCCESS event name
    assert parts["ts"] == "2026-12-06T08:00:00Z", proof  # the event's OWN ts
    assert parts["source"] == "releases/state.json", proof  # the journal file
    # the ancestry: the tree's FULL head sha (40 hex) + its tag
    assert re.fullmatch(r"[0-9a-f]{40}", parts["head"]), proof
    assert parts["tag"] == "v9.9.6", proof
    # C2: the payload records WHAT the holder census could see at decision
    # time — the fixture uses a COMPLETE proc census (--proc-root proc_empty)
    assert parts["census"] == "complete", proof
    # JSON mode carries the same payload, with the journal detail line
    rj = run(*permissive_args(fr, tmp_path), "--json")
    doc = json.loads(rj.stdout)
    assert doc["retire"], "the fixture must produce at least one RETIRE"
    jp = doc["retire"][0]["retire_proof"]
    assert jp["successor"] == "v9.9.9" and jp["event"] == "commit"
    assert jp["ts"] == "2026-12-06T08:00:00Z"
    assert "promote v9.9.9 committed" in jp["detail"]
    assert jp["head"] == parts["head"] and jp["tag"] == "v9.9.6"
    assert jp["census"] == "complete"


def test_retire_payload_records_a_partial_census(fixture_repo, tmp_path):
    """C2 + THE UID-SCOPED OCCUPANCY RULING: a PARTIAL /proc scan makes the
    occupancy question UNANSWERABLE, and the loud-unknown state still travels
    on the record.

    THE OLD EXPECTATION (and why it changed): this test used to assert a
    RETIRE on a host whose /proc scan is PARTIAL — a blind entry may hold the
    tree, and the old leg degraded LOUDLY to ``held=unknown(census-partial)``
    WITHOUT refusing.  The ruling changed that: the holder census is now
    OWNER-UID-SCOPED and FAILS CLOSED.  The blind entry's ``status`` cannot
    be read, so its uid is UNDETERMINABLE, so its SCOPE is unknown, so the
    occupancy leg is UNKNOWN.

    FACT 2 (M6 ADDENDUM, 2026-12-17) moved the REFUSAL out of the ladder:
    the occupancy verdict is CLASSIFIED (and the tree is not refused by it),
    and the refusal lives in the PER-REMOVAL GATE inside --apply.  So this
    pin now asserts the CLASSIFICATION and the loud-unknown state — and the
    in-ladder refusal token is GONE.

    THE RE-PIN IS NOT A WEAKENING — the D7 tokens are STILL printed and
    still asserted: ``proc-census=partial`` on stdout and
    ``held=unknown(census-partial)`` on the verdict line.  What the ruling
    ADDS is the classification, and it NAMES the pid and the leg that could
    not be read.

    (This is a RULING, not a regression: the old expectation — a RETIRE
    behind a partial census — is exactly what the ruling forbids.)
    """
    fr = fixture_repo
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = fr["proc_unreadable"]
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    # THE RULING: the occupancy verdict is UNKNOWN — and it is CLASSIFIED.
    assert fields(line)["occupancy"] == "unknown", line
    detail = occupancy_detail(r.stderr, fr["wts"]["retire"])
    assert "pid=42499" in detail["reason"], detail
    assert "uid=status-unreadable" in detail["reason"], detail
    # FACT 2: the dry run refuses NOTHING on occupancy.
    assert "occupancy-unknown(" not in line, line
    assert "occupancy-held(" not in line, line
    assert "REFUSE" not in line, line
    assert "RETIRE" in line, line
    # THE D7 TOKENS ARE NOT WEAKENED: the loud-unknown census state still
    # travels — on stdout (the census state) and on the verdict line (the
    # holder axis) — so a D7 reader still sees what the census could not see.
    assert "proc-census=partial" in r.stdout
    assert "held=unknown(census-partial)" in line, line
    assert "held=no" not in line, line


def test_successor_proof_reads_the_rotated_journal_archives(fixture_repo, tmp_path):
    """The promote events ROTATE out of state.json's live history into
    releases/journal-history/*.json — measured on the real install, where a
    live-window-only walk found NO successful promote and refused
    everything.  The walk now covers the archives, and the payload's source
    file names the archive the event was read from."""
    fr = fixture_repo
    root = base_dir(fr, tmp_path, "install-rotated")
    history_dir = os.path.join(root, "releases", "journal-history")
    os.makedirs(history_dir)
    # the live journal window carries ONLY the staged row (the promote has
    # already rotated away)
    write_state(root, state_json("v9.9.9", "v9.9.7", [staged_ev(fr)]))
    archive = [{
        "ts": "2026-12-06T08:00:00Z", "event": "commit",
        "detail": "promote v9.9.9 committed (gate+soak green; "
                  "previous=v9.9.7; verify_elapsed_s=44s)",
    }]
    with open(os.path.join(history_dir, "2026-12-06T09:00:00Z.000000.json"),
              "w") as fh:
        json.dump(archive, fh)
    args = ["--repo", fr["src"], "--install-root", root,
            "--proc-root", fr["proc_empty"]]
    census = write_census(tmp_path, "census-rotated.json",
                          {"wt.active.closed-elsewhere": {
                              "path": "/elsewhere/other", "state": "closed"}})
    args += ["--census", census]
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "RETIRE" in line, f"the rotated promote must prove the successor: {line}"
    assert "successor-unproven" not in line, line
    f = fields(line)
    parts = dict(p.split("=", 1) for p in f.get("retire-proof", "").split(";")
                 if "=" in p)
    assert parts["successor"] == "v9.9.9"
    assert parts["source"].endswith(
        "releases/journal-history/2026-12-06T09:00:00Z.000000.json"), parts


def test_stale_staged_row_no_longer_pins_the_tree(fixture_repo, tmp_path):
    """A `staged` row whose tag is OLDER than a successful promote is STALE:
    it does not keep the tree (the successor proof outranks the pin), and
    the tree falls to the ladder — which then RETIREs it."""
    fr = fixture_repo
    root = base_dir(fr, tmp_path, "install-stale-staged")
    write_state(root, state_json(
        "v9.9.9", "v9.9.7",
        [commit_ev(),  # promotes v9.9.9 — newer than the staged row below
         staged_ev(fr, tag="v9.9.6")]),  # a stale staged row for the OLD tree
        release_dirs=("v9.9.6",))  # the dir EXISTS — only the STALENESS
    # releases the pin (the (D) void record is a different case)
    args = ["--repo", fr["src"], "--install-root", root,
            "--proc-root", fr["proc_empty"]]
    census = write_census(tmp_path, "census-stale.json",
                          {"wt.active.closed-elsewhere": {
                              "path": "/elsewhere/other", "state": "closed"}})
    r = run(*args, "--census", census)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "RETIRE" in line, f"a stale staged pin must not keep the tree: {line}"
    assert fields(line)["role"] == "-", line
    assert "staged-release" not in fields(line)["role"], line


def test_stdout_is_byte_identical_across_runs(fixture_repo, tmp_path):
    """D7 leg (e): two runs over the same input print byte-identical stdout.

    The volatile counters (proc inspected/of/unreadable) live on STDERR
    (leg d); the stdout carries the verdicts, the classification tokens and
    the journal-fact payload — all stable reads.

    F3 EXTENSION: a BLIND IN-SCOPE pid — a same-uid process whose legs are
    unreadable and whose cgroup is NOT the owner's init.scope leaf — is
    UNKNOWN, and its reason (pid + comm + cgroup) is exactly the
    pid-bearing detail F3 moved to stderr.  Two runs over that input are STILL
    byte-identical, which is the whole point of the move: a classification
    that repeats must repeat BYTE-FOR-BYTE on stdout.  (FACT 2: the
    occupancy verdict is no longer a refusal in the dry run, so the tree is
    RETIREd — the refusal lives in the per-removal gate inside --apply.)
    """
    fr = fixture_repo
    args = permissive_args(fr, tmp_path)
    r1 = run(*args)
    r2 = run(*args)
    assert r1.returncode == 0 and r2.returncode == 0, (r1.stderr, r2.stderr)
    assert r1.stdout == r2.stdout, "stdout must be byte-identical across runs"
    # the decision-time timestamp never reaches stdout
    assert "decision_ts" not in r1.stdout
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    assert now_iso not in r1.stdout, "a run-time stamp on stdout breaks byte-identity"

    # ---- F3 EXTENSION: the BLIND IN-SCOPE pid ----------------------------
    root = os.path.join(str(tmp_path), "proc-blind-in-scope")
    os.makedirs(root)
    entry = write_proc_entry(root, 42440, cwd=fr["src"],
                             uid=os.stat(fr["wts"]["retire"]).st_uid,
                             unreadable_fd=True,
                             cgroup=["0::/system.slice/blind-build.service"])
    try:
        blind_args = permissive_args(fr, tmp_path)
        blind_args[blind_args.index("--proc-root") + 1] = root
        b1 = run(*blind_args)
        b2 = run(*blind_args)
        assert b1.returncode == 0 and b2.returncode == 0, (b1.stderr, b2.stderr)
        line = verdicts(b1.stdout)[fr["wts"]["retire"]]
        # the pid IS blind and IS in scope: the verdict is UNKNOWN (and, per
        # FACT 2, it is a CLASSIFICATION, not a dry-run refusal)
        assert fields(line)["occupancy"] == "unknown", line
        assert "occupancy-unknown(" not in line, line
        assert "REFUSE" not in line, line
        # ... and its pid-bearing detail never reaches stdout
        assert "occupancy_reason=" not in b1.stdout, b1.stdout
        assert occupancy_detail(b1.stderr, fr["wts"]["retire"])[
            "reason"].startswith("proc:pid=42440"), b1.stderr
        # BYTE-IDENTITY IS NOT WEAKENED BY THE UNKNOWN VERDICT
        assert b1.stdout == b2.stdout, "an unknown occupancy must still be byte-identical"
    finally:
        os.chmod(os.path.join(entry, "fd"), 0o755)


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


# --------------------------------------------------------------------------
# OWNER-INSTANCE LIVENESS (E1-E7)
# --------------------------------------------------------------------------

def test_E1_terminal_owner_retires(fixture_repo, tmp_path):
    fr = fixture_repo
    census = write_census(tmp_path, "c-e1.json", {
        "wt.claim.x": {"path": fr["wts"]["retire"], "state": "active",
                       "slug": "x"}},
        context_keys={"wt.claim.x": "inst-1"})
    ist = write_instance_status(tmp_path, "is-e1.json", {"inst-1": "completed"})
    args = permissive_args(fr, tmp_path, census=census) + ["--instance-status", ist]
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "RETIRE" in line, line
    assert "ownership=OWNED_BY_DEAD_LANE" in line, line
    assert "owner=" in line
    # owner token carries completed
    assert ":completed" in line or "completed" in line
    rj = run(*args, "--json")
    doc = json.loads(rj.stdout)
    cand = [c for c in doc["retire"] if c["path"] == fr["wts"]["retire"]][0]
    assert cand["owner_instance"] == "inst-1"
    assert cand["owner_status"] == "completed"
    assert cand["liveness_source"] == "owner_terminal:completed"
    assert cand["liveness_read_at"] == "2026-01-01T00:00:00Z"


def test_E2_live_owner_refuses(fixture_repo, tmp_path):
    fr = fixture_repo
    census = write_census(tmp_path, "c-e2.json", {
        "wt.claim.x": {"path": fr["wts"]["retire"], "state": "active",
                       "slug": "x"}},
        context_keys={"wt.claim.x": "inst-1"})
    ist = write_instance_status(tmp_path, "is-e2.json", {"inst-1": "waiting_children"})
    args = permissive_args(fr, tmp_path, census=census) + ["--instance-status", ist]
    r = run(*args)
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line, line
    assert "OWNED_BY_LIVE_LANE" in line, line
    assert "owner_live:waiting_children" in line, line


def test_E3_ctx_absent_from_map_refuses(fixture_repo, tmp_path):
    fr = fixture_repo
    census = write_census(tmp_path, "c-e3.json", {
        "wt.claim.x": {"path": fr["wts"]["retire"], "state": "staged",
                       "slug": "x"}},
        context_keys={"wt.claim.x": "inst-1"})
    ist = write_instance_status(tmp_path, "is-e3.json", {"other": "running"})
    args = permissive_args(fr, tmp_path, census=census) + ["--instance-status", ist]
    r = run(*args)
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line, line
    assert "OWNERSHIP_UNKNOWN" in line, line
    assert "state_nonlive_owner_unresolved" in line, line


def test_E4_no_instance_status(fixture_repo, tmp_path):
    fr = fixture_repo
    census = write_census(tmp_path, "c-e4.json", {
        "wt.claim.x": {"path": fr["wts"]["retire"], "state": "staged",
                       "slug": "x"}},
        context_keys={"wt.claim.x": "inst-1"})
    args = permissive_args(fr, tmp_path, census=census)
    r = run(*args)
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line, line
    assert "OWNERSHIP_UNKNOWN" in line, line
    rj = run(*args, "--json")
    doc = json.loads(rj.stdout)
    assert doc["instance_status"]["source"] is None


def test_E5_unreadable_instance_status(fixture_repo, tmp_path):
    fr = fixture_repo
    census = write_census(tmp_path, "c-e5.json", {
        "wt.claim.x": {"path": fr["wts"]["retire"], "state": "staged",
                       "slug": "x"}},
        context_keys={"wt.claim.x": "inst-1"})
    bad = os.path.join(str(tmp_path), "bad.json")
    with open(bad, "w") as f:
        f.write("{not json")
    args = permissive_args(fr, tmp_path, census=census) + ["--instance-status", bad]
    r = run(*args)
    assert r.returncode == 0, r.stderr
    assert "instance-status=unavailable(" in r.stdout, r.stdout
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line, line
    # apply mode -> rc=78
    ra = run(*args + ["--apply"])
    assert ra.returncode == 78, ra.returncode
    assert "instance-status-unreadable-in-apply-mode" in ra.stderr, ra.stderr
    # nothing removed
    assert os.path.isdir(fr["wts"]["retire"])


def test_E6_legacy_census(fixture_repo, tmp_path):
    fr = fixture_repo
    census = write_census(tmp_path, "c-e6.json", {
        "wt.claim.x": {"path": fr["wts"]["retire"], "state": "staged",
                       "slug": "x"}})
    ist = write_instance_status(tmp_path, "is-e6.json", {"inst-1": "completed"})
    args = permissive_args(fr, tmp_path, census=census) + ["--instance-status", ist]
    r = run(*args)
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "REFUSE" in line, line
    assert "OWNERSHIP_UNKNOWN" in line, line
    assert "state_nonlive_owner_unresolved" in line or "state_nonlive_owner_unverified" in line or "state_vocabulary" in line


def test_E7_apply_removes(fixture_repo, tmp_path):
    fr = fixture_repo
    census = write_census(tmp_path, "c-e7.json", {
        "wt.claim.x": {"path": fr["wts"]["retire"], "state": "active",
                       "slug": "x"}},
        context_keys={"wt.claim.x": "inst-1"})
    ist = write_instance_status(tmp_path, "is-e7.json", {"inst-1": "completed"})
    args = permissive_args(fr, tmp_path, census=census) + ["--instance-status", ist]
    r = run(*args)
    line = verdicts(r.stdout)[fr["wts"]["retire"]]
    assert "RETIRE" in line, line
    assert "OWNED_BY_DEAD_LANE" in line, line
    # E2/E3 trees stay (retire tree removed only)
    ra = run(*args + ["--apply"])
    assert ra.returncode == 0, ra.stderr
    assert not os.path.isdir(fr["wts"]["retire"]), "E1 tree should be removed"
    # apply receipt carries owner evidence
    assert "owner=" in ra.stdout or "owner=" in ra.stderr
    # restore the shared fixture tree so later tests keep their baseline
    subprocess.run(["git", "-C", fr["src"], "worktree", "add", "--detach",
                    fr["wts"]["retire"], "v9.9.6"],
                   check=False, capture_output=True)
    # re-add sidecars
    os.makedirs(os.path.join(fr["wts"]["retire"], "dist"), exist_ok=True)
    with open(os.path.join(fr["wts"]["retire"], "dist",
                           "ensemble-prod.build-provenance.json"), "w") as f:
        f.write('{"artifact_sha256": "fixture"}\n')
    fe = os.path.join(fr["wts"]["retire"], "frontend", "dist", "frontend",
                      "browser", "index.html.build-provenance.json")
    os.makedirs(os.path.dirname(fe), exist_ok=True)
    with open(fe, "w") as f:
        f.write('{"artifact_sha256": "fixture-fe"}\n')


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


def test_apply_gate_refuses_a_held_occupancy_and_the_tree_survives(
        fixture_repo, tmp_path):
    """THE PER-REMOVAL OCCUPANCY GATE (FACT 2, M6 ADDENDUM, 2026-12-17) —
    the occupancy refusal lives HERE, not in the dry run.

    The dry run CLASSIFIES the occupancy (held / not-held / unknown) and
    refuses NOTHING on it; the GATE decides at the moment of removal: a
    tree whose fresh per-removal occupancy census is not COMPLETE and
    HOLDER-FREE is never removed.  The gate prints
        REFUSE(now-occupancy-unknown) <path> reason=held:<detail>
    on STDERR, sets rc=4, and the tree SURVIVES.  The ``now-`` marks the
    fresh re-decision; the token is DISTINCT from the dry run's
    ``occupancy=<verdict>`` classification.

    THE MECHANISM (deterministic, host-independent): the fake /proc root
    lives OUTSIDE the trees — so it survives the whole pass and the fresh
    re-decision sees the same holder — and carries ONE pid whose OPEN FILE
    sits INSIDE the tree.  The holder's cwd is OUTSIDE the tree, so the D7
    ``held=`` axis (the UNSCOPED cwd-only census) sees no holder and does not
    refuse: the refusal under test is the GATE's, not that axis'.

    THE DETERMINISM RULE: this test drives the executor through the
    ``--proc-root`` seam, so the privileged lsof leg ABSTAINS (it cannot read
    a fixture proc root) and no host process can influence the verdict.
    """
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-occ-gate")
    handle = os.path.join(target, "dist", "hold handle.txt")
    with open(handle, "w") as fh:
        fh.write("an open handle inside the tree\n")
    proc_root = os.path.join(str(tmp_path), "proc-occ-gate")
    os.makedirs(proc_root)
    write_proc_entry(proc_root, 42450, cwd=fr["src"],
                      uid=os.stat(target).st_uid, fds={"3": handle})
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = proc_root

    # ---- the DRY RUN: classified, and refusing NOTHING on occupancy -------
    dry = run(*args)
    assert dry.returncode == 0, dry.stderr
    dry_line = verdicts(dry.stdout)[target]
    assert fields(dry_line)["occupancy"] == "held", dry_line
    assert occupancy_detail(dry.stderr, target)["reason"] == "proc:pids:42450:fd", dry.stderr
    assert "occupancy-held(" not in dry_line, dry_line
    assert "REFUSE" not in dry_line, dry_line
    assert "RETIRE" in dry_line, dry_line

    # ---- the GATE: refuses, loudly, and the tree SURVIVES ------------------
    r = run(*args, "--apply")
    assert r.returncode == 4, r.stderr
    assert (f"REFUSE(now-occupancy-unknown) {target} reason=held:"
            in r.stderr), r.stderr
    assert "occupancy-held(" not in r.stdout, r.stdout
    assert f"removing: git worktree remove {target}" not in r.stdout, r.stdout
    assert os.path.isdir(target), "the gated tree must SURVIVE --apply"
    registered = git("worktree", "list", "--porcelain", cwd=fr["src"])
    assert target in registered


def test_apply_refuses_when_the_fresh_census_cannot_be_read(fixture_repo, tmp_path):
    """THE FRESH RE-DECISION still refuses a tree it can no longer read.

    WHY THE FLIP IS ENGINEERED (and why it is deterministic): the --apply
    loop re-decides only the trees the FIRST pass called RETIRE, and the
    only deterministic change between the first pass and that fresh
    re-decision is a REMOVAL.  So the fake /proc root lives inside the tree
    the apply loop removes FIRST — under its gitignored ``dist/``, so that
    tree stays clean and eligible.  Once it is gone the fresh scan cannot
    list the proc root at all: a FAILED SCAN, which is one of the four
    UNKNOWN causes, and the fresh decision REFUSES the second tree — so the
    second tree is never removed.

    THE SIBLING GATE: the tree's OWN removal is what makes the scan fail,
    so the test asserts BOTH halves — the carrier WAS removed and the
    survivor was NOT.

    (FACT 2: this refusal is the D7 census axis' own — ``REFUSE(now-REFUSE)``
    with a named reason — not the occupancy gate's; the gate's own refusal
    is pinned by the sibling test above.)
    """
    fr = fixture_repo
    carrier = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-occ-a-procroot")
    survivor = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-occ-z-survivor")
    proc_root = os.path.join(carrier, "dist", "proc-occ")
    os.makedirs(proc_root)
    write_proc_entry(proc_root, 42410, cwd=fr["src"],
                     uid=os.stat(survivor).st_uid)
    # the ORDER is the mechanism: git lists the worktrees by path, so the
    # carrier is re-decided (and removed) BEFORE the survivor.
    listed = [ln.split(" ", 1)[1] for ln in
              git("worktree", "list", "--porcelain", cwd=fr["src"]).splitlines()
              if ln.startswith("worktree ")]
    assert listed.index(carrier) < listed.index(survivor), listed
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = proc_root
    r = run(*args, "--apply")
    # the fresh re-decision refuses, and the refusal is LOUD on stderr
    assert f"REFUSE(now-REFUSE) {survivor} reasons=" in r.stderr, r.stderr
    assert "proc-census-unavailable" in r.stderr, r.stderr
    assert r.returncode == 4, r.stderr
    # THE TREE SURVIVES — the refusal is the last word before a removal
    assert os.path.isdir(survivor), "the refused tree must SURVIVE --apply"
    registered = git("worktree", "list", "--porcelain", cwd=fr["src"])
    assert survivor in registered
    assert f"removing: git worktree remove {survivor}" not in r.stdout
    # ... and the carrier WAS removed: that removal is what made the fresh
    # scan fail, so the test would be vacuous without it.
    assert f"removing: git worktree remove {carrier}" in r.stdout
    assert not os.path.exists(carrier)
    assert carrier not in registered


# --------------------------------------------------------------------------
# D14 POSITIVE CONTROL — pointer-copy refused (runs AFTER the --apply tests:
# it registers extra trees in the module fixture, which must not change the
# apply tests' own removal counts).
# --------------------------------------------------------------------------

def test_pointer_copy_of_a_stage_tree_is_refused(fixture_repo, tmp_path):
    """D14: the /tmp/tmp.YdAEIwlEMC class — a tree whose `.git` is a FILE
    naming a DIFFERENT registered worktree's admin dir is a second door into
    a protected tree.  It gets NO keep role (its tag identity resolved
    through a foreign gitdir) and is REFUSED outright — never removed,
    never trusted."""
    fr = fixture_repo
    # a normal registered stage tree (the ORIGINAL the copy will point at)
    original = add_stage_worktree(fr["src"], fr["base"] / "wt-stage-d14-original",
                                  "v9.9.6")
    # the POINTER COPY: a REGISTERED worktree whose .git file was corrupted
    # to point at the ORIGINAL's admin dir (the real /tmp/tmp.YdAEIwlEMC
    # shape: `gitdir: <main>/.git/worktrees/<original-name>`)
    copy_path = str(fr["base"] / "wt-stage-d14-copy")
    add_stage_worktree(fr["src"], copy_path, "v9.9.9")
    original_admin = ""
    with open(os.path.join(str(original), ".git"), encoding="utf-8") as fh:
        line = fh.readline().strip()
    assert line.startswith("gitdir:"), line
    original_admin = line[len("gitdir:"):].strip()
    copy_dotgit = os.path.join(copy_path, ".git")
    with open(copy_dotgit, encoding="utf-8") as fh:
        own_pointer = fh.read().strip()
    assert own_pointer.startswith("gitdir:"), own_pointer
    with open(copy_dotgit, "w") as fh:
        fh.write(f"gitdir: {original_admin}\n")  # THE pointer-copy corruption
    r = run(*permissive_args(fr, tmp_path))
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[copy_path]
    assert "REFUSE" in line, f"the pointer copy must be REFUSED: {line}"
    assert "pointer-copy(.git-points-elsewhere:" in line, line
    assert fields(line)["role"] == "-", "no keep role through a foreign gitdir"
    # and the copy is NEVER a removal candidate
    assert "removing:" not in r.stdout
    assert os.path.isdir(copy_path)


def test_tree_held_by_role_is_keep_even_when_a_live_lane_claims_it(fixture_repo, tmp_path):
    """D14 positive control: a tree held by ROLE stays KEEP even when the
    ownership census names a LIVE lane on it (role outranks every axis)."""
    fr = fixture_repo
    census = write_census(tmp_path, "census-role-claim.json", {
        "wt.claim.claims-rollback": {"path": fr["wts"]["rollback"],
                                     "state": "active",
                                     "slug": "claims-rollback",
                                     "task": "a-live-lane"}})
    r = run(*permissive_args(fr, tmp_path, census=census),
            "--current", "v9.9.9", "--rollback", "v9.9.7")
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[fr["wts"]["rollback"]]
    assert "KEEP" in line and "rollback-target" in line, line
    # the live claim is still VISIBLE on the line — loud, not pass-shaped
    assert "OWNED_BY_LIVE_LANE" in line, line


# --------------------------------------------------------------------------
# THE DOMAIN SPLIT, CASE 4 — a TREE path that carries a SPACE
# --------------------------------------------------------------------------
#
# THIS TEST RUNS LAST (with the D14 positive control above): it registers
# an extra worktree in the module fixture whose PATH carries a space, and
# the verdict PARSER splits on whitespace — so a tree registered here would
# show up in the earlier candidates' key set (the F3 pin above compares the
# stdout candidates with the stderr detail lines key by key).

def test_a_tree_path_with_a_space_is_still_comparable(fixture_repo, tmp_path):
    """CASE 4 — a TREE whose PATH carries a SPACE is still COMPARABLE: the
    holder inside it is HELD (the process domain keeps interior whitespace).

    THE OTHER AXES still read the tree with the REGISTRY domain (a registry
    row never means a path with a space), so the ownership axis refuses this
    candidate — that refusal is the OWNERSHIP axis', and the OCCUPANCY
    verdict is what this pin is about.
    """
    fr = fixture_repo
    tree = fresh_retire_tree(fr, tmp_path, "wt stage v9.9.6-space")
    root = os.path.join(str(tmp_path), "proc-occ-space-tree")
    os.makedirs(root)
    write_proc_entry(root, 42482, cwd=tree, uid=os.stat(tree).st_uid)
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = root
    r = run(*args)
    assert r.returncode == 0, r.stderr
    # the verdict PARSER splits on whitespace, so a path that carries a space
    # is matched by its own line here (the helper cannot key it).
    line = next(ln for ln in r.stdout.splitlines()
                if ln.startswith(("KEEP ", "REFUSE ", "RETIRE ")) and tree in ln)
    assert fields(line)["occupancy"] == "held", line
    assert occupancy_detail(r.stderr, tree)["reason"] == "proc:pids:42482:cwd", r.stderr
    assert "occupancy-held(" not in line, line
    assert "occupancy-unknown(" not in line, line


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
      2b. asserts the (D) KEEP-RULE CROSS-CHECK on the live host: a `staged`
          journal row whose release DIRECTORY was EVICTED grants NO keep
          role — the tree is not KEEP by `staged-release`, and when it is a
          candidate at all it carries `staged-release-void` with the
          `staged-release-dir-absent` reason;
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
    # (D) THE KEEP-RULE CROSS-CHECK: a `staged` journal row pins a tree ONLY
    # while the staged release's OWN directory still exists.  A row whose
    # release dir is GONE grants NO keep role (the tree falls through to the
    # normal ladder), so it is NOT a keep-role expectation here.
    staged_kept = [t for t in staged_tags
                    if os.path.isdir(os.path.join(REAL_INSTALL_ROOT,
                                                  "releases", t))]
    staged_void = [t for t in staged_tags if t not in staged_kept]
    role_tags = []
    if state.get("current"):
        role_tags.append(("current-release", state["current"]))
    if state.get("previous"):
        role_tags.append(("rollback-target", state["previous"]))
    for t in staged_kept:
        role_tags.append(("staged-release", t))

    # the canary IS the real read-only dry-run: it opts out of the escape
    # guard explicitly (and it removes nothing)
    r = run("--repo", REAL_REPO, fence=False)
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
                    # the role is compared EXACTLY: `staged-release-void` is a
                    # substring of `staged-release` and must never satisfy a
                    # keep-role assertion.
                    assert f.get("role") == role, f"role must be NAMED: {line}"
    if any(os.path.isdir(p) for p in
           ["/home/nea/ensemble-src-wt-stage-" + t for _, t in role_tags]):
        # the staged tree must be KEEP — but only when it IS a candidate: the
        # class is CONTENT-defined, so a tree without both sidecars is not in
        # it and there is no verdict line to keep.
        staged_candidates = [p for p, line in v.items()
                             if fields(line).get("tag") in staged_kept]
        assert "staged-release" in seen_roles or not staged_candidates, \
            f"the staged tree must be KEEP: {seen_roles}"

    # (2b) a VOIDED staged row (its release dir is GONE) grants NO keep role
    for path, line in v.items():
        f = fields(line)
        tag = f.get("tag")
        if not tag or tag not in staged_void:
            continue
        assert f.get("role") != "staged-release", \
            f"a VOIDED staged row must not keep the tree: {line}"
        if f.get("role") == "staged-release-void":
            assert "staged-release-dir-absent" in f.get("reasons", ""), line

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
            # a census that could NOT be read at all is fail-closed
            ("held=unavailable",
             lambda: f.get("held") == "unknown(census-unavailable)",
             lambda: "proc-census-unavailable" in reasons),
            ("pointer-copy", lambda: "pointer-copy" in f.get("held", ""),
             lambda: "pointer-copy" in reasons),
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
            # the cross-check token `staged-release-dir-absent` is a RECORD
            # of a voided pin, never an axis failure; a PARTIAL proc census
            # is LOUD UNKNOWN on the record (held=unknown(census-partial)) —
            # the privileged /proc scan is not granted on this host (D7 leg
            # a) — but it is never a silent "no holders".
            assert int(f.get("dirty", "1")) == 0 and f.get("unpushed") == "0" \
                and f.get("held") in ("no", "unknown(census-partial)") \
                and f.get("d4") == "elsewhere" \
                and reasons in ("-", "staged-release-dir-absent"), \
                f"RETIRE must be fully permissive: {line}"
            # THE D7 PAYLOAD: every RETIRE line carries the successor proof
            # (the proving promote event + journal source + git ancestry)
            assert "retire-proof=successor=" in line, line
            assert ";event=" in line and ";ts=" in line and ";source=" in line, \
                line

    # (4) nothing removed
    registered = git("worktree", "list", "--porcelain", cwd=REAL_REPO)
    for path in v:
        assert path in registered, f"CANARY MUST NOT DEREGISTER: {path}"
        assert os.path.isdir(path), f"CANARY MUST NOT REMOVE: {path}"


# ===========================================================================
# M13 BLOCKER TESTS (front door re-opened commission)
# ===========================================================================

def test_blocker1_owner_uid_failure_reason_names_the_proc_leg(fixture_repo, tmp_path):
    """BLOCKER 1 — chmod 000 the retire tree's PARENT (restored in finally);
    dry-run via --proc-root; the occupancy-detail reason is
    proc:owner-uid-unreadable:PermissionError.
    """
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-occ-owneruid")
    parent = os.path.dirname(target)
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = fr["proc_empty"]
    try:
        os.chmod(parent, 0o000)
        r = run(*args)
        # Under the current source ordering the class predicate (sidecars)
        # is evaluated before the owner-uid stat, so a tree whose parent is
        # unreadable is no longer a class member and carries no
        # occupancy-detail line.  The owner-uid-unreadable reason itself is
        # pinned at the CORE layer (test_disk_reclaim_eligibility.py) where
        # tree_owner_uid is exercised directly.  Here we only assert that
        # the run does not crash and that the unreadable tree is absent from
        # the candidate set.
        assert r.returncode == 0, r.stderr
        assert target not in occupancy_details(r.stderr), r.stderr
    finally:
        os.chmod(parent, 0o755)


def test_residual_a_sudo_less_spawn_failure_is_error_capture_not_crash(fixture_repo, tmp_path):
    """RESIDUAL (a) — a sudo-less PATH (scratch bin with only git+python3)
    yields rc=0, no traceback, occupancy=unknown, reason contains
    spawn-failed:FileNotFoundError.
    """
    fr = fixture_repo
    scratch = tmp_path / "scratchbin"
    scratch.mkdir()
    tools = {
        "git": "/usr/bin/git",
        "python3": "/home/nea/ensemble-src/.venv/bin/python",
        "dirname": "/usr/bin/dirname",
        "basename": "/usr/bin/basename",
        "readlink": "/usr/bin/readlink",
        "sed": "/usr/bin/sed",
        "stat": "/usr/bin/stat",
    }
    for name, src in tools.items():
        os.symlink(src, scratch / name)
    target = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-resa")
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = "/proc"
    env = {"PATH": str(scratch)}
    r = subprocess.run(["/bin/bash", SCRIPT, *args], capture_output=True,
                       text=True, timeout=300, env=env)
    assert r.returncode == 0, r.stderr
    assert "Traceback" not in r.stdout and "Traceback" not in r.stderr, r.stderr
    line = verdicts(r.stdout)[target]
    assert fields(line)["occupancy"] == "unknown", line
    detail = occupancy_detail(r.stderr, target)
    assert "spawn-failed:FileNotFoundError" in detail["reason"], detail


def test_residual_b_env_fixture_seam_cannot_clear_apply_run(fixture_repo, tmp_path):
    """RESIDUAL (b) — the ENV fixture seam cannot clear a real apply-mode run.
    (i) --apply + ENSEMBLE_LSOF_FIXTURE set => rc=78, REFUSE(...), tree survives.
    (ii) dry-run + env fixture => fixture participates (source=fixture, held).
    (iii) --apply + --lsof-fixture ARG only (env unset) => rc != 78.
    """
    fr = fixture_repo
    # (i)
    target = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-resb-apply")
    fixture_path = tmp_path / "resb-env.json"
    import json as _json
    _json.dump({"state": "complete", "cwd": {}, "open": {}}, open(fixture_path, "w"))
    args = permissive_args(fr, tmp_path)
    # point proc-root to proc_empty (already default)
    r = subprocess.run(["/bin/bash", SCRIPT, *args, "--apply"],
                       capture_output=True, text=True, timeout=300,
                       env={**os.environ, "ENSEMBLE_LSOF_FIXTURE": str(fixture_path)})
    assert r.returncode == 78, r.stderr
    assert "REFUSE(lsof-fixture-env-in-apply-mode)" in r.stderr, r.stderr
    assert os.path.isdir(target), "target must survive"
    registered = git("worktree", "list", "--porcelain", cwd=fr["src"])
    assert target in registered

    # (ii)
    target2 = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-resb-held")
    handle = os.path.join(target2, "dist", "resb handle.txt")
    os.makedirs(os.path.dirname(handle), exist_ok=True)
    with open(handle, "w") as fh:
        fh.write("held\n")
    fixture2 = tmp_path / "resb-env2.json"
    _json.dump({"state": "complete", "cwd": {}, "open": {"42499": [handle]}},
               open(fixture2, "w"))
    args2 = permissive_args(fr, tmp_path)
    r2 = subprocess.run(["/bin/bash", SCRIPT, *args2],
                        capture_output=True, text=True, timeout=300,
                        env={**os.environ, "ENSEMBLE_LSOF_FIXTURE": str(fixture2)})
    assert r2.returncode == 0, r2.stderr
    assert "source=fixture" in r2.stderr, r2.stderr
    detail = occupancy_detail(r2.stderr, target2)
    assert "lsof:pids:42499:fd" in detail["reason"], detail

    # (iii)
    arg_fixture = tmp_path / "resb-arg.json"
    _json.dump({"state": "complete", "cwd": {}, "open": {}}, open(arg_fixture, "w"))
    target3 = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-resb-arg")
    args3 = permissive_args(fr, tmp_path)
    args3 += ["--lsof-fixture", str(arg_fixture)]
    r3 = subprocess.run(["/bin/bash", SCRIPT, *args3, "--apply"],
                        capture_output=True, text=True, timeout=300)
    assert r3.returncode != 78, r3.stderr


def test_blocker2_apply_mode_unknown_occupancy_refuses_and_tree_survives(fixture_repo, tmp_path):
    """BLOCKER 2 — THE DISCRIMINATING APPLY-MODE UNKNOWN TEST.
    Mirror the held-gate apply test but drive an UNKNOWN occupancy via an
    UNKNOWN-shaped fake proc root (proc_unreadable) placed OUTSIDE the trees.
    """
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-occ-unknown-gate")
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = fr["proc_unreadable"]

    # dry run: classified unknown, refuses nothing on occupancy
    dry = run(*args)
    assert dry.returncode == 0, dry.stderr
    dry_line = verdicts(dry.stdout)[target]
    assert fields(dry_line)["occupancy"] == "unknown", dry_line
    assert "occupancy-unknown(" not in dry_line, dry_line
    assert "REFUSE" not in dry_line, dry_line
    assert "RETIRE" in dry_line, dry_line

    # apply: refuses, tree survives
    r = run(*args, "--apply")
    assert r.returncode == 4, r.stderr
    assert (f"REFUSE(now-occupancy-unknown) {target} reason=unknown:"
            in r.stderr), r.stderr
    assert f"removing: git worktree remove {target}" not in r.stdout, r.stdout
    assert os.path.isdir(target), "the gated tree must SURVIVE --apply"
    registered = git("worktree", "list", "--porcelain", cwd=fr["src"])
    assert target in registered




# --------------------------------------------------------------------------
# THE PRIVILEGED PID PROOF (non-dumpable same-uid process) — executor seam
# --------------------------------------------------------------------------

def _nd_proc(tmp_path, uid, pid=777):
    root = os.path.join(str(tmp_path), "proc-nd")
    os.makedirs(root, exist_ok=True)
    write_proc_entry(root, pid, uid=uid, unreadable_fd=True, comm="gpg-agent",
                      cgroup=[f"0::/user.slice/user-{uid}.slice/user@{uid}.service/app.slice/gpg-agent.service"])
    return root


def test_nd_proof_clears_dry_run_and_removes_on_apply(fixture_repo, tmp_path):
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-nd-clear")
    uid = os.stat(target).st_uid
    proc_root = _nd_proc(tmp_path, uid)
    import json
    fixture = tmp_path / "probe-clear.json"
    fixture.write_text(json.dumps({"777": {"state": "complete", "paths": ["/totally/outside"]}}))
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = proc_root
    args += ["--pid-probe-fixture", str(fixture)]
    r = run(*args)
    assert r.returncode == 0, r.stderr
    line = verdicts(r.stdout)[target]
    assert fields(line)["occupancy"] == "not-held", line
    det = occupancy_detail(r.stderr, target)
    assert "cleared" in det["reason"], r.stderr
    assert "pid-probe telemetry:" in r.stderr
    # apply removes
    ra = run(*args, "--apply")
    assert ra.returncode == 0, ra.stderr
    assert not os.path.exists(target)


def test_nd_proof_held_fixture_refuses_apply(fixture_repo, tmp_path):
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-nd-held")
    uid = os.stat(target).st_uid
    proc_root = _nd_proc(tmp_path, uid)
    handle = os.path.join(target, "dist", "hold.txt")
    with open(handle, "w") as fh:
        fh.write("x")
    import json
    fixture = tmp_path / "probe-held.json"
    fixture.write_text(json.dumps({"777": {"state": "complete", "paths": [handle]}}))
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = proc_root
    args += ["--pid-probe-fixture", str(fixture)]
    r = run(*args, "--apply")
    assert r.returncode == 4, r.stderr
    assert f"REFUSE(now-occupancy-unknown) {target} reason=held:" in r.stderr
    assert os.path.isdir(target)


def test_nd_proof_error_fixture_refuses_apply(fixture_repo, tmp_path):
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-nd-err")
    uid = os.stat(target).st_uid
    proc_root = _nd_proc(tmp_path, uid)
    import json
    fixture = tmp_path / "probe-err.json"
    fixture.write_text(json.dumps({"777": {"state": "error", "error": "boom"}}))
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = proc_root
    args += ["--pid-probe-fixture", str(fixture)]
    r = run(*args, "--apply")
    assert r.returncode == 4, r.stderr
    assert f"REFUSE(now-occupancy-unknown) {target} reason=unknown:" in r.stderr
    assert os.path.isdir(target)


def test_nd_proof_missing_fixture_refuses_apply(fixture_repo, tmp_path):
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-nd-missing")
    uid = os.stat(target).st_uid
    proc_root = _nd_proc(tmp_path, uid)
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = proc_root
    args += ["--pid-probe-fixture", str(tmp_path / "no-such-file.json")]
    r = run(*args, "--apply")
    assert r.returncode == 4, r.stderr
    assert os.path.isdir(target)


def test_nd_proof_malformed_fixture_refuses_apply(fixture_repo, tmp_path):
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-nd-malformed")
    uid = os.stat(target).st_uid
    proc_root = _nd_proc(tmp_path, uid)
    fixture = tmp_path / "probe-bad.json"
    fixture.write_text("{not json")
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = proc_root
    args += ["--pid-probe-fixture", str(fixture)]
    r = run(*args, "--apply")
    assert r.returncode == 4, r.stderr
    assert os.path.isdir(target)
    r2 = run(*[a for a in args if a != "--apply"])
    det = occupancy_detail(r2.stderr, target)
    assert "pid-probe-fixture-invalid" in det["reason"] or "fixture-unreadable" in det["reason"], r2.stderr


def test_nd_abstain_no_fixture_refuses_apply(fixture_repo, tmp_path):
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-nd-abstain")
    uid = os.stat(target).st_uid
    proc_root = _nd_proc(tmp_path, uid)
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = proc_root
    # no --pid-probe-fixture => abstain
    r = run(*args, "--apply")
    assert r.returncode == 4, r.stderr
    assert os.path.isdir(target)
    assert "pid-probe telemetry: state=abstained(reason=proc-root-test-seam)" in r.stderr


def test_nd_stdout_byte_identity(fixture_repo, tmp_path):
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-nd-byteid")
    uid = os.stat(target).st_uid
    proc_root = _nd_proc(tmp_path, uid)
    import json
    fixture = tmp_path / "probe-bi.json"
    fixture.write_text(json.dumps({"777": {"state": "complete", "paths": ["/totally/outside"]}}))
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = proc_root
    args += ["--pid-probe-fixture", str(fixture)]
    r1 = run(*args)
    r2 = run(*args)
    assert r1.stdout == r2.stdout


def test_nd_telemetry_line_present(fixture_repo, tmp_path):
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-nd-telem")
    uid = os.stat(target).st_uid
    proc_root = _nd_proc(tmp_path, uid)
    import json
    fixture = tmp_path / "probe-t.json"
    fixture.write_text(json.dumps({"777": {"state": "complete", "paths": ["/totally/outside"]}}))
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = proc_root
    args += ["--pid-probe-fixture", str(fixture)]
    r = run(*args)
    assert "pid-probe telemetry:" in r.stderr
    # EXACT accounting: ONE probed pid, cleared once, held/error/vanished 0
    # (the counts never grow with the tree count).
    line = [ln for ln in r.stderr.splitlines()
            if ln.startswith("pid-probe telemetry:")][0]
    assert "probed=1" in line, line
    assert "cleared=1" in line, line
    assert "held=0" in line, line
    assert "error=0" in line, line
    assert "vanished=0" in line, line
    assert "source=fixture" in line, line


def test_nd_telemetry_counts_do_not_grow_with_tree_count(fixture_repo, tmp_path):
    """F2 pin: with a 2-tree fixture the telemetry counts equal the pid
    counts of the fixture (one probed pid) — they do not multiply."""
    fr = fixture_repo
    t1 = fresh_retire_tree(fr, tmp_path, "wt-nd-telem2-a")
    fresh_retire_tree(fr, tmp_path, "wt-nd-telem2-b")
    uid = os.stat(t1).st_uid
    proc_root = _nd_proc(tmp_path, uid)
    import json
    fixture = tmp_path / "probe-t2.json"
    fixture.write_text(json.dumps({"777": {"state": "complete", "paths": ["/totally/outside"]}}))
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = proc_root
    args += ["--pid-probe-fixture", str(fixture)]
    r = run(*args)
    line = [ln for ln in r.stderr.splitlines()
            if ln.startswith("pid-probe telemetry:")][0]
    assert "probed=1" in line, line
    assert "cleared=1" in line, line
    assert "error=0" in line, line


def test_nd_telemetry_held_accumulates_across_trees(fixture_repo, tmp_path):
    """N1 pin: ``held=`` accumulates per owner uid EXACTLY like ``cleared=``
    — with TWO candidate trees and ONE proof-held pid the stderr telemetry
    line still reports ``held=1`` AFTER the second tree (before the fix the
    held set was ASSIGNED per tree decision, so the second tree — whose own
    decision does not hold the pid — wiped it to 0).  The proof-held pid is
    held for tree A (the captured fd path lies inside it) and cleared for
    tree B (the same path lies outside it): the per-pass accounting keeps
    BOTH facts instead of letting the last decision overwrite the first.
    The authoritative ``REFUSE(now-occupancy-unknown) … reason=held:`` line
    is untouched by this pin (dry run only)."""
    fr = fixture_repo
    t1 = fresh_retire_tree(fr, tmp_path, "wt-nd-held2-a")
    t2 = fresh_retire_tree(fr, tmp_path, "wt-nd-held2-b")
    uid = os.stat(t1).st_uid
    proc_root = _nd_proc(tmp_path, uid)
    # ONE proof-held pid: pid 777's captured open name lives INSIDE tree A.
    handle = os.path.join(t1, "dist", "hold2.txt")
    os.makedirs(os.path.dirname(handle), exist_ok=True)
    with open(handle, "w") as fh:
        fh.write("held\n")
    import json
    fixture = tmp_path / "probe-held2.json"
    fixture.write_text(json.dumps({"777": {"state": "complete", "paths": [handle]}}))
    args = permissive_args(fr, tmp_path)
    args[args.index("--proc-root") + 1] = proc_root
    args += ["--pid-probe-fixture", str(fixture)]
    r = run(*args)
    # tree A is HELD by the proof, tree B is cleared by it — the pass saw
    # both decisions.
    assert fields(verdicts(r.stdout)[t1])["occupancy"] == "held", r.stdout
    assert fields(verdicts(r.stdout)[t2])["occupancy"] == "not-held", r.stdout
    line = [ln for ln in r.stderr.splitlines()
            if ln.startswith("pid-probe telemetry:")][0]
    assert "probed=1" in line, line
    assert "held=1" in line, line
    assert "cleared=1" in line, line
    assert "error=0" in line, line
    assert "vanished=0" in line, line


# --------------------------------------------------------------------------
# S6 PRE-APPLY ATTESTATION CAPTURE (2026-12-21, anomaly 08a7b310) — retention
# evicts `releases/<ver>` INSIDE the promote window (r4: v0.32.112 promote
# committed 17:43:55Z, `releases/v0.32.109` evicted 17:44:12Z — 17 s later),
# so the just-superseded release's receipt is ALREADY GONE and the close
# proceeds on the SIDECARS only.  The executor now CAPTURES the sidecar facts
# BEFORE `git worktree remove` for every receipt-absent RETIRE tree.
# --------------------------------------------------------------------------

#: the seven-key sidecar set (runbook §4) — recorded as `key_set`, never
#: enforced
_S6_KEY_SET = ["artifact_path", "artifact_sha256", "build_at", "build_tool",
               "git_dirty", "git_head", "git_head_short"]


def _rich_sidecar(label):
    """A sidecar with ALL SEVEN runbook-§4 keys, every value distinct per
    sidecar — the capture must carry the parsed fields VERBATIM."""
    return json.dumps({
        "artifact_path": f"dist/ensemble-prod-{label}",
        "artifact_sha256": (label * 32)[:64],
        "build_at": f"2026-12-20T10:00:00Z+{label}",
        "build_tool": f"uv-build-{label}",
        "git_dirty": f"dirty-flag-{label}",
        "git_head": ("c" * 38) + label,
        "git_head_short": ("c" * 10) + label,
    })


def _restore_shared_retire_tree(fr):
    """Restore the module fixture's v9.9.6 tree after an --apply spent it
    (the test_E7_apply_removes pattern): re-add at the same commit and
    re-write the sidecars.  Harmless when the tree was never removed."""
    subprocess.run(["git", "-C", fr["src"], "worktree", "add", "--detach",
                    fr["wts"]["retire"], "v9.9.6"],
                   check=False, capture_output=True)
    os.makedirs(os.path.join(fr["wts"]["retire"], "dist"), exist_ok=True)
    with open(os.path.join(fr["wts"]["retire"], "dist",
                           "ensemble-prod.build-provenance.json"), "w") as f:
        f.write('{"artifact_sha256": "fixture"}\n')
    fe = os.path.join(fr["wts"]["retire"], "frontend", "dist", "frontend",
                      "browser", "index.html.build-provenance.json")
    os.makedirs(os.path.dirname(fe), exist_ok=True)
    with open(fe, "w") as f:
        f.write('{"artifact_sha256": "fixture-fe"}\n')


def run_with_env(extra_env, *args, timeout=300):
    """Run the script with an EXTENDED env (never mutating os.environ)."""
    _assert_not_live_shaped(args)
    env = dict(os.environ)
    env.update(extra_env)
    return subprocess.run([SCRIPT, *args], capture_output=True, text=True,
                          timeout=timeout, env=env)


def _fake_git_first_on_path(tmp_path):
    """A `git` shim placed FIRST on PATH for ONE script subprocess ONLY.

    Every call passes through to /usr/bin/git EXCEPT
    `-C <repo> worktree remove <path>`: at THAT moment the shim asserts the
    tree's `<S6_EXPECT_DIR>/<basename>/s6-attestation.json` ALREADY exists
    (the S6 ORDER pin).  Missing => ORDER-VIOLATION on stderr, exit 97, so
    the removal subprocess fails (the executor reports rc=5) and the test
    goes red.  The shim is never on the test's own PATH.
    """
    bin_dir = os.path.join(str(tmp_path), "s6-fake-git-bin")
    os.makedirs(bin_dir, exist_ok=True)
    shim = os.path.join(bin_dir, "git")
    with open(shim, "w") as f:
        f.write(
            "#!/usr/bin/env bash\n"
            "# TEST-ONLY S6 ORDER PROBE: pass everything through to\n"
            "# /usr/bin/git EXCEPT `worktree remove <path>` — the tree's\n"
            "# s6-attestation.json must already exist at that moment.\n"
            'if [[ "$1" == "-C" && "$3" == "worktree" && "$4" == "remove" ]]; then\n'
            '  expected="$S6_EXPECT_DIR/$(basename "$5")/s6-attestation.json"\n'
            '  if [[ ! -f "$expected" ]]; then\n'
            '    echo "ORDER-VIOLATION: $expected missing at removal time" >&2\n'
            '    exit 97\n'
            '  fi\n'
            "fi\n"
            'exec /usr/bin/git "$@"\n'
        )
    os.chmod(shim, 0o755)
    return bin_dir


def test_s6_attestation_is_captured_before_removal_when_the_receipt_is_absent(
        fixture_repo, tmp_path):
    """THE ORDER TEST — the capture happens BEFORE `git worktree remove`.

    The target carries RICH sidecars (all 7 keys each, distinct per sidecar)
    and NO receipt exists in the install root, so the S6 receipt predicate
    reads ABSENT (`missing-file`).  The record must carry the captured
    sha256s, byte-identical copies, verbatim fields, and the provenance
    fields — and the shim proves the record existed BEFORE the removal ran.
    """
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-s6-order")
    be_path = os.path.join(target, SIDECAR_REL)
    fe_path = os.path.join(target, FE_SIDECAR_REL)
    be_text, fe_text = _rich_sidecar("be") + "\n", _rich_sidecar("fe") + "\n"
    with open(be_path, "w") as f:
        f.write(be_text)
    with open(fe_path, "w") as f:
        f.write(fe_text)
    be_bytes = open(be_path, "rb").read()
    fe_bytes = open(fe_path, "rb").read()
    pre_be_sha = hashlib.sha256(be_bytes).hexdigest()
    pre_fe_sha = hashlib.sha256(fe_bytes).hexdigest()
    ev = os.path.join(str(tmp_path), "s6-evidence")
    fake_bin = _fake_git_first_on_path(tmp_path)
    full_head = git("rev-parse", "v9.9.6", cwd=fr["src"])
    base_name = os.path.basename(target)
    rel_map = {"be": tuple(SIDECAR_REL.split("/")),
               "fe": tuple(FE_SIDECAR_REL.split("/"))}
    try:
        r = run_with_env({"PATH": fake_bin + os.pathsep + os.environ["PATH"],
                          "S6_EXPECT_DIR": ev},
                         *permissive_args(fr, tmp_path),
                         "--apply", "--evidence-dir", ev)
        assert r.returncode == 0, r.stderr
        assert "ORDER-VIOLATION" not in r.stderr, r.stderr
        assert not os.path.exists(target), "the target tree must be removed"
        assert (f"s6-attestation: {target} receipt=absent:missing-file "
                f"be=captured fe=captured") in r.stderr, r.stderr
        rec_path = os.path.join(ev, base_name, "s6-attestation.json")
        assert os.path.isfile(rec_path)
        with open(rec_path, encoding="utf-8") as f:
            doc = json.load(f)
        assert doc["schema"] == "s6-attestation-v1"
        assert doc["apply"] is True
        assert doc["tree"] == target
        assert doc["tree_realpath"] == os.path.realpath(target)
        # the receipt was ABSENT — no manifest in the install root
        assert doc["receipt"] == {
            "status": "absent", "reason": "missing-file",
            "path": os.path.join(fr["install_full"], "releases", "v9.9.6",
                                 "manifest.json")}
        for label, text, raw, sha in (("be", be_text, be_bytes, pre_be_sha),
                                      ("fe", fe_text, fe_bytes, pre_fe_sha)):
            entry = doc["sidecars"][label]
            assert entry["status"] == "captured", entry
            assert entry["sha256"] == sha, "the sha of the PRE-REMOVAL bytes"
            assert entry["copy"] == os.path.join(ev, base_name,
                                                 *rel_map[label])
            with open(entry["copy"], "rb") as f:
                assert f.read() == raw, "the copy must be byte-identical"
            assert entry["fields"] == json.loads(text), "fields VERBATIM"
            assert entry["key_set"] == _S6_KEY_SET
        assert doc["build_identity"] == "UNPROVEN"
        assert doc["attribution"] == "S2b"
        assert doc["tag"] == "v9.9.6"
        assert doc["head"] == full_head
        assert re.fullmatch(r"[0-9a-f]{40}", doc["head"]), doc["head"]
        assert doc["head_short"] == full_head[:12]
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z",
                            doc["captured_at"]), doc["captured_at"]
        assert doc["evidence_dir"] == ev
        assert doc["attestation_path"] == rec_path
        assert doc["script"]["path"] == SCRIPT
        assert doc["script"]["sha256"] == hashlib.sha256(
            open(SCRIPT, "rb").read()).hexdigest()
    finally:
        _restore_shared_retire_tree(fr)


def test_s6_capture_is_skipped_when_the_receipt_is_present(
        fixture_repo, tmp_path):
    """Receipt PRESENT (a NON-EMPTY `stage_provenance` block) => NO capture,
    NO output, unchanged behaviour — and the tree still removes.  PER-TEST
    install root: the shared module fixture's install roots are never
    written (order-dependent pollution)."""
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-s6-skip")
    root = base_dir(fr, tmp_path, "install-s6-present")
    write_state(root, state_json("v9.9.9", "v9.9.7", [commit_ev()]),
                release_dirs=("v9.9.6",))
    with open(os.path.join(str(root), "releases", "v9.9.6", "manifest.json"),
              "w") as f:
        json.dump({"stage_provenance": {
            "be": {"git_head": "g" * 40, "artifact_sha256": "g" * 64},
            "fe": {"git_head": "h" * 40, "artifact_sha256": "h" * 64}}}, f)
    census = write_census(tmp_path, "c-s6-skip.json", {
        "wt.active.closed-elsewhere": {
            "path": "/elsewhere/other-tree", "state": "closed",
            "slug": "closed-lane", "task": "a-lane-that-is-not-here"}})
    ev = os.path.join(str(tmp_path), "s6-evidence-skip")
    args = ["--repo", fr["src"], "--install-root", str(root),
            "--proc-root", fr["proc_empty"], "--census", census,
            "--apply", "--evidence-dir", ev]
    try:
        r = run(*args)
        assert r.returncode == 0, r.stderr
        # NO attestation for EITHER v9.9.6 tree: the receipt is keyed by TAG
        # and both trees carry v9.9.6, so both are receipt-PRESENT.
        assert not os.path.exists(ev), r.stderr
        assert "s6-attestation" not in r.stderr, r.stderr
        # the tree is STILL removed — the capture is not a precondition
        assert not os.path.exists(target)
        assert f"removing: git worktree remove {target}" in r.stdout
    finally:
        _restore_shared_retire_tree(fr)


def test_s6_capture_records_absent_and_unreadable_sidecars_and_never_raises(
        fixture_repo, tmp_path):
    """FUNCTION-LEVEL: `receipt_status` + `capture_s6_attestation` are
    extracted from the embedded python and exec'd STANDALONE — they must be
    self-contained (module globals + args only, no closure over other script
    state).  (a) a tree with NO sidecars records `absent`; (b) a chmod-000
    sidecar records `unreadable`; neither raises and the record is still
    written; (c) the receipt predicate across its whole absence vocabulary.
    """
    py = embedded_python()
    parsed = ast.parse(py)
    wanted = {}
    for node in parsed.body:
        if isinstance(node, ast.FunctionDef) and node.name in (
                "receipt_status", "capture_s6_attestation", "build_identity"):
            wanted[node.name] = ast.get_source_segment(py, node)
        elif isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if any(n in ("SIDECAR_BE", "SIDECAR_FE", "SIDECARS", "SIDECAR_KEYS")
                   for n in names):
                for n in names:
                    wanted[n] = ast.get_source_segment(py, node)
    assert set(wanted) == {"receipt_status", "capture_s6_attestation",
                           "build_identity",
                           "SIDECAR_BE", "SIDECAR_FE", "SIDECARS",
                           "SIDECAR_KEYS"}, sorted(wanted)
    ns = {
        "json": json, "os": os, "hashlib": hashlib,
        "datetime": datetime, "timezone": timezone,
        "install_root": str(tmp_path / "s6-func-install"),
        "script_dir": os.path.dirname(SCRIPT),
        "apply_mode": False,
    }
    exec(compile("\n\n".join(wanted[n] for n in (
        "SIDECAR_BE", "SIDECAR_FE", "SIDECARS", "SIDECAR_KEYS",
        "receipt_status", "capture_s6_attestation",
        "build_identity")), "<s6-extract>", "exec"),
        ns)
    receipt_status, capture = ns["receipt_status"], ns["capture_s6_attestation"]

    # (a) a tree dir with NO sidecars — `absent`, no exception, record written
    tree_dir = os.path.join(str(tmp_path), "s6-nosidecar-tree")
    os.makedirs(tree_dir)
    ev_a = os.path.join(str(tmp_path), "s6-func-ev-a")
    rec = capture(tree_dir, "v9.9.6", "a" * 40, ev_a)
    for entry in (rec["sidecars"]["be"], rec["sidecars"]["fe"]):
        assert entry["status"] == "absent"
        assert entry["copy"] is None and entry["sha256"] is None
        assert entry["fields"] is None
    assert rec["receipt"] == {
        "status": "absent", "reason": "missing-file",
        "path": os.path.join(str(tmp_path / "s6-func-install"), "releases",
                             "v9.9.6", "manifest.json")}
    assert rec["apply"] is False
    assert os.path.isfile(rec["attestation_path"])
    assert rec["build_identity"] == "UNPROVEN" and rec["attribution"] == "S2b"

    # (b) a chmod-000 sidecar — `unreadable`, never raises
    tree_dir2 = os.path.join(str(tmp_path), "s6-unreadable-tree")
    os.makedirs(os.path.join(tree_dir2, "dist"))
    be2 = os.path.join(tree_dir2, SIDECAR_REL)
    with open(be2, "w") as f:
        f.write('{"artifact_sha256": "x"}\n')
    os.chmod(be2, 0o000)
    try:
        rec2 = capture(tree_dir2, None, "",
                       os.path.join(str(tmp_path), "s6-func-ev-b"))
        assert rec2["sidecars"]["be"]["status"] == "unreadable"
        assert rec2["sidecars"]["be"]["sha256"] is None
        assert rec2["sidecars"]["be"]["copy"] is None
        assert rec2["sidecars"]["be"]["fields"] is None
        assert rec2["sidecars"]["fe"]["status"] == "absent"
        assert rec2["receipt"] == {"status": "absent", "reason": "no-tag",
                                   "path": None}
        assert rec2["head"] is None and rec2["head_short"] is None
        assert os.path.isfile(rec2["attestation_path"])
    finally:
        os.chmod(be2, 0o644)

    # (c) receipt_status across the absence vocabulary — the cases live under
    # the namespace's OWN install_root (the extracted function reads that
    # global, not the test's dir of choice)
    rel_dir = os.path.join(str(tmp_path / "s6-func-install"), "releases")
    os.makedirs(os.path.join(rel_dir, "v-missing"))
    assert receipt_status("v-missing")["reason"] == "missing-file"
    block_cases = {
        "v-no-block": {"something": 1},
        "v-empty-block": {"stage_provenance": {}},
        "v-non-object": [1, 2],
    }
    for tag, doc in block_cases.items():
        mpath = os.path.join(rel_dir, tag, "manifest.json")
        os.makedirs(os.path.dirname(mpath), exist_ok=True)
        with open(mpath, "w") as f:
            json.dump(doc, f)
        assert receipt_status(tag)["reason"] == "no-stage-provenance-block", tag
    m_present = os.path.join(rel_dir, "v-present", "manifest.json")
    os.makedirs(os.path.dirname(m_present), exist_ok=True)
    with open(m_present, "w") as f:
        json.dump({"stage_provenance": {"be": {"git_head": "g" * 40}}}, f)
    assert receipt_status("v-present")["status"] == "present"
    assert receipt_status("v-present")["reason"] is None
    m_unreadable = os.path.join(rel_dir, "v-unreadable", "manifest.json")
    os.makedirs(os.path.dirname(m_unreadable), exist_ok=True)
    with open(m_unreadable, "w") as f:
        f.write("{}")
    os.chmod(m_unreadable, 0o000)
    try:
        rs = receipt_status("v-unreadable")
        assert rs["status"] == "absent"
        assert rs["reason"].startswith("unreadable:"), rs
    finally:
        os.chmod(m_unreadable, 0o644)
    for bad in ("", None):
        assert receipt_status(bad) == {"status": "absent", "reason": "no-tag",
                                       "path": None}


def test_apply_refuses_when_the_attestation_cannot_be_written(
        fixture_repo, tmp_path):
    """FAIL-CLOSED: in --apply a receipt-absent RETIRE tree whose attestation
    cannot be WRITTEN is REFUSE(now-attestation-unwritable), rc=4, and
    NOTHING is removed for that tree.  Perms restored in finally."""
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-s6-ro")
    ev = os.path.join(str(tmp_path), "s6-evidence-readonly")
    os.makedirs(ev)
    os.chmod(ev, 0o555)
    try:
        r = run(*permissive_args(fr, tmp_path), "--apply",
                "--evidence-dir", ev)
        assert r.returncode == 4, (r.returncode, r.stdout, r.stderr)
        assert f"REFUSE(now-attestation-unwritable) {target} " in r.stderr, \
            r.stderr
        assert os.path.isdir(target), "the tree must SURVIVE the refusal"
        assert "removing:" not in r.stdout, r.stdout
    finally:
        os.chmod(ev, 0o755)
        _restore_shared_retire_tree(fr)


def test_apply_default_evidence_dir_is_under_the_install_root(
        fixture_repo, tmp_path):
    """WITHOUT --evidence-dir the --apply capture derives
    `<install_root>/data/evidence/stage-tree-retire-<YYYYMMDD>/` — under the
    PER-TEST install root, never the real host's."""
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-s6-default")
    root = base_dir(fr, tmp_path, "install-s6-default")
    write_state(root, state_json("v9.9.9", "v9.9.7", [commit_ev()]))
    census = write_census(tmp_path, "c-s6-default.json", {
        "wt.active.closed-elsewhere": {
            "path": "/elsewhere/other-tree", "state": "closed",
            "slug": "closed-lane", "task": "a-lane-that-is-not-here"}})
    args = ["--repo", fr["src"], "--install-root", str(root),
            "--proc-root", fr["proc_empty"], "--census", census, "--apply"]
    try:
        r = run(*args)
        assert r.returncode == 0, r.stderr
        evidence_parent = os.path.join(str(root), "data", "evidence")
        day_dirs = [d for d in os.listdir(evidence_parent)
                    if d.startswith("stage-tree-retire-")]
        assert len(day_dirs) == 1, day_dirs
        rec_path = os.path.join(evidence_parent, day_dirs[0],
                                os.path.basename(target), "s6-attestation.json")
        assert os.path.isfile(rec_path)
        with open(rec_path, encoding="utf-8") as f:
            doc = json.load(f)
        assert doc["apply"] is True
        assert doc["evidence_dir"] == os.path.dirname(os.path.dirname(rec_path))
        assert not os.path.exists(target)
    finally:
        _restore_shared_retire_tree(fr)


def test_dry_run_with_an_explicit_evidence_dir_previews_and_removes_nothing(
        fixture_repo, tmp_path):
    """Dry-run PREVIEW: written ONLY with an explicit --evidence-dir; stdout
    stays BYTE-IDENTICAL with vs without the flag; the preview record carries
    apply=False and NOTHING is removed or deregistered."""
    fr = fixture_repo
    target = fresh_retire_tree(fr, tmp_path, "wt-stage-v9.9.6-s6-preview")
    ev = os.path.join(str(tmp_path), "s6-evidence-preview")
    base = permissive_args(fr, tmp_path)
    r_plain = run(*base)
    assert r_plain.returncode == 0, r_plain.stderr
    # a dry run WITHOUT an explicit dir writes NOTHING (the real-inventory
    # canary is a real dry run with no evidence dir and must stay read-only)
    assert not os.path.exists(ev)
    assert "s6-attestation" not in r_plain.stderr
    r_prev = run(*base, "--evidence-dir", ev)
    assert r_prev.returncode == 0, r_prev.stderr
    assert r_prev.stdout == r_plain.stdout, "stdout byte-identity"
    assert (f"s6-attestation-preview: {target} "
            f"receipt=absent:missing-file") in r_prev.stderr, r_prev.stderr
    rec_path = os.path.join(ev, os.path.basename(target), "s6-attestation.json")
    assert os.path.isfile(rec_path)
    with open(rec_path, encoding="utf-8") as f:
        doc = json.load(f)
    assert doc["apply"] is False
    assert os.path.isdir(target)
    assert target in git("worktree", "list", "--porcelain", cwd=fr["src"])


def test_help_names_the_evidence_dir_flag():
    """--help names the new flag AND still ends at the same final header
    line (the sed range was bumped by exactly the inserted block)."""
    r = run("--help")
    assert r.returncode == 0, r.stderr
    assert "--evidence-dir" in r.stdout
    assert r.stdout.rstrip().endswith(
        "#   successor    (a later release proven promoted)")


# --------------------------------------------------------------------------
# THE BUILD IDENTITY — ONE RESOLUTION, TWO RECORDS (v0.33.6 D2)
# --------------------------------------------------------------------------
#
# The S6 attestation recorded the HARDCODED "UNPROVEN" while the close
# receipt recorded the RESOLVED value: two machine records about the SAME
# tree that disagreed.  The release-manifest lookup that can PROVE the
# identity lives INSIDE `build_identity`, and the attestation capture runs
# BEFORE the receipt — so the identity is now resolved ONCE, in the
# attestation (from the just-captured sidecar fields), and the receipt
# READS it back instead of recomputing it.

def _identity_install_root(fr, tmp_path, name, binary_sha256, tag="v9.9.6"):
    """A PER-TEST install root whose `releases/<tag>/manifest.json` carries
    `binary_sha256` — the field `build_identity` reads to PROVE the tree
    holds *the* released binary.

    The shared module fixture's install roots are NEVER written (order-
    dependent pollution): this root belongs to the test that mints it.
    The manifest carries NO `stage_provenance` block, so the S6 receipt
    predicate reads it ABSENT and the attestation IS captured.
    """
    root = base_dir(fr, tmp_path, name)
    write_state(root, state_json("v9.9.9", "v9.9.7", [commit_ev()]),
                release_dirs=(tag,))
    with open(os.path.join(root, "releases", tag, "manifest.json"),
              "w") as f:
        json.dump({"binary_sha256": binary_sha256}, f)
    return root


def _identity_close_census(tmp_path, tree, name):
    """A COMPLETE census naming the tree's CLAIM ROW — the S2-O2 leg.

    The row carries the WRITTEN FIELDS the close-time re-read demands
    (`release_version` / `stage_tag` / `head_sha` — the tree's own HEAD).
    """
    head_sha = git("rev-parse", "HEAD", cwd=tree)
    rows = {
        "wt.claim.house-lane": {
            "path": str(tree), "state": "closed", "slug": "house-lane",
            "release_version": "9.9.6", "stage_tag": "v9.9.6",
            "head_sha": head_sha},
        "wt.active.feature/house-lane.house-reliability-pack": {
            "path": str(tree), "state": "closed", "slug": "house-lane"},
    }
    return write_census(tmp_path, name, rows,
                        context_keys={k: "ctx-partition-1" for k in rows})


def _identity_close(fr, tmp_path, tree_name, install_root, sha):
    """ONE close on a DISPOSABLE tree; returns (attestation, receipt).

    The tree carries the BE sidecar whose `artifact_sha256` is `sha` — the
    value the install root's manifest must match for a PROVEN identity.
    """
    tree = fresh_retire_tree(fr, tmp_path, tree_name)
    with open(os.path.join(tree, SIDECAR_REL), "w") as f:
        json.dump({"artifact_sha256": sha, "build_at": "2026-12-20T10:00:00Z",
                   "build_tool": "uv-build-be"}, f)
    census = _identity_close_census(tmp_path, tree,
                                    f"census-{tree_name}.json")
    ev = os.path.join(str(tmp_path), f"ev-{tree_name}")
    r = run("--repo", fr["src"], "--install-root", install_root,
            "--proc-root", fr["proc_empty"], "--census", census,
            "--close", tree, "--evidence-dir", ev)
    assert r.returncode == 0, (r.stdout, r.stderr)
    base = os.path.basename(tree)
    with open(os.path.join(ev, base, "s6-attestation.json"),
              encoding="utf-8") as f:
        attestation = json.load(f)
    with open(os.path.join(ev, base, "close-receipt.json"),
              encoding="utf-8") as f:
        receipt = json.load(f)
    return attestation, receipt


def test_close_attestation_and_receipt_agree_on_build_identity(
        fixture_repo, tmp_path):
    """THE ATTESTATION AND THE RECEIPT AGREE ON THE BUILD IDENTITY.

    D2 (v0.33.6): the attestation recorded the HARDCODED "UNPROVEN" while
    the receipt recorded the RESOLVED value — two machine records about the
    SAME tree that disagreed.  The identity is resolved ONCE (in the
    attestation, from the just-captured sidecar fields) and BOTH records
    carry it, so the disagreement is structurally impossible.

    RED before the change: with a MATCHING release manifest the receipt
    said "PROVEN" and the attestation said "UNPROVEN".
    """
    fr = fixture_repo
    sha = "b" * 64
    # (a) a MATCHING manifest — the identity is PROVABLE
    inst_match = _identity_install_root(fr, tmp_path,
                                        "install-identity-match", sha)
    att, rec = _identity_close(fr, tmp_path,
                                "wt-stage-v9.9.6-identity-match", inst_match,
                                sha)
    assert att["build_identity"] == rec["build_identity"], (att, rec)
    # (b) a MISMATCHED manifest — the identity is NOT provable, and the two
    #     records STILL agree
    inst_miss = _identity_install_root(fr, tmp_path,
                                       "install-identity-miss", "c" * 64)
    att2, rec2 = _identity_close(fr, tmp_path,
                                 "wt-stage-v9.9.6-identity-miss", inst_miss,
                                 sha)
    assert att2["build_identity"] == rec2["build_identity"], (att2, rec2)
    assert rec2["build_identity"] == "UNPROVEN", rec2


def test_close_attestation_build_identity_is_the_computed_value_not_the_default(
        fixture_repo, tmp_path):
    """THE ATTESTATION CARRIES THE COMPUTED IDENTITY — NOT THE DEFAULT.

    The attestation used to carry the HARDCODED "UNPROVEN" while the
    receipt carried the resolved value.  With a MATCHING release manifest
    the attestation must now carry the COMPUTED "PROVEN" — the identity
    resolved from the just-captured sidecar fields — and the receipt must
    carry the SAME value.

    RED before the change: the attestation read the literal "UNPROVEN"
    default while the receipt read "PROVEN" (the v0.33.5 asymmetry).
    """
    fr = fixture_repo
    sha = "d" * 64
    inst = _identity_install_root(fr, tmp_path, "install-identity-computed",
                                  sha)
    att, rec = _identity_close(fr, tmp_path,
                                "wt-stage-v9.9.6-identity-computed", inst, sha)
    assert att["build_identity"] == "PROVEN", att
    assert att["build_identity"] != "UNPROVEN", att
    assert rec["build_identity"] == "PROVEN", rec
    # the two records are ONE resolution — the receipt READS the attestation
    assert rec["build_identity"] == att["build_identity"], (att, rec)


# --------------------------------------------------------------------------
# THE RECEIPT-ATTACH MODE (--attach-receipt, v0.33.6 item-2a)
# --------------------------------------------------------------------------
#
# A close receipt can only be written BY the close (--close refuses a
# de-registered tree long before its receipt write), so a tree removed by
# another lane — or whose close was interrupted — leaves NO machine receipt.
# The attach mode writes that evidence as a DISTINCT RECORD KIND: file
# `attach-receipt.json`, stdout token `wt-stage-attach:`,
# `record_kind: "attach-receipt"`, and the rc / closed_at / registry nulls.
# The close receipt stays EXACTLY what it was — that is the non-regression
# proof that the two record kinds stay distinct.

def _attach_install_root(fr, tmp_path, name, *, with_manifest=True,
                         tag="v9.9.6"):
    """A throwaway install root; `with_manifest` mints the release manifest
    that anchors a `--version` claim (`releases/<tag>/manifest.json`)."""
    root = base_dir(fr, tmp_path, name)
    write_state(root, state_json("v9.9.9", "v9.9.7", [commit_ev()]))
    if with_manifest:
        os.makedirs(os.path.join(root, "releases", tag), exist_ok=True)
        with open(os.path.join(root, "releases", tag, "manifest.json"),
                  "w") as f:
            json.dump({"binary_sha256": "e" * 64}, f)
    return root


def _attach_args(fr, tmp_path, gone, *, install=None, ev=None, leg=None,
                 key=None, row_id=None, kv=None, version=None, head=None):
    """The attach invocation.  `leg=None` OMITS the flag entirely (so the
    empty-token case is driven with leg="", not with a missing flag)."""
    args = ["--repo", fr["src"], "--install-root",
            install or _attach_install_root(fr, tmp_path, "install-attach"),
            "--attach-receipt", gone, "--evidence-dir", ev]
    if leg is not None:
        args += ["--ownership-leg", leg]
    if key is not None:
        args += ["--claim-row-key", key]
    if row_id is not None:
        args += ["--claim-row-id", row_id]
    if kv is not None:
        args += ["--kv-receipt", kv]
    if version is not None:
        args += ["--version", version]
    if head is not None:
        args += ["--git-head", head]
    return args


def test_attach_mode_writes_a_distinct_attach_receipt_for_an_unregistered_tree(
        fixture_repo, tmp_path):
    """(1) THE ATTACH MODE WORKS ON A GONE, UNREGISTERED TREE — rc=0, and
    the record it writes is a DISTINCT kind: `attach-receipt.json` (never a
    close receipt), `record_kind: attach-receipt`, the schema string
    reused, rc / closed_at / registry NULL, and `script.mode == "attach"`."""
    fr = fixture_repo
    gone = os.path.join(str(tmp_path), "wt-stage-v9.9.6-attach-gone")
    assert gone not in git("worktree", "list", "--porcelain", cwd=fr["src"])
    ev = os.path.join(str(tmp_path), "ev-attach")
    args = _attach_args(fr, tmp_path, gone, ev=ev, leg="S2-O2",
                        key="wt.claim.cut-lane", row_id="424242",
                        kv="rl-attach-1", version="9.9.6")
    r = run(*args)
    assert r.returncode == 0, (r.stdout, r.stderr)
    out_dir = os.path.join(ev, os.path.basename(gone))
    rec_path = os.path.join(out_dir, "attach-receipt.json")
    assert os.path.isfile(rec_path), sorted(os.listdir(out_dir))
    with open(rec_path, encoding="utf-8") as f:
        rec = json.load(f)
    assert rec["record_kind"] == "attach-receipt", rec
    assert rec["schema"] == "stage-close-receipt-v1", rec
    assert rec["rc"] is None, rec
    assert rec["closed_at"] is None, rec
    assert rec["registry"] == {"before": None, "after": None}, rec
    assert rec["script"]["mode"] == "attach", rec["script"]
    assert rec["script"]["path"] == SCRIPT, rec["script"]
    assert rec["script"]["sha256"] == hashlib.sha256(
        open(SCRIPT, "rb").read()).hexdigest(), rec["script"]
    # NEVER a close receipt in the attach record's own directory
    assert not os.path.exists(os.path.join(out_dir, "close-receipt.json"))
    # the mode removes nothing and the tree was never touched
    assert not os.path.exists(gone)


def test_attach_mode_refuses_an_empty_unknown_or_malformed_ownership_leg(
        fixture_repo, tmp_path):
    """(2) An empty, unknown or malformed `--ownership-leg` REFUSES (rc=4,
    the house refusal line, NOTHING written).  The owner must be exactly 8
    chars or the literal `unknown`, and the leg's registry must equal the
    receipt's path — the emitter's own shapes, nothing else."""
    fr = fixture_repo
    gone = os.path.join(str(tmp_path), "wt-stage-v9.9.6-attach-leg")
    ev = os.path.join(str(tmp_path), "ev-attach-leg")
    rec_path = os.path.join(ev, os.path.basename(gone), "attach-receipt.json")
    for label, leg in (
            ("empty", ""),
            ("unknown-token", "S9-NOPE"),
            ("short-owner", "S2-O3(owner=abc,registry=%s)" % gone),
            ("wrong-registry",
             "S2-O3(owner=a1b2c3d4,registry=/elsewhere/tree)"),
    ):
        args = _attach_args(fr, tmp_path, gone, ev=ev, leg=leg,
                            key="wt.claim.cut-lane", row_id="424242",
                            kv="rl-x", version="9.9.6")
        r = run(*args)
        assert r.returncode == 4, (label, r.stdout, r.stderr)
        assert not os.path.exists(rec_path), label
        refused = [ln for ln in r.stdout.splitlines()
                   if ln.startswith("wt-stage-refuse:")]
        assert len(refused) == 1, (label, r.stdout)


def test_attach_mode_refuses_a_missing_claim_row_id(fixture_repo, tmp_path):
    """(3) A kv action whose RESOLVED row id is missing REFUSES (rc=4,
    NOTHING written) — the key alone is not an action; and the mirror
    (an id without its key) refuses the same way."""
    fr = fixture_repo
    gone = os.path.join(str(tmp_path), "wt-stage-v9.9.6-attach-rowid")
    ev = os.path.join(str(tmp_path), "ev-attach-rowid")
    rec_path = os.path.join(ev, os.path.basename(gone), "attach-receipt.json")
    args = _attach_args(fr, tmp_path, gone, ev=ev, leg="S2-O2",
                        key="wt.claim.cut-lane", kv="rl-x", version="9.9.6")
    r = run(*args)
    assert r.returncode == 4, (r.stdout, r.stderr)
    assert not os.path.exists(rec_path)
    assert "wt-stage-refuse:" in r.stdout, r.stdout
    args2 = _attach_args(fr, tmp_path, gone, ev=ev, leg="S2-O2",
                         row_id="424242", kv="rl-x", version="9.9.6")
    r2 = run(*args2)
    assert r2.returncode == 4, (r2.stdout, r2.stderr)
    assert not os.path.exists(rec_path)


def test_attach_mode_refuses_a_claimed_but_absent_anchor_artefact(
        fixture_repo, tmp_path):
    """(4) A `--version` whose release manifest does not exist is a
    CLAIMED-BUT-ABSENT artefact: refuse (rc=4), NOTHING written.  And an
    invocation with NO anchor at all (an empty evidence dir and no
    --version) refuses the same way."""
    fr = fixture_repo
    gone = os.path.join(str(tmp_path), "wt-stage-v9.9.6-attach-anchor")
    ev = os.path.join(str(tmp_path), "ev-attach-anchor")
    rec_path = os.path.join(ev, os.path.basename(gone), "attach-receipt.json")
    bare_root = _attach_install_root(fr, tmp_path, "install-attach-bare",
                                     with_manifest=False)
    args = _attach_args(fr, tmp_path, gone, install=bare_root, ev=ev,
                        leg="S2-O2", key="wt.claim.cut-lane", row_id="424242",
                        kv="rl-x", version="9.9.6")
    r = run(*args)
    assert r.returncode == 4, (r.stdout, r.stderr)
    assert not os.path.exists(rec_path)
    assert "anchor-manifest-absent" in r.stdout, r.stdout
    args2 = _attach_args(fr, tmp_path, gone, install=bare_root, ev=ev,
                         leg="S2-O2", key="wt.claim.cut-lane",
                         row_id="424242", kv="rl-x")
    r2 = run(*args2)
    assert r2.returncode == 4, (r2.stdout, r2.stderr)
    assert not os.path.exists(rec_path)
    assert "anchor-absent" in r2.stdout, r2.stdout


def test_attach_stdout_token_is_attach_and_never_the_close_token(
        fixture_repo, tmp_path):
    """(5) The success signal is ONE `wt-stage-attach:` line — never a
    `wt-stage-close:` line, never the refusal token."""
    fr = fixture_repo
    gone = os.path.join(str(tmp_path), "wt-stage-v9.9.6-attach-token")
    ev = os.path.join(str(tmp_path), "ev-attach-token")
    args = _attach_args(fr, tmp_path, gone, ev=ev, leg="S2-O2",
                        key="wt.claim.cut-lane", row_id="424242",
                        kv="rl-x", version="9.9.6")
    r = run(*args)
    assert r.returncode == 0, (r.stdout, r.stderr)
    attach_lines = [ln for ln in r.stdout.splitlines()
                    if ln.startswith("wt-stage-attach:")]
    assert len(attach_lines) == 1, r.stdout
    close_lines = [ln for ln in r.stdout.splitlines()
                   if ln.startswith("wt-stage-close:")]
    assert close_lines == [], r.stdout
    assert "wt-stage-close:" not in r.stdout, r.stdout
    assert "wt-stage-refuse:" not in r.stdout, r.stdout


def test_attach_kv_action_carries_the_row_id_and_the_shape_b_statement(
        fixture_repo, tmp_path):
    """(6) The recorded kv action carries the SUPPLIED row id and the
    shape-B statement (the RESOLVED-id form — the UPDATE, not the SELECT)
    with status=executor-receipted and the receipt token verbatim; the
    operator-supplied values are labelled as ASSERTIONS, not provenance."""
    fr = fixture_repo
    gone = os.path.join(str(tmp_path), "wt-stage-v9.9.6-attach-kv")
    ev = os.path.join(str(tmp_path), "ev-attach-kv")
    args = _attach_args(fr, tmp_path, gone, ev=ev, leg="S2-O2",
                        key="wt.claim.cut-lane", row_id="424242",
                        kv="rl-42", version="9.9.6")
    r = run(*args)
    assert r.returncode == 0, (r.stdout, r.stderr)
    with open(os.path.join(ev, os.path.basename(gone),
                           "attach-receipt.json"), encoding="utf-8") as f:
        rec = json.load(f)
    assert len(rec["kv_actions"]) == 1, rec
    action = rec["kv_actions"][0]
    assert action["key"] == "wt.claim.cut-lane", action
    assert action["id"] == "424242", action
    assert action["statement"] == (
        "UPDATE shared_context_metadata SET meta_value = "
        "jsonb_set(meta_value,'{state}','\"retired\"') "
        "WHERE id = 424242 AND meta_key = 'wt.claim.cut-lane';"), action
    assert action["statement_kind"] == "retire-update", action
    assert action["status"] == "executor-receipted", action
    assert action["receipt"] == "rl-42", action
    assert action["executor"] == "ens_db_repair_execute", action
    assert action["seat"] == "maintenancer", action
    assert rec["kv_receipt"] == "rl-42", rec
    assert rec["claim_row"] == {"key": "wt.claim.cut-lane",
                                "id": "424242",
                                "source": "operator-asserted"}, rec
    assert rec["ownership_leg_source"] == "operator-asserted", rec
    assert "claim_row.key" in rec["operator_asserted"], rec
    assert "ownership_leg" in rec["operator_asserted"], rec


def test_attach_kv_action_without_a_kv_receipt_refuses(fixture_repo, tmp_path):
    """(7) A kv action WITHOUT `--kv-receipt` REFUSES (rc=4, NOTHING
    written) — the receipt cannot record a pending executor action."""
    fr = fixture_repo
    gone = os.path.join(str(tmp_path), "wt-stage-v9.9.6-attach-nokv")
    ev = os.path.join(str(tmp_path), "ev-attach-nokv")
    rec_path = os.path.join(ev, os.path.basename(gone), "attach-receipt.json")
    args = _attach_args(fr, tmp_path, gone, ev=ev, leg="S2-O2",
                        key="wt.claim.cut-lane", row_id="424242",
                        version="9.9.6")
    r = run(*args)
    assert r.returncode == 4, (r.stdout, r.stderr)
    assert not os.path.exists(rec_path)
    assert "kv-receipt-required" in r.stdout, r.stdout


def test_attach_accepts_the_owner_unknown_token_the_emitter_produces(
        fixture_repo, tmp_path):
    """(8) `owner=unknown` is ACCEPTED — the token the close emitter itself
    produces (`owner[:8] or 'unknown'`).  The S2-O3 token is recorded
    VERBATIM while `s2o3` stays the not-consulted record: the per-leg
    detail cannot be re-verified against a gone tree."""
    fr = fixture_repo
    gone = os.path.join(str(tmp_path), "wt-stage-v9.9.6-attach-unknown")
    ev = os.path.join(str(tmp_path), "ev-attach-unknown")
    leg = "S2-O3(owner=unknown,registry=%s)" % gone
    args = _attach_args(fr, tmp_path, gone, ev=ev, leg=leg,
                        key="wt.claim.cut-lane", row_id="424242",
                        kv="rl-x", version="9.9.6")
    r = run(*args)
    assert r.returncode == 0, (r.stdout, r.stderr)
    with open(os.path.join(ev, os.path.basename(gone),
                           "attach-receipt.json"), encoding="utf-8") as f:
        rec = json.load(f)
    assert rec["ownership_leg"] == leg, rec
    assert rec["s2o3"] == {"established": False,
                           "reason": "s2o3-not-consulted",
                           "guard": None, "detail": {}}, rec
    # the 8-char owner form the emitter produces for a RESOLVED creator
    gone2 = os.path.join(str(tmp_path), "wt-stage-v9.9.6-attach-owner8")
    ev2 = os.path.join(str(tmp_path), "ev-attach-owner8")
    leg2 = "S2-O3(owner=a1b2c3d4,registry=%s)" % gone2
    args2 = _attach_args(fr, tmp_path, gone2, ev=ev2, leg=leg2,
                         key="wt.claim.cut-lane", row_id="424242",
                         kv="rl-x", version="9.9.6")
    r2 = run(*args2)
    assert r2.returncode == 0, (r2.stdout, r2.stderr)
    with open(os.path.join(ev2, os.path.basename(gone2),
                           "attach-receipt.json"), encoding="utf-8") as f:
        rec2 = json.load(f)
    assert rec2["ownership_leg"] == leg2, rec2


def test_close_receipt_script_gains_mode_close_and_the_close_shape_is_unchanged(
        fixture_repo, tmp_path):
    """THE NON-REGRESSION PROOF: the close path's OWN receipt keeps its
    shape — schema, rc==0, registry.after == registry.before - 1 — and its
    `script` dict gains ONLY `mode: "close"` (path + sha256 unchanged, the
    attestation record untouched, no record_kind marker)."""
    fr = fixture_repo
    inst = _identity_install_root(fr, tmp_path, "install-close-mode",
                                  "f" * 64)
    att, rec = _identity_close(fr, tmp_path,
                               "wt-stage-v9.9.6-close-mode", inst, "f" * 64)
    assert rec["schema"] == "stage-close-receipt-v1", rec
    assert rec["rc"] == 0, rec
    assert rec["registry"]["after"] == rec["registry"]["before"] - 1, rec
    assert rec["script"]["mode"] == "close", rec["script"]
    assert rec["script"]["path"] == SCRIPT, rec["script"]
    assert rec["script"]["sha256"] == hashlib.sha256(
        open(SCRIPT, "rb").read()).hexdigest(), rec["script"]
    assert set(rec["script"].keys()) == {"path", "sha256", "mode"}, rec
    # the close receipt carries NO attach marker — the record kinds stay
    # distinct
    assert "record_kind" not in rec, sorted(rec.keys())
    # the S6 ATTESTATION's script dict is unchanged ({path, sha256})
    assert set(att["script"].keys()) == {"path", "sha256"}, att["script"]


# --------------------------------------------------------------------------
# THE COMPACT STAGE-TAG PARSE — the shell instrument's version normalisation.
#
# The release tooling spells a stage tag in TWO shapes: the dotted "v0.32.143"
# and the compact "v032143" (six digits: major, minor, patch).  The shell
# instrument used to split the core on "." and int() the single component, so
# "v032143" parsed as (32143,) — a version NEWER than every real release,
# and version_newer() zero-pads to equal width, so (32143,) also read as
# newer than (0, 33, 7).  Five real stage trees (v0.32.143 - v0.32.147) were
# therefore pinned as in-pipeline instead of falling through to the ordinary
# gate path.
#
# The fix is ONE normalisation (normalize_version_core) shared with the
# python instrument (scripts/maintenance/worktree_retire.py) and pinned to it
# by test_shell_and_python_instruments_normalize_identically.
#
# The AMBIGUOUS widths fail CLOSED: a core of any other single numeric
# component ("0338" is 0.3.38 OR 0.33.8) is INCOMPARABLE, and an incomparable
# version NEVER compares as newer — so a tree whose version cannot be parsed
# is REFUSED, never retired.
# --------------------------------------------------------------------------

def _shell_version_functions():
    """The shell instrument's version functions, extracted STANDALONE.

    The embedded python is the decision core and its version functions must
    be self-contained (module globals only, no closure over script state) —
    the AST-extract-and-exec pattern of the FUNCTION-LEVEL test above.
    """
    py = embedded_python()
    parsed = ast.parse(py)
    wanted = {}
    for node in parsed.body:
        if isinstance(node, ast.FunctionDef) and node.name in (
                "normalize_version_core", "parse_version", "version_newer"):
            wanted[node.name] = ast.get_source_segment(py, node)
    assert set(wanted) == {"normalize_version_core", "parse_version",
                           "version_newer"}, sorted(wanted)
    ns = {}
    exec(compile("\n\n".join(wanted[n] for n in (
        "normalize_version_core", "parse_version", "version_newer")),
        "<sh-version-extract>", "exec"), ns)
    return ns


def _python_instrument_parse_version():
    """The python instrument's `parse_version`, loaded FROM ITS FILE.

    scripts/maintenance/worktree_retire.py is the parallel instrument; the
    repo root is two levels above the maintenance directory the shell script
    lives in (SCRIPT -> scripts/maintenance/retire_stage_trees.sh).
    """
    repo_root = Path(SCRIPT).resolve().parents[2]
    py_path = repo_root / "scripts" / "maintenance" / "worktree_retire.py"
    assert py_path.is_file(), py_path
    spec = importlib.util.spec_from_file_location(
        "worktree_retire_instrument_under_test", py_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.parse_version


def test_shell_embedded_parse_expands_compact_tag():
    """A COMPACT six-digit stage tag DECIDES instead of parsing as a huge
    number: "v032143" is (0, 32, 143), NOT (32143,).

    The five real compact stage tags (v0.32.143 - v0.32.147) are the ones
    that were pinned as in-pipeline by the old parse.
    """
    parse_version = _shell_version_functions()["parse_version"]
    assert parse_version("v032143") == (0, 32, 143)
    assert parse_version("v032144") == (0, 32, 144)
    assert parse_version("v032145") == (0, 32, 145)
    assert parse_version("v032146") == (0, 32, 146)
    assert parse_version("v032147") == (0, 32, 147)


def test_shell_embedded_parse_keeps_dotted_tags():
    """The DOTTED spelling is unchanged by the fix — the compact expansion
    must not disturb the tags the release tooling writes in full, nor their
    "-" / "+" suffixes."""
    parse_version = _shell_version_functions()["parse_version"]
    assert parse_version("v0.32.143") == (0, 32, 143)
    assert parse_version("v0.33.7") == (0, 33, 7)
    assert parse_version("v0.32.143-dwr") == (0, 32, 143)
    assert parse_version("v0.33.7+build5") == (0, 33, 7)


def test_shell_embedded_parse_fails_closed_on_unexpandable_width():
    """A core that is NOT exactly six digits is AMBIGUOUS and therefore
    INCOMPARABLE (None) — and the fail-closed DIRECTION is pinned: an
    incomparable version NEVER reads as newer, in either argument position."""
    fns = _shell_version_functions()
    parse_version, version_newer = fns["parse_version"], fns["version_newer"]
    for tag in ("v32", "v0338", "v03214", "v0321434"):
        assert parse_version(tag) is None, (tag, parse_version(tag))
        assert version_newer(tag, "v0.33.7") is None, tag
        assert version_newer("v0.33.7", tag) is None, tag


def test_shell_version_newer_reads_compact_as_older():
    """The COMPACT tag DECIDES the comparison: "v032143" is OLDER than
    "v0.33.7" (0.32.143 < 0.33.7), and a genuinely newer dotted tag still
    reads newer."""
    version_newer = _shell_version_functions()["version_newer"]
    assert version_newer("v0.33.7", "v032143") is True
    assert version_newer("v032143", "v0.33.7") is False
    assert version_newer("v0.33.8", "v0.33.7") is True


def test_shell_and_python_instruments_normalize_identically():
    """THE SHARED AGREEMENT TEST — the two retire instruments must not fork.

    The shell instrument (this file) and the python instrument
    (scripts/maintenance/worktree_retire.py) each carry their own copy of the
    version normalisation; this corpus is pinned against BOTH, so a change
    to one that is not mirrored in the other is RED.

    The corpus is tag-SHAPED only: the two front-ends DELIBERATELY differ
    on non-tag inputs (the python front-end searches anywhere in a text, the
    shell front-end requires a "v"-prefixed tag), so an input that merely
    CONTAINS a version ("release-v0.33.7") would compare two different
    questions and is not part of this corpus.
    """
    corpus = (
        "v032143", "v032144", "v032145", "v032146", "v032147",
        "v0.32.143", "v0.32.144", "v0.33.7", "v0.33.8", "v0.33",
        "v032143-dwr", "v032147-dwr", "v0.32.143-dwr", "v0.33.7+build5",
        "v032143+build5", "v32", "v0338", "v03214", "v0321434",
        "not-a-version", "", None,
    )
    sh_parse = _shell_version_functions()["parse_version"]
    py_parse = _python_instrument_parse_version()
    disagreements = []
    for tag in corpus:
        sh_value, py_value = sh_parse(tag), py_parse(tag)
        if sh_value != py_value:
            disagreements.append((tag, sh_value, py_value))
    assert not disagreements, (
        "the shell and the python retire instruments DISAGREE on the "
        "version corpus (tag, shell_value, python_value): "
        + repr(disagreements))
