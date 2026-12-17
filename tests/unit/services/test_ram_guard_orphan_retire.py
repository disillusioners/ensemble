"""The ORPHAN retire net — the 2026-12-17 RAM-guard orphan commission.

**THE DEFECT (the fleet saturation).**  A contained bash exec that runs
and EXITS BETWEEN two ticks stranded 256 MiB of 0-measured paper for up
to a full 25-tick sweep period (25-125 s):

* the LANE's C1 fast path is unwinnable — the unit was garbage
  collected, so ``systemctl stop`` no longer returns 0 and the lane
  cannot pass the ``unit_stopped=True`` confirmation;
* the TICK-PATH empty-cgroup leg refuses the record — the unit was
  never observed NON-EMPTY (the slow-start guard), because it ran and
  exited between two ticks;
* the ONLY reclaim left was the 25-tick liveness sweep ⇒ a full sweep
  period of stranded paper per orphan.

With ~1 fast-exit per 6 s the fleet saturated: ``fleet_remaining`` went
negative and every new execution was refused with
``budget-reservation-saturated`` (the holders ledger showed 6-7 rows of
the shape ``<tracking>:bash:ensemble-exec-<tracking>.service:268435456:0:<age_s>``
— 256 MiB of paper, 0 measured bytes, the age in SECONDS).

**THE FIX (guard-side, two legs).**

* the PROVEN-GONE tick-rate leg — FENCE-INDEPENDENT: the unit's own
  state read SUCCEEDED and reports the vanished shape, the unit's cgroup
  DIRECTORY is gone, no env-stamped process is alive, and the record's
  group count is zero — TWICE in a row (one observation is never
  enough);
* the ORPHAN TTL backstop — a 0-measured reservation older than
  ``RAM_GUARD_ORPHAN_TTL_TICKS`` ticks is reclaimed REGARDLESS of its
  creation shape, and it OVERRIDES the F7 skip (the "the payload may
  still exec" skip has no end of its own).

**THE ADMISSION IS UNTOUCHED.**  The floor, the fail-closed refusal,
the envelope's shape and the containment are the pre-fix behaviour —
this file pins that too (test 6).

**THE FIXTURE'S SHAPE (read this before reading an assertion).**  The
house ``_service_guard`` fixture registers the record with
``start_time_jiffies=1`` while the synthetic tree's leader carries
starttime 4242 ⇒ the leader reads as REPLACED ⇒ the record observes NO
member and measures 0 bytes.  That is exactly the ORPHAN shape (the
payload is gone, the paper is the floor + the margin) — the same
``268435456:0`` pair the live holders ledger carries.

House fences: no subprocesses, no signals, no host mutation — the
scripted unit reader answers every platform question, the cgroup root
is a tmp tree, and the procfs tree is the synthetic one.
"""

from __future__ import annotations

import json

from daemon.services.ram_guard.guard import (
    RAM_GUARD_ORPHAN_TTL_TICKS,
    RAM_GUARD_PROVEN_GONE_TICKS,
    RAM_GUARD_SWEEP_EVERY_TICKS,
    RAM_GUARD_UNIT_EMPTY_TICKS,
)
from daemon.services.ram_guard.verdict import STATE_KILL_FAILED, STATE_RELEASED
from tests.unit.services.test_ram_guard_reservation_leaks import (
    ALIVE,
    AVAILABLE,
    FLOOR,
    N01_VANISHED,
    PAPER_FLOOR,
    UNIT_NAME,
    _admit,
    _FixedFootprint,
    _fleet_reserved,
    _service_guard,
    _unit_state,
    _usage,
    _vanish,
)
from tests.unit.services.test_ram_guard_guard import make_guard

MIB = 1024 * 1024

#: The paper a 0-measured ORPHAN holds — the floor plus the growth
#: margin.  It is the pair the live holders ledger carries
#: (``268435456:0``).
ORPHAN_PAPER_BYTES = 268435456


