"""Seam C / C-5 — the evidence-preserving terminate and its verdict emits.

Written from the PLAN (``seam-c-d3-husk-recovery-lane.md`` §11.3 / §11.7
AC-C24b / AC-C24c and proof (14) of the test-strategy brief; legs
M-C35 / M-C36 / M-C37).

The real DB half of the terminate is driven directly
(``InstanceLifecycleService._terminate_instance_db_sync``) over a
throwaway in-memory SQLite database — no daemon, no live DB, no
``InstanceManager``.

* **AC-C24b / AC-C24c(a)** — the terminal task row SURVIVES the act: the
  evidence-preserving mode SKIPS Step 4b's ``DELETE FROM task``.
* **AC-C24c(d)** — the DEFAULT path (no guards) is byte-identical to
  today's behaviour: the task rows are deleted and the status is
  ``terminated``.
* **AC-C24c(b)** — BOTH post-commit emits (the SSE ``stream_status_change``
  AND the lifecycle event) carry the VERDICT status, never a hardcoded
  ``"terminated"``.
* **AC-C24c(c)** — the ``Manager.terminate_instance`` facade forwards the
  three guard params (the behavioural half lives in
  ``test_husk_recovery_class4.py``; the source half is here).
"""

from __future__ import annotations

import ast
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlmodel import SQLModel, Session
from sqlmodel.pool import StaticPool

from daemon.repositories.instance.models import Instance
from daemon.repositories.task.models import Task
from daemon.services.instance_lifecycle import InstanceLifecycleService
from daemon.write_pause_guard import WritePauseGuard

_ROOT = Path(__file__).resolve().parents[3]
_LIFECYCLE = _ROOT / "daemon/services/instance_lifecycle.py"


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(engine)
    return engine


def _seed(db, instance_id="zombie-0001", *, status="running", task_status="failed"):
    with Session(db) as session:
        session.add(
            Instance(
                instance_id=instance_id,
                agent_id="project-manager",
                agent_dir="/agents/project-manager",
                status=status,
                parent_id=None,
                instance_metadata={},
                last_activity_at=datetime.utcnow(),
            )
        )
        session.add(
            Task(
                instance_id=instance_id,
                status=task_status,
                created_at=datetime.utcnow() - timedelta(hours=2),
                work_id=f"work-{instance_id}",
                error="the turn failed",
            )
        )
        session.commit()


def _task_count(db, instance_id):
    with Session(db) as session:
        return len(
            list(
                session.query(Task).filter(Task.instance_id == instance_id).all()
            )
        )


def _instance_status(db, instance_id):
    with Session(db) as session:
        row = session.get(Instance, instance_id)
        return row.status if row is not None else None


def _act(db, instance_id, **kwargs):
    return InstanceLifecycleService._terminate_instance_db_sync(
        None,
        db,
        WritePauseGuard(),
        instance_id,
        **kwargs,
    )


# ── AC-C24b / AC-C24c(a) — the evidence survives ────────────────────────


def test_ac_c24c_a_the_terminal_task_row_survives_the_act(db):
    """AC-C24c(a): the terminal task row is the evidence — it survives."""
    _seed(db)
    result = _act(
        db,
        "zombie-0001",
        terminal_reason="task_terminal_mismatch_failed",
        target_status="error",
        expect_status="running",
        verdict_guard=lambda row: bool(row) and row["status"] == "failed",
    )
    assert result.skip is False
    assert result.effective_target_status == "error"
    assert _task_count(db, "zombie-0001") == 1, (
        "AC-C24b violated — the evidence row was deleted"
    )
    assert _instance_status(db, "zombie-0001") == "error"


def test_ac_c24b_the_task_count_is_equal_before_and_after_the_act(db):
    """AC-C24b: the ``task`` row count is EQUAL before and after."""
    _seed(db)
    before = _task_count(db, "zombie-0001")
    _act(
        db,
        "zombie-0001",
        terminal_reason="task_terminal_mismatch_failed",
        target_status="error",
        expect_status="running",
        verdict_guard=lambda row: bool(row) and row["status"] == "failed",
    )
    assert _task_count(db, "zombie-0001") == before


def test_ac_c24c_a_the_cancelled_verdict_terminates(db):
    """AC-C24c(a): the cancelled verdict ends the instance ``terminated``."""
    _seed(db, task_status="cancelled")
    result = _act(
        db,
        "zombie-0001",
        terminal_reason="task_terminal_mismatch_cancelled",
        target_status="terminated",
        expect_status="running",
        verdict_guard=lambda row: bool(row) and row["status"] == "cancelled",
    )
    assert result.effective_target_status == "terminated"
    assert _instance_status(db, "zombie-0001") == "terminated"
    assert _task_count(db, "zombie-0001") == 1


def test_ac_c24c_d_the_default_path_still_deletes_the_task_rows(db):
    """AC-C24c(d): the DEFAULT path is byte-identical to today's behaviour."""
    _seed(db)
    result = _act(db, "zombie-0001")
    assert result.effective_target_status == "terminated"
    assert result.tasks_removed == 1
    assert _task_count(db, "zombie-0001") == 0
    assert _instance_status(db, "zombie-0001") == "terminated"


