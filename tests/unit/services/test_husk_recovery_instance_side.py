"""Seam C / C-1 — the tick's step (1): the instance-side candidate pass.

The never-dispatched family has ONE candidate source (seam-c §3 step 1):
the lane's own SQL — EXACTLY ``never_dispatched_state_expr()`` ∧ the
per-kind age bound ∧ the actionable-intent filter — with EVERY H leg
DELEGATED to the Seam-B detector (``_husk_row_local_candidate`` for the
row-local legs, ``_husk_flagged_rows`` for the batched evidence legs).

These tests drive the REAL lane functions against a REAL SQLite database
(the ``instances`` / ``message_queue`` / ``task`` tables are real tables
here, so the composed SQL is really executed) — the fakes are only the
manager's repository accessors the delegated legs use.

Fixtures are SHAPE fixtures only (synthetic uuids) — the live specimens
``4ae353b5`` / ``375b80f3`` are never referenced.
"""

from __future__ import annotations

import asyncio
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel

from daemon.repositories.husk_recovery.models import HuskRecoveryLedger
from daemon.repositories.instance.models import Instance
from daemon.repositories.job_queue.models import JobItem
from daemon.repositories.factory import create_instance_repository
from daemon.repositories.instance.repository import never_dispatched_state_expr
from daemon.repositories.message_queue.models import MessageQueue
from daemon.repositories.task.models import Task
from daemon.services import husk_recovery as lane

_ROOT = Path(__file__).resolve().parents[3]


# ── fixtures ─────────────────────────────────────────────────────────────


@pytest.fixture()
def db_engine():
    """A REAL SQLite database carrying the three tables the lane's SQL reads."""
    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(
        engine,
        tables=[
            Instance.__table__,
            MessageQueue.__table__,
            Task.__table__,
            JobItem.__table__,
            HuskRecoveryLedger.__table__,
        ],
    )
    # The detector's E7 leg probes the `checkpoints` table (LangGraph's
    # own schema — not a SQLModel table).  It is created here so the
    # delegated evidence legs run COMPLETE (a missing table degrades the
    # leg, which is a different behaviour under test).
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS checkpoints ("
                "thread_id TEXT NOT NULL, checkpoint_ns TEXT NOT NULL DEFAULT '',"
                "checkpoint_id TEXT NOT NULL, parent_checkpoint_id TEXT,"
                "type TEXT, checkpoint BLOB, metadata BLOB, PRIMARY KEY"
                " (thread_id, checkpoint_ns, checkpoint_id))"
            )
        )
    yield engine
    engine.dispose()


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _add_instance(
    engine,
    instance_id: str,
    *,
    status: str = "idle",
    version: int = 1,
    created_at: datetime | None = None,
    last_activity_at: datetime | None = None,
    metadata: dict | None = None,
    parent_id: str | None = None,
) -> None:
    """One instance row — SHAPE ONLY, synthetic uuids."""
    now = datetime.now(timezone.utc)
    created = created_at or (now - timedelta(days=3))
    with Session(engine) as session:
        session.add(
            Instance(
                instance_id=instance_id,
                agent_id="leader",
                agent_dir="/tmp/agents-ensemble/leader",
                status=status,
                version=version,
                instance_metadata=metadata or {},
                created_at=_iso(created),
                updated_at=_iso(now),
                last_activity_at=last_activity_at,
                parent_id=parent_id,
            )
        )
        session.commit()


def _add_message_row(engine, instance_id: str) -> None:
    with Session(engine) as session:
        session.add(
            MessageQueue(
                instance_id=instance_id,
                content="a message",
                source="discord",
                message_id=f"mq-{instance_id}",
            )
        )
        session.commit()


def _add_task_row(engine, instance_id: str) -> None:
    with Session(engine) as session:
        session.add(
            Task(
                instance_id=instance_id,
                status="pending",
                task_type="generic",
                prompt="a task",
            )
        )
        session.commit()


