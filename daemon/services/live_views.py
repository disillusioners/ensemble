"""Live-view subsystem service (Phase 1 + Phase 2).

Owns the per-name → disk-path / policy mapping for the
``/views/<root>/<rel>`` route family. The registry is a thin
wrapper over the config-tree section ``live_views.roots`` plus a
``LiveViewsService`` that resolves a name + relative path into an
absolute on-disk path (and an optional content-type) WITH the full
path-traversal guard surface.

Phase 1 is the path-resolution primitive above. Phase 2 (both
shipped on this branch) adds the two halves the registry alone
could not provide:

* **URL base-resolution chain** — ``HostRecorder`` (fed by
  ``daemon.middleware.host_capture.HostCaptureMiddleware``) plus
  ``BaseURLResolver`` mint fully-qualified ``view_link`` URLs from
  operator override / captured Host evidence / bind config.
* **Content-aware rendering** — ``.md`` files are served through
  an HTML wrapper page (pinned-CDN ``marked`` renderer + DOMPurify
  sanitizer + per-response CSP nonce) instead of a raw
  ``text/markdown`` blob browsers display as plain text.

The registry is **read-only at request time** — it is populated
once at lifespan start from ``config.live_views.roots`` and
immutable thereafter. Adding a fourth root = config edit + restart
(``restart to flip`` matches the house ``live_views.*`` config
precedent set by ``tmp_image_store_max_bytes`` /
``tmp_image_cleanup_*``).

SECURITY HARD REQUIREMENTS (architect ruling, 2026-10-07):

* Path-traversal: reject ``..``, encoded ``%2e``, double-encoded
  ``%252e``, absolute path segments, null bytes, backslash tricks;
  enforce ``os.path.realpath`` containment within the resolved
  root dir (symlink escapes included).
* Read-only: ``GET/HEAD`` only — write/delete/list endpoints are
  NOT provided (the router exposes GET/HEAD exclusively).
* Content-Type via explicit extension→MIME map; NEVER sniff
  content; ``tmp-images`` MUST use sidecar MIME (not extension)
  per the architect ruling that already gates
  ``/api/tmp_images/<id>``.
* Unknown root-name / disabled / removed roots → uniform 404 with
  no path disclosure (no message that says "root exists but path
  missing" vs "root missing" — the caller can probe neither).

Three seed roots ship by default (config-driven; operator-editable):

* ``designer-artifact`` (project_scoped, REWORK 2026-10-07 M2) —
  the canonical
  ``<workdir>/.agents/shared/planning/<feature>/design/mockups/``
  subtree of the project named in the URL. URL shape
  ``/views/designer-artifact/<project_shortname>/<feature>/design/mockups/<file>``:
  the first URL segment after the root is the project shortname
  (anonymous-resolvable, exactly like ``planning``), and the
  rel must include the ``design/mockups`` subpath as a
  contiguous subsequence (REWORK M3, structural enforcement
  via the new ``required_rel_subpath`` config field). The
  pre-M2 design anchored the path on the calling instance's
  project workdir via ``request.state.instance_id``; nothing in
  the daemon ever set that attribute, so every anonymous
  browser hit on ``/views/designer-artifact/<rel>`` was a
  permanent 404. The project_scoped re-shape closes that gap
  by making the URL pattern carry the project locator.
* ``planning`` (project_scoped) — URL pattern
  ``/views/planning/<project_shortname>/<rel>`` resolves to
  ``<project_workdir>/.agents/shared/planning/<rel>``. This is
  the cross-project, project-aware reader; the first URL segment
  after the root is a project shortname, not a path component.
* ``tmp-images`` (tmp_images) — thin shim over the existing
  ``TmpImageStore`` substrate. MIME comes from the sidecar
  record, NOT the extension (architect risk #7 ruling).

MODULE-BAND RATIONALE + SECTION MAP (authored 2026-10-10,
refreshed 2026-11-13; mirrors the ``daemon/api.py`` M10 note):
this file lives in the ~2400-line band (1000–3000) by design and
is organized as five top-to-bottom sections:

1. **Validation helpers** — root-name / rel-path syntactic
   validation, the extension→MIME map, and the shared
   ``_normalize_text`` guard surface.
2. **Base-URL resolution chain (Phase 2)** — ``_HOST_HEADER_PATTERN``
   + host helpers, ``HostRecorder`` (the last-write-wins
   ``(host, port, scheme)`` sink the middleware feeds), and
   ``BaseURLResolver`` (operator override → captured Host → bind
   evidence → None precedence).
3. **Resolved-target dataclass + error hierarchy** —
   ``ResolvedTarget`` and the ``LiveViewsServiceError`` family.
4. **``LiveViewsService``** — the Phase-1 registry/resolve engine:
   config-tree mapping, project-scoped resolution, fd-free
   containment checks, the ``build_url`` mint surface.
5. **Markdown rendering (Phase 2)** — CSP template, wrapper HTML,
   ``new_csp_nonce``, ``render_markdown_wrapper``,
   ``is_markdown_content_type``.

Growth policy: a NEW self-contained concern gets its own module
rather than growing this one — precedent: the Host-capture
middleware was extracted to ``daemon/middleware/host_capture.py``
(2026-10-10) instead of living beside the recorder. In-file
growth is reserved for extensions of the five sections above.
"""

from __future__ import annotations

import fnmatch
import html
import logging
import os
import re
import secrets
import threading
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, Callable, Literal

if TYPE_CHECKING:
    from daemon.config import LiveViewsConfig, LiveViewsRootConfig
    from daemon.services.tmp_image_store import TmpImageStore

logger = logging.getLogger(__name__)


# Root-name charset: kebab-case identifier, length 1..64, no
# leading/trailing hyphen, no underscores (hyphen-only matches the
# URL path convention for first-class daemon routes). The router
# also rejects anything that does not match this regex before any
# filesystem call.
_ROOT_NAME_REGEX = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")

# Reserved root names — names that MUST NEVER be registered as a
# view root because they would collide with the live-views
# router's prefix structure. The FIRST entry is ``"public"``, the
# second URL segment of the public passcode lane (see
# :data:`PUBLIC_NAMESPACE`); a root literally named ``"public"``
# would make ``/views/public/<root>/<rel>``
# paths unparseable (the parser would see a 4-segment URL and
# try to resolve ``root=public, rel=<root>/<rel>``).
#
# The SECOND entry is ``"board"`` (ari-tools Phase 3) — the LIVE
# BOARD view. The board is NOT a filesystem root: it is rendered
# from the DB on every request by a static route on the ``/views``
# router. Reserving the name (a) prevents an operator from
# shadowing the board with a file root of the same name, and (b)
# keeps the board's passcode row out of the ``view_link`` minting
# path (the ``board-link`` tool is the ONLY sanctioned minter).
# The case-folded check at config validation (:class:`LiveViewsConfig`
# in ``daemon/config.py``) plus the route-side mirror in
# ``daemon/routers/live_views.py`` enforce the reservation at
# both layers — three-layer guard per
# ``architecture-recommendation.md`` D1:27.
RESERVED_ROOT_NAMES: frozenset[str] = frozenset({"public", "board"})

# Public passcode lane namespace — FROZEN module constant per
# architecture-recommendation.md D11:128 and phase2-plan.md D11.
# The prefix is a deployment contract: it MUST be identical
# across the daemon code, the State-A proxy HTTPRoute YAML, the
# State-B code-seeded prefix tag (``tag_routes_by_path`` call in
# ``daemon/api.py``), and the runbook. Config-izing it invites
# drift across the two-state migration; the constant is the
# canonical source of truth. Live at this prefix:
# ``/views/public/<root>/<rel>`` — the ``<root>`` is the
# registered view root name (NOT ``public`` itself, which is
# reserved per ``RESERVED_ROOT_NAMES``); the URL shape mirrors
# the direct lane exactly with the public prefix substituted.
PUBLIC_NAMESPACE: str = "/views/public"

# Maximum file size we'll ever serve. Soft cap — anything above
# this is 404'd to avoid serving large binaries through the daemon
# (the architect note: the route is for artifacts and short-lived
# text/markdown, not a generic file server). PUBLIC name — the
# router imports this directly (was module-private ``_MAX_SERVED_BYTES``
# pre-hygiene round; both A and C workers flagged the import as
# reaching into the private surface). The leading underscore
# signaled "implementation detail" but the router is the canonical
# consumer, so the public name is the right call.
MAX_SERVED_BYTES: int = 32 * 1024 * 1024  # 32 MiB

# ─────────────────────────────────────────────────────────────────
# The qa-app asset root (qna-angular-spa, R-ASSET-GATE / E9).
#
# The Angular SPA's build artifacts are served by the EXISTING public
# catch-all from a READ-ONLY, sidecar-only root. Three constants make
# the mechanism single-sourced:
#
# * the root NAME (``qa-app``) — never in RESERVED_ROOT_NAMES, so the
#   registry accepts it; the exemption branch in the router is
#   ROOT-KEYED on this exact name (no new path string anywhere);
# * the EXTENSION allow-list — it must EXCLUDE ``html`` (the shell page
#   is published in the ``reports`` root; an html-serving asset root
#   would be an anonymous HTML lane, so the exemption REFUSES it);
# * the PAYLOAD DIR — the release artifact location
#   ``<BASE_DIR>/frontend/dist/frontend/browser/qa-app``. The exemption
#   refuses a root whose configured path is not EXACTLY this directory
#   (R-ASSET-WRITABLE: a writable path must never obtain the lane).
# ─────────────────────────────────────────────────────────────────

#: Root name for the daemon-owned SPA asset bundle.
QA_APP_ASSET_ROOT_NAME: str = "qa-app"

#: Build-artifact extensions the bundle may contain. Deliberately NO
#: ``html`` / ``htm``: the exemption refuses an html-capable root.
#: Deliberately NO ``map`` either (O7, Phase-1 review): a
#: ``.js.map`` source map must never publish anonymously — the
#: closed ``_EXT_TO_MIME`` map has no entry for it anyway, so
#: allowing the extension would serve maps as ``application/
#: octet-stream``. The qa-app postbuild gate forbids
#: ``sourceMappingURL`` in the emitted bundles, so no legitimate
#: consumer fetches a map.
QA_APP_ASSET_EXTENSIONS: tuple[str, ...] = (
    "js",
    "mjs",
    "css",
    "woff2",
    "woff",
    "ttf",
    "json",
    "svg",
    "ico",
    "png",
    "webp",
)

#: Stable (un-hashed) entry names — R-ASSET-PIN. These are the ONLY
#: bundle files served ``no-cache`` + ETag; every other (hashed) chunk
#: is ``immutable``.
QA_APP_STABLE_ENTRY_NAMES: frozenset[str] = frozenset({"entry.js", "entry.css"})


def qa_app_asset_root_dir() -> Path:
    """Return the qa-app release payload directory.

    Derivation is the SAME as ``daemon/api.py``'s BASE_DIR /
    FRONTEND_DIST pair (frozen → the executable's directory; source →
    the repo root), extended with the ``qa-app`` bundle directory the
    Phase-4 build writes (``outputPath`` inside
    ``frontend/dist/frontend/browser/qa-app``, so ``stage.sh``'s
    existing FE copy carries it into ``releases/<v>/``).

    The path is returned UNRESOLVED-but-absolute in the source tree
    (``__file__``-relative); callers compare with ``.resolve()`` on BOTH
    sides so a symlinked install dir cannot produce a false negative.
    The directory is NOT required to exist — registration is a
    declaration; a missing bundle 404s through the ordinary guard chain
    (the boot-time bundle check is a later phase).
    """
    import sys

    if getattr(sys, "frozen", False):
        base_dir = Path(sys.executable).parent
    else:
        # this file: <repo>/daemon/services/live_views.py → <repo>
        base_dir = Path(__file__).parent.parent.parent
    return base_dir / "frontend" / "dist" / "frontend" / "browser" / QA_APP_ASSET_ROOT_NAME


def inject_reports_live_view_root(config: Any, data_dir: Any) -> bool:
    """Inject the daemon-managed ``reports`` live-view root.

    SIDECAR REPLICA of ``daemon/api.py``'s helper of the same name
    (qna-angular-spa Phase 1, R-SIDECAR-REPORTS). The public-surface
    sidecar builds its OWN ``LiveViewsService`` from
    ``config.live_views`` and NEVER ran the main lifespan's injection —
    so a published Q&A page in ``reports`` answered ``RootNotFoundError``
    (uniform 404) on the public origin.

    Semantics are IDENTICAL to the main's helper (and must stay so):

    * IDEMPOTENT — a second call is a no-op;
    * NEVER overrides an operator-declared ``reports`` entry;
    * ``path = str((Path(data_dir) / "reports").resolve())`` — the
      ``.resolve()`` is LOAD-BEARING (A-30 / architect §5.6 G1): the
      default chain ends at the RELATIVE ``./data``, and the filesystem
      resolver refuses a non-absolute root ⇒ every page 404s behind a
      misleading "not configured" error;
    * ``allowed_extensions=["html"]`` (reports are pages, never assets);
    * fail-soft — ``data_dir is None`` leaves the root ABSENT.

    Args:
        config: The loaded daemon config (its ``live_views.roots``
            mapping is mutated in place).
        data_dir: The runtime data dir — absolute or relative.

    Returns:
        True iff the root was injected by this call.
    """
    from daemon.config import LiveViewsRootConfig

    roots = getattr(getattr(config, "live_views", None), "roots", None)
    if not isinstance(roots, dict):
        return False
    if "reports" in roots:
        # An operator-declared entry is honoured verbatim.
        return False
    if data_dir is None:
        return False
    roots["reports"] = LiveViewsRootConfig(
        type="filesystem",
        path=str((Path(data_dir) / "reports").resolve()),
        allowed_extensions=["html"],
        description=(
            "Agent-written report pages (view_write). "
            "Daemon-injected — do not declare it in config.yaml."
        ),
    )
    return True


