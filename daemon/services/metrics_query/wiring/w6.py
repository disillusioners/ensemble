"""The W6 CLUSTER — F25, the host-resource family (PART A).

ONE family, SIXTEEN unlabelled gauges, ONE pull adapter.  The family
reads HOST resources (disk, memory, swap, load, cpu count, PSI) through
REAL pull readers — process-local reads, no DB.  Alerting logic lives in
M2/M3; this module owns the readers + the adapter + the readings contract.

THE SIXTEEN GAUGES
-------------------
===============================================================  ======  ==========  ==========
metric                                                           kind    labels      durability
===============================================================  ======  ==========  ==========
``ensemble_disk_size_bytes``                                     gauge   (none)      process
``ensemble_disk_used_bytes``                                     gauge   (none)      process
``ensemble_disk_avail_bytes``                                    gauge   (none)      process
``ensemble_disk_used_ratio``                                     gauge   (none)      process
``ensemble_mem_total_bytes``                                     gauge   (none)      process
``ensemble_mem_available_bytes``                                  gauge   (none)      process
``ensemble_mem_used_ratio``                                      gauge   (none)      process
``ensemble_swap_used_bytes``                                     gauge   (none)      process
``ensemble_swap_used_ratio``                                     gauge   (none)      process
``ensemble_load1``                                               gauge   (none)      process
``ensemble_load5``                                               gauge   (none)      process
``ensemble_load15``                                              gauge   (none)      process
``ensemble_cpu_count``                                           gauge   (none)      process
``ensemble_pressure_cpu_some_avg10``                              gauge   (none)      process
``ensemble_pressure_memory_some_avg10``                           gauge   (none)      process
``ensemble_pressure_io_some_avg10``                               gauge   (none)      process
===============================================================  ======  ==========  ==========

MISSING ≠ ZERO (FENCE 8)
------------------------
Every reader returns ``float | None``.  ``None`` ⇒ the adapter skips
``.set()`` AND records ``None`` in :func:`last_readings`.  M3's alert
adapter consumes EXACTLY this contract (``HOST_METRIC_NAMES`` +
``last_readings()`` + ``reset_readings_for_tests()``) — do not rename.

PSI (FENCE 6)
-------------
``/proc/pressure/{cpu,memory,io}`` line ``some avg10=NN.NN``.  An
absent/unreadable file leaves that series UNSET and is logged ONCE per
process per file (the module-level ``_PSI_LOGGED`` set); never raises.

NO SECOND SAMPLING LOOP (FENCE 7)
---------------------------------
One pull adapter (``adapt_f25``) writing via ``metric.set(...)`` in the
sampler's stage A; registered through ``register_w6_adapters()``.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Optional

from daemon.services.metrics_query.wiring.registry import (
    PullAdapter,
    register_family_metric,
    register_pull_adapter,
)
from daemon.services.ram_guard.platform.memory_info import (
    read_mem_available_bytes as _ram_read_mem_available_bytes,
)
from daemon.services.ram_guard.platform.memory_info import (
    read_mem_total_bytes as _ram_read_mem_total_bytes,
)

logger = logging.getLogger(__name__)

CLUSTER = "W6"
FAMILY = "F25"

# ── the 16 names (FENCE 2) ────────────────────────────────────────────────
HOST_METRIC_NAMES: tuple[str, ...] = (
    "ensemble_disk_size_bytes",
    "ensemble_disk_used_bytes",
    "ensemble_disk_avail_bytes",
    "ensemble_disk_used_ratio",
    "ensemble_mem_total_bytes",
    "ensemble_mem_available_bytes",
    "ensemble_mem_used_ratio",
    "ensemble_swap_used_bytes",
    "ensemble_swap_used_ratio",
    "ensemble_load1",
    "ensemble_load5",
    "ensemble_load15",
    "ensemble_cpu_count",
    "ensemble_pressure_cpu_some_avg10",
    "ensemble_pressure_memory_some_avg10",
    "ensemble_pressure_io_some_avg10",
)

# ── re-export the reused readers (FENCE 4) ────────────────────────────────
def read_mem_total_bytes(proc_root: Any = None) -> Optional[int]:
    pr = proc_root if proc_root is not None else PROC_ROOT
    try:
        return _ram_read_mem_total_bytes(pr)
    except Exception:  # noqa: BLE001 — never raise
        return None


def read_mem_available_bytes(proc_root: Any = None) -> Optional[int]:
    pr = proc_root if proc_root is not None else PROC_ROOT
    try:
        return _ram_read_mem_available_bytes(pr)
    except Exception:  # noqa: BLE001 — never raise
        return None


# ── module-level process state ─────────────────────────────────────────────
PROC_ROOT: Path = Path("/proc")

_PSI_LOGGED: set[str] = set()

_last_readings: dict[str, Optional[float]] = {
    name: None for name in HOST_METRIC_NAMES
}


def reset_readings_for_tests() -> None:
    """Reset the per-tick readings (and the PSI logged set) for tests."""
    global _last_readings
    _last_readings = {name: None for name in HOST_METRIC_NAMES}
    _PSI_LOGGED.clear()


def last_readings() -> dict[str, Optional[float]]:
    """This tick's readings — ``None`` for unreadable (MISSING ≠ ZERO)."""
    return dict(_last_readings)


