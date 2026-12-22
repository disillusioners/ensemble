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
* ``daemon.services.live_view_qa_render.render_qa_shell_page`` —
  the page renderer (loads the REAL built payload and bakes identity
  via the shell page), then nonce + origin are substituted per response.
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
import asyncio
import json
import os
import re
import secrets
import sys
import tempfile
import threading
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


# ── MA-9: THE POSTGRES FLIP IS A LIVE-DATA HAZARD ────────────────
#
# The public surface AUTO-DETECTS Postgres from the environment:
# ``daemon.ensemble_config.EnsembleConfig.load_or_create`` reads
# ``POSTGRES_HOST`` + ``POSTGRES_DB`` and persists
# ``database="postgres"`` (``ensemble_config.py:212``), and
# ``daemon.standalone_public_lifespan._build_engine`` then builds a
# POSTGRES engine instead of the SQLite one
# (``standalone_public_lifespan.py:282-295`` / ``:364-374``).
#
# The fixture builds its OWN file-backed SQLite engine, so today only
# the ORDER of the fixture's own code keeps it on SQLite — an ambient
# ``POSTGRES_*`` in the environment is a silent flip towards a REAL
# database (the lane under test would then write its notify rows into
# somebody else's rows).
#
# THE SCRUB IS PER-VARIABLE, NEVER A GLOB: ``env -u POSTGRES_*`` is a
# silent NO-OP in bash (bash does not glob env names), so a scrub that
# "names a family" removes NOTHING. Every variable is named here and
# popped one by one, BEFORE the app/config is built.
#
# The scrub is NECESSARY but not SUFFICIENT: the fixture ALSO asserts
# the backend of every engine it provisions (see ``_SqliteEngineGuard``)
# — a non-SQLite backend ABORTS the fixture with a clear error instead
# of serving a lane backed by a real database.

#: Every env var that can steer a daemon build onto Postgres. Popped
#: one by one (see the glob warning above). NAMES only — a value is
#: never read, printed or fingerprinted.
POSTGRES_ENV_VARS: tuple[str, ...] = (
    # the postgres surface the daemon auto-detects on
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_URL",
    # the sqlalchemy-style URL forms
    "DATABASE_URL",
    "DATABASE_URL_SYNC",
    "DATABASE_URL_ASYNC",
    "DATABASE_URL_ADMIN",
    # the libpq variables (PG*)
    "PGHOST",
    "PGPORT",
    "PGDATABASE",
    "PGUSER",
    "PGPASSWORD",
    "PGSERVICE",
    "PGPASSFILE",
    "PGSSLMODE",
    "PGOPTIONS",
    "PGCONNECT_TIMEOUT",
    "PGAPPNAME",
)

#: The variables this process actually removed — the fixture's audit
#: trail (names only; a value is never printed).
SCRUBBED_ENV_VARS: list[str] = []


def _scrub_postgres_env() -> list[str]:
    """Remove the Postgres-shaped env vars — PER VARIABLE, before boot.

    Returns the names removed (empty when the environment was already
    clean). Idempotent: a second call removes nothing and returns ``[]``.
    """
    removed: list[str] = []
    for name in POSTGRES_ENV_VARS:
        if name in os.environ:
            os.environ.pop(name, None)
            removed.append(name)
    for name in removed:
        if name not in SCRUBBED_ENV_VARS:
            SCRUBBED_ENV_VARS.append(name)
    return removed


def _assert_sqlite_backend(engine, label: str) -> str:
    """Assert an engine is SQLite; return its backend name.

    A non-SQLite backend ABORTS the fixture (SystemExit → the fixture
    never serves): the fixture's whole claim is that it serves the
    write lane on its OWN file-backed SQLite, never on a real database.
    """
    backend = engine.url.get_backend_name()
    if backend != "sqlite":
        raise SystemExit(
            "serve_qa_fixture: refusing to boot on a non-SQLite backend — "
            f"{label}: backend={backend!r} url={engine.url!r}. The fixture "
            "MUST run on its own file-backed SQLite; an ambient "
            "POSTGRES_* / DATABASE_URL / PG* variable would point the "
            "public surface at a real database."
        )
    return backend


