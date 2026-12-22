"""Unit tests for the qna-angular-spa SHELL renderer + discriminator.

WHY THIS FILE IS LARGE (house threshold >1000 lines ⇒ a rationale is
REQUIRED): the S2 lane owns the WHOLE public serve seam in one module —
the publish-side bake, the CSP builder, the shell/template
discriminator, the rotate rule, the lazy-conversion group (D4), the
serve-substitution pins (L3 / U1–U13) and the frontend gate cross-check
(L1 / L2 / L4). Every one of those groups is a SEPARATE mutation target
(S2-design.md §D7.1 / §D7.2: each mutant names THIS file as the place
it lands), so the groups are kept together behind banner comments rather
than split across modules — a split would scatter a mutant's home and
make "which test must turn RED" unanswerable. The file is a TEST
MODULE, not a library: the size is breadth of coverage, not complexity.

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
import logging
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
#: the bootstrap data block; the boot guard; the nonce
#: placeholder positions; absolute stable-entry URLs; no <base>).
#: The fixed nonce TOTAL is deliberately absent: L4 is a conformance
#: relation (every EXECUTABLE <script> carries exactly one nonce
#: placeholder), never a count.
#:
#: REALISTICITY (S2): the fixture carries the PRODUCTION shape, not a
#: toy — the marker, EXACTLY ONE executable inline
#: ``<script nonce="__CSP_NONCE__" data-ens-boot-guard>``, ``__VIEWS_ORIGIN__``
#: exactly once as a bare JS value, the boot-fallback container as the
#: FIRST element child of <body>
#: (``#ens-qa-boot-fallback[data-testid="qa-boot-fallback"][hidden]``,
#: the element the production guard reveals), and NO
#: ``<meta http-equiv="Content-Security-Policy">``. The bootstrap data
#: block is ``type="application/json"`` (NOT executable) and the entry
#: script is external (``src=``) — so the executable-inline count stays
#: at ONE, as in the built artifact.
_CANONICAL_SHELL = (
    "<!doctype html>\n"
    '<html lang="en">\n'
    "<head>\n"
    '  <meta charset="utf-8">\n'
    '  <meta name="ensemble-view" content="spa-shell">\n'
    "  <title>Q&amp;A</title>\n"
    '  <script nonce="__CSP_NONCE__" data-ens-boot-guard>\n'
    "    var ORIGIN = __VIEWS_ORIGIN__;\n"
    "  </script>\n"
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
    '  <qa-root ngCspNonce="__CSP_NONCE__"></qa-root>\n'
    '  <script type="application/json" id="ens-qa-bootstrap" '
    'nonce="__CSP_NONCE__">'
    '{"view_id": __VIEW_ID__, "token": __TOKEN__}</script>\n'
    '  <script src="/views/public/qa-app/entry.js" type="module" '
    'nonce="__CSP_NONCE__"></script>\n'
    '  <link rel="stylesheet" href="/views/public/qa-app/entry.css">\n'
    "</body>\n"
    "</html>\n"
)

#: The canonical shell WITHOUT the S2 boot guard (a pre-S2 stored page).
_CANONICAL_SHELL_NO_GUARD = _CANONICAL_SHELL.replace(
    '  <script nonce="__CSP_NONCE__" data-ens-boot-guard>\n'
    "    var ORIGIN = __VIEWS_ORIGIN__;\n"
    "  </script>\n",
    "",
)


def _published_shell_no_guard(view_id: str = "a" * 32, token: str = "b" * 40) -> str:
    """A BAKED pre-S2 stored page: the shell WITHOUT the boot guard.

    The bake happens FIRST (real view_id/token values at the bootstrap),
    the guard is stripped AFTER — the stored bytes parse and verify,
    they simply predate the S2 guard. (The raw template with the guard
    stripped is NOT a stored page: it still carries the __VIEW_ID__ /
    __TOKEN__ placeholders and can never parse.)"""
    return _published_shell(view_id=view_id, token=token).replace(
        '  <script nonce="__CSP_NONCE__" data-ens-boot-guard>\n'
        "    var ORIGIN = __VIEWS_ORIGIN__;\n"
        "  </script>\n",
        "",
        1,
    )

#: The legacy template page shape (NO marker; NONCE placeholders on
#: the style/script tags; an anchored VIEW_ID/TOKEN pair the conversion
#: seam can parse).
_TEMPLATE_BODY = (
    "<!DOCTYPE html>\n"
    '<html lang="en">\n'
    "<head>\n"
    '<style nonce="__CSP_NONCE__">body { color: #111; }</style>\n'
    "</head>\n"
    "<body>\n"
    '<script nonce="__CSP_NONCE__">\n'
    'const VIEW_ID = "' + "a" * 32 + '";\n'
    '  const TOKEN = "' + "b" * 43 + '";\n'
    "</script>\n"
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
            out.split('id="ens-qa-bootstrap"', 1)[1]
            .split(">", 1)[1]
            .split("</script>", 1)[0]
        )
        assert values == {"view_id": "abcd1234", "token": "tok-42"}

    def test_nonce_placeholder_survives_publish_untouched(self):
        out = _published_shell()
        # The publish bake replaces ONLY __VIEW_ID__ / __TOKEN__; the
        # per-request nonce placeholder rides to the serve path as-is.
        # No fixed TOTAL is pinned (L4 is a relation): every literal is
        # preserved and no __VIEW_ID__ / __TOKEN__ survives.
        assert out.count("__CSP_NONCE__") == _CANONICAL_SHELL.count("__CSP_NONCE__")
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

    def test_frozen_source_shell_is_refused_by_the_built_payload_l4(self):
        """Cross-check against the FROZEN frontend lane (read-only).

        L4 is BUILT-PAYLOAD-SCOPED: the SOURCE shell carries no
        entry-script position (the builder injects it), so the renderer
        refuses it with the DISTINCT ``shell_payload_not_built`` error —
        never a count mismatch, and never a baked page.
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
        with pytest.raises(ValueError, match="shell_payload_not_built"):
            render_qa_shell_page(
                template, view_id="a" * 32, write_token="b" * 40
            )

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
    """t1 (re-shaped, S2) — a stored TEMPLATE view never reaches the browser
    as template bytes: it converts (F3) or serves the typed notice."""

    def test_template_view_without_identity_serves_the_typed_notice(
        self, app: FastAPI
    ):
        # _TEMPLATE_BODY carries no anchored VIEW_ID/TOKEN pair => F3
        # fails at parse_miss => the typed notice (never template bytes).
        resp = _fetch(app, _TEMPLATE_REL)
        assert resp.status_code == 200
        headers = dict(resp.headers)
        assert headers["x-ensemble-qa-notice"] == "legacy_view_unconvertible"
        assert headers["cache-control"] == "no-store"
        assert headers["content-security-policy"] == (
            "default-src 'none'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'none'"
        )
        assert "nonce-" not in headers["content-security-policy"]
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["referrer-policy"] == "no-referrer"
        assert headers["cross-origin-opener-policy"] == "same-origin"
        assert int(headers["content-length"]) == len(resp.content)
        assert '<meta name="ensemble-qa-notice" content="legacy_view_unconvertible">' in resp.text

    def test_template_bytes_never_reach_the_body(
        self, app: FastAPI
    ):
        resp = _fetch(app, _TEMPLATE_REL)
        # Neither the placeholder-carrying stored bytes nor the old
        # template markup are served.
        assert "__CSP_NONCE__" not in resp.text
        assert 'const TOKEN' not in resp.text
        assert "spa-shell" not in resp.text  # no shell marker in the notice

    def test_template_notice_headers_are_the_ruled_set(self, app: FastAPI):
        resp = _fetch(app, _TEMPLATE_REL)
        headers = dict(resp.headers)
        assert headers["cross-origin-opener-policy"] == "same-origin"
        assert headers["cache-control"] == "no-store"
        assert headers["x-content-type-options"] == "nosniff"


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
        # Every placeholder position in the fixture is substituted (no
        # fixed TOTAL is pinned here: the built-payload count is L1's).
        # The guard element carries the per-request nonce (U2).
        import re as _re

        guard = _re.search(r"<script[^>]*data-ens-boot-guard[^>]*>", resp.text)
        assert guard is not None
        assert f'nonce="{nonce}"' in guard.group(0)
        assert resp.text.count(nonce) == _CANONICAL_SHELL.count("__CSP_NONCE__")
        # The file on disk still carries the placeholders.
        on_disk = (reports_dir / "qa" / "spa.html").read_text("utf-8")
        assert on_disk.count("__CSP_NONCE__") == _CANONICAL_SHELL.count(
            "__CSP_NONCE__"
        )

    def test_bootstrap_values_survive_the_serve_substitution(
        self, app: FastAPI
    ):
        resp = _fetch(app, _SHELL_REL)
        values = json.loads(
            resp.text.split('id="ens-qa-bootstrap"', 1)[1]
            .split(">", 1)[1]
            .split("</script>", 1)[0]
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
        # A marker beyond the 64 KiB sniff window is a MISS => the F3
        # lazy-conversion path. The bytes carry no parseable identity =>
        # the typed notice (never the template renderer, never raw bytes).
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
        assert resp.status_code == 200
        assert resp.headers["x-ensemble-qa-notice"] == "legacy_view_unconvertible"
        # The static notice CSP (never the template's nonce policy).
        assert "nonce-" not in resp.headers["content-security-policy"]
        assert resp.headers["cache-control"] == "no-store"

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
    """t5 (re-shaped, S2) — shell published, surface cannot load the bundle
    => never guard-less stored bytes: the F2 notice when the stored page
    carries no boot guard."""

    def test_missing_bundle_serves_the_notice_never_the_template(
        self, app: FastAPI, qa_bundle_dir: pathlib.Path, monkeypatch, caplog,
        reports_dir: pathlib.Path,
    ):
        empty = qa_bundle_dir.parent / "empty"
        empty.mkdir()
        _patch_qa_app_payload(monkeypatch, empty)
        # A pre-S2 stored shell page (no boot guard in its bytes).
        (reports_dir / "qa" / _SHELL_REL.split("/", 1)[1]).write_text(
            _CANONICAL_SHELL_NO_GUARD, encoding="utf-8"
        )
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
        self, app: FastAPI, qa_bundle_dir: pathlib.Path, monkeypatch,
        reports_dir: pathlib.Path,
    ):
        (qa_bundle_dir / "entry.css").unlink()
        (reports_dir / "qa" / _SHELL_REL.split("/", 1)[1]).write_text(
            _CANONICAL_SHELL_NO_GUARD, encoding="utf-8"
        )
        resp = _fetch(app, _SHELL_REL)
        assert resp.status_code == 200
        assert "Q&amp;A unavailable" in resp.text


