"""Hermetic tests for the pytest basetemp pin (root conftest.py) and the
bounded-retention sweep (scripts/pytest_scratch.py).

HERMETIC FENCE — every subprocess pytest run below sets BOTH:
* ``PYTEST_DEBUG_TEMPROOT`` to an EXISTING per-test ``tmp_path`` subdir
  (pytest does NOT create its parent — tmpdir.py only ``resolve()``s
  ``temproot`` and then mkdirs ``temproot/pytest-of-<user>``), and
* ``ENSEMBLE_PYTEST_SCRATCH_ROOT`` to another per-test ``tmp_path`` subdir.

Nothing in this file may mint into the real ``/tmp/pytest-of-nea`` or the
worktree root: the sandbox subprocesses see only private roots on both paths,
and the sandbox itself is a COPY of the repo conftest + sweep module inside
``tmp_path`` (never the real repo files), so even a conftest bug stays inside
the sandbox.

SANDBOX ISOLATION (the TRUE mechanism) — every sandbox run passes
``-c <sandbox>/pytest.ini --rootdir <sandbox>``, and the sandbox carries its
own minimal ``pytest.ini``. That ini file is LOAD-BEARING twice over:
* its mere PRESENCE stops pytest's ini search from walking up to the repo's
  ``pyproject.toml`` (which would make the repo root the rootdir), and
* ``-c``/``--rootdir`` pin the sandbox as the rootdir, from which pytest
  derives ``confcutdir`` (``_pytest/config/__init__.py``: ``_is_in_confcutdir``
  — "do not load a conftest if it is found upwards from confcut dir"), so
  conftests found ABOVE the sandbox are NOT loaded.

Together they keep the REAL repo ``conftest.py`` (and the real
``scripts/pytest_scratch.py`` it loads by path) out of the sandbox run — the
sandbox's COPY of the conftest is the only conftest that loads. Without this,
the sandbox (which lives under the repo's own pinned ``<repo>/.pytest-scratch``)
would inherit the repo's rootdir/confcutdir and the REAL repo conftest would
run in every subprocess. Proof: the sandbox conftest copy carries an
import-time canary (``.sandbox-conftest-ran`` next to itself) and the sandbox
test reports every loaded ``conftest.py`` PLUGIN path (via the plugin
manager — ``sys.modules`` cannot show the repo's copy: both conftests share
the module name "conftest", so only the last import survives there). The
repo's path must be absent from that report.

The subprocess target mirrors the real repo layout — ``conftest.py`` at the
sandbox root, the sweep module at ``scripts/pytest_scratch.py`` — copied
verbatim from the repo (plus the test-only canary), so the pin + sweep run
exactly the committed code.

Covered (subprocess, one tiny sandbox run each):
(a) serial run        -> 0 numbered roots, exactly one session dir
(b) ``-n 2``          -> 0 numbered roots, ``popen-gw0``/``popen-gw1`` subdirs
(c) ``--basetemp``    -> explicit wins: no session dir, sweep still runs
(d) CONTROL ``--noconftest`` -> >=1 numbered root (proves the measurement
    harness would catch a regression to numbered-root minting)
(e) out-of-tree cwd   -> conftest still loads and pins (0 numbered roots)
(f) unwritable scratch root -> warning + UNSET pin; pytest's DEFAULT
    (numbered) basetemp is used and the session still runs green
(g) explicit ``--basetemp`` -> the operator's directory is HANDS-OFF: no
    eager rm_rf at sessionstart, no ``.session-pid`` planted inside it
(h) sandbox isolation -> only the sandbox conftest copy loads

Covered (in-process, no subprocess): sweep liveness/retention/skip rules,
including the dead-PID-but-held-by-a-live-process skip (cwd AND exe legs)
and the no-procfs branch (nothing can be proven dead => nothing is deleted).
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
REPO_CONFTEST = REPO_ROOT / "conftest.py"
REPO_SWEEP = REPO_ROOT / "scripts" / "pytest_scratch.py"

SESSION_NAME_RE = re.compile(r"^session-\d{8}T\d{6}-(\d+)-[0-9a-f]{6}$")
NUMBERED_ROOT_RE = re.compile(r"^pytest-\d+$")

_SUBPROCESS_TIMEOUT = 25  # s; the repo's per-test pytest-timeout is 30 s

#: Import-time canary APPENDED to the SANDBOX COPY of the repo conftest. It
#: writes a marker file next to itself, so a leg can prove that the sandbox
#: copy — and never the real repo conftest — is the conftest that loaded.
SANDBOX_CONFTEST_CANARY = (
    "\n# --- sandbox isolation canary (test-only; appended by the test harness) ---\n"
    "from pathlib import Path as _CanaryPath  # noqa: E402\n"
    "(_CanaryPath(__file__).parent / '.sandbox-conftest-ran').write_text(\n"
    "    '1', encoding='utf-8')\n"
)

#: Minimal, self-contained ini for the sandbox run: ``-c <sandbox>/pytest.ini``
#: stops pytest's ini search from walking up into the repo's pyproject.toml.
SANDBOX_INI = "[pytest]\n# minimal, self-contained sandbox ini\naddopts =\n"

#: The sandbox test that reports every ``conftest.py`` PLUGIN this process
#: loaded (the isolation proof). ``{report}`` is the absolute report path.
#: NOTE: ``sys.modules`` is NOT enough — the repo conftest and the sandbox
#: copy share the module name "conftest", so only the LAST import survives in
#: ``sys.modules``. The plugin manager keeps BOTH.
ISOLATION_PROBE_SRC = '''
def test_sandbox_isolation_probe(request):
    """Report every conftest.py plugin THIS process loaded."""
    import json
    from pathlib import Path as _P
    plugins = request.config.pluginmanager.get_plugins()
    loaded = sorted(
        str(getattr(plugin, "__file__", "") or "")
        for plugin in plugins
        if str(getattr(plugin, "__file__", "") or "").endswith("conftest.py")
    )
    _P({report!r}).write_text(json.dumps(loaded), encoding="utf-8")
'''


# ---------------------------------------------------------------------------
# module loading helpers
# ---------------------------------------------------------------------------

def _load_sweep_module():
    """Import the repo sweep module by path (never via `import scripts.*`)."""
    spec = importlib.util.spec_from_file_location(
        "_test_pytest_scratch_sweep", REPO_SWEEP
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def sweep_module():
    return _load_sweep_module()


# ---------------------------------------------------------------------------
# sandbox helpers (hermetic)
# ---------------------------------------------------------------------------

def _make_sandbox(tmp_path: Path, name: str, *, use_tmp_path: bool = True,
                  probe: bool = False) -> tuple[Path, Path, Path]:
    """Private temproot + scratch root + runnable target (repo conftest copy).

    ``use_tmp_path=False`` generates sandbox tests that NEVER touch
    ``tmp_path`` — pytest's own (lazy) wipe of a given basetemp then never
    happens, so anything left in an explicit ``--basetemp`` directory can only
    have been removed by an EAGER wipe (ours).

    ``probe=True`` adds the isolation-probe test that reports every loaded
    ``conftest.py`` module path.
    """
    temproot = tmp_path / f"{name}-temproot"
    scratch = tmp_path / f"{name}-scratch"
    target = tmp_path / f"{name}-target"
    for path in (temproot, scratch, target, target / "scripts"):
        path.mkdir(parents=True, exist_ok=True)
    # Verbatim copies of the two files under test — the subprocess exercises
    # exactly the committed code without touching the real worktree layout.
    shutil.copyfile(REPO_CONFTEST, target / "conftest.py")
    shutil.copyfile(REPO_SWEEP, target / "scripts" / "pytest_scratch.py")
    # The canary marks the COPY as the conftest that loaded (test-only).
    with open(target / "conftest.py", "a", encoding="utf-8") as fh:
        fh.write(SANDBOX_CONFTEST_CANARY)
    # Self-contained ini: keeps pytest's ini search from walking up into the
    # repo's pyproject.toml (and makes confcutdir == the sandbox).
    (target / "pytest.ini").write_text(SANDBOX_INI, encoding="utf-8")
    # Two tests so `-n 2` load-distribution gives BOTH workers work — a
    # single test would leave gw1 idle and its popen-gw1 dir unmaterialized.
    if use_tmp_path:
        tests = (
            "def test_smoke_a(tmp_path):\n    assert tmp_path.is_dir()\n\n\n"
            "def test_smoke_b(tmp_path):\n    assert tmp_path.is_dir()\n"
        )
    else:
        tests = (
            "def test_smoke_a():\n    assert True\n\n\n"
            "def test_smoke_b():\n    assert True\n"
        )
    if probe:
        tests += ISOLATION_PROBE_SRC.format(
            report=str(target / ".sandbox-isolation-report.json")
        )
    (target / "test_smoke.py").write_text(tests, encoding="utf-8")
    return temproot, scratch, target


def _hermetic_env(temproot: Path, scratch: Path) -> dict[str, str]:
    env = dict(os.environ)
    # THE FENCE: private, EXISTING temproot (pytest does not mkdir its parent)
    # and a private scratch root, so nothing can land in /tmp/pytest-of-nea.
    env["PYTEST_DEBUG_TEMPROOT"] = str(temproot)
    env["ENSEMBLE_PYTEST_SCRATCH_ROOT"] = str(scratch)
    env["PYTEST_ADDOPTS"] = ""  # no inherited repo/CI addopts in the sandbox
    env.pop("PYTEST_PLUGINS", None)
    return env


def _run_pytest(args: list[str], *, tmp_path: Path, temproot: Path,
                scratch: Path, target: Path, cwd: Path | None = None) -> subprocess.CompletedProcess:
    # `-c <sandbox>/pytest.ini --rootdir <sandbox>` ISOLATES the sandbox: the
    # ini file's directory becomes the rootdir AND the confcutdir, so no
    # conftest above the sandbox (the REAL repo conftest) is ever loaded.
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
         "-c", str(target / "pytest.ini"), "--rootdir", str(target),
         str(target), *args],
        cwd=str(cwd if cwd is not None else tmp_path),  # never the repo worktree
        env=_hermetic_env(temproot, scratch),
        capture_output=True,
        text=True,
        timeout=_SUBPROCESS_TIMEOUT,
    )


def _numbered_roots(temproot: Path) -> list[Path]:
    """All ``pytest-of-<user>/pytest-N`` dirs minted under the private temproot."""
    found: list[Path] = []
    if not temproot.is_dir():
        return found
    for of_dir in sorted(temproot.glob("pytest-of-*")):
        if not of_dir.is_dir():
            continue
        found.extend(
            child for child in sorted(of_dir.iterdir())
            if child.is_dir() and NUMBERED_ROOT_RE.match(child.name)
        )
    return found


def _session_dirs(scratch: Path) -> list[Path]:
    if not scratch.is_dir():
        return []
    return sorted(
        child for child in scratch.iterdir()
        if child.is_dir() and child.name.startswith("session-")
    )


def _assert_clean_run(result: subprocess.CompletedProcess) -> None:
    assert result.returncode == 0, (
        f"sandbox run failed rc={result.returncode}\n"
        f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
    )


# ---------------------------------------------------------------------------
# subprocess legs (a)-(e)
# ---------------------------------------------------------------------------

def test_serial_run_pins_basetemp_no_numbered_roots(tmp_path):
    """(a) serial tiny run: 0 numbered roots; exactly one marked session dir."""
    temproot, scratch, target = _make_sandbox(tmp_path, "serial")
    result = _run_pytest([], tmp_path=tmp_path, temproot=temproot,
                         scratch=scratch, target=target)
    _assert_clean_run(result)
    assert _numbered_roots(temproot) == [], "numbered pytest-of roots were minted"
    sessions = _session_dirs(scratch)
    assert len(sessions) == 1, f"expected exactly one session dir, got {sessions}"
    session = sessions[0]
    match = SESSION_NAME_RE.match(session.name)
    assert match is not None, f"session dir not per spec: {session.name}"
    marker = session / ".session-pid"
    assert marker.is_file(), "session marker (.session-pid) missing"
    assert marker.read_text(encoding="utf-8") == match.group(1), (
        "marker must be str(pid) with NO newline and match the dir name"
    )
    assert (session / "test_smoke_a0").is_dir(), (
        "tmp_path artifacts must live inside the pinned session dir"
    )


def test_xdist_run_pins_basetemp_per_worker(tmp_path):
    """(b) ``-n 2``: 0 numbered roots; workers inherit ``session/popen-gwN``."""
    temproot, scratch, target = _make_sandbox(tmp_path, "xdist")
    result = _run_pytest(["-n", "2"], tmp_path=tmp_path, temproot=temproot,
                         scratch=scratch, target=target)
    _assert_clean_run(result)
    assert _numbered_roots(temproot) == [], "numbered roots minted under xdist"
    sessions = _session_dirs(scratch)
    assert len(sessions) == 1, f"expected one controller session dir, got {sessions}"
    session = sessions[0]
    # workermanage.py passes basetemp/<name> with name = "popen-<gw id>".
    assert (session / "popen-gw0").is_dir(), sorted(p.name for p in session.iterdir())
    assert (session / "popen-gw1").is_dir(), sorted(p.name for p in session.iterdir())


def test_explicit_basetemp_wins(tmp_path):
    """(c) explicit ``--basetemp``: no session dir minted, sweep still runs."""
    temproot, scratch, target = _make_sandbox(tmp_path, "explicit")
    explicit = tmp_path / "explicit-basetemp"
    result = _run_pytest(["--basetemp", str(explicit)], tmp_path=tmp_path,
                         temproot=temproot, scratch=scratch, target=target)
    _assert_clean_run(result)
    assert explicit.is_dir(), "explicit --basetemp must be honored"
    assert _session_dirs(scratch) == [], (
        "an explicit --basetemp must suppress session-dir minting"
    )
    assert _numbered_roots(temproot) == [], "explicit --basetemp must not fall back"
    # The best-effort sweep still ran on the scratch root (flock side file).
    assert (scratch / ".sweep.lock").is_file(), (
        "sessionstart sweep must still run on the explicit-basetemp path"
    )


def test_noconftest_control_mints_numbered_root(tmp_path):
    """(d) CONTROL: ``--noconftest`` (pin inactive) MUST mint a numbered root.

    Measurement-validity leg: if this ever fails, the assertions above are
    vacuous — the sandbox would not be able to detect the failure mode.
    """
    temproot, scratch, target = _make_sandbox(tmp_path, "control")
    result = _run_pytest(["--noconftest"], tmp_path=tmp_path, temproot=temproot,
                         scratch=scratch, target=target)
    _assert_clean_run(result)
    assert _session_dirs(scratch) == [], "no conftest => no session dir"
    numbered = _numbered_roots(temproot)
    assert len(numbered) >= 1, (
        "control leg minted no numbered root — the harness cannot detect "
        "regressions (PYTEST_DEBUG_TEMPROOT or tmp layout broken)"
    )


def test_out_of_tree_cwd_still_pins(tmp_path):
    """(e) cwd far outside both the repo and the sandbox: conftest still pins."""
    temproot, scratch, target = _make_sandbox(tmp_path, "outtree")
    elsewhere = tmp_path / "deeply" / "nested" / "unrelated-cwd"
    elsewhere.mkdir(parents=True)
    result = _run_pytest([], tmp_path=tmp_path, temproot=temproot,
                         scratch=scratch, target=target, cwd=elsewhere)
    _assert_clean_run(result)
    assert _numbered_roots(temproot) == [], "conftest lost from an out-of-tree cwd"
    assert len(_session_dirs(scratch)) == 1, (
        "conftest must resolve its own dir (not cwd) for the scratch root"
    )


def test_unwritable_scratch_root_falls_back_to_default_basetemp(tmp_path):
    """(f) An EXISTING but UNWRITABLE scratch root: warning + UNSET pin.

    The documented fallback ("leave basetemp unpinned -> fall back to
    numbered roots") must ACTUALLY fire: the session still runs green, no
    session dir is minted, and pytest uses its DEFAULT (numbered) basetemp.
    """
    temproot, scratch, target = _make_sandbox(tmp_path, "unwritable")
    os.chmod(scratch, 0o500)  # exists, but NOT writable
    try:
        result = _run_pytest([], tmp_path=tmp_path, temproot=temproot,
                             scratch=scratch, target=target)
    finally:
        os.chmod(scratch, 0o700)  # restore so tmp_path cleanup can succeed
    _assert_clean_run(result)
    assert _session_dirs(scratch) == [], (
        "an unwritable scratch root must mint NO session dir"
    )
    numbered = _numbered_roots(temproot)
    assert len(numbered) == 1, (
        f"expected pytest's DEFAULT numbered root, got {numbered}"
    )
    assert "leaving basetemp unpinned" in result.stderr, (
        f"the unwritable root must warn; stderr was:\n{result.stderr}"
    )


def test_explicit_basetemp_leaves_operator_dir_untouched(tmp_path):
    """(g) An explicit ``--basetemp`` is HANDS-OFF at session start.

    The operator's directory must not be eagerly rm_rf'd (pytest's own wipe
    is lazy — at first ``tmp_path`` use, and this sandbox never uses
    ``tmp_path``) and no ``.session-pid`` may be planted inside it.
    """
    temproot, scratch, target = _make_sandbox(tmp_path, "hands-off",
                                               use_tmp_path=False)
    explicit = tmp_path / "operator-basetemp"
    explicit.mkdir()
    planted = explicit / "operator-file.txt"
    planted.write_text("do not delete me", encoding="utf-8")

    result = _run_pytest(["--basetemp", str(explicit)], tmp_path=tmp_path,
                         temproot=temproot, scratch=scratch, target=target)
    _assert_clean_run(result)
    assert planted.is_file(), (
        "the operator's directory must not be rm_rf'd at session start"
    )
    assert sorted(p.name for p in explicit.iterdir()) == ["operator-file.txt"], (
        "nothing may be planted inside the operator's directory"
    )
    assert not (explicit / ".session-pid").exists(), (
        "no .session-pid may be planted inside the operator's directory"
    )
    assert _session_dirs(scratch) == [], "explicit --basetemp must mint no session dir"
    assert (scratch / ".sweep.lock").is_file(), (
        "the sessionstart sweep must still run on the explicit-basetemp path"
    )


def test_sandbox_isolation_loads_only_the_sandbox_conftest(tmp_path):
    """(h) Only the SANDBOX conftest copy loads; the repo's is cut off.

    The sandbox lives under the repo's own pinned ``<repo>/.pytest-scratch``;
    without ``-c``/``--rootdir`` pointing at the sandbox, the REAL repo
    conftest (and the real sweep module it loads by path) would run in the
    sandbox subprocess. The canary proves the copy loaded; the probe report
    proves the repo's conftest did NOT.
    """
    temproot, scratch, target = _make_sandbox(tmp_path, "isolation", probe=True)
    result = _run_pytest([], tmp_path=tmp_path, temproot=temproot,
                         scratch=scratch, target=target)
    _assert_clean_run(result)
    assert (target / ".sandbox-conftest-ran").is_file(), (
        "the sandbox conftest copy must be the one that loaded"
    )
    assert not (REPO_ROOT / ".sandbox-conftest-ran").exists(), (
        "the real repo root must not carry the sandbox canary"
    )
    report = target / ".sandbox-isolation-report.json"
    assert report.is_file(), "the isolation probe must have run"
    loaded = json.loads(report.read_text(encoding="utf-8"))
    assert str(target / "conftest.py") in loaded, loaded
    assert str(REPO_CONFTEST) not in loaded, (
        f"the REAL repo conftest loaded inside the sandbox: {loaded}"
    )


# ---------------------------------------------------------------------------
# sweep unit tests (in-process, no subprocess)
# ---------------------------------------------------------------------------

def _dead_pid() -> int:
    """A pid PROVABLY dead by the time we return (reaped + /proc entry gone)."""
    for _ in range(20):
        proc = subprocess.Popen([sys.executable, "-c", "import sys; sys.exit(0)"])
        proc.wait()
        if not os.path.isdir(f"/proc/{proc.pid}"):
            return proc.pid
    pytest.skip("could not observe a dead pid (aggressive pid recycling)")


@pytest.fixture
def scratch_root(tmp_path: Path) -> Path:
    root = tmp_path / "scratch"
    root.mkdir()
    return root


def _make_session(root: Path, name: str, *, pid: int | None = None,
                  mtime: float | None = None) -> Path:
    session = root / name
    session.mkdir()
    if pid is not None:
        (session / ".session-pid").write_text(str(pid), encoding="utf-8")
    if mtime is not None:
        os.utime(session, (mtime, mtime))
    return session


def _procfs() -> bool:
    return os.path.isdir("/proc/self")


@pytest.mark.skipif(not _procfs(), reason="liveness needs /proc")
def test_sweep_keeps_live_and_newest_three_dead(sweep_module, scratch_root, tmp_path):
    """5 dead-pid + 1 live session dirs, keep=3: live kept, newest 3 dead kept,
    the 2 oldest dead removed."""
    live = _make_session(scratch_root, "session-live-0", pid=os.getpid())
    dead_pids = {name: _dead_pid() for name in
                 ("session-dead-1", "session-dead-2", "session-dead-3",
                  "session-dead-4", "session-dead-5")}
    mtimes = {"session-dead-1": 1000.0, "session-dead-2": 1010.0,
              "session-dead-3": 1020.0, "session-dead-4": 1030.0,
              "session-dead-5": 1040.0}
    for name, pid in dead_pids.items():
        _make_session(scratch_root, name, pid=pid, mtime=mtimes[name])

    removed = sweep_module.sweep(scratch_root, keep=3)

    assert live.is_dir(), "the live session dir must never be swept"
    for name in ("session-dead-3", "session-dead-4", "session-dead-5"):
        assert (scratch_root / name).is_dir(), f"newest-3 dead must be kept: {name}"
    removed_names = {p.name for p in removed}
    assert removed_names == {"session-dead-1", "session-dead-2"}, removed_names
    for name in ("session-dead-1", "session-dead-2"):
        assert not (scratch_root / name).exists(), f"oldest dead must go: {name}"


def test_sweep_leaves_pytest_numbered_dir_inside_root(sweep_module, scratch_root):
    """A ``pytest-N`` dir inside the root is not a candidate — untouched."""
    numbered = scratch_root / "pytest-99"
    numbered.mkdir()
    (numbered / "junk.txt").write_text("keep me", encoding="utf-8")
    sweep_module.sweep(scratch_root, keep=3)
    assert (numbered / "junk.txt").is_file()


def test_sweep_never_touches_outside_root(sweep_module, scratch_root, tmp_path):
    """Canaries outside the sweep root survive: a sibling session dir and a
    sibling file. The sweep is bounded to its root, period."""
    sibling_root = tmp_path / "elsewhere"
    sibling_root.mkdir()
    sibling_session = _make_session(sibling_root, "session-not-mine", pid=123456)
    canary = tmp_path / "canary.txt"
    canary.write_text("keep me", encoding="utf-8")

    sweep_module.sweep(scratch_root, keep=3)

    assert sibling_session.is_dir()
    assert canary.is_file()


@pytest.mark.skipif(not _procfs(), reason="liveness needs /proc")
def test_sweep_skips_garbage_pids(sweep_module, scratch_root, tmp_path):
    """Missing/garbage markers are foreign or corrupt: NEVER deleted."""
    garbage_names = {
        "session-g-abc": "abc",
        "session-g-zero": "0",
        "session-g-space": "12 34",
        "session-g-empty": "",
    }
    for name, content in garbage_names.items():
        session = _make_session(scratch_root, name)
        (session / ".session-pid").write_text(content, encoding="utf-8")
        os.utime(session, (1.0, 1.0))  # oldest of everything — deletion bait
    _make_session(scratch_root, "session-g-missing")  # no marker at all

    sweep_module.sweep(scratch_root, keep=3)

    for name in (*garbage_names, "session-g-missing"):
        assert (scratch_root / name).is_dir(), f"garbage-pid dir must survive: {name}"


@pytest.mark.skipif(not _procfs(), reason="liveness needs /proc")
def test_sweep_skips_symlinked_session_dir(sweep_module, scratch_root, tmp_path):
    """A symlinked ``session-*`` entry is never followed or deleted."""
    real_dir = tmp_path / "real-target"
    real_dir.mkdir()
    (real_dir / "payload.txt").write_text("keep me", encoding="utf-8")
    link = scratch_root / "session-linked"
    os.symlink(real_dir, link)

    sweep_module.sweep(scratch_root, keep=3)

    assert link.is_symlink(), "the symlink must survive untouched"
    assert (real_dir / "payload.txt").is_file(), "the link target must survive"


def _wait_for_proc_link(pid: int, link: str, expected: Path) -> bool:
    """Wait until ``/proc/<pid>/<link>`` resolves to ``expected`` (or time out)."""
    for _ in range(100):
        try:
            target = os.readlink(f"/proc/{pid}/{link}")
        except OSError:
            time.sleep(0.02)
            continue
        if os.path.realpath(target) == os.path.realpath(str(expected)):
            return True
        time.sleep(0.02)
    return False


@pytest.mark.skipif(not _procfs(), reason="liveness needs /proc")
def test_sweep_keeps_dir_held_by_live_process_cwd(sweep_module, scratch_root, tmp_path):
    """A DEAD-pid dir whose cwd is held by a LIVE process is KEPT.

    ``_dir_in_use_by_live_process`` leg: the marker PID is provably dead, but
    a live process still has the dir as its cwd -> the sweep must skip it
    (it can only ever ADD a skip, never authorise a deletion).
    """
    dead_pid = _dead_pid()
    held = _make_session(scratch_root, "session-held-cwd", pid=dead_pid, mtime=1000.0)
    holder = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"], cwd=str(held)
    )
    try:
        assert _wait_for_proc_link(holder.pid, "cwd", held), (
            "the holder process never took the session dir as its cwd"
        )
        removed = sweep_module.sweep(scratch_root, keep=0)
    finally:
        holder.kill()
        holder.wait()

    assert held.is_dir(), "a dir held by a live process must never be swept"
    assert removed == [], [p.name for p in removed]


@pytest.mark.skipif(not _procfs(), reason="liveness needs /proc")
def test_sweep_keeps_dir_held_by_live_process_exe(sweep_module, scratch_root, tmp_path):
    """The EXE leg: a live process running a binary from inside the dir keeps it."""
    exe_src = Path("/bin/sleep")
    if not exe_src.is_file():
        pytest.skip("no /bin/sleep to copy")
    dead_pid = _dead_pid()
    held = _make_session(scratch_root, "session-held-exe", pid=dead_pid, mtime=1000.0)
    # A copy of a tiny executable INSIDE the session dir, run from elsewhere:
    # /proc/<pid>/exe then points into the session dir.
    exe_copy = held / "sleeper"
    shutil.copy(exe_src, exe_copy)
    exe_copy.chmod(0o700)
    holder = subprocess.Popen([str(exe_copy), "30"], cwd=str(tmp_path))
    try:
        assert _wait_for_proc_link(holder.pid, "exe", exe_copy), (
            "the holder process never ran the executable from the session dir"
        )
        removed = sweep_module.sweep(scratch_root, keep=0)
    finally:
        holder.kill()
        holder.wait()

    assert held.is_dir(), "a dir holding a running executable must never be swept"
    assert removed == [], [p.name for p in removed]


def test_sweep_without_procfs_deletes_nothing(sweep_module, scratch_root, monkeypatch):
    """No procfs => liveness cannot be proven => EVERY dir is live.

    The procfs-less branch of ``_pid_is_alive`` must treat even a provably
    dead PID as alive, so the sweep deletes nothing at all.
    """
    monkeypatch.setattr(sweep_module, "_procfs_present", lambda: False)
    dead_pids = [_dead_pid() for _ in range(5)]
    for i, pid in enumerate(dead_pids):
        _make_session(scratch_root, f"session-noprocfs-{i}", pid=pid,
                      mtime=1000.0 + i * 10)

    removed = sweep_module.sweep(scratch_root, keep=0)

    assert removed == [], [p.name for p in removed]
    remaining = sorted(p.name for p in scratch_root.iterdir() if p.is_dir())
    assert len(remaining) == 5, remaining  # nothing deleted


def test_sweep_refuses_pytest_of_root(sweep_module, tmp_path):
    """Hard fence: a ``pytest-of-*`` root is refused outright."""
    forbidden = tmp_path / "pytest-of-nea"
    forbidden.mkdir()
    with pytest.raises(sweep_module.SweepRefused):
        sweep_module.sweep(forbidden, keep=3)
    with pytest.raises(sweep_module.SweepRefused):
        sweep_module.sweep(tmp_path / "pytest-of-unknown", keep=3)


def test_sweep_dry_run_deletes_nothing(sweep_module, scratch_root):
    """``dry_run=True`` reports victims but deletes nothing."""
    dead_pids = [_dead_pid() for _ in range(5)]
    for i, pid in enumerate(dead_pids):
        _make_session(scratch_root, f"session-dry-{i}", pid=pid,
                      mtime=1000.0 + i * 10)

    would_remove = sweep_module.sweep(scratch_root, keep=3, dry_run=True)

    assert len(would_remove) == 2, [p.name for p in would_remove]
    remaining = sorted(p.name for p in scratch_root.iterdir())
    assert len(remaining) == 5, remaining  # nothing deleted
    # A follow-up real sweep removes exactly the reported victims.
    removed = sweep_module.sweep(scratch_root, keep=3)
    assert {p.name for p in removed} == {p.name for p in would_remove}


# ---------------------------------------------------------------------------
# CLI legs (cheap subprocesses, still hermetic)
# ---------------------------------------------------------------------------

def _run_cli(args: list[str], tmp_path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(REPO_SWEEP), *args],
        cwd=str(tmp_path),
        env={**os.environ, "PYTEST_ADDOPTS": ""},
        capture_output=True,
        text=True,
        timeout=_SUBPROCESS_TIMEOUT,
    )


def test_cli_sweep_reports_deletions_and_exit_0(sweep_module, scratch_root):
    pid = _dead_pid()
    for i in range(4):
        _make_session(scratch_root, f"session-cli-{i}", pid=pid, mtime=100.0 + i)
    result = _run_cli(["sweep", "--root", str(scratch_root), "--keep", "3"],
                      scratch_root.parent)
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("removed") >= 1
    assert "1 dir(s) removed" in result.stdout
    assert "session-cli-0" in result.stdout  # the oldest, per line
    assert (scratch_root / "session-cli-3").is_dir()


def test_cli_refused_root_exits_2(tmp_path):
    result = _run_cli(["sweep", "--root", str(tmp_path / "pytest-of-nea")], tmp_path)
    assert result.returncode == 2, (result.returncode, result.stdout, result.stderr)
    assert "REFUSED" in result.stderr


def test_cli_missing_root_is_usage_error_exit_2(tmp_path):
    result = _run_cli(["sweep"], tmp_path)
    assert result.returncode == 2, (result.returncode, result.stdout, result.stderr)
