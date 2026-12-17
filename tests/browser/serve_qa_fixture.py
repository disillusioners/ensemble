#!/usr/bin/env python3
"""Fixture server for the interactive Q&A browser harness.

It serves ONE published interactive Q&A page through the REAL daemon
routers and the REAL services, so the browser harness
(``qa_write_path_harness.mjs``) drives the real write path in a real
browser — no doubles, no stubs, no monkeypatched modules.

WHAT IS REAL HERE
-----------------
* ``daemon.routers.live_view_interactive.build_router()`` — the write
  lane (``/views/public/interactive/{view_id}/{state,answer,commit,notify}``).
* ``daemon.routers.live_views.build_router()`` — the read lane
  (``/views/public/{root}/{rel}``), the passcode interstitial and the
  verify (POST) lane.
* ``daemon.services.live_view_interactive_service.LiveViewInteractiveService``
  — the view / question / answer / commit domain, on a FILE-BACKED
  SQLite engine.
* ``daemon.services.live_views.LiveViewsService`` — the root registry,
  with the ``reports`` root pointed at a TEMP directory.
* ``daemon.services.view_passcode_service.ViewPasscodeService`` — the
  passcode rows, the grant cookie and the audit rows, on the same
  file-backed SQLite engine.
* ``daemon.services.live_view_qa_render.render_interactive_page`` —
  the page renderer (the exact bytes the ``view_qa_publish`` tool ships).
* ``daemon.standalone_public_lifespan.BoardServiceShim`` — the REAL
  sidecar manager shim, over doubled collaborators only (see
  ``build_fixture_manager``; a stand-in manager once masked a real
  ``/notify`` 503 — never again).

ROUTER ORDER IS LOAD-BEARING
-----------------------------
The interactive router is included FIRST: Starlette is
first-match-wins and the live-views router declares the parametrized
catch-all ``/views/public/{root_name}/{rel_path:path}`` — included
second it would steal ``/views/public/interactive/...`` and the write
lane would be dead (the same rule the daemon's own lifespan follows).

CORS POSTURE
------------
The app carries the LIVE app-wide CORS posture
(``allow_origins=["https://www.ensem.dev"]``, ``allow_credentials=True``)
so the harness proves the AFTER shape WITH the restrictive posture
present — a permissive fixture would hide the very defect this lane
exists to catch.

``--cors-allow-origin`` (repeatable) overrides that allow-list. It is
a DIAGNOSTIC escape hatch only — it lets a developer see what a
passing run looks like (``--cors-allow-origin null``, the opaque
origin a sandboxed page carries). The proof runs with the default.

CSP POSTURE (OPT-IN OVERRIDE)
-----------------------------
By default the fixture serves WHATEVER THE REAL ROUTER SERVES — no
override. The only deliberate deviation is ``--omit-connect-self``
(the csp-block negative control), which rewrites ``connect-src 'self'``
to ``connect-src 'none'`` in the page's CSP. When the knob is off the
real router's CSP passes through untouched (on this pre-fix tree that
is ``sandbox allow-scripts``; on the merged tree, where iqa-csp has
landed, it is the nonce-gated CSP with ``connect-src 'self'``).

USAGE
-----
    python tests/browser/serve_qa_fixture.py --port 9899

It prints the values the harness consumes::

    QA_URL=http://127.0.0.1:9899/views/public/reports/qa-fixture.html
    QA_PASSCODE=<6 chars>

Nothing here touches the live daemon, the live database or the live
encryption key: the cipher is built on a FRESHLY generated Fernet key
and the database is a temp-file SQLite.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

# ── import the daemon tree THIS file lives in ──────────────────────
#
# The repo's venv carries an EDITABLE install that points at some
# OTHER worktree, so a plain ``import daemon`` would silently serve
# a different tree's code. The worktree root goes FIRST on sys.path
# and the resolved module paths are asserted below — a fixture that
# serves the wrong tree is worse than no fixture.
_TREE_ROOT = Path(__file__).resolve().parents[2]
if str(_TREE_ROOT) not in sys.path:
    sys.path.insert(0, str(_TREE_ROOT))


#: The root the fixture page is published under — the daemon-injected
#: ``reports`` root (the only root the raw lane's sandbox CSP applies
#: to, which is exactly the surface under test).
ROOT_NAME = "reports"

#: The page's path inside the root.
REL_PATH = "qa-fixture.html"

#: The seeded questions — ONE required ``single`` (with a recommended
#: option) and ONE optional ``text``. The required one drives the
#: harness's save-state + notify-button observations.
REQUIRED_QUESTION: dict = {
    "type": "single",
    "text": "Which layout should we ship?",
    "required": True,
    "options": ["Option A", "Option B"],
    "recommended": "Option A",
}
OPTIONAL_QUESTION: dict = {
    "type": "text",
    "text": "Anything else we should know?",
    "required": False,
    "options": None,
    "recommended": None,
}


# ── detail-bearing seeded questions (test-plan §5 + P6 branches) ───
#
# Every question carries a UNIQUE text marker so the browser harness
# can locate its ``.detail-link`` by the question's own text (the
# renderer emits no per-question kind attribute; discovery-by-text is
# the only DOM-stable route).
#
# The ``detail`` values are the RAW markdown the publish tool would
# store; the fixture calls ``materialize_question_embeds`` after
# ``define_questions`` (the publish tool's P5 step) so the iframe
# details land in the SAME state the real publish lane leaves them.

#: The publisher's project shortname — embed materialization is
#: PROJECT-SCOPED (Emperor Q3): the source path's project segment must
#: be one of the publisher's shortnames.
PROJECT_SHORTNAME = "agents-ensemble"
OTHER_PROJECT_SHORTNAME = "other-project"

#: The ``designer-artifact`` root the fixture registers (filesystem).
DA_ROOT_NAME = "designer-artifact"

#: The mockup feature dir inside the project (the allow-list gate).
DA_FEATURE = "qa-detail-fixture"


def da_url(shortname: str, filename: str) -> str:
    """The DIRECT-lane iframe source locator for a fixture mockup."""
    return (
        f"/views/{DA_ROOT_NAME}/{shortname}/{DA_FEATURE}"
        f"/design/mockups/{filename}"
    )


DETAIL_MARKDOWN_QUESTION: dict = {
    "type": "single",
    "text": "detail:markdown — Which title renders in the detail?",
    "required": True,
    "options": ["Title A", "Title B"],
    "recommended": "Title A",
    "detail": "# Title\n\nbody",
}
DETAIL_MERMAID_QUESTION: dict = {
    "type": "text",
    "text": "detail:mermaid — Describe the diagram",
    "required": False,
    "options": None,
    "recommended": None,
    "detail": "```mermaid\ngraph TD\nA-->B\n```",
}
DETAIL_IMAGE_QUESTION: dict = {
    "type": "text",
    "text": "detail:image — Describe the picture",
    "required": False,
    "options": None,
    "recommended": None,
    # The detail CSP is img-src 'self' data: and the sanitizer hook
    # drops every non-data image (§4.5). The test-plan's shorthand
    # ``![cap](img.png)`` is therefore expressed as the SAME alt text
    # over a 1×1 data: PNG so the expanded view really renders an
    # <img alt="cap"> (the excerpt flattener keys on alt, not src).
    "detail": (
        "![cap](data:image/png;base64,"
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg"
        "YGBgAAAABQABh6FO1AAAAABJRU5ErkJggg==)"
    ),
}
DETAIL_IFRAME_QUESTION: dict = {
    "type": "text",
    "text": "detail:iframe — Review the mockup",
    "required": False,
    "options": None,
    "recommended": None,
    "detail": (
        '<iframe src="' + da_url(PROJECT_SHORTNAME, "mockup-self-contained.html")
        + '" title="Mockup"></iframe>'
    ),
}
DETAIL_IFRAME_GATED_QUESTION: dict = {
    "type": "text",
    "text": "detail:iframe-gated — Review the gated mockup",
    "required": False,
    "options": None,
    "recommended": None,
    "detail": (
        '<iframe src="' + da_url(PROJECT_SHORTNAME, "mockup-gated.html")
        + '" title="Gated mockup"></iframe>'
    ),
}
DETAIL_IFRAME_EXTERNAL_QUESTION: dict = {
    "type": "text",
    "text": "detail:iframe-external — Review the external mockup",
    "required": False,
    "options": None,
    "recommended": None,
    "detail": '<iframe src="https://allow.example/x.html"></iframe>',
}
DETAIL_IFRAME_FOREIGN_QUESTION: dict = {
    "type": "text",
    "text": "detail:iframe-foreign — Review the other-project mockup",
    "required": False,
    "options": None,
    "recommended": None,
    "detail": (
        '<iframe src="' + da_url(OTHER_PROJECT_SHORTNAME, "mockup-foreign.html")
        + '" title="Foreign mockup"></iframe>'
    ),
}
DETAIL_IFRAME_OVERSIZE_QUESTION: dict = {
    "type": "text",
    "text": "detail:iframe-oversize — Review the oversized mockup",
    "required": False,
    "options": None,
    "recommended": None,
    "detail": (
        '<iframe src="' + da_url(PROJECT_SHORTNAME, "mockup-oversize.html")
        + '" title="Oversize mockup"></iframe>'
    ),
}
DETAIL_IFRAME_NONSELF_QUESTION: dict = {
    "type": "text",
    "text": "detail:iframe-nonself — Review the non-self-contained mockup",
    "required": False,
    "options": None,
    "recommended": None,
    "detail": (
        '<iframe src="' + da_url(PROJECT_SHORTNAME, "mockup-nonself.html")
        + '" title="Non-self-contained mockup"></iframe>'
    ),
}
DETAIL_SCRIPT_QUESTION: dict = {
    "type": "text",
    "text": "detail:script — Describe the script detail",
    "required": False,
    "options": None,
    "recommended": None,
    "detail": "<script>alert(1)</script>",
}
DETAIL_JSURL_QUESTION: dict = {
    "type": "text",
    "text": "detail:jsurl — Describe the js-url detail",
    "required": False,
    "options": None,
    "recommended": None,
    "detail": '<a href="javascript:alert(1)">x</a>',
}
DETAIL_INLINE_HANDLER_QUESTION: dict = {
    "type": "text",
    "text": "detail:inline-handler — Describe the handler detail",
    "required": False,
    "options": None,
    "recommended": None,
    # Emperor Q1 payloads: an inline handler on an img AND on a button.
    # The img's bare ``x`` src is refused as a subresource either way —
    # the point is the HANDLER attribute, not the image.
    "detail": (
        '<img src=x onerror="window.__xss=1">\n\n'
        '<button onclick="window.__xss=1">x</button>'
    ),
}
DETAIL_EXPANDED_QUESTION: dict = {
    "type": "text",
    "text": "detail:expanded — Expanded detail question",
    "required": False,
    "options": None,
    "recommended": None,
    "detail": "# Title\n\nbody",
    "detail_visibility": "expanded",
}
DETAIL_ABSENT_QUESTION: dict = {
    "type": "text",
    "text": "detail:absent — No detail here",
    "required": False,
    "options": None,
    "recommended": None,
}
CUSTOM_ANSWER_QUESTION: dict = {
    "type": "single",
    "text": "detail:custom — Which option (custom allowed)?",
    "required": True,
    "options": ["a", "b"],
    "recommended": "a",
    # allow_custom defaults to on; the renderer ALWAYS emits the custom
    # control on choice questions (contract B1) — no key needed here,
    # and the service refuses ``allow_custom=False`` anyway.
}
EXCLUSIVITY_SINGLE_QUESTION: dict = {
    "type": "single",
    "text": "detail:excl-single — Pick one (single exclusivity)",
    "required": False,
    "options": ["a", "b"],
    "recommended": None,
}
EXCLUSIVITY_MULTI_QUESTION: dict = {
    "type": "multi",
    "text": "detail:excl-multi — Pick any (multi exclusivity)",
    "required": False,
    "options": ["a", "b"],
    "recommended": None,
}

#: The seeded question list IN ORDER — ordinals are 1-based over this
#: list (the detail route + embed route both carry the ordinal).
DETAIL_QUESTIONS: list[dict] = [
    DETAIL_MARKDOWN_QUESTION,
    DETAIL_MERMAID_QUESTION,
    DETAIL_IMAGE_QUESTION,
    DETAIL_IFRAME_QUESTION,
    DETAIL_IFRAME_GATED_QUESTION,
    DETAIL_IFRAME_EXTERNAL_QUESTION,
    DETAIL_IFRAME_FOREIGN_QUESTION,
    DETAIL_IFRAME_OVERSIZE_QUESTION,
    DETAIL_IFRAME_NONSELF_QUESTION,
    DETAIL_SCRIPT_QUESTION,
    DETAIL_JSURL_QUESTION,
    DETAIL_INLINE_HANDLER_QUESTION,
    DETAIL_EXPANDED_QUESTION,
    DETAIL_ABSENT_QUESTION,
    CUSTOM_ANSWER_QUESTION,
    EXCLUSIVITY_SINGLE_QUESTION,
    EXCLUSIVITY_MULTI_QUESTION,
]

#: Every question (base + detail) in seed order.
ALL_QUESTIONS: list[dict] = [
    REQUIRED_QUESTION,
    OPTIONAL_QUESTION,
] + DETAIL_QUESTIONS


def _mockup_self_contained() -> str:
    """A STRUCTURALLY SELF-CONTAINED mockup (materializable).

    No ``<base>``, no meta refresh, no ``javascript:`` anywhere, and
    EVERY ``src``/``srcset``/``url()`` subresource is ``data:`` or a
    fragment (§4.1 rule 6 — the transform gate, not a sanitizer).
    Inline script + inline style are the point of an embed.
    """
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
        '<meta charset="utf-8">\n'
        "<title>Self-contained mockup</title>\n"
        "<style>body { background: #f6f8fa; color: #222; }</style>\n"
        "</head>\n<body>\n"
        '<h1 id="mockup-title">Mockup: self-contained</h1>\n'
        '<p id="mockup-body">This mockup renders inside the embed lane.</p>\n'
        '<img alt="dot" src="data:image/png;base64,'
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg"
        'YGBgAAAABQABh6FO1AAAAABJRU5ErkJggg==">\n'
        "<script>window.__MOCKUP_RAN = true;</script>\n"
        "</body>\n</html>\n"
    )


def _mockup_foreign() -> str:
    """The OTHER project's mockup — same shape, different shortname."""
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
        '<meta charset="utf-8">\n<title>Foreign mockup</title>\n'
        "</head>\n<body>\n<h1>Mockup: other project</h1>\n</body>\n</html>\n"
    )


