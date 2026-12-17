# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""The leak closure + the reconciliation (ram-gate-reservation, v0.32.49).

**The three register shapes (§6) — the leak class this closes.**  The
admission runs BEFORE the registration, so every shape below stranded a
grant until the daemon restart on the pre-fix tree:

1. ``register`` returns ``None``  (guard inactive / missing ids / the
   absent leader);
2. ``register`` raises            (the bash lane's fail-open except arm);
3. ``register`` is NEVER CALLED   (``instance_id is None`` at the
   registration gate, or the launch failed).

The fix is LEDGER-FIRST: the admission mints an in-flight entry keyed by
``reservation_id``; every release path pops it BY ID (never an amount
match); the lane's finally repeats the release idempotently; and the TTL
safety net (5 s, ``INFLIGHT_TTL_S``) reclaims whatever none of them
touched — counted in ``ram_budget_inflight_reclaimed``.

**The reconciliation (§3.2) runs on the 1 Hz MEASUREMENT tick** — NOT the
25-tick liveness sweep (that keeps its dead-group release role only).  It
re-derives every lane's ``reserved_bytes`` from (records ∪ in-flight) and
writes ONLY ledger state (plus each record's ``reservation_bytes`` paper
projection) — NEVER a live record's ``ceiling_bytes`` / ``MemoryMax`` /
kill threshold.

House fences: no subprocesses, no signals, no host mutation — the guard
runs over a synthetic procfs tree (the house ``make_guard`` fixture).
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

import importlib

# ``daemon/tools/__init__.py`` re-exports the ``bash`` TOOL on the
# package, so ``import daemon.tools.bash as m`` binds the TOOL, not the
# module (PEP-328 attribute resolution) — import_module gets the module.
bash_mod = importlib.import_module("daemon.tools.bash")

from daemon.services.ram_guard import set_ram_guard
from daemon.services.ram_guard.budget import BudgetLedger, INFLIGHT_TTL_S
from daemon.services.ram_guard.guard import RamGuard
from tests.unit.services.test_ram_guard_guard import (
    CEILING_BYTES,
    make_guard,
    register,
)

MIB = 1024 * 1024
#: The admission floor F (256 MiB) — also a fresh execution's paper.
FLOOR = 256 * MIB

#: The PAPER floor — the paper an UNMEASURED execution holds (the
#: fleet-reservation lane's split).  The import is GUARDED so this file
#: still runs against the PRE-FIX tree (where the paper floor IS F).
try:
    from daemon.services.ram_guard.budget import PAPER_FLOOR_CAP_BYTES
except ImportError:  # pragma: no cover — the pre-fix tree
    PAPER_FLOOR_CAP_BYTES = FLOOR

#: The paper floor the LEDGER uses — DERIVED from the code, never a literal.
PAPER_FLOOR = min(FLOOR, PAPER_FLOOR_CAP_BYTES)


#: The SYNTHETIC MemAvailable the guard-level fixtures answer.  (The
#: guard's own ``_available_bytes`` seam is patched: on a host without
#: procfs the platform seam returns ``None`` ⇒ the fail-closed L = 0 —
#: the tests here need a healthy-host admission, and the HOST's memory
#: is never the test's business.)
AVAILABLE = 8 * 1024 * MIB


@pytest.fixture
def installed_guard(tmp_path, monkeypatch):
    """A REAL guard installed into the bash lane's module slot.

    The bash lane reads the guard through the facade (``get_ram_guard``);
    installing a real one lets the leak tests drive the lane's OWN
    helpers (``_ram_register_spawn`` / ``_ram_lane_release``) — the
    production seams, not test doubles.
    """
    guard, _root = make_guard(
        tmp_path, platform="linux", daemon_footprint=_FixedFootprint(256 * MIB)
    )
    monkeypatch.setattr(guard, "_available_bytes", lambda: AVAILABLE)
    set_ram_guard(guard)
    yield guard
    set_ram_guard(None)


class _FixedFootprint:
    """A KNOWN daemon footprint — the host's own is not the test's business."""

    def __init__(self, value: int) -> None:
        self._value = int(value)

    def anon_bytes(self):
        return self._value


def _fleet_reserved(guard) -> int:
    return int(guard.budget_snapshot().as_dict()["fleet_reserved_bytes"])


def _admit(guard, tracking_id="t-1", instance_id="i-1"):
    outcome = guard.admit(
        tracking_id=tracking_id, instance_id=instance_id, lane="bash"
    )
    assert outcome.admitted is True, outcome.reason
    assert outcome.reservation_id, outcome
    assert outcome.reserved_bytes > 0, outcome
    return outcome


# ── The three register shapes (§6) ─────────────────────────────────────────


class TestTheThreeRegisterShapes:
    def test_shape_register_returns_none_releases_the_grant(
        self, installed_guard
    ):
        """``register`` → ``None`` ⇒ the grant is back — no restart."""
        guard = installed_guard
        outcome = _admit(guard)
        assert _fleet_reserved(guard) == outcome.reserved_bytes
        # The bash lane's helper — the MISSING-ID arm returns None.  The
        # helper releases the admission's entry BEFORE returning.
        record = bash_mod._ram_register_spawn(
            tracking_id="t-1",
            instance_id=None,
            pid=4242,
            pgid=4242,
            start_time_jiffies=None,
            ceiling_bytes=CEILING_BYTES,
            lane_key=outcome.lane_key,
            reservation_id=outcome.reservation_id,
        )
        assert record is None
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)
        # The release is IDEMPOTENT — the finally repeats it.
        assert guard.release_grant(outcome.reservation_id) is False
        assert _fleet_reserved(guard) == 0

    def test_shape_register_raises_releases_the_grant(
        self, installed_guard, monkeypatch
    ):
        """``register`` raises ⇒ the fail-open arm releases the grant."""
        guard = installed_guard
        outcome = _admit(guard)

        def _explode(**kwargs):
            raise RuntimeError("the registration exploded")

        monkeypatch.setattr(bash_mod, "_ram_register", _explode)
        record = bash_mod._ram_register_spawn(
            tracking_id="t-1",
            instance_id="i-1",
            pid=4242,
            pgid=4242,
            start_time_jiffies=None,
            ceiling_bytes=CEILING_BYTES,
            lane_key=outcome.lane_key,
            reservation_id=outcome.reservation_id,
        )
        assert record is None
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)

    def test_shape_register_never_called_releases_the_grant(
        self, installed_guard
    ):
        """``register`` never called ⇒ the finally's release covers it.

        The ``instance_id is None`` registration gate (``bash.py``) runs
        the admission UNCONDITIONALLY — the pre-fix tree stranded the
        grant here because the record-conditional release had no record
        to act on.  The LEDGER-FIRST release does not need one.
        """
        guard = installed_guard
        outcome = _admit(guard)
        assert _fleet_reserved(guard) == outcome.reserved_bytes
        # The lane's finally: tracking_id is None (no instance) but the
        # reservation id is known — the LEDGER release still runs.
        released = bash_mod._ram_lane_release(None, outcome.reservation_id)
        assert released is True
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)

    def test_a_registered_record_survives_the_lane_release(
        self, installed_guard
    ):
        """The B21 boundary holds: a LIVE watch is never ended by the lane.

        The LEDGER release is unconditional; the RECORD release stays
        conditional — a registered, never-sampled record is left alone
        (its group membership is UNKNOWN — the ``cmd &`` shape).
        """
        guard = installed_guard
        outcome = _admit(guard)
        record = register(
            guard,
            tracking_id="t-1",
            instance_id="i-1",
            lane="bash",
            ceiling_bytes=CEILING_BYTES,
            reserved_bytes=outcome.reserved_bytes,
            lane_key=outcome.lane_key,
        )
        assert record is not None
        # The hand-off: the in-flight entry is gone; the record owns the
        # derived paper — derived from the RECORD's registered ceiling
        # (512 KiB here), not the admission's provisional paper.
        assert _fleet_reserved(guard) == min(FLOOR, CEILING_BYTES), (
            _fleet_reserved(guard)
        )
        # The lane exit ASKS — and must NOT end the live watch.
        released = bash_mod._ram_lane_release("t-1", outcome.reservation_id)
        assert released is False
        assert guard.read_verdict("t-1") is record
        # ...but the LEDGER entry is still gone (already handed off).
        assert guard.release_grant(outcome.reservation_id) is False


# ── The TTL safety net (§6, the never-released backstop) ───────────────────


class TestTheTtlSafetyNet:
    def _ledger(self):
        now = [1000.0]

        def _clock():
            return now[0]

        return BudgetLedger(clock=_clock), now

    def test_a_never_registered_entry_is_reclaimed_after_the_ttl(self):
        ledger, now = self._ledger()
        result = ledger.admit(
            lane_key="i-1",
            requested_ceiling_bytes=512 * MIB,
            mem_available_bytes=8 * 1024 * MIB,
            daemon_anon_bytes=256 * MIB,
            reserve_bytes=512 * MIB,
            now=now[0],
        )
        assert result.admitted is True
        assert ledger.fleet_reserved_bytes() == result.reserved_bytes
        # Just inside the TTL: the entry SURVIVES.
        now[0] += INFLIGHT_TTL_S - 0.5
        assert ledger.reconcile([], now=now[0]) == 0
        assert ledger.fleet_reserved_bytes() == result.reserved_bytes
        # Past the TTL with NO record: reclaimed (the leak backstop).
        now[0] += 1.0
        reclaimed = ledger.reconcile([], now=now[0])
        assert reclaimed == 1
        assert ledger.fleet_reserved_bytes() == 0, ledger.fleet_reserved_bytes()
        assert ledger.take_pending_reclaims() == 1
        # Idempotent: a second sweep reclaims nothing.
        now[0] += 10.0
        assert ledger.reconcile([], now=now[0]) == 0

    def test_a_registered_entry_survives_the_ttl(self):
        """The TTL never drops the paper of a live, watched execution."""
        ledger, now = self._ledger()
        result = ledger.admit(
            lane_key="i-1",
            requested_ceiling_bytes=512 * MIB,
            mem_available_bytes=8 * 1024 * MIB,
            daemon_anon_bytes=256 * MIB,
            reserve_bytes=512 * MIB,
            reservation_id="t-1",
            now=now[0],
        )
        assert result.admitted is True
        from tests.unit.services.test_ram_guard_reservation_ledger import (
            _ViewRecord,
        )

        # The registration hand-off: the record exists (samples=0 — the
        # first sample has not landed) and carries the SAME id.
        view = [_ViewRecord("t-1", "i-1", ceiling_bytes=512 * MIB)]
        now[0] += 60.0  # FAR past the TTL
        reclaimed = ledger.reconcile(view, now=now[0])
        assert reclaimed == 0
        # The record's paper (min(F, ceiling)) STANDS.
        assert ledger.fleet_reserved_bytes() == result.reserved_bytes, (
            "the TTL net dropped a REGISTERED execution's paper"
        )

    def test_the_guard_counters_the_reclaim(self, tmp_path, monkeypatch):
        """The reclaim surfaces in ``ram_budget_inflight_reclaimed``."""
        guard, _root = make_guard(
            tmp_path, platform="linux", daemon_footprint=_FixedFootprint(256 * MIB)
        )
        monkeypatch.setattr(guard, "_available_bytes", lambda: AVAILABLE)
        outcome = _admit(guard)
        assert outcome.reservation_id
        assert guard.counters_snapshot()["ram_budget_inflight_reclaimed"] == 0
        # Far past the TTL, no registration: the tick's reconcile reclaims.
        guard._reconcile_budget(time.time() + INFLIGHT_TTL_S + 10.0)
        assert guard.counters_snapshot()["ram_budget_inflight_reclaimed"] == 1
        assert _fleet_reserved(guard) == 0

    def test_the_admit_time_sweep_hands_off_a_registered_entry_never_reclaims(
        self,
    ):
        """M4 — the admit-time sweep never reclaims a LIVE entry.

        The invariant: an entry whose id the registry view already owns
        is a REGISTERED, LIVE execution — the admit-time sweep HANDS IT
        OFF (pops silently; the record owns the derived paper), it never
        counts a leak and never logs "RECLAIMED" for a live execution.
        The pre-fix sweep was view-blind: any entry older than the TTL
        was reclaimed at admit, mislabelling a live execution's paper as
        a leak (and dropping the hand-off the record still needed).
        """
        from tests.unit.services.test_ram_guard_reservation_ledger import (
            _ViewRecord,
        )

        ledger, now = self._ledger()
        result = ledger.admit(
            lane_key="i-1",
            requested_ceiling_bytes=512 * MIB,
            mem_available_bytes=8 * 1024 * MIB,
            daemon_anon_bytes=256 * MIB,
            reserve_bytes=512 * MIB,
            reservation_id="t-1",
            now=now[0],
        )
        assert result.admitted is True
        # The record EXISTS (registered) but the hand-off has not popped
        # the in-flight entry yet (the registration's own release raced
        # / was missed).  Far past the TTL, a SECOND admission runs:
        view = [_ViewRecord("t-1", "i-1", ceiling_bytes=512 * MIB)]
        now[0] += 60.0
        second = ledger.admit(
            lane_key="i-2",
            requested_ceiling_bytes=512 * MIB,
            mem_available_bytes=8 * 1024 * MIB,
            daemon_anon_bytes=256 * MIB,
            reserve_bytes=512 * MIB,
            registry_view=view,
            now=now[0],
        )
        assert second.admitted is True, second.reason
        # THE INVARIANT: the live entry was handed off, NOT reclaimed —
        # no leak counter, and the record's paper STANDS (min(F, 512 MiB)
        # = F here) beside the second admission's own paper.
        assert ledger.take_pending_reclaims() == 0, (
            "the admit-time sweep RECLAIMED a registered (live) entry"
        )
        assert ledger.reclaimed_total == 0
        remaining_ids = {
            entry.reservation_id for entry in ledger.inflight_entries()
        }
        assert remaining_ids == {second.reservation_id}, remaining_ids
        assert ledger.fleet_reserved_bytes() == (
            min(PAPER_FLOOR, 512 * MIB) + second.reserved_bytes
        ), ledger.fleet_reserved_bytes()

    def test_the_admit_time_sweep_still_reclaims_a_true_leak(self):
        """The M4 control: an UNREGISTERED, expired entry is still reclaimed.

        The invariant tightens the LIVE-entry shape only — the leak
        backstop (never registered AND never released, past the TTL)
        must keep firing at admit.
        """
        ledger, now = self._ledger()
        result = ledger.admit(
            lane_key="i-1",
            requested_ceiling_bytes=512 * MIB,
            mem_available_bytes=8 * 1024 * MIB,
            daemon_anon_bytes=256 * MIB,
            reserve_bytes=512 * MIB,
            reservation_id="t-leak",
            now=now[0],
        )
        assert result.admitted is True
        now[0] += 60.0  # far past the TTL, NO record in the view
        second = ledger.admit(
            lane_key="i-2",
            requested_ceiling_bytes=512 * MIB,
            mem_available_bytes=8 * 1024 * MIB,
            daemon_anon_bytes=256 * MIB,
            reserve_bytes=512 * MIB,
            now=now[0],
        )
        assert second.admitted is True
        assert ledger.take_pending_reclaims() == 1
        assert ledger.fleet_reserved_bytes() == second.reserved_bytes