def inject_qa_app_asset_root(config: Any) -> bool:
    """Register the read-only ``qa-app`` asset root (SIDECAR ONLY).

    R-ASSET-GATE / E9 part (1). Called by the public-surface lifespan
    BEFORE the ``LiveViewsService`` is constructed; the main app never
    calls it, so ``/views/public/qa-app/...`` does not exist there
    (leg (vii) of the 8-leg contract).

    The registered entry is the exemption's INPUT: the router's
    root-keyed branch refuses unless the configured entry is
    ``read_only``, points EXACTLY at :func:`qa_app_asset_root_dir`, and
    excludes ``html`` from its allow-list. An operator-declared
    ``qa-app`` entry is honoured verbatim (never overridden) — and then
    the exemption simply refuses if that entry does not satisfy the
    three conditions (fail-closed).

    Returns:
        True iff the root was injected by this call.
    """
    from daemon.config import LiveViewsRootConfig

    roots = getattr(getattr(config, "live_views", None), "roots", None)
    if not isinstance(roots, dict):
        return False
    if QA_APP_ASSET_ROOT_NAME in roots:
        return False
    roots[QA_APP_ASSET_ROOT_NAME] = LiveViewsRootConfig(
        type="filesystem",
        path=str(qa_app_asset_root_dir()),
        allowed_extensions=list(QA_APP_ASSET_EXTENSIONS),
        read_only=True,
        description=(
            "Angular SPA build artifacts (qna-angular-spa). Read-only, "
            "daemon-injected on the public-surface sidecar ONLY — do not "
            "declare it in config.yaml and never point it at a writable "
            "directory (the public asset exemption refuses otherwise)."
        ),
    )
    return True

# Minimal extension→MIME map for the Phase 1 surface. Anything
# not in this map returns ``application/octet-stream`` (the safe
# "I don't know" answer — the browser still renders the bytes
# correctly when the caller already knows the file shape, e.g. an
# agent that already fetched and previewed the artifact). Sniffing
# is FORBIDDEN (architect ruling — same as the tmp-images route).
_EXT_TO_MIME: dict[str, str] = {
    "html": "text/html; charset=utf-8",
    "htm": "text/html; charset=utf-8",
    "css": "text/css; charset=utf-8",
    "js": "application/javascript; charset=utf-8",
    "mjs": "application/javascript; charset=utf-8",
    "json": "application/json; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
    "markdown": "text/markdown; charset=utf-8",
    "txt": "text/plain; charset=utf-8",
    "svg": "image/svg+xml; charset=utf-8",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
    "pdf": "application/pdf",
    "asc": "text/plain; charset=utf-8",  # designer's text-native wireframe
    "mmd": "text/plain; charset=utf-8",  # designer's text-native mermaid
    "mermaid": "text/plain; charset=utf-8",  # designer's text-native mermaid (alt ext)
    "xml": "application/xml; charset=utf-8",
    "yml": "application/yaml; charset=utf-8",
    "yaml": "application/yaml; charset=utf-8",
    # Media (live-view multimedia streaming). Closed map — never
    # sniff, never consult stdlib mimetypes (architect ruling).
    "mp4": "video/mp4",
    "m4v": "video/x-m4v",
    "webm": "video/webm",
    "mov": "video/quicktime",
    "ogv": "video/ogg",
    "mkv": "video/x-matroska",
    "mp3": "audio/mpeg",
    "m4a": "audio/mp4",
    "aac": "audio/aac",
    "ogg": "audio/ogg",
    "oga": "audio/ogg",
    "opus": "audio/opus",
    "wav": "audio/wav",
    "flac": "audio/flac",
    # Self-hosted web font (qna-angular-spa asset lane, 2026-12-16).
    # A font the browser cannot type-map to a working ``@font-face``
    # is a silent layout failure — the closed map must name it.
    "woff2": "font/woff2",
    # The remaining font/icon types the qa-app allow-list names
    # (Phase-3 review, cheap fix): an allow-listed extension with NO
    # map entry silently serves as ``application/octet-stream``, which
    # browsers refuse to apply as a face/icon. Map them explicitly.
    "woff": "font/woff",
    "ttf": "font/ttf",
    "ico": "image/x-icon",
}


def _normalize_text(text: str) -> str:
    """NFKC-normalize + strip control chars before any regex check.

    Defense against unicode lookalikes that survive a 0x2E = '.'
    sanity check (e.g. fullwidth period '．' = U+FF0E). Returns
    the text in a form that ``str.lower()`` and the
    ``_ROOT_NAME_REGEX`` check both accept.
    """
    return unicodedata.normalize("NFKC", text).strip()


def is_well_formed_root_name(name: str) -> bool:
    """Return True iff ``name`` is a legal root-name token.

    Used by both the router (rejects bad names with a uniform 404
    before any resolver call) and the tool (rejects bad names with
    a typed error so the agent gets feedback).

    Reserved names (:data:`RESERVED_ROOT_NAMES`, today
    ``"public"``) DO match the kebab-case regex but are still
    rejected at the registry layer (:class:`LiveViewsConfig`
    validator, ``daemon/config.py``). The regex here intentionally
    stays regex-pure — the reservation is enforced where the
    semantic conflict is (the registry + the public-lane
    router), not on the character-class test.
    """
    if not name:
        return False
    normalized = _normalize_text(name)
    if normalized != name:
        # Any leading/trailing whitespace or unicode-folding
        # difference is a hard reject.
        return False
    return _ROOT_NAME_REGEX.match(name) is not None


def is_reserved_root_name(name: str) -> bool:
    """Return True iff ``name`` is in :data:`RESERVED_ROOT_NAMES`.

    Case-folded comparison (the lowercase-only regex already
    forbids any uppercase entry, but the case-fold is the cheap
    belt-and-suspenders for an admin that hand-edits the
    registry). The public-lane router mirrors this guard at the
    route-resolution layer — three-layer guard per
    ``architecture-recommendation.md`` D1:27.
    """
    if not isinstance(name, str) or not name:
        return False
    return name.casefold() in {n.casefold() for n in RESERVED_ROOT_NAMES}


def is_well_formed_rel_path(rel: str) -> bool:
    """Return True iff ``rel`` is a legal relative path token.

    A legal token has:

    * no null bytes
    * no control chars
    * no backslashes
    * no absolute segments (must not start with ``/``)
    * no encoded forms (``%2e``, ``%2f``, ``%00`` — the URL
      framework will decode percent-escapes before this check,
      so we only see the decoded form)
    * no ``..`` segments (POSIX and Windows both honor
      ``os.path.normpath`` semantics; we forbid them at the
      SEMENT level so a future encoder that re-encodes
      ``..`` cannot bypass the check)
    """
    if not rel:
        return False
    # Null bytes / control chars — REWORK 2026-10-07 (m3):
    # the C0 range (ord < 0x20) is rejected as before. The
    # DEL char (0x7F) and the C1 range (U+0080–U+009F) are
    # now ALSO rejected — they are control chars in disguise
    # that survive a regex check on printable ASCII but a
    # terminal or a misconfigured HTTP middlebox can render
    # them as escape sequences (e.g. CSI 0x9B). The
    # architectural rule is the same: the rel must be
    # printable, no control chars at all.
    if any(
        (ord(c) < 0x20)
        or (ord(c) == 0x7F)
        or (0x80 <= ord(c) <= 0x9F)
        for c in rel
    ):
        return False
    if "\\" in rel:
        return False
    if rel.startswith("/"):
        return False
    # The URL framework decodes percent-escapes before we see the
    # string, so the form below is the post-decode form. The
    # decoded form is what we validate. (A future router that
    # chose not to decode MUST apply this check to the encoded
    # form, but that is a router-level concern, not this one.)
    if ".." in PurePosixPath(rel).parts:
        return False
    return True


def extension_for(rel: str) -> str:
    """Return the lowercase extension WITHOUT leading dot, or ``""``.

    Examples::

        "foo/bar.html" -> "html"
        "foo/bar.HTML" -> "html"
        "foo/bar"      -> ""
        "foo/.hidden"  -> ""  (we treat dotfiles as no-ext)
        "foo/bar."     -> ""
    """
    name = os.path.basename(rel)
    _, ext = os.path.splitext(name)
    if not ext or ext == ".":
        return ""
    return ext.lstrip(".").lower()


def mime_for_extension(ext: str) -> str:
    """Return the explicit MIME for ``ext`` or the safe fallback.

    The map is small and CLOSED — anything not in ``_EXT_TO_MIME``
    returns ``application/octet-stream``. We never sniff content
    (architect ruling, mirrors the tmp-images path) AND we never
    consult the stdlib ``mimetypes`` registry: a host
    ``/etc/mime.types`` could map an agent-authored extension to
    ``text/html`` and the browser would execute the result on the
    daemon origin. The safe default for any unknown extension is
    ``application/octet-stream`` (the spec's allowed default).
    """
    if not ext:
        return "application/octet-stream"
    return _EXT_TO_MIME.get(ext, "application/octet-stream")


# Media extensions served via the Range-capable, streamed lane (D1).
# Closed set — must match the media entries added to _EXT_TO_MIME.
MEDIA_EXTENSIONS: frozenset[str] = frozenset(
    {
        "mp4",
        "m4v",
        "webm",
        "mov",
        "ogv",
        "mkv",
        "mp3",
        "m4a",
        "aac",
        "ogg",
        "oga",
        "opus",
        "wav",
        "flac",
    }
)


def is_media_extension(ext: str) -> bool:
    """Return True iff ``ext`` (without leading dot) is a media type."""
    return (ext or "").lower() in MEDIA_EXTENSIONS


# ─────────────────────────────────────────────────────────────────
# Base-URL resolution chain (Phase 2: Host-capture auto-detect)
# ─────────────────────────────────────────────────────────────────

# Syntactic Host-header validation. Accepts the post-parse shape of
# a syntactically valid HTTP ``Host`` header value (RFC 7230 §5.4):
# a hostname, an IPv4 dotted-quad, or a bracketed IPv6 literal,
# optionally followed by ``:port``. Path-bearing values, userinfo,
# whitespace, and CR/LF (header smuggling) are rejected. The
# pattern is intentionally tight — it accepts only what is
# structurally a Host and refuses everything else.
#
# RFC 1035 caps hostname length at 253 chars; port is 1..65535
# (max 5 digits). The total ``len(value) > 259`` cap below covers
# 253 + ":" + 5.
_HOST_HEADER_PATTERN = re.compile(
    r"^"
    r"(?P<host>"
    r"(?:\[[0-9a-fA-F:]+\])"      # bracketed IPv6 literal
    r"|"
    r"[A-Za-z0-9](?:[A-Za-z0-9.\-]{0,251}[A-Za-z0-9])?"  # host / IPv4 (max 253)
    r")"
    r"(?::(?P<port>\d{1,5}))?"      # optional :port (1..65535 enforced below)
    r"$"
)

# Bind-host wildcards. ``0.0.0.0`` and ``::`` mean "all interfaces";
# an empty value would be a misconfig but the daemon defaults to
# ``0.0.0.0`` per ``DaemonConfig.host``. All three collapse to
# ``127.0.0.1`` for URL minting so the daemon never produces an
# obviously-nonsense URL like ``http://0.0.0.0:8079/...`` (browsers
# can't resolve 0.0.0.0; some libraries turn it into a 0.0.0.0:8079
# string in a chat client and the link is dead on click).
_BIND_WILDCARDS: frozenset[str] = frozenset({"0.0.0.0", "::", ""})


# Module-level once-per-process throttle for the resolver's
# operator warnings (downgrade / bind-tier / path-relative mints).
# Per-tier: one warning per (kind, tier) tuple is enough — repeated
# identical messages would spam the daemon log on every ``view_link``
# call from a long-running LLM session. ``_once_warned`` survives
# the lifetime of the daemon process; the tracker is reset by a
# process restart (acceptable — the warning is operator-actionable,
# not per-request noise).
_once_warned: set[str] = set()


def _warn_once(key: str, message: str) -> None:
    """Emit ``logger.warning(message)`` exactly once per process for ``key``.

    The tracker is module-local (``_once_warned``) and survives only
    for the process lifetime; on daemon restart the warning will
    fire once again for the first mint on the new tier. The key
    names the specific tier+kind so distinct warnings don't
    suppress each other.
    """
    if key in _once_warned:
        return
    _once_warned.add(key)
    logger.warning(message)


def _is_valid_host_header(value: str) -> bool:
    """Return True iff ``value`` is a syntactically valid Host header.

    Per ``_HOST_HEADER_PATTERN``: hostname, IPv4, or bracketed IPv6,
    with optional ``:port`` (1..65535). Rejects empty, whitespace,
    CR/LF (header smuggling), path-bearing values (``host/x``),
    userinfo (``user@host``), and out-of-range ports. No semantic
    check (an attacker can spoof any value; see ``HostRecorder``
    docstring for the trust model + mitigation).
    """
    if not value:
        return False
    # Header-smuggling protection: strip CR / LF / tab / space that
    # could indicate a multi-line header injection attempt.
    if any(c in value for c in "\r\n\t "):
        return False
    if len(value) > 259:
        return False
    m = _HOST_HEADER_PATTERN.match(value)
    if not m:
        return False
    port = m.group("port")
    if port is not None:
        try:
            p = int(port)
        except ValueError:
            return False
        if p < 1 or p > 65535:
            return False
    return True


