"""A1-A4 acceptance tests for the F10 drift-reconciler receipt-semantics fix."""

import json
import asyncio
import contextlib
import re
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import text
from sqlmodel import Session as SQLModelSession

from daemon.constants import (
    LIVE_TASK_STATE_GONE,
    LIVE_TASK_STATE_UNKNOWN,
    OWNER_RESOLVABLE_NOT_FOUND,
    OWNER_RESOLVABLE_RESOLVED,
    RECONCILER_ACTOR,
    RECONCILIATION_RESERVED_KEY,
)
from daemon.repositories.instance.models import Instance, InstanceStatus
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.repositories.job_queue.models import AdmissionState
from daemon.repositories.job_queue.repository import JobRepository
from daemon.repositories.task.models import Task, TaskStatus
from daemon.repositories.task.repository import TaskRepository
from daemon.services.job_recovery_service import JobRecoveryService
from daemon.services.mission_resolver import MissionResolver
from daemon.services.stale_task_recovery import StaleTaskRecovery
from daemon.services.work_resolver import (
    WorkRecord,
    WorkResolverService,
    _parse_task_reconciliation,
    _parse_task_result_summary,
)


@pytest.fixture
def task_repository(engine):
    return TaskRepository(engine)


@contextlib.contextmanager
def _capture_selects(engine):
    """Capture the SELECT statements issued inside the block.

    W-1's budget assertion needs the ACTUAL statements, not a proxy:
    the batch shape is ``... FROM task WHERE task.work_id IN (...)`` and
    the forbidden per-row shape is ``... FROM task WHERE task.id = ?``.
    """
    from sqlalchemy import event

    stmts: list[str] = []

    def _before(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            stmts.append(statement)

    event.listen(engine, "before_cursor_execute", _before)
    try:
        yield stmts
    finally:
        event.remove(engine, "before_cursor_execute", _before)


#: A complete, NORMALISED reconciliation block — the shape the receipt
#: surfaces. Used wherever a test needs a block without driving the
#: reconciler (the serializer pin, the summary-mutation leg).
_SAMPLE_BLOCK = {
    "reconciled": True,
    "completed_by": RECONCILER_ACTOR,
    "live_task_id": 1,
    "live_task_status_at_reconciliation": "running",
    "live_task_status_now": "completed",
    "live_task_present_now": True,
    "owner_job_id": "w1",
    "owner_instance_id": "i1",
    "owner_resolvable": "resolved",
    "reason": "r",
    "measurement_recovered": False,
    "measurement_recovered_at_reconciliation": False,
    "measurement": None,
    "measurement_source": "none",
}


def _real_job_response(reconciliation=None, **overrides):
    """Build a REAL ``JobResponse`` — the wire serializer must be driven.

    A stub cannot own the fix's class. The headline bug was in the
    model's CUSTOM ``@model_serializer``: the model carried the
    reconciliation fields but the serializer never emitted them, so the
    block never reached the wire — and a suite that only read
    ATTRIBUTES still passed (a decorative pin). Every acceptance
    surface therefore drives the real model, whose ``model_dump`` /
    ``model_dump_json`` are the actual wire forms.
    """
    from daemon.routers.schemas import JobResponse

    payload = {
        "job_id": "job-f10",
        "status": "completed",
        "priority": 5,
        "agent_id": "developer",
        "agent_dir": "agents/developer",
        "created_at": "2026-06-15T12:00:00+00:00",
        "admission_state": "done",
        "reconciliation": reconciliation,
        "reconciliation_block": reconciliation,
        "drift_reconciliation": reconciliation,
    }
    payload.update(overrides)
    return JobResponse(**payload)


class _TaskStub:
    """Duck-typed stand-in for the Task row attributes the parser reads.

    The parser reads ``result`` / ``id`` / ``status`` / ``work_id`` /
    ``instance_id`` — this stub carries exactly those, so the parser
    can be driven with a payload the tests control (no DB write).
    """

    def __init__(self, *, id, work_id, status, instance_id, result):
        self.id = id
        self.work_id = work_id
        self.status = status
        self.instance_id = instance_id
        self.result = result


def _a1_assertions(
    task_after, wr, resp, task_id, job_id,
    repository=None, instance_repo=None,
):
    """A1 assertion helper — the SINGLE source of truth for A1.

    ``test_A1_live_case`` calls THIS (no parallel inline copy), and the
    mutation proof calls the SAME helper — so a broken extractor makes
    A1 itself go RED, not a shadow copy of it.

    Covers: the EMPTY (never bookkeeping) summary, the stored reserved
    key + block fields, RR3 owner resolvability, and the block's
    presence on the assembled WorkRecord + JobResponse.
    """
    # ── 1. the receipt's summary is EMPTY, never the bookkeeping JSON ──
    # Called through the MODULE so a monkeypatch of
    # ``work_resolver._parse_task_result_summary`` is observed here
    # (the mutation leg relies on it).
    import daemon.services.work_resolver as _wrmod
    rs = _wrmod._parse_task_result_summary(task_after)
    assert rs == "", f"reconciler result_summary must be empty, got {rs!r}"
    assert RECONCILER_ACTOR not in (rs or "")
    assert "reconciled" not in (rs or "")

    # ── 2. the stored payload carries the reserved key + the block ──
    parsed = json.loads(task_after.result)
    block = parsed.get(RECONCILIATION_RESERVED_KEY)
    assert isinstance(block, dict), f"no block: {parsed}"
    assert block["reconciled"] is True
    assert block["completed_by"] == RECONCILER_ACTOR
    assert block["live_task_id"] == task_id
    assert block["live_task_status_at_reconciliation"] == TaskStatus.RUNNING.value
    assert block["measurement_recovered"] is False
    assert block["owner_job_id"] == job_id
    assert block["owner_instance_id"] is not None
    assert isinstance(block["reason"], str)

    # ── 3. RR3 — the owner resolves to a REAL lane ──
    if repository is not None:
        job = repository.get(block["owner_job_id"])
        assert job is not None, (
            "RR3: owner_job_id must resolve to a real JobItem. "
            f"Got {block['owner_job_id']!r}"
        )
    if instance_repo is not None and repository is not None:
        mission = MissionResolver(instance_repo, repository).resolve(
            block["owner_instance_id"]
        )
        assert mission is not None, (
            "RR3: owner_instance_id must resolve to a mission record. "
            f"Got {block['owner_instance_id']!r}"
        )
    assert block["owner_job_id"] != RECONCILER_ACTOR

    # ── 4. the block reaches the ASSEMBLED receipt surfaces ──
    assert wr is not None
    assert wr.reconciliation is not None, "reconciliation missing from WorkRecord"
    assert wr.reconciliation["live_task_id"] == task_id
    assert resp is not None
    assert resp.reconciliation is not None, "reconciliation missing from JobResponse"
    assert resp.reconciliation["live_task_id"] == task_id
    assert resp.reconciliation["live_task_status_at_reconciliation"] == (
        TaskStatus.RUNNING.value
    )

    # ── 4b. W-1: the block must survive the WIRE serializer ──
    # ``JobResponse`` carries a CUSTOM ``@model_serializer`` that emits
    # an explicit dict. A model FIELD is therefore NOT enough: unless
    # the serializer emits the key, it never reaches the wire. This
    # assertion is what puts the serializer inside the fix's CLASS —
    # without it the suite passes with the serializer dropping the
    # reconciliation keys (a decorative pin).
    _dumped = resp.model_dump()
    assert "reconciliation" in _dumped, (
        "W-1: the reconciliation block must survive the JobResponse "
        "SERIALIZER — 'reconciliation' is absent from the serialized "
        "payload. A model field the custom serializer omits never "
        f"reaches the wire. Serialized keys: {sorted(_dumped)}"
    )
    for _key in ("reconciliation", "reconciliation_block",
                 "drift_reconciliation"):
        assert _key in _dumped, (
            f"W-1: the reconciliation alias {_key!r} must survive the "
            f"JobResponse serializer. Serialized keys: {sorted(_dumped)}"
        )
    assert _dumped["reconciliation"] is not None
    assert _dumped["reconciliation"]["live_task_id"] == task_id
    # The JSON form must carry it too (the wire is JSON, not the dict).
    _json_dumped = resp.model_dump_json()
    assert "reconciliation" in _json_dumped, (
        "W-1: the reconciliation block must survive the JobResponse "
        "serializer in its JSON form too."
    )
    assert str(task_id) in _json_dumped, (
        "W-1: the serialized reconciliation block must carry the live "
        f"task id. Got: {_json_dumped!r}"
    )

    # ── 5. W-5: the READ-TIME state and the measurement flag are
    # asserted ON THE ASSEMBLED RECEIPT (not only at parser output).
    # ``live_task_status_now`` is the task's CURRENT (settled) status,
    # re-derived at read time — it must NOT be the historical claim.
    for _rec in (wr.reconciliation, resp.reconciliation):
        assert _rec["live_task_status_now"] == TaskStatus.COMPLETED.value, (
            "W-5: live_task_status_now must be the READ-TIME re-derived "
            f"status (the task settled), not the historical claim. Got "
            f"{_rec['live_task_status_now']!r}"
        )
        assert _rec["live_task_present_now"] is True
        assert _rec["measurement_recovered"] is False, (
            "W-5: the measurement was never recovered at reconciliation "
            "time, so the assembled receipt must report "
            "measurement_recovered False."
        )
        assert _rec["measurement"] is None


def _insert_instance(engine, instance_id, project_id="test-project", status="running"):
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO instances
                    (instance_id, agent_id, agent_dir, status, project_id,
                     created_at, updated_at, version)
                VALUES
                    (:instance_id, :agent_id, :agent_dir, :status, :project_id,
                     :created_at, :updated_at, 1)
                """
            ),
            {
                "instance_id": instance_id,
                "agent_id": "developer",
                "agent_dir": "agents/developer",
                "status": status,
                "project_id": project_id,
                "created_at": now,
                "updated_at": now,
            },
        )


def _insert_job_item(engine, job_id, instance_id, project_id="test-project"):
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO job_queue_items
                    (job_id, agent_id, agent_dir, message, priority, source,
                     admission_state, project_id, instance_id, created_at,
                     job_type, retry_count)
                VALUES
                    (:job_id, :agent_id, :agent_dir, :message, :priority, :source,
                     :admission_state, :project_id, :instance_id, :created_at,
                     :job_type, :retry_count)
                """
            ),
            {
                "job_id": job_id,
                "agent_id": "developer",
                "agent_dir": "agents/developer",
                "message": "test",
                "priority": 5,
                "source": "api",
                "retry_count": 0,
                "admission_state": AdmissionState.DONE.value,
                "project_id": project_id,
                "instance_id": instance_id,
                "created_at": now,
                "job_type": "task",
            },
        )


