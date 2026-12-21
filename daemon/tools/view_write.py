"""``view_write`` tool — publish a rich HTML page as a passcode-gated public link.

ari-tools Phase 3, deliverable A. The tool writes ONE HTML document under
the daemon-global ``reports`` live-view root and returns the
passcode-gated PUBLIC URL + the 6-char passcode **in a single call** —
the agent never has to assemble a URL by hand and never has to make a
second call to mint the passcode.

Storage decision (phase3-plan §5)
---------------------------------
Plain ``.html`` files under ``<data_dir>/reports/<rel>.html``. The served
artefact IS an HTML file, so the existing ``filesystem`` root resolver
already serves it with the right MIME, the extension allowlist, the
containment check and the 32 MiB cap — ZERO new serving code. (The
blob+sidecar substrate solves a different problem: opaque binaries whose
type cannot be inferred from the name, with a 30-day sweep that would
make a "published" link vanish.)

Access posture — THREE layers, ALL required
-------------------------------------------
1. The ``view-write`` category is PRIVILEGED (entry #11 of
   ``PRIVILEGED_TOOL_CATEGORIES``) ⇒ it never joins the empty-allow
   default universe.
2. ``agents/ari/meta.json`` carries the explicit ``"view-write"`` allow
   entry — and ONLY ari (the binding ARI-ONLY pre-ruling).
3. The tool body calls the shared
   :func:`daemon.tools.views_auth._is_views_authorized` gate — the FIRST
   statement in the body, BEFORE path validation, BEFORE the write and
   BEFORE the passcode mint.

Layer 3 is load-bearing, not decorative: a **literal tool-name** allow
entry bypasses the category gate outright (``daemon/tools/instance.py``
— an allow entry that is not a category key is added verbatim), so
layers 1 + 2 alone do NOT enforce "ari-only". The gate is fail-closed:
a blank / non-``str`` ``agent_id`` is NEVER authorized.

The interactive-page fence — the OTHER half of that boundary
----------------------------------------------------------
The generic HTML writer must NEVER create or overwrite a path that a
REGISTERED interactive Q&A view owns. That page is served with its OWN
CSP under a NORMAL (same-origin) origin, so agent-authored bytes
occupying the same path would be served under that CSP and could act
as the operator. The fence therefore runs BEFORE the exists/overwrite
check, BEFORE the atomic write and BEFORE the passcode mint: a hit
writes NOTHING, mints NOTHING, and leaves the interactive page
untouched.

The fence is FAIL-CLOSED on EVERY degraded arm, and its AUTHORITY is
STRICT: the write PROCEEDS iff the authority SUCCESSFULLY and
AFFIRMATIVELY reports "no interactive view is registered at this path".
The authority is the service's strict path lookup
(``find_view_by_path_strict``) or the fence's OWN table read — NEVER the
serve path's lenient ``find_view_by_path``, which swallows a database
failure and reports a clean miss. An absent service, a raising lookup,
an unavailable authority or an ambiguous answer ⇒ the write is REFUSED:
a service that is absent at write time may be present at serve time,
and a lookup that cannot be evaluated cannot rule out a registered
interactive page — in either case a possibly-registered interactive
page cannot be ruled out, so the generic writer refuses rather than
risk landing agent bytes under that page's CSP. (The serving path is
independently fail-closed, but independence is not a licence to
skip the write-time check.)

House rules honored here
-------------------------
* Tools NEVER raise — every failure returns a typed ``"Error: ..."``
  string. The envelope convention is ``Error:`` (the ``view_link``
  family convention), NOT phase 1's ``ERROR:``.
* The tool NEVER mutates the caller's bytes: the served page is
  byte-for-byte what the agent wrote.
"""

# Module-band rationale:
# This module is large (1000-3000 band): it owns the view_write tool, the
# interactive-page fence, and its authorities in one place for locality.
# Splitting the fence out would scatter the fail-closed invariant.

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Annotated

from pydantic import BaseModel, Field

from ._schema_registry import tool
from ._tool_registry import register_tool_category
from .views_auth import VIEW_WRITE_AGENTS, _is_views_authorized

if TYPE_CHECKING:
    from daemon.manager import InstanceManager
    from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)