class _SqliteEngineGuard:
    """Assert EVERY engine provisioned by the fixture is SQLite.

    The fixture provisions ONE engine explicitly and threads it through
    every service / repository / door, but a helper that built its own
    engine would not be covered by a single assertion — so the guard
    wraps ``create_engine`` and checks EVERY engine it hands out.

    The guard patches ``sqlalchemy.create_engine`` (looked up at call
    time) plus the ``create_engine`` binding of every ALREADY-IMPORTED
    ``daemon.*`` module (a module-level ``from sqlalchemy import
    create_engine`` would otherwise keep the ORIGINAL). The sweep never
    IMPORTS a daemon module (an import would register extra tables on
    the shared SQLModel metadata before ``create_all`` runs).
    """

    def __init__(self) -> None:
        self.backends: list[str] = []
        self._originals: list[tuple[object, str, object]] = []
        self._installed = False

    def _guarded(self, original, label: str):
        def _create(*args, **kwargs):
            engine = original(*args, **kwargs)
            backend = _assert_sqlite_backend(engine, label)
            self.backends.append(backend)
            return engine

        return _create

    def _sweep_module_bindings(self) -> None:
        """Patch the ``create_engine`` binding of imported daemon modules."""
        for name, module in list(sys.modules.items()):
            if not name.startswith("daemon."):
                continue
            original = getattr(module, "create_engine", None)
            if original is None or not callable(original):
                continue
            if getattr(original, "__sqlite_guard__", False):
                continue
            guarded = self._guarded(original, f"{name}.create_engine")
            guarded.__sqlite_guard__ = True
            try:
                module.create_engine = guarded
            except Exception:  # pragma: no cover — a read-only module
                continue
            self._originals.append((module, "create_engine", original))

    def install(self) -> "_SqliteEngineGuard":
        if self._installed:
            return self
        import sqlalchemy

        original = sqlalchemy.create_engine
        guarded = self._guarded(original, "sqlalchemy.create_engine")
        guarded.__sqlite_guard__ = True
        sqlalchemy.create_engine = guarded
        self._originals.append((sqlalchemy, "create_engine", original))
        self._sweep_module_bindings()
        self._installed = True
        return self

    def sweep_again(self) -> None:
        """Re-sweep after the daemon modules are imported (late bindings)."""
        if self._installed:
            self._sweep_module_bindings()


#: Serve-time placeholder substitution (S2). The publish bake replaces
#: ``__VIEW_ID__`` / ``__TOKEN__``; the nonce and the views origin are
#: substituted PER RESPONSE, exactly like the daemon's serve path
#: (``_SERVE_PLACEHOLDER_RE`` boundary-aware, exact standalone tokens,
#: ONE pass). A prefix-extended placeholder (``__VIEWS_ORIGIN__X``) is
#: NOT a standalone token and must survive the pass so the residual
#: scan below refuses to serve it (the hydration proof's 500 rule).
_SERVE_PLACEHOLDER_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:__CSP_NONCE__|__VIEWS_ORIGIN__)(?![A-Za-z0-9_])"
)

#: The S2 boot-guard script element (the inline guard that arms the
#: boot clock and renders the fallback) — removed whole for the A/B
#: arm that proves the guard is NOT the cause of a browser-leg
#: failure. Non-greedy DOTALL: the element's body is inline JS.
_BOOT_GUARD_RE = re.compile(
    r"\s*<script\b[^>]*\bdata-ens-boot-guard\b[^>]*>.*?</script>", re.DOTALL
)

#: The ``#ens-qa-boot-fallback`` container (the guard's fallback UI) —
#: removed whole for the same A/B arm. The container holds no nested
#: ``<div>``, so the first ``</div>`` closes it.
_BOOT_FALLBACK_RE = re.compile(
    r'\s*<div\b[^>]*\bid="ens-qa-boot-fallback"[^>]*>.*?</div>', re.DOTALL
)


def _strip_boot_guard(html: str) -> str:
    """Return ``html`` WITHOUT the S2 boot guard + its fallback container.

    The pre-S2 body shape: identical page, minus the two S2 elements.
    Used ONLY by the A/B arm of the browser harness (the "is this
    failure S2-caused?" experiment) — never by the shipped fixture page.
    """
    return _BOOT_FALLBACK_RE.sub("", _BOOT_GUARD_RE.sub("", html))


def _bake_served_shell(
    shell_template: str, *, view_id: str, write_token: str, views_origin: str
) -> tuple[str, str]:
    """Bake the shell page and substitute the per-response placeholders.

    Returns ``(served_html, nonce)``. The publish bake
    (``render_qa_shell_page``) replaces the identity placeholders; the
    nonce + views origin are substituted PER RESPONSE (boundary-aware,
    exact standalone tokens, one pass — the same semantics the daemon's
    serve path uses).

    The nonce comes back with the page so the caller can put the SAME
    nonce in the CSP header — an inline script whose nonce does not
    match the header is blocked, and a blocked boot guard is a DEAD
    guard.

    NO residue check here: each caller keeps its own refusal wording
    (the A/B arm page vs the served page).
    """
    from daemon.services.live_view_qa_render import (
        _bake_json_literal,
        render_qa_shell_page,
    )

    baked = render_qa_shell_page(
        shell_template, view_id=view_id, write_token=write_token
    )
    nonce = secrets.token_urlsafe(16)
    values = {
        "__CSP_NONCE__": nonce,
        "__VIEWS_ORIGIN__": _bake_json_literal(views_origin),
    }
    served = _SERVE_PLACEHOLDER_RE.sub(lambda m: values[m.group(0)], baked)
    return served, nonce


