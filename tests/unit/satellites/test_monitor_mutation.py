"""MUTATION legs that READ the shipped monitor source.

These legs live in their own module ON PURPOSE: the monitor-pins pack
OVERLAYS ``tests/unit/satellites/test_monitor.py`` with a mutated copy of
``daemon/satellites/monitor.py``. A leg that reads the shipped source and
lives in an overlaid file would lose its anchor under the overlay and the
pack would see a foreign failure. Here the mutated source is loaded through
``importlib`` instead, so the leg is independent of the overlay.

Receipt (counts, tree sha): ``.agents/tester/RESULTS/2026-12-23-satellites-roll-repair-cycle2.md``.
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