CATEGORY_NAME = "Live Views (Write)"
CATEGORY_DOC = """\
Publish a rich HTML page as a passcode-gated public link — in ONE call.

Tool in this category:
- ``view_write`` — write an HTML page under the daemon-global ``reports``
  root and return its public URL + 6-char passcode

``view_write(path, html, title)`` writes ONE HTML document and returns
the PUBLIC URL (``/views/public/reports/<path>``), the PASSCODE, the
authenticated URL, the generation, the locked status, the title, the
byte count and whether an existing page was overwritten. The customer
opens the public URL → zero-JS interstitial → enters the passcode →
sees the page.

Rules that matter:
* ``path`` is RELATIVE to the ``reports`` root; ``.html`` is appended
  when the path carries no extension. Only ``.html`` pages are
  accepted. The path must be CANONICAL (no ``//``, no ``.`` segments,
  no trailing slashes).
* ``path`` must be PLAIN — a percent-encoded path (``%2e``, ``%20``)
  is REFUSED, because the write path stores the token literally while
  the serve path decodes it: an encoded path would land on disk under
  a name nobody can fetch.
* A page larger than the 32 MiB served-page cap is REFUSED before
  anything is written — a page that cannot be served is never written.
* An existing path is REFUSED unless ``overwrite=True``. An overwrite
  does NOT change the passcode or the URL (the link stays stable);
  ``refresh=True`` is the separate, explicit generation-bump path.
* A path owned by a REGISTERED interactive Q&A page is REFUSED — the
  generic writer never creates and never overwrites it (that page is
  served under its own CSP and could otherwise act as the operator).
  The fence is FAIL-CLOSED: an absent interactive service, a lookup
  that raises, an unavailable authority or an ambiguous answer also
  REFUSES the write — a possibly-registered interactive page can never
  be ruled out.
* The path must be CANONICAL (no ``//``, no ``.`` segments, no
  trailing slashes) — non-canonical forms are REFUSED so an alias
  cannot bypass the interactive-page fence.
* The page is written ATOMICALLY and durably (same-directory temp
  file + fsync + rename) — a reader never sees a torn page.
* The tool NEVER mutates the HTML you pass it; the served bytes are
  exactly your bytes.

Access: ``view-write`` is a PRIVILEGED category (ari only) AND the tool
body re-checks the calling agent. Every failure returns a typed
``"Error: ..."`` string — never a partial URL, never a crash.
"""

#: The daemon-global live-view root this tool writes into. The root is
#: INJECTED by the lifespan (``daemon/api.py``) — an operator-declared
#: ``reports`` entry is honoured and never overridden.
REPORTS_ROOT_NAME = "reports"

#: The extension gate — the ``reports`` root is served with
#: ``allowed_extensions=["html"]``, so only HTML may be written.
REQUIRED_EXTENSION = "html"

#: The title is ECHOED, never persisted and never injected into the
#: HTML (D9). 1..200 chars.
MAX_TITLE_LENGTH = 200


def _error(msg: str) -> str:
    """Phase-3 house error envelope — tools never raise.

    The convention is ``Error:`` (the ``view_link`` family convention
    at ``daemon/tools/live_views.py``), NOT phase 1's ``ERROR:``.
    """
    return f"Error: {msg}"


def _resolve_passcode_service(manager: "InstanceManager"):
    """Return the per-app passcode service, or None.

    Mirrors the lookup ``view_link`` performs (``daemon/tools/
    live_views.py``): the manager facade is the canonical seam the
    tools reach shared per-app state through; both the private
    (``_view_passcode_service``) and the public
    (``view_passcode_service``) shapes collapse to the same typed
    envelope on absence.
    """
    service = getattr(manager, "_view_passcode_service", None)
    if service is None:
        service = getattr(manager, "view_passcode_service", None)
    return service


def _resolve_interactive_service(manager: "InstanceManager"):
    """Resolve the interactive live-view service — the sibling lane's seam.

    A THIN delegation to the sibling resolver
    (``daemon.tools.live_view_qa._resolve_interactive_service``) —
    the SAME function the ``view_qa_*`` tools resolve their service
    through — so the two lanes can never drift apart on where the
    service lives (the ``live_view_interactive_service`` attribute, the
    ``_live_view_interactive_service`` attribute, then the lazy
    ``daemon.services.live_view_interactive_service`` import built on
    ``manager.engine`` / ``manager._engine``).

    THE PRODUCTION PATH IS THE LAZY LEG: the manager carries NO
    ``live_view_interactive_service`` attribute (the lifespan wires the
    interactive service on ``app.state``, not on the manager), so in
    production the service is built from the manager's shared engine —
    the SAME engine that holds the interactive view rows. That is why
    the fence's authority (the service's strict lookup, else the
    fence's own table read through that engine) is reachable in
    production without touching ``daemon/api.py``.

    Returns the ``(service, error)`` pair of the sibling resolver. A
    missing service IS an error for this tool: the fence is fail-closed
    and the write is REFUSED (see the fence step), because a service
    that is absent at write time may be present at serve time.
    """
    try:
        from daemon.tools.live_view_qa import (
            _resolve_interactive_service as _resolve_sibling,
        )
    except Exception:  # noqa: BLE001 — the sibling module is absent
        return None, "interactive live-view service module unavailable"
    return _resolve_sibling(manager)


class _FenceAuthorityError(RuntimeError):
    """The interactive-page fence could not be evaluated — FAIL CLOSED.

    Models an UNAVAILABLE or AMBIGUOUS authority answer: the authority
    is unavailable, or its result cannot be interpreted as an
    affirmative "no interactive view is registered at this path". The
    tool turns it into a typed refusal — never into a skipped fence.

    A LOOKUP THAT RAISES propagates its own exception to the generic
    handler instead; it is NOT wrapped in this class. Only the
    authority's *answer* (unavailable / ambiguous) is modelled here.
    """


