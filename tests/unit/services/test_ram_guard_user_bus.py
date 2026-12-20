"""The ram_guard exec lane on the USER bus (2026-12-19 migration).

Pins the security-driven bus migration in
``daemon/services/ram_guard/platform/linux_cgroup.py``:

* ``build_service_argv`` — ``--user`` by default, NO ``--uid``/``--gid`` on
  the user bus (the user manager rejects identity switching with 216/GROUP);
  the LEGACY system-bus shape keeps pinned ids as an explicit opt-in;
* ``probe_capability`` — the probe follows the resolved bus and the client
  gets the two bus-discovery env vars explicitly;
* the lifecycle selectors (``kill`` / ``stop`` / ``reset-failed`` /
  ``list-units``) carry the manager flag;
* ``boot_sweep`` walks BOTH managers (transition safety: units left by a
  pre-migration daemon live on the legacy system manager).

Hermetic: every runner is injected (no host systemd, no live unit touched).
"""
from __future__ import annotations

import pytest

from daemon.services.ram_guard.platform import linux_cgroup as lc

UNIT = "ensemble-exec-tracking-1.service"


class RecordingRunner:
    """A runner recording argv + env; answers ``list-units`` with ``units``."""

    def __init__(self, units=(), returncode: int = 0):
        self.calls: list[list[str]] = []
        self.envs: list[dict | None] = []
        self.units = list(units)
        self.returncode = returncode

    def __call__(self, argv, *, timeout=None, env=None):
        self.calls.append(list(argv))
        self.envs.append(env)
        if "list-units" in argv:
            stdout = "\n".join(
                "%s loaded active running test unit" % u for u in self.units
            )
        else:
            stdout = ""
        return lc.CommandResult(returncode=self.returncode, stdout=stdout, stderr="")


# ── build_service_argv ─────────────────────────────────────────────────────


class TestServiceArgv:
    def test_user_bus_default_drops_uid_gid(self):
        argv = lc.build_service_argv(
            tracking_id="t-1",
            argv=["/bin/true"],
            memory_max_bytes=64 * 1024 * 1024,
            swap_max_bytes=0,
        )
        sep = argv.index("--")
        head = argv[:sep]
        assert "--user" in head
        assert not any(flag.startswith("--uid=") for flag in head)
        assert not any(flag.startswith("--gid=") for flag in head)
        # The containment properties are preserved verbatim.
        assert "--property=MemoryMax=67108864" in head
        assert "--property=MemorySwapMax=0" in head
        assert "--property=OOMPolicy=stop" in head
        assert "--property=KillMode=control-group" in head
        assert argv[sep + 1:] == ["/bin/true"]

    def test_system_bus_explicit_keeps_pinned_ids(self):
        argv = lc.build_service_argv(
            tracking_id="t-1",
            argv=["/bin/true"],
            memory_max_bytes=64 * 1024 * 1024,
            bus="system",
            uid=1234,
            gid=2345,
        )
        sep = argv.index("--")
        head = argv[:sep]
        assert "--user" not in head
        assert "--uid=1234" in head
        assert "--gid=2345" in head

    def test_the_deny_fence_is_enforced_on_the_system_bus(self):
        """W4: the mount-ns fence IS enforced on the legacy system bus."""
        argv = lc.build_service_argv(
            tracking_id="t-1",
            argv=["/bin/true"],
            memory_max_bytes=64 * 1024 * 1024,
            deny_unit_spawn=True,
            uid=1000,
            bus="system",
        )
        joined = " ".join(argv)
        assert "--property=InaccessiblePaths=-/run/dbus" in joined
        assert "--property=InaccessiblePaths=-/run/user/1000/bus" in joined

    def test_the_deny_fence_fails_closed_on_the_user_bus(self):
        """W4: ``InaccessiblePaths`` is accepted-but-NOT-enforced on the
        rootless user manager (measured 2026-12-19).  deny+user must FAIL
        CLOSED — never silently arm an unenforced security control."""
        with pytest.raises(lc.UnenforcedDenyFence) as excinfo:
            lc.build_service_argv(
                tracking_id="t-1",
                argv=["/bin/true"],
                memory_max_bytes=64 * 1024 * 1024,
                deny_unit_spawn=True,
                uid=1000,
                bus="user",
            )
        assert "NOT enforced" in str(excinfo.value)
        assert "ENSEMBLE_TRANSIENT_BUS=system" in str(excinfo.value)


# ── probe ──────────────────────────────────────────────────────────────────


