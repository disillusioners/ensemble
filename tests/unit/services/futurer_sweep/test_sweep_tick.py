"""Sweep tick tests (re-derived)."""
from __future__ import annotations

import os
from unittest.mock import MagicMock, AsyncMock, patch

import pytest
from sqlmodel import SQLModel

from tests.helpers.room_harness import make_room_engine

import daemon.constants as dc

from daemon.services.futurer_sweep.sweep import run_tick, SweepStatus
from daemon.services.futurer_sweep.delivery import DELIVERED
from daemon.services.empress_love import reset_for_tests, FlagState, SOURCE_ENV


@pytest.fixture(autouse=True)
def _delenv_empress_love(monkeypatch):
    monkeypatch.delenv("Empress_Love", raising=False)
    reset_for_tests()


def _engine(tmp_path):
    eng = make_room_engine(tmp_path, "tick.db")
    SQLModel.metadata.create_all(eng)
    from daemon.repositories.project.repository import SQLModelProjectRepository
    proj_repo = SQLModelProjectRepository(eng)
    sid = proj_repo.ensure_system_default_project()
    dc.SYSTEM_DEFAULT_PROJECT_ID = sid
    return eng


def _manager(tmp_path, *, armed=False, busy=True):
    eng = _engine(tmp_path)
    bs = None
    from daemon.services.board_service import BoardService
    bs = BoardService(eng)
    mgr = MagicMock()
    mgr._engine = eng
    mgr.engine = eng
    mgr.board_service = bs
    mgr._board_service = bs
    mgr.job_queue_service = None
    mgr._job_queue_service = None
    mgr.project_id = dc.SYSTEM_DEFAULT_PROJECT_ID
    # job queue service minimal: None (enqueue unavailable) but okay
    return mgr, eng


@pytest.mark.asyncio
async def test_flag_off_returns_unarmed_zero_side_effects(tmp_path, monkeypatch):
    # flag cold/unreadable -> not enabled
    mgr, eng = _manager(tmp_path)
    # ensure cached flag cold
    from daemon.services.empress_love import cached_flag_state
    assert cached_flag_state().source == "unreadable"
    # monkeypatch is_empress_love_enabled to return disabled
    async def _disabled():
        from daemon.services.empress_love import FlagState, SOURCE_ENV
        return FlagState(False, SOURCE_ENV, "off")
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.is_empress_love_enabled", _disabled)

    # count board notes before
    from daemon.services.board_service import BoardService
    before_items = len((mgr.board_service.list_items(limit=200) or {}).get("items") or [])

    status = await run_tick(mgr)
    assert status.status == "UNARMED"

    after_items = len((mgr.board_service.list_items(limit=200) or {}).get("items") or [])
    assert before_items == after_items


@pytest.mark.asyncio
async def test_busy_returns_deferred_busy(tmp_path, monkeypatch):
    mgr, eng = _manager(tmp_path)
    # arm flag via cached cache: inject a warm cache by calling is_empress_love_enabled patched
    async def _enabled():
        from daemon.services.empress_love import FlagState, SOURCE_ENV
        return FlagState(True, SOURCE_ENV, "on")
    # warm cache manually
    import daemon.services.empress_love as el
    el._cache = FlagState(True, SOURCE_ENV, "on") if hasattr(el, "_cache") else None
    # set cache via reset then monkeypatch cached_flag_state
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.cached_flag_state", lambda: FlagState(True, SOURCE_ENV, "on"))

    # make condition evaluate to skip: patch parse_condition? Instead patch evaluate to return skip
    from daemon.services.schedule_condition import ConditionDecision
    def _eval(cond):
        return ConditionDecision(decision="skip", observed=5.0, reason="comparison_false", age_s=1.0, detail={})
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.evaluate", _eval)

    # assert condition used is EMPRESS_LOVE_SWEEP.condition: patch parse_condition to capture
    captured = {}
    orig_parse = __import__("daemon.services.schedule_condition", fromlist=["parse_condition"]).parse_condition
    def _parse(raw):
        captured["raw"] = raw
        return orig_parse(raw)
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.parse_condition", _parse)

    from daemon.services.system_schedules.registry import EMPRESS_LOVE_SWEEP
    status = await run_tick(mgr)
    assert status.status == "DEFERRED_BUSY"
    assert captured.get("raw") == EMPRESS_LOVE_SWEEP.condition


