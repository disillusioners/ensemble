"""Stage headroom gate — MECHANISM tests (2026-12-15 incident lane, item 2).

On 2026-12-15 a release was staged with ~11.0 GiB free and nothing could
refuse it: the 12 GiB stage headroom rule existed only as PROCEDURE (a
ceremony-argv note), never as code. stage.sh now calls
``_stage_disk_headroom_gate`` (lib.sh) at its ENTRY — before the freshness
guard, the build/frontend work, the lock, and any mkdir/journal write — so
a refusal has ZERO stage side effects.

Contract under test:
  * REFUSE (exit 78 at the stage level; rc 1 from the gate) when the fs that
    will hold the staged release has less than the minimum avail — the
    measured avail AND the threshold (bytes + GiB) are PRINTED on the
    refusal;
  * PASS prints the same two numbers;
  * ENSEMBLE_STAGE_ALLOW_LOW_DISK=1 (explicit) bypasses the refusal LOUDLY,
    naming the override;
  * TEST-ONLY override ENSEMBLE_STAGE_MIN_AVAIL_BYTES sets the threshold;
    unset / empty / non-numeric / < 1 ⇒ the default (12884901888), never a
    silent zero-gate;
  * the `staged` journal row carries the measured avail as the ADDITIVE
    field ``root_avail_bytes`` (core {ts,event,detail} untouched — the
    retention sweep's event-token + detail-prefix grep keeps matching);
  * the gate sits at the stage ENTRY (static placement pin).

Hermeticity: every fixture lives under pytest's tmp_path (a fresh mktemp
dir per test); the LIVE install dir is never touched; df is STUBBED via a
PATH shim for the deterministic arms (the 2026-10-12 lesson: never resolve
live-shaped paths); no daemon is started and no database is contacted.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
UPGRADE_DIR = REPO_ROOT / "scripts" / "upgrade"
LIB = UPGRADE_DIR / "lib.sh"
STAGE = UPGRADE_DIR / "stage.sh"
VENV_PYTHON = Path("/home/nea/ensemble-src/.venv/bin/python")

DEFAULT_MIN_AVAIL = 12884901888  # 12 GiB


# ── helpers ──────────────────────────────────────────────────────────────────


def _assert_not_live(p: Path) -> Path:
    """2026-10-12 escape guard, second half (round 2): refuse any path that
    looks live-shaped — contains `agents-ensemble` or IS the runner's real
    HOME. Every path a test hands to a stage/fixture surface goes through
    this; a fixture that escapes the mktemp root must FAIL LOUDLY, never
    reach the live install."""
    s = str(p)
    if "agents-ensemble" in s:
        raise AssertionError(f"refusing live-shaped fixture path: {s}")
    if p == Path.home():
        raise AssertionError(f"refusing the runner's HOME as a fixture path: {s}")
    return p


def _write_df_stub(bin_dir: Path, avail: str, *, fail: bool = False,
                   bsd_wrapped: bool = False) -> None:
    """PATH shim `df` speaking BOTH shapes the gate's uname dispatch can ask
    for: GNU `df -B1 --output=avail,target` and BSD POSIX `df -kP` (column 4
    = avail in 1K blocks, mount last). The BSD arm's ×1024 round-trip is
    exact when the caller passes a whole number of 1K blocks (the BSD-arm
    tests use a 10 GiB multiple).

    ARM IDENTITY (round 4, R2): the two arms carry DISTINCT mounts — the
    BSD rows mount on `/`, the GNU row mounts on `gnu-shim` — so the gate's
    printed `on fs '<mount>'` names WHICH arm parsed the row. The BSD
    round-trip alone cannot (both arms recover the same byte value).

    -P is matched as a flag SET (any dash-argument carrying `P` — `-kP`
    today, `-k -P` tomorrow), never as the exact glued token.

    bsd_wrapped=True emulates the POSIX LONG-NAME wrap a `df -k` WITHOUT -P
    produces: the filesystem name spills onto its own line, so the data row
    is NR==3 and a naive NR==2 read sees the name-only line ($4 empty). The
    wrap is emitted ONLY for bare `-k` (that is exactly when real df
    wraps); `-kP` is POSIX format and NEVER wraps, so the shipped -P form
    stays single-line and sees the true avail. A gate that omits -P
    therefore fabricates `avail=0` here."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    df = bin_dir / "df"
    body = "#!/bin/bash\n"
    if fail:
        body += "exit 1\n"
    else:
        blocks = str(int(avail) // 1024)
        body += "posix=0\ngnu=0\n"
        body += 'for a in "$@"; do\n'
        body += '    case "$a" in\n'
        body += '        -*P*) posix=1 ;;\n'
        body += '        *--output=*|-B*) gnu=1 ;;\n'
        body += '    esac\n'
        body += 'done\n'
        body += 'if [ "$posix" = "1" ]; then\n'
        body += "    printf 'Filesystem 1024-blocks Used Available Capacity Mounted on\\n'\n"
        body += (
            '    printf "/dev/disk1 %s %s %s 80%% /\\n" ' + blocks + ' "123" "' + blocks + '"\n'
        )
        body += 'elif [ "$gnu" = "1" ]; then\n'
        body += "    printf 'Avail\\tMounted on\\n'\n"
        body += "    printf '%s\\tgnu-shim\\n' '" + str(avail) + "'\n"
        body += 'else\n'
        body += "    printf 'Filesystem 1024-blocks Used Available Capacity Mounted on\\n'\n"
        if bsd_wrapped:
            # bare -k ONLY (the gate ships -kP): emulate the long-name wrap
            body += (
                "    printf '/dev/disk1s2-with-a-very-long-filesystem-name\\n'\n"
                '    printf " %s %s %s 80%% /\\n" ' + blocks + ' "123" "' + blocks + '"\n'
            )
        else:
            body += (
                '    printf "/dev/disk1 %s %s %s 80%% /\\n" ' + blocks + ' "123" "' + blocks + '"\n'
            )
        body += 'fi\n'
    df.write_text(body, encoding="utf-8")
    df.chmod(0o755)


def _write_uname_stub(bin_dir: Path, kernel: str) -> None:
    """PATH shim `uname -s` printing a canned kernel name — feeds the gate's
    Darwin/*BSD dispatch arm through the same harness as the df stub."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    u = bin_dir / "uname"
    u.write_text("#!/bin/bash\nprintf '%s\\n' '" + kernel + "'\n", encoding="utf-8")
    u.chmod(0o755)


def _run_gate(tmp_path: Path, *args: str, env_extra: dict[str, str] | None = None,
              df_stub: tuple[str, bool] | None = None,
              uname_kernel: str | None = None,
              bsd_wrapped: bool = False) -> subprocess.CompletedProcess:
    """Source lib.sh in a clean bash shell and call the gate function."""
    _assert_not_live(tmp_path)
    probe_dir = _assert_not_live(tmp_path / "probe-target")
    probe_dir.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "REPO_ROOT": str(REPO_ROOT),
        "LOG_TAG": "upgrade-stage",
        "UP_TARGET": "demo",
        "SPLICE_PYTHON": str(VENV_PYTHON),
    }
    # unset arms must NOT inherit an ambient knob (round 2): scrub both
    # knobs first; env_extra re-arms them explicitly where a test wants them
    env.pop("ENSEMBLE_STAGE_MIN_AVAIL_BYTES", None)
    env.pop("ENSEMBLE_STAGE_ALLOW_LOW_DISK", None)
    if df_stub is not None or uname_kernel is not None:
        stub_bin = tmp_path / "df-stub-bin"
        if df_stub is not None:
            avail, fail = df_stub
            _write_df_stub(stub_bin, avail, fail=fail, bsd_wrapped=bsd_wrapped)
        if uname_kernel is not None:
            _write_uname_stub(stub_bin, uname_kernel)
        env["PATH"] = f"{stub_bin}:{env['PATH']}"
    if env_extra:
        env.update(env_extra)
    script = "source {lib}\n_stage_disk_headroom_gate {target}\n".format(
        lib=LIB, target=probe_dir
    )
    script += 'rc=$?\n'
    script += 'echo "STAGE_ROOT_AVAIL_BYTES=${STAGE_ROOT_AVAIL_BYTES-<unset>}"\n'
    script += 'echo "STAGE_HEADROOM_BYPASSED=${STAGE_HEADROOM_BYPASSED-<unset>}"\n'
    # propagate the gate's rc as the script's exit code (the trailing echo
    # would otherwise own it)
    script += 'exit "$rc"\n'
    return subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True,
        env=env, check=False, timeout=60,
    )


def _run_resolver(tmp_path: Path, raw: str | None) -> str:
    """Call _stage_disk_min_avail_bytes with ENSEMBLE_STAGE_MIN_AVAIL_BYTES=<raw>."""
    env = {
        **os.environ,
        "REPO_ROOT": str(REPO_ROOT),
    }
    # unset arm must NOT inherit an ambient knob (round 2, item 11)
    env.pop("ENSEMBLE_STAGE_MIN_AVAIL_BYTES", None)
    env.pop("ENSEMBLE_STAGE_ALLOW_LOW_DISK", None)
    if raw is not None:
        env["ENSEMBLE_STAGE_MIN_AVAIL_BYTES"] = raw
    return subprocess.run(
        ["bash", "-c",
         f"source {LIB}\n_stage_disk_min_avail_bytes\n"],
        capture_output=True, text=True, env=env, check=False, timeout=60,
    ).stdout.strip()


# ── threshold resolver (criterion 4) ─────────────────────────────────────────


@pytest.mark.parametrize(
    "raw,expected",
    [
        (None, str(DEFAULT_MIN_AVAIL)),          # unset ⇒ default
        ("", str(DEFAULT_MIN_AVAIL)),            # empty ⇒ default
        ("abc", str(DEFAULT_MIN_AVAIL)),         # non-numeric ⇒ default
        ("-5", str(DEFAULT_MIN_AVAIL)),          # negative ⇒ default
        ("0", str(DEFAULT_MIN_AVAIL)),           # zero ⇒ default (no zero-gate)
        ("12giB", str(DEFAULT_MIN_AVAIL)),       # junk ⇒ default
        ("99999999999999999999", str(DEFAULT_MIN_AVAIL)),  # 20 digits ⇒ default
        ("1", "1"),                              # valid floor
        ("1073741824", "1073741824"),            # valid 1 GiB
        (str(DEFAULT_MIN_AVAIL), str(DEFAULT_MIN_AVAIL)),  # the default value
    ],
)
def test_min_avail_bytes_resolver_invalid_never_zero_gates(raw, expected):
    assert _run_resolver(Path(os.environ.get("TMPDIR", "/tmp")), raw) == expected


# ── gate function-level (stubbed df — deterministic) ────────────────────────


def test_gate_refuses_below_threshold_and_prints_both_numbers(tmp_path):
    r = _run_gate(tmp_path, df_stub=("10000000000", False))
    assert r.returncode == 1, r.stdout + r.stderr
    combined = r.stdout + r.stderr
    assert "REFUSED" in combined
    # measured avail AND threshold, bytes AND GiB, on the refusal path
    assert "avail=10000000000 B" in combined
    assert "9.31 GiB" in combined  # 10000000000 / 1073741824 = 9.31
    assert f"min={DEFAULT_MIN_AVAIL} B" in combined
    assert "12.00 GiB" in combined
    # the refusal exports NOTHING (the journal field is omitted downstream)
    # round 3 (O2): the gate clears the avail to EMPTY (not unset) at start
    assert "STAGE_ROOT_AVAIL_BYTES=\n" in r.stdout


def test_gate_refuses_with_real_df_when_threshold_is_20tb(tmp_path):
    """No stub: the REAL df measurement is refused by a 20 TB threshold —
    deterministic on any host (no plausible fs has 20 TB free)."""
    r = _run_gate(
        tmp_path,
        env_extra={"ENSEMBLE_STAGE_MIN_AVAIL_BYTES": "20000000000000"},
    )
    assert r.returncode == 1, r.stdout + r.stderr
    combined = r.stdout + r.stderr
    assert "REFUSED" in combined
    assert "min=20000000000000 B" in combined
    assert "avail=" in combined  # the REAL measured avail is printed


def test_gate_passes_above_threshold_and_prints_both_numbers(tmp_path):
    r = _run_gate(tmp_path, df_stub=("20000000000", False))
    assert r.returncode == 0, r.stdout + r.stderr
    combined = r.stdout + r.stderr
    assert "PASS" in combined
    assert "avail=20000000000 B" in combined
    assert "18.63 GiB" in combined
    assert f"min={DEFAULT_MIN_AVAIL} B" in combined
    assert "12.00 GiB" in combined
    assert "STAGE_ROOT_AVAIL_BYTES=20000000000" in r.stdout


def test_gate_passes_with_test_only_threshold_below_real_avail(tmp_path):
    r = _run_gate(
        tmp_path,
        df_stub=("10000000000", False),
        env_extra={"ENSEMBLE_STAGE_MIN_AVAIL_BYTES": "1"},
    )
    assert r.returncode == 0, r.stdout + r.stderr
    combined = r.stdout + r.stderr
    assert "PASS" in combined
    assert "min=1 B" in combined
    assert "STAGE_ROOT_AVAIL_BYTES=10000000000" in r.stdout


def test_gate_passes_with_explicit_low_disk_override_and_loud_note(tmp_path):
    r = _run_gate(
        tmp_path,
        df_stub=("10000000000", False),
        env_extra={
            "ENSEMBLE_STAGE_MIN_AVAIL_BYTES": str(DEFAULT_MIN_AVAIL),
            "ENSEMBLE_STAGE_ALLOW_LOW_DISK": "1",
        },
    )
    assert r.returncode == 0, r.stdout + r.stderr
    combined = r.stdout + r.stderr
    assert "stage disk headroom: BYPASSED" in combined
    # the loud note names the override VERBATIM
    assert "ENSEMBLE_STAGE_ALLOW_LOW_DISK=1" in combined
    assert "avail=10000000000 B" in combined
    assert f"min={DEFAULT_MIN_AVAIL} B" in combined
    assert "STAGE_ROOT_AVAIL_BYTES=10000000000" in r.stdout
    # round 2 (item 5): the bypass flag is ASSIGNED (STAGE_HEADROOM_BYPASSED=1)
    # so the staged row journals it (stage.sh merges headroom_bypassed:true)
    assert "STAGE_HEADROOM_BYPASSED=1" in r.stdout


@pytest.mark.parametrize("bad", ["true", "0", "yes", "01", " 1", "1 "])
def test_bypass_only_fires_on_exact_1(tmp_path, bad):
    """NEGATIVE arm (round 2, item 2): ENSEMBLE_STAGE_ALLOW_LOW_DISK=true|0|yes
    must NOT bypass — a mutation loosening the gate's `= "1"` check trips this."""
    r = _run_gate(
        tmp_path,
        df_stub=("10000000000", False),
        env_extra={"ENSEMBLE_STAGE_ALLOW_LOW_DISK": bad},
    )
    assert r.returncode == 1, r.stdout + r.stderr
    combined = r.stdout + r.stderr
    assert "REFUSED" in combined
    assert "stage disk headroom: BYPASSED" not in combined
    # round 3 (O2): the gate clears the avail to EMPTY (not unset) at start
    assert "STAGE_ROOT_AVAIL_BYTES=\n" in r.stdout
    # the gate clears the flag to EMPTY (not unset) at function start
    assert "STAGE_HEADROOM_BYPASSED=\n" in r.stdout


# ── BSD arm (round 2, item 1): uname-dispatched portable `df -kP` ───────────

BSD_AVAIL = 10737418240  # 10 GiB — a whole number of 1K blocks


def test_bsd_df_arm_passes_above_threshold(tmp_path):
    """Darwin + BSD-shaped `df -kP`: column 4 (1K blocks) × 1024 recovers the
    byte avail EXACTLY (the stub avail is a whole number of blocks)."""
    r = _run_gate(
        tmp_path,
        df_stub=(str(BSD_AVAIL), False),
        uname_kernel="Darwin",
        env_extra={"ENSEMBLE_STAGE_MIN_AVAIL_BYTES": "1"},
    )
    assert r.returncode == 0, r.stdout + r.stderr
    combined = r.stdout + r.stderr
    assert "PASS" in combined
    assert f"avail={BSD_AVAIL} B" in combined
    assert "min=1 B" in combined
    # arm identity (round 4, R2): the BSD row mounts on '/'
    assert "on fs '/'" in combined


def test_bsd_df_arm_refuses_below_default_threshold(tmp_path):
    """Darwin + BSD-shaped df, no override: 10 GiB < 12 GiB default ⇒ refuse —
    a BSD host is MEASURED, never blanket-refused by a GNU-only df call."""
    r = _run_gate(
        tmp_path,
        df_stub=(str(BSD_AVAIL), False),
        uname_kernel="Darwin",
    )
    assert r.returncode == 1, r.stdout + r.stderr
    combined = r.stdout + r.stderr
    assert "REFUSED" in combined
    assert f"avail={BSD_AVAIL} B" in combined
    assert f"min={DEFAULT_MIN_AVAIL} B" in combined
    assert "on fs '/'" in combined


def test_freebsd_df_arm_refuses_below_default_threshold(tmp_path):
    """Round 4 (R2): the avail print ALONE cannot distinguish the arms — both
    recover the same byte value (the BSD ×1024 round-trips the stub's blocks
    to exactly the GNU arm's byte row). The MOUNT does: the GNU arm's shim
    prints mount `gnu-shim`, the BSD arm prints `/`. A dispatch typo dropping
    `*BSD*` sends FreeBSD through the GNU arm → the refusal says
    `on fs 'gnu-shim'` → the `on fs '/'` assert FAILS."""
    r = _run_gate(
        tmp_path,
        df_stub=(str(BSD_AVAIL), False),
        uname_kernel="FreeBSD",
    )
    assert r.returncode == 1, r.stdout + r.stderr
    combined = r.stdout + r.stderr
    assert "REFUSED" in combined
    assert f"avail={BSD_AVAIL} B" in combined
    assert f"min={DEFAULT_MIN_AVAIL} B" in combined
    assert "on fs '/'" in combined
    assert "gnu-shim" not in combined


def test_bsd_df_arm_fail_closed_when_df_fails(tmp_path):
    """Round 3 (R3): a FAILING df under the BSD arm must refuse cleanly
    (fail-closed) and export NOTHING — a fail-open mutant of the BSD
    empty-row branch would otherwise survive, since the existing
    fail-closed pin runs under real Linux (GNU arm only)."""
    r = _run_gate(
        tmp_path,
        df_stub=("", True),
        uname_kernel="Darwin",
    )
    assert r.returncode == 1, r.stdout + r.stderr
    combined = r.stdout + r.stderr
    assert "REFUSED" in combined
    assert "could NOT be measured" in combined
    # round 3 (O2): the gate clears the avail to EMPTY (not unset) at start
    assert "STAGE_ROOT_AVAIL_BYTES=\n" in r.stdout
    # the gate clears the bypass flag to EMPTY (not unset) at function start
    assert "STAGE_HEADROOM_BYPASSED=\n" in r.stdout


def test_bsd_df_arm_measurement_failure_bypass_mirror(tmp_path):
    """Round 4: the GNU measurement-failure bypass has a Darwin mirror —
    df fails + ENSEMBLE_STAGE_ALLOW_LOW_DISK=1 ⇒ rc 0, the loud BYPASSED
    note, flag assigned 1, and NO measured avail (nothing was measured)."""
    r = _run_gate(
        tmp_path,
        df_stub=("", True),
        uname_kernel="Darwin",
        env_extra={"ENSEMBLE_STAGE_ALLOW_LOW_DISK": "1"},
    )
    assert r.returncode == 0, r.stdout + r.stderr
    combined = r.stdout + r.stderr
    assert "stage disk headroom: BYPASSED" in combined
    assert "measurement UNAVAILABLE" in combined
    assert "ENSEMBLE_STAGE_ALLOW_LOW_DISK=1" in combined
    assert "STAGE_HEADROOM_BYPASSED=1" in r.stdout
    assert "STAGE_ROOT_AVAIL_BYTES=\n" in r.stdout


def test_ambient_avail_is_cleared_at_gate_start(tmp_path):
    """Round 4: an AMBIENT STAGE_ROOT_AVAIL_BYTES export must be cleared at
    gate start (lib.sh reset) — a conditional-clear mutant would stamp the
    ambient 999 onto a df-failure bypass row (where stage.sh's append omits
    the key only when the var is EMPTY)."""
    r = _run_gate(
        tmp_path,
        df_stub=("", True),
        env_extra={
            "ENSEMBLE_STAGE_ALLOW_LOW_DISK": "1",
            "STAGE_ROOT_AVAIL_BYTES": "999",
        },
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "stage disk headroom: BYPASSED" in r.stdout + r.stderr
    assert "STAGE_ROOT_AVAIL_BYTES=999" not in r.stdout
    assert "STAGE_ROOT_AVAIL_BYTES=\n" in r.stdout


def test_bsd_df_arm_posix_format_survives_wrapped_rows(tmp_path):
    """Round 3 (R1/O1): a POSIX long-name WRAP (the row a `df -k` WITHOUT -P
    produces) must not fabricate avail=0. With -P the stub stays single-line
    and the true avail is recovered; a gate regression to bare -k reads the
    name-only NR==2 row → $4 empty → the fabricated `avail=0 B` refusal
    trips the avail assert below."""
    r = _run_gate(
        tmp_path,
        df_stub=(str(BSD_AVAIL), False),
        uname_kernel="Darwin",
        bsd_wrapped=True,
        env_extra={"ENSEMBLE_STAGE_MIN_AVAIL_BYTES": "1"},
    )
    assert r.returncode == 0, r.stdout + r.stderr
    combined = r.stdout + r.stderr
    assert "PASS" in combined
    assert f"avail={BSD_AVAIL} B" in combined
    assert "avail=0 B" not in combined
    assert "on fs '/'" in combined


def test_linux_kernel_keeps_the_gnu_df_arm(tmp_path):
    """Sanity + arm identity (round 4, R2): with a Linux uname the gate
    speaks GNU df — the shim's GNU row mounts on `gnu-shim`, so a mutant
    that sends Linux through the BSD arm (or drops the GNU branch) fails
    the `on fs 'gnu-shim'` pin."""
    r = _run_gate(
        tmp_path,
        df_stub=("20000000000", False),
        uname_kernel="Linux",
    )
    assert r.returncode == 0, r.stdout + r.stderr
    combined = r.stdout + r.stderr
    assert "PASS" in combined
    assert "avail=20000000000 B" in combined
    assert "on fs 'gnu-shim'" in combined
    assert "on fs '/'" not in combined


def test_gate_refuses_fail_closed_when_df_measurement_fails(tmp_path):
    r = _run_gate(tmp_path, df_stub=("", True))
    assert r.returncode == 1, r.stdout + r.stderr
    combined = r.stdout + r.stderr
    assert "REFUSED" in combined
    assert "could NOT be measured" in combined
    # round 3 (O2): the gate clears the avail to EMPTY (not unset) at start
    assert "STAGE_ROOT_AVAIL_BYTES=\n" in r.stdout


def test_gate_measurement_failure_bypass_is_loud_and_explicit(tmp_path):
    r = _run_gate(
        tmp_path,
        df_stub=("", True),
        env_extra={"ENSEMBLE_STAGE_ALLOW_LOW_DISK": "1"},
    )
    assert r.returncode == 0, r.stdout + r.stderr
    combined = r.stdout + r.stderr
    assert "stage disk headroom: BYPASSED" in combined
    assert "measurement UNAVAILABLE" in combined
    assert "ENSEMBLE_STAGE_ALLOW_LOW_DISK=1" in combined
    # nothing was measured → the journal field stays unset
    # round 3 (O2): the gate clears the avail to EMPTY (not unset) at start
    assert "STAGE_ROOT_AVAIL_BYTES=\n" in r.stdout


# ── the `staged` journal row carries the ADDITIVE field (criterion 3) ───────


def _journal_shell(tmp_path: Path, body: str) -> subprocess.CompletedProcess:
    install = _assert_not_live(tmp_path / "sbx")
    install.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "REPO_ROOT": str(REPO_ROOT),
        "LOG_TAG": "upgrade-stage",
        "UP_TARGET": "sandbox",
        "INSTALL_DIR": str(install),
        "SPLICE_PYTHON": str(VENV_PYTHON),
    }
    return subprocess.run(
        ["bash", "-c", f"source {LIB}\njournal_init\n{body}\n"],
        capture_output=True, text=True, env=env, check=False, timeout=120,
    )


_STAGED_DETAIL = (
    "release vT staged at {install}/releases/vT "
    "(rollback_safe=true source=explicit=true) — awaiting ceremony "
    "(promote.sh owns current)"
)


def test_staged_row_carries_root_avail_bytes_additively(tmp_path):
    install = tmp_path / "sbx"
    body = (
        'journal_history_append staged "{detail}" '
        '\'{{"root_avail_bytes":10863980544}}\'\n'.format(
            detail=_STAGED_DETAIL.format(install=install)
        )
    )
    r = _journal_shell(tmp_path, body)
    assert r.returncode == 0, r.stdout + r.stderr
    journal = json.loads((install / "releases" / "state.json").read_text())
    entry = journal["history"][-1]
    assert entry["event"] == "staged"
    assert entry["detail"].startswith("release vT staged at ")
    assert entry["root_avail_bytes"] == 10863980544
    # core fields intact, additive key rides LAST (byte-shape contract)
    assert list(entry.keys()) == ["ts", "event", "detail", "root_avail_bytes"]


def test_two_arg_append_stays_field_free(tmp_path):
    install = tmp_path / "sbx"
    body = (
        'journal_history_append staged "{detail}"\n'.format(
            detail=_STAGED_DETAIL.format(install=install)
        )
    )
    r = _journal_shell(tmp_path, body)
    assert r.returncode == 0, r.stdout + r.stderr
    journal = json.loads((install / "releases" / "state.json").read_text())
    entry = journal["history"][-1]
    assert list(entry.keys()) == ["ts", "event", "detail"]
    assert "root_avail_bytes" not in entry


def test_retention_sweep_grep_still_matches_the_staged_row(tmp_path):
    """The retention sweep greps the row by EVENT TOKEN `staged` + a DETAIL
    beginning `release <V> staged at ` — the additive field must not break
    that match (FORMAT IS FROZEN contract, lib.sh retention_evict)."""
    install = tmp_path / "sbx"
    detail = _STAGED_DETAIL.format(install=install)
    body = (
        'journal_history_append staged "{detail}" '
        '\'{{"root_avail_bytes":10863980544}}\'\n'.format(detail=detail)
    )
    r = _journal_shell(tmp_path, body)
    assert r.returncode == 0, r.stdout + r.stderr
    grep = (
        'grep -nE "\\"event\\":[[:space:]]*\\"staged\\".*'
        '\\"detail\\":[[:space:]]*\\"release vT staged at " '
        '"{install}/releases/state.json" >/dev/null && echo MATCH'.format(
            install=install
        )
    )
    g = subprocess.run(
        ["bash", "-c", grep], capture_output=True, text=True,
        check=False, timeout=30,
    )
    assert "MATCH" in g.stdout, g.stdout + g.stderr


def test_staged_row_bypass_shape_is_additive(tmp_path):
    """Round 2 (item 5): the BYPASS shape — root_avail_bytes + the additive
    headroom_bypassed:true — rides the row exactly as stage.sh assembles it;
    core fields stay intact and the key order keeps the additive key last."""
    install = tmp_path / "sbx"
    detail = _STAGED_DETAIL.format(install=install)
    body = (
        'journal_history_append staged "{d}" '
        '\'{{"root_avail_bytes":10071240704,"headroom_bypassed":true}}\'\n'.format(
            d=detail
        )
    )
    r = _journal_shell(tmp_path, body)
    assert r.returncode == 0, r.stdout + r.stderr
    journal = json.loads((install / "releases" / "state.json").read_text())
    entry = journal["history"][-1]
    assert entry["event"] == "staged"
    assert entry["detail"].startswith("release vT staged at ")
    assert entry["root_avail_bytes"] == 10071240704
    assert entry["headroom_bypassed"] is True


def test_bypass_only_row_shape_without_measurement(tmp_path):
    """Measurement-unavailable bypass: only headroom_bypassed:true rides the
    row (root_avail_bytes omitted — nothing was measured)."""
    install = tmp_path / "sbx"
    detail = _STAGED_DETAIL.format(install=install)
    body = (
        'journal_history_append staged "{d}" '
        '\'{{"headroom_bypassed":true}}\'\n'.format(d=detail)
    )
    r = _journal_shell(tmp_path, body)
    assert r.returncode == 0, r.stdout + r.stderr
    entry = json.loads((install / "releases" / "state.json").read_text())["history"][-1]
    assert entry["headroom_bypassed"] is True
    assert "root_avail_bytes" not in entry


@pytest.mark.parametrize("reserved", ["tag", "version", "release"])
def test_extra_fields_refuse_reserved_version_evidence_keys(tmp_path, reserved):
    """Round 2 (item 6): tag/version/release are the retirement census's
    VERSION EVIDENCE (worktree_retire.py reads them as the version blob) —
    the additive door must refuse them with the same loud argv refusal."""
    install = tmp_path / "sbx"
    detail = _STAGED_DETAIL.format(install=install)
    extra_json = json.dumps({reserved: "v9.9.9"})
    body = "journal_history_append staged \"" + detail + "\" '" + extra_json + "'\n"
    r = _journal_shell(tmp_path, body)
    assert r.returncode != 0, f"reserved key '{reserved}' was accepted"
    combined = r.stdout + r.stderr
    assert "reserved" in combined, combined
    journal = json.loads((install / "releases" / "state.json").read_text())
    for entry in journal["history"]:
        assert list(entry.keys()) == ["ts", "event", "detail"], entry
        assert reserved not in entry


def test_extra_fields_refusals_core_field_and_non_object(tmp_path):
    install = tmp_path / "sbx"
    detail = _STAGED_DETAIL.format(install=install)
    cases = [
        # not JSON at all
        'journal_history_append staged "{d}" \'not-json\'',
        # a JSON array, not an object
        'journal_history_append staged "{d}" \'[1,2]\'',
        # overriding a core field is refused (additive contract)
        'journal_history_append staged "{d}" \'{{"detail":"rewritten"}}\'',
        'journal_history_append staged "{d}" \'{{"event":"promoted"}}\'',
        # 4 argv is a usage refusal
        'journal_history_append staged "{d}" \'{{}}\' \'extra\'',
    ]
    for i, case in enumerate(cases):
        body = case.format(d=detail)
        r = _journal_shell(tmp_path, body)
        assert r.returncode != 0, f"case {i} unexpectedly succeeded: {case}"
        journal = json.loads((install / "releases" / "state.json").read_text())
        for entry in journal["history"]:
            assert list(entry.keys()) == ["ts", "event", "detail"], (
                f"case {i} wrote a mutated entry: {entry}"
            )


# ── entry-level refusal: a REAL stage.sh dry invocation, zero side effects ──


def _scratch_repo(tmp_path: Path) -> Path:
    """Scratch checkout with the stage scripts copied in (REPO_ROOT = it)."""
    repo = _assert_not_live(tmp_path / "repo")
    (repo / "scripts" / "upgrade").mkdir(parents=True)
    for name in ("stage.sh", "lib.sh", "executor_family.sh"):
        shutil.copy2(UPGRADE_DIR / name, repo / "scripts" / "upgrade" / name)
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": str(repo / ".gitconfig"),
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "HOME": str(repo),
        "GOMODCACHE": "/home/nea/go/pkg/mod",
        "GOCACHE": "/home/nea/.cache/go-build",
    }

    def git(*args):
        proc = subprocess.run(
            ["git", *args], cwd=str(repo), capture_output=True, text=True,
            env=env, check=False,
        )
        assert proc.returncode == 0, proc.stderr

    git("init", "-q", "-b", "latest")
    (repo / ".gitignore").write_text("dist/\n", encoding="utf-8")
    git("add", ".gitignore")
    git("config", "user.email", "t@t.com")
    git("config", "user.name", "t")
    git("commit", "-q", "-m", "init")
    git("tag", "v0.0.1")
    return repo