# ── The reconciliation writes ONLY ledger state ────────────────────────────


class TestTheReconciliationWritesLedgerOnly:
    def test_the_tick_never_moves_a_live_records_ceiling(self, tmp_path, monkeypatch):
        """The amendment invariant: re-derivation never moves a ceiling.

        A sampled record's paper is re-derived (``reservation_bytes``);
        its ``ceiling_bytes`` — the kernel's ``MemoryMax`` and the
        ladder's anchor — NEVER changes.

        M2(i) — the claim is DISCRIMINATING: the record registers with a
        ceiling ABOVE the admission floor, so the derived paper
        (``min(F, ceiling)`` = F) and the ceiling are DISTINCT values —
        the ``reservation_bytes != ceiling_bytes`` precondition below
        fails vacuously-true when the register ceiling is BELOW the
        floor (paper == ceiling, and a reconcile that copied the paper
        onto the ceiling would be invisible).  The precondition turns
        that shape RED.
        """
        guard, root = make_guard(
            tmp_path, platform="linux", daemon_footprint=_FixedFootprint(256 * MIB)
        )
        monkeypatch.setattr(guard, "_available_bytes", lambda: AVAILABLE)
        outcome = _admit(guard)
        # M2(i): a ceiling ABOVE the floor — the paper (F) and the
        # ceiling can never coincide.
        register_ceiling = 512 * MIB
        assert register_ceiling > FLOOR
        record = register(
            guard,
            tracking_id="t-1",
            instance_id="i-1",
            lane="bash",
            ceiling_bytes=register_ceiling,
            reserved_bytes=outcome.reserved_bytes,
            lane_key=outcome.lane_key,
        )
        ceiling_before = record.ceiling_bytes
        assert ceiling_before == register_ceiling
        guard._tick_once()
        assert record.samples > 0
        assert record.ceiling_bytes == ceiling_before, (
            "the reconciliation moved a live record's ceiling"
        )
        # The paper projection is the ledger's derived truth.
        papers = guard._budget.reservation_papers(guard._registry_view())
        assert record.reservation_bytes == papers["t-1"], (
            record.reservation_bytes,
            papers,
        )
        assert record.reservation_bytes > 0
        # THE M2(i) PRECONDITION: paper and ceiling are DISTINCT — the
        # "never moves" claim is about a value the paper cannot be
        # confused with.
        assert record.reservation_bytes != record.ceiling_bytes, (
            "VACUOUS — the derived paper equals the record's ceiling; "
            "register with a ceiling ABOVE the admission floor so the "
            "ceiling-move mutation is visible"
        )

    def test_lane_reserved_bytes_is_derived_never_accumulated(
        self, tmp_path, monkeypatch
    ):
        """``lane.reserved_bytes`` == Σ derived papers after one tick."""
        guard, _root = make_guard(
            tmp_path, platform="linux", daemon_footprint=_FixedFootprint(256 * MIB)
        )
        monkeypatch.setattr(guard, "_available_bytes", lambda: AVAILABLE)
        first = _admit(guard, tracking_id="t-1")
        second = _admit(guard, tracking_id="t-2")
        register(
            guard,
            tracking_id="t-1",
            instance_id="i-1",
            lane="bash",
            ceiling_bytes=CEILING_BYTES,
            reserved_bytes=first.reserved_bytes,
            lane_key=first.lane_key,
        )
        register(
            guard,
            tracking_id="t-2",
            instance_id="i-1",
            lane="bash",
            ceiling_bytes=CEILING_BYTES,
            reserved_bytes=second.reserved_bytes,
            lane_key=second.lane_key,
        )
        guard._tick_once()
        state = guard._budget.snapshot_state()
        lane = state["lanes"]["i-1"]
        # Two unsampled records: their paper derives from the RECORD's
        # registered ceiling (512 KiB each here), not the admission's
        # provisional paper.
        assert lane["reserved_bytes"] == 2 * min(FLOOR, CEILING_BYTES), lane
        assert guard._budget.fleet_reserved_bytes() == lane["reserved_bytes"]

    def test_the_reconciliation_runs_per_tick_not_per_sweep(
        self, tmp_path, monkeypatch
    ):
        """M2(ii) — the reconcile is the 1 Hz MEASUREMENT tick's work.

        The hand-off/reclaim lands after EXACTLY ONE ``_tick_once()``
        while ``_ticks < sweep_every_ticks`` — pinning the reconciliation
        to the measurement tick, NOT the 25-tick liveness sweep.  The
        mutation this kills: moving ``_reconcile_budget`` inside the
        ``_ticks % sweep_every_ticks == 0`` branch (tick 1 is not a
        sweep tick ⇒ the reclaim never fires ⇒ the paper strands).
        """
        guard, _root = make_guard(
            tmp_path, platform="linux", daemon_footprint=_FixedFootprint(256 * MIB)
        )
        monkeypatch.setattr(guard, "_available_bytes", lambda: AVAILABLE)
        outcome = _admit(guard)
        assert _fleet_reserved(guard) == outcome.reserved_bytes
        # The TTL floor is 0 ⇒ the FIRST reconcile reclaims the
        # never-registered entry (an age of one tick exceeds it).
        monkeypatch.setattr(
            guard._budget, "_inflight_ttl_seconds", 0.0
        )
        sweep_every = int(guard._sweep_every_ticks)
        # THE PRECONDITION: tick 1 cannot be the sweep — if this ever
        # fails, the pin below is vacuous (one tick IS the sweep).
        assert sweep_every > 1, sweep_every
        guard._tick_once()
        assert guard._ticks == 1, guard._ticks
        assert guard._ticks < sweep_every, (
            guard._ticks,
            sweep_every,
        )
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)
        assert guard.counters_snapshot()["ram_budget_inflight_reclaimed"] == 1

    def test_a_reconcile_exception_never_breaks_the_tick(
        self, tmp_path, monkeypatch, caplog
    ):
        """M5 — the reconcile is BEST-EFFORT inside the tick body.

        An exception out of the budget reconciliation must NOT skip the
        heartbeat stamp, skip the snapshot publish, or count a missed
        sample: a degraded OBSERVER read-side must never masquerade as a
        failed MEASUREMENT tick (the pre-fix shape let the exception
        escape ``_tick_once`` into the tick loop's handler, which
        incremented ``missed_samples`` and left ``last_tick_at`` stale).
        """
        import logging as _logging

        guard, _root = make_guard(
            tmp_path, platform="linux", daemon_footprint=_FixedFootprint(256 * MIB)
        )
        monkeypatch.setattr(guard, "_available_bytes", lambda: AVAILABLE)
        outcome = _admit(guard)
        assert outcome.reserved_bytes > 0

        def _explode(registry_view, now=None):
            raise RuntimeError("the reconciliation exploded")

        monkeypatch.setattr(guard._budget, "reconcile", _explode)
        with caplog.at_level(_logging.WARNING, logger="daemon.services.ram_guard.guard"):
            guard._tick_once()
        # The heartbeat stamp LANDED (C6's truthfulness is preserved).
        assert guard._last_tick_at is not None
        # NO missed sample: the measurement tick completed.
        assert guard._missed_samples == 0, guard._missed_samples
        # The failure is LOUD (a WARNING), never silent.
        assert any(
            "budget reconciliation failed" in record.getMessage()
            for record in caplog.records
        ), [record.getMessage() for record in caplog.records]

    def test_the_observer_snapshot_carries_the_measured_split(
        self, tmp_path, monkeypatch
    ):
        """M6 — the published document carries the measured / provisional split.

        Additive fields on ``BudgetSnapshotDocument`` (schema version
        stays 1): ``fleet_measured_bytes`` = Σ sampled
        ``last_total_bytes``; ``fleet_unmeasured_bytes`` = Σ provisional
        paper (the in-flight entries + registered-unsampled records).
        """
        from daemon.services.ram_guard.snapshot import SNAPSHOT_SCHEMA_VERSION

        guard, _root = make_guard(
            tmp_path, platform="linux", daemon_footprint=_FixedFootprint(256 * MIB)
        )
        monkeypatch.setattr(guard, "_available_bytes", lambda: AVAILABLE)
        first = _admit(guard, tracking_id="t-1")
        register(
            guard,
            tracking_id="t-1",
            instance_id="i-1",
            lane="bash",
            ceiling_bytes=CEILING_BYTES,
            reserved_bytes=first.reserved_bytes,
            lane_key=first.lane_key,
        )
        guard._tick_once()
        record = guard.read_verdict("t-1")
        assert record is not None and record.samples > 0
        # A SECOND admission stays in-flight (never registered) — the
        # provisional side of the split.
        second = _admit(guard, tracking_id="t-2")
        assert second.reserved_bytes > 0
        document = guard.budget_snapshot().as_dict()
        assert document["schema_version"] == SNAPSHOT_SCHEMA_VERSION, document
        # MEASURED: the sampled record's accounted usage.
        assert document["fleet_measured_bytes"] == record.last_total_bytes, document
        assert document["fleet_measured_bytes"] > 0
        # UNMEASURED: the in-flight entry's provisional paper (the
        # registered record is sampled ⇒ it no longer counts there).
        assert document["fleet_unmeasured_bytes"] == second.reserved_bytes, document
        # Cross-consistency INSIDE the document: the measured figure is
        # the sampled execution's accounted usage — the same number the
        # executions list carries.
        execution_usages = {
            entry["tracking_id"]: entry["usage_bytes"]
            for entry in document["executions"]
        }
        assert execution_usages.get("t-1") == document["fleet_measured_bytes"], (
            execution_usages,
            document["fleet_measured_bytes"],
        )

    def test_the_snapshot_document_defaults_carry_the_split_keys(self):
        """M6 — the additive fields default to 0; the schema version stays 1.

        A v1 reader written before this addition parses every document
        unchanged (the fields are additive with ZERO defaults).
        """
        from daemon.services.ram_guard.snapshot import (
            BudgetSnapshotDocument,
            SNAPSHOT_SCHEMA_VERSION,
            build_budget_snapshot,
        )

        document = build_budget_snapshot(
            fleet_limit_bytes=1024,
            fleet_reserved_bytes=512,
            fleet_remaining_bytes=512,
            lane_limit_bytes=256,
        )
        assert isinstance(document, BudgetSnapshotDocument)
        assert document.fleet_measured_bytes == 0
        assert document.fleet_unmeasured_bytes == 0
        assert document.schema_version == SNAPSHOT_SCHEMA_VERSION == 1
        as_dict = document.as_dict()
        assert as_dict["fleet_measured_bytes"] == 0
        assert as_dict["fleet_unmeasured_bytes"] == 0


