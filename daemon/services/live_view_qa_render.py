"""Daemon-generated HTML for the interactive live-view (Q&A) page.

The agent supplies STRUCTURED QUESTIONS; this module renders them into
the interactive page: a radio group for ``single``, a checkbox group for
``multi``, a full-width ``<textarea>`` for ``text``.  Raw HTML
passthrough is NOT used — every typed field (question text, option text,
question id, title) is escaped with :func:`html.escape`.

The page is a STATIC template: no LLM call, no agent-supplied markup,
and no runtime file read (the template lives inside this module, so a
frozen binary needs no ``.html`` data file).

The CSP nonce is a PLACEHOLDER — ``__CSP_NONCE__`` — and it appears in
EXACTLY two places: the ``<style>`` element and the ``<script>``
element.  The serving path (the live-views router) substitutes EVERY
literal occurrence in the SERVED COPY with a fresh per-request nonce;
the file on disk keeps the placeholder.  No other element carries a
``nonce`` attribute.

The UX contract the page implements:

* ``text`` questions get a full-width ``<textarea>``
  (``width:100%`` + ``box-sizing:border-box`` + ``resize:vertical``)
  inside a responsive, max-width container; the viewport meta stays.
* ``single`` / ``multi`` questions get a radio / checkbox group; the
  recommended option is marked both visibly (the literal
  ``(recommended)`` text inside the label, so it is part of the
  control's accessible name) and programmatically
  (``data-recommended="true"`` on the input).  It is a MARKING, not a
  selection — the option is not pre-checked.
* ``single`` / ``multi`` questions ALSO get a collapsed-by-default
  ``Other / custom answer`` control (a toggle plus a hidden textarea);
  custom mode and a selection are mutually exclusive in BOTH
  directions, and a custom answer is saved as
  ``{"mode": "custom", "text": ...}`` (contract B).  A ``text``
  question emits NO custom control — its textarea IS the answer.
* a TEXT answer is saved on ``input`` with a SHORT debounce (~400 ms:
  one request per burst of typing) and flushed IMMEDIATELY on
  ``change`` (blur).  This is what keeps the visitor's LAST
  interaction honest: a typed answer is already SAVED (and the
  notify button already re-evaluated) by the time they reach for the
  button, so the click is not swallowed by a disabled button whose
  save had not started yet.
* the per-question save state is HONEST and TIMESTAMPED:
  ``Not saved`` -> ``Saving...`` (in flight) -> ``Saved HH:MM:SS``
  (server confirmed) or ``Save failed HH:MM:SS -- <reason>`` (the
  server's ``reason`` / ``error`` / HTTP status).  The
  ``data-save-state`` attribute carries ``unsaved`` | ``saving`` |
  ``saved`` | ``error`` (plus ``missing`` for the notify-409 path).
  A failed save keeps the value editable and re-arms on the next
  change.
* questions with a ``detail`` carry the collapsed detail control
  (server-flattened bounded excerpt + a ``More detail`` button that
  opens an in-page overlay).  The control is gated on RAW-detail
  presence — an absent detail emits ZERO bytes (security-design §2.4).
* the page has exactly ONE primary action: ``#notify-btn`` labelled
  ``Notify the creator``, calling ``POST /notify`` (commit + signal +
  dedup in one request).  The old ``Commit answers`` button is REMOVED.
* the notify button is disabled by the §8.7 hash rule ONLY —
  ``disabled = (answer_set_hash === last_notified_hash) &&
  !unsavedEdits`` — with the reason visible on ``#notify-reason``
  (``no changes since last notify`` / ``unsaved changes`` /
  ``required questions unanswered``).  The FE NEVER computes a hash:
  both hashes arrive from the server (top-level ``/state`` fields and
  the refreshed ``answer_set_hash`` on every ``/answer`` response).

SIZE RATIONALE
--------------
This module is large because it holds the WHOLE rendered page in one
place: the interactive page template, the detail-document template and
the excerpt flattener, plus the CSP the served copies carry. The
templates are DELIBERATELY not extracted into separate files (a frozen
binary must serve them with no data file), and the flattener's helpers
are private by design — they are the sanitizer's innards, not a
public surface.
"""

from __future__ import annotations

import html as _html
import json
import re
from typing import Any

# Variant T detail document (plan §6 P4 task 4; decisions D1/D2/D3):
# IMPORT-ONLY reuse of the shared live-views values — ``live_views.py``
# is NOT edited.  No import cycle (live_views.py's daemon imports are
# TYPE_CHECKING-only; the render module is imported lazily by the QA
# tool, which already imports live_views).
from daemon.services.live_views import (
    DOMPURIFY_CDN_INTEGRITY as _DETAIL_DOMPURIFY_INTEGRITY,
    DOMPURIFY_CDN_URL as _DETAIL_DOMPURIFY_URL,
    MARKED_CDN_INTEGRITY as _DETAIL_MARKED_INTEGRITY,
    MARKED_CDN_URL as _DETAIL_MARKED_URL,
    _MARKDOWN_MERMAID_CSP_TEMPLATE as _DETAIL_SHARED_CSP_TEMPLATE,
    _MERMAID_ASSET_SRI_SHA256 as _DETAIL_MERMAID_INTEGRITY,
    mermaid_asset_url as _detail_mermaid_asset_url,
    new_csp_nonce as _detail_new_csp_nonce,
)

