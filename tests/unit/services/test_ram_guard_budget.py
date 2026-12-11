# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""The fleet-budget algebra (the 2026-12-08 SPEC CORRECTION) + the DURABLE publisher.

**The algebra (the corrected form).**

    A = MemAvailable at spawn          (the host's REAL headroom)
    D = the daemon's own ANONYMOUS footprint
    R = the safety reserve (512 MiB)

    fleet_budget = max(0, min( 0.6 × A , A − D − R , 6 GiB ))

The earlier form added the fleet's OWN usage back to the base, which
treated the fleet's usage as SPENDABLE headroom: at ``A = 2 GiB`` with a
2.8 GiB baseline it computed ~2.9 GiB — MORE memory than the host has
free.  **A budget that hands out memory the host does not have is worse
than no budget.**  The static reservation ledger already accounts for
the fleet's own consumption, so the usage term would DOUBLE-SPEND it.

**The publisher (the OBSERVATION role's read-side).**  The external
watchdog reads the published state WHILE THE DAEMON IS DOWN — precisely
when the daemon's own memory (and its in-memory ledger) is unreadable —
so the file must outlive the daemon AND the release (addendum 5).

House fences: no subprocesses, no signals, no host mutation; the
publisher's own temp files only.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from daemon.services.ram_guard.budget import (
    DEFAULT_FLEET_RESERVE_BYTES,
    REASON_BUDGET_EXHAUSTED,
    REASON_BUDGET_RESERVATION_SATURATED,
    BudgetLedger,
)
from daemon.services.ram_guard.publisher import (
    BudgetPublisher,
    resolve_snapshot_path,
    volatile_path_reason,
)
from daemon.services.ram_guard_events import make_durable_snapshot_writer

MIB = 1024 * 1024
GIB = 1024 * MIB

#: The counter-example's daemon footprint (D = 2.8 GiB).
DAEMON_FOOTPRINT = int(2.8 * GIB)
#: The safety reserve (R = 0.5 GiB).
RESERVE = 512 * MIB


def _ledger(**kwargs) -> BudgetLedger:
    options = dict(
        fleet_fraction=0.60,
        fleet_reserve_bytes=RESERVE,
        fleet_hard_cap_bytes=6 * GIB,
        lane_fraction=0.75,
        ceiling_floor_bytes=256 * MIB,
    )
    options.update(kwargs)
    return BudgetLedger(**options)


# ── The fleet-budget algebra ───────────────────────────────────────────────


class TestFleetBudgetAlgebra:
    def test_the_fleet_budget_never_exceeds_the_headroom_nor_the_hard_cap(self):
        """(i) the INEQUALITY, across a sweep of A — not just the value.

        ``fleet_budget ≤ A − D − R`` AND ``≤ 6 GiB`` AND ``≤ 0.6 × A``.
        """
        ledger = _ledger()
        for gib in (2, 4, 10):
            available = gib * GIB
            fleet = ledger.fleet_budget_bytes(
                mem_available_bytes=available,
                daemon_anon_bytes=DAEMON_FOOTPRINT,
                reserve_bytes=RESERVE,
            )
            headroom = max(0, available - DAEMON_FOOTPRINT - RESERVE)
            assert fleet <= headroom, (gib, fleet, headroom)
            assert fleet <= 6 * GIB
            assert fleet <= int(0.6 * available)
            assert fleet >= 0

    def test_a_starved_host_refuses_every_admission(self):
        """(ii) A = 2 GiB with D = 2.8 GiB ⇒ EVERY admission is refused.

        The 256 MiB floor is an ADMISSION floor, never a grant: the
        spawn is REFUSED and NOTHING is reserved.
        """
        ledger = _ledger()
        result = ledger.admit(
            lane_key="i-1",
            requested_ceiling_bytes=256 * MIB,
            mem_available_bytes=2 * GIB,
            daemon_anon_bytes=DAEMON_FOOTPRINT,
            reserve_bytes=RESERVE,
        )
        assert result.admitted is False
        assert result.reason == REASON_BUDGET_EXHAUSTED
        assert result.budget.execution_ceiling_bytes == 0
        assert ledger.live_grants() == 0
        assert ledger.fleet_reserved_bytes() == 0

    def test_the_cache_never_moves_the_budget(self):
        """(iii) ONLY anon counts: the daemon's page cache is not a claim."""
        from daemon.services.ram_guard.platform.footprint import LinuxDaemonFootprint

        proc_root = Path("/proc-does-not-exist")
        del proc_root
        tmp = Path(pytest.ensuretemp("ram-guard-footprint")) if False else None
        del tmp
        # A fake cgroup: ``anon`` and ``file`` (the cache) side by side.
        import tempfile

        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / "proc" / "self").mkdir(parents=True)
            (root / "proc" / "self" / "cgroup").write_text(
                "0::/test.scope\n", encoding="utf-8"
            )
            scope = root / "cgroup" / "test.scope"
            scope.mkdir(parents=True)
            (scope / "memory.stat").write_text(
                "anon 100\nfile 900\nslab 5\n", encoding="utf-8"
            )
            provider = LinuxDaemonFootprint(
                proc_root=root / "proc", cgroup_root=root / "cgroup"
            )
            # The ANON value — never the cache (``file``) value.
            assert provider.anon_bytes() == 100

    def test_the_live_usage_is_not_added_back(self):
        """(iv) the "+ Σ live usage" term is GONE.

        The fleet budget does NOT grow when the fleet's own executions
        consume memory: the reservation ledger accounts for them
        separately (and a reservation is held until the execution is
        confirmed gone).
        """
        ledger = _ledger()
        available = 8 * GIB
        footprint = 1 * GIB
        before = ledger.fleet_budget_bytes(
            mem_available_bytes=available,
            daemon_anon_bytes=footprint,
            reserve_bytes=RESERVE,
        )
        result = ledger.admit(
            lane_key="i-1",
            requested_ceiling_bytes=256 * MIB,
            mem_available_bytes=available,
            daemon_anon_bytes=footprint,
            reserve_bytes=RESERVE,
        )
        assert result.admitted is True
        after = ledger.fleet_budget_bytes(
            mem_available_bytes=available,
            daemon_anon_bytes=footprint,
            reserve_bytes=RESERVE,
        )
        assert after == before, (
            "the fleet budget must NOT be inflated by the fleet's own usage"
        )
        # The reservation IS accounted — separately, and exactly once.
        assert ledger.fleet_reserved_bytes() == result.reserved_bytes
        assert result.budget.fleet_remaining_bytes == before - result.reserved_bytes

    def test_saturation_refuses_new_spawns_while_the_live_one_continues(self):
        """(v) the fleet saturates ⇒ the NEW spawn is refused.

        **v0.32.49 adaptation (reason stated).**  The reservation is the
        DERIVED paper — a fresh execution holds only the floor F — so
        the bound that saturates a fleet of FRESH executions is the
        UNMEASURED-EXPOSURE CAP U (2 GiB default), and the refusal it
        produces is ``budget-reservation-saturated`` (PROJECTION): the
        measured usage is ZERO, so the ``budget-exhausted`` code —
        reserved for the genuine measured shortage — must NOT fire.
        The live executions CONTINUE (each is kernel-capped by its own
        ``MemoryMax``); only the admission is refused.
        """
        ledger = _ledger()
        available = 4 * GIB
        footprint = 1 * GIB
        granted = 0
        reserved = 0
        refused = None
        for index in range(64):
            result = ledger.admit(
                lane_key="i-%d" % index,
                requested_ceiling_bytes=256 * MIB,
                mem_available_bytes=available,
                daemon_anon_bytes=footprint,
                reserve_bytes=RESERVE,
            )
            if result.admitted:
                granted += 1
                reserved += result.reserved_bytes
                continue
            refused = result
            break
        assert refused is not None, "the fleet budget must saturate"
        assert refused.reason == REASON_BUDGET_RESERVATION_SATURATED, refused.reason
        assert refused.budget.execution_ceiling_bytes == 0
        # THE UNMEASURED CAP is what saturated: 8 fresh executions hold
        # 8 × 256 MiB = 2 GiB of provisional paper, and adding the
        # 9th's floor exceeds min(U = 2 GiB, L − F).
        assert granted == 8, (granted, refused.reason)
        snapshot = refused.budget.as_dict()
        assert snapshot["fleet_unmeasured_bytes"] == 8 * 256 * MIB, snapshot
        # The CAP predicate that fired: provisional + F > min(U, L − F).
        assert snapshot["fleet_unmeasured_bytes"] + 256 * MIB > min(
            2 * GIB, snapshot["fleet_limit_bytes"] - 256 * MIB
        ), snapshot
        # The live executions CONTINUE — their reservations stand.
        assert ledger.live_grants() == granted
        assert ledger.fleet_reserved_bytes() == reserved
        # SATURATION: the fleet consumes memory, so A falls and the fleet
        # budget falls BELOW the reservations already granted ⇒ the
        # remaining is NEGATIVE and the new spawn is refused (the
        # projection paper — measured is still 0 — so the reason stays
        # the SATURATED code, never the measured-shortage code).
        starved = ledger.admit(
            lane_key="i-starved",
            requested_ceiling_bytes=256 * MIB,
            mem_available_bytes=2 * GIB,
            daemon_anon_bytes=footprint,
            reserve_bytes=RESERVE,
        )
        assert starved.admitted is False
        assert starved.reason == REASON_BUDGET_RESERVATION_SATURATED
        assert starved.budget.fleet_remaining_bytes < 0, (
            "the fleet is OVER its own budget (the saturation signal)"
        )
        # The live executions still continue — their reservations stand.
        assert ledger.live_grants() == granted
        assert ledger.fleet_reserved_bytes() == reserved

    def test_the_default_reserve_is_the_documented_half_gibibyte(self):
        assert DEFAULT_FLEET_RESERVE_BYTES == 512 * MIB


