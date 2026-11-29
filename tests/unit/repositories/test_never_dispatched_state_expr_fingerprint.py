"""Seam B / AC-B2–B4/B8 — single-homed strict never-dispatched state.

The fingerprint test builds the LEGACY inline shape locally (from the
unchanged evidence expression E plus the two strict-state literals, in the
EXISTING clause order) and compares compiled SQL on BOTH dialects. It never
compares the factory to itself. Also pins the re-pointed twin, the
containment G ⊆ E and the unchanged E body.
"""

from __future__ import annotations

import ast
import hashlib
import inspect
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool
from sqlmodel import SQLModel, Session

from daemon.repositories.instance.models import Instance, InstanceStatus
from daemon.repositories.instance.repository import (
    never_dispatched_evidence_expr,
    never_dispatched_state_expr,
)
from daemon.repositories.message_queue.models import MessageQueue
from daemon.repositories.task.models import Task
from daemon.services.child_reports import ChildReportsService

_REPO_ROOT = Path(__file__).resolve().parents[3]
_REPOSITORY_PY = _REPO_ROOT / "daemon/repositories/instance/repository.py"
_CHILD_REPORTS_PY = _REPO_ROOT / "daemon/services/child_reports.py"
_INSTANCE_READ_PY = _REPO_ROOT / "daemon/tools/instance_read.py"

# sha256 of ast.unparse(E's body with its docstring removed) — E is NOT widened.
_E_BODY_SHA256 = "5a0e3ae5d31952e0efc9c814f78e0b212e932df1733638673486e95d35c2a2a3"


def _legacy_state_expr():
    """The legacy inline predicate, rebuilt locally — NOT via the factory."""
    no_messages, no_tasks = never_dispatched_evidence_expr()
    return (
        (Instance.status == InstanceStatus.IDLE.value)
        & (Instance.version == 1)
        & no_messages
        & no_tasks
    )


def _compiled(stmt, dialect, *, literal_binds: bool):
    return str(
        stmt.compile(
            dialect=dialect,
            compile_kwargs={"literal_binds": literal_binds} if literal_binds else {},
        )
    )


def _state_stmt(expr, ids=("a", "b")):
    return (
        select(Instance.instance_id)
        .where(Instance.instance_id.in_(list(ids)))
        .where(expr)
    )


@pytest.fixture
def engine(tmp_path) -> Engine:
    eng = create_engine(
        f"sqlite:///{tmp_path}/state_expr.db",
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )
    SQLModel.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()


class TestSqlFingerprint:
    @pytest.mark.parametrize(
        "dialect", [sqlite.dialect(), postgresql.dialect()], ids=["sqlite", "pg"]
    )
    def test_factory_is_byte_identical_to_legacy_inline_shape(self, dialect):
        legacy = _compiled(_state_stmt(_legacy_state_expr()), dialect, literal_binds=True)
        factory = _compiled(
            _state_stmt(never_dispatched_state_expr()), dialect, literal_binds=True
        )
        twin = _compiled(
            _state_stmt(ChildReportsService._ghost_child_filter()),
            dialect,
            literal_binds=True,
        )
        assert factory == legacy
        assert twin == legacy

    def test_repository_composes_the_factory(self, engine, monkeypatch):
        """The repo's own executed SQL + params match the locally-built legacy
        statement; a spy proves the factory is the composition point."""
        import daemon.repositories.instance.repository as repo_mod

        calls: list[int] = []
        original = repo_mod.never_dispatched_state_expr

        def _spy():
            calls.append(1)
            return original()

        monkeypatch.setattr(repo_mod, "never_dispatched_state_expr", _spy)

        captured: list[tuple[str, tuple]] = []

        @event.listens_for(engine, "before_cursor_execute")
        def _capture(_conn, _cursor, statement, parameters, _context, _many):
            captured.append((statement, tuple(parameters or ())))

        repo_mod.SQLModelInstanceRepository(engine).filter_never_dispatched_ids(
            ["a", "b"]
        )

        assert calls == [1]
        assert captured, "the probe must execute exactly one batched query"
        legacy_stmt = _state_stmt(_legacy_state_expr())
        compiled = legacy_stmt.compile(
            dialect=sqlite.dialect(), compile_kwargs={"render_postcompile": True}
        )
        assert captured[0][0] == str(compiled)
        assert sorted(map(str, captured[0][1])) == sorted(
            map(str, compiled.params.values())
        )


