"""P4 integration harness — graph-level persistence + choke-point pins.

Lane: ``feature/tool-pairing-empty-id`` (P4's mutation rows M12D, M13,
M29, M35 — ``test-plan.md`` §2/§3).

This file is NEW on purpose: ``test_tool_pairing_original_symptom.py`` stays
byte-identical (T-16 corpus). Reuses the harness pattern at
``tests/integration/test_tool_pairing_original_symptom.py:11-16``.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

import openai

from daemon.tool_pairing_history import (
    _synthetic_tc_id,
    _tc_id_from_entry,
)

# Reuse helpers from the P2 file by importing the module.
from tests.integration.test_tool_pairing_w2_reid_predicate import (
    _ScriptedLLM,
    _PayloadMutatingLLM,
    _build_node,
    _reducer,
    _find_ai,
    _answers,
    _tc,
    _tm,
    _pairing_invalid_error,
    _cle_error,
)


def _declared_ids(msgs):
    out = []
    for m in msgs:
        if not isinstance(m, AIMessage):
            continue
        for field in ("tool_calls", "invalid_tool_calls"):
            for entry in (getattr(m, field, None) or []):
                if isinstance(entry, dict):
                    out.append(entry.get("id"))
                else:
                    out.append(getattr(entry, "id", None))
    return out


# ---------------------------------------------------------------------------
# M12D — W1 persists re-id via C2 upsert
# ---------------------------------------------------------------------------


class TestW1PersistsReidViaC2Upsert:
    @pytest.mark.asyncio
    async def test_w1_persists_reid_via_c2_upsert(self):
        fake = _ScriptedLLM()
        state = [
            HumanMessage(content="hi", id="h-1"),
            AIMessage(content="", id="m-phantom", tool_calls=[_tc("")]),
            HumanMessage(content="next", id="h-2"),
        ]
        node = _build_node(fake)
        result = await node({"messages": state})
        synthetic = _synthetic_tc_id("m-phantom", 0)
        carried = _find_ai(result["messages"], "m-phantom")
        assert carried is not None, "M12D: re-id'd AIMessage must ride C2 return"
        assert carried.tool_calls[0]["id"] == synthetic
        # upsert in place via the checkpoint reducer
        add_messages, _ = _reducer()
        channel = list(state)
        merged = add_messages(channel, result["messages"])
        # exactly one AIMessage with id m-phantom
        matches = [m for m in merged if isinstance(m, AIMessage) and getattr(m, "id", None) == "m-phantom"]
        assert len(matches) == 1, (
            f"M12D: expected exactly one upserted AIMessage m-phantom, "
            f"got {len(matches)}"
        )
        assert matches[0].tool_calls[0]["id"] == synthetic
        # no duplicate appended
        assert sum(1 for m in merged if isinstance(m, AIMessage) and getattr(m, "id", None) == "m-phantom") == 1


# ---------------------------------------------------------------------------
# M13 — pre-terminal site receives sanitized payload
# ---------------------------------------------------------------------------


class TestPreterminalSiteReceivesSanitizedPayload:
    @pytest.mark.asyncio
    async def test_preterminal_site_receives_sanitized_payload(self, monkeypatch):
        from daemon.config import _reset_symptom_repair_ladder_for_tests
        from daemon.graph import create_agent_node
        from daemon.response_validation import LLMResponseValidationError
        from daemon.services.symptom_repair_engine import SymptomRepairEngine
        from tests.helpers.symptom_repair import ok_summarizer

        monkeypatch.setenv("ENSEMBLE_SYMPTOM_REPAIR_LADDER", "1")
        _reset_symptom_repair_ladder_for_tests()
        monkeypatch.setattr(
            SymptomRepairEngine, "_summarize", staticmethod(ok_summarizer)
        )

        class _Provider:
            def __init__(self):
                self.calls = []
                self._seq = 0

            def invoke(self, messages):
                self.calls.append(list(messages))
                self._seq += 1
                if self._seq == 1:
                    raise LLMResponseValidationError(
                        "truncated response",
                        response=AIMessage(
                            content="partial",
                            response_metadata={"finish_reason": "length"},
                            id="trunc-1",
                        ),
                    )
                return AIMessage(content="post-surgery healed", id="post-2")

        provider = _Provider()
        # seed state with a falsy-id phantom so the heal at the I5 site
        # is exercised on the re-invoke payload.
        state = [
            HumanMessage(content="hi", id="h-1"),
            AIMessage(content="", id="m-phantom", tool_calls=[_tc("")]),
        ]
        config = {"configurable": {"thread_id": "test-preterminal-sanitized"}}
        agent_node = create_agent_node(
            provider,
            system_prompt="You are helpful.",
            compactor=None,
            graph_ref=[None],
            config=config,
            llm_config={"model": "gpt-4o"},
        )

        # Need the falsy-id phantom to ride the messages; inject via state.
        result = await agent_node({"messages": state})

        # The re-invoke (2nd call) payload must contain zero falsy ids.
        assert len(provider.calls) >= 2, (
            f"expected pre-terminal re-invoke, got {len(provider.calls)} calls"
        )
        reinvoked_payload = provider.calls[-1]
        assert not any(
            (isinstance(e, dict) and (e.get("id") in ("", None)))
            for m in reinvoked_payload
            if isinstance(m, AIMessage)
            for e in (m.tool_calls or []) + (m.invalid_tool_calls or [])
        ), "M13: falsy id reached the pre-terminal re-invoke payload"
        # declared ids non-empty
        declared = _declared_ids(reinvoked_payload)
        assert all(isinstance(i, str) and i.strip() != "" for i in declared), (
            f"M13: empty declared id in pre-terminal payload: {declared!r}"
        )


# ---------------------------------------------------------------------------
# M29 — B8 pin: CLE → compaction → C2 no absent-id ValueError
# ---------------------------------------------------------------------------


class TestCleCompactionC2ReturnNoAbsentIdValueError:
    @pytest.mark.asyncio
    async def test_cle_compaction_c2_return_has_no_absent_id_valueerror(self):
        # Reuse P2 convergence case (a): CLE then pairing error, with a
        # compactor. Assert no ValueError and persistence still happened.
        from tests.integration.test_tool_pairing_w2_reid_predicate import _compact_dispatch

        compacted = [
            HumanMessage(content="q", id="h-1"),
            AIMessage(content="", id="m-1", tool_calls=[_tc("")]),
        ]
        first_channel = [
            HumanMessage(content="q", id="h-1"),
            AIMessage(content="", id="m-1", tool_calls=[_tc("")]),
        ]
        fake = _ScriptedLLM(script=[_cle_error(), _pairing_invalid_error()])
        # Should not raise ValueError (absent-id RemoveMessage).
        result = await _compact_dispatch(fake, compacted=compacted, first_channel=first_channel)
        assert result is not None
        assert "messages" in result
        assert len(result["messages"]) >= 1


# ---------------------------------------------------------------------------
# M35 — (i)-branch TM persists via C2 upsert
# ---------------------------------------------------------------------------


class TestReidBranchToolMessagePersistsViaC2Upsert:
    @pytest.mark.asyncio
    async def test_reid_branch_tool_message_persists_via_c2_upsert(self):
        # Payload-mutating fake: falsy entry alive at W2-heal time.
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
        carried_tm = next(
            (
                m
                for m in result["messages"]
                if isinstance(m, ToolMessage)
                and getattr(m, "id", None) == "tm-w2fake"
            ),
            None,
        )
        assert carried_tm is not None, "M35: (i)-branch TM must ride C2 return"
        assert carried_tm.tool_call_id == synthetic
        # upsert in place via reducer
        add_messages, _ = _reducer()
        channel = [HumanMessage(content="hi", id="h-1")]
        merged = add_messages(channel, result["messages"])
        tms = [m for m in merged if isinstance(m, ToolMessage) and getattr(m, "id", None) == "tm-w2fake"]
        assert len(tms) == 1, (
            f"M35: expected exactly one upserted TM tm-w2fake, got {len(tms)}"
        )
        assert tms[0].tool_call_id == synthetic
