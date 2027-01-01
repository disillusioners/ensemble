"""Sweep tick tests (re-derived)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, AsyncMock, patch

import pytest
from sqlmodel import SQLModel

from tests.helpers.room_harness import make_room_engine
from tests.unit.services.futurer_sweep.test_subjects import FakeBoardService

import daemon.constants as dc

from daemon.services.futurer_sweep.sweep import run_tick, SweepStatus
from daemon.services.futurer_sweep.delivery import DELIVERED
from daemon.services.futurer_sweep.subjects import select_subjects
from daemon.services.empress_lovely_care import reset_for_tests, FlagState, SOURCE_ENV


@pytest.fixture(autouse=True)
def _delenv_empress_lovely_care(monkeypatch):
    monkeypatch.delenv("Empress_Lovely_Care", raising=False)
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
    from daemon.services.empress_lovely_care import cached_flag_state
    assert cached_flag_state().source == "unreadable"
    # monkeypatch is_empress_lovely_care_enabled to return disabled
    async def _disabled():
        from daemon.services.empress_lovely_care import FlagState, SOURCE_ENV
        return FlagState(False, SOURCE_ENV, "off")
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.is_empress_lovely_care_enabled", _disabled)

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
    # arm flag via cached cache: inject a warm cache by calling is_empress_lovely_care_enabled patched
    async def _enabled():
        from daemon.services.empress_lovely_care import FlagState, SOURCE_ENV
        return FlagState(True, SOURCE_ENV, "on")
    # warm cache manually
    import daemon.services.empress_lovely_care as el
    el._cache = FlagState(True, SOURCE_ENV, "on") if hasattr(el, "_cache") else None
    # set cache via reset then monkeypatch cached_flag_state
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.cached_flag_state", lambda: FlagState(True, SOURCE_ENV, "on"))

    # make condition evaluate to skip: patch parse_condition? Instead patch evaluate to return skip
    from daemon.services.schedule_condition import ConditionDecision
    def _eval(cond):
        return ConditionDecision(decision="skip", observed=5.0, reason="comparison_false", age_s=1.0, detail={})
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.evaluate", _eval)

    # assert condition used is EMPRESS_LOVELY_CARE_SWEEP.condition: patch parse_condition to capture
    captured = {}
    orig_parse = __import__("daemon.services.schedule_condition", fromlist=["parse_condition"]).parse_condition
    def _parse(raw):
        captured["raw"] = raw
        return orig_parse(raw)
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.parse_condition", _parse)

    from daemon.services.system_schedules.registry import EMPRESS_LOVELY_CARE_SWEEP
    status = await run_tick(mgr)
    assert status.status == "DEFERRED_BUSY"
    assert captured.get("raw") == EMPRESS_LOVELY_CARE_SWEEP.condition


@pytest.mark.asyncio
async def test_raising_reader_returns_tick_error(tmp_path, monkeypatch):
    mgr, eng = _manager(tmp_path)
    # arm flag
    from daemon.services.empress_lovely_care import FlagState, SOURCE_ENV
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
    from daemon.services.empress_lovely_care import FlagState, SOURCE_ENV
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.cached_flag_state", lambda: FlagState(True, SOURCE_ENV, "on"))

    from daemon.services.schedule_condition import ConditionDecision
    def _eval(cond):
        return ConditionDecision(decision="fire", observed=1.0, reason="comparison_true", age_s=1.0, detail={})
    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.evaluate", _eval)

    # board has an open item so subjects exist
    mgr.board_service.create_item(title="t", body_md="b", project_id=dc.SYSTEM_DEFAULT_PROJECT_ID, tags=[], created_by_instance="x")

    status = await run_tick(mgr)
    # v0.33.8 RULING 1: DISPATCH_SCHEDULED is ONLY a hand-off. This leg
    # drives the tick with job_queue_service = None, so the consult could
    # not even be ATTEMPTED — the top-level status carries the consult's
    # OWN typed token (CONSULT_DISPATCH_UNAVAILABLE) instead.
    assert status.status == "CONSULT_DISPATCH_UNAVAILABLE"
    assert status.subjects >= 1



@pytest.mark.asyncio
async def test_finished_consult_ingests_board_note(tmp_path, monkeypatch):
    mgr, eng = _manager(tmp_path)
    from daemon.services.empress_lovely_care import FlagState, SOURCE_ENV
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
    from daemon.services.empress_lovely_care import FlagState, SOURCE_ENV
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
    from daemon.services.empress_lovely_care import FlagState, SOURCE_ENV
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
    from daemon.services.empress_lovely_care import FlagState, SOURCE_ENV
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


# ── the WAKE wiring (ari-room rebuild, D-ARR-9) ──────────────────────
#
# The sweep consumer is the hard constraint: the manager owns the room
# chat service and the delivery service, and ``run_tick`` must thread
# BOTH into the delivery leg so the tagged live Ari is woken through the
# delivery lane's seam. These two tests pin the wiring at the sweep
# level (M12) and the strictly-additive degradation (a bare manager).

from daemon.services.futurer_sweep.delivery import DeliveryOutcome


class _BareManager:
    """A manager carrying ONLY the seams the sweep reads — no room
    service and no delivery service (a bare engine / an older daemon)."""

    def __init__(self, eng, board_service):
        self._engine = eng
        self.engine = eng
        self.board_service = board_service
        self._board_service = board_service
        self.job_queue_service = None
        self._job_queue_service = None
        self.project_id = dc.SYSTEM_DEFAULT_PROJECT_ID


def _arm_and_fire(monkeypatch):
    from daemon.services.empress_lovely_care import FlagState, SOURCE_ENV
    monkeypatch.setattr(
        "daemon.services.futurer_sweep.sweep.cached_flag_state",
        lambda: FlagState(True, SOURCE_ENV, "on"),
    )
    from daemon.services.schedule_condition import ConditionDecision

    def _eval(cond):
        return ConditionDecision(
            decision="fire", observed=1.0, reason="comparison_true", age_s=1.0, detail={}
        )

    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.evaluate", _eval)


def _seed_done_consult(eng, *, job_id: str, batch_id: str, subject_id: str):
    """One DONE consult batch carrying a parseable advice block."""
    from daemon.services.futurer_sweep.writer import Advice, serialize_advice
    from daemon.repositories.job_queue.models import JobItem, AdmissionState
    from sqlmodel import Session

    block = serialize_advice(
        kind="board-item",
        subject_id=subject_id,
        digest="a" * 64,
        timestamp="2026-01-01T00:00:00+00:00",
        batch_id=batch_id,
        advice=Advice(near_future="nf", far_future="ff", quick_win="qw", urgent="ur",
                      can_delay="cd", advantages_and_tradeoffs="at", pick="act",
                      confidence="0.7"),
    )
    with Session(eng) as session:
        session.add(
            JobItem(
                job_id=job_id,
                agent_id="futurer",
                agent_dir="agents/futurer[consult]",
                message="m",
                project_id=dc.SYSTEM_DEFAULT_PROJECT_ID,
                admission_state=AdmissionState.DONE.value,
                job_metadata={
                    "trigger": "futurer-sweep-consult",
                    "batch_id": batch_id,
                    "subjects": ["board-item|" + subject_id + "|" + "a" * 64],
                    "result_summary": block,
                },
                instance_id=None,
            )
        )
        session.commit()


@pytest.mark.asyncio
async def test_the_sweep_threads_the_managers_room_and_delivery_services(tmp_path, monkeypatch):
    """M12 (the wiring level): ``run_tick`` passes the manager's
    ``_room_chat_service`` and ``_room_delivery_service`` into
    ``deliver_to_room`` — the delivery leg can reach the seam — and the
    board note is STILL the home of record."""
    mgr, eng = _manager(tmp_path)
    _arm_and_fire(monkeypatch)
    created = mgr.board_service.create_item(
        title="t", body_md="b", project_id=dc.SYSTEM_DEFAULT_PROJECT_ID, tags=[],
        created_by_instance="x",
    )
    subject_id = str(created.get("id"))
    _seed_done_consult(eng, job_id="job-wire", batch_id="batch-wire", subject_id=subject_id)

    room_service = object()
    delivery_service = object()
    mgr._room_chat_service = room_service
    mgr._room_delivery_service = delivery_service

    captured: list[dict] = []

    async def _deliver(**kwargs):
        captured.append(kwargs)
        return DeliveryOutcome(delivered=True, status=DELIVERED, routed=True)

    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.deliver_to_room", _deliver)

    status = await run_tick(mgr)

    # v0.33.8 RULING 1: this leg drives the tick with NO queue service, so
    # the consult could not be ATTEMPTED — the status carries the consult's
    # OWN typed token, not DISPATCH_SCHEDULED (that literal is hand-off
    # only). The delivery assertions below are the leg's subject and are
    # unchanged.
    assert status.status == "CONSULT_DISPATCH_UNAVAILABLE"
    assert status.delivery == DELIVERED
    assert captured, "the delivery leg must have run for the finished consult"
    for kwargs in captured:
        assert kwargs["engine"] is eng
        assert kwargs["room_service"] is room_service
        assert kwargs["delivery_service"] is delivery_service
        assert kwargs["message"], "the room post carries the board note text"

    # The board note stays the HOME OF RECORD (D-ARR-10).
    from daemon.services.futurer_sweep.writer import ADVICE_FENCE
    items = (mgr.board_service.list_items(limit=200, with_notes=True) or {}).get("items") or []
    assert any(
        ADVICE_FENCE in (note.get("text") or "")
        for item in items
        for note in (item.get("notes") or [])
    )


@pytest.mark.asyncio
async def test_a_bare_manager_degrades_to_the_append_only_delivery(tmp_path, monkeypatch):
    """A manager with NO room service and NO delivery service (a bare
    engine, an older daemon) threads ``None`` for both — the delivery
    leg keeps today's append-only behaviour; the tick still completes."""
    eng = _engine(tmp_path)
    from daemon.services.board_service import BoardService
    mgr = _BareManager(eng, BoardService(eng))
    _arm_and_fire(monkeypatch)
    created = mgr.board_service.create_item(
        title="t", body_md="b", project_id=dc.SYSTEM_DEFAULT_PROJECT_ID, tags=[],
        created_by_instance="x",
    )
    subject_id = str(created.get("id"))
    _seed_done_consult(eng, job_id="job-bare", batch_id="batch-bare", subject_id=subject_id)

    captured: list[dict] = []

    async def _deliver(**kwargs):
        captured.append(kwargs)
        return DeliveryOutcome(delivered=True, status=DELIVERED)

    monkeypatch.setattr("daemon.services.futurer_sweep.sweep.deliver_to_room", _deliver)

    status = await run_tick(mgr)
    # v0.33.8 RULING 1: no queue service on the bare manager — the consult
    # could not be ATTEMPTED, so the status carries the consult's OWN typed
    # token (DISPATCH_SCHEDULED is hand-off only).
    assert status.status == "CONSULT_DISPATCH_UNAVAILABLE"
    assert captured
    for kwargs in captured:
        assert kwargs["room_service"] is None
        assert kwargs["delivery_service"] is None


