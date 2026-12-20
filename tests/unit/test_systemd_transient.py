"""The ONE bus + cgroup-leaf helper (user-bus transient migration).

Pins ``daemon/systemd_transient.py``:

* bus preference parsing + resolution (user default, explicit system opt-in,
  loud auto fallback) and the LEGACY warning;
* the user-bus discovery env (filled only when missing — an operator
  override wins);
* BOTH cgroup leaf shapes: the user manager's
  ``user.slice/user-<uid>.slice/user@<uid>.service/app.slice/<unit>`` and the
  legacy ``/system.slice/<unit>`` (transition safety — a stale system-bus
  unit must still be recognised after the promote restart);
* unit extraction from a path, including a nested child cgroup.

Hermetic: no systemd, no host bus, no subprocess.
"""
from __future__ import annotations

import logging
import socket
import tempfile
from pathlib import Path

import pytest

from daemon import systemd_transient as st

UID = 1000


def _make_bus_socket(directory: Path | None = None) -> Path:
    """Bind a real AF_UNIX socket (the bus evidence) in a SHORT path.

    AF_UNIX caps the path at ~107 bytes, so the pytest tmp base is too long
    — use a private /tmp scratch dir (never a live-shaped install path).
    """
    base = directory or Path(tempfile.mkdtemp(prefix="ens-st-"))
    path = base / "bus"
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.bind(str(path))
    finally:
        sock.close()
    return path


# ── bus preference ─────────────────────────────────────────────────────────


class TestPreference:
    @pytest.mark.parametrize(
        "raw, expected",
        [
            (None, st.BUS_AUTO),
            ("", st.BUS_AUTO),
            ("   ", st.BUS_AUTO),
            ("junk", st.BUS_AUTO),
            ("USER", st.BUS_USER),
            (" system ", st.BUS_SYSTEM),
            ("auto", st.BUS_AUTO),
        ],
    )
    def test_preference_parsing(self, raw, expected):
        env = {} if raw is None else {st.TRANSIENT_BUS_ENV: raw}
        assert st.configured_bus_preference(env) == expected

    def test_unset_is_auto(self, monkeypatch):
        monkeypatch.delenv(st.TRANSIENT_BUS_ENV, raising=False)
        assert st.configured_bus_preference() == st.BUS_AUTO


class TestResolution:
    def test_user_manager_available_requires_a_socket(self, tmp_path: Path):
        bus = _make_bus_socket()
        try:
            assert st.user_manager_available(bus_path=str(bus)) is True
        finally:
            bus.unlink(missing_ok=True)
            bus.parent.rmdir()
        # A regular file at the path is NOT a bus.
        plain = tmp_path / "plain"
        plain.write_text("x")
        assert st.user_manager_available(bus_path=str(plain)) is False
        assert st.user_manager_available(bus_path=str(tmp_path / "absent")) is False

    def test_auto_prefers_the_user_manager(self):
        bus = _make_bus_socket()
        try:
            chosen, reason = st.resolve_spawn_bus("auto", bus_path=str(bus))
        finally:
            bus.unlink(missing_ok=True)
            bus.parent.rmdir()
        assert chosen == st.BUS_USER
        assert reason == ""

    def test_explicit_user_never_falls_back(self, tmp_path: Path):
        chosen, reason = st.resolve_spawn_bus(
            "user", bus_path=str(tmp_path / "absent")
        )
        assert chosen == st.BUS_USER
        assert "user manager unavailable" in reason

    def test_explicit_system_is_reported_legacy(self, caplog):
        with caplog.at_level(logging.WARNING, logger=st.__name__):
            chosen, reason = st.resolve_spawn_bus("system")
        assert chosen == st.BUS_SYSTEM
        assert "explicit opt-in" in reason
        assert any(
            st.LEGACY_SYSTEM_BUS_WARNING in rec.getMessage()
            for rec in caplog.records
        ), caplog.text

    def test_auto_fallback_to_system_is_loud(self, tmp_path: Path, caplog):
        with caplog.at_level(logging.WARNING, logger=st.__name__):
            chosen, reason = st.resolve_spawn_bus(
                "auto", bus_path=str(tmp_path / "absent")
            )
        assert chosen == st.BUS_SYSTEM
        assert "auto fallback" in reason
        assert any(
            st.LEGACY_SYSTEM_BUS_WARNING in rec.getMessage()
            for rec in caplog.records
        ), caplog.text


# ── the discovery env ──────────────────────────────────────────────────────


