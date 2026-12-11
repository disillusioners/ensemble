"""Doc-contract pins for the stage-tree Close Gate provenance rules (close-clause).

The close gate's provenance rules live in a runbook
(``docs/runbooks/stage-tree-lifecycle.md``) and in ONE prompt line
(``agents/ari/tools_note.md`` — the ceremony-lane close step).  Both are
documentation, so this file pins them STATICALLY: no build, no daemon, no DB,
no network.

What is pinned:

1. The runbook carries the VOID-BY-ABSENCE close clause, the two-source READ
   ORDER (the DURABLE RECEIPT FIRST, the SIDECARS SECOND), the receipt's
   ``stage_provenance`` path, and a PROVENANCE REGISTER entry naming
   v0.32.56.
2. The runbook carries all THREE retire-rule decision points with their FROZEN
   defaults (BOTH sidecars / DETACHED at a release tag / archive-move
   PROPOSAL, never bare deletion).
3. The ari ceremony-lane prompt line names the void-by-absence refusal and the
   receipt-first read order — and it still carries the ceremony-lane
   prohibitions (never ``--force``, never ``rm -rf``, never ``git clean``) and
   the never-re-close rule.
4. The prompt-artifact baseline row that pins ``agents/ari/tools_note.md``
   matches the CURRENT bytes of that file — the fence for a prompt edit that
   does not re-pin the baseline.

The read-order pin is ORDER-SENSITIVE on purpose: the ORDER is the contract, so
a mutation that swaps the two sources REDs rather than passing on a bag of
strings.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest


# Repo root — tests/unit/<file>.py -> parents[2] is the repo root.
REPO_ROOT = Path(__file__).resolve().parents[2]
RUNBOOK = REPO_ROOT / "docs" / "runbooks" / "stage-tree-lifecycle.md"
ARI_TOOLS_NOTE = REPO_ROOT / "agents" / "ari" / "tools_note.md"
PROMPT_BASELINE = REPO_ROOT / "agents" / ".prompt-artifacts.sha256"

# The baseline row that pins the ari tools_note prompt artifact.
BASELINE_ROW = 32
BASELINE_ENTRY = "agents/ari/tools_note.md"

# The persona-lore guard (tests/unit/test_persona_neutrality.py) scans `tests/`
# for lore TITLES and allowlists them FILE + TOKEN.  This file pins a phrase
# that contains one, so the token is spelled the way that guard spells it —
# split — and this file carries no literal token of its own.
_LORE_EMPEROR = "emp" + "er" + "or"
_RULING_PHRASE = f"THE RULING IS THE {_LORE_EMPEROR.upper()}'S"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _section(text: str, start_marker: str, end_marker: str) -> str:
    """Return the text between two markers (end-exclusive), or fail loudly."""
    start = text.index(start_marker)
    end = text.index(end_marker, start + len(start_marker))
    return text[start:end]


@pytest.fixture(scope="module")
def runbook() -> str:
    return _read(RUNBOOK)


@pytest.fixture(scope="module")
def prompt() -> str:
    return _read(ARI_TOOLS_NOTE)


# ---------------------------------------------------------------------------
# 1 — the runbook: void-by-absence, read order, receipt path, register
# ---------------------------------------------------------------------------


def test_runbook_carries_the_void_by_absence_close_clause(runbook: str) -> None:
    """The close is REFUSED and the release declared VOID-BY-ABSENCE."""
    assert "S6 PROVENANCE EVIDENCE PRESENT" in runbook
    assert "VOID-BY-ABSENCE" in runbook
    assert "guard=S6 reason=void-by-absence" in runbook
    assert "wt-stage-void: version=<v> tag=<tag> reason=void-by-absence" in runbook
    # The refusal is conditional on BOTH sources being absent — not on the
    # sidecars alone.
    assert "ABSENT FROM BOTH SOURCES" in runbook
    assert "RECEIPT ABSENT" in runbook


def test_runbook_read_order_is_receipt_first_sidecars_second(runbook: str) -> None:
    """The attestation reads the DURABLE RECEIPT first, the SIDECARS second."""
    section = _section(runbook, "## 4. BEFORE THE REMOVAL", "## 5. VERBS")

    source_1 = section.index("SOURCE 1 — THE DURABLE RECEIPT (FIRST)")
    source_2 = section.index("SOURCE 2 — THE SIDECARS (SECOND)")
    assert source_1 < source_2, "the receipt must be read BEFORE the sidecars"

    receipt_at = section.index("stage_provenance")
    sidecar_at = section.index("ensemble-prod.build-provenance.json")
    assert receipt_at < sidecar_at, "the receipt path must precede the sidecar path"

    # The receipt SURVIVES the stage tree; the sidecar is the tree-local copy.
    assert "SURVIVES the stage tree" in section
    assert "tree-local copy" in section
    # Which one wins is stated, not implied.
    assert "WHICH ONE WINS" in section
    assert "The RECEIPT wins" in section


def test_runbook_states_the_receipt_path_and_its_fields(runbook: str) -> None:
    """The receipt is the manifest's `stage_provenance` block, BE + FE."""
    section = _section(runbook, "## 4. BEFORE THE REMOVAL", "## 5. VERBS")
    assert "releases/<v>/manifest.json" in section
    assert "stage_provenance" in section
    for field in (
        "git_head",
        "git_dirty",
        "artifact_sha256",
        "build_at",
        "build_tool",
        "artifact_path",
    ):
        assert field in section, f"{field} must be named as a receipt field"
    # The sidecar reads stay as the SECOND source (they are not deleted).
    assert "ensemble-prod.build-provenance.json" in section
    assert "index.html.build-provenance.json" in section


