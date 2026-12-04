"""G3.2 — the shutdown fixture: final flush → bounded join → drop-and-count.

Learning-engine Phase 3, T3.2 / D3.3 (B-C). Three legs, each with the
invariant ``enqueued == landed_in_db + sum(drop_counts)``:

(a) the buffer is NON-EMPTY at ``stop()`` (the drainer is paused on a
    blocked write) ⇒ the FINAL FLUSH lands the buffered rows;
(b) the repository is FORCED TO FAIL ⇒ ``db_error`` counts exactly the
    rows that did not land;
(c) a deliberately STUCK drainer ⇒ ``stop()`` returns inside its
    bounded budget and ``drainer_dead`` counts the rows it holds.

A shutdown that loses rows WITHOUT a counted event is RED — that is
the invariant every leg asserts.

HERMETIC SUBSTRATE — DISCLOSED: this module opens IN-MEMORY SQLite
connections only (``create_engine("sqlite://", ...)`` with a
``StaticPool``). The fake repositories are plain Python objects. No
live database, no daemon, no network.
"""

from __future__ import annotations

import asyncio
import threading
import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, select

from daemon.repositories.llm_token_ledger.models import M1
from daemon.repositories.llm_token_ledger.repository import M1Repository
from daemon.services.learning_engine import m1_sink
from daemon.services.learning_engine.m1_schema import (
    DROP_LABELS,
    LATE_ARRIVAL_LABEL,
)


@pytest.fixture(autouse=True)
def _clean_sink():
    """Reset the process-local sink state around every test."""
    m1_sink._reset_state()
    yield
    m1_sink._reset_state()


def _mem_engine():
    """An in-memory SQLite engine usable from the drainer's thread."""
    return create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


class _UsageResponse:
    """A response carrying ``usage_metadata`` (the LangChain shape)."""

    usage_metadata = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
    response_metadata = {"model_name": "test-model"}


def _stored_rows(engine) -> list:
    with Session(engine) as session:
        return list(session.exec(select(M1)).all())


def _extra_total(counts: dict) -> int:
    """The sum of the THREE DECLARED EXTRA counters (outside the closed set).

    ``late_arrival`` joined ``sink_error`` / ``unknown_site`` per the B1
    ruling (2026-12-04): all three count CALLS, never rows.
    """
    labels = {"sink_error", "unknown_site", "late_arrival"}
    return sum(count for label, count in counts.items() if label in labels)


def _assert_invariant(engine, counts, enqueued: int) -> None:
    """``enqueued == landed_in_db + sum(policy drop counts)`` — no silent loss.

    The drop term is the plan's CLOSED POLICY set only (D3.3): the three
    declared extras count CALLS that never became an enqueued row, so
    they can never legitimately absorb a lost enqueued row. They are
    asserted to be ZERO here — a leg that leaked one is RED.
    ``late_arrival`` is asserted SEPARATELY AT ZERO by name (B1): a
    post-stop CALL folded into any loss accounting is the masking
    defect this invariant exists to prevent.
    """
    landed = len(_stored_rows(engine))
    dropped = m1_sink.drop_total()
    assert enqueued == landed + dropped, (
        f"rows lost without a counted event: enqueued={enqueued} "
        f"landed={landed} dropped={dropped} counters={counts}"
    )
    assert _extra_total(counts) == 0, (
        f"a leg must not count an extra-label drop: counters={counts}"
    )
    assert counts.get("late_arrival", 0) == 0, (
        f"a leg must not count a late arrival: counters={counts}"
    )


class _GatedRepository:
    """A repository whose FIRST write blocks on a gate.

    The gate models a slow/stuck database write: the drainer sits in
    the write holding its batch while the test queues more rows.
    """

    def __init__(self, engine, gate: threading.Event | None = None):
        self._real = M1Repository(engine)
        self._gate = gate
        self.calls = 0
        self.batches: list[int] = []
        self.entered = threading.Event()

    def insert_batch(self, rows):
        self.calls += 1
        if self._gate is not None and self.calls == 1:
            self.entered.set()
            self._gate.wait(timeout=30.0)
        self.batches.append(len(rows))
        return self._real.insert_batch(rows)


# ── leg (a): a non-empty buffer at stop() ─────────────────────────────


