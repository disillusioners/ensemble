"""Tests for the gated retention actions (house-reliability-pack): (C) stale
.staging.* assembly reaping and (D) gated eviction of no-journal-evidence
releases.

All fixtures use mktemp scratch INSTALL_DIRs — never the live install path.
"""
import json
import os
import subprocess
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
LIBSH = REPO_ROOT / "scripts" / "upgrade" / "lib.sh"


def _bash(script: str, env=None, timeout=120):
    e = os.environ.copy()
    if env:
        e.update(env)
    return subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, env=e, timeout=timeout
    )


def _init_journal(install_dir, current=None, previous=None, history=None, quarantined=None):
    releases = Path(install_dir) / "releases"
    releases.mkdir(parents=True, exist_ok=True)
    lines = [
        f'export INSTALL_DIR="{install_dir}"',
        f'. "{LIBSH}"',
        "journal_init",
    ]
    if current is not None:
        lines.append(f"journal_update current '{json.dumps(current)}'")
    if previous is not None:
        lines.append(f"journal_update previous '{json.dumps(previous)}'")
    if quarantined is not None:
        # set quarantined array via python? Use journal_update? field quarantined is array.
        # Use a direct journal_write patch: read-modify-write through helper is complex;
        # instead write via python json after init? But journal must stay valid.
        # We'll handle quarantined by post-processing the json file.
        pass
    for h in (history or []):
        lines.append(h)
    script = "\n".join(lines) + "\n"
    r = _bash(script)
    assert r.returncode == 0, r.stdout + r.stderr
    if quarantined is not None:
        jp = Path(install_dir) / "releases" / "state.json"
        data = json.loads(jp.read_text())
        data["quarantined"] = quarantined
        jp.write_text(json.dumps(data))


def _read_journal(install_dir):
    jp = Path(install_dir) / "releases" / "state.json"
    return json.loads(jp.read_text())


def _make_release(install_dir, name, manifest=True, staged_at=None):
    d = Path(install_dir) / "releases" / name
    d.mkdir(parents=True, exist_ok=True)
    if manifest:
        import datetime
        sa = staged_at or datetime.datetime.now(datetime.timezone.utc).isoformat()
        (d / "manifest.json").write_text(json.dumps({"staged_at": sa}))
    return d


# ---------- (D) gated eviction ----------

def test_default_hold_keeps_no_journal_evidence(tmp_path):
    install = tmp_path / "install"
    install.mkdir()
    _make_release(install, "vNoJe")
    _init_journal(install, current="vCur", previous="vPrev")
    # run default
    env = {"INSTALL_DIR": str(install)}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (install / "releases" / "vNoJe").exists(), "default must hold no-journal-evidence dir"
    j = _read_journal(install)
    evicts = [h for h in j["history"] if h.get("event") == "retention_evict"]
    assert not evicts, "default must not evict"


def test_gated_evicts_no_journal_evidence(tmp_path):
    install = tmp_path / "install"
    install.mkdir()
    _make_release(install, "vCur")
    _make_release(install, "vPrev")
    _make_release(install, "vNoJe")
    _init_journal(install, current="vCur", previous="vPrev")
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1", "ENSEMBLE_RETENTION_KEEP": "2"}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (install / "releases" / "vNoJe").exists(), "gated must evict no-journal-evidence dir"
    j = _read_journal(install)
    evicts = [h for h in j["history"] if h.get("event") == "retention_evict"]
    assert evicts, "eviction must be journaled"


def test_gated_never_evicts_protected(tmp_path):
    install = tmp_path / "install"
    install.mkdir()
    for n in ["vCur", "vPrev", "vInflight", "vPending", "vPtr", "vQuar", "vNoJe"]:
        _make_release(install, n)
    # pointer symlink
    cur_link = install / "current"
    cur_link.symlink_to("releases/vPtr")
    relcur = install / "releases" / "current"
    relcur.symlink_to("vPtr")
    _init_journal(install, current="vCur", previous="vPrev", quarantined=["vQuar"])
    # in_flight + pending_op
    jp = install / "releases" / "state.json"
    data = json.loads(jp.read_text())
    data["in_flight"] = {"kind": "promote", "target": "vInflight", "started_at": "2026-01-01T00:00:00Z"}
    data["pending_op"] = {"target": "vPending"}
    jp.write_text(json.dumps(data))
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1", "ENSEMBLE_RETENTION_KEEP": "2"}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    for protected in ["vCur", "vPrev", "vInflight", "vPending", "vPtr", "vQuar"]:
        assert (install / "releases" / protected).exists(), f"protected {protected} must survive"
    # vNoJe may or may not be evicted depending keep count; but protected survive
    # cleanup symlink
    if cur_link.is_symlink():
        cur_link.unlink()
    if relcur.is_symlink():
        relcur.unlink()


