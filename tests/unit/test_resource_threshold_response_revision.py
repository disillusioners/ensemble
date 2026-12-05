"""Revision guard for agents/ari/skills-template/resource-threshold-response.md (v1.3.0).

Pins the strict-superset contract of the new revision against the captured
v1.2.2 body, the version agreement between the skill frontmatter and
agents/ari/skill-set.yaml, the seven ranked reclaim classes, the velocity
trigger, and FIXTURE 6 (ceiling vs bytes).
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL = REPO_ROOT / "agents" / "ari" / "skills-template" / "resource-threshold-response.md"
SKILL_SET = REPO_ROOT / "agents" / "ari" / "skill-set.yaml"
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "resource_threshold_response" / "v1.2.2.md"


def _frontmatter_version(text: str) -> str:
    m = re.search(r"^version:\s*(.+)$", text, re.MULTILINE)
    assert m, "frontmatter version missing"
    return m.group(1).strip().strip('"')


def _skillset_version(text: str) -> str:
    m = re.search(
        r'name:\s*resource-threshold-response\s*\n\s*version:\s*"([^"]+)"',
        text,
    )
    assert m, "skill-set.yaml version for resource-threshold-response missing"
    return m.group(1)


def test_strict_superset_of_v1_2_2():
    fixture_lines = [ln for ln in FIXTURE.read_text().splitlines() if ln.strip()]
    new_lines = SKILL.read_text().splitlines()
    for ln in fixture_lines:
        if ln.strip() == "version: 1.2.2":
            continue
        assert ln in new_lines, "v1.2.2 line dropped from new body: %r" % ln


def test_versions_agree_and_bumped():
    skill_text = SKILL.read_text()
    ss_text = SKILL_SET.read_text()
    sv = _frontmatter_version(skill_text)
    ssv = _skillset_version(ss_text)
    assert sv == ssv, "frontmatter version %s != skill-set.yaml version %s" % (sv, ssv)
    assert tuple(int(x) for x in sv.split(".")) > (1, 2, 2), "version not > 1.2.2: %s" % sv


def test_seven_ranked_classes_present():
    text = SKILL.read_text()
    fixture_text = FIXTURE.read_text()
    classes = [
        ("journald vacuum", "~2.7 GiB"),
        ("orphaned run-dir scratch", "~9.5-10 GiB"),
        ("/tmp/shakedown-fleet-*", "1,761,275,904 B"),
        ("superseded release-stage trees", "~13.5 GiB"),
        (".pytest-scratch residue", "704,530,663 B"),
        ("user caches", "~4.2 GiB"),
        ("test clones", "~22.9 GiB"),
    ]
    for name, fig in classes:
        assert name in text, "class name missing: %s" % name
        assert fig in text, "byte figure missing for %s: %s" % (name, fig)
        assert name not in fixture_text, "class already present in v1.2.2: %s" % name
    assert text.count("Guard:") >= 7, "each class needs a guard statement"
    assert text.count("Unblock ruling:") >= 7, "each class needs an unblock-ruling statement"


def test_velocity_trigger_states_window_sample_count_band():
    text = SKILL.read_text()
    assert "WINDOW" in text
    assert "SAMPLE-COUNT FLOOR" in text
    assert "30 minutes" in text
    assert "3 samples" in text
    m = re.search(r"2\.2\s*h\s*\.\.\s*24\s*h", text)
    assert m, "explicit band (low..high) missing"
    assert "Band (low..high)" in text
    # must not present a bare point estimate as the only figure
    assert "point estimate" in text.lower() or "never a point" in text.lower()


def test_fixture6_ceiling_vs_bytes():
    text = SKILL.read_text()
    assert "percentage is a CEILING" in text
    assert "action selects on BYTES" in text


def test_tmp_enumeration_refused_by_construction():
    text = SKILL.read_text()
    assert "REFUSED_ENUMERATION_ERROR" in text
    assert "BY CONSTRUCTION" in text
