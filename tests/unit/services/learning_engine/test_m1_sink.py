"""The M1 sink's behaviour — the dual reader, the drop counts, the drainer.

Learning-engine Phase 3, T3.2. These legs pin the sink's CONTRACT:
never raises, never blocks, never awaits; every lost row is COUNTED;
the drainer survives a failing repository and is lazily resurrected
after it dies.

HERMETIC SUBSTRATE — DISCLOSED: this module opens IN-MEMORY SQLite
connections only (``create_engine("sqlite://", ...)`` with a
``StaticPool`` so the drainer thread can share the connection). No
live database, no daemon, no network. The fake repositories are plain
Python objects — they never touch a database.
"""

from __future__ import annotations

import logging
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
    SINK_ERROR_LABEL,
    SITE_LABELS,
    UNKNOWN_SITE_LABEL,
)


# ── fixtures / helpers ────────────────────────────────────────────────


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

    def __init__(self, input_tokens=10, output_tokens=5, total_tokens=15):
        self.usage_metadata = {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": total_tokens,
        }
        self.response_metadata = {"model_name": "test-model"}


class _RawResponse:
    """A response carrying the raw SDK's ``usage`` (the skill-selector shape)."""

    def __init__(self):
        self.usage = type(
            "_Usage",
            (),
            {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
        )()
        self.model = "raw-model"


class _SentinelResponse:
    """Counts every attribute probe — the disarmed-sink witness."""

    def __init__(self):
        self.probes = 0

    def __getattr__(self, name):
        # Only called for attributes the instance does NOT carry.
        self.probes += 1
        raise AttributeError(name)


class _FakeRepository:
    """A repository whose ``insert_batch`` behaviour the test controls."""

    def __init__(self, error: Exception | None = None):
        self.error = error
        self.batches: list[list[dict]] = []
        self.rows_written = 0

    def insert_batch(self, rows):
        if self.error is not None:
            raise self.error
        self.batches.append(list(rows))
        self.rows_written += len(rows)
        return len(rows)


def _stored_rows(engine) -> list:
    # COMMIT (never rollback) on the shared StaticPool connection. The
    # drainer writes through the SAME connection this test reads through,
    # so a read that closes its session with the default rollback would
    # DISCARD the drainer's still-uncommitted INSERT. Committing makes
    # the observed row durable instead. ``expire_on_commit=False`` keeps
    # the loaded attributes usable after the session closes.
    with Session(engine, expire_on_commit=False) as session:
        rows = list(session.exec(select(M1)).all())
        session.commit()
        return rows


def _wait_for(predicate, timeout=20.0, interval=0.02) -> bool:
    """Poll ``predicate`` until it is true or ``timeout`` elapses.

    For a SUBJECT that is a snapshot (the stored rows, the counters),
    use :func:`_wait_for_rows` / :func:`_wait_for_counter` instead —
    they RETURN the snapshot they observed so the assertion is made on
    the SAME read the wait made.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


def _wait_for_rows(engine, count: int, timeout: float = 20.0, interval: float = 0.02) -> list:
    """Wait until ``count`` rows are stored; RETURN THE OBSERVED SNAPSHOT.

    THE OBSERVATION AND THE ASSERTION MUST BE THE SAME READ. The
    drainer writes through the SAME ``StaticPool`` connection this test
    reads through (one connection, one transaction state), so a read
    that lands inside the drainer's OPEN transaction observes the row
    and then ROLLS IT BACK when its own session closes — a SECOND,
    independent read then observes ZERO rows. Returning the snapshot the
    wait observed makes the observation and the assertion ONE read.
    """
    deadline = time.monotonic() + timeout
    rows: list = []
    while True:
        rows = _stored_rows(engine)
        if len(rows) == count:
            break
        if time.monotonic() >= deadline:
            break
        time.sleep(interval)
    assert len(rows) == count, (
        f"expected {count} stored row(s), saw {len(rows)} after {timeout}s"
    )
    return rows


def _wait_for_counter(
    label: str, value: int, timeout: float = 20.0, interval: float = 0.02
) -> dict:
    """Wait until ``counters()[label] == value``; RETURN THE OBSERVED SNAPSHOT.

    The same contract as :func:`_wait_for_rows` — the caller asserts on
    the snapshot the wait observed, never on a second, independent read.
    """
    deadline = time.monotonic() + timeout
    counts: dict = {}
    while True:
        counts = m1_sink.counters()
        if counts.get(label, 0) == value:
            break
        if time.monotonic() >= deadline:
            break
        time.sleep(interval)
    assert counts.get(label, 0) == value, (
        f"counter {label!r} never reached {value} in {timeout}s (counters={counts})"
    )
    return counts


# ── the dual usage reader ─────────────────────────────────────────────


def test_dual_reader_reads_usage_metadata():
    """MUTATION (read only the raw ``.usage``): the values differ ⇒ red."""
    row = m1_sink.build_row(
        _UsageResponse(11, 5, 16),
        instance_id="inst-1",
        site="dispatch",
        call_ordinal=1,
    )
    assert row["input_tokens"] == 11
    assert row["output_tokens"] == 5
    assert row["total_tokens"] == 16
    assert row["usage_missing"] is False


def test_dual_reader_reads_the_raw_sdk_usage():
    """MUTATION (read only ``usage_metadata``): the values differ ⇒ red."""
    row = m1_sink.build_row(
        _RawResponse(),
        instance_id=None,
        site="skill_selector",
        call_ordinal=1,
    )
    assert row["input_tokens"] == 7
    assert row["output_tokens"] == 3
    assert row["total_tokens"] == 10
    assert row["usage_missing"] is False


def test_dual_reader_reports_usage_missing_when_neither_is_present():
    """MUTATION (default ``usage_missing`` to False): the flag differs ⇒ red."""
    row = m1_sink.build_row(
        object(),
        instance_id="inst-1",
        site="dispatch",
        call_ordinal=1,
    )
    assert row["usage_missing"] is True
    assert row["input_tokens"] is None
    assert row["output_tokens"] is None
    assert row["total_tokens"] is None


def test_dual_reader_derives_the_total_from_the_reported_split():
    """MUTATION (drop the derivation): the total is None ⇒ red."""

    class _Partial:
        usage_metadata = {"input_tokens": 4, "output_tokens": 6}

    row = m1_sink.build_row(
        _Partial(),
        instance_id="inst-1",
        site="dispatch",
        call_ordinal=1,
    )
    assert row["total_tokens"] == 10


def test_the_model_label_is_read_from_the_response_metadata():
    """MUTATION (drop the response_metadata read): the label is None ⇒ red."""
    row = m1_sink.build_row(
        _UsageResponse(),
        instance_id="inst-1",
        site="dispatch",
        call_ordinal=1,
    )
    assert row["model"] == "test-model"


# ── the helper's guards ───────────────────────────────────────────────


def test_a_null_instance_id_is_recorded_never_skipped():
    """MUTATION (skip a NULL-instance row): the row count differs ⇒ red."""
    engine = _mem_engine()
    M1.__table__.create(engine)
    m1_sink.configure_repository(lambda: M1Repository(engine))
    m1_sink.arm(True)

    m1_sink.record_llm_usage(_UsageResponse(), instance_id=None, site="dispatch")

    # THE OBSERVED SNAPSHOT IS THE ASSERTION'S SUBJECT: the drainer
    # writes through the same StaticPool connection this test reads
    # through, so a SECOND independent read can observe zero rows.
    rows = _wait_for_rows(engine, 1)
    assert rows[0].instance_id is None
    assert rows[0].site == "dispatch"


def test_an_unknown_site_is_counted_and_dropped_and_never_raises():
    """MUTATION (accept any site label): the counter differs ⇒ red.

    MUTATION (queue the row anyway): the repository's call count differs
    ⇒ red — the counter alone cannot see a row that was built AND
    written under a label outside the closed vocabulary.
    """
    repo = _FakeRepository()
    m1_sink.configure_repository(lambda: repo)
    m1_sink.arm(True)

    m1_sink.record_llm_usage(
        _UsageResponse(), instance_id="inst-1", site="not-a-site"
    )

    counts = m1_sink.counters()
    assert counts.get(UNKNOWN_SITE_LABEL) == 1
    assert counts.get("rows_enqueued") is None
    # The row was DROPPED — the repository never saw it.
    assert repo.batches == []
    assert repo.rows_written == 0


def test_a_disarmed_sink_builds_no_row_and_queues_nothing():
    """MUTATION (move the arm check after the row build): probes > 0 ⇒ red."""
    sentinel = _SentinelResponse()
    m1_sink.configure_repository(lambda: _FakeRepository())
    m1_sink.arm(False)

    m1_sink.record_llm_usage(sentinel, instance_id="inst-1", site="dispatch")

    assert sentinel.probes == 0
    assert m1_sink.counters() == {}
    assert m1_sink._queue is None


def test_a_full_buffer_drops_the_row_and_counts_buffer_full(monkeypatch):
    """MUTATION (block on a full queue instead of dropping): the counter
    differs ⇒ red."""
    monkeypatch.setattr(m1_sink, "QUEUE_MAX_SIZE", 4)
    monkeypatch.setattr(m1_sink, "_ensure_drainer", lambda: None)
    m1_sink.configure_repository(lambda: _FakeRepository())
    m1_sink.arm(True)

    for i in range(4):
        m1_sink.record_llm_usage(
            _UsageResponse(), instance_id="inst-1", site="dispatch"
        )
    m1_sink.record_llm_usage(
        _UsageResponse(), instance_id="inst-1", site="dispatch"
    )

    counts = m1_sink.counters()
    assert counts.get("buffer_full") == 1
    assert counts.get("rows_enqueued") == 4
    assert m1_sink._queue.qsize() == 4


def test_a_forced_failure_inside_the_helper_is_contained_and_counted(monkeypatch):
    """MUTATION (let the row-build error propagate): the test errors ⇒ red."""

    def _boom(*args, **kwargs):
        raise RuntimeError("row build exploded")

    monkeypatch.setattr(m1_sink, "build_row", _boom)
    m1_sink.configure_repository(lambda: _FakeRepository())
    m1_sink.arm(True)

    m1_sink.record_llm_usage(_UsageResponse(), instance_id="inst-1", site="dispatch")

    counts = m1_sink.counters()
    assert counts.get(SINK_ERROR_LABEL) == 1
    assert counts.get("rows_enqueued") is None


# ── the drainer ───────────────────────────────────────────────────────


def test_two_hundred_calls_land_two_hundred_rows_within_the_bound():
    """MUTATION (drop a row on the way to the queue): the count differs ⇒ red."""
    engine = _mem_engine()
    M1.__table__.create(engine)
    m1_sink.configure_repository(lambda: M1Repository(engine))
    m1_sink.arm(True)

    for _ in range(200):
        m1_sink.record_llm_usage(
            _UsageResponse(), instance_id="inst-1", site="dispatch"
        )

    rows = _wait_for_rows(engine, 200, timeout=30.0)
    assert len(rows) == 200
    assert {r.call_ordinal for r in rows} == set(range(1, 201))


def test_a_failing_repository_is_re_enqueued_once_then_counted(monkeypatch):
    """MUTATION (re-enqueue forever, or count nothing): the counter and
    the drainer's survival differ ⇒ red."""
    monkeypatch.setattr(m1_sink, "FLUSH_INTERVAL_S", 0.1)
    repo = _FakeRepository(error=RuntimeError("db is down"))
    m1_sink.configure_repository(lambda: repo)
    m1_sink.arm(True)

    for _ in range(3):
        m1_sink.record_llm_usage(
            _UsageResponse(), instance_id="inst-1", site="dispatch"
        )

    counts = _wait_for_counter("db_error", 3, timeout=20.0)
    assert counts["db_error"] == 3
    assert counts.get("rows_written") is None
    # The drainer SURVIVED the failing write.
    assert m1_sink._thread is not None
    assert m1_sink._thread.is_alive()


def test_a_dead_drainer_is_counted_and_lazily_resurrected(monkeypatch):
    """MUTATION (never resurrect the drainer): the row never lands ⇒ red."""
    monkeypatch.setattr(m1_sink, "FLUSH_INTERVAL_S", 0.1)
    engine = _mem_engine()
    M1.__table__.create(engine)
    calls = {"n": 0}

    class _DyingRepository:
        """The FIRST write kills the drainer; the rest write for real."""

        def __init__(self):
            self._real = M1Repository(engine)

        def insert_batch(self, rows):
            calls["n"] += 1
            if calls["n"] == 1:
                # A BaseException escapes the drainer's ``except
                # Exception`` guard: the thread DIES holding its batch.
                raise SystemExit("drainer killed")
            return self._real.insert_batch(rows)

    m1_sink.configure_repository(lambda: _DyingRepository())
    m1_sink.arm(True)

    original_hook = threading.excepthook

    def _quiet_hook(args):
        return None

    threading.excepthook = _quiet_hook
    try:
        m1_sink.record_llm_usage(
            _UsageResponse(), instance_id="inst-1", site="dispatch"
        )
        # Wait for the drainer to die.
        assert _wait_for(
            lambda: m1_sink._thread is not None and not m1_sink._thread.is_alive(),
            timeout=20.0,
        )
        # The next enqueue resurrects it and the row lands.
        m1_sink.record_llm_usage(
            _UsageResponse(), instance_id="inst-1", site="dispatch"
        )
    finally:
        threading.excepthook = original_hook

    assert _wait_for(lambda: len(_stored_rows(engine)) >= 1, timeout=20.0)
    counts = m1_sink.counters()
    # W4 — EXACT, not ``>= 1``: the dead drainer held exactly ONE row
    # (its first collected batch), counted once at resurrection; an
    # over-count would stay green under a ``>= 1``.
    assert counts.get("drainer_dead", 0) == 1, counts
    assert m1_sink._thread is not None
    assert m1_sink._thread.is_alive()


def test_the_sink_logs_carry_no_row_payload(monkeypatch, caplog):
    """MUTATION (log the row or the exception message): the secret appears
    in the captured records ⇒ red."""
    monkeypatch.setattr(m1_sink, "FLUSH_INTERVAL_S", 0.1)
    secret = "sk-FAKE-SECRET-DO-NOT-LOG-0123456789"

    class _SecretResponse:
        content = f"the model said {secret}"
        usage_metadata = {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}
        response_metadata = {"model_name": secret}

    class _ExplodingRepository:
        def insert_batch(self, rows):
            raise RuntimeError(f"write failed while holding {secret}")

    m1_sink.configure_repository(lambda: _ExplodingRepository())
    m1_sink.arm(True)

    with caplog.at_level(logging.DEBUG, logger=m1_sink.logger.name):
        m1_sink.record_llm_usage(
            _SecretResponse(), instance_id="inst-1", site="dispatch"
        )
        assert _wait_for(
            lambda: m1_sink.counters().get("db_error", 0) >= 1, timeout=20.0
        )

    assert caplog.records, "the sink logged nothing — the assertion is hollow"
    for record in caplog.records:
        rendered = record.getMessage()
        assert secret not in rendered, rendered
        assert secret not in str(record.args), record.args


# ── arming ────────────────────────────────────────────────────────────


def test_resolve_arming_requires_the_env_and_the_engine_getter():
    """MUTATION (accept a missing getter): the assertion fails ⇒ red."""
    assert m1_sink.resolve_arming({}, lambda: True) is False
    assert m1_sink.resolve_arming({"ENSEMBLE_LEARNING_ENGINE_ENABLED": "0"}, lambda: True) is False
    assert (
        m1_sink.resolve_arming(
            {"ENSEMBLE_LEARNING_ENGINE_ENABLED": "1"}, lambda: True
        )
        is True
    )
    # A missing engine getter ⇒ DISARMED (v1 ships with zero live write paths).
    assert (
        m1_sink.resolve_arming({"ENSEMBLE_LEARNING_ENGINE_ENABLED": "1"}, None)
        is False
    )


def test_resolve_arming_fails_closed_on_a_raising_getter():
    """MUTATION (let the getter's exception escape): the test errors ⇒ red."""

    def _boom():
        raise RuntimeError("engine state unreadable")

    assert (
        m1_sink.resolve_arming(
            {"ENSEMBLE_LEARNING_ENGINE_ENABLED": "1"}, _boom
        )
        is False
    )


def test_the_site_vocabulary_is_the_pinned_eleven():
    """MUTATION (drop a label): the length differs ⇒ red.

    MUTATION (rename a MIDDLE label): the SET differs ⇒ red — the
    first/last pins alone would not see it (the plan's §3.1 table is
    the source of truth, so the whole vocabulary is pinned here).
    """
    assert len(SITE_LABELS) == 11
    assert SITE_LABELS[0] == "dispatch"
    assert SITE_LABELS[-1] == "skill_selector"
    assert set(SITE_LABELS) == {
        "dispatch",
        "dispatch_heal_retry",
        "post_compaction",
        "post_compaction_heal_retry",
        "pre_terminal_repair",
        "summarizer_loop_repair",
        "watchover_check",
        "watchover_snapshot",
        "summarizer_compaction",
        "summarizer_symptom",
        "skill_selector",
    }
    # …and no duplicate (a duplicated label would pass the set pin).
    assert len(set(SITE_LABELS)) == 11