class TestProbe:
    def test_user_bus_probe_shape_and_env(self):
        runner = RecordingRunner()
        cap = lc.probe_capability(bus="user", runner=runner)
        assert cap.available is True
        assert cap.bus == "user"
        first = runner.calls[0]
        assert "--user" in first
        assert not any(flag.startswith("--uid=") for flag in first)
        assert not any(flag.startswith("--gid=") for flag in first)
        env = runner.envs[0]
        assert env is not None
        assert env["XDG_RUNTIME_DIR"].startswith("/run/user/")
        assert env["DBUS_SESSION_BUS_ADDRESS"].startswith("unix:path=/run/user/")

    def test_system_bus_probe_shape(self):
        runner = RecordingRunner()
        cap = lc.probe_capability(bus="system", runner=runner)
        assert cap.available is True
        assert cap.bus == "system"
        first = runner.calls[0]
        assert "--user" not in first
        assert any(flag.startswith("--uid=") for flag in first)
        assert runner.envs[0] is None  # the legacy bus keeps the inherit

    def test_probe_failure_classified(self):
        runner = RecordingRunner(returncode=1)
        cap = lc.probe_capability(bus="user", runner=runner)
        assert cap.available is False
        assert cap.reason  # a STATED capability reason, never silent


# ── the lifecycle selectors carry the manager flag ─────────────────────────


class TestSelectors:
    @pytest.mark.parametrize(
        "fn, verb",
        [
            (lc.kill_unit, "kill"),
            (lc.stop_unit, "stop"),
            (lc.cleanup_unit, "stop"),
        ],
    )
    def test_user_bus_flag_on_the_verb(self, fn, verb):
        runner = RecordingRunner()
        fn(UNIT, runner=runner, bus="user")
        stop_calls = [c for c in runner.calls if verb in c]
        assert stop_calls, runner.calls
        assert stop_calls[0][:3] == ["systemctl", "--user", verb], stop_calls[0]

    def test_system_bus_has_no_flag(self):
        runner = RecordingRunner()
        lc.cleanup_unit(UNIT, runner=runner, bus="system")
        assert runner.calls[0][:3] == ["systemctl", "stop", UNIT]

    def test_list_exec_units_filters_by_prefix_per_bus(self):
        runner = RecordingRunner(units=[UNIT, "other.service"])
        user_units = lc.list_exec_units(runner=runner, bus="user")
        assert user_units == [UNIT]
        assert runner.calls[0][:2] == ["systemctl", "--user"]


# ── boot sweep walks BOTH managers ─────────────────────────────────────────