class TestBusEnv:
    def test_user_bus_env_names_both_variables(self):
        env = st.user_bus_env(UID)
        assert env == {
            "XDG_RUNTIME_DIR": "/run/user/1000",
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus",
        }

    def test_ensure_fills_only_missing(self):
        original = {"PATH": "/usr/bin", "XDG_RUNTIME_DIR": "/custom/run"}
        filled = st.ensure_user_bus_env(original, UID)
        assert filled["XDG_RUNTIME_DIR"] == "/custom/run"  # operator override wins
        assert filled["DBUS_SESSION_BUS_ADDRESS"] == "unix:path=/run/user/1000/bus"
        assert filled["PATH"] == "/usr/bin"
        # The input mapping is never mutated.
        assert "DBUS_SESSION_BUS_ADDRESS" not in original

    def test_client_env_user_vs_system(self):
        assert st.client_env(st.BUS_SYSTEM, UID) is None
        user_env = st.client_env(st.BUS_USER, UID, environ={"PATH": "/bin"})
        assert user_env["XDG_RUNTIME_DIR"] == "/run/user/1000"
        assert user_env["DBUS_SESSION_BUS_ADDRESS"].startswith("unix:path=/run/user/")


# ── argv assembly ──────────────────────────────────────────────────────────


class TestArgv:
    def test_bus_flag_and_argv_shapes(self):
        assert st.bus_flag(st.BUS_USER) == ["--user"]
        assert st.bus_flag(st.BUS_SYSTEM) == []
        assert st.systemctl_argv(st.BUS_USER, "show", "x") == [
            "systemctl", "--user", "show", "x",
        ]
        assert st.systemctl_argv(st.BUS_SYSTEM, "show", "x") == [
            "systemctl", "show", "x",
        ]
        assert st.systemd_run_argv(st.BUS_USER, "--unit=u") == [
            "systemd-run", "--user", "--unit=u",
        ]


# ── the cgroup leaf matcher (BOTH shapes) ──────────────────────────────────


class TestLeafMatching:
    UNIT = "ensemble-exec-tracking-1.service"
    USER_LEAF = (
        "user.slice/user-1000.slice/user@1000.service/app.slice/"
        + UNIT
    )

    def test_user_leaf(self):
        assert st.unit_leaf_user(self.UNIT, UID) == self.USER_LEAF
        assert st.leaf_matches_unit(self.USER_LEAF, self.UNIT, uid=UID) is True
        assert (
            st.leaf_matches_unit("/" + self.USER_LEAF, self.UNIT, uid=UID)
            is True
        )

    def test_legacy_system_leaf(self):
        legacy = "/system.slice/" + self.UNIT
        assert st.unit_leaf_system(self.UNIT) == legacy
        assert st.leaf_matches_unit(legacy, self.UNIT) is True

    def test_transition_safety_accepts_both_by_default(self):
        legacy = "/system.slice/" + self.UNIT
        assert st.leaf_matches_unit(legacy, self.UNIT, bus=None) is True
        assert st.leaf_matches_unit(self.USER_LEAF, self.UNIT, bus=st.BUS_SYSTEM) is False
        assert st.leaf_matches_unit(legacy, self.UNIT, bus=st.BUS_USER) is False

    def test_non_matches(self):
        assert st.leaf_matches_unit("", self.UNIT) is False
        assert st.leaf_matches_unit("/system.slice/other.service", self.UNIT) is False
        assert st.leaf_matches_unit("/system.slice/" + self.UNIT, "") is False
        # A nested child cgroup under the unit still names the unit leaf.
        nested = "/system.slice/%s/child" % self.UNIT
        assert st.leaf_matches_unit(nested, self.UNIT) is True

    def test_unit_name_from_leaf(self):
        assert st.unit_name_from_leaf("/system.slice/" + self.UNIT) == self.UNIT
        assert st.unit_name_from_leaf("/user.slice/user-1000.slice") == ""
        assert st.unit_name_from_leaf("") == ""

    def test_unit_in_cgroup_path_scans_segments(self):
        nested = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/%s/child" % self.UNIT
        assert st.unit_in_cgroup_path(nested) == self.UNIT
        assert (
            st.unit_in_cgroup_path(nested, ("ensemble-exec-",)) == self.UNIT
        )
        assert (
            st.unit_in_cgroup_path(nested, ("ensemble-upgrade-",)) == ""
        )
        assert st.unit_in_cgroup_path("/user.slice/user-1000.slice") == ""


class TestLeafPrefixConfusion:
    """A prefix-sharing unit name must NOT match (leaf matching is exact).

    Logic was already correct; this is the missing pin (review fold-in,
    2026-12-19): ``ensemble-exec-10.service`` shares the prefix of
    ``ensemble-exec-1.service`` and must not be attributed to it.
    """

    def test_a_longer_unit_name_does_not_match_the_shorter(self):
        assert (
            st.leaf_matches_unit(
                "/system.slice/ensemble-exec-10.service",
                "ensemble-exec-1.service",
            )
            is False
        )
        assert (
            st.leaf_matches_unit(
                "/system.slice/ensemble-exec-1.service",
                "ensemble-exec-10.service",
            )
            is False
        )

    def test_the_user_leaf_does_not_prefix_match(self):
        leaf = st.unit_leaf_user("ensemble-exec-10.service", UID)
        assert st.leaf_matches_unit(leaf, "ensemble-exec-1.service", uid=UID) is False
