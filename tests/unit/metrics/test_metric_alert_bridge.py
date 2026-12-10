"""The metric-alert BRIDGE pack (host-resource commission, module M2).

The pins are the HANDOFF pins:

* ``submit`` NEVER blocks, NEVER raises — unbound, loop-gone and
  resolver-empty all degrade to a logged drop;
* the loop-gone warning logs ONCE (a flag, not per call);
* the handoff reaches the REAL anomaly path — ``emit_lane_anomaly``
  (the daemon-side announce; the commission's
  ``report_anomaly_from_daemon`` name does not exist on latest) — with
  ``agent_id="host-metric-alerts"``, ``instance_id="daemon:host-metric-alerts"``,
  the rule's category, the transition's (clamped) description and a
  suspected_cause naming metric / op / threshold;
* RESOLVED is forced severity ``minor``;
* the description is clamped STRICTLY under the accept path's 1000-char
  cap;
* dedupe by ``(rule_id, kind, at)`` holds — the same transition is
  never double-announced;
* an emission exception is swallowed (the lane must not break).

Standalone: a real event loop runs in a background thread (the actual
thread→asyncio handoff is exercised — no daemon, no PG).
"""

from __future__ import annotations

import asyncio
import logging
import threading

import pytest

from daemon.services.metrics_query.alerting import (
    QUEUE_MAXLEN,
    AlertEmissionBridge,
    AlertRule,
    AlertTransition,
    get_bridge,
    reset_bridge_for_tests,
)
from daemon.services.metrics_query.alerting.bridge import (
    _DESCRIPTION_MAX_CHARS,
)


def _rule(**overrides) -> AlertRule:
    base = dict(
        rule_id="r",
        metric="ensemble_disk_used_ratio",
        op="gt",
        threshold=0.9,
        for_s=300.0,
        severity="critical",
        category="resource-exhaustion",
        message="volume at {value:.2%}",
        cooldown_s=3600.0,
        enabled=True,
    )
    base.update(overrides)
    return AlertRule(**base)


def _transition(kind="firing", value=0.97, description=None, at=100.0):
    rule = _rule()
    return AlertTransition(
        rule=rule,
        kind=kind,
        value=value,
        at=at,
        duration_s=40.0 if kind == "resolved" else None,
        description=description
        if description is not None
        else "volume at 97.00% used",
    )


class RecordingReporter:
    """A double for the anomaly accept path — records every call."""

    def __init__(self, *, fail: bool = False) -> None:
        self.calls: list[dict] = []
        self.fail = fail
        self.arrived = threading.Event()

    async def accept_report(self, **kwargs) -> None:
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("boom — the accept path exploded")
        self.arrived.set()


def _wait_until(predicate, timeout: float = 5.0) -> bool:
    """Poll a predicate on the TEST thread until it holds (the loop
    thread owns the state it checks)."""
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def _drain(loop, rounds: int = 4) -> None:
    """Settle the loop: every callback queued BEFORE each sentinel has
    run when the sentinel fires (FIFO), so scheduled tasks complete
    before the loop is stopped — no destroyed/pending task noise."""
    for _ in range(rounds):
        settled = threading.Event()
        loop.call_soon_threadsafe(settled.set)
        assert settled.wait(timeout=5)


class _LoopThread:
    """A REAL event loop in a background thread (the bridge's world)."""

    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.ready = threading.Event()
        self.thread = threading.Thread(
            target=self._run, name="alert-bridge-test-loop", daemon=True
        )

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.ready.set()
        self.loop.run_forever()

    def __enter__(self) -> asyncio.AbstractEventLoop:
        self.thread.start()
        assert self.ready.wait(timeout=5)
        # The loop must be RUNNING before the test submits (the bridge
        # drops a bound-but-not-running loop): poke the loop and wait
        # for the poke — call_soon_threadsafe callbacks execute only
        # once run_forever() is live.
        started = threading.Event()
        self.loop.call_soon_threadsafe(started.set)
        assert started.wait(timeout=5)
        return self.loop

    def __exit__(self, *exc) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)
        self.loop.close()


@pytest.fixture(autouse=True)
def _fresh_singleton():
    """Every test gets a FRESH module singleton (and leaves it reset)."""
    reset_bridge_for_tests()
    yield
    reset_bridge_for_tests()


