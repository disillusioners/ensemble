"""Unit tests for the MAIN-LISTENER probes + the lane gate (``daemon.satellites.probe``).

The satellites re-ensure lane asks "is the MAIN SERVING?", not "is every dependency
green?": the readiness composite flaps degraded under load and a degraded composite
stood the lane down for hours while the main was live (the live incident). These pins
cover the bounded listener probes (sync + async), the wildcard→loopback rule, the
importable ASYNC gate, and the mutation legs that keep BOTH probes load-bearing.

The six-shape HTTP liveness probe's pins (``is_living_body`` / ``probe_liveness`` —
the ensure lane's DEFAULT probe) live in ``test_probe.py``: two subjects must never
share a path (F1, 2026-12-23 — this lane's split once overwrote that file).

Fakes only: one loopback listener the test binds itself; no daemon, no DB, no live host.

Receipt (counts, tree sha): ``.agents/tester/RESULTS/2026-12-23-satellites-roll-repair-cycle4.md``.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path

from daemon.satellites import probe as PR

ROOT = Path(__file__).resolve().parents[3]


def _load_mutant(tmp_path, rel_source, old, new, module_name):
    """Copy a shipped module, mutate it, and load the mutant standalone."""
    src = ROOT / rel_source
    text = src.read_text()
    assert old in text, f"the mutation anchor is gone from {rel_source}: {old!r}"
    mutated = text.replace(old, new, 1)
    target = tmp_path / f"{module_name}.py"
    target.write_text(mutated)
    spec = importlib.util.spec_from_file_location(module_name, target)
    module = importlib.util.module_from_spec(spec)
    # The module MUST be in sys.modules BEFORE it is executed: a dataclass
    # decorator resolves its own annotations through sys.modules[cls.__module__].
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# ── the importable ASYNC gate (C1) ───────────────────────────────────────────


def test_the_importable_gate_is_a_coroutine_function():
    """C1: the gate lives in ``probe`` (importable, not closure-only) and is a
    COROUTINE FUNCTION — the monitor awaits it."""
    import inspect

    assert inspect.iscoroutinefunction(PR.satellites_main_up)
    assert inspect.iscoroutinefunction(PR.main_listener_live_async)


# ── the listener probes ──────────────────────────────────────────────────────


def test_the_async_listener_probe_binds_and_refuses():
    """C1: the ASYNC listener probe finds a bound listener (both loopbacks for
    a wildcard) and refuses a closed port."""
    import socket

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(16)
    port = srv.getsockname()[1]
    try:
        assert asyncio.run(PR.main_listener_live_async("127.0.0.1", port)) is True
        assert asyncio.run(PR.main_listener_live_async("0.0.0.0", port)) is True
    finally:
        srv.close()
    assert asyncio.run(PR.main_listener_live_async("127.0.0.1", port)) is False


def test_main_listener_live_detects_a_bound_listener():
    import socket

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    # a deep backlog: each probe completes a handshake and the connection is
    # never accepted, so a shallow backlog would drop the later probes
    srv.listen(16)
    port = srv.getsockname()[1]
    try:
        assert PR.main_listener_live("127.0.0.1", port) is True
        # a wildcard bind is not connectable — the loopback is probed instead
        assert PR.main_listener_live("0.0.0.0", port) is True
        assert PR.main_listener_live("::", port) is True
    finally:
        srv.close()
    assert PR.main_listener_live("127.0.0.1", port) is False


def test_main_listener_live_rejects_unusable_inputs():
    assert PR.main_listener_live(None, 8080) is False
    assert PR.main_listener_live("127.0.0.1", None) is False
    assert PR.main_listener_live("127.0.0.1", 0) is False
    assert PR.main_listener_live("127.0.0.1", "not-a-port") is False
    assert PR.main_listener_live("127.0.0.1", 70000) is False


# ── MUTATION legs: BOTH probes must be load-bearing ─────────────────────────


def test_mutation_c_the_listener_probe_is_load_bearing(tmp_path):
    """(c) MUTATION LEG: a mutant whose SYNC listener probe is dead LOSES the
    fixed behaviour (the behavioural pin above goes RED against it)."""
    mutant = _load_mutant(
        tmp_path,
        "daemon/satellites/probe.py",
        "    for target in _probe_targets(bind_host):\n"
        "        try:\n"
        "            with socket.create_connection((target, port_int), timeout=timeout_s):\n"
        "                return True\n"
        "        except OSError:\n"
        "            continue\n"
        "    return False",
        "    return False  # MUTATION: the listener probe is dead",
        "mutant_probe",
    )
    import socket

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    # a deep backlog: each probe completes a handshake and the connection is
    # never accepted, so a shallow backlog would drop the later probes
    srv.listen(16)
    port = srv.getsockname()[1]
    try:
        assert mutant.main_listener_live("127.0.0.1", port) is False
    finally:
        srv.close()


def test_mutation_c_async_the_async_listener_probe_is_load_bearing(tmp_path):
    """(c) MUTATION LEG, the ASYNC twin (D3): the leg above kills the SYNC body
    only — production's tick uses the ASYNC twin (``satellites_main_up`` →
    ``main_listener_live_async``), so the twin needs its OWN dead-probe mutant:
    a live listener MUST still read False against it, while the sync twin in
    the same mutant stays True (the mutation is scoped to the async body)."""
    mutant = _load_mutant(
        tmp_path,
        "daemon/satellites/probe.py",
        "            _reader, writer = await asyncio.wait_for(\n"
        "                asyncio.open_connection(target, port_int), timeout=timeout_s\n"
        "            )",
        "            await asyncio.sleep(0)  # MUTATION: the async listener probe is dead\n"
        "            raise OSError(\"mutant\")",
        "mutant_probe_async",
    )
    import socket

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(16)
    port = srv.getsockname()[1]
    try:
        assert asyncio.run(mutant.main_listener_live_async("127.0.0.1", port)) is False
        assert mutant.main_listener_live("127.0.0.1", port) is True
    finally:
        srv.close()
