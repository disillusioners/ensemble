"""Smoke test: the event-loop-peg harness runs on a tiny corpus and emits a receipt."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = REPO_ROOT / "tests" / "benchmarks"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.benchmarks import bench_event_loop_peg as h  # noqa: E402


def test_harness_runs_on_tiny_corpus_and_emits_receipt(tmp_path: Path) -> None:
    out = tmp_path / "receipt.json"
    rc = h.main(
        [
            "--num-blueprints",
            "2",
            "--triggers-per-bp",
            "2",
            "--embedding-dim",
            "8",
            "--num-messages",
            "5",
            "--concurrency",
            "2",
            "--messages-per-task",
            "3",
            "--probe-interval",
            "0.001",
            "--output",
            str(out),
        ]
    )
    assert rc == 0, f"harness exited {rc}"
    assert out.exists(), "receipt not written"
    data = json.loads(out.read_text(encoding="utf-8"))
    assert "unloaded" in data and "loaded" in data
    for leg in ("unloaded", "loaded"):
        m = data[leg]["metrics"]
        assert "per_message_cpu_s" in m
        assert "event_loop_lag_p50_s" in m
        assert "event_loop_lag_p99_s" in m
        assert "process_cpu_percent_of_one_core" in m
        assert data[leg]["probe"]["samples"] >= 1
        # Per-leg host block: before + after samples.
        assert "host" in data[leg]
        for sample in ("before", "after"):
            assert sample in data[leg]["host"], f"missing {sample} host sample in {leg}"
            hb = data[leg]["host"][sample]
            assert "nproc" in hb
            assert "loadavg" in hb
            assert set(hb["loadavg"].keys()) == {"1m", "5m", "15m"}
    # The loaded leg states its parameters so BEFORE/AFTER are comparable.
    loaded_shape = data["loaded"]["shape"]
    assert loaded_shape["concurrency"] == 2
    assert loaded_shape["messages_per_task"] == 3
    assert loaded_shape["messages_total"] == 6
    assert loaded_shape["leg"] == "loaded"
    # Time-to-first-turn block: definition, marks, sample count.
    ttft = data["loaded"]["ttft"]
    assert ttft["samples_taken"] >= 1
    assert ttft["samples_requested"] == data["shape"]["ttft_samples"]
    assert "p50_s" in ttft and "p99_s" in ttft and "max_s" in ttft and "mean_s" in ttft
    assert "ready" in ttft["definition"] and "first slice" in ttft["definition"]
    # Host block: nproc + loadavg for cross-load comparability.
    assert "host" in data and "nproc" in data["host"] and "loadavg" in data["host"]


def test_loadavg_tolerance_refuses_when_drift_exceeds(tmp_path: Path, monkeypatch) -> None:
    vals = iter(
        [
            {"nproc": 1, "loadavg": {"1m": 1.0, "5m": 1.0, "15m": 1.0}},
            {"nproc": 1, "loadavg": {"1m": 10.0, "5m": 10.0, "15m": 10.0}},
            {"nproc": 1, "loadavg": {"1m": 1.0, "5m": 1.0, "15m": 1.0}},
            {"nproc": 1, "loadavg": {"1m": 10.0, "5m": 10.0, "15m": 10.0}},
            {"nproc": 1, "loadavg": {"1m": 1.0, "5m": 1.0, "15m": 1.0}},
        ]
    )
    monkeypatch.setattr(h, "_host_block", lambda: next(vals))
    out = tmp_path / "receipt.json"
    rc = h.main(
        [
            "--num-blueprints",
            "2",
            "--triggers-per-bp",
            "2",
            "--embedding-dim",
            "8",
            "--num-messages",
            "5",
            "--concurrency",
            "2",
            "--messages-per-task",
            "3",
            "--probe-interval",
            "0.001",
            "--loadavg-tolerance",
            "0.5",
            "--output",
            str(out),
        ]
    )
    assert rc != 0, "tolerance refusal did not fire"
    assert not out.exists(), "receipt written despite tolerance refusal"


def test_import_guard_refuses_stale_derivation(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(h, "_STALE_DERIVATION_ERROR", "boom — refusing to run unfenced")
    rc = h.main(["--num-blueprints", "1", "--output", str(tmp_path / "x.json")])
    assert rc == 8