# ── The DURABLE publisher ──────────────────────────────────────────────────


class TestDurablePublisher:
    def test_the_resolved_path_is_never_under_releases_or_tmp(self, tmp_path):
        """(i) the resolved path is NOT under releases/ and NOT under /tmp."""
        path = resolve_snapshot_path(
            None,
            module_file=tmp_path / "pkg" / "daemon" / "api.py",
            data_dir=str(tmp_path / "data"),
        )
        assert path is not None
        assert "releases" not in path.parts
        assert not str(path).startswith("/tmp")
        assert path.name == "state.json"
        # The DEFAULT resolution (no configured path, no data dir) is
        # ALSO never volatile.
        default = resolve_snapshot_path(None, module_file=tmp_path / "x" / "y.py")
        if default is not None:
            assert "releases" not in default.parts
            assert not str(default).startswith("/tmp")

    def test_publish_writes_a_file_that_parses(self, tmp_path):
        """(ii) publish ⇒ the file exists and parses."""
        target = tmp_path / "state" / "state.json"
        publisher = BudgetPublisher(target, boot_epoch=1234, instance_id="daemon-7", snapshot_writer=make_durable_snapshot_writer(target))
        document = {
            "schema_version": 1,
            "generated_at": 1.0,
            "boot_epoch": 1234,
            "instance_id": "daemon-7",
            "fleet_limit_bytes": 10,
            "fleet_reserved_bytes": 0,
            "fleet_remaining_bytes": 10,
            "lane_limit_bytes": 5,
            "lanes": [],
            "executions": [],
        }
        assert publisher.publish(document) is True
        assert target.exists()
        parsed = json.loads(target.read_text(encoding="utf-8"))
        assert parsed["instance_id"] == "daemon-7"
        assert publisher.published is True

    def test_the_snapshot_survives_the_writers_exit(self, tmp_path):
        """(iii) write, drop the writer, re-read — the file is still there."""
        target = tmp_path / "state" / "state.json"
        publisher = BudgetPublisher(target, boot_epoch=99, instance_id="daemon-1", snapshot_writer=make_durable_snapshot_writer(target))
        assert publisher.publish({"schema_version": 1, "instance_id": "daemon-1"})
        publisher.close()
        del publisher
        parsed = json.loads(target.read_text(encoding="utf-8"))
        assert parsed["instance_id"] == "daemon-1"

    def test_a_reader_never_observes_a_partial_file(self, tmp_path):
        """(iv) atomicity: the reader always sees a COMPLETE document."""
        target = tmp_path / "state" / "state.json"
        publisher = BudgetPublisher(target, boot_epoch=5, instance_id="daemon-2", snapshot_writer=make_durable_snapshot_writer(target))
        document = {
            "schema_version": 1,
            "instance_id": "daemon-2",
            # The shared channel caps a snapshot at 256 KiB (fix cluster G):
            # the seam's writer REFUSES an oversized payload, so the
            # atomicity pin uses a document that fits the cap.  (The live
            # fleet is bounded by the budget — every execution holds at
            # least 256 MiB — so the real snapshot is far below the cap.)
            "executions": [
                {"tracking_id": "t-%d" % index, "usage_bytes": index}
                for index in range(3000)
            ],
        }
        assert publisher.publish(document) is True
        stop = threading.Event()
        failures: list = []

        def _reader():
            while not stop.is_set():
                try:
                    text = target.read_text(encoding="utf-8")
                except OSError:
                    continue
                try:
                    parsed = json.loads(text)
                except ValueError as exc:
                    failures.append(exc)
                    return
                if parsed.get("schema_version") != 1:
                    failures.append(AssertionError("incomplete document"))
                    return

        reader = threading.Thread(target=_reader, daemon=True)
        reader.start()
        try:
            for _ in range(8):
                assert publisher.publish(document) is True
        finally:
            stop.set()
            reader.join(timeout=5.0)
        assert failures == [], failures
        # No temp file is left behind.
        leftovers = [p.name for p in target.parent.iterdir() if p.name.endswith(".tmp")]
        assert leftovers == []

    def test_a_volatile_path_is_refused(self, tmp_path, caplog):
        """(v) a path under /tmp (or releases/) is REFUSED — loudly."""
        volatile = Path("/tmp") / "ram-guard-volatile" / "state.json"
        assert volatile_path_reason(volatile) is not None
        publisher = BudgetPublisher(volatile, boot_epoch=1, instance_id="daemon-3")
        assert publisher.publish({"schema_version": 1}) is False
        assert publisher.published is False
        assert publisher.publish_failures == 1
        assert "VOLATILE" in caplog.text

    def test_the_freshness_fields_are_present_and_distinguishable(self, tmp_path):
        """(vi) timestamp + boot epoch + instance id — a reader can tell a
        live snapshot from a stale one."""
        target = tmp_path / "state" / "state.json"
        publisher = BudgetPublisher(target, boot_epoch=4242, instance_id="daemon-9", snapshot_writer=make_durable_snapshot_writer(target))
        assert publisher.publish(
            {
                "schema_version": 1,
                "generated_at": 1000.5,
                "boot_epoch": 4242,
                "instance_id": "daemon-9",
            }
        ) is True
        parsed = json.loads(target.read_text(encoding="utf-8"))
        assert parsed["generated_at"] == 1000.5
        assert parsed["boot_epoch"] == 4242
        assert parsed["instance_id"] == "daemon-9"
        # A DIFFERENT daemon life ⇒ a different boot epoch ⇒ distinguishable.
        other = BudgetPublisher(target, boot_epoch=9999, instance_id="daemon-10", snapshot_writer=make_durable_snapshot_writer(target))
        assert other.publish(
            {
                "schema_version": 1,
                "generated_at": 2000.5,
                "boot_epoch": 9999,
                "instance_id": "daemon-10",
            }
        ) is True
        parsed2 = json.loads(target.read_text(encoding="utf-8"))
        assert parsed2["boot_epoch"] != parsed["boot_epoch"]
        assert parsed2["instance_id"] != parsed["instance_id"]
