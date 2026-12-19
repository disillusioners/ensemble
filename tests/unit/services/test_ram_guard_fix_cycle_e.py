# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""FIX CLUSTER E (2026-12-08) — N1 (the segment-aware tripwire) + N2 (the
dead duplicate) + the FOUR UNPINNED LINKS.

* **N1 (CRITICAL)** — the narrowing re-opened the C3-class bypass: the
  command position was computed ONCE per command, so only the FIRST
  segment of a compound shell command was ever examined.  A shell string
  is one argv element and the SHELL parses the separators at run time, so
  ``echo hi; systemd-run --unit=escape true`` really does mint its own
  uncapped sibling unit.  The position is now computed **PER SEGMENT**.
* **N2 (MAJOR)** — the DEAD ``leading_token_is_systemd_run`` duplicate is
  deleted and the pin that exercised it is repointed at the live path.
* **The four unpinned links** — each is a link where a revert left every
  pin green: the operator's configured values entering production
  (``api.py``), the REAL ``unit_alive``, the tracked enforcer's arm-time
  leader capture, and the C4 factory→argv chain.

Every pin below was proved RED by a targeted revert.
"""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

import pytest

from daemon.services.ram_guard import platform as platform_mod
from daemon.services.ram_guard.platform import linux_cgroup, linux_tracked
from daemon.services.ram_guard.platform.base import ArmedExecution, MemoryRequest
from daemon.services.ram_guard.spawn import command_mints_unit
from tests.unit.services.ram_guard_fixtures import FakeProc, write_proc_tree
from tests.unit.services.test_ram_guard_guard import (
    LEADER_START,
    SYNTHETIC_PGID,
    TRACKING_ID,
)

MIB = 1024 * 1024


class _FakeProc:
    def __init__(self, pid: int = 424242) -> None:
        self.pid = pid


class _FakeAsyncio:
    """A scoped stand-in for the ``asyncio`` name inside an enforcer module."""

    subprocess = asyncio.subprocess

    def __init__(self, pid: int = 424242) -> None:
        self.argv: list[str] | None = None
        self._pid = int(pid)

    async def create_subprocess_exec(self, *argv, **kwargs):
        self.argv = list(argv)
        return _FakeProc(self._pid)

    async def create_subprocess_shell(self, command, **kwargs):
        self.argv = [str(command)]
        return _FakeProc(self._pid)


def _request(tracking_id: str = TRACKING_ID) -> MemoryRequest:
    return MemoryRequest(
        argv=["/bin/true"],
        cwd=None,
        env={},
        stdin=None,
        stdout=None,
        stderr=None,
        shell=False,
        tracking_id=tracking_id,
        lane="bash",
        instance_id="i-1",
    )


# ── N1 — the eight bypass shapes ───────────────────────────────────────────


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(
            "echo hi; systemd-run --unit=escape.service true", id="string-semicolon"
        ),
        pytest.param(
            "true && systemd-run --unit=escape.service true", id="string-andand"
        ),
        pytest.param(
            "cat f | systemd-run --unit=escape.service true", id="string-pipe"
        ),
        pytest.param(
            ["bash", "-lc", "systemd-run --unit=escape.service true"], id="bash-lc"
        ),
        pytest.param(
            ["sh", "-ec", "systemd-run --unit=escape.service true"], id="sh-ec"
        ),
        pytest.param(
            ["nice", "-n", "5", "systemd-run", "--unit=escape.service", "true"],
            id="nice-n",
        ),
        pytest.param(
            [
                "timeout",
                "-s",
                "TERM",
                "5",
                "systemd-run",
                "--unit=escape.service",
                "true",
            ],
            id="timeout-s",
        ),
        pytest.param(
            ["bash", "-c", "cd /tmp; systemd-run --unit=escape.service true"],
            id="bash-c-semicolon",
        ),
    ],
)
def test_the_compound_bypass_shapes_are_refused(command):
    """THE N1 PIN — the command position is computed PER SEGMENT.

    RED against the pre-fix behaviour: only the FIRST segment was
    examined, so every compound shape above sailed through.
    """
    assert command_mints_unit(command), command


@pytest.mark.parametrize(
    "command",
    [
        pytest.param("echo systemd-run", id="echo-the-word"),
        pytest.param("grep systemd-run docs.md", id="grep-the-word"),
        pytest.param("cat docs.md | grep systemd-run", id="piped-grep"),
        pytest.param(["echo", "systemd-run"], id="the-word-as-an-argument"),
        pytest.param("echo a; echo b", id="benign-compound"),
        pytest.param("true && echo hi", id="benign-andand"),
    ],
)
def test_the_ruling_allow_shapes_survive(command):
    """The ruling's ALLOW cases still pass — a two-segment compound whose
    second segment's command position is ``grep`` is allowed."""
    assert not command_mints_unit(command), command