# ── H2 — the reconcile fence lives at the SINGLE chokepoint ────────────────


class TestTheReconcileChokepointFence:
    """H2 (ram-gate-reservation convergence) — the chokepoint fence.

    ``_reconcile_budget`` owns the try/except, so EVERY caller inherits
    it.  The admit leg surfaces a TYPED refusal (``budget-inconsistent``)
    instead of an untyped crash; the tick leg completes without counting
    a missed sample; the release legs swallow + WARNING.
    """

    def test_a_reconcile_exception_on_the_admit_leg_yields_a_typed_refusal(
        self, installed_guard, monkeypatch
    ):
        """The admit leg surfaces ``budget-inconsistent``, never a crash."""
        guard = installed_guard

        def _explode(registry_view, now=None):
            raise RuntimeError("the reconciliation exploded")

        monkeypatch.setattr(guard._budget, "reconcile", _explode)
        outcome = guard.admit(tracking_id="t-x", instance_id="i-x", lane="bash")
        assert outcome.admitted is False, outcome
        assert outcome.reason == "budget-inconsistent", outcome.reason
        assert outcome.budget["budget_kind"] == "inconsistent", outcome.budget
        # The refused admission reserved NOTHING.
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)

    def test_a_reconcile_exception_on_the_release_grant_leg_swallows(
        self, installed_guard, monkeypatch, caplog
    ):
        """The release_grant leg swallows the failure + logs the WARNING."""
        import logging as _logging

        guard = installed_guard
        outcome = _admit(guard)
        assert outcome.reservation_id

        def _explode(registry_view, now=None):
            raise RuntimeError("the reconciliation exploded")

        monkeypatch.setattr(guard._budget, "reconcile", _explode)
        with caplog.at_level(_logging.WARNING, logger="daemon.services.ram_guard.guard"):
            released = guard.release_grant(outcome.reservation_id)
        # The release SUCCEEDED (the entry is popped by id) and the
        # reconcile failure did not escape the caller.
        assert released is True
        assert any(
            "budget reconciliation failed" in record.getMessage()
            for record in caplog.records
        ), [record.getMessage() for record in caplog.records]


# ── The admission OFF short-circuits (§6 leak table, last row) ─────────────


class TestTheAdmissionOffShortCircuit:
    def test_a_disabled_guard_admits_with_no_ledger_entry(self, tmp_path):
        """``enabled=False`` ⇒ admitted, reserved 0, NO entry, NO leak.

        The pre-fix shape admitted on a disabled guard and then
        ``register()`` refused — the register-never-called leak shape.

        M8 contract: the budget block is the SNAPSHOT SHAPE with
        ``budget_kind=""`` — never the keyless ``{}`` (every consumer
        reads a coherent admitted snapshot).
        """
        guard, _root = make_guard(tmp_path, enabled=False)
        outcome = guard.admit(tracking_id="t-1", instance_id="i-1", lane="bash")
        assert outcome.admitted is True
        assert outcome.reserved_bytes == 0
        assert outcome.reservation_id == ""
        assert outcome.budget["budget_kind"] == ""
        assert outcome.budget["fleet_reserved_bytes"] == 0
        assert outcome.budget["execution_ceiling_bytes"] == 0
        assert guard._budget.fleet_reserved_bytes() == 0
        assert guard._budget.live_grants() == 0

    def test_the_admission_gate_off_admits_with_no_ledger_entry(self, tmp_path):
        """``admission_gate=False`` ⇒ the v0.31.68 posture (no refusal).

        M7 contract: the gate-OFF admission pays NO host read — the
        ceiling is the guard's ONE BOOT-TIME SNAPSHOT (the fixture's
        ``resolved_ceiling=(3072 MiB, "derived-meminfo")``), and
        ``mem_available_bytes`` is 0 (honest: it was not read).
        """
        guard, _root = make_guard(tmp_path, admission_gate=False)
        outcome = guard.admit(tracking_id="t-1", instance_id="i-1", lane="bash")
        assert outcome.admitted is True
        assert outcome.reserved_bytes == 0
        assert outcome.reservation_id == ""
        assert guard._budget.fleet_reserved_bytes() == 0
        # The ceiling is still resolved — the containment still arms —
        # from the BOOT snapshot, never a per-admission read (M7).
        assert outcome.ceiling_bytes == 3072 * MIB
        assert outcome.ceiling_source == "derived-meminfo"
        assert outcome.mem_available_bytes == 0
        # M8: the budget block is the snapshot shape, not a keyless dict.
        assert outcome.budget["budget_kind"] == ""

    def test_the_gate_off_admission_reads_no_host_memory(self, tmp_path, monkeypatch):
        """M7 — a gate-OFF admission performs ZERO MemAvailable / footprint reads.

        The mutation this kills: moving the reads back ABOVE the
        short-circuit re-enables the per-admission cost (and the
        footprint reader's fail-closed ERROR line) on a path that
        reserves nothing.
        """
        guard, _root = make_guard(tmp_path, admission_gate=False)
        available_reads: list[int] = []
        footprint_reads: list[int] = []

        def _counting_available():
            available_reads.append(1)
            return 8 * 1024 * MIB

        def _counting_footprint():
            footprint_reads.append(1)
            return 256 * MIB

        monkeypatch.setattr(guard, "_available_bytes", _counting_available)
        monkeypatch.setattr(guard, "_daemon_anon_bytes", _counting_footprint)
        outcome = guard.admit(tracking_id="t-1", instance_id="i-1", lane="bash")
        assert outcome.admitted is True
        assert available_reads == [], (
            "the gate-OFF admission read MemAvailable — the M7 short-circuit "
            "must precede the host reads"
        )
        assert footprint_reads == [], (
            "the gate-OFF admission read the daemon footprint — the M7 "
            "short-circuit must precede the host reads"
        )

    def test_the_gate_on_admission_still_reads_the_host(self, tmp_path, monkeypatch):
        """The M7 control: the gate-ON flow still reads (exactly once)."""
        guard, _root = make_guard(
            tmp_path, daemon_footprint=_FixedFootprint(256 * MIB)
        )
        calls: list[int] = []

        def _counting_available():
            calls.append(1)
            return 8 * 1024 * MIB

        monkeypatch.setattr(guard, "_available_bytes", _counting_available)
        outcome = guard.admit(tracking_id="t-1", instance_id="i-1", lane="bash")
        assert outcome.admitted is True
        assert len(calls) == 1, calls
        assert outcome.mem_available_bytes == 8 * 1024 * MIB


# ── The ONE MemAvailable read per admission (§6) ───────────────────────────


class TestTheSingleMemAvailableRead:
    def test_admission_reads_available_once(self, tmp_path, monkeypatch):
        guard, _root = make_guard(tmp_path, daemon_footprint=_FixedFootprint(256 * MIB))
        calls = []

        def _counting_available():
            calls.append(1)
            return 8 * 1024 * MIB

        monkeypatch.setattr(guard, "_available_bytes", _counting_available)
        outcome = guard.admit(tracking_id="t-1", instance_id="i-1", lane="bash")
        assert outcome.admitted is True
        assert len(calls) == 1, (
            "the admission read MemAvailable %d times (the §6 hygiene fix "
            "binds ONE read per admission)" % len(calls)
        )
        assert outcome.mem_available_bytes == 8 * 1024 * MIB

    def test_the_fleet_limit_is_derived_inside_the_ledgers_lock(self, tmp_path):
        """A threaded race: the serialized admit cannot over-grant paper.

        The limit derivation moved INSIDE ``with self._lock`` (§6): 24
        concurrent admissions of fresh paper against a 4.8 GiB fleet can
        never hold more than min(U, L − F) + ... — the observable bound:
        the fleet's paper never exceeds the limit, whatever the races.
        """
        import threading

        ledger = BudgetLedger()
        limit = ledger.fleet_budget_bytes(
            mem_available_bytes=8 * 1024 * MIB,
            daemon_anon_bytes=2 * 1024 * MIB,
            reserve_bytes=512 * MIB,
        )
        admitted: list[int] = []
        lock = threading.Lock()

        def admit(index: int) -> None:
            result = ledger.admit(
                lane_key="i-%d" % index,
                requested_ceiling_bytes=256 * MIB,
                mem_available_bytes=8 * 1024 * MIB,
                daemon_anon_bytes=2 * 1024 * MIB,
                reserve_bytes=512 * MIB,
            )
            if result.admitted:
                with lock:
                    admitted.append(result.reserved_bytes)

        threads = [
            threading.Thread(target=admit, args=(index,)) for index in range(24)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert sum(admitted) <= limit, (sum(admitted), limit)
        assert ledger.fleet_reserved_bytes() == sum(admitted)


# ── The proc lane's register shapes (§6 — the M5/M5b non-vacuity pins) ──────


proc_mod = importlib.import_module("daemon.tools.proc_tools")


class _GrantReleaseSpy:
    """Thin RECORDING wrapper — DELEGATES to the REAL release_grant.

    Holds the ORIGINAL bound method (captured before the monkeypatch)
    so the real ``BudgetLedger`` pop runs — never a fake ledger, never
    a self-call through the patched attribute.
    """

    def __init__(self, guard: RamGuard) -> None:
        self._original = guard.release_grant
        self.released_ids: list[str] = []

    def __call__(self, reservation_id: str) -> bool:
        released = self._original(reservation_id)
        if released:
            self.released_ids.append(str(reservation_id or ""))
        return released


class TestTheProcLaneRegisterShapes:
    """The proc lane's REAL seams (proc_tools) vs the REAL guard + BudgetLedger."""

    def test_proc_register_returns_none_releases_the_grant(
        self, installed_guard, monkeypatch
    ):
        """The missing-id arm releases the admission's entry."""
        guard = installed_guard
        spy = _GrantReleaseSpy(guard)
        monkeypatch.setattr(guard, "release_grant", spy)
        outcome = _admit(guard)
        assert proc_mod._ram_register_spawn(
            tracking_id="t-1", instance_id=None,
            pid=4242, pgid=4242, start_time_jiffies=None,
            ceiling_bytes=CEILING_BYTES,
            lane_key=outcome.lane_key, reservation_id=outcome.reservation_id,
        ) is None
        assert spy.released_ids == [outcome.reservation_id]
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)

    def test_proc_register_raises_releases_the_grant(
        self, installed_guard, monkeypatch
    ):
        """The fail-open except arm releases the admission's entry."""
        guard = installed_guard
        spy = _GrantReleaseSpy(guard)
        monkeypatch.setattr(guard, "release_grant", spy)

        def _explode(**kwargs):
            raise RuntimeError("the registration exploded")

        monkeypatch.setattr(proc_mod, "_ram_register", _explode)
        outcome = _admit(guard)
        assert proc_mod._ram_register_spawn(
            tracking_id="t-1", instance_id="i-1",
            pid=4242, pgid=4242, start_time_jiffies=None,
            ceiling_bytes=CEILING_BYTES,
            lane_key=outcome.lane_key, reservation_id=outcome.reservation_id,
        ) is None
        assert spy.released_ids == [outcome.reservation_id]
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)

    def test_proc_lane_exit_releases_the_never_registered_grant(
        self, installed_guard, monkeypatch
    ):
        """``register`` never called ⇒ the lane exit's first release."""
        guard = installed_guard
        spy = _GrantReleaseSpy(guard)
        monkeypatch.setattr(guard, "release_grant", spy)
        outcome = _admit(guard)
        assert proc_mod._ram_lane_release(None, outcome.reservation_id) is True
        assert spy.released_ids == [outcome.reservation_id]
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)

    def test_proc_registered_record_survives_the_lane_exit(
        self, installed_guard, monkeypatch
    ):
        """The B21 boundary: a LIVE watch is never ended by the lane exit."""
        guard = installed_guard
        spy = _GrantReleaseSpy(guard)
        monkeypatch.setattr(guard, "release_grant", spy)
        outcome = _admit(guard)
        record = register(
            guard, tracking_id="t-1", instance_id="i-1", lane="proc",
            ceiling_bytes=CEILING_BYTES,
            reserved_bytes=outcome.reserved_bytes, lane_key=outcome.lane_key,
        )
        assert record is not None
        assert _fleet_reserved(guard) == min(FLOOR, CEILING_BYTES)
        assert proc_mod._ram_lane_release("t-1", outcome.reservation_id) is False
        assert guard.read_verdict("t-1") is record
        # ONE ledger release — the registration hand-off; the lane's
        # repeat is the idempotent no-op (already handed off).
        assert spy.released_ids == [outcome.reservation_id]


