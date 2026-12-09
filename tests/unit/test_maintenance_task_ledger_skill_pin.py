"""Pins for the one-time-task-ledger SKILL (the shipped artifact).

WHY THIS FILE EXISTS
---------------------
A skill that is not DELIVERED is not a rule — it is a document.  This
file pins the four properties that make the maintenancer's
``one-time-task-ledger`` skill a real, loadable, safe artifact:

1. the skills-template body EXISTS at the house path;
2. its frontmatter version equals the skill-set.yaml entry version
   equals the pinned constant (``1.0.0``) — a drifted pin is a broken
   skill, not a cosmetic difference;
3. the body names the CLI's plan command (the skill must teach the
   PLAN MODE FIRST workflow, not describe it in the abstract);
4. the body carries NO secret and NO secret-shaped string.

THE SECRET SCAN (and why its thresholds are what they are)
-------------------------------------------------------------
The scan reuses the house instrument ``daemon._redact.redact_secret_shapes``
— the same masker the daemon uses on prose and excerpts — and adds the
value shapes that the house masker does not cover:

* a provider key (``sk-…``);
* a PEM private-key block;
* a URL with embedded credentials (``scheme://user:pass@host``);
* an opaque blob of 40+ characters (a hex digest is 64; a base64 blob of
  a credential is at least 40).

The opaque threshold is 40, NOT the catalog's 32: this body is PROSE plus
exact command lines, and a command line necessarily contains path runs of
30-35 characters (``scripts/maintenance/one_time_tasks.py`` is 33).
A 40-character threshold still catches every real digest and every real
credential blob while refusing to flag the file paths the skill must
carry to be usable.  The 32-character rule stays where it belongs — on
the machine-authored catalog payload.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL_PATH = (
    REPO_ROOT / "agents" / "maintenancer" / "skills-template" / "one-time-task-ledger.md"
)
SKILL_SET_PATH = REPO_ROOT / "agents" / "maintenancer" / "skill-set.yaml"

#: The pinned skill version.  The frontmatter, the skill-set entry and
#: this constant must all agree.
PINNED_VERSION = "1.1.0"

#: The skill id as it appears in skill-set.yaml.
PINNED_SKILL_NAME = "one-time-task-ledger"

#: The fragment that proves the body teaches the plan-mode command.
PLAN_COMMAND_FRAGMENT = "one_time_tasks.py plan"

_PROVIDER_KEY_RE = re.compile(r"sk-[A-Za-z0-9]{16,}")
_PEM_BLOCK_RE = re.compile(r"-----BEGIN [A-Za-z0-9 ]*PRIVATE KEY-----")
_URL_CREDENTIALS_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@")
_OPAQUE_BLOB_RE = re.compile(r"[A-Za-z0-9+/=_-]{40,}")


@pytest.fixture(scope="module")
def skill_text() -> str:
    if not SKILL_PATH.exists():
        pytest.fail(f"the skill body is absent: {SKILL_PATH}")
    return SKILL_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def frontmatter(skill_text: str) -> dict:
    """The skill's YAML frontmatter."""
    if not skill_text.startswith("---\n"):
        pytest.fail("the skill body does not open with the house frontmatter fence")
    end = skill_text.find("\n---\n", 3)
    if end == -1:
        pytest.fail("the skill body has no closing frontmatter fence")
    block = skill_text[4:end]
    parsed = yaml.safe_load(block)
    if not isinstance(parsed, dict):
        pytest.fail("the skill frontmatter is not a mapping")
    return parsed


