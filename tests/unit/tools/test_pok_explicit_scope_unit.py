"""POK explicit-scope unit pack (pok-explicit-scope module).

Covers the optional ``project_id`` parameter on all five POK tools.
"""

from __future__ import annotations

import logging
import time
from types import SimpleNamespace

import pytest
from sqlalchemy.engine import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

import daemon.constants as constants
import daemon.repositories.pok.models  # noqa: F401
from daemon.repositories.pok.models import (
    POKWriteGateLedger,
    ProjectOperatingKnowledge,
    ProjectOperatingKnowledgeEmbedding,
)
from daemon.services.pok_service import POKService
from daemon.tools.pok import CATEGORY_NAME, create_pok_tools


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
            if pid is None:
                return None
            # raising case handled by tests via monkeypatch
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
    # reset pending gates best-effort
    try:
        from daemon.tools.pok import _PENDING_GATES

        for gid in list(_PENDING_GATES._pending.keys()):
            _PENDING_GATES.drop(gid)
    except Exception:  # noqa: BLE001
        pass


def _manager(tool_env, project_id, agent_id):
    return SimpleNamespace(
        _engine=tool_env.engine,
        _instance_repository=tool_env.make_repo(project_id, agent_id),
        _project_repository=tool_env.project_repo,
    )


def _count_rows(engine, project_id):
    return len(POKService(engine)._repo.list_entries(project_id, statuses=("active",)))


# 1. Front-door WRITE with explicit project
def test_frontdoor_write_explicit(tool_env) -> None:
    tools = create_pok_tools(
        _manager(tool_env, None, "developer"),
        current_instance_id="inst-1",
        agent_id="developer",
    )
    out = tools[0].invoke(
        {"slug": "fd-01", "body": "front door fact", "reason": "unit fixture reason", "project_id": "p-target"}
    )
    assert out["action"] == "created", out
    rows = POKService(tool_env.engine)._repo.list_entries("p-target", statuses=("active",))
    assert [r.slug for r in rows] == ["fd-01"]


