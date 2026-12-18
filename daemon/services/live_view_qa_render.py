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

#: The placeholder the serving path substitutes with the per-request
#: CSP nonce.  It MUST appear exactly twice in the rendered page: once
#: on the ``<style>`` element and once on the ``<script>`` element.
CSP_NONCE_PLACEHOLDER = "__CSP_NONCE__"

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

#: The page stylesheet.  Served as the body of the nonced ``<style>``
#: element.  Responsive by construction: the page body is a single
#: max-width column, and the text answer is a full-width textarea.
#: NOTE: no inline ``style=`` ATTRIBUTES anywhere in the page — the
#: interactive page's per-page CSP is ``style-src 'nonce-<n>'`` (no
#: ``unsafe-inline``), so an inline style attribute is BLOCKED.  The
#: page drives visibility with the ``hidden`` CONTENT attribute.
_PAGE_CSS = """
:root { color-scheme: light dark; }
body { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; margin: 0; padding: 16px; line-height: 1.45; }
main { max-width: 720px; margin: 0 auto; }
h1 { font-size: 1.25rem; margin: 0 0 16px; }
.question { border: 1px solid #8884; border-radius: 8px; margin: 0 0 16px; padding: 10px 14px; }
.question > legend { font-weight: 600; padding: 0 4px; }
.option { display: block; margin: 6px 0; }
.rec { font-weight: 600; }
.text-input { width: 100%; box-sizing: border-box; resize: vertical; min-height: 5em; font: inherit; padding: 8px; margin-top: 2px; }
.save-state { font-size: 12px; color: #666; margin-top: 8px; }
.save-state[data-save-state="saving"] { color: #8a6d00; }
.save-state[data-save-state="saved"] { color: #1a7f37; }
.save-state[data-save-state="error"], .save-state[data-save-state="missing"] { color: #b42318; }
button { font: inherit; padding: 8px 14px; margin: 4px 8px 0 0; }
button[disabled] { opacity: .55; cursor: not-allowed; }
.error { color: #b42318; margin-top: 12px; }
/* Detail control (P4): collapsed excerpt + "More detail" button. The
   excerpt is server-flattened plain text; the button opens an in-page
   overlay (no new tab, no navigation). Visibility is driven by
   the `hidden` CONTENT attribute — no inline style attributes (the
   page CSP is style-src 'nonce-<n>'). */
.detail { margin-top: 8px; }
.detail-excerpt { font-size: 12px; color: #666; display: block; margin: 0 0 2px; }
.detail-link { font-size: 13px; }
.detail-inline { display:block; width:100%; border:1px solid #dfe2e5; border-radius:4px; min-height:120px; background:#fff; }
.detail-dialog { width:min(760px,94vw); max-width:94vw; height:min(86vh,900px); max-height:86vh; padding:0; border:1px solid #8884; border-radius:8px; }
.detail-dialog::backdrop { background:rgba(0,0,0,.45); }
.detail-dialog-head { display:flex; justify-content:flex-end; gap:8px; padding:6px 8px; }
.detail-dialog-frame { display:block; width:100%; height:calc(100% - 48px); border:0; }
@media (max-width:600px){ .detail-dialog{ width:100vw; max-width:100vw; height:100vh; max-height:100vh; border-radius:0; } }
/* Custom answer control (P4): collapsed by default on choice types;
   the textarea rides the same .text-input sizing and starts hidden. */
.custom-answer { margin-top: 8px; }
.custom-toggle { font: inherit; padding: 6px 10px; }
.custom-input { margin-top: 6px; min-height: 3em; }
/* The single primary action's reason line + timestamped feedback. */
.notify-reason { font-size: 12px; color: #666; margin-top: 8px; }
"""

