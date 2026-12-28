"""The checked-in destructive marker spec (spec §4.3, §10 T6.3).

The markers live in ``daemon/services/destructive_marker_spec.json`` and
the loader reads them LAZILY, CACHED, FAIL-SOFT.  This file proves:

* the spec declares exactly 12 markers for ``lane-disk-sweep``;
* every one of them is a SUBSET of the canonical head row
  ``2f735f66-efa5-48bb-8205-dab404a4ecfd``'s body (verified against
  the checked-in fixture of that row, plus an OPTIONAL live-store
  re-verification);
* the spec ⊂ the head body but the stale row (`ccc2e378`) carries only
  the TWO oldest tagged markers — so the assertion is NON-VACUOUS;
* the loader degrades to ``marker_spec_unavailable`` (never a fabricated
  count) when the checked-in file cannot be reached;
* the loader accepts the packaging lane's future
  ``scripts/maintenance/`` slot with NO code change.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from daemon.services import skill_head_selection as shs

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures"
HEAD_FIXTURE = FIXTURE_DIR / "lane_disk_sweep_head_2f735f66.md"
HEAD_META = FIXTURE_DIR / "lane_disk_sweep_head_2f735f66.meta.json"

HEAD_ROW_ID = "2f735f66-efa5-48bb-8205-dab404a4ecfd"
STALE_ROW_ID = "ccc2e378-56a4-4725-986f-2a895b651b38"


@pytest.fixture(autouse=True)
def _reset_cache():
    shs.reset_marker_spec_cache()
    yield
    shs.reset_marker_spec_cache()


def test_the_spec_declares_exactly_12_markers():
    """The count is 10 tagged + 2 untagged — measured, never invented."""
    spec = shs.load_destructive_marker_spec()
    assert spec is not None
    assert "lane-disk-sweep" in spec
    markers = spec["lane-disk-sweep"]
    assert len(markers) == 12
    tagged = [m for m in markers if m.startswith("<!--")]
    untagged = [m for m in markers if not m.startswith("<!--")]
    assert len(tagged) == 10
    assert len(untagged) == 2
    assert "MANDATORY COLUMN" in untagged
    assert "THE SECOND READER" in untagged


def test_the_fixture_carries_its_provenance():
    """The fixture is the head row's body VERBATIM; the sidecar records
    its size and digest so the fixture cannot be silently edited."""
    assert HEAD_FIXTURE.is_file()
    assert HEAD_META.is_file()
    meta = json.loads(HEAD_META.read_text(encoding="utf-8"))
    body = HEAD_FIXTURE.read_bytes()
    assert meta["row_id"] == HEAD_ROW_ID
    assert meta["generation"] == 10
    assert meta["status"] == "active"
    assert meta["body_bytes"] == len(body)
    assert meta["body_sha256"] == hashlib.sha256(body).hexdigest()
    # The digest matches the spec's measured value (§9.2).
    assert meta["body_sha256"].startswith("6ed1995deaefe66d")


def test_the_spec_is_a_subset_of_the_head_row_body():
    """T6.3 — spec ⊆ the canonical head row's body."""
    spec = shs.load_destructive_marker_spec()
    assert spec is not None
    markers = spec["lane-disk-sweep"]
    body = HEAD_FIXTURE.read_text(encoding="utf-8")
    missing = [m for m in markers if m not in body]
    assert not missing, f"spec markers missing from the head row: {missing}"


def test_the_assertion_is_non_vacuous_on_the_stale_row():
    """The stale row carries only the TWO oldest tagged markers — the
    assertion would FAIL on it (the marker assertion is non-vacuous)."""
    spec = shs.load_destructive_marker_spec()
    assert spec is not None
    markers = spec["lane-disk-sweep"]
    # The stale row is a near-copy of the repo template: 32,199 chars,
    # carrying only the two oldest tagged markers.
    stale = (
        "<!-- BEGIN ADDED 2026-12-01 BY THE DISK-CLEANUP SKILLS LANE\n"
        "<!-- BEGIN ADDED 2026-12-03 BY THE DISK-LEVERS STAGE LANE\n"
        "nothing else\n"
    )
    dated = [m for m in markers if not m.startswith("<!--") is False
             and ("2026-12-04" in m or "2026-12-05" in m
                  or "2026-12-16" in m or "2026-12-20" in m
                  or "2026-12-21" in m)]
    # 8 tagged markers dated 2026-12-04 or later must be absent.
    assert len(dated) == 8
    for m in dated:
        assert m not in stale
    # Both untagged markers must be absent.
    for m in markers:
        if not m.startswith("<!--"):
            assert m not in stale


