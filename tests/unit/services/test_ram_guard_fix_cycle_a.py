# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""FIX CYCLE A (2026-12-08) — C1 + C2, and the pins that DISCRIMINATE them.

Both defects left the suite GREEN, which is exactly why they survived:

* **C1** — the containment was INERT in production.  ``ArmedExecution.enforcer``
  defaulted to ``None`` and neither production ``arm()`` set it, so
  ``terminate_armed`` / ``classify_armed`` / ``release_armed`` all took the
  ``getattr(..., None)`` branch and SILENTLY returned ``False`` / ``None``.  A
  test double supplied the field production never set.
* **C2** — the reservation ledger leaked MONOTONICALLY.  Only ``release()``
  returned a grant; the liveness sweep, the lane's pop and a ``register()``
  overwrite all dropped the record without one, and the step-3 refusal reserved
  at admission with no release at all.  The lane reached ``budget-exhausted``
  after ~2–3 executions.

Every pin here DISCRIMINATES: each one is RED against the pre-fix tree.
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

import pytest

from daemon.services.ram_guard import guard as guard_mod
from daemon.services.ram_guard import spawn as spawn_mod
from daemon.services.ram_guard.budget import BudgetLedger
from daemon.services.ram_guard.errors import (
    ENVELOPE_KEYS,
    build_refusal_envelope,
)
from daemon.services.ram_guard.guard import RamGuard
from daemon.services.ram_guard.platform import linux_cgroup, linux_tracked
from daemon.services.ram_guard.platform.base import (
    ArmedExecution,
    ExitClass,
    MemoryRequest,
)
from daemon.services.ram_guard.spawn import (
    arm_prepared,
    classify_armed,
    release_armed,
    release_prepared,
    terminate_armed,
)
from tests.unit.services.test_ram_guard_guard import (
    TRACKING_ID,
    build_tree,
    kill_census,  # noqa: F401 — the house double
    make_guard,
    register,
)

MIB = 1024 * 1024
EXIT_OK = "ok"
EXIT_ENFORCER_OOM = "enforcer-oom"

#: The ADMISSION floor F (256 MiB) — the admission gate, UNCHANGED by the
#: paper-floor split (the v0.32.49 ledger redesign).
FLOOR = 256 * MIB

#: The PAPER floor's cap — the paper a FRESH (unsampled) execution holds.
#: The import is GUARDED so this file also runs against the PRE-FIX tree
#: (where the paper floor IS F).
try:
    from daemon.services.ram_guard.budget import PAPER_FLOOR_CAP_BYTES
except ImportError:  # pragma: no cover — the pre-fix tree
    PAPER_FLOOR_CAP_BYTES = FLOOR

#: The paper floor the LEDGER uses — DERIVED from the code, never a literal.
PAPER_FLOOR = min(FLOOR, PAPER_FLOOR_CAP_BYTES)


# ── C1 — the REAL enforcers carry themselves on the handle ─────────────────


class _FakeProc:
    """The smallest process double: an id, a live pid, nothing else."""

    def __init__(self, pid: int) -> None:
        self.pid = pid


class _FakeAsyncio:
    """A scoped stand-in for the ``asyncio`` name inside an enforcer module."""

    subprocess = asyncio.subprocess

    def __init__(self, pid: int = 424242) -> None:
        self._pid = pid
        self.argv: list[str] | None = None

    async def create_subprocess_exec(self, *argv, **kwargs):
        self.argv = list(argv)
        return _FakeProc(self._pid)

    async def create_subprocess_shell(self, command, **kwargs):
        self.argv = [str(command)]
        return _FakeProc(self._pid)


def _request(**overrides) -> MemoryRequest:
    base = dict(
        argv=["/bin/true"],
        cwd=None,
        env={},
        stdin=None,
        stdout=None,
        stderr=None,
        shell=False,
        tracking_id=TRACKING_ID,
        lane="bash",
        instance_id="i-1",
    )
    base.update(overrides)
    return MemoryRequest(**base)


