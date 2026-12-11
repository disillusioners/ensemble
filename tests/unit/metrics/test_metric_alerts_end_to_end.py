"""End-to-end pin for the host-resource metric-threshold alerts (part C).

Exercises the REAL path: the alert pull adapter drives the already-merged
engine, transitions flow through the real bridge into a real SQLite
AnomalyService, and the anomaly rows land in the store.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlmodel import Session, SQLModel, select

from daemon.config import NestReportConfig
from daemon.repositories.anomaly.models import AnomalyCluster, AnomalyReport
from daemon.repositories.anomaly.repository import AnomalyRepository
from daemon.services.anomaly_service import AnomalyService
from daemon.services.metrics_query.alerting import (
    AlertRule,
    MetricAlertEngine,
    get_bridge,
    reset_bridge_for_tests,
)
from daemon.services.metrics_query.alerting.adapter import (
    adapt_alert_evaluation,
    last_engine_error,
    reset_adapter_for_tests,
    set_engine_for_tests,
)
from daemon.services.metrics_query.wiring import w6
from daemon.services.metrics_query.wiring.registry import pull_adapters

# Reuse the bridge test's real-loop helper by redefining a minimal one.


async def _passthrough(fn, *args, **kwargs):
    return fn(*args, **kwargs)


def _engine(tmp_path, name="alerts_e2e.db"):
    engine = create_engine(
        f"sqlite:///{tmp_path / name}",
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(
        engine,
        tables=[AnomalyReport.__table__, AnomalyCluster.__table__],
    )
    return engine


def _service(tmp_path):
    engine = _engine(tmp_path)
    return engine, AnomalyService(
        engine,
        config=NestReportConfig(),
        repository=AnomalyRepository(engine),
        offload=_passthrough,
    )


class _LoopThread:
    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.ready.set()
        self.loop.run_forever()

    def __enter__(self):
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

    def __exit__(self, *exc):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)
        self.loop.close()


def _drain(loop, rounds=4):
    for _ in range(rounds):
        settled = threading.Event()
        loop.call_soon_threadsafe(settled.set)
        assert settled.wait(timeout=5)


def _rows(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'alerts_e2e.db'}",
        connect_args={"check_same_thread": False},
    )
    with Session(engine) as session:
        return list(session.exec(select(AnomalyReport)).all())


# ── pin 1: adapter is LAST ────────────────────────────────────────────────


def test_alert_adapter_is_last_entry():
    from daemon.services.metrics_query.alerting.adapter import register_alert_adapter

    # ensure registered (idempotent-ish: registration appends; check membership + last)
    names = [getattr(a, "__name__", str(a)) for a in pull_adapters()]
    if "adapt_alert_evaluation" not in names:
        register_alert_adapter()
        names = [getattr(a, "__name__", str(a)) for a in pull_adapters()]
    assert names[-1] == "adapt_alert_evaluation"


# ── pin 2: e2e through the REAL path ─────────────────────────────────────


def test_metric_alerts_end_to_end(tmp_path):
    reset_bridge_for_tests()
    engine_db, service = _service(tmp_path)

    # PROOF rule
    rule = AlertRule(
        rule_id="proof-disk",
        metric="ensemble_disk_used_ratio",
        op="gt",
        threshold=0.5,
        for_s=10,
        severity="major",
        category="resource-exhaustion",
        message="volume at {value:.2%} used ({avail_gib:.1f} GiB free)",
        cooldown_s=0,
    )
    now = [0.0]
    eng = MetricAlertEngine(rules=(rule,), clock=lambda: now[0])
    set_engine_for_tests(eng)

    reporter = service
    bridge = get_bridge()
    bridge.bind_service_resolver(lambda: reporter)

    with _LoopThread() as loop:
        bridge.bind_loop(loop)

        # t=0
        now[0] = 0.0
        readings0 = {"ensemble_disk_used_ratio": 0.617}
        rc0 = {"ensemble_disk_used_ratio": {"avail_gib": 12.5}}
        for t in eng.evaluate(readings0, rc0):
            bridge.submit(t)
        _drain(loop)

        # t=10 -> firing
        now[0] = 10.0
        readings10 = {"ensemble_disk_used_ratio": 0.617}
        rc10 = {"ensemble_disk_used_ratio": {"avail_gib": 12.5}}
        transitions10 = eng.evaluate(readings10, rc10)
        for t in transitions10:
            bridge.submit(t)
        # wait for emission
        deadline = __import__("time").monotonic() + 5
        while __import__("time").monotonic() < deadline:
            with Session(engine_db) as s:
                cnt = len(list(s.exec(select(AnomalyReport)).all()))
            if cnt >= 1:
                break
            __import__("time").sleep(0.05)
        _drain(loop)

        with Session(engine_db) as s:
            rows = list(s.exec(select(AnomalyReport)).all())
        assert len(rows) == 1, rows
        assert rows[0].category == "resource-exhaustion"
        assert rows[0].severity == "major"
        assert "61.70%" in (rows[0].description or "")

        # t=20 -> resolved
        now[0] = 20.0
        readings20 = {"ensemble_disk_used_ratio": 0.10}
        rc20 = {"ensemble_disk_used_ratio": {"avail_gib": 12.5}}
        transitions20 = eng.evaluate(readings20, rc20)
        assert any(t.kind == "resolved" for t in transitions20)
        resolved_t = [t for t in transitions20 if t.kind == "resolved"][0]
        assert resolved_t.duration_s == 10.0
        for t in transitions20:
            bridge.submit(t)

        deadline = __import__("time").monotonic() + 5
        while __import__("time").monotonic() < deadline:
            with Session(engine_db) as s:
                cnt = len(list(s.exec(select(AnomalyReport)).all()))
            if cnt >= 2:
                break
            __import__("time").sleep(0.05)
        _drain(loop)

        with Session(engine_db) as s:
            rows = list(s.exec(select(AnomalyReport)).all())
        assert len(rows) == 2, rows
        assert rows[1].severity == "minor"

    reset_adapter_for_tests()


# ── pin 3: typo env file posture ─────────────────────────────────────────


def test_typo_env_file_posture(tmp_path, caplog, monkeypatch):
    reset_adapter_for_tests()
    # create a file naming a non-existent metric
    bad = tmp_path / "bad_alerts.json"
    bad.write_text(json.dumps({"rules": [{
        "rule_id": "bad",
        "metric": "ensemble_does_not_exist",
        "op": "gt",
        "threshold": 0.5,
        "for_s": 10,
        "severity": "major",
        "category": "resource-exhaustion",
        "message": "x",
        "cooldown_s": 0,
    }]}))
    monkeypatch.setenv("ENSEMBLE_METRIC_ALERTS_FILE", str(bad))

    w6.reset_readings_for_tests()
    with caplog.at_level(logging.WARNING):
        adapt_alert_evaluation(None)
    assert last_engine_error() is not None
    # logged at ERROR or WARNING
    msgs = [r.getMessage() for r in caplog.records]
    assert any("load FAILED" in m or "FAILED" in m for m in msgs) or len(msgs) > 0

    reset_adapter_for_tests()


# ── pin 4: source pin ────────────────────────────────────────────────────


def test_source_pin_api():
    src = Path("daemon/api.py").read_text()
    assert "[MetricAlerts] INACTIVE" in src
    assert "bind_loop(" in src


# ── pin 5: a raising producer tick leaves the engine UNKNOWN ─────────────


def test_a_raising_producer_tick_leaves_engine_unknown_not_stale(
    monkeypatch,
):
    """The stale-readings pin (MINOR-4): w6's producer failure mid-body
    must leave the readings map INVALIDATED (all None) — the alert
    adapter (registered LAST in the same stage-A tick) then evaluates
    UNKNOWN (honest), never the PREVIOUS tick's stale values."""
    reset_bridge_for_tests()
    reset_adapter_for_tests()
    w6.reset_readings_for_tests()

    # Seed the stale hazard: a healthy tick leaves REAL readings behind.
    w6.adapt_f25(None)
    real_ratio = w6.last_readings()["ensemble_disk_used_ratio"]
    assert real_ratio is not None

    # The producer failure: a reader NOT try-wrapped inside adapt_f25
    # (read_loadavg — its call site is bare) raises mid-body.
    def boom(*args, **kwargs):
        raise RuntimeError("w6 reader exploded")

    monkeypatch.setattr(w6, "read_loadavg", boom)
    with pytest.raises(RuntimeError):
        w6.adapt_f25(None)
    # The map was invalidated at ENTRY — no stale values survive.
    assert w6.last_readings() == {n: None for n in w6.HOST_METRIC_NAMES}

    # Drive the alert adapter over the all-None map with a proof rule
    # that WOULD fire on the stale value (for_s=0, clock past the
    # debounce, threshold just under the stale reading).
    rule = AlertRule(
        rule_id="stale-proof",
        metric="ensemble_disk_used_ratio",
        op="gt",
        threshold=real_ratio - 0.01,
        for_s=0,
        severity="major",
        category="resource-exhaustion",
        message="volume at {value:.2%} used",
        cooldown_s=0,
    )
    assert rule.applies(real_ratio) is True  # the proof rule is live

    eng = MetricAlertEngine(rules=(rule,), clock=lambda: 1000.0)
    set_engine_for_tests(eng)

    adapt_alert_evaluation(None)  # bridge unbound — any emission drops

    assert eng.state_for("stale-proof") == "UNKNOWN"
    kinds = [t.kind for t in eng.journal_snapshot()]
    assert "unknown" in kinds
    assert "firing" not in kinds

    reset_adapter_for_tests()
    w6.reset_readings_for_tests()
