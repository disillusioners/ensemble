"""Config resolution acceptance: the one-truth chain, the NEUTRAL
posture (dispatch fail-closed / alert fail-open), semantic ordering."""

from __future__ import annotations

import pytest


def test_resolve_succeeds_with_defaults(engine, monkeypatch):
    """With no DB/env tiers, the six keys resolve to the constants
    defaults (the registry's default tier) and config is VALID."""
    from daemon.constants import (
        DISK_WATCHDOG_CAUTION_BYTES,
        DISK_WATCHDOG_CAP_RATIO,
        DISK_WATCHDOG_MOUNT,
        DISK_WATCHDOG_RELAY_RATIO,
        DISK_WATCHDOG_SAMPLE_INTERVAL_S,
        DISK_WATCHDOG_SUSTAIN_S,
    )
    from daemon.services import settings_service
    from daemon.services.disk_watchdog.config import resolve_watchdog_config

    for var in (
        "LIMITS_DISK_WATCHDOG_MOUNT",
        "LIMITS_DISK_WATCHDOG_CAP_RATIO",
        "LIMITS_DISK_WATCHDOG_CAUTION_BYTES",
        "LIMITS_DISK_WATCHDOG_RELAY_RATIO",
        "LIMITS_DISK_WATCHDOG_SAMPLE_INTERVAL_S",
        "LIMITS_DISK_WATCHDOG_SUSTAIN_S",
    ):
        monkeypatch.delenv(var, raising=False)
    settings_service.set_settings_resolution_snapshot(None)
    cfg = resolve_watchdog_config(engine)
    assert cfg.valid is True
    assert cfg.mount == DISK_WATCHDOG_MOUNT
    assert cfg.cap_ratio == DISK_WATCHDOG_CAP_RATIO
    assert cfg.caution_bytes == DISK_WATCHDOG_CAUTION_BYTES
    assert cfg.relay_ratio == DISK_WATCHDOG_RELAY_RATIO
    assert cfg.sample_interval_s == DISK_WATCHDOG_SAMPLE_INTERVAL_S
    assert cfg.sustain_s == DISK_WATCHDOG_SUSTAIN_S


def test_resolve_invalid_ordering_degrades_neutral(engine):
    """relay <= cap is an INVALID config → valid=False with a reason
    (the schema cannot express cross-key ordering; config can)."""
    from daemon.services import settings_service
    from daemon.services.disk_watchdog.config import resolve_watchdog_config

    settings_service.set_settings_resolution_snapshot(
        {"limits.disk_watchdog_cap_ratio": {"yaml_value": 0.95, "default": 0.90}}
    )
    try:
        cfg = resolve_watchdog_config(engine)
        assert cfg.valid is False
        assert "relay_ratio" in cfg.invalid_reason
        assert cfg.cap_ratio == 0.95  # the yaml tier WON the ladder
    finally:
        settings_service.set_settings_resolution_snapshot(None)


def test_resolve_failure_degrades_neutral(monkeypatch):
    """A resolver failure (no snapshot service / unknown key) yields a
    degraded config — never a raise."""
    from daemon.services.disk_watchdog import config as cfg_mod

    def _boom(*_a, **_k):
        raise RuntimeError("settings unavailable")

    monkeypatch.setattr(
        "daemon.services.settings_service.get_settings_resolution_snapshot",
        _boom,
    )
    cfg = cfg_mod.resolve_watchdog_config(None)
    assert cfg.valid is False
    assert "settings unavailable" in cfg.invalid_reason


def test_degraded_config_verdict_fail_closes(engine):
    """NEUTRAL: a degraded config NEVER authorises a dispatch — the
    verdict is not sustained and the reason says fail-closed/fail-open."""
    from daemon.services.disk_watchdog.config import WatchdogConfig
    from daemon.services.disk_watchdog.evaluator import Evaluator

    bad = WatchdogConfig(
        mount="/",
        cap_ratio=0.90,
        caution_bytes=100,
        relay_ratio=0.90,
        sample_interval_s=60,
        sustain_s=300,
        valid=False,
        invalid_reason="relay <= cap",
    )
    ev = Evaluator(bad)
    samples = _two_breach_samples()
    verdict = ev.evaluate(samples)
    assert verdict.sustained is False
    assert verdict.token == ""
    assert "fail-closed" in verdict.reason
    assert "fail-open" in verdict.reason


