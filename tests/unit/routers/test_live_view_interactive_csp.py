"""Unit tests — the interactive (Q&A) page's OWN per-page CSP.

THE MECHANISM (measured, 2026-12-12): the interactive Q&A page is a
FILE in the live-views ``reports`` root, so the root-level CSP
(``sandbox allow-scripts``) applies to it. That directive makes the
document OPAQUE-ORIGIN (no ``allow-same-origin``), so the page's own
fetch of ``/views/public/interactive/<id>/state`` is CROSS-ORIGIN
(``Origin: null``) ⇒ the browser preflights it ⇒ the app-wide
CORSMiddleware answers 400 "Disallowed CORS origin" with no ACAO ⇒
the browser blocks it ⇒ the page shows "Failed to load state".

THE FIX (this lane): the interactive page is served as a SAME-ORIGIN
document whose posture is CSP-ONLY — a per-page CSP with a nonce-gated
``script-src`` / ``style-src``, a ``connect-src`` naming its own
origin, and NO ``sandbox`` directive (the page keeps its normal origin
— that IS the fix). No app-wide change: no middleware, no CORS, no
config knob. The nonce is minted PER REQUEST and substituted into the
SERVED COPY of the bytes; the file on disk is never rewritten.

The tests drive the PUBLIC lane end-to-end (``/views/public/reports/
<rel>`` — the URL the publish tool mints), with a real
``LiveViewsService`` (a ``reports`` filesystem root), a real
``ViewPasscodeCipher`` + a valid grant cookie, and a duck-typed
interactive service double on ``app.state`` (the router never imports
the service module).

Test inventory:

* Group A — the interactive page: the CSP names a nonce, carries NO
  ``unsafe-inline`` and NO ``sandbox``, ``connect-src`` starts with
  ``'self'``, the directive order is exact, the body carries NO
  ``__CSP_NONCE__`` and the SAME nonce the CSP names, and the response
  is ``Cache-Control: no-store``. The ROOT GUARD is pinned here too:
  a NON-reports root performs ZERO lookups (the service is never
  consulted — no per-request DB round-trip for a hit that cannot
  exist).
* Group B — an ORDINARY reports page: the CSP equals
  ``_raw_lane_csp_headers("reports")`` byte-for-byte and the body is
  unmodified.
* Group C — the service is MISSING / has no ``find_view_by_path`` /
  the lookup RAISES: the ordinary CSP, byte-for-byte (fail closed).
* Group D — two requests: two DIFFERENT nonces.
* Group E — the file on disk still carries the placeholder (the
  substitution happens on the served copy ONLY).
* Group F — the REAL service's lookup contract: exact match returns
  the view, a miss returns ``None``, and a broken engine NEVER
  raises out.
"""

from __future__ import annotations

import json
import pathlib
import re
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from daemon.config import LiveViewsConfig, LiveViewsRootConfig
from daemon.routers.live_views import _raw_lane_csp_headers, build_router
from daemon.services.live_views import LiveViewsService
from daemon.services.view_passcode_service import (
    GRANT_COOKIE_NAME,
    ViewPasscodeCipher,
    ViewPasscodeService,
    VerifyRateLimiter,
    issue_grant_cookie,
)


# A deterministic Fernet key for the tests (the canonical Fernet
# shape) — avoids the ``SYSTEM_ENCRYPTION_KEY`` env dance in every
# fixture. The cookie issued here decrypts here.
_TEST_FERNET_KEY: bytes = (
    b"Z6gPqrtSzfIcd1aVvbiGoeY9N-99lxx7dx1lzh4fDoE="
)

#: The live-views root the daemon injects for agent-written pages.
_ROOT = "reports"

#: The interactive page's rel path (published by ``view_qa_publish``).
_INTERACTIVE_REL = "qa/interactive.html"

#: An ordinary (non-interactive) page in the same root.
_ORDINARY_REL = "qa/ordinary.html"

#: A SECOND root — the counter-case for the root guard: the
#: interactive lookup must never run for it (no per-request DB
#: round-trip for a hit that cannot exist).
_OTHER_ROOT = "other"
_OTHER_REL = "page.html"

# The interactive page template's shape — the template module's
# CONTRACT: the nonce placeholder rides the ``<style>`` and
# ``<script>`` tags. The router substitutes the literal on the
# served copy.
_INTERACTIVE_BODY = (
    "<!DOCTYPE html>\n"
    "<html lang=\"en\">\n"
    "<head>\n"
    '<style nonce="__CSP_NONCE__">body { color: #111; }</style>\n'
    "</head>\n"
    "<body>\n"
    '<script nonce="__CSP_NONCE__">const TOKEN = "t";</script>\n'
    "</body>\n"
    "</html>\n"
)