# ── M1 — the proc lane's ORPHAN path releases the admission's entry ─────────


class TestTheProcLaneOrphanPathReleasesTheGrant:
    """M1 — the leak window the exit/orphan/cleanup gates used to hold.

    The lane's release sites gated on ``ram_tracking_id`` — which is
    assigned ONLY on a successful registration.  A spawn whose
    registration never ran (the guard went inactive between the
    admission and the register call) kept ``ram_tracking_id == ""`` while
    its admission's in-flight LEDGER entry was live: every release site
    skipped it and the paper stranded until the TTL net.  The gate is now
    the RESERVATION id (assigned immediately after the admission), and
    this test drives the REAL ``start_process`` orphan path (the
    cleanup-during-start race) to prove the release.

    Discrimination: with the pre-fix gate (``if info.ram_tracking_id:``)
    the orphan path's release is skipped — ``ram_tracking_id`` is "" —
    so the fleet keeps the paper and the assertion goes RED.
    """

    async def test_the_orphan_path_releases_the_never_registered_grant(
        self, installed_guard, monkeypatch
    ):
        import asyncio as _asyncio
        from unittest.mock import AsyncMock, MagicMock, patch

        from daemon.services.ram_guard.spawn import PreparedSpawn
        from daemon.tools.proc_tools import get_background_process_manager

        guard = installed_guard
        manager = get_background_process_manager()
        instance_id = "i-orphan-proc-lane"

        # The admission is REAL: the guard's ledger mints the in-flight
        # entry (paper F).  ``_prepare_spawn`` is stubbed to return an
        # ADMITTED prepared spawn carrying it (on this host the real
        # prepare would refuse at the enforcer step — the admission
        # itself, not the containment, is what this test drives).
        outcome = guard.admit(
            tracking_id="t-orphan", instance_id=instance_id, lane="proc"
        )
        assert outcome.admitted is True
        assert outcome.reservation_id
        rid = outcome.reservation_id

        prepared = PreparedSpawn(
            admitted=True,
            ceiling_bytes=outcome.ceiling_bytes,
            ceiling_source=outcome.ceiling_source,
            budget=outcome.budget,
            lane_key=outcome.lane_key,
            containment="tracked",
            reservation_id=rid,
            release_fn=None,
        )
        monkeypatch.setattr(
            proc_mod, "_prepare_spawn", lambda **kwargs: prepared
        )
        # The registration NEVER runs — the guard is "inactive" at the
        # register gate (the leak-window shape: admitted, never
        # registered, ``ram_tracking_id`` stays "").
        monkeypatch.setattr(proc_mod, "_ram_guard_active", lambda: False)
        assert _fleet_reserved(guard) == outcome.reserved_bytes

        killed_pids: list[int] = []

        async def slow_spawn(command, **kwargs):
            # The spawn window: the bucket entry VANISHES HERE (the C2
            # race shape) — a direct pop, NOT cleanup_instance (whose
            # own release site would release the grant before the
            # orphan branch runs, masking the site under test).
            await _asyncio.sleep(0.05)
            async with manager._lock:
                manager._processes.pop(instance_id, None)
            mock_proc = MagicMock()
            mock_proc.pid = 99999
            mock_proc.returncode = None
            mock_proc.stdout = None
            mock_proc.kill = MagicMock(
                side_effect=lambda: killed_pids.append(mock_proc.pid)
            )
            mock_proc.wait = AsyncMock(return_value=-9)
            return mock_proc

        with patch(
            "daemon.tools.proc_tools.asyncio.create_subprocess_shell",
            new=slow_spawn,
        ):
            process_id, err = await manager.start_process(
                instance_id=instance_id,
                command="sleep 100",
                workdir=None,
                timeout_seconds=0,
            )

        # The orphan path RAN (the C2 error + the kill) — the release
        # under test lives inside it.
        assert err is not None and "cleaned up during start" in err, err
        assert process_id is None
        assert killed_pids, "the orphan was not killed (the C2 leg broke)"
        # THE M1 ASSERTION: the admission's entry is RELEASED on the
        # orphan path even though the registration never ran.
        assert _fleet_reserved(guard) == 0, (
            "the orphan path stranded the admission's ledger entry — the "
            "release site must gate on ram_reservation_id, not "
            "ram_tracking_id"
        )
        assert guard._budget.live_grants() == 0


# ── The unit-vanish retirement (the fleet-reservation lane) ─────────────────


class _ScriptedUnitState:
    """A scripted unit-state reader (NO host interaction).

    The reader answers the guard's ONE unit read with a FIXED shape ⇒ the
    tests are deterministic and never touch systemd.

    **The liveness seams (C1's complement).**  The reader also answers the
    two liveness questions the guard asks the platform:

    * ``unit_alive`` — the unit's cgroup DIRECTORY is present;
    * ``unit_cgroup_empty`` — the unit's ``cgroup.procs`` is EMPTY.

    Both default to ``None`` ⇒ UNKNOWN ⇒ the pre-C1 behaviour is
    unchanged for every test that does not set them.
    """

    def __init__(self, state, usage_result=None, alive=None, cgroup_empty=None):
        self.name = "linux-cgroup"
        self.state = state
        self.usage_result = usage_result
        #: ``None`` ⇒ the question does not apply (the default).
        self.alive = alive
        #: ``None`` ⇒ UNKNOWN (the default).
        self.cgroup_empty = cgroup_empty
        self.unit_state_calls = 0
        self.usage_calls = 0
        self.unit_alive_calls = 0
        self.cgroup_empty_calls = 0

    def unit_state(self, handle):
        self.unit_state_calls += 1
        if getattr(self.state, "read_failed", False):
            # the REAL enforcer's shape: a failed read ⇒ None (UNKNOWN)
            return None
        return self.state

    def usage(self, handle):
        self.usage_calls += 1
        return self.usage_result

    def unit_alive(self, handle):
        self.unit_alive_calls += 1
        return self.alive

    def unit_cgroup_empty(self, handle):
        self.cgroup_empty_calls += 1
        return self.cgroup_empty


def _unit_state(**kwargs):
    """The unit-state shape (the platform's own dataclass)."""
    from daemon.services.ram_guard.platform.linux_cgroup import UnitState

    return UnitState(**kwargs)


def _usage(*, rss_bytes=0, complete=True, metric="cgroup:memory.current"):
    from daemon.services.ram_guard.platform.base import UsageBytes

    return UsageBytes(
        rss_bytes=int(rss_bytes),
        deciding_bytes=int(rss_bytes),
        member_count=0,
        complete=bool(complete),
        metric=metric,
    )


#: The N-01 shape — MEASURED on this host through the production arm
#: path (the R7 leg): a vanished unit reports rc == 0, an EMPTY
#: ``ControlGroup``, ``LoadState=not-found``, ``ActiveState=inactive``,
#: ``SubState=dead``.
N01_VANISHED = dict(
    control_group="",
    active_state="inactive",
    sub_state="dead",
    load_state="not-found",
    result="success",
)

#: The ALIVE shape — the unit's cgroup exists.
ALIVE = dict(
    control_group="/system.slice/ensemble-exec-t-1.service",
    active_state="active",
    sub_state="running",
    load_state="loaded",
    result="success",
)

UNIT_NAME = "ensemble-exec-t-1.service"


def _service_guard(
    tmp_path,
    monkeypatch,
    *,
    fence=True,
    state=None,
    usage_result=None,
    samples=True,
    alive=None,
    cgroup_empty=None,
):
    """A guard with a SERVICE-CONTAINED record and a scripted reader."""
    from daemon.services.ram_guard.guard import RamGuard

    guard, _root = make_guard(
        tmp_path,
        platform="linux",
        daemon_footprint=_FixedFootprint(256 * MIB),
        exec_deny_unit_spawn=bool(fence),
    )
    monkeypatch.setattr(guard, "_available_bytes", lambda: AVAILABLE)
    reader = _ScriptedUnitState(
        state if state is not None else _unit_state(**N01_VANISHED),
        usage_result,
        alive=alive,
        cgroup_empty=cgroup_empty,
    )
    monkeypatch.setattr(guard, "_enforcer", reader)
    # The payload's LIVENESS is the ENV-STAMP index's business (R6's free
    # positive-liveness term): by default NO live process carries the
    # stamp (the payload is gone) ⇒ the unit-state read decides.
    monkeypatch.setattr(guard, "_scan_env_stamp_index", lambda records: {})
    outcome = _admit(guard, tracking_id="t-1", instance_id="i-1")
    record = guard.register(
        tracking_id="t-1",
        instance_id="i-1",
        lane="bash",
        pid=4242,
        pgid=4242,
        start_time_jiffies=1,
        ceiling_bytes=512 * MIB,
        unit=UNIT_NAME,
        containment="service",
        reserved_bytes=outcome.reserved_bytes,
    )
    assert record is not None
    if not samples:
        # the STRANDED shape: never sampled, and the scan was incomplete
        record.samples = 0
        record.group_scan_complete = False
        monkeypatch.setattr(guard, "_sample_record", lambda *a, **k: None)
    # the unit's cgroup directory (the ALIVE shape needs it to exist)
    from pathlib import Path as _Path

    cgroup_dir = _Path(guard._cgroup_root) / "system.slice" / UNIT_NAME
    cgroup_dir.mkdir(parents=True, exist_ok=True)
    return guard, reader, record


def _vanish(guard, reader) -> None:
    """The unit VANISHES — the N-01 shape, and its cgroup is GONE.

    The kernel removes the cgroup when the unit's tree is gone ⇒ the
    directory goes with it (the guard's ALIVE branch tests the
    directory's existence).
    """
    reader.state = _unit_state(**N01_VANISHED)
    cgroup_dir = Path(guard._cgroup_root) / "system.slice" / UNIT_NAME
    if cgroup_dir.exists():
        for child in cgroup_dir.iterdir():
            child.unlink()
        cgroup_dir.rmdir()