#: The page script.  Served as the body of the nonced ``<script>``
#: element.  ``__VIEW_ID__`` / ``__TOKEN__`` are replaced with the
#: JSON-encoded values (both are daemon-generated hex strings).
#:
#: Invariants the script keeps (they are asserted by the page harness):
#:   * every fetch is RELATIVE and sends ``credentials: "omit"``;
#:   * the write token travels in the ``X-View-Write-Token`` header
#:     and NEVER in a URL;
#:   * no ``<form>``, no cookies, no localStorage;
#:   * the save state is honest — the UI never claims "Saved" before
#:     the server confirmed the answer.
#:
#: The em dash / ellipsis of the user-visible strings are written as
#: JavaScript unicode escapes (this is a RAW Python string, so the
#: escapes reach the browser as escapes): the served bytes stay ASCII.
_PAGE_SCRIPT = r"""
(function () {
  const VIEW_ID = __VIEW_ID__;
  const TOKEN = __TOKEN__;
  const BASE = "/views/public/interactive/" + VIEW_ID;

  // Per-question client bookkeeping:
  //   INFLIGHT[qid] — a save is on the wire for that question.
  //   EDITED[qid]   — the generation counter of the LOCAL edits to that
  //                   question (0 = the local control matches the
  //                   server's copy).  A control with EDITED[qid] > 0
  //                   holds an edit the server has NOT confirmed, so
  //                   it is never overwritten by a re-hydration: the
  //                   visitor's input is theirs.
  //   CONFIRMED[qid] — the value the server last CONFIRMED for that
  //                   question (the "what the server holds" record).
  //   PENDING[qid]   — the debounce timer awaiting the next save.
  const INFLIGHT = {};
  const EDITED = {};
  const CONFIRMED = {};
  const PENDING = {};
  let serverCanCommit = false;

  // The FE NEVER computes a hash (contract E): both hashes arrive
  // from the SERVER — the top-level ``answer_set_hash`` +
  // ``last_notified_hash`` from GET /state, and the refreshed
  // ``answer_set_hash`` from every POST /answer response.  The
  // disable rule (security-design §8.7) compares STRINGS only.
  let answerSetHash = null;
  let lastNotifiedHash = null;

  // The text-answer save is DEBOUNCED: a burst of typing is ONE
  // request, sent ~400 ms after the last keystroke.  A blur
  // ("change") FLUSHES the pending save immediately.
  const DEBOUNCE_MS = 400;

  function all(sel) {
    return Array.prototype.slice.call(document.querySelectorAll(sel));
  }

  function findQuestion(qid) {
    const cs = all(".question");
    for (let i = 0; i < cs.length; i++) {
      if (cs[i].getAttribute("data-question-id") === qid) return cs[i];
    }
    return null;
  }

  // HH:MM:SS from the client clock — the timestamped feedback
  // contract (contract F).  The clock is injectable by the DOM
  // harness (a fake Date), the browser supplies the real one.
  function pad2(n) { return (n < 10 ? "0" : "") + n; }
  function hhmmss(d) {
    return pad2(d.getHours()) + ":" + pad2(d.getMinutes()) + ":" + pad2(d.getSeconds());
  }
  function nowStamp() { return hhmmss(new Date()); }
  function savedStamp() { return "Saved " + nowStamp(); }

  function setSaveState(container, state, text) {
    const ss = container.querySelector("[data-save-state]");
    if (ss) {
      ss.setAttribute("data-save-state", state);
      ss.textContent = text;
    }
  }

  // ── custom answer (contract B) ─────────────────────────────────
  // A choice question (single/multi) carries a collapsed-by-default
  // "Other / custom answer" control.  Custom mode and a selection are
  // MUTUALLY EXCLUSIVE in both directions: activating the custom box
  // clears every selection; selecting an option clears the custom box.
  // A TEXT question carries NO custom control — its textarea IS the
  // answer.
  function customInputOf(container) {
    return container.querySelector("[data-custom-input]");
  }

  function customActive(container) {
    const ta = customInputOf(container);
    return !!(ta && !ta.hidden);
  }

  function setCustomActive(container, active) {
    const qid = container.getAttribute("data-question-id");
    const ta = customInputOf(container);
    if (!ta) return;
    ta.hidden = !active;
    if (active) {
      // XOR, direction 1: opening the custom box clears selections.
      const inputs = container.querySelectorAll('input[type="radio"], input[type="checkbox"]');
      for (let i = 0; i < inputs.length; i++) inputs[i].checked = false;
      if (typeof ta.focus === "function") ta.focus();
    } else {
      // Closing discards the local custom text (the server still
      // holds whatever was last SAVED).
      ta.value = "";
    }
    EDITED[qid] = (EDITED[qid] || 0) + 1;
    setSaveState(container, "unsaved", "Not saved");
    updateNotify();
  }

  function readValue(container) {
    const atype = container.getAttribute("data-answer-type");
    if (atype === "single" || atype === "multi") {
      if (customActive(container)) {
        const ta = customInputOf(container);
        return { mode: "custom", text: ta ? String(ta.value || "") : "" };
      }
      const sel = atype === "single" ? 'input[type="radio"]' : 'input[type="checkbox"]';
      const inputs = container.querySelectorAll(sel);
      const picked = [];
      for (let i = 0; i < inputs.length; i++) {
        if (inputs[i].checked) picked.push(inputs[i].value);
      }
      return atype === "single" ? (picked.length ? picked[0] : "") : picked;
    }
    const ta = container.querySelector("textarea");
    return ta ? ta.value : "";
  }

  function isAnswered(container) {
    const value = readValue(container);
    if (value && typeof value === "object" && !Array.isArray(value)) {
      return typeof value.text === "string" && value.text.trim() !== "";
    }
    const atype = container.getAttribute("data-answer-type");
    if (atype === "multi") return Array.isArray(value) && value.length > 0;
    return typeof value === "string" && value.trim() !== "";
  }

  // Two values are "the same answer" when they carry the same choice
  // set (order-insensitive for the multi/checkbox lane) or the same
  // custom text.
  function sameAnswer(a, b) {
    if (a && b && typeof a === "object" && typeof b === "object" &&
        !Array.isArray(a) && !Array.isArray(b)) {
      return a.mode === b.mode && a.text === b.text;
    }
    if (Array.isArray(a) && Array.isArray(b)) {
      if (a.length !== b.length) return false;
      const x = a.slice().sort();
      const y = b.slice().sort();
      for (let i = 0; i < x.length; i++) {
        if (x[i] !== y[i]) return false;
      }
      return true;
    }
    return a === b;
  }

  // The notify-disable rule's "unsaved edits" operand (§8.7): any
  // local edit the server has not confirmed, any pending debounced
  // save, or any save on the wire.
  function hasUnsavedEdits() {
    for (const qid in EDITED) {
      if (EDITED[qid]) return true;
    }
    for (const qid in PENDING) {
      if (PENDING[qid] !== undefined) return true;
    }
    for (const qid in INFLIGHT) {
      if (INFLIGHT[qid]) return true;
    }
    return false;
  }

  // ONE primary action (contract D): #notify-btn, disabled by the
  // §8.7 hash rule ONLY —
  //   disabled = (answer_set_hash !== null && answer_set_hash ===
  //               last_notified_hash) && !unsavedEdits
  // The reason line is ALWAYS visible: "no changes since last notify"
  // (disabled) / "unsaved changes" (enabled with edits) /
  // "required questions unanswered" (enabled, the server's can_commit
  // disagrees) / "changes not yet notified" (enabled, clean, hash
  // differs).  The button's REQUIRED gate stays server-side: a click
  // that fails it renders a timestamped 409 failure with the missing
  // ordinals.
  function updateNotify() {
    const btn = document.getElementById("notify-btn");
    if (!btn) return;
    const unsaved = hasUnsavedEdits();
    const hashEqual = (answerSetHash !== null && answerSetHash !== undefined &&
      lastNotifiedHash !== null && lastNotifiedHash !== undefined &&
      answerSetHash === lastNotifiedHash);
    btn.disabled = hashEqual && !unsaved;
    const reason = document.getElementById("notify-reason");
    if (reason) {
      let why;
      if (btn.disabled) {
        why = "no changes since last notify";
      } else if (unsaved) {
        why = "unsaved changes";
      } else if (!serverCanCommit) {
        why = "required questions unanswered";
      } else {
        why = "changes not yet notified";
      }
      reason.setAttribute("data-disabled-reason", why);
      reason.textContent = why;
    }
  }

  function adoptServerHashes(data) {
    if (data && typeof data.answer_set_hash !== "undefined") {
      answerSetHash = data.answer_set_hash;
    }
    if (data && typeof data.last_notified_hash !== "undefined") {
      lastNotifiedHash = data.last_notified_hash;
    }
  }

  function hydrateOne(q) {
    if (!q || q.id === undefined || q.id === null) return;
    const qid = String(q.id);
    const container = findQuestion(qid);
    if (!container) return;
    if (INFLIGHT[qid]) return;
    if (EDITED[qid]) {
      // The visitor holds an unconfirmed local edit: neither the
      // control nor its state may be overwritten by the server view.
      return;
    }
    const atype = q.answer_type || container.getAttribute("data-answer-type");
    const answer = Object.prototype.hasOwnProperty.call(q, "answer") ? q.answer : null;
    const hasAnswer = !(answer === null || answer === undefined ||
      (Array.isArray(answer) && answer.length === 0) ||
      (typeof answer === "string" && answer.trim() === ""));
    if (hasAnswer && atype !== undefined && (atype === "single" || atype === "multi") &&
        answer && typeof answer === "object" && !Array.isArray(answer) &&
        answer.mode === "custom") {
      // The server holds a CUSTOM answer for this choice question:
      // restore the custom mode (textbox visible, options cleared).
      const ta = customInputOf(container);
      if (ta) {
        ta.hidden = false;
        ta.value = String(answer.text || "");
      }
      const inputs = container.querySelectorAll('input[type="radio"], input[type="checkbox"]');
      for (let i = 0; i < inputs.length; i++) inputs[i].checked = false;
      CONFIRMED[qid] = answer;
      setSaveState(container, "saved", savedStamp());
      return;
    }
    if (hasAnswer) {
      // The server holds an answer: it is the truth for this control.
      if (atype === "single" || atype === "multi") {
        const inputs = container.querySelectorAll('input[type="radio"], input[type="checkbox"]');
        for (let i = 0; i < inputs.length; i++) {
          const inp = inputs[i];
          if (Array.isArray(answer)) {
            inp.checked = answer.indexOf(inp.value) !== -1;
          } else {
            inp.checked = (inp.value === answer);
          }
        }
      } else {
        const ta = container.querySelector("textarea");
        if (ta) ta.value = String(answer);
      }
      CONFIRMED[qid] = answer;
      setSaveState(container, "saved", savedStamp());
      return;
    }
    // The server holds NO answer and the visitor has no local edit:
    // the question is simply unanswered.
    CONFIRMED[qid] = undefined;
    setSaveState(container, "unsaved", "Not saved");
  }

  async function loadState() {
    serverCanCommit = false;
    try {
      const r = await fetch(BASE + "/state", {
        credentials: "omit",
        headers: { "X-View-Write-Token": TOKEN }
      });
      if (!r.ok) throw new Error("HTTP " + r.status);
      const data = await r.json();
      const questions = (data && Array.isArray(data.questions)) ? data.questions : [];
      for (let i = 0; i < questions.length; i++) {
        hydrateOne(questions[i]);
      }
      serverCanCommit = !!(data && data.can_commit);
      adoptServerHashes(data);
    } catch (e) {
      const err = document.getElementById("error");
      if (err) { err.hidden = false; err.textContent = "Failed to load state"; }
    }
    updateNotify();
  }

  async function saveAnswer(container) {
    const qid = container.getAttribute("data-question-id");
    const value = readValue(container);
    if (!isAnswered(container)) {
      // Nothing to save (an emptied answer): the question goes back to
      // "Not saved" and NO request is made.  The local control still
      // differs from the server's copy, so it stays EDITED (a later
      // re-hydration must not resurrect the old answer under the
      // visitor's cursor).
      EDITED[qid] = (EDITED[qid] || 0) + 1;
      setSaveState(container, "unsaved", "Not saved");
      updateNotify();
      return;
    }
    // The server already holds exactly this answer: there is nothing
    // to save, and NO request is made.  (This is the path a debounced
    // keystroke burst takes once its save has landed.)
    if (CONFIRMED[qid] !== undefined && sameAnswer(CONFIRMED[qid], value)) {
      EDITED[qid] = 0;
      setSaveState(container, "saved", savedStamp());
      updateNotify();
      return;
    }
    // The generation this save belongs to: a keystroke that lands
    // WHILE this request is on the wire bumps the counter, and the
    // stale response is then discarded (it no longer describes the
    // visitor's current input).
    const gen = EDITED[qid] || 0;
    INFLIGHT[qid] = true;
    setSaveState(container, "saving", "Saving\u2026");
    updateNotify();
    let ok = false;
    try {
      const r = await fetch(BASE + "/answer", {
        method: "POST",
        credentials: "omit",
        headers: { "X-View-Write-Token": TOKEN, "Content-Type": "application/json" },
        body: JSON.stringify({ question_id: qid, value: value })
      });
      let data = {};
      try { data = await r.json(); } catch (e) { data = {}; }
      if (r.ok) {
        if ((EDITED[qid] || 0) === gen) {
          // No newer edit landed while this request was on the wire.
          EDITED[qid] = 0;
          CONFIRMED[qid] = value;
          setSaveState(container, "saved", savedStamp());
        }
        if (data && typeof data.can_commit !== "undefined") {
          serverCanCommit = !!data.can_commit;
        }
        // The refreshed server-side hash arrives on every /answer
        // response (contract E): adopt it, never recompute.
        adoptServerHashes(data);
        ok = true;
      } else {
        const reason = (data && (data.reason || data.error)) || ("HTTP " + r.status);
        if ((EDITED[qid] || 0) === gen) {
          setSaveState(container, "error", "Save failed " + nowStamp() + " \u2014 " + reason);
        }
      }
    } catch (e) {
      if ((EDITED[qid] || 0) === gen) {
        setSaveState(container, "error", "Save failed " + nowStamp() + " \u2014 " + (e && e.message ? e.message : "network error"));
      }
    } finally {
      delete INFLIGHT[qid];
    }
    if (ok) {
      await loadState();
    } else {
      updateNotify();
    }
  }

  // Debounced save: ONE request per burst of typing, sent
  // DEBOUNCE_MS after the last keystroke.
  function scheduleSave(container) {
    const qid = container.getAttribute("data-question-id");
    // The visitor's text is now NEWER than the server's copy: mark it
    // EDITED (a re-hydration must not overwrite it) and say so
    // honestly — the typed value is NOT saved yet.
    EDITED[qid] = (EDITED[qid] || 0) + 1;
    setSaveState(container, "unsaved", "Not saved");
    updateNotify();
    if (PENDING[qid] !== undefined) clearTimeout(PENDING[qid]);
    PENDING[qid] = setTimeout(function () {
      delete PENDING[qid];
      saveAnswer(container);
    }, DEBOUNCE_MS);
  }

  // Blur / explicit change: flush the pending debounced save NOW.
  function flushSave(container) {
    const qid = container.getAttribute("data-question-id");
    if (PENDING[qid] !== undefined) {
      clearTimeout(PENDING[qid]);
      delete PENDING[qid];
    }
    saveAnswer(container);
  }

  function wireCustomControl(container) {
    const toggle = container.querySelector("[data-custom-toggle]");
    const ta = customInputOf(container);
    if (toggle) {
      toggle.addEventListener("click", function () {
        if (customActive(container)) {
          // Collapse: discard the local custom text.
          setCustomActive(container, false);
        } else {
          // Expand: clear selections, reveal the textbox.
          setCustomActive(container, true);
        }
      });
    }
    if (ta) {
      ta.addEventListener("input", function () { scheduleSave(container); });
      ta.addEventListener("change", function () { flushSave(container); });
    }
  }

  function wireQuestion(container) {
    const atype = container.getAttribute("data-answer-type");
    if (atype === "single" || atype === "multi") {
      // "change" (not "click"): a selection that does not CHANGE the
      // value needs no save, and the recommended option is a MARKING
      // rather than a pre-selection — so every real selection is a
      // genuine change the visitor made.  XOR, direction 2: selecting
      // an option closes the custom box (and clears its text).
      const inputs = container.querySelectorAll('input[type="radio"], input[type="checkbox"]');
      for (let i = 0; i < inputs.length; i++) {
        inputs[i].addEventListener("change", function () {
          if (customActive(container)) {
            setCustomActive(container, false);
          }
          saveAnswer(container);
        });
      }
      wireCustomControl(container);
    } else {
      const ta = container.querySelector("textarea");
      if (ta) {
        // "input" => a DEBOUNCED save (one request per typing burst,
        // ~400 ms after the last keystroke).  "change" (blur) =>
        // FLUSH the pending save immediately.
        ta.addEventListener("input", function () { scheduleSave(container); });
        ta.addEventListener("change", function () { flushSave(container); });
      }
    }
  }

  // ── detail links (Variant T) ───────────────────────────────────
  // "More detail" opens an IN-PAGE <dialog> overlay; the detail
  // document is loaded in a same-origin iframe with ?embed=overlay.
  // No navigation.
  let __detailDialog = null;
  let __detailTrigger = null;

  function openDetailOverlay(ord, trigger) {
    if (!__detailDialog) {
      __detailDialog = document.createElement("dialog");
      __detailDialog.setAttribute("class", "detail-dialog");
      __detailDialog.setAttribute("role", "dialog");
      __detailDialog.setAttribute("aria-modal", "true");
      __detailDialog.setAttribute("aria-label", "Question detail");
      const head = document.createElement("div");
      head.setAttribute("class", "detail-dialog-head");
      const closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.setAttribute("class", "detail-dialog-close");
      closeBtn.textContent = "Close";
      head.appendChild(closeBtn);
      const frame = document.createElement("iframe");
      frame.setAttribute("class", "detail-dialog-frame");
      frame.title = "Question detail";
      __detailDialog.appendChild(head);
      __detailDialog.appendChild(frame);
      document.body.appendChild(__detailDialog);
      closeBtn.addEventListener("click", closeDetailOverlay);
      __detailDialog.addEventListener("click", function (ev) {
        if (ev && ev.target === __detailDialog) closeDetailOverlay();
      });
      __detailDialog.addEventListener("cancel", function (ev) {
        if (ev && typeof ev.preventDefault === "function") ev.preventDefault();
        closeDetailOverlay();
      });
    }
    __detailTrigger = trigger || null;
    const frame = __detailDialog.querySelector("iframe.detail-dialog-frame");
    if (frame) frame.setAttribute("src", BASE + "/detail/" + ord + "?embed=overlay");
    if (typeof __detailDialog.showModal === "function") {
      __detailDialog.showModal();
    } else {
      __detailDialog.setAttribute("open", "");
    }
    const closeBtn = __detailDialog.querySelector("button.detail-dialog-close");
    if (closeBtn && typeof closeBtn.focus === "function") closeBtn.focus();
  }

  function closeDetailOverlay() {
    if (!__detailDialog) return;
    if (typeof __detailDialog.close === "function" && __detailDialog.hasAttribute("open")) {
      __detailDialog.close();
    } else {
      __detailDialog.removeAttribute("open");
    }
    const frame = __detailDialog.querySelector("iframe.detail-dialog-frame");
    if (frame) frame.removeAttribute("src");
    if (__detailTrigger && typeof __detailTrigger.focus === "function") __detailTrigger.focus();
    __detailTrigger = null;
  }

  // backdrop + Escape close handled above/below.
  document.addEventListener("keydown", function (ev) {
    if (ev && (ev.key === "Escape" || ev.key === "Esc")) {
      if (__detailDialog && __detailDialog.hasAttribute("open")) {
        if (typeof ev.preventDefault === "function") ev.preventDefault();
        closeDetailOverlay();
      }
    }
  });

  // message handler (ALWAYS origin-check).
  window.addEventListener("message", function (ev) {
    if (!ev || ev.origin !== window.location.origin) return;
    const data = ev.data;
    if (!data || typeof data !== "object") return;
    if (data.type === "qa-detail-close") {
      closeDetailOverlay();
      return;
    }
    if (data.type === "qa-detail-height") {
      const frames = all("iframe.detail-inline");
      for (let i = 0; i < frames.length; i++) {
        const f = frames[i];
        if (f.contentWindow === ev.source) {
          f.style.height = Math.max(80, Math.ceil(Number(data.height) || 0)) + "px";
          return;
        }
      }
    }
  });

  function wireDetailLinks() {
    const btns = all("button.detail-link[data-detail-open]");
    for (let i = 0; i < btns.length; i++) {
      const btn = btns[i];
      btn.addEventListener("click", function () {
        const ord = btn.getAttribute("data-detail-open");
        openDetailOverlay(ord, btn);
      });
    }
  }

  const containers = all(".question");
  for (let i = 0; i < containers.length; i++) {
    wireQuestion(containers[i]);
  }
  wireDetailLinks();
  updateNotify();

  // ONE primary action (contract D): notify = commit + signal +
  // dedup in one POST.  There is NO commit button on this page.
  const notifyBtn = document.getElementById("notify-btn");
  if (notifyBtn) {
    notifyBtn.addEventListener("click", async function () {
      const state = document.getElementById("notify-state");
      const err = document.getElementById("error");
      if (state) {
        state.hidden = false;
        state.setAttribute("data-save-state", "saving");
        state.textContent = "Notifying\u2026";
      }
      try {
        const r = await fetch(BASE + "/notify", {
          method: "POST",
          credentials: "omit",
          headers: { "X-View-Write-Token": TOKEN, "Content-Type": "application/json" },
          body: JSON.stringify({})
        });
        let data = {};
        try { data = await r.json(); } catch (e) { data = {}; }
        if (r.ok) {
          // The server has just (re)written last_notified to the
          // current answer_set_hash — both branches of the notify
          // response guarantee the equality.  Adopt, never compute.
          if (data && data.answer_set_hash) {
            answerSetHash = data.answer_set_hash;
            lastNotifiedHash = data.answer_set_hash;
          }
          if (state) {
            state.setAttribute("data-save-state", "saved");
            state.textContent = "Notified " + nowStamp();
          }
          if (err) err.hidden = true;
        } else {
          const reason = (data && (data.reason || data.error)) || ("HTTP " + r.status);
          let extra = "";
          if (r.status === 409 && data && Array.isArray(data.missing_question_ordinals)) {
            const missing = data.missing_question_ordinals;
            if (missing.length) {
              extra = " (missing ordinals: " + missing.join(", ") + ")";
            }
            const missingIds = Array.isArray(data.missing_question_ids) ? data.missing_question_ids : [];
            for (let i = 0; i < missingIds.length; i++) {
              const c = findQuestion(String(missingIds[i]));
              if (c) setSaveState(c, "missing", "Missing required answer");
            }
          }
          // 2026-12-17: the creator's INSTANCE ID is never in the body
          // (the viewer is anonymous) — the status alone is shown.
          if (r.status === 503 && data && data.creator_instance_status) {
            extra = " (creator: " + (data.creator_instance_status || "unknown") + ")";
          }
          if (state) {
            state.setAttribute("data-save-state", "error");
            state.textContent = "Notify failed " + nowStamp() + " \u2014 " + reason + extra;
          }
          if (err) { err.hidden = false; err.textContent = "Notify failed"; }
        }
      } catch (e) {
        if (state) {
          state.setAttribute("data-save-state", "error");
          state.textContent = "Notify failed " + nowStamp() + " \u2014 network error";
        }
        if (err) { err.hidden = false; err.textContent = "Notify failed"; }
      }
      updateNotify();
    });
  }

  const __loadPromise = loadState();
  if (typeof globalThis !== "undefined") globalThis.__LOAD_PROMISE = __loadPromise;
})();
"""