# ─────────────────────────────────────────────────────────────────
# Collapsed detail excerpt (security-design.md §2.3)
# ─────────────────────────────────────────────────────────────────
#
# The collapsed excerpt is SERVER-SIDE PLAIN TEXT: it is flattened to
# a bounded single-line summary and ``html.escape``d by the caller —
# it is NEVER rendered as HTML, so it adds no CSP surface and no
# sanitizer dependency (decision D2).  The step ORDER below is
# load-bearing: the fence-neutralization step MUST precede the line
# bound (the line-bound join removes newlines and would otherwise
# leak raw mermaid source into the excerpt).

#: Hard character bound for the flattened excerpt (the slice bound
#: before the ellipsis marker is appended).
_DETAIL_EXCERPT_MAX_CHARS = 200

#: Hard line bound: at most this many NON-EMPTY lines survive the
#: flatten (joined with single spaces).
_DETAIL_EXCERPT_MAX_LINES = 3

#: `` ```lang\n…``` `` fenced block → placeholder.  DOTALL so a fence
#: body may span lines; the language tag is group 1.  MUST run before
#: any newline-destroying step (§2.3 step 2).
_DETAIL_FENCE_RE = re.compile(r"```(\w*)[ \t]*\r?\n(.*?)```", re.S)

#: ``<iframe …>…</iframe>`` → placeholder (§2.3 step 3, paired form).
_DETAIL_IFRAME_PAIR_RE = re.compile(r"<iframe\b[^>]*>.*?</iframe\s*>", re.S | re.I)

#: A lone ``<iframe …>`` open tag (unpaired) → the same placeholder;
#: whatever followed it is stripped by the tag step, not leaked.
_DETAIL_IFRAME_LONE_RE = re.compile(r"<iframe\b[^>]*>", re.I)

#: ``<img …>`` → its ``alt``/``title``, else a placeholder (§2.3).
_DETAIL_IMG_RE = re.compile(r"<img\b[^>]*>", re.I)

#: ``<script…>…</script>`` / ``<style…>…</style>`` die FIRST (§2.3
#: step 4) so their bodies never reach the tag-strip step as text.
_DETAIL_SCRIPT_RE = re.compile(r"<script\b[^>]*>.*?</script\s*>", re.S | re.I)
_DETAIL_STYLE_RE = re.compile(r"<style\b[^>]*>.*?</style\s*>", re.S | re.I)

#: Every remaining tag is dropped (§2.3 step 4).
_DETAIL_TAG_RE = re.compile(r"<[^>]+>")

#: Dangerous scheme substrings are removed outright (§2.3 step 5).
_DETAIL_DANGEROUS_SCHEME_RE = re.compile(r"javascript:|data:text/html", re.I)

#: Markdown inline images ``![alt](url)`` → alt (or ``image``) —
#: BEFORE the link rule, which would otherwise eat the ``![`` bang.
_DETAIL_MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
#: Markdown links ``[text](url)`` → text (§2.3 step 6).
_DETAIL_MD_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
#: Line-start heading / blockquote / list markers (§2.3 step 6).
_DETAIL_MD_HEADING_RE = re.compile(r"(?m)^[ \t]*#{1,6}[ \t]+")
_DETAIL_MD_QUOTE_RE = re.compile(r"(?m)^[ \t]*>[ \t]?")
_DETAIL_MD_LIST_RE = re.compile(r"(?m)^[ \t]*(?:[-*+]|\d+[.)])[ \t]+")
#: Paired emphasis delimiters keep their content, lose their markers.
_DETAIL_MD_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*|__([^_]+)__")
_DETAIL_MD_ITALIC_RE = re.compile(r"\*([^*]+)\*|(?<![\w])_([^_]+)_(?![\w])")

#: The fence placeholders (§2.3 step 2 — verbatim strings).
_MERMAID_EXCERPT_PLACEHOLDER = "diagram — expand to view"
_CODE_EXCERPT_PLACEHOLDER = "code block — expand to view"
_IFRAME_EXCERPT_PLACEHOLDER = "embedded content — expand to view"
_IMAGE_EXCERPT_PLACEHOLDER = "image — expand to view"


def _img_attr(tag: str, name: str) -> str | None:
    """Extract a quoted attribute value from an ``<img …>`` tag string."""
    m = re.search(
        r"\b" + name + r"\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", tag, re.I
    )
    if not m:
        return None
    return m.group(1) if m.group(1) is not None else m.group(2)


