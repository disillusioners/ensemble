"""P2 integration suite — the graph-level re-id persistence hops and the
W2 no-healable predicate.

Lane: ``feature/tool-pairing-empty-id`` (P2's mutation rows M12A, M12B,
M16, M16b, M17, M24, M25, M31, M46 + the T2.15 persistence convergence
matrix — ``test-plan.md`` §2 and ``phase2-plan.md`` T2.14/T2.15).

This file is NEW on purpose: ``test_tool_pairing_original_symptom.py`` is
a T-16 CORPUS file and stays byte-identical; M35
(``test_reid_branch_tool_message_persists_via_c2_upsert``) is P4's and
lives in ``tests/integration/test_tool_pairing_reid_persistence.py`` — it
is deliberately NOT created here.

WHAT IS UNDER TEST
------------------
The agent-node plumbing that makes a heal STICK (the C2 return):

  * **T2.1/F9** — the re-id accumulators
    (``pairing_rewritten_aimessages`` / ``pairing_reid_branch_tms``)
    declared beside ``pairing_synthesized_msgs``;
  * **T2.6/T2.7/T2.8** — the three heal arms (W1 ``:10792-10800``, W2
    primary ``:10838-10844``, W2 post-compaction ``:11293-11301``) thread
    ``rewritten_messages`` AND the sibling (i)-branch TM field
    (``reid_branch_tool_messages``, D44); no-op when empty;
  * **T2.9/D6** — the W2 no-healable predicate (``:10845-10860``) also
    requires an empty ``rewritten_messages`` AND an empty ``moved_ids``
    entry — a re-id-ONLY heal and a move-only heal are both real heals;
  * **T2.10/T2.11/T2.12** — the three assembly arms: arm (a) places the
    re-id lists AFTER ``_repair_channel`` with the LEADER AMENDMENT A1
    (D46) SPLIT predicate (AIMessage list by message ``.id`` ∈ the
    surviving-message-id set; (i)-branch TM list by ``tool_call_id`` ∈
    the surviving declared ids); arm (b) joins both lists; arm (c)'s
    guard admits a re-id-ONLY return;
  * **T2.15** — the persistence convergence matrix: the three compaction
    cases ((a) .id preserved ⇒ in-place replace, position preserved,
    the next heal is empty; (b) phantom summarized away ⇒ the C2 upsert
    APPENDS the healed original at the channel tail — explicitly
    permitted, the wire stays clean; (c) compaction-introduced falsy
    entry ⇒ the next dispatch converges, relying on the W2-compact
    arm's hop — the log-only pre-heal has NO hop, U9) and the
    mid-history steady state (``test_reid_persisted_exactly_once``).

TEST TECHNIQUE
--------------
The node is driven directly (the ``test_w2_wiring.py`` harness pattern):
a scripted fake LLM, ``create_agent_node(...)``, ``await node({"messages":
state})``. The C2 return is ``result["messages"]``. The CHANNEL between
dispatches is simulated with ``langgraph.graph.message.add_messages`` —
the same reducer the checkpoint uses — so "persisted" means "merged
through add_messages". Two documented fakes:

  * ``_ScriptedLLM`` — consumes a script of outcomes (exceptions /
    responses) per invoke;
  * ``_PayloadMutatingLLM`` — a scripted fake whose invoke ALSO appends
    messages to the payload it receives before raising. This simulates a
    falsy entry that is ALIVE at W2-heal time — the only way a re-id-ONLY
    W2 report arises in a single node run, because the in-frame W1 heal
    (and the post-compaction pre-heal) re-ids falsy entries in place
    BEFORE the invoke. The mutation is stated in each test that uses it.

MUTATION NOTE (for P4): each test's docstring names the guard it pins
and what its mutation row must produce.
"""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
    ToolMessage,
)
from daemon.tool_pairing_history import (
    TOOL_PAIRING_REID_MARKER,
    _synthetic_tc_id,
    has_pairing_violations,
)


# ---------------------------------------------------------------------------
# The REAL langgraph reducer (conftest mocks langgraph at collection)
# ---------------------------------------------------------------------------

_ADD_MESSAGES = None
_REMOVE_ALL_SENTINEL = None


def _reducer():
    """The REAL ``add_messages`` reducer + ``REMOVE_ALL_MESSAGES`` sentinel.

    ``tests/conftest.py`` installs langgraph mocks in ``sys.modules`` at
    collection, so a module-level import of the real
    ``langgraph.graph.message`` fails. This helper evicts the mocks (the
    house pattern from ``tests/helpers/checkpoint_prune_pg.py`` — mock-only
    eviction, real modules cached for identity stability), imports the
    real reducer once, and restores the mocks.
    """
    global _ADD_MESSAGES, _REMOVE_ALL_SENTINEL
    if _ADD_MESSAGES is None:
        from tests.helpers.checkpoint_prune_pg import (
            evict_langgraph_mocks,
            restore_langgraph_mocks,
        )

        saved = evict_langgraph_mocks()
        try:
            from langgraph.graph.message import (
                REMOVE_ALL_MESSAGES as _sentinel,
                add_messages as _merge,
            )

            _ADD_MESSAGES = _merge
            _REMOVE_ALL_SENTINEL = _sentinel
        finally:
            restore_langgraph_mocks(saved)
    return _ADD_MESSAGES, _REMOVE_ALL_SENTINEL


# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------


def _tc(tc_id: str, name: str = "tool") -> dict:
    """Well-formed langchain_core tool-call entry shape."""
    return {"id": tc_id, "name": name, "args": {"x": 1}, "type": "tool_call"}


def _itc(tc_id, name: str = "tool") -> dict:
    """Malformed (invalid) tool-call entry shape."""
    return {
        "id": tc_id,
        "name": name,
        "args": "{not json",
        "type": "invalid_tool_call",
    }


def _tm(tc_id, content: str = "result", *, msg_id: str = "tm-1", name="tool"):
    return ToolMessage(
        content=content, tool_call_id=tc_id, name=name, id=msg_id
    )


def _pairing_invalid_error():
    """A ``ToolPairingInvalidError`` carrying the canonical 2013 body."""
    from openai import BadRequestError

    from daemon.llm_error_classifier import ToolPairingInvalidError

    original = BadRequestError(
        message=(
            "openai: invalid params, tool call result does not follow "
            "tool call (2013)"
        ),
        response=MagicMock(),
        body=None,
    )
    return ToolPairingInvalidError(original, original)


def _cle_error():
    from daemon.llm_error_classifier import ContextLengthExceededError

    from openai import BadRequestError

    original = BadRequestError(
        message="context_length_exceeded: maximum context length is 100000",
        response=MagicMock(),
        body=None,
    )
    return ContextLengthExceededError(original, model="gpt-4o")


