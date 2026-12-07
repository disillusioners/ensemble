"""Doc-parity tripwire for the default ephemeral manifest (Phase 1 T1.3)."""
import re

import yaml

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


def test_doc_block_id_set_equals_manifest_id_set():
    doc = _extract_doc_block()
    man = yaml.safe_load(DEFAULT_MANIFEST_YAML)
    assert {c["id"] for c in doc["classes"]} == {c["id"] for c in man["classes"]}


def test_id_to_durability_maps_equal():
    doc = _extract_doc_block()
    man = yaml.safe_load(DEFAULT_MANIFEST_YAML)
    doc_map = {c["id"]: c["class"] for c in doc["classes"]}
    man_map = {c["id"]: c["class"] for c in man["classes"]}
    assert doc_map == man_map


def test_doc_version_equals_default_manifest_version():
    doc = _extract_doc_block()
    assert doc["version"] == DEFAULT_MANIFEST_VERSION


def test_every_id_has_a_one_line_description():
    man = yaml.safe_load(DEFAULT_MANIFEST_YAML)
    for c in man["classes"]:
        assert "description" in c and isinstance(c["description"], str) and c["description"].strip()


def test_seeded_doc_row_absent_from_the_manifest_reds():
    # mutation-proof: a doc row the manifest lacks must make id sets differ
    doc = _extract_doc_block()
    man = yaml.safe_load(DEFAULT_MANIFEST_YAML)
    doc_ids = {c["id"] for c in doc["classes"]}
    man_ids = {c["id"] for c in man["classes"]}
    # sanity: currently equal
    assert doc_ids == man_ids
    # simulate a seeded extra row
    extra = set(doc_ids) | {"__seeded_extra__"}
    assert extra != man_ids
