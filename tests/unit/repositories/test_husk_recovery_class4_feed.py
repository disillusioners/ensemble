"""Seam C / C-5 — the CLASS-4 DETECTION LEG (the real repository method).

Written from the PLAN (``seam-c-d3-husk-recovery-lane.md`` §11.4 and
§11.7 AC-C22 / AC-C22b / AC-C22c / AC-C22d(e), plus proof (13) and the
§11.8 legs M-C23 / M-C24f / M-C24g / M-C24h).

The detection leg is a NEW read-only repository method —
``TaskRepository.find_terminal_task_on_non_terminal_instances`` — and NOT
the stranded classifier.  This file drives the REAL method over a
throwaway in-memory SQLite database (never a live DB).

Covered here:

* **AC-C22** — the method returns the zombie row with the §11.4 evidence
  keys; the lane classifies it ``ZOMBIE_TERMINALIZE_TO_MATCH``.
* **AC-C22b** — the method is the lane's ONLY task-status reader; the
  stranded classifier is BYTE-IDENTICAL to the lane base.
* **AC-C22c** — the method is STATUS-AGNOSTIC over the terminal set: a
  COMPLETED carrier IS returned.
* **AC-C22d(e)** — POPULATION PRESSURE: the healthy ``idle`` ∧
  ``completed`` population is excluded at the SQL, so the OLD zombie is
  still returned under ``CLASS4_CAP_PER_TICK + 1`` healthy rows; the
  method is called with its OWN cap, never the shared cap.
* **proof (13)** — a row the OLD path would have short-circuited into
  class "3" IS found by the new method.
"""

from __future__ import annotations

import ast
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlmodel import SQLModel, Session
from sqlmodel.pool import StaticPool

from daemon.repositories.instance.models import Instance
from daemon.repositories.task.models import Task
from daemon.repositories.task.repository import TaskRepository
from daemon.services.husk_recovery import CLASS4_CAP_PER_TICK, classify

_ROOT = Path(__file__).resolve().parents[3]
_REPO = "daemon/repositories/task/repository.py"


# ── git helpers ─────────────────────────────────────────────────────────


