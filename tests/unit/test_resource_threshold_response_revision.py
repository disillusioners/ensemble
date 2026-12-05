"""Revision guard for agents/ari/skills-template/resource-threshold-response.md (v1.3.0).

Pins the strict-superset contract of the new revision against the captured
v1.2.2 body, the version agreement between the skill frontmatter and
agents/ari/skill-set.yaml, the seven ranked reclaim classes, the velocity
trigger, and FIXTURE 6 (ceiling vs bytes).
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL = REPO_ROOT / "agents" / "ari" / "skills-template" / "resource-threshold-response.md"
SKILL_SET = REPO_ROOT / "agents" / "ari" / "skill-set.yaml"
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "resource_threshold_response" / "v1.2.2.md"
#: The VELOCITY machine whose constants the policy body must mirror (M3).
VELOCITY_PATH = REPO_ROOT / "scripts" / "maintenance" / "disk_velocity.py"

#: The policy body's machine-readable constant block: ``NAME = value`` lines.
POLICY_CONST_RE = re.compile(r"^(VELOCITY_[A-Z_]+) = ([0-9]+(?:\.[0-9]+)?)$")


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
    assert "21600" in text
    assert "6 h" in text
    assert "4 samples" in text
    assert "2 adjacent intervals" in text
    assert "3600" in text
    assert "13.9" in text
    assert "0.5" in text
    assert "6.95" in text
    assert "7462505676" in text
    # the machine emits a RATE band and a SEPARATE projection band
    assert "low_bytes_per_hour" in text
    assert "high_bytes_per_hour" in text
    assert "low_s" in text and "high_s" in text
    assert "1.26" in text and "6.388" in text
    assert "is_point" in text
    # the old, superseded framing must be gone
    for stale in ("2.2 h .. 24 h", "20.85", "30 minutes rolling", "3 samples minimum"):
        assert stale not in text, "stale velocity framing survived: %r" % stale
    assert "NEVER a point estimate" in text or "never a point estimate" in text.lower()


def test_fixture6_ceiling_vs_bytes():
    text = SKILL.read_text()
    assert "percentage is a CEILING" in text
    assert "action selects on BYTES" in text


def test_tmp_enumeration_refused_by_construction():
    text = SKILL.read_text()
    assert "REFUSED_ENUMERATION_ERROR" in text
    assert "BY CONSTRUCTION" in text


# ─────────────────────────────────────────────────────────────────────────────
# The drift tripwire — the policy body must mirror the CODE's constants
# ─────────────────────────────────────────────────────────────────────────────


def _load_velocity_module():
    """Import scripts/maintenance/disk_velocity.py BY PATH (mirror of M3's test).

    SKIPS EXPLICITLY when the module is absent from this tree — the sibling
    module that owns it may not have merged yet — naming what is missing.
    """
    if not VELOCITY_PATH.is_file():
        pytest.skip(
            "VELOCITY MODULE ABSENT on this tree: scripts/maintenance/"
            "disk_velocity.py does not exist here (the sibling module that "
            "owns the velocity machine has not merged into this branch), so "
            "the policy/code drift tripwire cannot compare anything — the "
            "policy constants are unverified until that module lands"
        )
    spec = importlib.util.spec_from_file_location("disk_velocity_under_test", VELOCITY_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _policy_velocity_constants() -> dict[str, float]:
    """The constants the POLICY body states, parsed from its fenced block."""
    text = SKILL.read_text()
    assert "## Velocity trigger" in text, "the velocity trigger section is absent"
    section = text.split("## Velocity trigger", 1)[1].split("## Event-driven triggers", 1)[0]
    block = re.search(r"```text\n(.*?)```", section, re.S)
    assert block, "the velocity section carries no machine-readable ```text constant block"
    out: dict[str, float] = {}
    for line in block.group(1).splitlines():
        line = line.strip()
        if not line:
            continue
        m = POLICY_CONST_RE.match(line)
        assert m, "unparsable line in the policy constant block: %r" % line
        out[m.group(1)] = float(m.group(2))
    return out


def test_velocity_policy_constants_match_the_code():
    """DRIFT TRIPWIRE — the policy body states the CODE's constants.

    Reads the constants out of scripts/maintenance/disk_velocity.py by path
    and asserts the policy body's fenced block states the SAME names and the
    SAME values. It goes RED when the policy states a number the code does
    not use, and when the code grows a constant the policy does not mention.
    """
    velocity = _load_velocity_module()
    policy = _policy_velocity_constants()

    code_numeric = {
        name: value
        for name, value in vars(velocity).items()
        if name.startswith("VELOCITY_") and isinstance(value, (int, float))
        and not isinstance(value, bool)
    }
    assert code_numeric, "the velocity module exposes no numeric VELOCITY_* constant"
    assert set(policy) == set(code_numeric), (
        "the policy's velocity constant names %s differ from the code's %s"
        % (sorted(policy), sorted(code_numeric))
    )
    for name, value in sorted(code_numeric.items()):
        stated = policy[name]
        assert stated == pytest.approx(float(value), rel=1e-9), (
            "the policy body states %s = %s but the code uses %s"
            % (name, stated, value)
        )


def test_velocity_policy_names_the_code_contract_version():
    """The contract version the code declares is stated in the policy body."""
    velocity = _load_velocity_module()
    version = getattr(velocity, "VELOCITY_CONTRACT_VERSION", None)
    assert version, "the velocity module declares no VELOCITY_CONTRACT_VERSION"
    assert version in SKILL.read_text(), (
        "the policy body does not name the velocity contract version %s" % version
    )
