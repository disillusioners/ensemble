"""Seam B / AC-B5, B10–B13 — Gate 0 by-design split in the husk detector.

The subject is reproduced as a SHAPE fixture only (root, idle v1,
evidence-free, pre-stamp, ``metadata.source_type='discord'``). No live
instance is contacted or named. The negative twin is the same shape with
no ``source_type`` (fail-closed WORK), and the 375b80f3 shape carries a
FAILED task so it is not an H row at all.
"""

from __future__ import annotations

import ast
import shutil
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlmodel import Session, SQLModel

from daemon.repositories.instance.models import Instance
from daemon.repositories.instance.repository import SQLModelInstanceRepository
from daemon.repositories.task.models import Task, TaskStatus
from daemon.services.dispatch_intent import build_intent
from daemon.tools import instance_read as ir
from tests.helpers.checkpoints_fixture import create_checkpoints_table
from tests.helpers.nestops_pg_fixtures import call, install_fake_home

_HUSK_AGE = timedelta(seconds=ir.DEFAULT_HUSK_MIN_AGE_SECONDS + 3600)
_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(autouse=True)
def _fake_home_fence(monkeypatch, tmp_path):
    install_fake_home(monkeypatch, tmp_path)


@pytest.fixture
def fleet_db():
    tmpdir = tempfile.mkdtemp(prefix="husk-by-design-")
    engine = None
    try:
        engine = create_engine(f"sqlite:///{tmpdir}/fleet.db")
        SQLModel.metadata.create_all(engine)
        create_checkpoints_table(engine)
        yield engine
    finally:
        if engine is not None:
            engine.dispose()
        shutil.rmtree(tmpdir, ignore_errors=True)


class _FakeTaskRepo:
    def __init__(self, tasks):
        self._tasks = tasks

    def get_by_instance(self, instance_id):
        return self._tasks.get(instance_id, [])


class _FakeQuestionManager:
    def get_question_pack(self, instance_id):
        return None


class _Manager:
    def __init__(self, engine, tasks=None):
        self.engine = engine
        self._instance_repository = SQLModelInstanceRepository(engine)
        self._task_repo = _FakeTaskRepo(tasks or {})
        self._question_manager = _FakeQuestionManager()

    async def get_instance(self, instance_id):
        return object()

    async def ensure_mcp_preloaded(self, instance_id):
        return []

    def find_near_instance(self, instance_id, max_distance=7):
        return []

    def list_instances(self, limit=10, offset=0, status=None, **kw):
        instances, total, truncated = self._instance_repository.list(
            limit=limit,
            offset=offset,
            status=status,
            exclude_kb=kw.get("exclude_kb", True),
        )
        rows = []
        for inst in instances:
            info = inst.to_dict()
            info["children"] = self._instance_repository.list_child_ids_permanent(
                inst.instance_id
            )
            rows.append(info)
        return rows, total, truncated


def _instance(
    instance_id: str,
    *,
    metadata: dict | None = None,
    parent_id: str | None = None,
    status: str = "idle",
    version: int = 1,
    created_at: datetime | None = None,
) -> Instance:
    created = created_at or datetime.now(timezone.utc) - _HUSK_AGE
    return Instance(
        instance_id=instance_id,
        agent_id="worker",
        agent_dir="/tmp/agents/worker",
        agent_name="worker",
        status=status,
        version=version,
        created_at=created.isoformat(),
        updated_at=created.isoformat(),
        instance_metadata=metadata or {},
        parent_id=parent_id,
    )


def _stamp(kind: str) -> dict:
    return {
        "dispatch_intent": build_intent(
            kind, "slash-new" if kind == "none-by-design" else "mapper-inbound",
            "intake", None, 0,
        )
    }


async def _health(engine, rows, *, tasks=None):
    with Session(engine) as session:
        for row in rows:
            session.add(row)
        for task_rows in (tasks or {}).values():
            for task in task_rows:
                session.add(task)
        session.commit()
    tools = ir.create_instance_read_tools(
        _Manager(engine, tasks), current_instance_id="caller", agent_id="maintenancer"
    )
    payload = await call(tools, "instance_health")
    for detector in payload["detectors"]:
        if detector["detector"] == "never-dispatched-husk":
            return detector
    raise AssertionError("husk detector missing")


def _ids(rows) -> set[str]:
    return {row["instance_id"] for row in rows}


