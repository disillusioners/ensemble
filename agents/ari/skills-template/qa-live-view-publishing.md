---
version: 1.0.0
category: execution
auto_load: false
---

# Q&A live-view publishing

Publish an interactive Q&A view with the `view_qa_*` tools. The daemon renders
the page from the typed questions you publish.

## THE RULE

**Never write HTML for a Q&A view — the Angular shell renders it.** Do not author
a page, do not paste markup, do not write a page into the reports root yourself.
Publish typed questions and the shell does the rendering.

Default renderer = shell; 'template' is retired for new publishes. Legacy
(template-era) views are no longer frozen: they CONVERT on read, on the views
origin, without minting a new token or view id (your link and passcode keep
working; no answer is lost). If a legacy page cannot be converted the viewer
sees a plain notice instead of the page. The shell page renders on the VIEWS
origin — on the live install `https://view.ensem.dev` — so when the returned
Public URL's host is not the views origin, replace the host before sharing
(keep path + `?passcode=`).

## When to use a Q&A view

Use a Q&A view when the user must ANSWER something before the work can go on:
a choice between options, a missing requirement, a plan confirmation, a
priority pick. One question set, one page, one URL, one passcode.

Do NOT use a Q&A view for a static report (write the report), for a status
update (report it), or for anything the user is not expected to answer.

## The typed question shape

Every question is one dict:

| key | value |
| --- | --- |
| `text` | the question itself — non-empty |
| `type` | `text`, `single` or `multi` |
| `required` | bool — a required question must be answered before the set can be committed |
| `options` | a non-empty list of strings for `single`/`multi`; null for `text` |
| `recommended` | one of the options (the suggested pick), or null |
| `detail` | optional raw markdown detail (<=20000 chars) |
| `detail_visibility` | `collapsed` (default) or `expanded` |
| `detail_short` | optional plain-text summary (<=280 chars) of the detail |

`detail_short` is an optional 1-3 line PLAIN-TEXT summary of the `detail`,
with no markdown. It must be <=280 characters and plain text only. It is
refused unless a non-blank `detail` is also supplied (it would otherwise be
silently inert). An absent key or an explicit null means "no value". When
omitted, the server derives a short excerpt from the detail. The page
renders it as the collapsed 3-line short detail.

`single` renders radio buttons, `multi` renders checkboxes, `text` renders a
free-text box. A `recommended` value outside the option set is refused.

## The verbs

- `view_qa_publish` — publish the view: path, title and the typed questions.
  Returns the public URL, the passcode, the view id and the question count.
- `view_qa_answers` — read the saved answers back: every question with its
  answer, the commit state and the required-answered counter.
- `view_qa_notify` — notify the creator that the view is ready or has changed.
- `view_qa_rotate_token` — rotate the write token; the page is re-rendered
  with the new token and the old token stops working.
  - A legacy view that has not converted yet is REFUSED for rotation:
    `legacy_view_rotation_frozen` (open it once on the views origin, let the
    idle gate pass, then rotate), `rotation_deferred_in_flight` (the page shows
    when conversion is pending; retry after the idle gate), or
    `rotation_target_unreadable`. A refused rotate changes nothing.
  - Legacy conversion can be turned off with the daemon setting
    `services.legacy_qa_template_conversion_enabled` (env
    `SERVICES_LEGACY_QA_TEMPLATE_CONVERSION_ENABLED`; default ON; OFF serves
    the plain notice instead of converting). Who may flip it: via the
    `settings` TOOL only ari + leader; via REST an operator session holding
    `settings:write`. `requires_restart` is a REPORTED flag, NOT enforcement
    — the PUT persists the DB override immediately, while the running
    conversion keeps the boot value until the daemon restarts
    (`applies_at: "next daemon restart"`).

## The flow

1. Publish the view with the typed questions (`view_qa_publish`).
2. Hand the user the public URL and the passcode — the public lane is
   passcode-gated.
3. The user answers ON THE PAGE: each answer is saved per question as it is
   changed, one answer at a time.
4. The user then commits the set — the commit button stays disabled until
   every required question is answered.
5. The write token gates the writes: the page carries the token and every save
   and the commit are refused without a valid token. If the token leaks,
   rotate it (`view_qa_rotate_token`) — the old token dies with the re-render.
6. Read the answers back with `view_qa_answers` and act on them.

## Consuming the answers

`view_qa_answers` returns one line per question — the ordinal, the question
text, the answer type, whether it was required, the answer value and when it
was saved — plus the commit state and the `required_answered/required_total`
counter. Act on what the page captured; do not ask the user again for what it
already answered.