class TestT5StoredBytesResidueRoutesToThePayloadNotice:
    """F1 stored-bytes fallback (the FIX-1 pin): a stored shell page
    whose bytes still carry a SERVE-PLACEHOLDER RESIDUE makes
    ``_finalize_shell_bytes`` raise ``_ShellSubstitutionIncomplete``.
    The old bare ``pass`` swallow fell into F2, whose operator-facing
    log named the WRONG cause ("this surface cannot serve the qa-app
    bundle"). The fix routes the failure to the payload notice (Rev 7
    payload class): the SAME unavailable response, the log-only reason
    ``shell_payload_malformed``.

    Mutant that must turn this RED: restoring the bare ``pass``
    swallow — the payload notice never fires and the F2 misattribution
    log does."""

    def test_residue_stored_bytes_serve_the_notice_with_the_payload_reason(
        self, app: FastAPI, qa_bundle_dir: pathlib.Path, monkeypatch,
        reports_dir: pathlib.Path, caplog,
    ):
        # The stored page: a WELL-BAKED shell (real identity at the
        # bootstrap, boot guard present — so the F1 gate admits the
        # bytes) plus ONE half-baked residue token: ``__CSP_NONCE_RESIDUE__``
        # lacks the trailing ``__``, so the serve substitution can
        # never match it and the residue check raises. F1' itself
        # refuses first (the fake service exposes no ``get_view``) —
        # exactly the F1 fallback path.
        stored = _published_shell() + "<!-- __CSP_NONCE_RESIDUE__ -->\n"
        (reports_dir / "qa" / _SHELL_REL.split("/", 1)[1]).write_text(
            stored, encoding="utf-8"
        )
        with caplog.at_level(
            "WARNING", logger="daemon.routers.live_views"
        ):
            resp = _fetch(app, _SHELL_REL)
        assert resp.status_code == 200
        headers = dict(resp.headers)
        # The SAME static 'SPA unavailable' notice as F2 — the
        # response body / status / CSP are unchanged by the fix.
        assert headers["cache-control"] == "no-store"
        assert headers["content-security-policy"] == _SPA_UNAVAILABLE_CSP
        assert "Q&amp;A unavailable" in resp.text
        # The log names the PAYLOAD reason — never the F2 bundle
        # misattribution.
        messages = [record.getMessage() for record in caplog.records]
        assert any(
            "shell_payload_malformed" in message for message in messages
        ), f"the payload notice never fired; captured={messages!r}"
        assert not any(
            "cannot serve the qa-app bundle" in message
            for message in messages
        ), f"the F2 misattribution log fired; captured={messages!r}"


# ─────────────────────────────────────────────────────────────────
# Group ROTATE — the SAME-RENDERER rule (D3b (iv) rotate path)
# ─────────────────────────────────────────────────────────────────