class TestGate0Split:
    async def test_subject_shape_is_inferred_by_design_not_a_husk(self, fleet_db):
        """R6 subject pin: absent from H and its count, present separately."""
        subject = _instance(
            "husk_subject_4ae353b5_shape", metadata={"source_type": "discord"}
        )
        d = await _health(fleet_db, [subject])

        assert d["count"] == 0
        assert _ids(d["instances"]) == set()
        inferred = {r["instance_id"]: r for r in d["by_design_inferred"]}
        assert "husk_subject_4ae353b5_shape" in inferred
        row = inferred["husk_subject_4ae353b5_shape"]
        assert row["intent"] == "unknown"
        assert row["by_design"] == "inferred"
        assert row["source_type"] == "discord"
        assert row["parent_id"] is None
        assert row["structural_user_facing_root"] is True
        assert _ids(d["by_design_stamped"]) == set()

    async def test_negative_twin_without_source_type_is_a_husk(self, fleet_db):
        """Fail-closed WORK: no source_type ⇒ proceed, not inferred."""
        twin = _instance("husk_negative_work_shape", metadata={})
        d = await _health(fleet_db, [twin])

        assert _ids(d["instances"]) == {"husk_negative_work_shape"}
        assert d["count"] == 1
        row = d["instances"][0]
        assert row["intent"] == "unknown"
        assert row["by_design"] == "none"
        assert _ids(d["by_design_inferred"]) == set()

    async def test_stamped_none_by_design_excluded_on_both_kinds(self, fleet_db):
        """AC-B11(a): the stamp decides — conversation AND WORK-kind."""
        convo = _instance(
            "stamped-conversation", metadata={"source_type": "discord", **_stamp("none-by-design")}
        )
        work = _instance(
            "stamped-work",
            metadata={"source_type": "api-spawn", **_stamp("none-by-design")},
            parent_id="some-parent",
        )
        d = await _health(fleet_db, [convo, work])

        assert _ids(d["instances"]) == set()
        assert d["count"] == 0
        stamped = {r["instance_id"]: r for r in d["by_design_stamped"]}
        assert set(stamped) == {"stamped-conversation", "stamped-work"}
        assert stamped["stamped-conversation"]["by_design"] == "stamped"
        assert stamped["stamped-conversation"]["intent"] == "none-by-design"
        # The WORK-kind contradiction is TAGGED on the observed row,
        # never a refusal: the structural result is simply False.
        assert stamped["stamped-work"]["structural_user_facing_root"] is False
        assert _ids(d["by_design_inferred"]) == set()

    async def test_actionable_stamp_on_conversation_root_proceeds(self, fleet_db):
        """AC-B11(a'): a lost Discord inbound is not a by-design idle."""
        lost = _instance(
            "lost-inbound-conversation",
            metadata={"source_type": "discord", **_stamp("inbound-message")},
        )
        d = await _health(fleet_db, [lost])

        assert _ids(d["instances"]) == {"lost-inbound-conversation"}
        row = d["instances"][0]
        assert row["intent"] == "inbound-message"
        assert row["by_design"] == "none"
        assert _ids(d["by_design_inferred"]) == set()
        assert _ids(d["by_design_stamped"]) == set()

    async def test_stamp_is_consulted_before_structure(self, fleet_db):
        """AC-B13: both inputs on one row ⇒ stamped, never inferred."""
        both = _instance(
            "both-inputs-stamped",
            metadata={"source_type": "discord", **_stamp("none-by-design")},
        )
        stamped = await _health(fleet_db, [both])
        assert _ids(stamped["by_design_stamped"]) == {"both-inputs-stamped"}
        assert _ids(stamped["by_design_inferred"]) == set()

        # Same DB, one row at a time — the two verdicts are alternatives.
        with Session(fleet_db) as session:
            row = session.get(Instance, "both-inputs-stamped")
            session.delete(row)
            session.commit()
        unstamped = _instance(
            "both-inputs-unstamped", metadata={"source_type": "discord"}
        )
        inferred = await _health(fleet_db, [unstamped])
        assert _ids(inferred["by_design_inferred"]) == {"both-inputs-unstamped"}
        assert _ids(inferred["by_design_stamped"]) == set()

    async def test_failed_task_shape_is_never_inferred_by_design(self, fleet_db):
        """The 375b80f3 shape (no source_type + FAILED task) is not an H row."""
        failed = _instance(
            "husk_negative_375b80f3_shape", metadata={}, status="running"
        )
        task = Task(instance_id="husk_negative_375b80f3_shape", task_type="PROCESS_MESSAGE")
        task.status = TaskStatus.FAILED.value
        d = await _health(fleet_db, [failed], tasks={failed.instance_id: [task]})

        assert _ids(d["by_design_inferred"]) == set()
        assert _ids(d["instances"]) == set()


class TestSingleHomedGate:
    def test_structural_predicate_is_imported_not_redefined(self):
        src = (_ROOT / "daemon/tools/instance_read.py").read_text()
        tree = ast.parse(src)
        defs = [
            n.name
            for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            and n.name == "_is_user_facing_root"
        ]
        assert defs == []
        imports = [
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.ImportFrom)
            and any(a.name == "_is_user_facing_root" for a in n.names)
        ]
        assert imports
        daemon_defs = []
        for path in (_ROOT / "daemon").rglob("*.py"):
            t = ast.parse(path.read_text())
            daemon_defs += [
                str(path.relative_to(_ROOT))
                for n in ast.walk(t)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.name == "_is_user_facing_root"
            ]
        assert daemon_defs == ["daemon/tools/instance.py"]

    def test_dropped_mapping_signal_stays_dropped_in_detector(self):
        src = (_ROOT / "daemon/tools/instance_read.py").read_text()
        for literal in ("message_id IS NULL", "interaction-shaped", "slash-minted"):
            assert literal not in src
