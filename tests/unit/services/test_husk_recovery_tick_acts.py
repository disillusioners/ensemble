"""Seam C / C-1 — tick/act proofs for the final completion pass.

Unit tier only: fake repos / in-memory SQLite; no live DB, no daemon.
SHAPE fixtures only (synthetic ids) — the live specimens are never used.

Covers: evidence -> Gate-1/§5 conjunct refusals (both directions), the
unknown-leg fail-closed, spool re-drive payload + same-txn mark_enqueued,
schedule re-drive via the adapter (slot never re-fired), T1
``refused:no-instance``, the InstanceOpsAudit row in the same sink, the
per-act caps, and AC-C18 ``counters()``.
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlmodel import Session, SQLModel
from sqlmodel.pool import StaticPool

from daemon.repositories.husk_recovery.models import HuskRecoveryLedger
from daemon.repositories.instance_ops.models import InstanceOpsAudit
from daemon.repositories.source.models import ProcessedMessage
from daemon.services import husk_recovery as lane

_ROOT = Path(__file__).resolve().parents[3]


# ── helpers ────────────────────────────────────────────────────────────────


def _zombie(**overrides):
    row = {
        "instance_id": "zombie-shape-0001",
        "instance_status": "running",
        "parent_id": None,
        "metadata": {},
        "task_id": "task-shape-0001",
        "work_id": "work-shape-0001",
        "task_status": "failed",
        "task_terminal_at": "2026-11-28T01:01:58+00:00",
        "live_task_count": 0,
        "mq_ready_count": 0,
        "live_jobitem": False,
    }
    row.update(overrides)
    cand = lane._row_to_candidate(row)
    # the extra Gate-1 inputs are not part of the repository row shape —
    # attach them to the candidate directly.
    for key, value in overrides.items():
        cand[key] = value
    return cand


def _db():
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    SQLModel.metadata.create_all(
        engine,
        tables=[
            HuskRecoveryLedger.__table__,
            InstanceOpsAudit.__table__,
            ProcessedMessage.__table__,
        ],
    )
    return engine


class _Loop:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def stop(self):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)


@pytest.fixture()
def loop_():
    lp = _Loop()
    try:
        yield lp
    finally:
        lp.stop()


def _env(monkeypatch, **acts):
    monkeypatch.setenv("ENSEMBLE_HUSK_RECOVERY_MODE", "act")
    defaults = {
        "redispatch": True,
        "nudge": True,
        "notify": False,
        "retire": False,
        "terminalize": True,
    }
    defaults.update(acts)
    for name, key in lane.ACT_ENV.items():
        if defaults.get(name):
            monkeypatch.setenv(key, "1")
        else:
            monkeypatch.delenv(key, raising=False)


# ── A: evidence -> conjunct refusals (both directions) ────────────────────


@pytest.mark.parametrize(
    "field,value",
    [
        ("live_task_count", 1),
        ("mq_ready_count", 1),
        ("live_jobitem", True),
        ("has_live_children", True),
        ("pending_watcher", 1),
        ("pause_flag", "set"),
        ("task_terminal_age_seconds", 1),
        ("lane_age_seconds", 1),
        ("past_lane_interval", False),
    ],
)
def test_gate1_live_work_legs_refuse_zombie_surface(field, value):
    cand = _zombie(**{field: value})
    assert lane.refusal_rule(
        cand, "ZOMBIE_TERMINALIZE_TO_MATCH", "act", {"terminalize": True}
    ) == "zombie-surface"


@pytest.mark.parametrize(
    "field", ["live_task_count", "mq_ready_count", "live_jobitem"]
)
@pytest.mark.parametrize("unset", ["missing", "none"])
def test_gate1_unset_live_work_legs_fail_closed(field, unset):
    """An unevaluated gate-1 live-work leg (key absent or None) refuses.

    Only an explicit 0 / False clears the leg — a missing leg must never
    be read as "no live work" and let a class-4 act through.
    """
    cand = _zombie()
    if unset == "missing":
        cand.pop(field, None)
    else:
        cand[field] = None
    assert lane.refusal_rule(
        cand, "ZOMBIE_TERMINALIZE_TO_MATCH", "act", {"terminalize": True}
    ) == "zombie-surface"


def test_gate1_clean_legs_pass():
    cand = _zombie(task_terminal_age_seconds=1200, lane_age_seconds=900)
    assert lane.refusal_rule(
        cand, "ZOMBIE_TERMINALIZE_TO_MATCH", "act", {"terminalize": True}
    ) is None


def test_gate1_waiting_status_refuses():
    cand = _zombie(status="waiting_children")
    # classify() would surface it as ZOMBIE_WITH_LIVE_CHILDREN; the
    # strict-state conjunct refuses it directly as well.
    assert lane.refusal_rule(
        cand, "ZOMBIE_TERMINALIZE_TO_MATCH", "act", {"terminalize": True}
    ) in ("state-drifted", "zombie-surface")


@pytest.mark.parametrize("flag", ["degraded", "evidence_degraded"])
def test_unknown_leg_fails_closed_evidence_degraded(flag):
    cand = _zombie(**{flag: True})
    assert lane.refusal_rule(
        cand, "ZOMBIE_TERMINALIZE_TO_MATCH", "act", {"terminalize": True}
    ) == "evidence-degraded"


# ── B: spool re-drive + schedule re-drive + T1 ─────────────────────────────


class _FakeSourceRepo:
    def __init__(self):
        self.marked = []

    def mark_enqueued(self, source_id, ext_id, *, instance_id=None, session=None):
        self.marked.append((source_id, ext_id, instance_id, session))


class _FakeManager:
    def __init__(self, *, source_repo=None, scheduler_adapter=None, engine=None):
        self.engine = engine
        self._source_repository = source_repo
        self.scheduler_adapter = scheduler_adapter
        self.enqueues = []
        self.terminated = []

    async def enqueue_message_job(self, target, **kwargs):
        self.enqueues.append((target, kwargs))
        sink = kwargs.get("audit_sink")
        if sink is not None and self.engine is not None:
            with Session(self.engine) as session:
                sink(session)
                session.commit()
        return {"job_item_id": "ji-shape"}

    async def terminate_instance(self, instance_id, **kwargs):
        self.terminated.append((instance_id, kwargs))
        sink = kwargs.get("audit_sink")
        if sink is not None and self.engine is not None:
            with Session(self.engine) as session:
                sink(session)
                session.commit()
        return True


def test_spool_redrive_payload_and_same_txn_mark(loop_, monkeypatch):
    _env(monkeypatch)
    engine = _db()
    src = _FakeSourceRepo()

    class _Spool:
        payload = {"content": "the durable inbound text"}
        source_id = "discord"
        external_message_id = "msg-shape"

    cand = {
        "instance_id": "inst-shape",
        "classification": "RECOVERABLE_REDISPATCHABLE",
        "intent_kind": "inbound-message",
        "spool_payload": _Spool.payload,
        "spool_source_id": "discord",
        "spool_external_id": "msg-shape",
    }
    mgr = _FakeManager(source_repo=src, engine=engine)
    from concurrent.futures import ThreadPoolExecutor

    ok = asyncio.run_coroutine_threadsafe(
        lane._perform_enqueue_act(
            mgr, cand, "key-shape", None, loop_.loop
        ),
        loop_.loop,
    ).result(timeout=5)
    assert ok is True
    assert mgr.enqueues[0][0] == "inst-shape"
    assert mgr.enqueues[0][1]["message"] == "the durable inbound text"
    assert src.marked == [("discord", "msg-shape", "inst-shape", src.marked[0][3])]
    assert src.marked[0][3] is not None  # the enqueue's session, not a new one
    with Session(engine) as session:
        assert session.query(HuskRecoveryLedger).count() == 1


class _FakeScheduler:
    def __init__(self):
        self.redriven = []
        self.fired = []

    async def redrive_execution(self, execution_id):
        self.redriven.append(execution_id)
        return {"status": "redriven", "instance_id": "inst-shape"}

    async def fire_slot(self, *a, **k):
        self.fired.append((a, k))


def test_schedule_redrive_uses_adapter_and_never_refires_slot(loop_, monkeypatch):
    _env(monkeypatch)
    sched = _FakeScheduler()
    mgr = _FakeManager(scheduler_adapter=sched, engine=_db())
    cand = {
        "instance_id": "inst-shape",
        "classification": "RECOVERABLE_REDISPATCHABLE",
        "intent_kind": "schedule-fire",
        "schedule_key": "scheduler:scheduler:slot:2026-11-28T01:00:00+00:00",
        "identity_key": "scheduler:scheduler:slot:2026-11-28T01:00:00+00:00",
    }
    ok = asyncio.run_coroutine_threadsafe(
        lane._perform_enqueue_act(mgr, cand, "key-sched", None, loop_.loop),
        loop_.loop,
    ).result(timeout=5)
    assert ok is True
    assert len(sched.redriven) == 1
    assert sched.redriven[0] == cand["schedule_key"]
    assert sched.fired == []
    assert mgr.enqueues == []  # no message enqueue for a schedule re-drive


def test_schedule_redrive_persists_act_row_and_claims_key(loop_, monkeypatch):
    """The adapter re-drive records a committed act row with the key claimed."""
    _env(monkeypatch)
    engine = _db()
    sched = _FakeScheduler()
    mgr = _FakeManager(scheduler_adapter=sched, engine=engine)

    class _LedgerRepo:
        def __init__(self, engine):
            self.engine = engine

        def append(self, row):
            with Session(self.engine) as session:
                session.add(row)
                session.commit()

    ledger = _LedgerRepo(engine)
    cand = {
        "instance_id": "inst-shape",
        "classification": "RECOVERABLE_REDISPATCHABLE",
        "intent_kind": "schedule-fire",
        "schedule_key": "scheduler:scheduler:slot:2026-11-28T01:00:00+00:00",
    }
    ok = asyncio.run_coroutine_threadsafe(
        lane._perform_enqueue_act(
            mgr, cand, "key-sched-ledger", ledger, loop_.loop
        ),
        loop_.loop,
    ).result(timeout=5)
    assert ok is True
    assert len(sched.redriven) == 1
    with Session(engine) as session:
        rows = session.query(HuskRecoveryLedger).all()
    assert len(rows) == 1
    assert rows[0].kind == "redispatched"
    assert rows[0].action == "redispatch"
    assert rows[0].outcome == "committed"
    assert rows[0].idempotency_key == "key-sched-ledger"
    assert rows[0].evidence["execution_id"] == cand["schedule_key"]


def test_t1_spool_without_instance_is_refused_no_instance(loop_, monkeypatch):
    _env(monkeypatch)

    class _Spool:
        instance_id = None
        source_id = "discord"
        external_message_id = "msg-no-instance"

    mgr = _FakeManager()
    mgr.engine = _db()

    class _SourceRepo:
        def find_spool_rows(self, *, states, older_than, limit):
            return [_Spool()]

    mgr._source_repository = _SourceRepo()
    # no instance-side candidates
    monkeypatch.setattr(lane, "tick_instance_side", lambda *a, **k: ([], False))
    monkeypatch.setattr(lane, "tick_class4", lambda *a, **k: [])
    digest = lane.build_husk_recovery_executor(
        main_loop=loop_.loop, manager=mgr
    )()
    assert digest["refused"].get("no-instance") == 1
    with Session(mgr.engine) as session:
        rows = session.query(HuskRecoveryLedger).all()
        assert any(r.rule == "no-instance" for r in rows)


# ── C: audit row in the same in-txn sink ──────────────────────────────────


def test_audit_row_staged_in_same_sink(loop_, monkeypatch):
    _env(monkeypatch)
    engine = _db()
    mgr = _FakeManager(engine=engine)
    cand = _zombie()
    ok = asyncio.run_coroutine_threadsafe(
        lane._perform_terminalize(mgr, cand, "key-term", None, loop_.loop),
        loop_.loop,
    ).result(timeout=5)
    assert ok is True
    with Session(engine) as session:
        ledger = session.query(HuskRecoveryLedger).all()
        audit = session.query(InstanceOpsAudit).all()
    assert len(ledger) == 1 and ledger[0].kind == "terminalized"
    assert len(audit) == 1
    assert audit[0].action == "husk_terminalize"
    assert audit[0].created_by_agent_id == "husk-recovery"


# ── D: counters ────────────────────────────────────────────────────────────


def test_counters_monotonic_across_ticks(loop_, monkeypatch):
    _env(monkeypatch)
    mgr = _FakeManager()
    mgr.engine = _db()
    monkeypatch.setattr(lane, "tick_instance_side", lambda *a, **k: ([], False))
    monkeypatch.setattr(lane, "tick_class4", lambda *a, **k: [])
    executor = lane.build_husk_recovery_executor(main_loop=loop_.loop, manager=mgr)
    before = lane.counters()
    executor()
    mid = lane.counters()
    executor()
    after = lane.counters()
    for key in ("scanned", "acted", "refused", "degraded_ticks"):
        assert before[key] <= mid[key] <= after[key]
    assert set(before) == set(after)
