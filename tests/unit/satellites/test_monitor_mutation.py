"""MUTATION legs that READ the shipped monitor source.

These legs live in their own module ON PURPOSE: the monitor-pins pack
OVERLAYS ``tests/unit/satellites/test_monitor.py`` with a mutated copy of
``daemon/satellites/monitor.py``. A leg that reads the shipped source and
lives in an overlaid file would lose its anchor under the overlay and the
pack would see a foreign failure. Here the mutated source is loaded through
``importlib`` instead, so the leg is independent of the overlay.

Receipt (counts, tree sha): ``.agents/tester/RESULTS/2026-12-23-satellites-roll-repair-cycle4.md``.
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import sys
from pathlib import Path

import pytest

from daemon.satellites import manifest as M
from daemon.satellites import monitor as MO
from daemon.satellites import probe as PR
from daemon.satellites import start_unit as SU


class _FakeRepo:
    """Records the monitor's audit rows; reads them back newest-first."""

    def __init__(self) -> None:
        self.rows = []

    def commit(self, row):
        self.rows.append(row)
        return 1

    def list_recent(self, limit=50):
        return list(reversed(self.rows))[:limit]


class _FakeDeps:
    """A permissive deps stub: every attribute read is ``None``."""

    def __getattr__(self, name):
        return None


def _async_alarm(sink):
    async def _alarm(outcome, detail):
        sink.append((outcome, detail))

    return _alarm


def _load_mutant(tmp_path, rel_source, old, new, module_name):
    """Copy a shipped module, mutate it, and load the mutant standalone."""
    src = Path(__file__).resolve().parents[3] / rel_source
    text = src.read_text()
    assert old in text, f"the mutation anchor is gone from {rel_source}: {old!r}"
    mutated = text.replace(old, new, 1)
    target = tmp_path / f"{module_name}.py"
    target.write_text(mutated)
    spec = importlib.util.spec_from_file_location(module_name, target)
    module = importlib.util.module_from_spec(spec)
    # The module MUST be in sys.modules BEFORE it is executed: a dataclass
    # decorator resolves its own annotations through sys.modules[cls.__module__].
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _mutate_source(tmp_path, rel_source, old, new, name):
    """Mutate a shipped file's SOURCE and return the mutated text.

    Used for the files that must NOT be executed (daemon/api.py builds its
    whole application at import time): the property under test is a SOURCE
    property, so the mutant is read, never run.
    """
    src = Path(__file__).resolve().parents[3] / rel_source
    text = src.read_text()
    assert old in text, f"the mutation anchor is gone from {rel_source}: {old!r}"
    mutated = text.replace(old, new, 1)
    assert mutated != text, "the mutation did not apply"
    target = tmp_path / name
    target.write_text(mutated)
    return mutated


def _api_gate_wiring(src: str) -> dict:
    """The PRODUCTION main-up wiring, read from ``daemon/api.py``'s SOURCE.

    The closure is built inside the application's lifespan setup, so it
    cannot be imported or called from a test — the property is asserted at
    the source level (the technique the shell side already uses).
    """
    return {
        "closure_declared": "async def _sat_main_up()" in src,
        "awaited": "return await satellites_main_up(" in src,
        "handed_to_monitor": "main_up_fn=_sat_main_up," in src,
        "not_a_sync_lambda": "main_up_fn=lambda:" not in src,
    }


def test_the_production_main_up_gate_is_awaited_and_wired():
    """B2 (2026-12-23 approver): the PRODUCTION constructor — api.py's
    ``_sat_main_up`` closure — is pinned.

    It is a COROUTINE that AWAITS ``probe.satellites_main_up`` and it is the
    fn handed to the monitor (``main_up_fn=_sat_main_up``). A one-edit
    reversion — the await dropped, or a sync ``lambda: True`` injected —
    restored the C1 defect: guard 1 never fires, the streak never advances,
    the ``main-not-up`` exhaustion is unreachable and the lane stands down in
    SILENCE, with no pin red. This lane shipped that exact shape at
    ``b31737328:1489``; the fix landed at ``d2a0e5aff``.
    """
    src = (Path(__file__).resolve().parents[3] / "daemon/api.py").read_text()
    props = _api_gate_wiring(src)
    assert all(props.values()), props


