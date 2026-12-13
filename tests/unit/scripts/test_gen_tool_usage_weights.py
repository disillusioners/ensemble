"""Coverage for ``scripts/gen_tool_usage_weights.py`` (R7).

HERMETIC: no network, no database. Each derivation runs in ~3 s; the file
uses the repo's own tool surface build (offline, numeric manager stand-in).
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / "scripts" / "gen_tool_usage_weights.py"
ARTIFACT_PATH = (
    REPO_ROOT / ".agents" / "shared" / "planning" / "tool-usage-metrics-p1" / "tool-weights.json"
)

CORE = (
    "The weight is the tool's PROMPT-SCHEMA SIZE in tokens — the size of the "
    "JSON schema bytes the provider receives — NOT execution cost. Score = "
    "schema weight × calls is a schema-exposure ranking, not a runtime cost "
    "ranking."
)
EXAMPLE = "spawn_instance (1365) outranks read_file (88) regardless of what either tool costs to run."

UNIT_CLAUSE = (
    "— the tool's PROMPT-SCHEMA SIZE in tokens (the JSON schema bytes sent to "
    "the provider); NOT execution cost."
)


def _load_module():
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    spec = importlib.util.spec_from_file_location("gen_tool_usage_weights", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def mod():
    return _load_module()


# ── (a) determinism ────────────────────────────────────────────────────────


def test_derive_weights_is_deterministic(mod):
    first = mod.derive_weights()
    second = mod.derive_weights()
    assert first == second


def test_pinned_stamp_rebuild_is_byte_identical(mod, tmp_path):
    payload_a = mod.build_payload(
        tree_commit="8990fffde3db0cda96302e9b3ea10e87de84b6c3",
        generated_at="2026-12-13T01:55:00+00:00",
    )
    payload_b = mod.build_payload(
        tree_commit="8990fffde3db0cda96302e9b3ea10e87de84b6c3",
        generated_at="2026-12-13T01:55:00+00:00",
    )
    path_a = tmp_path / "a.json"
    path_b = tmp_path / "b.json"
    mod.write_artifact(path_a, payload_a)
    mod.write_artifact(path_b, payload_b)
    assert path_a.read_bytes() == path_b.read_bytes()


# ── (b) freshness ──────────────────────────────────────────────────────────


def test_committed_artifact_verify_returns_ok(mod):
    fresh = mod.build_payload()
    rc = mod.verify_artifact(ARTIFACT_PATH, fresh)
    assert rc == 0


def test_committed_weights_map_equals_fresh_derivation(mod):
    committed = json.loads(ARTIFACT_PATH.read_text(encoding="utf-8"))
    fresh = mod.derive_weights()
    assert {k: int(v) for k, v in committed["weights"].items()} == fresh


# ── (c) negative control ───────────────────────────────────────────────────


def test_drifted_artifact_verify_returns_nonzero(mod, tmp_path):
    drifted = json.loads(ARTIFACT_PATH.read_text(encoding="utf-8"))
    # change ONE weight
    first_key = sorted(drifted["weights"])[0]
    drifted["weights"][first_key] = drifted["weights"][first_key] + 1
    drifted_path = tmp_path / "drifted.json"
    drifted_path.write_text(
        json.dumps(drifted, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    fresh = mod.build_payload()
    rc = mod.verify_artifact(drifted_path, fresh)
    assert rc != 0


# ── (d) unweighable classification ─────────────────────────────────────────


def test_unweighable_has_exactly_two_family_markers(mod):
    families = mod.unweighable_families()
    assert len(families) == 2


def test_unweighable_markers_are_the_two_families(mod):
    families = mod.unweighable_families()
    assert set(families.keys()) == {"mcp_<server>_<tool>", "plane_*"}


def test_no_unweighable_key_is_a_tool_name(mod):
    families = mod.unweighable_families()
    known = mod.known_tool_names()
    assert set(families.keys()).isdisjoint(known)


def test_static_mcp_rpc_and_plane_sync_carry_weights(mod):
    weights = mod.derive_weights()
    assert "plane_sync_project" in weights
    for name in ("mcp_rpc_list_machine", "mcp_rpc_connect", "mcp_rpc_command",
                 "mcp_rpc_disconnect"):
        # only assert those that are in the vocabulary
        if name in mod.known_tool_names():
            assert name in weights


def test_completeness_gate_fail_closed(mod, monkeypatch):
    original = mod.known_tool_names
    monkeypatch.setattr(
        mod, "known_tool_names", lambda: original() | {"__definitely_missing_tool__"}
    )
    with pytest.raises(ValueError):
        mod.build_payload()


# ── (e) disclosure pin ─────────────────────────────────────────────────────


def test_artifact_method_and_formula_carry_disclosure(mod):
    committed = json.loads(ARTIFACT_PATH.read_text(encoding="utf-8"))
    method = committed["method"]
    formula = committed["formula"]
    # CORE + EXAMPLE must be present in the method field
    assert CORE in method
    assert EXAMPLE in method
    # formula carries the unit clause
    assert UNIT_CLAUSE in formula
    # also check the constants themselves
    assert CORE in mod.METHOD
    assert EXAMPLE in mod.METHOD
    assert UNIT_CLAUSE in mod.FORMULA
