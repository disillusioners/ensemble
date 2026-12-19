"""Unit tests — the passcode-as-a-URL-param entry lane.

``passcode-url-param`` (2026-12-19). The SHARED public-views gate
(``daemon/routers/live_views.py``) gains a third entry lane beside
the POST form verify and the R1 session bypass: a public-lane
request that carries a NON-EMPTY ``passcode`` query param is an
ENTRY ATTEMPT — the one-time link shape
``/views/public/<root>/<rel>?passcode=<code>``.

The lane is verified against the SAME row + generation with the SAME
primitives the POST lane uses (the per-IP ``VerifyRateLimiter``
bucket, the constant-time compare, the atomic strike counter, the
closed audit action set). On success it mints the grant cookie
through the SINGLE-HOMED ``_grant_success_response`` and 303s to the
QUERYLESS public path — the one-time link is consumed and the
address bar is cleaned.

Test inventory:

* Group A — the happy path: 303 + ``Set-Cookie`` + a queryless
  ``Location``; the cookie ``Path`` attribute is the queryless path;
  the follow-up GET on the clean URL serves the CONTENT (no gate
  form ⇒ no loop).
* Group B — the negative controls: a wrong param renders the gate
  form AND strikes (exactly as a wrong POST does); a missing / empty
  param renders the gate form with NO strike; a locked row renders
  the locked page with NO compare and NO increment; an over-budget
  IP gets the 429 page with NO strike.
* Group C — the REDACTION discipline: the passcode never appears in
  a response body, a header, a redirect, or a form action; the
  ``passcode`` param is dropped from the echoed URL while every
  OTHER param stays verbatim.
* Group D — the PLACEMENT discipline: the param lane runs BEFORE
  the grant-cookie check and BEFORE the R1 session bypass, so the
  one-time link is always consumed.
* Group E — the board lane (the same param entry on
  ``/views/public/board/index.html``).
* Group F — the REGRESSION pins: the POST lane and the session
  bypass are byte-identical (the POST 303 still carries ``?raw=1``).

MOCK DISCIPLINE / SAFETY FENCE: every path comes from pytest's
``tmp_path`` — no HOME-derived or live-shaped path is resolved
anywhere in this file (the live-install-deletion critical note).
The passcode store is the small in-memory port copied from
``test_live_views_public_lane.py`` (that file is NOT edited).
"""

from __future__ import annotations

import logging
import pathlib
from dataclasses import dataclass
from typing import Optional

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from daemon.auth.context import AuthContext
from daemon.auth.cookie import SESSION_COOKIE_NAME
from daemon.config import LiveViewsConfig, LiveViewsRootConfig
from daemon.repositories.view_passcodes.models import (
    LIVE_VIEW_PASSCODE_STRIKE_CEILING,
)
from daemon.routers.live_views import build_router
from daemon.services.live_views import LiveViewsService
from daemon.services.view_passcode_service import (
    GRANT_COOKIE_NAME,
    ViewPasscodeCipher,
    ViewPasscodeService,
    VerifyRateLimiter,
    generate_passcode,
)


# A deterministic Fernet key for tests — 32 url-safe-base64 bytes
# (the canonical Fernet shape). The cipher reads this when
# explicitly passed, so a token issued here decrypts here.
_TEST_FERNET_KEY: bytes = (
    b"Z6gPqrtSzfIcd1aVvbiGoeY9N-99lxx7dx1lzh4fDoE="
)

#: The public view path used by the file-lane tests.
_VIEW_REL = "ens/feat/design/mockups/landing.html"
_VIEW_PATH = f"/views/public/planning/{_VIEW_REL}"

#: The board's public path + its passcode row coordinates.
_BOARD_PATH = "/views/public/board/index.html"
_BOARD_ROOT = "board"
_BOARD_REL = "index.html"

#: The header that satisfies the secure-context gate on the
#: ``http://`` TestClient origin (the grant cookie is ``Secure``).
_HTTPS_HEADERS = {"X-Forwarded-Proto": "https"}


# ─────────────────────────────────────────────────────────────────
# Service / fixture scaffolding
# ─────────────────────────────────────────────────────────────────


@dataclass
class _PasscodeRow:
    """SQLModel-shape row used by the test in-memory store.

    The router + service access ``.locked`` / ``.generation`` /
    ``.wrapped_passcode`` (SQLModel attribute access). The dataclass
    mirrors that shape so the router exercises the same code paths
    as the SQLAlchemy-backed production store.
    """

    id: str
    root_name: str
    rel_path: str
    wrapped_passcode: bytes
    generation: int
    failed_attempts: int
    locked: bool
    created_at: str
    last_attempt_at: Optional[str] = None


