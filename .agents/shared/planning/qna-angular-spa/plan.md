# plan.md — Q&A live view → Angular SPA on view.ensem.dev (design-for-approval)

**Status:** DESIGN-FOR-APPROVAL (design only; no code, no build, no stage, no promote)
**Date:** 2026-12-16
**Base:** `a9e694be256d71063f479f11e78e170af770dccf` (= origin/latest at authoring; daemon 0.32.79)
**Branch:** `feature/qna-angular-spa-design` (worktree `/home/nea/ensemble-src-wt-qna-angular-spa-design`)
**Companion:** `decisions.md` (sibling worker) — the Emperor's decision table (D1..D7) with the same axes/labels; `architecture-recommendation.md` (architect enrichment, 2026-12-16).
**Scope:** Architecture plan for migrating the interactive Q&A live view from the daemon-rendered template (`live_view_qa_render.py`) to an Angular SPA served same-origin by the ensemble live-views sidecar on `https://view.ensem.dev`. Approval of the SECURITY design is the gate before any build.
**Fences:** markdown only; no code edits; no git mutations; read-only spot-checks only; no env printed.
**Reconciliation:** aligned with `decisions.md` + `architecture-recommendation.md` on 2026-12-16 (v3 / post-review cycle 3 — approver iterations 001–003 applied; 003 fixes post-cap) — D1=S(no new route) · D1b=CO(trusted_front shape) · D2=K · D3=T(baked shell) · D3b=N(exact policy) · D4=W(frontend/projects/qa-app) · D4b=V(detail iframe only) · D5=U(publish-time dual-serve; D5a=publish-time selection) · D6=0 · D7=T(CSP-only).

**Approver history:** iteration 001 REJECTED (shell-vs-template CSP discriminator) → iteration 002 REJECTED (6 blocking) → **iteration 003 REJECTED — house cap reached (3/3): 1 blocking, W3-B1 (legacy template-view token rotation at template-renderer retirement) → FIXED POST-CAP** (freeze ruling: §7.3 step 5, Phase 9 precondition/gate condition, §10.1 rows 4/5, E3).

**How to read.** §1 verdict + recommendation; §2 baseline; §3 topology (Q1); §4 API (Q2); §5 auth/threat (Q3); §6 build/stage (Q4); §7 coexistence (Q5); §8 data (Q6); §9 component set; §10 phases; §11 risks; §12 open questions (reference decisions.md IDs + architect §6); §13 appendix (anchors + UNKNOWNs).

---

## 1. Executive summary + recommendation (≤ 25 lines)

- **Same-origin holds and is security-superior to H.** The sidecar serves `/views/public/**` on `view.ensem.dev` (phase A landed). The Angular shell and its assets ride the same prefix: **no CORS, no new edge rule** (edge rule `view-ensem-dev-httproute.yaml` is a single `PathPrefix /views/public`). H forces CORS on a minimal public listener and reopens the `Origin: null` class the views gate special-cases; M is rejected by the fence (main refuses `/views` paths, `daemon/api.py:8471-8484`).
- **Verdict: S (same-origin)** for D1, with **no new route**: the shell is the published page in the `reports` root at `/views/public/reports/{rel}` (rendered by the post-gate hook `_interactive_page_response`); assets are served by the existing catch-all from a sidecar-only read-only `qa-app` root with a root-keyed exemption branch. If review refuses BOTH the read-only-root mechanism AND the explicit test-contract change, the named fallback is **H**.
- **Recommended axis picks:** D1=S (no new route); D1a=TL (top-level; `frame-ancestors 'none'`); D1b=CO (trusted_front shape: env wins, yaml shared default; role-gated on the env-resolved role; wrapper `ALLOWED_ENV_NAMES` + `UNIT_OWNED_ENV_NAMES` + unit `Environment=` mandatory); D2=K (6 endpoints verbatim; mermaid stays in the detail iframe; `/state` IS the bootstrap); D3=T corrected (token hash-only in DB, baked into the published page at publish; shell IS the baked published page; no per-request token injection); D3b=N (exact shell CSP; `frame-src 'self'`, `worker-src 'none'`, `connect-src 'self'`, `base-uri 'none'`, COOP, nosniff, referrer-policy, no-store); D4=W (`frontend/projects/qa-app/`, outputPath inside `frontend/dist/frontend/browser/qa-app`, absolute asset URLs via deployUrl, NO `<base>`, no client router, budgets 400 kB/1 MB, `optimization.styles.inlineCritical: false`, self-hosted fonts); D4b=V (vendored mermaid 12.1.0 stays in the detail doc; shell loads no mermaid); D4c=`npm ci --prefer-offline`, corepack, `packageManager: npm@10.9.4`, `.nvmrc` **v24** (major pinned; exact version recorded at build-lane start); D5=U **publish-time dual-serve** (D5a=publish-time selection; `?spa` REMOVED), D6=0, D7=T (CSP-only overlay fix), D7b=delivery-time re-check.
- **Security approval gate:** the front door must approve the security PACKAGE (D1, D1a, D1b, D2, D3, D3b, D5/D5a, D7b, E9 — §3, §5, §7 + decisions.md E9) before any build; the passcode gate + write token are **unchanged in substance**.
- **Planner flags now RULED:** E9/R-ASSET-GATE = two-part (root registration on the sidecar + root-keyed exemption branch, 8-leg test contract in §3); D5a = publish-time selection (conversion = NEW view id, answers restart; in-flight views never converted); R-ASSET-PIN = stable unhashed entry + `no-cache` + ETag on the entry + immutable hashed chunks.

---

## 2. Verified baseline (compact tables)

### 2.1 Sidecar (ENSEMBLE-53 phase A landed, phase B NOT landed)

| Fact | Anchor |
|---|---|
| Factory `create_public_surface_app(config, *, data_dir=None)` | `daemon/standalone_public_app.py:555-680` |
| Boot `_serve_public_surface` (calls the slim factory) | `daemon/__main__.py:796-842` (factory call :824); bind `live_views.standalone_bind_host/_bind_port` :826-827; uvicorn :726-793 (single worker) |
| Served set = 9 PATH STRINGS filtered before include | `daemon/standalone_public_app.py:515-526`, `PUBLIC_LIVE_VIEWS_PATHS` :75-79 + `PUBLIC_INTERACTIVE_PATHS` :89-96 |
| Interactive router mounted first, then live-views | `daemon/standalone_public_app.py:607-618` |
| Middleware = ONLY HostCaptureMiddleware + TrustedFrontSchemeMiddleware | stack `daemon/standalone_public_app.py:589-602`; `TrustedFrontSchemeMiddleware` `daemon/standalone_public_app.py:237`; `HostCaptureMiddleware` `daemon/middleware/host_capture.py:27`; no CORS/auth/security-header/compression |
| Static serving ABSENT (no `StaticFiles`, no `app.mount`) | whole daemon/ |
| **Sidecar has NO `reports` root at base** | default seed roots = designer-artifact/planning/tmp-images/video-artifact (`daemon/config.py:6369-6404`); `reports` is injected only in the MAIN lifespan (`daemon/api.py:2746`; definition `:442-492`); the sidecar lifespan builds `LiveViewsService(config=config.live_views, …)` with no injection (`daemon/standalone_public_lifespan.py:310-317`); live yaml has no `roots:` block. ⇒ a granted Q&A page URL hits `RootNotFoundError` → uniform 404 on :9850. |
| Scheme trust `resolve_trusted_scheme` | `daemon/services/standalone_mode.py:737-816`; declared front `live_views.external_base_url` :596-601; proxy via `resolve_proxy_header_kwargs` :470-502 (`FORWARDED_ALLOW_IPS` :464-467) |
| Role knob env-only | `daemon/config.py:6483-6497`; resolver env-only `standalone_mode.py:157-189, 276-365, 401-459`; yaml carrier `standalone_role_yaml` config.py:6504-6511, :11262-11263 |
| `external_base_url` FLAT but yaml beats env | config.py:6461-6468; yaml passed as init kwargs :11131 (beats env :11137-11154, :11199-11208); deployed yaml pins `https://www.ensem.dev` (`/home/nea/agents-ensemble/config.yaml:200-201`); live yaml sets no `trusted_front` (anchor neutral today, `standalone_public_app.py:596-601, :665-668`; `standalone_mode.py:773-780`) |
| Wrapper env allow-list (18 names) | `scripts/systemd/ensemble-views:137-156` `ALLOWED_ENV_NAMES`; `UNIT_OWNED_ENV_NAMES` :169-175; role + bind env reach the child (`:150-152`); wrapper runs `env -i "${CHILD_ENV[@]}"` (emit ~:287-338; exec ~:425-445). `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL` is ABSENT from both lists. |
| Pool ceiling sidecar 15 (5+10) vs main 25 (15+10) | `standalone_public_lifespan.py:57-74`, `daemon/repositories/factory.py:463-468`, `daemon/constants.py:324` |
| Drift / equality / order tests | `tests/unit/test_standalone_public_role.py:1165-1178` (drift), `:1181-1210` (equality, assertion `:1203`), `:1213-1240` (order) |
| Edge | sibling repo `infranstructure/k8s/ensemble/view-ensem-dev-httproute.yaml`: view.ensem.dev → single rule `PathPrefix /views/public` → ensemble-views:9850 (30m) + http→https redirect; no catch-all |
| Main fence phase B UNMOUNTED | `daemon/routers/live_views_fenced.py:216-299` (zero call sites); runbook `docs/runbooks/live-views-standalone.md:194` |
| Version at base | `daemon/__init__.py:3` = 0.32.79 |

### 2.2 Interactive Q&A surface (7 tables)

| Fact | Anchor |
|---|---|
| Interactive router `daemon/routers/live_view_interactive.py` (1680 lines); `INTERACTIVE_PREFIX` :143; `build_router` :978 | :143, :978, :1047-1050 |
| 6 API endpoints (state/answer/detail/embed/commit/notify) | :1052, :1079, :1146, :1259, :1329, :1444 |
| **Page URL is the `reports` root file, NOT `/views/public/interactive/{view_id}`** | `daemon/tools/live_view_qa.py:40, :656-658, :796-798` (`create_view(root_name=REPORTS_ROOT_NAME, rel_path=rel, …)`); `daemon/routers/live_views.py:211-212, :336-338`. The interactive router has six routes and NO bare page route (`live_view_interactive.py:1052-1444`); `/views/public/interactive/{view_id}` would fall to the catch-all with `root_name="interactive"` → 404 at gate #3. |
| Service create_view / read_state / save_answer / commit / mark_notified / hash | `daemon/services/live_view_interactive_service.py` :566, :1474, :1123, :1410, :1554, :1341-1360; token minted :576-577 |
| Render `render_interactive_page`; `__CSP_NONCE__` style :1130 / script :1143; `__VIEW_ID__`/`__TOKEN__` via json.dumps :1111-1115 | `daemon/services/live_view_qa_render.py:1060-1147` |
| Collapsed = server-flattened excerpt `_detail_block` :952-990; expanded = "More detail" link via `window.open` :963 | :952-990, :963 |
| Mermaid ONLY in detail doc (marked + DOMPurify CDN + SRI + vendored mermaid 12.1.0) | `daemon/services/live_views.py:1510` (asset); `daemon/routers/live_views.py:1976-1998, :2012-2022` (style nonce dropped) |
| 7 tables | `daemon/repositories/live_view_interactive/models.py`: views :64, questions :114, answers :158, commits :192, question_details :221, view_notify_state :250, question_embeds :273 |
| Migrations | `20261212_000001..000004` + `20261214_000001..000003` |
| Interactive CSP `_interactive_csp_value` | `daemon/routers/live_views.py:237-312` (frame-ancestors 'none'; connect-src 'self' + declared origins; applied with no-store :377-389) |
| Embed CSP `_EMBED_DOCUMENT_CSP` | `live_view_interactive.py:245-263` |
| Passcode service; `get_row` is a plain SELECT (no synthesis) | `daemon/services/view_passcode_service.py:637-649, :1456-1468` |
| Passcode cookie `view_grant` HttpOnly; Secure; SameSite=Lax; Path `/views/public/{root_name}/{rel_path}` (query-insensitive) | `_grant_cookie_path` `daemon/routers/live_views.py:1978-1995` (query excluded :1984-1993); attrs :2019-2045 |
| Write token: sha256 in `write_token_hash`; header `X-View-Write-Token` or body `token`; constant-time verify | `live_view_interactive.py` `_extract_token` :453-465; `_authorize` :778-830 |
| Overlay fix lane | branch `sonic/qa-detail-overlay-inline`, tip `0daf8e62f` (2 files: `daemon/routers/live_views.py` 13±, CSP test 61±; parent = base; ONE directive append `frame-ancestors 'none'; frame-src 'self'`; NO modal in the commit) |

