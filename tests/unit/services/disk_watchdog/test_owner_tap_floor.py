"""Floor gate pins for the owner tap (module A).

The floor must bind on the MEASURED (possibly truncated) lower bound:
a budget-exhausted walk that measured below the floor does NOT qualify.
"""

from __future__ import annotations

import os
import time

import pytest

from daemon.services.disk_watchdog import owner_tap


def _make_dir_entry(tmp_path, *, name="big", n_files=5, file_size=100, age_s=60):
    """A first-level directory entry that exhausts the walk budget."""
    root = tmp_path / "tmp"
    root.mkdir(exist_ok=True)
    entry = root / name
    entry.mkdir(exist_ok=True)
    for index in range(n_files):
        (entry / f"file-{index}").write_bytes(b"x" * file_size)
    stamp = time.time() - age_s
    os.utime(entry, (stamp, stamp))
    return root, entry


def test_budget_exhausted_below_floor_does_not_qualify(tmp_path):
    """NEGATIVE: truncated walk whose lower bound is below the floor
    must not earn the right to interrupt an owner."""
    root, entry = _make_dir_entry(tmp_path, n_files=5, file_size=100)
    found = owner_tap.scan_tmp_entries(
        1000,  # floor above the measured 200-byte lower bound
        tmp_root=str(root),
        walk_budget_entries=2,
    )
    assert found == []


def test_budget_exhausted_above_floor_qualifies_with_inexact(tmp_path):
    """POSITIVE: truncated walk whose lower bound clears the floor
    qualifies, with size_exact False."""
    root, entry = _make_dir_entry(tmp_path, n_files=5, file_size=100)
    found = owner_tap.scan_tmp_entries(
        100,  # floor below the measured 200-byte lower bound
        tmp_root=str(root),
        walk_budget_entries=2,
    )
    assert len(found) == 1
    assert found[0]["path"] == str(entry)
    assert found[0]["size_exact"] is False