class TestSubmitNeverRaises:
    def test_an_unbound_bridge_drops_and_reports_false(self) -> None:
        """No loop bound: the submission is dropped (False) — and the
        call neither blocks nor raises."""
        bridge = AlertEmissionBridge()
        assert bridge.submit(_transition()) is False

    def test_submit_never_raises_with_a_hostile_resolver(self) -> None:
        """A resolver that RAISES is a drop, never a crash."""
        bridge = AlertEmissionBridge()

        def hostile():
            raise RuntimeError("resolver exploded")

        bridge.bind_service_resolver(hostile)
        with _LoopThread() as loop:
            bridge.bind_loop(loop)
            assert bridge.submit(_transition()) is True
            _drain(loop)

    def test_a_closed_loop_is_dropped(self) -> None:
        """A CLOSED loop is as good as no loop."""
        bridge = AlertEmissionBridge()
        loop = asyncio.new_event_loop()
        loop.close()
        bridge.bind_loop(loop)
        assert bridge.submit(_transition()) is False

    def test_none_binding_unbinds(self) -> None:
        """``bind_loop(None)`` unbinds — the drop path resumes."""
        bridge = AlertEmissionBridge()
        bridge.bind_loop(None)
        assert bridge.submit(_transition()) is False


class TestLoopGoneLogsOnce:
    def test_the_loop_gone_warning_logs_exactly_once(self, caplog) -> None:
        """Two submissions, ONE warning — a wedged sampler must not
        spam the log through a missing loop."""
        bridge = AlertEmissionBridge()
        with caplog.at_level(
            logging.WARNING,
            logger="daemon.services.metrics_query.alerting.bridge",
        ):
            bridge.submit(_transition(at=1.0))
            bridge.submit(_transition(at=2.0))
        warnings = [
            r for r in caplog.records if "bind_loop" in r.getMessage()
        ]
        assert len(warnings) == 1


class TestShutdownWindowDrop:
    def test_a_bound_but_not_running_loop_is_dropped(self, caplog) -> None:
        """The shutdown-window pin: a loop that is BOUND but NOT
        RUNNING is gone for handoff purposes — the queued coroutine
        would otherwise sit un-awaited until loop close (RuntimeWarning).
        submit returns False, nothing is queued, the drop is logged
        ONCE through the existing log-once path, and NO RuntimeWarning
        is raised."""
        import warnings

        bridge = AlertEmissionBridge()
        loop = asyncio.new_event_loop()  # created, never started
        try:
            bridge.bind_loop(loop)
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                with caplog.at_level(
                    logging.WARNING,
                    logger="daemon.services.metrics_query.alerting.bridge",
                ):
                    assert bridge.submit(_transition()) is False
            assert bridge.queued_count() == 0
            assert not any(
                issubclass(w.category, RuntimeWarning) for w in caught
            ), [str(w.message) for w in caught]
            drop_warnings = [
                r for r in caplog.records if "bind_loop" in r.getMessage()
            ]
            assert len(drop_warnings) == 1
        finally:
            loop.close()


class TestRealHandoff:
    def test_the_emission_reaches_the_real_path(self) -> None:
        """The acceptance pin: the REAL handoff — the loop-bound
        coroutine announces through ``emit_lane_anomaly`` with the
        commissioned agent/instance ids, the rule's category/severity,
        the rendered description and a metric/op/threshold cause."""
        reporter = RecordingReporter()
        bridge = AlertEmissionBridge()
        bridge.bind_service_resolver(lambda: reporter)
        with _LoopThread() as loop:
            bridge.bind_loop(loop)
            assert bridge.submit(_transition()) is True
            assert reporter.arrived.wait(timeout=5), (
                "the emission must arrive through the REAL "
                "emit_lane_anomaly path"
            )
            _drain(loop)
        call = reporter.calls[0]
        assert call["agent_id"] == "host-metric-alerts"
        assert call["instance_id"] == "daemon:host-metric-alerts"
        assert call["category"] == "resource-exhaustion"
        assert call["severity"] == "critical"
        assert call["description"] == "volume at 97.00% used"
        cause = call["suspected_cause"]
        assert "ensemble_disk_used_ratio" in cause
        assert "gt" in cause
        assert "0.9" in cause

    def test_resolved_is_forced_minor(self) -> None:
        """The acceptance pin: the RESOLVED emission is forced severity
        ``minor`` — an all-clear never pages as critical."""
        reporter = RecordingReporter()
        bridge = AlertEmissionBridge()
        bridge.bind_service_resolver(lambda: reporter)
        with _LoopThread() as loop:
            bridge.bind_loop(loop)
            bridge.submit(_transition(kind="resolved"))
            assert reporter.arrived.wait(timeout=5)
            _drain(loop)
        assert reporter.calls[0]["severity"] == "minor"

    def test_the_resolver_may_return_the_service_itself(self) -> None:
        """A resolver handing back an object that already exposes
        ``accept_report`` is used as the EXPLICIT reporter (no holder
        walk needed)."""
        reporter = RecordingReporter()
        bridge = AlertEmissionBridge()
        bridge.bind_service_resolver(lambda: reporter)
        with _LoopThread() as loop:
            bridge.bind_loop(loop)
            bridge.submit(_transition())
            assert reporter.arrived.wait(timeout=5)
            _drain(loop)
        assert len(reporter.calls) == 1