class TestRotateSameRendererRule:
    """The S2 rotate classifier (``_classify_view_for_rotate``, D6.3)."""

    def test_shell_page_rotates_as_a_shell_with_the_new_token(
        self, tmp_path: pathlib.Path, monkeypatch
    ):
        from daemon.tools.live_view_qa import (
            _classify_view_for_rotate,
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
        view = SimpleNamespace(id="a" * 32, renderer="shell")
        assert _classify_view_for_rotate(view, target) == ("shell", "")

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
        # baked, the view_id is unchanged.
        assert SHELL_MARKER in after
        assert json.dumps(new_token) in after
        assert json.dumps("a" * 32) in after
        assert "<form" not in after.lower()
        # And the render used the bundle's template (the stable entry
        # URLs ride the baked shell).
        assert "/views/public/qa-app/entry.js" in after

    def test_pre_column_template_page_is_frozen(self, tmp_path: pathlib.Path):
        from daemon.tools.live_view_qa import _classify_view_for_rotate

        target = tmp_path / "reports" / "legacy.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_TEMPLATE_BODY, encoding="utf-8")
        view = SimpleNamespace(id="a" * 32, renderer=None)
        assert _classify_view_for_rotate(view, target) == (
            "frozen",
            "legacy_view_rotation_frozen",
        )

    def test_unreadable_page_classifies_as_error(self, tmp_path):
        from daemon.tools.live_view_qa import _classify_view_for_rotate

        view = SimpleNamespace(id="a" * 32, renderer=None)
        assert _classify_view_for_rotate(
            view, tmp_path / "does-not-exist.html"
        ) == ("error", "rotation_target_unreadable")

    def test_converting_view_is_deferred_then_idle_re_check_converts(self):
        from daemon.tools.live_view_qa import _classify_view_for_rotate

        view = SimpleNamespace(
            id="a" * 32,
            renderer="template-converting",
            conversion_pending_since="2026-12-20T00:00:00+00:00",
        )
        # NOT idle => deferred (the refusal quotes the pending timestamp).
        assert _classify_view_for_rotate(
            view, None, idle_predicate=lambda v: False
        ) == ("deferred", "2026-12-20T00:00:00+00:00")

        class _Svc:
            def __init__(self):
                self.converted = []

            def mark_lazy_converted(self, view_id):
                self.converted.append(view_id)
                return True

        svc = _Svc()
        assert _classify_view_for_rotate(
            view, None, service=svc, idle_predicate=lambda v: True
        ) == ("shell", "")
        # The M2c re-check converted the row => no deadlock for a view
        # that is never re-read.
        assert svc.converted == ["a" * 32]

    def test_template_converting_without_idle_check_stays_deferred(self):
        from daemon.tools.live_view_qa import _classify_view_for_rotate

        view = SimpleNamespace(
            id="a" * 32, renderer="template-converting",
            conversion_pending_since="2026-12-20T00:00:00+00:00",
        )
        assert _classify_view_for_rotate(view, None)[0] == "deferred"


# ─────────────────────────────────────────────────────────────────
# Group SEL — the D5/D5a publish-time selector
# ─────────────────────────────────────────────────────────────────


class TestRendererSelector:
    """D5/D5a — publish-time selection; default = ``shell``."""

    def test_default_is_shell(self):
        from daemon.tools.live_view_qa import (
            RENDERER_SELECTOR_DEFAULT,
            RENDERER_SHELL,
            RENDERER_TEMPLATE,
            _RENDERER_CHOICES,
        )

        assert RENDERER_TEMPLATE == "template"
        assert RENDERER_SHELL == "shell"
        assert _RENDERER_CHOICES == ("template", "shell")
        assert RENDERER_SELECTOR_DEFAULT == RENDERER_SHELL

    def test_publish_input_schema_default_is_shell(self):
        from daemon.tools.live_view_qa import ViewQaPublishInput

        assert ViewQaPublishInput(
            path="qa/x.html", title="t", questions=[]
        ).renderer == "shell"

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


# ─────────────────────────────────────────────────────────────────
# Group CONVERSION — the S2 lazy-conversion seam (D1/D4/D5)
# ─────────────────────────────────────────────────────────────────


def _legacy_view(
    view_id: str = "a" * 32,
    token: str = "b" * 43,
    *,
    root_name: str = _ROOT,
    rel_path: str = _TEMPLATE_REL,
    renderer: str | None = None,
) -> SimpleNamespace:
    from types import SimpleNamespace

    return SimpleNamespace(
        id=view_id,
        root_name=root_name,
        rel_path=rel_path,
        renderer=renderer,
        created_at="2026-12-01T00:00:00+00:00",
        notified_at=None,
        conversion_pending_since=None,
    )


def _serving_app(
    reports_dir: pathlib.Path,
    qa_bundle_dir: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    service: Any,
    conversion_enabled: bool = True,
    public_surface_role: bool = True,
) -> FastAPI:
    from types import SimpleNamespace

    from daemon.config import LiveViewsConfig, LiveViewsRootConfig
    from daemon.routers.live_views import build_router
    from daemon.services.live_views import LiveViewsService
    from daemon.services.view_passcode_service import (
        ViewPasscodeCipher,
        VerifyRateLimiter,
    )

    from daemon.services.live_views import QA_APP_ASSET_EXTENSIONS

    _patch_qa_app_payload(monkeypatch, qa_bundle_dir)
    cfg = LiveViewsConfig()
    cfg.roots[_ROOT] = LiveViewsRootConfig(
        type="filesystem",
        path=str(reports_dir),
        allowed_extensions=["html"],
    )
    # The qa-app asset root as the public-surface sidecar configures it
    # (path == payload dir, closed extension set, read-only) => the
    # bundle-availability predicate's SECOND half can hold.
    cfg.roots["qa-app"] = LiveViewsRootConfig(
        type="filesystem",
        path=str(qa_bundle_dir),
        allowed_extensions=list(QA_APP_ASSET_EXTENSIONS),
        read_only=True,
    )
    application = FastAPI()
    application.include_router(build_router())
    application.state.live_views_service = LiveViewsService(config=cfg)
    application.state.live_view_interactive_service = service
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
    application.state.config = SimpleNamespace(
        services=SimpleNamespace(
            legacy_qa_template_conversion_enabled=conversion_enabled
        )
    )
    if public_surface_role:
        application.state.public_surface_role = True
    return application


def _clone_row(row: Any) -> Any:
    """A fresh stand-in with the SAME attributes (C1-1 double guard).

    ``vars()`` on a SimpleNamespace gives the attribute dict; anything
    without ``__dict__`` is returned as-is (the clone guard then
    degrades honestly for exotic doubles).
    """
    if hasattr(row, "__dict__"):
        return SimpleNamespace(**vars(row))
    return row


class _ConvertingService(_FakeInteractiveService):
    """The interactive service double WITH the conversion surface.

    C1-1: the PATH lookup and the ID lookup NEVER alias one object.
    Two rows at one path are legal in production (no UNIQUE on
    ``(root_name, rel_path)`` — the C7 orphan pair), so a double that
    returns the SAME object for both lookups masks
    persist-on-the-path-row bugs. The path-side rows are CLONED, so
    even a caller that passes one row in both dicts observes two
    distinct objects.
    """

    def __init__(self, path_rows: dict[tuple[str, str], Any], *,
                 rows: dict[str, Any], tokens: dict[str, str],
                 raise_on_get_view: bool = False,
                 renderer: str = "template-converting",
                 idle: bool = True) -> None:
        super().__init__(
            {key: _clone_row(row) for key, row in path_rows.items()}
        )
        self._rows = rows
        self._tokens = tokens
        self._raise_on_get_view = raise_on_get_view
        self._renderer = renderer
        self._idle = idle
        self.marked_converted: list[str] = []
        self.marked_pending: list[str] = []
        self.idle_seen: list[Any] = []

    def get_view(self, view_id: str) -> Any:
        if self._raise_on_get_view:
            raise RuntimeError("the view read exploded")
        row = self._rows.get(view_id)
        if row is not None and getattr(row, "renderer", None) is None:
            row.renderer = self._renderer
        return row

    def verify_token(self, view_id: str, token: str) -> bool:
        return self._tokens.get(view_id) == token

    def mark_lazy_converted(self, view_id: str) -> bool:
        self.marked_converted.append(view_id)
        return True

    def mark_lazy_pending(self, view_id: str) -> bool:
        self.marked_pending.append(view_id)
        return True

    def is_view_idle(self, view: Any) -> bool:
        self.idle_seen.append(view)
        return self._idle


def _conversion_app(
    reports_dir: pathlib.Path,
    qa_bundle_dir: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    service: Any,
    conversion_enabled: bool = True,
    public_surface_role: bool = True,
) -> FastAPI:
    return _serving_app(
        reports_dir, qa_bundle_dir, monkeypatch,
        service=service, conversion_enabled=conversion_enabled,
        public_surface_role=public_surface_role,
    )


class TestS2Conversion:
    """The S2 seam pins: F1'/F1/F2/F3 + the kill switch (K1/K2) + SEC-N2."""

    def test_pin_i_legacy_view_renders_on_the_shell(
        self, reports_dir, qa_bundle_dir, monkeypatch
    ):
        """pin (i) + D4-e: a legacy view WITH saved answers renders on the
        shell with the SAME view_id/token (no mint, no rotation), and the
        page is finalized from the CONVERTED bytes (nonce substituted)."""
        view = _legacy_view()
        service = _ConvertingService(
            {(_ROOT, _TEMPLATE_REL): view},
            rows={view.id: view},
            tokens={view.id: "b" * 43},
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=service
        )
        resp = _fetch(app, _TEMPLATE_REL)
        assert resp.status_code == 200
        assert SHELL_MARKER in resp.text          # the shell, not template bytes
        assert "__CSP_NONCE__" not in resp.text   # finalized from CONVERTED bytes
        assert "const TOKEN" not in resp.text     # no template script
        bootstrap = json.loads(
            resp.text.split('id="ens-qa-bootstrap"', 1)[1]
            .split(">", 1)[1].split("</script>", 1)[0]
        )
        assert bootstrap == {"view_id": view.id, "token": "b" * 43}
        nonce = _nonce_of(resp.headers["content-security-policy"])
        assert nonce in resp.text
        # The persist ran AFTER the response was built.
        assert service.marked_converted + service.marked_pending

    def test_pin_ii_token_mismatch_yields_the_typed_notice(
        self, reports_dir, qa_bundle_dir, monkeypatch, caplog
    ):
        """pin (ii) / D4-a: a wrong token => the typed notice, never a page."""
        view = _legacy_view()
        service = _ConvertingService(
            {(_ROOT, _TEMPLATE_REL): view},
            rows={view.id: view},
            tokens={view.id: "c" * 43},  # the stored token is NOT accepted
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=service
        )
        with caplog.at_level("WARNING", logger="daemon.routers.live_views"):
            resp = _fetch(app, _TEMPLATE_REL)
        assert resp.status_code == 200
        assert resp.headers["x-ensemble-qa-notice"] == "legacy_view_unconvertible"
        assert "spa-shell" not in resp.text
        assert "__CSP_NONCE__" not in resp.text
        assert any(
            "reason=verify_failed" in r.getMessage() for r in caplog.records
        )
        # NEVER persist on a notice path (D4-c).
        assert service.marked_converted == []
        assert service.marked_pending == []

    def test_get_view_raising_is_the_same_200_notice(
        self, reports_dir, qa_bundle_dir, monkeypatch, caplog
    ):
        """D4-f: a RAISING get_view is the same 200 notice, never a 500."""
        view = _legacy_view()
        service = _ConvertingService(
            {(_ROOT, _TEMPLATE_REL): view},
            rows={},
            tokens={},
            raise_on_get_view=True,
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=service
        )
        with caplog.at_level("WARNING", logger="daemon.routers.live_views"):
            resp = _fetch(app, _TEMPLATE_REL)
        assert resp.status_code == 200
        assert resp.headers["x-ensemble-qa-notice"] == "legacy_view_unconvertible"
        # The refusal reason is the SPECIFIC one (get_view_failed), not a
        # generic fallback: the seam catches the raising lookup itself.
        assert any(
            "reason=get_view_failed" in r.getMessage() for r in caplog.records
        )

    def test_foreign_path_is_refused(
        self, reports_dir, qa_bundle_dir, monkeypatch, caplog
    ):
        """D4-b: the row's path must match the request's path."""
        view = _legacy_view(rel_path="qa/elsewhere.html")
        service = _ConvertingService(
            {(_ROOT, _TEMPLATE_REL): view},
            rows={view.id: view},
            tokens={view.id: "b" * 43},
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=service
        )
        with caplog.at_level("WARNING", logger="daemon.routers.live_views"):
            resp = _fetch(app, _TEMPLATE_REL)
        assert resp.headers["x-ensemble-qa-notice"] == "legacy_view_unconvertible"
        assert any(
            "reason=path_mismatch" in r.getMessage() for r in caplog.records
        )

    def test_kill_switch_off_serves_the_notice_and_persists_nothing(
        self, reports_dir, qa_bundle_dir, monkeypatch, caplog
    ):
        """D4-i + K2: OFF => the notice (reason conversion_disabled) and
        NO renderer column write."""
        view = _legacy_view()
        service = _ConvertingService(
            {(_ROOT, _TEMPLATE_REL): view},
            rows={view.id: view},
            tokens={view.id: "b" * 43},
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch,
            service=service, conversion_enabled=False,
        )
        with caplog.at_level("WARNING", logger="daemon.routers.live_views"):
            resp = _fetch(app, _TEMPLATE_REL)
        assert resp.status_code == 200
        assert resp.headers["x-ensemble-qa-notice"] == "legacy_view_unconvertible"
        assert "__CSP_NONCE__" not in resp.text
        assert any(
            "reason=conversion_disabled" in r.getMessage()
            for r in caplog.records
        )
        # K2: no write to the renderer column either way.
        assert service.marked_converted == []
        assert service.marked_pending == []

    def test_k1_db_override_beats_env_at_the_seam(
        self, reports_dir, qa_bundle_dir, monkeypatch
    ):
        """K1: the seam reads the RESOLVED config, never ``os.environ``.

        The env var says True while the resolved config (a DB override)
        says False => the notice wins.
        """
        monkeypatch.setenv(
            "SERVICES_LEGACY_QA_TEMPLATE_CONVERSION_ENABLED", "true"
        )
        view = _legacy_view()
        service = _ConvertingService(
            {(_ROOT, _TEMPLATE_REL): view},
            rows={view.id: view},
            tokens={view.id: "b" * 43},
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch,
            service=service, conversion_enabled=False,
        )
        resp = _fetch(app, _TEMPLATE_REL)
        assert resp.headers["x-ensemble-qa-notice"] == "legacy_view_unconvertible"
        assert service.marked_converted == []
        assert service.marked_pending == []

    def test_sec_n2_bootstrap_id_prefix_trap_is_a_parse_miss(
        self, reports_dir, qa_bundle_dir, monkeypatch, caplog
    ):
        """SEC-N2 / D4-k: id="ens-qa-bootstrap-extra" does NOT match =>"""
        shell = _published_shell().replace(
            'id="ens-qa-bootstrap"', 'id="ens-qa-bootstrap-extra"'
        )
        (reports_dir / "qa" / _SHELL_REL.split("/", 1)[1]).write_text(
            shell, encoding="utf-8"
        )
        view = _legacy_view(view_id="a" * 32, rel_path=_SHELL_REL)
        service = _ConvertingService(
            {(_ROOT, _SHELL_REL): view},
            rows={view.id: view},
            tokens={view.id: "b" * 40},
            renderer="shell",
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=service
        )
        with caplog.at_level("WARNING", logger="daemon.routers.live_views"):
            resp = _fetch(app, _SHELL_REL)
        assert any(
            "reason=parse_miss" in r.getMessage() for r in caplog.records
        )
        # F1 fallback: the stored bytes carry the guard marker => served.
        assert resp.status_code == 200
        assert 'data-ens-boot-guard' in resp.text

    def test_u10_payload_missing_guard_less_bytes_get_the_f2_notice(
        self, reports_dir, qa_bundle_dir, tmp_path, monkeypatch
    ):
        """U10 / C3-e pin (2) (Rev 7): stored shell bytes WITHOUT the
        guard marker + the payload NOT on disk + a surface that cannot
        serve the bundle => the F2 typed notice. A missing payload is a
        DEPLOYMENT failure, so the notice is the 'SPA unavailable' one
        — never the raw guard-less bytes."""
        (reports_dir / "qa" / _SHELL_REL.split("/", 1)[1]).write_text(
            _published_shell_no_guard(), encoding="utf-8"
        )
        view = _legacy_view(view_id="a" * 32, rel_path=_SHELL_REL)
        service = _ConvertingService(
            {(_ROOT, _SHELL_REL): view},
            rows={view.id: view},
            tokens={view.id: "b" * 40},
            renderer="shell",
        )
        # public_surface_role=False => the surface cannot serve entry.js.
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch,
            service=service, public_surface_role=False,
        )
        # The payload is NOT on disk (no stable entries): re-patched on
        # BOTH seams AFTER app construction, so the request-time disk
        # check sees the empty dir.
        empty_payload = tmp_path / "empty-payload-u10"
        empty_payload.mkdir()
        _patch_qa_app_payload(monkeypatch, empty_payload)
        resp = _fetch(app, _SHELL_REL)
        assert resp.status_code == 200
        assert resp.headers["content-security-policy"] == _SPA_UNAVAILABLE_CSP
        assert "Q&amp;A unavailable" in resp.text
        # Never the raw guard-less bytes.
        assert "ens-qa-bootstrap" not in resp.text
        assert "data-ens-boot-guard" not in resp.text

    def test_u11_guard_less_bytes_with_loadable_bundle_are_served(
        self, reports_dir, qa_bundle_dir, monkeypatch
    ):
        """U11 (N1): stored shell bytes WITHOUT the guard marker + the
        surface CAN serve the bundle => the stored bytes ARE served.

        C3-e: the F1' re-render runs FIRST now, so this pin reaches the
        F1 stored-bytes arm through the F1'-FAILED fall-through (a
        verify_failed refusal): the SURFACE half of the gate — not the
        old F1' conjunction — is what admits the bytes."""
        (reports_dir / "qa" / _SHELL_REL.split("/", 1)[1]).write_text(
            _published_shell_no_guard(), encoding="utf-8"
        )
        view = _legacy_view(view_id="a" * 32, rel_path=_SHELL_REL)
        service = _ConvertingService(
            {(_ROOT, _SHELL_REL): view},
            rows={view.id: view},
            tokens={view.id: "z" * 43},  # never verifies => F1' fails
            renderer="shell",
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=service
        )
        resp = _fetch(app, _SHELL_REL)
        assert resp.status_code == 200
        assert 'id="ens-qa-bootstrap"' in resp.text
        assert _nonce_of(resp.headers["content-security-policy"]) in resp.text

    def test_d4_j_nonserving_surface_never_serves_the_raw_guardless_bytes(
        self, reports_dir, qa_bundle_dir, tmp_path, monkeypatch
    ):
        """D4-j: when the surface CANNOT serve the bundle, the RAW
        guard-less stored bytes must never be served (the black page R2
        forbids). C3-e composes: with the payload ON DISK the response
        is the F1' RE-RENDER (the guard present PROVES it — the stored
        bytes carry none); with the payload MISSING the response is the
        F2 notice. Neither is ever the raw bytes."""
        (reports_dir / "qa" / _SHELL_REL.split("/", 1)[1]).write_text(
            _published_shell_no_guard(), encoding="utf-8"
        )
        view = _legacy_view(view_id="a" * 32, rel_path=_SHELL_REL)
        service = _ConvertingService(
            {(_ROOT, _SHELL_REL): view},
            rows={view.id: view},
            tokens={view.id: "b" * 40},
            renderer="shell",
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch,
            service=service, public_surface_role=False,
        )
        # Payload on disk => the F1' re-render; the guard in the
        # response is the proof it is NOT the stored bytes.
        resp = _fetch(app, _SHELL_REL)
        assert resp.status_code == 200
        assert "data-ens-boot-guard" in resp.text
        # Payload missing => the F2 notice, never the raw bytes.
        empty_payload = tmp_path / "empty-payload-d4j"
        empty_payload.mkdir()
        _patch_qa_app_payload(monkeypatch, empty_payload)
        resp2 = _fetch(app, _SHELL_REL)
        assert resp2.status_code == 200
        assert resp2.headers["content-security-policy"] == _SPA_UNAVAILABLE_CSP
        assert "Q&amp;A unavailable" in resp2.text
        assert "ens-qa-bootstrap" not in resp2.text
        assert "data-ens-boot-guard" not in resp2.text

    def test_d4_h_logs_carry_no_token_and_no_page_bytes(
        self, reports_dir, qa_bundle_dir, monkeypatch, caplog
    ):
        """D4-h (S2/W1): no serve-path log record carries the raw token or
        page bytes — on BOTH the F3 (template) and the F1' (shell) lanes."""
        view = _legacy_view()
        service = _ConvertingService(
            {(_ROOT, _TEMPLATE_REL): view},
            rows={view.id: view},
            tokens={view.id: "b" * 43},
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=service
        )
        with caplog.at_level("DEBUG"):
            _fetch(app, _TEMPLATE_REL)
        # The shell lane: a stored shell page whose bootstrap does not
        # verify => the F1' failure log fires.
        shell_view = _legacy_view(view_id="a" * 32, rel_path=_SHELL_REL)
        shell_service = _ConvertingService(
            {(_ROOT, _SHELL_REL): shell_view},
            rows={shell_view.id: shell_view},
            tokens={shell_view.id: "z" * 43},  # never verifies
            renderer="shell",
        )
        app2 = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=shell_service
        )
        with caplog.at_level("DEBUG"):
            _fetch(app2, _SHELL_REL)
        assert caplog.records, "no serve-path log record was captured"
        for record in caplog.records:
            text = record.getMessage()
            assert "b" * 43 not in text, text
            assert "z" * 43 not in text, text
            assert "const TOKEN" not in text, text
            assert "<script" not in text, text
            # The view id is truncated to its 8-char prefix.
            assert "a" * 32 not in text, text

    def test_gated_view_still_serves_the_full_write_enabled_shell(
        self, reports_dir, qa_bundle_dir, monkeypatch
    ):
        """D5-b: the idle gate delays PERSISTING only; the shell renders."""
        view = _legacy_view()
        service = _ConvertingService(
            {(_ROOT, _TEMPLATE_REL): view},
            rows={view.id: view},
            tokens={view.id: "b" * 43},
            idle=False,
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=service
        )
        resp = _fetch(app, _TEMPLATE_REL)
        assert resp.status_code == 200
        assert SHELL_MARKER in resp.text
        # Persisted as PENDING (not converted) because the view is active.
        assert service.marked_pending == [view.id]
        assert service.marked_converted == []

    def test_c1_1_persist_keys_on_the_verified_row_not_the_path_row(
        self, reports_dir, qa_bundle_dir, monkeypatch
    ):
        """C1-1 PIN: with TWO rows at one path (the C7 orphan pair is
        legal — no UNIQUE on ``(root_name, rel_path)``), the persist
        keys on the ID-BOUND row the conversion VERIFIED (the identity
        extracted from the stored bytes), never on the path-lookup
        row, and the idle predicate is evaluated on THAT row only.

        Mutant that must turn this RED: persisting on the path-lookup
        row's id (the pre-fix behaviour)."""
        verified = _legacy_view(view_id="2" * 32)
        path_row = _legacy_view(view_id="1" * 32)
        service = _ConvertingService(
            # The path lookup returns the "1"-row; the id lookup (the
            # identity the stored bytes carry) resolves the "2"-row.
            {(_ROOT, _TEMPLATE_REL): path_row},
            rows={"2" * 32: verified},
            tokens={"2" * 32: "b" * 43},
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=service
        )
        # The stored page carries the "2"-row's identity.
        (reports_dir / "qa" / _TEMPLATE_REL.split("/", 1)[1]).write_text(
            _TEMPLATE_BODY.replace("a" * 32, "2" * 32), encoding="utf-8"
        )
        resp = _fetch(app, _TEMPLATE_REL)
        assert resp.status_code == 200
        assert SHELL_MARKER in resp.text
        # The persist carried the VERIFIED id — never the path row's.
        assert service.marked_converted == ["2" * 32]
        assert service.marked_pending == []
        assert "1" * 32 not in service.marked_converted + service.marked_pending
        # The idle predicate saw the VERIFIED row object only.
        assert service.idle_seen == [verified]

    def test_c3_e_payload_on_disk_guard_less_bytes_get_the_f1_re_render(
        self, reports_dir, qa_bundle_dir, monkeypatch
    ):
        """C3-e pin (1) (Rev 7): the payload IS on disk, the surface
        CANNOT serve the bundle, the stored bytes are guard-less =>
        the F1' RE-RENDER carrying the guard — NOT the F2 notice. The
        re-render's output ALWAYS carries the guard, so the
        entry.js-404 path yields exactly R2's message + link.

        Mutant that must turn this RED: the old F1' gate
        (``bundle_on_disk AND surface_can_serve_bundle``), which served
        the bare F2 notice here."""
        (reports_dir / "qa" / _SHELL_REL.split("/", 1)[1]).write_text(
            _published_shell_no_guard(), encoding="utf-8"
        )
        view = _legacy_view(view_id="a" * 32, rel_path=_SHELL_REL)
        service = _ConvertingService(
            {(_ROOT, _SHELL_REL): view},
            rows={view.id: view},
            tokens={view.id: "b" * 40},
            renderer="shell",
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch,
            service=service, public_surface_role=False,
        )
        resp = _fetch(app, _SHELL_REL)
        assert resp.status_code == 200
        # The F1' RE-RENDER (from the CURRENT payload), not the stored
        # bytes: the stored bytes are guard-less, so a guard in the
        # response proves the re-render.
        assert "data-ens-boot-guard" in resp.text
        assert 'id="ens-qa-bootstrap"' in resp.text
        # NOT the F2 notice.
        assert "Q&amp;A unavailable" not in resp.text
        assert "x-ensemble-qa-notice" not in resp.headers
        nonce = _nonce_of(resp.headers["content-security-policy"])
        assert nonce in resp.text

    def test_payload_class_bundle_missing_serves_the_unavailable_notice(
        self, reports_dir, qa_bundle_dir, tmp_path, monkeypatch, caplog
    ):
        """Rev 7 payload/deployment class, arm (a): the bundle missing
        on disk is a DEPLOYMENT property, not a view property => the
        static 'SPA unavailable' notice — NEVER
        ``legacy_view_unconvertible``. The log-only reason STILL
        records the specific cause (``shell_template_missing``).

        Mutant that must turn this RED: routing the payload class to
        ``legacy_view_unconvertible``."""
        view = _legacy_view()
        service = _ConvertingService(
            {(_ROOT, _TEMPLATE_REL): view},
            rows={view.id: view},
            tokens={view.id: "b" * 43},
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=service
        )
        # The payload is NOT on disk (no stable entries).
        empty_payload = tmp_path / "empty-payload-a"
        empty_payload.mkdir()
        _patch_qa_app_payload(monkeypatch, empty_payload)
        with caplog.at_level("WARNING", logger="daemon.routers.live_views"):
            resp = _fetch(app, _TEMPLATE_REL)
        assert resp.status_code == 200
        # The DEPLOYMENT notice — not the legacy-view one.
        assert "x-ensemble-qa-notice" not in resp.headers
        assert resp.headers["content-security-policy"] == _SPA_UNAVAILABLE_CSP
        assert "Q&amp;A unavailable" in resp.text
        # Never raw template bytes.
        assert "const TOKEN" not in resp.text
        assert "ens-qa-bootstrap" not in resp.text
        # The log-only reason records the SPECIFIC cause.
        assert any(
            "reason=shell_template_missing" in r.getMessage()
            for r in caplog.records
        )

    def test_payload_class_l4_refusal_serves_the_unavailable_notice(
        self, reports_dir, qa_bundle_dir, tmp_path, monkeypatch, caplog
    ):
        """Rev 7 payload/deployment class, arm (b): an S2 L4 refusal
        (``shell_payload_not_built``) is a SHIPPED-PAYLOAD property =>
        the static 'SPA unavailable' notice — NEVER
        ``legacy_view_unconvertible``. The log-only reason STILL
        records the specific L4 code.

        Mutant that must turn this RED: routing the L4 refusal to
        ``legacy_view_unconvertible``."""
        view = _legacy_view()
        service = _ConvertingService(
            {(_ROOT, _TEMPLATE_REL): view},
            rows={view.id: view},
            tokens={view.id: "b" * 43},
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=service
        )
        # The stable entries EXIST (bundle_on_disk True) but the
        # payload's index.html is NOT a built artifact (no entry-script
        # position) => the L4 shell_payload_not_built refusal.
        stale_payload = tmp_path / "stale-payload"
        stale_payload.mkdir()
        (stale_payload / "entry.js").write_text("console.log('entry');")
        (stale_payload / "entry.css").write_text("/* entry */")
        (stale_payload / "index.html").write_text(
            _CANONICAL_SHELL.replace(
                '  <script src="/views/public/qa-app/entry.js" type="module" '
                'nonce="__CSP_NONCE__"></script>\n',
                "",
            ),
            encoding="utf-8",
        )
        _patch_qa_app_payload(monkeypatch, stale_payload)
        with caplog.at_level("WARNING", logger="daemon.routers.live_views"):
            resp = _fetch(app, _TEMPLATE_REL)
        assert resp.status_code == 200
        # The DEPLOYMENT notice — not the legacy-view one.
        assert "x-ensemble-qa-notice" not in resp.headers
        assert resp.headers["content-security-policy"] == _SPA_UNAVAILABLE_CSP
        assert "Q&amp;A unavailable" in resp.text
        # Never raw template bytes.
        assert "const TOKEN" not in resp.text
        # The log-only reason records the SPECIFIC L4 code.
        assert any(
            "reason=shell_payload_not_built" in r.getMessage()
            for r in caplog.records
        )


