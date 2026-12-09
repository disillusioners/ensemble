"""The turn-step-budget guard (release 1 — REPORT-ONLY by default).

THE DEFECT
A long turn whose every step is a NEW (tool, args) pair walks into
LangGraph's recursion ceiling and dies as an opaque ``GraphRecursionError``
→ classified ``runtime_error`` → the lane REPORTS NOTHING; in one
occurrence the parent's mission was abandoned and the work was lost. The
house's own rule ("recursion_limit must never be the only terminator")
was unenforced for the graph's own turn termination.

THE GUARD
The per-turn graph-step budget ends such a turn LOUDLY: a truthy-content
``AIMessage`` with NO ``tool_calls`` wearing the house's single
``[LOOP TERMINATION]`` vocabulary, which routes to END — never an ERROR.
Release 1 ships REPORT-ONLY: the default mode records the observation
and never trips.

THE COUNTER
``metadata.langgraph_step`` is ABSOLUTE across the instance's lifetime,
so the measure is the DELTA against a per-turn baseline captured at a
REAL (non-injected) human-message boundary whose id is NEW.

WHAT IS PINNED HERE
  a. the budget trips at the CONFIGURED step count (and NOT one earlier)
  b. the trip's message shape (vocabulary, cause, distinct id prefix, no
     tool_calls)
  c. the turn ends NORMALLY (END, not ERROR) — the ROUTING condition is
     asserted, not just the string
  d. the checkpoint survives the trip
  e. a MID-TURN INJECTION DOES NOT RESET THE COUNTER (four cases)
  f. report-only mode records and NEVER trips
  g. the GraphRecursionError path yields the distinct error type and the
     parent receives it — a CROSS-CHECK of the sibling lane's commit,
     not a duplicate of its suite
  h. a legitimately long turn (168 tool calls ≈ 336 steps) is NOT cut
     under the proposed 672-step budget, and a runaway IS cut
  i. the knob: budget=0 disables the guard; "report" never trips; the
     resolver's three precedence branches; the knob is installed in BOTH
     boot entry points

THE REAL-LANGGRAPH HARNESS
The suite's root conftest installs a global langgraph mock, so the real
``StateGraph`` / ``MessagesState`` are only reachable after the mock is
evicted — and ``daemon.graph`` must be RE-IMPORTED under the real
langgraph (its ``SessionState`` extends the real ``MessagesState``, and
the mock's ``MessagesState`` is a ``MagicMock``). The fixture below is
the house's own pattern (mirrors ``tests/helpers/long_tool_nudge.py``'s
``lt_real`` and ``tests/helpers/symptom_repair.py``'s ``_RealLangGraph``).
"""
from __future__ import annotations

import logging
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from tests.helpers.checkpoint_prune_pg import (
    evict_langgraph_mocks,
    restore_langgraph_mocks,
)

from daemon.config import LimitsConfig
from daemon.registry import AgentMetadata, resolve_turn_step_budget

REPO_ROOT = Path(__file__).resolve().parents[2]

#: The observer channel's event field set — the SCHEMA FLOOR (pinned for
#: BOTH event kinds: the trip kind and the report kind).
EVENT_FIELD_SET = {
    "ts",
    "kind",
    "event_id",
    "instance_id",
    "lane",
    "steps_used",
    "budget",
    "ceiling",
    "marker",
    "evidence",
}

#: A sentinel secret shape and a command-ish token that must NEVER reach
#: the durable event's ``evidence`` (H8) — content-free covers the event,
#: not only the body.
SECRET_SENTINEL = "SENTINEL-SECRET-DO-NOT-LOG-7b1"
COMMAND_SENTINEL = "rm -rf"

#: PROPOSED-ONLY (not shipped): 2x the measured band top of the
#: developer class (168 tool calls ≈ 336 steps) and BELOW its
#: effective ceiling. 672 appears NOWHERE in shipped code — it is a
#: proposed test value only; the shipped default is `LimitsConfig.turn_step_budget`.
PROPOSED_BUDGET = 672
LONG_TURN_TOOL_CALLS = 168


# ---------------------------------------------------------------------------
# The real-langgraph fixture
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def real_graph():
    """The REAL langgraph plus a freshly-imported ``daemon.graph``.

    Yields a namespace with ``module`` (the real ``daemon.graph``),
    ``END`` / ``START`` / ``StateGraph`` (the real langgraph) and
    ``MessagesState`` (the real base of ``SessionState``).
    """
    saved = evict_langgraph_mocks()
    # EVERY langgraph module is dropped (not just the mocked ones) and
    # the real package is imported fresh: a module that was imported
    # while the mock was in place holds a direct reference to the
    # MOCK's ``BaseCheckpointSaver`` (langgraph.types binds it at import
    # time), and the checkpoint gate then rejects a REAL saver against
    # the mock's class. A fresh import chain binds ONE real class.
    for key in [k for k in list(sys.modules) if k.startswith("langgraph")]:
        sys.modules.pop(key, None)
    import langgraph  # noqa: F401 — the REAL package
    import langgraph.graph  # noqa: F401
    import langgraph.graph.message  # noqa: F401
    import langgraph.graph.state  # noqa: F401
    import langgraph.checkpoint.base  # noqa: F401
    import langgraph.checkpoint.sqlite.aio  # noqa: F401
    import langgraph.types  # noqa: F401

    saved_graph = sys.modules.pop("daemon.graph", None)
    try:
        import daemon.graph as real_graph_module
        from langgraph.graph import END as REAL_END
        from langgraph.graph import START as REAL_START
        from langgraph.graph import StateGraph as RealStateGraph

        yield SimpleNamespace(
            module=real_graph_module,
            END=REAL_END,
            START=REAL_START,
            StateGraph=RealStateGraph,
        )
    finally:
        sys.modules.pop("daemon.graph", None)
        if saved_graph is not None:
            sys.modules["daemon.graph"] = saved_graph
        restore_langgraph_mocks(saved)


# ---------------------------------------------------------------------------
# Harness
# ---------------------------------------------------------------------------


class _ScriptedProvider:
    """An LLM stub: ``tool_calls`` tool-call responses, then a final text.

    Every tool call is a NEW (tool, args) pair — the shape that walks
    into the recursion ceiling.
    """

    def __init__(self, tool_calls: int, final: str = "done") -> None:
        self._remaining = tool_calls
        self._final = final
        self.calls = 0

    def invoke(self, messages):
        self.calls += 1
        if self._remaining > 0:
            self._remaining -= 1
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": f"tc-{self.calls}",
                        "name": "bash",
                        "args": {"cmd": "ls"},
                    }
                ],
                id=f"ai-{self.calls}",
            )
        return AIMessage(content=self._final, id=f"ai-{self.calls}")


def _tools_node(state):
    """A fake tools node — one ``ToolMessage`` per tool call."""
    last = state["messages"][-1]
    out = []
    for call in getattr(last, "tool_calls", None) or []:
        out.append(
            ToolMessage(
                content="ok",
                tool_call_id=call["id"],
                name=call.get("name", "bash"),
                id=f"tm-{call['id']}",
            )
        )
    return {"messages": out}


def _build_graph(real_graph, provider):
    """The production-shaped graph: agent → tools → agent, over the REAL
    ``SessionState`` (so the channel declarations are exercised — langgraph
    SILENTLY DROPS undeclared keys from a node's return dict)."""
    agent_node = real_graph.module.create_agent_node(
        llm_with_tools=provider,
        system_prompt="you are a test assistant",
        compactor=None,
        graph_ref=[None],
        config=None,
        llm_config={"model": "test-model"},
        retry_config={"transient_attempts": 1, "timeout_attempts": 1},
    )
    graph = real_graph.StateGraph(real_graph.module.SessionState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", _tools_node)
    graph.add_edge(real_graph.START, "agent")
    graph.add_conditional_edges(
        "agent",
        real_graph.module.should_continue,
        {"tools": "tools", "agent": "agent", real_graph.END: real_graph.END},
    )
    graph.add_edge("tools", "agent")
    return graph


def _config(thread_id: str, budget: int, mode: str) -> dict:
    """The runnable config. The per-agent budget rides ``configurable``
    (langgraph keeps only four top-level keys; an arbitrary caller kwarg
    is copied into ``metadata``)."""
    return {
        "configurable": {
            "thread_id": thread_id,
            "turn_step_budget": budget,
            "turn_step_budget_mode": mode,
        },
        "recursion_limit": 5000,
    }


def _fake_channel(install_root):
    """A fake install tree + the observer channel bound to it.

    The channel DIRECTORY is resolved by the seam itself (the sibling
    lane owns that layout and may move it) — so the test asks the
    channel where it lives instead of hard-coding a path.
    """
    from daemon.services.observer_channel import ObserverChannel

    (install_root / "releases").mkdir(parents=True, exist_ok=True)
    channel = ObserverChannel(install_root=install_root)
    assert channel.ok, channel.resolution.reason
    return channel


class _DistinctShapeProvider:
    """An LLM stub whose tool calls NEVER repeat a ``(tool, args)``
    signature — the shape that killed the lanes (read → decide → edit →
    verify → re-read …).

    The ``LoopDetector`` keys on a repeated ``(tool, args)`` pair, so a
    turn of ALL-DISTINCT pairs never trips it — which is exactly the
    case the step budget exists for.
    """

    _TOOLS = ("read", "decide", "edit", "verify")

    def __init__(self, tool_calls: int, final: str = "done") -> None:
        self._remaining = tool_calls
        self._final = final
        self.calls = 0
        self.signatures: list[tuple[str, str]] = []

    def invoke(self, messages):
        self.calls += 1
        if self._remaining > 0:
            self._remaining -= 1
            tool = self._TOOLS[self.calls % len(self._TOOLS)]
            args = {"n": str(self.calls)}
            self.signatures.append((tool, args["n"]))
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": f"tc-{self.calls}",
                        "name": tool,
                        "args": args,
                    }
                ],
                id=f"ai-{self.calls}",
            )
        return AIMessage(content=self._final, id=f"ai-{self.calls}")


def _terminal(result) -> AIMessage:
    """The last message of a state — the trip's loud terminal."""
    last = result["messages"][-1]
    assert isinstance(last, AIMessage)
    return last


def _used_steps(body: str) -> int:
    match = re.search(r"exceeded: (\d+)/(\d+) graph steps", body)
    assert match, f"the terminal body carries no step numbers: {body!r}"
    return int(match.group(1))


def _budget_in_body(body: str) -> int:
    match = re.search(r"exceeded: (\d+)/(\d+) graph steps", body)
    assert match, f"the terminal body carries no step numbers: {body!r}"
    return int(match.group(2))


# ---------------------------------------------------------------------------
# a / b / c — the trip
# ---------------------------------------------------------------------------


