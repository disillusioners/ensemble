"""Dedupe pins for sonic-leader rule.md vs workflow.md (btcost-r2-m3-leader).

Item B1 of the (c) bucket: de-duplicate the duplicated blocks between
``agents/sonic-leader/rule.md`` and ``agents/sonic-leader/workflow.md``.
The system prompt is composed from BOTH files (``daemon/loader.py``
``load_agent_prompts`` reads ``rule.md`` into ``rule`` and ``workflow.md``
into ``workflow``; ``compose_system_prompt`` concatenates them), so a block
that lives in only ONE file still reaches the agent.  Removing the second
copy costs a few tokens and loses nothing.

This file pins, in both directions:

* (a) NO duplicated block above a named threshold — no shared verbatim
  line longer than 40 chars, and no more than 260 shared 5-grams between
  the two files.
* (b) Each named block appears EXACTLY ONCE across the two files, and its
  canonical occurrence is present (distinctive opening asserted).
* (c) Rule-level inventory — the numbered rule headings 1..15 of
  rule.md (rule 13 = the 2026-12-21 business-analysis rule; rule 14 =
  the 2026-12-22 futuring-counsel rule; rule 15 = the 2026-12-26 bounded
  self-edit policy — the file-write grant lands WITH its policy, so the
  inventory pin is RE-PINNED 1..14 -> 1..15, never loosened) and the
  section headings 1..7 of workflow.md are all still
  present, and each numbered rule's heading is findable in exactly one of
  the two files.
* (d) Mutation-proven legs.

Canonical home chosen: rule.md (the numbered-rules surface) for every
duplicated block; workflow.md now carries a short cross-reference.  Rationale:
rule.md is the authority surface for the numbered rules; workflow.md is the
procedural narrative that quoted them verbatim.  Removing the quote from
workflow.md loses no meaning because the system prompt concatenates both
files.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
RULE_PATH = REPO_ROOT / "agents" / "sonic-leader" / "rule.md"
WF_PATH = REPO_ROOT / "agents" / "sonic-leader" / "workflow.md"

RULE_REL = "agents/sonic-leader/rule.md"
WF_REL = "agents/sonic-leader/workflow.md"

# Named blocks -> distinctive opening that must occur EXACTLY ONCE across
# both files (canonical occurrence in rule.md).
NAMED_BLOCKS = {
    "REVIEW VERDICT VOCABULARY": "REVIEW VERDICT VOCABULARY (CLOSED):",
    "RE-VERIFY GATE block": "RE-VERIFY GATE: a commission that used its max-1 re-dispatch",
    "MAINTENANCER INVOCATION CONTRACT": "MAINTENANCER INVOCATION CONTRACT: WHEN",
    "LEADER-KNOWLEDGE-WRITE CONTRACT": "LEADER-KNOWLEDGE-WRITE CONTRACT: the leader's write",
    "genuine-learning guard": "The genuine-learning guard is unchanged:",
}

SHARED_5GRAM_THRESHOLD = 260
VERBATIM_LINE_MIN_CHARS = 40


def _norm(text: str) -> str:
    return " ".join(text.split())


def _read_all(texts: dict[str, str] | None = None) -> dict[str, str]:
    if texts is not None:
        return texts
    return {
        RULE_REL: RULE_PATH.read_text(encoding="utf-8"),
        WF_REL: WF_PATH.read_text(encoding="utf-8"),
    }


def _grams(text: str, n: int = 5) -> set[tuple[str, ...]]:
    toks = text.split()
    return set(tuple(toks[i : i + n]) for i in range(len(toks) - n + 1))


def _dedupe_violations(texts: dict[str, str] | None = None) -> list[str]:
    """PURE checker: every dedupe pin violation, as messages. [] on clean."""
    bodies = _read_all(texts)
    rule = bodies[RULE_REL]
    wf = bodies[WF_REL]
    problems: list[str] = []

    # (a) verbatim line overlap
    rule_lines = {ln.strip() for ln in rule.splitlines() if ln.strip()}
    wf_lines = {ln.strip() for ln in wf.splitlines() if ln.strip()}
    shared_long = [ln for ln in (rule_lines & wf_lines) if len(ln) >= VERBATIM_LINE_MIN_CHARS]
    if shared_long:
        problems.append(
            f"verbatim-line-overlap: {len(shared_long)} shared line(s) >= "
            f"{VERBATIM_LINE_MIN_CHARS} chars"
        )

    # (a) shared 5-gram count
    shared_grams = _grams(rule) & _grams(wf)
    if len(shared_grams) > SHARED_5GRAM_THRESHOLD:
        problems.append(
            f"shared-5gram-overlap: {len(shared_grams)} > "
            f"{SHARED_5GRAM_THRESHOLD}"
        )

    # (b) named blocks exactly once
    for name, opening in NAMED_BLOCKS.items():
        count = 0
        for body in (rule, wf):
            count += body.count(opening)
        if count != 1:
            problems.append(
                f"named-block-count: {name!r} occurs {count} time(s), expected 1"
            )
        # canonical occurrence present (in rule.md)
        if opening not in rule:
            problems.append(f"named-block-missing-canonical: {name!r} not in rule.md")

    # (c) rule inventory: headings 1..14 in rule.md
    rule_heading_nums = set()
    for m in re.finditer(r"^(\d+)\. \*\*", rule, flags=re.MULTILINE):
        rule_heading_nums.add(int(m.group(1)))
    expected_rules = set(range(1, 16))
    if rule_heading_nums != expected_rules:
        missing = expected_rules - rule_heading_nums
        extra = rule_heading_nums - expected_rules
        problems.append(
            f"rule-headings: got {sorted(rule_heading_nums)}, "
            f"expected 1..15 (missing={sorted(missing)}, extra={sorted(extra)})"
        )

    # (c) section headings 1..7 in workflow.md
    wf_section_nums = set()
    for m in re.finditer(r"^## (\d+)\. ", wf, flags=re.MULTILINE):
        wf_section_nums.add(int(m.group(1)))
    expected_sections = set(range(1, 8))
    if wf_section_nums != expected_sections:
        missing = expected_sections - wf_section_nums
        extra = wf_section_nums - expected_sections
        problems.append(
            f"workflow-sections: got {sorted(wf_section_nums)}, "
            f"expected 1..7 (missing={sorted(missing)}, extra={sorted(extra)})"
        )

    # (c) each numbered rule's heading findable in exactly one file
    for i in range(1, 16):
        # extract the heading line from rule.md
        m = re.search(rf"^{i}\. \*\*[^\n]*", rule, flags=re.MULTILINE)
        if not m:
            problems.append(f"rule-first-sentence: rule {i} heading not found in rule.md")
            continue
        fragment = m.group(0)
        occurrences = sum(1 for body in (rule, wf) if fragment in body)
        if occurrences != 1:
            problems.append(
                f"rule-first-sentence: rule {i} heading occurs {occurrences} time(s), expected 1"
            )

    return problems


class TestDedupeClean:
    def test_checker_green_on_clean_tree(self):
        assert _dedupe_violations() == []

    def test_no_shared_verbatim_line_over_threshold(self):
        bodies = _read_all()
        rule_lines = {ln.strip() for ln in bodies[RULE_REL].splitlines() if ln.strip()}
        wf_lines = {ln.strip() for ln in bodies[WF_REL].splitlines() if ln.strip()}
        shared_long = [ln for ln in (rule_lines & wf_lines) if len(ln) >= VERBATIM_LINE_MIN_CHARS]
        assert shared_long == [], f"{len(shared_long)} shared line(s) >= {VERBATIM_LINE_MIN_CHARS} chars"

    def test_shared_5grams_under_threshold(self):
        bodies = _read_all()
        n = len(_grams(bodies[RULE_REL]) & _grams(bodies[WF_REL]))
        assert n <= SHARED_5GRAM_THRESHOLD, f"{n} shared 5-grams > {SHARED_5GRAM_THRESHOLD}"

    def test_named_blocks_exactly_once(self):
        bodies = _read_all()
        for name, opening in NAMED_BLOCKS.items():
            count = sum(b.count(opening) for b in bodies.values())
            assert count == 1, f"{name!r} occurs {count} time(s), expected 1"

    def test_named_blocks_canonical_in_rule_md(self):
        rule = _read_all()[RULE_REL]
        for name, opening in NAMED_BLOCKS.items():
            assert opening in rule, f"{name!r} canonical occurrence missing from rule.md"

    def test_rule_headings_1_to_15_present(self):
        rule = _read_all()[RULE_REL]
        nums = {int(m.group(1)) for m in re.finditer(r"^(\d+)\. \*\*", rule, flags=re.MULTILINE)}
        assert nums == set(range(1, 16)), f"got {sorted(nums)}"

    def test_workflow_sections_1_to_7_present(self):
        wf = _read_all()[WF_REL]
        nums = {int(m.group(1)) for m in re.finditer(r"^## (\d+)\. ", wf, flags=re.MULTILINE)}
        assert nums == set(range(1, 8)), f"got {sorted(nums)}"


class TestMutationLegs:
    @staticmethod
    def _clean() -> dict[str, str]:
        return _read_all()

    def test_M1_reinserting_a_duplicated_line_goes_red(self):
        texts = self._clean()
        dup = (
            "  REVIEW VERDICT VOCABULARY (CLOSED): `REVIEW: PASS`, "
            "`REVIEW: NEEDS-REVISION`, `REVIEW: FAIL`, `REVIEW: WITHDRAWN` "
            "— no other first line is a verdict.\n"
        )
        texts[WF_REL] = texts[WF_REL] + "\n" + dup
        problems = _dedupe_violations(texts)
        assert problems, "re-inserted duplicated line was NOT caught"
        assert any("verbatim-line-overlap" in p or "named-block-count" in p for p in problems), problems

    def test_M2_deleting_a_rule_from_both_files_goes_red(self):
        texts = self._clean()
        # remove rule 6 heading line from both
        import re as _re
        for rel in (RULE_REL, WF_REL):
            texts[rel] = _re.sub(r"^6\. \*\*[^\n]*\n", "", texts[rel], count=1, flags=_re.MULTILINE)
        problems = _dedupe_violations(texts)
        assert problems, "deleted rule was NOT caught"
        assert any("rule-headings" in p or "rule-first-sentence" in p for p in problems), problems

    def test_M3_blowing_the_duplication_threshold_goes_red(self):
        texts = self._clean()
        # append a large shared chunk to both files
        chunk = ("shared duplicated paragraph " * 200) + "\n"
        texts[RULE_REL] = texts[RULE_REL] + "\n" + chunk
        texts[WF_REL] = texts[WF_REL] + "\n" + chunk
        problems = _dedupe_violations(texts)
        assert problems, "blown duplication threshold was NOT caught"
        assert any("shared-5gram-overlap" in p or "verbatim-line-overlap" in p for p in problems), problems

    def test_M4_clean_tree_stays_green(self):
        assert _dedupe_violations(self._clean()) == []
