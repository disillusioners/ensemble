"""W5 pin — an all-ToolMessage payload must NEVER be emptied by the heal.

Lane: ``feature/tool-pairing-empty-id`` (warnings-fix round; mutation row
M49 — ``test-plan.md`` §2).

WHAT IS UNDER TEST
------------------
L1b (SW1-gated) flags ANY ``ToolMessage`` whose ``tool_call_id`` is falsy
and routes the payload into ``validate_and_heal_messages``. For an
ALL-``ToolMessage`` payload there is no ``AIMessage``: no declared id, no
re-id provenance, so the S1 pre-step's only possible action there is the
(y) stray-drop — and when EVERY TM is a stray falsy-id TM, the drop
empties the payload entirely (``messages.clear()`` ⇒ the caller's
``current_llm.invoke([])``) — a NEW reach since L1b routes it into the
heal.

The fix: the S1 pre-step is SKIPPED when the payload carries no
``AIMessage`` (the orphan-removal leg already carries the same
``has_any_aimessage`` guard and preserves the at-least-one-message
contract). The heal keeps every message.

MUTATION NOTE (for P4): mutation M49 (remove the no-AIMessage guard ⇒
the pre-step runs on the all-TM payload) ⇒ RED: the payload is emptied
(``assert messages`` fails on an empty list).
"""

from __future__ import annotations

from langchain_core.messages import ToolMessage

from daemon.tool_pairing_history import validate_and_heal_messages


def _stray_tm(i: int) -> ToolMessage:
    """A stray falsy-id ToolMessage (L1b's exact flag shape)."""
    return ToolMessage(content=f"orphan {i}", tool_call_id="", id=f"stray-{i}")


def test_all_tool_message_payload_never_emptied():
    """W5 — an all-ToolMessage payload heals to ITSELF, never to ``[]``.

    Mutation M49 (drop the no-AIMessage pre-step guard) ⇒ RED: every
    stray falsy-id TM is (y)-dropped and the payload reaches
    ``invoke([])`` (``messages == []``).
    """
    messages = [_stray_tm(0), _stray_tm(1)]
    report = validate_and_heal_messages(messages, instance_short="w5-pin")

    # The payload is NEVER emptied.
    assert messages, "an all-ToolMessage payload must never be emptied"
    assert len(messages) == 2
    assert [getattr(m, "tool_call_id", None) for m in messages] == ["", ""]
    # Nothing was synthesized / orphan-removed / stray-dropped either.
    assert not report.synthesized
    assert not report.removed_orphan_indices
    assert not report.dropped_stray_ids


def test_single_stray_tool_message_payload_never_emptied():
    """W5 — the single-message degenerate case (the at-least-one-message
    contract callers like ``emergency_truncate`` rely on)."""
    messages = [_stray_tm(0)]
    report = validate_and_heal_messages(messages, instance_short="w5-pin")

    assert messages == [messages[0]] or len(messages) == 1
    assert len(messages) == 1
    assert getattr(messages[0], "tool_call_id", None) == ""
    assert not report.synthesized
    assert not report.dropped_stray_ids


def test_mixed_payload_still_heals_strays_when_aimessage_present():
    """W5 does not over-block: with an AIMessage present the pre-step
    still runs and the (y) stray-drop still fires for a stray falsy-id TM
    that nothing can absorb (M42's GREEN twin shape)."""
    from langchain_core.messages import AIMessage

    ai = AIMessage(
        content="",
        id="ai-1",
        tool_calls=[
            {"id": "call_a", "name": "tool", "args": {"x": 1}, "type": "tool_call"}
        ],
    )
    answered = ToolMessage(
        content="ok", tool_call_id="call_a", name="tool", id="tm-a"
    )
    stray = ToolMessage(content="stray", tool_call_id="", id="stray-0")
    messages = [ai, answered, stray]

    report = validate_and_heal_messages(messages, instance_short="w5-pin")

    # The AIMessage survives; the unabsorbable stray is (y)-dropped.
    assert any(isinstance(m, AIMessage) for m in messages)
    assert stray not in messages
    assert report.dropped_stray_ids
    assert len(messages) == 2
