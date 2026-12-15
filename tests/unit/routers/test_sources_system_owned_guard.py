"""B1/R2 — /api/sources must not bypass the system_owned guard.

Measured pre-fix over a ``system_owned=True`` schedule row (real route +
real repository): PUT ``{"autostart": false}`` accepted; a full config
replace (never-firing cron) accepted; a rename accepted — while
``{"enabled": false}`` and DELETE were refused. POST forwarded
``config.system_key`` verbatim (identity squat of the protected
disk-watchdog backstop).

These tests drive the REAL router over a REAL ``SourceRepository`` on an
in-memory SQLite engine (no daemon boot, no external DB).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, create_engine

BACKSTOP_KEY = "disk_watchdog_backstop_v1"
SYSTEM_SOURCE_ID = "dw-backstop-1"
BACKSTOP_CONFIG = {
    "agent": "ari",
    "message": "hourly disk-watchdog backstop",
    "recurrence": "cron",
    "schedule": "0 * * * *",
    "system_key": BACKSTOP_KEY,
}


@pytest.fixture()
def engine():
    from daemon.repositories.source import models  # noqa: F401 — register tables

    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    return eng


@pytest.fixture()
def repo(engine):
    from daemon.repositories.source.repository import SQLModelSourceRepository

    got = SQLModelSourceRepository(engine)
    got.create_source_config(
        "scheduler",
        "disk-watchdog-backstop",
        dict(BACKSTOP_CONFIG),
        None,
        True,
        True,
        SYSTEM_SOURCE_ID,
        True,  # system_owned=True — the PROTECTED row
    )
    return got


@pytest.fixture()
def client(repo):
    from daemon.routers.sources import router as sources_router

    app = FastAPI()
    app.include_router(sources_router)
    app.state.manager = SimpleNamespace(
        is_write_paused=False,
        _source_repository=repo,
        source_registry=SimpleNamespace(
            get=lambda _sid: None,
            start_adapter=None,
            stop_adapter=None,
        ),
    )
    app.state.credential_manager = SimpleNamespace(encrypt=lambda creds: "{}")
    with TestClient(app) as test_client:
        yield test_client


def _row(repo):
    return repo.get_source_config(SYSTEM_SOURCE_ID)


# ── B1: autostart flip refused ─────────────────────────────────────────


def test_b1_put_autostart_refused_on_system_owned(client, repo):
    resp = client.put(
        f"/sources/{SYSTEM_SOURCE_ID}", json={"autostart": False}
    )
    assert resp.status_code == 403, resp.text
    # The TYPED per-verb code is the wire ``code`` (system-schedule-row-class
    # A1); the historical literal survives as ``legacy_code``.
    assert resp.json()["detail"]["code"] == "SYSTEM_SCHEDULE_UPDATE"
    assert resp.json()["detail"]["legacy_code"] == "SYSTEM_OWNED_WRITE_REFUSED"
    # The row was NOT mutated (the guard fired before the write).
    assert _row(repo).autostart is True


# ── B2: full config replace refused ────────────────────────────────────


def test_b2_put_config_replace_refused(client, repo):
    resp = client.put(
        f"/sources/{SYSTEM_SOURCE_ID}",
        json={
            "config": {
                "agent": "someone-else",
                "message": "never fires",
                "recurrence": "cron",
                "schedule": "0 0 1 1 *",
            }
        },
    )
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"]["code"] == "SYSTEM_SCHEDULE_CONFIG_REPLACE"
    assert resp.json()["detail"]["legacy_code"] == "SYSTEM_OWNED_WRITE_REFUSED"
    assert _row(repo).config["schedule"] == "0 * * * *"
    assert _row(repo).config["system_key"] == BACKSTOP_KEY


# ── B3: rename refused ─────────────────────────────────────────────────


def test_b3_put_rename_refused(client, repo):
    resp = client.put(
        f"/sources/{SYSTEM_SOURCE_ID}", json={"name": "hijacked-name"}
    )
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"]["code"] == "SYSTEM_SCHEDULE_UPDATE"
    assert resp.json()["detail"]["legacy_code"] == "SYSTEM_OWNED_WRITE_REFUSED"
    assert _row(repo).name == "disk-watchdog-backstop"


# ── B4: POST cannot inject config.system_key ───────────────────────────


def test_b4_post_with_system_key_refused(client, repo):
    resp = client.post(
        "/sources",
        json={
            "source_id": "syskey-attempt",
            "source_type": "webhook",
            "name": "Identity Squat Attempt",
            "config": {"system_key": BACKSTOP_KEY},
        },
    )
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"]["code"] == "SYSTEM_KEY_RESERVED"
    # Nothing was persisted — the protected identity was never squattable.
    assert repo.get_source_config("syskey-attempt") is None


# ── controls: the EXISTING refusals stay in force ──────────────────────


def test_controls_enabled_and_delete_stay_refused(client, repo):
    resp = client.put(
        f"/sources/{SYSTEM_SOURCE_ID}", json={"enabled": False}
    )
    assert resp.status_code == 400, resp.text
    assert resp.json()["detail"]["code"] == "SCHEDULER_SOURCE_UPDATE_NOT_ALLOWED"

    resp = client.delete(f"/sources/{SYSTEM_SOURCE_ID}")
    assert resp.status_code == 400, resp.text
    assert resp.json()["detail"]["code"] == "SCHEDULER_SOURCE_UPDATE_NOT_ALLOWED"

    # The protected row still exists, untouched.
    row = _row(repo)
    assert row is not None
    assert row.enabled is True
