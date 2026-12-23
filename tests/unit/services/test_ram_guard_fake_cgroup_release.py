# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""(iteration 002, step 4) — the PORTED release legs, over a REAL seam.

**WHY THIS FILE EXISTS.**  The retired sibling branch
(``fix/ram-guard-cancel-arm-leak`` @ ``dc8d5ccc8``, retired by the leader)
carried three pins that A did NOT have.  They are PORTED here — REWRITTEN
against A's implementation, not B's — because they exercise the REAL
platform seam: ``LinuxCgroupEnforcer`` reading a REAL ``cgroup.procs``
file and resolving the unit's cgroup path from a fake ``systemctl show``
response, instead of a scripted reader double.  A's own
``test_ram_guard_reservation_leaks.py`` covers the same three BEHAVIOURS
through a DOUBLE; this file covers them through the seam the cancel arm
actually rides.

**THE THREE LEGS (B → A).**

* **B** ``test_the_empty_cgroup_procs_releases_within_two_ticks`` →
  **A** ``test_an_empty_cgroup_procs_releases_the_paper_within_two_ticks``
  — a present cgroup directory with an EMPTY ``cgroup.procs`` means the
  unit holds nothing; two CONSECUTIVE empty observations are required, and
  the paper comes back on the second.
* **B** ``test_the_stopped_unit_with_a_lingering_cgroup_dir_retires_on_proven_gone_evidence``
  → **A** ``test_a_lingering_cgroup_dir_does_not_keep_the_paper`` — a
  STOPPED unit whose cgroup directory still lingers on disk must not keep
  the paper: the path is read from the unit's OWN ``ControlGroup``
  property, so a lingering directory is not evidence of life.
* **B** ``test_the_cached_member_count_does_not_veto_a_fresh_stopped_read``
  → **A** ``test_a_fresh_stopped_read_is_not_vetoed_by_the_cached_member_count``
  — a stale cached member count must not veto the caller's FRESH stop
  confirmation (``release(..., unit_stopped=True)``): without it the paper
  is stranded, with it the paper comes back at once.

**WHAT IS NOT PORTED.**  The sibling's ``test_bash_root_scan_tripwire.py``
pins ``bash._root_recursive_scan_refusal`` — a bash-LOCAL string-returning
refusal helper that A does NOT have (A refuses through the shared
``command_is_root_fs_scan`` + ``prepare_spawn`` and returns the TYPED
envelope).  Those pins were **NOT PORTED** (they are not skipped at
runtime — no ``skip`` marker exists for them here; they simply have no
counterpart in this tree): they would pin the sibling's design, and A's
equivalents (``test_ram_guard_root_scan.py``) are STRONGER — they
assert the refusal happens BEFORE the admission, with a typed reason and
a pinned reason vocabulary.

