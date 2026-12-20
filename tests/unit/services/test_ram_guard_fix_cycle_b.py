# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""FIX CYCLE B (2026-12-08) — C3 + C4 + M1, and the pins that DISCRIMINATE them.

* **C3 (CRITICAL)** — the tripwire guarded on ``isinstance(command, str)`` and on
  the LEADING token, so a ``List[str]`` whose first element was ``systemd-run``
  minted its own unit INSIDE the capped unit: a sibling under ``/system.slice/``
  with no ``MemoryMax`` — the payload escaped both the cap and the accounting.
* **C4 (CRITICAL)** — the factory built ``LinuxCgroupEnforcer()`` with NO
  ARGUMENTS while the constructor accepts both knobs, so
  ``RAM_GUARD_EXEC_DENY_UNIT_SPAWN`` was accepted, stored and NEVER applied:
  false assurance on the only hard boundary against a contained payload
  minting its own unit.
* **M1 (MAJOR)** — the transparent-wrapper option-skip consumed the token AFTER
  the flag, so ``sudo -n systemd-run ...`` skipped the payload and was ALLOWED:
  a fail-open.

Every pin below was proved RED against the pre-fix behaviour.
"""

from __future__ import annotations

import asyncio

import pytest

from daemon.services.ram_guard import platform as platform_mod
from daemon.services.ram_guard import spawn as spawn_mod
from daemon.services.ram_guard.platform import linux_cgroup
from daemon.services.ram_guard.platform.base import Capability, MemoryRequest
from daemon.services.ram_guard.spawn import (
    command_mints_unit,
    command_tokens,
    prepare_spawn,
)


class _FakeProc:
    def __init__(self, pid: int = 424242) -> None:
        self.pid = pid


class _FakeAsyncio:
    """A scoped stand-in for the ``asyncio`` name inside the enforcer module."""

    subprocess = asyncio.subprocess

    async def create_subprocess_exec(self, *argv, **kwargs):
        return _FakeProc()

    async def create_subprocess_shell(self, command, **kwargs):
        return _FakeProc()


def _request(**overrides) -> MemoryRequest:
    base = dict(
        argv=["/bin/true"],
        cwd=None,
        env={},
        stdin=None,
        stdout=None,
        stderr=None,
        shell=False,
        tracking_id="t-1",
        lane="bash",
        instance_id="i-1",
    )
    base.update(overrides)
    return MemoryRequest(**base)


class _StubGuard:
    """A guard stub that RECORDS that the tripwire let the command pass.

    The tripwire runs BEFORE the admission, so a refusal never reaches
    the stub; a pass does — and the stub records it.
    """

    containment_mode = "require"

    def __init__(self) -> None:
        self.reached_admission = False

    def admit(self, **kwargs):
        self.reached_admission = True
        from daemon.services.ram_guard.guard import AdmissionOutcome

        return AdmissionOutcome(
            admitted=True,
            ceiling_bytes=64 * 1024 * 1024,
            ceiling_source="explicit",
            budget={},
            reason=None,
            lane_key="i-1",
            reserved_bytes=0,
        )

    def resolve_enforcer(self, mode):
        self.reached_admission = True
        return None, Capability(available=False, reason="stub")


# ── C3 — the tripwire covers BOTH shapes ───────────────────────────────────


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(["systemd-run", "--unit=escape.service", "true"], id="list-first"),
        pytest.param(
            ["sudo", "-n", "systemd-run", "--unit=escape.service", "true"],
            id="list-sudo-flag",
        ),
        pytest.param(
            ["env", "-i", "systemd-run", "--unit=escape.service", "true"],
            id="list-env-flag",
        ),
        pytest.param(
            ["/usr/bin/systemd-run", "--unit=escape.service", "true"],
            id="list-absolute-path",
        ),
        pytest.param(
            "systemd-run --unit=escape.service true", id="string"
        ),
        pytest.param(
            "sudo -n systemd-run --unit=escape.service true", id="string-sudo-flag"
        ),
        pytest.param(
            ["sh", "-c", "systemd-run --unit=escape.service true"], id="list-sh-c"
        ),
    ],
)
def test_the_tripwire_refuses_a_unit_minting_command(command):
    """THE C3 PIN — a command that mints a unit NEVER starts.

    RED against the pre-fix tree: the tripwire guarded on
    ``isinstance(command, str)``, so every LIST shape sailed through and
    the string-with-a-flag shape was skipped by the M1 bug.
    """
    guard = _StubGuard()
    prepared = prepare_spawn(
        guard=guard,
        tracking_id="t-1",
        instance_id="i-1",
        lane="bash",
        command=command,
    )
    assert prepared.admitted is False, command
    assert prepared.reason == "unit-spawn-refused", (command, prepared.reason)
    assert prepared.enforcer is None
    # The refusal happened BEFORE the admission — the command never
    # reached the budget.
    assert guard.reached_admission is False


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(["echo", "hi"], id="benign-list"),
        pytest.param(["/bin/ls", "-la"], id="benign-list-flags"),
        pytest.param("echo hi", id="benign-string"),
        pytest.param(["sudo", "-u", "nobody", "echo", "hi"], id="benign-sudo-user"),
        pytest.param(["env", "FOO=1", "echo", "hi"], id="benign-env-assign"),
        pytest.param(["nice", "-n", "5", "echo", "hi"], id="benign-nice"),
    ],
)
def test_the_tripwire_allows_an_ordinary_command(command):
    """The tripwire must not mis-fire on an ordinary command."""
    guard = _StubGuard()
    prepared = prepare_spawn(
        guard=guard,
        tracking_id="t-1",
        instance_id="i-1",
        lane="bash",
        command=command,
    )
    # The tripwire did NOT fire — the command reached the admission.
    assert guard.reached_admission is True, command


def test_the_tokeniser_handles_both_shapes():
    """A list's elements are ARGV — they are not split further."""
    assert command_tokens(["a b", "c;d"]) == ["a b", "c;d"]
    assert command_tokens("a b") == ["a", "b"]
    assert command_tokens(("x", "y")) == ["x", "y"]