class _Loop:
    """A real event loop in its own thread (the DB_OFFLOAD hand-off)."""

    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(
            target=self._run, daemon=True, name="husk-c1-instance-side-loop"
        )
        self.thread.start()

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def stop(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)


@pytest.fixture()
def loop_():
    lp = _Loop()
    try:
        yield lp
    finally:
        lp.stop()


class _Manager:
    """The manager surface the delegated legs and the lane's SQL need."""

    def __init__(self, engine) -> None:
        self.engine = engine
        self._instance_repository = create_instance_repository(
            engine=engine, create_tables=False
        )


# ── the lane's own SQL (W-5) ─────────────────────────────────────────────


def test_ac_c19_the_lane_sql_is_the_single_home_state_expr_and_nothing_else():
    """AC-C19: the lane composes the SINGLE-HOME state expression.

    The lane's SQL is EXACTLY ``never_dispatched_state_expr()`` ∧ the age
    bound ∧ the intent filter — no re-expression of an evidence leg.
    """
    source = (_ROOT / "daemon/services/husk_recovery.py").read_text()
    for token in (
        "select(MessageQueue",
        "select(Task",
        "question_pack",
        "pause_marker",
    ):
        assert token not in source, f"the lane re-expresses {token!r}"
    assert "exists(select(" not in source.lower()
    # the single-home factory IS the lane's state leg
    assert "never_dispatched_state_expr()" in source


def test_the_state_expression_is_the_single_home_factory():
    """The lane's state leg IS the repository's one factory."""
    # the factory compiles to idle ∧ version==1 ∧ ¬∃msg ∧ ¬∃task
    assert never_dispatched_state_expr() is not None


# ── the per-kind age floor (R3) ──────────────────────────────────────────


def test_ac_c_r3_the_floor_is_900s_for_a_stamped_inbound_and_86400s_otherwise():
    """R3: the 900 s floor is the STAMPED INBOUND's; every other kind 86400 s."""
    assert lane._floor_for_intent("inbound-message") == lane.HUSK_MIN_AGE_SECONDS
    assert lane.HUSK_MIN_AGE_SECONDS == 900
    assert lane._floor_for_intent("schedule-fire") == (
        lane.DEFAULT_HUSK_MIN_AGE_SECONDS
    )
    assert lane._floor_for_intent("spawn-brief") == lane.DEFAULT_HUSK_MIN_AGE_SECONDS
    assert lane._floor_for_intent(None) == lane.DEFAULT_HUSK_MIN_AGE_SECONDS
    assert lane.DEFAULT_HUSK_MIN_AGE_SECONDS == 86400


# ── step (1) — the instance-side candidate pass ──────────────────────────


def test_step1_a_stale_stamped_inbound_is_a_candidate(db_engine):
    """A stale, never-dispatched, stamped inbound reaches the candidate list."""
    _add_instance(
        db_engine,
        "husk-inbound-0001",
        metadata={"dispatch_intent": {"kind": "inbound-message", "v": 1}},
    )
    mgr = _Manager(db_engine)
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc)
    )
    assert degraded is False
    assert [c["instance_id"] for c in candidates] == ["husk-inbound-0001"]
    cand = candidates[0]
    assert cand["source"] == "never-dispatched"
    assert cand["intent"] == "inbound-message"


def test_step1_a_fresh_stamped_inbound_is_below_the_floor(db_engine):
    """A 10-minute-old inbound is BELOW the 900 s floor ⇒ not a candidate."""
    _add_instance(
        db_engine,
        "husk-inbound-fresh",
        created_at=datetime.now(timezone.utc) - timedelta(seconds=600),
        metadata={"dispatch_intent": {"kind": "inbound-message", "v": 1}},
    )
    mgr = _Manager(db_engine)
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc)
    )
    assert degraded is False
    assert candidates == []


