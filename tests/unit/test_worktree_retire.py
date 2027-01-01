"""Contract tests for the worktree-retirement instrument
(``scripts/maintenance/worktree_retire.py``).

WHY THIS FILE EXISTS
--------------------
``worktree_retire.py`` is the executor that decides which registered git
worktrees may be retired and then removes them.  Its verdict language is a
RULE MATRIX (merged+pushed / abandoned / superseded-stage) wrapped in
REPORT-ONLY classes, a registry gate, a D4 no-ref protect and a manifest
that replaces the payload.  A wrong verdict deletes a tree that exists
nowhere else, so the matrix is pinned here END TO END through the CLI —
exit codes, the JSON receipt, the markdown receipt, the manifest and the
filesystem state after an ``--execute``.

CONTRACT SOURCE
---------------
The FROZEN spec handed to the ``worktree-auto-retirement`` commission
(CLI, census, report-only classes, rules (a)/(b)/(c), registry gate,
measurement, manifest, receipt schema ``worktree-retire-receipt/v1``,
receipt md, interval).  This suite tests that contract and NOTHING ELSE:
no internal function is imported, no internals are monkeypatched — every
verdict is driven through ``python scripts/maintenance/worktree_retire.py``
in a subprocess.

PRE-MERGE POSTURE (read before stamping a verdict)
--------------------------------------------------
The instrument is built IN PARALLEL by module ``wr-instrument`` from the
SAME frozen spec and merges at slot 1; this suite is slot 2.  In a tree
where the instrument has not landed yet every behavioural leg prints a
VISIBLE SKIP naming the missing path (the house pre-merge pattern), and
the pack row records COLLECTION-ONLY.  After the slot-1 merge the skip
falls away and the legs run for real.

FIXTURE DISCIPLINE (load-bearing — read this before touching the fixtures)
-------------------------------------------------------------------------
* EVERY fixture is a SYNTHETIC throwaway git repo built in a fresh
  directory under a session scratch root.  The REAL host trees
  (``/home/nea/ensemble-src``, the ``/home/nea/ensemble-src-wt-*`` farm,
  the install root) are NEVER a candidate of any execute run.  The single
  optional exception is the opt-in read-only dry-run canary at the bottom,
  gated behind ``WORKTREE_RETIRE_REAL_CANARY=1``.
* The instrument treats ``realpath under /tmp`` as a REPORT-ONLY class, so
  a candidate fixture MUST NOT live under ``/tmp`` — otherwise every
  "RETIRE" leg would be vacuous.  The scratch base is therefore DISCOVERED
  at runtime (``/proc/self/mounts`` → tmpfs mounts, one entry per DEVICE
  id) and never hard-coded; the receipt directory rides the SAME filesystem
  as the scratch root, so the instrument's ``df`` positive control and its
  ``bytes_freed_df`` measure the same volume.
* The scratch base is WORKER-AWARE: xdist exports ``PYTEST_XDIST_WORKER``,
  so each worker takes the anchor at its own index and the workers land on
  DISTINCT filesystems whenever the host offers more than one.  A private
  DIRECTORY alone is not enough — ``df`` counts a FILESYSTEM, so the
  exclusive measurement window below is what actually removes the
  cross-worker interference.
* EVERY control-bearing invocation runs inside the EXCLUSIVE measurement
  window of the filesystem that carries its receipt dir: an inter-process
  ``fcntl.flock`` on a lock file that lives ON that filesystem and is keyed
  by its device id.  Same filesystem → the two processes serialise;
  different filesystems → no contention at all.
* ``--repo``, ``--install-root`` and ``--receipt-dir`` are passed
  EXPLICITLY in EVERY invocation — the script's defaults point at the real
  host and are never used by a test.
* Every git call runs under an isolated ``HOME`` + ``GIT_CONFIG_GLOBAL``;
  no host git config, hook or credential reaches a fixture.
* ``--no-fetch`` is never assumed: the default fetch leg is exercised
  against a real local ``origin`` (a bare repo on disk), and its failure
  path is pinned by pointing ``origin`` at a dead path.

THE ONE DISCLOSED GAP
---------------------
The registry-gate clause "re-read the raw store immediately before EVERY
removal; a new/changed registration => re-evaluate" is a race window that
cannot be injected from outside the process without an internals hook; it
is NOT covered here.  Everything else in the matrix is.

SPEC AMENDMENT 1 (measurement discipline) — what this file adds
----------------------------------------------------------------
* The positive control is THREE legs, each reported: the classifier leg, a
  KNOWN-SIZE-PATH du leg (a synthetic file of exactly M bytes whose
  ``du -s --block-size=1`` equals the written size within one 4096-byte
  block) and the df leg.
* Hardlink discipline: two synthetic worktrees sharing a hardlinked file
  make ``per_tree_sum_real_bytes`` strictly greater than
  ``fleet_real_bytes_deduped``; ``hardlink_residual_bytes`` is the exact
  difference and is rendered in the markdown receipt — never forced to
  balance.
* ``interval.assumptions`` states the pump-only growth model
  ("worktree-class pump only") and ``notes[]`` renders verbatim.
* Additive census keys: ``fleet_real_bytes_deduped``,
  ``per_tree_sum_real_bytes``, ``hardlink_residual_bytes``.
* ``--retire-base-class``: default OFF keeps ``*-base*`` trees REPORT-ONLY;
  with the flag a clean+merged base tree becomes a rule-(a) RETIRE
  candidate, while the never-selectable classes (canonical, ``/tmp``,
  scripts-pin, latest-holder, locked, protected paths) stay blocked.
* "No /tmp measurement": every fixture root and every measurement ride the
  non-``/tmp`` scratch root below.  The ONLY ``/tmp`` paths in this file are
  the ``/tmp`` report-only class fixtures themselves, and they are asserted
  to be never selectable.

SPEC AMENDMENT 2 (process occupancy gate) — what this file adds
---------------------------------------------------------------
* Every candidate carries ``held: {verdict: unheld|held|unknown, pids}``;
  the markdown receipt carries a READ-ONLY LEG for the process occupancy
  census (command line, captured output, exit line).
* A fake ``/proc`` is injected with ``WORKTREE_RETIRE_PROC_ROOT``: a
  clean+merged worktree whose synthetic process cwd lies inside it is
  BLOCKED ``held-by-live-process`` (pids named); the same tree with no
  holder RETIRES; a PARTIAL/unreadable census BLOCKS
  ``process-census-incomplete``.  The gate applies to rules (a), (b), (c)
  and ``--retire-base-class``; never-selectable classes stay blocked.
* The occupancy scan is built ONCE per run: the receipt's scan count is
  asserted when it is exposed, otherwise the single shared scan is proved
  by the consistent mapping of every injected pid (a pid inside tree A never
  marks tree B held; a pid outside every tree is named by no candidate).

SPEC AMENDMENT 3 (occupancy completeness fallback) — what this file adds
------------------------------------------------------------------------
* ``--occupancy-source auto|proc|lsof|file`` and ``--occupancy-census FILE``
  exist.  FILE accepts ``pid<TAB>cwd`` lines OR lsof ``-Fpn`` ``p<pid>`` /
  ``n<path>`` pairs.
* ``auto`` bridges a partial proc census with a fake
  ``WORKTREE_RETIRE_LSOF_CMD`` (no real sudo, no real lsof): when the
  fallback supplies the missing cwds the census is COMPLETE and the
  candidate RETIRES; when both sources are partial the candidate BLOCKS
  ``process-census-incomplete``; a complete ``--occupancy-census FILE``
  RETIRES, and a FILE naming a cwd inside the tree BLOCKS held.
* ``census.occupancy`` records ``source_used`` / ``proc_present`` /
  ``proc_readable`` / ``lsof_used`` / ``unreadable_after_merge`` /
  ``complete``.
* Report-only classes (including stage KEEP roles) stay REPORT with
  ``held=unknown`` under a partial census — never BLOCK.

SPEC AMENDMENT 4 (measurement-window cure) — what this file adds
-----------------------------------------------------------------
* The instrument's df positive control writes 64 MiB into the RECEIPT dir
  and requires the FILESYSTEM's used bytes to rise by >= 32 MiB.  ``df``
  counts a filesystem, so a sibling worker's identical 64 MiB write+delete
  cycle that overlaps the control's before->after-write window returns the
  counter to baseline and the observed rise collapses.  The control is
  FAIL-CLOSED (rc=2), so every assertion on that worker fails — the failing
  node id moved from run to run while the cause was one thing.
* THE CURE is test-side only (``scripts/maintenance/worktree_retire.py`` is
  BYTE-IDENTICAL) and has two halves:
  (a) a PER-WORKER filesystem assignment — the scratch base is discovered
      from ``/proc/self/mounts`` and picked by worker index, so two workers
      land on DISTINCT filesystems where the host offers them; and
  (b) an EXCLUSIVE inter-process measurement window — an ``fcntl.flock``
      held around every control-bearing invocation, on a lock file that
      lives ON the measured filesystem and is keyed by its device id.
  (b) is the load-bearing half: it holds even when two workers must share
  one filesystem.  (a) alone cannot: a private directory does not isolate a
  per-filesystem counter.
* The cure is NON-VACUOUS and PROVABLE, not asserted: a POSITIVE leg reads
  the receipt and requires the control to have PASSED with a real
  ``rise_bytes``; a NEGATIVE leg raises the threshold IN MEMORY ONLY and
  requires the control to go RED; a MASKING leg spawns a child that
  performs a 64 MiB write+delete on the measured filesystem and shows the
  rise collapsing, then shows a lock-taking writer being excluded from the
  shipped window.
"""

from __future__ import annotations

import errno
import fcntl
import importlib.util
import json
import os
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "maintenance" / "worktree_retire.py"
LINT = REPO_ROOT / "scripts" / "maintenance" / "evidence_receipt_lint.py"
CANARY = "WORKTREE_RETIRE_REAL_CANARY"

#: The instrument lands at merge slot 1.  Until then the behavioural legs
#: print a VISIBLE SKIP naming the missing path — never a silent pass.
pytestmark = pytest.mark.skipif(
    not SCRIPT.exists(),
    reason=(
        "scripts/maintenance/worktree_retire.py is not in this tree — it is built by "
        "wr-instrument (merge slot 1); the behavioural legs await that merge"
    ),
)

PY = sys.executable

# ---------------------------------------------------------------------------
# receipt schema — the frozen v1 keys, spelled out once
# ---------------------------------------------------------------------------

TOP_KEYS = {
    "run_id", "mode", "archive_mode", "started_at", "finished_at", "runtime_s",
    "repo", "latest_ref", "latest_sha", "df_before", "df_after", "bytes_freed_df",
    "census", "candidates", "retired", "blocked", "reported", "manifest",
    "positive_control", "interval", "self_audit", "notes",
}
DF_KEYS = {"size", "used", "avail", "ratio"}
CENSUS_KEYS = {
    "registrations_total", "linked", "canonical", "tmp", "raw_store_entries",
    # SPEC AMENDMENT 1 — additive hardlink-discipline census keys
    "fleet_real_bytes_deduped", "per_tree_sum_real_bytes", "hardlink_residual_bytes",
    # SPEC AMENDMENT 3 — the occupancy-source telemetry block
    "occupancy",
}
#: SPEC AMENDMENT 3 — census.occupancy source/merge telemetry.
OCCUPANCY_KEYS = {
    "source_used", "proc_present", "proc_readable", "lsof_used",
    "unreadable_after_merge", "complete",
}
CANDIDATE_KEYS = {
    "path", "class", "verdict", "reasons", "head", "branch", "detached", "locked",
    "clean", "untracked", "pushed", "unpushed_branch", "unpushed_latest",
    "reachable_latest", "newest_write_age_days", "real_bytes", "apparent_bytes",
    "is_stage", "stage_version", "keep_role",
    # SPEC AMENDMENT 2 — the process occupancy verdict on EVERY candidate
    "held",
}
HELD_VERDICTS = {"unheld", "held", "unknown"}
RETIRED_KEYS = {"path", "head", "tree_sha", "real_bytes", "apparent_bytes", "removed_at", "command"}
OUTCOME_KEYS = {"path", "reasons"}
INTERVAL_KEYS = {
    "threshold_ratio", "bytes_to_threshold", "creations_per_day", "avg_tree_real_bytes",
    "days", "weeks", "months", "band", "assumptions",
}
#: SPEC AMENDMENT 1 — the positive control is THREE legs.  The frozen v1
#: schema spelled the legs ``classifier`` / ``measurement`` / ``detail``; the
#: amendment names them classifier, KNOWN-SIZE-PATH du control and df control.
#: The exact key spelling is the instrument's, so the legs are matched by
#: meaning (see ``_pc_legs``), never by a single hard-coded key.
PC_REQUIRED_LEGS = {"classifier", "du", "df"}
MANIFEST_KEYS = {"path", "entries"}

#: ``--maxdepth``-bounded newest-write scan default; the fixtures keep every
#: file at depth 1-2 so the default scan always sees the aged bytes.
DAY = 86400.0


# ---------------------------------------------------------------------------
# scratch root — a real filesystem that is NOT under /tmp
# ---------------------------------------------------------------------------

#: xdist exports the worker id into every worker process; a serial run has no
#: worker id at all (the cure must NOT depend on xdist being present).
XDIST_WORKER_ENV = "PYTEST_XDIST_WORKER"

#: The df positive control writes 64 MiB into the receipt dir, so an anchor
#: filesystem must have room for that write plus the synthetic fixtures.
ANCHOR_MIN_FREE_BYTES = 256 * 1024 * 1024


def _writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".probe-{os.getpid()}"
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _worker_id() -> str:
    """``gw0`` / ``gw1`` / ... under xdist; ``solo`` for a serial run."""
    return os.environ.get(XDIST_WORKER_ENV) or "solo"


def _worker_index(worker_id: str) -> int:
    """The numeric suffix of an xdist worker id (``gw3`` -> 3, ``solo`` -> 0)."""
    match = re.search(r"(\d+)\s*$", worker_id)
    return int(match.group(1)) if match else 0


def _read_mounts() -> list[tuple[Path, str]]:
    """``(mount point, fstype)`` pairs read from ``/proc/self/mounts``."""
    table: list[tuple[Path, str]] = []
    try:
        raw = Path("/proc/self/mounts").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return table
    for line in raw.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        point = (
            parts[1]
            .replace("\\040", " ")
            .replace("\\011", "\t")
            .replace("\\134", "\\")
        )
        table.append((Path(point), parts[2]))
    return table