class TestDedupe:
    def test_the_same_transition_is_never_double_announced(self) -> None:
        """The acceptance pin: dedupe by (rule_id, kind, at) — the
        second submit of the SAME transition is dropped."""
        reporter = RecordingReporter()
        bridge = AlertEmissionBridge()
        bridge.bind_service_resolver(lambda: reporter)
        transition = _transition(at=100.0)
        with _LoopThread() as loop:
            bridge.bind_loop(loop)
            assert bridge.submit(transition) is True
            assert bridge.submit(transition) is False
            assert reporter.arrived.wait(timeout=5)
            _drain(loop)
        assert len(reporter.calls) == 1

    def test_distinct_transitions_are_not_deduped(self) -> None:
        """A different ``at`` (a different transition) passes the
        dedupe — only the IDENTICAL triple is suppressed."""
        reporter = RecordingReporter()
        bridge = AlertEmissionBridge()
        bridge.bind_service_resolver(lambda: reporter)
        with _LoopThread() as loop:
            bridge.bind_loop(loop)
            assert bridge.submit(_transition(at=1.0)) is True
            assert bridge.submit(_transition(at=2.0)) is True
            assert _wait_until(lambda: len(reporter.calls) == 2), (
                "both distinct transitions must be announced"
            )
            _drain(loop)
        assert len(reporter.calls) == 2


class TestFailurePosture:
    def test_a_raising_reporter_is_swallowed(self) -> None:
        """The acceptance pin: an emission exception is swallowed —
        the future completes, the lane does not break, nothing
        propagates to the submitter."""
        reporter = RecordingReporter(fail=True)
        bridge = AlertEmissionBridge()
        bridge.bind_service_resolver(lambda: reporter)
        with _LoopThread() as loop:
            bridge.bind_loop(loop)
            assert bridge.submit(_transition()) is True
            # The emission ran and raised INSIDE emit_lane_anomaly's
            # own guard; give the loop a beat to settle.
            _drain(loop)
        assert len(reporter.calls) == 1  # it was attempted
        # No exception escaped to the test thread (we got here).

    def test_a_resolver_returning_none_logs_once_and_drops(
        self, caplog
    ) -> None:
        """A not-yet-wired resolver (boot order) drops with ONE
        warning.  The warning is logged ON THE LOOP THREAD, so the
        loop is settled before the caplog context exits."""
        reporter = RecordingReporter()
        bridge = AlertEmissionBridge()
        bridge.bind_service_resolver(lambda: None)
        with _LoopThread() as loop:
            bridge.bind_loop(loop)
            with caplog.at_level(
                logging.WARNING,
                logger="daemon.services.metrics_query.alerting.bridge",
            ):
                assert bridge.submit(_transition(at=1.0)) is True
                assert bridge.submit(_transition(at=2.0)) is True
                _drain(loop)
        warnings = [r for r in caplog.records if "resolver" in r.getMessage()]
        assert len(warnings) == 1
        assert reporter.calls == []  # nothing reached the path

    def test_the_queue_is_bounded(self) -> None:
        """The in-RAM queue (the dedupe memory) is bounded —
        drop-oldest at 64."""
        bridge = AlertEmissionBridge()
        reporter = RecordingReporter()
        bridge.bind_service_resolver(lambda: reporter)
        with _LoopThread() as loop:
            bridge.bind_loop(loop)
            for i in range(QUEUE_MAXLEN + 10):
                bridge.submit(_transition(at=float(i)))
            _drain(loop)
        assert bridge.queued_count() == QUEUE_MAXLEN == 64


class TestDescriptionClamp:
    def test_the_description_is_clamped_under_1000(self) -> None:
        """The acceptance pin: the payload is STRICTLY under the accept
        path's 1000-char cap — the bridge clamps to 999."""
        assert _DESCRIPTION_MAX_CHARS == 999
        long_text = "x" * 2000
        reporter = RecordingReporter()
        bridge = AlertEmissionBridge()
        bridge.bind_service_resolver(lambda: reporter)
        with _LoopThread() as loop:
            bridge.bind_loop(loop)
            bridge.submit(_transition(description=long_text))
            assert reporter.arrived.wait(timeout=5)
            _drain(loop)
        description = reporter.calls[0]["description"]
        assert len(description) == _DESCRIPTION_MAX_CHARS
        assert len(description) < 1000


class TestSingleton:
    def test_get_bridge_is_a_module_singleton(self) -> None:
        assert get_bridge() is get_bridge()
        assert isinstance(get_bridge(), AlertEmissionBridge)

    def test_reset_for_tests_mints_a_fresh_singleton(self) -> None:
        first = get_bridge()
        reset_bridge_for_tests()
        assert get_bridge() is not first