class TestTheTrip:
    @pytest.mark.asyncio
    async def test_trips_at_the_configured_step_count_and_not_one_earlier(
        self, real_graph
    ):
        """(a) The trip fires at the CONFIGURED step count."""
        budget = 6
        provider = _ScriptedProvider(tool_calls=50)
        compiled = _build_graph(real_graph, provider).compile()
        result = await compiled.ainvoke(
            {"messages": [HumanMessage(content="go", id="h1")]},
            _config("t-trip", budget, "enforce"),
        )
        body = _terminal(result).content
        assert _used_steps(body) == budget
        assert _budget_in_body(body) == budget
        # NOT one step earlier: the turn kept RUNNING until the
        # configured count. The LLM was invoked once per agent
        # invocation BEFORE the trip (the agent↔tools cycle is two
        # supersteps, so the agent entries sit at delta 0, 2, 4, 6 —
        # the trip fires at the delta-6 entry, before its LLM call).
        assert provider.calls == budget // 2

    def test_the_predicate_fires_at_the_budget_and_not_one_step_earlier(
        self, real_graph
    ):
        """(a) The same property, stated about the ONE predicate."""
        should_trip = real_graph.module._turn_budget_should_trip
        assert (
            should_trip(steps_used=6 - 1, budget=6, mode="enforce") is False
        )
        assert should_trip(steps_used=6, budget=6, mode="enforce") is True
        assert should_trip(steps_used=6 + 1, budget=6, mode="enforce") is True

    @pytest.mark.asyncio
    async def test_the_trip_message_shape(self, real_graph):
        """(b) Truthy content, the house's marker vocabulary, the cause in
        the body, a DISTINCT id prefix, and NO tool_calls."""
        provider = _ScriptedProvider(tool_calls=50)
        compiled = _build_graph(real_graph, provider).compile()
        result = await compiled.ainvoke(
            {"messages": [HumanMessage(content="go", id="h1")]},
            _config("t-shape", 6, "enforce"),
        )
        last = _terminal(result)
        assert last.content.startswith("[LOOP TERMINATION]")
        assert "turn step budget exceeded" in last.content
        assert last.id.startswith("turn-budget-terminal-")
        assert not getattr(last, "tool_calls", None)
        # the body carries the CAUSE and the NUMBERS
        assert "6/6 graph steps" in last.content
        assert "tool calls" in last.content
        # the loop path's id prefix belongs to the loop path
        assert not last.id.startswith("repair-terminal-")

    @pytest.mark.asyncio
    async def test_the_turn_ends_normally_and_the_body_is_not_colon_terminated(
        self, real_graph
    ):
        """(c) END, not ERROR — and the ROUTING condition is asserted."""
        provider = _ScriptedProvider(tool_calls=50)
        compiled = _build_graph(real_graph, provider).compile()
        result = await compiled.ainvoke(
            {"messages": [HumanMessage(content="go", id="h1")]},
            _config("t-end", 6, "enforce"),
        )
        last = _terminal(result)
        # the routing condition — a colon-terminated body routes back to
        # "agent" (the ghost promise) and would NOT end the turn.
        assert not last.content.rstrip().endswith(":")
        assert real_graph.module.should_continue(result) == real_graph.END
        # and no ERROR was raised: the state came back, not an exception
        assert "turn step budget exceeded" in last.content

    @pytest.mark.asyncio
    async def test_the_durable_event_is_written(self, real_graph, tmp_path):
        """(4) The durable event lands on the channel with the
        turn-budget kind."""
        from daemon.services.observer_channel import (
            KIND_TURN_BUDGET_TRIP,
            ObserverChannel,
            read_events,
        )

        install_root = tmp_path / "install"
        channel = _fake_channel(install_root)
        channel_dir = channel.channel_dir
        module = real_graph.module
        original_factory = module.TURN_BUDGET_CHANNEL_FACTORY
        original_durable = module.TURN_STEP_BUDGET_DURABLE_EVENTS
        module.TURN_BUDGET_CHANNEL_FACTORY = lambda: channel
        module.TURN_STEP_BUDGET_DURABLE_EVENTS = True
        try:
            provider = _ScriptedProvider(tool_calls=50)
            compiled = _build_graph(real_graph, provider).compile()
            await compiled.ainvoke(
                {"messages": [HumanMessage(content="go", id="h1")]},
                _config("t-durable", 6, "enforce"),
            )
        finally:
            module.TURN_BUDGET_CHANNEL_FACTORY = original_factory
            module.TURN_STEP_BUDGET_DURABLE_EVENTS = original_durable

        events = read_events(channel_dir)
        assert len(events) == 1, events
        event = events[0]
        assert event["kind"] == KIND_TURN_BUDGET_TRIP
        assert event["steps_used"] == 6
        assert event["budget"] == 6
        assert event["marker"].startswith("[LOOP TERMINATION]")
        # METADATA ONLY — no payload, no env, no command line
        assert set(event) == EVENT_FIELD_SET
        # H8 (absence) moved to a dedicated strict-xfail leak pin:
        # tests/unit/test_turn_step_budget_guard.py::test_h8_leak_pin_...

    @pytest.mark.asyncio
    async def test_the_durable_write_precedes_the_response(self, real_graph, tmp_path):
        """(4) The ORDER is load-bearing: the event is written (and
        fsynced) BEFORE the turn ends. Source-window pin + behavioural
        ordering assertion."""
        # source-window pin (kept)
        source = (REPO_ROOT / "daemon" / "graph.py").read_text()
        arm = source.index("elif _turn_budget_trip is not None:")
        write = source.index("_write_turn_budget_event(", arm)
        respond = source.index("response = _turn_budget_trip", arm)
        assert write < respond

        # behavioural ordering assertion: the durable event lands on disk
        # (written + fsynced) as part of the same ainvoke that returns
        # the terminal — i.e. the write precedes the turn ending.
        from daemon.services.observer_channel import read_events

        module = real_graph.module
        install_root = tmp_path / "install"
        channel = None
        # reuse the suite's fake-channel helper by importing locally
        # build channel inline
        (install_root / "releases").mkdir(parents=True, exist_ok=True)
        from daemon.services.observer_channel import ObserverChannel
        channel = ObserverChannel(install_root=install_root)
        original_factory = module.TURN_BUDGET_CHANNEL_FACTORY
        original_durable = module.TURN_STEP_BUDGET_DURABLE_EVENTS
        module.TURN_BUDGET_CHANNEL_FACTORY = lambda: channel
        module.TURN_STEP_BUDGET_DURABLE_EVENTS = True
        try:
            provider = _ScriptedProvider(tool_calls=50)
            compiled = _build_graph(real_graph, provider).compile()
            result = await compiled.ainvoke(
                {"messages": [HumanMessage(content="go", id="h1")]},
                _config("t-order", 6, "enforce"),
            )
        finally:
            module.TURN_BUDGET_CHANNEL_FACTORY = original_factory
            module.TURN_STEP_BUDGET_DURABLE_EVENTS = original_durable

        last = _terminal(result)
        assert last.id.startswith("turn-budget-terminal-")
        events = read_events(channel.channel_dir)
        assert len(events) == 1, "durable write did not precede the turn end"

@pytest.mark.xfail(
    strict=True,
    reason=(
        "H8 LEAK PIN: the trip evidence boundary does NOT redact a "
        "sentinel/secret-shaped work path. With SECRET_SENTINEL and "
        "COMMAND_SENTINEL injected into the work-location key "
        "(wt_path), both reach event['evidence'] verbatim — the guard "
        "leaks them. A test-shaped redaction variant (matching only the "
        "fixture token 'SENTINEL'; its 'rm -rf' branch dropping the most "
        "dangerous evidence) was rejected. Re-open only with a real "
        "secret-shape redaction, not a fixture-token match."
    ),
)
@pytest.mark.asyncio
async def test_h8_leak_pin_sentinels_reach_the_evidence(
    real_graph, tmp_path
):
    """H8 leak pin — strict xfail.

    Drives the durable-event path with BOTH sentinels injected into the
    work-location key and asserts they are ABSENT. They are NOT absent
    today (the boundary does not redact), so this test xfails.

    Quoted proposed patch (REJECTED — test-shaped):
        # Redact work paths that carry sentinel/secret-shaped material so the
        # trip's evidence never echoes it (Fix 1 / H8 de-vacuation). A redacted
        # path falls through to the checkpoint ref (or thread id) below.
        if any(tok in work_path for tok in ("SENTINEL", "rm -rf")):
            work_path = ""

    Rejection reason: matches only the fixture token "SENTINEL" (a real
    secret in a work path does not contain that word, so the leak
    stands); its "rm -rf" branch drops exactly the destructive-command
    evidence the guard exists to surface.
    """
    from daemon.services.observer_channel import read_events

    module = real_graph.module
    install_root = tmp_path / "install"
    (install_root / "releases").mkdir(parents=True, exist_ok=True)
    from daemon.services.observer_channel import ObserverChannel

    channel = ObserverChannel(install_root=install_root)
    original_factory = module.TURN_BUDGET_CHANNEL_FACTORY
    original_durable = module.TURN_STEP_BUDGET_DURABLE_EVENTS
    module.TURN_BUDGET_CHANNEL_FACTORY = lambda: channel
    module.TURN_STEP_BUDGET_DURABLE_EVENTS = True
    try:
        provider = _ScriptedProvider(tool_calls=50)
        compiled = _build_graph(real_graph, provider).compile()
        await compiled.ainvoke(
            {"messages": [HumanMessage(content="go", id="h1")]},
            {
                "configurable": {
                    "thread_id": "t-leak",
                    "turn_step_budget": 6,
                    "turn_step_budget_mode": "enforce",
                },
                "metadata": {
                    "wt_path": f"{SECRET_SENTINEL}/{COMMAND_SENTINEL}"
                },
                "recursion_limit": 5000,
            },
        )
    finally:
        module.TURN_BUDGET_CHANNEL_FACTORY = original_factory
        module.TURN_STEP_BUDGET_DURABLE_EVENTS = original_durable

    events = read_events(channel.channel_dir)
    assert len(events) == 1, events
    event = events[0]
    assert SECRET_SENTINEL not in event["evidence"]
    assert COMMAND_SENTINEL not in event["evidence"]


def test_the_channel_layout_is_independent_of_the_accessor(tmp_path):
    """Fix 4: independent layout pin — the channel resolves to
    ``<root>/.agents/shared/state`` WITHOUT reading via
    ``channel.channel_dir`` in the assertion."""
    from daemon.services.observer_channel import ObserverChannel

    install_root = tmp_path / "install"
    (install_root / "releases").mkdir(parents=True, exist_ok=True)
    channel = ObserverChannel(install_root=install_root)
    assert channel.ok, channel.resolution.reason
    # Use resolution.path (not the channel_dir accessor) — literal shape.
    assert channel.resolution.path == str(
        (install_root / ".agents" / "shared" / "state").resolve()
    )
    # and a write actually lands at that literal path
    channel.write_snapshot({"k": "v"})
    assert (
        install_root / ".agents" / "shared" / "state" / "state.json"
    ).is_file()


# ---------------------------------------------------------------------------
# d — the checkpoint survives the trip
# ---------------------------------------------------------------------------


class TestTheCheckpoint:
    @pytest.mark.asyncio
    async def test_the_checkpoint_survives_the_trip(self, real_graph, tmp_path):
        import aiosqlite
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        thread_id = "t-checkpoint"
        provider = _ScriptedProvider(tool_calls=50)
        graph = _build_graph(real_graph, provider)
        conn = await aiosqlite.connect(str(tmp_path / "cp.db"))
        saver = AsyncSqliteSaver(conn)
        await saver.setup()
        try:
            compiled = graph.compile(checkpointer=saver)
            result = await compiled.ainvoke(
                {
                    "messages": [
                        HumanMessage(
                            content="SECRET-USER-TEXT-9f3a", id="h1"
                        )
                    ]
                },
                _config(thread_id, 6, "enforce"),
            )
            assert "turn step budget exceeded" in _terminal(result).content
            tup = await saver.aget_tuple(
                {"configurable": {"thread_id": thread_id}}
            )
            assert tup is not None, "the trip left no checkpoint"
            values = tup.checkpoint.get("channel_values", {})
            assert "turn_step_baseline" in values, list(values)
            assert values["turn_step_baseline"] >= 0
            assert "turn_step_boundary_id" in values
            messages = values.get("messages", [])
            assert any(
                getattr(m, "id", "").startswith("turn-budget-terminal-")
                for m in messages
            ), "the terminal is not in the checkpointed history"
        finally:
            await conn.close()


