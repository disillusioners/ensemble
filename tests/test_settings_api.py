"""Tests for the User Language Preference + User Timezone Setting features.

Covers the GET/PUT ``/api/settings/language`` endpoints plus the underlying
``get_language_preference`` helper in :mod:`daemon.services.language_utils`,
and — mirroring the same singleton shape — the GET/PUT
``/api/settings/timezone`` endpoints plus the
``get_user_timezone_preference`` helper in
:mod:`daemon.services.user_timezone_utils`.

Tests run against a live PostgreSQL database (``ensemble_test`` on
``localhost:5432`` by default) so the upsert path through
``SQLModelProjectRepository.set_metadata`` is exercised end-to-end.

Running::

    # Run only these tests (skip the project's default
    # ``-m 'not integration and not postgres'`` addopts so PG tests fire):
    python -m pytest tests/test_settings_api.py -v \\
        --override-ini="addopts="

Environment overrides (matching ``tests/postgres/conftest.py``):

* ``PG_TEST_HOST`` (default ``localhost``)
* ``PG_TEST_PORT`` (default ``5432``)
* ``PG_TEST_DB``   (default ``ensemble_test``)
* ``PG_TEST_USER`` (default ``ensemble``)
* ``PG_TEST_PASSWORD`` — REQUIRED (no default): the value comes from the
  ENVIRONMENT (export it before running the PostgreSQL legs); there is
  no committed fallback.
"""
from __future__ import annotations

import os
from typing import Any, Iterator
from unittest.mock import MagicMock

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlmodel import Session, SQLModel

# ── Ensure SQLModel metadata knows about every table referenced by the
# ── settings endpoints before ``SQLModel.metadata.create_all`` runs in the
# ── ``pg_engine`` fixture. Without these imports the projects /
# ── project_metadata_records tables would not be registered and the
# ── create_all() call would silently skip them.
from daemon.constants import SYSTEM_DEFAULT_PROJECT_NAME
from daemon.repositories.project.models import (
    Project,
    ProjectMetadataRecord,
    ProjectShortnameLink,
    ProjectStatus,
    ProjectTagLink,
    ProjectType,
)
from daemon.repositories import SQLModelProjectRepository
from daemon.services.language_utils import (
    DEFAULT_LANGUAGE,
    LANGUAGE_METADATA_KEY,
    get_language_preference,
)
from daemon.services.user_timezone_utils import get_user_timezone_preference
from daemon.routers.settings import set_project_repository
from tests.helpers.pg_test_credentials import pg_test_password


pytestmark = pytest.mark.postgres


# ── Autouse: pin SYSTEM_DEFAULT_PROJECT_ID for settings tests. Both the
# ── settings router and language helper read this shared constant at call time.
@pytest.fixture(autouse=True)
def _propagate_system_default_project_id():
    """Set and restore the system default project ID used by settings consumers."""
    from daemon import constants

    original = constants.SYSTEM_DEFAULT_PROJECT_ID
    constants.SYSTEM_DEFAULT_PROJECT_ID = "71931ae0-0f25-5fbf-853b-2a78cc978d7e"
    try:
        yield
    finally:
        constants.SYSTEM_DEFAULT_PROJECT_ID = original


# ── PG connection settings (mirror tests/postgres/conftest.py) ────────────────
PG_HOST = os.environ.get("PG_TEST_HOST", "localhost")
PG_PORT = int(os.environ.get("PG_TEST_PORT", "5432"))
PG_DB = os.environ.get("PG_TEST_DB", "ensemble_test")
PG_USER = os.environ.get("PG_TEST_USER", "ensemble")


def _pg_url() -> str:
    """The PG DSN — the password comes from the ENVIRONMENT (REQUIRED).

    Built at the POINT OF USE (never at import) so the canonical
    helper's RuntimeError surfaces in the fixture that opens the
    connection — not at collection time for the whole file.
    """
    return (
        f"postgresql+psycopg://{PG_USER}:{pg_test_password()}"
        f"@{PG_HOST}:{PG_PORT}/{PG_DB}"
    )