def _bake_arm_page(
    shell_template: str,
    *,
    view_id: str,
    write_token: str,
    views_origin: str,
    strip_guard: bool,
) -> tuple[bytes, str]:
    """Bake ONE A/B arm page: ``(body_bytes, nonce)``.

    ``strip_guard`` removes the S2 boot guard + its fallback container
    (the pre-S2 body shape) — the ONLY difference between the arms.
    """
    served, nonce = _bake_served_shell(
        shell_template,
        view_id=view_id,
        write_token=write_token,
        views_origin=views_origin,
    )
    if "__CSP_NONCE" in served or "__VIEWS_ORIGIN" in served:
        raise SystemExit(
            "fixture: placeholder residue in the A/B arm page (refused)"
        )
    if strip_guard:
        served = _strip_boot_guard(served)
    return served.encode("utf-8"), nonce


def _render_served_shell(
    shell_template: str, *, view_id: str, write_token: str, views_origin: str
) -> str:
    """Bake identity, then substitute nonce + origin; refuse on residue."""
    served, _nonce = _bake_served_shell(
        shell_template,
        view_id=view_id,
        write_token=write_token,
        views_origin=views_origin,
    )
    if "__CSP_NONCE" in served or "__VIEWS_ORIGIN" in served:
        raise SystemExit(
            "fixture: placeholder residue in served HTML (refused) — "
            "a prefix-extended or unsubstituted __CSP_NONCE/__VIEWS_ORIGIN "
            "token survived the single-pass substitution"
        )
    return served

#: The process-wide guard (the fixture serves ONE lane; the guard stays
#: installed for the process lifetime so a LATE engine is caught too).
_SQLITE_ENGINE_GUARD = _SqliteEngineGuard()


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


#: SPA (shell renderer) seeded questions — cover the five cases the
#: qa-browser lane must prove on the Angular Q&A SPA.
SPA_LONG_DETAIL_TEXT = """Paragraph 1: Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. \n\nParagraph 2: Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. \n\nParagraph 3: Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. \n\nParagraph 4: Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. \n\nParagraph 5: Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. \n\nParagraph 6: Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. \n\nParagraph 7: Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. \n\nParagraph 8: Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. \n\nParagraph 9: Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. \n\nParagraph 10: Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. \n\nParagraph 11: Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. Lorem ipsum dolor sit amet, consectetur adipiscing elit. """

SPA_LONG_DETAIL_QUESTION: dict = {
    "type": "single",
    "text": "spa:long-detail — Which option for the long detail?",
    "required": True,
    "options": ["Alpha", "Beta"],
    "recommended": "Alpha",
    "detail": SPA_LONG_DETAIL_TEXT,
}
SPA_DETAIL_SHORT_QUESTION: dict = {
    "type": "single",
    "text": "spa:detail-short — Publisher short wins",
    "required": False,
    "options": ["Yes", "No"],
    "recommended": None,
    "detail": "# Full detail\n\nThis is the full detail body that should NOT appear in the collapsed short text.",
    "detail_short": "Publisher-provided short summary (<=280).",
}
SPA_EXPANDED_QUESTION: dict = {
    "type": "text",
    "text": "spa:expanded — Already expanded at first paint",
    "required": False,
    "options": None,
    "recommended": None,
    "detail": "# Expanded detail\n\nThis detail renders inline from the start.",
    "detail_visibility": "expanded",
}
SPA_NO_DETAIL_QUESTION: dict = {
    "type": "text",
    "text": "spa:no-detail — No detail at all",
    "required": False,
    "options": None,
    "recommended": None,
}
SPA_CUSTOM_QUESTION: dict = {
    "type": "single",
    "text": "spa:custom — Which option (custom allowed)?",
    "required": True,
    "options": ["a", "b"],
    "recommended": "a",
}

SPA_QUESTIONS: list[dict] = [
    SPA_LONG_DETAIL_QUESTION,
    SPA_DETAIL_SHORT_QUESTION,
    SPA_EXPANDED_QUESTION,
    SPA_NO_DETAIL_QUESTION,
    SPA_CUSTOM_QUESTION,
]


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

#: The creator's AGENT id — must be registry-resolvable: the shipped
#: door pre-validates it (fix round MAJOR-1(a)) before writing anything.
FIXTURE_CREATOR_AGENT_ID = "worker"


FIXTURE_NOTIFY_DOUBLE = None


