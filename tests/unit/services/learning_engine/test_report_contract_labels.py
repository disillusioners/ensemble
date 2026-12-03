"""Phase 2 — THE CLOSED FALSE-DARK LABEL SET: the reconciliation table + the emitter.

Covers G2.3 (the table is complete, the count is DERIVED from it, and
ZERO free-text labels pass the emitter) and the cross-file check against
the consolidation map's declared set — BY CONTENT, not by a count
asserted twice.

The counts asserted here come from the PLAN; the counts the module
reports come from the TABLE. They are different sources, so the pin has
teeth.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from daemon.services.learning_engine import label_emitter
from daemon.services.learning_engine import labels

#: The repo root, resolved from THIS FILE's own path.
REPO_ROOT = Path(__file__).resolve().parents[4]

#: The consolidation map — the plan set's declared label set.
CONSOLIDATION_MAP = REPO_ROOT / ".agents" / "shared" / "planning" / "learning-engine" / "consolidation-map.md"

#: The nine columns D2.16 fixes.
NINE_COLUMNS = (
    "label",
    "in plan?",
    "in commission?",
    "FD family?",
    "keep/drop/alias",
    "canonical id",
    "definition",
    "example",
    "provenance",
)

#: The plan's four populations (D2.16's count table).
PLAN_POPULATIONS = {
    "names_enumerated": 19,
    "table_rows": 13,
    "canonical_ids": 14,
    "defined": 7,
    "emittable": 7,
}


def _row(**overrides):
    base = {
        "label": "x",
        "in plan?": "yes",
        "in commission?": "no",
        "FD family?": "—",
        "keep/drop/alias": "keep",
        "canonical id": "S1",
        "definition": "a real definition",
        "example": "a real example",
        "provenance": "a test fixture",
    }
    base.update(overrides)
    return base


# ── (a) the count is DERIVED from the table ───────────────────────────


def test_g2_3_a_the_populations_are_derived_from_the_table():
    assert labels.population_counts() == PLAN_POPULATIONS


def test_g2_3_a_the_table_really_has_thirteen_rows():
    assert len(labels.RECONCILIATION_TABLE) == 13


def test_g2_3_a_the_names_enumerated_count_follows_the_rows():
    # the count is DERIVED: adding a row moves it, dropping one moves it
    extra = _row(label="probe-added", **{"canonical id": "S1"})
    derived = labels.derive_rows(list(labels.RECONCILIATION_TABLE) + [extra])
    assert sum(d["names"] for d in derived) == labels.population_counts()["names_enumerated"] + 1


def test_g2_3_a_the_populations_follow_the_table_when_the_table_changes():
    """``population_counts()`` must FOLLOW the table, not restate it.

    A hard-coded count would satisfy every other assertion in this file
    — this one is the only assertion that can see it.
    """
    baseline = labels.population_counts()
    extra = _row(label="probe-added", **{"canonical id": "S8"})
    moved = labels.population_counts(list(labels.RECONCILIATION_TABLE) + [extra])
    assert moved["names_enumerated"] == baseline["names_enumerated"] + 1, moved
    assert moved["table_rows"] == baseline["table_rows"] + 1, moved
    assert moved["canonical_ids"] == baseline["canonical_ids"] + 1, moved
    assert moved["defined"] == baseline["defined"] + 1, moved
    assert moved["emittable"] == baseline["emittable"] + 1, moved


# ── the columns are EXACTLY nine, and `defined` is DERIVED ────────────


def test_g2_3_b_the_table_has_exactly_the_nine_columns():
    assert labels.RECONCILIATION_COLUMNS == NINE_COLUMNS
    for row in labels.RECONCILIATION_TABLE:
        assert set(row) == set(NINE_COLUMNS), row.get("label")


def test_g2_3_b_defined_is_not_a_column():
    assert "defined" not in labels.RECONCILIATION_COLUMNS
    for row in labels.RECONCILIATION_TABLE:
        assert "defined" not in row


def test_g2_3_b_an_alias_row_inherits_its_targets_flag():
    """The inheritance must be OBSERVABLE, not asserted into a tautology.

    Three proofs, each of which can fail:

    1. on the SHIPPED table, every alias's derived ``defined`` flag
       EQUALS its target row's flag;
    2. the derivation READS the TARGET: empty the target's definition
       and example (placeholders) — and every alias row's own prose, so
       the defined=false FAIL rule does not fire on an alias row — and
       the alias's flag must FLIP to False. A hard-coded ``True`` goes
       RED here.
    3. the CONVERSE: empty the alias's own cells but KEEP the target's —
       the alias stays defined=True because it INHERITS, not because of
       its own cells. A derivation that reads its OWN cells goes RED here.
    """
    derived = {d["row"]["label"]: d for d in labels.DERIVED_ROWS}
    keep_by_id = {}
    for entry in derived.values():
        if entry["verdict_kind"] != "alias":
            for cid in entry["introduced_ids"]:
                keep_by_id[cid] = entry
    aliases = [e for e in derived.values() if e["verdict_kind"] == "alias"]
    assert aliases, "the table carries no alias rows — the rule is unexercised"

    # (1) the shipped table: alias flag == target flag
    for entry in aliases:
        target = keep_by_id[entry["alias_target"]]
        assert entry["defined"] == target["defined"], entry["row"]["label"]

    # (2) empty the target (+ every alias's own prose) → the flag FLIPS
    for entry in aliases:
        target_label = keep_by_id[entry["alias_target"]]["row"]["label"]
        alias_labels = {e["row"]["label"] for e in aliases}
        mutated = []
        for row in labels.RECONCILIATION_TABLE:
            row_copy = dict(row)
            if row_copy["label"] == target_label or row_copy["label"] in alias_labels:
                row_copy["definition"] = ""
                row_copy["example"] = ""
            mutated.append(row_copy)
        flipped = {d["row"]["label"]: d for d in labels.derive_rows(mutated)}
        assert flipped[target_label]["defined"] is False, target_label
        assert (
            flipped[entry["row"]["label"]]["defined"] is False
        ), (entry["row"]["label"], "the derivation ignored the emptied target")

    # (3) empty ONLY the alias's own cells; the target stays real → the
    # alias is STILL defined (it inherits), so an own-cells reading is RED
    for entry in aliases:
        alias_label = entry["row"]["label"]
        mutated = []
        for row in labels.RECONCILIATION_TABLE:
            row_copy = dict(row)
            if row_copy["label"] == alias_label:
                row_copy["definition"] = ""
                row_copy["example"] = ""
            mutated.append(row_copy)
        kept = {d["row"]["label"]: d for d in labels.derive_rows(mutated)}
        assert (
            kept[alias_label]["defined"] is True
        ), (alias_label, "the derivation read the alias's OWN cells, not the target")


def test_g2_3_b_the_census_family_row_is_not_defined():
    family = [d for d in labels.DERIVED_ROWS if d["verdict_kind"] != "alias" and len(d["canonical_ids"]) == 7]
    assert len(family) == 1, "the census family must occupy exactly ONE row"
    assert family[0]["defined"] is False
    assert len(family[0]["canonical_ids"]) == 7


def test_g2_3_b_a_defined_row_carries_a_real_definition_and_example():
    for entry in labels.DERIVED_ROWS:
        if not entry["defined"]:
            continue
        row = entry["row"]
        assert row["definition"].strip(), row["label"]
        assert row["example"].strip(), row["label"]
        assert not labels.is_placeholder(row["definition"]), row["label"]
        assert not labels.is_placeholder(row["example"]), row["label"]


def test_g2_3_b_a_placeholder_never_satisfies_a_definition():
    assert labels.is_placeholder("NOT DEFINED IN THIS TREE — nothing defines them")
    assert labels.is_placeholder("(none — a definition is required before an example can exist)")
    assert labels.is_placeholder("")
    assert not labels.is_placeholder("a real definition")


def test_g2_3_b_a_placeholder_row_derives_as_not_defined():
    synthetic = [
        _row(
            label="placeholder-family",
            **{"canonical id": "PX-1 … PX-7", "definition": "NOT DEFINED IN THIS TREE", "example": "(none — nothing yet)"}
        )
    ]
    derived = labels.derive_rows(synthetic)
    assert derived[0]["defined"] is False


def test_g2_3_b_a_real_definition_on_an_undefined_row_is_a_fail():
    synthetic = [
        _row(
            label="liar-family",
            **{"canonical id": "LX-1 … LX-7", "definition": "a REAL definition", "example": "(none — nothing yet)"}
        )
    ]
    with pytest.raises(labels.LabelTableError):
        labels.derive_rows(synthetic)


def test_g2_3_b_an_alias_to_an_unknown_target_is_a_fail():
    synthetic = [_row(label="dangling", **{"keep/drop/alias": "alias → `S99`", "canonical id": "S99"})]
    with pytest.raises(labels.LabelTableError):
        labels.derive_rows(synthetic)


# ── (c) the emittable subset is EXACTLY the defined set ───────────────


def test_g2_3_c_the_emitters_set_is_exactly_the_defined_set():
    emitter = label_emitter.LabelEmitter()
    assert set(emitter.allowed_ids()) == set(labels.defined_ids())
    assert set(emitter.allowed_ids()) == {"S1", "S2", "S3", "S4", "S5", "S6", "S7"}


def test_g2_3_c_the_closed_set_assertion_passes():
    refused_before = label_emitter.DEFAULT_EMITTER.refusals
    label_emitter.assert_closed_set()
    # POSITIVE: the assertion made NO refusal and moved no counter — the
    # closed-set cross-check runs on the catalog, never by emitting.
    assert label_emitter.DEFAULT_EMITTER.refusals == refused_before
    # and the invariant the assertion protects holds from THIS side too:
    # the emittable set IS the defined set, and it is exactly the SEVEN —
    # a deleted ``assert_closed_set`` fails the call above; a stubbed one
    # cannot satisfy these.
    assert set(label_emitter.DEFAULT_EMITTER.allowed_ids()) == set(labels.defined_ids())
    assert set(label_emitter.DEFAULT_EMITTER.allowed_ids()) == {
        "S1", "S2", "S3", "S4", "S5", "S6", "S7"
    }


def test_g2_3_c_no_undefined_label_appears_in_the_emitter():
    allowed = set(label_emitter.DEFAULT_EMITTER.allowed_ids())
    for cid in labels.canonical_ids():
        if cid in labels.defined_ids():
            continue
        assert cid not in allowed, cid


def test_g2_3_c_the_emitter_source_set_names_no_undefined_label():
    """The "label grep over the emitter source set" (G2.3(b))."""
    source_path = Path(label_emitter.__file__)
    assert source_path.is_file(), source_path
    text = source_path.read_text(encoding="utf-8")
    for cid in labels.canonical_ids():
        if cid in labels.defined_ids():
            continue
        assert cid not in text, "the emitter source names the undefined label %s" % cid


# ── the emitter REFUSES ───────────────────────────────────────────────


def test_g2_3_the_emitter_refuses_an_unregistered_label():
    emitter = label_emitter.LabelEmitter()
    with pytest.raises(label_emitter.UnregisteredLabelError) as excinfo:
        emitter.emit("S4-ish")
    assert excinfo.value.rendered == "LABEL_UNREGISTERED(S4-ish)"
    assert emitter.refusals == 1
    assert emitter.refusal_log == ["LABEL_UNREGISTERED(S4-ish)"]


def test_g2_3_the_emitter_refuses_an_undefined_canonical_id():
    emitter = label_emitter.LabelEmitter()
    undefined = [c for c in labels.canonical_ids() if c not in labels.defined_ids()]
    assert undefined, "the fixture needs at least one undefined canonical id"
    with pytest.raises(label_emitter.UnregisteredLabelError) as excinfo:
        emitter.emit(undefined[0])
    assert excinfo.value.rendered.startswith("LABEL_UNREGISTERED(")
    assert emitter.refusals == 1


def test_g2_3_the_emitter_emits_a_registered_label():
    emitter = label_emitter.LabelEmitter()
    entry = emitter.emit("S4")
    assert entry["id"] == "S4"
    assert entry["definition"].strip()
    assert entry["example"].strip()
    assert entry["evidence"].strip()
    assert emitter.refusals == 0


def test_g2_3_the_non_raising_path_returns_the_rendered_refusal():
    emitter = label_emitter.LabelEmitter()
    out = emitter.try_emit("free text")
    assert out["refused"] == "LABEL_UNREGISTERED(free text)"
    assert emitter.refusals == 1


# ── (d) every commission name has a verdict ───────────────────────────


def test_g2_3_d_every_commission_name_has_a_verdict():
    derived = {d["row"]["label"]: d for d in labels.DERIVED_ROWS}
    introduced = {}
    for entry in derived.values():
        if entry["verdict_kind"] == "alias":
            continue
        for cid in entry["canonical_ids"]:
            introduced[cid] = entry
    for cid in labels.COMMISSION_CANONICAL_IDS:
        assert cid in introduced, cid
        assert introduced[cid]["row"]["keep/drop/alias"].strip(), cid
    for cid in labels.COMMISSION_FD_FAMILY_IDS:
        assert cid in introduced, cid
        assert introduced[cid]["row"]["keep/drop/alias"].strip(), cid
    for name in labels.FRONT_DOOR_RELAYED_NAMES:
        assert name in derived, name
        assert derived[name]["row"]["keep/drop/alias"].strip(), name


def test_g2_3_d_the_five_relayed_names_are_aliased_not_dropped():
    derived = {d["row"]["label"]: d for d in labels.DERIVED_ROWS}
    for name in labels.FRONT_DOOR_RELAYED_NAMES:
        assert derived[name]["verdict_kind"] == "alias", name
        assert derived[name]["introduced_ids"] == [], name


# ── the cross-file check: the map and the table agree BY CONTENT ──────


def _map_section_six() -> str:
    assert CONSOLIDATION_MAP.is_file(), "the consolidation map is missing: %s" % CONSOLIDATION_MAP
    text = CONSOLIDATION_MAP.read_text(encoding="utf-8")
    start = text.find("## 6.")
    assert start >= 0, "the consolidation map has no section 6"
    end = text.find("\n## ", start + 1)
    return text[start:] if end < 0 else text[start:end]


def test_g2_3_the_map_and_the_table_agree_by_content():
    section = _map_section_six()
    declared = set(re.findall(r"\bS[1-7]\b", section))
    assert declared == {"S1", "S2", "S3", "S4", "S5", "S6", "S7"}, declared
    table_ids = set(labels.canonical_ids())
    assert declared <= table_ids, declared - table_ids
    # the map also declares the census family by name
    assert "FD-1" in section, "the map no longer declares the census label family"
    # and the table's S-family ids are exactly the map's
    s_family = {cid for cid in table_ids if cid.startswith("S")}
    assert s_family == declared, s_family ^ declared


def test_g2_3_the_map_declares_the_new_label_the_table_carries():
    section = _map_section_six()
    assert "S7" in section
    derived = {d["row"]["label"]: d for d in labels.DERIVED_ROWS}
    assert any("S7" in d["canonical_ids"] for d in derived.values())