async def test_leg_a_the_final_flush_lands_the_buffered_rows(monkeypatch):
    """MUTATION (skip the final flush): the buffered rows never land ⇒ red."""
    monkeypatch.setattr(m1_sink, "FLUSH_INTERVAL_S", 0.1)
    engine = _mem_engine()
    M1.__table__.create(engine)
    gate = threading.Event()
    repo = _GatedRepository(engine, gate)
    m1_sink.configure_repository(lambda: repo)
    m1_sink.arm(True)

    # One row: the drainer collects it and blocks inside the write.
    m1_sink.record_llm_usage(
        _UsageResponse(), instance_id="inst-1", site="dispatch"
    )
    assert repo.entered.wait(timeout=10.0), "the drainer never entered the write"

    # Twenty more rows: they stay buffered (the drainer is blocked).
    for _ in range(20):
        m1_sink.record_llm_usage(
            _UsageResponse(), instance_id="inst-1", site="dispatch"
        )
    buffered = m1_sink._queue.qsize()
    assert buffered == 20, buffered

    # The stop request + the gate release: the drainer's write finishes
    # and it exits (it takes NO further rows — the stop was requested).
    timer = threading.Timer(0.2, gate.set)
    timer.start()
    started = time.monotonic()
    counts = await m1_sink.stop()
    elapsed = time.monotonic() - started
    timer.join()

    assert elapsed < 12.0, elapsed
    # The final flush was ONE transaction carrying the buffered rows.
    assert repo.batches[-1] == buffered, repo.batches
    # …and it was ONE ``insert_batch`` CALL: the drainer's own write (the
    # single gated row) plus the final flush — exactly two calls, the
    # second carrying the WHOLE buffered set. A flush split across two
    # calls, or one that landed the rows a call at a time, is RED.
    assert repo.calls == 2, repo.calls
    # Every enqueued row landed — nothing was lost.
    assert len(_stored_rows(engine)) == 21
    _assert_invariant(engine, counts, enqueued=21)
    assert m1_sink.drop_total() == 0, counts


# ── leg (b): the repository is forced to fail ─────────────────────────


async def test_leg_b_a_failing_final_flush_counts_db_error(monkeypatch):
    """MUTATION (swallow the write failure): the counter differs ⇒ red."""
    monkeypatch.setattr(m1_sink, "FLUSH_INTERVAL_S", 0.1)
    engine = _mem_engine()
    M1.__table__.create(engine)

    class _FailingRepository:
        def __init__(self):
            self.calls = 0

        def insert_batch(self, rows):
            self.calls += 1
            raise RuntimeError("db is down")

    repo = _FailingRepository()
    m1_sink.configure_repository(lambda: repo)
    m1_sink.arm(True)

    for _ in range(5):
        m1_sink.record_llm_usage(
            _UsageResponse(), instance_id="inst-1", site="dispatch"
        )
    # Let the drainer fail once (re-enqueue) and fail again (drop-count).
    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline and repo.calls < 2:
        time.sleep(0.02)

    counts = await m1_sink.stop()

    # The FIXTURE really enqueued five rows — the measured population is
    # the REAL one, not an empty collection the counter trivially
    # satisfies.
    assert counts.get("rows_enqueued") == 5, counts
    assert counts.get("db_error", 0) == 5, counts
    assert len(_stored_rows(engine)) == 0
    _assert_invariant(engine, counts, enqueued=5)


# ── leg (c): a deliberately stuck drainer ─────────────────────────────