#: The two script placeholders, substituted in ONE pass (a value that
#: itself contained a placeholder name cannot be re-substituted).
_SCRIPT_PLACEHOLDERS = re.compile(r"__VIEW_ID__|__TOKEN__")


def _as_dict(q: Any) -> dict:
    if isinstance(q, dict):
        return dict(q)
    if hasattr(q, "__dict__"):
        return dict(vars(q))
    # Support simple objects / namedtuples
    out = {}
    for key in ("id", "question_id", "text", "question_text", "type",
                "answer_type", "required", "options", "options_json",
                "recommended", "recommended_option", "ordinal"):
        if hasattr(q, key):
            out[key] = getattr(q, key)
    return out


def _question_text(q: dict) -> str:
    return str(q.get("text", q.get("question_text", "")))


def _question_type(q: dict) -> str:
    return str(q.get("type", q.get("answer_type", "text")))


def _question_options(q: dict):
    return q.get("options", q.get("options_json"))


def _question_recommended(q: dict):
    return q.get("recommended", q.get("recommended_option"))


def _question_id(q: dict, idx: int) -> str:
    return str(q.get("id", q.get("question_id", f"q{idx + 1}")))


def _validate(q: dict) -> None:
    r = _question_recommended(q)
    opts = _question_options(q)
    if r is not None and isinstance(opts, list) and r not in opts:
        raise ValueError(
            "recommended option is not in the option set: "
            f"{r!r} not in {opts!r}"
        )
    # also reject if options None but recommended given
    if r is not None and not isinstance(opts, list):
        raise ValueError("recommended option requires an option set")


