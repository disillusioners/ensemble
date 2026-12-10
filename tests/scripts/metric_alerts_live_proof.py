#!/usr/bin/env python3
"""Live proof harness for the host-resource metric-threshold alerts (part C).

Run with a fresh interpreter:
    /home/nea/ensemble-src/.venv/bin/python tests/scripts/metric_alerts_live_proof.py

NOT a pytest module (no test_ prefix). Exits non-zero on any assertion failure.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

# Make the project importable when run as a script.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import daemon.checkpoint_metrics as cm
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
from daemon.services.metrics_query.alerting.adapter import reset_adapter_for_tests
from daemon.services.metrics_query.wiring import w6

logging.disable(logging.WARNING)


def _passthrough(fn, *args, **kwargs):
    return fn(*args, **kwargs)


# async version for offload
async def _async_passthrough(fn, *args, **kwargs):
    return fn(*args, **kwargs)


class _LoopThread:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        asyncio.set_event_loop(self.loop)
        self.ready.set()
        self.loop.run_forever()

    def __enter__(self):
        self.thread.start()
        assert self.ready.wait(timeout=5)
        # The loop must be RUNNING before the harness submits (the
        # bridge drops a bound-but-not-running loop): poke the loop and
        # wait for the poke — call_soon_threadsafe callbacks execute
        # only once run_forever() is live.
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


def main() -> int:
    try:
        # (a) host adapter + render all 16 names
        reset_adapter_for_tests()
        w6.reset_readings_for_tests()
        w6.adapt_f25(None)
        out = cm.render_metrics()
        lines = out.splitlines()
        present = []
        for name in w6.HOST_METRIC_NAMES:
            matching = [ln for ln in lines if ln.split() and ln.split()[0] == name]
            assert matching, f"missing metric line: {name}"
            present.append(matching[0])
            print(matching[0])
        assert len(present) == 16, len(present)
        readings = w6.last_readings()
        real_ratio = readings["ensemble_disk_used_ratio"]
        assert real_ratio is not None
        avail_bytes = readings["ensemble_disk_avail_bytes"]
        rc = {"ensemble_disk_used_ratio": {"avail_gib": (avail_bytes or 0) / (2 ** 30)}}

        # (b) drive real engine
        rule = AlertRule(
            rule_id="proof-disk",
            metric="ensemble_disk_used_ratio",
            op="gt",
            threshold=0.5,
            for_s=10,
            severity="major",
            category="resource-exhaustion",
            message="volume at {value:.2%} used ({avail_gib:.1f} GiB free)",
            cooldown_s=0.0,
        )
        now = [0.0]
        engine = MetricAlertEngine(rules=(rule,), clock=lambda: now[0])

        now[0] = 0.0
        t0 = engine.evaluate({"ensemble_disk_used_ratio": real_ratio}, rc)
        now[0] = 10.0
        t10 = engine.evaluate({"ensemble_disk_used_ratio": real_ratio}, rc)
        assert engine.state_for(rule.rule_id) == "FIRING", engine.state_for(rule.rule_id)
        assert len(t10) == 1 and t10[0].kind == "firing", t10
        assert t10[0].value == real_ratio
        print("FIRING transition:", t10[0])

        # raise threshold (proof-only private poke)
        raised = dataclasses.replace(rule, threshold=0.99)
        # comment: live rule edits are NOT a production feature; this is a proof-only private poke
        engine._rules = (raised,)

        now[0] = 20.0
        t20 = engine.evaluate({"ensemble_disk_used_ratio": real_ratio}, rc)
        assert engine.state_for(rule.rule_id) == "OK", engine.state_for(rule.rule_id)
        resolved = [t for t in t20 if t.kind == "resolved"]
        assert len(resolved) == 1, t20
        assert resolved[0].duration_s == 10.0, resolved[0].duration_s
        print("RESOLVED transition:", resolved[0])

        # (c) write through real AnomalyService
        import tempfile
        from sqlalchemy import create_engine
        from sqlmodel import Session, SQLModel

        tmpdir = tempfile.mkdtemp()
        db_path = os.path.join(tmpdir, "proof.db")
        eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
        SQLModel.metadata.create_all(eng, tables=[AnomalyReport.__table__, AnomalyCluster.__table__])
        service = AnomalyService(
            eng,
            config=NestReportConfig(),
            repository=AnomalyRepository(eng),
            offload=_async_passthrough,
        )

        reset_bridge_for_tests()
        bridge = get_bridge()
        bridge.bind_service_resolver(lambda: service)

        with _LoopThread() as loop:
            bridge.bind_loop(loop)
            # submit firing (original threshold rule transition)
            bridge.submit(t10[0])
            # submit resolved (raised threshold transition)
            bridge.submit(resolved[0])
            _drain(loop, rounds=8)
            # give a moment
            time.sleep(0.2)
            _drain(loop, rounds=4)

        with Session(eng) as session:
            rows = list(session.exec(__import__("sqlmodel").select(AnomalyReport)).all())
        # REAL assertions (order-independent): exactly 2 persisted rows,
        # severities {major, minor}, BOTH resource-exhaustion.
        assert len(rows) == 2, [(r.category, r.severity) for r in rows]
        for r in rows:
            print("PERSISTED:", r.category, r.severity, r.description)
        assert {r.severity for r in rows} == {"major", "minor"}, sorted(
            r.severity for r in rows
        )
        assert {r.category for r in rows} == {"resource-exhaustion"}, sorted(
            r.category for r in rows
        )

        print("LIVE-PROOF: PASS")
        return 0
    except Exception as exc:
        print("LIVE-PROOF: FAIL:", repr(exc))
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