# ── M1 — the wrapper's flag consumption must NOT eat the payload ───────────


@pytest.mark.parametrize(
    "command",
    [
        "sudo -n systemd-run --unit=x true",
        "env -i systemd-run --unit=x true",
        "nice --quiet systemd-run --unit=x true",
        "nohup systemd-run --unit=x true",
        "stdbuf -o0 systemd-run --unit=x true",
        "exec systemd-run --unit=x true",
    ],
)
def test_the_tripwire_is_not_bypassed_by_a_wrapper_flag(command):
    """THE M1 PIN — a wrapper's FLAG no longer swallows the payload token.

    RED against the pre-fix tree: the inner loop consumed the token AFTER
    the flag, so ``sudo -n systemd-run ...`` was ALLOWED.

    **Repointed at the LIVE path (fix cluster E, N2):** the pin used to
    exercise the DEAD ``leading_token_is_systemd_run`` duplicate, which
    implemented a DIFFERENT rule from the production path — the same
    hazard C1 removed from ``linux_cgroup.py``.  The duplicate is deleted;
    the pin now discriminates the live tripwire.
    """
    assert command_mints_unit(command), command


@pytest.mark.parametrize(
    "command",
    [
        "sudo -u nobody echo hi",
        "sudo --user nobody echo hi",
        "sudo -g wheel echo hi",
        "sudo --group wheel echo hi",
        "env FOO=1 echo hi",
        "nice -n 5 echo hi",
        "nice --quiet echo hi",
        "echo hi",
    ],
)
def test_the_tripwire_still_allows_the_legitimate_shapes(command):
    """The legitimate wrapper shapes are still allowed (no over-blocking).

    Repointed at the LIVE path (fix cluster E, N2).
    """
    assert not command_mints_unit(command), command


def test_command_mints_unit_reports_the_offending_token():
    """The refusal names the token that tripped it."""
    assert command_mints_unit(["sudo", "-n", "systemd-run", "true"]) == "systemd-run"
    assert command_mints_unit(["/usr/bin/systemd-run", "true"]) == "/usr/bin/systemd-run"
    assert command_mints_unit(["echo", "hi"]) == ""


