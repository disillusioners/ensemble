"""Unit tests: ``"empress_lovely_care"`` is a recognised context kind in
``daemon.persistence._messages_have_context_block``.

Mirrors ``tests/unit/test_project_scope_guide_context_kind.py``.
"""

from __future__ import annotations

import inspect

import pytest
from langchain_core.messages import HumanMessage

from daemon.persistence import _messages_have_context_block


def test_empress_lovely_care_in_context_kinds_frozenset():
    source = inspect.getsource(_messages_have_context_block)
    assert '"empress_lovely_care"' in source, (
        "_CONTEXT_KINDS must include 'empress_lovely_care'"
    )


def test_messages_have_context_block_recognises_empress_lovely_care():
    msg = HumanMessage(
        content="[SYSTEM CONTEXT: Empress_Lovely_Care]\n\nbody",
        id="empress-1",
        additional_kwargs={
            "injected_message": True,
            "context_kind": "empress_lovely_care",
        },
    )
    assert _messages_have_context_block([msg]) is True
    assert _messages_have_context_block([]) is False
    user_msg = HumanMessage(content="hello", id="user-1")
    assert _messages_have_context_block([user_msg]) is False


def test_messages_have_context_block_negative_for_unknown_kind():
    msg = HumanMessage(
        content="x",
        id="x",
        additional_kwargs={"injected_message": True, "context_kind": "agent_context"},
    )
    assert _messages_have_context_block([msg]) is False
