"""Seam E / E-1 — stale-task caller opts out of root terminalization."""

from __future__ import annotations

import inspect
from unittest.mock import MagicMock, patch

import pytest

from daemon.manager import InstanceManager


def test_stale_task_call_site_carries_explicit_kwarg():
    import daemon.manager as m
    src = inspect.getsource(m.InstanceManager._on_stale_task_permanent_failure)
    assert "root_failure_status=None" in src


def test_stale_task_root_opt_out():
    # Build a minimal manager instance bypassing __init__ heavy lifting
    mgr = InstanceManager.__new__(InstanceManager)
    mgr._error_reporting_service = MagicMock()
    root_inst = MagicMock()
    root_inst.parent_id = None
    mgr._instance_repository = MagicMock()
    mgr._instance_repository.get.return_value = root_inst
    # recording fake
    recorded = {}
    async def fake_send(instance_id, error, error_type="execution_error", message_id=None, root_failure_status=None):
        recorded["root_failure_status"] = root_failure_status
        recorded["instance_id"] = instance_id
    mgr._error_reporting_service._send_error_report = fake_send
    # wedge hook
    mgr._process_child_completion_and_notify_parent = MagicMock()

    # patch MainLoopBridge.run_async_no_wait to call synchronously
    with patch("daemon.services.main_loop_bridge.MainLoopBridge.run_async_no_wait") as runasync:
        def _run(coro):
            import asyncio
            asyncio.get_event_loop().run_until_complete(coro) if False else None
            # execute coroutine
            try:
                loop = asyncio.new_event_loop()
                loop.run_until_complete(coro)
                loop.close()
            except Exception:
                pass
        runasync.side_effect = lambda coro: _run(coro)
        mgr._on_stale_task_permanent_failure("inst-root", "err", "msg-1")
    assert recorded.get("root_failure_status") is None