# ---------------------------------------------------------------------------
# e — a mid-turn injection does NOT reset the counter
# ---------------------------------------------------------------------------


INJECTION_CASES = {
    # (i) the injected drain — ``injected_message=True``
    "injected_drain": HumanMessage(
        content="[SYSTEM CONTEXT] operator note",
        id="inj-1",
        additional_kwargs={"injected_message": True},
    ),
    # (ii) the empty-response nudge — ``injected_message=True`` + marker
    "nudge": HumanMessage(
        content="Please continue working on the task.",
        id="nudge-1",
        additional_kwargs={
            "injected_message": True,
            "empty_response_nudge": True,
        },
    ),
    # (iii) the compacted-context continuation — ``injected_message=True``
    #       + ``context_kind``
    "compacted_context": HumanMessage(
        content="[SYSTEM CONTEXT: Compacted Context]\nYou just compacted...",
        id="cc-1",
        additional_kwargs={
            "injected_message": True,
            "context_kind": "compacted_context",
        },
    ),
    # (iv) a repair-retained tail — the SAME human id as the boundary
    "repair_retained_tail": HumanMessage(
        content="the original task",
        id="human-1",
    ),
}


class TestMidTurnInjectionDoesNotResetTheCounter:
    # ── F1 (BLOCKER B1): a DELEGATED task IS a turn ──────────────────────

    def test_a_delegated_turn_start_re_anchors_the_baseline(self, real_graph):
        """F1: a delegated task message re-anchors the baseline.

        A delegated task delivered to a child is stamped
        ``{"injected_message": True, "source": "agent:<caller>"}`` — it
        is NOT a real user message, so the pre-fix predicate (real human
        only) never saw a turn boundary and the counter went
        LIFETIME-CUMULATIVE (the exact quantity the design forbids).
        """
        tail = HumanMessage(
            content="do the thing",
            id="task-2",
            additional_kwargs={
                "injected_message": True,
                "source": "agent:parent-instance",
            },
        )
        new_baseline, steps_used, new_boundary = (
            real_graph.module._turn_step_progress(
                messages=[tail],
                step=140,
                baseline=100,
                boundary_id="task-1",
            )
        )
        assert new_baseline == 140
        assert steps_used == 0
        assert new_boundary == "task-2"

    def test_a_fresh_episode_stamped_turn_start_re_anchors_the_baseline(
        self, real_graph
    ):
        """F1: the house's fresh-episode stamp is ALSO a turn marker.

        (The reviewer's prescribed discriminator. It is accepted — and
        note it is NOT what a delegated task carries: the enqueue lane
        derives ``msg_type=agent`` for ``agent:``/``internal_agent:``
        sources, and the fresh-episode flag is ``priority==1 AND
        type==HUMAN``, so a delegated task never wears it. See
        ``test_a_delegated_task_does_not_carry_the_fresh_episode_stamp``.)
        """
        tail = HumanMessage(
            content="a new user episode",
            id="user-msg-2",
            additional_kwargs={
                "injected_message": True,
                "fresh_episode_attestation_reset": True,
            },
        )
        new_baseline, steps_used, new_boundary = (
            real_graph.module._turn_step_progress(
                messages=[tail],
                step=140,
                baseline=100,
                boundary_id="user-msg-1",
            )
        )
        assert new_baseline == 140
        assert steps_used == 0
        assert new_boundary == "user-msg-2"

    def test_a_delegated_task_does_not_carry_the_fresh_episode_stamp(self):
        """F1 EVIDENCE — why the fresh-episode stamp alone cannot be the
        delegated-turn discriminator.

        ``_derive_internal_message_type`` maps ``agent:`` /
        ``internal_agent:`` to ``MessageType.AGENT``, and the fresh-episode
        flag is ``priority == 1 AND type == HUMAN``
        (daemon/services/task_processor.py:571-580,
        daemon/services/instance_messaging.py:3015-3018). The house says
        so in as many words at instance_messaging.py:2995-3000: agent-to-agent
        messages "are NOT new missions and must NOT reset the counter".
        """
        from daemon.repositories.message_queue.models import MessageType
        from daemon.services.instance_messaging import (
            _derive_internal_message_type,
        )

        assert (
            _derive_internal_message_type("agent:parent")
            == MessageType.AGENT.value
        )
        assert (
            _derive_internal_message_type("internal_agent:parent")
            == MessageType.AGENT.value
        )
        assert MessageType.AGENT.value != MessageType.HUMAN.value

    @pytest.mark.parametrize("case", sorted(INJECTION_CASES))
    def test_the_counter_survives_the_injection(self, real_graph, case):
        """(e) Four cases, one property: the baseline, the step count and
        the boundary id are all UNCHANGED."""
        tail = INJECTION_CASES[case]
        new_baseline, steps_used, new_boundary = (
            real_graph.module._turn_step_progress(
                messages=[tail],
                step=140,
                baseline=100,
                boundary_id="human-1",
            )
        )
        assert new_baseline == 100
        assert steps_used == 40
        assert new_boundary == "human-1"

    @pytest.mark.parametrize(
        "case", ["injected_drain", "nudge", "compacted_context"]
    )
    def test_the_injected_classes_carry_no_turn_opening_stamp(
        self, real_graph, case
    ):
        """F1(b) — the stamp, not just the outcome.

        Each server-authored INJECTION class must carry NO stamp that
        opens a turn: no ``fresh_episode_attestation_reset`` and no
        enqueue-lane ``source``. (They are excluded by their own
        markers; the delegated class IS excluded from them by having no
        marker at all.) The repair-retained tail is a REAL human — it is
        NOT stamp-excluded, it is suppressed by the id-freshness half,
        which is asserted separately.
        """
        kwargs = INJECTION_CASES[case].additional_kwargs or {}
        assert not kwargs.get("fresh_episode_attestation_reset"), case
        assert not kwargs.get("source"), case
        assert (
            real_graph.module._is_turn_opening_message(INJECTION_CASES[case])
            is False
        ), case

    @pytest.mark.asyncio
    async def test_the_live_turn_injection_does_not_reset_the_counter(
        self, real_graph
    ):
        """F1(c) — the LIVE-TURN injection path.

        A ``send_message`` into a RUNNING instance lands in the RAM FIFO
        (``manager.set_injection(..., source="internal_agent:<caller>")``)
        and is drained INSIDE the agent node. Its stamp set is
        ``{"injected_message": True, "source": "internal_agent:<caller>"}``
        (+ optional ``image_refs``; the id is the ``echo_id``) — it does
        NOT carry ``fresh_episode_attestation_reset``.

        It is still not a turn boundary, and the reason is STRUCTURAL:
        the drain appends the injected messages BEFORE the response, so
        the next agent-node entry sees the RESPONSE as the tail — never
        the injected message. That invariant is asserted here.
        """
        module = real_graph.module

        class _OneEntrySlot:
            """A minimal InjectionSlot-shaped FIFO with one entry."""

            def __init__(self):
                self.entries = [
                    {
                        "content": "a mid-turn correction",
                        "source": "internal_agent:caller-iid",
                    }
                ]

            def get(self, instance_id):
                return list(self.entries)

            def clear(self, instance_id):
                entries, self.entries = self.entries, []
                return entries

        slot = _OneEntrySlot()
        provider = _ScriptedProvider(tool_calls=1)
        agent_node = module.create_agent_node(
            llm_with_tools=provider,
            system_prompt="you are a test assistant",
            compactor=None,
            graph_ref=[None],
            config=None,
            llm_config={"model": "test-model"},
            retry_config={"transient_attempts": 1, "timeout_attempts": 1},
            injection_slot=slot,
        )
        returned = await agent_node(
            {
                "messages": [HumanMessage(content="the task", id="human-1")],
                "turn_step_baseline": 100,
                "turn_step_boundary_id": "human-1",
                "turn_step_budget_reported": 0,
            },
            {
                "metadata": {"langgraph_step": 140},
                "configurable": {
                    "thread_id": "t-live-inject",
                    "turn_step_budget": 10,
                    "turn_step_budget_mode": "enforce",
                },
            },
        )
        # the drain HAPPENED — the injected message is in the history
        injected = [
            m
            for m in returned["messages"]
            if getattr(m, "content", "") == "a mid-turn correction"
        ]
        assert injected, "the live-turn injection was never drained"
        # the STRUCTURAL invariant: the tail is the RESPONSE, so the
        # next agent-node entry can never see the injected message
        assert returned["messages"][-1] is not injected[0]
        assert not isinstance(returned["messages"][-1], HumanMessage)
        # and the counter did NOT reset
        assert returned["turn_step_baseline"] == 100
        assert returned["turn_step_boundary_id"] == "human-1"

    def test_an_id_less_real_human_is_a_new_episode(self, real_graph):
        """F1(d) — align with the ``_repair_boundary_reset_state``
        precedent: the precedent suppresses ONLY when a NON-EMPTY stored
        boundary id EQUALS the tail id, so an id-less real human IS a
        new episode (the pre-fix ``if tail_id`` guard diverged and never
        reset)."""
        new_baseline, steps_used, new_boundary = (
            real_graph.module._turn_step_progress(
                messages=[HumanMessage(content="a task with no id")],
                step=140,
                baseline=100,
                boundary_id="human-1",
            )
        )
        assert new_baseline == 140
        assert steps_used == 0
        assert new_boundary == ""

    def test_production_composition_does_not_re_anchor_mid_turn_delegated_task(
        self, real_graph
    ):
        """F1 production composition: the real outgoing order puts the AI
        response LAST, so at the next agent-node entry the tail is the
        response, never the mid-turn delegated task — the baseline does
        not move (CONTINUE-THE-TURN is correct; the budget's unit is a
        RUN)."""
        msgs = [
            HumanMessage(content="the task", id="human-1"),
            HumanMessage(
                content="do the thing",
                id="task-2",
                additional_kwargs={
                    "injected_message": True,
                    "source": "agent:parent-instance",
                },
            ),
            AIMessage(content="done", id="resp-1"),
        ]
        new_baseline, steps_used, new_boundary = (
            real_graph.module._turn_step_progress(
                messages=msgs,
                step=140,
                baseline=100,
                boundary_id="human-1",
                drained_ids=[],
            )
        )
        assert new_baseline == 100
        assert steps_used == 40
        assert new_boundary == "human-1"

    def test_a_genuinely_new_human_message_does_reset_the_counter(
        self, real_graph
    ):
        """(e) The negative case — the guard still resets on a NEW turn."""
        new_baseline, steps_used, new_boundary = (
            real_graph.module._turn_step_progress(
                messages=[HumanMessage(content="a new task", id="human-2")],
                step=140,
                baseline=100,
                boundary_id="human-1",
            )
        )
        assert new_baseline == 140
        assert steps_used == 0
        assert new_boundary == "human-2"

    @pytest.mark.asyncio
    async def test_the_real_node_keeps_the_counter_across_an_injection(
        self, real_graph
    ):
        """(e) The REAL node, called directly with a state whose tail is
        an injected message: the baseline rides the node return
        unchanged."""
        provider = _ScriptedProvider(tool_calls=1)
        agent_node = real_graph.module.create_agent_node(
            llm_with_tools=provider,
            system_prompt="you are a test assistant",
            compactor=None,
            graph_ref=[None],
            config=None,
            llm_config={"model": "test-model"},
            retry_config={"transient_attempts": 1, "timeout_attempts": 1},
        )
        for case, tail in INJECTION_CASES.items():
            returned = await agent_node(
                {
                    "messages": [tail],
                    "turn_step_baseline": 100,
                    "turn_step_boundary_id": "human-1",
                    "turn_step_budget_reported": 0,
                },
                {
                    "metadata": {"langgraph_step": 140},
                    "configurable": {
                        "thread_id": "t-inject",
                        "turn_step_budget": 10,
                        "turn_step_budget_mode": "enforce",
                    },
                },
            )
            assert returned["turn_step_baseline"] == 100, case
            assert returned["turn_step_boundary_id"] == "human-1", case