def test_mutation_b2_the_await_of_the_production_gate_cannot_be_dropped(tmp_path):
    """(B2) MUTATION LEG: the production gate's await dropped ⇒ the pin goes
    RED (the closure would return a coroutine — ``bool(<coroutine>)`` is
    always True — and guard 1 would never fire)."""
    mutated = _mutate_source(
        tmp_path,
        "daemon/api.py",
        "                return await satellites_main_up(",
        "                return satellites_main_up(  # MUTATION: the await is dropped",
        "mutant_api_await.py",
    )
    props = _api_gate_wiring(mutated)
    assert not props["awaited"], props


def test_mutation_b2_the_production_gate_cannot_be_a_sync_lambda(tmp_path):
    """(B2) MUTATION LEG: the injected gate swapped for a sync
    ``lambda: True`` ⇒ the pin goes RED (the monitor would believe the main
    is always up)."""
    mutated = _mutate_source(
        tmp_path,
        "daemon/api.py",
        "                main_up_fn=_sat_main_up,",
        "                main_up_fn=lambda: True,  # MUTATION: a sync always-true gate",
        "mutant_api_lambda.py",
    )
    props = _api_gate_wiring(mutated)
    assert not props["handed_to_monitor"], props
    assert not props["not_a_sync_lambda"], props


def test_mutation_e_the_stand_down_streak_is_load_bearing(tmp_path):
    """(e) MUTATION LEG: a mutant that never exhausts a stand-down streak
    LOSES the fixed behaviour (the behavioural pin in ``test_monitor.py`` goes
    RED against it)."""
    mutant = _load_mutant(
        tmp_path,
        "daemon/satellites/monitor.py",
        "        if self._stand_down_streak < self.stand_down_exhaust_after:\n"
        "            return outcome",
        "        if True:\n"
        "            return outcome",
        "mutant_monitor",
    )
    repo = _FakeRepo()
    alarms: list = []
    mon = mutant.SatelliteReEnsureMonitor(
        manifest=M.fenced_rig_manifest(),
        ensure_fn=lambda: None,
        repo=repo,
        alarm=_async_alarm(alarms),
        logger_=logging.getLogger("pin.satellites.gate.mutant"),
        main_up_fn=lambda: False,
        ensure_in_flight_fn=lambda: False,
        deps=_FakeDeps(),
        enabled=True,
        initial_delay_s=0.0,
        interval_s=0.0,
        base_backoff_s=0.0,
        max_backoff_s=0.0,
        max_attempts=5,
        cooldown_s=600.0,
    )

    async def _drive():
        return [await mon.run_once() for _ in range(6)]

    results = asyncio.run(_drive())
    assert mutant.TICK_EXHAUSTED not in results
    assert not alarms


async def test_mutation_c2_an_unanswerable_read_must_count(tmp_path):
    """(c2) MUTATION LEG: a mutant that does NOT count the unknown read loses
    the (c2) property — the behavioural pin in ``test_monitor.py`` goes RED
    against it (the mutant's attempt counter stays at 0)."""
    source = Path(MO.__file__).read_text()
    # D1 (2026-12-23) moved a cooldown consult between the cycle lookup and
    # the increment; the anchor is the increment + the unknown branch's OWN log
    # line (no other ladder counts with this message).
    anchor = (
        "            cycle.attempts += 1\n"
        "            attempt = cycle.attempts\n"
        '            self._logger.info(\n'
        '                "satellite re-ensure stand-down: the satellite health could not "'
    )
    assert anchor in source, "the M6-lesson anchor is gone from monitor.py"
    target = tmp_path / "mutant_monitor_c2.py"
    target.write_text(
        source.replace(
            anchor,
            "            pass  # MUTATION: the unknown read is not counted\n"
            "            attempt = cycle.attempts\n"
            '            self._logger.info(\n'
            '                "satellite re-ensure stand-down: the satellite health could not "',
            1,
        )
    )
    spec = importlib.util.spec_from_file_location("mutant_monitor_c2", target)
    module = importlib.util.module_from_spec(spec)
    sys.modules["mutant_monitor_c2"] = module
    spec.loader.exec_module(module)

    # the fixture world (the same fakes the behavioural pin uses)
    fixture = _Fixture()
    repo = _FakeRepo()

    async def _query_state_fn(unit_name):
        return fixture.unit_state

    async def _probe_fn(bind_host, bind_port, **kwargs):
        return fixture.probe

    def _occupants_fn(proc_root="/proc", port=0, exclude_pid=None):
        return _occupancy_unreadable()

    mon = module.SatelliteReEnsureMonitor(
        manifest=M.fenced_rig_manifest(),
        ensure_fn=lambda: None,
        repo=repo,
        alarm=_async_alarm([]),
        logger_=logging.getLogger("pin.satellites.gate.mutant.c2"),
        main_up_fn=lambda: True,
        ensure_in_flight_fn=lambda: False,
        deps=_FakeDeps(),
        query_state_fn=_query_state_fn,
        probe_fn=_probe_fn,
        occupants_fn=_occupants_fn,
        enabled=True,
        initial_delay_s=0.0,
        interval_s=0.0,
        base_backoff_s=0.0,
        max_backoff_s=0.0,
        max_attempts=5,
        cooldown_s=600.0,
    )

    await mon.run_once()
    # the FIXED behaviour counts it; the mutant does not
    assert mon.attempt_count() == 0