# ─────────────────────────────────────────────────────────────────
# Group U — the serve-substitution pins (D3.7 U1–U9, SEC-N4/U13)
# ─────────────────────────────────────────────────────────────────


class TestServeSubstitutionPins:
    """The one-pass, boundary-aware serve substitution (L3 / D3.4)."""

    def test_u1_configured_origin_is_json_encoded_at_the_placeholder(
        self, reports_dir, qa_bundle_dir, monkeypatch
    ):
        """U1: the declared origin lands JSON-encoded at the placeholder."""
        from daemon.services.live_view_qa_render import _finalize_shell_bytes

        out = _finalize_shell_bytes(
            b"var ORIGIN = __VIEWS_ORIGIN__; " + (b"__CSP_NONCE__ " * 4),
            "N",
            "https://view.ensem.dev",
        )
        assert b'var ORIGIN = "https://view.ensem.dev";' in out
        assert b"__VIEWS_ORIGIN__" not in out

    def test_u2_the_guard_script_carries_the_per_request_nonce(self):
        """U2: the guard <script> carries the nonce (the fixture shape)."""
        import re

        guard = re.search(
            r"<script[^>]*data-ens-boot-guard[^>]*>", _CANONICAL_SHELL
        )
        assert guard is not None
        assert 'nonce="__CSP_NONCE__"' in guard.group(0)

    def test_u3_none_origin_is_empty_and_carries_no_host(self):
        """U3: external_base_url=None => empty origin, no host literal."""
        from daemon.services.live_view_qa_render import _finalize_shell_bytes

        out = _finalize_shell_bytes(
            b"var ORIGIN = __VIEWS_ORIGIN__; " + (b"__CSP_NONCE__ " * 4),
            "N",
            None,
        )
        assert b'var ORIGIN = "";' in out
        assert b"http" not in out

    def test_u4_malformed_origin_is_refused_to_empty(self):
        """U4: javascript:alert(1) => refused => empty origin.

        The refusal lives in the ROUTER's origin reader (the seam that
        substitutes the operator declaration): a non-http(s) scheme,
        a userinfo or a path is refused => "".
        """
        from daemon.routers import live_views as lv_router_module

        service = SimpleNamespace(
            declared_external_base_url="javascript:alert(1)"
        )
        # The origin reader is a closure over the request; exercise the
        # same rules through the module-level validator instead.
        assert lv_router_module._is_declared_views_origin(
            "javascript:alert(1)"
        ) is False
        assert lv_router_module._is_declared_views_origin(
            "https://view.ensem.dev"
        ) is True
        assert service.declared_external_base_url == "javascript:alert(1)"

    def test_u5_one_pass_property(self):
        """U5: a substituted value is never re-scanned.

        The value is substituted AFTER the single pass, so it is never
        re-substituted — but the PREFIX-FAMILY residual scan then
        refuses the copy (L3's fail-closed property): the served bytes
        never carry a placeholder family.
        """
        from daemon.services.live_view_qa_render import (
            _ShellSubstitutionIncomplete,
            _finalize_shell_bytes,
        )

        with pytest.raises(_ShellSubstitutionIncomplete):
            _finalize_shell_bytes(
                (b"__CSP_NONCE__ " * 4) + b"__VIEWS_ORIGIN__",
                "N",
                "https://x/__CSP_NONCE__",
            )

    def test_u6_residual_placeholder_refuses_the_copy(self):
        """U6: a typo'd placeholder => the copy is refused, not served."""
        from daemon.services.live_view_qa_render import (
            _ShellSubstitutionIncomplete,
            _finalize_shell_bytes,
        )

        with pytest.raises(_ShellSubstitutionIncomplete):
            _finalize_shell_bytes(b"var ORIGIN = __VIEWS_ORIGIN__X;", "N", "")

    def test_u7_origin_prefix_extended_mutant_refuses_the_copy(self):
        """U7: ``__VIEWS_ORIGIN__X`` => refused, never a served page."""
        from daemon.services.live_view_qa_render import (
            _ShellSubstitutionIncomplete,
            _finalize_shell_bytes,
        )

        with pytest.raises(_ShellSubstitutionIncomplete):
            _finalize_shell_bytes(b"var ORIGIN = __VIEWS_ORIGIN__X;", "N", "")

    def test_u8_origin_prefix_family_mutant_refuses_the_copy(self):
        """U8: ``__VIEWS_ORIGINS__`` => refused, never a served page."""
        from daemon.services.live_view_qa_render import (
            _ShellSubstitutionIncomplete,
            _finalize_shell_bytes,
        )

        with pytest.raises(_ShellSubstitutionIncomplete):
            _finalize_shell_bytes(b"var ORIGIN = __VIEWS_ORIGINS__;", "N", "")

    def test_u10_csp_nonce_prefix_family_mutant_refuses_the_copy(self):
        """U10 (new): ``x__CSP_NONCE__`` / ``__CSP_NONCES__`` => refused.

        The CSP-nonce analogue of U8: a prefix/partial residue in the
        nonce family must raise, never a served page. Count-based
        pre-substitution catches it even when the residue is boundary-
        adjacent (``x__CSP_NONCE__``) or pluralised (``__CSP_NONCES__``).
        """
        from daemon.services.live_view_qa_render import (
            _ShellSubstitutionIncomplete,
            _finalize_shell_bytes,
        )

        with pytest.raises(_ShellSubstitutionIncomplete):
            _finalize_shell_bytes(b"var X = x__CSP_NONCE__;", "N", "")
        with pytest.raises(_ShellSubstitutionIncomplete):
            _finalize_shell_bytes(b"var X = __CSP_NONCES__;", "N", "")

    def test_u9_no_residual_placeholder_substring_in_the_served_body(self):
        """U9: the served body carries NO placeholder-family substring."""
        from daemon.services.live_view_qa_render import _finalize_shell_bytes

        out = _finalize_shell_bytes(
            _CANONICAL_SHELL.replace("__VIEW_ID__", "a" * 32)
            .replace("__TOKEN__", "b" * 43).encode("utf-8"),
            "NONCE",
            "https://view.ensem.dev",
        )
        assert b"__CSP_NONCE" not in out
        assert b"__VIEWS_ORIGIN" not in out

    def test_u13_a_missing_views_service_yields_an_empty_origin(
        self, reports_dir, qa_bundle_dir, monkeypatch
    ):
        """U13 (SEC-N4): ``_resolve_service`` returns None => the origin
        substitutes as empty (message-only), never a crash."""
        view = _legacy_view()
        service = _ConvertingService(
            {(_ROOT, _TEMPLATE_REL): view},
            rows={view.id: view},
            tokens={view.id: "b" * 43},
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=service
        )
        # The service declares NO origin (the operator declaration is
        # unset) => the origin substitutes as empty (never a crash).
        app.state.live_views_service._external_base_url = None
        resp = _fetch(app, _TEMPLATE_REL)
        assert resp.status_code == 200
        assert SHELL_MARKER in resp.text
        # The origin substituted as EMPTY (no host literal).
        assert b'var ORIGIN = "";' in resp.content
        assert "view.ensem.dev" not in resp.text