def _create_task(engine, instance_id, work_id, status=TaskStatus.RUNNING.value):
    now = datetime.now(timezone.utc)
    with engine.begin() as conn:
        result = conn.execute(
            text(
                """
                INSERT INTO task
                    (task_type, instance_id, message_id, status,
                     retry_count, created_at, cancel_requested,
                     retry_scheduled, work_id, is_deferred, is_background)
                VALUES
                    (:task_type, :instance_id, :message_id, :status,
                     :retry_count, :created_at, :cancel_requested,
                     :retry_scheduled, :work_id, :is_deferred, :is_background)
                """
            ),
            {
                "task_type": "process_message",
                "instance_id": instance_id,
                "message_id": "msg-1",
                "status": status,
                "retry_count": 0,
                "created_at": now,
                "cancel_requested": False,
                "retry_scheduled": False,
                "work_id": work_id,
                "is_deferred": False,
                "is_background": False,
            },
        )
        return result.lastrowid


async def _seed_reconciled_task(
    engine, repository, task_repository, lock_repo,
    *, instance_id="inst-h", job_id="job-h",
):
    """Seed the F10 drift shape and run the REAL reconciler over it.

    ONE harness for every test that needs a reconciled receipt (H2 —
    the A1 / mutation-proof / A6 copies are gone). Seeds a DONE
    JobItem + a RUNNING task whose ``work_id`` is the job id (the
    ``work_id == job_id`` contract), then drives the real
    ``JobRecoveryService.reconcile_drift_states``.

    Returns ``(task_id, job_id, instance_repo, task_after)``.
    """
    _insert_instance(engine, instance_id)
    _insert_job_item(engine, job_id, instance_id)
    task_id = _create_task(engine, instance_id, job_id)

    instance_repo = SQLModelInstanceRepository(engine=engine)
    stale_recovery = StaleTaskRecovery(
        task_repository=task_repository,
        message_repository=None,
        event_repository=None,
    )
    service = JobRecoveryService(
        job_repository=repository,
        lock_repository=lock_repo,
        instance_repository=instance_repo,
        job_queue_service=None,
        task_repository=task_repository,
        stale_task_recovery=stale_recovery,
    )
    stats = await service.reconcile_drift_states(min_pending_age_seconds=300)
    assert stats["reconciled"] >= 1, (
        f"the reconciler did not reconcile the F10 drift: {stats}"
    )
    task_after = task_repository.get(task_id)
    assert task_after is not None
    assert task_after.status == TaskStatus.COMPLETED.value
    return task_id, job_id, instance_repo, task_after


def _assemble_receipt(task_repository, repository, engine, job_id):
    """Assemble the receipt the way a CONSUMER reads it."""
    wr = WorkResolverService(
        task_repository, repository, SQLModelInstanceRepository(engine=engine)
    ).resolve_work(job_id)
    from daemon.routers.jobs_crud import _job_to_response
    resp = _job_to_response(repository.get(job_id), work_record=wr)
    return wr, resp


@pytest.mark.asyncio
async def test_A1_live_case(engine, repository, task_repository, lock_repo):
    """A1: the real reconciler path yields a receipt carrying the block.

    The assertion set lives in the shared ``_a1_assertions`` helper —
    this test calls it (no parallel inline copy), so the mutation
    proof exercises the SAME assertions A1 runs.
    """
    task_id, job_id, instance_repo, task_after = await _seed_reconciled_task(
        engine, repository, task_repository, lock_repo,
        instance_id="inst-a1", job_id="job-a1",
    )

    # The assembled receipt: the REAL resolver + the REAL JobResponse.
    wr, resp = _assemble_receipt(task_repository, repository, engine, job_id)

    # The SINGLE source of truth for A1's assertions.
    _a1_assertions(
        task_after, wr, resp, task_id, job_id,
        repository=repository, instance_repo=instance_repo,
    )


@pytest.mark.asyncio
async def test_A1_mutation_red_proof(engine, repository, task_repository, lock_repo, monkeypatch):
    """F1: a broken extractor (reserved key ignored) makes A1 go RED."""
    # Rebuild the A1 fixture via the SHARED harness (H2).
    task_id, job_id, instance_repo, task_after = await _seed_reconciled_task(
        engine, repository, task_repository, lock_repo,
        instance_id="inst-mut", job_id="job-mut",
    )
    wr, resp = _assemble_receipt(task_repository, repository, engine, job_id)

    # Sanity: with the real extractor, A1's own assertions pass.
    _a1_assertions(
        task_after, wr, resp, task_id, job_id,
        repository=repository, instance_repo=instance_repo,
    )

    # Mutation: neutralise the reserved-key detection in the extractor.
    import daemon.services.work_resolver as wrmod
    monkeypatch.setattr(wrmod, "_parse_task_reconciliation", lambda *a, **k: None)

    wr2, resp2 = _assemble_receipt(task_repository, repository, engine, job_id)

    # The SAME helper A1 runs must now go RED — a broken extractor
    # silently loses the block, and this proves the suite catches it.
    with pytest.raises(AssertionError, match="reconciliation missing"):
        _a1_assertions(
            task_after, wr2, resp2, task_id, job_id,
            repository=repository, instance_repo=instance_repo,
        )