@pytest.mark.asyncio
async def test_raising_reader_returns_tick_error(tmp_path, monkeypatch):
    mgr, eng = _manager(tmp_path)
    # arm flag
    from daemon.services.empress_love import FlagState, SOURCE_ENV
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.cached_flag_state", lambda: FlagState(True, SOURCE_ENV, "on"))
    # parse_condition raises
    def _parse(raw):
        raise RuntimeError("boom")
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.parse_condition", _parse)
    status = await run_tick(mgr)
    assert status.status == "TICK_ERROR"


@pytest.mark.asyncio
async def test_happy_path_dispatch_scheduled(tmp_path, monkeypatch):
    mgr, eng = _manager(tmp_path)
    from daemon.services.empress_love import FlagState, SOURCE_ENV
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.cached_flag_state", lambda: FlagState(True, SOURCE_ENV, "on"))

    from daemon.services.schedule_condition import ConditionDecision
    def _eval(cond):
        return ConditionDecision(decision="fire", observed=1.0, reason="comparison_true", age_s=1.0, detail={})
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.evaluate", _eval)

    # board has an open item so subjects exist
    mgr.board_service.create_item(title="t", body_md="b", project_id=dc.SYSTEM_DEFAULT_PROJECT_ID, tags=[], created_by_instance="x")

    status = await run_tick(mgr)
    assert status.status == "DISPATCH_SCHEDULED"
    assert status.subjects >= 1



@pytest.mark.asyncio
async def test_finished_consult_ingests_board_note(tmp_path, monkeypatch):
    mgr, eng = _manager(tmp_path)
    from daemon.services.empress_love import FlagState, SOURCE_ENV
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.cached_flag_state", lambda: FlagState(True, SOURCE_ENV, "on"))
    from daemon.services.schedule_condition import ConditionDecision
    def _eval(cond):
        return ConditionDecision(decision="fire", observed=1.0, reason="comparison_true", age_s=1.0, detail={})
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.evaluate", _eval)

    from daemon.services.futurer_sweep.writer import (
        Advice, serialize_advice, parse_advice, build_pok_slug, ADVICE_FENCE,
    )
    from daemon.services.futurer_sweep.subjects import Subject
    from daemon.tools.futurer_history import _parse_advice as reader_parse

    # create a real board item so the writer can attach the note
    created = mgr.board_service.create_item(title="t", body_md="b", project_id=dc.SYSTEM_DEFAULT_PROJECT_ID, tags=[], created_by_instance="x")
    item_id = str(created.get("id"))
    subject_id = item_id
    advice = Advice(
        near_future="nf-distinct",
        far_future="ff-distinct",
        quick_win="qw-distinct",
        urgent="ur-distinct",
        can_delay="cd-distinct",
        advantages_and_tradeoffs="at-distinct",
        pick="act",
        confidence="0.72",
    )
    subject = Subject(kind="board-item", id=subject_id, title="t", facts={"status": "todo"}, digest="a" * 64, priority=3)
    block = serialize_advice(
        kind=subject.kind,
        subject_id=subject.id,
        digest=subject.digest,
        batch_id="prev-batch",
        timestamp="2026-01-01T00:00:00+00:00",
        advice=advice,
    )

    from daemon.repositories.job_queue.models import JobItem, AdmissionState
    from sqlmodel import Session
    with Session(eng) as session:
        ji = JobItem(
            job_id="job-1",
            agent_id="futurer",
            agent_dir="agents/futurer[consult]",
            message="m",
            project_id=dc.SYSTEM_DEFAULT_PROJECT_ID,
            admission_state=AdmissionState.DONE.value,
            job_metadata={"trigger": "futurer-sweep-consult", "batch_id": "prev-batch",
                          "subjects": ["board-item|" + subject_id + "|" + "a" * 64],
                          "result_summary": block},
            instance_id=None,
        )
        session.add(ji)
        session.commit()

    calls = {"n": 0}
    async def _deliver(**kwargs):
        calls["n"] += 1
        from daemon.services.futurer_sweep.delivery import DeliveryOutcome, DELIVERED
        return DeliveryOutcome(delivered=True, status=DELIVERED)
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.deliver_to_room", _deliver)

    status = await run_tick(mgr)

    items = (mgr.board_service.list_items(limit=200, with_notes=True) or {}).get("items") or []
    found_note = None
    for it in items:
        for note in (it.get("notes") or []):
            txt = note.get("text") or ""
            if ADVICE_FENCE in txt:
                found_note = txt
    assert found_note is not None
    parsed = parse_advice(found_note)
    assert parsed is not None
    reader_parsed = reader_parse(found_note)
    assert reader_parsed is not None
    assert parsed["near_future"] == "nf-distinct"
    assert parsed["kind"] == "board-item"
    assert parsed["subject"] == subject_id
    assert parsed["digest"] == "a" * 64
    assert build_pok_slug("board-item", subject_id).startswith("futurer-bi-")
    assert calls["n"] >= 1


