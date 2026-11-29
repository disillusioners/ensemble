"""Phase 0 Quick Wins QW1–QW6 — behaviour + kill-switch regression tests.

Each quick win gets both enabled (default) and disabled (``=0``) leg tests.
The bash / proc head+tail truncation is asserted UNCONDITIONAL: no kill switch
restores the legacy front-slice (that front-slice was the bug).
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from daemon.services.context_messages import (
    _dedupe_turn1_skills,
    POK_METADATA_SECTION_CAP_CHARS,
    _build_blueprint_block_text,
    _format_project_json_section,
    blueprint_progressive_enabled,
    metadata_absolute_cap_enabled,
)
from daemon.services.skill_identity_dedupe import (
    strip_duplicate_skill_sections,
    turn1_skill_dedup_enabled,
)
from daemon.tools._schema_registry import openai_tool_payloads, slim_docstrings_enabled
from daemon.tools._tail_truncate import (
    HEAD_CHARS,
    MAX_OUTPUT_LINES,
    TAIL_CHARS,
    bash_compact_enabled,
    cap_lines,
    compact_bash_output,
    strip_ansi,
    tail_truncate,
)
from daemon.tools.instance import create_instance_tools
from daemon.tools.proc_tools import proc_logs_bound_enabled, proc_logs_line_cap


def _set(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setenv(name, value)


# ---------------------------------------------------------------------------
# QW1 — slim docstrings + _full_doc_ swap
# ---------------------------------------------------------------------------


def _target_descriptions() -> dict[str, str]:
    manager = MagicMock(name="InstanceManager")
    manager.config.llm.allowed_models = []
    manager.config.daemon.port = 0
    payloads = openai_tool_payloads(
        create_instance_tools(manager, "qw1-test", "leader")
    )
    return {
        p["function"]["name"]: p["function"]["description"]
        for p in payloads
        if p["function"]["name"] in {"spawn_instance", "send_message"}
    }


def test_qw1_default_slim(monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, "ENSEMBLE_SLIM_TOOL_DOCSTRINGS", "1")
    assert slim_docstrings_enabled() is True
    descs = _target_descriptions()
    for name, desc in descs.items():
        assert len(desc) < 800, f"{name} description not slim: {len(desc)} chars"
        assert "tool_help(" in desc


def test_qw1_kill_switch_restores_full(monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, "ENSEMBLE_SLIM_TOOL_DOCSTRINGS", "0")
    assert slim_docstrings_enabled() is False
    descs = _target_descriptions()
    assert descs["spawn_instance"].startswith("Spawn a new agent instance and return")
    assert len(descs["send_message"]) > 5_000
    assert "REVIVE" in descs["send_message"] and "PAUSED" in descs["send_message"]


def test_qw1_unset_defaults_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENSEMBLE_SLIM_TOOL_DOCSTRINGS", raising=False)
    assert slim_docstrings_enabled() is True


# ---------------------------------------------------------------------------
# QW2 — tail-preserving truncation + ANSI strip + line cap
# ---------------------------------------------------------------------------


def test_qw2_tail_preserved_with_marker() -> None:
    text = ("X" * 200 + "\n") * 500 + "FAILED tests/x.py::test_y\nEXIT CODE: 1\n"
    out = tail_truncate(text)
    assert out.rstrip().endswith("EXIT CODE: 1")
    assert "FAILED tests/x.py::test_y" in out
    assert "[... " in out and "chars truncated" in out
    assert len(out) < len(text)
    assert len(out) <= HEAD_CHARS + TAIL_CHARS + 200


def test_qw2_short_text_unchanged() -> None:
    text = "short output\nEXIT CODE: 0\n"
    assert tail_truncate(text) == text


def test_qw2_ansi_strip() -> None:
    assert strip_ansi("\x1b[31mRED\x1b[0m \x1b]8;;url\x07link\x1b]8;;\x07") == "RED link"


def test_qw2_line_cap_keeps_tail() -> None:
    lines = [f"line {i}\n" for i in range(100)]
    out = cap_lines("".join(lines), max_lines=20)
    assert "line 99" in out
    assert "lines truncated" in out


def test_qw2_unset_defaults_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENSEMBLE_BASH_COMPACT", raising=False)
    assert bash_compact_enabled() is True


def test_qw2_kill_switch_only_cosmetics(monkeypatch: pytest.MonkeyPatch) -> None:
    text = ("\x1b[31mSETUP\x1b[0m\n" * 3_000) + "EXIT CODE: 1\n"
    _set(monkeypatch, "ENSEMBLE_BASH_COMPACT", "1")
    assert bash_compact_enabled() is True
    on = compact_bash_output(text)
    assert "\x1b[" not in on
    assert on.rstrip().endswith("EXIT CODE: 1")

    _set(monkeypatch, "ENSEMBLE_BASH_COMPACT", "0")
    assert bash_compact_enabled() is False
    off = compact_bash_output(text)
    assert "\x1b[" in off  # ANSI strip disabled (cosmetic)
    assert "EXIT CODE: 1" in off  # head+tail STILL on
    assert len(off) < len(text)  # never reverts to front-slice


# ---------------------------------------------------------------------------
# QW3 — blueprint progressive disclosure
# ---------------------------------------------------------------------------


def _blueprint() -> SimpleNamespace:
    return SimpleNamespace(
        id="bp-1",
        name="Core Architecture",
        kind="core",
        score=1.0,
        content=("The daemon coordinates lifecycle and queues. " * 600)[:25_000],
        file_refs=["daemon/manager.py"],
    )

def _bp_agent_meta(with_blueprint: bool = True) -> SimpleNamespace:
    allow = ["blueprint", "blueprint_get"] if with_blueprint else ["bash", "filesystem"]
    return SimpleNamespace(tools=SimpleNamespace(allow=allow))


def test_qw3_default_compact(monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, "ENSEMBLE_BLUEPRINT_PROGRESSIVE", "1")
    assert blueprint_progressive_enabled() is True
    text = _build_blueprint_block_text([_blueprint()], agent_meta=_bp_agent_meta(True))
    assert "compact index" in text
    assert "blueprint_get" in text
    assert "Summary:" in text
    assert len(text) < 1_000
    assert "The daemon coordinates lifecycle and queues." in text  # 200-char summary present


def test_qw3_unset_defaults_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENSEMBLE_BLUEPRINT_PROGRESSIVE", raising=False)
    assert blueprint_progressive_enabled() is True


def test_qw3_kill_switch_full(monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, "ENSEMBLE_BLUEPRINT_PROGRESSIVE", "0")
    assert blueprint_progressive_enabled() is False
    text = _build_blueprint_block_text([_blueprint()], agent_meta=_bp_agent_meta(True))
    assert text.startswith("Matched Project Blueprints:")
    assert "--- Core Architecture ---" in text
    assert len(text) > 20_000  # full verbatim dump restored


# ---------------------------------------------------------------------------
# QW4 — turn-1 skill dedup
# ---------------------------------------------------------------------------

_DUP_ID = "11111111-1111-4111-8111-111111111111"
_OTHER_ID = "22222222-2222-4222-8222-222222222222"


def _skills_text() -> str:
    return (
        "[System Inject] Relevant skills loaded:\n\n"
        f"📋 **Skill: dev-strategy** (id: {_DUP_ID}, match score: 0.91)\n"
        + "─" * 30
        + "\n"
        + ("AUTOLOAD BODY " * 100)
        + "\n\n"
        + f"📋 **Skill: code-fix** (id: {_OTHER_ID}, match score: 0.61)\n"
        + "─" * 30
        + "\n"
        + ("OTHER BODY " * 10)
        + "\n\nUse `skill_search` tool to find more skills.\n"
    )


def test_qw4_default_strips_duplicate(monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, "ENSEMBLE_SKILL_DEDUP_TURN1", "1")
    assert turn1_skill_dedup_enabled() is True
    out = strip_duplicate_skill_sections(_skills_text(), {_DUP_ID})
    assert "AUTOLOAD BODY" not in out
    assert "OTHER BODY" in out  # no skill omitted
    assert "Use `skill_search`" in out


def test_qw4_unset_defaults_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENSEMBLE_SKILL_DEDUP_TURN1", raising=False)
    assert turn1_skill_dedup_enabled() is True


def test_qw4_kill_switch_keeps_all(monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, "ENSEMBLE_SKILL_DEDUP_TURN1", "0")
    assert turn1_skill_dedup_enabled() is False
    from langchain_core.messages import HumanMessage

    text = _skills_text()
    al_msg = HumanMessage(
        content="auto", additional_kwargs={"auto_load_skill_ids": [_DUP_ID]}
    )
    out = _dedupe_turn1_skills(text, al_msg)
    assert out == text  # kill switch consulted at the wiring layer


def test_qw4_no_ids_noop() -> None:
    text = _skills_text()
    assert strip_duplicate_skill_sections(text, set()) == text
    assert strip_duplicate_skill_sections(None, {_DUP_ID}) is None


# ---------------------------------------------------------------------------
# QW5 — metadata absolute cap
# ---------------------------------------------------------------------------


def _project() -> dict:
    big = "operational ruling text; " * 180
    return {
        "id": "p",
        "name": "n",
        "metadata": {
            "upgrade_policy": big,
            "plane_workspace_discipline": big,
            "deferred_key_rotation": big,
            "plugin_direction_status": big,
            "plugin_architecture_philosophy": big,
            "opendesign_decisions": big,
            "ordinary_key": "x" * 300,
        },
    }


def test_qw5_default_absolute_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, "ENSEMBLE_METADATA_ABSOLUTE_CAP", "1")
    assert metadata_absolute_cap_enabled() is True
    text = _format_project_json_section(_project(), [], agent_id="developer")
    assert len(text) <= POK_METADATA_SECTION_CAP_CHARS
    assert "_omitted_metadata_keys" in text


def test_qw5_priority_critical_survives(monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, "ENSEMBLE_METADATA_ABSOLUTE_CAP", "1")
    text = _format_project_json_section(_project(), [], agent_id="developer")
    # upgrade_policy is the highest-priority key; plugin_* shed first.
    assert "upgrade_policy" in text
    assert "plugin_direction_status" not in text


def test_qw5_unset_defaults_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENSEMBLE_METADATA_ABSOLUTE_CAP", raising=False)
    assert metadata_absolute_cap_enabled() is True


def test_qw5_kill_switch_reopens_hatch(monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, "ENSEMBLE_METADATA_ABSOLUTE_CAP", "0")
    assert metadata_absolute_cap_enabled() is False
    text = _format_project_json_section(_project(), [], agent_id="developer")
    assert len(text) > POK_METADATA_SECTION_CAP_CHARS  # legacy bypass restored
    assert "plugin_direction_status" in text  # allowlisted keys never dropped


def test_qw5_small_metadata_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, "ENSEMBLE_METADATA_ABSOLUTE_CAP", "1")
    text = _format_project_json_section({"id": "p", "metadata": {"k": "v"}}, [])
    assert '"k": "v"' in text
    assert "_omitted_metadata_keys" not in text


# ---------------------------------------------------------------------------
# QW6 — proc_logs bound
# ---------------------------------------------------------------------------


def test_qw6_default_line_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, "ENSEMBLE_PROC_LOGS_BOUND", "1")
    assert proc_logs_bound_enabled() is True
    assert proc_logs_line_cap() == 500


def test_qw6_unset_defaults_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENSEMBLE_PROC_LOGS_BOUND", raising=False)
    assert proc_logs_bound_enabled() is True


def test_qw6_kill_switch_restores_legacy_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, "ENSEMBLE_PROC_LOGS_BOUND", "0")
    assert proc_logs_bound_enabled() is False
    assert proc_logs_line_cap() == 5_000


def test_qw6_tail_truncation_unconditional(monkeypatch: pytest.MonkeyPatch) -> None:
    """Even with the bound kill-switched off, char truncation stays on."""
    _set(monkeypatch, "ENSEMBLE_PROC_LOGS_BOUND", "0")
    text = ("log line\n" * 5_000) + "FATAL: tail failure\n"
    out = tail_truncate(text, max_lines=None)
    assert out.rstrip().endswith("FATAL: tail failure")
    assert len(out) < len(text)


# ---------------------------------------------------------------------------
# QW3 — agent tool availability (dead-pointer prevention)
# ---------------------------------------------------------------------------


def test_qw3_compact_for_agent_with_blueprint_get(monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, "ENSEMBLE_BLUEPRINT_PROGRESSIVE", "1")
    text = _build_blueprint_block_text(
        [_blueprint()], agent_meta=_bp_agent_meta(True)
    )
    assert "compact index" in text
    assert "blueprint_get" in text


def test_qw3_full_for_agent_without_blueprint_get(monkeypatch: pytest.MonkeyPatch) -> None:
    _set(monkeypatch, "ENSEMBLE_BLUEPRINT_PROGRESSIVE", "1")
    text = _build_blueprint_block_text(
        [_blueprint()], agent_meta=_bp_agent_meta(False)
    )
    assert text.startswith("Matched Project Blueprints:")
    assert "--- Core Architecture ---" in text
    assert "blueprint_get" not in text


def test_qw3_agent_has_blueprint_get_helper() -> None:
    from daemon.services.context_messages import _agent_has_blueprint_get

    assert _agent_has_blueprint_get(_bp_agent_meta(True)) is True
    assert _agent_has_blueprint_get(_bp_agent_meta(False)) is False
    assert _agent_has_blueprint_get(None) is False


# ---------------------------------------------------------------------------
# QW5 — Critical Blocker 1: termination under any inputs
# ---------------------------------------------------------------------------


def test_qw5_terminates_when_non_metadata_exceeds_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    """Non-metadata fields alone can exceed the 16,384-char cap; the loop must
    terminate (no hang) and accept the oversized section."""
    _set(monkeypatch, "ENSEMBLE_METADATA_ABSOLUTE_CAP", "1")
    big_description = "y" * 20_000
    project = {
        "id": "p",
        "name": "n",
        "description": big_description,
        "metadata": {"upgrade_policy": "small"},
    }
    text = _format_project_json_section(project, [], agent_id="developer")
    assert len(text) > POK_METADATA_SECTION_CAP_CHARS  # accepted, not hung
    assert '"upgrade_policy": "small"' in text  # critical key survives


# ---------------------------------------------------------------------------
# QW4 — name / project-file id dedup keys
# ---------------------------------------------------------------------------


def test_qw4_dedup_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """Auto-load clone and evolved variant share a name → collapsed."""
    out = strip_duplicate_skill_sections(
        _skills_text(), set(), {"dev-strategy"}
    )
    assert "AUTOLOAD BODY" not in out
    assert "OTHER BODY" in out


def test_qw4_dedup_pf_address_against_pf_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """``pf:<ns>:<name>`` rendered id collapses against the bare name."""
    pf_text = (
        "[System Inject] Relevant skills loaded:\n\n"
        "📋 **Skill: code-fix** (id: pf:proj:code-fix, match score: 0.61)\n"
        + "─" * 30
        + "\n"
        + ("PF BODY " * 20)
        + "\n\nUse `skill_search` tool to find more skills.\n"
    )
    out = strip_duplicate_skill_sections(pf_text, set(), {"code-fix"})
    assert "PF BODY" not in out
    out2 = strip_duplicate_skill_sections(pf_text, {"pf:proj:code-fix"})
    assert "PF BODY" not in out2


def test_qw4_nothing_excluded_returns_original() -> None:
    text = _skills_text()
    assert strip_duplicate_skill_sections(text, set(), set()) == text