def _tree_snapshot(root: Path) -> set[str]:
    snap = set()
    for p in root.rglob("*"):
        snap.add(str(p.relative_to(root)))
    return snap


def test_entry_level_refusal_via_full_stage_dry_run(tmp_path):
    """A REAL `stage.sh sandbox` invocation with a 20 TB test-only threshold
    refuses at the ENTRY gate: exit 78, the refusal names the measured avail
    AND the threshold, and the install dir is left BYTE-UNCHANGED (no
    releases/ dir, no journal, no .env marker — zero side effects)."""
    repo = _scratch_repo(tmp_path)
    install = _assert_not_live(tmp_path / "install")
    install.mkdir()
    before = _tree_snapshot(install)
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": str(repo / ".gitconfig"),
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "HOME": str(repo),
        "GOMODCACHE": "/home/nea/go/pkg/mod",
        "GOCACHE": "/home/nea/.cache/go-build",
        "ENSEMBLE_FENCED_TEST_CONTEXT": "1",
        "VERSION": "v0.0.1",
        "TARGET": "sandbox",
        "INSTALL_DIR": str(install),
        "PORT": "4999",
        "ENSEMBLE_STAGE_MIN_AVAIL_BYTES": "20000000000000",
    }
    r = subprocess.run(
        ["bash", str(repo / "scripts" / "upgrade" / "stage.sh"), "sandbox",
         "--skip-build"],
        cwd=str(repo), capture_output=True, text=True, env=env,
        check=False, timeout=120,
    )
    combined = r.stdout + r.stderr
    assert r.returncode == 78, combined
    assert "stage disk headroom: REFUSED" in combined
    assert "min=20000000000000 B" in combined
    assert "avail=" in combined  # the REAL measured avail is printed
    assert "GiB" in combined
    after = _tree_snapshot(install)
    assert after == before, (
        f"the refusal had side effects: {sorted(after - before)}"
    )