_ORDINARY_BODY = (
    "<!DOCTYPE html>\n<html lang=\"en\">\n<body><h1>ordinary</h1></body>\n</html>\n"
)


# ─────────────────────────────────────────────────────────────────
# Doubles
# ─────────────────────────────────────────────────────────────────


class _StubPasscodeService(ViewPasscodeService):
    """A ``ViewPasscodeService`` whose ``get_row`` is a dict lookup.

    The router resolves the passcode service with an
    ``isinstance(..., ViewPasscodeService)`` check, so the double
    MUST be a real subclass — but the public GET path only ever
    calls ``get_row``.
    """

    def __init__(self, rows: dict[tuple[str, str], Any]) -> None:
        self._rows = rows

    def get_row(self, root: str, rel: str):
        return self._rows.get((root, rel))


class _FakeInteractiveService:
    """Duck-typed stand-in for ``LiveViewInteractiveService``.

    The router reads it from ``app.state`` and calls ONLY
    ``find_view_by_path`` (it never imports the service module).
    """

    def __init__(self, views: dict[tuple[str, str], Any]) -> None:
        self._views = views
        self.calls: list[tuple[str, str]] = []

    def find_view_by_path(self, root_name: str, rel_path: str):
        self.calls.append((root_name, rel_path))
        return self._views.get((root_name, rel_path))


class _RaisingInteractiveService:
    """An interactive service whose lookup blows up (fail-closed probe)."""

    def find_view_by_path(self, root_name: str, rel_path: str):
        raise RuntimeError("the lookup exploded")


class _NoMethodInteractiveService:
    """A service WITHOUT ``find_view_by_path`` (older sibling tree)."""


# ─────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────


@pytest.fixture
def reports_dir(tmp_path: pathlib.Path) -> pathlib.Path:
    """The daemon-managed ``reports`` root with two pages in it."""
    root = tmp_path / "reports"
    (root / "qa").mkdir(parents=True)
    (root / "qa" / "interactive.html").write_text(
        _INTERACTIVE_BODY, encoding="utf-8"
    )
    (root / "qa" / "ordinary.html").write_text(
        _ORDINARY_BODY, encoding="utf-8"
    )
    return root


@pytest.fixture
def _other_root_dir(tmp_path: pathlib.Path) -> pathlib.Path:
    """A SECOND (non-reports) root with one page in it."""
    root = tmp_path / "other"
    root.mkdir(parents=True)
    (root / _OTHER_REL).write_text(_ORDINARY_BODY, encoding="utf-8")
    return root


@pytest.fixture
def cipher() -> ViewPasscodeCipher:
    """A real cipher with the fixed test key."""
    return ViewPasscodeCipher(encryption_key=_TEST_FERNET_KEY)


def _build_service(
    reports_dir: pathlib.Path,
    *,
    external_base_url: str | None = None,
    other_dir: pathlib.Path | None = None,
) -> LiveViewsService:
    """A ``LiveViewsService`` with the ``reports`` root registered.

    ``other_dir`` (when given) registers a SECOND, non-reports
    filesystem root — the counter-case for the root guard.
    """
    cfg = LiveViewsConfig(external_base_url=external_base_url)
    cfg.roots[_ROOT] = LiveViewsRootConfig(
        type="filesystem",
        path=str(reports_dir),
        allowed_extensions=["html"],
    )
    if other_dir is not None:
        cfg.roots[_OTHER_ROOT] = LiveViewsRootConfig(
            type="filesystem",
            path=str(other_dir),
            allowed_extensions=["html"],
        )
    return LiveViewsService(config=cfg)


@pytest.fixture
def app(
    reports_dir: pathlib.Path,
    _other_root_dir: pathlib.Path,
    cipher: ViewPasscodeCipher,
) -> FastAPI:
    """A fresh app with the live-views router + the ``reports`` root."""
    application = FastAPI()
    application.include_router(build_router())
    application.state.live_views_service = _build_service(
        reports_dir, other_dir=_other_root_dir
    )
    application.state.view_passcode_service = _StubPasscodeService(
        {
            (_ROOT, _INTERACTIVE_REL): SimpleNamespace(
                generation=1, locked=False, wrapped_passcode=b""
            ),
            (_ROOT, _ORDINARY_REL): SimpleNamespace(
                generation=1, locked=False, wrapped_passcode=b""
            ),
            (_OTHER_ROOT, _OTHER_REL): SimpleNamespace(
                generation=1, locked=False, wrapped_passcode=b""
            ),
        }
    )
    application.state.view_passcode_cipher = cipher
    application.state.view_passcode_grant_ttl_seconds = 86400
    application.state.verify_rate_limiter = VerifyRateLimiter(
        capacity=5, refill_per_minute=5
    )
    return application


