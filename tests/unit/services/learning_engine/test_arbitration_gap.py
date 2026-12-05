"""G4.8 — the arbitration gap, named with evidence, re-runnable (P4 T4.6).

Written BEFORE ``daemon/services/learning_engine/arbitration_gap.py``
exists (the phase contract's RED-first rule); the RED run and the GREEN
re-run both go in the report.

What the gate pins (each assertion can fail):

* the FOUR carriers come from ``headline.CARRIERS`` — never duplicated;
* the double injection of ``plane_workspace_discipline`` is pinned at
  BOTH anchors by reading the live file's recorded lines;
* the recorded proof-of-absence outputs REPRODUCE at the plan's base
  commit AND at this worktree's HEAD commit (a recorded command must
  reproduce its recorded count — both commits are immutable history, so
  the reproduction is deterministic);
* in the LIVE tree the binding assertion is SHAPE: no CODE token in the
  five-file set matches either pattern (comment/string hits do not
  count — the two recorded hits live in comments);
* the second instance (``source-01-never-read-the-checkout``) is named
  and labelled RELAYED with its in-tree verification result;
* the two grep patterns are exposed verbatim as data.
"""

from __future__ import annotations

import pathlib
import re
import subprocess

import pytest

from daemon.services.learning_engine import arbitration_gap, headline

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]

BASE_COMMIT = "4bf02c122a901333321b704fd7abe1b8ebcfac0b"
HEAD_COMMIT = "69e387c40c2c3fc57d9a8945ead46e3ea62f049c"
PLAN_CITED_HEAD_COMMIT = "856e9944fca5e8849db7b8b3cdd8bdda8041ef5d"

#: The plan of record. D4.11 and G4.8 NAME the five files, so the
#: module's set is asserted AGAINST THE PLAN TEXT — a future plan edit
#: that drops (or adds) a file turns this RED.
PLAN_PATH = REPO_ROOT / ".agents/shared/planning/learning-engine/phase4-plan.md"


def _plan_text() -> str:
    return PLAN_PATH.read_text(encoding="utf-8")


def _named_five_from_d411() -> set[str]:
    """The five files D4.11 names, extracted from the plan text."""
    text = _plan_text()
    anchor = "the five files are NAMED so the gate is deterministic: "
    index = text.find(anchor)
    assert index != -1, "D4.11 no longer names the five files"
    span = text[index + len(anchor) :].split(")")[0]
    return set(re.findall(r"daemon/services/[\w/]+\.py", span))


def _named_five_from_g48() -> set[str]:
    """The five files G4.8 names, extracted from the plan text."""
    text = _plan_text()
    anchor = "across the NAMED five files ("
    index = text.find(anchor)
    assert index != -1, "G4.8 no longer names the five files"
    span = text[index + len(anchor) :].split(")")[0]
    return set(re.findall(r"daemon/services/[\w/]+\.py", span))


def _plan_stated_gap_hit_count() -> int:
    """The hit count G4.8 states, extracted from the plan text."""
    text = _plan_text()
    index = text.find("across the NAMED five files (")
    assert index != -1
    row = text[index : text.find("\n", index)]
    match = re.search(r"exactly (\d+) hits", row)
    assert match is not None, "G4.8 no longer states a numeric hit count"
    return int(match.group(1))


