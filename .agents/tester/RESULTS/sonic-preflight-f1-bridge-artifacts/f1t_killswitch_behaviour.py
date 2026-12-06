#!/usr/bin/env python3
"""SONIC TESTER independent KILL-SWITCH behavioural proof (commission sonic-preflight-f1-bridge).

Requirement (c): with ``sonic_preflight.enabled: false`` the gate is SKIPPED —
NO probe, NO executor hop, semantics UNCHANGED vs base. Proven BEHAVIOURALLY
(no grep): the REAL ``run_sonic_preflight`` + the REAL facade / sync spawn are
driven in-process with an instrumented probe seam, an instrumented
``asyncio.to_thread``, a thread-identity probe inside the spawn body, and a
socket-level network tripwire. NO network, NO DB, NO daemon boot.

Scenarios (TREE given as argv[1]):
  KS1  merged tip   : enabled=false, sonic agent, via the FACADE   -> hop=0 probe=0 body-on-loop, same outcome as base
  KS2  base tree    : enabled=false, sonic agent, DIRECT spawn     -> the pre-fix semantics record (A/B target)
  KS3  merged tip   : enabled=TRUE,  sonic agent, via the FACADE   -> SENSITIVITY: hop>=1, probe>=1, body OFF loop
  KS4  merged tip   : enabled=TRUE,  non-sonic agent, via FACADE   -> hot path: hop=0 probe=0 body-on-loop

KS2 on a base tree has no facade; the direct call IS the pre-fix route.
The script is tree-agnostic: on a merged tree it runs KS1+KS3+KS4; on a base
tree it runs KS2 only.
"""
from __future__ import annotations

import asyncio
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

TREE = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(TREE))

# ── hermeticity: the TREE UNDER TEST owns the config and the gate env ────
# ``load_config()`` reads ./config.yaml from the CWD, and ``ENSEMBLE_CONFIG``
# redirects the config load OFF the tree under test (the failure mode is a
# loud FALSE-RED, never a false-pass).  Scrub the gate-relevant env PER
# VARIABLE (never the glob form — ``env -u POSTGRES_*`` is a silent NO-OP in
# bash) and chdir into the tree so the config load reads THIS tree's
# config.yaml.
os.chdir(TREE)
for _var in (
    "ENSEMBLE_CONFIG",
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
    "OPENAI_SELECTABLE_MODELS",
    "OPENAI_MODEL",
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
):
    os.environ.pop(_var, None)

# ── network tripwire (hermetic fence) ──────────────────────────────────────
def _no_connect(self, *a, **k):
    raise RuntimeError("NETWORK TRIPWIRE HIT: socket.connect")

def _no_getaddrinfo(*a, **k):
    raise RuntimeError("NETWORK TRIPWIRE HIT: getaddrinfo")

socket.socket.connect = _no_connect
socket.socket.connect_ex = _no_connect
socket.getaddrinfo = _no_getaddrinfo

from daemon.config import load_config                       # noqa: E402
from daemon.services import instance_lifecycle as il        # noqa: E402
from daemon.services import sonic_preflight as sp           # noqa: E402
import daemon.manager as manager                            # noqa: E402
from daemon.manager import InstanceManager                  # noqa: E402

HAS_FACADE = hasattr(InstanceManager, "spawn_instance_async")

CATALOG = [
    "agentic", "agentic-Main", "agentic-go", "agentic-mini", "agentic-turbo",
    "9router-sonnet", "opendesign-flash", "coding", "coding2", "coding3",
    "coding4", "coding-free", "coding-free2", "quick", "quick-main", "vision",
    "9router-hydro", "9router-pool", "deepseek", "grok-latest", "minimax-fast",
    "title", "title-openrouter", "ultimate-ha", "ultimate-kha", "ultimate-tuyen",
]


class Reached(Exception):
    def __init__(self, where: str) -> None:
        self.where = where
        super().__init__(where)


def build_env():
    """Fresh hermetic spawn env (mirrors the timing pack's proven stubs)."""
    import daemon.constants as constants
    constants.SYSTEM_DEFAULT_PROJECT_ID = "system-default-ks"

    manager.load_and_cache_prompt = lambda *a, **k: ("PROMPT", 0)
    manager.create_instance_tools = lambda *a, **k: []
    il._apply_post_cache_appends = lambda **k: ("PROMPT", "en")

    sp.fetch_catalog = lambda *a, **k: list(CATALOG)
    sp.clear_failure_cache()
    try:
        sp._CATALOG_CACHE.clear()
    except Exception:
        pass
    try:
        sp._FAILURE_CACHE.clear()
    except Exception:
        pass

    cfg = load_config()
    cfg.llm.base_url = "https://tripwire.invalid/v1"
    cfg.llm.api_key = "tripwire"

    class _Repo:
        def count_children(self, _): return 0
        def get_ancestor_ids(self, _): return []
        def get_agent_ids_for(self, _): return {}

    class _InnerMgr:
        def __init__(self, config):
            self.config = config
            self._instance_repository = _Repo()
            self._project_repository = object()
            self.prompt_cache = {}
            self.shared_meta_kv_repo = object()
            self._compactor = None

    svc = il.InstanceLifecycleService.__new__(il.InstanceLifecycleService)
    svc._manager = _InnerMgr(cfg)
    svc._get_mcp_tool_names = lambda instance_id: []
    svc._resolve_caller_model_override = lambda *a, **k: (None, "")

    reached = {"build_llm_config": False, "db_sync": False}

    def _build_llm_config(*a, **k):
        reached["build_llm_config"] = True
        raise Reached("build_llm_config")

    def _db_sync(*a, **k):
        reached["db_sync"] = True
        raise Reached("db_sync")

    svc._build_llm_config = _build_llm_config
    svc._spawn_instance_db_sync = _db_sync

    mgr = InstanceManager.__new__(InstanceManager)
    mgr.config = cfg
    mgr._lifecycle_service = svc
    return svc, mgr, sp, cfg, reached