# ── the BOUND READ and the DISPOSITION (the quiet-hour defect) ──────────
#
# The sweep binds its ONLY live subject source — the board — to a scope
# that may not be able to hold a single row, and then reports the
# resulting zero as a QUIET HOUR.  The nodes below pin the cure:
#
# * the READ is bound to the WHOLE board; the WRITE scope is separate;
# * a source that cannot hold a row is UNREADABLE, never a quiet zero;
# * the tick PROPAGATES the selection's disposition — a bare
#   ``NO_SUBJECTS`` is never the whole story;
# * the three stub sources are gone from the live selection;
# * and NO privilege is widened on the way.

#: The plane WRITE verbs — the consult profile must never gain one.
_PLANE_WRITE_PREFIXES = (
    "plane_attach_",
    "plane_complete_",
    "plane_create_",
    "plane_delete_",
    "plane_import_",
    "plane_manage_",
    "plane_modify_",
    "plane_remove_",
    "plane_set_",
    "plane_transition_",
    "plane_unlink_",
    "plane_update_",
    "plane_upload_",
)


def _open_board_items(count: int, *, project_id: str | None) -> list[dict[str, Any]]:
    """``count`` open board rows in the canonical item shape."""
    return [
        {
            "id": "wi-%04d" % index,
            "title": "item %d" % index,
            "status": "todo",
            "priority": 1,
            "project_id": project_id,
            "tags": [],
        }
        for index in range(count)
    ]


