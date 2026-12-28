"""The DRAIN GATE — the direct-child fallback is FAIL-CLOSED while the daemon drains.

**The incident (2026-12-27, the v0.33.0 promote stop).**  At 21:07:38Z the
daemon entered its graceful shutdown while turns were STILL running tools.
The lifespan's shutdown handler clears the installed ram guard
(``daemon/api.py`` — ``set_ram_guard(None)``) BEFORE the drain completes, so
every in-flight turn's next spawn took the UN-CONTAINED fallback
(``daemon/services/ram_guard/spawn.py`` — ``guard is None`` ⇒
``containment="none"``) and ran as a DIRECT CHILD inside the daemon's
cgroup.  ``launcher.sh`` then SIGKILLed that cgroup at 70 s ("child pid ...
still alive after 70s - SIGKILL last resort") and the kill landed on
``git worktree remove`` 0.985 s after its spawn: 2,919 tracked files
deleted, no git verb in any log.

**The fix.**  A process-global drain latch (``set_spawn_draining`` /
``is_spawn_draining`` in the ram-guard facade) is armed by the shutdown
paths; while it is armed, a spawn that would run UN-CONTAINED — the
guard-OFF fallback, or the ``tracked`` lane (whose payload is a direct
child of the daemon) — is REFUSED with the typed reason
``daemon_draining`` BEFORE the child is started.  The ``service`` lane
(the transient unit) is NOT refused: that unit is a SIBLING and survives
the daemon's death.

**What this pack proves (mutation-meaningfully).**

* (a) the REQUIRED leg — a slow fake "remove" spawned through the
  fallback path while the latch is armed is REFUSED BEFORE it mutates:
  marker A (the first write) and marker B (the last write) are both
  ABSENT, and the caller receives the typed envelope whose reason is
  ``daemon_draining``;
* (b) the CONTROL leg — the very same child, with the gate bypassed, is
  SIGKILLed mid-verb: marker A is PRESENT and marker B is ABSENT.  The
  control leg is what makes (a) meaningful: it shows the mid-verb
  signature is REAL and that the assertion in (a) discriminates it;
* the unit legs — the latch's own semantics, the ``tracked`` refusal
  (with its reservation returned), the ``service`` non-refusal, and the
  "no drain ⇒ no behaviour change" pin;
* the WIRING pins — the api lifespan arms the latch BEFORE the
  ram-guard teardown, and the manager's ``shutdown()`` arms it as its
  first action.

**Fences.**  Every spawning leg runs under the house fence
(``tests/helpers/ram_guard_fence.py``): a ``mktemp`` FAKE_HOME, the
per-variable ``POSTGRES_*`` scrub, the ``ENSEMBLE_BOOT_SWEEP_*`` pin and
the all-or-nothing ``ENSEMBLE_AUTH_*`` scrub — ASSERTED, not merely
applied.  No live install path is ever resolved (the markers live under
``tmp_path``), no systemd unit is minted, and the one SIGKILL this pack
sends targets the TEST CHILD's own process group (asserted to be
neither the test's group nor PID 1).
"""

from __future__ import annotations

import asyncio
import importlib
import json
import os
import signal
import time
from pathlib import Path

import pytest

bash_module = importlib.import_module("daemon.tools.bash")

from daemon.services.ram_guard import (
    is_spawn_draining,
    set_ram_guard,
    set_spawn_draining,
)
from daemon.services.ram_guard.platform.base import Capability, MemoryEnforcer
from daemon.services.ram_guard.reasons import REASON_DAEMON_DRAINING
from daemon.services.ram_guard.spawn import prepare_spawn
from tests.helpers.ram_guard_lane_doubles import admitted_outcome

#: The typed reason the caller must see.
REASON = REASON_DAEMON_DRAINING

#: The child sleeps this long BETWEEN the two markers — the window the
#: control leg's SIGKILL has to land in.
CHILD_SLEEP_SECONDS = 8