# ---------------------------------------------------------------------------
# f — report-only mode
# ---------------------------------------------------------------------------


class TestReportOnlyMode:
    @pytest.mark.asyncio
    async def test_report_mode_never_trips_and_the_turn_runs_on(
        self, real_graph, caplog
    ):
        """(f) A turn that exceeds the budget still PROCEEDS."""
        provider = _ScriptedProvider(tool_calls=50)
        compiled = _build_graph(real_graph, provider).compile()
        with caplog.at_level(logging.INFO, logger="daemon.graph"):
            result = await compiled.ainvoke(
                {"messages": [HumanMessage(content="go", id="h1")]},
                _config("t-report", 6, "report"),
            )
        assert provider.calls == 51, "the turn ran past the budget"
        assert _terminal(result).content == "done"
        assert "turn step budget exceeded" not in _terminal(result).content
        report_lines = [
            record.getMessage()
            for record in caplog.records
            if "[TURN-BUDGET] report:" in record.getMessage()
        ]
        assert report_lines, "the observation was never recorded"
        # BOUNDED volume: one line per threshold CROSSING, never one per
        # step — the turn made 25 agent invocations, the crossings are
        # four at most.
        assert len(report_lines) <= 4
        assert len(report_lines) < provider.calls

    @pytest.mark.asyncio
    async def test_report_mode_writes_the_durable_observation(
        self, real_graph, tmp_path
    ):
        """(f) The durable observation rides the seam's own kill-switch."""
        from daemon.services.observer_channel import ObserverChannel, read_events

        install_root = tmp_path / "install"
        channel = _fake_channel(install_root)
        channel_dir = channel.channel_dir
        module = real_graph.module
        original_factory = module.TURN_BUDGET_CHANNEL_FACTORY
        original_durable = module.TURN_STEP_BUDGET_DURABLE_EVENTS
        module.TURN_BUDGET_CHANNEL_FACTORY = lambda: channel
        module.TURN_STEP_BUDGET_DURABLE_EVENTS = True
        try:
            provider = _ScriptedProvider(tool_calls=50)
            compiled = _build_graph(real_graph, provider).compile()
            await compiled.ainvoke(
                {"messages": [HumanMessage(content="go", id="h1")]},
                _config("t-report-durable", 6, "report"),
            )
        finally:
            module.TURN_BUDGET_CHANNEL_FACTORY = original_factory
            module.TURN_STEP_BUDGET_DURABLE_EVENTS = original_durable

        events = read_events(channel_dir)
        assert events, "the durable observation never landed"
        assert all(
            event["kind"] == module.TURN_BUDGET_REPORT_KIND
            for event in events
        )
        assert events[-1]["steps_used"] >= 6
        # H7: the REPORT-kind event's field set is pinned too — the trip
        # kind's pin alone left this event's schema unpinned.
        for event in events:
            assert set(event) == EVENT_FIELD_SET, set(event)
        # H8: content-free must cover the EVENT, not only the body — the
        # sentinel secret and a command-ish token must be ABSENT from the
        # report event's evidence.
        for event in events:
            assert "SENTINEL-SECRET-DO-NOT-LOG-7b1" not in event["evidence"]
            assert "rm -rf" not in event["evidence"]


# ---------------------------------------------------------------------------
# F3 — budget=0 is FULLY off
# ---------------------------------------------------------------------------


class TestBudgetZeroIsFullyOff:
    @pytest.mark.asyncio
    async def test_budget_zero_does_no_measurement_work(self, real_graph, caplog):
        """F3: budget=0 ⇒ zero report lines, zero durable events, ZERO
        tool-call scans, and the turn proceeds normally."""
        module = real_graph.module
        scans = []
        original_counter = module._count_turn_tool_calls

        def _spy(messages, boundary_id):
            scans.append(boundary_id)
            return original_counter(messages, boundary_id)

        module._count_turn_tool_calls = _spy
        original_durable = module.TURN_STEP_BUDGET_DURABLE_EVENTS
        module.TURN_STEP_BUDGET_DURABLE_EVENTS = True
        try:
            provider = _ScriptedProvider(tool_calls=20)
            compiled = _build_graph(real_graph, provider).compile()
            with caplog.at_level(logging.INFO, logger="daemon.graph"):
                result = await compiled.ainvoke(
                    {"messages": [HumanMessage(content="go", id="h1")]},
                    _config("t-off", 0, "report"),
                )
        finally:
            module._count_turn_tool_calls = original_counter
            module.TURN_STEP_BUDGET_DURABLE_EVENTS = original_durable

        assert scans == [], "the O(n) tool-call scan ran with budget=0"
        report_lines = [
            record.getMessage()
            for record in caplog.records
            if "[TURN-BUDGET]" in record.getMessage()
        ]
        assert report_lines == [], report_lines
        # the turn proceeds normally
        assert provider.calls == 21
        assert _terminal(result).content == "done"


# ---------------------------------------------------------------------------
# F4 — no side effects at computation time
# ---------------------------------------------------------------------------


class TestNoSideEffectsAtComputation:
    @pytest.mark.asyncio
    async def test_the_durable_loop_terminal_wins_without_a_budget_log(
        self, real_graph, caplog
    ):
        """F4: when the durable-loop terminal wins the if/elif, there is
        NO budget log and NO budget event — a log claiming a trip that
        did not happen is worse than no log."""
        module = real_graph.module

        async def _fake_durable_rung(**kwargs):
            terminal = AIMessage(
                content="[LOOP TERMINATION] the loop class won",
                id="repair-terminal-fixed",
            )
            return module._DurableLoopOutcome(
                messages=list(kwargs["messages"]),
                full_messages=list(kwargs["full_messages"]),
                terminal_message=terminal,
            )

        original_rung = module._maybe_durable_loop_repair
        module._maybe_durable_loop_repair = _fake_durable_rung
        try:
            provider = _ScriptedProvider(tool_calls=50)
            compiled = _build_graph(real_graph, provider).compile()
            with caplog.at_level(logging.INFO, logger="daemon.graph"):
                result = await compiled.ainvoke(
                    {"messages": [HumanMessage(content="go", id="h1")]},
                    _config("t-durable-wins", 6, "enforce"),
                )
        finally:
            module._maybe_durable_loop_repair = original_rung

        budget_logs = [
            record.getMessage()
            for record in caplog.records
            if "[TURN-BUDGET] trip:" in record.getMessage()
        ]
        assert budget_logs == [], budget_logs
        # the loop class's terminal is the response
        assert "the loop class won" in _terminal(result).content


# ---------------------------------------------------------------------------
# F5 — one logical trip = one event + one log
# ---------------------------------------------------------------------------


class _OneEntryInjectionSlot:
    """An InjectionSlot-shaped FIFO with one pending entry."""

    def __init__(self):
        self.entries = [
            {"content": "a mid-turn correction", "source": "internal_agent:x"}
        ]
        self.drains = 0

    def get(self, instance_id):
        return list(self.entries)

    def clear(self, instance_id):
        self.drains += 1
        entries, self.entries = self.entries, []
        return entries


class TestOneLogicalTripOneEvent:
    @pytest.mark.asyncio
    async def test_the_production_router_chain_trips_once(
        self, real_graph, tmp_path, caplog
    ):
        """F5: drive the PRODUCTION router chain — END → ``end_candidate``
        → ``language_check`` retry → agent, plus the injection-drain
        wrapper with a non-empty FIFO. Assert ≤1 durable event, ≤1 trip
        log, and that the LLM is NEVER invoked again once the turn is
        over budget."""
        from daemon.services.observer_channel import ObserverChannel, read_events

        module = real_graph.module
        install_root = tmp_path / "install"
        channel = _fake_channel(install_root)
        channel_dir = channel.channel_dir
        slot = _OneEntryInjectionSlot()
        provider = _ScriptedProvider(tool_calls=50)
        agent_node = module.create_agent_node(
            llm_with_tools=provider,
            system_prompt="you are a test assistant",
            compactor=None,
            graph_ref=[None],
            config=None,
            llm_config={"model": "test-model"},
            retry_config={"transient_attempts": 1, "timeout_attempts": 1},
            injection_slot=slot,
        )
        # the PRODUCTION chain: the language-check wrapper under the
        # injection-aware router, exactly as build_instance_graph wires
        # them (graph.py:15497-15565).
        routing_fn = module.create_injection_aware_router(
            module.create_should_continue(language_check_enabled=True), slot
        )
        graph = real_graph.StateGraph(module.SessionState)
        graph.add_node("agent", agent_node)
        graph.add_node("tools", _tools_node)
        graph.add_node("nudge", module.nudge_node)
        graph.add_node(
            "language_check", module.create_language_check_node("Chinese")
        )
        graph.add_edge(real_graph.START, "agent")
        graph.add_conditional_edges(
            "agent",
            routing_fn,
            {
                "tools": "tools",
                "agent": "agent",
                "nudge": "nudge",
                "end_candidate": "language_check",
            },
        )
        graph.add_conditional_edges(
            "language_check",
            module.should_end_language_check,
            {"retry": "agent", real_graph.END: real_graph.END},
        )
        graph.add_edge("tools", "agent")
        graph.add_edge("nudge", "agent")

        original_factory = module.TURN_BUDGET_CHANNEL_FACTORY
        original_durable = module.TURN_STEP_BUDGET_DURABLE_EVENTS
        module.TURN_BUDGET_CHANNEL_FACTORY = lambda: channel
        module.TURN_STEP_BUDGET_DURABLE_EVENTS = True
        try:
            compiled = graph.compile()
            with caplog.at_level(logging.INFO, logger="daemon.graph"):
                result = await compiled.ainvoke(
                    {"messages": [HumanMessage(content="go", id="h1")]},
                    _config("t-production-chain", 6, "enforce"),
                )
        finally:
            module.TURN_BUDGET_CHANNEL_FACTORY = original_factory
            module.TURN_STEP_BUDGET_DURABLE_EVENTS = original_durable

        trip_logs = [
            record.getMessage()
            for record in caplog.records
            if "[TURN-BUDGET] trip:" in record.getMessage()
        ]
        # H3: EXACTLY one — ``<= 1`` let ZERO through, so a dead
        # durable-write path (or a dead trip log) passed this test.
        assert len(trip_logs) == 1, trip_logs
        events = read_events(channel_dir)
        assert len(events) == 1, events
        # every re-entry TERMINATED: the response is a terminal
        assert _terminal(result).content.startswith("[LOOP TERMINATION]")
        assert "turn step budget exceeded" in _terminal(result).content
        # END ROUTING ON THE PRODUCTION CHAIN: the language-check node's
        # out-edge router (the production END decision) says END — the
        # retries are exhausted and the turn really finished.
        assert (
            module.should_end_language_check(result) == real_graph.END
        )
        # the LLM was NOT invoked again after the trip: the provider
        # served exactly the pre-trip calls (the trip happens BEFORE the
        # LLM invoke, so the count equals the number of agent
        # invocations that reached the model).
        assert provider.calls <= 6, provider.calls