@pytest.mark.asyncio
async def test_a_capped_board_read_is_reported_with_its_disposition(tmp_path, monkeypatch):
    """A CAPPED board page is NOT a quiet hour — the tick carries the disposition.

    The manager has NO ``project_id`` (an UNSET mock attribute would be
    truthy and would poison the binding), so the read resolves through the
    fallback.  The board page is capped, so the denominator is UNKNOWN —
    the tick must say so instead of reporting a bare ``NO_SUBJECTS``.
    """
    mgr, eng = _manager(tmp_path)
    _arm_and_fire(monkeypatch)
    mgr.project_id = None
    # 201 open items ⇒ the +1 probe trips at the 200 cap.
    mgr.board_service = FakeBoardService(
        _open_board_items(201, project_id=dc.SYSTEM_DEFAULT_PROJECT_ID)
    )

    status = await run_tick(mgr)

    assert status.status == "NO_SUBJECTS"
    disposition = getattr(status, "disposition", None)
    assert disposition is not None, (
        "the tick must carry the selection's disposition — a capped read is "
        "an UNKNOWN denominator, not a quiet hour"
    )
    assert disposition in (status.detail or ""), (
        "the tick must not report a BARE 'no subjects selected' — the "
        "disposition must appear VERBATIM in the detail"
    )


@pytest.mark.asyncio
async def test_the_board_read_is_bound_to_the_whole_board_not_to_a_scope(tmp_path, monkeypatch):
    """An item NO project-scoped read can see must still be FOUND.

    The item carries ``project_id=None`` — a project-scoped read can
    never see it, and the manager has no ``project_id`` of its own.  The
    READ must be bound to the whole board, so the item is found and the
    tick schedules a consult.
    """
    mgr, eng = _manager(tmp_path)
    _arm_and_fire(monkeypatch)
    mgr.project_id = None
    mgr.board_service.create_item(
        title="unscoped", body_md="b", project_id=None, tags=[],
        created_by_instance="x",
    )

    status = await run_tick(mgr)

    # v0.33.8 RULING 1: this leg drives the tick with NO queue service, so
    # the consult could not be ATTEMPTED — the status carries the consult's
    # OWN typed token. The WHOLE-BOARD-READ assertions below (A4) are the
    # leg's subject and are unchanged: the selection still sees the item no
    # project-scoped read can see.
    assert status.status == "CONSULT_DISPATCH_UNAVAILABLE", (
        "the whole-board read must find an item no project-scoped read can "
        "see (subjects=%d, status=%r)" % (status.subjects, status.status)
    )
    assert status.subjects >= 1
    assert status.consult, "the dispatch leg must report a TYPED consult status"
    assert not status.consult.startswith("CONSULT_DISPATCH_FAILED:"), (
        "the consult status must be TYPED, not an exception blob"
    )


# ── THE v0.33.8 CUT — THE ACCEPTANCE LEGS (the RED phase) ─────────────────
#
# THE KNOWN-GAP PIN that used to live here ("the dispatch leg is reached and
# the consult is UNSTAGED") HELD TODAY'S REFUSAL IN PLACE: the sweep
# hardcodes ``staged_root=None``, so the dispatch failed CLOSED with the
# typed ``CONSULT_BUNDLE_UNSTAGED`` while the tick still reported
# ``DISPATCH_SCHEDULED`` — a STATUS THAT LIES.  The cut replaces the staged
# FILE with the consult JOB ROW, so the pin below is the set of legs that
# must now hold:
#
#   A1  a REFUSED dispatch says so IN THE STATUS (not only in the detail)
#   A2  a dispatch SUCCEEDS with NO bundle file on disk
#   A3  landed / unparseable / refused are genuinely DISTINGUISHABLE
#   A7  the consult message and the job metadata carry NO PATH AT ALL
#
# ⚠️ EVERY leg below is written against the POST-CUT contract, so EVERY one
# of them is RED on the pre-fix tree.  The GREEN lane flips them.


class _FakeQueue:
    """A resolvable background queue."""

    def __init__(self, queue_id: str = "queue-background") -> None:
        self.queue_id = queue_id


class _FakeQueueRepo:
    """The queue-repository seam the dispatcher resolves against."""

    def __init__(self, queue: Any) -> None:
        self._queue = queue

    def get_by_name(self, project_id: str, name: str) -> Any:
        return self._queue


class _WorkingJobQueueService:
    """The background queue RESOLVES and the enqueue SUCCEEDS."""

    def __init__(self) -> None:
        self._queue_repo = _FakeQueueRepo(_FakeQueue())
        self.enqueued: list[dict[str, Any]] = []

    async def enqueue(self, **kwargs: Any) -> Any:
        self.enqueued.append(kwargs)
        return MagicMock(job_id="job-fake")


class _MissingQueueJobQueueService:
    """The background queue CANNOT be resolved — a TYPED refusal."""

    def __init__(self) -> None:
        self._queue_repo = _FakeQueueRepo(None)
        self.enqueued: list[dict[str, Any]] = []

    async def enqueue(self, **kwargs: Any) -> Any:
        self.enqueued.append(kwargs)
        raise AssertionError(
            "the enqueue must never be reached when the queue is missing"
        )


class _RefusingJobQueueService:
    """The background queue RESOLVES but the enqueue is REFUSED."""

    def __init__(self) -> None:
        self._queue_repo = _FakeQueueRepo(_FakeQueue())
        self.enqueued: list[dict[str, Any]] = []

    async def enqueue(self, **kwargs: Any) -> Any:
        self.enqueued.append(kwargs)
        raise RuntimeError("the queue refused the enqueue")


def _notes_of(mgr: Any, item_id: str) -> list[dict[str, Any]]:
    """The notes on ONE board item — the SUBJECT'S OWN item."""
    items = (
        mgr.board_service.list_items(limit=200, with_notes=True) or {}
    ).get("items") or []
    for item in items:
        if str(item.get("id")) == str(item_id):
            return list(item.get("notes") or [])
    return []