class TestTheUnitVanishRetirement:
    """T1/T2 + the R-GO tri-state + the fence gate (the fleet-reservation lane)."""

    def test_a_cleanly_finished_vanished_unit_returns_its_paper_on_the_next_tick(
        self, tmp_path, monkeypatch
    ):
        """T1 — the CLEANLY-FINISHED shape: the paper returns on the tick.

        The fixture is the N-01 shape EXACTLY (rc == 0, an EMPTY
        ``ControlGroup``, ``LoadState=not-found``, ``ActiveState=inactive``,
        ``SubState=dead``) — measured on this host through the production
        arm path — and the record was observed ALIVE first, so "not
        started" can never read as "gone".
        """
        guard, reader, record = _service_guard(tmp_path, monkeypatch)
        # the first tick OBSERVES the unit alive ⇒ the remembered path
        reader.state = _unit_state(**ALIVE)
        guard._tick_once()
        assert record.unit_cgroup_path == ALIVE["control_group"]
        before = _fleet_reserved(guard)
        assert before > 0
        # the unit vanishes (the N-01 shape) and its cgroup is GONE
        _vanish(guard, reader)
        guard._tick_once()
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)
        assert record.tracking_id not in guard._registry
        assert guard.read_verdict("t-1") is record

    def test_a_stranded_vanished_unit_returns_its_paper_on_the_next_tick(
        self, tmp_path, monkeypatch
    ):
        """T1 — the STRANDED shape (samples == 0, an incomplete scan).

        The sweep never judges this shape (``samples <= 0`` and
        ``group_scan_complete`` gate it) ⇒ this is the population that
        holds paper INDEFINITELY (anomaly e6b48d9f).
        """
        guard, reader, record = _service_guard(
            tmp_path, monkeypatch, samples=False
        )
        reader.state = _unit_state(**ALIVE)
        guard._tick_once()
        assert record.unit_cgroup_path == ALIVE["control_group"]
        assert record.samples == 0
        assert record.group_scan_complete is False
        before = _fleet_reserved(guard)
        assert before > 0
        _vanish(guard, reader)
        guard._tick_once()
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)
        assert record.tracking_id not in guard._registry

    def test_a_live_unit_keeps_its_paper_after_the_same_tick(
        self, tmp_path, monkeypatch
    ):
        """Direction B — a LIVE unit's paper is STILL HELD (no live watch dropped)."""
        guard, reader, record = _service_guard(tmp_path, monkeypatch)
        reader.state = _unit_state(**ALIVE)
        guard._tick_once()
        before = _fleet_reserved(guard)
        assert before > 0
        guard._tick_once()
        assert _fleet_reserved(guard) == before, _fleet_reserved(guard)
        assert record.tracking_id in guard._registry

    def test_the_retire_goes_through_the_single_factored_path(
        self, tmp_path, monkeypatch
    ):
        """R1 — the retire is the ONE factored 4-step block."""
        from daemon.services.ram_guard.verdict import STATE_RELEASED

        guard, reader, record = _service_guard(tmp_path, monkeypatch)
        reader.state = _unit_state(**ALIVE)
        guard._tick_once()
        _vanish(guard, reader)
        guard._tick_once()
        # 1. the record left the registry
        assert record.tracking_id not in guard._registry
        # 2. the terminal state
        assert record.state == STATE_RELEASED
        # 3. the verdict is still READABLE (the released cache)
        assert guard.read_verdict("t-1") is record
        # 4. the paper came back exactly once
        assert record.reservation_returned is True
        assert _fleet_reserved(guard) == 0

    def test_a_failed_unit_read_keeps_the_paper_and_latches_the_warning(
        self, tmp_path, monkeypatch, caplog
    ):
        """T2 — a READ FAILURE keeps the paper and warns ONCE (the latch)."""
        import logging

        guard, reader, record = _service_guard(tmp_path, monkeypatch)
        reader.state = _unit_state(**ALIVE)
        guard._tick_once()
        before = _fleet_reserved(guard)
        # the read FAILS (rc != 0) ⇒ the state is UNKNOWN
        reader.state = _unit_state(read_failed=True, returncode=1)
        with caplog.at_level(logging.WARNING):
            for _ in range(5):
                guard._tick_once()
        # the paper is KEPT (fail-safe)
        assert _fleet_reserved(guard) == before, _fleet_reserved(guard)
        assert record.tracking_id in guard._registry
        # the counter is the SIGNAL (a NUMBER)
        stats = guard.unit_state_probe_stats()
        assert stats["failures"] >= 1, stats
        # the WARNING is LATCHED: ONE warning line for the fault signature
        warnings = [
            record_ for record_ in caplog.records
            if "unit-state read FAILED" in record_.getMessage()
        ]
        assert len(warnings) == 1, [r.getMessage() for r in warnings]
        assert stats["warnings"] == 1, stats

    def test_a_kill_failed_record_keeps_its_paper_when_its_unit_reads_gone(
        self, tmp_path, monkeypatch
    ):
        """T-B3 (Leader's rule) — the GONE leg must NOT retire a KILL-FAILED record.

        A record whose kill FAILED keeps its survivors' memory counted (the
        union is NOT confirmed empty) ⇒ the GONE leg must leave its paper
        alone even when its unit independently reads GONE.
        """
        from daemon.services.ram_guard.reasons import REASON_KILL_FAILED
        from daemon.services.ram_guard.verdict import STATE_KILL_FAILED

        guard, reader, record = _service_guard(tmp_path, monkeypatch)
        # the unit was ALIVE ⇒ its cgroup path is remembered
        reader.state = _unit_state(**ALIVE)
        assert guard._unit_state(record) == guard.UNIT_STATE_ALIVE
        # the kill FAILED (the ladder could not stop the union)
        record.state = STATE_KILL_FAILED
        record.reason = REASON_KILL_FAILED
        # the unit then VANISHES ⇒ the unit-state read says GONE
        _vanish(guard, reader)
        assert guard._unit_state(record) == guard.UNIT_STATE_GONE
        before = _fleet_reserved(guard)
        papers_before = dict(guard._budget.reservation_papers(guard._registry_view()))
        retired = guard._retire_vanished_units()
        assert retired == 0, retired
        assert record.tracking_id in guard._registry, (
            "the GONE leg retired a KILL-FAILED record"
        )
        assert getattr(record, "reservation_returned", False) is False
        assert _fleet_reserved(guard) == before
        assert dict(
            guard._budget.reservation_papers(guard._registry_view())
        ) == papers_before

    def test_the_fence_off_gate_keeps_the_paper_and_the_record(
        self, tmp_path, monkeypatch
    ):
        """R-GO-6 — with the fence OFF the fast path NEVER fires.

        The production default: the deny fence is OFF ⇒ the escape cannot
        be excluded ⇒ the GONE predicate is UNKNOWN ⇒ the paper is KEPT and
        the record STAYS in the registry (both shapes).

        **THE DISTINCTION (C1 — a DELIBERATE re-pin).**  This node pins
        the FENCE-OFF GATE — the declared deferral on the *GONE* leg (the
        tick-rate retire that infers "the payload is dead" from the unit's
        cgroup being GONE).  It does **NOT** pin RC1's ``release()``
        refusal (the lane-exit refusal of a record whose unit's cgroup
        DIRECTORY still exists) — that refusal is C1's subject, and its
        fix is the contained-exec fast path, which needs a POSITIVE
        confirmation (the caller stopped the unit), never the fence.
        ``test_the_fence_off_gate_is_not_the_release_refusal`` (below)
        keeps the two apart.

        **THE 2026-12-17 ORPHAN COMMISSION (this node is RE-PINNED).**
        The fence-OFF deferral still holds for the R6 *inference* — the
        fence-gated leg (``_retire_vanished_units``) stays INERT — but
        the DEFERRED SHAPE is no longer the whole story.  The fleet was
        saturating on the ORPHAN shape: a contained exec that ran and
        exited BETWEEN two ticks (its unit was garbage collected ⇒ the
        lane's fast path was unwinnable; the unit was never observed
        NON-EMPTY ⇒ the tick-path empty-cgroup leg refused it) stranded
        256 MiB of 0-measured paper per orphan for up to a full 25-tick
        sweep period.

        The PROVEN-GONE tick-rate leg is FENCE-INDEPENDENT — it does not
        infer "the payload is dead" from the cgroup's absence, it demands
        POSITIVE evidence from four independent sources, twice in a row —
        so the PROVEN-GONE shape is now RETIRED (part (a) below).  Every
        OTHER shape keeps the deferral (part (b)): the unit-state read
        FAILED (⇒ UNKNOWN), the cgroup DIRECTORY is PRESENT, a live
        env-stamped process, a CLAIMED record and a KILL_FAILED record.
        """
        # ── (a) the PROVEN-GONE shape ⇒ the new leg retires it ──
        for samples in (True, False):
            guard, reader, record = _service_guard(
                tmp_path
                / ("proven-gone-%s" % ("stranded" if not samples else "clean")),
                monkeypatch,
                fence=False,
                samples=samples,
            )
            reader.state = _unit_state(**ALIVE)
            guard._tick_once()
            before = _fleet_reserved(guard)
            assert before > 0, before
            _vanish(guard, reader)
            for _ in range(3):
                guard._tick_once()
            # the PROVEN-GONE evidence held TWICE ⇒ the orphan is
            # retired and its paper is back.
            assert record.tracking_id not in guard._registry, (
                "the proven-gone orphan was NOT retired by the new leg"
            )
            assert record.reservation_returned is True
            assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)
            # the FENCE-GATED leg never fired (the fence is OFF ⇒ the GONE
            # predicate is UNKNOWN ⇒ that leg is INERT).
            assert guard._retire_vanished_units() == 0

        # ── (b) every OTHER shape ⇒ the deferral is intact ──
        # The shape: the unit's cgroup DIRECTORY is PRESENT (its
        # ``cgroup.procs`` is empty) and the payload was never observed
        # in it ⇒ the F7 skip holds the record in the ordinary sweep, so
        # only the orphan net's own legs could take it.
        def _deferral_shape(name):
            guard, reader, record = _service_guard(
                tmp_path / name,
                monkeypatch,
                fence=False,
                alive=True,
                cgroup_empty=True,
            )
            reader.state = _unit_state(**ALIVE)
            for _ in range(2):
                guard._tick_once()
            return guard, reader, record

        # (b1) the unit-state read FAILED ⇒ UNKNOWN ⇒ the paper is KEPT.
        # (b2) the cgroup DIRECTORY is PRESENT ⇒ the paper is KEPT.
        # Both live INSIDE the orphan TTL's window — the TTL backstop is
        # the hard end of the deferral (its own file pins that), so these
        # two shapes are pinned over the TICK-RATE legs' window.
        for name, state in (
            ("deferral-read-failed", _unit_state(read_failed=True, returncode=1)),
            ("deferral-dir-present", _unit_state(**ALIVE)),
        ):
            guard, reader, record = _deferral_shape(name)
            reader.state = state
            for _ in range(3):
                guard._tick_once()
            assert record.tracking_id in guard._registry, (
                "the fence-off deferral did NOT hold for the %s shape" % name
            )
            assert _fleet_reserved(guard) > 0, _fleet_reserved(guard)
            assert guard._retire_vanished_units() == 0

        # (b3) a live env-stamped process ⇒ the paper is KEPT.
        # (b4) a CLAIMED record ⇒ the paper is KEPT (the lane owns it).
        # (b5) a KILL_FAILED record ⇒ the paper is KEPT (its survivors
        #      may still hold their memory).
        # These three are blocked at the TTL backstop too ⇒ they are
        # pinned over the FULL TTL window.
        from daemon.services.ram_guard.guard import RAM_GUARD_ORPHAN_TTL_TICKS

        # (b3)
        guard, reader, record = _deferral_shape("deferral-stamped")
        monkeypatch.setattr(
            guard, "_scan_env_stamp_index", lambda records: {"t-1": (4242,)}
        )
        for _ in range(RAM_GUARD_ORPHAN_TTL_TICKS + 5):
            guard._tick_once()
        assert record.tracking_id in guard._registry, (
            "the fence-off deferral did NOT hold for the stamped shape"
        )
        assert record.reservation_returned is False

        # (b4)
        guard, reader, record = _deferral_shape("deferral-claimed")
        record.claim_token = 4242
        for _ in range(RAM_GUARD_ORPHAN_TTL_TICKS + 5):
            guard._tick_once()
        assert record.tracking_id in guard._registry, (
            "the fence-off deferral did NOT hold for the claimed shape"
        )
        assert record.reservation_returned is False

        # (b5)
        guard, reader, record = _deferral_shape("deferral-kill-failed")
        from daemon.services.ram_guard.verdict import STATE_KILL_FAILED

        record.state = STATE_KILL_FAILED
        for _ in range(RAM_GUARD_ORPHAN_TTL_TICKS + 5):
            guard._tick_once()
        assert record.tracking_id in guard._registry, (
            "the fence-off deferral did NOT hold for the kill-failed shape"
        )
        assert record.reservation_returned is False

    def test_the_fence_off_gate_is_not_the_release_refusal(
        self, tmp_path, monkeypatch
    ):
        """T5 — the fence-OFF gate and RC1's release refusal are DIFFERENT.

        The node above keeps the paper because the GONE leg cannot infer
        "the payload is dead" without the deny fence (a DECLARED
        deferral).  RC1's refusal was a DIFFERENT thing: the lane exit
        could not retire a record whose unit's cgroup DIRECTORY still
        existed, and the sweep skipped it for the same reason.

        C1 fixes THAT one — and only with a POSITIVE confirmation (the
        caller stopped the unit and the stop succeeded).  With the fence
        OFF:

        * the release WITHOUT the confirmation is still REFUSED (the
          conservative gates stand — the fence-OFF deferral is intact);
        * the release WITH the confirmation retires the record (the fast
          path does not consult the fence: a successful stop IS the
          proof — the same proof class the 25-tick sweep already retires
          a contained record on, at a lower cadence).
        """
        guard, _reader, record = _service_guard(tmp_path, monkeypatch, fence=False)
        record.samples = 1
        record.group_member_count = 1
        before = _fleet_reserved(guard)
        # NO confirmation ⇒ the conservative gates apply (unchanged).
        assert guard.release("t-1") is False
        assert "t-1" in guard._registry
        assert _fleet_reserved(guard) == before, _fleet_reserved(guard)
        # THE POSITIVE confirmation ⇒ the record is retired.
        assert guard.release("t-1", unit_stopped=True) is True
        assert "t-1" not in guard._registry
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)

    def test_the_ledger_anchor_is_measured_when_the_cgroup_is_readable(
        self, tmp_path, monkeypatch
    ):
        """R-GO-3 (1) — MEASURED ⇒ the anchor is the unit's memory.current."""
        # the fence is OFF here: the ANCHOR (leg B) is always on, and the
        # record must STAY so the ledger's paper can be read (the fence
        # only gates leg A's retire).
        guard, reader, record = _service_guard(
            tmp_path, monkeypatch, fence=False, usage_result=_usage(rss_bytes=7 * MIB)
        )
        reader.state = _unit_state(**ALIVE)
        guard._tick_once()
        assert record.ledger_anchor_state == "measured", record.ledger_anchor_state
        assert record.ledger_measured_bytes == 7 * MIB

    def test_the_ledger_anchor_is_vanished_when_the_cgroup_is_gone(
        self, tmp_path, monkeypatch
    ):
        """R-GO-3 (2) — VANISHED ⇒ the ledger holds the SMALL floor.

        The fence is OFF here: the ANCHOR (leg B) is always on, and the
        record must STAY so the ledger's paper can be read (the fence only
        gates leg A's retire).
        """
        guard, reader, record = _service_guard(
            tmp_path, monkeypatch, fence=False, usage_result=_usage(rss_bytes=7 * MIB)
        )
        reader.state = _unit_state(**ALIVE)
        guard._tick_once()
        assert record.ledger_anchor_state == "measured"
        # the unit reports NO cgroup ⇒ it is gone
        _vanish(guard, reader)
        guard._tick_once()
        assert record.ledger_anchor_state == "vanished", record.ledger_anchor_state
        papers = guard._budget.reservation_papers(guard._registry_view())
        assert papers[record.tracking_id] == PAPER_FLOOR, papers

    def test_the_ledger_anchor_keeps_the_proc_view_without_a_cgroup_basis(
        self, tmp_path, monkeypatch
    ):
        """R-GO-3 (3) — NO cgroup basis ⇒ the EXISTING /proc view, unchanged."""
        guard, reader, record = _service_guard(
            tmp_path, monkeypatch, usage_result=_usage(rss_bytes=7 * MIB)
        )
        reader.state = _unit_state(**ALIVE)
        guard._tick_once()
        # the anchor is cleared ⇒ the ledger reads the /proc view: the
        # record's OWN /proc measurement (0 here) + the margin, clamped
        # into [the small floor, min(ceiling, RC)]
        record.ledger_anchor_state = ""
        record.ledger_measured_bytes = 0
        papers = guard._budget.reservation_papers(guard._registry_view())
        assert papers[record.tracking_id] == min(
            max(PAPER_FLOOR, 0 + 256 * MIB), min(512 * MIB, 2 * 1024 * MIB)
        ), papers

    def test_the_ledger_anchor_is_sticky_when_the_cgroup_is_unreadable(
        self, tmp_path, monkeypatch
    ):
        """R-GO-3 (4) — UNREADABLE-BUT-ALIVE ⇒ the PREVIOUS anchor is kept.

        The execution may be GROWING ⇒ freeing its paper would break the
        "a growing execution never frees paper" invariant.
        """
        guard, reader, record = _service_guard(
            tmp_path, monkeypatch, usage_result=_usage(rss_bytes=7 * MIB)
        )
        reader.state = _unit_state(**ALIVE)
        guard._tick_once()
        assert record.ledger_anchor_state == "measured"
        assert record.ledger_measured_bytes == 7 * MIB
        # the cgroup exists but memory.current could not be read
        reader.usage_result = _usage(rss_bytes=0, complete=False, metric="cgroup:memory.current")
        guard._tick_once()
        assert record.ledger_anchor_state == "measured", record.ledger_anchor_state
        assert record.ledger_measured_bytes == 7 * MIB

    def test_the_measured_paper_tracks_the_measurement(self, tmp_path):
        """T9 — the paper TRACKS the measurement (formula + sensitivity)."""
        from daemon.services.ram_guard.budget import BudgetLedger

        ledger = BudgetLedger(
            fleet_fraction=0.60,
            fleet_reserve_bytes=512 * MIB,
            fleet_hard_cap_bytes=6 * 1024 * MIB,
            lane_fraction=0.75,
            ceiling_floor_bytes=FLOOR,
            reserve_margin_bytes=0,
        )
        from tests.unit.services.test_ram_guard_reservation_ledger import _ViewRecord

        # the measurement is ABOVE the small floor ⇒ the paper IS the
        # measurement (the margin is 0 here, so the sensitivity is visible)
        record = _ViewRecord(
            "t-1", "i-1", ceiling_bytes=512 * MIB, last_total_bytes=128 * MIB, samples=1
        )
        papers = ledger.reservation_papers([record])
        assert papers["t-1"] == 128 * MIB, papers
        record.last_total_bytes = 256 * MIB
        papers = ledger.reservation_papers([record])
        assert papers["t-1"] == 256 * MIB, papers

    def test_the_release_and_the_tick_race_returns_the_paper_exactly_once(
        self, tmp_path, monkeypatch
    ):
        """R-GO-7 — the race is BOUNDED: the paper comes back EXACTLY ONCE."""
        import threading

        guard, reader, record = _service_guard(tmp_path, monkeypatch)
        reader.state = _unit_state(**ALIVE)
        guard._tick_once()
        reader.state = _unit_state(**N01_VANISHED)
        before = _fleet_reserved(guard)
        assert before > 0
        errors: list = []

        def release() -> None:
            try:
                guard.release("t-1", force=True)
            except Exception as exc:  # noqa: BLE001 — the race must not raise
                errors.append(exc)

        def tick() -> None:
            try:
                guard._tick_once()
            except Exception as exc:  # noqa: BLE001 — the race must not raise
                errors.append(exc)

        for _ in range(200):
            release()
            tick()
        assert not errors, errors
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)
        assert record.reservation_returned is True


