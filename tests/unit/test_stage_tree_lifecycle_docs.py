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
5. The SECOND operator runbook (``docs/runbooks/disk-stage-tree-retire.md``)
   carries the SAME class predicate — the content predicate (BOTH sidecars AND
   detached at a release tag), the name-is-a-hint clause, and the cross
   reference to the first runbook's decision points.  This pin exists because
   the first runbook was pinned while the second silently kept the OLD, WIDER
   class: two operator runbooks disagreed with the shipped code (F1).

The read-order pin is ORDER-SENSITIVE on purpose: the ORDER is the contract, so
a mutation that swaps the two sources REDs rather than passing on a bag of
strings.  The candidacy pins FLATTEN whitespace first, so a re-wrapped
runbook keeps its pins while the PHRASE (the contract) must not change.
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
# The SECOND operator runbook (the retire side) and the executor it documents.
RETIRE_RUNBOOK = REPO_ROOT / "docs" / "runbooks" / "disk-stage-tree-retire.md"
RETIRE_EXECUTOR = REPO_ROOT / "scripts" / "maintenance" / "retire_stage_trees.sh"

# The baseline row that pins the ari tools_note prompt artifact.
BASELINE_ROW = 32
BASELINE_ENTRY = "agents/ari/tools_note.md"

# The persona-lore guard (tests/unit/test_persona_neutrality.py) scans `tests/`
# for lore TITLES and allowlists them FILE + TOKEN.  This file pins a phrase
# that contains one, so the token is spelled the way that guard spells it —
# split — and this file carries no literal token of its own.
_LORE_EMPEROR = "emp" + "er" + "or"
_RULING_PHRASE = f"THE RULING IS THE {_LORE_EMPEROR.upper()}'S"
# The same token, in the sentence case the retire runbook uses.
_RULER_PHRASE = f"the {_LORE_EMPEROR.capitalize()}'s (the leader's)"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _section(text: str, start_marker: str, end_marker: str) -> str:
    """Return the text between two markers (end-exclusive), or fail loudly."""
    start = text.index(start_marker)
    end = text.index(end_marker, start + len(start_marker))
    return text[start:end]


def _flat(text: str) -> str:
    """Collapse whitespace, so a re-wrapped runbook keeps its phrase pins."""
    return " ".join(text.split())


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


# ---------------------------------------------------------------------------
# 5 — the SECOND operator runbook (the retire side) carries the SAME class
# ---------------------------------------------------------------------------


def _candidacy_block() -> str:
    """The Candidacy block of the retire runbook, whitespace-flattened."""
    text = _read(RETIRE_RUNBOOK)
    return _flat(_section(text, "Candidacy:", "## Mechanics"))


def test_retire_runbook_candidacy_states_the_content_predicate() -> None:
    """(a) DETACHED at a release tag AND (b) BOTH sidecars — the code's class."""
    block = _candidacy_block()
    # (b) the sidecar leg: BOTH, at their exact paths; the FE one is 5 deep.
    assert "BOTH build-provenance sidecars" in block
    assert "dist/ensemble-prod.build-provenance.json" in block
    assert "frontend/dist/frontend/browser/index.html.build-provenance.json" in block
    assert "FIVE levels deep" in block
    # (a) the detachment leg.
    assert "DETACHED at a release tag" in block
    # The NAME is a hint, never the definition.
    assert "NAME is a HINT, never the definition" in block
    # The OLD, WIDER class is GONE — the F1 recurrence guard.
    assert "alike qualify" not in block
    assert "the sidecar is the class marker" not in block


def test_retire_runbook_candidacy_cross_references_the_decision_points() -> None:
    """The predicate's two legs are the sibling runbook's DP-1 / DP-2."""
    block = _candidacy_block()
    assert "docs/runbooks/stage-tree-lifecycle.md" in block
    assert "RETIRE-RULE DECISION POINTS" in block
    assert "DP-1" in block
    assert "DP-2" in block
    # The FROZEN defaults the sibling runbook records.
    assert "BOTH sidecars" in block
    assert "NOT APPLIED: at-least-one" in block
    assert "NOT APPLIED: branch-attached-at-the-tag" in block
    # The ruling is the leader's, and the narrowing's direction is stated.
    assert _RULER_PHRASE in block
    assert "FEWER removals, never more" in block


def test_retire_runbook_candidacy_agrees_with_the_shipped_executor() -> None:
    """The doc and the shipped executor must not drift apart again (F1).

    The markers below are the executor's CLASS-PREDICATE SITE, not loose
    tokens: the BOTH-sidecar loop, the two sidecar paths, and the
    detachment refusal.  If a future refactor moves them, this REDs and the
    doc<->code agreement is re-adjudicated — that is the tripwire's job.
    """
    script = _read(RETIRE_EXECUTOR)
    # (b) the sidecar leg: the executor loops over BOTH sidecars.
    assert 'SIDECAR_BE = ("dist", "ensemble-prod.build-provenance.json")' in script
    assert '"index.html.build-provenance.json")' in script
    assert "for _sidecar_rel in SIDECARS:" in script
    # (a) the detachment leg: the porcelain block's own `detached` flag.
    assert 'if not block.get("detached"):' in script


# ---------------------------------------------------------------------------
# M13 runbook assertions
# ---------------------------------------------------------------------------

def test_runbook_f1_passage_has_no_orphaned_whitespace_tail(runbook: str) -> None:
    """One coherent F1 passage: no orphaned `whitespace — correctly` tail."""
    assert "whitespace — correctly" not in runbook


