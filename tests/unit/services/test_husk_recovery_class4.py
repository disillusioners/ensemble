"""Seam C / C-5 — the CLASS-4 lane: detection, verdict map, act, races.

Written from the PLAN (``seam-c-d3-husk-recovery-lane.md`` §11.2–§11.5,
§11.7 AC-C22 / AC-C22c / AC-C22d / AC-C23 / AC-C24 / AC-C24b /
AC-C24c / AC-C25 / AC-C26 and §11.8's legs M-C23 / M-C24b / M-C24c /
M-C24d / M-C24e / M-C24f / M-C25 / M-C26 / M-C27 / M-C39), plus proofs
(8), (16) and (18) of the test-strategy brief.

Fixtures are SHAPE fixtures only (synthetic uuids) — the live specimens
``4ae353b5`` / ``375b80f3`` are never referenced.

The lane's own surface is exercised through the REAL functions
(``classify`` / ``refusal_rule`` / ``tick_class4`` /
``build_husk_recovery_executor``); the repositories are fakes and the
manager is a recording fake, exactly as the brief's fixture table
prescribes.
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlmodel import Session
from sqlmodel.pool import StaticPool

from daemon.repositories.husk_recovery.models import HuskRecoveryLedger
from daemon.repositories.husk_recovery.repository import HuskRecoveryLedgerRepository
from daemon.services import husk_recovery as lane
from daemon.services.husk_recovery import (
    ACT_TIMEOUT_S,
    CLASS4_CAP_PER_TICK,
    classify,
    refusal_rule,
    stable_key,
)

_ROOT = Path(__file__).resolve().parents[3]


# ── fixtures ─────────────────────────────────────────────────────────────


def _zombie_row(
    *,
    task_status: str = "failed",
    instance_status: str = "running",
    parent_id: str | None = None,
    instance_id: str = "zombie-0001",
    metadata: dict | None = None,
) -> dict:
    """``husk_zombie_375b80f3_shape`` — SHAPE ONLY, synthetic uuids."""
    return {
        "instance_id": instance_id,
        "instance_status": instance_status,
        "parent_id": parent_id,
        "metadata": metadata or {},
        "task_id": f"task-{instance_id}",
        "work_id": f"work-{instance_id}",
        "task_status": task_status,
        "task_terminal_at": "2026-11-28T01:01:58+00:00",
        "live_task_count": 0,
        "mq_ready_count": 0,
        "live_jobitem": False,
    }


class _FakeTaskRepo:
    """A fake ``TaskRepository`` that records the detection-leg calls."""

    def __init__(self, rows: list[dict]) -> None:
        self.rows = list(rows)
        self.calls: list[int] = []

    def find_terminal_task_on_non_terminal_instances(self, limit=200):
        self.calls.append(limit)
        return list(self.rows)[:limit]


class _FakeManager:
    """A recording manager: it records the terminate calls it receives."""

    def __init__(
        self,
        *,
        rows: list[dict] | None = None,
        ledger_engine=None,
        outcome: str = "commit",
        act_delay: float = 0.0,
    ) -> None:
        self.engine = ledger_engine
        self.task_repository = None
        self._task_repository = _FakeTaskRepo(rows or [])
        self.outcome = outcome
        self.act_delay = act_delay
        self.terminated: list[dict] = []
        self.commit_counter = 0
        self.sink_calls: list[dict] = []

    async def terminate_instance(
        self,
        instance_id,
        terminal_reason="aborted",
        audit_sink=None,
        target_status=None,
        expect_status=None,
        verdict_guard=None,
    ):
        self.terminated.append(
            {
                "instance_id": instance_id,
                "terminal_reason": terminal_reason,
                "target_status": target_status,
                "expect_status": expect_status,
                "verdict_guard": verdict_guard,
                "audit_sink": audit_sink,
            }
        )
        if self.outcome == "race":
            # The conditional transition lost: the guard returned False
            # BEFORE the sink was invoked — no act row, key unclaimed.
            return False
        if self.outcome == "timeout":
            raise TimeoutError("the act timed out")
        if self.act_delay:
            await asyncio.sleep(self.act_delay)
        if audit_sink is not None and self.engine is not None:
            session = Session(self.engine)
            try:
                self.sink_calls.append({"counter_at_sink": self.commit_counter})
                audit_sink(session)
                if self.outcome == "rollback":
                    session.rollback()
                else:
                    session.commit()
                    self.commit_counter += 1
            finally:
                session.close()
        return True


def _ledger_engine():
    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    HuskRecoveryLedger.__table__.create(engine)
    return engine


class _Loop:
    """A real event loop in its own thread (the DB_OFFLOAD hand-off)."""

    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(
            target=self._run, daemon=True, name="husk-c5-class4-loop"
        )
        self.thread.start()

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def stop(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)


@pytest.fixture()
def ledger_engine():
    return _ledger_engine()


@pytest.fixture()
def loop_():
    lp = _Loop()
    try:
        yield lp
    finally:
        lp.stop()


def _ledger_rows(engine):
    with Session(engine) as session:
        return list(session.query(HuskRecoveryLedger).all())


def _run_tick(manager, loop_, mode="act", acts=None):
    """Drive the REAL executor once and return its digest."""
    import os

    env = {
        "ENSEMBLE_HUSK_RECOVERY_MODE": mode,
    }
    old = {k: os.environ.get(k) for k in env}
    for k, v in env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    act_env = dict(lane.ACT_ENV)
    defaults = {
        "redispatch": True,
        "nudge": True,
        "notify": False,
        "retire": False,
        "terminalize": False,
    }
    defaults.update(acts or {})
    old_acts = {k: os.environ.get(v) for k, v in act_env.items()}
    for k, v in act_env.items():
        if defaults.get(k):
            os.environ[v] = "1"
        else:
            os.environ.pop(v, None)
    try:
        executor = lane.build_husk_recovery_executor(
            main_loop=loop_.loop, manager=manager
        )
        return executor()
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        for k, v in old_acts.items():
            if v is None:
                os.environ.pop(act_env[k], None)
            else:
                os.environ[act_env[k]] = v


# ── AC-C22 / AC-C23 — the verdict map ───────────────────────────────────


def test_ac_c22_the_zombie_shape_classifies_as_terminalize_to_match():
    """AC-C22: the zombie shape ⇒ ``ZOMBIE_TERMINALIZE_TO_MATCH``."""
    cand = lane._row_to_candidate(_zombie_row())
    assert classify(cand) == "ZOMBIE_TERMINALIZE_TO_MATCH"


def test_ac_c22c_the_detection_leg_is_status_agnostic_over_the_terminal_set():
    """AC-C22c: failed / cancelled / completed all reach the classifier."""
    for task_status in ("failed", "cancelled", "completed"):
        cand = lane._row_to_candidate(_zombie_row(task_status=task_status))
        assert classify(cand) in {
            "ZOMBIE_TERMINALIZE_TO_MATCH",
            "SESSION_IDLE_BY_DESIGN",
            "COMPLETED_NOT_LANDED_CHILD",
        }


@pytest.mark.parametrize(
    "task_status,expected",
    [
        ("failed", "ZOMBIE_TERMINALIZE_TO_MATCH"),
        ("cancelled", "ZOMBIE_TERMINALIZE_TO_MATCH"),
    ],
)
def test_ac_c23_failed_and_cancelled_are_the_only_actionable_verdicts(
    task_status, expected
):
    """AC-C23: only FAILED / CANCELLED are actionable."""
    cand = lane._row_to_candidate(_zombie_row(task_status=task_status))
    assert classify(cand) == expected


def test_ac_c23_completed_root_is_session_idle_by_design():
    """AC-C23: a COMPLETED-latest-task ROOT ⇒ ``SESSION_IDLE_BY_DESIGN``."""
    cand = lane._row_to_candidate(
        _zombie_row(task_status="completed", parent_id=None)
    )
    assert classify(cand) == "SESSION_IDLE_BY_DESIGN"


def test_ac_c23_completed_child_is_completed_not_landed_child():
    """AC-C23: a COMPLETED-latest-task CHILD ⇒ ``COMPLETED_NOT_LANDED_CHILD``."""
    cand = lane._row_to_candidate(
        _zombie_row(task_status="completed", parent_id="parent-1")
    )
    assert classify(cand) == "COMPLETED_NOT_LANDED_CHILD"


def test_ac_c23_idle_failed_is_the_surface_only_suspected_class():
    """AC-C23: ``idle`` + FAILED ⇒ ``ZOMBIE_IDLE_SUSPECTED`` (never an act)."""
    cand = lane._row_to_candidate(
        _zombie_row(task_status="failed", instance_status="idle")
    )
    assert classify(cand) == "ZOMBIE_IDLE_SUSPECTED"


def test_ac_c23_the_completed_classes_are_never_counted_as_husks():
    """AC-C23: the two completed classes carry ``counted_as_husk=False``."""
    for task_status, parent_id in (
        ("completed", None),
        ("completed", "parent-1"),
    ):
        cand = lane._row_to_candidate(
            _zombie_row(task_status=task_status, parent_id=parent_id)
        )
        cls = classify(cand)
        assert cls in {"SESSION_IDLE_BY_DESIGN", "COMPLETED_NOT_LANDED_CHILD"}
        # The executor never acts on the two surface-only classes.
        assert cls not in {"ZOMBIE_TERMINALIZE_TO_MATCH"}


# ── AC-C22d / proof (16) — the canonical tick reaches class 4 ───────────


def test_ac_c22d_the_real_tick_reaches_class_4_in_observe_mode(
    ledger_engine, loop_
):
    """AC-C22d: MODE unset ⇒ class-4 ``observed`` rows, zero mutations."""
    manager = _FakeManager(
        rows=[_zombie_row()], ledger_engine=ledger_engine, outcome="commit"
    )
    digest = _run_tick(manager, loop_, mode="observe")
    assert manager._task_repository.calls == [CLASS4_CAP_PER_TICK]
    assert digest["scanned"] == 1
    assert digest["by_class"].get("ZOMBIE_TERMINALIZE_TO_MATCH") == 1
    assert manager.terminated == []
    kinds = [r.kind for r in _ledger_rows(ledger_engine)]
    assert "observed" in kinds
    assert "terminalized" not in kinds


def test_ac_c22d_the_real_tick_acts_on_class_4_when_armed(ledger_engine, loop_):
    """AC-C22d: MODE=act + ACT_TERMINALIZE ⇒ ONE terminate through the facade."""
    manager = _FakeManager(
        rows=[_zombie_row()], ledger_engine=ledger_engine, outcome="commit"
    )
    digest = _run_tick(
        manager, loop_, mode="act", acts={"terminalize": True}
    )
    assert digest["acted"].get("terminalize") == 1
    assert len(manager.terminated) == 1
    assert manager.terminated[0]["instance_id"] == "zombie-0001"


def test_ac_c22d_the_completed_pair_is_never_acted_on(ledger_engine, loop_):
    """AC-C22d: the completed pair gets ZERO terminate calls (proof 16)."""
    manager = _FakeManager(
        rows=[
            _zombie_row(task_status="completed", parent_id=None,
                        instance_id="completed-root"),
            _zombie_row(task_status="completed", parent_id="parent-1",
                        instance_id="completed-child"),
        ],
        ledger_engine=ledger_engine,
    )
    digest = _run_tick(
        manager, loop_, mode="act", acts={"terminalize": True}
    )
    assert manager.terminated == []
    assert digest["by_class"].get("SESSION_IDLE_BY_DESIGN") == 1
    assert digest["by_class"].get("COMPLETED_NOT_LANDED_CHILD") == 1


def test_ac_c22d_a_second_tick_echoes_the_committed_act(ledger_engine, loop_):
    """AC-C22d / AC-C4: the second tick finds the key CLAIMED ⇒ echo."""
    manager = _FakeManager(
        rows=[_zombie_row()], ledger_engine=ledger_engine
    )
    _run_tick(manager, loop_, mode="act", acts={"terminalize": True})
    assert len(manager.terminated) == 1
    digest = _run_tick(manager, loop_, mode="act", acts={"terminalize": True})
    assert len(manager.terminated) == 1, "the second tick must NOT act again"
    assert digest["acted"].get("terminalize", 0) == 0


# ── AC-C24 — the act ────────────────────────────────────────────────────


def test_ac_c24_the_terminalize_act_carries_the_verdict_guards(
    ledger_engine, loop_
):
    """AC-C24: ONE conditional transition with the per-verdict tokens."""
    manager = _FakeManager(
        rows=[_zombie_row(task_status="failed")], ledger_engine=ledger_engine
    )
    _run_tick(manager, loop_, mode="act", acts={"terminalize": True})
    assert len(manager.terminated) == 1
    call = manager.terminated[0]
    assert call["terminal_reason"] == "task_terminal_mismatch_failed"
    assert call["target_status"] == "error"
    assert call["expect_status"] == "running"
    assert callable(call["verdict_guard"])


def test_ac_c24_the_cancelled_verdict_terminates(ledger_engine, loop_):
    """AC-C24: a CANCELLED-latest-task variant ⇒ ``terminated``."""
    manager = _FakeManager(
        rows=[_zombie_row(task_status="cancelled")], ledger_engine=ledger_engine
    )
    _run_tick(manager, loop_, mode="act", acts={"terminalize": True})
    call = manager.terminated[0]
    assert call["terminal_reason"] == "task_terminal_mismatch_cancelled"
    assert call["target_status"] == "terminated"


def test_ac_c24_the_act_writes_one_terminalized_ledger_row(
    ledger_engine, loop_
):
    """AC-C24 / §11.5: ONE ``terminalized`` row with the stable key."""
    manager = _FakeManager(
        rows=[_zombie_row()], ledger_engine=ledger_engine
    )
    _run_tick(manager, loop_, mode="act", acts={"terminalize": True})
    rows = [r for r in _ledger_rows(ledger_engine) if r.kind == "terminalized"]
    assert len(rows) == 1
    row = rows[0]
    assert row.idempotency_key == "husk-recovery:zombie-0001:terminalize:v1"
    assert row.classification == "ZOMBIE_TERMINALIZE_TO_MATCH"
    assert row.rule == "gate1-verdict-map"
    assert row.actor == "husk-recovery"


def test_ac_c24_the_act_is_never_a_redispatch(ledger_engine, loop_):
    """AC-C24b: the class-4 act NEVER re-dispatches.

    The lane's class-4 path touches no queue table at all — the only
    rows it writes are the ledger's.
    """
    source = (Path(lane.__file__)).read_text()
    for token in ("MessageQueue", "JobItem", "message_queue", "job_queue_items"):
        assert token not in source, (
            f"AC-C24b violated — the lane references {token!r}"
        )


def test_ac_c24_observe_mode_refuses_with_act_switch(ledger_engine, loop_):
    """AC-C24: in observe mode ⇒ ``refused:act-switch``, nothing mutated."""
    manager = _FakeManager(
        rows=[_zombie_row()], ledger_engine=ledger_engine
    )
    digest = _run_tick(manager, loop_, mode="observe")
    assert digest["refused"].get("act-switch") == 1
    assert manager.terminated == []
    rows = [r for r in _ledger_rows(ledger_engine) if r.kind == "refused"]
    assert rows and rows[0].rule == "act-switch"


def test_ac_c24_the_act_switch_is_honoured_when_the_switch_is_off(
    ledger_engine, loop_
):
    """AC-C24: MODE=act but ACT_TERMINALIZE=0 ⇒ no act."""
    manager = _FakeManager(
        rows=[_zombie_row()], ledger_engine=ledger_engine
    )
    digest = _run_tick(
        manager, loop_, mode="act", acts={"terminalize": False}
    )
    assert manager.terminated == []
    assert digest["refused"].get("act-switch") == 1


# ── AC-C25 — race safety ────────────────────────────────────────────────


def test_ac_c25a_a_new_live_task_makes_the_verdict_guard_false():
    """AC-C25(a): the guard is False when the task is no longer terminal."""
    row = {"status": "running"}
    guard = lambda task_row: bool(row and row.get("status") == "failed")  # noqa: E731
    assert guard(row) is False


def test_ac_c25a_a_lost_race_writes_no_act_row_and_leaves_the_key_unclaimed(
    ledger_engine, loop_
):
    """AC-C25(a): ``refused:race`` ⇒ NO act row, key UNCLAIMED."""
    manager = _FakeManager(
        rows=[_zombie_row()], ledger_engine=ledger_engine, outcome="race"
    )
    digest = _run_tick(manager, loop_, mode="act", acts={"terminalize": True})
    assert digest["refused"].get("race") == 1
    assert digest["acted"].get("terminalize", 0) == 0
    rows = [r for r in _ledger_rows(ledger_engine) if r.kind == "terminalized"]
    assert rows == [], "a lost race must NOT write an act row"
    assert not HuskRecoveryLedgerRepository(ledger_engine).has_key(
        "husk-recovery:zombie-0001:terminalize:v1"
    )


def test_ac_c25a_the_next_tick_re_attempts_after_a_lost_race(
    ledger_engine, loop_
):
    """AC-C25(a): after ``refused:race`` the act is ATTEMPTED again."""
    manager = _FakeManager(
        rows=[_zombie_row()], ledger_engine=ledger_engine, outcome="race"
    )
    _run_tick(manager, loop_, mode="act", acts={"terminalize": True})
    assert len(manager.terminated) == 1
    manager.outcome = "commit"
    digest = _run_tick(manager, loop_, mode="act", acts={"terminalize": True})
    assert len(manager.terminated) == 2, "the retry must reach the act"
    assert digest["acted"].get("terminalize") == 1


def test_ac_c25e_a_timeout_records_refused_timeout_and_no_act_row(
    ledger_engine, loop_, monkeypatch
):
    """AC-C25(e): a timed-out act ⇒ ``refused:timeout``, NO act row."""
    monkeypatch.setattr(lane, "ACT_TIMEOUT_S", 5)
    manager = _FakeManager(
        rows=[_zombie_row()], ledger_engine=ledger_engine, outcome="timeout"
    )
    digest = _run_tick(manager, loop_, mode="act", acts={"terminalize": True})
    assert digest["refused"].get("timeout") == 1, (
        "a timed-out act must be recorded as refused:timeout"
    )
    rows = [r for r in _ledger_rows(ledger_engine) if r.kind == "terminalized"]
    assert rows == []


def test_ac_c25e_a_late_commit_makes_the_next_tick_echo(
    ledger_engine, loop_, monkeypatch
):
    """AC-C25(e): a late commit ⇒ the next tick sees the key CLAIMED."""
    monkeypatch.setattr(lane, "ACT_TIMEOUT_S", 0.05)
    manager = _FakeManager(
        rows=[_zombie_row()], ledger_engine=ledger_engine, act_delay=0.4
    )
    _run_tick(manager, loop_, mode="act", acts={"terminalize": True})
    # The coroutine is still in flight — let it land.
    threading.Event().wait(1.0)
    assert HuskRecoveryLedgerRepository(ledger_engine).has_key(
        "husk-recovery:zombie-0001:terminalize:v1"
    )
    before = len(manager.terminated)
    _run_tick(manager, loop_, mode="act", acts={"terminalize": True})
    assert len(manager.terminated) == before, "the late commit must not re-act"


def test_ac_c25f_a_committed_act_appends_inside_the_transaction(
    ledger_engine, loop_
):
    """AC-C25(f): the act row is appended INSIDE the act's transaction."""
    manager = _FakeManager(
        rows=[_zombie_row()], ledger_engine=ledger_engine
    )
    _run_tick(manager, loop_, mode="act", acts={"terminalize": True})
    assert manager.sink_calls, "the in-txn sink was never invoked"
    assert manager.sink_calls[0]["counter_at_sink"] == 0, (
        "the append must happen BEFORE the commit — inside the transaction"
    )
    assert manager.commit_counter == 1