def test_step1_a_stale_schedule_fire_is_below_the_86400s_floor(db_engine):
    """A 10-minute-old schedule-fire is BELOW the 86400 s floor ⇒ excluded.

    The floor is threaded PER KIND: the 900 s floor belongs to the stamped
    inbound only.
    """
    _add_instance(
        db_engine,
        "husk-schedule-young",
        created_at=datetime.now(timezone.utc) - timedelta(seconds=600),
        metadata={"dispatch_intent": {"kind": "schedule-fire", "v": 1}},
    )
    mgr = _Manager(db_engine)
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc)
    )
    assert degraded is False
    assert candidates == []


def test_step1_a_stale_schedule_fire_past_the_86400s_floor_is_a_candidate(
    db_engine,
):
    """A 3-day-old schedule-fire IS past the 86400 s floor ⇒ a candidate."""
    _add_instance(
        db_engine,
        "husk-schedule-old",
        metadata={"dispatch_intent": {"kind": "schedule-fire", "v": 1}},
    )
    mgr = _Manager(db_engine)
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc)
    )
    assert degraded is False
    assert [c["instance_id"] for c in candidates] == ["husk-schedule-old"]


def test_step1_the_sql_age_bound_is_per_kind(db_engine):
    """The lane's SQL age bound is PER KIND (the SQL leg itself).

    The delegated Python floor is a SECOND line of defence; this pin
    holds the SQL bound itself, so a collapse of the per-kind CASE to a
    single floor is caught at the SQL.
    """
    now = datetime.now(timezone.utc)
    # BOTH rows are 1800 s old — PAST the 900 s floor, far SHORT of the
    # 86400 s floor.  The per-kind SQL bound is the ONLY thing that can
    # separate them.
    _add_instance(
        db_engine,
        "husk-sql-young-schedule",
        created_at=now - timedelta(seconds=1800),
        metadata={"dispatch_intent": {"kind": "schedule-fire", "v": 1}},
    )
    _add_instance(
        db_engine,
        "husk-sql-young-inbound",
        created_at=now - timedelta(seconds=1800),
        metadata={"dispatch_intent": {"kind": "inbound-message", "v": 1}},
    )
    mgr = _Manager(db_engine)
    rows = lane._instance_side_rows(
        mgr, now=now, limit=lane.CLASSIFY_CAP_PER_TICK
    )
    ids = {row.instance_id for row in rows}
    # the 1800 s-old INBOUND passes the 900 s floor; the 1800 s-old
    # SCHEDULE does not pass the 86400 s floor.
    assert "husk-sql-young-inbound" in ids
    assert "husk-sql-young-schedule" not in ids


def test_step1_the_sql_intent_filter_excludes_a_non_actionable_kind(db_engine):
    """The lane's SQL carries the actionable-intent filter."""
    _add_instance(
        db_engine,
        "husk-sql-by-design",
        metadata={"dispatch_intent": {"kind": "none-by-design", "v": 1}},
    )
    mgr = _Manager(db_engine)
    rows = lane._instance_side_rows(
        mgr, now=datetime.now(timezone.utc), limit=lane.CLASSIFY_CAP_PER_TICK
    )
    assert "husk-sql-by-design" not in {row.instance_id for row in rows}


def test_step1_the_sql_state_leg_is_the_strict_state(db_engine):
    """The lane's SQL carries the strict-state leg (idle ∧ version==1)."""
    _add_instance(
        db_engine,
        "husk-sql-running",
        status="running",
        metadata={"dispatch_intent": {"kind": "inbound-message", "v": 1}},
    )
    _add_instance(
        db_engine,
        "husk-sql-versioned",
        version=2,
        metadata={"dispatch_intent": {"kind": "inbound-message", "v": 1}},
    )
    mgr = _Manager(db_engine)
    rows = lane._instance_side_rows(
        mgr, now=datetime.now(timezone.utc), limit=lane.CLASSIFY_CAP_PER_TICK
    )
    ids = {row.instance_id for row in rows}
    assert "husk-sql-running" not in ids
    assert "husk-sql-versioned" not in ids


