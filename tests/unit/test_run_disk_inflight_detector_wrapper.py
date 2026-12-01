"""Tests for the F17 envelope wrapper.

The wrapper is the production envelope: it verifies the pinned git object,
verifies the blob sha256, and only THEN runs the detector.  It must FAIL
CLOSED on every guard.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
WRAPPER = REPO_ROOT / "scripts" / "maintenance" / "run_disk_inflight_detector.sh"
PINNED_SHA = "43d4a57a5ad2d9b8bd09cd4805fbc2075befecdc"
PINNED_BLOB = "7b7951c03592992f3e2a49202a8f97a373e361e91033b3615b97b9c4b3200f73"


def _live_env() -> dict[str, str]:
    env = dict(os.environ)
    for line in (REPO_ROOT.parent / "agents-ensemble" / ".env").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def _mutate_wrapper(tmp_path: Path, **replacements: str) -> Path:
    text = WRAPPER.read_text()
    for old, new in replacements.items():
        assert old in text, f"pattern not found: {old}"
        text = text.replace(old, new, 1)
    out = tmp_path / "wrapper.sh"
    out.write_text(text)
    out.chmod(0o755)
    return out


def test_good_run_exits_zero_and_emits_json(tmp_path):
    """The happy path: exit 0, valid JSON, shipped grace default."""
    env = _live_env()
    env["ENSEMBLE_REPO_ROOT"] = str(REPO_ROOT)
    env["ENSEMBLE_PYTHON"] = str(REPO_ROOT / ".venv" / "bin" / "python")
    r = subprocess.run(
        [str(WRAPPER), str(REPO_ROOT), "ensemble_prod", "--no-state-write"],
        capture_output=True, text=True, timeout=120, env=env, cwd=str(REPO_ROOT),
    )
    assert r.returncode == 0, r.stderr
    payload = json.loads(r.stdout)
    assert payload["idle_grace_s"] == 21600
    assert "in_flight" in payload
    assert r.stderr == "" or "wrapper:" not in r.stderr


def test_absent_sha_fails_closed(tmp_path):
    """Guard (a): a non-existent commit SHA must fail closed."""
    w = _mutate_wrapper(tmp_path, **{PINNED_SHA: "0" * 40})
    env = _live_env()
    env["ENSEMBLE_REPO_ROOT"] = str(REPO_ROOT)
    env["ENSEMBLE_PYTHON"] = str(REPO_ROOT / ".venv" / "bin" / "python")
    r = subprocess.run([str(w), str(REPO_ROOT), "ensemble_prod"], capture_output=True, text=True,
                       timeout=60, env=env, cwd=str(REPO_ROOT))
    assert r.returncode == 2
    assert "pinned commit" in r.stderr


def test_absent_path_fails_closed(tmp_path):
    """Guard (a): a missing path must fail closed."""
    w = _mutate_wrapper(tmp_path, **{"PINNED_PATH:=scripts/maintenance/disk_inflight_detector.py": "PINNED_PATH:=scripts/maintenance/does_not_exist.py"})
    env = _live_env()
    env["ENSEMBLE_REPO_ROOT"] = str(REPO_ROOT)
    env["ENSEMBLE_PYTHON"] = str(REPO_ROOT / ".venv" / "bin" / "python")
    r = subprocess.run([str(w), str(REPO_ROOT), "ensemble_prod"], capture_output=True, text=True,
                       timeout=60, env=env, cwd=str(REPO_ROOT))
    assert r.returncode == 2
    assert "pinned path" in r.stderr


def test_wrong_blob_hash_fails_closed(tmp_path):
    """Guard (b): a wrong blob hash must fail closed."""
    bad = "0" * 64
    w = _mutate_wrapper(tmp_path, **{PINNED_BLOB: bad})
    env = _live_env()
    env["ENSEMBLE_REPO_ROOT"] = str(REPO_ROOT)
    env["ENSEMBLE_PYTHON"] = str(REPO_ROOT / ".venv" / "bin" / "python")
    r = subprocess.run([str(w), str(REPO_ROOT), "ensemble_prod"], capture_output=True, text=True,
                       timeout=60, env=env, cwd=str(REPO_ROOT))
    assert r.returncode == 2
    assert "blob sha256 mismatch" in r.stderr


def test_no_json_on_stdout_fails(tmp_path):
    """Guard (d): if the detector prints nothing, the wrapper fails."""
    # mutate the wrapper so the python runs a no-op that prints nothing
    w = _mutate_wrapper(tmp_path, **{"\"$PYTHON\" \"$OUT_FILE.script\" --allow-db": "true --"})
    env = _live_env()
    env["ENSEMBLE_REPO_ROOT"] = str(REPO_ROOT)
    env["ENSEMBLE_PYTHON"] = str(REPO_ROOT / ".venv" / "bin" / "python")
    r = subprocess.run([str(w), str(REPO_ROOT), "ensemble_prod"], capture_output=True, text=True,
                       timeout=60, env=env, cwd=str(REPO_ROOT))
    assert r.returncode == 2


def test_missing_db_name_fails(tmp_path):
    env = _live_env()
    env["ENSEMBLE_REPO_ROOT"] = str(REPO_ROOT)
    env["ENSEMBLE_PYTHON"] = str(REPO_ROOT / ".venv" / "bin" / "python")
    r = subprocess.run([str(WRAPPER), str(REPO_ROOT)], capture_output=True, text=True,
                       timeout=60, env=env, cwd=str(REPO_ROOT))
    assert r.returncode == 2
    assert "usage:" in r.stderr


def test_pinned_constants_are_real_and_verifiable():
    """The pinned values must match the committed detector blob (sanity).

    The pinned commit is the detector commit (HEAD~1), which is an ancestor of
    HEAD — the wrapper itself landed in the commit AFTER it, without touching
    the detector blob.
    """
    import subprocess as sp
    # the pinned commit must be an ancestor of HEAD
    anc = sp.run(["git", "merge-base", "--is-ancestor", PINNED_SHA, "HEAD"],
                 capture_output=True, text=True, cwd=str(REPO_ROOT))
    assert anc.returncode == 0, "the pinned commit is not an ancestor of HEAD"
    blob = sp.run(["git", "show", f"{PINNED_SHA}:scripts/maintenance/disk_inflight_detector.py"],
                  capture_output=True, text=True, cwd=str(REPO_ROOT)).stdout
    import hashlib
    assert hashlib.sha256(blob.encode()).hexdigest() == PINNED_BLOB
