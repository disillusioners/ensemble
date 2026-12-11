# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""The SPAWN LINE's TRUTH KEYS + the ADMITTED path's truthful kind (v0.32.50).

**What this pins.**  Two truths that the spawn trace and the admission
snapshot used to withhold:

1. **The spawn line carries the truth keys.**  The guard's ONE spawn log
   line (``_log_spawn``) published ``ts`` and the nested ``budget``
   block — but NOT ``ts_iso``, NOT the reservation paper, NOT the
   measured peak, NOT the admission floor and NOT the budget kind.  A
   reader of the spawn trace could not tell whether the spawn was a
   projection, and the log line was not correlatable with the envelope
   without a second clock read.  The line now carries the SAME
   record-scoped facts the kill envelope carries, at TOP LEVEL.

2. **The ADMITTED path's kind is truthful.**  The admitted snapshot's
   ``budget_kind`` was ``""`` — the out-of-vocabulary sentinel — while
   the vocabulary is CLOSED (``measured`` | ``projection`` |
   ``inconsistent``).  The grant's paper is ``min(F, ceiling)`` with
   ``samples == 0``: a PROJECTION by the ledger's own definition
   (``_paper_of``).  ``""`` now means exactly ONE thing — "no budget
   term was involved in this decision" — which covers the gate-OFF
   admission (no ledger decision at all) and a refusal produced by a
   NON-BUDGET reason.

**The refusal must not MISATTRIBUTE (C3).**  A refusal that was NOT
produced by a budget term (``unit-spawn-refused`` — the tripwire;
``containment-unavailable`` — the enforcer absent) carries the ADMITTED
block, whose kind is ``projection`` since (1).  Publishing it would read
as "the projection term produced this refusal" — FALSE.  A non-budget
refusal NEVER claims a budget term.

**The kill envelope is UNTOUCHED** — the C-5 legs are a BOTH-GREEN
fence: the kill's kind stays ``measured`` and the 36-key envelope set
and its ORDER are unchanged.

House fences: no subprocesses, no signals, no host mutation — the guard
runs over a synthetic procfs tree (the house ``make_guard`` fixture) and
the host's own memory is never the test's business.
"""

from __future__ import annotations

import json
import logging

import pytest

from daemon.services.ram_guard.budget import BudgetLedger
from daemon.services.ram_guard.errors import (
    BUDGET_KINDS,
    ENVELOPE_KEYS,
    _epoch_to_iso,
    build_ram_envelope_payload,
    build_refusal_envelope,
)
from tests.unit.services.test_ram_guard_errors import make_record
from tests.unit.services.test_ram_guard_guard import (
    CEILING_BYTES,
    make_guard,
    register,
)

MIB = 1024 * 1024
GIB = 1024 * MIB

#: The admission floor F (256 MiB) — also a fresh execution's paper.
FLOOR = 256 * MIB
#: The safety reserve R (512 MiB) — the fleet algebra's third term.
RESERVE = 512 * MIB
#: The SYNTHETIC MemAvailable the guard-level fixtures answer.
AVAILABLE = 8 * GIB
#: The SYNTHETIC daemon footprint.
FOOTPRINT = 256 * MIB


class _FixedFootprint:
    """A KNOWN daemon footprint — the host's own is not the test's business."""

    def __init__(self, value: int) -> None:
        self._value = int(value)

    def anon_bytes(self):
        return self._value


@pytest.fixture
def linux_guard(tmp_path, monkeypatch):
    """A guard over a fake procfs tree, on the LINUX platform seam.

    The platform matters: ``register()`` refuses a non-Linux platform
    BEFORE the spawn line is emitted, so the spawn trace only exists on
    the seam the daemon runs on.
    """
    guard, _root = make_guard(
        tmp_path, platform="linux", daemon_footprint=_FixedFootprint(FOOTPRINT)
    )
    monkeypatch.setattr(guard, "_available_bytes", lambda: AVAILABLE)
    return guard


def _spawn_payload(caplog) -> dict:
    """The spawn log line's JSON payload — parsed from the REAL emission."""
    for record in caplog.records:
        message = record.getMessage()
        if '"event": "spawn"' not in message:
            continue
        assert message.startswith("ram-guard: "), message
        return json.loads(message[len("ram-guard: ") :])
    raise AssertionError(
        "no spawn log line was emitted: "
        + repr([record.getMessage() for record in caplog.records])
    )