class TestBootSweep:
    def test_both_buses_swept_with_their_own_flag(self):
        runner = RecordingRunner(units=[UNIT])
        stopped, errors = lc.boot_sweep(
            runner=runner, buses=["user", "system"], max_units=8,
            user_manager_probe=lambda: True,
        )
        assert errors == []
        assert stopped == 2  # the one unit per manager
        user_stop = ["systemctl", "--user", "stop", UNIT]
        system_stop = ["systemctl", "stop", UNIT]
        assert user_stop in runner.calls
        assert system_stop in runner.calls

    def test_no_user_manager_skips_the_user_leg_without_an_error(self):
        """C2-W5 — no ``/run/user/<uid>/bus`` ⇒ ZERO user-bus units can exist.

        A root daemon / a uid with no Linger made ``systemctl --user`` answer
        rc=1 EVERY boot, which surfaced as a false
        ``[RamGuard] boot sweep FAILED`` ERROR. The leg is skipped (debug),
        and NOTHING is reported; the system leg is untouched.
        """
        runner = RecordingRunner(units=[UNIT])
        stopped, errors = lc.boot_sweep(
            runner=runner, buses=["user", "system"], max_units=8,
            user_manager_probe=lambda: False,
        )
        assert errors == [], errors
        assert all("--user" not in call for call in runner.calls), runner.calls
        assert stopped == 1, "the system leg must still sweep"

    def test_a_present_user_manager_sweeps_the_user_leg(self):
        """C2-W5's other branch: the socket exists ⇒ the leg runs (and its
        failures are still REPORTED, never skipped)."""
        runner = RecordingRunner(units=[UNIT])
        stopped, errors = lc.boot_sweep(
            runner=runner, buses=["user", "system"], max_units=8,
            user_manager_probe=lambda: True,
        )
        assert errors == []
        assert stopped == 2
        assert any("--user" in call for call in runner.calls), runner.calls

    def test_a_present_user_manager_still_reports_a_leg_failure(self):
        """The skip is scoped to ABSENCE — a present manager that fails is
        still an ERROR (never silently swallowed by the C2-W5 gate)."""

        class _BoomUser(RecordingRunner):
            def __call__(self, argv, *, timeout=None, env=None):
                if "--user" in argv:
                    raise RuntimeError("user bus wedged")
                return super().__call__(argv, timeout=timeout, env=env)

        runner = _BoomUser(units=[UNIT])
        stopped, errors = lc.boot_sweep(
            runner=runner, buses=["user", "system"], max_units=8,
            user_manager_probe=lambda: True,
        )
        assert stopped == 1
        assert any("user:" in e for e in errors), errors

    def test_cap_is_shared_across_buses_and_reported(self):
        runner = RecordingRunner(units=[UNIT, "ensemble-exec-b.service"])
        stopped, errors = lc.boot_sweep(
            runner=runner, buses=["user", "system"], max_units=1,
            user_manager_probe=lambda: True,
        )
        assert stopped == 1
        assert any("cap reached" in e for e in errors), errors

    def test_a_bus_failure_is_reported_never_silent(self):
        class _Boom(RecordingRunner):
            def __call__(self, argv, *, timeout=None, env=None):
                if "--user" in argv:
                    raise RuntimeError("user bus down")
                return super().__call__(argv, timeout=timeout, env=env)

        runner = _Boom(units=["ensemble-exec-b.service"])
        stopped, errors = lc.boot_sweep(
            runner=runner, buses=["user", "system"], max_units=8,
            user_manager_probe=lambda: True,
        )
        # The system-bus leg still swept; the user-bus leg is REPORTED.
        assert stopped == 1
        assert any("user:" in e for e in errors), errors

    def test_a_failed_stop_rc_is_reported_never_counted(self):
        """A stop that returns rc!=0 WITHOUT raising is a FAILURE (D1).

        ``cleanup_unit`` reports the stop confirmation as a boolean; the
        sweep used to discard it and count the unit as stopped regardless.
        The polkit grant revoked ⇒ ``systemctl stop`` rc=1 "Interactive
        authentication required." — no exception, no counted stop.
        """

        class _StopFails(RecordingRunner):
            def __call__(self, argv, *, timeout=None, env=None):
                if "stop" in argv:
                    return lc.CommandResult(
                        returncode=1,
                        stdout="",
                        stderr="Interactive authentication required.",
                    )
                return super().__call__(argv, timeout=timeout, env=env)

        runner = _StopFails(units=[UNIT])
        stopped, errors = lc.boot_sweep(
            runner=runner, buses=["system"], max_units=8
        )
        # NOT counted as stopped, and REPORTED with the failing bus:unit
        # plus the client's rc and stderr tail (never a bare "failure").
        assert stopped == 0
        assert len(errors) == 1, errors
        assert errors[0].startswith(f"system:{UNIT}: stop failed rc=1"), errors
        assert "Interactive authentication required." in errors[0], errors

    def test_a_collected_unit_stop_is_a_successful_no_op(self):
        """rc=5 "not loaded" = the user manager collected the unit between
        the list and the stop: an already-stopped unit, NOT a failure."""
        from daemon.services.ram_guard.platform import linux_cgroup as _lc

        collected = _lc.CommandResult(
            returncode=5,
            stdout="",
            stderr=f"Failed to stop {UNIT}: Unit {UNIT} not loaded.",
        )
        assert _lc._stop_ok(collected) is True
        # ... while a genuine rc=5 with another complaint stays a failure.
        assert _lc._stop_ok(
            _lc.CommandResult(returncode=5, stdout="", stderr="access denied")
        ) is False


# ── B2 — the GC'd transient's fabricated success is not trusted ────────────


class _ScriptedRunner(RecordingRunner):
    def __init__(self, stdout: str):
        super().__init__()
        self._stdout = stdout

    def __call__(self, argv, *, timeout=None, env=None):
        self.calls.append(list(argv))
        self.envs.append(env)
        return lc.CommandResult(returncode=0, stdout=self._stdout, stderr="")


