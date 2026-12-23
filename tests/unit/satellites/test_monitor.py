"""DD9/G8 — the default-ON satellites re-ensure monitor unit pins.

Fakes only: no systemd, no ``/proc`` read, no DB, no socket, no sleep. The
time is injected (``sleep_fn`` / ``clock`` / ``now_fn``), so every pin drives
the monitor deterministically.

Pins (the commission's list):

* P-a — a DROPPED satellite: exactly ``max_attempts`` ``reensure:attempt``
  rows with the bounded delays, then ONE ``reensure:exhausted`` + alarm; no
  attempt during the cooldown; a FRESH cycle after it.
* P-b — a HEALTHY satellite over many ticks: zero ensure calls, zero attempt
  rows, counters reset.
* P-c — a 503-serving old satellite is NOT healthy ⇒ the monitor acts.
* P-d — stand-down: the boot ensure is in flight / the main is not up / a
  mid-roll row is young ⇒ no action.
* P-e — recovery: the ensure answers ``started:ok`` on attempt 2 ⇒
  ``reensure:recovered``, counters reset, the next ticks are idle.
* P-f — the kill switch: ``start()`` creates NO task and NO audit row.
* P-g — loop resilience: a raising ensure is logged ERROR, the loop
  continues and the next tick acts.
* P-h — a ``refused-version-unestablishable`` newest row (the S1 shape: the
  old satellite is still active but 503) ⇒ the monitor acts.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, List

from daemon.repositories.satellites.models import (
    OUTCOME_KILL_PENDING,
    OUTCOME_KILLED,
    OUTCOME_REENSURE_ATTEMPT,
    OUTCOME_REENSURE_EXHAUSTED,
    OUTCOME_REENSURE_RECOVERED,
    OUTCOME_SKIPPED_GATE,
    SatelliteAuditEvent,
)
from daemon.satellites import manifest as M
from daemon.satellites import monitor as MO
from daemon.satellites import port_ops as PO
from daemon.satellites import probe as PR
from daemon.satellites import start_unit as SU
from daemon.satellites.ensure import EnsureResult

TOKEN = M.FENCED_DEPLOYMENT_NAME  # "dev-fenced-rig"
PORT = M.FENCED_BIND_PORT  # 19872
DEPLOYMENT = M.fenced_rig_manifest().name  # "views" — the SATELLITE name (the audit rows' deployment_name)
DEPLOYMENT_ROW = M.fenced_rig_manifest().deployments[TOKEN].name  # "dev-fenced-rig" — the armed deployment row


# ── fakes ───────────────────────────────────────────────────────────────────


class FakeRepo:
    """Records the monitor's audit rows; reads them back newest-first."""

    def __init__(self) -> None:
        self.rows: List[SatelliteAuditEvent] = []

    def commit(self, row: SatelliteAuditEvent) -> int:
        self.rows.append(row)
        return 1

    def list_recent(self, limit: int = 50):
        return list(reversed(self.rows))[:limit]

    def outcomes(self) -> List[str]:
        return [row.outcome for row in self.rows]

    def count(self, outcome: str) -> int:
        return sum(1 for row in self.rows if row.outcome == outcome)

    def only(self, outcome: str) -> SatelliteAuditEvent:
        matches = [row for row in self.rows if row.outcome == outcome]
        assert len(matches) == 1, f"expected one {outcome!r}, got {self.outcomes()}"
        return matches[0]