class _FixtureNotifyLaneDouble:
    """The OUTERMOST collaborator double: ``InstanceMessagingService.enqueue_message_job``.

    Records every call (so the browser harness can assert the shipped
    contract — view_id + creator id + answer_set_hash) and writes a
    REAL ``job_queue_items`` row through the shipped
    ``JobRepository`` insert path, so the REAL cap
    (``evaluate_notify_cap``) counts from real rows. The G1
    supersession fence is the shipped ``refuse_if_superseded`` gate.
    """

    def __init__(self, engine, instance_repository, job_repository):
        self._engine = engine
        self._instance_repository = instance_repository
        self._job_repository = job_repository
        self._calls = []
        self._lock = threading.Lock()

    def record(self, **kwargs):
        with self._lock:
            self._calls.append(dict(kwargs))

    def calls_snapshot(self):
        with self._lock:
            return [dict(c) for c in self._calls]

    def reset(self):
        with self._lock:
            self._calls.clear()

    async def enqueue(self, *, instance_id, message, source="live-view-interactive",
                      priority=5, idempotency_key=None, **kwargs):
        # G1 fence FIRST — the shipped gate the shared prelude runs
        # BEFORE any row write: a refused signal records no enqueue.
        from daemon.services.supersession import refuse_if_superseded
        refuse_if_superseded(
            instance_id=instance_id, site="fixture-double-g1",
            surface="fixture", engine=self._engine,
        )
        self.record(
            instance_id=instance_id, message=message, source=source,
            priority=priority, idempotency_key=idempotency_key, **kwargs,
        )
        # LEDGER — a real JobItem row through the shipped repository.
        instance = await asyncio.to_thread(
            self._instance_repository.get, instance_id
        )
        agent_id = (
            getattr(instance, "agent_id", None) if instance is not None else None
        ) or FIXTURE_CREATOR_AGENT_ID
        agent_dir = (
            getattr(instance, "agent_dir", None) if instance is not None else None
        ) or str(_TREE_ROOT / "agents" / FIXTURE_CREATOR_AGENT_ID)
        project_id = (
            getattr(instance, "project_id", None) if instance is not None else None
        )
        if idempotency_key:
            job, _created = await asyncio.to_thread(
                self._job_repository.create_or_get_by_idempotency_key,
                agent_id=agent_id,
                agent_dir=agent_dir,
                message=message,
                source=source,
                project_id=project_id,
                priority=priority,
                job_metadata=None,
                queue_id=None,
                idempotency_key=idempotency_key,
                job_type="message",
                instance_id=instance_id,
            )
        else:
            job = await asyncio.to_thread(
                self._job_repository.create,
                agent_id=agent_id,
                agent_dir=agent_dir,
                message=message,
                source=source,
                project_id=project_id,
                priority=priority,
                job_metadata=None,
                queue_id=None,
                idempotency_key=None,
                job_type="message",
                instance_id=instance_id,
            )
        from types import SimpleNamespace
        return SimpleNamespace(
            job_id=str(getattr(job, "job_id", "") or ""),
            message_id=None,
            admission_state="queued",
            status="queued",
        )


def _install_enqueue_double(double):
    import asyncio as _asyncio

    from daemon.services.instance_messaging import InstanceMessagingService

    async def _double_enqueue(self, *, instance_id, message, source="api",
                              priority=1, idempotency_key=None, **kwargs):
        return await double.enqueue(
            instance_id=instance_id, message=message, source=source,
            priority=priority, idempotency_key=idempotency_key, **kwargs,
        )

    InstanceMessagingService.enqueue_message_job = _double_enqueue


def build_fixture_manager(engine=None):
    """The fixture's ``app.state.manager``: the REAL shim.

    When ``engine`` is provided, the door (``PublicSurfaceMessageLane``)
    is wired EXACTLY as the production lifespan wires it, over the
    shipped helpers (``_build_sidecar_message_lane`` etc.). The
    OUTERMOST collaborator (``InstanceMessagingService.enqueue_message_job``)
    is doubled to ``_FixtureNotifyLaneDouble`` so the browser harness
    can assert the shipped contract through the real door.

    When ``engine`` is None (the parity unit test path), the shim is
    built without the door (fail-closed interim) — its public attribute
    set is unchanged.
    """
    import asyncio as _asyncio

    from daemon.standalone_public_lifespan import (
        BoardServiceShim,
        _build_sidecar_message_lane,
    )

    if engine is None:
        from daemon.standalone_public_lifespan import BoardServiceShim
        return BoardServiceShim(
            board_service=None,
            job_queue_service=None,
            instance_repository=None,
        )

    async def _wire():
        from daemon.repositories import create_instance_repository
        from daemon.standalone_public_lifespan import (
            _build_enqueue_only_queue_service,
        )

        instance_repository = create_instance_repository(
            engine=engine, create_tables=False
        )
        job_queue_service = _build_enqueue_only_queue_service(engine, None)
        message_lane = _build_sidecar_message_lane(
            engine=engine,
            instance_repository=instance_repository,
            job_queue_service=job_queue_service,
            config=None,
        )
        from daemon.services.board_service import BoardService
        board_service = BoardService(engine=engine)
        return BoardServiceShim(
            board_service,
            instance_repository=instance_repository,
            message_lane=message_lane,
        )

    loop = _asyncio.new_event_loop()
    try:
        _asyncio.set_event_loop(loop)
        return loop.run_until_complete(_wire())
    finally:
        _asyncio.set_event_loop(None)
        loop.close()



