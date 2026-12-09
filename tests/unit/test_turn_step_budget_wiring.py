"""Production-path wiring proof for the per-agent turn-step budget.

Drives ``InstanceMessagingService._process_message_with_tracking`` for real
with a fake graph that captures the runnable ``config`` and asserts that
the per-agent budget resolved through the real registry + class table
lands on ``config["configurable"]["turn_step_budget"]``.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest

from daemon.config import (
    AgentsConfig,
    Config,
    DaemonConfig,
    LLMConfig,
    LimitsConfig,
    PersistenceConfig,
)
from daemon.manager import InstanceManager


def _make_config(graph_recursion_limit=300, turn_step_budget_by_agent=None,
                 turn_step_budget=None):
    cfg = Config(
        llm=LLMConfig(
            base_url="https://api.openai.com/v1",
            api_key="test-key",
            model="gpt-4",
            temperature=0.7,
        ),
        limits=LimitsConfig(graph_recursion_limit=graph_recursion_limit),
        persistence=PersistenceConfig(
            db_path=":memory:",
            checkpoint_ttl_hours=168,
            checkpoint_cleanup_interval=24,
            max_instance_history=300,
        ),
        daemon=DaemonConfig(host="0.0.0.0", port=8079),
        agents=AgentsConfig(directory="./agents"),
    )
    if turn_step_budget_by_agent is not None:
        cfg.limits.turn_step_budget_by_agent = turn_step_budget_by_agent
    if turn_step_budget is not None:
        cfg.limits.turn_step_budget = turn_step_budget
    return cfg


async def _drive(instance_id, agent_id, agent_tag, *, graph_recursion_limit=300,
                turn_step_budget_by_agent=None, caplog=None, turn_step_budget=None):
    mock_config = _make_config(graph_recursion_limit, turn_step_budget_by_agent,
                               turn_step_budget)
    mock_prompt_cache = Mock()
    mock_instance_repository = MagicMock()

    from types import SimpleNamespace
    row = SimpleNamespace(agent_id=agent_id, agent_tag=agent_tag, instance_id=instance_id, status="RUNNING", instance_metadata=None, project_id=None)
    mock_instance_repository.get.return_value = row
    mock_instance_repository.create.return_value = MagicMock(instance_id=instance_id)

    mock_graph = Mock()
    captured = {}

    async def mock_astream(*args, **kwargs):
        cfg = args[1] if len(args) > 1 else kwargs.get("config")
        captured["config"] = cfg
        from langchain_core.messages import AIMessage
        ai_msg = AIMessage(content="ok", id="m1")
        yield ("updates", {"agent": {"messages": [ai_msg]}})
        yield ("updates", {"agent": {"messages": []}})

    mock_graph.astream = mock_astream
    mock_graph.invoke = Mock(return_value={"messages": []})
    mock_graph.aget_state = AsyncMock(return_value=None)

    with patch("daemon.migrations.runner.MigrationRunner.run_pending_migrations", return_value=[]), \
         patch("daemon.manager.PromptCache", return_value=mock_prompt_cache), \
         patch("daemon.manager.build_instance_graph", return_value=mock_graph), \
         patch("daemon.manager.load_and_cache_prompt", return_value=("sys", 10)), \
         patch("daemon.manager.create_instance_tools", return_value=[]):
        manager = InstanceManager(mock_config)
        manager._instance_repository = mock_instance_repository
        manager.source_dispatcher = AsyncMock()
        manager.source_dispatcher.dispatch_message = AsyncMock(return_value=None)
        manager._project_repository = MagicMock()
        manager._project_repository.match_by_keywords = MagicMock(return_value=None)
        manager.instances[instance_id] = (mock_graph, "agents/" + agent_id)
        async def _get_instance(iid):
            return mock_graph
        manager.get_instance = _get_instance

        await manager._process_message_with_tracking(
            instance_id=instance_id,
            message="Hello",
            message_id="test-msg-001",
        )
    return captured


@pytest.mark.asyncio
async def test_developer_no_tag():
    captured = await _drive("test-instance", "developer", None)
    cfg = captured["config"]
    assert cfg["configurable"]["turn_step_budget"] == 1008
    assert cfg["configurable"]["agent_id"] == "developer"
    assert cfg["recursion_limit"] == 2100


@pytest.mark.asyncio
async def test_developer_v2_tag():
    captured = await _drive("test-instance", "developer", "v2")
    cfg = captured["config"]
    assert cfg["configurable"]["turn_step_budget"] == 1008
    assert cfg["configurable"]["agent_id"] == "developer[v2]"
    assert cfg["recursion_limit"] == 2100


@pytest.mark.asyncio
async def test_leader_base():
    captured = await _drive("test-instance", "leader", None)
    cfg = captured["config"]
    assert cfg["configurable"]["turn_step_budget"] == 240
    assert cfg["configurable"]["agent_id"] == "leader"
    assert cfg["recursion_limit"] == 300


@pytest.mark.asyncio
async def test_override_changes_what_class_receives():
    dev = await _drive("dev-instance", "developer", None)
    lead = await _drive("lead-instance", "leader", None)
    dev_budget = dev["config"]["configurable"]["turn_step_budget"]
    lead_budget = lead["config"]["configurable"]["turn_step_budget"]
    assert dev_budget == 1008 and lead_budget == 240 and dev_budget != lead_budget


@pytest.mark.asyncio
async def test_clamp_and_warn(caplog):
    import logging
    caplog.set_level(logging.WARNING)
    captured = await _drive(
        "lead-instance", "leader", None,
        turn_step_budget_by_agent={"leader": 300},
    )
    cfg = captured["config"]
    assert cfg["configurable"]["turn_step_budget"] == 299
    assert any(
        "[TURN-BUDGET] budget unreachable" in r.message and "leader" in r.message
        for r in caplog.records
    )


# Resolver-level tests
def test_class_table_precedence():
    from daemon.registry import AgentMetadata, resolve_turn_step_budget

    meta = AgentMetadata(
        id="developer", name="Developer", path="/tmp/x",
        turn_step_budget=5000,
        turn_step_budget_multiplier=2.0,
    )
    # meta absolute beats table
    assert resolve_turn_step_budget(
        240, meta, ceiling=10000, class_budgets={"developer": 1008}, agent_class="developer"
    ) == 5000
    # table beats multiplier
    meta2 = AgentMetadata(id="developer", name="Developer", path="/tmp/x", turn_step_budget_multiplier=2.0)
    assert resolve_turn_step_budget(
        240, meta2, ceiling=10000, class_budgets={"developer": 1008}, agent_class="developer"
    ) == 1008
    # table beats base
    meta3 = AgentMetadata(id="developer", name="Developer", path="/tmp/x")
    assert resolve_turn_step_budget(
        240, meta3, ceiling=10000, class_budgets={"developer": 1008}, agent_class="developer"
    ) == 1008
    # unknown class -> base
    meta4 = AgentMetadata(id="leader", name="Leader", path="/tmp/x")
    assert resolve_turn_step_budget(
        240, meta4, ceiling=10000, class_budgets={"developer": 1008}, agent_class="leader"
    ) == 240


def test_clamp_and_warn_resolver(caplog):
    import logging
    caplog.set_level(logging.WARNING)
    from daemon.registry import AgentMetadata, resolve_turn_step_budget

    meta = AgentMetadata(id="leader", name="Leader", path="/tmp/x")
    r = resolve_turn_step_budget(240, meta, ceiling=300, class_budgets={"leader": 300}, agent_class="leader")
    assert r == 299
    assert any("[TURN-BUDGET] budget unreachable" in rec.message and "leader" in rec.message for rec in caplog.records)


def test_no_clamp_when_ceiling_none_or_zero():
    from daemon.registry import AgentMetadata, resolve_turn_step_budget

    meta = AgentMetadata(id="leader", name="Leader", path="/tmp/x")
    assert resolve_turn_step_budget(240, meta, ceiling=None, class_budgets={"leader": 1000}, agent_class="leader") == 1000
    assert resolve_turn_step_budget(240, meta, ceiling=0, class_budgets={"leader": 1000}, agent_class="leader") == 1000


def test_two_arg_backward_compat():
    from daemon.registry import AgentMetadata, resolve_turn_step_budget

    # None meta
    assert resolve_turn_step_budget(240, None) == 240
    meta = AgentMetadata(id="x", name="X", path="/tmp/x", turn_step_budget=50, turn_step_budget_multiplier=2.0)
    assert resolve_turn_step_budget(10, meta) == 50
    meta2 = AgentMetadata(id="x", name="X", path="/tmp/x", turn_step_budget_multiplier=2.0)
    assert resolve_turn_step_budget(10, meta2) == 20
    meta3 = AgentMetadata(id="x", name="X", path="/tmp/x", turn_step_budget_multiplier=0)
    assert resolve_turn_step_budget(10, meta3) == 10


def test_defaults():
    from daemon.config import LimitsConfig

    assert LimitsConfig().turn_step_budget == 240
    assert LimitsConfig().turn_step_budget_by_agent == {
        "developer": 1008,
        "developer[v2]": 1008,
        "wanderer": 1200,
        "architect": 1200,
    }
    desc = LimitsConfig.model_fields["turn_step_budget"].description
    assert "MEASUREMENT" in desc
    assert "NO production dispatch site" not in desc


# ---------------------------------------------------------------------------
# FIX 1 — the base-0 GLOBAL KILL-SWITCH
# ---------------------------------------------------------------------------

def test_kill_switch_base_zero_overrides_every_tier():
    """A zero-valued base returns 0 for EVERY agent — the absolute tier,
    the class table AND the multiplier tier cannot resurrect the guard."""
    from daemon.registry import AgentMetadata, resolve_turn_step_budget

    # (a) base 0 + an ABSOLUTE meta override of 500 + a class-table entry
    meta_abs = AgentMetadata(
        id="leader", name="Leader", path="/tmp/x", turn_step_budget=500
    )
    assert resolve_turn_step_budget(
        0, meta_abs, class_budgets={"leader": 500}, agent_class="leader"
    ) == 0

    # (b) base 0 + a multiplier of 2.0
    meta_mult = AgentMetadata(
        id="developer", name="Developer", path="/tmp/x",
        turn_step_budget_multiplier=2.0,
    )
    assert resolve_turn_step_budget(0, meta_mult) == 0

    # (c) base 0 + no metadata at all
    assert resolve_turn_step_budget(0, None) == 0

    # (d) base 0.0 (zero-valued) behaves identically
    assert resolve_turn_step_budget(0.0, meta_abs) == 0


def test_kill_switch_docstring_and_descriptions_claim_it():
    """The knob's own contract ("0 = fully OFF … kill-switched") must be
    TRUE for per-agent tiers: the resolver docstring and both config
    descriptions must say so."""
    from daemon.registry import resolve_turn_step_budget
    from daemon.config import LimitsConfig

    doc = resolve_turn_step_budget.__doc__ or ""
    assert "KILL-SWITCH" in doc
    assert "class table" in doc

    budget_desc = LimitsConfig.model_fields["turn_step_budget"].description
    assert "GLOBAL KILL-SWITCH" in budget_desc
    table_desc = LimitsConfig.model_fields[
        "turn_step_budget_by_agent"
    ].description
    assert "overrides EVERY entry in this table" in table_desc


@pytest.mark.asyncio
async def test_kill_switch_base_zero_through_production_path():
    """PRODUCTION PATH: with the base at 0 the CAPTURED config carries
    configurable["turn_step_budget"] == 0 for developer — the class
    table must NOT resurrect it."""
    captured = await _drive(
        "dev-instance", "developer", None, turn_step_budget=0
    )
    cfg = captured["config"]
    assert cfg["configurable"]["turn_step_budget"] == 0
    # the class table is still present on the config, but the resolver's
    # kill-switch wins — the captured value is 0, not 1008
    assert cfg["configurable"]["turn_step_budget"] != 1008


@pytest.mark.asyncio
async def test_nonzero_base_still_yields_table_values():
    """KEEP: a base of 240 must still yield 1008 for developer and 240
    for leader — the kill-switch fires ONLY at a zero-valued base."""
    dev = await _drive("dev-instance", "developer", None, turn_step_budget=240)
    lead = await _drive("lead-instance", "leader", None, turn_step_budget=240)
    assert dev["config"]["configurable"]["turn_step_budget"] == 1008
    assert lead["config"]["configurable"]["turn_step_budget"] == 240