_MOUNTS: list[tuple[Path, str]] | None = None


def _mount_table() -> list[tuple[Path, str]]:
    """The host mount table, read once per process."""
    global _MOUNTS
    if _MOUNTS is None:
        _MOUNTS = _read_mounts()
    return _MOUNTS


@dataclass(frozen=True)
class _FsAnchor:
    """A filesystem that can host the synthetic fixtures AND the df control."""

    path: Path
    device: int
    free_bytes: int
    fstype: str


def _fs_anchors() -> list[_FsAnchor]:
    """tmpfs filesystems discovered at runtime — ONE entry per DEVICE ID.

    A tmpfs is preferred because its used counter is private to this host's
    RAM: no other lane writes 64 MiB there, so the control's "return to
    baseline" leg is not polluted by host drift.  The list is DISCOVERED, never
    hard-coded: ``/proc/self/mounts`` is read, ``/tmp``-rooted mounts are
    dropped (a fixture under ``/tmp`` makes every RETIRE leg vacuous), and
    the remainder must be writable and must carry enough free space for the
    64 MiB control write.  Entries are deduplicated by device id and ordered
    by path, so EVERY process on the host derives the SAME order.
    """
    seen: dict[int, _FsAnchor] = {}
    for point, fstype in sorted(_mount_table(), key=lambda item: str(item[0])):
        if fstype != "tmpfs":
            continue
        try:
            resolved = point.resolve()
        except OSError:
            continue
        if "tmp" in resolved.parts:
            continue
        if not _writable(point):
            continue
        try:
            stat = os.stat(point)
            vfs = os.statvfs(point)
        except OSError:
            continue
        free_bytes = vfs.f_bavail * vfs.f_frsize
        if free_bytes < ANCHOR_MIN_FREE_BYTES:
            continue
        if stat.st_dev in seen:
            continue  # one anchor per device id
        seen[stat.st_dev] = _FsAnchor(
            path=point, device=stat.st_dev, free_bytes=free_bytes, fstype=fstype
        )
    return sorted(seen.values(), key=lambda anchor: str(anchor.path))


#: Last-resort bases, used ONLY when the host exposes no usable tmpfs.  Both
#: land on the shared root filesystem, where the exclusive measurement window
#: is then the ONLY defence against a sibling worker's write+delete cycle.
_FALLBACK_BASES = (
    Path("/dev/shm"),
    REPO_ROOT / ".pytest-scratch" / "wr-retire-fixtures",
    Path.home() / ".cache" / "wr-retire-fixtures",
)


def _non_tmp_base() -> Path:
    """A writable directory whose realpath is NOT under ``/tmp``.

    WORKER-AWARE (cure (a) — per-worker filesystem assignment): xdist exports
    ``PYTEST_XDIST_WORKER`` into every worker process, so each worker takes
    the anchor at its own index and the workers land on DISTINCT filesystems
    whenever the host offers more than one.  A private directory alone is NOT
    enough — ``df`` counts a FILESYSTEM, so two workers on one filesystem
    still share one used counter; that is what the exclusive measurement
    window below is for.

    The anchors are DISCOVERED at runtime from ``/proc/self/mounts`` (tmpfs
    only, one entry per device id, never a hard-coded per-worker path list);
    the last-resort list is used only when the host exposes no usable tmpfs.
    """
    anchors = _fs_anchors()
    if anchors:
        return anchors[_worker_index(_worker_id()) % len(anchors)].path
    for cand in _FALLBACK_BASES:
        if _writable(cand) and "tmp" not in cand.resolve().parts:
            return cand
    pytest.skip(
        "no writable non-/tmp scratch base for synthetic worktree fixtures",
        allow_module_level=True,
    )


# ---------------------------------------------------------------------------
# exclusive measurement window (cure (b))
# ---------------------------------------------------------------------------
#
# ``df`` counts a FILESYSTEM.  The positive control writes 64 MiB into the
# receipt dir and requires the used counter to rise by >= 32 MiB.  A sibling
# worker's own 64 MiB write+delete cycle that overlaps the control's
# before->after-write window returns the counter to baseline and the observed
# rise collapses (measured on this host before the cure: ``rise_bytes``
# 15 740 928 against a 33 554 432 threshold, with ``after_delete_used``
# BELOW ``before_used`` — the signature of a sibling's delete landing inside
# the window).  The instrument is fail-closed on that leg (rc=2), so EVERY
# assertion on the worker fails — which is why the failing node id differed
# from run to run while the cause was one thing.
#
# The cure is an inter-process EXCLUSIVE lock (``fcntl.flock``) held around
# every control-bearing instrument invocation.  The lock file lives ON the
# measured filesystem and is keyed by that filesystem's device id, so two
# processes measuring the SAME filesystem contend while two processes
# measuring DIFFERENT filesystems never do.

_LOCK_FILENAME_PREFIX = ".wr-retire-measurement-"
_LOCKS: dict[int, "_MeasurementWindow"] = {}
_LOCK_PATHS: dict[int, Path | None] = {}


def _lock_dir_for_device(device_id: int) -> Path | None:
    """A directory ON ``device_id`` that every process measuring it shares.

    The lock file must NOT live inside a per-worker scratch root (that would
    make it private to one worker), so it is placed in a directory that is a
    property of the FILESYSTEM rather than of the worker: the filesystem's
    mount point when that is writable, else the anchor carrying the device
    id, else a last-resort base on the same filesystem.
    """
    for point, _fstype in _mount_table():
        try:
            if os.stat(point).st_dev != device_id:
                continue
        except OSError:
            continue
        if _writable(point):
            return point
    for anchor in _fs_anchors():
        if anchor.device == device_id:
            return anchor.path
    for cand in _FALLBACK_BASES:
        if not _writable(cand):
            continue
        try:
            if os.stat(cand).st_dev != device_id:
                continue
        except OSError:
            continue
        return cand
    return None


def _lock_path_for_device(device_id: int) -> Path | None:
    """The shared lock file of one filesystem (resolved once per process)."""
    if device_id not in _LOCK_PATHS:
        lock_dir = _lock_dir_for_device(device_id)
        _LOCK_PATHS[device_id] = (
            None
            if lock_dir is None
            else lock_dir / f"{_LOCK_FILENAME_PREFIX}{device_id}.lock"
        )
    return _LOCK_PATHS[device_id]


class _MeasurementWindow:
    """EXCLUSIVE, inter-process, per-filesystem measurement window.

    The window is re-entrant WITHIN a process (a depth counter), so a test
    may hold it open around an invocation that itself takes it, and it is
    EXCLUSIVE BETWEEN processes through ``flock`` on a file that lives on the
    measured filesystem.
    """

    def __init__(self, device_id: int):
        self.device_id = device_id
        self.path = _lock_path_for_device(device_id)
        self._fd: int | None = None
        self._depth = 0

    def acquire(self, timeout: float = 900.0) -> "_MeasurementWindow":
        if self._depth:
            self._depth += 1
            return self
        if self.path is None:
            self._depth += 1
            return self
        fd = os.open(str(self.path), os.O_CREAT | os.O_RDWR, 0o644)
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN):
                    os.close(fd)
                    raise
                if time.monotonic() >= deadline:
                    os.close(fd)
                    raise TimeoutError(
                        f"measurement window busy: {self.path} "
                        f"(device {self.device_id})"
                    )
                time.sleep(0.05)
        self._fd = fd
        self._depth = 1
        return self

    def release(self) -> None:
        if not self._depth:
            return
        self._depth -= 1
        if self._depth:
            return
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None


def _measurement_window(path: Path) -> _MeasurementWindow:
    """The measurement window of the filesystem that carries ``path``."""
    device_id = os.stat(path).st_dev
    window = _LOCKS.get(device_id)
    if window is None:
        window = _MeasurementWindow(device_id)
        _LOCKS[device_id] = window
    return window


@pytest.fixture(scope="session")
def scratch_root() -> Path:
    base = _non_tmp_base()
    root = Path(
        tempfile.mkdtemp(prefix=f"wr-retire-suite-{_worker_id()}-", dir=str(base))
    )
    try:
        yield root
    finally:
        # restore any pid dir chmod'd 000 by the partial-census fixture BEFORE
        # the recursive delete (a 000 dir cannot be traversed by rmtree).
        for pid_dir in list(_PROC_DIRS_TO_RESTORE):
            try:
                os.chmod(pid_dir, 0o755)
            except OSError:
                pass
        _PROC_DIRS_TO_RESTORE.clear()
        shutil.rmtree(root, ignore_errors=True)


# ---------------------------------------------------------------------------
# synthetic repo rig
# ---------------------------------------------------------------------------


class Rig:
    """A throwaway clone with a local ``origin`` and a ``latest`` branch.

    Shape: ``<root>/origin.git`` (bare) <- clone ``<root>/repo`` with
    ``main`` + ``latest`` pushed; the main repo is checked out on ``latest``
    unless ``checkout_latest=False`` (the latest-holder leg needs a linked
    worktree to hold ``latest``).
    """

    def __init__(self, root: Path, name: str = "repo", checkout_latest: bool = True):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.home = self.root / "home"
        self.home.mkdir(parents=True, exist_ok=True)
        self.install_root = self.root / "install-root"
        self.install_root.mkdir(parents=True, exist_ok=True)
        self._write_global_config()
        self.env = self._env()
        self.origin = self.root / "origin.git"
        self.repo = self.root / name
        self.git("init", "-q", "--bare", str(self.origin), cwd=self.root)
        self.git("clone", "-q", str(self.origin), str(self.repo), cwd=self.root)
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        (self.repo / "README.md").write_text("base\n", encoding="utf-8")
        self.git("add", "README.md")
        self.git("commit", "-qm", "base")
        self.git("push", "-q", "-u", "origin", "main")
        self.git("branch", "latest", "main")
        self.git("push", "-q", "origin", "latest")
        if checkout_latest:
            self.git("checkout", "-q", "latest")

    # -- environment -------------------------------------------------------

    def _write_global_config(self) -> None:
        (self.home / ".gitconfig").write_text(
            "[user]\n"
            "\tname = wr-test\n"
            "\temail = wr-test@example.invalid\n"
            "[init]\n"
            "\tdefaultBranch = main\n"
            "[commit]\n"
            "\tgpgsign = false\n"
            "[advice]\n"
            "\tdetachedHead = false\n",
            encoding="utf-8",
        )

    def _env(self) -> dict:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "HOME"}
        env.update(
            {
                "HOME": str(self.home),
                "GOMODCACHE": "/home/nea/go/pkg/mod",
                "GOCACHE": "/home/nea/.cache/go-build",
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": str(self.home / ".gitconfig"),
                "GIT_CONFIG_SYSTEM": os.devnull,
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_AUTHOR_NAME": "wr-test",
                "GIT_AUTHOR_EMAIL": "wr-test@example.invalid",
                "GIT_COMMITTER_NAME": "wr-test",
                "GIT_COMMITTER_EMAIL": "wr-test@example.invalid",
                "PYTHONDONTWRITEBYTECODE": "1",
            }
        )
        return env

    # -- git ---------------------------------------------------------------

    def git(self, *args, cwd=None, check=True):
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd or self.repo),
            env=self.env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if check and proc.returncode != 0:
            raise AssertionError(
                f"git {' '.join(args)} failed rc={proc.returncode}\n"
                f"stdout: {proc.stdout}\nstderr: {proc.stderr}"
            )
        return proc

    # -- fixture builders --------------------------------------------------

    def commit_in(self, path: Path, text: str = "work") -> None:
        (path / "work.txt").write_text(text + "\n", encoding="utf-8")
        self.git("add", "work.txt", cwd=path)
        self.git("commit", "-qm", f"commit {text}", cwd=path)

    def worktree(
        self,
        path,
        *,
        branch: str | None = None,
        detach: bool = False,
        start: str = "latest",
        commit: str | None = None,
        push: bool = False,
        merge: bool = False,
    ) -> Path:
        path = Path(path)
        if detach:
            self.git("worktree", "add", "-q", "--detach", str(path), start)
        elif branch:
            self.git("worktree", "add", "-q", "-b", branch, str(path), start)
        else:
            self.git("worktree", "add", "-q", str(path), start)
        if commit is not None:
            self.commit_in(path, commit)
            if push:
                assert branch, "push needs a named branch"
                self.git("push", "-q", "origin", branch, cwd=path)
            if merge:
                assert branch, "merge needs a named branch"
                self.git("merge", "-q", "--no-ff", branch, "-m", f"merge {branch}")
                self.git("push", "-q", "origin", "latest")
        return path

    def add_sparse_file(self, name: str = "sparse.bin", size: int = 64 * 1024 * 1024) -> None:
        """A committed sparse file: APPARENT ``size`` bytes, REAL ~0 blocks."""
        with open(self.repo / name, "wb") as fh:
            fh.truncate(size)
        self.git("add", name)
        self.git("commit", "-qm", "add sparse file")
        self.git("push", "-q", "origin", "latest")

    def add_file(self, name: str = "payload.bin", size: int = 8 * 1024 * 1024) -> None:
        """A committed REAL (non-sparse) file of exactly ``size`` bytes."""
        with open(self.repo / name, "wb") as fh:
            fh.write(b"\0" * size)
        self.git("add", name)
        self.git("commit", "-qm", f"add {name}")
        self.git("push", "-q", "origin", "latest")

    def ignore(self, pattern: str) -> None:
        """Commit a ``.gitignore`` pattern so an on-disk file stays IGNORED.

        SPEC AMENDMENT 2 / measurement: an IGNORED file neither dirties the
        tree (ignored does not count) nor is read by ``git status`` — which
        matters because a status read de-sparsifies a tracked sparse file.
        """
        with open(self.repo / ".gitignore", "a", encoding="utf-8") as fh:
            fh.write(pattern + "\n")
        self.git("add", ".gitignore")
        self.git("commit", "-qm", "ignore pattern")
        self.git("push", "-q", "origin", "latest")

    def sparse(self, worktree: Path, name: str, size: int) -> Path:
        """A sparse ALL-ZERO file inside a worktree (apparent >> real blocks)."""
        path = worktree / name
        with open(path, "wb") as fh:
            fh.truncate(size)
        return path

    # -- reads -------------------------------------------------------------

    def worktrees(self) -> list[dict]:
        out = self.git("worktree", "list", "--porcelain").stdout
        entries: list[dict] = []
        cur: dict = {}
        for line in out.splitlines():
            if not line.strip():
                if cur:
                    entries.append(cur)
                cur = {}
            elif line.startswith("worktree "):
                if cur:
                    entries.append(cur)
                cur = {"path": line[len("worktree "):]}
            elif line.startswith("HEAD "):
                cur["head"] = line[len("HEAD "):]
            elif line.startswith("branch "):
                cur["branch"] = line[len("branch "):]
            elif line.startswith("detached"):
                cur["detached"] = True
            elif line.startswith("locked"):
                cur["locked"] = True
            elif line.startswith("prunable"):
                cur["prunable"] = True
        if cur:
            entries.append(cur)
        return entries

    def raw_store_entries(self) -> list[str]:
        base = self.repo / ".git" / "worktrees"
        return sorted(str(p) for p in base.glob("*/gitdir")) if base.is_dir() else []

    def is_registered(self, path: Path) -> bool:
        return os.path.realpath(str(path)) in {
            os.path.realpath(str(e["path"])) for e in self.worktrees()
        }