def _mask_dsn(dsn: str) -> str:
    """Mask the password component of a DSN.

    The DSN now carries the OPERATOR's REAL password (it comes from the
    environment), so it must never reach stdout/stderr verbatim — the
    user, host, port and database are what make a message diagnostic.
    """
    scheme, sep, rest = dsn.partition("://")
    userinfo, at, tail = rest.rpartition("@") if sep else ("", "", "")
    user, colon, _password = userinfo.partition(":")
    if not (sep and at and colon):
        return dsn
    return f"{scheme}://{user}:***@{tail}"


def _pg_available(url: str) -> bool:
    """Return True iff the test PG accepts a SELECT 1."""
    try:
        engine = create_engine(url, pool_pre_ping=True, future=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        engine.dispose()
        return True
    except (OperationalError, DBAPIError):
        return False
    except Exception:  # pragma: no cover - defensive
        return False


# ── Engine + schema management (session-scoped, mirrors tests/postgres) ──────


@pytest.fixture(scope="session")
def pg_engine() -> Iterator[Engine]:
    """Session-scoped PostgreSQL engine with full SQLModel schema.

    Skips the whole module cleanly when PG is unreachable. The autouse
    ``_pg_truncate_tables`` fixture below wipes rows between tests; the
    schema itself is left in place for the whole session so
    ``SQLModel.metadata.create_all`` runs only once.
    """
    pg_url = _pg_url()
    if not _pg_available(pg_url):
        pytest.skip(f"PostgreSQL not available at {_mask_dsn(pg_url)}")

    SQLModel.metadata.create_all(create_engine(pg_url, future=True))
    engine = create_engine(
        pg_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        future=True,
    )
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(autouse=True)
def _pg_truncate_tables(pg_engine: Engine) -> Iterator[None]:
    """Wipe every SQLModel table before each test for isolation."""
    table_names = [t.name for t in reversed(SQLModel.metadata.sorted_tables)]
    if table_names:
        joined = ", ".join(f'"{name}"' for name in table_names)
        with pg_engine.begin() as conn:
            conn.execute(text(f"TRUNCATE TABLE {joined} RESTART IDENTITY CASCADE"))
    yield


# ── Repository + system-default project fixtures ──────────────────────────────


@pytest.fixture
def project_repo(pg_engine: Engine) -> SQLModelProjectRepository:
    """A SQLModelProjectRepository bound to the test PG engine."""
    return SQLModelProjectRepository(pg_engine)


@pytest.fixture
def system_default_project(pg_engine: Engine) -> str:
    """Create the system default project row expected by language_utils.

    The constants autouse fixture in ``tests/conftest.py`` pins
    ``SYSTEM_DEFAULT_PROJECT_ID`` to the deterministic uuid5 value
    ``71931ae0-0f25-5fbf-853b-2a78cc978d7e``. We insert a matching row
    here so ``SQLModelProjectRepository.set_metadata`` (called by the
    PUT endpoint) finds the project. Without this row, ``set_metadata``
    silently returns ``None`` because it pre-flights with
    ``session.get(Project, project_id)`` — see repository.py:836.
    """
    from daemon import constants

    project_id = constants.SYSTEM_DEFAULT_PROJECT_ID
    assert project_id is not None, (
        "SYSTEM_DEFAULT_PROJECT_ID must be set by the autouse fixture "
        "in tests/conftest.py before this fixture runs"
    )
    now_iso = "2026-07-12T00:00:00+00:00"
    with Session(pg_engine) as session:
        project = Project(
            project_id=project_id,
            name=SYSTEM_DEFAULT_PROJECT_NAME,
            project_type=ProjectType.GENERAL.value,
            status=ProjectStatus.ACTIVE.value,
            main_directory=None,
            related_directories=[],
            description="system default project (test)",
            project_metadata={},
            relationships={},
            creator_instance_id=None,
            creator_agent_id=None,
            created_at=now_iso,
            updated_at=now_iso,
        )
        session.add(project)
        session.commit()
    return project_id


@pytest.fixture
def wired_repo(
    project_repo: SQLModelProjectRepository,
    system_default_project: str,
) -> Iterator[SQLModelProjectRepository]:
    """Wire the test repository into the settings router and clean up after."""
    from daemon.routers import settings as settings_module

    set_project_repository(project_repo)
    try:
        yield project_repo
    finally:
        # Reset the module-level global so other tests start from a clean slate.
        # Direct attribute reset (rather than ``set_project_repository(None)``)
        # sidesteps the strict ``SQLModelProjectRepository`` type hint on the
        # setter signature while still leaving the global in a known state.
        settings_module._project_repo = None


# ── HTTP client fixture ──────────────────────────────────────────────────────


@pytest.fixture
async def client(wired_repo) -> Any:
    """Async HTTP client bound to the real ``daemon.api.app`` ASGI app.

    ``httpx.ASGITransport`` does NOT run the FastAPI lifespan — we wire
    repositories manually via the router setters (see ``wired_repo``).
    The autouse ``_ensure_app_state_manager`` fixture in
    ``tests/conftest.py`` supplies a default ``app.state.manager`` for
    any router that pokes at it.
    """
    from daemon.api import app

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


# ── Tests: HTTP endpoints ────────────────────────────────────────────────────


class TestGetLanguage:
    """GET /api/settings/language — read current preference."""

    @pytest.mark.asyncio
    async def test_returns_default_auto_when_unset(self, client):
        """With no preference stored, GET returns ``"Auto"`` (no preference)."""
        response = await client.get("/api/settings/language")

        assert response.status_code == 200
        assert response.json() == {"language": "Auto"}

    @pytest.mark.asyncio
    async def test_returns_stored_value_after_put(self, client):
        """Round-trip: PUT then GET returns the same value."""
        put_response = await client.put(
            "/api/settings/language", json={"language": "Spanish"}
        )
        assert put_response.status_code == 200
        assert put_response.json() == {"language": "Spanish"}

        get_response = await client.get("/api/settings/language")
        assert get_response.status_code == 200
        assert get_response.json() == {"language": "Spanish"}


class TestPutLanguage:
    """PUT /api/settings/language — write / update preference."""

    @pytest.mark.asyncio
    async def test_put_then_get_returns_value(self, client):
        """Stored value is visible on subsequent GET."""
        put_response = await client.put(
            "/api/settings/language", json={"language": "Spanish"}
        )
        assert put_response.status_code == 200
        assert put_response.json() == {"language": "Spanish"}

        get_response = await client.get("/api/settings/language")
        assert get_response.status_code == 200
        assert get_response.json() == {"language": "Spanish"}

    @pytest.mark.asyncio
    async def test_put_chinese_after_spanish_updates_value(self, client):
        """Second PUT overrides the first — value is not sticky."""
        await client.put("/api/settings/language", json={"language": "Spanish"})
        put_response = await client.put(
            "/api/settings/language", json={"language": "Chinese"}
        )
        assert put_response.status_code == 200
        assert put_response.json() == {"language": "Chinese"}

        get_response = await client.get("/api/settings/language")
        assert get_response.status_code == 200
        assert get_response.json() == {"language": "Chinese"}

    @pytest.mark.asyncio
    async def test_put_strips_surrounding_whitespace(self, client):
        """The router strips the value before storing / echoing."""
        put_response = await client.put(
            "/api/settings/language", json={"language": "  French  "}
        )
        assert put_response.status_code == 200
        assert put_response.json() == {"language": "French"}

        get_response = await client.get("/api/settings/language")
        assert get_response.json() == {"language": "French"}


class TestPutValidation:
    """PUT validation — Pydantic enforces min_length / max_length."""

    @pytest.mark.asyncio
    async def test_empty_string_returns_422(self, client):
        """Empty string trips ``min_length=1`` and yields 422."""
        response = await client.put("/api/settings/language", json={"language": ""})

        assert response.status_code == 422
        body = response.json()
        # FastAPI / Pydantic v2 surfaces validation errors under "detail".
        assert "detail" in body

    @pytest.mark.asyncio
    async def test_string_over_100_chars_returns_422(self, client):
        """A 101-char string trips ``max_length=100`` and yields 422."""
        too_long = "x" * 101
        response = await client.put(
            "/api/settings/language", json={"language": too_long}
        )

        assert response.status_code == 422
        body = response.json()
        assert "detail" in body

    @pytest.mark.asyncio
    async def test_string_at_100_chars_accepted(self, client):
        """A 100-char string is exactly at the boundary and accepted."""
        boundary = "x" * 100
        response = await client.put(
            "/api/settings/language", json={"language": boundary}
        )

        assert response.status_code == 200
        assert response.json() == {"language": boundary}


class TestGetLanguagePreferenceHelper:
    """Unit tests for ``get_language_preference`` — graceful failure paths."""

    def test_returns_auto_when_repo_is_none(self):
        """``None`` repo is handled — returns the default sentinel."""
        assert get_language_preference(None) == "Auto"

    def test_returns_auto_when_repo_raises(self):
        """A repo that raises during ``get_metadata_record`` falls back gracefully."""
        from daemon.services import language_utils as language_utils_module

        broken_repo = MagicMock()
        broken_repo.engine = MagicMock()
        broken_repo.get_metadata_record.side_effect = RuntimeError("boom")

        # The helper opens ``Session(repo.engine)`` BEFORE calling
        # ``get_metadata_record``. Provide a session whose ``__enter__``
        # yields a harmless object so the ``with`` block succeeds and
        # the exception is raised on the actual repo call. We patch
        # ``Session`` on the *language_utils* module — Python's
        # ``from sqlmodel import Session`` binding lives there, not on
        # the ``sqlmodel`` package.
        class _DummySession:
            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, exc_type, exc, tb):
                return False

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(
                language_utils_module,
                "Session",
                lambda *_a, **_kw: _DummySession(),
            )
            assert get_language_preference(broken_repo) == "Auto"
        broken_repo.get_metadata_record.assert_called_once()

    def test_returns_auto_when_metadata_record_missing(
        self, project_repo: SQLModelProjectRepository
    ):
        """A live repo with no stored record returns the default."""
        assert get_language_preference(project_repo) == "Auto"

    def test_returns_stored_value_from_live_repo(
        self,
        project_repo: SQLModelProjectRepository,
        system_default_project: str,
    ):
        """Round-trip via the helper on a real PG-backed repo."""
        from daemon import constants

        project_id = constants.SYSTEM_DEFAULT_PROJECT_ID
        assert project_id is not None

        project_repo.set_metadata(project_id, LANGUAGE_METADATA_KEY, "Japanese")
        assert get_language_preference(project_repo) == "Japanese"