def build_fixture(
    *,
    host: str,
    port: int,
    workdir: Path,
    allow_origins: list[str] | None = None,
    omit_connect_self: bool = False,
):
    """Build the fixture app + the seeded page. Returns ``(app, info)``."""
    # ── MA-9 (1): the Postgres scrub, BEFORE anything is built ────
    # FIRST — before the daemon imports below, before the config is
    # read, before any engine is provisioned. Per-variable (never a
    # glob): an ambient POSTGRES_* would otherwise auto-detect a
    # Postgres backend for the public surface.
    _scrub_postgres_env()
    # ── MA-9 (2): the engine guard — EVERY engine the fixture
    # provisions must be SQLite. Installed BEFORE the fixture's own
    # ``create_engine`` import so the fixture's engine is guarded too.
    _SQLITE_ENGINE_GUARD.install()

    from cryptography.fernet import Fernet
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware
    from sqlalchemy import create_engine
    from sqlmodel import SQLModel
    from starlette.middleware.base import BaseHTTPMiddleware

    from daemon.config import LiveViewsConfig, LiveViewsRootConfig
    from daemon.config import LiveViewNotifyCapConfig
    from daemon.repositories.instance.models import Instance  # noqa: F401
    from daemon.repositories.supersession.models import (  # noqa: F401
        InstanceSupersession,
    )
    from daemon.repositories.job_queue.models import JobItem  # noqa: F401
    from daemon.repositories.task.models import Task  # noqa: F401
    from daemon.repositories.message_queue.models import (  # noqa: F401
        MessageQueue,
    )
    from daemon.repositories.project.models import Project  # noqa: F401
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
    from daemon.tools.live_view_qa import _load_shell_template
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
    # MA-9 (3): the fixture's OWN engine — assert the backend. The
    # guard already checked it (the fixture's ``create_engine`` is the
    # guarded one), and this explicit assertion is the named proof the
    # report cites: a non-sqlite backend aborts the fixture.
    db_backend = _assert_sqlite_backend(engine, "fixture.engine")
    # Importing the model modules above registers the tables on the
    # shared SQLModel metadata; create_all emits them onto the temp
    # database. FILE-BACKED (never ":memory:") — the service opens a
    # new Session (⇒ a new connection) per call.
    SQLModel.metadata.create_all(engine)

    # Seed the creator instance row so the shipped door's REAL instance
    # repository resolves it (agent_id / project_id / agent_dir) exactly
    # as production does. The agent_id is a REGISTRY-RESOLVABLE agent
    # ("worker"): the shipped door pre-validates it (fix round
    # MAJOR-1(a)) and would refuse an unknown id before writing.
    from sqlmodel import Session as _Session

    with _Session(engine) as _s:
        existing = _s.get(Instance, FIXTURE_CREATOR_INSTANCE_ID)
        if existing is None:
            _s.add(
                Instance(
                    instance_id=FIXTURE_CREATOR_INSTANCE_ID,
                    agent_id=FIXTURE_CREATOR_AGENT_ID,
                    agent_dir=str(_TREE_ROOT / "agents" / FIXTURE_CREATOR_AGENT_ID),
                    project_id=None,
                    status="idle",
                )
            )
            _s.commit()

    # ── services ──────────────────────────────────────────────────
    # A FRESH Fernet key: the fixture never touches the live
    # SYSTEM_ENCRYPTION_KEY (the run scrubs it from the environment).
    cipher = ViewPasscodeCipher(Fernet.generate_key())
    passcode_service = ViewPasscodeService(engine=engine, cipher=cipher)
    interactive_service = LiveViewInteractiveService(
        engine=engine, notify_cap=LiveViewNotifyCapConfig()
    )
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
    # Register the read-only qa-app asset root (shell bundle) so the
    # SPA shell can serve its JS/CSS from /views/public/qa-app/...
    from types import SimpleNamespace
    _cfg_wrapper = SimpleNamespace(live_views=live_views_config)
    from daemon.services.live_views import inject_qa_app_asset_root
    inject_qa_app_asset_root(_cfg_wrapper)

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
    app.state.public_surface_role = True

    # The MESSAGE LANE (contract C): /notify enqueues via the shipped
    # door. The fixture wires the REAL BoardServiceShim (the exact class
    # the sidecar boots) over the shipped collaborators, with the
    # OUTERMOST collaborator (InstanceMessagingService.enqueue_message_job)
    # doubled to _FixtureNotifyLaneDouble so the browser harness can assert
    # the shipped contract through the real door.
    global FIXTURE_NOTIFY_DOUBLE
    from daemon.repositories import create_job_repository

    job_repository = create_job_repository(engine=engine, create_tables=False)
    instance_repository_for_double = None
    from daemon.repositories import create_instance_repository as _cir
    instance_repository_for_double = _cir(engine=engine, create_tables=False)
    FIXTURE_NOTIFY_DOUBLE = _FixtureNotifyLaneDouble(
        engine=engine,
        instance_repository=instance_repository_for_double,
        job_repository=job_repository,
    )
    _install_enqueue_double(FIXTURE_NOTIFY_DOUBLE)

    fixture_manager = build_fixture_manager(engine=engine)
    app.state.manager = fixture_manager
    app.state.notify_lane_double = FIXTURE_NOTIFY_DOUBLE
    # MA-9 (4): the backend the fixture actually serves on — exposed
    # on the app state AND on the fixture-only control route, so the
    # HARNESS can read it and assert it (a fixture that silently ran on
    # a real database would be worse than no fixture).
    app.state.db_backend = db_backend
    app.state.db_backends_observed = list(_SQLITE_ENGINE_GUARD.backends)
    # Re-sweep: the daemon modules are imported now, so any module
    # holding a ``create_engine`` binding is guarded from here on.
    _SQLITE_ENGINE_GUARD.sweep_again()

    # ── fixture-only control routes (NOT part of production) ──────
    # These let the browser harness drive the shipped door's contract
    # legs (terminal / superseded / capped / dedup) through the real
    # door without a second process.
    from fastapi.responses import JSONResponse as _JSON
    from fastapi import Body

    _double = FIXTURE_NOTIFY_DOUBLE
    _engine = engine
    _instance_repository = instance_repository_for_double

    from fastapi import Response as _Response

    #: The A/B arms (filled in after the SPA view exists — the route
    #: closures read them at REQUEST time).
    arm_state: dict = {}

    async def _arm_response(strip_guard: bool) -> _Response:
        from daemon.routers.live_views import _shell_csp_value

        body, nonce = _bake_arm_page(
            arm_state["template"],
            view_id=arm_state["view_id"],
            write_token=arm_state["write_token"],
            views_origin=arm_state["origin"],
            strip_guard=strip_guard,
        )
        return _Response(
            content=body,
            media_type="text/html; charset=utf-8",
            status_code=200,
            headers={
                "Cache-Control": "no-store",
                "Content-Security-Policy": _shell_csp_value(nonce),
                "Cross-Origin-Opener-Policy": "same-origin",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.get("/__fixture__/spa-arm-a.html")
    async def _fx_spa_arm_a():
        """ARM A: the shell page AS SHIPPED (guard + fallback container)."""
        return await _arm_response(False)

    @app.get("/__fixture__/spa-arm-b.html")
    async def _fx_spa_arm_b():
        """ARM B: the SAME page, S2-stripped (guard + fallback removed).

        The pre-S2 body shape. Served DIRECTLY by the fixture (the
        daemon's public lane re-renders from the shipped template, so it
        cannot serve a stripped variant) with the shell's own CSP shape
        and a MATCHING nonce — the ONLY difference between the arms is
        the guard itself.
        """
        return await _arm_response(True)

    @app.get("/__fixture__/notify-lane")
    async def _fx_notify_lane():
        return _JSON({
            "calls": _double.calls_snapshot(),
            "count": len(_double.calls_snapshot()),
            # MA-9: the harness reads the backend the fixture serves on.
            "db_backend": db_backend,
        })

    @app.post("/__fixture__/notify-lane/reset")
    async def _fx_notify_lane_reset():
        _double.reset()
        return _JSON({"ok": True})

    @app.post("/__fixture__/creator-status")
    async def _fx_creator_status(body: dict = Body(default={})):
        status = body.get("status") if isinstance(body, dict) else None
        from sqlmodel import Session as _S

        with _S(_engine) as _s:
            row = _s.get(Instance, FIXTURE_CREATOR_INSTANCE_ID)
            if row is not None:
                row.status = status
                _s.add(row)
                _s.commit()
        # supersession fence record (production write path) for the
        # "superseded" outcome; cleared for any other status.
        from daemon.repositories.supersession.repository import (
            InstanceSupersessionRepository,
        )
        from sqlmodel import Session as _S2

        repo = InstanceSupersessionRepository(_engine)
        if status == "superseded":
            try:
                with _S2(_engine) as _s:
                    repo.write_ahead(
                        _s,
                        predecessor_instance_id=FIXTURE_CREATOR_INSTANCE_ID,
                        successor_instance_id="qa-fixture-successor",
                        binding_source_id="fixture",
                        binding_external_user_id="fixture",
                    )
                    _s.commit()
            except Exception:
                pass
        else:
            try:
                with _S2(_engine) as _s:
                    # remove any existing supersession record
                    from sqlmodel import select as _select
                    from daemon.repositories.supersession.models import (
                        InstanceSupersession,
                    )

                    recs = _s.exec(
                        _select(InstanceSupersession).where(
                            InstanceSupersession.predecessor_instance_id
                            == FIXTURE_CREATOR_INSTANCE_ID
                        )
                    ).all()
                    for r in recs:
                        _s.delete(r)
                    _s.commit()
            except Exception:
                pass
        return _JSON({"ok": True, "status": status})

    @app.post("/__fixture__/cap/reset")
    async def _fx_cap_reset(body: dict = Body(default={})):
        view_id = body.get("view_id") if isinstance(body, dict) else None
        from daemon.services.live_view_notify_cap import notify_idempotency_prefix
        from sqlalchemy import text as _text

        prefix = notify_idempotency_prefix(view_id) if view_id else None
        with _engine.connect() as _c:
            if prefix:
                _c.execute(
                    _text(
                        "DELETE FROM job_queue_items WHERE idempotency_key LIKE :p"
                    ),
                    {"p": prefix + "%"},
                )
            _c.commit()
        return _JSON({"ok": True})

    @app.post("/__fixture__/cap/advance")
    async def _fx_cap_advance(body: dict = Body(default={})):
        view_id = body.get("view_id") if isinstance(body, dict) else None
        seconds = int((body.get("seconds") if isinstance(body, dict) else None) or 3601)
        from daemon.services.live_view_notify_cap import notify_idempotency_prefix
        from sqlalchemy import text as _text
        from datetime import datetime, timedelta, timezone

        prefix = notify_idempotency_prefix(view_id) if view_id else None
        if not prefix:
            return _JSON({"ok": False, "reason": "no view_id"})
        with _engine.connect() as _c:
            rows = _c.execute(
                _text(
                    "SELECT job_id, created_at FROM job_queue_items "
                    "WHERE idempotency_key LIKE :p"
                ),
                {"p": prefix + "%"},
            ).fetchall()
            for jid, created_at in rows:
                try:
                    dt = datetime.fromisoformat(created_at)
                except ValueError:
                    dt = datetime.now(timezone.utc)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                new_dt = dt - timedelta(seconds=seconds)
                _c.execute(
                    _text(
                        "UPDATE job_queue_items SET created_at = :c "
                        "WHERE job_id = :j"
                    ),
                    {"c": new_dt.isoformat(), "j": jid},
                )
            _c.commit()
        return _JSON({"ok": True, "rows": len(rows)})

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
    # The job-bucket limiter is INJECTED with a large capacity: the
    # harness drives 10+ notify/commit POSTs from one client, and the
    # default bucket (capacity 10, refill 10/min) would 429 the tail
    # with the bucket's own rate_limited row and mask the notify legs.
    app.include_router(
        build_interactive_router(
            job_rate_limiter=VerifyRateLimiter(
                capacity=10000, refill_per_minute=10000
            )
        )
    )
    app.include_router(build_live_views_router())

    # ── seed one published view ───────────────────────────────────
    view_id, write_token = interactive_service.create_view(
        root_name=ROOT_NAME,
        rel_path=REL_PATH,
        title="QA fixture questions",
        creator_agent_id="qa-fixture",
        creator_instance_id="qa-fixture",
    )
    # The questions are seeded as ROWS (the shell page reads them over
    # the API). The per-question render spec went with the retired
    # template renderer — the shell bakes only the identity.
    interactive_service.define_questions(view_id, ALL_QUESTIONS)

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
    _shell_tmpl = _load_shell_template()
    if _shell_tmpl is None:
        raise SystemExit("fixture: shell template missing")
    html_doc = _render_served_shell(
        _shell_tmpl, view_id=view_id, write_token=write_token,
        views_origin=f"http://{host}:{port}",
    )
    # The nonce + the views origin ARE substituted per response (the
    # serve path's own boundary-aware pass) — the fixture serves the
    # REAL page bytes, and the CSP the router applies is the daemon's.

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

    # ── a SECOND page: the Angular SPA shell renderer ─────────────
    SPA_REL_PATH = "qa-spa.html"
    from daemon.tools.live_view_qa import _load_shell_template
    shell_template = _load_shell_template()
    if shell_template is None:
        raise SystemExit(
            "fixture: the qa-app shell bundle is not built "
            "(index.html missing under qa_app_asset_root_dir())"
        )

    spa_view_id, spa_write_token = interactive_service.create_view(
        root_name=ROOT_NAME,
        rel_path=SPA_REL_PATH,
        title="QA SPA fixture questions",
        creator_agent_id="qa-fixture",
        creator_instance_id="qa-fixture",
    )
    spa_question_ids = interactive_service.define_questions(
        spa_view_id, SPA_QUESTIONS
    )
    # materialize (no iframe details in SPA seeds, but replay the step
    # for parity with the publish lane).
    materialize_spa = getattr(interactive_service, "materialize_question_embeds", None)
    if callable(materialize_spa):
        materialize_spa(
            spa_view_id,
            live_views_service=live_views_service,
            passcode_service=passcode_service,
            project_shortnames=[PROJECT_SHORTNAME],
        )
    spa_html_doc = _render_served_shell(
        shell_template, view_id=spa_view_id, write_token=spa_write_token,
        views_origin=f"http://{host}:{port}",
    )
    # The A/B arms (browser-harness experiment): the SAME shell page,
    # served by the fixture itself so the guard can be REMOVED (the
    # daemon's public lane re-renders from the shipped template, so it
    # cannot serve a stripped variant).
    arm_state.update(
        {
            "template": shell_template,
            "view_id": spa_view_id,
            "write_token": spa_write_token,
            "origin": f"http://{host}:{port}",
        }
    )

    spa_target = reports_dir / SPA_REL_PATH
    spa_staged = _stage_page(spa_target, spa_html_doc.encode("utf-8"))
    try:
        os.replace(spa_staged, spa_target)
    except OSError:
        spa_staged.unlink(missing_ok=True)
        raise

    spa_mint = passcode_service.mint(ROOT_NAME, SPA_REL_PATH, None)

    spa_public_url = live_views_service.build_public_url(ROOT_NAME, SPA_REL_PATH)
    if not spa_public_url:
        raise SystemExit("fixture: could not build a public url for the SPA view")
    if spa_public_url.startswith("/"):
        spa_public_url = f"http://{host}:{port}{spa_public_url}"

    mint = passcode_service.mint(ROOT_NAME, REL_PATH, None)

    public_url = live_views_service.build_public_url(ROOT_NAME, REL_PATH)
    if not public_url:
        raise SystemExit(
            "fixture: could not build a public url for the seeded view"
        )
    if public_url.startswith("/"):
        public_url = f"http://{host}:{port}{public_url}"
    url = spa_public_url
    ordinary_url = f"http://{host}:{port}/views/{ROOT_NAME}/{ordinary_rel}"
    info = {
        "url": url,
        "passcode": spa_mint.passcode,
        "view_id": spa_view_id,
        "write_token": spa_write_token,
        "root": ROOT_NAME,
        "rel_path": SPA_REL_PATH,
        "ordinary_rel": ordinary_rel,
        "ordinary_url": ordinary_url,
        "reports_dir": str(reports_dir),
        "db_path": str(db_path),
        # MA-9: the backend the fixture serves on (asserted sqlite).
        "db_backend": db_backend,
        "db_backends_observed": list(_SQLITE_ENGINE_GUARD.backends),
        "question_ids": list(spa_question_ids),
        "detail_base": f"/views/public/interactive/{spa_view_id}/detail/",
        "embed_base": f"/views/public/interactive/{spa_view_id}/embed/",
        "materialize_summary": dict(materialize_summary),
        "mockup_rels": dict(mockup_rels),
        "question_texts": [q["text"] for q in SPA_QUESTIONS],
        "spa_url": spa_public_url,
        "spa_passcode": spa_mint.passcode,
        "spa_view_id": spa_view_id,
        "spa_write_token": spa_write_token,
        "spa_rel_path": SPA_REL_PATH,
        "spa_question_texts": [q["text"] for q in SPA_QUESTIONS],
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

    # ── MA-9: the Postgres scrub runs FIRST — before the daemon is
    # imported (``_assert_tree``), before the config is read, before
    # any engine is provisioned. Per-variable (never a glob).
    scrubbed = _scrub_postgres_env()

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
    print(f"QA_SPA_URL={info['spa_url']}", flush=True)
    print(f"QA_SPA_PASSCODE={info['spa_passcode']}", flush=True)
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
    # MA-9: the backend the fixture serves on, and the scrub's audit
    # trail (NAMES only — a value is never printed).
    print(f"db_backend={info['db_backend']}", flush=True)
    print(f"QA_FIXTURE_DB_BACKEND={info['db_backend']}", flush=True)
    print(
        "QA_FIXTURE_SCRUBBED_ENV_VARS="
        + (",".join(scrubbed) if scrubbed else "none"),
        flush=True,
    )
    print(
        "QA_FIXTURE_DB_BACKENDS_OBSERVED="
        + ",".join(sorted(set(info["db_backends_observed"]))),
        flush=True,
    )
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