def _seed_done_consult_raw(
    eng: Any,
    *,
    job_id: str,
    batch_id: str,
    subject_id: str,
    result_summary: str,
) -> None:
    """One DONE consult batch carrying an ARBITRARY result summary."""
    from daemon.repositories.job_queue.models import JobItem, AdmissionState
    from sqlmodel import Session

    with Session(eng) as session:
        session.add(
            JobItem(
                job_id=job_id,
                agent_id="futurer",
                agent_dir="agents/futurer[consult]",
                message="m",
                project_id=dc.SYSTEM_DEFAULT_PROJECT_ID,
                admission_state=AdmissionState.DONE.value,
                job_metadata={
                    "trigger": "futurer-sweep-consult",
                    "batch_id": batch_id,
                    "subjects": ["board-item|" + subject_id + "|" + "a" * 64],
                    "result_summary": result_summary,
                },
                instance_id=None,
            )
        )
        session.commit()


def _sub_dir(tmp_path: Any, name: str) -> Any:
    """A PRIVATE sub-directory — one engine per branch (never shared)."""
    path = tmp_path / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def _absolute_path_tokens(text: str) -> list[str]:
    """The absolute-path-looking tokens in ``text`` (empty when there are none)."""
    tokens: list[str] = []
    for token in str(text).replace("\n", " ").split():
        cleaned = token.strip(".,;:()[]{}'\"`")
        if cleaned.startswith("/") and len(cleaned) > 1:
            tokens.append(cleaned)
    return tokens


def _all_strings(payload: Any) -> list[str]:
    """Every string inside a nested payload."""
    found: list[str] = []
    if isinstance(payload, str):
        found.append(payload)
    elif isinstance(payload, dict):
        for value in payload.values():
            found.extend(_all_strings(value))
    elif isinstance(payload, (list, tuple, set)):
        for value in payload:
            found.extend(_all_strings(value))
    return found


@pytest.mark.asyncio
async def test_A1a_a_refused_dispatch_says_so_IN_THE_STATUS(tmp_path, monkeypatch):
    """A1 — THE REFUSAL IS IN THE STATUS, not only in the ``detail``.

    The background queue is ABSENT: the dispatch cannot be handed off, so
    the tick must report the CONSULT'S OWN typed token
    (``CONSULT_QUEUE_MISSING``) and name a TYPED reason.

    Pre-fix the tick reported ``status="DISPATCH_SCHEDULED"`` (the status
    LIED) with ``consult="CONSULT_BUNDLE_UNSTAGED"`` => RED on BOTH
    assertions.
    """
    mgr, eng = _manager(tmp_path)
    _arm_and_fire(monkeypatch)
    jobs = _MissingQueueJobQueueService()
    mgr.job_queue_service = jobs
    mgr._job_queue_service = jobs
    mgr.board_service.create_item(
        title="open", body_md="b", project_id=dc.SYSTEM_DEFAULT_PROJECT_ID,
        tags=[], created_by_instance="x",
    )

    status = await run_tick(mgr)

    # v0.33.8 RULING 1: the tick's top-level status CARRIES UP the
    # consult's OWN typed token — there is NO separate refusal literal of
    # the tick's own.
    # This leg's consult outcome is CONSULT_QUEUE_MISSING (the background
    # queue is ABSENT), and that is the literal the status must carry.
    assert status.status == "CONSULT_QUEUE_MISSING", (
        "a dispatch that was never handed off must carry the consult's OWN "
        "typed token IN THE STATUS; got status=%r consult=%r detail=%r"
        % (status.status, status.consult, status.detail)
    )
    assert status.consult in {"CONSULT_QUEUE_MISSING", "CONSULT_ENQUEUE_REFUSED"}, (
        "the refusal must name a TYPED reason; got %r" % (status.consult,)
    )
    # G3 (front-door acceptance point 4): the refusal must STILL be named
    # in the detail — pin BOTH the consult token and its appearance in the
    # detail ("consult=<token>").
    assert status.consult and status.consult in (status.detail or ""), (
        "the detail must still name the typed refusal on a failed-closed "
        "dispatch; got detail=%r" % (status.detail,)
    )


@pytest.mark.asyncio
async def test_A1b_a_refused_enqueue_says_so_IN_THE_STATUS(tmp_path, monkeypatch):
    """A1 — THE REFUSAL IS IN THE STATUS when the ENQUEUE is refused.

    The queue RESOLVES but the enqueue raises: the dispatch was attempted
    and refused, so the tick must report the CONSULT'S OWN typed token
    (``CONSULT_ENQUEUE_REFUSED``) and the refusal must be visible as a
    TYPED reason (never an exception blob).

    Pre-fix the enqueue was never even REACHED (the bundle refused first),
    so ``consult`` was ``CONSULT_BUNDLE_UNSTAGED`` and the status lied =>
    RED.
    """
    mgr, eng = _manager(tmp_path)
    _arm_and_fire(monkeypatch)
    jobs = _RefusingJobQueueService()
    mgr.job_queue_service = jobs
    mgr._job_queue_service = jobs
    mgr.board_service.create_item(
        title="open", body_md="b", project_id=dc.SYSTEM_DEFAULT_PROJECT_ID,
        tags=[], created_by_instance="x",
    )

    status = await run_tick(mgr)

    # v0.33.8 RULING 1: this leg's consult outcome is CONSULT_ENQUEUE_REFUSED
    # (the queue RESOLVES but the enqueue raises) — that typed token is what
    # the top-level status must carry (there is NO separate refusal literal
    # of the tick's own).
    assert status.status == "CONSULT_ENQUEUE_REFUSED", (
        "a refused enqueue must carry the consult's OWN typed token IN THE "
        "STATUS; got status=%r consult=%r detail=%r"
        % (status.status, status.consult, status.detail)
    )
    assert status.consult in {"CONSULT_QUEUE_MISSING", "CONSULT_ENQUEUE_REFUSED"}, (
        "the refusal must name a TYPED reason; got %r" % (status.consult,)
    )
    # G3 (front-door acceptance point 4): the refusal must STILL be named
    # in the detail — pin BOTH the consult token and its appearance in the
    # detail ("consult=<token>").
    assert status.consult and status.consult in (status.detail or ""), (
        "the detail must still name the typed refusal on a failed-closed "
        "dispatch; got detail=%r" % (status.detail,)
    )
    assert jobs.enqueued, (
        "the enqueue must have been ATTEMPTED — a refusal the tick never "
        "reached is not a refusal the tick can report"
    )