def test_gated_manifest_copied_to_evidence_root(tmp_path):
    install = tmp_path / "install"
    install.mkdir()
    _make_release(install, "vCur")
    _make_release(install, "vPrev")
    _make_release(install, "vNoJe")
    _init_journal(install, current="vCur", previous="vPrev")
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1", "ENSEMBLE_RETENTION_KEEP": "2"}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    import datetime
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d")
    ev = install / "data" / "evidence" / f"retention-evict-{today}" / "vNoJe.manifest.json"
    assert ev.exists(), "manifest must be copied to evidence root"


def test_gated_missing_manifest_refuses(tmp_path):
    install = tmp_path / "install"
    install.mkdir()
    _make_release(install, "vCur")
    _make_release(install, "vPrev")
    d = _make_release(install, "vNoManifest", manifest=False)
    _init_journal(install, current="vCur", previous="vPrev")
    # make vNoManifest no-journal-evidence by not adding history
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1", "ENSEMBLE_RETENTION_KEEP": "2"}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (install / "releases" / "vNoManifest").exists(), "missing manifest must refuse eviction"


# ---------- (C) staging reap ----------

def test_staging_dry_run_default_reaps_nothing(tmp_path):
    install = tmp_path / "install"
    install.mkdir()
    (install / "releases").mkdir(parents=True, exist_ok=True)
    # stale staging dir, no manifest, dead pid
    sd = install / "releases" / ".staging.v1.999999"
    sd.mkdir()
    # make it old
    old_time = time.time() - 10 * 86400
    os.utime(sd, (old_time, old_time))
    _init_journal(install, current=None, previous=None)
    env = {"INSTALL_DIR": str(install)}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert sd.exists(), "dry-run default must not reap"


def test_staging_reaped_under_optin(tmp_path):
    install = tmp_path / "install"
    install.mkdir()
    (install / "releases").mkdir(parents=True, exist_ok=True)
    sd = install / "releases" / ".staging.v1.999999"
    sd.mkdir()
    old_time = time.time() - 10 * 86400
    os.utime(sd, (old_time, old_time))
    _init_journal(install, current=None, previous=None)
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1", "ENSEMBLE_RETENTION_KEEP": "2"}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not sd.exists(), "opt-in must reap stale staging dir"


def test_staging_with_manifest_refused(tmp_path):
    install = tmp_path / "install"
    install.mkdir()
    (install / "releases").mkdir(parents=True, exist_ok=True)
    sd = install / "releases" / ".staging.v1.999999"
    sd.mkdir()
    (sd / "manifest.json").write_text("{}")
    old_time = time.time() - 10 * 86400
    os.utime(sd, (old_time, old_time))
    _init_journal(install, current=None, previous=None)
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1", "ENSEMBLE_RETENTION_KEEP": "2"}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert sd.exists(), "staging dir with manifest must be refused"


def test_staging_live_holder_refused(tmp_path):
    install = tmp_path / "install"
    install.mkdir()
    (install / "releases").mkdir(parents=True, exist_ok=True)
    sd = install / "releases" / ".staging.v1.999999"
    sd.mkdir()
    old_time = time.time() - 10 * 86400
    os.utime(sd, (old_time, old_time))
    # create a live process holding the dir as cwd
    import subprocess as sp
    proc = sp.Popen(["sleep", "30"], cwd=str(sd))
    try:
        _init_journal(install, current=None, previous=None)
        env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1", "ENSEMBLE_RETENTION_KEEP": "2"}
        script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
        r = _bash(script, env=env)
        assert r.returncode == 0, r.stdout + r.stderr
        assert sd.exists(), "staging dir with live holder must be refused"
    finally:
        proc.terminate()
        proc.wait()


def test_staging_recycled_pid_refused(tmp_path):
    install = tmp_path / "install"
    install.mkdir()
    (install / "releases").mkdir(parents=True, exist_ok=True)
    # use a live pid (current process) but a staging dir named with it -> alive creator pid
    live_pid = os.getpid()
    sd = install / "releases" / f".staging.v1.{live_pid}"
    sd.mkdir()
    old_time = time.time() - 10 * 86400
    os.utime(sd, (old_time, old_time))
    _init_journal(install, current=None, previous=None)
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1", "ENSEMBLE_RETENTION_KEEP": "2"}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert sd.exists(), "staging dir with live/recycled creator pid must be refused"