class _Fixture:
    """The mutable world the (c2) leg reads."""

    def __init__(self) -> None:
        self.unit_state = SU.UnitState(found=True, active_state="active", main_pid=4242)
        self.probe = PR.ProbeResult(
            living=True, status_code=200, body={"status": "ok"}, attempts=1, detail="fake"
        )


def _occupancy_unreadable():
    from daemon.satellites import port_ops as PO

    return PO.OccupancyResult(
        "unreadable", frozenset(), (), False, "fake unreadable"
    )


def test_mutation_await_collapse_the_main_up_await_must_be_awaited(tmp_path):
    """(await-collapse) MUTATION LEG — the WRAPPER's await collapsed.

    ``monitor.py``'s main-up wrapper is
    ``bool(await _maybe_await(self._main_up_fn()))``. Collapsing the await
    (``bool(self._main_up_fn())``) makes ``bool(<coroutine>)`` ALWAYS True: the
    lane believes the main is up on EVERY tick, guard 1 never fires, the
    stand-down streak never advances and the "main-not-up" exhaustion is
    UNREACHABLE — the lane stands down forever and never exhausts (the
    production defect the tester proved ad hoc).

    No committed mutant covered this class, and the existing pins could not:
    they override ``_main_up`` ABOVE the wrapper, so they never exercise the
    await. This leg injects an ASYNC ``main_up_fn`` returning False THROUGH the
    wrapper and asserts BOTH sides — the shipped wrapper awaits the gate (stand
    down + the streak + the main-not-up exhaustion) and the collapsed one loses
    that exhaustion entirely.
    """
    mutant = _load_mutant(
        tmp_path,
        "daemon/satellites/monitor.py",
        "            return bool(await _maybe_await(self._main_up_fn()))",
        "            return bool(self._main_up_fn())  # MUTATION: the await is collapsed",
        "mutant_monitor_await",
    )

    async def _async_main_up_false():
        return False

    async def _drive(module):
        repo = _FakeRepo()
        alarms: list = []
        mon = module.SatelliteReEnsureMonitor(
            manifest=M.fenced_rig_manifest(),
            ensure_fn=lambda: None,
            repo=repo,
            alarm=_async_alarm(alarms),
            logger_=logging.getLogger("pin.satellites.gate.mutant.await"),
            main_up_fn=_async_main_up_false,
            ensure_in_flight_fn=lambda: False,
            deps=_FakeDeps(),
            enabled=True,
            initial_delay_s=0.0,
            interval_s=0.0,
            base_backoff_s=0.0,
            max_backoff_s=0.0,
            max_attempts=5,
            cooldown_s=600.0,
        )
        results = [await mon.run_once() for _ in range(7)]
        return results, alarms

    shipped_results, shipped_alarms = asyncio.run(_drive(MO))
    _mutant_results, mutant_alarms = asyncio.run(_drive(mutant))

    # The SHIPPED wrapper awaits the async gate: the lane stands down and the
    # streak exhausts LOUDLY, naming the main-not-up reason.
    assert shipped_results[0] == MO.TICK_STAND_DOWN, shipped_results
    assert MO.TICK_EXHAUSTED in shipped_results, shipped_results
    assert any(
        "main-not-up" in str(detail) for _outcome, detail in shipped_alarms
    ), shipped_alarms

    # The COLLAPSED await: bool(<coroutine>) is always True ⇒ guard 1 never
    # fires ⇒ the "main-not-up" stand-down and its exhaustion are UNREACHABLE.
    assert not any(
        "main-not-up" in str(detail) for _outcome, detail in mutant_alarms
    ), mutant_alarms
