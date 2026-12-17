"""W5 defensive belt pin — an empty message list must never reach
``current_llm.invoke`` (leader ruling W5: "never invoke an empty list").

Lane: ``feature/tool-pairing-empty-id`` (cleanup round; mutation row M54;
Y5a — the SELF-MEASURED site; G4 — the source-level invoke/belt pairing
pin; G5 — the dead aliases are gone).

WHAT IS UNDER TEST
------------------
``daemon.graph._refuse_empty_messages`` — the belt that refuses an empty
payload loudly before every ``current_llm.invoke``.

  * **Y5a** — the site the belt reports is SELF-MEASURED: it is the
    CALLER's own file and source line, read from the calling frame. The
    five production call sites hand the belt NO literal (a literal goes
    stale the moment the file moves — the M54 row cited lines that had
    already drifted).
  * **G4** — every ``current_llm.invoke`` in ``daemon/graph.py`` is
    IMMEDIATELY preceded (previous sibling statement in the same body)
    by a belt call. Deleting one belt call REDs this pin.
  * **G5** — the six dead aliases of the helper
    (``_refuse_empty_message_list`` and friends) are DELETED: nothing
    imported them, so they were dead surface that invited a second
    name for the same guard.

MUTATION NOTE (for P4): mutation M54 (neutralize
``_refuse_empty_messages`` — the helper returns the list without
raising) ⇒ RED: ``Failed: DID NOT RAISE <class 'ValueError'>``.
"""

from __future__ import annotations

import ast
import linecache
import os

import pytest

from daemon.graph import _refuse_empty_messages


# ---------------------------------------------------------------------------
# Helpers — the source-level pins read ``daemon/graph.py`` itself
# ---------------------------------------------------------------------------


def _graph_source() -> str:
    """The SOURCE of the imported ``daemon.graph`` module.

    Resolved from the imported module's own ``__file__`` — never from a
    HOME-derived or otherwise live-shaped path.
    """
    import daemon.graph as graph_module

    path = graph_module.__file__
    assert path and os.path.exists(path), f"daemon.graph source not found: {path!r}"
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _is_belt_call(node) -> bool:
    """True iff ``node`` is a call to ``_refuse_empty_messages``."""
    if not isinstance(node, ast.Expr):
        return False
    call = node.value
    if not isinstance(call, ast.Call):
        return False
    func = call.func
    name = getattr(func, "id", None) or getattr(func, "attr", None)
    return name == "_refuse_empty_messages"