# ══════════════════════════════════════════════════════════════════════════════
# User Timezone Setting (mirrors the language preference singleton shape)
# ══════════════════════════════════════════════════════════════════════════════


class TestGetTimezone:
    """GET /api/settings/timezone — read current preference + display offset."""

    @pytest.mark.asyncio
    async def test_returns_nulls_when_unset(self, client):
        """With no preference stored, GET returns null timezone + null offset."""
        response = await client.get("/api/settings/timezone")

        assert response.status_code == 200
        assert response.json() == {"timezone": None, "utc_offset": None}

    @pytest.mark.asyncio
    async def test_returns_stored_value_with_current_offset(self, client):
        """Round-trip: PUT then GET returns the IANA name + its CURRENT offset."""
        put_response = await client.put(
            "/api/settings/timezone", json={"timezone": "Asia/Bangkok"}
        )
        assert put_response.status_code == 200
        assert put_response.json() == {"timezone": "Asia/Bangkok", "utc_offset": "+07:00"}

        get_response = await client.get("/api/settings/timezone")
        assert get_response.status_code == 200
        assert get_response.json() == {"timezone": "Asia/Bangkok", "utc_offset": "+07:00"}


class TestPutTimezone:
    """PUT /api/settings/timezone — write / update / CLEAR preference."""

    @pytest.mark.asyncio
    async def test_set_get_clear_get_round_trip(self, client):
        """The commissioned lifecycle: set → get → clear → get(null)."""
        put_response = await client.put(
            "/api/settings/timezone", json={"timezone": "Asia/Bangkok"}
        )
        assert put_response.status_code == 200
        assert put_response.json()["timezone"] == "Asia/Bangkok"

        get_response = await client.get("/api/settings/timezone")
        assert get_response.json() == {"timezone": "Asia/Bangkok", "utc_offset": "+07:00"}

        clear_response = await client.put("/api/settings/timezone", json={"timezone": None})
        assert clear_response.status_code == 200
        assert clear_response.json() == {"timezone": None, "utc_offset": None}

        get_after_clear = await client.get("/api/settings/timezone")
        assert get_after_clear.status_code == 200
        assert get_after_clear.json() == {"timezone": None, "utc_offset": None}

    @pytest.mark.asyncio
    async def test_empty_string_clears_the_setting(self, client):
        """``""`` is the string form of CLEAR (parity with explicit null)."""
        await client.put("/api/settings/timezone", json={"timezone": "Asia/Bangkok"})
        clear_response = await client.put("/api/settings/timezone", json={"timezone": ""})
        assert clear_response.status_code == 200
        assert clear_response.json() == {"timezone": None, "utc_offset": None}

        get_response = await client.get("/api/settings/timezone")
        assert get_response.json() == {"timezone": None, "utc_offset": None}

    @pytest.mark.asyncio
    async def test_whitespace_only_clears_the_setting(self, client):
        """PIN (intended verdict): a whitespace-only PUT (e.g. ``"   "``)
        is treated as CLEAR — 200 + nulls — mirroring the empty-string path.
        Deliberately diverges from the language sibling, which 422s on blank.
        The reviewer judged the divergence correct (matches the documented
        expectation that blank input drops the preference)."""
        await client.put("/api/settings/timezone", json={"timezone": "Asia/Bangkok"})

        clear_response = await client.put("/api/settings/timezone", json={"timezone": "   "})
        assert clear_response.status_code == 200
        assert clear_response.json() == {"timezone": None, "utc_offset": None}

        get_response = await client.get("/api/settings/timezone")
        assert get_response.json() == {"timezone": None, "utc_offset": None}

    @pytest.mark.asyncio
    async def test_put_updates_value_not_sticky(self, client):
        """Second PUT overrides the first."""
        await client.put("/api/settings/timezone", json={"timezone": "Asia/Bangkok"})
        put_response = await client.put(
            "/api/settings/timezone", json={"timezone": "Asia/Tokyo"}
        )
        assert put_response.status_code == 200
        assert put_response.json() == {"timezone": "Asia/Tokyo", "utc_offset": "+09:00"}

        get_response = await client.get("/api/settings/timezone")
        assert get_response.json()["timezone"] == "Asia/Tokyo"

    @pytest.mark.asyncio
    async def test_put_strips_surrounding_whitespace(self, client):
        """The router strips the value before validating / storing / echoing."""
        put_response = await client.put(
            "/api/settings/timezone", json={"timezone": "  Asia/Bangkok  "}
        )
        assert put_response.status_code == 200
        assert put_response.json()["timezone"] == "Asia/Bangkok"

        get_response = await client.get("/api/settings/timezone")
        assert get_response.json()["timezone"] == "Asia/Bangkok"

    @pytest.mark.asyncio
    async def test_invalid_iana_name_rejected_422(self, client):
        """A non-IANA string is rejected with 422 and NOT stored."""
        response = await client.put(
            "/api/settings/timezone", json={"timezone": "Not/ARealZone"}
        )
        assert response.status_code == 422
        assert "Invalid IANA timezone" in response.json()["detail"]

        get_response = await client.get("/api/settings/timezone")
        assert get_response.json() == {"timezone": None, "utc_offset": None}

    @pytest.mark.asyncio
    async def test_plausible_but_fake_iana_name_rejected_422(self, client):
        """Syntactically plausible garbage fails the tzdb check too."""
        response = await client.put(
            "/api/settings/timezone", json={"timezone": "Mars/Olympus_Mons"}
        )
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_path_traversal_shaped_inputs_rejected_422(self, client):
        """PIN (intended verdict): path-traversal-shaped payloads get no
        special handling — they simply fail the tzdb check → 422. ZoneInfo
        refuses relative (``..``-prefixed) and absolute path keys outright,
        so there is no traversal surface through this endpoint."""
        for payload in ("../etc/passwd", "/etc/passwd"):
            response = await client.put(
                "/api/settings/timezone", json={"timezone": payload}
            )
            assert response.status_code == 422, payload

            get_response = await client.get("/api/settings/timezone")
            assert get_response.json() == {"timezone": None, "utc_offset": None}

    @pytest.mark.asyncio
    async def test_factory_is_a_real_tzdb_zone_accepted_deliberately(self, client):
        """PIN (intended verdict): ``Factory`` IS a real (legacy) tzdb zone,
        so the tzdb check accepts it and the PUT stores it as-is. This
        acceptance is DELIBERATE — the validator defers to tzdb rather than
        layering its own allowlist on top of it."""
        put_response = await client.put(
            "/api/settings/timezone", json={"timezone": "Factory"}
        )
        assert put_response.status_code == 200
        assert put_response.json()["timezone"] == "Factory"

        get_response = await client.get("/api/settings/timezone")
        assert get_response.status_code == 200
        assert get_response.json()["timezone"] == "Factory"

    @pytest.mark.asyncio
    async def test_control_characters_stripped_defense_parity(self, client):
        """Defense-in-depth parity with the language pref: control characters
        are stripped so nothing can inject into downstream system prompts."""
        response = await client.put(
            "/api/settings/timezone", json={"timezone": "Asia/Bangkok\x00\n"}
        )
        assert response.status_code == 200
        assert response.json()["timezone"] == "Asia/Bangkok"

        get_response = await client.get("/api/settings/timezone")
        assert get_response.json()["timezone"] == "Asia/Bangkok"

    @pytest.mark.asyncio
    async def test_pure_control_character_payload_rejected_422(self, client):
        """A payload that is ONLY control characters cannot validate."""
        response = await client.put("/api/settings/timezone", json={"timezone": "\x00\x07"})
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_string_over_100_chars_returns_422(self, client):
        """A 101-char string trips the schema's ``max_length=100`` → 422."""
        too_long = "A" * 101
        response = await client.put("/api/settings/timezone", json={"timezone": too_long})
        assert response.status_code == 422
        assert "detail" in response.json()

    @pytest.mark.asyncio
    async def test_string_at_100_chars_rejected_as_invalid_iana(self, client):
        """A 100-char string passes the schema bound, then fails the tzdb
        check → 422 (Invalid IANA), proving BOTH validation layers run."""
        boundary = "A" * 100
        response = await client.put("/api/settings/timezone", json={"timezone": boundary})
        assert response.status_code == 422
        assert "Invalid IANA timezone" in response.json()["detail"]


