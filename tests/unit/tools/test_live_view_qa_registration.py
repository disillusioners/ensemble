"""Registration + grant proof for the ``view-qa`` category
(interactive-qa-live-views, 2026-12-12).

The three-step registration seam is proven here, in the house shape:

* (a) ``@register_tool_category("view-qa")`` decorates exactly 4
  ``@tool`` functions in ``daemon/tools/live_view_qa.py`` (AST);
* (b) the ``CATEGORY_MODULES`` entry resolves to
  ``daemon.tools.live_view_qa``;
* (c) the 4 factory-built names are in ``DYNAMIC_TOOL_NAMES`` AND
  ``KNOWN_TOOL_NAMES``;
* (d) the category is in the privileged set;
* (e) ari's ``meta.json`` carries it and NO other agent's does;
* (f) the construction ``extend`` is greppable in
  ``daemon/tools/instance.py`` (``create_live_view_qa_tools(`` +
  ``tools.extend(``);
* plus the SAME-PR count pin (23 -> 24).
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

from daemon.tools._tool_registry import (
    CATEGORY_MODULES,
    DYNAMIC_TOOL_NAMES,
    KNOWN_TOOL_NAMES,
    PRIVILEGED_TOOL_CATEGORIES,
)


VIEW_QA_TOOLS = {
    "view_qa_publish",
    "view_qa_answers",
    "view_qa_notify",
    "view_qa_rotate_token",
}

LIVE_VIEW_QA_PATH = REPO_ROOT / "daemon" / "tools" / "live_view_qa.py"
INSTANCE_PATH = REPO_ROOT / "daemon" / "tools" / "instance.py"


def _count_decorated_tools() -> int:
    tree = ast.parse(LIVE_VIEW_QA_PATH.read_text(encoding="utf-8"))
    count = 0
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        has_register = False
        has_tool = False
        for decorator in node.decorator_list:
            if isinstance(decorator, ast.Call):
                func = decorator.func
                if isinstance(func, ast.Name) and func.id == "register_tool_category":
                    if decorator.args and isinstance(decorator.args[0], ast.Constant):
                        if decorator.args[0].value == "view-qa":
                            has_register = True
                if isinstance(decorator, ast.Call):
                    func = decorator.func
                    if isinstance(func, ast.Name) and func.id == "tool":
                        has_tool = True
                    if isinstance(func, ast.Attribute) and func.attr == "tool":
                        has_tool = True
        if has_register and has_tool:
            count += 1
    return count


def test_view_qa_decorates_exactly_four_tools() -> None:
    assert _count_decorated_tools() == 4


def test_view_qa_category_modules_entry() -> None:
    assert "view-qa" in CATEGORY_MODULES
    value = CATEGORY_MODULES["view-qa"]
    paths = value if isinstance(value, list) else [value]
    assert "daemon.tools.live_view_qa" in paths


def test_view_qa_names_in_dynamic_and_known() -> None:
    assert VIEW_QA_TOOLS <= set(DYNAMIC_TOOL_NAMES)
    assert VIEW_QA_TOOLS <= set(KNOWN_TOOL_NAMES)


def test_view_qa_in_privileged_set() -> None:
    assert "view-qa" in PRIVILEGED_TOOL_CATEGORIES


def test_view_qa_count_pin() -> None:
    assert len(PRIVILEGED_TOOL_CATEGORIES) == 24


def test_view_qa_granted_only_to_ari() -> None:
    ari_meta = json.loads(
        (REPO_ROOT / "agents" / "ari" / "meta.json").read_text(encoding="utf-8")
    )
    ari_allow = (ari_meta.get("tools") or {}).get("allow") or []
    assert "view-qa" in ari_allow

    for meta_path in sorted((REPO_ROOT / "agents").glob("*/meta.json")):
        if meta_path.parent.name == "ari":
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        allow = (meta.get("tools") or {}).get("allow") or []
        assert "view-qa" not in allow, meta_path


def test_view_qa_construction_extend_greppable() -> None:
    source = INSTANCE_PATH.read_text(encoding="utf-8")
    assert "create_live_view_qa_tools(" in source
    assert "tools.extend(" in source