def _mockup_gated() -> str:
    """A mockup whose target is PASSCODE-GATED (⇒ link card)."""
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
        '<meta charset="utf-8">\n<title>Gated mockup</title>\n'
        "</head>\n<body>\n<h1>Mockup: passcode-gated</h1>\n</body>\n</html>\n"
    )


def _mockup_oversize() -> bytes:
    """A mockup OVER the 256 KiB embed cap (⇒ link card)."""
    filler = "x" * 1024
    chunk = "<p>" + filler + "</p>\n"
    body = chunk * 300  # ≈ 300 KiB of payload
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
        '<meta charset="utf-8">\n<title>Oversize mockup</title>\n'
        "</head>\n<body>\n" + body + "</body>\n</html>\n"
    ).encode("utf-8")


def _mockup_nonself() -> str:
    """A mockup that is NOT self-contained (⇒ link card).

    Carries a ``<base>`` tag, a meta refresh, AND an external
    subresource — any ONE of them is a structural violation.
    """
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<base href="https://cdn.example/">\n'
        '<meta http-equiv="refresh" content="5">\n'
        "<title>Non-self-contained mockup</title>\n"
        "</head>\n<body>\n"
        "<h1>Mockup: non-self-contained</h1>\n"
        '<img src="assets/logo.png" alt="logo">\n'
        "</body>\n</html>\n"
    )