class _ScriptedLLM:
    """Fake LLM: consumes ``script`` outcomes per invoke (an exception
    instance raises; anything else is returned). Exhausted script ⇒ a
    plain accept. Records every received payload."""

    def __init__(self, script=()):
        self.script = list(script)
        self.invocations = 0
        self.received: list[list] = []

    def invoke(self, messages, **kwargs):
        self.invocations += 1
        self.received.append(list(messages))
        if self.script:
            outcome = self.script.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        return AIMessage(content=f"ok #{self.invocations}", id=f"resp-{self.invocations}")


class _PayloadMutatingLLM(_ScriptedLLM):
    """Scripted fake whose invoke ALSO appends ``mutate_with`` to the
    payload it received before consuming the script outcome — simulating
    a falsy entry that is alive at W2-heal time (see module docstring)."""

    def __init__(self, script=(), mutate_with=()):
        super().__init__(script)
        self.mutate_with = list(mutate_with)

    def invoke(self, messages, **kwargs):
        self.invocations += 1
        self.received.append(list(messages))
        messages.extend(self.mutate_with)
        if self.script:
            outcome = self.script.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        return AIMessage(content=f"ok #{self.invocations}", id=f"resp-{self.invocations}")


def _build_node(fake, *, compactor=None, graph=None):
    from daemon.graph import create_agent_node

    config = {"configurable": {"thread_id": "test-p2-w2-reid"}}
    return create_agent_node(
        fake,
        system_prompt="You are helpful.",
        compactor=compactor,
        graph_ref=[graph] if graph is not None else [None],
        config=config,
        llm_config={"model": "gpt-4o"},
    )


@dataclass
class _MockStateValues:
    values: dict


def _make_mock_state(messages: list, compacted_at=None) -> _MockStateValues:
    return _MockStateValues(
        values={"messages": messages, "compacted_at": compacted_at},
    )


def _make_compactor(compacted_messages: list):
    """A compactor mock whose ``compact_state`` reports a successful
    summarization into ``compacted_messages`` (the CompactionResult shape
    the reactive CLE site reads)."""
    from daemon.compaction import CompactionResult

    compactor = MagicMock()
    compactor.compact_state = AsyncMock()
    compactor.config = MagicMock()
    compactor.llm_config = {}
    compactor.compact_state.return_value = CompactionResult(
        replacement_messages=list(compacted_messages),
        tokens_before=1000,
        tokens_after=500,
        tokens_saved=500,
        messages_before=10,
        messages_after=len(compacted_messages),
        compaction_type="summarization",
        compacted_at="2026-12-17T00:00:00Z",
    )
    return compactor


def _answers(msgs, tc_id: str) -> list[ToolMessage]:
    return [
        m
        for m in msgs
        if isinstance(m, ToolMessage)
        and getattr(m, "tool_call_id", None) == tc_id
    ]


def _clone_channel(msgs):
    """Simulate the checkpoint round-trip: FRESH message objects with the
    same ids and values. Without this the node would heal the simulated
    channel's own objects in place and the .id-keyed upsert semantics the
    matrix asserts (replace vs append) could not be distinguished."""
    return [m.model_copy() for m in msgs]


def _find_ai_by_tc(msgs, msg_id: str, tc_id: str):
    """The AIMessage whose ``.id`` is ``msg_id`` AND whose first declared
    tool_call id is ``tc_id`` (a channel/prefix may legitimately hold a
    STALE pre-heal copy with the same ``.id`` and a falsy declaration)."""
    return next(
        (
            m
            for m in msgs
            if isinstance(m, AIMessage)
            and getattr(m, "id", None) == msg_id
            and (getattr(m, "tool_calls", None) or [])
            and m.tool_calls[0].get("id") == tc_id
        ),
        None,
    )


def _find_ai(msgs, msg_id: str):
    return next(
        (m for m in msgs if isinstance(m, AIMessage) and getattr(m, "id", None) == msg_id),
        None,
    )


@pytest.fixture(autouse=True)
def sw1_on(monkeypatch):
    """Pin SW1 ON for every test (the shipped default)."""
    import daemon.config as config_module

    monkeypatch.setattr(
        config_module,
        "get_tool_pairing_reid_empty_ids_enabled",
        lambda: True,
    )


# ---------------------------------------------------------------------------
# M12A / M12B — the W1 and W2-primary accumulator arms thread the field
# ---------------------------------------------------------------------------


class TestAccumulatorArmsThread:
    """M12A — W1 arm (``:10792-10800``); M12B — W2 primary arm
    (``:10838-10844``). Mutation per row: drop the hop ⇒ RED "the heal's
    re-id is not returned" / "Not returned".
    """

    @pytest.mark.asyncio
    async def test_w1_arm_threads_rewritten_messages(self):
        fake = _ScriptedLLM()
        state = [
            HumanMessage(content="hi", id="h-1"),
            AIMessage(content="", id="m-phantom", tool_calls=[_tc("")]),
            HumanMessage(content="next", id="h-2"),
        ]
        node = _build_node(fake)
        result = await node({"messages": state})
        synthetic = _synthetic_tc_id("m-phantom", 0)
        # The W1 heal's re-id'd AIMessage rides the C2 return — an
        # add_messages merge will UPSERT it in place by ``.id``.
        carried = _find_ai(result["messages"], "m-phantom")
        assert carried is not None, (
            "M12A: the W1 heal's re-id'd AIMessage must ride the C2 "
            f"return (got {[type(m).__name__ for m in result['messages']]})"
        )
        assert carried.tool_calls[0]["id"] == synthetic
        # The synthesized stub rides too (pre-existing behaviour).
        assert _answers(result["messages"], synthetic)

    @pytest.mark.asyncio
    async def test_w2_primary_arm_threads_rewritten_messages(self):
        # The payload-mutating fake makes a falsy entry ALIVE at W2-heal
        # time (documented technique — see module docstring): invoke #1
        # appends [AI(falsy) + adjacent real TM(falsy)] then raises the
        # pairing error; the W2 heal re-ids the AI and (i)-re-ids the TM.
        fake = _PayloadMutatingLLM(
            script=[_pairing_invalid_error()],
            mutate_with=[
                AIMessage(content="", id="m-w2fake", tool_calls=[_tc("")]),
                _tm("", content="partial", msg_id="tm-w2fake"),
            ],
        )
        node = _build_node(fake)
        result = await node({"messages": [HumanMessage(content="hi", id="h-1")]})
        synthetic = _synthetic_tc_id("m-w2fake", 0)
        carried_ai = _find_ai(result["messages"], "m-w2fake")
        assert carried_ai is not None, (
            "M12B: the W2 primary arm must thread the re-id'd AIMessage "
            "onto the C2 return"
        )
        assert carried_ai.tool_calls[0]["id"] == synthetic
        carried_tm = next(
            (
                m
                for m in result["messages"]
                if isinstance(m, ToolMessage)
                and getattr(m, "id", None) == "tm-w2fake"
            ),
            None,
        )
        assert carried_tm is not None, (
            "M12B (D44 sibling): the (i)-branch re-id'd real ToolMessage "
            "must ride the C2 return"
        )
        assert carried_tm.tool_call_id == synthetic
        # Re-id-ONLY report: the real TM answered the declaration, so no
        # stub was synthesized.
        assert not _answers(result["messages"], synthetic) or all(
            m.id != f"partner-synth-{synthetic}"
            for m in _answers(result["messages"], synthetic)
        )


