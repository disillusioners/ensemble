"""Unit tests for ``DELETE /api/instances/{instance_id}`` outcome reporting.

Covers the ari-m4-terminate contract: the soft path reports the TRUE
per-node outcome (``terminated`` / ``terminated_ids`` / ``skipped_ids``)
instead of an unconditional ``{"terminated": True}``.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from daemon.routers.instances import router as instances_router


# ---------------------------------------------------------------------------
# Router-level (mock manager) — HTTP shape
# ---------------------------------------------------------------------------


@pytest.fixture
def router_app():
    app = FastAPI()
    app.include_router(instances_router, prefix="/api")
    return app


@pytest.fixture
def router_client(router_app):
    return TestClient(router_app)


def _install_manager(app, manager):
    app.state.manager = manager
    return TestClient(app)


def _make_manager(*, skipped=False, instance_id="inst-1", descendant_id=None):
    manager = MagicMock()
    manager.is_write_paused = False

    async def _get_instance(iid):
        return SimpleNamespace(instance_id=iid)

    manager.get_instance = _get_instance

    if skipped:
        outcome = {
            "terminated": False,
            "terminated_ids": [descendant_id] if descendant_id else [],
            "skipped_ids": [instance_id],
        }
    else:
        outcome = {
            "terminated": True,
            "terminated_ids": [instance_id],
            "skipped_ids": [],
        }

    svc = MagicMock()
    svc.terminate_instance_with_outcome = AsyncMock(return_value=outcome)
    manager._lifecycle_service = svc

    # hard-delete path
    manager.hard_delete_instance = AsyncMock(
        return_value={
            "root_instance_id": instance_id,
            "tree_ids": [instance_id],
            "counts": {"instances": 1},
        }
    )
    return manager, outcome


def test_soft_path_skipped_instance_reports_false(router_app):
    manager, outcome = _make_manager(skipped=True, instance_id="err-inst")
    client = _install_manager(router_app, manager)
    resp = client.delete("/api/instances/err-inst")
    assert resp.status_code == 200
    body = resp.json()
    assert body["terminated"] is False
    assert "err-inst" in body["skipped_ids"]


def test_soft_path_live_instance_reports_true(router_app):
    manager, outcome = _make_manager(skipped=False, instance_id="live-inst")
    client = _install_manager(router_app, manager)
    resp = client.delete("/api/instances/live-inst")
    assert resp.status_code == 200
    body = resp.json()
    assert body["terminated"] is True
    assert "live-inst" in body["terminated_ids"]


def test_soft_path_skipped_root_live_descendant_terminated(router_app):
    manager, _ = _make_manager(
        skipped=True, instance_id="root-inst", descendant_id="child-inst"
    )
    client = _install_manager(router_app, manager)
    resp = client.delete("/api/instances/root-inst")
    assert resp.status_code == 200
    body = resp.json()
    assert "child-inst" in body["terminated_ids"]


def test_hard_delete_path_rich_payload_unchanged(router_app):
    manager, _ = _make_manager(instance_id="hd-inst")
    client = _install_manager(router_app, manager)
    resp = client.delete("/api/instances/hd-inst?hard_delete=true")
    assert resp.status_code == 200
    body = resp.json()
    assert body["terminated"] is True
    assert body["hard_deleted"] is True
    assert "root_instance_id" in body
    assert "tree_ids" in body
    assert "db_counts" in body


def test_404_contract(router_app):
    manager = MagicMock()
    manager.is_write_paused = False

    async def _get(iid):
        raise KeyError(iid)

    manager.get_instance = _get
    manager._lifecycle_service = MagicMock()
    client = _install_manager(router_app, manager)
    resp = client.delete("/api/instances/nope")
    assert resp.status_code == 404


def test_write_paused_503(router_app):
    manager = MagicMock()
    manager.is_write_paused = True

    async def _get(iid):
        return SimpleNamespace(instance_id=iid)

    manager.get_instance = _get
    manager._lifecycle_service = MagicMock()
    client = _install_manager(router_app, manager)
    resp = client.delete("/api/instances/x")
    assert resp.status_code == 503