def _flatten_detail_excerpt(detail: Any) -> str | None:
    """Flatten a stored question ``detail`` into the collapsed excerpt.

    Implements the EXACT algorithm order of security-design.md §2.3
    (the order is load-bearing — see the module comment above):

      1. ``None`` / blank → ``None`` (the caller emits ZERO bytes);
      2. fence neutralization FIRST (mermaid → ``diagram`` placeholder,
         any other fence → ``code block`` placeholder) — before any
         newline-destroying step;
      3. iframe / image placeholders;
      4. strip ``<script>`` / ``<style>`` bodies, then all tags;
      5. remove ``javascript:`` / ``data:text/html`` substrings;
      6. flatten markdown (links → text, images → alt, headings /
         lists / emphasis / backticks / blockquote markers stripped);
      7. line bound: first ``_DETAIL_EXCERPT_MAX_LINES`` non-empty
         lines, joined with single spaces;
      8. whitespace collapse;
      9. char bound: ``s[:_DETAIL_EXCERPT_MAX_CHARS].rstrip() + "…"``;
     10. empty-after-flattening → ``None``.

    The RETURN VALUE is still unescaped text: the CALLER
    ``html.escape``s it before it enters the page (§2.3 step 10).
    """
    if detail is None:
        return None
    text = str(detail)
    if text.strip() == "":
        return None

    # (2) fence neutralization FIRST (§2.3 note: the fence body must
    # never survive to the line-bound join, or raw mermaid/graph
    # source would leak into the excerpt).
    def _fence_sub(m: "re.Match[str]") -> str:
        lang = (m.group(1) or "").strip().lower()
        if lang == "mermaid":
            return _MERMAID_EXCERPT_PLACEHOLDER
        return _CODE_EXCERPT_PLACEHOLDER

    text = _DETAIL_FENCE_RE.sub(_fence_sub, text)

    # (3) iframe / image placeholders.
    text = _DETAIL_IFRAME_PAIR_RE.sub(_IFRAME_EXCERPT_PLACEHOLDER, text)
    text = _DETAIL_IFRAME_LONE_RE.sub(_IFRAME_EXCERPT_PLACEHOLDER, text)

    def _img_sub(m: "re.Match[str]") -> str:
        alt = _img_attr(m.group(0), "alt") or _img_attr(m.group(0), "title")
        return alt if alt else _IMAGE_EXCERPT_PLACEHOLDER

    text = _DETAIL_IMG_RE.sub(_img_sub, text)

    # (4) script/style bodies die first, then every remaining tag.
    text = _DETAIL_SCRIPT_RE.sub(" ", text)
    text = _DETAIL_STYLE_RE.sub(" ", text)
    text = _DETAIL_TAG_RE.sub(" ", text)

    # (5) dangerous scheme substrings.
    text = _DETAIL_DANGEROUS_SCHEME_RE.sub("", text)

    # (6) flatten markdown inline.
    text = _DETAIL_MD_IMAGE_RE.sub(lambda m: m.group(1) or "image", text)
    text = _DETAIL_MD_LINK_RE.sub(r"\1", text)
    text = _DETAIL_MD_HEADING_RE.sub("", text)
    text = _DETAIL_MD_QUOTE_RE.sub("", text)
    text = _DETAIL_MD_LIST_RE.sub("", text)
    text = _DETAIL_MD_BOLD_RE.sub(lambda m: m.group(1) or m.group(2) or "", text)
    text = _DETAIL_MD_ITALIC_RE.sub(lambda m: m.group(1) or m.group(2) or "", text)
    text = text.replace("`", "")

    # (7) line bound — FIRST non-empty lines only, joined with spaces.
    lines = [ln for ln in text.split("\n") if ln.strip()]
    text = " ".join(lines[:_DETAIL_EXCERPT_MAX_LINES])

    # (8) whitespace collapse.
    text = re.sub(r"\s+", " ", text).strip()

    # (9) char bound (+ the ellipsis marker).
    if len(text) > _DETAIL_EXCERPT_MAX_CHARS:
        text = text[:_DETAIL_EXCERPT_MAX_CHARS].rstrip() + "…"

    # (10) an excerpt that flattened to nothing is NO excerpt.
    if not text:
        return None
    return text

#: The marker the shell carries (string form; single-sourced HERE as
#: the renderer's contract and imported by the router's tests).
SHELL_MARKER = '<meta name="ensemble-view" content="spa-shell">'

# ─────────────────────────────────────────────────────────────────
# The BYTE-LEVEL SHELL discriminator (qna-angular-spa, D6 = 0) —
# single-sourced HERE (F1, round-2 review of 2eff01759).
#
# The serve-side discriminator (`daemon/routers/live_views.py`) and the
# publish-side classifier twin (`daemon/tools/live_view_qa.py`
# `_classify_view_for_rotate`, the S2 successor of the deleted
# renderer-classifier) BOTH import from this module: the HTTP
# layer may depend on services and a tool may depend on services, but a
# TOOL must never import from the HTTP layer (the layering rule the
# tool's own `_notify_job_message` comment states). The marker bytes are
# the byte form of :data:`SHELL_MARKER` above — one source, two views.
# ─────────────────────────────────────────────────────────────────

#: Exact byte string the SPA shell renderer emits (and the template
#: never does). Keep in lockstep with the qa-app postbuild gate.
_SHELL_MARKER = SHELL_MARKER.encode("utf-8")

#: The sniff window. A marker beyond it is a MISS (template branch).
_SHELL_MARKER_SNIFF_BYTES = 64 * 1024