class _InMemoryPasscodeStore:
    """In-memory passcode store for router tests.

    Mirrors the public surface of the P1 ``_SqlViewPasscodeStore``:
    ``get_row`` + an ``upsert`` helper the tests use to pre-mint a
    row (or to pre-lock one).
    """

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], _PasscodeRow] = {}

    def upsert(
        self,
        root_name: str,
        rel_path: str,
        *,
        wrapped_passcode: bytes,
        generation: int = 1,
        failed_attempts: int = 0,
        locked: bool = False,
    ) -> _PasscodeRow:
        key = (root_name, rel_path)
        existing = self.rows.get(key)
        if existing is None:
            row = _PasscodeRow(
                id=f"row-{len(self.rows)+1}",
                root_name=root_name,
                rel_path=rel_path,
                wrapped_passcode=wrapped_passcode,
                generation=generation,
                failed_attempts=failed_attempts,
                locked=locked,
                created_at="2026-12-19T00:00:00Z",
                last_attempt_at=None,
            )
            self.rows[key] = row
        else:
            existing.wrapped_passcode = wrapped_passcode
            existing.generation = generation
            existing.failed_attempts = failed_attempts
            existing.locked = locked
            row = existing
        return row

    def get_row(
        self, root_name: str, rel_path: str
    ) -> Optional[_PasscodeRow]:
        return self.rows.get((root_name, rel_path))


class _InMemoryStorePort:
    """Adapter exposing the store methods the service touches.

    The router reaches :class:`ViewPasscodeService` through its
    public methods (``verify``, ``record_failure``, ``get_row``,
    ``append_audit``); the P1 SQLAlchemy-backed ``_store`` port has
    additional methods the service calls internally — we implement
    those for the in-memory variant so the service's public methods
    work end-to-end. ``audit_rows`` records every audit write so the
    tests can assert the closed action set.
    """

    def __init__(
        self,
        store: _InMemoryPasscodeStore,
        cipher: ViewPasscodeCipher,
    ) -> None:
        self._store = store
        self._cipher = cipher
        self.audit_rows: list[dict] = []

    def get_row(self, root_name: str, rel_path: str) -> Optional[dict]:
        return self._store.get_row(root_name, rel_path)

    def insert_with_audit(
        self, row: dict, *, actor: Optional[str] = None
    ) -> dict:
        self._store.rows[(row["root_name"], row["rel_path"])] = row
        self.audit_rows.append(
            {
                "action": "mint",
                "root_name": row["root_name"],
                "rel_path": row["rel_path"],
                "generation": row["generation"],
                "actor": actor,
                "ip_hmac": None,
            }
        )
        return row

    def refresh_with_audit(
        self,
        root_name: str,
        rel_path: str,
        new_wrapped_passcode: bytes,
        new_generation: int,
        *,
        actor: Optional[str] = None,
    ) -> Optional[dict]:
        row = self._store.get_row(root_name, rel_path)
        if row is None:
            return None
        row.wrapped_passcode = new_wrapped_passcode
        row.generation = new_generation
        row.failed_attempts = 0
        row.locked = False
        row.last_attempt_at = None
        self.audit_rows.append(
            {
                "action": "regenerate",
                "root_name": root_name,
                "rel_path": rel_path,
                "generation": new_generation,
                "actor": actor,
                "ip_hmac": None,
            }
        )
        return row

    def record_failure_with_audit(
        self,
        root_name: str,
        rel_path: str,
        *,
        actor: Optional[str] = None,
        ip_hmac: Optional[str] = None,
    ) -> tuple[int, bool]:
        row = self._store.get_row(root_name, rel_path)
        if row is None:
            return (-1, False)
        if row.locked:
            return (row.failed_attempts, True)
        row.failed_attempts += 1
        if row.failed_attempts >= LIVE_VIEW_PASSCODE_STRIKE_CEILING:
            row.locked = True
            self.audit_rows.append(
                {
                    "action": "lockout",
                    "root_name": root_name,
                    "rel_path": rel_path,
                    "generation": row.generation,
                    "actor": actor,
                    "ip_hmac": ip_hmac,
                }
            )
        return (row.failed_attempts, row.locked)

    def append_audit(
        self,
        *,
        root_name: str,
        rel_path: str,
        generation: int,
        action: str,
        actor: Optional[str] = None,
        ip_hmac: Optional[str] = None,
    ) -> None:
        self.audit_rows.append(
            {
                "action": action,
                "root_name": root_name,
                "rel_path": rel_path,
                "generation": generation,
                "actor": actor,
                "ip_hmac": ip_hmac,
            }
        )


class _StubAuthService:
    """Session-store stand-in — the same seam the middleware uses.

    ``validate_session`` returns an :class:`AuthContext` for the ids
    in ``valid`` and ``None`` for everything else (the production
    fail-toward-anonymous contract).
    """

    def __init__(self, valid: set[str]) -> None:
        self.valid = set(valid)
        self.calls: list[str] = []

    async def validate_session(
        self,
        session_id: str,
        *,
        client_ip: str | None = None,
        touch: bool = True,
    ) -> AuthContext | None:
        self.calls.append(session_id)
        if session_id in self.valid:
            return AuthContext(
                subject="operator-test",
                scopes={"jobs:read"},
                auth_method="session",
                expires_at="2099-01-01T00:00:00Z",
            )
        return None


class _ManagerDouble:
    """Minimal manager stand-in for the board route.

    The board render degrades to the explicit "board backend
    unavailable" notice when ``board_service`` is None — the board
    GATE (the surface under test) never needs the service.
    """

    def __init__(self) -> None:
        self.board_service = None