def _grant(
    client: TestClient,
    cipher: ViewPasscodeCipher,
    rel: str,
    root: str = _ROOT,
) -> None:
    """Give the client a valid grant cookie for ``rel``."""
    token = issue_grant_cookie(
        cipher=cipher,
        root_name=root,
        rel_path=rel,
        generation=1,
        ttl_seconds=86400,
    )
    client.cookies.set(GRANT_COOKIE_NAME, token.decode("ascii"))


def _fetch(
    app: FastAPI,
    cipher: ViewPasscodeCipher,
    rel: str,
    root: str = _ROOT,
) -> Any:
    """GET the public lane for ``rel`` with a valid grant cookie."""
    client = TestClient(app)
    _grant(client, cipher, rel, root)
    return client.get(f"/views/public/{root}/{rel}")


def _nonce_of(csp: str) -> str:
    """Extract the nonce the CSP names (the script-src one)."""
    match = re.search(r"script-src 'nonce-([^']+)'", csp)
    assert match is not None, f"no script-src nonce in {csp!r}"
    return match.group(1)


# ─────────────────────────────────────────────────────────────────
# Group A — the interactive page's own CSP
# ─────────────────────────────────────────────────────────────────


class TestInteractivePageCsp:
    """The interactive page is served with its OWN per-page CSP."""

    def test_interactive_page_carries_a_nonce_csp(
        self, app: FastAPI, cipher: ViewPasscodeCipher
    ):
        app.state.live_view_interactive_service = _FakeInteractiveService(
            {(_ROOT, _INTERACTIVE_REL): SimpleNamespace(id="view-1")}
        )
        resp = _fetch(app, cipher, _INTERACTIVE_REL)
        assert resp.status_code == 200
        csp = resp.headers["content-security-policy"]
        # The sandbox directive is GONE (that IS the fix — the page
        # keeps its normal origin, so its state fetch is same-origin).
        assert "sandbox" not in csp
        # The nonce gates the script + the style; no unsafe-inline.
        assert "unsafe-inline" not in csp
        assert "unsafe-eval" not in csp
        assert "script-src 'nonce-" in csp
        assert "style-src 'nonce-" in csp
        # The connect target is the page's own origin first.
        assert "connect-src 'self'" in csp
        # The body carries NO placeholder and the SAME nonce.
        assert "__CSP_NONCE__" not in resp.text
        nonce = _nonce_of(csp)
        assert f'<script nonce="{nonce}">' in resp.text
        assert f'<style nonce="{nonce}">' in resp.text
        # The page embeds the write token — it must never be cached.
        assert resp.headers["cache-control"] == "no-store"

    def test_interactive_csp_directive_order_is_exact(
        self, app: FastAPI, cipher: ViewPasscodeCipher
    ):
        app.state.live_view_interactive_service = _FakeInteractiveService(
            {(_ROOT, _INTERACTIVE_REL): SimpleNamespace(id="view-1")}
        )
        resp = _fetch(app, cipher, _INTERACTIVE_REL)
        csp = resp.headers["content-security-policy"]
        nonce = _nonce_of(csp)
        assert csp == (
            "default-src 'none'; "
            f"script-src 'nonce-{nonce}'; "
            f"style-src 'nonce-{nonce}'; "
            "connect-src 'self'; "
            "form-action 'none'; "
            "base-uri 'none'; "
            "frame-ancestors 'none'; "
            "frame-src 'self'"
        )

    def test_declared_external_base_joins_connect_src(
        self, app: FastAPI, cipher: ViewPasscodeCipher, reports_dir: pathlib.Path
    ):
        """A declared API origin is appended to ``connect-src``."""
        app.state.live_views_service = _build_service(
            reports_dir, external_base_url="https://www.ensem.dev"
        )
        app.state.live_view_interactive_service = _FakeInteractiveService(
            {(_ROOT, _INTERACTIVE_REL): SimpleNamespace(id="view-1")}
        )
        resp = _fetch(app, cipher, _INTERACTIVE_REL)
        csp = resp.headers["content-security-policy"]
        assert "connect-src 'self' https://www.ensem.dev" in csp
        # The origin is REDUCED to scheme://host[:port] — no path.
        assert "https://www.ensem.dev/" not in csp

    def test_lookup_is_asked_for_root_and_rel(
        self, app: FastAPI, cipher: ViewPasscodeCipher
    ):
        fake = _FakeInteractiveService(
            {(_ROOT, _INTERACTIVE_REL): SimpleNamespace(id="view-1")}
        )
        app.state.live_view_interactive_service = fake
        _fetch(app, cipher, _INTERACTIVE_REL)
        assert fake.calls == [(_ROOT, _INTERACTIVE_REL)]

    def test_non_reports_root_performs_no_lookup(
        self, app: FastAPI, cipher: ViewPasscodeCipher
    ):
        """The ROOT GUARD: a non-reports root never consults the service.

        ``view_qa_publish`` writes interactive pages into the
        ``reports`` root ONLY, so a hit can never exist elsewhere —
        and every other root's HTML must not pay a per-request DB
        round-trip for it.
        """
        fake = _FakeInteractiveService({})
        app.state.live_view_interactive_service = fake
        resp = _fetch(app, cipher, _OTHER_REL, root=_OTHER_ROOT)
        assert resp.status_code == 200
        # ZERO lookups for a non-reports root.
        assert fake.calls == []
        assert len(fake.calls) == 0
        # And the ordinary (root-less) CSP posture is unchanged: a
        # non-reports root carries no Content-Security-Policy at all.
        assert "content-security-policy" not in resp.headers