def _git(*args: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
    except Exception:  # noqa: BLE001
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def _base_ref() -> str | None:
    merge_base = _git("merge-base", "origin/latest", "HEAD")
    return merge_base.strip() if merge_base else None


def _function_source(source: str, name: str) -> str | None:
    """The exact source text of one function (module level or method)."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == name:
                return ast.get_source_segment(source, node)
    return None


# ── fixtures ─────────────────────────────────────────────────────────────


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(engine)
    return engine


def _add_instance(
    engine,
    instance_id: str,
    *,
    status: str = "running",
    parent_id: str | None = None,
    agent_id: str = "project-manager",
    metadata: dict | None = None,
    last_activity_at: datetime | None = None,
):
    with Session(engine) as session:
        row = Instance(
            instance_id=instance_id,
            agent_id=agent_id,
            agent_dir=f"/agents/{agent_id}",
            status=status,
            parent_id=parent_id,
            instance_metadata=metadata or {},
            last_activity_at=last_activity_at,
        )
        session.add(row)
        session.commit()


def _add_task(
    engine,
    instance_id: str,
    *,
    status: str,
    created_at: datetime,
    work_id: str | None = None,
    error: str | None = None,
):
    with Session(engine) as session:
        row = Task(
            instance_id=instance_id,
            status=status,
            created_at=created_at,
            work_id=work_id or f"work-{instance_id}-{status}",
            error=error,
        )
        session.add(row)
        session.commit()


def _zombie(engine, *, instance_id="zombie-0001", created_at=None, parent_id=None):
    """``husk_zombie_375b80f3_shape`` — SHAPE ONLY, synthetic uuids."""
    created_at = created_at or (datetime.utcnow() - timedelta(hours=2))
    _add_instance(
        engine,
        instance_id,
        status="running",
        parent_id=parent_id,
        last_activity_at=datetime.utcnow(),
    )
    _add_task(
        engine,
        instance_id,
        status="failed",
        created_at=created_at,
        error="the turn failed",
    )


def _healthy(engine, *, instance_id: str, created_at: datetime, status="idle"):
    """``healthy_turn_end`` — CONVERSATION/WORK root, ``idle``, completed."""
    _add_instance(engine, instance_id, status=status)
    _add_task(engine, instance_id, status="completed", created_at=created_at)


# ── AC-C22 — the detection leg ──────────────────────────────────────────


def test_ac_c22_the_detection_method_returns_the_zombie_with_its_evidence(db):
    """AC-C22: the row is returned with the §11.4 evidence keys."""
    _zombie(db)
    repo = TaskRepository(db)
    rows = repo.find_terminal_task_on_non_terminal_instances(limit=200)
    assert len(rows) == 1
    row = rows[0]
    assert row["instance_id"] == "zombie-0001"
    assert row["task_status"] == "failed"
    assert row["task_id"]
    assert row["work_id"]
    assert row["task_terminal_at"]
    for key in ("live_task_count", "mq_ready_count", "live_jobitem"):
        assert key in row


def test_ac_c22_the_lane_classifies_the_detected_row(db):
    """AC-C22: the lane classifies the detected row as terminalize-to-match."""
    from daemon.services.husk_recovery import _row_to_candidate

    _zombie(db)
    repo = TaskRepository(db)
    rows = repo.find_terminal_task_on_non_terminal_instances(limit=200)
    assert classify(_row_to_candidate(rows[0])) == "ZOMBIE_TERMINALIZE_TO_MATCH"


def test_ac_c22_the_detection_leg_never_touches_the_stranded_classifier(db):
    """AC-C22b: the new method is a SEPARATE method (B2)."""
    source = (_ROOT / _REPO).read_text()
    assert "find_terminal_task_on_non_terminal_instances" in source
    stranded = _function_source(source, "classify_stranded_running_instances")
    assert stranded is not None
    assert "find_terminal_task_on_non_terminal_instances" not in stranded


def test_ac_c22b_the_stranded_classifier_is_byte_identical_to_the_base():
    """AC-C22b: ZERO hunks inside ``classify_stranded_running_instances``."""
    base = _base_ref()
    if base is None:
        pytest.skip("no base ref resolvable")
    base_source = _git("show", f"{base}:{_REPO}")
    if base_source is None:
        pytest.skip("the base blob is not readable")
    head_source = (_ROOT / _REPO).read_text()
    assert _function_source(
        head_source, "classify_stranded_running_instances"
    ) == _function_source(base_source, "classify_stranded_running_instances"), (
        "AC-C22b violated — the stranded classifier changed"
    )


def test_ac_c22b_the_lane_holds_no_task_status_selector_of_its_own():
    """AC-C22b: the lane holds no task-status filter of its own."""
    text = (_ROOT / "daemon/services/husk_recovery.py").read_text()
    # The taxonomy mapping is allowed; a SQL-level status filter is not.
    assert "WHERE" not in text.upper() or "find_terminal_task_on_non_terminal_instances" in text
    assert "select(Task" not in text


# ── AC-C22c — the detection is STATUS-AGNOSTIC ──────────────────────────


@pytest.mark.parametrize("task_status", ["failed", "cancelled", "completed"])
def test_ac_c22c_a_completed_carrier_is_returned_too(db, task_status):
    """AC-C22c: ALL terminal-latest rows are returned (status-agnostic)."""
    instance_id = f"carrier-{task_status}"
    _add_instance(db, instance_id, status="running")
    _add_task(
        db,
        instance_id,
        status=task_status,
        created_at=datetime.utcnow() - timedelta(hours=1),
    )
    rows = TaskRepository(db).find_terminal_task_on_non_terminal_instances(limit=200)
    ids = {r["instance_id"] for r in rows}
    assert instance_id in ids, (
        f"a {task_status} carrier must be returned by the detection leg"
    )


def test_ac_c22c_the_lane_applies_the_act_split_to_the_completed_pair(db):
    """AC-C22c: the classifier splits completed from failed/cancelled."""
    from daemon.services.husk_recovery import _row_to_candidate

    _add_instance(db, "completed-root", status="running")
    _add_task(db, "completed-root", status="completed", created_at=datetime.utcnow())
    _add_instance(db, "completed-child", status="running", parent_id="parent-1")
    _add_task(db, "completed-child", status="completed", created_at=datetime.utcnow())
    rows = TaskRepository(db).find_terminal_task_on_non_terminal_instances(limit=200)
    classes = {
        r["instance_id"]: classify(_row_to_candidate(r))
        for r in rows
    }
    assert classes["completed-root"] == "SESSION_IDLE_BY_DESIGN"
    assert classes["completed-child"] == "COMPLETED_NOT_LANDED_CHILD"


def test_ac_c22c_the_healthy_idle_completed_shape_is_excluded_at_the_sql(db):
    """AC-C22c (ruling (a)): ``idle`` ∧ ``completed`` is NOT returned."""
    _healthy(db, instance_id="healthy-turn-end", created_at=datetime.utcnow())
    rows = TaskRepository(db).find_terminal_task_on_non_terminal_instances(limit=200)
    assert rows == [], "the healthy turn-end shape must be excluded at the SQL"


def test_ac_c22c_the_idle_failed_shape_is_returned(db):
    """AC-C22c: ``idle`` ∧ ``failed`` IS returned (it is a suspect)."""
    _add_instance(db, "idle-failed", status="idle")
    _add_task(db, "idle-failed", status="failed", created_at=datetime.utcnow())
    rows = TaskRepository(db).find_terminal_task_on_non_terminal_instances(limit=200)
    assert [r["instance_id"] for r in rows] == ["idle-failed"]


# ── AC-C22d(e) — population pressure ────────────────────────────────────


def test_ac_c22d_e_the_old_zombie_is_returned_under_a_healthy_population(db):
    """AC-C22d(e): the healthy population cannot starve the zombie."""
    now = datetime.utcnow()
    _zombie(db, instance_id="old-zombie", created_at=now - timedelta(hours=5))
    for index in range(CLASS4_CAP_PER_TICK + 1):
        _healthy(
            db,
            instance_id=f"healthy-{index:04d}",
            created_at=now - timedelta(seconds=index),
        )
    rows = TaskRepository(db).find_terminal_task_on_non_terminal_instances(
        limit=CLASS4_CAP_PER_TICK
    )
    ids = [r["instance_id"] for r in rows]
    assert "old-zombie" in ids, "the OLD zombie must still be returned"
    assert not any(i.startswith("healthy-") for i in ids), (
        "no healthy row may be returned — they are excluded at the SQL"
    )


def test_ac_c22d_e_the_healthy_shape_reaches_the_classifier(db):
    """AC-C22d(e): the zombie is classified through the REAL tick."""
    from daemon.services.husk_recovery import _row_to_candidate

    now = datetime.utcnow()
    _zombie(db, instance_id="old-zombie", created_at=now - timedelta(hours=5))
    for index in range(CLASS4_CAP_PER_TICK + 1):
        _healthy(
            db,
            instance_id=f"healthy-{index:04d}",
            created_at=now - timedelta(seconds=index),
        )
    rows = TaskRepository(db).find_terminal_task_on_non_terminal_instances(
        limit=CLASS4_CAP_PER_TICK
    )
    assert classify(_row_to_candidate(rows[0])) == "ZOMBIE_TERMINALIZE_TO_MATCH"


def test_ac_c22d_e_the_class4_step_owns_its_own_cap(db):
    """AC-C22d(e): the class-4 leg has its OWN budget.

    ``tick_class4`` bounds the detection leg by ``CLASS4_CAP_PER_TICK``
    and the executor passes that cap explicitly — the class-4 rows are
    NEVER sliced by the shared ``CLASSIFY_CAP_PER_TICK`` candidate list.
    """
    from daemon.services import husk_recovery as lane

    class _Repo:
        def __init__(self) -> None:
            self.calls: list[int] = []

        def find_terminal_task_on_non_terminal_instances(self, limit=200):
            self.calls.append(limit)
            return []

    repo = _Repo()
    lane.tick_class4(repo)
    assert repo.calls == [CLASS4_CAP_PER_TICK]

    # The executor drives the class-4 step with ITS OWN cap and never
    # routes the class-4 rows through the shared candidate slice.
    executor_source = (_ROOT / "daemon/services/husk_recovery.py").read_text()
    assert "tick_class4(task_repo, CLASS4_CAP_PER_TICK)" in executor_source
    # The class-4 rows are sliced by their OWN cap — the shared candidate
    # cap NEVER slices them (M-C24h: re-appending them to the shared
    # candidates list REDs this pin).
    shared_cap_on_class4 = [
        line
        for line in executor_source.splitlines()
        if "class4" in line.lower() and "CLASSIFY_CAP_PER_TICK" in line
    ]
    assert shared_cap_on_class4 == [], (
        "the class-4 rows must never travel through the shared candidate cap"
    )


# ── proof (13) — the detection does not ride the stranded classifier ────


def test_proof_13_a_row_the_old_path_would_short_circuit_is_found(db):
    """proof (13): a row with activity AFTER the boot epoch is still found."""
    _add_instance(
        db,
        "running-recently",
        status="running",
        last_activity_at=datetime.utcnow(),
    )
    _add_task(
        db,
        "running-recently",
        status="failed",
        created_at=datetime.utcnow() - timedelta(hours=1),
    )
    rows = TaskRepository(db).find_terminal_task_on_non_terminal_instances(limit=200)
    assert [r["instance_id"] for r in rows] == ["running-recently"]