def run_scenario(tree_label: str, scenario: str, *, enabled: bool, agent: str,
                 via_facade: bool) -> dict:
    svc, mgr, sp, cfg, reached = build_env()
    cfg.sonic_preflight.enabled = enabled

    probe_calls = {"n": 0}
    probe_threads = []

    def probe(*, base_url, api_key, member_id, timeout_s, max_tokens):
        probe_calls["n"] += 1
        probe_threads.append(threading.get_ident())
        time.sleep(0.3)
        return sp.ProbeOutcome(ok=True, status_code=200, finish_reason="stop",
                               completion_tokens=7, response_model="glm-5.3-flash")

    sp.default_probe = probe

    to_thread_calls = {"n": 0}
    orig_to_thread = asyncio.to_thread

    async def counting_to_thread(func, *a, **k):
        to_thread_calls["n"] += 1
        return await orig_to_thread(func, *a, **k)

    asyncio.to_thread = counting_to_thread

    body_threads = []
    kwargs_seen = {}
    orig_spawn = mgr.spawn_instance

    def recording_spawn(*a, **k):
        kwargs_seen.update(k)
        body_threads.append(threading.get_ident())
        return orig_spawn(*a, **k)

    mgr.spawn_instance = recording_spawn

    async def main():
        loop_ident = threading.get_ident()
        outcome = None
        ret = "none"
        try:
            if via_facade:
                ret = await mgr.spawn_instance_async(agent, instance_id="ks-probe")
            else:
                ret = mgr.spawn_instance(agent, instance_id="ks-probe")
        except BaseException as e:
            outcome = f"{type(e).__module__}.{type(e).__name__}:{getattr(e, 'where', '')}"
        return loop_ident, outcome, ret

    try:
        loop_ident, outcome, ret = asyncio.run(main())
    finally:
        asyncio.to_thread = orig_to_thread

    body_thread = body_threads[0] if body_threads else None
    rec = {
        "tree": tree_label,
        "scenario": scenario,
        "has_facade": HAS_FACADE,
        "enabled": enabled,
        "agent": agent,
        "via_facade": via_facade,
        "probe_calls": probe_calls["n"],
        "to_thread_calls": to_thread_calls["n"],
        "body_on_loop_thread": (body_thread == loop_ident) if body_thread is not None else None,
        "spawn_body_entered": body_thread is not None,
        "outcome": outcome,
        "reached": dict(reached),
        "kwargs_forwarded": sorted(kwargs_seen.keys()),
        "network_tripwire": "not-armed-here",
    }
    return rec


def main() -> int:
    label = TREE.name
    records = []
    if HAS_FACADE:
        records.append(run_scenario(label, "KS1-merged-killswitch-facade",
                                    enabled=False, agent="sonic-tester", via_facade=True))
        records.append(run_scenario(label, "KS3-merged-ENGAGED-sensitivity",
                                    enabled=True, agent="sonic-tester", via_facade=True))
        records.append(run_scenario(label, "KS4-merged-hotpath-nonsonic",
                                    enabled=True, agent="developer", via_facade=True))
    else:
        records.append(run_scenario(label, "KS2-base-direct-spawn",
                                    enabled=False, agent="sonic-tester", via_facade=False))

    for r in records:
        print("REC " + json.dumps(r, sort_keys=True))

    ok = True
    if HAS_FACADE:
        ks1 = next(r for r in records if r["scenario"].startswith("KS1"))
        ks3 = next(r for r in records if r["scenario"].startswith("KS3"))
        ks4 = next(r for r in records if r["scenario"].startswith("KS4"))
        checks = {
            "KS1 no probe": ks1["probe_calls"] == 0,
            "KS1 no executor hop": ks1["to_thread_calls"] == 0,
            "KS1 spawn body ran ON the loop thread": ks1["body_on_loop_thread"] is True,
            "KS1 spawn proceeded into build (semantics = base)": ks1["reached"]["build_llm_config"] is True,
            "KS1 no row write (same abort point as base)": ks1["reached"]["db_sync"] is False,
            "KS1 kwargs forwarded intact": ks1["kwargs_forwarded"] == [
                "agent_id", "dispatch_intent", "instance_id", "instance_name",
                "invoked_as_tool", "model", "parent_id", "project_id",
                "room_join", "source_type", "version_tag"],
            "KS3 SENSITIVITY: harness SEES the hop when engaged": ks3["to_thread_calls"] >= 1,
            "KS3 probe fired when engaged": ks3["probe_calls"] >= 1,
            "KS3 body OFF the loop thread when engaged": ks3["body_on_loop_thread"] is False,
            "KS4 hot path untouched": ks4["to_thread_calls"] == 0 and ks4["probe_calls"] == 0
                                       and ks4["body_on_loop_thread"] is True,
        }
    else:
        ks2 = records[0]
        checks = {
            "KS2 base: no probe under kill-switch": ks2["probe_calls"] == 0,
            "KS2 base: no executor hop": ks2["to_thread_calls"] == 0,
            "KS2 base: spawn body ON the loop thread": ks2["body_on_loop_thread"] is True,
            "KS2 base: spawn proceeded into build": ks2["reached"]["build_llm_config"] is True,
            "KS2 base: no row write": ks2["reached"]["db_sync"] is False,
            "KS2 base: kwargs": ks2["kwargs_forwarded"] == ["instance_id"],
        }
    for name, passed in checks.items():
        print(("CHECK PASS  " if passed else "CHECK FAIL  ") + name)
        ok = ok and passed

    print("KILL-SWITCH RESULT: " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