def _admit_and_spawn(guard, caplog, *, tracking_id="t-1", budget=None):
    """Admit → register → return (outcome, record, the spawn payload)."""
    outcome = guard.admit(tracking_id=tracking_id, instance_id="i-1", lane="bash")
    assert outcome.admitted is True, outcome.reason
    block = outcome.budget if budget is None else budget
    with caplog.at_level(logging.INFO, logger="daemon.services.ram_guard.guard"):
        record = register(
            guard,
            tracking_id=tracking_id,
            instance_id="i-1",
            lane="bash",
            ceiling_bytes=CEILING_BYTES,
            reserved_bytes=outcome.reserved_bytes,
            lane_key=outcome.lane_key,
            budget=block,
        )
    assert record is not None
    return outcome, record, _spawn_payload(caplog)


# ── C-1 — the spawn line carries the truth keys ─────────────────────────────


def test_the_admitted_spawn_line_carries_the_truth_keys(linux_guard, caplog):
    """The spawn trace names the same facts the kill envelope names."""
    outcome, record, payload = _admit_and_spawn(linux_guard, caplog)

    # ── the timestamp: ONE clock read, two shapes ──
    assert isinstance(payload["ts"], float) and payload["ts"] > 0
    assert isinstance(payload["ts_iso"], str)
    assert payload["ts_iso"].endswith("Z")
    # The SAME ``ts`` value — never a second ``time.time()`` read.
    assert payload["ts_iso"] == _epoch_to_iso(payload["ts"])

    # ── the record-scoped numbers ──
    assert isinstance(payload["reservation_bytes"], int)
    assert payload["reservation_bytes"] == int(record.reservation_bytes)
    assert isinstance(payload["measured_bytes"], int)
    assert payload["measured_bytes"] == int(record.observed_peak_bytes)
    assert isinstance(payload["admission_floor_bytes"], int)
    assert payload["admission_floor_bytes"] == int(
        outcome.budget["admission_floor_bytes"]
    )

    # ── the kind ──
    assert payload["budget_kind"] == "projection"
    assert payload["budget_kind"] in BUDGET_KINDS

    # ── the top level and the nested block NEVER disagree ──
    assert payload["budget"]["budget_kind"] == payload["budget_kind"]


# ── C-2 — the admitted path's kind, at both levels ─────────────────────────


def test_the_ledger_level_admission_carries_the_projection_kind():
    """``BudgetLedger.admit`` — the admitted snapshot is a PROJECTION."""
    ledger = BudgetLedger(
        fleet_fraction=0.60,
        fleet_reserve_bytes=RESERVE,
        fleet_hard_cap_bytes=6 * GIB,
        lane_fraction=0.75,
        ceiling_floor_bytes=FLOOR,
    )
    result = ledger.admit(
        lane_key="daemon",
        requested_ceiling_bytes=512 * MIB,
        mem_available_bytes=AVAILABLE,
        daemon_anon_bytes=FOOTPRINT,
        reserve_bytes=RESERVE,
    )
    assert result.admitted is True, result.reason
    assert result.budget.budget_kind == "projection"
    assert result.budget.budget_kind in BUDGET_KINDS


def test_the_guard_level_admission_carries_the_projection_kind(linux_guard):
    """``RamGuard.admit`` — the outcome's budget block agrees."""
    outcome = linux_guard.admit(tracking_id="t-1", instance_id="i-1", lane="bash")
    assert outcome.admitted is True, outcome.reason
    assert outcome.budget["budget_kind"] == "projection"
    assert outcome.budget["budget_kind"] in BUDGET_KINDS


# ── C-3 — BOTH SHAPES: the gate-OFF path and the empty block ───────────────


