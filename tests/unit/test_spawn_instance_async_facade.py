"""Unit tests for ``InstanceManager.spawn_instance_async`` — the sonic
pre-flight OFF-LOOP spawn facade.

Commission: sonic-preflight-f1-bridge, module A ``f1-offloop-route``.

The measured defect: the sonic pre-flight gate performs a SYNCHRONOUS httpx
probe inside the sync ``spawn_instance``; routed directly on the event loop
it blocked the whole daemon loop 6.1–21.3 s per sonic spawn (lane d8268dc0;
POK ``preflight-01-sync-hook-blocks-event-loop``). The facade mirrors the
gate's own Gate 0 predicate (config-only reads, no I/O):

* sonic agent + gate enabled  → whole sync spawn on the default executor
  (``asyncio.to_thread``) — never on the loop thread;
* non-sonic agent             → direct call, NO hop;
* kill-switch off             → direct call, NO hop (and the agent-set
  predicate is not even consulted — ``and`` short-circuit, mirroring Gate 0).

The five cases below pin that contract. The bare-``__new__`` manager pattern
follows ``test_empty_response_guard.py`` / ``test_governor_recursion_guard.py``:
no DB engine, no constructor — only the attributes the facade reads
(``config``, ``spawn_instance``) plus a patched ``daemon.manager.get_registry``.
"""

import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from daemon.manager import InstanceManager
from daemon.services.sonic_preflight import SonicPreflightError

SONIC_AGENT = "sonic-coder"
NON_SONIC_AGENT = "developer"

SPAWN_KWARGS = {
    "agent_id": SONIC_AGENT,
    "instance_id": "inst-1234",
    "parent_id": "parent-1",
    "project_id": "proj-1",
    "instance_name": "probe-offloop",
    "invoked_as_tool": False,
    "model": "vision",
    "version_tag": None,
    "source_type": None,
    "room_join": None,
    "dispatch_intent": None,
}


def _registry_stub(resolved):
    return SimpleNamespace(resolve_to_id=MagicMock(return_value=resolved))


def _make_manager(*, enabled=True, agents=(SONIC_AGENT,), spawn=None):
    """Bare ``InstanceManager`` (no constructor) wired with ONLY what the
    facade reads: ``config`` and the ``spawn_instance`` ATTRIBUTE.

    ``spawn_instance`` is set as an instance attribute post-``__new__`` and
    NO ``_lifecycle_service`` exists — so any test here that passes proves
    the facade called the ATTRIBUTE (a ``_lifecycle_service`` call would
    AttributeError on the bare instance).
    """
    manager = InstanceManager.__new__(InstanceManager)
    manager.config = SimpleNamespace(
        sonic_preflight=SimpleNamespace(enabled=enabled, agents=list(agents)),
    )
    if spawn is None:
        spawn = MagicMock(return_value=("inst-1234", "vision"))
    manager.spawn_instance = spawn
    return manager


async def _drive(manager, **kwargs):
    """Run the facade on the main thread's loop; return (spawn_idents, kwargs_seen).

    ``threading.get_ident()`` inside the coroutine is the LOOP thread; the
    spawn stub records the thread it actually ran on. engage ⇒ different
    ident (to_thread hop); non-engage ⇒ same ident (direct call).
    """
    loop_thread_ident = threading.get_ident()
    kwargs_seen: list[dict] = []
    idents: list[int] = []

    def _spawn(**kw):
        idents.append(threading.get_ident())
        kwargs_seen.append(kw)
        return ("inst-1234", "vision")

    manager.spawn_instance = _spawn
    result = await manager.spawn_instance_async(**kwargs)
    assert result == ("inst-1234", "vision")
    return loop_thread_ident, idents, kwargs_seen


