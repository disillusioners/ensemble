"""W5 defensive belt pin — an empty message list must never reach
``current_llm.invoke`` (leader ruling W5: "never invoke an empty list").

Lane: ``feature/tool-pairing-empty-id`` (cleanup round; mutation row M54).
"""

from __future__ import annotations

import pytest

from daemon.graph import _refuse_empty_messages


def test_empty_list_raises_value_error_naming_site():
    with pytest.raises(ValueError) as exc:
        _refuse_empty_messages([], "daemon/graph.py:3945")
    assert "daemon/graph.py:3945" in str(exc.value)


def test_none_raises_value_error():
    with pytest.raises(ValueError):
        _refuse_empty_messages(None, "site-x")


def test_non_empty_list_returned_unchanged():
    msgs = ["a", "b"]
    out = _refuse_empty_messages(msgs, "site-y")
    assert out is msgs
    assert out == ["a", "b"]


def test_aliases_resolve_to_same_helper():
    from daemon.graph import (
        _refuse_empty_message_list,
        _require_non_empty_messages,
        _assert_non_empty_messages,
    )
    assert _refuse_empty_message_list is _refuse_empty_messages
    assert _require_non_empty_messages is _refuse_empty_messages
    assert _assert_non_empty_messages is _refuse_empty_messages