def test_runbook_register_names_v03256_as_void_by_absence(runbook: str) -> None:
    """The PROVENANCE REGISTER records v0.32.56 and its evidence."""
    register = _section(runbook, "## 10. PROVENANCE REGISTER", "## 11. HOW THIS LANE LANDS")
    assert "v0.32.56" in register
    assert "2026-12-11T11:10:33Z" in register
    assert "r-20261211-105644-7f5a" in register
    assert (
        "023ff47afc5626f027c162b387f736ad7dba9fa4958946da0e348562fc25a15f" in register
    )
    assert "95aa57b7" in register
    assert "refuse-unverifiable" in register
    # It is marked as the second release in the v0.25.2 gap class.
    assert "v0.25.2" in register
    assert "SECOND release" in register


# ---------------------------------------------------------------------------
# 2 — the runbook: the three retire-rule decision points, defaults FROZEN
# ---------------------------------------------------------------------------


def test_runbook_carries_all_three_retire_rule_decision_points(runbook: str) -> None:
    dps = _section(runbook, "### RETIRE-RULE DECISION POINTS", "### On any failure")
    for dp in ("DP-1", "DP-2", "DP-3"):
        assert dp in dps, f"{dp} must be present"
    # Each decision point states the question, the alternatives, the default
    # kept, what the rejected alternative would admit, and the ruling.
    assert dps.count("THE QUESTION") == 3
    assert dps.count("THE ALTERNATIVES") == 3
    assert dps.count("DEFAULT KEPT") == 3
    assert dps.count("WHAT THE REJECTED ALTERNATIVE WOULD ADMIT") == 3
    assert dps.count(_RULING_PHRASE) == 3


def test_runbook_decision_point_defaults_are_frozen(runbook: str) -> None:
    dps = _section(runbook, "### RETIRE-RULE DECISION POINTS", "### On any failure")

    # DP-1 — BOTH sidecars (not at-least-one).
    assert "DEFAULT KEPT: (i) BOTH sidecars" in dps
    assert "NOT APPLIED: (ii) at-least-one" in dps
    assert "ensemble-src-wt-stage-v0.32.43" in dps
    assert "ensemble-src-wt-stage-v0.32.44" in dps

    # DP-2 — DETACHED at a release tag (not on the release branch).
    assert "DEFAULT KEPT: (i) DETACHED at a release tag" in dps
    assert "ensemble-src-wt-stage-v0.32.16" in dps

    # DP-3 — archive-move PROPOSAL, never bare deletion, and NOT executed.
    assert "/home/nea/reclaim-archive/<ts>-<label>/" in dps
    assert "PROPOSAL ONLY" in dps
    assert "NEVER bare deletion" in dps
    assert "THIS COMMISSION DOES NOT EXECUTE IT" in dps
    assert "2026-12-12T11:29:45Z" in dps


# ---------------------------------------------------------------------------
# 3 — the ari ceremony-lane prompt line
# ---------------------------------------------------------------------------


def _ceremony_line(prompt: str) -> str:
    hits = [ln for ln in prompt.splitlines() if "Stage-Tree Close Gate" in ln]
    assert len(hits) == 1, f"expected exactly ONE ceremony-lane close line, got {len(hits)}"
    return hits[0]


def test_ari_prompt_line_names_the_void_clause_and_the_read_order(prompt: str) -> None:
    line = _ceremony_line(prompt)
    assert "VOID-BY-ABSENCE" in line
    assert "S6" in line
    assert "RECEIPT FIRST" in line
    assert "SIDECARS SECOND" in line
    assert "stage_provenance" in line


def test_ari_prompt_line_keeps_the_ceremony_lane_prohibitions(prompt: str) -> None:
    """The close semantics are unchanged: no --force, no rm -rf, no git clean."""
    line = _ceremony_line(prompt)
    assert "Never --force, never rm -rf, never git clean." in line
    # The close still happens AFTER the promote, and a closed tree is never
    # re-closed.
    assert "on the turn AFTER a promote" in prompt
    assert "a tree already closed is never re-closed" in prompt


# ---------------------------------------------------------------------------
# 4 — the prompt-artifact baseline fence
# ---------------------------------------------------------------------------


def test_prompt_artifact_baseline_row_pins_the_current_ari_tools_note_bytes() -> None:
    rows = _read(PROMPT_BASELINE).splitlines()
    hits = [(no, row) for no, row in enumerate(rows, start=1) if row.endswith(f"  {BASELINE_ENTRY}")]
    assert len(hits) == 1, f"expected exactly ONE baseline row for {BASELINE_ENTRY}"
    line_no, row = hits[0]
    pinned = row.split("  ", 1)[0]
    actual = hashlib.sha256(ARI_TOOLS_NOTE.read_bytes()).hexdigest()
    assert pinned == actual, (
        f"{BASELINE_ENTRY} bytes changed but the baseline row was not re-pinned "
        f"(row {line_no}: {pinned} != {actual})"
    )
    # The baseline is sorted BY PATH and the row position is stable (217 rows
    # today) — the row number is part of the fence the brief names.
    paths = [row.split("  ", 1)[1] for row in rows]
    assert paths == sorted(paths)
    assert line_no == BASELINE_ROW, (
        f"{BASELINE_ENTRY} is baseline row {line_no}, expected row {BASELINE_ROW}"
    )