@pytest.mark.asyncio
async def test_W5_wrong_current_status_mutation_goes_red(
    engine, repository, task_repository, lock_repo, monkeypatch,
):
    """W-5: a WRONG read-time status re-derivation turns A1 RED.

    The mutation makes the block report the HISTORICAL claim
    (``live_task_status_at_reconciliation``) as the read-time state
    (``live_task_status_now``) — i.e. it re-derives the WRONG current
    status by trusting the stale claim instead of observing the row.

    That is a real failure mode (the reconciler's claim is a fact about
    THEN; the receipt's ``live_task_status_now`` is a fact about NOW),
    so the acceptance set MUST catch it. The mutation is applied to the
    MODULE attribute so the production converters pick it up.
    """
    import daemon.services.work_resolver as wrmod

    task_id, job_id, instance_repo, task_after = await _seed_reconciled_task(
        engine, repository, task_repository, lock_repo,
        instance_id="inst-w5mut", job_id="job-w5mut",
    )

    # Positive control: with the REAL extractor A1's own assertions pass.
    wr, resp = _assemble_receipt(task_repository, repository, engine, job_id)
    _a1_assertions(
        task_after, wr, resp, task_id, job_id,
        repository=repository, instance_repo=instance_repo,
    )

    # Mutation: report the historical claim as the read-time state.
    _real = wrmod._parse_task_reconciliation

    def _mutated(task, task_repo=None, job_repo=None, **kwargs):
        block = _real(task, task_repo, job_repo, **kwargs)
        if isinstance(block, dict):
            block["live_task_status_now"] = block[
                "live_task_status_at_reconciliation"
            ]
        return block

    monkeypatch.setattr(wrmod, "_parse_task_reconciliation", _mutated)

    wr2, resp2 = _assemble_receipt(task_repository, repository, engine, job_id)

    # The SAME helper A1 runs must now go RED.
    with pytest.raises(AssertionError, match="live_task_status_now"):
        _a1_assertions(
            task_after, wr2, resp2, task_id, job_id,
            repository=repository, instance_repo=instance_repo,
        )


def test_A2_finished_case_negative_control(engine):
    """A2: normal completion path unchanged, no reconciliation block."""
    task_repo = TaskRepository(engine)
    now = datetime.now(timezone.utc)
    # seed instance
    _insert_instance(engine, "inst-a2")
    # create task normally
    tid = _create_task(engine, "inst-a2", "job-a2", status=TaskStatus.RUNNING.value)
    # complete normally
    normal_payload = {"success": True, "message_id": "m", "content": "lane content"}
    updated = task_repo.complete_task(tid, normal_payload)
    assert updated is not None
    assert _parse_task_result_summary(updated) == "lane content"
    parsed = json.loads(updated.result)
    assert RECONCILIATION_RESERVED_KEY not in parsed
    # reconciliation helper None
    from daemon.services.work_resolver import _parse_task_reconciliation
    assert _parse_task_reconciliation(updated) is None

    repository = JobRepository(engine)
    # WorkRecord reconciliation None
    task = task_repo.get(tid)
    rec = WorkResolverService(task_repo, repository, SQLModelInstanceRepository(engine=engine))._task_to_record(task)
    assert rec.reconciliation is None
    assert rec.result_summary == "lane content"
    assert rec.reconciliation_block is None
    assert rec.drift_reconciliation is None




PINNED_NORMAL_RECEIPT_BYTES = '{"agent_id": "developer", "completed_at": "2026-06-15T12:00:00+00:00", "completion_gate_escalated": false, "created_at": "2026-06-15T12:00:00+00:00", "error": null, "instance_id": "inst-base", "job_type": null, "kind": "report", "message_id": "m", "mission_epoch": null, "mission_id": null, "mission_liveness": null, "mission_ref": null, "mission_terminal_reason": null, "outcome": null, "project_id": "test-project", "result_summary": "lane content", "started_at": null, "status": "completed", "work_id": "job-base"}'


def test_A2_byte_for_byte_pin(engine, monkeypatch):
    """F3: normal-path receipt serializes byte-for-byte as base.

    WHAT THIS PIN IS — a comparison against a FROZEN CONSTANT
    (``PINNED_NORMAL_RECEIPT_BYTES``, 517 bytes). It does NOT
    re-derive base behaviour on every run. The constant was captured
    ONCE, at base commit ``56a1eea38``, for THIS fixture only, using
    the REBUILD PROCEDURE below: the fixture builder in this test (the
    same instance / task / payload), the frozen clock
    ``now_utc_naive -> 2026-06-15T12:00:00``, and
    ``json.dumps(record.to_dict(), sort_keys=True)``.

    WHAT IT PROVES — the CURRENT code's normal-path serialization is
    byte-identical to the bytes captured at base for THAT fixture.
    A change that perturbs the normal-path receipt breaks it.

    WHAT IT DOES NOT PROVE — that base behaviour is re-derived at run
    time, nor that any OTHER fixture matches base. In particular the
    reconciled row's FULL receipt is a DIFFERENT, larger byte count
    (it carries the bookkeeping envelope) and is NOT comparable with
    this normal-path constant.
    """
    import datetime as _dt
    FIXED = _dt.datetime(2026, 6, 15, 12, 0, 0, tzinfo=_dt.timezone.utc)
    # freeze now_utc_naive in task repository
    import daemon.repositories.task.repository as tr
    import daemon.services.timestamps as ts
    monkeypatch.setattr(tr, "now_utc_naive", lambda: FIXED.replace(tzinfo=None))
    monkeypatch.setattr(ts, "now_utc_naive", lambda: FIXED.replace(tzinfo=None))

    task_repo = TaskRepository(engine)
    _insert_instance(engine, "inst-base")
    with engine.begin() as conn:
        from sqlalchemy import text
        conn.execute(text("""INSERT INTO task (task_type, instance_id, message_id, status, retry_count, created_at, cancel_requested, retry_scheduled, work_id, is_deferred, is_background) VALUES (:tt, :iid, :mid, :st, 0, :ca, 0, 0, :wid, 0, 0)"""), {"tt": "process_message", "iid": "inst-base", "mid": "m", "st": TaskStatus.RUNNING.value, "ca": FIXED.replace(tzinfo=None), "wid": "job-base"})
    with engine.connect() as conn:
        from sqlalchemy import text
        tid = conn.execute(text("SELECT id FROM task")).scalar()
    task_repo.complete_task(tid, {"success": True, "message_id": "m", "content": "lane content"})
    task = task_repo.get(tid)
    rec = WorkResolverService.__new__(WorkResolverService)
    rec._task_repo = task_repo
    rec._job_repo = None
    rec._instance_repo = SQLModelInstanceRepository(engine=engine)
    record = rec._task_to_record(task)
    import json as _j
    got = _j.dumps(record.to_dict(), sort_keys=True)
    assert got == PINNED_NORMAL_RECEIPT_BYTES, (got, PINNED_NORMAL_RECEIPT_BYTES)