# ─────────────────────────────────────────────────────────────────
# Group B — an ordinary page keeps the root CSP
# ─────────────────────────────────────────────────────────────────


class TestOrdinaryPageUnchanged:
    """A page that is NOT an interactive view is untouched."""

    def test_ordinary_page_keeps_the_root_csp(
        self, app: FastAPI, cipher: ViewPasscodeCipher
    ):
        app.state.live_view_interactive_service = _FakeInteractiveService(
            {(_ROOT, _INTERACTIVE_REL): SimpleNamespace(id="view-1")}
        )
        resp = _fetch(app, cipher, _ORDINARY_REL)
        assert resp.status_code == 200
        expected = _raw_lane_csp_headers(_ROOT)["Content-Security-Policy"]
        assert resp.headers["content-security-policy"] == expected
        assert resp.content.decode("utf-8") == _ORDINARY_BODY
        assert resp.headers["cache-control"] == "private, max-age=60"


# ─────────────────────────────────────────────────────────────────
# Group C — fail closed
# ─────────────────────────────────────────────────────────────────


class TestFailClosed:
    """A MISS / a missing service / a raising lookup ⇒ ordinary CSP."""

    def test_service_missing_keeps_the_ordinary_csp(
        self, app: FastAPI, cipher: ViewPasscodeCipher
    ):
        # NOTE: no ``live_view_interactive_service`` on ``app.state``.
        resp = _fetch(app, cipher, _INTERACTIVE_REL)
        assert resp.status_code == 200
        expected = _raw_lane_csp_headers(_ROOT)["Content-Security-Policy"]
        assert resp.headers["content-security-policy"] == expected
        assert "__CSP_NONCE__" in resp.text

    def test_service_without_the_method_keeps_the_ordinary_csp(
        self, app: FastAPI, cipher: ViewPasscodeCipher
    ):
        app.state.live_view_interactive_service = (
            _NoMethodInteractiveService()
        )
        resp = _fetch(app, cipher, _INTERACTIVE_REL)
        assert resp.status_code == 200
        expected = _raw_lane_csp_headers(_ROOT)["Content-Security-Policy"]
        assert resp.headers["content-security-policy"] == expected

    def test_raising_lookup_keeps_the_ordinary_csp(
        self, app: FastAPI, cipher: ViewPasscodeCipher
    ):
        app.state.live_view_interactive_service = (
            _RaisingInteractiveService()
        )
        resp = _fetch(app, cipher, _INTERACTIVE_REL)
        assert resp.status_code == 200
        expected = _raw_lane_csp_headers(_ROOT)["Content-Security-Policy"]
        assert resp.headers["content-security-policy"] == expected
        assert "__CSP_NONCE__" in resp.text

    def test_miss_keeps_the_ordinary_csp(
        self, app: FastAPI, cipher: ViewPasscodeCipher
    ):
        app.state.live_view_interactive_service = _FakeInteractiveService({})
        resp = _fetch(app, cipher, _INTERACTIVE_REL)
        assert resp.status_code == 200
        expected = _raw_lane_csp_headers(_ROOT)["Content-Security-Policy"]
        assert resp.headers["content-security-policy"] == expected


# ─────────────────────────────────────────────────────────────────
# Group D — one nonce per request
# ─────────────────────────────────────────────────────────────────


class TestPerRequestNonce:
    """Every request gets its OWN nonce."""

    def test_two_requests_get_different_nonces(
        self, app: FastAPI, cipher: ViewPasscodeCipher
    ):
        app.state.live_view_interactive_service = _FakeInteractiveService(
            {(_ROOT, _INTERACTIVE_REL): SimpleNamespace(id="view-1")}
        )
        first = _fetch(app, cipher, _INTERACTIVE_REL)
        second = _fetch(app, cipher, _INTERACTIVE_REL)
        nonce_a = _nonce_of(first.headers["content-security-policy"])
        nonce_b = _nonce_of(second.headers["content-security-policy"])
        assert nonce_a != nonce_b
        assert f'nonce="{nonce_a}"' in first.text
        assert f'nonce="{nonce_b}"' in second.text


