"""F2 — the daemon-settings HTTP surface on SYSTEM-LOCKED keys.

The lock lives in the SERVICE (``SettingsService.set_override`` /
``clear_override`` raise the typed ``SystemSettingReadOnlyError``), but an
operator-facing HTTP caller must receive a TYPED 4xx, not the global
handler's 500.  These pins drive the REAL ``daemon/routers/settings.py``
routes through a FastAPI app (the ``tests/test_daemon_settings_api.py``
fixture idiom) with a temp-SQLite-backed ``SettingsService`` wired into the
router's module DI:

* PUT  /api/settings/daemon/{locked}  → 403 ``{"code":
  "SYSTEM_SETTING_READ_ONLY", "key": …, "message": …}`` and NO row written;
* DELETE /api/settings/daemon/{locked} → the same typed 403;
* an UNLOCKED key still answers 200 on both verbs (control).

SAFETY FENCE: temp-SQLite under ``tmp_path`` only; no live DB, no daemon.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import APIRouter, FastAPI
from sqlalchemy import create_engine
from sqlmodel import Session, SQLModel

from daemon.models.app_settings import AppSetting
from daemon.routers import settings as routers_settings
from daemon.routers.settings import router as daemon_settings_router
from daemon.services import settings_service
from daemon.services.settings_service import MANAGED_KEYS, SettingsService

LOCKED_KEY = "limits.disk_watchdog_cap_ratio"
UNLOCKED_KEY = "limits.llm_concurrency"
URL = "/api/settings/daemon"


def _build_app() -> FastAPI:
    application = FastAPI()
    api = APIRouter(prefix="/api")
    api.include_router(daemon_settings_router)
    application.include_router(api)
    return application


def _reset_di() -> None:
    routers_settings._settings_service = None
    settings_service._resolution_snapshot = None


def _wire(engine) -> None:
    snapshot: dict[str, dict[str, Any]] = {
        key: {
            "default": spec.default,
            "env_value": None,
            "yaml_value": None,
            "applied_value": spec.default,
        }
        for key, spec in MANAGED_KEYS.items()
    }
    routers_settings.set_settings_service(SettingsService(engine))
    routers_settings.set_settings_resolution_snapshot(snapshot)


@pytest.fixture
def settings_engine(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/settings_locked.db")
    SQLModel.metadata.create_all(engine, tables=[AppSetting.__table__])
    try:
        yield engine
    finally:
        engine.dispose()


@pytest_asyncio.fixture
async def client(settings_engine, monkeypatch):
    for env_var in (
        "LIMITS_DISK_WATCHDOG_CAP_RATIO",
        "LIMITS_DISK_WATCHDOG_MOUNT",
        "LIMITS_LLM_CONCURRENCY",
    ):
        monkeypatch.delenv(env_var, raising=False)
    _wire(settings_engine)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=_build_app()),
            base_url="http://test",
        ) as ac:
            yield ac
    finally:
        _reset_di()


def _read_row(engine, key: str) -> AppSetting | None:
    with Session(engine) as session:
        return session.get(AppSetting, key)


@pytest.mark.asyncio
async def test_put_locked_key_is_a_typed_403(client, settings_engine):
    resp = await client.put(f"{URL}/{LOCKED_KEY}", json={"value": 0.5})
    assert resp.status_code == 403, resp.text
    detail = resp.json()["detail"]
    assert detail["code"] == "SYSTEM_SETTING_READ_ONLY"
    assert detail["key"] == LOCKED_KEY
    assert "SYSTEM_SETTING_READ_ONLY" in detail["message"]
    # The write never landed.
    assert _read_row(settings_engine, LOCKED_KEY) is None


@pytest.mark.asyncio
async def test_delete_locked_key_is_a_typed_403(client, settings_engine):
    resp = await client.delete(f"{URL}/{LOCKED_KEY}")
    assert resp.status_code == 403, resp.text
    detail = resp.json()["detail"]
    assert detail["code"] == "SYSTEM_SETTING_READ_ONLY"
    assert detail["key"] == LOCKED_KEY


@pytest.mark.asyncio
async def test_unlocked_key_still_writes_and_clears(client, settings_engine):
    resp = await client.put(f"{URL}/{UNLOCKED_KEY}", json={"value": 6})
    assert resp.status_code == 200, resp.text
    assert resp.json()["source"] == "db"
    assert _read_row(settings_engine, UNLOCKED_KEY) is not None

    cleared = await client.delete(f"{URL}/{UNLOCKED_KEY}")
    assert cleared.status_code == 200, cleared.text
    assert _read_row(settings_engine, UNLOCKED_KEY) is None


# ── FIX-8: the READ surface carries the lock indicator ─────────────────


@pytest.mark.asyncio
async def test_get_list_carries_the_lock_indicator(client):
    resp = await client.get(URL)
    assert resp.status_code == 200, resp.text
    by_key = {e["key"]: e for e in resp.json()["settings"]}
    locked = by_key[LOCKED_KEY]
    assert locked["locked"] is True
    assert locked["writable"] is False
    unlocked = by_key[UNLOCKED_KEY]
    assert unlocked["locked"] is False
    assert unlocked["writable"] is True


@pytest.mark.asyncio
async def test_every_entry_carries_a_consistent_lock_indicator(client):
    """Per-key projection end to end: the lock set is EXACTLY the
    ``limits.disk_watchdog_*`` namespace, and ``writable`` is its inverse."""
    from daemon.services.system_locked_settings import SYSTEM_LOCKED_KEYS

    resp = await client.get(URL)
    assert resp.status_code == 200, resp.text
    entries = resp.json()["settings"]
    assert entries, "the registry is never empty"
    for entry in entries:
        expected_locked = entry["key"] in SYSTEM_LOCKED_KEYS
        assert entry["locked"] is expected_locked, entry["key"]
        assert entry["writable"] is (not expected_locked), entry["key"]
    # The disk-watchdog mount key (the motivating lane) IS locked.
    mount = next(e for e in entries if e["key"] == "limits.disk_watchdog_mount")
    assert mount["locked"] is True and mount["writable"] is False
