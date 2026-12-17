"""P4 round-trip pins — U5 (add_messages REPLACE preserves position) and
R5 (message ``.id`` survives a checkpoint round-trip).

Lane: ``feature/tool-pairing-empty-id`` (P4's mutation rows U5 / R5 pins).
"""

from __future__ import annotations

from tests.helpers.checkpoint_prune_pg import evict_langgraph_mocks, restore_langgraph_mocks


def _reducer():
    saved = evict_langgraph_mocks()
    try:
        from langgraph.graph.message import add_messages
        return add_messages
    finally:
        restore_langgraph_mocks(saved)


def test_add_messages_replace_preserves_position():
    """U5 — a replacement message with an existing id overwrites IN PLACE
    (position preserved), not appended at the tail. Fail loud if the
    installed langgraph differs.
    """
    add_messages = _reducer()
    from langchain_core.messages import HumanMessage

    base = [
        HumanMessage(content="one", id="m1"),
        HumanMessage(content="two", id="m2"),
        HumanMessage(content="three", id="m3"),
    ]
    replacement = HumanMessage(content="TWO-NEW", id="m2")
    merged = add_messages(base, [replacement])

    assert [m.id for m in merged] == ["m1", "m2", "m3"], (
        f"add_messages did NOT preserve position on replace: "
        f"{[m.id for m in merged]!r}"
    )
    assert merged[1].content == "TWO-NEW", (
        f"replacement content not applied in place: {merged[1].content!r}"
    )


def test_message_id_preserved_across_checkpoint_roundtrip():
    """R5 — a message ``.id`` (incl. a synthetic ``call_<24hex>`` id)
    survives a real checkpoint serialize → commit → read-back, so the
    synthetic id stays stable across dispatches. Fail loud if the
    installed behaviour differs.
    """
    saved = evict_langgraph_mocks()
    try:
        from langgraph.checkpoint.memory import MemorySaver
        from langgraph.graph import StateGraph, MessagesState, START, END
        from langchain_core.messages import AIMessage, HumanMessage

        synth_id = "call_" + "a" * 24

        def node(state):
            return {
                "messages": [
                    AIMessage(
                        content="hi",
                        id="resp-1",
                        tool_calls=[
                            {
                                "id": synth_id,
                                "name": "tool",
                                "args": {},
                                "type": "tool_call",
                            }
                        ],
                    )
                ]
            }

        graph = StateGraph(MessagesState)
        graph.add_node("n", node)
        graph.add_edge(START, "n")
        graph.add_edge("n", END)
        app = graph.compile(checkpointer=MemorySaver())
        cfg = {"configurable": {"thread_id": "rt-1"}}
        app.invoke({"messages": [HumanMessage(content="hi", id="u1")]}, config=cfg)
        st = app.get_state(cfg)

        ids = [m.id for m in st.values["messages"]]
        assert "u1" in ids and "resp-1" in ids, (
            f"message .id not preserved across checkpoint round-trip: {ids!r}"
        )
        tc_ids = []
        for m in st.values["messages"]:
            if isinstance(m, AIMessage):
                tc_ids.extend(tc.get("id") for tc in (m.tool_calls or []))
        assert synth_id in tc_ids, (
            f"synthetic tool_call id not preserved across checkpoint "
            f"round-trip: {tc_ids!r}"
        )
    finally:
        restore_langgraph_mocks(saved)
