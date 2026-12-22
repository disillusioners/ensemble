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
(the plan is printed, nothing is deleted, nothing is written ANYWHERE);
``--apply`` executes the plan.  EXIT CODES: 0 = the pass completed (even with
nothing to delete); 1 = a step could not complete.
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
    """Run ``cmd``; return ``(rc, stdout, stderr)``.

    ``rc is None`` means the command could not run at all (timeout / missing
    executable) — callers treat that as UNKNOWN, never as success.
    """
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "", f"TIMEOUT after {timeout}s"
    except (FileNotFoundError, OSError) as exc:  # pragma: no cover - env dependent
        return None, "", f"exec-error: {exc}"
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def git(cwd, *args, timeout: float = GIT_TIMEOUT):
    """``git -C <cwd> <args>`` — every call is bounded and returns an rc."""
    return run(["git", "-C", str(cwd), *[str(a) for a in args]], timeout=timeout)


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


def local_only_tips(tree, repo):
    """``(blocked_tips, error)`` — branch tips that exist ONLY in the clone.

    A tip is safe when it is published under ``refs/remotes/`` (the clone's own
    or the canonical repo's) or is an ancestor of canonical ``origin/latest``.
    """
    rc, out, err = git(tree, "for-each-ref", "refs/heads", "--format=%(objectname)")
    if rc != 0:
        return None, err.strip() or f"rc={rc}"
    tips = [line.strip() for line in out.splitlines() if line.strip()]
    if not tips:
        return [], None
    remote_shas = set()
    for cwd in (tree, repo):
        rc2, out2, _err = git(cwd, "for-each-ref", "refs/remotes/", "--format=%(objectname)")
        if rc2 == 0:
            remote_shas.update(s.strip() for s in out2.splitlines() if s.strip())
    blocked = []
    for tip in tips:
        if tip in remote_shas:
            continue
        rc3, _o, _e = git(repo, "merge-base", "--is-ancestor", tip, "origin/latest")
        if rc3 != 0:
            blocked.append(tip)
    return blocked, None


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
    """``(current, previous, staged_versions, unreadable_history_files)``.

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
    staged = staged_versions(_events_of(payload))
    unreadable = 0
    hist_dir = install_root / "releases" / "journal-history"
    if hist_dir.is_dir():
        for path in sorted(hist_dir.glob("*.json")):
            try:
                archived = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            except (OSError, ValueError):
                unreadable += 1
                continue
            staged |= staged_versions(_events_of(archived))
    return current, previous, staged, unreadable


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


def _unquote_git_path(path):
    """Undo git's C-style quoting of exotic path names."""
    path = path.strip()
    if len(path) >= 2 and path.startswith('"') and path.endswith('"'):
        try:
            return json.loads(path)
        except ValueError:
            return path[1:-1]
    return path


def dirty_paths(tree):
    """``(paths, error)`` — the relative paths ``git status --porcelain`` lists."""
    rc, out, err = git(tree, "status", "--porcelain")
    if rc != 0:
        return None, err.strip() or f"rc={rc}"
    paths = []
    for line in out.splitlines():
        if not line.strip():
            continue
        rest = line[3:] if len(line) > 3 else ""
        if " -> " in rest:  # rename / copy: the DESTINATION is the live file
            rest = rest.split(" -> ", 1)[1]
        path = _unquote_git_path(rest)
        if path:
            paths.append(path)
    return paths, None


def _copy_and_hash(src, dst):
    """Copy ``src`` -> ``dst``; return the sha256 hex of the copied bytes."""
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
    ``<sha256>  <tree-name>/<relative-path>`` — the reference format.
    """
    paths, error = dirty_paths(tree)
    if error:
        return 0, f"status-failed: {error}"
    targets = [rel for rel in (paths or []) if (tree / rel).exists()]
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
def tree_line(record):
    """The one-line receipt form of a tree verdict."""
    age = "none" if record["age_h"] is None else f"{record['age_h']:.1f}"
    head = (record["head"] or "none")[:8]
    return (
        f"{record['verdict']} {record['name']} reason={record['reason']} "
        f"head={head} age_h={age} bytes={record['bytes']} "
        f"registered={record['registered']} archived={record['archived']}"
    )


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
        "path": str(tree),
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
        blocked, tips_error = local_only_tips(tree, ctx["repo"])
        if tips_error is not None or blocked:
            record["reason"] = ("local-only-tips" if tips_error is None
                                else f"local-only-tips-unknown: {tips_error}")
            return record, "skip"
    planned, status_error = dirty_paths(tree)
    if status_error is not None:
        record["reason"] = "status-failed"
        return record, "skip-incomplete"
    record["archived"] = len([p for p in (planned or []) if (tree / p).exists()])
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
        current, previous, staged, unreadable_hist = load_journal(install_root)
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

    records = []
    incomplete = False
    registered_removed = 0
    prune_output = None

    for tree in stage_trees:
        record, action = evaluate_tree(tree, ctx)
        if action == "delete":
            if apply_mode:
                count, arch_error = archive_tree(tree, day_dir, tree.name)
                if arch_error is not None:
                    record["verdict"] = "SKIPPED"
                    record["reason"] = "archive-failed"
                    record["archived"] = 0
                    incomplete = True
                else:
                    record["archived"] = count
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
            else:
                record["verdict"] = "DELETED"
                record["reason"] = "retention-24h"
        elif action == "skip-incomplete":
            incomplete = True
        records.append(record)
        say(tree_line(record))

    # -- 5. prune (apply mode, exactly once, only after a registered removal)
    if apply_mode and registered_removed >= 1:
        rc, out, err = git(repo, "worktree", "prune", "--verbose")
        prune_output = (out or "").strip() or (err or "").strip()
        if rc != 0:
            incomplete = True

    df_after = df_bytes("/")
    freed = df_after - df_before
    say(f"df_before={df_before} df_after={df_after} freed={freed}")

    # -- 6. receipt --------------------------------------------------------
    receipt_lines = [
        f"pass {base['generated_at']} mode={base['mode']} current={current} "
        f"previous={previous} trees={len(records)}"
    ]
    receipt_lines += [tree_line(r) for r in records]
    receipt_lines.append(f"df_before={df_before} df_after={df_after} freed={freed}")
    if prune_output:
        receipt_lines.append(f"prune_output={prune_output}")
    if unreadable_procs:
        receipt_lines.append(f"unreadable_procs={unreadable_procs}")
    if unreadable_hist:
        receipt_lines.append(f"journal_history_unreadable={unreadable_hist}")
    if apply_mode:
        try:
            day_dir.mkdir(parents=True, exist_ok=True)
            with (day_dir / "RECEIPT.txt").open("a", encoding="utf-8") as handle:
                handle.write("\n".join(receipt_lines) + "\n")
        except OSError as exc:
            print(f"receipt-write-failed: {exc}", file=sys.stderr)
            incomplete = True

    if json_mode:
        emit(_payload(base, result="completed", current=current, previous=previous,
                      keep_versions=sorted(keep), unreadable_procs=unreadable_procs,
                      trees=records, df_after=df_after, freed=freed,
                      prune_output=prune_output,
                      rc=EXIT_INCOMPLETE if incomplete else EXIT_OK))

    return EXIT_INCOMPLETE if incomplete else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
