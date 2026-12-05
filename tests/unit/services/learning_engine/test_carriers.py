"""G4.9 — the carrier-enum table EQUALS the tree (P4 T4.5).

Written BEFORE ``daemon/services/learning_engine/carriers.py`` exists —
the phase contract's RED-first rule. The first run of this file is the
RED leg (ModuleNotFoundError) and goes in the report verbatim; the GREEN
leg is the re-run after the module lands.

What the gate pins (each assertion can fail):

* the table's ``(constant, kind)`` pairs EQUAL the set derived from the
  tree by AST — a set-equality assertion, never a bare count;
* exactly one DEAD kind, and it is ``child_report_check``, with its
  removal note and the detector that keeps it alive;
* the 9 / 15 / ~16+ reconciliation is stated with the injector count
  OPEN and the eight first-census-missed sites listed;
* the carrier-properties records speak the classifier's INPUT contract
  verbatim, with SKILLS the only USED-computable carrier;
* receipt availability covers every kind, IN or OUT, each with evidence;
* the in-band counts carry anchor + mechanism + caveat;
* the three new census modules are import-time side-effect-free BY
  PROOF (no module-level calls; module-level assignments are literals).
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from daemon.services.learning_engine import carriers
from daemon.services.learning_engine.classifier import (
    CARRIER_ID_FIELD,
    CARRIER_USED_COMPUTABLE_FIELD,
    CARRIER_USAGE_STATE_FIELD,
    USAGE_STATE_COMPUTED,
    USAGE_STATE_NOT_YET_COMPUTED,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]

#: The three census modules this phase adds. The dormancy proof parses
#: each one; a module-level call or a non-literal module-level assignment
#: is a RED.
CENSUS_MODULES = (
    REPO_ROOT / "daemon/services/learning_engine/carriers.py",
    REPO_ROOT / "daemon/services/learning_engine/arbitration_gap.py",
    REPO_ROOT / "daemon/services/learning_engine/receipt_coverage.py",
)

#: AST node types allowed DIRECTLY at module level (the dormancy proof).
#: ``If`` is allowed only for the house ``if __name__ == "__main__"``
#: guard, checked separately below.
_ALLOWED_TOP_LEVEL = (
    ast.Import,
    ast.ImportFrom,
    ast.Assign,
    ast.AnnAssign,
    ast.FunctionDef,
    ast.ClassDef,
    ast.Expr,  # the docstring only — value-checked
    ast.If,  # the __main__ guard only — test-checked
)

#: Value nodes a module-level assignment may hold. Literals only, plus
#: plain ``Name``/``Attribute`` references to imported constants — a
#: binding reference executes nothing. NO calls, NO operators (beyond a
#: signed number), so importing can DO nothing.
_LITERAL_NODES = (
    ast.Constant,
    ast.Tuple,
    ast.List,
    ast.Set,
    ast.Dict,
    ast.UnaryOp,  # a negative number literal
    ast.Name,  # an imported constant's binding
    ast.Attribute,  # an imported constant on its module
)


def _is_literal(node: ast.AST) -> bool:
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        return _is_literal(node.operand)
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return all(_is_literal(elt) for elt in node.elts)
    if isinstance(node, ast.Dict):
        return all(_is_literal(k) and _is_literal(v) for k, v in zip(node.keys, node.values))
    if isinstance(node, (ast.Name, ast.Attribute)):
        return True
    return isinstance(node, ast.Constant)


def test_table_equals_tree_derived_set() -> None:
    """The table's (constant, kind) pairs EQUAL the tree's derived set."""
    derived = carriers.derive_context_kinds(REPO_ROOT)
    derived_pairs = {(row["constant"], row["kind"]) for row in derived}
    table_pairs = {(row["constant"], row["kind"]) for row in carriers.CONTEXT_KINDS}
    assert derived_pairs == table_pairs
    assert len(table_pairs) == 15


def test_every_table_row_source_is_a_real_derived_site() -> None:
    """Each row's pinned site appears in the derivation's site list."""
    derived = {row["constant"]: row for row in carriers.derive_context_kinds(REPO_ROOT)}
    for row in carriers.CONTEXT_KINDS:
        record = derived[row["constant"]]
        assert row["source"] in record["sources"], row["constant"]
        assert record["kind"] == row["kind"]


def test_exactly_one_dead_kind_and_it_is_child_report_check() -> None:
    dead = [row for row in carriers.CONTEXT_KINDS if row["dead"]]
    assert len(dead) == 1
    row = dead[0]
    assert row["kind"] == "child_report_check"
    assert row["constant"] == "CONTEXT_KIND_CHILD_REPORT_CHECK"
    # the removal note names the date and the detector that keeps it alive
    assert "2026-09-18" in row["note"]
    assert "_is_child_report_check_note" in row["note"]
    assert "context_block.py" in row["note"]


def test_reconciliation_states_all_three_numbers() -> None:
    recon = carriers.CENSUS_RECONCILIATION
    # 9 = the review's SPEC number — RELAYED, not code-derived
    assert recon["spec_review_count"] == 9
    assert "RELAYED" in recon["spec_review_status"]
    # 15 = the repo-wide constant vocabulary — code-derived
    assert recon["constant_count"] == 15
    assert "code-derived" in recon["constant_count_status"]
    # ~16+ = the injector count — OPEN
    assert "OPEN" in recon["injector_count_status"]
    # the eight first-census-missed sites are listed, each with file+line
    sites = carriers.FIRST_CENSUS_MISSED_SITES
    assert len(sites) == 8
    for site in sites:
        assert set(site) >= {"file", "line", "what"}
        assert (REPO_ROOT / site["file"]).exists(), site["file"]


def test_head_rescan_note_records_the_drift() -> None:
    """The plan's graph.py anchors drifted at HEAD; the module says so."""
    note = carriers.HEAD_RESCAN_NOTE
    assert "5257" in note["graph_literal_sites_now"] or "5331" in note["graph_literal_sites_now"]
    assert "OPEN" in note["census_status"]