class TestTheRetireLockInterleaving:
    """R-GO-7 — the THREADED race smoke: ``release()`` vs ``_tick_once()``.

    The sequential 200-iteration leg above proves the *at-most-once* bookkeeping under a
    single thread.  THIS leg proves it under REAL CONTENTION: two threads, a barrier so
    both contend on the SAME record in every iteration, a FRESH record per iteration, and
    a spy on the ledger's ``release_grant`` — the grant must be returned EXACTLY ONCE per
    tracking id.  No real units, no ``systemctl``, no host path: the enforcer is the
    scripted reader and the cgroup root is a tmp tree.
    """

    ITERATIONS = 200
    #: The in-test cap.  The PACK command runs the file under `timeout 300`, so a deadlock
    #: inside a thread surfaces as a FAIL (the join timeout) before the shell cap fires.
    HARD_CAP_SECONDS = 60.0

    def test_release_racing_the_tick_returns_the_paper_exactly_once(
        self, tmp_path, monkeypatch
    ):
        import threading
        import time

        calls: dict[str, int] = {}
        errors: list = []
        started = time.monotonic()

        for i in range(self.ITERATIONS):
            iteration_dir = tmp_path / f"race-{i:03d}"
            iteration_dir.mkdir()
            # A FRESH guard + a FRESH record: the fence is ARMED, the reader is scripted.
            guard, reader, record = _service_guard(iteration_dir, monkeypatch, fence=True)
            tid = record.tracking_id

            # 1. Observe the unit ALIVE first — "not started" must never read as GONE.
            reader.state = _unit_state(**ALIVE)
            guard._tick_once()
            assert record.tracking_id in guard._registry
            before = _fleet_reserved(guard)
            assert before > 0, (i, before)

            # 2. The unit VANISHES (the N-01 shape; the fence is ARMED ⇒ GONE is provable).
            _vanish(guard, reader)

            # 3. Spy on the LEDGER's release — count CALLS per tracking id.
            #    NOTE: every _service_guard record is ``t-1``, so the counter is
            #    PER-ITERATION (a shared dict would accumulate across fresh guards).
            budget = guard._budget
            original_release = budget.release_grant
            iteration_calls = {"count": 0, "keys": set()}

            def counting_release(reservation_id, _orig=original_release):
                key = str(reservation_id or "")
                iteration_calls["count"] += 1
                iteration_calls["keys"].add(key)
                calls[key] = calls.get(key, 0) + 1
                return _orig(reservation_id)

            monkeypatch.setattr(budget, "release_grant", counting_release)

            # 4. Both threads contend on the SAME record.
            barrier = threading.Barrier(2, timeout=10)

            def release_path() -> None:
                try:
                    barrier.wait()
                    guard.release(tid)
                except BaseException as exc:  # noqa: BLE001 — the race must not raise
                    errors.append(("release", i, repr(exc)))

            def tick_path() -> None:
                try:
                    barrier.wait()
                    guard._tick_once()
                except BaseException as exc:  # noqa: BLE001 — the race must not raise
                    errors.append(("tick", i, repr(exc)))

            thread_a = threading.Thread(target=release_path, name=f"release-{i}")
            thread_b = threading.Thread(target=tick_path, name=f"tick-{i}")
            thread_a.start()
            thread_b.start()
            thread_a.join(timeout=20)
            thread_b.join(timeout=20)
            assert not thread_a.is_alive(), f"iteration {i}: release() did not finish (deadlock?)"
            assert not thread_b.is_alive(), f"iteration {i}: the tick did not finish (deadlock?)"

            # 5. The invariants — numeric and structural, never textual.
            # EXACTLY ONE grant return for THIS iteration's record, and the spy
            # never saw a call for any OTHER id (a cross-record leak would show here).
            assert iteration_calls["count"] == 1, (i, tid, iteration_calls)
            assert iteration_calls["keys"] == {tid}, (i, iteration_calls["keys"])
            assert record.reservation_returned is True, i
            assert record.tracking_id not in guard._registry, i
            # the fleet's paper is back to the pre-spawn value (a fresh guard's is 0)
            assert _fleet_reserved(guard) == 0, (i, _fleet_reserved(guard))

        elapsed = time.monotonic() - started
        # cross-iteration total: one grant return per iteration, never two.
        assert sum(calls.values()) == self.ITERATIONS, calls
        assert not errors, errors
        assert elapsed < self.HARD_CAP_SECONDS, f"{self.ITERATIONS} iterations took {elapsed:.1f}s"


class TestTheLedgerAnchorObservedAliveGate:
    """Review MINOR-3 — the anchor's "vanished" leg requires OBSERVED ALIVE.

    The retire leg treats ``unit_cgroup_path`` as load-bearing ("not started ≠ gone",
    the lane's divergence #1); the anchor must use the SAME gate.  Without it, a record
    in the ``arm()``→``register()``→first-tick window — and a unit that NEVER starts —
    is priced at the small floor instead of the full one.
    """

    def test_a_never_observed_unit_keeps_the_anchor_unchanged(
        self, tmp_path, monkeypatch
    ):
        """NEVER observed alive + an empty ``ControlGroup`` ⇒ the anchor STAYS ""."""
        guard, reader, record = _service_guard(tmp_path, monkeypatch, fence=False)
        assert record.unit_cgroup_path == ""
        assert record.ledger_anchor_state == ""
        # the reader already reports the N-01 shape (an EMPTY ControlGroup)
        guard._tick_once()
        assert record.ledger_anchor_state == "", record.ledger_anchor_state
        assert record.unit_cgroup_path == ""
        # the ledger keeps its /proc view ⇒ the FULL floor, never the small one
        papers = guard._budget.reservation_papers(guard._registry_view())
        assert papers[record.tracking_id] == FLOOR, papers

    def test_an_observed_alive_unit_that_vanishes_goes_to_the_small_floor(
        self, tmp_path, monkeypatch
    ):
        """OBSERVED ALIVE ⇒ "measured"; then GONE ⇒ "vanished" + the small floor."""
        guard, reader, record = _service_guard(
            tmp_path, monkeypatch, fence=False, usage_result=_usage(rss_bytes=7 * MIB)
        )
        reader.state = _unit_state(**ALIVE)
        guard._tick_once()
        assert record.unit_cgroup_path == ALIVE["control_group"]
        assert record.ledger_anchor_state == "measured"
        # the unit VANISHES — and only NOW may the anchor read "vanished"
        _vanish(guard, reader)
        guard._tick_once()
        assert record.ledger_anchor_state == "vanished", record.ledger_anchor_state
        papers = guard._budget.reservation_papers(guard._registry_view())
        assert papers[record.tracking_id] == PAPER_FLOOR, papers


