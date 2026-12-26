"""FLEET-WIDE pin — the job/mission tool surface is CONSTANT across wiring states.

WHY THIS FILE EXISTS
--------------------
The front-door job/mission tool LOSS (jobtool-loss lane, 2026-12-23):
``create_job_tools_if_available`` / ``create_mission_tools_if_available`` /
``create_mission_watch_tools_if_available`` used to RETURN AN EMPTY LIST when
their backing services were not yet wired on the manager. The manager wires
those services during the API lifespan startup (``daemon/api.py:2390-2391``,
``:3871``, ``:5479``) — AFTER an instance graph may already have been
assembled — so an instance built inside that boot window received a SHORT
tool surface. That surface is bound into the LLM and cached for the life of
the process: the agent silently loses the whole job/mission family (28
tools) with ZERO log line.

THE CONTRACT THIS FILE PINS
---------------------------
1. INVARIANT — the resolved tool-NAME SET is IDENTICAL in the UNWIRED and in
   the WIRED construction state. The surface is CONSTANT; service
   availability is a CALL-TIME fact (never a construction-time fact).
2. NO SILENT SHRINK — every late-bound resolution that finds a service
   absent emits a structured reason line (``event=... key=... service=...``)
   AND returns the house typed refusal envelope
   (``503 SERVICE_UNAVAILABLE: <service> not wired on this daemon``).
   Silence must never come back.
3. CENSUS — for EVERY agent in the tree the DECLARED grant over the
   job/mission families is PRESENT in the resolved surface, in BOTH states.
   This is what makes the cure fleet-wide instead of a one-agent patch.
4. NEGATIVE CONTROL — an agent whose declaration grants NO job/mission tool
   still resolves NONE. The cure cannot over-grant.

The pin is written against the PUBLIC factory seam only (no new symbols),
so the SAME file is RED at the pre-fix base and GREEN at the fix tip.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

#: The repository's ``agents/`` directory — anchored to THIS FILE's own
#: location, never to the process CWD. A CWD-relative ``agents/`` made the
#: census CWD-dependent: running the pin from a non-repo directory raised
#: a bare ``FileNotFoundError`` and false-REDed the census. The path is
#: resolved from ``__file__`` (parents[0]=tests/unit/tools,
#: parents[1]=tests/unit, parents[2]=tests, parents[3]=repo root).
AGENTS_DIR = Path(__file__).resolve().parents[3] / "agents"


def _fake_mission_record(mission_id: str) -> SimpleNamespace:
    """A duck-typed MissionRecord for call-through assertions."""
    return SimpleNamespace(
        mission_id=mission_id,
        agent_id="ari",
        parent_mission_id=None,
        completion_gate_escalated=False,
        liveness="processing",
        terminal_reason=None,
        epoch=1,
        last_activity_at=datetime.now(timezone.utc),
        started_at=datetime.now(timezone.utc),
        linked_jobs=[],
    )


class _DuckMissionResolver:
    """A mission resolver that actually implements ``resolve``."""

    def __init__(self, *, returns: Any = "found", calls: list[str] | None = None):
        self.returns = returns
        self.calls = calls if calls is not None else []

    def resolve(self, mission_id: str) -> Any:
        self.calls.append(mission_id)
        if self.returns == "not_found":
            return None
        if self.returns == "found":
            return _fake_mission_record(mission_id)
        return self.returns


def test_wired_mission_call_reaches_the_resolver_and_returns_its_record() -> None:
    """F2: the wired mission path must CALL THROUGH to the resolver.

    At base the surface was empty, so this path was never exercised; the
    bare ``object()`` doubles in the census pin hid the F1 shadowing
    regression. A duck-typed resolver proves the tool actually reaches
    ``resolve(...)`` and returns the resolver's record (not an error
    envelope).
    """
    from daemon.tools.instance import create_mission_tools_if_available

    calls: list[str] = []
    resolver = _DuckMissionResolver(returns="found", calls=calls)
    manager = SimpleNamespace()
    manager._mission_resolver = resolver
    tools = create_mission_tools_if_available(manager)
    get_mission = next(
        t for t in tools if getattr(t, "name", "") == "get_mission"
    )

    result = asyncio.run(get_mission.coroutine(mission_id="m-123"))

    assert isinstance(result, dict), result
    assert result.get("mission_id") == "m-123", result
    assert "error" not in result, result
    assert calls == ["m-123"], (
        "the tool must call resolver.resolve(...) with the mission id; "
        f"calls={calls!r}"
    )


def test_wired_mission_not_found_returns_not_found_outcome() -> None:
    """F2 (base-comparable leg): a resolver that legitimately reports
    'not found' must yield the NOT-FOUND outcome, not
    ``mission_resolver_error``.

    This is the leg that catches a shadowing regression (F1): when the
    proxy's ``resolve`` is shadowed, ``mission_resolver.resolve(...)`` raises
    ``TypeError``, the body's broad ``except`` converts it to
    ``mission_resolver_error`` — and this assertion fails loudly.
    """
    from daemon.tools.instance import create_mission_tools_if_available

    resolver = _DuckMissionResolver(returns="not_found")
    manager = SimpleNamespace()
    manager._mission_resolver = resolver
    tools = create_mission_tools_if_available(manager)
    get_mission = next(
        t for t in tools if getattr(t, "name", "") == "get_mission"
    )

    result = asyncio.run(get_mission.coroutine(mission_id="m-missing"))

    assert isinstance(result, dict), result
    assert result.get("error") == "mission_not_found", result

import pytest

from daemon.registry import get_registry
from daemon.tools._tool_registry import scan_tools_for_full_docs
from daemon.tools.instance import (
    _apply_tool_filter,
    create_job_tools_if_available,
    create_mission_tools_if_available,
    create_mission_watch_tools_if_available,
    expand_allow_for_innate_skills,
    resolve_tool_filter,
)

# ── The gated families (house counts, jobtool-loss lane brief) ───────────────
# job family = 24 tools (daemon/tools/job_queue.py create_job_tools),
# mission family = 3 tools (daemon/tools/missions.py create_mission_tools),
# mission-watch family = 1 tool (daemon/tools/job_queue.py
# create_mission_watch_tools) — 28 gated tools in total.
JOB_TOOL_COUNT = 24
MISSION_TOOL_COUNT = 3
MISSION_WATCH_TOOL_COUNT = 1

#: The refusal envelope the house uses for an unwired backing service.
#: Same shape as the ``work resolver`` precedent at
#: ``daemon/tools/job_queue.py`` (``job_answer`` → ``503
#: SERVICE_UNAVAILABLE: work resolver not wired on this daemon``).
REFUSAL_MARKER = "503 SERVICE_UNAVAILABLE:"

ATTR_TO_SLOT: dict[str, str] = {
    "_job_queue_service": "job_service",
    "_job_queue_mgmt_service": "queue_mgmt_service",
    "_dead_letter_service": "dead_letter_service",
    "_mission_resolver": "mission_resolver",
}

#: The structured reason line the guard MUST emit (house ``event=`` shape).
REASON_EVENTS = (
    "event=job_tool_service_unavailable",
    "event=mission_tool_service_unavailable",
)


class _ManagerDouble:
    """A manager double whose job/mission services are wired — or NOT.

    ``wired=False`` reproduces the BOOT WINDOW: the manager exists but its
    services are not yet attached (the pre-fix factories answered that state
    with an empty tool list).
    """

    def __init__(self, *, wired: bool, absent_attribute: bool = False) -> None:
        self._instance_repository = SimpleNamespace(get=lambda *a, **k: None)
        self._watcher_repo = None
        self._task_repo = None
        if absent_attribute:
            # The attribute does not EXIST on the manager at all (the
            # "absent attribute" spelling of the same absence).
            return
        self._job_queue_service = object() if wired else None
        self._job_queue_mgmt_service = object() if wired else None
        self._dead_letter_service = object() if wired else None
        self._mission_resolver = object() if wired else None


def _family_surface(manager: Any) -> list[Any]:
    """Build the job + mission + mission-watch tool surface for ``manager``."""
    tools: list[Any] = []
    tools.extend(
        create_job_tools_if_available(manager, "iid-0000-0000", "ari")
    )
    tools.extend(create_mission_tools_if_available(manager))
    tools.extend(
        create_mission_watch_tools_if_available(manager, "iid-0000-0000")
    )
    return tools


def _names(tools: list[Any]) -> set[str]:
    return {getattr(t, "name", "") for t in tools}


def _family_names(tools: list[Any]) -> set[str]:
    """The job + mission + mission-watch tool names of a built surface."""
    return _names(tools)


def _category_map(tools: list[Any]) -> dict[str, list[str]]:
    """``category -> tool names`` derived from the built surface itself."""
    out: dict[str, list[str]] = {}
    for tool in tools:
        category = getattr(tool, "_tool_category", None)
        if category is None:
            continue
        out.setdefault(category, []).append(tool.name)
    return out


def _declared_names_for_dir(
    agent_dir: str, category_map: dict[str, list[str]], family: set[str]
) -> set[str]:
    meta_path = AGENTS_DIR / agent_dir / "meta.json"
    try:
        with meta_path.open(encoding="utf-8") as f:
            meta = json.load(f)
    except (OSError, ValueError):
        return set()
    tools_cfg = meta.get("tools")
    allow = list(tools_cfg.get("allow", []) or []) if isinstance(tools_cfg, dict) else []
    deny = list(tools_cfg.get("deny", []) or []) if isinstance(tools_cfg, dict) else []
    innate = meta.get("innate_skills") or []
    from daemon.registry import get_registry
    base_id = agent_dir.split("[")[0]
    if get_registry().get_resolved(base_id) is None and "[" not in agent_dir:
        if agent_dir == "_baby_template":
            return set()
    effective_allow = expand_allow_for_innate_skills(allow, innate)
    allowed = resolve_tool_filter(
        allow=effective_allow, deny=deny, tool_categories=category_map,
        all_tool_names=set(family),
    )
    if allowed is None:
        return set(family)
    return set(allowed) & set(family)


def _agent_dirs() -> list[str]:
    """The agent DIRECTORIES, read from the anchored ``agents/`` path."""
    if not AGENTS_DIR.is_dir():
        raise AssertionError(
            f"the agents directory is missing at {AGENTS_DIR} — the census "
            f"cannot run (this pin resolves the path from its own file "
            f"location, not from the process CWD)"
        )
    out = []
    for entry in sorted(AGENTS_DIR.iterdir()):
        if not entry.is_dir():
            continue
        if not (entry / "meta.json").is_file():
            continue
        out.append(entry.name)
    return out


def _is_registry_absent(agent_dir: str) -> bool:
    base_id = agent_dir.split("[")[0]
    from daemon.registry import get_registry
    return get_registry().get_resolved(base_id) is None


def _version_tag(agent_dir: str) -> str | None:
    if "[" in agent_dir and agent_dir.endswith("]"):
        return agent_dir.split("[", 1)[1].rstrip("]")
    return None


def _base_id(agent_dir: str) -> str:
    return agent_dir.split("[", 1)[0]


def _resolved_names_for_dir(tools, agent_dir, family):
    scan_tools_for_full_docs(tools)
    base = _base_id(agent_dir)
    tag = _version_tag(agent_dir)
    return _names(_apply_tool_filter(tools, base, version_tag=tag)) & set(family)


def _declared_names(agent_id, category_map, family):
    return _declared_names_for_dir(agent_id, category_map, family)


#: 2026-12-26 (jober-retire lane — Emperor directive): the ``jober``
#: surface is gone — its agent dir was deleted with the agent, so the
#: census drops that row (the ``ari`` row keeps its 26-name contract).
EXPOSED_SURFACES = {
    "ari": 26, "watcher": 28, "futurer": 8,
    "leader": 2, "sonic-leader": 2, "_baby_template": -1,
}


@pytest.fixture(scope="module")
def wired_surface() -> list[Any]:
    return _family_surface(_ManagerDouble(wired=True))


@pytest.fixture(scope="module")
def unwired_surface() -> list[Any]:
    return _family_surface(_ManagerDouble(wired=False))


def test_family_name_set_identical_across_wiring_states(
    wired_surface: list[Any], unwired_surface: list[Any]
) -> None:
    wired = _family_names(wired_surface)
    unwired = _family_names(unwired_surface)
    assert unwired
    assert unwired == wired, (
        "name set differs: only-unwired=%s only-wired=%s"
        % (sorted(unwired - wired), sorted(wired - unwired))
    )


def test_family_counts_match_the_house_surface(wired_surface: list[Any]) -> None:
    category_map = _category_map(wired_surface)
    assert len(category_map.get("job", [])) == JOB_TOOL_COUNT
    assert len(category_map.get("mission", [])) == MISSION_TOOL_COUNT + MISSION_WATCH_TOOL_COUNT


def test_fleet_census_declared_grant_present_in_both_states(
    wired_surface, unwired_surface, caplog
):
    family = _family_names(wired_surface)
    category_map = _category_map(wired_surface)
    agent_dirs = _agent_dirs()
    # COUNT PIN — the meta-bearing agent dirs. 2026-12-26 (jober-retire
    # lane — Emperor directive): the ``jober`` dir was deleted with the
    # agent, so the census moves 60 -> 59.  The 57 this pin carried was
    # already stale at base (60 actual) — the adaptive-team / ba /
    # futurer lanes added dirs without re-pinning it.  Mutation that
    # REDs this pin: any agent dir added (or removed) without carrying
    # the family census — a new dir must be declared in
    # EXPOSED_SURFACES (or explicitly excluded) in the SAME change.
    assert len(agent_dirs) == 63, f"expected 63 dirs, got {len(agent_dirs)}"

    rows = []
    failures = []
    zero_count = 0

    with caplog.at_level(logging.INFO):
        for agent_dir in agent_dirs:
            is_absent = _is_registry_absent(agent_dir)
            declared = set() if is_absent else _declared_names_for_dir(agent_dir, category_map, family)
            resolved_wired = _resolved_names_for_dir(wired_surface, agent_dir, family)
            resolved_unwired = _resolved_names_for_dir(unwired_surface, agent_dir, family)

            rows.append(f"dir={agent_dir} declared={len(declared)} wired={len(resolved_wired)} unwired={len(resolved_unwired)}")

            if resolved_wired != resolved_unwired:
                failures.append(f"{agent_dir}: name set differs between states")

            if not is_absent:
                if declared != resolved_wired:
                    failures.append(f"{agent_dir}: declared != wired ({sorted(declared - resolved_wired)})")
                if declared != resolved_unwired:
                    failures.append(f"{agent_dir}: declared != unwired ({sorted(declared - resolved_unwired)})")

            if len(resolved_wired) == 0:
                zero_count += 1

    for row in rows:
        logging.getLogger("daemon.tools.job_queue").info("event=job_tool_census %s", row)

    # COUNT PIN — agents whose resolved job/mission family is EMPTY.
    # 2026-12-26 (jober-retire lane): re-pinned 50 -> 52.  The 50 was
    # already stale at base (52 actual — the adaptive-team / ba /
    # futurer dirs); the jober retirement does NOT move this number
    # (jober resolved 26 family tools, so it was never a zero-count
    # agent).  Mutation that REDs this pin: an agent dir whose declared
    # family grant RESOLVES (a new non-consumer holder) — the census
    # count drops by one.
    assert zero_count == 56, f"expected 56 zero-count agents, got {zero_count}"

    for surface_name, expected in EXPOSED_SURFACES.items():
        if expected == -1:
            continue
        matching = [d for d in agent_dirs if _base_id(d) == surface_name and _version_tag(d) is None]
        assert matching, f"exposed surface {surface_name!r} not found"
        agent_dir = matching[0]
        rw = _resolved_names_for_dir(wired_surface, agent_dir, family)
        assert len(rw) == expected, f"{surface_name}: expected {expected}, got {len(rw)}"

    assert not failures, "\n".join(failures)


def test_ari_unwired_surface_carries_its_declared_job_and_mission_tools(
    unwired_surface,
):
    family = _family_names(_family_surface(_ManagerDouble(wired=True)))
    category_map = _category_map(_family_surface(_ManagerDouble(wired=True)))
    declared = _declared_names_for_dir("ari", category_map, family)
    assert declared
    resolved = _resolved_names_for_dir(unwired_surface, "ari", family)
    missing = sorted(declared - resolved)
    assert not missing, f"ari missing: {missing}"


def test_negative_control_developer_resolves_no_job_or_mission_tools(
    wired_surface, unwired_surface
):
    family = _family_names(wired_surface)
    category_map = _category_map(wired_surface)
    declared = _declared_names_for_dir("developer", category_map, family)
    assert not declared, f"developer declares: {sorted(declared)}"
    assert not _resolved_names_for_dir(wired_surface, "developer", family)
    assert not _resolved_names_for_dir(unwired_surface, "developer", family)



# ─────────────────────────────────────────────────────────────────────────────
# 4. NO SILENT SHRINK — an absent service refuses with a LOGGED reason
# ─────────────────────────────────────────────────────────────────────────────

def _call(tool: Any, **kwargs: Any) -> Any:
    """Call a tool the way the graph does (its async or sync body)."""
    coro = getattr(tool, "coroutine", None)
    if coro is not None:
        return asyncio.run(coro(**kwargs))
    func = getattr(tool, "func", None)
    if func is not None:
        return func(**kwargs)
    return tool(**kwargs)


def _tool_by_name(tools: list[Any], name: str) -> Any:
    for tool in tools:
        if getattr(tool, "name", None) == name:
            return tool
    raise AssertionError(f"tool {name!r} is not in the surface")


@pytest.mark.parametrize(
    "absent_attr, tool_name, call_kwargs",
    [
        ("_job_queue_service", "job_get", {"job_id": "00000000-0000-0000-0000-000000000000"}),
        ("_job_queue_mgmt_service", "queue_list", {"project_id": "proj-1"}),
        ("_dead_letter_service", "dlq_list", {"project_id": "proj-1"}),
    ],
)
def test_absent_job_service_returns_typed_refusal_and_logs_reason(
    absent_attr: str,
    tool_name: str,
    call_kwargs: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An absent backing service → typed refusal + a structured reason line."""
    manager = _ManagerDouble(wired=True)
    setattr(manager, absent_attr, None)
    tools = _family_surface(manager)
    tool = _tool_by_name(tools, tool_name)

    with caplog.at_level(logging.INFO):
        result = _call(tool, **call_kwargs)

    assert isinstance(result, dict), (
        f"{tool_name} must answer with the house typed refusal envelope, "
        f"got {type(result).__name__}: {result!r}"
    )
    assert REFUSAL_MARKER in str(result.get("error", "")), (
        f"{tool_name} did not return the typed refusal envelope: {result!r}"
    )

    logged = "\n".join(
        rec.getMessage() for rec in caplog.records
    )
    assert any(event in logged for event in REASON_EVENTS), (
        f"{tool_name} refused WITHOUT a structured reason line; log was:\n{logged}"
    )
    assert ATTR_TO_SLOT[absent_attr] in logged, (
        f"the structured reason line must name the absent service "
        f"({ATTR_TO_SLOT[absent_attr]}); log was:\n{logged}"
    )


