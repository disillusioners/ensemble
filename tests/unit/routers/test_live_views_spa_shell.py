"""Unit tests for the qna-angular-spa SHELL renderer + discriminator.

Group CONTRACT — the publish-side shell renderer's contract
(``render_qa_shell_page``) and its agreement with the FROZEN frontend
lane (read-only cross-check, skip-if-absent).

Group T — the plan §3.3 condition-1 test pair (t1–t5): the
shell-marker discriminator in ``_interactive_page_response``.

Group ROTATE — the D3b (iv) rotate-token SAME-RENDERER rule
(``_rewrite_published_page`` re-renders with the renderer the page
was published with).

Group SEL — the D5/D5a publish-time selector constants and input
schema default (``template`` during soak; ``?spa`` exists nowhere).
"""

import json
import pathlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from types import SimpleNamespace
from typing import Any

from daemon.config import LiveViewsConfig, LiveViewsRootConfig
from daemon.routers.live_views import (
    _SHELL_MARKER,
    _SHELL_MARKER_SNIFF_BYTES,
    _is_shell_page,
    _shell_csp_value,
    build_router,
)
from daemon.services.live_view_qa_render import (
    SHELL_MARKER,
    render_qa_shell_page,
)
from daemon.services.live_views import LiveViewsService, QA_APP_STABLE_ENTRY_NAMES
from daemon.services.view_passcode_service import (
    GRANT_COOKIE_NAME,
    ViewPasscodeCipher,
    ViewPasscodeService,
    VerifyRateLimiter,
    issue_grant_cookie,
)

_TEST_FERNET_KEY: bytes = (
    b"Z6gPqrtSzfIcd1aVvbiGoeY9N-99lxx7dx1lzh4fDoE="
)

_ROOT = "reports"
_SHELL_REL = "qa/spa.html"
_TEMPLATE_REL = "qa/interactive.html"