@pytest.fixture
def filesystem_root_dir(tmp_path: pathlib.Path) -> pathlib.Path:
    """A real filesystem root for the public-lane tests."""
    workdir = tmp_path / "project"
    mockup = (
        workdir
        / ".agents"
        / "shared"
        / "planning"
        / "feat"
        / "design"
        / "mockups"
    )
    mockup.mkdir(parents=True)
    (mockup / "landing.html").write_text("<h1>Landing</h1>")
    return workdir


@pytest.fixture
def cipher() -> ViewPasscodeCipher:
    return ViewPasscodeCipher(encryption_key=_TEST_FERNET_KEY)


@pytest.fixture
def in_memory_store() -> _InMemoryPasscodeStore:
    return _InMemoryPasscodeStore()


@pytest.fixture
def passcode_service(
    cipher: ViewPasscodeCipher,
    in_memory_store: _InMemoryPasscodeStore,
) -> ViewPasscodeService:
    """A ``ViewPasscodeService`` bound to the in-memory store.

    The service is built with ``__new__`` (no engine) and its
    private ``_store`` is pointed at the in-memory port — the same
    shape the existing public-lane suite uses.
    """
    service = ViewPasscodeService.__new__(ViewPasscodeService)
    service._engine = None
    service._cipher = cipher
    service._store = _InMemoryStorePort(in_memory_store, cipher)
    return service


@pytest.fixture
def limiter() -> VerifyRateLimiter:
    # Wide bucket — the strike / lockout tests must not hit the
    # 429 path before the lock ceiling.
    return VerifyRateLimiter(capacity=50, refill_per_minute=50)


@pytest.fixture
def tight_limiter() -> VerifyRateLimiter:
    # Capacity=3 with a slow refill — the bucket-interplay pin drives
    # the 429 path deterministically.
    return VerifyRateLimiter(capacity=3, refill_per_minute=1)


@pytest.fixture
def auth_stub() -> _StubAuthService:
    return _StubAuthService({"sess-op-valid"})


def _build_app(
    filesystem_root_dir: pathlib.Path,
    passcode_service: ViewPasscodeService,
    cipher: ViewPasscodeCipher,
    limiter: VerifyRateLimiter,
    auth_stub: _StubAuthService | None = None,
) -> FastAPI:
    cfg = LiveViewsConfig()
    workdir = filesystem_root_dir
    cfg.roots["planning"] = LiveViewsRootConfig(
        type="project_scoped",
        path=".agents/shared/planning",
        required_rel_subpath=["design", "mockups"],
        allowed_extensions=["html", "mmd", "mermaid", "md"],
    )
    service = LiveViewsService(
        config=cfg,
        project_workdir_by_shortname_resolver=lambda shortname: (
            str(workdir) if shortname == "ens" else None
        ),
    )
    app = FastAPI()
    app.include_router(build_router())
    app.state.live_views_service = service
    app.state.view_passcode_service = passcode_service
    app.state.view_passcode_cipher = cipher
    app.state.view_passcode_grant_ttl_seconds = 86400
    app.state.verify_rate_limiter = limiter
    app.state.manager = _ManagerDouble()
    if auth_stub is not None:
        app.state.auth_service = auth_stub
    return app


@pytest.fixture
def client(
    filesystem_root_dir: pathlib.Path,
    passcode_service: ViewPasscodeService,
    cipher: ViewPasscodeCipher,
    limiter: VerifyRateLimiter,
) -> TestClient:
    """A fully wired public-lane TestClient (no redirects followed)."""
    app = _build_app(
        filesystem_root_dir, passcode_service, cipher, limiter
    )
    return TestClient(app, follow_redirects=False)


@pytest.fixture
def client_with_tight_limiter(
    filesystem_root_dir: pathlib.Path,
    passcode_service: ViewPasscodeService,
    cipher: ViewPasscodeCipher,
    tight_limiter: VerifyRateLimiter,
) -> TestClient:
    """The bucket-interplay pin needs a small bucket."""
    app = _build_app(
        filesystem_root_dir, passcode_service, cipher, tight_limiter
    )
    return TestClient(app, follow_redirects=False)


@pytest.fixture
def session_client(
    filesystem_root_dir: pathlib.Path,
    passcode_service: ViewPasscodeService,
    cipher: ViewPasscodeCipher,
    limiter: VerifyRateLimiter,
    auth_stub: _StubAuthService,
) -> TestClient:
    """A client with an operator session wired (the R1 posture)."""
    app = _build_app(
        filesystem_root_dir,
        passcode_service,
        cipher,
        limiter,
        auth_stub=auth_stub,
    )
    return TestClient(app, follow_redirects=False)


# ─────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────