def _is_shell_page(file_bytes: bytes) -> bool:
    """Return True iff the page bytes carry the shell marker.

    Bounded to the FIRST :data:`_SHELL_MARKER_SNIFF_BYTES`; any failure
    (non-bytes input, slicing error) is a MISS — the template branch is
    today's posture and therefore the safe direction.
    """
    try:
        window = bytes(file_bytes)[:_SHELL_MARKER_SNIFF_BYTES]
    except Exception:  # noqa: BLE001 — sniff error ⇒ template branch
        return False
    return _SHELL_MARKER in window

#: The shell's publish-time placeholders, substituted in ONE pass.
_SHELL_PLACEHOLDERS = re.compile(r"__VIEW_ID__|__TOKEN__")

#: The per-request nonce placeholder (serve-side substitution).
_SHELL_NONCE_PLACEHOLDER = "__CSP_NONCE__"


# ── S2 identity regexes ──────────────────────────────────────────
_TEMPLATE_IDENTITY_RE = re.compile(
    rb'const VIEW_ID = "([0-9a-f]{32})";\n  const TOKEN = "([A-Za-z0-9_-]{43})";'
)

# Order-insensitive, re.S: matches the ens-qa-bootstrap script block
# regardless of attribute order, with EXACT id value equality (SEC-N2).
# The lookbehind refuses attribute-boundary false positives: in
# ``data-id="ens-qa-bootstrap"`` the ``id=`` is preceded by ``-``, so
# ``(?<![A-Za-z0-9_-])id=`` never matches there. The exact VALUE
# equality (no prefix tolerance) refuses ``id="ens-qa-bootstrap-extra"``
# — a different element.
_SHELL_BOOTSTRAP_RE = re.compile(
    rb"""<script\b[^>]*?(?<![A-Za-z0-9_-])id=["']ens-qa-bootstrap["'][^>]*>(.*?)</script>""",
    re.DOTALL | re.IGNORECASE,
)

_SERVE_PLACEHOLDER_RE = re.compile(
    rb"(?<![A-Za-z0-9_])(?:__CSP_NONCE__|__VIEWS_ORIGIN__)(?![A-Za-z0-9_])"
)

class _ShellSubstitutionIncomplete(Exception):
    pass


def _finalize_shell_bytes(shell, nonce, views_origin, *, strict=True):
    if isinstance(shell, str):
        shell = shell.encode("utf-8")
    # ── Pre-substitution gate ───────────────────────────────────────
    # (c) Prefix-family scan runs on EVERY path (F1′ and F1 fallback):
    #     no ``__CSP_NONCE`` / ``__VIEWS_ORIGIN`` substring may survive
    #     outside the exact tokens. This is what actually prevents a
    #     half-substituted page from being served.
    _stripped = _SERVE_PLACEHOLDER_RE.sub(b"", shell)
    if b"__CSP_NONCE" in _stripped or b"__VIEWS_ORIGIN" in _stripped:
        raise _ShellSubstitutionIncomplete()
    # (a)(b) Fixed counts are a SHAPE assertion and are only structurally
    #     guaranteed on the F1′ re-render (the CURRENT shipped template,
    #     4 nonces / 1 origin). A pre-S2 stored page (3 nonces / 0 origins)
    #     is old, not malformed, and is legal on the stored-bytes fallback.
    if strict:
        _nonce_exact = re.compile(rb"(?<![A-Za-z0-9_])__CSP_NONCE__(?![A-Za-z0-9_])")
        _origin_exact = re.compile(rb"(?<![A-Za-z0-9_])__VIEWS_ORIGIN__(?![A-Za-z0-9_])")
        if len(_nonce_exact.findall(shell)) != 4:
            raise _ShellSubstitutionIncomplete()
        if len(_origin_exact.findall(shell)) != 1:
            raise _ShellSubstitutionIncomplete()
    values = {
        b"__CSP_NONCE__": nonce.encode("utf-8"),
        b"__VIEWS_ORIGIN__": _bake_json_literal(views_origin or "").encode("utf-8"),
    }
    served = _SERVE_PLACEHOLDER_RE.sub(lambda m: values[m.group(0)], shell)
    if b"__CSP_NONCE" in served or b"__VIEWS_ORIGIN" in served:
        raise _ShellSubstitutionIncomplete()
    return served


def _bake_json_literal(value: Any) -> str:
    """``json.dumps`` + the ``<`` hard-escape (S7, round-2 review).

    ``json.dumps`` leaves ``<`` and ``</script>`` intact inside a JSON
    string literal, so a value carrying them would close the inline
    bootstrap's ``<script>`` element in the BAKED page bytes. The
    values are daemon-generated (hex view id, hex token) and the bake
    raises on placeholders surviving substitution — this escape is the
    belt to that brace: ``\\u003c`` is a VALID JSON escape that the JS
    string literal decodes to ``<`` at runtime, while the PAGE BYTES
    carry no raw ``<`` from the value. Only ``<`` is escaped (the
    ``</script>`` breakout needs it; a lone ``>`` closes nothing).
    """
    return json.dumps(str(value)).replace("<", "\\u003c")


