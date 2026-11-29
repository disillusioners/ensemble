"""QW0c — Phase-0 BASELINE FC9 snapshot check.

FC9 (architecture-recommendation.md §7 row 7, plan §5 invariant 7):

    growth_tokens <= max(10_000, 0.25 * baseline_tokens)
    AND growth_pct <= 0.25

Phase 0 records the BASELINE only (zero forward references); full CI-gate
enforcement of the current-vs-baseline leg lands in Phase 2. This test verifies
that the captured baseline snapshot is internally consistent and that the
rule, applied baseline-vs-itself, passes for every primary role.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BASELINE = (
    _REPO_ROOT
    / ".agents"
    / "shared"
    / "planning"
    / "token-cost-optimization"
    / "phase0_baseline_tokens.json"
)


@pytest.fixture(scope="module")
def baseline() -> dict:
    assert _BASELINE.exists(), f"QW0a baseline missing: {_BASELINE}"
    return json.loads(_BASELINE.read_text(encoding="utf-8"))


def test_baseline_uses_canonical_serialization_basis(baseline: dict) -> None:
    basis = baseline["basis"]
    assert basis["encoding"] == "cl100k_base"
    assert "sort_keys=True" in basis["serialization"]
    assert "separators" in basis["serialization"]


@pytest.mark.parametrize("role", ["leader", "developer", "reviewer", "tester"])
def test_fc9_baseline_rule_passes(baseline: dict, role: str) -> None:
    verdict = baseline["fc9_per_role"][role]
    base = baseline["schema_tokens_per_role"][role]
    assert verdict["baseline_tokens"] == base
    assert verdict["current_tokens"] == base
    assert verdict["growth_tokens"] == 0
    assert verdict["growth_pct"] == 0.0
    allowed = max(10_000, 0.25 * base)
    assert verdict["allowed_growth_tokens"] == allowed
    assert verdict["growth_tokens"] <= allowed
    assert verdict["growth_pct"] <= 0.25
    assert verdict["pass"] is True


def test_baseline_records_both_slimming_targets(baseline: dict) -> None:
    targets = baseline["target_tool_schema_tokens"]
    assert set(targets) == {"spawn_instance", "send_message"}
    assert targets["spawn_instance"] > 0
    assert targets["send_message"] > 0
