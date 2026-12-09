"""``support`` — the CORE facade over the platform helpers the tools need.

Contract: the 2026-12-08 tool-level fix, addendum 2 (the portability
seam): *"bash/proc tools call only the interface + the core — no direct
systemd/pgid imports in the tools."*

The tool lanes need three platform facts that are NOT part of the
enforcement interface:

* the identity of a spawned process (its ``/proc/<pid>/stat`` start
  time — the PID-reuse defense),
* the peak-RSS snapshot of a spawned process,
* the ABSENT-vs-UNREADABLE classification of a stat read.

They are exposed HERE — in the core facade — so the tools never import
the platform package.  The implementation behind them is the platform's
(the seam's business); the tool's dependency is the core's.

The facade is deliberately THIN: it forwards, it does not decide.
"""

from __future__ import annotations

from typing import Optional

from .platform.linux_proc import (
    PROC_ROOT,
    classify_proc_stat_error,
    read_stat_entry,
)
from .reasons import OWNERSHIP_ENV_VAR, OWNERSHIP_ENV_VAR_BY_LANE, OWNERSHIP_ENV_VAR_PROC


def proc_start_time(pid: int) -> tuple[str, Optional[int]]:
    """One process's start time → ``(status, jiffies)``.

    ``status`` ∈ ``{"ok", "absent", "unreadable"}`` — the ABSENT-vs-
    UNREADABLE split the PID-reuse defense depends on.
    """
    stat = read_stat_entry(PROC_ROOT, int(pid))
    if stat.absent:
        return "absent", None
    if stat.unreadable:
        return "unreadable", None
    return "ok", stat.start_time_jiffies


def proc_peak_rss_kb(pid: int) -> Optional[int]:
    """One process's peak RSS in kB (best-effort; ``None`` when unreadable)."""
    try:
        text = (PROC_ROOT / str(int(pid)) / "status").read_text(errors="replace")
    except (OSError, ValueError):
        return None
    for line in text.splitlines():
        if line.startswith("VmHWM:"):
            parts = line.split(":", 1)[1].split()
            if parts and parts[0].isdigit():
                return int(parts[0])
    return None


__all__ = [
    "OWNERSHIP_ENV_VAR",
    "OWNERSHIP_ENV_VAR_BY_LANE",
    "OWNERSHIP_ENV_VAR_PROC",
    "PROC_ROOT",
    "classify_proc_stat_error",
    "proc_peak_rss_kb",
    "proc_start_time",
    "read_stat_entry",
]