@pytest.mark.asyncio
async def test_F5_measurement_recovered_states(engine):
    """F5: the ASSEMBLED receipt's ``measurement_recovered`` flag matches
    the assembled ``result_summary`` — in all three states.

    * recovered at WRITE time (the payload carries ``content``)  -> True
    * recovered by ENRICHMENT (read-time fetch)               -> True
    * unrecoverable (no content, fetch yields nothing)         -> False

    The enrichment state drives the REAL production enrichment seam
    (``daemon/tools/job_queue.py``'s ``watch_job`` ->
    ``_enrich_terminal_record``), not a hand-rolled stand-in.
    """
    from unittest.mock import AsyncMock, MagicMock

    from daemon.services.work_resolver import WorkRecord

    task_repo = TaskRepository(engine)
    _insert_instance(engine, "inst-f5")

    # ── State 1: recovered at WRITE time (content present) ──
    tid1 = _create_task(engine, "inst-f5", "job-f5a")
    task_repo.complete_task(tid1, {"success": True, "content": "recovered now", RECONCILIATION_RESERVED_KEY: {
        "reconciled": True, "completed_by": RECONCILER_ACTOR,
        "live_task_id": tid1, "live_task_status_at_reconciliation": "running",
        "owner_job_id": "job-f5a", "owner_instance_id": "inst-f5",
        "reason": "r", "measurement_recovered": True, "measurement": "recovered now",
        "measurement_recovered_at_reconciliation": True,
    }})
    t1 = task_repo.get(tid1)
    blk1 = _parse_task_reconciliation(t1, task_repo)
    assert blk1["measurement_recovered"] is True
    assert _parse_task_result_summary(t1) == "recovered now"

    # ── State 2: unrecoverable (no content at write time) ──
    tid2 = _create_task(engine, "inst-f5", "job-f5b")
    stale = StaleTaskRecovery(task_repository=task_repo, message_repository=None)
    stale.force_complete_task(tid2, "reason")
    t2 = task_repo.get(tid2)
    blk2 = _parse_task_reconciliation(t2, task_repo)
    assert blk2["measurement_recovered"] is False
    assert _parse_task_result_summary(t2) == "", (
        "F5 unrecoverable state: the summary must be EMPTY (never the "
        "reconciler's bookkeeping JSON)."
    )
    assert RECONCILER_ACTOR not in (_parse_task_result_summary(t2) or "")

    # ── States 3a / 3b: the ENRICHMENT seam, driven for real ──
    # The reconciler-produced block (empty summary, measurement_recovered
    # False) travels through the production ``watch_job`` enrichment —
    # the REAL seam, not a hand-rolled stand-in.
    from daemon.tools.job_queue import create_job_tools

    async def _run_enrichment(block, fetch_value):
        """Drive the real ``watch_job`` enrichment seam."""
        record = WorkRecord(
            work_id="job-f5b", kind="job", status="completed",
            instance_id="inst-f5", project_id="test-project",
            agent_id="developer",
            result_summary="", error=None, created_at=None,
            reconciliation=block, reconciliation_block=block,
            drift_reconciliation=block,
        )
        job_service = AsyncMock()
        job_service.use_virtual_job_resolver = True
        job_service.get_work = AsyncMock(return_value=record)
        watcher_repo = MagicMock(name="JobWatcherRepository")
        watcher_repo.count_watches_for_instance = MagicMock(return_value=0)
        watcher_repo.add_watch = MagicMock(
            return_value=MagicMock(name="JobWatcher")
        )
        manager = AsyncMock(name="InstanceManager")
        manager._get_last_assistant_message_raw = AsyncMock(
            return_value=fetch_value
        )
        tools = create_job_tools(
            job_service, AsyncMock(), MagicMock(),
            current_instance_id="watcher-inst",
            watcher_repo=watcher_repo,
            manager=manager,
        )
        watch_job = [
            t for t in tools if getattr(t, "name", None) == "watch_job"
        ][0]
        await watch_job.ainvoke({"job_id": "job-f5b"})
        return record, job_service, manager

    # 3a: the fetch yields TEXT -> the summary is the measurement and the
    #     block reports it as recovered.
    block_a = dict(blk2)
    record_a, job_service_a, manager_a = await _run_enrichment(
        block_a, "ENRICHED MEASUREMENT"
    )
    manager_a._get_last_assistant_message_raw.assert_awaited_once_with("inst-f5")
    notify_kwargs_a = job_service_a.notify_watchers.call_args.kwargs
    assert notify_kwargs_a.get("result_summary") == "ENRICHED MEASUREMENT", (
        "F5 3a: the enrichment seam must thread the recovered measurement "
        f"into the notification. Got {notify_kwargs_a!r}"
    )
    assert record_a.result_summary == "ENRICHED MEASUREMENT"
    assert block_a["measurement_recovered"] is True, (
        "F5 3a: the assembled receipt must not contradict itself — the "
        "summary carries the recovered measurement, so the block's "
        "``measurement_recovered`` flag must be True."
    )
    assert block_a["measurement"] == "ENRICHED MEASUREMENT"
    # The reconciliation-time fact stays distinct from the assembled one.
    assert block_a["measurement_recovered_at_reconciliation"] is False

    # 3b: the fetch yields NOTHING -> the summary stays EMPTY (never the
    #     generic placeholder, which would read as a lane-authored
    #     measurement the reconciler never had) and the flag stays False.
    block_b = dict(blk2)
    record_b, job_service_b, manager_b = await _run_enrichment(block_b, None)
    manager_b._get_last_assistant_message_raw.assert_awaited_once_with("inst-f5")
    assert record_b.result_summary == "", (
        "F5 3b: a reconciled receipt whose measurement cannot be "
        "recovered must keep an EMPTY summary — the generic "
        "'Job completed (no agent response captured)' placeholder must "
        f"not stand in for a measurement. Got {record_b.result_summary!r}"
    )
    assert "Job completed (no agent response captured)" != record_b.result_summary
    assert block_b["measurement_recovered"] is False
    assert block_b["measurement"] is None
    notify_kwargs_b = job_service_b.notify_watchers.call_args.kwargs
    assert notify_kwargs_b.get("result_summary") == "", (
        "F5 3b: the notification must carry the EMPTY summary. "
        f"Got {notify_kwargs_b!r}"
    )

    # NORMAL records keep the pre-existing placeholder unchanged.
    # (M12: the dead ``block_normal`` build/pop was deleted — it was
    # never attached to any record.)
    record_n = WorkRecord(
        work_id="job-f5n", kind="job", status="completed",
        instance_id="inst-f5", project_id="test-project",
        agent_id="developer",
        result_summary=None, error=None, created_at=None,
    )
    job_service_n = AsyncMock()
    job_service_n.use_virtual_job_resolver = True
    job_service_n.get_work = AsyncMock(return_value=record_n)
    watcher_repo_n = MagicMock(name="JobWatcherRepository")
    watcher_repo_n.count_watches_for_instance = MagicMock(return_value=0)
    watcher_repo_n.add_watch = MagicMock(return_value=MagicMock(name="JobWatcher"))
    manager_n = AsyncMock(name="InstanceManager")
    manager_n._get_last_assistant_message_raw = AsyncMock(return_value=None)
    tools_n = create_job_tools(
        job_service_n, AsyncMock(), MagicMock(),
        current_instance_id="watcher-inst",
        watcher_repo=watcher_repo_n,
        manager=manager_n,
    )
    watch_job_n = [
        t for t in tools_n if getattr(t, "name", None) == "watch_job"
    ][0]
    await watch_job_n.ainvoke({"job_id": "job-f5n"})
    assert record_n.result_summary == "Job completed (no agent response captured)", (
        "F5: a NORMAL terminal record with no captured message keeps "
        "the pre-existing placeholder unchanged. Got "
        f"{record_n.result_summary!r}"
    )


