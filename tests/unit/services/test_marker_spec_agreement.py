"""Pin the agreement between the two destructive-marker spec files.

Two checked-in JSON files each describe themselves as the SINGLE SOURCE of
the protection-marker strings for their own module:

* ``daemon/services/destructive_marker_spec.json`` — read by the
  RESOLVER (``daemon/services/skill_head_selection.py``).
* ``daemon/services/skill_load_head_guard_markers.json`` — read by the
  GUARD half (``daemon/services/skill_load_head_guard.py``).

Nothing else pins them together, so they can drift silently.  This test
pins ONLY what is TRUE and UNAMBIGUOUS today:

  (i)  the guard's file is a SUPERSET in skill coverage — every skill name
       the resolver's file declares is also declared by the guard's file;
  (ii) for every skill the resolver's file declares, the guard's file
       declares the SAME skill with a BYTE-IDENTICAL marker list.

It does NOT assert that the resolver must know every destructive skill,
and it does NOT assert that the guard's extra skills must be added to the
resolver — that is an open semantic question, recorded as a known gap in
the module report, not a derived fact.

Known gap (recorded, not pinned): the resolver's file declares 1 skill
(``lane-disk-sweep``); the guard's declares 3 (``lane-disk-sweep``,
``worktree-reclaim``, ``resource-threshold-response``).  Operationally this
means the resolver's B4 carve-out can never refuse ``worktree-reclaim`` /
``resource-threshold-response``, while the guard half can.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from daemon.services import skill_head_selection as shs
from daemon.services import skill_load_head_guard as guard

REPO_ROOT = Path(__file__).resolve().parents[3]

RESOLVER_SPEC_PATH = REPO_ROOT / "daemon" / "services" / "destructive_marker_spec.json"
GUARD_SPEC_PATH = REPO_ROOT / "daemon" / "services" / "skill_load_head_guard_markers.json"


@pytest.fixture(autouse=True)
def _reset_caches():
    shs.reset_marker_spec_cache()
    guard._marker_spec_cache = None
    guard._marker_spec_loaded = False
    yield
    shs.reset_marker_spec_cache()
    guard._marker_spec_cache = None
    guard._marker_spec_loaded = False


def _load_both():
    resolver_spec = shs.load_destructive_marker_spec()
    guard_spec = guard.load_protection_markers()
    assert resolver_spec is not None, "resolver marker spec must resolve"
    assert guard_spec is not None, "guard marker spec must resolve"
    return resolver_spec, guard_spec


def test_both_spec_files_exist_and_parse():
    """Both checked-in JSON files exist and carry a non-empty skills map."""
    assert RESOLVER_SPEC_PATH.is_file()
    assert GUARD_SPEC_PATH.is_file()
    resolver_raw = json.loads(RESOLVER_SPEC_PATH.read_text(encoding="utf-8"))
    guard_raw = json.loads(GUARD_SPEC_PATH.read_text(encoding="utf-8"))
    assert isinstance(resolver_raw.get("skills"), dict)
    assert resolver_raw["skills"], "resolver skills map must not be empty"
    assert isinstance(guard_raw.get("skills"), dict)
    assert guard_raw["skills"], "guard skills map must not be empty"


def test_loaders_agree_with_checked_in_files():
    """The daemon loaders return exactly what the checked-in files declare."""
    resolver_raw = json.loads(RESOLVER_SPEC_PATH.read_text(encoding="utf-8"))["skills"]
    guard_raw = json.loads(GUARD_SPEC_PATH.read_text(encoding="utf-8"))["skills"]
    resolver_norm = {k: tuple(v) for k, v in resolver_raw.items()}
    guard_norm = {k: tuple(v) for k, v in guard_raw.items()}
    resolver_spec, guard_spec = _load_both()
    assert resolver_spec == resolver_norm
    assert guard_spec == guard_norm


def test_both_specs_resolve_and_are_non_empty():
    """The loaders resolve and neither skills map is empty (non-vacuous)."""
    resolver_spec, guard_spec = _load_both()
    assert isinstance(resolver_spec, dict)
    assert isinstance(guard_spec, dict)
    assert len(resolver_spec) > 0
    assert len(guard_spec) > 0


def test_guard_skill_coverage_is_superset_of_resolver():
    """(i) every skill the resolver declares is also declared by the guard."""
    resolver_spec, guard_spec = _load_both()
    assert set(resolver_spec).issubset(set(guard_spec)), (
        "resolver declares a skill the guard does not: "
        f"{set(resolver_spec) - set(guard_spec)}"
    )


def test_resolver_skills_have_byte_identical_marker_lists_in_guard():
    """(ii) for each resolver skill, the guard declares the same markers."""
    resolver_spec, guard_spec = _load_both()
    assert resolver_spec, "resolver skills map must not be empty"
    for name, markers in resolver_spec.items():
        assert markers, f"resolver markers for {name!r} must not be empty"
        assert name in guard_spec, f"guard missing skill {name!r}"
        assert guard_spec[name] == markers, (
            f"marker list drift for {name!r}: "
            f"resolver={markers!r} guard={guard_spec[name]!r}"
        )
    # Anchor: the one skill both files are known to share today.
    assert "lane-disk-sweep" in resolver_spec
    assert resolver_spec["lane-disk-sweep"] == guard_spec["lane-disk-sweep"]
