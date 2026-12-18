"""Integration tests for the P3 bare-APIError channel (M26/M27/M28)."""

import threading
from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

import openai

from daemon.llm_error_classifier import ToolPairingInvalidError, _matches_pairing_family


class _BareFakeLLM:
    ALWAYS_REJECT = "always_reject"
    FAIL_ONCE = "fail_once"

    def __init__(self, mode):
        self.mode = mode
        self.invocations = 0
        self.received = []
        self._lock = threading.Lock()

    def invoke(self, messages, **kwargs):
        with self._lock:
            self.invocations += 1
            seq = self.invocations
            self.received.append(list(messages))
        if self.mode == self.ALWAYS_REJECT or (self.mode == self.FAIL_ONCE and seq == 1):
            req = MagicMock()
            raise openai.APIError(
                message="duplicate tool call id: x",
                request=req,
                body={"error": {"message": "duplicate tool call id: x", "code": 2013}},
            )
        return AIMessage(content="OK (bare accept)", id=f"bare-accept-{seq}")


def _build_agent_node(fake, thread_id):
    from daemon.graph import classify_llm_errors, create_agent_node

    wrapped = classify_llm_errors(fake)
    config = {"configurable": {"thread_id": thread_id}}
    return create_agent_node(
        wrapped,
        system_prompt="You are helpful (bare mock).",
        compactor=None,
        graph_ref=[None],
        config=config,
        llm_config={"model": "gpt-4o"},
    )


def _poisoned_history():
    from tests.integration.test_tool_pairing_original_symptom import _build_poisoned_history

    return _build_poisoned_history()


@pytest.mark.asyncio
async def test_bare_apierror_reaches_pairing_match():
    state = _poisoned_history()
    fake = _BareFakeLLM(_BareFakeLLM.FAIL_ONCE)
    node = _build_agent_node(fake, "bare-s3")
    result = await node({"messages": state})
    assert fake.invocations == 2
    assert "OK (bare accept)" in str(result)


@pytest.mark.asyncio
async def test_new_signature_triggers_w2_heal_once():
    state = _poisoned_history()
    fake = _BareFakeLLM(_BareFakeLLM.FAIL_ONCE)
    node = _build_agent_node(fake, "bare-heal")
    result = await node({"messages": state})
    assert fake.invocations == 2


@pytest.mark.asyncio
async def test_signature_switch_off_restores_terminal_reraise(monkeypatch):
    """M27 (SW2 kill-switch, §5.3 mechanism 2 + non-vacuity) — TWO legs,
    each with the EXACT expected exception (the old loose
    ``pytest.raises(Exception)`` passed regardless of whether the gated
    family/raise fired, so the gate-break mutation was unobservable):

    OFF leg (the cached getter monkeypatched to False, gate intact): the
    pairing check must NOT fire — the bare ``openai.APIError`` channel
    takes today's terminal re-raise, so the node surfaces the RAW
    ``openai.APIError``. Under the code-level gate-break mutation the
    family/raise fires with the switch off and THIS leg is RED
    (ToolPairingInvalidError is raised instead).

    ON-state leg (the switch genuinely on): the family signature fires,
    the W2 heal-once retry runs, and the node surfaces
    ``ToolPairingInvalidError`` after the second rejection.
    """
    import daemon.config as cfg

    # ---- OFF leg: SW2 monkeypatched False, gate intact ----
    monkeypatch.setattr(
        cfg, "get_tool_pairing_signature_family_enabled", lambda: False
    )
    state = _poisoned_history()
    fake = _BareFakeLLM(_BareFakeLLM.ALWAYS_REJECT)
    node = _build_agent_node(fake, "bare-off")
    with pytest.raises(openai.APIError) as exc_info:
        await node({"messages": state})
    assert not isinstance(exc_info.value, ToolPairingInvalidError), (
        "M27 OFF leg: the SW2-gated family/raise fired with the switch off"
    )
    assert fake.invocations == 1, (
        "M27 OFF leg: a pairing-shaped retry fired with the switch off "
        f"({fake.invocations} invocations)"
    )

    # ---- ON-state leg: SW2 genuinely on ----
    monkeypatch.setattr(
        cfg, "get_tool_pairing_signature_family_enabled", lambda: True
    )
    state_on = _poisoned_history()
    fake_on = _BareFakeLLM(_BareFakeLLM.ALWAYS_REJECT)
    node_on = _build_agent_node(fake_on, "bare-on")
    with pytest.raises(ToolPairingInvalidError):
        await node_on({"messages": state_on})
    assert fake_on.invocations == 2, (
        f"M27 ON leg: expected the W2 heal-once retry "
        f"(2 invocations), got {fake_on.invocations}"
    )


@pytest.mark.asyncio
async def test_harvest_warn_bounded_redacted_no_args(caplog, monkeypatch):
    import logging

    HARVEST_MARKER = "[LLM] Tool-pairing harvest (unmatched tool-ish body): "

    # Directly exercise the classifier path by invoking a wrapped fake that
    # raises an unmatched tool-ish body.
    class _HarvestFake:
        def invoke(self, messages, **kwargs):
            req = MagicMock()
            raise openai.APIError(
                message="tool result foo",
                request=req,
                body={"error": {"message": "secret sk-abcdefghijklmnopqrstuvwxyz tool result foo", "code": None}},
            )

    from daemon.llm_error_classifier import classify_llm_errors

    wrapped = classify_llm_errors(_HarvestFake())
    with caplog.at_level(logging.WARNING):
        try:
            wrapped.invoke([HumanMessage(content="hi")])
        except Exception:
            pass
    # Exact harvest WARN marker emitted by the classifier.
    joined = "\n".join(r.message for r in caplog.records)
    assert HARVEST_MARKER in joined, (
        f"exact harvest WARN marker missing: {joined!r}"
    )
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in joined

    # Absence for a non-tool-ish body.
    caplog.clear()
    class _NonToolFake:
        def invoke(self, messages, **kwargs):
            req = MagicMock()
            raise openai.APIError(
                message="plain failure",
                request=req,
                body={"error": {"message": "secret sk-abcdefghijklmnopqrstuvwxyz plain failure", "code": None}},
            )

    wrapped2 = classify_llm_errors(_NonToolFake())
    with caplog.at_level(logging.WARNING):
        try:
            wrapped2.invoke([HumanMessage(content="hi")])
        except Exception:
            pass
    joined2 = "\n".join(r.message for r in caplog.records)
    assert HARVEST_MARKER not in joined2, (
        f"harvest WARN must be absent for non-tool-ish body: {joined2!r}"
    )

    # Presence under SW2=0 (harvest is ungated).
    caplog.clear()
    import daemon.config as _cfg

    monkeypatch.setattr(_cfg, "get_tool_pairing_signature_family_enabled", lambda: False)
    wrapped3 = classify_llm_errors(_HarvestFake())
    with caplog.at_level(logging.WARNING):
        try:
            wrapped3.invoke([HumanMessage(content="hi")])
        except Exception:
            pass
    joined3 = "\n".join(r.message for r in caplog.records)
    assert HARVEST_MARKER in joined3, (
        f"harvest WARN must be present even with SW2=0: {joined3!r}"
    )