# ---------------------------------------------------------------------------
# M16 / M16b — the W2 no-healable predicate
# ---------------------------------------------------------------------------


class TestW2NoHealablePredicate:
    """M16 — a re-id-ONLY heal must NOT be mislogged. M16b — the FULL
    predicate condition: each new term (``not rewritten_messages`` AND
    ``not moved_ids``) is mutated SEPARATELY by P4 ⇒ the matching leg
    goes RED ("found no healable violation" logged for a re-id-only OR a
    move-only heal). Leg (c) is the non-vacuity leg: a genuinely empty
    W2 heal report DOES log.
    """

    @pytest.mark.asyncio
    async def test_w2_predicate_treats_reid_only_heal_as_healable(self, caplog):
        import logging

        fake = _PayloadMutatingLLM(
            script=[_pairing_invalid_error()],
            mutate_with=[
                AIMessage(content="", id="m-w2fake", tool_calls=[_tc("")]),
                _tm("", content="partial", msg_id="tm-w2fake"),
            ],
        )
        node = _build_node(fake)
        with caplog.at_level(logging.WARNING, logger="daemon.graph"):
            await node({"messages": [HumanMessage(content="hi", id="h-1")]})
        joined = "\n".join(r.message for r in caplog.records)
        assert "found no healable violation" not in joined, (
            "M16: a re-id-ONLY W2 heal (rewritten non-empty, synthesized "
            "and removals empty) must NOT be mislogged as no-healable"
        )

    @pytest.mark.asyncio
    async def test_w2_predicate_full_condition_reid_and_moved(self, caplog):
        import logging

        # ---- leg (a): re-id-ONLY heal ⇒ NOT mislogged ----
        fake_a = _PayloadMutatingLLM(
            script=[_pairing_invalid_error()],
            mutate_with=[
                AIMessage(content="", id="m-w2fake", tool_calls=[_tc("")]),
                _tm("", content="partial", msg_id="tm-w2fake"),
            ],
        )
        node_a = _build_node(fake_a)
        with caplog.at_level(logging.WARNING, logger="daemon.graph"):
            await node_a({"messages": [HumanMessage(content="hi", id="h-1")]})
        joined_a = "\n".join(r.message for r in caplog.records)
        assert "found no healable violation" not in joined_a

        # ---- leg (b): MOVE-ONLY heal ⇒ NOT mislogged ----
        # The payload-mutating fake appends a PERSISTED-looking shape: an
        # AI carrying the D3 re-id marker (its synthetic was minted in a
        # prior pass), a bounding Human, and the stub answering that
        # synthetic at the payload END — non-adjacent, the mid-history
        # steady state. The W2 heal's ONLY record is the moved-ids entry
        # (move-not-mint moves the existing stub; nothing is re-id'd,
        # synthesized, or removed).
        caplog.clear()
        synthetic_mv = _synthetic_tc_id("m-mv", 0)
        fake_b = _PayloadMutatingLLM(
            script=[_pairing_invalid_error()],
            mutate_with=[
                AIMessage(
                    content="",
                    id="m-mv",
                    tool_calls=[_tc(synthetic_mv)],
                    additional_kwargs={TOOL_PAIRING_REID_MARKER: [synthetic_mv]},
                ),
                HumanMessage(content="mid", id="h-mv"),
                _tm(synthetic_mv, content="stale", msg_id=f"partner-synth-{synthetic_mv}"),
            ],
        )
        node_b = _build_node(fake_b)
        with caplog.at_level(logging.WARNING, logger="daemon.graph"):
            await node_b({"messages": [HumanMessage(content="hi", id="h-1")]})
        joined_b = "\n".join(r.message for r in caplog.records)
        assert "found no healable violation" not in joined_b, (
            "M16b(b): a move-only W2 heal (moved_ids non-empty, "
            "rewritten_messages empty) must NOT be mislogged"
        )
        assert _answers(fake_b.received[-1], synthetic_mv), (
            "the move-not-mint kept the retry payload answered"
        )

        # ---- leg (c): genuinely empty report ⇒ the log FIRES ----
        caplog.clear()
        fake_c = _ScriptedLLM(script=[_pairing_invalid_error()])
        node_c = _build_node(fake_c)
        with caplog.at_level(logging.WARNING, logger="daemon.graph"):
            await node_c({"messages": [HumanMessage(content="hi", id="h-1")]})
        joined_c = "\n".join(r.message for r in caplog.records)
        assert "found no healable violation" in joined_c, (
            "M16b non-vacuity: a genuinely empty W2 heal report still "
            "logs the defensive no-healable line"
        )


# ---------------------------------------------------------------------------
# M17 — the W2 post-compaction arm threads the field
# ---------------------------------------------------------------------------


