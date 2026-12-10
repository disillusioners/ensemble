# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""FIX CLUSTER D (2026-12-08) — the test gaps.

* **D1** — the admission race is STRUCTURALLY CLOSED (the ledger holds its
  lock across the whole check-and-grant) but UNTESTED.  The pre-lock
  ``fleet_limit`` is a TOCTOU on the LIMIT VALUE only, and that bound is
  pinned here too.
* **D2** — a kill that FAILS must keep the record in the ledger: the
  survivors still count against the budget.  Unpinned until now.
"""

from __future__ import annotations

import threading

import pytest

from daemon.services.ram_guard.budget import BudgetLedger
from tests.unit.services.ram_guard_fixtures import FakeProc, write_proc_tree
from tests.unit.services.test_ram_guard_guard import (
    CEILING_BYTES,
    LEADER_START,
    SYNTHETIC_PGID,
    TRACKING_ID,
    kill_census_recording,
    make_guard,
    register,
)

MIB = 1024 * 1024
GIB = 1024 * MIB


# ── D1 — the admission race ───────────────────────────────────────────────


def test_concurrent_admissions_cannot_exceed_the_fleet_budget():
    """THE D1 PIN — the Σ of the granted PAPER never exceeds the limit.

    The check-and-grant is INSIDE the ledger's lock, so N concurrent
    admissions cannot each be granted against the SAME remaining budget.

    **v0.32.49 adaptation (reason stated).**  The reservation is the
    DERIVED paper — a fresh execution holds only the floor F (256 MiB) —
    so the scenario that saturates under concurrency is now the
    UNMEASURED-EXPOSURE CAP U (2 GiB default), not the static ceiling
    stack: 12 concurrent fresh admissions × F = 3 GiB of provisional
    paper against U = 2 GiB ⇒ exactly 8 admitted and 4 refused WHATEVER
    the interleaving.  (Σ granted CEILINGS may exceed the limit by
    design — the kernel caps each execution; the paper never does.)
    """
    ledger = BudgetLedger()
    limit = ledger.fleet_budget_bytes(
        mem_available_bytes=8 * GIB,
        daemon_anon_bytes=2 * GIB,
        reserve_bytes=512 * MIB,
    )
    assert limit > 0

    granted: list[int] = []
    refused: list[str] = []
    lock = threading.Lock()

    def admit(index: int) -> None:
        result = ledger.admit(
            lane_key="i-%d" % index,
            requested_ceiling_bytes=256 * MIB,
            mem_available_bytes=8 * GIB,
            daemon_anon_bytes=2 * GIB,
            reserve_bytes=512 * MIB,
        )
        with lock:
            if result.admitted:
                granted.append(int(result.reserved_bytes))
            else:
                refused.append(str(result.reason))

    threads = [threading.Thread(target=admit, args=(index,)) for index in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    total = sum(granted)
    assert total <= limit, (total, limit)
    assert granted, "every admission was refused"
    assert refused, "the race let every admission through"
    # The unmeasured cap is EXACT under the serialized lock: 8 fresh
    # executions fill U = 2 GiB, the rest are refused.
    assert len(granted) == 8, (len(granted), refused)
    assert total == 8 * 256 * MIB, total
    # And the ledger agrees with what was granted.
    assert ledger.fleet_reserved_bytes() == total, (
        ledger.fleet_reserved_bytes(),
        total,
    )


def test_the_limit_value_toctou_stays_bounded():
    """THE D1 PIN (b) — the TOCTOU is on the LIMIT VALUE only.

    The pre-lock ``fleet_limit`` may differ between two admissions (the
    host's available memory and the daemon's footprint drift between the
    two computations).  The BOUND is that the reservation arithmetic
    happens UNDER the lock, so the Σ reserved never exceeds the limit the
    admitting thread computed — the drift is bounded by the limit value
    itself (at most the fleet hard cap).
    """
    ledger = BudgetLedger()
    limits = [
        ledger.fleet_budget_bytes(
            mem_available_bytes=available,
            daemon_anon_bytes=2 * GIB,
            reserve_bytes=512 * MIB,
        )
        for available in (8 * GIB, 6 * GIB)
    ]
    assert limits[0] > limits[1], limits  # the limit DRIFTS

    for available, limit in zip((8 * GIB, 6 * GIB), limits):
        result = ledger.admit(
            lane_key="i-%d" % available,
            requested_ceiling_bytes=1 * GIB,
            mem_available_bytes=available,
            daemon_anon_bytes=2 * GIB,
            reserve_bytes=512 * MIB,
        )
        assert result.admitted is True, result.reason
        # The grant never exceeds the limit THAT admission saw.
        assert int(result.reserved_bytes) <= limit, (result.reserved_bytes, limit)
        assert ledger.fleet_reserved_bytes() <= limit, (
            ledger.fleet_reserved_bytes(),
            limit,
        )


class _FixedFootprint:
    """A KNOWN daemon footprint — the host's own is not the test's business."""

    def __init__(self, value: int) -> None:
        self._value = int(value)

    def anon_bytes(self):
        return self._value


# ── D2 — a FAILED kill keeps the reservation ─────────────────────────────


def test_a_failed_kill_keeps_the_reservation(tmp_path, kill_census_recording):
    """THE D2 PIN — the survivors still count against the budget.

    A kill that does not complete (``kill-failed``) leaves the record in
    the ledger: the survivors still hold their memory, so the reservation
    must NOT go back to the fleet budget.  It drops only on a CONFIRMED
    release.
    """
    root = write_proc_tree(
        tmp_path / "proc",
        [
            FakeProc(
                pid=SYNTHETIC_PGID,
                pgrp=SYNTHETIC_PGID,
                starttime=LEADER_START,
                rss_kb=1024,
                pss_kb=1024,
                environ=b"ENSEMBLE_BASH_TRACKING_ID=t-1\x00",
            ),
            FakeProc(
                pid=SYNTHETIC_PGID + 100,
                pgrp=9999,  # ← LEFT the tracked group: it SURVIVES the kill
                starttime=LEADER_START + 1,
                rss_kb=1024,
                pss_kb=1024,
                environ=b"ENSEMBLE_BASH_TRACKING_ID=t-1\x00",
            ),
        ],
    )
    guard, _root = make_guard(
        tmp_path, root=root, daemon_footprint=_FixedFootprint(256 * MIB)
    )
    outcome = guard.admit(tracking_id=TRACKING_ID, instance_id="i-1", lane="bash")
    assert outcome.admitted is True, outcome.reason
    reserved = int(outcome.reserved_bytes)
    assert reserved > 0

    record = register(
        guard,
        tracking_id=TRACKING_ID,
        instance_id="i-1",
        lane="bash",
        ceiling_bytes=CEILING_BYTES,
        reserved_bytes=reserved,
        lane_key=outcome.lane_key,
    )

    guard._tick_once()
    guard._lane_once()

    # The kill did NOT complete — the record stays in the ledger.  (The
    # signals are RECORDED but not delivered — the house
    # ``kill_census_recording`` double — so the survivor really survives
    # and the post-kill probe cannot confirm the death.)
    assert record.reason == "kill-failed", record.reason
    assert record.reservation_returned is False
    assert guard.budget_snapshot().as_dict()["fleet_reserved_bytes"] == reserved, (
        "a FAILED kill returned the reservation — the survivors still hold "
        "their memory"
    )

    # A CONFIRMED release returns it.
    guard.release(TRACKING_ID, force=True)
    assert record.reservation_returned is True
    assert guard.budget_snapshot().as_dict()["fleet_reserved_bytes"] == 0
