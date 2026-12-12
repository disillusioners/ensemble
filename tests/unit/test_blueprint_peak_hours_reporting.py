"""Reporting tests for the blueprint peak-hours surfaces.

THE LIE. The blueprint peak-hours window has a built-in default
(12:00 - 20:00 GMT+7) that applies whenever the operator has NOT saved
a window. The operator surface presented that default exactly like a
window somebody had set:

* ``GET /api/settings/blueprint-peak-hours`` answered with the default
  numbers and carried NO field saying that nobody had set them;
* the scan service's skip log stamped ``peak=12-20 tz=GMT+7`` for a
  window that existed only as a fallback (13 skips in 7 days on the
  live host, every one of them a window nobody had configured).

WHAT THIS FILE PINS. The REPORTING half of the fix — the window's
PROVENANCE is now visible:

* the GET reports ``source == "default"`` when the three metadata keys
  are absent and ``source == "stored"`` when they are present;
* the response stays ADDITIVE — ``start`` / ``end`` / ``tz_offset``
  keep their names, types and values;
* the skip log line keeps every existing token and adds the provenance.

WHAT THIS FILE DOES NOT PIN. The BEHAVIOUR half. The absent window
still SKIPS the scan exactly as before (the negative control below) —
that half is a separate, named open item. The ``or _DEFAULT_*``
falsy-swallow (a stored ``0`` is falsy and silently falls back to the
default) is also deliberately left untouched here.

No DB contact: the project repository is a fake object.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from daemon.routers.schemas import BlueprintPeakHoursResponse
from daemon.routers.settings import router as settings_router
from daemon.routers.settings import set_project_repository
from daemon.services.blueprint_scan_service import BlueprintScanService


SYSTEM_DEFAULT_PID = "71931ae0-0f25-5fbf-853b-2a78cc978d7e"

_START_KEY = "blueprint_peak_hours_start"
_END_KEY = "blueprint_peak_hours_end"
_TZ_KEY = "blueprint_peak_hours_tz_offset"

# The built-in defaults — unchanged by this module.
_DEFAULT_START = 12
_DEFAULT_END = 20
_DEFAULT_TZ = 7

_SCAN_LOGGER = "daemon.services.blueprint_scan_service"


# ── Fakes ────────────────────────────────────────────────────────────────


class _FakeProjectRepository:
    """Minimal project repository — serves metadata from a dict.

    No DB, no SQLAlchemy: the settings router only needs
    ``get_metadata``/``set_metadata``, and the scan service only needs
    ``get_metadata``/``set_metadata``/``list_projects``.
    """

    def __init__(self, values: dict[str, Any] | None = None) -> None:
        self._values: dict[str, Any] = dict(values or {})
        self.list_projects = MagicMock(return_value=[])

    def get_metadata(self, project_id: str, key: str) -> Any:
        return self._values.get(key)

    def set_metadata(self, project_id: str, key: str, value: Any) -> None:
        self._values[key] = value


def _make_scan_service(project_repo: Any) -> BlueprintScanService:
    """A scan service wired to fakes — only the peak gate is exercised."""
    blueprint_repo = MagicMock()
    blueprint_repo.list_by_project = MagicMock(return_value=[])
    pending_repo = MagicMock()
    pending_repo.get_pending_count = MagicMock(return_value=0)
    coordinator = MagicMock()
    config = MagicMock()
    config.auto_rebuild_enabled = True
    return BlueprintScanService(
        blueprint_repo=blueprint_repo,
        pending_repo=pending_repo,
        coordinator=coordinator,
        config=config,
        project_repository=project_repo,
    )


def _run_scan_at(svc: BlueprintScanService, hour: int) -> None:
    """Run ``svc.execute()`` with the local clock pinned to ``hour`` GMT+7."""
    gmt_plus_7 = timezone(timedelta(hours=7))
    with patch("daemon.services.blueprint_scan_service.datetime") as mock_datetime:
        mock_datetime.now.return_value = datetime(
            2026, 1, 1, hour, 0, 0, tzinfo=gmt_plus_7
        )
        mock_datetime.side_effect = lambda *args, **kwargs: datetime(*args, **kwargs)
        asyncio.run(svc.execute())


def _skip_messages(caplog: Any) -> list[str]:
    """The rendered peak-hours skip messages captured in the log."""
    return [
        record.getMessage()
        for record in caplog.records
        if "skipping scan during peak hours" in record.getMessage()
    ]


# ── Fixtures ─────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _pin_system_default_project_id():
    """Pin ``SYSTEM_DEFAULT_PROJECT_ID`` for the duration of the test.

    Production wires the constant during daemon startup; the settings
    endpoints need it set to resolve the project row.
    """
    from daemon import constants

    original = constants.SYSTEM_DEFAULT_PROJECT_ID
    constants.SYSTEM_DEFAULT_PROJECT_ID = SYSTEM_DEFAULT_PID
    try:
        yield
    finally:
        constants.SYSTEM_DEFAULT_PROJECT_ID = original


@pytest.fixture
def fake_repo() -> _FakeProjectRepository:
    return _FakeProjectRepository()


@pytest.fixture
def client(fake_repo: _FakeProjectRepository) -> Iterator[TestClient]:
    """Starlette ``TestClient`` over the settings router (fake repo — no DB)."""
    set_project_repository(fake_repo)
    app = FastAPI()
    app.state.manager = MagicMock()
    app.include_router(settings_router, prefix="/api")
    with TestClient(app) as c:
        yield c
    # Reset module state so other tests start from a clean slate.
    from daemon.routers import settings as settings_module

    settings_module._project_repo = None


# ── The GET: provenance ──────────────────────────────────────────────────


class TestGetProvenance:
    """GET /api/settings/blueprint-peak-hours — where the window came from."""

    def test_absent_keys_report_default_source(self, client):
        """Nothing stored ⇒ the window is the built-in default."""
        response = client.get("/api/settings/blueprint-peak-hours")

        assert response.status_code == 200
        assert response.json()["source"] == "default"

    def test_absent_keys_keep_the_default_values(self, client):
        """The values are UNCHANGED — only the provenance was added."""
        body = client.get("/api/settings/blueprint-peak-hours").json()

        assert body["start"] == _DEFAULT_START
        assert body["end"] == _DEFAULT_END
        assert body["tz_offset"] == _DEFAULT_TZ

    def test_present_keys_report_stored_source(self, client, fake_repo):
        """A saved window ⇒ the response says so."""
        fake_repo.set_metadata(SYSTEM_DEFAULT_PID, _START_KEY, 9)
        fake_repo.set_metadata(SYSTEM_DEFAULT_PID, _END_KEY, 17)
        fake_repo.set_metadata(SYSTEM_DEFAULT_PID, _TZ_KEY, 3)

        body = client.get("/api/settings/blueprint-peak-hours").json()

        assert body["source"] == "stored"
        assert body["start"] == 9
        assert body["end"] == 17
        assert body["tz_offset"] == 3

    def test_partial_store_reports_stored_source(self, client, fake_repo):
        """One saved row ⇒ the window is (partly) configured ⇒ ``stored``.

        The two fields without a row still fall back to the default and
        say so through their value; the flag only answers "did anybody
        configure anything at all?".
        """
        fake_repo.set_metadata(SYSTEM_DEFAULT_PID, _START_KEY, 8)

        body = client.get("/api/settings/blueprint-peak-hours").json()

        assert body["source"] == "stored"
        assert body["start"] == 8
        assert body["end"] == _DEFAULT_END
        assert body["tz_offset"] == _DEFAULT_TZ

    def test_put_response_reports_stored_source(self, client):
        """A PUT writes the three rows — its response is a STORED window."""
        response = client.put(
            "/api/settings/blueprint-peak-hours",
            json={"start": 6, "end": 22, "tz_offset": -5},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["source"] == "stored"
        assert body["start"] == 6
        assert body["end"] == 22
        assert body["tz_offset"] == -5

    def test_get_after_put_reports_stored_source(self, client):
        """Round-trip: after a PUT the GET no longer calls it a default."""
        client.put(
            "/api/settings/blueprint-peak-hours",
            json={"start": 9, "end": 17, "tz_offset": 3},
        )

        body = client.get("/api/settings/blueprint-peak-hours").json()

        assert body["source"] == "stored"
        assert (body["start"], body["end"], body["tz_offset"]) == (9, 17, 3)


# ── The GET: the shape stayed additive ──────────────────────────────────


class TestResponseShapeIsAdditive:
    """The legacy fields are untouched — the provenance is an ADDITION."""

    def test_response_carries_the_legacy_fields_plus_source(self, client):
        body = client.get("/api/settings/blueprint-peak-hours").json()

        assert set(body) == {"start", "end", "tz_offset", "source"}
        for name in ("start", "end", "tz_offset"):
            assert isinstance(body[name], int)

    def test_model_keeps_legacy_names_and_types(self):
        fields = BlueprintPeakHoursResponse.model_fields

        assert set(fields) == {"start", "end", "tz_offset", "source"}
        for name in ("start", "end", "tz_offset"):
            assert fields[name].annotation is int

    def test_model_declares_the_provenance_field(self):
        from typing import get_args

        annotation = BlueprintPeakHoursResponse.model_fields["source"].annotation

        assert get_args(annotation) == ("default", "stored")


# ── The scan service: skip record carries the provenance ─────────────────


class TestSkipLogProvenance:
    """The skip log line keeps its tokens and adds the window's source."""

    def test_skip_log_carries_default_source(self, caplog):
        """An ABSENT window skips with ``source=default`` — the operator
        can see the window was nobody's configuration."""
        repo = _FakeProjectRepository()
        svc = _make_scan_service(repo)

        with caplog.at_level(logging.INFO, logger=_SCAN_LOGGER):
            _run_scan_at(svc, 15)

        messages = _skip_messages(caplog)
        assert len(messages) == 1
        assert messages[0] == (
            "BlueprintScanService: skipping scan during peak hours "
            "(hour=15, peak=12-20, tz=GMT+7, source=default)"
        )

    def test_skip_log_keeps_the_existing_tokens(self, caplog):
        """Every token an existing log reader relies on is still there."""
        repo = _FakeProjectRepository()
        svc = _make_scan_service(repo)

        with caplog.at_level(logging.INFO, logger=_SCAN_LOGGER):
            _run_scan_at(svc, 15)

        message = _skip_messages(caplog)[0]
        assert "BlueprintScanService: skipping scan during peak hours" in message
        assert "hour=15" in message
        assert "peak=12-20" in message
        assert "tz=GMT+7" in message
        assert "source=default" in message

    def test_skip_log_carries_stored_source(self, caplog):
        """A CONFIGURED window skips with ``source=stored``."""
        repo = _FakeProjectRepository(
            {_START_KEY: 9, _END_KEY: 17, _TZ_KEY: 7}
        )
        svc = _make_scan_service(repo)

        with caplog.at_level(logging.INFO, logger=_SCAN_LOGGER):
            _run_scan_at(svc, 10)

        message = _skip_messages(caplog)[0]
        assert "hour=10" in message
        assert "peak=9-17" in message
        assert "source=stored" in message


