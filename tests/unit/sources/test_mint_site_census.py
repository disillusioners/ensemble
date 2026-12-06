"""AC-A1.0 / AC-A1.1 — the LIVE mint-site census + per-path stamp pins.

The census is AST-based, so comments, docstrings and string literals
cannot fake a site and BOTH call forms (``manager.spawn_instance(`` and
bare ``spawn_instance(``) are covered. A new unstamped call under
``daemon/`` REDs (M-A1-e qualified, M-A1-g unqualified).
"""

from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path

import pytest

from daemon.services.dispatch_intent import build_intent

REPO_ROOT = Path(__file__).resolve().parents[3]
DAEMON_DIR = REPO_ROOT / "daemon"

#: The two plumbing facades forward the stamp supplied by their caller.
UNSTAMPED_BY_DESIGN = {
    (
        "daemon/manager.py",
        "self._lifecycle_service.spawn_instance(",
    ): "sync facade — forwards the stamp — stamped by its caller",
    (
        "daemon/manager.py",
        "self.spawn_instance(",
    ): "async facade — forwards **kwargs into the sync facade — stamped by its caller",
    (
        "daemon/manager.py",
        "self.spawn_instance_async(",
    ): "async facade entry — forwards **kwargs into the sync facade — stamped by its caller",
}

EXPECTED_SITES = {
    "daemon/routers/mappings.py": [("none-by-design", "operator-mapping")],
    "daemon/routers/instances.py": [("none-by-design", "api-spawn")],
    "daemon/sources/adapters/slack/thread_manager.py": [
        ("inbound-message", "slack-thread")
    ],
    "daemon/sources/mapper.py": [("passthrough", "passthrough")],
    "daemon/tools/instance.py": [
        ("spawn-brief", "spawn-tool"),
        ("spawn-brief", "spawn-tool"),
        ("spawn-brief", "council-spawn"),
        ("spawn-brief", "governor-spawn"),
        ("spawn-brief", "governor-spawn"),
    ],
    "daemon/utils.py": [("spawn-brief", "sync-subagent")],
    "daemon/services/job_processor.py": [("schedule-fire", "job-processor")] * 3,
    "daemon/services/job_feedback_observer.py": [
        ("spawn-brief", "feedback-observer")
    ],
}

_KEY_PREFIX = {
    "slack-thread": "slack-thread:",
    "mapper-inbound": "inbound:",
    "spawn-tool": "spawn:",
    "council-spawn": "spawn:",
    "governor-spawn": "spawn:",
    "sync-subagent": "spawn:",
    "job-processor": "job:",
    "feedback-observer": "job:",
}


class _Stub:
    """Runtime-agnostic stand-in for names inside a stamp expression."""

    def __init__(self, name: str = "id") -> None:
        self._name = name

    def __getattr__(self, attr: str) -> "_Stub":
        return _Stub(f"{self._name}.{attr}")

    def __str__(self) -> str:
        return f"<{self._name}>"


def _eval_stamp(expression: ast.expr) -> dict:
    namespace = {
        "build_intent": build_intent,
        "key_for_inbound": lambda s, e: f"inbound:{s}:{e}",
        "key_for_spawn": lambda p, c: f"spawn:{p}:{c}",
        "key_for_schedule": lambda s, r: f"scheduler:{s}:slot:{r}",
        "key_for_job": lambda j: f"job:{j}",
        "key_for_slack_thread": lambda w, c, t: f"slack-thread:{w}:{c}:{t}",
        "__import__": __import__,
    }
    for name in (
        "current_instance_id",
        "child_uuid",
        "councilor_uuid",
        "gov_uuid",
        "instance_id",
        "parent_id",
        "source_id",
        "resolved_agent_id",
        "source",
        "proc_job",
        "job",
        "started_job",
        "workspace_id",
        "channel_id",
        "thread_ts",
    ):
        namespace[name] = _Stub(name)
    return eval(compile(ast.Expression(expression), "<stamp>", "eval"), namespace)  # noqa: S307


