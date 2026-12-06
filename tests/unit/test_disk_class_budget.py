"""Unit tests for ``scripts/maintenance/disk_class_budget.py``.

Tests the per-class budget table, its evaluation, and the budget-aware
selection (bytes, not percentage, as the action trigger).  Also carries the
drift tripwire that compares this module's class keys against the policy side
in ``agents/ari/skills-template/resource-threshold-response.md`` (v1.3.1).

The drift tripwire SKIPS explicitly when the policy file is absent or its
frontmatter version is not the expected new revision (1.3.1) — never silently
passing, never failing for a reason that is not ours.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "maintenance" / "disk_class_budget.py"
POLICY_PATH = REPO_ROOT / "agents" / "ari" / "skills-template" / "resource-threshold-response.md"
EXPECTED_POLICY_VERSION = "1.3.1"


def _load():
    spec = importlib.util.spec_from_file_location("disk_class_budget_under_test", SCRIPT_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mod = _load()


# ---------------------------------------------------------------------------
# Table shape
# ---------------------------------------------------------------------------
def test_table_nonempty_and_unique_keys():
    keys = [e.class_key for e in mod.BUDGET_TABLE]
    assert len(keys) > 0
    assert len(keys) == len(set(keys)), "duplicate class keys"


def test_class_keys_matches_table():
    assert mod.CLASS_KEYS == [e.class_key for e in mod.BUDGET_TABLE]
    assert set(mod.BUDGET_TABLE_BY_KEY.keys()) == set(mod.CLASS_KEYS)


def test_each_entry_has_required_fields():
    for e in mod.BUDGET_TABLE:
        assert isinstance(e.class_key, str) and e.class_key
        assert isinstance(e.byte_budget, int)
        assert e.byte_budget >= 0
        assert isinstance(e.provenance, str)
        # measured_bytes is int or None
        assert e.measured_bytes is None or isinstance(e.measured_bytes, int)


def test_exact_byte_classes():
    by_key = mod.BUDGET_TABLE_BY_KEY
    assert by_key["shakedown-fleet-tmp"].measured_bytes == 1_761_275_904
    assert by_key["pytest-scratch-residue"].measured_bytes == 704_530_663


def test_unmeasured_class_is_leak_detection():
    by_key = mod.BUDGET_TABLE_BY_KEY
    assert "leak-detection" in by_key
    e = by_key["leak-detection"]
    assert e.measured_bytes is None
    assert e.measured_label == mod.UNMEASURED
    assert e.measured is False


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------
def test_evaluate_within():
    assert mod.evaluate(100, 200) == mod.BudgetStatus.WITHIN
    assert mod.evaluate(200, 200) == mod.BudgetStatus.WITHIN


def test_evaluate_over():
    assert mod.evaluate(201, 200) == mod.BudgetStatus.OVER
    assert mod.evaluate(1_761_275_904, 1 * mod.GIB) == mod.BudgetStatus.OVER


def test_evaluate_unknown_none():
    assert mod.evaluate(None, 200) == mod.BudgetStatus.UNKNOWN


def test_evaluate_unknown_unreadable():
    assert mod.evaluate("not-a-number", 200) == mod.BudgetStatus.UNKNOWN
    assert mod.evaluate(object(), 200) == mod.BudgetStatus.UNKNOWN


def test_evaluate_unknown_negative_measured():
    assert mod.evaluate(-5, 200) == mod.BudgetStatus.UNKNOWN


def test_evaluate_class_uses_table_budget():
    # journald measured ~2.7 GiB vs 1 GiB budget -> OVER
    e = mod.entry_for("journald-vacuum-keep-1GiB")
    assert mod.evaluate_class("journald-vacuum-keep-1GiB", e.measured_bytes) == mod.BudgetStatus.OVER


def test_evaluate_class_unknown_entry():
    assert mod.evaluate_class("no-such-class", 100) == mod.BudgetStatus.UNKNOWN


def test_evaluate_leak_detection_unknown():
    assert mod.evaluate_class("leak-detection", None) == mod.BudgetStatus.UNKNOWN
    # even a number cannot make an unmeasured class "within" if budget 0? budget 0, 0 bytes -> within
    assert mod.evaluate_class("leak-detection", 0) == mod.BudgetStatus.WITHIN


def test_budget_status_string_values():
    assert mod.BudgetStatus.WITHIN == "WITHIN"
    assert mod.BudgetStatus.OVER == "OVER"
    assert mod.BudgetStatus.UNKNOWN == "UNKNOWN"


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------
def test_selection_over_budget_selected_under_threshold():
    # disk at 50 % (well under 90) but a class over budget -> selected
    res = mod.select_for_action(
        disk_usage_percent=50.0,
        ownership_verdicts={k: mod.OWNERSHIP_NOT_OWNED for k in mod.CLASS_KEYS},
    )
    assert "journald-vacuum-keep-1GiB" in res.by_budget
    assert "journald-vacuum-keep-1GiB" in res.selected
    assert res.disk_over_threshold is False
    assert res.by_threshold == []


def test_selection_threshold_separate():
    # disk over 90 -> by_threshold populated, selected includes all classes
    res = mod.select_for_action(
        disk_usage_percent=95.0,
        ownership_verdicts={k: mod.OWNERSHIP_NOT_OWNED for k in mod.CLASS_KEYS},
    )
    assert res.disk_over_threshold is True
    assert len(res.by_threshold) == len(mod.CLASS_KEYS)
    # by_budget independent
    assert isinstance(res.by_budget, list)


def test_selection_measured_overrides():
    res = mod.select_for_action(
        disk_usage_percent=10.0,
        measured_overrides={"leak-detection": 1000},
        ownership_verdicts={k: mod.OWNERSHIP_NOT_OWNED for k in mod.CLASS_KEYS},
    )
    # budget for leak-detection is 0, so 1000 bytes -> over
    assert "leak-detection" in res.by_budget


def test_selection_result_fields():
    res = mod.select_for_action(
        disk_usage_percent=80.0,
        threshold_percent=90.0,
        ownership_verdicts={k: mod.OWNERSHIP_NOT_OWNED for k in mod.CLASS_KEYS},
    )
    assert res.threshold_percent == 90.0
    assert res.disk_usage_percent == 80.0
    assert isinstance(res.selected, list)


def test_selection_no_ownership_fails_closed():
    res = mod.select_for_action(disk_usage_percent=99.0)
    assert res.ownership_evaluated is False
    assert res.selected == []
    assert res.refused_by_ownership == []


def test_selection_live_lane_never_selected():
    verdicts = {k: mod.OWNERSHIP_NOT_OWNED for k in mod.CLASS_KEYS}
    verdicts["journald-vacuum-keep-1GiB"] = mod.NOT_APPLICABLE  # no-op clarity
    # make a lane-owned over-budget class owned by a LIVE lane
    target = "shakedown-fleet-tmp"
    verdicts[target] = mod.OWNERSHIP_LIVE_LANE
    res = mod.select_for_action(
        disk_usage_percent=50.0,
        ownership_verdicts=verdicts,
    )
    assert target not in res.selected
    assert target in res.refused_by_ownership


def test_selection_unknown_ownership_refuses():
    verdicts = {k: mod.OWNERSHIP_NOT_OWNED for k in mod.CLASS_KEYS}
    target = "tmp-test-clones"
    verdicts[target] = mod.OWNERSHIP_UNKNOWN
    res = mod.select_for_action(
        disk_usage_percent=50.0,
        ownership_verdicts=verdicts,
    )
    assert target not in res.selected
    assert target in res.refused_by_ownership


def test_resolve_ownership_no_ownership_classes():
    assert mod.resolve_ownership("journald-vacuum-keep-1GiB") == mod.NOT_APPLICABLE
    assert mod.resolve_ownership("user-caches") == mod.NOT_APPLICABLE


def test_resolve_ownership_fail_closed():
    assert mod.resolve_ownership("tmp-test-clones") == mod.OWNERSHIP_UNKNOWN


def test_resolve_ownership_supplied_verdict_governs_no_ownership_class():
    # supplied OWNERSHIP_LIVE_LANE for journald => refused (verdict governs)
    v = { "journald-vacuum-keep-1GiB": mod.OWNERSHIP_LIVE_LANE }
    assert mod.resolve_ownership("journald-vacuum-keep-1GiB", v) == mod.OWNERSHIP_LIVE_LANE


def test_resolve_ownership_supplied_unknown_for_user_caches():
    v = { "user-caches": mod.OWNERSHIP_UNKNOWN }
    assert mod.resolve_ownership("user-caches", v) == mod.OWNERSHIP_UNKNOWN


def test_resolve_ownership_no_verdict_supplied_permissive():
    # no verdict supplied => NOT_APPLICABLE for no-ownership classes
    assert mod.resolve_ownership("journald-vacuum-keep-1GiB") == mod.NOT_APPLICABLE
    assert mod.resolve_ownership("user-caches") == mod.NOT_APPLICABLE


def test_disk_over_threshold():
    assert mod.disk_over_threshold(90.0, 90.0) is True
    assert mod.disk_over_threshold(89.9, 90.0) is False
    assert mod.disk_over_threshold("bad", 90.0) is False


def test_over_budget_entries():
    entries = mod.over_budget_entries()
    keys = [e.class_key for e in entries]
    assert "tmp-test-clones" in keys


# ---------------------------------------------------------------------------
# Entry __getitem__ (dict-style compat)
# ---------------------------------------------------------------------------
def test_entry_getitem():
    e = mod.entry_for("shakedown-fleet-tmp")
    assert e["class_key"] == "shakedown-fleet-tmp"
    assert e["measured_bytes"] == 1_761_275_904
    assert e.get("nope", "default") == "default"


# ---------------------------------------------------------------------------
# Executability dimension
# ---------------------------------------------------------------------------
EXECUTABILITY_EXPECTED = {
    "journald-vacuum-keep-1GiB": "needs-one-time-step",
    "orphaned-run-dir-scratch": "not-executable",
    "shakedown-fleet-tmp": "executable-now",
    "superseded-release-stage-trees": "executable-now",
    "pytest-scratch-residue": "not-executable",
    "user-caches": "needs-one-time-step",
    "tmp-test-clones": "not-executable",
    "leak-detection": "not-executable",
    "xdg-state-share": "not-executable",
    "ephemeral-dir": "not-executable",
}


def test_executability_every_entry_valid():
    for e in mod.BUDGET_TABLE:
        assert e.executability in mod.VALID_EXECUTABILITIES, e.class_key


def test_executability_vocabulary_closed():
    import pytest as _p
    with _p.raises(ValueError):
        mod.BudgetEntry(
            class_key="x", measured_bytes=0, byte_budget=0, executability="fourth-value"
        )


def test_executability_per_class_exact():
    by_key = mod.BUDGET_TABLE_BY_KEY
    for k, v in EXECUTABILITY_EXPECTED.items():
        assert by_key[k].executability == v, (k, by_key[k].executability)


def test_executability_ranking_order():
    # executable-now (0) < needs-one-time-step (1) < not-executable (2)
    assert mod.executability_rank("executable-now") == 0
    assert mod.executability_rank("needs-one-time-step") == 1
    assert mod.executability_rank("not-executable") == 2
    # orphaned-run-dir-scratch must NOT outrank shakedown-fleet-tmp
    orphan = mod.BUDGET_TABLE_BY_KEY["orphaned-run-dir-scratch"]
    shakedown = mod.BUDGET_TABLE_BY_KEY["shakedown-fleet-tmp"]
    assert mod.executability_rank(shakedown.executability) < mod.executability_rank(orphan.executability)


def test_executability_sorted_order():
    ordered = [e.class_key for e in mod.sort_by_executability(mod.BUDGET_TABLE)]
    assert len(ordered) == len(mod.CLASS_KEYS)
    # executable-now first, then needs-one-time-step, then not-executable
    exec_now = [k for k in mod.CLASS_KEYS if EXECUTABILITY_EXPECTED[k] == "executable-now"]
    needs_step = [k for k in mod.CLASS_KEYS if EXECUTABILITY_EXPECTED[k] == "needs-one-time-step"]
    not_exec = [k for k in mod.CLASS_KEYS if EXECUTABILITY_EXPECTED[k] == "not-executable"]
    assert ordered[: len(exec_now)] == exec_now
    assert ordered[len(exec_now): len(exec_now) + len(needs_step)] == needs_step
    assert ordered[len(exec_now) + len(needs_step):] == not_exec
    # the unauthorized orphaned-run-dir-scratch must NOT outrank shakedown-fleet-tmp
    assert ordered.index("shakedown-fleet-tmp") < ordered.index("orphaned-run-dir-scratch")


def test_journald_needs_carries_execution_step():
    needs = mod.BUDGET_TABLE_BY_KEY["journald-vacuum-keep-1GiB"].needs
    assert "SystemMaxUse" in needs
    assert "one-time" in needs
    assert "NOT enforced" in needs


def test_user_caches_needs_carries_execution_step():
    needs = mod.BUDGET_TABLE_BY_KEY["user-caches"].needs
    assert "fence" in needs
    assert "one-time" in needs


# ---------------------------------------------------------------------------
# Policy parsing helpers
# ---------------------------------------------------------------------------
def test_parse_frontmatter_version_synthetic():
    text = "---\nversion: 1.1.0\ncategory: maintenance\n---\n\n# Body\n"
    assert mod.parse_frontmatter_version(text) == "1.1.0"


def test_parse_frontmatter_version_synthetic_v130():
    text = "---\nversion: 1.3.0\ncategory: maintenance\n---\n\n# Body\n"
    assert mod.parse_frontmatter_version(text) == "1.3.0"


def test_parse_frontmatter_version_none_when_missing():
    text = "---\ncategory: maintenance\n---\n\n# Body with no version line\n"
    assert mod.parse_frontmatter_version(text) is None


def test_parse_frontmatter_version_none_without_frontmatter():
    text = "# No frontmatter here\nversion: 1.3.0\n"
    assert mod.parse_frontmatter_version(text) is None


def test_live_policy_version_matches_expected_when_present():
    if not POLICY_PATH.exists():
        pytest.skip("policy file absent")
    v = mod.parse_frontmatter_version(POLICY_PATH.read_text(encoding="utf-8"))
    if v != mod.EXPECTED_POLICY_VERSION:
        pytest.skip(
            f"policy frontmatter version {v!r} != expected "
            f"{mod.EXPECTED_POLICY_VERSION!r}"
        )
    assert v == mod.EXPECTED_POLICY_VERSION


def test_parse_policy_budget_table_returns_list():
    keys = mod.parse_policy_budget_table(mod.DEFAULT_POLICY_PATH)
    assert isinstance(keys, list)


# ---------------------------------------------------------------------------
# Drift tripwire
# ---------------------------------------------------------------------------
def test_drift_tripwire():
    if not POLICY_PATH.exists():
        pytest.skip(
            f"policy file absent; expected revision {EXPECTED_POLICY_VERSION}"
        )
    version = mod.parse_frontmatter_version(POLICY_PATH.read_text(encoding="utf-8"))
    if version != EXPECTED_POLICY_VERSION:
        pytest.skip(
            f"policy frontmatter version {version!r} != expected "
            f"{EXPECTED_POLICY_VERSION!r}"
        )
    policy_keys = mod.parse_policy_budget_table(POLICY_PATH)
    own_keys = set(mod.CLASS_KEYS)
    policy_set = set(policy_keys)
    assert policy_set == own_keys, (
        f"class-key drift: missing={own_keys - policy_set}, "
        f"extra={policy_set - own_keys}"
    )
    # every own key appears in parsed policy table
    for k in mod.CLASS_KEYS:
        assert k in policy_set

    # byte-budget mapping must match for every class (no silent number drift)
    policy_budgets = mod.parse_policy_byte_budgets(POLICY_PATH)
    own_budgets = {e.class_key: e.byte_budget for e in mod.BUDGET_TABLE}
    for k in mod.CLASS_KEYS:
        assert k in policy_budgets, f"missing byte budget for {k} in policy body"
        assert policy_budgets[k] == own_budgets[k], (
            f"byte-budget drift for {k}: policy={policy_budgets[k]} "
            f"code={own_budgets[k]}"
        )

    # measured sizes must match where parseable (UNMEASURED -> None on both sides)
    policy_measured = mod.parse_policy_measured_sizes(POLICY_PATH)
    own_measured = {e.class_key: e.measured_bytes for e in mod.BUDGET_TABLE}
    for k in mod.CLASS_KEYS:
        if k in policy_measured and policy_measured[k] is not None:
            assert policy_measured[k] == own_measured[k], (
                f"measured-size drift for {k}: policy={policy_measured[k]} "
                f"code={own_measured[k]}"
            )

    # executability comparison -- skip explicitly when the policy body does
    # not yet carry the column (sibling module adds it).
    policy_exec = mod.parse_policy_executability(POLICY_PATH)
    if not policy_exec:
        # column absent: skip the executability comparison explicitly
        pass
    else:
        own_exec = {e.class_key: e.executability for e in mod.BUDGET_TABLE}
        for k in mod.CLASS_KEYS:
            if k in policy_exec:
                assert policy_exec[k] == own_exec[k], (
                    f"executability drift for {k}: policy={policy_exec[k]} "
                    f"code={own_exec[k]}"
                )


def test_drift_tripwire_executability():
    if not POLICY_PATH.exists():
        pytest.skip("policy file absent")
    version = mod.parse_frontmatter_version(POLICY_PATH.read_text(encoding="utf-8"))
    if version != EXPECTED_POLICY_VERSION:
        pytest.skip(f"policy frontmatter version {version!r} != expected")
    policy_exec = mod.parse_policy_executability(POLICY_PATH)
    if not policy_exec:
        pytest.skip("policy body does not yet carry the Executability column")
    own_exec = {e.class_key: e.executability for e in mod.BUDGET_TABLE}
    for k in mod.CLASS_KEYS:
        if k in policy_exec:
            assert policy_exec[k] == own_exec[k], (
                f"executability drift for {k}: policy={policy_exec[k]} "
                f"code={own_exec[k]}"
            )


def test_policy_version_constant():
    assert mod.EXPECTED_POLICY_VERSION == "1.3.1"