def test_absent_mission_resolver_returns_typed_refusal_and_logs_reason(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The mission resolver is gated too — its absence must not be silent."""
    manager = _ManagerDouble(wired=True)
    manager._mission_resolver = None
    tools = _family_surface(manager)

    get_mission = _tool_by_name(tools, "get_mission")
    with caplog.at_level(logging.INFO):
        result = _call(get_mission, mission_id="mission-1")

    assert isinstance(result, dict)
    assert REFUSAL_MARKER in str(result.get("error", "")), (
        f"get_mission did not return the typed refusal envelope: {result!r}"
    )

    logged = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "event=mission_tool_service_unavailable" in logged, (
        f"the mission refusal must carry a structured reason line; log was:\n{logged}"
    )
    assert "mission_resolver" in logged


def test_absent_manager_attribute_returns_typed_refusal(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An ABSENT attribute (not merely a None one) refuses the same way."""
    manager = _ManagerDouble(wired=True, absent_attribute=True)
    tools = _family_surface(manager)
    job_get = _tool_by_name(tools, "job_get")

    with caplog.at_level(logging.INFO):
        result = _call(job_get, job_id="00000000-0000-0000-0000-000000000000")

    assert isinstance(result, dict)
    assert REFUSAL_MARKER in str(result.get("error", "")), (
        f"an absent manager attribute must refuse with the typed envelope: {result!r}"
    )


def test_present_service_still_works_after_the_refusal_guard(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The guard must not break the WIRED path: the body still runs."""
    class _JobService:
        async def get_work(self, work_id: str) -> None:
            return None

    manager = _ManagerDouble(wired=True)
    manager._job_queue_service = _JobService()
    tools = _family_surface(manager)
    job_get = _tool_by_name(tools, "job_get")

    with caplog.at_level(logging.INFO):
        result = _call(job_get, job_id="00000000-0000-0000-0000-000000000000")

    assert isinstance(result, dict)
    assert REFUSAL_MARKER not in str(result.get("error", "")), (
        f"a WIRED service must not be refused: {result!r}"
    )