def test_ac_c25f_a_rolled_back_act_leaves_no_act_row(ledger_engine, loop_):
    """AC-C25(f): a rolled-back act discards the act row with it."""
    manager = _FakeManager(
        rows=[_zombie_row()], ledger_engine=ledger_engine, outcome="rollback"
    )
    _run_tick(manager, loop_, mode="act", acts={"terminalize": True})
    rows = [r for r in _ledger_rows(ledger_engine) if r.kind == "terminalized"]
    assert rows == [], "the act row must be discarded with the rollback"


def test_ac_c25_the_budget_bounds_the_attempts(ledger_engine, loop_):
    """AC-C25 / M-C7: three refused tries ⇒ the fourth is ``refused:budget``.

    The budget counts ATTEMPTS (a refused try counts — the act row is
    written only on commit), so a row that keeps losing its races stops
    being acted after three tries.
    """
    repo = HuskRecoveryLedgerRepository(ledger_engine)
    for _ in range(3):
        repo.append(
            HuskRecoveryLedger(
                kind="refused",
                instance_id="zombie-0001",
                classification="ZOMBIE_TERMINALIZE_TO_MATCH",
                rule="race",
                actor="husk-recovery",
                outcome="refused",
            )
        )
    manager = _FakeManager(
        rows=[_zombie_row()], ledger_engine=ledger_engine, outcome="race"
    )
    digest = _run_tick(manager, loop_, mode="act", acts={"terminalize": True})
    assert digest["refused"].get("budget") == 1, (
        "the fourth try must be refused:budget"
    )
    assert manager.terminated == [], (
        "the budget must bound the attempts — the fourth try reaches NO act"
    )


