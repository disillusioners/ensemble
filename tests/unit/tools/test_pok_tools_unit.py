"""POK tools unit pack (Phase 1 T4 — the tool surface).

Legs: the three tools exist and register under the 'pok' category;
SERVER-SIDE project scoping (optional project_id tool argument for
non-scoped callers — the calling instance's row resolves it when
omitted; an unlinked instance refuses);
the two-layer gate (category grant + in-body factory-captured
agent_id role gates); AC10 at the tool level (default-project typed
refusals ×3); the typed echo taxonomy (POKError codes surface as
``code`` keys, never raw tracebacks); the write path round-trip
through the real service (fence/budget echo).

The engine is a StaticPool in-memory SQLite (the seam's to_thread
discipline — same connection across threads).
"""

from __future__ import annotations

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
from daemon.tools._tool_registry import CATEGORY_MODULES
from daemon.tools.pok import CATEGORY_NAME, create_pok_tools


@pytest.fixture()
def tool_env(monkeypatch):
    from sqlalchemy.pool import StaticPool as SP  # noqa: F401 (re-import guard)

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
            # The write-gate ledger (Wave 2 Phase 7/8): the tool layer
            # appends the verdict / execution / ASK-chain rows.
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


class TestRegistrationSurface:
    def test_six_tools_created(self, tool_env) -> None:
        # The G1 answer tool joined the surface in Wave 2 Phase 8
        # (T8.5), the census tool in Wave 2 Phase 9 (T9.1) and the
        # curator re-slug verb with pok-store-tooling (2026-12-19
        # front-door ruling, ADJ 2) — the six names are the
        # KNOWN_TOOL_NAMES pin (269 → 270 → 271 → +1 re-slug,
        # design-amendments-v2 §13.2a). ORDER IS LOAD-BEARING:
        # pok_reslug is APPENDED LAST so every pre-existing positional
        # index (tools[0..4]) still names the same tool.
        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        assert [t.name for t in tools] == [
            "pok_upsert",
            "pok_query",
            "pok_curate",
            "pok_gate_answer",
            "pok_census",
            "pok_reslug",
        ]

    def test_category_registered_in_modules(self) -> None:
        assert CATEGORY_NAME == "pok"
        assert CATEGORY_MODULES.get("pok") == "daemon.tools.pok"
        assert "pok" not in (
            __import__(
                "daemon.tools._tool_registry",
                fromlist=["PRIVILEGED_TOOL_CATEGORIES"],
            ).PRIVILEGED_TOOL_CATEGORIES
        )

    def test_upsert_description_renders_the_live_cap(self, tool_env) -> None:
        """The LLM-facing admission prose names the LIVE cap.

        The docstring carries a placeholder that the factory
        substitutes from the FACTORY-RESOLVED cap before the @tool
        decoration — manager config
        (``limits.pok_active_cap_per_project``, the boot-applied
        managed setting) first, the module constant as fallback — so
        the prose can never go stale against the effective value, and
        no hardcoded limit survives in the description.
        """
        from unittest.mock import patch

        from daemon.services.pok_service import POK_ACTIVE_CAP_PER_PROJECT

        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        description = tools[0].description or ""
        assert "<active_cap>" not in description
        assert f"at {POK_ACTIVE_CAP_PER_PROJECT} active" in description
        # Negative guards against a BAKED literal — keep every retired
        # value pinned here (64 = pre-2026-11-10, 256 = the pre-512 cap,
        # 512 = the pre-1024 cap, 1024 = the pre-2048 default).
        assert "64 active entries" not in description
        assert "256 active entries" not in description
        assert "512 active entries" not in description
        assert "1024 active entries" not in description

        # Discriminating leg 1 — CONFIG INPUT: the description follows
        # the config value the factory receives (a manager carrying
        # limits.pok_active_cap_per_project=999 renders 999, even
        # though the module constant is 2048).
        configured_manager = _manager(tool_env, "p1", "developer")
        configured_manager.config = SimpleNamespace(
            limits=SimpleNamespace(pok_active_cap_per_project=999)
        )
        configured_tools = create_pok_tools(
            configured_manager,
            current_instance_id="inst-1",
            agent_id="developer",
        )
        configured_description = configured_tools[0].description or ""
        assert "at 999 active" in configured_description
        assert f"at {POK_ACTIVE_CAP_PER_PROJECT} active" not in (
            configured_description
        )

        # Discriminating leg 2 — MODULE FALLBACK: a manager with NO
        # config falls back to the module constant read at FACTORY
        # time, so a patched global is honoured (the legacy shape).
        import daemon.tools.pok as pok_mod

        with patch.object(pok_mod, "POK_ACTIVE_CAP_PER_PROJECT", 999):
            patched_tools = create_pok_tools(
                _manager(tool_env, "p1", "developer"),
                current_instance_id="inst-1",
                agent_id="developer",
            )
            patched_description = patched_tools[0].description or ""
            assert "at 999 active" in patched_description

        # No raw placeholder survives anywhere on the built tool.
        built = tools[0]
        assert "<active_cap>" not in (built.description or "")
        args_schema = getattr(built, "args_schema", None)
        if args_schema is not None:
            assert "<active_cap>" not in (getattr(args_schema, "__doc__", None) or "")
        func = getattr(built, "func", None)
        if func is not None:
            assert "<active_cap>" not in (getattr(func, "__doc__", None) or "")