@pytest.mark.asyncio
async def test_A2_the_dispatch_succeeds_WITH_NO_BUNDLE_FILE(tmp_path, monkeypatch):
    """A2 — A DISPATCH SUCCEEDS WITHOUT A BUNDLE FILE.

    With a working queue and one open board item the consult must be
    HANDED OFF: ``status="DISPATCH_SCHEDULED"`` and a TYPED, non-refusal
    consult status.

    Pre-fix the dispatch failed closed (``consult="CONSULT_BUNDLE_UNSTAGED"``)
    and the queue was never touched => RED.
    """
    mgr, eng = _manager(tmp_path)
    _arm_and_fire(monkeypatch)
    jobs = _WorkingJobQueueService()
    mgr.job_queue_service = jobs
    mgr._job_queue_service = jobs
    mgr.board_service.create_item(
        title="open", body_md="b", project_id=dc.SYSTEM_DEFAULT_PROJECT_ID,
        tags=[], created_by_instance="x",
    )

    status = await run_tick(mgr)

    assert status.status == "DISPATCH_SCHEDULED", (
        "a handed-off dispatch must report DISPATCH_SCHEDULED; got %r "
        "(consult=%r)" % (status.status, status.consult)
    )
    assert status.consult in {"ENQUEUED", "CONSULT_DISPATCH_SCHEDULED"}, (
        "the consult must carry a NON-refusal, TYPED status; got %r"
        % (status.consult,)
    )
    assert jobs.enqueued, "the consult row must have been handed to the queue"
    assert (status.consult or "") in (status.detail or ""), (
        "the detail must carry the consult status verbatim"
    )


async def _drive_landed(tmp_path: Any, monkeypatch: Any, *, tag: str):
    """A LANDED consult: a well-formed advice block for ONE subject."""
    mgr, eng = _manager(tmp_path)
    _arm_and_fire(monkeypatch)
    jobs = _WorkingJobQueueService()
    mgr.job_queue_service = jobs
    mgr._job_queue_service = jobs
    subject_id = str(
        mgr.board_service.create_item(
            title="a3-%s" % tag, body_md="b",
            project_id=dc.SYSTEM_DEFAULT_PROJECT_ID, tags=[],
            created_by_instance="x",
        ).get("id")
    )
    _seed_done_consult(
        eng,
        job_id="job-a3-%s" % tag,
        batch_id="batch-a3-%s" % tag,
        subject_id=subject_id,
    )
    status = await run_tick(mgr)
    return status, _notes_of(mgr, subject_id)


async def _drive_unparseable(tmp_path: Any, monkeypatch: Any, *, tag: str):
    """An UNPARSEABLE consult: the advice block is not a block."""
    mgr, eng = _manager(tmp_path)
    _arm_and_fire(monkeypatch)
    jobs = _WorkingJobQueueService()
    mgr.job_queue_service = jobs
    mgr._job_queue_service = jobs
    subject_id = str(
        mgr.board_service.create_item(
            title="a3-%s" % tag, body_md="b",
            project_id=dc.SYSTEM_DEFAULT_PROJECT_ID, tags=[],
            created_by_instance="x",
        ).get("id")
    )
    _seed_done_consult_raw(
        eng,
        job_id="job-a3-%s" % tag,
        batch_id="batch-a3-%s" % tag,
        subject_id=subject_id,
        result_summary="this is not a fenced advice block",
    )
    status = await run_tick(mgr)
    return status, _notes_of(mgr, subject_id)


async def _drive_refused(tmp_path: Any, monkeypatch: Any, *, tag: str):
    """A REFUSED dispatch: the background queue is missing."""
    mgr, eng = _manager(tmp_path)
    _arm_and_fire(monkeypatch)
    jobs = _MissingQueueJobQueueService()
    mgr.job_queue_service = jobs
    mgr._job_queue_service = jobs
    subject_id = str(
        mgr.board_service.create_item(
            title="a3-%s" % tag, body_md="b",
            project_id=dc.SYSTEM_DEFAULT_PROJECT_ID, tags=[],
            created_by_instance="x",
        ).get("id")
    )
    status = await run_tick(mgr)
    return status, _notes_of(mgr, subject_id)


@pytest.mark.asyncio
async def test_A3_landed_advice_lands_a_FENCE_NOTE_on_the_subjects_own_item(
    tmp_path, monkeypatch
):
    """A3 (LANDED) — a well-formed advice block LANDS a fence note.

    The note must exist on the SUBJECT'S OWN item and carry the advice
    fence; the tick's status must say the dispatch was SCHEDULED.
    """
    from daemon.services.futurer_sweep.writer import ADVICE_FENCE

    status, notes = await _drive_landed(
        _sub_dir(tmp_path, "landed"), monkeypatch, tag="landed"
    )

    assert notes, "the landed advice must land a note on the subject's item"
    assert any(ADVICE_FENCE in (note.get("text") or "") for note in notes), (
        "the landed note must carry the advice fence (%r)" % (ADVICE_FENCE,)
    )
    assert status.status == "DISPATCH_SCHEDULED", (
        "the dispatch of the next batch must be SCHEDULED; got %r"
        % (status.status,)
    )
    assert status.consult in {"ENQUEUED", "CONSULT_DISPATCH_SCHEDULED"}, (
        "the consult must carry a NON-refusal status; got %r" % (status.consult,)
    )


@pytest.mark.asyncio
async def test_A3_unparseable_advice_is_REJECTED_and_lands_no_fence_note(
    tmp_path, monkeypatch
):
    """A3 (UNPARSEABLE) — a broken advice block is REJECTED, never landed.

    No advice-fence note may exist on the subject's item; the ingest
    outcome must be the typed ``SWEEP_ADVICE_REJECTED``.
    """
    from daemon.services.futurer_sweep.writer import ADVICE_FENCE, SWEEP_ADVICE_REJECTED

    status, notes = await _drive_unparseable(
        _sub_dir(tmp_path, "unparseable"), monkeypatch, tag="unparseable"
    )

    assert not any(ADVICE_FENCE in (note.get("text") or "") for note in notes), (
        "an unparseable advice must NEVER land an advice-fence note"
    )
    assert any(SWEEP_ADVICE_REJECTED in (note.get("text") or "") for note in notes), (
        "the ingest outcome must be the typed %r" % (SWEEP_ADVICE_REJECTED,)
    )
    assert status.status == "DISPATCH_SCHEDULED", (
        "the dispatch of the next batch must be SCHEDULED; got %r"
        % (status.status,)
    )