# ── NEGATIVE CONTROL: the skip DECISION did not move ────────────────────


class TestSkipDecisionUnchanged:
    """The reporting fix moved NOTHING about WHEN the scanner skips."""

    def test_absent_window_still_skips_inside_the_window(self):
        """15:00 GMT+7 is inside the default window (12-20) ⇒ still skipped."""
        repo = _FakeProjectRepository()
        svc = _make_scan_service(repo)

        _run_scan_at(svc, 15)

        repo.list_projects.assert_not_called()

    def test_absent_window_still_runs_outside_the_window(self):
        """03:00 GMT+7 is outside the default window ⇒ the scan still runs."""
        repo = _FakeProjectRepository()
        svc = _make_scan_service(repo)

        _run_scan_at(svc, 3)

        repo.list_projects.assert_called_once()

    def test_stored_window_still_skips_inside_its_own_window(self):
        """A configured window keeps its own boundaries (9-17 ⇒ 10:00 skips)."""
        repo = _FakeProjectRepository(
            {_START_KEY: 9, _END_KEY: 17, _TZ_KEY: 7}
        )
        svc = _make_scan_service(repo)

        _run_scan_at(svc, 10)

        repo.list_projects.assert_not_called()

    def test_stored_window_still_runs_outside_its_own_window(self):
        """A configured window keeps its own boundaries (9-17 ⇒ 18:00 runs)."""
        repo = _FakeProjectRepository(
            {_START_KEY: 9, _END_KEY: 17, _TZ_KEY: 7}
        )
        svc = _make_scan_service(repo)

        _run_scan_at(svc, 18)

        repo.list_projects.assert_called_once()