def _render_options(qid: str, qtype: str, options, recommended) -> str:
    """Render the radio / checkbox group for one question.

    The recommended option is marked twice: VISIBLY (the literal
    ``(recommended)`` text next to the option, inside the label, so it
    is also part of the control's accessible name) and PROGRAMMATICALLY
    (``data-recommended="true"`` on the input).

    The recommendation is a MARKING, NOT a selection: the option is NOT
    pre-checked.  A pre-checked option would render as "chosen" while
    its save state honestly reads "Not saved" — the page would show a
    chosen-but-unsaved answer, and the commit gate (every required
    question answered AND saved) would refuse to open until the
    visitor acted on it.
    """
    input_type = "radio" if qtype == "single" else "checkbox"
    ctrl_name = f"q_{qid}"
    rows: list[str] = []
    for opt in options or []:
        esc_opt = _html.escape(str(opt))
        is_rec = recommended is not None and opt == recommended
        data_rec = ' data-recommended="true"' if is_rec else ""
        rec_mark = ' <span class="rec">(recommended)</span>' if is_rec else ""
        rows.append(
            f'<label class="option"><input type="{input_type}" name="{ctrl_name}" '
            f'value="{esc_opt}"{data_rec}> {esc_opt}{rec_mark}</label>'
        )
    return "\n".join(rows)


