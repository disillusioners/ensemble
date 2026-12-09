"""``platform.footprint`` — the daemon's OWN ANONYMOUS footprint (D).

The seam's answer to "how much ANONYMOUS memory does the daemon itself
hold right now?"  It is the ``D`` term of the fleet-budget algebra.

**WHICH field is read and WHY.**

* **PRIMARY (Linux, cgroup v2)** — the ``anon`` line of the daemon's
  OWN cgroup's ``memory.stat``.  ``anon`` is the cgroup's UNRECLAIMABLE,
  non-cache memory: the part that is a real claim on RAM.
  ``memory.current`` (a.k.a. ``MemoryCurrent``) is **DELIBERATELY NOT
  READ** — it includes RECLAIMABLE page cache, and a budget that grows
  as the daemon's cache grows is not a budget.
* **FALLBACK (portable across Linux, no cgroup v2 needed)** — the sum
  of the daemon's own processes' ``RssAnon`` (from ``/proc/<pid>/
  status``).  ``RssAnon`` is anonymous RSS: the same "no cache" shape.

Both sources are ANONYMOUS-only: a cache-like term never moves the
budget.

``None`` means UNKNOWN, and the core's rule is **fail-closed**: the
caller treats the HEADROOM as ZERO (so the fleet budget is 0 and every
admission is REFUSED with ``budget-exhausted``) and raises an ERROR
event.  It never guesses ``D = 0`` — that would hand out memory the
host does not have.

**Fix cluster C2 — the code now matches this paragraph.**  The budget
used to treat an unknown ``D`` as ``D = 0``, i.e. the MOST PERMISSIVE
reading (it ENLARGED the headroom term by the daemon's own footprint)
while this paragraph promised the opposite.  The choice is **REFUSE**:
an unknown daemon footprint must never enlarge a budget, and the
refusal is visible (``budget-exhausted`` plus the ERROR event).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Dict, Optional

from .base import MemoryFootprint

logger = logging.getLogger(__name__)

#: The ``memory.stat`` key this module reads.
CGROUP_ANON_KEY = "anon"

#: The ``/proc/<pid>/status`` key this module reads (the fallback).
PROC_RSS_ANON_KEY = "RssAnon:"


def _read_cgroup_anon(proc_root: Path, cgroup_root: Path) -> Optional[int]:
    """The daemon's own cgroup's ``anon`` bytes (``None`` ⇒ unavailable)."""
    try:
        cgroup_text = (proc_root / "self" / "cgroup").read_text(
            encoding="utf-8", errors="replace"
        )
    except OSError:
        return None
    relative = None
    for line in cgroup_text.splitlines():
        # The unified (v2) line is "0::<path>"; the v1 lines are
        # "<hierarchy>:<controllers>:<path>" — the LAST one wins.
        parts = line.split(":", 2)
        if len(parts) == 3 and parts[2]:
            relative = parts[2]
    if not relative:
        return None
    stat_path = cgroup_root / relative.lstrip("/") / "memory.stat"
    try:
        text = stat_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        key, _, value = line.partition(" ")
        if key == CGROUP_ANON_KEY:
            try:
                return int(value.strip())
            except ValueError:
                return None
    return None


def _read_ppid(proc_root: Path, pid: int) -> Optional[int]:
    """The parent pid of ``pid`` (from ``/proc/<pid>/stat``)."""
    try:
        text = (proc_root / str(pid) / "stat").read_text(
            encoding="utf-8", errors="replace"
        )
    except OSError:
        return None
    # The comm field may contain spaces — split AFTER the closing paren.
    close = text.rfind(")")
    if close < 0:
        return None
    fields = text[close + 2 :].split()
    if len(fields) < 2:
        return None
    try:
        return int(fields[1])
    except ValueError:
        return None


def _read_rss_anon(proc_root: Path, pid: int) -> Optional[int]:
    """One process's ``RssAnon`` in bytes (``None`` ⇒ unavailable)."""
    try:
        text = (proc_root / str(pid) / "status").read_text(
            encoding="utf-8", errors="replace"
        )
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith(PROC_RSS_ANON_KEY):
            parts = line.split()
            if len(parts) >= 2:
                try:
                    return int(parts[1]) * 1024
                except ValueError:
                    return None
    return None