class Clock:
    """A monotonic clock the pins advance by hand."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += float(seconds)


class Fixture:
    """The mutable world the monitor reads."""

    def __init__(self) -> None:
        self.unit_state: Any = SU.UnitState(found=False)
        self.probe: Any = PR.ProbeResult(
            living=True, status_code=200, body={"status": "ok"}, attempts=1, detail="fake"
        )
        self.occupancy_ok = True
        self.occupancy_unreadable = False
        self.main_up = True
        self.ensure_in_flight = False
        self.ensure_outcomes: List[str] = ["start-failed:unit-busy"]
        self.ensure_raises = False
        self.ensure_calls = 0
        self.sleeps: List[float] = []
        self.alarms: List[tuple] = []


def _occupancy(holders: bool = True):
    holder = PO.OccupantSnapshot(
        pid=4242,
        starttime=1234,
        exe="/r/releases/v-new/ensemble-prod",
        cwd="/r",
        inode="999",
        attribution_raw="/r",
        attribution_root_normalised="/r",
        cgroup_leaf="x",
        cmdline_sha256="0" * 64,
        argv0="ensemble-prod",
    )
    return PO.OccupancyResult(
        tables_state="ok" if holders else "ok",
        inodes=frozenset({holder.inode}),
        holders=(holder,) if holders else (),
        holders_unresolvable=False,
        detail="fake",
    )


def _row(
    outcome: str,
    *,
    env: str = TOKEN,
    deployment: str = DEPLOYMENT,
    age_s: float = 0.0,
) -> SatelliteAuditEvent:
    """One audit row (the monitor reads the newest one per env/deployment)."""
    stamp = datetime.now(timezone.utc) - timedelta(seconds=age_s)
    return SatelliteAuditEvent(
        verb="ensure",
        outcome=outcome,
        deployment_name=deployment,
        env_name=env,
        declared_port=PORT,
        ts=stamp.isoformat(),
        created_at=stamp.isoformat(),
    )


async def _inline_to_thread(fn, *args, **kwargs):
    return fn(*args, **kwargs)


def _build(
    fixture: Fixture,
    repo: FakeRepo,
    clock: Clock,
    *,
    enabled: bool = True,
    max_attempts: int = 5,
    cooldown_s: float = 600.0,
    base_backoff_s: float = 2.0,
    max_backoff_s: float = 120.0,
    interval_s: float = 30.0,
    initial_delay_s: float = 45.0,
    now_fn=None,
    ensure_fn=None,
    alarm=None,
    cls=None,
):
    """Build the monitor over the fixture (every seam is a fake)."""

    async def query_state_fn(unit_name: str):
        return fixture.unit_state

    async def probe_fn(bind_host, bind_port, **kwargs):
        return fixture.probe

    def occupants_fn(proc_root="/proc", port=0, exclude_pid=None):
        if fixture.occupancy_unreadable:
            return PO.OccupancyResult(
                "unreadable", frozenset(), (), False, "fake unreadable"
            )
        return _occupancy(fixture.occupancy_ok)

    async def ensure_fn_default():
        fixture.ensure_calls += 1
        if fixture.ensure_raises:
            raise RuntimeError("fake ensure explosion")
        outcome = (
            fixture.ensure_outcomes.pop(0)
            if fixture.ensure_outcomes
            else "start-failed:unit-busy"
        )
        return EnsureResult(outcome=outcome, detail={"fake": True})

    async def default_alarm(outcome: str, detail=None):
        # The PRODUCTION alarm shape (`make_default_alarm`): ONE detail dict,
        # NOT unpacked kwargs. A kwargs-style call from the monitor would
        # raise TypeError here — the same drift the production wiring had.
        fixture.alarms.append((outcome, detail if detail is not None else {}))

    async def sleep_fn(delay: float):
        fixture.sleeps.append(float(delay))

    monitor = (cls or MO.SatelliteReEnsureMonitor)(
        manifest=M.fenced_rig_manifest(),
        ensure_fn=ensure_fn if ensure_fn is not None else ensure_fn_default,
        repo=repo,
        alarm=alarm if alarm is not None else default_alarm,
        main_up_fn=lambda: fixture.main_up,
        ensure_in_flight_fn=lambda: fixture.ensure_in_flight,
        env_name=TOKEN,
        query_state_fn=query_state_fn,
        probe_fn=probe_fn,
        occupants_fn=occupants_fn,
        enabled=enabled,
        initial_delay_s=initial_delay_s,
        interval_s=interval_s,
        base_backoff_s=base_backoff_s,
        max_backoff_s=max_backoff_s,
        max_attempts=max_attempts,
        cooldown_s=cooldown_s,
        sleep_fn=sleep_fn,
        clock=clock,
        now_fn=now_fn if now_fn is not None else (lambda: datetime.now(timezone.utc)),
        to_thread=_inline_to_thread,
        exclude_pid=1,
    )
    return monitor


def _world(**kwargs):
    """A fresh (fixture, repo, clock, monitor) tuple."""
    fixture = Fixture()
    repo = FakeRepo()
    clock = Clock()
    monitor = _build(fixture, repo, clock, **kwargs)
    return fixture, repo, clock, monitor


# ── P-a: the dropped satellite ──────────────────────────────────────────────


async def test_p_a_dropped_satellite_bounded_attempts_then_loud_terminal():
    fixture, repo, clock, monitor = _world()

    for _ in range(5):
        await monitor.run_once()

    # EXACTLY max_attempts attempt rows with the bounded delays.
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 5
    assert fixture.sleeps == [2.0, 4.0, 8.0, 16.0, 32.0]
    assert fixture.ensure_calls == 5
    # ONE loud terminal + the alarm.
    assert repo.count(OUTCOME_REENSURE_EXHAUSTED) == 1
    assert len(fixture.alarms) == 1
    assert fixture.alarms[0][0] == OUTCOME_REENSURE_EXHAUSTED
    # No recovery row.
    assert repo.count(OUTCOME_REENSURE_RECOVERED) == 0
    # The attempt rows name the trigger + the bounded attempt number.
    first = repo.only(OUTCOME_REENSURE_ATTEMPT) if False else repo.rows[0]
    detail = json.loads(first.detail)
    assert detail["trigger"] == MO.TRIGGER_UNIT_INACTIVE
    assert detail["attempt"] == 1
    assert detail["max_attempts"] == 5
    assert detail["delay_s"] == 2.0
    assert detail["env"] == TOKEN

    # NO attempt during the cooldown.
    assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 5
    assert fixture.ensure_calls == 5
    assert monitor.cooldown_remaining_s() > 0

    # A FRESH cycle after the cooldown (the schedule restarts).
    clock.advance(601.0)
    assert await monitor.run_once() == MO.TICK_TRIGGERED
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 6
    assert fixture.sleeps[-1] == 2.0
    assert monitor.attempt_count() == 1


# ── the 2026-12-22 roll-repair lane: the stand-down streak ──────────────────


async def test_roll_repair_interleaved_healthy_ticks_still_exhaust():
    """(e) MF-5(b): a HEALTHY tick ALSO returns ``TICK_STAND_DOWN`` and
    deliberately does NOT reset the stand-down counter.

    The counter means "not-up ticks since the last ACT", not "consecutive
    not-up ticks": a literal reset would make the lane silent again on the
    live incident shape — a readiness composite flapping ready/degraded for
    hours ALTERNATES healthy and not-up ticks, and a per-healthy reset would
    never reach the cap. The pin makes the semantic explicit (and the alarm
    names the MAIN, not a satellite fault).
    """
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=True, active_state="active", main_pid=4242)
    fixture.probe = PR.ProbeResult(
        living=True, status_code=200, body={"status": "ok"}, attempts=1, detail="fake"
    )
    fixture.occupancy_ok = True
    fixture.main_up = False

    results = []
    for index in range(6):
        # a HEALTHY tick in the middle of the not-up run (the composite
        # flapping ready/degraded for hours): main_up is TRUE only at index 2
        fixture.main_up = index == 2
        results.append(await monitor.run_once())

    assert MO.TICK_EXHAUSTED in results
    assert len(fixture.alarms) == 1, fixture.alarms
    assert fixture.alarms[0][0] == OUTCOME_REENSURE_EXHAUSTED
    assert "main-not-up" in str(fixture.alarms[0][1]), fixture.alarms[0][1]


async def test_roll_repair_an_unanswerable_occupancy_read_counts_as_an_attempt():
    """(c2): an occupancy read that CANNOT be answered counts as an attempt —
    it does not stand down silently (no row, no attempt, no alarm). The pin
    asserts the counter moved AND that nothing was acted on: the read was
    unknown, so the monitor never guesses."""
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=True, active_state="active", main_pid=4242)
    fixture.probe = PR.ProbeResult(
        living=True, status_code=200, body={"status": "ok"}, attempts=1, detail="fake"
    )
    fixture.occupancy_unreadable = True

    await monitor.run_once()
    assert monitor.attempt_count() == 1
    assert fixture.ensure_calls == 0


async def test_roll_repair_c2_mutation_an_unanswerable_read_must_count(tmp_path):
    """N-k MUTATION LEG: a mutant that does NOT count the unknown read loses
    the (c2) property — the behavioural pin above goes RED against it (the
    mutant's attempt counter stays at 0)."""
    import importlib.util
    import sys
    from pathlib import Path

    source = Path(MO.__file__).read_text()
    anchor = "            cycle = self._cycle(key)\n            cycle.attempts += 1"
    assert anchor in source, "the M6-lesson anchor is gone from monitor.py"
    target = tmp_path / "mutant_monitor_c2.py"
    target.write_text(
        source.replace(
            anchor,
            "            cycle = self._cycle(key)\n"
            "            pass  # MUTATION: the unknown read is not counted",
            1,
        )
    )
    spec = importlib.util.spec_from_file_location("mutant_monitor_c2", target)
    module = importlib.util.module_from_spec(spec)
    sys.modules["mutant_monitor_c2"] = module
    spec.loader.exec_module(module)

    fixture, repo, clock, monitor = _world(cls=module.SatelliteReEnsureMonitor)
    fixture.unit_state = SU.UnitState(found=True, active_state="active", main_pid=4242)
    fixture.probe = PR.ProbeResult(
        living=True, status_code=200, body={"status": "ok"}, attempts=1, detail="fake"
    )
    fixture.occupancy_unreadable = True

    await monitor.run_once()
    # the FIXED behaviour counts it; the mutant does not
    assert monitor.attempt_count() == 0


# ── P-b: the healthy satellite is never re-ensured ──────────────────────────


async def test_p_b_healthy_satellite_is_never_re_ensured():
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=True, active_state="active", main_pid=4242)
    fixture.probe = PR.ProbeResult(
        living=True, status_code=200, body={"status": "ok"}, attempts=1, detail="fake"
    )
    fixture.occupancy_ok = True

    for _ in range(10):
        assert await monitor.run_once() == MO.TICK_STAND_DOWN

    assert fixture.ensure_calls == 0
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 0
    assert repo.rows == []
    assert monitor.attempt_count() == 0
    assert monitor.cooldown_remaining_s() == 0


