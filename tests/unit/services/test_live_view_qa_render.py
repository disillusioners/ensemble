"""Unit tests for ``daemon.services.live_view_qa_render`` — the SPA
SHELL page renderer, the detail document and the excerpt flattener.

S2 (2026-12-21): the legacy TEMPLATE renderer is DELETED (the typed
controls — radio / checkbox / textarea — the per-question detail
control and the ONE notify action all rode it). This module now covers
the SHELL bake (``render_qa_shell_page``), the detail document and its
CSP. The tests pin the rendered OUTPUT (the markup the browser
receives), not the renderer's internals.
"""

import asyncio
import json
import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.pool import NullPool
from sqlmodel import SQLModel

from daemon.config import LiveViewsConfig, LiveViewsRootConfig
from daemon.services.live_views import LiveViewsService
from daemon.services.view_passcode_service import (
    ViewPasscodeCipher,
    ViewPasscodeService,
    VerifyRateLimiter,
)
from daemon.services.live_view_interactive_service import LiveViewInteractiveService
from daemon.routers.live_view_interactive import build_router as build_interactive_router
from daemon.routers.live_views import build_router as build_live_views_router
from daemon.tools.live_view_qa import create_live_view_qa_tools

_TEST_FERNET_KEY = b"Z6gPqrtSzfIcd1aVvbiGoeY9N-99lxx7dx1lzh4fDoE="


