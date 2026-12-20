"""``daemon.systemd_transient`` — a THIN re-export shim (2026-12-19).

**The helper MOVED.**  The implementation now lives in the stdlib-only
leaf module ``daemon/services/ram_guard/platform/systemd_bus.py``.  The
``ram_guard`` package imports NOTHING from ``daemon/`` (arch §7 / §15 B7),
so the shared bus/leaf decisions had to live inside the package; the
permitted import direction ``tools/* → ram_guard`` carries them back out
to ``daemon/tools/upgrade_journal.py`` and
``daemon/services/disk_watchdog/owner_tap.py``.

This module is kept ONLY so the historical import name keeps resolving
(the upgrade/transient tests import ``daemon.systemd_transient``).  It
contains no logic — everything here is a re-export.  New code should
import ``daemon.services.ram_guard.platform.systemd_bus`` directly.
"""

from __future__ import annotations

from daemon.services.ram_guard.platform.systemd_bus import (
    BUS_AUTO,
    BUS_SYSTEM,
    BUS_USER,
    LEGACY_SYSTEM_BUS_WARNING,
    TRANSIENT_BUS_ENV,
    bus_flag,
    client_env,
    configured_bus_preference,
    ensure_user_bus_env,
    leaf_matches_unit,
    resolve_spawn_bus,
    systemctl_argv,
    systemd_run_argv,
    unit_in_cgroup_path,
    unit_leaf,
    unit_leaf_system,
    unit_leaf_user,
    unit_name_from_leaf,
    user_bus_env,
    user_bus_path,
    user_manager_available,
    user_runtime_dir,
)

__all__ = [
    "BUS_AUTO",
    "BUS_SYSTEM",
    "BUS_USER",
    "LEGACY_SYSTEM_BUS_WARNING",
    "TRANSIENT_BUS_ENV",
    "bus_flag",
    "client_env",
    "configured_bus_preference",
    "ensure_user_bus_env",
    "leaf_matches_unit",
    "resolve_spawn_bus",
    "systemctl_argv",
    "systemd_run_argv",
    "unit_in_cgroup_path",
    "unit_leaf",
    "unit_leaf_system",
    "unit_leaf_user",
    "unit_name_from_leaf",
    "user_bus_env",
    "user_bus_path",
    "user_manager_available",
    "user_runtime_dir",
]