async def test_p_b_healthy_tick_resets_a_burnt_counter():
    fixture, repo, clock, monitor = _world()
    # Burn one attempt (the satellite is down) ...
    await monitor.run_once()
    assert monitor.attempt_count() == 1
    # ... then the satellite comes back: the healthy tick resets the counter.
    fixture.unit_state = SU.UnitState(found=True, active_state="active", main_pid=4242)
    await monitor.run_once()
    assert monitor.attempt_count() == 0
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 1


# ── P-c: a 503-stale satellite is NOT healthy ⇒ the monitor acts ────────────


async def test_p_c_503_serving_satellite_is_not_healthy_and_acts():
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=True, active_state="active", main_pid=4242)
    fixture.probe = PR.ProbeResult(
        living=True, status_code=503, body={"status": "stale-version"}, attempts=1, detail="fake"
    )

    assert await monitor.run_once() == MO.TICK_TRIGGERED
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 1
    assert fixture.ensure_calls == 1
    detail = json.loads(repo.rows[-1].detail)
    assert detail["trigger"] == MO.TRIGGER_UNIT_NOT_SERVING


# ── P-d: the stand-down guards ──────────────────────────────────────────────


async def test_p_d_stand_down_ensure_in_flight():
    fixture, repo, clock, monitor = _world()
    fixture.ensure_in_flight = True
    assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert fixture.ensure_calls == 0
    assert repo.rows == []


async def test_p_d_stand_down_main_not_up():
    fixture, repo, clock, monitor = _world()
    fixture.main_up = False
    assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert fixture.ensure_calls == 0
    assert repo.rows == []


async def test_p_d_stand_down_mid_roll_window():
    fixture, repo, clock, monitor = _world()
    # A YOUNG mid-roll row (the roll is in flight) ⇒ never act.
    for outcome in ("kill-pending", "killed", "start-pending"):
        repo.rows.append(_row(outcome, age_s=5.0))
        assert await monitor.run_once() == MO.TICK_STAND_DOWN
        assert fixture.ensure_calls == 0
        assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 0
        repo.rows.clear()


async def test_p_d_old_mid_roll_row_does_not_stand_down():
    fixture, repo, clock, monitor = _world()
    # An OLD mid-roll row (past 3 x post_start_wait_s) ⇒ the monitor acts.
    repo.rows.append(_row("kill-pending", age_s=1000.0))
    assert await monitor.run_once() == MO.TICK_TRIGGERED
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 1


# ── P-e: the recovery ───────────────────────────────────────────────────────


async def test_p_e_recovery_resets_and_goes_idle():
    fixture, repo, clock, monitor = _world()
    fixture.ensure_outcomes = ["start-failed:unit-busy", "started:ok"]

    assert await monitor.run_once() == MO.TICK_TRIGGERED
    assert await monitor.run_once() == MO.TICK_RECOVERED
    assert repo.count(OUTCOME_REENSURE_RECOVERED) == 1
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 2
    assert monitor.attempt_count() == 0
    detail = json.loads(repo.only(OUTCOME_REENSURE_RECOVERED).detail)
    assert detail["ensure_outcome"] == "started:ok"
    assert detail["attempt"] == 2

    # The satellite is serving again ⇒ the next ticks are idle.
    fixture.unit_state = SU.UnitState(found=True, active_state="active", main_pid=4242)
    for _ in range(3):
        assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 2


# ── P-f: the kill switch ────────────────────────────────────────────────────


async def test_p_f_kill_switch_off_never_starts_and_never_audits(caplog):
    fixture, repo, clock, monitor = _world(enabled=False)
    with caplog.at_level(logging.INFO, logger="daemon.satellites"):
        task = monitor.start()
    assert task is None
    assert repo.rows == []
    assert await monitor.run_once() == MO.TICK_DISABLED
    assert repo.rows == []
    assert fixture.ensure_calls == 0
    # ONE INFO log (the "the loop never starts" note).
    infos = [
        record
        for record in caplog.records
        if record.levelno == logging.INFO and "re-ensure monitor disabled" in record.getMessage()
    ]
    assert len(infos) == 1


# ── P-g: the loop survives a raising ensure ────────────────────────────────


async def test_p_g_raising_ensure_is_logged_and_the_loop_continues(caplog):
    fixture, repo, clock, monitor = _world()
    fixture.ensure_raises = True

    with caplog.at_level(logging.ERROR, logger="daemon.satellites"):
        assert await monitor.run_once() == MO.TICK_TRIGGERED
    errors = [
        record
        for record in caplog.records
        if record.levelno == logging.ERROR and "the ensure raised" in record.getMessage()
    ]
    assert errors, "the raising ensure must be logged ERROR"
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 1

    # The next tick acts again (the loop continues).
    fixture.ensure_raises = False
    assert await monitor.run_once() == MO.TICK_TRIGGERED
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 2
    assert fixture.ensure_calls == 2


# ── P-h: the S1 shape (the old satellite is active but 503) ─────────────────


async def test_p_h_refused_version_unestablishable_row_acts():
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=True, active_state="active", main_pid=4242)
    fixture.probe = PR.ProbeResult(
        living=True, status_code=503, body={"status": "stale-version"}, attempts=1, detail="fake"
    )
    repo.rows.append(_row("refused-version-unestablishable"))

    assert await monitor.run_once() == MO.TICK_TRIGGERED
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 1
    detail = json.loads(repo.rows[-1].detail)
    assert detail["trigger"] == MO.TRIGGER_UNVERIFIED_TERMINAL


# ── the loop shape ──────────────────────────────────────────────────────────


async def test_loop_runs_the_initial_delay_then_ticks(caplog):
    fixture, repo, clock, monitor = _world()
    # A healthy satellite ⇒ the tick never acts (no backoff sleep).
    fixture.unit_state = SU.UnitState(found=True, active_state="active", main_pid=4242)
    sleeps_seen: List[float] = []

    async def sleep_fn(delay: float):
        sleeps_seen.append(float(delay))
        if len(sleeps_seen) >= 3:
            raise asyncio.CancelledError()

    monitor._sleep_fn = sleep_fn
    with caplog.at_level(logging.INFO, logger="daemon.satellites"):
        task = asyncio.create_task(monitor.run())
        try:
            await asyncio.wait_for(task, timeout=5.0)
        except asyncio.CancelledError:
            pass
    # The initial delay (45s) then the interval (30s) between the ticks.
    assert sleeps_seen[0] == 45.0
    assert sleeps_seen[1] == 30.0


async def test_stop_is_idempotent():
    fixture, repo, clock, monitor = _world()
    task = monitor.start()
    assert task is not None
    await monitor.stop()
    await monitor.stop()
    assert task.done()


# ── the PRODUCTION alarm wiring (the smoke pin) ────────────────────────────


