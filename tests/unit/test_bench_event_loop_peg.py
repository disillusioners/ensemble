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
            "--probe-interval",
            "0.001",
            "--output",
            str(out),
        ]
    )
    assert rc == 0, f"harness exited {rc}"
    assert out.exists(), "receipt not written"
    data = json.loads(out.read_text(encoding="utf-8"))
    assert "metrics" in data
    m = data["metrics"]
    assert "per_message_cpu_s" in m
    assert "event_loop_lag_p50_s" in m
    assert "event_loop_lag_p99_s" in m
    assert "process_cpu_percent_of_one_core" in m
    assert data["shape"]["blueprints"] == 2
    assert data["shape"]["messages"] == 5
    # At least one lag sample should have been collected.
    assert data["probe"]["samples"] >= 1


def test_import_guard_refuses_stale_derivation(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(h, "_STALE_DERIVATION_ERROR", "boom — refusing to run unfenced")
    rc = h.main(["--num-blueprints", "1", "--output", str(tmp_path / "x.json")])
    assert rc == 8
