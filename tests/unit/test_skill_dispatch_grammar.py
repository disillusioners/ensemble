"""D6 — the dispatch-grammar contract for the Phase-2 cleanup skills.

The in-flight detector recognises the typed token ONLY as the FINAL
NON-EMPTY LINE of a commission text, matching ``^kind=[a-z][a-z-]*$``
exactly. A mid-string mention (``COMMISSION — kind=disk-cleanup — …``)
returns ``None`` — and for a row created after the legacy boundary
``2026-12-01T05:52:43.970991Z`` a ``None`` classification is invisible to
the detector FOREVER, because the legacy fallback is gated to pre-boundary
rows only. The skills are what teach every future writer, so the skill
text itself is pinned here.

TWO PARTS, and the split matters:

* **Part 1 — ALWAYS RUNS, NON-VACUOUS ON THIS BRANCH.** The documented
  ``kind=`` example is extracted FROM THE SKILL FILE and asserted to be a
  bare line matching ``^kind=[a-z][a-z-]*$`` — nothing before or after it
  on that line. A text-presence grep would only prove the string exists;
  this proves the documented example IS the shape the grammar accepts.

* **Part 2 — RUNS WHEN THE REAL PARSER IS IMPORTABLE.** The REAL
  ``disk_inflight_detector.extract_kind_token`` is imported via
  ``pytest.importorskip`` (loud reason naming the missing module) and the
  extracted example is fed to it, asserting a match; the mid-string
  counter-example is fed too, asserting ``None``. On THIS branch the
  detector is NOT importable (``importlib.util.find_spec(
  "disk_inflight_detector")`` is ``None``; ``scripts/maintenance/``
  carries only ``disk_sweep_fence.sh``), so Part 2 SKIPS here with that
  reason and becomes DECISIVE on the merged tree. Part 2 is NEVER faked
  with a copied parser.

Test B pins coverage: every skill template that dispatches a cleanup lane
must carry the instruction, and any skills-template file that mentions
``kind=`` must be registered in ``DISPATCHING_SKILLS`` — so a future skill
cannot carry the token without the instruction.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_ROOT = REPO_ROOT / "agents"

#: ^kind=[a-z][a-z-]*$ — the detector's exact grammar (extract_kind_token).
GRAMMAR = re.compile(r"kind=([a-z][a-z-]*)")

#: The skill templates that dispatch a cleanup lane, mapped to the set of
#: tokens whose commissions they may write. ari both triggers the sweep
#: (the standing order / rule 7 "ONE deep clean per run") and gates the
#: reclaim lane (rule 5 "AT MOST ONE reclaim lane per 24h"), so it carries
#: both tokens.
DISPATCHING_SKILLS: dict[str, frozenset[str]] = {
    "agents/giter/skills-template/worktree-reclaim.md": frozenset({"worktree-reclaim"}),
    "agents/maintenancer/skills-template/lane-disk-sweep.md": frozenset({"disk-cleanup"}),
    "agents/ari/skills-template/resource-threshold-response.md": frozenset(
        {"disk-cleanup", "worktree-reclaim"}
    ),
}

#: The legacy fallback boundary — a post-boundary row that classifies as
#: unstamped is invisible to the detector FOREVER.
LEGACY_BOUNDARY = "2026-12-01T05:52:43.970991Z"

#: The instruction phrase every dispatching skill must carry.
INSTRUCTION_PHRASE = "FINAL non-empty line"


def _skill(skill: str) -> Path:
    return REPO_ROOT / skill


def _bare_kind_lines(path: Path) -> list[str]:
    """Stripped lines that ARE a bare ``kind=<token>`` (nothing else on the line).

    A line qualifies only when its STRIPPED content full-matches the
    detector grammar; a mid-string mention shares its line with other text
    and therefore never qualifies.
    """
    out: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if GRAMMAR.fullmatch(stripped):
            out.append(stripped)
    return out


# ---------------------------------------------------------------------------
# Test A — the documented example actually works
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("skill,expected", sorted(DISPATCHING_SKILLS.items()))
def test_part1_documented_kind_example_is_a_bare_grammar_valid_line(
    skill: str, expected: frozenset[str]
) -> None:
    """Part 1 — ALWAYS RUNS, non-vacuous on this branch.

    Extracts the documented ``kind=`` example FROM THE SKILL FILE and
    asserts each extracted line is BARE (nothing before or after the token
    on that line) and matches the detector grammar ``^kind=[a-z][a-z-]*$``
    exactly, and that every token the skill may dispatch is documented as
    such a bare line.
    """
    path = _skill(skill)
    assert path.is_file(), f"dispatching skill missing: {skill}"
    lines = _bare_kind_lines(path)
    assert lines, (
        f"{skill}: no bare documented kind= line found — the example is "
        "mid-string, carries trailing text, or is absent"
    )
    found = {GRAMMAR.fullmatch(line).group(1) for line in lines}
    missing = expected - found
    assert not missing, (
        f"{skill}: documented bare kind= lines {sorted(found)} do not cover "
        f"the tokens this skill dispatches: {sorted(missing)}"
    )


def test_part2_documented_kind_example_matches_the_real_parser() -> None:
    """Part 2 — DECISIVE ON THE MERGED TREE; SKIPS on this branch.

    Feeds the extracted documented example to the REAL
    ``disk_inflight_detector.extract_kind_token`` and asserts a match,
    then feeds the mid-string / colon-form counter-examples and asserts
    ``None``. On this branch the detector is NOT importable
    (``importlib.util.find_spec("disk_inflight_detector")`` is ``None``;
    ``scripts/maintenance/`` carries only ``disk_sweep_fence.sh``), so the
    skip below fires with that reason. NEVER faked with a copied parser.
    """
    detector_dir = REPO_ROOT / "scripts" / "maintenance"
    if not (detector_dir / "disk_inflight_detector.py").is_file():
        pytest.skip(
            "REAL PARSER ABSENT on this tree: importlib.util.find_spec("
            "'disk_inflight_detector') is None and scripts/maintenance/ "
            "carries only disk_sweep_fence.sh — Part 1 above is the "
            "non-vacuous check on this branch; Part 2 becomes decisive once "
            "the sibling branch merges and the real extract_kind_token is "
            "importable"
        )
    sys.path.insert(0, str(detector_dir))
    try:
        real = pytest.importorskip(
            "disk_inflight_detector",
            reason="the REAL disk_inflight_detector.extract_kind_token parser is required for Part 2",
        )
    finally:
        sys.path.pop(0)
    extract = getattr(real, "extract_kind_token", None)
    assert extract is not None, "disk_inflight_detector.extract_kind_token is missing"
    for skill in DISPATCHING_SKILLS:
        for line in _bare_kind_lines(_skill(skill)):
            expected_token = line.split("=", 1)[1]
            assert extract(line) == expected_token, (
                f"{skill}: the documented example {line!r} does NOT match the "
                "real extract_kind_token grammar"
            )
    # The counter-example shapes must stay failures in the real grammar.
    assert extract("COMMISSION — kind=disk-cleanup — …") is None
    assert extract("kind: disk-cleanup") is None
    assert extract("kind=Disk-Cleanup") is None


# ---------------------------------------------------------------------------
# Test B — no skill dispatches a cleanup lane without the instruction
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("skill", sorted(DISPATCHING_SKILLS))
def test_dispatching_skill_carries_the_kind_instruction(skill: str) -> None:
    """Test B — every cleanup-dispatching skill carries the instruction.

    Asserts the FINAL-non-empty-line instruction phrase, the counter-example
    failure mode (``None``), and the legacy boundary that makes a mid-string
    form fatal for a post-boundary row.
    """
    text = _skill(skill).read_text(encoding="utf-8", errors="replace")
    assert INSTRUCTION_PHRASE in text, (
        f"{skill}: the '{INSTRUCTION_PHRASE}' instruction is absent"
    )
    assert "None" in text, f"{skill}: the counter-example failure mode (None) is absent"
    assert LEGACY_BOUNDARY in text, (
        f"{skill}: the legacy boundary {LEGACY_BOUNDARY} is absent"
    )


def test_any_skill_template_mentioning_kind_is_registered() -> None:
    """A future skills-template that mentions ``kind=`` must be registered.

    Implements "a future skill cannot be added without it": any file under
    ``agents/*/skills-template/`` containing the literal ``kind=`` must
    appear in ``DISPATCHING_SKILLS`` and therefore carry the bare
    documented example and the instruction.
    """
    unregistered: list[str] = []
    for path in sorted(TEMPLATE_ROOT.glob("*/skills-template/*.md")):
        rel = path.relative_to(REPO_ROOT).as_posix()
        if "kind=" in path.read_text(encoding="utf-8", errors="replace") and rel not in DISPATCHING_SKILLS:
            unregistered.append(rel)
    assert not unregistered, (
        "skills-template files mention kind= without being registered in "
        f"DISPATCHING_SKILLS (a dispatching skill cannot skip the "
        f"instruction): {unregistered}"
    )