async def test_p_i_production_alarm_shape_lands_one_anomaly_report():
    """The PRODUCTION alarm closure (``make_default_alarm``) really lands.

    The monitor's alarm leg is the house closure api.py wires
    (``make_default_alarm(anomaly_service)``) — its signature is
    ``alarm(outcome, detail_dict)``, ONE dict. A kwargs-style call raises
    TypeError, the monitor's except swallows it and the nest-anomaly record
    NEVER lands — the loud terminal would be silent. This pin drives the
    exhausted path with the REAL closure over a fake anomaly service and
    asserts exactly ONE report (M7 — the alarm call dropped — turns it RED).
    """
    from daemon.satellites.ensure import make_default_alarm

    reports: List[dict] = []

    class _FakeAnomalyService:
        async def accept_report(self, **kwargs):
            reports.append(kwargs)

    fixture = Fixture()
    repo = FakeRepo()
    clock = Clock()
    monitor = _build(
        fixture,
        repo,
        clock,
        alarm=make_default_alarm(_FakeAnomalyService()),
    )

    for _ in range(5):
        await monitor.run_once()

    assert repo.count(OUTCOME_REENSURE_EXHAUSTED) == 1
    assert len(reports) == 1, "the loud terminal must land exactly one anomaly report"
    report = reports[0]
    assert report["category"] == "satellite-ensure"
    assert report["severity"] == "major"
    assert OUTCOME_REENSURE_EXHAUSTED in report["description"]
    # The env/deployment detail rides the report (the operator reads it).
    assert f"env={TOKEN}" in report["description"]
    assert f"deployment={DEPLOYMENT_ROW}" in report["description"]


# ── the newest-row attribution rule ─────────────────────────────────────────


async def test_p_j_newest_row_must_be_attributable_to_this_deployment():
    """A NULL-identity row never shadows the newest attributable row."""
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=True, active_state="active", main_pid=4242)
    fixture.probe = PR.ProbeResult(
        living=True, status_code=503, body={"status": "stale-version"}, attempts=1, detail="fake"
    )

    # The unattributable row is the NEWEST one (appended last) and it is NOT
    # a non-verified terminal; the attributable row below it IS.
    repo.rows.append(_row("left-alone", env=None, deployment=None))
    repo.rows.append(_row("start-failed:unit-busy"))

    assert await monitor.run_once() == MO.TICK_TRIGGERED
    detail = json.loads(repo.rows[-1].detail)
    assert detail["trigger"] == MO.TRIGGER_UNVERIFIED_TERMINAL


async def test_p_j_unattributable_row_alone_is_ignored():
    """With ONLY a NULL-identity row there is no attributable terminal."""
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=True, active_state="active", main_pid=4242)
    fixture.probe = PR.ProbeResult(
        living=True, status_code=503, body={"status": "stale-version"}, attempts=1, detail="fake"
    )
    repo.rows.append(_row("start-refused:unit-fragment-exists", env=None, deployment=None))

    assert await monitor.run_once() == MO.TICK_TRIGGERED
    detail = json.loads(repo.rows[-1].detail)
    # The unattributable row is skipped ⇒ no non-verified terminal ⇒ the
    # trigger is the plain "the unit does not serve" shape.
    assert detail["trigger"] == MO.TRIGGER_UNIT_NOT_SERVING


# ── the real-ensure leg (the monitor drives the UNCHANGED entry point) ─────


async def test_monitor_drives_the_real_satellite_ensure():
    """The monitor's ensure call is the REAL ``satellite_ensure`` (unchanged).

    This is the in-process end-to-end shape: the monitor sees a DROPPED
    satellite, acts, awaits the real ensure (which starts the satellite and
    verifies the replacement), and audits the recovery. No systemd, no port —
    the ensure's own seams are injected (the house unit-test pattern).
    """
    from tests.unit.satellites.test_ensure import (
        RecordingRepo,
        Recorder,
        make_deps,
        run_ensure,
    )

    repo = RecordingRepo()
    rec = Recorder()
    deps = make_deps(rec, living_flags=(False, True))

    fixture = Fixture()
    fixture.unit_state = SU.UnitState(found=False)  # the satellite is DOWN
    clock = Clock()

    async def real_ensure():
        fixture.ensure_calls += 1
        return await run_ensure(repo, rec, deps=deps)

    monitor = _build(fixture, repo, clock, ensure_fn=real_ensure)

    assert await monitor.run_once() == MO.TICK_RECOVERED
    outcomes = repo.outcomes()
    assert outcomes.count(OUTCOME_REENSURE_ATTEMPT) == 1
    assert outcomes.count(OUTCOME_REENSURE_RECOVERED) == 1
    assert "started:ok" in outcomes, outcomes
    detail = json.loads(repo.only(OUTCOME_REENSURE_RECOVERED).detail)
    assert detail["ensure_outcome"] == "started:ok"
    assert monitor.attempt_count() == 0


# ── the vocabulary pins ─────────────────────────────────────────────────────


def test_non_verified_terminal_classification():
    from daemon.satellites.monitor import _is_non_verified_terminal

    for outcome in (
        "started:lost-race",
        "start-failed:unit-busy",
        "start-refused:unit-fragment-exists",
        "refused-version-unestablishable",
        "refused-occupant",
        "ensure:exception",
        "ensure:interrupted",
        "started:unhealthy-after-bound",
    ):
        assert _is_non_verified_terminal(outcome) is True, outcome
    for outcome in ("started:ok", "left-alone", "kill-pending", "killed", "start-pending", None):
        assert _is_non_verified_terminal(outcome) is False, outcome


# ── C3a / X2: deterministic refusals stand down — BY REASON, never by prefix ─


async def test_c3a_skipped_gate_with_a_deterministic_reason_stands_down():
    """A ``skipped-gate`` row whose REASON is deterministic ⇒ STAND-DOWN.

    X2: the classification reads the row's detail — a reason-less
    ``skipped-gate`` is NOT deterministic any more (see
    ``test_x2_unknown_reason_acts``).
    """
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=False)
    repo.rows.append(
        _row_detail("skipped-gate", {"reason": "platform-unsupported"})
    )
    assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 0
    assert fixture.ensure_calls == 0


async def test_c3a_refused_predicate_stands_down():
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=False)
    repo.rows.append(_row("refused-predicate:legacy-views-unit-present"))
    assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 0
    assert fixture.ensure_calls == 0


async def test_c3a_not_armed_gate_shape_stands_down():
    """The gate's NOT-ARMED shape (a reasons LIST) ⇒ STAND-DOWN."""
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=False)
    repo.rows.append(
        _row_detail("skipped-gate", {"reasons": ["role-public-surface"]})
    )
    assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 0
    assert fixture.ensure_calls == 0


# ── C3b: ensure switch off never starts ─────────────────────────────────────


def test_c3b_ensure_switch_off_never_starts(caplog):
    import os

    os.environ["ENSEMBLE_SATELLITES_ENSURE"] = "0"
    try:
        fixture, repo, clock, monitor = _world()
        with caplog.at_level(logging.INFO, logger="daemon.satellites"):
            task = monitor.start()
        assert task is None
        assert repo.rows == []
    finally:
        os.environ.pop("ENSEMBLE_SATELLITES_ENSURE", None)


