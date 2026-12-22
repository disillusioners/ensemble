"""D1b HTTP-layer probes — the per-ROLE public origin
(qna-angular-spa, plan.md §3.5 probe set, BOTH roles).

**F-10: "TWO ROLES", NOT "TWO PROCESSES"** — this module builds TWO
APPS IN ONE PROCESS (a ``public-surface`` app and a main app, each
carrying its own ``public_surface_role`` state). The DISCRIMINATOR is
the ROLE an app carries — the same discriminator the production pair
uses — but the probe set does NOT observe OS-level process isolation
(a real second daemon process is out of scope here).

THE PROBE SET (plan §3.5, decisions.md D1b acceptance = observation on
BOTH roles, not inspection of config):

* **Sidecar positive** (the role whose ENV-resolved role is
  ``public-surface`` and whose resolved ``external_base_url`` is
  ``https://view.ensem.dev``):
  - the boot line names ``role=public-surface …
    external_base_url=https://view.ensem.dev``
    (``standalone_public_app.py`` — assertable via caplog);
  - passcode POST ``Origin: https://view.ensem.dev`` + ``Host:
    view.ensem.dev`` → **303** (the declared base's own host is the
    trust anchor — leg (e));
  - passcode POST ``Origin: https://www.ensem.dev`` → **403** (the
    main's origin is NOT a sidecar anchor);
  - NO ``Access-Control-*`` header on any sidecar response (the
    foreign-origin deny posture is structural — no CORS stack);
  - the declared origin NEVER widens a served page's ``connect-src``
    (the S2 shell CSP stays ``connect-src 'self'``);
  - the SHELL CSP stays ``connect-src 'self'`` (no declared origin).
* **Main regression** (the main resolves the shared yaml ``www``):
  - passcode POST ``Origin: https://www.ensem.dev`` → **303**;
  - passcode POST ``Origin: https://view.ensem.dev`` → **403** (the
    sidecar's origin does NOT pass the main's gate).

The config-tier resolution tests (env wins / yaml default / the role
gate / the negatives) live in
``tests/unit/config/test_live_views_external_base_url_role_gate.py``.

Anti-hang discipline: every pytest run is outer-``timeout``-capped; no
daemon, no socket, no DB (in-memory passcode store; the lifespan is
never entered).
"""

from __future__ import annotations

import logging
import pathlib
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from daemon.config import LiveViewsConfig, LiveViewsRootConfig
from daemon.repositories.view_passcodes.models import (
    LIVE_VIEW_AUDIT_ACTIONS,
)
from daemon.routers.live_views import (
    _shell_csp_value,
    build_router,
)
from daemon.services.live_view_qa_render import (
    SHELL_MARKER,
    render_qa_shell_page,
)
from daemon.services.live_views import LiveViewsService
from daemon.services.view_passcode_service import (
    GRANT_COOKIE_NAME,
    ViewPasscodeCipher,
    ViewPasscodeService,
    VerifyRateLimiter,
    generate_passcode,
    issue_grant_cookie,
)

_TEST_FERNET_KEY: bytes = (
    b"Z6gPqrtSzfIcd1aVvbiGoeY9N-99lxx7dx1lzh4fDoE="
)

#: The two per-ROLE origins D1b exists to split.
_VIEW_BASE = "https://view.ensem.dev"
_WWW_BASE = "https://www.ensem.dev"

_ROOT = "reports"
_VIEW_REL = "qa/interactive.html"

#: The interactive TEMPLATE page's shape (the nonce placeholder rides
#: the <style> and <script> tags — the renderer's contract).
_INTERACTIVE_BODY = (
    "<!DOCTYPE html>\n"
    '<html lang="en">\n<head>\n'
    '<style nonce="__CSP_NONCE__">body { color: #111; }</style>\n'
    "</head>\n<body>\n"
    '<script nonce="__CSP_NONCE__">const TOKEN = "t";</script>\n'
    "</body>\n</html>\n"
)