def _calls() -> dict[str, list[tuple[int, ast.Call, str]]]:
    result: dict[str, list[tuple[int, ast.Call, str]]] = defaultdict(list)
    for path in DAEMON_DIR.rglob("*.py"):
        source_text = path.read_text(encoding="utf-8")
        if "spawn_instance" not in source_text:
            continue
        relative = path.relative_to(REPO_ROOT).as_posix()
        tree = ast.parse(source_text)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = (
                func.attr
                if isinstance(func, ast.Attribute)
                else func.id
                if isinstance(func, ast.Name)
                else None
            )
            if name not in ("spawn_instance", "spawn_instance_with_mcp", "spawn_instance_async"):
                continue
            first_line = (ast.get_source_segment(source_text, node.func) or "?") + "("
            result[relative].append((node.lineno, node, first_line))
    for values in result.values():
        values.sort(key=lambda item: item[0])
    return result


def test_census_has_exactly_14_mint_sites_and_3_manager_forwards():
    calls = _calls()
    mint_sites = {
        path: items
        for path, items in calls.items()
        if path != "daemon/manager.py"
    }
    assert {path: len(items) for path, items in mint_sites.items()} == {
        "daemon/routers/mappings.py": 1,
        "daemon/routers/instances.py": 1,
        "daemon/sources/adapters/slack/thread_manager.py": 1,
        "daemon/sources/mapper.py": 1,
        "daemon/tools/instance.py": 5,
        "daemon/utils.py": 1,
        "daemon/services/job_processor.py": 3,
        "daemon/services/job_feedback_observer.py": 1,
    }
    assert sum(len(items) for items in mint_sites.values()) == 14
    # daemon/manager.py carries THREE forwards, all unstamped-by-design:
    #   1. the sync facade's ``self._lifecycle_service.spawn_instance(``
    #   2. the async facade's own ``self.spawn_instance(`` (kill-switch /
    #      non-sonic branch)
    #   3. ``spawn_instance_with_mcp``'s ``self.spawn_instance_async(``
    # (the f1-offloop-route facade added #2 and re-routed #3)
    assert len(calls.get("daemon/manager.py", [])) == 3


def test_every_mint_site_carries_dispatch_intent_or_is_an_allowlisted_forward():
    for path, items in _calls().items():
        for _lineno, call, signature in items:
            kwargs = {kw.arg for kw in call.keywords}
            if "dispatch_intent" in kwargs:
                continue
            key = (path, signature)
            assert key in UNSTAMPED_BY_DESIGN, (
                f"unstamped mint site {path}:{_lineno} ({signature})"
            )
            assert UNSTAMPED_BY_DESIGN[key]


@pytest.mark.parametrize("path,expected", sorted(EXPECTED_SITES.items()))
def test_per_path_stamp_values(path, expected):
    sites = _calls()[path]
    stamps = []
    for _lineno, call, _signature in sites:
        kw = next(kw for kw in call.keywords if kw.arg == "dispatch_intent")
        if isinstance(kw.value, ast.Name):
            # A pass-through of the caller's stamp (the mapper forwards
            # the intent it was given).
            assert kw.value.id == "dispatch_intent"
            stamps.append(("passthrough", "passthrough"))
            continue
        stamp = _eval_stamp(kw.value)
        stamps.append((stamp["kind"], stamp["reason"]))
    assert stamps == [tuple(item) for item in expected]
    for stamp in stamps:
        if stamp[0] == "passthrough":
            continue
        kind, reason = stamp
        assert kind in ("inbound-message", "schedule-fire", "spawn-brief", "none-by-design")
        if reason in ("operator-mapping", "api-spawn"):
            assert stamp[1] == reason
    for _lineno, call, _signature in sites:
        kw = next(kw for kw in call.keywords if kw.arg == "dispatch_intent")
        if isinstance(kw.value, ast.Name):
            continue
        stamp = _eval_stamp(kw.value)
        reason = stamp["reason"]
        assert stamp["v"] == 1
        assert stamp["minted_at"]
        if reason in ("operator-mapping", "api-spawn"):
            assert stamp["key"] is None
            assert stamp["expected_within_s"] == 0
        else:
            assert str(stamp["key"]).startswith(_KEY_PREFIX[reason])
            assert stamp["expected_within_s"] == (
                0
                if stamp["kind"] == "none-by-design"
                else 3600
                if reason
                in ("spawn-tool", "council-spawn", "governor-spawn", "sync-subagent")
                else 900
            )