class TestGetTimezoneOptions:
    """GET /api/settings/timezones — canonical IANA picker list.

    The endpoint is the single source of truth for the Settings UI
    picker (the frontend no longer relies on
    ``Intl.supportedValuesOf('timeZone')``, which drifts on older
    ICU — e.g. ``Asia/Saigon`` (deprecated alias) is present but
    canonical ``Asia/Ho_Chi_Minh`` is not).

    Invariants the endpoint MUST satisfy (the whole reason this
    endpoint exists):

    * every entry is a key that ``zoneinfo.ZoneInfo`` resolves on the
      host — by construction, since the list comes from
      ``zoneinfo.available_timezones()`` (the same tzdb the validator
      reads)
    * ``Asia/Ho_Chi_Minh`` is present (the canonical case the
      commission fixes)
    * the list is sorted ASCII for stable render order across deploys
    """

    @pytest.mark.asyncio
    async def test_returns_non_empty_list(self, client):
        """The endpoint always returns at least a few zones (no empty
        response — even a stripped tzdb has UTC + a regional zone)."""
        response = await client.get("/api/settings/timezones")

        assert response.status_code == 200
        body = response.json()
        assert "timezones" in body
        assert isinstance(body["timezones"], list)
        assert len(body["timezones"]) > 50, (
            "tzdb has hundreds of zones; < 50 would mean the source "
            "list is broken (regression guard against hand-maintained "
            "or hardcoded subsets)"
        )

    @pytest.mark.asyncio
    async def test_list_is_sorted(self, client):
        """ASCII-sort for stable render order across deploys."""
        response = await client.get("/api/settings/timezones")
        zones = response.json()["timezones"]
        assert zones == sorted(zones), (
            "zone list must be sorted (stable render order across deploys)"
        )

    @pytest.mark.asyncio
    async def test_includes_canonical_asia_ho_chi_minh(self, client):
        """PIN: ``Asia/Ho_Chi_Minh`` (the canonical case the spec
        fixes) MUST be in the list. Older ICU's
        ``Intl.supportedValuesOf('timeZone')`` returns ``Asia/Saigon``
        (deprecated alias, validator rejects) but not this one — the
        backend list is the authoritative source."""
        response = await client.get("/api/settings/timezones")
        zones = response.json()["timezones"]
        assert "Asia/Ho_Chi_Minh" in zones

    @pytest.mark.asyncio
    async def test_every_entry_is_a_valid_iana_zoneinfo_key(self, client):
        """PIN invariant: every entry in the picker must pass the same
        ``ZoneInfo`` check the PUT validator runs. If this fails, the
        picker would offer zones the server rejects — exactly the
        drift the spec fixes."""
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        response = await client.get("/api/settings/timezones")
        zones = response.json()["timezones"]
        invalid: list[str] = []
        for zone in zones:
            try:
                ZoneInfo(zone)
            except (ZoneInfoNotFoundError, ValueError):
                invalid.append(zone)
        assert invalid == [], (
            f"the picker would surface zones the validator rejects: "
            f"{invalid[:5]}{'...' if len(invalid) > 5 else ''}"
        )

    @pytest.mark.asyncio
    async def test_known_canonical_zones_present(self, client):
        """Spot-check a handful of canonical zones the picker must
        surface. Catches regressions if the source is replaced with
        a hand-maintained subset."""
        response = await client.get("/api/settings/timezones")
        zones = set(response.json()["timezones"])
        expected = {
            "Asia/Bangkok",
            "Asia/Tokyo",
            "America/New_York",
            "America/Los_Angeles",
            "Europe/London",
            "Europe/Berlin",
            "UTC",
        }
        missing = expected - zones
        assert not missing, f"expected canonical zones missing from list: {missing}"


