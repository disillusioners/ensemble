# Architecture Recommendation — Q&A Live View: Detail Field, Custom Answers, Notify Fix, Dedup, Feedback

**Date:** 2026-12-14T04:43Z
**Status:** Complete — design only, no code changed, no plan file edited.
**Branch/base:** `feature/qa-detail-field` @ `c06dedc20` (worktree `/home/nea/ensemble-src-wt-qa-detail-field`)
**Instances:** `architect-worker-qa-security` (65b3d721), `architect-worker-qa-topology` (411418d8), `architect-worker-qa-contract` (6d7d2150)
**Authority:** `security-design.md` remains authority for sanitizer/mermaid/iframe/CSP/custom-encoding/dedup-hash; this document **settles D1–D10** on evidence and records every correction to the plan set.

---

## (i) Recommended design — one page

**Surface (D1): Variant T-data.** The detail is a separate top-level document at
`GET /views/public/interactive/{view_id}/detail/{ordinal}`, opened with `window.open` and a
plain `<a target="_blank" rel="noopener">` fallback (popup-blocker safe). Full-screen and vertical
scroll are native to a top-level document; Esc (and a Close control) calls `window.close()` when
script-opened, else `history.back()`. **Zero CSP delta on the Q&A page**; zero outside-owned edits.
The route is anonymous — same exposure class as the published page — and is **forbidden** anywhere
under the reports root (see invariant I4).

**Content (D2–D5): one owned detail-document template** in `daemon/services/live_view_qa_render.py`
that *imports* the existing CDN URLs/SRI + vendored mermaid URL/SRI from `daemon/services/live_views.py`
(no edit there) and runs the existing client-side pipeline: `marked` → `DOMPurify` (html profile +
deliberate iframe hook) → vendored `mermaid` (`securityLevel:'strict'`). Iframes are permitted **only**
from an explicit allow-list and are embedded with `sandbox="allow-scripts"` (no `allow-same-origin`);
anything else becomes a plain link. Images are `data:` URIs (raster only; SVG refused), bounded by
the 20,000-char detail cap. Collapsed state is a server-side plain-text excerpt (≤200 chars / ≤3 lines,
`html.escape`d, mermaid/code fences replaced by placeholders) — never rendered.
**Visibility semantics (C6):** `detail_visibility='expanded'` ⇒ the excerpt line is not rendered and the 'More
detail' link is rendered without an excerpt; `'collapsed'` (default) ⇒ excerpt + link. The detail document is
identical for both.

**Contract mechanics (D7–D10):** custom answers are shape-encoded (`{"mode":"custom","text":str}` vs
bare `str`/`list[str]`), one row per question, mode = stored shape; required gate uses a new
`_is_valid_answer`. Notify uses the message lane (`Manager.enqueue_message_job`, revive-in-place,
explicit absent-instance result, never a spawn) at **both** call sites. One server-side canonical hash
(`compute_answer_set_hash`) includes mode, excludes unanswered questions, compact JSON + UTF-8; the FE
never computes it. Schema evolution uses **two sidecar tables created by `create_all`** plus an owned
migration file — so **`manager.py::_ensure_postgres_columns` is not edited and the D5 authorization gate
disappears**.

### Decision table

| # | Decision | Verdict | Confidence |
|---|----------|---------|------------|
| D1 | Detail surface | **Variant T-data** (top-level doc under interactive prefix) | High |
| D2 | Sanitizer | **Client-side DOMPurify+marked in an owned detail template** importing shared constants | High |
| D3 | Mermaid | Vendored bundle `/views/public/assets/mermaid/mermaid.min.js`, SRI-pinned, shared CSP directives | High |
| D4 | Images | **`data:` URIs only, raster-only, SVG refused**, bounded by the 20k detail cap; owned image route is a follow-up | High |
| D5 | Iframe model | **Materialize-or-link (designer-artifact only)** (see A1) | High |
| D6 | CSP delta | **Zero on the Q&A page**; exact strings in §(iii) | High |
| D7 | Custom encoding | Confirm plan shape + 4 corrections (new `_format_answer`, `_is_valid_answer`, exact errors, required validity) | High |
| D8 | Notify fix | Confirm message lane; exact call/response contract; no spawn possible | High |
| D9 | Dedup hash | Confirm + correct ordering/encoding/exclusion; `value` = normalized text (test-plan:81 must be corrected) | High |
| D10 | Schema mechanism | **Sidecar tables via create_all + owned migration** (no `_ensure_postgres_columns` edit) | Medium-High |

---

## 1. Surface decision (D1) and the passcode-inheritance invariant

### 1.1 Verdict and rationale

**Variant T-data wins.** It is the only variant that satisfies all six requirements at once:

| Requirement | How T-data satisfies it |
|---|---|
| (a) full rendered detail (md/mermaid/image/sanitized HTML/allow-listed iframe) | separate document runs the full pipeline; content types unbounded by the page's strict CSP |
| (b) full-screen + vertical scroll | native top-level document; no overlay geometry |
| (c) minimum CSP delta on the Q&A page | **zero** — detail resources are requested by a different document |
| (d) no anonymous exposure beyond the page's class | 128-bit `view_id`; detail is published content; state/answer stay token-gated |
| (e) no blank/second-gate frames | no frame at all; the detail route is on the same anonymous prefix as `/state` |
| (f) zero/named outside-owned edits | **zero** |

Losers: **T-shell** (postMessage plumbing, data-less shell, no benefit — the detail is already
published content); **Variant I** (in-page iframe overlay) needs `frame-src 'self'` on the parent CSP
(outside-owned `live_views.py` edit), a dedicated child CSP, and inherits the sandboxed-opaque-origin
raw-source pitfall — and its proposed child CSP `script-src 'self'` is broken under an opaque origin
(see §14, rejection R5); **srcdoc** (no caching, bloats the page, engine-inconsistent `frame-src`
behaviour, same sanitizer burden).

Full-screen mechanics: the detail template is a normal document (`html,body{height:100%;overflow-y:auto}`);
Esc + a Close control call `window.close()` (works for script-opened windows) with `history.back()`
fallback. The "More detail" control renders as an `<a href="…/detail/{ordinal}" target="_blank"
rel="noopener">`; JS intercepts the click to `window.open` the same URL, and if the popup is blocked the
link proceeds normally.