class TestW2CompactArmThreads:
    """M17 — the post-compaction W2 arm (``:11293-11301``) threads
    ``rewritten_messages`` AND the sibling TM field. Mutation: drop the
    hop ⇒ RED "Not returned"."""

    @pytest.mark.asyncio
    async def test_w2_compact_arm_threads_rewritten_messages(self):
        compacted = [HumanMessage(content="summary", id="h-sum")]
        compactor = _make_compactor(compacted)
        graph = MagicMock()
        graph.aget_state = AsyncMock()
        graph.aupdate_state = AsyncMock()
        graph.aget_state.return_value = _make_mock_state(
            list(compacted), compacted_at="2026-12-17T00:00:00Z"
        )
        # invoke #1 raises CLE; invoke #2 mutates the post-compaction
        # payload (a falsy call + adjacent real falsy result — alive at
        # W2-compact-heal time, documented technique) and raises the
        # pairing error; invoke #3 accepts.
        fake = _PayloadMutatingLLM(
            script=[_cle_error(), _pairing_invalid_error()],
            mutate_with=[
                AIMessage(content="", id="m-w2c", tool_calls=[_tc("")]),
                _tm("", content="partial", msg_id="tm-w2c"),
            ],
        )
        node = _build_node(fake, compactor=compactor, graph=graph)
        result = await node({"messages": [HumanMessage(content="hi", id="h-1")]})
        synthetic = _synthetic_tc_id("m-w2c", 0)
        carried_ai = _find_ai(result["messages"], "m-w2c")
        assert carried_ai is not None, (
            "M17: the post-compaction W2 arm must thread the re-id'd "
            "AIMessage onto the C2 return"
        )
        assert carried_ai.tool_calls[0]["id"] == synthetic
        carried_tm = next(
            (
                m
                for m in result["messages"]
                if isinstance(m, ToolMessage)
                and getattr(m, "id", None) == "tm-w2c"
            ),
            None,
        )
        assert carried_tm is not None and carried_tm.tool_call_id == synthetic, (
            "M17 (D44 sibling): the (i)-branch re-id'd real TM must ride "
            "the post-compaction W2 arm"
        )


# ---------------------------------------------------------------------------
# M24 / M25 / M31 / M46 — the three assembly arms
# ---------------------------------------------------------------------------