def test_mutation_in_a_farm_tree_turns_the_equality_red(tmp_path: pathlib.Path) -> None:
    """A 16th constant in a farm tree makes derived != table (the pack's
    farm leg calls the same helper against the real mutated farm)."""
    pairs = sorted({(row["constant"], row["kind"]) for row in carriers.CONTEXT_KINDS})
    farm = tmp_path / "farm_ctx.py"
    farm.write_text(
        "\n".join(f"{name} = {value!r}" for name, value in pairs) + "\n",
        encoding="utf-8",
    )
    derived = carriers.derive_context_kinds(tmp_path)
    assert {(row["constant"], row["kind"]) for row in derived} == set(pairs)

    # the mutation: a 16th constant lands in the farm
    farm.write_text(
        farm.read_text(encoding="utf-8") + 'CONTEXT_KIND_FARM_EXTRA = "farm_extra"\n',
        encoding="utf-8",
    )
    mutated = carriers.derive_context_kinds(tmp_path)
    mutated_pairs = {(row["constant"], row["kind"]) for row in mutated}
    assert mutated_pairs != set(pairs)
    assert ("CONTEXT_KIND_FARM_EXTRA", "farm_extra") in mutated_pairs


def test_memoir_access_counter_exception_is_named_and_pinned() -> None:
    """D4.7 CORRECTED 2026-12-05: memoir HAS a per-item access counter.

    The module must NAME the exception (with both anchors) and the
    anchors must hold against the tree — while memoir's USED stage
    stays not computable in principle.
    """
    text = carriers.MEMOIR_ACCESS_COUNTER_EXCEPTION
    assert "last_accessed_at" in text
    assert "access_count" in text
    assert "memoir/models.py:279-284" in text
    assert "memoir/repository.py:510-512" in text
    # the distinction that carries the conclusion
    assert "RETRIEVAL-driven" in text
    assert "not USE-driven" in text
    assert "not computable in principle" in text.lower()
    # the anchors HOLD against the tree
    models = (REPO_ROOT / "daemon/repositories/memoir/models.py").read_text(
        encoding="utf-8"
    ).splitlines()
    assert "last_accessed_at" in models[278]
    assert "access_count" in models[281]
    repo = (REPO_ROOT / "daemon/repositories/memoir/repository.py").read_text(
        encoding="utf-8"
    ).splitlines()
    assert "_MEMOIR_MARK_RECALLED_SQL" in repo[511]
    # the CONCLUSION is unchanged: memoir's USED stage stays not computable
    props = {row["carrier_id"]: row for row in carriers.CARRIER_PROPERTIES}
    assert props["memoir"]["used_stage_computable_in_principle"] is False
    assert props["memoir_refresh"]["used_stage_computable_in_principle"] is False
    # and the group proof NAMES the exception, so the 'no per-item access
    # log' wording cannot be read as covering memoir
    proof = carriers.STRUCTURAL_LIMIT_PROOF
    assert "MEMOIR IS THE NAMED EXCEPTION" in proof
    assert "MEMOIR_ACCESS_COUNTER_EXCEPTION" in proof
    assert "ONLY to the carriers that have none" in proof


def test_no_per_item_access_log_wording_is_not_attributed_to_memoir() -> None:
    """The memoir rows carry the retrieval-driven counter, not the
    generic 'no per-item row' evidence."""
    rows = {row["kind"]: row for row in carriers.RECEIPT_AVAILABILITY}
    assert "RETRIEVAL-driven" in rows["memoir"]["evidence"]
    assert "memoir/models.py:279-284" in rows["memoir"]["evidence"]
    assert "RETRIEVAL-driven" in rows["memoir_refresh"]["evidence"]