def test_the_gate_off_admission_keeps_the_empty_kind(tmp_path, caplog):
    """The gate-OFF admission took NO ledger decision ⇒ the kind is ``""``.

    The M8 contract (the budget block is the SNAPSHOT SHAPE, never a
    keyless dict) — and the ``""`` sentinel's ONE meaning: no budget
    term was involved in this decision.
    """
    guard, _root = make_guard(
        tmp_path,
        platform="linux",
        admission_gate=False,
        daemon_footprint=_FixedFootprint(FOOTPRINT),
    )
    outcome = guard.admit(tracking_id="t-1", instance_id="i-1", lane="bash")
    assert outcome.admitted is True
    assert outcome.reserved_bytes == 0
    assert outcome.reservation_id == ""
    # The M8 contract — the snapshot SHAPE, with the empty kind.
    assert outcome.budget["budget_kind"] == ""
    assert outcome.budget["fleet_reserved_bytes"] == 0

    # The spawn line agrees — the top level AND the nested block.
    caplog.clear()
    _outcome, _record, payload = _admit_and_spawn(guard, caplog)
    assert payload["budget_kind"] == ""
    assert payload["budget"]["budget_kind"] == ""


def test_a_record_with_no_budget_block_carries_the_empty_kind(linux_guard, caplog):
    """No budget block ⇒ no budget term ⇒ ``""`` (never a guess)."""
    _outcome, _record, payload = _admit_and_spawn(linux_guard, caplog, budget={})
    assert payload["budget"] == {}
    assert payload["budget_kind"] == ""


def test_a_garbage_kind_is_clamped_to_the_empty_kind(linux_guard, caplog):
    """A kind OUTSIDE the closed vocabulary is clamped to ``""``."""
    outcome = linux_guard.admit(tracking_id="t-1", instance_id="i-1", lane="bash")
    assert outcome.admitted is True, outcome.reason
    garbage = dict(outcome.budget)
    garbage["budget_kind"] = "bogus"
    caplog.clear()
    _outcome, _record, payload = _admit_and_spawn(
        linux_guard, caplog, tracking_id="t-2", budget=garbage
    )
    assert payload["budget_kind"] == ""
    assert payload["budget_kind"] in ("",) + BUDGET_KINDS


# ── C-4 — the refusal must not MISATTRIBUTE ────────────────────────────────


def test_a_non_budget_refusal_never_claims_a_budget_term():
    """``unit-spawn-refused`` / ``containment-unavailable`` ⇒ ``""``.

    The block those refusals carry is the ADMITTED snapshot (its kind is
    ``projection``), but the refusal was NOT produced by a budget term.
    """
    for reason in ("unit-spawn-refused", "containment-unavailable"):
        raw = build_refusal_envelope(
            reason,
            surface="bash.exec",
            budget={
                "budget_kind": "projection",
                "fleet_reserved_bytes": 2147483648,
                "admission_floor_bytes": 268435456,
            },
        )
        payload = json.loads(raw)
        assert payload["reason"] == reason
        assert payload["budget_kind"] == "", payload["budget_kind"]
        # The other truth keys are still filled — only the KIND is gated.
        assert payload["reservation_bytes"] == 2147483648
        assert payload["admission_floor_bytes"] == 268435456


def test_a_budget_refusal_keeps_its_kind():
    """The BUDGET refusals keep the term that produced them (both-GREEN)."""
    raw = build_refusal_envelope(
        "budget-reservation-saturated",
        surface="bash.exec",
        budget={"budget_kind": "projection"},
    )
    assert json.loads(raw)["budget_kind"] == "projection"

    raw = build_refusal_envelope(
        "budget-exhausted",
        surface="proc.exec",
        budget={"budget_kind": "measured"},
    )
    assert json.loads(raw)["budget_kind"] == "measured"

    raw = build_refusal_envelope(
        "budget-inconsistent",
        surface="bash.exec",
        budget={"budget_kind": "inconsistent"},
    )
    assert json.loads(raw)["budget_kind"] == "inconsistent"


def test_a_budget_refusal_with_a_garbage_kind_claims_nothing():
    """A kind outside the vocabulary is clamped — even on a budget refusal."""
    raw = build_refusal_envelope(
        "budget-exhausted",
        surface="bash.exec",
        budget={"budget_kind": "bogus"},
    )
    assert json.loads(raw)["budget_kind"] == ""


# ── C-5 — the kill envelope is UNTOUCHED (BOTH-GREEN fence) ─────────────────


def test_the_kill_envelope_is_untouched():
    """The kill's kind stays ``measured`` and the 36-key set is unchanged."""
    record = make_record()
    payload = build_ram_envelope_payload(record)
    assert payload["budget_kind"] == "measured"
    assert tuple(payload.keys()) == ENVELOPE_KEYS
    assert len(ENVELOPE_KEYS) == 36