class TestAssemblyArms:
    """M24 — arm (c)'s guard admits a re-id-ONLY return (A-M3).
    M25 — arm (a) places the lists AFTER ``_repair_channel`` and filters
    the AIMessage list by message ``.id`` (A-M4). M31 — arm (b) threads
    both lists. M46 — arm (a)'s (i)-branch TM list filters by
    ``tool_call_id`` (LEADER AMENDMENT A1 / D46).
    """

    @pytest.mark.asyncio
    async def test_arm_c_guard_admits_reid_only_return(self):
        # The falsy AI carries an ADJACENT real falsy TM: the heal re-ids
        # BOTH (the (i)-branch answers the declaration), so the report is
        # RE-ID-ONLY — synthesized and removals stay empty. Only arm (c)'s
        # extended guard puts the lists on the C2 return.
        fake = _ScriptedLLM()
        state = [
            HumanMessage(content="hi", id="h-1"),
            AIMessage(content="", id="m-1", tool_calls=[_tc("")]),
            _tm("", content="partial", msg_id="tm-1"),
            HumanMessage(content="next", id="h-2"),
        ]
        node = _build_node(fake)
        result = await node({"messages": state})
        synthetic = _synthetic_tc_id("m-1", 0)
        carried_ai = _find_ai(result["messages"], "m-1")
        assert carried_ai is not None and carried_ai.tool_calls[0]["id"] == synthetic, (
            "M24: a re-id-ONLY return through the plain arm must not be "
            "silently dropped (the guard carries the re-id lists)"
        )
        carried_tm = next(
            (
                m
                for m in result["messages"]
                if isinstance(m, ToolMessage)
                and getattr(m, "id", None) == "tm-1"
            ),
            None,
        )
        assert carried_tm is not None and carried_tm.tool_call_id == synthetic

    @pytest.mark.asyncio
    async def test_arm_a_places_reid_list_after_repair_channel_and_filters_by_id(
        self, monkeypatch
    ):
        import daemon.graph as graph_module
        from daemon.graph import _DurableLoopOutcome

        # Two phantoms; the loop surgery KEEPS m-a (as a stale pre-heal
        # copy — the same message id, still falsy) and REMOVES m-b.
        sys_msg = SystemMessage(content="You are helpful.")
        human_q = HumanMessage(content="q", id="h-q")
        ai_a = AIMessage(content="", id="m-a", tool_calls=[_tc("")])
        ai_b = AIMessage(content="", id="m-b", tool_calls=[_tc("")])
        human_next = HumanMessage(content="next", id="h-n")
        full = [sys_msg, human_q, ai_a, ai_b, human_next]
        outcome = _DurableLoopOutcome(
            messages=[m for m in full if not isinstance(m, SystemMessage)],
            full_messages=list(full),
            surgery_prefix=[
                RemoveMessage(id=_reducer()[1]),
                HumanMessage(content="q", id="h-q"),
                AIMessage(content="", id="m-a", tool_calls=[_tc("")]),
                HumanMessage(content="next", id="h-n"),
            ],
            budget_used_new=1,
        )

        async def _fake_durable(**kwargs):
            return outcome

        monkeypatch.setattr(
            graph_module, "_maybe_durable_loop_repair", _fake_durable
        )
        fake = _ScriptedLLM()
        node = _build_node(fake)
        channel = [m for m in full if not isinstance(m, SystemMessage)]
        result = await node({"messages": channel})
        outgoing = result["messages"]
        synthetic_a = _synthetic_tc_id("m-a", 0)
        synthetic_b = _synthetic_tc_id("m-b", 0)
        # The SURVIVING phantom's re-id is upserted ... (the prefix
        # legitimately carries a STALE pre-heal copy with the same .id —
        # the healed entry is what the reducer upserts over it)
        carried_a = _find_ai_by_tc(outgoing, "m-a", synthetic_a)
        assert carried_a is not None and carried_a.tool_calls[0]["id"] == synthetic_a, (
            "M25: a surviving re-id'd AIMessage must be carried (upserted)"
        )
        # ... SUBSTITUTED into the prefix by ``.id`` (D50): the re-id'd
        # AIMessage occupies the prefix's OWN slot — position-preserving,
        # so the stale pre-heal copy is replaced IN PLACE rather than
        # duplicated alongside it. The ``REMOVE_ALL``-first reducer path
        # performs NO id-merge (langgraph/graph/message.py:212-213), so a
        # rider that also rides AFTER the prefix lands in the channel
        # TWICE (B7 — 1 declared / 2 answered).
        prefix_last = next(
            i
            for i in range(len(outgoing) - 1, -1, -1)
            if getattr(outgoing[i], "id", None) == "h-n"
        )
        assert outgoing.index(carried_a) < prefix_last, (
            "M25/D50: the re-id'd AIMessage is SUBSTITUTED into "
            "_repair_channel by ``.id`` (position-preserving) — it must "
            "occupy the prefix's own slot, not ride as a SECOND copy "
            "after the prefix"
        )
        # ... and the surgery-removed phantom is NOT resurrected.
        assert _find_ai(outgoing, "m-b") is None, (
            "M25: a surgery-removed AIMessage must not be resurrected"
        )
        assert not _answers(outgoing, synthetic_b)
        # D50 — the reducer-level proof: merged through the REAL
        # ``add_messages``, the channel carries the re-id'd id EXACTLY ONCE.
        add_messages, _ = _reducer()
        merged = add_messages(channel, result["messages"])
        assert sum(1 for m in merged if m.id == "m-a") == 1

    @pytest.mark.asyncio
    async def test_arm_b_threads_the_reid_and_tm_lists(self, monkeypatch):
        import daemon.graph as graph_module
        from daemon.graph import _PreCall95Outcome

        # The precall compaction rebuilds the payload AND lands a
        # sentinel-first channel prefix. The prefix's copies are FRESH
        # objects (the aget_state re-read precedent) with the SAME
        # message ids — still falsy, because the heal mutates the
        # REBUILT payload's copies, not the prefix's. A re-id-ONLY
        # report (the (i)-branch real TM answers the declaration) must
        # ride arm (b): without the join, the falsy prefix copies stand.
        rebuilt = [
            SystemMessage(content="You are helpful."),
            HumanMessage(content="q", id="h-q"),
            AIMessage(content="", id="m-pre", tool_calls=[_tc("")]),
            _tm("", content="partial", msg_id="tm-pre"),
        ]
        prefix = [
            RemoveMessage(id=_reducer()[1]),
            HumanMessage(content="q", id="h-q"),
            AIMessage(content="", id="m-pre", tool_calls=[_tc("")]),
            _tm("", content="partial", msg_id="tm-pre"),
        ]
        outcome = _PreCall95Outcome(
            rebuilt_payload=rebuilt,
            outgoing_prefix=prefix,
            compacted_at="2026-12-17T00:00:00Z",
        )

        async def _fake_precall(**kwargs):
            return outcome

        monkeypatch.setattr(
            graph_module, "_maybe_precall_compact_95", _fake_precall
        )
        fake = _ScriptedLLM()
        node = _build_node(fake)
        result = await node({"messages": [HumanMessage(content="hi", id="h-1")]})
        synthetic = _synthetic_tc_id("m-pre", 0)
        carried_ai = _find_ai_by_tc(result["messages"], "m-pre", synthetic)
        assert carried_ai is not None, (
            "M31: a re-id-ONLY return through the precall-prefix arm is "
            "dropped unless arm (b) joins the re-id lists"
        )
        carried_tm = next(
            (
                m
                for m in result["messages"]
                if isinstance(m, ToolMessage)
                and getattr(m, "id", None) == "tm-pre"
                and getattr(m, "tool_call_id", "") == synthetic
            ),
            None,
        )
        assert carried_tm is not None, (
            "M31 (D44 sibling): the (i)-branch re-id'd real TM must ride "
            "arm (b) as well (the prefix's stale falsy copy is upserted "
            "over by the healed one)"
        )
        # D50 — the reducer-level proof for arm (b): merged through the
        # REAL ``add_messages``, the channel carries the re-id'd id
        # EXACTLY ONCE. The ``REMOVE_ALL``-first path returns
        # ``right[idx + 1:]`` verbatim (NO id-merge —
        # langgraph/graph/message.py:212-213), so a rider that is ALSO
        # present in the prefix lands in the channel TWICE.
        add_messages, _ = _reducer()
        merged = add_messages(
            [HumanMessage(content="hi", id="h-1")], result["messages"]
        )
        assert sum(1 for m in merged if m.id == "m-pre") == 1
        assert sum(1 for m in merged if m.id == "tm-pre") == 1

    @pytest.mark.asyncio
    async def test_arm_a_tm_list_filtered_by_tool_call_id(self, monkeypatch):
        """RED node for BOTH M46 and M49 (distinct RED reasons).

        M46 (A1 / D46): the (i)-branch TM predicate. Mutation: filter the
        TM list by message ``.id`` against the surviving-AIMessage
        message-id set (the pre-amendment single predicate) ⇒ RED "the
        (i)-branch TM is dropped whenever arm (a) runs".

        M49 (D50): the same predicate shape exercised through the REAL
        reducer. Mutation: drop the re-add predicate
        (``_kept_reid_tms = []``) ⇒ the surgery-removed (i)-branch TM is
        never re-added ⇒ 1 declared / 0 answered on the surgery path.

        G1: the merged channel must carry NO pairing violation — the
        re-added answer sits next to the declaration it answers.
        """
        import daemon.graph as graph_module
        from daemon.graph import _DurableLoopOutcome

        sys_msg = SystemMessage(content="You are helpful.")
        human_q = HumanMessage(content="q", id="h-q")
        ai_keep = AIMessage(content="", id="m-keep", tool_calls=[_tc("")])
        tm_keep = _tm("", content="partial", msg_id="tm-keep")
        human_next = HumanMessage(content="next", id="h-n")
        full = [sys_msg, human_q, ai_keep, tm_keep, human_next]
        # The surgery keeps the PARENT AI (the SAME object — the heal
        # re-ids it in place, so the surviving copy DECLARES the
        # synthetic) but NOT the re-id'd real TM: only the arm-(a) TM
        # hop can carry it, filtered by tool_call_id.
        #
        # G1 — the surgery prefix ENDS with the declaring AI (the loop
        # surgery dropped the trailing human turn): the re-added answer
        # therefore lands next to the declaration it answers, so the
        # merged channel is pairing-clean. The PRODUCTION placement is
        # untouched — the (i)-branch TM still rides at the channel TAIL
        # (the pre-existing D50 placement, ledgered in the matrix).
        outcome = _DurableLoopOutcome(
            messages=[m for m in full if not isinstance(m, SystemMessage)],
            full_messages=list(full),
            surgery_prefix=[
                RemoveMessage(id=_reducer()[1]),
                HumanMessage(content="q", id="h-q"),
                ai_keep,
            ],
            budget_used_new=1,
        )

        async def _fake_durable(**kwargs):
            return outcome

        monkeypatch.setattr(
            graph_module, "_maybe_durable_loop_repair", _fake_durable
        )
        fake = _ScriptedLLM()
        node = _build_node(fake)
        result = await node(
            {"messages": [m for m in full if not isinstance(m, SystemMessage)]}
        )
        outgoing = result["messages"]
        synthetic = _synthetic_tc_id("m-keep", 0)
        carried_tm = next(
            (
                m
                for m in outgoing
                if isinstance(m, ToolMessage)
                and getattr(m, "id", None) == "tm-keep"
            ),
            None,
        )
        assert carried_tm is not None and carried_tm.tool_call_id == synthetic, (
            "M46 (A1/D46): the (i)-branch TM whose parent survives must be "
            "carried — filtering the TM list by message .id (a different "
            "id space) drops every (i)-branch TM on the surgery path"
        )
        # M49 (D50) — the M46 shape through the REAL reducer: the re-added
        # (i)-branch TM lands in the channel EXACTLY ONCE.
        add_messages, _ = _reducer()
        merged = add_messages(
            [m for m in full if not isinstance(m, SystemMessage)],
            result["messages"],
        )
        assert sum(1 for m in merged if m.id == "tm-keep") == 1, (
            "M49 (D50): the (i)-branch TM re-added after the prefix must "
            "land exactly once through add_messages"
        )
        # G1 — the merged channel must carry NO pairing violation: the
        # re-added answer sits next to the declaration it answers, so
        # the channel is clean for the strict gateway.
        assert not has_pairing_violations(merged), (
            "G1: the merged channel must carry no pairing violation — the "
            "re-added (i)-branch TM must answer the declaration it belongs to"
        )

    @pytest.mark.asyncio
    async def test_arm_a_shape_a_invalid_field_declaration_readded_once(
        self, monkeypatch
    ):
        """Y1 — the W2 Shape-A pin: the declaration lives ONLY in
        ``invalid_tool_calls``.

        Shape A is the shape langchain-openai produces for a
        malformed-args call: ``tool_calls=[]`` and the call lives in
        ``invalid_tool_calls``. The (i)-branch TM is ABSENT from the
        surgery prefix, so only the arm-(a) re-add predicate can carry
        it — and that predicate reads the surviving channel's declared
        ids from BOTH fields. With the declaration in the invalid field
        only, a predicate that reads ``tool_calls`` alone cannot see it
        ⇒ the answer is never re-added ⇒ 1 declared / 0 answered.

        The pin: the TM is re-added EXACTLY ONCE through ``add_messages``
        and the merged channel carries NO pairing violation.

        NOTE (fixture-specific): the ``not has_pairing_violations(merged)``
        assertion holds here because the parent AI is LAST in the surgery
        prefix (tail == adjacent) — a placement property of THIS fixture,
        NOT a general placement invariant. Ledger G1 (re-added TMs ride at
        the channel tail; insert into the parent's adjacent block, append
        as fallback) is already ledgered; do not duplicate as G6.

        MUTATION (matrix row M55): restrict the both-fields tuple in
        ``daemon/graph.py::_declared_tool_call_ids`` to
        ``("tool_calls",)`` ⇒ the invalid-field declaration is invisible
        ⇒ the TM is not re-added ⇒ RED.
        """
        import daemon.graph as graph_module
        from daemon.graph import _DurableLoopOutcome

        sys_msg = SystemMessage(content="You are helpful.")
        human_q = HumanMessage(content="q", id="h-q")
        # SHAPE A — the call is declared through the INVALID field only.
        ai_keep = AIMessage(
            content="",
            id="m-keep",
            tool_calls=[],
            invalid_tool_calls=[_itc("")],
        )
        tm_keep = _tm("", content="partial", msg_id="tm-keep")
        human_next = HumanMessage(content="next", id="h-n")
        full = [sys_msg, human_q, ai_keep, tm_keep, human_next]
        # The surgery keeps the PARENT AI (the SAME object — the heal
        # re-ids it in place) but NOT the (i)-branch TM: only the
        # arm-(a) re-add predicate can carry it.
        outcome = _DurableLoopOutcome(
            messages=[m for m in full if not isinstance(m, SystemMessage)],
            full_messages=list(full),
            surgery_prefix=[
                RemoveMessage(id=_reducer()[1]),
                HumanMessage(content="q", id="h-q"),
                ai_keep,
            ],
            budget_used_new=1,
        )

        async def _fake_durable(**kwargs):
            return outcome

        monkeypatch.setattr(
            graph_module, "_maybe_durable_loop_repair", _fake_durable
        )
        fake = _ScriptedLLM()
        node = _build_node(fake)
        result = await node(
            {"messages": [m for m in full if not isinstance(m, SystemMessage)]}
        )
        outgoing = result["messages"]
        synthetic = _synthetic_tc_id("m-keep", 0)
        carried_tm = next(
            (
                m
                for m in outgoing
                if isinstance(m, ToolMessage)
                and getattr(m, "id", None) == "tm-keep"
            ),
            None,
        )
        assert carried_tm is not None and carried_tm.tool_call_id == synthetic, (
            "Y1 (Shape A): the (i)-branch TM must be carried — the "
            "declaration lives in invalid_tool_calls, so the re-add "
            "predicate must read BOTH fields"
        )
        add_messages, _ = _reducer()
        merged = add_messages(
            [m for m in full if not isinstance(m, SystemMessage)],
            result["messages"],
        )
        assert sum(1 for m in merged if m.id == "tm-keep") == 1, (
            "Y1 (Shape A): the (i)-branch TM re-added after the prefix must "
            "land exactly once through add_messages"
        )
        assert not has_pairing_violations(merged), (
            "Y1 (Shape A): the merged channel must carry no pairing "
            "violation — the invalid-field declaration is answered"
        )

    @pytest.mark.asyncio
    async def test_response_id_collapse_logs_error(self, caplog):
        """G2 — a collapsed id that belongs to the RESPONSE is ERROR-logged.

        The response is the LAST message of the channel: when the
        post-assembly invariant drops it (its id was already carried by
        an earlier message after the sentinel) the model's ANSWER is
        lost from the channel — far louder than a duplicated prefix
        entry. The collapse itself is UNCHANGED (the first occurrence is
        kept — no exemption for the final element); only the LOG LEVEL
        changes.
        """
        import logging

        from daemon.graph import _collapse_duplicate_ids_after_sentinel

        sentinel_id = _reducer()[1]
        outgoing = [
            RemoveMessage(id=sentinel_id),
            ToolMessage(content="dup", tool_call_id="call_x", id="dup-id"),
            AIMessage(content="the answer", id="dup-id"),
        ]
        with caplog.at_level(logging.ERROR):
            collapsed = _collapse_duplicate_ids_after_sentinel(
                outgoing, instance_short="g2-pin"
            )
        # The collapse keeps the FIRST occurrence — the response itself
        # is dropped (no exemption for the final element).
        assert len(collapsed) == 2
        assert isinstance(collapsed[-1], ToolMessage)
        assert getattr(collapsed[-1], "id", None) == "dup-id"
        # ... and the loss of the response is ERROR-logged.
        errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
        assert errors, (
            "G2: collapsing the RESPONSE message id must log at ERROR level"
        )
        assert "RESPONSE" in errors[0].getMessage()

    @pytest.mark.asyncio
    async def test_arm_b_pairing_stub_duplicate_collapsed(self, monkeypatch):
        """M50 / N7 / D50 — the arm-(b) pairing-stub duplicate.

        The precall hook inserts stubs IN PLACE into the compacted channel
        AND extends ``pairing_synthesized_msgs`` with them, so at BASE each
        stub rides the prefix twice (``graph.py:9287`` + ``:9315`` vs the
        rider list at ``:11908``). The switch-independent post-assembly
        no-duplicate-ids invariant collapses the second copy.
        """
        import daemon.graph as graph_module
        from daemon.graph import _PreCall95Outcome

        stub = _tm("call-x", content="placeholder", msg_id="tm-stub")
        prefix = [
            RemoveMessage(id=_reducer()[1]),
            HumanMessage(content="q", id="h-q"),
            AIMessage(content="", id="m-x", tool_calls=[_tc("call-x")]),
            stub,
        ]
        outcome = _PreCall95Outcome(
            rebuilt_payload=list(prefix[1:]),
            outgoing_prefix=prefix,
            compacted_at="2026-12-17T00:00:00Z",
        )

        async def _fake_precall(**kwargs):
            # N7: the helper inserts in place AND accumulates.
            kwargs["pairing_synthesized_msgs"].append(stub)
            return outcome

        monkeypatch.setattr(
            graph_module, "_maybe_precall_compact_95", _fake_precall
        )
        fake = _ScriptedLLM()
        node = _build_node(fake)
        channel = [HumanMessage(content="hi", id="h-1")]
        result = await node({"messages": channel})
        add_messages, _ = _reducer()
        merged = add_messages(channel, result["messages"])
        assert sum(1 for m in merged if m.id == "tm-stub") == 1, (
            "M50 (D50/N7): the arm-(b) pairing stub rides both the prefix "
            "and the rider list at BASE — the post-assembly invariant must "
            "collapse it to ONE entry in the channel"
        )