#: The plan §5.2 D3b literal (A1 equality pin — the test hard-codes
#: it exactly as the plan prints it, newline-folded to spaces).
_D3B_SHELL_CSP_LITERAL = (
    "default-src 'none'; script-src 'self' 'nonce-{nonce}'; "
    "style-src 'self' 'nonce-{nonce}'; img-src 'self' data:; "
    "font-src 'self' data:; connect-src 'self'; frame-src 'self'; "
    "worker-src 'none'; object-src 'none'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)

#: The t5 notice CSP (plan §3.3 t5 / decisions.md D3b (iv) t5).
_SPA_UNAVAILABLE_CSP = (
    "default-src 'none'; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'none'"
)

#: A MINIMAL canonical shell — byte-shape mirrors the built
#: qa-app shell contract (marker in <head> BEFORE any script;
#: the bootstrap data block; three __CSP_NONCE__ attribute
#: positions; absolute stable-entry URLs; no <base>).
_CANONICAL_SHELL = (
    "<!doctype html>\n"
    '<html lang="en">\n'
    "<head>\n"
    '  <meta charset="utf-8">\n'
    '  <meta name="ensemble-view" content="spa-shell">\n'
    "  <title>Q&amp;A</title>\n"
    "</head>\n"
    "<body>\n"
    '  <qa-root ngCspNonce="__CSP_NONCE__"></qa-root>\n'
    '  <script type="application/json" id="ens-qa-bootstrap">'
    '{"view_id": __VIEW_ID__, "token": __TOKEN__}</script>\n'
    '  <script src="/views/public/qa-app/entry.js" type="module" '
    'nonce="__CSP_NONCE__"></script>\n'
    '  <link rel="stylesheet" href="/views/public/qa-app/entry.css">\n'
    "</body>\n"
    "</html>\n"
)

#: The legacy template page shape (NO marker; nonce placeholders on
#: the style/script tags — the pre-SPA renderer contract).
_TEMPLATE_BODY = (
    "<!DOCTYPE html>\n"
    '<html lang="en">\n'
    "<head>\n"
    '<style nonce="__CSP_NONCE__">body { color: #111; }</style>\n'
    "</head>\n"
    "<body>\n"
    '<script nonce="__CSP_NONCE__">const TOKEN = "t";</script>\n'
    "</body>\n"
    "</html>\n"
)


# ─────────────────────────────────────────────────────────────────
# Doubles + harness (mirrors test_live_view_interactive_csp.py)
# ─────────────────────────────────────────────────────────────────


class _StubPasscodeService(ViewPasscodeService):
    """A ``ViewPasscodeService`` whose ``get_row`` is a dict lookup."""

    def __init__(self, rows: dict[tuple[str, str], Any]) -> None:
        self._rows = rows

    def get_row(self, root: str, rel: str):
        return self._rows.get((root, rel))


class _FakeInteractiveService:
    """Duck-typed stand-in — the router calls ONLY ``find_view_by_path``."""

    def __init__(self, views: dict[tuple[str, str], Any]) -> None:
        self._views = views

    def find_view_by_path(self, root_name: str, rel_path: str):
        return self._views.get((root_name, rel_path))


class _RaisingInteractiveService:
    def find_view_by_path(self, root_name: str, rel_path: str):
        raise RuntimeError("the lookup exploded")


def _published_shell(view_id: str = "a" * 32, token: str = "b" * 40) -> str:
    """A shell page as ``view_qa_publish`` would bake it."""
    return render_qa_shell_page(
        _CANONICAL_SHELL, view_id=view_id, write_token=token
    )


@pytest.fixture
def reports_dir(tmp_path: pathlib.Path) -> pathlib.Path:
    root = tmp_path / "reports"
    (root / "qa").mkdir(parents=True)
    (root / "qa" / _SHELL_REL.split("/", 1)[1]).write_text(
        _published_shell(), encoding="utf-8"
    )
    (root / "qa" / _TEMPLATE_REL.split("/", 1)[1]).write_text(
        _TEMPLATE_BODY, encoding="utf-8"
    )
    return root


@pytest.fixture
def qa_bundle_dir(tmp_path: pathlib.Path) -> pathlib.Path:
    """A built qa-app payload dir (the stable entries present)."""
    payload = tmp_path / "release" / "qa-app"
    payload.mkdir(parents=True)
    (payload / "index.html").write_text(_CANONICAL_SHELL, encoding="utf-8")
    (payload / "entry.js").write_text("console.log('entry');", encoding="utf-8")
    (payload / "entry.css").write_text("/* entry */", encoding="utf-8")
    return payload


def _patch_qa_app_payload(
    monkeypatch: pytest.MonkeyPatch, path: pathlib.Path
) -> None:
    """Patch BOTH qa-app payload seams (S1, round-2 review of 2eff01759).

    The ROUTER lane reads ``_qa_app_payload_dir`` (the router's own
    module indirection); the TOOL lane's ``_load_shell_template`` reads
    ``daemon.services.live_views.qa_app_asset_root_dir`` DIRECTLY. A
    single-seam patch is hermetic only for one lane: on a CLEAN export
    (no untracked ``frontend/dist/frontend/browser/qa-app`` payload)
    the other lane falls through to the real derivation and REDS
    (``the qa-app shell bundle is not built``). Both seams go to the
    same fixture path — exactly what the production derivation points
    at.
    """
    from daemon.routers import live_views as lv_router_module
    from daemon.services import live_views as lv_service

    monkeypatch.setattr(
        lv_router_module, "_qa_app_payload_dir", lambda: path
    )
    monkeypatch.setattr(
        lv_service, "qa_app_asset_root_dir", lambda: path
    )


@pytest.fixture
def app(
    reports_dir: pathlib.Path,
    qa_bundle_dir: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> FastAPI:
    _patch_qa_app_payload(monkeypatch, qa_bundle_dir)
    cfg = LiveViewsConfig()
    cfg.roots[_ROOT] = LiveViewsRootConfig(
        type="filesystem",
        path=str(reports_dir),
        allowed_extensions=["html"],
    )
    application = FastAPI()
    application.include_router(build_router())
    application.state.live_views_service = LiveViewsService(config=cfg)
    application.state.live_view_interactive_service = _FakeInteractiveService(
        {
            (_ROOT, _SHELL_REL): SimpleNamespace(id="shell-view"),
            (_ROOT, _TEMPLATE_REL): SimpleNamespace(id="template-view"),
        }
    )
    application.state.view_passcode_service = _StubPasscodeService(
        {
            (_ROOT, _SHELL_REL): SimpleNamespace(
                generation=1, locked=False, wrapped_passcode=b""
            ),
            (_ROOT, _TEMPLATE_REL): SimpleNamespace(
                generation=1, locked=False, wrapped_passcode=b""
            ),
        }
    )
    application.state.view_passcode_cipher = ViewPasscodeCipher(
        encryption_key=_TEST_FERNET_KEY.decode("ascii")
    )
    application.state.view_passcode_grant_ttl_seconds = 86400
    application.state.verify_rate_limiter = VerifyRateLimiter(
        capacity=5, refill_per_minute=5
    )
    return application


def _fetch(
    app: FastAPI, rel: str, root: str = _ROOT
) -> Any:
    client = TestClient(app)
    token = issue_grant_cookie(
        cipher=app.state.view_passcode_cipher,
        root_name=root,
        rel_path=rel,
        generation=1,
        ttl_seconds=86400,
    )
    client.cookies.set(GRANT_COOKIE_NAME, token.decode("ascii"))
    return client.get(f"/views/public/{root}/{rel}")


def _nonce_of(csp: str) -> str:
    import re

    match = re.search(r"script-src 'self' 'nonce-([^']+)'", csp)
    assert match is not None, f"no shell nonce in {csp!r}"
    return match.group(1)


# ─────────────────────────────────────────────────────────────────
# Group CONTRACT — the publish-side shell renderer + cross-lane pins
# ─────────────────────────────────────────────────────────────────


class TestShellRendererContract:
    """``render_qa_shell_page`` — the ONE publish-side bake."""

    def test_marker_constants_are_lockstep(self):
        from daemon.routers import live_views as lv_router_module
        from daemon.services import live_view_qa_render as render_module

        assert lv_router_module._SHELL_MARKER == SHELL_MARKER.encode("utf-8")
        assert _SHELL_MARKER == (
            b'<meta name="ensemble-view" content="spa-shell">'
        )
        assert _SHELL_MARKER_SNIFF_BYTES == 64 * 1024
        # F1 (round-2 review of 2eff01759): the byte discriminator is
        # SINGLE-SOURCED in the services module — the router's names
        # ARE the service's objects (no copied constant to drift).
        assert lv_router_module._SHELL_MARKER is render_module._SHELL_MARKER
        assert (
            lv_router_module._SHELL_MARKER_SNIFF_BYTES
            is render_module._SHELL_MARKER_SNIFF_BYTES
        )
        assert lv_router_module._is_shell_page is render_module._is_shell_page

    def test_bake_escapes_angle_bracket_in_values(self):
        """S7 (round-2 review of 2eff01759) — the bake hard-escapes ``<``.

        ``json.dumps`` leaves ``</script>`` intact inside a JSON string
        literal, so a value carrying it would close the inline
        bootstrap's ``<script>`` element in the BAKED bytes. The baked
        literal carries ``\\u003c`` instead (a valid JSON escape the JS
        runtime decodes back), and NO raw ``<`` from the value survives.
        """
        hostile = "</script><script>alert(1)</script>"
        out = render_qa_shell_page(
            _CANONICAL_SHELL,
            view_id="a" * 32,
            write_token=hostile,
        )
        assert hostile not in out
        assert "\\u003c" in out
        # The legitimate (hex-shaped) values still bake verbatim.
        clean = render_qa_shell_page(
            _CANONICAL_SHELL,
            view_id="b" * 32,
            write_token="t" * 40,
        )
        assert json.dumps("t" * 40) in clean

    def test_bakes_view_id_and_token_as_json_dumps_values(self):
        out = _published_shell(view_id="abcd1234", token="tok-42")
        values = json.loads(
            out.split('id="ens-qa-bootstrap">', 1)[1]
            .split("</script>", 1)[0]
        )
        assert values == {"view_id": "abcd1234", "token": "tok-42"}

    def test_nonce_placeholder_survives_publish_untouched(self):
        out = _published_shell()
        # The publish bake replaces ONLY __VIEW_ID__ / __TOKEN__; the
        # per-request nonce placeholder rides to the serve path as-is.
        # (The canonical fixture mirrors the SOURCE shell shape: the
        # build's builder copies the nonce onto the bootstrap block,
        # so the BUILT shell carries three positions.)
        assert out.count("__CSP_NONCE__") == 2
        assert "__VIEW_ID__" not in out
        assert "__TOKEN__" not in out

    def test_missing_marker_is_refused(self):
        broken = _CANONICAL_SHELL.replace(
            '<meta name="ensemble-view" content="spa-shell">\n', ""
        )
        with pytest.raises(ValueError, match="marker"):
            render_qa_shell_page(broken, view_id="v", write_token="t")

    def test_marker_after_the_first_script_is_refused(self):
        broken = _CANONICAL_SHELL.replace(
            '  <meta name="ensemble-view" content="spa-shell">\n', ""
        ).replace(
            "<body>\n",
            "<body>\n"
            '  <script src="/views/public/qa-app/entry.js"></script>\n'
            '  <meta name="ensemble-view" content="spa-shell">\n',
            1,
        )
        with pytest.raises(ValueError, match="precede the first"):
            render_qa_shell_page(broken, view_id="v", write_token="t")

    def test_missing_nonce_placeholder_is_refused(self):
        broken = _CANONICAL_SHELL.replace("__CSP_NONCE__", "NONCE")
        with pytest.raises(ValueError, match="placeholder"):
            render_qa_shell_page(broken, view_id="v", write_token="t")

    def test_missing_bootstrap_placeholders_are_refused(self):
        broken = _CANONICAL_SHELL.replace("__VIEW_ID__", '"vid"')
        with pytest.raises(ValueError, match="__VIEW_ID__"):
            render_qa_shell_page(broken, view_id="v", write_token="t")

    def test_a_value_carrying_a_placeholder_literal_fails_loud(self):
        # One-pass substitution: a value that itself contains a
        # placeholder name can never be re-scanned — the post-check
        # refuses the bake instead of shipping a mis-baked shell.
        with pytest.raises(ValueError, match="survived"):
            render_qa_shell_page(
                _CANONICAL_SHELL,
                view_id="x__TOKEN__x",
                write_token="t",
            )

    def test_frozen_source_shell_satisfies_the_contract(self):
        """Cross-check against the FROZEN frontend lane (read-only).

        The frontend source shell must satisfy exactly the contract the
        daemon's renderer enforces (marker in head before any script;
        bootstrap block with both placeholders; nonce placeholder
        present; stable entry names referenced; no <base>).
        """
        repo_root = pathlib.Path(__file__).resolve().parents[3]
        source_shell = (
            repo_root
            / "frontend"
            / "projects"
            / "qa-app"
            / "src"
            / "index.html"
        )
        if not source_shell.is_file():  # pragma: no cover — tree shape
            pytest.skip("frozen frontend shell not present in this tree")
        template = source_shell.read_text(encoding="utf-8")
        baked = render_qa_shell_page(
            template, view_id="a" * 32, write_token="b" * 40
        )
        # The daemon-side marker constant is the byte string the frozen
        # shell actually carries.
        assert SHELL_MARKER.encode("utf-8") in baked.encode("utf-8")
        assert "<base" not in baked.lower()
        # The bootstrap contract the SPA lane pinned.
        assert 'id="ens-qa-bootstrap"' in baked
        assert '"view_id"' in baked and '"token"' in baked
        # Stable entry names (R-ASSET-PIN) appear by absolute URL in the
        # POSTBUILD gate's rewrite — the SOURCE shell may reference the
        # hashed names; the gate copies them to the stable names. Only
        # assert what the source genuinely pins.
        assert "__CSP_NONCE__" in baked

    def test_frozen_postbuild_gate_pins_the_same_marker_and_entry_names(self):
        repo_root = pathlib.Path(__file__).resolve().parents[3]
        gate = repo_root / "frontend" / "scripts" / "qa-app-postbuild.mjs"
        if not gate.is_file():  # pragma: no cover — tree shape
            pytest.skip("frozen postbuild gate not present in this tree")
        text = gate.read_text(encoding="utf-8")
        import re

        gate_marker = re.search(
            r"const SHELL_MARKER = '(.*)';", text
        ).group(1)
        assert gate_marker == SHELL_MARKER
        gate_js = re.search(r"const STABLE_JS = '(.*)';", text).group(1)
        gate_css = re.search(r"const STABLE_CSS = '(.*)';", text).group(1)
        assert {gate_js, gate_css} == set(QA_APP_STABLE_ENTRY_NAMES)

    def test_stable_entry_names_are_the_ruled_pin(self):
        assert QA_APP_STABLE_ENTRY_NAMES == frozenset(
            {"entry.js", "entry.css"}
        )


class TestShellCspBuilder:
    """A1 — ``_shell_csp_value`` equals the plan §5.2 D3b literal."""

    def test_equals_the_plan_literal(self):
        nonce = "ABCD1234"
        assert _shell_csp_value(nonce) == _D3B_SHELL_CSP_LITERAL.format(
            nonce=nonce
        )

    def test_nonce_is_interpolated_in_both_fetch_directives(self):
        csp = _shell_csp_value("n1")
        assert f"script-src 'self' 'nonce-n1'" in csp
        assert f"style-src 'self' 'nonce-n1'" in csp


# ─────────────────────────────────────────────────────────────────
# Group T — the §3.3 condition-1 test pair
# ─────────────────────────────────────────────────────────────────


class TestT1TemplateNeverMatches:
    """t1 — a template page NEVER matches → today's posture."""

    def test_template_page_gets_the_interactive_csp(self, app: FastAPI):
        resp = _fetch(app, _TEMPLATE_REL)
        assert resp.status_code == 200
        csp = resp.headers["content-security-policy"]
        nonce = None
        import re

        match = re.search(r"script-src 'nonce-([^']+)'", csp)
        assert match is not None
        nonce = match.group(1)
        # Byte-for-byte the template CSP (NO 'self' in script-src).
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
        assert "'self' 'nonce-" not in csp

    def test_template_bytes_are_byte_for_byte_after_substitution(
        self, app: FastAPI, reports_dir: pathlib.Path
    ):
        resp = _fetch(app, _TEMPLATE_REL)
        import re

        nonce = re.search(
            r"script-src 'nonce-([^']+)'",
            resp.headers["content-security-policy"],
        ).group(1)
        expected = _TEMPLATE_BODY.replace("__CSP_NONCE__", nonce)
        assert resp.text == expected

    def test_template_headers_are_exactly_todays_set(self, app: FastAPI):
        resp = _fetch(app, _TEMPLATE_REL)
        headers = dict(resp.headers)
        # No COOP on the template branch (today's posture).
        assert "cross-origin-opener-policy" not in headers
        assert headers["cache-control"] == "no-store"
        assert headers["x-content-type-options"] == "nosniff"
        assert int(headers["content-length"]) == len(resp.content)


class TestT2ShellAlwaysMatches:
    """t2 — a shell page ALWAYS matches → the D3b shell branch."""

    def test_shell_page_gets_the_d3b_csp(self, app: FastAPI):
        resp = _fetch(app, _SHELL_REL)
        assert resp.status_code == 200
        csp = resp.headers["content-security-policy"]
        nonce = _nonce_of(csp)
        assert csp == _D3B_SHELL_CSP_LITERAL.format(nonce=nonce)
        assert "script-src 'self' 'nonce-" in csp

    def test_shell_headers_carry_the_ruled_set(self, app: FastAPI):
        resp = _fetch(app, _SHELL_REL)
        headers = dict(resp.headers)
        assert headers["cache-control"] == "no-store"
        assert headers["cross-origin-opener-policy"] == "same-origin"
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["referrer-policy"] == "no-referrer"
        assert int(headers["content-length"]) == len(resp.content)

    def test_nonce_is_substituted_in_all_occurrences(
        self, app: FastAPI, reports_dir: pathlib.Path
    ):
        resp = _fetch(app, _SHELL_REL)
        nonce = _nonce_of(resp.headers["content-security-policy"])
        assert "__CSP_NONCE__" not in resp.text
        assert resp.text.count(f'ngCspNonce="{nonce}"') == 1
        assert resp.text.count(f'nonce="{nonce}"') == 1
        # The file on disk still carries the placeholder.
        on_disk = (reports_dir / "qa" / "spa.html").read_text("utf-8")
        assert on_disk.count("__CSP_NONCE__") == 2

    def test_bootstrap_values_survive_the_serve_substitution(
        self, app: FastAPI
    ):
        resp = _fetch(app, _SHELL_REL)
        values = json.loads(
            resp.text.split('id="ens-qa-bootstrap">', 1)[1].split(
                "</script>", 1
            )[0]
        )
        assert set(values) == {"view_id", "token"}
        assert values["view_id"] == "a" * 32


class TestT3SniffBounded:
    """t3 — the sniff window is the FIRST 64 KiB."""

    def test_is_shell_page_is_bounded(self):
        marker = _SHELL_MARKER
        inside = b"x" * (_SHELL_MARKER_SNIFF_BYTES - len(marker)) + marker
        assert _is_shell_page(inside) is True
        outside = b"x" * (_SHELL_MARKER_SNIFF_BYTES + 1) + marker
        assert _is_shell_page(outside) is False
        assert _is_shell_page(marker) is True
        assert _is_shell_page(b"") is False

    def test_marker_beyond_the_window_serves_the_template_branch(
        self, app: FastAPI, reports_dir: pathlib.Path, monkeypatch
    ):
        deep = b"z" * (_SHELL_MARKER_SNIFF_BYTES + 16) + _SHELL_MARKER
        (reports_dir / "qa" / "deep.html").write_bytes(
            deep + b"<body></body>"
        )
        app.state.live_view_interactive_service = _FakeInteractiveService(
            {(_ROOT, "qa/deep.html"): SimpleNamespace(id="deep")}
        )
        app.state.view_passcode_service = _StubPasscodeService(
            {(_ROOT, "qa/deep.html"): SimpleNamespace(
                generation=1, locked=False, wrapped_passcode=b""
            )}
        )
        resp = _fetch(app, "qa/deep.html")
        import re

        csp = resp.headers["content-security-policy"]
        match = re.search(r"script-src 'nonce-([^']+)'", csp)
        # NOT the shell branch: no 'self' in script-src.
        assert match is not None
        assert "'self' 'nonce-" not in csp
        assert "cross-origin-opener-policy" not in dict(resp.headers)

    def test_marker_at_the_window_edge_is_inside(
        self, app: FastAPI, reports_dir: pathlib.Path
    ):
        edge = b"z" * (_SHELL_MARKER_SNIFF_BYTES - len(_SHELL_MARKER))
        (reports_dir / "qa" / "edge.html").write_bytes(
            edge + _SHELL_MARKER + b"<body></body>"
        )
        app.state.live_view_interactive_service = _FakeInteractiveService(
            {(_ROOT, "qa/edge.html"): SimpleNamespace(id="edge")}
        )
        app.state.view_passcode_service = _StubPasscodeService(
            {(_ROOT, "qa/edge.html"): SimpleNamespace(
                generation=1, locked=False, wrapped_passcode=b""
            )}
        )
        resp = _fetch(app, "qa/edge.html")
        assert resp.headers["cross-origin-opener-policy"] == "same-origin"


class TestT4RaisingLookupKeepsTodaysPosture:
    """t4 — marker absent after a RAISING lookup → today's posture."""

    def test_raising_lookup_never_reaches_the_discriminator(
        self, app: FastAPI
    ):
        app.state.live_view_interactive_service = (
            _RaisingInteractiveService()
        )
        resp = _fetch(app, _SHELL_REL)
        assert resp.status_code == 200
        headers = dict(resp.headers)
        # The ORDINARY root CSP (the raw lane's sandbox posture) — the
        # per-page hook never ran.
        assert headers["content-security-policy"] == "sandbox allow-scripts"
        assert headers["cache-control"] == "private, max-age=60"
        assert "cross-origin-opener-policy" not in headers
        assert "__CSP_NONCE__" in resp.text


class TestT5BundleMissing:
    """t5 — shell published, bundle missing → the static notice."""

    def test_missing_bundle_serves_the_notice_never_the_template(
        self, app: FastAPI, qa_bundle_dir: pathlib.Path, monkeypatch, caplog
    ):
        empty = qa_bundle_dir.parent / "empty"
        empty.mkdir()
        _patch_qa_app_payload(monkeypatch, empty)
        with caplog.at_level("ERROR", logger="daemon.routers.live_views"):
            resp = _fetch(app, _SHELL_REL)
        assert resp.status_code == 200
        headers = dict(resp.headers)
        assert headers["cache-control"] == "no-store"
        assert headers["content-security-policy"] == _SPA_UNAVAILABLE_CSP
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["referrer-policy"] == "no-referrer"
        body = resp.text
        # The static notice — NO scripts, NO template render, NO shell.
        assert "Q&amp;A unavailable" in body
        assert "<script" not in body.lower()
        assert "ens-qa-bootstrap" not in body
        assert "spa-shell" not in body
        assert "const TOKEN" not in body
        # The loud log fired.
        assert any(
            "qa-app bundle is MISSING" in record.getMessage()
            for record in caplog.records
        )

    def test_partially_built_bundle_is_unavailable_too(
        self, app: FastAPI, qa_bundle_dir: pathlib.Path, monkeypatch
    ):
        from daemon.routers import live_views as lv_router_module

        (qa_bundle_dir / "entry.css").unlink()
        resp = _fetch(app, _SHELL_REL)
        assert resp.status_code == 200
        assert "Q&amp;A unavailable" in resp.text


# ─────────────────────────────────────────────────────────────────
# Group ROTATE — the SAME-RENDERER rule (D3b (iv) rotate path)
# ─────────────────────────────────────────────────────────────────


class TestRotateSameRendererRule:
    """``_rewrite_published_page`` re-renders with the SAME renderer."""

    def test_shell_page_rotates_as_a_shell_with_the_new_token(
        self, tmp_path: pathlib.Path, monkeypatch
    ):
        from daemon.tools.live_view_qa import (
            _renderer_of_existing_page,
            _rewrite_published_page,
        )

        bundle = tmp_path / "bundle"
        bundle.mkdir()
        (bundle / "index.html").write_text(_CANONICAL_SHELL, encoding="utf-8")
        (bundle / "entry.js").write_text("e")
        (bundle / "entry.css").write_text("e")
        # S1: BOTH seams — the rotate path is the TOOL lane, whose
        # ``_load_shell_template`` reads the SERVICE seam directly.
        _patch_qa_app_payload(monkeypatch, bundle)

        target = tmp_path / "reports" / "spa.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_published_shell(), encoding="utf-8")
        assert _renderer_of_existing_page(target) == "shell"

        new_token = "newtoken" + "9" * 32
        err = _rewrite_published_page(
            target,
            view_id="a" * 32,
            title="t",
            questions=[],
            write_token=new_token,
        )
        assert err is None
        after = target.read_text(encoding="utf-8")
        # Still a SHELL page: the marker survived, the NEW token is
        # baked, the view_id is unchanged, and no template-only markup
        # appeared.
        assert SHELL_MARKER in after
        assert json.dumps(new_token) in after
        assert json.dumps("a" * 32) in after
        assert "PAGE_SCRIPT" not in after
        assert "<form" not in after.lower()
        # And the render used the bundle's template (the stable entry
        # URLs ride the baked shell).
        assert "/views/public/qa-app/entry.js" in after

    def test_template_page_rotates_as_a_template(
        self, tmp_path: pathlib.Path
    ):
        from daemon.tools.live_view_qa import (
            _renderer_of_existing_page,
            _rewrite_published_page,
        )
        from daemon.services.live_view_qa_render import (
            render_interactive_page,
        )

        target = tmp_path / "reports" / "legacy.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            render_interactive_page(
                view_id="a" * 32,
                title="legacy",
                questions=[
                    {"id": "q1", "text": "Q?", "type": "text",
                     "required": False, "options": None,
                     "recommended": None}
                ],
                write_token="old-token" + "1" * 30,
            ),
            encoding="utf-8",
        )
        assert _renderer_of_existing_page(target) == "template"

        new_token = "rotated" + "7" * 33
        err = _rewrite_published_page(
            target,
            view_id="a" * 32,
            title="legacy",
            questions=[
                {"id": "q1", "text": "Q?", "type": "text",
                 "required": False, "options": None, "recommended": None}
            ],
            write_token=new_token,
        )
        assert err is None
        after = target.read_text(encoding="utf-8")
        assert SHELL_MARKER not in after
        assert json.dumps(new_token) in after

    def test_unreadable_page_classifies_as_template(self, tmp_path):
        from daemon.tools.live_view_qa import _renderer_of_existing_page

        assert _renderer_of_existing_page(
            tmp_path / "does-not-exist.html"
        ) == "template"


