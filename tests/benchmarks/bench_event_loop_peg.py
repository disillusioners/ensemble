"""Benchmark harness for the daemon's event-loop peg.

Measures, on the LIVE TREE'S SHAPE (a representative message load, not a
microbenchmark):

  (a) per-message CPU cost      -- process_time delta per message (seconds)
  (b) event-loop lag p50 / p99  -- seconds, from a probe task in the same loop
  (c) process CPU % of one core -- (utime+stime delta) / wall * 100

The harness exercises the REAL production seams:

  * daemon.services.blueprint_matcher.BlueprintMatcher  (area-match CPU work)
  * daemon.loader.estimate_messages_tokens              (pre-call estimate)

It does NOT reimplement them and does NOT import any not-yet-existing
step-1 module, so one harness serves both the BEFORE (unfixed tree) and
the AFTER (merged tree) measurement.

Usage (from the repo root, with the project venv)::

    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" \
      /home/nea/ensemble-src/.venv/bin/python tests/benchmarks/bench_event_loop_peg.py \
      --num-blueprints 44 --triggers-per-bp 10 --embedding-dim 1536 \
      --num-messages 200 --output /tmp/scratchpad/receipt.json

The harness writes NOTHING unless --output is given. All scratch lives
outside the repo.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import resource
import sys
import time
from pathlib import Path
from typing import Any

# Shared helpers live in _harness_common. Insert THIS file's directory first:
# a unit test may load this harness by path via importlib.
_HARNESS_DIR = Path(__file__).resolve().parent
if str(_HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(_HARNESS_DIR))
from _harness_common import (  # noqa: E402
    StalePrefixDerivationError,
    derive_stale_tree_prefixes,
    resolve_tree_root,
)
from _peg_corpus import build_blueprint_corpus, build_messages  # noqa: E402

# Resolve the repo root from THIS file so the harness works regardless of CWD.
_REPO_ROOT = resolve_tree_root(__file__, levels=2)
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# House fence: never write bytecode.
sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

_STALE_DERIVATION_ERROR: str | None = None
try:
    STALE_TREE_PREFIXES: tuple[str, ...] = derive_stale_tree_prefixes(_REPO_ROOT)
except StalePrefixDerivationError as exc:
    STALE_TREE_PREFIXES = ()
    _STALE_DERIVATION_ERROR = str(exc)


def _import_guard(expected_prefix: Path, stale_prefixes: tuple[str, ...]) -> str:
    """Fail loudly if ``daemon`` resolves outside the harness tree."""
    import daemon  # noqa: E402

    resolved = os.path.realpath(daemon.__file__)
    resolved_path = Path(resolved)
    prefix_path = Path(expected_prefix).resolve()
    for stale in stale_prefixes:
        stale_path = Path(stale).resolve()
        if resolved_path.is_relative_to(stale_path):
            raise RuntimeError(
                f"daemon resolved to the STALE tree {resolved!r} "
                f"(stale prefix {stale_path!r}) — refusing to measure the stale main checkout."
            )
    if not resolved_path.is_relative_to(prefix_path):
        raise RuntimeError(
            f"daemon resolved to {resolved!r}, which is NOT under the harness tree "
            f"{prefix_path!r} — refusing to measure a different tree."
        )
    return resolved


# Lazy imports of the real seams happen after the guard.


class _FakeRepo:
    """Duck-typed BlueprintRepository surface (sync)."""

    def __init__(self, core: Any, candidates: list) -> None:
        self._core = core
        self._candidates = candidates

    def get_core(self, project_id: str) -> Any:
        return self._core

    def search_candidates(self, project_id: str) -> list:
        return self._candidates


class _FakeEmbeddingService:
    """Duck-typed SkillEmbeddingService surface.

    ``embed_text`` returns a precomputed vector (no network); cosine
    similarity delegates to the REAL ``SkillEmbeddingService.cosine_similarity``
    so the CPU cost of the vector stage is genuine.
    """

    def __init__(self, query_vec: list[float]) -> None:
        self._query_vec = query_vec

    async def embed_text(self, text: str) -> list[float]:
        return self._query_vec

    @staticmethod
    def cosine_similarity(a: list[float], b: list[float]) -> float:
        from daemon.services.skill_embedding_service import SkillEmbeddingService

        return SkillEmbeddingService.cosine_similarity(a, b)


async def run_benchmark(
    num_blueprints: int,
    triggers_per_bp: int,
    embedding_dim: int,
    num_messages: int,
    probe_interval: float,
    seed: int,
    query: str,
) -> dict[str, Any]:
    """Run one full benchmark pass and return the receipt payload (no I/O)."""
    from daemon.config import BlueprintConfig
    from daemon.loader import estimate_messages_tokens
    from daemon.services.blueprint_matcher import BlueprintMatcher

    core, candidates, query_vec = build_blueprint_corpus(
        num_blueprints=num_blueprints,
        triggers_per_bp=triggers_per_bp,
        embedding_dim=embedding_dim,
        seed=seed,
        query=query,
    )
    repo = _FakeRepo(core, candidates)
    emb = _FakeEmbeddingService(query_vec)
    cfg = BlueprintConfig()
    matcher = BlueprintMatcher(repo, emb, cfg)

    messages = build_messages(num_messages=num_messages, seed=seed)

    # --- event-loop lag probe (same loop) -------------------------------
    lag_samples: list[float] = []
    stop = asyncio.Event()

    async def probe() -> None:
        loop = asyncio.get_event_loop()
        while not stop.is_set():
            t0 = loop.time()
            await asyncio.sleep(probe_interval)
            now = loop.time()
            lag = now - (t0 + probe_interval)
            if lag < 0:
                lag = 0.0
            lag_samples.append(lag)

    probe_task = asyncio.ensure_future(probe())

    # --- measurement ----------------------------------------------------
    wall0 = time.perf_counter()
    proc0 = time.process_time()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)

    per_msg_cpu: list[float] = []
    for i in range(num_messages):
        msg_cpu0 = time.process_time()
        await matcher.match("p", query)
        estimate_messages_tokens([messages[i % len(messages)]])
        msg_cpu1 = time.process_time()
        per_msg_cpu.append(msg_cpu1 - msg_cpu0)

    wall1 = time.perf_counter()
    proc1 = time.process_time()
    ru1 = resource.getrusage(resource.RUSAGE_SELF)

    stop.set()
    try:
        await probe_task
    except Exception:  # noqa: BLE001 - probe must not kill the run
        pass

    wall = wall1 - wall0
    utime_delta = ru1.ru_utime - ru0.ru_utime
    stime_delta = ru1.ru_stime - ru0.ru_stime
    cpu_sum = utime_delta + stime_delta
    cpu_pct = (cpu_sum / wall * 100.0) if wall > 0 else None

    per_msg_mean = (sum(per_msg_cpu) / len(per_msg_cpu)) if per_msg_cpu else None

    lag_sorted = sorted(lag_samples)

    def pct(p: float) -> float | None:
        if not lag_sorted:
            return None
        idx = int(len(lag_sorted) * p / 100.0)
        if idx >= len(lag_sorted):
            idx = len(lag_sorted) - 1
        if idx < 0:
            idx = 0
        return lag_sorted[idx]

    return {
        "metrics": {
            "per_message_cpu_s": per_msg_mean,
            "event_loop_lag_p50_s": pct(50.0),
            "event_loop_lag_p99_s": pct(99.0),
            "process_cpu_percent_of_one_core": cpu_pct,
        },
        "shape": {
            "blueprints": num_blueprints,
            "triggers_per_blueprint": triggers_per_bp,
            "embedding_dim": embedding_dim,
            "messages": num_messages,
            "probe_interval_s": probe_interval,
            "seed": seed,
            "query": query,
        },
        "probe": {
            "interval_s": probe_interval,
            "lag_definition": (
                "probe records t0=loop.time() then sleeps probe_interval in the "
                "SAME event loop; on wake, lag = loop.time() - (t0 + probe_interval), "
                "clamped at 0. p50/p99 over samples."
            ),
            "samples": len(lag_samples),
        },
        "raw": {
            "wall_s": wall,
            "process_time_s": proc1 - proc0,
            "utime_delta_s": utime_delta,
            "stime_delta_s": stime_delta,
            "per_message_cpu_samples": len(per_msg_cpu),
        },
        "seams": [
            "daemon.services.blueprint_matcher.BlueprintMatcher",
            "daemon.loader.estimate_messages_tokens",
        ],
        "honesty": {
            "per_message_cpu_s": "process_time delta per message (matcher.match + estimate_messages_tokens)",
            "event_loop_lag": "measured via in-loop probe task; None if no samples",
            "process_cpu_percent_of_one_core": "utime+stime delta / wall * 100; None if wall<=0",
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Event-loop-peg benchmark harness")
    parser.add_argument("--num-blueprints", type=int, default=44)
    parser.add_argument("--triggers-per-bp", type=int, default=10)
    parser.add_argument("--embedding-dim", type=int, default=1536)
    parser.add_argument("--num-messages", type=int, default=200)
    parser.add_argument("--probe-interval", type=float, default=0.005)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--query", default="database migration common task")
    parser.add_argument("--output", default=None, help="write receipt JSON to this path")
    parser.add_argument("--expect-prefix", default=None)
    parser.add_argument("--stale-prefix", action="append", default=None)
    args = parser.parse_args(argv)

    if _STALE_DERIVATION_ERROR:
        print(f"STALE-PREFIX DERIVATION FAILED: {_STALE_DERIVATION_ERROR}", file=sys.stderr)
        return 8

    expected_prefix = (
        Path(args.expect_prefix).expanduser().resolve()
        if args.expect_prefix
        else _REPO_ROOT
    )
    stale_prefixes = tuple(args.stale_prefix or ()) + STALE_TREE_PREFIXES
    try:
        _import_guard(expected_prefix, stale_prefixes)
    except RuntimeError as exc:
        print(f"IMPORT GUARD FAILED: {exc}", file=sys.stderr)
        return 3

    try:
        receipt = asyncio.run(
            run_benchmark(
                num_blueprints=args.num_blueprints,
                triggers_per_bp=args.triggers_per_bp,
                embedding_dim=args.embedding_dim,
                num_messages=args.num_messages,
                probe_interval=args.probe_interval,
                seed=args.seed,
                query=args.query,
            )
        )
    except Exception as exc:  # noqa: BLE001 - report honestly
        print(f"BENCHMARK FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 4

    text = json.dumps(receipt, indent=2, sort_keys=True)
    print(text)

    if args.output:
        out_path = Path(args.output).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
        print(f"receipt written to {out_path}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