def _is_current_llm_invoke_call(node) -> bool:
    """True iff ``node`` is a ``current_llm.invoke(...)`` call."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    return (
        isinstance(func, ast.Attribute)
        and func.attr == "invoke"
        and isinstance(func.value, ast.Name)
        and func.value.id == "current_llm"
    )


def _invoke_statements(tree) -> list:
    """The INNERMOST statement that holds each ``current_llm.invoke``.

    A nested scope (``def`` / ``async def`` / ``class`` body) is not part
    of the statement that declares it, and an enclosing ``try``/``if`` is
    not the statement that HOLDS the call — the innermost enclosing
    statement is the one the belt must precede.
    """
    found: list = []

    def visit(node, current_stmt):
        for child in ast.iter_child_nodes(node):
            if _is_current_llm_invoke_call(child):
                if current_stmt is not None:
                    found.append(current_stmt)
                continue
            new_stmt = child if isinstance(child, ast.stmt) else current_stmt
            visit(child, new_stmt)

    visit(tree, None)
    return found


def _previous_siblings(tree) -> dict:
    """``id(statement) -> its previous sibling statement`` (or ``None``).

    Every statement LIST of the tree is walked — ``body``, ``orelse``
    and ``finalbody`` alike (the ``else:`` branch of an if/elif chain is
    an ``orelse`` list, and the production invoke sites live in one).
    """
    mapping: dict = {}

    def walk(node):
        for _field, value in ast.iter_fields(node):
            if (
                isinstance(value, list)
                and value
                and all(isinstance(item, ast.stmt) for item in value)
            ):
                previous = None
                for stmt in value:
                    mapping[id(stmt)] = previous
                    previous = stmt
        for child in ast.iter_child_nodes(node):
            walk(child)

    walk(tree)
    return mapping


def _belt_calls(tree) -> list:
    """Every ``_refuse_empty_messages(...)`` CALL node in the tree."""
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = getattr(func, "id", None) or getattr(func, "attr", None)
        if name == "_refuse_empty_messages":
            out.append(node)
    return out


def _invoke_pairs(tree) -> list:
    """``(invoke_statement, previous_sibling_statement)`` per invoke site."""
    previous = _previous_siblings(tree)
    return [(stmt, previous.get(id(stmt))) for stmt in _invoke_statements(tree)]


# ---------------------------------------------------------------------------
# The belt's own behaviour
# ---------------------------------------------------------------------------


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


def test_belt_reports_the_callers_own_line():
    """Y5a — the reported site is the CALLER's own file and line.

    The pin is SOURCE-anchored, not number-anchored: the line the belt
    reports must REALLY hold the belt call (read back from the source
    file), and the reported FILE must be the caller's — the belt's own
    module would mean it measured itself instead of its caller.
    """
    with pytest.raises(ValueError) as exc:
        _refuse_empty_messages([])
    message = str(exc.value)
    reported = message.split(" at '", 1)[1].split("'", 1)[0]
    reported_file, _, reported_line = reported.rpartition(":")
    assert os.path.basename(reported_file) == os.path.basename(__file__), (
        f"the belt must report the CALLER's file; got {message!r}"
    )
    line_text = linecache.getline(reported_file, int(reported_line)).strip()
    assert line_text.startswith("_refuse_empty_messages("), (
        f"the reported line {reported_line} does not hold the belt call: "
        f"{line_text!r}"
    )


def test_the_six_dead_aliases_are_gone():
    """G5 — the aliases are DELETED (nothing imported them)."""
    import daemon.graph as graph_module

    for alias in (
        "_refuse_empty_message_list",
        "_require_non_empty_messages",
        "_assert_non_empty_messages",
        "_guard_empty_message_list",
        "_ensure_non_empty_messages",
        "_check_non_empty_messages",
    ):
        assert not hasattr(graph_module, alias), (
            f"the dead alias {alias} must not come back — one helper, one name"
        )


# ---------------------------------------------------------------------------
# The source-level pins (Y5a / G4)
# ---------------------------------------------------------------------------


def test_the_five_real_sites_pass_no_literal_site():
    """Y5a — the FIVE real belt sites hand the belt NO hand-written site.

    The site is self-measured, so a literal at a call site is both
    redundant and stale-prone. Exactly five sites are expected.
    """
    tree = ast.parse(_graph_source())
    calls = _belt_calls(tree)
    assert len(calls) == 5, (
        f"expected exactly 5 _refuse_empty_messages call sites, found {len(calls)}"
    )
    for node in calls:
        assert len(node.args) == 1, (
            f"the belt call at line {node.lineno} must pass ONLY the payload "
            f"(no hand-written site literal); got {len(node.args)} positional args"
        )
        assert not node.keywords, (
            f"the belt call at line {node.lineno} must not pass a site keyword"
        )


def test_every_current_llm_invoke_is_immediately_preceded_by_the_belt():
    """G4 — the belt guards EVERY ``current_llm.invoke``, at the source level.

    Each invoke must be IMMEDIATELY preceded by the belt call in the
    same body. Deleting one belt call REDs this pin (the invoke's
    previous sibling is then something else).
    """
    tree = ast.parse(_graph_source())
    pairs = _invoke_pairs(tree)
    assert len(pairs) == 5, (
        f"expected exactly 5 current_llm.invoke sites, found {len(pairs)}"
    )
    for stmt, previous in pairs:
        assert previous is not None, (
            f"the current_llm.invoke at line {stmt.lineno} has no preceding "
            f"statement — the belt must guard it"
        )
        assert _is_belt_call(previous), (
            f"the current_llm.invoke at line {stmt.lineno} is NOT immediately "
            f"preceded by a _refuse_empty_messages call (the previous "
            f"statement is at line {previous.lineno})"
        )