@pytest.mark.asyncio
async def test_A3_a_REFUSED_dispatch_lands_no_advice_note_at_all(tmp_path, monkeypatch):
    """A3 (REFUSED) — a refused dispatch lands NOTHING and says so.

    The status must carry the CONSULT'S OWN typed token
    (``CONSULT_QUEUE_MISSING``) and the subject's item must carry NO
    advice-fence note.
    """
    from daemon.services.futurer_sweep.writer import ADVICE_FENCE

    status, notes = await _drive_refused(
        _sub_dir(tmp_path, "refused"), monkeypatch, tag="refused"
    )

    # v0.33.8 RULING 1: the missing-queue driver's consult outcome is
    # CONSULT_QUEUE_MISSING — the top-level status carries THAT token
    # (there is NO separate refusal literal of the tick's own).
    assert status.status == "CONSULT_QUEUE_MISSING", (
        "a refused dispatch must carry the consult's OWN typed token IN THE "
        "STATUS; got %r (consult=%r)" % (status.status, status.consult)
    )
    assert status.consult in {"CONSULT_QUEUE_MISSING", "CONSULT_ENQUEUE_REFUSED"}, (
        "the refusal must name a TYPED reason; got %r" % (status.consult,)
    )
    assert not any(ADVICE_FENCE in (note.get("text") or "") for note in notes), (
        "a refused dispatch must land NO advice-fence note"
    )
    assert not notes, (
        "a refused dispatch must land NO note at all on the subject's item; "
        "got %r" % ([note.get("text") for note in notes],)
    )


@pytest.mark.asyncio
async def test_A3_the_three_branches_are_GENUINELY_distinguishable(tmp_path, monkeypatch):
    """A3 — THE "PROVES NOTHING" GUARD.

    LANDED, UNPARSEABLE and REFUSED must assert DIFFERENT literals AND
    DIFFERENT note presence.  A test that cannot separate them proves
    nothing — this node is the separation proof:

    * LANDED       -> status DISPATCH_SCHEDULED, an ADVICE-FENCE note PRESENT
    * UNPARSEABLE  -> status DISPATCH_SCHEDULED, a REJECTION note PRESENT,
                      NO advice-fence note
    * REFUSED      -> the consult's OWN typed refusal token IN THE STATUS
                      (v0.33.8 RULING 1 — there is NO separate refusal
                      literal of the tick's own), NO note at all
    """
    from daemon.services.futurer_sweep.writer import ADVICE_FENCE, SWEEP_ADVICE_REJECTED

    landed_status, landed_notes = await _drive_landed(
        _sub_dir(tmp_path, "d-landed"), monkeypatch, tag="d-landed"
    )
    unp_status, unp_notes = await _drive_unparseable(
        _sub_dir(tmp_path, "d-unparseable"), monkeypatch, tag="d-unparseable"
    )
    ref_status, ref_notes = await _drive_refused(
        _sub_dir(tmp_path, "d-refused"), monkeypatch, tag="d-refused"
    )

    landed_fence = any(ADVICE_FENCE in (n.get("text") or "") for n in landed_notes)
    unp_fence = any(ADVICE_FENCE in (n.get("text") or "") for n in unp_notes)
    ref_fence = any(ADVICE_FENCE in (n.get("text") or "") for n in ref_notes)
    unp_rejected = any(
        SWEEP_ADVICE_REJECTED in (n.get("text") or "") for n in unp_notes
    )

    assert landed_fence is True, "the LANDED branch must land a fence note"
    assert unp_fence is False, "the UNPARSEABLE branch must land NO fence note"
    assert ref_fence is False, "the REFUSED branch must land NO fence note"
    assert unp_rejected is True, "the UNPARSEABLE branch must land a rejection"
    assert landed_status.status != ref_status.status, (
        "the LANDED and REFUSED branches must assert DIFFERENT status literals "
        "(%r vs %r)" % (landed_status.status, ref_status.status)
    )
    assert landed_status.status == "DISPATCH_SCHEDULED"
    # v0.33.8 RULING 1: the refused branch carries ITS OWN consult token —
    # the missing-queue driver's outcome is CONSULT_QUEUE_MISSING.
    assert ref_status.status == "CONSULT_QUEUE_MISSING", (
        "the REFUSED branch must carry the consult's OWN typed token; got %r "
        "(consult=%r)" % (ref_status.status, ref_status.consult)
    )
    assert bool(landed_notes) != bool(ref_notes), (
        "the LANDED and REFUSED branches must differ in NOTE PRESENCE "
        "(%d notes vs %d)" % (len(landed_notes), len(ref_notes))
    )
    assert unp_status.status == landed_status.status, (
        "both landed branches dispatch the next batch the same way"
    )


