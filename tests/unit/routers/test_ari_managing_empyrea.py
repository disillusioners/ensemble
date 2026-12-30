"""Ari-managing-Empyrea READ surface — API-layer tests.

``GET /api/settings/ari-managing-empyrea`` (``daemon/routers/settings.py``)
backed by the env-gated service ``daemon/services/ari_managing_empyrea.py``.

Harness shape: modeled on ``tests/test_daemon_settings_api.py`` — a
FRESH FastAPI app mounting ONLY the settings router under the
production ``/api`` prefix (the ``daemon.api.app`` singleton cannot
take the auth-context injection middleware the scope legs need),
httpx ``ASGITransport`` clients, and the prompts-family
``_AuthInjectionMiddleware`` + ``tests.helpers.auth_fixture.on_auth_config``
idiom for the scope legs. The module DI setters are unwired in fixture
teardown (hygiene, same as the model file) — this surface itself needs
NO DI: the handler reads the environment and nothing else.

Contract pinned here (the wire contract module 2 codes the FE against):

* DEFAULT OFF — env absent ⇒ ``{"enabled": false}``.
* ``1``/``true``/``yes`` (case-insensitive, whitespace-trimmed) ⇒ ON;
  every other explicit value (``0``/``false``/``no``/``off``/
  ``maybe``/``2``/``""``/whitespace-only) ⇒ OFF — fail CLOSED.
* PER-REQUEST read: flipping the env between two calls on the SAME
  app flips the answer — no restart, no cache, no boot snapshot.
* GET-ONLY: PUT/POST/DELETE on the path ⇒ 405; the flag is NOT a
  managed key (no MANAGED_KEYS entry, no DB-override write path —
  ``PUT /api/settings/daemon/ari-managing-empyrea`` ⇒ 404).
* Scope gate, neighbour-consistent with ``GET /api/settings/daemon``:
  auth ON + no ``settings:read`` ⇒ 403; auth ON + ``settings:read``
  ⇒ 200; auth OFF ⇒ 200 (the decorator is inert when auth is OFF —
  the house contract, pinned explicitly).

Env discipline: the flag env var is not in the conftest tracked-env
set, so EVERY test pins it explicitly via monkeypatch (never reads an
ambient value). Fence discipline: zero HOME-derived paths, zero DB
writes, zero live-state writes.
"""

from __future__ import annotations

import os

import httpx
import pytest
import pytest_asyncio
from fastapi import APIRouter, FastAPI
from starlette.middleware.base import BaseHTTPMiddleware

# Module-level per-variable scrub — the ``tests/test_scheduler_api.py``
# precedent. THIS host exports ambient ``ENSEMBLE_AUTH_*`` values (the
# live deployment), and ``AuthConfig`` is a pydantic-settings class
# that reads them at INSTANTIATION (``on_auth_config`` → the auth-on
# app fixture): an ambient ``ENSEMBLE_AUTH_DISCOVERY_URL`` whose origin
# differs from the fixture issuer fails the §6.3 combination matrix and
# wedges every auth-on test at setup. The scrub names ONLY the seven
# variables this host exports (no family glob — ``env -u X_*`` is a
# bash NO-OP; per-variable is the only correct shape).
for _auth_env_name in (
    "ENSEMBLE_AUTH_ENABLED",
    "ENSEMBLE_AUTH_ISSUER",
    "ENSEMBLE_AUTH_DISCOVERY_URL",
    "ENSEMBLE_AUTH_CLIENT_ID",
    "ENSEMBLE_AUTH_CLIENT_SECRET",
    "ENSEMBLE_AUTH_ALLOWED_ORIGINS",
    "ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE",
):
    os.environ.pop(_auth_env_name, None)

from daemon.auth.context import (
    AUTH_METHOD_BEARER,
    AUTH_METHOD_SESSION,
    AuthContext,
)
from daemon.auth.scopes import SCOPE_TAXONOMY
from daemon.routers.settings import router as settings_router
from daemon.services import settings_service
from daemon.services import empress_lovely_care
from daemon.services.ari_managing_empyrea import (
    ENV_VAR,
    is_ari_managing_empyrea_enabled,
)
from daemon.services.settings_service import MANAGED_KEYS
from tests.helpers.auth_fixture import on_auth_config

URL = "/api/settings/ari-managing-empyrea"
MANAGED_KEY_URL = "/api/settings/daemon/ari-managing-empyrea"

FLAG_KEY = "ari-managing-empyrea"


