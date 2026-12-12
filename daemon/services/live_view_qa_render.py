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
<div id="error" class="error" style="display:none"></div>
<script>
(function() {{
  const VIEW_ID = {json.dumps(str(view_id))};
  const TOKEN = {json.dumps(str(write_token))};
  const BASE = "/views/public/interactive/" + VIEW_ID;
  async function loadState() {{
    try {{
      const r = await fetch(BASE + "/state", {{
        credentials: "omit",
        headers: {{ "X-View-Write-Token": TOKEN }}
      }});
      if (!r.ok) throw new Error("state failed");
      const data = await r.json();
      // update save states / can_commit
      const btn = document.getElementById("commit-btn");
      if (btn) btn.disabled = !data.can_commit;
    }} catch (e) {{
      const err = document.getElementById("error");
      if (err) {{ err.style.display = "block"; err.textContent = "Failed to load state"; }}
    }}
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
        if (!r.ok) throw new Error("commit failed");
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
  loadState();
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
