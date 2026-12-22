#!/usr/bin/env python3
"""``stage_tree_retention`` — the Emperor's 24 h stage-tree retention rule, executable.

The Emperor ruled (2026-12-21) that a BUILD HOST keeps a stage tree for 24 h
and no longer; past that only the LIVE release's tree and the
staged-but-not-yet-promoted trees survive.  Rollback trees are NOT kept
(rollback uses the INSTALLED payload).  The rule was executed by hand twice on
2026-12-21 (``/home/nea/reclaim-archive/stage-tree-purge-20261221/RECEIPT.txt``
+ ``MANIFEST.sha256``); this runner automates those two passes.

It deliberately BYPASSES the S1-S6 Close Gate tooling
(``scripts/maintenance/worktree_retire.py``) that the rule ignores on build
hosts ("delete fast, no deep gate checks").  The ``/proc`` cwd idiom is reused;
that module is NOT imported.  SCOPE: BUILD HOSTS ONLY — the gate is
``<install-root>/releases/state.json`` exists AND a directory named
``ensemble-src-wt-stage-*`` sits next to ``<repo>``; anything else prints
``not-a-build-host`` and exits 0 having touched NOTHING.  DEFAULT = DRY-RUN
(the plan is printed as ``WOULD-DELETE`` lines with ``archived=0``; nothing is
deleted, nothing is written ANYWHERE); ``--apply`` executes the plan and writes
the archive + receipt as it decides.  EXIT CODES: 0 = the pass completed (even
with nothing to delete); 1 = a step could not complete (unparseable journal,
incomplete keep-set, archive failure, removal failure).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

#: Every git / subprocess call is bounded; a hung git must not hang the lane.
GIT_TIMEOUT = 120.0
#: The Emperor's retention window: a tree younger than this is kept.
RETENTION_HOURS = 24.0
#: The only tree-name pattern this runner may ever touch.
STAGE_PREFIX = "ensemble-src-wt-stage-"
#: The archive directory prefix (matches the manual passes: ``...-20261221``).
ARCHIVE_PREFIX = "stage-tree-purge-"
#: ``git worktree prune --expire`` window.  OUR registrations are already
#: reaped by ``worktree remove``; the expiry protects a FOREIGN actor's
#: orphaned registration younger than the window (the 2026-12-01 rule that
#: forbids an eageless prune in a reclaim lane as silent evidence loss).
PRUNE_EXPIRE = "1.week.ago"

DEFAULT_INSTALL_ROOT = "/home/nea/agents-ensemble"
DEFAULT_REPO = "/home/nea/ensemble-src"
DEFAULT_ARCHIVE_ROOT = "/home/nea/reclaim-archive"

EXIT_OK = 0
EXIT_INCOMPLETE = 1

#: ``vX.Y.Z`` — the only version shape this runner compares.
VER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
#: ``release v0.32.126 staged at /home/nea/agents-ensemble/releases/v0.32.126``
STAGED_RE = re.compile(r"release\s+(\S+)\s+staged\s+at\b")


class JournalError(Exception):
    """The release journal is unparseable — the keep-set is unknowable."""


# -- process / git plumbing ------------------------------------------------
def run(cmd, timeout: float = GIT_TIMEOUT):
    """Run ``cmd``; return ``(rc, stdout, stderr)`` (text).

    ``rc is None`` means the command could not run at all (timeout / missing
    executable) — callers treat that as UNKNOWN, never as success.
    """
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "", f"TIMEOUT after {timeout}s"
    except (FileNotFoundError, OSError) as exc:  # pragma: no cover - env dependent
        return None, "", f"exec-error: {exc}"
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def run_bytes(cmd, timeout: float = GIT_TIMEOUT):
    """Run ``cmd``; return ``(rc, stdout, stderr)`` as BYTES.

    Needed wherever git emits raw path bytes (``status -z``): a text-mode
    decode would mangle a non-UTF-8 path before ``os.fsdecode`` sees it.
    """
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, b"", f"TIMEOUT after {timeout}s".encode()
    except (FileNotFoundError, OSError) as exc:  # pragma: no cover - env dependent
        return None, b"", f"exec-error: {exc}".encode()
    return proc.returncode, proc.stdout or b"", proc.stderr or b""


def git(cwd, *args, timeout: float = GIT_TIMEOUT):
    """``git -C <cwd> <args>`` (text) — every call is bounded and returns an rc."""
    return run(["git", "-C", str(cwd), *[str(a) for a in args]], timeout=timeout)


def git_bytes(cwd, *args, timeout: float = GIT_TIMEOUT):
    """``git -C <cwd> <args>`` with RAW byte output."""
    return run_bytes(["git", "-C", str(cwd), *[str(a) for a in args]], timeout=timeout)


def version_key(text):
    """``v0.32.126`` -> ``(0, 32, 126)``; ``None`` when unparsable."""
    match = VER_RE.match((text or "").strip())
    return tuple(int(g) for g in match.groups()) if match else None


def head_info(tree):
    """``(sha, commit_epoch)`` for the tree HEAD; ``(None, None)`` on failure.

    The commit TIME is the source age — never the filesystem mtime.
    """
    rc, out, _err = git(tree, "log", "-1", "--format=%H %ct", "HEAD")
    if rc != 0:
        return None, None
    parts = out.strip().split()
    sha = parts[0] if parts else None
    epoch = None
    if len(parts) > 1:
        try:
            epoch = int(parts[1])
        except ValueError:
            epoch = None
    return sha, epoch


def rev_parse_commit(repo, version):
    """``git -C <repo> rev-parse <version>^{commit}`` or ``None``."""
    rc, out, _err = git(repo, "rev-parse", "--verify", "--quiet", f"{version}^{{commit}}")
    text = out.strip()
    return text if rc == 0 and text else None


def registered_worktrees(repo):
    """``(paths, error)`` — the canonical repo's registered worktrees."""
    rc, out, err = git(repo, "worktree", "list", "--porcelain")
    if rc != 0:
        return None, err.strip() or f"rc={rc}"
    paths = [line[len("worktree "):].strip()
             for line in out.splitlines() if line.startswith("worktree ")]
    return paths, None