#: The fake "remove" — marker A (the first write), a sleep, marker B (the
#: last write).  It also publishes its own pid so the control leg can
#: aim the SIGKILL at the child's OWN process group.
_FAKE_REMOVE_PY = """
import os
import sys
import time

marker_a, marker_b, pidfile = sys.argv[1], sys.argv[2], sys.argv[3]
with open(marker_a, "w") as fh:
    fh.write("A\\n")
with open(pidfile, "w") as fh:
    fh.write(str(os.getpid()) + "\\n")
time.sleep(%d)
with open(marker_b, "w") as fh:
    fh.write("B\\n")
""" % CHILD_SLEEP_SECONDS


# ── The doubles ─────────────────────────────────────────────────────────────


class _TrackedEnforcer(MemoryEnforcer):
    """The ``tracked`` lane — the payload is a DIRECT CHILD of the daemon."""

    name = "linux-tracked"

    def probe(self) -> Capability:  # pragma: no cover — never probed here
        return Capability(available=True, reason="test double")


class _ServiceEnforcer(MemoryEnforcer):
    """The ``service`` lane — a SIBLING transient unit."""

    name = "linux-cgroup"

    def probe(self) -> Capability:  # pragma: no cover — never probed here
        return Capability(available=True, reason="test double")


class _FakeGuard:
    """A minimal guard double — admits, and resolves a NAMED enforcer."""

    containment_mode = "require"

    def __init__(self, enforcer: MemoryEnforcer) -> None:
        self.enforcer = enforcer
        self.released: list[str] = []

    def admit(self, **kwargs):
        return admitted_outcome(
            instance_id=kwargs.get("instance_id"),
            lane=kwargs.get("lane", "bash"),
        )

    def resolve_enforcer(self, mode=None):
        return self.enforcer, Capability(available=True, reason="test double")

    def release_reservation(
        self, *, lane_key, reserved_bytes, reservation_id
    ) -> bool:
        self.released.append(str(reservation_id or ""))
        return True


# ── The fixtures ────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _latch_disarmed():
    """The latch is process-global — every test starts and ends disarmed."""
    set_spawn_draining(False)
    yield
    set_spawn_draining(False)


@pytest.fixture(autouse=True)
def _no_guard_installed():
    """The FALLBACK path (the guard is OFF) is the shape under test."""
    set_ram_guard(None)
    yield
    set_ram_guard(None)


@pytest.fixture(autouse=True)
def _ram_fence(monkeypatch, tmp_path):
    """The house fence — applied AND asserted."""
    from tests.helpers.ram_guard_fence import apply_fence, assert_fence_applied

    fake_home, auth_names = apply_fence(monkeypatch, tmp_path)
    yield
    assert_fence_applied(fake_home, auth_names)


def _fake_remove(tmp_path: Path) -> tuple[Path, Path, Path, str]:
    """The fake "remove" — ``(marker_a, marker_b, pidfile, command)``."""
    script = tmp_path / "fake-remove.py"
    script.write_text(_FAKE_REMOVE_PY)
    marker_a = tmp_path / "marker-a"
    marker_b = tmp_path / "marker-b"
    pidfile = tmp_path / "child.pid"
    command = "python3 '%s' '%s' '%s' '%s'" % (
        script,
        marker_a,
        marker_b,
        pidfile,
    )
    return marker_a, marker_b, pidfile, command


async def _wait_for_text(path: Path, timeout_s: float = 15.0) -> str:
    """Wait for ``path`` to carry a non-empty text (the child's first write)."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if path.exists():
            text = path.read_text().strip()
            if text:
                return text
        await asyncio.sleep(0.02)
    raise AssertionError("the child never produced %s" % path)


# ── The latch itself ────────────────────────────────────────────────────────


def test_the_latch_defaults_to_disarmed_and_arms_idempotently():
    """The facade's latch is a plain, idempotent, process-global flag."""
    assert is_spawn_draining() is False
    set_spawn_draining(True)
    assert is_spawn_draining() is True
    set_spawn_draining(True)
    assert is_spawn_draining() is True
    set_spawn_draining(False)
    assert is_spawn_draining() is False