async def test_leg_c_a_stuck_drainer_is_bounded_and_counted(monkeypatch):
    """MUTATION (join without a bound): the test times out ⇒ red."""
    monkeypatch.setattr(m1_sink, "FLUSH_INTERVAL_S", 0.1)
    engine = _mem_engine()
    M1.__table__.create(engine)
    gate = threading.Event()  # never released until the assertions are done
    repo = _GatedRepository(engine, gate)
    m1_sink.configure_repository(lambda: repo)
    m1_sink.arm(True)

    try:
        # One row: the drainer collects it and blocks inside the write.
        m1_sink.record_llm_usage(
            _UsageResponse(), instance_id="inst-1", site="dispatch"
        )
        assert repo.entered.wait(timeout=10.0), "the drainer never entered the write"
        # Five more rows stay buffered.
        for _ in range(5):
            m1_sink.record_llm_usage(
                _UsageResponse(), instance_id="inst-1", site="dispatch"
            )
        assert m1_sink._queue.qsize() == 5

        started = time.monotonic()
        counts = await m1_sink.stop()
        elapsed = time.monotonic() - started

        # The bounded budget, pinned BY NAME (B2 — was the decorative
        # literal ``< 12.0``, green under a 5.0 → 10.0 JOIN mutation):
        # the quiesce is DEDUCTED from the join (``m1_sink.stop()`` step
        # 2), so the whole shutdown lands within ~``JOIN_TIMEOUT_S`` in
        # total, and never below the quiesce wait. The slack is
        # scheduling jitter ONLY — +2 s tolerates a loaded CI host but
        # deliberately does NOT absorb a doubled budget: a
        # ``JOIN_TIMEOUT_S`` raised 5.0 → 10.0 needs ~10 s here and
        # trips the DESIGNED-BUDGET tripwire below (a ~7 s slack would
        # absorb the 2× change and the bound would be decorative again).
        assert elapsed < m1_sink.JOIN_TIMEOUT_S + 2.0, elapsed
        assert elapsed >= m1_sink.QUIESCE_TIMEOUT_S, elapsed
        # DESIGNED-BUDGET TRIPWIRE (B2): the shutdown budget is
        # QUIESCE_TIMEOUT_S (1 s) + JOIN_TIMEOUT_S (5 s) = 6 s BY DESIGN
        # (phase3-plan.md D3.3). A change to either constant must
        # update this pin CONSCIOUSLY — this is the assertion a
        # ``JOIN_TIMEOUT_S`` 5.0 → 10.0 farm mutation REDs (11.0 != 6.0).
        assert m1_sink.QUIESCE_TIMEOUT_S + m1_sink.JOIN_TIMEOUT_S == 6.0, (
            m1_sink.QUIESCE_TIMEOUT_S,
            m1_sink.JOIN_TIMEOUT_S,
        )
        # The stuck drainer's in-flight batch is counted, not lost silently.
        # EXACTLY its one in-flight row: the drainer took ONE row before
        # the gate blocked, and the five buffered rows went through the
        # final flush (they landed — asserted below) and are NOT
        # double-counted here. A ``>= 1`` would stay green if the
        # implementation OVER-counted (e.g. counted the flushed rows as
        # dead as well), so the loss would be inflated without the loss.
        assert counts.get("drainer_dead", 0) == 1, counts
        # The buffered rows still landed through the final flush.
        assert len(_stored_rows(engine)) == 5
        _assert_invariant(engine, counts, enqueued=6)
    finally:
        # Release the stuck write so the daemon thread can exit.
        gate.set()


async def test_stop_waits_for_the_drainers_in_flight_write(monkeypatch):
    """MUTATION (join with no wait): the row is not in the database when
    ``stop()`` returns ⇒ red.

    The write takes LONGER than the quiesce wait (1 s) and SHORTER than
    the join budget (5 s), so only the BOUNDED JOIN can make the row
    land before ``stop()`` returns.
    """
    monkeypatch.setattr(m1_sink, "FLUSH_INTERVAL_S", 0.1)
    engine = _mem_engine()
    M1.__table__.create(engine)
    started = threading.Event()

    class _SlowRepository:
        def __init__(self):
            self._real = M1Repository(engine)

        def insert_batch(self, rows):
            started.set()
            time.sleep(2.0)
            return self._real.insert_batch(rows)

    m1_sink.configure_repository(lambda: _SlowRepository())
    m1_sink.arm(True)
    m1_sink.record_llm_usage(
        _UsageResponse(), instance_id="inst-1", site="dispatch"
    )
    assert started.wait(timeout=10.0), "the drainer never started the write"

    await m1_sink.stop()

    assert len(_stored_rows(engine)) == 1, (
        "stop() returned before the drainer's in-flight write landed"
    )


# ── the never-armed sink ──────────────────────────────────────────────


async def test_stop_on_a_never_armed_sink_does_not_raise():
    """MUTATION (touch the queue before the armed check): the test errors ⇒ red."""
    counts = await m1_sink.stop()
    assert isinstance(counts, dict)
    assert m1_sink.drop_total() == 0
    assert counts.get("rows_enqueued") is None


