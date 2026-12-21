"""Unit tests for ``daemon.services.live_view_qa_render`` — the page
template, the detail document and the excerpt flattener.

The renderer owns the SERVED bytes of the interactive page: the typed
controls (radio / checkbox / textarea), the per-question detail
control, the ONE notify action and the detail document's CSP. These
tests pin the rendered OUTPUT (the markup the browser receives), not
the renderer's internals.
"""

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
    # ONE primary action (contract D): the commit primary is GONE.
    assert html.count("#commit-btn") == 0
    assert "Commit answers" not in html
    assert html.count('id="commit-btn"') == 0
    # ... and #notify-btn is the single primary.
    assert html.count('id="notify-btn"') == 1
    assert "Notify the creator" in html
    # custom answer control on the CHOICE types only (contract B):
    # single and multi fieldsets carry "Other / custom answer";
    # the text question does NOT (its textarea IS the answer).
    assert html.count(">Other / custom answer</button>") == 2
    assert 'data-custom-toggle="q1"' in html
    assert 'data-custom-toggle="q2"' in html
    assert 'data-custom-toggle="q3"' not in html
    # no visible textarea inside a custom container (hidden attribute)
    assert (
        '<textarea class="custom-input text-input" name="custom_q1" '
        'data-custom-input="q1" rows="2" hidden'
    ) in html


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

    PAIRED (test-plan §1): the same three pins hold on a DETAIL-BEARING
    page — detail is server-rendered DOM only (no new nonce-bearing
    element), so a zero-detail page cannot detect the nonce-count
    drift AND a nonce drift cannot mask a detail-markup regression.
    """
    from daemon.services.live_view_qa_render import (
        CSP_NONCE_PLACEHOLDER,
        render_interactive_page,
    )

    assert CSP_NONCE_PLACEHOLDER == "__CSP_NONCE__"
    no_detail = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None}],
        write_token="tok",
    )
    assert no_detail.count(CSP_NONCE_PLACEHOLDER) == 2
    assert '<style nonce="__CSP_NONCE__">' in no_detail
    assert '<script nonce="__CSP_NONCE__">' in no_detail
    # NO other element carries a nonce attribute
    assert no_detail.count("nonce=") == 2
    assert no_detail.count("<script") == 1
    assert no_detail.count("<style") == 1

    # The DETAIL-BEARING variant of the SAME pins.
    with_detail = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None, "detail": "# rich\n\ndetail body"}],
        write_token="tok",
    )
    assert with_detail.count(CSP_NONCE_PLACEHOLDER) == 2
    assert with_detail.count("nonce=") == 2
    assert with_detail.count("<script") == 1
    assert with_detail.count("<style") == 1
    # the detail markup IS present on the detail-bearing page
    assert 'class="detail"' in with_detail
    assert 'data-detail="true"' in with_detail
    assert 'data-detail-visibility="collapsed"' in with_detail
    assert '<span class="detail-excerpt">' in with_detail
    assert "More detail" in with_detail
    assert "rich" in with_detail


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


def test_template_bake_escapes_angle_bracket_in_the_token():
    """F-4: the LEGACY TEMPLATE baker escapes ``<`` like the shell baker.

    ``json.dumps`` leaves ``</script>`` intact inside a JSON string
    literal, so a value carrying it would close the inline bootstrap's
    ``<script>`` element in the BAKED bytes. The template lane stays
    live through the soak (until Phase 9), so it must carry the SAME
    ``\\u003c`` hard-escape the shell lane carries (S7) — a valid JSON
    escape the JS runtime decodes back to ``<``.
    """
    from daemon.services.live_view_qa_render import render_interactive_page

    hostile = "</script><script>alert(1)</script>"
    html = render_interactive_page(
        view_id="v" * 32, title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None}],
        write_token=hostile,
    )
    assert hostile not in html
    assert "\\u003c" in html
    # The baked literal carries the escape (the token's ONLY home is the
    # inline script's TOKEN assignment).
    assert (
        'const TOKEN = "\\u003c/script>\\u003cscript>alert(1)\\u003c/script>";'
        in html
    )


def test_template_bake_leaves_legitimate_values_byte_identical():
    """F-4: the escape fires only on a value that carries a ``<``.

    An id or a token never does, so the published bytes of a
    legitimate page are UNCHANGED by the escape (the baked literal IS
    the bare ``json.dumps`` form).
    """
    from daemon.services.live_view_qa_render import render_interactive_page

    view_id = "a" * 32
    token = "t" * 40
    html = render_interactive_page(
        view_id=view_id, title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None}],
        write_token=token,
    )
    assert json.dumps(token) in html
    assert json.dumps(view_id) in html
    assert f'const TOKEN = "{token}";' in html
    assert f'const VIEW_ID = "{view_id}";' in html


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


# ---------- (P4) detail control + custom answer + one primary action ----------


_NO_DETAIL_QUESTIONS = [
    {"id": "q1", "text": "Pick one", "type": "single", "required": True,
     "options": ["a", "b"], "recommended": None},
]
_GOLDEN_FIELDSET_FRAGMENT = (
    '<fieldset class="question" data-question-id="q1" '
    'data-required="true" data-answer-type="single">\n'
    '  <legend class="question-text">Pick one</legend>\n'
    '  <div class="options"><label class="option">'
    '<input type="radio" name="q_q1" value="a"> a</label>\n'
    '<label class="option"><input type="radio" name="q_q1" value="b"> b</label></div>\n'
    '  <div class="custom-answer"><button type="button" class="custom-toggle" '
    'data-custom-toggle="q1">Other / custom answer</button>'
    '<textarea class="custom-input text-input" name="custom_q1" '
    'data-custom-input="q1" rows="2" hidden '
    'aria-label="Custom answer" placeholder="Your own answer"></textarea></div>\n'
    '  <div class="save-state" data-save-state="unsaved">Not saved</div>\n'
    '</fieldset>\n'
)


def _fieldset_of(html: str, qid: str) -> str:
    import re as _re

    matches = _re.findall(r"<fieldset.*?</fieldset>\n", html, _re.S)
    for fs in matches:
        if f'data-question-id="{qid}"' in fs:
            return fs
    raise AssertionError(f"fieldset for {qid} not found")


def test_absent_detail_fieldset_byte_identical():
    """None / "" / "   " → byte-identical fieldsets (security §2.4).

    The identity basis is stated precisely: identity is across the
    THREE absent-detail inputs, for the DETAIL FIELD ONLY — the
    fieldset bytes are never compared against a pre-change golden.
    """
    from daemon.services.live_view_qa_render import render_interactive_page

    fieldsets = []
    for detail in (None, "", "   "):
        q = dict(_NO_DETAIL_QUESTIONS[0])
        if detail is not None:
            q["detail"] = detail
        html = render_interactive_page(
            view_id="v", title="t", questions=[q], write_token="tok"
        )
        fieldsets.append(_fieldset_of(html, "q1"))
    assert fieldsets[0] == fieldsets[1] == fieldsets[2]


def test_absent_detail_no_markers():
    """Zero detail markers on an absent-detail fieldset (§2.4)."""
    from daemon.services.live_view_qa_render import render_interactive_page

    q = dict(_NO_DETAIL_QUESTIONS[0])
    html = render_interactive_page(
        view_id="v", title="t", questions=[q], write_token="tok"
    )
    fieldset = _fieldset_of(html, "q1")
    for marker in (
        'class="detail"',
        "data-detail",
        "More detail",
        "<details",
        "detail-excerpt",
    ):
        assert marker not in fieldset, marker


def test_absent_detail_nonce_and_tag_counts():
    """The whole no-detail page keeps the pinned nonce/tag counts."""
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t", questions=_NO_DETAIL_QUESTIONS, write_token="tok"
    )
    assert html.count("nonce=") == 2
    assert html.count("<script") == 1
    assert html.count("<style") == 1


def test_absent_detail_golden_fragment():
    """Golden fragment: the POST-change fieldset bytes (custom control present).

    Pinned verbatim from the POST-change renderer — the pin's role is
    to catch accidental drift in the no-detail fieldset shape (the
    custom answer control IS emitted on choice questions even without
    a detail; identity is across the three absent-detail inputs, never
    against a pre-change golden).
    """
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t", questions=_NO_DETAIL_QUESTIONS, write_token="tok"
    )
    assert _GOLDEN_FIELDSET_FRAGMENT in html


def test_detail_container_present_iff_detail():
    """`class="detail"` appears exactly once iff the question has a detail."""
    from daemon.services.live_view_qa_render import render_interactive_page

    with_detail = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None, "detail": "hello detail"}],
        write_token="tok",
    )
    without_detail = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None}],
        write_token="tok",
    )
    assert with_detail.count('class="detail"') == 1
    assert without_detail.count('class="detail"') == 0


def test_detail_control_present_when_excerpt_empty():
    """The control is gated on RAW-detail presence, never excerpt non-emptiness.

    A detail whose content flattens to NOTHING (a script-only detail)
    still renders the detail control region — with the link and
    WITHOUT an excerpt text node.
    """
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None, "detail": "<script>alert(1)</script>"}],
        write_token="tok",
    )
    assert 'class="detail"' in html
    assert "More detail" in html
    assert 'data-detail="true"' in html
    # no excerpt text node — the flattener produced nothing
    assert "<span class=\"detail-excerpt\">" not in html


def test_detail_visibility_default_collapsed():
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None, "detail": "hi"}],
        write_token="tok",
    )
    assert 'data-detail-visibility="collapsed"' in html


def test_detail_visibility_expanded_link_without_excerpt():
    """`expanded` ⇒ inline iframe, NO excerpt line, NO detail-link button."""
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None, "detail": "visible excerpt words",
                    "detail_visibility": "expanded"}],
        write_token="tok",
    )
    fs = _fieldset_of(html, "q1")
    assert 'data-detail-visibility="expanded"' in fs
    # scoped to the fieldset: the page <style> block legitimately carries
    # the label text inside its CSS comment
    assert "More detail" not in fs
    assert 'class="detail-link"' not in fs
    assert 'class="detail-inline"' in fs
    assert "?embed=inline" in fs
    assert "visible excerpt words" not in fs
    assert "<span class=\"detail-excerpt\">" not in fs


def test_more_detail_label_present_iff_detail():
    from daemon.services.live_view_qa_render import render_interactive_page

    with_detail = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None, "detail": "hi"}],
        write_token="tok",
    )
    without_detail = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None}],
        write_token="tok",
    )
    assert with_detail.count(">More detail</button>") == 1
    assert ">More detail</button>" not in without_detail


def test_more_detail_link_shape_and_url():
    """The link targets the anonymous detail route, `rel="noopener"`."""
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="0123abcd" * 4, title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None, "detail": "hi"}],
        write_token="tok",
    )
    assert (
        '<button type="button" class="detail-link" '
        'data-detail-open="1" aria-haspopup="dialog">More detail</button>'
    ) in html


def test_excerpt_text_node_present():
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None, "detail": "the excerpt words"}],
        write_token="tok",
    )
    assert '<span class="detail-excerpt">the excerpt words</span>' in html


def test_excerpt_is_escaped():
    """The excerpt is `html.escape`d by the renderer (caller escapes)."""
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None, "detail": '<b>bold & "quoted"</b> tail'}],
        write_token="tok",
    )
    # the excerpt is FLATTENED (tags stripped) then escaped: no tag
    # opener reaches the page, and the text is entity-escaped
    assert '<span class="detail-excerpt">bold &amp; &quot;quoted&quot; tail</span>' in html
    assert "&lt;b&gt;" not in html


def test_custom_button_markup_on_choice_types():
    """`Other / custom answer` on single+multi; NOT on text questions."""
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t",
        questions=[
            {"id": "qs", "text": "S", "type": "single", "required": True,
             "options": ["a", "b"], "recommended": None},
            {"id": "qm", "text": "M", "type": "multi", "required": False,
             "options": ["x", "y"], "recommended": None},
            {"id": "qt", "text": "T", "type": "text", "required": True,
             "options": None, "recommended": None},
        ],
        write_token="tok",
    )
    assert html.count(">Other / custom answer</button>") == 2
    fs_single = _fieldset_of(html, "qs")
    fs_multi = _fieldset_of(html, "qm")
    fs_text = _fieldset_of(html, "qt")
    assert "Other / custom answer" in fs_single
    assert "Other / custom answer" in fs_multi
    assert "Other / custom answer" not in fs_text
    assert "custom-answer" not in fs_text


def test_custom_textbox_not_visible():
    """No VISIBLE textarea inside a custom container in the initial HTML."""
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "qs", "text": "S", "type": "single", "required": True,
                    "options": ["a", "b"], "recommended": None}],
        write_token="tok",
    )
    fs = _fieldset_of(html, "qs")
    assert "<textarea" in fs  # the custom textbox exists in the DOM...
    assert " hidden " in fs or fs.count(" hidden") >= 1  # ...but hidden
    # ...and it is the custom one: the only unhidden textarea on the
    # page would be a text question's answer lane, and there is none.
    for chunk in fs.split("<textarea")[1:]:
        assert "hidden" in chunk.split(">")[0], chunk[:80]


def test_notify_button_only_primary():
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None}],
        write_token="tok",
    )
    assert html.count('id="commit-btn"') == 0
    assert html.count("Commit answers") == 0
    assert html.count('id="notify-btn"') == 1
    assert "Notify the creator" in html
    # the page script posts /notify and never /commit
    assert 'fetch(BASE + "/notify"' in html
    assert 'fetch(BASE + "/commit"' not in html


def test_disabled_reason_element_present():
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None}],
        write_token="tok",
    )
    assert 'id="notify-reason"' in html
    assert "data-disabled-reason" in html
    # the §8.7 disable rule lives in the page script, string-compare only
    assert "no changes since last notify" in html
    assert "unsaved changes" in html


def test_feedback_elements_present():
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None}],
        write_token="tok",
    )
    # save + notify feedback carry role="status"-shaped hooks
    assert 'class="save-state"' in html  # per-question save state
    assert 'id="notify-state"' in html
    assert 'role="status"' in html
    # timestamped feedback strings in the script
    assert '"Saving\\u2026"' in html
    assert "Save failed " in html
    assert '"Saved " + nowStamp()' in html


def test_fe_never_computes_a_hash():
    """Contract E: the FE never computes a hash — only server values."""
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t",
        questions=[{"id": "q1", "text": "Q", "type": "text", "required": True,
                    "options": None}],
        write_token="tok",
    )
    script = html.split("<script")[1]
    assert "sha" not in script.lower()
    assert "digest" not in script.lower()
    assert "btoa" not in script
    assert "answer_set_hash" in script  # it READS the server's hashes


def test_detail_question_gets_view_ordinal_url():
    """Ordinal is 1-based and matches the question's position."""
    from daemon.services.live_view_qa_render import render_interactive_page

    html = render_interactive_page(
        view_id="v", title="t",
        questions=[
            {"id": "q1", "text": "One", "type": "text", "required": True,
             "options": None, "detail": "d1"},
            {"id": "q2", "text": "Two", "type": "text", "required": False,
             "options": None, "detail": "d2"},
        ],
        write_token="tok",
    )
    assert 'data-detail-open="1"' in _fieldset_of(html, "q1")
    assert 'data-detail-open="2"' in _fieldset_of(html, "q2")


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
        "</head>\n"
        "<body>\n"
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

    # Template-byte coverage is preserved via the renderer module directly
    # (the 'template' renderer is retired for NEW publishes, so it can no
    # longer be exercised through the tool lane).
    from daemon.services.live_view_qa_render import render_interactive_page

    _tpl = render_interactive_page(
        view_id=view_id, title="T", questions=questions, write_token=token
    )
    assert re.search(r'const TOKEN = "([^"]+)";', _tpl), "template token assignment missing"
    assert 'class="detail"' in _tpl
    assert 'data-detail-open="2"' in _tpl
    assert _tpl.count("nonce=") == 2
    assert _tpl.count("__CSP_NONCE__") == 2