# ─────────────────────────────────────────────────────────────────
# Group SEL — the D5/D5a publish-time selector
# ─────────────────────────────────────────────────────────────────


class TestRendererSelector:
    """D5/D5a — publish-time selection; soak default = ``template``."""

    def test_default_is_template_during_soak(self):
        from daemon.tools.live_view_qa import (
            RENDERER_SELECTOR_DEFAULT,
            RENDERER_SHELL,
            RENDERER_TEMPLATE,
            _RENDERER_CHOICES,
        )

        assert RENDERER_TEMPLATE == "template"
        assert RENDERER_SHELL == "shell"
        assert _RENDERER_CHOICES == ("template", "shell")
        assert RENDERER_SELECTOR_DEFAULT == RENDERER_TEMPLATE

    def test_publish_input_schema_default_is_template(self):
        from daemon.tools.live_view_qa import ViewQaPublishInput

        assert ViewQaPublishInput(
            path="qa/x.html", title="t", questions=[]
        ).renderer == "template"

    def test_no_spa_query_param_anywhere_in_the_daemon(self):
        """R-DUAL-TOKEN ruling (a): ``?spa`` is REMOVED — add nothing."""
        daemon_root = pathlib.Path(__file__).resolve().parents[2] / "daemon"
        offenders = []
        for py in daemon_root.rglob("*.py"):
            text = py.read_text(encoding="utf-8", errors="replace")
            for needle in ('"?spa"', "'?spa'", '"spa="', "'spa='"):
                if needle in text:
                    offenders.append(f"{py.name}: {needle}")
        assert offenders == []