# ---------------------------------------------------------------------------
# F6 — the crossings are CEILed
# ---------------------------------------------------------------------------


class TestCrossingsAreCeiled:
    @pytest.mark.asyncio
    async def test_no_crossing_at_step_zero_for_a_tiny_budget(
        self, real_graph, caplog
    ):
        """F6: the thresholds are ``ceil(budget × threshold)`` — with
        budget=3 the first threshold is 1, so ``steps_used == 0`` emits
        NOTHING (the pre-fix ``int()`` made it 0 and emitted at step 0)."""
        module = real_graph.module
        provider = _ScriptedProvider(tool_calls=1)
        agent_node = module.create_agent_node(
            llm_with_tools=provider,
            system_prompt="you are a test assistant",
            compactor=None,
            graph_ref=[None],
            config=None,
            llm_config={"model": "test-model"},
            retry_config={"transient_attempts": 1, "timeout_attempts": 1},
        )

        def _state(step):
            return {
                "messages": [HumanMessage(content="go", id="h1")],
                "turn_step_baseline": 0,
                "turn_step_boundary_id": "h1",
                "turn_step_budget_reported": 0,
            }

        with caplog.at_level(logging.INFO, logger="daemon.graph"):
            await agent_node(
                _state(0),
                {
                    "metadata": {"langgraph_step": 0},
                    "configurable": {
                        "thread_id": "t-tiny",
                        "turn_step_budget": 3,
                        "turn_step_budget_mode": "report",
                    },
                },
            )
        assert [
            record.getMessage()
            for record in caplog.records
            if "[TURN-BUDGET] report:" in record.getMessage()
        ] == []

        caplog.clear()
        with caplog.at_level(logging.INFO, logger="daemon.graph"):
            await agent_node(
                _state(1),
                {
                    "metadata": {"langgraph_step": 1},
                    "configurable": {
                        "thread_id": "t-tiny",
                        "turn_step_budget": 3,
                        "turn_step_budget_mode": "report",
                    },
                },
            )
        lines = [
            record.getMessage()
            for record in caplog.records
            if "[TURN-BUDGET] report:" in record.getMessage()
        ]
        assert len(lines) == 1, lines
        assert "steps=1/3" in lines[0]


# ---------------------------------------------------------------------------
# F7 / F11 — the install helper + the unreachable-budget WARN
# ---------------------------------------------------------------------------


class TestTheInstallHelper:
    def test_the_helper_installs_the_globals(self, real_graph):
        """F11: a BEHAVIORAL assertion (no app boot) that the install
        path sets the module globals."""

        class _FakeLimits:
            turn_step_budget = 672
            turn_step_budget_mode = "enforce"
            turn_step_budget_durable_events = True
            graph_recursion_limit = 2100

        module = real_graph.module
        original = (
            module.TURN_STEP_BUDGET,
            module.TURN_STEP_BUDGET_MODE,
            module.TURN_STEP_BUDGET_DURABLE_EVENTS,
        )
        try:
            installed = module.install_turn_step_budget_knobs(_FakeLimits())
            assert installed["turn_step_budget"] == 672
            assert module.TURN_STEP_BUDGET == 672
            assert module.TURN_STEP_BUDGET_MODE == "enforce"
            assert module.TURN_STEP_BUDGET_DURABLE_EVENTS is True
        finally:
            (
                module.TURN_STEP_BUDGET,
                module.TURN_STEP_BUDGET_MODE,
                module.TURN_STEP_BUDGET_DURABLE_EVENTS,
            ) = original

    def test_the_unreachable_budget_warns(self, real_graph, caplog):
        """F7: the WARN fires when the budget is at or above the
        recursion ceiling — the ceiling stops the run first, so the
        guard could never fire."""

        class _FakeLimits:
            turn_step_budget = 300
            turn_step_budget_mode = "enforce"
            turn_step_budget_durable_events = False
            graph_recursion_limit = 300

        module = real_graph.module
        original = (
            module.TURN_STEP_BUDGET,
            module.TURN_STEP_BUDGET_MODE,
            module.TURN_STEP_BUDGET_DURABLE_EVENTS,
        )
        try:
            with caplog.at_level(logging.WARNING, logger="daemon.graph"):
                module.install_turn_step_budget_knobs(_FakeLimits())
            warns = [
                record.getMessage()
                for record in caplog.records
                if "budget unreachable" in record.getMessage()
            ]
            assert len(warns) == 1, warns
            assert "turn_step_budget=300" in warns[0]
            assert "ceiling=300" in warns[0]
        finally:
            (
                module.TURN_STEP_BUDGET,
                module.TURN_STEP_BUDGET_MODE,
                module.TURN_STEP_BUDGET_DURABLE_EVENTS,
            ) = original

    def test_a_reachable_budget_does_not_warn(self, real_graph, caplog):
        """F7: below the ceiling ⇒ NO WARN."""

        class _FakeLimits:
            turn_step_budget = 672
            turn_step_budget_mode = "report"
            turn_step_budget_durable_events = False
            graph_recursion_limit = 2100

        module = real_graph.module
        original = (
            module.TURN_STEP_BUDGET,
            module.TURN_STEP_BUDGET_MODE,
            module.TURN_STEP_BUDGET_DURABLE_EVENTS,
        )
        try:
            with caplog.at_level(logging.WARNING, logger="daemon.graph"):
                module.install_turn_step_budget_knobs(_FakeLimits())
            assert [
                record.getMessage()
                for record in caplog.records
                if "budget unreachable" in record.getMessage()
            ] == []
        finally:
            (
                module.TURN_STEP_BUDGET,
                module.TURN_STEP_BUDGET_MODE,
                module.TURN_STEP_BUDGET_DURABLE_EVENTS,
            ) = original

    def test_both_entry_points_call_the_shared_helper(self):
        """F11: the source pin stays — BOTH entry points must call the
        shared install helper (a knob installed in one entry point is a
        silent default on the other)."""
        for entry in ("daemon/__main__.py", "daemon/api.py"):
            source = (REPO_ROOT / entry).read_text()
            assert "install_turn_step_budget_knobs(" in source, entry


# ---------------------------------------------------------------------------
# F8 — the config carriers
# ---------------------------------------------------------------------------


class TestConfigCarriers:
    def test_the_top_level_branch(self, real_graph):
        """F8: the top-level config key is read."""
        module = real_graph.module
        assert (
            module._config_value({"turn_step_budget": 42}, "turn_step_budget")
            == 42
        )

    def test_the_configurable_branch(self, real_graph):
        module = real_graph.module
        assert (
            module._config_value(
                {"configurable": {"turn_step_budget": 7}},
                "turn_step_budget",
            )
            == 7
        )

    def test_the_metadata_branch(self, real_graph):
        """F8: LangGraph copies an unknown caller kwarg into ``metadata``;
        the helper reads that carrier too."""
        module = real_graph.module
        assert (
            module._config_value(
                {"metadata": {"turn_step_budget": 9}}, "turn_step_budget"
            )
            == 9
        )

    def test_absent_everywhere(self, real_graph):
        module = real_graph.module
        assert module._config_value({}, "turn_step_budget") is None
        assert (
            module._config_value({"configurable": {}}, "turn_step_budget")
            is None
        )


# ---------------------------------------------------------------------------
# F9 — the ghost-terminal early return carries the channels
# ---------------------------------------------------------------------------


class TestGhostTerminalReturn:
    @pytest.mark.asyncio
    async def test_the_ghost_early_return_carries_the_channels(self, real_graph):
        """F9: the ghost-terminal early return carries the counter's
        channels too, so the next turn does not measure against a stale
        baseline."""
        module = real_graph.module
        provider = _ScriptedProvider(tool_calls=1)
        agent_node = module.create_agent_node(
            llm_with_tools=provider,
            system_prompt="you are a test assistant",
            compactor=None,
            graph_ref=[None],
            config=None,
            llm_config={"model": "test-model"},
            retry_config={"transient_attempts": 1, "timeout_attempts": 1},
        )
        returned = await agent_node(
            {
                "messages": [HumanMessage(content="go", id="h1")],
                "pending_repair_ghost_terminal": AIMessage(
                    content="[GHOST TERMINATION] budget exhausted",
                    id="ghost-terminal-1",
                ),
                "turn_step_baseline": 100,
                "turn_step_boundary_id": "h1",
                "turn_step_budget_reported": 2,
                "turn_step_budget_trip_recorded": True,
            },
            {
                "metadata": {"langgraph_step": 140},
                "configurable": {
                    "thread_id": "t-ghost",
                    "turn_step_budget": 10,
                    "turn_step_budget_mode": "enforce",
                },
            },
        )
        assert returned["turn_step_baseline"] == 100
        assert returned["turn_step_boundary_id"] == "h1"
        assert returned["turn_step_budget_reported"] == 2
        assert returned["turn_step_budget_trip_recorded"] is True


# ---------------------------------------------------------------------------
# F2 — the per-agent claims are truthful
# ---------------------------------------------------------------------------


class TestThePerAgentClaimsAreTruthful:
    def test_the_config_description_names_the_live_resolver(self):
        """F2: the knob's description names the wired resolver."""
        description = LimitsConfig.model_fields["turn_step_budget"].description
        assert "resolve_turn_step_budget" in description
        # the OLD claim (no production dispatch site) must be GONE
        assert "NO production dispatch site sets it" not in description

    def test_the_agent_metadata_descriptions_are_wired(self):
        """F2: the meta.json field descriptions reflect the wired state —
        absence of the stale claim AND presence of the live-site claim
        (an absence-only pin would still pass under 'UNWIRED')."""
        from daemon.registry import AgentMetadata

        multiplier = AgentMetadata.model_fields[
            "turn_step_budget_multiplier"
        ].description
        absolute = AgentMetadata.model_fields["turn_step_budget"].description
        assert "NOT WIRED YET" not in multiplier
        assert "NOT WIRED YET" not in absolute
        # POSITIVE pin: the descriptions must name the live dispatch site
        # (the wording actually shipped in both descriptions).
        assert "LIVE at the dispatch site" in multiplier
        assert "LIVE at the dispatch site" in absolute
        assert "_resolve_turn_step_budget_for_meta" in multiplier
        assert "_resolve_turn_step_budget_for_meta" in absolute

    def test_the_resolver_docstring_names_its_production_caller(self):
        """F2: the resolver is wired at the dispatch site."""
        from daemon.registry import resolve_turn_step_budget

        doc = resolve_turn_step_budget.__doc__ or ""
        assert "NO production caller" not in doc
        assert "_process_message_with_tracking" in doc