class TestS2PersistDiagnostics:
    """D4-g (router leg, Rev 7 sweep): a failing persist soft-fails
    with the exception TYPE + the 8-char view-id prefix — and it NEVER
    breaks the read. The TRACEBACK is deliberately NOT logged (R1/W1
    conservative: ``exc_info=True`` here may echo SQL bound values)."""

    def test_a_failing_persist_still_serves_the_page(
        self, reports_dir, qa_bundle_dir, monkeypatch, caplog
    ):
        view = _legacy_view()
        service = _ConvertingService(
            {(_ROOT, _TEMPLATE_REL): view},
            rows={view.id: view},
            tokens={view.id: "b" * 43},
        )

        def _boom(view_id):
            raise RuntimeError("the database is on fire")

        service.mark_lazy_converted = _boom
        service.mark_lazy_pending = _boom
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=service
        )
        with caplog.at_level(logging.WARNING, logger="daemon.routers.live_views"):
            resp = _fetch(app, _TEMPLATE_REL)
        # The READ is never broken by a failing persist.
        assert resp.status_code == 200
        assert SHELL_MARKER in resp.text
        # The failure is diagnosable: the exception TYPE (log-only).
        messages = [r.getMessage() for r in caplog.records]
        assert any("lazy-conversion persist failed" in m for m in messages)
        record = next(
            r for r in caplog.records
            if "lazy-conversion persist failed" in r.getMessage()
        )
        assert "RuntimeError" in record.getMessage()
        # Rev 7 sweep: the traceback is NOT attached (exc_info may echo
        # SQL bound values) — the type name is the diagnosability.
        assert record.exc_info is None
        # The view id is truncated to its 8-char prefix; the full id and
        # the token never ride the log line.
        assert view.id[:8] in record.getMessage()
        assert view.id not in record.getMessage()
        assert "b" * 43 not in record.getMessage()

    def test_f1_render_error_log_carries_no_traceback_token_or_page_bytes(
        self, reports_dir, qa_bundle_dir, monkeypatch, caplog
    ):
        """F1' ``render_error`` (the generic escape): the serve-path log
        line carries the exception TYPE + the 8-char view-id prefix and
        the reason — NEVER a traceback, a token, or page bytes.

        The escape is forced at the ONLY unguarded step of the chain:
        ``_parse_bootstrap`` imports ``_TEMPLATE_IDENTITY_RE`` and scans
        the stored bytes with it (every view-specific failure around it
        is caught and mapped to a ``_ConversionRefusal``), so a scanner
        that raises is exactly the non-refusal escape the handler exists
        for.

        Mutant that must turn this RED: re-adding ``exc_info=True`` to
        that log call."""
        from daemon.services import live_view_qa_render as render_module

        class _ExplodingIdentityRe:
            def finditer(self, raw):
                raise RuntimeError("the identity scan exploded")

        view = _legacy_view()
        service = _ConvertingService(
            {(_ROOT, _TEMPLATE_REL): view},
            rows={view.id: view},
            tokens={view.id: "b" * 43},
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=service
        )
        monkeypatch.setattr(
            render_module, "_TEMPLATE_IDENTITY_RE", _ExplodingIdentityRe()
        )
        with caplog.at_level(
            logging.WARNING, logger="daemon.routers.live_views"
        ):
            resp = _fetch(app, _TEMPLATE_REL)
        # The response behaviour is unchanged: the deployment notice.
        assert resp.status_code == 200
        assert resp.headers["content-security-policy"] == _SPA_UNAVAILABLE_CSP
        assert "const TOKEN" not in resp.text
        records = [
            r for r in caplog.records
            if "reason=render_error" in r.getMessage()
        ]
        assert records, [r.getMessage() for r in caplog.records]
        record = records[0]
        text = record.getMessage()
        rendered = logging.Formatter().format(record)
        # NO traceback: neither attached nor rendered.
        assert record.exc_info is None
        assert "Traceback" not in rendered
        assert "the identity scan exploded" not in rendered
        # The TYPE is the diagnosability, with the 8-char prefix + reason.
        assert "RuntimeError" in text
        assert "reason=render_error" in text
        assert view.id[:8] in text
        assert view.id not in text
        # NO token, NO page bytes.
        assert "b" * 43 not in rendered
        assert "const TOKEN" not in rendered
        assert "<script" not in rendered

    def test_f1_prime_render_error_log_carries_no_traceback_token_or_page_bytes(
        self, reports_dir, qa_bundle_dir, monkeypatch, caplog
    ):
        """F1' ``render_error`` (the MARKER-PRESENT branch's generic
        escape): the serve-path log line carries the exception TYPE + the
        8-char view-id prefix and the reason — NEVER a traceback, a
        token, or page bytes.

        The escape is forced at the first unguarded step of the chain:
        ``_parse_bootstrap`` scans the stored bytes with
        ``_SHELL_BOOTSTRAP_RE`` before any mapped failure point (every
        view-specific failure around it is caught and mapped to a
        ``_ConversionRefusal``), so a scanner that raises is exactly the
        non-refusal escape the F1' handler exists for.

        Mutant that must turn this RED: re-adding ``exc_info=True`` to
        that log call."""
        from daemon.services import live_view_qa_render as render_module

        class _ExplodingBootstrapRe:
            def search(self, raw):
                raise RuntimeError("the bootstrap scan exploded")

        (reports_dir / "qa" / _SHELL_REL.split("/", 1)[1]).write_text(
            _published_shell(token="b" * 43), encoding="utf-8"
        )
        shell_view = _legacy_view(view_id="a" * 32, rel_path=_SHELL_REL)
        service = _ConvertingService(
            {(_ROOT, _SHELL_REL): shell_view},
            rows={shell_view.id: shell_view},
            tokens={shell_view.id: "b" * 43},
            renderer="shell",
        )
        app = _conversion_app(
            reports_dir, qa_bundle_dir, monkeypatch, service=service,
            public_surface_role=False,
        )
        monkeypatch.setattr(
            render_module, "_SHELL_BOOTSTRAP_RE", _ExplodingBootstrapRe()
        )
        with caplog.at_level(
            logging.WARNING, logger="daemon.routers.live_views"
        ):
            resp = _fetch(app, _SHELL_REL)
        # The READ is unchanged: the stored shell page still serves.
        assert resp.status_code == 200
        records = [
            r for r in caplog.records
            if "reason=render_error" in r.getMessage()
        ]
        assert records, [r.getMessage() for r in caplog.records]
        record = records[0]
        text = record.getMessage()
        rendered = logging.Formatter().format(record)
        # NO traceback: neither attached nor rendered.
        assert record.exc_info is None
        assert "Traceback" not in rendered
        assert "the bootstrap scan exploded" not in rendered
        # The TYPE is the diagnosability, with the 8-char prefix + reason.
        assert "RuntimeError" in text
        assert "reason=render_error" in text
        assert shell_view.id[:8] in text
        assert shell_view.id not in text
        # NO token, NO page bytes.
        assert "b" * 43 not in rendered
        assert "const TOKEN" not in rendered
        assert "<script" not in rendered


