"""E13 version resolution — learned LOCALLY, never over HTTP (plan §15a).

The kingdom-node, at its own start, must decide whether a LIVING satellite is
on the SAME release as itself (leave alone), a DIFFERENT release (replace), or
UNESTABLISHABLE (refuse + report, kill nothing — fail safe).

``/views/livez`` deliberately carries NO version (§15a), so version is learned
from the local ``/proc``:

* **Primary leg** — the listener pid's REAL executable:
  ``readlink /proc/<pid>/exe`` → ``.../releases/<ver>/ensemble-prod``. This is
  the exe (not argv / cwd — the recorded ``1d0ab4b6`` weakness family).
* **Corroborating leg** — the process start time vs the mtime of the release
  EXE FILE the process CLAIMS (from its own exe link, never the kingdom's for
  a different claim; dir fallback only when the file cannot be stat'ed): a
  process OLDER than the release it claims cannot be running it
  (⇒ ``inconsistent`` ⇒ ``unestablishable``). The kingdom's
  ``release_mtime`` describes the kingdom's exe file only, so it is consulted
  only when the claim equals ``kingdom_release``.

``/proc`` facts this code handles (Phase-0 ``rig-teardown-version.md``):
venv interpreter exe is the UV python (not ``.venv``), never guess from argv;
`` (deleted)`` suffix after an upgrade replaces the binary; EACCES on a foreign
uid / missing pid ⇒ ``unestablishable``; ``CLK_TCK`` is read (``os.sysconf``),
not assumed; a pid reuse is rejected by the start-time leg.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Callable, Optional, Tuple

__all__ = [
    "VersionVerdict",
    "read_exe_release",
    "resolve_satellite_version",
    "kingdom_release_info",
]

_DELETED_SUFFIX = " (deleted)"


@dataclass(frozen=True)
class VersionVerdict:
    """The E13 version verdict for one satellite pid."""

    state: str  # "same" | "different" | "unestablishable"
    release: Optional[str]
    satellite_exe: Optional[str]
    corroboration: str  # "consistent" | "inconsistent" | "unavailable"
    detail: str


def read_exe_release(exe_link: Optional[str]) -> Optional[str]:
    """Parse ``.../releases/<ver>/ensemble-prod`` → ``<ver>``; else ``None``.

    Handles a trailing ``" (deleted)"`` suffix. A non-standard path (a venv
    interpreter, a system python, anything not ``releases/<ver>/ensemble-prod``)
    returns ``None``.
    """
    if not exe_link:
        return None
    path = exe_link.strip()
    if path.endswith(_DELETED_SUFFIX):
        path = path[: -len(_DELETED_SUFFIX)]
    parts = PurePosixPath(path).parts
    # Require exactly .../releases/<ver>/ensemble-prod at the tail.
    if len(parts) < 3:
        return None
    if parts[-1] != "ensemble-prod":
        return None
    if parts[-3] != "releases":
        return None
    ver = parts[-2]
    if not ver or ver == "releases":
        return None
    return ver


def _default_clk_tck() -> int:
    try:
        return int(os.sysconf("SC_CLK_TCK"))
    except (ValueError, OSError, AttributeError):  # pragma: no cover - non-POSIX
        return 100


def _read_starttime_ticks(proc_root: str, pid: int) -> Optional[int]:
    """Field 22 of ``/proc/<pid>/stat`` (process starttime, in clock ticks)."""
    try:
        with open(f"{proc_root}/{pid}/stat", "r", encoding="utf-8", errors="replace") as fh:
            stat = fh.read()
    except OSError:
        return None
    # The comm field (field 2) is parenthesised and may contain spaces/parens.
    rparen = stat.rfind(")")
    if rparen < 0:
        return None
    rest = stat[rparen + 2 :].split()
    # rest[0] is field 3 (state); field 22 ⇒ rest[22 - 3] = rest[19].
    idx = 22 - 3
    if len(rest) <= idx:
        return None
    try:
        return int(rest[idx])
    except ValueError:
        return None


def _read_btime(proc_root: str) -> Optional[int]:
    try:
        with open(f"{proc_root}/stat", "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.startswith("btime "):
                    return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        return None
    return None


def _process_start_epoch(
    proc_root: str, pid: int, clk_tck: Optional[int]
) -> Optional[float]:
    ticks = _read_starttime_ticks(proc_root, pid)
    btime = _read_btime(proc_root)
    if ticks is None or btime is None:
        return None
    tck = clk_tck if clk_tck is not None else _default_clk_tck()
    if tck <= 0:
        return None
    return btime + (ticks / tck)


def _read_exe_link(proc_root: str, pid: int) -> Tuple[Optional[str], Optional[str]]:
    """Return ``(exe_link, error)``. ``error`` is a short classification."""
    path = f"{proc_root}/{pid}/exe"
    try:
        return os.readlink(path), None
    except FileNotFoundError:
        return None, "missing"
    except PermissionError:
        return None, "eacces"
    except OSError as exc:
        return None, f"oserror:{exc.errno}"


def _claimed_exe_mtime(
    release: str,
    exe_link: str,
    *,
    kingdom_release: Optional[str],
    release_mtime: Optional[float],
    install_root: Optional[str],
    stat_fn: Callable[[str], Any],
) -> Optional[float]:
    """The mtime of the release EXE FILE ``release`` CLAIMS, or ``None``.

    The kingdom's ``release_mtime`` is the mtime of the KINGDOM's own exe file,
    so it describes ``release`` only when ``release == kingdom_release`` (same
    file) — it must never judge a different claim. For any other claim the
    claimed exe FILE is stat'ed from the (de-suffixed) exe target; its dir is a
    fallback ONLY when the file cannot be stat'ed (a runtime write into the
    payload bumps the dir mtime and must not falsify an older claim), and
    ``<install_root>/releases/<release>`` (file, then dir) is the last resort.
    """
    if kingdom_release is not None and release == kingdom_release and release_mtime is not None:
        return release_mtime
    target = exe_link
    if target.endswith(_DELETED_SUFFIX):
        target = target[: -len(_DELETED_SUFFIX)]
    candidates = [target, os.path.dirname(target)]
    if install_root:
        claimed_dir = os.path.join(str(install_root), "releases", release)
        candidates.extend([os.path.join(claimed_dir, "ensemble-prod"), claimed_dir])
    for candidate in candidates:
        if not candidate:
            continue
        try:
            return float(stat_fn(candidate).st_mtime)
        except OSError:
            continue
    return None


def resolve_satellite_version(
    pid: int,
    *,
    kingdom_release: Optional[str],
    release_mtime: Optional[float],
    proc_root: str = "/proc",
    clk_tck: Optional[int] = None,
    install_root: Optional[str] = None,
    stat_fn: Optional[Callable[[str], Any]] = None,
) -> VersionVerdict:
    """Resolve the E13 version verdict for ``pid`` against ``kingdom_release``.

    ``kingdom_release`` is the release dir name of the kingdom-node's own
    frozen exe (e.g. ``v0.32.97``); ``release_mtime`` is that release EXE
    FILE's mtime. Both come from :func:`kingdom_release_info` (injectable for
    tests).

    The exe link is read FIRST (primary leg) to learn the CLAIMED release; the
    start-time corroboration is then against the CLAIMED release's exe file
    mtime, never the kingdom's (a satellite on an older release must not be
    judged by a newer release staged after it started). ``install_root`` is the
    optional fallback root (``<install_root>/releases/<claim>``) when the exe
    target cannot be stat'ed. ``stat_fn`` defaults to :func:`os.stat` and is
    injectable for tests.
    """
    stat = stat_fn if stat_fn is not None else os.stat
    # Primary leg FIRST: the exe link tells us which release is CLAIMED.
    exe_link, err = _read_exe_link(proc_root, pid)
    release = read_exe_release(exe_link) if exe_link is not None else None

    # Corroborating leg: start epoch vs the CLAIMED release exe file's mtime.
    # Unavailable when the claim (or its mtime) is unknown.
    corroboration = "unavailable"
    if release is not None:
        claimed_mtime = _claimed_exe_mtime(
            release,
            exe_link or "",
            kingdom_release=kingdom_release,
            release_mtime=release_mtime,
            install_root=install_root,
            stat_fn=stat,
        )
        if claimed_mtime is not None:
            start_epoch = _process_start_epoch(proc_root, pid, clk_tck)
            if start_epoch is None:
                corroboration = "unavailable"
            elif start_epoch < claimed_mtime:
                corroboration = "inconsistent"
            else:
                corroboration = "consistent"

    if exe_link is None:
        return VersionVerdict(
            state="unestablishable",
            release=None,
            satellite_exe=None,
            corroboration=corroboration,
            detail=f"exe link unreadable ({err})",
        )

    if release is None:
        return VersionVerdict(
            state="unestablishable",
            release=None,
            satellite_exe=exe_link,
            corroboration=corroboration,
            detail=f"non-standard exe path: {exe_link!r}",
        )

    if corroboration == "inconsistent":
        return VersionVerdict(
            state="unestablishable",
            release=release,
            satellite_exe=exe_link,
            corroboration="inconsistent",
            detail=(
                f"process start time predates claimed exe mtime — cannot be "
                f"running release {release!r}"
            ),
        )

    if kingdom_release is None:
        return VersionVerdict(
            state="unestablishable",
            release=release,
            satellite_exe=exe_link,
            corroboration=corroboration,
            detail="kingdom release unknown — cannot decide same/different",
        )

    if release == kingdom_release:
        return VersionVerdict(
            state="same",
            release=release,
            satellite_exe=exe_link,
            corroboration=corroboration,
            detail=f"satellite release {release!r} == kingdom release",
        )

    return VersionVerdict(
        state="different",
        release=release,
        satellite_exe=exe_link,
        corroboration=corroboration,
        detail=f"satellite release {release!r} != kingdom release {kingdom_release!r}",
    )


def kingdom_release_info(
    executable: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str], Optional[float]]:
    """Return ``(release, release_dir, mtime)`` from the kingdom's own exe.

    ``executable`` defaults to ``sys.executable``. The release is parsed from
    the frozen exe path ``.../releases/<ver>/ensemble-prod``; ``release_dir``
    is its dir (``ensure.py`` substitutes it into ExecStart) and ``mtime`` is
    the exe FILE's ``st_mtime`` (dir mtime only when the file cannot be
    stat'ed). A non-frozen / non-standard path returns
    ``(None, None, None)``. All three values are injectable for tests.
    """
    exe = executable if executable is not None else sys.executable
    try:
        resolved = os.path.realpath(exe)
    except OSError:  # pragma: no cover - realpath does not normally raise
        return None, None, None
    release = read_exe_release(resolved)
    if release is None:
        return None, None, None
    release_dir = os.path.dirname(resolved)
    try:
        mtime = os.stat(resolved).st_mtime
    except OSError:
        try:
            mtime = os.stat(release_dir).st_mtime
        except OSError:
            mtime = None
    return release, release_dir, mtime