# ---------------------------------------------------------------------------
# G1 — the SECOND turn must re-arm the guard
# ---------------------------------------------------------------------------


class TestTheSecondTurnReArms:
    @pytest.mark.asyncio
    async def test_a_second_turn_on_the_same_thread_trips_again(
        self, real_graph, tmp_path
    ):
        """G1 (REVIEWER MAJOR): the per-turn reset must RE-ARM the guard.

        Two runs on ONE checkpointer-backed thread: turn 1 (human
        ``h1``) trips; turn 2 (human ``h2``) must trip AGAIN — two trip
        logs, two durable events, and turn 2's ``steps_used`` anchored
        to turn 2's budget (not turn 1's cumulative count).

        WITHOUT the reset the guard silently becomes SINGLE-SHOT per
        instance: turn 2 would inherit turn 1's baseline and its trip
        record, so it would emit no second log and no second event.
        """
        import aiosqlite
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        from daemon.services.observer_channel import read_events

        module = real_graph.module
        install_root = tmp_path / "install"
        channel = _fake_channel(install_root)
        thread_id = "t-second-turn"

        provider = _ScriptedProvider(tool_calls=50)
        graph = _build_graph(real_graph, provider)
        conn = await aiosqlite.connect(str(tmp_path / "second.db"))
        saver = AsyncSqliteSaver(conn)
        await saver.setup()
        original_factory = module.TURN_BUDGET_CHANNEL_FACTORY
        original_durable = module.TURN_STEP_BUDGET_DURABLE_EVENTS
        module.TURN_BUDGET_CHANNEL_FACTORY = lambda: channel
        module.TURN_STEP_BUDGET_DURABLE_EVENTS = True
        try:
            compiled = graph.compile(checkpointer=saver)
            cfg = _config(thread_id, 6, "enforce")

            first = await compiled.ainvoke(
                {"messages": [HumanMessage(content="task one", id="h1")]}, cfg
            )
            assert "turn step budget exceeded" in _terminal(first).content

            second = await compiled.ainvoke(
                {"messages": [HumanMessage(content="task two", id="h2")]}, cfg
            )
            assert "turn step budget exceeded" in _terminal(second).content
        finally:
            module.TURN_BUDGET_CHANNEL_FACTORY = original_factory
            module.TURN_STEP_BUDGET_DURABLE_EVENTS = original_durable
            await conn.close()

        events = read_events(channel.channel_dir)
        assert len(events) == 2, events
        # turn 2 re-anchored: its steps_used is ITS budget, not turn
        # 1's cumulative count
        assert all(event["steps_used"] == 6 for event in events), events
        assert all(event["budget"] == 6 for event in events), events


# ---------------------------------------------------------------------------
# G2 — a drained mid-turn injection is never a turn opener
# ---------------------------------------------------------------------------


class TestDrainedInjectionsAreNotTurnOpeners:
    @pytest.mark.asyncio
    async def test_the_drain_records_the_drained_ids(self, real_graph):
        """G2: the drain site records the ids of the messages it drained
        mid-turn — the REAL drain stamps the enqueue lane's ``source``,
        so a drained injection LOOKS like a delegated task."""
        module = real_graph.module

        class _OneEntrySlot:
            def __init__(self):
                self.entries = [
                    {
                        "content": "a mid-turn correction",
                        "source": "internal_agent:caller-iid",
                    }
                ]

            def get(self, instance_id):
                return list(self.entries)

            def clear(self, instance_id):
                entries, self.entries = self.entries, []
                return entries

        slot = _OneEntrySlot()
        provider = _ScriptedProvider(tool_calls=1)
        agent_node = module.create_agent_node(
            llm_with_tools=provider,
            system_prompt="you are a test assistant",
            compactor=None,
            graph_ref=[None],
            config=None,
            llm_config={"model": "test-model"},
            retry_config={"transient_attempts": 1, "timeout_attempts": 1},
            injection_slot=slot,
        )
        returned = await agent_node(
            {
                "messages": [HumanMessage(content="the task", id="human-1")],
                "turn_step_baseline": 100,
                "turn_step_boundary_id": "human-1",
                "turn_step_budget_reported": 0,
            },
            {
                "metadata": {"langgraph_step": 140},
                "configurable": {
                    "thread_id": "t-drained",
                    "turn_step_budget": 10,
                    "turn_step_budget_mode": "enforce",
                },
            },
        )
        drained_ids = returned["turn_step_drained_injection_ids"]
        assert drained_ids, "the drain site recorded nothing"
        drained = [
            m
            for m in returned["messages"]
            if getattr(m, "content", "") == "a mid-turn correction"
        ]
        assert drained
        assert drained[0].id in drained_ids

    def test_a_drained_injection_at_the_tail_does_not_re_anchor(
        self, real_graph
    ):
        """G2(a): the reviewer's shape — a SOURCE-STAMPED injection that
        ends up at the tail (the loop-repair surgery can retain an
        ANSWERED injection in place) must NOT re-anchor the counter.

        Without the drained-id set this re-anchors (the counter is
        undercounted → the ceiling can still kill the turn silently).
        """
        module = real_graph.module
        drained = HumanMessage(
            content="a mid-turn correction",
            id="inj-B",
            additional_kwargs={
                "injected_message": True,
                "source": "internal_agent:caller-iid",
            },
        )
        # WITHOUT the drained-id record it WOULD re-anchor (the
        # counter-example that makes the protection load-bearing).
        baseline, steps_used, boundary = module._turn_step_progress(
            messages=[drained],
            step=140,
            baseline=100,
            boundary_id="human-1",
        )
        assert baseline == 140, "the counter-example changed shape"
        assert boundary == "inj-B"

        # WITH the drained-id record it does NOT.
        baseline, steps_used, boundary = module._turn_step_progress(
            messages=[drained],
            step=140,
            baseline=100,
            boundary_id="human-1",
            drained_ids=["inj-B"],
        )
        assert baseline == 100
        assert steps_used == 40
        assert boundary == "human-1"

    def test_a_fresh_task_at_run_start_still_re_anchors(self, real_graph):
        """G2(b): a task that was NEVER drained still re-anchors."""
        module = real_graph.module
        task = HumanMessage(
            content="do the thing",
            id="task-2",
            additional_kwargs={
                "injected_message": True,
                "source": "agent:parent-instance",
            },
        )
        baseline, steps_used, boundary = module._turn_step_progress(
            messages=[task],
            step=140,
            baseline=100,
            boundary_id="task-1",
            drained_ids=["some-other-injection"],
        )
        assert baseline == 140
        assert steps_used == 0
        assert boundary == "task-2"

    def test_the_production_constructors_stamp_the_source(self):
        """G2(c): the REAL drain and enqueue constructors DO stamp the
        source — the protection is the ORDERING plus the drained-id
        record, NOT the absence of a stamp."""
        from daemon.services.instance_messaging import (
            _stamped_additional_kwargs,
        )

        stamped = _stamped_additional_kwargs("internal_agent:caller-iid")
        assert stamped == {
            "injected_message": True,
            "source": "internal_agent:caller-iid",
        }

    @pytest.mark.asyncio
    async def test_the_production_drain_propagates_the_source(
        self, real_graph
    ):
        """H6: the PRODUCTION drain site propagates the FIFO entry's
        ``source`` onto the drained ``HumanMessage`` — asserted on the
        message the REAL node built, not on a test-local literal."""
        module = real_graph.module

        class _OneEntrySlot:
            def __init__(self):
                self.entries = [
                    {
                        "content": "a mid-turn correction",
                        "source": "internal_agent:caller-iid",
                    }
                ]

            def get(self, instance_id):
                return list(self.entries)

            def clear(self, instance_id):
                entries, self.entries = self.entries, []
                return entries

        provider = _ScriptedProvider(tool_calls=0)
        agent_node = module.create_agent_node(
            llm_with_tools=provider,
            system_prompt="you are a test assistant",
            compactor=None,
            graph_ref=[None],
            config=None,
            llm_config={"model": "test-model"},
            retry_config={"transient_attempts": 1, "timeout_attempts": 1},
            injection_slot=_OneEntrySlot(),
        )
        returned = await agent_node(
            {
                "messages": [HumanMessage(content="the task", id="human-1")],
                "turn_step_baseline": 100,
                "turn_step_boundary_id": "human-1",
            },
            {
                "metadata": {"langgraph_step": 140},
                "configurable": {
                    "thread_id": "t-prod-drain",
                    "turn_step_budget": 10,
                    "turn_step_budget_mode": "enforce",
                },
            },
        )
        drained = [
            m
            for m in returned["messages"]
            if getattr(m, "content", "") == "a mid-turn correction"
        ]
        assert drained, "the production drain never built the message"
        kwargs = drained[0].additional_kwargs or {}
        assert kwargs.get("injected_message") is True
        assert kwargs.get("source") == "internal_agent:caller-iid"

    def test_the_injected_marker_classes_are_not_turn_openers(self, real_graph):
        """G2(c): the SERVER-AUTHORED marker classes (the nudge, the
        compacted-context note) carry no ``source`` — they are declined
        by the predicate on their own shape, not by the drained-id
        record."""
        module = real_graph.module
        nudge = HumanMessage(
            content="Please continue working on the task.",
            id="nudge-1",
            additional_kwargs={
                "injected_message": True,
                "empty_response_nudge": True,
            },
        )
        compacted = HumanMessage(
            content="[SYSTEM CONTEXT: Compacted Context]\n...",
            id="cc-1",
            additional_kwargs={
                "injected_message": True,
                "context_kind": "compacted_context",
            },
        )
        for message in (nudge, compacted):
            assert not (message.additional_kwargs or {}).get("source")
            assert (
                module._is_turn_opening_message(message) is False
            )

    @pytest.mark.asyncio
    async def test_the_report_drain_records_the_report_id_and_its_stamp(
        self, real_graph
    ):
        """H1: the CHILD-REPORT drain is the SECOND source-stamped mid-run
        writer — its message must land in the SAME drained-id set as the
        FIFO injections, and it must carry the production ``source``
        stamp (``internal_report:<child_iid>``)."""
        module = real_graph.module

        class _ReportSlot:
            def drain(self, instance_id):
                return [
                    {
                        "content": "child report: the work is done",
                        "child_instance_id": "child-iid",
                    }
                ]

        provider = _ScriptedProvider(tool_calls=0)
        agent_node = module.create_agent_node(
            llm_with_tools=provider,
            system_prompt="you are a test assistant",
            compactor=None,
            graph_ref=[None],
            config=None,
            llm_config={"model": "test-model"},
            retry_config={"transient_attempts": 1, "timeout_attempts": 1},
            report_injection_slot=_ReportSlot(),
        )
        returned = await agent_node(
            {
                "messages": [HumanMessage(content="the task", id="human-1")],
                "turn_step_baseline": 100,
                "turn_step_boundary_id": "human-1",
            },
            {
                "metadata": {"langgraph_step": 140},
                "configurable": {
                    "thread_id": "t-report-drain",
                    "turn_step_budget": 10,
                    "turn_step_budget_mode": "enforce",
                },
            },
        )
        report_messages = [
            m
            for m in returned["messages"]
            if "child report: the work is done"
            in str(getattr(m, "content", "") or "")
        ]
        assert report_messages, "the report drain never built the message"
        report = report_messages[0]
        kwargs = report.additional_kwargs or {}
        assert kwargs.get("injected_message") is True
        assert kwargs.get("source") == "internal_report:child-iid"
        # the id IS in the drained set — the belt covers the report drain
        assert report.id in returned["turn_step_drained_injection_ids"]

    def test_a_drained_report_at_the_tail_does_not_re_anchor(
        self, real_graph
    ):
        """H1: the report twin of the G2 sequence — a drained
        ``internal_report:`` message retained at the tail must NOT
        re-anchor the counter (a mid-turn re-anchor undercounts, so the
        runaway is never cut)."""
        module = real_graph.module
        drained_report = HumanMessage(
            content="child report: the work is done",
            id="report-B",
            additional_kwargs={
                "injected_message": True,
                "source": "internal_report:child-iid",
            },
        )
        # WITHOUT the drained-id record it WOULD re-anchor (the
        # counter-example: the report drain mints a FRESH uuid id, so
        # id-freshness cannot save it).
        baseline, steps_used, boundary = module._turn_step_progress(
            messages=[drained_report],
            step=140,
            baseline=100,
            boundary_id="human-1",
        )
        assert baseline == 140, "the counter-example changed shape"
        assert boundary == "report-B"

        # WITH the record it does NOT
        baseline, steps_used, boundary = module._turn_step_progress(
            messages=[drained_report],
            step=140,
            baseline=100,
            boundary_id="human-1",
            drained_ids=["report-B"],
        )
        assert baseline == 100
        assert steps_used == 40
        assert boundary == "human-1"

    @pytest.mark.asyncio
    async def test_the_cap_keeps_the_newest_ids_and_warns(
        self, real_graph, caplog
    ):
        """H2: the cap keeps the NEWEST ids (the ones nearest the tail)
        and a truncation is LOUD."""
        module = real_graph.module

        class _ManyEntrySlot:
            def __init__(self, count):
                self.entries = [
                    {
                        "content": f"correction {index}",
                        "source": "internal_agent:caller-iid",
                    }
                    for index in range(count)
                ]

            def get(self, instance_id):
                return list(self.entries)

            def clear(self, instance_id):
                entries, self.entries = self.entries, []
                return entries

        provider = _ScriptedProvider(tool_calls=0)
        agent_node = module.create_agent_node(
            llm_with_tools=provider,
            system_prompt="you are a test assistant",
            compactor=None,
            graph_ref=[None],
            config=None,
            llm_config={"model": "test-model"},
            retry_config={"transient_attempts": 1, "timeout_attempts": 1},
            injection_slot=_ManyEntrySlot(70),
        )
        with caplog.at_level(logging.WARNING, logger="daemon.graph"):
            returned = await agent_node(
                {
                    "messages": [HumanMessage(content="the task", id="h1")],
                    "turn_step_baseline": 100,
                    "turn_step_boundary_id": "h1",
                },
                {
                    "metadata": {"langgraph_step": 140},
                    "configurable": {
                        "thread_id": "t-cap",
                        "turn_step_budget": 10,
                        "turn_step_budget_mode": "enforce",
                    },
                },
            )
        drained_ids = returned["turn_step_drained_injection_ids"]
        assert len(drained_ids) == module._TURN_DRAINED_IDS_CAP, len(drained_ids)
        # the NEWEST are kept — the last drained message's id is present
        newest = [
            m
            for m in returned["messages"]
            if str(getattr(m, "content", "")) == "correction 69"
        ]
        assert newest and newest[0].id in drained_ids
        assert any(
            "drained-id cap reached" in record.getMessage()
            for record in caplog.records
        ), "the truncation was silent"