@pytest.mark.asyncio
async def test_unparseable_result_writes_rejection(tmp_path, monkeypatch):
    mgr, eng = _manager(tmp_path)
    from daemon.services.empress_love import FlagState, SOURCE_ENV
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.cached_flag_state", lambda: FlagState(True, SOURCE_ENV, "on"))
    from daemon.services.schedule_condition import ConditionDecision
    def _eval(cond):
        return ConditionDecision(decision="fire", observed=1.0, reason="comparison_true", age_s=1.0, detail={})
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.evaluate", _eval)

    created = mgr.board_service.create_item(title="t2", body_md="b", project_id=dc.SYSTEM_DEFAULT_PROJECT_ID, tags=[], created_by_instance="x")
    sid2 = str(created.get("id"))
    from daemon.repositories.job_queue.models import JobItem, AdmissionState
    from sqlmodel import Session
    with Session(eng) as session:
        ji = JobItem(
            job_id="job-2",
            agent_id="futurer",
            agent_dir="agents/futurer[consult]",
            message="m",
            project_id=dc.SYSTEM_DEFAULT_PROJECT_ID,
            admission_state=AdmissionState.DONE.value,
            job_metadata={"trigger": "futurer-sweep-consult", "batch_id": "batch-unp",
                          "subjects": ["board-item|" + sid2 + "|" + "b" * 64],
                          "result_summary": "this is not a fence"},
        )
        session.add(ji)
        session.commit()

    await run_tick(mgr)

    from daemon.services.futurer_sweep.writer import ADVICE_FENCE, SWEEP_ADVICE_REJECTED
    items = (mgr.board_service.list_items(limit=200, with_notes=True) or {}).get("items") or []
    has_fence = False
    has_rejection = False
    for it in items:
        for note in (it.get("notes") or []):
            txt = note.get("text") or ""
            if ADVICE_FENCE in txt:
                has_fence = True
            if SWEEP_ADVICE_REJECTED in txt:
                has_rejection = True
    assert has_rejection
    assert not has_fence