def _stage_mockups(da_dir: Path) -> dict[str, str]:
    """Write the owned mockup fixtures into the designer-artifact root.

    Returns ``{filename: rel_path}`` — the SAME rel each detail
    question's iframe locator names.
    """
    rels: dict[str, str] = {}
    specs = [
        ("mockup-self-contained.html", _mockup_self_contained().encode("utf-8")),
        ("mockup-gated.html", _mockup_gated().encode("utf-8")),
        ("mockup-foreign.html", _mockup_foreign().encode("utf-8")),
        ("mockup-oversize.html", _mockup_oversize()),
        ("mockup-nonself.html", _mockup_nonself().encode("utf-8")),
    ]
    for filename, payload in specs:
        shortname = (
            OTHER_PROJECT_SHORTNAME
            if filename == "mockup-foreign.html"
            else PROJECT_SHORTNAME
        )
        mockup_dir = da_dir / shortname / DA_FEATURE / "design" / "mockups"
        mockup_dir.mkdir(parents=True, exist_ok=True)
        target = mockup_dir / filename
        target.write_bytes(payload)
        rels[filename] = f"{shortname}/{DA_FEATURE}/design/mockups/{filename}"
    return rels


def _assert_tree() -> dict:
    """Fail loudly unless the imported daemon modules come from THIS tree.

    Returns the resolved module paths (for the fixture's banner).
    """
    import daemon
    from daemon.routers import live_view_interactive, live_views

    resolved = {
        "daemon": getattr(daemon, "__file__", "?"),
        "routers.live_views": getattr(live_views, "__file__", "?"),
        "routers.live_view_interactive": getattr(
            live_view_interactive, "__file__", "?"
        ),
    }
    wrong = [
        name
        for name, path in resolved.items()
        if not str(path).startswith(str(_TREE_ROOT))
    ]
    if wrong:
        raise SystemExit(
            "serve_qa_fixture: refusing to serve code from another tree — "
            f"resolved outside {_TREE_ROOT}: {wrong} ({resolved}). "
            "Run this script with PYTHONPATH pointing at the worktree."
        )
    return resolved


