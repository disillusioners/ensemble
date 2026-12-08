# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""THE D-BASELINE MEASUREMENT HAZARD (the closing report's finding).

``D`` is the daemon's ANONYMOUS footprint.  Two facts collide:

1. ``A`` (``MemAvailable``) ALREADY excludes every used anonymous page —
   the daemon's own AND the live fleet's, whenever the fleet runs inside
   the daemon's cgroup;
2. the unit cgroup's ``memory.stat`` ``anon`` — the raw ``D`` — INCLUDES
   that same in-cgroup fleet.

So the fleet's own consumption is subtracted TWICE, and ``A − D − R``
collapses.  Measured on the reference host while the lane's own test
fleets were running: ``D ≈ 5.14 GiB`` against ``A ≈ 5.16 GiB`` ⇒ a budget
of 0 ⇒ EVERY guarded spawn refused.

**The fix:** ``D`` means the DAEMON'S OWN footprint — the measured value
MINUS the anonymous usage of the live guarded executions whose payload is
INSIDE the daemon's cgroup.  A SIBLING-unit payload (the ``linux-cgroup``
enforcer) contributes nothing to that measurement and is never excluded:
subtracting it would under-count the daemon and inflate the fleet's
headroom beyond what the host has.

The formula is NOT softened: ``A − D − R`` stays, and an unknown ``D``
still REFUSES (fix cluster C2).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from daemon.services.ram_guard.budget import BudgetLedger
from daemon.services.ram_guard.guard import RamGuard
from daemon.services.ram_guard.platform.footprint import LinuxDaemonFootprint
from tests.unit.services.ram_guard_fixtures import FakeProc, write_proc_tree
from tests.unit.services.test_ram_guard_guard import (
    LEADER_START,
    SYNTHETIC_PGID,
    TRACKING_ID,
    kill_census,
    make_guard,
    register,
)

MIB = 1024 * 1024
GIB = 1024 * MIB


# ── the fixture: a fake cgroup + a fake RssAnon per pid ────────────────────


def _fake_footprint_tree(tmp_path, *, unit_anon: int, pids: dict) -> LinuxDaemonFootprint:
    """A fake /proc + cgroup tree with a controllable unit anon and RssAnon."""
    proc = tmp_path / "proc"
    proc.mkdir(parents=True, exist_ok=True)
    (proc / "self").mkdir(exist_ok=True)
    (proc / "self" / "cgroup").write_text("0::/machine.slice/test.scope\n")

    cgroup_root = tmp_path / "cgroup"
    unit_dir = cgroup_root / "machine.slice" / "test.scope"
    unit_dir.mkdir(parents=True, exist_ok=True)
    (unit_dir / "memory.stat").write_text(
        "anon %d\nfile 4096\nkernel_stack 0\n" % int(unit_anon)
    )

    for pid, rss_anon_kb in pids.items():
        pid_dir = proc / str(pid)
        pid_dir.mkdir(parents=True, exist_ok=True)
        (pid_dir / "status").write_text(
            "Name:\tpayload\nState:\tS\nRssAnon:\t%d kB\nVmRSS:\t%d kB\n"
            % (int(rss_anon_kb), int(rss_anon_kb))
        )

    return LinuxDaemonFootprint(proc_root=proc, cgroup_root=cgroup_root)


# ── (i) + (ii) — the provider's exclusion ─────────────────────────────────


def test_the_excluded_in_cgroup_usage_is_subtracted(tmp_path):
    """THE PIN (i) — a live IN-CGROUP execution's anon is OUT of ``D``.

    RED against the pre-fix behaviour: ``D`` was the raw unit anon, so the
    fleet ate its own budget.
    """
    provider = _fake_footprint_tree(
        tmp_path, unit_anon=1000 * MIB, pids={4242: 400 * 1024}
    )
    raw = provider.anon_bytes()
    own = provider.own_anon_bytes(exclude_pids=(4242,))

    assert raw == 1000 * MIB
    assert own == 1000 * MIB - 400 * MIB, own
    assert own < raw


def test_with_no_live_executions_d_is_the_plain_unit_anon(tmp_path):
    """THE PIN (ii) — no exclusions ⇒ ``D`` is the plain unit anon.

    RED against a provider that subtracts something with no live
    executions (which would under-count the daemon).
    """
    provider = _fake_footprint_tree(
        tmp_path, unit_anon=1000 * MIB, pids={4242: 400 * 1024}
    )
    assert provider.own_anon_bytes(exclude_pids=()) == 1000 * MIB
    assert provider.own_anon_bytes() == provider.anon_bytes()


def test_an_unknown_measurement_stays_unknown(tmp_path, monkeypatch):
    """``None`` propagates — the fail-closed rule is untouched."""
    provider = _fake_footprint_tree(tmp_path, unit_anon=1000 * MIB, pids={})
    monkeypatch.setattr(provider, "anon_bytes", lambda: None)
    assert provider.own_anon_bytes(exclude_pids=(4242,)) is None


