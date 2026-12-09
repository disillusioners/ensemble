"""``platform.memory_info`` — the platform's available-memory sources.

The ONLY implementation today is Linux's ``/proc/meminfo:MemAvailable``
— the field the kernel publishes as "how much can I still allocate
before reclaim starts hurting" (it accounts for the page cache and the
reclaimable slab).  It is the input the D2 ceiling derivation uses.

``MemTotal`` is NOT the available-memory source: it is the machine's
WORST case, it never shrinks when the host fills, and the legacy
0.7 × MemTotal ceiling was exactly that mistake.

Every platform that cannot answer returns ``None`` — and the core's
rule is fail-closed (the per-execution FLOOR with the STATED
``ceiling_source="floor-fallback"``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .base import MemoryInfo

#: The Linux procfs root (injectable — the unit tests never touch the host).
PROC_ROOT = Path("/proc")


def read_mem_available_bytes(proc_root: Path = PROC_ROOT) -> Optional[int]:
    """``MemAvailable`` from ``<proc_root>/meminfo`` → bytes (or ``None``).

    A read error AND a decode error (a non-UTF-8 file raises
    ``UnicodeDecodeError`` — a ``ValueError``, NOT an ``OSError``) both
    yield ``None``: the reader must never raise out of here.
    """
    try:
        text = (Path(proc_root) / "meminfo").read_text()
    except (OSError, ValueError):
        return None
    for line in text.splitlines():
        if line.startswith("MemAvailable:"):
            parts = line.split(":", 1)[1].split()
            if not parts:
                return None
            try:
                return int(parts[0]) * 1024
            except (ValueError, TypeError):
                return None
    return None


def read_mem_total_bytes(proc_root: Path = PROC_ROOT) -> Optional[int]:
    """``MemTotal`` → bytes (or ``None``) — the OPERATOR DIAGNOSTIC only.

    It is deliberately NOT an input to the derived ceiling (D2); it is
    read for the heartbeat's host context.
    """
    try:
        text = (Path(proc_root) / "meminfo").read_text()
    except (OSError, ValueError):
        return None
    for line in text.splitlines():
        if line.startswith("MemTotal:"):
            parts = line.split(":", 1)[1].split()
            if not parts:
                return None
            try:
                return int(parts[0]) * 1024
            except (ValueError, TypeError):
                return None
    return None


class LinuxMemoryInfo(MemoryInfo):
    """Linux's ``/proc/meminfo`` — the only implementation today."""

    name = "linux-proc-meminfo"

    def __init__(self, proc_root: Path = PROC_ROOT) -> None:
        self._proc_root = Path(proc_root)

    def available_bytes(self) -> Optional[int]:
        return read_mem_available_bytes(self._proc_root)

    def total_bytes(self) -> Optional[int]:
        return read_mem_total_bytes(self._proc_root)


class NullMemoryInfo(MemoryInfo):
    """A platform that cannot answer — ``None`` ⇒ the stated fallback."""

    name = "null"

    def available_bytes(self) -> Optional[int]:
        return None

    def total_bytes(self) -> Optional[int]:
        return None


__all__ = [
    "PROC_ROOT",
    "LinuxMemoryInfo",
    "NullMemoryInfo",
    "read_mem_available_bytes",
    "read_mem_total_bytes",
]
