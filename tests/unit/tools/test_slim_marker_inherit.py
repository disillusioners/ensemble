"""Unit pins: the QW1 slim-docstring marker survives a StructuredTool rebuild.

``_rebuild_structured_tool`` reconstructs a tool via
``StructuredTool.from_function`` (which drops custom attributes) and then
restores exactly the names in ``_TOOL_INHERITED_ATTRS``. ``_slim_doc_target``
is the opt-in marker consumed by ``_schema_registry._full_doc_for``: without
it a rebuilt tool keeps ``_full_doc_`` but silently loses the
``ENSEMBLE_SLIM_TOOL_DOCSTRINGS=0`` kill-switch restore. These tests pin the
inheritance and its boundary (no marker in, no marker out).
"""

from __future__ import annotations

from langchain_core.tools import StructuredTool

from daemon.tools._schema_registry import _full_doc_for
from daemon.tools.instance import _TOOL_INHERITED_ATTRS, _rebuild_structured_tool


def _impl(x: int) -> int:
    """slim desc"""
    return x


async def _wrapped(x: int) -> int:
    return x


def _make_tool(name: str) -> StructuredTool:
    return StructuredTool.from_function(
        func=_impl, name=name, description="slim desc"
    )


def test_inherited_attrs_contains_slim_marker() -> None:
    assert "_slim_doc_target" in _TOOL_INHERITED_ATTRS
    # The pre-existing names must remain (regression guard on the tuple).
    assert "_tool_category" in _TOOL_INHERITED_ATTRS
    assert "_tool_category_first_party" in _TOOL_INHERITED_ATTRS
    assert "_full_doc_" in _TOOL_INHERITED_ATTRS


def test_rebuild_preserves_marker_and_full_doc() -> None:
    t = _make_tool("synthetic_slim_tool")
    t._full_doc_ = "FULL DOC for synthetic_slim_tool."
    t._slim_doc_target = True
    t._tool_category = "filesystem"

    rebuilt = _rebuild_structured_tool(t, _wrapped)

    assert rebuilt is not t
    assert getattr(rebuilt, "_full_doc_", None) == t._full_doc_
    assert getattr(rebuilt, "_slim_doc_target", False) is True
    assert getattr(rebuilt, "_tool_category", None) == "filesystem"
    # The marker is what makes the kill switch restore the full doc.
    assert _full_doc_for(rebuilt) == t._full_doc_


def test_rebuild_without_marker_does_not_gain_one() -> None:
    t = _make_tool("synthetic_plain_tool")
    t._full_doc_ = "FULL DOC for synthetic_plain_tool."
    assert not hasattr(t, "_slim_doc_target")

    rebuilt = _rebuild_structured_tool(t, _wrapped)

    assert not hasattr(rebuilt, "_slim_doc_target")
    assert getattr(rebuilt, "_full_doc_", None) == t._full_doc_
    # No marker => not a swap target => the kill switch leaves it alone.
    assert _full_doc_for(rebuilt) is None