def _detail_block(q: dict, idx: int, view_id: str) -> str:
    """Render the per-question detail control (collapsed excerpt + link).

    * collapsed (default) → the flattened excerpt + the
      ``More detail`` link;
    * expanded → the link WITHOUT an excerpt line (the detail document
      itself is identical for both visibilities);
    * the excerpt is server-side plain text, ``html.escape``d HERE
      (the flattener returns unescaped text by contract);
    * absent detail → ZERO bytes (the caller gets an empty string).

    There is NO inline expand: the button opens an in-page overlay
    (iframe with ?embed=overlay).
    """
    detail = q.get("detail")
    if detail is None or str(detail).strip() == "":
        return ""
    visibility = str(q.get("detail_visibility") or "collapsed")
    if visibility not in ("collapsed", "expanded"):
        visibility = "collapsed"
    excerpt = _flatten_detail_excerpt(detail)
    detail_url = (
        "/views/public/interactive/"
        + _html.escape(str(view_id), quote=True)
        + "/detail/"
        + str(idx + 1)
    )
    ord_str = str(idx + 1)
    parts = [
        '<div class="detail" data-detail="true" '
        f'data-detail-visibility="{_html.escape(visibility)}">'
    ]
    if visibility == "collapsed":
        if excerpt:
            parts.append(f'<span class="detail-excerpt">{_html.escape(excerpt)}</span>')
        parts.append(
            f'<button type="button" class="detail-link" '
            f'data-detail-open="{ord_str}" aria-haspopup="dialog">More detail</button>'
        )
    else:
        parts.append(
            f'<iframe class="detail-inline" data-detail-inline="{ord_str}" '
            f'src="{detail_url}?embed=inline" title="Question detail" '
            f'loading="lazy"></iframe>'
        )
    parts.append("</div>")
    return "".join(parts)


