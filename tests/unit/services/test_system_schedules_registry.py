"""C1 — the SYSTEM SCHEDULE registry: the code-owned row shape.

The registry is the ONE truth of the daemon-owned schedule rows' shape.
This file pins:

* MEMBER #1 (the disk cleanup backstop) — its key, label, condition,
  payload and thresholds;
* the registry's INVARIANTS (unique keys, a condition on every member,
  a threshold prefix on every member);
* the default-thresholds TABLE (the six ``limits.disk_watchdog_*`` keys
  and their defaults, read from the canonical constants);
* the documented "HOW MEMBER #2 IS ADDED" procedure — the registry must
  stay the single place a member is declared (a member wired anywhere
  else would be a second truth).

K4(a): in-process only — no DSN, no ``--allow-db``, no subprocess.
"""

from __future__ import annotations

import pathlib

import pytest

from daemon.services.system_schedules import registry as reg


def test_member_one_is_the_disk_cleanup_backstop():
    """MEMBER #1 — the disk-watchdog hourly backstop row."""
    member = reg.DISK_WATCHDOG_BACKSTOP
    assert member.key == "disk_watchdog_backstop_v1"
    assert member.label == "disk-watchdog-backstop"
    assert member.owner == "daemon.services.disk_watchdog"
    assert member.trigger_kind == reg.TRIGGER_KIND_METRIC


def test_member_one_carries_the_sustained_breach_condition():
    """The condition reads the watchdog's PUBLISHED breach gauge.

    The old avail-bytes predicate is banned here (the negative pin).
    """
    from daemon.services.disk_watchdog import liveness

    condition = reg.DISK_WATCHDOG_BACKSTOP.condition
    assert condition["type"] == "metric"
    assert condition["metric"] == liveness.GAUGE_SUSTAINED
    assert condition["op"] == "gte"
    assert condition["threshold"] == 1
    assert condition["on_no_data"] == "closed"
    # The banned predicate must not reappear in the shape.
    assert "ensemble_disk_avail_bytes" not in str(condition)
    assert "lt" != str(condition["op"])


def test_member_one_is_the_hourly_ari_pass():
    """The payload is the hourly ari pass (the improvement, not the
    mechanism)."""
    payload = reg.DISK_WATCHDOG_BACKSTOP.payload
    assert payload["agent"] == "ari"
    assert payload["recurrence"] == "cron"
    assert payload["schedule"] == "0 * * * *"
    assert payload["timezone"] == "UTC"
    assert payload["local_time"] == ""
    assert payload["instance_mode"] == "new_instance"
    assert "not the mechanism" in payload["message"]


def test_the_config_json_carries_the_system_key():
    """The IDENTITY lives in the config (``system_key``) — never in the
    label."""
    config = reg.DISK_WATCHDOG_BACKSTOP.config_json()
    assert config["system_key"] == "disk_watchdog_backstop_v1"
    assert config["condition"] == dict(
        reg.DISK_WATCHDOG_BACKSTOP.condition
    )
    for key, value in reg.DISK_WATCHDOG_BACKSTOP.payload.items():
        assert config[key] == value


def test_every_member_is_well_formed_and_unique():
    """The registry's invariants (a malformed member would mint a row
    the central core cannot fire)."""
    keys = reg.registry_keys()
    assert len(keys) == len(set(keys)), "duplicate system key"
    assert keys, "the registry is empty"
    for member in reg.SYSTEM_SCHEDULES:
        assert member.key and member.label and member.owner
        assert member.condition.get("type") == member.trigger_kind
        assert member.condition.get("metric")
        assert member.condition.get("op")
        assert member.threshold_keys
        for key in member.threshold_keys:
            assert key.startswith(member.settings_key_prefix)
        assert member.enabled_default is True
        assert member.autostart_default is True


def test_the_default_thresholds_table_is_the_six_managed_keys():
    """C3 — the default-thresholds table (the report's table).

    The DEFAULTS come from ``daemon/constants.py`` (the canonical
    constant) — the registry never restates a value.
    """
    from daemon import constants

    table = {
        row["settings_key"]: row["default"]
        for row in reg.default_threshold_table()
    }
    assert table == {
        "limits.disk_watchdog_mount": constants.DISK_WATCHDOG_MOUNT,
        "limits.disk_watchdog_cap_ratio": constants.DISK_WATCHDOG_CAP_RATIO,
        "limits.disk_watchdog_caution_bytes": (
            constants.DISK_WATCHDOG_CAUTION_BYTES
        ),
        "limits.disk_watchdog_relay_ratio": constants.DISK_WATCHDOG_RELAY_RATIO,
        "limits.disk_watchdog_sample_interval_s": (
            constants.DISK_WATCHDOG_SAMPLE_INTERVAL_S
        ),
        "limits.disk_watchdog_sustain_s": constants.DISK_WATCHDOG_SUSTAIN_S,
    }
    assert table["limits.disk_watchdog_mount"] == "/"
    assert table["limits.disk_watchdog_cap_ratio"] == 0.90
    assert table["limits.disk_watchdog_caution_bytes"] == 12884901888
    assert table["limits.disk_watchdog_relay_ratio"] == 0.95
    assert table["limits.disk_watchdog_sample_interval_s"] == 60
    assert table["limits.disk_watchdog_sustain_s"] == 300


def test_the_thresholds_are_the_settings_registry_keys():
    """The registry's threshold keys are REAL managed keys (the
    settings registry is where their defaults live)."""
    from daemon.services.settings_service import MANAGED_KEYS

    for key in reg.DISK_WATCHDOG_BACKSTOP.threshold_keys:
        assert key in MANAGED_KEYS, key


def test_the_registry_documents_how_member_two_is_added():
    """The "HOW MEMBER #2 IS ADDED" procedure is DOCUMENTED in the
    module (the registry must stay the single declaration site)."""
    source = pathlib.Path(reg.__file__).read_text(encoding="utf-8")
    assert "HOW MEMBER #2 IS ADDED" in source
    assert "Append it to :data:`SYSTEM_SCHEDULES`" in source


def test_get_definition_resolves_by_system_key():
    assert reg.get_definition("disk_watchdog_backstop_v1") is (
        reg.DISK_WATCHDOG_BACKSTOP
    )
    assert reg.get_definition("nope") is None


def test_the_watchdog_reads_its_shape_from_the_registry():
    """ONE truth: the watchdog's public constants are the registry's."""
    from daemon.services.disk_watchdog.service import (
        BACKSTOP_LABEL,
        BACKSTOP_SYSTEM_KEY,
    )

    assert BACKSTOP_SYSTEM_KEY == reg.DISK_WATCHDOG_BACKSTOP.key
    assert BACKSTOP_LABEL == reg.DISK_WATCHDOG_BACKSTOP.label


@pytest.mark.parametrize(
    "member",
    reg.SYSTEM_SCHEDULES,
    ids=[m.key for m in reg.SYSTEM_SCHEDULES],
)
def test_no_member_binds_an_instance(member):
    """A system row is bound to NO instance (the C1 carrier is never
    written for it) — the shape must not carry an instance key."""
    config = member.config_json()
    assert "instance_id" not in config
    assert "instance_mode" in config  # the fired payload's own mode
    assert config["instance_mode"] == "new_instance"