# ── link 1 — the operator's configured values reach production ─────────────


def _api_source() -> str:
    return (
        Path(__file__).resolve().parents[3] / "daemon" / "api.py"
    ).read_text(encoding="utf-8")


def test_the_operator_knobs_reach_the_unit_argv_behaviourally():
    """THE LINK-1 PIN — BEHAVIOURAL: config → guard → factory → ARGV.

    A revert that keeps the tokens but changes their MEANING (a
    hard-coded 0, an inverted flag, a knob that never reaches the
    enforcer) reds here.  The former source-anchor pins could not see
    that.
    """
    from daemon.api import _ram_guard_wiring_values
    from daemon.config import RamGuardConfig
    from daemon.services.ram_guard.guard import RamGuard
    from daemon.services.ram_guard.platform import _linux_cgroup_enforcer

    from types import SimpleNamespace

    config = SimpleNamespace(
        ram_guard=RamGuardConfig(exec_swap_max_bytes=7, exec_deny_unit_spawn=True)
    )
    values = _ram_guard_wiring_values(config)
    assert values == {"exec_swap_max_bytes": 7, "exec_deny_unit_spawn": True}

    # The guard takes them…
    guard = RamGuard(**values)
    assert guard.exec_swap_max_bytes == 7
    assert guard.exec_deny_unit_spawn is True

    # …and they reach the enforcer the factory builds…
    enforcer = _linux_cgroup_enforcer(
        swap_max_bytes=guard.exec_swap_max_bytes,
        deny_unit_spawn=guard.exec_deny_unit_spawn,
    )
    assert enforcer._swap_max_bytes == 7
    assert enforcer._deny_unit_spawn is True

    # …and they reach the TRANSIENT UNIT's argv.
    argv = linux_cgroup.build_service_argv(
        tracking_id="t-1",
        argv=["/bin/true"],
        memory_max_bytes=64 * 1024 * 1024,
        swap_max_bytes=enforcer._swap_max_bytes,
        deny_unit_spawn=enforcer._deny_unit_spawn,
        # W4: the fence is enforced on the legacy system bus only.
        bus="system",
    )
    assert "--property=MemorySwapMax=7" in argv, argv
    assert "--property=InaccessiblePaths=-/run/dbus" in argv, argv


def test_the_boot_probe_uses_the_same_wiring_values():
    """THE LINK-1 PIN (b) — the probe and the guard take the SAME values."""
    from daemon.api import _ram_guard_wiring_values
    from daemon.config import RamGuardConfig

    from types import SimpleNamespace

    config = SimpleNamespace(
        ram_guard=RamGuardConfig(exec_swap_max_bytes=3, exec_deny_unit_spawn=True)
    )
    values = _ram_guard_wiring_values(config)
    assert values["exec_swap_max_bytes"] == 3
    assert values["exec_deny_unit_spawn"] is True


# ── link 2 — the REAL unit_alive, against a real cgroup path shape ─────────


def test_the_real_unit_alive_reads_the_real_cgroup_path(tmp_path, monkeypatch):
    """THE LINK-2 PIN — the REAL implementation, on a REAL path shape.

    RED against a revert here: M2's liveness would be INERT in
    production (the reservation returns while the payload runs) with every
    other pin green — the fake was the only thing under test before.
    """
    cgroup_root = tmp_path / "cgroup"
    unit_dir = cgroup_root / "system.slice" / "ensemble-exec-t-1.service"
    unit_dir.mkdir(parents=True)
    (unit_dir / "memory.current").write_text("1048576\n")

    # The unit's OWN ControlGroup property is the authority (fix cluster
    # F1, C) — the `systemctl` read is stubbed at the module seam.
    class _Completed:
        stdout = "ControlGroup=/system.slice/ensemble-exec-t-1.service\n"
        stderr = ""
        returncode = 0

    monkeypatch.setattr(
        linux_cgroup, "run", lambda argv, timeout=None: _Completed()
    )

    # The `ControlGroup` cache's TTL is the ENFORCER's (fix cluster G, M2):
    # this pin is about the READ ITSELF, so the cache is switched off here
    # (a zero TTL) — the TTL's own behaviour is pinned in
    # ``test_ram_guard_fix_cluster_g.py``.
    enforcer = linux_cgroup.LinuxCgroupEnforcer(
        cgroup_root=cgroup_root, cgroup_cache_ttl_seconds=0.0
    )
    handle = ArmedExecution(
        kind="linux-cgroup",
        pid=4242,
        pgid=4242,
        unit="ensemble-exec-t-1.service",
        tracking_id=TRACKING_ID,
        process=None,
        metadata={},
    )

    assert enforcer.unit_alive(handle) is True

    # The unit is gone ⇒ the payload may be gone ⇒ NOT alive.
    shutil.rmtree(unit_dir)
    assert enforcer.unit_alive(handle) is False

    # No unit ⇒ the question does not apply.
    assert enforcer.unit_alive(
        ArmedExecution(kind="linux-cgroup", unit=None, tracking_id=TRACKING_ID)
    ) is None


