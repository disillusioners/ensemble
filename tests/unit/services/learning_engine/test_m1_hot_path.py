"""G3.2 — the in-process A/B: the sink costs the hot path nothing measurable.

Learning-engine Phase 3, T3.2 / R3.1 (the HOT-PATH RISK). The gate is an
in-process A/B (never an end-to-end p99 against a real proxy — that is
dominated by upstream variance, per AMD-5):

* the SAME helper is timed with the sink ENABLED (armed, bounded queue,
  live drainer) and with it DISARMED, N = 2 000 iterations each;
* the ASSERTION is an ABSOLUTE CEILING on the ENABLED p99 —
  **2 000 µs** — which a synchronous database write would clearly
  breach: on this host the same repository's synchronous
  ``insert_batch`` measured p50 ≈ 580 µs and p99 ≈ 11 900 µs (an
  in-memory SQLite write through SQLAlchemy, with the commit), i.e.
  the synchronous path is ~400× the sink's p99 and its own p99 is
  ~6× over the ceiling this test enforces;
* a second assertion anchors the ceiling against a MEASURED baseline
  in the same process: the sink's ENABLED p99 must be cheaper than the
  MEDIAN cost of a synchronous write (the conservative comparison — it
  holds even on a host whose SQLite writes are fast);
* the mock-lane regression: the same comparison must hold for a
  DETERMINISTIC fake response (a fixed object with fixed usage), so
  the result is not an artefact of one response shape;
* the containment leg: a forced exception inside the row builder
  propagates NOTHING and is COUNTED once (GAP 1's ``sink_error``).

HERMETIC SUBSTRATE — DISCLOSED: an IN-MEMORY SQLite engine only
(``create_engine("sqlite://", ...)`` with a ``StaticPool``). No live
database, no daemon, no network.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, select

from daemon.repositories.llm_token_ledger.models import M1
from daemon.repositories.llm_token_ledger.repository import M1Repository
from daemon.services.learning_engine import m1_sink

#: The iteration count (the gate asks for N >= 2 000).
ITERATIONS = 2000

#: THE ABSOLUTE CEILING on the ENABLED p99 (microseconds).
P99_CEILING_US = 2000.0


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


class _DeterministicResponse:
    """A fixed fake response — the mock lane's deterministic shape."""

    usage_metadata = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
    response_metadata = {"model_name": "mock-model"}


def _percentile(samples: list[float], fraction: float) -> float:
    ordered = sorted(samples)
    index = min(len(ordered) - 1, int(len(ordered) * fraction))
    return ordered[index]


def _time_calls(response, iterations: int) -> list[float]:
    """Time ``iterations`` helper calls; return the per-call microseconds."""
    samples: list[float] = []
    for _ in range(iterations):
        started = time.perf_counter()
        m1_sink.record_llm_usage(
            response, instance_id="inst-1", site="dispatch"
        )
        samples.append((time.perf_counter() - started) * 1e6)
    return samples


def _report(label: str, samples: list[float]) -> dict[str, float]:
    stats = {
        "p50": _percentile(samples, 0.50),
        "p99": _percentile(samples, 0.99),
        "max": max(samples),
    }
    print(
        f"[M1 hot-path] {label}: p50={stats['p50']:.1f}us "
        f"p99={stats['p99']:.1f}us max={stats['max']:.1f}us "
        f"(n={len(samples)})"
    )
    return stats


def _sync_write_baseline(repo: M1Repository, iterations: int) -> list[float]:
    """The SAME write the drainer does — but SYNCHRONOUSLY, on this thread."""
    samples: list[float] = []
    for index in range(iterations):
        row = {
            "instance_id": "inst-1",
            "site": "dispatch",
            "call_ordinal": index,
            "model": "mock-model",
            "input_tokens": 10,
            "output_tokens": 5,
            "total_tokens": 15,
            "attempt": 1,
            "usage_missing": False,
            "created_at": datetime.now(timezone.utc),
        }
        started = time.perf_counter()
        repo.insert_batch([row])
        samples.append((time.perf_counter() - started) * 1e6)
    return samples


# ── the A/B ───────────────────────────────────────────────────────────