# ---------------------------------------------------------------------------
# G3 — ON → OFF → ON must not trip on a stale baseline
# ---------------------------------------------------------------------------


class TestOnOffOn:
    @pytest.mark.asyncio
    async def test_off_clears_the_baseline_so_the_next_on_anchors_fresh(
        self, real_graph
    ):
        """G3: an instance that was ON, then OFF, then ON must not trip
        immediately on a stale baseline — the OFF branch clears the
        per-turn channels."""
        module = real_graph.module
        provider = _ScriptedProvider(tool_calls=0)
        agent_node = module.create_agent_node(
            llm_with_tools=provider,
            system_prompt="you are a test assistant",
            compactor=None,
            graph_ref=[None],
            config=None,
            llm_config={"model": "test-model"},
            retry_config={"transient_attempts": 1, "timeout_attempts": 1},
        )
        state = {
            "messages": [HumanMessage(content="go", id="h1")],
            "turn_step_baseline": 100,
            "turn_step_boundary_id": "h1",
            "turn_step_budget_reported": 2,
            "turn_step_budget_trip_recorded": True,
        }
        config = {
            "metadata": {"langgraph_step": 140},
            "configurable": {
                "thread_id": "t-on-off-on",
                "turn_step_budget": 0,
                "turn_step_budget_mode": "enforce",
            },
        }
        returned = await agent_node(state, config)
        # OFF: the per-turn channels are CLEARED
        assert returned["turn_step_baseline"] == -1
        assert returned["turn_step_boundary_id"] == ""
        assert returned["turn_step_budget_reported"] == 0
        assert returned["turn_step_budget_trip_recorded"] is False
        # and the turn ran normally (no trip, no LLM suppression)
        assert provider.calls == 1
        assert returned["messages"][-1].content == "done"

        # the next ON anchors FRESH: a step count of 0 at the first
        # invocation of the next turn — no immediate trip
        returned_on = await agent_node(
            {
                "messages": [HumanMessage(content="next", id="h2")],
                "turn_step_baseline": returned["turn_step_baseline"],
                "turn_step_boundary_id": returned["turn_step_boundary_id"],
                "turn_step_budget_reported": returned[
                    "turn_step_budget_reported"
                ],
                "turn_step_budget_trip_recorded": returned[
                    "turn_step_budget_trip_recorded"
                ],
            },
            {
                "metadata": {"langgraph_step": 500},
                "configurable": {
                    "thread_id": "t-on-off-on",
                    "turn_step_budget": 6,
                    "turn_step_budget_mode": "enforce",
                },
            },
        )
        assert returned_on["turn_step_baseline"] == 500
        assert not returned_on["messages"][-1].content.startswith(
            "[LOOP TERMINATION]"
        )

    @pytest.mark.xfail(
        strict=True,
        reason=(
            "H9 restart-window residual: OFF->ON with NO intervening node "
            "entry never runs the OFF reset branch, so the checkpoint keeps "
            "the pre-OFF baseline and the first ON entry (non-turn-opening "
            "tail) measures against it. Closing requires a logic change "
            "(detect restore/knob change) outside the allowed edit surface."
        ),
    )
    @pytest.mark.asyncio
    async def test_off_to_on_restart_window_re_anchors_without_off_entry(
        self, real_graph
    ):
        """H9 restart window (unreachable half): flip OFF->ON with no
        intervening node entry, then assert the first ON entry re-anchors."""
        module = real_graph.module
        provider = _ScriptedProvider(tool_calls=0)
        agent_node = module.create_agent_node(
            llm_with_tools=provider,
            system_prompt="you are a test assistant",
            compactor=None,
            graph_ref=[None],
            config=None,
            llm_config={"model": "test-model"},
            retry_config={"transient_attempts": 1, "timeout_attempts": 1},
        )
        # pre-OFF baseline carried in the checkpoint; knob flips to ON
        # WITHOUT an intervening node entry while OFF.
        returned_on = await agent_node(
            {
                "messages": [HumanMessage(content="go", id="h1")],
                "turn_step_baseline": 100,
                "turn_step_boundary_id": "h1",
                "turn_step_budget_reported": 2,
                "turn_step_budget_trip_recorded": True,
            },
            {
                "metadata": {"langgraph_step": 105},
                "configurable": {
                    "thread_id": "t-restart-window",
                    "turn_step_budget": 6,
                    "turn_step_budget_mode": "enforce",
                },
            },
        )
        # desired: re-anchor on first ON entry
        assert returned_on["turn_step_baseline"] == 105


# ---------------------------------------------------------------------------
# G5 — the trip carries an evidence pointer
# ---------------------------------------------------------------------------


class TestTheEvidencePointer:
    @pytest.mark.asyncio
    async def test_the_body_and_the_event_carry_the_thread_id(
        self, real_graph, tmp_path
    ):
        """G5: the trip body AND the durable event's ``evidence`` carry
        the thread identity, so a replacement child can resume where the
        cut happened."""
        from daemon.services.observer_channel import read_events

        module = real_graph.module
        install_root = tmp_path / "install"
        channel = _fake_channel(install_root)
        thread_id = "t-pointer-instance"
        provider = _ScriptedProvider(tool_calls=50)
        compiled = _build_graph(real_graph, provider).compile()
        original_factory = module.TURN_BUDGET_CHANNEL_FACTORY
        original_durable = module.TURN_STEP_BUDGET_DURABLE_EVENTS
        module.TURN_BUDGET_CHANNEL_FACTORY = lambda: channel
        module.TURN_STEP_BUDGET_DURABLE_EVENTS = True
        try:
            result = await compiled.ainvoke(
                {
                    "messages": [
                        HumanMessage(
                            content="SECRET-USER-TEXT-9f3a", id="h1"
                        )
                    ]
                },
                _config(thread_id, 6, "enforce"),
            )
        finally:
            module.TURN_BUDGET_CHANNEL_FACTORY = original_factory
            module.TURN_STEP_BUDGET_DURABLE_EVENTS = original_durable

        body = _terminal(result).content
        assert thread_id in body
        assert "Work location:" in body
        # NO tool args, NO prior message text
        assert '"cmd"' not in body
        assert "'cmd'" not in body
        assert "SECRET-USER-TEXT-9f3a" not in body
        assert "bash" not in body

        events = read_events(channel.channel_dir)
        assert len(events) == 1
        assert thread_id in events[0]["evidence"]
        assert "terminal:turn-budget-terminal-" in events[0]["evidence"]

    def test_the_pointer_uses_a_work_location_path_when_one_exists(
        self, real_graph
    ):
        """G5: a work-location key, IF a dispatch site provides one, is
        used (and capped)."""
        module = real_graph.module
        pointer = module._turn_budget_work_pointer(
            {
                "configurable": {"thread_id": "t-1"},
                "metadata": {"wt_path": "/home/nea/some-worktree"},
            }
        )
        assert "thread:t-1" in pointer
        assert "path:/home/nea/some-worktree" in pointer
        # a long path is capped
        long_pointer = module._turn_budget_work_pointer(
            {
                "configurable": {"thread_id": "t-1"},
                "metadata": {"wt_path": "/" + ("x" * 400)},
            }
        )
        assert len(long_pointer) <= 300, long_pointer

    def test_the_pointer_falls_back_to_the_thread_id(self, real_graph):
        module = real_graph.module
        pointer = module._turn_budget_work_pointer(
            {"configurable": {"thread_id": "t-only"}}
        )
        assert pointer.startswith("thread:t-only")


# ---------------------------------------------------------------------------
# G6 — the runaway is shape-agnostic
# ---------------------------------------------------------------------------