def _constants_are_module_constants() -> None:
    """The two new disciplines are MODULE CONSTANTS (never knobs)."""
    assert RAM_GUARD_PROVEN_GONE_TICKS == 2
    assert RAM_GUARD_ORPHAN_TTL_TICKS == 50
    # the TTL is TWO sweep periods — the sweep is the cadence that owns
    # the reclamation of a reservation the tick-rate legs cannot prove.
    assert RAM_GUARD_ORPHAN_TTL_TICKS == 2 * RAM_GUARD_SWEEP_EVERY_TICKS
    # the PROVEN-GONE leg uses the SAME "one observation is never
    # enough" discipline as the empty-cgroup leg.
    assert RAM_GUARD_PROVEN_GONE_TICKS == RAM_GUARD_UNIT_EMPTY_TICKS


def _ttl_only_shape(tmp_path, monkeypatch, *, read_failed=True, dir_present=True):
    """A record ONLY the TTL backstop could reclaim.

    The unit's cgroup DIRECTORY may be present (with an empty
    ``cgroup.procs``) ⇒ the F7 skip holds the record in the ordinary
    sweep; and the unit-state read may FAIL ⇒ UNKNOWN ⇒ the PROVEN-GONE
    leg can never prove it gone.  The TTL backstop is the ONLY
    remaining leg.
    """
    guard, reader, record = _service_guard(
        tmp_path,
        monkeypatch,
        fence=False,
        alive=bool(dir_present),
        cgroup_empty=True,
    )
    reader.state = _unit_state(**ALIVE)
    for _ in range(2):
        guard._tick_once()
    # the empty-cgroup complement ⇒ the record's group count is 0
    assert record.group_member_count == 0, record.group_member_count
    # the unit was NEVER observed holding a process ⇒ the F7 skip holds
    assert record.unit_seen_non_empty is False
    if read_failed:
        # the unit-state read FAILS ⇒ UNKNOWN
        reader.state = _unit_state(read_failed=True, returncode=1)
    return guard, reader, record


# ── (1) the fast-exit unit ────────────────────────────────────────────────


def test_the_fast_exit_unit_is_retired_within_three_ticks(tmp_path, monkeypatch):
    """(1) A unit that ran and EXITED BETWEEN two ticks is reclaimed NOW.

    The shape: the unit VANISHED before the first sample (its cgroup
    directory is GONE and its own state reports the vanished shape) and
    it was NEVER observed non-empty — the slow-start guard's evidence
    is absent, so the pre-fix tree held its paper until the 25-tick
    sweep.  The new leg retires it on the SECOND consecutive
    PROVEN-GONE observation.
    """
    _constants_are_module_constants()
    guard, reader, record = _service_guard(
        tmp_path, monkeypatch, fence=False, alive=False
    )
    # the unit VANISHED before the first sample
    _vanish(guard, reader)
    assert record.unit_seen_non_empty is False
    before = _fleet_reserved(guard)
    assert before > 0, before

    # TICK 1 — one observation is never enough.
    guard._tick_once()
    assert "t-1" in guard._registry, "the orphan was retired on ONE observation"
    assert record.proven_gone_ticks == 1, record.proven_gone_ticks
    # the paper the fleet now holds is the ORPHAN's pair: 256 MiB of
    # paper over 0 measured bytes (the live holders ledger's shape).
    assert _fleet_reserved(guard) == ORPHAN_PAPER_BYTES, _fleet_reserved(guard)

    # TICK 2 — the second CONSECUTIVE observation ⇒ retired.
    guard._tick_once()
    assert "t-1" not in guard._registry, (
        "the proven-gone orphan was NOT retired by the tick leg"
    )
    assert record.reservation_returned is True
    assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)
    # the verdict stays READABLE (the released cache)
    assert guard.read_verdict("t-1") is record


# ── (2) the fence-OFF production posture ──────────────────────────────────


