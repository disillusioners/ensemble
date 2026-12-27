"""Dormancy smoke tests (re-derived)."""
from __future__ import annotations

import pytest

from daemon.services.futurer_sweep.sweep import run_tick


@pytest.mark.asyncio
async def test_run_tick_callable():
    from unittest.mock import MagicMock
    mgr = MagicMock()
    mgr._engine = None
    mgr.engine = None
    mgr.board_service = None
    mgr.job_queue_service = None
    mgr._job_queue_service = None
    mgr.project_id = None
    status = await run_tick(mgr)
    assert status.status in ("UNARMED", "TICK_ERROR")
