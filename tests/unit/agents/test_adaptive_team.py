"""Census pins for the adaptive team (adaptive-leader / adaptive-planner / adaptive-plan-reviewer)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
AGENTS_DIR = REPO_ROOT / "agents"


def _load_meta(agent_id: str) -> dict:
    path = AGENTS_DIR / agent_id / "meta.json"
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _real_tool_categories() -> dict:
    from daemon.tools._tool_registry import (
        list_tools_by_category,
        scan_category_module_sources_by_category,
    )

    merged = {
        c: sorted(t)
        for c, t in scan_category_module_sources_by_category().items()
    }
    for c, ts in list_tools_by_category().items():
        merged[c] = sorted(set(merged.get(c, [])) | set(ts))
    return merged


def _resolved_tools(agent_id: str) -> set:
    from daemon.tools.instance import resolve_tool_filter

    meta = _load_meta(agent_id)
    tools = meta.get("tools") or {}
    resolved = resolve_tool_filter(
        allow=tools.get("allow"),
        deny=tools.get("deny"),
        tool_categories=_real_tool_categories(),
    )
    return resolved or set()


def _duty_block() -> str:
    spec = importlib.util.spec_from_file_location(
        "duty_prompts", REPO_ROOT / "tests" / "unit" / "test_anomaly_report_duty_prompts.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.DUTY_BLOCK


_DUTY = _duty_block()


def _canonical_home(agent_id: str) -> Path:
    d = AGENTS_DIR / agent_id
    for home in ("rule.md", "workflow.md", "soul.md"):
        p = d / home
        if p.is_file():
            return p
    raise AssertionError(f"no canonical home for {agent_id}")


# ---------------------------------------------------------------------------
# meta.json parses + tools.allow non-empty
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("agent_id", ["adaptive-leader", "adaptive-planner", "adaptive-plan-reviewer"])
def test_meta_parses_and_allow_nonempty(agent_id):
    meta = _load_meta(agent_id)
    assert isinstance(meta, dict)
    assert meta.get("id") == agent_id
    allow = (meta.get("tools") or {}).get("allow") or []
    assert len(allow) > 0, f"{agent_id} tools.allow must be non-empty"


# ---------------------------------------------------------------------------
# duty block byte-identical and last
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("agent_id", ["adaptive-leader", "adaptive-planner", "adaptive-plan-reviewer"])
def test_duty_block_byte_identical_and_last(agent_id):
    text = _canonical_home(agent_id).read_text(encoding="utf-8")
    assert text.endswith(_DUTY), f"{agent_id} duty block must be byte-identical and last"
    assert text.count("## Reporting Anomalies") == 1


# ---------------------------------------------------------------------------
# adaptive-planner: no write/exec surface
# ---------------------------------------------------------------------------


def test_planner_no_write_exec_surface():
    resolved = _resolved_tools("adaptive-planner")
    for forbidden in ("edit_file", "write_file", "bash", "proc"):
        assert forbidden not in resolved, f"adaptive-planner must not resolve {forbidden}"


# ---------------------------------------------------------------------------
# adaptive-plan-reviewer: council tools present, no write/exec
# ---------------------------------------------------------------------------


def test_reviewer_council_tools_present():
    resolved = _resolved_tools("adaptive-plan-reviewer")
    for tool in ("convene_council", "spawn_councilor", "clear_councilor_errors"):
        assert tool in resolved, f"adaptive-plan-reviewer must resolve {tool}"
    for forbidden in ("edit_file", "write_file", "bash", "proc"):
        assert forbidden not in resolved, f"adaptive-plan-reviewer must not resolve {forbidden}"


# ---------------------------------------------------------------------------
# adaptive-leader: resolved team set == exactly 7 declared members
# ---------------------------------------------------------------------------


FROZEN_ADAPTIVE_LEADER_TEAM = [
    "adaptive-planner", "adaptive-plan-reviewer", "adaptive-developer", "adaptive-coder",
    "adaptive-tester", "adaptive-code-reviewer", "giter", "devops", "maintenancer", "ba",
    "futurer", "explorer", "worker", "wanderer", "kb-writer", "architect",
    "approver", "tester", "tidier", "governor", "aegis",
]

# B3 — Emperor-excluded bench (negative set): these must NOT resolve into
# adaptive-leader's team set.
ADAPTIVE_LEADER_EXCLUDED = [
    "doc-writer", "doc-maintainer", "blueprinter", "designer", "sketcher",
    "critic", "image-comparator", "video-producer", "video-capturer",
    "video-editor", "video-verifier", "gaia", "project-manager", "charter",
    "skill-keeper", "kb-importer", "experiencer", "watcher", "_mother",
    "coder", "developer", "planner", "reviewer", "leader", "ari",
]


def test_leader_resolved_team_set():
    from daemon.registry import get_registry

    registry = get_registry()
    meta = registry.get_resolved("adaptive-leader")
    assert meta is not None
    raw_members = list(meta.team_members or [])
    implied = []
    if meta.tools and meta.tools.allow:
        from daemon.tools._auth import TOOL_REQUIRED_AGENTS

        for category, agents in TOOL_REQUIRED_AGENTS.items():
            if category in meta.tools.allow:
                implied.extend(agents)
    combined = list(raw_members) + implied
    allowed = set()
    for m in combined:
        c = registry.resolve_pure_id(m)
        if c is not None:
            allowed.add(c)

    declared = set(meta.team_members or [])
    # declared members canonicalized
    declared_canonical = {registry.resolve_pure_id(m) for m in declared}
    declared_canonical = {x for x in declared_canonical if x is not None}

    assert allowed == declared_canonical, (
        f"resolved team set {sorted(allowed)} != declared {sorted(declared_canonical)}"
    )
    assert len(allowed) == 21, f"expected 21 declared members, got {len(allowed)}"
    assert allowed == {registry.resolve_pure_id(m) for m in FROZEN_ADAPTIVE_LEADER_TEAM if registry.resolve_pure_id(m) is not None}, (
        f"resolved team set {sorted(allowed)} != frozen 21-list"
    )
    for excluded in ("leader", "developer", "reviewer", "planner", "ari"):
        assert excluded not in allowed, f"{excluded} must not be in adaptive-leader team set"
    for excluded in ADAPTIVE_LEADER_EXCLUDED:
        assert excluded not in allowed, f"{excluded} must not be in adaptive-leader team set"


# ---------------------------------------------------------------------------
# loop caps stated in prompts
# ---------------------------------------------------------------------------


def test_loop_caps_stated():
    leader_surface = "\n".join(
        (AGENTS_DIR / "adaptive-leader" / f).read_text(encoding="utf-8")
        for f in ("rule.md", "workflow.md", "soul.md", "tools_note.md")
        if (AGENTS_DIR / "adaptive-leader" / f).is_file()
    ).lower()
    assert "2 review cycles" in leader_surface, "2 review cycles cap must be stated"
    assert "one governor/council round" in leader_surface, "one council round cap must be stated"


# ---------------------------------------------------------------------------
# adaptive-fix/B1: plan->review terminal-state contract pins
# ---------------------------------------------------------------------------


_LEADER_PROMPT_FILES = ("rule.md", "workflow.md")


def _leader_text() -> str:
    return "\n".join(
        (AGENTS_DIR / "adaptive-leader" / f).read_text(encoding="utf-8")
        for f in _LEADER_PROMPT_FILES
        if (AGENTS_DIR / "adaptive-leader" / f).is_file()
    )


@pytest.mark.parametrize("fname", list(_LEADER_PROMPT_FILES))
def test_terminal_state_vocabulary_present(fname):
    text = (AGENTS_DIR / "adaptive-leader" / fname).read_text(encoding="utf-8")
    for token in ("APPROVED", "DISPOSITIONED", "ESCALATED"):
        assert token in text, f"{fname} must carry {token}"
    for disp in ("folded", "accepted-as-is", "rejected-with-a-reason"):
        assert disp in text, f"{fname} must carry disposition {disp}"
    assert "loop-terminal-state:" in text, f"{fname} must carry loop-terminal-state: report line"
    assert "open-objections:" in text, f"{fname} must carry open-objections: report line"


@pytest.mark.parametrize("fname", list(_LEADER_PROMPT_FILES))
def test_cap_clause_no_decide_and_proceed(fname):
    text = (AGENTS_DIR / "adaptive-leader" / fname).read_text(encoding="utf-8").lower()
    assert "decide and proceed" not in text, f"{fname} cap clause must not say 'decide and proceed'"
    assert "proceed" not in text, f"{fname} must not use 'proceed' as the cap terminal action"


def test_recorded_state_report_lines_required():
    text = _leader_text()
    assert "loop-terminal-state: <APPROVED|DISPOSITIONED|ESCALATED>" in text
    assert "open-objections: N" in text


# ---------------------------------------------------------------------------
# 2026-12-26 (mutation m6): self-edit policy text must contain NO "pending".
# Scope: the self-edit policy sections of adaptive-leader/rule.md
# ("## Self-edit policy (B5 ...") and adaptive-leader/workflow.md
# ("## Self-edit policy (cross-reference)"), up to the next "## " heading
# (or EOF). An unrelated legitimate "pending" elsewhere cannot false-red.
# ---------------------------------------------------------------------------


def _adaptive_self_edit_policy_text() -> str:
    parts: list[str] = []
    for fname, heading in (
        ("rule.md", "## Self-edit policy (B5"),
        ("workflow.md", "## Self-edit policy (cross-reference)"),
    ):
        path = AGENTS_DIR / "adaptive-leader" / fname
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        idx = text.find(heading)
        if idx < 0:
            continue
        rest = text[idx:]
        nxt = rest.find("\n## ", len(heading))
        section = rest if nxt < 0 else rest[:nxt]
        parts.append(section)
    return "\n".join(parts)


def test_adaptive_self_edit_policy_no_pending():
    policy = _adaptive_self_edit_policy_text()
    assert "pending" not in policy.lower(), (
        "adaptive-leader self-edit policy must contain no 'pending'"
    )


# ---------------------------------------------------------------------------
# model pin: adaptive-planner and adaptive-plan-reviewer are "agentic"
# ---------------------------------------------------------------------------


def test_adaptive_planner_and_plan_reviewer_llm_model_agentic():
    for agent_id in ("adaptive-planner", "adaptive-plan-reviewer"):
        meta = _load_meta(agent_id)
        assert meta.get("llm_model") == "agentic", (
            f"{agent_id} llm_model must be 'agentic', got {meta.get('llm_model')!r}"
        )