@pytest.mark.asyncio
async def test_empty_result_no_checkpointer_does_not_ingest(tmp_path, monkeypatch):
    mgr, eng = _manager(tmp_path)
    from daemon.services.empress_love import FlagState, SOURCE_ENV
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.cached_flag_state", lambda: FlagState(True, SOURCE_ENV, "on"))
    from daemon.services.schedule_condition import ConditionDecision
    def _eval(cond):
        return ConditionDecision(decision="fire", observed=1.0, reason="comparison_true", age_s=1.0, detail={})
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.evaluate", _eval)
    mgr._checkpointer = None

    from daemon.repositories.job_queue.models import JobItem, AdmissionState
    from sqlmodel import Session
    with Session(eng) as session:
        ji = JobItem(
            job_id="job-3",
            agent_id="futurer",
            agent_dir="agents/futurer[consult]",
            message="m",
            project_id=dc.SYSTEM_DEFAULT_PROJECT_ID,
            admission_state=AdmissionState.DONE.value,
            job_metadata={"trigger": "futurer-sweep-consult", "batch_id": "batch-empty",
                          "subjects": ["lane|wi-777|" + "c" * 64],
                          "result_summary": ""},
        )
        session.add(ji)
        session.commit()

    before = len([n for it in (mgr.board_service.list_items(limit=200, with_notes=True) or {}).get("items", []) for n in (it.get("notes") or [])])

    await run_tick(mgr)

    after = len([n for it in (mgr.board_service.list_items(limit=200, with_notes=True) or {}).get("items", []) for n in (it.get("notes") or [])])
    assert before == after, "empty result must not write a note"

    from daemon.repositories.job_queue.models import JobItem as JI
    with Session(eng) as session:
        row = session.get(JI, "job-3")
        from daemon.services.futurer_sweep.writer import serialize_advice, Advice, ADVICE_FENCE
        blk = serialize_advice(kind="lane", subject_id="wi-777", digest="c"*64, batch_id="batch-empty", timestamp="2026-01-01T00:00:00+00:00", advice=Advice(near_future="x"))
        md = dict(row.job_metadata or {})
        md["result_summary"] = blk
        row.job_metadata = md
        session.add(row)
        session.commit()

    await run_tick(mgr)
    items = (mgr.board_service.list_items(limit=200, with_notes=True) or {}).get("items") or []
    found = any(ADVICE_FENCE in (n.get("text") or "") for it in items for n in (it.get("notes") or []))
    assert found


@pytest.mark.asyncio
async def test_fallback_uses_get_last_assistant_message(tmp_path, monkeypatch):
    mgr, eng = _manager(tmp_path)
    from daemon.services.empress_love import FlagState, SOURCE_ENV
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.cached_flag_state", lambda: FlagState(True, SOURCE_ENV, "on"))
    from daemon.services.schedule_condition import ConditionDecision
    def _eval(cond):
        return ConditionDecision(decision="fire", observed=1.0, reason="comparison_true", age_s=1.0, detail={})
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.evaluate", _eval)

    called = {"ids": []}
    async def _glam(checkpointer, instance_id):
        called["ids"].append(instance_id)
        from daemon.services.futurer_sweep.writer import serialize_advice, Advice
        blk = serialize_advice(kind="board-item", subject_id="wi-555", digest="d"*64, batch_id="batch-fb", timestamp="2026-01-01T00:00:00+00:00", advice=Advice(near_future="fb"))
        return blk, "ts"
    monkeypatch.setattr("daemon.services.completion_content.get_last_assistant_message", _glam)

    mgr._checkpointer = MagicMock()

    from daemon.repositories.job_queue.models import JobItem, AdmissionState
    from sqlmodel import Session
    with Session(eng) as session:
        ji = JobItem(
            job_id="job-4",
            agent_id="futurer",
            agent_dir="agents/futurer[consult]",
            message="m",
            project_id=dc.SYSTEM_DEFAULT_PROJECT_ID,
            admission_state=AdmissionState.DONE.value,
            job_metadata={"trigger": "futurer-sweep-consult", "batch_id": "batch-fb",
                          "subjects": ["board-item|wi-555|" + "d" * 64],
                          "result_summary": ""},
            instance_id="inst-xyz",
        )
        session.add(ji)
        session.commit()

    await run_tick(mgr)
    assert "inst-xyz" in called["ids"]