def test_the_reason_constant_is_the_typed_vocabulary():
    """The caller-visible reason is exactly ``daemon_draining``."""
    assert REASON == "daemon_draining"


# ── The unit legs — the gate's own semantics ───────────────────────────────


def test_the_fallback_path_is_refused_while_the_daemon_is_draining():
    """The guard-OFF fallback (a DIRECT CHILD) is refused while draining."""
    set_spawn_draining(True)
    prepared = prepare_spawn(
        guard=None,
        tracking_id="t-drain",
        instance_id=None,
        lane="bash",
        command="echo hi",
    )
    assert prepared.admitted is False
    assert prepared.reason == REASON
    assert prepared.containment == "none"
    assert prepared.refusal_hint


def test_the_fallback_path_is_untouched_when_the_daemon_is_not_draining():
    """No drain ⇒ the pre-existing behaviour is byte-identical."""
    prepared = prepare_spawn(
        guard=None,
        tracking_id="t-live",
        instance_id=None,
        lane="bash",
        command="echo hi",
    )
    assert prepared.admitted is True
    assert prepared.reason is None
    assert prepared.containment == "none"


def test_the_tracked_lane_is_refused_while_draining_and_returns_its_paper():
    """The tracked lane's payload is a direct child ⇒ refused + released."""
    guard = _FakeGuard(_TrackedEnforcer())
    set_spawn_draining(True)
    prepared = prepare_spawn(
        guard=guard,
        tracking_id="t-tracked",
        instance_id="inst-drain",
        lane="bash",
        command="echo hi",
    )
    assert prepared.admitted is False
    assert prepared.reason == REASON
    assert prepared.containment == "none"
    # The admission had RESERVED — the refusal must give it back, or the
    # NEXT spawn is refused with a budget reason that MASKS this one.
    assert guard.released, "the drain refusal leaked its reservation"


def test_the_service_lane_is_not_refused_while_draining():
    """The transient unit is a SIBLING — it survives the daemon's death."""
    guard = _FakeGuard(_ServiceEnforcer())
    set_spawn_draining(True)
    prepared = prepare_spawn(
        guard=guard,
        tracking_id="t-service",
        instance_id="inst-drain",
        lane="bash",
        command="echo hi",
    )
    assert prepared.admitted is True
    assert prepared.reason is None
    assert prepared.containment == "service"


def test_the_tracked_lane_is_untouched_when_the_daemon_is_not_draining():
    """No drain ⇒ the tracked lane still runs."""
    guard = _FakeGuard(_TrackedEnforcer())
    prepared = prepare_spawn(
        guard=guard,
        tracking_id="t-tracked-live",
        instance_id="inst-drain",
        lane="bash",
        command="echo hi",
    )
    assert prepared.admitted is True
    assert prepared.containment == "tracked"


# ── (a) THE REQUIRED LEG — refused BEFORE it mutates ───────────────────────


async def test_the_drain_gate_refuses_the_mutating_command_before_it_mutates(
    tmp_path,
):
    """(a) The slow fake "remove" never starts while the latch is armed.

    Both markers are ABSENT: the refusal happened BEFORE the child was
    spawned, so the mutation never began — and the caller receives the
    typed envelope whose reason is ``daemon_draining``.
    """
    marker_a, marker_b, _pidfile, command = _fake_remove(tmp_path)
    set_spawn_draining(True)
    try:
        out = await bash_module.bash.coroutine(
            command=command,
            timeout=20,
            instance_id=None,
        )
    finally:
        set_spawn_draining(False)

    assert not marker_a.exists(), "the refused child still started mutating"
    assert not marker_b.exists(), "the refused child still finished mutating"

    envelope = json.loads(out)
    assert envelope["ok"] is False
    assert envelope["reason"] == REASON
    assert envelope["containment"] == "none"