# ── the metric registrations (the import IS the registration) ─────────────
_SEAM = (
    "daemon/services/metrics_query/wiring/w6.py::adapt_f25 "
    "(host resources — the daemon data-dir volume)"
)

disk_size_bytes = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_disk_size_bytes",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help=(
        "Total size in bytes of the daemon data-dir volume "
        "(os.statvfs on the daemon data-dir volume)."
    ),
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

disk_used_bytes = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_disk_used_bytes",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help=(
        "Used bytes of the daemon data-dir volume "
        "(os.statvfs on the daemon data-dir volume)."
    ),
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

disk_avail_bytes = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_disk_avail_bytes",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help=(
        "Available bytes of the daemon data-dir volume "
        "(os.statvfs on the daemon data-dir volume)."
    ),
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

disk_used_ratio = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_disk_used_ratio",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help=(
        "Used/size ratio of the daemon data-dir volume "
        "(ensemble_disk_used_bytes / ensemble_disk_size_bytes — NOT df's "
        "Use%/100; os.statvfs on the daemon data-dir volume)."
    ),
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

mem_total_bytes = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_mem_total_bytes",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help="Total host memory in bytes (MemTotal from /proc/meminfo).",
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

mem_available_bytes = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_mem_available_bytes",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help="Available host memory in bytes (MemAvailable from /proc/meminfo).",
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

mem_used_ratio = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_mem_used_ratio",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help="Host memory used ratio = (total - available) / total.",
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

swap_used_bytes = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_swap_used_bytes",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help="Used swap in bytes (SwapTotal - SwapFree from /proc/meminfo).",
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

swap_used_ratio = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_swap_used_ratio",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help="Swap used ratio = (SwapTotal - SwapFree) / SwapTotal (0.0 if SwapTotal == 0).",
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

load1 = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_load1",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help="1-minute load average (first field of /proc/loadavg).",
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

load5 = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_load5",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help="5-minute load average (second field of /proc/loadavg).",
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

load15 = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_load15",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help="15-minute load average (third field of /proc/loadavg).",
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

cpu_count_metric = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_cpu_count",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help="CPU count (os.cpu_count() or sched_getaffinity, safe fallback).",
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

pressure_cpu = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_pressure_cpu_some_avg10",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help="PSI cpu some avg10 (from /proc/pressure/cpu).",
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

pressure_memory = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_pressure_memory_some_avg10",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help="PSI memory some avg10 (from /proc/pressure/memory).",
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

