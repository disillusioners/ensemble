"""The upgrade executor on the USER bus (2026-12-19 migration).

Pins ``daemon/tools/upgrade_journal.py``:

* ``_service_detect_real`` honours ``ENSEMBLE_TRANSIENT_BUS``: the user
  manager is probed by default; an explicit ``system`` opt-in probes ONLY
  the legacy bus; ``user`` never silently falls back to system;
* the transient detection probe runs ``--user`` + the bus-discovery env and
  leaves nothing behind (``--collect``);
* ``spawn_executor`` fills the two bus-discovery variables into the spawn
  env (the daemon inherits no login session) unless the legacy bus is
  explicitly selected;
* a spawn that lands on the LEGACY bus logs the revocation consequence
  loudly (it is not a silent fallback);
* ``executor_unit_state_probe`` supplies the discovery env for a user-bus
  probe from the daemon.

Hermetic: subprocess is stubbed; no real unit is minted.
"""
from __future__ import annotations

import io
import subprocess
from pathlib import Path
from typing import Any

import pytest

from daemon import systemd_transient as st
from daemon.tools import upgrade_journal as uj


class FakeProc:
    def __init__(self, rc: int | None = None, *, hang: bool = False):
        self.pid = 4242
        self._rc = rc
        self._hang = hang
        self.stderr = io.BytesIO(b"")

    def wait(self, timeout=None):
        if self._hang:
            raise subprocess.TimeoutExpired(cmd="systemd-run", timeout=timeout)
        return int(self._rc if self._rc is not None else 0)


class Recorder:
    def __init__(self, *, hang: bool = True):
        self.calls: list[dict[str, Any]] = []
        self.next_proc = FakeProc(hang=hang)

    def popen(self, argv, **kwargs):
        self.calls.append({"kind": "Popen", "argv": list(argv), **kwargs})
        return self.next_proc

    def run(self, argv, **kwargs):
        self.calls.append({"kind": "run", "argv": list(argv), **kwargs})
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    @property
    def popen_calls(self):
        return [c for c in self.calls if c["kind"] == "Popen"]


