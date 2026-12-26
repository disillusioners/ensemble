"""Dual-parse parity + coverage gaps for host facts (sh fence vs Python fences)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
FENCE = REPO_ROOT / "scripts" / "maintenance" / "disk_sweep_fence.sh"
FACTS_DEFAULT = REPO_ROOT / "scripts" / "maintenance" / "disk_sweep_host_facts"


def _run_sh(facts: Path, host: str):
    r = subprocess.run(
        ["bash", str(FENCE), "--print-host-facts", host, "--host-facts", str(facts)],
        capture_output=True, text=True, cwd=str(REPO_ROOT),
    )
    status = ""
    protected = []
    roots = []
    section = None
    for line in r.stdout.splitlines():
        if line.startswith("status="):
            status = line.split("=", 1)[1]
        elif line == "protected:":
            section = "p"
        elif line == "roots:":
            section = "r"
        elif line.startswith("canonical="):
            section = None
        elif section == "p" and line.strip():
            protected.append(line.strip())
        elif section == "r" and line.strip():
            roots.append(line.strip())
    return status, tuple(protected), tuple(roots), r


def _run_py(facts: Path, host: str, monkeypatch):
    """The daemon-side parse.

    ``monkeypatch`` is a REQUIRED parameter: the daemon resolves its host
    facts from the ENV, so a caller that did not scope that env would read
    an AMBIENT host - never silently.
    """
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST_FACTS", str(facts))
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST", host)
    from daemon.services.disk_watchdog import fences as fmod
    import importlib
    importlib.reload(fmod)
    protected, status = fmod._parse_host_facts(host)
    # roots not exposed by _parse_host_facts; resolve via file read not needed
    return status, tuple(protected), ()


CASES = {
    "aliases": "host nea\nhost Nguyens-MacBook-Air mac\nprotected nea mac /p\n",
    "blanks": "\n\nhost nea\n\nprotected nea /p\n\n",
    "comments": "# top comment\nhost nea\nprotected nea /p\n",
    "crlf": "host nea\r\nprotected nea /p\r\n",
    "duplicate": "host nea\nhost nea\nprotected nea /p\nprotected nea /p\n",
    "spaces_in_path": 'host nea\nprotected nea /path with spaces/x\n',
    "missing_fields": "host nea\nprotected nea\n",
    "multi_token_keys": "host nea\nprotected nea mac /p\n",
    "unknown_key": "host nea\nprotected unknownhost /p\n",
    "inline_hash": "host nea\nprotected nea /p # comment\n",
}


@pytest.mark.parametrize("name,body", list(CASES.items()))
def test_dual_parse_parity(tmp_path, monkeypatch, name, body):
    facts = tmp_path / f"{name}.facts"
    facts.write_bytes(body.encode())
    # normalize CRLF written as bytes already
    for host in ("nea", "mac", "unknownhost"):
        sh_status, sh_prot, sh_roots, sh_r = _run_sh(facts, host)
        py_status, py_prot, _ = _run_py(facts, host, monkeypatch)
        assert sh_status == py_status, (name, host, sh_status, py_status)
        assert sh_prot == py_prot, (name, host, sh_prot, py_prot)


def test_host_facts_empty_file_refuses_all(tmp_path, monkeypatch):
    facts = tmp_path / "empty.facts"
    facts.write_bytes(b"")
    sh_status, sh_prot, sh_roots, sh_r = _run_sh(facts, "nea")
    assert sh_status != "ok"
    # daemon side
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST_FACTS", str(facts))
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST", "nea")
    from daemon.services.disk_watchdog import fences as fmod
    import importlib
    importlib.reload(fmod)
    protected, status = fmod._parse_host_facts("nea")
    assert status != "ok"


def test_daemon_missing_facts_unresolved(tmp_path, monkeypatch):
    facts = tmp_path / "nope.facts"  # does not exist
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST_FACTS", str(facts))
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST", "nea")
    from daemon.services.disk_watchdog import fences as fmod
    import importlib
    importlib.reload(fmod)
    protected, status = fmod._parse_host_facts("nea")
    assert status == "malformed"  # missing file => malformed in py


def test_daemon_resolves_nea_record(monkeypatch):
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST_FACTS", str(FACTS_DEFAULT))
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST", "nea")
    from daemon.services.disk_watchdog import fences as fmod
    import importlib
    importlib.reload(fmod)
    protected, status = fmod._parse_host_facts("nea")
    assert status == "ok"
    assert len(protected) >= 1


def test_negative_control_sibling_not_held_is_fence_ok(tmp_path):
    # (b) negative control: sibling present but NOT held open -> not kept by (b),
    # and not by (a)/(c) -> FENCE_OK
    import subprocess, shutil, os
    root = tmp_path / "root"
    root.mkdir()
    repo = root / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    cand = root / "cs-live"
    cand.mkdir()
    sib = root / "cs-live-qa"
    sib.mkdir()
    # sibling NOT held open (no process)
    cands = root / "cands.txt"
    cands.write_text(str(cand) + "\n")
    facts = tmp_path / "facts"
    facts.write_text("host testhost\nprotected testhost /tmp/protected-dummy\n")
    # no commissions file
    r = subprocess.run(
        ["bash", str(FENCE), "--classify", "--candidates", str(cands),
         "--root", str(root), "--host", "testhost", "--host-facts", str(facts)],
        capture_output=True, text=True, cwd=str(REPO_ROOT),
    )
    # should be FENCE_OK (exit 0) since sibling not held and no live commission
    assert r.returncode == 0, r.stderr