# ────────────────────────────────────────────────────────────────────────────
# Harness (fresh app mounting ONLY the settings router — model-file idiom)
# ────────────────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _hermetic_auth_env(monkeypatch):
    """Keep the file hermetic for the duration of every test.

    The module-level scrub above handles any import-time capture; this
    autouse fixture re-applies the SAME per-variable scrub at test time
    (and restores the process env afterwards via monkeypatch) so a test
    that mutates os.environ cannot leak auth state into its neighbours.
    """
    for _name in (
        "ENSEMBLE_AUTH_ENABLED",
        "ENSEMBLE_AUTH_ISSUER",
        "ENSEMBLE_AUTH_DISCOVERY_URL",
        "ENSEMBLE_AUTH_CLIENT_ID",
        "ENSEMBLE_AUTH_CLIENT_SECRET",
        "ENSEMBLE_AUTH_ALLOWED_ORIGINS",
        "ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE",
    ):
        monkeypatch.delenv(_name, raising=False)


@pytest.fixture(autouse=True)
def _reset_empress_lovely_care(monkeypatch):
    """F3 — the Empress_Lovely_Care flag's module state leaks across tests.

    The flag is read per consult from an in-process cache; every test in
    this module therefore starts from a cold, unbound cache with the env
    var ABSENT (never an ambient value).
    """
    monkeypatch.delenv(empress_lovely_care.ENV_VAR, raising=False)
    empress_lovely_care.reset_for_tests()
    yield
    empress_lovely_care.reset_for_tests()


class _AuthInjectionMiddleware(BaseHTTPMiddleware):
    """Stamp ``request.state.auth_context`` from the ``X-Test-Role`` header.

    ``session`` → full operator family (SCOPE_TAXONOMY — includes
    ``settings:read``); ``bearer:<csv>`` → exactly the listed scopes;
    anything else → an authenticated context with ZERO scopes (the
    403-without case — never a missing context, which would conflate
    with auth-off).
    """

    async def dispatch(self, request, call_next):
        role = request.headers.get("X-Test-Role", "session")
        if role == "session":
            ctx = AuthContext(
                subject="operator-cli",
                scopes=set(SCOPE_TAXONOMY),
                auth_method=AUTH_METHOD_SESSION,
                expires_at="2099-01-01T00:00:00+00:00",
                meta={},
            )
        elif role.startswith("bearer:"):
            granted = {s for s in role[len("bearer:"):].split(",") if s}
            ctx = AuthContext(
                subject="machine-1",
                scopes=granted,
                auth_method=AUTH_METHOD_BEARER,
                expires_at="2099-01-01T00:00:00+00:00",
                meta={},
            )
        else:
            ctx = AuthContext(
                subject="operator-cli",
                scopes=set(),
                auth_method=AUTH_METHOD_SESSION,
                expires_at="2099-01-01T00:00:00+00:00",
                meta={},
            )
        request.state.auth_context = ctx
        return await call_next(request)


def _build_app(*, auth_on: bool) -> FastAPI:
    application = FastAPI()
    api = APIRouter(prefix="/api")
    api.include_router(settings_router)
    application.include_router(api)
    if auth_on:
        application.state.auth_config = on_auth_config()
        application.add_middleware(_AuthInjectionMiddleware)
    return application


def _reset_di() -> None:
    """Unwire BOTH settings-router module globals (service + snapshot).

    Hygiene only — this surface reads no DI state — but keeping the
    model-file teardown discipline guarantees a later test in the same
    worker never inherits a wired service from another surface's test.
    """
    from daemon.routers import settings as routers_settings

    routers_settings._settings_service = None
    settings_service._resolution_snapshot = None


@pytest.fixture
def app_off():
    """Auth-OFF app (no auth_config → scope gates inert)."""
    application = _build_app(auth_on=False)
    try:
        yield application
    finally:
        _reset_di()


@pytest.fixture
def app_on():
    """Auth-ON app (auth_config set + context-injection middleware)."""
    application = _build_app(auth_on=True)
    try:
        yield application
    finally:
        _reset_di()


@pytest_asyncio.fixture
async def client_off(app_off):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_off), base_url="http://test"
    ) as ac:
        yield ac


@pytest_asyncio.fixture
async def client_on(app_on):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_on), base_url="http://test"
    ) as ac:
        yield ac


# ────────────────────────────────────────────────────────────────────────────
# 1. Default OFF — env absent
# ────────────────────────────────────────────────────────────────────────────