# ── C4 — the fence knobs REACH the enforcer ───────────────────────────────


def test_the_service_argv_carries_the_deny_unit_spawn_fence():
    """THE C4 PIN — ``deny_unit_spawn=True`` really emits the token.

    RED against the pre-fix tree in the sense that the FACTORY never
    passed the flag, so this shape was unreachable in production.
    """
    argv = linux_cgroup.build_service_argv(
        tracking_id="t-1",
        argv=["/bin/true"],
        memory_max_bytes=64 * 1024 * 1024,
        swap_max_bytes=0,
        deny_unit_spawn=True,
        # W4: enforced on the legacy system bus only.
        bus="system",
    )
    assert "--property=InaccessiblePaths=-/run/dbus" in argv, argv


def test_the_service_argv_omits_the_fence_when_it_is_off():
    """The fence is OPT-IN — the default shape is unchanged."""
    argv = linux_cgroup.build_service_argv(
        tracking_id="t-1",
        argv=["/bin/true"],
        memory_max_bytes=64 * 1024 * 1024,
        swap_max_bytes=0,
        deny_unit_spawn=False,
    )
    assert not any("InaccessiblePaths" in item for item in argv), argv


def test_the_factory_threads_the_configured_knobs(monkeypatch):
    """THE C4 PIN — the factory passes BOTH knobs to the enforcer.

    RED against the pre-fix tree: the factory called
    ``LinuxCgroupEnforcer()`` with no arguments, so the operator's
    ``RAM_GUARD_EXEC_DENY_UNIT_SPAWN`` was accepted and NEVER applied.
    """
    seen: dict = {}

    def fake_build_service_argv(**kwargs):
        seen.update(kwargs)
        return ["systemd-run", "--unit=probe.service"]

    monkeypatch.setattr(linux_cgroup, "build_service_argv", fake_build_service_argv)
    monkeypatch.setattr(linux_cgroup, "asyncio", _FakeAsyncio())

    enforcer = platform_mod._linux_cgroup_enforcer(
        swap_max_bytes=7, deny_unit_spawn=True
    )
    assert enforcer._swap_max_bytes == 7
    assert enforcer._deny_unit_spawn is True

    import asyncio as _asyncio

    # Run the coroutine on a fresh loop.
    loop = _asyncio.new_event_loop()
    try:
        loop.run_until_complete(enforcer.arm(_request(), 64 * 1024 * 1024))
    finally:
        loop.close()

    assert seen["deny_unit_spawn"] is True, seen
    assert seen["swap_max_bytes"] == 7, seen


def test_the_guard_passes_its_knobs_to_the_factory(monkeypatch):
    """The guard's configured knobs reach the enforcer it builds."""
    from daemon.services.ram_guard.guard import RamGuard

    captured: dict = {}

    def fake_resolve(mode, **kwargs):
        captured["mode"] = mode
        captured.update(kwargs)
        return None, Capability(available=False, reason="probe stubbed")

    monkeypatch.setattr("daemon.services.ram_guard.guard.resolve_enforcer", fake_resolve)

    guard = RamGuard(
        exec_swap_max_bytes=11,
        exec_deny_unit_spawn=True,
    )
    guard.resolve_enforcer("require")

    assert captured["swap_max_bytes"] == 11, captured
    assert captured["deny_unit_spawn"] is True, captured


def test_the_config_description_states_the_fence_scope():
    """The knob's help states the fence's REAL scope (W4).

    It is enforced on the legacy SYSTEM bus only; on the user manager the
    mount-ns family is accepted-not-enforced, so deny+user FAILS CLOSED.
    """
    from daemon.config import RamGuardConfig

    description = RamGuardConfig.model_fields["exec_deny_unit_spawn"].description
    lowered = description.lower()
    assert "system bus" in lowered, description
    assert "user manager" in lowered, description
    assert "not enforced" in lowered or "accepted but not enforced" in lowered, description
    # Native fail-closed on the user bus is stated.
    assert "fail" in lowered and "closed" in lowered, description
    # The fence's exact sockets + what remains uncovered are named.
    assert "/run/dbus" in description, description
    assert "/run/user/" in description, description
    assert "uncovered" in lowered, description
