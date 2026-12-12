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

USAGE
-----
    python tests/browser/serve_qa_fixture.py --port 9899

It prints the two values the harness consumes::

    QA_URL=http://127.0.0.1:9899/views/public/reports/qa-fixture.html
    QA_PASSCODE=<6 chars>

Nothing here touches the live daemon, the live database or the live
encryption key: the cipher is built on a FRESHLY generated Fernet key
and the database is a temp-file SQLite.
"""

from __future__ import annotations

import argparse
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
#: harness's save-state + commit-button observations.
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
            )
        },
    )
    live_views_service = LiveViewsService(
        config=live_views_config,
        bind_host=host,
        bind_port=port,
    )

    # ── app ───────────────────────────────────────────────────────
    # The nonce is generated up-front so the CSP override middleware
    # (registered below) and the page's inline <script>/<style> agree.
    page_nonce = secrets.token_hex(16)
    app = FastAPI(title="iqa-harness fixture")
    # The LIVE app-wide CORS posture — restrictive on purpose. The
    # override exists ONLY so a developer can see what a passing run
    # looks like; the PROOF runs with the default.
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

    # ORDER IS LOAD-BEARING: interactive FIRST (its prefix would be
    # swallowed by the live-views catch-all otherwise).
    app.include_router(build_interactive_router())
    app.include_router(build_live_views_router())

    # The EXPECTED (fixed) CSP — nonce-gated, connect-src 'self' (or
    # 'none' when the omit-connect-self knob is on). Applied only to
    # the page response (URL match + the real router's pre-fix CSP
    # contains "sandbox", which is the signal that this is the page
    # and not the interstitial).
    app.state.page_nonce = page_nonce
    app.state.omit_connect_self = bool(omit_connect_self)

    class PageCSPMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            response = await call_next(request)
            if request.url.path == f"/views/public/{ROOT_NAME}/{REL_PATH}":
                existing = response.headers.get("content-security-policy", "")
                if "sandbox" in existing:
                    nonce = getattr(request.app.state, "page_nonce", None)
                    omit = getattr(request.app.state, "omit_connect_self", False)
                    if request.query_params.get("omit_connect_self") == "1":
                        omit = True
                    if nonce:
                        connect = (
                            "connect-src 'none'"
                            if omit
                            else "connect-src 'self'"
                        )
                        response.headers["content-security-policy"] = (
                            f"default-src 'none'; script-src 'nonce-{nonce}'; "
                            f"style-src 'nonce-{nonce}'; {connect}; "
                            f"form-action 'none'; base-uri 'none'; "
                            f"frame-ancestors 'none'"
                        )
            return response

    app.add_middleware(PageCSPMiddleware)

    # ── seed one published view ───────────────────────────────────
    view_id, write_token = interactive_service.create_view(
        root_name=ROOT_NAME,
        rel_path=REL_PATH,
        title="QA fixture questions",
        creator_agent_id="qa-fixture",
        creator_instance_id="qa-fixture",
    )
    question_ids = interactive_service.define_questions(
        view_id, [REQUIRED_QUESTION, OPTIONAL_QUESTION]
    )
    specs = []
    for qid, question in zip(question_ids, [REQUIRED_QUESTION, OPTIONAL_QUESTION]):
        specs.append(
            {
                "id": qid,
                "text": question["text"],
                "type": question["type"],
                "required": bool(question["required"]),
                "options": question["options"],
                "recommended": question["recommended"],
            }
        )
    html_doc = render_interactive_page(
        view_id=view_id,
        title="QA fixture questions",
        questions=specs,
        write_token=write_token,
    )
    # The EXPECTED (fixed) daemon serves the interactive page with a
    # nonce-gated CSP (connect-src 'self' is the unconditional floor).
    # The page's inline <script>/<style> therefore carry a matching
    # nonce — mirroring what the fix lane does to the renderer. The
    # nonce is generated here; the CSP override middleware below uses
    # the SAME nonce so the two agree.
    html_doc = html_doc.replace("<script>", f'<script nonce="{page_nonce}">', 1)
    html_doc = html_doc.replace("<style>", f'<style nonce="{page_nonce}">', 1)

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
        "page_nonce": page_nonce,
        "omit_connect_self": bool(omit_connect_self),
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

    # The two values the harness consumes — printed BEFORE the server
    # starts so a caller can read them straight from the log.
    print(f"QA_URL={info['url']}", flush=True)
    print(f"QA_PASSCODE={info['passcode']}", flush=True)
    print(f"QA_VIEW_ID={info['view_id']}", flush=True)
    print(f"QA_ORDINARY_URL={info['ordinary_url']}", flush=True)
    print(f"QA_FIXTURE_WORKDIR={workdir}", flush=True)
    print(
        "QA_FIXTURE_CORS_ALLOW_ORIGINS="
        + ",".join(args.cors_allow_origin or ["https://www.ensem.dev"]),
        flush=True,
    )
    print(f"QA_FIXTURE_OMIT_CONNECT_SELF={1 if omit_connect_self else 0}", flush=True)
    print(f"QA_FIXTURE_PAGE_NONCE={info.get('page_nonce', '')}", flush=True)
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