class TestTwinRepointed:
    def test_twin_is_staticmethod_returning_instance_scoped_boolean(self):
        raw = ChildReportsService.__dict__["_ghost_child_filter"]
        assert isinstance(raw, staticmethod)
        fn = raw.__func__
        assert inspect.isfunction(fn)
        expr = fn()
        compiled = str(expr.compile(dialect=sqlite.dialect()))
        assert "instances" in compiled
        assert compiled == str(
            never_dispatched_state_expr().compile(dialect=sqlite.dialect())
        )

    def test_no_inline_twin_and_factory_has_one_home(self):
        repo_tree = ast.parse(_REPOSITORY_PY.read_text())
        defs = [
            n
            for n in ast.walk(repo_tree)
            if isinstance(n, ast.FunctionDef) and n.name == "never_dispatched_state_expr"
        ]
        assert len(defs) == 1

        child_tree = ast.parse(_CHILD_REPORTS_PY.read_text())
        child_defs = [
            n
            for n in ast.walk(child_tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            and n.name == "never_dispatched_state_expr"
        ]
        assert child_defs == []
        # The distinctive inline-literal block is gone from the twin's file.
        # N4: the twin used the CONSTANT form, never a bare 'status == "idle"'.
        for node in ast.walk(child_tree):
            if isinstance(node, ast.Compare) and isinstance(node.left, ast.Attribute):
                assert not (
                    node.left.attr == "version"
                    and any(
                        isinstance(c, ast.Constant) and c.value == 1
                        for c in node.comparators
                    )
                ), "inline version == 1 twin re-introduced"
        calls = [
            n
            for n in ast.walk(child_tree)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name)
            and n.func.id == "never_dispatched_state_expr"
        ]
        assert len(calls) == 1

    def test_evidence_expression_body_unchanged(self):
        src = inspect.getsource(never_dispatched_evidence_expr)
        fn = ast.parse(src).body[0]
        fn.body = [
            n
            for n in fn.body
            if not (
                isinstance(n, ast.Expr)
                and isinstance(n.value, ast.Constant)
                and isinstance(n.value.value, str)
            )
        ]
        digest = hashlib.sha256(ast.unparse(fn).encode()).hexdigest()
        assert digest == _E_BODY_SHA256

    def test_disagreement_pin_text_corrected(self):
        src = _INSTANCE_READ_PY.read_text()
        assert "the OTHER canonical copy" not in src
        assert "the OTHER canonical copy" not in _REPOSITORY_PY.read_text()
        # The pin text is a chain of adjacent string literals; join the
        # constants before asserting on the rendered claim.
        joined = " ".join(
            n.value
            for n in ast.walk(ast.parse(src))
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        )
        assert "husk set is NOT a subset of the canonical ghost set" in joined
        assert "EVIDENCE-CONJUNCT CONTAINMENT ONLY" in joined


class TestContainment:
    def test_state_subset_of_evidence(self, engine):
        from daemon.repositories.instance.repository import SQLModelInstanceRepository

        now = "2026-11-28T00:00:00Z"
        with Session(engine) as s:
            for iid, status, version in [
                ("ghost", InstanceStatus.IDLE.value, 1),
                ("running-evidence-free", InstanceStatus.RUNNING.value, 3),
                ("dispatched", InstanceStatus.IDLE.value, 1),
            ]:
                s.add(
                    Instance(
                        instance_id=iid,
                        agent_id="worker",
                        agent_dir="/agents/worker",
                        agent_name="worker",
                        status=status,
                        version=version,
                        created_at=now,
                        updated_at=now,
                    )
                )
            s.commit()
            s.add(
                MessageQueue(
                    message_id="m-1",
                    instance_id="dispatched",
                    content="work",
                    role="user",
                    created_at=now,
                )
            )
            s.add(Task(instance_id="dispatched", task_type="PROCESS_MESSAGE"))
            s.commit()

        repo = SQLModelInstanceRepository(engine)
        ids = ["ghost", "running-evidence-free", "dispatched"]
        state = repo.filter_never_dispatched_ids(ids)
        evidence = repo.filter_without_any_evidence_ids(ids)
        assert state == {"ghost"}
        assert evidence == {"ghost", "running-evidence-free"}
        assert state <= evidence