def head_reachable(repo, head):
    """``(reachable, error)`` — is ``head`` contained in ANY ref of the repo?"""
    if not head:
        return False, "no-head"
    rc, out, err = git(repo, "for-each-ref", "--contains", head)
    if rc != 0:
        return False, err.strip() or f"rc={rc}"
    return bool(out.strip()), None


def _ref_pairs(cwd, pattern):
    """``([(refname, objectname)], error)`` for one ``for-each-ref`` pattern."""
    rc, out, err = git(cwd, "for-each-ref", pattern, "--format=%(objectname)%09%(refname)")
    if rc != 0:
        return None, err.strip() or f"rc={rc}"
    pairs = []
    for line in out.splitlines():
        sha, _sep, ref = line.partition("\t")
        if sha.strip() and ref.strip():
            pairs.append((ref.strip(), sha.strip()))
    return pairs, None


def local_only_tips(tree, repo):
    """``(offenders, error)`` for a STANDALONE CLONE's candidate set.

    Candidates: every ``refs/heads/*`` tip, ``HEAD``, ``refs/stash`` (when
    present) and every ``refs/tags/*`` tip peeled to its commit (a tag OBJECT
    whose sha is itself a remote-ref sha also passes).  Each candidate must be
    (a) a sha found under ``refs/remotes/`` (the clone's or the canonical
    repo's) or (b) an ancestor of canonical ``origin/latest``.  Anything else
    is an offender: the clone holds objects ``origin/latest`` cannot reach.
    """
    remote_shas = set()
    for cwd in (tree, repo):
        pairs, err = _ref_pairs(cwd, "refs/remotes/")
        if err is not None:
            return None, f"remotes of {cwd}: {err}"
        remote_shas.update(sha for _ref, sha in pairs)
    candidates = []  # (label, test_sha, alternate_sha)
    heads, err = _ref_pairs(tree, "refs/heads/")
    if err is not None:
        return None, err
    candidates += [(ref, sha, None) for ref, sha in heads]
    for label in ("HEAD", "refs/stash"):
        rc, out, _e = git(tree, "rev-parse", "--verify", "--quiet", label)
        if rc == 0 and out.strip():
            candidates.append((label, out.strip(), None))
    rc, out, err = git(tree, "for-each-ref", "refs/tags/",
                       "--format=%(objectname)%09%(*objectname)%09%(refname)")
    if rc != 0:
        return None, (err.strip() or f"rc={rc}")
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        obj, peeled, ref = parts[0].strip(), parts[1].strip(), parts[2].strip()
        candidates.append((ref, peeled or obj, obj))
    offenders = []
    for label, sha, alternate in candidates:
        if sha in remote_shas or (alternate and alternate in remote_shas):
            continue
        rc, _o, _e = git(repo, "merge-base", "--is-ancestor", sha, "origin/latest")
        if rc != 0:
            offenders.append(label)
    return offenders, None


