"""``platform.linux_paths`` — the LINUX volatile-mount probe.

The PUBLISHER (the portable core) must not read a platform file: it
asks "is this path on a volatile mount?" through an INJECTED probe, and
the platform answers.  This module is that answer on Linux.

A tmpfs (or any RAM-backed) mount is VOLATILE: the kernel drops its
contents on reboot and the house rule is that an instrument must not
live on one (D10 — "an instrument in /tmp is an instrument that dies
with the evidence").

The mount table is read from ``/proc/self/mounts`` (the only portable
way to learn the mount types without privileges).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger(__name__)

#: The mount table (Linux).
MOUNTS_FILE = Path("/proc/self/mounts")


def _is_under(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def volatile_mount_points() -> List[Path]:
    """The RAM-backed (tmpfs) mount points, read from the mount table."""
    points: List[Path] = []
    try:
        text = MOUNTS_FILE.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return points
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        if parts[2] != "tmpfs":
            continue
        try:
            points.append(Path(parts[1]))
        except (OSError, ValueError):
            continue
    return points


def is_volatile_mount(path: Path) -> bool:
    """Is ``path`` on a RAM-backed (tmpfs) mount?"""
    try:
        resolved = Path(path)
    except (OSError, ValueError):
        return False
    for mount in volatile_mount_points():
        if _is_under(resolved, mount):
            return True
    return False


__all__ = ["MOUNTS_FILE", "is_volatile_mount", "volatile_mount_points"]