def test_ac_c24c_a_a_false_verdict_guard_leaves_the_row_untouched(db):
    """AC-C25(b): a drifted row ⇒ the act does not happen."""
    _seed(db)
    result = _act(
        db,
        "zombie-0001",
        terminal_reason="task_terminal_mismatch_failed",
        target_status="error",
        expect_status="running",
        verdict_guard=lambda row: False,
    )
    assert result.skip is True
    assert result.effective_target_status == "running"
    assert _instance_status(db, "zombie-0001") == "running"
    assert _task_count(db, "zombie-0001") == 1


def test_ac_c24c_a_an_expect_status_mismatch_leaves_the_row_untouched(db):
    """AC-C25(b): a status drift ⇒ the conditional transition does not fire."""
    _seed(db, status="error")
    result = _act(
        db,
        "zombie-0001",
        terminal_reason="task_terminal_mismatch_failed",
        target_status="error",
        expect_status="running",
        verdict_guard=lambda row: True,
    )
    assert result.skip is True
    assert _instance_status(db, "zombie-0001") == "error"


def test_ac_c24c_the_audit_sink_runs_inside_the_transaction(db):
    """AC-C24c(c) / AC-C9: the audit sink runs INSIDE the act's transaction."""
    seen: list[dict] = []

    def _sink(session):
        seen.append({"has_session": session is not None})

    _seed(db)
    _act(
        db,
        "zombie-0001",
        terminal_reason="task_terminal_mismatch_failed",
        audit_sink=_sink,
        target_status="error",
        expect_status="running",
        verdict_guard=lambda row: bool(row) and row["status"] == "failed",
    )
    assert seen, "the audit sink was never invoked"
    assert seen[0]["has_session"] is True


# ── AC-C24c(b) — both emits carry the verdict status ────────────────────


def _terminate_function_source() -> str:
    tree = ast.parse(_LIFECYCLE.read_text())
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == "terminate_instance":
                return ast.get_source_segment(_LIFECYCLE.read_text(), node)
    raise AssertionError("terminate_instance not found")


def test_ac_c24c_b_the_sse_emit_carries_the_verdict_status():
    """AC-C24c(b): the SSE ``stream_status_change`` carries the verdict."""
    source = _terminate_function_source()
    assert "stream_status_change" in source
    calls = [
        node
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "stream_status_change"
    ]
    assert calls, "no stream_status_change call in terminate_instance"
    for call in calls:
        status_expr = ast.get_source_segment(source, call.args[1])
        assert "effective_target_status" in status_expr, (
            "the SSE emit must carry the verdict status, not a hardcoded one"
        )


def test_ac_c24c_b_the_lifecycle_event_emit_carries_the_verdict_status():
    """AC-C24c(b): the lifecycle event carries the verdict status."""
    source = _terminate_function_source()
    calls = [
        node
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "_publish_instance_lifecycle_event"
    ]
    assert calls, "no lifecycle-event publish call in terminate_instance"
    for call in calls:
        kwargs = {kw.arg: kw.value for kw in call.keywords if kw.arg}
        assert "status" in kwargs
        status_expr = ast.get_source_segment(source, kwargs["status"])
        assert "effective_target_status" in status_expr, (
            "the lifecycle event must carry the verdict status"
        )


def test_ac_c24c_b_no_emit_hardcodes_the_terminated_status():
    """AC-C24c(b): the emit status is NEVER the bare literal ``"terminated"``.

    The verdict is carried; the ``or "terminated"`` fallback may only sit
    BEHIND the verdict read, never replace it.
    """
    source = _terminate_function_source()
    tree = ast.parse(source)
    seen = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute):
            continue
        if func.attr == "stream_status_change":
            status_expr = ast.get_source_segment(source, node.args[1])
        elif func.attr == "_publish_instance_lifecycle_event":
            kwargs = {kw.arg: kw.value for kw in node.keywords if kw.arg}
            status_expr = ast.get_source_segment(source, kwargs["status"])
        else:
            continue
        seen += 1
        assert status_expr.strip() != '"terminated"', (
            "an emit hardcodes the terminated status — the verdict must carry"
        )
        assert "effective_target_status" in status_expr
    assert seen >= 2, "both emits must be pinned"


# ── AC-C24c(c) — the facade really forwards (source half) ───────────────


def test_ac_c24c_c_the_manager_facade_forwards_the_three_guard_params():
    """AC-C24c(c): ``Manager.terminate_instance`` forwards the guards."""
    manager_source = (_ROOT / "daemon/manager.py").read_text()
    tree = ast.parse(manager_source)
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.AsyncFunctionDef)
            and node.name == "terminate_instance"
        ):
            continue
        call = None
        for stmt in node.body:
            if isinstance(stmt, ast.Return) and stmt.value is not None:
                value = stmt.value
                if isinstance(value, ast.Await):
                    value = value.value
                if isinstance(value, ast.Call):
                    call = value
        assert call is not None, "the facade does not forward a terminate call"
        forwarded = {kw.arg for kw in call.keywords if kw.arg}
        assert {
            "target_status",
            "expect_status",
            "verdict_guard",
            "audit_sink",
        } <= forwarded, (
            "the facade must forward the three guard params (and the sink)"
        )
        return
    raise AssertionError("Manager.terminate_instance not found")
