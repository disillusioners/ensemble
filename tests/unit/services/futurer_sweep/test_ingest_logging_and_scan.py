"""Ingest logging (item 4) + the DONE-filtered bounded scan (item 5).

Wave-5 review delta pins: a swallowed ingest exception must still log ONE
content-free warning and the tick must keep its TYPED status (never
``TICK_ERROR``); the ingest scan must run through the repository's
``admission_state == 'done'`` SQL predicate with a bounded LIMIT, so only
DONE consult batches are ingested.

HERMETIC BY CONSTRUCTION: in-memory SQLite (``conftest.py``), monkeypatched
flag/condition, no daemon boot, no live DB, no live env.
"""
from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest
from sqlalchemy import event
from sqlmodel import Session

import daemon.services.futurer_sweep.sweep as sweep_mod
from daemon.repositories.job_queue.models import AdmissionState, JobItem
from daemon.repositories.job_queue.repository import JobRepository
from daemon.services.empress_lovely_care import SOURCE_ENV, FlagState
from daemon.services.futurer_sweep.consult import CONSULT_TRIGGER
from daemon.services.futurer_sweep.sweep import run_tick
from daemon.services.futurer_sweep.writer import (
    Advice,
    DaemonSweepWriter,
    serialize_advice,
)
from tests.unit.services.futurer_sweep.conftest import TEST_PROJECT_ID

SWEEP_LOGGER = "daemon.services.futurer_sweep.sweep"