# ── (b) THE CONTROL LEG — the mid-verb kill signature is real ──────────────


async def test_the_control_leg_reproduces_the_mid_verb_kill_signature(tmp_path):
    """(b) With the gate bypassed, the SAME child dies mid-verb.

    The child is SIGKILLed through its OWN process group — the shape of
    the launcher's cgroup kill — while it sits between the two markers:
    marker A is PRESENT, marker B is ABSENT.  This is what makes (a)
    meaningful: the assertion in (a) discriminates a real mid-verb kill
    from a refused spawn.
    """
    marker_a, marker_b, pidfile, command = _fake_remove(tmp_path)
    # The gate is BYPASSED — the latch is NOT armed.
    set_spawn_draining(False)

    task = asyncio.create_task(
        bash_module.bash.coroutine(
            command=command,
            timeout=20,
            instance_id=None,
        )
    )
    pid_text = await _wait_for_text(pidfile)
    pid = int(pid_text)
    try:
        pgid = os.getpgid(pid)
    except ProcessLookupError:  # pragma: no cover — the child is alive here
        raise AssertionError("the child died before the kill could land")

    # SAFETY: never signal the test's own group, never PID 1.
    assert pgid != os.getpgid(0), "the child shares the test's process group"
    assert pgid > 1, "refusing to signal PID 1"

    os.killpg(pgid, signal.SIGKILL)

    await task

    assert marker_a.exists(), "the child never started mutating"
    assert not marker_b.exists(), (
        "the child finished mutating — the SIGKILL did not land mid-verb"
    )


# ── The WIRING pins ────────────────────────────────────────────────────────


def test_the_api_lifespan_arms_the_latch_before_the_ram_guard_teardown():
    """The api lifespan's shutdown arms the latch FIRST.

    The ram-guard teardown (``set_ram_guard(None)``) is what OPENS the
    un-contained fallback — the arming must come BEFORE it, or the
    fallback would open ungated.
    """
    src = Path("daemon/api.py").read_text(encoding="utf-8")
    arming = src.index("set_spawn_draining(True)")
    # The teardown CALL (a line of its own) — not the prose that names it.
    teardown_lines = [
        no
        for no, line in enumerate(src.splitlines(), start=1)
        if line.strip() == "set_ram_guard(None)"
    ]
    assert teardown_lines, "the ram-guard teardown call was not found"
    arming_line = src[:arming].count("\n") + 1
    assert arming_line < teardown_lines[0], (
        "the drain latch is armed AFTER the ram-guard teardown (line %d) — "
        "the un-contained fallback would open ungated"
        % teardown_lines[0]
    )


def test_the_api_composition_root_marks_the_manager_as_the_process_owner():
    """Only the PROCESS OWNER may arm the process-global latch."""
    src = Path("daemon/api.py").read_text(encoding="utf-8")
    assert "manager._drain_latch_owner = True" in src


async def test_the_manager_shutdown_arms_the_latch_as_its_first_action():
    """The manager's own shutdown arms the latch (the "every path" arming)."""
    from daemon.manager import InstanceManager

    class _StubManager:
        _drain_latch_owner = True

        @property
        def is_shutting_down(self) -> bool:
            # The idempotency guard returns right after the arming — the
            # test observes the arming and nothing else.
            return True

    set_spawn_draining(False)
    await InstanceManager.shutdown(_StubManager())
    assert is_spawn_draining() is True


async def test_a_bare_manager_does_not_arm_the_process_global_latch():
    """A manager that is NOT the process owner's must not arm the latch.

    The latch is process-wide: a bare manager (a unit test, an embedded
    use) that armed it would refuse EVERY later spawn in the process.
    """
    from daemon.manager import InstanceManager

    class _StubManager:
        @property
        def is_shutting_down(self) -> bool:
            return True

    set_spawn_draining(False)
    await InstanceManager.shutdown(_StubManager())
    assert is_spawn_draining() is False