def test_the_proven_gone_retire_works_with_the_fence_off(tmp_path, monkeypatch):
    """(2) The PRODUCTION posture: the deny fence is OFF.

    The fence-gated leg (``_retire_vanished_units``) is INERT with the
    fence OFF — the escape cannot be excluded, so the R6 GONE predicate
    is UNKNOWN and that leg never fires.  The new leg is
    FENCE-INDEPENDENT: it does not infer "the payload is dead" from the
    cgroup's absence, it demands POSITIVE evidence — and it reclaims
    the orphan while the fence-gated leg stays silent.
    """
    guard, reader, record = _service_guard(
        tmp_path, monkeypatch, fence=False, alive=False
    )
    assert guard._exec_deny_unit_spawn is False
    _vanish(guard, reader)
    before = _fleet_reserved(guard)
    assert before > 0, before

    guard._tick_once()
    guard._tick_once()

    assert "t-1" not in guard._registry
    assert record.state == STATE_RELEASED
    assert guard.read_verdict("t-1") is record
    assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)
    # the FENCE-GATED leg never fired (the fence is OFF) — the new leg
    # is the one that reclaimed the orphan.
    assert guard._retire_vanished_units() == 0


# ── (3) a live unit is NEVER retired ──────────────────────────────────────


def test_a_live_unit_is_never_retired_by_either_leg(tmp_path, monkeypatch):
    """(3) A LIVE payload keeps its paper — for ever.

    The unit is alive, its cgroup holds a process (the empty-cgroup
    complement never fires) and its payload is measured ⇒ neither the
    PROVEN-GONE leg nor the TTL backstop may touch it — not even after
    more than two TTL periods.
    """
    guard, reader, record = _service_guard(
        tmp_path, monkeypatch, fence=False, alive=True, cgroup_empty=False
    )
    reader.state = _unit_state(**ALIVE)
    for _ in range(RAM_GUARD_ORPHAN_TTL_TICKS * 2 + 5):
        guard._tick_once()
    assert "t-1" in guard._registry, "a live unit was retired by the orphan net"
    assert record.reservation_returned is False
    assert record.state != STATE_RELEASED
    assert _fleet_reserved(guard) > 0, _fleet_reserved(guard)
    # the unit really held a process (the slow-start evidence exists)
    assert record.unit_seen_non_empty is True


# ── (4) the TTL backstop ──────────────────────────────────────────────────


def test_the_ttl_backstop_reclaims_a_record_the_evidence_leg_cannot_prove_gone(
    tmp_path, monkeypatch
):
    """(4) The HARD backstop: a 0-measured reservation, aged out.

    The shape the PROVEN-GONE leg CANNOT prove (the unit-state read
    FAILS ⇒ UNKNOWN) and the F7 skip holds (the unit's cgroup DIRECTORY
    is present, its ``cgroup.procs`` is empty, and the payload was
    never observed in it) ⇒ the paper is held until the TTL expires.

    The TTL is the F7 skip's end: it OVERRIDES the skip once the
    reservation is older than ``RAM_GUARD_ORPHAN_TTL_TICKS`` and there
    is NO evidence of a live payload process.
    """
    guard, reader, record = _ttl_only_shape(tmp_path, monkeypatch)
    before = _fleet_reserved(guard)
    assert before > 0, before

    # the TTL has NOT expired ⇒ the paper is KEPT.
    for _ in range(RAM_GUARD_ORPHAN_TTL_TICKS - 3):
        guard._tick_once()
    assert guard._tick_age(record) == RAM_GUARD_ORPHAN_TTL_TICKS - 1
    assert "t-1" in guard._registry, "the TTL backstop fired BEFORE its age"
    assert record.reservation_returned is False
    assert _fleet_reserved(guard) > 0, _fleet_reserved(guard)

    # the next tick is a sweep tick (50 % 25 == 0) and the age reaches
    # the TTL ⇒ the sweep reclaims it (the F7 skip is OVERRIDDEN).
    guard._tick_once()
    assert guard._tick_age(record) == RAM_GUARD_ORPHAN_TTL_TICKS
    assert "t-1" not in guard._registry, (
        "the TTL backstop did NOT reclaim the aged 0-measured reservation"
    )
    assert record.reservation_returned is True
    assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)