def _two_breach_samples():
    from .conftest import make_sample

    return [
        make_sample(used_ratio=0.99, offset_s=0.0),
        make_sample(used_ratio=0.99, offset_s=300.0),
    ]


def test_sustain_s_key_in_roster():
    """The sixth key rode the SAME one-truth chain: constants → Field →
    registry, with the pinned bounds."""
    from daemon.config import LimitsConfig
    from daemon.constants import DISK_WATCHDOG_SUSTAIN_S
    from daemon.services.settings_service import MANAGED_KEYS

    spec = MANAGED_KEYS["limits.disk_watchdog_sustain_s"]
    assert spec.default == DISK_WATCHDOG_SUSTAIN_S
    assert spec.env_var == "LIMITS_DISK_WATCHDOG_SUSTAIN_S"
    assert spec.ge == 10 and spec.le == 86400
    assert spec.requires_restart is True
    field = LimitsConfig.model_fields["disk_watchdog_sustain_s"]
    assert field.default == DISK_WATCHDOG_SUSTAIN_S


def test_resolve_exposes_all_fourteen_keys(engine, monkeypatch):
    """disk-cleanup-v2: the seven trigger-matrix knobs ride the SAME
    one-truth chain; R10 adds the deleted-open alert threshold as the
    fourteenth. `as_dict` exposes all 14 + the validity pair."""
    from daemon.constants import (
        DISK_WATCHDOG_BACKOFF_BASE_S,
        DISK_WATCHDOG_BACKOFF_CAP_S,
        DISK_WATCHDOG_CRITICAL_SUSTAIN_S,
        DISK_WATCHDOG_DELETED_OPEN_ALERT_BYTES,
        DISK_WATCHDOG_MIN_SPACING_S,
        DISK_WATCHDOG_NOOP_THRESHOLD_BYTES,
        DISK_WATCHDOG_OWNER_NOTICE_ENABLED,
        DISK_WATCHDOG_OWNER_SIZE_FLOOR_BYTES,
    )
    from daemon.services import settings_service
    from daemon.services.disk_watchdog.config import (
        KEYS,
        resolve_watchdog_config,
    )

    assert len(KEYS) == 14
    assert len(set(KEYS)) == 14
    for var in (
        "LIMITS_DISK_WATCHDOG_CRITICAL_SUSTAIN_S",
        "LIMITS_DISK_WATCHDOG_DELETED_OPEN_ALERT_BYTES",
        "LIMITS_DISK_WATCHDOG_MIN_SPACING_S",
        "LIMITS_DISK_WATCHDOG_BACKOFF_BASE_S",
        "LIMITS_DISK_WATCHDOG_BACKOFF_CAP_S",
        "LIMITS_DISK_WATCHDOG_NOOP_THRESHOLD_BYTES",
        "LIMITS_DISK_WATCHDOG_OWNER_NOTICE_ENABLED",
        "LIMITS_DISK_WATCHDOG_OWNER_SIZE_FLOOR_BYTES",
    ):
        monkeypatch.delenv(var, raising=False)
    settings_service.set_settings_resolution_snapshot(None)
    cfg = resolve_watchdog_config(engine)
    assert cfg.valid is True
    assert cfg.critical_sustain_s == DISK_WATCHDOG_CRITICAL_SUSTAIN_S
    assert cfg.min_spacing_s == DISK_WATCHDOG_MIN_SPACING_S
    assert cfg.backoff_base_s == DISK_WATCHDOG_BACKOFF_BASE_S
    assert cfg.backoff_cap_s == DISK_WATCHDOG_BACKOFF_CAP_S
    assert cfg.noop_threshold_bytes == DISK_WATCHDOG_NOOP_THRESHOLD_BYTES
    assert cfg.owner_notice_enabled == DISK_WATCHDOG_OWNER_NOTICE_ENABLED
    assert cfg.owner_size_floor_bytes == DISK_WATCHDOG_OWNER_SIZE_FLOOR_BYTES
    assert (
        cfg.deleted_open_alert_bytes
        == DISK_WATCHDOG_DELETED_OPEN_ALERT_BYTES
    )
    view = cfg.as_dict()
    for key in (
        "critical_sustain_s",
        "min_spacing_s",
        "backoff_base_s",
        "backoff_cap_s",
        "noop_threshold_bytes",
        "owner_notice_enabled",
        "owner_size_floor_bytes",
        "deleted_open_alert_bytes",
        "valid",
        "invalid_reason",
    ):
        assert key in view