def _custom_answer_block(qid: str) -> str:
    """Render the collapsed-by-default custom-answer control.

    Emitted for CHOICE questions only (single / multi): a toggle
    button plus a lazily-REVEALED textarea (the initial HTML carries
    the textarea with the ``hidden`` content attribute — no visible
    textbox before the visitor opens the control, and no inline style
    attribute, which the page CSP would block).  A TEXT question gets
    NO custom control — its textarea IS the answer.
    """
    ctrl = f"custom_{qid}"
    return (
        '<div class="custom-answer">'
        f'<button type="button" class="custom-toggle" '
        f'data-custom-toggle="{qid}">Other / custom answer</button>'
        f'<textarea class="custom-input text-input" name="{ctrl}" '
        f'data-custom-input="{qid}" rows="2" hidden '
        f'aria-label="Custom answer" placeholder="Your own answer">'
        "</textarea>"
        "</div>"
    )


def _render_question(q: dict, idx: int, view_id: str = "") -> str:
    qid = _question_id(q, idx)
    qtext = _question_text(q)
    qtype = _question_type(q)
    required = bool(q.get("required", False))
    options = _question_options(q)
    recommended = _question_recommended(q)

    esc_qid = _html.escape(qid)
    esc_text = _html.escape(qtext)
    esc_type = _html.escape(qtype)
    ctrl_name = f"q_{esc_qid}"

    if qtype in ("single", "multi"):
        inner = _render_options(esc_qid, qtype, options, recommended)
        custom_html = _custom_answer_block(esc_qid)
    else:
        inner = (
            f'<textarea id="{ctrl_name}" name="{ctrl_name}" class="text-input" '
            f'rows="4" aria-label="{esc_text}" placeholder="Your answer">'
            f"</textarea>"
        )
        custom_html = ""

    detail_html = _detail_block(q, idx, view_id)

    req_attr = "true" if required else "false"
    lines = [
        f'<fieldset class="question" data-question-id="{esc_qid}" '
        f'data-required="{req_attr}" data-answer-type="{esc_type}">',
        f"  <legend class=\"question-text\">{esc_text}</legend>",
        f"  <div class=\"options\">{inner}</div>",
    ]
    # Absent blocks contribute ZERO bytes — no filler line, no empty
    # attribute, no hidden element (security-design §2.4).
    if custom_html:
        lines.append(f"  {custom_html}")
    if detail_html:
        lines.append(f"  {detail_html}")
    lines.append('  <div class="save-state" data-save-state="unsaved">Not saved</div>')
    lines.append("</fieldset>")
    return "\n".join(lines) + "\n"


