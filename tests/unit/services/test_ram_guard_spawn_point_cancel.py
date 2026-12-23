# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""(iteration 002) — a cancellation INSIDE ``enforcer.arm()`` strands nothing.

**THE DEFECT (approver iteration 001, blocking #1).**  ``bash.py``'s cancel
arm claimed coverage of "EITHER await point (spawn or wait_for)" — the code
did not deliver the spawn one.  A cancellation landing INSIDE
``enforcer.arm()``:

* is a ``BaseException`` — ``arm_prepared``'s arm-time ``except Exception``
  (spawn.py) never caught it, so the ledger release it owns never ran
  from there;
* leaves ``proc`` and ``_armed`` UNBOUND in the lane, so the lane's cancel
  arm (``if proc is not None:``) skips its WHOLE cleanup — the unit the
  enforcer had already minted (the ``systemd-run`` client forked, the
  manager asked for the unit, the transport's pipes still connecting) is
  RUNNING with nobody holding its name;
* then the lane's ``finally`` returns the LEDGER grant anyway — paper
  back, payload alive, unaccounted: the mirror image of the stranding
  bug the lane exists to kill.

**THE SEAM.**  The unit NAME is in hand BEFORE the arm:
``prepare_spawn`` asks the enforcer's ``unit_name()`` seam and stores the
answer on ``prepared.unit`` — the same ``build_unit_name(tracking_id)`` the
cgroup arm mints under.  ``arm_prepared``'s new cancel arm builds a
UNIT-ONLY handle from it (``pid=pgid=0`` — the cgroup ``terminate`` /
``release`` read the unit and the bus, never a pid), stops the unit,
releases it, returns the paper, and ONLY THEN re-raises.

**WHAT THIS PINS.**

* **THE SEAM LEG** (direct ``arm_prepared``, cancelled mid-await): the
  unit stop was REQUESTED (``terminate(force=True)``), the unit was
  RELEASED, no unit is left running, the ledger grant came back EXACTLY
  ONCE, and the ``CancelledError`` still propagates.
* **THE LANE LEG** (through ``bash.coroutine``): the same, observed on the
  guard's ONE ordered event stream — unit stopped, unit released, THEN
  paper returned.  The lane's ``finally`` releases the ledger too
  (idempotent), so the ORDER and the unit legs are the discriminators.
* **THE NO-UNIT CONTROL**: a tracked-shaped preparation (``unit=None``)
  is NEVER handed the synthetic handle — a pid-bearing enforcer given
  ``pgid=0`` would signal the CALLER's own process group.  (Its paper
  STILL comes back exactly once — see the mutation proof below.)
* **THE PAPER GATE** (approver note 3 — the mirror of the wait path's
  C-1 invariant): the ledger grant is returned ONLY on a CONFIRMED stop
  (``release_armed`` → ``True``); an UNCONFIRMED stop HOLDS the paper
  (``release_fn`` stays callable — held, not lost) and is logged at
  ERROR with the unit named.  The paired control returns it on a
  confirmed stop.

**MUTATION PROOF (the house rule).**  Remove the ``_abandon_arm(...)``
call from ``arm_prepared``'s cancel arm → SIX of this file's eight legs
FAIL: the seam leg (``terminated == []``), the NO-UNIT CONTROL (its
``released == [PAPER]`` — without the cleanup the paper never comes
back, so the control pins the cleanup as well as the "no handle" fact),
the lane leg (the missing unit events), the AST pin, and both gate legs.
The TWO that still pass pin what must NOT change: the tree-identity pin
and the plain-exception semantics.  Measured at the approver-note commit:
**6 failed / 2 passed** on this file; **6 failed / 10 passed** on the
three-file set with ``test_ram_guard_fake_cgroup_release`` +
``test_bash_ram_guard_cancel_confirmation`` (the approver's own run, on
the pre-gate six-test file, read 4 failed / 10 passed — the same four
legs).  An earlier version of this paragraph claimed the no-unit control
"still passes" under the mutation — it does NOT; the assertions were
always right, the coverage is STRONGER than that text claimed.  The
module under test is resolved with ``importlib.import_module``; every
interception is COUNTED and the count is asserted ``> 0``.  The paper
gate has its OWN mutation proof: make the paper unconditional again →
ONLY the ``held`` leg fails (1 failed / 7 passed).

**THE AST PIN IS SECONDARY AND NARROW.**  It re-derives ONE fact from the
source — the cancel handler inside ``arm_prepared`` calls ``_abandon_arm``
and re-raises — and an ``IfExp`` / ``if`` reintroduction of the old
behaviour EVADES it.  The behavioural legs above are the primary proof.
"""

from __future__ import annotations

import ast
import asyncio
import importlib
import logging
from pathlib import Path

import pytest

from daemon.services.ram_guard import set_ram_guard
from daemon.services.ram_guard.platform.base import (
    ArmedExecution,
    MemoryEnforcer,
    MemoryRequest,
)
from daemon.services.ram_guard.spawn import PreparedSpawn
from tests.tools.test_bash_ram_guard import _RecordingGuard

#: The modules under test — resolved through ``importlib`` ON PURPOSE.
spawn_module = importlib.import_module("daemon.services.ram_guard.spawn")
bash_module = importlib.import_module("daemon.tools.bash")

MIB = 1024 * 1024
PAPER = 64 * MIB
TRACKING_ID = "spawn-point-cancel-1"
RESERVATION_ID = "ram-res-spawn-point-cancel"
UNIT = "ensemble-exec-%s.service" % TRACKING_ID


class _LedgerGuard(_RecordingGuard):
    """The recording guard WITH the v0.32.49 ledger seam.

    ``_RecordingGuard`` predates ``release_reservation`` (the hook
    ``prepare_spawn`` closes over in ``release_fn``); without it the
    ledger release from the arm path would die on an ``AttributeError``
    inside ``_release_reservation`` (swallowed, logged) and the pin could
    not observe the paper coming back through the hook it is supposed to.
    """

    def release_reservation(self, *, lane_key="daemon", reserved_bytes=0, reservation_id=""):
        return self.release_grant(reservation_id)


class _MintThenAwaitEnforcer(MemoryEnforcer):
    """MINT a fake unit, THEN park on an Event — the spawn-point window.

    ``arm()`` is the shape the cgroup enforcer has at its spawn await:
    the unit name is derived and the unit is RUNNING (``units_running``)
    BEFORE the first real await; the handle is built only AFTER it.  A
    cancellation during the await leaves the minted unit behind with no
    handle — exactly the stranding window.
    """

    name = "linux-cgroup"

    def __init__(self, events: list | None = None) -> None:
        self.events = events if events is not None else []
        self.units_running: set[str] = set()
        self.terminated: list[tuple[str, bool]] = []
        self.released: list[str] = []
        self.armed: list[ArmedExecution] = []
        self.arm_calls = 0
        self.entered = asyncio.Event()

    def unit_name(self, tracking_id: str):
        """The ``prepare_spawn`` seam — the name is known BEFORE the arm."""
        return "ensemble-exec-%s.service" % tracking_id

    async def arm(self, request, budget_bytes: int) -> ArmedExecution:
        self.arm_calls += 1
        unit = self.unit_name(request.tracking_id)
        self.units_running.add(unit)  # MINTED — running, nobody holds it
        self.entered.set()
        await asyncio.Event().wait()  # park: the cancellation lands here
        proc = await asyncio.create_subprocess_exec("/bin/true")  # pragma: no cover
        armed = ArmedExecution(
            kind=self.name,
            pid=int(proc.pid),
            pgid=int(proc.pid),
            unit=unit,
            tracking_id=request.tracking_id,
            process=proc,
            metadata={"lane": request.lane},
            enforcer=self,
        )
        self.armed.append(armed)
        return armed

    def terminate(self, handle: ArmedExecution, *, force: bool = False) -> bool:
        """The kill REQUEST — recorded; a pid-bearing handle is REFUSED.

        ``pgid == 0`` with no unit would make a real pid-bearing enforcer
        signal the CALLER's process group; the double makes that shape a
        loud test failure instead.
        """
        assert handle.unit, "a pid-less handle reached a pid-bearing kill"
        assert handle.pgid == 0, "the abandoned handle must never carry a pgid"
        self.terminated.append((handle.unit, bool(force)))
        self.events.append(("abandon_terminate", handle.unit, bool(force)))
        self.units_running.discard(handle.unit)
        return True

    def release(self, handle: ArmedExecution) -> bool:
        """The stop CONFIRMATION (C1): True iff the unit is not running."""
        self.released.append(handle.unit)
        self.events.append(("abandon_release", handle.unit))
        return handle.unit not in self.units_running


class _UnitSurvivesTheStopEnforcer(_MintThenAwaitEnforcer):
    """The stop is REQUESTED, asked for — and the unit SURVIVES.

    ``terminate`` records the request but the unit stays in
    ``units_running``; the inherited ``release`` therefore answers
    ``False`` — the stop is UNCONFIRMED (the payload may still be alive).
    """

    def terminate(self, handle: ArmedExecution, *, force: bool = False) -> bool:
        assert handle.unit, "a pid-less handle reached a pid-bearing kill"
        self.terminated.append((handle.unit, bool(force)))
        self.events.append(("abandon_terminate", handle.unit, bool(force)))
        return False  # the kill request did NOT land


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
        instance_id="i-spawn-point",
    )
    base.update(overrides)
    return MemoryRequest(**base)


def _prepared(enforcer, *, unit, released: list[int]) -> PreparedSpawn:
    return PreparedSpawn(
        admitted=True,
        ceiling_bytes=PAPER,
        ceiling_source="mem-available",
        lane_key="i-spawn-point",
        containment="service" if unit else "tracked",
        enforcer=enforcer,
        request=_request(),
        unit=unit,
        reserved_bytes=PAPER,
        reservation_id=RESERVATION_ID,
        reservation_bytes=PAPER,
        release_fn=lambda: released.append(PAPER),
    )


def _module_tree(module) -> Path:
    path = Path(module.__file__).resolve()
    for parent in path.parents:
        if parent.name == "daemon":
            return parent.parent
    raise AssertionError(f"not a daemon-tree module: {path}")


async def _cancel_inside_the_arm(coro, enforcer):
    """Run ``coro`` until the enforcer has MINTED, then cancel it."""
    task = asyncio.ensure_future(coro)
    await asyncio.wait_for(enforcer.entered.wait(), 5.0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert task.cancelled(), "the cancellation did not propagate as a cancel"


class TestTheModuleUnderTestIsTheRightTree:
    """The CWD trap (house rule) — the wrong tree must be detectable."""

    def test_the_modules_under_test_share_the_daemon_tree(self):
        daemon_module = importlib.import_module("daemon")
        assert _module_tree(spawn_module) == _module_tree(daemon_module)
        assert _module_tree(bash_module) == _module_tree(daemon_module)


class TestTheSeamLeg:
    """Direct ``arm_prepared`` — cancelled INSIDE the enforcer's await."""

    async def test_a_cancel_inside_arm_stops_the_unit_and_returns_the_paper(self):
        enforcer = _MintThenAwaitEnforcer()
        released: list[int] = []
        prepared = _prepared(enforcer, unit=UNIT, released=released)
        assert prepared.unit == UNIT, "the unit name must be in hand BEFORE the arm"

        await _cancel_inside_the_arm(
            spawn_module.arm_prepared(prepared), enforcer
        )

        # ── THE INTERCEPTION WAS IN FORCE (the mutation proof) ──
        assert enforcer.arm_calls > 0, "arm() was never entered"
        assert enforcer.entered.is_set(), "the mint never happened"
        # ── THE UNIT: stop REQUESTED with force, then RELEASED ──
        assert enforcer.terminated == [(UNIT, True)], enforcer.terminated
        assert enforcer.released == [UNIT], enforcer.released
        # ── NO STRANDED RECORD: the minted unit is no longer running ──
        assert enforcer.units_running == set(), enforcer.units_running
        assert enforcer.armed == [], "no handle was ever returned"
        # ── THE PAPER: the ledger grant came back EXACTLY ONCE ──
        assert released == [PAPER], released
        assert prepared.release_fn is None, "at most once"
        # ── THE CANCEL PROPAGATED (asserted inside the helper) ──

    async def test_a_tracked_shaped_preparation_is_never_handed_the_handle(self):
        """The no-unit control — ``pgid=0`` must never reach a pid kill."""
        enforcer = _MintThenAwaitEnforcer()
        released: list[int] = []
        prepared = _prepared(enforcer, unit=None, released=released)

        await _cancel_inside_the_arm(
            spawn_module.arm_prepared(prepared), enforcer
        )

        assert enforcer.arm_calls > 0
        # Nothing unit-shaped was touched …
        assert enforcer.terminated == [], enforcer.terminated
        assert enforcer.released == [], enforcer.released
        # … but the paper STILL came back, exactly once.
        assert released == [PAPER], released

    async def test_the_arm_time_exception_semantics_are_unchanged(self):
        """(iv) — a PLAIN exception from ``arm()`` is NOT the cancel path.

        It releases the paper (fix cycle C2, unchanged) and never touches
        a unit: the plain-failure path has no mint to stop.
        """

        class _Raises:
            name = "linux-cgroup"

            def __init__(self):
                self.terminate_calls = 0
                self.release_calls = 0

            async def arm(self, request, budget_bytes):
                raise RuntimeError("systemd-run exploded")

            def terminate(self, handle, *, force=False):
                self.terminate_calls += 1
                return True

            def release(self, handle):
                self.release_calls += 1
                return True

        enforcer = _Raises()
        released: list[int] = []
        prepared = _prepared(enforcer, unit=UNIT, released=released)
        with pytest.raises(RuntimeError):
            await spawn_module.arm_prepared(prepared)
        assert released == [PAPER]
        assert enforcer.terminate_calls == 0
        assert enforcer.release_calls == 0


class TestThePaperIsGatedOnTheStopConfirmation:
    """Approver note 3 — the mirror of the wait path's C-1 invariant.

    ``release_armed`` returns the STOP CONFIRMATION.  The ledger grant is
    returned ONLY on a confirmed stop; an unconfirmed stop HOLDS the
    paper (the grant stays in the ledger until the TTL net reclaims it)
    and the case is logged with the unit named.  Mutation proof: make the
    paper unconditional again → the ``held`` leg FAILS on
    ``released == [PAPER]``; the ``confirmed`` leg and every other pin in
    this file still pass (they must — they pin what must NOT change).
    """

    async def test_an_unconfirmed_stop_holds_the_paper_and_is_logged(
        self, caplog
    ):
        enforcer = _UnitSurvivesTheStopEnforcer()
        released: list[int] = []
        prepared = _prepared(enforcer, unit=UNIT, released=released)

        with caplog.at_level(logging.ERROR, logger=spawn_module.logger.name):
            await _cancel_inside_the_arm(
                spawn_module.arm_prepared(prepared), enforcer
            )

        # ── THE INTERCEPTION WAS IN FORCE ──
        assert enforcer.arm_calls > 0 and enforcer.entered.is_set()
        # ── THE STOP WAS REQUESTED, THE CONFIRMATION WAS ASKED FOR ──
        assert enforcer.terminated == [(UNIT, True)], enforcer.terminated
        assert enforcer.released == [UNIT], enforcer.released
        # ── … AND THE UNIT SURVIVED: the stop is UNCONFIRMED ──
        assert enforcer.units_running == {UNIT}, enforcer.units_running
        # ── THE PAPER IS HELD: not returned — and still returnable ──
        assert released == [], released
        assert callable(prepared.release_fn), "the paper is held, not lost"
        # ── THE UNCONFIRMED CASE IS LOGGED, THE UNIT NAMED ──
        unconfirmed = [
            r for r in caplog.records if "UNCONFIRMED" in r.getMessage()
        ]
        assert unconfirmed, caplog.text
        assert all(r.levelno == logging.ERROR for r in unconfirmed)
        assert UNIT in unconfirmed[0].getMessage()

    async def test_a_confirmed_stop_returns_the_paper(self):
        """The paired control — the SAME cancel, the unit DOES stop."""
        enforcer = _MintThenAwaitEnforcer()
        released: list[int] = []
        prepared = _prepared(enforcer, unit=UNIT, released=released)

        await _cancel_inside_the_arm(
            spawn_module.arm_prepared(prepared), enforcer
        )

        assert enforcer.units_running == set(), enforcer.units_running
        assert released == [PAPER], released
        assert prepared.release_fn is None, "at most once"


class TestTheLaneLeg:
    """Through ``bash.coroutine`` — the ORDER on ONE event stream."""

    @pytest.fixture(autouse=True)
    def _ram_fence(self, monkeypatch, tmp_path):
        """The house fence — asserted to HOLD, not merely applied."""
        from tests.helpers.ram_guard_fence import apply_fence, assert_fence_applied

        fake_home, auth_names = apply_fence(monkeypatch, tmp_path)
        yield
        assert_fence_applied(fake_home, auth_names)

    @pytest.fixture(autouse=True)
    def _switches_on(self, monkeypatch):
        """Both master switches default ON (absent ⇒ ON in every lane)."""
        monkeypatch.delenv("ENSEMBLE_RAM_GUARD", raising=False)
        monkeypatch.delenv("ENSEMBLE_BASH_ORPHAN_REAPER", raising=False)

    async def test_a_cancel_inside_arm_stops_the_unit_before_the_paper_returns(
        self, monkeypatch
    ):
        guard = _LedgerGuard()
        enforcer = _MintThenAwaitEnforcer(events=guard.events)
        guard.enforcer = enforcer
        set_ram_guard(guard)
        try:
            await _cancel_inside_the_arm(
                bash_module.bash.coroutine(
                    command=["/bin/true"], instance_id="inst-spawn-point"
                ),
                enforcer,
            )
        finally:
            set_ram_guard(None)

        # ── THE INTERCEPTION WAS IN FORCE ──
        assert enforcer.arm_calls > 0
        # The lane mints its OWN tracking id; the unit name derives from it.
        lane_tracking = next(e[1] for e in guard.events if e[0] == "release")
        lane_unit = enforcer.unit_name(lane_tracking)
        assert lane_unit != UNIT, "the lane's id is its own, not the module constant"
        # ── THE ORDER on the ONE stream: stop → release → paper ──
        unit_events = [e for e in guard.events if e[0].startswith("abandon_")]
        assert unit_events == [
            ("abandon_terminate", lane_unit, True),
            ("abandon_release", lane_unit),
        ], guard.events
        ledger = [e for e in guard.events if e[0] == "release_grant"]
        assert len(ledger) == 1, guard.events
        # The id is the ADMISSION's (a minted uuid) — it rides, non-empty,
        # in the ledger shape, and it is the same id the guard recorded.
        assert str(ledger[0][1]).startswith("ram-res-"), ledger
        assert guard.released_grants == [ledger[0][1]]
        # The unit legs PRECEDE the ledger release — never paper first.
        assert guard.events.index(unit_events[-1]) < guard.events.index(ledger[0]), (
            guard.events
        )
        # ── NO STRANDED UNIT ──
        assert enforcer.units_running == set()
        # ── THE LANE's OWN CANCEL ARM NEVER RAN ITS POST-SPAWN BLOCK ──
        # (``proc`` was never bound) — the spawn never registered.
        assert [e for e in guard.events if e[0] == "register"] == []


class TestTheCancelArmIsWiredInTheSource:
    """The SECONDARY, NARROW source-level pin.

    It re-derives ONE fact: inside ``arm_prepared`` the ``CancelledError``
    handler calls ``_abandon_arm`` and re-raises, and the arm-time
    ``except Exception`` (release + re-raise) is still there.  An
    ``IfExp`` / ``if`` reintroduction EVADES this — the behavioural legs
    are the primary proof.
    """

    def test_the_cancel_handler_abandons_the_arm_then_reraises(self):
        source = Path(spawn_module.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        fn = next(
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.AsyncFunctionDef) and n.name == "arm_prepared"
        )
        handlers = [h for t in ast.walk(fn) if isinstance(t, ast.Try) for h in t.handlers]
        cancel = [
            h
            for h in handlers
            if isinstance(h.type, ast.Attribute) and h.type.attr == "CancelledError"
        ]
        assert len(cancel) == 1, "arm_prepared must carry exactly one cancel arm"
        body = cancel[0].body
        calls = [
            n
            for s in body
            for n in ast.walk(s)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        ]
        assert [c.func.id for c in calls] == ["_abandon_arm"], "cleanup precedes the raise"
        assert isinstance(body[-1], ast.Raise), "the cancel must propagate"
        plain = [
            h
            for h in handlers
            if isinstance(h.type, ast.Name) and h.type.id == "Exception"
        ]
        assert len(plain) == 1, "the arm-time except Exception stays"