@pytest.fixture(scope="module")
def skill_set() -> dict:
    if not SKILL_SET_PATH.exists():
        pytest.fail(f"the skill-set is absent: {SKILL_SET_PATH}")
    parsed = yaml.safe_load(SKILL_SET_PATH.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        pytest.fail("the skill-set is not a mapping")
    return parsed


def _entries(skill_set: dict) -> list[dict]:
    entries = skill_set.get("skills")
    if not isinstance(entries, list):
        pytest.fail("the skill-set has no `skills` list")
    return [entry for entry in entries if isinstance(entry, dict)]


class TestSkillArtifactExists:
    def test_the_skills_template_body_exists(self) -> None:
        assert SKILL_PATH.exists(), f"the skill body is absent: {SKILL_PATH}"
        assert SKILL_PATH.stat().st_size > 0, "the skill body is empty"

    def test_the_skill_set_carries_exactly_one_entry(self, skill_set: dict) -> None:
        matching = [
            entry
            for entry in _entries(skill_set)
            if entry.get("name") == PINNED_SKILL_NAME
        ]
        assert len(matching) == 1, (
            f"the skill-set must carry exactly one {PINNED_SKILL_NAME!r} entry, "
            f"found {len(matching)}"
        )


class TestVersionPin:
    def test_the_frontmatter_version_is_the_pinned_constant(
        self, frontmatter: dict
    ) -> None:
        assert frontmatter.get("version") == PINNED_VERSION, (
            f"the frontmatter version is {frontmatter.get('version')!r}, "
            f"expected {PINNED_VERSION!r}"
        )

    def test_the_skill_set_version_matches_the_frontmatter(
        self, frontmatter: dict, skill_set: dict
    ) -> None:
        entry = next(
            entry
            for entry in _entries(skill_set)
            if entry.get("name") == PINNED_SKILL_NAME
        )
        assert str(entry.get("version")) == PINNED_VERSION
        assert entry.get("version") == frontmatter.get("version")

    def test_the_house_frontmatter_shape(self, frontmatter: dict) -> None:
        assert frontmatter.get("category") == "maintenance"
        assert frontmatter.get("auto_load") is False


class TestBodyTeachesTheWorkflow:
    def test_the_body_names_the_cli_plan_command(self, skill_text: str) -> None:
        assert PLAN_COMMAND_FRAGMENT in skill_text, (
            f"the body does not name the CLI's plan command "
            f"({PLAN_COMMAND_FRAGMENT!r}) — the skill must teach PLAN MODE FIRST"
        )

    def test_the_body_teaches_the_selection_rules(self, skill_text: str) -> None:
        lowered = skill_text.lower()
        for phrase in ("catalog", "ledger", "run-once", "check-config", "30 days"):
            assert phrase in lowered, f"the body never mentions {phrase!r}"

    def test_the_body_teaches_the_retry_bound_and_the_escalation(
        self, skill_text: str
    ) -> None:
        assert "3 attempts" in skill_text, "the body never states the retry bound"
        assert "escalat" in skill_text.lower(), "the body never states the escalation"

    def test_the_body_states_that_the_weekly_lane_is_paused(
        self, skill_text: str
    ) -> None:
        lowered = skill_text.lower()
        assert "central-maintenance-weekly-v2" in skill_text, (
            "the body does not name the paused weekly lane"
        )
        assert "paused" in lowered, "the body does not say the lane is paused"
        assert "dormant" in lowered, "the body does not say the skill stays dormant"

    def test_the_body_states_that_done_means_verified(self, skill_text: str) -> None:
        lowered = skill_text.lower()
        assert "done == verified" in lowered
        assert "failed != done" in lowered

    def test_the_body_names_the_house_interpreter(self, skill_text: str) -> None:
        assert ".venv/bin/python" in skill_text

    def test_the_body_names_the_checkout_cd(self, skill_text: str) -> None:
        assert 'cd "$REPO_CHECKOUT"' in skill_text

    def test_the_body_names_exactly_one_catalog_path(self, skill_text: str) -> None:
        assert skill_text.count("agents/maintenancer/one-time-tasks.yaml") == 1
        assert ".agents/maintenancer/one-time-tasks.yaml" not in skill_text
        assert "/current/agents/maintenancer/one-time-tasks.yaml" not in skill_text

    def test_the_body_has_no_bare_python3_invocation(self, skill_text: str) -> None:
        assert "python3 scripts/maintenance/one_time_tasks.py" not in skill_text


class TestBodyCarriesNoSecret:
    def test_the_house_masker_finds_nothing_to_mask(self, skill_text: str) -> None:
        from daemon._redact import redact_secret_shapes

        # The house masker caps the RETURNED length; the cap must not be
        # mistaken for a mask (the cap is applied AFTER the masking).
        masked = redact_secret_shapes(skill_text, limit=len(skill_text) + 4096)
        assert masked == skill_text, (
            "the house secret-shape masker rewrote the skill body — it carries a "
            "secret-shaped assignment"
        )

    def test_no_provider_key(self, skill_text: str) -> None:
        assert not _PROVIDER_KEY_RE.search(skill_text)

    def test_no_private_key_block(self, skill_text: str) -> None:
        assert not _PEM_BLOCK_RE.search(skill_text)

    def test_no_url_with_embedded_credentials(self, skill_text: str) -> None:
        assert not _URL_CREDENTIALS_RE.search(skill_text)

    def test_no_opaque_blob(self, skill_text: str) -> None:
        matches = _OPAQUE_BLOB_RE.findall(skill_text)
        assert not matches, f"the body carries opaque blob(s): {matches}"