@pytest.mark.asyncio
async def test_A6_watcher_body_no_bookkeeping(engine, repository, task_repository, lock_repo):
    """A6: the DELIVERED watcher body never carries the bookkeeping JSON.

    Drives the REAL notify seam (``daemon.services.work_notifier.
    notify_work_watchers``) with a reconciled ``WorkRecord`` produced
    by the REAL reconciler path (same fixture shape as A1) and captures
    the delivered body from the ``enqueue_message`` mock.

    Asserts on the CAPTURED body content (not on a bare True):
      (a) the body carries NEITHER the reconciler actor literal
          (``drift_reconciler_f10``) NOR the ``reconciled`` key;
      (b) the delivery did not crash (the notifier returned normally
          and the body was actually delivered);
      (c) when the job-kind terminal branch's
          ``_get_last_assistant_message_raw`` fetch is stubbed to
          return a measurement, the body carries THAT measurement;
          when the fetch yields nothing, the body is EMPTY (no
          ``Result:`` block) — never the bookkeeping JSON.
    """
    from unittest.mock import AsyncMock, MagicMock

    from daemon.repositories.job_queue.watcher_models import JobWatcher
    from daemon.repositories.job_queue.watcher_repository import (
        JobWatcherRepository,
    )
    from daemon.services.work_notifier import notify_work_watchers
    from sqlmodel import Session

    # ── Arrange: the SHARED harness (H2) — a DONE JobItem + a
    # RUNNING task, reconciled by the REAL reconciler ──
    task_id, job_id, instance_repo, task_after = await _seed_reconciled_task(
        engine, repository, task_repository, lock_repo,
        instance_id="inst-a6", job_id="job-a6",
    )

    # The reconciled WorkRecord, built by the REAL resolver.
    resolver = WorkResolverService(
        task_repository, repository, SQLModelInstanceRepository(engine=engine)
    )
    record = resolver.resolve_work(job_id)
    assert record is not None
    assert record.reconciliation is not None, (
        "A6 precondition: the reconciled WorkRecord must carry the "
        "reconciliation block."
    )

    # A watcher row subscribed to the terminal token.
    watcher_repo = JobWatcherRepository(engine)
    with Session(engine) as sess:
        sess.add(JobWatcher(
            job_id=job_id, instance_id="inst-a6", watch_events=["completed"]
        ))
        sess.commit()

    async def _drive(fetch_value):
        instance_manager = MagicMock()
        instance_manager._instance_repository = SQLModelInstanceRepository(
            engine=engine
        )
        instance_manager._get_last_assistant_message_raw = AsyncMock(
            return_value=fetch_value
        )
        instance_manager.enqueue_message = AsyncMock(
            return_value=MagicMock(message_id="msg-a6")
        )
        notified = await notify_work_watchers(
            work_id=job_id,
            status="completed",
            instance_manager=instance_manager,
            work_resolver=resolver,
            watcher_repo=watcher_repo,
        )
        assert notified == 1, (
            f"A6: the delivery must not crash — the notifier returned "
            f"{notified} (expected 1 delivered watcher)."
        )
        call = instance_manager.enqueue_message.await_args
        assert call is not None, "A6: no delivery call was captured"
        return call.kwargs["message"]

    # ── (c1) the fetch yields a measurement → the body carries IT ──
    msg = await _drive("RECOVERED LANE MEASUREMENT")
    assert "[JOB_EVENT]" in msg
    assert "Result:\nRECOVERED LANE MEASUREMENT" in msg, (
        "A6: when the authoritative last-assistant-message fetch "
        "returns a measurement, the delivered body must carry THAT "
        f"measurement. Got: {msg!r}"
    )
    # (a) the bookkeeping markers are ABSENT from the delivered body.
    assert RECONCILER_ACTOR not in msg, (
        "A6: the delivered watcher body must NOT carry the reconciler "
        f"actor literal. Got: {msg!r}"
    )
    assert '"reconciled"' not in msg and "reconciled" not in msg, (
        "A6: the delivered watcher body must NOT carry the "
        f"reconciler's bookkeeping key. Got: {msg!r}"
    )
    assert RECONCILIATION_RESERVED_KEY not in msg, (
        "A6: the delivered watcher body must NOT carry the reserved "
        f"key. Got: {msg!r}"
    )

    # ── (c2) the fetch yields NOTHING → the body is EMPTY, not the JSON ──
    # Re-seed the watcher row (the first drive CAS-claimed it).
    with Session(engine) as sess:
        sess.add(JobWatcher(
            job_id=job_id, instance_id="inst-a6", watch_events=["completed"]
        ))
        sess.commit()
    msg_empty = await _drive(None)
    assert "[JOB_EVENT]" in msg_empty
    assert "Result:" not in msg_empty, (
        "A6: when the measurement cannot be recovered the body must "
        "carry NO Result: block (an empty summary) — never the "
        f"reconciler's bookkeeping JSON. Got: {msg_empty!r}"
    )
    assert RECONCILER_ACTOR not in msg_empty
    assert "reconciled" not in msg_empty


def test_A3_shape_pin(engine):
    """A3: block fields present and typed; patrol extracts live_task_id without prose."""
    task_repo = TaskRepository(engine)
    _insert_instance(engine, "inst-a3")
    job_id = "job-a3"
    _insert_job_item(engine, job_id, "inst-a3")
    tid = _create_task(engine, "inst-a3", job_id)
    task_repo = TaskRepository(engine)
    task = task_repo.get(tid)
    # simulate force_complete_task result
    from daemon.services.stale_task_recovery import StaleTaskRecovery
    # call force_complete_task directly
    str_ = StaleTaskRecovery(task_repository=task_repo, message_repository=None)
    # need task running; it is
    updated = str_.force_complete_task(tid, "reason text")
    assert updated is not None
    block = json.loads(updated.result)[RECONCILIATION_RESERVED_KEY]
    # stored (write-time) fields
    assert isinstance(block["reconciled"], bool)
    assert isinstance(block["completed_by"], str)
    assert isinstance(block["live_task_id"], int)
    assert isinstance(block["live_task_status_at_reconciliation"], str)
    assert isinstance(block["owner_job_id"], str)
    # read-time re-derivation via the parser
    from daemon.services.work_resolver import _parse_task_reconciliation
    norm = _parse_task_reconciliation(updated, task_repo)
    assert norm is not None
    assert isinstance(norm["live_task_status_now"], str)
    assert norm["live_task_present_now"] is True
    assert block["owner_instance_id"] is None or isinstance(block["owner_instance_id"], str)
    assert isinstance(block["reason"], str)
    # patrol extraction
    assert block["live_task_id"] == tid

    # counter-mutation: remove block -> A1-style check fails
    parsed = json.loads(updated.result)
    del parsed[RECONCILIATION_RESERVED_KEY]
    # a payload without the block and without reconciler markers should not
    # be detected as reconciliation
    from daemon.services.work_resolver import _parse_task_reconciliation
    # craft a task-like object? Instead verify helper on a result without block returns None
    # by writing a temp task
    tid2 = _create_task(engine, "inst-a3", "job-a3b")
    t2 = task_repo.get(tid2)
    # attach result without block
    import json as _j
    with engine.begin() as conn:
        conn.execute(text("UPDATE task SET result=:r, status='completed' WHERE id=:id"), {"r": _j.dumps({"foo": "bar"}), "id": tid2})
    t2 = task_repo.get(tid2)
    assert _parse_task_reconciliation(t2) is None


