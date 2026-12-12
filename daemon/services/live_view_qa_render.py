"""Daemon-generated HTML for the interactive live-view (Q&A) page.

The agent supplies STRUCTURED QUESTIONS; this module turns them into the
interactive page (radio groups for ``single``, checkbox groups for
``multi``, text inputs for ``text``). Raw HTML passthrough is NOT used.
"""

from __future__ import annotations

import html as _html
import json
from typing import Any, Iterable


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


def render_interactive_page(*args: Any, **kwargs: Any) -> str:
    """Render the interactive Q&A page.

    Accepts (positionally or by keyword) ``view_id``, ``title``,
    ``questions`` and ``write_token`` (alias ``token``).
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

    # Build question blocks.
    blocks = []
    for idx, q in enumerate(qs):
        qid = _question_id(q, idx)
        qtext = _question_text(q)
        qtype = _question_type(q)
        required = bool(q.get("required", False))
        options = _question_options(q)
        recommended = _question_recommended(q)
        esc_text = _html.escape(qtext)
        esc_qid = _html.escape(qid)

        if qtype == "single":
            opts_html = ""
            for opt in (options or []):
                esc_opt = _html.escape(str(opt))
                checked = " checked" if (recommended is not None and opt == recommended) else ""
                rec_label = " (recommended)" if (recommended is not None and opt == recommended) else ""
                data_rec = ' data-recommended="true"' if (recommended is not None and opt == recommended) else ""
                opts_html += (
                    f'<label class="option"><input type="radio" '
                    f'name="q_{esc_qid}" value="{esc_opt}"{checked}{data_rec}> '
                    f'{esc_opt}{rec_label}</label>\n'
                )
            input_html = opts_html
        elif qtype == "multi":
            opts_html = ""
            for opt in (options or []):
                esc_opt = _html.escape(str(opt))
                checked = " checked" if (recommended is not None and opt == recommended) else ""
                rec_label = " (recommended)" if (recommended is not None and opt == recommended) else ""
                data_rec = ' data-recommended="true"' if (recommended is not None and opt == recommended) else ""
                opts_html += (
                    f'<label class="option"><input type="checkbox" '
                    f'name="q_{esc_qid}" value="{esc_opt}"{checked}{data_rec}> '
                    f'{esc_opt}{rec_label}</label>\n'
                )
            input_html = opts_html
        else:  # text
            input_html = (
                f'<input type="text" name="q_{esc_qid}" '
                f'id="q_{esc_qid}" class="text-input" '
                f'placeholder="Your answer">\n'
            )

        req_attr = "true" if required else "false"
        blocks.append(
            f'<div class="question" data-question-id="{esc_qid}" '
            f'data-required="{req_attr}" data-answer-type="{_html.escape(qtype)}">\n'
            f'  <p class="question-text">{esc_text}</p>\n'
            f'  <div class="options">{input_html}</div>\n'
            f'  <div class="save-state" data-save-state="unsaved">Not saved</div>\n'
            f'</div>\n'
        )

    questions_html = "\n".join(blocks)

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_html.escape(str(title))}</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 24px; }}
  .question {{ margin-bottom: 24px; padding: 16px; border: 1px solid #ddd; border-radius: 8px; }}
  .option {{ display: block; margin: 4px 0; }}
  .save-state {{ font-size: 12px; color: #666; margin-top: 8px; }}
  .save-state.saved {{ color: #1a7f37; }}
  button {{ padding: 10px 16px; margin-right: 8px; }}
</style>
</head>
<body>
<h1>{_html.escape(str(title))}</h1>
<div id="questions">
{questions_html}
</div>
<button id="commit-btn" disabled>Commit answers</button>
<button id="notify-btn">Notify the creator</button>
<div id="committed-state" style="display:none"></div>
<div id="error" class="error" style="display:none"></div>
<script>
(function() {{
  const VIEW_ID = {json.dumps(str(view_id))};
  const TOKEN = {json.dumps(str(write_token))};
  const BASE = "/views/public/interactive/" + VIEW_ID;

  function findQuestion(qid) {{
    const containers = document.querySelectorAll(".question");
    for (let i = 0; i < containers.length; i++) {{
      if (containers[i].getAttribute("data-question-id") === qid) return containers[i];
    }}
    return null;
  }}

  function setSaveState(container, state, text) {{
    const ss = container.querySelector("[data-save-state]");
    if (ss) {{
      ss.setAttribute("data-save-state", state);
      ss.textContent = text;
    }}
  }}

  function collectValue(container) {{
    const atype = container.getAttribute("data-answer-type");
    if (atype === "single") {{
      const inputs = container.querySelectorAll('input[type="radio"]');
      for (let i = 0; i < inputs.length; i++) {{
        if (inputs[i].checked) return inputs[i].value;
      }}
      return null;
    }}
    if (atype === "multi") {{
      const inputs = container.querySelectorAll('input[type="checkbox"]');
      const vals = [];
      for (let i = 0; i < inputs.length; i++) {{
        if (inputs[i].checked) vals.push(inputs[i].value);
      }}
      return vals;
    }}
    const inp = container.querySelector('input[type="text"]');
    return inp ? inp.value : "";
  }}

  function isEmpty(atype, value) {{
    if (atype === "text") {{
      return typeof value !== "string" || value.trim() === "";
    }}
    if (atype === "multi") {{
      return !Array.isArray(value) || value.length === 0;
    }}
    return false;
  }}

  function hydrateOne(q) {{
    const container = findQuestion(q.id);
    if (!container) return;
    const atype = q.answer_type || container.getAttribute("data-answer-type");
    const answer = (q && Object.prototype.hasOwnProperty.call(q, "answer")) ? q.answer : null;
    // pre-check radios/checkboxes, fill text inputs
    if (atype === "single" || atype === "multi") {{
      const inputs = container.querySelectorAll('input[type="radio"], input[type="checkbox"]');
      for (let i = 0; i < inputs.length; i++) {{
        const inp = inputs[i];
        if (Array.isArray(answer)) {{
          inp.checked = answer.indexOf(inp.value) !== -1;
        }} else {{
          inp.checked = (inp.value === answer);
        }}
      }}
    }} else {{
      const inp = container.querySelector('input[type="text"]');
      if (inp) inp.value = (answer == null ? "" : String(answer));
    }}
    const hasAnswer = !(answer === null || answer === undefined ||
      (Array.isArray(answer) && answer.length === 0) ||
      (typeof answer === "string" && answer === ""));
    if (hasAnswer) {{
      setSaveState(container, "saved", "Saved");
    }} else {{
      setSaveState(container, "unsaved", "Not saved");
    }}
  }}

  async function loadState() {{
    try {{
      const r = await fetch(BASE + "/state", {{
        credentials: "omit",
        headers: {{ "X-View-Write-Token": TOKEN }}
      }});
      if (!r.ok) throw new Error("state failed");
      const data = await r.json();
      const questions = (data && Array.isArray(data.questions)) ? data.questions : [];
      for (let i = 0; i < questions.length; i++) {{
        hydrateOne(questions[i]);
      }}
      const btn = document.getElementById("commit-btn");
      if (btn) btn.disabled = !data.can_commit;
    }} catch (e) {{
      const err = document.getElementById("error");
      if (err) {{ err.style.display = "block"; err.textContent = "Failed to load state"; }}
    }}
  }}

  async function saveAnswer(container) {{
    const qid = container.getAttribute("data-question-id");
    const atype = container.getAttribute("data-answer-type");
    const value = collectValue(container);
    if (isEmpty(atype, value)) {{
      setSaveState(container, "unsaved", "Not saved");
      return;
    }}
    try {{
      const r = await fetch(BASE + "/answer", {{
        method: "POST",
        credentials: "omit",
        headers: {{ "X-View-Write-Token": TOKEN, "Content-Type": "application/json" }},
        body: JSON.stringify({{ question_id: qid, value: value }})
      }});
      let data = {{}};
      try {{ data = await r.json(); }} catch (e) {{ data = {{}}; }}
      if (r.ok) {{
        setSaveState(container, "saved", "Saved");
        const btn = document.getElementById("commit-btn");
        if (btn && typeof data.can_commit !== "undefined") btn.disabled = !data.can_commit;
        await loadState();
        const btn2 = document.getElementById("commit-btn");
        if (btn2 && typeof data.can_commit !== "undefined") btn2.disabled = !data.can_commit;
      }} else {{
        let reason = (data && (data.reason || data.error)) || ("HTTP " + r.status);
        setSaveState(container, "error", "Not saved \u2014 " + reason);
      }}
    }} catch (e) {{
      setSaveState(container, "error", "Not saved \u2014 " + (e && e.message ? e.message : "error"));
    }}
  }}

  function wireQuestion(container) {{
    const atype = container.getAttribute("data-answer-type");
    if (atype === "single" || atype === "multi") {{
      const inputs = container.querySelectorAll('input[type="radio"], input[type="checkbox"]');
      for (let i = 0; i < inputs.length; i++) {{
        inputs[i].addEventListener("change", function() {{ saveAnswer(container); }});
      }}
    }} else {{
      const inp = container.querySelector('input[type="text"]');
      if (inp) inp.addEventListener("change", function() {{ saveAnswer(container); }});
    }}
  }}

  const containers = document.querySelectorAll(".question");
  for (let i = 0; i < containers.length; i++) {{
    wireQuestion(containers[i]);
  }}

  const commitBtn = document.getElementById("commit-btn");
  if (commitBtn) {{
    commitBtn.addEventListener("click", async function() {{
      try {{
        const r = await fetch(BASE + "/commit", {{
          method: "POST",
          credentials: "omit",
          headers: {{ "X-View-Write-Token": TOKEN }}
        }});
        let data = {{}};
        try {{ data = await r.json(); }} catch (e) {{ data = {{}}; }}
        const committed = document.getElementById("committed-state");
        const err = document.getElementById("error");
        if (r.ok) {{
          if (committed) {{ committed.style.display = "block"; committed.textContent = "Committed"; }}
          if (err) err.style.display = "none";
        }} else if (r.status === 409) {{
          const missing = (data && Array.isArray(data.missing_question_ids)) ? data.missing_question_ids : [];
          for (let i = 0; i < missing.length; i++) {{
            const c = findQuestion(missing[i]);
            if (c) setSaveState(c, "missing", "Missing");
          }}
          if (err) {{ err.style.display = "block"; err.textContent = "Missing required answers"; }}
        }} else {{
          if (err) {{ err.style.display = "block"; err.textContent = "Commit failed"; }}
        }}
      }} catch (e) {{
        const err = document.getElementById("error");
        if (err) {{ err.style.display = "block"; err.textContent = "Commit failed"; }}
      }}
    }});
  }}

  const notifyBtn = document.getElementById("notify-btn");
  if (notifyBtn) {{
    notifyBtn.addEventListener("click", async function() {{
      try {{
        const r = await fetch(BASE + "/notify", {{
          method: "POST",
          credentials: "omit",
          headers: {{ "X-View-Write-Token": TOKEN, "Content-Type": "application/json" }},
          body: JSON.stringify({{}})
        }});
        if (!r.ok) throw new Error("notify failed");
      }} catch (e) {{
        const err = document.getElementById("error");
        if (err) {{ err.style.display = "block"; err.textContent = "Notify failed"; }}
      }}
    }});
  }}

  const __loadPromise = loadState();
  if (typeof globalThis !== "undefined") globalThis.__LOAD_PROMISE = __loadPromise;
}})();
</script>
</body>
</html>
"""
    return html_doc


# Aliases for discoverability.
render_page = render_interactive_page
render = render_interactive_page
render_html = render_interactive_page
render_interactive_view = render_interactive_page
render_view = render_interactive_page


__all__ = [
    "render_interactive_page",
    "render_page",
    "render",
    "render_html",
    "render_interactive_view",
    "render_view",
]

