"""SYSTEM-LOCKED SETTINGS — the "can't disable" half of "can't neuter".

A SYSTEM schedule row owns a small set of managed settings keys: the
``limits.disk_watchdog_*`` threshold knobs (member #1 of the code-owned
system-schedule registry enumerates them as ``threshold_keys``).  The
Emperor's ruling: an agent must not be able to disable the protected lane
— and "can't disable" ALSO means "can't neuter": flipping a threshold to a
value that never fires is the same act as cancelling the row.

WHAT IS LOCKED
--------------
:data:`SYSTEM_LOCKED_KEYS` — ENUMERATED from the settings registry
(``MANAGED_KEYS``) by the ``limits.disk_watchdog`` namespace prefix.  The
registry is the ONE truth for managed keys (the K4(a) static pin already
asserts no enable/disable key exists), so adding a future watchdog knob
extends the lock BY CONSTRUCTION — there is no second hand-maintained list
to drift.  Today the set is the fifteen knobs (commission disk-cleanup-v2 R7
added the seven trigger-matrix keys, R10 added the deleted-but-open
estimate alert threshold, and the aged stage-tree census added the
stage-tree knob):

    limits.disk_watchdog_mount
    limits.disk_watchdog_cap_ratio
    limits.disk_watchdog_caution_bytes
    limits.disk_watchdog_relay_ratio
    limits.disk_watchdog_sample_interval_s
    limits.disk_watchdog_sustain_s
    limits.disk_watchdog_critical_sustain_s
    limits.disk_watchdog_min_spacing_s
    limits.disk_watchdog_backoff_base_s
    limits.disk_watchdog_backoff_cap_s
    limits.disk_watchdog_noop_threshold_bytes
    limits.disk_watchdog_owner_notice_enabled
    limits.disk_watchdog_owner_size_floor_bytes
    limits.disk_watchdog_deleted_open_alert_bytes
    limits.disk_watchdog_stage_tree_repo

The count is pinned in tests/unit/services/test_system_locked_settings_unit.py
(forty-seven managed keys, fifteen locked).

WHERE IT BITES
--------------
* ``SettingsService.set_override`` — REFUSED (typed
  :class:`SystemSettingReadOnlyError`, code ``SYSTEM_SETTING_READ_ONLY``).
* ``SettingsService.clear_override`` — REFUSED with the SAME code (a clear
  is a write: it would drop a DB override back to the env/yaml/default
  tier — still a settings mutation).
* ``settings_get`` — reports the per-key indicator
  ``{"locked": true, "writable": false}`` so a caller can SEE the lock
  before attempting a write.

There is NO agent-reachable override.  The operator path is the daemon
control surface (env / yaml / boot), never a managed-key write.

IMPORT DIRECTION (no cycle): THIS module imports ``MANAGED_KEYS`` from
``daemon.services.settings_service`` at module import; ``settings_service``
imports THIS module LAZILY inside the write methods (a top-level import
there would close the cycle).  ``daemon/tools/settings_tools.py`` imports
``is_locked`` for the read indicator — tools -> services, the clean
direction.
"""

from __future__ import annotations

from daemon.services.settings_service import MANAGED_KEYS

#: The managed-settings namespace the disk-watchdog system row owns.
DISK_WATCHDOG_SETTINGS_PREFIX = "limits.disk_watchdog_"

#: The typed refusal code (closed vocabulary of one — the lock family).
SYSTEM_SETTING_READ_ONLY = "SYSTEM_SETTING_READ_ONLY"

#: The LOCKED keys — ENUMERATED from the registry (never hand-listed).
SYSTEM_LOCKED_KEYS: frozenset[str] = frozenset(
    key for key in MANAGED_KEYS if key.startswith(DISK_WATCHDOG_SETTINGS_PREFIX)
)


class SystemSettingReadOnlyError(ValueError):
    """A managed settings key is SYSTEM-LOCKED — the write is refused.

    ``ValueError`` subclass so the existing typed-rejection envelopes
    (``settings_tools`` ``ERROR: <detail>`` / the settings router's 4xx
    mapping) inherit it without new plumbing.
    """

    code = SYSTEM_SETTING_READ_ONLY

    def __init__(self, key: str, *, verb: str = "set") -> None:
        self.key = key
        self.verb = verb
        super().__init__(
            f"REFUSED [{SYSTEM_SETTING_READ_ONLY}] — managed setting "
            f"{key!r} is SYSTEM-LOCKED: it belongs to a daemon-owned system "
            "lane (the disk-watchdog thresholds) and cannot be "
            f"changed or cleared through the settings interface "
            f"(verb={verb}). 'Can't disable' also means 'can't neuter' — "
            "a threshold that never fires is the same act as cancelling the "
            "protected row. Operator changes go through the daemon control "
            "surface (env / yaml), never a managed-key write "
            "(Emperor's ruling, system-disk-metric-alert commission "
            "2026-12-13)."
        )


def is_locked(key: str) -> bool:
    """True when ``key`` is a SYSTEM-LOCKED managed setting."""
    return key in SYSTEM_LOCKED_KEYS


def lock_indicator(key: str) -> dict[str, bool]:
    """The per-key read indicator: ``{"locked", "writable"}``."""
    locked = is_locked(key)
    return {"locked": locked, "writable": not locked}


def assert_setting_writable(key: str, *, verb: str = "set") -> None:
    """REFUSE a write/clear of a SYSTEM-LOCKED key (the chokepoint).

    Raises :class:`SystemSettingReadOnlyError` carrying
    ``SYSTEM_SETTING_READ_ONLY``.  No-op for every other managed key (and
    for an unregistered key — the registry gate owns that refusal; the
    caller's unknown-key path fires first).
    """
    if is_locked(key):
        raise SystemSettingReadOnlyError(key, verb=verb)


__all__ = [
    "DISK_WATCHDOG_SETTINGS_PREFIX",
    "SYSTEM_SETTING_READ_ONLY",
    "SYSTEM_LOCKED_KEYS",
    "SystemSettingReadOnlyError",
    "is_locked",
    "lock_indicator",
    "assert_setting_writable",
]
