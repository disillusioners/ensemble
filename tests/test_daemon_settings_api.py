"""db-backed-settings Phase 4 (t3) — daemon settings API layer.

FastAPI tests for GET/PUT/DELETE ``/api/settings/daemon[/{key}]``
(``daemon/routers/settings.py``) wired through the router's module DI
(``set_settings_service`` + ``set_settings_resolution_snapshot``) with a
temp-SQLite-backed ``SettingsService``.

Fixture shape: modeled on the ``tests/test_scheduler_api.py:22-143``
app/client idiom, with two adaptations documented here as deviations
from the phase-4 plan text:

* the app fixture builds a FRESH FastAPI app mounting ONLY the settings
  router under the production ``/api`` prefix (``daemon/api.py:3928``),
  instead of reusing the ``daemon.api.app`` singleton — the singleton's
  middleware stack is built lazily on first request and cannot take the
  auth-context injection middleware the scope-gate cases require (the
  ``tests/test_prompts_router.py:383-408`` precedent builds fresh
  sub-apps for exactly this reason; no manager is needed on this
  surface — the DI is the only wiring).
* the auth-on fixture is the prompts-family ``_AuthInjectionMiddleware``
  idiom (``tests/test_prompts_router.py:327-381``) +
  ``tests.helpers.auth_fixture.on_auth_config`` — scope gates are inert
  when auth is OFF, so the 403/200 matrix NEEDS auth-on.

Contract under test (frozen in phase-2 t1): GET returns
``DaemonSettingsResponse{settings:[DaemonSettingEntry],
restart_required}`` with ``value`` = boot-applied snapshot truth and
``source`` = LIVE re-resolve (divergence = honest restart-required
reporting); PUT/DELETE return the BARE ``DaemonSettingEntry``; tier
detail fields are OMITTED-when-absent (never nulled) and omitted
ENTIRELY for ``sensitive`` keys.

Fence discipline: all temp state under ``tmp_path``; zero HOME-derived
paths. Env discipline: ``LIMITS_LLM_CONCURRENCY`` is not in the
conftest tracked-env set, so every tier test pins it explicitly via
monkeypatch.
"""

from __future__ import annotations

import ast
import logging
from collections import Counter
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import APIRouter, FastAPI
from sqlalchemy import create_engine
from sqlmodel import Session, SQLModel
from starlette.middleware.base import BaseHTTPMiddleware

from daemon.auth.context import (
    AUTH_METHOD_BEARER,
    AUTH_METHOD_SESSION,
    AuthContext,
)
from daemon.auth.scopes import SCOPE_TAXONOMY
from daemon.constants import (
    CHAT_WORKER_POOL_SIZE,
    DISK_WATCHDOG_CAP_RATIO,
    DISK_WATCHDOG_CAUTION_BYTES,
    DISK_WATCHDOG_MOUNT,
    DISK_WATCHDOG_RELAY_RATIO,
    DISK_WATCHDOG_SAMPLE_INTERVAL_S,
    DISK_WATCHDOG_SUSTAIN_S,
    WORKER_POOL_SIZE,
)
from daemon.models.app_settings import AppSetting
from daemon.routers import settings as routers_settings
from daemon.routers.settings import router as daemon_settings_router
from daemon.services import settings_service
from daemon.services.settings_service import MANAGED_KEYS
from tests.helpers.auth_fixture import on_auth_config

KEY = "limits.llm_concurrency"
URL = "/api/settings/daemon"
KEY_URL = f"{URL}/{KEY}"
UNKNOWN_URL = f"{URL}/limits.does_not_exist"

_AUDIT_LOGGER = "daemon.routers.settings"


def _no_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LIMITS_LLM_CONCURRENCY", raising=False)