# ── W1: the error shape stands down ─────────────────────────────────────────


async def test_w1_unit_state_error_stands_down():
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=False, error="rc=1 failed")
    assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert fixture.ensure_calls == 0
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 0




# ── W3: sleeps wrapped in try (monitor survives a raising sleep) ─────────────


async def test_w3_raising_initial_sleep_is_caught(caplog):
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=True, active_state="active", main_pid=4242)
    fixture.probe = PR.ProbeResult(
        living=True, status_code=200, body={"status": "ok"}, attempts=1, detail="fake"
    )
    calls = {"n": 0}

    async def sleep_fn(delay):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")
        raise asyncio.CancelledError()

    monitor._sleep_fn = sleep_fn
    with caplog.at_level(logging.ERROR, logger="daemon.satellites"):
        try:
            await monitor.run()
        except asyncio.CancelledError:
            pass
    assert any("initial sleep raised" in r.getMessage() for r in caplog.records)


# ── W7: an OPEN roll keeps the stand-down regardless of age ────────────────


def _row_detail(outcome: str, detail: dict, *, age_s: float = 0.0) -> SatelliteAuditEvent:
    stamp = datetime.now(timezone.utc) - timedelta(seconds=age_s)
    return SatelliteAuditEvent(
        verb="ensure",
        outcome=outcome,
        deployment_name=DEPLOYMENT,
        env_name=TOKEN,
        declared_port=PORT,
        ts=stamp.isoformat(),
        created_at=stamp.isoformat(),
        detail=json.dumps(detail),
    )


async def test_w7_open_roll_linkage_stands_down_past_the_age_window():
    fixture, repo, clock, monitor = _world()
    # An OLD start-pending (past 3x post_start_wait_s) that still carries an
    # OPEN generation: no terminal row of that generation landed after it.
    repo.rows.append(_row_detail("start-pending", {"roll_generation": "gen-7"}, age_s=1000.0))
    assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert fixture.ensure_calls == 0


async def test_w7_closed_roll_does_not_stand_down():
    fixture, repo, clock, monitor = _world()
    # The same generation reached a terminal (a NEWER row) ⇒ the roll is over.
    repo.rows.append(_row_detail("start-pending", {"roll_generation": "gen-7"}, age_s=1000.0))
    repo.rows.append(_row_detail("started:ok", {"roll_generation": "gen-7"}, age_s=990.0))
    assert await monitor.run_once() == MO.TICK_TRIGGERED


async def test_w7_kill_pending_own_id_linkage_stands_down_regardless_of_age():
    """W7 residual: a kill-pending row whose detail carries its OWN id as
    ``roll_generation`` (the ensure's stamp) keeps the roll OPEN past the age
    window. Real row shape: the row id IS the generation of the later
    start-pending/terminal rows."""
    fixture, repo, clock, monitor = _world()
    kill = _row_detail("kill-pending", {"roll_generation": "kp-1"}, age_s=1000.0)
    kill.id = "kp-1"  # the row's own id == its detail linkage
    repo.rows.append(kill)
    assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert fixture.ensure_calls == 0
    # ... and the same row CLOSES once a NEWER terminal of that generation lands.
    repo.rows.append(_row_detail("started:ok", {"roll_generation": "kp-1"}, age_s=990.0))
    assert await monitor.run_once() == MO.TICK_TRIGGERED


# ── the nit: a FAILED reensure:* audit row alarms ──────────────────────────


async def test_nit_failed_reensure_attempt_row_fires_alarm():
    fixture, repo, clock, monitor = _world()

    class _FailingRepo(FakeRepo):
        def commit(self, row):
            raise RuntimeError("audit write exploded")

    monitor._sink._audit = _FailingRepo()
    monitor._repo = monitor._sink._audit
    assert await monitor.run_once() == MO.TICK_TRIGGERED
    alarm_outcomes = [outcome for outcome, _detail in fixture.alarms]
    assert OUTCOME_REENSURE_ATTEMPT in alarm_outcomes


# ── W3: the monitor done-callback (api.py registers it) ────────────────────


async def test_w3_monitor_done_callback_logs_and_alarms_on_crash(caplog):
    alarms: List[tuple] = []

    async def alarm_fn(outcome, detail):
        alarms.append((outcome, detail))

    async def boom():
        raise RuntimeError("monitor crashed")

    task = asyncio.create_task(boom())
    try:
        await task
    except RuntimeError:
        pass
    with caplog.at_level(logging.ERROR, logger="daemon.satellites"):
        MO.monitor_task_done_callback(task, alarm_fn=alarm_fn)
        await asyncio.sleep(0)
    assert any("re-ensure monitor task RAISED" in r.getMessage() for r in caplog.records)
    assert len(alarms) == 1


async def test_w3_monitor_done_callback_silent_on_cancel(caplog):
    alarms: List[tuple] = []

    async def alarm_fn(outcome, detail):
        alarms.append((outcome, detail))

    async def forever():
        await asyncio.sleep(3600)

    task = asyncio.create_task(forever())
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    with caplog.at_level(logging.ERROR, logger="daemon.satellites"):
        MO.monitor_task_done_callback(task, alarm_fn=alarm_fn)
    assert alarms == []
    assert not [r for r in caplog.records if r.levelno == logging.ERROR]


# ── X2: the refusal classification is REASON-based (never the outcome prefix) ─
#
# The prefix-based classification called EVERY `skipped-gate` and EVERY
# `refused-predicate:*` deterministic ⇒ after such a row the monitor stood
# down until the next boot ensure wrote a newer row — while the satellite
# could be DOWN (loud but blind). M23 reverts the classification to the
# prefix and turns the (a)/(b) pins RED.


async def test_x2_gate_error_skipped_gate_row_acts():
    """X2(a): a ``gate-error`` is TRANSIENT ⇒ the tick ACTS."""
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=False)
    repo.rows.append(_row_detail("skipped-gate", {"reason": "gate-error"}))

    assert await monitor.run_once() == MO.TICK_TRIGGERED
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 1
    assert fixture.ensure_calls == 1


async def test_x2_occupant_tables_unreadable_predicate_acts():
    """X2(b): ``refused-predicate:occupant-tables-unreadable`` ⇒ ACTS."""
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=False)
    repo.rows.append(_row("refused-predicate:occupant-tables-unreadable"))

    assert await monitor.run_once() == MO.TICK_TRIGGERED
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 1
    assert fixture.ensure_calls == 1


async def test_x2_occupant_unresolvable_predicate_acts():
    """X2(b'): ``refused-predicate:occupant-unresolvable`` ⇒ ACTS."""
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=False)
    repo.rows.append(_row("refused-predicate:occupant-unresolvable"))

    assert await monitor.run_once() == MO.TICK_TRIGGERED
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 1
    assert fixture.ensure_calls == 1


async def test_x2_disabled_by_operator_stands_down():
    """X2(c): the operator's own kill switch ⇒ STAND-DOWN (no attempt)."""
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=False)
    repo.rows.append(
        _row_detail("skipped-gate", {"reasons": ["disabled-by-operator"]})
    )

    assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 0
    assert fixture.ensure_calls == 0


