"""P4 fails-at-base proof — empty ``tool_call`` id never reaches the
outgoing payload (M18).

Lane: ``feature/tool-pairing-empty-id`` (P4's mutation row M18).

This file is NEW on purpose: ``test_full_history_heal.py`` and
``test_tool_pairing_original_symptom.py`` stay byte-identical (T-16 corpus).

WHAT IS UNDER TEST
------------------
A history carrying one ``id=""`` tool call plus one valid ``id="call_abc"``
call, run through ``daemon.graph._ensure_full_history_pairing``. At base
the falsy id is invisible to the pairing machinery, so it survives into
the outgoing payload (RED). At the tip the S1 pre-step re-ids it, so
every declared id is non-empty, every declared id has exactly one
``ToolMessage`` in its adjacent block, and exactly one result per declared
id exists anywhere in the payload (B7 arity). The wire shape (via
``langchain_openai.chat_models.base._convert_message_to_dict``) carries
the same invariants.

Three shapes are asserted (v6, B6):
  1. "empty id in ``tool_calls`` only" — well-formed-args empty id
     (the shape langchain-openai actually produces);
  2. Shape A — invalid-only (malformed args);
  3. Shape B — id present in BOTH fields.
"""

from __future__ import annotations

import pytest
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

# Wire symbol — a missing symbol FAILS the test (U13/D25), never skip.
try:
    from langchain_openai.chat_models.base import _convert_message_to_dict as _CONVERT
except Exception as _exc:  # pragma: no cover - import-time guard
    _CONVERT = None
    _CONVERT_IMPORT_ERROR = _exc
else:
    _CONVERT_IMPORT_ERROR = None

from daemon.graph import _ensure_full_history_pairing


def _require_convert():
    if _CONVERT is None:
        raise AssertionError(
            "required symbol langchain_openai.chat_models.base."
            "_convert_message_to_dict is missing: "
            f"{_CONVERT_IMPORT_ERROR!r}"
        )
    return _CONVERT


def _tc(tc_id, name="tool"):
    return {"id": tc_id, "name": name, "args": {"x": 1}, "type": "tool_call"}


def _itc(tc_id, name="tool"):
    return {
        "id": tc_id,
        "name": name,
        "args": "{not json",
        "type": "invalid_tool_call",
    }


def _tm(tc_id, content="result", msg_id="tm-abc"):
    return ToolMessage(content=content, tool_call_id=tc_id, name="tool", id=msg_id)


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


def _history(shape):
    if shape == "tool_calls_only":
        ai = AIMessage(
            content="",
            id="ai-1",
            tool_calls=[_tc("", "tool"), _tc("call_abc", "tool")],
            invalid_tool_calls=[],
        )
    elif shape == "shape_a":
        ai = AIMessage(
            content="",
            id="ai-1",
            tool_calls=[],
            invalid_tool_calls=[_itc("", "tool"), _itc("call_abc", "tool")],
        )
    elif shape == "shape_b":
        ai = AIMessage(
            content="",
            id="ai-1",
            tool_calls=[_tc("", "tool"), _tc("call_abc", "tool")],
            invalid_tool_calls=[_itc("", "tool"), _itc("call_abc", "tool")],
        )
    else:
        raise ValueError(shape)
    return [SystemMessage(content="sys"), ai, _tm("call_abc")]


@pytest.fixture(autouse=True)
def sw1_on(monkeypatch):
    import daemon.config as config_module

    monkeypatch.setattr(
        config_module,
        "get_tool_pairing_reid_empty_ids_enabled",
        lambda: True,
        raising=False,
    )


SHAPES = ["tool_calls_only", "shape_a", "shape_b"]


class TestReidFailsAtBase:
    @pytest.mark.parametrize("shape", SHAPES)
    def test_outgoing_payload_has_no_empty_tool_call_ids(self, shape):
        msgs = _history(shape)
        report = _ensure_full_history_pairing(msgs)
        declared = _declared_ids(msgs)
        assert all(isinstance(i, str) and i.strip() != "" for i in declared), (
            f"empty declared id reached the outgoing payload: {declared!r}"
        )
        # adjacent block arity
        for m in msgs:
            if not isinstance(m, AIMessage):
                continue
            # find index
        # check each AIMessage's adjacent contiguous ToolMessage block
        for idx, m in enumerate(msgs):
            if not isinstance(m, AIMessage):
                continue
            block = []
            j = idx + 1
            while j < len(msgs) and isinstance(msgs[j], ToolMessage):
                block.append(msgs[j])
                j += 1
            for d in _declared_ids([m]):
                cnt = sum(1 for t in block if getattr(t, "tool_call_id", None) == d)
                assert cnt == 1, (
                    f"expected exactly one ToolMessage for {d!r} in adjacent "
                    f"block, got {cnt}: {[getattr(t,'tool_call_id',None) for t in block]!r}"
                )

    @pytest.mark.parametrize("shape", SHAPES)
    def test_exactly_one_result_per_declared_id(self, shape):
        msgs = _history(shape)
        _ensure_full_history_pairing(msgs)
        declared = _declared_ids(msgs)
        for d in declared:
            cnt = sum(
                1 for m in msgs
                if isinstance(m, ToolMessage) and getattr(m, "tool_call_id", None) == d
            )
            assert cnt == 1, (
                f"expected exactly one result per declared id {d!r}, got {cnt}"
            )

    @pytest.mark.parametrize("shape", SHAPES)
    def test_wire_shape_has_no_empty_tool_call_ids(self, shape):
        convert = _require_convert()
        msgs = _history(shape)
        _ensure_full_history_pairing(msgs)
        wire_ids = []
        for m in msgs:
            d = convert(m)
            tcs = d.get("tool_calls") or []
            for tc in tcs:
                tid = tc.get("id")
                assert isinstance(tid, str) and tid.strip() != "", (
                    f"empty wire tool_call id: {tc!r}"
                )
                wire_ids.append(tid)
            if d.get("role") == "tool":
                tcid = d.get("tool_call_id")
                assert isinstance(tcid, str) and tcid.strip() != "", (
                    f"empty wire tool_call_id: {d!r}"
                )
        for wid in wire_ids:
            cnt = sum(
                1 for m in msgs
                for d in [convert(m)]
                if d.get("role") == "tool" and d.get("tool_call_id") == wid
            )
            assert cnt == 1, (
                f"expected exactly one wire tool message for {wid!r}, got {cnt}"
            )