#: The canonical shell template (the publish-side input; the bake
#: replaces __VIEW_ID__ / __TOKEN__, the serve path the nonce).
#: The BUILT shell shape (S2): marker + boot guard + bootstrap + the
#: entry script. The L4 check is built-payload-scoped, so a
#: source-shaped fixture is refused.
_CANONICAL_SHELL_TEMPLATE = (
    "<!DOCTYPE html>\n"
    '<html lang="en">\n<head>\n'
    f"{SHELL_MARKER}\n"
    '  <script nonce="__CSP_NONCE__" data-ens-boot-guard>\n'
    "    var ORIGIN = __VIEWS_ORIGIN__;\n"
    "  </script>\n"
    '<qa-root ngCspNonce="__CSP_NONCE__"></qa-root>\n'
    '<script id="ens-qa-bootstrap" type="application/json" '
    'nonce="__CSP_NONCE__">'
    '{"view_id": __VIEW_ID__, "token": __TOKEN__}'
    "</script>\n"
    '<script src="/views/public/qa-app/entry.js" type="module" '
    'nonce="__CSP_NONCE__"></script>\n'
    "</head>\n"
    "<body>\n"
    '  <div id="ens-qa-boot-fallback" data-testid="qa-boot-fallback" hidden>\n'
    '    <h1 data-testid="qa-boot-fallback-title">This Q&amp;A page could not load</h1>\n'
    '    <p data-testid="qa-boot-fallback-body">The interactive view could not be displayed on this host.</p>\n'
    '    <p data-testid="qa-boot-fallback-link-row" hidden>Open the same page on the other host:\n'
    '      <a id="ens-qa-boot-fallback-link" data-testid="qa-boot-fallback-link" rel="noopener noreferrer"></a>\n'
    "      (you will be asked for the passcode again)</p>\n"
    '    <p data-testid="qa-boot-fallback-nolink" hidden>Ask the creator for a link that opens this page on the views origin.</p>\n'
    "  </div>\n"
    "</body>\n</html>\n"
)


# ─────────────────────────────────────────────────────────────────
# Doubles (the session-bypass file's proven shapes, compacted)
# ─────────────────────────────────────────────────────────────────


class _PasscodeRow:
    """SQLModel-shape row (the router reads attribute access)."""

    def __init__(
        self,
        root_name: str,
        rel_path: str,
        wrapped_passcode: bytes,
    ) -> None:
        self.id = f"row-{root_name}-{rel_path}"
        self.root_name = root_name
        self.rel_path = rel_path
        self.wrapped_passcode = wrapped_passcode
        self.generation = 1
        self.failed_attempts = 0
        self.locked = False
        self.created_at = "2026-12-16T00:00:00Z"
        self.last_attempt_at = None