class TestTheReleaseOrderDiscipline:
    """R-A / N8 — the grant is released BEFORE the flag is set.

    The old order set ``reservation_returned`` FIRST ⇒ a raise inside
    ``release_grant`` left the flag set and the reservation LEAKED (every
    later retry early-returned, so the paper never came back).
    ``release_grant`` is idempotent by ID ⇒ a retry after a raise completes
    the return exactly once.
    """

    def test_a_raising_release_keeps_the_paper_and_a_retry_returns_it_once(
        self, tmp_path, monkeypatch
    ):
        guard, reader, record = _service_guard(tmp_path, monkeypatch, fence=True)
        before = _fleet_reserved(guard)
        assert before > 0, before
        calls = {"n": 0, "raised": 0, "ok": 0}
        budget = guard._budget
        original_release = budget.release_grant

        def raising_release(reservation_id, _orig=original_release):
            calls["n"] += 1
            if calls["n"] == 1:
                calls["raised"] += 1
                raise RuntimeError("ram-guard: simulated release failure")
            calls["ok"] += 1
            return _orig(reservation_id)

        monkeypatch.setattr(budget, "release_grant", raising_release)

        # 1. the FAILING call — the flag must NOT be set, the paper stays held
        with pytest.raises(RuntimeError):
            guard._release_reservation_once(record)
        assert record.reservation_returned is False
        assert calls["n"] == 1 and calls["raised"] == 1 and calls["ok"] == 0
        assert _fleet_reserved(guard) == before, _fleet_reserved(guard)
        assert record.tracking_id in guard._registry

        # 2. the RETRY — the grant is returned EXACTLY ONCE
        assert guard.release(record.tracking_id) is True
        assert record.reservation_returned is True
        assert calls["n"] == 2 and calls["ok"] == 1, calls
        assert record.tracking_id not in guard._registry
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)

        # 3. NO double return — a second release finds no record and returns nothing
        assert guard.release(record.tracking_id) is False
        assert calls["n"] == 2, calls
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)


# ── C1 — the contained-exec retirement (RC1) ─────────────────────────────────


class TestTheContainedExecRetirement:
    """T1/T2/T3/T6 — the RC1 fix: a finished contained exec gives its paper back.

    **RC1 (measured on live v0.32.72).**  ``release()`` REFUSED a
    contained record whose unit's cgroup DIRECTORY still existed (systemd
    removes it lazily) ⇒ the lane exit could not retire it, and only the
    25-tick sweep could — and the sweep skipped it for exactly the same
    reason.  The paper (``measured + 256 MiB``) then sat against the fleet
    for as long as the unit's directory did, and the fleet's reservation
    reached its limit while the RUNNING concurrency was under three.

    **C1.**  The lane KNOWS when it stopped the unit ⇒ the release API
    grows a ``unit_stopped`` confirmation that retires the record AT ONCE.
    The complement judges the contained liveness by the unit's
    ``cgroup.procs`` EMPTINESS (two consecutive empty ticks), never by the
    directory's existence.
    """

    def test_a_finished_contained_exec_is_retired_at_lane_exit(
        self, tmp_path, monkeypatch
    ):
        """T1 — the lane's stop confirmation retires the record AT ONCE.

        The RC1 shape: a contained execution whose unit's cgroup
        DIRECTORY still exists (systemd removes it lazily) ⇒ the liveness
        gates refuse the release ⇒ the paper stays.  The lane stopped the
        unit (``systemctl stop`` succeeded) ⇒ the payload inside it is
        dead ⇒ the release is no longer a guess.
        """
        guard, _reader, record = _service_guard(tmp_path, monkeypatch)
        # the CACHED state of a finished-but-lingering unit: sampled once
        # and the unit's cgroup directory still present.
        record.samples = 1
        record.group_member_count = 1
        before = _fleet_reserved(guard)
        assert before > 0, before

        # NEGATIVE — without the confirmation the release is still
        # REFUSED (the liveness gates are untouched).
        assert guard.release("t-1") is False
        assert "t-1" in guard._registry
        assert _fleet_reserved(guard) == before, _fleet_reserved(guard)

        # THE FIX — the confirmation retires the record IN THE SAME CALL:
        # the paper is back, with no tick and no wait for the sweep.
        assert guard.release("t-1", unit_stopped=True) is True
        assert "t-1" not in guard._registry
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)

    def test_a_claimed_record_is_still_refused_with_the_stop_confirmation(
        self, tmp_path, monkeypatch
    ):
        """T1 (negative) — the CLAIM gate is NOT bypassed by the fast path.

        A claimed record's release belongs to the lane that owns the
        claim; the stop confirmation says the PAYLOAD is gone, not that
        the lane may publish over a claim.
        """
        guard, _reader, record = _service_guard(tmp_path, monkeypatch)
        record.samples = 1
        record.group_member_count = 1
        record.claim_token = 7
        before = _fleet_reserved(guard)
        assert guard.release("t-1", unit_stopped=True) is False
        assert "t-1" in guard._registry
        assert _fleet_reserved(guard) == before, _fleet_reserved(guard)

    def test_a_tracked_record_does_not_take_the_contained_fast_path(
        self, tmp_path, monkeypatch
    ):
        """T1 (negative) — a TRACKED record has no unit to stop.

        The ``cmd &`` shape: the client group is the watch.  There is no
        unit, so there is nothing to confirm ⇒ the conservative gates
        stand.
        """
        guard, _root = make_guard(
            tmp_path,
            platform="linux",
            daemon_footprint=_FixedFootprint(256 * MIB),
        )
        monkeypatch.setattr(guard, "_available_bytes", lambda: AVAILABLE)
        outcome = _admit(guard, tracking_id="t-2", instance_id="i-2")
        record = guard.register(
            tracking_id="t-2",
            instance_id="i-2",
            lane="bash",
            pid=4242,
            pgid=4242,
            start_time_jiffies=1,
            ceiling_bytes=512 * MIB,
            containment="tracked",
            reserved_bytes=outcome.reserved_bytes,
        )
        record.samples = 1
        record.group_member_count = 1
        before = _fleet_reserved(guard)
        assert guard.release("t-2", unit_stopped=True) is False
        assert "t-2" in guard._registry
        assert _fleet_reserved(guard) == before, _fleet_reserved(guard)

    def test_the_empty_cgroup_flips_the_liveness_at_two_ticks(
        self, tmp_path, monkeypatch
    ):
        """The liveness complement — the flip, and the release gates.

        The unit's cgroup DIRECTORY is present, but its ``cgroup.procs``
        is EMPTY ⇒ the unit holds nothing ⇒ the contained liveness flips
        to "not alive".  TWO CONSECUTIVE empty observations are required
        (a just-created unit's ``cgroup.procs`` can be transiently empty
        before the payload execs) ⇒ the flip lands on the SECOND tick.

        **The tick-path leg does NOT take this record** — its unit was
        never observed NON-EMPTY (the slow-start guard: a unit whose
        payload has not started yet is empty too) ⇒ the leg leaves it
        alone and the 25-tick sweep owns it (the companion node below).

        **The sweep cadence is UNCHANGED**: the sweep still runs every
        ``RAM_GUARD_SWEEP_EVERY_TICKS`` (25) ticks.
        """
        from daemon.services.ram_guard.guard import RAM_GUARD_SWEEP_EVERY_TICKS

        # the DEFAULT cadence is 25 — no existing node pinned it.
        assert RAM_GUARD_SWEEP_EVERY_TICKS == 25
        guard, reader, record = _service_guard(
            tmp_path, monkeypatch, alive=True, cgroup_empty=True
        )
        assert guard._sweep_every_ticks == RAM_GUARD_SWEEP_EVERY_TICKS
        reader.state = _unit_state(**ALIVE)

        # TICK 1 — the first empty observation is NOT enough.
        guard._tick_once()
        assert record.group_member_count == 1, record.group_member_count
        assert record.unit_empty_ticks == 1, record.unit_empty_ticks

        # TICK 2 — the second consecutive empty observation flips the
        # liveness: the record is retirable now.
        guard._tick_once()
        assert record.unit_empty_ticks == 2, record.unit_empty_ticks
        assert record.group_member_count == 0, record.group_member_count
        # …and the tick-path leg did NOT take it (the slow-start guard:
        # this unit was never observed holding a process).
        assert "t-1" in guard._registry, (
            "the leg retired a unit that was never observed non-empty"
        )

        # The release gates pass (the liveness flip's own effect).
        before = _fleet_reserved(guard)
        assert before > 0, before
        assert guard.release("t-1") is True
        assert "t-1" not in guard._registry
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)

    def test_an_empty_cgroup_is_retired_by_the_tick_path(self, tmp_path, monkeypatch):
        """T2 — the AUTONOMOUS retire: the tick path, with NO release().

        The Leader's literal bound: the DEFAULT cadence (25 — pinned
        here) plus "retired within <= 2 ticks of cgroup.procs emptiness".
        The record is retired BY THE SYSTEM: this test calls NO
        ``release()`` anywhere — the tick path does it.

        The proof the leg needs: the unit was observed RUNNING once (its
        cgroup really held a process) and then EMPTY twice in a row.  The
        window is THREE ticks — one to establish the proof plus the two
        empty observations — and it is FAR below the 25-tick sweep, so
        the sweep cannot be what retires the record.
        """
        from daemon.services.ram_guard.guard import RAM_GUARD_SWEEP_EVERY_TICKS

        assert RAM_GUARD_SWEEP_EVERY_TICKS == 25
        guard, reader, record = _service_guard(
            tmp_path, monkeypatch, alive=True, cgroup_empty=True
        )
        assert guard._sweep_every_ticks == RAM_GUARD_SWEEP_EVERY_TICKS
        reader.state = _unit_state(**ALIVE)

        # TICK 1 — the unit really held a process (the proof's evidence).
        reader.cgroup_empty = False
        guard._tick_once()
        assert record.unit_seen_non_empty is True
        assert "t-1" in guard._registry

        # TICK 2 — the FIRST empty observation is not enough.
        reader.cgroup_empty = True
        guard._tick_once()
        assert record.unit_empty_ticks == 1, record.unit_empty_ticks
        assert "t-1" in guard._registry, (
            "the record was retired on ONE empty observation"
        )

        # TICK 3 — the SECOND consecutive empty observation ⇒ the tick
        # path retires the record (no release() call anywhere in this
        # test) and the paper goes back with it.
        guard._tick_once()
        assert "t-1" not in guard._registry, (
            "the tick path did NOT retire the proven-empty unit"
        )
        assert record.reservation_returned is True
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)
        # the window never reached the sweep's cadence.
        assert guard._ticks < RAM_GUARD_SWEEP_EVERY_TICKS

    def test_a_slow_start_payload_keeps_its_reservation(self, tmp_path, monkeypatch):
        """The SLOW-START guard — a payload that execs LATE keeps its paper.

        A unit whose payload has not exec'd YET also has an EMPTY
        ``cgroup.procs``.  If the leg retired on emptiness alone, a
        payload that execs after MORE than two ticks would lose its
        reservation (and its watch) to the leg.  The guard: the unit's
        cgroup must have been observed NON-EMPTY at least once — the
        evidence that the execution really ran in that cgroup.
        """
        guard, reader, record = _service_guard(
            tmp_path, monkeypatch, alive=True, cgroup_empty=True
        )
        reader.state = _unit_state(**ALIVE)
        # the first tick samples the record (the paper settles at its
        # measured value) — this is the paper the record HOLDS from here on
        guard._tick_once()
        held = _fleet_reserved(guard)
        assert held > 0, held
        # three empty ticks — the unit has NEVER held a process
        for _ in range(3):
            guard._tick_once()
        assert "t-1" in guard._registry, (
            "the leg retired a unit that never ran (the slow-start hazard)"
        )
        assert _fleet_reserved(guard) == held, _fleet_reserved(guard)
        # …and now the payload execs (the cgroup is populated): the
        # record is still watched and still holds its paper.
        reader.cgroup_empty = False
        guard._tick_once()
        assert "t-1" in guard._registry
        assert _fleet_reserved(guard) == held, _fleet_reserved(guard)

    def test_the_tick_path_leg_drops_the_paper_exactly_once(
        self, tmp_path, monkeypatch
    ):
        """The leg's retire is IDEMPOTENT — the paper drops exactly once.

        The leg retires the record (the paper is back).  A later
        ``release()`` finds NOTHING to retire — a well-defined non-retire
        outcome — and the fleet's reservation is UNCHANGED: the paper was
        returned exactly once, with no accounting drift.
        """
        guard, reader, record = _service_guard(
            tmp_path, monkeypatch, alive=True, cgroup_empty=True
        )
        reader.state = _unit_state(**ALIVE)
        reader.cgroup_empty = False
        guard._tick_once()
        reader.cgroup_empty = True
        guard._tick_once()
        guard._tick_once()
        assert "t-1" not in guard._registry
        assert record.reservation_returned is True
        after = _fleet_reserved(guard)
        assert after == 0, after

        # a later release finds NOTHING to retire and moves NO paper
        assert guard.release("t-1") is False
        assert guard.release("t-1", unit_stopped=True) is False
        assert _fleet_reserved(guard) == after, _fleet_reserved(guard)

        # …and the tick does not re-retire it (the record is gone from
        # the registry, so the leg never sees it again).
        for _ in range(3):
            guard._tick_once()
        assert _fleet_reserved(guard) == after, _fleet_reserved(guard)

    def test_the_sweep_still_retires_a_record_the_leg_does_not_take(
        self, tmp_path, monkeypatch
    ):
        """T2 (companion) — the SWEEP's own-cadence path is UNCHANGED.

        A TRACKED record (the complement's domain is the service-
        contained one) is never touched by the tick-path leg ⇒ the
        25-tick liveness sweep retires it, exactly as before.
        """
        from daemon.services.ram_guard.guard import RAM_GUARD_SWEEP_EVERY_TICKS

        guard, _root = make_guard(
            tmp_path,
            platform="linux",
            daemon_footprint=_FixedFootprint(256 * MIB),
        )
        monkeypatch.setattr(guard, "_available_bytes", lambda: AVAILABLE)
        outcome = _admit(guard, tracking_id="t-2", instance_id="i-2")
        record = guard.register(
            tracking_id="t-2",
            instance_id="i-2",
            lane="bash",
            pid=4242,
            pgid=4242,
            start_time_jiffies=1,
            ceiling_bytes=512 * MIB,
            containment="tracked",
            reserved_bytes=outcome.reserved_bytes,
        )
        assert record is not None
        for _ in range(RAM_GUARD_SWEEP_EVERY_TICKS):
            guard._tick_once()
        assert "t-2" not in guard._registry, (
            "the sweep did NOT retire the tracked record"
        )
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)

    def test_a_never_exec_d_unit_with_a_present_dir_survives_the_sweep(
        self, tmp_path, monkeypatch
    ):
        """F7 — the sweep must NOT retire a contained unit that never ran.

        The unit's cgroup DIRECTORY is still present ⇒ the payload may
        still exec ⇒ the sweep withholds the retire: the record stays and
        the paper stays.  The gate is a PURE SKIP — nothing is released.
        """
        from daemon.services.ram_guard.verdict import STATE_RELEASED

        guard, reader, record = _service_guard(
            tmp_path, monkeypatch, alive=True, cgroup_empty=True
        )
        reader.state = _unit_state(**ALIVE)
        for _ in range(2):
            guard._tick_once()
        assert record.group_member_count == 0, record.group_member_count
        # the payload was NEVER observed in the unit's cgroup
        assert record.unit_seen_non_empty is False
        # the leg did not take it either (the slow-start guard)
        assert "t-1" in guard._registry
        before = _fleet_reserved(guard)
        assert before > 0, before

        guard._liveness_sweep()

        assert "t-1" in guard._registry, (
            "the sweep retired a contained unit that never ran"
        )
        assert _fleet_reserved(guard) == before, _fleet_reserved(guard)
        # the skip is a PURE SKIP: no mark_released, no paper return
        assert record.reservation_returned is False
        assert record.state != STATE_RELEASED

    def test_a_dir_gone_orphan_is_still_sweep_reachable(
        self, tmp_path, monkeypatch
    ):
        """F7 (the LEAK SAFETY) — a dir-gone orphan is STILL reclaimed.

        A never-exec'd orphan whose unit directory VANISHED is exactly
        the last-resort paper the sweep exists to reclaim: the F7 skip
        must NOT apply to it (the dir-presence condition fails),
        whatever the prior-non-empty evidence says.  Gating this subset
        would re-open the RC1 leak class.
        """
        guard, reader, record = _service_guard(
            tmp_path, monkeypatch, alive=True, cgroup_empty=True
        )
        reader.state = _unit_state(**ALIVE)
        for _ in range(2):
            guard._tick_once()
        assert record.group_member_count == 0, record.group_member_count
        # the leg did NOT take it (the unit was never observed non-empty)
        assert "t-1" in guard._registry
        # the unit's cgroup DIRECTORY is GONE (the vanished shape)
        _vanish(guard, reader)
        reader.alive = False
        before = _fleet_reserved(guard)
        assert before > 0, before

        guard._liveness_sweep()

        assert "t-1" not in guard._registry, (
            "a dir-gone orphan was NOT reclaimed by the sweep"
        )
        assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)

    def test_the_refusal_line_carries_the_holders(self, tmp_path, monkeypatch, caplog):
        """T3 — the refusal says WHO is holding the fleet (C2).

        Two holders: a SAMPLED one (2 GiB of paper) and a VANISHED one
        (the small floor paper, 64 MiB).  The refusal names BOTH, the
        biggest paper FIRST, and the envelope carries the same view.
        """
        import logging

        from daemon.services.ram_guard.errors import (
            ENVELOPE_KEYS,
            build_refusal_envelope,
        )

        guard, _root = make_guard(
            tmp_path,
            platform="linux",
            daemon_footprint=_FixedFootprint(256 * MIB),
        )
        # a host with 2 GiB available ⇒ the fleet limit is ~1.2 GiB ⇒ the
        # 2 GiB holder saturates it.
        monkeypatch.setattr(guard, "_available_bytes", lambda: 2 * 1024 * MIB)
        big = guard.register(
            tracking_id="t-big",
            instance_id="i-1",
            lane="bash",
            pid=4242,
            pgid=4242,
            start_time_jiffies=1,
            ceiling_bytes=2 * 1024 * MIB,
            unit="ensemble-exec-t-big.service",
            containment="service",
        )
        big.ledger_anchor_state = "measured"
        big.ledger_measured_bytes = 1792 * MIB
        small = guard.register(
            tracking_id="t-small",
            instance_id="i-2",
            lane="bash",
            pid=4243,
            pgid=4243,
            start_time_jiffies=1,
            ceiling_bytes=512 * MIB,
            unit="ensemble-exec-t-small.service",
            containment="service",
        )
        small.ledger_anchor_state = "vanished"

        with caplog.at_level(
            logging.ERROR, logger="daemon.services.ram_guard.guard"
        ):
            outcome = guard.admit(tracking_id="t-new", instance_id="i-3", lane="bash")

        assert outcome.admitted is False
        assert outcome.holders_total == 2, outcome.holders_total
        # the holders are ordered by the PAPER, DESCENDING
        entries = outcome.holders.split(",")
        assert len(entries) == 2, outcome.holders
        first = entries[0].split(":")
        second = entries[1].split(":")
        assert first[0] == "t-big", outcome.holders
        assert second[0] == "t-small", outcome.holders
        assert int(first[3]) == 2 * 1024 * MIB, outcome.holders
        assert int(second[3]) == 64 * MIB, outcome.holders
        assert int(first[4]) == 1792 * MIB, outcome.holders

        # THE LINE carries the holders and the two fleet inputs (A and D).
        message = "\n".join(record.getMessage() for record in caplog.records)
        assert "admission REFUSED" in message
        assert "holders_total=2" in message, message
        assert "holders=%s" % outcome.holders in message, message
        assert "mem_available_bytes=%d" % (2 * 1024 * MIB) in message, message
        assert "daemon_anon_bytes=%d" % (256 * MIB) in message, message

        # THE ENVELOPE carries the same view, and its key set is the
        # pinned one (the 36 → 38 growth is deliberate).
        raw = build_refusal_envelope(
            outcome.reason or "refused",
            surface="bash.exec",
            budget=outcome.budget,
            containment="none",
            holders_total=outcome.holders_total,
            holders=outcome.holders,
        )
        payload = json.loads(raw)
        assert list(payload.keys()) == list(ENVELOPE_KEYS)
        assert payload["holders_total"] == 2
        assert payload["holders"] == outcome.holders

    def test_a_zero_fleet_limit_refuses_with_budget_exhausted(
        self, tmp_path, monkeypatch, caplog
    ):
        """T6 — ``fleet_limit=0`` ⇒ ``budget-exhausted``, and the line names A and D.

        The starved-host shape (the 31-refusal ``fleet_limit=0`` class on
        live v0.32.72): the operator must see the two INPUTS of the fleet
        formula — the MemAvailable and the daemon's own anonymous
        footprint — or the refusal is unactionable.
        """
        import logging

        guard, _root = make_guard(
            tmp_path,
            platform="linux",
            daemon_footprint=_FixedFootprint(256 * MIB),
        )
        # a STARVED host: no MemAvailable ⇒ the fleet limit is 0 ⇒ every
        # admission is refused (the fail-closed direction).
        monkeypatch.setattr(guard, "_available_bytes", lambda: 0)
        # a MEASURED holder ⇒ the MEASURED usage alone exhausted the
        # (zero) fleet budget ⇒ the genuine shortage code
        # (``budget-exhausted``), not the projection-bound one.
        holder = guard.register(
            tracking_id="t-holder",
            instance_id="i-1",
            lane="bash",
            pid=4242,
            pgid=4242,
            start_time_jiffies=1,
            ceiling_bytes=512 * MIB,
            unit="ensemble-exec-t-holder.service",
            containment="service",
        )
        holder.ledger_anchor_state = "measured"
        holder.ledger_measured_bytes = 8 * MIB
        with caplog.at_level(
            logging.ERROR, logger="daemon.services.ram_guard.guard"
        ):
            outcome = guard.admit(tracking_id="t-1", instance_id="i-2", lane="bash")

        assert outcome.admitted is False
        assert outcome.reason == "budget-exhausted", outcome.reason
        assert outcome.budget["fleet_limit_bytes"] == 0, outcome.budget
        message = "\n".join(record.getMessage() for record in caplog.records)
        assert "admission REFUSED" in message
        assert "fleet_limit=0" in message, message
        assert "mem_available_bytes=0" in message, message
        assert "daemon_anon_bytes=%d" % (256 * MIB) in message, message


