# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""The reconcile FENCE — LATCHED + COUNTED (B1-fc1, v0.32.50).

**The defect.**  ``_reconcile_budget`` is the ledger's single
reconciliation chokepoint: the 1 Hz measurement tick, the ADMIT leg and
the RELEASE leg all call it.  Its fence logged a WARNING on EVERY
failure and returned ``None`` — so a PERSISTENT fault logged one line
per second, unbounded, and NOTHING counted it: ``health()`` and the
``GET /api/resources/ram-guard`` body could not show that the ledger's
read-side was degraded.

**The fix (two halves, one commit).**

* the COUNTER — ``ram_budget_reconcile_failures`` (APPENDED to
  ``COUNTER_KEYS``) is bumped on EVERY failure: the counter is the
  SIGNAL, so it must stay MONOTONIC even while the warning is latched;
* the WARNING — LATCHED: it is emitted once per fault SIGNATURE (the
  exception type + its message).  A CHANGED signature is a NEW fault and
  re-warns ONCE.  The latch re-arms only after BOTH >= 10 consecutive
  successful reconciliations AND >= 60 s since the last warning — then
  ONE INFO recovery line names the episode's failure count and the
  latch clears.  A flapping fault (fail/success alternating) therefore
  NEVER re-warns.

**The three legs keep their OWN dispositions.**  The ADMIT leg still
returns the typed ``budget-inconsistent`` refusal, the TICK leg still
completes without counting a missed sample, the RELEASE leg still
swallows the ``None``.  The latch changes the LOG VOLUME and the
COUNTER — never a leg's behaviour.

**The clock is injected, never slept on.**  The fence's ``now`` is the
argument every caller passes (``time.time()`` in production), so the
re-arm rule is driven by explicit timestamps in these tests.

House fences: no subprocesses, no signals, no host mutation — the guard
runs over a synthetic procfs tree and the clock is a parameter.
"""

from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from daemon.routers.resources import router as resources_router
from daemon.services.ram_guard.guard import COUNTER_KEYS
from tests.unit.services.test_ram_guard_guard import make_guard

MIB = 1024 * 1024
#: The synthetic MemAvailable — the host's own memory is not the test's
#: business.
AVAILABLE = 8 * 1024 * MIB

#: The latch's re-arm legs — LITERALS (not imports), so this file runs
#: unchanged against the PRE-FIX tree for the RED capture (the house
#: idiom of ``test_ram_guard_reservation_ledger.py``).  The PRODUCTION
#: constants are pinned by
#: :func:`test_the_latch_constants_are_the_production_ones`.
REARM_SUCCESSES = 10
REARM_SECONDS = 60.0

#: The fence's message fragment — the EXISTING contract (an existing
#: test asserts it): the phrase is never reworded, only appended to.
WARNING_FRAGMENT = "budget reconciliation failed"
#: The recovery line's fragment (the latch's re-arm announcement).
RECOVERY_FRAGMENT = "budget reconciliation RECOVERED"


class _FixedFootprint:
    """A KNOWN daemon footprint — the host's own is not the test's business."""

    def __init__(self, value: int) -> None:
        self._value = int(value)

    def anon_bytes(self):
        return self._value


class _FaultyReconcile:
    """A reconcile double whose FAULT is toggled by the test.

    The double wraps the ledger's OWN reconcile (so the healthy path is
    the production path) and raises while ``faulty`` is set.  Toggling
    is how the tests drive a flapping fault and the re-arm rule — no
    ``monkeypatch.undo()`` (which would also strip the fixture's own
    patches) and no sleeping.
    """

    def __init__(self, healthy) -> None:
        self._healthy = healthy
        self.faulty = True
        self.message = "the reconciliation exploded"

    def __call__(self, registry_view, now=None):
        if self.faulty:
            raise RuntimeError(self.message)
        return self._healthy(registry_view, now=now)


@pytest.fixture
def linux_guard(tmp_path, monkeypatch):
    """A guard over a fake procfs tree, on the LINUX platform seam."""
    guard, _root = make_guard(
        tmp_path, platform="linux", daemon_footprint=_FixedFootprint(256 * MIB)
    )
    monkeypatch.setattr(guard, "_available_bytes", lambda: AVAILABLE)
    return guard


def _explode(message: str = "the reconciliation exploded"):
    """A reconcile double that raises — the fence's fault source."""

    def _raise(registry_view, now=None):
        raise RuntimeError(message)

    return _raise


def _warnings(caplog) -> list:
    """The fence's WARNING records — the latched line's fingerprint."""
    return [
        record
        for record in caplog.records
        if WARNING_FRAGMENT in record.getMessage()
    ]


def _recoveries(caplog) -> list:
    """The latch's recovery INFO records."""
    return [
        record
        for record in caplog.records
        if RECOVERY_FRAGMENT in record.getMessage()
    ]