pressure_io = register_family_metric(
    family=FAMILY,
    cluster=CLUSTER,
    name="ensemble_pressure_io_some_avg10",
    kind="gauge",
    verdict="IN",
    seam=_SEAM,
    help="PSI io some avg10 (from /proc/pressure/io).",
    source_idiom="registry",
    durability="process",
    cardinality_weight=1,
)

_METRIC_BY_NAME: dict[str, Any] = {
    "ensemble_disk_size_bytes": disk_size_bytes,
    "ensemble_disk_used_bytes": disk_used_bytes,
    "ensemble_disk_avail_bytes": disk_avail_bytes,
    "ensemble_disk_used_ratio": disk_used_ratio,
    "ensemble_mem_total_bytes": mem_total_bytes,
    "ensemble_mem_available_bytes": mem_available_bytes,
    "ensemble_mem_used_ratio": mem_used_ratio,
    "ensemble_swap_used_bytes": swap_used_bytes,
    "ensemble_swap_used_ratio": swap_used_ratio,
    "ensemble_load1": load1,
    "ensemble_load5": load5,
    "ensemble_load15": load15,
    "ensemble_cpu_count": cpu_count_metric,
    "ensemble_pressure_cpu_some_avg10": pressure_cpu,
    "ensemble_pressure_memory_some_avg10": pressure_memory,
    "ensemble_pressure_io_some_avg10": pressure_io,
}


# ── readers ────────────────────────────────────────────────────────────────

def _data_dir() -> Path:
    return Path(
        os.environ.get("ENSEMBLE_DATA_DIR") or os.environ.get("DATA_DIR") or "."
    ).resolve()


def read_disk_size_bytes(path: Any = None) -> Optional[float]:
    p = path if path is not None else _data_dir()
    try:
        st = os.statvfs(p)
        return float(st.f_blocks * st.f_frsize)
    except Exception:  # noqa: BLE001
        return None


def read_disk_used_bytes(path: Any = None) -> Optional[float]:
    p = path if path is not None else _data_dir()
    try:
        st = os.statvfs(p)
        return float((st.f_blocks - st.f_bfree) * st.f_frsize)
    except Exception:  # noqa: BLE001
        return None


def read_disk_avail_bytes(path: Any = None) -> Optional[float]:
    p = path if path is not None else _data_dir()
    try:
        st = os.statvfs(p)
        return float(st.f_bavail * st.f_frsize)
    except Exception:  # noqa: BLE001
        return None


def read_disk_used_ratio(path: Any = None) -> Optional[float]:
    size = read_disk_size_bytes(path)
    used = read_disk_used_bytes(path)
    if size is None or used is None or size == 0:
        return None
    return used / size


def read_swap_total_bytes(proc_root: Any = None) -> Optional[int]:
    pr = proc_root if proc_root is not None else PROC_ROOT
    try:
        text = (Path(pr) / "meminfo").read_text()
    except (OSError, ValueError):
        return None
    for line in text.splitlines():
        if line.startswith("SwapTotal:"):
            parts = line.split(":", 1)[1].split()
            if not parts:
                return None
            try:
                return int(parts[0]) * 1024
            except (ValueError, TypeError):
                return None
    return None


def read_swap_free_bytes(proc_root: Any = None) -> Optional[int]:
    pr = proc_root if proc_root is not None else PROC_ROOT
    try:
        text = (Path(pr) / "meminfo").read_text()
    except (OSError, ValueError):
        return None
    for line in text.splitlines():
        if line.startswith("SwapFree:"):
            parts = line.split(":", 1)[1].split()
            if not parts:
                return None
            try:
                return int(parts[0]) * 1024
            except (ValueError, TypeError):
                return None
    return None


def read_swap_used_bytes(proc_root: Any = None) -> Optional[int]:
    total = read_swap_total_bytes(proc_root)
    free = read_swap_free_bytes(proc_root)
    if total is None or free is None:
        return None
    return total - free


