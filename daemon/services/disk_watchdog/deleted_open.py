"""``disk_watchdog.deleted_open`` — the DELETED-BUT-OPEN estimate (R10).

The host reboot of 2026-12-17 was the evidence: ext4 recovery freed
~72 GB of files that had been UNLINKED while long-running processes
still held them open — ``df`` jumped from 17.3 GB to 89.3 GB free with
every visible ``du`` total unchanged. The watchdog was blind to it.

This module estimates, for the ROOT mount only, how many bytes are
held open by processes through file descriptors whose link target ends
in ``" (deleted)"``, and names the top holders (pid, comm, unit,
bytes, fd_count — ONE holder per pid, deduped; a pid holding N deleted
fds counts all N toward the entry-stats and renders once with
``fd_count=N`` and the largest fd's size). It is READ-ONLY:

* it never deletes anything, never signals a process, never closes an
  fd (holds no fd at all beyond the transient directory reads);
* it reads ``/proc`` with ``os.listdir`` / ``os.readlink`` / ``os.stat``
  only — no external process is ever launched (the package's K4(a)
  static pin forbids that path in code);
* every failure is CONTAINED: a scan that cannot run reports
  ``available=False`` with ``deleted_open_bytes=None`` and an error
  text — NEVER a false 0.

Sizing is honest: ``os.stat("/proc/<pid>/fd/<n>")`` resolves the
deleted inode and yields ``st_size``; when that stat fails the entry is
COUNT-ONLY (``count_only_entries``) and the byte total is a LOWER BOUND
(``lower_bound=True``, rendered as "at least" in the alert line).
Entries are filtered to the root mount by ``st_dev`` equality with
``os.stat(root_mount).st_dev``.

The walk is bounded (max pids, max fds, a time budget) and the caller
(the service) gates it at one scan per population per
``owner_tap.SCAN_INTERVAL_S`` (600 s) so a sustained verdict can never
become an expensive ``/proc`` sweep.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any, Callable

from . import owner_tap

logger = logging.getLogger(__name__)

#: The link-target suffix the kernel appends to an unlinked-but-open fd.
DELETED_SUFFIX = " (deleted)"

#: The in-memory last-scan stamps per population (the 600 s gate). Kept
#: here (not only in owner_tap) so the estimate still runs when the
#: owner-notice knob is off.
_LAST_SCAN_AT: dict[str, float] = {}


# ── the scan ───────────────────────────────────────────────────────────


def _unavailable(error: str) -> dict:
    """The fail-closed result: unavailable, NO byte estimate (never 0)."""
    return {
        "available": False,
        "error": error,
        "deleted_open_bytes": None,
        "lower_bound": False,
        "sized_entries": 0,
        "count_only_entries": 0,
        "top_holders": [],
        "unattributed": [],
        "scan_ms": 0,
    }


def _read_comm(pid_dir: str) -> str:
    """The process command name ("" when unreadable)."""
    try:
        with open(os.path.join(pid_dir, "comm"), "rb") as handle:
            return handle.read().decode("utf-8", "replace").strip()
    except OSError:
        return ""


def _pid_dirs(proc_root: str) -> tuple[list[str], bool]:
    """The pid directory names under ``proc_root``.

    ``proc_root`` may also be ONE pid directory (a path holding ``fd``):
    the real-/proc test scans only the test process's own directory.
    Returns ``(names, single)``.
    """
    names = os.listdir(proc_root)
    pids = [name for name in names if name.isdigit()]
    if not pids and "fd" in names:
        return ["."], True
    pids.sort(key=int)
    return pids, False


def scan_deleted_open(
    *,
    proc_root: str = "/proc",
    root_mount: str = "/",
    now_epoch: float | None = None,
    max_pids: int = 5000,
    max_fds: int = 20000,
    budget_s: float = 5.0,
    top_n: int = 10,
    stat_fn: Callable[[str], Any] | None = None,
    engine: Any = None,
    manager: Any = None,
) -> dict:
    """Estimate the deleted-but-open bytes on the root mount.

    Returns the contract dict::

        {"available", "error", "deleted_open_bytes", "lower_bound",
         "sized_entries", "count_only_entries", "top_holders",
         "unattributed", "scan_ms"}

    Every holder is ``{"pid", "comm", "unit", "path", "bytes",
    "fd_count", "size_exact", "instance_id", "evidence"}`` and is
    DEDUPED PER PID: one holder per pid, ``bytes`` = the MAX over that
    pid's deleted fds, ``path`` = the path of that max-bytes fd (first
    encountered on ties), ``fd_count`` = how many deleted fds that pid
    holds. The byte/entry stats still count FDs. ``top_holders`` is
    sorted AFTER the dedup by size_exact descending then bytes
    descending, with count-only entries last; ``top_n`` limits the
    per-pid holders.

    NEVER raises. A ``proc_root`` that cannot be listed yields
    ``available=False`` / ``deleted_open_bytes=None`` with the error
    text ``"<type>: <msg>"``.
    """
    started = time.monotonic()
    stat = stat_fn or os.stat
    result: dict[str, Any] = {
        "available": True,
        "error": "",
        "deleted_open_bytes": 0,
        "lower_bound": False,
        "sized_entries": 0,
        "count_only_entries": 0,
        "top_holders": [],
        "unattributed": [],
        "scan_ms": 0,
    }
    try:
        try:
            root_dev = int(stat(root_mount).st_dev)
        except OSError as exc:
            return _unavailable(f"{type(exc).__name__}: {exc}")
        try:
            pids, single = _pid_dirs(proc_root)
        except OSError as exc:
            return _unavailable(f"{type(exc).__name__}: {exc}")

        rows: list[Any] = []
        try:
            rows = owner_tap._bash_spawn_rows(engine, manager)
        except Exception:  # noqa: BLE001 — no ledger, no attribution
            logger.warning(
                "[disk-watchdog] deleted-open: the spawn-ledger read "
                "failed",
                exc_info=True,
            )

        deadline = started + float(budget_s)
        total = 0
        holders: list[dict] = []
        sized = 0
        count_only = 0
        fds_seen = 0
        truncated = False

        for index, name in enumerate(pids):
            if index >= max_pids or time.monotonic() > deadline:
                truncated = True
                break
            pid_dir = os.path.join(proc_root, name)
            fd_dir = os.path.join(pid_dir, "fd")
            try:
                fd_names = os.listdir(fd_dir)
            except OSError:
                continue  # unreadable pid: skipped silently, counted nothing
            if not fd_names:
                continue
            # Numeric fd order: "first encountered on ties" is then
            # deterministic (listdir order is filesystem-dependent).
            fd_names.sort(
                key=lambda n: (0, int(n)) if n.isdigit() else (1, n)
            )
            comm = _read_comm(pid_dir)
            try:
                pid_value = int(name) if not single else os.getpid()
            except ValueError:
                pid_value = 0
            unit = ""
            instance_id = None
            attributed = False
            # ONE holder per pid: keep the best-ranked fd (sized beats
            # count-only, then max bytes, first encountered on ties).
            best: dict[str, Any] | None = None
            best_key = (-1, -1)
            fd_count = 0
            for fd_name in fd_names:
                fds_seen += 1
                if fds_seen > max_fds or time.monotonic() > deadline:
                    truncated = True
                    break
                fd_path = os.path.join(fd_dir, fd_name)
                try:
                    target = os.readlink(fd_path)
                except OSError:
                    continue  # vanished mid-scan: never raise
                if not target.endswith(DELETED_SUFFIX):
                    continue  # a normal open file: no false positive
                path = target[: -len(DELETED_SUFFIX)]
                if not attributed:
                    attributed = True
                    unit = owner_tap._unit_from_cgroup(
                        owner_tap._read_proc_cgroup(pid_dir)
                    )
                    instance_id = owner_tap._instance_from_cgroup(
                        pid_dir, rows
                    )
                holder: dict[str, Any] = {
                    "pid": pid_value,
                    "comm": comm,
                    "unit": unit,
                    "path": path,
                    "bytes": 0,
                    "size_exact": False,
                    "instance_id": instance_id,
                    "evidence": (
                        "holder-cgroup" if instance_id else ""
                    ),
                }
                try:
                    stat_result = stat(fd_path)
                except OSError:
                    # The former size is gone: COUNT it, never guess one.
                    count_only += 1
                    fd_count += 1
                    key = (0, 0)
                else:
                    st_dev = int(
                        getattr(stat_result, "st_dev", root_dev)
                    )
                    if st_dev != root_dev:
                        continue  # another mount: not the root mount's bytes
                    size = int(getattr(stat_result, "st_size", 0) or 0)
                    total += size
                    sized += 1
                    fd_count += 1
                    holder["bytes"] = size
                    holder["size_exact"] = True
                    key = (1, size)
                if key > best_key:
                    best_key = key
                    best = holder
            if best is not None:
                best["fd_count"] = fd_count
                holders.append(best)
            if truncated:
                break

        ordered = sorted(
            holders,
            key=lambda item: (
                1 if item.get("size_exact") else 0,
                int(item.get("bytes", 0) or 0),
            ),
            reverse=True,
        )
        top = ordered[: max(0, int(top_n))]
        result.update(
            {
                "deleted_open_bytes": int(total),
                "lower_bound": bool(
                    count_only > 0 or truncated
                ),
                "sized_entries": sized,
                "count_only_entries": count_only,
                "top_holders": top,
                "unattributed": [
                    item for item in top if not item.get("instance_id")
                ],
            }
        )
        return result
    except Exception as exc:  # noqa: BLE001 — never raise out of the scan
        logger.warning(
            "[disk-watchdog] deleted-open scan failed: %s: %s",
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        failed = _unavailable(f"{type(exc).__name__}: {exc}")
        failed["scan_ms"] = int((time.monotonic() - started) * 1000)
        return failed
    finally:
        result["scan_ms"] = int((time.monotonic() - started) * 1000)


# ── the alert lines ────────────────────────────────────────────────────


def format_deleted_open_lines(scan: dict, threshold_bytes: int) -> list[str]:
    """The alert lines for one scan (never silent, never a false 0).

    An UNAVAILABLE scan renders its error instead of a number. An
    available scan with ZERO entries (sized + count_only == 0) returns
    ``[]`` — the healthy state emits NO line (never "0.0 B across 0
    entries"). Otherwise it renders the total (prefixed "at least" when
    the estimate is a LOWER BOUND) and the top holders (`` ×N fds``
    appended when a pid holds more than one); ONE extra line appears
    when the estimate EXCEEDS ``threshold_bytes``.
    """
    data = scan if isinstance(scan, dict) else {}
    if not data.get("available"):
        error = str(data.get("error") or "unknown error")
        return [f"deleted-but-open estimate UNAVAILABLE: {error}"]
    total = data.get("deleted_open_bytes")
    if total is None:
        return [
            "deleted-but-open estimate UNAVAILABLE: no byte estimate"
        ]
    sized = int(data.get("sized_entries", 0) or 0)
    count_only = int(data.get("count_only_entries", 0) or 0)
    entries = sized + count_only
    if entries == 0:
        # Zero deleted-open entries is the healthy state: suppress the
        # line entirely (never "0.0 B across 0 entries").
        return []
    prefix = "at least " if data.get("lower_bound") else ""
    line = (
        f"deleted-but-open: {prefix}{owner_tap._human_bytes(total)} "
        f"across {entries} entries ({sized} sized, {count_only} "
        "count-only)"
    )
    holders = data.get("top_holders") or []
    if holders:
        parts = []
        for holder in holders:
            unit = str(holder.get("unit", "") or "")
            who = str(holder.get("comm", "") or "?")
            if unit:
                who = f"{who}, {unit}"
            if holder.get("size_exact"):
                size = owner_tap._human_bytes(holder.get("bytes", 0))
            else:
                size = "size unknown"
            try:
                fd_count = int(holder.get("fd_count", 1) or 1)
            except (TypeError, ValueError):
                fd_count = 1
            fds_note = f" ×{fd_count} fds" if fd_count > 1 else ""
            parts.append(
                f"pid {holder.get('pid', '?')} ({who}) {size}{fds_note}"
            )
        line += "; top: " + "; ".join(parts)
    lines = [line]
    try:
        threshold = int(threshold_bytes or 0)
    except (TypeError, ValueError):
        threshold = 0
    if int(total) > threshold:
        lines.append(
            "deleted-but-open bytes exceed the alert threshold "
            f"{owner_tap._human_bytes(threshold)} "
            "(limits.disk_watchdog_deleted_open_alert_bytes)"
        )
    return lines


# ── the service entry point ────────────────────────────────────────────


async def run_deleted_open(
    service: Any,
    verdict: Any,
    *,
    proc_root: str = "/proc",
    root_mount: str = "/",
    stat_fn: Callable[[str], Any] | None = None,
    now_epoch: float | None = None,
    scan: Callable[..., dict] | None = None,
) -> dict:
    """The gated, never-raising deleted-open pass for one verdict.

    The 600 s per-population gate runs FIRST (the estimate has its own
    in-memory map so it runs even when the owner-notice knob is off);
    the scan runs on a worker thread (``asyncio.to_thread``) so the
    event loop never blocks; the owner notices follow (the shared
    owner-tap helpers + the same 6 h ledger).

    Returns ``{"scanned", "skipped_reason", "scan", "lines",
    "notices_sent"}``. ``skipped_reason`` is ``"scan-interval"`` when
    the gate closed. ``now_epoch`` and ``scan`` are test seams (a frozen
    clock and a stub scanner); production passes neither. NEVER raises.
    """
    result: dict[str, Any] = {
        "scanned": False,
        "skipped_reason": "",
        "scan": None,
        "lines": [],
        "notices_sent": [],
    }
    try:
        population = owner_tap._population(service)
        now = (
            float(now_epoch)
            if now_epoch is not None
            else owner_tap._now_epoch()
        )
        last = _LAST_SCAN_AT.get(population)
        if last is not None and (now - last) < owner_tap.SCAN_INTERVAL_S:
            result["skipped_reason"] = "scan-interval"
            return result
        _LAST_SCAN_AT[population] = now
        engine = getattr(service, "engine", None)
        manager = getattr(service, "manager", None)
        scanner = scan or scan_deleted_open
        scanned = await asyncio.to_thread(
            scanner,
            proc_root=proc_root,
            root_mount=root_mount,
            now_epoch=now,
            stat_fn=stat_fn,
            engine=engine,
            manager=manager,
        )
        result["scanned"] = True
        result["scan"] = scanned
        try:
            threshold = int(
                getattr(service.config, "deleted_open_alert_bytes", 0) or 0
            )
        except (TypeError, ValueError):
            threshold = 0
        result["lines"] = format_deleted_open_lines(scanned, threshold)
        result["notices_sent"] = await owner_tap.notify_deleted_open_holders(
            service, scanned
        )
        return result
    except Exception as exc:  # noqa: BLE001 — never raise out of the lane
        logger.warning(
            "[disk-watchdog] deleted-open pass failed: %s: %s",
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        result["skipped_reason"] = f"error: {type(exc).__name__}: {exc}"
        if not result["lines"]:
            result["lines"] = [
                "deleted-but-open estimate UNAVAILABLE: "
                f"{type(exc).__name__}: {exc}"
            ]
        return result