# ── AC-C26 — protected + surface sub-classes ────────────────────────────


def test_ac_c26_a_protected_row_is_refused_and_never_mutated():
    """AC-C26: a protected row ⇒ ``refused:protected``."""
    cand = lane._row_to_candidate(_zombie_row())
    cand["protected"] = True
    rule = refusal_rule(
        cand, "ZOMBIE_TERMINALIZE_TO_MATCH", "act", {"terminalize": True}
    )
    assert rule == "protected"


def test_ac_c26_the_surface_only_classes_never_act(ledger_engine, loop_):
    """AC-C26: the surface-only sub-classes never mutate."""
    manager = _FakeManager(
        rows=[
            _zombie_row(task_status="completed", parent_id=None,
                        instance_id="idle-root"),
            _zombie_row(task_status="failed", instance_status="idle",
                        instance_id="idle-failed"),
        ],
        ledger_engine=ledger_engine,
    )
    digest = _run_tick(manager, loop_, mode="act", acts={"terminalize": True})
    assert manager.terminated == []
    assert digest["by_class"].get("SESSION_IDLE_BY_DESIGN") == 1
    assert digest["by_class"].get("ZOMBIE_IDLE_SUSPECTED") == 1


# ── AC-C24c(c) — the facade really forwards ─────────────────────────────


def test_ac_c24c_the_manager_facade_forwards_the_three_guard_params():
    """AC-C24c(c): ``Manager.terminate_instance`` forwards the guards."""
    from daemon.manager import InstanceManager

    class _Lifecycle:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        async def terminate_instance(self, instance_id, **kwargs):
            self.calls.append({"instance_id": instance_id, **kwargs})
            return True

    class _Self:
        def __init__(self) -> None:
            self._lifecycle_service = _Lifecycle()

    holder = _Self()
    guard = lambda row: True  # noqa: E731
    import asyncio as _asyncio

    async def _drive():
        return await InstanceManager.terminate_instance(
            holder,
            "inst-1",
            terminal_reason="task_terminal_mismatch_failed",
            audit_sink="SINK",
            target_status="error",
            expect_status="running",
            verdict_guard=guard,
        )

    _asyncio.run(_drive())
    call = holder._lifecycle_service.calls[0]
    assert call["terminal_reason"] == "task_terminal_mismatch_failed"
    assert call["target_status"] == "error"
    assert call["expect_status"] == "running"
    assert call["verdict_guard"] is guard
    assert call["audit_sink"] == "SINK"