# ---------------------------------------------------------------------------
# T2.15 — the persistence convergence matrix + the mid-history steady state
# ---------------------------------------------------------------------------


def _compact_dispatch(fake, *, compacted, first_channel):
    """Run ONE dispatch through the reactive-compaction (CLE) path and
    return the node result. ``compacted`` is what the compactor replaced
    the channel with (and what ``aget_state`` reports back)."""
    compactor = _make_compactor(list(compacted))
    graph = MagicMock()
    graph.aget_state = AsyncMock()
    graph.aupdate_state = AsyncMock()
    graph.aget_state.return_value = _make_mock_state(
        list(compacted), compacted_at="2026-12-17T00:00:00Z"
    )
    node = _build_node(fake, compactor=compactor, graph=graph)
    return node({"messages": list(first_channel)})


class TestPersistenceConvergenceMatrix:
    """T2.15 — the three compaction cases, each asserted with its ACTUAL
    behaviour (replace / permitted tail append / next-dispatch
    convergence). The channel between dispatches is simulated with
    ``add_messages`` (the checkpoint reducer)."""

    @pytest.mark.asyncio
    async def test_persistence_convergence_matrix(self):
        from langchain_core.messages import AIMessage as _AI
        from langchain_core.messages import HumanMessage as _Human

        # ── case (a): compaction PRESERVES the phantom's message .id ──
        # ⇒ in-place replace, position preserved, and the heal AFTER the
        # fixing heal is empty. (The post-compaction PRE-heal is a no-hop
        # site — U9 — so the fix lands on the NEXT dispatch via the W1
        # arm; the preserved .id is what makes that re-id IDEMPOTENT:
        # the SAME synthetic, no second stub.)
        fake = _ScriptedLLM(script=[_cle_error(), _pairing_invalid_error()])
        first_channel = [HumanMessage(content="q", id="h-1")]
        await _compact_dispatch(
            fake,
            compacted=[
                HumanMessage(content="q", id="h-1"),
                AIMessage(content="", id="m-1", tool_calls=[_tc("")]),
            ],
            first_channel=first_channel,
        )
        synthetic = _synthetic_tc_id("m-1", 0)
        # The compacted channel keeps the falsy declaration (the pre-heal
        # has NO hop — U9). Dispatch 2 (normal flow) fixes it in place.
        channel2 = [
            HumanMessage(content="q", id="h-1"),
            AIMessage(content="", id="m-1", tool_calls=[_tc("")]),
        ]
        result2 = await _build_node(fake)({"messages": _clone_channel(channel2)})
        channel3 = _reducer()[0](channel2, result2["messages"])
        fixed = _find_ai(channel3, "m-1")
        assert fixed is not None and fixed.tool_calls[0]["id"] == synthetic, (
            "case (a): the persisted declaration is replaced IN PLACE"
        )
        assert channel3.index(fixed) == 1, (
            "case (a): position preserved by the .id-keyed upsert"
        )
        assert len(_answers(channel3, synthetic)) == 1, (
            "case (a): exactly ONE stub ever (the idempotent re-id)"
        )
        # Dispatch 3: the heal is EMPTY — the outgoing is the bare
        # response (nothing synthesized, nothing re-id'd, nothing moved).
        result3 = await _build_node(fake)({"messages": _clone_channel(channel3)})
        assert len(result3["messages"]) == 1, (
            "case (a): the heal after the fixing heal is empty (the C2 "
            "return is the bare response)"
        )

        # ── case (b): compaction SUMMARIZED the phantom away ⇒ the C2
        # upsert APPENDS the healed original at the channel tail
        # (explicitly permitted; the wire stays clean). Convergence is
        # NOT claimed for this case (SC4). The summary re-declares the
        # unresolved call on a fresh None-id AI — S1 mints a uuid4 for it
        # per heal, so the healed original's .id is absent from the
        # channel and the merge APPENDS it.
        fake_b = _ScriptedLLM(script=[_cle_error(), _pairing_invalid_error()])
        await _compact_dispatch(
            fake_b,
            compacted=[
                HumanMessage(content="summary", id="h-sum"),
                AIMessage(content="", id=None, tool_calls=[_tc("")]),
            ],
            first_channel=[HumanMessage(content="q", id="h-1")],
        )
        channel_b2 = [
            HumanMessage(content="summary", id="h-sum"),
            AIMessage(content="", id=None, tool_calls=[_tc("")]),
        ]
        result_b2 = await _build_node(fake_b)({"messages": _clone_channel(channel_b2)})
        wire = fake_b.received[-1]
        declared = [
            e.get("id")
            for m in wire
            if isinstance(m, _AI)
            for e in (getattr(m, "tool_calls", None) or [])
        ]
        assert all(declared), (
            "case (b): the WIRE stays clean — no falsy declared id ships"
        )
        for tc_id in [d for d in declared if d]:
            assert len(_answers(wire, tc_id)) == 1, (
                "case (b): exactly one result per declared id on the wire"
            )
        channel_b3 = _reducer()[0](channel_b2, result_b2["messages"])
        healed_originals = [
            m
            for m in channel_b3
            if isinstance(m, _AI)
            and getattr(m, "id", None)
            and (getattr(m, "tool_calls", None) or [])
            and m.tool_calls[0]["id"] not in (None, "")
            and m not in channel_b2
        ]
        assert healed_originals, (
            "case (b): the healed original is APPENDED at the channel "
            "tail (its freshly-minted .id was absent from the channel)"
        )
        assert channel_b3.index(healed_originals[0]) >= len(channel_b2), (
            "case (b): the append lands AFTER the pre-existing content"
        )

        # ── case (c) is asserted in
        # ``test_persistence_convergence_matrix_case_c`` below (it needs
        # the payload-mutating fake and its own channel build-up).

    @pytest.mark.asyncio
    async def test_persistence_convergence_matrix_case_c(self):
        """Case (c), stated plainly: the W2-compact arm's hop persists the
        W2-healed pair at the compaction dispatch; the compaction-
        introduced falsy entry converges on the NEXT dispatch (its own
        re-id rides the ordinary W1 arm — the .id is stable, so the
        synthetic is idempotent); the heal after THAT is empty."""
        fake = _PayloadMutatingLLM(
            script=[_cle_error(), _pairing_invalid_error()],
            mutate_with=[
                AIMessage(content="", id="m-c2", tool_calls=[_tc("")]),
                _tm("", content="partial", msg_id="tm-c2"),
            ],
        )
        compacted = [
            HumanMessage(content="summary", id="h-sum"),
            AIMessage(content="", id="m-new", tool_calls=[_tc("")]),
            _tm("", content="partial", msg_id="tm-new"),
        ]
        result1 = await _compact_dispatch(
            fake,
            compacted=compacted,
            first_channel=[HumanMessage(content="q", id="h-1")],
        )
        synthetic_c2 = _synthetic_tc_id("m-c2", 0)
        # (i) the W2-compact arm's hop persisted the W2-healed pair.
        outgoing1 = result1["messages"]
        carried = _find_ai(outgoing1, "m-c2")
        assert carried is not None and carried.tool_calls[0]["id"] == synthetic_c2, (
            "case (c): the W2-compact arm's hop must thread the re-id'd "
            "AIMessage onto the C2 return"
        )
        assert _answers(outgoing1, synthetic_c2), (
            "case (c): the (i)-branch re-id'd real TM rides the same return"
        )
        # The checkpoint after the compaction dispatch: the compacted
        # channel + the C2 return merged by the reducer.
        channel2 = _reducer()[0](list(compacted), outgoing1)
        assert _find_ai(channel2, "m-c2") is not None
        # (ii) the compaction-introduced falsy entry converges on the
        # NEXT dispatch (the W1 arm fixes it in place — stable .id).
        result2 = await _build_node(fake)({"messages": _clone_channel(channel2)})
        channel3 = _reducer()[0](channel2, result2["messages"])
        fixed_new = _find_ai(channel3, "m-new")
        synthetic_new = _synthetic_tc_id("m-new", 0)
        assert fixed_new is not None and fixed_new.tool_calls[0]["id"] == synthetic_new, (
            "case (c): the compaction-introduced entry converges on the "
            "next dispatch"
        )
        # (iii) the heal after THAT is empty: the C2 return is the bare
        # response.
        result3 = await _build_node(fake)({"messages": _clone_channel(channel3)})
        assert len(result3["messages"]) == 1, (
            "case (c): the second heal's report is empty after convergence"
        )
        # And every declared id in the converged channel has EXACTLY one
        # adjacent answer.
        for m in channel3:
            if isinstance(m, AIMessage):
                for e in getattr(m, "tool_calls", None) or []:
                    if e.get("id"):
                        assert len(_answers(channel3, e["id"])) == 1