# -- the /proc cwd census (the worktree_retire idiom, in-process) -----------
def scan_proc_cwds():
    """``(rows, unreadable)`` — ``(pid, realpath)`` for every readable cwd.

    Own pid excluded; ``(deleted)`` targets dropped; unreadable entries are
    COUNTED (non-blocking) and reported in the receipt.
    """
    rows = []
    unreadable = 0
    try:
        entries = os.listdir("/proc")
    except OSError:
        return rows, unreadable
    own = os.getpid()
    for name in entries:
        if not name.isdigit():
            continue
        pid = int(name)
        if pid == own:
            continue
        try:
            link = os.readlink(os.path.join("/proc", name, "cwd"))
        except (FileNotFoundError, ProcessLookupError):
            continue
        except OSError:
            unreadable += 1
            continue
        if link.endswith(" (deleted)"):
            continue
        try:
            rows.append((pid, os.path.realpath(link)))
        except OSError:  # pragma: no cover - defensive
            rows.append((pid, link))
    return rows, unreadable


def cwd_inside(rows, tree_real):
    """True when a process cwd is AT or UNDER ``tree_real`` (boundary anchored)."""
    prefix = tree_real.rstrip("/") + "/"
    return any(cwd == tree_real or cwd.startswith(prefix) for _pid, cwd in rows)


# -- journal -> keep-set ----------------------------------------------------
def _events_of(payload):
    if isinstance(payload, list):
        return [e for e in payload if isinstance(e, dict)]
    if isinstance(payload, dict):
        hist = payload.get("history")
        if isinstance(hist, list):
            return [e for e in hist if isinstance(e, dict)]
    return []


def staged_versions(events):
    """The set of release versions that carry a ``staged`` event."""
    found = set()
    for event in events:
        if event.get("event") != "staged":
            continue
        detail = event.get("detail")
        if not isinstance(detail, str):
            continue
        match = STAGED_RE.search(detail)
        if match:
            found.add(match.group(1))
    return found