class TestUserManagerOutcome:
    #: The EXACT shape measured on this host (2026-12-19) for a ``--collect``
    #: unit whose payload exited 7: the manager FABRICATES success.
    GCD_FAILED_SHAPE = (
        "LoadState=not-found\nActiveState=inactive\nSubState=dead\n"
        "Result=success\nExecMainStatus=0\n"
    )

    def test_gcd_failed_shape_is_never_a_phantom_success(self, tmp_path):
        """A not-found transient fabricates ``Result=success ExecMainStatus=0``
        even for a non-zero payload.  The unit's terminal fields are therefore
        NOT trusted (``terminal_proven`` False, result/status discarded) — the
        observed client exit code is the authority."""
        runner = _ScriptedRunner(self.GCD_FAILED_SHAPE)
        outcome = lc.read_unit_outcome(
            UNIT, cgroup_root=tmp_path, runner=runner, bus="user"
        )
        assert outcome.terminal_proven is False
        assert outcome.result == ""
        assert outcome.exec_main_status is None
        assert outcome.vanished is False  # the read itself succeeded

    def test_a_gcd_failed_run_is_classified_by_the_client_rc_not_success(
        self, tmp_path
    ):
        """The failed execution must never classify as EXIT_OK off the
        fabricated unit success — the observed rc=7 wins."""
        runner = _ScriptedRunner(self.GCD_FAILED_SHAPE)
        # Build a minimal handle; classify reads the unit via read_unit_outcome.
        from daemon.services.ram_guard.platform.base import (
            EXIT_OK,
            ArmedExecution,
        )

        handle = ArmedExecution(
            kind=lc.LinuxCgroupEnforcer.name,
            pid=1,
            pgid=1,
            unit=UNIT,
            tracking_id="t-1",
        )
        enforcer = lc.LinuxCgroupEnforcer(bus="user")
        # Inject the runner by patching the module-global it resolves at call
        # time (read_unit_outcome's runner defaults to ``run``).
        prev = lc.run
        lc.run = runner
        try:
            exit_class = enforcer.classify(handle, exit_code=7)
        finally:
            lc.run = prev
        assert exit_class.kind != EXIT_OK
        assert exit_class.reason == "exit:7"

    def test_a_loaded_unit_is_the_terminal_state(self, tmp_path):
        runner = _ScriptedRunner(
            "LoadState=loaded\nActiveState=failed\nResult=exit-code\n"
            "ExecMainStatus=7\n"
        )
        outcome = lc.read_unit_outcome(
            UNIT, cgroup_root=tmp_path, runner=runner, bus="user"
        )
        assert outcome.terminal_proven is True
        assert outcome.result == "exit-code"
        assert outcome.exec_main_status == 7

    def test_oom_result_is_read_from_a_loaded_unit(self, tmp_path):
        runner = _ScriptedRunner(
            "LoadState=loaded\nResult=oom-kill\nExecMainStatus=9\n"
        )
        outcome = lc.read_unit_outcome(
            UNIT, cgroup_root=tmp_path, runner=runner, bus="user"
        )
        assert outcome.terminal_proven is True
        assert outcome.oom_killed is True

    def test_w1_the_injected_runner_receives_both_reads(self, tmp_path, monkeypatch):
        """W1: ``read_unit_outcome`` must thread the injected runner into the
        nested cgroup-path read — the module-global ``run`` is NEVER reached."""
        runner = _ScriptedRunner(self.GCD_FAILED_SHAPE)

        def _module_global_boom(*a, **k):  # pragma: no cover — must not run
            raise AssertionError("the module-global run() was reached")

        monkeypatch.setattr(lc, "run", _module_global_boom)
        lc.read_unit_outcome(
            UNIT, cgroup_root=tmp_path, runner=runner, bus="user"
        )
        show_calls = [c for c in runner.calls if "show" in c]
        assert len(show_calls) == 2, runner.calls  # state read + cgroup-path read


# ── W2 — per-spawn bus resolution, carried on the handle ───────────────────


