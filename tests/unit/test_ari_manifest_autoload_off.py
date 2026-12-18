"""Post-change pin for the ari ``resource-threshold-response`` auto-load flip.

Module purpose
--------------

This commission flips ``auto_load: true -> false`` for the
``resource-threshold-response`` entry in ``agents/ari/skill-set.yaml``
(see ``agents/ari/skill-set.yaml``). The flip is a DURABILITY GUARD only:
``daemon/services/skill_seed_service.py`` re-seeds the skill_bank row only
when the manifest version is STRICTLY higher, so a same-version (1.3.3)
re-seed is skipped and the live row is untouched. Its job is to stop a
future content bump from silently re-enabling auto-load.

Manifest vs. frontmatter divergence is INTENTIONAL and load-bearing
------------------------------------------------------------------

The skill body ``agents/ari/skills-template/resource-threshold-response.md``
is deliberately NOT touched by this flip. Its frontmatter still reads
``version: 1.3.3`` AND ``auto_load: true``. The frontmatter ``auto_load``
line is pinned VERBATIM by three lineage fixture captures:

* ``tests/fixtures/resource_threshold_response/v1.2.2.md``
* ``tests/fixtures/resource_threshold_response/v1.3.1.md``
* ``tests/fixtures/resource_threshold_response/v1.3.2.md``

Each capture's lineage guard in
``tests/unit/test_resource_threshold_response_revision.py`` iterates every
non-blank fixture line and asserts it survives verbatim in the live body,
with exemption lists asserted at EXACT length (v1.2.2: 3, v1.3.1: 5 plus
the shared 8-line renumbering set, v1.3.2: 8). ``auto_load: true`` is NOT
in any exemption list, so flipping the frontmatter line would break those
guards. The frontmatter line must therefore stay ``auto_load: true``.

The honest levers are the manifest (``agents/ari/skill-set.yaml``) and,
on a future version bump, the skill_bank row. The frontmatter is a
lineage-pinned artifact and is not a lever here.

Pins (post-change repo state)
-----------------------------

1. The ari manifest entry for ``resource-threshold-response`` has
   ``auto_load is False`` and ``version == "1.3.3"``.
2. The skill body frontmatter still reads ``version: 1.3.3`` and
   ``auto_load: true`` (untouched).
3. The manifest and frontmatter auto_load values deliberately differ
   (the divergence is the contract, not drift).
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL_SET_PATH = REPO_ROOT / "agents" / "ari" / "skill-set.yaml"
SKILL_BODY_PATH = REPO_ROOT / "agents" / "ari" / "skills-template" / "resource-threshold-response.md"

SKILL_NAME = "resource-threshold-response"
EXPECTED_VERSION = "1.3.3"


def _load_manifest() -> dict:
    with SKILL_SET_PATH.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    assert isinstance(data, dict), "skill-set.yaml root must be a mapping"
    return data


def _manifest_entry() -> dict:
    manifest = _load_manifest()
    entries = manifest.get("skills", [])
    assert isinstance(entries, list), "'skills' must be a list"
    matches = [e for e in entries if isinstance(e, dict) and e.get("name") == SKILL_NAME]
    assert len(matches) == 1, (
        "expected exactly one manifest entry for %r, found %d" % (SKILL_NAME, len(matches))
    )
    return matches[0]


def _frontmatter_field(text: str, field: str) -> str | None:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    end = None
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            end = i
            break
    if end is None:
        return None
    frontmatter = "\n".join(lines[1:end])
    m = re.search(r"^" + re.escape(field) + r":\s*(.+?)\s*$", frontmatter, re.MULTILINE)
    if not m:
        return None
    return m.group(1).strip().strip('"').strip("'")


def test_manifest_entry_resource_threshold_response_autoload_off() -> None:
    """Manifest lever: auto_load must be False after the flip."""
    entry = _manifest_entry()
    assert entry.get("auto_load") is False, (
        "manifest auto_load for %r must be False, got %r" % (SKILL_NAME, entry.get("auto_load"))
    )


def test_manifest_entry_resource_threshold_response_version_pinned() -> None:
    """Version must NOT be bumped by this flip (stays 1.3.3)."""
    entry = _manifest_entry()
    assert entry.get("version") == EXPECTED_VERSION, (
        "manifest version for %r must stay %r, got %r"
        % (SKILL_NAME, EXPECTED_VERSION, entry.get("version"))
    )


def test_skill_body_frontmatter_version_untouched() -> None:
    """Skill body frontmatter version must remain 1.3.3 (body untouched)."""
    text = SKILL_BODY_PATH.read_text(encoding="utf-8")
    assert _frontmatter_field(text, "version") == EXPECTED_VERSION, (
        "skill body frontmatter version must stay %r, got %r"
        % (EXPECTED_VERSION, _frontmatter_field(text, "version"))
    )


def test_skill_body_frontmatter_auto_load_untouched() -> None:
    """Skill body frontmatter auto_load must remain true (lineage-pinned)."""
    text = SKILL_BODY_PATH.read_text(encoding="utf-8")
    raw = _frontmatter_field(text, "auto_load")
    assert raw == "true", (
        "skill body frontmatter auto_load must stay 'true' (lineage-pinned), got %r" % raw
    )


def test_manifest_and_frontmatter_auto_load_deliberately_diverge() -> None:
    """The divergence between manifest (False) and frontmatter (True) is the contract."""
    entry = _manifest_entry()
    text = SKILL_BODY_PATH.read_text(encoding="utf-8")
    assert entry.get("auto_load") is False
    assert _frontmatter_field(text, "auto_load") == "true"
    assert bool(entry.get("auto_load")) != (_frontmatter_field(text, "auto_load") == "true")