async def test_x2_legacy_views_unit_present_stands_down():
    """X2(d): the pre-cutover predicate ⇒ STAND-DOWN (no attempt)."""
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=False)
    repo.rows.append(_row("refused-predicate:legacy-views-unit-present"))

    assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 0
    assert fixture.ensure_calls == 0


async def test_x2_port_predicate_family_stands_down():
    """X2(d'): the ``port-*`` predicate family is deterministic ⇒ STAND-DOWN."""
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=False)
    repo.rows.append(_row("refused-predicate:port-deny-list"))

    assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 0
    assert fixture.ensure_calls == 0


async def test_r1_static_listener_predicates_stand_down():
    """R1: the three static listener/deployment predicates ⇒ STAND-DOWN.

    ``own-main-listener`` / ``own-metrics-listener`` / ``other-deployment-port``
    are static config facts (the declared port can never be the satellite's):
    retrying can never change the answer, so the monitor must NOT attempt,
    exhaust and re-alarm every cooldown forever. Each tail is pinned
    separately from a fresh world.
    """
    for tail in ("own-main-listener", "own-metrics-listener", "other-deployment-port"):
        fixture, repo, clock, monitor = _world()
        fixture.unit_state = SU.UnitState(found=False)
        repo.rows.append(_row(f"refused-predicate:{tail}"))

        assert await monitor.run_once() == MO.TICK_STAND_DOWN, tail
        assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 0, tail
        assert fixture.ensure_calls == 0, tail


async def test_x2_unknown_reason_acts():
    """X2(e): an UNKNOWN reason ⇒ ACTS (fail toward action, never blindness)."""
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=False)
    repo.rows.append(_row_detail("skipped-gate", {"reason": "some-future-reason"}))

    assert await monitor.run_once() == MO.TICK_TRIGGERED
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 1
    assert fixture.ensure_calls == 1


async def test_x2_reason_less_refusal_acts():
    """X2(e'): a refusal with NO readable reason ⇒ ACTS (never blind)."""
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=False)
    repo.rows.append(_row("skipped-gate"))

    assert await monitor.run_once() == MO.TICK_TRIGGERED
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 1
    assert fixture.ensure_calls == 1


# ── approver finding d(i): the UNCLASSIFIED predicate tail is DECLARED ─────
async def test_d1_unclassified_predicate_row_acts_and_is_declared():
    """``refused-predicate:unknown`` ⇒ ACTS, and the tail is DECLARED.

    The tail used to land in the transient bucket only INCIDENTALLY (it was
    absent from the closed vocabulary) — an undeclared tail could reappear
    silently. It is now a NAMED constant in refusals.py, a member of the
    CLOSED list, and an EXPLICIT member of the monitor's transient set.
    """
    from daemon.satellites import refusals as RF

    # the vocabulary pin: the tail is declared, closed and explicitly transient
    assert RF.UNCLASSIFIED_PREDICATE == "unknown"
    assert RF.UNCLASSIFIED_PREDICATE in RF.PREDICATE_TAILS
    assert RF.UNCLASSIFIED_PREDICATE in MO.TRANSIENT_PREDICATE_TAILS
    assert RF.UNCLASSIFIED_PREDICATE not in MO.DETERMINISTIC_PREDICATE_TAILS

    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=False)
    repo.rows.append(_row(f"refused-predicate:{RF.UNCLASSIFIED_PREDICATE}"))

    assert await monitor.run_once() == MO.TICK_TRIGGERED
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 1
    assert fixture.ensure_calls == 1


# ── approver finding d(ii): the foreign deployment is DETERMINISTIC ────────
async def test_d2_foreign_deployment_row_stands_down():
    """``refused-foreign-deployment`` ⇒ STAND-DOWN (zero attempts).

    A STATIC foreign holder burns a full cycle (attempt → exhaust →
    ``reensure:exhausted`` alarm → 600 s cooldown) every ~11 minutes against
    a holder the ensure may never touch. The refusal is a static fact ⇒ the
    monitor stands down.
    """
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=False)
    repo.rows.append(_row("refused-foreign-deployment"))

    assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 0
    assert fixture.ensure_calls == 0
    assert monitor.attempt_count() == 0


async def test_d2_foreign_deployment_ensure_refusal_rolls_the_attempt_back():
    """The ensure RETURNING a foreign refusal unwinds its attempt."""
    fixture = Fixture()
    repo = FakeRepo()
    clock = Clock()
    fixture.unit_state = SU.UnitState(found=False)

    async def foreign_refusal():
        fixture.ensure_calls += 1
        return EnsureResult(
            outcome="refused-foreign-deployment",
            detail={"fake": True},
        )

    monitor = _build(fixture, repo, clock, ensure_fn=foreign_refusal)

    assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert fixture.ensure_calls == 1
    # The attempt it consumed is rolled back (the counter is untouched).
    assert monitor.attempt_count() == 0


def test_d2_foreign_deployment_is_in_the_deterministic_outcome_set():
    """The deterministic OUTCOME set is explicit (never prefix-derived)."""
    assert "refused-foreign-deployment" in MO.DETERMINISTIC_REFUSAL_OUTCOMES
    assert MO._is_deterministic_refusal("refused-foreign-deployment", None)
    assert MO._is_deterministic_refusal("refused-foreign-deployment", {"x": 1})
    # a refusal that is NOT in the set stays TRANSIENT (fail toward action)
    assert not MO._is_deterministic_refusal("refused-occupant", None)
    assert not MO._is_deterministic_refusal("no-occupant", None)


async def test_x2_deterministic_ensure_refusal_rolls_the_attempt_back():
    """The ensure RETURNING a deterministic refusal unwinds its attempt."""
    fixture = Fixture()
    repo = FakeRepo()
    clock = Clock()
    fixture.unit_state = SU.UnitState(found=False)

    async def deterministic_refusal():
        fixture.ensure_calls += 1
        return EnsureResult(
            outcome="skipped-gate",
            detail={"reason": "platform-unsupported"},
        )

    monitor = _build(fixture, repo, clock, ensure_fn=deterministic_refusal)

    assert await monitor.run_once() == MO.TICK_STAND_DOWN
    assert fixture.ensure_calls == 1
    # The attempt it consumed is rolled back (the counter is untouched).
    assert monitor.attempt_count() == 0


async def test_x2_transient_ensure_refusal_counts_the_attempt():
    """A TRANSIENT refusal COUNTS (the bounded cap must eventually alarm)."""
    fixture = Fixture()
    repo = FakeRepo()
    clock = Clock()
    fixture.unit_state = SU.UnitState(found=False)

    async def transient_refusal():
        fixture.ensure_calls += 1
        return EnsureResult(outcome="skipped-gate", detail={"reason": "gate-error"})

    monitor = _build(fixture, repo, clock, ensure_fn=transient_refusal)

    assert await monitor.run_once() == MO.TICK_TRIGGERED
    assert fixture.ensure_calls == 1
    assert monitor.attempt_count() == 1