def _interpret_interactive_view(view: object) -> str | None:
    """Interpret a strict lookup result.

    * ``None`` ⇒ a CLEAN MISS — the lookup ran and found no row.
    * a row / a dict carrying an ``id`` / a bare id string ⇒ a HIT.
    * an empty container (``()``, ``[]``, ``(None,)``, ``[None]``,
      ``(None, "x")``) ⇒ AMBIGUOUS ⇒ raise — an empty wrapper is not
      an affirmative report of "no interactive view registered here".
    * anything else ⇒ AMBIGUOUS ⇒ raise. An uninterpretable answer is
      not an answer: it can never license a write.
    """
    if view is None:
        return None
    if isinstance(view, (tuple, list)):
        # A lookup may return a (row, extra) pair. An EMPTY container
        # is not a clean miss — it carries no affirmative answer — so
        # it raises rather than licensing a write. A container whose
        # first element is ``None`` falls through to the extraction
        # below and raises there (only a bare ``None`` is a clean
        # miss).
        if not view:
            raise _FenceAuthorityError(
                "the interactive-view lookup returned an empty container "
                "carrying no usable view id"
            )
        view = view[0]
    view_id = getattr(view, "id", None)
    if not isinstance(view_id, str) or not view_id:
        if isinstance(view, dict):
            candidate = view.get("id")
            view_id = candidate if isinstance(candidate, str) else None
    if not isinstance(view_id, str) or not view_id:
        # A lookup may hand back the id itself rather than a row.
        view_id = view if isinstance(view, str) else None
    if not isinstance(view_id, str) or not view_id:
        raise _FenceAuthorityError(
            "the interactive-view lookup returned a result that carries "
            "no usable view id"
        )
    return view_id


def _read_interactive_view_id_from_table(
    engine: "Engine",
    root_name: str,
    rel: str,
) -> str | None:
    """STRICT table read — a database failure PROPAGATES (never a miss).

    This is the fence's OWN authority: the rows it reads are the rows the
    serve path reads. Unlike the service's lenient ``find_view_by_path``
    (which degrades a lookup failure to "not an interactive view" so the
    serve path can answer with the ordinary CSP), this read RAISES — "I
    could not look" must never become "there is nothing there".
    """
    from sqlmodel import Session, select

    from daemon.repositories.live_view_interactive.models import (
        LiveViewInteractiveView,
    )

    with Session(engine) as session:
        stmt = select(LiveViewInteractiveView).where(
            LiveViewInteractiveView.root_name == root_name,
            LiveViewInteractiveView.rel_path == rel,
        )
        row = session.exec(stmt).first()
    if row is None:
        return None
    view_id = getattr(row, "id", None)
    if not (isinstance(view_id, str) and view_id):
        raise _FenceAuthorityError(
            "the interactive-view table row carries no usable view id"
        )
    return view_id


def _lookup_interactive_view_id(
    service: object,
    manager: "InstanceManager",
    root_name: str,
    rel: str,
) -> str | None:
    """The fence's AUTHORITY — STRICT, and never lenient.

    Returns the id of the interactive view registered at ``(root, rel)``,
    or ``None`` for a CLEAN MISS. Raises ``_FenceAuthorityError`` (or
    whatever the authority raised) when the answer cannot be established
    — the caller then REFUSES the write.

    THE INVARIANT: the write PROCEEDS iff the authority SUCCESSFULLY and
    AFFIRMATIVELY reports "no interactive view is registered at this
    path". A raise, an unavailable authority, an ambiguous result — any
    of them REFUSES. There is no lenient fallback: a lookup that cannot
    rule out a registered interactive page may never license a write.

    THE AUTHORITY, in order (STRICT first, LENIENT never):

    1. the service's own ``find_view_by_path_strict`` — the strict twin
       of the serve path's lookup. It is used whenever it is present, so
       a service that grows it is honoured with no code change here.
    2. the fence's OWN table read through the engine the service holds
       (the rows it owns), else through the manager's shared engine.

    The service's LENIENT ``find_view_by_path`` is NEVER consulted: it
    swallows a database failure and reports a clean miss, so it can
    never be the authority. Consulting it first is exactly the fail-open
    arm this fence used to ship — the strict table read sat behind a
    lookup that could never raise, so it was unreachable in production.
    """
    strict = getattr(service, "find_view_by_path_strict", None)
    if callable(strict):
        return _interpret_interactive_view(strict(root_name, rel))

    # The service exposes no strict lookup — read the interactive view
    # TABLE directly. The engine the service holds is the one its rows
    # live in; the manager's shared engine is the fallback (the same
    # engine the service is built on in production).
    engine = getattr(service, "_engine", None)
    if engine is None:
        engine = getattr(manager, "engine", None)
    if engine is None:
        engine = getattr(manager, "_engine", None)
    if engine is None:
        raise _FenceAuthorityError(
            "no strict interactive-view authority is available (the "
            "service exposes no strict path lookup and no engine is "
            "reachable)"
        )
    return _read_interactive_view_id_from_table(engine, root_name, rel)


def _remove_unpublished_page(target, *, existed: bool) -> None:
    """Best-effort removal of a page THIS call created but never published.

    The page and its passcode row are ONE pair: a page with no row can
    never be served, and a row with no page points at a 404. The mint
    runs AFTER the write (the tool's ORDERING INVARIANT — see the
    step-8/step-9 comments), so a mint failure can leave a page
    behind; that page was created by THIS call, so this call removes
    it and the pair stays atomic from the caller's point of view.

    An OVERWRITE of a pre-existing page is NEVER removed: those bytes
    were already reachable under the pre-existing row, and deleting
    them would destroy a page the caller did not author here. The
    pre-existing row stays exactly as it was.
    """
    if existed:
        return
    try:
        target.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        logger.warning(
            "[view_write] could not remove the unpublished page %s", target
        )


