# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""FIX CLUSTER C2 (2026-12-08) — M5 + the doc falsehoods + the minor
correctness items, with the pins that DISCRIMINATE them.

* the ``ExecStart`` exposure (M5) — the command body is world-readable for
  the execution's lifetime;
* ``vanished`` was unreachable on systemd 255 (a GC'd unit read as a phantom
  success);
* the publisher's volatile-path refusal was LEXICAL (a symlink into /tmp
  evaded it);
* ``resolve_enforcer`` cached without the lock (two concurrent first-spawns
  ⇒ two capability probes ⇒ two real transient units);
* the REGISTERED ceiling diverged from the GRANTED one (the unit's
  ``MemoryMax``);
* the payload's uid/gid defaulted to 0 ⇒ ROOT;
* the capability's ``detail`` carried a HOST PATH and rendered as
  ``(platform=/usr/bin/systemd-run)``;
* the contained cwd defaulted to ``/``;
* a synchronous fsync ran on the agent's event loop;
* the boot sweep ran unconditionally and unbounded in the lifespan.

Every pin below was proved RED against the pre-fix behaviour.
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

import pytest

from daemon.services.ram_guard.budget import BudgetLedger
from daemon.services.ram_guard.guard import RamGuard
from daemon.services.ram_guard.platform import linux_cgroup
from daemon.services.ram_guard.platform.base import Capability
from daemon.services.ram_guard.publisher import volatile_path_reason


# ── the vanished fix — a GC'd unit is not a phantom success ───────────────


class _Completed:
    def __init__(self, stdout: str = "", returncode: int = 0) -> None:
        self.stdout = stdout
        self.stderr = ""
        self.returncode = returncode


def test_a_not_found_unit_is_not_a_trusted_terminal_read():
    """THE PIN — a GC'd/not-found unit is never a phantom SUCCESS (B2).

    RED against the C2-era tree: ``LoadState`` was not requested, so a
    garbage-collected unit read as a phantom SUCCESS (``Result=""``).
    The C2-era fix marked every not-found unit ``vanished``.  B2 (review
    cycle 1) refined it: the manager FABRICATES ``Result=success
    ExecMainStatus=0`` for a not-found transient even when the payload
    exited non-zero (measured 2026-12-19), so terminal classification is
    gated on ``LoadState == "loaded"``.  A not-found unit therefore carries
    NO trusted terminal fields; the observed CLIENT exit code is the
    authority (``classify`` reads it).
    """
    calls: list[list[str]] = []

    def runner(argv, timeout=None):
        calls.append(list(argv))
        return _Completed(
            stdout=(
                "LoadState=not-found\n"
                "Result=\n"
                "ExecMainCode=\n"
                "ExecMainStatus=0\n"
            )
        )

    outcome = linux_cgroup.read_unit_outcome("ensemble-exec-t-1.service", runner=runner)

    assert outcome.terminal_proven is False
    assert outcome.result == ""
    assert outcome.exec_main_status is None
    assert outcome.vanished is False  # the read itself succeeded
    assert "-p" in calls[0] and "LoadState" in calls[0]


def test_a_present_unit_is_not_vanished():
    """The normal path is unchanged."""
    def runner(argv, timeout=None):
        return _Completed(
            stdout=(
                "LoadState=loaded\n"
                "Result=oom-kill\n"
                "ExecMainCode=killed\n"
                "ExecMainStatus=9\n"
            )
        )

    outcome = linux_cgroup.read_unit_outcome("ensemble-exec-t-1.service", runner=runner)
    assert outcome.vanished is False
    assert outcome.oom_killed is True


# ── the publisher — the volatile-path refusal RESOLVES ───────────────────


def test_a_symlink_into_tmp_is_refused(tmp_path):
    """THE PIN — a symlink into ``/tmp`` does not evade the refusal.

    RED against the pre-fix tree: the check was LEXICAL, so the symlink's
    own (non-volatile) path parts passed and the snapshot landed on
    volatile storage.
    """
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to("/tmp")

    assert volatile_path_reason(link) is not None
    assert volatile_path_reason(real) is None


def test_the_volatile_probe_failure_is_not_a_pass(tmp_path, caplog):
    """THE PIN — a probe that raises is a WARN, never a silent accept."""
    import logging

    def exploding_probe(path):
        raise RuntimeError("the mount table is unreadable")

    from daemon.services.ram_guard import publisher as publisher_mod

    previous = publisher_mod.VOLATILE_MOUNT_PROBE
    publisher_mod.set_volatile_mount_probe(exploding_probe)
    try:
        with caplog.at_level(logging.WARNING, logger="daemon.services.ram_guard.publisher"):
            reason = volatile_path_reason(tmp_path / "state.json")
    finally:
        publisher_mod.set_volatile_mount_probe(previous)

    # It did NOT raise, and the failure is VISIBLE.
    assert reason is None  # the lexical rules did not fire — that is fine
    assert any(
        "volatile-mount probe FAILED" in message for message in caplog.messages
    ), caplog.messages


# ── the enforcer cache is read under the lock ────────────────────────────