@pytest.mark.asyncio
async def test_A7_the_consult_carries_NO_filesystem_path_at_all(tmp_path):
    """A7 — NO PATH AT ALL: the message and the job metadata name NO path.

    The cut replaces the staged FILE with the job row, so the consult
    message must not name a bundle path at all — no ``futurer-sweep/``
    sub-path, no absolute path, no staged-root prefix — and no bundle file
    may be created under a staged root.

    Pre-fix the dispatcher stages the facts and puts the RELATIVE path in
    the message ("The full fact set is staged at: futurer-sweep/<batch>.json")
    => RED.
    """
    import inspect

    from daemon.services.futurer_sweep.consult import ConsultDispatcher
    from daemon.services.futurer_sweep.subjects import Subject

    jobs = _WorkingJobQueueService()
    kwargs: dict[str, Any] = {}
    params = inspect.signature(ConsultDispatcher.__init__).parameters
    if "project_id" in params:
        kwargs["project_id"] = "p-a7"
    if "staged_root" in params:
        # PRE-FIX ONLY: the constructor still accepts a staged root and the
        # pre-fix dispatcher stages the bundle into it.  Post-fix the
        # parameter is gone and this branch is skipped — the assertions
        # below then hold by construction.
        kwargs["staged_root"] = str(tmp_path)
    dispatcher = ConsultDispatcher(jobs, **kwargs)
    subject = Subject(
        kind="board-item",
        id="wi-a7000001",
        title="a7 subject",
        facts={"status": "todo"},
        digest="e" * 64,
        priority=1,
    )

    outcome = await dispatcher.enqueue(
        [subject], batch_id="batch-a7", timestamp="2026-01-01T00:00:00+00:00"
    )

    assert outcome.status == "ENQUEUED", (
        "the dispatch must have been handed off; got %r" % (outcome.status,)
    )
    assert jobs.enqueued, "the consult row must have been written"
    captured = jobs.enqueued[0]
    message = str(captured.get("message") or "")
    metadata = captured.get("metadata") or {}

    assert "futurer-sweep/" not in message, (
        "the consult message must not name a bundle path: %r" % (message,)
    )
    assert "futurer-sweep/" not in json.dumps(metadata, default=str), (
        "the consult job metadata must not name a bundle path"
    )
    assert str(tmp_path) not in message, (
        "the consult message must carry no staged-root prefix: %r" % (message,)
    )
    assert str(tmp_path) not in json.dumps(metadata, default=str), (
        "the consult job metadata must carry no staged-root prefix"
    )
    assert not _absolute_path_tokens(message), (
        "the consult message must carry no absolute path: %r"
        % (_absolute_path_tokens(message),)
    )
    for value in _all_strings(metadata):
        assert not _absolute_path_tokens(value), (
            "the consult job metadata must carry no absolute path: %r" % (value,)
        )
    assert not (tmp_path / "futurer-sweep").exists(), (
        "no bundle file may be written under a staged root"
    )


@pytest.mark.asyncio
async def test_the_tick_hands_no_silent_empty_source_to_the_selector(tmp_path, monkeypatch):
    """NO source may report an empty AND complete AND error-free read.

    A source that fabricates a COMPLETE read of an EMPTY population turns
    "I read nothing" into "there was nothing to do".  The live selection
    must not carry the stubbed ``mission`` / ``anomaly`` / ``lane``
    sources, and no source may report a silent empty.
    """
    import daemon.services.futurer_sweep.sweep as sweep_module

    mgr, eng = _manager(tmp_path)
    _arm_and_fire(monkeypatch)
    # The board MUST hold at least one OPEN item — otherwise the board
    # read is itself empty and the assertion below would be vacuous.
    mgr.board_service.create_item(
        title="open", body_md="b", project_id=dc.SYSTEM_DEFAULT_PROJECT_ID,
        tags=[], created_by_instance="x",
    )

    captured: list[list[Any]] = []
    real_select = sweep_module.select_subjects

    def _capture(sources, **kwargs):
        captured.append(list(sources))
        return real_select(sources, **kwargs)

    monkeypatch.setattr(sweep_module, "select_subjects", _capture)

    await run_tick(mgr)

    assert captured, "the tick must hand its sources to the selector"
    sources = captured[0]
    for source in sources:
        kind = getattr(source, "kind", None)
        assert kind not in ("mission", "anomaly", "lane"), (
            "the stubbed %r source must not be in the live selection" % kind
        )
    for source in sources:
        read = source.read()
        silent_empty = (
            not read.rows and read.complete is True and read.error is None
        )
        assert not silent_empty, (
            "source %r reported an EMPTY and COMPLETE and ERROR-FREE read — "
            "a fabricated complete read of an empty population"
            % getattr(source, "kind", None)
        )


@pytest.mark.asyncio
async def test_the_consult_dispatch_widens_no_privilege(tmp_path, monkeypatch):
    """NO tools override, NO new privileged category, and the grant is unchanged.

    The consult dispatch is a daemon-side read of the board; it must add
    NO privilege seam: the dispatcher is constructed with no tools
    override, ``futurer-history`` stays a NON-privileged category, and
    the consult profile keeps exactly its bounded READ grant.
    """
    import daemon.services.futurer_sweep.sweep as sweep_module

    mgr, eng = _manager(tmp_path)
    _arm_and_fire(monkeypatch)
    mgr.job_queue_service = MagicMock()
    mgr._job_queue_service = mgr.job_queue_service
    mgr.board_service.create_item(
        title="open", body_md="b", project_id=dc.SYSTEM_DEFAULT_PROJECT_ID,
        tags=[], created_by_instance="x",
    )

    captured: list[dict[str, Any]] = []
    real_dispatcher = sweep_module.ConsultDispatcher

    class _SpyDispatcher(real_dispatcher):
        def __init__(self, *args, **kwargs):
            captured.append(dict(kwargs))
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(sweep_module, "ConsultDispatcher", _SpyDispatcher)

    status = await run_tick(mgr)

    # The MagicMock queue RESOLVES but its ``enqueue`` is not awaitable, so
    # the enqueue is REFUSED — and v0.33.8 RULING 1 says the tick's
    # top-level status CARRIES UP the consult's OWN typed token
    # (CONSULT_ENQUEUE_REFUSED for this leg); there is NO separate refusal
    # literal of the tick's own.
    assert status.status == "CONSULT_ENQUEUE_REFUSED", (
        "a refused enqueue must carry the consult's OWN typed token IN THE "
        "STATUS; got %r (consult=%r)"
        % (status.status, status.consult)
    )
    assert captured, "the dispatcher must have been constructed"
    for kwargs in captured:
        assert "tools" not in kwargs, (
            "the consult dispatch must add NO tools override"
        )
        assert "tool_overrides" not in kwargs, (
            "the consult dispatch must add NO tools override"
        )

    from daemon.tools._tool_registry import PRIVILEGED_TOOL_CATEGORIES

    assert "futurer-history" not in PRIVILEGED_TOOL_CATEGORIES, (
        "the futurer-history category must stay NON-privileged"
    )

    meta_path = (
        Path(__file__).resolve().parents[4] / "agents" / "futurer[consult]" / "meta.json"
    )
    assert meta_path.exists(), "the futurer consult profile must exist: %s" % meta_path
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    allow = list(meta["tools"]["allow"])
    for required in ("board_get", "board_list", "futurer_history_read"):
        assert required in allow, "the consult profile must keep %r" % required
    plane_allows = [name for name in allow if name.startswith("plane_")]
    assert plane_allows, "the consult profile must keep the bounded plane READS"
    for name in plane_allows:
        assert not name.startswith(_PLANE_WRITE_PREFIXES), (
            "the consult profile must not gain the plane WRITE verb %r" % name
        )