class TestSpawnInstanceAsyncFacade:
    """f1-offloop-route: sonic pre-flight spawns never run on the loop."""

    def test_predicate_engage_runs_spawn_off_loop(self):
        """sonic agent + gate enabled → the sync spawn runs on a WORKER
        thread (asyncio.to_thread default executor), never the loop thread."""
        from daemon import manager as mgr_mod

        manager = _make_manager(enabled=True, agents=(SONIC_AGENT,))
        with patch.object(mgr_mod, "get_registry", return_value=_registry_stub(SONIC_AGENT)):
            loop_ident, idents, seen = asyncio.run(
                _drive(manager, **SPAWN_KWARGS)
            )
        assert idents, "spawn must be called exactly once"
        assert idents[0] != loop_ident, (
            "ENGAGED sonic spawn ran on the loop thread — the off-loop hop "
            "did not happen (defect: sync httpx probe would block the loop)"
        )
        assert seen[0] == SPAWN_KWARGS

    def test_non_sonic_agent_spawns_directly_no_hop(self):
        """Agent outside the configured set → direct call ON the loop
        thread, byte-for-byte today's behavior (no probe, no hop)."""
        from daemon import manager as mgr_mod

        kwargs = dict(SPAWN_KWARGS, agent_id=NON_SONIC_AGENT)
        manager = _make_manager(enabled=True, agents=(SONIC_AGENT,))
        with patch.object(mgr_mod, "get_registry", return_value=_registry_stub(NON_SONIC_AGENT)):
            loop_ident, idents, seen = asyncio.run(_drive(manager, **kwargs))
        assert idents[0] == loop_ident, (
            "non-sonic spawn was hopped to a worker thread — the hot path "
            "must stay on the loop (Gate 0 mirror)"
        )
        assert seen[0] == kwargs

    def test_kill_switch_off_no_hop_and_no_agent_set_probe(self):
        """``sonic_preflight.enabled: false`` → direct call, no hop, and the
        agent-set predicate is NOT consulted (``and`` short-circuit, the
        Gate 0 order: kill-switch FIRST)."""
        from daemon import manager as mgr_mod

        manager = _make_manager(enabled=False, agents=(SONIC_AGENT,))
        agent_set = MagicMock(return_value=True)
        with patch.object(mgr_mod, "get_registry", return_value=_registry_stub(SONIC_AGENT)), \
                patch.object(mgr_mod, "is_preflight_agent", agent_set):
            loop_ident, idents, seen = asyncio.run(_drive(manager, **SPAWN_KWARGS))
        assert idents[0] == loop_ident, (
            "kill-switch-off spawn was hopped to a worker thread — disabled "
            "gate must mean NO probe and NO hop (contract)"
        )
        agent_set.assert_not_called(), (
            "is_preflight_agent consulted despite the kill switch being OFF — "
            "the short-circuit order (kill-switch first) is part of the Gate 0 mirror"
        )
        assert seen[0] == SPAWN_KWARGS

    def test_gate_refusal_propagates_out_of_await_before_build(self):
        """A ``SonicPreflightError`` raised by the (sync) spawn surfaces out
        of the ``await`` unchanged — BEFORE any LLM-config build / row write
        downstream of the gate inside ``spawn_instance`` (ordering is
        preserved by construction: the facade only chooses the thread)."""
        from daemon import manager as mgr_mod

        refusal = SonicPreflightError(
            agent_id=SONIC_AGENT,
            model="vision",
            member="vision",
            provider="proxy.example",
            reason="permission",
            detail="unit-test refusal",
        )
        manager = _make_manager(
            enabled=True,
            agents=(SONIC_AGENT,),
            spawn=MagicMock(side_effect=refusal),
        )
        with patch.object(mgr_mod, "get_registry", return_value=_registry_stub(SONIC_AGENT)):
            with pytest.raises(SonicPreflightError) as excinfo:
                asyncio.run(manager.spawn_instance_async(**SPAWN_KWARGS))
        assert excinfo.value is refusal

    def test_facade_calls_the_spawn_instance_attribute(self):
        """The facade calls the ATTRIBUTE ``self.spawn_instance`` (patchable)
        — never ``_lifecycle_service`` — so existing tests that stub
        ``manager.spawn_instance`` keep their meaning. Proven structurally:
        the bare manager has NO ``_lifecycle_service``; an attribute call is
        the only way this passes. The NAME ``spawn_instance_async`` is a
        contract consumed by the loop-timing pack — pinned here too."""
        from daemon import manager as mgr_mod

        manager = _make_manager(enabled=True, agents=(SONIC_AGENT,))
        assert not hasattr(manager, "_lifecycle_service")
        with patch.object(mgr_mod, "get_registry", return_value=_registry_stub(SONIC_AGENT)):
            result = asyncio.run(manager.spawn_instance_async(**SPAWN_KWARGS))
        assert result == ("inst-1234", "vision")
        manager.spawn_instance.assert_called_once()
        assert manager.spawn_instance.call_args.kwargs == SPAWN_KWARGS
        # The route name is a cross-module contract (timing pack consumes it).
        assert callable(getattr(InstanceManager, "spawn_instance_async"))
        assert asyncio.iscoroutinefunction(InstanceManager.spawn_instance_async)