class TestServerSideScoping:
    def test_upsert_resolves_the_callers_project(self, tool_env) -> None:
        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        out = tools[0].invoke({"slug": "sc-01-a", "body": "scoped fact", "reason": "unit fixture reason"})
        assert out["action"] == "created"
        # the row landed on the CALLER's project (project_id omitted)
        from daemon.services.pok_service import POKService

        rows = POKService(tool_env.engine)._repo.list_entries(
            "p1", statuses=("active",)
        )
        assert [r.slug for r in rows] == ["sc-01-a"]

    def test_unlinked_instance_refused(self, tool_env) -> None:
        tools = create_pok_tools(
            _manager(tool_env, None, "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        for tool in tools:
            if tool.name == "pok_query":
                out = tool.invoke({})
            elif tool.name == "pok_upsert":
                out = tool.invoke(
                    {"slug": "x", "body": "x", "reason": "unit fixture reason"}
                )
            elif tool.name == "pok_gate_answer":
                out = tool.invoke({"gate_id": "g-1", "answer": "yes"})
            elif tool.name == "pok_reslug":
                out = tool.invoke(
                    {"old_slug": "x", "new_slug": "y", "reason": "unit fixture reason"}
                )
            else:
                out = tool.invoke({"slug": "x"})
            assert out.get("code") == "pok_no_project", (
                f"{tool.name}: {out}"
            )


class TestAc10DefaultProjectToolLevel:
    @pytest.mark.parametrize("tool_idx", [0, 1, 2, 3, 5])
    def test_default_project_typed_refusals(self, tool_env, tool_idx) -> None:
        constants.SYSTEM_DEFAULT_PROJECT_ID = "default-x"
        tools = create_pok_tools(
            _manager(tool_env, "default-x", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        tool = tools[tool_idx]
        if tool.name == "pok_upsert":
            out = tool.invoke({"slug": "x", "body": "fact", "reason": "unit fixture reason"})
        elif tool.name == "pok_query":
            out = tool.invoke({})
        elif tool.name == "pok_gate_answer":
            out = tool.invoke({"gate_id": "g-1", "answer": "yes"})
        elif tool.name == "pok_reslug":
            out = tool.invoke(
                {"old_slug": "x", "new_slug": "y", "reason": "unit fixture reason"}
            )
        else:
            out = tool.invoke({"slug": "x"})
        assert out.get("code") == "pok_default_project"
        assert "error" in out


class TestTwoLayerGate:
    def test_any_agent_writes(self, tool_env) -> None:
        for agent in ("developer", "worker", "tester", "ari"):
            tools = create_pok_tools(
                _manager(tool_env, "p1", agent),
                current_instance_id="inst-1",
                agent_id=agent,
            )
            out = tools[0].invoke(
                {"slug": f"w-{agent}", "body": f"written by {agent}", "reason": "unit fixture reason"}
            )
            assert out["action"] == "created", out

    def test_query_is_universal(self, tool_env) -> None:
        """AC23 tool-level: every agent's pok_query sees every entry —
        the audience dimension never filters a read."""
        w = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        w[0].invoke({"slug": "uni-op-a", "body": "operation fact", "reason": "unit fixture reason"})
        for agent in ("worker", "developer", "ari"):
            tools = create_pok_tools(
                _manager(tool_env, "p1", agent),
                current_instance_id="inst-1",
                agent_id=agent,
            )
            out = tools[1].invoke({})
            slugs = {e["slug"] for e in out["entries"]}
            assert "uni-op-a" in slugs, f"{agent} cannot read: {slugs}"

    def test_curate_refused_for_non_curators(self, tool_env) -> None:
        for agent in ("developer", "worker", "ari"):
            tools = create_pok_tools(
                _manager(tool_env, "p1", agent),
                current_instance_id="inst-1",
                agent_id=agent,
            )
            out = tools[2].invoke({"slug": "x", "pinned": True})
            assert out.get("code") == "pok_curator_required"

    def test_curate_allowed_for_leader_and_pm(self, tool_env) -> None:
        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        tools[0].invoke({"slug": "cur-a", "body": "curate me", "reason": "unit fixture reason"})
        for agent in ("leader", "project-manager"):
            tools = create_pok_tools(
                _manager(tool_env, "p1", agent),
                current_instance_id="inst-1",
                agent_id=agent,
            )
            out = tools[2].invoke({"slug": "cur-a", "pinned": True})
            assert out.get("pinned") is True, out

    def test_attribution_is_the_factory_captured_id(self, tool_env) -> None:
        tools = create_pok_tools(
            _manager(tool_env, "p1", "worker"),
            current_instance_id="inst-1",
            agent_id="worker",
        )
        out = tools[0].invoke({"slug": "attr-a", "body": "who wrote this", "reason": "unit fixture reason"})
        assert out["created_by_agent"] == "worker"


class TestTypedEchoTaxonomy:
    def test_fence_refusal_surfaces_as_code(self, tool_env) -> None:
        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        out = tools[0].invoke({"slug": "fence-a", "body": "two\nlines", "reason": "unit fixture reason"})
        assert out.get("code") == "pok_body_structural_token"
        assert "error" in out

    def test_budget_refusal_surfaces_as_code(self, tool_env) -> None:
        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        out = tools[0].invoke({"slug": "fence-b", "body": ">" * 200, "reason": "unit fixture reason"})
        assert out.get("code") == "pok_body_oversize"

    def test_store_unavailable_refuses_never_raises(self, tool_env) -> None:
        """A degraded boot (no engine handle) yields typed refusals —
        the tools are PRESENT and refusing, never silently vanished."""
        mgr = SimpleNamespace(_engine=None, _instance_repository=None)
        tools = create_pok_tools(mgr, current_instance_id="inst-1", agent_id="d")
        assert tools[0].invoke({"slug": "x", "body": "y", "reason": "unit fixture reason"}).get(
            "code"
        ) == "pok_store_unavailable"
        assert tools[1].invoke({}).get("code") == "pok_store_unavailable"
        assert tools[2].invoke({"slug": "x"}).get("code") == "pok_store_unavailable"

    def test_family_full_and_pin_cap_codes(self, tool_env) -> None:
        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        # Bound-generic (pok-store-tooling): the family bound is the
        # managed setting limits.pok_family_max (default 6 since the
        # 2026-12-19 front-door ruling, ADJ 1) carried by the factory,
        # so seed exactly the bound and refuse the next.
        from daemon.services.pok_service import POK_FAMILY_MAX

        for i in range(POK_FAMILY_MAX):
            tools[0].invoke(
                {
                    "slug": f"fam-{i + 1:02d}-m",
                    "body": f"member {i}",
                    "reason": "unit fixture reason",
                }
            )
        out = tools[0].invoke(
            {
                "slug": f"fam-{POK_FAMILY_MAX + 1:02d}-m",
                "body": "one too many",
                "reason": "unit fixture reason",
            }
        )
        assert out.get("code") == "pok_family_full"
        for slug in ("pa", "pb"):
            tools[0].invoke({"slug": slug, "body": f"pin {slug}", "reason": "unit fixture reason"})
        lead = create_pok_tools(
            _manager(tool_env, "p1", "leader"),
            current_instance_id="inst-2",
            agent_id="leader",
        )
        for slug in ("pa", "pb"):
            assert lead[2].invoke({"slug": slug, "pinned": True}).get(
                "pinned"
            ) is True
        dev = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        dev[0].invoke({"slug": "pc", "body": "third pin", "reason": "unit fixture reason"})
        out = lead[2].invoke({"slug": "pc", "pinned": True})
        assert out.get("code") == "pok_pin_cap"

    def test_query_result_shape(self, tool_env) -> None:
        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        tools[0].invoke({"slug": "shape-a", "body": "the shape body", "reason": "unit fixture reason"})
        out = tools[1].invoke({"query": "shape"})
        assert out["count"] == len(out["entries"]) >= 1
        assert isinstance(out["bm25_only"], bool)
        entry = out["entries"][0]
        for key in (
            "id", "slug", "domain", "audience", "body", "status",
            "disputed", "pinned", "provenance", "created_by_agent",
            "verify_count", "access_count",
        ):
            assert key in entry, key

    def test_supersede_echo_carries_the_prior_id(self, tool_env) -> None:
        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        v1 = tools[0].invoke({"slug": "sup-a", "body": "v1", "reason": "unit fixture reason"})
        v2 = tools[0].invoke({"slug": "sup-a", "body": "v2 differs", "reason": "unit fixture reason"})
        assert v2["action"] == "superseded"
        assert v2["superseded_id"] == v1["id"]

    def test_concurrent_same_slug_returns_typed_conflict(self, tool_env) -> None:
        """A3 (council fold): a concurrent same-slug loser (the unique
        partial index fires) surfaces as the TYPED ``pok_slug_conflict``
        envelope — never a raw IntegrityError traceback."""
        import sqlalchemy

        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        # seed one row so the supersede leg is reachable
        tools[0].invoke({"slug": "race-a", "body": "v1", "reason": "unit fixture reason"})
        # monkeypatch the repo insert to raise a real IntegrityError
        import sqlalchemy

        from daemon.repositories.pok import repository as repo_mod

        orig_insert = repo_mod.POKRepository.insert

        # The double MUST carry the real call shape: the repository's
        # ``insert`` takes the EXECUTION ledger row in the SAME
        # transaction, and a JUDGED write (an LLM verdict OR a
        # heuristic-fallback admission) always has one. A double that
        # dropped the keyword would raise a TypeError instead of the
        # IntegrityError under test.
        def boom(self, entry, *, ledger_row=None):
            raise sqlalchemy.exc.IntegrityError(
                "INSERT ...",
                {},
                Exception(
                    "UNIQUE constraint failed: project_operating_knowledge.project_id, project_operating_knowledge.slug"
                ),
            )

        repo_mod.POKRepository.insert = boom
        try:
            out = tools[0].invoke({"slug": "race-new", "body": "v2 differs", "reason": "unit fixture reason"})
        finally:
            repo_mod.POKRepository.insert = orig_insert
        assert out.get("code") == "pok_slug_conflict", out
        assert "error" in out

    def test_unrelated_integrity_error_is_not_mislabeled(self, tool_env) -> None:
        """D-1/H2: a NOT NULL violation is NOT mislabeled
        ``pok_slug_conflict`` — it surfaces as ``pok_store_error``."""
        import sqlalchemy

        from daemon.repositories.pok import repository as repo_mod

        orig_insert = repo_mod.POKRepository.insert

        # The same real call shape as the sibling leg (the EXECUTION
        # ledger row rides the insert in the same transaction).
        def boom(self, entry, *, ledger_row=None):
            raise sqlalchemy.exc.IntegrityError(
                "INSERT ...", {}, Exception("NOT NULL constraint failed: domain")
            )

        repo_mod.POKRepository.insert = boom
        try:
            tools = create_pok_tools(
                _manager(tool_env, "p1", "developer"),
                current_instance_id="inst-1",
                agent_id="developer",
            )
            out = tools[0].invoke({"slug": "unrel-a", "body": "body", "reason": "unit fixture reason"})
        finally:
            repo_mod.POKRepository.insert = orig_insert
        assert out.get("code") != "pok_slug_conflict", out
        assert out.get("code") == "pok_store_error", out

    def test_noop_echo_note(self, tool_env) -> None:
        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        tools[0].invoke({"slug": "noop-a", "body": "same", "reason": "unit fixture reason"})
        out = tools[0].invoke({"slug": "noop-a", "body": "same", "reason": "unit fixture reason"})
        assert out["action"] == "no-op"
        assert "note" in out

    def test_curate_reaches_the_owner_row_of_a_lineage(self, tool_env) -> None:
        """The TOOL surface must reach the row that OWNS the slug.

        A successor-generation slug (born by supersede) carries a
        whole lineage under one slug; the curator's lookup used to
        land on the ROOT ancestor (the row the database plan returned
        first) → ``pok_not_found`` on a row pok_query reports as
        active. The tool must now flip the OWNER (the active head)
        and echo ITS row id.
        """
        writer = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        writer[0].invoke({"slug": "chain-01-a", "body": "v1", "reason": "unit fixture reason"})
        writer[0].invoke({"slug": "chain-01-a", "body": "v2 differs", "reason": "unit fixture reason"})
        from daemon.services.pok_service import POKService

        repo = POKService(tool_env.engine)._repo
        rows = [
            r
            for r in repo.list_entries("p1", statuses=("active", "superseded"))
            if r.slug == "chain-01-a"
        ]
        head = next(r for r in rows if r.status == "active")
        root = next(r for r in rows if r.status == "superseded")

        curator = create_pok_tools(
            _manager(tool_env, "p1", "leader"),
            current_instance_id="inst-1",
            agent_id="leader",
        )
        out = curator[2].invoke(
            {
                "slug": "chain-01-a",
                "archived": True,
                # An archive requires a RULED BASIS (pok-write-gate
                # Phase 1, T1.6 — consolidation happens only under a
                # ruled basis, never on age or access counts alone).
                "basis": "covered-by-surviving-row",
            }
        )
        assert out.get("code") != "pok_not_found", out
        assert out["id"] == head.id
        assert out["status"] == "archived"
        # The root ancestor is untouched.
        assert repo.get(root.id).status == "superseded"

    def test_curate_unknown_slug_surfaces_the_not_found_code(self, tool_env) -> None:
        curator = create_pok_tools(
            _manager(tool_env, "p1", "leader"),
            current_instance_id="inst-1",
            agent_id="leader",
        )
        out = curator[2].invoke(
            {
                "slug": "never-written-01-a",
                "archived": True,
                # A valid basis is supplied so the refusal under test
                # is the not-found one, not the missing-basis one.
                "basis": "covered-by-surviving-row",
            }
        )
        assert out.get("code") == "pok_not_found", out


# ═══════════════════════ Phase 3: mechanical gate ═══════════════════════════


class TestPhase3MechanicalGate:
    """Wave 1 Phase 3: `reason` REQUIRED + R0 named fence + typed refusals.

    Precedence pin (canonical string, char-for-char):
    ``store→scope→reason→fence/budget/family``. The six legacy taxonomy
    tests each pin ONE code in isolation; the two pairwise tests below
    pin the ORDER (store-over-scope, scope-over-reason).
    """

    def test_upsert_schema_requires_reason(self, tool_env) -> None:
        """T3.2: the tool schema marks ``reason`` required (no default)."""
        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        required = tools[0].args_schema.model_json_schema()["required"]
        assert "reason" in required
        assert "slug" in required and "body" in required

    def test_empty_reason_typed_refusal(self, tool_env) -> None:
        """T3.3: whitespace-only reason -> ``pok_reason_required``."""
        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        out = tools[0].invoke(
            {"slug": "rsn-01-a", "body": "a fact", "reason": "   "}
        )
        assert out["code"] == "pok_reason_required"

    def test_typed_refusal_envelope_shape(self, tool_env) -> None:
        """T3.5: ``_err`` renders ``{error, code, ...details}`` — never a
        raw traceback, and no stray detail keys for a bare refusal."""
        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        out = tools[0].invoke(
            {"slug": "rsn-02-a", "body": "a fact", "reason": ""}
        )
        assert set(out) == {"error", "code"}
        assert out["code"] == "pok_reason_required"
        assert isinstance(out["error"], str) and out["error"]

    def test_fence_refusal_names_r0(self, tool_env) -> None:
        """T3.4: the R0 content-fence refusal NAMES R0 / content fence."""
        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        out = tools[0].invoke(
            {
                "slug": "r0-01-a",
                "body": "two\nlines",
                "reason": "unit fixture reason",
            }
        )
        assert out["code"] == "pok_body_structural_token"
        assert "R0" in out["error"]
        assert "content fence" in out["error"]

    def test_store_precedes_scope_when_both_fail(self, tool_env) -> None:
        """T3.3 pairwise: store wins when BOTH store and scope fail.

        No engine handle and no project repo — the store guard in
        ``pok_upsert`` must fire before the scope guard.
        """
        mgr = SimpleNamespace(_engine=None, _instance_repository=None)
        tools = create_pok_tools(mgr, current_instance_id="inst-1", agent_id="d")
        out = tools[0].invoke(
            {"slug": "x", "body": "y", "reason": "unit fixture reason"}
        )
        assert out["code"] == "pok_store_unavailable"

    def test_scope_precedes_reason_when_both_fail(self, tool_env) -> None:
        """T3.3 pairwise: scope wins over an empty reason.

        Default-project scope + empty reason — the scope guard must
        fire before the newly-inserted reason guard.
        """
        constants.SYSTEM_DEFAULT_PROJECT_ID = "default-x"
        tools = create_pok_tools(
            _manager(tool_env, "default-x", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        out = tools[0].invoke({"slug": "x", "body": "fact", "reason": ""})
        assert out["code"] == "pok_default_project"


# ── the unavailable-reason token taxonomy (PART C) ─────────────────────────


class TestUnavailableReasonTokens:
    """The four D2 unavailable reasons keep their tokens and their
    meaning; ``heuristic-fallback`` is the ADMISSION MARKER only — it
    is NEVER an unavailable reason, and a fallback admission never
    reads like an LLM acceptance.
    """

    @pytest.mark.parametrize(
        "reason", ("timeout", "truncated", "unparsable", "llm_error")
    )
    def test_the_unavailable_typed_error_keeps_its_discriminator(
        self, reason: str
    ) -> None:
        from daemon.services.pok_gate import POKGateUnavailable

        exc = POKGateUnavailable(reason)
        assert exc.reason == reason
        assert exc.code == "pok_gate_unavailable"
        assert reason in exc.message

    @pytest.mark.parametrize(
        "reason", ("timeout", "truncated", "unparsable", "llm_error")
    )
    def test_the_error_envelope_carries_the_reason_token_unchanged(
        self, tool_env, monkeypatch, reason: str
    ) -> None:
        """The tool error envelope keeps the reason token VERBATIM.

        The gate seam no longer raises (the PART C fallback decides the
        unavailable case), so the envelope is exercised through the
        SAFETY NET: an unavailability surfaced at the fallback seam
        still reaches the tool's typed catch.
        """
        from daemon.services.pok_gate import POKGateUnavailable
        from daemon.tools import pok as pok_tools

        def _boom(**kwargs):
            raise POKGateUnavailable(reason)

        monkeypatch.setattr(pok_tools, "build_heuristic_fallback_verdict", _boom)
        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        out = tools[0].invoke(
            {"slug": "tok-01-a", "body": "a fact", "reason": "unit fixture reason"}
        )
        assert out["code"] == "pok_gate_unavailable"
        assert out["reason"] == reason
        # the refusal envelope never reports an admission
        assert "admission" not in out
        assert out.get("admission") is None

    def test_the_marker_is_never_an_unavailable_reason(self) -> None:
        from daemon.tools import pok as pok_tools

        assert pok_tools.POK_GATE_UNAVAILABLE_REASONS == (
            "timeout",
            "truncated",
            "unparsable",
            "llm_error",
        )
        assert "heuristic-fallback" not in pok_tools.POK_GATE_UNAVAILABLE_REASONS
        assert pok_tools.POK_GATE_HEURISTIC_FALLBACK_MARKER == "heuristic-fallback"

    def test_a_fallback_admission_names_itself_in_the_envelope(
        self, tool_env, monkeypatch
    ) -> None:
        """A fallback admission is DISTINGUISHABLE from an LLM
        acceptance: the envelope names the decision path and the
        reason, and the marker is not one of the reason tokens."""
        from daemon.services.pok_gate import POKGateUnavailable
        from daemon.tools import pok as pok_tools

        def _boom(**kwargs):
            raise POKGateUnavailable("truncated")

        monkeypatch.setattr(pok_tools, "judge_pok_write", _boom)
        tools = create_pok_tools(
            _manager(tool_env, "p1", "developer"),
            current_instance_id="inst-1",
            agent_id="developer",
        )
        out = tools[0].invoke(
            {"slug": "tok-02-a", "body": "a fact", "reason": "unit fixture reason"}
        )
        assert out["action"] == "created"
        assert out["admission"] == "heuristic-fallback"
        assert out["unavailable_reason"] == "truncated"
        assert out["admission"] not in pok_tools.POK_GATE_UNAVAILABLE_REASONS
        # the reason token keeps its own meaning
        assert out["unavailable_reason"] in pok_tools.POK_GATE_UNAVAILABLE_REASONS