class TestPerSpawnBus:
    def test_the_bus_is_resolved_per_spawn_not_frozen(self, monkeypatch):
        """W2: a boot before the user bus exists must not pin the whole daemon
        generation to the legacy bus — ``_bus_value`` re-resolves each call."""
        seq = iter(["system", "user"])
        monkeypatch.setattr(lc, "_resolve_bus", lambda _bus: next(seq))
        enforcer = lc.LinuxCgroupEnforcer(bus=None)
        assert enforcer._bus_value() == "system"
        assert enforcer._bus_value() == "user"  # not frozen

    def test_an_explicit_enforcer_bus_stays_pinned(self, monkeypatch):
        def _boom(_bus):  # pragma: no cover — must not be called
            raise AssertionError("explicit bus must not re-resolve")

        monkeypatch.setattr(lc, "_resolve_bus", _boom)
        enforcer = lc.LinuxCgroupEnforcer(bus="system")
        assert enforcer._bus_value() == "system"

    def test_the_handle_carries_the_minting_bus(self, monkeypatch):
        from daemon.services.ram_guard.platform.base import ArmedExecution

        enforcer = lc.LinuxCgroupEnforcer(bus=None)
        monkeypatch.setattr(lc, "_resolve_bus", lambda _bus: "system")
        handle = ArmedExecution(
            unit=UNIT, tracking_id="t-w2", metadata={"bus": "user"}
        )
        # The carried bus wins over the (now-system) resolution.
        assert enforcer._handle_bus(handle) == "user"

    def test_the_legacy_handle_fallback_logs_once_per_unit(
        self, monkeypatch, caplog
    ):
        """A pre-migration handle (no ``metadata["bus"]``) falls back to the
        resolved bus, but the INFO line is LATCHED per unit: ``_handle_bus``
        runs at ~1 Hz per unit from the read/kill/classify paths, so an
        unlatched line would be thousands of records a day."""
        import logging

        from daemon.services.ram_guard.platform.base import ArmedExecution

        monkeypatch.setattr(lc, "_resolve_bus", lambda _bus: "user")
        enforcer = lc.LinuxCgroupEnforcer(bus=None)
        legacy = ArmedExecution(unit=UNIT, tracking_id="t-legacy", metadata={})
        other = ArmedExecution(
            unit="ensemble-exec-tracking-2.service", tracking_id="t-legacy-2",
            metadata={},
        )
        with caplog.at_level(logging.INFO, logger=lc.logger.name):
            assert enforcer._handle_bus(legacy) == "user"
            assert enforcer._handle_bus(legacy) == "user"  # 2nd call: silent
            assert enforcer._handle_bus(other) == "user"   # other unit: one
        hits = [
            rec for rec in caplog.records
            if "carries no bus" in rec.getMessage()
        ]
        assert len(hits) == 2, [r.getMessage() for r in caplog.records]
        assert UNIT in hits[0].getMessage()

    async def test_arm_records_the_resolved_bus_on_the_handle(self, monkeypatch):
        from daemon.services.ram_guard.platform.base import MemoryRequest

        monkeypatch.setattr(lc, "_resolve_bus", lambda _bus: "user")

        class _Proc:
            pid = 4242

        async def _fake_exec(*a, **k):
            return _Proc()

        monkeypatch.setattr(lc.asyncio, "create_subprocess_exec", _fake_exec)
        enforcer = lc.LinuxCgroupEnforcer(bus=None)
        handle = await enforcer.arm(
            MemoryRequest(argv=["/bin/true"], tracking_id="t-w2", lane="bash"),
            1024,
        )
        assert handle.metadata["bus"] == "user"


# ── B1/B2 review fixes (2026-12-20) ────────────────────────────────────────
#
# B1: a SYNTHETIC handle built from a SpawnRecord carries no metadata bus;
# its record's last observed cgroup path is the only evidence of WHICH
# manager minted the unit.  Resolving it from the live bus can target the
# wrong manager (a unit minted on SYSTEM in the pre-user-manager boot window
# is later read/killed on USER ⇒ the kill fails, the hog survives).

SYSTEM_LEAF = "/system.slice/" + UNIT
USER_LEAF = "user.slice/user-1000.slice/user@1000.service/app.slice/" + UNIT


def _synthetic_handle(**metadata):
    from daemon.services.ram_guard.platform.base import ArmedExecution

    return ArmedExecution(
        kind="linux-cgroup", unit=UNIT, tracking_id="t-b1", metadata=metadata
    )