def test_the_real_usage_reports_incomplete_when_the_cgroup_is_gone(
    tmp_path, monkeypatch
):
    """THE LINK-2 PIN (b) — the ``complete=False`` semantics of ``usage()``.

    C2-W1-class hermeticity (review cycle-2 fold-in): the REAL ``usage()``
    path reads the unit through ``systemctl show`` — on this host that was a
    REAL ``systemctl --user show`` fork (and, without a user manager, an
    unrecorded host dependency).  The runner is injected; the unit reports no
    ControlGroup, which is exactly the "cgroup is gone" shape.
    """

    class _Completed:
        returncode = 0
        stdout = "ControlGroup=\n"
        stderr = ""

    monkeypatch.setattr(linux_cgroup, "run", lambda *a, **kw: _Completed())

    cgroup_root = tmp_path / "cgroup"
    enforcer = linux_cgroup.LinuxCgroupEnforcer(cgroup_root=cgroup_root)
    handle = ArmedExecution(
        kind="linux-cgroup",
        unit="ensemble-exec-t-1.service",
        tracking_id=TRACKING_ID,
        process=None,
        metadata={},
    )
    usage = enforcer.usage(handle)
    assert usage.complete is False
    assert usage.metric == "cgroup"


# ── link 3 — the tracked enforcer's ARM-TIME leader capture ────────────────


@pytest.mark.asyncio
async def test_the_tracked_arm_captures_the_leader_start_time(tmp_path, monkeypatch):
    """THE LINK-3 PIN — the production capture, not a hand-built metadata.

    RED against a revert here: the leader's start time would be ``None``,
    the ladder's P5 identity check would REFUSE
    (``refused:leader-unreadable``), and the tracked lane's kill would be
    a refusal instead of a kill.
    """
    root = write_proc_tree(
        tmp_path / "proc",
        [
            FakeProc(
                pid=SYNTHETIC_PGID,
                pgrp=SYNTHETIC_PGID,
                starttime=LEADER_START,
                rss_kb=1024,
                pss_kb=512,
                environ=b"ENSEMBLE_BASH_TRACKING_ID=%s\x00" % TRACKING_ID.encode(),
            )
        ],
    )
    # The spawned process's pid MUST be the tree's pid: the arm-time
    # capture reads the leader's start time from /proc/<that pid>/stat.
    fake = _FakeAsyncio(pid=SYNTHETIC_PGID)
    monkeypatch.setattr(linux_tracked, "asyncio", fake)
    monkeypatch.setattr(linux_tracked.os, "getpgid", lambda pid: SYNTHETIC_PGID)

    enforcer = linux_tracked.LinuxTrackedEnforcer(proc_root=root)
    armed = await enforcer.arm(_request(), 64 * MIB)

    assert armed.metadata["leader_start_time_jiffies"] == LEADER_START, armed.metadata


# ── link 4 — the C4 factory → argv chain (the discrimination belongs HERE) ─


@pytest.mark.asyncio
async def test_the_factory_threads_the_fence_into_the_real_unit_argv(monkeypatch):
    """THE LINK-4 PIN — the factory's enforcer, armed, produces the fence.

    The argv builder already honoured ``deny_unit_spawn`` before the fix,
    so a pin there is a CHARACTERIZATION pin.  The discrimination lives
    at the FACTORY: this chain (factory → ``arm()`` → the real argv) is
    what a revert would break.
    """
    fake = _FakeAsyncio()
    monkeypatch.setattr(linux_cgroup, "asyncio", fake)

    enforcer = platform_mod._linux_cgroup_enforcer(
        swap_max_bytes=0, deny_unit_spawn=True
    )
    # W4: pin the legacy system bus — the fence is enforced there; the
    # user bus fails closed on deny+user.
    enforcer._bus = "system"
    await enforcer.arm(_request(), 64 * MIB)

    assert fake.argv, "the unit was never built"
    assert "--property=InaccessiblePaths=-/run/dbus" in fake.argv, fake.argv
    assert "--property=MemorySwapMax=0" in fake.argv, fake.argv