@pytest.mark.asyncio
async def test_the_real_cgroup_arm_sets_the_enforcer_on_the_handle(monkeypatch):
    """THE C1 PIN — the real ``linux-cgroup`` arm carries itself.

    RED against the pre-fix tree: ``armed.enforcer`` was ``None``.
    """
    fake = _FakeAsyncio()
    monkeypatch.setattr(linux_cgroup, "asyncio", fake)
    enforcer = linux_cgroup.LinuxCgroupEnforcer()

    armed = await enforcer.arm(_request(), 64 * MIB)

    assert armed.enforcer is enforcer, (
        "the handle carries NO enforcer — terminate/classify/release "
        "would silently no-op in production"
    )
    assert armed.unit == linux_cgroup.build_unit_name(TRACKING_ID)


@pytest.mark.asyncio
async def test_the_real_tracked_arm_sets_the_enforcer_on_the_handle(monkeypatch):
    """The same pin for the real ``linux-tracked`` arm."""
    fake = _FakeAsyncio()
    monkeypatch.setattr(linux_tracked, "asyncio", fake)
    monkeypatch.setattr(linux_tracked.os, "getpgid", lambda pid: 424242)
    enforcer = linux_tracked.LinuxTrackedEnforcer()

    armed = await enforcer.arm(_request(), 64 * MIB)

    assert armed.enforcer is enforcer


# ── C1 — the three helpers really REACH the mechanism ──────────────────────


