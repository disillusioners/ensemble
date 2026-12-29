"""Empress_Lovely_Care — the AUTH-OFF DB-ARM refusal (the operator-only fence).

``PUT /api/settings/daemon/empress_lovely_care.enabled`` arms the flag over the
DB tier. With auth OFF there is no authenticated subject, so the ARM is
REFUSED with a typed 403 (``EMPRESS_LOVELY_CARE_AUTH_OFF_REFUSED``): under
auth-off the env file (``Empress_Lovely_Care=true``) is the ONLY arm path.

Contract under test:

* auth OFF + ARM (``{"value": true}``) ⇒ 403, the typed detail code,
  the key named, and the service NEVER called;
* auth OFF + DISARM (``{"value": false}``) ⇒ 200 and the write lands;
* auth OFF + DELETE ⇒ 200 and the clear lands;
* auth ON + ARM ⇒ 200 and the write lands WITH the authenticated
  subject as ``updated_by``.

Harness shape: the ``tests/test_daemon_settings_api.py`` idiom — a FRESH
FastAPI app mounting ONLY the settings router under the production
``/api`` prefix, httpx ``ASGITransport`` clients, and the prompts-family
``_AuthInjectionMiddleware`` + ``tests.helpers.auth_fixture.on_auth_config``
for the auth-on legs.

``parse_and_validate`` stays REAL (the real ``MANAGED_KEYS`` entry is
the validator) — only the persistence is a recording stand-in, because
this file observes the WRITE PATH, not the storage.

Fence discipline: no DB at all (the fake service), no HOME-derived paths,
no daemon boot.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import APIRouter, FastAPI
from starlette.middleware.base import BaseHTTPMiddleware

from daemon.auth.context import (
    AUTH_METHOD_BEARER,
    AUTH_METHOD_SESSION,
    AuthContext,
)
from daemon.auth.scopes import SCOPE_TAXONOMY
from daemon.routers import settings as routers_settings
from daemon.routers.settings import router as daemon_settings_router
from daemon.services.empress_lovely_care import MANAGED_KEY
from tests.helpers.auth_fixture import on_auth_config

KEY = MANAGED_KEY
URL = f"/api/settings/daemon/{KEY}"

AUTH_SUBJECT = "operator-cli"


class _AuthInjectionMiddleware(BaseHTTPMiddleware):
    """Stamp ``request.state.auth_context`` from the ``X-Test-Role`` header.

    ``session`` → the full operator family (SCOPE_TAXONOMY — includes
    ``settings:write``); anything else → an authenticated context with
    ZERO scopes.
    """

    async def dispatch(self, request, call_next):
        role = request.headers.get("X-Test-Role", "session")
        if role == "session":
            ctx = AuthContext(
                subject=AUTH_SUBJECT,
                scopes=set(SCOPE_TAXONOMY),
                auth_method=AUTH_METHOD_SESSION,
                expires_at="2099-01-01T00:00:00+00:00",
                meta={},
            )
        else:
            ctx = AuthContext(
                subject="machine-1",
                scopes=set(),
                auth_method=AUTH_METHOD_BEARER,
                expires_at="2099-01-01T00:00:00+00:00",
                meta={},
            )
        request.state.auth_context = ctx
        return await call_next(request)


class _RecordingService:
    """A recording stand-in for the runtime SettingsService.

    The persistence is fake (this file observes the WRITE PATH); the
    validation is REAL (the router validates against the registry).
    """

    def __init__(self) -> None:
        self.set_calls: list[tuple[str, Any, str | None]] = []
        self.clear_calls: list[str] = []
        self._overrides: dict[str, Any] = {}

    def get_overrides(self) -> dict[str, Any]:
        return dict(self._overrides)

    def set_override(
        self, key: str, value: Any, updated_by: str | None = None
    ) -> None:
        self.set_calls.append((key, value, updated_by))
        self._overrides[key] = value

    def clear_override(self, key: str) -> bool:
        self.clear_calls.append(key)
        existed = key in self._overrides
        self._overrides.pop(key, None)
        return existed


def _build_app(*, auth_on: bool) -> FastAPI:
    application = FastAPI()
    api = APIRouter(prefix="/api")
    api.include_router(daemon_settings_router)
    application.include_router(api)
    if auth_on:
        application.state.auth_config = on_auth_config()
        application.add_middleware(_AuthInjectionMiddleware)
    return application


def _reset_di() -> None:
    routers_settings._settings_service = None
    routers_settings.set_settings_resolution_snapshot({})


def _wire(service: Any) -> None:
    routers_settings.set_settings_service(service)
    routers_settings.set_settings_resolution_snapshot(
        {
            KEY: {
                "default": False,
                "env_value": None,
                "yaml_value": None,
                "applied_value": False,
            }
        }
    )


@pytest.fixture
def service() -> _RecordingService:
    return _RecordingService()


@pytest.fixture
def app_off(service: _RecordingService):
    application = _build_app(auth_on=False)
    _wire(service)
    try:
        yield application
    finally:
        _reset_di()


@pytest.fixture
def app_on(service: _RecordingService):
    application = _build_app(auth_on=True)
    _wire(service)
    try:
        yield application
    finally:
        _reset_di()


@pytest_asyncio.fixture
async def client_off(app_off, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("Empress_Lovely_Care", raising=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_off), base_url="http://test"
    ) as ac:
        yield ac


@pytest_asyncio.fixture
async def client_on(app_on, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("Empress_Lovely_Care", raising=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_on), base_url="http://test"
    ) as ac:
        yield ac


class TestAuthOffArmRefused:
    @pytest.mark.asyncio
    async def test_arm_under_auth_off_is_refused(
        self, client_off, service: _RecordingService
    ) -> None:
        resp = await client_off.put(URL, json={"value": True})
        assert resp.status_code == 403, resp.text
        detail = resp.json()["detail"]
        assert detail["code"] == "EMPRESS_LOVELY_CARE_AUTH_OFF_REFUSED"
        assert detail["key"] == "empress_lovely_care.enabled"
        assert "auth ON" in detail["message"]
        # The service was NEVER touched.
        assert service.set_calls == []
        assert service.clear_calls == []

    @pytest.mark.asyncio
    async def test_disarm_under_auth_off_is_allowed(
        self, client_off, service: _RecordingService
    ) -> None:
        """DISARM stays allowed under auth-off — only the ARM is refused."""
        resp = await client_off.put(URL, json={"value": False})
        assert resp.status_code == 200, resp.text
        assert service.set_calls == [(KEY, False, None)]

    @pytest.mark.asyncio
    async def test_delete_under_auth_off_is_allowed(
        self, client_off, service: _RecordingService
    ) -> None:
        resp = await client_off.delete(URL)
        assert resp.status_code == 200, resp.text
        assert service.clear_calls == [KEY]
        assert service.set_calls == []


class TestAuthOnArmAllowed:
    @pytest.mark.asyncio
    async def test_arm_under_auth_on_is_allowed(
        self, client_on, service: _RecordingService
    ) -> None:
        resp = await client_on.put(URL, json={"value": True})
        assert resp.status_code == 200, resp.text
        assert service.set_calls == [(KEY, True, AUTH_SUBJECT)]

    @pytest.mark.asyncio
    async def test_arm_with_a_non_bool_value_is_a_validation_error(
        self, client_on, service: _RecordingService
    ) -> None:
        """The registry validator is REAL: a non-bool value never reaches
        the write."""
        resp = await client_on.put(URL, json={"value": "maybe"})
        assert resp.status_code == 422, resp.text
        assert service.set_calls == []