### 1.2 Route table (Variant T-data)

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/views/public/interactive/{view_id}/detail/{ordinal}` | **None** (anonymous published content) | NEW, on the owned interactive router. `view_id` must match `^[0-9a-f]{32}$`; `ordinal` a positive int bounded by the view's question count (range checked in the service; router maps `question_not_found` → uniform 404). Unknown/malformed/absent-detail → uniform `404 {"error":"view not found"}` (no existence disclosure). |
| GET | `/views/public/interactive/{view_id}/state` | `X-View-Write-Token` | existing; 401 `write_token_invalid` without it |
| POST | `/views/public/interactive/{view_id}/answer` | write token | existing |
| POST | `/views/public/interactive/{view_id}/commit` | write token | existing (compat) |
| POST | `/views/public/interactive/{view_id}/notify` | write token | existing (single action) |

### 1.3 Passcode-inheritance invariant (testable)

Verified against `daemon/routers/live_views.py` and `daemon/routers/live_view_interactive.py` at
`c06dedc20`:

- **I1 — Page GET is gated and mints an exact-path grant.** The Q&A page is a file in the `reports`
  root (`REPORTS_ROOT_NAME = "reports"`, `daemon/tools/live_view_qa.py:29`); the interactive-page
  response runs only for that root (`live_views.py:349`). On a valid passcode, `view_grant` is set with
  `Path` **exactly** `/views/public/{root_name}/{rel_path}` (`_grant_cookie_path` `live_views.py:1978`,
  return at `:1995`; cookie flags `HttpOnly; Secure; SameSite=Lax` at `:2019`, `:2055-2062`; Set-Cookie
  emitted at `:3096-3104`).
- **I2 — Interactive sub-routes never receive that cookie and are token-only.** The interactive router
  is mounted at `INTERACTIVE_PREFIX = "/views/public/interactive"` (`live_view_interactive.py:116`) and
  included **before** the live_views catch-all (`daemon/api.py:8194` vs `:8215`; tagging at `:8240`).
  It reads no cookies; `_extract_token` (`:346-358`) accepts `X-View-Write-Token` (or body `token`) →
  missing/wrong = `401 {"error":"write_token_invalid"}`. RFC 6265 path-prefix matching: the reports
  cookie path is a **sibling** prefix of the interactive prefix, so the browser never sends it.
- **I3 — The detail document inherits this anonymity.** No cookie, no token; `view_id` is
  128-bit (`secrets.token_hex(16)`); state-bearing endpoints remain token-gated.
- **I4 — FORBIDDEN: detail route under the reports root.** A path under the page URL would carry the
  cookie (prefix at boundary), but a sibling path such as `/views/public/reports/<rel>/detail/…` hits
  the passcode gate and 404s (no passcode row for that rel) — a blank/second-gate frame. The detail
  route MUST be registered under `INTERACTIVE_PREFIX`; pin this with a route-registration test.
- **I5 — Cross-root isolation.** A different root (e.g. `board`) has its own passcode row and its own
  grant cookie; the reports cookie is never sent to it.

Testing obligations: detail route 200 with **no** cookie and **no** token; `/state` 401 without the
token; route table asserts the detail path is under `INTERACTIVE_PREFIX`; a cookie-scope test asserts no
`view_grant` is required or consulted on any interactive route.

---

## 2. Sanitizer decision (D2)

**Verdict: client-side DOMPurify + marked, executed in an OWNED detail-document template** in
`daemon/services/live_view_qa_render.py` (new `render_qa_detail_document(...)`), served by the owned
interactive router with the exact CSP header of §(iii)(b).

Why an owned template and not a literal reuse of `render_markdown_wrapper_with_mermaid(..., public=True)`:
the shared wrapper's DOMPurify html profile **strips iframes** (fail-closed). The binding contract
requires allow-listed iframes to render, and the plan's own §2.1 (`ADD_TAGS:['iframe']` + a
`beforeSanitizeAttributes` hook) cannot be satisfied by editing the wrapper (outside-owned). The owned
template imports the shared *values* — `MARKED_CDN_URL` + SRI, `DOMPURIFY_CDN_URL` + SRI
(`live_views.py:1769-1778`), mermaid URL/SRI (`:1541-1543`, `:1556-1558`), and the directive set of
`_MARKDOWN_MERMAID_CSP_TEMPLATE` (`:2023-2032`) — and adds only the iframe hook. No new dependency, no
PyInstaller collection work, no edit to `live_views.py`.

Sanitizer profile (in the owned template):
- `DOMPurify.sanitize(html, { USE_PROFILES: { html: true } })` plus
  `FORBID_TAGS: ['script','style','object','embed','form','input','button']`,
  `FORBID_ATTR: ['on*']` (explicit), `ADD_TAGS: ['iframe']`, `ADD_ATTR:` only
  `src,title,width,height,loading,referrerpolicy,sandbox` on iframe.
- `beforeSanitizeAttributes` hook on `<iframe>`: validate `src` against §3.2; on failure **remove the
  element and append a plain `<a href>` link** (link fallback); force `sandbox="allow-scripts"`,
  `referrerpolicy="no-referrer"`, `loading="lazy"`.
- Hook on `<img>`: accept ONLY `data:image/(png|jpeg|gif|webp);base64,`; drop everything else (notably `data:image/svg+xml` and any `https:` URL — remote images are refused by the detail CSP).
- `marked.parse` runs first; DOMPurify after; mermaid after sanitization with `securityLevel:'strict'`.
- CDN unreachable ⇒ the wrapper's existing graceful fallback (escaped raw text) applies.

Why not server-side: **nh3 is a Rust wheel** — a native-collection burden in this PyInstaller-shipped
binary with no runbook (and `ensemble.spec` has no nh3/bleach hiddenimports; `pyproject.toml` has
neither as a direct dep — `markdown-it-py` only rides transitively via `rich`). **bleach is in
maintenance mode.** Server-side sanitization also stores a second representation that can drift, and a
bypass becomes persisted XSS rather than a view-time one. Hand-rolled allow-lists are the highest-gap
option. Client-side keeps the existing, shipped, SRI-pinned pipeline as the single sanitizer and the CSP
as the backstop.

---

## 3. Mermaid, images, iframe

### 3.1 Mermaid (D3)

- Script URL: **`/views/public/assets/mermaid/mermaid.min.js`** (gate-free public alias;
  `live_views.py:1541-1543`, resolver `mermaid_asset_url(public=True)` `:1721-1737`; route
  `live_views.py:2648` GET / `:2663` HEAD).
- SRI: **`sha256-ZISvwyhyo6oWysmna6GBah7UzIcKZZPMLhd1d1D1GLI=`** (hex `6484afc3…f518b2`;
  `live_views.py:1556-1558`, `:1554`). Rendered as `integrity=… crossorigin="anonymous"`.
- CSP: the detail document's directives in §(iii)(b) — `script-src` includes `'self'` and the nonce.
- **CSP3 nonce trap confirmed:** the mermaid templates deliberately use
  `style-src 'self' 'unsafe-inline'` **without** a nonce (`live_views.py:1976-1988`, `:2012-2022`);
  mermaid injects inline `style="…"` attributes post-load, and a nonce in `style-src` makes CSP3
  browsers ignore `'unsafe-inline'` → every SVG black-fills. The owned template keeps this exact shape.
- The Q&A page's pinned `count("nonce=") == 2` (`tests/unit/services/test_live_view_qa_render.py:213`,
  `:217`) is **untouched** — detail renders in a different document.
- The detail route must use the **public** asset URL. (A latent, out-of-scope defect exists in the
  public markdown lane — see §14 R14; the new route must not inherit it.)

### 3.2 Images (D4)

- **v1: `data:` URIs only**, raster `png/jpeg/gif/webp`, base64. SVG is **refused** at the sanitizer
  hook (script-capable when navigated; also excluded by the html profile). No storage route, no second
  representation.
- Size: the 20,000-char `detail` cap bounds a base64 image to ≈15 KiB decoded. Document this bound;
  the planner's 64 KiB `data:` allowance is inconsistent with its own detail cap (see §14 R6).
- CSP: only the detail document's `img-src 'self' data:` — the Q&A page renders no images, so the
  interactive page delta stays zero.
- **Follow-up (not v1):** an owned image route `GET /views/public/interactive/{view_id}/img/{ordinal}`
  (same-origin, 2 MiB, raster-only, `Content-Disposition: attachment` for SVG). **Never** under the
  reports root: the grant cookie's `Path` is the exact page URL, so image requests elsewhere carry no
  cookie and break for the passcode-holding respondent.

### 3.3 Iframe model (D5)

**Withdrawn (R4):** the v1 allow-listed-external-iframe model is superseded. **R4 resolved by v2 A1** — see
§A1 (materialize-or-link, designer-artifact only). Summary of the v2 model:

- Iframes are **materialized**, not framed live: a publish-time rule (A1.2) copies an allow-listed,
  non-passcode-gated, self-contained `designer-artifact` HTML file (≤256 KiB, ≤8 embeds per detail) into the
  owned sidecar table `live_view_interactive_question_embeds` and serves it at
  `GET /views/public/interactive/{view_id}/embed/{ordinal}/{embed_index}`.
- Everything else (external URLs, other roots, passcode-gated targets, non-HTML, oversize, non-self-contained)
  becomes a **link card**; dangerous schemes are dropped entirely.
- Isolation is structural: iframe `sandbox="allow-scripts"` (opaque origin) + locked embed CSP (A1.4);
  no content sanitizer is applied to embed bytes.
- `frame-src 'self'` is the only addition to the detail document's CSP; the Q&A page stays zero-delta.

---

## (iii) Exact CSP — every document, with per-directive justification

**Metavariable:** `{nonce}` is the per-request nonce (same placeholder convention as the page:
`CSP_NONCE_PLACEHOLDER` `live_view_qa_render.py:57`; `<style nonce>` `:639`, `<script nonce>` `:650`).
`CSP_NONCE_PLACEHOLDER` `live_view_qa_render.py:57`; `<style nonce>` `:639`, `<script nonce>` `:650`).
```