async def test_stop_is_idempotent():
    """A second ``stop()`` adds NO counts.

    MUTATION (double-count on a second stop — e.g. re-fire a
    ``drainer_dead`` bump at the top of ``stop()``): the second stop's
    counters differ from the INDEPENDENT empty-sink expectation ⇒ red.

    W2 (was a self-compare tautology, ``drop_total() == drop_total()``):
    the assertion now names the independent expectation — a sink that
    never enqueued a row must stay at ZERO counts across BOTH stops.
    """
    m1_sink.arm(True)
    first = await m1_sink.stop()
    second = await m1_sink.stop()
    # Independent expectation: an empty, never-fed sink counts nothing —
    # a second stop that double-counted would surface a nonzero label.
    assert first == {}, first
    assert second == {}, second
    assert m1_sink.drop_total() == 0


# ── B1.1: lost row + spurious extra ⇒ the invariant RAISES ───────────


async def test_leg_lost_row_plus_spurious_extra_raises(monkeypatch):
    """MUTATION (fold the extras into the drop term): the leg goes GREEN
    instead of RED ⇒ red. Uses the PRODUCTION ``drop_total()``."""
    monkeypatch.setattr(m1_sink, "FLUSH_INTERVAL_S", 0.1)
    engine = _mem_engine()
    M1.__table__.create(engine)
    repo = M1Repository(engine)
    m1_sink.configure_repository(lambda: repo)
    m1_sink.arm(True)

    for _ in range(10):
        m1_sink.record_llm_usage(
            _UsageResponse(), instance_id="inst-1", site="dispatch"
        )

    # Let the rows land.
    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline and len(_stored_rows(engine)) < 10:
        time.sleep(0.05)

    assert len(_stored_rows(engine)) == 10

    # Silent loss: delete one row directly (no drop counter bumped).
    with Session(engine) as session:
        row = session.exec(select(M1)).first()
        session.delete(row)
        session.commit()

    # Spurious offset: bump an extra-label counter exactly once.
    m1_sink._count("sink_error", 1)

    counts = m1_sink.counters()
    landed = len(_stored_rows(engine))
    dropped = m1_sink.drop_total()
    with pytest.raises(AssertionError):
        assert 10 == landed + dropped, (
            f"rows lost without a counted event: enqueued=10 "
            f"landed={landed} dropped={dropped} counters={counts}"
        )

    # Proof it goes GREEN when the loss is removed: re-add the row.
    # (We just verify the arithmetic: with the row present again the
    # invariant would hold; here we instead check that removing the
    # spurious extra also... ) — keep the leg focused on the RED.


# ── B2 Window tests ───────────────────────────────────────────────────


async def test_window1_late_queue_arrival_is_counted(monkeypatch):
    """Window 1 (producer TOCTOU): a row left in the queue after the
    first drain is re-drained and counted under drainer_dead.

    W1 (was ``drop_total() >= 1`` — an OVER-counting re-drain stayed
    green): the expected loss is pinned EXACTLY — one leftover row ⇒
    ``drainer_dead == 1`` and ``drop_total() == 1``. NAMED REVERT
    PROOF: over-count the re-drained leftover (count
    ``len(leftover) + 1`` in ``stop()``'s Window-1 block) ⇒ this leg
    REDs at the exact ``== 1``.
    """
    m1_sink.arm(True)
    engine = _mem_engine()
    M1.__table__.create(engine)
    repo = M1Repository(engine)
    m1_sink.configure_repository(lambda: repo)

    q = m1_sink._ensure_queue()
    from daemon.services.learning_engine.m1_schema import build_row

    row = build_row(_UsageResponse(), instance_id="inst-1", site="dispatch", call_ordinal=999)
    q.put_nowait((row, 0))

    # Make the first drain miss the row; the re-drain (Window 1) catches it.
    orig = m1_sink._drain_queue
    calls = {"n": 0}

    def fake(qq):
        calls["n"] += 1
        if calls["n"] == 1:
            return []
        return orig(qq)

    monkeypatch.setattr(m1_sink, "_drain_queue", fake)

    counts = await m1_sink.stop()
    # EXACT, not ``>= 1`` (W1): one leftover row was re-drained and
    # counted under the ROW label ``drainer_dead``; an over-count would
    # inflate the loss accounting without a loss.
    assert counts.get("drainer_dead", 0) == 1, counts
    assert m1_sink.drop_total() == 1, counts