def test_x2_deterministic_reason_vocabulary():
    """The ENUMERATED deterministic reasons (the vocabulary pin)."""
    from daemon.satellites import identity as ID

    for reason in (
        ID.REASON_PLATFORM_UNSUPPORTED,
        ID.REASON_DISABLED_BY_OPERATOR,
        ID.REASON_ROLE_PUBLIC_SURFACE,
        ID.REASON_ENV_UNRESOLVED,
        ID.REASON_INSTALL_LAYOUT_MISSING,
        ID.REASON_NOT_FROZEN,
        ID.REASON_EXE_NOT_UNDER_RELEASES,
        ID.REASON_MANIFEST_ROW_MISSING,
        ID.REASON_DEPLOYMENT_NOT_ARMED,
        ID.REASON_MAIN_PORT_EPHEMERAL,
        ID.REASON_EXE_NOT_CURRENT_RELEASE,
        ID.REASON_PYTEST_DEFAULT_OFF,
    ):
        assert reason in MO.DETERMINISTIC_GATE_REASONS, reason
    for tail in ("legacy-views-unit-present", "port-unset", "port-invalid"):
        assert tail in MO.DETERMINISTIC_PREDICATE_TAILS, tail
    # R1: the DETERMINISTIC predicate set is DERIVED from the closed list in
    # refusals.py minus the declared transient tails — a NEW predicate is
    # deterministic by default and can never silently land in the transient
    # bucket (attempt -> exhaust -> cooldown -> repeat forever).
    from daemon.satellites import refusals as RF

    assert MO.TRANSIENT_PREDICATE_TAILS == {
        "occupant-tables-unreadable",
        "occupant-unresolvable",
        RF.UNCLASSIFIED_PREDICATE,
    }
    assert MO.DETERMINISTIC_PREDICATE_TAILS == (
        set(RF.PREDICATE_TAILS) - MO.TRANSIENT_PREDICATE_TAILS
    )
    for tail in ("own-main-listener", "own-metrics-listener", "other-deployment-port"):
        assert tail in MO.DETERMINISTIC_PREDICATE_TAILS, tail
    # the UNCLASSIFIED tail is DECLARED (approver finding d(i)): it is in the
    # closed vocabulary and EXPLICITLY transient — never an incidental
    # classification, and never an undeclared tail.
    assert RF.UNCLASSIFIED_PREDICATE in RF.PREDICATE_TAILS
    assert RF.UNCLASSIFIED_PREDICATE in MO.TRANSIENT_PREDICATE_TAILS
    assert RF.UNCLASSIFIED_PREDICATE not in MO.DETERMINISTIC_PREDICATE_TAILS
    # the TRANSIENT reasons are NOT in the deterministic sets.
    for transient in (
        "gate-error",
        "occupant-tables-unreadable",
        "occupant-unresolvable",
        "some-future-reason",
        RF.UNCLASSIFIED_PREDICATE,
    ):
        assert transient not in MO.DETERMINISTIC_GATE_REASONS, transient
        assert transient not in MO.DETERMINISTIC_PREDICATE_TAILS, transient
        assert not MO._is_deterministic_reason(transient), transient


# ── X3: a wedged read stands the tick DOWN (no row, no act) ─────────────────


async def test_x3_hanging_audit_tail_read_stands_down(caplog):
    """A hanging ``to_thread`` on the audit read ⇒ STAND-DOWN + ONE WARN."""
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=False)
    monitor._read_timeout_s = 0.05

    async def hanging_to_thread(fn, *args, **kwargs):
        await asyncio.sleep(3600)

    monitor._to_thread = hanging_to_thread

    with caplog.at_level(logging.WARNING, logger="daemon.satellites"):
        assert await monitor.run_once() == MO.TICK_STAND_DOWN

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1, [r.getMessage() for r in warnings]
    assert "audit tail read TIMED OUT" in warnings[0].getMessage()
    # No row, no act.
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 0
    assert fixture.ensure_calls == 0


async def test_x3_hanging_occupancy_read_stands_down(caplog):
    """A hanging occupancy read ⇒ the verdict is UNKNOWN ⇒ STAND-DOWN."""
    fixture, repo, clock, monitor = _world()
    fixture.unit_state = SU.UnitState(found=True, active_state="active", main_pid=4242)
    monitor._read_timeout_s = 0.05
    real_to_thread = monitor._to_thread

    async def selective_to_thread(fn, *args, **kwargs):
        if fn is monitor._occupants_fn:
            await asyncio.sleep(3600)
        return await real_to_thread(fn, *args, **kwargs)

    monitor._to_thread = selective_to_thread

    with caplog.at_level(logging.WARNING, logger="daemon.satellites"):
        assert await monitor.run_once() == MO.TICK_STAND_DOWN

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1, [r.getMessage() for r in warnings]
    assert "occupancy probe TIMED OUT" in warnings[0].getMessage()
    assert repo.count(OUTCOME_REENSURE_ATTEMPT) == 0
    assert fixture.ensure_calls == 0


# ── X7: the done-callback's alarm SCHEDULING is never silent ───────────────


async def test_x7_done_callback_alarm_scheduling_failure_is_logged_error(caplog):
    """A scheduling failure is logged ERROR (never a silent ``pass``)."""
    async def boom():
        raise RuntimeError("monitor crashed")

    task = asyncio.create_task(boom())
    try:
        await task
    except RuntimeError:
        pass

    def sync_alarm(outcome, detail):
        # NOT awaitable ⇒ the scheduling path cannot schedule it.
        return None

    with caplog.at_level(logging.ERROR, logger="daemon.satellites"):
        MO.monitor_task_done_callback(task, alarm_fn=sync_alarm)

    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert any("non-awaitable" in r.getMessage() for r in errors), [
        r.getMessage() for r in errors
    ]


async def test_x7_done_callback_uses_the_running_loop(caplog):
    """The crash alarm is scheduled on the RUNNING loop (never ``get_event_loop``)."""
    alarms: List[tuple] = []

    async def alarm_fn(outcome, detail):
        alarms.append((outcome, detail))

    async def boom():
        raise RuntimeError("monitor crashed")

    task = asyncio.create_task(boom())
    try:
        await task
    except RuntimeError:
        pass

    with caplog.at_level(logging.ERROR, logger="daemon.satellites"):
        MO.monitor_task_done_callback(task, alarm_fn=alarm_fn)
        await asyncio.sleep(0)
    assert len(alarms) == 1
    assert alarms[0][0] == "reensure:monitor-crashed"
    # The ONLY error is the crash itself — the SCHEDULING did not fail.
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert any("re-ensure monitor task RAISED" in m for m in errors), errors
    assert not any("SCHEDULING failed" in m for m in errors), errors
    assert not any("non-awaitable" in m for m in errors), errors


# ── X22: a gate that ERRORED alarms (it is not an operator choice) ──────────