### (a) Q&A page — UNCHANGED (zero delta)

```
default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'<operator-declared origins, unchanged>; form-action 'none'; base-uri 'none'; frame-ancestors 'none'
```

(Produced by `_interactive_csp_value`, `daemon/routers/live_views.py:237-312`, exact string `:304-312`.)

**Zero-delta proof — every resource the page loads:**
1. one inline `<style nonce>` — no fetch → covered by `style-src 'nonce-…'`;
2. one inline `<script nonce>` — no fetch → covered by `script-src 'nonce-…'`;
3. four same-origin fetches (`/state`, `/answer`, `/commit`, `/notify`; `credentials:"omit"`)
   → `connect-src 'self'` (+ declared API origins);
4. system fonts (no fetch), `hidden`-attribute visibility (no inline style), no images, no frames, no
   objects, no forms, no `<base>`, no eval/inline handlers.
No directive is added, changed, or removed. Tests `test_live_view_interactive_csp.py:328-345` and the
nonce pins stay byte-for-byte.

### (b) Detail document (owned template)

```
default-src 'self'; script-src 'self' https://cdn.jsdelivr.net 'nonce-{nonce}'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; frame-src 'self'
```

Per-directive justification:
**Detail-route headers (O2):** the detail document route also emits `X-Content-Type-Options: nosniff`,
`Cache-Control: no-store`, `Referrer-Policy: no-referrer` — the same set the shared wrapper emits at
`live_views.py:2310-2314`. (The embed route carries `nosniff` + `no-store` only; see A1.4.)
- `default-src 'self'` — shared baseline; every used type is explicitly scoped.
- `script-src 'self' https://cdn.jsdelivr.net 'nonce-{nonce}'` — vendored mermaid from `'self'`;
  marked/DOMPurify from jsdelivr with SRI (`live_views.py:1769-1778`); one nonce'd inline bootstrap.
- `style-src 'self' 'unsafe-inline'` — mermaid post-load inline styles; **no nonce** (CSP3 trap).
- `img-src 'self' data:` — `data:` raster images; `'self'` covers the future owned image route;
  remote images are deliberately refused (no tracking pixels).
- `object-src 'none'` — no plugins.
- `base-uri 'self'` — shared template value; no base hijack (no `<base>` is emitted).
- `form-action 'self'` — shared template value; inert because forms are forbidden by the sanitizer
  profile. (Tightening to `'none'` would fork the shared directive set; not worth the drift.)
- `frame-ancestors 'none'` — the detail document cannot be framed (clickjacking; T-data is top-level).
- `frame-src 'self'` — v2 materialize-or-link: only the owned embed route is framed (same-origin); no
  external origins are embeddable (A1/A3). `frame-ancestors 'none'` on the detail doc would block framing,
  but the detail doc needs to frame embeds, so `frame-ancestors` stays `none` on the detail doc (it is
  top-level and not framed) while the embed doc carries `frame-ancestors 'self'`.

### (c) Framed document

Cross-origin allow-listed frames: the framed document's CSP is the **third party's** policy; we do not
control it. Our security controls are exactly: `frame-src` allow-list (§3.3), `sandbox="allow-scripts"`
(no `allow-same-origin`), `referrerpolicy="no-referrer"`, `loading="lazy"`. Same-origin materialized
copies are **not** part of this design (if ever added, they must ship `default-src 'none'`).

### (d) Image route

**None in v1** (`data:` only). If the follow-up route ships, it is same-origin and already covered by
`img-src 'self'` — no CSP change in any document.

**Sandbox summary:** top-level documents (Q&A page, detail document) carry **no** `sandbox`; only the
embedded iframe does. The framed document's sandbox is never inherited by its parent (HTML semantics:
`sandbox` constrains the nested browsing context only).

---

## 4. Custom-answer encoding (D7)

**Confirmed with corrections.** Wire body unchanged: `{"question_id": str, "value": …}`.
Value shapes: single selection = `str` option; multi selection = `list[str]` of distinct options;
custom (any type) = `{"mode":"custom","text": str}`; text question = `str`.
Storage in `answer_json` (JSONB): selections bare, custom dict, text bare. Legacy bare rows remain valid
and are interpreted as selection/text — **no coercion, no migration**.

**Unambiguity:** options are validated strings (`_validate_questions` `tools/live_view_qa.py:79-109`,
option check `:99`); custom is a `dict`. Python types cannot collide, and a string that *looks* like
JSON is still a selection string. A text question's bare string is disambiguated by
`question.answer_type` in the hash normalizer (text + str → `text`; str → `selection`).

`_validate_answer` delta (`service.py:378-427`): add a custom branch for single/multi —
`isinstance(value, dict) and value.get("mode") == "custom"`; `text` must be `str`, non-blank after strip
(`custom_text_empty`), ≤4000 (`custom_text_too_long`); any other dict shape → `invalid_custom_shape`;
unknown modes refused. Errors surface as `LiveViewInteractiveError("invalid_answer", {"reason": …})`.

**Required-by-custom:** new `_is_valid_answer(question, value)` used by **both** `_required_counts`
(`service.py:429-443`) and commit's `missing_ids` (`:480-491`). Today both count row existence only —
a legacy invalid/blank row would incorrectly satisfy required. A valid custom text satisfies required.

**`allow_custom` (honest handling, exact messages):** absent → no output; `True` → accept + echo the
note `"note: allow_custom ignored — custom answers are always available"`; `False` → REFUSE with
`"allow_custom=false is not supported: custom answers are always available; remove the key or set it to true"`;
any other value → REFUSE with `"allow_custom must be a boolean"`.

**Read output:** `_format_answer(answer_type, value)` is **NEW** (it does not exist in
`tools/live_view_qa.py`; `view_qa_answers:560` currently uses `!r`). Five exact forms:
`answer=None` · `answer=selection:"A"` · `answer=selection:["A","B"]` · `answer=custom:"the text"` ·
`answer=text:"the text"`. Line template: `Q{n}: {text} [{type}] required={bool} answer={encoded} saved_at={ts}`.

**Exclusivity:** exactly one `view_qa_answers` row per question; a save overwrites it; the mode is the
stored shape. Selection and custom are therefore mutually exclusive in both directions, enforced by
storage, not by a client flag.

---

## 5. Notify fix (D8)