def read_swap_bytes(proc_root: Any = None) -> tuple[Optional[int], Optional[int]]:
    """Return (used_bytes, total_bytes) or (None, None)."""
    total = read_swap_total_bytes(proc_root)
    free = read_swap_free_bytes(proc_root)
    if total is None or free is None:
        return (None, None)
    return (total - free, total)


def read_loadavg(path: Any = None) -> Optional[tuple[float, float, float]]:
    p = path if path is not None else (PROC_ROOT / "loadavg")
    try:
        text = Path(p).read_text()
    except (OSError, ValueError):
        return None
    parts = text.split()
    if len(parts) < 3:
        return None
    try:
        return (float(parts[0]), float(parts[1]), float(parts[2]))
    except (ValueError, TypeError):
        return None


def read_load1(path: Any = None) -> Optional[float]:
    r = read_loadavg(path)
    return r[0] if r else None


def read_load5(path: Any = None) -> Optional[float]:
    r = read_loadavg(path)
    return r[1] if r else None


def read_load15(path: Any = None) -> Optional[float]:
    r = read_loadavg(path)
    return r[2] if r else None


def read_cpu_count() -> Optional[float]:
    try:
        c = os.cpu_count()
        if c:
            return float(c)
    except Exception:  # noqa: BLE001
        pass
    try:
        return float(len(os.sched_getaffinity(0)))
    except Exception:  # noqa: BLE001
        pass
    return None


def read_psi_some_avg10(resource: str, proc_root: Any = None) -> Optional[float]:
    pr = proc_root if proc_root is not None else PROC_ROOT
    path = Path(pr) / "pressure" / resource
    key = str(path)
    try:
        text = path.read_text()
    except (OSError, ValueError):
        if key not in _PSI_LOGGED:
            _PSI_LOGGED.add(key)
            logger.warning("metrics wiring: PSI file absent/unreadable: %s", path)
        return None
    for line in text.splitlines():
        if line.startswith("some"):
            for token in line.split():
                if token.startswith("avg10="):
                    try:
                        return float(token.split("=", 1)[1])
                    except (ValueError, TypeError):
                        return None
    return None


def read_pressure_cpu_some_avg10(proc_root: Any = None) -> Optional[float]:
    return read_psi_some_avg10("cpu", proc_root)


def read_pressure_memory_some_avg10(proc_root: Any = None) -> Optional[float]:
    return read_psi_some_avg10("memory", proc_root)


def read_pressure_io_some_avg10(proc_root: Any = None) -> Optional[float]:
    return read_psi_some_avg10("io", proc_root)


# ── aliases (convenience) ─────────────────────────────────────────────────
read_swap = read_swap_bytes
read_load = read_loadavg
read_psi = read_psi_some_avg10