async def test_x22_gate_error_row_alarms_at_error(caplog):
    """A RAISED arming gate ⇒ the ``skipped-gate`` row ALARMS (ERROR)."""
    from tests.unit.satellites.test_ensure import (
        RecordingRepo,
        Recorder,
        make_deps,
        run_ensure,
    )

    async def raising_gate():
        raise RuntimeError("gate exploded")

    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, gate=raising_gate)

    with caplog.at_level(logging.ERROR, logger="daemon.satellites.ensure"):
        result = await run_ensure(repo, rec, deps=deps)

    assert result.outcome == OUTCOME_SKIPPED_GATE
    detail = json.loads(repo.only(OUTCOME_SKIPPED_GATE).detail)
    assert detail["reason"] == "gate-error"
    # The alarm FIRED (a gate that errored is not an operator choice).
    alarm_outcomes = [payload[0] for name, payload in rec.events if name == "alarm"]
    assert OUTCOME_SKIPPED_GATE in alarm_outcomes
    # The row's own log line is ERROR.
    assert any(
        r.levelno == logging.ERROR and "outcome=skipped-gate" in r.getMessage()
        for r in caplog.records
    ), [r.getMessage() for r in caplog.records]


async def test_x22_not_armed_gate_stays_quiet(caplog):
    """The operator's own choice / the not-armed shapes ⇒ INFO, NO alarm."""
    from daemon.satellites.identity import GateResult
    from tests.unit.satellites.test_ensure import (
        RecordingRepo,
        Recorder,
        make_deps,
        run_ensure,
    )

    def operator_disabled_gate():
        return GateResult(
            armed=False,
            reasons=("disabled-by-operator",),
            env_name=TOKEN,
            env_source="explicit",
            install_root="/fake/install",
            release_dir="/fake/install/releases/v",
            release_version="v",
            detail="fake gate",
        )

    repo, rec = RecordingRepo(), Recorder()
    deps = make_deps(rec, gate=operator_disabled_gate)

    with caplog.at_level(logging.INFO, logger="daemon.satellites.ensure"):
        result = await run_ensure(repo, rec, deps=deps)

    assert result.outcome == OUTCOME_SKIPPED_GATE
    assert "alarm" not in rec.names()
    detail = json.loads(repo.only(OUTCOME_SKIPPED_GATE).detail)
    assert detail["reasons"] == ["disabled-by-operator"]


# ── ITEM 1 equality pin: monitor names == models.py constants ─────────────
def test_midroll_outcomes_equal_models_constants():
    """The monitor's MID_ROLL_OUTCOMES must equal the models.py constants.

    A rename on either side (the constant's VALUE) must turn this RED, so a
    future drift cannot silently break the mid-roll guard.
    """
    from daemon.repositories.satellites import models as _models

    assert MO.MID_ROLL_OUTCOMES == {
        _models.OUTCOME_KILL_PENDING,
        _models.OUTCOME_KILLED,
        _models.OUTCOME_START_PENDING,
    }


# ═══════════════════════════════════════════════════════════════════════════
# The ASYNC main-up gate + the stand-down streak (the roll-repair lane).
# Receipt: .agents/tester/RESULTS/2026-12-23-satellites-roll-repair-cycle2.md
# ═══════════════════════════════════════════════════════════════════════════


class _FakeRepo:
    """Records the monitor's audit rows; reads them back newest-first."""

    def __init__(self) -> None:
        self.rows: List[Any] = []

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


def _build_monitor(repo, alarms, main_up, max_attempts=5, cooldown_s=600.0):
    return MO.SatelliteReEnsureMonitor(
        manifest=M.fenced_rig_manifest(),
        ensure_fn=lambda: None,
        repo=repo,
        alarm=_async_alarm(alarms),
        logger_=logging.getLogger("pin.satellites.gate"),
        main_up_fn=main_up,
        ensure_in_flight_fn=lambda: False,
        deps=_FakeDeps(),
        enabled=True,
        initial_delay_s=0.0,
        interval_s=0.0,
        base_backoff_s=0.0,
        max_backoff_s=0.0,
        max_attempts=max_attempts,
        cooldown_s=cooldown_s,
    )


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


# ── the ASYNC main-up gate (C1) ──────────────────────────────────────────────


def test_an_async_gate_that_says_not_up_stands_the_lane_down():
    """C1: an ASYNC gate is AWAITED. ``bool(<coroutine>)`` is ALWAYS True —
    collapsing the gate without awaiting it inverted guard 1: the lane
    attempted on EVERY tick and the "main-not-up" streak could never advance.
    The async gate must stand the lane down, never act, and reach the LOUD
    terminal with a MAIN-named cause."""
    repo = _FakeRepo()
    alarms: list = []

    async def gate() -> bool:
        return False

    mon = _build_monitor(repo, alarms, main_up=gate)

    async def _drive():
        return [await mon.run_once() for _ in range(6)]

    results = asyncio.run(_drive())
    assert MO.TICK_EXHAUSTED in results
    assert all(row.outcome != "reensure:attempt" for row in repo.rows), [
        row.outcome for row in repo.rows
    ]
    assert any(
        outcome == MO.OUTCOME_REENSURE_EXHAUSTED and "main-not-up" in str(detail)
        for outcome, detail in alarms
    ), alarms


def test_an_async_gate_that_raises_stands_the_lane_down():
    """C1: a raising ASYNC gate is "not up" (the await sits inside the try),
    never an exception out of the tick and never a LOUD terminal."""
    repo = _FakeRepo()
    alarms: list = []

    async def gate() -> bool:
        raise RuntimeError("the gate exploded")

    mon = _build_monitor(repo, alarms, main_up=gate)
    assert asyncio.run(mon.run_once()) == MO.TICK_STAND_DOWN
    assert not alarms


# ── the stand-down streak — loud, never silent ───────────────────────────────


def test_stand_down_streak_ends_loudly_not_in_silence():
    """(e) A lane that stands down N ticks in a row must end LOUD (one
    ``reensure:exhausted`` + an alarm), never in silence. The live incident:
    15 stand-downs, 3 attempts, 0 alarms — the lane was invisible."""
    repo = _FakeRepo()
    alarms: list = []
    mon = _build_monitor(repo, alarms, main_up=lambda: False)

    async def _drive():
        return [await mon.run_once() for _ in range(6)]

    results = asyncio.run(_drive())
    assert MO.TICK_STAND_DOWN in results
    assert MO.TICK_EXHAUSTED in results
    assert any(outcome == MO.OUTCOME_REENSURE_EXHAUSTED for outcome, _ in alarms), alarms


def test_stand_down_exhaustion_cools_the_lane_down():
    """(e) After the exhaustion the lane COOLS DOWN (the bounded cooldown) and
    does not re-alarm on every tick."""
    repo = _FakeRepo()
    alarms: list = []
    mon = _build_monitor(repo, alarms, main_up=lambda: False)

    async def _drive():
        first = [await mon.run_once() for _ in range(5)]
        sixth = await mon.run_once()
        return first, sixth

    first, sixth = asyncio.run(_drive())
    assert MO.TICK_EXHAUSTED in first
    assert sixth == MO.TICK_STAND_DOWN
    assert sum(1 for outcome, _ in alarms if outcome == MO.OUTCOME_REENSURE_EXHAUSTED) == 1


# ── MUTATION leg: the streak must be load-bearing ────────────────────────────


def test_mutation_e_the_stand_down_streak_is_load_bearing(tmp_path):
    """(e) MUTATION LEG: a mutant that never exhausts a stand-down streak
    LOSES the fixed behaviour (the behavioural pin above goes RED against it)."""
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