# ─────────────────────────────────────────────────────────────────
# Group E — the file on disk is never rewritten
# ─────────────────────────────────────────────────────────────────


class TestFileOnDiskUntouched:
    """The substitution happens on the SERVED COPY only."""

    def test_the_page_file_keeps_the_placeholder(
        self, app: FastAPI, cipher: ViewPasscodeCipher, reports_dir: pathlib.Path
    ):
        app.state.live_view_interactive_service = _FakeInteractiveService(
            {(_ROOT, _INTERACTIVE_REL): SimpleNamespace(id="view-1")}
        )
        resp = _fetch(app, cipher, _INTERACTIVE_REL)
        assert resp.status_code == 200
        on_disk = (reports_dir / "qa" / "interactive.html").read_text(
            encoding="utf-8"
        )
        assert on_disk == _INTERACTIVE_BODY
        assert "__CSP_NONCE__" in on_disk


# ─────────────────────────────────────────────────────────────────
# Group F — the REAL service's lookup contract
# ─────────────────────────────────────────────────────────────────


@pytest.fixture
def real_service(tmp_path: pathlib.Path):
    """A real ``LiveViewInteractiveService`` on a file-backed SQLite."""
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool
    from sqlmodel import SQLModel

    from daemon.services.live_view_interactive_service import (
        LiveViewInteractiveService,
    )

    engine = create_engine(
        f"sqlite:///{tmp_path / 'svc.sqlite'}",
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
    )
    SQLModel.metadata.create_all(engine)
    return LiveViewInteractiveService(engine=engine)


class TestServiceLookup:
    """``find_view_by_path`` — exact match, None on a miss, never raises."""

    def test_exact_match_returns_the_view(self, real_service):
        view_id, _token = real_service.create_view(
            root_name=_ROOT,
            rel_path=_INTERACTIVE_REL,
            title="Q&A",
            creator_agent_id="agent-1",
            creator_instance_id="inst-1",
        )
        found = real_service.find_view_by_path(_ROOT, _INTERACTIVE_REL)
        assert found is not None
        assert found.id == view_id

    def test_a_miss_returns_none(self, real_service):
        real_service.create_view(
            root_name=_ROOT,
            rel_path=_INTERACTIVE_REL,
            title="Q&A",
            creator_agent_id="agent-1",
            creator_instance_id="inst-1",
        )
        # A different rel in the same root.
        assert real_service.find_view_by_path(_ROOT, "qa/other.html") is None
        # The same rel in a different root.
        assert (
            real_service.find_view_by_path("other-root", _INTERACTIVE_REL)
            is None
        )

    def test_a_broken_engine_never_raises(self):
        from daemon.services.live_view_interactive_service import (
            LiveViewInteractiveService,
        )

        class _Boom:
            def connect(self, *args, **kwargs):
                raise RuntimeError("no database here")

        service = LiveViewInteractiveService(engine=_Boom())
        assert service.find_view_by_path(_ROOT, _INTERACTIVE_REL) is None


# ─────────────────────────────────────────────────────────────────
# Group G — the EMBED document's CSP (P5) + the Q&A page's single
# same-origin frame-src delta
# ─────────────────────────────────────────────────────────────────
#
# The embed document is the SECOND anonymous surface of the
# interactive lane (the first is the detail document). It serves the
# MATERIALIZED mockup's bytes — verbatim, unsanitized — under the
# LOCKED policy of security-design §4.3 / A1.4.
#
# The router is duck-typed: the service is read from
# ``app.state`` and only ``get_question_embed`` is called, so the
# group needs no database.

from daemon.routers.live_view_interactive import (  # noqa: E402
    INTERACTIVE_PREFIX,
    build_router as build_interactive_router,
)

#: The embed document's CSP — FULL STRING EQUALITY (§4.3 / A1.4).
#: The RECORDED C5 FALLBACK form: NO ``frame-ancestors`` directive.
#: The originally specified ``frame-ancestors 'self'`` was REFUSED by
#: the real-browser leg (the iframe-attribute ``sandbox="allow-scripts"``
#: gives the frame an opaque origin, so 'self' matches nothing and the
#: embed never commits a child frame); the spec's sanctioned fallback
#: drops the directive, and the residual is bounded by ``frame-src``:
#: the same-origin documents whose OWN policy carries
#: ``frame-src 'self'`` — the owned detail document's CSP, and (since
#: the overlay/inline lane) the Q&A page's CSP, which now carries the
#: SAME single directive.
_EMBED_CSP = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; "
    "img-src data:; "
    "font-src data:; "
    "media-src data:; "
    "connect-src 'none'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "form-action 'none'"
)

