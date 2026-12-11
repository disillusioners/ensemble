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


# ── The reconciliation writes ONLY ledger state ────────────────────────────


class TestTheReconciliationWritesLedgerOnly:
    def test_the_tick_never_moves_a_live_records_ceiling(self, tmp_path, monkeypatch):
        """The amendment invariant: re-derivation never moves a ceiling.

        A sampled record's paper is re-derived (``reservation_bytes``);
        its ``ceiling_bytes`` — the kernel's ``MemoryMax`` and the
        ladder's anchor — NEVER changes.
        """
        guard, root = make_guard(
            tmp_path, platform="linux", daemon_footprint=_FixedFootprint(256 * MIB)
        )
        monkeypatch.setattr(guard, "_available_bytes", lambda: AVAILABLE)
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
        ceiling_before = record.ceiling_bytes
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


# ── The admission OFF short-circuits (§6 leak table, last row) ─────────────


class TestTheAdmissionOffShortCircuit:
    def test_a_disabled_guard_admits_with_no_ledger_entry(self, tmp_path):
        """``enabled=False`` ⇒ admitted, reserved 0, NO entry, NO leak.

        The pre-fix shape admitted on a disabled guard and then
        ``register()`` refused — the register-never-called leak shape.
        """
        guard, _root = make_guard(tmp_path, enabled=False)
        outcome = guard.admit(tracking_id="t-1", instance_id="i-1", lane="bash")
        assert outcome.admitted is True
        assert outcome.reserved_bytes == 0
        assert outcome.reservation_id == ""
        assert outcome.budget == {}
        assert guard._budget.fleet_reserved_bytes() == 0
        assert guard._budget.live_grants() == 0

    def test_the_admission_gate_off_admits_with_no_ledger_entry(self, tmp_path):
        """``admission_gate=False`` ⇒ the v0.31.68 posture (no refusal)."""
        guard, _root = make_guard(tmp_path, admission_gate=False)
        outcome = guard.admit(tracking_id="t-1", instance_id="i-1", lane="bash")
        assert outcome.admitted is True
        assert outcome.reserved_bytes == 0
        assert outcome.reservation_id == ""
        assert guard._budget.fleet_reserved_bytes() == 0
        # The ceiling is still resolved — the containment still arms.
        assert outcome.ceiling_bytes > 0
        assert outcome.ceiling_source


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