def test_window3_collect_accounts_for_batch_before_return():
    """Window 3 (pre-_inflight window): _collect_batch sets _inflight
    the moment it collects, so no batch is out-of-queue and uncounted.

    NAMED REVERT PROOF: delete the ``_inflight`` accounting at the end
    of ``_collect_batch`` (revert the fix — e.g. set ``_inflight = 0``)
    ⇒ this leg REDs at ``assert m1_sink._inflight == 1`` (the collected
    batch sat out-of-queue and uncounted).
    """
    q2 = m1_sink._ensure_queue()
    # ensure empty first
    while not q2.empty():
        q2.get_nowait()
    q2.put_nowait(({"x": 1}, 0))
    m1_sink._stop_event.clear()
    batch = m1_sink._collect_batch(q2, m1_sink._stop_event)
    assert len(batch) == 1
    assert m1_sink._inflight == 1


async def test_window2_dead_drainer_inflight_counted_unconditionally():
    """Window 2: a drainer that died holding its batch has _inflight
    counted even though the thread is not alive.

    NAMED REVERT PROOF: gate the Window-2 count on liveness again —
    revert the count block to
    ``if thread is not None and thread.is_alive():`` ⇒ this leg REDs
    (``drainer_dead`` absent: the 3 simulated in-flight rows vanish
    uncounted).
    """
    m1_sink.arm(True)
    engine = _mem_engine()
    M1.__table__.create(engine)
    repo = M1Repository(engine)
    m1_sink.configure_repository(lambda: repo)

    # Simulate a dead drainer holding 3 inflight rows.
    m1_sink._inflight = 3
    t = threading.Thread(target=lambda: None)
    t.start()
    t.join()
    m1_sink._thread = t
    m1_sink._queue = m1_sink._ensure_queue()

    counts = await m1_sink.stop()
    # EXACT: the simulated in-flight population is exactly 3; an
    # over-count would stay green under a ``>= 3`` (same class as W1).
    assert counts.get("drainer_dead", 0) == 3, counts


async def test_window4_late_arrival_counted_not_resurrected():
    """B1 / Window 4: a late arrival after ``stop()`` is counted under
    the CALL extra ``late_arrival`` — NEVER under the policy label
    ``drainer_dead``, NEVER as a row (``rows_enqueued``), and it leaves
    ``drop_total()`` UNCHANGED. The call is dropped BEFORE a row is
    built, so folding it into the ROW loss sum would let one counter
    mask a genuinely lost row (the ``10 == 9 + 1`` masking defect).

    Also pins the label partition: ``late_arrival`` is NOT in
    ``DROP_LABELS``, and the policy set is exactly the closed three.

    NAMED REVERT PROOF: restore ``_count("drainer_dead", 1)`` in
    ``record_llm_usage``'s ``_stopped`` branch ⇒ this leg REDs with
    ``drainer_dead == before + 1`` and ``drop_total() == before_drop + 1``.
    """
    m1_sink.arm(True)
    engine = _mem_engine()
    M1.__table__.create(engine)
    repo = M1Repository(engine)
    m1_sink.configure_repository(lambda: repo)

    # Let one row land (so the sink is a real, warmed sink at stop()).
    m1_sink.record_llm_usage(
        _UsageResponse(), instance_id="inst-1", site="dispatch"
    )
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline and len(_stored_rows(engine)) < 1:
        time.sleep(0.05)

    await m1_sink.stop()

    thread_before = m1_sink._thread
    before_late = m1_sink.counters().get("late_arrival", 0)
    before_dead = m1_sink.counters().get("drainer_dead", 0)
    before_enqueued = m1_sink.counters().get("rows_enqueued", 0)
    before_drop = m1_sink.drop_total()

    # Late arrival (post-stop).
    m1_sink.record_llm_usage(
        _UsageResponse(), instance_id="inst-1", site="dispatch"
    )

    after = m1_sink.counters()
    # Counted — under the CALL extra ``late_arrival``.
    assert after.get("late_arrival", 0) == before_late + 1, after
    # NOT under the policy ROW label ``drainer_dead`` (B1).
    assert after.get("drainer_dead", 0) == before_dead, after
    # NOT as a row — the branch returns before ``rows_enqueued``.
    assert after.get("rows_enqueued", 0) == before_enqueued, after
    # The ROW loss sum is UNCHANGED by the call.
    assert m1_sink.drop_total() == before_drop, (
        before_drop,
        m1_sink.drop_total(),
        after,
    )
    # No resurrection.
    assert m1_sink._thread is thread_before