def test_the_ttl_backstop_reclaims_a_dir_present_record_too(
    tmp_path, monkeypatch
):
    """(4a) The TTL's second UNKNOWN shape: dir PRESENT, state READABLE.

    Here the unit-state read SUCCEEDS and even reports the ALIVE shape
    (a non-empty ``ControlGroup``) while the record was never observed
    holding a process and measures 0 bytes.  The PROVEN-GONE leg refuses
    it (the state is not the vanished shape and the directory is
    present); the F7 skip holds it; the TTL backstop is what ends it.
    """
    guard, reader, record = _ttl_only_shape(
        tmp_path, monkeypatch, read_failed=False, dir_present=True
    )
    before = _fleet_reserved(guard)
    assert before > 0, before
    # the helper already ran TWO ticks ⇒ TTL-3 more lands at TTL-1.
    for _ in range(RAM_GUARD_ORPHAN_TTL_TICKS - 3):
        guard._tick_once()
    assert guard._tick_age(record) == RAM_GUARD_ORPHAN_TTL_TICKS - 1
    assert "t-1" in guard._registry, "the TTL backstop fired BEFORE its age"
    guard._tick_once()
    assert guard._tick_age(record) == RAM_GUARD_ORPHAN_TTL_TICKS
    assert "t-1" not in guard._registry, (
        "the TTL backstop did NOT reclaim the dir-present orphan"
    )
    assert record.reservation_returned is True
    assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)


def test_the_ttl_backstop_keeps_a_reservation_that_is_still_measured(
    tmp_path, monkeypatch
):
    """(4b) The TTL backstop is 0-MEASURED only.

    A reservation that still measures bytes is NEVER reclaimed by the
    backstop, however old it is: the LEDGER's own reader is the
    authority (the backstop must never disagree with the pricing).
    """
    guard, reader, record = _service_guard(
        tmp_path,
        monkeypatch,
        fence=False,
        alive=True,
        cgroup_empty=True,
        usage_result=_usage(rss_bytes=8 * MIB),
    )
    reader.state = _unit_state(**ALIVE)
    for _ in range(2):
        guard._tick_once()
    # the ledger's own reader says the record MEASURES
    assert record.ledger_anchor_state == "measured", record.ledger_anchor_state
    reader.state = _unit_state(read_failed=True, returncode=1)
    for _ in range(RAM_GUARD_ORPHAN_TTL_TICKS + 5):
        guard._tick_once()
    assert "t-1" in guard._registry, (
        "the TTL backstop reclaimed a MEASURED reservation"
    )
    assert record.reservation_returned is False


# ── (5) exactly-once under the race ───────────────────────────────────────


def test_the_paper_is_returned_exactly_once_when_the_lane_races_the_leg(
    tmp_path, monkeypatch
):
    """(5) The lane's release racing the tick leg ⇒ the paper comes back ONCE.

    Both orders are exercised: the tick leg first (the lane then finds
    NOTHING to retire) and the lane first (the leg then finds nothing).
    The ledger's ``release_grant`` is spied: EXACTLY ONE call per
    tracking id, never two.
    """
    # ── order A: the tick leg wins the race ──
    guard, reader, record = _service_guard(
        tmp_path / "tick-first", monkeypatch, fence=False, alive=False
    )
    _vanish(guard, reader)
    before = _fleet_reserved(guard)
    assert before > 0, before
    calls: list[str] = []
    original = guard._budget.release_grant

    def counting(reservation_id):
        calls.append(str(reservation_id))
        return original(reservation_id)

    monkeypatch.setattr(guard._budget, "release_grant", counting)
    guard._tick_once()
    guard._tick_once()
    assert "t-1" not in guard._registry
    assert len(calls) == 1, calls
    # the lane's release finds NOTHING to retire (no double return)
    assert guard.release("t-1", unit_stopped=True) is False
    assert guard.release("t-1") is False
    assert len(calls) == 1, calls
    assert record.reservation_returned is True
    assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)

    # ── order B: the lane wins the race ──
    guard2, reader2, record2 = _service_guard(
        tmp_path / "lane-first", monkeypatch, fence=False, alive=False
    )
    _vanish(guard2, reader2)
    calls2: list[str] = []
    original2 = guard2._budget.release_grant

    def counting2(reservation_id):
        calls2.append(str(reservation_id))
        return original2(reservation_id)

    monkeypatch.setattr(guard2._budget, "release_grant", counting2)
    assert guard2.release("t-1", unit_stopped=True) is True
    assert len(calls2) == 1, calls2
    assert record2.reservation_returned is True
    # the tick leg finds NOTHING to retire ⇒ no second return
    guard2._tick_once()
    guard2._tick_once()
    assert len(calls2) == 1, calls2
    assert _fleet_reserved(guard2) == 0, _fleet_reserved(guard2)