async def _arm_for_real(enforcer, monkeypatch, tracking_id=TRACKING_ID):
    """The handle from the REAL ``arm()`` — no hand-wired ``enforcer=``.

    **Fix cluster E:** the helper-dispatch pins used to hand-build the
    handle, so they could not catch the C1 class recurring through the
    production path.  These are END-TO-END: ``arm()`` → the helper.
    """
    fake = _FakeAsyncio()
    monkeypatch.setattr(linux_cgroup, "asyncio", fake)
    request = MemoryRequest(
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
    return await enforcer.arm(request, 64 * MIB)


@pytest.mark.asyncio
async def test_terminate_armed_really_kills_the_unit(monkeypatch):
    """END-TO-END: ``arm()`` → ``terminate_armed`` → ``kill_unit``.

    The UNIT, not the client.  RED against the pre-fix tree: the helper
    returned False without calling anything, so a timeout killed only the
    ``--wait`` client — and with the handle hand-built, the class could
    also recur through the production path (fix cluster E).
    """
    seen: list[tuple] = []
    monkeypatch.setattr(
        linux_cgroup, "kill_unit", lambda unit, **kw: seen.append((unit, kw)) or True
    )
    # Pin the bus on the ENFORCER (D2, 2026-12-19 review): ``bus=None``
    # resolves ``ENSEMBLE_TRANSIENT_BUS``/the host's user-bus socket, so the
    # asserted ``"bus": "user"`` was host-coupled (it flipped to "system"
    # under ``ENSEMBLE_TRANSIENT_BUS=system`` or on hosts without
    # ``/run/user/<uid>/bus``).  An explicit constructor bus freezes it
    # BEFORE ``arm()`` first-use resolution.
    enforcer = linux_cgroup.LinuxCgroupEnforcer(bus="user")
    armed = await _arm_for_real(enforcer, monkeypatch)

    assert terminate_armed(armed, force=True) is True

    # The bus rides the call too (user-bus migration, 2026-12-19): the unit
    # is killed on the manager that minted it.
    assert seen == [
        ("ensemble-exec-t-1.service", {"signal": "KILL", "bus": "user"})
    ], seen


@pytest.mark.asyncio
async def test_release_armed_really_cleans_the_unit_up(monkeypatch):
    """``release_armed`` reaches ``cleanup_unit`` — stop + reset-failed.

    RED against the pre-fix tree: the helper returned without calling
    anything, so every execution leaked a unit row AND its world-readable
    ExecStart for the daemon's lifetime.
    """
    seen: list[str] = []
    monkeypatch.setattr(
        linux_cgroup, "cleanup_unit", lambda unit, **kw: seen.append(unit) or True
    )
    enforcer = linux_cgroup.LinuxCgroupEnforcer()
    armed = await _arm_for_real(enforcer, monkeypatch)

    release_armed(armed)

    assert seen == ["ensemble-exec-t-1.service"], seen


@pytest.mark.asyncio
async def test_classify_armed_really_reads_the_unit_outcome(monkeypatch):
    """A cgroup-OOM is READ — the verdict is not fabricated.

    RED against the pre-fix tree: the helper returned ``None``, so the
    kernel's verdict was never read and ``ram_killed`` stayed False.
    """
    monkeypatch.setattr(
        linux_cgroup,
        "read_unit_outcome",
        lambda unit, **kw: linux_cgroup.UnitOutcome(
            unit=unit,
            result="oom-kill",
            exec_main_code="killed",
            exec_main_status=9,
            oom_killed=True,
            peak_bytes=64 * MIB,
        ),
    )
    enforcer = linux_cgroup.LinuxCgroupEnforcer()
    armed = await _arm_for_real(enforcer, monkeypatch)

    verdict = classify_armed(armed, 137)

    assert verdict is not None, "classify_armed returned None — the verdict is unprovable"
    assert verdict.kind == EXIT_ENFORCER_OOM, verdict
    assert verdict.reason == "cgroup-oom-kill"
    assert verdict.peak_bytes == 64 * MIB


# ── C1 — a handle with no enforcer is LOUD, never a silent no-op ────────────


@pytest.mark.parametrize(
    ("helper", "expected"),
    # ``release_armed`` returns the STOP CONFIRMATION since C1 (the
    # contained-exec fast path needs the caller's evidence that the unit
    # was stopped) ⇒ a handle with no enforcer confirms NOTHING ⇒
    # ``False``.  The pin's INTENT (the refusal is LOUD) is unchanged.
    [(terminate_armed, False), (classify_armed, None), (release_armed, False)],
)
def test_a_handle_with_no_enforcer_is_loud(helper, expected, caplog):
    """The silent ``False``/``None`` is what made C1 invisible. It is LOUD now."""
    bare = ArmedExecution(kind="linux-cgroup", pid=1, pgid=1, unit="u.service",
                          tracking_id=TRACKING_ID, process=None, metadata={},
                          enforcer=None)
    with caplog.at_level(logging.ERROR, logger="daemon.services.ram_guard.spawn"):
        result = helper(bare) if helper is not classify_armed else helper(bare, 0)

    assert result == expected
    assert any("NO enforcer on the handle" in m for m in caplog.messages), caplog.messages


# ── C2 — the ledger DRAINS across a full lifecycle ─────────────────────────


class _FixedFootprint:
    """A KNOWN daemon footprint — the test's budget must not depend on the
    HOST's memory state (on a busy host the daemon's own anon footprint can
    exceed the host's available memory, which zeroes the fleet budget)."""

    def __init__(self, value: int) -> None:
        self._value = int(value)

    def anon_bytes(self):
        return self._value


def _ledger_state(guard):
    return guard.budget_snapshot().as_dict()


def _admitted_record(
    guard, tracking_id=TRACKING_ID, instance_id="i-1", ceiling_bytes=3072 * MIB
):
    """Admit (that is what RESERVES) then register — the real spawn order."""
    outcome = guard.admit(
        tracking_id=tracking_id, instance_id=instance_id, lane="bash"
    )
    assert outcome.admitted is True, outcome.reason
    record = register(
        guard,
        tracking_id=tracking_id,
        instance_id=instance_id,
        # An EXPLICIT watch ceiling: the ledger tests want NO breach, the
        # lane-pop test wants one.  (The shared resolved ceiling is
        # mutated by every admission — cluster C's item.)
        ceiling_bytes=ceiling_bytes,
        reserved_bytes=outcome.reserved_bytes,
        lane_key=outcome.lane_key,
    )
    return record, outcome


def test_the_ledger_drains_to_zero_across_a_full_lifecycle(tmp_path, kill_census):
    """THE C2 PIN — spawn → exit → sweep → the grant is BACK.

    RED against the pre-fix tree: the sweep popped the record without
    returning the grant, so the ledger leaked one reservation per cycle.
    """
    root = build_tree(tmp_path / "proc")
    guard, _root = make_guard(tmp_path, root=root, daemon_footprint=_FixedFootprint(256 * MIB))

    record, outcome = _admitted_record(guard)
    assert outcome.reserved_bytes > 0
    assert _ledger_state(guard)["fleet_reserved_bytes"] == outcome.reserved_bytes

    # The execution exits: the client dies, the group empties, the sweep
    # pops the record — and MUST return the grant.
    import shutil as _shutil

    guard._tick_once()          # the sweep judges only a SAMPLED record
    assert record.samples > 0
    for member in record.ever_members:
        _shutil.rmtree(root / str(member), ignore_errors=True)
    # A SECOND tick recomputes group_member_count from the now-empty tree
    # (the sweep reads the value the TICK last stored — it never
    # re-enumerates, which is exactly why the stale count mattered).
    guard._tick_once()
    assert record.group_member_count == 0, record.group_member_count
    guard._liveness_sweep()

    assert guard.read_verdict(TRACKING_ID) is None or (
        guard.read_verdict(TRACKING_ID).state == "RELEASED"
    )
    assert _ledger_state(guard)["fleet_reserved_bytes"] == 0, _ledger_state(guard)

    # And the NEXT execution is admitted — the lane does not wedge.
    second = guard.admit(tracking_id="t-2", instance_id="i-1", lane="bash")
    assert second.admitted is True, second.reason


def test_release_is_idempotent_no_double_return(tmp_path, kill_census, monkeypatch):
    """Two exit paths racing one record return the grant ONCE."""
    root = build_tree(tmp_path / "proc")
    guard, _root = make_guard(tmp_path, root=root, daemon_footprint=_FixedFootprint(256 * MIB))
    # F10 (Phase 3): the admission must succeed with a real ceiling —
    # patch the platform seam (NullMemoryInfo on darwin) so the guard's
    # fleet budget is non-zero (the test's subject is the idempotency
    # of ``_release_reservation_once``, not the admission's refusal).
    monkeypatch.setattr(guard, "_available_bytes", lambda: 8 * 1024 * 1024 * 1024)
    record, outcome = _admitted_record(guard)

    guard._release_reservation_once(record)
    guard._release_reservation_once(record)

    assert record.reservation_returned is True
    assert _ledger_state(guard)["fleet_reserved_bytes"] == 0


def test_the_lane_pop_returns_the_grant(tmp_path, kill_census, monkeypatch):
    """The kill path's terminal pop returns the grant — through the ONE retire.

    **RE-CUT (v0.32.49 ledger redesign).**  The pre-redesign assertion
    compared the ledger to the ADMISSION's provisional paper.  After the
    hand-off the ledger holds the RECORD's DERIVED paper — ``min(paper
    floor, record.ceiling_bytes)`` — so that comparison was stale.  The
    SUBSTANCE (what this pin exists for) is now reached: the pop must
    return the old grant AND must funnel through
    ``_release_reservation_once`` (the ONE retire path).
    """
    from tests.unit.services.test_ram_guard_guard import CEILING_BYTES

    root = build_tree(tmp_path / "proc")
    guard, _root = make_guard(tmp_path, root=root, daemon_footprint=_FixedFootprint(256 * MIB))
    record, outcome = _admitted_record(guard, ceiling_bytes=CEILING_BYTES)
    # the DERIVED paper of the REGISTERED record — never the admission's
    # provisional amount (the record's own ceiling is CEILING_BYTES)
    assert _ledger_state(guard)["fleet_reserved_bytes"] == min(
        PAPER_FLOOR, CEILING_BYTES
    ), _ledger_state(guard)

    # the SUBJECT: the pop must funnel through the ONE idempotent retire
    seen: list[str] = []
    real = guard._release_reservation_once

    def _spy(rec):
        seen.append(rec.tracking_id)
        return real(rec)

    monkeypatch.setattr(guard, "_release_reservation_once", _spy)

    guard._tick_once()
    guard._lane_once()

    assert record.reservation_returned is True
    assert seen == [TRACKING_ID], (
        "the lane pop did NOT funnel through _release_reservation_once: %r" % (seen,)
    )
    assert _ledger_state(guard)["fleet_reserved_bytes"] == 0, _ledger_state(guard)


def test_a_register_overwrite_returns_the_overwritten_grant(tmp_path, kill_census):
    """An overwrite drops the ONLY reference to the earlier watch.

    **RE-CUT (v0.32.49 ledger redesign).**  The old assertion repriced the
    ledger as ``admission + replacement − admission`` — accumulated-amount
    semantics the redesign REPLACED.  The pin's subject is the overwrite:
    the old watch's grant comes back, and the REPLACEMENT is the one
    registered.  The MID-SWAP ledger value is deliberately NOT pinned here
    (the ``register()`` overwrite window is a REPORTED finding — base and
    tree behave identically; it is not this lane's to change).
    """
    root = build_tree(tmp_path / "proc")
    guard, _root = make_guard(tmp_path, root=root, daemon_footprint=_FixedFootprint(256 * MIB))
    first, outcome = _admitted_record(guard)
    assert _ledger_state(guard)["fleet_reserved_bytes"] == min(
        PAPER_FLOOR, first.ceiling_bytes
    ), _ledger_state(guard)

    # A SECOND admission + register on the SAME tracking id overwrites the
    # first watch — which drops the only reference to its grant.
    second_outcome = guard.admit(
        tracking_id=TRACKING_ID, instance_id="i-1", lane="bash"
    )
    replacement = register(
        guard,
        tracking_id=TRACKING_ID,
        instance_id="i-1",
        reserved_bytes=second_outcome.reserved_bytes,
        lane_key=second_outcome.lane_key,
    )

    # THE SUBJECT (i): the OLD watch's grant went back.
    assert first.reservation_returned is True
    # THE SUBJECT (ii): the REPLACEMENT is the registered watch.
    assert replacement is not first
    assert guard.read_verdict(TRACKING_ID) is replacement

    # The ledger RECOVERS on the next reconcile to exactly the
    # replacement's DERIVED paper (its own registered ceiling) — never the
    # old accumulated amount, and never the mid-swap 0.
    guard._tick_once()
    assert _ledger_state(guard)["fleet_reserved_bytes"] == min(
        PAPER_FLOOR, replacement.ceiling_bytes
    ), _ledger_state(guard)


# ── C2 — the REFUSAL path returns what admission reserved ───────────────────


class _RefusingGuard:
    """A guard whose enforcer cannot be armed — the step-3 refusal."""

    containment_mode = "require"
    budget_ledger = None

    def __init__(self, ledger):
        self._ledger = ledger
        self.released: list[tuple] = []

    def admit(self, *, tracking_id, instance_id, lane, ceiling_bytes=None):
        from daemon.services.ram_guard.guard import AdmissionOutcome

        result = self._ledger.admit(
            lane_key="i-1",
            requested_ceiling_bytes=512 * MIB,
            mem_available_bytes=8 * 1024 * MIB,
            # The daemon's own ANONYMOUS footprint (D) must be KNOWN:
            # an unknown D is fail-closed (the fleet budget is 0 and the
            # admission is refused) — fix cluster C2.
            daemon_anon_bytes=256 * MIB,
            # The reservation id the double's release can pop (v0.32.49:
            # the release is BY ID, never an amount match).
            reservation_id=tracking_id,
        )
        return AdmissionOutcome(
            admitted=result.admitted,
            ceiling_bytes=result.ceiling_bytes,
            ceiling_source="explicit",
            budget=result.budget.as_dict(),
            reason=result.reason,
            lane_key=result.lane_key,
            reserved_bytes=result.reserved_bytes,
            reservation_id=result.reservation_id,
        )

    def resolve_enforcer(self, mode):
        from daemon.services.ram_guard.platform.base import Capability

        return None, Capability(available=False, reason="no memory enforcer")

    def release_reservation(
        self, *, lane_key="daemon", reserved_bytes=0, reservation_id=""
    ):
        # v0.32.49: the spawn-side release pops the in-flight entry BY
        # ID (the id is the observable; the amount is informational).
        self.released.append((lane_key, reservation_id))
        self._ledger.release_grant(reservation_id)


def test_the_containment_unavailable_refusal_returns_its_reservation():
    """THE C2 PIN — the refusal is NOT masked as ``budget-exhausted``.

    RED against the pre-fix tree: the step-3 refusal reserved at
    admission and never released, so the NEXT spawn was refused with
    ``budget-exhausted`` and the real reason disappeared.
    """
    ledger = BudgetLedger()
    guard = _RefusingGuard(ledger)

    prepared = spawn_mod.prepare_spawn(
        guard=guard,
        tracking_id=TRACKING_ID,
        instance_id="i-1",
        lane="bash",
        command="/bin/true",
    )

    assert prepared.admitted is False
    assert prepared.reason == "containment-unavailable"
    # The grant is BACK — the ledger is empty.  (v0.32.49: the release
    # is BY RESERVATION ID — the observable is the popped entry's id,
    # never an amount match.)
    assert len(guard.released) == 1, guard.released
    assert guard.released[0][1], guard.released
    assert ledger.fleet_reserved_bytes() == 0, ledger.fleet_reserved_bytes()

    # And the SECOND spawn is refused for the REAL reason, not budget.
    again = spawn_mod.prepare_spawn(
        guard=guard,
        tracking_id="t-2",
        instance_id="i-1",
        lane="bash",
        command="/bin/true",
    )
    assert again.admitted is False
    assert again.reason == "containment-unavailable", again.reason


# ── C2 — a spawn that FAILS TO ARM returns its grant ────────────────────────


class _RaisingEnforcer:
    name = "linux-cgroup"

    async def arm(self, request, budget_bytes):
        raise RuntimeError("systemd-run exploded")


class _NoneEnforcer:
    name = "linux-cgroup"

    async def arm(self, request, budget_bytes):
        return None


@pytest.mark.asyncio
@pytest.mark.parametrize("enforcer", [_RaisingEnforcer(), _NoneEnforcer()])
async def test_a_failed_arm_returns_the_reservation(enforcer):
    """THE C2 PIN — ``arm()`` raising/returning nothing does not leak a grant."""
    released: list[int] = []
    prepared = spawn_mod.PreparedSpawn(
        admitted=True,
        ceiling_bytes=64 * MIB,
        enforcer=enforcer,
        request=_request(),
        reserved_bytes=64 * MIB,
        release_fn=lambda: released.append(64 * MIB),
    )

    if isinstance(enforcer, _RaisingEnforcer):
        with pytest.raises(RuntimeError):
            await arm_prepared(prepared)
    else:
        assert await arm_prepared(prepared) is None

    assert released == [64 * MIB], "the grant was NOT returned on the failed arm"


def test_release_prepared_is_at_most_once():
    released: list[int] = []
    prepared = spawn_mod.PreparedSpawn(
        admitted=True, release_fn=lambda: released.append(1)
    )
    release_prepared(prepared)
    release_prepared(prepared)
    assert released == [1]


# ── THE REFUSAL ENVELOPE — the emitted surface, pinned ─────────────────────


def test_the_refusal_envelope_key_set_and_order():
    """The emitted refusal surface — the suite pinned the FEEDER, never this."""
    raw = build_refusal_envelope(
        "containment-unavailable",
        surface="bash.exec",
        ceiling_bytes=123,
        ceiling_source="mem-available",
        budget={"fleet_limit_bytes": 1},
        containment="unavailable",
        unit=None,
        capability_reason="no memory enforcer for Darwin (macos-rlimit not implemented)",
    )
    payload = json.loads(raw)

    assert tuple(payload.keys()) == ENVELOPE_KEYS
    assert list(payload.keys())[-1] == "message", "the message MUST be last"
    assert payload["ok"] is False
    assert payload["code"] == "ram_limit_exceeded"
    assert payload["reason"] == "containment-unavailable"
    assert payload["containment"] == "unavailable"
    assert payload["surface"] == "bash.exec"
    assert payload["limit_bytes"] == 123
    assert payload["ceiling_source"] == "mem-available"
    assert "Darwin" in payload["capability"]
    assert "REFUSED before it started" in payload["message"]
    assert "Nothing was armed" in payload["message"]


def test_the_budget_exhausted_envelope_is_not_the_capability_one():
    """The two refusals are DISTINGUISHABLE on the emitted surface."""
    budget = json.loads(build_refusal_envelope("budget-exhausted"))
    capability = json.loads(
        build_refusal_envelope("containment-unavailable", capability_reason="no enforcer")
    )
    assert budget["reason"] != capability["reason"]
    assert "Missing capability" not in budget["message"]
    assert "Missing capability" in capability["message"]


def test_the_command_never_started_on_the_refusal_path(monkeypatch):
    """A spy on process creation: the refusal path starts NOTHING."""
    started: list[str] = []
    real_exec = asyncio.create_subprocess_exec
    real_shell = asyncio.create_subprocess_shell

    async def spy_exec(*argv, **kwargs):
        started.append("exec:" + " ".join(str(a) for a in argv))
        return await real_exec(*argv, **kwargs)

    async def spy_shell(command, **kwargs):
        started.append("shell:" + str(command))
        return await real_shell(command, **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy_exec)
    monkeypatch.setattr(asyncio, "create_subprocess_shell", spy_shell)

    ledger = BudgetLedger()
    guard = _RefusingGuard(ledger)
    prepared = spawn_mod.prepare_spawn(
        guard=guard,
        tracking_id=TRACKING_ID,
        instance_id="i-1",
        lane="bash",
        command="/bin/true",
    )

    assert prepared.admitted is False
    assert prepared.enforcer is None
    assert started == [], started
