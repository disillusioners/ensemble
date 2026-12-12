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


def test_import_guard_refuses_stale_derivation(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(h, "_STALE_DERIVATION_ERROR", "boom — refusing to run unfenced")
    rc = h.main(["--num-blueprints", "1", "--output", str(tmp_path / "x.json")])
    assert rc == 8