# ── the F25 pull adapter ──────────────────────────────────────────────────
def adapt_f25(sampler: Any) -> None:
    """F25 — the host-resource family (16 unlabelled gauges)."""
    global _last_readings
    # Invalidate the readings map at ENTRY: the alert adapter is
    # registered LAST in the same stage-A tick and reads
    # ``last_readings()``; if this adapter raises mid-body, an all-None
    # map makes it evaluate UNKNOWN (honest) instead of the PREVIOUS
    # tick's values (stale — freezes alerts).  Do NOT swallow: the
    # exception propagates (the sampler already logs a broken adapter
    # and continues the tick); the final assignment below still lands
    # the real readings on a healthy tick.
    _last_readings = {name: None for name in HOST_METRIC_NAMES}
    readings: dict[str, Optional[float]] = {name: None for name in HOST_METRIC_NAMES}

    # Disk — os.statvfs on the daemon data-dir volume.
    path = _data_dir()
    disk_size = disk_used = disk_avail = disk_ratio = None
    try:
        st = os.statvfs(path)
        disk_size = float(st.f_blocks * st.f_frsize)
        disk_used = float((st.f_blocks - st.f_bfree) * st.f_frsize)
        disk_avail = float(st.f_bavail * st.f_frsize)
        if disk_size:
            disk_ratio = disk_used / disk_size
    except Exception:  # noqa: BLE001 — never raise
        disk_size = disk_used = disk_avail = disk_ratio = None
    readings["ensemble_disk_size_bytes"] = disk_size
    readings["ensemble_disk_used_bytes"] = disk_used
    readings["ensemble_disk_avail_bytes"] = disk_avail
    readings["ensemble_disk_used_ratio"] = disk_ratio

    # Memory — reuse ram_guard readers.
    mem_total_raw = read_mem_total_bytes(PROC_ROOT)
    mem_avail_raw = read_mem_available_bytes(PROC_ROOT)
    mem_total = float(mem_total_raw) if mem_total_raw is not None else None
    mem_avail = float(mem_avail_raw) if mem_avail_raw is not None else None
    mem_ratio = None
    if mem_total is not None and mem_avail is not None and mem_total != 0:
        mem_ratio = (mem_total - mem_avail) / mem_total
    readings["ensemble_mem_total_bytes"] = mem_total
    readings["ensemble_mem_available_bytes"] = mem_avail
    readings["ensemble_mem_used_ratio"] = mem_ratio

    # Swap.
    swap_total_raw = read_swap_total_bytes()
    swap_free_raw = read_swap_free_bytes()
    swap_used_val = None
    swap_ratio_val = None
    if swap_total_raw is not None and swap_free_raw is not None:
        used = swap_total_raw - swap_free_raw
        swap_used_val = float(used)
        if swap_total_raw > 0:
            swap_ratio_val = used / swap_total_raw
        else:
            swap_ratio_val = 0.0
    readings["ensemble_swap_used_bytes"] = swap_used_val
    readings["ensemble_swap_used_ratio"] = swap_ratio_val

    # Load.
    load = read_loadavg()
    readings["ensemble_load1"] = load[0] if load else None
    readings["ensemble_load5"] = load[1] if load else None
    readings["ensemble_load15"] = load[2] if load else None

    # CPU count.
    readings["ensemble_cpu_count"] = read_cpu_count()

    # PSI.
    readings["ensemble_pressure_cpu_some_avg10"] = read_pressure_cpu_some_avg10()
    readings["ensemble_pressure_memory_some_avg10"] = read_pressure_memory_some_avg10()
    readings["ensemble_pressure_io_some_avg10"] = read_pressure_io_some_avg10()

    _last_readings = readings

    # Write to registry (MISSING ≠ ZERO: skip None).
    for name, value in readings.items():
        if value is None:
            continue
        try:
            _METRIC_BY_NAME[name].set(value)
        except Exception:  # noqa: BLE001
            logger.debug("metrics wiring: F25 set failed for %s", name, exc_info=True)


def register_w6_adapters() -> tuple[PullAdapter, ...]:
    """Register the W6 pull adapter (the sampler's stage A)."""
    adapters: tuple[tuple[str, PullAdapter], ...] = (("F25", adapt_f25),)
    for family, adapter in adapters:
        register_pull_adapter(family, adapter)
    return tuple(adapter for _family, adapter in adapters)


__all__ = [
    "HOST_METRIC_NAMES",
    "adapt_f25",
    "last_readings",
    "read_cpu_count",
    "read_disk_avail_bytes",
    "read_disk_size_bytes",
    "read_disk_used_bytes",
    "read_disk_used_ratio",
    "read_load1",
    "read_load5",
    "read_load15",
    "read_loadavg",
    "read_mem_available_bytes",
    "read_mem_total_bytes",
    "read_pressure_cpu_some_avg10",
    "read_pressure_io_some_avg10",
    "read_pressure_memory_some_avg10",
    "read_psi_some_avg10",
    "read_swap_bytes",
    "read_swap_free_bytes",
    "read_swap_total_bytes",
    "read_swap_used_bytes",
    "register_w6_adapters",
    "reset_readings_for_tests",
]
