"""Pins for the amended ``--allow-stale-stage`` override semantics (v0.33.21).

The categorical "never --allow-stale-stage" rule was generalised from ONE case
(v0.33.17) where the drift DID carry code; its load-bearing reason is a content
invariant — A RELEASE IS THE TIP — measured ABSENT in the v0.33.20 stage, which
carried an identical SOURCE CLOSURE.  The amended form permits the override iff
three MEASUREMENTS hold (see docs/runbooks/upgrade-drills.md §A.5).
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DRILLS = REPO_ROOT / "docs" / "runbooks" / "upgrade-drills.md"
SONIC_WF = REPO_ROOT / "agents" / "sonic-developer" / "workflow.md"
ADAPTIVE_WF = REPO_ROOT / "agents" / "adaptive-developer" / "workflow.md"

SHIPPED_SET = (
    "daemon/ agents/ frontend/ plugins/ scripts/ docs/guidelines/ config.yaml "
    "launcher.sh pyproject.toml .agents/shared/metrics/ "
    ".agents/shared/planning/tool-usage-metrics-p1/"
)


def test_drills_section_a5_carries_three_conditions():
    text = DRILLS.read_text(encoding="utf-8")
    assert "Amended semantics (measurement, not category)." in text
    # (a) empty closure diff over the shipped set
    assert "closure diff over the SHIPPED SET is EMPTY" in text
    assert SHIPPED_SET in text
    # (b) descendant of the tag
    assert "git merge-base --is-ancestor <tag> <wave-sha>" in text
    # (c) exactly one journal row
    assert "EXACTLY ONE `stage_freshness_override` row" in text
    assert "reason=non-tip-tree" in text


def test_drills_never_byte_identical_for_source_closure():
    text = DRILLS.read_text(encoding="utf-8")
    # the standing claim uses "identical SOURCE CLOSURE", never "byte-identical"
    # for the source-closure assertion
    assert 'identical SOURCE CLOSURE' in text
    # the amended A.5 block names the forbidden claim explicitly
    start = text.index("### A.5")
    end = text.index("### A.6")
    block = text[start:end]
    assert "NEVER \"byte-identical\"" in block


def test_drills_a1_amended():
    text = DRILLS.read_text(encoding="utf-8")
    assert "override is permitted ONLY under the three measurements in §A.5" in text


def test_drills_a6_amended():
    text = DRILLS.read_text(encoding="utf-8")
    assert "three measurements in §A.5 hold" in text
    assert "It is never the normal path." in text


def test_drills_non_tip_tree_row_amended():
    text = DRILLS.read_text(encoding="utf-8")
    assert "Standing claim: \"identical SOURCE CLOSURE\"" in text
    assert "The override is never the normal path." in text


def test_workflow_files_carry_measurement():
    for p in (SONIC_WF, ADAPTIVE_WF):
        text = p.read_text(encoding="utf-8")
        assert "identical SOURCE CLOSURE" in text
        assert "never \"byte-identical\"" in text
        assert "never the normal path." in text
        # three conditions present
        assert "(a) the closure diff" in text
        assert "(b) the review+test wave" in text
        assert "(c) the install journal" in text


def test_prompt_artifact_baseline_count():
    baseline = REPO_ROOT / "agents" / ".prompt-artifacts.sha256"
    lines = [ln for ln in baseline.read_text().splitlines() if ln.strip()]
    assert len(lines) == 253