class TestRecordDerivedBus:
    def test_a_system_record_path_targets_the_system_bus_under_a_user_live_bus(
        self, monkeypatch
    ):
        """Pin 1: record path /system.slice/... ⇒ BUS_SYSTEM, live bus USER."""
        monkeypatch.setattr(lc, "_resolve_bus", lambda _bus: "user")
        enforcer = lc.LinuxCgroupEnforcer(bus=None)
        handle = _synthetic_handle(lane="bash", unit_cgroup_path=SYSTEM_LEAF)
        assert enforcer._handle_bus(handle) == "system"

    def test_a_user_record_path_targets_the_user_bus_under_a_system_live_bus(
        self, monkeypatch
    ):
        """Pin 2: record path user.slice/.../app.slice/... ⇒ BUS_USER, live SYSTEM."""
        monkeypatch.setattr(lc, "_resolve_bus", lambda _bus: "system")
        enforcer = lc.LinuxCgroupEnforcer(bus=None)
        handle = _synthetic_handle(lane="bash", unit_cgroup_path=USER_LEAF)
        assert enforcer._handle_bus(handle) == "user"

    def test_the_metadata_bus_still_wins_over_the_record_path(self, monkeypatch):
        """The minting bus on the handle outranks a stale record path."""
        monkeypatch.setattr(lc, "_resolve_bus", lambda _bus: "user")
        enforcer = lc.LinuxCgroupEnforcer(bus=None)
        handle = _synthetic_handle(
            lane="bash", bus="system", unit_cgroup_path=USER_LEAF
        )
        assert enforcer._handle_bus(handle) == "system"

    def test_an_unrecognised_record_path_falls_back_with_an_accurate_label(
        self, monkeypatch, caplog
    ):
        """Pin 4: no bus on handle OR record ⇒ one INFO, never 'pre-migration'."""
        import logging

        monkeypatch.setattr(lc, "_resolve_bus", lambda _bus: "user")
        enforcer = lc.LinuxCgroupEnforcer(bus=None)
        handle = _synthetic_handle(lane="bash", unit_cgroup_path="/weird/nested")
        with caplog.at_level(logging.INFO, logger=lc.logger.name):
            assert enforcer._handle_bus(handle) == "user"
            assert enforcer._handle_bus(handle) == "user"  # latched
        messages = [rec.getMessage() for rec in caplog.records]
        hits = [m for m in messages if "carries no bus" in m]
        assert len(hits) == 1, messages
        assert "assuming the current bus=user" in hits[0]
        assert "pre-migration" not in hits[0]

    @pytest.mark.parametrize(
        "path, expected",
        [
            (SYSTEM_LEAF, "system"),
            (USER_LEAF, "user"),
            ("/" + USER_LEAF, "user"),
            (SYSTEM_LEAF + "/nested-child", "system"),
            (USER_LEAF + "/nested-child", "user"),
            ("", None),
            ("/system.slice", None),
            ("/weird/nested", None),
        ],
    )
    def test_bus_from_cgroup_path_uses_the_shared_leaf_shapes(
        self, path, expected
    ):
        """The derivation is the leaf matcher's, not a new parser."""
        assert lc.bus_from_cgroup_path(path, uid=1000) == expected


class TestKillPathBus:
    def test_the_service_kill_handle_carries_the_record_path(self, monkeypatch):
        """Pin 3 (behaviour): the KILL path's handle carries the record's
        path, so a kill can never fall back to the live bus."""
        from daemon.services.ram_guard.verdict import SpawnRecord

        captured = {}

        class _Enforcer:
            name = "linux-cgroup"

            def terminate(self, handle, *, force=False):
                captured["handle"] = handle
                return True

        monkeypatch.setattr(lc, "_resolve_bus", lambda _bus: "user")
        guard = _guard_with_enforcer(_Enforcer())
        record = _record(
            SpawnRecord,
            unit=UNIT,
            containment="service",
            unit_cgroup_path=SYSTEM_LEAF,
        )
        status, reason = guard._terminate_service(record)
        assert (status, reason) == ("killed", "killed:ladder")
        assert captured["handle"].metadata["unit_cgroup_path"] == SYSTEM_LEAF

    @pytest.mark.parametrize(
        "method",
        [
            "_unit_alive",
            "_unit_cgroup_empty",
            "_read_unit_state",
            "_update_ledger_anchor",
            "_unit_dir_present",
            "_terminate_service",
        ],
    )
    def test_every_synthetic_handle_carries_the_record_path(
        self, method, monkeypatch
    ):
        """Pin 3 (structural): ALL SIX construction sites pass the record path."""
        from daemon.services.ram_guard.verdict import SpawnRecord

        captured = {}

        class _Enforcer:
            name = "linux-cgroup"

            def unit_alive(self, handle):
                captured["handle"] = handle
                return True

            def unit_cgroup_empty(self, handle):
                captured["handle"] = handle
                return True

            def unit_state(self, handle):
                captured["handle"] = handle
                return None

            def usage(self, handle):
                captured["handle"] = handle
                return lc.UsageBytes(complete=False)

            def terminate(self, handle, *, force=False):
                captured["handle"] = handle
                return True

        guard = _guard_with_enforcer(_Enforcer())
        record = _record(
            SpawnRecord,
            unit=UNIT,
            containment="service",
            unit_cgroup_path=SYSTEM_LEAF,
        )
        getattr(guard, method)(record)
        assert captured, method
        assert captured["handle"].metadata["unit_cgroup_path"] == SYSTEM_LEAF


