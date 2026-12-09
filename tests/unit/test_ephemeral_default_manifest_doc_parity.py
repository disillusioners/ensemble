"""Doc-parity tripwire for the default ephemeral manifest (Phase 1 T1.3).

The tripwire is the FUNCTION ``_assert_parity`` — the doc block and the
shipped manifest must agree.  The mutation leg below MUTATES THE MANIFEST
and asserts the tripwire goes RED; a test that constructs a set inequality
and asserts it is vacuous (it cannot fail).
"""
import re

import pytest
import yaml

import daemon.services.ephemeral_default_manifest as DEFAULT_MODULE
from daemon.services.ephemeral_default_manifest import (
    DEFAULT_MANIFEST_YAML,
    DEFAULT_MANIFEST_VERSION,
)


def _extract_doc_block():
    text = open("docs/guidelines/guideline-ephemeral-split.md").read()
    # find fenced yaml blocks containing the marker
    for m in re.finditer(r"```yaml\n(.*?)```", text, re.DOTALL):
        body = m.group(1)
        if "# ephemeral-default-classes-v1" in body:
            return yaml.safe_load(body)
    raise AssertionError("no fenced yaml block anchored by marker found")


def _manifest() -> dict:
    """The shipped manifest, as parsed — the MUTATION TARGET."""
    return yaml.safe_load(DEFAULT_MODULE.DEFAULT_MANIFEST_YAML)


def _assert_parity(doc: dict, man: dict) -> None:
    """The tripwire itself: the doc block and the manifest must agree."""
    doc_ids = {c["id"] for c in doc["classes"]}
    man_ids = {c["id"] for c in man["classes"]}
    assert doc_ids == man_ids, (
        f"doc/manifest id sets differ: only-in-doc={sorted(doc_ids - man_ids)} "
        f"only-in-manifest={sorted(man_ids - doc_ids)}"
    )
    doc_map = {c["id"]: c["class"] for c in doc["classes"]}
    man_map = {c["id"]: c["class"] for c in man["classes"]}
    assert doc_map == man_map, "doc/manifest class maps differ"
    assert doc["version"] == man["version"], "doc/manifest versions differ"


def test_doc_block_id_set_equals_manifest_id_set():
    _assert_parity(_extract_doc_block(), _manifest())


def test_id_to_durability_maps_equal():
    doc = _extract_doc_block()
    man = _manifest()
    doc_map = {c["id"]: c["class"] for c in doc["classes"]}
    man_map = {c["id"]: c["class"] for c in man["classes"]}
    assert doc_map == man_map


def test_doc_version_equals_default_manifest_version():
    doc = _extract_doc_block()
    assert doc["version"] == DEFAULT_MANIFEST_VERSION


def test_every_id_has_a_one_line_description():
    man = _manifest()
    for c in man["classes"]:
        assert "description" in c and isinstance(c["description"], str) and c["description"].strip()


def test_seeded_doc_row_absent_from_the_manifest_reds(monkeypatch):
    """MUTATION PROOF: mutate the MANIFEST -> the tripwire must go RED.

    The mutation adds a class row the doc block does not carry.  The
    tripwire is then re-run against the mutated manifest and MUST raise.
    (The old version of this test asserted a set inequality it had just
    constructed — vacuous: it could never fail.)
    """
    doc = _extract_doc_block()
    man = _manifest()
    # sanity: the unmutated pair agrees
    _assert_parity(doc, man)

    mutated = dict(man)
    mutated["classes"] = list(man["classes"]) + [
        {"id": "__seeded_extra__", "class": "durable", "description": "seeded"}
    ]
    with pytest.raises(AssertionError):
        _assert_parity(doc, mutated)


def test_seeded_manifest_class_change_reds(monkeypatch):
    """MUTATION PROOF: a flipped class in the MANIFEST turns the tripwire RED."""
    doc = _extract_doc_block()
    man = _manifest()
    mutated = dict(man)
    classes = [dict(c) for c in man["classes"]]
    classes[0]["class"] = "ephemeral" if classes[0]["class"] != "ephemeral" else "durable"
    mutated["classes"] = classes
    with pytest.raises(AssertionError):
        _assert_parity(doc, mutated)


def test_seeded_manifest_version_change_reds():
    """MUTATION PROOF: a version drift in the MANIFEST turns the tripwire RED."""
    doc = _extract_doc_block()
    man = _manifest()
    mutated = dict(man)
    mutated["version"] = "9.9.9"
    with pytest.raises(AssertionError):
        _assert_parity(doc, mutated)


def test_tripwire_reads_the_shipped_manifest_constant():
    """The tripwire's mutation target is the SHIPPED constant, not a copy."""
    assert DEFAULT_MODULE.DEFAULT_MANIFEST_YAML is DEFAULT_MANIFEST_YAML
    assert yaml.safe_load(DEFAULT_MODULE.DEFAULT_MANIFEST_YAML)["version"] == (
        DEFAULT_MANIFEST_VERSION
    )