#: The materialized mockup's bytes — served verbatim (NOT sanitized).
_EMBED_BYTES = (
    "<!DOCTYPE html><html><head><title>Mock</title></head><body>"
    "<h1>Mock</h1>"
    "<script>console.log('mock')</script>"
    "</body></html>"
)

_EMBED_VIEW_ID = "0f1e2d3c4b5a69788796a5b4c3d2e1f0"


class _EmbedService:
    """Duck-typed interactive service exposing ONLY the embed read."""

    def __init__(self, rows):
        self._rows = rows
        self.calls = []

    def get_question_embed(self, view_id, ordinal, embed_index):
        self.calls.append((view_id, ordinal, embed_index))
        return self._rows.get((view_id, ordinal, embed_index))


@pytest.fixture
def embed_app():
    """An app with the INTERACTIVE router only (no api.py include)."""
    application = FastAPI()
    application.include_router(build_interactive_router())
    application.state.live_view_interactive_service = _EmbedService(
        {(_EMBED_VIEW_ID, 1, 0): SimpleNamespace(html=_EMBED_BYTES)}
    )
    return application


def _embed_url(view_id: str = _EMBED_VIEW_ID, ordinal: int = 1, index: int = 0) -> str:
    return f"{INTERACTIVE_PREFIX}/{view_id}/embed/{ordinal}/{index}"


class TestEmbedDocumentCsp:
    """The embed document's locked CSP + headers (§4.3 / A1.4)."""

    def test_embed_csp_is_the_exact_string(self, embed_app: FastAPI):
        resp = TestClient(embed_app).get(_embed_url())
        assert resp.status_code == 200
        csp = resp.headers.get("Content-Security-Policy", "")
        assert csp == _EMBED_CSP

    def test_embed_headers_are_nosniff_and_no_store(self, embed_app: FastAPI):
        resp = TestClient(embed_app).get(_embed_url())
        assert resp.status_code == 200
        assert resp.headers.get("X-Content-Type-Options") == "nosniff"
        assert resp.headers.get("Cache-Control") == "no-store"
        assert resp.headers.get("Content-Type", "").startswith("text/html")

    def test_embed_response_has_no_sandbox_directive(self, embed_app: FastAPI):
        """NO response-level ``sandbox`` — it would force an opaque
        origin on the document itself and block framing entirely.

        The opaque origin comes from the IFRAME ATTRIBUTE
        (``sandbox="allow-scripts"``), not from the response.

        The RECORDED C5 FALLBACK: ``frame-ancestors`` is ABSENT. The
        originally specified ``frame-ancestors 'self'`` was refused by
        the real-browser leg (the iframe attribute's opaque origin
        defeats 'self'); the residual is bounded by ``frame-src`` —
        same-origin framers only: the detail document's CSP and the Q&A
        page's CSP each carry the single ``frame-src 'self'``
        directive.
        """
        resp = TestClient(embed_app).get(_embed_url())
        assert resp.status_code == 200
        csp = resp.headers.get("Content-Security-Policy", "")
        assert "sandbox" not in csp
        # no header may smuggle one either
        assert "sandbox" not in {k.lower() for k in resp.headers}
        # the C5 fallback: the directive is DROPPED (both the 'self'
        # form and any frame-ancestors at all)
        assert "frame-ancestors" not in csp

    def test_embed_bytes_are_served_byte_for_byte(self, embed_app: FastAPI):
        """The stored bytes are served VERBATIM (the embed is not
        sanitized — its isolation is structural)."""
        resp = TestClient(embed_app).get(_embed_url())
        assert resp.status_code == 200
        assert resp.content == _EMBED_BYTES.encode("utf-8")
        assert "console.log('mock')" in resp.text

    def test_embed_route_is_anonymous(self, embed_app: FastAPI):
        """NO cookie, NO token — published content, public-by-obscurity."""
        client = TestClient(embed_app)
        resp = client.get(_embed_url())
        assert resp.status_code == 200
        assert "set-cookie" not in {k.lower() for k in resp.headers}

    def test_embed_route_is_get_only(self, embed_app: FastAPI):
        """POST is refused by routing (405) — the route mutates nothing."""
        resp = TestClient(embed_app).post(_embed_url())
        assert resp.status_code == 405

    def test_every_embed_miss_is_the_uniform_404(self, embed_app: FastAPI):
        """One envelope for EVERY miss — no existence oracle, no full id."""
        client = TestClient(embed_app)
        misses = [
            _embed_url(view_id="0" * 32),          # unknown view
            _embed_url(ordinal=9),                  # unknown ordinal
            _embed_url(index=7),                    # unknown index
            _embed_url(view_id="not-a-view-id"),    # malformed id
            _embed_url(ordinal=0),                  # malformed ordinal
            _embed_url(index=-1),                   # malformed index
            _embed_url(ordinal="x"),                # non-numeric
        ]
        bodies = set()
        for url in misses:
            resp = client.get(url)
            assert resp.status_code == 404, url
            bodies.add(resp.text)
            # the FULL view id never appears in the body (Q1.3)
            assert _EMBED_VIEW_ID not in resp.text
        assert len(bodies) == 1
        assert json.loads(bodies.pop()) == {"error": "view not found"}

    def test_embed_route_resolves_under_the_interactive_prefix(self):
        """Contract-I: the new route resolves under the interactive
        prefix with the expected method — NO api.py change."""
        router = build_interactive_router()
        paths = {
            (route.path, tuple(sorted(route.methods or ())))
            for route in router.routes
        }
        assert (
            f"{INTERACTIVE_PREFIX}/{{view_id}}/embed/{{ordinal}}/{{embed_index}}",
            ("GET",),
        ) in paths
        # the lane's other routes are untouched
        for suffix, methods in (
            ("/{view_id}/state", ("GET",)),
            ("/{view_id}/answer", ("POST",)),
            ("/{view_id}/commit", ("POST",)),
            ("/{view_id}/notify", ("POST",)),
            ("/{view_id}/detail/{ordinal}", ("GET",)),
        ):
            assert (
                f"{INTERACTIVE_PREFIX}{suffix}",
                methods,
            ) in paths