def test_no_pok_feedback_tool_exists_anywhere() -> None:
    """D4.7's 'NO pok_feedback tool' claim, pinned by a repo-wide search.

    The tool's NAME occurs nowhere in the tree's code. The token is
    assembled here from two halves so THIS file does not contain it.
    """
    token = "pok_" + "feedback"
    hits: list[str] = []
    for path in REPO_ROOT.rglob("*.py"):
        rel = str(path.relative_to(REPO_ROOT))
        if rel.startswith((".git/", "tests/")):
            continue
        if token in path.read_text(encoding="utf-8", errors="replace"):
            hits.append(rel)
    assert hits == []


def test_every_cited_anchor_holds_against_the_tree() -> None:
    """THE CITATION AUDIT, as a permanent gate.

    Every ``file:line`` anchor this module carries is opened and its
    CONTENT is checked. Two files are read at the RECORDED COMMIT (a
    parallel lane edits them in the working tree, so the committed state
    is the reference).
    """
    import subprocess

    recorded = "69e387c40c2c3fc57d9a8945ead46e3ea62f049c"
    commit_pinned = {
        "daemon/services/pok_injection.py",
        "daemon/repositories/pok/models.py",
    }
    cited = (
        ("daemon/services/context_messages.py", 963, "precedence"),
        ("daemon/services/context_messages.py", 1048, "hidden_count"),
        ("daemon/services/context_messages.py", 1089, "additional notes not shown"),
        ("daemon/services/context_messages.py", 1098, "additional notes not shown"),
        ("daemon/services/context_messages.py", 1159, "POK_METADATA_ALLOWLIST"),
        ("daemon/services/context_messages.py", 1162, "plane_workspace_discipline"),
        ("daemon/services/context_messages.py", 1179, "_POK_METADATA_SHED_PRIORITY"),
        ("daemon/services/context_messages.py", 1187, "plane_workspace_discipline"),
        ("daemon/services/context_messages.py", 1222, "POK_METADATA_SECTION_CAP_CHARS"),
        ("daemon/services/context_messages.py", 1223, "POK_METADATA_OMITTED_TAIL_KEY"),
        ("daemon/services/context_block.py", 134, "child_report_check"),
        ("daemon/services/joined_room_context.py", 66, "CONTEXT_KIND_JOINED_ROOM"),
        ("daemon/services/pok_context.py", 53, "CONTEXT_KIND_POK"),
        ("daemon/repositories/skill/models.py", 304, "class SkillUsageRecord"),
        ("daemon/repositories/skill/models.py", 368, "skill_usage_records"),
        ("daemon/repositories/pok/models.py", 217, "access_count"),
        ("daemon/repositories/pok/models.py", 238, "POK_LEDGER_SOURCES"),
        ("daemon/repositories/pok/models.py", 384, "access_count"),
        ("daemon/repositories/pok/models.py", 508, "source IN ('injection','query')"),
        ("daemon/repositories/memoir/models.py", 279, "last_accessed_at"),
        ("daemon/repositories/memoir/models.py", 282, "access_count"),
        ("daemon/repositories/memoir/repository.py", 512, "_MEMOIR_MARK_RECALLED_SQL"),
        ("daemon/services/critical_notes_selection_orchestrator.py", 359, "__hint_drop_count"),
        ("daemon/services/pok_injection.py", 621, "result.omitted > 0"),
        ("daemon/services/pok_injection.py", 624, "more entr"),
        ("daemon/compaction.py", 1154, "SYSTEM CONTEXT"),
        ("daemon/compaction.py", 2054, "SYSTEM CONTEXT"),
        ("daemon/graph.py", 5257, "SYSTEM CONTEXT"),
        ("daemon/graph.py", 5331, "SYSTEM CONTEXT"),
        ("daemon/graph.py", 5343, "SYSTEM CONTEXT"),
        ("daemon/services/room_nudge.py", 373, "SYSTEM CONTEXT"),
    )
    for path, line, expected in cited:
        if path in commit_pinned:
            out = subprocess.run(
                ["git", "show", f"{recorded}:{path}"],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                timeout=60,
                check=True,
            )
            lines = out.stdout.splitlines()
        else:
            lines = (REPO_ROOT / path).read_text(encoding="utf-8").splitlines()
        assert expected in lines[line - 1], f"{path}:{line} does not hold {expected!r}"