def load_journal(install_root):
    """``(current, previous, staged_versions, history_problems)``.

    ``staged`` events are collected from ``state.json`` AND from the rotated
    ``releases/journal-history/*.json`` archives (history rotation evicts old
    events out of the live list).  ``history_problems`` is a list of
    ``(path, reason)``: an unreadable / empty / unparsable archive leaves the
    keep-set INCOMPLETE and must never read as an authoritative plan.
    """
    state_path = install_root / "releases" / "state.json"
    try:
        raw = state_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise JournalError(f"state.json unreadable: {exc}") from exc
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise JournalError(f"state.json is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise JournalError("state.json is not a JSON object")
    current = payload.get("current")
    if not isinstance(current, str) or not current.strip():
        raise JournalError("state.json has no usable 'current' (string)")
    previous = payload.get("previous")
    if not isinstance(previous, str) or not previous.strip():
        previous = None
    staged = staged_versions(_events_of(payload))
    problems = []
    hist_dir = install_root / "releases" / "journal-history"
    if hist_dir.is_dir():
        for path in sorted(hist_dir.glob("*.json")):
            try:
                blob = path.read_bytes()
            except OSError as exc:
                problems.append((str(path), f"unreadable: {exc}"))
                continue
            if not blob.strip():
                problems.append((str(path), "0-byte" if not blob else "blank"))
                continue
            try:
                archived = json.loads(blob.decode("utf-8", "replace"))
            except ValueError as exc:
                problems.append((str(path), f"unparsable: {exc}"))
                continue
            if not (isinstance(archived, list)
                    or (isinstance(archived, dict)
                        and isinstance(archived.get("history"), list))):
                problems.append((str(path), "unexpected-shape"))
                continue
            staged |= staged_versions(_events_of(archived))
    return current, previous, staged, problems


def keep_set(current, staged):
    """The set of version tokens whose tree is KEPT.

    Kept: the live release (``current``) and every ``staged`` version NEWER
    than ``current`` (an unparsable version is kept — conservative).
    ``previous`` is deliberately NOT kept: rollback uses the installed payload.
    """
    cur_key = version_key(current)
    keep = {current}
    for version in staged:
        key = version_key(version)
        if key is None:
            keep.add(version)
        elif cur_key is None or key > cur_key:
            keep.add(version)
    return keep


# -- filesystem helpers -----------------------------------------------------
def dir_size(path):
    """Total bytes under ``path`` — stdlib walk, lstat sizes, no symlink follow."""
    total = 0
    stack = [str(path)]
    while stack:
        current = stack.pop()
        try:
            entries = list(os.scandir(current))
        except OSError:
            continue
        for entry in entries:
            try:
                info = os.lstat(entry.path)
            except OSError:
                continue
            total += info.st_size
            if stat.S_ISDIR(info.st_mode):
                stack.append(entry.path)
    return total


def dirty_paths(tree):
    """``(paths, error)`` from ``git status --porcelain -z -uall``.

    ``-z`` gives literal NUL-terminated paths (no C-quoting, so non-ASCII and
    quoted names survive); ``-uall`` lists every untracked FILE instead of
    collapsing a directory to ``?? dir/``.  Per record ``xy=rec[:2]`` and
    ``path=rec[3:]``; for a rename/copy (``xy[0]`` in RC) the NEXT record is the
    ORIGINAL path and is consumed (the DESTINATION is the live file).
    """
    rc, out, err = git_bytes(tree, "status", "--porcelain", "-z", "-uall")
    if rc != 0:
        return None, os.fsdecode(err).strip() or f"rc={rc}"
    records = [rec for rec in out.split(b"\x00") if rec]
    paths = []
    index = 0
    while index < len(records):
        rec = records[index]
        if rec[:1] in (b"R", b"C"):
            index += 1  # the original path record belongs to this rename/copy
        path = rec[3:] if len(rec) > 3 else b""
        if path:
            paths.append(os.fsdecode(path))
        index += 1
    return paths, None


def _copy_and_hash(src, dst):
    """Copy ``src`` -> ``dst``; return the sha256 hex of the preserved bytes.

    A symlink is preserved AS a link (its target string hashed) — never
    followed, so the archive cannot pull bytes from outside the tree.
    """
    if os.path.islink(src):
        target = os.readlink(src)
        if os.path.lexists(dst):
            os.unlink(dst)
        os.symlink(target, dst)
        return hashlib.sha256(os.fsencode(target)).hexdigest()
    digest = hashlib.sha256()
    with open(src, "rb") as reader, open(dst, "wb") as writer:
        while True:
            chunk = reader.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            writer.write(chunk)
    return digest.hexdigest()


def archive_tree(tree, day_dir, name):
    """``(count, error)`` — archive the tree's dirty files under ``day_dir``.

    Layout: ``<day_dir>/<tree-name>/<relative-path>``.  Manifest lines are
    ``<sha256>  <tree-name>/<relative-path>`` (the reference format); the
    manifest is fsync'd before this returns, so the RECEIPT line that follows
    it never claims an archive that is not on disk.
    """
    paths, error = dirty_paths(tree)
    if error:
        return 0, f"status-failed: {error}"
    targets = [rel for rel in (paths or []) if os.path.lexists(tree / rel)]
    if not targets:
        return 0, None
    lines = []
    try:
        for rel in targets:
            dst = day_dir / name / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            digest = _copy_and_hash(tree / rel, dst)
            lines.append(f"{digest}  {name}/{rel}")
    except OSError as exc:
        return 0, f"copy-failed: {exc}"
    try:
        day_dir.mkdir(parents=True, exist_ok=True)
        with (day_dir / "MANIFEST.sha256").open("a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    except OSError as exc:
        return 0, f"manifest-write-failed: {exc}"
    return len(targets), None


# -- removal ----------------------------------------------------------------
def removal_guards_ok(tree, repo):
    """Re-assert the containment guards right before every removal."""
    if tree.parent != repo.parent:
        return False, "guard-parent-mismatch"
    if not tree.name.startswith(STAGE_PREFIX):
        return False, "guard-name-mismatch"
    if os.path.realpath(tree) == os.path.realpath(repo):
        return False, "guard-is-canonical-repo"
    return True, None


def remove_tree(tree, repo, registered):
    """``(ok, reason)`` — remove the tree.  ``ok`` means the tree is GONE."""
    ok, reason = removal_guards_ok(tree, repo)
    if not ok:
        return False, reason
    if registered:
        rc, _out, err = git(repo, "worktree", "remove", "--force", str(tree))
        if rc != 0:
            rc, _out, err = git(repo, "worktree", "remove", "--force", "--force", str(tree))
        if rc != 0:
            detail = (err or "").strip().replace("\n", " ")[:120]
            return False, f"worktree-remove-failed rc={rc} {detail}".strip()
        return True, None
    if not (tree / ".git").is_dir():
        return False, "not-a-standalone-clone"
    try:
        shutil.rmtree(tree)
    except OSError as exc:
        return False, f"rmtree-failed: {exc}"
    return True, None


# -- receipt ----------------------------------------------------------------
class Receipt:
    """Apply-mode receipt: every line hits the disk (flush + fsync) as decided.

    A pass that dies mid-way must still leave the lines for the trees it
    already touched; buffering the receipt to the end of the pass would lose
    exactly the evidence a crash makes valuable.
    """

    def __init__(self, path, enabled):
        self.path = path
        self.enabled = enabled

    def append(self, *lines):
        """Append + fsync; True when written (or disabled), False on an OSError."""
        if not self.enabled:
            return True
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
        except OSError:
            return False
        return True


def tree_line(record):
    """The one-line receipt form of a tree verdict."""
    age = "none" if record["age_h"] is None else f"{record['age_h']:.1f}"
    head = (record["head"] or "none")[:8]
    line = (
        f"{record['verdict']} {record['name']} reason={record['reason']} "
        f"head={head} age_h={age} bytes={record['bytes']} "
        f"registered={record['registered']} archived={record['archived']} "
        f"would_archive={record['would_archive']}"
    )
    if record.get("offenders"):
        line += f" offenders={','.join(record['offenders'][:3])}"
    return line


def df_bytes(path="/"):
    """Available bytes on the filesystem holding ``path``."""
    info = os.statvfs(path)
    return int(info.f_bavail) * int(info.f_frsize)


def _iso(moment):
    """Timezone-aware UTC ISO-8601 with a trailing Z."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# -- the per-tree decision --------------------------------------------------
def evaluate_tree(tree, ctx):
    """Decide one tree's fate -> ``(record, action)``.

    ``action`` is one of ``keep`` / ``skip`` / ``skip-incomplete`` / ``delete``.
    """
    name = tree.name
    tree_real = os.path.realpath(tree)
    sha, epoch = head_info(tree)
    age_h = None if epoch is None else max(0.0, (ctx["now"] - epoch) / 3600.0)
    record = {
        "verdict": "SKIPPED", "name": name, "reason": "", "head": sha,
        "age_h": age_h, "bytes": dir_size(tree),
        "registered": tree_real in ctx["registered_set"], "archived": 0,
        "would_archive": 0, "offenders": [], "path": str(tree),
    }
    # Attribution: basename suffix OR HEAD == canonical ``V^{commit}``.
    versions = set()
    if name.startswith(STAGE_PREFIX):
        versions.add(name[len(STAGE_PREFIX):])
    if sha and sha in ctx["keep_shas"]:
        versions.add(ctx["keep_shas"][sha])
    kept_by = versions & ctx["keep"]
    if kept_by:
        record["verdict"] = "KEPT"
        record["reason"] = ("live-current" if ctx["current"] in kept_by
                            else "staged-newer-than-live")
        return record, "keep"
    if age_h is not None and age_h < RETENTION_HOURS:
        record["verdict"] = "KEPT"
        record["reason"] = "under-24h"
        return record, "keep"
    if age_h is None:
        record["reason"] = "age-unknown"  # git failure -> fail closed
        return record, "skip"
    if ctx["wt_error"]:
        record["reason"] = "worktree-list-failed"
        return record, "skip-incomplete"
    if cwd_inside(ctx["proc_rows"], tree_real):
        record["reason"] = "cwd-in-use"
        return record, "skip"
    if not head_reachable(ctx["repo"], sha)[0]:
        record["reason"] = "unreachable-head"
        return record, "skip"
    if not record["registered"]:
        offenders, tips_error = local_only_tips(tree, ctx["repo"])
        if tips_error is not None:
            record["reason"] = f"local-only-tips-unknown: {tips_error}"
            return record, "skip"
        if offenders:
            record["reason"] = "local-only-tips"
            record["offenders"] = offenders
            return record, "skip"
    planned, status_error = dirty_paths(tree)
    if status_error is not None:
        record["reason"] = "status-failed"
        return record, "skip-incomplete"
    record["would_archive"] = len([p for p in (planned or [])
                                   if os.path.lexists(tree / p)])
    return record, "delete"


# -- main --------------------------------------------------------------------
def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="stage_tree_retention",
        description=(
            "Emperor's 24 h stage-tree retention rule — build hosts only. "
            "DEFAULT is a dry-run: the plan is printed, nothing is deleted "
            "and nothing is written.  --apply executes the plan."
        ),
    )
    parser.add_argument("--install-root", default=DEFAULT_INSTALL_ROOT,
                        help=f"release install root (default {DEFAULT_INSTALL_ROOT})")
    parser.add_argument("--repo", default=DEFAULT_REPO,
                        help=f"canonical git repo (default {DEFAULT_REPO})")
    parser.add_argument("--archive-root", default=DEFAULT_ARCHIVE_ROOT,
                        help=f"reclaim archive root (default {DEFAULT_ARCHIVE_ROOT})")
    parser.add_argument("--apply", action="store_true",
                        help="execute the plan (default: dry-run — deletes nothing)")
    parser.add_argument("--json", action="store_true",
                        help="emit one JSON object carrying the same fields")
    return parser.parse_args(argv)


def _payload(base, **extra):
    """The JSON payload skeleton (one object, same fields in both modes)."""
    payload = {
        "mode": base["mode"],
        "generated_at": base["generated_at"],
        "install_root": base["install_root"],
        "repo": base["repo"],
        "archive_root": base["archive_root"],
        "trees": [],
        "df_before": base["df_before"],
        "df_after": base["df_before"],
        "freed": 0,
        "rc": EXIT_OK,
    }
    payload.update(extra)
    return payload


def main(argv=None):
    args = parse_args(argv)
    install_root = Path(args.install_root).expanduser()
    repo = Path(args.repo).expanduser()
    archive_root = Path(args.archive_root).expanduser()
    apply_mode = bool(args.apply)
    json_mode = bool(args.json)

    def say(text=""):
        if not json_mode:
            print(text)

    def emit(payload):
        print(json.dumps(payload, indent=2, sort_keys=True))

    started = datetime.now(timezone.utc)
    df_before = df_bytes("/")
    day_dir = archive_root / f"{ARCHIVE_PREFIX}{started.strftime('%Y%m%d')}"
    base = {
        "mode": "apply" if apply_mode else "dry-run",
        "generated_at": _iso(started),
        "install_root": str(install_root),
        "repo": str(repo),
        "archive_root": str(archive_root),
        "df_before": df_before,
    }

    # -- 1. BUILD-HOST GATE -----------------------------------------------
    state_path = install_root / "releases" / "state.json"
    stage_trees = sorted(p for p in repo.parent.glob(f"{STAGE_PREFIX}*") if p.is_dir())
    if not state_path.exists() or not stage_trees:
        say("not-a-build-host")
        if json_mode:
            emit(_payload(base, result="not-a-build-host"))
        return EXIT_OK

    # -- 2. JOURNAL => KEEP-SET -------------------------------------------
    try:
        current, previous, staged, hist_problems = load_journal(install_root)
    except JournalError as exc:
        say(f"journal-unparseable: {exc}")
        say("nothing deleted")
        if json_mode:
            emit(_payload(base, result="journal-unparseable", error=str(exc),
                          rc=EXIT_INCOMPLETE))
        return EXIT_INCOMPLETE

    keep = keep_set(current, staged)
    say(f"mode={base['mode']} current={current} previous={previous}")
    say(f"keep_versions={','.join(sorted(keep))}")
    for path, reason in hist_problems:
        say(f"journal-history-incomplete: {path} ({reason})")

    registered_paths, wt_error = registered_worktrees(repo)
    registered_set = set()
    if registered_paths is not None:
        registered_set = {os.path.realpath(p) for p in registered_paths}
    proc_rows, unreadable_procs = scan_proc_cwds()
    keep_shas = {}
    for version in keep:
        sha = rev_parse_commit(repo, version)
        if sha:
            keep_shas[sha] = version

    ctx = {
        "repo": repo, "now": started.timestamp(), "current": current,
        "keep": keep, "keep_shas": keep_shas, "registered_set": registered_set,
        "proc_rows": proc_rows, "wt_error": wt_error,
    }

    # The apply-mode receipt is written AT DECISION TIME (F6): one open/append/
    # fsync per line, so a crash keeps every line already earned.
    receipt = Receipt(day_dir / "RECEIPT.txt", apply_mode)
    incomplete = bool(hist_problems)
    if apply_mode:
        header = [
            f"pass {base['generated_at']} mode=apply current={current} "
            f"previous={previous} trees={len(stage_trees)} "
            f"keep_versions={','.join(sorted(keep))}"
        ]
        header += [f"journal-history-incomplete: {p} ({r})" for p, r in hist_problems]
        if not receipt.append(*header):
            incomplete = True

    records = []
    registered_removed = 0
    prune_output = None

    for tree in stage_trees:
        record, action = evaluate_tree(tree, ctx)
        if action == "delete" and hist_problems:
            # The keep-set is unknowable: a delete candidate must never read
            # as an authoritative plan (no archive, no removal, rc != 0).
            record["verdict"] = "SKIPPED"
            record["reason"] = "keep-set-incomplete"
            action = "skip"
        if action in ("keep", "skip"):
            say(tree_line(record))
            if not receipt.append(tree_line(record)):
                incomplete = True
            records.append(record)
            continue
        if not apply_mode:
            record["verdict"] = "WOULD-DELETE"  # a plan, never a side effect
            record["reason"] = "retention-24h"
            say(tree_line(record))
            records.append(record)
            continue
        count, arch_error = archive_tree(tree, day_dir, tree.name)
        if arch_error is not None:
            record["verdict"] = "SKIPPED"
            record["reason"] = "archive-failed"
            record["archived"] = 0
            incomplete = True
        else:
            record["archived"] = count
            age = "none" if record["age_h"] is None else f"{record['age_h']:.1f}"
            if not receipt.append(
                    f"ARCHIVED {tree.name} files={count} "
                    f"head={(record['head'] or 'none')[:8]} age_h={age}"):
                incomplete = True
            # F7: the cwd census is re-scanned immediately before the removal.
            fresh_rows, _unreadable = scan_proc_cwds()
            if cwd_inside(fresh_rows, os.path.realpath(tree)):
                record["verdict"] = "SKIPPED"
                record["reason"] = "cwd-in-use"
            else:
                ok, reason = remove_tree(tree, repo, record["registered"])
                if ok:
                    record["verdict"] = "DELETED"
                    record["reason"] = "retention-24h"
                    if record["registered"]:
                        registered_removed += 1
                else:
                    record["verdict"] = "FAILED"
                    record["reason"] = reason or "removal-failed"
                    incomplete = True
        say(tree_line(record))
        if not receipt.append(tree_line(record)):
            incomplete = True
        records.append(record)

    # -- 5. prune (apply mode, exactly once, only after a registered removal)
    if apply_mode and registered_removed >= 1:
        rc, out, err = git(repo, "worktree", "prune", "--verbose",
                          f"--expire={PRUNE_EXPIRE}")
        prune_output = (out or "").strip() or (err or "").strip()
        if rc != 0:
            incomplete = True
        if not receipt.append(f"prune_expire={PRUNE_EXPIRE}",
                              f"prune_output={prune_output or 'none'}"):
            incomplete = True

    df_after = df_bytes("/")
    freed = df_after - df_before
    say(f"df_before={df_before} df_after={df_after} freed={freed}")
    if not receipt.append(f"df_before={df_before} df_after={df_after} freed={freed}"):
        incomplete = True
    if unreadable_procs:
        say(f"unreadable_procs={unreadable_procs}")

    if json_mode:
        emit(_payload(base, result=("journal-history-incomplete" if hist_problems
                                    else "completed"),
                      current=current, previous=previous,
                      keep_versions=sorted(keep),
                      journal_history_problems=[{"path": p, "reason": r}
                                                 for p, r in hist_problems],
                      unreadable_procs=unreadable_procs, trees=records,
                      df_after=df_after, freed=freed, prune_output=prune_output,
                      prune_expire=PRUNE_EXPIRE,
                      rc=EXIT_INCOMPLETE if incomplete else EXIT_OK))

    return EXIT_INCOMPLETE if incomplete else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
