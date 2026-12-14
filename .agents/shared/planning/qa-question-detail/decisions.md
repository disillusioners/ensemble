# Decisions — Q&A Live View Extension (`qa-question-detail`)

**Branch:** `feature/qa-detail-field` @ `c06dedc20`. Plan-only. Sibling authority: `plan-overview.md`, `security-design.md`, `test-plan.md`, `architecture-recommendation.md` (v2 addendum authoritative).

---

## 0. Summary

- What is gated: the **security design** (detail surface/exposure, sanitizer, mermaid, iframe+image, CSP delta) and the **custom-answer contract** (encoding, dedup hash, notify framing). Resolved by the v2 addendum; no Emperor decision remains blocking.
- What is already resolved: the planner rulings R1–R9 (§3) — single `/notify` action, hash modes + single implementation, column/route names, FE-never-hashes, excerpt bounds, five answer forms, `allow_custom` policy, browser legs are T-data only (no Variant I), absent-detail marker set; plus D1–D5 settled below.
- What blocks code: **nothing outside-owned**. P0 is owned-only (sidecar tables via `create_all` + two owned `.sql` files). The only STOP noted is `daemon/api.py` (not needed).
- Emperor gates: none blocking — security design + custom-answer contract are settled; re-review required.

---

## 1. Emperor decisions (≤5) — SETTLED

### D1 — Detail rendering surface + exposure posture  [SETTLED]

| Field | Value |
|---|---|
| **Decision** | **Variant T-data** (top-level detail document at `/views/public/interactive/{view_id}/detail/{ordinal}`, data-bearing anonymous route). |
| **Anonymity** | Settled per A2: anonymous by 128-bit `view_id` only (no passcode, no read guard, no write token); residual stated (A2 residual risk: detail URL readers can read published detail). |
| **Rationale** | Reuses the owned detail template importing shared CDN/SRI + vendored mermaid; zero CSP delta on the interactive page; no sandbox fetch pitfalls; state/answer stay token-gated. |
| **Unblocks** | P4 (renderer detail control, `window.open` + Esc close) and P5 (security surface); `test_live_view_interactive_csp.py` stays byte-for-byte. |

### D2 — Sanitizer  [SETTLED]

| Field | Value |
|---|---|
| **Decision** | **Owned template importing values** — client-side DOMPurify + marked in `live_view_qa_render.py`, importing `MARKED_CDN_URL`/`DOMPURIFY_CDN_URL` + SRI + mermaid URL/SRI + the `_MARKDOWN_MERMAID_CSP_TEMPLATE` directive set, plus the iframe hook. `live_views.py` is import-only (no edit). |
| **Unblocks** | P5 (sanitizer) and render tests; no `ensemble.spec` change. |

### D3 — Mermaid path  [SETTLED]