# ---------- (P4-v2) overlay / inline embed contract ----------


def _qa_page(*, detail, visibility=None):
    from daemon.services.live_view_qa_render import render_interactive_page

    q = {"id": "q1", "text": "Q", "type": "text", "required": True,
         "options": None, "detail": detail}
    if visibility is not None:
        q["detail_visibility"] = visibility
    return render_interactive_page(
        view_id="v", title="t", questions=[q], write_token="tok"
    )


def test_collapsed_block_has_button_no_link_no_iframe():
    """collapsed: button.detail-link[data-detail-open], NO target=/href=, no iframe."""
    html = _qa_page(detail="hi")
    fs = _fieldset_of(html, "q1")
    assert '<button type="button" class="detail-link" ' \
        'data-detail-open="1" aria-haspopup="dialog">More detail</button>' in fs
    assert "target=" not in fs
    assert "href=" not in fs
    assert "<iframe" not in fs


def test_expanded_block_is_inline_iframe_no_button():
    """expanded: iframe.detail-inline with ?embed=inline, NO button/link."""
    html = _qa_page(detail="hi", visibility="expanded")
    fs = _fieldset_of(html, "q1")
    assert '<iframe class="detail-inline" data-detail-inline="1" ' \
        'src="/views/public/interactive/v/detail/1?embed=inline" ' \
        'title="Question detail" loading="lazy"></iframe>' in fs
    assert "More detail" not in fs
    assert 'class="detail-link"' not in fs
    assert "sandbox" not in fs


def test_absent_detail_detail_block_is_empty_bytes():
    """None / "" / "   " detail -> the detail block contributes ZERO bytes."""
    from daemon.services.live_view_qa_render import _detail_block

    for detail in (None, "", "   "):
        assert _detail_block({"detail": detail}, 0, "v") == ""


def test_page_script_never_contains_window_open():
    """The page <script> body never contains ``window.open``."""
    import re as _re

    html = _qa_page(detail="hi")
    m = _re.search(r'<script nonce="[^"]*">\s*(.*?)\s*</script>', html, _re.S)
    assert m, "inline script not found"
    assert "window.open" not in m.group(1)


def test_detail_bearing_page_nonce_counts():
    """nonce= count == 2 and __CSP_NONCE__ count == 2 on a detail-bearing page."""
    html = _qa_page(detail="hi")
    assert html.count("nonce=") == 2
    assert html.count("__CSP_NONCE__") == 2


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