@pytest.mark.asyncio
async def test_A4_owner_resolvability_pin(
    engine, repository, task_repository, lock_repo,
):
    """A4 (W-2): an UNRESOLVABLE owner is DETECTABLE at RECEIPT LEVEL.

    The previous A4 asserted only that a lookup of the actor literal
    returns nothing — trivially true even if the whole fix were
    reverted, and it never built a receipt. This test builds REAL
    receipts and checks the receipt SELF-ANNOUNCES an unresolvable
    owner (``owner_resolvable``), rather than fabricating or silently
    substituting an owner.

    Two halves:

    * NEGATIVE — a receipt whose ``owner_job_id`` points at a BOGUS
      job id must report ``owner_resolvable == "not_found"`` on the
      ASSEMBLED receipt (WorkRecord -> JobResponse). The receipt must
      NOT silently substitute another owner.
    * POSITIVE — the real reconciled receipt reports
      ``owner_resolvable == "resolved"`` and its owner resolves to a
      real JobItem + mission (the positive half A1 already pins).
    """
    from daemon.constants import (
        OWNER_RESOLVABLE_NOT_FOUND,
        OWNER_RESOLVABLE_RESOLVED,
    )

    # ── NEGATIVE: a receipt whose owner points at a BOGUS job id ──
    bogus_owner_id = "job-this-lane-never-existed"
    task_id, job_id, instance_repo, task_after = await _seed_reconciled_task(
        engine, repository, task_repository, lock_repo,
        instance_id="inst-a4", job_id="job-a4",
    )
    # Rewrite the stored payload so the block names a BOGUS owner
    # (the rest of the receipt shape is unchanged).
    payload = json.loads(task_after.result)
    payload[RECONCILIATION_RESERVED_KEY]["owner_job_id"] = bogus_owner_id
    from sqlalchemy import text as _sql_text
    with engine.begin() as conn:
        from sqlalchemy import text as _sql_text
        conn.execute(
            _sql_text("UPDATE task SET result = :r WHERE id = :id"),
            {"r": json.dumps(payload), "id": task_id},
        )

    wr_bogus, resp_bogus = _assemble_receipt(
        task_repository, repository, engine, job_id
    )
    assert wr_bogus is not None and resp_bogus is not None
    for _rec in (wr_bogus.reconciliation, resp_bogus.reconciliation):
        assert _rec is not None, "the block must still be present"
        assert _rec["owner_job_id"] == bogus_owner_id, (
            "W-2: the receipt must NOT substitute a different owner — "
            f"got {_rec['owner_job_id']!r}"
        )
        assert _rec["owner_resolvable"] == OWNER_RESOLVABLE_NOT_FOUND, (
            "W-2: an owner that resolves to NOTHING must be DETECTABLE "
            "at receipt level (owner_resolvable). Got "
            f"{_rec['owner_resolvable']!r}"
        )
    # The bogus owner really does not resolve.
    assert repository.get(bogus_owner_id) is None

    # ── POSITIVE: the real reconciled receipt resolves its owner ──
    task_id2, job_id2, instance_repo2, task_after2 = await _seed_reconciled_task(
        engine, repository, task_repository, lock_repo,
        instance_id="inst-a4b", job_id="job-a4b",
    )
    wr_ok, resp_ok = _assemble_receipt(
        task_repository, repository, engine, job_id2
    )
    for _rec in (wr_ok.reconciliation, resp_ok.reconciliation):
        assert _rec["owner_resolvable"] == OWNER_RESOLVABLE_RESOLVED, (
            "W-2 positive half: the owner of a real reconciled receipt "
            f"must resolve. Got {_rec['owner_resolvable']!r}"
        )
        assert repository.get(_rec["owner_job_id"]) is not None
        mission = MissionResolver(instance_repo2, repository).resolve(
            _rec["owner_instance_id"]
        )
        assert mission is not None


# ─────────────────────────────────────────────────────────────────────────────
# FOLD-CYCLE-1 additions
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_C1_terminal_sse_completed_payload_carries_block(
    engine, repository, task_repository, lock_repo,
):
    """C-1: the TERMINAL SSE ``completed`` payload carries the block.

    ``_ResolvedWork.to_payload`` (the connected / status_update
    serializer) emitted the block, but ``to_completed_payload`` — the
    TERMINAL builder — constructs a FRESH dict and dropped it. This
    test drives the REAL terminal serializer (the file the previous
    test file never imported) and asserts the block survives on the
    completed event, alongside the connected payload.
    """
    from daemon.routers.jobs_streaming import _ResolvedWork

    task_id, job_id, instance_repo, task_after = await _seed_reconciled_task(
        engine, repository, task_repository, lock_repo,
        instance_id="inst-c1", job_id="job-c1",
    )
    resolver = WorkResolverService(
        task_repository, repository, SQLModelInstanceRepository(engine=engine)
    )
    record = resolver.resolve_work(job_id)
    assert record is not None
    assert record.reconciliation is not None

    view = _ResolvedWork.from_work_record(record)
    assert view.reconciliation is not None

    # The connected / status_update serializer carries it.
    connected = view.to_payload(work_id=job_id)
    assert connected["reconciliation"] is not None
    assert connected["reconciliation"]["live_task_id"] == task_id

    # The TERMINAL serializer MUST carry it too (C-1 — the block was
    # dropped on exactly the event a consumer reads to learn the row
    # settled).
    completed = view.to_completed_payload(work_id=job_id)
    assert "reconciliation" in completed, (
        "C-1: the terminal completed payload MUST carry the "
        "reconciliation block — dropping it there loses the structured "
        "discriminator exactly when it matters."
    )
    assert completed["reconciliation"] is not None
    assert completed["reconciliation"]["live_task_id"] == task_id
    assert completed["reconciliation"]["owner_job_id"] == job_id


@pytest.mark.asyncio
async def test_W1_list_surfaces_carry_block(
    engine, repository, task_repository, lock_repo,
):
    """W-1: the LIST surfaces carry the reconciliation block.

    ``/api/work`` (via ``list_work``) and ``/api/jobs`` (via
    ``jobs_crud.list_jobs``, which delegates to ``list_work``) are the
    NAMED CONSUMERS a patrol scans for the orphan — the block must
    ride the LIST rows, not only the detail path.

    The list path issues ONE batched task-payload query per page
    (the S4 query-budget pattern); this test pins BOTH the block's
    presence on a list row AND the query budget (no per-row SELECT
    storm).
    """
    task_id, job_id, instance_repo, task_after = await _seed_reconciled_task(
        engine, repository, task_repository, lock_repo,
        instance_id="inst-w1", job_id="job-w1",
    )
    resolver = WorkResolverService(
        task_repository, repository, SQLModelInstanceRepository(engine=engine)
    )
    with _capture_selects(engine) as stmts:
        records = resolver.list_work(kind="job")
    assert records, "W-1: the reconciled job must appear on the list"
    row = [r for r in records if r.work_id == job_id]
    assert row, (
        "W-1: the reconciled job must appear on the list surface. "
        f"Got {[r.work_id for r in records]}"
    )
    rec = row[0]
    assert rec.reconciliation is not None, (
        "W-1: the LIST surface must carry the reconciliation block — a "
        "patrol scanning the list needs the structured discriminator."
    )
    assert rec.reconciliation["live_task_id"] == task_id
    assert rec.reconciliation["owner_job_id"] == job_id

    # ── W-1 QUERY BUDGET: the list path must not issue a per-row get ──
    # Every task-table SELECT on the list path must be a BATCH
    # (``work_id IN (...)``). The forbidden shape is a per-row
    # ``WHERE task.id = ?`` — the N+1 the finding names.
    #
    # EXACTLY ONE task-table SELECT: the reconciliation payload AND
    # the D1 execution timing come from the SAME merged fetch, so the
    # task leg stays at 1 — the S4 budget the resolver's own budget
    # pins assert (task leg 1, total 5).
    task_selects = [s for s in stmts if re.search(r"FROM\s+task\b", s)]
    assert len(task_selects) == 1, (
        "W-1: the list path must issue exactly ONE batched task-table "
        "SELECT per page (the merged payload + timing fetch) — one per "
        f"page, not one per row. Got {len(task_selects)}: {task_selects!r}"
    )
    for _s in task_selects:
        assert "task.id =" not in _s, (
            "W-1: the list path issued a PER-ROW task get — the N+1 the "
            f"finding forbids. Statement: {_s!r}"
        )
        assert "task.work_id IN" in _s, (
            "W-1: every task-table SELECT on the list path must be the "
            f"BATCHED shape. Statement: {_s!r}"
        )