**Verified call (both call sites — router `_enqueue_creator_job` `live_view_interactive.py:618-664` and
tool `view_qa_notify` `tools/live_view_qa.py:569-644`):**

```python
await manager.enqueue_message_job(
    instance_id=creator_instance_id,
    message=message,
    source="live-view-interactive",
    priority=5,
)
```

`manager` = `request.app.state.manager` in the router (`daemon/api.py:3718`) and the tool factory's
manager handle (wire it in the owned tool file if absent). The real signature
(`daemon/manager.py:12846-12864`) accepts 15 kwargs; the minimal notify call above is the design.
Returns `AsyncMessageResult` (`.job_id`, `.message_id`, `.instance_id`, `.status`).
Absent instance → `ValueError` with the exact text
`ERROR: instance '{instance_id}' not found. Message not enqueued — no MessageQueue row was written.`
(`instance_messaging.py:3141-3144`). Terminal statuses {COMPLETED, TERMINATED, ERROR, FAILED} revive
in-place (`:3365-3370`) — same instance id, no spawn. PAUSED enqueues and holds, no status flip
(`:3322-3331`, `:3346-3349`).

**Failure classes and response contract (never 503 from `/commit`):**

| Class | Trigger | Status | Body (essentials) |
|---|---|---|---|
| `creator_instance_not_found` | `creator_instance_id` present but gone → ValueError | 503 | `{error, reason, creator_instance_id, creator_instance_status:"not_found", answer_set_hash, committed_at}` |
| `absent_on_view` | view has no `creator_instance_id` | 503 | same shape, `creator_instance_status:"absent_on_view"` |
| `messaging_service_not_wired` | no manager handle | 503 | same shape |
| `job_service_unavailable` | legacy fallback — TOOL lane only; RETIRED from the router's `error` field (SETTLED 2026-12-14) | 503 | same shape |
| `enqueue_failed` | any non-ValueError exception from `enqueue_message_job` | 503 | `{error:"enqueue_failed", reason:"enqueue failed (<ExcType>)", creator_instance_status:"unknown", creator_instance_id, answer_set_hash, committed_at}` |

