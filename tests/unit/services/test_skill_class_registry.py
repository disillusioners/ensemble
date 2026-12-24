"""The skill -> class_key map has exactly ONE definition (spec §3.4, §11.4/§11.5).

WHAT THIS FILE PROVES
---------------------
* ``daemon/services/skill_class_registry.py`` is the ONE home of the
  map — the guard and the resolver READ the SAME object.
* Every ``class_key`` the map names is a member of
  ``scripts/maintenance/disk_class_budget.py``'s ``BUDGET_TABLE`` (the
  class-key vocabulary has exactly one owner).
* The report-only groups (UNCLASSIFIED / UNKNOWN-WITH-IDIOMS) are NOT
  in the registry and carry NO class key.
* ``destructive_skill_names()`` is DERIVED from the map, not a
  hand-maintained list.
* The shared map is reachable from BOTH sides of the seam:
  ``daemon.services.skill_class_registry`` and
  ``scripts.maintenance.disk_class_budget`` expose the SAME content.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from daemon.services.skill_class_registry import (
    DESTRUCTIVE_CAPABILITY_UNCLASSIFIED,
    DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS,
    SKILL_CLASS_MAP,
    destructive_class_keys,
    destructive_skill_names,
    is_destructive_class_skill,
)
from daemon.services.skill_load_head_guard import (
    DESTRUCTIVE_SKILL_CLASS_EXECUTES,
    DESTRUCTIVE_SKILL_CLASS_DELEGATING,
    DESTRUCTIVE_CAPABILITY_UNCLASSIFIED as GUARD_UNCLASSIFIED,
    DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS as GUARD_UNKNOWN,
    classify_destructive_capability,
    destructive_class_keys as guard_keys,
)


def test_the_guard_reads_the_shared_map():
    """The guard's names are the SHARED object, not a copy."""
    # The guard's EXECUTES map is the SHARED map's EXECUTES subset:
    # the guard IMPORTS the shared leaf (the same object identity for
    # the names it re-exports).
    assert DESTRUCTIVE_SKILL_CLASS_EXECUTES == {
        k: v for k, v in SKILL_CLASS_MAP.items()
        if k in ("lane-disk-sweep", "worktree-reclaim")
    }
    # The guard imported the shared leaf.
    assert "lane-disk-sweep" in DESTRUCTIVE_SKILL_CLASS_EXECUTES
    # The guard's class-key accessor delegates to the same map.
    assert guard_keys("lane-disk-sweep") == destructive_class_keys(
        "lane-disk-sweep"
    )
    assert classify_destructive_capability("install-opendesign") == (
        "unknown-with-idioms"
    )


def test_the_report_only_groups_are_not_in_the_registry():
    """UNCLASSIFIED / UNKNOWN-WITH-IDIOMS carry no class key."""
    for name in DESTRUCTIVE_CAPABILITY_UNCLASSIFIED:
        assert name not in destructive_skill_names()
        assert destructive_class_keys(name) == ()
    for name in DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS:
        assert name not in destructive_skill_names()
        assert destructive_class_keys(name) == ()
    # The guard's report-only groups are the SAME objects.
    assert GUARD_UNCLASSIFIED is DESTRUCTIVE_CAPABILITY_UNCLASSIFIED
    assert GUARD_UNKNOWN is DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS


def test_destructive_skill_names_is_derived():
    """The registry is the map — no hand-maintained list."""
    assert destructive_skill_names() == frozenset(SKILL_CLASS_MAP)
    assert len(destructive_skill_names()) == 3
    assert is_destructive_class_skill("lane-disk-sweep")
    assert not is_destructive_class_skill("post-fold-residue-sweep")


def test_every_class_key_is_a_budget_table_member():
    """The class-key vocabulary has exactly one owner."""
    repo_root = Path(__file__).resolve().parents[3]
    script = repo_root / "scripts" / "maintenance" / "disk_class_budget.py"
    assert script.is_file()
    import sys
    spec = importlib.util.spec_from_file_location(
        "_dc_budget", script
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["_dc_budget"] = module
    spec.loader.exec_module(module)
    assert getattr(module, "SKILL_CLASS_REGISTRY_LOADED", False) is True
    # Same content on both sides of the seam.
    assert dict(module.SKILL_CLASS_MAP) == dict(SKILL_CLASS_MAP)
    assert frozenset(module.DESTRUCTIVE_SKILL_NAMES) == (
        destructive_skill_names()
    )
    # Every class key the map names is a declared budget class.
    assert module.skill_class_map_unknown_keys() == []
    budget_keys = set(module.BUDGET_TABLE_BY_KEY)
    for class_key in module.skill_class_map_class_keys():
        assert class_key in budget_keys, class_key


def test_the_delegating_class_keys_match_the_budget_table():
    """The two DELEGATING keys are the disk classes they actuate."""
    from daemon.services.skill_class_registry import (
        DESTRUCTIVE_SKILL_CLASS_DELEGATING,
    )

    assert DESTRUCTIVE_SKILL_CLASS_DELEGATING[
        "resource-threshold-response"
    ] == (
        "tmp-first-level-unattended",
        "superseded-release-stage-trees",
    )
    # And the budget table declares both.
    repo_root = Path(__file__).resolve().parents[3]
    script = repo_root / "scripts" / "maintenance" / "disk_class_budget.py"
    import sys
    spec = importlib.util.spec_from_file_location("_dc_budget2", script)
    module = importlib.util.module_from_spec(spec)
    sys.modules["_dc_budget2"] = module
    spec.loader.exec_module(module)
    for key in ("tmp-first-level-unattended",
                "superseded-release-stage-trees"):
        assert key in module.BUDGET_TABLE_BY_KEY, key


def test_the_map_is_not_copied_in_the_guard():
    """The guard IMPORTS the shared map — it holds no literal copy."""
    import inspect

    guard_src = Path(
        __file__
    ).resolve().parents[3].joinpath(
        "daemon", "services", "skill_load_head_guard.py"
    ).read_text(encoding="utf-8")
    # The guard must not re-declare the EXECUTES dict literal.
    assert '"lane-disk-sweep": ("tmp-first-level-unattended",' not in guard_src
    # It must import the shared leaf.
    assert "from .skill_class_registry import" in guard_src