def test_late_arrival_is_a_call_extra_never_a_policy_label():
    """B1: the closed POLICY set stays exactly ``{buffer_full, db_error,
    drainer_dead}``; ``late_arrival`` sits outside it, so ``drop_total()``
    — which sums ``DROP_LABELS`` ONLY — can never sum a late arrival.

    NAMED REVERT PROOF: add ``late_arrival`` to ``DROP_LABELS`` (or
    rename the branch's counter back to ``drainer_dead``) ⇒ this pin
    REDs / the window4 leg REDs on ``drop_total()``.
    """
    assert LATE_ARRIVAL_LABEL == "late_arrival"
    assert LATE_ARRIVAL_LABEL not in DROP_LABELS
    assert set(DROP_LABELS) == {"buffer_full", "db_error", "drainer_dead"}


async def test_a_silent_lost_row_beside_a_late_arrival_is_not_masked():
    """B1 BEHAVIOURAL FALSIFIER — sized ``1 = 1`` (the tester's
    pre-committed standard): ONE row is enqueued, then silently LOST
    (deleted from the store with NO drop counter bumped), and ONE
    post-stop late arrival fires. The loss invariant must still FAIL:
    ``enqueued(1) != landed(0) + drop_total()``.

    WHY THIS DISCRIMINATES BY CONSTRUCTION: a guard that only checks
    which label got folded (the B1.2 mutation shape — folding the
    EXTRAS) is blind to a fold through a POLICY label. This node
    catches the fold BEHAVIOURALLY, not by label:

    * correct impl (``late_arrival`` is a CALL extra, excluded from the
      drop term): ``1 == 0 + 0`` is FALSE ⇒ the invariant check RAISES
      ⇒ this node PASSES (the loss is visible);
    * wrong impl (the late arrival counted under ``drainer_dead`` — a
      POLICY label ``drop_total()`` sums): ``drop_total() == 1`` ⇒
      ``1 == 0 + 1`` is TRUE ⇒ the check does NOT raise ⇒ this node
      REDs at the raises-block (DID NOT RAISE).

    The label-partition assertions are deliberately placed AFTER the
    raises-block so the discrimination is the FIRST thing that fails
    under the wrong impl — this node and
    ``test_window4_late_arrival_counted_not_resurrected`` do NOT
    overlap: that one pins WHICH label the arrival lands under; this
    one pins that the invariant can still FAIL beside it.

    NAMED REVERT PROOF: restore ``_count("drainer_dead", 1)`` in
    ``record_llm_usage``'s ``_stopped`` branch ⇒ this node REDs at the
    raises-block.
    """
    engine = _mem_engine()
    M1.__table__.create(engine)
    repo = M1Repository(engine)
    m1_sink.configure_repository(lambda: repo)
    m1_sink.arm(True)

    # (1) Enqueue exactly ONE row and let it land.
    m1_sink.record_llm_usage(
        _UsageResponse(), instance_id="inst-1", site="dispatch"
    )
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline and len(_stored_rows(engine)) < 1:
        time.sleep(0.05)
    assert len(_stored_rows(engine)) == 1
    assert m1_sink.counters().get("rows_enqueued", 0) == 1

    await m1_sink.stop()

    # (2) SILENT LOSS: delete the row with no drop counter bumped (the
    # ``test_leg_lost_row_plus_spurious_extra_raises`` pattern).
    with Session(engine) as session:
        stored = session.exec(select(M1)).first()
        session.delete(stored)
        session.commit()

    # (3) Exactly ONE post-stop late arrival.
    m1_sink.record_llm_usage(
        _UsageResponse(), instance_id="inst-1", site="dispatch"
    )

    enqueued = m1_sink.counters().get("rows_enqueued", 0)
    landed = len(_stored_rows(engine))
    assert enqueued == 1, m1_sink.counters()
    assert landed == 0, landed

    # (4) THE DISCRIMINATION — the violated invariant must RAISE:
    # ``1 != 0 + drop_total()`` under the correct impl; under a
    # policy-label fold the check stops raising and this node REDs
    # HERE FIRST.
    with pytest.raises(AssertionError):
        assert enqueued == landed + m1_sink.drop_total(), (
            f"rows lost without a counted event: enqueued={enqueued} "
            f"landed={landed} dropped={m1_sink.drop_total()} "
            f"counters={m1_sink.counters()}"
        )

    # The label partition — asserted AFTER the discrimination (see the
    # docstring: under the wrong impl the node never reaches these).
    counts = m1_sink.counters()
    assert counts.get("late_arrival", 0) == 1, counts
    assert counts.get("drainer_dead", 0) == 0, counts
    assert m1_sink.drop_total() == 0, counts
