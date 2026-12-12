import asyncio
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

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
    return a


# ---------- (d) keep intent of existing tests ----------


def test_rendering_contains_required_elements():
    qs = [
        {"id": "q1", "text": "Pick one", "type": "single", "required": True,
         "options": ["a", "b"], "recommended": "a"},
        {"id": "q2", "text": "Pick many", "type": "multi", "required": False,
         "options": ["x", "y"], "recommended": None},
        {"id": "q3", "text": "Free text", "type": "text", "required": True,
         "options": None, "recommended": None},
    ]
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(view_id="vid123", title="T", questions=qs, write_token="tok")
    # radio per single option
    assert html.count('type="radio"') >= 2
    # checkbox per multi option
    assert html.count('type="checkbox"') >= 2
    # text questions use a TEXTAREA (full width), not a text input
    assert "<textarea" in html
    assert 'type="text"' not in html.replace('data-answer-type="text"', "")
    # recommended marked: visible text + stable data attribute
    assert "(recommended)" in html
    assert 'data-recommended="true"' in html
    # save-state element, initial state "Not saved"
    assert "save-state" in html
    assert 'data-save-state="unsaved"' in html
    assert "Not saved" in html
    # buttons
    assert "Commit answers" in html
    assert "Notify the creator" in html


def test_rendered_text_question_is_a_full_width_textarea():
    """The text answer lane is a textarea, full width, resizable."""
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None}],
        write_token="tok",
    )
    assert '<textarea' in html
    # the CSS contract: full width + border-box + vertical resize
    assert "width: 100%" in html
    assert "box-sizing: border-box" in html
    assert "resize: vertical" in html
    # a responsive (max-width) container + the viewport meta
    assert "max-width" in html
    assert 'name="viewport"' in html


def test_nonce_placeholder_contract():
    """EXACTLY two nonce attributes — the ``<style>`` and the ``<script>``.

    The serving path (the live-views router) substitutes EVERY literal
    ``__CSP_NONCE__`` in the SERVED COPY with the per-request nonce; the
    literal on disk is never rewritten.  A missing / renamed / extra
    placeholder breaks the page under the per-page CSP (the script never
    executes), so the count is pinned here.
    """
    from daemon.services.live_view_qa_render import (
        CSP_NONCE_PLACEHOLDER,
        render_interactive_page,
    )

    assert CSP_NONCE_PLACEHOLDER == "__CSP_NONCE__"
    html = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None}],
        write_token="tok",
    )
    assert html.count(CSP_NONCE_PLACEHOLDER) == 2
    assert '<style nonce="__CSP_NONCE__">' in html
    assert '<script nonce="__CSP_NONCE__">' in html
    # NO other element carries a nonce attribute
    assert html.count("nonce=") == 2


def test_rendered_page_has_no_inline_style_attributes():
    """The per-page CSP is ``style-src 'nonce-<n>'`` — no ``unsafe-inline``.

    An inline ``style=`` ATTRIBUTE is blocked by that directive (the
    nonce applies to ``<style>`` elements, not to style attributes), so
    the page drives visibility with the ``hidden`` CONTENT attribute
    instead.
    """
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None}],
        write_token="tok",
    )
    assert "style=" not in html
    assert "<form" not in html.lower()


def test_typed_fields_are_escaped():
    """Every agent-typed field is escaped — no markup injection."""
    from daemon.services.live_view_qa_render import render_interactive_page

    hostile = '<script>alert("x")</script>'
    html = render_interactive_page(
        view_id="v", title=hostile,
        questions=[{"id": "q1", "text": hostile, "type": "single", "required": True,
                    "options": [hostile, "safe"], "recommended": "safe"}],
        write_token="tok",
    )
    assert "<script>alert" not in html
    assert hostile not in html
    assert "&lt;script&gt;" in html
    # the title is escaped in BOTH the <title> and the <h1>
    assert html.count("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;") >= 2


def test_recommended_not_in_options_rejected():
    qs = [{"id": "q1", "text": "Pick", "type": "single", "required": True,
           "options": ["a", "b"], "recommended": "z"}]
    from daemon.services.live_view_qa_render import render_interactive_page

    with pytest.raises(ValueError):
        render_interactive_page(view_id="v", title="t", questions=qs, write_token="tok")


# ---------- (b) token never in URL ----------