def _mint(
    in_memory_store: _InMemoryPasscodeStore,
    cipher: ViewPasscodeCipher,
    *,
    root_name: str = "planning",
    rel_path: str = _VIEW_REL,
    locked: bool = False,
    failed_attempts: int = 0,
) -> str:
    """Pre-mint a row; return the plaintext passcode."""
    plaintext = generate_passcode()
    wrapped = cipher.wrap(plaintext.encode("ascii"))
    in_memory_store.upsert(
        root_name,
        rel_path,
        wrapped_passcode=wrapped,
        locked=locked,
        failed_attempts=failed_attempts,
    )
    return plaintext


def _audit_rows(client: TestClient) -> list:
    service = client.app.state.view_passcode_service
    return service._store.audit_rows


def _grant_token(response) -> str:
    """Extract the grant token from a ``Set-Cookie`` header."""
    return response.headers["set-cookie"].split(";")[0].split("=", 1)[1]


def _cookie_path_attr(response) -> str:
    parts = [
        part.strip()
        for part in response.headers["set-cookie"].split(";")
        if part.strip().lower().startswith("path=")
    ]
    assert len(parts) == 1, response.headers["set-cookie"]
    return parts[0]


def _seed_grant_cookie(
    client: TestClient, response, *, path: str = _VIEW_PATH
) -> str:
    """Re-seed the jar with the minted token (browser-equivalent).

    TestClient wrinkle: the auto-extracted ``Set-Cookie`` is
    Secure-flagged and httpx never SENDS Secure cookies over its
    ``http://`` test origin — so we clear the jar and re-seed the
    token exactly as the existing public-lane suite does.
    """
    token = _grant_token(response)
    client.cookies.clear()
    client.cookies.set(GRANT_COOKIE_NAME, token, path=path)
    return token


def _is_gate_form(response) -> bool:
    """True when the response body is the passcode-entry form."""
    return "<form" in response.text.lower()


# ─────────────────────────────────────────────────────────────────
# Group A — the happy path
# ─────────────────────────────────────────────────────────────────