def _make_engine(tmp_path):
    db = tmp_path / "iv.sqlite"
    eng = create_engine(
        f"sqlite:///{db}",
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
    )

    @sa_event.listens_for(eng, "connect")
    def _pragma(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    SQLModel.metadata.create_all(eng)
    return eng


class _JobServiceDouble:
    def __init__(self):
        self.calls = []

    async def enqueue(self, **kw):
        self.calls.append(kw)

        class Job:
            job_id = "job-1"

        return Job()


def _build_manager(engine, reports_dir, passcode_service, interactive_service):
    class Mgr:
        pass

    m = Mgr()
    cfg = LiveViewsConfig()
    cfg.roots["reports"] = LiveViewsRootConfig(
        type="filesystem", path=str(reports_dir.resolve()), allowed_extensions=["html"]
    )
    lv = LiveViewsService(config=cfg)
    m.live_views_service = lv
    m.view_passcode_service = passcode_service
    m._view_passcode_service = passcode_service
    m.live_view_interactive_service = interactive_service
    m._live_view_interactive_service = interactive_service
    m.engine = engine
    m._engine = engine
    return m


@pytest.fixture
def engine(tmp_path):
    eng = _make_engine(tmp_path)
    yield eng
    eng.dispose()


@pytest.fixture
def reports_dir(tmp_path):
    p = tmp_path / "reports"
    p.mkdir()
    return p


@pytest.fixture
def cipher():
    return ViewPasscodeCipher(encryption_key=_TEST_FERNET_KEY)


@pytest.fixture
def passcode_service(engine, cipher):
    return ViewPasscodeService(engine=engine, cipher=cipher)


@pytest.fixture
def interactive_service(engine):
    return LiveViewInteractiveService(engine=engine)


@pytest.fixture
def job_service():
    return _JobServiceDouble()


@pytest.fixture
def manager(engine, reports_dir, passcode_service, interactive_service):
    return _build_manager(engine, reports_dir, passcode_service, interactive_service)


class _ManagerMessageLaneDouble:
    """A manager double exposing ONLY the message lane (P3 contract).

    ``_enqueue_creator_job`` resolves ``request.app.state.manager`` and
    calls ``enqueue_message_job(instance_id=..., message=...,
    source="live-view-interactive", priority=5)`` — the tool lane's
    ``job_queue_service.enqueue`` must NEVER be reached by the page's
    notify flow (revive-in-place, never a fresh spawn).
    """

    def __init__(self, instance_id: str):
        self.instance_id = instance_id
        self.calls: list[dict] = []

    async def enqueue_message_job(self, **kw):
        self.calls.append(kw)

        class _Result:
            job_id = "job-1"
            message_id = "msg-1"
            instance_id = kw.get("instance_id")
            status = "queued"

        return _Result()


@pytest.fixture
def app(manager, passcode_service, interactive_service, job_service):
    lv = manager.live_views_service
    cipher = passcode_service._cipher
    a = FastAPI()
    a.include_router(build_interactive_router())
    a.include_router(build_live_views_router())
    a.state.live_views_service = lv
    a.state.live_view_interactive_service = interactive_service
    a.state.view_passcode_service = passcode_service
    a.state.view_passcode_cipher = cipher
    a.state.view_passcode_grant_ttl_seconds = 86400
    a.state.verify_rate_limiter = VerifyRateLimiter(capacity=5, refill_per_minute=5)
    a.state.job_queue_service = job_service
    a.state.manager = _ManagerMessageLaneDouble("inst-ari-1")
    return a


# ---------- (d) keep intent of existing tests ----------


def test_real_lane_end_to_end(manager, app, job_service, monkeypatch, tmp_path):
    tools = create_live_view_qa_tools(manager, current_instance_id="inst-ari-1", agent_id="ari")
    assert len(tools) >= 1
    tool = tools[0]

    # default publish now yields a SHELL page, which needs a built qa-app
    # bundle at the seam publish reads. Provide one (mirroring the tool
    # tests' fixture) so the lane can publish.
    import daemon.services.live_views as _lv

    _bundle = tmp_path / "qa-app-bundle-lane"
    _bundle.mkdir(exist_ok=True)
    _bundle.joinpath("index.html").write_text(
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
        '  <script type="application/json" id="ens-qa-bootstrap">'
        '{"view_id": __VIEW_ID__, "token": __TOKEN__}</script>\n'
        '  <script src="/views/public/qa-app/entry.js" type="module" '
        'nonce="__CSP_NONCE__"></script>\n'
        "</body>\n"
        "</html>\n",
        encoding="utf-8",
    )
    _bundle.joinpath("entry.js").write_text("console.log('entry');")
    _bundle.joinpath("entry.css").write_text("/* entry */")
    monkeypatch.setattr(_lv, "qa_app_asset_root_dir", lambda: _bundle)

    questions = [
        {"text": "Required Q", "type": "text", "required": True, "options": None, "recommended": None},
        {"text": "Optional Q", "type": "single", "required": False, "options": ["a", "b"],
         "recommended": None, "detail": "# Rich detail\n\nSome **content**", "detail_visibility": "collapsed"},
    ]
    res = asyncio.run(tool.ainvoke({"path": "qa.html", "title": "T", "questions": questions}))
    assert isinstance(res, str)

    def parse(label):
        for line in res.splitlines():
            if line.startswith(label):
                return line[len(label):].strip()
        return None

    public_url = parse("Public URL:")
    passcode = parse("Passcode:")
    view_id = parse("View ID:")
    assert public_url and passcode and view_id, res

    if "://" in public_url:
        from urllib.parse import urlparse

        page_path = urlparse(public_url).path
    else:
        page_path = public_url.split("?", 1)[0]
    assert page_path == "/views/public/reports/qa.html", page_path

    client = TestClient(app)

    # 1. GET without grant -> not the page body
    r0 = client.get(page_path)
    assert "Required Q" not in r0.text

    # 2. POST passcode -> 303 + Set-Cookie
    rpass = client.post(
        page_path, data={"code": passcode}, follow_redirects=False,
        headers={"X-Forwarded-Proto": "https"},
    )
    assert rpass.status_code == 303, rpass.text
    cookie_header = rpass.headers.get("set-cookie", "")
    assert "view_grant=" in cookie_header
    m = re.search(r"view_grant=([^;]+)", cookie_header)
    assert m
    grant_val = m.group(1)
    client.cookies.set("view_grant", grant_val, path=page_path)

    # 3. GET with grant -> 200, CSP, content-type
    rpage = client.get(page_path)
    assert rpage.status_code == 200
    assert rpage.headers.get("content-type", "").startswith("text/html")
    csp = rpage.headers.get("content-security-policy", "")
    assert csp, "no Content-Security-Policy on the served page"
    if "'nonce-" in csp:
        # The interactive (Q&A) page carries its OWN per-page CSP: it is
        # nonce-gated, carries NO ``sandbox`` directive (the page must
        # keep its normal origin so its own /state fetch is same-origin)
        # and carries NO ``unsafe-inline`` (the nonce IS the
        # authorisation).
        assert "sandbox" not in csp
        assert "unsafe-inline" not in csp
        assert "default-src 'none'" in csp
        assert "style-src" in csp
        assert "connect-src 'self'" in csp
        assert "form-action 'none'" in csp
        assert "base-uri 'none'" in csp
        assert "frame-ancestors 'none'" in csp
        # the SERVED body's nonce attribute is the nonce the CSP names
        nonce_match = re.search(r"'nonce-([^']+)'", csp)
        assert nonce_match, f"no script-src nonce in {csp!r}"
        nonce = nonce_match.group(1)
        # Shell page: the per-request nonce rides the served bytes on the
        # script-src attribute and ngCspNonce (no standalone
        # <script nonce=...> / <style nonce=...> tags the way the
        # retired template renderer emitted).
        assert nonce in rpage.text
        assert "__CSP_NONCE__" not in rpage.text
    else:
        # No per-page CSP lane on this tree: the ordinary root CSP
        # applies and the placeholder rides the served bytes verbatim.
        assert csp == "sandbox allow-scripts"
        assert "__CSP_NONCE__" in rpage.text
        nonce = None

    # 4. extract token from the shell bootstrap block (marker + bootstrap)
    assert '<meta name="ensemble-view" content="spa-shell">' in rpage.text
    bootstrap_match = re.search(r'id="ens-qa-bootstrap">(.*?)</script>', rpage.text, re.S)
    assert bootstrap_match, "bootstrap block not found"
    bootstrap = json.loads(bootstrap_match.group(1))
    assert set(bootstrap) == {"view_id", "token"}
    assert bootstrap["view_id"] == view_id
    token = bootstrap["token"]
    assert token

    base = "/views/public/interactive/" + view_id
    headers = {"X-View-Write-Token": token}

    # resolve question ids
    st0 = client.get(base + "/state", headers=headers)
    assert st0.status_code == 200, st0.text
    qdata = st0.json()["questions"]
    req_q = [q for q in qdata if q["required"]][0]
    opt_q = [q for q in qdata if not q["required"]][0]

    # 5. POST /answer -> 200
    rans = client.post(
        base + "/answer", json={"question_id": opt_q["id"], "value": "a"}, headers=headers
    )
    assert rans.status_code == 200, rans.text

    # 6. GET /state -> saved value there; can_commit still false
    st1 = client.get(base + "/state", headers=headers)
    assert st1.status_code == 200
    saved_opt = [q for q in st1.json()["questions"] if q["id"] == opt_q["id"]][0]
    assert saved_opt["answer"] == "a"
    assert st1.json()["can_commit"] is False

    # 7. RELOAD: the same page again — identical apart from the
    #    per-request CSP nonce (the served copy is re-nonced; the file
    #    on disk is never rewritten). The answer is still there.
    rpage2 = client.get(page_path)
    assert rpage2.status_code == 200
    csp2 = rpage2.headers.get("content-security-policy", "")
    if nonce is not None:
        nonce2_match = re.search(r"'nonce-([^']+)'", csp2)
        assert nonce2_match, f"no script-src nonce in {csp2!r}"
        nonce2 = nonce2_match.group(1)
        assert nonce2 != nonce, "the per-request nonce must be fresh"
        assert rpage2.text.replace(nonce2, "<NONCE>") == rpage.text.replace(
            nonce, "<NONCE>"
        )
    else:
        assert rpage2.content == rpage.content
    st2 = client.get(base + "/state", headers=headers)
    assert st2.status_code == 200
    idx = [i for i, q in enumerate(st2.json()["questions"]) if q["id"] == opt_q["id"]][0]
    assert st2.json()["questions"][idx]["answer"] == "a"

    # 8. POST /notify (the ONE primary action) with a required question
    #    unanswered -> 409 required_unanswered carrying required id
    rnotify1 = client.post(base + "/notify", headers=headers, json={})
    assert rnotify1.status_code == 409, rnotify1.text
    assert rnotify1.json()["error"] == "required_unanswered"
    assert req_q["id"] in rnotify1.json()["missing_question_ids"]

    # 9. answer required -> notify (commit + signal in ONE action) -> 200;
    #    commit.state committed; the creator signal rides the MESSAGE LANE
    #    (revive-in-place — the task lane's job service is NEVER called).
    rans2 = client.post(
        base + "/answer", json={"question_id": req_q["id"], "value": "hello"}, headers=headers
    )
    assert rans2.status_code == 200, rans2.text
    assert "answer_set_hash" in rans2.json()
    rnotify2 = client.post(base + "/notify", headers=headers, json={})
    assert rnotify2.status_code == 200, rnotify2.text
    nbody = rnotify2.json()
    assert nbody.get("notified") is True
    assert nbody.get("committed") is True
    assert nbody.get("answer_set_hash")
    assert nbody.get("job_id")
    st3 = client.get(base + "/state", headers=headers)
    assert st3.json()["commit"]["state"] == "committed"
    assert len(job_service.calls) == 0  # message lane, not the task lane
    assert app.state.manager.calls, "the message lane was never called"
    lane_call = app.state.manager.calls[-1]
    assert lane_call.get("instance_id") == "inst-ari-1"
    assert lane_call.get("source") == "live-view-interactive"
    assert lane_call.get("priority") == 5

    # 10. the detail document route (Variant T): anonymous GET 200 with
    #     the published content and NO credential anywhere.
    rdetail = client.get(base + "/detail/2")
    assert rdetail.status_code == 200, rdetail.text
    assert ">More detail</a>" not in rdetail.text  # no controls inside the doc
    assert "Question detail (2)" in rdetail.text  # the title is ordinal-only
    assert rdetail.headers.get("X-Content-Type-Options") == "nosniff"
    assert rdetail.headers.get("Referrer-Policy") == "no-referrer"
    assert "frame-src 'self'" in rdetail.headers.get("Content-Security-Policy", "")
    # anonymity: the write token never appears in the detail document
    assert token not in rdetail.text

    # 11. RELOAD: the served shell page is still served (200) and
    #     carries the shell marker + bootstrap block.
    rpage3 = client.get(page_path)
    assert rpage3.status_code == 200
    assert '<meta name="ensemble-view" content="spa-shell">' in rpage3.text
    assert 'id="ens-qa-bootstrap"' in rpage3.text


# ---------- (P4-v2) overlay / inline embed contract ----------


def test_detail_document_default_csp_and_topbar():
    """Default detail doc: CSP == template + topbar present."""
    from daemon.services.live_view_qa_render import (
        _QA_DETAIL_CSP_TEMPLATE,
        render_qa_detail_document,
    )

    body, headers = render_qa_detail_document(
        ordinal=1, question_text="Q", detail_markdown="d", nonce="N"
    )
    assert headers["Content-Security-Policy"] == _QA_DETAIL_CSP_TEMPLATE.format(nonce="N")
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert 'id="detail-close"' in body  # topbar present


def test_detail_document_embed_csp_and_body():
    """overlay/inline: frame-ancestors 'self', NOT 'none'; topbar absent; body.embed."""
    from daemon.services.live_view_qa_render import render_qa_detail_document

    for embed in ("overlay", "inline"):
        body, headers = render_qa_detail_document(
            ordinal=1, question_text="Q", detail_markdown="d",
            nonce="N", embed=embed,
        )
        csp = headers["Content-Security-Policy"]
        assert "frame-ancestors 'self'" in csp, embed
        assert "frame-ancestors 'none'" not in csp, embed
        assert "frame-src 'self'" in csp, embed
        assert "'nonce-N" in csp, embed
        # the SCRIPT-src carries no 'unsafe-inline' (style-src legitimately
        # keeps it — nonce-free by design, the mermaid CSP3 trap)
        script_src = csp.split("script-src ")[1].split(";")[0]
        assert "'unsafe-inline'" not in script_src, embed
        style_src = csp.split("style-src ")[1].split(";")[0]
        assert "'unsafe-inline'" in style_src, embed
        assert "'nonce-" not in style_src, embed
        assert 'id="detail-close"' not in body, embed  # topbar absent
        assert 'class="embed"' in body, embed
        # no sandbox attribute on any iframe in the embed document
        assert "sandbox=" not in body, embed


def test_detail_document_embed_overlay_close_code_inline_height_code():
    """overlay body carries the postMessage close; inline carries the height code."""
    from daemon.services.live_view_qa_render import render_qa_detail_document

    overlay_body, _ = render_qa_detail_document(
        ordinal=1, question_text="Q", detail_markdown="d", embed="overlay"
    )
    assert "qa-detail-close" in overlay_body
    inline_body, _ = render_qa_detail_document(
        ordinal=1, question_text="Q", detail_markdown="d", embed="inline"
    )
    assert "qa-detail-height" in inline_body
    # default keeps the legacy window.close()/history.back() behaviour
    default_body, _ = render_qa_detail_document(
        ordinal=1, question_text="Q", detail_markdown="d"
    )
    assert "window.close()" in default_body
    assert "history.back()" in default_body


def test_detail_document_unknown_embed_value_is_default():
    """An unknown embed value normalizes to the default document."""
    from daemon.services.live_view_qa_render import (
        _QA_DETAIL_CSP_TEMPLATE,
        render_qa_detail_document,
    )

    body, headers = render_qa_detail_document(
        ordinal=1, question_text="Q", detail_markdown="d", nonce="N", embed="bogus"
    )
    assert headers["Content-Security-Policy"] == _QA_DETAIL_CSP_TEMPLATE.format(nonce="N")
    assert 'id="detail-close"' in body
    assert 'class="embed"' not in body


def test_rr_f2_m10b_prescan_runs_regardless_of_strict(monkeypatch):
    """RR-F2 / mutant M10b — skip the PRE-substitution residue scan ⇒ RED.

    A payload carrying a prefix-family residue (``x__CSP_NONCE__``)
    processed with ``strict=False`` (the stored-bytes path's mode) is
    refused with a ``_ShellSubstitutionIncomplete``-class refusal and
    NOTHING is substituted. The payload's exact-token counts are
    otherwise VALID (4 nonce / 1 origin) so the strict count could NOT
    be what refuses it. This proves the pre-scan runs REGARDLESS of
    ``strict``.

    WHY the pre-scan is independently necessary: the post-substitution
    belt scan inspects bytes the substitution has already consumed, so
    it cannot catch a residue a boundary-unaware substitution (the M10
    regression shape) swallows. The pre-scan runs BEFORE any
    substitution, so it is the only gate that survives. This test
    monkeypatches the substitution step to be boundary-unaware (inside
    the test only — no production edit): under the current code the
    pre-scan still raises (it runs first), while under the M10b mutant
    (pre-scan skipped) the residue is consumed and the payload is
    served, turning the pin RED.
    """
    import re

    from daemon.services import live_view_qa_render as mod
    from daemon.services.live_view_qa_render import (
        _ShellSubstitutionIncomplete,
        _finalize_shell_bytes,
    )

    _AWARE = re.compile(
        rb"(?<![A-Za-z0-9_])(?:__CSP_NONCE__|__VIEWS_ORIGIN__)(?![A-Za-z0-9_])"
    )
    _UNAWARE = re.compile(rb"__CSP_NONCE[A-Za-z0-9_]*|__VIEWS_ORIGIN[A-Za-z0-9_]*")

    class _FakeMatch:
        def __init__(self, tok):
            self._tok = tok

        def group(self, n=0):
            return self._tok

    class _ProxyPattern:
        def sub(self, repl, string):
            if isinstance(repl, (bytes, bytearray)):
                # pre-scan path: boundary-aware, so the residue survives
                # in _stripped and the pre-scan raises.
                return _AWARE.sub(repl, string)
            # substitution path: boundary-unaware, consuming prefixes.
            def _repl(m):
                family = m.group(0)
                canonical = (
                    b"__CSP_NONCE__"
                    if family.startswith(b"__CSP_NONCE")
                    else b"__VIEWS_ORIGIN__"
                )
                return repl(_FakeMatch(canonical))

            return _UNAWARE.sub(_repl, string)

    monkeypatch.setattr(mod, "_SERVE_PLACEHOLDER_RE", _ProxyPattern())

    shell = (
        (b"__CSP_NONCE__ " * 4)
        + b"__VIEWS_ORIGIN__ "
        + b"x__CSP_NONCE__"
    )
    with pytest.raises(_ShellSubstitutionIncomplete):
        _finalize_shell_bytes(shell, "N", "https://x", strict=False)