# --------------------------------------------------------------------------
# Module-level input models — HOISTED from the factory body.
#
# WHY (c2r-hoist-a): a ``class X(BaseModel)`` statement INSIDE a tool
# factory executes on EVERY factory call, so every graph assembly
# rebuilt this pydantic class from scratch. The process-level schema
# registry (``daemon/tools/_schema_registry.py``) memoises the
# DECORATOR's schema but CANNOT prevent the factory-local class
# statement — that class is the CALLER-supplied ``args_schema``, not a
# decorator-inferred one. At module level the class is built ONCE at
# import, the registry then serves it from cache on every assembly,
# and the agent-visible schema is byte-identical (pinned against the
# BASE fixture ``tests/unit/tools/fixtures/module_level_inputs_a_base.json``
# by ``tests/unit/tools/test_module_level_inputs_a.py``).
# --------------------------------------------------------------------------

class ViewWriteInput(BaseModel):
    """Input schema for view_write."""

    path: Annotated[
        str,
        Field(
            description=(
                "Relative path under the reports root, e.g. "
                "'2026-10-19/board.html'. '.html' is appended when the "
                "path carries no extension. No leading '/', no '..' "
                "segments, no backslashes, no control characters. The "
                "path must be CANONICAL: no '//' separators, no '.' "
                "segments, no trailing slashes — non-canonical forms "
                "are REFUSED."
            )
        ),
    ]
    html: Annotated[
        str,
        Field(
            description=(
                "The full HTML document (UTF-8). Served byte-for-byte; "
                "never mutated, never wrapped."
            )
        ),
    ]
    title: Annotated[
        str,
        Field(
            description=(
                "Human label (1-200 chars). Echoed in the result; NOT "
                "persisted and NOT injected into the HTML."
            )
        ),
    ]
    overwrite: Annotated[
        bool,
        Field(
            default=False,
            description=(
                "Replace an existing page. Without it, an existing path "
                "is an error. An overwrite does NOT change the passcode "
                "or the URL."
            ),
        ),
    ]
    refresh: Annotated[
        bool,
        Field(
            default=False,
            description=(
                "Bump the passcode generation (new code, revokes "
                "outstanding grants). This is the lockout-recovery path."
            ),
        ),
    ]


