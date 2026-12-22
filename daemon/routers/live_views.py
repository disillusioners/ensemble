"""Live-view HTTP route family (Phase 1 + Phase 2 + Phase 3).

GET/HEAD ``/views/<root-name>/<relative-path>`` for any registered
root. The router is the **only** HTTP surface for the subsystem;
``view_link`` is the only agent-tool minting surface.

Phase 2 of live-view-passcode (this file, 2026-10-17) extends the
family with the public lane:

* GET/HEAD/POST ``/views/public/<root>/<rel>`` — the ONLY POST on
  the entire ``/views`` surface (the verify endpoint — same-URL
  form POST, architecture-recommendation.md D6:78).
* GET ``/views/public/assets/mermaid/mermaid.min.js`` — gate-free
  asset alias (architecture-recommendation.md D11:130).

The auth gate for the public lane is the daemon-side passcode +
cookie check; the canonical fronting (Envoy / oauth2-proxy /
in-house OIDC) exempts ``/views/public`` specifically so the
lane is reachable without credentials. Direct lane behavior is
unchanged (requirement 5 — byte-identical to pre-feature).

Order-of-registration is load-bearing: the router is mounted on
the daemon ``app`` (NOT on ``api_router``) at the ``/views`` prefix
so it is captured BEFORE the SPA catch-all at ``daemon/api.py:3111``
(Starlette first-match-wins). Mirrors the ``/livez`` and
``/readyz`` precedent (``daemon/api.py:3048``).

SECURITY MODEL (architect ruling, 2026-10-07; P2 addition
2026-10-17):

* Direct lane: GET/HEAD only — read-only. There are no POST /
  DELETE / LIST routes on ``/views/<root>/<rel>``. The whole
  family is the public-by-obscurity file-serving shape
  (``conventions.md``).
* Public lane (``/views/public/<root>/<rel>``): GET/HEAD/POST
  (POST exists ONLY on the verify path; the form action is
  the same URL — architecture-recommendation.md D6:78). One
  POST endpoint on the entire ``/views`` surface; the
  method-surface test (T2.11) pins the matrix.
* Uniform 404 envelope on every miss (unknown root, unknown path,
  traversal attempt, extension-not-allowed, torn sidecar) — the
  error code is identical, the body has no path or root
  information, and the log line keeps diagnostics on the server
  side.
* ``X-Content-Type-Options: nosniff`` on every response — the
  tmp-images precedent at
  ``daemon/routers/tmp_images.py:430``; the same browser-sniff
  risk exists for HTML / SVG / JS that an agent artifact could
  contain.
* No auth at the daemon. Edge guard is documented in
  ``docs/runbooks/live-views.md``.

Content-aware rendering (Phase 2, live here): ``.md`` files are
NOT served as a raw ``text/markdown`` blob — the router wraps them
in an HTML viewer page (pinned-CDN renderer + sanitizer + CSP
nonce) via ``render_markdown_wrapper``. Non-markdown content stays
a byte-for-byte passthrough.

Phase 3 — live-view mermaid rendering (this file's changes):

* ``.mmd`` / ``.mermaid`` requests WITHOUT ``?raw=1`` are wrapped
  in an HTML viewer page that loads the vendored mermaid.js
  asset (served from ``/views/assets/mermaid/mermaid.min.js``),
  initializes ``mermaid`` with ``securityLevel: 'strict'``, and
  renders the diagram client-side. The raw source is fetched via
  ``?raw=1`` — file content NEVER touches the wrapper HTML/JS
  string interpolation surface.

* ``?raw=1`` on ``.mmd`` / ``.mermaid`` returns the raw bytes
  with sane MIME (``text/plain; charset=utf-8``) — identical to
  the pre-Pinkage raw-serving behavior.

* ``.md`` files containing ``mermaid`` fenced code blocks now
  render those fences as actual diagrams (via the same vendored
  asset + ``mermaid.run``). The ``.md`` path WITHOUT mermaid
  fences keeps the existing CDN-marked wrapper byte-identical.

* The vendored asset lives at
  ``daemon/services/live_views/assets/mermaid/mermaid.min.js``
  (loaded via the canonical source-relative ``__file__``-based
  path so PyInstaller's data-files extraction keeps the file in
  place when the binary runs in ``_MEIPASS``). The asset endpoint
  at ``/views/assets/mermaid/mermaid.min.js`` is mounted on the
  same router and rides the same auth/OAuth-proxy gate (the path
  is under the ``/views`` prefix which the middleware in front
  of the daemon gates on — the gate is untouched by this change).

TOCTOU CONTAINMENT (REWORK 2026-10-07, M4): the service does a
``realpath``-based containment check + a stat-based size cap on
the resolved path. Between the service resolve and the router
read, a window exists where the final-component file could be
swapped for a symlink, or grown past the cap. The router
mitigates both with an fd-based read: ``os.open`` with
``O_NOFOLLOW`` (the symlink-swap attempt is rejected by the
open call, not by a post-read comparison) → ``os.fstat`` (the
cap is re-checked against the fstat, not the prior stat) →
``os.read`` (we read up to the fstat size, capping any
intervening growth). The same shape is used in
``daemon/routers/tmp_images.py`` for the sidecar-MIME
substrate.

TOCTOU RESIDUAL — media lane (ACCEPTED 2026-11-12, reviewer
APPROVE, documented not fixed): (a) the media pre-flight's
``O_NOFOLLOW`` fd is CLOSED before ``FileResponse`` re-stats and
re-opens the file BY PATH — without ``O_NOFOLLOW`` — so a
reopen window exists; the pre-flight's guarantees are the cap +
the 416 decision, not the streamed bytes' identity. (b) It is
NOT remotely exploitable in this threat model: reaching it
needs local write access inside a sub-millisecond window between
our ``close()`` and Starlette's ``stat()``/``open()``, and
intermediate-directory swaps are a pre-existing class shared
with every path-based reader on the daemon. (c) The principled
close is an fd-pinned ``FileResponse`` subclass (hand it the
already-open fd + ``stat_result`` so no path reopen happens) —
filed as its own follow-up, deliberately NOT done here. (d) The
NON-media lane is structurally immune: ``_fd_read`` reads from
ONE pinned ``O_NOFOLLOW`` fd end-to-end.

Size rationale (~3434 lines, refreshed 2026-11-13): this router is
the sole HTTP surface of the live-views subsystem; route-registration
order is load-bearing (mounted directly on ``app`` before the SPA
catch-all); gate, pages, and origin logic live beside the route family
to keep the security boundary cohesive. The file has crossed into the
>3000 band (refactor-flag band — the one-module justification above
is the standing rationale) and any future extraction would
preserve the unified registration order.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from typing import TYPE_CHECKING
from urllib.parse import unquote_plus, urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from daemon.config import DEFAULT_LIVE_VIEWS_MAX_MEDIA_BYTES
from daemon.services.live_view_qa_render import (
    # F1 (round-2 review of 2eff01759): the byte-level shell
    # discriminator is SINGLE-SOURCED in the services module (which
    # owns the string form) — the router imports it; the tool lane's
    # publish-side twin imports the SAME symbols. Re-exported here so
    # the discriminator's existing import sites (and tests) keep
    # their names.
    _SHELL_MARKER,
    _SHELL_MARKER_SNIFF_BYTES,
    _is_shell_page,
)

if TYPE_CHECKING:
    from daemon.auth.context import AuthContext
    from daemon.repositories.view_passcodes.models import LiveViewPasscode
    from daemon.services.live_views import LiveViewsService, ResolvedTarget
    from daemon.services.view_passcode_service import ViewPasscodeService

logger = logging.getLogger(__name__)


# Per-response hardening headers — mirrors the tmp-images set
# (``daemon/routers/tmp_images.py:419-432``) so HTML / SVG / JS
# served from a registered root cannot be MIME-sniffed to an
# XSS vector by a browser.
_HARDENING_HEADERS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "private, max-age=60",
}


# The daemon-managed ``reports`` root (ari-tools Phase 3) — the only
# root the sandbox CSP applies to.
_REPORTS_ROOT = "reports"

# The sandbox directive. It declares NO fetch restriction (no
# ``script-src`` / ``default-src``), so CDN scripts keep loading; what
# it changes is the document's ORIGIN (opaque ⇒ no host cookies, no
# ``localStorage``, no same-origin reads). ``allow-scripts`` keeps
# script execution ON.
_SANDBOX_CSP = "sandbox allow-scripts"


def _raw_lane_csp_headers(root_name: str) -> dict[str, str]:
    """Per-root CSP for the RAW lane (the ``reports`` root only).

    ``sandbox allow-scripts`` puts the document in an OPAQUE ORIGIN
    (HTML §7.1.5: the "sandboxed origin browsing context flag" is
    set, because ``allow-same-origin`` is absent) while leaving SCRIPT
    EXECUTION enabled (``allow-scripts`` ⇒ the "sandboxed scripts
    browsing context flag" is NOT set) and imposing NO CSP fetch
    restrictions (the header declares no ``script-src`` / ``default-src``
    ⇒ CDN chart.js / mermaid still load and run — CSP3 §6.3.2).

    THE RESIDUAL — what the directive still takes away, stated in full:
    SCRIPT EXECUTION stays ON (``allow-scripts`` ⇒ the "sandboxed
    scripts browsing context flag" is NOT set); the ORIGIN is OPAQUE
    (no ``allow-same-origin`` ⇒ the "sandboxed origin browsing
    context flag" IS set ⇒ no host cookies, no ``localStorage``, no
    same-origin reads); FORM SUBMISSION is BLOCKED (no
    ``allow-forms`` ⇒ the "sandboxed forms browsing context flag");
    and POPUPS are BLOCKED (no ``allow-popups`` ⇒ the "sandboxed
    auxiliary navigation browsing context flag" ⇒ ``window.open`` /
    ``target="_blank"`` are inert). The directive list is exactly
    ``sandbox allow-scripts`` — no other sandbox keyword is present.

    Scope: the ``reports`` root ONLY. Every other registered root keeps
    a byte-identical response (designer mockups, the markdown wrapper
    lane, …). The zero-JS board page is unaffected — it is not a raw
    file and keeps its strict CSP unchanged.
    """
    if root_name != _REPORTS_ROOT:
        return {}
    return {"Content-Security-Policy": _SANDBOX_CSP}


# ─────────────────────────────────────────────────────────────────
# The qa-app ASSET LANE (qna-angular-spa, R-ASSET-GATE / E9).
#
# The Angular SPA's build artifacts ride the EXISTING public catch-all
# from a READ-ONLY, sidecar-only root (``qa-app``, registered by
# ``daemon/standalone_public_lifespan.py``). Gate #3 of
# ``_public_resolve`` demands a passcode row for every
# ``(root, rel)``, and an injected asset root has none — so the lane
# needs a ROOT-KEYED EXEMPTION branch. The branch is deliberately
# narrow; every condition below is REFUSAL-ON-FAILURE and every
# failure collapses to the uniform 404:
#
#   1. the app IDENTIFIES as the public surface
#      (``app.state.public_surface_role``, set ONLY by the sidecar
#      factory — P2: ``config.yaml`` is shared with the main app, so
#      without the role gate one operator-declared conforming entry
#      would hand MAIN the same anonymous lane; absent ⇒ refuse);
#   2. the root name is EXACTLY ``qa-app`` (no prefix matching, no
#      second exempt name, no new path string — D1=S);
#   3. the CONFIGURED entry is ``read_only`` (R-ASSET-WRITABLE: a
#      writable root must never obtain an anonymous serve lane);
#   4. the CONFIGURED path is EXACTLY the release payload directory
#      (:func:`daemon.services.live_views.qa_app_asset_root_dir`);
#   5. the allow-list is declared AND free of every DOCUMENT-capable
#      type (``html``/``htm`` AND the wrapper-rendered ``md`` /
#      ``markdown`` / ``mmd`` / ``mermaid``) and of every MEDIA type
#      (P1: those serve paths run BEFORE the asset lane's lockdown
#      headers, so an exempt root must never be able to re-open a
#      document or streaming lane).
#
# The branch never reads cookies or the operator session, and POST is
# untouched (the verify handler's row lookup 404s for a row-less root).
# ─────────────────────────────────────────────────────────────────


def _qa_app_payload_dir():
    """The qa-app release payload dir (single-sourced in the service).

    Thin module-level indirection so the exemption predicate and the
    leak-proof unit tests read ONE derivation. Tests that need a real
    fixture directory monkeypatch THIS attribute (never the service
    helper) — the production value stays
    ``<BASE_DIR>/frontend/dist/frontend/browser/qa-app``.
    """
    from daemon.services.live_views import qa_app_asset_root_dir

    return qa_app_asset_root_dir()


#: Extensions whose presence in an exempt root's allow-list REFUSES the
#: exemption (P1, Phase-3 review). Beyond ``html``/``htm``: the serve
#: path renders ``.md`` / ``.markdown`` / ``.mmd`` / ``.mermaid`` as HTML
#: DOCUMENT wrappers (CDN-script CSP, sanitizer pipeline) and streams
#: MEDIA types with no document CSP at all — both on paths that run
#: BEFORE the asset lane's lockdown headers. An exempt root must never
#: be able to re-open a document lane.
_QA_APP_REFUSED_DOCUMENT_EXTENSIONS: frozenset[str] = frozenset(
    {"html", "htm", "md", "markdown", "mmd", "mermaid"}
)


def _is_exempt_asset_root(service, root_name: str, *, request=None) -> bool:
    """Return True iff ``root_name`` qualifies for the anonymous asset lane.

    ROOT-KEYED: only the literal ``qa-app`` name is considered, and only
    when the CONFIGURED entry passes all conditions documented above.
    Any doubt (missing service, missing entry, disabled root,
    non-filesystem type, unresolvable path, missing/None allow-list, a
    document-capable or media extension, a NON-sidecar app) is a
    REFUSAL — ``False``, which drops the request back onto gate #3 and
    its uniform 404.

    ROLE GATE (P2, Phase-3 review): the predicate is otherwise
    role-blind, and ``config.yaml`` is SHARED by the main app and the
    public-surface sidecar — one operator-declared conforming ``qa-app``
    entry would hand the MAIN app the same anonymous lane. The
    exemption therefore requires the app to identify itself as the
    public surface (``app.state.public_surface_role``, set ONLY by the
    sidecar app factory). When no ``request`` is available the gate
    CANNOT be evaluated and the answer is REFUSED (fail closed).

    SINGLE-EVALUATION (Phase-3 review): the result is memoised on
    ``request.state`` — a public GET evaluates the predicate once in
    ``_public_resolve`` and reuses it in ``_serve_resolved_target`` /
    ``_public_head`` instead of re-reading the config each time.

    ROOT-KEYED MEMO (S2): the memo is keyed by the ROOT NAME. The
    seam asks about ``qa-app`` (the asset lane) while the public lane
    asks about the SERVED root (``reports``); a single-slot memo would
    let the first answer shadow the second and silently refuse the
    qa-app check on every request.
    """
    if request is not None:
        memo = getattr(request.state, "qa_app_exempt_asset_root_by_root", None)
        if memo is None:
            memo = {}
            request.state.qa_app_exempt_asset_root_by_root = memo
        cached = memo.get(root_name)
        if cached is not None:
            return cached
    result = _compute_exempt_asset_root(service, root_name, request=request)
    if request is not None:
        memo = getattr(request.state, "qa_app_exempt_asset_root_by_root", None)
        if memo is None:
            memo = {}
            request.state.qa_app_exempt_asset_root_by_root = memo
        memo[root_name] = result
    return result


def _compute_exempt_asset_root(service, root_name: str, *, request) -> bool:
    """The uncached predicate body (see :func:`_is_exempt_asset_root`)."""
    from pathlib import Path

    from daemon.services.live_views import (
        QA_APP_ASSET_ROOT_NAME,
        is_media_extension,
        is_reserved_root_name,
    )

    # P2 role gate — fail closed when the app cannot prove it is the
    # public surface.
    if request is None:
        return False
    if not getattr(request.app.state, "public_surface_role", False):
        return False

    if service is None or root_name != QA_APP_ASSET_ROOT_NAME:
        return False
    if is_reserved_root_name(root_name):
        return False

    root_config = getattr(service, "root_config", None)
    if not callable(root_config):
        return False
    entry = root_config(root_name)
    if entry is None:
        return False
    if not getattr(entry, "enabled", False):
        return False
    if getattr(entry, "type", None) != "filesystem":
        return False
    if getattr(entry, "read_only", False) is not True:
        return False

    declared_path = getattr(entry, "path", None)
    if not declared_path:
        return False
    try:
        if Path(declared_path).resolve() != Path(_qa_app_payload_dir()).resolve():
            return False
    except OSError:  # pragma: no cover - unresolvable path is a refusal
        return False

    allowed = getattr(entry, "allowed_extensions", None)
    if not allowed:
        # ``None`` = NO extension gate ⇒ html would be servable; an
        # empty list is a misconfiguration. Both refuse.
        return False
    normalized = {str(ext).lstrip(".").lower() for ext in allowed}
    # P1 — document-capable types refuse the exemption outright.
    if normalized & _QA_APP_REFUSED_DOCUMENT_EXTENSIONS:
        return False
    # P1 — media types refuse it too: the media lane streams with no
    # document CSP and a Range/206 surface the asset lane never audits.
    if any(is_media_extension(ext) for ext in normalized):
        return False
    # S6 (round-2 review of 2eff01759) — the allow-list must be a
    # SUBSET of the closed build-artifact set (:data:
    # ``QA_APP_ASSET_EXTENSIONS``). The two refusal sets above are a
    # DENY-LIST: a FUTURE extension that is neither document-capable
    # nor media (``svg`` was nearly one) would grant an anonymous lane
    # the asset lockdown never audited. The closed set is the
    # ALLOW-SIDE the registry injects (``_ensure_qa_app_asset_root``);
    # an operator-widened list refuses the exemption and drops back
    # onto gate #3's uniform 404.
    from daemon.services.live_views import QA_APP_ASSET_EXTENSIONS

    if not normalized <= {str(ext).lower() for ext in QA_APP_ASSET_EXTENSIONS}:
        return False
    return True


#: OP1 — the content-hash basename shape (``outputHashing: all``):
#: ``<stem>-<hash>.<ext>`` with a hash segment of ≥8 alphanumerics.
#: IMMUTABLE is granted ONLY to names that match; everything else
#: revalidates (``no-cache`` + ETag). Biased deliberately: a missed
#: hash costs a revalidation (safe), a false ``immutable`` costs a
#: year-stale file (unsafe).
_HASHED_ASSET_BASENAME_RE = re.compile(
    r"-[A-Za-z0-9]{8,}\.[A-Za-z0-9]+$"
)


def _asset_lane_headers(rel_path: str) -> dict[str, str]:
    """Per-response headers for an EXEMPT asset (R-ASSET-PIN / C5 / OP1).

    The returned dict is merged AFTER :data:`_HARDENING_HEADERS` by
    every consumer, so ``Cache-Control`` here OVERRIDES the catch-all's
    ``private, max-age=60`` (the merge ORDER is the contract; pinned by
    a test).

    * a CONTENT-HASHED filename (``<stem>-<hash>.<ext>``, the shape
      ``outputHashing: all`` produces) →
      ``public, max-age=31536000, immutable`` — the URL changes with
      the bytes, so a year is safe;
    * EVERYTHING ELSE → ``no-cache`` + ETag. That includes the stable
      entry names (``entry.js`` / ``entry.css``, R-ASSET-PIN) AND the
      build's UNHASHED copied assets (``favicon.ico``, any
      ``media/<name>.<ext>`` without a hash): OP1 ruling — a redeploy
      that changes an unhashed file must never be stale for a year, so
      only names that PROVE their content version get ``immutable``.
      The freshness of the ``no-cache`` class rides the ETag added on
      the non-media serve path (and mirrored on HEAD).

    ``Content-Security-Policy: default-src 'none'`` is set EXPLICITLY:
    :func:`_raw_lane_csp_headers` returns ``{}`` for non-``reports``
    roots, and an asset document must never be a fetch or script
    surface of its own. ``X-Content-Type-Options`` already comes from
    the hardening set; no cookie is ever set on this lane.
    """
    from pathlib import PurePosixPath

    from daemon.services.live_views import QA_APP_STABLE_ENTRY_NAMES

    basename = PurePosixPath(rel_path).name
    if basename in QA_APP_STABLE_ENTRY_NAMES:
        cache_control = "no-cache"
    elif _HASHED_ASSET_BASENAME_RE.search(basename):
        cache_control = "public, max-age=31536000, immutable"
    else:
        # Unhashed build asset (favicon.ico, unhashed media/…): the
        # file's content is not proven by its name ⇒ revalidate.
        cache_control = "no-cache"
    return {
        "Cache-Control": cache_control,
        "Content-Security-Policy": "default-src 'none'",
    }


def _content_etag(data: bytes) -> str:
    """Return a strong ``ETag`` value for ``data`` (non-media lane).

    ``.js`` / ``.css`` / ``.woff2`` take the fd-read + plain ``Response``
    path, which historically carried NO validator — a ``no-cache`` entry
    would therefore be a full re-download on every load. The digest is
    computed over the bytes we are ABOUT to serve (the fd read), so the
    validator can never disagree with the body.
    """
    import hashlib

    return '"' + hashlib.sha256(data).hexdigest() + '"'


def _if_none_match_hit(request: Request, etag: str) -> bool:
    """Return True iff the request's ``If-None-Match`` covers ``etag``.

    Weak/strong comparison is deliberately simple (exact token or ``*``):
    the validator is content-derived and strong, so an exact match — or
    the wildcard — is the 304 case; anything else revalidates with 200.
    """
    header = request.headers.get("if-none-match")
    if not header:
        return False
    for candidate in header.split(","):
        token = candidate.strip()
        if token == "*":
            return True
        if token == etag:
            return True
        if token.startswith("W/") and token[2:].strip() == etag:
            return True
    return False


# ─────────────────────────────────────────────────────────────────
# The interactive (Q&A) page — its OWN per-page CSP.
#
# MEASURED MECHANISM (the reason this lane exists): the Q&A page
# is a FILE in the ``reports`` root, so the root-level CSP applies
# to it — ``sandbox allow-scripts`` makes the document OPAQUE-ORIGIN
# (no ``allow-same-origin``). Its own fetch of
# ``/views/public/interactive/<id>/state`` is therefore CROSS-ORIGIN
# with ``Origin: null`` ⇒ the browser preflights it ⇒ the app-wide
# CORSMiddleware answers 400 "Disallowed CORS origin" (no ACAO) ⇒
# the browser blocks it ⇒ the page shows "Failed to load state".
#
# THE FIX: the interactive page is served as a SAME-ORIGIN document
# whose posture is CSP-ONLY — the per-page CSP below carries NO
# ``sandbox`` directive (that IS the fix), so the document keeps its
# normal origin and its state fetch is same-origin. NO app-wide
# change (no middleware, no CORS, no config knob).
#
# The per-page CSP is nonce-gated: ONE fresh nonce per request,
# substituted into the SERVED COPY of the bytes (the file on disk is
# never rewritten). Every other page in the root keeps the ordinary
# root CSP byte-for-byte.
# ─────────────────────────────────────────────────────────────────

#: The placeholder the interactive page template emits. The router
#: substitutes it with the per-request nonce on the served copy
#: ONLY — the file on disk keeps the placeholder.
_CSP_NONCE_PLACEHOLDER = "__CSP_NONCE__"


# ─────────────────────────────────────────────────────────────────
# The Angular SPA SHELL's CSP (qna-angular-spa, D3b = N).
#
# The shell is the BAKED published page (D3 = T): the write token is
# already in its bytes at publish, so the serve path substitutes ONLY
# the per-request ``__CSP_NONCE__``. What the shell needs beyond the
# template policy is ``'self'`` in ``script-src`` / ``style-src``: the
# Angular bundle is not inline, it is a MODULE GRAPH of hashed chunks
# fetched lazily from the read-only ``qa-app`` asset root, and every
# lazy chunk load is authorised by ``'self'`` (the nonce covers only
# the inline bootstrap). ``connect-src`` collapses to ``'self'`` (the
# declared-origin widening of the template policy is redundant under
# same-origin), ``frame-src 'self'`` stays mandatory (the detail
# dialog iframes the owned detail document), and ``worker-src
# 'none'`` is honest: the shell loads no mermaid, so the ELK worker
# is never constructed.
#
# EXACT directive order is the pinned contract (a unit test compares
# this builder's output to the plan's §5.2 D3b literal).
# ─────────────────────────────────────────────────────────────────


def _shell_csp_value(nonce: str) -> str:
    """Build the SPA shell's ``Content-Security-Policy`` value (D3b = N).

    Applied ONLY on the PUBLIC interactive lane (the S2 seam); the
    direct lane keeps its pre-existing raw posture.
    """
    return (
        "default-src 'none'; "
        f"script-src 'self' 'nonce-{nonce}'; "
        f"style-src 'self' 'nonce-{nonce}'; "
        "img-src 'self' data:; "
        "font-src 'self' data:; "
        "connect-src 'self'; "
        "frame-src 'self'; "
        "worker-src 'none'; "
        "object-src 'none'; "
        "base-uri 'none'; "
        "form-action 'none'; "
        "frame-ancestors 'none'"
    )


# ─────────────────────────────────────────────────────────────────
# The SHELL MARKER discriminator (qna-angular-spa, D6 = 0).
#
# The Angular SPA shell is the BAKED published page (D3 = T) written
# into the `reports` root; the legacy template page lives at the same
# path shape. With no type column (D6 = 0), the ONLY discriminator is
# content: the shell renderer emits the exact marker below in <head>
# BEFORE any <script> (a publish-side renderer contract, pinned by the
# qa-app postbuild gate); the template renderer emits none.
#
# The serve-side check is CONTENT-LEVEL within the first 64 KiB of the
# served bytes: no <head> containment parse (a marker forged later in
# the file is a miss → template branch, fail-closed). `reports`-root
# write access is already the token-at-rest trust boundary (C9) — the
# marker only SELECTS which CSP applies, it grants nothing.
#
# SINGLE-SOURCED (F1, round-2 review of 2eff01759): the byte constant,
# the sniff window and the predicate live in
# ``daemon.services.live_view_qa_render`` (which already owns the
# string form) and are imported HERE — the router may depend on
# services, and the tool lane's publish-side twin
# (``tools/live_view_qa.py::_classify_view_for_rotate``, the S2
# successor of the deleted renderer-classifier) imports the
# SAME symbols so neither lane can drift.
# ─────────────────────────────────────────────────────────────────

#: The static notice served when a shell page's bundle is missing.
_SPA_UNAVAILABLE_NOTICE = (
    "<!doctype html>\n"
    '<html lang="en">\n'
    "<head>\n"
    '<meta charset="utf-8">\n'
    '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
    "<title>Q&amp;A unavailable</title>\n"
    "</head>\n"
    "<body>\n"
    "<main>\n"
    "<h1>Q&amp;A unavailable</h1>\n"
    "<p>The Q&amp;A application is not available on this deployment. "
    "Please contact the creator of this view.</p>\n"
    "</main>\n"
    "</body>\n"
    "</html>\n"
)


def _qa_app_bundle_available() -> bool:
    """True iff the stable SPA entry files exist in the qa-app payload.

    Keys on the R-ASSET-PIN stable entry names (``entry.js`` /
    ``entry.css``) rather than the build's hashed names: the published
    shell references the stable names, so their presence is exactly the
    condition under which the shell can boot.
    """
    from daemon.services.live_views import QA_APP_STABLE_ENTRY_NAMES

    try:
        base = _qa_app_payload_dir()
        return all((base / name).is_file() for name in QA_APP_STABLE_ENTRY_NAMES)
    except OSError:  # pragma: no cover - unresolvable path ⇒ unavailable
        return False


def _spa_unavailable_notice() -> Response:
    """The static "SPA unavailable" notice (t5) with its locked header set.

    Static HTML: no scripts, no inline style attributes ⇒ no nonce and
    no ``'unsafe-inline'`` are needed. HTTP 200 (the page exists; its
    application does not) with the architect-ruled header set
    (architecture-recommendation.md §3.6).
    """
    body = _SPA_UNAVAILABLE_NOTICE.encode("utf-8")
    return Response(
        content=body,
        media_type="text/html; charset=utf-8",
        status_code=200,
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": (
                "default-src 'none'; frame-ancestors 'none'; "
                "base-uri 'none'; form-action 'none'"
            ),
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cross-Origin-Opener-Policy": "same-origin",
            "Content-Length": str(len(body)),
        },
    )


def _legacy_view_unconvertible_notice() -> Response:
    """The typed notice for an unconvertible stored-template view (S2).

    ONE public code: ``legacy_view_unconvertible``. HTTP 200, static
    HTML, no scripts, no styles, no nonce. The discriminators (the
    reason, the view-id prefix) are LOG-ONLY. The body MUST NOT carry
    the shell-marker byte string (``_is_shell_page`` would then
    misclassify it on a re-read).
    """
    body = (
        "<!DOCTYPE html>\n"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="ensemble-qa-notice" content="legacy_view_unconvertible">'
        "<title>Q&amp;A page unavailable</title></head><body>"
        "<p>This Q&amp;A page cannot be shown in the current format. "
        "Your link and passcode are unchanged \u2014 ask the creator to "
        "re-share it.</p>"
        "</body></html>\n"
    ).encode("utf-8")
    return Response(
        content=body,
        media_type="text/html; charset=utf-8",
        status_code=200,
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": (
                "default-src 'none'; frame-ancestors 'none'; "
                "base-uri 'none'; form-action 'none'"
            ),
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cross-Origin-Opener-Policy": "same-origin",
            "Content-Length": str(len(body)),
            "X-Ensemble-QA-Notice": "legacy_view_unconvertible",
        },
    )


class _ConversionRefusal(Exception):
    """A conversion refusal: the reason is LOG-ONLY, never rendered."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


#: Rev 7 payload/DEPLOYMENT-class conversion refusals: properties of
#: the SHIPPED PAYLOAD (or its absence), never of the view. Each keeps
#: its SPECIFIC log-only reason (an operator can tell WHICH payload
#: failure occurred) but the RESPONSE is the static 'SPA unavailable'
#: notice — ``legacy_view_unconvertible`` is reserved for view-specific
#: failures only (parse_miss, parse_ambiguous, view_missing,
#: path_mismatch, verify_failed, get_view_failed, conversion_disabled).
_PAYLOAD_CLASS_REASONS: frozenset[str] = frozenset(
    {
        "shell_template_missing",
        "shell_payload_not_built",
        "shell_payload_pre_s2",
        "shell_payload_malformed",
    }
)


def _is_declared_views_origin(declared: object) -> bool:
    """Is ``declared`` a usable operator-declared views origin?

    TIER-1 OPERATOR DECLARATION ONLY (never request-derived). The
    shape: scheme http/https, a host, NO userinfo, NO path, NO query
    and NO fragment. Anything else is refused => the seam substitutes
    an EMPTY origin => the client-side link rule shows the message
    without a link (never a poisoned origin, never an open redirect).
    """
    if not isinstance(declared, str) or not declared.strip():
        return False
    try:
        from urllib.parse import urlsplit

        parts = urlsplit(declared.strip())
    except ValueError:
        return False
    if parts.scheme.lower() not in ("http", "https"):
        return False
    if not parts.netloc or "@" in parts.netloc:
        return False
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        return False
    return True


def _interactive_page_response(
    request: Request,
    file_bytes: bytes,
    content_type: str,
    rel_path: str,
    root_name: str,
) -> Response | None:
    """Serve an interactive (Q&A) page under its OWN per-page CSP (S2).

    The PUBLIC-lane taxonomy (S2-design D2.5):

    * **F4** non-interactive (another root / no service / lookup miss /
      raising lookup) => ``None`` => the ordinary root CSP.
    * **F1'** (PRIMARY shell path) marker PRESENT and the qa-app
      payload ON DISK => re-render from the CURRENT shipped template
      using the STORED bootstrap: parse -> ``get_view`` -> path check
      -> ``verify_token`` -> ``render_qa_shell_page``. (C3-e, Rev 7:
      the F1' OUTPUT always carries the boot guard, so on a surface
      that cannot load the bundle its entry.js-404 path yields exactly
      R2's message + link; the SURFACE half of the old conjunction
      governs ONLY the stored-bytes fallback.)
    * **F1** (safe fallback only) F1' failed => serve the STORED bytes
      ONLY if they carry the boot-guard marker or the surface can
      actually serve the qa-app bundle; otherwise F2. Never guard-less
      stored bytes on a surface that cannot load the bundle.
    * **F2** bundle MISSING (or this surface cannot serve it and the
      stored bytes cannot self-guard) => :func:`_spa_unavailable_notice`.
    * **F3** marker ABSENT => lazy conversion (the same F1' chain);
      VIEW-SPECIFIC failures (parse_miss, parse_ambiguous,
      view_missing, path_mismatch, verify_failed, get_view_failed,
      conversion_disabled) => the typed notice
      ``legacy_view_unconvertible``; PAYLOAD/DEPLOYMENT failures (the
      bundle missing on disk, the L4 ``shell_payload_*`` codes) => the
      static 'SPA unavailable' notice with the SPECIFIC log-only
      reason (Rev 7). There is NO template-bytes fallback.

    Bundle availability runs BEFORE F1' (N1, R2-BINDING): the DISK
    check (``_qa_app_bundle_available()``) gates the F1' re-render
    (there is nothing to re-render from without the payload); the
    SURFACE check (``_is_exempt_asset_root(..., "qa-app",
    request=request)``) governs ONLY the F1 stored-bytes fallback
    (C3-e, Rev 7).
    """
    if root_name != _REPORTS_ROOT:
        return None
    service = getattr(
        request.app.state, "live_view_interactive_service", None
    )
    if service is None:
        return None
    finder = getattr(service, "find_view_by_path", None)
    if finder is None:
        return None
    try:
        view = finder(root_name, rel_path)
    except Exception:  # noqa: BLE001
        logger.warning(
            "[LiveViews] interactive view lookup raised; serving the "
            "page with the ordinary root CSP (fail-closed)",
            exc_info=True,
        )
        return None
    if view is None:
        return None

    from daemon.services.live_view_qa_render import (
        _SHELL_BOOTSTRAP_RE,
        _ShellSubstitutionIncomplete,
        _finalize_shell_bytes,
        render_qa_shell_page,
    )
    from daemon.services.live_views import new_csp_nonce

    nonce = new_csp_nonce()
    view_prefix = (getattr(view, "id", "") or "")[:8]

    def _views_origin() -> str:
        """The operator-DECLARED origin, or "" (message-only) — SEC-N4.

        ``declared_external_base_url`` is a ``@property`` on
        ``LiveViewsService`` and ``_resolve_service`` may return
        ``None`` => ``""``. NEVER request-derived.
        """
        try:
            declared = getattr(
                _resolve_service(request), "declared_external_base_url", None
            )
        except Exception:  # noqa: BLE001
            return ""
        if not _is_declared_views_origin(declared):
            return ""
        from urllib.parse import urlsplit

        parts = urlsplit(declared.strip())
        return f"{parts.scheme.lower()}://{parts.netloc}"

    def _conversion_enabled() -> bool:
        """The RESOLVED config value (K1) — never ``os.environ`` directly.

        The settings ladder (DB override > env > yaml > default) is
        applied at BOOT into the config object; the seam reads that
        object, so a DB override beats an env var here. When the
        config is absent on this surface the registry default (TRUE,
        conversion ON) applies.
        """
        cfg = getattr(request.app.state, "config", None)
        if cfg is None:
            mgr = getattr(request.app.state, "manager", None)
            cfg = getattr(mgr, "config", None) if mgr is not None else None
        services = getattr(cfg, "services", None) if cfg is not None else None
        val = getattr(services, "legacy_qa_template_conversion_enabled", None)
        if val is None:
            return True
        return bool(val)

    bundle_on_disk = _qa_app_bundle_available()
    surface_can_serve_bundle = False
    if bundle_on_disk:
        try:
            surface_can_serve_bundle = bool(
                _is_exempt_asset_root(
                    _resolve_service(request), "qa-app", request=request
                )
            )
        except Exception:  # noqa: BLE001
            surface_can_serve_bundle = False

    def _shell_response(served: bytes) -> Response:
        """The ONE shell header set shared by F1', F1 and F3."""
        return Response(
            content=served,
            media_type=content_type,
            status_code=200,
            headers={
                **_HARDENING_HEADERS,
                "Cache-Control": "no-store",
                "Content-Security-Policy": _shell_csp_value(nonce),
                "Cross-Origin-Opener-Policy": "same-origin",
                "Referrer-Policy": "no-referrer",
                "Content-Length": str(len(served)),
            },
        )

    def _notice(reason: str) -> Response:
        """Log the LOG-ONLY reason (+ 8-char prefix) and return the notice."""
        logger.warning(
            "[LiveViews] QA conversion view=%s reason=%s", view_prefix, reason
        )
        return _legacy_view_unconvertible_notice()

    def _payload_notice(reason: str) -> Response:
        """The PAYLOAD/DEPLOYMENT class (Rev 7): the log-only reason
        records the SPECIFIC cause; the RESPONSE is the deployment
        notice — ``legacy_view_unconvertible`` is reserved for
        view-specific failures only.

        NO ``exc_info``: a traceback on this line may echo SQL bound
        values (D4-g) — the parameter is deliberately absent.
        """
        logger.warning(
            "[LiveViews] QA conversion view=%s reason=%s "
            "(payload/deployment class — serving the static 'SPA "
            "unavailable' notice)",
            view_prefix,
            reason,
        )
        return _spa_unavailable_notice()

    def _parse_bootstrap(raw: bytes):
        """The stored identity: shell bootstrap or legacy template pair.

        SHELL bytes: the ``ens-qa-bootstrap`` JSON block (SEC-N2: EXACT
        id value, standalone ``id=`` attribute). TEMPLATE bytes: the
        anchored ``const VIEW_ID = "...";`` / ``const TOKEN = "...";``
        pair (exactly ONE match; 0 => parse_miss, >1 => parse_ambiguous).
        """
        import json as _json

        match = _SHELL_BOOTSTRAP_RE.search(raw)
        if match is not None:
            try:
                data = _json.loads(match.group(1).decode("utf-8"))
            except Exception:  # noqa: BLE001
                raise _ConversionRefusal("parse_miss")
            if not isinstance(data, dict):
                raise _ConversionRefusal("parse_miss")
            view_id = data.get("view_id")
            token = data.get("token")
            if not isinstance(view_id, str) or not view_id:
                raise _ConversionRefusal("parse_miss")
            if not isinstance(token, str) or not token:
                raise _ConversionRefusal("parse_miss")
            return view_id, token
        from daemon.services.live_view_qa_render import _TEMPLATE_IDENTITY_RE

        matches = list(_TEMPLATE_IDENTITY_RE.finditer(raw))
        if len(matches) == 0:
            raise _ConversionRefusal("parse_miss")
        if len(matches) > 1:
            raise _ConversionRefusal("parse_ambiguous")
        found = matches[0]
        return found.group(1).decode("ascii"), found.group(2).decode("ascii")

    def _convert(raw: bytes):
        """The shared F1'/F3 chain; raises :class:`_ConversionRefusal`.

        Returns ``(served_bytes, verified_row)`` — the row is the one
        ``service.get_view`` returned for the EXTRACTED id, i.e. the
        row whose stored token was verified. The caller persists
        against THAT row only (C1-1): the path-lookup ``view`` may be a
        DIFFERENT row at the same path (no UNIQUE on ``(root_name,
        rel_path)`` — the C7 orphan pair), so keying the persist on it
        would flag the wrong row and leave the live row unconverted.
        """
        view_id, token = _parse_bootstrap(raw)
        try:
            row = service.get_view(view_id)
        except Exception:  # noqa: BLE001
            raise _ConversionRefusal("get_view_failed")
        if row is None:
            raise _ConversionRefusal("view_missing")
        if getattr(row, "root_name", None) != root_name or getattr(
            row, "rel_path", None
        ) != rel_path:
            raise _ConversionRefusal("path_mismatch")
        try:
            verified = bool(service.verify_token(view_id, token))
        except Exception:  # noqa: BLE001
            verified = False
        if not verified:
            raise _ConversionRefusal("verify_failed")
        try:
            template = (_qa_app_payload_dir() / "index.html").read_text(
                encoding="utf-8"
            )
        except Exception:  # noqa: BLE001
            raise _ConversionRefusal("shell_template_missing")
        try:
            shell = render_qa_shell_page(
                template, view_id=view_id, write_token=token
            )
        except ValueError as exc:
            message = str(exc)
            for code in (
                "shell_payload_not_built",
                "shell_payload_pre_s2",
                "shell_payload_malformed",
            ):
                if message.startswith(code):
                    raise _ConversionRefusal(code)
            raise _ConversionRefusal("shell_template_missing")
        except Exception:  # noqa: BLE001
            raise _ConversionRefusal("shell_template_missing")
        try:
            served = _finalize_shell_bytes(
                shell.encode("utf-8"), nonce, _views_origin()
            )
        except _ShellSubstitutionIncomplete:
            raise _ConversionRefusal("shell_payload_malformed")
        except Exception:  # noqa: BLE001
            raise _ConversionRefusal("shell_payload_malformed")
        return served, row

    marker_present = _is_shell_page(file_bytes)

    if marker_present:
        # ── F1' PRIMARY: the payload check ran BEFORE this ──────────
        # C3-e (Rev 7): F1' runs whenever the PAYLOAD IS ON DISK — its
        # output ALWAYS carries the boot guard, so on a surface that
        # cannot load the bundle the entry.js-404 path yields exactly
        # R2's message + link. The SURFACE half governs ONLY the
        # stored-bytes fallback below.
        if bundle_on_disk:
            try:
                served, _verified_row = _convert(file_bytes)
            except _ConversionRefusal as refusal:
                logger.warning(
                    "[LiveViews] F1' failed view=%s reason=%s",
                    view_prefix,
                    refusal.reason,
                )
            except Exception as exc:  # noqa: BLE001
                # A non-refusal escape from the conversion chain is a
                # RENDER/payload concern, not a parse miss (sweep: the
                # old label was wrong). R1/W1 conservative, uniform with
                # the persist path and the F3 handler below: NO
                # traceback rides a serve-path log line (exception TYPE
                # ONLY).
                logger.warning(
                    "[LiveViews] F1' failed view=%s reason=render_error "
                    "exc=%s",
                    view_prefix,
                    type(exc).__name__,
                )
            else:
                # A marker-present page is already shell-rendered: no
                # renderer persist.
                return _shell_response(served)
        # ── F1 safe fallback ────────────────────────────────────────
        # The stored bytes are served ONLY when they carry the boot
        # guard (the page can render its own fallback) or the surface
        # can actually load the bundle. NEVER guard-less stored bytes
        # on a surface that cannot load the bundle (the black page R2
        # forbids).
        if (b"data-ens-boot-guard" in file_bytes) or surface_can_serve_bundle:
            try:
                served = _finalize_shell_bytes(
                    file_bytes, nonce, _views_origin(), strict=False
                )
                return _shell_response(served)
            except Exception:  # noqa: BLE001
                # The STORED bytes failed finalization — a payload-class
                # failure (Rev 7), NOT a surface problem: falling into
                # F2 would log the MISATTRIBUTED "surface cannot serve
                # the qa-app bundle" reason. Route to the payload
                # notice — the SAME unavailable response, the truthful
                # log-only reason. (NO exc_info here: D4-g.)
                return _payload_notice("shell_payload_malformed")
        # ── F2: the surface cannot render this page ────────────────
        # The bundle is missing from disk, OR it is on disk but this
        # surface cannot fetch it (the www case: the payload exists,
        # entry.js 404s). Either way the static notice is the answer —
        # never the guard-less stored bytes.
        if not bundle_on_disk:
            logger.error(
                "[LiveViews] SPA shell published at reports/%s but the "
                "qa-app bundle is MISSING from %s — serving the static "
                "'SPA unavailable' notice (never the template renderer)",
                rel_path,
                _qa_app_payload_dir(),
            )
        else:
            logger.warning(
                "[LiveViews] SPA shell published at reports/%s but this "
                "surface cannot serve the qa-app bundle — serving the "
                "static 'SPA unavailable' notice (never the guard-less "
                "stored bytes)",
                rel_path,
            )
        return _spa_unavailable_notice()

    # ── F3: marker ABSENT => lazy conversion ────────────────────────
    if not _conversion_enabled():
        return _notice("conversion_disabled")
    if not bundle_on_disk:
        # Payload/deployment class (Rev 7): the bundle missing on disk
        # is a property of the DEPLOYMENT, not of the view. The
        # log-only reason STAYS ``shell_template_missing`` so an
        # operator can still tell WHICH payload failure occurred; the
        # response is the deployment notice.
        return _payload_notice("shell_template_missing")
    try:
        served, verified_row = _convert(file_bytes)
    except _ConversionRefusal as refusal:
        if refusal.reason in _PAYLOAD_CLASS_REASONS:
            return _payload_notice(refusal.reason)
        return _notice(refusal.reason)
    except Exception as exc:  # noqa: BLE001
        # A non-refusal escape from the conversion chain is a
        # RENDER/payload concern (every view-specific failure inside
        # ``_convert`` is already caught and mapped) — payload class.
        # R1/W1 conservative, uniform with the persist path below: NO
        # traceback rides a serve-path log line (exception TYPE ONLY).
        logger.warning(
            "[LiveViews] QA conversion view=%s reason=render_error "
            "(payload/deployment class exc=%s — serving the static "
            "'SPA unavailable' notice)",
            view_prefix,
            type(exc).__name__,
        )
        return _spa_unavailable_notice()
    response = _shell_response(served)
    # ── Persist AFTER the Response is built (R3/R4) ────────────────
    # C1-1: the persist keys on the ID-BOUND row ``_convert`` VERIFIED
    # (the identity extracted from the stored bytes) — NEVER on the
    # path-lookup row: two rows at one path are legal (no UNIQUE on
    # ``(root_name, rel_path)``; the C7 orphan pair), so keying on the
    # path row would flag the wrong row and leave the live row
    # unconverted (its rotate frozen, the orphan rotatable).
    persist_prefix = (getattr(verified_row, "id", "") or "")[:8] or view_prefix
    try:
        converted = getattr(service, "mark_lazy_converted", None)
        pending = getattr(service, "mark_lazy_pending", None)
        if converted is not None and pending is not None and verified_row is not None:
            if getattr(verified_row, "renderer", None) == "shell":
                pass
            else:
                idle = False
                try:
                    idle = bool(service.is_view_idle(verified_row))
                except Exception:  # noqa: BLE001
                    idle = False
                if idle:
                    converted(getattr(verified_row, "id", ""))
                else:
                    pending(getattr(verified_row, "id", ""))
    except Exception as exc:  # noqa: BLE001
        # R1/W1 conservative: log the exception TYPE ONLY — a traceback
        # here may echo SQL bound values.
        logger.warning(
            "lazy-conversion persist failed view=%s exc=%s",
            persist_prefix,
            type(exc).__name__,
        )
    return response


# Asset-endpoint response headers: the shared hardening set plus
# a lock-down document CSP of ``default-src 'none'``. The bundle
# is consumed via ``<script src=...>`` (fetch, not navigation) —
# but if a browser ever renders the URL as a top-level document
# (direct navigation, hotlink into an <iframe>), the CSP strips
# it of every capability: no scripts, no frames, no forms, no
# connections. Defense in depth only; it does not affect the
# legitimate ``<script>`` consumption path and rides on the 200,
# 304, and 500 asset responses alike.
_ASSET_HEADERS: dict[str, str] = {
    **_HARDENING_HEADERS,
    "Content-Security-Policy": "default-src 'none'",
}


# Mermaid asset endpoint metadata. The single-file IIFE bundle
# at ``daemon/services/live_views/assets/mermaid/mermaid.min.js``
# is served at ``/views/assets/mermaid/mermaid.min.js``. The
# path is hard-coded so the wrapper template can render a
# stable ``<script src=…>`` URL across wrapper types
# (``.mmd``/``.mermaid`` wrapper AND ``.md`` mermaid-fence
# wrapper). The route shape lives in ``build_router`` below.
_MERMAID_ASSET_URL_PATH = "/assets/mermaid/mermaid.min.js"

#: Mermaid-asset CORS (qna-angular-spa ruling (a) — BINDING).
#: The SANDBOXED detail frame is an OPAQUE origin: its fetch of the
#: mermaid asset sends ``Origin: null`` and the browser applies the
#: CORS check even though the URL is same-origin with the daemon.
#: The sanctioned response is the WIDEST-POSSIBLE response for an
#: UN-CREDENTIALED request — the literal ``*``, with NO
#: ``Access-Control-Allow-Credentials``, NO Origin echo and NO
#: ``Vary: Origin`` (``*`` is already every origin; echoing or
#: varying would add a per-origin cache axis for nothing). Scoped
#: ONLY to the two mermaid asset routes (both are the SAME vendored
#: bytes); every other ``/views/**`` response stays CORS-free.
#:
#: Merged AFTER :data:`_ASSET_HEADERS` by every consumer below —
#: the merge order is the contract (same discipline as the asset
#: lane's cache headers).
_MERMAID_CORS_HEADERS: dict[str, str] = {
    "Access-Control-Allow-Origin": "*",
}


def _render_markdown_response(
    file_bytes: bytes, rel_path: str, nonce: str | None = None
) -> Response:
    """Render a ``.md`` file as the HTML wrapper page.

    Phase 2 of the live-view subsystem: instead of serving the
    raw markdown as ``text/markdown`` (which browsers render as
    raw text and which never shows up as a rendered page), the
    router wraps the markdown in an HTML viewer page that loads
    a pinned-version CDN markdown renderer (``marked``) and a
    sanitizer (``DOMPurify``) with strict SRI + CSP. The
    wrapper degrades gracefully to readable raw text when JS
    is off / CDN is unreachable — the raw markdown lives in a
    ``<pre>`` in the page until the bootstrap rewrites it.

    The hardening headers (nosniff + cache-control) ride on the
    response alongside the CSP (which is built by the service-
    side ``render_markdown_wrapper`` to keep the template
    consistent with the service's other surface). The CSP
    blocks inline-script execution from any source other than
    the per-request nonced bootstrap — defense in depth with
    the SRI hashes on the CDN tags.

    The raw ``.html`` family (designer mockups, etc.) is NOT
    affected — they continue to be served with the basic
    ``_HARDENING_HEADERS`` set and no CSP, per the architect
    ruling that legitimate HTML may include scripts.
    """
    from daemon.services.live_views import (
        markdown_wrapper_uses_mermaid,
        render_markdown_wrapper,
        render_markdown_wrapper_with_mermaid,
    )

    # The file bytes were already size-capped (32 MiB) by
    # the service and re-capped at read time by ``_fd_read``
    # (``os.fstat`` → re-check). We pass them straight through
    # to the wrapper — utf-8 decode failure (rare; valid
    # markdown is text) collapses to a uniform response.
    try:
        markdown_text = file_bytes.decode("utf-8")
    except UnicodeDecodeError:
        # Fall back to a lossy decode so the wrapper still
        # renders something readable (the byte sequence
        # probably contains binary garbage — operator can
        # spot the issue from the daemon log).
        markdown_text = file_bytes.decode("utf-8", errors="replace")

    # Phase 3: when the markdown contains ``mermaid`` fenced
    # code blocks, ship the mermaid-aware variant (loads the
    # vendored mermaid asset + bootstraps ``mermaid.run``
    # after DOMPurify). When the markdown has NO mermaid
    # fences, ship the original CDN-marked variant BYTE-
    # IDENTICAL to the pre-Pinkage render (no CSP change, no
    # SRI change, no vendored asset fetch on the client).
    if markdown_wrapper_uses_mermaid(markdown_text):
        body, headers = render_markdown_wrapper_with_mermaid(
            rel_path=rel_path,
            markdown_text=markdown_text,
            nonce=nonce,
        )
    else:
        body, headers = render_markdown_wrapper(
            rel_path=rel_path, markdown_text=markdown_text, nonce=nonce
        )
    return Response(
        content=body,
        media_type="text/html; charset=utf-8",
        status_code=200,
        headers={
            **headers,
            "Content-Length": str(len(body.encode("utf-8"))),
        },
    )


def _render_mermaid_response(
    rel_path: str, nonce: str | None = None, *, public: bool = False
) -> Response:
    """Render the ``.mmd`` / ``.mermaid`` wrapper page.

    The wrapper fetches the raw source from the SAME URL +
    ``?raw=1`` (so the file's content never enters the
    HTML/JS string interpolation surface). The vendored
    mermaid.js asset is loaded via a stable
    ``/views/assets/mermaid/mermaid.min.js`` URL (or the
    public-lane mirror ``/views/public/assets/...`` when
    ``public=True``; T2.10) with the SRI hash pinned.

    Returns the wrapper HTML response (text/html) with the
    mermaid-strict CSP (NO CDN script-src, NO unsafe-inline
    for scripts) and the standard hardening headers. The
    raw source file is NOT opened here — the wrapper does
    that itself via the ``?raw=1`` URL the wrapper carries.
    """
    from daemon.services.live_views import render_mermaid_wrapper

    body, headers = render_mermaid_wrapper(
        rel_path=rel_path, nonce=nonce, public=public
    )
    return Response(
        content=body,
        media_type="text/html; charset=utf-8",
        status_code=200,
        headers={
            **headers,
            "Content-Length": str(len(body.encode("utf-8"))),
        },
    )


def _render_mermaid_wrapper_body(
    rel_path: str, nonce: str | None = None, *, public: bool = False
) -> bytes:
    """Return the wrapper HTML bytes for HEAD Content-Length measurement.

    The HEAD handler must report a Content-Length that
    matches the GET body — the wrapper page size is a
    function of the rel_path (not the file bytes), so the
    HEAD path can render the wrapper independently of any
    file read. This mirrors the existing MD path's HEAD
    contract.
    """
    from daemon.services.live_views import render_mermaid_wrapper

    body, _headers = render_mermaid_wrapper(
        rel_path=rel_path, nonce=nonce, public=public
    )
    return body.encode("utf-8")


def _wants_raw_query(request: Request) -> bool:
    """Return True iff the inbound request asks for raw bytes.

    The router IS the canonical ``raw`` param handler — there is
    no service-level ``wants_raw_query``. Semantics are
    presence-based and pinned by tests: ANY non-empty value
    counts as raw (``?raw=1``, ``?raw=0``, ``?raw=TRUE`` all
    return raw bytes — clients are not trusted to send a
    canonical ``1``), while the parameter absent OR empty
    (``?raw=``) returns the wrapper page.
    """
    raw = request.query_params.get("raw")
    return raw is not None and raw != ""


def _etag_matches(if_none_match: str | None, etag: str) -> bool:
    """Evaluate ``If-None-Match`` against our strong ETag (RFC 7232).

    ``*`` matches any current representation. Otherwise the
    header is a comma-separated candidate list; each candidate
    may carry a ``W/`` weakness prefix (we serve a strong ETag —
    a weak candidate still compares equal on its opaque value,
    which is the comparison browsers actually perform) and is
    quote-stripped before the exact match. No header → no match
    (full 200 response).
    """
    if not if_none_match:
        return False
    if if_none_match.strip() == "*":
        return True
    ours = etag.strip('"')
    for candidate in if_none_match.split(","):
        candidate = candidate.strip()
        if candidate[:2] in ("W/", "w/"):
            candidate = candidate[2:]
        if candidate.strip('"') == ours:
            return True
    return False


def _serve_mermaid_asset(request: Request) -> Response:
    """Return the vendored ``mermaid.min.js`` bytes with JS content-type.

    W2+W3 (fix pack 2026-10-17): the asset record is resolved via
    the memoised :func:`_vendored_mermaid_asset` loader — bytes
    are read ONCE and hashed ONCE per ``(st_mtime_ns, st_size)``
    file version instead of on every request (the prior shape
    re-read + re-hashed the ~5.2 MiB bundle twice per request).
    The response carries a STRONG ``ETag`` derived from that
    single hash pass; a request whose ``If-None-Match`` matches
    gets ``304 Not Modified`` (both GET and HEAD) so repeat
    browsers skip the 5.2 MiB body — that revalidation, not an
    ``immutable``/long ``max-age`` (the URL carries no version
    segment, so a re-vendor must not strand browsers), is the
    caching mechanism. Fail-closed posture unchanged: a missing
    or hash-mismatched asset returns the 500 envelope rather
    than serving a different script.
    """
    from daemon.services.live_views import (
        _MERMAID_ASSET_PUBLIC_MIME,
        _vendored_mermaid_asset,
    )

    try:
        record = _vendored_mermaid_asset()
    except (FileNotFoundError, RuntimeError) as exc:
        # Asset missing or hash mismatch — fail closed with a
        # 500 envelope. The wrapper page's bootstrap script
        # treats a non-200 asset fetch as a render failure
        # (graceful degradation shows the raw text); an
        # operator-facing 500 here is preferable to a
        # silently-empty asset response.
        logger.error(
            "[LiveViews] vendored mermaid asset unavailable: %s",
            exc,
        )
        return JSONResponse(
            status_code=500,
            content={"error": "asset unavailable"},
            headers={
                **_ASSET_HEADERS,
                **_MERMAID_CORS_HEADERS,
            },
        )
    if _etag_matches(request.headers.get("if-none-match"), record.etag):
        return Response(
            status_code=304,
            headers={
                **_ASSET_HEADERS,
                **_MERMAID_CORS_HEADERS,
                "ETag": record.etag,
            },
        )
    return Response(
        content=record.data,
        media_type=_MERMAID_ASSET_PUBLIC_MIME,
        status_code=200,
        headers={
            **_ASSET_HEADERS,
            **_MERMAID_CORS_HEADERS,
            "ETag": record.etag,
            "Content-Length": str(len(record.data)),
        },
    )


def _fd_read(path: "os.PathLike[str] | str", max_bytes: int) -> bytes | None:
    """Read ``path`` via ``os.open`` + ``O_NOFOLLOW`` + ``os.fstat``.

    REWORK 2026-10-07 (M4): the prior ``Path.read_bytes()`` form
    opened the file a SECOND time, after the service had already
    resolved + stat'd it. The window between the two opens was
    the TOCTOU race:

    * final-component symlink swap — the service's
      ``realpath`` containment check at ``live_views.py:527-534``
      ran against the ORIGINAL (regular-file) path; a swap
      immediately before the second open turns the file into a
      symlink, and ``read_bytes`` would follow it.
    * size-cap race — a file that grew past the cap between the
      service's stat and the second open would be served at
      the new (over-cap) size.

    The fd-based form closes both:

    * ``O_NOFOLLOW`` refuses to follow a final-component
      symlink at OPEN time (kernel-level); the open fails
      with ``ELOOP`` and we return ``None`` (uniform 404).
    * ``fstat`` after open reports the CURRENT size; we
      re-check against the cap and read up to that
      (capped) size — any intervening growth above the
      fstat is truncated to the cap, not served.

    Returns ``None`` on any open / fstat / over-cap / read
    error. The router collapses ``None`` to the uniform
    404 — never a stack trace, never a FULL-path log line
    at WARNING (the over-cap WARNING below intentionally
    logs the basename only). The same shape is used in
    ``daemon/routers/tmp_images.py`` for the sidecar-MIME
    substrate.
    """
    try:
        # ``O_NOFOLLOW`` is the load-bearing flag. A symlink
        # final component triggers ``ELOOP`` here, not at a
        # post-read check.
        fd = os.open(
            os.fspath(path),
            os.O_RDONLY | os.O_NOFOLLOW,
        )
    except OSError:
        return None
    try:
        try:
            st = os.fstat(fd)
        except OSError:
            return None
        size = st.st_size
        if size > max_bytes:
            # BASENAME only — the surrounding docstring forbids
            # path-disclosure log lines; the service-layer
            # WARNING at ``_resolve_under_root`` already carries
            # root/rel/size/cap for correlation.
            logger.warning(
                "[LiveViews] read-time over-cap: path=%s size=%d cap=%d",
                os.path.basename(os.fspath(path)),
                size,
                max_bytes,
            )
            return None
        # Read in a loop until we have ``size`` bytes or hit
        # EOF (``b""``). Single-shot ``os.read(fd, size)`` is
        # not guaranteed to return the full file on every
        # kernel / fs — short reads DO happen (large files,
        # pipes, some network filesystems), and returning
        # truncated bytes would silently ship a 404-corrupt
        # file to the browser. The cap is ``size`` itself
        # (the fstat-confirmed current size), so an
        # intervening growth above the cap never escapes;
        # the loop terminates either at EOF (clean) or
        # after reading exactly ``size`` bytes (cap).
        try:
            chunks: list[bytes] = []
            remaining = size
            while remaining > 0:
                buf = os.read(fd, remaining)
                if not buf:
                    # EOF before we hit ``size`` — the file
                    # was truncated under us (rare; only
                    # possible when another writer is
                    # racing). Return what we have; the
                    # router treats ``None`` as the only
                    # hard-fail signal and a short read
                    # is still bytes the caller can serve.
                    break
                chunks.append(buf)
                remaining -= len(buf)
            return b"".join(chunks)
        except OSError:
            return None
    finally:
        try:
            os.close(fd)
        except OSError:
            pass


# One ``Range`` part, byte-unit form: ``<start>-<end>``, ``<start>-``,
# ``-<suffix>``. Anything else is NOT ours to interpret — the media
# pre-flight defers to Starlette (which answers 400 or ignores the
# part), so the router never guesses a range it cannot represent.
_RANGE_PART_PATTERN = re.compile(r"^(\d*)-(\d*)$")


#: ``Range`` unit prefix (RFC 7233 §2). Only ``bytes`` is
#: interpreted; the slice lengths in the pre-flight derive from
#: this constant.
_RANGE_UNIT_PREFIX = "bytes="


def _unsatisfiable_416(size: int) -> Response:
    """The RFC-7233 §4.4 unsatisfiable-range response.

    Note the ``bytes `` token in ``Content-Range``: Starlette's own
    ``RangeNotSatisfiable`` handler emits ``Content-Range: */<size>``
    (token omitted), which is why the media lane pre-empts the shapes
    it can prove unsatisfiable and answers them here instead.
    """
    return Response(
        status_code=416,
        headers={
            **_HARDENING_HEADERS,
            "Content-Range": f"bytes */{size}",
            "Content-Length": "0",
        },
        media_type="text/plain; charset=utf-8",
    )


def _media_preflight(
    request: Request,
    resolved: "ResolvedTarget",
    max_bytes: int,
) -> Response | None:
    """Pre-flight the media lane: TOCTOU open, size cap, 416.

    Runs BEFORE any byte is emitted and BEFORE ``FileResponse`` gets
    the request. Returns a ``Response`` when the request must be
    answered here (uniform 404, 413 over-cap, 416 unsatisfiable
    range); returns ``None`` when the caller should stream the file
    via ``FileResponse`` (which owns the 200 / 206 / 400 shapes).

    TOCTOU (REWORK 2026-10-07, M4): the file is opened with
    ``O_NOFOLLOW`` — a final-component symlink swap fails at OPEN
    time (``ELOOP``) — and ``fstat`` after the open reports the
    CURRENT size, which is the size both the cap check and the
    ``Content-Range`` are computed from. The fd is closed on every
    path.

    416 semantics (RFC 7233 §4.4): an unsatisfiable range MUST be
    answered with ``Content-Range: bytes */<complete-length>`` — note
    the ``bytes `` token. Starlette's own ``RangeNotSatisfiable``
    handler emits ``Content-Range: */<size>``, which OMITS that
    token; that is why this pre-emption exists at all. It covers
    comma-separated MULTI-range requests as well as single-range
    ones, so an unsatisfiable part anywhere in the list gets the
    compliant header instead of falling through to Starlette.

    A part is skipped exactly as Starlette skips it when it is empty or
    a bare ``"-"`` (no positions). A part is UNSATISFIABLE when it is a
    zero/negative suffix (``-0``), a suffix longer than the file
    (``-<size+1>`` and beyond), or a start at or past EOF. Past-EOF is
    classified BEFORE reversed bounds: ``5000-3`` is both, and
    past-EOF is the stronger, provable classification (Starlette's own
    ``0 <= start < size`` guard runs before its ``start > end`` guard,
    so it also answers 416 — just without the ``bytes `` token).
    ONLY provably-unsatisfiable shapes are answered here: a reversed
    bound WITHIN range (``1023-3``, Starlette's
    ``MalformedRangeHeader`` 400), an unparsable part, or a
    non-``bytes`` unit returns ``None`` so Starlette keeps its
    400 / ignore-part behaviour unchanged.
    """
    try:
        fd = os.open(
            os.fspath(resolved.on_disk_path),
            os.O_RDONLY | os.O_NOFOLLOW,
        )
    except OSError:
        return _uniform_404(request)
    try:
        try:
            st = os.fstat(fd)
        except OSError:
            return _uniform_404(request)
        size = st.st_size
        if size > max_bytes:
            return JSONResponse(
                status_code=413,
                content={
                    "error": "file too large",
                    "reason": "exceeds media serve cap",
                    "size_bytes": size,
                    "max_bytes": max_bytes,
                },
                headers=_HARDENING_HEADERS,
            )
        rng = request.headers.get("range")
        if rng is None:
            return None
        value = rng.strip()
        if value[:len(_RANGE_UNIT_PREFIX)].lower() != _RANGE_UNIT_PREFIX:
            # Non-bytes unit / no ``=`` — Starlette's 400 path.
            return None
        for part in value[len(_RANGE_UNIT_PREFIX):].split(","):
            part = part.strip()
            if not part or part == "-":
                # Mirror Starlette's ``_parse_ranges`` skip list: an
                # empty part and a bare ``-`` are IGNORED, not
                # unsatisfiable. 416ing them would answer a request
                # Starlette serves (``bytes=0-99,-`` → 206).
                continue
            match = _RANGE_PART_PATTERN.match(part)
            if match is None:
                # Not a byte-range part we can interpret — defer.
                return None
            first, last = match.group(1), match.group(2)
            if first == "":
                # Suffix form ``bytes=-N``: N must be positive, and
                # an over-long suffix (N > size) is unsatisfiable
                # too — Starlette rewrites it to ``start = size - N``
                # (negative), so ITS ``0 <= start`` 416 fires first
                # and omits the RFC-7233 ``bytes `` token. Strict
                # ``>``: ``bytes=-<size>`` means "the whole file".
                if int(last) <= 0 or int(last) > size:
                    return _unsatisfiable_416(size)
            elif int(first) >= size:
                # Start at or past EOF — provably unsatisfiable.
                # Classified BEFORE reversed bounds: a pair like
                # ``5000-3`` is BOTH reversed (``3 < 5000``) AND a
                # start past EOF, and past-EOF is the stronger,
                # provable classification (Starlette agrees on the
                # status — its own ``0 <= start < size`` guard runs
                # before its ``start > end`` guard — it just omits
                # the RFC-7233 ``bytes `` token).
                return _unsatisfiable_416(size)
            elif last != "" and int(last) < int(first):
                # Reversed WITHIN range — ``MalformedRangeHeader`` in
                # Starlette, its 400, not our 416.
                return None
        return None
    finally:
        try:
            os.close(fd)
        except OSError:
            pass


def _accept_wants_html(request: Request | None) -> bool:
    """True when this request explicitly accepts ``text/html``.

    The R3 discriminator for the JSON-native envelopes (uniform 404,
    origin-gate 403): an explicit ``text/html`` accept names a browser
    navigation, which gets the HTML page; every other accept —
    ``*/*``, ``application/json``, no header at all — keeps the JSON
    envelope byte-for-byte (programmatic consumers, including the
    mermaid wrapper's ``?raw=1`` fetch, are unchanged). ``request=None``
    (the historical no-argument shape used by non-navigation callers
    such as the ``/views/livez`` probe) is JSON.
    """
    from daemon.services.view_passcode_pages import wants_html

    if request is None:
        return False
    return wants_html(request.headers.get("accept"))


def _accept_wants_json_page(request: Request | None) -> bool:
    """True when an EXPLICIT ``application/json`` accept (and no html).

    The R3 discriminator for the HTML-native pages (429 rate-limit,
    locked notice): those stay HTML for browsers AND for the
    ``*/*`` shape every historical client sent — only an explicit
    API-client accept flips them to JSON (R4: anonymous-visible
    surface unchanged for the shapes the wild already exercises).
    """
    from daemon.services.view_passcode_pages import wants_json_page

    if request is None:
        return False
    return wants_json_page(request.headers.get("accept"))


def _uniform_404(request: Request | None = None) -> Response:
    """Return a uniform 404 — same body, same code, no path disclosure.

    Used for every miss (unknown root, traversal, not-found,
    extension-not-allowed, store-not-wired, subsystem-off). The
    body intentionally echoes nothing about which case fired;
    a probing client cannot distinguish "root exists but path
    missing" from "root disabled" from "traversal rejected".

    R3 (views-session-bypass 2026-11-08): Accept-aware. A request
    whose Accept explicitly includes ``text/html`` (a browser
    navigation to a stale / wrong / disabled link) gets the HTML
    404 page (:func:`render_not_found`) with the page-header set;
    EVERY other accept keeps the JSON envelope byte-for-byte —
    same status, same body, same ``_HARDENING_HEADERS``. No path
    disclosure in either shape.
    """
    if _accept_wants_html(request):
        from daemon.services.view_passcode_pages import (
            page_headers,
            render_not_found,
        )

        nonce = _public_csp_nonce()
        return Response(
            content=render_not_found(csp_nonce=nonce),
            status_code=404,
            headers=page_headers(csp_nonce=nonce),
        )
    return JSONResponse(
        status_code=404,
        content={"error": "view not found"},
        headers=_HARDENING_HEADERS,
    )


def _forbidden_response(request: Request) -> Response:
    """The origin-gate 403 — Accept-aware (R3, 2026-11-08).

    Browser navigations (Accept: text/html) get the HTML 403 page;
    programmatic consumers keep the historical JSON envelope
    byte-for-byte. Neither shape discloses the path, the Origin
    value, or which trust leg rejected.
    """
    if _accept_wants_html(request):
        from daemon.services.view_passcode_pages import (
            page_headers,
            render_forbidden,
        )

        nonce = _public_csp_nonce()
        return Response(
            content=render_forbidden(csp_nonce=nonce),
            status_code=403,
            headers=page_headers(csp_nonce=nonce),
        )
    return JSONResponse(
        status_code=403,
        content={"error": "forbidden"},
        headers=_HARDENING_HEADERS,
    )


def _public_csp_nonce() -> str:
    """Return a fresh CSP nonce for the public-lane pages.

    Wraps :func:`daemon.services.view_passcode_pages.new_csp_nonce`
    (the canonical source of truth — keeps the nonce contract
    in the pages module). Import is local to avoid a top-of-
    file import cycle in tests that mock the page module.
    """
    from daemon.services.view_passcode_pages import new_csp_nonce

    return new_csp_nonce()


def _clear_grant_cookie_header(path: str) -> str:
    """Build the ``Set-Cookie`` value that clears the grant cookie.

    T2.5 / D12 — the validation chain's failure contract is
    "interstitial + cookie clear" (architecture-recommendation.md
    D6:76: ``InvalidToken`` → interstitial + cookie clear). A
    stale / tampered / expired cookie must not linger in the
    browser: the clear rides ``Max-Age=0`` on the SAME
    exact-path scope the cookie was set with — RFC 6265 §5.3
    (step 11) deletes a stored cookie only when name + domain
    + PATH all match, so the clear's ``Path`` must be the
    exact string the set used (:func:`_grant_cookie_path`,
    queryless). A ``Path=/`` clear does NOT reach a cookie
    stored at a deeper path.
    """
    from daemon.services.view_passcode_service import GRANT_COOKIE_NAME

    return (
        f"{GRANT_COOKIE_NAME}=; "
        f"Path={path}; "
        "HttpOnly; Secure; SameSite=Lax; "
        "Max-Age=0"
    )


def _clear_grant_cookie_root_header() -> str:
    """Belt-and-suspenders ``Path=/`` clear variant.

    Covers only a cookie stored at the root scope (RFC 6265
    §5.3 name+domain+PATH equality — a root-scoped delete
    never reaches a deeper-path cookie). The exact-path
    variant (:func:`_clear_grant_cookie_header`) is the
    authoritative delete; this one is hygiene for any
    ``Path=/``-shaped grant cookie that a legacy client
    stored before the exact-scope mint existed. Emitted as a
    SECOND ``Set-Cookie`` header alongside the exact-path
    clear.
    """
    from daemon.services.view_passcode_service import GRANT_COOKIE_NAME

    return (
        f"{GRANT_COOKIE_NAME}=; "
        "Path=/; "
        "HttpOnly; Secure; SameSite=Lax; "
        "Max-Age=0"
    )


def _render_interstitial_page(
    request: Request, root_name: str, rel_path: str
) -> Response:
    """Render the passcode-entry interstitial (no cookie path).

    When a grant cookie was PRESENTED but failed validation
    (decrypt / claims / generation / exp), the interstitial
    rides the cookie-clear ``Set-Cookie`` (T2.5 — "interstitial
    + cookie clear"; the stale token must not survive in the
    browser). A request with NO cookie renders the plain
    interstitial (nothing to clear).
    """
    from daemon.services.view_passcode_pages import (
        page_headers,
        render_interstitial,
    )

    nonce = _public_csp_nonce()
    form_action = _request_public_url_path(
        request, root_name, rel_path
    )
    body = render_interstitial(
        csp_nonce=nonce,
        root_name=root_name,
        rel_path=rel_path,
        form_action=form_action,
    )
    headers = page_headers(csp_nonce=nonce)
    if request.cookies.get("view_grant"):
        # A cookie was presented but the gate rejected it —
        # clear it (the failed-validation contract). RFC
        # 6265 §5.3 deletes a stored cookie only on name +
        # domain + PATH equality, so the authoritative
        # clear rides the SAME exact queryless path the
        # mint used (:func:`_grant_cookie_path`). A
        # ``Path=/`` clear never reaches a deeper-path
        # cookie — it is emitted as a SECOND header purely
        # as hygiene for any root-scoped grant cookie a
        # legacy client stored.
        cookie_path = _grant_cookie_path(root_name, rel_path)
        response = Response(
            content=body,
            status_code=200,
            headers=headers,
        )
        response.headers.append(
            "Set-Cookie", _clear_grant_cookie_header(cookie_path)
        )
        response.headers.append(
            "Set-Cookie", _clear_grant_cookie_root_header()
        )
        return response
    return Response(
        content=body,
        status_code=200,
        headers=headers,
    )


def _render_failure_page(
    request: Request, root_name: str, rel_path: str
) -> Response:
    """Render the interstitial with a generic error after a wrong code."""
    from daemon.services.view_passcode_pages import (
        page_headers,
        render_failure,
    )

    nonce = _public_csp_nonce()
    form_action = _request_public_url_path(
        request, root_name, rel_path
    )
    body = render_failure(
        csp_nonce=nonce,
        root_name=root_name,
        rel_path=rel_path,
        form_action=form_action,
    )
    headers = page_headers(csp_nonce=nonce)
    return Response(
        content=body,
        status_code=200,
        headers=headers,
    )


def _render_locked_page(request: Request) -> Response:
    """Render the locked-notice page — Accept-aware (R3, 2026-11-08).

    HTTP 200, no content / no form. An EXPLICIT ``application/json``
    accept (an API client probing the lane) gets the JSON envelope
    instead; every browser / ``*/*`` shape keeps the historical HTML
    page byte-for-byte.
    """
    if _accept_wants_json_page(request):
        return JSONResponse(
            status_code=200,
            content={"error": "view locked"},
            headers=_HARDENING_HEADERS,
        )
    from daemon.services.view_passcode_pages import (
        page_headers,
        render_locked,
    )

    nonce = _public_csp_nonce()
    body = render_locked(csp_nonce=nonce)
    headers = page_headers(csp_nonce=nonce)
    return Response(
        content=body,
        status_code=200,
        headers=headers,
    )


def _render_rate_limited_page(request: Request) -> Response:
    """Render the 429 page — Accept-aware (R3, 2026-11-08).

    Per-IP bucket exceeded. An EXPLICIT ``application/json`` accept
    gets the JSON envelope (no strike-count disclosure in either
    shape); browsers and ``*/*`` keep the historical HTML notice.
    """
    if _accept_wants_json_page(request):
        return JSONResponse(
            status_code=429,
            content={"error": "rate limited"},
            headers=_HARDENING_HEADERS,
        )
    from daemon.services.view_passcode_pages import (
        page_headers,
        render_rate_limited,
    )

    nonce = _public_csp_nonce()
    body = render_rate_limited(csp_nonce=nonce)
    headers = page_headers(csp_nonce=nonce)
    return Response(
        content=body,
        status_code=429,
        headers=headers,
    )


def _render_secure_context_page(
    request: Request, *, csp_nonce: str
) -> Response:
    """Render the explicit "secure-context required" page."""
    from daemon.services.view_passcode_pages import (
        page_headers,
        render_secure_context_required,
    )

    body = render_secure_context_required(csp_nonce=csp_nonce)
    headers = page_headers(csp_nonce=csp_nonce)
    return Response(
        content=body,
        status_code=200,
        headers=headers,
    )


def _client_ip_for_bucket(request: Request) -> str:
    """Return the rightmost XFF entry else the socket peer.

    Architecture-recommendation.md D7:83-86 (rightmost-XFF
    dominates every topology; leftmost is spoofable behind a
    reverse proxy). The XFF parse is SINGLE-HOMED in
    :func:`daemon.services.view_passcode_service.
    _rightmost_xff_ip` (comma-split, whitespace-trimmed,
    empty/invalid entries skipped) — the limiter keys on its
    output and the service-level pins hold it; this wrapper
    contributes only the request-scope glue: the socket-peer
    fallback (the Starlette ``client`` scope entry) when no
    XFF header survives the parse, and ``"unknown"`` when
    neither is present (the limiter's malformed-IP guard
    collapses to "do not consume a token"; the public lane
    never bricks on a missing socket peer).
    """
    from daemon.services.view_passcode_service import (
        _rightmost_xff_ip,
    )

    rightmost = _rightmost_xff_ip(request.headers)
    if rightmost:
        return rightmost
    scope_client = request.scope.get("client")
    if scope_client and isinstance(scope_client, tuple):
        host = scope_client[0]
        if host:
            return host
    return "unknown"


def _authority_host_port(value: str) -> tuple[str, int | None] | None:
    """Parse a bare authority (``host`` / ``host:port``) into ``(host, port)``.

    Used for the Host header, the first ``X-Forwarded-Host`` value, and
    the RFC 7239 ``Forwarded`` ``host=`` parameter — none of which carry
    a scheme. Lowercased host; explicit port or ``None``. IPv6 literals
    arrive bracketed (``urlsplit`` handles the brackets). Unparseable /
    hostless input returns ``None`` (fail closed at the caller).

    FIX-3 (fix-iteration 1, 2026-11-08 — MINOR-3): a MALFORMED port
    (unparseable / out-of-range ⇒ ``urlsplit`` raises ``ValueError``)
    fails closed FOR THE ANCHOR — ``None`` for the whole value, never
    a portless host that would ride the portless↔explicit
    compatibility in :func:`_host_matches`. The honest portless
    spellings (bare ``host``, scheme-default browser origins) keep
    their elision; explicit-vs-explicit stays strict.
    """
    value = (value or "").strip()
    if not value:
        return None
    if "://" not in value:
        value = f"//{value}"
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if not host:
        return None
    try:
        port = parts.port
    except ValueError:
        # Malformed / out-of-range port — the anchor cannot be
        # interpreted, so it vouches for NOTHING (FIX-3 fail
        # closed; the old mapping to portless opened the gate).
        return None
    return host, port


def _origin_url_host_port(value: str) -> tuple[str, int | None] | None:
    """Parse an ``Origin`` / ``Referer`` URL into ``(host, port)``.

    ``urlsplit`` handles the scheme, the authority, and anything after
    the authority (path/query are irrelevant here). Lowercased host;
    explicit port or ``None``. Hostless values return ``None``.

    FIX-3 symmetry (fix-iteration 1, 2026-11-08): a malformed /
    out-of-range port fails closed for the whole value — an origin
    whose port cannot be interpreted is unparseable, and the old
    portless mapping would have ridden the portless↔explicit
    compatibility the other way.
    """
    try:
        parts = urlsplit((value or "").strip())
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if not host:
        return None
    try:
        port = parts.port
    except ValueError:
        return None
    return host, port


def _www_equivalent(host: str) -> str:
    """Fold the ``www.`` apex equivalence: ``www.<domain>`` ≡ ``<domain>``.

    Comparison-side normalization only — never stored. A bare ``www``
    (degenerate) stays ``www``. FIX-10: the trailing-dot/case
    normalization (:func:`_views_host_key`) runs FIRST, so
    ``www.example.com.`` folds exactly like ``www.example.com``.
    """
    return _www_strip(_views_host_key(host))


def _www_strip(host: str) -> str:
    """Strip ONE leading ``www.`` label from an already-normalized
    key."""
    if host.startswith("www.") and len(host) > len("www."):
        return host[len("www."):]
    return host


def _declared_base_anchor(
    declared_base: str,
) -> tuple[str, int | None] | None:
    """The declared external base's OWN host as a trust anchor (FIX-8).

    fix-iteration 3 (2026-11-08): when a proxy front is DECLARED
    (auth ``live_view_external_base_url_fallback`` OR
    ``live_views.external_base_url`` via
    ``LiveViewsService.declared_external_base_url``), the declared
    base's host joins the trust anchor set next to legs (a)/(d) —
    the operator's own declared origin must be accepted WITHOUT a
    forwarded header, and the anchor set must be self-sufficient
    where the audience leg is absent (auth-OFF:
    ``parse_operator_audience`` needs an auth config and has no
    auth-fallback to absorb). Parses ``urlsplit(value).netloc``
    through :func:`_authority_host_port` — malformed / hostless /
    bad-port values contribute NOTHING (the FIX-3 fail-closed
    discipline; a declaration that cannot be parsed never becomes
    an anchor). OPERATOR CONFIG ONLY by construction — the value
    comes from the declaration sources, never from a request
    header.
    """
    try:
        netloc = urlsplit((declared_base or "").strip()).netloc
    except ValueError:
        return None
    return _authority_host_port(netloc)


def _host_matches(
    origin: tuple[str, int | None],
    trusted: tuple[str, int | None],
) -> bool:
    """One origin-vs-trusted comparison: case-insensitive, port-normalized,
    ``www.``-equivalent, scheme-insensitive.

    Port normalization: when BOTH sides carry an explicit port they must
    be equal; a portless side (the common Host-header / operator-audience
    shape, or a scheme-default browser Origin) is port-compatible. The
    scheme never participates (``https`` and ``http`` spellings of the
    same host are the same trust anchor here — the gate judges HOST, and
    the TLS posture is the proxy's, not the form's).
    """
    o_host, o_port = origin
    t_host, t_port = trusted
    if _www_equivalent(o_host) != _www_equivalent(t_host):
        return False
    if o_port is None or t_port is None:
        return True
    return o_port == t_port


def _views_host_key(host: str) -> str:
    """The comparison KEY for a host name: lowercased + trailing-dot
    stripped (the FQDN root-dot form ``example.com.`` ≡
    ``example.com``).

    FIX-10 (2026-11-09): applied on BOTH sides of every name
    comparison — the operator-declared set, the forwarded-value
    agreement check, and the Origin comparison — so a trailing dot
    (or case) can neither bypass the agreement check nor split one
    host into two spellings. Normalization only; never stored in
    an anchor as-is.
    """
    key = (host or "").strip().lower()
    if key.endswith(".") and len(key) > 1:
        key = key[:-1]
    return key


def _views_exact_loopback_name(host_name: str) -> bool:
    """EXACT loopback names only — the C-2b mirror for the views carve.

    ``localhost``, ``127.0.0.1``, ``::1`` — IPv6 arrives bracketed
    (strip before compare). The 127.0.0.0/8 blanket and every
    lookalike (``localhost.evil.example``, ``127.0.0.1.evil.example``,
    other 127.x spellings) FAIL here — same exactness discipline as
    :func:`daemon.auth.cookie._host_is_localhost` (private there;
    mirrored here so the views lane keeps its one-file dependency
    surface on cookie.py's PUBLIC seam, :func:`peer_is_loopback`).
    """
    h = (host_name or "").strip().lower()
    if h.startswith("[") and h.endswith("]"):
        h = h[1:-1]
    return h in ("localhost", "127.0.0.1", "::1")


def _views_forwarded_values(request: Request) -> list[tuple[str, str]]:
    """The forwarded-derived client-facing host values carried by the
    request — FIX-10 (2026-11-09).

    Two sources, each with FIRST-value semantics:
    ``("x-forwarded-host", <first comma-list value>)`` and
    ``("forwarded", <first element's host= parameter>)``. Each entry
    is ``(kind, raw_value)``; an absent header contributes NOTHING.
    These values NEVER enter the anchor set (the FIX-10 deletion);
    they are read only to CHECK AGREEMENT with the operator-declared
    anchor set — a client value may veto its own request but may
    never vouch for it.
    """
    values: list[tuple[str, str]] = []
    headers = request.headers
    xfh = headers.get("x-forwarded-host")
    if xfh:
        first_value = xfh.split(",")[0].strip()
        if first_value:
            values.append(("x-forwarded-host", first_value))
    forwarded = headers.get("forwarded")
    if forwarded:
        first_element = forwarded.split(",")[0]
        for piece in first_element.split(";"):
            piece = piece.strip()
            if piece.lower().startswith("host="):
                raw_value = piece[len("host="):].strip()
                if (
                    len(raw_value) >= 2
                    and raw_value.startswith('"')
                    and raw_value.endswith('"')
                ):
                    raw_value = raw_value[1:-1]
                if raw_value:
                    values.append(("forwarded", raw_value))
                break
    return values


def _views_trusted_hosts(request: Request) -> list[tuple[str, int | None]]:
    """Derive the SERVER-SIDE trusted-host universe for the views gate.

    Legs (R2, views-session-bypass 2026-11-08; FIX-1/FIX-7/FIX-8
    hardening; G2.7/FIX-9 host-vouching — every entry is a
    server-derivable host, never a client-invented allowlist entry):

    (a) the request ``Host`` header — CONDITIONAL since G2.7 (FIX-9,
        2026-11-09): an anchor ONLY when the HOST NAME is
        operator-vouched — audience membership, a declared-base
        host, or the loopback carve. The raw Host header is
        attacker-controlled on a DNS-rebinding victim: without this
        gate, ``Host: evil.example`` + ``Origin:
        https://evil.example`` self-matched and minted a FULL view
        grant. This mirrors the auth lane's ``host_is_trusted``
        hardening (``daemon/auth/cookie.py:249`` comparator
        ``:232-329``, derived at
        ``daemon/middleware/auth.py:535-537``) that the views gate
        never carried over. Vouch check = exact lowercased name
        membership (mirrors the auth lane; the ORIGIN comparison
        keeps the www/port folding — a vouched-name anchor
        participates in the same comparisons as every other
        anchor);
    (b) the FIRST ``X-Forwarded-Host`` value — the fronting-proxy
        anchor — ONLY when the operator declared a proxy front;
    (c) the RFC 7239 ``Forwarded`` ``host=`` parameter (first element)
        — the standardized spelling of (b) — under the SAME
        operator-declared-proxy-front gate;
    (d) the operator-audience trusted-host set —
        :func:`daemon.auth.cookie.parse_operator_audience` over
        ``auth.allowed_origins`` + ``auth.external_redirect_base`` +
        the one-shot ``live_view_external_base_url_fallback`` copy.
        Portless by construction (bare hosts) — port-compatible with
        any origin port for the same host spelling;
    (e) the DECLARED base's own host (FIX-8) — the auth-fallback
        and/or ``live_views.external_base_url`` hosts;
    (f) the loopback carve (G2.7/FIX-9) — the SOUND-BY-CONSTRUCTION
        fallback the commission prescribed: the Host name is an
        EXACT loopback spelling AND the TCP peer is loopback (a
        remote rebinding victim can never connect FROM loopback).
        The auth lane's carve additionally requires the dev gate
        (``allow_insecure_cookie``); that gate does NOT port to the
        views lane — the lane must serve unconfigured dev access
        with auth OFF (no AuthConfig to read the knob from) — so
        the peer gate carries the soundness alone, exactly as the
        commission's fallback specifies.

    FIX-1: legs (b)/(c) are CLIENT headers gated on the operator
    having DECLARED a proxy front (``auth.live_view_external_base_url_fallback``
    set — the lifespan one-shot copy of ``live_views.external_base_url``,
    env ``ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL`` — the SAME accessor
    :func:`parse_operator_audience` uses). This is the C-2c condition
    the auth lane applies to ``X-Forwarded-Proto`` trust.

    FIX-7: the second declaration source — ``live_views.external_base_url``
    set (read through
    :attr:`LiveViewsService.declared_external_base_url`, the raw
    tier-1 override; the resolved chain is request-derived and never
    counts). The auth fallback's sole writer sits inside
    ``if config.auth.enabled`` (daemon/api.py:2937); without this
    source an auth-OFF deployment behind a Host-rewriting proxy
    could never declare a front.

    FIX-8: the declared base's own host joins the anchor set — the
    operator's declared origin must be accepted without a forwarded
    header, and the set must be self-sufficient where the audience
    leg is absent (auth-OFF has no auth config to absorb through).

    FIX-10 (2026-11-09 — same-class bypass closure, anomaly 6c543ecc):
    legs (b)/(c) are DELETED. The tester probe (cell-(ii) probe 5,
    4/5 fail) showed that in a declared front, a forged
    ``X-Forwarded-Host: evil.example`` + ``Origin:
    https://evil.example`` self-matched and minted a full view
    grant: leg (b) trusted the first forwarded value
    UNCONSTRAINED — a client value became its own anchor.

    REDUNDANCY PROBE (required analysis before the mechanism
    choice): with the constraint applied, could a forwarded value
    ever contribute an anchor legs (d)/(e) do not already carry?
    The probe diffed the trust set with/without forwarded headers
    across every declared fixture shape:
    * auth-fallback declared — a NON-matching forwarded value
      contributed a NEW name (``views.example.com``) ⇒ legs (b)/(c)
      were NOT redundant in the vulnerable code (that IS the
      exploit);
    * service-declared / audience-only — already redundant;
    * THE CORNER — a port-bearing declared base
      (``https://views.example.com:8443``) plus a PORTLESS
      forwarded value contributed ``('views.example.com', None)``,
      which (d)/(e) do NOT carry ⇒ it widened acceptance to ANY
      port for that name (an Origin on :9999 would pass where the
      declared anchor alone rejects it). Admitting a matching
      forwarded value by contributing the DECLARED anchor (never
      the forwarded tuple) closes that corner; with that, legs
      (b)/(c) are provable NO-OPS ⇒ they are DELETED.

    THE CONSTRAINT THAT REMAINS (the veto, not the anchor): in a
    DECLARED front, every forwarded-derived value present on the
    request (first ``X-Forwarded-Host`` value; first RFC 7239
    ``Forwarded`` element's ``host=``) MUST AGREE with the
    operator-DECLARED anchor set (audience ∪ declared bases) under
    the same match discipline (case-insensitive, trailing-dot
    normalized both sides, ports via :func:`_host_matches` /
    :func:`_authority_host_port`). A forwarded value that DISAGREES
    ⇒ the request is NOT vouched by anything ⇒ the anchor set is
    EMPTY ⇒ any real Origin rejects (403). The client value may VETO
    its own request; it can never VOUCH for it. In an UNDECLARED
    front the forwarded headers are ignored entirely (the FIX-1
    inertness — unchanged).

    OPERATOR CONTRACT — MULTI-VHOST (disclosed, loop-2 cleanup
    2026-11-09): a declared front requires EVERY forwarded
    client-facing host to be DECLARED. A front that serves more than
    one vhost rejects the undeclared ones (403 — the undeclared
    vhost is neither vouched nor anchored) until the operator
    declares each of them (``auth.allowed_origins`` /
    ``auth.external_redirect_base`` / ``live_views.external_base_url``).
    The remedy is a declaration, never a client-side workaround.

    LINEAGE: iteration-0 topology legs (b)/(c) → FIX-1 declaration
    gating → FIX-10 constraint → provable redundancy → REMOVAL.

    DEGRADATION CONTRACT (G2.7/FIX-9): with NO vouching configured
    (no audience, no declared base) and a non-loopback peer, a
    same-origin POST carrying a REAL Origin now REJECTS — the
    intended strict-contract degradation (cure: the operator
    declares a base or audience). Absent-Origin and null-Origin
    flows are UNCHANGED (both allow before the anchor set is
    consulted), and loopback peers keep working via the carve.

    A request may carry several of these at once (proxy chains); the
    gate accepts if the Origin host matches ANY of them.
    """
    trusted: list[tuple[str, int | None]] = []
    headers = request.headers
    auth_config = getattr(request.app.state, "auth_config", None)

    # ── the operator-vouch universe (computed FIRST — the Host
    # anchor's vouch check needs it; G2.7/FIX-9) ──────────────────
    declared_bases: list[str] = []
    if auth_config is not None:
        external_base = getattr(
            auth_config,
            "live_view_external_base_url_fallback",
            None,
        )
        if external_base:
            declared_bases.append(external_base)
    # FIX-7 (fix-iteration 2, 2026-11-08): SECOND operator-
    # declaration source — ``live_views.external_base_url`` set.
    # The auth fallback above has exactly ONE writer
    # (daemon/api.py:2937) inside ``if config.auth.enabled:``, so
    # an auth-OFF deployment behind a Host-rewriting proxy could
    # never declare a front and the forwarded legs were dead
    # code in that posture (legit forwarded POSTs 403'd). This
    # source is OPERATOR CONFIG ONLY — read through the service's
    # DECLARATION accessor (``declared_external_base_url``: the
    # raw tier-1 override). The resolved chain
    # (``public_base()``: host-capture / bind tiers) is
    # request-derived and is deliberately NOT consulted — using
    # it would let client-shaped evidence declare a front and
    # re-open the self-anchoring class FIX-1 closed. Service
    # unwired / property absent / value unset ⇒ STILL
    # undeclared.
    live_views_service = getattr(
        request.app.state, "live_views_service", None
    )
    if live_views_service is not None:
        declared_base = getattr(
            live_views_service,
            "declared_external_base_url",
            None,
        )
        if declared_base:
            declared_bases.append(declared_base)
    proxy_front_declared = bool(declared_bases)

    audience_hosts: frozenset[str] = frozenset()
    if auth_config is not None:
        from daemon.auth.cookie import parse_operator_audience

        try:
            audience_hosts, _audience_origins = parse_operator_audience(
                auth_config
            )
        except Exception:  # noqa: BLE001 — a malformed audience is inert
            audience_hosts = frozenset()

    # G2.7/FIX-9 vouch names: the audience names ∪ the declared-base
    # hosts. Exact lowercased NAME membership only (auth-lane mirror).
    # FIX-10: the vouch universe is keyed by the NORMALIZED name
    # (lowercase, trailing dot stripped) — the same key the
    # forwarded-agreement check and the Origin comparison use, so a
    # spelling variant can neither split the set nor slip past it.
    vouched_names: set[str] = {
        _views_host_key(audience_host) for audience_host in audience_hosts
    }
    declared_anchors: list[tuple[str, int | None]] = []
    for declared_base_value in declared_bases:
        declared_anchor = _declared_base_anchor(declared_base_value)
        if declared_anchor is not None:
            declared_anchors.append(declared_anchor)
            vouched_names.add(_views_host_key(declared_anchor[0]))

    # Loopback carve — peer-gated (sound by construction: a remote
    # rebinding victim never connects FROM loopback) + exact-name
    # gated on the HOST side below.
    from daemon.auth.cookie import peer_is_loopback

    peer_loopback = peer_is_loopback(request.scope.get("client"))

    # ── leg (a): the Host header — CONDITIONALLY anchored
    # (G2.7/FIX-9). A vouched name only. ──────────────────────────
    host_header = headers.get("host")
    if host_header:
        parsed = _authority_host_port(host_header)
        if parsed is not None:
            host_name = parsed[0]
            host_vouched = _views_host_key(host_name) in vouched_names or (
                peer_loopback and _views_exact_loopback_name(host_name)
            )
            if host_vouched:
                trusted.append(parsed)

    if proxy_front_declared:
        # FIX-8 (fix-iteration 3, 2026-11-08): the DECLARED base's
        # own host joins the anchor set — the operator's declared
        # origin (``Origin: https://<declared-host>``, no forwarded
        # header) must be accepted, and the anchor set must be
        # self-sufficient where the audience leg is absent (auth-OFF
        # has no auth config for ``parse_operator_audience`` to
        # absorb the base through). Each declared value parses via
        # :func:`_declared_base_anchor`; unparseable declarations
        # contribute nothing (FIX-3 fail-closed discipline).
        for declared_anchor in declared_anchors:
            trusted.append(declared_anchor)

        # ── FIX-10: the forwarded-AGREEMENT constraint (the veto,
        # not the anchor) ────────────────────────────────────────
        # In a DECLARED front, every forwarded-derived value on the
        # request MUST agree with the operator-declared anchor set
        # (audience ∪ declared bases) under the same match discipline
        # (case-insensitive, trailing-dot normalized both sides,
        # ports via :func:`_host_matches`). A value that DISAGREES
        # ⇒ the request is not vouched by anything ⇒ the anchor set
        # is EMPTY ⇒ any real Origin rejects (403). The client
        # value may VETO its own request; it can never VOUCH for it.
        # (The vulnerable shape — the forwarded value ANCHORING —
        # is DELETED: the probe proved legs (b)/(c) are no-ops once
        # a matching forwarded value contributes the DECLARED anchor
        # instead of its own tuple.)
        declared_anchor_set = list(declared_anchors) + [
            _authority_host_port(audience_host)
            for audience_host in sorted(audience_hosts)
        ]
        declared_anchor_set = [
            anchor for anchor in declared_anchor_set if anchor is not None
        ]
        for _kind, forwarded_value in _views_forwarded_values(request):
            forwarded_parsed = _authority_host_port(forwarded_value)
            if forwarded_parsed is None:
                # Unparseable forwarded value in a declared front —
                # it cannot be checked against the declared set, so
                # it cannot agree with it ⇒ not vouched (fail
                # closed, the FIX-3 discipline).
                return []
            if not any(
                _host_matches(forwarded_parsed, declared_anchor)
                for declared_anchor in declared_anchor_set
            ):
                return []

    # ── leg (d): the operator audience hosts (parse hoisted above —
    # G2.7/FIX-9 needs it for the Host-vouch check before this
    # point; the append behavior is unchanged). ────────────────────
    for audience_host in sorted(audience_hosts):
        normalized = _authority_host_port(audience_host)
        if normalized is not None:
            trusted.append(normalized)

    return trusted


def _same_host_origin_check(request: Request) -> bool:
    """Navigation-correct Origin/Referer gate — views lane ONLY (R2).

    REWRITE (views-session-bypass 2026-11-08). The previous check was a
    plain string inequality between the Origin host and the RAW client
    ``Host`` header (design lineage: ADR D6:77, pre-C-2). Behind any
    real fronting (www-vs-apex fronting, an external base, a proxy
    chain) the two spellings diverge and every legit form POST failed
    with a JSON 403 — the live defect. This rewrite closes the
    asymmetry with the auth lane's hardened comparator
    (:func:`daemon.auth.cookie.validate_browser_lane_origin`) while
    staying scoped to the views surface.

    Decision table (in order):

    * BOTH ``Origin`` and ``Referer`` absent ⇒ ALLOW (unchanged
      binding posture — headerless clients are not a CSRF signal).
    * ``Origin`` present (even empty-string ⇒ treat as absent):
      judge the ORIGIN; ``Referer`` is not consulted (C-2 precedence:
      Origin first, Referer only when Origin absent).
    * Literal ``"null"`` (case-insensitive) ⇒ ALLOW — UNLESS the
      browser attests ``Sec-Fetch-Site: cross-site`` (FIX-2: the
      null-allow is the live defect fix for top-level navigation,
      but ``null`` is also what a cross-site sandboxed-iframe form
      POST sends; ``Sec-Fetch-Site`` is browser-set and
      JS-unforgeable — absent header (older browsers) keeps the
      live fix).
    * Present, non-null, parseable ⇒ ALLOW iff the origin's host
      matches ANY server-derivable trusted host (:func:`_views_trusted_hosts`)
      under :func:`_host_matches` semantics. FIX-1: the forwarded
      anchors (b)/(c) participate ONLY when the operator declared a
      proxy front (``live_view_external_base_url_fallback`` set).
    * Present, non-null, UNPARSEABLE ⇒ REJECT (the old strip-parse
      also failed these as ordinary inequalities).
    * Present, non-null, NO trusted host derivable at all (no
      VOUCHED Host anchor — G2.7/FIX-9: the raw Host is an anchor
      only under operator vouching — no gated-forward anchors,
      empty operator audience, no declared base, no loopback
      carve) ⇒ REJECT — fail closed; the tautology guard. A gate
      with no server-side anchor cannot vouch for anything.

    Sole callsite: the ``_public_post`` gate #4. The auth lane
    (``daemon/middleware/auth.py`` → ``daemon/auth/cookie.py``) is
    structurally separate and is NOT touched by this rewrite.
    """
    headers = request.headers
    origin_raw = headers.get("origin")
    referer_raw = headers.get("referer")

    # C-2 precedence: Origin judges when present; Referer is the
    # fallback for the legacy clients that omit Origin. A
    # present-but-EMPTY header is treated as absent (the historical
    # binding posture — degenerate traffic, not a CSRF signal).
    judged = origin_raw if origin_raw else referer_raw
    if judged is None:
        return True
    value = judged.strip()
    if not value:
        return True
    if value.lower() == "null":
        # Top-level navigation / sandboxed-frame serialization —
        # the browser cannot name the opener's origin. Allowing
        # this is the LIVE DEFECT fix (logged-in users got a JSON
        # 403 on every same-tab form POST from a sandboxed or
        # data-URL context; anonymous users got it from
        # top-level navigations that serialize to ``null``).
        #
        # FIX-2 (fix-iteration 1, 2026-11-08 — MAJOR-2): ``null`` is
        # ALSO what a CROSS-SITE sandboxed-iframe form POST sends —
        # the bare null-allow re-opened that CSRF class (a 10-strike
        # grind durably locks a shared view; no preflight needed).
        # Discriminator: the browser-set ``Sec-Fetch-Site`` header
        # (JS-unforgeable). REJECT iff it attests ``cross-site``;
        # allow when the header is ABSENT (older browsers — this is
        # what preserves the live fix) or attests same-origin /
        # same-site / none (top-level navigation).
        sec_fetch_site = (headers.get("sec-fetch-site") or "").strip().lower()
        if sec_fetch_site == "cross-site":
            return False
        return True
    origin_parsed = _origin_url_host_port(value)
    if origin_parsed is None:
        return False
    trusted_hosts = _views_trusted_hosts(request)
    if not trusted_hosts:
        # Tautology guard: with NO server-derivable anchor the
        # gate cannot distinguish same-origin from cross-origin —
        # reject (fail closed). Absent/null origins never reach
        # this branch (both allow above).
        return False
    return any(_host_matches(origin_parsed, t) for t in trusted_hosts)


def _is_https_request(request: Request) -> bool:
    """Return True iff the inbound request is HTTPS.

    Architecture-recommendation.md D6:79 (plain-HTTP edge —
    Secure blocks cookie storage on direct http://LAN:9797).
    Reads the standard ``X-Forwarded-Proto`` header (set by
    Envoy / oauth2-proxy); falls back to the URL scheme
    (rarely the right answer behind a TLS-terminating proxy).
    """
    forwarded_proto = request.headers.get(
        "x-forwarded-proto"
    ) or request.headers.get("X-Forwarded-Proto")
    if forwarded_proto:
        return forwarded_proto.strip().lower() == "https"
    # ``request.url.scheme`` is the URL Starlette parsed —
    # direct HTTPS hits carry ``https`` here. Behind a
    # proxy the X-Forwarded-Proto header is the signal.
    try:
        return request.url.scheme == "https"
    except Exception:
        return False


#: The EXACT loopback host identities EXEMPT from the public-lane
#: HTTPS requirement (2026-11-12, loopback-https-exempt).
#:
#: WHY a code change instead of config: the only HTTPS knob that
#: exists anywhere is ``auth.allow_insecure_cookie`` (auth-lane
#: session cookies) and there is NO ``live_views`` host/scheme
#: toggle (``LiveViewsConfig`` carries enabled / external_base_url /
#: rate-limit / lockout / TTL / roots only). A global "HTTPS off"
#: switch would drop enforcement for every non-loopback host, which
#: over-relaxes; the hazard the gate exists for (a ``Secure`` grant
#: cookie cannot be stored on a plain-HTTP NON-trustworthy origin)
#: does not apply to loopback, which every browser treats as a
#: potentially-trustworthy secure context even over http://.
#:
#: Scope discipline: hard-coded, minimal, auditable — NO
#: ``127.0.0.0/8`` range match, NO config-supplied host list, NO
#: ``.localhost`` / lookalike suffix matching. ``::ffff:127.0.0.1``
#: is the IPv4-mapped spelling of 127.0.0.1 (added per the
#: 2026-11-12 operator directive); everything else fails closed and
#: keeps the historical HTTPS rejection byte-for-byte.
#:
#: NOT a replacement for :func:`_views_exact_loopback_name` — that
#: predicate is the ORIGIN-TRUST carve (``{localhost, 127.0.0.1,
#: ::1}`` behind a loopback TCP-peer gate) and is deliberately left
#: untouched; this set answers a different question ("may a plain
#: http:// request on this host mint a grant cookie at all?").
_LOOPBACK_HTTPS_EXEMPT_HOSTS = frozenset(
    {
        "localhost",
        "127.0.0.1",
        "::1",
        "::ffff:127.0.0.1",
    }
)


def _hostname_from_host_header(host_header: str | None) -> str | None:
    """Return the HOSTNAME of a ``Host`` header value, or ``None``.

    Port stripping is bracket-aware and colon-aware:

    * ``[::1]:9797`` → ``::1`` (the bracketed IPv6 authority form —
      the brackets delimit the literal, everything after ``]`` is
      the port suffix and is dropped);
    * ``[::1]`` → ``::1``;
    * ``localhost:9797`` / ``127.0.0.1:9797`` → single colon ⇒ the
      suffix is a port;
    * a BARE IPv6 literal (``::1``, ``::ffff:127.0.0.1``) carries
      colons of its own ⇒ NOT split, returned verbatim.

    The result is lowercased. Empty / bracket-less-malformed input
    returns ``None`` (fail closed at every caller — an uninterpretable
    Host never earns the exempt verdict).
    """
    value = (host_header or "").strip()
    if not value:
        return None
    if value.startswith("["):
        end = value.find("]")
        if end == -1:
            return None
        host = value[1:end].strip().lower()
        return host or None
    if value.count(":") == 1:
        value = value.split(":", 1)[0]
    host = value.strip().lower()
    return host or None


def _is_loopback_https_exempt(request: Request) -> bool:
    """True iff the inbound ``Host`` header names an EXACT loopback host
    AND the TCP peer is loopback.

    Reads the request ``Host`` header (the browser's own authority —
    the same value the browser used to decide whether this origin is
    a trustworthy secure context, which is what the exemption is
    modelling), strips the port (bracket-aware for IPv6), lowercases,
    and compares against :data:`_LOOPBACK_HTTPS_EXEMPT_HOSTS`. The
    Host match is conjoined with a TCP-peer loopback check so a
    remote client merely spelling ``Host: localhost`` cannot claim the
    exemption (peer source: ``request.scope.get("client")``; fail
    closed on missing/unparseable peer info).
    """
    from daemon.auth.cookie import peer_is_loopback

    peer_loopback = peer_is_loopback(
        (getattr(request, "scope", None) or {}).get("client")
    )
    return (
        peer_loopback
        and _hostname_from_host_header(request.headers.get("host"))
        in _LOOPBACK_HTTPS_EXEMPT_HOSTS
    )


def _secure_context_satisfied(request: Request) -> bool:
    """True when the plain-HTTP ``Secure``-cookie hazard does NOT apply.

    The historical requirement is "the request must be HTTPS"
    (architecture-recommendation.md D6:79). This predicate keeps that
    requirement for every non-loopback host and adds ONE exemption:
    an exact loopback ``Host`` over plain HTTP **AND** a loopback TCP
    peer (``request.scope["client"]``) — fail-closed when the client
    info is missing or unparseable. Browsers treat ``http://localhost``
    / ``http://127.0.0.1`` / ``http://[::1]`` as potentially-
    trustworthy secure contexts and DO store the ``Secure`` grant
    cookie, but the ``Host`` spelling alone is client-controlled and
    forgeable, so the peer conjunct is what confines the exemption to
    genuinely local traffic.

    Everything else — LAN IPs, hostnames, public domains, a
    forwarded-proto-less proxy hit — returns False and keeps the
    unchanged HTTPS-rejection page.
    """
    return _is_https_request(request) or _is_loopback_https_exempt(request)


def _grant_cookie_path(root_name: str, rel_path: str) -> str:
    """Return the EXACT queryless public URL path for cookie ``Path`` scoping.

    Architecture-recommendation.md D6:73 (Path = the exact
    public view URL — tightest scope, NOT the
    ``/views/public`` prefix) + D6:76 ("cookie Path matching
    is query-insensitive"). RFC 6265 §5.1.4 path-matching
    compares the attribute against the request PATH only —
    the query string is never part of the match. A ``Path``
    attribute carrying ``?raw=1`` (or any query) therefore
    matches NO request path ever: the minted cookie could
    never be sent back, and every post-303 GET would
    re-render the interstitial — an infinite loop for
    query-bearing entry URLs. The query lives only in the
    303 ``Location`` and the form action
    (:func:`_request_public_url_path`), never here.
    """
    return f"/views/public/{root_name}/{rel_path}"


def _request_public_url_path(
    request: Request, root_name: str, rel_path: str
) -> str:
    """Return the full public view URL — 303 ``Location`` + form action.

    Carries any ``?raw=1`` (or utm / tracking) query string
    verbatim: the same-URL POST contract (architecture-
    recommendation.md D6:78) round-trips whatever URL the
    customer is on. NOT for cookie ``Path`` scoping — the
    Set-Cookie Path uses :func:`_grant_cookie_path`
    (queryless; RFC 6265 §5.1.4 path-matching excludes the
    query, so a query-bearing Path attribute can never match
    a subsequent request).

    REDACTION (passcode-url-param lane, 2026-12-19): the
    ``passcode`` query param is ALWAYS dropped — it feeds the
    interstitial / failure form action AND the 303
    ``Location``, and the secret must never be echoed into a
    form action, a redirect, a header, or a body. Every OTHER
    param stays VERBATIM.
    """
    base = f"/views/public/{root_name}/{rel_path}"
    raw_query = request.url.query
    if not raw_query:
        return base
    # REDACTION (passcode-url-param lane, 2026-12-19): the
    # ``passcode`` query param NEVER rides along. This helper feeds
    # the interstitial / failure form action AND the 303
    # ``Location`` — a passcode echoed into either of them would
    # leak the secret into the browser history, the Referer of the
    # next hop, and any proxy log that records the URL. Every OTHER
    # param (``raw=1``, ``utm_source``, ...) stays VERBATIM — the
    # same-URL POST contract (D6:78) round-trips them unchanged.
    #
    # The name comparison is percent-decoded + case-insensitive:
    # ``?pass%63ode=...`` decodes to the SAME param name the gate
    # reads (``request.query_params`` decodes names), so it MUST be
    # dropped here too — otherwise the gate would CONSUME a
    # percent-encoded passcode and ECHO it back in the redirect.
    kept: list[str] = []
    for part in raw_query.split("&"):
        name = part.split("=", 1)[0]
        try:
            decoded_name = unquote_plus(name)
        except Exception:  # noqa: BLE001 — a bad escape never fails the echo
            decoded_name = name
        if decoded_name.lower() == "passcode":
            continue
        kept.append(part)
    if not kept:
        return base
    query = "&".join(kept)
    if not query:
        return base
    return f"{base}?{query}"


def _build_grant_cookie_value(
    *, token: bytes, path: str, ttl_seconds: int
) -> str:
    """Build the ``Set-Cookie`` value for the grant cookie.

    Flags (architecture-recommendation.md D6:75): ``HttpOnly``,
    ``Secure``, ``SameSite=Lax``, ``Max-Age=ttl_seconds``. Path
    = the exact QUERYLESS public view path (tightest scope;
    ADR D6:73; RFC 6265 §5.1.4 — path-matching excludes the
    query, see :func:`_grant_cookie_path`). The cookie NAME is
    ``view_grant`` (the canonical identifier from the
    grant-cookie codec module).
    """
    from daemon.services.view_passcode_service import (
        GRANT_COOKIE_NAME,
    )

    # URL-safe base64 string form — Fernet produces
    # URL-safe characters; ASCII-encoded bytestrings decode
    # cleanly. The browser stores the token verbatim.
    token_str = token.decode("ascii")
    return (
        f"{GRANT_COOKIE_NAME}={token_str}; "
        f"Path={path}; "
        f"HttpOnly; Secure; SameSite=Lax; "
        f"Max-Age={ttl_seconds}"
    )


def _resolve_service(request: Request) -> "LiveViewsService | None":
    """Return the per-app ``LiveViewsService`` or None if not wired.

    The service is installed by the lifespan into
    ``app.state.live_views_service``. A request that arrives
    before the lifespan ran (probe-style early traffic) gets
    ``None`` here, which collapses to the uniform 404 — never
    a 500 / stack trace / "service unavailable" message.
    """
    return getattr(request.app.state, "live_views_service", None)


def _resolve_passcode_service(request: Request):
    """Return the per-app ``ViewPasscodeService`` or None.

    The service is installed by the lifespan into
    ``app.state.view_passcode_service``. A request that arrives
    before the lifespan ran (probe-style early traffic / the
    subsystem was disabled at config load) gets ``None`` here,
    which collapses to the uniform 404 — never a 500 / stack
    trace / "service unavailable" message (mirrors
    :func:`_resolve_service`).
    """
    # Local import — the live-views router is the load-bearing
    # consumer; the service is a peer module, and the local
    # import keeps the router importable even if the passcode
    # service module is ever refactored (mirrors the other
    # service imports in this file).
    from daemon.services.view_passcode_service import ViewPasscodeService

    svc = getattr(request.app.state, "view_passcode_service", None)
    if svc is None or not isinstance(svc, ViewPasscodeService):
        return None
    return svc


def _row_locked(row) -> bool:
    """Return ``row.locked`` regardless of row-shape.

    P1's SQLAlchemy-backed store returns a SQLModel row with
    attribute access (``.locked``); the test suite's
    in-memory store returns a plain dict (``row["locked"]``).
    Both shapes flow through the same router code — this
    helper is the single access seam.
    """
    if row is None:
        return False
    if isinstance(row, dict):
        return bool(row.get("locked", False))
    return bool(getattr(row, "locked", False))


def _row_generation(row) -> int:
    """Return ``row.generation`` regardless of row-shape."""
    if row is None:
        return 0
    if isinstance(row, dict):
        return int(row.get("generation", 0))
    return int(getattr(row, "generation", 0))


def _row_wrapped_passcode(row) -> bytes:
    """Return ``row.wrapped_passcode`` regardless of row-shape."""
    if row is None:
        return b""
    if isinstance(row, dict):
        return bytes(row.get("wrapped_passcode", b""))
    return bytes(getattr(row, "wrapped_passcode", b""))


def _resolve_verify_rate_limiter(request: Request):
    """Return the per-app ``VerifyRateLimiter`` or None.

    The limiter is installed alongside the passcode service at
    lifespan time. Missing limiter → the verify handler
    SKIPS the bucket entirely (``if limiter is not None and
    not limiter.check(ip)`` — the POST proceeds ungated by
    the bucket; the durable strike lock remains the
    authoritative control). This is a deliberate fail-open
    on the limiter-only seam (architecture-recommendation.md
    V6 — a limiter misconfiguration must not brick the
    lane); the UNIFORM-404 fail-closed posture applies to
    the PASSCODE SERVICE seam (``_resolve_passcode_service``
    → None → uniform 404), not here. Lifespan guarantees
    wiring, so a missing limiter in production = degraded
    throttling, never a 404 and never a crash.
    """
    from daemon.services.view_passcode_service import VerifyRateLimiter

    limiter = getattr(request.app.state, "verify_rate_limiter", None)
    if limiter is None or not isinstance(limiter, VerifyRateLimiter):
        return None
    return limiter


async def resolve_views_session(request: Request) -> "AuthContext | None":
    """Resolve the operator session behind a /views request — R1 seam.

    Views-session-bypass (2026-11-08). Returns the
    :class:`daemon.auth.context.AuthContext` when the request carries a
    VALID ``ensemble_sid`` session cookie, else ``None``. This helper IS
    the future-scope seam: a later views-scope/role mapping lands HERE
    (scope gates, per-view ACLs) — the bypass logic below never grows
    its own identity checks.

    The DIRECT-call pattern (mirrors ``GET /api/auth/me``,
    ``daemon/routers/auth.py``): the ``/views`` surface is
    middleware-EXEMPT on the public prefix, so
    ``request.state.auth_context`` is NOT populated there — the cookie
    is probed directly against the session store
    (``AuthService.validate_session``: absent / expired / replayed /
    IP-subnet-mismatch ⇒ ``None``). ``auth_service`` unwired (auth
    OFF, lifespan early traffic) ⇒ ``None``.

    Fail-toward-anonymous is the binding contract: ANY failure on this
    path — missing service, missing cookie, expired session, an
    exception from the store — yields ``None`` and the request proceeds
    EXACTLY as anonymous. A session problem NEVER produces a forbidden,
    a 401, or an error page on the views surface.

    Store-write cost / session-lifetime coupling (FIX-5 note,
    fix-iteration 1): ``validate_session`` defaults to ``touch=True``,
    and the touch is minute-batched in the repository
    (``TOUCH_MIN_INTERVAL_SECONDS = 60``, auth_session/repository.py:68)
    ⇒ at most ONE session-store write per minute per session — a
    passcode-view GET with a session costs ≤1 write/min, not one per
    request. Under auth ``sliding_renewal=true`` that same touch also
    EXTENDS the login expiry (sliding sessions): operator view-browsing
    deliberately keeps the login alive. Both couplings are intentional.
    """
    from daemon.auth.cookie import SESSION_COOKIE_NAME

    service = getattr(request.app.state, "auth_service", None)
    if service is None:
        return None
    session_id = request.cookies.get(SESSION_COOKIE_NAME, "")
    if not session_id:
        return None
    client = request.scope.get("client")
    client_ip = client[0] if isinstance(client, tuple) and client else None
    try:
        return await service.validate_session(
            session_id, client_ip=client_ip
        )
    except Exception:  # noqa: BLE001 — the anonymous fallback IS the contract
        logger.debug(
            "[LiveViews] session probe failed; proceeding anonymous",
            exc_info=True,
        )
        return None


def _serve_resolved_target(
    request: Request,
    resolved: "ResolvedTarget",
    rel_path: str,
    *,
    public: bool = False,
    root_name: str = "",
) -> Response:
    """Serve a ``ResolvedTarget`` for either lane.

    P2 of live-view-passcode (T2.10): the content-serving
    pipeline is shared between the direct lane and the public
    lane — the gate sits BEFORE this helper. The ONLY
    difference is the ``public=True`` flag, which selects the
    public-lane asset URL for the ``.mmd`` / ``.mermaid``
    wrapper pages (the vendored bundle is served at BOTH
    ``/views/assets/...`` and ``/views/public/assets/...``
    via the gate-free asset alias — the wrapper emits the
    appropriate path so the asset fetch rides the public-lane
    exemption in BOTH deployment states).

    All other rendering (tmp-images blob read, ``?raw=1``
    passthrough, ``.md`` content-aware rendering, ``.mmd``
    ``.mermaid`` wrapper) is identical to the direct lane —
    the public lane rides the same path byte-for-byte once
    the gate is past (architecture-recommendation.md
    §Attack surface :185).
    """
    from daemon.services.live_views import (
        MAX_SERVED_BYTES,
        extension_for,
        is_mermaid_extension,
        is_markdown_content_type,
        new_csp_nonce,
    )

    # qna-angular-spa asset lane (R-ASSET-GATE / E9): an EXEMPT asset
    # root gets its own cache + CSP header set. Computed ONCE here; every
    # consumer below merges it AFTER ``_HARDENING_HEADERS`` so the
    # immutable/no-cache decision OVERRIDES the catch-all's
    # ``private, max-age=60`` (merge ORDER is the contract).
    asset_headers: dict[str, str] = {}
    if root_name and _is_exempt_asset_root(
        _resolve_service(request), root_name, request=request
    ):
        asset_headers = _asset_lane_headers(rel_path)

    if resolved.root_type == "tmp_images":
        service = _resolve_service(request)
        open_result = (
            service.open_tmp_image(rel_path.strip())
            if service is not None
            else None
        )
        if open_result is None:
            return _uniform_404(request)
        data, content_type, _sha = open_result
        return Response(
            content=data,
            media_type=content_type,
            status_code=200,
            headers={
                **_HARDENING_HEADERS,
                "Content-Length": str(len(data)),
            },
        )

    # ``.mmd`` / ``.mermaid`` wrapper interception (T2.10
    # public asset mirror): the wrapper page uses the
    # public-lane asset URL when ``public=True`` (the
    # vendored bundle is mirrored under ``/views/public/assets/``,
    # the same gate-free alias route serves it).
    if is_mermaid_extension(extension_for(rel_path)) and not _wants_raw_query(
        request
    ):
        return _render_mermaid_response(
            rel_path, nonce=new_csp_nonce(), public=public
        )

    from daemon.services.live_views import (
        MAX_SERVED_BYTES,
        is_media_extension,
        extension_for as _ext_for,
    )

    # Media lane (D3): Range-capable, streamed via FileResponse
    # (64 KiB chunks). ``_media_preflight`` owns the fd open +
    # fstat cap check + the RFC-7233 416 pre-emption; a ``None``
    # result means "stream it" (Starlette owns 200 / 206 / 400).
    if is_media_extension(_ext_for(rel_path)):
        service = _resolve_service(request)
        max_bytes = (
            service.max_media_bytes
            if service is not None
            else DEFAULT_LIVE_VIEWS_MAX_MEDIA_BYTES
        )
        resp = _media_preflight(request, resolved, max_bytes)
        if resp is not None:
            return resp

        from starlette.responses import FileResponse

        return FileResponse(
            path=resolved.on_disk_path,
            media_type=resolved.content_type,
            headers={
                **_HARDENING_HEADERS,
                **_raw_lane_csp_headers(root_name),
            },
        )

    # Filesystem / project_scoped: serve the bytes via the
    # same fd-read pipeline as the direct lane (TOCTOU
    # containment — see module docstring).
    file_bytes = _fd_read(resolved.on_disk_path, MAX_SERVED_BYTES)
    if file_bytes is None:
        return _uniform_404(request)

    if is_markdown_content_type(resolved.content_type):
        return _render_markdown_response(
            file_bytes, rel_path, nonce=new_csp_nonce()
        )

    # The interactive (Q&A) page carries its OWN per-page CSP (a
    # nonce-gated, sandbox-FREE posture — see
    # :func:`_interactive_page_response`). The lookup runs for the
    # ``reports`` root ONLY; a MISS (or a missing service) falls
    # through to the ordinary root CSP below, byte-for-byte as
    # before.
    interactive = _interactive_page_response(
        request,
        file_bytes,
        resolved.content_type,
        rel_path,
        root_name,
    )
    if interactive is not None:
        return interactive

    # qna-angular-spa asset lane: the non-media serve path (``.js`` /
    # ``.css`` / ``.woff2``) historically carried NO validator, so a
    # ``no-cache`` entry would be a full re-download every load. For an
    # EXEMPT asset root add a content-derived ETag + the conditional-304
    # short-circuit (R-ASSET-PIN / C5.3). ``asset_headers`` stays empty
    # for every other root — their responses are byte-identical to
    # before.
    if asset_headers:
        etag = _content_etag(file_bytes)
        if _if_none_match_hit(request, etag):
            return Response(
                status_code=304,
                headers={
                    **_HARDENING_HEADERS,
                    **asset_headers,
                    "ETag": etag,
                },
            )
        return Response(
            content=file_bytes,
            media_type=resolved.content_type,
            status_code=200,
            headers={
                **_HARDENING_HEADERS,
                **asset_headers,
                "ETag": etag,
                "Content-Length": str(len(file_bytes)),
            },
        )

    return Response(
        content=file_bytes,
        media_type=resolved.content_type,
        status_code=200,
        headers={
            **_HARDENING_HEADERS,
            **_raw_lane_csp_headers(root_name),
            "Content-Length": str(len(file_bytes)),
        },
    )


def _render_board_body(request: Request, csp_nonce: str) -> str:
    """Render the live board body (fetch + assembly, ONE thread hop).

    ari-tools Phase 3. This function is the body of the SINGLE
    ``asyncio.to_thread`` the board route uses: the board service is
    SYNCHRONOUS (a sync SQLAlchemy engine), so the whole fetch +
    assembly runs off the event loop — one crossing, not one per
    service call (each crossing is a thread hop AND re-splits the
    snapshot the page renders from).

    A broken / unavailable board backend degrades to the explicit
    "board backend unavailable" notice (HTTP 200, zero-JS) — NEVER a
    500, never a stack trace.
    """
    from daemon.services.board_view_pages import (
        render_board,
        render_unavailable,
    )
    from daemon.services.board_view_service import (
        DEFAULT_RENDER_LIMIT,
        fetch_board_items,
        fetch_filter_options,
    )

    # The filters — query params, pushed DOWN to the board service.
    # Filters are a VIEW concern, never access control: a passcode
    # holder sees the whole board.
    params = request.query_params
    status = _board_filter_status(params.get("status"))
    project = _board_filter_text(params.get("project"))
    tag = _board_filter_text(params.get("tag"))

    manager = getattr(request.app.state, "manager", None)
    try:
        board_service = getattr(manager, "board_service", None)
    except Exception:  # noqa: BLE001 — a broken manager is "unavailable"
        board_service = None
    if board_service is None:
        # The board backend is not reachable — the explicit notice,
        # never a 500.
        return render_unavailable(csp_nonce=csp_nonce)

    try:
        items, total, truncated = fetch_board_items(
            board_service,
            status=status,
            project_id=project,
            tag=tag,
            limit=DEFAULT_RENDER_LIMIT,
        )
        filter_options = fetch_filter_options(board_service)
        counts = _board_status_counts(items)
        generated_at = _now_iso_utc()
        # A2 (council): the RENDER is inside the guard too — a render
        # exception degrades to the "board backend unavailable" notice,
        # never a public 500.
        return render_board(
            csp_nonce=csp_nonce,
            items=items,
            filter_options=filter_options,
            active_filters={
                "status": status,
                "project": project,
                "tag": tag,
            },
            counts=counts,
            generated_at=generated_at,
            shown=len(items),
            total=total,
            truncated=truncated,
        )
    except Exception as exc:  # noqa: BLE001 — degrade, never 500
        logger.warning("[LiveViews] board render failed: %s", exc)
        return render_unavailable(csp_nonce=csp_nonce)


def _board_filter_status(value: str | None) -> str | None:
    """Return the status filter, or ``None`` when it is unknown.

    An unknown status is IGNORED (never a 500): the board service
    raises ``BoardValidationError`` on an unknown status, and a
    customer typing ``?status=bogus`` must get the unfiltered board,
    not an error page.
    """
    if value is None:
        return None
    text = value.strip()
    if text in ("todo", "in_progress", "blocked", "done", "open"):
        return text
    return None


def _board_filter_text(value: str | None) -> str | None:
    """Return a text filter value, bounded in length.

    An empty / over-long value is ignored (no filter). The bound
    keeps a pathological query string out of the rendered echo.
    """
    if value is None:
        return None
    text = value.strip()
    if not text or len(text) > 200:
        return None
    return text


def _board_status_counts(items) -> dict:
    """Count the rendered rows by status."""
    counts: dict[str, int] = {}
    for item in items:
        key = getattr(item, "status", "") or ""
        counts[key] = counts.get(key, 0) + 1
    return {"statuses": counts}


def _now_iso_utc() -> str:
    """Return the current UTC instant as an ISO-8601 string."""
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def build_router() -> APIRouter:
    """Build the ``/views`` router.

    The router does NOT capture a service at build time — it
    pulls the service from ``app.state`` at request time, so
    the lifespan can wire the real service (with the per-app
    ``TmpImageStore`` + project-workdir resolvers) AFTER
    ``create_app()`` returns and the service becomes available
    for the first request.

    Method surface (P2 of live-view-passcode):

    * Direct lane ``/views/{root}/{rel}``: GET/HEAD only — no
      POST/DELETE/LIST. The read-only contract is enforced at
      the FastAPI layer.
    * Public lane ``/views/public/{root}/{rel}``: GET/HEAD/POST.
      The POST exists ONLY on the public verify path (T2.11
      method-surface test pins the matrix — any other ``/views``
      path × POST → 405/404 uniform).
    * Public asset alias ``/views/public/assets/mermaid/...``:
      GET (and HEAD) only — gate-free, asset-header lockdown.

    **ROUTE-DECLARATION ORDER IS LOAD-BEARING** (architecture-
    recommendation.md D1:26): the public-lane sub-routes are
    declared BEFORE the parametrized
    ``/{root_name}/{rel_path:path}`` handlers — Starlette
    first-match-wins. A naive ordering would let the
    parametrized GET/HEAD match ``/views/public/...`` as
    ``root_name="public", rel_path="..."``, which is the
    reserved-name collision (T2.2). The defensive mirror in
    :func:`_resolve` closes the case where order drifts, but
    the right answer is structural: declare first, match
    first.
    """
    from daemon.services.live_views import (
        PathNotFoundError,
        RootNotFoundError,
        TraversalError,
    )

    router = APIRouter(prefix="/views", tags=["live_views"])

    @router.get(_MERMAID_ASSET_URL_PATH)
    async def get_mermaid_asset(request: Request) -> Response:
        """Serve the vendored mermaid.js bundle.

        Hard-coded path (``/views/assets/mermaid/mermaid.min.js``).
        Lives on the same router as ``/{root_name}/{rel_path:path}``
        so it rides the same auth/OAuth-proxy gate (the
        ``/views`` prefix sits behind the operator-fronted
        proxy per ``docs/runbooks/live-views.md``). Mounted
        BEFORE the catch-all root route below — Starlette
        first-match-wins ordering is load-bearing here.

        The vendored bytes are SHA-256-pinned at vendoring time
        and re-verified per file version via the memoised
        loader (:func:`_vendored_mermaid_asset` — re-read +
        re-hash only when ``(st_mtime_ns, st_size)`` changes);
        a corrupted or missing on-disk asset returns 500
        instead of silently shipping a different bundle to the
        browser. Responses carry a strong ``ETag``; a matching
        ``If-None-Match`` short-circuits to ``304 Not Modified``.
        """
        return _serve_mermaid_asset(request)

    @router.head(_MERMAID_ASSET_URL_PATH)
    async def head_mermaid_asset(request: Request) -> Response:
        """HEAD support for the vendored mermaid.js asset.

        Mirrors the GET handler — same hardening headers, same
        ``ETag``, same ``304 Not Modified`` contract on a
        matching ``If-None-Match``, and on 200 the same body
        length (the memoised record is resolved on HEAD too so
        a corrupted asset is detected on HEAD just as it would
        be on GET). Body bytes are discarded after the
        Content-Length measurement.
        """
        from daemon.services.live_views import (
            _MERMAID_ASSET_PUBLIC_MIME,
            _vendored_mermaid_asset,
        )
        try:
            record = _vendored_mermaid_asset()
        except (FileNotFoundError, RuntimeError):
            return Response(
                status_code=500,
                headers={
                    **_ASSET_HEADERS,
                    **_MERMAID_CORS_HEADERS,
                },
            )
        if _etag_matches(request.headers.get("if-none-match"), record.etag):
            return Response(
                status_code=304,
                headers={
                    **_ASSET_HEADERS,
                    **_MERMAID_CORS_HEADERS,
                    "ETag": record.etag,
                },
            )
        return Response(
            status_code=200,
            headers={
                **_ASSET_HEADERS,
                **_MERMAID_CORS_HEADERS,
                "ETag": record.etag,
                "Content-Type": _MERMAID_ASSET_PUBLIC_MIME,
                "Content-Length": str(len(record.data)),
            },
        )

    async def _resolve(
        request: Request, root_name: str, rel_path: str
    ) -> Response:
        service = _resolve_service(request)
        if service is None or not service.enabled():
            return _uniform_404(request)
        # Defensive layer 3 (architecture-recommendation.md
        # D1:29): the generic (non-public) handler additionally
        # 404s ``root_name == "public"`` even if a future drift
        # let one slip past the registry validator. Reserved-
        # name guard mirroring :func:`_public_resolve`.
        from daemon.services.live_views import (
            ServedFileTooLargeError,
            is_reserved_root_name,
        )

        if is_reserved_root_name(root_name):
            return _uniform_404(request)
        try:
            # REWORK 2026-10-07 (M2): every registered root is
            # now anonymous-resolvable (designer-artifact moved
            # from filesystem-against-calling-instance to
            # project_scoped, so the project is named in the URL,
            # not pulled from ``request.state.instance_id``). The
            # per-instance workdir argument is still accepted on
            # the service signature for OPERATOR-supplied
            # filesystem roots that opt into instance workdir
            # resolution; the seeded three roots do not consult
            # it. We pass ``None`` here — nothing in the daemon
            # ever set ``request.state.instance_id`` anyway, so
            # the prior wiring was a permanent 404 for every
            # anonymous browser hit.
            resolved = service.resolve_for_instance(
                root_name,
                rel_path,
                calling_instance_id=None,
            )
        except (RootNotFoundError, TraversalError, PathNotFoundError):
            return _uniform_404(request)
        except ServedFileTooLargeError as exc:
            return JSONResponse(
                status_code=413,
                content={
                    "error": "file too large",
                    "reason": "exceeds media serve cap",
                    "size_bytes": exc.size_bytes,
                    "max_bytes": exc.max_bytes,
                },
                headers=_HARDENING_HEADERS,
            )
        return resolved

    # ─────────────────────────────────────────────────────────
    # Public passcode lane (P2 of live-view-passcode)
    #
    # ROUTE-DECLARATION ORDER IS LOAD-BEARING
    # (architecture-recommendation.md D1:26): every public
    # route below MUST be declared BEFORE the parametrized
    # ``/{root_name}/{rel_path:path}`` handlers (the HEAD
    # @router.head at :678 and the GET @router.get at :802).
    # Starlette first-match-wins would otherwise route
    # ``/views/public/foo/bar`` through the parametrized
    # handlers with ``root_name="public", rel_path="foo/bar"``
    # — the reserved-name collision (T2.2). The defensive
    # mirror in :func:`_resolve` (``root_name == "public"``
    # collapse) closes the case where order drifts, but the
    # right answer is structural: declare first, match first.
    # ─────────────────────────────────────────────────────────

    # Public asset alias — ``/views/public/assets/mermaid/...``
    # (architecture-recommendation.md D11:130). Gate-FREE — no
    # passcode check, no grant cookie required. The bundle is
    # vendored + lockdown-headered (``_ASSET_HEADERS``) so
    # serving it unauthenticated is inert (no scripts, no
    # forms, no connections, no frames; the existing
    # ``default-src 'none'`` CSP makes it a dead document if
    # rendered directly). Do NOT widen the exemption to
    # ``/views/assets`` (the same locked header set applies
    # there; the gating exemption is exact-prefix on
    # ``/views/public``).
    @router.get("/public/assets/mermaid/mermaid.min.js")
    async def get_public_mermaid_asset(request: Request) -> Response:
        """Public-lane asset alias — gate-free vendored bundle.

        Same vendored bytes as the direct-lane
        ``/views/assets/mermaid/mermaid.min.js`` alias (T2.10);
        served with the SAME ``_ASSET_HEADERS`` lockdown
        (``default-src 'none'`` + nosniff). Public-lane wrapper
        pages (the public ``.mmd`` / ``.mermaid`` viewer)
        reference this mirrored path so the asset fetch rides
        the public-lane exemption in BOTH deployment states
        (architecture-recommendation.md §📌 Deployment Note).
        """
        return _serve_mermaid_asset(request)

    @router.head("/public/assets/mermaid/mermaid.min.js")
    async def head_public_mermaid_asset(request: Request) -> Response:
        """HEAD mirror of :func:`get_public_mermaid_asset`."""
        # Reuse the same logic — the memoised
        # :func:`_vendored_mermaid_asset` record resolves on
        # HEAD too, so a corrupted asset is detected on HEAD
        # just as it would be on GET.
        from daemon.services.live_views import (
            _MERMAID_ASSET_PUBLIC_MIME,
            _vendored_mermaid_asset,
        )
        try:
            record = _vendored_mermaid_asset()
        except (FileNotFoundError, RuntimeError):
            return Response(
                status_code=500,
                headers={
                    **_ASSET_HEADERS,
                    **_MERMAID_CORS_HEADERS,
                },
            )
        if _etag_matches(
            request.headers.get("if-none-match"), record.etag
        ):
            return Response(
                status_code=304,
                headers={
                    **_ASSET_HEADERS,
                    **_MERMAID_CORS_HEADERS,
                    "ETag": record.etag,
                },
            )
        return Response(
            status_code=200,
            headers={
                **_ASSET_HEADERS,
                **_MERMAID_CORS_HEADERS,
                "ETag": record.etag,
                "Content-Type": _MERMAID_ASSET_PUBLIC_MIME,
                "Content-Length": str(len(record.data)),
            },
        )

    async def _public_resolve(
        request: Request, root_name: str, rel_path: str
    ) -> Response | None:
        """Resolve ``(root, rel)`` for the public lane.

        Returns the same :class:`ResolvedTarget` envelope the
        direct lane returns on success, or a uniform 404
        Response on any miss. ``None`` distinguishes "no row
        minted yet" (the verify-handler path collapses to
        uniform 404; the GET path collapses to a renderable
        404 too — the gate never reveals whether a row exists
        on a never-minted path).

        Gate order (architecture-recommendation.md D2:36 +
        §Attack surface :186; cookie FIRST per D5:68 —
        "Valid grant cookies persist through lockout —
        lockout gates the entry lane, not established
        grants", the reviewer-upheld deviation from the
        original 4/5 numbering):

        1. well-formed root / rel
        2. root configured + enabled
        2b. qa-app ASSET EXEMPTION (qna-angular-spa R-ASSET-GATE /
           E9 — root-keyed, ``read_only`` + exact payload path +
           html-free allow-list, or the request falls through): an
           exempt asset resolves through ``resolve_for_instance``
           and is returned WITHOUT touching gates #3-#5. Never reads
           cookies or the operator session.
        3. passcode row exists (any miss → uniform 404; NO
           row is created for unminted paths — ADR T7
           write-amplification pin)
        3b. passcode-as-a-URL-param entry lane (2026-12-19): a
           request carrying a NON-EMPTY ``passcode`` query param
           is an entry attempt — it is verified against the SAME
           row + generation with the SAME primitives the POST lane
           uses (per-IP bucket → locked short-circuit →
           constant-time compare → grant mint / strike). The lane
           CONSUMES the request: on success it 303s to the
           queryless public path (the one-time link is consumed and
           the address bar is cleaned); on failure it renders the
           gate form / locked page exactly as a wrong POST does. A
           request WITHOUT the param continues unchanged.
        4. grant cookie valid? (valid → resolved envelope
           for serving; invalid/absent → fall through)
        5. locked? (returns a locked Response, not None —
           only reached when no valid grant was presented,
           because a valid grant short-circuits at #4)
        """
        from daemon.services.live_views import (
            PathNotFoundError,
            RootNotFoundError,
            ServedFileTooLargeError,
            TraversalError,
            is_reserved_root_name,
            is_well_formed_rel_path,
            is_well_formed_root_name,
        )

        if not is_well_formed_root_name(root_name):
            return _uniform_404(request)
        # Reserved-name mirror (architecture-recommendation.md
        # D1:27 — three-layer guard; the route-side mirror
        # collapses reserved-name misses to uniform 404 even
        # if a future config drift let one slip past the
        # registry validator).
        if is_reserved_root_name(root_name):
            return _uniform_404(request)
        if not is_well_formed_rel_path(rel_path):
            return _uniform_404(request)
        service = _resolve_service(request)
        if service is None or not service.enabled():
            return _uniform_404(request)
        # ── qa-app ASSET EXEMPTION (qna-angular-spa R-ASSET-GATE / E9) ──
        # Placed AFTER the root-name / rel-shape / service-enabled checks
        # (so every syntactic refusal still fires first) and BEFORE gate
        # #3 (the passcode-row existence check) — an injected asset root
        # has no rows, so the gate would 404 every asset.
        #
        # The branch NEVER reads cookies or the operator session, and it
        # serves through the SAME ``resolve_for_instance`` guard chain the
        # granted path uses (path-shape, realpath containment, extension
        # allow-list, regular file, 32 MiB cap, closed MIME map). Every
        # typed miss collapses to the byte-identical uniform 404.
        if _is_exempt_asset_root(service, root_name, request=request):
            try:
                return service.resolve_for_instance(
                    root_name,
                    rel_path,
                    calling_instance_id=None,
                )
            except (
                RootNotFoundError,
                TraversalError,
                PathNotFoundError,
                ServedFileTooLargeError,
            ):
                return _uniform_404(request)
        # Passcode row existence check — gate #3. ANY miss
        # here is uniform 404 (the row existence is NEVER
        # disclosed to the client; no leaked signal even to a
        # holder of the URL).
        passcode_service = _resolve_passcode_service(request)
        if passcode_service is None:
            return _uniform_404(request)
        row = passcode_service.get_row(root_name, rel_path)
        if row is None:
            return _uniform_404(request)
        # ── PASSCODE-AS-A-URL-PARAM ENTRY LANE (2026-12-19) ──
        # Placement: AFTER the passcode-row lookup (gate #3) and
        # BEFORE the grant-cookie check (gate #4) and BEFORE the R1
        # session bypass. Rationale: the one-time link is ALWAYS
        # consumed (the param is verified, never ignored), and the
        # address bar is ALWAYS cleaned (the 303 target is the
        # queryless path). A request WITHOUT the param returns None
        # here and continues with the UNCHANGED flow.
        param_response = await _public_passcode_param_lane(
            request,
            passcode_service,
            row,
            root_name=root_name,
            rel_path=rel_path,
        )
        if param_response is not None:
            return param_response
        # Grant cookie check — gate #4 — runs BEFORE the
        # locked check (architecture-recommendation.md
        # D5:68: "Valid grant cookies persist through
        # lockout — lockout gates the entry lane, not
        # established grants"). The cookie is the
        # higher-trust signal: an established grant
        # represents a customer who already passed the gate;
        # a lockout is for the entry lane (POST verify /
        # first-time GET).
        cipher = getattr(request.app.state, "view_passcode_cipher", None)
        if cipher is not None:
            cookie_token = request.cookies.get("view_grant")
            if cookie_token:
                from daemon.services.view_passcode_service import (
                    parse_grant_cookie,
                )
                try:
                    parse_grant_cookie(
                        cipher=cipher,
                        token=cookie_token,
                        expected_root=root_name,
                        expected_rel=rel_path,
                        expected_generation=_row_generation(row),
                    )
                    # Valid grant → resolve the file content
                    # via the SAME pipeline the direct lane
                    # uses.
                    try:
                        return service.resolve_for_instance(
                            root_name,
                            rel_path,
                            calling_instance_id=None,
                        )
                    except ServedFileTooLargeError as exc:
                        return JSONResponse(
                            status_code=413,
                            content={
                                "error": "file too large",
                                "reason": "exceeds media serve cap",
                                "size_bytes": exc.size_bytes,
                                "max_bytes": exc.max_bytes,
                            },
                            headers=_HARDENING_HEADERS,
                        )
                    except (
                        RootNotFoundError,
                        TraversalError,
                        PathNotFoundError,
                    ):
                        return _uniform_404(request)
                except Exception:
                    # Cookie failure (decrypt / claims /
                    # exp / generation mismatch) — fall
                    # through to the locked check + the
                    # interstitial. Per-request cookie
                    # failures are LOG-ONLY here (no audit
                    # row, write-amplification pin;
                    # architecture-recommendation.md D9:115).
                    pass
        # R1 SESSION BYPASS (GET lane) — views-session-bypass
        # 2026-11-08. A valid operator session serves the view
        # DIRECTLY — the same resolution envelope the granted-cookie
        # path above returns, entered BEFORE the locked check (a
        # valid session, like an established grant cookie, outranks
        # lockout: "lockout gates the entry lane, not established
        # grants", ADR D5:68 — and the bypass mints NOTHING: no
        # grant cookie is written on GET, the write-amplification
        # pin stands). Absent / stale / garbage sessions resolve to
        # None ⇒ EXACTLY the anonymous flow below (locked page /
        # interstitial), unchanged.
        if await resolve_views_session(request) is not None:
            try:
                return service.resolve_for_instance(
                    root_name,
                    rel_path,
                    calling_instance_id=None,
                )
            except ServedFileTooLargeError as exc:
                return JSONResponse(
                    status_code=413,
                    content={
                        "error": "file too large",
                        "reason": "exceeds media serve cap",
                        "size_bytes": exc.size_bytes,
                        "max_bytes": exc.max_bytes,
                    },
                    headers=_HARDENING_HEADERS,
                )
            except (
                RootNotFoundError,
                TraversalError,
                PathNotFoundError,
            ):
                return _uniform_404(request)
        # Locked short-circuit — gate #5. A valid grant
        # would have served above; with no valid grant,
        # the locked view renders the dedicated
        # locked-notice page (HTTP 200, "ask for a fresh
        # link", architecture-recommendation.md V3). No
        # compare, no increment on this path.
        if _row_locked(row):
            return _render_locked_page(request)
        # No valid grant cookie → render the interstitial.
        return None

    async def _public_get(
        request: Request, root_name: str, rel_path: str
    ) -> Response:
        """GET handler for ``/views/public/{root}/{rel}``.

        Gate order (architecture-recommendation.md §Attack
        surface :186 + D2:36; cookie first per D5:68):
        well-formed → root configured → row exists → cookie
        valid? → locked? → interstitial. The CONTENT SERVING
        path reuses the EXISTING ``_resolve`` pipeline
        byte-for-byte, only entered post-grant.
        """
        resolved = await _public_resolve(
            request, root_name, rel_path
        )
        if isinstance(resolved, Response):
            return resolved
        if resolved is None:
            # No valid grant cookie / unminted / locked →
            # render the interstitial. The locked path is
            # caught in ``_public_resolve`` (returns a
            # locked-page Response, which is
            # ``isinstance(resolved, Response)``).
            return _render_interstitial_page(
                request, root_name, rel_path
            )
        # Post-grant: ``resolved`` is a ``ResolvedTarget``;
        # dispatch through the shared serving helper so the
        # public lane gets the same ``.md`` / ``.mmd`` /
        # ``?raw=1`` treatment as the direct lane, with the
        # public asset URL emitted for the mermaid wrappers
        # (T2.10).
        return _serve_resolved_target(
            request, resolved, rel_path, public=True, root_name=root_name
        )

    async def _public_head(
        request: Request, root_name: str, rel_path: str
    ) -> Response:
        """HEAD mirror of :func:`_public_get`.

        HEAD on the public lane never serves content (no
        Content-Length for an interstitial page is meaningful,
        and the ``Content-Length`` of the gated view depends
        on the gate state which the HEAD request doesn't
        carry). The HEAD contract: 200 + ``Content-Length: 0``
        when the gate would serve (so a probe sees the URL is
        reachable), 200 + ``Content-Length: 0`` on the
        interstitial path (so a probe sees the URL is
        reachable too — uniformity is the discipline).
        Locked views: 200 + the locked-page body bytes
        (matches GET).
        """
        resolved = await _public_resolve(
            request, root_name, rel_path
        )
        if isinstance(resolved, Response):
            return resolved
        if resolved is None:
            # No valid grant → interstitial; HEAD returns the
            # headers-only shape with ``Content-Length: 0`` (the
            # body is computed on GET; the HEAD contract is the
            # reachable-or-not signal, not the body).
            return Response(
                status_code=200,
                headers={
                    **_HARDENING_HEADERS,
                    "Content-Length": "0",
                },
            )
        # Granted media: real size + Accept-Ranges (D3).
        from daemon.services.live_views import is_media_extension, extension_for as _ext_for

        if is_media_extension(_ext_for(rel_path)):
            return Response(
                status_code=200,
                headers={
                    **_HARDENING_HEADERS,
                    **_raw_lane_csp_headers(root_name),
                    "Content-Type": resolved.content_type,
                    "Content-Length": str(resolved.size_bytes),
                    "Accept-Ranges": "bytes",
                },
            )
        # Granted non-media. The historical shape is CL 0; the qa-app
        # ASSET lane (qna-angular-spa) MIRRORS the GET response for an
        # exempt root: cache policy, CSP, nosniff, the REAL
        # Content-Length, and the SAME content-derived ETag — and it
        # honours ``If-None-Match`` with a 304 carrying the identical
        # header set GET's 304 carries (B1, Phase-3 review: a HEAD that
        # omits the validator, or that 200s where GET would 304, breaks
        # conditional-caching chains and overstates the entity). The
        # validator stays CONTENT-derived — computed over the same
        # fd-read bytes GET serves, never over a stat. A read failure
        # omits the ETag/length only: GET will 404 the same miss.
        head_headers: dict[str, str] = {"Content-Length": "0"}
        if _is_exempt_asset_root(
            _resolve_service(request), root_name, request=request
        ):
            asset_headers = _asset_lane_headers(rel_path)
            from daemon.services.live_views import MAX_SERVED_BYTES

            head_bytes = _fd_read(resolved.on_disk_path, MAX_SERVED_BYTES)
            if head_bytes is not None:
                etag = _content_etag(head_bytes)
                if _if_none_match_hit(request, etag):
                    return Response(
                        status_code=304,
                        headers={
                            **_HARDENING_HEADERS,
                            **asset_headers,
                            "ETag": etag,
                        },
                    )
                head_headers = {
                    **asset_headers,
                    "ETag": etag,
                    "Content-Length": str(len(head_bytes)),
                    # S9 (round-2 review of 2eff01759): mirror GET's
                    # Content-Type — a HEAD probe should see the SAME
                    # entity headers GET serves, MIME included.
                    "Content-Type": resolved.content_type,
                }
            else:
                head_headers = {**asset_headers, **head_headers}
        return Response(
            status_code=200,
            headers={
                **_HARDENING_HEADERS,
                **head_headers,
            },
        )

    async def _grant_success_response(
        request: Request,
        passcode_service: "ViewPasscodeService",
        row: "LiveViewPasscode",
        *,
        root_name: str,
        rel_path: str,
        ip: str,
        actor: str | None,
        location: str | None = None,
    ) -> Response:
        """Mint the grant cookie + 303 — the SINGLE success block.

        Extracted VERBATIM from the verify handler's OK branch
        (views-session-bypass R1, 2026-11-08) so BOTH entry lanes —
        the passcode compare (actor=None) and the R1 session bypass
        (actor=the session subject) — mint byte-identical grants:

        * ``issue_grant_cookie`` with the row's generation and the
          configured TTL (identical attributes: Path-scoped to the
          exact queryless view URL, ``HttpOnly; Secure;
          SameSite=Lax``, 24h default);
        * the ``grant`` audit row (D9:115 closed action set; the
          session lane records the operator subject as the actor —
          log-only on audit failure);
        * the cipher-missing fail-closed uniform 404;
        * the plain-HTTP secure-context page (a ``Secure`` cookie
          cannot be stored on plain HTTP — D6:79, never a redirect
          loop);
        * the 303 See Other (PRG) back to the full view URL.

        NO compare, NO strike, NO limiter touch happens here — the
        caller decides authority (passcode OK / valid session) and
        this block only mints.

        ``location`` (passcode-url-param lane, 2026-12-19): the
        ``Location`` header of the 303. ``None`` (the default) keeps
        the historical behaviour byte-identically — the same-URL
        PRG target built by :func:`_request_public_url_path` — so
        the POST lane and the R1 session bypass are UNCHANGED. The
        URL-param lane passes the QUERYLESS public path
        (:func:`_grant_cookie_path`): the one-time link is consumed
        and the address bar is cleaned, so the secret never rides
        along in the redirect.
        """
        from daemon.services.view_passcode_service import (
            issue_grant_cookie,
        )

        cipher = getattr(
            request.app.state, "view_passcode_cipher", None
        )
        ttl_seconds = getattr(
            request.app.state,
            "view_passcode_grant_ttl_seconds",
            86400,
        )
        if cipher is None:
            # Cipher missing → fail-closed. The cookie
            # cannot be issued safely; collapse to
            # uniform 404.
            return _uniform_404(request)
        token = issue_grant_cookie(
            cipher=cipher,
            root_name=root_name,
            rel_path=rel_path,
            generation=_row_generation(row),
            ttl_seconds=int(ttl_seconds),
        )
        # Audit row — successful verify emits ``grant``
        # (architecture-recommendation.md D9:115 —
        # the closed action set). The session lane passes
        # the operator subject as ``actor``; the passcode
        # lane passes None (the customer is anonymous).
        try:
            passcode_service.append_audit(
                root_name,
                rel_path,
                _row_generation(row),
                action="grant",
                actor=actor,
                ip=ip,
            )
        except Exception:
            # Audit write failure is LOG-ONLY; never
            # break the customer flow on an audit
            # hiccup.
            logger.warning(
                "[LiveViews] grant audit append failed "
                "for root=%s rel=%s",
                root_name,
                rel_path,
            )
        # Cookie Path = the EXACT queryless public view
        # path (tightest scope; architecture-
        # recommendation.md D6:73 — NOT the
        # ``/views/public`` prefix). RFC 6265 §5.1.4
        # path-matching compares the Path attribute
        # against the request PATH only — the query is
        # never part of the match (ADR D6:76 "cookie
        # Path matching is query-insensitive"). A query-
        # bearing Path attribute would match NO request:
        # correct passcode → 303 → cookie never sent →
        # infinite interstitial loop for query-bearing
        # entry URLs (?raw=1, utm). The query lives ONLY
        # in the 303 ``Location`` below and the form
        # action.
        cookie_path = _grant_cookie_path(root_name, rel_path)
        # On plain HTTP the ``Secure`` flag blocks
        # cookie storage on the browser
        # (architecture-recommendation.md D6:79).
        # Detect and render the explicit
        # secure-context message — never a redirect
        # loop.
        #
        # LOOPBACK EXEMPTION (2026-11-12): an EXACT loopback
        # ``Host`` (``localhost`` / ``127.0.0.1`` / ``::1`` /
        # ``::ffff:127.0.0.1``) over plain HTTP is served,
        # but ONLY when the TCP peer (``request.scope["client"]``,
        # see ``_is_loopback_https_exempt``) is loopback too —
        # fail-closed when peer info is missing. Browsers treat
        # those origins as potentially-trustworthy secure
        # contexts and DO store the ``Secure`` grant cookie
        # there, so the hazard this block exists for does not
        # apply. Every NON-loopback host — and any non-loopback
        # peer spelling a loopback ``Host`` — keeps the
        # historical rejection BYTE-IDENTICAL (see
        # ``_secure_context_satisfied``).
        if not _secure_context_satisfied(request):
            return _render_secure_context_page(
                request, csp_nonce=_public_csp_nonce()
            )
        response = Response(
            status_code=303,
            headers={
                **_HARDENING_HEADERS,
                # Location = the FULL view URL the
                # customer just POSTed from — query
                # included verbatim (same-URL POST →
                # PRG; D6:78). NOT the cookie path.
                #
                # ``location`` (passcode-url-param lane): the
                # URL-param lane overrides it with the QUERYLESS
                # public path — the one-time link is consumed and
                # the address bar is cleaned. ``None`` (the
                # default) keeps the POST / session-bypass
                # behaviour byte-identical.
                "Location": (
                    location
                    if location is not None
                    else _request_public_url_path(
                        request, root_name, rel_path
                    )
                ),
                "Set-Cookie": _build_grant_cookie_value(
                    token=token,
                    path=cookie_path,
                    ttl_seconds=int(ttl_seconds),
                ),
            },
        )
        # The grant cookie keeps the ``Secure`` flag (see
        # ``_build_grant_cookie_value``), so a non-loopback
        # plain-HTTP request never reaches this success branch
        # — the explicit secure-context page above is its only
        # outcome. Loopback plain-HTTP requests ARE served
        # here (the loopback HTTPS exemption), and the
        # ``Secure`` flag is still honored by browsers on
        # those potentially-trustworthy origins.
        return response

    async def _public_passcode_param_lane(
        request: Request,
        passcode_service: "ViewPasscodeService",
        row: "LiveViewPasscode",
        *,
        root_name: str,
        rel_path: str,
    ) -> Response | None:
        """The passcode-as-a-URL-param entry lane.

        A public-lane request that carries a NON-EMPTY ``passcode``
        query param is an ENTRY ATTEMPT: the one-time link shape
        (``/views/public/<root>/<rel>?passcode=<code>``). The lane
        verifies the presented code with the SAME primitives the POST
        verify lane uses — the per-IP ``VerifyRateLimiter`` bucket,
        the constant-time compare, the atomic strike counter, the
        closed audit action set — against the SAME row + generation.

        Return value:

        * a ``Response`` — the lane CONSUMED the request (the param
          was present and non-empty). The caller MUST return it
          verbatim; the normal flow does not continue.
        * ``None`` — the param was MISSING or EMPTY: the request is
          NOT an entry attempt and the caller continues with the
          UNCHANGED flow (the gate form, NO strike, NO bucket
          consumption).

        The ordering mirrors the POST entry lane exactly:

        1. per-IP bucket (429 page; consumes NEITHER a strike NOR a
           row-strike — the bucket is BEFORE the counter, T5(a));
        2. locked short-circuit (locked page; NO compare, NO
           increment — the POST lane's explicit ``_row_locked``
           short-circuit);
        3. constant-time compare;
        4. OK → the SINGLE-HOMED grant mint
           (:func:`_grant_success_response`) + a 303 to the
           QUERYLESS public path (the one-time link is consumed and
           the address bar is cleaned);
        5. wrong → the strike counter increments EXACTLY as a wrong
           POST does (same ``record_failure`` call, the same
           10-strike ceiling, the same ``deny`` audit row, the same
           counter-snapshot-only log line), then the locked page when
           the strike just flipped the lock, else the failure page.

        NO CSRF origin check here — this lane is a NAVIGATION entry
        (the link is followed from anywhere, including an external
        mail client), so the same-host Origin/Referer gate of the
        POST lane would refuse every legitimate one-time link. The
        secret IS the authorization; the durable strike lock is the
        brute-force control (identical to the POST lane).

        Logging hygiene (D11:131): NEVER the submitted passcode,
        NEVER a grant token, NEVER a ciphertext — the deny line
        carries the counter snapshot ONLY.
        """
        from daemon.services.view_passcode_service import (
            VerifyOutcome,
        )

        presented = request.query_params.get("passcode")
        if not presented:
            # Missing / empty param ⇒ NOT an entry attempt. The
            # flow is UNCHANGED (gate form, NO strike, NO bucket
            # consumption).
            return None

        # Per-IP bucket — the SAME seam as the POST entry lane
        # (architecture-recommendation.md §Attack surface :186).
        # An over-budget IP gets the 429 page WITHOUT touching the
        # strike counter (binding T5 interplay pin a).
        limiter = _resolve_verify_rate_limiter(request)
        ip = _client_ip_for_bucket(request)
        if limiter is not None and not limiter.check(ip):
            return _render_rate_limited_page(request)

        # Locked short-circuit — NO compare, NO increment (the POST
        # lane's gate #3 posture, architecture-recommendation.md
        # D5:65).
        if _row_locked(row):
            return _render_locked_page(request)

        # Constant-time compare — the SAME primitive the POST lane
        # uses. ``presented`` is always a ``str`` here (the query
        # param API yields strings), so the POST lane's ``TypeError``
        # branch has no analogue.
        try:
            outcome = passcode_service.verify(row, presented)
        except Exception:
            # Rotation-fail / cipher unavailable / any decryption
            # exception — the canonical primitive is "regeneration
            # required". NEVER a 500; render the interstitial with
            # the generic error so the customer can retry once the
            # owner has refreshed.
            logger.warning(
                "[LiveViews] public verify rotation-fail "
                "for root=%s rel=%s",
                root_name,
                rel_path,
            )
            return _render_failure_page(
                request, root_name, rel_path
            )

        if outcome == VerifyOutcome.OK:
            # Success — the SINGLE-HOMED mint block (the POST lane
            # and the R1 session bypass enter the SAME block, so
            # the grants are byte-identical). The 303 targets the
            # QUERYLESS public path: the one-time link is consumed
            # and the address bar is cleaned — the secret never
            # rides along in the redirect.
            return await _grant_success_response(
                request,
                passcode_service,
                row,
                root_name=root_name,
                rel_path=rel_path,
                ip=ip,
                actor=None,
                location=_grant_cookie_path(root_name, rel_path),
            )

        if outcome == VerifyOutcome.LOCKED:
            # Race — the row locked between the short-circuit above
            # and the compare. NO increment (the POST lane's
            # posture); the locked page is the outcome.
            return _render_locked_page(request)

        # Wrong code — the counter increments EXACTLY as a wrong
        # POST does. The bucket AND the strike both fire (binding
        # T5 interplay pin c).
        try:
            attempts, locked_now = passcode_service.record_failure(
                root_name,
                rel_path,
                ip=ip,
                actor=None,
            )
        except Exception:
            attempts, locked_now = -1, False
        # Audit row — wrong verify emits ``deny``
        # (architecture-recommendation.md D9:115) — the SAME action
        # the POST lane emits.
        try:
            passcode_service.append_audit(
                root_name,
                rel_path,
                _row_generation(row),
                action="deny",
                actor=None,
                ip=ip,
            )
        except Exception:
            logger.warning(
                "[LiveViews] deny audit append failed for "
                "root=%s rel=%s",
                root_name,
                rel_path,
            )
        # LOG: counter snapshot only — NEVER the submitted
        # passcode, NEVER the ciphertext
        # (architecture-recommendation.md D11:131).
        logger.info(
            "[LiveViews] public verify denied for "
            "root=%s rel=%s attempts=%s",
            root_name,
            rel_path,
            attempts if attempts >= 0 else "n/a",
        )
        # If the strike just flipped the lock, render the locked
        # page instead of the generic failure
        # (architecture-recommendation.md V3 — HTTP 200 with
        # notice). The response body never discloses the count
        # (architecture-recommendation.md D2:40).
        if locked_now:
            return _render_locked_page(request)
        return _render_failure_page(
            request, root_name, rel_path
        )

    async def _public_post(
        request: Request, root_name: str, rel_path: str
    ) -> Response:
        """POST handler — verify customer-entered passcode.

        Ordered per architecture-recommendation.md §Attack
        surface :186: per-IP bucket (429, fail-open) →
        unminted → uniform 404 (NO row created) → locked
        short-circuit (locked page; no compare, no increment)
        → constant-time compare → success: grant cookie + 303
        See Other (PRG) back to the same URL; failure:
        re-render interstitial with a generic error.

        Logging hygiene (architecture-recommendation.md
        D11:131): NEVER log the submitted passcode, grant
        tokens, or ciphertexts; wrong-passcode log lines
        carry the counter snapshot only; the strike count is
        NEVER disclosed in any response body pre-lock
        (architecture-recommendation.md D2:40 — never aid
        multi-IP grinding).

        CSRF (architecture-recommendation.md D6:77): the
        cheap same-host Origin/Referer check, applied when
        the header is present. Mismatch → 403 generic.
        """
        from daemon.services.view_passcode_service import (
            VerifyOutcome,
        )

        # Service presence — fail-closed (uniform 404) on
        # misconfigured lifespan / disabled subsystem.
        passcode_service = _resolve_passcode_service(request)
        if passcode_service is None:
            return _uniform_404(request)

        # R1 SESSION BYPASS (POST lane) — views-session-bypass
        # 2026-11-08. A valid operator session + a minted row ⇒
        # grant + 303 identical to a successful passcode POST, with
        # NO passcode submitted and NO run through gates #1/#3/#4/#5
        # (never rate-limited, never locked-out, never origin-checked,
        # never a compare). Placement is BEFORE the rate limiter so a
        # valid session is never throttled; an UNMINTED / unknown path
        # yields the SAME uniform 404 a sessionless prober gets (the
        # information-leak posture is unchanged for session holders).
        # Anything that fails session resolution (absent / stale /
        # garbage cookie) lands in ``None`` and falls through to the
        # EXACT anonymous chain below — byte-identical semantics.
        session_ctx = await resolve_views_session(request)
        if session_ctx is not None:
            session_row = passcode_service.get_row(root_name, rel_path)
            if session_row is None:
                return _uniform_404(request)
            return await _grant_success_response(
                request,
                passcode_service,
                session_row,
                root_name=root_name,
                rel_path=rel_path,
                ip=_client_ip_for_bucket(request),
                actor=session_ctx.subject,
            )

        # Per-IP bucket — gate #1 (ADR §Attack surface :186).
        # The bucket throttles the lane BEFORE any row lookup
        # or compare; an over-budget IP gets the 429 page
        # WITHOUT touching the strike counter (binding T5
        # interplay pin a).
        limiter = _resolve_verify_rate_limiter(request)
        ip = _client_ip_for_bucket(request)
        if limiter is not None and not limiter.check(ip):
            return _render_rate_limited_page(request)

        # Row lookup — gate #2 (unminted → uniform 404, NO
        # row created; architecture-recommendation.md D2:36).
        row = passcode_service.get_row(root_name, rel_path)
        if row is None:
            return _uniform_404(request)

        # Locked short-circuit — gate #3. No compare, no
        # increment (architecture-recommendation.md D5:65).
        if _row_locked(row):
            return _render_locked_page(request)

        # CSRF — gate #4 (architecture-recommendation.md
        # D6:77). Only applied when the header is present
        # (a missing Origin / Referer is NOT a CSRF block —
        # some clients omit them; the binding posture is
        # "same-host check when header present"). R2
        # (views-session-bypass 2026-11-08): the check is
        # navigation-correct now (null Origin, forwarded
        # hosts, www/apex, operator audience); R3: browsers
        # get the HTML 403, programmatic consumers keep the
        # JSON envelope byte-for-byte.
        if not _same_host_origin_check(request):
            return _forbidden_response(request)

        # Read the customer-entered passcode from the form
        # body. The form action = same URL (architecture-
        # recommendation.md D6:78); the field name is
        # ``code`` (the interstitial template emits it).
        try:
            form = await request.form()
        except Exception:
            # A malformed multipart body (not a form) —
            # generic failure path, no body leak.
            return _render_failure_page(
                request, root_name, rel_path
            )
        presented = form.get("code")
        if not isinstance(presented, str):
            # Missing / non-string — generic failure. The
            # verify() method raises TypeError on non-str
            # input; we map to the failure page BEFORE the
            # call so the strike counter is never touched
            # on a malformed form (the binding posture:
            # only a real compare attempt consumes a
            # strike).
            return _render_failure_page(
                request, root_name, rel_path
            )

        # Constant-time compare — gate #5.
        try:
            outcome = passcode_service.verify(row, presented)
        except TypeError:
            # Non-str ``presented`` (defensive; the
            # ``isinstance`` check above already collapses
            # this). Map to the failure page WITHOUT a
            # strike increment — the binding posture is
            # "only a real compare attempt counts".
            return _render_failure_page(
                request, root_name, rel_path
            )
        except Exception:
            # Rotation-fail / cipher unavailable / any
            # decryption exception — the canonical
            # primitive is "regeneration required". NEVER
            # a 500; render the interstitial with the
            # generic error so the customer can retry once
            # the owner has refreshed.
            logger.warning(
                "[LiveViews] public verify rotation-fail "
                "for root=%s rel=%s",
                root_name,
                rel_path,
            )
            return _render_failure_page(
                request, root_name, rel_path
            )

        if outcome == VerifyOutcome.OK:
            # Success — issue the grant cookie + 303 See
            # Other (PRG; the customer is sent back to the
            # same URL via GET, which then short-circuits
            # through the cookie gate to the served view).
            # The mint block is SINGLE-HOMED in
            # :func:`_grant_success_response` — the R1
            # session bypass (above) enters the SAME block
            # so both entry lanes mint byte-identical
            # grants.
            return await _grant_success_response(
                request,
                passcode_service,
                row,
                root_name=root_name,
                rel_path=rel_path,
                ip=ip,
                actor=None,
            )

        # Wrong code — gate #6. Increment the strike
        # counter (atomic in the service; the lockout
        # audit row is emitted in the SAME transaction
        # on the 10th strike). The bucket AND the strike
        # both fire (binding T5 interplay pin c).
        try:
            attempts, locked_now = passcode_service.record_failure(
                root_name,
                rel_path,
                ip=ip,
                actor=None,
            )
        except Exception:
            attempts, locked_now = -1, False
        # Audit row — wrong verify emits ``deny``
        # (architecture-recommendation.md D9:115).
        try:
            passcode_service.append_audit(
                root_name,
                rel_path,
                _row_generation(row),
                action="deny",
                actor=None,
                ip=ip,
            )
        except Exception:
            logger.warning(
                "[LiveViews] deny audit append failed for "
                "root=%s rel=%s",
                root_name,
                rel_path,
            )
        # LOG: counter snapshot only — NEVER the
        # submitted passcode, NEVER the ciphertext
        # (architecture-recommendation.md D11:131).
        logger.info(
            "[LiveViews] public verify denied for "
            "root=%s rel=%s attempts=%s",
            root_name,
            rel_path,
            attempts if attempts >= 0 else "n/a",
        )
        # If the strike just flipped the lock, render the
        # locked page instead of the generic failure
        # (architecture-recommendation.md V3 — HTTP 200
        # with notice; architect sign-off D2/R11). The
        # strike counter + lock audit row is the durable
        # signal; the response body never discloses the
        # count (architecture-recommendation.md D2:40).
        if locked_now:
            return _render_locked_page(request)
        return _render_failure_page(
            request, root_name, rel_path
        )

    # ─────────────────────────────────────────────────────────────
    # ari-tools Phase 3 — the LIVE BOARD view.
    #
    # 🔴 MOUNT ORDER IS LOAD-BEARING. Starlette matches routes in
    # DECLARATION order (first match wins), so this route MUST be
    # declared BEFORE the public catch-all GET below. Declared after
    # it, the catch-all would swallow ``/views/public/board/index.html``
    # and the board would never render.
    #
    # The failure mechanism if the order is wrong is NOT "the
    # catch-all resolves board as a file": ``_public_resolve`` rejects
    # the RESERVED root name ``board`` at its mirror FIRST (uniform
    # 404) — same 404, different mechanism.
    #
    # The gate mirrors ``_public_resolve`` MINUS the file resolution,
    # PLUS the board render. The reserved-name check is deliberately
    # NOT applied here: ``board`` IS the reserved name this route
    # owns. The verify POST rides the EXISTING catch-all POST
    # unchanged — the catch-all consults neither the reserved-name
    # list nor the registered-root list, which is exactly what lets
    # the reserved ``board`` name verify.
    # ─────────────────────────────────────────────────────────────

    async def _board_gate(request: Request) -> Response | None:
        """Return a Response when the board may NOT be served, else None.

        ``None`` means "granted — render the board". Every early
        return is a uniform 404 (no row minted / subsystem off /
        service not wired) or the locked / interstitial page.
        """
        service = _resolve_service(request)
        if service is None or not service.enabled():
            return _uniform_404(request)
        passcode_service = _resolve_passcode_service(request)
        if passcode_service is None:
            return _uniform_404(request)
        row = passcode_service.get_row("board", "index.html")
        if row is None:
            # GET NEVER mints (the write-amplification pin) — an
            # unminted board is indistinguishable from any other
            # miss: the uniform 404, byte-identical.
            return _uniform_404(request)
        # ── PASSCODE-AS-A-URL-PARAM ENTRY LANE (2026-12-19) ──
        # The SAME placement as the file lane: after the row
        # lookup, before the grant-cookie check and before the R1
        # session bypass — the one-time link is always consumed and
        # the address bar is always cleaned. A request WITHOUT the
        # param returns None here and continues with the UNCHANGED
        # flow.
        param_response = await _public_passcode_param_lane(
            request,
            passcode_service,
            row,
            root_name="board",
            rel_path="index.html",
        )
        if param_response is not None:
            return param_response
        # Grant cookie — a valid grant short-circuits to the render;
        # an absent / invalid / stale-generation cookie falls through
        # to the locked / interstitial branch (log-only, no audit row).
        cipher = getattr(request.app.state, "view_passcode_cipher", None)
        if cipher is not None:
            cookie_token = request.cookies.get("view_grant")
            if cookie_token:
                from daemon.services.view_passcode_service import (
                    parse_grant_cookie,
                )

                try:
                    parse_grant_cookie(
                        cipher=cipher,
                        token=cookie_token,
                        expected_root="board",
                        expected_rel="index.html",
                        expected_generation=_row_generation(row),
                    )
                    return None
                except Exception:
                    # Cookie failure (decrypt / claims / exp /
                    # generation mismatch) — fall through to the
                    # locked check + the interstitial. LOG-ONLY (no
                    # audit row) — the same posture as
                    # ``_public_resolve``.
                    pass
        # R1 SESSION BYPASS (board lane) — views-session-bypass
        # 2026-11-08. A valid operator session renders the board
        # directly (``None`` = granted) — the same render the
        # granted-cookie path gets: 200, ``page_headers`` (no-store
        # + nonce CSP). Entered BEFORE the locked check (a valid
        # session, like an established grant cookie, outranks lockout:
        # "lockout gates the entry lane, not established grants",
        # ADR D5:68 posture). NO grant is minted on GET — the
        # write-amplification pin stands; the board keeps gating
        # future anonymous sessions by passcode. A stale / garbage
        # session resolves to ``None`` ⇒ the anonymous flow below,
        # byte-identical.
        if await resolve_views_session(request) is not None:
            return None
        if _row_locked(row):
            return _render_locked_page(request)
        return _render_interstitial_page(request, "board", "index.html")

    @router.get("/public/board/index.html")
    async def get_public_board(request: Request) -> Response:
        """GET the LIVE board — server-rendered from the DB, always fresh.

        The board is NOT a file: it is rendered from the board service
        on EVERY request, so a reader always sees the current rows
        (statuses, tags, due dates, the notes timeline). The response
        carries the STRICT CSP set (no script, nonce'd style) and
        ``Cache-Control: no-store``.
        """
        blocked = await _board_gate(request)
        if blocked is not None:
            return blocked
        nonce = _public_csp_nonce()
        body = await asyncio.to_thread(
            _render_board_body,
            request,
            nonce,
        )
        from daemon.services.view_passcode_pages import page_headers

        return Response(
            content=body,
            status_code=200,
            # The page headers ALONE — NEVER merged with
            # ``_HARDENING_HEADERS`` (the merge-order trap would let
            # ``private, max-age=60`` beat ``no-store``).
            headers=page_headers(csp_nonce=nonce),
        )

    @router.head("/public/board/index.html")
    async def head_public_board(request: Request) -> Response:
        """HEAD the LIVE board — the board's own route, headers only.

        FastAPI adds NO implicit HEAD for a GET route: a missing
        board HEAD would fall through to the public HEAD catch-all
        and return a JSON-ish response. This route shares the GET
        handler's gate and returns the board's headers with no body.
        """
        blocked = await _board_gate(request)
        if blocked is not None:
            return blocked
        from daemon.services.view_passcode_pages import page_headers

        nonce = _public_csp_nonce()
        return Response(
            content=b"",
            status_code=200,
            headers=page_headers(csp_nonce=nonce),
        )

    @router.get("/public/{root_name}/{rel_path:path}")
    async def get_public_view(
        root_name: str, rel_path: str, request: Request
    ) -> Response:
        return await _public_get(request, root_name, rel_path)

    @router.head("/public/{root_name}/{rel_path:path}")
    async def head_public_view(
        root_name: str, rel_path: str, request: Request
    ) -> Response:
        return await _public_head(request, root_name, rel_path)

    @router.post("/public/{root_name}/{rel_path:path}")
    async def post_public_verify(
        root_name: str, rel_path: str, request: Request
    ) -> Response:
        return await _public_post(request, root_name, rel_path)

    @router.head("/{root_name}/{rel_path:path}")
    async def head_view(
        root_name: str, rel_path: str, request: Request
    ) -> Response:
        resolved = await _resolve(request, root_name, rel_path)
        if isinstance(resolved, Response):
            return resolved
        # Filesystem / project_scoped: stat already happened in
        # the service. tmp_images: REWORK 2026-10-07 (m4) — the
        # service's ``_resolve_tmp_images`` now uses
        # ``stat_with_meta`` (no blob read at resolve time),
        # so the HEAD handler can return content_type + size
        # WITHOUT re-opening the store. The ``Content-Length``
        # is the fstat'd size; the blob is read on the GET
        # path only.
        if resolved.root_type == "tmp_images":
            return Response(
                status_code=200,
                headers={
                    **_HARDENING_HEADERS,
                    "Content-Type": resolved.content_type,
                    "Content-Length": str(resolved.size_bytes),
                },
            )
        # Phase 3: ``.mmd`` / ``.mermaid`` (case-insensitive on
        # the URL — the extension is already lowercased by
        # ``extension_for`` before reaching here) WITHOUT
        # ``?raw=1`` returns the wrapper page. The wrapper
        # content is independent of the file bytes (the
        # wrapper fetches the source itself via ``?raw=1``),
        # so the HEAD Content-Length matches the GET body.
        from daemon.services.live_views import (
            extension_for,
            is_mermaid_extension,
            new_csp_nonce,
        )

        if is_mermaid_extension(extension_for(rel_path)) and not _wants_raw_query(
            request
        ):
            return Response(
                status_code=200,
                headers={
                    **_HARDENING_HEADERS,
                    "Content-Type": "text/html; charset=utf-8",
                    "Content-Length": str(
                        len(
                            _render_mermaid_wrapper_body(
                                rel_path, nonce=new_csp_nonce()
                            )
                        )
                    ),
                },
            )
        # Phase 2: ``.md`` files wrap into a per-response HTML
        # page whose size depends on the wrapper template +
        # markdown content. The HEAD handler must return a
        # Content-Length that matches the GET body — we render
        # the wrapper once (with a stable test-friendly
        # nonce) just to measure it, then throw the body
        # away. The cost is the same fd-read + utf-8 decode the
        # GET path does; for a HEAD request this is wasted
        # work but keeps the contract consistent.
        from daemon.services.live_views import (
            MAX_SERVED_BYTES,
            is_markdown_content_type,
            render_markdown_wrapper,
            render_markdown_wrapper_with_mermaid,
            markdown_wrapper_uses_mermaid,
        )

        if is_markdown_content_type(resolved.content_type):
            try:
                file_bytes = _fd_read(resolved.on_disk_path, MAX_SERVED_BYTES)
                if file_bytes is None:
                    return _uniform_404(request)
                markdown_text = file_bytes.decode(
                    "utf-8", errors="replace"
                )
                if markdown_wrapper_uses_mermaid(markdown_text):
                    body, headers = render_markdown_wrapper_with_mermaid(
                        rel_path=rel_path,
                        markdown_text=markdown_text,
                        nonce=new_csp_nonce(),
                    )
                else:
                    body, headers = render_markdown_wrapper(
                        rel_path=rel_path,
                        markdown_text=markdown_text,
                        nonce=new_csp_nonce(),
                    )
                return Response(
                    status_code=200,
                    headers={
                        **_HARDENING_HEADERS,
                        **{k: v for k, v in headers.items() if k != "X-Content-Type-Options" and k != "Cache-Control"},
                        "Content-Type": "text/html; charset=utf-8",
                        "Content-Length": str(
                            len(body.encode("utf-8"))
                        ),
                    },
                )
            except Exception:
                # The HEAD path is best-effort: if the
                # wrapper render blows up for any reason we
                # collapse to the headers-only response so
                # the client sees a consistent shape.
                return Response(
                    status_code=200,
                    headers={
                        **_HARDENING_HEADERS,
                        "Content-Type": "text/html; charset=utf-8",
                        "Content-Length": "0",
                    },
                )
        from daemon.services.live_views import is_media_extension, extension_for as _ext_for

        if is_media_extension(_ext_for(rel_path)):
            return Response(
                status_code=200,
                headers={
                    **_HARDENING_HEADERS,
                    **_raw_lane_csp_headers(root_name),
                    "Content-Type": resolved.content_type,
                    "Content-Length": str(resolved.size_bytes),
                    "Accept-Ranges": "bytes",
                },
            )

        return Response(
            status_code=200,
            headers={
                **_HARDENING_HEADERS,
                "Content-Type": resolved.content_type,
                "Content-Length": str(resolved.size_bytes),
            },
        )

    @router.get("/{root_name}/{rel_path:path}")
    async def get_view(
        root_name: str, rel_path: str, request: Request
    ) -> Response:
        resolved = await _resolve(request, root_name, rel_path)
        if isinstance(resolved, Response):
            return resolved

        if resolved.root_type == "tmp_images":
            # REWORK 2026-10-07 (m4): the public
            # ``LiveViewsService.open_tmp_image`` is the
            # seam — the router no longer reaches into the
            # service's private ``_tmp_image_store``. The
            # service catches store errors and returns None;
            # we collapse None to the uniform 404.
            service = _resolve_service(request)
            open_result = (
                service.open_tmp_image(rel_path.strip())
                if service is not None
                else None
            )
            if open_result is None:
                return _uniform_404(request)
            data, content_type, _sha = open_result
            return Response(
                content=data,
                media_type=content_type,
                status_code=200,
                headers={
                    **_HARDENING_HEADERS,
                    "Content-Length": str(len(data)),
                },
            )

        # Phase 3: ``.mmd`` / ``.mermaid`` interception. The
        # interception runs BEFORE the file-read path so the
        # wrapper page is returned without ever opening the
        # file (the wrapper fetches the source itself via
        # ``?raw=1``). ``?raw=1`` short-circuits to the
        # raw-byte path below (extension-typed MIME, identical
        # to the pre-Pinkage raw serving). Case-insensitive
        # — the extension is already lowercased by
        # ``extension_for`` before reaching here.
        from daemon.services.live_views import (
            extension_for,
            is_mermaid_extension,
            new_csp_nonce,
        )

        if is_mermaid_extension(extension_for(rel_path)) and not _wants_raw_query(
            request
        ):
            return _render_mermaid_response(
                rel_path, nonce=new_csp_nonce()
            )

        # Filesystem / project_scoped: serve the bytes. REWORK
        # 2026-10-07 (M4): fd-based read with ``O_NOFOLLOW`` →
        # ``fstat`` → size-cap re-check → ``os.read`` (capped to
        # the fstat size). Closes the final-component symlink-
        # swap race AND the size-cap race that the prior
        # ``Path.read_bytes()`` shape exposed (the second open
        # could see a different file than the service's resolve
        # + stat + size-check saw).
        from daemon.services.live_views import (
            MAX_SERVED_BYTES,
            is_markdown_content_type,
            is_media_extension,
            extension_for as _ext_for,
            new_csp_nonce,
        )

        if is_media_extension(_ext_for(rel_path)):
            # Media lane (D3): Range-capable via FileResponse.
            # ``_media_preflight`` owns the fd open + fstat cap
            # check + the RFC-7233 416 pre-emption (the SAME
            # helper the public lane uses — no second copy).
            service = _resolve_service(request)
            max_bytes = (
                service.max_media_bytes
                if service is not None
                else DEFAULT_LIVE_VIEWS_MAX_MEDIA_BYTES
            )
            resp = _media_preflight(request, resolved, max_bytes)
            if resp is not None:
                return resp
            from starlette.responses import FileResponse

            return FileResponse(
                path=resolved.on_disk_path,
                media_type=resolved.content_type,
                headers={
                    **_HARDENING_HEADERS,
                    **_raw_lane_csp_headers(root_name),
                },
            )

        file_bytes = _fd_read(resolved.on_disk_path, MAX_SERVED_BYTES)
        if file_bytes is None:
            # Vanishingly rare (concurrent swap, concurrent
            # unlink, race that the kernel rejected at
            # ``O_NOFOLLOW`` open time, etc.) — uniform 404, no
            # stack trace leak.
            return _uniform_404(request)

        # Phase 2: content-aware rendering. ``.md`` files get
        # the HTML wrapper (renderer + sanitizer via pinned CDN,
        # CSP nonce, SRI integrity) instead of the raw
        # ``text/markdown`` blob (browsers display raw markdown
        # as plain text — useless for a /views URL a human is
        # supposed to click in chat). Other text types stay
        # native — ``text/plain`` and ``text/html`` are already
        # useful in a browser; image types keep their MIME.
        # Phase 3: ``.md`` files with ``mermaid`` fences get
        # the mermaid-aware variant (loads the vendored
        # asset + bootstraps ``mermaid.run``); files without
        # fences keep the CDN-marked wrapper byte-identical.
        if is_markdown_content_type(resolved.content_type):
            return _render_markdown_response(
                file_bytes, rel_path, nonce=new_csp_nonce()
            )

        return Response(
            content=file_bytes,
            media_type=resolved.content_type,
            status_code=200,
            headers={
                **_HARDENING_HEADERS,
                **_raw_lane_csp_headers(root_name),
                "Content-Length": str(len(file_bytes)),
            },
        )

    return router