def _split_host_port(value: str) -> tuple[str, int | None]:
    """Split a validated Host header value into ``(host, port)``.

    Caller guarantees ``value`` matched ``_HOST_HEADER_PATTERN``;
    the IPv6-bracket case is handled explicitly because ``rpartition``
    is not bracket-aware.
    """
    if value.startswith("["):
        end = value.index("]")
        host = value[1:end]
        rest = value[end + 1 :]
        if rest.startswith(":"):
            return host, int(rest[1:])
        return host, None
    if ":" in value:
        host, _, port_str = value.rpartition(":")
        return host, int(port_str)
    return value, None


def _normalize_bind_host(host: str) -> str | None:
    """Map the operator-configured bind host to a URL-mint host.

    Wildcards (``0.0.0.0``, ``::``, empty) collapse to
    ``127.0.0.1`` — the daemon cannot realistically mint a URL
    the operator will paste into a chat client against the
    literal wildcard. ``localhost`` survives as-is (operator
    intent — same shape as the bind-default region above).
    """
    if not host or host in _BIND_WILDCARDS:
        return "127.0.0.1"
    return host


class HostRecorder:
    """Thread-safe recorder of the most recent inbound Host header.

    Lives at ``app.state.host_recorder``; the ``HostCaptureMiddleware``
    (daemon/middleware/host_capture.py) feeds it from each HTTP
    request the daemon serves. The ``BaseURLResolver`` reads the
    latest record to mint fully-qualified ``view_link`` URLs.

    **Trust model.** An anonymous client can send any value in the
    Host header — HTTP Host is not authenticated. The recorder
    accepts the literal value; the resolver restricts its inputs
    to syntactically valid Host shapes (no userinfo, no path, no
    whitespace) so a malicious header cannot produce a malformed
    URL. The risk that remains is that an attacker can poison the
    minted base URL with a chosen hostname — the documented
    trade-off; the operator override
    (``config.live_views.external_base_url``) is the canonical
    mitigation when the deployment has a known public hostname.

    **Concurrency.** The daemon runs on a single asyncio loop
    (uvicorn), but ``add_middleware`` + lifespan wiring run
    inside the loop too — a defensive lock keeps the state
    strictly race-free.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._host: str | None = None
        self._port: int | None = None
        self._scheme: str = "http"
        # Phase 2 follow-up: once an HTTPS request has been
        # observed via X-Forwarded-Proto, the recorder remembers
        # the fact even if the current host is later dropped
        # (malformed Host, daemon restart, etc.). The resolver
        # uses this flag to surface the http-downgrade mint case
        # — the operator hasn't changed the topology, but the
        # mint silently dropped to ``http://...`` and the next
        # chat-client click would be over plain HTTP. See
        # ``BaseURLResolver.resolve``.
        self._saw_https: bool = False

    def record(
        self,
        host: str | None,
        scheme: str | None = None,
    ) -> None:
        """Record a ``(host, scheme)`` tuple from an inbound request.

        ``host`` is the raw ``Host`` header value (post-decode);
        ``scheme`` is the ``X-Forwarded-Proto`` value (or ``None``
        for the default ``http``). Invalid Host values are silently
        dropped — middleware errors must NEVER break the request
        path. The recorder's last-write-wins shape means the most
        recent request's host becomes the next minted URL base;
        this is acceptable for the use case (a daemon-fronted
        deployment has a consistent public hostname; localhost
        dev mint the localhost URL when the dev hits the daemon).
        """
        if not host or not _is_valid_host_header(host):
            return
        split_host, split_port = _split_host_port(host)
        # X-Forwarded-Proto is the canonical scheme-injection header
        # when the daemon sits behind an OAuth proxy / TLS terminator
        # that does not otherwise reach the client. Default ``http``
        # covers direct-connect (no proxy) and the common case where
        # the proxy passes X-Forwarded-Proto: https only on TLS.
        # RFC 7239 comma-chained proxies pass multi-hop values like
        # "https, http" — take the FIRST hop's scheme (the scheme
        # the client actually used to reach the trust boundary).
        # An exact-membership check would otherwise silently
        # downgrade the whole chain to the http default.
        chosen_scheme = (scheme or "http").split(",", 1)[0].strip().lower()
        if chosen_scheme not in ("http", "https"):
            chosen_scheme = "http"
        with self._lock:
            self._host = split_host
            self._port = split_port
            self._scheme = chosen_scheme
            if chosen_scheme == "https":
                self._saw_https = True

    def latest(self) -> tuple[str, int | None, str] | None:
        """Return ``(host, port, scheme)`` of the latest record, or None.

        ``port`` is the port the client used to reach us — taken
        from the Host header when present, None otherwise (the
        caller decides whether to fall back to the configured
        bind port for the URL mint). Returns None when the
        recorder has never seen a valid request.
        """
        with self._lock:
            if self._host is None:
                return None
            return (self._host, self._port, self._scheme)

    def saw_https(self) -> bool:
        """Return True iff ``X-Forwarded-Proto: https`` was ever recorded.

        Phase 2 follow-up: the resolver uses this flag to log an
        operator warning when a downstream mint silently drops to
        ``http://...`` despite the deployment having produced https
        evidence at some prior point. See ``BaseURLResolver.resolve``.
        """
        with self._lock:
            return self._saw_https

    def reset(self) -> None:
        """Clear the recorded state (test seam)."""
        with self._lock:
            self._host = None
            self._port = None
            self._scheme = "http"


class BaseURLResolver:
    """The single base-URL resolution function (Phase 2 chain).

    Precedence (top wins):

    1. **Operator override** — ``config.live_views.external_base_url``.
       The Phase-1 config knob, retained through Phase 2; always
       wins. Syntactic
       validation lives in the resolver (a malformed value falls
       through to step 2 — never a bad mint).
    2. **Host-capture auto-detect** — the most recent
       ``(host, port, scheme)`` the ``HostRecorder`` has seen from
       inbound HTTP requests the daemon actually served. Uses the
       ``port`` from the Host header when present. Syntactically
       validated (no userinfo / path / whitespace); see
       ``HostRecorder`` docstring for the trust model.
    3. **Bind evidence** — the operator-configured daemon bind
       host + port (``config.daemon.host`` / ``config.daemon.port``),
       with bind-host wildcards (``0.0.0.0`` / ``::`` / ``""``)
       mapped to ``127.0.0.1``. Scheme ``http``. This is the
       last-known-reachable guess; it works for single-host
       localhost dev and for behind-proxy deployments where the
       proxy terminates TLS and we don't have a recorded host yet.
    4. **None** — caller emits a path-relative URL (last resort,
       should be rare after host-capture kicks in).

    ENSEMBLE-53 D5: the DIRECT (authenticated) lane mints against
    ``live_views.authenticated_base_url`` when it is set and
    well-formed; that value takes precedence over the public chain
    above. It is a MINT base only and is never a trust declaration
    (FIX-7). The resolver itself does not resolve it — the service's
    :meth:`LiveViewsService.authenticated_base` does.
    """

    _ALLOWED_SCHEMES = ("http", "https")

    def __init__(
        self,
        external_base_url: str | None,
        bind_host: str | None,
        bind_port: int | None,
        host_recorder: "HostRecorder | None",
    ) -> None:
        self._external_base_url = (
            self._validate_external_base_url(external_base_url)
        )
        # ``bind_host is None`` is the test-mode sentinel — skip
        # bind evidence entirely (no daemon, no bind config). Any
        # other value (including the empty string, which the
        # daemon default-args never does because DaemonConfig defaults
        # to ``0.0.0.0``) goes through normalization. ``nullptr``
        # is the production path: bind_host comes from
        # ``config.daemon.host`` and is always a real string.
        self._bind_host_provided = bind_host is not None
        self._bind_host = _normalize_bind_host(bind_host or "")
        self._bind_port = (
            bind_port if isinstance(bind_port, int) and 0 < bind_port < 65536 else None
        )
        self._host_recorder = host_recorder

    @staticmethod
    def _validate_external_base_url(value: str | None) -> str | None:
        """Normalize + structurally validate the operator override.

        Returns the URL with trailing slash stripped, or None
        when the value is missing or malformed. The validation
        is structural only (scheme + host + optional port + no
        path/userinfo) — a fully-malformed value falls through
        to step 2 of the chain rather than producing a bad mint.
        """
        if not value:
            return None
        v = value.strip().rstrip("/")
        if not v:
            return None
        # Find scheme separator.
        if "://" not in v:
            return None
        scheme, _, rest = v.partition("://")
        scheme = scheme.lower()
        if scheme not in BaseURLResolver._ALLOWED_SCHEMES:
            return None
        if not rest:
            return None
        # Split host[:port][/path] — refuse any path or userinfo so
        # the override URL cannot be hijacked to mint a poisoned
        # endpoint.
        host_part, sep, path_part = rest.partition("/")
        if sep and path_part:
            return None
        if "@" in host_part:
            return None
        # Validate the host_part shape using the same parser as
        # the Host-header validator (minus the length cap — the
        # operator override is operator-supplied, not attacker-
        # controlled).
        if not _is_valid_host_header(host_part):
            return None
        return f"{scheme}://{host_part}"

    @property
    def declared_external_base_url(self) -> str | None:
        """The OPERATOR-DECLARED external base — raw tier-1 override ONLY.

        FIX-7 (views-session-bypass fix-iteration 2, 2026-11-08): the
        read-only declaration accessor for the views origin gate's
        second proxy-front declaration source. This is the raw
        ``external_base_url`` constructor value (validated/normalized)
        — NEVER the resolved chain: :meth:`resolve`'s tier-2
        (Host-capture auto-detect) and tier-3 (bind evidence) are
        REQUEST-DERIVED and must never count as an operator
        declaration (that would re-open the self-anchoring trust
        class FIX-1 closed). :meth:`public_base` is the
        resolved-chain accessor for URL minting; THIS property is
        the declaration accessor for trust decisions. ``None`` /
        empty ⇒ the operator declared nothing.
        """
        return self._external_base_url

    def resolve(self) -> str | None:
        """Return the base URL (no trailing slash) or None.

        None = no trustworthy base; caller emits path-relative.

        Operator-warning contract (Phase 2 follow-up):

        * When this method falls through to the **bind-derived
          tier** (step 3) or the **path-relative fallback**
          (step 4), a one-shot ``logger.warning`` fires per
          process per tier. The bind-derived warning's message
          escalates when the recorder saw an ``X-Forwarded-Proto:
          https`` capture at any prior point — that's the
          **http-downgrade** case (silently minting ``http://``
          for a deployment that previously produced https
          evidence). The escalation lives on the same warn-once
          key so a single process logs at most one bind-tier
          warning regardless of which sub-case applies.
        * The warning is process-scoped (module-level
          ``_once_warned`` set in ``daemon/services/live_views.py``)
          so a long-running LLM session that calls ``view_link``
          hundreds of times does not flood the daemon log.
        * The cure is the same in every case: set
          ``live_views.external_base_url`` with an ``https://``
          value so the operator-override tier (1) short-circuits
          the chain before Host-capture / bind evidence is touched.
        """
        # 1. Operator override.
        if self._external_base_url:
            return self._external_base_url
        # 2. Host-capture auto-detect.
        saw_https_evidence = (
            self._host_recorder.saw_https()
            if self._host_recorder is not None
            else False
        )
        if self._host_recorder is not None:
            latest = self._host_recorder.latest()
            if latest is not None:
                host, port, scheme = latest
                # RFC 3986: IPv6 literals in a URI authority MUST be
                # bracketed when a port is present (and conventionally
                # even when not). _split_host_port() strips the
                # brackets at capture time; re-wrap here so the
                # minted base URL is well-formed for both the
                # port-present and port-less composition branches.
                host_for_url = f"[{host}]" if ":" in host else host
                port_str = f":{port}" if port else ""
                return f"{scheme}://{host_for_url}{port_str}"
        # 3. Bind evidence.
        if self._bind_host_provided and self._bind_host:
            port_str = f":{self._bind_port}" if self._bind_port else ""
            if saw_https_evidence:
                _warn_once(
                    "bind-tier-downgrade",
                    "[LiveViews] view_link minted http://... but the "
                    "recorder previously captured X-Forwarded-Proto: "
                    "https evidence; falling through to bind-derived "
                    "is silently downgrading the URL. Set "
                    "live_views.external_base_url with an https:// value "
                    "(e.g. https://ensemble.example.com) — operator "
                    "override always wins and short-circuits the chain.",
                )
            else:
                _warn_once(
                    "bind-tier-fallback",
                    "[LiveViews] view_link landed on the bind-derived "
                    "tier (http://<bind-host>:<port>/...). Host-capture "
                    "has not yet recorded a request, or the recorded "
                    "Host was rejected as malformed. Set "
                    "live_views.external_base_url with an https:// value "
                    "to override (recommended for behind-proxy / "
                    "internet-exposed deployments where pre-auth Host "
                    "poisoning is in scope).",
                )
            return f"http://{self._bind_host}{port_str}"
        # 4. None.
        _warn_once(
            "path-relative-fallback",
            "[LiveViews] view_link landed on the path-relative "
            "fallback (/views/...). No bind host was configured and "
            "Host-capture has no record. Set live_views.external_base_url "
            "with an https:// value to mint fully-qualified links; the "
            "path-relative shape is only safe on a localhost dev loop "
            "where the chat client can resolve it.",
        )
        return None


# ─────────────────────────────────────────────────────────────────
# Resolved-target dataclass
# ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ResolvedTarget:
    """A request that survived every traversal / isolation check.

    Carries the absolute on-disk path to read from, the
    content-type to advertise, the file size for the
    ``Content-Length`` header, and the root type so the router
    can branch on tmp-images semantics (sidecar-MIME) vs the
    filesystem path.
    """

    on_disk_path: Path
    content_type: str
    size_bytes: int
    root_type: Literal["filesystem", "project_scoped", "tmp_images"]

    # REWORK 2026-10-07 (m5): ``raise_if_over_cap`` was dead
    # code — no caller ever invoked it (the router's
    # cap check is the service's ``size > MAX_SERVED_BYTES``
    # at resolve time, and the post-M4 router's
    # ``_fd_read`` re-checks via fstat at the read layer).
    # The size cap survives as a service-level guard on
    # the resolve path AND as a router-level guard on the
    # read path; this dataclass just carries the metadata.


class LiveViewsServiceError(Exception):
    """Base class for resolution errors. All map to a uniform 404 in the router."""


class RootNotFoundError(LiveViewsServiceError):
    """The root name is unknown / disabled / removed."""


class TraversalError(LiveViewsServiceError):
    """A path-traversal attempt was rejected (encoded, ``..``, symlink escape)."""


class PathNotFoundError(LiveViewsServiceError):
    """The resolved path does not exist on disk."""


class ServedFileTooLargeError(LiveViewsServiceError):
    """A served file exceeds its size cap (media lane).

    Carries ``size_bytes``, ``max_bytes`` and ``rel_path`` so the
    router can map it to a 413 with a named body. Distinct from
    ``PathNotFoundError`` (which maps to the uniform 404) so the
    over-cap case is observable to the client per D2.
    """

    def __init__(self, *, size_bytes: int, max_bytes: int, rel_path: str) -> None:
        super().__init__(
            f"{rel_path}: {size_bytes} bytes exceeds media cap {max_bytes}"
        )
        self.size_bytes = size_bytes
        self.max_bytes = max_bytes
        self.rel_path = rel_path


# ─────────────────────────────────────────────────────────────────
# Service
# ─────────────────────────────────────────────────────────────────


class LiveViewsService:
    """Resolves ``(root_name, rel_path)`` to a ``ResolvedTarget``.

    Construction is the only place that knows the per-app
    ``TmpImageStore`` (for the ``tmp-images`` root) and the
    per-instance project repository (for the project-scoped
    ``planning`` root). Once built, the service is a pure
    function of (root_name, rel_path, calling_instance_id).

    The instance_id parameter exists so the ``designer-artifact``
    root (filesystem type, but the path is relative to the
    project workdir) can be resolved against the active project.
    The ``planning`` root does the same via shortname lookup
    inside the URL itself, not via the instance context.
    """

    def __init__(
        self,
        *,
        config: "LiveViewsConfig",
        tmp_image_store: "TmpImageStore | None" = None,
        project_workdir_by_shortname_resolver: Callable[[str], str | None] | None = None,
        bind_host: str | None = None,
        bind_port: int | None = None,
        host_recorder: "HostRecorder | None" = None,
        root_filename_patterns: dict[str, tuple[str, ...]] | None = None,
    ) -> None:
        self._config = config
        self._tmp_image_store = tmp_image_store
        # Per-root FILENAME allowlist (BR-18 element 4 — the
        # ``maintenance-reports`` root serves ``run-*.md`` /
        # ``receipt-*.md`` / ``INDEX.md`` and NOTHING else).
        #
        # The registry's ``allowed_extensions`` gates the EXTENSION
        # only; this map gates WHICH FILENAMES inside the root may be
        # served. It is a per-root policy supplied by the lifespan
        # (the daemon-injected root registration wires its own
        # patterns), so a root WITHOUT an entry keeps the pre-existing
        # behaviour (extension allowlist only). A pattern miss raises
        # the same uniform 404 as a missing file — no path disclosure.
        self._root_filename_patterns: dict[str, tuple[str, ...]] = {
            name: tuple(patterns)
            for name, patterns in (root_filename_patterns or {}).items()
        }
        # Resolver is passed in by the lifespan (avoids a hard
        # dependency on the manager here). It returns the project
        # main_directory (or None) for the supplied shortname.
        # None on unknown project / missing repo row. Only the
        # shortname variant survives — the per-instance
        # ``project_workdir_resolver`` was removed in the
        # REWORK 2026-10-07 (M2) when ``designer-artifact``
        # moved from filesystem-typed to project_scoped.
        self._project_workdir_by_shortname_resolver = (
            project_workdir_by_shortname_resolver
        )
        # Phase 2: full-URL base resolution chain. The single
        # ``BaseURLResolver`` owns the precedence (operator
        # override > Host-capture > bind evidence > None); both
        # ``bind_host`` and ``host_recorder`` are optional so the
        # service remains constructible in tests without them —
        # they just short-circuit to the path-relative URL.
        self._base_url_resolver = BaseURLResolver(
            external_base_url=config.external_base_url,
            bind_host=bind_host,
            bind_port=bind_port,
            host_recorder=host_recorder,
        )

    # ────────────────── public surface ──────────────────

    def enabled(self) -> bool:
        return self._config.enabled

    @property
    def max_media_bytes(self) -> int:
        return self._config.max_media_bytes

    def root_names(self) -> list[str]:
        """Return the names of every registered root (for diagnostics)."""
        return sorted(self._config.roots.keys())

    def has_root(self, root_name: str) -> bool:
        """Return True iff ``root_name`` is registered AND enabled."""
        entry = self._config.roots.get(root_name)
        return bool(entry and entry.enabled)

    def is_known_root(self, root_name: str) -> bool:
        """Return True iff ``root_name`` is registered (regardless of enabled)."""
        return root_name in self._config.roots

    def root_config(self, root_name: str) -> "LiveViewsRootConfig | None":
        """Return the CONFIGURED registry entry for ``root_name`` (or None).

        Read-only accessor for policy consumers that need MORE than the
        resolved directory — specifically the public-lane asset
        exemption (qna-angular-spa R-ASSET-GATE / E9), which must assert
        ``read_only``, the exact payload path and an html-free
        allow-list on the CONFIGURED entry before it serves anything
        anonymously. ``None`` for an unknown root (uniform-404 posture —
        the accessor never synthesizes an entry).
        """
        return self._config.roots.get(root_name)

    def root_path(self, root_name: str) -> Path | None:
        """Return the ABSOLUTE directory of a registered filesystem root.

        ari-tools Phase 3 — the accessor ``view_write`` uses to find
        the daemon-managed ``reports`` directory. ``None`` means "no
        usable directory": the subsystem is DISABLED (mirroring
        :meth:`resolve_for_instance`'s uniform-404 posture — a
        disabled ``root_path`` handing out a real directory would let
        ``view_write`` publish pages that can never be served), the
        root is unknown / disabled, the root is NOT a ``filesystem``
        root, or the configured path is missing / RELATIVE (the
        resolver refuses a non-absolute root, so an unresolved path
        would publish pages that 404 forever).

        The returned path is the CONFIGURED path, NOT a resolved one —
        the caller resolves BOTH sides of its containment check (the
        write path mirrors ``_resolve_under_root``).
        """
        if not self._config.enabled:
            # Subsystem is OFF — no usable directory (A-38: mirror
            # resolve_for_instance's uniform-404 posture).
            return None
        entry = self._config.roots.get(root_name)
        if entry is None or not entry.enabled:
            return None
        if entry.type != "filesystem":
            # project_scoped / tmp_images roots have no single
            # absolute directory — they resolve per request.
            return None
        if not entry.path:
            return None
        candidate = Path(entry.path)
        if not candidate.is_absolute():
            # The filesystem resolver refuses a relative root
            # (RootNotFoundError) — a relative path here would let a
            # write land somewhere the serve path can never reach.
            return None
        return candidate

    def public_base(self) -> str:
        """Return the resolved public base URL prefix (``''`` when path-relative).

        ari-tools Phase 3 — the accessor ``board_link`` uses to
        compose the board's public URL. ``board`` is a RESERVED root
        name, so :meth:`build_public_url` refuses it; the tool
        therefore composes the URL itself from this base plus the
        frozen :data:`PUBLIC_NAMESPACE` prefix. The value is exactly
        what :meth:`build_public_url` uses internally (same
        :class:`BaseURLResolver` chain) — an empty string means "no
        trustworthy base yet", i.e. a path-relative URL.
        """
        return self._base_url_resolver.resolve() or ""

    def authenticated_base(self) -> str:
        """Return the base URL prefix for the Authenticated URL line.

        ENSEMBLE-53 D5: the direct (behind-OAuth) lane mints against
        ``live_views.authenticated_base_url`` when it is set and
        well-formed; otherwise it falls back to :meth:`public_base`
        (neutral = today's behaviour). A set-but-malformed value
        emits a one-shot-per-process warning and falls back to the
        public base. The value is a MINT base only — it is never a
        trust declaration (FIX-7).
        """
        raw = self._config.authenticated_base_url
        if raw:
            validated = BaseURLResolver._validate_external_base_url(raw)
            if validated:
                return validated
            _warn_once(
                "authenticated-base-malformed",
                f"[LiveViews] authenticated_base_url malformed "
                f"({raw!r}) — falling back to the public base",
            )
        return self.public_base()

    @property
    def declared_external_base_url(self) -> str | None:
        """The operator-DECLARED ``live_views.external_base_url`` (or None).

        FIX-7 read-only seam (views-session-bypass fix-iteration 2,
        2026-11-08): the views origin gate's second proxy-front
        declaration source. Delegates to the resolver's DECLARATION
        accessor — the raw tier-1 operator config only; the resolved
        chain (:meth:`public_base` / host-capture / bind tiers) is
        request-derived and must never be read as a declaration.
        authenticated_base_url is a MINT base only and is NEVER a
        trust declaration (FIX-7: the views origin gate and the CSP
        ``<origins>`` read only the public declaration).
        """
        return self._base_url_resolver.declared_external_base_url

    def resolve_for_instance(
        self,
        root_name: str,
        rel_path: str,
        *,
        calling_instance_id: str | None = None,
    ) -> ResolvedTarget:
        """Resolve a (root, rel) pair against the caller's project context.

        ``calling_instance_id`` is required for the
        ``designer-artifact`` root (which resolves relative to
        the caller's project workdir). For the ``tmp-images`` and
        ``planning`` roots the instance id is not consulted; the
        shortname in the URL is the project locator for
        ``planning``, and ``tmp-images`` keys on the URL id.
        """
        if not self._config.enabled:
            # Subsystem is OFF — uniform 404, never a partial.
            raise RootNotFoundError(root_name)

        if not is_well_formed_root_name(root_name):
            raise RootNotFoundError(root_name)

        # Reserved-name mirror (architecture-recommendation.md
        # D1:27 — three-layer guard: registry validator at
        # config load + this service-side mirror + public-lane
        # route-side mirror). A request that names ``public``
        # as a root hits the same ``RootNotFoundError`` as a
        # request that names a nonexistent root — uniform 404,
        # never a partial path parse.
        if is_reserved_root_name(root_name):
            raise RootNotFoundError(root_name)

        entry = self._config.roots.get(root_name)
        if entry is None or not entry.enabled:
            raise RootNotFoundError(root_name)

        if not is_well_formed_rel_path(rel_path):
            raise TraversalError(rel_path)

        if entry.type == "tmp_images":
            return self._resolve_tmp_images(root_name, rel_path, entry)
        if entry.type == "project_scoped":
            return self._resolve_project_scoped(root_name, rel_path, entry)
        # filesystem (default) — works for designer-artifact
        return self._resolve_filesystem(
            root_name, rel_path, entry, calling_instance_id=calling_instance_id
        )

    # ────────────────── private resolvers ──────────────────

    def _resolve_filesystem(
        self,
        root_name: str,
        rel_path: str,
        entry: "LiveViewsRootConfig",
        *,
        calling_instance_id: str | None,
    ) -> ResolvedTarget:
        if not entry.path:
            # Misconfiguration — the operator declared a filesystem
            # root without a path. Treat as unknown root (uniform
            # 404); no path disclosure.
            raise RootNotFoundError(root_name)

        # The filesystem type is rooted at an ABSOLUTE path
        # (``entry.path``). REWORK 2026-10-07 (M2): the
        # ``designer-artifact`` root is no longer filesystem-typed
        # — it is project_scoped now so the URL pattern
        # ``/views/designer-artifact/<shortname>/<rel>`` resolves
        # by shortname lookup, exactly like ``planning``.
        if entry.path and not Path(entry.path).is_absolute():
            # Refuse relative paths that did not get resolved by a
            # project context. An operator who configured a
            # filesystem root with a relative path will get a
            # uniform 404 — no auto-resolve against CWD (path
            # leak / test flake).
            raise RootNotFoundError(root_name)
        root_dir = Path(entry.path)

        return self._resolve_under_root(
            root_name, root_dir, rel_path, entry, root_type="filesystem"
        )

    def _resolve_project_scoped(
        self,
        root_name: str,
        rel_path: str,
        entry: "LiveViewsRootConfig",
    ) -> ResolvedTarget:
        # The URL pattern is:
        #   /views/<root>/<project_shortname>/<rel_path>
        # The first path segment after the root is the project
        # shortname; the rest is the relative path under the
        # project workdir's ``entry.path`` subdir.
        parts = [p for p in rel_path.split("/") if p]
        if not parts:
            # No project shortname supplied — uniform 404.
            raise RootNotFoundError(root_name)
        project_shortname, *rest = parts
        if not rest:
            # Only the shortname, no actual path — uniform 404.
            raise RootNotFoundError(root_name)
        sub_rel = "/".join(rest)

        if not is_well_formed_rel_path(sub_rel):
            raise TraversalError(sub_rel)

        # REWORK 2026-10-07 (M3): structural enforcement of a
        # required rel subpath. When the operator sets
        # ``required_rel_subpath`` on a project_scoped root, the
        # rel's ``/``-separated parts must contain that subpath
        # as a CONTIGUOUS subsequence. For ``designer-artifact``
        # the seeded subpath is ``['design', 'mockups']`` — a
        # rel like ``feat/design/mockups/landing.html`` passes
        # (``design``+``mockups`` are adjacent parts), but
        # ``feat/random.html`` 404s uniformly. This is the M3
        # closure: the operator cannot accidentally expose the
        # parent planning tree under a sub-scoped name.
        if entry.required_rel_subpath:
            required = entry.required_rel_subpath
            sub_parts = sub_rel.split("/")
            # Sliding window over sub_parts; require each element
            # of ``required`` to match in order, contiguously.
            # Refuse if any part of ``required`` is empty.
            if any(p == "" for p in required) or len(required) == 0:
                # Misconfiguration — uniform 404, no leak.
                raise RootNotFoundError(root_name)
            match = False
            for start in range(len(sub_parts) - len(required) + 1):
                if sub_parts[start:start + len(required)] == required:
                    match = True
                    break
            if not match:
                raise RootNotFoundError(root_name)

        if self._project_workdir_by_shortname_resolver is None:
            # Lifespan forgot to wire the shortname resolver —
            # treat as a missing project (uniform 404).
            raise RootNotFoundError(root_name)
        workdir = self._project_workdir_by_shortname_resolver(project_shortname)
        if not workdir:
            raise RootNotFoundError(root_name)

        if not entry.path:
            # Same misconfiguration handling as the filesystem
            # branch.
            raise RootNotFoundError(root_name)
        root_dir = Path(workdir) / entry.path
        return self._resolve_under_root(
            root_name, root_dir, sub_rel, entry, root_type="project_scoped"
        )

    def _resolve_tmp_images(
        self,
        root_name: str,
        rel_path: str,
        entry: "LiveViewsRootConfig",
    ) -> ResolvedTarget:
        # The TmpImageStore is the substrate. ``rel_path`` is the
        # bare 32-hex image id; the store's stat_with_meta
        # (REWORK 2026-10-07 m4) returns ``(size, content_type,
        # sha)`` without reading the blob — the router layer
        # does the single read at request time. The sidecar
        # MIME is the only thing that survives from the
        # pre-M4 shape (architect risk #7 — NEVER
        # extension-guessed); the resolve is stat-based, not
        # blob-based, so the ``daemon/routers/tmp_images.py``
        # precedent only carries the MIME contract. A
        # ``/views/tmp-images/<id>`` URL and a
        # ``/api/tmp_images/<id>`` URL still serve the same
        # bytes with the same sidecar-MIME.
        if self._tmp_image_store is None:
            # The lifespan did not wire the store (unwritable
            # data dir, etc.) — uniform 404.
            raise RootNotFoundError(root_name)
        image_id = rel_path.strip()
        # Reject any shape the store would reject. Same regex
        # gate as the original /api/tmp_images router.
        if not re.match(r"^[a-f0-9]{32}$", image_id):
            raise RootNotFoundError(root_name)
        try:
            # REWORK 2026-10-07 (m4): use ``stat_with_meta`` so
            # the resolve layer does NOT read the blob bytes
            # (the prior ``open_with_meta`` call read the full
            # blob just to populate ``size_bytes``, then the
            # router's GET/HEAD layer read it again). The
            # ``stat`` is a no-read kernel call; the sidecar
            # is a small JSON read. The blob is read once, at
            # the router layer.
            size, content_type, _sha = self._tmp_image_store.stat_with_meta(
                image_id
            )
        except Exception as exc:
            # Any error from the store (TmpImageNotFound, torn
            # sidecar, OSError) maps to a uniform 404.
            logger.debug(
                "[LiveViews] tmp-images miss for %s: %s", image_id, exc
            )
            raise RootNotFoundError(root_name) from exc

        # The store's blob is extensionless; we synthesize an
        # "on_disk_path" for the response shape (the router
        # doesn't read it; the dataclass is informational).
        return ResolvedTarget(
            on_disk_path=self._tmp_image_store.dir / image_id,
            content_type=content_type,
            size_bytes=size,
            root_type="tmp_images",
        )

    # ────────────────── tmp-images public open (REWORK m4) ──────────────────

    def open_tmp_image(self, image_id: str) -> tuple[bytes, str, str] | None:
        """Read the bytes + content_type + sha for a tmp-image id.

        REWORK 2026-10-07 (m4): the router previously reached
        into ``self._tmp_image_store.open_with_meta`` (a
        private-attr access from outside the service). The
        public method on the service is the same wire with a
        name that survives grep + review. Returns ``None``
        on any store error (the router collapses ``None`` to
        the uniform 404). The store is the one that owns the
        read; the service is the seam the router reaches.
        """
        if self._tmp_image_store is None:
            return None
        try:
            return self._tmp_image_store.open_with_meta(image_id)
        except Exception as exc:
            logger.debug(
                "[LiveViews] tmp-images open miss for %s: %s",
                image_id,
                exc,
            )
            return None

    # ────────────────── shared containment check ──────────────────

    def _resolve_under_root(
        self,
        root_name: str,
        root_dir: Path,
        rel_path: str,
        entry: "LiveViewsRootConfig",
        *,
        root_type: Literal["filesystem", "project_scoped", "tmp_images"],
    ) -> ResolvedTarget:
        """Containment-resolve a relative path under ``root_dir``.

        The sequence is the architect-ruled layered guard:

        1. ``is_well_formed_rel_path`` already filtered the input
           shape (``..`` segments, control chars, leading ``/``,
           backslashes).
        2. ``root_dir.resolve(strict=False)`` followed by
           ``(root_dir / rel_path).resolve(strict=False)`` so a
           symlink inside the root cannot point outside the
           resolved root boundary. If the resolved candidate
           does not start with the resolved root, REJECT.
        3. Allowlist check on the file extension when the root
           declares ``allowed_extensions`` (None = no gate).
        4. Existence check: missing file → 404 (uniform miss).
        5. Read as a regular file (refuse directories / sockets
           / fifos / device files — those 404 too).
        """
        # Containment under the resolved root_dir:
        # HARDENING (M10): ``Path.resolve()`` can raise OSError
        # for EACCES / ELOOP / ENOTCONN (network FS) / EIO
        # — these would otherwise escape the service's
        # typed-error envelope and surface as a FastAPI 500
        # from the router (which only catches the three typed
        # errors). Collapse OSError into the uniform 404 here
        # so the contract holds: a permission-denied
        # containment check and a path-doesn't-exist are
        # indistinguishable to the client.
        try:
            root_resolved = root_dir.resolve()
            candidate = (root_resolved / rel_path).resolve()
        except OSError as exc:
            # ``raise RootNotFoundError from exc`` chains the
            # original OSError for the daemon log; the
            # client sees the uniform 404 (no errno leak,
            # no path leak).
            raise RootNotFoundError(root_name) from exc
        try:
            candidate.relative_to(root_resolved)
        except ValueError as exc:
            # Symlink escape (or any other ``..`` that slipped
            # past the shape check) — uniform 404.
            raise TraversalError(rel_path) from exc

        # Allowlist (optional):
        if entry.allowed_extensions is not None:
            ext = extension_for(rel_path)
            if ext not in entry.allowed_extensions:
                # Extension not in the allowlist — uniform 404
                # (the file may exist; we just don't serve it).
                raise PathNotFoundError(rel_path)

        # Per-root FILENAME allowlist (BR-18 element 4). The extension
        # gate above says WHICH TYPES may be served; this gate says
        # WHICH FILES inside the root may be served. A pattern miss
        # raises the SAME uniform 404 as a missing file — the caller
        # can probe neither the file's existence nor the root's layout.
        filename_patterns = self._root_filename_patterns.get(root_name)
        # ``is not None`` (NOT a truthiness test) — the EMPTY pattern
        # tuple is a MISCONFIGURATION and must FAIL CLOSED (uniform
        # 404), exactly like the sibling extension gate above.  A root
        # that declares NO patterns is absent from the map (``None``)
        # and keeps the pre-existing behaviour (extension allowlist
        # only).
        if filename_patterns is not None:
            basename = PurePosixPath(rel_path).name
            if not any(
                fnmatch.fnmatchcase(basename, pattern)
                for pattern in filename_patterns
            ):
                raise PathNotFoundError(rel_path)

        # Existence + regular-file check. BOTH the ``is_file()`` probe
        # and the ``stat()`` are wrapped: on a now-ANONYMOUSLY-reachable
        # lane an EACCES / EIO / ELOOP from either call must not escape
        # as a FastAPI 500 — that would be a 500-vs-404 existence
        # oracle (Phase-3 review, cheap fix). Collapse into the SAME
        # typed uniform 404 as a missing file.
        try:
            if not candidate.is_file():
                raise PathNotFoundError(rel_path)
            size = candidate.stat().st_size
        except OSError as exc:
            raise PathNotFoundError(rel_path) from exc
        ext = extension_for(rel_path)
        if is_media_extension(ext):
            max_media = self._config.max_media_bytes
            if size > max_media:
                # Media cap — dedicated 413 (D2), never a 404.
                raise ServedFileTooLargeError(
                    size_bytes=size, max_bytes=max_media, rel_path=rel_path
                )
        else:
            if size > MAX_SERVED_BYTES:
                # Soft cap — uniform miss, no path-disclosure error
                # message. Server-side warning (D2).
                logger.warning(
                    "[LiveViews] non-media file exceeds soft cap: "
                    "root=%s rel=%s size=%d cap=%d",
                    root_name,
                    rel_path,
                    size,
                    MAX_SERVED_BYTES,
                )
                raise PathNotFoundError(rel_path)

        mime = mime_for_extension(ext)
        return ResolvedTarget(
            on_disk_path=candidate,
            content_type=mime,
            size_bytes=size,
            root_type=root_type,
        )

    # ────────────────── URL minting ──────────────────

    def build_url(self, root_name: str, rel_path: str) -> str | None:
        """Return a canonical URL for ``(root_name, rel_path)`` or None.

        None = the root is unknown / disabled / subsystem off.
        The tool surface renders None as an ``Error: ...`` so
        the agent gets a typed rejection (never a partial URL).

        URL shape (Phase 2 resolution chain — see
        :class:`BaseURLResolver` for the precedence):

        * Fully-qualified ``<base>/views/<root>/<rel>`` when the
          resolver returns a base — top wins: operator override
          (``config.live_views.external_base_url``) > Host-capture
          auto-detect (the most recent inbound Host the daemon
          served) > bind evidence (``config.daemon.host``/``port``,
          wildcards mapped to ``127.0.0.1``).

          ENSEMBLE-53 D5: the direct lane now mints against
          ``authenticated_base()`` — authenticated_base_url (validated)
          takes precedence over the public chain above.
        * Path-relative ``/views/<root>/<rel>`` when nothing
          trustworthy resolves (last resort; should become rare
          after Host-capture kicks in).

        ``rel_path`` is NOT URL-encoded here — it must be a
        SAFE, already-resolvable path. The agent supplies it.
        The router / store resolve it later; a bad agent-supplied
        path produces a 404 on the access side, never a broken
        link.
        """
        if not self._config.enabled:
            return None
        if not self.has_root(root_name):
            return None
        if not rel_path:
            return None
        if not is_well_formed_root_name(root_name):
            return None
        if not is_well_formed_rel_path(rel_path):
            return None
        path_part = f"/views/{root_name}/{rel_path}"
        base = self.authenticated_base()
        if base:
            return f"{base}{path_part}"
        return path_part

    def build_public_url(
        self, root_name: str, rel_path: str
    ) -> str | None:
        """Return the public passcode-lane URL for ``(root, rel)`` or None.

        P2 of live-view-passcode (architecture-recommendation.md
        D11:128; phase2-plan.md T2.1). Mirrors :meth:`build_url`
        verbatim with the only delta being the path prefix —
        ``/views/public/<root>/<rel>`` instead of
        ``/views/<root>/<rel>``. The same :class:`BaseURLResolver`
        chain resolves the base; the same well-formed-root /
        well-formed-rel gates apply; the same ``None`` semantics
        hold for unknown / disabled / malformed inputs.

        Returns ``None`` for ``root_name == "public"`` —
        :data:`RESERVED_ROOT_NAMES` forbids a root literally
        named ``public`` (the URL would be unparseable for the
        router; the public-lane router would receive
        ``root="public", rel="<root>/<rel>"`` and refuse).

        Path-relative vs. fully-qualified follows the same
        resolver precedence as :meth:`build_url` (operator
        override > Host-capture auto-detect > bind evidence >
        path-relative last resort).
        """
        if not self._config.enabled:
            return None
        if not rel_path:
            return None
        if not is_well_formed_root_name(root_name):
            return None
        # Reserved-name guard at the URL-builder layer mirrors
        # the config validator + the router mirror — the public
        # lane only serves registered roots; ``public`` itself is
        # reserved so the URL shape stays parseable (architecture-
        # recommendation.md D1:27).
        if is_reserved_root_name(root_name):
            return None
        if not self.has_root(root_name):
            return None
        if not is_well_formed_rel_path(rel_path):
            return None
        path_part = f"{PUBLIC_NAMESPACE}/{root_name}/{rel_path}"
        base = self._base_url_resolver.resolve()
        if base:
            return f"{base}{path_part}"
        return path_part


# ─────────────────────────────────────────────────────────────────
# Vendored Mermaid asset (Phase 3: live-view mermaid rendering)
# ─────────────────────────────────────────────────────────────────

# Vendored mermaid.js, copied verbatim from
# ``@mermaid-js/mermaid-cli@12.0.0/node_modules/mermaid@12.1.0/dist/mermaid.min.js``
# (the IIFE build — sets ``globalThis.mermaid`` when loaded as a
# plain ``<script>`` tag). Provenance + SHA-256 in
# ``daemon/services/live_views/assets/mermaid/PROVENANCE.md`` and
# ``SHA256SUMS``. The script lives in-repo so the live-views
# subsystem is render-capable offline (no CDN) and the OAuth-
# proxy gate in front of /views applies to the asset fetch too.
#
# Version pinned to 12.1.0 to match the major that the charter
# lane's ``mmdc-v12`` toolchain renders with
# (``agents/charter/skills-template/install-mermaid-cli.md`` —
# ``mermaidCli: 12`` pin, ``mermaid-cli@12.0.0`` internally ships
# ``mermaid@12.x``). Charter-rendered PNGs and browser-rendered
# SVGs agree on syntax + theme defaults by construction.
#
# Resolved at request time via :func:`mermaid_asset_url` (the
# router hard-codes the public URL path; the function reads the
# vendored bytes from disk + computes the SRI hash lazily). The
# route family is mounted on the daemon ``app`` (not ``api_router``)
# so the same auth-gate as the rest of /views protects the asset
# fetch.
_MERMAID_ASSET_REL_PATH = "daemon/services/live_views/assets/mermaid/mermaid.min.js"
_MERMAID_ASSET_PUBLIC_URL_PATH = "/views/assets/mermaid/mermaid.min.js"
# P2 of live-view-passcode (T2.10): the public-lane mirrored
# path. The vendored bundle is served at BOTH paths via the
# gate-free asset alias route (architecture-recommendation.md
# D11:130); wrapper pages emitted on the public lane reference
# THIS path so the asset fetch rides the public-lane exemption.
# Do NOT widen the direct-lane exemption to ``/views/assets``
# (the same lockdown headers apply, but the gating exemption
# is exact-prefix on ``/views/public``).
_MERMAID_ASSET_PUBLIC_URL_PATH_PUBLIC = (
    "/views/public/assets/mermaid/mermaid.min.js"
)
_MERMAID_ASSET_PUBLIC_MIME = "application/javascript; charset=utf-8"
# SHA-256 of the vendored bytes, base64-prefixed per W3C SRI
# (``sha256-...``). Verified at vendoring time; documented in
# ``PROVENANCE.md``. Re-verified per file version via
# :func:`_vendored_mermaid_asset` (memoised on the
# ``(st_mtime_ns, st_size)`` identity — re-verified only when the
# stat identity changes) so a corrupted/tampered on-disk asset
# fails closed at first request rather than silently shipping a
# different script to the browser.
# Computed from the hex digest
# ``6484afc32872a3aa16cac9a76ba1816a1ed4cc870a6593cc2e17757750f518b2``
# (recorded in ``SHA256SUMS`` next to the file).
_MERMAID_ASSET_SRI_SHA256 = (
    "sha256-ZISvwyhyo6oWysmna6GBah7UzIcKZZPMLhd1d1D1GLI="
)


def _vendored_mermaid_asset_path() -> Path:
    """Return the on-disk path of the vendored ``mermaid.min.js``.

    The vendored asset sits beside this module so PyInstaller's
    ``datas=[]`` entry can ship it via the same source-relative
    shape (``daemon/services/live_views/assets/mermaid/mermaid.min.js``)
    that the running Python interpreter imports ``live_views.py``
    from. Frozen-binary runs resolve ``__file__`` into PyInstaller's
    ``_MEIPASS`` archive, where the same relative path resolves to
    the extracted data file. Source-binary runs resolve it on disk.
    """
    return (
        Path(__file__).parent
        / "live_views"
        / "assets"
        / "mermaid"
        / "mermaid.min.js"
    )


@dataclass(frozen=True)
class _MermaidAssetRecord:
    """Verified vendored-asset serving record (W2+W3 single-pass form).

    Built ONCE per on-disk file version: the bytes are read once,
    the SHA-256 is computed once, and the hex digest (``SHA256SUMS``
    pin form), the W3C-SRI base64 form (wrapper ``integrity=``
    attribute) and the strong ETag are ALL derived from that
    single digest pass.
    """

    data: bytes
    sha256_hex: str
    sri: str
    etag: str


# Memoisation slot for :func:`_vendored_mermaid_asset` —
# ``((st_mtime_ns, st_size), record)``. A file version is
# identified by its stat identity: as long as BOTH the mtime (ns)
# and the size are unchanged, the already-verified record is
# served without re-reading or re-hashing the ~5.2 MiB bundle.
# Any change to either component (re-vendor, touch, corruption
# that shifts size) forces a fresh read + hash + fail-closed
# verification. A failing version is NEVER cached, so a tampered
# asset keeps failing closed on every request until repaired.
_MERMAID_ASSET_CACHE: (
    "tuple[tuple[int, int], _MermaidAssetRecord] | None"
) = None


def _vendored_mermaid_asset() -> _MermaidAssetRecord:
    """Return the verified vendored asset record (memoised per file version).

    W2+W3 (fix pack 2026-10-17): the prior shape re-read the
    ~5.2 MiB bundle and re-hashed it on EVERY request — and read
    it TWICE (once inside :func:`_verify_vendored_mermaid_sha256`,
    once again in :func:`_vendored_mermaid_bytes`). This shape
    reads the bytes ONCE per ``(st_mtime_ns, st_size)`` version,
    computes the SHA-256 ONCE from that single read, and derives
    BOTH pin forms (hex for ``SHA256SUMS``, base64 for the W3C
    SRI) plus the strong ETag from the same digest. Verification
    re-runs only when the stat identity changes.

    Fail-closed posture preserved exactly: a missing asset raises
    :class:`FileNotFoundError`; a hash mismatch against the pinned
    SRI (or drift between the two pin forms) raises
    :class:`RuntimeError` — and the failing version is not cached,
    so the next request re-attempts verification rather than
    serving a bad record.
    """
    global _MERMAID_ASSET_CACHE
    import base64
    import hashlib

    asset_path = _vendored_mermaid_asset_path()
    if not asset_path.is_file():
        raise FileNotFoundError(
            f"vendored mermaid asset missing: {asset_path}"
        )
    st = asset_path.stat()
    identity = (st.st_mtime_ns, st.st_size)
    cached = _MERMAID_ASSET_CACHE
    if cached is not None and cached[0] == identity:
        return cached[1]

    # Single read + single hash pass per file version; every
    # downstream form is derived from THIS digest object.
    raw = asset_path.read_bytes()
    digest = hashlib.sha256(raw)
    h_hex = digest.hexdigest()
    h_b64 = base64.b64encode(digest.digest()).decode("ascii")
    expected_sri = _MERMAID_ASSET_SRI_SHA256
    if not expected_sri.startswith("sha256-"):
        raise RuntimeError(
            "vendored mermaid SRI hash is malformed (must start with "
            "'sha256-'); the constant in "
            "daemon/services/live_views.py is wrong"
        )
    expected_b64 = expected_sri[len("sha256-"):]
    if h_b64 != expected_b64:
        raise RuntimeError(
            f"vendored mermaid asset hash mismatch: expected "
            f"sha256-{expected_b64}, got sha256-{h_b64} — refuse to serve. "
            f"Re-vendor from daemon/services/live_views/assets/mermaid/PROVENANCE.md"
        )
    # Re-derive the expected hex from the SRI base64 form so a
    # mismatch between the two pin forms is caught at request
    # time (defense in depth — a vendoring-time mistake that
    # updates one form but forgets the other surfaces here
    # instead of at byte-level rendering).
    expected_hex = (
        base64.b64decode(expected_b64).hex()
    )
    if h_hex != expected_hex:
        raise RuntimeError(
            f"vendored mermaid asset hex digest drift: SHA256SUMS "
            f"records {h_hex}, the in-code SRI form expects "
            f"{expected_hex}. Update both pins atomically — refuse to serve."
        )
    record = _MermaidAssetRecord(
        data=raw,
        sha256_hex=h_hex,
        sri=f"sha256-{h_b64}",
        etag=f'"{h_hex}"',
    )
    _MERMAID_ASSET_CACHE = (identity, record)
    return record


def _verify_vendored_mermaid_sha256() -> None:
    """Fail-closed check that the vendored asset matches the pinned hash.

    W2+W3: the actual verification now runs inside the memoised
    :func:`_vendored_mermaid_asset` loader (read once + hash once
    per ``(st_mtime_ns, st_size)`` file version, fail-closed on
    any mismatch). This shim forces the verification pass by
    resolving the record: a memoisation hit means the current
    file version was already verified; a miss triggers the full
    read + hash + verify. A failing version is never cached, so
    a corrupted/tampered asset keeps raising here on every call.

    Kept as a named seam because the vendoring runbook, the
    router docs, and existing tests reference it: a deployment
    whose vendored file was tampered with (or never landed
    because ``ensemble.spec`` was edited to drop the data entry)
    must NOT keep serving a different script to the browser —
    the request must fail loudly.
    """
    _vendored_mermaid_asset()


def _vendored_mermaid_bytes() -> bytes:
    """Return the verified vendored mermaid.js bytes (memoised)."""
    return _vendored_mermaid_asset().data


def mermaid_asset_url(*, public: bool = False) -> str:
    """Return the URL the wrapper page should ``<script src=>``.

    Always ``/views/assets/mermaid/mermaid.min.js`` for the
    direct lane (path-relative, behind the OAuth-proxy gate the
    operator fronts the daemon with — the documented deployment
    posture in ``docs/runbooks/live-views.md``).

    For the public lane (``public=True``) the URL is the
    mirrored ``/views/public/assets/mermaid/mermaid.min.js``
    path — the public-lane asset alias (T2.10;
    architecture-recommendation.md D11:130). The same vendored
    bundle, the same ``_ASSET_HEADERS`` lockdown, but the
    public path so it rides the public-lane exemption in BOTH
    deployment states (State-A oauth2-proxy ``PathPrefix
    /views/public`` rule, State-B code-seeded prefix tag).
    """
    if public:
        return _MERMAID_ASSET_PUBLIC_URL_PATH_PUBLIC
    return _MERMAID_ASSET_PUBLIC_URL_PATH


def is_mermaid_extension(extension: str) -> bool:
    """Return True iff the lowercase file extension is ``mmd`` or ``mermaid``.

    Used by the router to intercept ``.mmd``/``.mermaid`` requests
    BEFORE the file-byte path so the wrapper page is rendered
    instead of raw text. Case-insensitive (the extension is
    already lowercased by :func:`extension_for` before reaching
    here, but the explicit check is the load-bearing boundary).
    """
    return extension in ("mmd", "mermaid")


# ─────────────────────────────────────────────────────────────────
# Markdown rendering (Phase 2: content-aware smart rendering)
# ─────────────────────────────────────────────────────────────────

# Pinned CDN URLs + SRI hashes. The pin + integrity attribute
# combo is the security contract: a CDN compromise cannot inject
# new JS without the SRI failing (the browser refuses to load),
# and the CSP in ``_MARKDOWN_CSP_TEMPLATE`` further restricts
# allowed script origins to ``cdn.jsdelivr.net`` only.
# Versions are pinned to current stable releases of the
# ``marked`` markdown renderer and ``DOMPurify`` XSS sanitizer.
#
# Marked 12.0.2 — ``https://cdn.jsdelivr.net/npm/marked@12.0.2/marked.min.js``
# DOMPurify 3.0.11 — ``https://cdn.jsdelivr.net/npm/dompurify@3.0.11/dist/purify.min.js``
# SRI hashes computed locally:
#   marked     sha384-/TQbtLCAerC3jgaim+N78RZSDYV7ryeoBCVqTuzRrFec2akfBkHS7ACQ3PQhvMVi
#   dompurify  sha384-Ic7KEGROu37YaruU6NyiYeib7UhjFyDZQ5fzBAji965L75T/4LGk5nzwMEjNGexs
MARKED_CDN_URL = "https://cdn.jsdelivr.net/npm/marked@12.0.2/marked.min.js"
MARKED_CDN_INTEGRITY = (
    "sha384-/TQbtLCAerC3jgaim+N78RZSDYV7ryeoBCVqTuzRrFec2akfBkHS7ACQ3PQhvMVi"
)
DOMPURIFY_CDN_URL = (
    "https://cdn.jsdelivr.net/npm/dompurify@3.0.11/dist/purify.min.js"
)
DOMPURIFY_CDN_INTEGRITY = (
    "sha384-Ic7KEGROu37YaruU6NyiYeib7UhjFyDZQ5fzBAji965L75T/4LGk5nzwMEjNGexs"
)

# Content-Security-Policy applied to the markdown wrapper page.
# The CSP allows:
#   - scripts from self + jsdelivr (marked + DOMPurify CDN);
#   - one inline bootstrap script per request via the per-request
#     ``nonce`` (NO ``unsafe-inline`` for scripts — the nonce is
#     the strict mechanism);
#   - styles from self + one inline <style> per request via nonce
#     + ``unsafe-inline`` (documented: markdown-emitted inline
#     style attrs may slip through DOMPurify when authors use raw
#     HTML in markdown; the trade-off is documented in the runbook
#     and the wrapper gracefully degrades when this attribute is
#     removed);
#   - images from self + data: URIs (data: covers inline SVG and
#     base64-embedded images in markdown);
#   - object-src 'none' (no plugins), base-uri 'self' (no <base>
#     hijack), form-action 'self' (no form posting to attacker
#     hosts), frame-ancestors 'none' (no embedding in attacker
#     iframes).
_MARKDOWN_CSP_TEMPLATE = (
    "default-src 'self'; "
    "script-src 'self' https://cdn.jsdelivr.net 'nonce-{nonce}'; "
    "style-src 'self' 'nonce-{nonce}' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

# The wrapper page template. The raw markdown is embedded (escaped
# via ``html.escape``) inside the ``<article id="rendered"><pre>``
# so it serves as the readable fallback for NO-JS, JS-failed, or
# CDN-unreachable cases — the bootstrap script either rewrites
# the ``<article>`` with sanitized rendered HTML or leaves the
# raw markdown visible (whichever is feasible given runtime state).
#
# Marked does NOT escape raw HTML in markdown by default in v12 —
# that is why DOMPurify is mandatory on the output. The wrapper
# also keeps the embedded ``<pre>`` outside the live body content
# path until the bootstrap rewrites the article, so a malicious
# header cannot force-execute by targeting the embedded text (the
# only consumer is the bootstrap ``script``, which only renders
# sanitized output).
_MARKDOWN_WRAPPER_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style nonce="{nonce}">
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; max-width: 920px; margin: 2em auto; padding: 0 1em; line-height: 1.5; color: #222; }}
  pre {{ white-space: pre-wrap; word-wrap: break-word; background: #f6f8fa; padding: 1em; border-radius: 4px; overflow-x: auto; }}
  article {{ line-height: 1.6; overflow-x: auto; }}
  article h1, article h2, article h3 {{ line-height: 1.25; margin-top: 1.5em; }}
  article code {{ background: #f6f8fa; padding: 0.15em 0.3em; border-radius: 3px; }}
  article pre code {{ background: transparent; padding: 0; }}
  article a {{ color: #0366d6; }}
  article blockquote {{ border-left: 4px solid #dfe2e5; margin: 0; padding: 0 1em; }}
  article table {{ border-collapse: collapse; }}
  article table th, article table td {{ border: 1px solid #dfe2e5; padding: 0.4em 0.8em; }}
</style>
</head>
<body>
<article id="rendered"><pre>{escaped_markdown}</pre></article>
<script src="{marked_url}" integrity="{marked_integrity}" crossorigin="anonymous" nonce="{nonce}"></script>
<script src="{dompurify_url}" integrity="{dompurify_integrity}" crossorigin="anonymous" nonce="{nonce}"></script>
<script nonce="{nonce}">
(function() {{
  var article = document.getElementById('rendered');
  if (!article) {{ return; }}
  var raw = article.textContent || '';
  try {{
    // Phase 2 follow-up — bootstrap guard tightening:
    //
    // * ``typeof marked.parse === 'function'`` — not just
    //   ``typeof marked !== 'undefined'`` — a future marked
    //   release that ships without ``parse`` (e.g. ESM-default
    //   re-export shape) would otherwise leave us with a
    //   defined object that throws ``TypeError: marked.parse
    //   is not a function`` at the call site; the catch block
    //   already swallows it but we want a deterministic guard.
    // * DOMPurify availability guard was always present; the
    //   pin test (``test_bootstrap_guards_precede_render_call``)
    //   asserts both guards textually precede the
    //   ``marked.parse(raw)`` call so a render-then-guard
    //   reorder fails the test.
    if (typeof marked === 'undefined') {{ throw new Error('marked not loaded'); }}
    if (typeof marked.parse !== 'function') {{ throw new Error('marked.parse is not a function'); }}
    if (typeof DOMPurify === 'undefined') {{ throw new Error('DOMPurify not loaded'); }}
    if (typeof DOMPurify.sanitize !== 'function') {{ throw new Error('DOMPurify.sanitize is not a function'); }}
    var html = marked.parse(raw);
    var safe = DOMPurify.sanitize(html, {{ USE_PROFILES: {{ html: true }} }});
    article.innerHTML = safe;
  }} catch (e) {{
    // Bootstrap failed (JS off, CDN unreachable, marked/DOMPurify
    // missing, or a guard tripped). Leave the embedded <pre> with
    // raw markdown visible — graceful degradation contract.
  }}
}})();
</script>
</body>
</html>
"""


def new_csp_nonce() -> str:
    """Generate a per-request CSP nonce (base64-url, ~22 chars).

    The middleware-style per-request nonce closes the inline-
    script injection vector: the bootstrap ``<script nonce=>``
    is the only inline script allowed by the CSP, and the
    nonce changes on every request.
    """
    return secrets.token_urlsafe(16)


def render_markdown_wrapper(
    *,
    rel_path: str,
    markdown_text: str,
    nonce: str | None = None,
) -> tuple[str, dict[str, str]]:
    """Return ``(html_body, headers)`` for the markdown wrapper.

    The caller (``daemon/routers/live_views.py``) wraps the
    tuple in a FastAPI ``Response`` so this module stays free
    of FastAPI imports. The headers include the per-response
    CSP nonce and the same hardening headers as raw serving
    (``X-Content-Type-Options: nosniff`` + ``Cache-Control``).

    The raw markdown is HTML-escaped before being embedded in
    the wrapper's ``<article><pre>`` element. The bootstrap
    script reads ``article.textContent`` (which auto-decodes
    the entities back to the original markdown source) and
    runs marked.parse + DOMPurify.sanitize. The raw form
    stays in the DOM until the bootstrap rewrites the article;
    if the bootstrap never runs (JS off / CDN unreachable),
    the raw markdown is the page's content — readable, never
    blank.
    """
    nonce = nonce or new_csp_nonce()
    title = f"{rel_path} - live view"
    body = _MARKDOWN_WRAPPER_HTML.format(
        title=html.escape(title),
        escaped_markdown=html.escape(markdown_text),
        nonce=html.escape(nonce),
        marked_url=MARKED_CDN_URL,
        marked_integrity=MARKED_CDN_INTEGRITY,
        dompurify_url=DOMPURIFY_CDN_URL,
        dompurify_integrity=DOMPURIFY_CDN_INTEGRITY,
    )
    headers: dict[str, str] = {
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=60",
        "Content-Security-Policy": _MARKDOWN_CSP_TEMPLATE.format(nonce=nonce),
        # Phase 2 follow-up — ``Referrer-Policy: no-referrer`` on
        # the markdown wrapper only (not raw .html / image / text
        # responses — those are operator-curated artifacts whose
        # outbound linking behavior we don't presume to override).
        # The wrapper's bootstrap script rewrites ``article.innerHTML``
        # with sanitized HTML that may carry user-authored ``href=``
        # values; suppressing the Referer prevents the destination site
        # from learning the artifact path came from our daemon
        # (defense in depth — a leaked path is informational, not
        # secret, but path leakage correlates with URL-space probing).
        "Referrer-Policy": "no-referrer",
    }
    return body, headers


def is_markdown_content_type(content_type: str) -> bool:
    """Return True iff ``content_type`` advertises a markdown variant.

    Catches both ``text/markdown`` (canonical) and
    ``text/x-markdown`` (some user agents / older clients) with
    any charset suffix stripped.
    """
    base = content_type.split(";", 1)[0].strip().lower()
    return base in ("text/markdown", "text/x-markdown")


# ─────────────────────────────────────────────────────────────────
# Mermaid rendering (Phase 3: .mmd/.mermaid wrapper + MD mermaid
# fences; extends the markdown wrapper above)
# ─────────────────────────────────────────────────────────────────

# CSP for the mermaid-wrapper page. Stricter than the markdown
# wrapper: NO external CDN script origins (the vendored mermaid.js
# is served from /views/assets/... which is ``self``). The only
# script sources are:
#
#   * ``'self'`` — the vendored mermaid.js asset
#   * ``'nonce-...'`` — the per-request nonced bootstrap script
#
# ``img-src 'self' data:`` mirrors the markdown wrapper.
#
# ``style-src 'self' 'unsafe-inline'`` (NO nonce) is REQUIRED: the
# mermaid runtime applies inline ``style="..."`` attributes to
# SVG nodes at render time (no element-level nonce), and per
# CSP3 (https://www.w3.org/TR/CSP3/#match-element-to-source-list)
# when a directive contains BOTH ``'nonce-X'`` and ``'unsafe-inline'``
# browsers IGNORE ``'unsafe-inline'`` and require nonce matches.
# Keeping the style nonce would therefore BLACK-FILL every SVG
# shape (the SVG fills/strokes are inline style attributes the
# runtime applies after page load). Without the style nonce,
# ``'unsafe-inline'`` is honored and the SVG renders correctly.
# The inline ``<style>`` element in the wrapper HTML no longer
# carries the nonce attribute (it is unused and would only
# confuse later readers).
_MERMAID_CSP_TEMPLATE = (
    "default-src 'self'; "
    "script-src 'self' 'nonce-{nonce}'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

# CSP for the markdown wrapper when it ALSO needs mermaid.js
# (the .md file contains ```mermaid fences). The CDN allowlist
# (``cdn.jsdelivr.net``) is KEPT in this variant — marked +
# DOMPurify are still CDN-loaded on the mermaid-aware page
# (vendoring them is out of scope), so dropping the allowlist
# would break the page's own renderer + sanitizer. What the
# variant changes is the mermaid runtime: it loads from
# ``self`` (the vendored asset at ``/views/assets/...``) instead
# of a third CDN fetch — same-origin, SRI-pinned, riding the
# same /views gate. Strictness otherwise mirrors the plain
# mermaid wrapper (no ``unsafe-eval``; nonce-gated bootstrap).
#
# ``style-src 'self' 'unsafe-inline'`` (NO nonce) is REQUIRED
# for the same CSP3 reason as ``_MERMAID_CSP_TEMPLATE`` above:
# the mermaid runtime applies inline ``style="..."`` attrs to
# SVG nodes post-load (no element-level nonce); when a
# directive contains BOTH ``'nonce-X'`` and ``'unsafe-inline'``
# browsers IGNORE ``'unsafe-inline'`` and require nonce matches,
# which would silently black-fill every mermaid SVG on the
# markdown-fence path. The inline ``<style>`` element in
# ``_MARKDOWN_MERMAID_WRAPPER_HTML`` loses its ``nonce`` attr
# (unused; ``<script>`` nonces unchanged). The script policy
# (jsdelivr CDN allowlist + per-request nonce) is unchanged.
_MARKDOWN_MERMAID_CSP_TEMPLATE = (
    "default-src 'self'; "
    "script-src 'self' https://cdn.jsdelivr.net 'nonce-{nonce}'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

# Mermaid wrapper page template. Loads the vendored mermaid.js
# (SRI hash pinned), initializes mermaid with
# ``securityLevel: 'strict'`` (blocks HTML in labels — defense in
# depth even though we already fetch untrusted text), and
# renders the diagram into the ``<div id="diagram">`` element.
#
# The raw .mmd source is fetched from ``?raw=1`` (same URL with
# the raw query) so the wrapper never embeds file content into
# HTML/JS strings server-side — the only cross-trust surface is
# the JSON response from a fetch we control.
#
# The diagram container is wrapped in a horizontally-scrollable
# element (``<div class="diagram-scroll">``) so wide diagrams
# never break page layout on narrow viewports (mobile is a
# PRIMARY consumption device per the architect ruling). The
# wrapper also exposes a visible ``view raw`` link so the user
# can always reach the raw text.
_MERMAID_WRAPPER_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; max-width: 100%; margin: 0; padding: 0; line-height: 1.5; color: #222; box-sizing: border-box; }}
  body *, body *::before, body *::after {{ box-sizing: inherit; }}
  .topbar {{ display: flex; flex-wrap: wrap; align-items: center; gap: 0.75em; padding: 0.75em 1em; background: #f6f8fa; border-bottom: 1px solid #dfe2e5; font-size: 0.95em; }}
  .topbar .title {{ font-weight: 600; word-break: break-all; min-width: 0; flex: 1 1 auto; }}
  .topbar a {{ color: #0366d6; text-decoration: none; padding: 0.4em 0.7em; min-height: 32px; min-width: 32px; display: inline-flex; align-items: center; border-radius: 4px; }}
  .topbar a:hover, .topbar a:focus {{ background: #e8f0fa; outline: none; }}
  main {{ padding: 1em; max-width: 100%; }}
  .diagram-scroll {{ width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; border: 1px solid #dfe2e5; border-radius: 4px; background: #fff; padding: 0.5em; touch-action: pan-x pan-y; }}
  .diagram-scroll .mermaid {{ display: block; min-width: 0; }}
  .status {{ font-size: 0.85em; color: #586069; padding: 0.5em 0; }}
  .error {{ color: #b00020; padding: 0.5em; background: #fff5f5; border: 1px solid #ffd0d0; border-radius: 4px; }}
  .raw-fallback {{ white-space: pre-wrap; word-wrap: break-word; background: #f6f8fa; padding: 1em; border-radius: 4px; overflow-x: auto; }}
</style>
</head>
<body>
<div class="topbar">
  <span class="title">{title}</span>
  <a href="{raw_href}" id="raw-link">view raw / download</a>
</div>
<main>
  <div class="status" id="status">loading diagram…</div>
  <div class="diagram-scroll" id="diagram-scroll">
    <div class="mermaid" id="diagram"></div>
  </div>
  <pre class="raw-fallback" id="raw-fallback" hidden></pre>
</main>
<script src="{mermaid_url}" integrity="{mermaid_integrity}" crossorigin="anonymous" nonce="{nonce}"></script>
<script nonce="{nonce}">
(function() {{
  var statusEl = document.getElementById('status');
  var diagramEl = document.getElementById('diagram');
  var fallbackEl = document.getElementById('raw-fallback');
  var rawHref = document.getElementById('raw-link').getAttribute('href');
  function showError(msg, rawText) {{
    statusEl.textContent = '';
    var err = document.createElement('div');
    err.className = 'error';
    err.textContent = msg;
    statusEl.appendChild(err);
    if (rawText != null) {{
      fallbackEl.textContent = rawText;
      fallbackEl.hidden = false;
    }}
  }}
  // Guard tightening (mirrors the markdown wrapper's pattern):
  // the IIFE bundle sets ``globalThis.mermaid`` so a bare
  // ``typeof mermaid === 'undefined'`` is the right availability
  // check. The ``run`` function is the v10+ rendering entry
  // point; v11+ deprecated the older ``init``+``render`` pair.
  if (typeof mermaid === 'undefined') {{
    showError('mermaid not loaded — asset fetch failed or script blocked.');
    return;
  }}
  if (typeof mermaid.initialize !== 'function') {{
    showError('mermaid.initialize is not a function — version mismatch.');
    return;
  }}
  if (typeof mermaid.run !== 'function') {{
    showError('mermaid.run is not a function — version mismatch.');
    return;
  }}
  try {{
    mermaid.initialize({{
      startOnLoad: false,
      securityLevel: 'strict',
      // Theming — match the daemon's light-background page; the
      // chart lane's render uses mmdc defaults which are
      // light-theme. Charter-rendered PNGs and our browser-
      // rendered SVGs agree on color defaults.
      theme: 'default',
    }});
  }} catch (e) {{
    showError('mermaid.initialize failed: ' + (e && e.message ? e.message : String(e)));
    return;
  }}
  fetch(rawHref, {{ credentials: 'same-origin' }})
    .then(function(r) {{
      if (!r.ok) {{ throw new Error('raw fetch HTTP ' + r.status); }}
      return r.text();
    }})
    .then(function(source) {{
      diagramEl.textContent = source;
      statusEl.textContent = 'rendering…';
      return mermaid.run({{ nodes: [diagramEl] }});
    }})
    .then(function() {{
      statusEl.textContent = '';
    }})
    .catch(function(e) {{
      var src = fallbackEl.textContent || diagramEl.textContent || '';
      showError('render failed: ' + (e && e.message ? e.message : String(e)), src);
    }});
}})();
</script>
</body>
</html>
"""


def render_mermaid_wrapper(
    *,
    rel_path: str,
    nonce: str | None = None,
    public: bool = False,
) -> tuple[str, dict[str, str]]:
    """Return ``(html_body, headers)`` for the .mmd/.mermaid wrapper.

    The wrapper fetches the raw source via ``?raw=1`` (the
    SAME URL the browser just loaded, plus a query param), so
    the rendering path never embeds the file's bytes into
    HTML/JS strings server-side. The raw source URL is the
    only untrusted-text surface, and it flows into ``<div
    class="mermaid">.textContent`` (which mermaid's own
    renderer then consumes — never our HTML, never an inline
    script).

    The CSP is stricter than the markdown wrapper's: the only
    allowed script sources are ``self`` (the vendored
    mermaid.js asset) and the per-request nonce. No external
    CDN origins, no ``unsafe-inline`` for scripts. The
    response carries the standard hardening headers (nosniff,
    cache-control) and the per-request Referrer-Policy
    suppression that the markdown wrapper uses.

    Args:
        rel_path: The view relative path (used in the page
            title and the ``?raw=1`` URL the wrapper fetches).
        nonce: Optional CSP nonce; defaults to a fresh one.
        public: When ``True``, emits the public-lane asset
            URL (T2.10 — architecture-recommendation.md
            D11:130). The raw URL is the same ``?raw=1``
            shape the browser just loaded (the URL of the
            view page is the same shape on both lanes).
    """
    nonce = nonce or new_csp_nonce()
    title = f"{rel_path} - live view"
    # The raw URL is the SAME path the browser just loaded,
    # with the raw=1 query. The wrapper page itself uses
    # path-relative resolution so the wrapper works behind
    # any operator-fronted proxy.
    raw_href = "?raw=1"
    body = _MERMAID_WRAPPER_HTML.format(
        title=html.escape(title),
        raw_href=html.escape(raw_href, quote=True),
        nonce=html.escape(nonce),
        mermaid_url=html.escape(
            mermaid_asset_url(public=public), quote=True
        ),
        mermaid_integrity=html.escape(_MERMAID_ASSET_SRI_SHA256),
    )
    headers: dict[str, str] = {
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=60",
        "Content-Security-Policy": _MERMAID_CSP_TEMPLATE.format(nonce=nonce),
        "Referrer-Policy": "no-referrer",
    }
    return body, headers


def markdown_wrapper_uses_mermaid(markdown_text: str) -> bool:
    """Return True iff the markdown contains a ``mermaid`` fenced code block.

    Used by the router + wrapper to decide whether to ship
    the mermaid-aware variant of the markdown wrapper
    (loads the vendored mermaid asset + bootstraps
    ``mermaid.run`` after DOMPurify) or the existing
    CDN-marked variant. Cheap scan over the text — no
    full parse needed (the result is a yes/no, not which
    block).

    Detection rule: a line that EXACTLY matches
    `````mermaid`` (three-or-more backticks followed by the
    word ``mermaid`` and optional whitespace, then a
    newline) is a fence opener. Tildes (``~~~mermaid``) are
    the alternative fence syntax; we honor them too.
    """
    import re

    return bool(
        re.search(
            r"^(?:`{3,}|~{3,})\s*mermaid\s*$",
            markdown_text,
            flags=re.MULTILINE,
        )
    )


def render_markdown_wrapper_with_mermaid(
    *,
    rel_path: str,
    markdown_text: str,
    nonce: str | None = None,
    public: bool = False,
) -> tuple[str, dict[str, str]]:
    """Return ``(html_body, headers)`` for the markdown wrapper that
    ALSO renders ``mermaid`` fenced code blocks.

    This is an EXTENSION of :func:`render_markdown_wrapper`
    (which it does NOT replace). The two wrappers share
    their hardening posture: nosniff, CSP nonce, DOMPurify
    sanitization of marked's output, and ``Referrer-Policy:
    no-referrer`` on every response.

    Args:
        rel_path: The view relative path (used in the page
            title).
        markdown_text: The raw markdown bytes (UTF-8 text;
            the wrapper HTML-escapes before injecting).
        nonce: Optional CSP nonce; defaults to a fresh one.
        public: When ``True``, emits the public-lane asset
            URL (T2.10 — architecture-recommendation.md
            D11:130). The marked + DOMPurify CDN URLs are
            unchanged (CSP allows external CDN scripts on
            both lanes; the mermaid asset URL is the
            in-house mirror).

    How mermaid fences are rendered:
      1. marked (v12, CDN-loaded) parses the markdown; by
         default, ``language-mermaid`` code blocks become
         ``<pre><code class="language-mermaid">…</code></pre>``.
      2. DOMPurify sanitizes the HTML (unchanged contract).
      3. The bootstrap script walks the article DOM,
         finds every ``pre code.language-mermaid`` block,
         moves the source text into a fresh
         ``<pre class="mermaid">…</pre>`` element in place
         of the original code block, then calls
         ``mermaid.run({nodes: [...]})`` to render them.
      4. The vendored ``/views/assets/mermaid/mermaid.min.js``
         asset is loaded via ``<script src=…>`` (SRI
         pinned); it sets ``globalThis.mermaid`` and
         exposes ``mermaid.run``.

    The CSP for this variant KEEPS the CDN-marked +
    DOMPurify allowlist (out of scope to vendor them) but
    also adds ``/views/assets/mermaid/mermaid.min.js`` via
    the same ``'self'`` directive that already permits
    same-origin scripts — no CSP change is needed because
    the vendored asset is served from ``self``.
    """
    nonce = nonce or new_csp_nonce()
    title = f"{rel_path} - live view"
    body = _MARKDOWN_MERMAID_WRAPPER_HTML.format(
        title=html.escape(title),
        escaped_markdown=html.escape(markdown_text),
        nonce=html.escape(nonce),
        marked_url=MARKED_CDN_URL,
        marked_integrity=MARKED_CDN_INTEGRITY,
        dompurify_url=DOMPURIFY_CDN_URL,
        dompurify_integrity=DOMPURIFY_CDN_INTEGRITY,
        mermaid_url=html.escape(mermaid_asset_url(public=public), quote=True),
        mermaid_integrity=html.escape(_MERMAID_ASSET_SRI_SHA256),
    )
    headers: dict[str, str] = {
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=60",
        "Content-Security-Policy": _MARKDOWN_MERMAID_CSP_TEMPLATE.format(nonce=nonce),
        "Referrer-Policy": "no-referrer",
    }
    return body, headers


# Markdown wrapper template with mermaid-fence rendering support.
# Mirrors ``_MARKDOWN_WRAPPER_HTML`` (above) with these extensions:
#
#   * Loads the vendored ``/views/assets/mermaid/mermaid.min.js``
#     asset (SRI pinned) AFTER marked + DOMPurify — the bootstrap
#     only calls ``mermaid.run`` when at least one
#     ``language-mermaid`` code block survived sanitization.
#   * Bootstrap: after marked.parse + DOMPurify.sanitize writes
#     ``article.innerHTML``, walks the article DOM and rewrites
#     every ``pre code.language-mermaid`` to
#     ``pre.mermaid > text-node`` (mermaid's preferred shape).
#   * Bootstrap THEN calls ``mermaid.initialize({securityLevel:
#     'strict'})`` + ``mermaid.run({nodes: [...]})`` only if the
#     rewrite produced ≥ 1 mermaid element.
#   * Defensive guards: each external script + the bootstrap
#     function-shape calls all have availability guards so a
#     missing asset / broken CDN degrades to readable raw
#     markdown (same graceful-degradation contract as the
#     existing wrapper).
_MARKDOWN_MERMAID_WRAPPER_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; max-width: 920px; margin: 2em auto; padding: 0 1em; line-height: 1.5; color: #222; }}
  pre {{ white-space: pre-wrap; word-wrap: break-word; background: #f6f8fa; padding: 1em; border-radius: 4px; overflow-x: auto; }}
  article {{ line-height: 1.6; overflow-x: auto; }}
  article h1, article h2, article h3 {{ line-height: 1.25; margin-top: 1.5em; }}
  article code {{ background: #f6f8fa; padding: 0.15em 0.3em; border-radius: 3px; }}
  article pre code {{ background: transparent; padding: 0; }}
  article a {{ color: #0366d6; }}
  article blockquote {{ border-left: 4px solid #dfe2e5; margin: 0; padding: 0 1em; }}
  article table {{ border-collapse: collapse; width: 100%; }}
  article table th, article table td {{ border: 1px solid #dfe2e5; padding: 0.4em 0.8em; }}
  article pre.mermaid {{ background: #fff; overflow-x: auto; -webkit-overflow-scrolling: touch; padding: 0.5em; border: 1px solid #dfe2e5; border-radius: 4px; }}
  @media (max-width: 600px) {{
    body {{ margin: 1em 0; padding: 0 0.5em; }}
    article pre {{ white-space: pre; }}
    article pre.mermaid {{ white-space: normal; }}
  }}
</style>
</head>
<body>
<article id="rendered"><pre>{escaped_markdown}</pre></article>
<script src="{marked_url}" integrity="{marked_integrity}" crossorigin="anonymous" nonce="{nonce}"></script>
<script src="{dompurify_url}" integrity="{dompurify_integrity}" crossorigin="anonymous" nonce="{nonce}"></script>
<script src="{mermaid_url}" integrity="{mermaid_integrity}" crossorigin="anonymous" nonce="{nonce}"></script>
<script nonce="{nonce}">
(function() {{
  var article = document.getElementById('rendered');
  if (!article) {{ return; }}
  var raw = article.textContent || '';
  try {{
    if (typeof marked === 'undefined') {{ throw new Error('marked not loaded'); }}
    if (typeof marked.parse !== 'function') {{ throw new Error('marked.parse is not a function'); }}
    if (typeof DOMPurify === 'undefined') {{ throw new Error('DOMPurify not loaded'); }}
    if (typeof DOMPurify.sanitize !== 'function') {{ throw new Error('DOMPurify.sanitize is not a function'); }}
    var html = marked.parse(raw);
    var safe = DOMPurify.sanitize(html, {{ USE_PROFILES: {{ html: true }} }});
    article.innerHTML = safe;
    // Rewrite every ``pre code.language-mermaid`` block to a
    // ``pre.mermaid`` element that mermaid's ``run`` can
    // discover. Mermaid's preferred shape is
    // ``<pre class="mermaid">source</pre>``; marked emits
    // ``<pre><code class="language-mermaid">source</code></pre>``.
    // The DOM walk below copies the text content (so the source
    // is preserved byte-for-byte) and replaces the matched
    // subtree with a fresh element.
    var mermaidNodes = [];
    var codeBlocks = article.querySelectorAll('pre code.language-mermaid');
    for (var i = 0; i < codeBlocks.length; i++) {{
      var cb = codeBlocks[i];
      var src = cb.textContent;
      var newPre = document.createElement('pre');
      newPre.className = 'mermaid';
      newPre.textContent = src;
      var parent = cb.parentNode;
      if (parent && parent.parentNode) {{
        parent.parentNode.replaceChild(newPre, parent);
        mermaidNodes.push(newPre);
      }}
    }}
    if (mermaidNodes.length > 0) {{
      if (typeof mermaid === 'undefined') {{ throw new Error('mermaid not loaded'); }}
      if (typeof mermaid.initialize !== 'function') {{ throw new Error('mermaid.initialize is not a function'); }}
      if (typeof mermaid.run !== 'function') {{ throw new Error('mermaid.run is not a function'); }}
      mermaid.initialize({{
        startOnLoad: false,
        securityLevel: 'strict',
        theme: 'default',
      }});
      // ``mermaid.run`` returns a Promise (v10+); we do not
      // await it here so the rest of the page (other
      // markdown elements) renders immediately. A failed
      // diagram surfaces an inline error SVG via mermaid's
      // own rendering path — no extra catch needed.
      mermaid.run({{ nodes: mermaidNodes }});
    }}
  }} catch (e) {{
    // Bootstrap failed (JS off, CDN unreachable, marked/DOMPurify/
    // mermaid missing, or a guard tripped). Restore the raw
    // markdown in the article so the user sees the source
    // rather than a blank page — graceful degradation contract.
    article.innerHTML = '';
    var pre = document.createElement('pre');
    pre.textContent = raw;
    article.appendChild(pre);
  }}
}})();
</script>
</body>
</html>
"""