def _client(guard) -> TestClient:
    """A bare app + the resources router — the read surface."""
    from types import SimpleNamespace

    app = FastAPI()
    app.include_router(resources_router, prefix="/api")
    app.state.manager = SimpleNamespace()
    app.state.ram_guard = guard
    return TestClient(app)


# ── F-1 — the counter rides the canonical surface ──────────────────────────


def test_the_latch_constants_are_the_production_ones():
    """The re-arm legs are PRODUCTION constants (the literals above).

    A producer-path pin: the expectation is the literal, the subject is
    the production module constant — the file keeps running against the
    pre-fix tree (where the constants do not exist) instead of failing
    at import.
    """
    from daemon.services.ram_guard import guard as guard_mod

    assert guard_mod.RAM_GUARD_RECONCILE_LATCH_REARM_SUCCESSES == REARM_SUCCESSES
    assert guard_mod.RAM_GUARD_RECONCILE_LATCH_REARM_SECONDS == REARM_SECONDS


def test_the_admit_leg_failure_is_counted_once(linux_guard, monkeypatch):
    """The ADMIT leg's typed refusal ⇒ the counter is 1."""
    guard = linux_guard
    monkeypatch.setattr(guard._budget, "reconcile", _explode())
    outcome = guard.admit(tracking_id="t-1", instance_id="i-1", lane="bash")
    # The leg's OWN disposition is unchanged: a typed refusal, never a crash.
    assert outcome.admitted is False
    assert outcome.reason == "budget-inconsistent"
    # The counter is the SIGNAL — one failure, one count.
    assert guard.counters_snapshot()["ram_budget_reconcile_failures"] == 1


def test_n_failures_are_counted_n(linux_guard, monkeypatch):
    """N reconciliation failures ⇒ N counts (the counter is monotonic)."""
    guard = linux_guard
    monkeypatch.setattr(guard._budget, "reconcile", _explode())
    for _ in range(7):
        guard._reconcile_budget(1000.0)
    assert guard.counters_snapshot()["ram_budget_reconcile_failures"] == 7


def test_the_endpoint_body_carries_the_counter(linux_guard, monkeypatch):
    """``GET /api/resources/ram-guard`` shows the degraded read-side."""
    guard = linux_guard
    monkeypatch.setattr(guard._budget, "reconcile", _explode())
    guard._reconcile_budget(1000.0)
    response = _client(guard).get("/api/resources/ram-guard")
    assert response.status_code == 200
    body = response.json()
    assert "ram_budget_reconcile_failures" in body
    assert body["ram_budget_reconcile_failures"] == 1
    # The counter rides the CANONICAL set — the body's shape is derived
    # from it (the endpoint's own pin follows the constant).
    assert "ram_budget_reconcile_failures" in COUNTER_KEYS
    assert guard.counters_snapshot()["ram_budget_reconcile_failures"] == 1


# ── F-2 — the latch: a persistent fault warns ONCE ─────────────────────────


def test_a_persistent_fault_warns_exactly_once(linux_guard, monkeypatch, caplog):
    """1000 consecutive tick-leg failures ⇒ EXACTLY ONE warning record."""
    guard = linux_guard
    monkeypatch.setattr(guard._budget, "reconcile", _explode())
    with caplog.at_level(logging.WARNING, logger="daemon.services.ram_guard.guard"):
        for _ in range(1000):
            guard._tick_once()
    warnings = _warnings(caplog)
    assert len(warnings) == 1, [r.getMessage() for r in warnings]
    # The EXISTING message fragment survives (an existing test asserts it).
    assert WARNING_FRAGMENT in warnings[0].getMessage()
    # The counter still counted every failure — the latch hides the LINE,
    # never the RATE.
    assert guard.counters_snapshot()["ram_budget_reconcile_failures"] == 1000
    # The tick leg's OWN disposition is unchanged: no missed sample.
    assert guard._missed_samples == 0


# ── F-3 — the negative control: a healthy ledger logs NOTHING ─────────────


def test_a_healthy_reconcile_logs_nothing(linux_guard, caplog):
    """1000 successful reconciliations ⇒ no warning, no recovery line."""
    guard = linux_guard
    with caplog.at_level(logging.INFO, logger="daemon.services.ram_guard.guard"):
        for index in range(1000):
            guard._reconcile_budget(1000.0 + index)
    assert _warnings(caplog) == []
    assert _recoveries(caplog) == []
    assert guard.counters_snapshot()["ram_budget_reconcile_failures"] == 0


# ── F-4 — the re-arm rule ──────────────────────────────────────────────────