class TestDefaultOff:
    @pytest.mark.asyncio
    async def test_env_absent_returns_enabled_false(self, client_off, monkeypatch):
        monkeypatch.delenv(ENV_VAR, raising=False)
        resp = await client_off.get(URL)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        # Wire contract: EXACTLY two fields — the capability flag + the
        # additive Empress_Lovely_Care status (the flag is OFF with the env
        # absent).
        assert set(body.keys()) == {"enabled", "empress_lovely_care"}
        assert body["enabled"] is False
        assert set(body["empress_lovely_care"].keys()) == {"enabled", "source"}
        assert body["empress_lovely_care"]["enabled"] is False

    def test_service_absent_is_false(self, monkeypatch):
        monkeypatch.delenv(ENV_VAR, raising=False)
        assert is_ari_managing_empyrea_enabled() is False


# ────────────────────────────────────────────────────────────────────────────
# 2. Explicit ON — the truthy vocabulary, case-insensitive + trimmed
# ────────────────────────────────────────────────────────────────────────────


class TestExplicitOn:
    @pytest.mark.parametrize("value", ["1", "true", "yes"])
    @pytest.mark.asyncio
    async def test_truthy_values_enabled_true(self, client_off, monkeypatch, value):
        monkeypatch.setenv(ENV_VAR, value)
        resp = await client_off.get(URL)
        assert resp.status_code == 200, resp.text
        assert resp.json()["enabled"] is True

    @pytest.mark.parametrize(
        "value", ["TRUE", "True", "YES", "Yes", " 1 ", " true ", "\tyes\n"]
    )
    def test_case_insensitive_whitespace_trimmed_service(
        self, monkeypatch, value
    ):
        monkeypatch.setenv(ENV_VAR, value)
        assert is_ari_managing_empyrea_enabled() is True


# ────────────────────────────────────────────────────────────────────────────
# 3. Explicit OFF / garbage — fail CLOSED to off
# ────────────────────────────────────────────────────────────────────────────


class TestExplicitOffFailClosed:
    @pytest.mark.parametrize(
        "value", ["0", "false", "no", "off", "maybe", "2", "", "   "]
    )
    @pytest.mark.asyncio
    async def test_non_truthy_values_enabled_false(
        self, client_off, monkeypatch, value
    ):
        monkeypatch.setenv(ENV_VAR, value)
        resp = await client_off.get(URL)
        assert resp.status_code == 200, resp.text
        assert resp.json()["enabled"] is False

    @pytest.mark.parametrize(
        "value", ["ture", "on", "enabled", "0 ", "False", "NO", "\t", "\n"]
    )
    def test_garbage_values_fail_closed_service(self, monkeypatch, value):
        monkeypatch.setenv(ENV_VAR, value)
        assert is_ari_managing_empyrea_enabled() is False


# ────────────────────────────────────────────────────────────────────────────
# 4. PER-REQUEST read — flip between two calls on the SAME app
# ────────────────────────────────────────────────────────────────────────────


class TestPerRequestRead:
    @pytest.mark.asyncio
    async def test_flip_between_calls_needs_no_restart(
        self, client_off, monkeypatch
    ):
        monkeypatch.delenv(ENV_VAR, raising=False)
        first = await client_off.get(URL)
        assert first.json()["enabled"] is False

        # Flip ON between calls — no restart, no cache, no boot snapshot.
        monkeypatch.setenv(ENV_VAR, "1")
        second = await client_off.get(URL)
        assert second.json()["enabled"] is True

        # Flip to an explicit garbage value — fails closed on the spot.
        monkeypatch.setenv(ENV_VAR, "garbage")
        third = await client_off.get(URL)
        assert third.json()["enabled"] is False

        # Flip OFF again (unset) — back to default.
        monkeypatch.delenv(ENV_VAR, raising=False)
        fourth = await client_off.get(URL)
        assert fourth.json()["enabled"] is False

    @pytest.mark.asyncio
    async def test_flip_is_visible_on_auth_on_app_too(self, client_on, monkeypatch):
        monkeypatch.setenv(ENV_VAR, "yes")
        on_resp = await client_on.get(
            URL, headers={"X-Test-Role": "bearer:settings:read"}
        )
        assert on_resp.json()["enabled"] is True
        monkeypatch.delenv(ENV_VAR, raising=False)
        off_resp = await client_on.get(
            URL, headers={"X-Test-Role": "bearer:settings:read"}
        )
        assert off_resp.json()["enabled"] is False


# ────────────────────────────────────────────────────────────────────────────
# 5. The flag CANNOT be flipped through any API
# ────────────────────────────────────────────────────────────────────────────