class TestQaPageCspFrameDelta:
    """The Q&A page's CSP delta from the embed surface (B7) is the
    SINGLE same-origin ``frame-src`` directive.

    The page now hosts the detail DOCUMENT itself (the overlay /
    inline-expanded question detail), so its CSP appends EXACTLY ONE
    directive — ``frame-src 'self'`` — LAST, after
    ``frame-ancestors 'none'``. Every other directive is byte-identical:
    no ``unsafe-inline``, no ``sandbox``, the nonce count stays at 2.
    """

    def test_page_csp_frames_only_same_origin(
        self, app: FastAPI, cipher: ViewPasscodeCipher
    ):
        app.state.live_view_interactive_service = _FakeInteractiveService(
            {(_ROOT, _INTERACTIVE_REL): SimpleNamespace(id="view-1")}
        )
        resp = _fetch(app, cipher, _INTERACTIVE_REL)
        assert resp.status_code == 200
        csp = resp.headers["content-security-policy"]
        # The delta is the SINGLE same-origin frame-src: present exactly
        # once, naming 'self' only.
        assert csp.count("frame-src") == 1
        assert csp.count("frame-src 'self'") == 1
        # …and it rides LAST, directly after frame-ancestors 'none'.
        assert csp.endswith("frame-ancestors 'none'; frame-src 'self'")

    def test_page_csp_posture_is_unchanged_but_for_the_frame_delta(
        self, app: FastAPI, cipher: ViewPasscodeCipher
    ):
        """Everything EXCEPT the one frame-src directive is unchanged:
        NO ``unsafe-inline`` (the nonce is the authorisation), NO
        ``sandbox`` (the page keeps its normal origin), and exactly two
        ``nonce-`` occurrences (script-src + style-src) as before."""
        app.state.live_view_interactive_service = _FakeInteractiveService(
            {(_ROOT, _INTERACTIVE_REL): SimpleNamespace(id="view-1")}
        )
        resp = _fetch(app, cipher, _INTERACTIVE_REL)
        assert resp.status_code == 200
        csp = resp.headers["content-security-policy"]
        assert "unsafe-inline" not in csp
        assert "unsafe-eval" not in csp
        assert "sandbox" not in csp
        assert csp.count("'nonce-") == 2

    def test_detail_bearing_page_keeps_two_nonces(self):
        """A page whose question carries a detail STILL has exactly two
        nonces (the page's own ``<style>`` + ``<script>``)."""
        from daemon.services.live_view_qa_render import render_interactive_page

        html = render_interactive_page(
            view_id="view-1",
            title="t",
            questions=[
                {
                    "id": "q1",
                    "text": "q",
                    "type": "text",
                    "required": False,
                    "options": None,
                    "recommended": None,
                    "detail": "## rich\n\nwith an <iframe src='/x'></iframe>",
                    "detail_visibility": "collapsed",
                }
            ],
            write_token="tok",
        )
        assert html.count("nonce=") == 2
        assert html.count("__CSP_NONCE__") == 2