def _guard_with_enforcer(enforcer):
    """A minimally-constructed guard carrying ``enforcer``."""
    from daemon.services.ram_guard.guard import RamGuard

    guard = RamGuard.__new__(RamGuard)
    guard._enforcer = enforcer
    import threading
    from collections import OrderedDict

    guard._lock = threading.RLock()
    guard._unit_state_probe_reads = 0
    guard._unit_state_probe_failures = 0
    guard._unit_state_probe_warnings = 0
    guard._unit_state_latch_signature = ""
    guard._unit_state_episode_failures = 0
    guard._unit_state_last_warn_at = 0.0
    guard._unit_state_failure_streak = 0
    guard._unit_state_success_streak = 0
    guard._tick_stamp_index = {}
    guard._cgroup_root = "/sys/fs/cgroup"
    guard._exec_deny_unit_spawn = False
    guard._bus_fallback_noted = OrderedDict()
    return guard


def _record(record_cls, **overrides):
    kwargs = dict(
        tracking_id="t-b1",
        instance_id="i-1",
        lane="bash",
        pid=4242,
        pgid=4242,
        start_time_jiffies=4242,
        ceiling_bytes=512 * 1024,
        poll_interval_ms=200,
        grace_ms=250,
    )
    kwargs.update(overrides)
    return record_cls(**kwargs)


# ── B2 — an explicit system pin is not an auto fallback ────────────────────


class TestLegacyBusCause:
    def test_an_explicit_system_pin_logs_the_explicit_cause(self, monkeypatch, caplog):
        import logging

        from daemon.services.ram_guard.platform import linux_cgroup as _lc

        monkeypatch.setattr(_lc, "_LEGACY_BUS_WARNED", False)

        def _boom(*_a, **_k):  # pragma: no cover — must not be reached
            raise AssertionError("an explicit pin must not consult the resolver")

        monkeypatch.setattr(_lc._st, "resolve_spawn_bus", _boom)
        with caplog.at_level(logging.WARNING, logger=_lc.logger.name):
            assert _lc._resolve_bus("system") == "system"
        messages = [rec.getMessage() for rec in caplog.records]
        assert any("(explicit bus=system)" in m for m in messages), messages
        assert not any("auto fallback" in m for m in messages), messages

    def test_an_auto_fallback_logs_the_unreachable_cause(self, monkeypatch, caplog):
        import logging

        from daemon.services.ram_guard.platform import linux_cgroup as _lc

        monkeypatch.setattr(_lc, "_LEGACY_BUS_WARNED", False)
        monkeypatch.setattr(
            _lc._st, "resolve_spawn_bus", lambda *a, **k: ("system", "auto fallback")
        )
        with caplog.at_level(logging.WARNING, logger=_lc.logger.name):
            assert _lc._resolve_bus(None) == "system"
        messages = [rec.getMessage() for rec in caplog.records]
        assert any(
            "(auto fallback: user manager unreachable)" in m for m in messages
        ), messages
        assert not any("(explicit bus=system)" in m for m in messages), messages


# ── W3 — a non-zero list rc is REPORTED, never a silent empty list ─────────


class TestListUnitsFailure:
    def test_list_exec_units_raises_a_typed_error_on_rc(self):
        runner = RecordingRunner(returncode=1)
        with pytest.raises(lc.UnitListError) as excinfo:
            lc.list_exec_units(runner=runner, bus="user")
        assert str(excinfo.value).startswith("user: list-units: rc=1")
        assert excinfo.value.bus == "user"
        assert excinfo.value.returncode == 1

    def test_boot_sweep_reports_the_rc_for_a_returning_runner(self):
        """A runner that RETURNS rc=1 (production never raises there) must
        still yield a REPORTED error, not zero units and zero errors."""
        runner = RecordingRunner(returncode=1)
        stopped, errors = lc.boot_sweep(
            runner=runner, buses=["user", "system"], max_units=8,
            user_manager_probe=lambda: True,
        )
        assert stopped == 0
        assert "user: list-units: rc=1" in errors, errors
        assert "system: list-units: rc=1" in errors, errors


class TestBootSweepBothLegsUnconditional:
    def test_explicit_system_preference_still_sweeps_the_user_leg(
        self, monkeypatch
    ):
        """buses=None with a system-resolved spawn bus must STILL sweep the
        user leg (transition safety): a unit minted before the preference
        was pinned lives there."""
        monkeypatch.setattr(
            lc._st, "resolve_spawn_bus", lambda *a, **k: ("system", "")
        )
        runner = RecordingRunner(units=[UNIT])
        stopped, errors = lc.boot_sweep(
            runner=runner, max_units=8, user_manager_probe=lambda: True
        )
        assert errors == []
        assert stopped == 2
        assert ["systemctl", "--user", "stop", UNIT] in runner.calls
        assert ["systemctl", "stop", UNIT] in runner.calls


