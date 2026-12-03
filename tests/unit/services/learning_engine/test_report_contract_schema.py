"""Phase 2 — THE REPORT CONTRACT: schema, posture, headline gates.

Covers G2.1 (every numeric field is a 4-tuple · no bare numbers),
G2.2 (the report is valid in three postures), G2.7 (secret-free by
construction) and G2.11 (the arbitration headline is the first block).

The assertions here are INDEPENDENT of the implementation's own helpers:
the numeric-leaf walker and the diff walker below are written against
the JSON, not against ``value_shape`` — so a weakened implementation
goes red.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import runpy
from pathlib import Path

import pytest

from daemon.services.learning_engine import report_schema as rs
from daemon.services.learning_engine.value_shape import (
    SecretInPayloadError,
    ValueShapeError,
    assert_secret_free,
    assert_value_shape,
)

#: The repo root, resolved from THIS FILE's own path — never a
#: host-path literal.
REPO_ROOT = Path(__file__).resolve().parents[4]

#: The four fields of a value block (D5.3).
VALUE_FIELDS = {"value", "method", "coverage", "timestamp"}

#: D5.12's VERBATIM corrected door wording — pinned here, independently
#: of the implementation's constant.
D5_12_DOOR_STATE = (
    "On live the D6 act is ONE switch because `ENSEMBLE_AUTH_ENABLED=true` is "
    "set in the env tier, so `auth_config` is populated and the door never "
    "503s. The 503 path itself is REACHABLE and is the designed fail-closed "
    "contract for the auth-OFF posture; it is not a dead branch."
)


# ── independent walkers (written against the JSON, not the impl) ──────


def _numeric_leaves(node, path="$", parent_is_block=False):
    """Yield ``(path, value, parent_is_value_block)`` for numeric leaves."""
    if isinstance(node, dict):
        is_block = VALUE_FIELDS <= set(node)
        for key, child in node.items():
            yield from _numeric_leaves(child, "%s.%s" % (path, key), is_block)
    elif isinstance(node, list):
        for index, child in enumerate(node):
            yield from _numeric_leaves(child, "%s[%d]" % (path, index), parent_is_block)
    elif isinstance(node, bool):
        return
    elif isinstance(node, (int, float)):
        yield path, node, parent_is_block


def _flatten(node, path="$"):
    """Yield ``(path, value)`` for every scalar leaf."""
    if isinstance(node, dict):
        for key, child in node.items():
            yield from _flatten(child, "%s.%s" % (path, key))
    elif isinstance(node, list):
        for index, child in enumerate(node):
            yield from _flatten(child, "%s[%d]" % (path, index))
    else:
        yield path, node


def _value_blocks(node):
    """Yield every value block in the payload."""
    if isinstance(node, dict):
        if VALUE_FIELDS <= set(node):
            yield node
        for child in node.values():
            yield from _value_blocks(child)
    elif isinstance(node, list):
        for child in node:
            yield from _value_blocks(child)


# ── the POPULATED render (the shared fixture) ──────────────────────────
#
# The three "carries no X" nodes below used to scan the DEFAULT render
# — an artifact whose four owner-supplied sections render
# ``UNMEASURABLE(...)`` — so the negative scans could pass on a
# DEGENERATE (near-empty) artifact. Every universal assertion now runs
# on a POPULATED render and asserts NON-EMPTINESS FIRST.


def _populated_sections() -> dict:
    """Two populated spine sections carrying real value blocks."""
    return {
        "dark-switch-registry": {
            "served_live": {
                "value": 21,
                "method": "the HTTP probe of the metrics door",
                "coverage": "37 families",
                "timestamp": "2026-12-02",
            }
        },
        "lane-hours-and-tokens": {
            "lane_hours": {
                "value": "not measured in v1",
                "method": "declared absent (M1 out of v1)",
                "coverage": "n/a",
                "timestamp": "2026-12-03",
            }
        },
    }


def _populated_artifact() -> dict:
    """A render with populated sections, riding-block content and
    ``proposed_actions`` as a list of mappings — the precondition
    fixture for every universal assertion."""
    return rs.render(
        posture="dormant",
        sections=_populated_sections(),
        riding_block_content={
            "carrier-enum": {
                "probe": {
                    "value": "list_projects",
                    "method": "the MCP session probe",
                    "coverage": "one probe",
                    "timestamp": "2026-12-02",
                }
            }
        },
        proposed_actions=[
            {
                "action": "fill the seven slots from the review's spec",
                "group_id": "g1",
                "depends_on": [],
            },
            {
                "action": "route the FD definitions to the research task",
                "group_id": "g2",
                "depends_on": ["g1"],
            },
        ],
        timestamp="2026-12-03",
    )


# ── G2.1 — every numeric field is the 4-tuple ─────────────────────────


def test_g2_1_the_rendered_artifact_carries_no_bare_number():
    artifact = _populated_artifact()
    # NON-EMPTINESS FIRST — the negative scan is vacuous on an empty render
    assert len(artifact["sections"]) == 8, artifact["sections"]
    assert sum(1 for _ in _value_blocks(artifact)) > 0, "no value block at all"
    offenders = [p for p, _v, in_block in _numeric_leaves(artifact) if not in_block]
    assert offenders == [], "bare numbers outside a value block: %s" % offenders


def test_g2_1_every_value_block_names_a_read_site():
    artifact = rs.render(posture="dormant")
    blocks = list(_value_blocks(artifact))
    assert blocks, "the artifact carries no value block at all — the gate would be vacuous"
    for block in blocks:
        method = block["method"]
        assert isinstance(method, str) and method.strip(), block


def test_g2_1_an_absent_section_renders_unmeasurable_in_place():
    artifact = rs.render(posture="dormant")
    ids = [section["id"] for section in artifact["sections"]]
    assert ids == list(rs.SPINE_ORDER)
    for section in artifact["sections"]:
        assert "content" in section, section
    # The P1/P3-owned sections were NOT supplied → they render IN PLACE.
    for section_id in ("dark-switch-registry", "census-accuracy", "lane-hours-and-tokens"):
        section = next(s for s in artifact["sections"] if s["id"] == section_id)
        assert isinstance(section["content"], str), section
        assert section["content"].startswith("UNMEASURABLE("), section


def test_g2_1_the_value_rule_refuses_a_bare_number():
    # the RULE has teeth: it is not a no-op assertion
    with pytest.raises(ValueShapeError):
        assert_value_shape({"somewhere": 7})


def test_g2_1_the_value_rule_refuses_a_half_value_block():
    with pytest.raises(ValueShapeError):
        assert_value_shape({"v": {"value": 7, "method": "m"}})


def test_g2_1_a_value_block_inside_a_list_is_accepted():
    # positive control: the rule does not fire on a legal shape — AND the
    # accepted payload is reported AS value blocks (assert the OUTPUT, not
    # just the absence of a raise): the numeric leaf sits INSIDE a block.
    payload = {"rows": [{"value": 7, "method": "m", "coverage": "c", "timestamp": "t"}]}
    assert_value_shape(payload)  # must not raise
    leaves = list(_numeric_leaves(payload))
    assert leaves == [("$.rows[0].value", 7, True)], leaves
    # PAIRED NEGATIVE: the same list with an INCOMPLETE value block must
    # raise — a stubbed or deleted validator would pass the positive
    # control and miss this.
    with pytest.raises(ValueShapeError):
        assert_value_shape({"rows": [{"value": 7, "method": "m"}]})


# ── G2.2 — the report is valid in three postures ──────────────────────


def test_g2_2_the_artifact_differs_only_in_the_posture_facts():
    artifacts = {p: rs.render(posture=p) for p in ("dormant", "shadow", "live")}
    flat = {p: dict(_flatten(a)) for p, a in artifacts.items()}
    # the STRUCTURE is posture-independent — a posture-dependent key
    # would hide inside a path set difference.
    assert set(flat["dormant"]) == set(flat["shadow"]) == set(flat["live"])
    paths = set(flat["dormant"]) | set(flat["shadow"]) | set(flat["live"])
    differing = {
        path
        for path in paths
        if len({flat[p].get(path) for p in artifacts if path in flat[p]}) > 1
    }
    assert differing, "the three postures rendered identically — the gate would be vacuous"
    for path in differing:
        assert path.rsplit(".", 1)[-1] in ("own_posture", "source_per_signal"), path


def test_g2_2_the_door_state_is_d5_12_verbatim_in_all_three_postures():
    for posture in ("dormant", "shadow", "live"):
        artifact = rs.render(posture=posture)
        assert artifact["posture_line"]["door_state"] == D5_12_DOOR_STATE, posture


def test_g2_2_the_door_is_never_claimed_dark():
    for posture in ("dormant", "shadow", "live"):
        artifact = rs.render(posture=posture, sections=_populated_sections())
        # NON-EMPTINESS FIRST — the negative scans are vacuous on an empty render
        assert len(artifact["sections"]) == 8, artifact["sections"]
        assert sum(1 for _ in _value_blocks(artifact)) > 0, "no value block at all"
        assert "the door is dark" not in artifact["posture_line"]["door_state"], posture
        assert "503 is unreachable" not in artifact["posture_line"]["door_state"], posture
        # and the WHOLE artifact never claims it either
        blob = json.dumps(artifact, ensure_ascii=False)
        assert "the door is dark" not in blob, posture
        assert "503 is unreachable" not in blob, posture


def test_g2_2_the_posture_line_carries_exactly_three_facts():
    line = rs.render(posture="shadow")["posture_line"]
    assert set(line) == {"own_posture", "door_state", "source_per_signal"}
    assert line["own_posture"] == "shadow"
    assert line["source_per_signal"], "the substrate per signal must be named"


def test_g2_2_an_unknown_posture_is_refused():
    from daemon.services.learning_engine.posture import PostureError

    with pytest.raises(PostureError):
        rs.render(posture="sideways")


# ── G2.7 — secret-free by construction ─────────────────────────────────


def _fake_key() -> str:
    """An obviously fake, key-SHAPED secret.

    It is assembled from parts so the literal never appears contiguously
    in this file — and it is NEVER printed.
    """
    return "sk-" + ("FAKE" * 6)


def _leaking_fixture() -> dict:
    return {
        "section": {
            "value": {"api_key": _fake_key()},
            "method": "the fixture",
            "coverage": "the fixture",
            "timestamp": "the fixture",
        },
        "encryption": {"SYSTEM_ENCRYPTION_KEY": "not-a-sha-prefix"},
    }


def test_g2_7_the_writer_assertion_fires_on_a_leaking_payload():
    fixture = _leaking_fixture()
    with pytest.raises(SecretInPayloadError) as excinfo:
        assert_secret_free(fixture)
    message = str(excinfo.value)
    assert _fake_key() not in message, "the refusal message echoed the secret"
    assert "not-a-sha-prefix" not in message, "the refusal message echoed the secret"


def test_g2_7_the_render_refuses_a_leaking_payload():
    fixture = _leaking_fixture()
    with pytest.raises(SecretInPayloadError) as excinfo:
        rs.render(sections={"dark-switch-registry": fixture})
    assert _fake_key() not in str(excinfo.value)


def test_g2_7_a_credential_name_may_carry_a_sha_prefix():
    digest = "0123456789ab"
    payload = {"SYSTEM_ENCRYPTION_KEY": digest, "api_key": digest}
    assert_secret_free(payload)  # must not raise
    # POSITIVE: the accepted payload RENDERS, and the rendered blob
    # carries the {name, sha256[:12]} shape — the digest, never a value.
    artifact = rs.render(sections={"dark-switch-registry": dict(payload)})
    blob = json.dumps(artifact, ensure_ascii=False)
    assert digest in blob, "the sha256[:12] prefix must survive the render"
    # PAIRED NEGATIVE: the SAME credential-named field with a NON-sha
    # value must raise — a stubbed or deleted validator would pass the
    # positive control and miss this.
    with pytest.raises(SecretInPayloadError):
        assert_secret_free({"api_key": "not-a-sha-prefix"})


# ── G2.7b — the value-SHAPE scan (a renamed key is no hiding place) ────


def _jwt_like_token() -> str:
    """A fake JWT, assembled from parts — the literal never appears
    contiguously in this file, and it is NEVER printed."""
    return (
        "eyJ" + "hbGciOiJIUzI1NiJ9" + "."
        + "eyJ" + "zdWIiOiJmYWtlIn0" + "."
        + "ZmFr" + "ZV9zaWc"
    )


def test_g2_7_a_credential_under_a_renamed_key_is_refused_by_shape():
    token = _jwt_like_token()
    with pytest.raises(SecretInPayloadError) as excinfo:
        assert_secret_free({"notes": token})
    message = str(excinfo.value)
    assert "$.notes" in message, message           # the KEY PATH is named
    assert token not in message, "the refusal echoed the value"
    assert token[:10] not in message, "the refusal echoed a value prefix"
    assert (
        hashlib.sha256(token.encode("utf-8")).hexdigest()[:12] in message
    ), "the refusal must carry the value's sha256[:12] prefix"
    assert "\n" not in message, "the refusal must be ONE line"


def test_g2_7_shape_scanning_covers_lists_tuples_and_nesting():
    token = _jwt_like_token()
    # a list element, nested two levels deep
    with pytest.raises(SecretInPayloadError) as excinfo:
        assert_secret_free({"detail": ["harmless", {"deeper": {"inner": [token]}}]})
    assert ".detail[1].deeper.inner[0]" in str(excinfo.value), str(excinfo.value)
    # a tuple element — the walk covers tuples too
    with pytest.raises(SecretInPayloadError):
        assert_secret_free({"log": ("ok", (token,))})
    # inside a VALUE BLOCK (the four-tuple shape is not an exemption)
    with pytest.raises(SecretInPayloadError):
        assert_secret_free(
            {"rows": [{"value": token, "method": "m", "coverage": "c", "timestamp": "t"}]}
        )


def test_g2_7_the_vendor_token_shapes_are_refused_under_innocuous_names():
    github = "ghp_" + "FkeA1bC2dE3fG4hI5jK6"
    aws = "AKIA" + "1B2C3D4E5F6G7H8I"
    slack = "xoxb-" + "123456-fake-fake"
    gitlab = "glpat-" + "Fk3-t0k3n-v4lu3-x"
    for name, token, rule in (
        ("notes", github, "github-token-shape"),
        ("detail", aws, "aws-access-key-shape"),
        ("log", slack, "slack-token-shape"),
        ("misc", gitlab, "gitlab-token-shape"),
    ):
        with pytest.raises(SecretInPayloadError) as excinfo:
            assert_secret_free({name: token})
        assert rule in str(excinfo.value), (name, str(excinfo.value))
        assert token not in str(excinfo.value), name


def test_g2_7_the_render_refuses_a_renamed_key_credential():
    with pytest.raises(SecretInPayloadError) as excinfo:
        rs.render(sections={"dark-switch-registry": {"notes": _jwt_like_token()}})
    assert _jwt_like_token() not in str(excinfo.value)


def test_g2_7_the_legitimate_artifact_shapes_pass_the_shape_scan():
    """The false-positive boundary: sha256[:12] prefixes, UUIDs, commit
    ids and long snake_case names are LEGITIMATE artifact content and
    MUST pass the generic opaque-token rule."""
    assert_secret_free(
        {
            "notes": "d41d8cd98f13",                              # sha256[:12]
            "api_key": "0123456789ab",                            # sha256[:12]
            "instance": "8ac1d994-2d66-4e48-838b-0f42d47746e3",   # a UUID
            "lane_base": "a6d80a8d60e2e9771c167aa7c8afc043f0c88886",  # 40-hex id
            "digest": "68e8a5f0e2c9a1b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7",  # 64-hex
            "detail": "dark_switch_registry_carrier_coverage_probe_long_name",
        }
    )


def test_g2_7_the_rendered_artifact_carries_no_secret():
    artifact = _populated_artifact()
    # NON-EMPTINESS FIRST — the negative scan is vacuous on an empty render
    assert len(artifact["sections"]) == 8, artifact["sections"]
    assert sum(1 for _ in _value_blocks(artifact)) > 0, "no value block at all"
    blob = json.dumps(artifact, ensure_ascii=False)
    assert _fake_key() not in blob
    assert "not-a-sha-prefix" not in blob
    assert _jwt_like_token() not in blob


# ── G2.11 — the arbitration headline is the FIRST block ───────────────


def test_g2_11_the_headline_is_the_first_rendered_block():
    artifact = rs.render(posture="dormant")
    assert list(artifact.keys())[0] == "headline", list(artifact.keys())
    assert artifact["headline"]["ref"]


def test_g2_11_the_headline_names_the_four_carriers():
    artifact = rs.render(posture="dormant")
    headline = artifact["headline"]
    carriers = headline["carriers"]
    assert len(carriers) == 4, carriers
    for carrier in carriers:
        assert carrier["carrier"].strip()
        assert carrier["anchor"].strip()
    assert "FOUR" in headline["headline"]


def test_g2_11_the_project_metadata_carrier_is_allowlisted():
    headline = rs.render(posture="dormant")["headline"]
    fact = headline["double_injection_fact"]
    assert "POK_METADATA_ALLOWLIST" in fact
    assert "allowlisted" in fact.lower()
    assert "TWICE" in fact


def test_g2_11_the_headline_states_no_content_hash_comparison_at_the_seam():
    headline = rs.render(posture="dormant")["headline"]
    proof = headline["no_content_hash_proof"]
    assert "no content-hash comparison" in proof.lower()
    assert "daemon/services/context_messages.py" in proof


def test_g2_11_the_headline_carries_the_ambiguity_disclaimer():
    headline = rs.render(posture="dormant")["headline"]
    assert "AMBIGUOUS" in headline["ambiguity_disclaimer"]


def test_g2_11_the_artifacts_own_numbers_carry_a_reference_to_it():
    artifact = rs.render(posture="dormant")
    blocks = list(_value_blocks(artifact))
    assert blocks, "the artifact carries no value block — the gate would be vacuous"
    for block in blocks:
        assert block.get("ambiguity_ref") == artifact["headline"]["ref"], block


def test_g2_11_the_zero_content_hash_proof_still_holds_in_this_tree():
    """The headline states a fact about the tree — re-verify it."""
    target = REPO_ROOT / "daemon" / "services" / "context_messages.py"
    assert target.is_file(), "the anchored file is missing: %s" % target
    text = target.read_text(encoding="utf-8")
    hits = sum(1 for line in text.splitlines() if "hashlib" in line or "sha256" in line)
    assert hits == 0, "the headline's zero-content-hash proof no longer holds (%d hits)" % hits


# ── the spine itself (T2.1) ────────────────────────────────────────────


def test_the_spine_is_eight_sections_in_the_fixed_order():
    assert list(rs.SPINE_ORDER) == [
        "dark-switch-registry",
        "census-accuracy",
        "mandated-signals",
        "lane-hours-and-tokens",
        "false-dark-labels",
        "consolidation-map",
        "posture-line",
        "proposed-actions",
    ]


def test_the_riding_blocks_are_riding_blocks_not_spine_sections():
    assert set(rs.RIDING_BLOCK_IDS).isdisjoint(set(rs.SPINE_ORDER))
    assert len(rs.RIDING_BLOCK_IDS) == 5


def test_the_render_is_json_serializable():
    artifact = rs.render(posture="live")
    blob = json.dumps(artifact, ensure_ascii=False)
    assert json.loads(blob)["posture_line"]["own_posture"] == "live"


# ── render() shape discipline — loud rejects, never silent accepts ────


def test_g2_1_a_string_proposed_actions_is_refused():
    """A string ``proposed_actions`` would be iterated into CHARACTERS
    (the silent mis-serialisation) — it must be refused BY THE STR GUARD,
    whose one-line refusal NAMES that hazard. (The message pin is what
    makes the ``mutation_g2_1_render_shape`` leg observable: dropping the
    str check lets the sequence guard catch the str instead, with a
    different message — this node then goes RED.)"""
    with pytest.raises(rs.RenderShapeError) as excinfo:
        rs.render(proposed_actions="ship the slots")
    message = str(excinfo.value)
    assert "proposed_actions" in message, message
    assert "\n" not in message, "the refusal must be ONE line"
    assert "iterated into characters" in message, message


def test_g2_1_bytes_proposed_actions_is_refused():
    with pytest.raises(rs.RenderShapeError):
        rs.render(proposed_actions=b"ship the slots")


def test_g2_1_a_non_sequence_proposed_actions_is_refused():
    with pytest.raises(rs.RenderShapeError) as excinfo:
        rs.render(proposed_actions={"action": "a dict is not a sequence"})
    assert "proposed_actions" in str(excinfo.value)


def test_g2_1_a_non_mapping_proposed_action_is_refused():
    with pytest.raises(rs.RenderShapeError) as excinfo:
        rs.render(proposed_actions=["just a string"])
    assert "proposed_actions[0]" in str(excinfo.value), str(excinfo.value)


def test_g2_1_a_list_of_mappings_proposed_actions_renders():
    artifact = rs.render(
        proposed_actions=[{"action": "fill the slots", "group_id": "g1", "depends_on": []}]
    )
    section = next(s for s in artifact["sections"] if s["id"] == "proposed-actions")
    assert section["content"][0]["action"] == "fill the slots"
    assert section["content"][0]["group_id"] == "g1"


def test_g2_1_a_string_sections_parameter_is_refused():
    with pytest.raises(rs.RenderShapeError) as excinfo:
        rs.render(sections="dark-switch-registry")
    message = str(excinfo.value)
    assert "sections" in message, message
    assert "\n" not in message


def test_g2_1_string_sibling_parameters_are_refused():
    for name in (
        "labels_block",
        "riding_block_content",
        "staleness",
        "capture_admission",
        "source_per_signal",
    ):
        with pytest.raises(rs.RenderShapeError) as excinfo:
            rs.render(**{name: "not a mapping"})
        message = str(excinfo.value)
        assert name in message, (name, message)
        assert "\n" not in message, name


def test_g2_1_a_bare_string_section_content_is_refused():
    with pytest.raises(rs.RenderShapeError) as excinfo:
        rs.render(sections={"dark-switch-registry": "perfectly innocent prose"})
    message = str(excinfo.value)
    assert "dark-switch-registry" in message, message
    assert "\n" not in message


def test_g2_1_an_unmeasurable_string_section_content_is_accepted():
    artifact = rs.render(sections={"census-accuracy": rs.unmeasurable("no census in v1")})
    section = next(s for s in artifact["sections"] if s["id"] == "census-accuracy")
    assert section["content"] == "UNMEASURABLE(no census in v1)"


def test_g2_1_a_bare_string_riding_block_content_is_refused():
    with pytest.raises(rs.RenderShapeError) as excinfo:
        rs.render(riding_block_content={"carrier-enum": "the enum prose"})
    assert "carrier-enum" in str(excinfo.value)


def test_g2_1_an_unmeasurable_riding_block_content_is_accepted():
    artifact = rs.render(
        riding_block_content={"carrier-enum": rs.unmeasurable("P5 renders the enum")}
    )
    content = artifact["riding_blocks"]["carrier-enum"]["content"]
    assert content == "UNMEASURABLE(P5 renders the enum)"


def test_g2_1_an_invalid_posture_refusal_is_one_clean_line():
    from daemon.services.learning_engine.posture import PostureError

    with pytest.raises(PostureError) as excinfo:
        rs.render(posture="sideways")
    assert "\n" not in str(excinfo.value)


# ── the pure-data modules are NOT scripts ──────────────────────────────

P2_MODULES = (
    "report_schema",
    "value_shape",
    "labels",
    "label_emitter",
    "signals",
    "metric_slots",
    "budgets",
    "posture",
    "headline",
    "coverage_floor",
    "classifier_table",
    "classifier",
)


@pytest.mark.filterwarnings("ignore::RuntimeWarning")
@pytest.mark.parametrize("module_name", P2_MODULES)
def test_the_pure_data_modules_exit_2_under_main(module_name):
    """``runpy`` each P2 module under ``__main__``: SystemExit code 2,
    EXACTLY ONE stderr line, no traceback. (The package ``__init__``
    pre-imports some submodules, so runpy's harmless
    "found in sys.modules" RuntimeWarning is filtered here.)"""
    qualname = "daemon.services.learning_engine." + module_name
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        with pytest.raises(SystemExit) as excinfo:
            runpy.run_module(qualname, run_name="__main__", alter_sys=False)
    assert excinfo.value.code == 2, (module_name, excinfo.value.code)
    lines = [line for line in err.getvalue().splitlines() if line.strip()]
    assert len(lines) == 1, (module_name, lines)
    assert "usage:" in lines[0], (module_name, lines[0])