class _InMemoryStore:
    """The passcode-row dict + the audit sink the service port needs."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], _PasscodeRow] = {}
        self.audit: list[dict] = []


class _StorePort:
    """The port the real :class:`ViewPasscodeService` methods call."""

    def __init__(self, store: _InMemoryStore, cipher: ViewPasscodeCipher):
        self._store = store
        self._cipher = cipher

    def get_row(self, root_name: str, rel_path: str):
        return self._store.rows.get((root_name, rel_path))

    def record_failure_with_audit(
        self, root_name: str, rel_path: str, *, actor=None, ip_hmac=None
    ):
        row = self._store.rows.get((root_name, rel_path))
        if row is None:
            return (-1, False)
        row.failed_attempts += 1
        if row.failed_attempts >= 10:
            row.locked = True
        self._store.audit.append({"action": "deny"})
        return (row.failed_attempts, row.locked)

    def append_audit(
        self,
        *,
        root_name: str,
        rel_path: str,
        generation: int,
        action: str,
        actor=None,
        ip_hmac=None,
    ):
        if action not in LIVE_VIEW_AUDIT_ACTIONS:
            raise ValueError(f"unknown action {action!r}")
        self._store.audit.append({"action": action})
        return None


class _LivePasscodeService(ViewPasscodeService):
    """A REAL service over the in-memory store (verify works)."""

    def __init__(self, store: _InMemoryStore, cipher: ViewPasscodeCipher):
        # Bypass the SQLAlchemy constructor; bind the port directly.
        self._engine = None
        self._cipher = cipher
        self._store = _StorePort(store, cipher)


class _FakeInteractiveService:
    """Duck-typed ``find_view_by_path`` (the router never imports it)."""

    def __init__(self, views: dict[tuple[str, str], object]) -> None:
        self._views = views

    def find_view_by_path(self, root_name: str, rel_path: str):
        return self._views.get((root_name, rel_path))


def _mint(
    store: _InMemoryStore,
    cipher: ViewPasscodeCipher,
    rel_path: str = _VIEW_REL,
    root_name: str = _ROOT,
) -> str:
    """Mint a passcode row + return the plaintext (the submitter)."""
    plaintext = generate_passcode()
    wrapped = cipher.wrap(plaintext.encode("ascii"))
    store.rows[(root_name, rel_path)] = _PasscodeRow(
        root_name, rel_path, wrapped
    )
    return plaintext


def _build_views_service(
    reports_dir: pathlib.Path,
    *,
    external_base_url: str | None,
) -> LiveViewsService:
    """A ``LiveViewsService`` with the reports root + a DECLARED base.

    ``external_base_url`` IS the per-ROLE resolution D1b injects:
    the sidecar's service declares ``view.ensem.dev``, the main's
    declares the shared yaml ``www``.
    """
    cfg = LiveViewsConfig(external_base_url=external_base_url)
    cfg.roots[_ROOT] = LiveViewsRootConfig(
        type="filesystem",
        path=str(reports_dir),
        allowed_extensions=["html"],
    )
    return LiveViewsService(config=cfg)


def _build_app(
    reports_dir: pathlib.Path,
    *,
    external_base_url: str | None,
    public_surface_role: bool,
    store: _InMemoryStore,
    cipher: ViewPasscodeCipher,
) -> FastAPI:
    """The minimal wired app (no DB, no lifespan, no middleware stack).

    ``public_surface_role=True`` is the SIDECAR shape (the factory sets
    it; the main never does) — it does not affect the POST lane, but
    carrying it makes each app the role shape it probes.
    """
    app = FastAPI()
    app.include_router(build_router())
    app.state.live_views_service = _build_views_service(
        reports_dir, external_base_url=external_base_url
    )
    app.state.view_passcode_service = _LivePasscodeService(store, cipher)
    app.state.view_passcode_cipher = cipher
    app.state.view_passcode_grant_ttl_seconds = 86400
    app.state.verify_rate_limiter = VerifyRateLimiter(
        capacity=50, refill_per_minute=50
    )
    # The interactive-page classification needs the interactive
    # service's path lookup (the same duck-typed double the CSP tests
    # use) — without it both pages serve the ROOT CSP (``sandbox
    # allow-scripts``) instead of the per-page policy under probe.
    app.state.live_view_interactive_service = _FakeInteractiveService(
        {(_ROOT, _VIEW_REL): SimpleNamespace(id="view-1")}
    )
    if public_surface_role:
        app.state.public_surface_role = True
    return TestClient(app, base_url="https://testserver")


@pytest.fixture
def cipher() -> ViewPasscodeCipher:
    return ViewPasscodeCipher(encryption_key=_TEST_FERNET_KEY)


@pytest.fixture
def store() -> _InMemoryStore:
    return _InMemoryStore()


@pytest.fixture
def reports_dir(tmp_path: pathlib.Path) -> pathlib.Path:
    root = tmp_path / "reports"
    (root / "qa").mkdir(parents=True)
    (root / "qa" / "interactive.html").write_text(
        _INTERACTIVE_BODY, encoding="utf-8"
    )
    return root


@pytest.fixture(autouse=True)
def _scrub_data_dir_env(monkeypatch: pytest.MonkeyPatch):
    """S3 — the sidecar fixtures never see a hostile ambient data dir.

    ``_assert_data_dir_parity`` refuses to boot under an ambient
    ``ENSEMBLE_DATA_DIR`` / ``DATA_DIR`` that disagrees with the
    explicit ``data_dir``; these probes must not depend on the
    operator's shell.
    """
    monkeypatch.delenv("ENSEMBLE_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    yield
    monkeypatch.delenv("ENSEMBLE_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)


# ─────────────────────────────────────────────────────────────────
# The boot line — the sidecar's evidence of record
# ─────────────────────────────────────────────────────────────────


class TestSidecarBootLine:
    """``create_public_surface_app`` logs the resolved base URL."""

    def test_boot_line_names_role_and_external_base_url(
        self, tmp_path, monkeypatch, caplog
    ):
        from daemon.standalone_public_app import create_public_surface_app

        monkeypatch.setenv(
            "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE", "public-surface"
        )

        def _ns(**kwargs):
            return SimpleNamespace(**kwargs)

        cfg = _ns(
            daemon=_ns(host="127.0.0.1", port=0),
            live_views=_ns(
                enabled=True,
                # The D1b-injected resolution (what the config tier
                # produces on the sidecar under the role gate).
                external_base_url=_VIEW_BASE,
                trusted_front=False,
                standalone_role="public-surface",
                standalone_role_yaml=None,
                standalone_bind_host="127.0.0.1",
                standalone_bind_port=9850,
                roots={},
            ),
            auth=_ns(enabled=False),
            services=_ns(tmp_image_store_max_bytes=1024 * 1024),
            persistence=_ns(db_path=str(tmp_path / "instances.db")),
            job_system=None,
        )
        with caplog.at_level(logging.INFO):
            create_public_surface_app(cfg, data_dir=tmp_path / "data")
        lines = [
            r.getMessage()
            for r in caplog.records
            if r.getMessage().startswith("[LiveViews] role=")
        ]
        assert len(lines) == 1, f"expected ONE boot line, got {lines!r}"
        assert "role=public-surface" in lines[0]
        assert f"external_base_url={_VIEW_BASE}" in lines[0]
        assert "source=role-overlay" in lines[0]


# ─────────────────────────────────────────────────────────────────
# The passcode POST probes — BOTH roles
# ─────────────────────────────────────────────────────────────────


class TestSidecarPasscodePost:
    """The sidecar anchors view.ensem.dev and nothing else."""

    def test_view_origin_grants_303(
        self, reports_dir, store, cipher
    ):
        client = _build_app(
            reports_dir,
            external_base_url=_VIEW_BASE,
            public_surface_role=True,
            store=store,
            cipher=cipher,
        )
        plaintext = _mint(store, cipher)
        resp = client.post(
            f"/views/public/{_ROOT}/{_VIEW_REL}",
            data={"code": plaintext},
            headers={
                "Host": "view.ensem.dev",
                "Origin": _VIEW_BASE,
                "X-Forwarded-Proto": "https",
            },
            follow_redirects=False,
        )
        assert resp.status_code == 303, resp.status_code
        assert f"{GRANT_COOKIE_NAME}=" in resp.headers.get("set-cookie", "")

    def test_www_origin_is_rejected_403(
        self, reports_dir, store, cipher
    ):
        client = _build_app(
            reports_dir,
            external_base_url=_VIEW_BASE,
            public_surface_role=True,
            store=store,
            cipher=cipher,
        )
        plaintext = _mint(store, cipher)
        resp = client.post(
            f"/views/public/{_ROOT}/{_VIEW_REL}",
            data={"code": plaintext},
            headers={
                "Host": "view.ensem.dev",
                "Origin": _WWW_BASE,
                "X-Forwarded-Proto": "https",
            },
            follow_redirects=False,
        )
        assert resp.status_code == 403, resp.status_code

    def test_no_access_control_headers_on_any_sidecar_response(
        self, reports_dir, store, cipher
    ):
        client = _build_app(
            reports_dir,
            external_base_url=_VIEW_BASE,
            public_surface_role=True,
            store=store,
            cipher=cipher,
        )
        plaintext = _mint(store, cipher)
        probes = [
            client.post(
                f"/views/public/{_ROOT}/{_VIEW_REL}",
                data={"code": plaintext},
                headers={
                    "Host": "view.ensem.dev",
                    "Origin": _VIEW_BASE,
                    "X-Forwarded-Proto": "https",
                },
                follow_redirects=False,
            ),
            client.get(
                f"/views/public/{_ROOT}/{_VIEW_REL}",
                headers={"Origin": _VIEW_BASE},
            ),
            client.get(
                "/views/public/never-registered/nothing.js",
                headers={"Origin": _VIEW_BASE},
            ),
        ]
        for resp in probes:
            leaked = [
                name
                for name in resp.headers
                if name.lower().startswith("access-control-")
            ]
            assert not leaked, (
                f"the sidecar leaked a CORS header {leaked!r} "
                f"(status {resp.status_code})"
            )


class TestMainRegressionPasscodePost:
    """The main keeps the shared yaml ``www`` and refuses the sidecar
    origin (the D1b shape must NOT strip it)."""

    def test_www_origin_grants_303(self, reports_dir, store, cipher):
        client = _build_app(
            reports_dir,
            external_base_url=_WWW_BASE,
            public_surface_role=False,
            store=store,
            cipher=cipher,
        )
        plaintext = _mint(store, cipher)
        resp = client.post(
            f"/views/public/{_ROOT}/{_VIEW_REL}",
            data={"code": plaintext},
            headers={
                "Host": "www.ensem.dev",
                "Origin": _WWW_BASE,
                "X-Forwarded-Proto": "https",
            },
            follow_redirects=False,
        )
        assert resp.status_code == 303, resp.status_code

    def test_view_origin_does_not_pass_the_main_gate(
        self, reports_dir, store, cipher
    ):
        client = _build_app(
            reports_dir,
            external_base_url=_WWW_BASE,
            public_surface_role=False,
            store=store,
            cipher=cipher,
        )
        plaintext = _mint(store, cipher)
        resp = client.post(
            f"/views/public/{_ROOT}/{_VIEW_REL}",
            data={"code": plaintext},
            headers={
                "Host": "www.ensem.dev",
                "Origin": _VIEW_BASE,
                "X-Forwarded-Proto": "https",
            },
            follow_redirects=False,
        )
        assert resp.status_code == 403, resp.status_code


# ─────────────────────────────────────────────────────────────────
# The CSP probes — the template page names the declared origin; the
# shell stays 'self'
# ─────────────────────────────────────────────────────────────────


class TestSidecarCspSurfaces:
    """Template CSP names view.ensem.dev; shell CSP stays 'self'."""

    @pytest.fixture
    def sidecar_client(self, reports_dir, store, cipher):
        client = _build_app(
            reports_dir,
            external_base_url=_VIEW_BASE,
            public_surface_role=True,
            store=store,
            cipher=cipher,
        )
        # The grant gate needs a MINTED row for the rel (generation 1).
        _mint(store, cipher)
        token = issue_grant_cookie(
            cipher=cipher,
            root_name=_ROOT,
            rel_path=_VIEW_REL,
            generation=1,
            ttl_seconds=86400,
        )
        client.cookies.set(GRANT_COOKIE_NAME, token.decode("ascii"))
        return client

    def test_the_declared_origin_never_reaches_a_page_csp(
        self, sidecar_client
    ):
        """S2: the TEMPLATE page CSP is gone (the renderer is retired).

        The interactive lane now serves the SHELL (whose CSP is
        ``connect-src 'self'``) or the typed notice; the declared
        origin is NEVER widened into a page's connect-src.
        """
        resp = sidecar_client.get(f"/views/public/{_ROOT}/{_VIEW_REL}")
        assert resp.status_code == 200
        csp = resp.headers["content-security-policy"]
        assert _VIEW_BASE not in csp

    def test_shell_page_csp_stays_connect_src_self(
        self, tmp_path, monkeypatch, sidecar_client, reports_dir, store,
        cipher,
    ):
        """The SHELL branch's CSP carries NO declared origin.

        The published shell page (marker present) is served through
        the SAME grant gate; its policy is the D3b literal —
        ``connect-src 'self'`` — regardless of the declared base.
        BOTH qa-app payload seams are patched (S1 discipline): the
        router's ``_qa_app_payload_dir`` AND the service's
        ``qa_app_asset_root_dir`` (the shell-availability check reads
        the service seam directly).
        """
        from daemon.routers import live_views as lv_router_module
        from daemon.services import live_views as lv_service

        bundle = tmp_path / "bundle"
        bundle.mkdir()
        (bundle / "entry.js").write_text("e", encoding="utf-8")
        (bundle / "entry.css").write_text("e", encoding="utf-8")
        # S1 discipline: BOTH payload seams (the shell-availability
        # check reads the service seam directly).
        monkeypatch.setattr(
            lv_router_module, "_qa_app_payload_dir", lambda: bundle
        )
        monkeypatch.setattr(
            lv_service, "qa_app_asset_root_dir", lambda: bundle
        )
        published = render_qa_shell_page(
            _CANONICAL_SHELL_TEMPLATE,
            view_id="a" * 32,
            write_token="t" * 40,
        )
        (reports_dir / "qa" / "spa.html").write_text(
            published, encoding="utf-8"
        )
        store.rows[(_ROOT, "qa/spa.html")] = _PasscodeRow(
            _ROOT, "qa/spa.html", cipher.wrap(b"unused")
        )
        # The shell page needs the interactive lookup to HIT for its
        # own rel (the classification runs inside
        # ``_interactive_page_response``).
        app = sidecar_client.app
        app.state.live_view_interactive_service = _FakeInteractiveService(
            {
                (_ROOT, _VIEW_REL): SimpleNamespace(id="view-1"),
                (_ROOT, "qa/spa.html"): SimpleNamespace(id="view-spa"),
            }
        )
        token = issue_grant_cookie(
            cipher=cipher,
            root_name=_ROOT,
            rel_path="qa/spa.html",
            generation=1,
            ttl_seconds=86400,
        )
        sidecar_client.cookies.set(GRANT_COOKIE_NAME, token.decode("ascii"))
        resp = sidecar_client.get(f"/views/public/{_ROOT}/qa/spa.html")
        assert resp.status_code == 200
        csp = resp.headers["content-security-policy"]
        assert csp == _shell_csp_value(_nonce_of(csp))
        assert "connect-src 'self'" in csp
        assert _VIEW_BASE not in csp
        assert _WWW_BASE not in csp


def _nonce_of(csp: str) -> str:
    import re

    match = re.search(r"script-src 'self' 'nonce-([^']+)'", csp)
    assert match is not None, f"no shell nonce in {csp!r}"
    return match.group(1)
