# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""FIX CLUSTER C1 (2026-12-08) — the tripwire NARROWING, M2, M3, M4 and the
dead-copy removal, with the pins that DISCRIMINATE them.

* **The ruling on the over-strictness** — the tripwire keys on COMMAND
  POSITION, not on any occurrence: refusing ``echo systemd-run`` (the word as
  a plain ARGUMENT) is a usability regression with no safety gain.
* **M2 (MAJOR, the Dec-7 shape)** — the release predicate counted only the
  CLIENT's process group, so under service containment (the payload lives in
  the UNIT's cgroup) the reservation went back to the fleet budget while the
  payload still ran: "the orphaned ~7 GiB counted toward nothing".
* **M3 (MAJOR)** — the tracked enforcer's ``terminate`` passed an EMPTY union
  to the ladder, so a member that left the process group (the Dec-7 escape)
  was unreachable by the tool-timeout kill.
* **M4 (MAJOR)** — the sampling ladder ran under service containment with the
  WRONG TARGET: ``os.killpg`` hits the CLIENT's group, not the unit.

Every pin below was proved RED against the pre-fix behaviour.
"""

from __future__ import annotations

import shutil

import pytest

from daemon.services.ram_guard import spawn as spawn_mod
from daemon.services.ram_guard.guard import RamGuard
from daemon.services.ram_guard.platform import linux_cgroup, linux_tracked
from daemon.services.ram_guard.platform.base import Capability
from daemon.services.ram_guard.platform.ladder import ram_kill_ladder
from daemon.services.ram_guard.spawn import command_mints_unit, prepare_spawn
from tests.unit.services.ram_guard_fixtures import FakeProc, write_proc_tree
from tests.unit.services.test_ram_guard_guard import (
    CEILING_BYTES,
    LEADER_START,
    SYNTHETIC_PGID,
    TRACKING_ID,
    build_tree,
    kill_census,  # noqa: F401 — the house double
    make_guard,
    register,
)

MIB = 1024 * 1024
UNIT = "ensemble-exec-t-1.service"


# ── the tripwire: COMMAND POSITION, not any occurrence ─────────────────────


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(["systemd-run", "--unit=escape.service", "true"], id="list-first"),
        pytest.param(
            ["sudo", "-n", "systemd-run", "--unit=escape.service", "true"],
            id="list-sudo-flag",
        ),
        pytest.param(
            ["env", "-i", "systemd-run", "--unit=escape.service", "true"],
            id="list-env-flag",
        ),
        pytest.param(
            ["/usr/bin/systemd-run", "--unit=escape.service", "true"],
            id="list-absolute-path",
        ),
        pytest.param(
            ["xargs", "systemd-run", "--unit=escape.service", "true"],
            id="list-xargs",
        ),
        pytest.param("systemd-run --unit=escape.service true", id="string"),
        pytest.param(
            "sudo -n systemd-run --unit=escape.service true", id="string-sudo-flag"
        ),
        pytest.param(
            ["sh", "-c", "systemd-run --unit=escape.service true"], id="list-sh-c"
        ),
        pytest.param(
            ["systemd-run", "--help"], id="the-command-itself"
        ),
        pytest.param(
            'sh -c "systemd-run --unit=escape.service true"', id="string-sh-c"
        ),
    ],
)
def test_the_unit_minting_shapes_are_still_refused(command):
    """The narrowing must not have opened the bypass back up."""
    assert command_mints_unit(command), command


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(["echo", "systemd-run"], id="echo-the-word"),
        pytest.param(["grep", "systemd-run", "docs.md"], id="grep-the-word"),
        pytest.param(
            "cat docs.md | grep systemd-run", id="piped-grep"
        ),
        pytest.param(
            'echo "please do not run systemd-run"', id="echo-a-sentence"
        ),
        pytest.param(
            ["rg", "-n", "systemd-run", "."], id="ripgrep-the-word"
        ),
    ],
)
def test_the_ordinary_uses_of_the_word_are_allowed(command):
    """THE RULING — a read-only grep of this codebase must not be refused.

    RED against the over-strict code: the check keyed on ANY occurrence, so
    ``echo systemd-run`` was refused.
    """
    assert not command_mints_unit(command), command


def test_the_word_as_an_argument_of_a_non_wrapper_command_is_allowed():
    """``systemd-run`` as a plain ARGUMENT is not a command position."""
    assert not command_mints_unit(["echo", "systemd-run"])
    assert not command_mints_unit(["printf", "%s", "systemd-run"])


def test_the_sh_c_payload_is_inspected_one_level_deep():
    """``sh -c "systemd-run ..."`` is caught — ONE level of nesting."""
    assert command_mints_unit(["sh", "-c", "systemd-run --scope true"])
    assert command_mints_unit(["bash", "-c", "systemd-run --scope true"])


# ── the dead duplicate is GONE ─────────────────────────────────────────────


def test_the_dead_tripwire_duplicate_is_deleted():
    """The caller-less copy in ``linux_cgroup`` is removed, not marked."""
    assert not hasattr(linux_cgroup, "leading_token_is_systemd_run")
    assert not hasattr(linux_cgroup, "_shell_tokens")
    assert not hasattr(linux_cgroup, "_is_denied")
    assert not hasattr(linux_cgroup, "FORWARD_DENYLIST_PREFIXES")
    assert "leading_token_is_systemd_run" not in linux_cgroup.__all__
    # The LIVE copy is spawn.py's.
    # The duplicate is gone from BOTH places (fix cluster E, N2): the
    # spawn.py copy was DEAD (no production caller) and implemented a
    # DIFFERENT rule from the live path — the same hazard C1 removed
    # from linux_cgroup.py.
    assert not hasattr(spawn_mod, "leading_token_is_systemd_run")


# ── M2 — the reservation is NOT returned while the unit lives ──────────────


class _FakeServiceEnforcer:
    """A service enforcer whose unit liveness the test controls."""

    name = "linux-cgroup"

    def __init__(self, *, alive: bool = True) -> None:
        self.alive = alive
        self.terminated: list = []

    def probe(self):
        return Capability(available=True, reason="fake")

    def unit_alive(self, handle):
        return self.alive

    def terminate(self, handle, *, force: bool = False) -> bool:
        self.terminated.append(handle)
        return True


def _service_guard(tmp_path, root=None, *, alive=True):
    guard, root = make_guard(tmp_path, root=root)
    enforcer = _FakeServiceEnforcer(alive=alive)
    guard._enforcer = enforcer
    guard._enforcer_capability = Capability(available=True, reason="fake")
    return guard, root, enforcer


def _service_record(guard, *, reserved=64 * MIB, ceiling_bytes=3072 * MIB):
    return register(
        guard,
        tracking_id=TRACKING_ID,
        instance_id="i-1",
        lane="bash",
        # A GENEROUS ceiling by default: the release pins exercise the
        # RELEASE path, not a breach (a breach would CLAIM the record and
        # the sweep would defer the release to the lane).
        ceiling_bytes=ceiling_bytes,
        containment="service",
        unit=UNIT,
        reserved_bytes=reserved,
        lane_key="i-1",
    )


def test_the_reservation_is_kept_while_the_unit_still_exists(tmp_path, kill_census):
    """THE M2 PIN — the client may exit; the unit decides.

    RED against the pre-fix tree: the pgid count is the CLIENT's group, so
    the release gates fired when the client exited and the reservation went
    back to the fleet budget while the payload still ran.
    """
    root = build_tree(tmp_path / "proc")
    guard, root, enforcer = _service_guard(tmp_path, root=root)
    record = _service_record(guard)

    guard._tick_once()
    assert record.group_member_count == 1, record.group_member_count

    # The CLIENT exits: its group empties, but the UNIT lives.
    shutil.rmtree(root / str(SYNTHETIC_PGID), ignore_errors=True)
    for member in list(record.ever_members):
        shutil.rmtree(root / str(member), ignore_errors=True)
    guard._tick_once()

    # The unit is alive ⇒ the watch is kept ⇒ the reservation is KEPT.
    assert record.group_member_count == 1, record.group_member_count
    guard._liveness_sweep()
    assert guard.read_verdict(TRACKING_ID) is not None
    assert record.reservation_returned is False, "the reservation leaked"


def test_the_reservation_is_returned_once_the_unit_is_gone(tmp_path, kill_census):
    """THE M2 PIN — once the unit is gone, the grant goes back."""
    root = build_tree(tmp_path / "proc")
    guard, root, enforcer = _service_guard(tmp_path, root=root)
    record = _service_record(guard)

    guard._tick_once()
    shutil.rmtree(root / str(SYNTHETIC_PGID), ignore_errors=True)
    for member in list(record.ever_members):
        shutil.rmtree(root / str(member), ignore_errors=True)

    # The unit is GONE.
    enforcer.alive = False
    guard._tick_once()
    assert record.group_member_count == 0, record.group_member_count

    guard._liveness_sweep()
    assert record.reservation_returned is True


def test_the_tracked_lane_is_unchanged(tmp_path, kill_census):
    """The tracked path still uses the pgid predicate (no unit)."""
    root = build_tree(tmp_path / "proc")
    guard, _root = make_guard(tmp_path, root=root)
    record = register(
        guard,
        tracking_id=TRACKING_ID,
        instance_id="i-1",
        lane="bash",
        ceiling_bytes=3072 * MIB,
        containment="tracked",
        reserved_bytes=64 * MIB,
        lane_key="i-1",
    )

    guard._tick_once()
    assert record.group_member_count >= 1

    shutil.rmtree(root / str(SYNTHETIC_PGID), ignore_errors=True)
    for member in list(record.ever_members):
        shutil.rmtree(root / str(member), ignore_errors=True)
    guard._tick_once()
    assert record.group_member_count == 0, record.group_member_count
    guard._liveness_sweep()
    assert record.reservation_returned is True


# ── M3 — the tracked enforcer's union kill reaches a member that LEFT ─────


def test_the_tracked_terminate_kills_a_member_that_left_the_process_group(
    tmp_path, kill_census
):
    """THE M3 PIN — the union kill reaches the member that left the group.

    RED against the pre-fix tree: ``terminate`` passed ``union_pids=()``, so
    the member (which left the pgid) was unreachable by the tool-timeout kill.
    """
    root = write_proc_tree(
        tmp_path / "proc",
        [
            FakeProc(
                pid=SYNTHETIC_PGID,
                pgrp=SYNTHETIC_PGID,
                starttime=LEADER_START,
                rss_kb=1024,
                environ=b"ENSEMBLE_BASH_TRACKING_ID=t-1\x00",
            ),
            FakeProc(
                pid=SYNTHETIC_PGID + 100,
                pgrp=9999,  # ← LEFT the tracked process group (the Dec-7 escape)
                starttime=LEADER_START + 1,
                rss_kb=1024,
                environ=b"ENSEMBLE_BASH_TRACKING_ID=t-1\x00",
            ),
        ],
    )
    enforcer = linux_tracked.LinuxTrackedEnforcer(proc_root=root)
    from daemon.services.ram_guard.platform.base import ArmedExecution

    armed = ArmedExecution(
        kind="linux-tracked",
        pid=SYNTHETIC_PGID,
        pgid=SYNTHETIC_PGID,
        unit=None,
        tracking_id=TRACKING_ID,
        process=None,
        metadata={
            "lane": "bash",
            "leader_start_time_jiffies": LEADER_START,
        },
    )

    assert enforcer.terminate(armed, force=True) is True

    signalled = {pid for pid, _sig in kill_census}
    assert SYNTHETIC_PGID + 100 in signalled, (
        "the member that left the process group was NOT killed — the union "
        "was empty"
    )


# ── M4 — the kill follows the containment ──────────────────────────────────


def test_under_service_containment_the_kill_reaches_the_enforcer(
    tmp_path, kill_census, monkeypatch
):
    """THE M4 PIN — the unit is killed; ``os.killpg`` is NOT used.

    RED against the pre-fix tree: the ladder ran unconditionally, so the
    sampling kill hit the CLIENT's group and could not stop the unit.
    """
    killpg_calls: list = []
    monkeypatch.setattr(
        linux_tracked.os, "killpg", lambda pgid, sig: killpg_calls.append(pgid)
    )
    monkeypatch.setattr(
        linux_cgroup.os, "killpg", lambda pgid, sig: killpg_calls.append(pgid)
    )

    root = build_tree(tmp_path / "proc")
    guard, root, enforcer = _service_guard(tmp_path, root=root)
    # A SMALL ceiling — this pin needs the BREACH (the kill path).
    record = _service_record(guard, ceiling_bytes=CEILING_BYTES)

    guard._tick_once()
    guard._lane_once()

    assert enforcer.terminated, "the enforcer's terminate was NOT reached"
    assert killpg_calls == [], killpg_calls


def test_under_tracked_containment_the_ladder_still_runs(tmp_path, kill_census):
    """The tracked lane still uses the sampling ladder."""
    root = build_tree(tmp_path / "proc")
    guard, _root = make_guard(tmp_path, root=root)
    record = register(
        guard,
        tracking_id=TRACKING_ID,
        instance_id="i-1",
        lane="bash",
        ceiling_bytes=CEILING_BYTES,
        containment="tracked",
    )

    guard._tick_once()
    guard._lane_once()

    assert kill_census, "the ladder never signalled under the tracked lane"
    assert record.reason.startswith("killed:"), record.reason