**THE HOUSE FENCES.**  The fake cgroup tree lives under ``tmp_path``
(never the host's ``/sys/fs/cgroup``); the ``systemctl`` seam is
STUBBED (the host's manager is never touched); the module under test is
resolved with ``importlib`` and asserted to live in the SAME tree as
``daemon`` (a wrong-CWD run would import the MAIN tree).
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

linux_cgroup = importlib.import_module("daemon.services.ram_guard.platform.linux_cgroup")

from daemon.services.ram_guard.guard import (
    RAM_GUARD_PROVEN_GONE_TICKS,
    RAM_GUARD_UNIT_EMPTY_TICKS,
)
from daemon.services.ram_guard.platform.linux_cgroup import LinuxCgroupEnforcer
from daemon.services.ram_guard.verdict import STATE_RELEASED

from tests.unit.services.test_ram_guard_guard import make_guard
from tests.unit.services.test_ram_guard_reservation_leaks import (
    AVAILABLE,
    MIB,
    _FixedFootprint,
    _admit,
    _fleet_reserved,
)

UNIT = "ensemble-exec-t-1.service"

#: The ``systemctl show`` answer for a unit that is ALIVE.
ALIVE_STDOUT = (
    "ControlGroup=/system.slice/ensemble-exec-t-1.service\n"
    "ActiveState=active\nSubState=running\nLoadState=loaded\n"
    "Result=success\n"
)

#: The ``systemctl show`` answer for a unit that is GONE (vanished shape).
VANISHED_STDOUT = (
    "ControlGroup=\nActiveState=inactive\nSubState=dead\n"
    "LoadState=not-found\nResult=success\n"
)


def _completed(stdout: str):
    class _Completed:
        pass

    completed = _Completed()
    completed.returncode = 0
    completed.stdout = stdout
    completed.stderr = ""
    return completed


def _run_stub(stdout: str):
    """The ``systemctl`` seam — the host's manager is never touched."""

    def run(argv, timeout=None, env=None):
        return _completed(stdout)

    return run


def _real_cgroup_guard(
    tmp_path, monkeypatch, *, cgroup_procs: str, systemctl_stdout: str
):
    """A guard whose enforcer is the REAL seam over a FAKE cgroup tree.

    The tree lives under ``tmp_path`` — the host's ``/sys/fs/cgroup`` is
    never read, and ``linux_cgroup.run`` (the ``systemctl`` seam) is
    stubbed, so no manager is ever contacted.
    """
    guard, _root = make_guard(
        tmp_path,
        platform="linux",
        daemon_footprint=_FixedFootprint(256 * MIB),
        exec_deny_unit_spawn=True,
    )
    monkeypatch.setattr(guard, "_available_bytes", lambda: AVAILABLE)
    monkeypatch.setattr(guard, "_scan_env_stamp_index", lambda records: {})
    cgroup_root = tmp_path / "cgroup"
    cgroup_dir = cgroup_root / "system.slice" / UNIT
    cgroup_dir.mkdir(parents=True, exist_ok=True)
    (cgroup_dir / "cgroup.procs").write_text(cgroup_procs)
    (cgroup_dir / "memory.current").write_text("0\n")
    monkeypatch.setattr(linux_cgroup, "run", _run_stub(systemctl_stdout))
    enforcer = LinuxCgroupEnforcer(
        cgroup_root=cgroup_root,
        cgroup_cache_ttl_seconds=10.0,
        bus="user",
    )
    monkeypatch.setattr(guard, "_enforcer", enforcer)
    outcome = _admit(guard, tracking_id="t-1", instance_id="i-1")
    record = guard.register(
        tracking_id="t-1",
        instance_id="i-1",
        lane="bash",
        pid=4242,
        pgid=4242,
        start_time_jiffies=1,
        ceiling_bytes=512 * MIB,
        unit=UNIT,
        containment="service",
        reserved_bytes=outcome.reserved_bytes,
    )
    assert record is not None
    return guard, record, cgroup_root, cgroup_dir


def _module_tree(module) -> Path:
    path = Path(module.__file__).resolve()
    for parent in path.parents:
        if parent.name == "daemon":
            return parent.parent
    raise AssertionError(f"not a daemon-tree module: {path}")


class TestTheRealSeamOverAFakeCgroupTree:
    """The three PORTED legs — the seam the cancel arm actually rides."""

    def test_the_modules_under_test_share_the_daemon_tree(self):
        daemon_module = importlib.import_module("daemon")
        assert _module_tree(linux_cgroup) == _module_tree(daemon_module)

    def test_an_empty_cgroup_procs_releases_the_paper_within_two_ticks(
        self, tmp_path, monkeypatch
    ):
        """(i) — an EMPTY ``cgroup.procs`` means the unit holds nothing.

        TWO CONSECUTIVE empty observations are required (a just-created
        unit's ``cgroup.procs`` can be transiently empty before the
        payload execs), so the FIRST observation must NOT release.  The
        tick path does NOT take this record either (its unit was never
        observed NON-EMPTY — the slow-start guard), so ``release()`` is
        the path that retires it.
        """
        assert RAM_GUARD_UNIT_EMPTY_TICKS == 2
        guard, record, _cgroup_root, cgroup_dir = _real_cgroup_guard(
            tmp_path, monkeypatch, cgroup_procs="", systemctl_stdout=ALIVE_STDOUT
        )
        assert (cgroup_dir / "cgroup.procs").read_text() == ""

        # TICK 1 — the first empty observation is not enough.
        guard._tick_once()
        assert record.unit_empty_ticks == 1, record.unit_empty_ticks
        assert record.group_member_count == 1, record.group_member_count
        assert guard.release("t-1") is False, "released after ONE empty observation"

        # TICK 2 — the second consecutive empty observation flips the
        # liveness, and the paper comes back.
        guard._tick_once()
        assert record.unit_empty_ticks == 2, record.unit_empty_ticks
        assert record.group_member_count == 0, record.group_member_count
        assert guard.release("t-1") is True, "the paper must come back within 2 ticks"
        assert "t-1" not in guard._registry
        assert _fleet_reserved(guard) == 0

    def test_a_lingering_cgroup_dir_does_not_keep_the_paper(
        self, tmp_path, monkeypatch
    ):
        """(ii) — a STOPPED unit whose cgroup DIR lingers must not hold it.

        The path is read from the unit's OWN ``ControlGroup`` property (an
        empty ``ControlGroup`` resolves to "no path" ⇒ not alive), so the
        lingering directory on disk cannot keep the paper.
        """
        assert RAM_GUARD_PROVEN_GONE_TICKS == 2
        guard, record, _cgroup_root, cgroup_dir = _real_cgroup_guard(
            tmp_path, monkeypatch, cgroup_procs="1234\n", systemctl_stdout=VANISHED_STDOUT
        )
        assert cgroup_dir.exists(), "the cgroup dir must linger on disk"

        # TICK 1 — one observation is not enough.
        guard._tick_once()
        assert "t-1" in guard._registry, "retired on ONE observation"
        assert record.proven_gone_ticks == 1, record.proven_gone_ticks

        # TICK 2 — the PROVEN-GONE leg retires the record.
        guard._tick_once()
        assert record.proven_gone_ticks == 2, record.proven_gone_ticks
        assert "t-1" not in guard._registry
        assert record.state == STATE_RELEASED
        assert _fleet_reserved(guard) == 0
        assert cgroup_dir.exists(), "the lingering dir must remain on disk"

    def test_a_fresh_stopped_read_is_not_vetoed_by_the_cached_member_count(
        self, tmp_path, monkeypatch
    ):
        """(iii) — the caller's FRESH stop confirmation wins the stale cache.

        A cached member count of 1 (as if the payload were alive) refuses
        the record on its own — that is the STRANDING shape.  The
        caller's fresh read says the unit was stopped
        (``release(..., unit_stopped=True)``): the paper comes back AT ONCE
        instead of waiting for the sweep.
        """
        guard, record, _cgroup_root, _cgroup_dir = _real_cgroup_guard(
            tmp_path, monkeypatch, cgroup_procs="4242\n", systemctl_stdout=VANISHED_STDOUT
        )
        # Cache a STALE member count (as if the payload had been alive).
        record.group_member_count = 1
        record.group_scan_complete = True

        # Without the stop-confirmation the cached count holds the paper.
        assert guard.release("t-1") is False, "the stale cache must refuse"
        assert "t-1" in guard._registry

        # The caller's fresh read says the unit was stopped ⇒ the fast
        # path retires it and the paper comes back.
        assert guard.release("t-1", unit_stopped=True) is True, (
            "the fresh stop-confirmation did not retire the record"
        )
        assert "t-1" not in guard._registry
        assert _fleet_reserved(guard) == 0
