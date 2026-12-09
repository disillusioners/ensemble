"""Gate-behaviour gap-fills — seam ``job-lock-reaper-act``.

Every docstring names the GATE BEHAVIOUR number it proves (the
behaviour-proof audit of the holder-derived reclaim gate). This file
covers ONLY the arms the sibling suite
``tests/unit/job_queue/test_joblock_holder_derived_reclaim.py`` leaves
weak or missing:

* GATE 2 — the REPORT-ONLY negative arm for SET A (the sibling's
  report-only tests seed the LEG-2 wedge / SET B only).
* GATE 4 — the repository-level ``rowcount == 0`` stale-target branch
  (the sibling's idempotency test reaches its second pass with an
  EMPTY population, so the stale-target DELETE that matches ZERO rows
  is never exercised).
* GATE 6 — the SET A positive log signal in the report-only sweep
  (the sibling asserts the log signal for SET B only) and the
  tri-layer arming default (config Field / manager / evaluator all
  default to REPORT-ONLY).

Harness: file-backed SQLite under ``tmp_path`` — the same engine
factory shape the sibling suite uses; the LEG-1 / LEG-2 seeding
shapes are IMPORTED from the sibling suite (one source of truth for
the wedge fixtures). No production file is written; no live DB is
touched.
"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Iterator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import QueuePool
from sqlmodel import SQLModel

# Register every model on ``SQLModel.metadata`` BEFORE ``create_all``.
import daemon.repositories.instance.models  # noqa: F401
import daemon.repositories.job_queue.models  # noqa: F401
import daemon.repositories.task.models  # noqa: F401

from daemon.config import ServicesConfig
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.repositories.job_queue.lock_repository import LockRepository
from daemon.repositories.job_queue.models import AdmissionState
from daemon.services import job_lock_reclaim
from daemon.services.job_lock_manager import JobLockManager
from daemon.services.job_lock_reclaim import (
    LEG_TERMINAL_JOB,
    MEASUREMENT_OK,
    MODE_REPORT_ONLY,
    JobLockReclaimEvaluator,
)
from daemon.services.job_lock_sweep import JobLockSweepService

# The sibling suite's seeding shapes — single source of the LEG-1 /
# LEG-2 fixtures (project pytest config uses the default prepend
# import mode, so the same-directory module is importable by bare
# name; the pack that owns this suite invokes plain ``pytest``).
from test_joblock_holder_derived_reclaim import (  # noqa: E402
    _dead_holder_leg1,
    _dead_holder_leg2,
    _lock_ids,
)


# ─────────────────────────────────────────────────────────────────────
# Fixtures (the SAME factory shape the sibling suite uses)
# ─────────────────────────────────────────────────────────────────────


@pytest.fixture
def engine(tmp_path: Path) -> Iterator:
    """File-backed SQLite engine (mirrors the sibling job-lock suites)."""
    db_path = tmp_path / f"db_{uuid.uuid4().hex[:8]}.sqlite"
    eng = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        poolclass=QueuePool,
        pool_size=4,
    )
    SQLModel.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()
        if db_path.exists():
            db_path.unlink()


@pytest.fixture
def bus(monkeypatch):
    """The (h) bus gate — a QUIET bus (0 pending watchers).

    SET A never consults the bus (the bus gate is LEG-2-only), but the
    patch is kept so no test here can ever touch a REAL dependency-bus
    singleton — the same defensive default the sibling suite uses.
    """
    class _QuietBus:
        async def pending_watchers(self, source_task_id: str):
            return []

    quiet = _QuietBus()
    monkeypatch.setattr(
        job_lock_reclaim, "get_dependency_bus", lambda: quiet
    )
    return quiet


# ─────────────────────────────────────────────────────────────────────
# GATE 2 — the REPORT-ONLY negative arm for SET A
# ─────────────────────────────────────────────────────────────────────


async def test_gate2_report_only_enumerates_set_a_and_frees_nothing(
    engine, bus, caplog
):
    """GATE 2 — with the gate OFF, a SET A row SURVIVES while still
    being ENUMERATED.

    The sibling's report-only tests (``test_report_only_enumerates_
    and_frees_nothing``, ``test_report_only_sweep_logs_the_
    enumeration``) seed the LEG-2 wedge (SET B) only; a SET A row
    (terminal JobItem + proven-dead holder) with the flag off had no
    direct proof. GATE 6(c)'s zero-rows-freed for SET A rides here
    too, and the evaluator's own REPORT-ONLY log line is asserted as
    the POSITIVE signal.
    """
    holder, job_id, lock_id = _dead_holder_leg1(engine)

    evaluator = JobLockReclaimEvaluator(
        engine,
        reclaim_enabled=False,
        instance_repository=SQLModelInstanceRepository(engine),
    )
    with caplog.at_level(logging.INFO):
        report = await evaluator.run_once()

    assert report.mode == MODE_REPORT_ONLY
    assert report.population == 1
    assert len(report.set_a) == 1
    candidate = report.set_a[0]
    assert candidate.leg == LEG_TERMINAL_JOB
    assert candidate.lock_id == lock_id
    assert candidate.instance_id == holder
    assert candidate.job_id == job_id
    assert candidate.job_admission_state == AdmissionState.DONE.value
    assert report.set_b == []
    assert report.measurement == MEASUREMENT_OK
    assert report.reclaimed == 0
    assert report.reclaimed_lock_ids == []
    assert report.slots_verified == 0
    # The lock row SURVIVES.
    assert lock_id in _lock_ids(engine)

    # The POSITIVE log signal — the evaluator's report-only summary.
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "REPORT-ONLY" in logged
    assert "set_a=1" in logged
    assert "(nothing reclaimed)" in logged


# ─────────────────────────────────────────────────────────────────────
# GATE 4 — idempotency at the repository seam (rowcount == 0)
# ─────────────────────────────────────────────────────────────────────


async def test_gate4_second_pass_over_stale_targets_is_a_noop(
    engine, bus
):
    """GATE 4 — idempotency at the REPOSITORY seam: ``rowcount == 0``.

    The sibling's ``test_reclaim_is_idempotent`` re-runs ``run_once``;
    its second pass reaches the reclaim with an EMPTY population (the
    row is already gone), so the repository's stale-target branch — a
    DELETE scoped to ``(lock_id, job_id)`` that matches ZERO rows — is
    never exercised. This test drives ``LockRepository.reclaim_locks``
    with the FIRST pass's own targets after they have been reclaimed
    and asserts the no-op contract: ``reclaimed == 0``, NO phantom
    slot verification, NO skip rows, NO exception.
    """
    _holder, _job_id, lock_id = _dead_holder_leg2(engine)

    evaluator = JobLockReclaimEvaluator(
        engine,
        reclaim_enabled=True,
        instance_repository=SQLModelInstanceRepository(engine),
    )
    report = await evaluator.evaluate()
    targets = [candidate.to_target() for candidate in report.candidates]
    assert len(targets) == 1

    first = await evaluator.reclaim(report)
    assert first.reclaimed == 1
    assert first.reclaimed_lock_ids == (lock_id,)
    assert lock_id not in _lock_ids(engine)

    # THE SECOND PASS over the SAME (now stale) targets: the DELETE
    # matches ZERO rows — the repository must report a clean no-op.
    second = LockRepository(engine).reclaim_locks(targets)
    assert second.reclaimed == 0
    assert second.reclaimed_lock_ids == ()
    assert second.slots_verified == 0
    assert second.skipped == ()
    assert lock_id not in _lock_ids(engine)


# ─────────────────────────────────────────────────────────────────────
# GATE 6 — the SET A positive log signal + the arming default
# ─────────────────────────────────────────────────────────────────────


async def test_gate6_report_only_sweep_logs_set_a_and_frees_nothing(
    engine, bus, caplog, monkeypatch
):
    """GATE 6 — the report-only sweep LOGS the SET A enumeration and
    frees NOTHING (the shipped default path).

    The sibling asserts the positive log signal for SET B only
    (``test_report_only_sweep_logs_the_enumeration``); SET A had no
    log assertion anywhere. The per-row candidate log line is the
    sweep's own code (``_run_holder_derived_lane``), so it is asserted
    here with its exact rendered fields.

    The ALWAYS-ON legacy terminality lane is stubbed to a no-op: a SET
    A row (terminal JobItem) is by definition reclaimable by the
    legacy sweep too (``clear_stale_job_locks`` joins
    ``job_queue_items`` only), so inside a real ``sweep_once`` the
    legacy lane would free the row BEFORE the holder-derived lane
    enumerates it and the SET A log signal would be masked. The legacy
    lane's own deletion behaviour is pinned by the sibling's
    ``test_the_pre_existing_terminality_sweep_is_unchanged``; the
    thing under test HERE — the holder-derived lane enumerating and
    logging SET A while freeing NOTHING — runs REAL code end to end.

    The manager is constructed WITHOUT the arming flag (the shipped
    default), so the sweep's default path is proven report-only.
    """
    holder, _job_id, lock_id = _dead_holder_leg1(engine)

    async def _legacy_lane_noop() -> int:
        return 0

    manager = JobLockManager(lock_repo=LockRepository(engine))
    monkeypatch.setattr(manager, "cleanup_terminal_job_locks", _legacy_lane_noop)
    sweep = JobLockSweepService(job_lock_manager=manager, interval_seconds=1)

    with caplog.at_level(logging.INFO):
        await sweep.sweep_once()

    logged = "\n".join(record.getMessage() for record in caplog.records)
    # The lane ran and REPORTED ITS MODE (the default path).
    assert "holder-derived reclaim" in logged
    assert "mode=report_only" in logged
    # The POSITIVE SET A enumeration signal — the sweep's own
    # per-row candidate line names the leg and the exact row.
    assert "set_a=1" in logged
    assert "leg=terminal_job" in logged
    assert lock_id in logged
    assert holder in logged
    # Zero rows freed — asserted in the log AND in the table.
    assert "reclaimed=0" in logged
    assert lock_id in _lock_ids(engine)


def test_gate6_arming_knob_defaults_false_at_all_three_layers(engine):
    """GATE 6(a) — the arming knob defaults to FALSE (REPORT-ONLY).

    Pinned at all THREE layers the shipped default travels through:
    the config Field (``ServicesConfig.job_lock_sweep_holder_derived_
    reclaim_enabled``), the sweep's ``JobLockManager`` arming kwarg,
    and the evaluator's ``reclaim_enabled`` kwarg. Any layer flipping
    its default to True would silently arm the destructive leg.
    """
    field = ServicesConfig.model_fields[
        "job_lock_sweep_holder_derived_reclaim_enabled"
    ]
    assert field.default is False
    assert JobLockReclaimEvaluator(engine).reclaim_enabled is False
    manager = JobLockManager(lock_repo=LockRepository(engine))
    assert manager.reclaim_enabled is False


# ─────────────────────────────────────────────────────────────────────
# GATE 8 — the REPORT-ONLY CADENCE THROTTLE (F1) and the ARMED cadence
# ─────────────────────────────────────────────────────────────────────


async def test_gate8_report_only_lane_runs_on_the_first_tick_then_every_n_ticks(
    engine, bus, monkeypatch
):
    """GATE 8 — while the lane is REPORT-ONLY it runs at most once every
    N sweep ticks, and the FIRST tick after start ALWAYS runs it.

    WHY: the holder-derived lane walks the mission-live tree per distinct
    holder and logs a line per row. On the always-on sweep's cadence that
    taxes the LIVE daemon for a lane that frees NOTHING — but its
    report-only ENUMERATION must keep running (it is the arming
    ceremony's measurement input).

    ⇒ 7 ticks with N=3 ⇒ the lane ran on ticks 1, 4 and 7 (3 calls),
    and NOT on the ticks in between.
    """
    manager = JobLockManager(
        lock_repo=LockRepository(engine),
        holder_derived_reclaim_enabled=False,
    )
    calls: list[int] = []
    original = manager.run_holder_derived_reclaim

    async def _counted():
        calls.append(1)
        return await original()

    monkeypatch.setattr(manager, "run_holder_derived_reclaim", _counted)

    sweep = JobLockSweepService(
        job_lock_manager=manager,
        interval_seconds=1,
        holder_derived_report_only_every_n_ticks=3,
    )

    for _ in range(7):
        await sweep.sweep_once()

    assert len(calls) == 3, (
        f"GATE 8: expected the report-only lane to run on ticks 1/4/7 "
        f"(3 calls), got {len(calls)}"
    )


async def test_gate8_armed_lane_runs_on_every_tick(engine, bus, monkeypatch):
    """GATE 8 — while the lane is ARMED it runs on EVERY sweep tick
    (the throttle governs the REPORT-ONLY cadence only).

    ⇒ 4 ticks ⇒ 4 calls. An armed lane that skipped ticks would make
    the reclaim latency unbounded.
    """
    manager = JobLockManager(
        lock_repo=LockRepository(engine),
        holder_derived_reclaim_enabled=True,
    )
    calls: list[int] = []
    original = manager.run_holder_derived_reclaim

    async def _counted():
        calls.append(1)
        return await original()

    monkeypatch.setattr(manager, "run_holder_derived_reclaim", _counted)

    sweep = JobLockSweepService(
        job_lock_manager=manager,
        interval_seconds=1,
        holder_derived_report_only_every_n_ticks=3,
    )

    for _ in range(4):
        await sweep.sweep_once()

    assert len(calls) == 4, (
        f"GATE 8: an ARMED lane must run on every tick, got {len(calls)}"
    )
