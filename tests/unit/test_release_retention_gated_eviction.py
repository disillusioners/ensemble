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


# ── the ROTATED-JOURNAL ARCHIVE fixtures (v0.33.6 cut, item-06) ─────────────
#
# The archive files live in releases/journal-history/ and carry the history
# rows the live document dropped on rotation. The house's writer
# (daemon/tools/upgrade_journal.py `_write_archive`) emits a COMPACT JSON
# ARRAY of rows, `ts` first — that is the shape these fixtures reproduce.


def _row(ts, event, detail):
    """One journal history row, in the house's key order (`ts` first)."""
    return {"ts": ts, "event": event, "detail": detail}


def _write_archive(install_dir, name, payload):
    """Write one archive file. `payload` is the raw bytes/str to store."""
    d = Path(install_dir) / "releases" / "journal-history"
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    if isinstance(payload, (bytes, bytearray)):
        p.write_bytes(bytes(payload))
    else:
        p.write_text(payload)
    return p


def _write_archive_rows(install_dir, name, rows, shape="array"):
    """Write one archive file carrying `rows`.

    shape="array"  -> the MEASURED house shape: a compact JSON ARRAY of rows.
    shape="object" -> the DEFENSIVE SECOND: a journal-shaped document whose
                      `history` array holds the rows.
    """
    if shape == "array":
        payload = json.dumps(rows, separators=(",", ":"))
    elif shape == "object":
        payload = json.dumps({"history": rows}, separators=(",", ":"))
    else:
        raise ValueError(shape)
    return _write_archive(install_dir, name, payload)


def _seed_journal(install_dir, current=None, previous=None, rows=()):
    """journal_init + the current/previous pins + history rows, all through
    the REAL helpers (the house discipline: the journal is built only through
    journal_init / journal_update / journal_history_append)."""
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
    for event, detail in rows:
        lines.append(f"journal_history_append {event} {json.dumps(detail)}")
    script = "\n".join(lines) + "\n"
    r = _bash(script)
    assert r.returncode == 0, r.stdout + r.stderr


def _archive_fixture(install_dir, archive_rows=None, live_rows=None,
                     shape="array", archive_name="2026-02-01T00:00:00Z.000000.json"):
    """The (a)/(b)/(d)/(e)/(f) fixture.

    FIVE release dirs (real pressure: keep=3, so the sweep has candidates)
    plus the rotated-archive dir. `vArch`'s ONLY lifecycle row lives in the
    ARCHIVE; the live window carries the version-greater successor's commit
    row, so the archive is what makes vArch eligible at all.
    """
    for name in ["vCur", "vPrev", "vArch", "vOther", "vNew"]:
        _make_release(install_dir, name, staged_at="2026-03-01T00:00:00Z")
    _backdate(install_dir / "releases" / "vArch", days=20)
    if archive_rows is None:
        archive_rows = [
            _row("2026-01-01T00:00:00Z", "staged",
                 f"release vArch staged at {install_dir}/releases/vArch (rollback_safe=true)"),
        ]
    if live_rows is None:
        live_rows = [
            ("commit", "promote vNew committed (reason=promote)"),
        ]
    _seed_journal(install_dir, current="vCur", previous="vPrev", rows=live_rows)
    if archive_rows:
        _write_archive_rows(install_dir, archive_name, archive_rows, shape=shape)
    return install_dir


def _sweep(install_dir, env=None):
    e = {"INSTALL_DIR": str(install_dir)}
    if env:
        e.update(env)
    script = f'export INSTALL_DIR="{install_dir}"; . "{LIBSH}"; retention_evict'
    return _bash(script, env=e)


def _rows(install_dir, event):
    j = _read_journal(install_dir)
    return [h for h in j["history"] if h.get("event") == event]


def _details(install_dir):
    """The (event, detail) pairs of the journal history — the observable
    contract of a sweep (the `ts` differs between two runs of the same
    fixture, so it is excluded from the comparison)."""
    j = _read_journal(install_dir)
    return [(h.get("event"), h.get("detail")) for h in j["history"]]