def test_static_placement_pin_gate_precedes_build_lock_mkdir_journal():
    """Static pin: the gate call sits BEFORE the tip-identity check (whose
    override path journals), the build, the lock, the first mkdir and the
    first journal touch — a refusal has zero stage side effects."""
    text = STAGE.read_text(encoding="utf-8")
    gate = text.index('_stage_disk_headroom_gate "$INSTALL_DIR/releases"')
    # exactly ONE call site (the other textual occurrence is the comment)
    assert text.count('_stage_disk_headroom_gate "$INSTALL_DIR/releases"') == 1
    assert gate < text.index("_verify_tip_identity")
    assert gate < text.index('BINARY="$REPO_ROOT/dist/ensemble-prod"')
    assert gate < text.index("if ! lock_acquire; then")
    assert gate < text.index('mkdir -p "$INSTALL_DIR/releases"')
    assert gate < text.index("journal_init")
    # the measured avail is threaded to the journal row
    assert "export STAGE_ROOT_AVAIL_BYTES" in text
    assert "root_avail_bytes" in text
    # round 2 (item 5): the bypass flag rides the staged row too — and the
    # NON-bypass assembly must not add keys unconditionally
    assert "STAGE_HEADROOM_BYPASSED" in text
    assert "headroom_bypassed" in text
