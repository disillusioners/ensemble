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

THE KEEP-SET (what survives the pass)
--------------------------------------
Four rules keep a tree, and every one of them is a KEEP, never a warning:

* ``live-current``      — the live release's tree.
* ``keep-role:staged``  — a release the journal shows STAGED and NOT PROMOTED.
  The label is IDENTICAL to the planner's label
  (``scripts/maintenance/worktree_retire.py``) so planner and gate speak one
  vocabulary.  A staged row is NOT dropped because the release is OLDER than
  the live one: the journal's own events decide, and only a ``promote`` event
  (the journal's promotion record) promotes a version.  A version that is
  named as the DISPLACED release of a forward flip is not promoted by it.
* ``keep-role:quarantined`` — a release the journal's ``quarantined`` set
  names.  The quarantine carries an AGE FLOOR (``QUARANTINE_FLOOR_HOURS``):
  the tree is kept until it is that old, then the quarantine stops pinning it.
* ``held-by-name``      — a tree the HOUSE HOLD MARKERS name.  Markers live in
  ``<repo>/.agents/shared/maintenance/holds/`` (never under /tmp); a marker is
  an explicit NON-documentation file whose structured line is
  ``path: <absolute path>``.  The convention is parsed HERE (the tiny regex
  is copied, not imported — the modules are file-disjoint by contract).

A MISSING or unparsable ``quarantined`` key is a JOURNAL PROBLEM: the
keep-set is incomplete, so the pass deletes NOTHING and exits non-zero
(the same fail-closed path an unreadable journal-history archive takes).

THE SELECTOR
------------
``--tree <absolute path OR basename>`` (repeatable) scopes the population to
the named trees only.  A blanket ``--apply`` with NO selector prints a LOUD
banner naming every tree it is about to delete.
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
#: The QUARANTINE age floor: a quarantined release's tree is kept until it is
#: this old.  The quarantine EXTENDS the 24 h window to 48 h; it does not pin
#: the tree forever (a quarantined tree past the floor falls through to the
#: normal ladder).  NAMED so the rule is readable in the receipt.
QUARANTINE_FLOOR_HOURS = 48.0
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
#: The promote event's TARGET: ``forward flip ... -> v0.33.16 (displaced ...)``.
#: The ARROW is the boundary — the version AFTER it is the release the flip
#: landed ON; the version named as DISPLACED is the one it replaced.
PROMOTE_TARGET_RE = re.compile(r"(?:→|->)\s*(v[0-9A-Za-z][^\s,;()]*)")
#: ``promote v0.33.16 committed`` — the other shape a promote detail takes.
PROMOTE_VERB_RE = re.compile(r"promote\s+(v[0-9A-Za-z][^\s,;()]*)")
#: The hold marker's structured line: ``path: <abs>`` / ``path=<abs>`` (a
#: leading ``held `` is accepted).  COPIED from the house reference
#: implementation (scripts/maintenance/disk_class_tmp_unattended.py) — the
#: modules are file-disjoint by contract, so the tiny regex is duplicated
#: rather than imported.
HELD_LINE_RE = re.compile(r"^\s*(?:held\s+)?path\s*[:=]\s*(\S+)\s*$")

#: The keep-role label for a staged, not-yet-promoted release — IDENTICAL to
#: the planner's label (scripts/maintenance/worktree_retire.py) so the
#: planner and this gate speak ONE vocabulary.
KEEP_ROLE_STAGED = "keep-role:staged"
#: The keep-role label for a quarantined release.
KEEP_ROLE_QUARANTINED = "keep-role:quarantined"
#: The reason a tree earns when a hold marker names it — the house token
#: (scripts/maintenance/disk_class_tmp_unattended.py).
REASON_HELD_BY_NAME = "held-by-name"
#: The keep reasons, strongest first — the strongest match wins the label.
KEEP_REASON_PRIORITY = ("live-current", KEEP_ROLE_STAGED, KEEP_ROLE_QUARANTINED)
#: The house hold-marker directory, relative to the canonical repo.
HOLD_DIR_RELATIVE = (".agents", "shared", "maintenance", "holds")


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


def promote_target(event):
    """The version a ``promote`` event names as its TARGET, or ``None``.

    A ``promote`` event is the journal's PROMOTION record.  The structured
    ``provenance.target`` wins; the detail's arrow ("forward flip via rollback
    vehicle -> v0.33.16 (displaced v0.33.9; ...)") is the fallback, then the
    "promote <tag>" shape.

    THE DISPLACED RELEASE IS NOT THE TARGET: a forward flip names the
    release it landed ON and the release it replaced, and only the FIRST one
    is a promotion.  An event that names no target proves NOTHING — it
    promotes nothing, which keeps the tree (the safe direction).
    """
    provenance = event.get("provenance")
    if isinstance(provenance, dict):
        target = provenance.get("target")
        if isinstance(target, str) and target.strip():
            return target.strip()
    detail = event.get("detail")
    if not isinstance(detail, str):
        return None
    for pattern in (PROMOTE_TARGET_RE, PROMOTE_VERB_RE):
        match = pattern.search(detail)
        if match:
            return match.group(1).strip().rstrip(".,;)")
    return None


def promoted_versions(events):
    """The versions the journal's ``promote`` events name as their target.

    ONLY a ``promote`` event promotes a version.  The journal's other
    promotion-flavoured rows (``commit`` — "promote vX committed" — and
    ``intent_flip``) are NOT read as promotions here: the keep-set this
    runner derives must agree with the close-gate vocabulary, and a staged
    row the journal still carries is a staged row.
    """
    found = set()
    for event in events:
        if str(event.get("event", "")).strip().lower() != "promote":
            continue
        target = promote_target(event)
        if target:
            found.add(target)
    return found


def read_quarantined(payload, state_path):
    """``(quarantined, problem)`` — the journal's quarantine set.

    The key MUST be a LIST of version strings (the journal's own schema —
    ``scripts/upgrade/lib.sh`` writes ``"quarantined": []`` on every journal
    write).  A MISSING or unparsable key is a PROBLEM, never an empty set:
    an unknown quarantine state is NOT the same as "nothing is quarantined",
    and a keep-set that cannot see the quarantine must never read as
    authoritative.
    """
    if "quarantined" not in payload:
        return set(), "quarantined-key-missing"
    raw = payload.get("quarantined")
    if not isinstance(raw, list):
        return set(), "quarantined-not-a-list"
    versions = set()
    for entry in raw:
        if not isinstance(entry, str) or not entry.strip():
            return set(), "quarantined-entry-not-a-version"
        versions.add(entry.strip())
    return versions, None


def load_journal(install_root):
    """``(facts, problems)`` — the journal's keep-set FACTS and its PROBLEMS.

    ``facts`` carries ``current`` / ``previous`` / ``staged`` / ``promoted`` /
    ``quarantined``.  ``problems`` is a list of ``(label, source, reason)``
    triples: an unreadable / empty / unparsable journal-history archive, or
    a missing / unparsable ``quarantined`` key.  ANY problem leaves the
    keep-set INCOMPLETE and must never read as an authoritative plan.

    ``staged`` events are collected from ``state.json`` AND from the rotated
    ``releases/journal-history/*.json`` archives (history rotation evicts old
    events out of the live list).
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
    events = _events_of(payload)
    staged = staged_versions(events)
    promoted = promoted_versions(events)
    quarantined, quarantine_problem = read_quarantined(payload, state_path)
    problems = []
    if quarantine_problem is not None:
        problems.append(
            ("journal-quarantine-incomplete", str(state_path), quarantine_problem))
    hist_dir = install_root / "releases" / "journal-history"
    if hist_dir.is_dir():
        for path in sorted(hist_dir.glob("*.json")):
            try:
                blob = path.read_bytes()
            except OSError as exc:
                problems.append(
                    ("journal-history-incomplete", str(path), f"unreadable: {exc}"))
                continue
            if not blob.strip():
                problems.append(
                    ("journal-history-incomplete", str(path), "0-byte" if not blob else "blank"))
                continue
            try:
                archived = json.loads(blob.decode("utf-8", "replace"))
            except ValueError as exc:
                problems.append(
                    ("journal-history-incomplete", str(path), f"unparsable: {exc}"))
                continue
            if not (isinstance(archived, list)
                    or (isinstance(archived, dict)
                        and isinstance(archived.get("history"), list))):
                problems.append(
                    ("journal-history-incomplete", str(path), "unexpected-shape"))
                continue
            archived_events = _events_of(archived)
            staged |= staged_versions(archived_events)
            promoted |= promoted_versions(archived_events)
    facts = {
        "current": current,
        "previous": previous,
        "staged": staged,
        "promoted": promoted,
        "quarantined": quarantined,
    }
    return facts, problems


def keep_set(current, staged, promoted=(), quarantined=()):
    """``{version: reason}`` — the versions whose stage tree is KEPT.

    * the live release (``current``)      -> ``live-current``
    * staged and NOT promoted             -> ``keep-role:staged``
    * quarantined                         -> ``keep-role:quarantined``

    A staged row is kept whether it is NEWER or OLDER than the live release:
    the journal's own events decide whether a version was PROMOTED, and a
    staged row the journal still carries is a staged row.  ``previous`` is
    deliberately NOT kept: rollback uses the installed payload.
    """
    keep = {}
    if current:
        keep[current] = "live-current"
    for version in staged:
        if version in promoted or version in keep:
            continue
        keep[version] = KEEP_ROLE_STAGED
    for version in quarantined:
        if version in keep:
            continue
        keep[version] = KEEP_ROLE_QUARANTINED
    return keep


def strongest_keep_reason(keep, versions):
    """The strongest keep reason among ``versions`` (see KEEP_REASON_PRIORITY)."""
    reasons = {keep[version] for version in versions if version in keep}
    for reason in KEEP_REASON_PRIORITY:
        if reason in reasons:
            return reason
    return sorted(reasons)[0] if reasons else ""


# -- the house hold markers --------------------------------------------------
def default_hold_dir(repo):
    """The house hold-marker directory: ``<repo>/.agents/shared/maintenance/holds``."""
    return Path(repo).joinpath(*HOLD_DIR_RELATIVE)


def is_documentation_file(path):
    """A README/``.md`` documents the convention; it never asserts a hold."""
    base = os.path.basename(str(path))
    if base.lower().startswith("readme"):
        return True
    return base.lower().endswith(".md")


def extract_held_paths(content):
    """The absolute paths a marker names — STRUCTURED lines only.

    ``path: <abs>`` / ``path=<abs>`` (a leading ``held `` is accepted).  A
    bare path mentioned in PROSE is not a hold.
    """
    out = []
    for line in (content or "").splitlines():
        match = HELD_LINE_RE.match(line)
        if not match:
            continue
        value = match.group(1).strip()
        if value.startswith("/"):
            out.append(value)
    return out


def read_hold_markers(repo):
    """``(held_paths, marker_files)`` — the paths the house hold markers name.

    An ABSENT directory means ZERO holds (not an error).  A marker that
    cannot be read asserts nothing; a marker that names no absolute path
    asserts nothing; a README/``.md`` file is documentation, never a marker.
    """
    held = set()
    files = []
    try:
        entries = sorted(default_hold_dir(repo).iterdir())
    except OSError:
        return held, files
    for entry in entries:
        try:
            if not entry.is_file() or is_documentation_file(entry):
                continue
            content = entry.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        files.append(str(entry))
        for path in extract_held_paths(content):
            held.add(path)
            held.add(os.path.realpath(path))
    return held, files


def tree_is_held(tree, held_paths):
    """True when a hold marker names this tree (exact path, realpath-normalised)."""
    if not held_paths:
        return False
    real = os.path.realpath(tree)
    return real in held_paths or str(tree) in held_paths


# -- the per-tree selector ---------------------------------------------------
def selector_matches(selector, tree):
    """True when a ``--tree`` selector names this tree.

    An ABSOLUTE selector matches by path (realpath, both sides); a bare
    selector matches by BASENAME.
    """
    selector = str(selector).strip()
    if not selector:
        return False
    if os.path.isabs(selector):
        return os.path.realpath(selector) == os.path.realpath(tree)
    return selector == tree.name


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
    # THE HOUSE HOLD MARKERS come FIRST: an explicit operator assertion is
    # the strongest keep reason, and it must be visible in the receipt.
    if tree_is_held(tree, ctx["held_paths"]):
        record["verdict"] = "KEPT"
        record["reason"] = REASON_HELD_BY_NAME
        return record, "keep"
    kept_by = versions & set(ctx["keep"])
    if kept_by:
        reason = strongest_keep_reason(ctx["keep"], kept_by)
        if reason != KEEP_ROLE_QUARANTINED or (
                age_h is not None and age_h < QUARANTINE_FLOOR_HOURS):
            record["verdict"] = "KEPT"
            record["reason"] = reason
            return record, "keep"
        # The quarantine's age floor has expired: the quarantine stops
        # pinning the tree and it falls through to the normal ladder.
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
    parser.add_argument("--tree", action="append", default=[], metavar="PATH_OR_NAME",
                        help=("scope the pass to the named tree(s) — an absolute path "
                              "or a basename (repeatable).  A blanket --apply with NO "
                              "selector prints a loud banner naming the trees it "
                              "deletes."))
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
    selectors = [str(item).strip() for item in (args.tree or []) if str(item).strip()]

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
        facts, problems = load_journal(install_root)
    except JournalError as exc:
        say(f"journal-unparseable: {exc}")
        say("nothing deleted")
        if json_mode:
            emit(_payload(base, result="journal-unparseable", error=str(exc),
                          rc=EXIT_INCOMPLETE))
        return EXIT_INCOMPLETE

    current = facts["current"]
    previous = facts["previous"]
    staged = facts["staged"]
    promoted = facts["promoted"]
    quarantined = facts["quarantined"]
    keep = keep_set(current, staged, promoted, quarantined)
    say(f"mode={base['mode']} current={current} previous={previous}")
    say(f"keep_versions={','.join(sorted(keep))}")
    say(f"staged_versions={','.join(sorted(staged))}")
    say(f"promoted_versions={','.join(sorted(promoted))}")
    say(f"quarantined_versions={','.join(sorted(quarantined))}")
    for label, source, reason in problems:
        say(f"{label}: {source} ({reason})")

    # -- 3. THE HOUSE HOLD MARKERS -----------------------------------------
    held_paths, marker_files = read_hold_markers(repo)
    say(f"hold_markers={len(marker_files)} held_paths={len(held_paths)}")

    # -- 4. THE PER-TREE SELECTOR ------------------------------------------
    population = stage_trees
    unmatched = []
    if selectors:
        population = [tree for tree in stage_trees
                      if any(selector_matches(sel, tree) for sel in selectors)]
        unmatched = [sel for sel in selectors
                     if not any(selector_matches(sel, tree) for tree in stage_trees)]
        for sel in unmatched:
            say(f"selector-unmatched: {sel}")
        say(f"selector={','.join(selectors)} "
            f"trees_selected={len(population)}/{len(stage_trees)}")
    else:
        say("selector=NONE (blanket population)")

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
        "held_paths": held_paths,
    }

    # The apply-mode receipt is written AT DECISION TIME (F6): one open/append/
    # fsync per line, so a crash keeps every line already earned.
    receipt = Receipt(day_dir / "RECEIPT.txt", apply_mode)
    incomplete = bool(problems) or bool(unmatched)
    if apply_mode:
        header = [
            f"pass {base['generated_at']} mode=apply current={current} "
            f"previous={previous} trees={len(population)} "
            f"keep_versions={','.join(sorted(keep))}"
        ]
        header += [f"{label}: {source} ({reason})" for label, source, reason in problems]
        header.append("selector=" + (",".join(selectors) if selectors else "NONE (BLANKET)"))
        if not receipt.append(*header):
            incomplete = True

    records = []
    registered_removed = 0
    prune_output = None

    # -- 5. THE PLAN (every tree decided BEFORE anything is removed) -------
    # The plan is computed first so a blanket --apply can name the trees it
    # is about to delete BEFORE the first removal happens.
    decisions = []
    for tree in population:
        record, action = evaluate_tree(tree, ctx)
        if action == "delete" and problems:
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
        decisions.append((tree, record))

    # -- 6. THE BLANKET BANNER (apply, no selector) ------------------------
    banner = []
    if apply_mode and decisions and not selectors:
        banner = [
            "*** BLANKET APPLY — NO --tree SELECTOR — THE TREES BELOW WILL BE DELETED ***",
            *[f"*** WOULD-DELETE {tree.name} ***" for tree, _record in decisions],
            "*** END OF BLANKET BANNER ***",
        ]
        for line in banner:
            say(line)
        if not receipt.append(*banner):
            incomplete = True

    # -- 7. THE MUTATING LEG (apply mode only) -----------------------------
    for tree, record in decisions:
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

    # -- 8. prune (apply mode, exactly once, only after a registered removal)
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
        result = "completed"
        if any(label == "journal-history-incomplete" for label, _s, _r in problems):
            result = "journal-history-incomplete"
        elif problems:
            result = "keep-set-incomplete"
        emit(_payload(base, result=result,
                      current=current, previous=previous,
                      keep_versions=sorted(keep),
                      staged_versions=sorted(staged),
                      promoted_versions=sorted(promoted),
                      quarantined_versions=sorted(quarantined),
                      selector=list(selectors),
                      blanket=bool(banner),
                      banner=banner,
                      hold_markers=marker_files,
                      journal_history_problems=[{"path": s, "reason": r}
                                                 for _l, s, r in problems],
                      unreadable_procs=unreadable_procs, trees=records,
                      df_after=df_after, freed=freed, prune_output=prune_output,
                      prune_expire=PRUNE_EXPIRE,
                      rc=EXIT_INCOMPLETE if incomplete else EXIT_OK))

    return EXIT_INCOMPLETE if incomplete else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