# ─────────────────────────────────────────────────────────────────
# SPA SHELL renderer (qna-angular-spa, D3 = T / D5a = publish-time)
# ─────────────────────────────────────────────────────────────────
#
# The shell is the Angular build's `index.html` (produced by
# `ng build qa-app` + the qa-app postbuild gate) with the two
# publish-time values baked in. The TEMPLATE is not re-implemented
# here: the build owns the markup, the daemon owns the substitution
# contract, and the contract is exactly the one the frozen SPA lane
# pinned (frontend/projects/qa-app/src/index.html + qa-bootstrap.ts +
# scripts/qa-app-postbuild.mjs):
#
#   * `<meta name="ensemble-view" content="spa-shell">` in <head>,
#     BEFORE any <script>  → the serve-side discriminator;
#   * `<script type="application/json" id="ens-qa-bootstrap">`
#     carrying `{"view_id": __VIEW_ID__, "token": __TOKEN__}` with both
#     placeholders at bare JSON VALUE positions;
#   * `ngCspNonce="__CSP_NONCE__"` on the root element (+ the entry
#     script's nonce attribute) → substituted per request at serve.
#
# Substitution is json.dumps(str(...)) at ONE regex pass (the
# template page's mechanism, live_view_qa_render.py:1208-1209): both
# values are daemon-generated hex strings, and a single pass means a
# value containing a placeholder name can never be re-substituted.

#: The marker the shell carries (string form; single-sourced HERE as
#: the renderer's contract and imported by the router's tests).
SHELL_MARKER = '<meta name="ensemble-view" content="spa-shell">'

# ─────────────────────────────────────────────────────────────────
# The BYTE-LEVEL SHELL discriminator (qna-angular-spa, D6 = 0) —
# single-sourced HERE (F1, round-2 review of 2eff01759).
#
# The serve-side discriminator (`daemon/routers/live_views.py`) and the
# publish-side classifier twin (`daemon/tools/live_view_qa.py`
# `_renderer_of_existing_page`) BOTH import from this module: the HTTP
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

    values = {
        "__VIEW_ID__": _bake_json_literal(view_id),
        "__TOKEN__": _bake_json_literal(write_token),
    }
    shell = _SHELL_PLACEHOLDERS.sub(lambda m: values[m.group(0)], shell_template)
    # One pass: a substituted value cannot be re-scanned.
    if _SHELL_PLACEHOLDERS.search(shell):
        raise ValueError("shell placeholders survived substitution")
    return shell