def render_qa_shell_page(
    shell_template: str, *, view_id: str, write_token: str
) -> str:
    """Bake ``view_id`` / ``write_token`` into the built SPA shell.

    Returns the published shell bytes as text. Raises ``ValueError``
    when the template does not satisfy the publish-side renderer
    contract (marker missing or not before the first script; bootstrap
    block missing; nonce placeholder missing) — a shell that the serve
    path would misclassify must never be published.
    """
    if not isinstance(shell_template, str) or not shell_template:
        raise ValueError("shell template must be a non-empty string")
    marker_index = shell_template.find(SHELL_MARKER)
    if marker_index == -1:
        raise ValueError(
            f"shell template is missing the marker {SHELL_MARKER!r}"
        )
    first_script = re.search(r"<script\b", shell_template, re.I)
    if first_script is None or marker_index > first_script.start():
        raise ValueError(
            "shell marker must precede the first <script> element "
            "(publish-side renderer contract)"
        )
    if _SHELL_NONCE_PLACEHOLDER not in shell_template:
        raise ValueError(
            f"shell template carries no {_SHELL_NONCE_PLACEHOLDER} placeholder"
        )
    if "__VIEW_ID__" not in shell_template or "__TOKEN__" not in shell_template:
        raise ValueError(
            "shell template is missing the __VIEW_ID__ / __TOKEN__ "
            "bootstrap placeholders"
        )

    # ── L4: built-payload-scoped, TOLERANT conformance (D2.4) ──────
    # (1) Built-payload test: the entry-script position must be present.
    if (
        "/views/public/qa-app/entry.js" not in shell_template
        or 'nonce="__CSP_NONCE__"' not in shell_template
    ):
        raise ValueError(
            "shell_payload_not_built: qa-app payload is not a built "
            "artifact — run `npm run build:qa-app`"
        )
    # (2) Pre-S2 payload test: the boot guard's origin token must exist.
    if "__VIEWS_ORIGIN__" not in shell_template:
        raise ValueError(
            "shell_payload_pre_s2: qa-app payload predates the S2 boot "
            "guard — rebuild qa-app"
        )
    # (3) Tolerant conformance — NO fixed total. The counting universe is
    # EXECUTABLE <script> elements only: a <script> whose type attribute
    # is absent or JS-executable (module / text/javascript /
    # application/javascript). type="application/json" (the bootstrap
    # data block), importmap, ld+json and any other non-JS type are
    # EXCLUDED; a nonce attribute on a NON-script element (the root's
    # ngCspNonce) is not a script attribute and is excluded from BOTH
    # sides. Every executable script must carry EXACTLY ONE nonce
    # placeholder attribute.
    if shell_template.count("__VIEW_ID__") != 1 or shell_template.count("__TOKEN__") != 1:
        raise ValueError("shell_payload_malformed")
    _executable = re.compile(
        r"<script\b([^>]*)>", re.IGNORECASE
    )
    _type_attr = re.compile(r"""\btype\s*=\s*["']([^"']*)["']""", re.IGNORECASE)
    _nonce_attr = re.compile(r"""\bnonce\s*=\s*["']__CSP_NONCE__["']""", re.IGNORECASE)
    executable_scripts = 0
    for _m in _executable.finditer(shell_template):
        _attrs = _m.group(1)
        _t = _type_attr.search(_attrs)
        if _t is not None:
            _kind = _t.group(1).strip().lower()
            if _kind not in (
                "module",
                "text/javascript",
                "application/javascript",
                "text/ecmascript",
                "application/ecmascript",
                "text/jscript",
            ):
                continue
        executable_scripts += 1
        if len(_nonce_attr.findall(_attrs)) != 1:
            raise ValueError("shell_payload_malformed")
    if executable_scripts == 0:
        raise ValueError("shell_payload_malformed")
    values = {
        "__VIEW_ID__": _bake_json_literal(view_id),
        "__TOKEN__": _bake_json_literal(write_token),
    }
    shell = _SHELL_PLACEHOLDERS.sub(lambda m: values[m.group(0)], shell_template)
    # One pass: a substituted value cannot be re-scanned.
    if _SHELL_PLACEHOLDERS.search(shell):
        raise ValueError("shell placeholders survived substitution")
    return shell


_QA_DETAIL_CSP_TEMPLATE = _DETAIL_SHARED_CSP_TEMPLATE + "; frame-src 'self'"

# Embed variant: the same directive set with ``frame-ancestors 'none'``
# replaced by ``frame-ancestors 'self'`` so the detail document can be
# framed by its same-origin parent.  Built by an explicit replace; the
# assert guards against a silent no-op leaving 'none' in place.
_QA_DETAIL_EMBED_CSP_TEMPLATE = _QA_DETAIL_CSP_TEMPLATE.replace(
    "frame-ancestors 'none'", "frame-ancestors 'self'"
)
assert _QA_DETAIL_EMBED_CSP_TEMPLATE != _QA_DETAIL_CSP_TEMPLATE, (
    "embed CSP replace was a no-op"
)
assert "frame-ancestors 'self'" in _QA_DETAIL_EMBED_CSP_TEMPLATE
assert "frame-ancestors 'none'" not in _QA_DETAIL_EMBED_CSP_TEMPLATE