def test_fewer_than_ten_successes_do_not_rearm_the_latch(
    linux_guard, monkeypatch, caplog
):
    """< 10 consecutive successes ⇒ the latch stays armed ⇒ no new warning."""
    guard = linux_guard
    double = _FaultyReconcile(guard._budget.reconcile)
    monkeypatch.setattr(guard._budget, "reconcile", double)
    with caplog.at_level(logging.INFO, logger="daemon.services.ram_guard.guard"):
        guard._reconcile_budget(1000.0)
        assert len(_warnings(caplog)) == 1
        # The reconcile is healthy again.
        double.faulty = False
        for _ in range(REARM_SUCCESSES - 1):
            guard._reconcile_budget(1001.0)
        # NOT enough successes ⇒ no recovery line, the latch still armed.
        assert _recoveries(caplog) == []
        # The further failure does NOT warn again — the latch is armed.
        double.faulty = True
        guard._reconcile_budget(1002.0)
        assert len(_warnings(caplog)) == 1, [r.getMessage() for r in _warnings(caplog)]
    assert guard.counters_snapshot()["ram_budget_reconcile_failures"] == 2


def test_ten_successes_and_sixty_seconds_rearm_the_latch(
    linux_guard, monkeypatch, caplog
):
    """Both re-arm legs hold ⇒ ONE recovery line, the latch clears."""
    guard = linux_guard
    double = _FaultyReconcile(guard._budget.reconcile)
    monkeypatch.setattr(guard._budget, "reconcile", double)
    with caplog.at_level(logging.INFO, logger="daemon.services.ram_guard.guard"):
        guard._reconcile_budget(1000.0)
        assert len(_warnings(caplog)) == 1
        # The reconcile is healthy again.
        double.faulty = False
        # 10 clean reconciliations, but NOT 60 s since the warning ⇒ the
        # latch does NOT re-arm (the second leg is missing).
        for _ in range(REARM_SUCCESSES):
            guard._reconcile_budget(1005.0)
        assert _recoveries(caplog) == []
        # One more clean reconciliation, 60 s later ⇒ the latch re-arms.
        guard._reconcile_budget(
            1000.0 + REARM_SECONDS + 1.0
        )
        recoveries = _recoveries(caplog)
        assert len(recoveries) == 1, [r.getMessage() for r in recoveries]
        # The recovery line names the EPISODE's failure count.
        assert "1 failure(s)" in recoveries[0].getMessage()
        # The latch cleared ⇒ the NEXT failure warns again.
        double.faulty = True
        guard._reconcile_budget(2000.0)
        assert len(_warnings(caplog)) == 2, [r.getMessage() for r in _warnings(caplog)]


# ── F-5 — the flapping fault NEVER re-warns ───────────────────────────────


def test_a_flapping_fault_warns_exactly_once(linux_guard, monkeypatch, caplog):
    """1000 fail/success alternations ⇒ EXACTLY ONE warning record."""
    guard = linux_guard
    healthy = guard._budget.reconcile

    def _flap(registry_view, now=None):
        _flap.calls += 1
        if _flap.calls % 2 == 1:
            raise RuntimeError("the reconciliation exploded")
        return healthy(registry_view, now=now)

    _flap.calls = 0
    monkeypatch.setattr(guard._budget, "reconcile", _flap)
    with caplog.at_level(logging.INFO, logger="daemon.services.ram_guard.guard"):
        for index in range(1000):
            guard._reconcile_budget(1000.0 + index)
    warnings = _warnings(caplog)
    assert len(warnings) == 1, [r.getMessage() for r in warnings]
    # Every failure was counted — the flap is invisible in the LINE only.
    assert guard.counters_snapshot()["ram_budget_reconcile_failures"] == 500


# ── F-6 — a CHANGED fault signature re-warns ONCE ─────────────────────────


def test_a_changed_signature_rewarns_once(linux_guard, monkeypatch, caplog):
    """A NEW fault is new information: it warns once, and only once."""
    guard = linux_guard
    monkeypatch.setattr(guard._budget, "reconcile", _explode("first fault"))
    with caplog.at_level(logging.WARNING, logger="daemon.services.ram_guard.guard"):
        guard._reconcile_budget(1000.0)
        assert len(_warnings(caplog)) == 1
        # A DIFFERENT fault ⇒ a different signature ⇒ warn once more.
        monkeypatch.setattr(guard._budget, "reconcile", _explode("second fault"))
        guard._reconcile_budget(1001.0)
        assert len(_warnings(caplog)) == 2, [r.getMessage() for r in _warnings(caplog)]
        # The SAME new fault ⇒ latched ⇒ no third warning.
        guard._reconcile_budget(1002.0)
        assert len(_warnings(caplog)) == 2, [r.getMessage() for r in _warnings(caplog)]
    assert guard.counters_snapshot()["ram_budget_reconcile_failures"] == 3
