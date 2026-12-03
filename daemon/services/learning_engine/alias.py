"""Alias table (CONTINUITY_JOBS) + dangling-alias detection (P1 T1.9, D1.20)."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any

from daemon.services.engine.estate import CONTINUITY_JOBS


@dataclass
class AliasRow:
    job_id: str
    services_attr: str
    default_seconds: int
    category: str
    service_tag: str
    module_info: str
    resolves: bool  # whether module_info resolves to a live module
    dangling: bool
    candidate_replacements: list[str]


def load_alias_table() -> list[AliasRow]:
    rows: list[AliasRow] = []
    for c in CONTINUITY_JOBS:
        resolves = _module_resolves(c.module_info)
        rows.append(
            AliasRow(
                job_id=c.job_id,
                services_attr=c.services_attr,
                default_seconds=c.default_seconds,
                category=c.category,
                service_tag=c.service_tag,
                module_info=c.module_info,
                resolves=resolves,
                dangling=not resolves,
                candidate_replacements=[] if resolves else _candidates(c.module_info),
            )
        )
    return rows


def _module_resolves(path: str) -> bool:
    # ALIAS BLIND SPOT fix: the previous unconditional `daemon.api*` -> True
    # meant a genuinely stale alias in that namespace could NEVER be flagged.
    # find_spec DOES import the parent chain (executing daemon/api.py is a
    # heavy side effect), so for daemon.api.* we resolve via a STATIC AST
    # SCAN of daemon/api.py's top-level function/class names instead.
    if path.startswith("daemon.api"):
        if path == "daemon.api":
            return True
        return _api_defines(path.rsplit(".", 1)[-1])
    try:
        import importlib.util
        return importlib.util.find_spec(path) is not None
    except Exception:
        return False


def _api_defines(name: str) -> bool:
    """Static AST scan: does daemon/api.py define a top-level `name`?"""
    import ast
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    api = root / "daemon" / "api.py"
    try:
        tree = ast.parse(api.read_text())
    except Exception:
        return False
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name == name:
                return True
    return False


def _candidates(path: str) -> list[str]:
    # module-qualified candidates: try the full path, its parent module, and the
    # package that actually hosts the function (daemon.api for _periodic_*).
    base = path.rsplit(".", 1)[-1]
    parent = path.rsplit(".", 1)[0] if "." in path else ""
    cands = [path]
    if parent:
        cands.append(parent)
    # the real host module for _periodic_* helpers
    cands.append("daemon.api")
    cands.append("daemon.services." + base)
    cands.append("daemon." + base)
    out = []
    for c in cands:
        if c not in out:
            out.append(c)
    return out


def dangling_findings(rows: list[AliasRow]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        if r.dangling:
            out.append(
                {
                    "job_id": r.job_id,
                    "stale_path": r.module_info,
                    "candidate_replacements": r.candidate_replacements,
                }
            )
    return out