@pytest.mark.asyncio
async def test_W3_gone_and_unknown_states(
    engine, repository, task_repository, lock_repo,
):
    """W-3: ``"gone"`` is genuinely reachable; a lookup FAILURE is
    ``"unknown"`` — never mislabelled as ``"gone"``.

    The third state is produced from the RECORDED task id: a block
    whose ``live_task_id`` no longer resolves is ``"gone"``. A lookup
    that FAILS (DB error) is ``"unknown"`` — a state produced WITHOUT
    an observation is never fabricated.
    """
    from daemon.constants import LIVE_TASK_STATE_GONE, LIVE_TASK_STATE_UNKNOWN

    task_id, job_id, instance_repo, task_after = await _seed_reconciled_task(
        engine, repository, task_repository, lock_repo,
        instance_id="inst-w3", job_id="job-w3",
    )

    # ── "gone": the recorded task id no longer resolves ──
    gone_task = _TaskStub(
        id=task_id,
        work_id=job_id,
        status=TaskStatus.COMPLETED.value,
        instance_id="inst-w3",
        result=task_after.result,
    )
    class _EmptyRepo:
        def get(self, _task_id):
            return None
    blk_gone = _parse_task_reconciliation(gone_task, _EmptyRepo())
    assert blk_gone is not None
    assert blk_gone["live_task_status_now"] == LIVE_TASK_STATE_GONE, (
        "W-3: a recorded task id that no longer resolves is 'gone'."
    )
    assert blk_gone["live_task_present_now"] is False

    # ── "unknown": the lookup FAILED (DB error) ──
    class _BrokenRepo:
        def get(self, _task_id):
            raise RuntimeError("simulated DB failure")
    blk_unknown = _parse_task_reconciliation(gone_task, _BrokenRepo())
    assert blk_unknown is not None
    assert blk_unknown["live_task_status_now"] == LIVE_TASK_STATE_UNKNOWN, (
        "W-3: a lookup FAILURE must be 'unknown', never 'gone' — the "
        "old bare except fabricated an observation that never happened."
    )
    assert blk_unknown["live_task_present_now"] is None


@pytest.mark.asyncio
async def test_W4_legacy_messages_route_does_not_leak_block(
    engine, repository, task_repository, lock_repo,
):
    """W-4: the legacy ``/messages/{id}/status`` route must not leak the
    NEW reserved block.

    That route re-serialises the WHOLE ``Task.result`` envelope, so
    the reconciler's reserved block would appear there while the
    canonical path returns the EMPTY summary. The fix is the MINIMAL
    filter: drop ONLY the reserved key — a NORMAL task's legacy
    semantics are unchanged.
    """
    from daemon.routers.messages import _legacy_result_summary

    task_id, job_id, instance_repo, task_after = await _seed_reconciled_task(
        engine, repository, task_repository, lock_repo,
        instance_id="inst-w4", job_id="job-w4",
    )

    summary = _legacy_result_summary(task_after.result)
    assert summary is not None
    assert RECONCILIATION_RESERVED_KEY not in summary, (
        "W-4: the legacy messages route must NOT leak the reserved "
        f"block. Got {summary!r}"
    )
    assert "live_task_id" not in summary

    # A NORMAL task's legacy semantics are unchanged: the whole
    # envelope still renders (BASE behaviour).
    normal = json.dumps({"success": True, "message_id": "m", "content": "x"})
    assert _legacy_result_summary(normal) == normal


def test_M9_parser_failure_shapes(engine):
    """M9: the four previously-unpinned parser shapes are pinned.

    * a MISTYPED reserved key (e.g. ``_ensemble_reconcilation``) is NOT
      treated as a reconciler payload — the whole-dict fallback
      renders it (the typo is visible, not silently swallowed);
    * the LEGACY bare ``live_task_status`` input is accepted and
      re-emitted ONLY under the unambiguous name;
    * a non-JSON ``task.result`` renders verbatim;
    * an empty dict ``{}`` renders ``"{}"`` — BASE behaviour, NOT
      ``None`` (the ``""`` sentinel applies ONLY to a reconciler
      payload).
    """
    from daemon.constants import RECONCILIATION_RESERVED_KEY

    def _task(result):
        return _TaskStub(
            id=1, work_id="w1", status=TaskStatus.COMPLETED.value,
            instance_id="i1", result=result,
        )

    # (1) MISTYPED reserved key → NOT a reconciler payload → the
    #     whole-dict fallback renders it (BASE behaviour).
    mistyped = json.dumps({"_ensemble_reconcilation": {"x": 1}})
    assert _parse_task_result_summary(_task(mistyped)) == mistyped, (
        "M9: a mistyped reserved key is not the reserved key — the "
        "whole-dict fallback must render it (BASE behaviour)."
    )
    assert _parse_task_reconciliation(_task(mistyped)) is None

    # (2) LEGACY bare ``live_task_status`` input → accepted, re-emitted
    #     ONLY under the unambiguous name.
    legacy = json.dumps({
        RECONCILIATION_RESERVED_KEY: {
            "reconciled": True,
            "completed_by": RECONCILER_ACTOR,
            "live_task_id": 7,
            "live_task_status": "running",
            "owner_job_id": "job-legacy",
            "owner_instance_id": "inst-legacy",
            "reason": "r",
        }
    })
    blk = _parse_task_reconciliation(_task(legacy))
    assert blk is not None
    assert blk["live_task_status_at_reconciliation"] == "running", (
        "M9: the legacy bare ``live_task_status`` input must be "
        "ACCEPTED and re-emitted under the unambiguous name."
    )
    assert "live_task_status" not in blk, (
        "M9: the bare legacy name must NEVER be emitted (Ruling 4(a))."
    )

    # (3) non-JSON ``task.result`` → rendered verbatim.
    assert _parse_task_result_summary(_task("not json at all")) == "not json at all"

    # (4) an empty dict renders "{}" — BASE behaviour, NOT None.
    assert _parse_task_result_summary(_task("{}")) == "{}", (
        "M9/base: an empty-dict task.result renders '{}' (BASE "
        "behaviour) — the '' sentinel applies ONLY to a reconciler "
        "payload."
    )


def test_parse_task_result_summary_mutation_leg(engine, monkeypatch):
    """A summary-parser regression must go RED (mutation leg).

    No mutation previously demonstrated that a broken
    ``_parse_task_result_summary`` is caught — only the block
    extractor was mutated. This leg neutralises the SUMMARY parser and
    shows the shared A1 helper goes RED.
    """
    import daemon.services.work_resolver as wrmod

    # Neutralise the SUMMARY parser: it now yields the reconciler's
    # bookkeeping JSON as if it were the lane's measurement.
    monkeypatch.setattr(
        wrmod, "_parse_task_result_summary",
        lambda _task: f"{RECONCILER_ACTOR} reconciled bookkeeping JSON",
    )

    # The A1 helper (the same one A1 runs) must go RED — a summary
    # parser that leaks the bookkeeping JSON is caught.
    from daemon.services.work_resolver import WorkResolverService
    task = _TaskStub(
        id=1, work_id="w1", status=TaskStatus.COMPLETED.value,
        instance_id="i1", result=json.dumps({
            "reconciled": True,
            "completed_by": RECONCILER_ACTOR,
        }),
    )
    wr = WorkRecord(
        work_id="w1", kind="job", status="completed", instance_id="i1",
        project_id="p", agent_id="developer", result_summary="", error=None,
        created_at=None,
        reconciliation=_SAMPLE_BLOCK, reconciliation_block=_SAMPLE_BLOCK,
        drift_reconciliation=_SAMPLE_BLOCK,
    )
    # The REAL model — its custom serializer is part of the fix's class.
    resp = _real_job_response(reconciliation=_SAMPLE_BLOCK)
    with pytest.raises(AssertionError, match="result_summary must be empty"):
        _a1_assertions(task, wr, resp, 1, "w1")