# ── capability-bus observability (review cycle-2 fold-in) ──────────────────


class TestCapabilityBusRecord:
    def test_probe_records_the_bus_it_measured(self, monkeypatch):
        """``Capability.bus`` carries the manager the probe ran on — the
        precondition for seeing a probe/spawn disagreement at all."""
        monkeypatch.setattr(
            lc,
            "probe_capability",
            lambda **kw: lc.ContainmentCapability(available=True, bus="system"),
        )
        enforcer = lc.LinuxCgroupEnforcer(bus="system")
        cap = enforcer.probe()
        assert cap.available is True
        assert cap.bus == "system"
        assert cap.as_dict()["bus"] == "system"

    def test_a_stale_probe_bus_warns_once(self, caplog):
        """A probe answered on one bus and spawning on another is LOUD ONCE
        (never per spawn), so the boot-before-the-bus staleness is visible."""
        import logging

        enforcer = lc.LinuxCgroupEnforcer(bus="user")
        enforcer._capability = lc.ContainmentCapability(available=True, bus="system")
        with caplog.at_level(logging.WARNING, logger=lc.logger.name):
            enforcer._warn_on_probe_bus_staleness("user")
            enforcer._warn_on_probe_bus_staleness("user")
        hits = [
            rec
            for rec in caplog.records
            if "capability probe answered on bus=" in rec.getMessage()
        ]
        assert len(hits) == 1, [r.getMessage() for r in caplog.records]

    def test_a_matching_probe_bus_is_silent(self, caplog):
        import logging

        enforcer = lc.LinuxCgroupEnforcer(bus="user")
        enforcer._capability = lc.ContainmentCapability(available=True, bus="user")
        with caplog.at_level(logging.WARNING, logger=lc.logger.name):
            enforcer._warn_on_probe_bus_staleness("user")
        assert not [
            rec
            for rec in caplog.records
            if "capability probe answered on bus=" in rec.getMessage()
        ]



# ── Production-default runner path (regression pin, 2026-12-20) ─────────────
#
# ``boot_sweep()`` is called in production with NO ``runner=`` argument, so
# ``runner`` defaults to ``None``.  Every OTHER entry point resolves that
# ``None`` to the module-global ``run`` (``runner = runner or run``); the
# per-unit loop here forwards the raw ``None`` into
# ``_cleanup_unit_outcome(unit, runner=None, …)`` → ``_invoke_runner(None, …)``
# → ``TypeError: 'NoneType' object is not callable``.  The sweep then records
# ``errors == ["user:<unit>: TypeError"]`` and ``stopped == 0`` — i.e. the
# boot sweep NEVER cleans a lingering unit on a default-runner host.
#
# This pin exercises the PRODUCTION-DEFAULT path (no ``runner=``) and asserts
# the intended post-fix behaviour: one unit stopped, no errors, and the
# ``systemctl --user stop`` / ``reset-failed`` argv actually issued.  It is
# RED on the base tree (the bug) and goes GREEN once the fix lands
# (``runner = runner or run`` in ``boot_sweep``).
class TestBootSweepDefaultRunner:
    def test_production_default_runner_resolves_and_cleans(self, monkeypatch):
        unit = "ensemble-exec-ea6e3d0ada4d4d069a2bd6346e90d038.service"
        calls: list[list[str]] = []

        def fake(argv, *, timeout=None, env=None):
            calls.append(list(argv))
            if "list-units" in argv:
                return lc.CommandResult(
                    returncode=0,
                    stdout=f"{unit} loaded active running test unit",
                    stderr="",
                )
            if "stop" in argv:
                return lc.CommandResult(returncode=0, stdout="", stderr="")
            if "reset-failed" in argv:
                return lc.CommandResult(returncode=0, stdout="", stderr="")
            return lc.CommandResult(returncode=0, stdout="", stderr="")

        # In-test monkeypatch replaces the root conftest autouse overlay.
        monkeypatch.setattr(lc, "run", fake)

        stopped, errors = lc.boot_sweep(
            buses=["user"], max_units=8, user_manager_probe=lambda: True
        )

        assert (stopped, errors) == (1, []), (stopped, errors)
        assert ["systemctl", "--user", "stop", unit] in calls
        assert ["systemctl", "--user", "reset-failed", unit] in calls
        list_calls = [c for c in calls if "list-units" in c]
        assert list_calls, calls
        assert all("--user" in c for c in list_calls), list_calls
