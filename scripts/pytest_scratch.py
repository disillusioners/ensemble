#!/usr/bin/env python3
"""Bounded-retention sweep for pytest scratch session dirs.

Session dirs look like ``<root>/session-<YYYYmmddTHHMMSS>-<pid>-<6hex>`` and
are minted by the repo's root ``conftest.py`` (see it for the basetemp-pinning
mechanics). This module deletes the dead ones, keeping:

* EVERY live session dir (a live marker PID, an unparseable/missing marker,
  a symlink, anything suspicious), and
* the newest ``keep`` dead session dirs by ``st_mtime`` (default 3, matching
  pytest's own ``tmp_path_retention_count`` default).

Deletion judgment (mirrors the house dead-PID reference in
``scripts/run_tests_scrubbed.sh`` ``pytest_sweep_stale_locks``):

* Candidates are DIRECTORIES named ``session-*`` DIRECTLY under ``root``.
  Symlinks are skipped outright. Each candidate is resolved and must remain
  contained within ``root`` (a symlinked root component can never widen the
  sweep past its own root).
* The marker ``<dir>/.session-pid`` holds ``str(pid)`` written with NO
  newline. The WHOLE trimmed content must match ``^[1-9][0-9]*$``; anything
  else (missing, empty, "abc", "0", "12 34") is foreign/corrupt and the dir
  is SKIPPED — never deleted. First-token parsing would accept garbage.
* Liveness is proven via ``/proc/<pid>`` EXISTENCE, never ``kill -0``:
  ``kill -0`` conflates EPERM (live but not ours, e.g. PID 1) with ESRCH
  (gone) and could delete live dirs; ``/proc/<pid>`` is present for any live
  process regardless of owner. With no procfs, liveness cannot be proven, so
  ALL dirs are treated as live (conservative).
* A dead-PID dir is ADDITIONALLY skipped when any live process still holds it
  as ``cwd`` or ``exe`` (one bounded pass over ``/proc/[0-9]*/{cwd,exe}``,
  every readlink error-tolerant). This can only ADD a skip, never authorise
  a deletion.
* Roots whose basename matches ``pytest-of-*`` are REFUSED outright (hard
  fence: this sweeper owns session dirs, pytest's own numbered roots have
  their own lifecycle in _pytest/pathlib.py).

Every per-dir error is a warning + continue; the sweep never raises past
:func:`sweep` itself (only the root-refusal fence, which is a hard refusal).

CLI::

    python3 scripts/pytest_scratch.py sweep --root R [--keep N] [--dry-run]

``--root`` is REQUIRED (no default — never guess a deletion root). Exit 0 on
success, 2 on usage error / refused root. One line per deletion (or
"would remove" under ``--dry-run``) plus a summary line.

Stdlib only.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
from pathlib import Path

#: Session-dir prefix (see the root conftest.py that mints these names).
SESSION_DIR_PREFIX = "session-"

#: Marker file: ``str(pid)`` with NO newline (written by the root conftest).
SESSION_PID_FILENAME = ".session-pid"

#: Strict decimal PID: no sign, no leading zero, no whitespace, no garbage.
#: (The house reference in scripts/run_tests_scrubbed.sh uses the same rule:
#: pytest writes exactly str(pid); first-token parsing would accept garbage.)
PID_RE = re.compile(r"^[1-9][0-9]*$")

#: Hard fence: this sweeper NEVER operates on pytest's own numbered-root dir.
PYTEST_OF_RE = re.compile(r"^pytest-of-.*$")

#: Default retention: match pytest's tmp_path_retention_count default ("3").
DEFAULT_KEEP = 3

_MSG_PREFIX = "pytest-scratch"


class SweepRefused(ValueError):
    """Raised when a root is refused by a hard fence (e.g. ``pytest-of-*``)."""


def _warn(msg: str) -> None:
    print(f"[{_MSG_PREFIX}] WARNING: {msg}", file=sys.stderr)


def _refuse(root: Path) -> None:
    print(f"[{_MSG_PREFIX}] REFUSED: root {root} matches pytest-of-* — "
          f"this sweeper only owns session-* dirs; not touching numbered roots.",
          file=sys.stderr)


def _contained(child: Path, ancestor: Path) -> bool:
    """True iff ``child`` is ``ancestor`` or lies strictly inside it (resolved paths)."""
    return child == ancestor or ancestor in child.parents


def _read_marker_pid(session_dir: Path) -> int | None:
    """Parse ``<dir>/.session-pid``; ``None`` unless the WHOLE content is a strict PID.

    ``None`` means foreign/corrupt/missing — the dir is never deleted.
    """
    marker = session_dir / SESSION_PID_FILENAME
    try:
        raw = marker.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None  # missing/unreadable marker: skip, never delete
    raw = raw.strip()
    if not PID_RE.match(raw):
        return None  # "abc", "0", "12 34", empty, multibyte junk...
    return int(raw)


def _procfs_present() -> bool:
    """True when /proc is a real procfs mount (we probe via /proc/self)."""
    return os.path.isdir("/proc/self")


def _pid_is_alive(pid: int) -> bool:
    """``/proc/<pid>`` existence — present => alive (any owner); absent => gone.

    With no procfs we cannot prove death, so everything is treated as live.
    """
    if not _procfs_present():
        return True  # conservative: no procfs => treat all as live
    return os.path.isdir(f"/proc/{pid}")


def _dir_in_use_by_live_process(session_dir: Path) -> bool:
    """True iff any live /proc/<pid>/cwd or /proc/<pid>/exe points inside the dir.

    Bounded one pass, every readlink error-tolerant; can only ADD a skip.
    """
    if not _procfs_present():
        return False  # caller already treats everything as live in that case
    try:
        dir_str = str(session_dir)
        dir_resolved = session_dir.resolve()
    except OSError:
        return True  # cannot resolve => cannot prove safety => skip
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        for link in ("cwd", "exe"):
            try:
                target = os.readlink(f"/proc/{entry}/{link}")
            except OSError:
                continue  # vanished mid-scan / not ours / kernel thread
            if target == dir_str or target.startswith(dir_str + os.sep):
                return True
            try:
                target_resolved = Path(target).resolve()
            except OSError:
                continue
            if _contained(target_resolved, dir_resolved):
                return True
    return False


def _candidate_session_dirs(root: Path) -> list[Path]:
    """``session-*`` DIRECTORIES directly under ``root``; symlinks and
    escapees (resolve+containment) excluded. Never raises."""
    try:
        root_resolved = root.resolve()
        entries = sorted(root.iterdir())
    except OSError as exc:
        _warn(f"cannot list {root}: {exc}")
        return []
    candidates: list[Path] = []
    for entry in entries:
        try:
            if not entry.name.startswith(SESSION_DIR_PREFIX):
                continue
            if entry.is_symlink():
                continue  # never follow or delete a symlinked "session dir"
            if not entry.is_dir():
                continue  # session-* must be a directory
            resolved = entry.resolve()
            if not _contained(resolved, root_resolved):
                continue  # containment check: symlinked parent could escape
        except OSError:
            continue  # raced/vanished entry: skip it, sweep the rest
        candidates.append(entry)
    return candidates


def _mtime(path: Path) -> float:
    """st_mtime, or 0.0 if the stat fails (a vanished dir is 'oldest')."""
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def sweep(root: str | os.PathLike[str], keep: int = DEFAULT_KEEP,
          dry_run: bool = False) -> list[Path]:
    """Sweep dead ``session-*`` dirs under ``root``; return the removed paths.

    Keeps every live dir plus the newest ``keep`` dead dirs (by ``st_mtime``).
    Per-dir removal errors warn and continue — the sweep never raises for a
    removable dir. In ``dry_run`` mode NOTHING is deleted; the returned list
    is what WOULD have been removed. Raises :class:`SweepRefused` only when
    the root itself is refused (``pytest-of-*`` hard fence).
    """
    root = Path(root)
    if PYTEST_OF_RE.match(root.name):
        raise SweepRefused(
            f"refusing root whose basename matches pytest-of-*: {root}"
        )
    if not root.is_dir():
        return []  # no scratch root => nothing to sweep (also: don't create it)
    keep = max(0, int(keep))

    live: list[Path] = []
    dead: list[Path] = []
    for candidate in _candidate_session_dirs(root):
        pid = _read_marker_pid(candidate)
        if pid is None:
            live.append(candidate)  # foreign/corrupt/missing marker: never delete
            continue
        if _pid_is_alive(pid):
            live.append(candidate)
            continue
        if _dir_in_use_by_live_process(candidate):
            live.append(candidate)  # dead PID but a live process still holds it
            continue
        dead.append(candidate)

    dead.sort(key=_mtime, reverse=True)  # newest first
    victims = dead[keep:]

    removed: list[Path] = []
    for victim in victims:
        if dry_run:
            removed.append(victim)
            continue
        try:
            shutil.rmtree(victim)
        except OSError as exc:
            _warn(f"failed to remove {victim}: {exc} (continuing)")
            continue
        removed.append(victim)
    return removed


def main(argv: list[str] | None = None) -> int:
    """CLI: ``sweep --root R [--keep N] [--dry-run]`` → exit 0 ok / 2 usage."""
    parser = argparse.ArgumentParser(
        prog="pytest_scratch.py",
        description="Bounded-retention sweep for pytest scratch session dirs.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sweep_p = sub.add_parser("sweep", help="sweep dead session-* dirs under --root")
    sweep_p.add_argument("--root", required=True,
                         help="scratch root holding session-* dirs (REQUIRED, no default)")
    sweep_p.add_argument("--keep", type=int, default=DEFAULT_KEEP,
                         help=f"newest dead session dirs to retain (default {DEFAULT_KEEP})")
    sweep_p.add_argument("--dry-run", action="store_true",
                         help="report what would be removed; delete nothing")
    args = parser.parse_args(argv)

    try:
        removed = sweep(args.root, keep=args.keep, dry_run=args.dry_run)
    except SweepRefused as exc:
        _refuse(Path(args.root))
        return 2

    verb = "would remove" if args.dry_run else "removed"
    for path in removed:
        print(f"{_MSG_PREFIX}: {verb} {path}")
    print(f"{_MSG_PREFIX}: summary: {len(removed)} dir(s) {verb} "
          f"(root={args.root}, keep={args.keep}, dry_run={args.dry_run})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