def _hold_reason(install_dir, name):
    """The hold reason the LAST `retention_pin_hold` row assigned to `name`.

    The row's format is FROZEN: `held=<V,...> reasons=<r1:r2,...>` — the two
    lists are PARALLEL, so the reason of one dir is read by INDEX."""
    holds = _rows(install_dir, "retention_pin_hold")
    if not holds:
        return None
    held = reasons = ""
    for part in holds[-1]["detail"].split():
        if part.startswith("held="):
            held = part[len("held="):]
        elif part.startswith("reasons="):
            reasons = part[len("reasons="):]
    names = held.split(",") if held else []
    rs = reasons.split(":") if reasons else []
    if name not in names:
        return None
    return rs[names.index(name)]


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


# ══════════════════════════════════════════════════════════════════════════
# ROTATED-JOURNAL ARCHIVE EVIDENCE (v0.33.6 cut, item-06)
#
# The retention reader used to decide a release dir's eligibility from the
# LIVE journal window ONLY, so a release whose only lifecycle evidence had
# rotated out into releases/journal-history/*.json was HELD as
# `no-journal-evidence` even though the journal DOES evidence it.
#
# The cure is TWO KEYS, BOTH DEFAULT OFF:
#   ENSEMBLE_RETENTION_ARCHIVE_EVIDENCE=1        — read the archives at all
#   ENSEMBLE_RETENTION_EVICT_ARCHIVE_EVIDENCE=1   — allow evicting a release
#       whose supersede chain touches an archived row
#
# Every fixture here is a mktemp/scratch INSTALL_DIR — NEVER the live
# install. NO eviction is run against the live install by ANY of them.
# ══════════════════════════════════════════════════════════════════════════


# ---------- (a) an archived row EVIDENCES the release; Key 2 gates the evict --

