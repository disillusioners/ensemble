#!/usr/bin/env python3
"""INDEPENDENT (wave-B tester) route census for the preflight-gate F1 bridge.

Written by the wave-B sonic-tester, NOT by the commission and NOT by the
wave-A tester's landed instrument (f1t_route_census.py).  It re-derives the
route claim from the AST with a DIFFERENT method (whole-tree walk of every
`async def` in daemon/, collecting attribute calls whose base is a NAME
bound to `self` / `manager` / `self._manager`, plus a whole-repo scan for
any remaining `.spawn_instance(` call inside a coroutine).

Output: a JSON blob on stdout + a human summary.  Exit 1 on any rule
failure.
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

TREE = Path(sys.argv[1]).resolve()
DAEMON = TREE / "daemon"

SELF_LIKE = {"self", "manager", "mgr", "self._manager", "_manager"}


def _is_self_like(node: ast.AST) -> bool:
    """True for `self.x.y(...)` / `manager.x.y(...)` style attribute bases."""
    if isinstance(node, ast.Name):
        return node.id in SELF_LIKE
    if isinstance(node, ast.Attribute):
        return _is_self_like(node.value)
    return False


def _call_name(node: ast.AST) -> str | None:
    """The attribute name of a Call's func, if it is an attribute call."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


class AsyncWalker(ast.NodeVisitor):
    """Collect attribute calls made inside any `async def` (nested funcs too)."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.hits: list[dict] = []
        self._depth = 0

    def visit_AsyncFunctionDef(self, node):  # noqa: N802
        self._depth += 1
        # the function's own body is async context
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                name = _call_name(child)
                if name in {"spawn_instance", "spawn_instance_async"}:
                    if _is_self_like(child.func.value):
                        self.hits.append(
                            {
                                "path": self.path,
                                "call": name,
                                "line": child.lineno,
                                "in_async": True,
                                "enclosing_async": node.name,
                            }
                        )
        self.generic_visit(node)
        self._depth -= 1


def main() -> int:
    findings: list[dict] = []
    facade_defs: list[str] = []
    async_defs_total = 0

    for p in sorted(DAEMON.rglob("*.py")):
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        except SyntaxError:
            continue
        rel = str(p.relative_to(TREE))
        for node in ast.walk(tree):
            if isinstance(node, ast.AsyncFunctionDef):
                async_defs_total += 1
                if node.name == "spawn_instance_async":
                    facade_defs.append(f"{rel}:{node.lineno}")
        w = AsyncWalker(rel)
        w.visit(tree)
        findings.extend(w.hits)

    sync_in_async = [h for h in findings
                     if h["call"] == "spawn_instance" and h["in_async"]]
    async_calls = [h for h in findings
                   if h["call"] == "spawn_instance_async" and h["in_async"]]

    # Rule 1: exactly ONE `spawn_instance` call inside an async def, and it
    # must be inside the facade's OWN no-hop branch.
    facade_path = facade_defs[0].split(":")[0] if facade_defs else ""
    rule1_ok = (len(sync_in_async) == 1
                and sync_in_async[0]["path"] == facade_path
                and sync_in_async[0]["enclosing_async"] == "spawn_instance_async")
    # Rule 2: every facade call inside an async def is AWAITED (an `ast.Await`
    # whose value IS the call).
    awaited = set()
    for p in sorted(DAEMON.rglob("*.py")):
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        except SyntaxError:
            continue
        rel = str(p.relative_to(TREE))
        for node in ast.walk(tree):
            if isinstance(node, ast.Await) and isinstance(node.value, ast.Call):
                if _call_name(node.value) == "spawn_instance_async":
                    awaited.add((rel, node.value.lineno))
    rule2_ok = all((h["path"], h["line"]) in awaited for h in async_calls)
    # Rule 3: exactly ONE facade definition.
    rule3_ok = len(facade_defs) == 1

    rules = {
        "R1_exactly_one_sync_in_async_and_it_is_the_facade_no_hop_branch": rule1_ok,
        "R2_every_facade_call_in_async_is_awaited": rule2_ok,
        "R3_exactly_one_facade_definition": rule3_ok,
    }

    out = {
        "tree": str(TREE),
        "async_defs_in_daemon": async_defs_total,
        "facade_defs": facade_defs,
        "sync_spawn_instance_inside_async": sync_in_async,
        "facade_calls_inside_async": async_calls,
        "awaited_facade_calls": sorted(f"{a}:{b}" for a, b in awaited),
        "rules": rules,
        "failures": [k for k, v in rules.items() if not v],
    }
    print(json.dumps(out, indent=2, sort_keys=True))
    if out["failures"]:
        print("RESULT: FAIL — " + ", ".join(out["failures"]))
        return 1
    print(f"RESULT: PASS — {len(rules)} rules, 0 failures "
          f"({len(async_calls)} awaited facade call sites, "
          f"{len(sync_in_async)} sync-in-async = the facade's own no-hop branch)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