def create_view_write_tools(
    manager: "InstanceManager",
    *,
    current_instance_id: str,
    agent_id: str = "",
) -> list:
    """Create the ``view_write`` tool for one instance/agent.

    Args:
        manager: The ``InstanceManager`` instance. Used for its
            ``live_views_service`` and passcode-service properties.
        current_instance_id: The caller's instance id. Stamped onto the
            passcode mint as the audit actor.
        agent_id: The CALLING agent's id — the layer-3 in-body gate's
            input. Defaults to ``""`` ⇒ FAIL-CLOSED: a construction
            site that forgets to thread it yields a dead tool, never an
            open one.

    Returns:
        A list of one tool: ``[view_write]``.
    """
    caller_agent_id = agent_id or ""
    caller_instance_id = current_instance_id or ""

    @register_tool_category("view-write")
    @tool(args_schema=ViewWriteInput)
    async def view_write(
        path: Annotated[
            str,
            Field(
                description=(
                    "Relative path under the reports root, e.g. "
                    "'2026-10-19/board.html'. '.html' is appended when the "
                    "path carries no extension. The path must be CANONICAL "
                    "(no '//' separators, no '.' segments, no trailing "
                    "slashes) — non-canonical forms are REFUSED."
                )
            ),
        ],
        html: Annotated[
            str,
            Field(
                description=(
                    "The full HTML document (UTF-8). Served byte-for-byte; "
                    "never mutated."
                )
            ),
        ],
        title: Annotated[
            str,
            Field(
                description=(
                    "Human label (1-200 chars). Echoed in the result; NOT "
                    "persisted and NOT injected into the HTML."
                )
            ),
        ],
        overwrite: Annotated[
            bool,
            Field(
                default=False,
                description=(
                    "Replace an existing page; without it an existing path "
                    "is an error."
                ),
            ),
        ] = False,
        refresh: Annotated[
            bool,
            Field(
                default=False,
                description=(
                    "Bump the passcode generation (new code, revokes grants)."
                ),
            ),
        ] = False,
    ) -> str:
        """Publish an HTML page as a passcode-gated public link.

        Writes ONE HTML document under the daemon-global reports live-view root and returns the PUBLIC URL + the 6-char passcode in one call; the public URL carries the passcode as a ?passcode= param.

        Args:
            path: Relative path under the reports root; .html appended when the path has no extension, any other extension is refused.
            html: The full HTML document — served byte-for-byte, never wrapped or sanitised.
            title: Human label (1-200 chars); echoed only.
            overwrite: Replace an existing page; without it the path errors and the original bytes stay.
            refresh: New passcode (outstanding grants revoked); lockout recovery.

        Returns the view_link-compatible labeled lines (Public URL / Passcode / Authenticated URL / Generation / Locked) plus Title / Bytes / Overwrote; on rejection a typed "Error: ..." string. view_write is ARI-ONLY: the category is privileged and the tool body re-checks the calling agent, so an unauthorized caller writes NOTHING and mints NO passcode row.
        """
        # ── LAYER 3: the in-body privilege gate ──────────────────
        # FIRST statement in the body — BEFORE path validation,
        # BEFORE the write, BEFORE the passcode mint. An
        # unauthorized caller gets NO file written and NO passcode
        # row minted (zero side effects).
        if not _is_views_authorized(caller_agent_id, VIEW_WRITE_AGENTS):
            return _error(
                "view_write is restricted to the 'ari' agent — "
                f"this call came from agent {caller_agent_id!r}."
            )

        from daemon.services.live_views import (
            MAX_SERVED_BYTES,
            PUBLIC_NAMESPACE,
            extension_for,
            is_well_formed_rel_path,
        )

        # ── 1. service wiring ────────────────────────────────────
        service = getattr(manager, "live_views_service", None)
        if service is None:
            return _error(
                "live-views service not initialized "
                "(lifespan did not wire it; check daemon logs)."
            )
        if not service.enabled():
            return _error("live-views subsystem is disabled")
        reports_root = service.root_path(REPORTS_ROOT_NAME)
        if reports_root is None:
            return _error(
                "reports storage is not configured (no daemon data_dir, "
                "the live-views subsystem is off, or the reports root is "
                "missing/relative)"
            )

        # ── 2. argument shape ────────────────────────────────────
        if not isinstance(path, str) or not path.strip():
            return _error("path must be a non-empty string")
        if not isinstance(html, str) or not html.strip():
            return _error("html must be a non-empty HTML document")
        if not isinstance(title, str) or not title.strip():
            return _error("title must be a non-empty string")
        if len(title) > MAX_TITLE_LENGTH:
            return _error(
                f"title is {len(title)} chars — the limit is "
                f"{MAX_TITLE_LENGTH}"
            )

        # ── 3. path normalisation ─────────────────────────────────
        # ONE validator for the write path AND the serve path
        # (``is_well_formed_rel_path``): no leading '/', no '..'
        # segments, no backslashes, no control chars (C0 + DEL + C1),
        # no null bytes.
        rel = path.strip()
        # ── Percent-encoding is REFUSED outright (fail-closed) ──
        # The shared validator checks the POST-decode form BY DESIGN
        # (the URL framework decodes percent-escapes before the token
        # is compared), but the WRITE path receives the token
        # UN-decoded — so an encoded token passed it and landed on
        # disk under its LITERAL name ("%2e%2e%2fx.html"). The file
        # stayed INSIDE the reports root (containment held), but the
        # page was unservable, the passcode row was orphaned and the
        # success envelope advertised a public URL that 404s — a
        # LYING envelope (tester D1).
        #
        # Rejecting '%' outright kills the WHOLE class instead of
        # trying to decode-then-revalidate: no decoded form can be
        # confused with a literal one, and the shared validator's
        # semantics (the serve path's validator for OTHER roots) are
        # left untouched.
        if "%" in rel:
            return _error(
                f"percent-encoded path {rel!r} is not writable — the "
                f"reports root stores plain paths, so '%' escapes are "
                f"refused (nothing was written and no passcode was minted)"
            )
        if not is_well_formed_rel_path(rel):
            return _error(
                f"malformed path {rel!r} (relative only — no leading '/', "
                f"no '..' segments, no backslashes, no control chars)"
            )
        # ── 3b. canonical form (REFUSE aliases) ──────────────────
        # ``is_well_formed_rel_path`` ADMITS alias forms such as
        # ``qa//page.html``, ``qa/./page.html`` and trailing-slash
        # variants (only ``..`` is refused there). The interactive-page
        # fence looks up the LITERAL string with exact equality, so an
        # alias would MISS a row registered as ``qa/page.html`` and, with
        # overwrite=True, agent HTML would land on that page and be served
        # under its CSP. The strict invariant is "a write may only
        # target the exact canonical string it tested": REFUSE (not
        # canonicalise) any non-canonical form, so every later use of
        # ``rel`` (fence lookup, target, passcode mint, URLs) sees only
        # the canonical string. Run BEFORE extension handling so a
        # trailing slash on the raw input is caught (extension handling
        # would otherwise append ``.html`` and hide the alias).
        canonical = PurePosixPath(rel).as_posix()
        if canonical != rel:
            return _error(
                f"path must be canonical: non-canonical path "
                f"(got {rel!r}, use {canonical!r})"
            )
        ext = extension_for(rel)
        if ext == "":
            rel = f"{rel}.{REQUIRED_EXTENSION}"
        elif ext != REQUIRED_EXTENSION:
            return _error(
                f"only .{REQUIRED_EXTENSION} pages can be written to the "
                f"reports root (got {rel!r})"
            )

        # ── 4. containment (resolved vs resolved) ─────────────────
        # Mirrors ``_resolve_under_root``: BOTH sides are resolved, so
        # a symlink inside the reports tree cannot point outside it.
        try:
            root_resolved = reports_root.resolve()
            target = (root_resolved / rel).resolve()
        except OSError:
            return _error(
                "could not resolve the reports storage path "
                "(filesystem error)"
            )
        try:
            target.relative_to(root_resolved)
        except ValueError:
            return _error(
                f"path {rel!r} resolves outside the reports root — refused"
            )

        # ── 5. interactive-page fence (NEVER overwrite a Q&A page) ─
        # The generic HTML writer must NEVER create or overwrite a path
        # that a REGISTERED interactive Q&A view owns. That page is
        # served with its OWN CSP under a NORMAL (same-origin) origin,
        # so agent-authored bytes occupying the same path would be
        # served under that CSP and could act as the operator — this
        # fence is the other half of that boundary.
        #
        # ORDER: the lookup runs BEFORE the exists/overwrite check
        # (step 7), BEFORE the atomic write (step 8) and BEFORE the
        # passcode mint (step 9). A hit therefore writes NOTHING, mints
        # NOTHING, and leaves the interactive page byte-identical.
        #
        # FAIL-CLOSED (every degraded arm): when the interactive service
        # is absent, OR when the AUTHORITY raises, OR when no strict
        # authority is available, the write is REFUSED — a service absent
        # at write time may be present at serve time, and a lookup that
        # cannot be evaluated cannot rule out a registered interactive
        # page. Only a clean MISS (the strict authority ran, found no
        # row) lets the write proceed.
        try:
            interactive_service, interactive_err = _resolve_interactive_service(
                manager
            )
        except Exception as exc:  # noqa: BLE001 — fail closed
            logger.warning(
                "[view_write] the interactive-page fence resolver raised "
                "(%s, %r) for (%s, %s) — the write is refused",
                type(exc).__name__,
                str(exc),
                REPORTS_ROOT_NAME,
                rel,
                exc_info=True,
            )
            return _error(
                "interactive live-view service is unavailable — the "
                "interactive-page fence cannot be evaluated, so a "
                "possibly-registered interactive page cannot be ruled "
                "out. Nothing was written and no passcode was minted. "
                f"(resolver raised {type(exc).__name__})"
            )
        if interactive_service is None:
            return _error(
                "interactive live-view service is unavailable — the "
                "interactive-page fence cannot be evaluated, so a "
                "possibly-registered interactive page cannot be ruled "
                "out. Nothing was written and no passcode was minted. "
                f"({interactive_err})"
            )
        try:
            interactive_view_id = await asyncio.to_thread(
                _lookup_interactive_view_id,
                interactive_service,
                manager,
                REPORTS_ROOT_NAME,
                rel,
            )
        except _FenceAuthorityError as exc:
            # The authority is UNAVAILABLE or its answer is AMBIGUOUS —
            # not a "no interactive page here". Refuse.
            logger.warning(
                "[view_write] the interactive-page fence has no usable "
                "authority for (%s, %s): %s: %s",
                REPORTS_ROOT_NAME,
                rel,
                type(exc).__name__,
                str(exc),
                exc_info=True,
            )
            # POLICY (R2): the GENERIC arm's envelope is TYPE-ONLY;
            # the TYPED arm echoes its fence-authored literal, ONLY
            # because every _FenceAuthorityError message is a static
            # literal: KEEP EVERY RAISE-SITE MESSAGE A STATIC LITERAL;
            # never interpolate an exception into the RAISE-SITE MESSAGE.
            return _error(
                "the interactive-page fence could not be evaluated "
                f"({exc}) — a possibly-registered interactive page "
                "cannot be ruled out. Nothing was written and no "
                "passcode was minted."
            )
        except Exception as exc:  # noqa: BLE001 — reported, never raised
            logger.warning(
                "[view_write] the interactive path lookup raised for "
                "(%s, %s): %s: %s",
                REPORTS_ROOT_NAME,
                rel,
                type(exc).__name__,
                str(exc),
                exc_info=True,
            )
            # POLICY (R2): see above — envelope is TYPE-ONLY; the full
            # cause lives in the WARNING log; only the exception TYPE is
            # interpolated here, never str(exc) beyond it.
            return _error(
                "the interactive-page fence could not be evaluated "
                "because the path lookup raised "
                f"({type(exc).__name__}) — a possibly-registered "
                "interactive page cannot be ruled out. Nothing was "
                "written and no passcode was minted."
            )
        if interactive_view_id is not None:
            return _error(
                f"{rel} is a registered interactive Q&A page "
                f"(view id {interactive_view_id}) — the generic HTML "
                f"writer may not create or overwrite it. Re-publish "
                f"the interactive page with view_qa_publish, or rotate "
                f"its write token with view_qa_rotate_token. Nothing "
                f"was written and no passcode was minted."
            )

        # ── 6. size cap (write time) ─────────────────────────────
        # A page that cannot be served must NEVER be written.
        payload = html.encode("utf-8")
        size = len(payload)
        if size > MAX_SERVED_BYTES:
            return _error(
                f"page is {size} bytes — the served-page cap is 32 MiB "
                f"({MAX_SERVED_BYTES} bytes); nothing was written"
            )

        # ── 7. existing page ─────────────────────────────────────
        existed = target.exists()
        if existed and not overwrite:
            return _error(
                f"{rel} already exists — pass overwrite=True to replace it"
            )

        # ── 8. atomic + durable write ────────────────────────────
        # ── THE ORDERING INVARIANT ──────────────────────────────
        # The write happens FIRST and the passcode mint happens
        # SECOND (step 9). That order is the guarantee that a FAILED
        # write can never orphan a passcode row: the mint is only
        # reachable once the write returned successfully, so a write
        # failure leaves NO row behind (pinned by the ordering test
        # in the phase-3 suite). The residual — a mint that fails
        # AFTER a successful write — is handled below: a page THIS
        # call created is removed, an OVERWRITE of a pre-existing page
        # is left alone (its pre-existing row remains).
        #
        # Same-directory temp file (a /tmp temp ⇒ EXDEV on replace),
        # flush + fsync BEFORE the rename (os.replace is atomic w.r.t.
        # the NAMESPACE, not durability), temp unlinked in a finally.
        try:
            parent = target.parent
            parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd, tmp_name = tempfile.mkstemp(
                dir=str(parent), prefix=".view_write-", suffix=".tmp"
            )
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp_name, target)
            finally:
                try:
                    os.unlink(tmp_name)
                except FileNotFoundError:
                    pass
                except OSError:
                    logger.warning(
                        "[view_write] could not unlink temp file %s",
                        tmp_name,
                    )
        except OSError as exc:
            logger.warning("[view_write] write failed: %s", exc)
            return _error(
                f"could not write the page to the reports root "
                f"(filesystem error)"
            )

        # ── 9. passcode mint / refresh ───────────────────────────
        # The passcode service is SYNCHRONOUS (DB-backed) ⇒ in this
        # async body the call MUST be wrapped in ``to_thread`` —
        # exactly ONE crossing around the single sync call, never one
        # per field.
        #
        # The mint runs AFTER the write (the ORDERING INVARIANT
        # documented at step 8): a failed write never reaches this
        # point, so it can never orphan a row. Every failure HERE is
        # a mint failure on an ALREADY-written page — the residual
        # the invariant cannot cover on its own — so the page this
        # call CREATED is removed here (an overwrite of a
        # pre-existing page is left alone; its pre-existing row
        # remains).
        passcode_service = _resolve_passcode_service(manager)
        if passcode_service is None:
            _remove_unpublished_page(target, existed=existed)
            return _error(
                "view-passcode service not initialized "
                "(missing SYSTEM_ENCRYPTION_KEY or lifespan did not wire "
                "it; check daemon logs). The page was written but is NOT "
                "published."
            )
        actor = caller_instance_id or None
        from daemon.services.view_passcode_service import (
            ViewPasscodeNotFoundError,
            ViewPasscodeRotationRequired,
        )

        try:
            if refresh:
                try:
                    result = await asyncio.to_thread(
                        passcode_service.refresh, REPORTS_ROOT_NAME, rel, actor
                    )
                except ViewPasscodeNotFoundError:
                    # Lazy-mint posture: ``refresh`` on a path that was
                    # never minted has no row to bump. Mint it (the
                    # fresh link IS the recovery), so a first call with
                    # refresh=True works in ONE call.
                    result = await asyncio.to_thread(
                        passcode_service.mint, REPORTS_ROOT_NAME, rel, actor
                    )
            else:
                result = await asyncio.to_thread(
                    passcode_service.mint, REPORTS_ROOT_NAME, rel, actor
                )
        except Exception as exc:
            if isinstance(exc, ViewPasscodeRotationRequired):
                _remove_unpublished_page(target, existed=existed)
                return _error(
                    "stored passcode ciphertext cannot be decrypted — the "
                    "SYSTEM_ENCRYPTION_KEY may have been rotated without "
                    "re-encrypting the live_view_passcodes table. The owner "
                    "should regenerate the passcode."
                )
            logger.warning("[view_write] passcode mint failed: %s", exc)
            _remove_unpublished_page(target, existed=existed)
            return _error(
                f"passcode service rejected the call: "
                f"{type(exc).__name__}"
            )

        # ── 10. URLs ─────────────────────────────────────────────
        public_url = service.build_public_url(REPORTS_ROOT_NAME, rel)
        if public_url is None:
            public_url = (
                f"{service.public_base()}{PUBLIC_NAMESPACE}/"
                f"{REPORTS_ROOT_NAME}/{rel}"
            )
        authenticated_url = service.build_url(REPORTS_ROOT_NAME, rel)
        if authenticated_url is None:
            authenticated_url = f"/views/{REPORTS_ROOT_NAME}/{rel}"
        # The link is shared AS RETURNED: the passcode rides as a URL
        # param so the reader is not prompted. build_public_url never
        # emits a query today ⇒ the first separator is ``?``; if a URL
        # ever already carried one, the param is appended with ``&``.
        public_url = (
            f"{public_url}{'&' if '?' in public_url else '?'}"
            f"passcode={result.passcode}"
        )

        # ── the return shape ─────────────────────────────────────
        # The first five lines are byte-compatible with ``view_link``'s
        # shape (same consumer contract, grep-able); the last three are
        # additions.
        locked_yes = "yes" if result.locked_status else "no"
        out = (
            f"Public URL: {public_url}\n"
            f"Passcode: {result.passcode}\n"
            f"Authenticated URL: {authenticated_url}\n"
            f"Generation: {result.generation}\n"
            f"Locked: {locked_yes}\n"
            f"Title: {title}\n"
            f"Bytes: {size}\n"
            f"Overwrote: {'yes' if existed else 'no'}"
        )
        if result.locked_status:
            out += (
                "\nHint: passcode is locked — call "
                "view_write(path=..., html=..., title=..., refresh=True) "
                "to regenerate."
            )
        if "<title" not in html:
            # Advisory only — the tool NEVER mutates the caller's
            # bytes (D9); the note just tells the agent the page has
            # no document title.
            out += (
                "\nNote: the document has no <title> element — the browser "
                "tab will show the URL. The bytes were written verbatim."
            )
        return out

    view_write._full_doc_ = """Publish an HTML page as a passcode-gated public link.

Writes ONE HTML document under the daemon-global ``reports`` live-view
root and returns the public URL + 6-char passcode in a SINGLE call. The
customer opens the public URL → zero-JS interstitial → enters the
passcode → sees the page. The served bytes are byte-for-byte the bytes
you passed in (the tool never wraps, mutates or sanitises them).

Args:
    path: Relative path under the ``reports`` root, e.g.
        ``2026-10-19/board.html``. ``.html`` is appended when the path
        carries no extension; any other extension is refused. The path
        must be RELATIVE — no leading ``/``, no ``..`` segments, no
        backslashes, no control characters. The path must also be
        CANONICAL — no ``//`` separators, no ``.`` segments, no
        trailing slashes; non-canonical forms are REFUSED.
    html: The full HTML document (UTF-8). Served byte-for-byte.
    title: Human label (1-200 chars). Echoed in the result — NOT
        persisted and NOT injected into the HTML.
    overwrite: Replace an existing page. Without it an existing path is
        an error and the original bytes stay intact. An overwrite does
        NOT bump the passcode generation: the URL stays stable. A path
        owned by a REGISTERED interactive Q&A page is REFUSED — the
        generic writer never creates and never overwrites it. The fence's
        AUTHORITY is the STRICT lookup (the service's
        find_view_by_path_strict, else the fence's own table read through
        the same engine); the lenient find_view_by_path is NEVER consulted.
        The fence is FAIL-CLOSED: the write PROCEEDS iff the authority
        SUCCESSFULLY and AFFIRMATIVELY reports no registered interactive
        view at the path. An absent interactive service, a raising resolver,
        a raising lookup, an unavailable authority, or an ambiguous answer
        also REFUSES the write.
    refresh: Bump the passcode generation — a NEW passcode, and every
        outstanding grant cookie is revoked. This is the lockout-
        recovery path (10 wrong attempts lock the row).

Returns:
    A stable labeled-line string::

        Public URL: /views/public/reports/2026-10-19/board.html?passcode=7KQ2ZM
        Passcode: 7KQ2ZM
        Authenticated URL: /views/reports/2026-10-19/board.html
        Generation: 1
        Locked: no
        Title: Q3 status board
        Bytes: 18422
        Overwrote: no

    The ``Public URL`` is shared AS RETURNED: it carries the passcode as
    a ``?passcode=`` URL param, so the reader is not prompted for the
    code; a link WITHOUT the param still shows the gate form. The
    ``Passcode`` line is kept separately, and the ``Authenticated URL``
    line carries NO param. The ``Authenticated URL`` line's base is
    ``live_views.authenticated_base_url`` (fallback:
    ``external_base_url``).

    The first five lines are byte-compatible with ``view_link``'s shape.
    A ``Hint:`` line is appended when the passcode is locked; a
    ``Note:`` line when the document carries no ``<title>``.

    Every rejection returns a typed ``"Error: ..."`` string — never a
    partial URL, never a crash. The typed envelopes are:
    service-not-wired · subsystem-disabled · reports-not-configured ·
    bad-path · bad-extension · non-canonical-path · too-large ·
    exists-without-overwrite · interactive-page-owned ·
    interactive-service-unavailable · fence-evaluation-failed ·
    write-IO-failure · passcode-service-missing · passcode-rejected.

Notes:
    * A page larger than the 32 MiB served-page cap is REFUSED before
      anything is written — a page that cannot be served is never
      written.
    * The write is ATOMIC and durable: a same-directory temp file,
      fsync, then rename. A reader never sees a torn page.
    * ``view_write`` is ARI-ONLY. The category is privileged, the
      allow-list is ari-only, and the tool body re-checks the calling
      agent — an unauthorized caller writes NOTHING and mints NO
      passcode row.

Previous model-facing description (preserved verbatim):

Writes ONE HTML document under the daemon-global ``reports``
root and returns the PUBLIC URL + the 6-char passcode in a
single call. The public URL is shared AS RETURNED: it carries
the passcode as a ``?passcode=`` URL param, so the reader is
not prompted for the code. A link WITHOUT the param still shows
the gate form. The ``Passcode`` line is kept separately, and
the ``Authenticated URL`` line carries NO param. The
``Authenticated URL`` line's base is
``live_views.authenticated_base_url`` (fallback:
``external_base_url``).

Args:
    path: Relative path under the ``reports`` root. ``.html`` is
        appended when the path carries no extension; any other
        extension is refused.
    html: The full HTML document. Served byte-for-byte — the
        tool never wraps, mutates or sanitises it.
    title: Human label (1-200 chars). Echoed only.
    overwrite: Replace an existing page. Without it, an
        existing path is an error and the original bytes stay.
    refresh: Bump the passcode generation — new code, outstanding
        grants revoked. The lockout-recovery path.

Returns:
    A stable labeled-line string: ``Public URL`` / ``Passcode``
    / ``Authenticated URL`` / ``Generation`` / ``Locked`` (the
    five ``view_link``-compatible lines) followed by ``Title`` /
    ``Bytes`` / ``Overwrote``. On any rejection, a typed
    ``"Error: ..."`` string — never a partial URL, never a
    crash.

"""
    view_write._slim_doc_target = True

    return [view_write]


__all__ = ["create_view_write_tools"]