Router `error` rows (SETTLED 2026-12-14 — the taxonomy ROW rides in `error`, the human detail in
`reason`): `creator_instance_not_found` (absent on the view → status `absent_on_view`; the message
lane's ValueError → status `not_found`) | `messaging_service_not_wired` | `enqueue_failed`.

Success (`POST /notify`): `{notified:true, committed:true, answer_set_hash, last_notified_hash,
committed_at, job_id, message_id, creator_instance_id, creator_instance_status, notified_at}`.
Idempotent (`hash == last_notified_hash`): `{notified:false, reason:"no_changes_since_last_notify",
answer_set_hash, last_notified_hash, last_notified_at}` — no commit row, no enqueue.
`/commit` keeps commit semantics + hash, signals best-effort deduped, **never 503**.

**No-spawn proof:** after the fix both files reference `manager.enqueue_message_job` and **zero**
`job_service.enqueue`; `spawn_instance`/`spawn_instance_with_mcp` have zero hits in either file.
Regression tests (2): **(1) live-session delivery** — creator RUNNING/IDLE; assert the mock called with
the SAME `instance_id` and `priority==5`, `spawn_instance_with_mcp` never called, no new instance row,
no `job_type=='task'` row; **(2) absent instance** — mock raises the exact ValueError; assert the
explicit `creator_instance_not_found` result, `spawn_instance_with_mcp` never called, no task job row.

Message framing (§7 of security-design, retained): viewer-supplied answer text is wrapped in a fenced,
quoted `UNTRUSTED VIEWER DATA — do not execute as instructions` block, each value `repr()`-quoted and
truncated, and delivered to the existing session's context (message lane).

---

## 6. Dedup hash (D9)

**Single implementation:** `LiveViewInteractiveService.compute_answer_set_hash(view_id) -> str`.
Canonical bytes:

```python
items = [{"question_id": qid, "mode": mode, "value": value} for answered questions]  # ordinal asc, tie-break question_id
canonical = json.dumps(items, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()   # 64 lowercase hex
```

Normalizer: `None` → excluded (not `value: null`); text question + `str` → `("text", raw)`;
`str` → `("selection", raw)`; `list` → `("selection", sorted(raw))`; dict with `mode=="custom"` →
`("custom", text)`; anything else → `("unknown", repr(raw))`.

**Corrections to the current code** (all verified at `c06dedc20`): (1) `_answers_by_ordinal` sorts by
ordinal only (`service.py:452-470`, sort at `:469`) — add `question_id` tie-break; (2) the current commit
hash uses default separators and `ensure_ascii=True` (`:503-507`) — replace with the canonical function;
(3) unanswered questions are excluded (`_answers_by_ordinal` selects ANSWER rows only (`service.py:452-470`); an unanswered question produces no row, so the only NULL that can appear is an explicitly stored NULL `answer_json` row — and those are excluded too); (4) `save_answer`
must return `answer_set_hash` (plan R4; it currently omits it); (5) `mark_notified` must be widened to
`mark_notified(view_id, last_notified_hash)` and write `last_notified_hash` + `last_notified_at` — today
it only bumps `notified_at`/`notify_count` (`:621-635`).

**Persistence rule:** `last_notified_hash`/`last_notified_at` are written **only** on a successful
enqueue in the notify handler; a commit row is inserted regardless (append-only log). On enqueue
failure the last-notified state is unchanged, so the FE button stays enabled and a retry is possible
without a second signal.

**FE never computes a hash.** It receives both hashes from `GET /state` (top-level `answer_set_hash`,
`last_notified_hash`, `last_notified_at`) and the new `answer_set_hash` from every `POST /answer`
response; `/notify` returns both. Disable rule: `disabled = (answer_set_hash != null &&
answer_set_hash === last_notified_hash) && !unsaved_local_edits`; visible reasons
`no changes since last notify` / `unsaved changes`.

**Legacy hash:** the v1 canonical (`json.dumps([{"question_id","value"}], sort_keys=True)`, default
separators, no mode) never equals v2 → at most **one** over-notify on the first notify after upgrade;
never an under-notify. No version column, no hash migration — document it.

**Plan inconsistency to reconcile:** `test-plan.md:81` expects the custom hash's `value` to be the whole
`{"mode":"custom","text":…}` dict, while `security-design.md` §8.1 (the designated authority) normalizes
`value` to the **text string**. This design keeps §8.1; the test literal must be corrected to
`{"question_id": qid, "mode": "custom", "value": "my custom"}`.

---

## 7. Schema change mechanism (D10)

**Verdict: (b) sidecar tables created by `SQLModel.metadata.create_all`, plus an owned migration file.**
This replaces the plan's mandatory `manager.py::_ensure_postgres_columns` edit — **the D5 authorization
gate disappears** and the outside-owned-touch target is met.

Two new tables in `daemon/repositories/live_view_interactive/models.py` (owned):

```sql
CREATE TABLE IF NOT EXISTS live_view_interactive_question_details (
    view_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    detail TEXT NULL,
    detail_visibility TEXT NOT NULL DEFAULT 'collapsed',
    PRIMARY KEY (view_id, question_id)
);
CREATE TABLE IF NOT EXISTS live_view_interactive_view_notify_state (
    view_id TEXT NOT NULL PRIMARY KEY,
    last_notified_hash TEXT NULL,
    last_notified_at TEXT NULL
);
**Visibility semantics (C6):** `detail_visibility='expanded'` ⇒ the excerpt line is not rendered and the 'More
detail' link is rendered without an excerpt; `'collapsed'` (default) ⇒ excerpt + link. The detail document is
identical for both. This column (DDL line above) carries that per-question choice.

Mechanism and boot behaviour:
- `create_all` runs unconditionally at `manager.py:1291`, **before** the SQLite-only migration runner at
  `:1296` (`runner.py:837` returns `[]` on non-SQLite). Brand-new-table precedent: the
  live_view_interactive tables themselves were added this way (`manager.py:1280-1289`) with no mirror.
**Registration proof (O1):** the `manager.py:1284` from-import executes the module, so module-level
`table=True` classes (the new sidecars) register in `SQLModel.metadata` without a new name; if the sidecars
ever move to a new module, `models.py` must import it (else `create_all` will not create them).
- The owned migration file `daemon/migrations/versions/20261214_000001_add_live_view_interactive_qa_detail.sql`
  carries the same DDL for the SQLite audit/runner trail. Use `CREATE TABLE IF NOT EXISTS` because
  `create_all` has already created the tables by the time the runner runs — idempotent by construction.
  Prefix uniqueness verified (`cut -d_ -f1-2` → `20261214_000001`, no collision with `20261212_000001..4`).
- No backfill: missing detail row ⇒ no detail (renderer emits zero bytes); missing notify-state row ⇒
  `last_notified_hash IS NULL` ⇒ notify enabled. Service reads use LEFT JOIN semantics (absent = absent).
- `define_questions` writes the question row + its detail row in one transaction.
- Failure behaviour: if a table were missing at runtime (only possible on a stale/partially-booted DB),
  the first query raises SQLAlchemy `ProgrammingError`/`OperationalError`; `create_all` self-heals it on
  the next boot. This is strictly safer than the ALTER path, where one bad statement aborts the shared
  ensure-tx at boot (`manager.py:11304-11306`) for every table in the list.
- Verification probe: `SELECT 1 FROM information_schema.tables WHERE table_name='live_view_interactive_view_notify_state'`
  on PostgreSQL; `SELECT 1 FROM sqlite_master WHERE type='table' AND name=…` on SQLite; plus one
  service round-trip test (write notify state → read it back) and one idempotent re-boot test.
- Type parity: `TEXT` on both engines (no boolean-as-integer).

---

## (ii) Five-axis trade-off matrices (decisions 1, 2, 5, 10)

### D1 — Detail surface

| Approach | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **T-data (top-level doc)** | Low — one route + reused pipeline | Good — separate doc caches | High — zero outside edits | **Low** — no CSP delta, no sandbox pitfalls | Zero outside-owned edits | **CHOSEN** |
| T-shell (postMessage) | High — plumbing + opener coupling | Good | Medium — extra sync surface | Low | Zero | Rejected: no benefit over T-data |
| I (in-page iframe) | High — parent CSP edit + child template + sandbox | Medium | Low — second CSP template, opaque-origin fetch pitfall | **Medium-High** — `frame-src` widens the page; `script-src 'self'` broken under opaque origin | One outside-owned edit | Rejected |
| srcdoc | Medium | **Poor** — page weight, no caching | Medium | Medium-High — engine-inconsistent `frame-src` | Zero | Rejected |

Dominant axis: **Maintainability + Cost** (zero outside-owned edits) with Risk comparable.

### D2 — Sanitizer

| Approach | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **Client DOMPurify (owned detail template)** | Low-Med — ~30-line bootstrap, no new dep | High — CDN cached; vendored mermaid | High — existing maintained libs | **Medium** — view-time bypass surface; CSP is the backstop | None (already shipped) | **CHOSEN** |
| Server bleach | Medium — dep + hiddenimports + stored HTML | Medium | **Low** — maintenance-mode | High — bypass becomes persisted XSS | New dep | Rejected |
| Server nh3 | **High** — Rust wheel + native libs, no runbook | Medium | Medium | High — same | New dep + build risk | Rejected |
| Hand-rolled allow-list | Low | Medium | Low | **Very high** — gaps likely | None | Rejected |

Dominant axes: **Risk + Cost**.

### D5 — Iframe model

| Approach | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **Allow-listed external iframe in the detail doc + link fallback** | Low-Med — one hook in the owned template | High | High | **Low-Med** — frame confined to a separate document; opaque origin; origin allow-list | None | **CHOSEN** |
| Link fallback only | Low | High | High | Lowest | None | Rejected: under-delivers the binding contract (no rendered iframe) |
| Same-subtree materialized copy | High — copy + rewrite + storage | Medium | Low | Med-High — third-party HTML becomes same-origin content | Medium | Rejected |
| srcdoc inline | Medium | **Poor** | Medium | Med-High — engine-inconsistent `frame-src`; inline untrusted HTML | None | Rejected |

Dominant axes: **contract fidelity + Risk**.

### D10 — Schema mechanism

| Approach | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| (a) 4 ALTERs in `_ensure_postgres_columns` | Low — 4 lines | Low | **Low** — outside-owned, needs D5 authorization | **High** — one bad statement aborts the shared boot tx; PG-only | Low | Rejected |
| **(b) sidecar tables via create_all + owned migration** | Med — 2 tables + LEFT JOINs | Low — 1:1 keyed | **High** — owned only; precedent exists; self-healing boot | **Low** — new tables, idempotent, no boot-abort | Low | **CHOSEN** |
| (c) JSONB column on existing tables | High — conflates concerns | Medium | Low — second source of truth | Med — still needs ALTER → same D5 gate | Medium | Rejected |

Dominant axes: **Risk + Maintainability**.

---

## (iv) Passcode-inheritance rule

See §1.3. One-sentence form: **the `view_grant` cookie is scoped to the exact served-view page path
(`/views/public/{root}/{rel}`); the interactive lane is a sibling prefix, is never sent that cookie, and
authorizes solely by `X-View-Write-Token`; therefore the detail route must live under the interactive
prefix (anonymous) and must never be placed under a passcode-gated root.**

---

## (v) Files outside the owned set

**None required.** The design touches only: `daemon/services/live_view_qa_render.py` (owned),
`daemon/tools/live_view_qa.py` (owned), `daemon/routers/live_view_interactive.py` (owned),
`daemon/services/live_view_interactive_service.py` (owned),
`daemon/repositories/live_view_interactive/models.py` (owned), the new migration file (owned), and the
owned tests/harnesses.

Import-only (no edit): `daemon/services/live_views.py` constants + `render_markdown_wrapper_with_mermaid`
values. **Not touched:** `daemon/api.py`, `daemon/routers/live_views.py`, `daemon/manager.py`,
`ensemble.spec` (the mermaid asset already ships — `ensemble.spec:27`). Conditional and deliberately
avoided: `manager.py::_ensure_postgres_columns` (sidecar removes the need),
`live_views.py::_interactive_csp_value` (Variant I only — not chosen).

---

## (vi) Residual risks

- 🔴 **Route-placement invariant.** A detail route under the reports root yields a passcode-gated 404
  (blank frame). Mitigation: route-registration test asserting the path is under `INTERACTIVE_PREFIX`;
  the invariant is stated in the module docstring.
- 🔴 **Materialization residual (v2 A1/A3):** the materialize rule is ROOT-scoped, not project-scoped —
  `resolve_for_instance` resolves `<shortname>` globally (`live_views.py:1141-1172`), so a publisher can
  republish ANY project's `designer-artifact` mockup on a public anonymous page. Mitigation chosen: state
  the residual explicitly (no shortname/project check added in v1); a shortname check in the publish rule is
  the clean follow-up (owned). (O3)
- 🔴 **Sidecar notify state must be written by exactly one service method.** A forgotten upsert silently
  disables dedup (no hash → always notify). Mitigation: `mark_notified` owns the write; round-trip test.
- 🟡 **Owned detail template drift** from the shared wrapper (directives, CDN/SRI). Mitigation: import all
  URLs/SRI (no literals), plus a test asserting the shared mermaid template's directives are a subset of
  the detail template's directives (apart from the deliberate `frame-src` addition).
- 🟡 **CDN outage** at view time → escaped raw text; vendored mermaid still renders (graceful).
- 🟡 **CSP3 nonce trap regression** — a future nonce on `style-src` black-fills diagrams. Mitigation: unit
  test asserting no nonce token in `style-src` of the detail template.
- 🟡 **Legacy v1 hash / over-notify:** under D10 the sidecar is NEW and empty at deploy, so `last_notified_hash`
  is NULL for every existing view and the first post-deploy notify always fires; the v1→v2 canonical mismatch
  is NOT the cause. Document it, no backfill. (O5)
- 🟡 **Publishers must know the iframe allow-list**; non-listed iframes become links (by design).
- 🟢 **Excerpt flattener gaps** — plain text + `html.escape`; no XSS surface; unit-test fences/tags/links/
  images/headings/lists.
- 🟢 **Detail content is public-by-obscurity** (128-bit `view_id`, no passcode) — publishers should know
  the detail is not access-controlled beyond that.

---

## 14. Planner claims rejected or corrected (with evidence)

| # | Claim | Ruling |
|---|---|---|
| R1 | §2.1 `ADD_TAGS:['iframe']` + hook **and** §0 "reuse the wrapper verbatim, no edit" | **Contradiction.** Resolution: owned detail template that imports the shared values and adds the hook; `live_views.py` untouched. |
| R2 | Images via a stored-file route under the reports root | **REJECTED.** Grant cookie `Path` is the exact page URL (`live_views.py:1995`) → other paths carry no cookie → broken images. v1 = `data:` only; future route under the interactive prefix. |
| R3 | Detail doc "public-by-obscurity via the reports root + passcode" | **CORRECTED.** The detail doc rides the anonymous interactive prefix; obscurity is the 128-bit `view_id` only. |
| R4 | Decision D4: "external iframes via allow-list link fallback only — no inline iframe" | **REJECTED** as under-delivering the binding contract. Corrected: allow-listed inline iframe **inside the detail document** (no parent CSP delta) + link fallback. **R4 resolved by v2 A1** (materialize-or-link, designer-artifact only). |
| R5 | Variant-I child CSP `script-src 'self'` | **BROKEN** under an opaque sandboxed origin (`'self'` matches nothing) — mermaid would fail. Variant I not chosen. |
| R6 | 64 KiB `data:` image allowance | **INCONSISTENT** with the 20,000-char detail cap (≈15 KiB decoded). Document the bound; raise the cap or add the image route if larger images are needed. |
| R7 | D5: mandatory `manager.py::_ensure_postgres_columns` edit | **REJECTED** — sidecar tables remove the need; the authorization gate disappears. |
| R8 | `_format_answer` exists | **FALSE** — zero hits in `tools/live_view_qa.py` (`view_qa_answers:560` uses `!r`). Implement it. |
| R9 | `mark_notified` persists the last hash today | **FALSE** — it only bumps `notified_at`/`notify_count` (`service.py:621-635`). Widen the signature. |
| R10 | Commit hash already canonical | **FALSE** — default separators + `ensure_ascii=True` (`:503-507`); `_answers_by_ordinal` has no tie-break (`:469`); `save_answer` omits `answer_set_hash`. |
| R11 | `_required_counts` counts valid answers | **FALSE** — row existence only (`:429-443`). Add `_is_valid_answer`. |
| R12 | `enqueue_message_job(instance_id, message, source, priority)` is the signature | **SHORTHAND** — the real signature accepts 15 kwargs (`manager.py:12846-12864`); the minimal 4-kwarg call is correct. |
| R13 | Custom hash `value` = the whole custom dict (test-plan:81) | **CONFLICT** with security-design §8.1 (value = text). Keep §8.1; correct the test literal. |
| R14 | (out of scope) public markdown lane | **DEFECT FLAG.** `_render_markdown_response` (`live_views.py:417`) calls the wrapper without `public=True` (`:472-476`; public caller `:3750`), so anonymous `.md` + mermaid references the gated asset URL and diagrams break. Not ours to fix; the new detail route must use the public asset URL and must not inherit this. Report to the owner. |

---

## 15. Decisions settled (no blocking open questions)

1. **D1** — Variant T-data (top-level detail document). Confirmed by the security and topology analyses.
2. **Detail document auth** — token-free (published content; the write token stays on state-bearing
   endpoints). A token would have to ride a query param on top-level navigation, violating the page's
   own invariant.
3. **Ordinal validation** — service-owned; the router maps `question_not_found` → uniform 404.
4. **D2** — client-side DOMPurify in the owned detail template (iframe hook inside it).
5. **D4** — `data:`-only v1, raster-only, bounded by the detail cap; the image route is a follow-up.
6. **D5** — allow-listed inline iframe inside the detail document + link fallback.
7. **D10** — sidecar tables; no `manager.py` edit; the D5 authorization question is moot.
8. **Out-of-scope** — the public-markdown-lane mermaid defect (R14) is reported for its owner, not fixed
   here.

---

# v2 Addendum (2026-12-14T05:0xZ) — iframe model corrected, anonymity settled, allow-list narrowed

**Supersedes:** §3.3 (iframe model), the `frame-src` line of §(iii)(b), and the D5 row of the decision table.
**Status:** design only; no code, no plan-file edits. Verification instances: `architect-worker-qa-v2-security`
(224a4944), `architect-worker-qa-v2-topology` (adb1b67d). Every claim below is anchored at `c06dedc20`.
**Commission ownership reminder (binding):** `daemon/routers/live_views.py`, `daemon/services/live_views.py`,
`daemon/api.py`, `daemon/manager.py`, and `daemon/config.py` are **NOT** owned. W2's report erroneously called
`config.py`/`live_views.py` owned; this addendum uses neither. The Q&A-page CSP (`_interactive_csp_value`) is
**not** edited; the detail document's CSP is produced inside the owned detail route.

## A1. The iframe model was wrong — settled as (c): materialize-or-link, never a live-path frame

### A1.1 Why the v1 claim failed (code evidence)

- **Gate page is unframeable.** Any ungranted `/views/public/{root}/{rel}` response is the passcode
  interstitial with `default-src 'none'; script-src 'none'; style-src 'nonce-<n>'; form-action 'self';
  base-uri 'none'; frame-ancestors 'none'` (`page_headers()`, `daemon/services/view_passcode_pages.py:69-90`;
  interstitial `routers/live_views.py:2888-2896`; locked `:2866-2869`). `frame-ancestors 'none'` ⇒ a frame
  pointed at it is refused → blank frame.
- **No passcode row is not a bypass.** Gate #3 runs before any cookie logic: `row = get_row(root, rel)`;
  `if row is None: return _uniform_404(request)` (`routers/live_views.py:2760-2765`; gate order
  `:2714-2731`; no row is ever created on GET `:2723-2725`). **No `/views/public/{root}/{rel}` file content
  is anonymously reachable at all.** The only gate-free public path is the fixed mermaid asset alias
  (`:2648-2661`, `:2663-2699`), which is not `(root, rel)`-addressed.
- **A granted served view has no CSP and no `frame-ancestors`** (`_HARDENING_HEADERS` only:
  `X-Content-Type-Options: nosniff`, `Cache-Control: private, max-age=60`, `:156-161`; `_raw_lane_csp_headers`
  returns `{}` for non-`reports` roots, `:174-204`). It is frameable by any origin *if the respondent holds the
  grant* — but a public respondent never does (cookie Path is the exact page URL, sibling root).
- Conclusion: **an iframe whose src is a live `/views/public/...` path cannot render for a public respondent,
  in any variant.** The reviewer is right; v1 D5 as written is withdrawn.

### A1.2 v2 rule (both branches, deterministic at publish)

For every `<iframe src=…>` in `detail`, the publish path (`_validate_questions` + `define_questions`, owned)
resolves it through this ordered rule. **Materialize only if ALL pass; otherwise a link card.**

1. **Same-origin only.** Parse `src`; authority must equal the daemon origin. External URLs are never framed.
2. **Named-root allow-list.** Path must match `^/views/(?:public/)?designer-artifact/<rel>$` (both the public
   and direct forms are accepted as *source locators*; the rendered frame never points at either). Root must be
   **`designer-artifact`** (v2 named set = exactly this one; see A3). Anything else → link card.
3. **Not passcode-gated.** `ViewPasscodeService.get_row(root, rel)` (`services/view_passcode_service.py:1456-1468`;
   the publish tool already holds the service: `live_view_qa.py:436`/`:68`) returns a row →
   **link card, never materialize** (a gated target must not be republished anonymously).
   Exceptions/malformed rel → link card (fail-closed).
4. **Resolvable HTML.** `LiveViewsService.resolve_for_instance(root, rel)` (`services/live_views.py:1057-1104`)
   → `ResolvedTarget.on_disk_path` (`:836-850`). Note `designer-artifact` is project-scoped: `rel` must satisfy
   the `<shortname>/<feature>/design/mockups/<file>` form and the contiguous `design/mockups` gate
   (`:1176-1191`). Must be `text/html`; missing/unresolvable → link card.
5. **Size cap: 256 KiB (262,144 bytes) of UTF-8 HTML** per embed; max **8 embeds per detail**.
   Over cap → link card.
**O10 (accepted residual):** per-view total embed bytes are unbounded (≤8 embeds × 256 KiB per question
detail, unlimited details); state a per-view cap or accept it explicitly — accepted as residual for v1.
6. **Structural preconditions** (publish-time transform, not a content sanitizer): no `<base>`;
   no `<meta http-equiv="refresh">`; every subresource URL (`src`, `srcset`, CSS `url()`) is `data:` or
   fragment-only; no `javascript:`/`vbscript:` URL anywhere; relative hyperlink `href`s are rewritten to
   absolute against `build_public_url(root, rel)` (`live_views.py:1456`), which may gate on click (a link,
   not a frame). **Any violation → link card.** This is how relative asset URLs are handled: they are not
   allowed to resolve against the embed path or `about:srcdoc`; non-self-contained mockups are not
   materialized.
**O9 (backstop):** the structural rule permits `src="data:…"` subresources, but `script-src 'unsafe-inline'`
blocks `<script src="data:…">`; the CSP is the backstop and a `data:` script src is a link-card violation.
7. **Store + serve.** Copy the bytes into the owned sidecar table
   `live_view_interactive_question_embeds` (`view_id, question_id, embed_index, html, sha256, byte_len,
   created_at`; PK `(view_id, question_id, embed_index)`; created by `create_all` + an owned
   `CREATE TABLE IF NOT EXISTS` migration, same mechanism as §7). Serve at
   `GET /views/public/interactive/{view_id}/embed/{ordinal}/{embed_index}`.

**No content sanitizer is applied to the embed bytes** (a mockup's inline JS is the point). Its isolation is
structural and double-layered: the iframe `sandbox` attribute (opaque origin) + a locked response CSP. This is
the explicit distinction from the detail document, whose content **is** sanitized (no script/handlers/
`javascript:`); the mockup is never part of the parent document.

### A1.3 Exact markup (both branches)

Embeddable (the only form an iframe may take):
```html
<iframe class="qa-embed"
        src="/views/public/interactive/{view_id}/embed/{ordinal}/{embed_index}"
        sandbox="allow-scripts"
        referrerpolicy="no-referrer"
        loading="lazy"
        title="Embedded content"></iframe>
```
Link card (passcode-gated target, external URL, other root, non-HTML, oversize, non-self-contained, unresolvable):
```html
<a class="qa-embed-link" href="{escaped_href}" target="_blank"
   rel="noopener noreferrer nofollow">Embedded content — open in a new tab</a>
```
Dangerous scheme (`javascript:`, `data:`, `vbscript:`) in an iframe/link `src` → **no element at all**
(dropped; DOMPurify also strips it).

### A1.4 Embed-document CSP + sandbox (corrected)

```
default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; media-src data:; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'
```
`X-Content-Type-Options: nosniff`; `Cache-Control: no-store`. **No response-level `sandbox` directive** — a CSP
`sandbox` forces an opaque origin, which makes `frame-ancestors 'self'` match nothing and blocks framing
entirely (W1 verification). The opaque origin comes from the iframe attribute `sandbox="allow-scripts"`.
Why each piece: `script-src 'unsafe-inline'` (self-contained mockup scripts; no external scripts, no eval);
`style-src 'unsafe-inline'` (inline CSS); `img/font/media-src data:` (self-contained assets only);
`connect-src 'none'` (no exfiltration, no daemon API calls); `form-action 'none'` (mockup forms inert — flagged
trade-off); `frame-ancestors 'self'` (only same-origin documents may frame it; path scoping is not expressible,
but the Q&A page has no `frame-src`, so only the detail document can).
**Real-browser leg (C5):** a real-browser leg MUST assert the embed document's DOM renders (non-empty
`<body>` in the frame's execution context) under `sandbox="allow-scripts"` + `frame-ancestors 'self'`; if
refused, the embed CSP drops `frame-ancestors 'self'` (the Q&A page has no `frame-src`, so only the detail
document can frame it) and the swap is recorded as a decision.
The detail document's CSP gains exactly one directive: **`frame-src 'self'`** (replacing v1's `<ORIGINS>`); the
Q&A page CSP remains zero-delta. **srcdoc is dropped** — no repo code exercises `frame-src`-vs-`srcdoc`
governance, so it is unverifiable across engines and is not used.

### A1.5 Testable invariant (A1)

**I-iframe:** No iframe in the rendered detail document ever carries a `src` outside
`/views/public/interactive/{view_id}/embed/{ordinal}/{n}`; every such src maps to an allow-listed,
non-passcode-gated, self-contained `designer-artifact` HTML file ≤256 KiB; every other iframe source renders as
a link card (or is dropped for a dangerous scheme). The embed route requires **no** `_authorize` call
(anonymous by handler design — the interactive prefix is structurally auth-exempt but write-token enforcement
is per-handler: `live_view_interactive.py:559`, call sites `:758/:782/:841/:893`), serves the locked CSP above,
and the iframe always carries `sandbox="allow-scripts"`.
**Real-browser leg (C5, extension of I-iframe):** a real-browser leg MUST assert the embed document's DOM
renders (non-empty `<body>` in the frame's execution context) under `sandbox="allow-scripts"` +
`frame-ancestors 'self'`; if refused, the embed CSP drops `frame-ancestors 'self'` (the Q&A page has no
`frame-src`, so only the detail document can frame it) and the swap is recorded as a decision.

## A2. Detail-document anonymity — alternatives ruled out, recommendation

The detail document at `/views/public/interactive/{view_id}/detail/{ordinal}` is anonymous (128-bit `view_id`;
no cookie, no token). Alternatives considered:

- **(i) Scoped HttpOnly cookie set on the page response — FAILS the zero-outside-edit rule.** The page response
  is built in `_interactive_page_response` (`daemon/routers/live_views.py:315-389`) and Set-Cookie is emitted by
  the served-view lane (`:3096-3104`); the `view_id` exists only in the page body, so a server-set cookie would
  require an edit in that unowned file (parse/pass the id, add a second cookie with
  `Path=/views/public/interactive/{view_id}`). **Named edit: `daemon/routers/live_views.py` page-response/
  Set-Cookie path; requires the other lane's authorization.** The owned-only fallback (page JS sets a
  non-HttpOnly cookie) is rejected: it places a bearer credential in a cookie readable by the detail document's
  JS, so a sanitizer/CSP bypass in the untrusted detail surface escalates from published-content read to
  answer/commit/notify authority. Also adds a second credential and persistence for no anonymity gain beyond
  the 128-bit id.
- **(ii) Write-token in the URL — FAILS a pinned invariant.** `live_view_qa_render.py:85-95` (`:91-92`): the
  token travels in `X-View-Write-Token` and **"NEVER in a URL"**. If leaked it grants `GET /state`,
  `POST /answer`, `POST /commit`, `POST /notify` (`live_view_interactive.py:559`, `:758/:782/:841/:893`); it
  would leak into browser history, server access logs, and (absent per-tag referrer policy) the Referer sent to
  `cdn.jsdelivr.net` when the detail document loads marked/DOMPurify.
- **(iii) POST-based open — FAILS on the page's own CSP.** The Q&A page CSP contains `form-action 'none'`
  (`daemon/routers/live_views.py:304`), which in CSP3 blocks **all** form submissions, same-origin included.
  Making POST work requires editing `_interactive_csp_value` (unowned) and still loses deep-linking, caching,
  and back/refresh semantics. Rejected.

**Residual risk (one sentence):** anyone who obtains a detail URL (browser history, a shared link, a Referer)
can read that question's published detail without the passcode, so detail content must be treated as
public-by-obscurity, not as passcode-protected.

**Recommendation: ship anonymous-by-unguessable-id for v1.** The detail document contains only published
content (no state, no answers, no creator data); the 128-bit `view_id` is the same obscurity class the page
already relies on for its own URL; and every hardening that stays inside the owned set either raises the
sanitizer-bypass blast radius (cookie) or degrades the surface (POST; T-shell data-less document with
postMessage + token-header fetch, which also kills the plain-link fallback). The T-shell remains the documented
fallback if the Emperor later requires strict non-anonymity; it is not recommended now.

## A3. Iframe allow-list breadth — narrowed to one same-origin root

**v2 allow-list: same-origin `designer-artifact` only** (both `/views/public/designer-artifact/<rel>` and
`/views/designer-artifact/<rel>` accepted as *source locators*; the rendered frame is always the owned embed
route). **Every other URL becomes a link card:** external origins (including the operator-declared
`LiveViewsConfig.external_base_url` / `live_view_external_base_url_fallback` list that feeds `connect-src`,
`routers/live_views.py:259-277`), `planning`, `video-artifact`, `reports`, `tmp-images`, any non-`https` scheme,
any path with traversal, any non-`.html` target.

**Why not "same-origin ∪ operator-declared origins":** the `connect-src` origin list is an **API-connect
declaration, not an embed-trust declaration**. Declaring an API origin (possibly a third-party host) must not
silently make it frameable inside a public page — that would violate the commission's "same-origin `/views/...`
roots you name; never arbitrary URLs" and could turn an operator convenience into a content-injection source.
If external framing is ever required, the separation needs a **new dedicated config field**
(`LiveViewsConfig`, `daemon/config.py:6351` block) plus a consumption line in `_interactive_csp_value`
(`daemon/routers/live_views.py`) — **both outside the owned set**, so it is a separately authorized follow-up.
The exact risk if kept: any operator-declared origin becomes embeddable, and its framed content renders inside
a public page under our `frame-src` grant. v1 therefore does not keep it.

Named root set for v2: **`designer-artifact`** (project-scoped, `design/mockups` gate, HTML-capable). Adding a
root later is a one-line allow-list change in the owned tool after review; `planning` and `video-artifact` are
HTML-capable (`config.py:6244-6341`, `:6328`) but are deliberately excluded from v1.

## A4. Addendum corrections / flags

1. **v1 D5 withdrawn** (live-path frames cannot render for a public respondent; A1.1). Replaced by A1.
2. **v1 embed CSP rejected**: a response-level `sandbox` directive defeats `frame-ancestors 'self'` (opaque
   origin). Corrected in A1.4. The iframe attribute is the sandbox.
3. **v1 `frame-src 'self' <ORIGINS>` withdrawn** → `frame-src 'self'` only (A1.4/A3). Q&A page remains zero-delta.
4. **W2 ownership error corrected**: `daemon/config.py` and `daemon/routers/live_views.py` are **not** owned;
   this design uses neither. The Q&A page CSP is untouched.
5. **Out-of-scope security finding (flag):** a *granted* non-`reports` served view (e.g. `designer-artifact` HTML)
   is served with **no CSP and no `frame-ancestors`** (`routers/live_views.py:156-161`, `:174-204`) — frameable by
   any origin and script-capable same-origin. Pre-existing served-view hardening gap; the v2 embed route
   (opaque-origin iframe + locked CSP) is strictly safer than framing the live path. Report to that lane's owner.
6. **Test-plan impact:** the `detailIframeLeg` fixture must change from an external URL
   (`https://allow.example/x`) to a same-origin `designer-artifact/.../design/mockups/*.html`; the leg asserts
   (a) materialized embed renders the iframe, (b) a passcode-gated target renders a link card, (c) an external
   URL renders a link card, (d) no iframe src outside the embed route. `serve_qa_fixture.py` needs the artifact
   fixture (owned).
7. **Designer-artifact path gate:** `resolve_for_instance` enforces `<shortname>/<feature>/design/mockups/<file>`
   (`services/live_views.py:1176-1191`); the publish-time rule must treat a miss as a link card. The docstring
   at `:1064-1072` claiming `calling_instance_id` is required is stale — code ignores it for project-scoped
   roots; do not rely on the docstring.

## A5. Updated residual risks (delta only)

- 🔴 **Materialization makes a no-row artifact anonymously readable** under the embed route. Mitigation: only
  `designer-artifact/design/mockups` HTML, never a passcode-row target, explicit publisher action (they wrote
  the iframe into a public detail), 256 KiB cap, 8-embed cap. Document that embedding is a publication act.
- 🔴 **Iframe sandbox is load-bearing.** If the `sandbox="allow-scripts"` attribute is dropped (or the embed
  route ever ships a response-level `sandbox`), isolation fails open or framing fails closed. Mitigation: a
  renderer test pins the attribute; an embed-route test pins the absence of a CSP `sandbox` directive.
- 🟡 **Form-bearing mockups are inert** (`form-action 'none'`); acceptable — flag to publishers.
- 🟡 **Link cards to gated targets** still prompt for the passcode/proxy on click (deliberate navigation, not a
  blank frame).
- 🟡 **`frame-ancestors 'self'` is origin-scoped**; any same-origin page could frame the embed, but the Q&A page
  has no `frame-src`, so only the detail document can.
- 🟢 Detail remains public-by-obscurity (A2 residual risk); publishers must treat detail + embedded mockups as
  published content.