def test_every_context_kind_source_line_holds_its_constant() -> None:
    """Each carrier row's definition site is opened and checked."""
    for row in carriers.CONTEXT_KINDS:
        path, _, line = row["source"].rpartition(":")
        lines = (REPO_ROOT / path).read_text(encoding="utf-8").splitlines()
        assert row["constant"] in lines[int(line) - 1], row["source"]


def test_first_census_site_anchors_hold_against_the_tree() -> None:
    """Each of the eight injector sites holds an injector literal — or is
    the builder-mediated kind the row says it is."""
    for site in carriers.FIRST_CENSUS_MISSED_SITES:
        path = site["file"]
        lines = (REPO_ROOT / path).read_text(encoding="utf-8").splitlines()
        content = lines[site["line"] - 1]
        assert ("SYSTEM CONTEXT" in content) or ("CONTEXT_PREFIX" in content), site


def test_carrier_properties_speak_the_classifier_input_contract() -> None:
    kinds = {row["kind"] for row in carriers.CONTEXT_KINDS}
    props = carriers.CARRIER_PROPERTIES
    ids = [row[CARRIER_ID_FIELD] for row in props]
    assert set(ids) == kinds
    assert len(ids) == len(kinds)  # one record per kind — no merged vocabularies
    for row in props:
        assert isinstance(row[CARRIER_USED_COMPUTABLE_FIELD], bool)
        assert row[CARRIER_USAGE_STATE_FIELD] in (USAGE_STATE_COMPUTED, USAGE_STATE_NOT_YET_COMPUTED)
    computable = [row for row in props if row[CARRIER_USED_COMPUTABLE_FIELD]]
    assert len(computable) == 1
    assert computable[0][CARRIER_ID_FIELD] == "skills"


def test_skills_caveat_and_structural_limit_are_stated() -> None:
    # the skills chain names the real table and the per-completion caveat
    assert "skill_usage_records" in carriers.SKILLS_USED_CHAIN
    assert "per-skill-AT-COMPLETION" in carriers.SKILLS_USED_CHAIN
    # the structural limit is a PROOF about mechanism, never a measurement
    assert "D=0-BY-PROOF" in carriers.STRUCTURAL_LIMIT_PROOF
    assert "never a measurement" in carriers.STRUCTURAL_LIMIT_PROOF


def test_receipt_availability_covers_every_kind_in_or_out() -> None:
    kinds = {row["kind"] for row in carriers.CONTEXT_KINDS}
    rows = carriers.RECEIPT_AVAILABILITY
    assert {row["kind"] for row in rows} == kinds
    for row in rows:
        assert row["receipt"] in ("IN", "OUT")
        assert row["evidence"].strip()
    inbound = {row["kind"] for row in rows if row["receipt"] == "IN"}
    assert inbound == {"pok", "skills"}


def test_in_band_counts_carry_anchor_mechanism_caveat() -> None:
    rows = carriers.IN_BAND_COUNTS
    assert len(rows) == 3
    for row in rows:
        assert set(row) >= {"count", "anchor", "mechanism", "caveat"}
        assert ".py:" in row["anchor"], row["count"]
    # the critical-notes count names BOTH producers, with the orchestrator
    # anchor in the anchor cell
    critical = rows[2]
    assert "hidden_count" in critical["mechanism"]
    assert "__hint_drop_count" in critical["mechanism"]
    assert "critical_notes_selection_orchestrator.py" in critical["anchor"]
    assert "context_messages.py:1049-1057" in critical["anchor"]
    # the importability caveat: pinnable, not importable
    assert "importable as a function or constant" in critical["importability"]
    # the caveat: an in-band prose count is NOT a structured receipt field
    assert "NOT A STRUCTURED RECEIPT FIELD" in carriers.IN_BAND_COUNT_CAVEAT.upper()


def test_census_modules_are_import_time_side_effect_free_by_proof() -> None:
    """No module-level calls; module-level assignments are literals.

    This is the dormancy fence for the files THIS phase adds — the
    package import chain's own behaviour is Phase 2's certified ground
    and is outside this file's set.
    """
    for path in CENSUS_MODULES:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            assert isinstance(node, _ALLOWED_TOP_LEVEL), (path.name, type(node).__name__)
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                value = node.value
                assert value is not None and _is_literal(value), (path.name, ast.dump(value)[:80])
            if isinstance(node, ast.Expr):
                assert isinstance(node.value, ast.Constant), (path.name, "non-docstring expr")
            if isinstance(node, ast.If):
                # only the house __main__ guard
                source = ast.dump(node.test)
                assert "__name__" in source and "__main__" in source, path.name


def test_derivation_helper_is_a_function_not_a_side_effect() -> None:
    assert callable(carriers.derive_context_kinds)
    # an empty farm derives an EMPTY set — the helper reads the given
    # root only, never a default tree
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        assert carriers.derive_context_kinds(pathlib.Path(tmp)) == ()