def test_archive_evidence_evidences_a_release_whose_only_row_is_archived(tmp_path):
    """(a) Key 1 ON: the release whose ONLY lifecycle row lives in
    releases/journal-history/*.json is EVIDENCED (it is NOT held as
    `no-journal-evidence` any more) — but it is HELD under the distinct
    frozen token `superseded-by-promoted-<W>-archive-evidence` and is NEVER
    evicted, because the SECOND key is off."""
    install = _archive_fixture(tmp_path / "install")
    r = _sweep(install, env={"ENSEMBLE_RETENTION_ARCHIVE_EVIDENCE": "1"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert (install / "releases" / "vArch").exists(), (
        "an archive-evidenced release must NOT be evicted while Key 2 is OFF"
    )
    holds = _rows(install, "retention_pin_hold")
    assert holds, "the hold must be observable in the receipt"
    detail = holds[-1]["detail"]
    assert "superseded-by-promoted-vNew-archive-evidence" in detail, (
        f"the frozen archive-evidence hold token must be used; got {detail!r}"
    )
    assert _hold_reason(install, "vArch") == "superseded-by-promoted-vNew-archive-evidence", (
        f"the archived row EVIDENCES the release — it must not be held as "
        f"no-journal-evidence any more; got {_hold_reason(install, 'vArch')!r}"
    )
    evicts = _rows(install, "retention_evict")
    assert not any("vArch" in e["detail"] for e in evicts), (
        "no eviction of the archive-evidenced release while Key 2 is OFF"
    )


def test_archive_evidence_evicts_only_when_the_second_key_is_also_on(tmp_path):
    """(a) the counterpart: with BOTH keys on, the archive-evidenced release
    IS evicted — the second key is what releases the containment."""
    install = _archive_fixture(tmp_path / "install")
    r = _sweep(install, env={
        "ENSEMBLE_RETENTION_ARCHIVE_EVIDENCE": "1",
        "ENSEMBLE_RETENTION_EVICT_ARCHIVE_EVIDENCE": "1",
    })
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (install / "releases" / "vArch").exists(), (
        "with both keys on, the archive-evidenced release must be evictable"
    )
    evicts = _rows(install, "retention_evict")
    assert any("version=vArch" in e["detail"] for e in evicts), (
        f"the eviction must be journaled; got {evicts}"
    )


def test_the_second_key_alone_changes_nothing(tmp_path):
    """The two keys are INDEPENDENT: the evict key WITHOUT the read key is a
    no-op — the reader never consults the archives, so nothing can touch an
    archived row."""
    install = _archive_fixture(tmp_path / "install")
    r = _sweep(install, env={"ENSEMBLE_RETENTION_EVICT_ARCHIVE_EVIDENCE": "1"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert (install / "releases" / "vArch").exists(), (
        "the evict key alone must not evict anything"
    )
    holds = _rows(install, "retention_pin_hold")
    assert holds and "no-journal-evidence" in holds[-1]["detail"], (
        f"without the read key the reader is byte-identical to today; got {holds}"
    )


# ---------- (b) Key 1 OFF — the reader is byte-identical to today ----------

def test_archive_evidence_off_is_byte_identical_to_today(tmp_path):
    """(b) With Key 1 OFF the reader is BYTE-IDENTICAL to today: the archive's
    rows are NOT in the stream. Proven by comparing the whole observable
    journal (every event + detail) of two IDENTICAL fixtures — one carrying
    the archive directory, one without it — swept the same way."""
    with_archive = _archive_fixture(tmp_path / "with")
    _sweep(with_archive, env={})  # Key 1 OFF: the archive dir IS present

    without_archive = _archive_fixture(tmp_path / "without")
    # drop the archive dir: the fixture is otherwise identical
    arch = without_archive / "releases" / "journal-history"
    for p in arch.iterdir():
        p.unlink()
    arch.rmdir()
    _sweep(without_archive, env={})

    assert _details(with_archive) == _details(without_archive), (
        "with Key 1 OFF the reader must be byte-identical to a fixture with no "
        f"archive directory at all:\n{_details(with_archive)}\n!=\n{_details(without_archive)}"
    )
    # and the archived row is NOT seen: the release stays no-journal-evidence
    holds = _rows(with_archive, "retention_pin_hold")
    assert holds and "no-journal-evidence" in holds[-1]["detail"], (
        f"the archived row must not be consulted with Key 1 OFF; got {holds}"
    )
    assert _hold_reason(with_archive, "vArch") == "no-journal-evidence", (
        f"the archived row must not be consulted with Key 1 OFF; got "
        f"{_hold_reason(with_archive, 'vArch')!r}"
    )


# ---------- (c) journal-history is NOT a release ---------------------------

def test_journal_history_is_not_counted_and_is_not_an_eviction_candidate(tmp_path):
    """(c) `releases/journal-history` is the ROTATED-ARCHIVE directory, not a
    release: it is NOT counted in `total` (the keep-3 ceiling counts
    RELEASES only) and it is NOT an eviction candidate — today it IS one,
    and with the no-journal-evidence gate open the `rm -rf` would take the
    ARCHIVE DIRECTORY itself with it."""
    install = tmp_path / "install"
    install.mkdir()
    for name in ["vCur", "vPrev", "vNoJeOld", "vStaged"]:
        _make_release(install, name, staged_at="2026-03-01T00:00:00Z")
    _backdate(install / "releases" / "vNoJeOld", days=20)
    _seed_journal(
        install, current="vCur", previous="vPrev",
        rows=[("staged", "release vStaged staged at /x/releases/vStaged")],
    )
    arch = install / "releases" / "journal-history"
    arch.mkdir(parents=True, exist_ok=True)
    _write_archive_rows(install, "2026-02-01T00:00:00Z.000000.json", [])
    # the archive dir is the OLDEST thing under releases/ — pre-fix it would
    # have been the FIRST eviction candidate.
    _backdate(arch, days=30)

    # the no-journal-evidence gate is OPEN: pre-fix this evicted the archive
    # dir itself (it had no journal row, and it sorted as the oldest).
    r = _sweep(install, env={"ENSEMBLE_RETENTION_APPLY": "1"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert arch.is_dir(), (
        "the rotated-archive directory must NEVER be an eviction candidate"
    )
    evicts = _rows(install, "retention_evict")
    assert not any("journal-history" in e["detail"] for e in evicts), (
        f"the archive dir must not be evicted; got {evicts}"
    )
    holds = _rows(install, "retention_pin_hold")
    assert holds, "the hold must be observable in the receipt"
    detail = holds[-1]["detail"]
    assert "total=4" in detail, (
        f"total must count RELEASES only (4 release dirs, the archive dir "
        f"excluded); got {detail!r}"
    )


# ---------- (d) an unreadable archive is COUNTED LOUDLY -------------------

@pytest.mark.skipif(os.geteuid() == 0, reason="root bypasses file permissions")
def test_an_unreadable_archive_is_counted_loudly_and_the_sweep_continues(tmp_path):
    """(d) An UNREADABLE archive is counted LOUDLY — a `retention_refuse` ROW
    (a log line is not loud) — and the pass falls back to the LIVE WINDOW
    ONLY. The sweep does NOT abort: aborting on one bad file would stop
    retention pruning permanently."""
    install = _archive_fixture(tmp_path / "install")
    bad = _write_archive_rows(
        install, "2026-06-01T00:00:00Z.000000.json",
        [_row("2026-05-01T00:00:00Z", "staged", "release vOther staged at /x")],
    )
    os.chmod(bad, 0o000)
    r = _sweep(install, env={"ENSEMBLE_RETENTION_ARCHIVE_EVIDENCE": "1"})
    assert r.returncode == 0, r.stdout + r.stderr
    refuses = _rows(install, "retention_refuse")
    assert refuses, "the refusal must be JOURNALED (a row, not a log line)"
    detail = refuses[-1]["detail"]
    assert "retention-archive-unusable" in detail, (
        f"the refusal must name the archive reason; got {detail!r}"
    )
    assert "journal-archive-unreadable" in detail, (
        f"the refusal must name the unreadable archive; got {detail!r}"
    )
    # the fallback: the live window only — the archive-evidenced release is
    # held as no-journal-evidence again (over-retention is the safe side)
    holds = _rows(install, "retention_pin_hold")
    assert holds and "no-journal-evidence" in holds[-1]["detail"], (
        f"the fallback must be the live window only; got {holds}"
    )
    # and the sweep did NOT abort: it still evicted what it could
    assert (install / "releases" / "vArch").exists(), (
        "the fallback must HOLD, never evict, an unreadable-evidence release"
    )
    assert "REFUSED" in r.stderr + r.stdout, (
        f"the refusal must also be LOUD on stderr; got {r.stdout}\n{r.stderr}"
    )


# ---------- (e) a shape that is neither array nor object -------------------

def test_an_unknown_archive_shape_is_a_loud_refusal_never_an_empty_parse(tmp_path):
    """(e) The archive file is a JSON ARRAY of history rows (MEASURED). The
    `{"history": [...]}` object shape is the DEFENSIVE SECOND. ANY OTHER
    shape is a LOUD REFUSAL — never an empty parse (an empty parse would
    silently read "no evidence" where the archive holds evidence)."""
    install = _archive_fixture(tmp_path / "install")
    _write_archive(install, "2026-06-01T00:00:00Z.000000.json", '"a bare string"')
    r = _sweep(install, env={"ENSEMBLE_RETENTION_ARCHIVE_EVIDENCE": "1"})
    assert r.returncode == 0, r.stdout + r.stderr
    refuses = _rows(install, "retention_refuse")
    assert refuses, "an unknown shape must be REFUSED loudly"
    detail = refuses[-1]["detail"]
    assert "retention-archive-unusable" in detail, (
        f"the refusal must name the archive reason; got {detail!r}"
    )
    assert "journal-archive-unknown-shape" in detail, (
        f"the refusal must name the shape violation; got {detail!r}"
    )
    # NOT an empty parse: the reader did not read the archive as "no rows"
    # and did not invent evidence either — it fell back to the live window.
    holds = _rows(install, "retention_pin_hold")
    assert holds and "no-journal-evidence" in holds[-1]["detail"], (
        f"the fallback must be the live window only; got {holds}"
    )
    assert "archive-evidence" not in holds[-1]["detail"], (
        "a refused archive must not yield an archive-evidence verdict"
    )


def test_the_object_archive_shape_is_the_defensive_second(tmp_path):
    """The `{"history": [...]}` object shape is read too (the defensive
    second) — a journal-shaped archive document still carries its rows."""
    install = _archive_fixture(
        tmp_path / "install", shape="object",
        archive_name="2026-02-01T00:00:00Z.000000.json",
    )
    r = _sweep(install, env={"ENSEMBLE_RETENTION_ARCHIVE_EVIDENCE": "1"})
    assert r.returncode == 0, r.stdout + r.stderr
    holds = _rows(install, "retention_pin_hold")
    assert holds, "the hold must be observable in the receipt"
    assert "superseded-by-promoted-vNew-archive-evidence" in holds[-1]["detail"], (
        f"the object-shaped archive must be read; got {holds[-1]['detail']!r}"
    )


# ---------- (f) the CHRONOLOGICAL INVARIANT is ASSERTED -------------------

def test_the_combined_stream_is_chronological_archives_first(tmp_path):
    """(f) The combined stream must be CHRONOLOGICAL — the ARCHIVE rows come
    BEFORE the live rows (the lookups are INDEX-BASED: an older row trailing
    a newer one would read as "the last staged row" and open a false
    eviction). The invariant is ASSERTED by the reader, and this node pins
    the ORDER it produces."""
    install = _archive_fixture(
        tmp_path / "install",
        archive_rows=[
            _row("2026-01-01T00:00:00Z", "staged", "release vArch staged at /x"),
        ],
    )
    r = _sweep(install, env={"ENSEMBLE_RETENTION_ARCHIVE_EVIDENCE": "1"})
    assert r.returncode == 0, r.stdout + r.stderr
    refuses = _rows(install, "retention_refuse")
    assert not any("not-chronological" in f["detail"] for f in refuses), (
        f"a well-formed archive must NOT trip the chronology refusal; got {refuses}"
    )
    holds = _rows(install, "retention_pin_hold")
    assert holds and "superseded-by-promoted-vNew-archive-evidence" in holds[-1]["detail"], (
        f"the archived (older) row must be read as evidence; got {holds}"
    )
    # the ARCHIVE block is the PREFIX of the combined stream: the archived
    # staged row is OLDER than the live commit row.
    j = _read_journal(install)
    commits = [h for h in j["history"] if h.get("event") == "commit"]
    assert commits, "the fixture must carry the live commit row"
    archived = json.loads(
        (install / "releases" / "journal-history" / "2026-02-01T00:00:00Z.000000.json").read_text()
    )
    assert archived[0]["ts"] < commits[0]["ts"], (
        "the archived staged row must be OLDER than the live commit row"
    )


def test_a_non_chronological_archive_is_refused_loudly(tmp_path):
    """(f) the NEGATIVE half: an archive whose rows are OUT OF ORDER makes
    the combined stream non-chronological, and the reader REFUSES (the
    live-window-only fallback) instead of computing a supersede chain over
    an inverted stream."""
    install = _archive_fixture(
        tmp_path / "install",
        archive_rows=[
            _row("2026-05-01T00:00:00Z", "staged", "release vArch staged at /x"),
        ],
        archive_name="2026-02-01T00:00:00Z.000000.json",
    )
    # a LATER file whose row is OLDER: the combined stream descends
    _write_archive_rows(
        install, "2026-03-01T00:00:00Z.000000.json",
        [_row("2026-01-01T00:00:00Z", "commit", "promote vNew committed (reason=x)")],
    )
    r = _sweep(install, env={"ENSEMBLE_RETENTION_ARCHIVE_EVIDENCE": "1"})
    assert r.returncode == 0, r.stdout + r.stderr
    refuses = _rows(install, "retention_refuse")
    assert refuses, "a non-chronological stream must be REFUSED loudly"
    detail = refuses[-1]["detail"]
    assert "retention-archive-not-chronological" in detail, (
        f"the refusal must name the chronology violation; got {detail!r}"
    )
    # the fallback: the live window only — nothing is evicted on an inverted
    # stream.
    holds = _rows(install, "retention_pin_hold")
    assert holds and "no-journal-evidence" in holds[-1]["detail"], (
        f"the fallback must be the live window only; got {holds}"
    )
    assert (install / "releases" / "vArch").exists(), (
        "a non-chronological archive must never produce an eviction"
    )


# ---------- (g) the BOUNDS refuse loudly, they never truncate -------------

def test_the_archive_file_count_bound_refuses_loudly_rather_than_truncating(tmp_path):
    """(g) The bounds are EXPLICIT (20,000 files / 64 MiB). Exceeding one is
    a LOUD refusal + the live-window-only fallback — NEVER a silent
    truncation, which would re-introduce the very miss this reader cures (a
    release whose evidence sits in the un-read tail)."""
    install = _archive_fixture(tmp_path / "install")
    d = install / "releases" / "journal-history"
    d.mkdir(parents=True, exist_ok=True)
    # 20,001 files — one over the bound
    for i in range(20001):
        (d / f"2026-07-01T00:00:0{i % 10}.{i:06d}.json").write_text("[]")
    r = _sweep(install, env={"ENSEMBLE_RETENTION_ARCHIVE_EVIDENCE": "1"})
    assert r.returncode == 0, r.stdout + r.stderr
    refuses = _rows(install, "retention_refuse")
    assert refuses, "an over-bound archive set must be REFUSED loudly"
    detail = refuses[-1]["detail"]
    assert "retention-archive-unusable" in detail, (
        f"the refusal must name the archive reason; got {detail!r}"
    )
    assert "journal-archive-too-many-files" in detail, (
        f"the refusal must name the bound; got {detail!r}"
    )
    holds = _rows(install, "retention_pin_hold")
    assert holds and "no-journal-evidence" in holds[-1]["detail"], (
        f"the fallback must be the live window only; got {holds}"
    )
    assert (install / "releases" / "vArch").exists(), (
        "an over-bound archive set must never produce an eviction"
    )


def test_the_archive_byte_bound_refuses_loudly_rather_than_truncating(tmp_path):
    """(g) the byte half of the same bound: an archive set over 64 MiB is
    refused loudly, never silently truncated."""
    install = _archive_fixture(tmp_path / "install")
    big = install / "releases" / "journal-history" / "2026-07-01T00:00:00Z.000000.json"
    # 64 MiB + 1 of real (non-NUL) bytes
    with big.open("wb") as fh:
        chunk = b"x" * (1024 * 1024)
        for _ in range(64):
            fh.write(chunk)
        fh.write(b"y")
    r = _sweep(install, env={"ENSEMBLE_RETENTION_ARCHIVE_EVIDENCE": "1"})
    assert r.returncode == 0, r.stdout + r.stderr
    refuses = _rows(install, "retention_refuse")
    assert refuses, "an over-bound archive must be REFUSED loudly"
    detail = refuses[-1]["detail"]
    assert "journal-archive-too-many-bytes" in detail, (
        f"the refusal must name the byte bound; got {detail!r}"
    )
    assert (install / "releases" / "vArch").exists(), (
        "an over-bound archive must never produce an eviction"
    )