# ── (iii) — a SIBLING-unit payload contributes ZERO to the exclusion ──────


def test_a_sibling_unit_payload_is_never_excluded(tmp_path, kill_census):
    """THE PIN (iii) — the service lane's payload is OUT of the daemon's
    cgroup, so it must NOT be subtracted.

    RED against the pre-fix behaviour in the sense that the in-cgroup set
    did not exist: a naive "subtract the fleet" would have subtracted the
    sibling payload too, under-counting the daemon and inflating the
    fleet's headroom beyond what the host has.
    """
    # BOTH records must have a REAL member, or the pin is vacuous: a
    # record with no members contributes nothing to the set either way.
    root = write_proc_tree(
        tmp_path / "proc",
        [
            FakeProc(
                pid=SYNTHETIC_PGID,
                pgrp=SYNTHETIC_PGID,
                starttime=LEADER_START,
                rss_kb=1024,
                pss_kb=512,
                environ=b"ENSEMBLE_BASH_TRACKING_ID=%s\x00" % TRACKING_ID.encode(),
            ),
            FakeProc(
                pid=9999,
                pgrp=9999,
                starttime=9999,
                rss_kb=1024,
                pss_kb=512,
                environ=b"ENSEMBLE_BASH_TRACKING_ID=t-service\x00",
            ),
        ],
    )
    guard, _root = make_guard(tmp_path, root=root)

    register(
        guard,
        tracking_id=TRACKING_ID,
        instance_id="i-1",
        lane="bash",
        ceiling_bytes=3072 * MIB,
        containment="tracked",
        reserved_bytes=0,
    )
    register(
        guard,
        tracking_id="t-service",
        instance_id="i-1",
        lane="bash",
        ceiling_bytes=3072 * MIB,
        containment="service",
        unit="ensemble-exec-t-service.service",
        reserved_bytes=0,
        # A DISTINCT pid: the tracked record owns 4242, the service
        # record owns its own (the two must not share a member).
        pid=9999,
        pgid=9999,
        start_time_jiffies=9999,
    )
    guard._tick_once()

    in_cgroup = guard._in_cgroup_guarded_pids()

    tracked_record = guard.read_verdict(TRACKING_ID)
    service_record = guard.read_verdict("t-service")
    assert in_cgroup, "the tracked lane's pids were not in the in-cgroup set"
    assert tracked_record.members, "the tracked record has no members — VACUOUS pin"
    assert service_record.members, "the service record has no members — VACUOUS pin"
    for pid in tracked_record.members:
        assert int(pid) in in_cgroup
    for pid in service_record.members:
        assert int(pid) not in in_cgroup, (
            "a SIBLING-unit payload was excluded from D — that under-counts "
            "the daemon and inflates the fleet's headroom"
        )


# ── (iv) — the invariants ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    "available",
    [2 * GIB, 4 * GIB, 8 * GIB, 16 * GIB, 64 * GIB],
)
def test_the_budget_never_exceeds_the_headroom_nor_the_cap_nor_the_host(
    available,
):
    """THE PIN (iv) — ``fleet_budget ≤ A − D_own − R`` AND ``≤ 6 GiB`` AND ``≤ A``.

    "A budget that hands out memory the host does not have is worse than
    no budget" — the invariant the front door insisted on.
    """
    ledger = BudgetLedger()
    for own in (0, 256 * MIB, 2 * GIB, available // 2):
        budget = ledger.fleet_budget_bytes(
            mem_available_bytes=available,
            daemon_anon_bytes=own,
            reserve_bytes=512 * MIB,
        )
        reserve = 512 * MIB
        assert budget <= max(0, available - own - reserve), (budget, own, available)
        assert budget <= 6 * GIB, budget
        assert budget <= available, (budget, available)
        assert budget >= 0


def test_the_budget_is_not_zero_when_only_the_fleet_is_large(tmp_path):
    """THE END-TO-END PIN — a large IN-CGROUP fleet does not zero the budget.

    RED against the pre-fix behaviour: ``D`` was the raw unit anon (the
    daemon + the fleet), so a large in-cgroup fleet drove ``A − D − R``
    below zero and every guarded spawn was refused.
    """
    provider = _fake_footprint_tree(
        tmp_path,
        unit_anon=5 * GIB,          # the daemon (1 GiB) + the fleet (4 GiB)
        pids={4242: 4 * GIB // 1024},
    )
    available = 5 * GIB
    reserve = 512 * MIB

    raw_budget = BudgetLedger().fleet_budget_bytes(
        mem_available_bytes=available,
        daemon_anon_bytes=provider.anon_bytes(),
        reserve_bytes=reserve,
    )
    own_budget = BudgetLedger().fleet_budget_bytes(
        mem_available_bytes=available,
        daemon_anon_bytes=provider.own_anon_bytes(exclude_pids=(4242,)),
        reserve_bytes=reserve,
    )

    assert raw_budget == 0, "the pre-fix D did not collapse the budget"
    assert own_budget > 0, "the own-footprint D still collapses the budget"