@pytest.mark.asyncio
async def test_a_capped_board_read_names_the_cap_in_the_tick_detail(tmp_path, monkeypatch):
    """The tick's detail must NAME the census reason, not only the disposition.

    A capped page is an UNKNOWN denominator, and ``DISPOSITION_UNREADABLE``
    says HOW the tick failed to count but not WHY.  The tick's detail must
    carry the census reason itself — the 200 cap — so the operator reading
    the tick does not have to reverse-engineer the disposition.
    """
    mgr, eng = _manager(tmp_path)
    _arm_and_fire(monkeypatch)
    mgr.project_id = None
    mgr.board_service = FakeBoardService(
        _open_board_items(201, project_id=dc.SYSTEM_DEFAULT_PROJECT_ID)
    )

    status = await run_tick(mgr)

    assert "board list capped at 200" in (status.detail or ""), (
        "the tick's detail must name the census reason (the 200 cap): %r"
        % (status.detail,)
    )


# ---------------------------------------------------------------------------
# A1c — THE FRONT DOOR'S EXACT CASE: consult == CONSULT_BUNDLE_UNSTAGED
# ---------------------------------------------------------------------------


class _UnattachableSubject:
    """A subject whose ``facts`` cannot be read.

    THE REAL ATTACH-FAILURE TRIGGER.  The consult's evidence bundle is
    attached by building ``metadata["bundle"]`` from the subjects
    (``daemon/services/futurer_sweep/consult.py``); a subject whose
    ``facts`` raise makes that build fail, and the dispatcher returns
    ``ConsultOutcome(status=CONSULT_BUNDLE_UNSTAGED, ...)`` — the front
    door's EXACT measured case.  No dispatcher is stubbed: the PRODUCTION
    dispatcher runs and produces the outcome.
    """

    kind = "board-item"
    id = "wi-unattachable"
    title = "an unattachable subject"
    digest = "a" * 64
    priority = 3

    @property
    def facts(self) -> dict:
        raise RuntimeError("the facts of this subject cannot be read")


@pytest.mark.asyncio
async def test_A1c_an_unstaged_bundle_carries_its_own_token_IN_THE_STATUS(
    tmp_path, monkeypatch
):
    """A1c — ``CONSULT_BUNDLE_UNSTAGED`` IS the top-level status.

    THE FRONT DOOR'S EXACT MEASURED CASE.  The bundle could not be
    attached to the consult row, so the consult's own typed token is
    ``CONSULT_BUNDLE_UNSTAGED`` — and that token must be what the
    TOP-LEVEL status reports, so a reader keying on ``status`` alone can
    never read a failed-closed dispatch as a scheduled one.

    The DRIVER is the REAL attach-failure site: the production dispatcher
    builds the bundle from the subjects and a subject whose ``facts``
    raise makes that build fail, so the outcome is produced by PRODUCTION
    code (``consult.py``'s ``ConsultOutcome(status=CONSULT_BUNDLE_UNSTAGED,
    ...)``) — not by a stubbed dispatcher.

    The CONTRAST is in THIS SAME TEST: the success case must still report
    ``DISPATCH_SCHEDULED``, so the fix cannot have flattened the two
    cases into one.
    """
    from daemon.services.futurer_sweep.subjects import SelectionResult

    mgr, eng = _manager(tmp_path)
    _arm_and_fire(monkeypatch)
    jobs = _WorkingJobQueueService()
    mgr.job_queue_service = jobs
    mgr._job_queue_service = jobs
    mgr.board_service.create_item(
        title="open", body_md="b", project_id=dc.SYSTEM_DEFAULT_PROJECT_ID,
        tags=[], created_by_instance="x",
    )

    # The subject selection yields the UNATTACHABLE subject — the real
    # attach-failure trigger.
    real_select = select_subjects

    def _select_unattachable(sources, **kwargs):
        return SelectionResult(
            subjects=[_UnattachableSubject()], census=[], disposition=None
        )

    monkeypatch.setattr(
        "daemon.services.futurer_sweep.sweep.select_subjects",
        _select_unattachable,
    )

    status = await run_tick(mgr)

    # (a) The TOP-LEVEL status IS the consult's own token — and it is
    # NOT the hand-off literal.
    assert status.status == "CONSULT_BUNDLE_UNSTAGED", (
        "a consult whose bundle could not be attached must report its OWN "
        "typed token IN THE STATUS; got status=%r consult=%r detail=%r"
        % (status.status, status.consult, status.detail)
    )
    assert status.status != "DISPATCH_SCHEDULED", (
        "a failed-closed dispatch must NEVER report DISPATCH_SCHEDULED; "
        "got %r" % (status.status,)
    )
    # (b) The consult field names the same token.
    assert status.consult == "CONSULT_BUNDLE_UNSTAGED", (
        "the consult's own typed token must be carried; got %r"
        % (status.consult,)
    )
    # (c) The DETAIL still names the precise reason — the token is not
    # lost by being promoted to the status.
    assert "CONSULT_BUNDLE_UNSTAGED" in (status.detail or ""), (
        "the detail must still carry the precise reason; got %r"
        % (status.detail,)
    )

    # (d) THE CONTRAST — the SUCCESS case must still report the hand-off
    # literal.  The two cases must stay distinguishable.
    monkeypatch.setattr(
        "daemon.services.futurer_sweep.sweep.select_subjects", real_select
    )
    ok_mgr, ok_eng = _manager(tmp_path)
    _arm_and_fire(monkeypatch)
    ok_jobs = _WorkingJobQueueService()
    ok_mgr.job_queue_service = ok_jobs
    ok_mgr._job_queue_service = ok_jobs
    ok_mgr.board_service.create_item(
        title="open", body_md="b", project_id=dc.SYSTEM_DEFAULT_PROJECT_ID,
        tags=[], created_by_instance="x",
    )

    ok_status = await run_tick(ok_mgr)

    assert ok_status.status == "DISPATCH_SCHEDULED", (
        "a handed-off dispatch must still report DISPATCH_SCHEDULED; got %r "
        "(consult=%r)" % (ok_status.status, ok_status.consult)
    )
    assert ok_status.status != "CONSULT_BUNDLE_UNSTAGED", (
        "the success case must NOT be flattened into the failure token; "
        "got %r" % (ok_status.status,)
    )