@pytest.fixture
def rig(scratch_root) -> Rig:
    return Rig(scratch_root / f"rig-{uuid.uuid4().hex[:10]}")


def age_tree(path: Path, days: float) -> None:
    """Set every mtime under ``path`` (and the root itself) to ``days`` old.

    The instrument's newest-write scan is ``find <path> -maxdepth N`` — a
    filesystem scan, so the ageing must be filesystem-wide under the tree.
    """
    stamp = time.time() - days * DAY
    targets = [path]
    if path.is_dir():
        targets.extend(sorted(path.rglob("*"), reverse=True))
    for target in targets:
        try:
            os.utime(target, (stamp, stamp), follow_symlinks=False)
        except OSError:
            pass


#: SPEC AMENDMENT 2 — the fake-``/proc`` injection point.
PROC_ROOT_ENV = "WORKTREE_RETIRE_PROC_ROOT"
#: SPEC AMENDMENT 3 — the fake-``lsof`` injection point.
LSOF_ENV = "WORKTREE_RETIRE_LSOF_CMD"

#: pid dirs chmod'd 000 by ``fake_proc(partial_pids=...)``; restored at session
#: teardown so the recursive scratch delete can traverse them.
_PROC_DIRS_TO_RESTORE: list[Path] = []


def fake_proc(root: Path, holders: dict[int, Path | str], *, partial_pids=()) -> Path:
    """A synthetic ``/proc``: ``<pid>/cwd`` symlinks + UNREADABLE pids.

    ``holders`` maps a pid to the cwd its process is sitting in.
    ``partial_pids`` makes the census genuinely PARTIAL: the pid directory is
    created WITH a ``cwd`` symlink and then chmod'd ``000``, so the scan's
    ``os.readlink`` raises ``PermissionError``.  (A pid dir with NO ``cwd``
    entry is a GONE process — real ``/proc`` race semantics — and is NOT a
    partial census.)
    """
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    for pid, cwd in holders.items():
        pid_dir = root / str(pid)
        pid_dir.mkdir()
        os.symlink(str(cwd), pid_dir / "cwd")
    for pid in partial_pids:
        pid_dir = root / str(pid)
        pid_dir.mkdir()
        os.symlink(str(root), pid_dir / "cwd")
        os.chmod(pid_dir, 0o000)
        _PROC_DIRS_TO_RESTORE.append(pid_dir)
    return root


def require_non_root() -> None:
    """The partial fixture needs mode bits enforced: root bypasses them."""
    if os.geteuid() == 0:
        pytest.skip("partial-proc fixture needs a non-root scanner: root bypasses mode 000")