@pytest.fixture(autouse=True)
def _armed_tick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Arm the flag and force the busy-evaluator to FIRE (scratch-only)."""
    monkeypatch.delenv("Empress_Lovely_Care", raising=False)
    monkeypatch.setattr(
        "daemon.services.futurer_sweep.sweep.cached_flag_state",
        lambda: FlagState(True, SOURCE_ENV, "on"),
    )
    from daemon.services.schedule_condition import ConditionDecision

    def _fire(_cond: object) -> ConditionDecision:
        return ConditionDecision(
            decision="fire",
            observed=1.0,
            reason="comparison_true",
            age_s=1.0,
            detail={},
        )

    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.evaluate", _fire)
    sweep_mod._INGESTED_BATCHES.clear()


def _manager(sweep_engine: object, board_service: object) -> MagicMock:
    """A minimal manager stub: real engine + real board service."""
    mgr = MagicMock()
    mgr._engine = sweep_engine
    mgr.engine = sweep_engine
    mgr.board_service = board_service
    mgr._board_service = board_service
    mgr.job_queue_service = None
    mgr._job_queue_service = None
    mgr.project_id = TEST_PROJECT_ID
    return mgr


def _insert_job(
    sweep_engine: object,
    *,
    job_id: str,
    batch_id: str,
    admission_state: str,
    result_summary: str = "",
    digest: str = "",
) -> None:
    metadata: dict = {
        "trigger": CONSULT_TRIGGER,
        "batch_id": batch_id,
        "result_summary": result_summary,
    }
    if digest:
        metadata["subjects"] = ["lane|%s|%s" % (batch_id, digest)]
    with Session(sweep_engine) as session:
        session.add(
            JobItem(
                job_id=job_id,
                agent_id="futurer",
                agent_dir="agents/futurer[consult]",
                message="m",
                project_id=TEST_PROJECT_ID,
                admission_state=admission_state,
                job_metadata=metadata,
            )
        )
        session.commit()


def _advice_block(batch_id: str) -> str:
    return serialize_advice(
        kind="lane",
        subject_id=batch_id,
        digest="a" * 64,
        batch_id=batch_id,
        timestamp="2026-01-01T00:00:00+00:00",
        advice=Advice(near_future="nf-" + batch_id),
    )


def _note_texts(board_service: object) -> list[str]:
    payload = board_service.list_items(limit=200, with_notes=True) or {}
    return [
        note.get("text") or ""
        for item in (payload.get("items") or [])
        for note in (item.get("notes") or [])
    ]


# ── ITEM 4 (a): a raising batch keeps the typed status + ONE warning ──────


@pytest.mark.asyncio
async def test_raising_batch_logs_one_warning_keeps_typed_status(
    sweep_engine: object, sweep_project: str, board_service: object, caplog,
    monkeypatch,
) -> None:
    mgr = _manager(sweep_engine, board_service)
    _insert_job(
        sweep_engine,
        job_id="job-raise",
        batch_id="batch-raise",
        admission_state=AdmissionState.DONE.value,
        result_summary=_advice_block("batch-raise"),
    )

    def _boom(*_args: object, **_kwargs: object):
        raise RuntimeError("boom")

    monkeypatch.setattr(DaemonSweepWriter, "write_advisory", _boom)
    with caplog.at_level(logging.WARNING, logger=SWEEP_LOGGER):
        status = await run_tick(mgr)

    assert status.status != "TICK_ERROR"
    warnings = [
        r.getMessage()
        for r in caplog.records
        if r.levelno == logging.WARNING and "futurer-sweep ingest failed for batch" in r.getMessage()
    ]
    assert len(warnings) == 1
    # content-free: the type name, never the exception message
    assert "RuntimeError" in warnings[0]
    assert "boom" not in warnings[0]


# ── ITEM 4 (a, scan-level): a raising scan keeps the typed status + ONE warn


@pytest.mark.asyncio
async def test_raising_scan_logs_one_warning_keeps_typed_status(
    sweep_engine: object, sweep_project: str, board_service: object, caplog,
    monkeypatch,
) -> None:
    mgr = _manager(sweep_engine, board_service)
    _insert_job(
        sweep_engine,
        job_id="job-quiet",
        batch_id="batch-quiet",
        admission_state=AdmissionState.DONE.value,
        result_summary=_advice_block("batch-quiet"),
    )

    def _raise(self: object, project_id: str, limit: int = 500):
        raise RuntimeError("scan-boom")

    monkeypatch.setattr(JobRepository, "list_done_by_project", _raise)
    with caplog.at_level(logging.WARNING, logger=SWEEP_LOGGER):
        status = await run_tick(mgr)

    assert status.status != "TICK_ERROR"
    warnings = [
        r.getMessage()
        for r in caplog.records
        if r.levelno == logging.WARNING and "futurer-sweep ingest scan failed" in r.getMessage()
    ]
    assert len(warnings) == 1
    assert "RuntimeError" in warnings[0]
    assert "scan-boom" not in warnings[0]
    # the scan failed => nothing ingested
    assert all("batch-quiet" not in t for t in _note_texts(board_service))


# ── ITEM 5: ONLY DONE batches ingest, via the filtered SQL predicate ──────


@pytest.mark.asyncio
async def test_only_done_batches_ingest_through_filtered_scan(
    sweep_engine: object, sweep_project: str, board_service: object, monkeypatch
) -> None:
    mgr = _manager(sweep_engine, board_service)
    for i in range(3):
        _insert_job(
            sweep_engine,
            job_id="job-done-%d" % i,
            batch_id="batch-done-%d" % i,
            admission_state=AdmissionState.DONE.value,
            result_summary=_advice_block("batch-done-%d" % i),
            digest=("d" * 63 + str(i)),
        )
    for i in range(3):
        _insert_job(
            sweep_engine,
            job_id="job-queued-%d" % i,
            batch_id="batch-queued-%d" % i,
            admission_state=AdmissionState.QUEUED.value,
            result_summary=_advice_block("batch-queued-%d" % i),
        )
    for i in range(3):
        _insert_job(
            sweep_engine,
            job_id="job-dead-%d" % i,
            batch_id="batch-dead-%d" % i,
            admission_state=AdmissionState.DEAD.value,
            result_summary=_advice_block("batch-dead-%d" % i),
        )

    calls: list[tuple[str, int]] = []
    orig = JobRepository.list_done_by_project

    def _spy(self: object, project_id: str, limit: int = 500):
        calls.append((project_id, limit))
        return orig(self, project_id, limit)

    monkeypatch.setattr(JobRepository, "list_done_by_project", _spy)

    statements: list[tuple[str, tuple]] = []

    def _before_cursor_execute(
        conn: object, cursor: object, statement: str, parameters: object,
        context: object, executemany: bool,
    ) -> None:
        statements.append((statement, tuple(parameters or ())))

    event.listen(sweep_engine, "before_cursor_execute", _before_cursor_execute)
    try:
        status = await run_tick(mgr)
    finally:
        event.remove(sweep_engine, "before_cursor_execute", _before_cursor_execute)

    assert status.status != "TICK_ERROR"
    # the filtered repository path ran ONCE, with the project and the cap
    assert calls == [(TEST_PROJECT_ID, 500)]
    # the executed statement carries the admission_state predicate
    scan_stmts = [
        (stmt, params)
        for stmt, params in statements
        if "job_queue_items" in stmt and "admission_state" in stmt
    ]
    assert scan_stmts, "expected an admission_state-filtered job_queue_items query"
    assert any(
        "done" in stmt or "done" in params for stmt, params in scan_stmts
    ), "the admission_state predicate must bind 'done'"
    # ONLY the 3 DONE batch ids are ingested
    notes = _note_texts(board_service)
    for i in range(3):
        assert any("batch-done-%d" % i in t for t in notes), "DONE batch %d ingested" % i
    for i in range(3):
        assert all(
            "batch-queued-%d" % i not in t for t in notes
        ), "QUEUED batch %d must NOT ingest" % i
        assert all(
            "batch-dead-%d" % i not in t for t in notes
        ), "DEAD batch %d must NOT ingest" % i