class TestReidPersistedExactlyOnce:
    """T2.15 — the MID-HISTORY steady state: the persisted stub is
    non-adjacent at the channel end, so the next dispatch's heal report
    is NOT empty (the probe re-flags) — yet move-not-mint keeps the wire
    clean (exactly one result per declared id) and EXACTLY ONE stub is
    ever persisted (the synthetic is stable across dispatches). The
    move-only-heal predicate clause is pinned by
    ``test_w2_predicate_full_condition_reid_and_moved`` leg (b)."""

    @pytest.mark.asyncio
    async def test_reid_persisted_exactly_once(self):
        fake = _ScriptedLLM()
        channel1 = [
            HumanMessage(content="q", id="h-1"),
            AIMessage(content="", id="m-mid", tool_calls=[_tc("")]),
            HumanMessage(content="next", id="h-2"),
        ]
        synthetic = _synthetic_tc_id("m-mid", 0)
        result1 = await _build_node(fake)({"messages": list(channel1)})
        channel2 = _reducer()[0](channel1, result1["messages"])
        # Exactly ONE stub answering the synthetic, persisted at the
        # channel END (non-adjacent — the mid-history steady state).
        stubs = _answers(channel2, synthetic)
        assert len(stubs) == 1, (
            "exactly one stub is persisted for the synthetic id"
        )
        h2 = next(m for m in channel2 if getattr(m, "id", None) == "h-2")
        assert channel2.index(stubs[0]) > channel2.index(h2), (
            "the persisted stub sits at the channel end (non-adjacent to "
            "the mid-history declaration)"
        )
        # Dispatch 2: the probe re-flags (non-adjacent) ⇒ the heal is NOT
        # empty — but move-not-mint MOVES the existing stub instead of
        # minting a second one.
        result2 = await _build_node(fake)({"messages": _clone_channel(channel2)})
        wire2 = fake.received[-1]
        assert _answers(wire2, synthetic), "the wire stays answered"
        assert len(_answers(wire2, synthetic)) == 1, (
            "move-not-mint: exactly one result per declared id on the wire"
        )
        declared2 = [
            e.get("id")
            for m in wire2
            if isinstance(m, AIMessage)
            for e in (getattr(m, "tool_calls", None) or [])
        ]
        assert synthetic in declared2 and all(declared2), (
            "the synthetic is STABLE across dispatches (no second mint)"
        )
        channel3 = _reducer()[0](channel2, result2["messages"])
        assert len(_answers(channel3, synthetic)) == 1, (
            "EXACTLY ONE stub is ever persisted (no second stub appended)"
        )