def _git_show(commit: str, path: str) -> str:
    out = subprocess.run(
        ["git", "show", f"{commit}:{path}"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return out.stdout


def test_four_carriers_come_from_headline_not_duplicated() -> None:
    assert arbitration_gap.CARRIERS is headline.CARRIERS
    assert len(arbitration_gap.CARRIERS) == 4
    names = [row["carrier"] for row in arbitration_gap.CARRIERS]
    assert len(set(names)) == 4


def test_double_injection_pins_both_live_anchors() -> None:
    evidence = arbitration_gap.DOUBLE_INJECTION_EVIDENCE
    assert evidence["key"] == "plane_workspace_discipline"
    lines = (REPO_ROOT / "daemon/services/context_messages.py").read_text(
        encoding="utf-8"
    ).splitlines()
    # 1-based line numbers: the allowlist member and the shed-order entry
    assert "plane_workspace_discipline" in lines[evidence["member_line"] - 1]
    assert "plane_workspace_discipline" in lines[evidence["shed_order_line"] - 1]


def test_recorded_outputs_reproduce_at_base() -> None:
    recorded = arbitration_gap.RECORDED_OUTPUTS
    assert recorded["base_commit"] == BASE_COMMIT
    cm = arbitration_gap.HASH_ABSENCE_FILE
    # grep -c 'hashlib\|sha256' daemon/services/context_messages.py == 0
    assert len(arbitration_gap.matching_lines(_git_show(BASE_COMMIT, cm), arbitration_gap.HASH_ABSENCE_PATTERN)) == 0
    # grep -n 'arbitrat\|precedence' over the five files → the two recorded comment hits
    for path in arbitration_gap.ARBITRATION_FILE_SET:
        hits = arbitration_gap.matching_lines(_git_show(BASE_COMMIT, path), arbitration_gap.GAP_PATTERN)
        assert hits == recorded["gap_hit_lines_by_file"].get(path, []), path


def test_recorded_outputs_reproduce_at_head() -> None:
    recorded = arbitration_gap.RECORDED_OUTPUTS
    assert recorded["head_commit"] == HEAD_COMMIT
    cm = arbitration_gap.HASH_ABSENCE_FILE
    assert len(arbitration_gap.matching_lines(_git_show(HEAD_COMMIT, cm), arbitration_gap.HASH_ABSENCE_PATTERN)) == 0
    for path in arbitration_gap.ARBITRATION_FILE_SET:
        hits = arbitration_gap.matching_lines(_git_show(HEAD_COMMIT, path), arbitration_gap.GAP_PATTERN)
        assert hits == recorded["gap_hit_lines_by_file"].get(path, []), path


def test_live_tree_has_zero_code_token_hits() -> None:
    """THE SHAPE ASSERTION: no CODE token matches either pattern.

    The two recorded hits are comment text; a comment or a string is not
    code, so the proof of absence is about code tokens only.
    """
    for path in arbitration_gap.ARBITRATION_FILE_SET:
        text = (REPO_ROOT / path).read_text(encoding="utf-8")
        assert arbitration_gap.code_token_hits(text, arbitration_gap.GAP_PATTERN) == [], path
    cm_text = (REPO_ROOT / arbitration_gap.HASH_ABSENCE_FILE).read_text(encoding="utf-8")
    assert arbitration_gap.code_token_hits(cm_text, arbitration_gap.HASH_ABSENCE_PATTERN) == []
    # and the raw hashlib count is still zero in the live tree
    assert arbitration_gap.matching_lines(cm_text, arbitration_gap.HASH_ABSENCE_PATTERN) == []


def test_the_two_recorded_hits_are_comment_shaped() -> None:
    """Every live non-code hit classifies as comment/string — and the
    code-token proof is what G4.8 binds on."""
    for path in arbitration_gap.ARBITRATION_FILE_SET:
        text = (REPO_ROOT / path).read_text(encoding="utf-8")
        for hit in arbitration_gap.classify_hits(text, arbitration_gap.GAP_PATTERN):
            assert hit["kind"] in ("comment", "string"), (path, hit)


def test_second_instance_is_named_and_labelled_relayed() -> None:
    row = arbitration_gap.SECOND_INSTANCE
    assert row["id"] == "source-01-never-read-the-checkout"
    assert "RELAYED" in row["status"]
    assert row["verification_command"]
    # the in-tree verification reproduces: zero hits under agents/
    assert arbitration_gap.verify_second_instance(REPO_ROOT) == []


def test_patterns_are_exposed_verbatim() -> None:
    assert arbitration_gap.HASH_ABSENCE_PATTERN == r"hashlib\|sha256"
    assert arbitration_gap.GAP_PATTERN == r"arbitrat\|precedence"
    # the file set is the PLAN'S named set (D4.11 and G4.8) — extracted
    # from the plan text, so a plan edit that drops a file goes RED
    assert set(arbitration_gap.ARBITRATION_FILE_SET) == _named_five_from_d411()
    assert set(arbitration_gap.ARBITRATION_FILE_SET) == _named_five_from_g48()


def test_module_declares_its_file_set_explicitly() -> None:
    """D4.11/G4.8 NAME the five files; the module carries that set.

    The plan is the contract of record, so the equality is asserted
    against the plan TEXT (both anchors), not against a literal in the
    test.
    """
    assert len(arbitration_gap.ARBITRATION_FILE_SET) == 5
    for path in arbitration_gap.ARBITRATION_FILE_SET:
        assert (REPO_ROOT / path).exists(), path
    assert set(arbitration_gap.ARBITRATION_FILE_SET) == _named_five_from_d411()
    assert set(arbitration_gap.ARBITRATION_FILE_SET) == _named_five_from_g48()
    assert len(_named_five_from_d411()) == 5
    assert len(_named_five_from_g48()) == 5


def test_recorded_hit_count_matches_the_plan() -> None:
    """The recorded count is the plan's count — a divergence is RED."""
    recorded = arbitration_gap.RECORDED_OUTPUTS
    total = sum(len(lines) for lines in recorded["gap_hit_lines_by_file"].values())
    assert total == recorded["gap_hit_count"]
    assert total == _plan_stated_gap_hit_count()


def test_recorded_outputs_reproduce_at_the_plan_cited_head() -> None:
    """The plan cites HEAD 856e9944; the recording reproduces there too."""
    recorded = arbitration_gap.RECORDED_OUTPUTS
    assert recorded["plan_cited_head_commit"] == PLAN_CITED_HEAD_COMMIT
    cm = arbitration_gap.HASH_ABSENCE_FILE
    assert arbitration_gap.matching_lines(
        _git_show(PLAN_CITED_HEAD_COMMIT, cm), arbitration_gap.HASH_ABSENCE_PATTERN
    ) == []
    for path in arbitration_gap.ARBITRATION_FILE_SET:
        hits = arbitration_gap.matching_lines(
            _git_show(PLAN_CITED_HEAD_COMMIT, path), arbitration_gap.GAP_PATTERN
        )
        assert hits == recorded["gap_hit_lines_by_file"].get(path, []), path
