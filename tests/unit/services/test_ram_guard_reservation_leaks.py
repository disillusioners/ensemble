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

import time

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
            min(FLOOR, 512 * MIB) + second.reserved_bytes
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