@pytest.mark.asyncio
async def test_W3_preserves_preexisting_content_on_force_complete(engine):
    """W-3: ``complete_task`` must NOT destroy a pre-existing ``content``.

    ``TaskRepository.complete_task`` REPLACES ``task.result``
    WHOLESALE. A lane write that landed partially (a streamed result,
    a partial envelope) therefore used to be DESTROYED by the
    reconciler — and the receipt then reported
    ``measurement_recovered: False``, INDISTINGUISHABLE from "this
    lane never had a measurement at all". That is the exact disease
    this fix exists to end.

    The reconciler MERGES: the pre-existing envelope (and its
    ``content``) is carried forward, and the block reports the
    preserved measurement TRUTHFULLY.
    """
    from daemon.constants import (
        MEASUREMENT_SOURCE_NONE,
        MEASUREMENT_SOURCE_PRESERVED,
    )

    task_repo = TaskRepository(engine)
    _insert_instance(engine, "inst-w3merge")
    task_id = _create_task(engine, "inst-w3merge", "job-w3merge")

    # Seed a REAL pre-existing envelope: a partial lane write that
    # already carries the lane's measurement.
    original_content = "PARTIAL LANE MEASUREMENT"
    original_envelope = {
        "success": True,
        "message_id": "m-w3merge",
        "content": original_content,
        "partial": True,
        "extra_lane_key": {"nested": [1, 2, 3]},
    }
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE task SET result = :r WHERE id = :id"),
            {"r": json.dumps(original_envelope), "id": task_id},
        )

    stale = StaleTaskRecovery(task_repository=task_repo, message_repository=None)
    updated = stale.force_complete_task(task_id, "F10 drift")
    assert updated is not None, "the reconciler must have force-completed"

    # (i) the content survives BYTE-FOR-BYTE, and the other envelope
    #     keys survive too.
    parsed = json.loads(updated.result)
    assert parsed["content"] == original_content, (
        "W-3: the reconciler must PRESERVE a pre-existing content — "
        f"the lane's measurement is not the reconciler's to destroy. "
        f"Got {parsed.get('content')!r}"
    )
    assert original_content in updated.result, (
        "W-3: the preserved content must survive BYTE-FOR-BYTE in the "
        f"raw task.result. Got {updated.result!r}"
    )
    assert parsed["partial"] is True
    assert parsed["extra_lane_key"] == {"nested": [1, 2, 3]}, (
        "W-3: every pre-existing envelope key must be PRESERVED."
    )
    assert parsed["success"] is True
    assert parsed["message_id"] == "m-w3merge"

    # (ii) the block is present (the reconciler still settled the row).
    block = parsed[RECONCILIATION_RESERVED_KEY]
    assert isinstance(block, dict)
    assert block["reconciled"] is True
    assert block["completed_by"] == RECONCILER_ACTOR
    assert block["live_task_id"] == task_id

    # (iii) the measurement report is TRUTHFUL for the preserved case.
    assert block["measurement_recovered"] is True, (
        "W-3: a preserved pre-existing content IS a recovered "
        "measurement — reporting False would make 'recovered nothing' "
        "indistinguishable from 'never had anything'."
    )
    assert block["measurement_recovered_at_reconciliation"] is True
    assert block["measurement"] == original_content
    assert block["measurement_source"] == MEASUREMENT_SOURCE_PRESERVED

    # The reconciler's identity markers still ride the envelope.
    assert parsed["reconciled"] is True
    assert parsed["completed_by"] == RECONCILER_ACTOR

    # The READ-TIME normalisation keeps the truth.
    norm = _parse_task_reconciliation(updated, task_repo)
    assert norm is not None
    assert norm["measurement_recovered"] is True
    assert norm["measurement"] == original_content
    assert norm["measurement_source"] == MEASUREMENT_SOURCE_PRESERVED


@pytest.mark.asyncio
async def test_W3_no_measurement_reports_none_source(engine):
    """W-3: with NO pre-existing content the receipt says ``none``.

    The companion of the preserved case — the reconciler must not
    claim a measurement it never had, and the source marker must say
    so explicitly.
    """
    from daemon.constants import MEASUREMENT_SOURCE_NONE

    task_repo = TaskRepository(engine)
    _insert_instance(engine, "inst-w3none")
    task_id = _create_task(engine, "inst-w3none", "job-w3none")

    stale = StaleTaskRecovery(task_repository=task_repo, message_repository=None)
    updated = stale.force_complete_task(task_id, "F10 drift")
    assert updated is not None

    block = json.loads(updated.result)[RECONCILIATION_RESERVED_KEY]
    assert block["measurement_recovered"] is False
    assert block["measurement"] is None
    assert block["measurement_source"] == MEASUREMENT_SOURCE_NONE


def test_W4_owner_absent_repository_is_lookup_error():
    """W-4: NO OBSERVATION ⇒ never ``not_found``.

    ``not_found`` is a POSITIVE claim of absence ("I looked and the
    owner was not there"). When the repository handle is absent no
    lookup was made, so there is no observation to report — Ruling 4
    forbids a state without one. The live-task leg already reports
    ``unknown`` for the same no-observation case; the owner leg must
    agree.
    """
    from daemon.constants import OWNER_RESOLVABLE_LOOKUP_ERROR

    task = _TaskStub(
        id=7, work_id="job-noowner", status=TaskStatus.COMPLETED.value,
        instance_id="inst-noowner",
        result=json.dumps({
            RECONCILIATION_RESERVED_KEY: {
                "reconciled": True,
                "completed_by": RECONCILER_ACTOR,
                "live_task_id": 7,
                "live_task_status_at_reconciliation": "running",
                "owner_job_id": "job-noowner",
                "owner_instance_id": "inst-noowner",
                "reason": "r",
            }
        }),
    )

    block = _parse_task_reconciliation(task)  # NO repositories at all
    assert block is not None
    assert block["owner_resolvable"] == OWNER_RESOLVABLE_LOOKUP_ERROR, (
        "W-4: with no repository handle NO lookup was made — the owner "
        "state must be 'lookup_error', never 'not_found' (a positive "
        f"claim of absence with no observation). Got "
        f"{block['owner_resolvable']!r}"
    )
    assert block["owner_resolvable"] != "not_found"

    # A repository that IS present but resolves to nothing IS an
    # observation of absence — ``not_found`` is truthful there.
    class _EmptyJobRepo:
        def get(self, _job_id):
            return None

    block2 = _parse_task_reconciliation(task, None, _EmptyJobRepo())
    assert block2 is not None
    assert block2["owner_resolvable"] == "not_found", (
        "W-4: a repository that was consulted and found nothing IS an "
        "observation — 'not_found' is the truthful state there."
    )


def test_job_response_serializer_emits_reconciliation_keys():
    """W-1: the CUSTOM ``@model_serializer`` must EMIT the three keys.

    ``JobResponse`` serializes through a custom ``@model_serializer``
    that returns an explicit dict. A model FIELD is therefore not
    enough — unless the serializer emits the key, it never reaches the
    wire. This pin calls the serializer DIRECTLY (pydantic binds the
    serializer into the core schema at class-creation time, so a
    runtime monkeypatch of the method is inert — the only way to prove
    this pin is live is to delete the emissions at the source, which
    the gate does).

    With the emissions deleted, this node goes RED — and so does every
    A1-family node (the shared ``_a1_assertions`` helper asserts the
    serialized keys).
    """
    from daemon.routers.schemas import JobResponse

    resp = _real_job_response(reconciliation=_SAMPLE_BLOCK)
    emitted = JobResponse._serialize(resp)
    for _key in ("reconciliation", "reconciliation_block",
                 "drift_reconciliation"):
        assert _key in emitted, (
            f"W-1: the JobResponse serializer must EMIT {_key!r} by name — "
            "a model field the custom serializer omits never reaches the "
            f"wire. Emitted keys: {sorted(emitted)}"
        )
    assert emitted["reconciliation"] == _SAMPLE_BLOCK
    # The always-on contract: the keys are present even with no block.
    _empty = _real_job_response(reconciliation=None)
    _empty_emitted = JobResponse._serialize(_empty)
    for _key in ("reconciliation", "reconciliation_block",
                 "drift_reconciliation"):
        assert _key in _empty_emitted, (
            f"W-1: {_key!r} must be ALWAYS-ON on the wire (the same "
            "contract as the mission_* keys)."
        )
        assert _empty_emitted[_key] is None
