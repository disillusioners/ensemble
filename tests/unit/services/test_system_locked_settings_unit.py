"""A5/A6 — SYSTEM-LOCKED settings ("can't disable" includes "can't neuter").

Pins:

* the lock set — ``SYSTEM_LOCKED_KEYS`` is EXACTLY the fourteen
  ``limits.disk_watchdog_*`` keys, enumerated from the settings registry;
* the registry census — ``len(MANAGED_KEYS) == 47`` (disk-cleanup-v2 adds
  seven watchdog knobs, R10 the deleted-open alert threshold,
  pok-store-tooling adds ``limits.pok_family_max``, S2 adds
  ``services.legacy_qa_template_conversion_enabled``, and Empress_Lovely_Care
  wave 1 adds ``empress_lovely_care.enabled``; a new key must be a
  deliberate, re-pinned act);
* the service refusal — ``SettingsService.set_override`` AND
  ``clear_override`` raise the typed ``SystemSettingReadOnlyError``
  (``SYSTEM_SETTING_READ_ONLY``) on a locked key; ordinary keys still
  write/clear;
* the FRONT DOOR — the agent ``settings_set`` / ``settings_clear`` tool
  path (a REAL SettingsService wired through the router DI global, the
  exact symbol the tools read) refuses a locked key with an
  ``ERROR:`` string carrying the code, and does NOT write a row;
* the read indicator — ``settings_get`` reports ``locked: true`` /
  ``writable: false`` for a locked key and the inverse for an ordinary one;
* the A6 prose correction — the registry docstring no longer claims
  THIRTY-THREE.

SAFETY FENCE: pure unit tests — an in-memory SQLite engine only; no live
DB, no daemon boot.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel

from daemon.models.app_settings import AppSetting
from daemon.services.settings_service import MANAGED_KEYS, SettingsService
from daemon.services.system_locked_settings import (
    DISK_WATCHDOG_SETTINGS_PREFIX,
    SYSTEM_LOCKED_KEYS,
    SYSTEM_SETTING_READ_ONLY,
    SystemSettingReadOnlyError,
    assert_setting_writable,
    is_locked,
    lock_indicator,
)

LOCKED = {
    "limits.disk_watchdog_mount",
    "limits.disk_watchdog_cap_ratio",
    "limits.disk_watchdog_caution_bytes",
    "limits.disk_watchdog_relay_ratio",
    "limits.disk_watchdog_sample_interval_s",
    "limits.disk_watchdog_sustain_s",
    "limits.disk_watchdog_critical_sustain_s",
    "limits.disk_watchdog_min_spacing_s",
    "limits.disk_watchdog_backoff_base_s",
    "limits.disk_watchdog_backoff_cap_s",
    "limits.disk_watchdog_noop_threshold_bytes",
    "limits.disk_watchdog_owner_notice_enabled",
    "limits.disk_watchdog_owner_size_floor_bytes",
    "limits.disk_watchdog_deleted_open_alert_bytes",
    "limits.disk_watchdog_stage_tree_repo",
}

ORDINARY = "limits.worker_pool_size"


# ── the lock set + census ──────────────────────────────────────────────


def test_locked_set_is_exactly_the_fourteen_disk_watchdog_keys():
    assert SYSTEM_LOCKED_KEYS == LOCKED
    assert all(k.startswith(DISK_WATCHDOG_SETTINGS_PREFIX) for k in SYSTEM_LOCKED_KEYS)


def test_locked_set_is_enumerated_from_the_registry():
    """No hand-list: every locked key is registered, and every
    registry key in the watchdog namespace is locked."""
    assert SYSTEM_LOCKED_KEYS <= set(MANAGED_KEYS)
    registry_watchdog = {
        k for k in MANAGED_KEYS if k.startswith(DISK_WATCHDOG_SETTINGS_PREFIX)
    }
    assert registry_watchdog == SYSTEM_LOCKED_KEYS


def test_managed_keys_census_stays_forty_seven():
    """disk-cleanup-v2 adds SEVEN watchdog knobs (35 -> 42), R10 the
    deleted-open alert threshold (42 -> 43), pok-store-tooling the
    POK family admission bound (43 -> 44) and S2 the legacy-Q&A-template
    conversion kill switch (44 -> 45) — a count change must be
    deliberate.
    RE-PINNED 46 -> 47 (Empress_Lovely_Care wave 1): ONE new DB/ENV-ONLY
    ManagedKeySpec — empress_lovely_care.enabled (env_var Empress_Lovely_Care,
    default False, config_path=None). Plain registry-tracker update."""
    assert len(MANAGED_KEYS) == 47


def test_empress_lovely_care_key_is_not_system_locked():
    """The Empress_Lovely_Care flag is a MANAGED key but NOT a system-locked one.

    It belongs to the Emperor (the operator), not to the daemon-owned
    disk-watchdog system row: the lock set is prefix-derived
    (``limits.disk_watchdog_``) and the flag is not in that namespace —
    so the write chokepoint must NOT refuse it (the operator-only fences
    are the tool layer + the auth-off DB-arm refusal, NOT the lock).
    """
    assert "empress_lovely_care.enabled" in MANAGED_KEYS
    assert "empress_lovely_care.enabled" not in SYSTEM_LOCKED_KEYS
    assert not is_locked("empress_lovely_care.enabled")
    assert lock_indicator("empress_lovely_care.enabled") == {
        "locked": False,
        "writable": True,
    }
    # The chokepoint does not raise for it.
    assert_setting_writable("empress_lovely_care.enabled")


def test_is_locked_and_indicator():
    assert is_locked("limits.disk_watchdog_cap_ratio")
    assert not is_locked(ORDINARY)
    assert lock_indicator("limits.disk_watchdog_cap_ratio") == {
        "locked": True,
        "writable": False,
    }
    assert lock_indicator(ORDINARY) == {"locked": False, "writable": True}


def test_assert_setting_writable_refuses_the_typed_code():
    with pytest.raises(SystemSettingReadOnlyError) as ei:
        assert_setting_writable("limits.disk_watchdog_mount")
    assert ei.value.code == SYSTEM_SETTING_READ_ONLY
    assert "SYSTEM_SETTING_READ_ONLY" in str(ei.value)
    assert "can't neuter" in str(ei.value).lower() or "neuter" in str(ei.value)
    # An ordinary key passes.
    assert_setting_writable(ORDINARY)


def test_a6_prose_no_longer_claims_thirty_three():
    import daemon.services.settings_service as module

    doc = module.__doc__ or ""
    assert "THIRTY-THREE" not in doc
    assert "THIRTY-FIVE" in doc


# ── the service layer ──────────────────────────────────────────────────


@pytest.fixture
def service() -> SettingsService:
    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(engine, tables=[AppSetting.__table__])
    return SettingsService(engine=engine)


def test_set_override_refuses_a_locked_key(service: SettingsService):
    with pytest.raises(SystemSettingReadOnlyError):
        service.set_override("limits.disk_watchdog_cap_ratio", 0.99, updated_by="t")
    # Nothing was written.
    assert service.get_overrides() == {}


def test_clear_override_refuses_a_locked_key(service: SettingsService):
    with pytest.raises(SystemSettingReadOnlyError):
        service.clear_override("limits.disk_watchdog_cap_ratio")


def test_set_and_clear_still_work_for_an_ordinary_key(service: SettingsService):
    spec = MANAGED_KEYS[ORDINARY]
    service.set_override(ORDINARY, spec.default, updated_by="t")
    assert ORDINARY in service.get_overrides()
    assert service.clear_override(ORDINARY) is True


# ── the FRONT DOOR (the agent tool path) ───────────────────────────────


@pytest.fixture
def wired_router_di(monkeypatch, service):
    """Wire the REAL service into the router DI global the tools read."""
    from daemon.routers import settings as settings_router

    monkeypatch.setattr(settings_router, "_settings_service", service)
    yield service
    monkeypatch.setattr(settings_router, "_settings_service", None)


def _tool(name: str):
    from daemon.tools.settings_tools import create_settings_tools

    for tool_obj in create_settings_tools(None, "inst-lock-1"):
        if tool_obj.name == name:
            return tool_obj
    raise AssertionError(f"tool {name!r} not found")


def test_front_door_settings_set_cannot_change_a_locked_key(wired_router_di):
    """The agent tool (the front door that holds settings_set) is blocked
    by the SERVICE refusal — an ERROR echo carrying the typed code, and
    no DB row."""
    result = _tool("settings_set").invoke(
        {"key": "limits.disk_watchdog_cap_ratio", "value": 0.99}
    )
    assert isinstance(result, str)
    assert result.startswith("ERROR:")
    assert SYSTEM_SETTING_READ_ONLY in result
    assert wired_router_di.get_overrides() == {}


def test_front_door_settings_clear_cannot_clear_a_locked_key(wired_router_di):
    result = _tool("settings_clear").invoke(
        {"key": "limits.disk_watchdog_sustain_s"}
    )
    assert isinstance(result, str)
    assert result.startswith("ERROR:")
    assert SYSTEM_SETTING_READ_ONLY in result


def test_front_door_settings_get_reports_the_lock_indicator(wired_router_di):
    locked = _tool("settings_get").invoke(
        {"key": "limits.disk_watchdog_cap_ratio"}
    )
    import json

    payload = json.loads(locked)
    assert payload["locked"] is True
    assert payload["writable"] is False

    ordinary = json.loads(_tool("settings_get").invoke({"key": ORDINARY}))
    assert ordinary["locked"] is False
    assert ordinary["writable"] is True
