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
* a TEXT answer is saved on ``input`` with a SHORT debounce (~400 ms:
  one request per burst of typing) and flushed IMMEDIATELY on
  ``change`` (blur).  This is what keeps the visitor's LAST
  interaction honest: a typed answer is already SAVED (and the Commit
  button already enabled) by the time they reach for the button, so
  the click is not swallowed by a disabled button.
* the per-question save state is HONEST: ``Not saved`` -> ``Saving...``
  (in flight) -> ``Saved`` (server confirmed) or ``Failed to save --
  <reason>`` (the server's ``reason`` / ``error`` / HTTP status).  The
  ``data-save-state`` attribute carries ``unsaved`` | ``saving`` |
  ``saved`` | ``error`` (plus ``missing`` for the commit-409 path).
* the Commit button is enabled ONLY when every required question is
  answered AND saved in the CLIENT state AND the server's
  ``can_commit`` agrees (from ``/state`` and from ``/answer``).
"""

from __future__ import annotations

import html as _html
import json
import re
from typing import Any

#: The placeholder the serving path substitutes with the per-request
#: CSP nonce.  It MUST appear exactly twice in the rendered page: once
#: on the ``<style>`` element and once on the ``<script>`` element.
CSP_NONCE_PLACEHOLDER = "__CSP_NONCE__"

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

  // The text-answer save is DEBOUNCED: a burst of typing is ONE
  // request, sent ~400 ms after the last keystroke.  A blur
  // ("change") FLUSHES the pending save immediately.  This is what
  // keeps the last interaction honest: the visitor who types and then
  // reaches for Commit has already SAVED (the button is enabled and
  // the click lands) instead of losing the click to a disabled
  // button whose save had not started yet.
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

  function setSaveState(container, state, text) {
    const ss = container.querySelector("[data-save-state]");
    if (ss) {
      ss.setAttribute("data-save-state", state);
      ss.textContent = text;
    }
  }

  function readValue(container) {
    const atype = container.getAttribute("data-answer-type");
    if (atype === "single" || atype === "multi") {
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
    const atype = container.getAttribute("data-answer-type");
    const value = readValue(container);
    if (atype === "multi") return Array.isArray(value) && value.length > 0;
    return typeof value === "string" && value.trim() !== "";
  }

  // Two values are "the same answer" when they carry the same choice
  // set (order-insensitive for the multi/checkbox lane).
  function sameAnswer(a, b) {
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

  // Client-side half of the commit gate: every REQUIRED question must
  // carry an answer AND be in the "saved" state (the server confirmed
  // it).  A required question that is merely typed-in is NOT enough.
  function requiredAllSaved() {
    const cs = all(".question");
    for (let i = 0; i < cs.length; i++) {
      if (cs[i].getAttribute("data-required") !== "true") continue;
      if (!isAnswered(cs[i])) return false;
      const ss = cs[i].querySelector("[data-save-state]");
      if (!ss || ss.getAttribute("data-save-state") !== "saved") return false;
    }
    return true;
  }

  function updateCommit() {
    const btn = document.getElementById("commit-btn");
    if (btn) btn.disabled = !(serverCanCommit && requiredAllSaved());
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
      setSaveState(container, "saved", "Saved");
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
    } catch (e) {
      const err = document.getElementById("error");
      if (err) { err.hidden = false; err.textContent = "Failed to load state"; }
    }
    updateCommit();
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
      updateCommit();
      return;
    }
    // The server already holds exactly this answer: there is nothing
    // to save, and NO request is made.  (This is the path a debounced
    // keystroke burst takes once its save has landed.)
    if (CONFIRMED[qid] !== undefined && sameAnswer(CONFIRMED[qid], value)) {
      EDITED[qid] = 0;
      setSaveState(container, "saved", "Saved");
      updateCommit();
      return;
    }
    // The generation this save belongs to: a keystroke that lands
    // WHILE this request is on the wire bumps the counter, and the
    // stale response is then discarded (it no longer describes the
    // visitor's current input).
    const gen = EDITED[qid] || 0;
    INFLIGHT[qid] = true;
    setSaveState(container, "saving", "Saving\u2026");
    updateCommit();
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
          setSaveState(container, "saved", "Saved");
        }
        if (data && typeof data.can_commit !== "undefined") {
          serverCanCommit = !!data.can_commit;
        }
        ok = true;
      } else {
        const reason = (data && (data.reason || data.error)) || ("HTTP " + r.status);
        if ((EDITED[qid] || 0) === gen) {
          setSaveState(container, "error", "Failed to save \u2014 " + reason);
        }
      }
    } catch (e) {
      if ((EDITED[qid] || 0) === gen) {
        setSaveState(container, "error", "Failed to save \u2014 " + (e && e.message ? e.message : "network error"));
      }
    } finally {
      delete INFLIGHT[qid];
    }
    if (ok) {
      await loadState();
    } else {
      updateCommit();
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
    updateCommit();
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

  function wireQuestion(container) {
    const atype = container.getAttribute("data-answer-type");
    if (atype === "single" || atype === "multi") {
      // "change" (not "click"): a selection that does not CHANGE the
      // value needs no save, and the recommended option is a MARKING
      // rather than a pre-selection — so every real selection is a
      // genuine change the visitor made.
      const inputs = container.querySelectorAll('input[type="radio"], input[type="checkbox"]');
      for (let i = 0; i < inputs.length; i++) {
        inputs[i].addEventListener("change", function () { saveAnswer(container); });
      }
    } else {
      const ta = container.querySelector("textarea");
      if (ta) {
        // "input" => a DEBOUNCED save (one request per typing burst,
        // ~400 ms after the last keystroke).  "change" (blur) =>
        // FLUSH the pending save immediately.  The debounce is what
        // makes the visitor's LAST interaction land: a typed answer
        // is already SAVED (and the Commit button already enabled)
        // by the time they reach for the button, so the click is not
        // swallowed by a disabled button.
        ta.addEventListener("input", function () { scheduleSave(container); });
        ta.addEventListener("change", function () { flushSave(container); });
      }
    }
  }

  const containers = all(".question");
  for (let i = 0; i < containers.length; i++) {
    wireQuestion(containers[i]);
  }
  updateCommit();

  const commitBtn = document.getElementById("commit-btn");
  if (commitBtn) {
    commitBtn.addEventListener("click", async function () {
      const committed = document.getElementById("committed-state");
      const err = document.getElementById("error");
      try {
        const r = await fetch(BASE + "/commit", {
          method: "POST",
          credentials: "omit",
          headers: { "X-View-Write-Token": TOKEN }
        });
        let data = {};
        try { data = await r.json(); } catch (e) { data = {}; }
        if (r.ok) {
          if (committed) { committed.hidden = false; committed.textContent = "Committed"; }
          if (err) err.hidden = true;
        } else if (r.status === 409) {
          const missing = (data && Array.isArray(data.missing_question_ids)) ? data.missing_question_ids : [];
          for (let i = 0; i < missing.length; i++) {
            const c = findQuestion(String(missing[i]));
            if (c) setSaveState(c, "missing", "Missing required answer");
          }
          if (err) { err.hidden = false; err.textContent = "Missing required answers"; }
          updateCommit();
        } else {
          if (err) { err.hidden = false; err.textContent = "Commit failed"; }
        }
      } catch (e) {
        if (err) { err.hidden = false; err.textContent = "Commit failed"; }
      }
    });
  }

  const notifyBtn = document.getElementById("notify-btn");
  if (notifyBtn) {
    notifyBtn.addEventListener("click", async function () {
      const err = document.getElementById("error");
      try {
        const r = await fetch(BASE + "/notify", {
          method: "POST",
          credentials: "omit",
          headers: { "X-View-Write-Token": TOKEN, "Content-Type": "application/json" },
          body: JSON.stringify({})
        });
        if (!r.ok) throw new Error("notify failed");
      } catch (e) {
        if (err) { err.hidden = false; err.textContent = "Notify failed"; }
      }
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


def _render_question(q: dict, idx: int) -> str:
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
    else:
        inner = (
            f'<textarea id="{ctrl_name}" name="{ctrl_name}" class="text-input" '
            f'rows="4" aria-label="{esc_text}" placeholder="Your answer">'
            f"</textarea>"
        )

    req_attr = "true" if required else "false"
    return (
        f'<fieldset class="question" data-question-id="{esc_qid}" '
        f'data-required="{req_attr}" data-answer-type="{esc_type}">\n'
        f'  <legend class="question-text">{esc_text}</legend>\n'
        f'  <div class="options">{inner}</div>\n'
        f'  <div class="save-state" data-save-state="unsaved">Not saved</div>\n'
        f"</fieldset>\n"
    )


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
        _render_question(q, idx) for idx, q in enumerate(qs)
    )

    esc_title = _html.escape(str(title))

    # The two substitutions below are safe: BOTH values are
    # daemon-generated hex strings (a view id and a write token), never
    # agent prose.  One pass, so a value that itself contained a
    # placeholder name cannot be re-substituted.
    _values = {
        "__VIEW_ID__": json.dumps(str(view_id)),
        "__TOKEN__": json.dumps(str(write_token)),
    }
    script = _SCRIPT_PLACEHOLDERS.sub(lambda m: _values[m.group(0)], _PAGE_SCRIPT)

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
        '<button id="commit-btn" disabled>Commit answers</button>\n'
        '<button id="notify-btn">Notify the creator</button>\n'
        '<div id="committed-state" hidden></div>\n'
        '<div id="error" class="error" hidden></div>\n'
        "</main>\n"
        f'<script nonce="{CSP_NONCE_PLACEHOLDER}">{script}</script>\n'
        "</body>\n"
        "</html>\n"
    )
    return html_doc


# Aliases for discoverability.
render_page = render_interactive_page
render = render_interactive_page
render_html = render_interactive_page
render_interactive_view = render_interactive_page
render_view = render_interactive_page


__all__ = [
    "CSP_NONCE_PLACEHOLDER",
    "render_interactive_page",
    "render_page",
    "render",
    "render_html",
    "render_interactive_view",
    "render_view",
]