@pytest.fixture
def recorder(monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(uj.subprocess, "Popen", rec.popen)
    monkeypatch.setattr(uj.subprocess, "run", rec.run)
    return rec


@pytest.fixture
def install(tmp_path: Path) -> Path:
    inst = tmp_path / "install"
    (inst / "releases").mkdir(parents=True)
    uj.journal_init(inst)
    uj.ensure_extensions(inst)
    return inst


# ── detection preference ───────────────────────────────────────────────────


class TestDetectionPreference:
    def _probe_argv(self, monkeypatch, recorder, preference: str):
        monkeypatch.setenv(st.TRANSIENT_BUS_ENV, preference)
        # Deny every probe so the detector walks the whole list.
        def _deny(argv, **kwargs):
            recorder.calls.append({"kind": "run", "argv": list(argv), **kwargs})
            return subprocess.CompletedProcess(argv, 1, b"", b"denied")

        monkeypatch.setattr(uj.subprocess, "run", _deny)
        branch, bus, reason = uj._service_detect_real({"PATH": "/usr/bin:/bin"})
        return branch, [c["argv"] for c in recorder.calls if c["kind"] == "run"]

    def test_user_preference_never_probes_system(self, monkeypatch, recorder):
        branch, probed = self._probe_argv(monkeypatch, recorder, "user")
        assert branch == uj.SERVICE_BRANCH_UNAVAILABLE
        assert probed, "the detector never probed"
        assert all("--user" in argv for argv in probed), probed

    def test_system_preference_probes_only_the_legacy_bus(
        self, monkeypatch, recorder
    ):
        branch, probed = self._probe_argv(monkeypatch, recorder, "system")
        assert branch == uj.SERVICE_BRANCH_UNAVAILABLE
        assert probed
        assert all("--user" not in argv for argv in probed), probed

    def test_auto_probes_user_then_system(self, monkeypatch, recorder):
        branch, probed = self._probe_argv(monkeypatch, recorder, "auto")
        assert branch == uj.SERVICE_BRANCH_UNAVAILABLE
        assert "--user" in probed[0]
        assert any("--user" not in argv for argv in probed[1:]), probed

    def test_the_probe_is_collected_and_quiet(self, monkeypatch, recorder):
        _, probed = self._probe_argv(monkeypatch, recorder, "user")
        first = probed[0]
        assert "--collect" in first
        assert "--quiet" in first


# ── spawn env + legacy reporting ───────────────────────────────────────────


class TestSpawnUserBus:
    def test_spawn_env_carries_the_discovery_vars(
        self, install, monkeypatch, recorder
    ):
        monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
        monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
        monkeypatch.setattr(
            uj, "_service_detect_fn",
            lambda env=None: (uj.SERVICE_BRANCH_SERVICE, "user", ""),
        )
        uj.spawn_executor(
            ["bash", "promote.sh", "live"], install, {}, run_id="r-env-1"
        )
        call = recorder.popen_calls[0]
        env = call["env"]
        assert env["XDG_RUNTIME_DIR"].startswith("/run/user/")
        assert env["DBUS_SESSION_BUS_ADDRESS"].startswith("unix:path=/run/user/")
        # The user-bus argv carries --user and NO --uid/--gid.
        argv = call["argv"]
        assert "--user" in argv[: argv.index("--")]
        assert not any(a.startswith("--uid=") for a in argv[: argv.index("--")])

    def test_legacy_system_bus_spawn_is_reported(self, install, monkeypatch, recorder, caplog):
        monkeypatch.setattr(
            uj, "_service_detect_fn",
            lambda env=None: (uj.SERVICE_BRANCH_SERVICE, "system", ""),
        )
        import logging

        with caplog.at_level(logging.WARNING, logger=uj.__name__):
            uj.spawn_executor(
                ["bash", "promote.sh", "live"], install, {}, run_id="r-leg-1"
            )
        assert any(
            st.LEGACY_SYSTEM_BUS_WARNING in rec.getMessage()
            for rec in caplog.records
        ), caplog.text
        # An explicit system preference ALSO means the spawn env is NOT
        # rewritten with user-bus discovery vars.
        argv = recorder.popen_calls[0]["argv"]
        assert "--user" not in argv[: argv.index("--")]

    def test_explicit_system_preference_skips_the_discovery_fill(
        self, install, monkeypatch, recorder
    ):
        monkeypatch.setenv(st.TRANSIENT_BUS_ENV, "system")
        monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
        seen: dict = {}

        def _detect(env=None):
            seen["env"] = dict(env or {})
            return (uj.SERVICE_BRANCH_SERVICE, "system", "")

        monkeypatch.setattr(uj, "_service_detect_fn", _detect)
        uj.spawn_executor(
            ["bash", "promote.sh", "live"], install, {}, run_id="r-leg-2"
        )
        assert "XDG_RUNTIME_DIR" not in seen["env"]


# ── the unit-state probe env ───────────────────────────────────────────────


class TestUnitStateProbeEnv:
    def test_user_bus_probe_gets_the_discovery_env(self, monkeypatch):
        captured: dict = {}

        def _run(argv, **kwargs):
            captured["argv"] = list(argv)
            captured["env"] = kwargs.get("env")
            return subprocess.CompletedProcess(
                argv, 0, b"LoadState=loaded\nActiveState=active\n", b""
            )

        monkeypatch.setattr(uj.subprocess, "run", _run)
        monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
        props, err = uj.executor_unit_state_probe("ensemble-upgrade-r-x", "user")
        assert err == ""
        assert captured["argv"][:2] == ["systemctl", "--user"]
        assert captured["env"]["XDG_RUNTIME_DIR"].startswith("/run/user/")

    def test_system_bus_probe_does_not_fill_user_bus_vars(self, monkeypatch):
        captured: dict = {}

        def _run(argv, **kwargs):
            captured["env"] = kwargs.get("env")
            return subprocess.CompletedProcess(
                argv, 0, b"LoadState=loaded\nActiveState=active\n", b""
            )

        monkeypatch.setattr(uj.subprocess, "run", _run)
        monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
        monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
        uj.executor_unit_state_probe("ensemble-upgrade-r-x", "system")
        env = captured["env"]
        assert env is not None  # historical inherit (os.environ)
        assert "XDG_RUNTIME_DIR" not in env
        assert "DBUS_SESSION_BUS_ADDRESS" not in env


# ── B2 — a GC'd unit's fabricated success must not win ─────────────────────


class TestClassifierUserBusOutcome:
    def test_gcd_failed_unit_preserves_the_observed_rc(self, tmp_path):
        """Measured 2026-12-19: a ``--collect`` unit whose payload exited **7**
        reads back ``LoadState=not-found Result=success ExecMainStatus=0``.
        Terminal classification is gated on ``LoadState == "loaded"``, so this
        fabricated success MUST NOT produce a ``unit_terminal`` row — the
        observed client rc (7) is the terminal evidence."""
        inst = tmp_path / "install"
        (inst / "releases").mkdir(parents=True)
        uj.journal_init(inst)

        def _probe(unit, bus, **kwargs):
            return (
                {
                    "LoadState": "not-found",
                    "ActiveState": "inactive",
                    "SubState": "dead",
                    "Result": "success",
                    "ExecMainStatus": "0",
                },
                "",
            )

        cls = uj.classify_executor_exit(
            inst, "r-x", "ensemble-upgrade-r-x", "user",
            probe_fn=_probe, client_exit_code=7,
        )
        assert cls.kind != "unit_terminal", cls
        assert cls.kind == "observed_client_exit", cls
        assert cls.exit_code == 7

    def test_gcd_success_uses_the_observed_client_code(self, tmp_path):
        """The same fabricated shape with an observed rc=0 is a client-observed
        EXIT (0), never a ``unit_terminal`` success row."""
        inst = tmp_path / "install"
        (inst / "releases").mkdir(parents=True)
        uj.journal_init(inst)

        def _probe(unit, bus, **kwargs):
            return (
                {
                    "LoadState": "not-found",
                    "ActiveState": "inactive",
                    "SubState": "dead",
                    "Result": "success",
                    "ExecMainStatus": "0",
                },
                "",
            )

        cls = uj.classify_executor_exit(
            inst, "r-x", "ensemble-upgrade-r-x", "user",
            probe_fn=_probe, client_exit_code=0,
        )
        assert cls.kind == "observed_client_exit"
        assert cls.exit_code == 0

    def test_a_loaded_inactive_unit_is_the_terminal_state(self, tmp_path):
        """A LOADED unit's ``Result``/ExecMainStatus IS trustworthy — the
        discriminating half of the gate."""
        inst = tmp_path / "install"
        (inst / "releases").mkdir(parents=True)
        uj.journal_init(inst)

        def _probe(unit, bus, **kwargs):
            return (
                {
                    "LoadState": "loaded",
                    "ActiveState": "failed",
                    "SubState": "failed",
                    "Result": "exit-code",
                    "ExecMainStatus": "7",
                },
                "",
            )

        cls = uj.classify_executor_exit(
            inst, "r-x", "ensemble-upgrade-r-x", "user", probe_fn=_probe
        )
        assert cls.kind == "unit_terminal"
        assert cls.exit_code == 7

    def test_not_found_without_result_falls_back_to_journal(self, tmp_path):
        inst = tmp_path / "install"
        (inst / "releases").mkdir(parents=True)
        uj.journal_init(inst)

        def _probe(unit, bus, **kwargs):
            return (
                {
                    "LoadState": "not-found",
                    "ActiveState": "inactive",
                    "SubState": "dead",
                    "Result": "",
                    "ExecMainStatus": "",
                },
                "",
            )

        cls = uj.classify_executor_exit(
            inst, "r-x", "ensemble-upgrade-r-x", "user", probe_fn=_probe
        )
        assert cls.kind in ("ambiguous", "observed_client_exit", "dead_terminal_row")


# ── B3 — the executor's effective uid per bus + the Python manage twin ─────


class TestExecutorUidContract:
    def test_user_bus_payload_has_no_uid_override_and_logs_the_uid(
        self, install, monkeypatch, recorder, caplog
    ):
        """A USER-bus transient runs as the DAEMON's uid (no --uid/--gid);
        spawn logs the effective uid and the authz consequence."""
        import logging
        import os

        monkeypatch.setattr(
            uj, "_service_detect_fn",
            lambda env=None: (uj.SERVICE_BRANCH_SERVICE, "user", ""),
        )
        with caplog.at_level(logging.INFO, logger=uj.__name__):
            uj.spawn_executor(
                ["bash", "promote.sh", "live"], install, {}, run_id="r-uid-1"
            )
        argv = recorder.popen_calls[0]["argv"]
        head = argv[: argv.index("--")]
        assert not any(a.startswith("--uid=") for a in head), head
        assert not any(a.startswith("--gid=") for a in head), head
        assert any(
            "runs as uid=" in rec.getMessage()
            and "USER bus" in rec.getMessage()
            for rec in caplog.records
        ), caplog.text
        assert f"uid={os.geteuid()}" in caplog.text

    def test_legacy_system_bus_keeps_legacy_uid_semantics(
        self, install, monkeypatch, recorder
    ):
        """The legacy system branch is unchanged: no user-bus discovery fill
        / no uid contract applies (root-daemon semantics preserved)."""
        monkeypatch.setattr(
            uj, "_service_detect_fn",
            lambda env=None: (uj.SERVICE_BRANCH_SERVICE, "system", ""),
        )
        uj.spawn_executor(
            ["bash", "promote.sh", "live"], install, {}, run_id="r-uid-2"
        )
        argv = recorder.popen_calls[0]["argv"]
        assert "--user" not in argv[: argv.index("--")]


class TestPythonManageTwin:
    def test_user_bus_manage_has_no_sudo(self):
        argv = uj._python_system_manage_argv(
            "user", "reset-failed", "ensemble-upgrade-r-x.service",
            {"ENSEMBLE_SYSTEM_MANAGE_VIA_SUDO": "1"},
        )
        assert argv == [
            "systemctl", "--user", "reset-failed",
            "ensemble-upgrade-r-x.service",
        ]

    def test_system_bus_manage_uses_sudo_n_for_the_marked_lane(self):
        import os

        if os.geteuid() == 0:
            pytest.skip("root: the sudo -n branch is non-root only")
        argv = uj._python_system_manage_argv(
            "system", "reset-failed", "ensemble-restart-r-x.service",
            {"ENSEMBLE_SYSTEM_MANAGE_VIA_SUDO": "1"},
        )
        assert argv[:3] == ["sudo", "-n", "systemctl"], argv
        assert argv[3:] == ["reset-failed", "ensemble-restart-r-x.service"]

    def test_system_bus_without_the_marker_is_direct(self):
        argv = uj._python_system_manage_argv(
            "system", "reset-failed", "ensemble-upgrade-r-x.service", {}
        )
        assert argv[0] == "systemctl"

    @pytest.mark.parametrize(
        "verb,unit",
        [
            ("start", "ensemble-upgrade-r-x.service"),   # verb not allowlisted
            ("reset-failed", "other.service"),           # unit outside family
            ("reset-failed", "ensemble-upgrade-r-x.timer"),  # wrong suffix
            ("reset-failed", "ensemble-upgrade-r-x.scope"),  # wrong suffix
            ("reset-failed", "ensemble-upgrade-/x.service"),  # path separator
            ("reset-failed", "ensemble-upgrade-../x.service"),  # traversal
            ("reset-failed", "ensemble-upgrade-r..x.service"),  # dot-dot token
            ("reset-failed", "ensemble-upgrade-r x.service"),  # whitespace
            ("reset-failed", ""),                        # empty unit
        ],
    )
    def test_allowlist_refuses(self, verb, unit):
        """C2-W1/W2 parity — the Python twin refuses every non-conforming
        shape the shell twins refuse (verb set, exact suffix, bare unit)."""
        with pytest.raises(ValueError):
            uj._python_system_manage_argv("user", verb, unit, {})

    def test_the_python_verb_set_is_exactly_what_the_python_side_calls(self):
        """C2-W2 parity: EXACT set — the Python twin only ever issues
        ``reset-failed`` (the executor's own unit hygiene)."""
        assert uj._PY_MANAGE_VERBS == frozenset({"reset-failed"})
        assert uj._PY_MANAGE_UNIT_FAMILIES == (
            uj.UNIT_NAME_PREFIX,
            uj.UNIT_NAME_PREFIX_RESTART,
        )