class TestNoApiWritePath:
    @pytest.mark.asyncio
    async def test_put_post_delete_on_flag_path_405(self, client_off, monkeypatch):
        monkeypatch.setenv(ENV_VAR, "1")
        assert (await client_off.put(URL, json={"enabled": False})).status_code == 405
        assert (await client_off.post(URL, json={"enabled": False})).status_code == 405
        assert (await client_off.delete(URL)).status_code == 405
        # The env was ON the whole time — no write path mutated it.
        still = await client_off.get(URL)
        assert still.json()["enabled"] is True

    def test_flag_is_not_a_managed_key(self):
        assert FLAG_KEY not in MANAGED_KEYS
        assert "ari_managing_empyrea" not in MANAGED_KEYS
        # No managed-key spec references the flag under ANY registry field.
        for spec in MANAGED_KEYS.values():
            dumped = repr(spec)
            assert ENV_VAR not in dumped, f"managed key {spec.key} references {ENV_VAR}"

    @pytest.mark.asyncio
    async def test_put_managed_key_path_404_unknown_key(
        self, client_off, monkeypatch
    ):
        monkeypatch.delenv(ENV_VAR, raising=False)
        resp = await client_off.put(
            MANAGED_KEY_URL, json={"value": "true"}
        )
        assert resp.status_code == 404, resp.text
        assert "Unknown managed setting key" in resp.text

    @pytest.mark.asyncio
    async def test_delete_managed_key_path_404_unknown_key(
        self, client_off, monkeypatch
    ):
        monkeypatch.delenv(ENV_VAR, raising=False)
        resp = await client_off.delete(MANAGED_KEY_URL)
        assert resp.status_code == 404, resp.text


# ────────────────────────────────────────────────────────────────────────────
# 6. Scope gate — neighbour-consistent with GET /api/settings/daemon
# ────────────────────────────────────────────────────────────────────────────


class TestScopeGate:
    @pytest.mark.asyncio
    async def test_auth_on_without_scope_403(self, client_on, monkeypatch):
        monkeypatch.delenv(ENV_VAR, raising=False)
        resp = await client_on.get(URL, headers={"X-Test-Role": "nobody"})
        assert resp.status_code == 403, resp.text
        assert resp.json()["detail"]["error"] == "SCOPE_INSUFFICIENT"
        assert resp.json()["detail"]["required"] == ["settings:read"]

    @pytest.mark.asyncio
    async def test_auth_on_with_settings_read_200(self, client_on, monkeypatch):
        monkeypatch.setenv(ENV_VAR, "true")
        resp = await client_on.get(
            URL, headers={"X-Test-Role": "bearer:settings:read"}
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["enabled"] is True

    @pytest.mark.asyncio
    async def test_auth_on_with_full_operator_session_200(
        self, client_on, monkeypatch
    ):
        monkeypatch.delenv(ENV_VAR, raising=False)
        resp = await client_on.get(URL, headers={"X-Test-Role": "session"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["enabled"] is False

    @pytest.mark.asyncio
    async def test_auth_off_200_decorator_inert(self, app_off, client_off, monkeypatch):
        # Auth OFF ⇒ no auth_config on app.state ⇒ the dependency passes
        # WITHOUT consulting any context (the T4.4 house contract).
        monkeypatch.delenv(ENV_VAR, raising=False)
        assert getattr(app_off.state, "auth_config", None) is None
        resp = await client_off.get(URL)
        assert resp.status_code == 200, resp.text
        assert resp.json()["enabled"] is False


# ────────────────────────────────────────────────────────────────────────────
# 7. GET-ONLY — the registered route exposes ONLY the GET method
# ────────────────────────────────────────────────────────────────────────────


class TestGetOnlyRoute:
    def test_registered_route_exposes_only_get(self, app_off):
        matching = [
            r for r in app_off.routes if getattr(r, "path", "") == URL
        ]
        assert len(matching) == 1, f"expected exactly one route at {URL}"
        route = matching[0]
        assert route.methods == {"GET"}, (
            f"GET-ONLY contract violated: {route.methods}"
        )
        assert not route.methods & {"PUT", "POST", "DELETE", "PATCH"}

    def test_no_write_route_exists_anywhere_on_the_flag_path(self):
        # Sweep the REAL router object (not just the fresh app): no
        # route anywhere in the settings router registers a write method
        # against the flag path.
        write_hits = [
            r
            for r in settings_router.routes
            if getattr(r, "path", "").endswith("/ari-managing-empyrea")
            and getattr(r, "methods", set()) - {"GET"}
        ]
        assert write_hits == []