# ─────────────────────────────────────────────────────────────────
# Group GATE — the pin (iv) cross-check against the FRONTEND lane
# ─────────────────────────────────────────────────────────────────


class TestFrontendGateCrossCheck:
    """pin (iv): the daemon's CSP contract agrees with the frontend's.

    The COUNTS differ by artifact and MUST NOT be conflated:
    * the BUILT payload carries FOUR ``__CSP_NONCE__`` occurrences
      (root attribute, bootstrap data block, boot guard, entry script);
    * the SOURCE carries TWO (the root ``ngCspNonce`` + the boot
      guard's EXPLICIT nonce — D2.3's primary shape: the explicit
      authoring stays, so the root literal is NOT dropped).
    """

    def _repo_root(self) -> pathlib.Path:
        return pathlib.Path(__file__).resolve().parents[3]

    def test_the_build_gate_expects_four_nonce_occurrences(self):
        """L1 (the ONLY fixed count): the BUILT payload's count."""
        gate = self._repo_root() / "frontend" / "scripts" / "qa-app-postbuild.mjs"
        if not gate.is_file():  # pragma: no cover — tree shape
            pytest.skip("frontend build gate not present in this tree")
        import re

        text = gate.read_text(encoding="utf-8")
        match = re.search(r"EXPECTED_NONCE_OCCURRENCES\s*=\s*(\d+);", text)
        assert match is not None, "the build gate's expected count is missing"
        assert int(match.group(1)) == 4

    def test_the_source_shell_carries_two_nonce_literals(self):
        """The SOURCE count is TWO (root + the explicit guard nonce)."""
        source = (
            self._repo_root()
            / "frontend"
            / "projects"
            / "qa-app"
            / "src"
            / "index.html"
        )
        if not source.is_file():  # pragma: no cover — tree shape
            pytest.skip("frontend source shell not present in this tree")
        text = source.read_text(encoding="utf-8")
        assert text.count("__CSP_NONCE__") == 2, (
            "the source carries the root ngCspNonce literal AND the boot "
            "guard's explicit nonce literal (D2.3's primary shape)"
        )

    def test_the_source_shell_carries_one_origin_literal(self):
        source = (
            self._repo_root()
            / "frontend"
            / "projects"
            / "qa-app"
            / "src"
            / "index.html"
        )
        if not source.is_file():  # pragma: no cover — tree shape
            pytest.skip("frontend source shell not present in this tree")
        text = source.read_text(encoding="utf-8")
        assert text.count("__VIEWS_ORIGIN__") == 1

    def test_the_source_shell_has_one_executable_inline_script(self):
        """L2 (structural): exactly ONE executable inline <script>, and it
        carries the nonce."""
        import re

        source = (
            self._repo_root()
            / "frontend"
            / "projects"
            / "qa-app"
            / "src"
            / "index.html"
        )
        if not source.is_file():  # pragma: no cover — tree shape
            pytest.skip("frontend source shell not present in this tree")
        text = source.read_text(encoding="utf-8")
        executable = []
        for tag in re.findall(r"<script\b([^>]*)>", text, re.IGNORECASE):
            type_match = re.search(r"""\btype\s*=\s*["']([^"']*)["']""", tag)
            if type_match is not None:
                kind = type_match.group(1).strip().lower()
                if kind not in (
                    "module",
                    "text/javascript",
                    "application/javascript",
                    "text/ecmascript",
                    "application/ecmascript",
                ):
                    continue
            executable.append(tag)
        assert len(executable) == 1, executable
        assert 'nonce="__CSP_NONCE__"' in executable[0]

    def test_the_source_carries_no_prefix_family_residue(self):
        """The no-prose rule: no placeholder-family substring anywhere
        else in the source."""
        source = (
            self._repo_root()
            / "frontend"
            / "projects"
            / "qa-app"
            / "src"
            / "index.html"
        )
        if not source.is_file():  # pragma: no cover — tree shape
            pytest.skip("frontend source shell not present in this tree")
        text = source.read_text(encoding="utf-8")
        assert text.count("__CSP_NONCE") == 2
        assert text.count("__VIEWS_ORIGIN") == 1

    def test_l4_a_a_source_shaped_payload_is_not_count_pinned(self):
        """L4-a: the renderer pins a RELATION, never a total.

        A payload with a DIFFERENT number of executable scripts (and
        therefore a different nonce total) still bakes — the pin is
        "every executable script carries exactly one nonce".
        """
        payload = _CANONICAL_SHELL.replace(
            '  <link rel="stylesheet" href="/views/public/qa-app/entry.css">\n',
            '  <link rel="stylesheet" href="/views/public/qa-app/entry.css">\n'
            '  <script nonce="__CSP_NONCE__">window.__extra = 1;</script>\n',
        )
        out = render_qa_shell_page(
            payload, view_id="a" * 32, write_token="b" * 40
        )
        assert out.count("__CSP_NONCE__") == payload.count("__CSP_NONCE__")