def _stage_page(target: Path, payload: bytes) -> Path:
    """Write ``payload`` to a temp file NEXT TO ``target`` (same fs).

    Same discipline as the publish tool: the temp file lives in the
    target's own directory so the promotion is an atomic rename on the
    same filesystem, and a failed promotion never leaves a half page
    behind.
    """
    tmp = target.with_name(f".{target.name}.tmp-{secrets.token_hex(4)}")
    with open(tmp, "wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    return tmp


#: The creator instance id the fixture's view is published under.
FIXTURE_CREATOR_INSTANCE_ID = "qa-fixture"


def build_fixture_manager():
    """The fixture's ``app.state.manager``: the REAL shim over two doubles.

    D1 LESSON (final test gate): the previous ``_FixtureManager`` stood
    in for the whole manager and SUPPLIED ``enqueue_message_job`` while
    the real sidecar shim lacked it — so the browser harness's notify
    legs passed against a manager the sidecar never had, and the real
    boot 503'd. The fixture now wires the REAL
    ``daemon.standalone_public_lifespan.BoardServiceShim`` (the exact
    class the public lifespan installs) and doubles only its
    COLLABORATORS:

    * ``_FixtureInstanceRepository`` — resolves the seeded creator
      instance to ``agent_id="qa-fixture"`` (the registry does not know
      it; the double exists so the shim's REAL lookup path runs);
    * ``_FixtureQueueService`` — mirrors ``JobQueueService.enqueue``'s
      keyword signature, records every call, and returns a
      JobItem-shaped object.

    The shim's dispatch code (signature acceptance, the metadata fold,
    the missing-instance ``ValueError``, the result shape) is therefore
    exercised by the fixture, not mocked past it. A parity unit test
    pins that this returns a REAL ``BoardServiceShim`` whose public
    attribute set equals ``BOARD_SERVICE_SHIM_ATTRIBUTE_SET``.
    """
    from types import SimpleNamespace

    from daemon.standalone_public_lifespan import BoardServiceShim

    class _FixtureQueueService:
        """A faithful double of the enqueue-only ``JobQueueService``."""

        def __init__(self) -> None:
            self.message_calls: list[dict] = []

        async def enqueue(self, **kwargs):
            self.message_calls.append(dict(kwargs))
            return SimpleNamespace(
                job_id=f"job-{len(self.message_calls)}",
                message_id=None,
                admission_state="queued",
            )

    class _FixtureInstanceRepository:
        """Resolves the fixture's creator instance id (and nothing else)."""

        def get(self, instance_id):
            if instance_id != FIXTURE_CREATOR_INSTANCE_ID:
                return None
            return SimpleNamespace(
                instance_id=instance_id,
                agent_id=FIXTURE_CREATOR_INSTANCE_ID,
                project_id=None,
                agent_tag=None,
            )

    return BoardServiceShim(
        board_service=None,
        job_queue_service=_FixtureQueueService(),
        instance_repository=_FixtureInstanceRepository(),
    )


def build_fixture(
    *,
    host: str,
    port: int,
    workdir: Path,
    allow_origins: list[str] | None = None,
    omit_connect_self: bool = False,
):
    """Build the fixture app + the seeded page. Returns ``(app, info)``."""
    from cryptography.fernet import Fernet
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware
    from sqlalchemy import create_engine
    from sqlmodel import SQLModel
    from starlette.middleware.base import BaseHTTPMiddleware

    from daemon.config import LiveViewsConfig, LiveViewsRootConfig
    from daemon.repositories.live_view_interactive.models import (  # noqa: F401
        LiveViewInteractiveAnswer,
        LiveViewInteractiveCommit,
        LiveViewInteractiveQuestion,
        LiveViewInteractiveView,
    )
    from daemon.repositories.view_passcodes.models import (  # noqa: F401
        LiveViewPasscode,
        LiveViewPasscodeAudit,
    )
    from daemon.routers.live_view_interactive import (
        build_router as build_interactive_router,
    )
    from daemon.routers.live_views import build_router as build_live_views_router
    from daemon.services.live_view_interactive_service import (
        LiveViewInteractiveService,
    )
    from daemon.services.live_view_qa_render import render_interactive_page
    from daemon.services.live_views import LiveViewsService
    from daemon.services.view_passcode_service import (
        ViewPasscodeCipher,
        ViewPasscodeService,
        VerifyRateLimiter,
    )

    # ── storage ───────────────────────────────────────────────────
    reports_dir = workdir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    da_dir = workdir / DA_ROOT_NAME
    da_dir.mkdir(parents=True, exist_ok=True)
    mockup_rels = _stage_mockups(da_dir)
    db_path = workdir / "fixture.db"
    engine = create_engine(f"sqlite:///{db_path}")
    # Importing the model modules above registers the tables on the
    # shared SQLModel metadata; create_all emits them onto the temp
    # database. FILE-BACKED (never ":memory:") — the service opens a
    # new Session (⇒ a new connection) per call.
    SQLModel.metadata.create_all(engine)

    # ── services ──────────────────────────────────────────────────
    # A FRESH Fernet key: the fixture never touches the live
    # SYSTEM_ENCRYPTION_KEY (the run scrubs it from the environment).
    cipher = ViewPasscodeCipher(Fernet.generate_key())
    passcode_service = ViewPasscodeService(engine=engine, cipher=cipher)
    interactive_service = LiveViewInteractiveService(engine=engine)
    live_views_config = LiveViewsConfig(
        enabled=True,
        roots={
            ROOT_NAME: LiveViewsRootConfig(
                type="filesystem",
                path=str(reports_dir.resolve()),
                allowed_extensions=["html"],
                description="qa-fixture reports root (temp dir)",
            ),
            DA_ROOT_NAME: LiveViewsRootConfig(
                type="filesystem",
                path=str(da_dir.resolve()),
                allowed_extensions=["html"],
                description="qa-fixture designer-artifact root (temp dir)",
            ),
        },
    )
    live_views_service = LiveViewsService(
        config=live_views_config,
        bind_host=host,
        bind_port=port,
    )

    # ── app ───────────────────────────────────────────────────────
    app = FastAPI(title="iqa-harness fixture")
    # The LIVE app-wide CORS posture — restrictive on purpose.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(
            allow_origins if allow_origins else ["https://www.ensem.dev"]
        ),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.live_views_service = live_views_service
    app.state.view_passcode_service = passcode_service
    app.state.view_passcode_cipher = cipher
    app.state.view_passcode_grant_ttl_seconds = 86400
    app.state.verify_rate_limiter = VerifyRateLimiter(
        capacity=10, refill_per_minute=10
    )
    app.state.live_view_interactive_service = interactive_service
    app.state.omit_connect_self = bool(omit_connect_self)

    # The MESSAGE LANE (contract C): /notify enqueues via
    # ``app.state.manager.enqueue_message_job``. The fixture wires the
    # REAL ``BoardServiceShim`` — the exact class the sidecar boots —
    # over two faithful doubles (a creator-instance read repository and
    # an enqueue-only queue service mirroring ``JobQueueService.enqueue``).
    # D1 LESSON: the old stand-in supplied ``enqueue_message_job`` while
    # the REAL shim lacked it, so every fixture-driven notify leg passed
    # over the 503 the real boot reproduced. Only the shim's
    # COLLABORATORS may be doubled here — never the shim itself.
    fixture_manager = build_fixture_manager()
    app.state.manager = fixture_manager

    # OPT-IN CSP override: only active when --omit-connect-self (or the
    # QA_OMIT_CONNECT_SELF=1 env / ?omit_connect_self=1 query param).
    # By default the real router's CSP passes through untouched.
    class PageCSPMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            response = await call_next(request)
            if request.url.path != f"/views/public/{ROOT_NAME}/{REL_PATH}":
                return response
            omit = getattr(request.app.state, "omit_connect_self", False)
            if request.query_params.get("omit_connect_self") == "1":
                omit = True
            if not omit:
                return response
            # Override: block connections. Replace 'self' with 'none' in
            # connect-src if present, otherwise append connect-src 'none'.
            existing = response.headers.get("content-security-policy", "")
            if "connect-src" in existing:
                response.headers["content-security-policy"] = existing.replace(
                    "connect-src 'self'", "connect-src 'none'"
                )
            else:
                # No connect-src directive (e.g. the pre-fix sandbox CSP):
                # append connect-src 'none' so connections are blocked.
                response.headers["content-security-policy"] = (
                    existing.rstrip() + "; connect-src 'none'"
                )
            return response

    # Always register the override middleware: it is a pure passthrough
    # unless --omit-connect-self / QA_OMIT_CONNECT_SELF=1 /
    # ?omit_connect_self=1 asks for the override. This keeps the opt-in
    # semantics (default real CSP passes through untouched) while making
    # the query-param branch reachable against the default fixture.
    app.add_middleware(PageCSPMiddleware)

    # ORDER IS LOAD-BEARING: interactive FIRST (its prefix would be
    # swallowed by the live-views catch-all otherwise).
    app.include_router(build_interactive_router())
    app.include_router(build_live_views_router())

    # ── seed one published view ───────────────────────────────────
    view_id, write_token = interactive_service.create_view(
        root_name=ROOT_NAME,
        rel_path=REL_PATH,
        title="QA fixture questions",
        creator_agent_id="qa-fixture",
        creator_instance_id="qa-fixture",
    )
    question_ids = interactive_service.define_questions(view_id, ALL_QUESTIONS)
    specs = []
    for qid, question in zip(question_ids, ALL_QUESTIONS):
        specs.append(
            {
                "id": qid,
                "text": question["text"],
                "type": question["type"],
                "required": bool(question["required"]),
                "options": question["options"],
                "recommended": question["recommended"],
                "detail": question.get("detail"),
                "detail_visibility": question.get("detail_visibility", "collapsed"),
            }
        )

    # ── P5 materialization (the publish tool's step, replayed here) ──
    # The publish lane rewrites every iframe detail AFTER the page is
    # promoted: same-project, non-gated, resolvable, ≤256 KiB,
    # self-contained targets become embed-route frames; EVERYTHING
    # else becomes a link card; dangerous schemes are dropped. The
    # stored detail (what the /detail route serves) is the REWRITTEN
    # text, so the browser legs see exactly the publish state.
    # The PASSCODE-GATED target: minting a row for (designer-artifact,
    # rel) is exactly what makes the materializer REFUSE it (link card).
    # This MUST precede materialization — the gate is read from the
    # passcode row at publish time.
    gated_rel = mockup_rels["mockup-gated.html"]
    passcode_service.mint(DA_ROOT_NAME, gated_rel, None)

    materialize = getattr(
        interactive_service, "materialize_question_embeds", None
    )
    if not callable(materialize):
        raise SystemExit(
            "fixture: the interactive service predates "
            "materialize_question_embeds — the P5 step is missing"
        )
    materialize_summary = materialize(
        view_id,
        live_views_service=live_views_service,
        passcode_service=passcode_service,
        project_shortnames=[PROJECT_SHORTNAME],
    )
    if materialize_summary.get("materialized") != 1:
        raise SystemExit(
            "fixture: expected EXACTLY ONE materialized embed (the "
            "self-contained same-project mockup); gated/external/"
            "foreign/oversize/non-self-contained must all be link "
            f"cards — summary={materialize_summary}"
        )
    html_doc = render_interactive_page(
        view_id=view_id,
        title="QA fixture questions",
        questions=specs,
        write_token=write_token,
    )
    # NO nonce injection: the fixture serves the REAL page bytes. The
    # real router's CSP applies (sandbox allow-scripts pre-fix; the
    # nonce-gated CSP post-fix, once iqa-csp lands).

    target = reports_dir / REL_PATH
    staged = _stage_page(target, html_doc.encode("utf-8"))
    try:
        os.replace(staged, target)
    except OSError:
        staged.unlink(missing_ok=True)
        raise

    # ── an ORDINARY published page (scoping control) ──────────────
    # A second HTML file in the reports root, served on the DIRECT
    # lane (/views/reports/<rel>). It carries an inline <script> that
    # sets window.__ORDINARY_RAN = true, so the harness can observe
    # that `sandbox allow-scripts` PERMITS scripts (it does not block
    # them) — the same posture before and after the fix (no script-src,
    # no connect-src, NO nonce). This is a SCOPING observation, not a
    # pass/fail gate.
    ordinary_rel = "ordinary.html"
    ordinary_html = (
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n"
        '<meta charset="utf-8">\n<title>Ordinary published page</title>\n'
        "</head>\n<body>\n"
        "<h1>Ordinary published page</h1>\n"
        "<script>window.__ORDINARY_RAN = true;</script>\n"
        "</body>\n</html>\n"
    )
    ordinary_target = reports_dir / ordinary_rel
    ordinary_staged = _stage_page(ordinary_target, ordinary_html.encode("utf-8"))
    try:
        os.replace(ordinary_staged, ordinary_target)
    except OSError:
        ordinary_staged.unlink(missing_ok=True)
        raise

    mint = passcode_service.mint(ROOT_NAME, REL_PATH, None)

    public_url = live_views_service.build_public_url(ROOT_NAME, REL_PATH)
    if not public_url:
        raise SystemExit(
            "fixture: could not build a public url for the seeded view"
        )
    if public_url.startswith("/"):
        public_url = f"http://{host}:{port}{public_url}"
    url = public_url
    ordinary_url = f"http://{host}:{port}/views/{ROOT_NAME}/{ordinary_rel}"
    info = {
        "url": url,
        "passcode": mint.passcode,
        "view_id": view_id,
        "write_token": write_token,
        "root": ROOT_NAME,
        "rel_path": REL_PATH,
        "ordinary_rel": ordinary_rel,
        "ordinary_url": ordinary_url,
        "reports_dir": str(reports_dir),
        "db_path": str(db_path),
        "question_ids": list(question_ids),
        "detail_base": f"/views/public/interactive/{view_id}/detail/",
        "embed_base": f"/views/public/interactive/{view_id}/embed/",
        "materialize_summary": dict(materialize_summary),
        "mockup_rels": dict(mockup_rels),
        "question_texts": [q["text"] for q in ALL_QUESTIONS],
    }
    return app, info


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Serve ONE interactive Q&A page for the browser harness."
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9899)
    parser.add_argument(
        "--workdir",
        default="",
        help="Directory for the temp reports root + SQLite file "
        "(default: a fresh temp dir, removed on exit).",
    )
    parser.add_argument(
        "--keep-workdir",
        action="store_true",
        help="Keep the workdir (debugging).",
    )
    parser.add_argument(
        "--omit-connect-self",
        action="store_true",
        help="Serve the page with connect-src 'none' instead of 'self' "
        "(the negative control for the CSP leg). Also honourable via "
        "the QA_OMIT_CONNECT_SELF=1 env var.",
    )
    parser.add_argument(
        "--cors-allow-origin",
        action="append",
        default=[],
        help="Override the CORS allow-list (repeatable). DEFAULT = the live "
        "posture ('https://www.ensem.dev'). The override is a DIAGNOSTIC "
        "escape hatch only (it lets a developer see a passing run); the "
        "proof runs with the default.",
    )
    args = parser.parse_args(argv)

    resolved = _assert_tree()

    import uvicorn

    workdir = (
        Path(args.workdir)
        if args.workdir
        else Path(tempfile.mkdtemp(prefix="iqa-fixture-"))
    )
    workdir.mkdir(parents=True, exist_ok=True)

    omit_connect_self = bool(args.omit_connect_self) or os.environ.get(
        "QA_OMIT_CONNECT_SELF", ""
    ).strip() in ("1", "true", "yes", "on")

    app, info = build_fixture(
        host=args.host,
        port=args.port,
        workdir=workdir,
        allow_origins=list(args.cors_allow_origin) or None,
        omit_connect_self=omit_connect_self,
    )

    # ── app ───────────────────────────────────────────────────────
    # (build_fixture already built the app; nothing to do here)

    print(f"QA_URL={info['url']}", flush=True)
    print(f"QA_PASSCODE={info['passcode']}", flush=True)
    print(f"QA_VIEW_ID={info['view_id']}", flush=True)
    print(f"QA_DETAIL_BASE={info['detail_base']}", flush=True)
    print(f"QA_EMBED_BASE={info['embed_base']}", flush=True)
    print(
        "QA_MATERIALIZE_SUMMARY=" + json.dumps(info["materialize_summary"]),
        flush=True,
    )
    print(f"QA_ORDINARY_URL={info['ordinary_url']}", flush=True)
    print(f"QA_FIXTURE_WORKDIR={workdir}", flush=True)
    print(
        "QA_FIXTURE_CORS_ALLOW_ORIGINS="
        + ",".join(args.cors_allow_origin or ["https://www.ensem.dev"]),
        flush=True,
    )
    print(f"QA_FIXTURE_OMIT_CONNECT_SELF={1 if omit_connect_self else 0}", flush=True)
    for name, path in sorted(resolved.items()):
        print(f"QA_FIXTURE_MODULE {name}={path}", flush=True)

    try:
        uvicorn.run(
            app,
            host=args.host,
            port=args.port,
            log_level="warning",
            access_log=False,
        )
    finally:
        if not args.keep_workdir and not args.workdir:
            import shutil

            shutil.rmtree(workdir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
