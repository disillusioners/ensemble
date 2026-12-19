"""``pok_reslug`` tool unit corpus (pok-store-tooling, ADJ 2).

The TOOL surface of the curator re-slug verb: registration (LAST in the
factory's list), the captured-agent curator gate, the explicit
``project_id`` scope path for a NON-SCOPED (front-door) caller, the
typed-refusal mapping, and the success payload shape.

In-memory SQLite (StaticPool — the executor runs on a worker thread, so
the connection must be shared). No InstanceManager, no live store, no
network/DB. asyncio_mode=auto (pyproject).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy.engine import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

import daemon.constants as constants
import daemon.repositories.pok.models  # noqa: F401 — register the tables
from daemon.repositories.pok.models import (
    POKWriteGateLedger,
    ProjectOperatingKnowledge,
    ProjectOperatingKnowledgeEmbedding,
)
from daemon.repositories.pok.repository import POKRepository
from daemon.services.pok_service import POKService
from daemon.tools.pok import create_pok_tools


PROJECT = "p1"
TARGET = "p-target"


@pytest.fixture()
def tool_env(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(
        engine,
        tables=[
            ProjectOperatingKnowledge.__table__,
            ProjectOperatingKnowledgeEmbedding.__table__,
            POKWriteGateLedger.__table__,
        ],
    )

    class FakeProjectRepo:
        def get(self, pid):
            if pid == "default-x":
                return SimpleNamespace(name="__system_default__")
            return SimpleNamespace(name="proj-one")

    def make_repo(project_id, agent_id):
        class FakeRepo:
            def get(self, iid):
                return SimpleNamespace(project_id=project_id, agent_id=agent_id)

        return FakeRepo()

    saved = constants.SYSTEM_DEFAULT_PROJECT_ID
    state = SimpleNamespace(
        engine=engine,
        make_repo=make_repo,
        project_repo=FakeProjectRepo(),
        saved_default=saved,
    )
    yield state
    constants.SYSTEM_DEFAULT_PROJECT_ID = saved


def _manager(tool_env, project_id, agent_id):
    return SimpleNamespace(
        _engine=tool_env.engine,
        _instance_repository=tool_env.make_repo(project_id, agent_id),
        _project_repository=tool_env.project_repo,
    )


def _tools(tool_env, *, project_id=PROJECT, agent_id="leader"):
    return create_pok_tools(
        _manager(tool_env, project_id, agent_id),
        current_instance_id="inst-1",
        agent_id=agent_id,
    )


def _tool(tool_env, *, project_id=PROJECT, agent_id="leader"):
    return next(t for t in _tools(tool_env, project_id=project_id, agent_id=agent_id)
                if t.name == "pok_reslug")


def _seed(tool_env, slug: str, body: str = "the fact", project_id: str = PROJECT) -> str:
    svc = POKService(tool_env.engine)
    return svc.upsert(
        project_id=project_id, slug=slug, body=body, reason="the invariant", agent_id="developer"
    ).entry.id


# ── registration ─────────────────────────────────────────────────────────


class TestRegistration:
    def test_the_tool_is_appended_last(self, tool_env) -> None:
        names = [t.name for t in _tools(tool_env)]
        assert names == [
            "pok_upsert",
            "pok_query",
            "pok_curate",
            "pok_gate_answer",
            "pok_census",
            "pok_reslug",
        ]
        assert names[-1] == "pok_reslug"

    def test_the_tool_name_is_in_known_tool_names(self) -> None:
        from daemon.tools._tool_registry import KNOWN_TOOL_NAMES

        assert "pok_reslug" in KNOWN_TOOL_NAMES

    def test_the_category_is_the_pok_category(self, tool_env) -> None:
        tool = _tool(tool_env)
        assert tool.name == "pok_reslug"
        assert "old_slug" in tool.args_schema.model_fields
        assert "new_slug" in tool.args_schema.model_fields
        assert "reason" in tool.args_schema.model_fields
        assert "project_id" in tool.args_schema.model_fields


# ── the happy path + payload shape ───────────────────────────────────────


class TestSuccessShape:
    def test_a_curator_renames_and_gets_the_documented_payload(
        self, tool_env
    ) -> None:
        row_id = _seed(tool_env, "pipeline-01-merge-ci", "Merging to master triggers CI.")
        out = _tool(tool_env).invoke(
            {
                "old_slug": "pipeline-01-merge-ci",
                "new_slug": "pipeline-02-merge-ci",
                "reason": "the ordinal was wrong",
            }
        )
        assert "error" not in out, out
        assert out == {
            "action": "reslugged",
            "old_slug": "pipeline-01-merge-ci",
            "new_slug": "pipeline-02-merge-ci",
            "id": row_id,
            "slug": "pipeline-02-merge-ci",
            "status": "active",
        }
        repo = POKRepository(tool_env.engine)
        assert repo.resolve_slug_row(PROJECT, "pipeline-01-merge-ci", scope="owner") is None
        assert repo.resolve_slug_row(PROJECT, "pipeline-02-merge-ci", scope="owner").id == row_id
        # the audit note rode the same transaction
        notes = [
            r
            for r in repo.query_ledger(PROJECT, phase="EXECUTION", limit=None)
            if (r.reason or "").startswith("RESLUG ")
        ]
        assert len(notes) == 1
        assert notes[0].executed_by == "leader"
        assert notes[0].entry_id == row_id

    def test_the_project_manager_is_also_a_curator(self, tool_env) -> None:
        _seed(tool_env, "verify-01-a")
        out = _tool(tool_env, agent_id="project-manager").invoke(
            {"old_slug": "verify-01-a", "new_slug": "verify-02-b", "reason": "renumber"}
        )
        assert out["action"] == "reslugged"


# ── the curator gate ─────────────────────────────────────────────────────


class TestCuratorGate:
    @pytest.mark.parametrize("agent", ["developer", "worker", "ari"])
    def test_non_curator_refused(self, tool_env, agent: str) -> None:
        _seed(tool_env, "rogue-01-a")
        out = _tool(tool_env, agent_id=agent).invoke(
            {"old_slug": "rogue-01-a", "new_slug": "rogue-02-b", "reason": "renumber"}
        )
        assert out["code"] == "pok_curator_required"
        assert "error" in out
        # nothing moved
        repo = POKRepository(tool_env.engine)
        assert repo.resolve_slug_row(PROJECT, "rogue-01-a", scope="active") is not None


# ── explicit scope (the front door) ──────────────────────────────────────


class TestExplicitScope:
    def test_a_front_door_caller_targets_a_project_by_id(self, tool_env) -> None:
        """A NON-SCOPED (unlinked) instance names an existing project and
        the rename lands THERE."""
        _seed(tool_env, "release-01-a", project_id=TARGET)
        out = _tool(tool_env, project_id=None).invoke(
            {
                "old_slug": "release-01-a",
                "new_slug": "release-02-b",
                "reason": "renumber",
                "project_id": TARGET,
            }
        )
        assert out["action"] == "reslugged", out
        repo = POKRepository(tool_env.engine)
        assert repo.resolve_slug_row(TARGET, "release-02-b", scope="owner") is not None

    def test_a_project_linked_instance_cannot_target_another_project(
        self, tool_env
    ) -> None:
        _seed(tool_env, "release-01-a", project_id=TARGET)
        out = _tool(tool_env).invoke(
            {
                "old_slug": "release-01-a",
                "new_slug": "release-02-b",
                "reason": "renumber",
                "project_id": TARGET,
            }
        )
        assert out["code"] == "pok_scope_conflict"

    def test_an_unknown_explicit_project_is_refused(self, tool_env) -> None:
        class FakeProjectRepo:
            def get(self, pid):
                return None

        mgr = SimpleNamespace(
            _engine=tool_env.engine,
            _instance_repository=tool_env.make_repo(None, "leader"),
            _project_repository=FakeProjectRepo(),
        )
        tools = create_pok_tools(
            mgr, current_instance_id="inst-1", agent_id="leader"
        )
        tool = next(t for t in tools if t.name == "pok_reslug")
        out = tool.invoke(
            {
                "old_slug": "a",
                "new_slug": "b",
                "reason": "renumber",
                "project_id": "nope",
            }
        )
        assert out["code"] == "pok_project_not_found"

    def test_the_default_project_is_refused(self, tool_env) -> None:
        constants.SYSTEM_DEFAULT_PROJECT_ID = "default-x"
        out = _tool(tool_env, project_id="default-x").invoke(
            {"old_slug": "a", "new_slug": "b", "reason": "renumber"}
        )
        assert out["code"] == "pok_default_project"


# ── typed-refusal mapping ────────────────────────────────────────────────


class TestRefusalMapping:
    def test_missing_reason_refused_at_the_tool_layer(self, tool_env) -> None:
        _seed(tool_env, "review-01-a")
        for blank in ("", "   "):
            out = _tool(tool_env).invoke(
                {"old_slug": "review-01-a", "new_slug": "review-02-b", "reason": blank}
            )
            assert out["code"] == "pok_reason_required"
        # nothing moved
        repo = POKRepository(tool_env.engine)
        assert repo.resolve_slug_row(PROJECT, "review-01-a", scope="active") is not None

    def test_unknown_old_slug_maps_to_pok_not_found(self, tool_env) -> None:
        out = _tool(tool_env).invoke(
            {"old_slug": "never-existed", "new_slug": "whatever", "reason": "renumber"}
        )
        assert out["code"] == "pok_not_found"
        assert "error" in out

    def test_grammar_and_oversize_map_to_their_codes(self, tool_env) -> None:
        _seed(tool_env, "gc-gate-01-a")
        out = _tool(tool_env).invoke(
            {"old_slug": "gc-gate-01-a", "new_slug": "Bad Slug", "reason": "renumber"}
        )
        assert out["code"] == "pok_slug_invalid"
        out = _tool(tool_env).invoke(
            {"old_slug": "gc-gate-01-a", "new_slug": "x" * 45, "reason": "renumber"}
        )
        assert out["code"] == "pok_slug_oversize"

    def test_noop_maps_to_pok_reslug_noop(self, tool_env) -> None:
        _seed(tool_env, "sonic-01-a")
        out = _tool(tool_env).invoke(
            {"old_slug": "sonic-01-a", "new_slug": "sonic-01-a", "reason": "renumber"}
        )
        assert out["code"] == "pok_reslug_noop"

    def test_collision_names_the_slug_in_the_payload(self, tool_env) -> None:
        _seed(tool_env, "skillab-01-a")
        _seed(tool_env, "skillab-02-b")
        out = _tool(tool_env).invoke(
            {"old_slug": "skillab-01-a", "new_slug": "skillab-02-b", "reason": "renumber"}
        )
        assert out["code"] == "pok_slug_collision"
        assert out["colliding_slug"] == "skillab-02-b"
        assert "skillab-02-b" in out["error"]

    def test_the_old_slug_pointer_travels_through_pok_curate(
        self, tool_env
    ) -> None:
        _seed(tool_env, "group-chat-01-a")
        out = _tool(tool_env).invoke(
            {"old_slug": "group-chat-01-a", "new_slug": "group-chat-02-b", "reason": "renumber"}
        )
        assert out["action"] == "reslugged"
        tools = _tools(tool_env)
        curate = next(t for t in tools if t.name == "pok_curate")
        out = curate.invoke({"slug": "group-chat-01-a", "pinned": True})
        assert out["code"] == "pok_slug_renamed"
        assert out["new_slug"] == "group-chat-02-b"

    def test_the_store_unavailable_refusal(self) -> None:
        mgr = SimpleNamespace(_engine=None, _instance_repository=None)
        tools = create_pok_tools(mgr, current_instance_id="inst-1", agent_id="leader")
        tool = next(t for t in tools if t.name == "pok_reslug")
        out = tool.invoke({"old_slug": "a", "new_slug": "b", "reason": "renumber"})
        assert out["code"] == "pok_store_unavailable"