def render_interactive_page(*args: Any, **kwargs: Any) -> str:
    """Render the interactive Q&A page.

    Accepts (positionally or by keyword) ``view_id``, ``title``,
    ``questions`` and ``write_token`` (alias ``token``).

    The returned document carries the CSP-nonce placeholder in exactly
    two places — the ``<style>`` element and the ``<script>`` element —
    so the serving path can substitute the per-request nonce.
    """
    # Normalize positional args.
    view_id = kwargs.pop("view_id", kwargs.pop("view", kwargs.pop("id", None)))
    title = kwargs.pop("title", None)
    questions = kwargs.pop("questions", kwargs.pop("question_set", None))
    write_token = kwargs.pop(
        "write_token", kwargs.pop("token", kwargs.pop("writeToken", None))
    )

    positional = list(args)
    if view_id is None and positional:
        view_id = positional.pop(0)
    if title is None and positional:
        title = positional.pop(0)
    if questions is None and positional:
        questions = positional.pop(0)
    if write_token is None and positional:
        write_token = positional.pop(0)

    if view_id is None:
        view_id = ""
    if title is None:
        title = ""
    if questions is None:
        questions = []
    if write_token is None:
        write_token = ""

    qs = [_as_dict(q) for q in questions]
    for q in qs:
        _validate(q)

    questions_html = "\n".join(
        _render_question(q, idx, str(view_id)) for idx, q in enumerate(qs)
    )

    esc_title = _html.escape(str(title))

    # The two substitutions below are safe: BOTH values are
    # daemon-generated hex strings (a view id and a write token), never
    # agent prose.  One pass, so a value that itself contained a
    # placeholder name cannot be re-substituted.
    #
    # F-4: the bake goes through ``_bake_json_literal`` — the SAME
    # ``<`` hard-escape the shell lane uses (S7) — so a value carrying
    # ``</script>`` cannot close the inline bootstrap's ``<script>``
    # element in the TEMPLATE's baked bytes. The template lane stays
    # live through the soak (until Phase 9), so it must carry the same
    # escape as the shell. Legitimate values (alphanumeric ids and
    # tokens) bake byte-identically: ``<`` never occurs in them.
    _values = {
        "__VIEW_ID__": _bake_json_literal(view_id),
        "__TOKEN__": _bake_json_literal(write_token),
    }
    script = _SCRIPT_PLACEHOLDERS.sub(lambda m: _values[m.group(0)], _PAGE_SCRIPT)

    # ONE primary action (contract D): #notify-btn — POST /notify
    # commits + signals + dedups in ONE request.  The old
    # "Commit answers" primary button is REMOVED (/commit survives as
    # an API-compat endpoint; the page no longer calls it).  The
    # notify-reason line carries the §8.7 disable reason; notify-state
    # carries the timestamped notify feedback (role="status").
    html_doc = (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{esc_title}</title>\n"
        f'<style nonce="{CSP_NONCE_PLACEHOLDER}">{_PAGE_CSS}</style>\n'
        "</head>\n"
        "<body>\n"
        "<main>\n"
        f"<h1>{esc_title}</h1>\n"
        f'<div id="questions">\n{questions_html}</div>\n'
        '<button id="notify-btn">Notify the creator</button>\n'
        '<div id="notify-reason" class="notify-reason" data-disabled-reason="">'
        "</div>\n"
        '<div id="notify-state" class="save-state" role="status" '
        'data-save-state="idle" hidden></div>\n'
        '<div id="error" class="error" hidden></div>\n'
        "</main>\n"
        f'<script nonce="{CSP_NONCE_PLACEHOLDER}">{script}</script>\n'
        "</body>\n"
        "</html>\n"
    )
    return html_doc


# ─────────────────────────────────────────────────────────────────
# Variant T detail document (plan §6 P4 task 4; decisions D1/D2/D3)
# ─────────────────────────────────────────────────────────────────
#
# An OWNED top-level markdown/mermaid document for one question's
# ``detail``.  The shared wrapper (``live_views.py``) is NOT reused:
# its DOMPurify html profile strips iframes, and the contract requires
# allow-listed iframes to render.  This template IMPORTS the shared
# values instead (see the module-top import — ``live_views.py`` is not
# edited): marked/DOMPurify CDN + SRI, the vendored mermaid asset URL
# + SRI, the ``_MARKDOWN_MERMAID_CSP_TEMPLATE`` directive set, and
# ``new_csp_nonce``.
#
# ANONYMITY (security-design §4.6 / A2): the render function's
# signature STRUCTURALLY enforces it — it accepts only published
# content (ordinal, question text, detail markdown).  No view id, no
# write token, no cookie, no answer/state/creator data can appear in
# this document because the template never receives them; the route is
# the anonymous address (128-bit view_id in the URL, nothing else).

# The detail document's CSP — the shared markdown+mermaid directive
# set plus EXACTLY ONE added directive, ``frame-src 'self'``
# (security-design §4.4; v2 addendum): the detail document hosts
# materialized embeds, and the ONLY framable source is the owned
# same-origin embed route.
#
# BACKSTOP COMMENT (mandatory, do not remove): the ``script-src`` of
# this CSP carries NO ``'unsafe-inline'`` — the per-request nonce is
# the only inline-script authorization.  This is the explicit BACKSTOP
# for the insertion→sanitization gap: the raw detail is FIRST inserted
# into the DOM as escaped text and only SECOND rewritten through
# marked → DOMPurify.  If a ``<script>`` or an ``onerror=`` handler
# somehow survived that pipeline, it still CANNOT EXECUTE — CSP
# refuses every inline script/handler that does not carry the request
# nonce.  The sanitizer is the primary control; this CSP directive is
# what makes a sanitizer bypass inert rather than exploitable.
#
# STYLE-SRC COMMENT (mandatory, do not "fix" this later): this CSP is
# deliberately NONCE-FREE on ``style-src`` — ``style-src 'self'
# 'unsafe-inline'`` with NO nonce.  Under CSP3, adding a nonce (or a
# hash) to a source list makes browsers IGNORE ``'unsafe-inline'`` in
# that same list — and mermaid injects inline ``style="…"`` attributes
# on its SVG nodes post-load (no element-level nonce exists to grant
# them).  A nonce here would silently BLACK-FILL every mermaid
# diagram.  This is the shared wrapper's settled posture
# (security-design §3, decisions D3 risk 2); keep it.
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
render_page = render_interactive_page
render = render_interactive_page
render_html = render_interactive_page
render_interactive_view = render_interactive_page
render_view = render_interactive_page


__all__ = [
    "CSP_NONCE_PLACEHOLDER",
    "SHELL_MARKER",
    "_SHELL_MARKER",
    "_SHELL_MARKER_SNIFF_BYTES",
    "_is_shell_page",
    "render_interactive_page",
    "render_page",
    "render",
    "render_html",
    "render_interactive_view",
    "render_view",
    "render_qa_detail_document",
    "render_qa_shell_page",
]