class TestRrF2M10cWrongCountThroughF1Prime:
    """RR-F2 / mutant M10c — set ``strict=False`` at the F1′ call site
    (``live_views.py:1001-1003``) ⇒ RED.

    A marker-present page whose CURRENT-template render yields a wrong
    nonce count (3 nonces) served through the F1′ path ⇒ the
    payload-class notice ``shell_payload_malformed`` is served and
    nothing is substituted.
    """

    def test_marker_present_wrong_nonce_count_serves_payload_notice(
        self, reports_dir, qa_bundle_dir, monkeypatch, caplog,
    ):
        # Tamper the bundle template so the F1′ re-render yields 3 nonces.
        tampered = _CANONICAL_SHELL.replace(
            'ens-qa-bootstrap" nonce="__CSP_NONCE__">',
            'ens-qa-bootstrap">',
        )
        assert tampered.count("__CSP_NONCE__") == 3
        assert tampered.count("__VIEWS_ORIGIN__") == 1
        (qa_bundle_dir / "index.html").write_text(tampered, encoding="utf-8")

        # Marker-present, guard-less stored page (so the F1′ fallback
        # cannot serve the stored bytes and the payload notice is reached).
        (reports_dir / "qa" / _SHELL_REL.split("/", 1)[1]).write_text(
            _published_shell_no_guard(), encoding="utf-8"
        )

        view = _legacy_view(
            view_id="a" * 32, token="b" * 40, rel_path=_SHELL_REL
        )
        service = _ConvertingService(
            {(_ROOT, _SHELL_REL): view},
            rows={"a" * 32: view},
            tokens={"a" * 32: "b" * 40},
        )
        app = _serving_app(
            reports_dir, qa_bundle_dir, monkeypatch,
            service=service, public_surface_role=False,
        )

        import logging

        with caplog.at_level("WARNING", logger="daemon.routers.live_views"):
            resp = _fetch(app, _SHELL_REL)
        assert resp.status_code == 200
        headers = dict(resp.headers)
        assert headers["content-security-policy"] == _SPA_UNAVAILABLE_CSP
        assert "Q&amp;A unavailable" in resp.text
        assert "__CSP_NONCE" not in resp.text
        assert "__VIEWS_ORIGIN" not in resp.text
        messages = [record.getMessage() for record in caplog.records]
        assert any(
            "shell_payload_malformed" in message for message in messages
        ), f"shell_payload_malformed never logged; captured={messages!r}"