# ── (6) the admission is UNCHANGED ─────────────────────────────────────────


def test_the_admission_floor_and_the_refusal_are_unchanged(
    tmp_path, monkeypatch
):
    """(6) The ADMISSION side is byte-identical — the fix is retire-side.

    The floor (256 MiB), the fail-closed ``budget-reservation-saturated``
    refusal, the envelope's key set and the containment ("nothing was
    armed") are the PRE-FIX behaviour.
    """
    import inspect

    from daemon.services.ram_guard.errors import (
        ENVELOPE_KEYS,
        build_refusal_envelope,
    )
    from daemon.services.ram_guard.guard import RamGuard

    # the TTL is a MODULE CONSTANT — never an operator knob.
    parameters = set(inspect.signature(RamGuard.__init__).parameters)
    assert not any(
        "orphan" in name or "ttl" in name.lower() for name in parameters
    ), sorted(parameters)

    guard, _root = make_guard(
        tmp_path,
        platform="linux",
        daemon_footprint=_FixedFootprint(256 * MIB),
    )
    monkeypatch.setattr(guard, "_available_bytes", lambda: AVAILABLE)
    # a DERIVED ceiling (the house fixture injects an explicit one, and
    # an explicit ceiling is exempt from the admission floor) ⇒ the
    # floor applies ⇒ this is the PRODUCTION admission shape.
    guard._explicit_ceiling_bytes = None
    guard._explicit_ceiling_mib = None

    # ── the FLOOR: the admission floor is 256 MiB, the provisional
    # paper is the small paper floor — both unchanged ──
    outcome = _admit(guard, tracking_id="t-fresh", instance_id="i-fresh")
    assert outcome.budget["admission_floor_bytes"] == FLOOR, outcome.budget
    assert outcome.reserved_bytes == PAPER_FLOOR, outcome.reserved_bytes
    assert outcome.budget["budget_kind"] == "projection", outcome.budget

    # ── the fleet saturates ⇒ the fail-closed refusal ──
    refusal = None
    for index in range(64):
        candidate = guard.admit(
            tracking_id="t-%d" % index, instance_id="i-%d" % index, lane="bash"
        )
        if not candidate.admitted:
            refusal = candidate
            break
        guard.register(
            tracking_id="t-%d" % index,
            instance_id="i-%d" % index,
            lane="bash",
            pid=4242,
            pgid=4242,
            start_time_jiffies=1,
            ceiling_bytes=512 * MIB,
            unit="ensemble-exec-t-%d.service" % index,
            containment="service",
            reserved_bytes=candidate.reserved_bytes,
        )
    assert refusal is not None, "the fleet never saturated"
    assert refusal.reason == "budget-reservation-saturated", refusal.reason
    assert refusal.budget["budget_kind"] == "projection", refusal.budget
    assert refusal.budget["admission_floor_bytes"] == FLOOR, refusal.budget

    # ── the ENVELOPE's shape is byte-identical ──
    raw = build_refusal_envelope(
        refusal.reason or "refused",
        surface="bash.exec",
        budget=refusal.budget,
        containment="none",
        holders_total=refusal.holders_total,
        holders=refusal.holders,
    )
    payload = json.loads(raw)
    assert list(payload.keys()) == list(ENVELOPE_KEYS)
    assert payload["reason"] == "budget-reservation-saturated"
    # ── the CONTAINMENT: nothing was armed on a refusal ──
    assert payload["containment"] == "none", payload["containment"]
    assert payload["unit"] is None, payload["unit"]