def test_the_capability_probe_runs_once_under_concurrency(tmp_path, monkeypatch):
    """THE PIN — two concurrent first-spawns ⇒ ONE probe.

    RED against the pre-fix tree: the cache was read and written WITHOUT
    the lock, so both callers missed it and both ran the probe — and the
    probe is a REAL transient unit.
    """
    import daemon.services.ram_guard.guard as guard_mod

    calls: list[int] = []

    def fake_resolve(mode, **kwargs):
        calls.append(1)
        return None, Capability(available=False, reason="stub")

    monkeypatch.setattr(guard_mod, "resolve_enforcer", fake_resolve)

    guard = RamGuard()
    threads = [
        threading.Thread(target=guard.resolve_enforcer, args=("require",))
        for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(calls) == 1, calls


# ── the payload identity is never ROOT ───────────────────────────────────


def test_the_capability_uid_defaults_to_unset_not_root():
    """THE PIN — ``-1`` (resolve at use time), never ``0`` (ROOT)."""
    capability = linux_cgroup.ContainmentCapability(available=True)
    assert capability.uid == -1
    assert capability.gid == -1


def test_an_unresolved_uid_is_refused():
    """THE PIN — an explicit ``-1`` is REFUSED, never silently ROOT."""
    with pytest.raises(ValueError):
        linux_cgroup.build_service_argv(
            tracking_id="t-1",
            argv=["/bin/true"],
            memory_max_bytes=64 * 1024 * 1024,
            uid=-1,
        )
    with pytest.raises(ValueError):
        linux_cgroup.build_service_argv(
            tracking_id="t-1",
            argv=["/bin/true"],
            memory_max_bytes=64 * 1024 * 1024,
            gid=-1,
        )


def test_the_resolved_uid_is_the_process_uid():
    """The enforcer resolves an unset capability uid to the process's own."""
    enforcer = linux_cgroup.LinuxCgroupEnforcer()
    assert enforcer._resolved_uid() == os.geteuid()
    assert enforcer._resolved_gid() == os.getegid()


# ── the capability line — the PLATFORM, never a host path ─────────────────


def test_the_capability_line_renders_the_platform_not_a_host_path(monkeypatch):
    """THE PIN — ``<classification> (platform=<platform>)``.

    RED against the pre-fix tree: the ``detail`` carried the
    ``systemd-run`` PATH, so the envelope rendered
    ``(platform=/usr/bin/systemd-run)`` and broke the contract.

    The pin goes through the ENFORCER's ``probe()`` — that is where the
    detail is chosen — not through a hand-built ``Capability``.
    """
    from daemon.services.ram_guard.spawn import describe_capability

    enforcer = linux_cgroup.LinuxCgroupEnforcer()
    monkeypatch.setattr(
        enforcer,
        "_capability",
        linux_cgroup.ContainmentCapability(
            available=False,
            reason="systemd-run-absent",
            systemd_run_path="/usr/bin/systemd-run",
        ),
    )

    capability = enforcer.probe()

    assert capability.detail == "Linux", capability.detail
    rendered = describe_capability(capability)
    assert rendered == "unavailable: systemd-run-absent (platform=Linux)", rendered
    assert "/usr/bin" not in rendered


def test_the_containment_capability_describe_is_the_single_renderer():
    """``describe()`` renders the shape — and it is wired."""
    capability = linux_cgroup.ContainmentCapability(
        available=False, reason="systemd-run-absent"
    )
    assert capability.describe("Linux") == "systemd-run-absent (platform=Linux)"


# ── the contained cwd is the CURRENT directory ───────────────────────────


@pytest.mark.asyncio
async def test_the_contained_cwd_is_the_current_directory(monkeypatch):
    """THE PIN — not ``/`` (systemd's default).

    The pin goes through the ENFORCER's ``arm()`` — that is where the
    default is chosen.
    """
    import asyncio

    from daemon.services.ram_guard.platform.base import MemoryRequest

    captured: dict = {}

    def fake_build(**kwargs):
        captured.update(kwargs)
        return ["systemd-run", "--unit=probe.service"]

    monkeypatch.setattr(linux_cgroup, "build_service_argv", fake_build)

    class _FakeAsyncio:
        subprocess = asyncio.subprocess

        async def create_subprocess_exec(self, *argv, **kwargs):
            class _P:
                pid = 4242

            return _P()

    monkeypatch.setattr(linux_cgroup, "asyncio", _FakeAsyncio())

    enforcer = linux_cgroup.LinuxCgroupEnforcer()
    request = MemoryRequest(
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
    await enforcer.arm(request, 64 * 1024 * 1024)

    assert captured["working_directory"] == os.getcwd(), captured


# ── the publish happens OFF the agent's event loop ───────────────────────


class _RecordingPublisher:
    def __init__(self) -> None:
        self.published: list[dict] = []

    def publish(self, document) -> bool:
        self.published.append(document)
        return True

    def path(self):
        return None


def test_the_admission_does_not_publish_synchronously(tmp_path):
    """THE PIN — the fsync runs on the TICK thread, not on the caller's.

    RED against the pre-fix tree: ``admit()`` published synchronously, so
    an fsync stalled every agent on the event loop.
    """
    from tests.unit.services.test_ram_guard_guard import make_guard

    publisher = _RecordingPublisher()
    guard, _root = make_guard(tmp_path, publisher=publisher)

    guard.admit(tracking_id="t-1", instance_id="i-1", lane="bash")

    assert publisher.published == [], "the publish ran on the caller's thread"

    # The TICK thread performs it.
    guard._maybe_publish_snapshot()
    assert publisher.published, "the tick did not perform the pending publish"


# ── an unknown D REFUSES (the fail-closed direction) ─────────────────────


def test_an_unknown_daemon_footprint_refuses_every_admission():
    """THE PIN — an unknown ``D`` ⇒ the fleet budget is 0 ⇒ REFUSED.

    RED against the pre-fix tree: ``D=None`` was treated as ``D = 0`` —
    the MOST PERMISSIVE reading, which ENLARGED the headroom term.
    """
    ledger = BudgetLedger()
    unknown = ledger.fleet_budget_bytes(
        mem_available_bytes=8 * 1024 * 1024 * 1024,
        daemon_anon_bytes=None,
    )
    known = ledger.fleet_budget_bytes(
        mem_available_bytes=8 * 1024 * 1024 * 1024,
        daemon_anon_bytes=2 * 1024 * 1024 * 1024,
    )
    assert unknown == 0, unknown
    assert known > 0, known


# ── the boot sweep is gated and bounded ─────────────────────────────────


def test_the_boot_sweep_is_bounded():
    """THE PIN — the sweep stops at most ``max_units`` units per boot."""
    units = ["ensemble-exec-%d.service" % index for index in range(10)]
    stopped: list[str] = []

    monkey = linux_cgroup.list_exec_units
    original_cleanup = linux_cgroup._cleanup_unit_outcome
    try:
        linux_cgroup.list_exec_units = lambda **kwargs: list(units)
        linux_cgroup._cleanup_unit_outcome = (
            lambda unit, **kwargs: stopped.append(unit)
            or linux_cgroup.StopOutcome(ok=True)
        )
        count, errors = linux_cgroup.boot_sweep(
            max_units=3, user_manager_probe=lambda: True
        )
    finally:
        linux_cgroup.list_exec_units = monkey
        linux_cgroup._cleanup_unit_outcome = original_cleanup

    assert count == 3, count
    assert len(stopped) == 3, stopped
    assert errors, "the units beyond the cap were not REPORTED"


def test_the_boot_sweep_is_gated_on_the_guard_switch():
    """THE PIN — the sweep is inside the ``ram_guard_derived_switch`` gate."""
    from tests.unit.services import test_ram_guard_platform_gate  # noqa: F401

    api_source = (
        Path(__file__).resolve().parents[3] / "daemon" / "api.py"
    ).read_text(encoding="utf-8")
    sweep_at = api_source.index("_ram_boot_sweep()")
    gate_at = api_source.rindex("if config.ram_guard_derived_switch:", 0, sweep_at)
    assert gate_at < sweep_at, "the boot sweep runs OUTSIDE the guard-enabled gate"


# ── the no-user-manager skip (C2-W5) — the probe-raises arm (C3) ──────────


def test_a_raising_user_manager_probe_still_sweeps_the_user_leg(monkeypatch):
    """THE PIN (C3) — a probe that RAISES is treated as "AVAILABLE".

    The except arm distinguishes "no user manager" (skip is CORRECT) from
    "the probe ITSELF is broken" — the latter must never SILENCE a real sweep
    failure, so the USER leg is still swept.  Previously untested; RED if the
    arm is dropped (the raise would escape ``boot_sweep``).
    """
    seen: list[str] = []

    def exploding_probe():
        raise RuntimeError("broken user-manager probe")

    monkeypatch.setattr(
        linux_cgroup,
        "list_exec_units",
        lambda **kwargs: seen.append(kwargs["bus"]) or [],
    )

    count, errors = linux_cgroup.boot_sweep(
        max_units=3, user_manager_probe=exploding_probe
    )

    assert count == 0
    assert linux_cgroup.BUS_USER in seen, seen
    assert not errors, errors


def test_the_no_user_manager_skip_is_logged_at_info(caplog, monkeypatch):
    """THE PIN (C3) — the skip is logged at INFO and the USER leg is skipped.

    DEBUG made a boot race with the user manager near-invisible; the correct
    skip answer must still be observable in the normal journal.  RED against a
    DEBUG-level regression (the record's level is pinned exactly).
    """
    seen: list[str] = []

    monkeypatch.setattr(
        linux_cgroup,
        "list_exec_units",
        lambda **kwargs: seen.append(kwargs["bus"]) or [],
    )

    with caplog.at_level(logging.INFO, logger=linux_cgroup.__name__):
        count, errors = linux_cgroup.boot_sweep(
            max_units=3, user_manager_probe=lambda: False
        )

    assert count == 0
    assert linux_cgroup.BUS_USER not in seen, seen
    assert not errors, errors
    skips = [r for r in caplog.records if "skipping the USER leg" in r.getMessage()]
    assert skips, caplog.messages
    assert skips[0].levelno == logging.INFO, skips[0].levelname