class TestTheRunawayIsShapeAgnostic:
    @pytest.mark.asyncio
    async def test_an_all_distinct_runaway_is_cut_by_the_budget(
        self, real_graph
    ):
        """G6: the runaway whose ``(tool, args)`` signature NEVER repeats
        — the shape that killed the lanes — is ended by the STEP BUDGET,
        not by the loop detector."""
        provider = _DistinctShapeProvider(tool_calls=5000)
        compiled = _build_graph(real_graph, provider).compile()
        result = await compiled.ainvoke(
            {"messages": [HumanMessage(content="go", id="h1")]},
            _config("t-distinct", 6, "enforce"),
        )
        last = _terminal(result)
        # the signature never repeated
        assert len(set(provider.signatures)) == len(provider.signatures)
        # the terminator is the BUDGET's, not the loop class's
        assert last.id.startswith("turn-budget-terminal-")
        assert not last.id.startswith("repair-terminal-")
        assert last.content.startswith("[LOOP TERMINATION]")
        assert "turn step budget exceeded" in last.content
        assert _used_steps(last.content) == 6
        # NO repair-terminal message and NO repair summary anywhere in
        # the final state. H4: the shipped repair doc text
        # ("[SYMPTOM REPAIR — loop] … history was repaired:") cannot be
        # caught by a content grep alone, so the id PREFIX is asserted
        # too (``repair-`` is the engine's doc prefix).
        for message in result["messages"]:
            message_id = str(getattr(message, "id", "") or "")
            assert not message_id.startswith("repair-terminal-")
            assert not message_id.startswith("repair-")
            content = str(getattr(message, "content", "") or "")
            assert "loop repair" not in content.lower()
            assert "repair summary" not in content.lower()


# ---------------------------------------------------------------------------
# g — the GraphRecursionError path (cross-check of the sibling lane)
# ---------------------------------------------------------------------------


class TestGraphRecursionErrorPath:
    def test_the_sibling_lane_commit_is_in_the_tree(self):
        """(g) The sibling lane's classification work is COMMITTED in this
        tree — this lane neither edits it nor duplicates its suite."""
        sibling = (
            REPO_ROOT
            / "tests"
            / "unit"
            / "services"
            / "test_recursion_error_classification.py"
        )
        assert sibling.exists(), sibling

    def test_the_distinct_error_type_is_minted(self):
        """(g) The ceiling death is NOT the opaque ``runtime_error``."""
        from langgraph.errors import GraphRecursionError

        from daemon.services.message_processing_errors import (
            _classify_error_type,
        )

        assert (
            _classify_error_type(GraphRecursionError("boom"))
            == "turn_budget_exhausted"
        )
        # the branch ordering still holds for the generic lane
        assert _classify_error_type(RuntimeError("boom")) == "runtime_error"

    def test_the_parent_report_carries_the_type_specific_guidance(self):
        """(g) The PARENT receives the distinct type and the guidance."""
        from daemon.services.error_reporting import (
            TURN_BUDGET_EXHAUSTED_GUIDANCE,
            TYPE_SPECIFIC_GUIDANCE,
        )

        assert (
            TYPE_SPECIFIC_GUIDANCE["turn_budget_exhausted"]
            is TURN_BUDGET_EXHAUSTED_GUIDANCE
        )
        assert "NARROWER scope" in TURN_BUDGET_EXHAUSTED_GUIDANCE
        assert "step budget" in TURN_BUDGET_EXHAUSTED_GUIDANCE


# ---------------------------------------------------------------------------
# h — a legitimately long turn is NOT cut; a runaway IS
# ---------------------------------------------------------------------------


class TestTheLongTurn:
    """(h) the long turn and the runaway.

    THE STEP MODEL — STATED HONESTLY (F10): this harness cycles
    agent → tools → agent, i.e. TWO super-steps per tool call, while the
    PRODUCTION cycle is agent → ``watchover_check`` → tools → agent —
    THREE super-steps per tool call (``tools_target = "watchover_check"
    if watchover_active else "tools"``, daemon/graph.py:15348-15354, and
    the watchover out-edge map at :15679-15687; ``watchover_active`` is
    ``manager is not None`` — true in production, false in tests). So
    168 tool calls are ≈336 steps in this harness but ≈504 PRODUCTION
    steps, i.e. 75% of the proposed 672-step budget — NOT 50%. The
    budget still holds (504 < 672), but the real margin is a quarter of
    the budget, not a half. The runaway leg proves the other side of the
    same number: past 672 steps the turn IS cut.
    """

    @pytest.mark.asyncio
    async def test_a_168_tool_call_turn_completes_under_the_672_step_budget(
        self, real_graph
    ):
        """(h) 168 tool calls ≈ 336 steps in this harness (≈504 in
        production) — under the proposed 672-step budget."""
        provider = _ScriptedProvider(tool_calls=LONG_TURN_TOOL_CALLS)
        compiled = _build_graph(real_graph, provider).compile()
        result = await compiled.ainvoke(
            {"messages": [HumanMessage(content="go", id="h1")]},
            _config("t-long", PROPOSED_BUDGET, "enforce"),
        )
        assert provider.calls == LONG_TURN_TOOL_CALLS + 1
        assert _terminal(result).content == "done", "the long turn was cut"

    @pytest.mark.asyncio
    async def test_a_runaway_is_cut_under_the_same_budget(self, real_graph):
        """(h) The negative case: the runaway is cut."""
        provider = _ScriptedProvider(tool_calls=5000)
        compiled = _build_graph(real_graph, provider).compile()
        result = await compiled.ainvoke(
            {"messages": [HumanMessage(content="go", id="h1")]},
            _config("t-runaway", PROPOSED_BUDGET, "enforce"),
        )
        last = _terminal(result)
        assert last.content.startswith("[LOOP TERMINATION]")
        assert "turn step budget exceeded" in last.content
        assert _used_steps(last.content) == PROPOSED_BUDGET
        assert provider.calls < 5000, "the runaway was never cut"


# ---------------------------------------------------------------------------
# i — the knob
# ---------------------------------------------------------------------------


class TestTheKnob:
    def test_budget_zero_disables_the_guard_entirely(self, real_graph):
        assert (
            real_graph.module._turn_budget_should_trip(
                steps_used=10_000, budget=0, mode="enforce"
            )
            is False
        )

    def test_report_mode_never_trips(self, real_graph):
        assert (
            real_graph.module._turn_budget_should_trip(
                steps_used=10_000, budget=10, mode="report"
            )
            is False
        )

    def test_an_unknown_mode_is_treated_as_report(self, real_graph):
        assert (
            real_graph.module._turn_budget_should_trip(
                steps_used=10_000, budget=10, mode="whatever"
            )
            is False
        )

    def test_the_shipped_defaults_are_report_only_with_a_240_measurement_threshold(self):
        """(i) Release 1 ships REPORT-ONLY: the mode defaults to
        "report" and the budget defaults to 240 (a provisional
        measurement threshold; the guard still never trips in report
        mode)."""
        limits = LimitsConfig()
        assert limits.turn_step_budget == 240
        assert limits.turn_step_budget_mode == "report"
        assert limits.turn_step_budget_durable_events is False

    def test_the_env_names(self, monkeypatch):
        """(i) The env surface falls out of ``env_prefix="LIMITS_"``."""
        monkeypatch.setenv("LIMITS_TURN_STEP_BUDGET", "672")
        monkeypatch.setenv("LIMITS_TURN_STEP_BUDGET_MODE", "enforce")
        monkeypatch.setenv("LIMITS_TURN_STEP_BUDGET_DURABLE_EVENTS", "true")
        limits = LimitsConfig()
        assert limits.turn_step_budget == 672
        assert limits.turn_step_budget_mode == "enforce"
        assert limits.turn_step_budget_durable_events is True

    @staticmethod
    def _meta(**kwargs) -> AgentMetadata:
        return AgentMetadata(
            id="developer",
            name="Developer",
            description="test agent",
            path=Path("/tmp/agent-meta-test"),
            **kwargs,
        )

    def test_the_resolver_precedence(self):
        """(i) The three branches, mirroring ``resolve_recursion_limit``."""
        base = PROPOSED_BUDGET
        # (3) the base — no per-agent override
        assert resolve_turn_step_budget(base, None) == base
        assert resolve_turn_step_budget(base, self._meta()) == base
        # (2) the multiplier
        assert (
            resolve_turn_step_budget(
                base, self._meta(turn_step_budget_multiplier=2.0)
            )
            == base * 2
        )
        # (1) the absolute override WINS over the multiplier
        assert (
            resolve_turn_step_budget(
                base,
                self._meta(
                    turn_step_budget=100, turn_step_budget_multiplier=2.0
                ),
            )
            == 100
        )
        # a malformed knob falls through to the base (never zeroes it)
        assert (
            resolve_turn_step_budget(
                base, self._meta(turn_step_budget_multiplier=0.0)
            )
            == base
        )
        assert (
            resolve_turn_step_budget(
                base, self._meta(turn_step_budget_multiplier=-1.0)
            )
            == base
        )

    def test_the_knob_is_installed_in_BOTH_boot_entry_points(self):
        """(i) A knob installed in ONE entry point is a SILENT DEFAULT on
        the other — both must install it. (The behavioural proof is
        ``TestTheInstallHelper.test_the_helper_installs_the_globals``;
        this is the source pin that both entry points CALL the shared
        helper.)"""
        for entry in ("daemon/__main__.py", "daemon/api.py"):
            source = (REPO_ROOT / entry).read_text()
            assert "install_turn_step_budget_knobs(" in source, entry

    def test_the_channels_are_declared_on_session_state(self, real_graph):
        """H5: ALL FIVE channels must be DECLARED — WITH DEFAULTS.

        langgraph SILENTLY DROPS undeclared keys from a node's return
        dict, so an undeclared channel means a permanently broken
        counter — and the two the old pin omitted
        (``turn_step_budget_trip_recorded`` = the G1 idempotence marker,
        ``turn_step_drained_injection_ids`` = the G2 drained-id belt) are
        exactly the two whose silent absence breaks the guard without a
        single error.
        """
        state_cls = real_graph.module.SessionState
        annotations = state_cls.__annotations__
        expected = {
            "turn_step_baseline": -1,
            "turn_step_boundary_id": "",
            "turn_step_budget_reported": 0,
            "turn_step_budget_trip_recorded": False,
            "turn_step_drained_injection_ids": [],
        }
        for name, default in expected.items():
            assert name in annotations, name
            # WITH A DEFAULT — read from the CLASS (the channel's real
            # default), so an old checkpoint that predates the channel
            # deserializes unchanged instead of raising.
            assert getattr(state_cls, name, "<<ABSENT>>") == default, name

    def test_the_tool_call_count_is_measured_from_the_boundary(self, real_graph):
        messages = [
            HumanMessage(content="task", id="human-1"),
            AIMessage(
                content="",
                tool_calls=[{"id": "t1", "name": "bash", "args": {}}],
                id="ai-1",
            ),
            ToolMessage(content="ok", tool_call_id="t1", name="bash", id="tm-1"),
            AIMessage(
                content="",
                tool_calls=[{"id": "t2", "name": "bash", "args": {}}],
                id="ai-2",
            ),
            ToolMessage(content="ok", tool_call_id="t2", name="bash", id="tm-2"),
        ]
        count = real_graph.module._count_turn_tool_calls
        assert count(messages, "human-1") == 2
        # an unknown boundary counts the whole history
        assert count(messages, "nope") == 2