def test_the_orphan_shape_the_holders_ledger_shows_is_the_one_we_reclaim(
    tmp_path, monkeypatch
):
    """(6b) The holders line's ORPHAN shape is the shape we reclaim.

    The live fleet's holders read ``<tracking>:bash:ensemble-exec-<tracking>.service:268435456:0:<age_s>``
    — 256 MiB of paper, 0 measured bytes, the age in SECONDS.  This
    node pins that shape on the guard's own holder view and shows the
    new leg reclaiming exactly it.
    """
    guard, reader, record = _service_guard(
        tmp_path, monkeypatch, fence=False, alive=False
    )
    _vanish(guard, reader)
    guard._tick_once()
    holders, total = guard._holders_view(guard._registry_view())
    assert total == 1, total
    row = holders[0]
    assert row["unit"] == UNIT_NAME, row
    assert row["measured_bytes"] == 0, row
    assert row["reservation_bytes"] == ORPHAN_PAPER_BYTES, row
    assert row["age_s"] >= 0, row
    rendered = guard._render_holders(holders)
    parts = rendered.split(":")
    assert parts[0] == "t-1", rendered
    assert parts[2] == UNIT_NAME, rendered
    assert int(parts[3]) == ORPHAN_PAPER_BYTES, rendered
    assert int(parts[4]) == 0, rendered  # the measured bytes
    # …and the leg reclaims it.
    guard._tick_once()
    assert "t-1" not in guard._registry
    assert _fleet_reserved(guard) == 0, _fleet_reserved(guard)


def test_a_kill_failed_record_is_never_retired_by_the_orphan_net(
    tmp_path, monkeypatch
):
    """(6c) A KILL_FAILED record keeps its paper (the GONE leg's rule).

    Its survivors may still hold their memory ⇒ neither the PROVEN-GONE
    leg nor the TTL backstop may retire it.
    """
    guard, reader, record = _ttl_only_shape(tmp_path, monkeypatch)
    record.state = STATE_KILL_FAILED
    for _ in range(RAM_GUARD_ORPHAN_TTL_TICKS + 5):
        guard._tick_once()
    assert "t-1" in guard._registry, (
        "the orphan net retired a KILL_FAILED record"
    )
    assert record.reservation_returned is False


def test_a_claimed_record_is_never_retired_by_the_orphan_net(
    tmp_path, monkeypatch
):
    """(6d) A CLAIMED record keeps its paper (the lane owns its release)."""
    guard, reader, record = _ttl_only_shape(tmp_path, monkeypatch)
    record.claim_token = 4242
    for _ in range(RAM_GUARD_ORPHAN_TTL_TICKS + 5):
        guard._tick_once()
    assert "t-1" in guard._registry, (
        "the orphan net retired a CLAIMED record"
    )
    assert record.reservation_returned is False


def test_a_live_env_stamped_process_keeps_the_paper(tmp_path, monkeypatch):
    """(6e) The POSITIVE liveness term — a stamped process keeps the paper.

    The env-stamp index is the tick's own free liveness signal: a live
    process carrying this execution's ownership stamp ⇒ the payload
    lives ⇒ the record is never "gone", whatever the unit's state says.
    """
    guard, reader, record = _ttl_only_shape(tmp_path, monkeypatch)
    monkeypatch.setattr(
        guard, "_scan_env_stamp_index", lambda records: {"t-1": (4242,)}
    )
    for _ in range(RAM_GUARD_ORPHAN_TTL_TICKS + 5):
        guard._tick_once()
    assert "t-1" in guard._registry, (
        "the orphan net retired a record with a LIVE stamped process"
    )
    assert record.reservation_returned is False