| Field | Value |
|---|---|
| **Decision** | Vendored bundle `/views/public/assets/mermaid/mermaid.min.js`, SRI-pinned, shared CSP directives. **One new directive on the DETAIL document only**: `frame-src 'self'` (replacing v1's `<ORIGINS>`); the Q&A page is zero-delta. |
| **Unblocks** | P4/P5 and `test_live_view_interactive_csp.py` (zero delta under the recommended path). |

### D4 — Iframe + image model  [SETTLED]

| Field | Value |
|---|---|
| **Decision** | **Images: `data:` URIs only, raster-only (png/jpeg/gif/webp), SVG refused, bounded by the 20,000-char detail cap** (no stored-file route in v1). **Embeds: materialize-or-link** — same-origin `designer-artifact` only (≤256 KiB, ≤8 per detail), everything else a link card; dangerous schemes dropped. **"Link fallback only" (v1) is REJECTED** (under-delivers the binding contract). |
| **Unblocks** | P5 and router tests. |

### D5 — Files outside the owned set  [MOOT]

Sidecar tables via `create_all` + two owned `.sql` files remove the need for any `manager.py::_ensure_postgres_columns` edit; the authorization gate disappears. No manager.py edit, no live_views.py/router/api.py/config.py/ensemble.spec edit. P0 is owned-only.

---

## 2. Risks (≤5)

| # | Risk | Impact | Likelihood | Mitigation | Owner phase |
|---|------|--------|------------|------------|------------|
| 1 | Excerpt flattener gaps (markdown/HTML edge cases) leak syntax into the collapsed plain-text excerpt. | Low (excerpt is `html.escape`d; no XSS) | Medium | Unit tests on `_flatten_detail_excerpt` for fences, tags, links, images, headings, lists; empty/whitespace detail emits zero bytes. | P4 |
| 2 | CSP3 nonce trap: adding a nonce to `style-src` in the mermaid template silently black-fills every mermaid SVG. | High (broken diagrams) | Low if discipline holds | Keep `style-src 'self' 'unsafe-inline'` (no nonce) in `_MARKDOWN_MERMAID_CSP_TEMPLATE`; never render mermaid in the interactive page. | P5 |
| 3 | Over-notify on first post-deploy notify: under D10 the sidecar is NEW and empty at deploy, so `last_notified_hash` is NULL for every existing view and the first post-deploy notify always fires; the v1→v2 canonical mismatch is NOT the cause. | Low (at most one extra signal) | High on first notify after upgrade | Document explicitly; no backfill of old hashes; dedup prevents repeats thereafter. (O5) | P1 |
| 4 | CDN unreachable at view time (marked/DOMPurify) breaks the detail document render. | Medium (no sanitized HTML) | Low | Graceful fallback to escaped raw text; mermaid bundle is vendored (not CDN) so diagrams still render. | P5 |
| 5 | Materialization-publication residual: embedding is a publication act — a publisher can republish a `designer-artifact` mockup on a public anonymous page (root-scoped `resolve_for_instance`); gated targets are never materialized. | Medium (published content) | Medium | Document that embedding is a publication act; gated targets → link card; 256 KiB + 8-embed caps. (O3) | P5 |

---

## 3. Resolved internal decisions (not for the Emperor)

- **R1** Single action = `POST /notify` commits + signals + dedups; `/commit` stays for API compat (commit + best-effort deduped auto-signal, never 503).
- **R2** Hash modes ∈ {selection, custom, text}; one implementation `LiveViewInteractiveService.compute_answer_set_hash(view_id)`; canonical `json.dumps(items, sort_keys=True, separators=(",",":"), ensure_ascii=False)` UTF-8 → sha256 hex; no `hash_version` column.
- **R3** Schema mechanism = sidecar tables + two owned `.sql` files: `live_view_interactive_question_details`, `live_view_interactive_view_notify_state`, `live_view_interactive_question_embeds`; migration files `20261214_000001_add_live_view_interactive_qa_detail.sql` and `20261214_000002_create_live_view_interactive_question_embeds.sql`; no mode column (shape-encoded); no `manager.py` edit.
- **R4** FE never computes a hash; `GET /state` returns top-level `answer_set_hash` + `last_notified_hash`; each `POST /answer` returns the new `answer_set_hash`; disable rule per security-design §8.7.
- **R5** Excerpt bounds: `_DETAIL_EXCERPT_MAX_CHARS=200`, `_DETAIL_EXCERPT_MAX_LINES=3` (line bound first, then flatten, collapse, 200 + "…"; mermaid → "diagram — expand to view").
- **R6** `view_qa_answers` five forms: `answer=None`, `answer=selection:"A"`, `answer=selection:["A","B"]`, `answer=text:"…"`, `answer=custom:"…"`.
- **R7** `allow_custom`: absent → no output; `true` accepted + echoed note; `false` refused (`allow_custom=false is not supported…`); other → `allow_custom must be a boolean`.
- **R8** Browser/DOM legs are T-data only (no Variant I) and pass on the Variant T surface.
- **R9** Absent detail = zero bytes: no element/attribute/script/style/CSP change; `count("nonce=")==2` and unchanged `<script`/`<style` counts.
- **Detail visibility semantics (C6):** `detail_visibility='expanded'` ⇒ the excerpt line is not rendered and the 'More detail' link is rendered without an excerpt; `'collapsed'` (default) ⇒ excerpt + link. The detail document is identical for both.

**Contract gaps confirmed on resubmission:** the `allow_custom=false` refusal path and the per-answer timestamped save feedback are design-confirmed (no council finding recorded; confirm on resubmission).

---

## 4. Blockers / STOP conditions

- `daemon/api.py` is **not needed and not touched** (interactive router already included at api.py:8194; new sub-routes under the prefix need no registration).
- No outside-owned gate remains; P0 is owned-only.
- No code, tests, builds, or installs until re-review clears the remediated plan set.
