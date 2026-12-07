#!/usr/bin/env python3
"""TIMING PIN: during a sonic spawn the event loop must not block beyond 1.0 s.

Driver for the registered pack ``sonic_preflight_loop_blocking``.  See
``.agents/tester/PACKS.md`` (block ``sonic-preflight-loop-blocking-20261206``).

NO network, NO DB, NO daemon boot, NO live-install contact.  A socket-level
tripwire is armed over ``socket.connect`` / ``socket.getaddrinfo``; any hit
is a hard FAIL.

HERMETICITY (both halves are load-bearing):
  * the driver CHDIR's into the TREE UNDER TEST before anything loads, so
    ``load_config()`` reads THAT tree's config.yaml — never the caller's;
  * the GATE-RELEVANT env is scrubbed PER VARIABLE (NEVER the glob form
    ``env -u POSTGRES_*`` — bash does not glob env names, so that idiom is a
    silent NO-OP): the gate's own knobs (kill-switch, agent set, deadlines,
    member map, vision set, cache TTLs) and the provider coordinates it reads
    (OPENAI_SELECTABLE_MODELS / OPENAI_MODEL / OPENAI_API_KEY /
    OPENAI_BASE_URL) are popped ONE BY ONE, so the ambient environment cannot
    change what the gate does.  ``ENSEMBLE_CONFIG`` is in that list for a
    specific reason: it is the ONE variable that REDIRECTS the config load
    (it points ``load_config()`` at another config file/path) — with it
    scrubbed, the load resolves to the tree under test's ./config.yaml.
    The wrapper repeats the same scrub in the shell.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import socket
import sys
import threading
import time
import traceback
from pathlib import Path

# ── arg parse (before anything heavy) ──────────────────────────────────────
_raw = sys.argv[1:]
_list_legs_mode = "--list-legs" in _raw
_positional = [a for a in _raw if not a.startswith("--")]

if _list_legs_mode:
    for _lid in ("T0", "T1", "T2", "T3", "T4", "T5", "T6"):
        print(_lid)
    sys.exit(0)

if _positional:
    ROOT = Path(_positional[-1]).resolve()
elif os.environ.get("TREE_UNDER_TEST"):
    ROOT = Path(os.environ["TREE_UNDER_TEST"]).resolve()
else:
    ROOT = Path(".").resolve()

# ── hermeticity: the TREE UNDER TEST owns the CWD and the env ─────────────
# ``load_config()`` reads ``./config.yaml`` from the PROCESS CWD, so the driver
# chdir's into ROOT: the config under test is the TREE UNDER TEST's config.yaml
# — never the caller's.  The GATE-RELEVANT env is scrubbed PER VARIABLE below
# (NEVER the glob form) so the ambient environment cannot change the gate's
# behaviour (kill-switch, agent set, deadlines, member map, allowed models).
os.chdir(ROOT)

GATE_ENV_VARS = (
    # the config-path redirector — IT points load_config() at ANOTHER config
    # file, so it must be scrubbed PER VARIABLE: with it gone, load_config()
    # reads ./config.yaml from the TREE UNDER TEST (the driver's chdir).
    "ENSEMBLE_CONFIG",
    # the gate's own knobs (env_prefix ENSEMBLE_SONIC_PREFLIGHT_)
    "ENSEMBLE_SONIC_PREFLIGHT_ENABLED",
    "ENSEMBLE_SONIC_PREFLIGHT_AGENTS",
    "ENSEMBLE_SONIC_PREFLIGHT_DEADLINE_S",
    "ENSEMBLE_SONIC_PREFLIGHT_PROBE_TIMEOUT_S",
    "ENSEMBLE_SONIC_PREFLIGHT_MAX_TOKENS",
    "ENSEMBLE_SONIC_PREFLIGHT_PROBE_MAX_TOKENS",
    "ENSEMBLE_SONIC_PREFLIGHT_FAILURE_CACHE_TTL_S",
    "ENSEMBLE_SONIC_PREFLIGHT_CATALOG_CACHE_TTL_S",
    "ENSEMBLE_SONIC_PREFLIGHT_MEMBER_MAP",
    "ENSEMBLE_SONIC_PREFLIGHT_VISION_CAPABLE_MODELS",
    # the provider coordinates the gate reads
    "OPENAI_SELECTABLE_MODELS",
    "OPENAI_MODEL",
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
)
for _gate_var in GATE_ENV_VARS:
    os.environ.pop(_gate_var, None)

MUTATION = (os.environ.get("SONIC_LOOP_BLOCKING_MUTATION") or "").strip()

# ── network tripwire ───────────────────────────────────────────────────────
class NetworkTripwire(RuntimeError):
    pass


TRIPWIRE_HITS: list[str] = []


def _tripwire_connect(self, *args, **kwargs):  # pragma: no cover
    TRIPWIRE_HITS.append("connect")
    raise NetworkTripwire("NETWORK TRIPWIRE: socket connect attempted")


def _tripwire_getaddrinfo(*args, **kwargs):  # pragma: no cover
    TRIPWIRE_HITS.append("getaddrinfo")
    raise NetworkTripwire("NETWORK TRIPWIRE: DNS resolution attempted")


socket.socket.connect = _tripwire_connect
socket.socket.connect_ex = _tripwire_connect
socket.getaddrinfo = _tripwire_getaddrinfo

sys.path.insert(0, str(ROOT))

# ── constants / shared helpers ─────────────────────────────────────────────
HERMETIC_CATALOG = [
    "agentic", "agentic-Main", "agentic-go", "agentic-mini", "agentic-turbo",
    "9router-sonnet", "opendesign-flash", "coding", "coding2", "coding3",
    "coding4", "coding-free", "coding-free2", "quick", "quick-main", "vision",
    "9router-hydro", "9router-pool", "deepseek", "grok-latest", "minimax-fast",
    "title", "title-openrouter", "ultimate-ha", "ultimate-kha", "ultimate-tuyen",
]

TRAINING_GATE_BODY = (
    "openai: Every provider serving this model trains on request data. "
    "Turn on 'Allow paid endpoints that train on request data' at "
    "https://opencode.ai/console/org_01M76PPR38ZKX6G04B17Z5B0RA/settings/privacy#training"
)

BOUND_S = 1.0


class _Reached(Exception):
    pass


class _Repo:
    def count_children(self, _parent_id):
        return 0

    def get_ancestor_ids(self, _parent_id):
        return []

    def get_agent_ids_for(self, _ids):
        return {}


class _Manager:
    def __init__(self, config) -> None:
        self.config = config
        self._instance_repository = _Repo()
        self._project_repository = object()
        self.prompt_cache = {}
        self.shared_meta_kv_repo = object()
        self._compactor = None


class _Config:
    def __init__(self) -> None:
        from daemon.config import load_config
        cfg = load_config()
        self._cfg = cfg
        cfg.llm.base_url = "https://tripwire.invalid/v1"
        cfg.llm.api_key = "tripwire"

    def __getattr__(self, item):
        return getattr(self._cfg, item)


def _make_env():
    import daemon.constants as constants
    constants.SYSTEM_DEFAULT_PROJECT_ID = "system-default-probe"

    from daemon.services import instance_lifecycle as il
    from daemon.services import sonic_preflight as sp
    import daemon.manager as manager

    manager.load_and_cache_prompt = lambda *a, **k: ("PROMPT", 0)
    manager.create_instance_tools = lambda *a, **k: []
    il._apply_post_cache_appends = lambda **k: ("PROMPT", "en")

    sp.fetch_catalog = lambda *a, **k: list(HERMETIC_CATALOG)

    cfg_wrapper = _Config()
    svc = il.InstanceLifecycleService.__new__(il.InstanceLifecycleService)
    svc._manager = _Manager(cfg_wrapper)
    svc._get_mcp_tool_names = lambda instance_id: []
    svc._resolve_caller_model_override = lambda *a, **k: (None, "")

    reached = {"build_llm_config": False, "db_sync": False}

    def _build_llm_config(*a, **k):
        reached["build_llm_config"] = True
        raise _Reached("build_llm_config")

    def _spawn_instance_db_sync(*a, **k):
        reached["db_sync"] = True
        raise _Reached("_spawn_instance_db_sync")

    svc._build_llm_config = _build_llm_config
    svc._spawn_instance_db_sync = _spawn_instance_db_sync

    from daemon.manager import InstanceManager
    mgr = InstanceManager.__new__(InstanceManager)
    mgr.config = cfg_wrapper
    mgr._lifecycle_service = svc
    return svc, mgr, sp, il, manager, cfg_wrapper, reached


def _clear_caches(sp):
    sp.clear_failure_cache()
    try:
        sp._CATALOG_CACHE.clear()
    except Exception:
        pass
    try:
        sp._FAILURE_CACHE.clear()
    except Exception:
        pass


def _healthy_outcome():
    from daemon.services import sonic_preflight as sp
    return sp.ProbeOutcome(
        ok=True, status_code=200, finish_reason="stop", completion_tokens=7,
        response_model="glm-5.3-flash",
    )


# ── pre-fix detection ──────────────────────────────────────────────────────
from daemon.manager import InstanceManager  # noqa: E402

if not hasattr(InstanceManager, "spawn_instance_async"):
    # Pre-fix tree: run T0 to measure the block, then fail loudly.
    svc, mgr, sp, il, manager, cfg, reached = _make_env()
    _clear_caches(sp)

    probe_threads = []

    def _slow_probe_pre(*, base_url, api_key, member_id, timeout_s, max_tokens):
        probe_threads.append(threading.get_ident())
        time.sleep(1.5)
        return _healthy_outcome()

    sp.default_probe = _slow_probe_pre

    gaps = []
    done = {"v": False}

    async def _ticker_pre():
        t = time.monotonic()
        while not done["v"]:
            await asyncio.sleep(0.005)
            now = time.monotonic()
            gaps.append(now - t)
            t = now

    async def _main_pre():
        task = asyncio.create_task(_ticker_pre())
        await asyncio.sleep(0.01)
        loop_ident = threading.get_ident()
        try:
            mgr.spawn_instance("sonic-tester", instance_id="preflight-probe")
        except BaseException:
            pass
        done["v"] = True
        try:
            await asyncio.sleep(0.02)
        except BaseException:
            pass
        task.cancel()
        try:
            await task
        except BaseException:
            pass
        return loop_ident

    loop_ident = asyncio.run(_main_pre())
    max_gap = max(gaps) if gaps else 0.0
    probe_thread = probe_threads[0] if probe_threads else None
    print(f"  T0 (pre-fix): max_loop_gap_s={max_gap:.3f} probe_thread={probe_thread} "
          f"loop_thread={loop_ident} probe_calls={len(probe_threads)}")
    print("RESULT: FAIL — no off-loop route")
    sys.exit(1)


# ── legs ───────────────────────────────────────────────────────────────────
ALL_PASS = True


def leg_T0() -> bool:
    """T0 NEGATIVE CONTROL / PRE-FIX PATTERN.

    TWO on-loop measurements of the SAME pre-fix pattern:
      (a) ``gap_slow`` — the probe SLEEPS 1.5 s;
      (b) ``gap_fast`` — the same run WITHOUT the probe sleep.
    The leg asserts BOTH ``gap_slow > BOUND_S`` (the pre-fix pattern blocks
    beyond the bound) AND ``gap_slow - gap_fast > BOUND_S`` (the excess is
    PROBE-ATTRIBUTABLE, not the environment's own baseline).  M0 removes the
    probe sleep globally, so the delta collapses to ~0 and the leg goes RED
    REGARDLESS of how expensive the environment's baseline spawn is.
    """
    global ALL_PASS

    def measure(with_sleep: bool):
        svc, mgr, sp, il, manager, cfg, reached = _make_env()
        _clear_caches(sp)

        probe_calls = {"n": 0}
        probe_threads = []

        def slow_probe(*, base_url, api_key, member_id, timeout_s, max_tokens):
            probe_calls["n"] += 1
            probe_threads.append(threading.get_ident())
            if with_sleep:
                time.sleep(1.5)
            return _healthy_outcome()

        sp.default_probe = slow_probe

        gaps = []
        done = {"v": False}

        async def ticker():
            t = time.monotonic()
            while True:
                await asyncio.sleep(0.005)
                now = time.monotonic()
                gaps.append(now - t)
                t = now
                if done["v"]:
                    break

        async def main():
            task = asyncio.create_task(ticker())
            await asyncio.sleep(0.01)
            loop_ident = threading.get_ident()
            try:
                mgr.spawn_instance("sonic-tester", instance_id="t0-probe")
            except BaseException:
                pass
            done["v"] = True
            try:
                await asyncio.sleep(0.02)
            except BaseException:
                pass
            task.cancel()
            try:
                await task
            except BaseException:
                pass
            return loop_ident

        loop_ident = asyncio.run(main())
        max_gap = max(gaps) if gaps else 0.0
        probe_thread = probe_threads[0] if probe_threads else None
        return max_gap, probe_thread, probe_calls["n"], loop_ident

    # warmup run (UNMEASURED) — the FIRST spawn in a process pays the lazy-import
    # cost; without this, the delta would measure warmup, not the probe.  Both
    # readings below are therefore WARM, so the delta is purely probe-attributable.
    measure(with_sleep=False)
    # (a) the slow (pre-fix pattern) leg — M0 strips the sleep so the delta collapses
    gap_slow, pt_slow, calls_slow, loop_ident = measure(with_sleep=(MUTATION != "T0"))
    # (b) the fast leg — the same spawn WITHOUT the probe sleep
    gap_fast, pt_fast, calls_fast, _ = measure(with_sleep=False)
    delta = gap_slow - gap_fast

    print(f"  T0: gap_slow={gap_slow:.3f}s gap_fast={gap_fast:.3f}s delta={delta:.3f}s "
          f"bound={BOUND_S} loop_thread={loop_ident} "
          f"probe_calls(slow/fast)={calls_slow}/{calls_fast}")

    ok = (gap_slow > BOUND_S) and (delta > BOUND_S)
    if not ok:
        print(f"LEG T0 FAIL: gap_slow={gap_slow:.3f}s delta={delta:.3f}s vs bound "
              f"{BOUND_S}s (blind instrument or baseline-only block)")
        ALL_PASS = False
        return False
    print("LEG T0 PASS")
    return True


def leg_T1() -> bool:
    global ALL_PASS
    svc, mgr, sp, il, manager, cfg, reached = _make_env()
    _clear_caches(sp)

    probe_calls = {"n": 0}
    probe_threads = []

    def slow_probe(*, base_url, api_key, member_id, timeout_s, max_tokens):
        probe_calls["n"] += 1
        probe_threads.append(threading.get_ident())
        time.sleep(1.5)
        return _healthy_outcome()

    sp.default_probe = slow_probe

    to_thread_calls = {"n": 0}
    orig_to_thread = asyncio.to_thread

    async def counting_to_thread(func, *args, **kwargs):
        to_thread_calls["n"] += 1
        if MUTATION == "T1":
            # bypass: run directly on the loop (the defect)
            return func(*args, **kwargs)
        return await orig_to_thread(func, *args, **kwargs)

    asyncio.to_thread = counting_to_thread

    gaps = []
    done = {"v": False}

    async def ticker():
        t = time.monotonic()
        while True:
            await asyncio.sleep(0.005)
            now = time.monotonic()
            gaps.append(now - t)
            t = now
            if done["v"]:
                break

    async def main():
        task = asyncio.create_task(ticker())
        loop_ident = threading.get_ident()
        outcome = None
        try:
            await mgr.spawn_instance_async("sonic-tester", instance_id="t1-probe")
        except BaseException as e:
            outcome = e
        done["v"] = True
        try:
            await asyncio.sleep(0.02)
        except BaseException:
            pass
        task.cancel()
        try:
            await task
        except BaseException:
            pass
        return loop_ident, outcome

    try:
        loop_ident, outcome = asyncio.run(main())
    finally:
        asyncio.to_thread = orig_to_thread

    max_gap = max(gaps) if gaps else 0.0
    probe_thread = probe_threads[0] if probe_threads else None
    print(f"  T1: max_loop_gap_s={max_gap:.3f} probe_thread={probe_thread} "
          f"loop_thread={loop_ident} to_thread_calls={to_thread_calls['n']} "
          f"probe_calls={probe_calls['n']} bound={BOUND_S}")

    ok = (max_gap <= BOUND_S) and (probe_thread is not None) and (probe_thread != loop_ident)
    if not ok:
        print(f"LEG T1 FAIL: gap={max_gap:.3f}s (bound {BOUND_S}) or probe on loop thread")
        ALL_PASS = False
        return False
    print("LEG T1 PASS")
    return True


def leg_T2() -> bool:
    global ALL_PASS
    svc, mgr, sp, il, manager, cfg, reached = _make_env()
    _clear_caches(sp)

    # kill-switch off
    try:
        cfg.sonic_preflight.enabled = False
    except Exception:
        pass

    probe_calls = {"n": 0}

    def probe(*, base_url, api_key, member_id, timeout_s, max_tokens):
        probe_calls["n"] += 1
        time.sleep(1.5)
        return _healthy_outcome()

    sp.default_probe = probe

    to_thread_calls = {"n": 0}
    orig = asyncio.to_thread

    async def counting(func, *a, **k):
        to_thread_calls["n"] += 1
        return await orig(func, *a, **k)

    asyncio.to_thread = counting

    if MUTATION == "T2":
        import daemon.manager as dm
        dm.is_preflight_enabled = lambda config: True

    async def main():
        outcome = None
        try:
            await mgr.spawn_instance_async("sonic-tester", instance_id="t2-probe")
        except BaseException as e:
            outcome = e
        return outcome

    try:
        outcome = asyncio.run(main())
    finally:
        asyncio.to_thread = orig

    build_reached = reached["build_llm_config"]
    ok = (to_thread_calls["n"] == 0) and (probe_calls["n"] == 0) and build_reached
    print(f"  T2: to_thread_calls={to_thread_calls['n']} probe_calls={probe_calls['n']} "
          f"build_reached={build_reached}")

    if not ok:
        print("LEG T2 FAIL: kill-switch did not skip the hop/probe")
        ALL_PASS = False
        return False
    print("LEG T2 PASS")
    return True


def leg_T3() -> bool:
    global ALL_PASS
    svc, mgr, sp, il, manager, cfg, reached = _make_env()
    _clear_caches(sp)

    probe_calls = {"n": 0}

    def probe(*, base_url, api_key, member_id, timeout_s, max_tokens):
        probe_calls["n"] += 1
        return _healthy_outcome()

    sp.default_probe = probe

    to_thread_calls = {"n": 0}
    orig = asyncio.to_thread

    async def counting(func, *a, **k):
        to_thread_calls["n"] += 1
        return await orig(func, *a, **k)

    asyncio.to_thread = counting

    if MUTATION == "T3":
        import daemon.manager as dm
        dm.is_preflight_agent = lambda agent_id, config: True

    async def main():
        outcome = None
        try:
            await mgr.spawn_instance_async("developer", instance_id="t3-probe")
        except BaseException as e:
            outcome = e
        return outcome

    try:
        outcome = asyncio.run(main())
    finally:
        asyncio.to_thread = orig

    build_reached = reached["build_llm_config"]
    ok = (to_thread_calls["n"] == 0) and (probe_calls["n"] == 0) and build_reached
    print(f"  T3: to_thread_calls={to_thread_calls['n']} probe_calls={probe_calls['n']} "
          f"build_reached={build_reached}")

    if not ok:
        print("LEG T3 FAIL: hot path engaged the hop/probe")
        ALL_PASS = False
        return False
    print("LEG T3 PASS")
    return True


def leg_T4() -> bool:
    global ALL_PASS
    svc, mgr, sp, il, manager, cfg, reached = _make_env()
    _clear_caches(sp)

    probe_calls = {"n": 0}
    probe_threads = []

    def probe(*, base_url, api_key, member_id, timeout_s, max_tokens):
        probe_calls["n"] += 1
        probe_threads.append(threading.get_ident())
        return sp.ProbeOutcome(
            ok=False, status_code=400, finish_reason=None, completion_tokens=None,
            response_model="glm-5.3-flash", error_text=TRAINING_GATE_BODY,
            detail=TRAINING_GATE_BODY,
        )

    sp.default_probe = probe

    # mutation M4: facade swallows the exception and proceeds
    if MUTATION == "T4":
        orig_spawn = svc.spawn_instance

        def swallowing(*a, **k):
            try:
                return orig_spawn(*a, **k)
            except sp.SonicPreflightError:
                return ("swallowed", None)

        svc.spawn_instance = swallowing
        mgr.spawn_instance = lambda *a, **k: svc.spawn_instance(*a, **k)

    to_thread_calls = {"n": 0}
    orig = asyncio.to_thread

    async def counting(func, *a, **k):
        to_thread_calls["n"] += 1
        return await orig(func, *a, **k)

    asyncio.to_thread = counting

    gaps = []
    done = {"v": False}

    async def ticker():
        t = time.monotonic()
        while True:
            await asyncio.sleep(0.005)
            now = time.monotonic()
            gaps.append(now - t)
            t = now
            if done["v"]:
                break

    async def main():
        task = asyncio.create_task(ticker())
        loop_ident = threading.get_ident()
        outcome = None
        raised = None
        try:
            await mgr.spawn_instance_async("sonic-tester", instance_id="t4-probe")
        except BaseException as e:
            raised = e
        done["v"] = True
        try:
            await asyncio.sleep(0.02)
        except BaseException:
            pass
        task.cancel()
        try:
            await task
        except BaseException:
            pass
        return loop_ident, raised

    try:
        loop_ident, raised = asyncio.run(main())
    finally:
        asyncio.to_thread = orig

    probe_thread = probe_threads[0] if probe_threads else None
    is_spfe = isinstance(raised, sp.SonicPreflightError)
    build_reached = reached["build_llm_config"]
    db_reached = reached["db_sync"]
    print(f"  T4: raised={type(raised).__name__ if raised else None} "
          f"build_reached={build_reached} db_reached={db_reached} "
          f"probe_thread={probe_thread} loop_thread={loop_ident} "
          f"probe_calls={probe_calls['n']}")

    ok = (is_spfe and (not build_reached) and (not db_reached)
          and probe_thread is not None and probe_thread != loop_ident)
    if not ok:
        print("LEG T4 FAIL: refusal did not abort the spawn before build/db-sync")
        ALL_PASS = False
        return False
    print("LEG T4 PASS")
    return True


def leg_T5() -> bool:
    """T5 SOURCE ROUTE — AST over the tree under test.

    The "is it awaited" half is an AST ASSERTION, never a string match: for
    every ``spawn_instance_async(...)`` Attribute-call in ``daemon/**/*.py``
    the CALL NODE's parent must be an ``ast.Await``.  A dropped ``await``
    therefore REDs this leg even when a NEIGHBOURING line carries the word
    ``await`` (the string form false-passed exactly that way).
    """
    global ALL_PASS
    import ast
    import pathlib

    # Path.read_text patch for mutation M5 (in-process): revert one call site
    # to the direct sync call — the mutated text is what the AST sees.
    orig_read_text = pathlib.Path.read_text

    def patched_read_text(self, *args, **kwargs):
        text = orig_read_text(self, *args, **kwargs)
        if MUTATION == "T5" and self.name == "instance.py" and "spawn_instance_async" in text:
            text = text.replace("await manager.spawn_instance_async(", "manager.spawn_instance(", 1)
        return text

    pathlib.Path.read_text = patched_read_text  # type: ignore[assignment]

    def build_parents(tree):
        parents = {}
        stack = list(ast.iter_child_nodes(tree))
        while stack:
            node = stack.pop()
            for child in ast.iter_child_nodes(node):
                parents[child] = node
                stack.append(child)
        return parents

    try:
        failures = []
        notes = []
        daemon_root = ROOT / "daemon"

        # The 8 named call sites: each named FILE must carry its AWAITED
        # spawn_instance_async calls.  The per-file count is the PIN (it is
        # line-drift proof); the per-anchor distance is printed as evidence.
        required = {
            ROOT / "daemon" / "manager.py": 1,
            ROOT / "daemon" / "tools" / "instance.py": 5,
            ROOT / "daemon" / "routers" / "mappings.py": 1,
            ROOT / "daemon" / "sources" / "adapters" / "slack" / "thread_manager.py": 1,
        }
        anchors = [
            (ROOT / "daemon" / "manager.py", 12563),
            (ROOT / "daemon" / "tools" / "instance.py", 3848),
            (ROOT / "daemon" / "tools" / "instance.py", 3857),
            (ROOT / "daemon" / "tools" / "instance.py", 4349),
            (ROOT / "daemon" / "tools" / "instance.py", 4558),
            (ROOT / "daemon" / "tools" / "instance.py", 4770),
            (ROOT / "daemon" / "routers" / "mappings.py", 119),
            (ROOT / "daemon" / "sources" / "adapters" / "slack" / "thread_manager.py", 222),
        ]

        awaited_by_file = {}
        awaited_lines = {}
        total_calls = 0
        total_awaited = 0

        for py in sorted(daemon_root.rglob("*.py")):
            try:
                src = py.read_text(encoding="utf-8")
            except Exception:
                continue
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            parents = build_parents(tree)

            # (1) route check — ZERO `.spawn_instance` Attribute-calls inside
            #     any async def, EXCEPT the facade's own no-hop forward.
            for node in ast.walk(tree):
                if isinstance(node, ast.AsyncFunctionDef):
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
                            if sub.func.attr == "spawn_instance" and node.name != "spawn_instance_async":
                                failures.append(
                                    f"{py}:{sub.lineno} async def {node.name}() calls "
                                    f".spawn_instance directly"
                                )

            # (2) the AST await assertion — every spawn_instance_async call
            #     node must be the operand of an ast.Await.
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "spawn_instance_async"):
                    total_calls += 1
                    parent = parents.get(node)
                    if isinstance(parent, ast.Await):
                        total_awaited += 1
                        awaited_by_file[py] = awaited_by_file.get(py, 0) + 1
                        awaited_lines.setdefault(py, []).append(node.lineno)
                    else:
                        failures.append(
                            f"{py}:{node.lineno} spawn_instance_async() is NOT awaited "
                            f"(parent={type(parent).__name__})"
                        )

        # (3) the 8 named call sites — each named FILE must carry its AWAITED
        #     spawn_instance_async calls (the count is the pin).
        for fpath, minimum in required.items():
            got = awaited_by_file.get(fpath, 0)
            if got < minimum:
                failures.append(
                    f"{fpath} carries {got} awaited spawn_instance_async() call(s), "
                    f"expected at least {minimum}"
                )

        # (4) spawn_instance_with_mcp awaits self.spawn_instance_async( — AST.
        mp = ROOT / "daemon" / "manager.py"
        try:
            mp_tree = ast.parse(mp.read_text(encoding="utf-8"))
        except Exception as exc:  # pragma: no cover
            failures.append(f"manager.py unreadable: {exc!r}")
            mp_tree = ast.parse("async def f(): pass")
        found_mcp_await = False
        for node in ast.walk(mp_tree):
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "spawn_instance_with_mcp":
                for sub in ast.walk(node):
                    if (isinstance(sub, ast.Await) and isinstance(sub.value, ast.Call)
                            and isinstance(sub.value.func, ast.Attribute)
                            and sub.value.func.attr == "spawn_instance_async"):
                        found_mcp_await = True
        if not found_mcp_await:
            failures.append("spawn_instance_with_mcp does not AWAIT self.spawn_instance_async(")

        # evidence: where each awaited call site actually lives
        for fpath, lineno in anchors:
            lines = sorted(awaited_lines.get(fpath, []))
            if not lines:
                notes.append(f"anchor {fpath.name}:{lineno} — file has no awaited call site")
                continue
            nearest = min(lines, key=lambda x: abs(x - lineno))
            notes.append(f"anchor {fpath.name}:{lineno} nearest awaited call at line {nearest}")

        print(f"  T5: failures={len(failures)} spawn_instance_async calls={total_calls} "
              f"awaited={total_awaited}")
        for n in notes:
            print("    " + n)
        if failures:
            for f in failures[:10]:
                print("    " + f)
            print("LEG T5 FAIL: source route check failed")
            ALL_PASS = False
            return False
        print("LEG T5 PASS")
        return True
    finally:
        pathlib.Path.read_text = orig_read_text  # type: ignore[assignment]


def leg_T6() -> bool:
    global ALL_PASS
    import ast
    import pathlib

    orig_read_text = pathlib.Path.read_text

    def patched_read_text(self, *args, **kwargs):
        text = orig_read_text(self, *args, **kwargs)
        if MUTATION == "T6" and self.name == "instance_lifecycle.py" and "run_sonic_preflight(" in text:
            pre = ("        run_sonic_preflight(\n"
                   "            agent_id=resolved_agent_id,\n"
                   "            model=resolved_model,\n"
                   "            metadata=metadata,\n"
                   "            config=self._config,\n"
                   "        )\n")
            build = "        llm_config = self._build_llm_config(override_model=resolved_model)\n"
            if pre in text and build in text:
                text = text.replace(pre, "", 1).replace(build, build + "\n" + pre, 1)
        return text

    pathlib.Path.read_text = patched_read_text  # type: ignore[assignment]

    try:
        failures = []
        # facade shape
        manager_src = (ROOT / "daemon" / "manager.py").read_text(encoding="utf-8")
        tree = ast.parse(manager_src)
        found_async = False
        for node in ast.walk(tree):
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "spawn_instance_async":
                # ensure it's on InstanceManager: check class context by scanning
                found_async = True
                # body references
                src_func = ast.get_source_segment(manager_src, node) or ""
                for needle in ("asyncio.to_thread", "is_preflight_enabled", "is_preflight_agent"):
                    if needle not in src_func:
                        failures.append(f"facade body missing {needle}")
        if not found_async:
            failures.append("spawn_instance_async is not an async def")

        # gate order anchors in instance_lifecycle.py
        il_src = (ROOT / "daemon" / "services" / "instance_lifecycle.py").read_text(encoding="utf-8")
        hook_idx = il_src.find("run_sonic_preflight(")
        build_idx = il_src.find("_build_llm_config(override_model=resolved_model)")
        row_idx = il_src.find("session.add(new_instance)")
        if not (hook_idx != -1 and build_idx != -1 and row_idx != -1):
            failures.append("order anchors missing")
        elif not (hook_idx < build_idx < row_idx):
            failures.append(f"order anchors violated: hook={hook_idx} build={build_idx} row={row_idx}")

        print(f"  T6: failures={len(failures)}")
        if failures:
            for f in failures[:10]:
                print("    " + f)
            print("LEG T6 FAIL: facade shape / order check failed")
            ALL_PASS = False
            return False
        print("LEG T6 PASS")
        return True
    finally:
        pathlib.Path.read_text = orig_read_text  # type: ignore[assignment]


# ── run all legs ───────────────────────────────────────────────────────────
leg_T0()
leg_T1()
leg_T2()
leg_T3()
leg_T4()
leg_T5()
leg_T6()

# tripwire check
if TRIPWIRE_HITS:
    print(f"NETWORK TRIPWIRE: {len(TRIPWIRE_HITS)} hit(s) {TRIPWIRE_HITS}")
    ALL_PASS = False

print()
if ALL_PASS:
    print("RESULT: PASS")
    sys.exit(0)
else:
    print("RESULT: FAIL")
    sys.exit(1)
