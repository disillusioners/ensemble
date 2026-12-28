"""Tests for the gated retention actions (house-reliability-pack): (C) stale
.staging.* assembly reaping and (D) gated eviction of no-journal-evidence
releases.

All fixtures use mktemp scratch INSTALL_DIRs — never the live install path.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
LIBSH = REPO_ROOT / "scripts" / "upgrade" / "lib.sh"


def _bash(script: str, env=None, timeout=180):
    e = os.environ.copy()
    if env:
        e.update(env)
    return subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, env=e, timeout=timeout
    )


def _read_journal(install_dir):
    jp = Path(install_dir) / "releases" / "state.json"
    return json.loads(jp.read_text())


def _make_release(install_dir, name, manifest=True, staged_at=None):
    import datetime
    d = Path(install_dir) / "releases" / name
    d.mkdir(parents=True, exist_ok=True)
    if manifest:
        sa = staged_at or datetime.datetime.now(datetime.timezone.utc).isoformat()
        (d / "manifest.json").write_text(json.dumps({"staged_at": sa}))
    return d


def _backdate(path, days=10):
    old = time.time() - days * 86400
    os.utime(path, (old, old))


def _dead_pid():
    """A pid that CANNOT exist on this host: strictly ABOVE the kernel's
    pid_max (COMPUTED, never hardcoded).

    NIT-9: a host with a LARGE pid_max (this one tops out at 4194304) can
    have a LIVE process at 999999. A live pre-ctime holder would make the reap
    tests HOLD spuriously (the pid-identity gate would read the live process's
    start time and refuse). The pid is therefore derived from the kernel's own
    ceiling on every run."""
    try:
        pid_max = int(Path("/proc/sys/kernel/pid_max").read_text().strip())
    except (OSError, ValueError):
        pid_max = 32768
    return str(pid_max + 1)


def _fake_proc(tmp_path, pid, start_epoch, btime=1000000000):
    """A fake proc-root carrying <pid>/stat (field 22 = starttime jiffies) and
    a /proc/stat btime line — the SAME seam the liveness probe uses."""
    root = tmp_path / "fakeproc"
    pdir = root / str(pid)
    pdir.mkdir(parents=True)
    hz = 100
    ticks = int((start_epoch - btime) * hz)
    (pdir / "stat").write_text(
        # field 22 (starttime) = token 20 after the ")" tail: state + 18 zeros
        f"{pid} (fakeproc) R " + " ".join(["0"] * 18) + f" {ticks}\n"
    )
    (root / "stat").write_text(f"btime {btime}\n")
    return root


def _fake_proc_btime_proven(tmp_path, btime=1000000000):
    """A fake proc root whose OWN stat PROVES a numeric btime — the SAME seam
    the liveness probe uses. A root that cannot prove its btime proves
    NOTHING (SHOULD-6): every pid then reads as absent and the sweep would
    reap on no evidence at all."""
    root = tmp_path / "fakeproc"
    root.mkdir(parents=True, exist_ok=True)
    (root / "stat").write_text(f"btime {btime}\n")
    return root


def _write_pid_stat(root, pid, content):
    """Write <root>/<pid>/stat — the fixture seam the identity probe reads."""
    pdir = root / str(pid)
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "stat").write_text(content)
    return pdir


def _staging_reap_sweep(install, proc_root):
    """Run the gated retention sweep with a FAKED proc root (the seam the
    liveness probe AND the pid-identity probe share)."""
    env = {
        "INSTALL_DIR": str(install),
        "ENSEMBLE_RETENTION_APPLY": "1",
        "ENSEMBLE_RETENTION_PROC_ROOT": str(proc_root),
    }
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    return _bash(script, env=env)


# The pid-stat content shapes that make the START-TIME field unparsable.
# Each drives a DIFFERENT rc-2 sub-guard of _retention_pid_start_epoch (the
# function's contract: rc 2 = the identity is UNREADABLE -> the caller must
# REFUSE the reap, fail closed):
#   "no-tail"     — the stat line carries no ')' at all: the tail is then the
#                   whole line (non-empty), so the START-TICKS guard fires
#                   (field 22 is absent).
#   "empty-tail"  — the stat line ends at ')' -> the TAIL guard fires.
#   "non-numeric" — the tail carries 20 fields but field 22 is not numeric ->
#                   the NON-NUMERIC START-TICKS guard fires.
_GARBAGE_PID_STAT = {
    "no-tail": "garbage-without-tail\n",
    "empty-tail": "12345 (fakeproc)\n",
    "non-numeric": "12345 (fakeproc) R " + " ".join(["0"] * 18) + " not-a-number\n",
}


def _init_journal(install_dir, current=None, previous=None, quarantined=None):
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
    script = "\n".join(lines) + "\n"
    r = _bash(script)
    assert r.returncode == 0, r.stdout + r.stderr
    if quarantined is not None:
        jp = Path(install_dir) / "releases" / "state.json"
        data = json.loads(jp.read_text())
        data["quarantined"] = quarantined
        jp.write_text(json.dumps(data))


# ---------- (D) gated eviction ----------

def test_default_hold_keeps_no_journal_evidence(tmp_path):
    install = tmp_path / "install"
    install.mkdir()
    _make_release(install, "vCur")
    _make_release(install, "vPrev")
    _make_release(install, "vNoJeOld", staged_at="2020-01-01T00:00:00Z")
    _make_release(install, "vNoJeNew")
    _backdate(install / "releases" / "vNoJeOld")
    _init_journal(install, current="vCur", previous="vPrev")
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env={"INSTALL_DIR": str(install)})
    assert r.returncode == 0, r.stdout + r.stderr
    assert (install / "releases" / "vNoJeOld").exists(), "default must hold no-journal-evidence dir"
    j = _read_journal(install)
    evicts = [h for h in j["history"] if h.get("event") == "retention_evict"]
    assert not evicts, "default must not evict"
    holds = [h for h in j["history"] if h.get("event") == "retention_pin_hold"]
    assert holds, "the hold must be observable in the receipt"
    assert "no-journal-evidence" in holds[-1]["detail"]


def test_gated_evicts_no_journal_evidence(tmp_path):
    install = tmp_path / "install"
    install.mkdir()
    _make_release(install, "vCur")
    _make_release(install, "vPrev")
    _make_release(install, "vNoJeOld", staged_at="2020-01-01T00:00:00Z")
    _make_release(install, "vNoJeNew")
    _backdate(install / "releases" / "vNoJeOld")
    _init_journal(install, current="vCur", previous="vPrev")
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1"}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (install / "releases" / "vNoJeOld").exists(), "gated must evict no-journal-evidence dir"
    j = _read_journal(install)
    evicts = [h for h in j["history"] if h.get("event") == "retention_evict"]
    assert evicts, "eviction must be journaled"
    assert "no-journal-evidence-gated" in evicts[-1]["detail"]


def test_gated_never_evicts_protected(tmp_path):
    install = tmp_path / "install"
    install.mkdir()
    for n in ["vCur", "vPrev", "vInflight", "vPending", "vQuar", "vNoJeOld", "vNoJeNew"]:
        _make_release(install, n)
    _backdate(install / "releases" / "vNoJeOld")
    # healthy pointer: target == journal current
    (install / "current").symlink_to("releases/vCur")
    (install / "releases" / "current").symlink_to("vCur")
    _init_journal(install, current="vCur", previous="vPrev", quarantined=["vQuar"])
    jp = install / "releases" / "state.json"
    data = json.loads(jp.read_text())
    data["in_flight"] = {"kind": "promote", "target": "vInflight", "started_at": "2026-01-01T00:00:00Z"}
    data["pending_op"] = {"target": "vPending"}
    jp.write_text(json.dumps(data))
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1"}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    for protected in ["vCur", "vPrev", "vInflight", "vPending", "vQuar"]:
        assert (install / "releases" / protected).exists(), f"protected {protected} must survive"
    # the journal-less non-protected dir IS evictable under the gate
    assert not (install / "releases" / "vNoJeOld").exists()


def test_gated_manifest_copied_to_evidence_root(tmp_path):
    import datetime
    install = tmp_path / "install"
    install.mkdir()
    _make_release(install, "vCur")
    _make_release(install, "vPrev")
    _make_release(install, "vNoJeOld", staged_at="2020-01-01T00:00:00Z")
    _make_release(install, "vNoJeNew")
    _backdate(install / "releases" / "vNoJeOld")
    _init_journal(install, current="vCur", previous="vPrev")
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1"}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d")
    ev = install / "data" / "evidence" / f"retention-evict-{today}" / "vNoJeOld.manifest.json"
    assert ev.exists(), "manifest must be copied to evidence root"


def test_gated_missing_manifest_refuses(tmp_path):
    install = tmp_path / "install"
    install.mkdir()
    _make_release(install, "vCur")
    _make_release(install, "vPrev")
    _make_release(install, "vNoJeOld", manifest=False)
    _make_release(install, "vNoJeNew")
    _backdate(install / "releases" / "vNoJeOld")
    _init_journal(install, current="vCur", previous="vPrev")
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1"}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (install / "releases" / "vNoJeOld").exists(), "missing manifest must refuse eviction"
    j = _read_journal(install)
    refuses = [h for h in j["history"] if h.get("event") == "retention_refuse"]
    assert any("manifest-missing" in h["detail"] for h in refuses)


# ---------- (D) SHOULD-3: a REFUSED eviction emits NO retention_evict row ----------

@pytest.mark.parametrize(
    "reason",
    ["manifest-missing", "manifest-copy-failed", "evidence-root-unwritable"],
)
def test_refused_eviction_emits_no_evict_row(tmp_path, reason):
    """SHOULD-3 (ORDERING): the `retention_evict` row is the record of a
    REMOVAL. The OLD order appended it BEFORE the provenance (manifest copy)
    check, so a REFUSED eviction left a FALSE `retention_evict` row beside its
    `retention_refuse` row — and promote.sh's absent-target guidance tells
    operators to READ those rows to learn whether retention removed a dir.
    A refusal must emit ONLY the refuse row."""
    import datetime
    install = tmp_path / "install"
    install.mkdir()
    _make_release(install, "vCur")
    _make_release(install, "vPrev")
    _make_release(
        install, "vNoJeOld", staged_at="2020-01-01T00:00:00Z",
        manifest=(reason != "manifest-missing"),
    )
    _make_release(install, "vNoJeNew")
    _backdate(install / "releases" / "vNoJeOld")
    _init_journal(install, current="vCur", previous="vPrev")
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1"}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    if reason == "manifest-copy-failed":
        # the manifest copy is the ONLY cp in the sweep: a cp that fails for
        # the manifest alone simulates a failed provenance copy (a chmod-based
        # simulation would be void when the suite runs as root).
        script = (
            f'export INSTALL_DIR="{install}"; . "{LIBSH}"; '
            'cp() { case "$*" in *.manifest.json*) return 1 ;; esac; '
            'command cp "$@"; }; retention_evict'
        )
    elif reason == "evidence-root-unwritable":
        # the evidence root path exists as a FILE -> mkdir -p cannot make it a
        # directory -> the provenance copy has nowhere to land.
        today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d")
        ev = install / "data" / "evidence" / f"retention-evict-{today}"
        ev.parent.mkdir(parents=True, exist_ok=True)
        ev.write_text("not-a-directory")
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (install / "releases" / "vNoJeOld").exists(), f"{reason} must refuse the eviction"
    j = _read_journal(install)
    evicts = [h for h in j["history"] if h.get("event") == "retention_evict"]
    assert not evicts, (
        f"{reason}: a REFUSED eviction must NOT emit a retention_evict row "
        f"(only the refusal removes nothing); got {evicts}"
    )
    refuses = [h for h in j["history"] if h.get("event") == "retention_refuse"]
    assert any(reason in h["detail"] for h in refuses), (
        f"{reason}: the refusal must be journaled; got {refuses}"
    )


def test_successful_eviction_still_emits_evict_row(tmp_path):
    """The counterpart of SHOULD-3: the ORDERING fix must not swallow the
    evict row of a SUCCESSFUL eviction (the row is the receipt)."""
    install = tmp_path / "install"
    install.mkdir()
    _make_release(install, "vCur")
    _make_release(install, "vPrev")
    _make_release(install, "vNoJeOld", staged_at="2020-01-01T00:00:00Z")
    _make_release(install, "vNoJeNew")
    _backdate(install / "releases" / "vNoJeOld")
    _init_journal(install, current="vCur", previous="vPrev")
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1"}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (install / "releases" / "vNoJeOld").exists(), "the eligible dir must be evicted"
    j = _read_journal(install)
    evicts = [h for h in j["history"] if h.get("event") == "retention_evict"]
    assert evicts, "a SUCCESSFUL eviction must still emit its retention_evict row"
    assert "no-journal-evidence-gated" in evicts[-1]["detail"]


# ---------- (C) staging reap ----------

def test_staging_dry_run_default_reaps_nothing(tmp_path):
    install = tmp_path / "install"
    (install / "releases").mkdir(parents=True, exist_ok=True)
    sd = install / "releases" / f".staging.v1.{_dead_pid()}"
    sd.mkdir()
    _backdate(sd)
    _init_journal(install)
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env={"INSTALL_DIR": str(install)})
    assert r.returncode == 0, r.stdout + r.stderr
    assert sd.exists(), "dry-run default must not reap"


def test_staging_reaped_under_optin(tmp_path):
    install = tmp_path / "install"
    (install / "releases").mkdir(parents=True, exist_ok=True)
    sd = install / "releases" / f".staging.v1.{_dead_pid()}"
    sd.mkdir()
    _backdate(sd)
    _init_journal(install)
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1"}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not sd.exists(), "opt-in must reap stale staging dir"
    j = _read_journal(install)
    reaps = [h for h in j["history"] if h.get("event") == "retention_staging_reap"]
    assert reaps, "the reap must be journaled"
    assert f".staging.v1.{_dead_pid()}" in reaps[-1]["detail"]


def test_staging_with_manifest_refused(tmp_path):
    install = tmp_path / "install"
    (install / "releases").mkdir(parents=True, exist_ok=True)
    sd = install / "releases" / f".staging.v1.{_dead_pid()}"
    sd.mkdir()
    (sd / "manifest.json").write_text("{}")
    _backdate(sd)
    _init_journal(install)
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1"}
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert sd.exists(), "staging dir with manifest must be refused"
    j = _read_journal(install)
    refuses = [h for h in j["history"] if h.get("event") == "retention_refuse"]
    assert any("has-manifest" in h["detail"] for h in refuses)


def test_staging_live_holder_refused(tmp_path):
    install = tmp_path / "install"
    (install / "releases").mkdir(parents=True, exist_ok=True)
    sd = install / "releases" / f".staging.v1.{_dead_pid()}"
    sd.mkdir()
    _backdate(sd)
    _init_journal(install)
    import subprocess as sp
    proc = sp.Popen(["sleep", "60"], cwd=str(sd))
    try:
        env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1"}
        script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
        r = _bash(script, env=env)
        assert r.returncode == 0, r.stdout + r.stderr
        assert sd.exists(), "staging dir with live holder must be refused"
        j = _read_journal(install)
        refuses = [h for h in j["history"] if h.get("event") == "retention_refuse"]
        assert any("live-process-holding-release" in h["detail"] for h in refuses)
    finally:
        proc.terminate()
        proc.wait()


@pytest.mark.skipif(sys.platform != "linux", reason="/proc start-time identity is Linux-only")
def test_staging_recycled_pid_must_be_reaped(tmp_path):
    """A RECYCLED pid (its owner started AFTER the dir was created) must NOT
    block the reap. The fake proc root carries the SAME seam the liveness
    probe uses, so the identity probe and the holder probe agree on which
    process table they inspect."""
    install = tmp_path / "install"
    (install / "releases").mkdir(parents=True, exist_ok=True)
    sd = install / "releases" / f".staging.v1.{_dead_pid()}"
    sd.mkdir()
    _backdate(sd)
    _init_journal(install)
    # the recorded pid's owner started AFTER the dir existed -> recycled
    fake = _fake_proc(tmp_path, int(_dead_pid()), time.time() + 3600)
    env = {
        "INSTALL_DIR": str(install),
        "ENSEMBLE_RETENTION_APPLY": "1",
        "ENSEMBLE_RETENTION_PROC_ROOT": str(fake),
    }
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not sd.exists(), f"a RECYCLED pid must NOT block the reap\nout={r.stdout}\nerr={r.stderr}"
    j = _read_journal(install)
    reaps = [h for h in j["history"] if h.get("event") == "retention_staging_reap"]
    assert reaps, "the reap must be journaled"


@pytest.mark.skipif(sys.platform != "linux", reason="/proc start-time identity is Linux-only")
def test_staging_creator_pid_alive_refused(tmp_path):
    """A TRUE creator whose process is STILL ALIVE (its start time is not
    newer than the dir's own ctime) must block the reap."""
    import subprocess as sp
    install = tmp_path / "install"
    (install / "releases").mkdir(parents=True, exist_ok=True)
    # a live creator: its start precedes the dir's creation
    proc = sp.Popen(["sleep", "60"], cwd=str(tmp_path))
    time.sleep(1.1)
    sd = install / "releases" / f".staging.v1.{proc.pid}"
    sd.mkdir()
    _backdate(sd)   # age gate only; ctime stays kernel-owned (post-spawn)
    _init_journal(install)
    try:
        env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1"}
        script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
        r = _bash(script, env=env)
        assert r.returncode == 0, r.stdout + r.stderr
        assert sd.exists(), "a live TRUE-creator pid must block the reap"
        j = _read_journal(install)
        refuses = [h for h in j["history"] if h.get("event") == "retention_refuse"]
        assert any("creator-pid-alive" in h["detail"] for h in refuses)
    finally:
        proc.terminate()
        proc.wait()


@pytest.mark.skipif(sys.platform != "linux", reason="/proc start-time identity is Linux-only")
@pytest.mark.parametrize("stat_shape", sorted(_GARBAGE_PID_STAT))
def test_staging_unreadable_pid_identity_refused(tmp_path, stat_shape):
    """An unreadable pid start time refuses the reap (fail closed).

    S3 (THE TEST PASSED FOR THE WRONG REASON): the OLD fixture wrote ONLY
    `<fake>/<pid>/stat` and NO `<fake>/stat`, so the root carried no btime
    line. `_retention_pid_start_epoch` proves the ROOT's btime FIRST and
    returns 2 on a btime-less root — the refusal therefore came from the
    BTIME guard and the garbage pid-stat guard was NEVER exercised: the test
    was GREEN for a reason it did not name (and the same reason would have
    been produced by ANY unparsable pid stat, garbage or not).

    The fixture now PROVES the btime (the root carries a numeric btime line),
    so the btime leg PASSES and the refusal is produced by the PID-STAT leg.
    The attribution is pinned by two siblings:
      * `test_staging_btime_less_root_refuses_the_same_garbage_pid_stat` — the
        SAME garbage pid stat under a btime-LESS root refuses as well, so the
        btime leg is a guard of its own (and the btime-PROVEN case above is
        demonstrably NOT refused by it);
      * `test_staging_garbage_pid_stat_refusal_follows_the_pid_stat_not_the_root`
        — the SAME btime-proven root reaps a valid-stat sibling, so the root
        refuses nothing on its own.
    """
    install = tmp_path / "install"
    (install / "releases").mkdir(parents=True, exist_ok=True)
    pid = _dead_pid()
    sd = install / "releases" / f".staging.v1.{pid}"
    sd.mkdir()
    _backdate(sd)
    _init_journal(install)
    fake = _fake_proc_btime_proven(tmp_path)
    _write_pid_stat(fake, pid, _GARBAGE_PID_STAT[stat_shape])
    r = _staging_reap_sweep(install, fake)
    assert r.returncode == 0, r.stdout + r.stderr
    assert sd.exists(), (
        f"{stat_shape}: an unreadable pid identity must refuse the reap\n"
        f"out={r.stdout}\nerr={r.stderr}"
    )
    j = _read_journal(install)
    refuses = [h for h in j["history"] if h.get("event") == "retention_refuse"]
    assert any("pid-identity-unreadable" in h["detail"] for h in refuses), (
        f"{stat_shape}: the refusal must be journaled as pid-identity-unreadable; got {refuses}"
    )
    reaps = [h for h in j["history"] if h.get("event") == "retention_staging_reap"]
    assert not reaps, f"{stat_shape}: a refused reap must NOT emit a retention_staging_reap row"


@pytest.mark.skipif(sys.platform != "linux", reason="/proc start-time identity is Linux-only")
def test_staging_btime_less_root_refuses_the_same_garbage_pid_stat(tmp_path):
    """The SIBLING case of the fixture above: the SAME garbage pid stat under
    a root that CANNOT prove its btime refuses too. The btime leg is a guard
    of its own — so the btime-PROVEN case is not being refused by it (which
    is what makes THAT case a real exercise of the pid-stat guard).

    The root here carries a `<fake>/stat` WITHOUT a btime line (not a missing
    file): the read succeeds and the PROOF still fails, which is the shape a
    real `/proc` would have if its btime line were unreadable.
    """
    install = tmp_path / "install"
    (install / "releases").mkdir(parents=True, exist_ok=True)
    pid = _dead_pid()
    sd = install / "releases" / f".staging.v1.{pid}"
    sd.mkdir()
    _backdate(sd)
    _init_journal(install)
    fake = tmp_path / "fakeproc"
    fake.mkdir()
    (fake / "stat").write_text("cpu  1 2 3 4\nprocesses 42\n")   # NO btime line
    _write_pid_stat(fake, pid, _GARBAGE_PID_STAT["no-tail"])
    r = _staging_reap_sweep(install, fake)
    assert r.returncode == 0, r.stdout + r.stderr
    assert sd.exists(), (
        "a btime-less root must refuse the reap (fail closed)\n"
        f"out={r.stdout}\nerr={r.stderr}"
    )
    j = _read_journal(install)
    refuses = [h for h in j["history"] if h.get("event") == "retention_refuse"]
    assert any("pid-identity-unreadable" in h["detail"] for h in refuses), (
        f"the refusal must be journaled as pid-identity-unreadable; got {refuses}"
    )
    reaps = [h for h in j["history"] if h.get("event") == "retention_staging_reap"]
    assert not reaps, "a refused reap must NOT emit a retention_staging_reap row"


@pytest.mark.skipif(sys.platform != "linux", reason="/proc start-time identity is Linux-only")
def test_staging_garbage_pid_stat_refusal_follows_the_pid_stat_not_the_root(tmp_path):
    """WHICH GUARD refused: ONE sweep, ONE btime-PROVEN root, TWO staging dirs
    that differ ONLY in their pid's stat content.

    The garbage-stat dir is HELD (the pid-stat guard refuses); the valid-stat
    sibling is REAPED (the pid is provably RECYCLED — its owner started after
    the dir was created). The root — and therefore the btime leg — is
    IDENTICAL for both, so the refusal follows the PID STAT and nothing else.
    Without this sibling the refusal could still be attributed to the root.
    """
    install = tmp_path / "install"
    (install / "releases").mkdir(parents=True, exist_ok=True)
    pid_bad = _dead_pid()
    pid_good = str(int(pid_bad) + 1)
    sd_bad = install / "releases" / f".staging.v1.{pid_bad}"
    sd_good = install / "releases" / f".staging.v2.{pid_good}"
    sd_bad.mkdir()
    sd_good.mkdir()
    _backdate(sd_bad)
    _backdate(sd_good)
    _init_journal(install)
    # ONE root: btime-PROVEN, carrying the valid stat of the recycled pid...
    fake = _fake_proc(tmp_path, int(pid_good), time.time() + 3600)
    # ...and the garbage stat of the other pid.
    _write_pid_stat(fake, pid_bad, _GARBAGE_PID_STAT["no-tail"])
    r = _staging_reap_sweep(install, fake)
    assert r.returncode == 0, r.stdout + r.stderr
    assert sd_bad.exists(), (
        f"the garbage-stat dir must be HELD\nout={r.stdout}\nerr={r.stderr}"
    )
    assert not sd_good.exists(), (
        "the valid-stat sibling must still be REAPED — the btime-proven root "
        "must not refuse every reap (this is what pins the refusal onto the "
        f"pid stat)\nout={r.stdout}\nerr={r.stderr}"
    )
    j = _read_journal(install)
    refuses = [h for h in j["history"] if h.get("event") == "retention_refuse"]
    assert any(
        "pid-identity-unreadable" in h["detail"] and pid_bad in h["detail"]
        for h in refuses
    ), f"the garbage-stat dir must be refused as pid-identity-unreadable; got {refuses}"
    reaps = [h for h in j["history"] if h.get("event") == "retention_staging_reap"]
    assert any(pid_good in h["detail"] for h in reaps), (
        f"the valid-stat sibling must emit its reap row; got {reaps}"
    )


@pytest.mark.skipif(sys.platform != "linux", reason="/proc start-time identity is Linux-only")
def test_staging_non_numeric_pid_start_epoch_refused(tmp_path):
    """SHOULD-5 (UNSAFE ERROR DIRECTION): the pid start epoch MUST be NUMERIC
    before it is compared with the dir's creator bound. The OLD shape
    (`[ "$_hrp_pstart" -le "$_hrp_dbound" ] 2>/dev/null`) FELL THROUGH TO THE
    REAP when the comparison ERRORED — the 2>/dev/null hid the error and the
    `if` read the error as "not the creator", so an UNREADABLE identity
    silently became a REAP. A non-numeric start epoch must REFUSE."""
    install = tmp_path / "install"
    (install / "releases").mkdir(parents=True, exist_ok=True)
    sd = install / "releases" / f".staging.v1.{_dead_pid()}"
    sd.mkdir()
    _backdate(sd)
    _init_journal(install)
    # the identity probe returns a NON-NUMERIC start epoch (the seam the old
    # code compared unguarded); everything else (age, no manifest, no holder,
    # journal) is real, so the ONLY thing that can stop the reap is the guard.
    script = (
        f'export INSTALL_DIR="{install}"; . "{LIBSH}"; '
        "_retention_pid_start_epoch() { printf 'not-a-number\\n'; return 0; }; "
        "retention_evict"
    )
    env = {"INSTALL_DIR": str(install), "ENSEMBLE_RETENTION_APPLY": "1"}
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert sd.exists(), "a non-numeric pid start epoch must REFUSE the reap"
    j = _read_journal(install)
    refuses = [h for h in j["history"] if h.get("event") == "retention_refuse"]
    assert any("pid-identity-unreadable" in h["detail"] for h in refuses), (
        f"the refusal must be journaled as pid-identity-unreadable; got {refuses}"
    )
    reaps = [h for h in j["history"] if h.get("event") == "retention_staging_reap"]
    assert not reaps, "a refused reap must NOT emit a retention_staging_reap row"


@pytest.mark.skipif(sys.platform != "linux", reason="/proc start-time identity is Linux-only")
@pytest.mark.parametrize("root_shape", ["empty-root", "stat-without-btime"])
def test_staging_unprovable_proc_root_refused(tmp_path, root_shape):
    """SHOULD-6 (VACUOUS PASS): an absent pid may only be reported DEAD from a
    root whose btime is PROVEN. The OLD code returned rc 1 ("pid dead") from
    ANY root without a `<pid>` dir — so an EMPTY proc root (or one whose stat
    carries no btime) proved NOTHING yet let the sweep reap on no evidence.
    Such a root must REFUSE the reap."""
    install = tmp_path / "install"
    (install / "releases").mkdir(parents=True, exist_ok=True)
    sd = install / "releases" / f".staging.v1.{_dead_pid()}"
    sd.mkdir()
    _backdate(sd)
    _init_journal(install)
    fake = tmp_path / "fakeproc"
    fake.mkdir()
    if root_shape == "stat-without-btime":
        # a /proc/stat WITHOUT a btime line: the epoch conversion is impossible
        (fake / "stat").write_text("cpu  1 2 3 4\nprocesses 42\n")
    env = {
        "INSTALL_DIR": str(install),
        "ENSEMBLE_RETENTION_APPLY": "1",
        "ENSEMBLE_RETENTION_PROC_ROOT": str(fake),
    }
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert sd.exists(), f"{root_shape}: an unprovable proc root must REFUSE the reap"
    j = _read_journal(install)
    refuses = [h for h in j["history"] if h.get("event") == "retention_refuse"]
    assert refuses, f"{root_shape}: the refusal must be journaled"
    reaps = [h for h in j["history"] if h.get("event") == "retention_staging_reap"]
    assert not reaps, f"{root_shape}: a refused reap must NOT emit a retention_staging_reap row"


@pytest.mark.skipif(sys.platform != "linux", reason="/proc start-time identity is Linux-only")
def test_staging_reap_still_works_with_provable_root(tmp_path):
    """The counterpart of SHOULD-6: a proc root that DOES prove its btime and
    carries the pid's stat keeps the (recycled-pid) reap path ALIVE — the
    fail-closed root must not refuse every reap."""
    install = tmp_path / "install"
    (install / "releases").mkdir(parents=True, exist_ok=True)
    sd = install / "releases" / f".staging.v1.{_dead_pid()}"
    sd.mkdir()
    _backdate(sd)
    _init_journal(install)
    fake = _fake_proc(tmp_path, int(_dead_pid()), time.time() + 3600)
    env = {
        "INSTALL_DIR": str(install),
        "ENSEMBLE_RETENTION_APPLY": "1",
        "ENSEMBLE_RETENTION_PROC_ROOT": str(fake),
    }
    script = f'export INSTALL_DIR="{install}"; . "{LIBSH}"; retention_evict'
    r = _bash(script, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not sd.exists(), f"a RECYCLED pid in a PROVABLE root must still be reaped\nout={r.stdout}\nerr={r.stderr}"
    j = _read_journal(install)
    reaps = [h for h in j["history"] if h.get("event") == "retention_staging_reap"]
    assert reaps, "the reap must be journaled"