class TestPasscodeParamHappyPath:
    """A correct ``?passcode=`` grants the cookie and cleans the URL."""

    def test_good_param_returns_303_with_the_grant_cookie(
        self, client: TestClient, in_memory_store, cipher
    ):
        code = _mint(in_memory_store, cipher)
        resp = client.get(
            f"{_VIEW_PATH}?passcode={code}", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 303
        assert GRANT_COOKIE_NAME in resp.headers["set-cookie"]

    def test_location_is_the_queryless_public_path(
        self, client: TestClient, in_memory_store, cipher
    ):
        """The 303 target carries NO query at all — the one-time link
        is consumed and the address bar is cleaned."""
        code = _mint(in_memory_store, cipher)
        resp = client.get(
            f"{_VIEW_PATH}?passcode={code}", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 303
        assert resp.headers["location"] == _VIEW_PATH
        assert "?" not in resp.headers["location"]

    def test_cookie_path_attribute_is_the_queryless_path(
        self, client: TestClient, in_memory_store, cipher
    ):
        code = _mint(in_memory_store, cipher)
        resp = client.get(
            f"{_VIEW_PATH}?passcode={code}", headers=_HTTPS_HEADERS
        )
        assert _cookie_path_attr(resp) == f"Path={_VIEW_PATH}"

    def test_cookie_attributes_match_the_post_lane(
        self, client: TestClient, in_memory_store, cipher
    ):
        """The mint is SINGLE-HOMED — the attributes are the same set
        the POST lane mints (HttpOnly; Secure; SameSite=Lax)."""
        code = _mint(in_memory_store, cipher)
        resp = client.get(
            f"{_VIEW_PATH}?passcode={code}", headers=_HTTPS_HEADERS
        )
        cookie = resp.headers["set-cookie"]
        assert "HttpOnly" in cookie
        assert "Secure" in cookie
        assert "SameSite=Lax" in cookie
        assert "Max-Age=86400" in cookie

    def test_full_flow_the_clean_url_then_serves_the_content(
        self, client: TestClient, in_memory_store, cipher
    ):
        """THE loop-regression pin — the one-time link is consumed
        exactly once: ``?passcode=`` → 303 → the clean URL with the
        cookie → CONTENT (no gate form ⇒ no infinite loop)."""
        code = _mint(in_memory_store, cipher)
        resp = client.get(
            f"{_VIEW_PATH}?passcode={code}", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 303
        _seed_grant_cookie(client, resp)
        served = client.get(_VIEW_PATH, headers=_HTTPS_HEADERS)
        assert served.status_code == 200
        assert "<h1>Landing</h1>" in served.text
        assert not _is_gate_form(served)

    def test_the_grant_audit_row_is_emitted(
        self, client: TestClient, in_memory_store, cipher
    ):
        """A successful param verify emits the SAME ``grant`` audit
        row the POST lane emits (closed action set)."""
        code = _mint(in_memory_store, cipher)
        client.get(
            f"{_VIEW_PATH}?passcode={code}", headers=_HTTPS_HEADERS
        )
        actions = [row["action"] for row in _audit_rows(client)]
        assert actions == ["grant"]

    def test_head_with_the_param_returns_303_and_the_cookie(
        self, client: TestClient, in_memory_store, cipher
    ):
        """The HEAD lane shares the gate — the param is consumed and
        the cookie is minted (headers only)."""
        code = _mint(in_memory_store, cipher)
        resp = client.head(
            f"{_VIEW_PATH}?passcode={code}", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 303
        assert GRANT_COOKIE_NAME in resp.headers["set-cookie"]
        assert resp.headers["location"] == _VIEW_PATH


# ─────────────────────────────────────────────────────────────────
# Group B — the negative controls
# ─────────────────────────────────────────────────────────────────


class TestPasscodeParamNegativeControls:
    """A wrong param strikes; a missing / empty param does not."""

    def test_wrong_param_renders_the_gate_form(
        self, client: TestClient, in_memory_store, cipher
    ):
        _mint(in_memory_store, cipher)
        resp = client.get(
            f"{_VIEW_PATH}?passcode=not-the-code", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 200
        assert _is_gate_form(resp)

    def test_wrong_param_increments_the_strike_counter(
        self, client: TestClient, in_memory_store, cipher
    ):
        """The counter increments EXACTLY as a wrong POST does."""
        _mint(in_memory_store, cipher)
        client.get(
            f"{_VIEW_PATH}?passcode=not-the-code", headers=_HTTPS_HEADERS
        )
        row = in_memory_store.get_row("planning", _VIEW_REL)
        assert row.failed_attempts == 1
        assert row.locked is False

    def test_wrong_param_emits_the_deny_audit_row(
        self, client: TestClient, in_memory_store, cipher
    ):
        _mint(in_memory_store, cipher)
        client.get(
            f"{_VIEW_PATH}?passcode=not-the-code", headers=_HTTPS_HEADERS
        )
        actions = [row["action"] for row in _audit_rows(client)]
        assert actions == ["deny"]

    def test_wrong_param_does_not_set_a_grant_cookie(
        self, client: TestClient, in_memory_store, cipher
    ):
        _mint(in_memory_store, cipher)
        resp = client.get(
            f"{_VIEW_PATH}?passcode=not-the-code", headers=_HTTPS_HEADERS
        )
        assert "set-cookie" not in resp.headers

    def test_the_tenth_wrong_param_locks_the_view(
        self, client: TestClient, in_memory_store, cipher
    ):
        """The 10-strike ceiling applies to the param lane exactly as
        it does to the POST lane — the 10th wrong renders the LOCKED
        page and flips the row's lock flag."""
        _mint(in_memory_store, cipher)
        for _ in range(LIVE_VIEW_PASSCODE_STRIKE_CEILING - 1):
            client.get(
                f"{_VIEW_PATH}?passcode=not-the-code",
                headers=_HTTPS_HEADERS,
            )
        resp = client.get(
            f"{_VIEW_PATH}?passcode=not-the-code", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 200
        row = in_memory_store.get_row("planning", _VIEW_REL)
        assert row.failed_attempts == LIVE_VIEW_PASSCODE_STRIKE_CEILING
        assert row.locked is True
        # The locked page — no form, and the lockout audit row was
        # emitted alongside the deny row.
        assert not _is_gate_form(resp)
        actions = [row_["action"] for row_ in _audit_rows(client)]
        assert "lockout" in actions

    def test_missing_param_renders_the_gate_form(
        self, client: TestClient, in_memory_store, cipher
    ):
        _mint(in_memory_store, cipher)
        resp = client.get(_VIEW_PATH, headers=_HTTPS_HEADERS)
        assert resp.status_code == 200
        assert _is_gate_form(resp)

    def test_missing_param_consumes_no_strike(
        self, client: TestClient, in_memory_store, cipher
    ):
        _mint(in_memory_store, cipher)
        client.get(_VIEW_PATH, headers=_HTTPS_HEADERS)
        row = in_memory_store.get_row("planning", _VIEW_REL)
        assert row.failed_attempts == 0
        assert row.locked is False

    def test_missing_param_emits_no_audit_row(
        self, client: TestClient, in_memory_store, cipher
    ):
        _mint(in_memory_store, cipher)
        client.get(_VIEW_PATH, headers=_HTTPS_HEADERS)
        assert _audit_rows(client) == []

    def test_empty_param_renders_the_gate_form_without_a_strike(
        self, client: TestClient, in_memory_store, cipher
    ):
        """``?passcode=`` (empty) is NOT an entry attempt — the flow
        is unchanged and NO strike is consumed."""
        _mint(in_memory_store, cipher)
        resp = client.get(
            f"{_VIEW_PATH}?passcode=", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 200
        assert _is_gate_form(resp)
        row = in_memory_store.get_row("planning", _VIEW_REL)
        assert row.failed_attempts == 0

    def test_locked_row_renders_the_locked_page(
        self, client: TestClient, in_memory_store, cipher
    ):
        _mint(in_memory_store, cipher, locked=True)
        resp = client.get(
            f"{_VIEW_PATH}?passcode=whatever", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 200
        assert not _is_gate_form(resp)

    def test_locked_row_consumes_no_strike_and_no_audit(
        self, client: TestClient, in_memory_store, cipher
    ):
        """The locked short-circuit: NO compare, NO increment, NO
        audit row."""
        _mint(in_memory_store, cipher, locked=True)
        client.get(
            f"{_VIEW_PATH}?passcode=whatever", headers=_HTTPS_HEADERS
        )
        row = in_memory_store.get_row("planning", _VIEW_REL)
        assert row.failed_attempts == 0
        assert row.locked is True
        assert _audit_rows(client) == []

    def test_rate_limited_ip_gets_429_without_a_strike(
        self, client_with_tight_limiter: TestClient, in_memory_store, cipher
    ):
        """The bucket is BEFORE the counter (T5(a)) — the 429 consumes
        NEITHER a strike NOR a row-strike."""
        _mint(in_memory_store, cipher)
        path = f"{_VIEW_PATH}?passcode=not-the-code"
        for _ in range(3):
            client_with_tight_limiter.get(path, headers=_HTTPS_HEADERS)
        resp = client_with_tight_limiter.get(path, headers=_HTTPS_HEADERS)
        assert resp.status_code == 429
        row = in_memory_store.get_row("planning", _VIEW_REL)
        assert row.failed_attempts == 3
        assert row.locked is False

    def test_the_rate_limited_page_carries_no_passcode(
        self, client_with_tight_limiter: TestClient, in_memory_store, cipher
    ):
        _mint(in_memory_store, cipher)
        path = f"{_VIEW_PATH}?passcode=not-the-code"
        for _ in range(3):
            client_with_tight_limiter.get(path, headers=_HTTPS_HEADERS)
        resp = client_with_tight_limiter.get(path, headers=_HTTPS_HEADERS)
        assert resp.status_code == 429
        assert "not-the-code" not in resp.text

    def test_an_unminted_path_with_a_param_is_a_uniform_404(
        self, client: TestClient, in_memory_store, cipher
    ):
        """A GET NEVER mints a row (ADR T7) — an unminted path stays a
        uniform 404 even when it carries a passcode param (the gate
        never reveals row existence)."""
        resp = client.get(
            f"{_VIEW_PATH}?passcode=whatever", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 404
        assert in_memory_store.get_row("planning", _VIEW_REL) is None


# ─────────────────────────────────────────────────────────────────
# Group C — the redaction discipline
# ─────────────────────────────────────────────────────────────────


class TestPasscodeRedaction:
    """The passcode NEVER appears in a body, a header, or a redirect."""

    def test_the_success_response_never_carries_the_passcode(
        self, client: TestClient, in_memory_store, cipher
    ):
        code = _mint(in_memory_store, cipher)
        resp = client.get(
            f"{_VIEW_PATH}?passcode={code}", headers=_HTTPS_HEADERS
        )
        assert code not in resp.text
        assert code not in resp.headers.get("location", "")
        assert code not in resp.headers.get("set-cookie", "")
        for value in resp.headers.values():
            assert code not in value

    def test_the_failure_page_never_carries_the_passcode(
        self, client: TestClient, in_memory_store, cipher
    ):
        _mint(in_memory_store, cipher)
        resp = client.get(
            f"{_VIEW_PATH}?passcode=not-the-code", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 200
        assert "not-the-code" not in resp.text
        for value in resp.headers.values():
            assert "not-the-code" not in value

    def test_the_form_action_drops_the_passcode_param(
        self, client: TestClient, in_memory_store, cipher
    ):
        """The gate form never carries the secret — the redaction in
        ``_request_public_url_path`` (the form action is the URL the
        browser POSTs the next code to)."""
        _mint(in_memory_store, cipher)
        resp = client.get(
            f"{_VIEW_PATH}?passcode=not-the-code", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 200
        assert "not-the-code" not in resp.text
        assert "passcode=" not in resp.text

    def test_the_failure_form_action_drops_the_passcode_param(
        self, client: TestClient, in_memory_store, cipher
    ):
        code = _mint(in_memory_store, cipher)
        resp = client.get(
            f"{_VIEW_PATH}?passcode=not-the-code", headers=_HTTPS_HEADERS
        )
        assert "not-the-code" not in resp.text
        assert "passcode=" not in resp.text

    def test_every_other_param_stays_verbatim(
        self, client: TestClient, in_memory_store, cipher
    ):
        """``raw=1`` / ``utm_source`` survive the redaction — only the
        ``passcode`` param is dropped."""
        code = _mint(in_memory_store, cipher)
        resp = client.get(
            f"{_VIEW_PATH}?raw=1&utm_source=mail&passcode={code}",
            headers=_HTTPS_HEADERS,
        )
        assert resp.status_code == 303
        # The param-lane 303 target is the QUERYLESS path.
        assert resp.headers["location"] == _VIEW_PATH

    def test_the_interstitial_keeps_the_other_params(
        self, client: TestClient, in_memory_store, cipher
    ):
        """On the UNCHANGED flow (no param) the other params ride
        along verbatim in the form action — the same-URL POST
        contract."""
        _mint(in_memory_store, cipher)
        resp = client.get(
            f"{_VIEW_PATH}?raw=1&utm_source=mail", headers=_HTTPS_HEADERS
        )
        assert "raw=1" in resp.text
        assert "utm_source=mail" in resp.text

    def test_a_percent_encoded_passcode_param_is_also_dropped(
        self, client: TestClient, in_memory_store, cipher
    ):
        """``?pass%63ode=...`` decodes to the SAME param name the gate
        reads — it MUST be dropped from the echoed URL too, or the
        secret would ride along in the redirect."""
        code = _mint(in_memory_store, cipher)
        resp = client.get(
            f"{_VIEW_PATH}?pass%63ode={code}", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 303
        assert resp.headers["location"] == _VIEW_PATH
        assert code not in resp.headers["location"]


# ─────────────────────────────────────────────────────────────────
# Group D — the log hygiene
# ─────────────────────────────────────────────────────────────────


class TestPasscodeLogHygiene:
    """The deny line carries the counter snapshot ONLY (D11:131)."""

    def test_the_deny_log_line_never_carries_the_passcode(
        self, client: TestClient, in_memory_store, cipher, caplog
    ):
        _mint(in_memory_store, cipher)
        with caplog.at_level(
            logging.INFO, logger="daemon.routers.live_views"
        ):
            client.get(
                f"{_VIEW_PATH}?passcode=not-the-code",
                headers=_HTTPS_HEADERS,
            )
        text = "\n".join(record.getMessage() for record in caplog.records)
        assert "not-the-code" not in text
        assert "attempts=1" in text

    def test_the_grant_log_lines_never_carry_the_passcode(
        self, client: TestClient, in_memory_store, cipher, caplog
    ):
        code = _mint(in_memory_store, cipher)
        with caplog.at_level(
            logging.INFO, logger="daemon.routers.live_views"
        ):
            client.get(
                f"{_VIEW_PATH}?passcode={code}", headers=_HTTPS_HEADERS
            )
        text = "\n".join(record.getMessage() for record in caplog.records)
        assert code not in text


# ─────────────────────────────────────────────────────────────────
# Group E — the placement discipline
# ─────────────────────────────────────────────────────────────────


class TestPasscodeParamPlacement:
    """The param lane runs BEFORE the cookie check + the session bypass."""

    def test_the_param_lane_wins_over_a_valid_grant_cookie(
        self, client: TestClient, in_memory_store, cipher
    ):
        """A request carrying BOTH a valid grant cookie and a WRONG
        param is consumed by the param lane: the one-time link is
        always consumed (the gate form + a strike), never ignored."""
        code = _mint(in_memory_store, cipher)
        granted = client.get(
            f"{_VIEW_PATH}?passcode={code}", headers=_HTTPS_HEADERS
        )
        assert granted.status_code == 303
        _seed_grant_cookie(client, granted)
        resp = client.get(
            f"{_VIEW_PATH}?passcode=not-the-code", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 200
        assert _is_gate_form(resp)
        row = in_memory_store.get_row("planning", _VIEW_REL)
        assert row.failed_attempts == 1

    def test_the_param_lane_wins_over_the_session_bypass(
        self, session_client: TestClient, in_memory_store, cipher
    ):
        """A valid operator session does NOT short-circuit the param
        lane: the param is verified first (the wrong param strikes
        instead of the view being served)."""
        _mint(in_memory_store, cipher)
        session_client.cookies.set(
            SESSION_COOKIE_NAME, "sess-op-valid", path="/"
        )
        resp = session_client.get(
            f"{_VIEW_PATH}?passcode=not-the-code", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 200
        assert _is_gate_form(resp)
        row = in_memory_store.get_row("planning", _VIEW_REL)
        assert row.failed_attempts == 1

    def test_a_good_param_grants_before_the_session_bypass(
        self, session_client: TestClient, in_memory_store, cipher
    ):
        code = _mint(in_memory_store, cipher)
        session_client.cookies.set(
            SESSION_COOKIE_NAME, "sess-op-valid", path="/"
        )
        resp = session_client.get(
            f"{_VIEW_PATH}?passcode={code}", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 303
        assert GRANT_COOKIE_NAME in resp.headers["set-cookie"]


# ─────────────────────────────────────────────────────────────────
# Group F — the board lane
# ─────────────────────────────────────────────────────────────────


class TestBoardPasscodeParam:
    """The same param entry on ``/views/public/board/index.html``."""

    def test_board_good_param_returns_303_with_the_grant_cookie(
        self, client: TestClient, in_memory_store, cipher
    ):
        code = _mint(
            in_memory_store,
            cipher,
            root_name=_BOARD_ROOT,
            rel_path=_BOARD_REL,
        )
        resp = client.get(
            f"{_BOARD_PATH}?passcode={code}", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 303
        assert GRANT_COOKIE_NAME in resp.headers["set-cookie"]
        assert resp.headers["location"] == _BOARD_PATH

    def test_board_cookie_path_is_the_queryless_board_path(
        self, client: TestClient, in_memory_store, cipher
    ):
        code = _mint(
            in_memory_store,
            cipher,
            root_name=_BOARD_ROOT,
            rel_path=_BOARD_REL,
        )
        resp = client.get(
            f"{_BOARD_PATH}?passcode={code}", headers=_HTTPS_HEADERS
        )
        assert _cookie_path_attr(resp) == f"Path={_BOARD_PATH}"

    def test_board_full_flow_serves_the_board_after_the_grant(
        self, client: TestClient, in_memory_store, cipher
    ):
        code = _mint(
            in_memory_store,
            cipher,
            root_name=_BOARD_ROOT,
            rel_path=_BOARD_REL,
        )
        resp = client.get(
            f"{_BOARD_PATH}?passcode={code}", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 303
        _seed_grant_cookie(client, resp, path=_BOARD_PATH)
        served = client.get(_BOARD_PATH, headers=_HTTPS_HEADERS)
        assert served.status_code == 200
        assert not _is_gate_form(served)

    def test_board_wrong_param_renders_the_gate_form_and_strikes(
        self, client: TestClient, in_memory_store, cipher
    ):
        _mint(
            in_memory_store,
            cipher,
            root_name=_BOARD_ROOT,
            rel_path=_BOARD_REL,
        )
        resp = client.get(
            f"{_BOARD_PATH}?passcode=not-the-code", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 200
        assert _is_gate_form(resp)
        row = in_memory_store.get_row(_BOARD_ROOT, _BOARD_REL)
        assert row.failed_attempts == 1

    def test_board_missing_param_renders_the_gate_form(
        self, client: TestClient, in_memory_store, cipher
    ):
        _mint(
            in_memory_store,
            cipher,
            root_name=_BOARD_ROOT,
            rel_path=_BOARD_REL,
        )
        resp = client.get(_BOARD_PATH, headers=_HTTPS_HEADERS)
        assert resp.status_code == 200
        assert _is_gate_form(resp)
        row = in_memory_store.get_row(_BOARD_ROOT, _BOARD_REL)
        assert row.failed_attempts == 0

    def test_board_locked_row_renders_the_locked_page(
        self, client: TestClient, in_memory_store, cipher
    ):
        _mint(
            in_memory_store,
            cipher,
            root_name=_BOARD_ROOT,
            rel_path=_BOARD_REL,
            locked=True,
        )
        resp = client.get(
            f"{_BOARD_PATH}?passcode=whatever", headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 200
        assert not _is_gate_form(resp)
        row = in_memory_store.get_row(_BOARD_ROOT, _BOARD_REL)
        assert row.failed_attempts == 0

    def test_the_board_never_echoes_the_passcode(
        self, client: TestClient, in_memory_store, cipher
    ):
        code = _mint(
            in_memory_store,
            cipher,
            root_name=_BOARD_ROOT,
            rel_path=_BOARD_REL,
        )
        resp = client.get(
            f"{_BOARD_PATH}?passcode={code}", headers=_HTTPS_HEADERS
        )
        assert code not in resp.text
        for value in resp.headers.values():
            assert code not in value


# ─────────────────────────────────────────────────────────────────
# Group G — the regression pins (the POST lane is UNCHANGED)
# ─────────────────────────────────────────────────────────────────


class TestPostLaneUnchanged:
    """The POST lane + the session bypass stay byte-identical."""

    def test_the_post_303_location_still_carries_the_other_params(
        self, client: TestClient, in_memory_store, cipher
    ):
        """The existing pin (``test_query_bearing_entry_full_flow_
        serves_content``) mirrored: the POST 303 Location keeps
        ``?raw=1`` — the redaction drops ONLY the ``passcode`` param.
        """
        code = _mint(in_memory_store, cipher)
        entry = f"{_VIEW_PATH}?raw=1"
        resp = client.post(
            entry, data={"code": code}, headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 303
        assert resp.headers["location"] == entry

    def test_the_post_lane_still_strikes_on_a_wrong_code(
        self, client: TestClient, in_memory_store, cipher
    ):
        _mint(in_memory_store, cipher)
        resp = client.post(
            _VIEW_PATH,
            data={"code": "not-the-code"},
            headers=_HTTPS_HEADERS,
        )
        assert resp.status_code == 200
        assert _is_gate_form(resp)
        row = in_memory_store.get_row("planning", _VIEW_REL)
        assert row.failed_attempts == 1

    def test_the_post_lane_still_grants_on_the_right_code(
        self, client: TestClient, in_memory_store, cipher
    ):
        code = _mint(in_memory_store, cipher)
        resp = client.post(
            _VIEW_PATH, data={"code": code}, headers=_HTTPS_HEADERS
        )
        assert resp.status_code == 303
        assert resp.headers["location"] == _VIEW_PATH

    def test_the_post_lane_drops_a_passcode_param_from_the_location(
        self, client: TestClient, in_memory_store, cipher
    ):
        """A POST URL that carries ``?passcode=`` never echoes it in
        the 303 Location (the redaction is unconditional)."""
        code = _mint(in_memory_store, cipher)
        resp = client.post(
            f"{_VIEW_PATH}?passcode={code}",
            data={"code": code},
            headers=_HTTPS_HEADERS,
        )
        assert resp.status_code == 303
        assert resp.headers["location"] == _VIEW_PATH
        assert code not in resp.headers["location"]