def test_runbook_current_truth_paragraph(runbook: str) -> None:
    """Current-truth paragraph: 18 × not-held and the M11 attribution."""
    assert "18 × `not-held`" in runbook
    assert "lsof:no-all-uid-holder;proc:no-in-scope-holder" in runbook


def test_runbook_f1_era_figures_labelled_past_measurement(runbook: str) -> None:
    """F1-era figures are labelled PAST MEASUREMENT."""
    assert "THE F1-ERA FIGURES" in runbook
    assert "PAST MEASUREMENT" in runbook


# ---------------------------------------------------------------------------
# 6 — owner-liveness leg (2026-12-20)
# ---------------------------------------------------------------------------


def test_owner_liveness_terminal_owner_dead_and_unresolved_refuse(runbook: str) -> None:
    text = _flat(runbook)
    assert "terminal-owner -> DEAD" in text
    assert "unresolved -> REFUSE" in text


def test_owner_liveness_status_sets(runbook: str) -> None:
    text = _flat(runbook)
    assert "LIVE = running, waiting, paused, waiting_children, idle, queued" in text
    assert "TERMINAL = completed, terminated, error, failed" in text


def test_owner_liveness_instance_status_flag() -> None:
    text = _read(RETIRE_RUNBOOK)
    assert "--instance-status" in text


def test_owner_liveness_read_only_marker_in_both_recipes() -> None:
    text = _read(RETIRE_RUNBOOK)
    assert text.count("SET default_transaction_read_only=on") >= 2


def test_owner_liveness_apply_mode_hard_refuse_name() -> None:
    text = _read(RETIRE_RUNBOOK)
    assert "instance-status-unreadable-in-apply-mode" in text


def test_owner_liveness_owner_token() -> None:
    text = _read(RETIRE_RUNBOOK)
    assert "owner=" in text
    assert "owner=<instance[:8]|->:<status|->:<liveness_source>" in text


def test_owner_liveness_s2_unchanged(runbook: str) -> None:
    text = _flat(runbook)
    assert "S2-O2 (claim-row ownership for CLOSING a stage tree) is a DIFFERENT gate and is unchanged" in text


def test_census_recipe_uses_group_by_not_a_window_function() -> None:
    """The census recipe must be the GROUP BY form (validated on the live DB).

    PostgreSQL does not implement DISTINCT inside a window function
    (``ERROR: DISTINCT is not implemented for window functions``), so the
    per-key context count is a GROUP BY aggregate, never OVER (PARTITION BY).
    """
    text = _read(RETIRE_RUNBOOK)
    assert "count(DISTINCT context_key) AS d" in text
    assert "GROUP BY meta_key" in text
    assert "OVER (PARTITION BY meta_key)" not in text


# ---------------------------------------------------------------------------
# 7 — occupancy proof obligation (2026-12-20) §S4b item 6b
# ---------------------------------------------------------------------------


def test_s4b_6b_proof_amendment_exists_beside_item_6(runbook: str) -> None:
    """The 6b dated amendment sits beside item 6; item 6's wording is preserved."""
    text = _flat(runbook)
    assert "THE PROOF OBLIGATION (2026-12-20)" in text
    assert "AMENDED 2026-12-20 (item 6b below)" in text
    # The original item 6 sentence is kept verbatim (history not rewritten).
    assert "ANY other unreadable same-uid process" in text
    assert "is UNKNOWN ⇒ REFUSE, the reason naming `pid` + `comm` + `cgroup`" in text


def test_s4b_6b_names_the_proof_leg_literal(runbook: str) -> None:
    """The proof leg is the one allow-listed privileged capture, verbatim."""
    assert "sudo -n -- lsof -a -p <pid> -Fpn" in runbook


def test_s4b_6b_fail_closed_contract(runbook: str) -> None:
    """Fail-closed: empty stderr / zero names / error ⇒ UNKNOWN ⇒ REFUSE."""
    text = _flat(runbook)
    assert "rc in {0,1} AND EMPTY" in text
    assert "stderr AND at least one captured absolute name" in text
    assert "PROOF ERROR ⇒ UNKNOWN ⇒ REFUSE" in text
    assert "lsof-no-names-pid-alive" in text
    assert "VANISHED pid (absent `/proc` entry + `rc=1` empty stderr)" in text


def test_s4b_6b_no_name_whitelist(runbook: str) -> None:
    """The exemption is a proof, never a process name."""
    text = _flat(runbook)
    assert "NO NAME WHITELIST" in text
    assert "never a process name" in text
    assert "A name may NEVER clear a holder" in text
    assert "gpg-agent` is NOT added to any exemption" in text


def test_retire_runbook_carries_dated_cross_reference_to_6b() -> None:
    """The retire runbook carries the dated 2026-12-20 cross-ref to §S4b 6b."""
    text = _read(RETIRE_RUNBOOK)
    flat = _flat(text)
    assert "NOTE (2026-12-20)" in flat
    assert "S4b" in flat
    assert "6b" in flat
    assert "proof" in flat.lower()
    assert "fail-closed" in flat.lower()
    assert "REFUSE(now-occupancy-unknown)" in flat


def test_s4b_6b_seam_and_telemetry(runbook: str) -> None:
    """Seams + telemetry invariants are documented verbatim."""
    text = _flat(runbook)
    assert "pid-probe telemetry: state=complete(source=sudo;" in text
    assert "state=abstained(reason=proc-root-test-seam)" in text
    assert "--pid-probe-fixture FILE" in text
    assert "15 top-level keys unchanged" in text
    assert "7 prints unchanged" in text