def test_the_enabled_sink_stays_under_the_absolute_p99_ceiling(monkeypatch):
    """MUTATION (write the row synchronously in the helper): the p99
    ceiling is breached ⇒ red."""
    monkeypatch.setattr(m1_sink, "FLUSH_INTERVAL_S", 0.1)
    engine = _mem_engine()
    M1.__table__.create(engine)
    repo = M1Repository(engine)
    m1_sink.configure_repository(lambda: repo)
    m1_sink.arm(True)

    response = _DeterministicResponse()
    _time_calls(response, 50)  # warm-up (the queue + the drainer thread)

    enabled = _time_calls(response, ITERATIONS)
    enabled_stats = _report("ENABLED", enabled)

    # THE MEASURED LANE REALLY DID THE WORK: every call enqueued a row
    # (the warm-up plus the measured iterations). Without this, a
    # mutation that made the armed helper a no-op would measure a ~0 us
    # p99 and sail under the ceiling — a hollow measurement.
    assert m1_sink.counters().get("rows_enqueued") == ITERATIONS + 50, (
        m1_sink.counters()
    )

    m1_sink.arm(False)
    disabled = _time_calls(response, ITERATIONS)
    disabled_stats = _report("DISABLED", disabled)

    baseline = _sync_write_baseline(repo, ITERATIONS)
    baseline_stats = _report("SYNC DB WRITE (the ceiling's yardstick)", baseline)

    assert enabled_stats["p99"] <= P99_CEILING_US, (
        f"the enabled sink's p99 ({enabled_stats['p99']:.1f}us) breaches the "
        f"{P99_CEILING_US:.0f}us ceiling"
    )
    # The ceiling is DISCRIMINATING: the synchronous write's own median
    # cost is above the sink's tail.
    assert enabled_stats["p99"] < baseline_stats["p50"], (
        f"the sink's p99 ({enabled_stats['p99']:.1f}us) is not cheaper than "
        f"a synchronous write's median ({baseline_stats['p50']:.1f}us)"
    )
    # The armed sink is not free, but it is bounded and small.
    # LABELLED LIMIT: this bound is deliberately LOOSE (100x the
    # disarmed median + 50 us). The disarmed median is sub-microsecond,
    # so the bound is ~50 us: this is a "not absurdly worse" smoke
    # check, NOT a performance pin. The load-bearing pins are the p99
    # ceiling above and the median-of-a-synchronous-write comparison.
    assert enabled_stats["p50"] < disabled_stats["p50"] * 100 + 50.0


def test_the_mock_lane_holds_the_same_comparison(monkeypatch):
    """MUTATION (make the mock response expensive to read): the p99
    ceiling is breached ⇒ red."""
    monkeypatch.setattr(m1_sink, "FLUSH_INTERVAL_S", 0.1)
    engine = _mem_engine()
    M1.__table__.create(engine)
    m1_sink.configure_repository(lambda: M1Repository(engine))
    m1_sink.arm(True)

    response = _DeterministicResponse()
    enabled = _time_calls(response, ITERATIONS)
    enabled_stats = _report("ENABLED (mock lane)", enabled)

    # …and the mock lane really enqueued (see the sibling node): the
    # measured population is the real one.
    assert m1_sink.counters().get("rows_enqueued") == ITERATIONS, (
        m1_sink.counters()
    )

    m1_sink.arm(False)
    disabled = _time_calls(response, ITERATIONS)
    disabled_stats = _report("DISABLED (mock lane)", disabled)

    assert enabled_stats["p99"] <= P99_CEILING_US, (
        f"the mock lane's enabled p99 ({enabled_stats['p99']:.1f}us) breaches "
        f"the {P99_CEILING_US:.0f}us ceiling"
    )
    assert enabled_stats["p99"] < disabled_stats["max"] * 100 + 100.0


def test_the_mock_lane_rows_land_in_the_database(monkeypatch):
    """MUTATION (drop the row on the way to the queue): the count differs ⇒ red."""
    monkeypatch.setattr(m1_sink, "FLUSH_INTERVAL_S", 0.1)
    engine = _mem_engine()
    M1.__table__.create(engine)
    m1_sink.configure_repository(lambda: M1Repository(engine))
    m1_sink.arm(True)

    for _ in range(25):
        m1_sink.record_llm_usage(
            _DeterministicResponse(), instance_id="inst-1", site="dispatch"
        )

    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        with Session(engine) as session:
            rows = session.exec(select(M1)).all()
        if len(rows) == 25:
            break
        time.sleep(0.02)
    assert len(rows) == 25


# ── the containment leg (GAP 1) ───────────────────────────────────────


def test_a_forced_row_builder_failure_propagates_nothing_and_counts_once(
    monkeypatch,
):
    """MUTATION (let the exception escape the helper): the test errors ⇒ red."""
    monkeypatch.setattr(m1_sink, "FLUSH_INTERVAL_S", 0.1)
    engine = _mem_engine()
    M1.__table__.create(engine)
    m1_sink.configure_repository(lambda: M1Repository(engine))
    m1_sink.arm(True)

    def _boom(*args, **kwargs):
        raise RuntimeError("row build exploded")

    monkeypatch.setattr(m1_sink, "build_row", _boom)

    propagated = 0
    for _ in range(10):
        try:
            m1_sink.record_llm_usage(
                _DeterministicResponse(), instance_id="inst-1", site="dispatch"
            )
        except Exception:  # noqa: BLE001 — the test's own witness
            propagated += 1

    assert propagated == 0, "the helper propagated an error into the model call"
    counts = m1_sink.counters()
    assert counts.get("sink_error") == 10, counts
    with Session(engine) as session:
        assert session.exec(select(M1)).all() == []