### 2.3 Build / stage / toolchain

| Fact | Anchor |
|---|---|
| stage.sh FE copy | `scripts/upgrade/stage.sh:664-665` (`mkdir -p …/frontend/dist/frontend; cp -R …/frontend/dist/frontend/browser`) |
| stage.sh guidelines copy precedent | :674-684 (plain `cp -R`, flat `guidelines/`) |
| Payload dir layout | `releases/<v>/`: ensemble-prod, agents/, frontend/dist/frontend/browser/, plugins/, guidelines/, tool-usage-artifacts/, scripts/upgrade/*, daemon/plugin_subsystem/, config.yaml, launcher.sh, manifest.json |
| frontend packageManager | `frontend/package.json:26` `npm@10.9.4`; Angular ^21.2.5; mermaid ^11.4.0; ngx-markdown ^21.1.0; Material ~21.2.5; CDK ~21.2.5 |
| angular.json | `@angular/build:application`; `newProjectRoot: "projects"` :8; budgets :63-75; outputHashing all; assets `public/`; mermaid via scripts array :59; `optimization.styles.inlineCritical` (default true) is the option name |
| lockfile | `frontend/package-lock.json` v3; `@angular/build` 21.2.6 engines `^20.19.0 \|\| ^22.12.0 \|\| >=24.0.0` → **v24 satisfies**; no .npmrc; no CI; `.nvmrc` ABSENT today |
| Makefile build | L203 `npm install && npm run build` **TODAY** (verified) |
| `_build_frontend.sh` | EXISTS: `scripts/upgrade/_build_frontend.sh` (5526 B); `:85` runs a bare `npm run build` and installs nothing → the `npm ci` switch belongs there or in the Makefile |
| Built SPA | `frontend/dist/frontend/browser/` (7.5M measured) |
| Host (measured 2026-12-16) | node v24.23.0 (nvm; also v24.21.0); npm 11.21.3 (drift vs packageManager 10.9.4); mmdc present; ~/.npm 1.7G; main FE node_modules 687M; **disk 29G avail / 230G (88% used) at 04:31:32Z** (re-measured; the earlier 8.1G/97% is superseded) |
| Angular CSP (official) | nonce via `ngCspNonce` root attr / `CSP_NONCE` token / `__CSP_NONCE__` placeholder; `'unsafe-inline'` style-src only as documented fallback; `security.autoCsp` EXISTS (hash-based, default false) — do NOT enable alongside the nonce design |
| Mermaid | vendored 12.1.0 at `/views/public/assets/mermaid/mermaid.min.js` (5,493,176 B); grep `new Worker(` ×1 (ELK only), `eval(` 0, `new Function(` 0, `createObjectURL` 0, `blob:` 0 |

### 2.4 Corrections carried from digest / review

- **7 tables, not 3** (`live_view_interactive/models.py`).
- **9 path strings vs 11 route objects** — both correct; the allow-list counts path strings.
- **"allow-list 18" = env names** (`ensemble-views:137-156`), not a proxy list.
- **Main fence lines drifted +~205**: cite base lines (interactive include `daemon/api.py:8399`, live-views :8420, tag :8445, catch-all :8471-8496).
- **`install_fence` UNMOUNTED** (`live_views_fenced.py:216-299` zero call sites).
- **Anchor paths:** `_interactive_csp_value` / `_grant_cookie_path` / cookie attrs / mermaid-ETag live in `daemon/routers/live_views.py` (`:237-312`, `:1978-1995`, `:2019-2045`, `:2681-2699`); `daemon/services/live_views.py` is 2,433 lines.
- **`_same_host_origin_check` defined `:1745`** (tautology guard `:1828-1835`); **gate #3 comment starts `:2756`**.
- **U2 restated:** ETag/Last-Modified/Range/206/HEAD hold for MEDIA extensions (`routers/live_views.py:2278-2290`; `services/live_views.py:363-385`); `.js/.css/.woff2` go through `_fd_read` (`:2292`) + plain `Response` (`:2328-2337`) → no ETag unless added (C5.3).
- **Catch-all DOES emit `Cache-Control: private, max-age=60`** via `_HARDENING_HEADERS` (`routers/live_views.py:156-159`) and **`_raw_lane_csp_headers` returns `{}` for non-reports roots** (`:202-203`).
- **`woff2` absent from `_EXT_TO_MIME`** (`services/live_views.py:184-223`).
- **U13 DECIDED:** page URL = `/views/public/reports/{rel}` (C3).
- **D7 precision:** overlay `0daf8e62f`, 2 files, parent = base, CSP-only.
- **`UNIT_OWNED_ENV_NAMES` is `:169-175`.**

---

## 3. Q1 — Topology & origin (D1, D1a, D1b)

### 3.1 Options

| Option | Description | Verdict |
|---|---|---|
| **S (same-origin)** | Sidecar serves shell + assets + API on view.ensem.dev, everything under `/views/public`. No CORS. | **RECOMMENDED** |
| H (hybrid) | Static bundle on a separate static host/CDN; API cross-origin; CORS needed. | Fallback only (only if review refuses BOTH the read-only-root mechanism AND the explicit test-contract change) |
| M (main-served) | Main daemon serves the SPA. | Reject — fence refuses `/views` paths (`daemon/api.py:8471-8484`) |

### 3.2 Trade-off matrix (5 axes)

| Criterion | S (same-origin) | H (hybrid) | M (main-served) |
|---|---|---|---|
| Complexity | Low — one origin, no CORS, no extra host | Medium — two origins, CORS preflight, token split | Low technically but fights ENSEMBLE-53 |
| Scalability | Sidecar pool 15; assets cacheable later | CDN scales assets; API still sidecar | Main pool contended with agent jobs |
| Maintainability | One deploy artifact; one new asset root | Two deploy targets; CORS drift | Reverses phase A direction |
| Risk | New gate exemption + read-only root (bounded, test-pinned) | CORS misconfig = broken auth; origin confusion | Breaks fence intent; double surface |
| Cost (infra) | Reuses 9850 + edge rule | Needs static host/CDN + new edge rule | None new but wrong direction |

**Winner: S.** H only if review refuses both mechanisms.

### 3.3 Same-origin verdict + conditions

**Holds, conditionally.** Conditions for S to be correct:

1. **Shell = the existing page, same path.** The Q&A page is a `.html` in the `reports` root: **`/views/public/reports/{rel}`** (`daemon/tools/live_view_qa.py:40, :656-658, :796-798`; `daemon/routers/live_views.py:211-212, :336-338`) served through the gated public GET lane (`_public_get` → `_serve_resolved_target`, `routers/live_views.py:2312-2326`) and rendered by the post-gate hook `_interactive_page_response` (`:315-389`). The SPA shell is the **published page** (D5a=publish-time selection): a SPA-enabled view is published as shell bytes; legacy views keep template bytes byte-for-byte. No new route, no new path string.

   **Shell-vs-template discriminator (D6=0) — RULED DEFAULT: the SHELL MARKER.** Verified branch fact: `_interactive_page_response` (`daemon/routers/live_views.py:315-389`) branches ONLY on `root_name == _REPORTS_ROOT` + a `find_view_by_path` hit (`:349-369`), then always applies `_interactive_csp_value` (`:383-385`) after substituting `__CSP_NONCE__` in the served copy (`:374-376`). Every published view mints a `live_view_interactive_views` row (`create_view`, `daemon/tools/live_view_qa.py:656-663`); D6=0 adds no type column, so "keyed by the page's type" was undefined.
   - **Discriminator = a content marker in the shell bytes, emitted by the SHELL RENDERER at publish:** `<meta name="ensemble-view" content="spa-shell">` placed in `<head>` before any `<script>`. The template renderer (`render_interactive_page`) emits NO marker. The `<head>`/before-`<script>` placement is a **publish-side renderer contract**; the serve-side check is content-level within the first 64 KiB — **no `<head>` containment check (ACCEPTED**; a marker beyond 64 KiB is a miss → template branch, fail-closed).
   - **Hook logic (post-hit, pre-branch):** sniff `file_bytes` for the exact marker byte string within the FIRST 64 KiB. Marker present → **shell branch**: substitute `__CSP_NONCE__` (lands on `ngCspNonce="__CSP_NONCE__"`), apply a NEW builder `_shell_csp_value(nonce)` carrying exactly `default-src 'none'; script-src 'self' 'nonce-N'; style-src 'self' 'nonce-N'; img-src 'self' data:; font-src 'self' data:; connect-src 'self'; frame-src 'self'; worker-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`, headers `Cache-Control: no-store` (overrides `_HARDENING_HEADERS`), `Cross-Origin-Opener-Policy: same-origin`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Content-Length`. Marker absent → **template branch** = TODAY byte-for-byte (`_interactive_csp_value(request, nonce)` + `_HARDENING_HEADERS` + `no-store`; no `'self'` in `script-src`). Sniff error / ambiguity → template branch (fail-closed to today's posture). Non-hit → unchanged (None → ordinary lane).
   - **Alternatives rejected:** filename convention (changes the page URL and the grant-cookie Path; the rel path is agent/operator-visible); reopening D6≠0 with a type column (rejected by the D6=0 ruling — fallback only if the marker proves insufficient).
   - **Test pair (Phase 3 gate):** (t1) a template page NEVER matches → `_interactive_csp_value` applied, bytes byte-for-byte after nonce substitution, no `'self'` in `script-src`; (t2) a shell page ALWAYS matches → D3b CSP applied, `script-src 'self' 'nonce-N'`; (t3) the sniff is bounded to 64 KiB; the marker sits in `<head>` at publish (renderer contract) — the serve-side sniff is content-level, no `<head>` containment check (ACCEPTED); (t4) marker absent after a raising lookup → today's posture; (t5) bundle missing → the static "SPA unavailable" notice is served, no template render, and the loud log is emitted. **t5 notice headers (architect §3.6):** HTTP 200; `Cache-Control: no-store`; `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'` (static HTML — no scripts, no inline style attributes ⇒ no nonce and no `'unsafe-inline'`); `X-Content-Type-Options: nosniff`; `Referrer-Policy: no-referrer`.
   - **Rotate-token path:** `_rewrite_published_page` (`daemon/tools/live_view_qa.py:355,359`; rotate at `:1021`) must re-render with the SAME renderer the page was published with (marker present in the existing bytes → shell renderer with the NEW token baked), keep the SAME view_id and rel path; the passcode row is unchanged. **Post template-renderer retirement (§7.3 step 5, W3-B1 ruling):** only shell pages reach this path — legacy template views are **frozen for rotation** (rotation = re-publish as a shell, which converts — C7).
2. **The sidecar must serve the `reports` root at all.** At base it does NOT (see §2.1): replicate `inject_reports_live_view_root` (`daemon/api.py:442-492`) in the sidecar lifespan (or share it from a lower module the sidecar may import) using the sidecar's data_dir, **before** the `LiveViewsService` is built (`daemon/standalone_public_lifespan.py:310`). Pre-build probe: **"a granted template page serves 200 from 9850"**.
3. **Assets: two-part mechanism (E9/R-ASSET-GATE ruling).**
   - **(1) Register `qa-app` root ON THE SIDECAR ONLY** as `LiveViewsRootConfig(type="filesystem", path=…, allowed_extensions=["js","css","woff2",…], read_only=True)` at the release payload (`<BASE_DIR>/frontend/dist/frontend/browser/qa-app/`), following the `inject_reports_live_view_root` precedent (`daemon/api.py:442-492`). `LiveViewsRootConfig` (`daemon/config.py:6127-6205`) has NO read-only field today — add `read_only: bool = Field(default=False)`. The exemption is REFUSED unless `read_only` is set AND the path is EXACTLY the payload dir `<BASE_DIR>/frontend/dist/frontend/browser/qa-app`. Registration must PRECEDE the lifespan service build (`daemon/standalone_public_lifespan.py:310`). `RESERVED_ROOT_NAMES = {"public","board"}` (`services/live_views.py:151`) leaves `qa-app` legal.
   - **(2) Root-keyed exemption branch in `_public_resolve`** AFTER the reserved-name/shape checks and BEFORE gate #3 (comment starts `:2756`): calls `resolve_for_instance` with the existing guard chain (containment `services/live_views.py:1333-1347`, extension allow-list `:1350-1355`, regular file, 32 MiB cap, closed MIME map); typed misses → uniform 404; **never reads cookies/session**. Needed because `get_row` is a plain SELECT with no synthesis (`view_passcode_service.py:637-649, :1456-1468`) and skipping gates alone raises `RootNotFoundError` for a root not in `config.live_views.roots` (`services/live_views.py:1090-1092`).
   - POST on the same path (`:3488`) keeps refusing; HEAD mirrors. A dedicated gate-free route is REJECTED (new path string → violates D1=S).
4. **No CORS middleware** — the sidecar stays CORS-free. The SPA uses `credentials: 'omit'` and the token header.
5. **Passcode gate still gates the shell load.** Grant absence on shell load = 200 interstitial HTML, never 401 (`routers/live_views.py:2888-2896`).
6. **D1b resolved** so `external_base_url` = `https://view.ensem.dev` on the sidecar.
7. **Assets never ride the `reports` root** (extension gate `["html"]` only, `daemon/api.py:442-492`; `services/live_views.py:1349-1355`; `.js` has a real MIME in the closed map `:184-190`).
8. **Asset-lane closeouts (C5):** (1) the catch-all emits `Cache-Control: private, max-age=60` via `_HARDENING_HEADERS` (`routers/live_views.py:156-159`) → the immutable header must OVERRIDE it and the merge ORDER needs a test; (2) `_raw_lane_csp_headers` returns `{}` for non-reports roots (`:202-203`) → set `Content-Security-Policy: default-src 'none'` explicitly for `qa-app` assets; (3) ETag/Range/206/HEAD hold for MEDIA only (`:2278-2290`; `services/live_views.py:363-385`) — `.js/.css/.woff2` take `_fd_read` (`:2292`) + plain `Response` (`:2328-2337`) → ADD an ETag on the non-media path (a `no-cache` entry is otherwise a full download); (4) add `"woff2": "font/woff2"` to `_EXT_TO_MIME` (`services/live_views.py:184-223`).

**8-leg test contract for the asset exemption (write into the build's test set):**

| Leg | Assertion |
|---|---|
| (i) | 200 for a `qa-app` asset with NO passcode row; `Content-Type` = JS MIME; `X-Content-Type-Options: nosniff`; `Cache-Control: … immutable`; `Content-Security-Policy: default-src 'none'`; **no Set-Cookie** |
| (ii) | `reports` or any non-exempt root with no row → byte-identical uniform 404 |
| (iii) | `.html`/`.htm` or an extension outside the allow-list → 404 |
| (iv) | `..` / encoded traversal / symlink escape → 404 |
| (v) | a root whose allow-list contains `html` cannot obtain the exemption |
| (vi) | POST to the exempt root → uniform 404 |
| (vii) | main app `/views/public/qa-app/x.js` → 404 (root exists on the sidecar only) |
| (viii) | a root without `read_only` (or any other path) cannot obtain the exemption → uniform 404 (closes R-ASSET-WRITABLE) |

**R-EQUALITY:** the binding constraint is the byte-identical EQUALITY test (`tests/unit/test_standalone_public_role.py:1203`), not the drift test; no new shared-router path is added.

### 3.4 D1a — embed contract

| Option | Description | Verdict |
|---|---|---|
| **TL (top-level page)** | Preserve `frame-ancestors 'none'`; SPA is a top-level document on view.ensem.dev. | **RECOMMENDED** |
| IF (embedded in main FE's live-view-dialog iframe) | Requires sandbox `allow-same-origin` + frame-ancestors change + cookie analysis. | Reject for v1 |

**TL recommended:** the interactive page already sets `frame-ancestors 'none'` (`routers/live_views.py:237-312`). The main FE's iframe sandbox is `sandbox="allow-scripts"` with `allow-same-origin` ABSENT (`frontend/src/app/components/live-view-dialog/live-view-dialog.component.html:69`; spec pins its absence `live-view-dialog.component.spec.ts:103-125`). An opaque-origin iframe sends `Origin: null` (browser-real gotcha 2026-12-12). Top-level navigation avoids this. The detail doc is already iframe-able (`live_view_interactive.py:222-233`) — the SPA opens detail in a dialog that iframes it (D2=K).

### 3.5 D1b — per-process public origin (view.ensem.dev vs www.ensem.dev)

| Option | Description | Verdict |
|---|---|---|
| **CO (trusted_front shape)** | Env wins, yaml stays the shared default; role-gated on the env-resolved role; wrapper `ALLOWED_ENV_NAMES` + `UNIT_OWNED_ENV_NAMES` + unit `Environment=` mandatory. | **RECOMMENDED** |
| AL | Add env var + remove the yaml key. | **Fallback only — never the answer** (strips main's `www` unless the live yaml is edited and main restarted) |
| CF | Separate config file for the sidecar. | Reject (diverges shared config) |

**Why CO:** the yaml is SHARED. Use the **`trusted_front` precedent** — env wins, yaml stays the shared default (`daemon/config.py:11198-11251`) — **NOT the bind-key env-only shape** (`:11155-11196`), which applies to both processes and would strip main's `www`. **Role-gate on the ENV-RESOLVED role**, never `config.live_views.standalone_role`: yaml is copied wholesale into init kwargs (`:11131`), `standalone_role` is never popped (only `standalone_role_yaml`, `:11262-11263`), and the resolver honours env only (`services/standalone_mode.py:287-360`). A role-gated carve-out inside `load_config` must therefore **read the role env itself** (the sidecar's `resolve_standalone_mode()` sees only `standalone_role_yaml`); role+bind env do reach the child (`ensemble-views:150-152`).

**Mandatory wrapper half (C6):** `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL` is absent from `ALLOWED_ENV_NAMES` (`ensemble-views:137-156`) and `UNIT_OWNED_ENV_NAMES` (`:169-175`) → `external_base_url=None` → `declared_front=None` (`standalone_mode.py:782-816`) → empty `_views_trusted_hosts` → `_same_host_origin_check` rejects every Origin (`routers/live_views.py:1745` def; tautology guard `:1828-1835`) → **ALL passcode POSTs 403**. Add to BOTH lists + the unit `Environment=` line; never the shared `.env`. Host-side edit is outside the release payload (rollback won't un-edit it) — name the operator in the runbook and **block promote if absent**.

**Consumers + failure modes:** (1) `TrustedFrontSchemeMiddleware.declared_front` (`standalone_public_app.py:597-601`; `standalone_mode.py:782-807`) → scheme trust / `Secure` cookie; (2) views origin gate leg (e) + vouch universe (`services/live_views.py:1045-1055`; `routers/live_views.py:1496-1497, :1516-1528, :1560-1570`) → 403 passcode POST; (3) CSP `connect-src` declared origins (`routers/live_views.py:259-303`) → low under S; (4) link minting (`services/live_views.py:635, :661-667, :765-771`) → links minted to www, whose `/views` is 404'd (`daemon/api.py:8471-8484`); (5) auth audience absorb (`daemon/auth/cookie.py:344-372`) → main-side only; (6) boot mint-base tripwire (`standalone_public_app.py:481-509`) → reporting only. Cookie audience is NOT affected (host-only cookie).

**Probe set (BOTH processes):** sidecar positive: boot line `role=public-surface … external_base_url=https://view.ensem.dev` (`standalone_public_app.py:665-680`); passcode POST `Origin: https://view.ensem.dev` + `Host: view.ensem.dev` → 303; `Origin: https://www.ensem.dev` → 403; no `Access-Control-*` header. The TEMPLATE page CSP (`_interactive_csp_value`, `routers/live_views.py:259-303`) names `https://view.ensem.dev`; the shell CSP is `connect-src 'self'` (no declared origin). Main regression: boot line `www`; main CSP `www`; main passcode POST `Origin: https://www.ensem.dev` → 303; main `view_link` host = www; `Origin: https://view.ensem.dev` does NOT pass main's gate. Negatives: env present + role absent ⇒ yaml value; yaml `standalone_role` forged + main env ⇒ main unchanged.

---

## 4. Q2 — API surface (D2=K)

### 4.1 Move/stay/replace table

| Endpoint | Today | SPA usage | Change |
|---|---|---|---|
| `GET /views/public/interactive/{view_id}/state` | token; 200 state JSON; 401/404 | Load on mount + after answer | none — `/state` IS the bootstrap |
| `POST /views/public/interactive/{view_id}/answer` | {question_id, value}; 200; 400; 404 | On choice/custom submit | none |
| `GET /views/public/interactive/{view_id}/detail/{ordinal}` | anonymous; 200 HTML; uniform 404 | Iframe in dialog (K) | none |
| `GET /views/public/interactive/{view_id}/embed/{ordinal}/{embed_index}` | anonymous; 200 HTML | Iframe | none |
| `POST /views/public/interactive/{view_id}/commit` | token; 200; 409; 429 | Commit | none |
| `POST /views/public/interactive/{view_id}/notify` | token; 200; 409; 429; 503 | Notify | none |

### 4.2 D2 options

| Option | Description | Verdict |
|---|---|---|
| **K** | Keep 6 endpoints as-is; detail iframed. | **RECOMMENDED** |
| K+ | Add JSON detail/bootstrap endpoints. | Rejected — collapses to K; `/state` already IS the bootstrap (`live_view_interactive_service.py:1474-1552`) |
| R | Redesign. | Reject |

**Sanitizer boundary is CLIENT-SIDE today.** `render_qa_detail_document` only `html.escape`s the markdown fallback (`live_view_qa_render.py:1441`); marked + DOMPurify are CDN-SRI scripts in the served wrapper (`daemon/services/live_views.py:1769-1778` CDN-SRI constants; `daemon/services/live_view_qa_render.py:1240-1241` SRI script tags). Under K the detail doc keeps its pipeline unchanged. If K+ is ever ruled: raw markdown via `?format=json` + bundled lockfile-pinned DOMPurify; boundary = "SPA is sanitizer of record".

### 4.3 Contracts as consumed by the SPA

All API endpoints under `/views/public/interactive/{view_id}/...`. Token via `X-View-Write-Token` header for state/answer/commit/notify; detail/embed anonymous. `credentials: 'omit'` on all fetches.

| # | Method | Path | Auth | Body | Success (REAL envelope) | Errors | SPA handling |
|---|---|---|---|---|---|---|---|
| 1 | GET | `.../state` | token (header) | — | 200 state JSON (view meta, questions id/ordinal/text/answer_type/required/options/answer, answers, counters, `can_commit`, `answer_set_hash`, `last_notified_*`) — `live_view_interactive_service.py:1474-1552` | 401, 404 | Load signals; 401 → "session expired" |
| 2 | POST | `.../answer` | token | `{question_id, value}` | 200 `{saved_at, counters, can_commit}` | 400, 404 | Update; show 400 |
| 3 | GET | `.../detail/{ordinal}` | anon | — | 200 HTML (detail doc) | uniform 404 | Iframe |
| 4 | GET | `.../embed/{ordinal}/{embed_index}` | anon | — | 200 HTML | uniform 404 | Iframe |
| 5 | POST | `.../commit` | token | — | 200 `{committed_at, answer_set_hash, answers}` — `live_view_interactive.py:1333-1334, :1381` | 409, 429 | Disable on 409; backoff 429 |
| 6 | POST | `.../notify` | token | — | 200 `{notified: true, …, job_id, …}`; dedup → `{notified: false, reason: "no_changes_since_last_notify"}` — `live_view_interactive.py:1506-1516, :1601-1614` | 409, 429, 503 | On 503: commit persisted → "retry notify"; on `notified: false` → "no changes since last notify" |

**Preserved invariants:** dedup via `answer_set_hash` (service :1341-1360); notify NOT atomic with commit; required-answer gate; rate limits.

**Error model:** 401 token stale (`:341-346`); uniform 404 (`:317-338`); 400; 409; 429 + Retry-After; 503. Grant absence on shell load = 200 interstitial (`routers/live_views.py:2888-2896`).

**Versioning:** none; single worker ⇒ shell and API same version; stale tab may 404 on lazy chunks → refresh (accepted cost of R-ASSET-PIN).

### 4.4 SPA state model

- `viewId`, `token` (memory only, from the baked shell; never localStorage/URL/logs).
- `state` signal from `/state`; `selectedQuestion` for the dialog; `saveState` idle/saving/saved/error.
- API client injects `X-View-Write-Token`; `credentials: 'omit'`.
- **No client router**; single document, hash fragments never reach the server.

---

## 5. Q3 — Auth & threat model (D3, D3b)

### 5.1 D3 — token carriage (corrected mechanism)

| Option | Description | Verdict |
|---|---|---|
| **T (token-in-shell, baked)** | Token hash-only in DB (`live_view_interactive_service.py:577`), minted at publish via `create_view` (`live_view_qa.py:656-663`), baked into the published page at render (`:685, :694`; `live_view_qa_render.py:1111-1115`). Serve substitutes ONLY `__CSP_NONCE__` (`routers/live_views.py:374-376`). The shell IS the baked published page. Token lifetime = publish → re-publish; rotation = re-publish. | **RECOMMENDED** |
| C (cookie-session API) | credentials:include; new CSRF surface. | Reject |

**Trust boundary at rest (C9):** the published page file carrying the raw write token sits in the agent-writable `reports` root. **`reports`-root write access IS the trust boundary for token-at-rest**; the SPA does not widen it (same file, same root). Assets stay OFF the reports root and the same discipline extends to the shell (read-only `qa-app` root only).

**Rotate path:** `rotate_token` re-renders the page with the renderer it was published with (`tools/live_view_qa.py:1021`; post template-renderer retirement: shell pages only — legacy template views frozen, §7.3 step 5); the operator-session bypass (the `resolve_views_session` seam, `routers/live_views.py`) is part of the D3/D5a consumer list. **UNKNOWN:** any encrypted raw copy elsewhere → read the publish/mint path (`live_view_qa.py:656-663` + token service write).

### 5.2 D3b — exact shell CSP

**Build constraints:** `optimization.styles.inlineCritical: false` (nonce-less `<style>`), self-hosted fonts, no `'strict-dynamic'`, `ngCspNonce="__CSP_NONCE__"` placeholder, **NO `<base>`** (C4 — `base-uri 'none'` would block it): all asset URLs absolute via `deployUrl: "/views/public/qa-app/"` (root-relative prefix). Fallback if the build proves `<base>` necessary: `base-uri 'self'` + an angular.json pin test. `deployUrl` is UNVERIFIED until the build.

**Shell (no-store):** applies to shell-branch pages only (marker present, §3.3); **template pages keep the EXISTING interactive CSP (`_interactive_csp_value`) byte-for-byte** (no `'self'` in script-src).
```
default-src 'none';
script-src 'self' 'nonce-N';
style-src 'self' 'nonce-N';
img-src 'self' data:;
font-src 'self' data:;
connect-src 'self';
frame-src 'self';
worker-src 'none';
object-src 'none';
base-uri 'none';
form-action 'none';
frame-ancestors 'none'
```
Plus `Cross-Origin-Opener-Policy: same-origin`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`.

- `frame-src 'self'` MANDATORY under K (detail dialog iframes the detail doc).
- `worker-src 'none'` (mermaid ELK worker unsupported; mermaid not in shell under K anyway).
- `connect-src 'self'` only (declared-origin widening dropped).
- Assets (ii): `Cache-Control: public, max-age=31536000, immutable` (hashed chunks) / `no-cache` + ETag (entry) + `X-Content-Type-Options: nosniff` + `Content-Security-Policy: default-src 'none'`; anonymous; read-only root; never `.html`.
- Detail iframe (iii): the detail DOCUMENT's own CSP, unchanged — `_QA_DETAIL_EMBED_CSP_TEMPLATE` (embed modes; `live_view_qa_render.py:1380`) + the `sandbox="allow-scripts"` iframe attribute. (`_EMBED_DOCUMENT_CSP` governs the EMBED route's materialized-mockup bytes, `live_view_interactive.py:245` — corrected citation, Phase 3; re-anchored to the definition line after the F4 re-check, round 2.)
- **`script-src 'self'` precondition = R-SEED-ROOTS (security-package precondition of D3b, §11):** `'self'` admits ANY same-origin script; the premise "only our bundle is same-origin" is **FALSE at base** (`planning`/`designer-artifact` are agent-writable with `allowed_extensions=None` = no extension gate; `.js` serves as `application/javascript`). The real invariant is gate-based: no tool mints a passcode row that grants ANONYMOUS access outside `reports`; `view_link` mints passcode-gated rows for any registered non-reserved root (by-design public sharing), and the anonymous lane for non-`reports` paths is a uniform 404 (leg (x)); `board_link`'s reserved `board` pseudo-root mint is likewise by-design (own gate, never a file lane). Pinned by legs (x)(y)(z) (§3.3 / Phase-3 gate); see also threat #22.

### 5.3 Threat model

| # | Threat | Mitigation | Anchor |
|---|---|---|---|
| 1 | Token exposure (XSS) | Token baked via json.dumps; Angular memory only; nonce CSP; DOMPurify for markdown | `live_view_qa_render.py:1111-1115`; `routers/live_views.py:237-312` |
| 2 | CSRF | Token header + `credentials: 'omit'` + `form-action 'none'`; body-token JSON parse; **harden: JSON-only POST** (NOT enforced today, `live_view_interactive.py:432-450`) | `_extract_token` :453-465; `_authorize` :778-830 |
| 3 | Origin binding / opaque iframe | Top-level (D1a=TL); no `Origin: null` | `live-view-dialog.component.html:69` |
| 4 | Clickjacking | `frame-ancestors 'none'` | `routers/live_views.py:237-312` |
| 5 | XSS / CSP bypass | Nonce script/style; no unsafe-inline; detail doc marked+DOMPurify SRI; **`script-src 'self'` precondition = R-SEED-ROOTS (§11; legs (x)(y)(z) in §3.3)** | `live_view_qa_render.py:1240-1241`; `daemon/services/live_views.py:1769-1778` |
| 6 | Brute force passcode | Fernet, IP-HMAC, bucket 5/5-min, lockout, TTL 24h | `view_passcode_service.py` |
| 7 | Supply chain | Lockfile + npm ci + packageManager pin + .nvmrc v24 | `frontend/package.json:26` |
| 8 | URL/log leakage | Token never in URL; never logged; no-store | harness pins |
| 9 | Mermaid CSP | Mermaid NOT in shell under K; verify the detail iframe renders 12.1.0 under the shell's `frame-src 'self'` + its own CSP — **single Phase-4 probe (build-time; architect §3.8)** (grep: no eval) | `routers/live_views.py:2648-2662` |
| 10 | Cookie scope | Path unchanged; TTL 24h; Secure when declared front | `:1978-1995`; `:2019-2045` |
| 11 | Shell path = page path (O6) | Shell at `/views/public/reports/{rel}` via gated lane; assets anonymous on the exempt root; API token-only | `_serve_resolved_target` :2312-2326; `_grant_cookie_path` :1978-1995 |
| 12 | Mount order (O8) | Order UNCHANGED — interactive router first, live-views catch-all last (`standalone_public_app.py:607-618`); the E9 exemption lives INSIDE `_public_resolve` and adds NO path string; no `StaticFiles`, no `app.mount`, no shared-router route. **The mount-order assertion is R-EQUALITY** (`tests/unit/test_standalone_public_role.py:1203`) — not a mount-order unit test; the E9 8-leg contract (§3.3) covers the asset exemption only. | `standalone_public_app.py:607-618`; `tests/unit/test_standalone_public_role.py:1203` |
| 13 | COOP / opener theft | `Cross-Origin-Opener-Policy: same-origin` | architect §3.4 |
| 14 | Asset-root writability | Read-only root only; `ProtectSystem=full`; never under reports | `daemon/api.py:442-492`; `services/live_views.py:1349-1355` |
| 15 | Service workers | `worker-src 'none'` | mermaid grep |
| 16 | `baseHref` | NO `<base>`; absolute asset URLs via deployUrl; `base-uri 'none'` kept | `frontend/src/index.html` |
| 17 | Traversal on `{path:path}` | Containment, is_file, 32 MiB, closed MIME map, uniform 404 | `services/live_views.py:1333-1347` |
| 18 | Forwarded-scheme trust | `FORWARDED_ALLOW_IPS` empty → uvicorn trusts nobody (`standalone_mode.py:470-502`) → `Secure` cookie can be wrong behind the proxy. Deploy gate: verify in unit/env, record inbound Host, block promote if unset. | `:464-467`, `:470-502` |
| 19 | Unlimited `/state` `/answer` | Single worker, `MemoryHigh=1G`; no limiter today → **RULED: per-view limiter on `/state`/`/answer` (build-lane; architect delta 18)** | `live_view_interactive.py:978-1046` |
| 20 | `no-store` at edge | Must hold at the edge, not just origin | `routers/live_views.py:377-389` |
| 21 | Raw token at rest (R-TOKEN) | Hash-only DB; baked page; lifetime publish→re-publish; **reports-root write access = the trust boundary (C9)** | `live_view_qa.py:685,694`; `live_view_interactive_service.py:577` |
| 22 | Marker forging (shell marker) + `'self'` widening | An author who can write the page file can already inject scripts — reports-root write access remains the trust boundary (C9); the marker only selects WHICH CSP applies. **Real invariant (B3):** no tool mints a passcode row that grants ANONYMOUS access outside `reports`; `view_link` mints passcode-gated rows for any registered non-reserved root (by-design public sharing), and the anonymous **FILE lane** — the `/views/public/{root}/{rel}` catch-all — for non-`reports` paths is a uniform 404 (leg (x)); `board_link`'s reserved `board` pseudo-root mint is likewise by-design (own gate, never a file lane) (the `passcode_service.mint` call in `daemon/tools/live_view_qa.py`; `daemon/tools/view_write.py:1-17, :873-889`; `daemon/tools/live_views.py` view_link; `daemon/tools/board_link.py` board_link) and the edge routes only `/views/public` ⇒ every non-`reports` file-lane path without a row is a uniform 404 (gate #3, `daemon/routers/live_views.py`); `reports` is html-only (`daemon/api.py:486`); the only other anonymous FILE-lane surface is the E9-exempt `qa-app` root (allow-listed extensions, read-only). **Carve-out named explicitly (S4, round 2):** the vendored mermaid asset alias `/views/public/assets/mermaid/mermaid.min.js` IS anonymous script-MIME outside both `reports` and `qa-app` — it is a DEDICATED ROUTE (immutable, hash-pinned vendored bundle, own handler), never a file-lane path, so the file-lane invariant does not govern it and it is not a `'self'` widening. `'self'` in the shell's script-src is therefore structurally required (lazy chunks) and is NOT fixable by dropping it — D3b is not weaker for the shell than the template CSP is for a template, PROVIDED the passcode-row exhaustiveness + operator-bypass legs (x)(y)(z) hold. | `daemon/tools/live_view_qa.py` (the mint call); `daemon/tools/view_write.py:873-889`; `daemon/routers/live_views.py` (gate #3); `daemon/api.py:486` |
| 23 | Cache-header merge | Immutable must OVERRIDE `_HARDENING_HEADERS` `private, max-age=60`; merge-order test | `routers/live_views.py:156-159` |
| 24 | Asset lane CSP | `_raw_lane_csp_headers` = `{}` for non-reports roots → set `default-src 'none'` explicitly | `:202-203` |
| 25 | Non-media ETag | `.js/.css/.woff2` lack ETag (`_fd_read` :2292; plain Response :2328-2337) → add ETag on the non-media path | `:2292`, `:2328-2337` |

### 5.4 "Unchanged in substance"

Not changed: passcode generation/verification, IP-HMAC, bucket, lockout, TTL, cookie name/attrs, token generation, sha256 storage, constant-time verify, `rotate_token`, the ENSEMBLE-54 write fence (`view_write.py:722-760`), 7 tables, 6 endpoint contracts, dedup hash, required-answer gate, rate limits, uniform 404s, embed CSP. Only the rendering layer (template → Angular shell+dialog) and the payload (bundle) change.

---

## 6. Q4 — Build & dependency budget (D4, D4b, D4c)

### 6.1 D4 — build home

| Option | Description | Verdict |
|---|---|---|
| **W** | Second project in `frontend/` workspace. | **RECOMMENDED** |
| Q | Separate top-level `qa-app/`. | Reject |

**Layout:** `frontend/projects/qa-app/` (workspace `newProjectRoot: "projects"`, `frontend/angular.json:8`). **outputPath INSIDE `frontend/dist/frontend/browser/qa-app`** so the existing FE copy block (`stage.sh:664-665`) picks it up. Note `deleteOutputPath` defaults true and the qa-app `outputPath` sits UNDER the frontend project's output tree (parent/child paths — not a shared outputPath), so a clean of the parent can delete the qa-app output → guard target = the qa-app output html (`index.html` under qa-app's `outputPath`; canonical relative path pinned by one Phase-4 build check — likely `browser/index.html`; UNKNOWN until verified).

**Angular entry:** `@angular/build:application`; `outputHashing: "all"`; budgets **initial 400 kB warn / 1 MB error** (explicitly TIGHTER than the house defaults 1 MB warn / 6 MB error, `frontend/angular.json:63-75`; the architect's pre-ruling "500 kB/2 MB" figure is SUPERSEDED); anyComponentStyle 8/24 kB; `deployUrl: "/views/public/qa-app/"`; **NO `<base>`** (absolute URLs; C4); **no client router**; `optimization.styles.inlineCritical: false`; self-hosted fonts; no `security.autoCsp` (it exists, hash-based, default false — do NOT enable alongside the nonce design). Consider `subresourceIntegrity` for the entry script (O20).

**R-ASSET-PIN mechanism (Phase 4 build step, no fallback):** under `outputHashing: all` there is no named-stable mechanism today. Add a **post-build stable-entry step**: copy the hashed entry JS + entry CSS to unhashed names (`entry.js`, `entry.css`) and rewrite the shell `index.html` copy to reference them by absolute `/views/public/qa-app/` URLs; lazy chunks keep hashed names (immutable). Guard test: the shell html references only the stable entry names; `entry.*` served `no-cache` + the C5.3 ETag. **The build gate FAILS if the step is absent** (closes O19).

**Bundle-missing behaviour:** a shell-published view whose bundle is missing serves a **static "SPA unavailable" notice + loud boot log** (boot-time bundle check) — never the template renderer (token not recoverable at serve under D5a = publish-time selection); under F, boot refusal. **Notice headers (architect §3.6):** HTTP 200; `Cache-Control: no-store`; `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'` (static HTML — no scripts, no inline style attributes ⇒ no nonce and no `'unsafe-inline'`); `X-Content-Type-Options: nosniff`; `Referrer-Policy: no-referrer`.

**Runtime discovery:** `<BASE_DIR>/frontend/dist/frontend/browser/qa-app/` (`daemon/api.py:183-188`); cwd = install root (`ensemble-views.service:100-104`). Registration must precede the lifespan service build (`daemon/standalone_public_lifespan.py:310`) — "registered at factory time" is not accurate.

### 6.2 Build script integration

- Second target `qa-app` in `angular.json`; build each project explicitly (`ng build frontend && ng build qa-app`).
- **`npm ci` labelling:** `Makefile:203` is `npm install && npm run build` TODAY; `scripts/upgrade/_build_frontend.sh:85` runs a bare `npm run build` and installs nothing. The `npm ci` switch is a PROPOSED build-lane change that belongs in one of those two places (state it, don't call it precedent).

### 6.3 stage.sh integration

- Existing FE copy block (`:664-665`) already copies `frontend/dist/frontend/browser` → the bundle rides along.
- Add ONLY a required-source guard (exit-78 family, `:356-380`) — guard target = the qa-app output html (`index.html` under qa-app's `outputPath`; canonical relative path pinned by one Phase-4 build check — likely `browser/index.html`; UNKNOWN until verified).
- **Drop** any duplicate tree-hash leg (the FE tree already rides the provenance/integrity loop, `:372-391`).

### 6.4 Sidecar asset lane

Per §3.3: sidecar-only `qa-app` root registration + root-keyed exemption branch + guard chain; no new path strings; headers per C5; `woff2` MIME; ETag on non-media; merge-order test; 8-leg test contract.

### 6.5 D4b — mermaid (V, detail iframe only)

| Option | Description | Verdict |
|---|---|---|
| **V (vendored)** | Vendored mermaid 12.1.0 stays in the detail doc; the SPA shell loads no mermaid. | **RECOMMENDED** |
| B (bundled) | Lazy bundled chunk (only if B is ruled: budget re-cut). | Alternative |

### 6.6 D4c — reproducibility

- `npm ci --prefer-offline`; `corepack enable`; keep `packageManager: npm@10.9.4` (`package.json:26`).
- **`.nvmrc` → v24 major pinned; exact version recorded at build-lane start.** `.nvmrc` is absent today; the host has only v24.21.0/v24.23.0; lockfile `@angular/build` 21.2.6 engines `^20.19.0 || ^22.12.0 || >=24.0.0` → v24 satisfies. **U12 CLOSED.**
- Offline via `~/.npm` (1.7G). No CI; builds are local.
- No new deps beyond frontend's existing set. `dompurify` presence UNKNOWN (only matters if K+).

### 6.7 D7b — disk re-check gate (not a blocking precondition today)

Disk **re-measured 04:31:32Z: 29G avail / 230G (88% used)** → ABOVE the 12 GiB convention today. Caveat: the stage-tree close-gate census legs currently refuse every candidate → do NOT assume that lane clears space. Rewrite as a **delivery-time re-check**: measure `df` before the npm build and before `stage.sh`; keep the disk-hygiene rule. Owner/timing = Emperor decision (§12).

---

## 7. Q5 — Coexistence & migration (D5, D7)

### 7.1 D5 — publish-time dual-serve (D5a = publish-time selection, DECIDED)

| Option | Description | Verdict |
|---|---|---|
| **U (publish-time dual-serve)** | Views published during soak are SPA shells; template-published legacy views are untouched. | **RECOMMENDED** |
| F | Publish-side renderer-selector DEFAULT flip (`template` → `shell`) at publish — not a serve-time flag, not a flip of existing pages. | Deferred (the Phase-9 step = template retirement) |
| V | Per-view renderer column (schema change). | Reject (D6=0) |

**D5a = publish-time selection: an explicit renderer selector at publish (`template` | `shell`); DEFAULT during soak = `template`; the Phase-9 flip changes the default to `shell`; legacy published views are never converted (C7).** Legacy views stay templates unless individually re-published. (b) serve-time token extraction is rejected (regex over an agent-writable file recovering a bearer secret per request); (c) encrypted raw-token persistence is rejected (conflicts D6=0). **`?spa` is MEANINGLESS under (a) → REMOVED from the design**; E8 (`?spa` param name) is MOOT/CLOSED. Template-hit (selector `template` = the default) renders byte-for-byte as today; the grant cookie Path is unchanged (query-insensitive, `_grant_cookie_path :1978-1995`, `:1984-1993`).

**Shell-vs-template discriminator = the SHELL MARKER (ruled default; full spec in §3.3 condition 1).** The shell renderer emits `<meta name="ensemble-view" content="spa-shell">` in `<head>` before any `<script>`; the template renderer emits none. (Publish-side contract; the serve-side sniff is content-level within the first 64 KiB — accepted.) The hook sniffs the first 64 KiB: marker present → shell branch (`_shell_csp_value(nonce)` = D3b policy + no-store/COOP/nosniff/referrer-policy); marker absent → today's template branch byte-for-byte; sniff error → template branch (fail-closed). Test pair t1-t5 and the rotate-token rule (`_rewrite_published_page` re-renders with the same renderer, same view_id, same rel path) are in §3.3.

**C7 data consequence (state explicitly):** re-publish always calls `create_view` (`live_view_qa.py:656`) → **NEW view_id and token** (`live_view_interactive_service.py:576-577`); answers/commits keyed by view_id do NOT carry over; the old row stays → path lookup (`find_view_by_path`, `live_view_interactive_service.py:628-638`) returns an arbitrary one. Conversion = new view id, answers/history restart, old rows orphaned. **RULE: in-flight views are never converted.** (Post template-renderer retirement: legacy template views are frozen for rotation — §7.3 step 5.)

**Rotation / bypass consumers:** rotate-token re-renders with the SAME renderer the page was published with — a shell page → shell renderer, same view_id, NEW token baked (`live_view_qa.py:1021`); a legacy template page keeps its template rotate path **only until the template renderer is retired** (§7.3 step 5 — after retirement legacy template views are **frozen** for rotation: rotation = re-publish as a shell, which converts — C7); operator-session bypass (the `resolve_views_session` seam, `routers/live_views.py`) must be covered by D3/D5a.

**Retirement consumers:** production `live_view_qa.py:355,359` (`_rewrite_published_page`) and `:685,694` (publish); tests `tests/browser/serve_qa_fixture.py:512,714`, `tests/unit/routers/test_live_view_interactive_csp.py:792-794`, `tests/unit/services/test_live_view_qa_render.py` (8+ sites). Must survive: `render_qa_detail_document` (`:1405`), `_EMBED_DOCUMENT_CSP` + embed endpoint, the markdown wrapper, `_interactive_page_response` + `_interactive_csp_value`, `find_view_by_path`, the 6 endpoints. Publish must keep creating the page file (the passcode row + resolver target it).

### 7.2 D7 — overlay fix (T, CSP-only)

| Option | Description | Verdict |
|---|---|---|
| **T (stepping stone)** | Ship it; superseded later; parts reusable. | **RECOMMENDED** |
| W (withdraw) | Wasted once SPA lands. | Reject |

**Evidence:** tip `0daf8e62f`, 2 files (`routers/live_views.py` 13±, CSP test 61±), parent = base, CSP-only, ONE directive append `frame-ancestors 'none'; frame-src 'self'`, **NO modal in the commit**. T wins on Risk+Cost (architect §3.7). There is **no "detail UX improves now" claim** — the modal follow-up is commission-or-drop (§12).

### 7.3 Migration sequence

| # | Step | Trigger | Owner | Verification | Rollback |
|---|---|---|---|---|---|
| 1 | Build the SPA | Security package approved (Phase 0) | build lane | Phase-4 build green + stable-entry guard green | drop the build (no runtime effect) |
| 2 | Stage + promote | Build green + disk floor (D7b) | Emperor's ceremony | staged payload carries the qa-app output html; staged-release boot smoke | promote rollback (release) |
| 3 | Soak: publish NEW views as SPA shells (selector `shell` at publish; default stays `template`) | promote landed | devops + agents | soak-exit criteria (§12 item 11) | selector default back to `template` (publish-side, no code) |
| 4 | Phase-9 flip: renderer-selector DEFAULT → `shell` | E3 evidence bar met (soak-exit met; N shell-published views with zero error responses; template-selector regression green) | **Emperor** | template-selector regression green; template hit still byte-for-byte | release rollback (code-only, D6=0) + selector default back to `template` |
| 5 | Retire the TEMPLATE renderer | Phase-9 flip shipped + template no longer the default + **legacy-template-view rotation FREEZE recorded (W3-B1 ruling)**: from this step on a legacy (never-converted) template view has **no token-rotation path** — the ONLY rotation is re-publishing it as a shell, which converts it (new view_id, answers restart — C7); the flip-day inventory of still-active legacy template views is recorded at the ceremony | devops | template routes 404 (uniform); `_rewrite_published_page` template branch deleted with `render_interactive_page`; `rotate_token` handles shell pages only (same renderer, same view_id, NEW token baked); flip-day legacy-template inventory present | release rollback (code-only, D6=0) |
  **✅ EXECUTED by S2 (2026-12-21, qa-more-detail-shell-default):** the template renderer is deleted and legacy views convert LAZILY at read time (serve-only, no mint, hash-verified) instead of 404-ing; the rotation freeze became a typed refusal (see §7.3 :416). The uniform-404 and "flip-day inventory" verification text above describes the pre-S2 expectation, not what S2 shipped (S2-design.md D1/D6).
**Retirement scope (B5):** F is a **publish-side DEFAULT switch of the renderer selector** — NOT a serve-time flag, NOT a global flip of existing pages; legacy views stay templates or are individually re-published (C7). When the TEMPLATE renderer is retired, **ITS** publish-time baking is deleted with it — the **SHELL** renderer keeps baking (D3=T: token hash-only in DB, baked at publish). Deleting the template renderer's publish-time baking is therefore NOT a generic step; it is scoped to the template renderer only.

**Legacy template-view token rotation after retirement (W3-B1 ruling, post-cap approver fix — ONE decision):** after the TEMPLATE renderer is retired, legacy (never-converted) template views are **FROZEN for token rotation** — no rotate path exists for them. The ONLY rotation path for a legacy template view is **re-publishing it as a shell**, which converts it (**new view_id, answers restart — C7**). This is the Phase-9 gate condition: the flip ceremony records the flip-day inventory of still-active legacy template views and accepts the freeze. `rotate_token` / `_rewrite_published_page` keep ONLY the shell branch post-retirement (the template branch is deleted together with `render_interactive_page`); shell rotation still re-renders the shell with the SAME renderer and the SAME view_id, baking the NEW token. Cross-ref: §10.1 rollback rows 4/5.
  **➕ W3-B1 additive amendment (S2, 2026-12-21):** the freeze is now ENFORCED as typed refusals, not merely documented: `legacy_view_rotation_frozen` (legacy view not yet converted), `rotation_deferred_in_flight` (quotes the pending-since timestamp; the idle predicate is re-checked, and a now-idle view converts first so it never deadlocks), `rotation_target_unreadable`. A refused rotate leaves the on-disk page bytes byte-identical and the token hash unchanged. Recovery: open the view once on the views origin (the ≥24 h idle gate must pass), then rotate. The classifier `_classify_view_for_rotate(view, target)` runs DB-first and is lifted BEFORE `service.rotate_token` (S2-design.md D6.3).
**NOTE 2026-12-20 (commission qa-more-detail-shell-default, Emperor directive verbatim: 'you can remove the old qna template, the one that we already have new angular UI shell look better anyway'):** EXECUTED: step 4 (default → shell + typed refusal of 'template') landed on origin/latest; E3 evidence recorded (shell live since v0.32.102; 3 shell-published views; bundle-missing degradation exists and is pinned by tests/unit/routers/test_live_views_spa_shell.py). Step 5 (template renderer retirement + lazy conversion of legacy views) is NOT executed by that commission — tracked as a follow-up under the front door's rulings R1–R4 (token continuity, host fallback, lazy read-time conversion, in-flight renderability). Flip-day legacy-template inventory (read-only, 2026-12-20): 8 template-era views (5a0a8737 7 answers, 96a19721 4, e59ef2e3 4, 1f14e74c 3, cfeab967 0, a6c9a12c 0, 97855eeb 0, e2dcdfad 0) and 3 shell views (8d3bfbb8, 1376bd0e, e4aa6ade).

---

## 8. Q6 — Data (D6=0)

| Option | Description | Verdict |
|---|---|---|
| **0 (no schema change)** | 7 tables suffice. | **RECOMMENDED** |
| + | Name the column (only if D5=V). | N/A |

**Verdict: 0.** The 7 tables and 6 endpoints cover state/answer/commit/notify/detail/embed. The SPA consumes them unchanged. No migration.

---

## 9. Component set (Angular SPA)

- **Shell page** (`qa-shell.component`): renders title + question list; signals; token from the baked shell.
- **Question card**: collapsed excerpt + "more detail" action + answer input.
- **Detail dialog** (Material `MatDialog`): iframes the detail doc (K); fullscreen toggle.
- **No mermaid in the shell** (D4b=V; mermaid lives in the detail doc; the detail iframe is verified under the shell's `frame-src 'self'` + its own CSP — **single Phase-4 probe, build-time; architect §3.8**).
- **Choice inputs**: single/multi select; custom answer input.
- **Commit + notify bar**: single commit + notify; save-state indicator.
- **Error states**: 401, 409, 429, 503, no_changes, offline, interstitial.
- **Responsive/mobile**: Material + CDK; viewport meta; touch targets.
- **A11y**: keyboard nav, dialog focus management, ARIA, contrast; Playwright + axe-core.
- **State**: signals; token in memory; API client injects the header; `credentials: 'omit'`.
- **Routing**: no client router; single document at `/views/public/reports/{rel}`.

---

## 10. Phases table (relaxed DAG)

| # | Phase | What | Why | Size | Deps | Gate |
|---|---|---|---|---|---|---|
| 0 | Design + approval | This plan + decisions.md + architecture-recommendation.md | Security design approved before build | S | — | **Front door approves SECURITY design** |
| 1 | D7b disk re-check | Measure `df` before npm build and before `stage.sh` (29G avail today; keep the 12 GiB rule) | Delivery-time gate | S | — | Disk check |
| 2 | D1b origin carve-out (CO) | trusted_front-shape carve-out reading the role env itself; yaml stays main's default; wrapper `ALLOWED_ENV_NAMES` + `UNIT_OWNED_ENV_NAMES` + unit `Environment=`; probe set incl. main regression | Correctness for view.ensem.dev | S | Phase 0 | Probe; promote blocked if the wrapper/unit edit is absent |
| 3 | Sidecar serving + shell + asset lane | (a) replicate reports-root injection in the sidecar lifespan; (b) pre-build probe "a granted template page serves 200 from 9850"; (c) register sidecar-only `qa-app` root (read_only=True, exact payload path) + root-keyed exemption branch + guard chain + 8-leg tests; (d) immutable/no-cache headers overriding `_HARDENING_HEADERS`, explicit `default-src 'none'`, ETag on non-media, `woff2` MIME; (e) shell-marker discriminator + `_shell_csp_value` + shell branch in `_interactive_page_response` + rotate-token same-renderer rule; (f) CSP headers; (g) order-unchanged assertion + whole-daemon negative sweep (no `StaticFiles` / no `app.mount` anywhere under `daemon/` — verified today ONLY at the sidecar factory `:553-618`; the build lane runs the sweep, since grep_files is stale-tree-bounded and the shell was RAM-refused); (h) test pair t1-t5; **(i) D3b precondition legs (x)(y)(z)** — (x) an agent-planted `.js` under `planning`/`designer-artifact` is NOT fetchable anonymously via `/views/public/**` (uniform 404); (y) no tool mints a passcode row that grants ANONYMOUS access outside `reports`; `view_link` mints passcode-gated rows for any registered non-reserved root (by-design public sharing), and the anonymous lane for non-`reports` paths is a uniform 404 (leg (x)); `board_link`'s reserved `board` pseudo-root mint is likewise by-design (own gate, never a file lane) (census of `passcode_service.mint` callers) — **owner: build lane; HARD GATE (no promote without it)**; (z) the operator-session bypass must not serve script-MIME files from non-`reports` roots on the SIDECAR origin (host-only cookie / session verifier not wired / else refuse script MIME outside `reports`) — **gated on O9 (`FORWARDED_ALLOW_IPS` deploy gate verified before promote)** | Core of same-origin | M | Phase 0 (build-parallel with Phase 2) | 8-leg tests + t1-t5 + (x)(y)(z) + **whole-daemon negative sweep** (no `StaticFiles` / no `app.mount` anywhere under `daemon/`) green + **R-ASSET-PIN stable-entry mechanism named** (`entry.js`/`entry.css` via the Phase-4 post-build step; no fallback); **VERIFICATION gate requires Phase 2 landed** (passcode POSTs need the trusted origin) |
| 4 | Angular app (W) | `frontend/projects/qa-app/`; outputPath inside the existing FE tree; deployUrl absolute; no `<base>`; budgets 400 kB/1 MB (tighter than house 1 MB/6 MB); `optimization.styles.inlineCritical: false`; self-hosted fonts; required-source guard; post-build stable-entry step (no fallback); **D7b `df` measured BEFORE the npm build** (29G avail today; keep the 12 GiB rule) | UI | M | Phase 0 (parallel with 2,3,5,7); D7b `df` before the npm build | Build green; stable-entry guard green |
| 5 | API K+ (deferred — only if K+ is ruled) | `?format=json` + bundled DOMPurify | Better mermaid UX | S | Phase 0 (parallel) | Only if K+ |
| 6 | Stage integration | Required-source guard; guard target per §6.3 — canonical path pinned by the Phase-4 build check; bundle rides the FE copy block; **D7b `df` measured BEFORE `stage.sh`** | Ship in payload | S | Phase 1,4 | stage.sh guard (`:356-380`, exit-78) green + staged payload contains the qa-app output html + staged-release boot smoke |
| 7 | Overlay fix (stepping stone) | Ship the CSP-only fix; modal = commission-or-drop | Interim UX | S | Phase 0 (parallel) | overlay CSP test green (`frame-src 'self'` appended; template bytes otherwise byte-for-byte) |
| 8 | Soak: publish SPA shells | NEW views published as SPA shells (marker); legacy untouched; no `?spa`; the detail iframe renders under the shell's `frame-src 'self'` + its own CSP during soak | Migration without removal | S | Phase 6, {2,3,5} | Soak evidence |
| 9 | Deferred retirement (F step) | **Publish-side DEFAULT switch of the renderer selector** (`template` → `shell`); NOT a serve-time flag, NOT a global flip of existing pages; legacy views stay templates or are individually re-published (C7); when the TEMPLATE renderer is retired, ITS publish-time baking is deleted with it — the SHELL renderer keeps baking (D3=T) | Cleanup | S | Phase 8 | **E3 evidence bar**: soak-exit met; N shell-published views with zero error responses; template-selector regression green. **PRECONDITION (W3-B1):** flip-day inventory of still-active legacy template views recorded + **rotation-freeze accepted** — after retirement a legacy template view has NO token-rotation path; the only rotation is re-publishing it as a shell (new view_id, answers restart — C7). **Owner: Emperor.** **Rollback:** release rollback (code-only, D6=0) + selector default back to `template` |

**Hard deps:** `0→{2,3,4,7}` (+ `5` only if K+ is ruled); `4→6`; `1→6`; `6→8`; `{2,3}→8` (+ `5` only if K+ is ruled); `8→9`. **Parallel-after-approval:** `{2 ∥ 3 ∥ 4 ∥ 7}` (+ `5` only if K+ is ruled) + `1` anytime before 6. **Critical path:** approval → 4 → 1 → 6 → ceremony → 8. **Phase 5 is DEFERRED — only if K+ is ruled.** **Phases 2 and 3 are BUILD-parallel, but the Phase-3 VERIFICATION gate requires Phase 2 landed** (the passcode POST probes need the trusted origin) — stated identically in the Phase-3 row and here. **D7b:** `df` is measured before the Phase-4 npm build AND before the Phase-6 `stage.sh` (the disk floor gates both delivery points).

**Host-side note:** the wrapper `UNIT_OWNED_ENV_NAMES` + unit `Environment=` edit is OUTSIDE the release payload; the promote runbook must name it and the operator; rollback does not un-edit it.

### 10.1 Rollback (consolidated)

| # | Surface | Rollback mechanism | Notes |
|---|---|---|---|
| 1 | Release | `promote` back to the previous release | Standard promote rollback |
| 2 | Host-side D1b edit | **NOT un-done by a release rollback** (E6) | The wrapper `UNIT_OWNED_ENV_NAMES` + unit `Environment=` edit persists; operator must revert it manually |
| 3 | E9 asset exemption | Remove the root-keyed exemption branch + the `qa-app` root registration | Code rollback covers it; the test contract reverts too |
| 4 | D5a publish semantics | Re-publish: **conversion = new view id** (answers/history restart; old rows orphaned) | In-flight views are never converted; old published files stay templates. **Post-Phase-9 freeze (W3-B1, §7.3 step 5):** a legacy template view has NO token-rotation path — rotating = this re-publish (conversion, C7). ⚠️ SUPERSEDED by R4 (S2, 2026-12-21): "in-flight views are never converted" no longer holds — the idle gate may delay PERSISTING, never RENDERING; no session is cancelled and no pending/committed answer set is touched (S2-design.md D5). The C7 sentence (a re-publish mints a new view id and orphans answers) remains TRUE of the publish-time path. |
| 5 | Asset-root registration | Remove the sidecar-only `qa-app` root registration | Assets 404; the hook serves the static unavailable notice + loud log (template re-render unavailable under D5a = publish-time selection). **Related freeze (§7.3 step 5, W3-B1):** post-Phase-9 a legacy template view has no rotation path; rotation = re-publish as a shell (C7). |

---

## 11. Risk register

| ID | Risk | L | I | Mitigation | Anchor |
|---|---|---|---|---|---|
| R-TOKEN (🔴) | Raw token hash-only in DB, baked at publish → no per-request injection | High | High | Shell IS the baked page; lifetime publish→re-publish; rotate = re-publish; reports-root write = trust boundary | `live_view_qa.py:656-663, :685,694`; `live_view_interactive_service.py:577` |
| R-ASSET-WRITABLE (🔴) | Asset-root writability → executable content + SW scope + cache poisoning | Medium | High | **RULED:** `read_only: bool` field on `LiveViewsRootConfig`; exemption REFUSED unless `read_only` is set AND the path is exactly the release-payload `qa-app` dir (leg (viii)); never under reports; `ProtectSystem=full` | `daemon/config.py:6127-6205`; `daemon/api.py:442-492`; `services/live_views.py:1349-1355` |
| R-EQUALITY (🔴) | Byte-identical equality test pushes new shared-router paths onto MAIN anonymously | High | High | No new route; fallback = explicit test-contract change; H only if both refused | `tests/unit/test_standalone_public_role.py:1203` |
| R-D1B-SHAPE (🔴) | Bind-key mirror strips main's `www`; missing wrapper half → all passcode POSTs 403 | Medium | High | trusted_front shape; env-resolved role gate; wrapper both lists + unit env; probes | `daemon/config.py:11198-11251`; `ensemble-views:137-156, :169-175` |
| R-MERMA-CSP (🔴) | Mermaid-in-shell vs nonce-only style-src self-contradictory | High | High | D2=K (mermaid in detail iframe) | `routers/live_views.py:1976-1998, :2012-2022` |
| R-ASSET-PIN (🔴) | Baked shell pins hashed asset URLs at publish; a release flip 404s them | Medium | Medium | **RULED:** stable unhashed entry (`entry.js`/`entry.css` via the Phase-4 post-build step, no fallback) + `Cache-Control: no-cache` + ETag on the entry (C5.3) + immutable hashed chunks. Reject manifest substitution and re-publish-on-promote (hits C7). Accepted cost: stale tabs break on the next lazy-chunk load. | architect §5 |
| R-MARKER (🔴) | Shell-vs-template discriminator undefined under D6=0 | High | High | **RULED:** shell marker `<meta name="ensemble-view" content="spa-shell">` sniffed in the first 64 KiB; template branch byte-for-byte; fail-closed on sniff error; t1-t5 tests | §3.3; `routers/live_views.py:315-389` |
| R-ASSET-GATE (🔴) | `_public_resolve` gate #3 needs a passcode row per `(root, rel)`; injected root has none → 404 | High | High | **RULED two-part:** sidecar-only root registration (read_only=True, exact payload path) + root-keyed exemption branch; 8-leg test contract (§3.3); **(viii)** = a root without `read_only` (or any other path) cannot obtain the exemption → uniform 404 (closes R-ASSET-WRITABLE) | `routers/live_views.py:2756-2765`; `view_passcode_service.py:637-649` |
| R-DUAL-TOKEN (🔴) | `?spa` needs the raw token that lives only in the template file | High | High | **RULED (a):** publish-time selection; `?spa` removed; in-flight views never converted; conversion = new view id (C7) | `live_view_qa.py:656` |
| R-SIDECAR-REPORTS (🔴) | Sidecar has no `reports` root at base → granted Q&A page 404s on 9850 | High | High | Replicate the injection in the sidecar lifespan; probe "granted template page 200 from 9850" | `daemon/standalone_public_lifespan.py:310-317`; `daemon/api.py:442-492` |
| R-FORWARDED-IPS (🟡) | `FORWARDED_ALLOW_IPS` unverified → wrong `Secure` cookie behind the proxy | Medium | Medium | Deploy gate: verify unit/env, record inbound Host, block promote if unset | `standalone_mode.py:470-502` |
| R-COOP (🟡) | Missing COOP → opener token theft on reports pages | Medium | Medium | `Cross-Origin-Opener-Policy: same-origin` | architect §3.4 |
| R-INLINE-CSS (🟡) | `optimization.styles.inlineCritical` nonce-less `<style>`; third-party fonts | Medium | Medium | `false`; self-host fonts | architect §3.5 |
| R-RATE-LIMIT (🟡) | Shared bucket behind proxy; `/state` `/answer` unlimited | Medium | Medium | Document; **RULED: per-view limiter on `/state`/`/answer` (build-lane)** | architect §3.4 |
| R-ANON-DETAIL (🟡) | detail/embed anonymous by URL; content-type-blind POST; edge no-store; forwarded-proto | Medium | Medium | JSON-only POST hardening; no-store at edge | architect §3.4 |
| R-BASEHREF (🟡) | `<base href="/">` → chunks 404 under the prefix | Medium | Medium | Absolute URLs via deployUrl; NO `<base>`; keep `base-uri 'none'` (verify one build) | `frontend/src/index.html` |
| R-SEED-ROOTS (🔴, D3b precondition) | **Premise FALSE at base:** seed roots `planning` (`daemon/config.py` `_seed_phase1_roots`) and `designer-artifact` (same seeder) are **agent-writable** with `allowed_extensions=None` = no extension gate (`config.py:6184-6191`; `daemon/services/live_views.py:1349-1355`) and `.js` serves as `application/javascript` (`services/live_views.py:188`) → could a script MIME be served on the public lane? | Medium | High | **Re-graded from (note)/Low to a security-package PRECONDITION of D3b (Phase-3 gate).** The real invariant is **gate-based, not extension-based**: no tool mints a passcode row that grants ANONYMOUS access outside `reports`; `view_link` mints passcode-gated rows for any registered non-reserved root (by-design public sharing), and the anonymous **FILE lane** (the `/views/public/{root}/{rel}` catch-all) for non-`reports` paths is a uniform 404 (leg (x)); `board_link`'s reserved `board` pseudo-root mint is likewise by-design (own gate, never a file lane) (the `passcode_service.mint` call in `daemon/tools/live_view_qa.py`; `view_write.py:873-889`; `live_views.py` view_link; `board_link.py` board_link) and the edge routes only `/views/public` ⇒ every non-`reports` file-lane path without a row is a **uniform 404** (`daemon/routers/live_views.py`, gate #3); `reports` is html-only (`daemon/api.py:486`). **Carve-out named explicitly (S4, round 2):** the vendored mermaid asset alias `/views/public/assets/mermaid/mermaid.min.js` IS anonymous script-MIME outside both — a DEDICATED ROUTE (immutable, hash-pinned vendored bundle, own handler), never a file-lane path; the file-lane invariant does not govern it and it is not a `'self'` widening. Pinned by legs (x)(y)(z): (x) an agent-planted `.js` under `planning`/`designer-artifact` is NOT fetchable via the anonymous file lane (uniform 404); (y) the mint-caller census (9 sites / 4 files) is PINNED by `tests/unit/tools/test_live_view_qa_mint_census.py` as a drift alarm against the corrected invariant above — **owner: build lane; HARD GATE (no promote without it)**; (z) the operator-session bypass (the `resolve_views_session` seam, `routers/live_views.py`) must not serve script-MIME files from non-`reports` roots on the SIDECAR origin — verify the operator session cookie is host-only (`www`) / not Domain-scoped and/or the sidecar lifespan does not wire the session verifier; if reachable, the bypass must refuse script MIME outside `reports` — **gated on O9/O22 (`FORWARDED_ALLOW_IPS` deploy gate verified before promote)**. `'self'` is structurally required (lazy chunks) — not fixable by dropping it. | `daemon/config.py` (`_seed_phase1_roots`); `daemon/tools/live_view_qa.py` (the mint call); `daemon/tools/view_write.py:1-17, :873-889`; `daemon/routers/live_views.py` (gate #3 + the `resolve_views_session` seam) |
| R-RENDERER-DIVERGE (🟡) | Two renderers diverge during soak | Medium | Low | K keeps one detail-doc contract | architect §3.7 |
| R-OVERLAY-NOVALUE (🟡) | Overlay branch delivers no user value yet (CSP-only) | Medium | Low | Commission or drop the modal | `0daf8e62f` |
| R-STALE-TAB (🟡) | Stale-tab lazy-chunk 404 after promote | Low | Low | Accepted cost of R-ASSET-PIN; document refresh | architect §3.1 |
| R-NO-CSP-SINK (🟡) | No CSP report sink | Low | Low | Defer; logging clean | architect §3.4 |
| R-JSON-POST (note) | JSON-only POST hardening NOT enforced today | Medium | Low | **RULED:** build-lane hardening — reject non-JSON content types on the three POSTs (`live_view_interactive.py:432-450`) | :432-450 |
| R-DOMPURIFY (note) | dompurify presence UNKNOWN | Low | Low | Only if K+ ruled | frontend deps |

---

## 12. Open questions for the Emperor (decisions.md IDs + architect §6)

1. **D1b (CO)** — Confirm the trusted_front-shape carve-out with the mandatory wrapper half. **Acceptance probe (B2 — the shell CSP is `connect-src 'self'`, so the declaration is observed where it lives):** (a) sidecar boot line `role=public-surface … external_base_url=https://view.ensem.dev` (`standalone_public_app.py:665-680`); (b) the TEMPLATE page CSP `_interactive_csp_value` (`routers/live_views.py:259-303`) names `https://view.ensem.dev`; (c) passcode POST `Origin: https://view.ensem.dev` → 303 / `Origin: https://www.ensem.dev` → 403; (d) main regression probes unchanged (boot line `www`; main CSP `www`; main passcode POST `Origin: https://www.ensem.dev` → 303; main `view_link` host = www; `Origin: https://view.ensem.dev` does NOT pass main's gate). *Recommendation: CO.*
2. **D2 (K)** — Confirm K over K+. *Recommendation: K.*
3. **D4 layout** — Confirm `frontend/projects/qa-app/` and the outputPath inside the existing FE tree. *Recommendation: as stated.*
4. **D1a (TL)** — Confirm top-level, not embedded. *Recommendation: TL.*
5. **D4b (V)** — Confirm vendored mermaid stays in the detail doc. *Recommendation: V.*
6. **D5/D5a (U — publish-time selection)** — Confirm publish-time dual-serve with the publish-time renderer selector; accept C7 (conversion = new view id; in-flight views never converted). *Recommendation: yes.*
7. **D7 (T) + modal** — Confirm stepping stone; commission or drop the modal follow-up. *Recommendation: T; decide the modal separately.*
8. **Host-side CO change** (architect §6.6) — Accept the wrapper `UNIT_OWNED_ENV_NAMES` + unit `Environment=` edit applied by the operator outside the release payload; name the operator. *Recommendation: accept; name in the runbook.*
9. **Disk reclaim owner + timing** (§6.7) — Who runs the reclaim and when; measure `df` before both delivery points.
10. **Soak-exit criteria (E2, reworded)** — "N views published as SPA shells during soak", fixed duration, zero answer/commit/notify error responses, zero CSP violations, fresh passcode-grant flow green from a shell. F-flip trigger owner?
11. **Retirement trigger (E3)** — Who executes the Phase-9 renderer-selector DEFAULT flip to `shell` (Owner: Emperor; gate = E3 evidence bar: soak-exit met, N shell-published views with zero error responses, template-selector regression green); and who later deletes `render_interactive_page` + the TEMPLATE renderer's publish-time baking (the SHELL renderer's baking stays — D3=T)? The stub page file publish must keep creating (the passcode row targets it).
12. **Canonical URL + discovery** (E1) — Template URL canonical; the `shell` selector is **not advertised in the agent tool docs during soak** — opt-in only by explicit selection. Owner + mechanism?

*(Removed as misfiled Emperor questions — carried by `decisions.md` §5 as **O10** (raw-token persistence) and **O22** (`FORWARDED_ALLOW_IPS` deploy-time value; related O9 = session-bypass reachability on the sidecar origin). Both remain in §13.2 as UNKNOWNs.)*

---

## 13. Appendix

### 13.1 Anchors index (file:line)

- `daemon/standalone_public_app.py` :75-79, :89-96, :237-328, :515-526, :555-680, :589-602, :607-618, :621-631, :665-678
- `daemon/__main__.py` :726-793 (uvicorn), :796-842 (_serve_public_surface; factory call :824), :826-827
- `daemon/config.py` :6127-6205 (`LiveViewsRootConfig` — to gain `read_only: bool = Field(default=False)`), :6369-6404 (default roots), :6455, :6461-6468, :6483-6497, :6504-6511, :11131, :11137-11154, :11155-11196 (bind-key shape, NOT used), :11198-11251 (trusted_front shape, USED), :11262-11263
- `daemon/services/standalone_mode.py` :58-77, :157-189, :276-365, :401-459, :464-467, :470-502, :737-816, :773-780, :782-816
- `daemon/services/live_views.py` :151 (`RESERVED_ROOT_NAMES`), :184-223 (`_EXT_TO_MIME`), :635, :661-667, :765-771, :1045-1055, :1090-1092 (`RootNotFoundError`), :1333-1347 (containment), :1349-1355 (extension gate), :1510 (mermaid asset), :363-385 (media stat headers)
- `daemon/routers/live_views.py` :156-159 (`_HARDENING_HEADERS`), :202-203 (`_raw_lane_csp_headers`), :211-212, :234, :237-312, :315-389, :336-338, :374-376, :377-389, :401-404, :417-443, :1496-1497, :1516-1528, :1560-1570, :1745 (`_same_host_origin_check` def), :1828-1835 (tautology guard), :1978-1995 (`_grant_cookie_path`), :2019-2045 (attrs), :2278-2290 (media ETag/Range), :2292 (`_fd_read`), :2312-2326, :2328-2337 (plain Response), :2648-2662, :2681-2699, :2756+ (gate #3 comment), :2760-2765, :2816-2820, `resolve_views_session` — the operator bypass (symbol anchor, F1 re-measure round 3: the numeric cite drifted :2613→:2624 when the F1/S6 edits shifted the router), :2888-2896, :3206, :3488 (POST)
- `daemon/routers/live_view_interactive.py` :143, :222-233, :317-338, :341-346, :432-450, :453-465, :778-830, :978-1046, :1047-1050, :1052, :1079, :1146, :1259, :1329, :1444
- `daemon/services/live_view_interactive_service.py` :566, :576-577, :1123, :1341-1360, :1410, :1474-1552, :1554
- `daemon/services/live_view_qa_render.py` :952-990, :963, :1060-1147, :1111-1115, :1130/:1143, :1405, :1441
- `daemon/services/view_passcode_service.py` :637-649, :1456-1468
- `daemon/repositories/live_view_interactive/models.py` :64, :114, :158, :192, :221, :250, :273
- `daemon/auth/cookie.py` :344-372
- `daemon/api.py` :181-188, :188, :442-492 (reports root injection, called at :2746), :2746, :8399, :8420, :8445, :8471-8496, :8478-8484
- `daemon/standalone_public_lifespan.py` :57-74 (pool), :310-317 (service build, no injection)
- `daemon/tools/live_view_qa.py` :40, :355, :359, :656-663 (create_view/token mint), :685, :694 (render), the `passcode_service.mint` call (symbol anchor, F1 re-measure round 3: the numeric cite drifted :720→:833→:842 as the F1 import block shifted the tool), :796-798, :1021 (rotate)
- `daemon/tools/view_write.py` :1-17, :722-760, :873-889 (passcode-row mint callers)
- `scripts/systemd/ensemble-views` :137-156, :150-152, :169-175, :287-338, :425-445
- `scripts/systemd/ensemble-views.service` :73-131, :100-104
- `scripts/upgrade/stage.sh` :356-380, :372-391, :664-665, :674-684
- `scripts/upgrade/_build_frontend.sh` :85
- `daemon/__init__.py` :3
- `frontend/package.json` :26, :27-76
- `frontend/angular.json` :8, :43-85
- `frontend/src/app/components/live-view-dialog/live-view-dialog.component.html` :69
- `frontend/src/index.html` (`<base href="/">`)
- `tests/unit/test_standalone_public_role.py` :1165-1178, :1181-1210 (assertion :1203), :1213-1240
- `tests/browser/serve_qa_fixture.py` :512,714
- `tests/unit/routers/test_live_view_interactive_csp.py` :792-794
- `tests/unit/services/test_live_view_qa_render.py` (8+ sites)
- Sibling repo (read-only): `infranstructure/k8s/ensemble/view-ensem-dev-httproute.yaml`, `httproute.yaml`, `endpoint-views.yaml`, `endpoint.yaml`
- Overlay fix: `sonic/qa-detail-overlay-inline`, tip `0daf8e62f`

### 13.2 UNKNOWNs with cheapest closure

| # | UNKNOWN | Cheapest closure |
|---|---|---|
| O3 | Applied-in-cluster HTTPRoute state | `kubectl get httproute -n ensemble` |
| O4 | Phase-A first release | `git tag --contains <first commit touching standalone_public_app.py>` |
| O7 | Board items wi-d4cd7ddc / wi-49329403 | Board (outside this worker's access) |
| O5 | `npm ci` green on the host | One `npm ci --prefer-offline` run in `frontend/` |
| O22 | `FORWARDED_ALLOW_IPS` deploy gate | Verify in unit/env, record inbound Host, block promote if unset (carried by decisions.md §5 as O22; O9 = session-bypass reachability) |
| O10 | Raw-token persistence UNKNOWN | Read the publish/mint path to confirm no encrypted raw copy exists elsewhere (carried by decisions.md §5 as O10) |
| O19 | R-ASSET-PIN mechanism | **CLOSED:** the Phase-4 post-build stable-entry step is mandatory (no fallback); the build gate fails if absent |
| O20 | `subresourceIntegrity` for the entry script (optional hardening) | Evaluate in Phase 4; not blocking |
| — | Sidecar installed/running | `systemctl --user status ensemble-views` / `curl http://192.168.1.151:9850/views/livez` |
| — | Raw-token persistence elsewhere | Read `live_view_qa.py:656-663` + token service write |
| — | Angular nonce runtime probe | One build + browser CSP check |
| — | dompurify presence | Only if K+ is ruled |
| — | `security.autoCsp` | EXISTS (hash-based, default false) — do not enable alongside the nonce design |
| U12 | `.nvmrc` node version | **CLOSED: v24** (host only v24.x; engines satisfy) |
| U13 | SPA document URL | **DECIDED:** `/views/public/reports/{rel}` (C3) |
| U2 | FileResponse ETag | Media: YES. Non-media: NO (add ETag, C5.3) |
| E8 | `?spa` param name | **MOOT/CLOSED** (publish-time selection) |

### 13.3 Digest corrections applied

- 7 tables, not 3; 9 path strings vs 11 route objects; "allow-list 18" = env names; fence lines +~205; `install_fence` unmounted.
- Anchor paths corrected to `daemon/routers/live_views.py` for CSP / grant-cookie / mermaid-ETag; `_same_host_origin_check` def `:1745`; gate #3 `:2756`.
- Page URL = `/views/public/reports/{rel}` (C3), not `/views/public/interactive/{view_id}`.
- Sidecar has no `reports` root at base (C2).
- Catch-all emits `private, max-age=60`; `_raw_lane_csp_headers` `{}` for non-reports; non-media lacks ETag; `woff2` MIME missing (C5).
- D2=K; D3=T baked; D4b=V detail-only; D5=U publish-time (D5a=publish-time selection); D7=T CSP-only (`0daf8e62f`, 2 files, parent = base).
- **R-ASSET-PIN RULED form (not "consider"):** stable unhashed entry (`entry.js`/`entry.css`) + `Cache-Control: no-cache` + ETag on the entry + immutable hashed chunks; mechanism = the Phase-4 post-build stable-entry step (no fallback); manifest substitution and re-publish-on-promote rejected.
- **Discriminator RULED:** the SHELL MARKER (`<meta name="ensemble-view" content="spa-shell">`), sniffed in the first 64 KiB; template branch byte-for-byte; fail-closed on sniff error; t1-t5.
- **E9 RULED two-part:** sidecar-only read-only root (`read_only: bool = Field(default=False)` on `LiveViewsRootConfig`, exact payload path) + root-keyed exemption branch; 8-leg contract (i)-(viii).
- **D1b RULED shape:** trusted_front (env wins, yaml shared default), role-gated on the ENV-RESOLVED role; wrapper `ALLOWED_ENV_NAMES` + `UNIT_OWNED_ENV_NAMES` + unit `Environment=` mandatory.
- **Phase-9 (F) RULED:** publish-side renderer-selector DEFAULT flip (`template` → `shell`); legacy views never converted; the TEMPLATE renderer's baking dies with it, the SHELL renderer's baking stays (D3=T); Owner = Emperor; rollback = release rollback (code-only, D6=0) + selector default back to `template`.
- `.nvmrc` v24; `_build_frontend.sh` exists at `scripts/upgrade/_build_frontend.sh:85`; `Makefile:203` is `npm install` today.
- Disk 29G avail / 88% used at 04:31:32Z (earlier 8.1G/97% superseded).

---

*End of plan.md. Companions: decisions.md (Emperor decision table, same axes/labels); architecture-recommendation.md (architect enrichment, 2026-12-16).*