# The document body.  The raw markdown rides in the SAME escaped
# ``<article><pre>`` shape the shared wrappers use (readable no-JS
# fallback; the bootstrap rewrites the article from
# ``article.textContent``).  The rich container is
# ``max-height: 90vh; overflow-y: auto`` with a Close control and an
# Escape handler (overlay/scroll rule, plan §6 P4).
_QA_DETAIL_DOCUMENT_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  html, body {{ height: 100%; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; margin: 0; padding: 0; line-height: 1.5; color: #222; }}
  .topbar {{ display: flex; align-items: center; gap: 0.75em; padding: 0.6em 1em; background: #f6f8fa; border-bottom: 1px solid #dfe2e5; font-size: 0.95em; }}
  .topbar .title {{ font-weight: 600; min-width: 0; flex: 1 1 auto; }}
  .topbar button {{ font: inherit; padding: 0.4em 0.7em; }}
  .detail-body {{ max-height: 90vh; overflow-y: auto; padding: 1em; box-sizing: border-box; }}
{embed_css}
  article {{ line-height: 1.6; overflow-x: auto; }}
  article h1, article h2, article h3 {{ line-height: 1.25; margin-top: 1.5em; }}
  article code {{ background: #f6f8fa; padding: 0.15em 0.3em; border-radius: 3px; }}
  article pre {{ white-space: pre-wrap; word-wrap: break-word; background: #f6f8fa; padding: 1em; border-radius: 4px; overflow-x: auto; }}
  article pre code {{ background: transparent; padding: 0; }}
  article pre.mermaid {{ background: #fff; overflow-x: auto; padding: 0.5em; border: 1px solid #dfe2e5; border-radius: 4px; }}
  article a {{ color: #0366d6; }}
  article blockquote {{ border-left: 4px solid #dfe2e5; margin: 0; padding: 0 1em; }}
  article img {{ max-width: 100%; }}
  article iframe {{ max-width: 100%; border: 1px solid #dfe2e5; border-radius: 4px; }}
  article table {{ border-collapse: collapse; width: 100%; }}
  article table th, article table td {{ border: 1px solid #dfe2e5; padding: 0.4em 0.8em; }}
</style>
</head>
<body{body_class_attr}>
{topbar_block}<div class="detail-body" id="detail-body">
<h1 class="detail-question">{question_text}</h1>
<article id="rendered"><pre>{escaped_markdown}</pre></article>
</div>
<script src="{marked_url}" integrity="{marked_integrity}" crossorigin="anonymous" nonce="{nonce}"></script>
<script src="{dompurify_url}" integrity="{dompurify_integrity}" crossorigin="anonymous" nonce="{nonce}"></script>
<script src="{mermaid_url}" integrity="{mermaid_integrity}" crossorigin="anonymous" nonce="{nonce}"></script>
<script nonce="{nonce}">
(function() {{
  {close_and_esc_block}

  var article = document.getElementById('rendered');
  if (!article) {{ return; }}
  var raw = article.textContent || '';

  // ── Sanitizer profile (security-design §2.1; decisions D2/D4) ───
  // ADD_TAGS: ['iframe'] so DOMPurify's html profile does not strip
  // allow-listed iframes; the hooks below decide WHICH iframes and
  // images survive.
  function dangerousEmbedSrc(src) {{
    return /^\\s*(?:javascript|vbscript|data)\\s*:/i.test(src);
  }}
  // The ONLY framable src: the owned same-origin embed route
  // (/views/public/interactive/<view_id>/embed/<ordinal>/<index>).
  // Everything else is a LINK CARD; a dangerous scheme is dropped
  // with no element at all (§4.2 / A1.3).
  function embedRouteSrc(src) {{
    return /^\\/views\\/public\\/interactive\\/[0-9a-fA-F]{{32}}\\/embed\\/\\d+\\/\\d+$/.test(src);
  }}
  if (typeof DOMPurify !== 'undefined' && typeof DOMPurify.addHook === 'function') {{
    DOMPurify.addHook('uponSanitizeElement', function (node, data) {{
      if (!node || !data || data.tagName !== 'iframe') {{ return; }}
      var src = node.getAttribute ? (node.getAttribute('src') || '') : '';
      if (dangerousEmbedSrc(src)) {{
        // Dangerous scheme → NO element at all.
        if (node.parentNode) {{ node.parentNode.removeChild(node); }}
        return;
      }}
      if (!embedRouteSrc(src)) {{
        // Not the owned embed route → link card (never a live frame).
        var link = document.createElement('a');
        link.setAttribute('class', 'qa-embed-link');
        if (src) {{ link.setAttribute('href', src); }}
        link.setAttribute('target', '_blank');
        link.setAttribute('rel', 'noopener noreferrer nofollow');
        link.textContent = 'Embedded content — open in a new tab';
        if (node.parentNode) {{ node.parentNode.replaceChild(link, node); }}
        return;
      }}
      // Allow-listed embed route: structural isolation attributes are
      // FORCED (sandbox without allow-same-origin ⇒ opaque origin).
      node.setAttribute('sandbox', 'allow-scripts');
      node.setAttribute('referrerpolicy', 'no-referrer');
      node.setAttribute('loading', 'lazy');
      if (!node.getAttribute('title')) {{ node.setAttribute('title', 'Embedded content'); }}
    }});
    DOMPurify.addHook('beforeSanitizeAttributes', function (node) {{
      if (!node) {{ return; }}
      // FORBID_ATTR ['on*'] — COMPLETE, not just three names: drop
      // EVERY inline handler (DOMPurify's profile already does this;
      // the explicit pass is defense in depth and makes the contract
      // visible in the template). The CSP is the backstop (see the
      // script-src comment above).
      if (node.attributes) {{
        for (var i = node.attributes.length - 1; i >= 0; i--) {{
          var an = node.attributes[i].name;
          if (/^on/i.test(an) && node.removeAttribute) {{
            node.removeAttribute(an);
          }}
        }}
      }}
      if (!node.nodeName || node.nodeName !== 'IMG') {{ return; }}
      var src = node.getAttribute ? (node.getAttribute('src') || '') : '';
      // Images: data: URIs only, RASTER ONLY (png/jpeg/gif/webp).
      // SVG and every remote URL are refused (§4.5; the detail CSP's
      // img-src 'self' data: is the backstop).
      if (!/^data:image\\/(?:png|jpeg|gif|webp);base64,/i.test(src)) {{
        if (node.parentNode) {{ node.parentNode.removeChild(node); }}
      }}
    }});
    // Q1.1: every rendered <a target="_blank"> carries
    // rel="noopener noreferrer" (the interactive page's own
    // "More detail" link keeps its pinned rel="noopener").
    DOMPurify.addHook('afterSanitizeAttributes', function (node) {{
      if (!node || !node.nodeName || node.nodeName !== 'A') {{ return; }}
      if (node.getAttribute && node.getAttribute('target') === '_blank' &&
          node.getAttribute('rel') === null) {{
        node.setAttribute('rel', 'noopener noreferrer');
      }}
    }});
  }}

  try {{
    if (typeof marked === 'undefined') {{ throw new Error('marked not loaded'); }}
    if (typeof marked.parse !== 'function') {{ throw new Error('marked.parse is not a function'); }}
    if (typeof DOMPurify === 'undefined') {{ throw new Error('DOMPurify not loaded'); }}
    if (typeof DOMPurify.sanitize !== 'function') {{ throw new Error('DOMPurify.sanitize is not a function'); }}
    var html = marked.parse(raw);
    var safe = DOMPurify.sanitize(html, {{
      USE_PROFILES: {{ html: true }},
      ADD_TAGS: ['iframe'],
      ADD_ATTR: ['src', 'title', 'width', 'height', 'loading',
                 'referrerpolicy', 'sandbox', 'target', 'rel'],
      FORBID_TAGS: ['script', 'style', 'object', 'embed', 'form',
                    'input', 'button'],
      FORBID_ATTR: ['onerror', 'onload', 'onclick']
    }});
    article.innerHTML = safe;
    // Rewrite every ``pre code.language-mermaid`` block to a
    // ``pre.mermaid`` element (mermaid's preferred shape), then run
    // the vendored bundle with securityLevel 'strict' (D3).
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
      mermaid.run({{ nodes: mermaidNodes }});
    }}
  }} catch (e) {{
    // Bootstrap failed (JS off, CDN unreachable, a guard tripped).
    // Restore the raw markdown so the visitor sees the SOURCE rather
    // than a blank page — the graceful-degradation contract.
    article.innerHTML = '';
    var pre = document.createElement('pre');
    pre.textContent = raw;
    article.appendChild(pre);
  }}
{height_reporting_block}
}})();
</script>
</body>
</html>
"""


def render_qa_detail_document(
    *,
    ordinal: int,
    question_text: str,
    detail_markdown: str,
    nonce: str | None = None,
    embed: str | None = None,
) -> tuple[str, dict[str, str]]:
    """Return ``(html_body, headers)`` for ONE question's detail document.

    Variant T (decision D1): a top-level, anonymous, data-bearing
    document at ``/views/public/interactive/{view_id}/detail/{ordinal}``.
    The caller (the owned interactive router) wraps the pair in a
    FastAPI ``Response`` — this module stays free of FastAPI imports.

    Args:
        ordinal: the question's 1-based ordinal (label only — the URL
            already carries it).
        question_text: the published question text (the document's
            heading; escaped here).
        detail_markdown: the STORED detail (raw markdown; escaped
            into the article fallback exactly like the shared
            wrappers).
        nonce: optional per-request CSP nonce; defaults to a fresh
            one (``new_csp_nonce`` from the shared module).
        embed: ``"overlay"`` / ``"inline"`` for embed mode, or
            ``None`` for the default top-level document.  Unknown
            values normalize to ``None``.

    Anonymity (§4.6/A2): the parameters are published content ONLY —
    the view id, the write token, and any answer/state/creator data
    are structurally absent (see the module comment above).  The
    headers carry the §4.4 detail CSP (shared directive set +
    ``frame-src 'self'``) and the §4.7 header set (nosniff, no-store,
    no-referrer).
    """
    embed = embed if embed in ("overlay", "inline") else None
    nonce = nonce or _detail_new_csp_nonce()
    title = f"Question detail ({ordinal})"
    esc_title = _html.escape(title)
    esc_question_text = _html.escape(str(question_text or ""))

    if embed is None:
        topbar_block = (
            '<div class="topbar">\n'
            f'  <span class="title">{esc_title}</span>\n'
            '  <button type="button" id="detail-close">Close</button>\n'
            '</div>\n'
        )
        body_class_attr = ""
        embed_css = ""
        close_and_esc_block = (
            "  // ── Esc + Close (Variant T full-screen mechanics) ───────────────\n"
            "  // window.close() works for windows opened by the parent;\n"
            "  function closeDetail() {\n"
            "    try { window.close(); } catch (e) {}\n"
            "    setTimeout(function () {\n"
            "      try { if (!window.closed && window.history) window.history.back(); } catch (e) {}\n"
            "    }, 50);\n"
            "  }\n"
            "  var closeBtn = document.getElementById('detail-close');\n"
            "  if (closeBtn) { closeBtn.addEventListener('click', closeDetail); }\n"
            "  document.addEventListener('keydown', function (ev) {\n"
            "    if (ev && (ev.key === 'Escape' || ev.key === 'Esc')) {\n"
            "      if (typeof ev.preventDefault === 'function') ev.preventDefault();\n"
            "      closeDetail();\n"
            "    }\n"
            "  });\n"
        )
        height_reporting_block = ""
        csp_template = _QA_DETAIL_CSP_TEMPLATE
    else:
        topbar_block = ""
        body_class_attr = ' class="embed"'
        embed_css = "  body.embed .detail-body { max-height: none; }\n"
        if embed == "overlay":
            close_and_esc_block = (
                "  // ── Esc + Close (embed overlay): post close to parent.\n"
                "  function closeDetail() {\n"
                "    if (window.parent === window) return;\n"
                "    try { window.parent.postMessage({ type: 'qa-detail-close' }, window.location.origin); } catch (e) {}\n"
                "  }\n"
                "  document.addEventListener('keydown', function (ev) {\n"
                "    if (ev && (ev.key === 'Escape' || ev.key === 'Esc')) {\n"
                "      if (typeof ev.preventDefault === 'function') ev.preventDefault();\n"
                "      closeDetail();\n"
                "    }\n"
                "  });\n"
            )
        else:
            close_and_esc_block = ""
        height_reporting_block = (
            "  // Height reporting for embed modes.\n"
            "  function reportHeight() {\n"
            "    if (window.parent === window) return;\n"
            "    try {\n"
            "      window.parent.postMessage(\n"
            "        { type: 'qa-detail-height', height: document.documentElement.scrollHeight },\n"
            "        window.location.origin\n"
            "      );\n"
            "    } catch (e) {}\n"
            "  }\n"
            "  reportHeight();\n"
            "  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {\n"
            "    window.addEventListener('load', reportHeight);\n"
            "  }\n"
            "  if (typeof ResizeObserver !== 'undefined') {\n"
            "    try { new ResizeObserver(reportHeight).observe(document.documentElement); } catch (e) {}\n"
            "  }\n"
        )
        csp_template = _QA_DETAIL_EMBED_CSP_TEMPLATE

    body = _QA_DETAIL_DOCUMENT_HTML.format(
        title=esc_title,
        escaped_markdown=_html.escape(detail_markdown or ""),
        nonce=_html.escape(nonce, quote=True),
        marked_url=_DETAIL_MARKED_URL,
        marked_integrity=_DETAIL_MARKED_INTEGRITY,
        dompurify_url=_DETAIL_DOMPURIFY_URL,
        dompurify_integrity=_DETAIL_DOMPURIFY_INTEGRITY,
        mermaid_url=_html.escape(_detail_mermaid_asset_url(public=True), quote=True),
        mermaid_integrity=_html.escape(_DETAIL_MERMAID_INTEGRITY),
        question_text=esc_question_text,
        body_class_attr=body_class_attr,
        topbar_block=topbar_block,
        embed_css=embed_css,
        close_and_esc_block=close_and_esc_block,
        height_reporting_block=height_reporting_block,
    )
    headers: dict[str, str] = {
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
        "Content-Security-Policy": csp_template.format(nonce=nonce),
        "Referrer-Policy": "no-referrer",
    }
    return body, headers


# Aliases for discoverability.


__all__ = [
    "SHELL_MARKER",
    "_SHELL_MARKER",
    "_SHELL_MARKER_SNIFF_BYTES",
    "_is_shell_page",
    "_TEMPLATE_IDENTITY_RE",
    "_SHELL_BOOTSTRAP_RE",
    "_SERVE_PLACEHOLDER_RE",
    "_finalize_shell_bytes",
    "_bake_json_literal",
    "render_qa_detail_document",
    "render_qa_shell_page",
]
