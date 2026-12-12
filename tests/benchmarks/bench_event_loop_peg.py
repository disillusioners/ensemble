"""Benchmark harness for the daemon's event-loop peg.

Measures, on the LIVE TREE'S SHAPE (a representative message load, not a
microbenchmark), BOTH at rest AND under representative concurrent load:

  (a) per-message CPU cost      -- process_time delta per message (seconds)
  (b) event-loop lag p50 / p99  -- seconds, from a probe task in the same loop
  (c) process CPU % of one core -- (utime+stime delta) / wall * 100

TWO legs, both reported in one receipt:

  * UNLOADED — one message at a time, sequential.
  * LOADED   — ``--concurrency`` concurrent tasks in the SAME event loop,
    each driving a representative message assembly (blueprint area-match
    + the payload estimate) for ``--messages-per-task`` messages; the
    total message count is ``concurrency * messages_per_task``. The
    loaded leg ALSO measures TIME-TO-FIRST-TURN: a minimal "new turn"
    task is scheduled alongside the churning assemblies
    (``--ttft-samples`` times) and its delay-to-first-slice is reported
    (see the receipt's ``ttft`` block for the precise definition).

The live peg varies with load, so the loaded leg is REQUIRED to reproduce
the production shape; the unloaded leg is kept so BEFORE/AFTER can be
compared at BOTH. The receipt also carries a ``host`` block (nproc +
loadavg) so AFTER can be run at a comparable host load.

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
      --num-messages 200 --concurrency 8 --messages-per-task 25 \
      --output /tmp/scratchpad/receipt.json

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


def _percentile(sorted_values: list[float], p: float) -> float | None:
    if not sorted_values:
        return None
    idx = int(len(sorted_values) * p / 100.0)
    if idx >= len(sorted_values):
        idx = len(sorted_values) - 1
    if idx < 0:
        idx = 0
    return sorted_values[idx]


def _make_probe(probe_interval: float, lag_samples: list[float], stop: asyncio.Event) -> asyncio.Task:
    """Start the in-loop lag probe task (same loop as the workload)."""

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

    return asyncio.ensure_future(probe())


def _make_matcher(num_blueprints: int, triggers_per_bp: int, embedding_dim: int, seed: int):
    """Build the matcher through the REAL seams with a duck-typed repo/emb svc."""
    from daemon.config import BlueprintConfig
    from daemon.services.blueprint_matcher import BlueprintMatcher

    core, candidates, query_vec = build_blueprint_corpus(
        num_blueprints=num_blueprints,
        triggers_per_bp=triggers_per_bp,
        embedding_dim=embedding_dim,
        seed=seed,
    )
    repo = _FakeRepo(core, candidates)
    emb = _FakeEmbeddingService(query_vec)
    cfg = BlueprintConfig()
    return BlueprintMatcher(repo, emb, cfg)


async def _finish_measurement(
    wall0: float,
    proc0: float,
    ru0: Any,
    lag_samples: list[float],
    probe_task: asyncio.Task,
    stop: asyncio.Event,
    total_messages: int,
    probe_interval: float,
) -> dict[str, Any]:
    """Stop the probe and compute the three metrics from the raw deltas."""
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
    lag_sorted = sorted(lag_samples)

    return {
        "metrics": {
            "per_message_cpu_s": ((proc1 - proc0) / total_messages) if total_messages > 0 else None,
            "event_loop_lag_p50_s": _percentile(lag_sorted, 50.0),
            "event_loop_lag_p99_s": _percentile(lag_sorted, 99.0),
            "process_cpu_percent_of_one_core": cpu_pct,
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
            "total_messages": total_messages,
        },
    }


async def run_benchmark(
    num_blueprints: int,
    triggers_per_bp: int,
    embedding_dim: int,
    num_messages: int,
    probe_interval: float,
    seed: int,
    query: str,
) -> dict[str, Any]:
    """Run one UNLOADED benchmark pass and return the receipt payload (no I/O)."""
    from daemon.loader import estimate_messages_tokens

    host_before = _host_block()
    matcher = _make_matcher(num_blueprints, triggers_per_bp, embedding_dim, seed)
    messages = build_messages(num_messages=num_messages, seed=seed)

    lag_samples: list[float] = []
    stop = asyncio.Event()
    probe_task = _make_probe(probe_interval, lag_samples, stop)

    wall0 = time.perf_counter()
    proc0 = time.process_time()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)

    for i in range(num_messages):
        await matcher.match("p", query)
        estimate_messages_tokens([messages[i % len(messages)]])

    result = await _finish_measurement(
        wall0, proc0, ru0, lag_samples, probe_task, stop, num_messages, probe_interval
    )
    result["shape"] = {
        "blueprints": num_blueprints,
        "triggers_per_blueprint": triggers_per_bp,
        "embedding_dim": embedding_dim,
        "messages": num_messages,
        "probe_interval_s": probe_interval,
        "seed": seed,
        "query": query,
        "leg": "unloaded",
    }
    result["host"] = {"before": host_before, "after": _host_block()}
    return result


async def run_loaded_benchmark(
    num_blueprints: int,
    triggers_per_bp: int,
    embedding_dim: int,
    concurrency: int,
    messages_per_task: int,
    probe_interval: float,
    seed: int,
    query: str,
    ttft_samples: int = 8,
) -> dict[str, Any]:
    """Run one LOADED benchmark pass: N concurrent tasks in the SAME loop.

    Each task drives a representative message assembly (blueprint
    area-match via ``BlueprintMatcher.match`` + the payload estimate via
    ``estimate_messages_tokens``) for ``messages_per_task`` messages, so
    the total message count is ``concurrency * messages_per_task``.

    TIME-TO-FIRST-TURN (loop-granular shape (b)): while the assemblies
    churn, a minimal "new turn" task is scheduled alongside
    (``asyncio.ensure_future``) ``ttft_samples`` times, spaced by
    ``asyncio.sleep(0.05)``. READY = loop.time() captured immediately
    BEFORE the schedule call; FIRST SLICE = loop.time() at the first
    statement of the new-turn coroutine body; delay = FIRST − READY.
    The new-turn body records the time and returns — it adds no load.
    """
    from daemon.loader import estimate_messages_tokens

    host_before = _host_block()
    matcher = _make_matcher(num_blueprints, triggers_per_bp, embedding_dim, seed)
    total_messages = concurrency * messages_per_task
    messages = build_messages(num_messages=total_messages, seed=seed)

    lag_samples: list[float] = []
    stop = asyncio.Event()
    probe_task = _make_probe(probe_interval, lag_samples, stop)

    wall0 = time.perf_counter()
    proc0 = time.process_time()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)

    async def worker(task_idx: int) -> None:
        for j in range(messages_per_task):
            msg_idx = (task_idx * messages_per_task + j) % len(messages)
            await matcher.match("p", query)
            estimate_messages_tokens([messages[msg_idx]])

    async def ttft_sampler() -> list[float | None]:
        loop = asyncio.get_event_loop()
        delays: list[float | None] = []
        for _ in range(ttft_samples):
            # Space the samples so each one lands mid-load.
            await asyncio.sleep(0.05)
            ready = loop.time()
            first_slice: list[float] = []

            async def new_turn() -> None:
                first_slice.append(loop.time())

            task = asyncio.ensure_future(new_turn())
            await task
            delays.append((first_slice[0] - ready) if first_slice else None)
        return delays

    workers = [worker(i) for i in range(concurrency)]
    _, ttft_delays = await asyncio.gather(asyncio.gather(*workers), ttft_sampler())

    result = await _finish_measurement(
        wall0, proc0, ru0, lag_samples, probe_task, stop, total_messages, probe_interval
    )
    ttft_valid = [d for d in ttft_delays if d is not None]
    ttft_sorted = sorted(ttft_valid)
    result["ttft"] = {
        "definition": (
            "time-to-first-turn = delay from 'the new turn is ready' to 'that task "
            "gets its first slice of the event loop'. READY mark = loop.time() "
            "captured immediately BEFORE asyncio.ensure_future() schedules the "
            "new-turn task while the concurrent assemblies churn; FIRST-SLICE mark "
            "= loop.time() at the FIRST statement of the new-turn coroutine body; "
            "delay = FIRST-SLICE - READY. The new-turn body is minimal (records the "
            "time, returns) so it adds no load."
        ),
        "scheduling": (
            "one new-turn task scheduled alongside the running assemblies, "
            "asyncio.ensure_future during the load, spaced by asyncio.sleep(0.05); "
            "actual spacing stretches under load"
        ),
        "samples_requested": ttft_samples,
        "samples_taken": len(ttft_valid),
        "p50_s": _percentile(ttft_sorted, 50.0),
        "p99_s": _percentile(ttft_sorted, 99.0),
        "max_s": ttft_sorted[-1] if ttft_sorted else None,
        "mean_s": (sum(ttft_valid) / len(ttft_valid)) if ttft_valid else None,
        "raw_s": ttft_delays,
    }
    result["shape"] = {
        "blueprints": num_blueprints,
        "triggers_per_blueprint": triggers_per_bp,
        "embedding_dim": embedding_dim,
        "concurrency": concurrency,
        "messages_per_task": messages_per_task,
        "messages_total": total_messages,
        "ttft_samples": ttft_samples,
        "probe_interval_s": probe_interval,
        "seed": seed,
        "query": query,
        "leg": "loaded",
    }
    result["host"] = {"before": host_before, "after": _host_block()}
    return result


def _host_block() -> dict[str, Any]:
    """Host load context so BEFORE/AFTER runs are comparable across loads."""
    nproc = os.cpu_count()
    try:
        la1, la5, la15 = os.getloadavg()
        loadavg: dict[str, Any] = {"1m": la1, "5m": la5, "15m": la15}
    except (OSError, AttributeError):
        loadavg = {"1m": None, "5m": None, "15m": None}
    return {
        "nproc": nproc,
        "loadavg": loadavg,
        "note": "os.cpu_count()/os.getloadavg() at receipt build; the peg varies with load — compare AFTER under a similar loadavg/nproc",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Event-loop-peg benchmark harness")
    parser.add_argument("--num-blueprints", type=int, default=44)
    parser.add_argument("--triggers-per-bp", type=int, default=10)
    parser.add_argument("--embedding-dim", type=int, default=1536)
    parser.add_argument("--num-messages", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--messages-per-task", type=int, default=25)
    parser.add_argument("--ttft-samples", type=int, default=8)
    parser.add_argument("--probe-interval", type=float, default=0.005)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--query", default="database migration common task")
    parser.add_argument("--leg", choices=("both", "unloaded", "loaded"), default="both")
    parser.add_argument("--output", default=None, help="write receipt JSON to this path")
    parser.add_argument(
        "--loadavg-tolerance",
        type=float,
        default=None,
        help="if set, refuse to write the receipt when a leg's before/after "
        "loadavg (1m) differ by more than this value",
    )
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

    unloaded: dict[str, Any] | None = None
    loaded: dict[str, Any] | None = None
    try:
        if args.leg in ("both", "unloaded"):
            unloaded = asyncio.run(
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
        if args.leg in ("both", "loaded"):
            loaded = asyncio.run(
                run_loaded_benchmark(
                    num_blueprints=args.num_blueprints,
                    triggers_per_bp=args.triggers_per_bp,
                    embedding_dim=args.embedding_dim,
                    concurrency=args.concurrency,
                    messages_per_task=args.messages_per_task,
                    ttft_samples=args.ttft_samples,
                    probe_interval=args.probe_interval,
                    seed=args.seed,
                    query=args.query,
                )
            )
    except Exception as exc:  # noqa: BLE001 - report honestly
        print(f"BENCHMARK FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 4

    receipt: dict[str, Any] = {
        "shape": {
            "blueprints": args.num_blueprints,
            "triggers_per_blueprint": args.triggers_per_bp,
            "embedding_dim": args.embedding_dim,
            "unloaded_messages": args.num_messages,
            "loaded_concurrency": args.concurrency,
            "loaded_messages_per_task": args.messages_per_task,
            "loaded_messages_total": args.concurrency * args.messages_per_task,
            "ttft_samples": args.ttft_samples,
            "probe_interval_s": args.probe_interval,
            "seed": args.seed,
            "query": args.query,
        },
        "host": (
            (loaded.get("host", {}) or {}).get("after")
            if loaded is not None
            else (unloaded.get("host", {}) or {}).get("after")
            if unloaded is not None
            else _host_block()
        ),
        "seams": [
            "daemon.services.blueprint_matcher.BlueprintMatcher",
            "daemon.loader.estimate_messages_tokens",
        ],
        "honesty": {
            "per_message_cpu_s": "process_time delta / messages (matcher.match + estimate_messages_tokens)",
            "event_loop_lag": "measured via in-loop probe task; None if no samples",
            "process_cpu_percent_of_one_core": "utime+stime delta / wall * 100; None if wall<=0",
            "loaded_leg": "N concurrent tasks in the SAME event loop; metrics identical in meaning to the unloaded leg",
            "time_to_first_turn": (
                "loop-granular shape (b): measures delay-to-first-slice for a newly-ready "
                "turn task scheduled alongside churning assemblies. It does NOT reproduce "
                "indefinite turn-start starvation (the frozen-at-birth shape): the fake repo "
                "yields via asyncio.to_thread and this shape has no dispatch/queue layer, so "
                "a new turn here always eventually runs. Read ttft as the starvation the LOOP "
                "alone can produce, not as evidence about the frozen shape."
            ),
        },
        "unloaded": unloaded,
        "loaded": loaded,
    }
    if args.leg == "unloaded":
        receipt.pop("loaded", None)
    elif args.leg == "loaded":
        receipt.pop("unloaded", None)

    if args.loadavg_tolerance is not None:
        tol = args.loadavg_tolerance
        for leg_name, leg in (("unloaded", unloaded), ("loaded", loaded)):
            if leg is None:
                continue
            host = leg.get("host") or {}
            before_la = (host.get("before") or {}).get("loadavg", {}).get("1m")
            after_la = (host.get("after") or {}).get("loadavg", {}).get("1m")
            if before_la is None or after_la is None:
                continue
            delta = abs(float(before_la) - float(after_la))
            if delta > tol:
                print(
                    f"LOADAVG TOLERANCE EXCEEDED: leg={leg_name} "
                    f"before_1m={before_la} after_1m={after_la} "
                    f"delta={delta} tolerance={tol} — refusing to write receipt",
                    file=sys.stderr,
                )
                return 5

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