class _AuthInjectionMiddleware(BaseHTTPMiddleware):
    """Stamp ``request.state.auth_context`` from the ``X-Test-Role`` header.

    ``session`` → full operator family (SCOPE_TAXONOMY — includes both
    settings scopes); ``bearer:<csv>`` → exactly the listed scopes;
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
    api.include_router(daemon_settings_router)
    application.include_router(api)
    if auth_on:
        application.state.auth_config = on_auth_config()
        application.add_middleware(_AuthInjectionMiddleware)
    return application


def _reset_di() -> None:
    """Unwire BOTH module globals (service + snapshot)."""
    routers_settings._settings_service = None
    settings_service._resolution_snapshot = None


def _wire(
    engine,
    *,
    snapshot: dict[str, dict[str, Any]] | None = None,
) -> None:
    if snapshot is None:
        snapshot = {
            KEY: {"default": 10, "env_value": None, "yaml_value": None, "applied_value": 10}
        }
    routers_settings.set_settings_service(settings_service.SettingsService(engine))
    routers_settings.set_settings_resolution_snapshot(snapshot)


def _read_row(engine) -> AppSetting | None:
    with Session(engine) as session:
        return session.get(AppSetting, KEY)


def _install_fake_sensitive_key(
    monkeypatch: pytest.MonkeyPatch,
) -> settings_service.ManagedKeySpec:
    """Register the ``sensitive=True`` fake key for a test.

    Builds the spec AND applies BOTH registry patches — the service
    module's ``MANAGED_KEYS`` and the router's BY-VALUE import of it
    (the endpoint iterates the router's binding) — then returns the
    spec so the test can assert against ``fake.key``.
    """
    fake = settings_service.ManagedKeySpec(
        key="limits.fake_secret",
        config_path="limits.fake_secret",
        env_var="LIMITS_FAKE_SECRET",
        value_type="int",
        default=4,
        ge=1,
        sensitive=True,
        description="fake secret-bearing key (test-only)",
    )
    monkeypatch.setattr(settings_service, "MANAGED_KEYS", {**MANAGED_KEYS, fake.key: fake})
    monkeypatch.setattr(routers_settings, "MANAGED_KEYS", {**MANAGED_KEYS, fake.key: fake})
    return fake


# ────────────────────────────────────────────────────────────────────────────
# Fixtures (scheduler-idiom app/client pairs, auth-off + auth-on variants)
# ────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def settings_engine(tmp_path):
    """Temp-SQLite engine with the app_settings table created."""
    engine = create_engine(f"sqlite:///{tmp_path}/settings_api.db")
    SQLModel.metadata.create_all(engine, tables=[AppSetting.__table__])
    try:
        yield engine
    finally:
        engine.dispose()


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
async def client_off(app_off, settings_engine):
    _wire(settings_engine)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_off), base_url="http://test"
    ) as ac:
        yield ac


@pytest_asyncio.fixture
async def client_on(app_on, settings_engine):
    _wire(settings_engine)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_on), base_url="http://test"
    ) as ac:
        yield ac


# ────────────────────────────────────────────────────────────────────────────
# GET — shape + per-tier correctness + value-vs-source divergence
# ────────────────────────────────────────────────────────────────────────────


class TestGetDaemonSettings:
    @pytest.mark.asyncio
    async def test_get_200_shape(self, client_off, monkeypatch):
        _no_env(monkeypatch)
        resp = await client_off.get(URL)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert set(body.keys()) == {"settings", "restart_required"}
        assert body["restart_required"] is False
        entries = body["settings"]
        # Union merge (origin/latest → feature/resource-cost-control,
        # 2026-10-19): registry-driven entry count + explicit SIX-key
        # membership (a silent drop from either lane is caught). Insertion
        # order — the original ``limits.llm_concurrency`` leads (v1
        # convention; preserved across the union).
        assert len(entries) == len(MANAGED_KEYS)
        keys = [e["key"] for e in entries]
        assert keys[0] == KEY  # insertion order — the original key leads
        # v1 (db-backed-settings) original.
        assert "limits.llm_concurrency" in keys
        # settings-worker-slots lane (latest).
        assert "limits.worker_pool_size" in keys
        assert "limits.chat_worker_pool_size" in keys
        # resource-cost-control O3 (instance-graph cache bounding).
        assert "limits.instance_cache_ttl_hours" in keys
        assert "limits.instance_cache_max_entries" in keys
        # resource-cost-control O2 (chromium render gate).
        assert "limits.chart_render_concurrency" in keys
        entry = entries[0]
        assert entry["key"] == KEY
        assert entry["value"] == 10  # snapshot applied_value (boot truth)
        assert entry["source"] == "default"
        assert entry["default"] == 10
        assert entry["requires_restart"] is True
        assert entry["sensitive"] is False
        assert isinstance(entry["description"], str) and entry["description"]
        # Omitted-when-absent (never nulled): no tier detail keys at all.
        for absent in ("env_value", "yaml_value", "db_override"):
            assert absent not in entry

    @pytest.mark.asyncio
    async def test_get_env_tier(self, client_off, monkeypatch):
        monkeypatch.setenv("LIMITS_LLM_CONCURRENCY", "6")
        resp = await client_off.get(URL)
        assert resp.status_code == 200
        entry = resp.json()["settings"][0]
        assert entry["source"] == "env"
        assert entry["env_value"] == 6
        assert entry["value"] == 10  # boot-applied truth unchanged

    @pytest.mark.asyncio
    async def test_get_yaml_tier(self, client_off, monkeypatch, settings_engine):
        _no_env(monkeypatch)
        _wire(
            settings_engine,
            snapshot={KEY: {"default": 10, "env_value": None, "yaml_value": 9, "applied_value": 9}},
        )
        resp = await client_off.get(URL)
        assert resp.status_code == 200
        entry = resp.json()["settings"][0]
        assert entry["source"] == "yaml"
        assert entry["yaml_value"] == 9

    @pytest.mark.asyncio
    async def test_get_db_tier_with_restart_flag(self, client_off, monkeypatch):
        _no_env(monkeypatch)
        put = await client_off.put(KEY_URL, json={"value": 6})
        assert put.status_code == 200, put.text
        resp = await client_off.get(URL)
        body = resp.json()
        entry = body["settings"][0]
        assert entry["source"] == "db"
        assert entry["db_override"] == 6
        assert body["restart_required"] is True
        # value stays the BOOT-APPLIED truth even with a live db row
        # written post-boot with a different number.
        assert entry["value"] == 10

    @pytest.mark.asyncio
    async def test_get_value_vs_source_divergence_post_delete(
        self, client_off, monkeypatch, settings_engine
    ):
        """THE divergence case: boot applied 20 (snapshot carriage); the
        override is deleted at runtime → value STILL reports the boot-applied
        20 while source live-re-resolves to the new lower tier."""
        _no_env(monkeypatch)
        _wire(
            settings_engine,
            snapshot={KEY: {"default": 10, "env_value": None, "yaml_value": None, "applied_value": 20}},
        )
        put = await client_off.put(KEY_URL, json={"value": 20})
        assert put.status_code == 200
        got = await client_off.get(URL)
        entry = got.json()["settings"][0]
        assert entry["value"] == 20 and entry["source"] == "db"

        deleted = await client_off.delete(KEY_URL)
        assert deleted.status_code == 200
        entry = (await client_off.get(URL)).json()["settings"][0]
        assert entry["value"] == 20  # boot-applied truth carried by the snapshot
        assert entry["source"] == "default"  # live re-resolve fell down the ladder
        assert "db_override" not in entry


# ────────────────────────────────────────────────────────────────────────────
# Scope gates (auth-on fixture)
# ────────────────────────────────────────────────────────────────────────────


class TestScopeGates:
    def test_both_scopes_registered_in_taxonomy(self):
        assert "settings:read" in SCOPE_TAXONOMY
        assert "settings:write" in SCOPE_TAXONOMY

    @pytest.mark.asyncio
    async def test_get_403_without_read_scope_200_with(self, client_on, monkeypatch):
        _no_env(monkeypatch)
        denied = await client_on.get(URL, headers={"X-Test-Role": "empty-scopes"})
        assert denied.status_code == 403
        assert denied.json()["detail"]["error"] == "SCOPE_INSUFFICIENT"
        allowed = await client_on.get(URL, headers={"X-Test-Role": "session"})
        assert allowed.status_code == 200
        # The bearer lane with EXACTLY settings:read also passes.
        bearer = await client_on.get(URL, headers={"X-Test-Role": "bearer:settings:read"})
        assert bearer.status_code == 200

    @pytest.mark.asyncio
    async def test_put_delete_403_without_write_scope(self, client_on, monkeypatch):
        _no_env(monkeypatch)
        put = await client_on.put(KEY_URL, json={"value": 6}, headers={"X-Test-Role": "empty-scopes"})
        assert put.status_code == 403
        delete = await client_on.delete(KEY_URL, headers={"X-Test-Role": "empty-scopes"})
        assert delete.status_code == 403
        # …and pass with exactly settings:write on the bearer lane.
        ok_put = await client_on.put(
            KEY_URL, json={"value": 6}, headers={"X-Test-Role": "bearer:settings:write"}
        )
        assert ok_put.status_code == 200
        ok_delete = await client_on.delete(
            KEY_URL, headers={"X-Test-Role": "bearer:settings:write"}
        )
        assert ok_delete.status_code == 200

    @pytest.mark.asyncio
    async def test_read_scope_does_not_grant_write(self, client_on, monkeypatch):
        _no_env(monkeypatch)
        put = await client_on.put(
            KEY_URL, json={"value": 6}, headers={"X-Test-Role": "bearer:settings:read"}
        )
        assert put.status_code == 403


# ────────────────────────────────────────────────────────────────────────────
# Sensitive masking + v1 pin
# ────────────────────────────────────────────────────────────────────────────


class TestSensitiveMasking:
    @pytest.mark.asyncio
    async def test_sensitive_key_omits_tier_detail_fields(
        self, client_off, monkeypatch, settings_engine
    ):
        """A ``sensitive=True`` registry entry yields a GET payload
        OMITTING env_value/yaml_value/db_override (omitted-not-nulled)
        even when those tiers are POPULATED (env set + db row written)."""
        _no_env(monkeypatch)
        fake = _install_fake_sensitive_key(monkeypatch)
        monkeypatch.setenv("LIMITS_FAKE_SECRET", "9")

        get = await client_off.get(URL)
        assert get.status_code == 200, get.text
        by_key = {e["key"]: e for e in get.json()["settings"]}
        masked = by_key["limits.fake_secret"]
        assert masked["sensitive"] is True
        assert masked["source"] == "env"  # tier NAME still reported…
        for absent in ("env_value", "yaml_value", "db_override"):
            assert absent not in masked  # …but the tier VALUES are omitted

        # Write a db override for the sensitive key via the API…
        put = await client_off.put("/api/settings/daemon/limits.fake_secret", json={"value": 5})
        assert put.status_code == 200, put.text
        assert "db_override" not in put.json()  # masked on the write response too
        # …and the row lands (source=db) with db_override STILL omitted.
        get2 = await client_off.get(URL)
        masked2 = {e["key"]: e for e in get2.json()["settings"]}["limits.fake_secret"]
        assert masked2["source"] == "db"
        for absent in ("env_value", "yaml_value", "db_override"):
            assert absent not in masked2

        # v1 pin: the REAL managed key is sensitive=False and UNMASKED.
        v1 = by_key[KEY]
        assert v1["sensitive"] is False

    @pytest.mark.asyncio
    async def test_put_audit_line_redacts_sensitive_value(
        self, client_off, monkeypatch, settings_engine, caplog
    ):
        """The PUT audit line redacts a SENSITIVE key's value term to
        the literal ``<redacted>`` (grep-able ``value=`` term kept)
        while STILL carrying the subject — the audit-log surface of
        the ``sensitive=True`` tripwire (registry docstring)."""
        _no_env(monkeypatch)
        fake = _install_fake_sensitive_key(monkeypatch)

        with caplog.at_level(logging.INFO, logger=_AUDIT_LOGGER):
            put = await client_off.put(
                "/api/settings/daemon/limits.fake_secret", json={"value": 5}
            )
        assert put.status_code == 200, put.text
        infos = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
        audit = [m for m in infos if "db override set" in m and fake.key in m]
        assert len(audit) == 1
        # Subject still logged; value term present but REDACTED — the
        # raw parsed value never reaches the log line.
        assert "auth-off" in audit[0]
        assert "<redacted>" in audit[0]
        assert "value=5" not in audit[0]

        # Contrast: the NON-sensitive real key keeps the raw value=%r.
        with caplog.at_level(logging.INFO, logger=_AUDIT_LOGGER):
            put2 = await client_off.put(KEY_URL, json={"value": 6})
        assert put2.status_code == 200, put2.text
        infos2 = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
        audit2 = [m for m in infos2 if "db override set" in m and KEY in m]
        assert len(audit2) == 1
        assert "value=6" in audit2[0]

    @pytest.mark.asyncio
    async def test_v1_registry_entry_pins(self):
        spec = MANAGED_KEYS[KEY]
        assert spec.sensitive is False
        assert spec.env_var == "LIMITS_LLM_CONCURRENCY"
        assert spec.default == 10
        assert spec.ge == 1
        assert spec.requires_restart is True

    @pytest.mark.asyncio
    async def test_worker_slot_registry_entry_pins(self):
        """settings-worker-slots (D1/D3): the two new pool keys mirror their
        ``LimitsConfig`` Fields — env_var / default / ge / requires_restart /
        sensitive. ``effective_max`` is REMOVED (D3) — no entry carries it."""
        worker = MANAGED_KEYS["limits.worker_pool_size"]
        assert worker.env_var == "LIMITS_WORKER_POOL_SIZE"
        assert worker.config_path == "limits.worker_pool_size"
        assert worker.value_type == "int"
        assert worker.default == WORKER_POOL_SIZE
        assert worker.ge == 1
        assert worker.requires_restart is True
        assert worker.sensitive is False
        assert not hasattr(worker, "effective_max")

        chat = MANAGED_KEYS["limits.chat_worker_pool_size"]
        assert chat.env_var == "LIMITS_CHAT_WORKER_POOL_SIZE"
        assert chat.config_path == "limits.chat_worker_pool_size"
        assert chat.value_type == "int"
        assert chat.default == CHAT_WORKER_POOL_SIZE
        assert chat.ge == 1
        assert chat.requires_restart is True
        assert chat.sensitive is False
        assert not hasattr(chat, "effective_max")

    @pytest.mark.asyncio
    async def test_two_worker_slot_keys_ladder(
        self, client_off, monkeypatch, settings_engine
    ):
        """F4/row 17 — the two new keys ride the SAME resolver ladder:
        ``limits.worker_pool_size`` DB override beats env; env-only
        ``limits.chat_worker_pool_size`` reports source="env".

        Registry-driven — the generic machinery resolves the new keys with
        ZERO new code (proves the move-together chain constants → Field →
        registry → resolver)."""
        # worker_pool_size: BOTH a DB override AND an env var set → DB wins.
        monkeypatch.setenv("LIMITS_WORKER_POOL_SIZE", "9")
        put = await client_off.put(
            "/api/settings/daemon/limits.worker_pool_size", json={"value": 7}
        )
        assert put.status_code == 200, put.text
        # chat_worker_pool_size: env only → env wins.
        monkeypatch.setenv("LIMITS_CHAT_WORKER_POOL_SIZE", "3")

        body = (await client_off.get(URL)).json()
        by_key = {e["key"]: e for e in body["settings"]}

        worker = by_key["limits.worker_pool_size"]
        assert worker["source"] == "db"
        assert worker["db_override"] == 7
        assert worker["env_value"] == 9  # env present but LOWER tier

        chat = by_key["limits.chat_worker_pool_size"]
        assert chat["source"] == "env"
        assert chat["env_value"] == 3

        assert body["restart_required"] is True  # a db-tier key is set


# ────────────────────────────────────────────────────────────────────────────
# PUT / DELETE
# ────────────────────────────────────────────────────────────────────────────


class TestDiskWatchdogRegistryEntryPins:
    """system-disk-metric-alert (DATA lane) — the FIVE disk-watchdog
    managed keys ride the SAME registry machinery with ZERO new code
    (the metrics-knob / worker-slot precedent: registry entry +
    LimitsConfig Field + constants default, nothing else).

    Pins, in the neighboring style: presence (the KeyError IS the pin),
    env_var / config_path / value_type / default / bounds
    (gt | ge | le) / requires_restart / sensitive — plus the ONE-truth
    chain assert (daemon.constants → LimitsConfig Field default →
    registry default; the constant is canonical, neither site restates
    a literal) and a 422 validation check exercising the mirrored
    exclusive floor (``gt=0``)."""

    _EXPECTED = (
        # key, env_var, value_type, requires_restart
        ("limits.disk_watchdog_mount", "LIMITS_DISK_WATCHDOG_MOUNT", "str", True),
        ("limits.disk_watchdog_cap_ratio", "LIMITS_DISK_WATCHDOG_CAP_RATIO", "float", True),
        ("limits.disk_watchdog_caution_bytes", "LIMITS_DISK_WATCHDOG_CAUTION_BYTES", "int", True),
        ("limits.disk_watchdog_relay_ratio", "LIMITS_DISK_WATCHDOG_RELAY_RATIO", "float", True),
        ("limits.disk_watchdog_sample_interval_s", "LIMITS_DISK_WATCHDOG_SAMPLE_INTERVAL_S", "int", True),
        ("limits.disk_watchdog_sustain_s", "LIMITS_DISK_WATCHDOG_SUSTAIN_S", "int", True),
    )

    def test_disk_watchdog_registry_entry_pins(self):
        for key, env_var, value_type, restart in self._EXPECTED:
            spec = MANAGED_KEYS[key]  # presence — KeyError fails the pin
            assert spec.key == key
            assert spec.env_var == env_var
            assert spec.config_path == key
            assert spec.value_type == value_type
            assert spec.requires_restart is restart
            assert spec.sensitive is False
            assert isinstance(spec.description, str) and spec.description

        mount = MANAGED_KEYS["limits.disk_watchdog_mount"]
        assert mount.default == DISK_WATCHDOG_MOUNT
        assert mount.gt is None and mount.ge is None and mount.le is None

        cap = MANAGED_KEYS["limits.disk_watchdog_cap_ratio"]
        assert cap.default == DISK_WATCHDOG_CAP_RATIO
        assert cap.gt == 0 and cap.le == 1 and cap.ge is None

        caution = MANAGED_KEYS["limits.disk_watchdog_caution_bytes"]
        assert caution.default == DISK_WATCHDOG_CAUTION_BYTES
        assert caution.ge == 0 and caution.gt is None and caution.le is None

        relay = MANAGED_KEYS["limits.disk_watchdog_relay_ratio"]
        assert relay.default == DISK_WATCHDOG_RELAY_RATIO
        assert relay.gt == 0 and relay.le == 1 and relay.ge is None

        interval = MANAGED_KEYS["limits.disk_watchdog_sample_interval_s"]
        assert interval.default == DISK_WATCHDOG_SAMPLE_INTERVAL_S
        assert interval.ge == 10 and interval.le == 300 and interval.gt is None

        sustain = MANAGED_KEYS["limits.disk_watchdog_sustain_s"]
        assert sustain.default == DISK_WATCHDOG_SUSTAIN_S
        assert sustain.ge == 10 and sustain.le == 86400 and sustain.gt is None

    def test_disk_watchdog_chain_one_truth(self):
        """daemon.constants (canonical default) → LimitsConfig Field
        default → MANAGED_KEYS spec default — the SAME constant at all
        three sites (the worker_pool_size chain shape; the metrics-knob
        prose chain note). A restated literal at either downstream site
        is the drifting-truth defect class this pin exists to catch."""
        from daemon.config import LimitsConfig

        chain = {
            "disk_watchdog_mount": DISK_WATCHDOG_MOUNT,
            "disk_watchdog_cap_ratio": DISK_WATCHDOG_CAP_RATIO,
            "disk_watchdog_caution_bytes": DISK_WATCHDOG_CAUTION_BYTES,
            "disk_watchdog_relay_ratio": DISK_WATCHDOG_RELAY_RATIO,
            "disk_watchdog_sample_interval_s": DISK_WATCHDOG_SAMPLE_INTERVAL_S,
            "disk_watchdog_sustain_s": DISK_WATCHDOG_SUSTAIN_S,
        }
        for field_name, constant in chain.items():
            field = LimitsConfig.model_fields[field_name]
            assert field.default == constant, field_name
            assert MANAGED_KEYS[f"limits.{field_name}"].default == constant, field_name

    def test_disk_watchdog_field_bounds_mirror_registry(self):
        """The Field's pydantic metadata mirrors the registry bounds
        exactly (Ruling 1 — no second, drifting truth of validation;
        the ``gt`` NOT ``ge`` distinction preserved)."""
        from daemon.config import LimitsConfig

        def _bounds(field_name: str) -> dict[str, int | float]:
            out: dict[str, int | float] = {}
            for m in LimitsConfig.model_fields[field_name].metadata:
                for attr in ("gt", "ge", "le"):
                    val = getattr(m, attr, None)
                    if val is not None:
                        out[attr] = val
            return out

        assert _bounds("disk_watchdog_mount") == {}
        assert _bounds("disk_watchdog_cap_ratio") == {"gt": 0, "le": 1}
        assert _bounds("disk_watchdog_caution_bytes") == {"ge": 0}
        assert _bounds("disk_watchdog_relay_ratio") == {"gt": 0, "le": 1}
        assert _bounds("disk_watchdog_sample_interval_s") == {"ge": 10, "le": 300}
        assert _bounds("disk_watchdog_sustain_s") == {"ge": 10, "le": 86400}

        registry = (
            ("disk_watchdog_mount", MANAGED_KEYS["limits.disk_watchdog_mount"].gt, MANAGED_KEYS["limits.disk_watchdog_mount"].ge, MANAGED_KEYS["limits.disk_watchdog_mount"].le),
            ("disk_watchdog_cap_ratio", MANAGED_KEYS["limits.disk_watchdog_cap_ratio"].gt, MANAGED_KEYS["limits.disk_watchdog_cap_ratio"].ge, MANAGED_KEYS["limits.disk_watchdog_cap_ratio"].le),
            ("disk_watchdog_caution_bytes", MANAGED_KEYS["limits.disk_watchdog_caution_bytes"].gt, MANAGED_KEYS["limits.disk_watchdog_caution_bytes"].ge, MANAGED_KEYS["limits.disk_watchdog_caution_bytes"].le),
            ("disk_watchdog_relay_ratio", MANAGED_KEYS["limits.disk_watchdog_relay_ratio"].gt, MANAGED_KEYS["limits.disk_watchdog_relay_ratio"].ge, MANAGED_KEYS["limits.disk_watchdog_relay_ratio"].le),
            ("disk_watchdog_sample_interval_s", MANAGED_KEYS["limits.disk_watchdog_sample_interval_s"].gt, MANAGED_KEYS["limits.disk_watchdog_sample_interval_s"].ge, MANAGED_KEYS["limits.disk_watchdog_sample_interval_s"].le),
            ("disk_watchdog_sustain_s", MANAGED_KEYS["limits.disk_watchdog_sustain_s"].gt, MANAGED_KEYS["limits.disk_watchdog_sustain_s"].ge, MANAGED_KEYS["limits.disk_watchdog_sustain_s"].le),
        )
        for name, gt, ge, le in registry:
            field_bounds = _bounds(name)
            assert field_bounds.get("gt") == gt, name
            assert field_bounds.get("ge") == ge, name
            assert field_bounds.get("le") == le, name

    @pytest.mark.asyncio
    async def test_disk_watchdog_get_defaults_resolve(
        self, client_off, monkeypatch
    ):
        """The five keys resolve through the FULL chain via GET: the
        boot-applied snapshot value IS the constants default, source is
        the default tier (no env/yaml/db tier in play)."""
        for var in (
            "LIMITS_DISK_WATCHDOG_MOUNT",
            "LIMITS_DISK_WATCHDOG_CAP_RATIO",
            "LIMITS_DISK_WATCHDOG_CAUTION_BYTES",
            "LIMITS_DISK_WATCHDOG_RELAY_RATIO",
            "LIMITS_DISK_WATCHDOG_SAMPLE_INTERVAL_S",
            "LIMITS_DISK_WATCHDOG_SUSTAIN_S",
        ):
            monkeypatch.delenv(var, raising=False)
        resp = await client_off.get(URL)
        assert resp.status_code == 200, resp.text
        by_key = {e["key"]: e for e in resp.json()["settings"]}
        expected = {
            "limits.disk_watchdog_mount": DISK_WATCHDOG_MOUNT,
            "limits.disk_watchdog_cap_ratio": DISK_WATCHDOG_CAP_RATIO,
            "limits.disk_watchdog_caution_bytes": DISK_WATCHDOG_CAUTION_BYTES,
            "limits.disk_watchdog_relay_ratio": DISK_WATCHDOG_RELAY_RATIO,
            "limits.disk_watchdog_sample_interval_s": DISK_WATCHDOG_SAMPLE_INTERVAL_S,
            "limits.disk_watchdog_sustain_s": DISK_WATCHDOG_SUSTAIN_S,
        }
        for key, default in expected.items():
            assert key in by_key, key  # presence via GET
            entry = by_key[key]
            assert entry["source"] == "default", key
            assert entry["value"] == default, key
            assert entry["default"] == default, key
            assert entry["requires_restart"] is True, key
            assert entry["sensitive"] is False, key

    @pytest.mark.asyncio
    async def test_disk_watchdog_cap_ratio_zero_422(self, client_off):
        """The registry's mirrored exclusive floor (``gt=0``) rejects 0
        on the write path exactly like the Field does (the registry IS
        the write-time validator — Ruling 1)."""
        resp = await client_off.put(
            "/api/settings/daemon/limits.disk_watchdog_cap_ratio",
            json={"value": 0},
        )
        assert resp.status_code == 422
        detail = resp.json()["detail"]
        assert detail.get("failure_class") == "validation"
        # constraint_desc renders the FULL bound set of the spec
        # (gt first, then ge, then le) — not just the violated bound
        # (the llm_concurrency "ge=1" pin reads the same way: that spec
        # carries exactly one bound).
        assert detail.get("constraint") == "gt=0,le=1"

    @pytest.mark.asyncio
    async def test_disk_watchdog_interval_below_floor_422(self, client_off):
        """ge=10 mirrored: 5 is rejected with the ge=le composite."""
        resp = await client_off.put(
            "/api/settings/daemon/limits.disk_watchdog_sample_interval_s",
            json={"value": 5},
        )
        assert resp.status_code == 422
        detail = resp.json()["detail"]
        assert detail.get("failure_class") == "validation"
        assert detail.get("constraint") == "ge=10,le=300"


class TestPutDelete:
    @pytest.mark.asyncio
    async def test_put_happy_persists_row_auth_off(
        self, client_off, monkeypatch, settings_engine, caplog
    ):
        _no_env(monkeypatch)
        with caplog.at_level(logging.INFO, logger=_AUDIT_LOGGER):
            resp = await client_off.put(KEY_URL, json={"value": 6})
        assert resp.status_code == 200, resp.text
        # BARE entry response (frozen write shape — no wrapper).
        body = resp.json()
        assert body["key"] == KEY
        assert body["source"] == "db"
        assert body["db_override"] == 6
        assert "settings" not in body and "restart_required" not in body
        # Row persisted with NULL actor (auth-off — no raise, no empty str).
        row = _read_row(settings_engine)
        assert row is not None
        assert row.value_json == "6"
        assert row.value_type == "int"
        assert row.updated_by is None
        # Audit line: INFO with key + "auth-off" for the NULL actor.
        infos = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
        assert any("db override set" in m and KEY in m and "auth-off" in m for m in infos)
        # GET now reports source="db".
        got = await client_off.get(URL)
        assert got.json()["settings"][0]["source"] == "db"

    @pytest.mark.asyncio
    async def test_put_happy_actor_capture_auth_on(
        self, client_on, monkeypatch, settings_engine, caplog
    ):
        _no_env(monkeypatch)
        with caplog.at_level(logging.INFO, logger=_AUDIT_LOGGER):
            resp = await client_on.put(
                KEY_URL, json={"value": 6}, headers={"X-Test-Role": "session"}
            )
        assert resp.status_code == 200, resp.text
        row = _read_row(settings_engine)
        assert row is not None
        assert row.updated_by == "operator-cli"  # the auth subject
        infos = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
        assert any(
            "db override set" in m and KEY in m and "operator-cli" in m for m in infos
        )

    @pytest.mark.asyncio
    async def test_put_actor_bearer_subject(self, client_on, monkeypatch, settings_engine):
        _no_env(monkeypatch)
        resp = await client_on.put(
            KEY_URL, json={"value": 6}, headers={"X-Test-Role": "bearer:settings:write"}
        )
        assert resp.status_code == 200
        assert _read_row(settings_engine).updated_by == "machine-1"

    @pytest.mark.asyncio
    async def test_put_unknown_key_404(self, client_off):
        resp = await client_off.put(UNKNOWN_URL, json={"value": 6})
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_put_value_zero_422(self, client_off):
        resp = await client_off.put(KEY_URL, json={"value": 0})
        assert resp.status_code == 422
        detail = resp.json()["detail"]
        assert detail.get("failure_class") == "validation"
        assert detail.get("constraint") == "ge=1"

    @pytest.mark.asyncio
    async def test_put_non_int_422(self, client_off):
        resp = await client_off.put(KEY_URL, json={"value": "seven"})
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_delete_clears_override_falls_down_ladder(
        self, client_off, monkeypatch, settings_engine, caplog
    ):
        _no_env(monkeypatch)
        assert (await client_off.put(KEY_URL, json={"value": 6})).status_code == 200
        with caplog.at_level(logging.INFO, logger=_AUDIT_LOGGER):
            resp = await client_off.delete(KEY_URL)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["source"] == "default"  # fell down the ladder
        assert "db_override" not in body
        assert _read_row(settings_engine) is None  # override gone
        infos = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
        assert any("db override cleared" in m and KEY in m for m in infos)
        # Idempotent: deleting again still 200 with the lower tier.
        again = await client_off.delete(KEY_URL)
        assert again.status_code == 200
        assert again.json()["source"] == "default"

    @pytest.mark.asyncio
    async def test_delete_unknown_key_404(self, client_off):
        resp = await client_off.delete(UNKNOWN_URL)
        assert resp.status_code == 404


# ────────────────────────────────────────────────────────────────────────────
# 503-unwired postures
# ────────────────────────────────────────────────────────────────────────────


class TestUnwired:
    @pytest.mark.asyncio
    async def test_get_503_when_service_unwired(self, app_off, settings_engine, monkeypatch):
        _no_env(monkeypatch)
        _reset_di()  # nothing wired
        routers_settings.set_settings_resolution_snapshot(
            {KEY: {"default": 10, "env_value": None, "yaml_value": None, "applied_value": 10}}
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_off), base_url="http://test"
        ) as ac:
            resp = await ac.get(URL)
        assert resp.status_code == 503
        assert "not initialized" in resp.json()["detail"]["error"]

    @pytest.mark.asyncio
    async def test_get_503_when_snapshot_unwired(self, app_off, settings_engine, monkeypatch):
        _no_env(monkeypatch)
        _reset_di()
        routers_settings.set_settings_service(
            settings_service.SettingsService(settings_engine)
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_off), base_url="http://test"
        ) as ac:
            resp = await ac.get(URL)
        assert resp.status_code == 503


# ────────────────────────────────────────────────────────────────────────────
# Registry invariants — silent-shadow class guard
# ────────────────────────────────────────────────────────────────────────────


_SETTINGS_SERVICE_PATH = Path(__file__).resolve().parent.parent / "daemon" / "services" / "settings_service.py"


class TestManagedKeyRegistryInvariants:
    """DURABLE guard against the silent-shadow class where the
    ``MANAGED_KEYS`` dict literal in ``daemon/services/settings_service.py``
    carries a duplicate ``"key": ManagedKeySpec(...)`` entry: Python dict
    literals silently last-win on duplicate keys, so ``len(MANAGED_KEYS) ==
    N`` and every runtime test stays green while the FIRST occurrence
    becomes dead code (a latent landmine — a future edit to the dead block
    does nothing). The merger of origin/latest into
    ``feature/resource-cost-control`` (merge commit 8f14cc62a, 2026-10-19)
    introduced exactly this defect at the ``limits.llm_concurrency`` entry;
    it was caught post-merge by a code-review sweep and fixed in the same
    commit that added this guard. The guard parses the module's
    ``MANAGED_KEYS`` literal with ``ast`` and asserts every string key
    appears exactly once, making the silent-shadow class mechanically
    impossible going forward — the existing suite's ``len(...)==N`` check
    cannot catch it.
    """

    @staticmethod
    def _managed_keys_dict_literal() -> ast.Dict:
        """Parse settings_service.py and return the AST Dict for the
        top-level ``MANAGED_KEYS`` assignment. Fails closed if the
        assignment shape is changed (e.g. wrapped in a function, made
        a non-dict expression) — the invariant guard must NEVER silently
        pass on a structural change to the registry."""
        tree = ast.parse(_SETTINGS_SERVICE_PATH.read_text(encoding="utf-8"))
        for node in tree.body:
            if (
                isinstance(node, ast.AnnAssign)
                and isinstance(node.target, ast.Name)
                and node.target.id == "MANAGED_KEYS"
                and isinstance(node.value, ast.Dict)
            ):
                return node.value
        raise AssertionError(
            "MANAGED_KEYS top-level typed-as-dict assignment not found in "
            f"{_SETTINGS_SERVICE_PATH}; the dedupe guard requires the literal "
            "shape ``MANAGED_KEYS: dict[...] = { ... }`` at module top level."
        )

    def test_managed_keys_literal_has_no_duplicate_string_keys(self):
        """Walk the AST Dict keys and assert every string key appears
        EXACTLY ONCE in the literal. The current suite's
        ``len(MANAGED_KEYS)==N`` runtime check cannot catch a duplicate
        (last-wins semantics keep len==N); this guard makes the silent-
        shadow class mechanically impossible going forward."""
        d = self._managed_keys_dict_literal()
        string_keys = [
            k.value
            for k in d.keys
            if isinstance(k, ast.Constant) and isinstance(k.value, str)
        ]
        counts = Counter(string_keys)
        duplicates = {k: v for k, v in counts.items() if v > 1}
        assert not duplicates, (
            f"MANAGED_KEYS literal carries duplicate string keys "
            f"(literal occurrences vs unique): {sorted(duplicates.items())}. "
            "Python dict literals last-win on duplicate keys, so this is a "
            "silent-shadow class — the FIRST occurrence is dead code (a "
            "future edit to it does nothing) while runtime len==unique-count "
            "stays green. Keep only the LAST occurrence of each key; the "
            "registry should be a flat list, not a duplicated-by-merge union."
        )

    def test_managed_keys_literal_count_matches_runtime_len(self):
        """Belt-and-braces: the AST literal key-count (which counts every
        ``"key":`` token in the literal, including duplicates) must equal
        ``len(MANAGED_KEYS)`` at runtime (which dedupes via last-win).
        Equality proves the guard parsed the SAME literal the resolver
        sees — a divergent parse would silently pass the dedupe guard
        while the runtime still carried the defect."""
        d = self._managed_keys_dict_literal()
        literal_count = len(d.keys)
        runtime_count = len(MANAGED_KEYS)
        assert literal_count == runtime_count, (
            f"AST literal key-count ({literal_count}) != runtime "
            f"MANAGED_KEYS len ({runtime_count}); the dedupe guard is "
            "parsing a different literal than the resolver sees — "
            "investigate the literal shape (the guard requires "
            "``MANAGED_KEYS: dict[...] = { ... }`` at module top level)."
        )