class TestGetUserTimezonePreferenceHelper:
    """Unit tests for ``get_user_timezone_preference`` — live PG repo paths."""

    def test_returns_none_when_repo_is_none(self):
        """``None`` repo is handled — unset (NOT a baked-in default)."""
        assert get_user_timezone_preference(None) is None

    def test_returns_none_when_metadata_record_missing(
        self, project_repo: SQLModelProjectRepository
    ):
        """A live repo with no stored record returns ``None``."""
        assert get_user_timezone_preference(project_repo) is None

    def test_returns_stored_value_from_live_repo(
        self,
        project_repo: SQLModelProjectRepository,
        system_default_project: str,
    ):
        """Round-trip via the helper on a real PG-backed repo."""
        from daemon import constants

        project_id = constants.SYSTEM_DEFAULT_PROJECT_ID
        assert project_id is not None

        project_repo.set_metadata(project_id, constants.USER_TIMEZONE_METADATA_KEY, "Asia/Bangkok")
        assert get_user_timezone_preference(project_repo) == "Asia/Bangkok"

    def test_invalid_stored_value_treated_as_unset(
        self,
        project_repo: SQLModelProjectRepository,
        system_default_project: str,
    ):
        """A stored value that fails IANA validation at read time reads as
        ``None`` — no crash, callers fall through the tz chain."""
        from daemon import constants

        project_id = constants.SYSTEM_DEFAULT_PROJECT_ID
        assert project_id is not None

        project_repo.set_metadata(project_id, constants.USER_TIMEZONE_METADATA_KEY, "Not/ARealZone")
        assert get_user_timezone_preference(project_repo) is None

    def test_cleared_row_reads_as_none(
        self,
        project_repo: SQLModelProjectRepository,
        system_default_project: str,
    ):
        """After ``delete_metadata`` the helper reads ``None`` (the CLEAR path)."""
        from daemon import constants

        project_id = constants.SYSTEM_DEFAULT_PROJECT_ID
        assert project_id is not None

        project_repo.set_metadata(project_id, constants.USER_TIMEZONE_METADATA_KEY, "Asia/Bangkok")
        assert get_user_timezone_preference(project_repo) == "Asia/Bangkok"

        project_repo.delete_metadata(project_id, constants.USER_TIMEZONE_METADATA_KEY)
        assert get_user_timezone_preference(project_repo) is None