# ── NF-3 — the holder view's BOUNDS (the top-N cut + the char cap) ─────────


class TestTheHoldersViewBounds:
    """NF-3 — the refusal's holder view is BOUNDED, and both bounds bite.

    Two independent bounds keep the refusal line bounded: the TOP-N cut
    (how many holders are carried) and the CHARACTER cap (how long the
    rendered line may be).  Each node isolates one of them, so removing
    either bound REDs exactly one node.
    """

    @staticmethod
    def _holders_guard(
        tmp_path, monkeypatch, *, count=10, unit_prefix="ensemble-exec-h"
    ):
        """A guard with ``count`` holders whose papers DESCEND."""
        guard, _root = make_guard(
            tmp_path,
            platform="linux",
            daemon_footprint=_FixedFootprint(256 * MIB),
        )
        # a host with 2 GiB available ⇒ the fleet limit is ~1.2 GiB ⇒ the
        # holders saturate it and the next admission is refused.
        monkeypatch.setattr(guard, "_available_bytes", lambda: 2 * 1024 * MIB)
        for index in range(count):
            record = guard.register(
                tracking_id="t-holder-%02d" % index,
                instance_id="i-h-%02d" % index,
                lane="bash",
                pid=4242 + index,
                pgid=4242 + index,
                start_time_jiffies=1,
                ceiling_bytes=2 * 1024 * MIB,
                unit="%s%02d.service" % (unit_prefix, index),
                containment="service",
            )
            record.ledger_anchor_state = "measured"
            record.ledger_measured_bytes = (count - index) * 128 * MIB
        return guard

    def test_the_holders_view_is_cut_to_the_top_n(self, tmp_path, monkeypatch):
        """TEN holders ⇒ the view carries the TOP EIGHT (by paper, first).

        Without the cut the refusal line would carry every holder — its
        length would then be unbounded.
        """
        from daemon.services.ram_guard.guard import RAM_GUARD_HOLDERS_TOP_N

        guard = self._holders_guard(tmp_path, monkeypatch)
        outcome = guard.admit(tracking_id="t-new", instance_id="i-new", lane="bash")

        assert outcome.admitted is False
        assert outcome.holders_total == 10, outcome.holders_total
        entries = outcome.holders.split(",")
        assert len(entries) == RAM_GUARD_HOLDERS_TOP_N, entries
        # the biggest paper first (the holders are registered in that order)
        papers = [int(entry.split(":")[3]) for entry in entries]
        assert papers == sorted(papers, reverse=True), papers
        # the top-N cut ⇒ the smallest holder (the last registered) is absent
        assert "t-holder-09" not in outcome.holders

    def test_the_holders_line_is_capped(self, tmp_path, monkeypatch):
        """A long holder view is CAPPED — the refusal line stays bounded."""
        from daemon.services.ram_guard.guard import RAM_GUARD_HOLDERS_LINE_MAX_CHARS

        guard = self._holders_guard(
            tmp_path,
            monkeypatch,
            unit_prefix="ensemble-exec-" + "x" * 120 + "-",
        )
        outcome = guard.admit(tracking_id="t-new", instance_id="i-new", lane="bash")

        assert outcome.admitted is False
        assert outcome.holders_total == 10, outcome.holders_total
        assert (
            len(outcome.holders) <= RAM_GUARD_HOLDERS_LINE_MAX_CHARS
        ), len(outcome.holders)