# 2. Front-door READ with explicit project
def test_frontdoor_read_explicit(tool_env) -> None:
    # seed two projects
    for pid, slug in (("p-a", "slug-a"), ("p-b", "slug-b")):
        t = create_pok_tools(
            _manager(tool_env, None, "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        t[0].invoke({"slug": slug, "body": "fact", "reason": "unit fixture reason", "project_id": pid})
    tools = create_pok_tools(
        _manager(tool_env, None, "developer"),
        current_instance_id="inst-1",
        agent_id="developer",
    )
    out = tools[1].invoke({"project_id": "p-a"})
    slugs = {e["slug"] for e in out["entries"]}
    assert "slug-a" in slugs
    assert "slug-b" not in slugs


# 3. Refusal without explicit
def test_refusal_without_explicit(tool_env) -> None:
    # unlinked
    tools = create_pok_tools(
        _manager(tool_env, None, "developer"),
        current_instance_id="inst-1",
        agent_id="developer",
    )
    out = tools[0].invoke({"slug": "x", "body": "x", "reason": "unit fixture reason"})
    assert out.get("code") == "pok_no_project"
    outq = tools[1].invoke({})
    assert outq.get("code") == "pok_no_project"
    # default-linked
    constants.SYSTEM_DEFAULT_PROJECT_ID = "default-x"
    tools2 = create_pok_tools(
        _manager(tool_env, "default-x", "developer"),
        current_instance_id="inst-2",
        agent_id="developer",
    )
    outd = tools2[0].invoke({"slug": "x", "body": "x", "reason": "unit fixture reason"})
    assert outd.get("code") == "pok_default_project"


# 4. Refusal for system-default project explicitly
def test_refusal_system_default_explicit(tool_env) -> None:
    constants.SYSTEM_DEFAULT_PROJECT_ID = "default-x"
    tools = create_pok_tools(
        _manager(tool_env, None, "developer"),
        current_instance_id="inst-1",
        agent_id="developer",
    )
    before = _count_rows(tool_env.engine, "p-target") if False else 0
    # explicit = SYSTEM_DEFAULT_PROJECT_ID
    out1 = tools[0].invoke({"slug": "sd1", "body": "x", "reason": "r", "project_id": "default-x"})
    assert out1.get("code") == "pok_default_project"
    # explicit = name
    out2 = tools[0].invoke({"slug": "sd2", "body": "x", "reason": "r", "project_id": "__system_default__"})
    assert out2.get("code") == "pok_default_project"
    # explicit = id whose project NAME is default
    # make project repo return default name for a custom id
    class DefaultNameRepo:
        def get(self, pid):
            if pid == "custom-default":
                return SimpleNamespace(name="__system_default__")
            return SimpleNamespace(name="proj-one")

    tool_env.project_repo = DefaultNameRepo()
    # rebuild manager with same repo
    mgr = SimpleNamespace(
        _engine=tool_env.engine,
        _instance_repository=tool_env.make_repo(None, "developer"),
        _project_repository=tool_env.project_repo,
    )
    tools3 = create_pok_tools(mgr, current_instance_id="inst-1", agent_id="developer")
    out3 = tools3[0].invoke({"slug": "sd3", "body": "x", "reason": "r", "project_id": "custom-default"})
    assert out3.get("code") == "pok_default_project"
    # no rows written for those slugs
    rows = POKService(tool_env.engine)._repo.list_entries("default-x", statuses=("active",))
    assert all(r.slug not in ("sd1", "sd2", "sd3") for r in rows)


# 5. Audience/tier rules unchanged
def test_audience_tier_unchanged(tool_env) -> None:
    tools = create_pok_tools(
        _manager(tool_env, None, "ari"),
        current_instance_id="inst-1",
        agent_id="ari",
    )
    out = tools[0].invoke({"slug": "ari-01", "body": "fact", "reason": "r", "project_id": "p-target"})
    assert out["action"] == "created", out
    # curate refused
    outc = tools[2].invoke({"slug": "ari-01", "pinned": True, "project_id": "p-target"})
    assert outc.get("code") == "pok_curator_required"
    # census refused
    outce = tools[4].invoke({"project_id": "p-target"})
    assert outce.get("code") == "pok_curator_required"
    # source_tier curated refused
    outt = tools[0].invoke(
        {"slug": "ari-02", "body": "fact", "reason": "r", "source_tier": "curated", "project_id": "p-target"}
    )
    assert outt.get("code") == "pok_tier_requires_curator", outt
    # audience defaults to operation
    rows = POKService(tool_env.engine)._repo.list_entries("p-target", statuses=("active",))
    assert any(r.slug == "ari-01" and r.audience == "operation" for r in rows)


# 6. Non-existent / unavailable project
def test_project_not_found_and_unavailable(tool_env) -> None:
    # not found: FakeProjectRepo.get returns non-None for unknown? It returns SimpleNamespace(name="proj-one") for any non-default.
    # Override project repo to return None for missing id.
    class NoneRepo:
        def get(self, pid):
            if pid == "missing-id":
                return None
            return SimpleNamespace(name="proj-one")

    tool_env.project_repo = NoneRepo()
    mgr = SimpleNamespace(
        _engine=tool_env.engine,
        _instance_repository=tool_env.make_repo(None, "developer"),
        _project_repository=tool_env.project_repo,
    )
    tools = create_pok_tools(mgr, current_instance_id="inst-1", agent_id="developer")
    out = tools[0].invoke({"slug": "nf", "body": "x", "reason": "r", "project_id": "missing-id"})
    assert out.get("code") == "pok_project_not_found", out

    # unavailable: repo absent
    mgr2 = SimpleNamespace(
        _engine=tool_env.engine,
        _instance_repository=tool_env.make_repo(None, "developer"),
        _project_repository=None,
    )
    tools2 = create_pok_tools(mgr2, current_instance_id="inst-1", agent_id="developer")
    out2 = tools2[0].invoke({"slug": "ua", "body": "x", "reason": "r", "project_id": "p-target"})
    assert out2.get("code") == "pok_project_lookup_unavailable", out2

    # raising
    class RaisingRepo:
        def get(self, pid):
            raise RuntimeError("boom")

    mgr3 = SimpleNamespace(
        _engine=tool_env.engine,
        _instance_repository=tool_env.make_repo(None, "developer"),
        _project_repository=RaisingRepo(),
    )
    tools3 = create_pok_tools(mgr3, current_instance_id="inst-1", agent_id="developer")
    out3 = tools3[0].invoke({"slug": "ub", "body": "x", "reason": "r", "project_id": "p-target"})
    assert out3.get("code") == "pok_project_lookup_unavailable", out3


# 7. Linked instance naming different project
def test_scope_conflict(tool_env) -> None:
    tools = create_pok_tools(
        _manager(tool_env, "p-linked", "developer"),
        current_instance_id="inst-1",
        agent_id="developer",
    )
    # different project -> conflict
    out = tools[0].invoke({"slug": "sc", "body": "x", "reason": "r", "project_id": "p-other"})
    assert out.get("code") == "pok_scope_conflict", out
    # own project -> accepted
    out2 = tools[0].invoke({"slug": "sc2", "body": "x", "reason": "r", "project_id": "p-linked"})
    assert out2.get("action") == "created", out2


# 8. pok_gate_answer project pin
def test_gate_project_pin(tool_env) -> None:
    from daemon.tools.pok import _PENDING_GATES
    from daemon.services.pok_gate import PendingGate

    tools = create_pok_tools(
        _manager(tool_env, None, "developer"),
        current_instance_id="inst-1",
        agent_id="developer",
    )
    gate_tool = tools[3]
    gid = "g-pin-1"
    pending = PendingGate(
        gate_id=gid,
        project_id="p-x",
        owner_agent_id="developer",
        owner_instance_id="inst-1",
        slug="gslug",
        body="body fact",
        reason="reason",
        domain="other",
        provenance="observed",
        audience="operation",
        source_tier=None,
        question="confirm?",
        verdict=SimpleNamespace(verdict="ASK", explanation=None, confidence=None, gate_id=gid),
        created_at=time.monotonic(),
        expires_at=time.monotonic() + 1000.0,
    )
    _PENDING_GATES.mint(pending)

    # explicit Y -> mismatch
    out = gate_tool.invoke({"gate_id": gid, "answer": "yes, confirmed", "project_id": "p-y"})
    assert out.get("code") == "pok_gate_project_mismatch", out
    # gate not consumed
    p = _PENDING_GATES.get(gid)
    assert p is not None and p.answered is False

    # explicit X -> lands
    out2 = gate_tool.invoke({"gate_id": gid, "answer": "yes, confirmed", "project_id": "p-x"})
    assert out2.get("written") is True, out2


# 9. Schema
def test_schema(tool_env) -> None:
    tools = create_pok_tools(
        _manager(tool_env, "p1", "developer"),
        current_instance_id="inst-1",
        agent_id="developer",
    )
    names = ["pok_upsert", "pok_query", "pok_curate", "pok_gate_answer", "pok_census"]
    for t in tools:
        schema = t.args_schema.model_json_schema()
        assert "project_id" in schema["properties"], t.name
    upsert = tools[0]
    schema = upsert.args_schema.model_json_schema()
    assert set(schema.get("required", [])) == {"slug", "body", "reason"}


# 10. Audit line
def test_audit_line(tool_env, caplog) -> None:
    """The explicit-scope audit line names the CALLING TOOL.

    The tool label is passed EXPLICITLY by every tool (never derived
    from the call stack), so a wrapper refactor cannot silently
    degrade it: the label is PINNED here.
    """
    tools = create_pok_tools(
        _manager(tool_env, None, "developer"),
        current_instance_id="inst-1",
        agent_id="developer",
    )
    with caplog.at_level(logging.DEBUG):
        tools[0].invoke(
            {"slug": "aud-01", "body": "fact", "reason": "r", "project_id": "p-target"}
        )
    msgs = [r.getMessage() for r in caplog.records]
    lines = [m for m in msgs if "scope=explicit" in m]
    assert lines, msgs
    line = lines[0]
    assert "scope=explicit" in line
    assert "tool=pok_upsert" in line
    assert "project_id=p-target" in line
    assert "caller_instance=inst-1" in line
    assert "caller_project=None" in line
    assert "by=developer" in line


def test_audit_line_names_the_read_tool(tool_env, caplog) -> None:
    """A READ stamps its OWN tool name — never the write tool's."""
    tools = create_pok_tools(
        _manager(tool_env, None, "developer"),
        current_instance_id="inst-1",
        agent_id="developer",
    )
    with caplog.at_level(logging.DEBUG):
        tools[1].invoke({"project_id": "p-target"})
    msgs = [r.getMessage() for r in caplog.records]
    lines = [m for m in msgs if "scope=explicit" in m]
    assert lines, msgs
    assert "tool=pok_query" in lines[0]
    assert "tool=pok_upsert" not in lines[0]