def _daemon_pids(proc_root: Path, root_pid: int) -> list:
    """The daemon's own process set — ``root_pid`` + its descendants."""
    parents: Dict[int, int] = {}
    try:
        entries = list(proc_root.iterdir())
    except OSError:
        return [root_pid]
    for entry in entries:
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        ppid = _read_ppid(proc_root, pid)
        if ppid is not None:
            parents[pid] = ppid
    owned = {root_pid}
    changed = True
    while changed:
        changed = False
        for pid, ppid in parents.items():
            if ppid in owned and pid not in owned:
                owned.add(pid)
                changed = True
    return sorted(owned)


class LinuxDaemonFootprint(MemoryFootprint):
    """The Linux anonymous-footprint provider."""

    name = "linux-anon-footprint"

    def __init__(
        self,
        *,
        proc_root: Path = Path("/proc"),
        cgroup_root: Path = Path("/sys/fs/cgroup"),
        root_pid: Optional[int] = None,
    ) -> None:
        self._proc_root = Path(proc_root)
        self._cgroup_root = Path(cgroup_root)
        self._root_pid = int(root_pid) if root_pid is not None else os.getpid()

    def anon_bytes(self) -> Optional[int]:
        """The daemon's own anonymous bytes (``None`` ⇒ UNKNOWN)."""
        cgroup_value = _read_cgroup_anon(self._proc_root, self._cgroup_root)
        if cgroup_value is not None:
            return int(cgroup_value)
        total = 0
        seen = False
        for pid in _daemon_pids(self._proc_root, self._root_pid):
            value = _read_rss_anon(self._proc_root, pid)
            if value is None:
                continue
            seen = True
            total += int(value)
        if seen:
            return int(total)
        return None

    def own_anon_bytes(
        self, exclude_pids: tuple = (), **kwargs
    ) -> Optional[int]:
        """The daemon's OWN anonymous bytes — the fleet's in-cgroup usage OUT.

        **The D-baseline measurement hazard (fix turn).**  ``A``
        (``MemAvailable``) ALREADY excludes every used anonymous page —
        the daemon's own AND the live fleet's, when the fleet runs inside
        the daemon's cgroup.  The unit cgroup's ``memory.stat`` ``anon``
        INCLUDES that same fleet.  Subtracting both from ``A``
        double-counts the fleet, and the headroom term collapses: on the
        reference host that read ``D ≈ 5.14 GiB`` against ``A ≈ 5.16
        GiB`` ⇒ a budget of 0 ⇒ EVERY guarded spawn refused.

        So ``D`` is the DAEMON'S OWN footprint: the measured value MINUS
        the anonymous usage of the live guarded executions whose payload
        is INSIDE the daemon's cgroup.  The CALLER decides which pids
        those are — a sibling-unit payload (the ``linux-cgroup``
        enforcer) contributes nothing to this measurement, so it is never
        in ``exclude_pids``: subtracting it would under-count the daemon
        and inflate the fleet's headroom beyond what the host has.

        The per-pid exclusion uses ``RssAnon`` — the same anonymous-only
        metric as the cgroup line, so the two never disagree about what
        counts (a cache-like term is subtracted on neither side).

        **The bound on the exclusion's error.**  The cgroup value and the
        per-pid values are read at slightly different instants, so a stale
        read can mis-state the exclusion by the sum of the AFFECTED
        executions' footprints — several executions, not one.  The error
        cuts in the **over-grant** direction (an UNDER-counted ``D``
        enlarges ``A − D − R``).  **The bound, stated exactly:** the
        ``0.60 × A`` term and the 6 GiB hard cap bound the **fleet
        BUDGET as a whole** — they do **not** bound the size of a single
        stale read's DELTA, which is the sum of the affected executions'
        footprints (several executions, not one).  What the caps DO
        guarantee is that the budget never exceeds the host's available
        memory, so the over-grant can never hand out memory the host
        does not have.  The pid set is resolved as late as the
        implementation allows (immediately before the per-pid reads),
        which shrinks the window.
        """
        measured = self.anon_bytes()
        if measured is None:
            return None
        pids = exclude_pids
        if callable(pids):
            # Resolved AS LATE AS POSSIBLE: the pid set is read AFTER the
            # cgroup value and immediately before the per-pid reads, so
            # the window between "which pids are excluded" and "what do
            # they use" is as small as the implementation allows.
            pids = pids()
        excluded = 0
        for pid in pids or ():
            value = _read_rss_anon(self._proc_root, int(pid))
            if value is not None:
                excluded += int(value)
        return max(0, int(measured) - excluded)


__all__ = [
    "CGROUP_ANON_KEY",
    "LinuxDaemonFootprint",
    "PROC_RSS_ANON_KEY",
]