def test_token_never_in_url():
    from daemon.services.live_view_qa_render import render_interactive_page

    token = "supersecrettoken123"
    html = render_interactive_page(
        view_id="vid", title="T",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True, "options": None}],
        write_token=token,
    )
    # token appears only inside the inline script's TOKEN assignment
    assert html.count(token) == 1
    assert 'const TOKEN = "supersecrettoken123";' in html
    assert "<form" not in html.lower() or "<form" not in html
    # credentials: omit on every fetch
    assert html.count('credentials: "omit"') == html.count("fetch(")


# ---------- (c) behavioural page-script test (node) ----------


def test_page_script_behavioural(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available on this host")
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v1", title="T",
        questions=[
            {"id": "q_req", "text": "Required Q", "type": "text", "required": True, "options": None},
            {"id": "q_opt", "text": "Optional Q", "type": "single", "required": False,
             "options": ["a", "b"], "recommended": None},
        ],
        write_token="tok",
    )
    m = re.search(r'<script nonce="[^"]*">\s*(.*?)\s*</script>', html, re.S)
    assert m, "inline script not found"
    script_file = tmp_path / "script.js"
    script_file.write_text(m.group(1))
    harness = Path(__file__).parent / "_live_view_qa_page_harness.js"
    assert harness.exists()
    proc = subprocess.run(
        [node, str(harness), str(script_file)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise AssertionError(
            "node harness failed (rc=%d)\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (proc.returncode, proc.stdout, proc.stderr)
        )


# ---------- (a) real-lane end-to-end ----------


def test_real_lane_end_to_end(manager, app, job_service):
    tools = create_live_view_qa_tools(manager, current_instance_id="inst-ari-1", agent_id="ari")
    assert len(tools) >= 1
    tool = tools[0]
    questions = [
        {"text": "Required Q", "type": "text", "required": True, "options": None, "recommended": None},
        {"text": "Optional Q", "type": "single", "required": False, "options": ["a", "b"], "recommended": None},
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
        page_path = public_url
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
    if "script-src 'nonce-" in csp:
        # The interactive (Q&A) page carries its OWN per-page CSP: it is
        # nonce-gated, carries NO ``sandbox`` directive (the page must
        # keep its normal origin so its own /state fetch is same-origin)
        # and carries NO ``unsafe-inline`` (the nonce IS the
        # authorisation).
        assert "sandbox" not in csp
        assert "unsafe-inline" not in csp
        assert "default-src 'none'" in csp
        assert "style-src 'nonce-" in csp
        assert "connect-src 'self'" in csp
        assert "form-action 'none'" in csp
        assert "base-uri 'none'" in csp
        assert "frame-ancestors 'none'" in csp
        # the SERVED body's nonce attribute is the nonce the CSP names
        nonce_match = re.search(r"script-src 'nonce-([^']+)'", csp)
        assert nonce_match, f"no script-src nonce in {csp!r}"
        nonce = nonce_match.group(1)
        assert f'<script nonce="{nonce}">' in rpage.text
        assert f'<style nonce="{nonce}">' in rpage.text
        assert "__CSP_NONCE__" not in rpage.text
    else:
        # No per-page CSP lane on this tree: the ordinary root CSP
        # applies and the placeholder rides the served bytes verbatim.
        assert csp == "sandbox allow-scripts"
        assert "__CSP_NONCE__" in rpage.text
        nonce = None

    # 4. extract token from page body
    token_match = re.search(r'const TOKEN = "([^"]+)";', rpage.text)
    assert token_match, "token assignment not found"
    token = token_match.group(1)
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
        nonce2_match = re.search(r"script-src 'nonce-([^']+)'", csp2)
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

    # 8. POST /commit -> 409 required_unanswered carrying required id
    rcommit1 = client.post(base + "/commit", headers=headers)
    assert rcommit1.status_code == 409, rcommit1.text
    assert rcommit1.json()["error"] == "required_unanswered"
    assert req_q["id"] in rcommit1.json()["missing_question_ids"]

    # 9. answer required -> commit -> 200; commit.state committed; one creator job
    rans2 = client.post(
        base + "/answer", json={"question_id": req_q["id"], "value": "hello"}, headers=headers
    )
    assert rans2.status_code == 200, rans2.text
    rcommit2 = client.post(base + "/commit", headers=headers)
    assert rcommit2.status_code == 200, rcommit2.text
    st3 = client.get(base + "/state", headers=headers)
    assert st3.json()["commit"]["state"] == "committed"
    assert len(job_service.calls) == 1
    assert job_service.calls[0].get("agent_id") == "ari"