def test_step1_a_row_with_a_message_row_is_evidence_carrying(db_engine):
    """A row WITH a message_queue row is not a never-dispatched husk."""
    _add_instance(
        db_engine,
        "husk-with-mq",
        metadata={"dispatch_intent": {"kind": "inbound-message", "v": 1}},
    )
    _add_message_row(db_engine, "husk-with-mq")
    mgr = _Manager(db_engine)
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc)
    )
    assert degraded is False
    assert candidates == []


def test_step1_a_row_with_a_task_row_is_evidence_carrying(db_engine):
    """A row WITH a task row is not a never-dispatched husk."""
    _add_instance(
        db_engine,
        "husk-with-task",
        metadata={"dispatch_intent": {"kind": "inbound-message", "v": 1}},
    )
    _add_task_row(db_engine, "husk-with-task")
    mgr = _Manager(db_engine)
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc)
    )
    assert degraded is False
    assert candidates == []


def test_step1_a_running_row_is_out_of_the_strict_state(db_engine):
    """A `running` row is OUT of G (idle ∧ version==1) ⇒ not a candidate."""
    _add_instance(
        db_engine,
        "husk-running",
        status="running",
        metadata={"dispatch_intent": {"kind": "inbound-message", "v": 1}},
    )
    mgr = _Manager(db_engine)
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc)
    )
    assert degraded is False
    assert candidates == []


def test_step1_a_none_by_design_stamp_is_excluded_by_the_intent_filter(
    db_engine,
):
    """A `none-by-design` stamp is not an actionable intent ⇒ excluded."""
    _add_instance(
        db_engine,
        "husk-by-design",
        metadata={"dispatch_intent": {"kind": "none-by-design", "v": 1}},
    )
    mgr = _Manager(db_engine)
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc)
    )
    assert degraded is False
    assert candidates == []


def test_step1_a_row_with_live_activity_is_not_a_spawn_stamp_only(db_engine):
    """A row whose activity is OUTSIDE the spawn-stamp window is excluded.

    The activity conjunct is a DELEGATED leg (the detector's), not a
    re-expression in the lane.
    """
    now = datetime.now(timezone.utc)
    _add_instance(
        db_engine,
        "husk-active",
        created_at=now - timedelta(days=3),
        last_activity_at=now - timedelta(hours=2),
        metadata={"dispatch_intent": {"kind": "inbound-message", "v": 1}},
    )
    mgr = _Manager(db_engine)
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc)
    )
    assert degraded is False
    assert candidates == []


def test_step1_a_degraded_leg_is_surfaced_as_degraded(db_engine):
    """A missing repository ⇒ DEGRADED (never a clean "0 candidates")."""
    _add_instance(
        db_engine,
        "husk-degraded",
        metadata={"dispatch_intent": {"kind": "inbound-message", "v": 1}},
    )

    class _NoRepo(_Manager):
        def __init__(self, engine):
            super().__init__(engine)
            self._instance_repository = None

    mgr = _NoRepo(db_engine)
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc)
    )
    assert candidates == []
    assert degraded is True


def test_step1_the_shared_slice_is_bounded_by_the_shared_cap(db_engine):
    """Step (1)'s candidates travel through the SHARED cap (§3)."""
    source = (_ROOT / "daemon/services/husk_recovery.py").read_text()
    assert "shared_candidates = instance_candidates[:CLASSIFY_CAP_PER_TICK]" in source


# ── the executor wires step (1) into the canonical tick ──────────────────


def test_the_executor_runs_step1_and_reports_its_candidates(db_engine, loop_):
    """The REAL executor runs step (1) ⇒ the candidate reaches the digest."""
    _add_instance(
        db_engine,
        "husk-exec-0001",
        metadata={"dispatch_intent": {"kind": "inbound-message", "v": 1}},
    )
    mgr = _Manager(db_engine)
    mgr._task_repository = None
    executor = lane.build_husk_recovery_executor(
        main_loop=loop_.loop, manager=mgr, engine=db_engine
    )
    digest = executor()
    assert digest["scanned"] >= 1
    assert digest["by_class"].get("RECOVERABLE_REUSABLE_PAYLOAD_LOST", 0) >= 1