# ─────────────────────────────────────────────────────────────────
# Group — BOTH anonymous read routes' header sets, pinned by literal
# ─────────────────────────────────────────────────────────────────
#
# The embed document and the detail document are the lane's TWO
# anonymous read surfaces. Their header sets must be the SAME, and
# neither may DRIFT: the embed's locked CSP is compared as a FULL
# literal string, the detail's CSP as a full-string equality against
# the template with the nonce ACTUALLY present in the response (never
# a hand-typed nonce), and the header KEY SET is compared exactly —
# an added or dropped header fails the leg.

#: The transport headers the test client adds — everything else on
#: the response is the ROUTE's own header set.
_TRANSPORT_HEADERS = frozenset({"content-length", "content-type"})

#: The EMBED route's header set — the FULL literal dict (the exact
#: CSP string included).
_EMBED_HEADER_LITERAL = {
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
    "Content-Security-Policy": _EMBED_CSP,
    "Referrer-Policy": "no-referrer",
}

#: The DETAIL route's header KEY SET (the CSP value is per-request —
#: it carries the nonce — so the key set is the pinned part).
_DETAIL_HEADER_KEYS = frozenset(
    {
        "x-content-type-options",
        "cache-control",
        "content-security-policy",
        "referrer-policy",
    }
)

_DETAIL_VIEW_ID = "0f1e2d3c4b5a69788796a5b4c3d2e1f0"


class _DetailService:
    """Duck-typed interactive service exposing ONLY the detail read."""

    def __init__(self, detail: str = "the detail") -> None:
        self.detail = detail
        self.calls: list[tuple[str, int]] = []

    def get_question_detail(self, view_id, ordinal):
        self.calls.append((view_id, ordinal))
        return SimpleNamespace(detail=self.detail)

    def list_questions(self, view_id):
        return [SimpleNamespace(ordinal=1, question_text="A question")]


@pytest.fixture
def detail_app():
    """An app with the INTERACTIVE router only (no api.py include)."""
    application = FastAPI()
    application.include_router(build_interactive_router())
    application.state.live_view_interactive_service = _DetailService()
    return application


def _detail_url(view_id: str = _DETAIL_VIEW_ID, ordinal: int = 1) -> str:
    return f"{INTERACTIVE_PREFIX}/{view_id}/detail/{ordinal}"


def _governed_headers(resp) -> dict[str, str]:
    """The response headers the ROUTE owns (transport headers aside)."""
    return {
        k.lower(): v
        for k, v in resp.headers.items()
        if k.lower() not in _TRANSPORT_HEADERS
    }


class TestAnonymousReadHeaderSets:
    """BOTH anonymous read routes' header sets, pinned by EXACT literal."""

    def test_embed_header_set_is_the_exact_literal(self, embed_app: FastAPI):
        resp = TestClient(embed_app).get(_embed_url())
        assert resp.status_code == 200
        assert _governed_headers(resp) == {
            k.lower(): v for k, v in _EMBED_HEADER_LITERAL.items()
        }

    def test_detail_header_set_is_the_exact_literal(self, detail_app: FastAPI):
        from daemon.services.live_view_qa_render import _QA_DETAIL_CSP_TEMPLATE

        resp = TestClient(detail_app).get(_detail_url())
        assert resp.status_code == 200
        headers = _governed_headers(resp)
        # the exact KEY SET …
        assert set(headers) == set(_DETAIL_HEADER_KEYS)
        # … and the exact values of the three fixed headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["cache-control"] == "no-store"
        assert headers["referrer-policy"] == "no-referrer"
        # the CSP: FULL-STRING equality against the template with the
        # nonce ACTUALLY present in the response (never hand-typed)
        csp = headers["content-security-policy"]
        assert "'nonce-" in csp
        nonce = csp.split("'nonce-")[1].split("'")[0]
        assert nonce, "the response CSP must carry a nonce"
        assert csp == _QA_DETAIL_CSP_TEMPLATE.format(nonce=nonce)
        # the SAME nonce rides the served body
        assert f'nonce="{nonce}"' in resp.text

    def test_both_anonymous_read_routes_emit_the_same_header_key_set(
        self, embed_app: FastAPI, detail_app: FastAPI
    ):
        """The embed and the detail carry the SAME header set (§4.7)."""
        embed_keys = set(
            _governed_headers(TestClient(embed_app).get(_embed_url()))
        )
        detail_keys = set(
            _governed_headers(TestClient(detail_app).get(_detail_url()))
        )
        assert embed_keys == detail_keys == set(_DETAIL_HEADER_KEYS)
