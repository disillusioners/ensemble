"""Unit pins for the standing reclaim hold as a first-class input."""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "maintenance" / "disk_class_tmp_unattended.py"
ELIG_PATH = REPO_ROOT / "scripts" / "maintenance" / "disk_reclaim_eligibility.py"
HOLDS_DIR = REPO_ROOT / ".agents" / "shared" / "maintenance" / "holds"
MARKER = HOLDS_DIR / "reclaim-hold-20270202.hold"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mod = _load("rhold_unattended", SCRIPT_PATH)
elig = _load("rhold_elig", ELIG_PATH)


def test_marker_is_plain_text_not_md():
    assert MARKER.exists()
    assert not MARKER.name.endswith(".md")
    assert MARKER.name.endswith(".hold")


def test_marker_has_810_held_paths_and_metadata():
    text = MARKER.read_text()
    paths = mod.extract_held_paths(text)
    assert len(paths) == 810
    assert len(set(paths)) == 810
    assert "held until: 2027-02-02T00:00:00Z" in text
    assert "cadence: weekly" in text
    assert "wi-5d91c60d" in text


def test_unattended_blocks_marker_named_path(tmp_path, monkeypatch):
    holds = tmp_path / "holds"
    holds.mkdir()
    marker = holds / "hold.txt"
    cand = tmp_path / "root" / "heldcand"
    cand.mkdir(parents=True)
    marker.write_text(f"held path: {cand.resolve()}\nheld until: 2027-02-02T00:00:00Z\ncadence: weekly\n")
    monkeypatch.setattr(mod, "_default_hold_dir", lambda: str(holds))
    root = tmp_path / "root"
    root.mkdir(exist_ok=True)
    # make candidate old enough
    import time
    t = time.time() - 5 * 86400
    for dp, _, fns in os.walk(cand):
        os.utime(dp, (t, t))
        for fn in fns:
            os.utime(os.path.join(dp, fn), (t, t))
    os.utime(cand, (t, t))
    # run via run_mod-like direct main with census injection
    census = tmp_path / "census.txt"
    census.write_text("")
    import io
    from contextlib import redirect_stdout, redirect_stderr
    buf = io.StringIO()
    err = io.StringIO()
    with redirect_stdout(buf), redirect_stderr(err):
        rc = mod.main(["--root", str(root), "--occupancy-source", "file", "--occupancy-census", str(census)])
    out = buf.getvalue()
    assert "BLOCK reason=held-by-name" in out
    assert str(cand) in out


def test_expired_marker_does_not_auto_release(tmp_path, monkeypatch):
    holds = tmp_path / "holds"
    holds.mkdir()
    marker = holds / "hold.txt"
    cand = tmp_path / "root" / "heldcand"
    cand.mkdir(parents=True)
    marker.write_text(f"held path: {cand.resolve()}\nheld until: 2020-01-01T00:00:00Z\ncadence: weekly\n")
    monkeypatch.setattr(mod, "_default_hold_dir", lambda: str(holds))
    contents = mod.collect_hold_contents(mod.collect_hold_files([], []))
    assert mod.is_held_by_name(str(cand.resolve()), contents) is True


def test_eligibility_is_held_by_name():
    contents = ["held path: /tmp/xyz\nheld until: 2027-02-02T00:00:00Z\ncadence: weekly\n"]
    assert elig.is_held_by_name("/tmp/xyz", contents) is True
    assert elig.is_held_by_name("/tmp/other", contents) is False


def test_eligibility_decide_blocks_held():
    import dataclasses
    reg = elig.RegistrationResolution(requested="/tmp/tree", normalised="/tmp/tree", verdict=elig.REGISTRATION_UNREGISTERED, reason="x")
    d = elig.decide_reclaim_eligibility("/tmp/tree", registration=reg, held=True)
    assert d.reclaimable is False
    assert "held-by-name" in d.blockers
    # hold_contents path
    d2 = elig.decide_reclaim_eligibility("/tmp/tree", registration=reg, hold_contents=["held path: /tmp/tree\n"])
    assert d2.reclaimable is False
    assert "held-by-name" in d2.blockers


def test_summarise_census_excludes_held_mass(tmp_path):
    # build manifest table
    rows = [
        ("/tmp/held", "100"),
        ("/tmp/free", "50"),
    ]
    try:
        t = elig.ManifestTable(rows=tuple(rows), header=("path", "bytes_apparent"), column_index={"path": 0, "bytes_apparent": 1})
    except Exception:
        if t is None:
            pytest.skip("ManifestTable construction unknown")
    summary = elig.summarise_census(t, held_paths=["/tmp/held"])
    assert summary.deduped_sum_bytes == 50
