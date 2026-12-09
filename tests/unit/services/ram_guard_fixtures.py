"""Shared fixtures for the RAM-guard substrate unit pack.

THE STAT-LINE FORMAT IS PINNED HERE (test-plan §1.1)
----------------------------------------------------

The reader parses ``/proc/<pid>/stat`` with the ``rfind(")")`` split.
A fixture author who mis-shapes a line silently gets wrong membership,
so the format is documented ONCE, here, and the builder below is the
only way a fake procfs tree is constructed in this pack:

    <pid> (<comm>) <state> <ppid> <pgrp> <session> <tty_nr> <tpgid> <flags> … <starttime> <vsize> <rss_pages> …

After the ``rfind(")")`` split the tail starts at **field 3**, so:
``tail[0]``=state · ``tail[1]``=ppid · ``tail[2]``=pgrp (field 5) ·
``tail[19]``=**starttime** (field 22) · ``tail[21]``=**rss_pages**
(field 24).  ``comm`` may contain spaces and parentheses ⇒ the split
must use the **LAST** ``)``.

The MEMBER-STATE fixtures are equally pinned (phase2-plan T8):

* **READABLE** — the status file carries a ``VmRSS:`` line.
* **ZERO** — the status file parses but carries NO ``VmRSS:`` line.
* **GONE** — the status file does not exist (ENOENT).
* **UNREADABLE** — the status path is a DIRECTORY: reading it raises
  ``IsADirectoryError`` (an ``OSError`` that is NOT
  ``FileNotFoundError``) ⇒ the reader's UNREADABLE branch, regardless
  of the uid the pack runs under (a chmod-based fixture would be
  bypassed by root).

The pack is PURE-PREDICATE: no real subprocesses, no real RAM, and no
host ``/proc`` reads beyond the fake trees.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

#: The procfs ``/proc/<pid>/status`` VmRSS unit is kB (KiB).
KB = 1024


@dataclass
class FakeProc:
    """One fake process inside the fake procfs tree."""

    pid: int
    comm: str = "proc"
    state: str = "S"
    ppid: int = 1
    pgrp: int = 1
    session: int = 1
    starttime: int = 1000
    rss_pages: int = 256
    #: The ``VmRSS:`` value in kB — ``None`` ⇒ no ``VmRSS:`` line (ZERO).
    rss_kb: int | None = 1024
    #: The ``Pss:`` value in kB — ``None`` ⇒ no ``Pss:`` line (ZERO).
    pss_kb: int | None = 512
    #: ``"gone"`` ⇒ no status file · ``"unreadable"`` ⇒ the status path
    #: is a directory · ``"ok"`` ⇒ a regular file.
    status_state: str = "ok"
    #: The same tri-state for the ``smaps_rollup`` file (the CONFIRM
    #: metric's source).
    pss_state: str = "ok"
    #: The ownership-stamp environ bytes (or ``None`` ⇒ no environ file).
    environ: bytes | None = None
    #: The ``VmSwap:`` value in kB — ``None`` ⇒ no ``VmSwap:`` line.
    vm_swap_kb: int | None = None
    #: The extra ``stat`` tail fields — the builder fills the rest.
    extra: dict[str, int] = field(default_factory=dict)


def stat_line(proc: FakeProc) -> str:
    """Build ONE correctly-shaped ``/proc/<pid>/stat`` line."""
    # Fields 1–21 (pid … itrealvalue) then 22=starttime, 23=vsize,
    # 24=rss_pages.  Everything after the comm is the "tail".
    tail = [
        proc.state,      # 3
        str(proc.ppid),  # 4
        str(proc.pgrp),  # 5
        str(proc.session),  # 6
        "0",             # 7 tty_nr
        "-1",            # 8 tpgid
        "4194560",       # 9 flags
        "1",             # 10 minflt
        "0",             # 11 cminflt
        "0",             # 12 majflt
        "0",             # 13 cmajflt
        "0",             # 14 utime
        "0",             # 15 stime
        "0",             # 16 cutime
        "0",             # 17 cstime
        "20",            # 18 priority
        "0",             # 19 nice
        "1",             # 20 num_threads
        "0",             # 21 itrealvalue
        str(proc.starttime),  # 22 starttime
        "0",             # 23 vsize
        str(proc.rss_pages),  # 24 rss_pages
    ]
    tail.extend(str(value) for value in proc.extra.values())
    return f"{proc.pid} ({proc.comm}) " + " ".join(tail)


def write_proc_tree(
    root: Path,
    procs: list[FakeProc],
    *,
    mem_total_kb: int | None = None,
    cgroup_lines: list[str] | None = None,
    mem_available_kb: int | None = None,
) -> Path:
    """Materialise a fake ``/proc`` tree under ``root``.

    ``mem_total_kb`` writes a ``meminfo``; ``cgroup_lines`` writes
    ``self/cgroup`` (the cgroup detector's input).  ``mem_available_kb``
    writes the ``MemAvailable:`` line — the ONLY input to the derived
    ceiling (D2).
    """
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    for proc in procs:
        pid_dir = root / str(proc.pid)
        pid_dir.mkdir(parents=True, exist_ok=True)
        (pid_dir / "stat").write_text(stat_line(proc) + "\n")

        if proc.status_state == "gone":
            pass  # no status file ⇒ ENOENT ⇒ GONE
        elif proc.status_state == "unreadable":
            # A DIRECTORY: reading it raises IsADirectoryError (an
            # OSError that is NOT FileNotFoundError) ⇒ UNREADABLE.
            (pid_dir / "status").mkdir(exist_ok=True)
        else:
            lines = ["Name:\t%s" % proc.comm, "State:\t%s" % proc.state]
            if proc.rss_kb is not None:
                lines.append("VmRSS:\t%d kB" % proc.rss_kb)
            lines.append("VmHWM:\t%d kB" % (proc.rss_kb or 0))
            if proc.vm_swap_kb is not None:
                lines.append("VmSwap:\t%d kB" % proc.vm_swap_kb)
            (pid_dir / "status").write_text("\n".join(lines) + "\n")

        if proc.pss_state == "unreadable":
            # A DIRECTORY ⇒ reading it raises IsADirectoryError ⇒ the
            # confirm's UNREADABLE branch.
            (pid_dir / "smaps_rollup").mkdir(exist_ok=True)
        elif proc.pss_state != "gone" and proc.pss_kb is not None:
            (pid_dir / "smaps_rollup").write_text(
                "Rss:\t%d kB\nPss:\t%d kB\n" % (proc.rss_kb or 0, proc.pss_kb)
            )
        if proc.environ is not None:
            (pid_dir / "environ").write_bytes(proc.environ)

    if mem_total_kb is not None or mem_available_kb is not None:
        lines = []
        if mem_total_kb is not None:
            lines.append("MemTotal:       %d kB" % mem_total_kb)
        if mem_available_kb is not None:
            lines.append("MemAvailable:   %d kB" % mem_available_kb)
        lines.append("MemFree:         1024 kB")
        (root / "meminfo").write_text("\n".join(lines) + "\n")
    if cgroup_lines is not None:
        (root / "self").mkdir(exist_ok=True)
        (root / "self" / "cgroup").write_text("\n".join(cgroup_lines) + "\n")
    return root


def kill_tree(root: Path, pids: list[int]) -> None:
    """Make the fake members GONE — the alive→gone transition at a KILL.

    The P8 post-kill probe re-scans the tree; the census alone cannot
    make the probe observe a dead tree (test-plan §1.2).
    """
    for pid in pids:
        pid_dir = Path(root) / str(pid)
        for name in ("stat", "status", "smaps_rollup", "environ"):
            target = pid_dir / name
            if target.exists():
                if target.is_dir():
                    continue
                target.unlink()


# ── The house census (shared) ──────────────────────────────────────────────


class KillCensus(list):
    """The recorded signals — the house ``(pid_or_pgid, sig)`` list, plus
    the per-leg breakdown so a pin can assert WHICH leg delivered.

    A plain ``list`` subclass: every existing assertion (``census == []``,
    ``for (_pid, sig) in census``) keeps reading.
    """

    def __init__(self) -> None:
        super().__init__()
        #: The per-PID (union) signals.
        self.per_pid: list = []
        #: The per-GROUP signals.
        self.per_group: list = []


def install_kill_census(monkeypatch, tmp_path, *, deliver: bool = True) -> KillCensus:
    """The house census — records EVERY signal and DELIVERS it.

    **The 2026-12-08 re-cut.**  The ladder's HARDENED leg signals the
    accounted UNION PER PID (a member that left the tracked process
    group — the Dec-7 shape), so a double that RAISES on any non-zero
    per-pid signal makes the new contract untestable.  The double now
    DELIVERS: the signalled member is removed from the fake tree, so
    the post-grace union is PROVABLY empty and the hardened verdict is
    ``KILLED`` (never ``KILL_FAILED``).

    ``deliver=False`` is the discriminating CONTROL: the fake tree stays
    alive, so the verdict is ``KILL_FAILED`` and the record STAYS in the
    ledger (the survivors are still the daemon's problem).
    """
    import shutil as _shutil

    from daemon.services.ram_guard.platform import ladder as ladder_mod
    from daemon.services.ram_guard.platform.linux_proc import parse_stat_line

    census = KillCensus()

    def _roots():
        found = []
        try:
            candidates = sorted(tmp_path.rglob("*"))
        except OSError:
            return found
        for candidate in candidates:
            if not candidate.is_dir():
                continue
            try:
                children = list(candidate.iterdir())
            except OSError:
                continue
            if any(
                child.is_dir()
                and child.name.isdigit()
                and (child / "stat").exists()
                for child in children
            ):
                found.append(candidate)
        return found

    def _deliver(pgid=None, pid=None):
        if not deliver:
            return
        for root in _roots():
            for entry in sorted(root.iterdir()):
                if not entry.name.isdigit():
                    continue
                try:
                    text = (entry / "stat").read_text()
                except (OSError, ValueError):
                    continue
                parsed = parse_stat_line(text)
                if parsed is None:
                    continue
                pgrp = parsed[2]
                if (pgid is not None and pgrp == pgid) or (
                    pid is not None and int(entry.name) == pid
                ):
                    _shutil.rmtree(entry, ignore_errors=True)

    def _rec_kill(pid, sig):
        if sig != 0:
            census.append((pid, sig))
            census.per_pid.append((pid, sig))
            _deliver(pid=pid)

    def _rec_killpg(pgid, sig):
        census.append((pgid, sig))
        census.per_group.append((pgid, sig))
        _deliver(pgid=pgid)

    monkeypatch.setattr(ladder_mod.os, "kill", _rec_kill)
    monkeypatch.setattr(ladder_mod.os, "killpg", _rec_killpg)
    monkeypatch.setattr(ladder_mod.time, "sleep", lambda s: None)
    return census