def fake_lsof(rig: Rig, records: str, rc: int = 0) -> Path:
    """A fake ``WORKTREE_RETIRE_LSOF_CMD`` emitting ``lsof -Fpn`` records.

    ``records`` is the exact stdout (e.g. ``"p900050\nn/tmp/outside\n"``).
    The shebang is THIS interpreter, so no PATH lookup and no real lsof.
    """
    script = rig.root / f"fake-lsof-{uuid.uuid4().hex[:8]}"
    script.write_text(
        f"#!{PY}\n"
        "import sys\n"
        f"sys.stdout.write({records!r})\n"
        f"sys.exit({rc})\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return script


# ---------------------------------------------------------------------------
# instrument runner + receipt readers
# ---------------------------------------------------------------------------


@dataclass
class Run:
    rc: int
    cmd: list
    stdout: str
    stderr: str
    summary: str
    receipt: dict
    receipt_dir: Path
    receipt_path: Path | None = None
    receipt_md: Path | None = None
    manifest_path: Path | None = None


def _extract_json(text: str) -> tuple[dict | None, str]:
    """Split a stream that may carry a summary AND a JSON receipt."""
    if not text:
        return None, ""
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj, ""
    except (json.JSONDecodeError, ValueError):
        pass
    decoder = json.JSONDecoder()
    for match in re.finditer(r"(?m)^[ \t]*\{", text):
        start = match.start()
        try:
            obj, end = decoder.raw_decode(text[start:])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and "run_id" in obj:
            return obj, text[:start] + text[start + end:]
    return None, text


def _newest(paths: list[Path]) -> Path | None:
    paths = [p for p in paths if p.is_file()]
    if not paths:
        return None
    return max(paths, key=lambda p: p.stat().st_mtime)


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def _find_receipt(receipt_dir: Path) -> Path | None:
    cands = [p for p in receipt_dir.glob("*.json") if not p.name.endswith(".manifest.json")]
    for path in sorted(cands, key=lambda p: p.stat().st_mtime, reverse=True):
        obj = _read_json(path)
        if isinstance(obj, dict) and "run_id" in obj:
            return path
    return None


def _default_proc_root(rig: Rig) -> Path:
    """A deterministic fake ``/proc`` for tests that do not inject their own.

    A real ``/proc`` scan depends on the host's process set (and a non-root
    scanner cannot read every ``cwd``), so every run is pinned to a synthetic
    census holding ONE unrelated pid.  Occupancy tests inject their own root;
    the one real-``/proc`` leg passes ``{PROC_ROOT_ENV: None}`` explicitly.
    """
    root = rig.root / "proc-default"
    if not root.is_dir():
        unrelated = rig.root / "unrelated"
        unrelated.mkdir(exist_ok=True)
        fake_proc(root, {999999: unrelated})
    return root


def run_retire(rig: Rig, *args, receipt_dir=None, timeout: int = 240, env_extra=None) -> Run:
    """Run the instrument against a synthetic rig.  ``--json`` is always on."""
    if receipt_dir is None:
        receipt_dir = rig.root / "receipts" / uuid.uuid4().hex[:8]
    receipt_dir = Path(receipt_dir)
    receipt_dir.mkdir(parents=True, exist_ok=True)
    env = dict(rig.env)
    overrides = dict(env_extra or {})
    if PROC_ROOT_ENV in overrides:
        value = overrides.pop(PROC_ROOT_ENV)
        if value is not None:
            env[PROC_ROOT_ENV] = str(value)
    else:
        env[PROC_ROOT_ENV] = str(_default_proc_root(rig))
    env.update(overrides)
    cmd = [
        PY, str(SCRIPT),
        "--repo", str(rig.repo),
        "--install-root", str(rig.install_root),
        "--receipt-dir", str(receipt_dir),
        "--json",
        *[str(a) for a in args],
    ]
    # The instrument's df positive control runs on EVERY invocation and is
    # fail-closed (rc=2), so the invocation is held inside the EXCLUSIVE
    # measurement window of the filesystem that carries the receipt dir: two
    # processes measuring the SAME filesystem can no longer overlap their
    # 64 MiB control writes, and two processes on DIFFERENT filesystems never
    # contend at all.
    window = _measurement_window(receipt_dir)
    window.acquire()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(rig.root),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    finally:
        window.release()
    receipt, summary = _extract_json(proc.stdout)
    return Run(
        rc=proc.returncode,
        cmd=cmd,
        stdout=proc.stdout,
        stderr=proc.stderr,
        summary=summary,
        receipt=receipt or {},
        receipt_dir=receipt_dir,
        receipt_path=_find_receipt(receipt_dir),
        receipt_md=_newest(list(receipt_dir.glob("*.md"))),
        manifest_path=_newest(list(receipt_dir.glob("*.manifest.json"))),
    )


# ---------------------------------------------------------------------------
# receipt readers
# ---------------------------------------------------------------------------


def _norm(path) -> str:
    return os.path.realpath(str(path))


def _entry_paths(entries) -> set[str]:
    out: set[str] = set()
    for entry in entries or []:
        if isinstance(entry, dict) and entry.get("path"):
            out.add(_norm(entry["path"]))
        elif isinstance(entry, str):
            out.add(_norm(entry))
    return out


def retired_paths(run: Run) -> set[str]:
    return _entry_paths(run.receipt.get("retired", []))


def blocked_paths(run: Run) -> set[str]:
    return _entry_paths(run.receipt.get("blocked", []))


def reported_paths(run: Run) -> set[str]:
    return _entry_paths(run.receipt.get("reported", []))


def _reasons(entries, path) -> list[str]:
    for entry in entries or []:
        if isinstance(entry, dict) and entry.get("path") and _norm(entry["path"]) == _norm(path):
            return [str(r) for r in entry.get("reasons", [])]
    return []


def blocked_reasons(run: Run, path) -> list[str]:
    return _reasons(run.receipt.get("blocked", []), path)


def reported_reasons(run: Run, path) -> list[str]:
    return _reasons(run.receipt.get("reported", []), path)


def candidate(run: Run, path) -> dict:
    for cand in run.receipt.get("candidates", []) or []:
        if isinstance(cand, dict) and cand.get("path") and _norm(cand["path"]) == _norm(path):
            return cand
    return {}


def retired_entry(run: Run, path) -> dict:
    for entry in run.receipt.get("retired", []) or []:
        if isinstance(entry, dict) and entry.get("path") and _norm(entry["path"]) == _norm(path):
            return entry
    return {}


def assert_not_retired(run: Run, path) -> None:
    assert _norm(path) not in retired_paths(run), (
        f"{path} was RETIRED; retired={[e.get('path') for e in run.receipt.get('retired', [])]}"
    )
    assert Path(path).exists(), f"{path} was removed from disk"


def _last_nonempty_line(text: str) -> str:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def _pc_legs(pc: dict) -> dict:
    """Map the positive-control keys onto their THREE legs by meaning.

    SPEC AMENDMENT 1: the positive control reports a classifier leg, a
    KNOWN-SIZE-PATH du leg and a df leg.  The key spelling is not frozen
    (``du_control`` / ``known_size_path`` / ``df_control`` /
    ``measurement`` ...), so each key is classified by what it names.
    """
    legs: dict[str, tuple[str, object]] = {}
    for key, value in (pc or {}).items():
        lk = str(key).lower()
        if "classif" in lk:
            legs.setdefault("classifier", (key, value))
        elif lk == "du" or "du_" in lk or "known" in lk or "size" in lk or "block" in lk:
            legs.setdefault("du", (key, value))
        elif lk == "df" or "df_" in lk or "measurement" in lk or "statvfs" in lk or "space" in lk:
            legs.setdefault("df", (key, value))
    return legs


# ===========================================================================
# 1. CLI contract
# ===========================================================================


class TestCliContract:
    def test_help_names_every_contract_flag(self):
        proc = subprocess.run(
            [PY, str(SCRIPT), "--help"], capture_output=True, text=True, timeout=120
        )
        assert proc.returncode == 0, proc.stderr
        for flag in (
            "--repo", "--install-root", "--latest-ref", "--dry-run", "--execute", "--json",
            "--receipt-dir", "--receipt-prefix", "--protect", "--staged", "--current",
            "--rollback", "--no-fetch", "--maxdepth", "--du-timeout", "--self-audit",
            "--note", "--self-test", "--retire-base-class", "--occupancy-source",
            "--occupancy-census",
        ):
            assert flag in proc.stdout, f"--help does not name {flag}"

    def test_usage_or_io_error_exits_1(self, rig):
        run = run_retire(rig, "--repo", "/nonexistent/wr-retire-no-such-repo")
        assert run.rc == 1, f"usage/IO must exit 1, got {run.rc}\n{run.stdout}\n{run.stderr}"

    def test_fetch_failure_aborts_with_exit_1(self, rig):
        rig.git("remote", "set-url", "origin", str(rig.root / "dead-origin.git"))
        run = run_retire(rig)  # default: git fetch origin <latest-ref>
        assert run.rc == 1, f"a failed fetch must abort with exit 1, got {run.rc}"

    def test_no_fetch_tolerates_a_dead_origin(self, rig):
        rig.git("remote", "set-url", "origin", str(rig.root / "dead-origin.git"))
        run = run_retire(rig, "--no-fetch")
        assert run.rc == 0, f"--no-fetch must not need the origin, rc={run.rc}\n{run.stderr}"

    def test_self_test_exits_0_and_reports_positive_controls(self, rig):
        run = run_retire(rig, "--self-test")
        assert run.rc == 0, f"--self-test must exit 0 on a healthy host, got {run.rc}\n{run.stdout}\n{run.stderr}"
        blob = (run.stdout + run.stderr).lower()
        assert "positive" in blob or "self-test" in blob, (
            "--self-test must print its result\n" + run.stdout + run.stderr
        )

    def test_dry_run_is_the_default_mode(self, rig):
        wt = rig.worktree(rig.root / "cand", detach=True)
        run = run_retire(rig)  # no --dry-run / --execute
        assert run.rc == 0
        assert "dry" in str(run.receipt.get("mode", "")).lower()
        assert_not_retired(run, wt)

    def test_receipt_dir_and_prefix_are_honored(self, rig):
        receipt_dir = rig.root / "receipts-custom"
        run = run_retire(rig, "--receipt-prefix", "wrt", receipt_dir=receipt_dir)
        assert run.rc == 0
        jsons = [p for p in receipt_dir.glob("wrt*.json") if not p.name.endswith(".manifest.json")]
        assert jsons, f"no wrt*.json receipt under {receipt_dir}: {[p.name for p in receipt_dir.iterdir()]}"
        assert run.receipt_md is not None and run.receipt_md.name.startswith("wrt")

    def test_json_stdout_matches_the_receipt_file(self, rig):
        run = run_retire(rig)
        assert run.rc == 0
        assert run.receipt, "stdout did not carry a JSON receipt"
        assert run.receipt_path is not None, "no JSON receipt file was written"
        on_disk = _read_json(run.receipt_path)
        assert isinstance(on_disk, dict)
        assert on_disk["run_id"] == run.receipt["run_id"]

    def test_stdout_summary_ends_with_self_audit(self, rig):
        run = run_retire(rig, "--self-audit", "the harness learned something")
        assert run.rc == 0
        summary = run.summary if run.summary.strip() else run.stderr
        tail = _last_nonempty_line(summary)
        assert tail.startswith("SELF-AUDIT:"), (
            f"stdout summary must end with SELF-AUDIT, got {tail!r}\n--- summary ---\n{summary}"
        )
        assert "the harness learned something" in tail

    def test_notes_and_self_audit_are_recorded(self, rig):
        operator_notes = ["first note", "second note"]
        run = run_retire(
            rig, "--note", operator_notes[0], "--note", operator_notes[1],
            "--self-audit", "audit text",
        )
        assert run.rc == 0
        notes = [str(n) for n in run.receipt.get("notes", [])]
        # M2-1: the instrument appends its OWN operational notes (fetch ran,
        # occupancy telemetry, interval-unbounded) AFTER the operator's; the
        # contract is "operator notes rendered verbatim, first, in order".
        assert notes[: len(operator_notes)] == operator_notes, notes
        assert str(run.receipt.get("self_audit", "")) == "audit text"
        # SPEC AMENDMENT 1: notes[] renders VERBATIM in the markdown receipt
        assert run.receipt_md is not None
        markdown = run.receipt_md.read_text(encoding="utf-8")
        for note in operator_notes:
            assert note in markdown, f"note {note!r} is not rendered verbatim in the receipt"

    def test_maxdepth_and_du_timeout_are_accepted(self, rig):
        run = run_retire(rig, "--maxdepth", "2", "--du-timeout", "5")
        assert run.rc == 0, f"--maxdepth/--du-timeout must be accepted, rc={run.rc}\n{run.stderr}"


# ===========================================================================
# 2. Receipt schema + markdown receipt
# ===========================================================================


class TestReceiptSchema:
    def test_json_receipt_carries_the_full_v1_schema(self, rig):
        rig.worktree(rig.root / "cand", detach=True)
        run = run_retire(rig)
        assert run.rc == 0
        receipt = run.receipt
        missing = TOP_KEYS - set(receipt)
        assert not missing, f"receipt is missing top-level keys: {sorted(missing)}"

        for df_key in ("df_before", "df_after"):
            block = receipt[df_key]
            assert DF_KEYS <= set(block), f"{df_key} missing {sorted(DF_KEYS - set(block))}"
            assert block["size"] > 0 and block["used"] >= 0 and block["avail"] >= 0
            assert block["ratio"] == pytest.approx(block["used"] / block["size"], rel=1e-3)

        census = receipt["census"]
        assert CENSUS_KEYS <= set(census), f"census missing {sorted(CENSUS_KEYS - set(census))}"
        assert isinstance(census["registrations_total"], int)
        assert isinstance(census["linked"], int)
        assert isinstance(census["tmp"], list)
        assert isinstance(census["raw_store_entries"], int)
        assert isinstance(census["occupancy"], dict), census["occupancy"]
        assert OCCUPANCY_KEYS <= set(census["occupancy"]), (
            f"census.occupancy missing {sorted(OCCUPANCY_KEYS - set(census['occupancy']))}"
        )
        assert census["occupancy"]["source_used"], census["occupancy"]
        assert isinstance(census["occupancy"]["complete"], bool), census["occupancy"]

        assert isinstance(receipt["candidates"], list)
        for cand in receipt["candidates"]:
            missing_cand = CANDIDATE_KEYS - set(cand)
            assert not missing_cand, f"candidate {cand.get('path')} missing {sorted(missing_cand)}"
            held = cand.get("held")
            assert isinstance(held, dict) and {"verdict", "pids"} <= set(held), held
            assert held["verdict"] in HELD_VERDICTS, held
            assert isinstance(held["pids"], list), held

        for key in ("retired", "blocked", "reported", "notes"):
            assert isinstance(receipt[key], list), key
        for entry in receipt["retired"]:
            missing_retired = RETIRED_KEYS - set(entry)
            assert not missing_retired, f"retired entry missing {sorted(missing_retired)}"
        for entry in receipt["blocked"] + receipt["reported"]:
            missing_outcome = OUTCOME_KEYS - set(entry)
            assert not missing_outcome, f"outcome entry missing {sorted(missing_outcome)}"

        assert MANIFEST_KEYS <= set(receipt["manifest"]), receipt["manifest"]
        legs = _pc_legs(receipt["positive_control"])
        assert PC_REQUIRED_LEGS <= set(legs), (
            f"positive_control must report all three legs, got {receipt['positive_control']}"
        )
        assert INTERVAL_KEYS <= set(receipt["interval"]), receipt["interval"]

        assert receipt["archive_mode"] == "manifest-replaces-payload"
        assert re.fullmatch(r"[0-9a-f]{40,64}", str(receipt["latest_sha"]))
        assert isinstance(receipt["runtime_s"], (int, float)) and receipt["runtime_s"] >= 0
        assert isinstance(receipt["bytes_freed_df"], int)
        assert _norm(receipt["repo"]) == _norm(rig.repo)

    def test_receipt_markdown_passes_evidence_receipt_lint(self, rig):
        wt = rig.worktree(rig.root / "gone", detach=True)
        dry = run_retire(rig)
        assert dry.rc == 0
        assert dry.receipt_md is not None, "dry-run must write a markdown receipt"
        lint = subprocess.run(
            [PY, str(LINT), str(dry.receipt_md)], capture_output=True, text=True, timeout=120
        )
        assert lint.returncode == 0, f"dry-run receipt fails the lint:\n{lint.stdout}\n{lint.stderr}"

        exe = run_retire(rig, "--execute")
        assert exe.rc == 0
        assert exe.receipt_md is not None, "execute must write a markdown receipt"
        lint = subprocess.run(
            [PY, str(LINT), str(exe.receipt_md)], capture_output=True, text=True, timeout=120
        )
        assert lint.returncode == 0, f"execute receipt fails the lint:\n{lint.stdout}\n{lint.stderr}"
        assert wt.exists() is False

    def test_execute_receipt_markdown_has_a_mutating_leg_with_command_line(self, rig):
        rig.worktree(rig.root / "gone", detach=True)
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        text = run.receipt_md.read_text(encoding="utf-8")
        assert "===== MUTATING LEG" in text, text
        mutating = text.split("===== MUTATING LEG", 1)[1]
        assert re.search(r"(?m)^command: \S", mutating), (
            "a MUTATING leg must carry its exact command line\n" + text
        )


# ===========================================================================
# 3. Census
# ===========================================================================


class TestCensus:
    def test_census_counts_porcelain_and_raw_store(self, rig):
        rig.worktree(rig.root / "wt-a", detach=True)
        rig.worktree(rig.root / "wt-b", detach=True)
        before = rig.worktrees()
        raw_before = rig.raw_store_entries()
        run = run_retire(rig, "--no-fetch")
        assert run.rc == 0
        census = run.receipt["census"]
        assert census["registrations_total"] == len(before), census
        assert census["linked"] == len(before) - 1, census
        assert census["raw_store_entries"] == len(raw_before), census
        assert _norm(census["canonical"]) == _norm(rig.repo)

    def test_canonical_checkout_is_never_a_candidate(self, rig):
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert _norm(rig.repo) not in retired_paths(run)
        assert _norm(rig.repo) not in blocked_paths(run)
        assert rig.repo.is_dir()

    def test_registration_with_missing_directory_is_report_only(self, rig):
        gone = rig.worktree(rig.root / "vanished", detach=True)
        shutil.rmtree(gone)
        run = run_retire(rig, "--execute")
        assert run.rc == 0, f"a missing directory must not crash the run\n{run.stderr}"
        assert _norm(gone) not in retired_paths(run)
        assert _norm(gone) in reported_paths(run), (
            f"a registration whose directory is missing must be REPORTED, got "
            f"reported={sorted(reported_paths(run))} blocked={sorted(blocked_paths(run))}"
        )


# ===========================================================================
# 4. Rule (a) — MERGED + PUSHED
# ===========================================================================


class TestRuleAMergedPushed:
    def test_merged_clean_worktree_retires(self, rig):
        wt = rig.worktree(rig.root / "merged", branch="feature/merged", commit="m", push=True, merge=True)
        assert rig.git("status", "--porcelain", cwd=wt).stdout.strip() == ""
        run = run_retire(rig, "--execute")
        assert run.rc == 0, run.stderr
        assert _norm(wt) in retired_paths(run), (
            f"a merged+clean worktree must RETIRE\n{json.dumps(run.receipt, indent=2)[:4000]}"
        )
        assert not wt.exists(), "the tree must be removed by --execute"
        assert not rig.is_registered(wt), "the registration must be gone after removal"

    def test_dirty_worktree_blocks(self, rig):
        wt = rig.worktree(rig.root / "dirty", branch="feature/dirty", commit="d", push=True, merge=True)
        (wt / "untracked.txt").write_text("sole-copy evidence\n", encoding="utf-8")
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert_not_retired(run, wt)
        assert _norm(wt) in blocked_paths(run), (
            f"a dirty worktree must BLOCK\n{json.dumps(run.receipt, indent=2)[:4000]}"
        )
        assert rig.is_registered(wt)

    def test_unpushed_worktree_blocks(self, rig):
        # on latest, but carrying a commit that never reached origin/latest
        wt = rig.worktree(rig.root / "unpushed", branch="feature/unpushed", commit="u")
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert_not_retired(run, wt)
        assert _norm(wt) in blocked_paths(run), (
            f"an unpushed worktree must BLOCK\n{json.dumps(run.receipt, indent=2)[:4000]}"
        )

    def test_locked_worktree_is_report_only(self, rig):
        wt = rig.worktree(rig.root / "locked", detach=True)
        rig.git("worktree", "lock", str(wt))
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert_not_retired(run, wt)
        assert _norm(wt) in reported_paths(run), (
            f"a locked worktree must be REPORT-ONLY\n{json.dumps(run.receipt, indent=2)[:4000]}"
        )


# ===========================================================================
# 5. Rule (b) — ABANDONED
# ===========================================================================


class TestRuleBAbandoned:
    def test_abandoned_pushed_worktree_retires(self, rig):
        wt = rig.worktree(rig.root / "old", branch="feature/old", commit="o", push=True)
        age_tree(wt, 8)
        run = run_retire(rig, "--execute")
        assert run.rc == 0, run.stderr
        assert _norm(wt) in retired_paths(run), (
            f"an abandoned (>=7d) + pushed + clean worktree must RETIRE\n"
            f"{json.dumps(run.receipt, indent=2)[:4000]}"
        )
        assert not wt.exists()

    def test_five_to_seven_days_is_report_only(self, rig):
        wt = rig.worktree(rig.root / "band", branch="feature/band", commit="b", push=True)
        age_tree(wt, 6)
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert_not_retired(run, wt)
        assert _norm(wt) in reported_paths(run), (
            f"the 5-7d band must be REPORT-ONLY\n{json.dumps(run.receipt, indent=2)[:4000]}"
        )

    def test_under_five_days_is_not_abandoned(self, rig):
        wt = rig.worktree(rig.root / "young", branch="feature/young", commit="y", push=True)
        age_tree(wt, 2)
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert_not_retired(run, wt)
        assert _norm(wt) in blocked_paths(run), (
            f"<5d is NOT abandoned — the tree must BLOCK, never retire\n"
            f"{json.dumps(run.receipt, indent=2)[:4000]}"
        )

    def test_unpushed_branch_blocks_even_when_old(self, rig):
        wt = rig.worktree(rig.root / "old-unpushed", branch="feature/old-unpushed", commit="ou")
        age_tree(wt, 8)
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert_not_retired(run, wt)
        assert _norm(wt) in blocked_paths(run), (
            f"an unpushed branch must BLOCK even at >=7d\n"
            f"{json.dumps(run.receipt, indent=2)[:4000]}"
        )

    def test_detached_unreachable_head_is_protected_by_d4(self, rig):
        wt = rig.worktree(rig.root / "orphan", detach=True)
        rig.commit_in(wt, "orphan")  # reachable from NO ref: no branch, no tag, no remote
        assert rig.git("for-each-ref", "--contains", rig.git("rev-parse", "HEAD", cwd=wt).stdout.strip()).stdout.strip() == ""
        age_tree(wt, 8)
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert_not_retired(run, wt)
        assert _norm(wt) in blocked_paths(run), (
            f"D4: a HEAD reachable from NO ref must BLOCK\n{json.dumps(run.receipt, indent=2)[:4000]}"
        )
        blob = " ".join(blocked_reasons(run, wt)).lower()
        assert any(tok in blob for tok in ("d4", "unreach", "no ref", "nowhere")), (
            f"the block reason must name the D4 protect, got {blob!r}"
        )

    def test_detached_pushed_head_retires_when_old(self, rig):
        rig.worktree(rig.root / "seed", branch="feature/seed", commit="s", push=True)
        sha = rig.git("rev-parse", "feature/seed").stdout.strip()
        wt = rig.worktree(rig.root / "detached-pushed", detach=True, start=sha)
        age_tree(wt, 8)
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert _norm(wt) in retired_paths(run), (
            f"a detached HEAD reachable from a remote ref, >=7d, clean must RETIRE\n"
            f"{json.dumps(run.receipt, indent=2)[:4000]}"
        )


# ===========================================================================
# 6. Rule (c) — SUPERSEDED STAGE TREES
# ===========================================================================


class TestRuleCStage:
    def _stage(self, rig, version, *, dirty=False):
        wt = rig.worktree(rig.root / f"wt-stage-v{version}", detach=True)
        if dirty:
            (wt / "untracked.txt").write_text("x\n", encoding="utf-8")
        return wt

    def test_stage_tree_at_current_is_kept(self, rig):
        wt = self._stage(rig, "0.32.38")
        run = run_retire(rig, "--execute", "--current", "v0.32.38", "--rollback", "v0.32.35")
        assert run.rc == 0
        # the tree is merged+clean — only the stage class keeps it (rule (c) wins over (a))
        assert_not_retired(run, wt)
        cand = candidate(run, wt)
        assert "current" in str(cand.get("keep_role", "")).lower(), cand

    def test_stage_tree_at_rollback_is_kept(self, rig):
        wt = self._stage(rig, "0.32.35")
        run = run_retire(rig, "--execute", "--current", "v0.32.38", "--rollback", "v0.32.35")
        assert run.rc == 0
        assert_not_retired(run, wt)
        assert "rollback" in str(candidate(run, wt).get("keep_role", "")).lower()

    def test_stage_tree_in_staged_is_kept(self, rig):
        wt = self._stage(rig, "0.32.36")
        run = run_retire(
            rig, "--execute", "--current", "v0.32.38", "--rollback", "v0.32.35", "--staged", "v0.32.36"
        )
        assert run.rc == 0
        assert_not_retired(run, wt)
        assert "staged" in str(candidate(run, wt).get("keep_role", "")).lower()

    def test_stage_tree_above_current_is_kept_in_pipeline(self, rig):
        wt = self._stage(rig, "0.32.40")
        run = run_retire(rig, "--execute", "--current", "v0.32.38", "--rollback", "v0.32.35")
        assert run.rc == 0
        assert_not_retired(run, wt)
        role = str(candidate(run, wt).get("keep_role", "")).lower()
        assert role, "an in-pipeline stage tree must carry a keep_role"

    def test_superseded_stage_tree_retires(self, rig):
        wt = self._stage(rig, "0.32.10")
        run = run_retire(rig, "--execute", "--current", "v0.32.38", "--rollback", "v0.32.35")
        assert run.rc == 0
        assert _norm(wt) in retired_paths(run), (
            f"a superseded stage tree (< current, promoted successor, clean) must RETIRE\n"
            f"{json.dumps(run.receipt, indent=2)[:4000]}"
        )
        assert not wt.exists()

    def test_dirty_stage_tree_blocks(self, rig):
        wt = self._stage(rig, "0.32.10", dirty=True)
        run = run_retire(rig, "--execute", "--current", "v0.32.38", "--rollback", "v0.32.35")
        assert run.rc == 0
        assert_not_retired(run, wt)
        assert _norm(wt) in blocked_paths(run), (
            f"a dirty stage tree must BLOCK\n{json.dumps(run.receipt, indent=2)[:4000]}"
        )


# ===========================================================================
# 6b. THE STAGED-RELEASE CROSS-CHECK
#
#     A staged release whose RELEASE DIRECTORY no longer exists must not keep
#     its stage tree forever: `scripts/upgrade/lib.sh`'s `retention_evict`
#     removes the release directory and LEAVES the journal's `staged` row, so
#     the keep rule used to read "staged, not promoted" and pin the tree
#     forever.  The role is now VOIDED: the keep-role label
#     `staged-release-void` and the reason token
#     `staged-release-dir-absent` are recorded and the candidate falls
#     through to the normal ladder.  An UNKNOWN install root NEVER drops a
#     keep role.
# ===========================================================================


def _write_release_journal(
    install_root: Path,
    *,
    current: str | None = None,
    previous: str | None = None,
    staged_tags: tuple[str, ...] = (),
) -> Path:
    """Write a synthetic release journal into ``<install_root>/releases``.

    The row shape is the LIVE one — the anchor `_retention_staged_line`
    greps for in ``scripts/upgrade/lib.sh``: ``"event": "staged"`` with a
    detail beginning ``release <V> staged at ``.
    """
    releases = install_root / "releases"
    releases.mkdir(parents=True, exist_ok=True)
    history = [
        {
            "ts": "2026-12-11T07:05:46Z",
            "event": "staged",
            "detail": (
                f"release {tag} staged at {releases / tag} "
                "(rollback_safe=true source=explicit=true) — awaiting ceremony"
            ),
        }
        for tag in staged_tags
    ]
    state = {"current": current, "previous": previous, "history": history}
    path = releases / "state.json"
    path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return path


class TestStagedReleaseCrossCheck:
    """The journal/keep-rule cross-check, driven through the REAL CLI."""

    VOID_LABEL = "staged-release-void"
    VOID_REASON = "staged-release-dir-absent"

    def _stage(self, rig, version):
        return rig.worktree(rig.root / f"wt-stage-v{version}", detach=True)

    def test_staged_row_with_release_dir_present_keeps_the_staged_role(self, rig):
        """Case 1 — the release directory EXISTS: the role is still `staged`."""
        wt = self._stage(rig, "0.32.36")
        _write_release_journal(
            rig.install_root,
            current="v0.32.38",
            previous="v0.32.35",
            staged_tags=("v0.32.36",),
        )
        (rig.install_root / "releases" / "v0.32.36").mkdir(parents=True, exist_ok=True)
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert_not_retired(run, wt)
        cand = candidate(run, wt)
        assert cand.get("keep_role") == "staged", cand
        assert self.VOID_REASON not in json.dumps(cand), cand

    def test_staged_row_with_release_dir_absent_voids_the_staged_role(self, rig):
        """Case 2 — the release directory is ABSENT: the role is VOID."""
        wt = self._stage(rig, "0.32.36")
        _write_release_journal(
            rig.install_root,
            current="v0.32.38",
            previous="v0.32.35",
            staged_tags=("v0.32.36",),
        )
        # retention_evict removed the release directory; the journal's staged
        # row stayed.  The release AREA still exists — so the absence of the
        # release directory is PROOF, not an unknown.
        assert (rig.install_root / "releases").is_dir()
        assert not (rig.install_root / "releases" / "v0.32.36").exists()
        run = run_retire(rig)  # DRY-RUN: the cross-check removes nothing itself
        assert run.rc == 0
        cand = candidate(run, wt)
        assert cand.get("keep_role") != "staged", cand
        assert cand.get("keep_role") == self.VOID_LABEL, cand
        reasons = [str(reason) for reason in cand.get("reasons", [])]
        assert self.VOID_REASON in reasons, cand
        assert any(self.VOID_LABEL in reason for reason in reasons), cand
        # The voided role no longer PINS the tree: the candidate falls through
        # to the normal ladder, which finds it superseded by the promoted
        # current release.  (A dry run removes nothing.)
        assert cand.get("verdict") == "RETIRE", cand
        assert not retired_paths(run), "a dry run retires nothing"

    def test_unknown_install_root_keeps_the_tree(self, rig):
        """Case 3 — an UNKNOWN install root never drops a keep role."""
        wt = self._stage(rig, "0.32.36")
        missing = rig.root / "no-such-install-root"
        assert not missing.exists()
        # The later --install-root wins (argparse: the last occurrence), so
        # the decision context's install root is UNKNOWN here.
        run = run_retire(
            rig, "--execute",
            "--install-root", str(missing),
            "--staged", "v0.32.36",
            "--current", "v0.32.38",
            "--rollback", "v0.32.35",
        )
        assert run.rc == 0
        assert_not_retired(run, wt)
        cand = candidate(run, wt)
        assert cand.get("keep_role") == "staged", cand
        assert self.VOID_REASON not in json.dumps(cand), cand

    def test_current_role_is_unchanged(self, rig):
        """Case 4 — the current role is untouched by the cross-check."""
        wt = self._stage(rig, "0.32.38")
        _write_release_journal(rig.install_root, current="v0.32.38", previous="v0.32.35")
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert_not_retired(run, wt)
        assert candidate(run, wt).get("keep_role") == "current"

    def test_rollback_role_is_unchanged(self, rig):
        """Case 4 — the rollback role is untouched by the cross-check."""
        wt = self._stage(rig, "0.32.35")
        _write_release_journal(rig.install_root, current="v0.32.38", previous="v0.32.35")
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert_not_retired(run, wt)
        assert candidate(run, wt).get("keep_role") == "rollback"

    def test_in_pipeline_role_is_unchanged(self, rig):
        """Case 4 — the in-pipeline role is untouched by the cross-check."""
        wt = self._stage(rig, "0.32.40")
        _write_release_journal(rig.install_root, current="v0.32.38", previous="v0.32.35")
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert_not_retired(run, wt)
        assert candidate(run, wt).get("keep_role") == "in-pipeline"


# ===========================================================================
# 7. Report-only classes
# ===========================================================================


class TestReportOnlyClasses:
    def test_tmp_worktree_is_never_selectable(self, rig):
        tmp_base = Path(tempfile.mkdtemp(prefix="wr-retire-tmp-", dir="/tmp"))
        try:
            wt = rig.worktree(tmp_base / "wt", detach=True)
            run = run_retire(rig, "--execute")
            assert run.rc == 0
            assert_not_retired(run, wt)
            assert _norm(wt) in reported_paths(run), (
                f"realpath under /tmp must be REPORT-ONLY\n{json.dumps(run.receipt, indent=2)[:4000]}"
            )
            assert any(_norm(p) == _norm(wt) for p in run.receipt["census"].get("tmp", [])), (
                run.receipt["census"]
            )
        finally:
            shutil.rmtree(tmp_base, ignore_errors=True)

    def test_protect_flag_is_never_selectable(self, rig):
        wt = rig.worktree(rig.root / "protected", detach=True)
        run = run_retire(rig, "--execute", "--protect", wt)
        assert run.rc == 0
        assert_not_retired(run, wt)
        assert _norm(wt) in reported_paths(run) or _norm(wt) in blocked_paths(run), (
            f"--protect must keep the tree out of retired\n{json.dumps(run.receipt, indent=2)[:4000]}"
        )

    def test_base_tree_basenames_are_report_only(self, rig):
        wt_base = rig.worktree(rig.root / "ensemble-src-wt-foo-base", detach=True)
        wt_base2 = rig.worktree(rig.root / "ensemble-src-wt-foo-base2", detach=True)
        wt_l3 = rig.worktree(rig.root / "ensemble-src-wt-foo-l3base", detach=True)
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        for wt in (wt_base, wt_base2, wt_l3):
            assert_not_retired(run, wt)
            assert _norm(wt) in reported_paths(run), (
                f"{wt.name} must be REPORT-ONLY\n{json.dumps(run.receipt, indent=2)[:4000]}"
            )

    def test_retire_base_class_flag_makes_a_merged_clean_base_tree_retire(self, rig):
        """SPEC AMENDMENT 1 — with the flag, a base tree is a rule-(a) candidate."""
        wt = rig.worktree(rig.root / "ensemble-src-wt-foo-base", detach=True)
        run = run_retire(rig, "--execute", "--retire-base-class")
        assert run.rc == 0
        assert _norm(wt) in retired_paths(run), (
            f"--retire-base-class must let a clean+merged base tree RETIRE\n"
            f"{json.dumps(run.receipt, indent=2)[:4000]}"
        )
        assert not wt.exists()

    def test_retire_base_class_keeps_never_selectable_classes_out(self, rig):
        """SPEC AMENDMENT 1 — the flag never unlocks a never-selectable class."""
        base = rig.worktree(rig.root / "ensemble-src-wt-foo-base", detach=True)
        scripts_pin = rig.worktree(rig.root / "ensemble-src-wt-scripts-pin", detach=True)
        locked = rig.worktree(rig.root / "locked", detach=True)
        rig.git("worktree", "lock", str(locked))
        protected = rig.worktree(rig.root / "protected", detach=True)
        tmp_base = Path(tempfile.mkdtemp(prefix="wr-retire-tmp-", dir="/tmp"))
        try:
            tmp_wt = rig.worktree(tmp_base / "wt", detach=True)
            run = run_retire(
                rig, "--execute", "--retire-base-class", "--protect", protected
            )
            assert run.rc == 0
            # the flag itself works …
            assert _norm(base) in retired_paths(run), (
                f"the base tree should retire under --retire-base-class\n"
                f"{json.dumps(run.receipt, indent=2)[:4000]}"
            )
            # … but it unlocks NOTHING that is never selectable
            assert _norm(rig.repo) not in retired_paths(run)
            for wt in (scripts_pin, locked, protected, tmp_wt):
                assert_not_retired(run, wt)
                assert _norm(wt) in blocked_paths(run) | reported_paths(run), (
                    f"{wt} must stay blocked/report-only under --retire-base-class\n"
                    f"{json.dumps(run.receipt, indent=2)[:4000]}"
                )
        finally:
            shutil.rmtree(tmp_base, ignore_errors=True)

        # latest-holder needs its own rig: the linked worktree holds `latest`
        rig2 = Rig(rig.root / "latest-rig", checkout_latest=False)
        holder = rig2.worktree(rig2.root / "latest-holder", start="latest")
        run2 = run_retire(rig2, "--execute", "--retire-base-class")
        assert run2.rc == 0
        assert_not_retired(run2, holder)
        assert _norm(holder) in blocked_paths(run2) | reported_paths(run2), (
            f"the latest-holder must stay blocked/report-only under --retire-base-class\n"
            f"{json.dumps(run2.receipt, indent=2)[:4000]}"
        )

    def test_latest_holder_is_report_only(self, scratch_root):
        rig = Rig(scratch_root / f"rig-{uuid.uuid4().hex[:10]}", checkout_latest=False)
        holder = rig.worktree(rig.root / "latest-holder", start="latest")  # checks out `latest`
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert_not_retired(run, holder)
        assert _norm(holder) in reported_paths(run), (
            f"a tree whose current branch == latest must be REPORT-ONLY\n"
            f"{json.dumps(run.receipt, indent=2)[:4000]}"
        )

    def test_scripts_pin_paths_are_report_only(self, rig):
        wt_basename = rig.worktree(rig.root / "ensemble-src-wt-scripts-pin", detach=True)
        wt_repo_pin = rig.worktree(rig.root / f"{rig.repo.name}-wt-scripts-pin", detach=True)
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        for wt in (wt_basename, wt_repo_pin):
            assert_not_retired(run, wt)
            assert _norm(wt) in reported_paths(run), (
                f"{wt} must be REPORT-ONLY (scripts-pin)\n{json.dumps(run.receipt, indent=2)[:4000]}"
            )

    def test_system_img_and_qcow2_basenames_are_report_only(self, rig):
        wt_img = rig.worktree(rig.root / "system.img", detach=True)
        wt_qcow = rig.worktree(rig.root / "disk.qcow2", detach=True)
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        for wt in (wt_img, wt_qcow):
            assert_not_retired(run, wt)
            assert _norm(wt) in reported_paths(run), (
                f"{wt.name} must be REPORT-ONLY\n{json.dumps(run.receipt, indent=2)[:4000]}"
            )


# ===========================================================================
# 8. Registry gate
# ===========================================================================


class TestRegistryGate:
    def test_nested_registration_blocks_the_candidate(self, rig):
        outer = rig.worktree(rig.root / "outer", detach=True)
        # keep `outer` clean: a nested worktree is invisible to status via excludes
        excludes = rig.root / "excludes"
        excludes.write_text("nested/\n", encoding="utf-8")
        rig.git("config", "core.excludesFile", str(excludes))
        nested = rig.worktree(outer / "nested", branch="nested", commit="n")
        (nested / "untracked.txt").write_text("x\n", encoding="utf-8")
        assert rig.git("status", "--porcelain", cwd=outer).stdout.strip() == ""

        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert_not_retired(run, outer)
        assert nested.exists(), "the nested worktree must survive"
        assert _norm(outer) in blocked_paths(run), (
            f"an EXTERNAL nested registration must BLOCK the candidate\n"
            f"{json.dumps(run.receipt, indent=2)[:4000]}"
        )
        blob = " ".join(blocked_reasons(run, outer)).lower()
        assert any(tok in blob for tok in ("registry", "external", "nested", "registration")), (
            f"the block reason must name the registry gate, got {blob!r}"
        )


# ===========================================================================
# 9. Mutation semantics
# ===========================================================================


class TestMutationSemantics:
    def test_dry_run_mutates_nothing(self, rig):
        wt = rig.worktree(rig.root / "eligible", detach=True)
        before = rig.worktrees()
        run = run_retire(rig, "--dry-run")
        assert run.rc == 0
        assert retired_paths(run) == set()
        assert wt.exists() and rig.is_registered(wt)
        assert len(rig.worktrees()) == len(before)
        assert run.receipt.get("retired") == []

    def test_execute_removes_only_proven_trees(self, rig):
        eligible = rig.worktree(rig.root / "eligible", detach=True)
        dirty = rig.worktree(rig.root / "dirty", branch="feature/dirty", commit="d")
        (dirty / "untracked.txt").write_text("x\n", encoding="utf-8")
        unpushed = rig.worktree(rig.root / "unpushed", branch="feature/unpushed", commit="u")
        base = rig.worktree(rig.root / "ensemble-src-wt-keep-base", detach=True)
        stage_keep = rig.worktree(rig.root / "wt-stage-v0.32.38", detach=True)
        protected = rig.worktree(rig.root / "protected", detach=True)

        run = run_retire(
            rig, "--execute", "--protect", protected,
            "--current", "v0.32.38", "--rollback", "v0.32.35",
        )
        assert run.rc == 0, run.stderr
        assert _norm(eligible) in retired_paths(run)
        assert not eligible.exists()
        for wt in (dirty, unpushed, base, stage_keep, protected):
            assert wt.exists(), f"{wt} must survive"
            assert rig.is_registered(wt), f"{wt} must still be registered"
        assert retired_paths(run) == {_norm(eligible)}, retired_paths(run)

    def test_removal_is_plain_worktree_remove(self, rig):
        wt = rig.worktree(rig.root / "gone", detach=True)
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        entry = retired_entry(run, wt)
        assert entry, "the retired tree must appear in retired[]"
        command = str(entry.get("command", ""))
        # M2-2: the honest exact form is `git -C <repo> worktree remove <path>`;
        # the global `-C <repo>` prefix is optional, nothing else is.
        assert re.fullmatch(r"git(?:\s+-C\s+\S+)?\s+worktree\s+remove\s+\S+", command.strip()), (
            f"the removal command must be plain `git [-C <repo>] worktree remove <path>`, got {command!r}"
        )
        assert "--force" not in command, command
        assert "rm -rf" not in command, command
        assert "prune" not in command.lower(), command
        assert "stash" not in command.lower(), command

    def test_manifest_replaces_payload_is_written_and_matches(self, rig):
        wt = rig.worktree(rig.root / "gone", detach=True)
        head = rig.git("rev-parse", "HEAD", cwd=wt).stdout.strip()
        tree_sha = rig.git("rev-parse", "HEAD^{tree}", cwd=wt).stdout.strip()
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        manifest = run.receipt["manifest"]
        manifest_path = Path(manifest["path"])
        assert manifest_path.is_file(), f"manifest missing: {manifest_path}"
        payload = _read_json(manifest_path)
        assert payload is not None, "manifest must be JSON"
        entry = _find_path_entry(payload, wt)
        assert entry, f"manifest carries no entry for {wt}: {payload}"
        assert entry.get("head") == head
        assert entry.get("tree_sha") == tree_sha
        assert entry.get("removed_at")
        assert int(entry.get("real_bytes", -1)) >= 0
        assert int(entry.get("apparent_bytes", -1)) >= 0
        entries = manifest.get("entries")
        if isinstance(entries, int):
            assert entries == 1, entries

    def test_archive_mode_is_manifest_replaces_payload(self, rig):
        rig.worktree(rig.root / "gone", detach=True)
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        assert run.receipt["archive_mode"] == "manifest-replaces-payload"


def _find_path_entry(payload, path):
    """Walk a manifest payload (list, dict keyed by path, or {'entries': [...]})."""
    target = _norm(path)
    stack = [payload]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if node.get("path") and _norm(node["path"]) == target:
                return node
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return None


# ===========================================================================
# 10. Measurement + positive control + interval
# ===========================================================================


class TestMeasurement:
    def test_df_and_bytes_freed_are_consistent(self, rig):
        rig.add_sparse_file(size=8 * 1024 * 1024)
        rig.worktree(rig.root / "gone", detach=True)
        run = run_retire(rig, "--execute")
        assert run.rc == 0
        receipt = run.receipt
        before, after = receipt["df_before"], receipt["df_after"]
        assert receipt["bytes_freed_df"] == before["used"] - after["used"], (
            "bytes_freed_df must be the df delta, never manifest arithmetic"
        )

    def test_apparent_vs_real_bytes_are_labelled(self, rig):
        # An IGNORED sparse file: the tree stays clean ("ignored does not
        # count") and `git status` never reads it — a status read would
        # de-sparsify a TRACKED sparse file and erase the apparent/real gap.
        rig.ignore("*.bin")
        wt = rig.worktree(rig.root / "gone", detach=True)
        rig.sparse(wt, "sparse.bin", 64 * 1024 * 1024)
        assert rig.git("status", "--porcelain", cwd=wt).stdout.strip() == ""

        run = run_retire(rig, "--execute")
        assert run.rc == 0
        entry = retired_entry(run, wt)
        assert entry, "the tree must be retired"
        apparent = int(entry["apparent_bytes"])
        real = int(entry["real_bytes"])
        assert apparent > real, (
            f"a 64 MiB sparse file must label APPARENT above REAL: apparent={apparent} real={real}"
        )
        assert real >= 0 and apparent >= 0

    def test_interval_math_is_internally_consistent(self, rig):
        rig.worktree(rig.root / "cand", detach=True)
        run = run_retire(rig)
        assert run.rc == 0
        interval = run.receipt["interval"]
        assert INTERVAL_KEYS <= set(interval), interval
        ladder = [0.90, 0.95, 0.96, 0.97, 0.98, 0.99, 1.00]
        ratio = run.receipt["df_after"]["used"] / run.receipt["df_after"]["size"]
        assert any(abs(float(interval["threshold_ratio"]) - t) < 1e-9 for t in ladder), interval
        above = [t for t in ladder if t > ratio]
        expected = min(above) if above else 1.00
        assert abs(float(interval["threshold_ratio"]) - expected) < 1e-9, interval

        used_after = run.receipt["df_after"]["used"]
        size_after = run.receipt["df_after"]["size"]
        expected_bytes = expected * size_after - used_after
        if expected_bytes > 0:
            assert float(interval["bytes_to_threshold"]) == pytest.approx(expected_bytes, rel=0.01, abs=1), interval
        else:
            assert float(interval["bytes_to_threshold"]) <= 0, interval

        creations = float(interval["creations_per_day"])
        avg = float(interval["avg_tree_real_bytes"])
        days = interval["days"]
        if isinstance(days, (int, float)):
            if creations > 0 and avg > 0:
                assert float(days) == pytest.approx(
                    float(interval["bytes_to_threshold"]) / (creations * avg), rel=0.05
                ), interval
            assert float(interval["weeks"]) == pytest.approx(float(days) / 7.0, rel=0.05), interval
            months = float(interval["months"])
            if months > 0:
                assert 28.0 <= float(days) / months <= 31.0, interval
        else:
            assert "unbounded" in str(days).lower(), interval

        assert "dir-mtime" in json.dumps(run.receipt, ensure_ascii=False).lower(), (
            "creations_per_day must be labelled a dir-mtime proxy"
        )
        # SPEC AMENDMENT 1: the growth model is the worktree-class pump ONLY
        assumptions = json.dumps(interval["assumptions"], ensure_ascii=False).lower()
        assert "worktree-class pump only" in assumptions, (
            f"interval.assumptions must state the pump-only growth model, got {interval['assumptions']}"
        )

    def test_positive_control_is_recorded(self, rig):
        rig.worktree(rig.root / "cand", detach=True)
        run = run_retire(rig)
        assert run.rc == 0, f"a positive-control failure must exit 2; got {run.rc}"
        pc = run.receipt["positive_control"]
        legs = _pc_legs(pc)
        assert PC_REQUIRED_LEGS <= set(legs), (
            f"positive_control must report classifier + du + df legs, got {pc}"
        )
        for leg, (key, value) in legs.items():
            assert value not in (None, False, 0, "", "fail", "FAIL", "failed"), (leg, key, value, pc)
        # the du leg is a KNOWN-SIZE-PATH control: a synthetic file of exactly M bytes
        blob = json.dumps(pc, ensure_ascii=False).lower()
        assert "du" in blob, pc
        assert ("4096" in blob) or ("block" in blob) or ("known" in blob), (
            f"the du leg must name its known-size-path block tolerance: {pc}"
        )

    def test_hardlink_residual_is_rendered_and_never_forced_to_balance(self, rig):
        """SPEC AMENDMENT 1 — two trees sharing a hardlinked file.

        Per-tree ``real_bytes`` double-counts the shared inode, so the sum
        MUST exceed the deduped fleet figure; the residual is the exact
        difference and is rendered in the markdown receipt (never forced to
        balance by fudging a per-tree number).
        """
        rig.add_file("payload.bin", size=8 * 1024 * 1024)
        tree_a = rig.worktree(rig.root / "hl-a", detach=True)
        tree_b = rig.worktree(rig.root / "hl-b", detach=True)
        os.unlink(tree_b / "payload.bin")
        os.link(tree_a / "payload.bin", tree_b / "payload.bin")
        assert rig.git("status", "--porcelain", cwd=tree_a).stdout.strip() == ""
        assert rig.git("status", "--porcelain", cwd=tree_b).stdout.strip() == ""

        run = run_retire(rig, "--execute")
        assert run.rc == 0
        census = run.receipt["census"]
        per_tree = int(census["per_tree_sum_real_bytes"])
        fleet = int(census["fleet_real_bytes_deduped"])
        residual = int(census["hardlink_residual_bytes"])
        assert per_tree > fleet, (
            f"a shared hardlink must make the per-tree sum exceed the deduped fleet: "
            f"per_tree={per_tree} fleet={fleet}"
        )
        assert residual == per_tree - fleet, (
            f"hardlink_residual_bytes must be the exact difference: residual={residual} "
            f"per_tree-fleet={per_tree - fleet}"
        )
        assert run.receipt_md is not None
        markdown = run.receipt_md.read_text(encoding="utf-8")
        assert "hardlink" in markdown.lower(), "the .md receipt must render the hardlink residual"
        assert str(residual) in markdown, (
            f"the residual value {residual} must be rendered verbatim in the .md receipt"
        )


# ===========================================================================
# 11. Process occupancy gate (SPEC AMENDMENT 2)
# ===========================================================================


def _md_legs(text: str) -> list[str]:
    """Split a markdown receipt into its leg blocks (header included)."""
    chunks = [c for c in re.split(r"(?m)(?=^===== )", text) if c.strip()]
    return [c for c in chunks if re.match(r"===== (?:READ-ONLY|MUTATING) LEG ", c)]


class TestProcessOccupancy:
    def test_default_real_proc_root_run_completes(self, rig):
        """The DEFAULT (no WORKTREE_RETIRE_PROC_ROOT) path must complete.

        A real /proc on a multi-user host may yield a partial census (other
        users' ``cwd`` entries are unreadable) — blocks are a NORMAL outcome,
        so the contract asserted here is "completes, exit 0, every candidate
        carries a well-formed held verdict", never "nothing is held".
        """
        rig.worktree(rig.root / "cand", detach=True)
        run = run_retire(rig, env_extra={PROC_ROOT_ENV: None})
        assert run.rc == 0, run.stderr
        assert run.receipt.get("candidates"), "the census must still enumerate candidates"
        for cand in run.receipt["candidates"]:
            assert cand["held"]["verdict"] in HELD_VERDICTS, cand

    def test_unheld_merged_clean_worktree_retires(self, rig):
        wt = rig.worktree(rig.root / "cand", detach=True)
        elsewhere = rig.root / "elsewhere"
        elsewhere.mkdir(exist_ok=True)
        proc = fake_proc(rig.root / "fake-proc", {900001: elsewhere})
        run = run_retire(rig, "--execute", env_extra={PROC_ROOT_ENV: str(proc)})
        assert run.rc == 0, run.stderr
        assert _norm(wt) in retired_paths(run), (
            f"an UNHELD merged+clean tree must RETIRE\n{json.dumps(run.receipt, indent=2)[:4000]}"
        )
        assert candidate(run, wt)["held"]["verdict"] == "unheld"
        assert candidate(run, wt)["held"]["pids"] == []

    def test_held_by_live_process_blocks(self, rig):
        wt = rig.worktree(rig.root / "cand", detach=True)
        proc = fake_proc(rig.root / "fake-proc", {900002: wt})
        run = run_retire(rig, "--execute", env_extra={PROC_ROOT_ENV: str(proc)})
        assert run.rc == 0, run.stderr
        assert_not_retired(run, wt)
        assert _norm(wt) in blocked_paths(run), (
            f"a live holder must BLOCK\n{json.dumps(run.receipt, indent=2)[:4000]}"
        )
        blob = " ".join(blocked_reasons(run, wt)).lower()
        assert "held-by-live-process" in blob, blob
        held = candidate(run, wt)["held"]
        assert held["verdict"] == "held", held
        assert "900002" in [str(p) for p in held["pids"]], held

    def test_partial_process_census_blocks(self, rig):
        require_non_root()
        wt = rig.worktree(rig.root / "cand", detach=True)
        proc = fake_proc(rig.root / "fake-proc", {}, partial_pids=(900003,))
        # a FAILING lsof fallback keeps the census partial (auto source)
        lsof = fake_lsof(rig, "", rc=1)
        run = run_retire(
            rig, "--execute",
            env_extra={PROC_ROOT_ENV: str(proc), LSOF_ENV: str(lsof)},
        )
        assert run.rc == 0, run.stderr
        assert_not_retired(run, wt)
        assert _norm(wt) in blocked_paths(run), (
            f"a PARTIAL census must BLOCK\n{json.dumps(run.receipt, indent=2)[:4000]}"
        )
        blob = " ".join(blocked_reasons(run, wt)).lower()
        assert "process-census-incomplete" in blob, blob
        assert candidate(run, wt)["held"]["verdict"] == "unknown", candidate(run, wt)["held"]

    def test_occupancy_gate_applies_to_rule_b_rule_c_and_base_optin(self, rig):
        abandoned = rig.worktree(rig.root / "old", branch="feature/old", commit="o", push=True)
        age_tree(abandoned, 8)
        stage = rig.worktree(rig.root / "wt-stage-v0.32.10", detach=True)
        base = rig.worktree(rig.root / "ensemble-src-wt-foo-base", detach=True)
        proc = fake_proc(
            rig.root / "fake-proc", {900010: abandoned, 900011: stage, 900012: base}
        )
        run = run_retire(
            rig, "--execute", "--retire-base-class",
            "--current", "v0.32.38", "--rollback", "v0.32.35",
            env_extra={PROC_ROOT_ENV: str(proc)},
        )
        assert run.rc == 0, run.stderr
        for wt in (abandoned, stage, base):
            assert_not_retired(run, wt)
            assert _norm(wt) in blocked_paths(run), (
                f"{wt} is otherwise RETIRE-eligible but held — it must BLOCK\n"
                f"{json.dumps(run.receipt, indent=2)[:4000]}"
            )
            assert "held-by-live-process" in " ".join(blocked_reasons(run, wt)).lower()

    def test_never_selectable_classes_stay_blocked_regardless_of_occupancy(self, rig):
        scripts_pin = rig.worktree(rig.root / "ensemble-src-wt-scripts-pin", detach=True)
        locked = rig.worktree(rig.root / "locked", detach=True)
        rig.git("worktree", "lock", str(locked))
        protected = rig.worktree(rig.root / "protected", detach=True)
        proc = fake_proc(
            rig.root / "fake-proc",
            {900020: scripts_pin, 900021: locked, 900022: protected},
        )
        run = run_retire(
            rig, "--execute", "--protect", protected, "--retire-base-class",
            env_extra={PROC_ROOT_ENV: str(proc)},
        )
        assert run.rc == 0, run.stderr
        for wt in (scripts_pin, locked, protected):
            assert_not_retired(run, wt)
            assert _norm(wt) in blocked_paths(run) | reported_paths(run), (
                f"{wt} is never selectable — the occupancy gate must not change that\n"
                f"{json.dumps(run.receipt, indent=2)[:4000]}"
            )

    def test_process_occupancy_scan_leg_in_markdown_receipt(self, rig):
        rig.worktree(rig.root / "cand", detach=True)
        elsewhere = rig.root / "elsewhere"
        elsewhere.mkdir(exist_ok=True)
        proc = fake_proc(rig.root / "fake-proc", {900030: elsewhere})
        run = run_retire(rig, env_extra={PROC_ROOT_ENV: str(proc)})
        assert run.rc == 0
        assert run.receipt_md is not None
        text = run.receipt_md.read_text(encoding="utf-8")
        legs = [
            leg for leg in _md_legs(text)
            if re.search(r"(?i)occup|process|held", leg.splitlines()[0])
        ]
        assert legs, "no READ-ONLY occupancy-census leg in the markdown receipt:\n" + text
        leg = legs[0]
        lines = leg.splitlines()
        assert any(line.startswith("command: ") and line.strip() != "command:" for line in lines), (
            "the occupancy leg must carry its command line:\n" + leg
        )
        body = [
            line for line in lines[1:]
            if line.strip() and not line.startswith("command:") and not re.search(r"exit=\d+\s*$", line)
        ]
        assert body, "the occupancy leg must carry captured output:\n" + leg
        assert re.search(r"(?m)exit=\d+\s*$", leg), "the occupancy leg must carry its exit line:\n" + leg

    def test_process_occupancy_scan_is_built_once_per_run(self, rig):
        tree_a = rig.worktree(rig.root / "tree-a", detach=True)
        tree_b = rig.worktree(rig.root / "tree-b", detach=True)
        outside = rig.root / "outside"
        outside.mkdir(exist_ok=True)
        proc = fake_proc(rig.root / "fake-proc", {900040: tree_a, 900041: outside})
        run = run_retire(rig, env_extra={PROC_ROOT_ENV: str(proc)})
        assert run.rc == 0

        blob = json.dumps(run.receipt)
        if run.receipt_md is not None:
            blob += "\n" + run.receipt_md.read_text(encoding="utf-8")
        match = re.search(
            r"(?i)(?:process|occupancy)[^\"\n]{0,60}?(?:scan|scans|scan_count)[^0-9\n]{0,20}(\d+)",
            blob,
        )
        if match:
            assert int(match.group(1)) == 1, "the occupancy scan must be built ONCE per run"

        # Fallback proof: ONE shared scan maps every injected pid to exactly
        # the tree it sits in — a pid inside tree A never marks tree B held,
        # and a pid outside every tree is named by no candidate.
        assert candidate(run, tree_a)["held"]["verdict"] == "held"
        assert "900040" in [str(p) for p in candidate(run, tree_a)["held"]["pids"]]
        assert candidate(run, tree_b)["held"]["verdict"] == "unheld"
        assert candidate(run, tree_b)["held"]["pids"] == []
        for cand in run.receipt["candidates"]:
            pids = [str(p) for p in cand.get("held", {}).get("pids", [])]
            assert "900041" not in pids, cand


# ===========================================================================
# 12. Occupancy completeness fallback (SPEC AMENDMENT 3)
# ===========================================================================


class TestOccupancyFallback:
    def _outside(self, rig) -> Path:
        outside = rig.root / "outside"
        outside.mkdir(exist_ok=True)
        return outside

    def test_auto_lsof_fallback_completes_a_partial_proc_census(self, rig):
        require_non_root()
        wt = rig.worktree(rig.root / "cand", detach=True)
        outside = self._outside(rig)
        proc = fake_proc(rig.root / "fake-proc", {}, partial_pids=(900050,))
        lsof = fake_lsof(rig, f"p900050\nn{outside}\n")
        run = run_retire(
            rig, "--execute", "--occupancy-source", "auto",
            env_extra={PROC_ROOT_ENV: str(proc), LSOF_ENV: str(lsof)},
        )
        assert run.rc == 0, run.stderr
        assert _norm(wt) in retired_paths(run), (
            f"a complete merged census (proc + lsof) must RETIRE\n"
            f"{json.dumps(run.receipt, indent=2)[:4000]}"
        )
        occ = run.receipt["census"]["occupancy"]
        assert occ["complete"] is True, occ
        assert occ["lsof_used"] is True, occ
        # M2-4: proc_readable is an INT COUNT (readable rows), never a bool.
        assert int(occ["proc_readable"]) == 0, occ
        if int(occ["proc_present"] or 0):
            assert int(occ["proc_readable"]) < int(occ["proc_present"]), occ
        assert not occ["unreadable_after_merge"], occ
        assert "lsof" in str(occ["source_used"]).lower(), occ

    def test_both_sources_partial_blocks(self, rig):
        require_non_root()
        wt = rig.worktree(rig.root / "cand", detach=True)
        proc = fake_proc(rig.root / "fake-proc", {}, partial_pids=(900051,))
        lsof = fake_lsof(rig, "", rc=1)
        run = run_retire(
            rig, "--execute", "--occupancy-source", "auto",
            env_extra={PROC_ROOT_ENV: str(proc), LSOF_ENV: str(lsof)},
        )
        assert run.rc == 0, run.stderr
        assert_not_retired(run, wt)
        assert _norm(wt) in blocked_paths(run), (
            f"when BOTH sources are partial the candidate must BLOCK\n"
            f"{json.dumps(run.receipt, indent=2)[:4000]}"
        )
        assert "process-census-incomplete" in " ".join(blocked_reasons(run, wt)).lower()
        occ = run.receipt["census"]["occupancy"]
        assert occ["complete"] is False, occ
        assert occ["unreadable_after_merge"], occ

    def test_occupancy_source_proc_does_not_fall_back(self, rig):
        require_non_root()
        wt = rig.worktree(rig.root / "cand", detach=True)
        outside = self._outside(rig)
        proc = fake_proc(rig.root / "fake-proc", {}, partial_pids=(900052,))
        # lsof COULD complete it, but --occupancy-source proc forbids the fallback
        lsof = fake_lsof(rig, f"p900052\nn{outside}\n")
        run = run_retire(
            rig, "--execute", "--occupancy-source", "proc",
            env_extra={PROC_ROOT_ENV: str(proc), LSOF_ENV: str(lsof)},
        )
        assert run.rc == 0, run.stderr
        assert_not_retired(run, wt)
        assert _norm(wt) in blocked_paths(run)
        assert "process-census-incomplete" in " ".join(blocked_reasons(run, wt)).lower()
        assert run.receipt["census"]["occupancy"]["lsof_used"] is False

    def test_occupancy_source_lsof_completes(self, rig):
        wt = rig.worktree(rig.root / "cand", detach=True)
        outside = self._outside(rig)
        lsof = fake_lsof(rig, f"p900080\nn{outside}\n")
        run = run_retire(
            rig, "--execute", "--occupancy-source", "lsof",
            env_extra={LSOF_ENV: str(lsof)},
        )
        assert run.rc == 0, run.stderr
        assert _norm(wt) in retired_paths(run), (
            f"--occupancy-source lsof with a complete census must RETIRE\n"
            f"{json.dumps(run.receipt, indent=2)[:4000]}"
        )
        occ = run.receipt["census"]["occupancy"]
        assert occ["complete"] is True and occ["lsof_used"] is True, occ

    def test_occupancy_census_file_complete_retires(self, rig):
        wt = rig.worktree(rig.root / "cand", detach=True)
        outside = self._outside(rig)
        census_file = rig.root / "census.tsv"
        census_file.write_text(f"900060\t{outside}\n", encoding="utf-8")
        proc = fake_proc(rig.root / "fake-proc", {}, partial_pids=(900060,))
        run = run_retire(
            rig, "--execute", "--occupancy-source", "file",
            "--occupancy-census", census_file,
            env_extra={PROC_ROOT_ENV: str(proc)},
        )
        assert run.rc == 0, run.stderr
        assert _norm(wt) in retired_paths(run), (
            f"a complete --occupancy-census file must RETIRE\n"
            f"{json.dumps(run.receipt, indent=2)[:4000]}"
        )
        occ = run.receipt["census"]["occupancy"]
        assert occ["complete"] is True, occ
        assert "file" in str(occ["source_used"]).lower(), occ

    def test_occupancy_census_file_accepts_lsof_format(self, rig):
        wt = rig.worktree(rig.root / "cand", detach=True)
        outside = self._outside(rig)
        census_file = rig.root / "census.lsof"
        census_file.write_text(f"p900062\nn{outside}\n", encoding="utf-8")
        run = run_retire(
            rig, "--execute", "--occupancy-source", "file",
            "--occupancy-census", census_file,
            env_extra={PROC_ROOT_ENV: str(fake_proc(rig.root / "fake-proc", {}))},
        )
        assert run.rc == 0, run.stderr
        assert _norm(wt) in retired_paths(run), (
            f"the census FILE must accept lsof -Fpn p/n pairs\n"
            f"{json.dumps(run.receipt, indent=2)[:4000]}"
        )

    def test_occupancy_census_file_holder_blocks(self, rig):
        wt = rig.worktree(rig.root / "cand", detach=True)
        census_file = rig.root / "census-holder.tsv"
        census_file.write_text(f"900061\t{wt}\n", encoding="utf-8")
        run = run_retire(
            rig, "--execute", "--occupancy-source", "file",
            "--occupancy-census", census_file,
            env_extra={PROC_ROOT_ENV: str(fake_proc(rig.root / "fake-proc", {}))},
        )
        assert run.rc == 0, run.stderr
        assert_not_retired(run, wt)
        assert _norm(wt) in blocked_paths(run), (
            f"a census FILE naming a cwd inside the tree must BLOCK\n"
            f"{json.dumps(run.receipt, indent=2)[:4000]}"
        )
        assert "held-by-live-process" in " ".join(blocked_reasons(run, wt)).lower()
        held = candidate(run, wt)["held"]
        assert held["verdict"] == "held", held
        assert "900061" in [str(p) for p in held["pids"]], held

    def test_report_only_classes_stay_report_under_a_partial_census(self, rig):
        require_non_root()
        base = rig.worktree(rig.root / "ensemble-src-wt-foo-base", detach=True)
        stage_keep = rig.worktree(rig.root / "wt-stage-v0.32.38", detach=True)
        proc = fake_proc(rig.root / "fake-proc", {}, partial_pids=(900070,))
        lsof = fake_lsof(rig, "", rc=1)  # keep the census PARTIAL
        run = run_retire(
            rig, "--execute", "--current", "v0.32.38", "--rollback", "v0.32.35",
            env_extra={PROC_ROOT_ENV: str(proc), LSOF_ENV: str(lsof)},
        )
        assert run.rc == 0, run.stderr
        assert run.receipt["census"]["occupancy"]["complete"] is False
        for wt in (base, stage_keep):
            assert_not_retired(run, wt)
            assert _norm(wt) in reported_paths(run), (
                f"{wt} is report-only — a partial census must REPORT it, never BLOCK it\n"
                f"{json.dumps(run.receipt, indent=2)[:4000]}"
            )
            assert _norm(wt) not in blocked_paths(run)
            assert candidate(run, wt)["held"]["verdict"] == "unknown", candidate(run, wt)["held"]


# ===========================================================================
# 13. Optional real-repo canary (read-only, opt-in)
# ===========================================================================


@pytest.mark.skipif(
    not os.environ.get(CANARY),
    reason=f"opt-in read-only canary; set {CANARY}=1 to run it against /home/nea/ensemble-src",
)
@pytest.mark.timeout(900)
def test_optional_real_repo_dry_run_canary(scratch_root):
    """ONE read-only dry-run against the real repo: exit 0, nothing removed."""
    real_repo = Path("/home/nea/ensemble-src")
    if not real_repo.is_dir():
        pytest.skip("/home/nea/ensemble-src is not present on this host")

    def count() -> int:
        proc = subprocess.run(
            ["git", "-C", str(real_repo), "worktree", "list", "--porcelain"],
            capture_output=True, text=True, timeout=120,
        )
        return sum(1 for line in proc.stdout.splitlines() if line.startswith("worktree "))

    before = count()
    receipt_dir = scratch_root / "receipts-canary"
    proc = subprocess.run(
        [
            PY, str(SCRIPT),
            "--repo", str(real_repo),
            "--receipt-dir", str(receipt_dir),
            "--json",
            "--no-fetch",  # a fetch would mutate the real repo's remote-tracking refs
        ],
        capture_output=True, text=True, timeout=840,
    )
    assert proc.returncode == 0, f"real-repo dry-run must exit 0\n{proc.stdout[-4000:]}\n{proc.stderr[-4000:]}"
    receipt, _ = _extract_json(proc.stdout)
    assert receipt, "the real-repo canary must print a JSON receipt"
    assert "dry" in str(receipt.get("mode", "")).lower()
    assert receipt.get("retired") == [], receipt.get("retired")
    assert count() == before, "the read-only canary must not change the registration count"


# ===========================================================================
# 14. The df measurement control — the cure, and its non-vacuity
# ===========================================================================
#
# The cure is PROVED, not asserted:
#   * POSITIVE leg — the receipt must show the control RAN and PASSED with a
#     real rise (>= the 32 MiB threshold), not a silently skipped leg.
#   * NEGATIVE leg — the threshold is raised IN MEMORY ONLY and the control
#     must go RED: a control that cannot fail is a vacuous control.
#   * MASKING legs — a child that performs a 64 MiB write+delete cycle on the
#     measured filesystem MUST be able to collapse the rise (the hazard is
#     real), and a writer that takes the SAME lock as a sibling worker MUST
#     be unable to overlap the shipped measurement window (the cure holds).


def _load_instrument():
    """Import the instrument IN-PROCESS (no file on disk is touched).

    The suite drives the instrument through the CLI, but the measurement
    control must be provable from the inside as well: the negative leg needs
    the threshold raised IN MEMORY ONLY, and the hazard leg needs the exact
    moment of the control's before->after-write window.  Both act on an
    imported module object — ``scripts/maintenance/worktree_retire.py`` is
    never modified.
    """
    spec = importlib.util.spec_from_file_location(
        "wr_instrument_inprocess", str(SCRIPT)
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _wait_for(path: Path, timeout: float = 60.0) -> bool:
    """Poll for ``path`` to appear; returns False on timeout."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return True
        time.sleep(0.02)
    return path.exists()


def _read_byte(fd: int, timeout: float = 60.0) -> bytes:
    """Read exactly one byte from ``fd`` with a deadline (never hangs)."""
    ready, _, _ = select.select([fd], [], [], timeout)
    if not ready:
        return b""
    return os.read(fd, 1)


#: A child that performs a 64 MiB write+delete cycle on the measured
#: filesystem and can be told WHEN to delete.  The delete is the half that
#: masks a sibling's measurement: a sibling's WRITE lands before this
#: control's before-snapshot and its DELETE lands inside the
#: before->after-write window, so the counter returns to baseline while the
#: control's own 64 MiB is still on disk.
ROGUE_WRITER = (
    "import os, sys\n"
    "mask, go_read, done_write, size = (\n"
    "    sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]))\n"
    "with open(mask, 'wb') as fh:\n"
    "    fh.write(b'\\0' * size)\n"
    "os.read(go_read, 1)\n"
    "os.unlink(mask)\n"
    "os.write(done_write, b'x')\n"
)

#: A child that takes the SAME measurement lock a sibling worker would take
#: before it performs its write+delete cycle.
LOCKED_WRITER = (
    "import fcntl, os, sys\n"
    "lock_path, marker_dir, mask_path, size = (\n"
    "    sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]))\n"
    "open(os.path.join(marker_dir, 'attempting'), 'w').close()\n"
    "fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)\n"
    "fcntl.flock(fd, fcntl.LOCK_EX)\n"
    "open(os.path.join(marker_dir, 'masked'), 'w').close()\n"
    "with open(mask_path, 'wb') as fh:\n"
    "    fh.write(b'\\0' * size)\n"
    "os.unlink(mask_path)\n"
    "fcntl.flock(fd, fcntl.LOCK_UN)\n"
    "os.close(fd)\n"
)


class TestMeasurementControlCure:
    """The df positive control: the shipped cure, and its non-vacuity."""

    def test_positive_control_measurement_leg_ran_and_really_rose(self, rig):
        """POSITIVE leg: the control ran, passed, and the rise is real."""
        run = run_retire(rig)
        assert run.rc == 0, run.stderr
        control = run.receipt["positive_control"]
        assert control["measurement"] == "pass", control
        detail = control["detail"]["measurement"]
        assert detail["write_ok"] is True, detail
        assert detail["delete_ok"] is True, detail
        assert detail["rise_required_bytes"] == 32 * 1024 * 1024, detail
        assert detail["rise_bytes"] >= detail["rise_required_bytes"], (
            f"the control must really rise by >= 32 MiB: {detail}"
        )
        assert detail["return_tolerance_bytes"] == 64 * 1024 * 1024, detail
        assert detail["return_delta_bytes"] <= detail["return_tolerance_bytes"], detail

    def test_measurement_gate_is_live_with_the_threshold_raised_in_memory(self, scratch_root):
        """NEGATIVE leg: the measurement gate can still go RED."""
        module = _load_instrument()
        receipt_dir = scratch_root / "negative-control"
        receipt_dir.mkdir(parents=True, exist_ok=True)
        original = module.CONTROL_DF_RISE_BYTES
        window = _measurement_window(receipt_dir)
        window.acquire()
        try:
            module.CONTROL_DF_RISE_BYTES = 1 << 40  # IN MEMORY ONLY
            ok, detail = module.measurement_positive_control(str(receipt_dir))
        finally:
            module.CONTROL_DF_RISE_BYTES = original
            window.release()
        assert ok is False, f"a 1 TiB threshold cannot pass: {detail}"
        assert detail["write_ok"] is False, detail
        assert detail["rise_required_bytes"] == 1 << 40, detail
        assert detail["rise_bytes"] < (1 << 40), detail
        leftovers = [
            p.name
            for p in receipt_dir.iterdir()
            if p.name.startswith(".worktree-retire-positive-control-")
        ]
        assert not leftovers, f"the control must clean up after itself: {leftovers}"

    def test_a_concurrent_write_delete_cycle_collapses_the_rise(self, scratch_root):
        """MASKING leg: the hazard is REAL — the RED the old code suffered."""
        module = _load_instrument()
        receipt_dir = scratch_root / "hazard-receipt"
        receipt_dir.mkdir(parents=True, exist_ok=True)
        mask = scratch_root / "sibling-mask.bin"
        write_bytes = int(module.CONTROL_DF_WRITE_BYTES)

        # 1. the SAME measurement, alone: the rise is the full 64 MiB.
        window = _measurement_window(receipt_dir)
        window.acquire()
        try:
            alone_ok, alone = module.measurement_positive_control(str(receipt_dir))
        finally:
            window.release()
        assert alone_ok is True, alone
        assert alone["rise_bytes"] >= alone["rise_required_bytes"], alone

        # 2. the SAME measurement with a sibling's delete inside the window.
        go_read, go_write = os.pipe()
        done_read, done_write = os.pipe()
        child = subprocess.Popen(
            [
                PY, "-c", ROGUE_WRITER,
                str(mask), str(go_read), str(done_write), str(write_bytes),
            ],
            pass_fds=(go_read, done_write),
        )
        try:
            deadline = time.monotonic() + 60
            while not (
                mask.exists() and mask.stat().st_size == write_bytes
            ):
                assert time.monotonic() < deadline, (
                    "the sibling writer never landed its 64 MiB on the measured filesystem"
                )
                time.sleep(0.02)
            original_df_snapshot = module.df_snapshot
            armed = {"yes": True}

            def hooked(path):
                snapshot = original_df_snapshot(path)
                if armed["yes"]:
                    # the FIRST snapshot is the control's "before" — release the
                    # sibling's delete exactly inside the measurement window.
                    armed["yes"] = False
                    os.write(go_write, b"x")
                    assert _read_byte(done_read) == b"x", (
                        "the sibling writer never released its mask"
                    )
                return snapshot

            module.df_snapshot = hooked
            window.acquire()
            try:
                masked_ok, masked = module.measurement_positive_control(
                    str(receipt_dir)
                )
            finally:
                module.df_snapshot = original_df_snapshot
                window.release()
        finally:
            for fd in (go_write, done_read):
                try:
                    os.close(fd)
                except OSError:
                    pass
            try:
                child.wait(timeout=60)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=30)
            for fd in (go_read, done_write):
                try:
                    os.close(fd)
                except OSError:
                    pass

        assert masked_ok is False, (
            f"a sibling's delete inside the window MUST collapse the control: {masked}"
        )
        assert masked["write_ok"] is False, masked
        assert masked["rise_bytes"] < masked["rise_required_bytes"], masked
        assert masked["rise_bytes"] < alone["rise_bytes"], (
            f"the sibling's delete must collapse the rise: alone={alone} masked={masked}"
        )

    def test_a_lock_taking_writer_cannot_overlap_the_shipped_window(self, rig, scratch_root):
        """EXCLUSION leg: the shipped window excludes a lock-taking writer."""
        receipt_dir = rig.root / "receipts-exclusion"
        receipt_dir.mkdir(parents=True, exist_ok=True)
        marker_dir = scratch_root / "exclusion-markers"
        marker_dir.mkdir(parents=True, exist_ok=True)
        mask = scratch_root / "exclusion-mask.bin"

        window = _measurement_window(receipt_dir)
        assert window.path is not None, (
            "no shared lock file could be derived for the measured filesystem — "
            "the exclusion leg would be vacuous"
        )
        window.acquire()
        child = subprocess.Popen(
            [
                PY, "-c", LOCKED_WRITER,
                str(window.path), str(marker_dir), str(mask),
                str(64 * 1024 * 1024),
            ],
        )
        try:
            assert _wait_for(marker_dir / "attempting"), (
                "the lock-taking writer never started"
            )
            assert not (marker_dir / "masked").exists(), (
                "the writer masked the measurement before the window was taken"
            )
            run = run_retire(rig, receipt_dir=receipt_dir)
            assert run.rc == 0, run.stderr
            control = run.receipt["positive_control"]
            assert control["measurement"] == "pass", control
            detail = control["detail"]["measurement"]
            assert detail["write_ok"] is True, detail
            assert detail["rise_bytes"] >= detail["rise_required_bytes"], (
                f"the shipped window must still measure a real rise: {detail}"
            )
            assert not (marker_dir / "masked").exists(), (
                "a lock-taking writer overlapped the shipped measurement window"
            )
        finally:
            window.release()
            try:
                child.wait(timeout=120)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=30)
        # the writer proceeds ONLY after the window is released
        assert _wait_for(marker_dir / "masked"), (
            "the lock-taking writer never acquired the window after the release"
        )


# ---------------------------------------------------------------------------
# Compact stage-tag version parse (m1-python-site)
# ---------------------------------------------------------------------------


def test_compact_stage_tag_parses_to_its_dotted_tuple():
    module = _load_instrument()
    assert module.parse_version("v032143") == (0, 32, 143)
    for tag, expected in (
        ("v032143", (0, 32, 143)),
        ("v032144", (0, 32, 144)),
        ("v032145", (0, 32, 145)),
        ("v032146", (0, 32, 146)),
        ("v032147", (0, 32, 147)),
    ):
        assert module.parse_version(tag) == expected, (tag, module.parse_version(tag))
    assert module.parse_version("v032143") == module.parse_version("v0.32.143")


def test_dotted_and_bare_versions_parse_unchanged():
    module = _load_instrument()
    assert module.parse_version("v0.32.143") == (0, 32, 143)
    assert module.parse_version("v0.33.7") == (0, 33, 7)
    assert module.parse_version("v0.33") == (0, 33)
    assert module.parse_version("0.33.7") == (0, 33, 7)


def test_newer_dotted_tag_still_reads_newer():
    module = _load_instrument()
    assert module.version_gt((0, 33, 8), (0, 33, 7)) is True
    assert module.version_gt((0, 33, 7), (0, 32, 143)) is True
    assert module.version_gt((0, 32, 143), (0, 33, 7)) is False


def test_unexpandable_compact_width_fails_closed():
    module = _load_instrument()
    for tag in ("v32", "v0338", "v03214", "v0321434", "v1"):
        assert module.parse_version(tag) is None, (tag, module.parse_version(tag))
    # Fail-closed direction: an unparseable version never becomes a tuple that
    # could compare as newer.
    assert module.parse_version("v0338") is None
    assert module.normalize_version_core("0338") is None


def test_compact_tag_is_no_longer_kept_as_in_pipeline():
    module = _load_instrument()
    ctx = {"current": "v0.33.7", "rollback": "v0.33.6"}
    assert module.stage_keep_decision(
        module.parse_version("v032143"), "v032143", ctx
    )["role"] is None
    assert module.stage_keep_decision(
        module.parse_version("v0.33.8"), "v0.33.8", ctx
    )["role"] == "in-pipeline"


def test_dotted_and_compact_equivalents_classify_identically():
    module = _load_instrument()
    ctx = {"current": "v0.33.7", "rollback": "v0.33.6"}
    dotted = module.stage_keep_decision(
        module.parse_version("v0.32.143"), "v0.32.143", ctx
    )
    compact = module.stage_keep_decision(
        module.parse_version("v032143"), "v032143", ctx
    )
    assert dotted == compact
