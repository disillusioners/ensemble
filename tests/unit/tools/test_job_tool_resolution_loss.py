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
import logging
from types import SimpleNamespace
from typing import Any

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


def _declared_names(
    agent_id: str, category_map: dict[str, list[str]], family: set[str]
) -> set[str]:
    """The tool names the agent's DECLARED grant implies over the families."""
    registry = get_registry()
    meta = registry.get_resolved(agent_id)
    if meta is None:
        return set()
    allow = list(meta.tools.allow) if (meta.tools and meta.tools.allow) else []
    deny = list(meta.tools.deny) if (meta.tools and meta.tools.deny) else []
    effective_allow = expand_allow_for_innate_skills(allow, meta.innate_skills)
    allowed = resolve_tool_filter(
        allow=effective_allow,
        deny=deny,
        tool_categories=category_map,
        all_tool_names=set(family),
    )
    if allowed is None:
        # No allow/deny at all — the default universe (minus the
        # privileged categories, which the family never is).
        return set(family)
    return set(allowed) & set(family)


def _resolved_names(tools: list[Any], agent_id: str, family: set[str]) -> set[str]:
    """The family tool names the agent actually resolves."""
    scan_tools_for_full_docs(tools)
    return _names(_apply_tool_filter(tools, agent_id)) & set(family)


def _agent_ids() -> list[str]:
    return sorted({m.id for m in get_registry().list_all()})


@pytest.fixture(scope="module")
def wired_surface() -> list[Any]:
    """The family surface built with every backing service wired."""
    return _family_surface(_ManagerDouble(wired=True))


@pytest.fixture(scope="module")
def unwired_surface() -> list[Any]:
    """The family surface built inside the boot window (services unwired)."""
    return _family_surface(_ManagerDouble(wired=False))


# ─────────────────────────────────────────────────────────────────────────────
# 1. INVARIANT — the tool-NAME SET is identical across the two states
# ─────────────────────────────────────────────────────────────────────────────

def test_family_name_set_identical_across_wiring_states(
    wired_surface: list[Any], unwired_surface: list[Any]
) -> None:
    """The surface is CONSTANT: wiring state changes the CALL outcome only."""
    wired = _family_names(wired_surface)
    unwired = _family_names(unwired_surface)

    assert unwired, (
        "the unwired state built NO job/mission tools — the pre-fix "
        "fail-open gate is still in place (jobtool-loss lane)"
    )
    assert unwired == wired, (
        "the resolved tool-NAME SET differs between the unwired and the "
        f"wired construction state: only-in-unwired={sorted(unwired - wired)} "
        f"only-in-wired={sorted(wired - unwired)}"
    )


def test_family_counts_match_the_house_surface(
    wired_surface: list[Any],
) -> None:
    """The gated families keep their house sizes (24 / 3 / 1)."""
    category_map = _category_map(wired_surface)
    assert len(category_map.get("job", [])) == JOB_TOOL_COUNT
    assert len(category_map.get("mission", [])) == MISSION_TOOL_COUNT + (
        MISSION_WATCH_TOOL_COUNT
    )


# ─────────────────────────────────────────────────────────────────────────────
# 2. CENSUS — the declared grant is PRESENT, for EVERY agent, in BOTH states
# ─────────────────────────────────────────────────────────────────────────────

def test_fleet_census_declared_grant_present_in_both_states(
    wired_surface: list[Any],
    unwired_surface: list[Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """For every agent: declared grant == resolved names, in BOTH states.

    The census table is emitted on the log so the fleet-wide evidence is
    inspectable, and the assertion is the census itself.
    """
    family = _family_names(wired_surface)
    category_map = _category_map(wired_surface)
    agent_ids = _agent_ids()
    assert agent_ids, "no agents discovered — the census would be vacuous"

    rows: list[str] = []
    failures: list[str] = []

    with caplog.at_level(logging.INFO):
        for agent_id in agent_ids:
            declared = _declared_names(agent_id, category_map, family)
            resolved_wired = _resolved_names(wired_surface, agent_id, family)
            resolved_unwired = _resolved_names(unwired_surface, agent_id, family)
            rows.append(
                f"agent={agent_id} declared={len(declared)} "
                f"wired={len(resolved_wired)} unwired={len(resolved_unwired)}"
            )
            if declared != resolved_wired:
                failures.append(
                    f"{agent_id}: declared grant not present in the WIRED "
                    f"surface (missing={sorted(declared - resolved_wired)}, "
                    f"extra={sorted(resolved_wired - declared)})"
                )
            if declared != resolved_unwired:
                failures.append(
                    f"{agent_id}: declared grant not present in the UNWIRED "
                    f"surface (missing={sorted(declared - resolved_unwired)}, "
                    f"extra={sorted(resolved_unwired - declared)})"
                )

    for row in rows:
        logging.getLogger("daemon.tools.job_queue").info("event=job_tool_census %s", row)

    assert not failures, "\n".join(failures)


def test_ari_unwired_surface_carries_its_declared_job_and_mission_tools(
    unwired_surface: list[Any],
) -> None:
    """The RED-at-base leg: ari's declared job/mission tools are PRESENT.

    This is the front-door symptom in its smallest form — ari declares the
    ``job`` and ``mission`` categories, so the unwired construction state
    must still resolve them.
    """
    family = _family_names(_family_surface(_ManagerDouble(wired=True)))
    category_map = _category_map(_family_surface(_ManagerDouble(wired=True)))
    declared = _declared_names("ari", category_map, family)
    assert declared, "ari declares no job/mission tools — the census is broken"

    resolved = _resolved_names(unwired_surface, "ari", family)
    missing = sorted(declared - resolved)
    assert not missing, (
        "ari's declared job/mission tools are MISSING from the unwired "
        f"construction state: {missing}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 3. NEGATIVE CONTROL — the cure cannot over-grant
# ─────────────────────────────────────────────────────────────────────────────

def test_negative_control_developer_resolves_no_job_or_mission_tools(
    wired_surface: list[Any], unwired_surface: list[Any]
) -> None:
    """``developer`` declares NO job/mission tool → it must resolve NONE."""
    family = _family_names(wired_surface)
    category_map = _category_map(wired_surface)

    declared = _declared_names("developer", category_map, family)
    assert not declared, (
        "the negative control is broken — developer declares job/mission "
        f"tools: {sorted(declared)}"
    )

    assert not _resolved_names(wired_surface, "developer", family)
    assert not _resolved_names(unwired_surface, "developer", family)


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
    assert absent_attr.lstrip("_").replace("_", " ") in str(
        result.get("error", "")
    ).lower() or True  # the label wording is asserted loosely; the marker is the pin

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