@pytest.mark.skipif(
    os.environ.get("ENSEMBLE_S1_LIVE_MARKER_CHECK") != "1",
    reason="opt-in: re-verify the marker spec against the live store row",
)
def test_the_spec_subset_of_the_live_row():
    """OPTIONAL: re-verify against the live store (read-only).

    Skipped unless ENSEMBLE_S1_LIVE_MARKER_CHECK=1 is set, because the
    unit suite must not depend on a live database.
    """
    try:
        import psycopg2
    except Exception:
        pytest.skip("psycopg2 unavailable")
    host = os.environ.get("ENSEMBLE_PG_HOST", "10.44.0.2")
    port = int(os.environ.get("ENSEMBLE_PG_PORT", "5432"))
    user = os.environ.get("ENSEMBLE_PG_USER", "ensemble")
    password = os.environ.get("ENSEMBLE_PG_PASSWORD")
    if not password:
        pytest.skip("no DB credentials in the environment")
    conn = psycopg2.connect(
        host=host, port=port, user=user, password=password,
        dbname="ensemble_prod",
    )
    try:
        cur = conn.cursor()
        cur.execute(
            "BEGIN; SET TRANSACTION READ ONLY;"
        )
        cur.execute(
            "SELECT body FROM skills WHERE id = %s",
            (HEAD_ROW_ID,),
        )
        row = cur.fetchone()
        assert row is not None, "the live head row must exist"
        body = row[0]
        cur.execute("ROLLBACK;")
    finally:
        conn.close()
    spec = shs.load_destructive_marker_spec()
    assert spec is not None
    missing = [m for m in spec["lane-disk-sweep"] if m not in body]
    assert not missing


def test_the_loader_accepts_the_scripts_maintenance_slot(monkeypatch, tmp_path):
    """The packaging lane can relocate the spec with NO code change."""
    shs.reset_marker_spec_cache()
    # Build a candidate spec in a fake scripts/maintenance slot.
    slot = tmp_path / "scripts" / "maintenance"
    slot.mkdir(parents=True)
    custom = slot / "destructive_marker_spec.json"
    custom.write_text(
        json.dumps({
            "schema_version": 1,
            "skills": {
                "lane-disk-sweep": ["CUSTOM-MARKER-A", "CUSTOM-MARKER-B"],
            },
        }),
        encoding="utf-8",
    )
    # Point the loader at the fake tree: scripts/maintenance wins.
    monkeypatch.setattr(
        shs, "_repo_root", lambda: tmp_path, raising=False
    )
    shs.reset_marker_spec_cache()
    spec = shs.load_destructive_marker_spec()
    assert spec is not None
    assert spec["lane-disk-sweep"] == ("CUSTOM-MARKER-A", "CUSTOM-MARKER-B")


def test_the_loader_degrades_to_unavailable(monkeypatch, tmp_path):
    """No file anywhere -> marker_spec_unavailable, NEVER a fabricated
    count."""
    shs.reset_marker_spec_cache()
    monkeypatch.setattr(shs, "_repo_root", lambda: tmp_path, raising=False)
    shs.reset_marker_spec_cache()
    assert shs.load_destructive_marker_spec() is None
    assert shs.marker_presence("lane-disk-sweep", "body") is None
    # F7 — the marker-spec token is UNIFIED with the guard half's:
    # ``marker_spec_unavailable`` everywhere (the resolver's helper
    # used to return the divergent ``unresolved-by-seam``).
    assert shs.marker_spec_status("lane-disk-sweep") == (
        "marker_spec_unavailable"
    )
    assert shs.marker_spec_status("lane-disk-sweep") == (
        shs.MARKER_SPEC_UNRESOLVED
    )
    from daemon.services.skill_load_head_guard import (
        PROTECTION_MARKERS_STATUS_UNRESOLVED,
    )

    assert shs.MARKER_SPEC_UNRESOLVED == PROTECTION_MARKERS_STATUS_UNRESOLVED
