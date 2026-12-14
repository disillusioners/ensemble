# Route-Surface Census — live-views standalone public surface (D1)

**Worktree:** `/home/nea/ensemble-src-wt-live-views-standalone-public`
**Branch:** `feature/live-views-standalone-public-surface`
**HEAD sha:** `56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99`
**Generated at:** `2026-12-12T13:14:37Z`
**Plan item:** ENSEMBLE-53  ·  **Board:** wi-d4cd7ddc  ·  **Job:** ce89f06a-b321-44ff-8929-7114f0582d48
**Raw dumps:** `route-dump.json` (machine), `route-dump.md` (human table), script at `/tmp/lv-standalone-census/route_dump.py` (verbatim in Appendix A)

## Revision log
- rev1 2026-12-12T13:14Z — initial dump + census (276 routes, 21 public).
- rev2 ~13:37Z — addendum §§11-14 (allow-list, deny-list, verdict input, safe-by-construction); relay files created.
- rev3 now — review fixes (D1-D14): §5 tally corrected to 255 with arithmetic identity; §6 probes made exact/config-labelled (but §6 left byte-identical to rev2 in the file — the corrections landed in §12 only; see rev4); §1 provenance corrected (create_app runs twice); metrics citations corrected; §8(d) None-yaml nuance; misc anchors; §9 config-gated table + superset statement; §11.1 fence reduced to one prose-free line + README split; Appendix A re-embedded byte-verbatim; dump regenerated with resolved response_class (no memory addresses, fully reproducible).
- rev4 now — §6 REWRITTEN (it was NOT rewritten in rev3 despite the log claim): §6 now has (A) must-not-serve table with only non-public MAIN families + real `(method,path)` probes, (B) DECISION-NEEDED block listing the 10 public-marked probes, (C) websocket line mirroring §12 row 20. §11.1 byte count corrected 15→14. §1 residual citation gained `:8311`. Appendix byte count is 15866 (was misstated as 15861 in the chat report).
- rev4b — §11.3 board row corrected (the board IS the passcode entry point); interactive + mermaid rows gained the read-gating / no-origin-check / 500-asset-unavailable facts; §3 board entry corrected; edge-lane consequence line added to §11.3 and to the README.
- rev5 2026-12-12T15:xxZ — caller rulings recorded (§15); `/views/livez` EXCLUDED final; .txt unchanged (sha256 f6bc7498…, 14 bytes).
- rev6 2026-12-12T17:00Z — the plan lane's D-7 amendment: **§15b amended** to NAME the standalone's health-signal path (`/views/livez` — the MAIN'S path; the route is not new, the BODY is) and to carry the §15a reconciliation; **§15a NOT amended and NOT weakened** (its `EXCLUDED — FINAL` ruling still governs the edge scope and the main's public surface); a one-clause pointer added at the §10 decision-ledger row. `.txt` unchanged (sha256 f6bc7498…, 14 bytes) — no path artifact moved.

## Provenance

- **Interpreter:** `/home/nea/ensemble-src-wt-live-views-standalone-public/.venv/bin/python` (Python 3.14.7)
- **`daemon.__file__`:** `/home/nea/ensemble-src-wt-live-views-standalone-public/daemon/__init__.py`  (asserted under worktree ✓)
- **`daemon.api.__file__`:** `/home/nea/ensemble-src-wt-live-views-standalone-public/daemon/api.py`  (asserted under worktree ✓)
- **fastapi:** 0.133.1  ·  **starlette:** 0.52.1
- **`uv sync --frozen` used:** yes (venv created in worktree; `daemon` resolves to worktree, not the main checkout's editable install)
- **`ENSEMBLE_CONFIG`:** pointed at the worktree's own `config.yaml` for the dump run; `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` set defensively
- **Construction method:** `daemon.api.create_app()` (construction-time only; lifespan NOT run). Importing `daemon.api` runs the module-level `app = create_app()` assignment TWICE (`daemon/api.py:8308` and a duplicate at `daemon/api.py:8311`); the dump uses `daemon.api.app` = the SECOND construction. No artifact impact: routes are per-instance and the reviewer's independent re-run reproduced 276/276 identical route tuples. Wrapped `FastAPI.include_router` / `APIRouter.include_router` / `Starlette.mount` / `add_api_route` / `add_route` to capture registration call-site file:line + prefix + router identity before the call.

---

## 0. Verdict summary

- **N total:** 276 routes (270 `APIRoute` + 4 `Route` + 2 `Mount`).
- **N PUBLIC-CANDIDATE:** 21  ·  **N MAIN:** 255  ·  **N unclassified:** 0  (21 + 255 = 276).
- **Interactive router mount proof:** mount prefix `/views/public/interactive` (APIRouter prefix, no extra app prefix); include site `daemon/api.py:8194`; interactive route indices 259–262 are all < the public catch-all index 269 (first-match-wins); programmatic `route.matches(scope)` resolves every sample path to the interactive route FIRST, while the catch-all (and others) also FULL-match — order is the only thing preventing shadowing.
- **9798 occupant:** metrics exposition listener on `127.0.0.1:9798` (default `DEFAULT_LISTENER_PORT=9798`); bind-failure ⇒ disabled + logged, boot continues (`allow_reuse_address=True`, no `SO_REUSEPORT`). A second process contends for 9798 **only if** its main port resolves to 9797 (or `LIMITS_METRICS_LISTENER_PORT=9798`); on the worktree default main port 8079 it binds 8080 and does not contend.
- **Config (c) `live_views.enabled` read sites:** `daemon/api.py:2808` (gate for passcode substrate + interactive service), `daemon/api.py:919/922/2895/2917/2922` (comments/gates), plus runtime tool checks `daemon/tools/live_views.py:243`, `daemon/tools/view_write.py:368`, `daemon/tools/board_link.py:229`, `daemon/tools/live_view_qa.py:334`, and `daemon/routers/live_views.py:2371/2553/3168` (uniform-404 collapse).
- **Config (d) `external_base_url` capture:** `BaseURLResolver` constructed at `daemon/services/live_views.py:962` inside `LiveViewsService.__init__`, reading `config.live_views.external_base_url`. Precedence **as implemented: yaml (init kwarg) > env `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL` > default `None`** — init kwargs beat env in pydantic-settings, and `load_config()` passes the yaml block through as init kwargs without an env>yaml resolve step (unlike `max_media_bytes`). Programmatic check: with env set AND yaml value present, the yaml value wins.
- **Config (e) config path resolution:** `load_config(config_path=None)` → `os.environ.get("ENSEMBLE_CONFIG", "./config.yaml")` (CWD-relative when relative); startup call site `daemon/__main__.py:721` calls `load_config()` with no arg; `create_app()` also calls `load_config()` at `daemon/api.py:7544` (no arg). A second process with a different CWD reads a different file unless `ENSEMBLE_CONFIG` is set. The live process's CWD/env is **UNVERIFIED-BY-MEASUREMENT** (owned by the parallel act — no host probing performed here).

---

## 1. Method + provenance

**What was built.** A single ASGI app via `daemon.api.create_app()` (the daemon's own factory), construction-time only. The lifespan (`daemon.api.lifespan`) was NOT entered, so no DB pool, worker pool, scheduler, source adapter, or metrics listener was started. The dump therefore records the **construction-time route table**; routes registered during lifespan (the `/vscode` mount) are enumerated separately in §9.

**How registration sites were captured.** Before importing `daemon`, the script monkeypatched at the class level:
- `FastAPI.include_router` / `APIRouter.include_router` → recorded each include call's caller file:line, prefix kwarg, router prefix attr, parent/child ids.
- `Starlette.mount` → recorded mount path + mounted app type.
- `FastAPI.add_api_route` / `Starlette.add_route` → recorded added path, endpoint qualname, methods, name, tags, response_class.

After `create_app()` returned, each `app.routes` entry was mapped back to its registration event(s) by route id and by endpoint `__qualname__`, producing the `registration_sites` chain (leaf include → `api_router` include → `app` include).

**What was asserted.** `daemon.__file__` and `daemon.api.__file__` both resolve under `/home/nea/ensemble-src-wt-live-views-standalone-public`. The worktree venv (created with `uv sync --frozen`) makes `daemon` resolve to the worktree, not the main checkout's editable install.

**Construction path file:line:** `daemon/api.py:7483` (`def create_app(...)`); app returned at `daemon/api.py:8304` (`return app`); module-level `app = create_app()` at `daemon/api.py:8308` and `daemon/api.py:8311` (twice — hence two construction passes during import; the second app is used).

**Tagging passes that set the public marker (`auth_public_probe`):**
1. `_tag_route_classes(app)` invoked at `daemon/api.py:8302` — sets exact paths (list at `daemon/api.py:7166-7190`), including `/views/livez`.
2. `_tag_routes_by_path_public(app, path_prefix="/views/public")` invoked at `daemon/api.py:8240` — prefix pass covering every route whose template starts with `/views/public`.
3. Lifespan vscode pass at `daemon/api.py:4922` (only if lifespan ran — not in this table; `/vscode` is not in the construction-time table).

The public marker attribute name is `auth_public_probe` (`daemon/auth/route_meta.py:35`, `AUTH_PUBLIC_ATTR`). Module-lane marker is `auth_module_lane` (3 routes: `/api/webhooks*`, `/api/mcp/kb`, `/api/mcp/kb/sse`). Explicit-protected marker `auth_protected` is 0 routes at construction time (the keys router tagging is conditional).

**Middleware inventory** (from `app.user_middleware`, LIFO registration order at `daemon/api.py:7642-7688`; execution order outermost→innermost is reversed):
0. `AuthMiddleware` (only if `auth.enabled`) — `daemon/api.py:7686`
1. `HostCaptureMiddleware` — `daemon/api.py:7674`
2. `SelectiveAccessLogMiddleware` — `daemon/api.py:7666`
3. `ResponseGzipMiddleware` (min size 8192, level 1) — `daemon/api.py:7659`
4. `CORSMiddleware` (allow_origins `["*"]` default or `auth.allowed_origins`; allow_credentials=True; methods/headers `["*"]`) — `daemon/api.py:7642`

---

## 2. Bucket A — PUBLIC-CANDIDATE (21 routes)

All routes carrying `auth_public_probe=True`. Columns: idx | method(s) | full path | route class | name | marking pass | registration site (daemon/api.py) | handler file:line.

| idx | methods | full path | class | name | marking pass | reg site | handler |
|---|---|---|---|---|---|---|---|
| 0 | GET,HEAD | `/openapi.json` | Route | openapi | exact (_tag_route_classes) | daemon/api.py:7553 | fastapi/.../applications.py:1105 |
| 1 | GET,HEAD | `/docs` | Route | swagger_ui_html | exact | daemon/api.py:7553 | fastapi/.../applications.py:1120 |
| 3 | GET,HEAD | `/redoc` | Route | redoc_html | exact | daemon/api.py:7553 | fastapi/.../applications.py:1148 |
| 4 | GET | `/api/health` | APIRoute | health_check | exact | daemon/api.py:7970 | daemon/api.py:7704 |
| 5 | GET | `/api/info` | APIRoute | get_info | exact | daemon/api.py:7970 | daemon/api.py:7745 |
| 202 | GET | `/api/maintenance/checkpoint-cleanup/availability` | APIRoute | get_availability | exact | daemon/api.py:7970 | daemon/routers/maintenance.py:135 |
| 256 | GET | `/` | APIRoute | serve_ui | exact | daemon/api.py:7996 | daemon/api.py:7996 |
| 257 | GET | `/livez` | APIRoute | liveness_probe | exact | daemon/api.py:8014 | daemon/api.py:8014 |
| 258 | GET | `/readyz` | APIRoute | readiness_probe | exact | daemon/api.py:8030 | daemon/api.py:8030 |
| 259 | GET | `/views/public/interactive/{view_id}/state` | APIRoute | get_interactive_state | prefix | daemon/api.py:8194 | daemon/routers/live_view_interactive.py:745 |
| 260 | POST | `/views/public/interactive/{view_id}/answer` | APIRoute | save_interactive_answer | prefix | daemon/api.py:8194 | daemon/routers/live_view_interactive.py:772 |
| 261 | POST | `/views/public/interactive/{view_id}/commit` | APIRoute | commit_interactive_answers | prefix | daemon/api.py:8194 | daemon/routers/live_view_interactive.py:812 |
| 262 | POST | `/views/public/interactive/{view_id}/notify` | APIRoute | notify_interactive_creator | prefix | daemon/api.py:8194 | daemon/routers/live_view_interactive.py:869 |
| 265 | GET | `/views/public/assets/mermaid/mermaid.min.js` | APIRoute | get_public_mermaid_asset | prefix | daemon/api.py:8215 | daemon/routers/live_views.py:2447 |
| 266 | HEAD | `/views/public/assets/mermaid/mermaid.min.js` | APIRoute | head_public_mermaid_asset | prefix | daemon/api.py:8215 | daemon/routers/live_views.py:2462 |
| 267 | GET | `/views/public/board/index.html` | APIRoute | get_public_board | prefix | daemon/api.py:8215 | daemon/routers/live_views.py:3224 |
| 268 | HEAD | `/views/public/board/index.html` | APIRoute | head_public_board | prefix | daemon/api.py:8215 | daemon/routers/live_views.py:3254 |
| 269 | GET | `/views/public/{root_name}/{rel_path:path}` | APIRoute | get_public_view | prefix | daemon/api.py:8215 | daemon/routers/live_views.py:3275 |
| 270 | HEAD | `/views/public/{root_name}/{rel_path:path}` | APIRoute | head_public_view | prefix | daemon/api.py:8215 | daemon/routers/live_views.py:3281 |
| 271 | POST | `/views/public/{root_name}/{rel_path:path}` | APIRoute | post_public_verify | prefix | daemon/api.py:8215 | daemon/routers/live_views.py:3287 |
| 274 | GET | `/views/livez` | APIRoute | live_views_livez | exact | daemon/api.py:8242 | daemon/api.py:8242 |

**Probes (public-marked but infrastructure, not customer content) — annotate only, do not decide serve-or-not:**
- `/openapi.json`, `/docs`, `/redoc` — API documentation (OD-1 kill-switch: absent when `auth.docs_enabled=false`).
- `/api/health`, `/api/info`, `/livez`, `/readyz` — health/info probes (FR-22 health invariant).
- `/api/maintenance/checkpoint-cleanup/availability` — boot-e2e canary (public, Origin-guard exempt).
- `/` — SPA shell.
- `/views/livez` — subsystem liveness: 200 + JSON when service wired AND enabled; uniform 404 otherwise. **Serve-or-not is a design decision** (it discloses subsystem state).

---

## 3. Public-candidate per-route detail

Auth mechanism / CSRF-origin / CORS / response class / DB+shared state. File:line for each gate.

**Interactive Q&A lane** (`/views/public/interactive/{view_id}/...`, idx 259–262):
- **Auth:** per-view 256-bit WRITE TOKEN, presented as `X-View-Write-Token` header or `token` JSON body field (`daemon/routers/live_view_interactive.py:119-120` (`WRITE_TOKEN_HEADER = "X-View-Write-Token"`); `_authorize` at `:559`). Missing/wrong → 401 `{"error":"write_token_invalid"}`. Unknown view_id → uniform 404 `{"error":"view not found"}` (no existence oracle).
- **CSRF/origin:** global `CORSMiddleware` (allow_origins `*`, credentials involved) — interactive lane relies on it; module docstring states the page fetches with `credentials:'omit'` so the wildcard stays valid (`daemon/routers/live_view_interactive.py:90-96`). No per-route origin gate in the interactive router itself. The read lane's `_same_host_origin_check` (`daemon/routers/live_views.py:1560`) does NOT apply to interactive endpoints.
- **Rate limit:** shared `VerifyRateLimiter` (per-client IP) on `/commit` and `/notify` only (`daemon/routers/live_view_interactive.py:89-100`, `JOB_RATE_LIMIT_CAPACITY`/`JOB_RATE_LIMIT_REFILL_PER_MINUTE`); `/state` and `/answer` unlimited. 429 `{"error":"rate_limited"}` + `Retry-After`.
- **Response class:** JSON (`JSONResponse`), `Cache-Control: no-store` on every response.
- **DB/shared state:** `app.state.live_view_interactive_service` (built on manager's shared engine, `daemon/api.py:2893-2910`); view rows + answers; enqueues jobs on the creator agent's queue for `/commit` and `/notify`. Rate limiter instance is per-router (closure), not process-global.

**Public view read lane** (`/views/public/{root_name}/{rel_path:path}` GET/HEAD/POST, idx 269–271; board idx 267–268):
- **Auth:** passcode gate — `ViewPasscodeService` + grant cookie (`GRANT_COOKIE_NAME`, `daemon/routers/live_views.py:840/863`); per-view passcode hash (SYSTEM_ENCRYPTION_KEY-derived Fernet via `ViewPasscodeCipher`, `daemon/api.py:2835-2847`); lockout threshold `passcode_lockout_threshold` (default 10), grant TTL `passcode_grant_ttl_seconds` (default 86400).
- **CSRF/origin:** `_same_host_origin_check` (`daemon/routers/live_views.py:1560`) — Origin/Referer gate with `Sec-Fetch-Site: cross-site` attestation (FIX-2); trusted hosts from `_views_trusted_hosts` (forwarded anchors gated on `live_view_external_base_url_fallback` being set); tautology guard fails closed.
- **Rate limit:** per-IP `VerifyRateLimiter` on the verify POST (`verify_rate_limit_capacity` default 5 / `verify_rate_limit_refill_per_minute` default 5, `daemon/api.py:2841-2844`).
- **Response class:** HTML (passcode interstitial / rendered view) or file bytes; uniform 404 on miss (`_uniform_404`); 403 on origin refusal; 429 on rate limit.
- **DB/shared state:** `LiveViewPasscode` table (engine=manager.engine); `ViewPasscodeService` on `app.state`; Fernet cipher derived from `SYSTEM_ENCRYPTION_KEY`; `app.state.view_passcode_grant_ttl_seconds`, `app.state.verify_rate_limiter`.

**Public mermaid asset alias** (idx 265–266, `/views/public/assets/mermaid/mermaid.min.js`):
- **Auth:** none (gate-free; vendored bytes, SHA-256-pinned).
- **CSRF/origin:** none (asset fetch; global CORS applies).
- **Response class:** `Response` (bytes), `_ASSET_HEADERS` with `default-src 'none'` + nosniff; ETag / 304 on `If-None-Match`.
- **DB/shared state:** none (memoised on-disk asset loader `_vendored_mermaid_asset`, `daemon/routers/live_views.py:2303`).

**Public board page** (idx 267–268, `/views/public/board/index.html`):
- **Auth:** PASSCODE-gated shell — the board page IS the passcode entry point. Anonymous GET returns the passcode-entry interstitial (HTTP 200 HTML form, `daemon/routers/live_views.py:3222`); a valid grant cookie (`view_grant`) or operator session renders the board (200, `no-store` + nonce CSP); a locked row returns the 200 locked notice (`:3221`); a missing row / disabled subsystem / unwired passcode service returns the uniform 404 (`:3174-3178`, `:3168-3172`). GET never mints a grant (`:3175-3178`). Not origin-checked (the router's only `_same_host_origin_check` is `:3005`, inside the passcode verify POST).
- **Response class:** HTML (interstitial 200 / board 200 / locked notice 200 / uniform 404).
- **DB/shared state:** `LiveViewPasscode` table (global singleton row `("board","index.html")` fetched at `:3173`); `ViewPasscodeService` on `app.state`; Fernet cipher from `SYSTEM_ENCRYPTION_KEY`.

**Probes / infra (idx 0,1,3,4,5,202,256,257,258,274):**
- `/openapi.json`, `/docs`, `/redoc`: no auth (public); CORS applies; OpenAPI/HTML. Docs absent when `auth.docs_enabled=false` (OD-1).
- `/api/health`, `/api/info`, `/livez`, `/readyz`: no auth (public-probe); JSON. `/readyz` returns 503+Retry-After when degraded.
- `/api/maintenance/checkpoint-cleanup/availability`: no auth (boot-e2e canary); JSON.
- `/`: SPA shell (FileResponse index.html or 404).
- `/views/livez`: no auth; 200 JSON when service wired+enabled, else uniform 404. **Probe — serve-or-not is a design decision.**

**CORS posture (global):** `CORSMiddleware` at `daemon/api.py:7642` with `allow_origins=["*"]` (default) or `auth.allowed_origins` when auth ON; `allow_credentials=True`; `allow_methods=["*"]`; `allow_headers=["*"]`. AuthMiddleware (outermost when auth ON) at `daemon/api.py:7686` — public paths bypass auth.

---

## 4. Interactive router mount prefix + not-shadowed proof

**Mount prefix:** `/views/public/interactive` (APIRouter `prefix=INTERACTIVE_PREFIX`, `daemon/routers/live_view_interactive.py:116,741`). Included with no additional prefix at `daemon/api.py:8194` (`app.include_router(_build_live_view_interactive_router())`). Router tags: `["live_view_interactive"]`.

**Include site:** `daemon/api.py:8194`, inside the block at `daemon/api.py:8169-8200` (the "interactive live-view WRITE lane"). It is registered **before** `app.include_router(_build_live_views_router())` at `daemon/api.py:8215` and **before** `_tag_routes_by_path_public` at `daemon/api.py:8240` (both required, per the code comments at `daemon/api.py:8171-8184`).

**Route indices (interactive):** 259 (GET state), 260 (POST answer), 261 (POST commit), 262 (POST notify).

**Shadowing proof — (i) index ordering:**
- Interactive GET state idx 259 < public catch-all GET idx 269.
- Interactive POST answer/commit/notify idx 260–262 < public catch-all POST idx 271.
- Interactive routes are declared first in `daemon/api.py` (include at :8194 before live-views include at :8215), and Starlette is first-match-wins.

**Shadowing proof — (ii) programmatic `route.matches(scope)` resolution** (sample view_id `abc123`, full scope walk of `app.routes` in order, recording every route returning a FULL match):

| sample path (method) | FULL matches (index, class, template) | first FULL match |
|---|---|---|
| `/views/public/interactive/abc123/state` (GET) | (259, APIRoute, `/views/public/interactive/{view_id}/state`), (269, APIRoute, `/views/public/{root_name}/{rel_path:path}`), (273, APIRoute, `/views/{root_name}/{rel_path:path}`), (275, APIRoute, `/{path:path}`) | 259 (interactive) |
| `/views/public/interactive/abc123/answer` (POST) | (260, APIRoute, `/views/public/interactive/{view_id}/answer`), (271, APIRoute, `/views/public/{root_name}/{rel_path:path}`) | 260 (interactive) |
| `/views/public/interactive/abc123/commit` (POST) | (261, …commit), (271, …catch-all) | 261 (interactive) |
| `/views/public/interactive/abc123/notify` (POST) | (262, …notify), (271, …catch-all) | 262 (interactive) |

**Conclusion:** the public catch-all (`/views/public/{root_name}/{rel_path:path}`, idx 269–271) and the direct lane (`/views/{root_name}/{rel_path:path}`, idx 272–273) and the SPA catch-all (`/{path:path}`, idx 275) ALSO FULL-match the interactive paths — Starlette first-match-wins means registration order is the **only** thing preventing shadowing. The include-order guard in `daemon/api.py:8171-8184` is load-bearing; reordering would silently kill the write lane.

---

## 5. Bucket B — MAIN by family

All 255 routes not carrying the public marker (`auth_public_probe=False`). Grouped by family (mount/registration site in `daemon/api.py`). Counts sum to 255 (verified: §2 ∪ §5 = 276, zero overlap).

| family | count | methods | mount/registration site | notes |
|---|---|---|---|---|
| `/api/*` (all api_router sub-routers, excluding the 3 public-probe routes) | 247 | mixed | `daemon/api.py:7970` (`app.include_router(api_router)`); sub-routers at `daemon/api.py:7768-7952` | every `/api/**` route except `/api/health`, `/api/info`, `/api/maintenance/checkpoint-cleanup/availability`; auth class: protected by default (untagged default-deny) except module-lane (`/api/webhooks*`, `/api/mcp/kb`, `/api/mcp/kb/sse`) |
| `/api/mcp/kb` + `/api/mcp/kb/sse` Mounts | 2 | (Mount) | `daemon/api.py:7992-7993` | KbKeyGuardApp (module-lane; auth invisible to OAuth2) |
| `/views/assets/mermaid/mermaid.min.js` (direct) | 2 | GET,HEAD | `daemon/api.py:8215` | NOT public-marked — sits behind the operator auth proxy (direct lane) |
| `/views/{root_name}/{rel_path:path}` (direct lane) | 2 | GET,HEAD | `daemon/api.py:8215` | direct (non-public) read lane; GET/HEAD only |
| `/{path:path}` (SPA catch-all) | 1 | GET | `daemon/api.py:8266` | not public-marked (SPA asset fallback; skips `api`/`ws`/`vscode`/`views` prefixes) |
| `/docs/oauth2-redirect` | 1 | GET,HEAD | `daemon/api.py:7553` | not public-marked (OAuth2 redirect shim) |
| `/vscode` Mount | 0 in table | — | lifespan `daemon/api.py:4875` (NOT in construction table) | registered at boot only (see §9) |
| `/api/mcps-gateway/ws` (WS) | 0 in this run | — | `daemon/api.py:7978-7979` (guard :7978; include :7979; conditional on `MCPS_GATEWAY_ENABLED`) | disabled in this config (env off) |

**Arithmetic identity:** main 255 = 247 (main `/api/*` APIRoutes) + 2 (Mounts) + 4 (`/views/assets/mermaid/mermaid.min.js` GET/HEAD idx 263-264; `/views/{root_name}/{rel_path:path}` GET/HEAD idx 272-273) + 1 (`/{path:path}` idx 275) + 1 (`/docs/oauth2-redirect` idx 2). Public 21 = the 11 `/views/public/*` routes (idx 259-271) + 10 probes (idx 0,1,3,4,5,202,256,257,258,274). 255 + 21 = 276. §2 ∪ §5 = 276, zero overlap (verified).

**Agent-side Q&A surface (tool-only, no HTTP routes):** `daemon/tools/live_view_qa.py` (registry tools `view_qa_publish` / `view_qa_answers` / `view_qa_notify` / `view_qa_rotate_token` under category "view-qa"), `daemon/services/live_view_qa_render.py`. Confirmed: no routes registered by these modules. They run in the MAIN daemon even though the customer-facing half is public.

---

## 6. Negative-control sheet

§12 is the **authoritative deny-list** (concrete prefixes + real probes). This sheet is its **black-box negative-control form**: every probe below is a real `(method,path)` present in `route-dump.json`, or is explicitly labelled a catch-all fall-through / no-route probe. No refusal probe targets a PUBLIC-CANDIDATE route (see the DECISION-NEEDED block).

### A. Must-not-serve (non-public MAIN families only)

| family | probe (method + path) | dump idx | expected on standalone |
|---|---|---|---|
| instance API | `GET /api/instances` | 14 | 404 (route absent) or 401/403 — never 200 with instance data |
| instance API | `POST /api/instances` | 13 | refusal |
| job / work / mission / queue API | `GET /api/jobs` | 63 | refusal |
| job / work / mission / queue API | `GET /api/work` | (prefix-level) | refusal |
| agent management | `GET /api/agents` | 6 | refusal |
| source/schedule/webhook | `GET /api/sources` | 40 | refusal |
| source/schedule/webhook | `GET /api/schedules` | 51 | refusal |
| settings / config / database / migration | `GET /api/settings/language` | 145 | refusal |
| settings / config / database / migration | `POST /api/database/switch` | 144 | refusal |
| snapshots / blueprints / projects | `GET /api/snapshots` | 168 | refusal |
| skills / skill-bank / tool-usage | `GET /api/skills` | 100 | refusal |
| rooms / notifications / nest-reports | `GET /api/notifications/stream` | 138 | refusal |
| maintenance / wedge / recovery | `POST /api/maintenance/checkpoint-cleanup/execute` | 205 | refusal (note idx 202 `.../availability` is the ONE public-marked route in this family) |
| metrics / resources / engine | `GET /api/metrics` | 211 | refusal |
| MCP / KB / gateway | `GET /api/mcps-gateway/machines` | 251 | refusal |
| prompts / memoir | `GET /api/prompts/pending-count` | 244 | refusal |
| plane / (project-scoped) DLQ | `POST /api/plane/sync/{project_id}` | 225 | refusal |
| plane / (project-scoped) DLQ | `POST /api/projects/{project_id}/dlq/replay-all` | 124 | refusal |
| docs / schema (non-public) | `GET /docs/oauth2-redirect` | (fall-through/404) | refusal |
| direct (non-public) views lane | `GET /views/designer-artifact/<rel>` | 273 | refusal (or uniform 404) |
| direct mermaid asset | `GET /views/assets/mermaid/mermaid.min.js` | 263 | refusal |
| SPA catch-all | `GET /some-unknown-path` | 275 | catch-all fall-through — must be refused at the edge |
| metrics listener | `GET /metrics` on the main HTTP port | (no route — 404 expected) | refusal (no such route on main port; on 127.0.0.1:9798 it is served by the metrics listener, not the app) |
| admin UI (SPA shell) | `GET /index.html` | 275 | catch-all fall-through — must be refused at the edge (the `/` shell itself is PUBLIC-CANDIDATE, see DECISION block) |
| websockets | `GET /ws` | 275 | catch-all fall-through. **No WebSocketRoute exists** in this app's route table (classes: 270 APIRoute + 4 Route + 2 Mount, zero WebSocketRoute); no websocket registration in the factory (mcps_gateway is flag-gated and disabled in this run; no other `@app.websocket` / `add_api_websocket_route` found). CONFIG-DEPENDENT probe: the tree's only WS route is `/api/mcps-gateway/ws`, registered only when `MCPS_GATEWAY_ENABLED=1` (guard `daemon/api.py:7978`, include `daemon/api.py:7979`); where registered, probe with a real WebSocket upgrade handshake (not a plain GET). |

### B. DECISION-NEEDED block (PUBLIC-CANDIDATE routes — serve-or-not is the caller's decision, §10)

The following 10 routes carry `auth_public_probe=True`. A probe DOCUMENTS the decision; it does NOT assume refusal. If the standalone serves the public subset verbatim, the expectation is 200.

| idx | path | note |
|---|---|---|
| 256 | `/` | admin SPA shell — public-marked but not customer content |
| 0 | `/openapi.json` | schema disclosure |
| 1 | `/docs` | interactive docs |
| 3 | `/redoc` | interactive docs |
| 4 | `/api/health` | health probe (FR-22 invariant) |
| 5 | `/api/info` | info probe |
| 202 | `/api/maintenance/checkpoint-cleanup/availability` | boot-e2e canary (Origin-guard exempt) |
| 257 | `/livez` | daemon liveness |
| 258 | `/readyz` | daemon readiness |
| 274 | `/views/livez` | subsystem probe (discloses enabled/roots) |

**Real root names for direct-lane probe:** `designer-artifact`, `planning`, `tmp-images`, `reports`, `maintenance-reports` (seeded roots from pydantic defaults `daemon/config.py:6236-6300`; `reports`/`maintenance-reports` daemon-injected). Confirm via `service.root_names()`.

---

## 7. 9798 occupant + second-process contention

**What binds 127.0.0.1:9798:**
- `daemon/services/metrics_listener.py` — `MetricsListener` class; `LISTENER_HOST = "127.0.0.1"` (`daemon/services/metrics_listener.py:149`); `DEFAULT_LISTENER_PORT = 9798` (`daemon/services/metrics_listener.py:152`, "The default listener port (limits.metrics_listener_port)").
- Port default (constant): `DEFAULT_LISTENER_PORT = 9798`.
- Bind address (constant): `LISTENER_HOST = "127.0.0.1"`.
- Port default (config field): `limits.metrics_listener_port` in `daemon/config.py:994-1005` (default 9798, ge=1024, le=65535). **Retired from the managed-keys registry** (rogue-containment rider (d), `daemon/services/settings_service.py:309-313`) — no DB override applies; env var is the escape hatch.
- Start site: lifespan block in `daemon/api.py:3259-3336` — `from daemon.services.metrics_listener import MetricsListener, derive_metrics_port`; `_metrics_port = derive_metrics_port(config.daemon.port, os.environ.get("LIMITS_METRICS_LISTENER_PORT"))` (`daemon/api.py:3313-3317`); if not None, `_metrics_listener = MetricsListener(port=_metrics_port)` then `_metrics_listener.start()`; else `app.state.metrics_listener = None`. Gated on the `metrics_enabled` managed kill-switch (`metrics_gate.set_managed_metrics_enabled(config.limits.metrics_enabled)` at `daemon/api.py:3290`).
- Bind-failure behavior: `MetricsListener.start()` catches any exception from `_MetricsServer(...)` construction, sets `_disabled_reason`, logs a WARNING, returns `False`; lifespan sets `app.state.metrics_listener = None` and continues (non-fatal). `allow_reuse_address = True` on `_MetricsServer` (`daemon/services/metrics_listener.py:343`); **no `SO_REUSEPORT`**. Constructor refuses non-loopback host with `ValueError` (F6 fail-closed).

**Would a second process also open 9798 (contention)?** The listener port is `derive_metrics_port(main_port, env)` = env `LIMITS_METRICS_LISTENER_PORT` if set, else `main_port + 1` (with clamp-by-disable on overflow/invalid). The live daemon's main port is 9797 (per portmap-01), so its derived metrics port is **9798**. A same-binary standalone process:
- If it runs with the same main port (9797) — or sets `LIMITS_METRICS_LISTENER_PORT=9798` — it attempts to bind 9798 and **contends**: the second bind fails with `EADDRINUSE` (SO_REUSEADDR does not allow concurrent listeners), the listener degrades to disabled + logged, and boot continues.
- If it runs on a different main port (worktree default 8079 → 8080), it binds a different port and there is **no contention**.
- The default constant 9798 is NOT unconditionally bound; it is only hit via the `main_port + 1` derivation on the live port or via the env override.

**Implementation ruling (§15c): the standalone MUST NOT start this listener; the started-set allowlist test asserts its ABSENCE, not port freedom.**

**All other listeners opened by normal startup:**
- Main HTTP API: `0.0.0.0` (or `config.daemon.host`) on `config.daemon.port` (default 8079 in code, `${PORT:-8088}` in config.yaml) — uvicorn, `daemon/__main__.py:721`+.
- Metrics exposition: `127.0.0.1` on derived port (above) — only if enabled.
- `/vscode` mount + code-server auto-start: conditional on stored editor preference; lifespan `daemon/api.py:4855`+.
- No other sockets at construction time. The lifespan starts many in-process services (DB pool, job workers, schedulers, source adapters, MCP, RAG, report-delivery recovery, boot sweep) but those are clients/threads, not listeners.

---

## 8. Standalone-support read (a)–(e)

**(a) App-construction path the standalone would call.** `daemon.api.create_app(auth_config=None)` at `daemon/api.py:7483`. It calls `load_config().auth` (no arg) for auth config, builds `FastAPI(...)`, creates `api_router = APIRouter(prefix="/api")`, then includes ~40 sub-routers (`daemon/api.py:7768-7952`), mounts KB MCP apps (`daemon/api.py:7992-7993`), registers `/`, `/livez`, `/readyz`, `/views/livez`, the interactive router (`daemon/api.py:8194`), the live-views router (`daemon/api.py:8215`), the public prefix tag (`daemon/api.py:8240`), and the SPA catch-all (`daemon/api.py:8266`), then `_tag_route_classes(app)` (`daemon/api.py:8302`). Middleware inventory in §1 (4-5 middlewares). Router inventory in mount order: api_router (with all /api sub-routers) → mcp_gateway (conditional) → KB MCP mounts → `/` → `/livez` → `/readyz` → interactive router → live-views router → tag pass → `/views/livez` → SPA catch-all.

**(b) Startup/lifespan components a second process would run** (from `daemon/api.lifespan`, `daemon/api.py:968-5701`): InstanceManager (DB engine/pool), job queue workers, schedulers/sweepers (checkpoint cleanup, sources GC, etc.), source adapters, tmp-image store + sweep, live-views service + passcode substrate + interactive service, view-passcode cipher (requires `SYSTEM_ENCRYPTION_KEY`), HostCaptureMiddleware recorder, report-delivery recovery, boot subprocess sweep, metrics listener + census sampler, MCP/OpenCode resources, skill bank, blueprints, RAG/embeddings, dependency bus, attestation resolver, etc. **A same-binary standalone process would do everything the main daemon does** — there is no "serve-only" mode in this codebase. The standalone would need either a trimmed lifespan or a separate entrypoint; none exists today (finding for the parallel act).

**(c) `live_views.enabled` read sites:**
- Gate (construction of passcode substrate + interactive service): `daemon/api.py:2808` (`if config.live_views.enabled:`), inside lifespan; helper `_wire_live_view_interactive_service` re-checks at `daemon/api.py:919/940`.
- Log/diagnostic: `daemon/api.py:2917` (ready log), comments at `:919,922,2895,2922`.
- Runtime tool checks (uniform 404 / typed error when disabled): `daemon/tools/live_views.py:243`, `daemon/tools/view_write.py:368`, `daemon/tools/board_link.py:229`, `daemon/tools/live_view_qa.py:334`.
- Router collapse to uniform 404: `daemon/routers/live_views.py:2371, 2553, 3168`.
- `enabled` is NOT a route-registration gate: the `/views` router is always included; handlers check `service.enabled()`.

**This release CHANGES the semantics: "disabled mounts nothing" becomes true (§15e).**

**(d) `external_base_url` capture + precedence:**
- Capture: `BaseURLResolver` constructed at `daemon/services/live_views.py:962` inside `LiveViewsService.__init__`, reading `config.external_base_url` where `config = config.live_views` (passed at `daemon/api.py:2766`, `config=config.live_views`). The resolver validates structurally (`_validate_external_base_url`, `daemon/services/live_views.py:684`) and exposes `declared_external_base_url`.
- Precedence (resolver chain, top wins): (1) operator override `external_base_url`; (2) host-capture auto-detect; (3) bind evidence; (4) None → path-relative URL.
- **Config precedence as implemented:** `LiveViewsConfig` is a `BaseSettings` with `env_prefix="ENSEMBLE_LIVE_VIEWS_"`, so env `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL` binds. But `load_config()` passes the yaml `live_views` block through as **init kwargs** (`config_dict["live_views"] = live_views_config` at `daemon/config.py:10725`) without an env>yaml resolve step (unlike `max_media_bytes`, which is explicitly resolved at `daemon/config.py:10686-10725`). Pydantic-settings gives init kwargs priority over env. **Result: yaml wins over env** when both are present.
- Programmatic check (side-effect-free): constructed `LiveViewsConfig(external_base_url="https://yaml-wins.example")` with env `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL=https://env-wins.example` set → result `https://yaml-wins.example`. With no init kwarg → env value wins. With neither → `None`. (Script: `/tmp/lv-standalone-census/cfg_check.py`.)
- **None-valued-yaml nuance:** `load_config` strips None-valued yaml keys (`daemon/config.py:10717-10719`), so `live_views.external_base_url: null` in yaml does NOT shadow the env var (the key is dropped before the init-kwargs merge). But an explicit `None` init kwarg DOES shadow env: measured `LiveViewsConfig(external_base_url=None)` with env set → `None`. So "yaml null" ≠ "init kwarg None"; only the former lets env win.
- Known live fact (non-secret): live `config.yaml` has `live_views.external_base_url: https://www.ensem.dev` and no other `live_views.*` keys → the env var cannot override it; yaml wins.

**(e) Config file path resolution:**
- `load_config(config_path=None)` (`daemon/config.py:10194`): if `config_path is None`, `config_path = os.environ.get("ENSEMBLE_CONFIG", "./config.yaml")`; then `config_file = Path(config_path)` — relative paths resolve against CWD.
- Startup call site: `daemon/__main__.py:721` calls `load_config()` with no arg (after `sweep_stale_subprocesses()`). `create_app()` calls `load_config().auth` at `daemon/api.py:7544` (no arg) for auth config.
- A second process with a different CWD reads a different file unless `ENSEMBLE_CONFIG` is set explicitly. The live process's actual CWD/env is **UNVERIFIED-BY-MEASUREMENT** (owned by the parallel act; no host probing performed).

**Operational consequence (§15d): the standalone unit must set `WorkingDirectory=/home/nea/agents-ensemble`.**

---

## 9. Routes registered outside the factory + config-gated registrations

### 9.1 Lifespan-registered (NOT in the construction-time table)

1. `/vscode` Mount — `daemon/api.py:4875` (`app.mount("/vscode", vscode_app)`), inside lifespan, after the manager is alive; tagged public at `daemon/api.py:4922` only when `config.auth.enabled and not config.auth.vscode_protected`. Conditional on editor preference / code-server.
2. `/api/mcps-gateway/ws` — `daemon/api.py:7952` (`api_router.include_router(mcp_gateway_router)`) and `daemon/api.py:7979` (app-level mount if the path is outside `/api`), conditional on `MCPS_GATEWAY_ENABLED` (disabled in this run).
3. No other lifespan registrations observed by code reading.

### 9.2 Config-gated registrations INSIDE the factory

| flag (source) | include site (file:line) | routes added when ON | present in this dump? |
|---|---|---|---|
| `auth.enabled` (`daemon/config.py` AuthConfig; worktree `config.yaml:132` = `false`) | `daemon/api.py:7895` `api_router.include_router(mcp_kb_keys_router)` → `/api/mcp/kb/keys` (OAuth2 human lane, protected); `daemon/api.py:7902-7905` `api_router.include_router(auth_router)` → `/api/auth/login`, `/callback`, `/logout`, `/session` (DELETE), `/me` (tagged public exact at `daemon/api.py:7183-7190`). Also `daemon/api.py:7686` `AuthMiddleware` (outermost) and `daemon/api.py:7546-7548` docs kill-switch (`docs_url`/`redoc_url`/`openapi_url` → None when `auth_enabled and not docs_enabled`). | NO — auth.enabled=false in worktree config |
| `MCPS_GATEWAY_ENABLED` (env, default off) | `daemon/api.py:7945-7952` `api_router.include_router(mcp_gateway_router)` → `/api/mcps-gateway/ws`; `daemon/api.py:7978-7979` app-level mount if path outside `/api`. | NO — disabled in this run |
| `config.auth.vscode_protected` (default false; lifespan) | `daemon/api.py:4918-4922` tags `/vscode` public only when `not vscode_protected`. | n/a (lifespan) |
| `live_views.enabled` (default true) | `daemon/api.py:2808` builds passcode substrate + interactive service; `daemon/api.py:940` re-checks. Routes stay registered (router always included); handlers collapse to uniform 404 when disabled. | YES — default true |
| `auth.docs_enabled` (only meaningful when auth.enabled) | `daemon/api.py:7546-7548` sets `docs_url`/`redoc_url`/`openapi_url` to None. | n/a (auth off ⇒ FastAPI defaults ⇒ `/docs`, `/redoc`, `/openapi.json` present) |

### 9.3 Superset statement (completeness claim the negative controls depend on)

The table in §2/§9.1/§9.2 is the **construction-time table under the WORKTREE config** (`auth.enabled=false`; `MCPS_GATEWAY_ENABLED` unset; `live_views.enabled` default true). The **production main process runs with `auth.enabled=true`**, so its route table is a **SUPERSET** of this dump: it additionally registers `/api/auth/*` (5 routes — `/api/auth/login`, `/callback`, `/logout`, `/session`, `/me` — public-tagged at `daemon/api.py:7183-7190`) and `/api/mcp/kb/keys` (protected, `daemon/api.py:7898`), plus `AuthMiddleware` (`daemon/api.py:7686`) and the docs kill-switch behavior (`daemon/api.py:7546-7548`). Negative controls that depend on `/api/auth` presence (row 15 of §12) must be evaluated against the production (auth-ON) configuration, not this dump — the prefix stays in the deny-list because production registers those routes.

**Completeness statement:** construction-time table = 276 routes. Runtime (lifespan) may add `/vscode` (§9.1 #1) and, if enabled, `/api/mcps-gateway/ws` (§9.1 #2). With `auth.enabled=true` the count is higher by the auth-gated routes above.

---

## 10. UNVERIFIED / UNKNOWN / DECISION-NEEDED (unchanged)

- **UNVERIFIED-BY-MEASUREMENT:** live process CWD/env (whether `ENSEMBLE_CONFIG` is set in the live daemon's environment). Owned by the parallel act; no host probing performed here. Code reading (§8e) gives the resolution logic and the startup call site.
- **DECISION-NEEDED:** whether the standalone should serve the public-marked infrastructure probes (`/`, `/livez`, `/readyz`, `/api/health`, `/api/info`, `/api/maintenance/.../availability`, `/docs`, `/redoc`, `/openapi.json`). They carry the public marker but are not customer-facing content. Classified as PUBLIC-CANDIDATE by the marker rule; annotated as probes. Serve-or-not is a design decision for the parallel act. **`/views/livez` is no longer in this list — it is DECIDED (see the next line).**
- **DECIDED — EXCLUDED (caller ruling, §15a):** `/views/livez` — EXCLUDED, FINAL. It stays OUT of `public-path-scope.txt`; the scope file gains no second line. Reason (as ruled): it is public-marked and discloses the subsystem's enabled state AND its roots — an enumeration oracle. — **AMENDED (rev6, §15b): the STANDALONE serves its OWN `/views/livez` (the main's path) with the `roots` FIELD DROPPED and the body reduced to {status, role, enabled, stale, serving}; the EDGE SCOPE is UNCHANGED (the route stays out of `public-path-scope.txt` ⇒ the public hostname can never reach it) and the MAIN's own copy keeps its own body.**
- **UNKNOWN:** whether a "serve-only" entrypoint exists or is planned; none found in this tree (§8b). A same-binary standalone process runs the full lifespan.
- **NOTE:** `limits.metrics_listener_port` (default 9798) is retired from the managed registry; the env var `LIMITS_METRICS_LISTENER_PORT` is the live escape hatch. Operators relying on the config field alone will not get 9798 unless main port is 9797.

---

## Appendix A — dump script (verbatim)

The script lives at `/tmp/lv-standalone-census/route_dump.py` (outside the worktree, as required).
Verbatim source (byte-identical to that file — verified with `diff` below):

```python
"""Route-surface census dump script — live-views standalone public surface.

Builds the ASGI app the way the daemon does (daemon.api.create_app) and
dumps every route in registration order. Construction-time only: the
lifespan is NOT run, so routes registered during lifespan (e.g. the
/vscode mount) are NOT in this table and are enumerated separately by
code reading.

Run with the worktree venv interpreter:
    ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
      /home/nea/ensemble-src-wt-live-views-standalone-public/.venv/bin/python \
      /tmp/lv-standalone-census/route_dump.py

Writes:
    /tmp/lv-standalone-census/route_dump.json
    /tmp/lv-standalone-census/route_dump.md
"""
import inspect
import json
import os
import sys
import time

WORKTREE = "/home/nea/ensemble-src-wt-live-views-standalone-public"
assert os.path.isdir(WORKTREE), WORKTREE
sys.path.insert(0, WORKTREE)

# Provenance assertions: imported modules must resolve under the worktree.
# (The main checkout's editable venv would silently give stale code.)
assert sys.executable.startswith(WORKTREE + "/.venv/"), sys.executable

# Wrap registration primitives BEFORE importing daemon.* so create_app's
# calls are captured.
from fastapi import FastAPI, APIRouter
from starlette.applications import Starlette

REG_EVENTS = []  # list of dicts describing each registration call


def _caller_site():
    for fr in inspect.stack():
        fn = fr.filename
        if fn == __file__:
            continue
        if "fastapi" in fn or "starlette" in fn or "inspect.py" in fn:
            continue
        # normalise to worktree-relative
        rel = fn
        if fn.startswith(WORKTREE + "/"):
            rel = fn[len(WORKTREE) + 1:]
        return rel, fr.lineno
    fr = inspect.stack()[2]
    return fr.filename, fr.lineno


def _record(kind, self_obj, new_route_ids_before, site, extra):
    # Determine which route objects were added by this call.
    added = []
    for r in list(getattr(self_obj, "routes", []) or []):
        if id(r) not in new_route_ids_before:
            added.append(r)
    for r in added:
        evt = {
            "kind": kind,
            "site_file": site[0],
            "site_line": site[1],
            "route_id": id(r),
            "path": getattr(r, "path", None),
            "name": getattr(r, "name", None),
            "endpoint_qualname": None,
        }
        ep = getattr(r, "endpoint", None)
        if ep is not None:
            evt["endpoint_qualname"] = getattr(ep, "__qualname__", None) or getattr(ep, "__name__", None)
            evt["endpoint_module"] = getattr(ep, "__module__", None)
        evt.update(extra)
        REG_EVENTS.append(evt)


_ORIG_FASTAPI_INCLUDE = FastAPI.include_router
_ORIG_API_INCLUDE = APIRouter.include_router
_ORIG_STARLETTE_MOUNT = Starlette.mount
_ORIG_FASTAPI_ADD_API_ROUTE = FastAPI.add_api_route
_ORIG_STARLETTE_ADD_ROUTE = Starlette.add_route


def _wrap_include_router(orig):
    def patched(self, router, *args, **kwargs):
        site = _caller_site()
        before = {id(r) for r in (getattr(self, "routes", []) or [])}
        prefix_kw = kwargs.get("prefix", None)
        extra = {
            "parent_id": id(self),
            "child_id": id(router),
            "parent_type": type(self).__name__,
            "child_type": type(router).__name__,
            "prefix_kwarg": prefix_kw,
            "router_prefix_attr": getattr(router, "prefix", None),
            "tags": getattr(router, "tags", None),
        }
        ret = orig(self, router, *args, **kwargs)
        _record("include_router", self, before, site, extra)
        return ret
    return patched


def _wrap_mount(orig):
    def patched(self, path, app=None, *args, **kwargs):
        site = _caller_site()
        before = {id(r) for r in (getattr(self, "routes", []) or [])}
        extra = {
            "mount_path": path,
            "mounted_app_type": type(app).__name__ if app is not None else None,
            "mounted_app_repr": ("<%s>" % type(app).__name__) if app is not None else None,
            "host": kwargs.get("host"),
            "name": kwargs.get("name"),
        }
        ret = orig(self, path, app, *args, **kwargs)
        _record("mount", self, before, site, extra)
        return ret
    return patched


def _wrap_add_api_route(orig):
    def patched(self, path, endpoint, *args, **kwargs):
        site = _caller_site()
        before = {id(r) for r in (getattr(self, "routes", []) or [])}
        extra = {
            "added_path": path,
            "endpoint_qualname": getattr(endpoint, "__qualname__", None),
            "methods": kwargs.get("methods"),
            "name": kwargs.get("name"),
            "tags": kwargs.get("tags"),
            "response_class": _resolve_response_class(kwargs.get("response_class")),
            "include_in_schema": kwargs.get("include_in_schema"),
        }
        ret = orig(self, path, endpoint, *args, **kwargs)
        _record("add_api_route", self, before, site, extra)
        return ret
    return patched


def _wrap_add_route(orig):
    def patched(self, path, endpoint, *args, **kwargs):
        site = _caller_site()
        before = {id(r) for r in (getattr(self, "routes", []) or [])}
        extra = {
            "added_path": path,
            "endpoint_qualname": getattr(endpoint, "__qualname__", None),
            "methods": kwargs.get("methods"),
            "name": kwargs.get("name"),
        }
        ret = orig(self, path, endpoint, *args, **kwargs)
        _record("add_route", self, before, site, extra)
        return ret
    return patched


FastAPI.include_router = _wrap_include_router(_ORIG_FASTAPI_INCLUDE)
APIRouter.include_router = _wrap_include_router(_ORIG_API_INCLUDE)
Starlette.mount = _wrap_mount(_ORIG_STARLETTE_MOUNT)
FastAPI.add_api_route = _wrap_add_api_route(_ORIG_FASTAPI_ADD_API_ROUTE)
Starlette.add_route = _wrap_add_route(_ORIG_STARLETTE_ADD_ROUTE)

# Now import daemon (triggers create_app twice at module level).
import daemon  # noqa: E402
import daemon.api  # noqa: E402
from daemon import __version__ as _version  # noqa: E402

# Assert imported module paths are under the worktree.
assert daemon.__file__.startswith(WORKTREE + "/"), daemon.__file__
assert daemon.api.__file__.startswith(WORKTREE + "/"), daemon.api.__file__

# Use the module-level app (second create_app result).
app = daemon.api.app

# Build a lookup: route_id -> list of registration events (by endpoint qualname).
# Map endpoint qualname -> events.
by_eq = {}
for ev in REG_EVENTS:
    eq = ev.get("endpoint_qualname")
    if eq:
        by_eq.setdefault(eq, []).append(ev)

# Also map by route id directly where recorded.
by_route_id = {}
for ev in REG_EVENTS:
    # ev doesn't store route_id? it does for _record? We stored route_id in evt. yes.
    rid = ev.get("route_id")
    if rid is not None:
        by_route_id.setdefault(rid, []).append(ev)

# Public marker passes:
# Determine for each route which pass marked it public.
PUBLIC_EXACT = {
    "/livez", "/readyz", "/api/health", "/api/info", "/views/livez",
    "/api/maintenance/checkpoint-cleanup/availability",
    "/docs", "/redoc", "/openapi.json", "/",
    "/api/auth/login", "/api/auth/callback", "/api/auth/logout",
    "/api/auth/session", "/api/auth/me",
}

def public_pass_for(route):
    path = getattr(route, "path", None)
    if not getattr(route, "auth_public_probe", False):
        return None
    if path and path.startswith("/views/public"):
        return "prefix pass _tag_routes_by_path_public (daemon/api.py:8240)"
    if path == "/vscode":
        return "lifespan vscode pass (daemon/api.py:4922)"
    if path in PUBLIC_EXACT:
        return "exact pass _tag_route_classes (daemon/api.py:8302)"
    return "unknown pass"

# host/port constraints
def host_port(route):
    h = getattr(route, "host", None)
    # Mount may carry host in kwargs; check app
    return h

# response class
def _resolve_response_class(rc):
    if rc is None:
        return None
    name = getattr(rc, "__name__", None)
    if name is not None:
        return name
    # FastAPI wraps the default in a DefaultPlaceholder; resolve to
    # the concrete default class so the dump is reproducible across
    # runs (no memory address in the output).
    if "DefaultPlaceholder" in type(rc).__name__:
        return "JSONResponse"
    return type(rc).__name__


def resp_class(route):
    return _resolve_response_class(getattr(route, "response_class", None))

# endpoint file:line
def endpoint_loc(route):
    ep = getattr(route, "endpoint", None)
    if ep is None:
        return None, None
    try:
        f = inspect.getsourcefile(ep)
        if f is None:
            return None, None
        # normalise
        if f.startswith(WORKTREE + "/"):
            f = f[len(WORKTREE) + 1:]
        lines, start = inspect.getsourcelines(ep)
        return f, start
    except (OSError, TypeError):
        return None, None

# reg site + chain for a route
def reg_info(route):
    eq = None
    ep = getattr(route, "endpoint", None)
    if ep is not None:
        eq = getattr(ep, "__qualname__", None)
    # direct by route id
    evs = by_route_id.get(id(route), [])
    if not evs and eq:
        evs = by_eq.get(eq, [])
    # dedup sites
    sites = []
    seen = set()
    for ev in evs:
        key = (ev["site_file"], ev["site_line"], ev.get("kind"))
        if key in seen:
            continue
        seen.add(key)
        sites.append({"file": ev["site_file"], "line": ev["site_line"], "kind": ev["kind"],
                      "prefix_kwarg": ev.get("prefix_kwarg"),
                      "router_prefix_attr": ev.get("router_prefix_attr")})
    # if none, try mount_path matching for Mount
    if not sites and type(route).__name__ == "Mount":
        for ev in REG_EVENTS:
            if ev["kind"] == "mount" and ev.get("mount_path") == getattr(route, "path", None):
                key = (ev["site_file"], ev["site_line"])
                if key not in seen:
                    seen.add(key)
                    sites.append({"file": ev["site_file"], "line": ev["site_line"], "kind": "mount"})
    return sites

# Build dump
routes_out = []
for idx, route in enumerate(app.routes):
    rtype = type(route).__name__
    methods = None
    if hasattr(route, "methods"):
        methods = sorted(route.methods) if route.methods else None
    if rtype in ("WebSocketRoute",):
        methods = ["WEBSOCKET"]
    if rtype == "Mount":
        methods = None
    path = getattr(route, "path", None)
    name = getattr(route, "name", None)
    tags = getattr(route, "tags", None)
    ef, el = endpoint_loc(route)
    sites = reg_info(route)
    is_public = bool(getattr(route, "auth_public_probe", False))
    is_module_lane = bool(getattr(route, "auth_module_lane", False))
    is_protected = bool(getattr(route, "auth_protected", False))
    entry = {
        "index": idx,
        "route_class": rtype,
        "path": path,
        "methods": methods,
        "name": name,
        "tags": tags,
        "auth_public_probe": is_public,
        "auth_module_lane": is_module_lane,
        "auth_protected": is_protected,
        "public_pass": public_pass_for(route),
        "endpoint_qualname": (getattr(getattr(route, "endpoint", None), "__qualname__", None)),
        "endpoint_file": ef,
        "endpoint_line": el,
        "response_class": resp_class(route),
        "host": host_port(route),
        "registration_sites": sites,
    }
    if rtype == "Mount":
        mounted = getattr(route, "app", None)
        entry["mount_target_type"] = type(mounted).__name__ if mounted is not None else None
        entry["mount_target_repr"] = ("<%s>" % type(mounted).__name__) if mounted is not None else None
    routes_out.append(entry)

# Middleware inventory
mw_out = []
for m in getattr(app, "user_middleware", []) or []:
    mw_out.append({
        "middleware_class": getattr(m, "cls", None).__name__ if getattr(m, "cls", None) is not None else str(m),
        "options": {k: (v if not callable(v) else f"<callable {getattr(v,'__name__',v)}>")
                    for k, v in (getattr(m, "options", {}) or {}).items()},
    })

# Router inventory: unique routers seen in include events
router_ids = set()
for ev in REG_EVENTS:
    if ev["kind"] == "include_router":
        router_ids.add(ev["child_id"])
# We don't have router objects anymore; record from events
router_events = [ev for ev in REG_EVENTS if ev["kind"] == "include_router"]

# Provenance
prov = {
    "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "worktree": WORKTREE,
    "head_sha": None,
    "interpreter": sys.executable,
    "python_version": sys.version,
    "daemon_file": daemon.__file__,
    "daemon_api_file": daemon.api.__file__,
    "version": _version,
}
# head sha via git
import subprocess
try:
    sha = subprocess.check_output(["git", "-C", WORKTREE, "rev-parse", "HEAD"], text=True).strip()
    prov["head_sha"] = sha
except Exception as e:
    prov["head_sha_error"] = str(e)

# fastapi/starlette versions
try:
    import fastapi as _f, starlette as _s
    prov["fastapi_version"] = _f.__version__
    prov["starlette_version"] = _s.__version__
except Exception as e:
    prov["versions_error"] = str(e)

# uv sync used? check .venv exists
prov["venv_exists"] = os.path.isdir(os.path.join(WORKTREE, ".venv"))

dump = {
    "provenance": prov,
    "counts": {
        "total": len(routes_out),
        "by_class": {},
    },
    "middleware": mw_out,
    "routes": routes_out,
    "registration_events": REG_EVENTS,
}

from collections import Counter
dump["counts"]["by_class"] = dict(Counter(r["route_class"] for r in routes_out))

# Write JSON
out_dir = "/tmp/lv-standalone-census"
os.makedirs(out_dir, exist_ok=True)
json_path = os.path.join(out_dir, "route_dump.json")
with open(json_path, "w") as f:
    json.dump(dump, f, indent=2, default=str)

# Write MD table
md_path = os.path.join(out_dir, "route_dump.md")
with open(md_path, "w") as f:
    f.write("# Route dump (construction-time) — live-views standalone public surface\n\n")
    f.write(f"HEAD: {prov['head_sha']}  generated: {prov['generated_at']}\n")
    f.write(f"interpreter: {prov['interpreter']}  python: {prov['python_version'].split()[0]}\n")
    f.write(f"daemon: {prov['daemon_file']}\n")
    f.write(f"total routes: {len(routes_out)}\n\n")
    f.write("| idx | class | methods | path | name | public? | pass | endpoint file:line | reg sites |\n")
    f.write("|---|---|---|---|---|---|---|---|---|\n")
    for r in routes_out:
        methods = ",".join(r["methods"]) if r["methods"] else "-"
        el = f"{r['endpoint_file']}:{r['endpoint_line']}" if r["endpoint_file"] else "-"
        sites = "; ".join(f"{s['file']}:{s['line']}" for s in r["registration_sites"]) or "-"
        f.write(f"| {r['index']} | {r['route_class']} | {methods} | `{r['path']}` | {r['name']} | {r['auth_public_probe']} | {r['public_pass'] or '-'} | {el} | {sites} |\n")
    f.write("\n## Middleware (app.user_middleware order)\n\n")
    for i, m in enumerate(mw_out):
        f.write(f"{i}. {m['middleware_class']} {m['options']}\n")
    f.write("\n## Registration events (raw)\n\n")
    for ev in REG_EVENTS:
        f.write(f"- {ev['kind']} site={ev['site_file']}:{ev['site_line']} path={ev.get('path') or ev.get('mount_path') or ev.get('added_path')} prefix_kw={ev.get('prefix_kwarg')} router_prefix={ev.get('router_prefix_attr')}\n")

print("WROTE", json_path)
print("WROTE", md_path)
print("TOTAL ROUTES:", len(routes_out))
print("BY CLASS:", dump["counts"]["by_class"])
# public count
pub = [r for r in routes_out if r["auth_public_probe"]]
print("PUBLIC-CANDIDATE (auth_public_probe=True):", len(pub))
print("MODULE-LANE:", sum(1 for r in routes_out if r["auth_module_lane"]))
print("PROTECTED (explicit):", sum(1 for r in routes_out if r["auth_protected"]))
```

Verification: `diff /tmp/lv-standalone-census/route_dump.py <(sed -n '/^## Appendix A/,/^## 11\./p' census | sed -n '/^```python$/,/^```$/p' | sed '1d;$d')` returns rc=0 (no output).

## 11. Public paths allow-list

### 11.0 Artifact split (precision pass)

The allow-list is delivered as TWO files in the same directory:
- `public-path-scope.txt` — the **ONLY copy source**. Prose-free: its entire content is the path line(s) (currently exactly one line: `/views/public`). No comments, no hostname, no backend, no arrow. The edge lane copies only its non-comment, non-empty lines into the route's path scope.
- `public-path-scope.README.md` — context only (interactive router facts, excluded probes, token-rotation finding, point-of-use flags). It is NOT copied into the route. See §11.1 for the .txt verbatim and §11.5 for the marker-vs-customer-set note.

### 11.1 `public-path-scope.txt` (verbatim — one line, no prose)

```
/views/public
```

(File on disk: 14 bytes = `/views/public` (13 chars) + one trailing `\n`. sha256 `f6bc749829a90e351a528a9da1d9a319ce1afae51a76880c21df5f40d492f04d`. The census quote above matches the file's single path line byte-for-byte.)

### 11.2 Derivation table (line → source mount → covering routes)

| allow-list line | source mount (file:line) | covering routes (dump indices) |
|---|---|---|
| `/views/public` | `daemon/routers/live_views.py` `APIRouter(prefix="/views")` at line 2301, with public sub-routes declared under `/public/...`; included at `daemon/api.py:8215`; prefix-tagged public at `daemon/api.py:8240` (`_tag_routes_by_path_public(app, path_prefix="/views/public")`) | 259 GET `/views/public/interactive/{view_id}/state`; 260 POST `.../answer`; 261 POST `.../commit`; 262 POST `.../notify`; 265 GET `/views/public/assets/mermaid/mermaid.min.js`; 266 HEAD same; 267 GET `/views/public/board/index.html`; 268 HEAD same; 269 GET `/views/public/{root_name}/{rel_path:path}`; 270 HEAD same; 271 POST same (verify) |

**Subsumption argument (why a single line, not 11):** every customer-facing public family is declared as a sub-route of the `/views` router (`daemon/routers/live_views.py:2301`, `prefix="/views"`) with a path beginning `/public/...`, OR as a sub-route of the interactive router whose `INTERACTIVE_PREFIX = "/views/public/interactive"` (`daemon/routers/live_view_interactive.py:116`). The public prefix tag (`daemon/api.py:8240`) is applied with `path_prefix="/views/public"`, which is exactly the common prefix. No public-marked route lives outside `/views/public` except infrastructure probes (§11.1 excluded list) and the SPA shell `/` (which is the admin UI entry, not customer content). Therefore `/views/public` is the mathematically minimal allow-list; adding `/views/public/interactive`, `/views/public/assets/mermaid/mermaid.min.js`, `/views/public/board/index.html`, or `/views/public/{root_name}/{rel_path:path}` as separate lines would be redundant (each is a subset of `/views/public`). Omitting `/views/public` would drop the entire public surface.

### 11.3 Per-public-path AUTH table (edge lane visibility)

| path (from dump) | auth mechanism | CSRF/origin gate | CORS | response class |
|---|---|---|---|---|
| `/views/public/interactive/{view_id}/state` (259) | per-view 256-bit write token (`X-View-Write-Token` or `token` body) → 401 `write_token_invalid`; unknown view → uniform 404. **Read endpoint is gated too** — `_authorize` at `daemon/routers/live_view_interactive.py:758` (state), `:782` (answer), `:841` (commit), `:893` (notify); docstring `:753-756` notes state discloses the question set and in-flight answers. **One token per view serves all four endpoints**, minted at publish time by the agent-side tool `view_qa_publish` (`daemon/tools/live_view_qa.py:302`; `view_id = secrets.token_hex(16)`, `write_token = secrets.token_urlsafe(32)`, only `write_token_hash` stored — `daemon/services/live_view_interactive_service.py:87-89`), never by the router; verification `:208-219` (`hmac.compare_digest`). **No origin/CSRF gate** in that file (0 occurrences of `_same_host_origin_check`). | global CORS only (no `_same_host_origin_check`) | global `CORSMiddleware` (allow_origins `*`, credentials) | JSON, `Cache-Control: no-store` |
| `/views/public/interactive/{view_id}/answer` (260) | same write token | same | same | JSON |
| `/views/public/interactive/{view_id}/commit` (261) | same write token + shared per-client `VerifyRateLimiter` → 429 `rate_limited` | same | same | JSON |
| `/views/public/interactive/{view_id}/notify` (262) | same write token + same limiter → 429 | same | same | JSON |
| `/views/public/assets/mermaid/mermaid.min.js` (265/266) | none (gate-free vendored bytes). **Not origin-checked at all**; the only failure mode is **500 `{"error":"asset unavailable"}`** when the vendored record is missing/hash-mismatched (`daemon/routers/live_views.py:426-443`); headers `_ASSET_HEADERS` (`default-src 'none'` + nosniff). | none | global CORS | bytes + ETag / 304 |
| `/views/public/board/index.html` (267/268) | **PASSCODE-gated shell** — the board page IS the passcode entry point. The global singleton row `("board","index.html")` is fetched at `daemon/routers/live_views.py:3173`; an anonymous GET returns the **passcode-entry interstitial (HTTP 200 HTML form, `:3222`)** — not the board, not a 404. A valid grant cookie (`view_grant`, `:3184-3198`) renders the board (200, `no-store` + nonce CSP); a locked row returns the **200 locked notice** (`:3221`); a missing row / disabled subsystem / unwired passcode service returns the **uniform 404** (`:3174-3178`, `:3168-3172`). GET never mints a grant (`:3175-3178`). **Not origin-checked** (the router's only `_same_host_origin_check` call is `:3005`, inside the passcode verify POST). | none (GET not origin-checked) | global CORS | HTML (interstitial 200 / board 200 / locked notice 200 / uniform 404) |
| `/views/public/{root_name}/{rel_path:path}` GET/HEAD (269/270) | passcode gate: `ViewPasscodeService` + grant cookie; per-view passcode (Fernet, `SYSTEM_ENCRYPTION_KEY`); lockout threshold (default 10); grant TTL (default 86400s) | `_same_host_origin_check` (Origin/Referer + `Sec-Fetch-Site: cross-site` attestation; trusted hosts gated on `live_view_external_base_url_fallback`) | global CORS | HTML / file bytes / uniform 404 |
| `/views/public/{root_name}/{rel_path:path}` POST (271) | same passcode + per-IP `VerifyRateLimiter` (default 5/5 per min) → 429 | same `_same_host_origin_check` | global CORS | JSON (verify result) |

**Edge-lane consequence:** Board and page lane answer **200 with a passcode-entry interstitial** when anonymous — HTTP 200 must NOT be read as "content served". The interactive lane answers **401 `write_token_invalid`** without the per-view token (reads included). The mermaid alias is the ONLY gate-free, 200-on-content path.

### 11.4 Token-rotation finding

`view_qa_rotate_token` is an **AGENT-SIDE TOOL ONLY**, not an HTTP endpoint:
- Registered under category `"view-qa"` in `daemon/tools/live_view_qa.py:296-300` (`@register_tool_category("view-qa")`), implementation at `daemon/tools/live_view_qa.py:594`.
- `grep -n "rotate" daemon/routers/live_view_interactive.py` returned **no matches** — the interactive router (`daemon/routers/live_view_interactive.py`) exposes only `state` (745), `answer` (772), `commit` (812), `notify` (869).
- It runs in the MAIN daemon (agent-callable tool surface), touching the published page on the reports root and re-rendering it with a new token.
- **Conclusion:** excluded from `public-path-scope.txt`. Publishing a token-rotation capability under a public hostname is unacceptable; it remains main-daemon-only.

---

## 12. MAIN-app paths DENY-LIST

Families that must NOT be reachable through a public hostname, with concrete prefixes and a ready probe (method + path from the dump) for a black-box refusal test.

| # | family | deny prefix(es) | why | ready probe (method + path) |
|---|---|---|---|---|
| 1 | Admin UI (SPA shell + assets) | `/`, `/{path:path}` | main frontend; instance/job/settings surfaces | refusal probe: `GET /index.html` (**catch-all fall-through** — no exact route; only match idx 275 `/{path:path}`). `GET /` (idx 256) is PUBLIC-CANDIDATE → DECISION-NEEDED (§10): probe documents, does not assume refusal |
| 2 | Instance API | `/api/instances`, `/api/instances/{instance_id}/*` | spawn/terminate/pause/resume/message/answer/todo control | `GET /api/instances` (idx 14); `POST /api/instances` (idx 13) |
| 3 | Job / work / mission / queue API | `/api/jobs`, `/api/work`, `/api/missions`, `/api/queues` (incl. `/api/queues/defer-blocked`) | job submission, work management, queue state | `GET /api/jobs` (idx 63); `GET /api/work` (no exact probe in dump — prefix-level probe) |
| 4 | Agent management | `/api/agents`, `/api/custom-agents` | agent CRUD | `GET /api/agents` (idx 6) |
| 5 | Source/schedule/webhook | `/api/sources`, `/api/schedules`, `/api/webhooks` | external integrations, webhook secrets | `GET /api/sources` (idx 40); `GET /api/schedules` (idx 51) |
| 6 | Settings / config / database / migration | `/api/settings`, `/api/database`, `/api/migration` | operator config, DB, migration | `GET /api/settings/language` (idx 145); `POST /api/database/switch` (idx 144) — no GET exists for either prefix |
| 7 | Snapshots / blueprints / projects | `/api/snapshots`, `/api/projects`, `/api/projects/{id}/blueprints` | project data, snapshot restore | `GET /api/snapshots` (idx 168) |
| 8 | Skills / skill-bank / tool-usage | `/api/skills`, `/api/skill-bank`, `/api/tool-usage` | skill authoring, tool metrics | `GET /api/skills` (idx 100) |
| 9 | Rooms / notifications / nest-reports | `/api/rooms`, `/api/notifications`, `/api/nest-reports` | chat rooms, notifications | `GET /api/notifications/stream` (idx 138); (no bare `/api/notifications` route) |
| 10 | Maintenance / wedge / recovery | `/api/maintenance`, `/api/wedge-captures`, `/api/recovery` | maintenance ops, recovery | `POST /api/maintenance/checkpoint-cleanup/execute` (idx 205); note idx 202 `.../availability` is the ONE public-marked route in this family |
| 11 | Metrics / resources / engine | `/api/metrics`, `/api/resources`, `/api/engine` | resource/metrics/engine control | `GET /api/metrics` (idx 211) |
| 12 | MCP / KB / gateway | `/api/mcp`, `/api/mcps-gateway`, `/api/mcp/kb`, `/api/mcp/kb/sse` | MCP tool surface, KB | `GET /api/mcps-gateway/machines` (idx 251) |
| 13 | Prompts / memoir | `/api/prompts`, `/api/memoir` | persona approval | `GET /api/prompts/pending-count` (idx 244) |
| 14 | Plane / (project-scoped) DLQ | `/api/plane`, `/api/projects/{project_id}/dlq` (DLQ is project-scoped; no bare `/api/dlq`) | Plane sync, dead-letter | `POST /api/plane/sync/{project_id}` (idx 225); `POST /api/projects/{project_id}/dlq/replay-all` (idx 124) |
| 15 | Auth self (non-public) | `/api/auth/*` (config-gated: exists only when `auth.enabled=true`; see §9.2/§9.3) | auth self-service + admin seam | **CONFIG-DEPENDENT probe:** with auth ON, `GET /api/auth/me` is public-tagged (`daemon/api.py:7189`) and `GET /api/auth/admin/*` must stay protected (the admin seam); with auth OFF (this dump) there are **zero** `/api/auth` routes, so the probe returns 404 (no route). Do not assert "login/callback/logout/session/me are public" from this dump — that claim comes from the code tags at `daemon/api.py:7183-7190` for the auth-ON configuration. |
| 16 | Docs / schema | `/docs`, `/redoc`, `/openapi.json`, `/docs/oauth2-redirect` | schema disclosure, interactive docs | `GET /docs/oauth2-redirect` (fall-through/404); `/docs` (idx 1), `/redoc` (idx 3), `/openapi.json` (idx 0) are PUBLIC-CANDIDATE probes — DECISION-NEEDED (§10): if the standalone serves the public subset verbatim the expectation is 200; the probe DOCUMENTS the decision, it does not assume refusal |
| 17 | Direct (non-public) views lane | `/views/{root_name}/{rel_path:path}` (idx 272-273) | read-only lane over every registered root, behind operator auth | `GET /views/designer-artifact/<rel>` (idx 273) |
| 18 | Direct mermaid asset | `/views/assets/mermaid/mermaid.min.js` (idx 263-264) | same asset, auth-gated | `GET /views/assets/mermaid/mermaid.min.js` (idx 263) |
| 19 | SPA catch-all | `/{path:path}` (idx 275) | fallback that serves index.html / assets | `GET /some-unknown-path` |
| 20 | WebSockets | (none in construction-time table) | realtime channels | **No WebSocketRoute exists** in this app's route table (classes: 270 APIRoute + 4 Route + 2 Mount, zero WebSocketRoute). `GET /ws` matches nothing and falls through to the SPA catch-all (idx 275) — must still be refused at the edge. No websocket registration exists in the factory (mcps_gateway is flag-gated and disabled in this run; no other `@app.websocket` / `add_api_websocket_route` found). CONFIG-DEPENDENT probe: the tree's only WS route is `/api/mcps-gateway/ws`, registered only when `MCPS_GATEWAY_ENABLED=1` (guard `daemon/api.py:7978`, include `daemon/api.py:7979`); where registered, probe with a real WebSocket upgrade handshake (not a plain GET). |
| 21 | Health probes (main) | `/livez`, `/readyz` | daemon liveness/readiness | `GET /livez` (idx 257) and `GET /readyz` (idx 258) are PUBLIC-CANDIDATE probes → DECISION-NEEDED (§10): probe documents, does not assume refusal |
| 22 | Subsystem probe | `/views/livez` (idx 274) | discloses subsystem state | `GET /views/livez` (idx 274) is PUBLIC-CANDIDATE → **DECIDED (§10 → §15b rev6): the STANDALONE serves its OWN `/views/livez` — the MAIN'S path — with the `roots` FIELD DROPPED and the body reduced to {status, role, enabled, stale, serving}; the EDGE SCOPE is UNCHANGED (the route stays out of `public-path-scope.txt` ⇒ the public hostname can never reach it), and the MAIN's own copy keeps its own body (phase B's).** The probe documents the MAIN's route; the standalone's route is a DIFFERENT handler |
| 23 | Metrics listener | (separate listener, not an app route) | 127.0.0.1:9798 exposition | `GET /metrics` on main HTTP port (no route) |

**Registered roots the direct lane exposes (if reachable):** `designer-artifact`, `planning`, `tmp-images`, `reports`, `maintenance-reports`. The three seeded roots (`designer-artifact`, `planning`, `tmp-images`) come from pydantic defaults (`daemon/config.py:6236-6300`), NOT from the worktree `config.yaml` (its `live_views:` block is commented out); `reports` and `maintenance-reports` are daemon-injected at lifespan (`inject_reports_live_view_root` / `inject_maintenance_results_live_view_root`, `daemon/api.py:2746`/`:2764`). The direct lane (`daemon/routers/live_views.py:3431`) is GET/HEAD only but serves file bytes for any of these roots — publishing it would expose planning/designer artifacts/tmp images/reports publicly.

**Auth class of the bulk `/api/*` surface:** default-deny (untagged = oauth2-protected) per `_tag_route_classes` (`daemon/api.py:7153-7218`); module-lane exceptions are `/api/webhooks*`, `/api/mcp/kb`, `/api/mcp/kb/sse` (module owns auth, NOT public); public-probe exceptions are `/api/health`, `/api/info`, `/api/maintenance/checkpoint-cleanup/availability`.

---

## 13. INTERIM-ROUTE VERDICT INPUT (facts only)

### (i) What an UNRESTRICTED catch-all for view.ensem.dev → 192.168.1.151:9797 would expose

Enumerated from the deny-list (§12). Any of these becomes publicly reachable because the main port serves them all:

- **Instance control** (§12 #2): `GET/POST/DELETE /api/instances`, pause/resume/terminate/answer/todo edges — effectively remote instance spawn/kill and message injection. Probes `GET /api/instances` (idx 14), `POST /api/instances` (idx 13).
- **Job submission** (§12 #3): `/api/jobs`, `/api/work`, `/api/missions`, `/api/queues` — arbitrary job enqueue and queue inspection.
- **Agent management** (§12 #4): `/api/agents`, `/api/custom-agents` — agent CRUD.
- **Settings / DB / migration** (§12 #6): `/api/settings`, `/api/database`, `/api/migration` — operator configuration, DB access, schema migration triggers.
- **Secret-adjacent surfaces** (§12 #5,#12,#14): `/api/webhooks` (X-Webhook-Secret is the sole credential but the endpoint is reachable), `/api/mcp/kb*` (module-lane keys), `/api/plane` (Plane sync trigger). These are module-lane, not unauthenticated, but they sit on a public hostname.
- **Schema disclosure** (§12 #16): `/openapi.json` (idx 0), `/docs` (idx 1), `/redoc` (idx 3) — full API schema and interactive docs.
- **Unauthenticated direct views lane** (§12 #17): `/views/{root_name}/{rel_path:path}` (idx 272-273) — serves file bytes from every registered root (`designer-artifact`, `planning`, `tmp-images`, `reports`, `maintenance-reports`) including planning/designer artifacts and tmp images, with no passcode gate (the direct lane is auth-gated by OAuth proxy, not by passcode; behind a public hostname with no proxy it is effectively open).
- **`/vscode` code-server mount** (§9 #1): conditional on stored editor preference; if present, exposes an interactive code-server behind the public name.
- **WebSockets** (§12 #20): realtime channels if registered.
- **Health probes** (§12 #21): `/livez`, `/readyz` (idx 257-258) — daemon liveness/readiness and version.
- **Admin UI** (§12 #1): the SPA shell (`/`, idx 256) and asset catch-all (`/{path:path}`, idx 275).
- **Metrics** (§12 #23): not on the main port's route table, but the metrics listener binds 127.0.0.1:9798 (loopback) — unreachable externally unless separately exposed.

### (ii) What a PATH-RESTRICTED route to 192.168.1.151:9797 would still couple to

Even with an allow-listed path scope, the public surface still rides the main daemon process. Facts (file:line), no recommendation:

- **Same process / lifespan** (§8b): the main daemon runs the full lifespan (`daemon/api.py:968-5701`) — DB pool, job workers, schedulers, source adapters, MCP, RAG, report-delivery recovery, boot sweep. Public-surface availability = main daemon availability; restart/promote/quiesce windows (per `upgrade-01-promote-auto-resume-no-pause` POK) take the public surface down with them.
- **Auth posture** (§1, §3): global `CORSMiddleware` at `daemon/api.py:7642` sets `allow_origins=["*"]` (default) with `allow_credentials=True`; `AuthMiddleware` at `daemon/api.py:7686` runs outermost when auth enabled. The `/views/public` prefix is proxy-exempt (code-seeded tag at `daemon/api.py:8240`); the public lane has NO per-route auth and relies on the passcode/write-token gates (§3). The OAuth-proxy position relative to 9797 is an operator concern outside this census.
- **Main port exposure** (portmap-01 POK): `daemon/api.py` binds the API on `0.0.0.0` (config `daemon.host`, default `0.0.0.0` per `daemon/config.py:695`-area; `daemon.host` field). The main port is reachable on the internal network regardless of the public route.
- **Prefix inheritance**: any future route added under `/views/public` automatically becomes publicly reachable through the restricted route — the allow-list is prefix-based, so new sub-routes inherit public reachability without an explicit gate change.
- **Host-capture / base URL** (§8d): `BaseURLResolver` (`daemon/services/live_views.py:630-730`) uses `external_base_url` (yaml-wins over env) as tier-1; the passcode origin gate (`_same_host_origin_check`, `daemon/routers/live_views.py:1560`) consults `live_view_external_base_url_fallback` (`daemon/api.py:4016-4034`) which is copied once at lifespan from `config.live_views.external_base_url`. The public hostname must be consistent with this chain or form POSTs fail.
- **Passcode cipher dependency**: `ViewPasscodeCipher` requires `SYSTEM_ENCRYPTION_KEY` (`daemon/api.py:2835-2847`); if absent, the public lane collapses to uniform 404 (fail-closed) while the main daemon stays up.

---

## 14. SAFE-BY-CONSTRUCTION STATEMENT

> A public hostname pointed at the **standalone** listener is safe by construction: that listener serves only the public surface (the `/views/public` prefix and nothing else), so there is no admin/instance/job/settings surface to leak regardless of configuration drift. A public hostname pointed at the **main port** (192.168.1.151:9797) is NOT safe by construction: that port serves the entire admin/instance/job API plus the public surface, and safety would depend entirely on the correctness and maintenance of an external path allow-list. The standalone listener is the only construction that makes the public hostname safe by default.

**Marker-vs-customer-set (precision pass):** the public MARKER is broader than the customer-facing set — `/` (admin SPA shell, idx 256) and 9 infrastructure probes carry `auth_public_probe=True` (idx 0 `/openapi.json`, 1 `/docs`, 3 `/redoc`, 4 `/api/health`, 5 `/api/info`, 202 `/api/maintenance/checkpoint-cleanup/availability`, 257 `/livez`, 258 `/readyz`, 274 `/views/livez`). Therefore the allow-list is the CUSTOMER-FACING subset `/views/public`, NOT "everything the app marks public". A route scoped from the marker would publish the admin SPA shell and schema docs; scoping from `/views/public` publishes only the passcode lane + interactive endpoints + board + mermaid asset.

**Caveat (D14):** no serve-only/standalone entrypoint exists in this tree TODAY (§8(b)). §14 states the property of the TARGET construction — the standalone listener, once built, serves only the public surface and is therefore safe by construction; a public hostname pointed at the main port is not.

---

## 15. CALLER RULINGS + STANDALONE SPEC (recorded 2026-12-12)

Rulings recorded verbatim as issued by the caller on 2026-12-12. Documentation only — no new analysis, no re-derivation; the path artifact is unchanged. **AMENDMENT NOTE (rev6): §15b carries the leader-ruled D-7 amendment (the PATH is named); §15a and every other section stand as issued — documentation only, no new analysis, no re-derivation; the path artifact is unchanged.**

### 15a. RULING ON `/views/livez`: EXCLUDED — FINAL

`public-path-scope.txt` gains NO second line; it stays exactly one line `/views/public` (14 bytes, sha256 `f6bc749829a90e351a528a9da1d9a319ce1afae51a76880c21df5f40d492f04d`) and is final. Nobody may infer a second line. Reason (as ruled): `/views/livez` is public-marked and **discloses the subsystem's enabled state AND its roots — an enumeration oracle**; the standalone must not expose it.

### 15b. The standalone's HEALTH SIGNAL is a different thing (specified) — **AMENDED (rev6): THE PATH IS NAMED — EVERY OTHER ELEMENT OF rev5 STANDS**

**rev5 — THE RULING AS ISSUED (preserved verbatim):**

> ONE NEW, reduced, anonymous-safe health route carrying **{status, role, enabled, stale, serving}** — **NO version, NO base, NO root names** — placed **OUTSIDE the `/views/public` prefix**, so the public hostname cannot reach it and it is probeable only from the LAN/loopback where the operator lives. The main's own `/livez`, `/readyz`, `/docs`, `/redoc`, `/openapi.json` are **NOT served by the standalone** (they are in the deny-list; the standalone serves the public set and nothing else).

**rev6 — THE AMENDMENT** (the plan lane's `plan.md` §8 **D-7** row; the leader ruled the merits on 2026-12-12; **THE PATH ARTIFACT DOES NOT MOVE**): **rev5 left the PATH OPEN ("ONE NEW ... route") and the path is NOW NAMED. EVERYTHING ELSE rev5 specified STANDS.**

| # | Item | The amendment (rev6) |
|---|---|---|
| 1 | **The path** | **`/views/livez` — THE MAIN'S OWN PATH** (`daemon/api.py:8242` — the decorator `@app.get("/views/livez", include_in_schema=False)`; the handler at `:8243`). **THE ROUTE IS NOT NEW; THE BODY IS** — the standalone serves its OWN handler with rev5's reduced body and **NO `roots` FIELD**. The main's own `/views/livez` keeps its own body (phase B's); the standalone never mounts the main's route |
| 2 | **Why that path** | **ONE probe path serves BOTH processes** ⇒ ceremony gate G3 (`GET /views/livez` → 200 `serving` **from the LAN address** `192.168.1.151:9850`), LEG 4's health probe and LEG 6's boot/restart leg keep working whether the main is up or stopped. A second, invented path would make every one of those probes ambiguous |
| 3 | **Edge safety (UNCHANGED)** | `/views/livez` starts `/views/l` ⇒ it NEVER matches the edge's `PathPrefix /views/public` ⇒ the edge never forwards it ⇒ it is a DIRECT LAN probe ⇒ **NO `URLRewrite` filter is needed**, and **`public-path-scope.txt` DOES NOT MOVE** (one line `/views/public`; 14 bytes; sha256 `f6bc7498…f04d`; git blob `2a61d786…`) |
| 4 | **§15a is NOT amended and NOT weakened** | its `EXCLUDED — FINAL` ruling continues to govern the **EDGE SCOPE** (the route never enters the public scope file ⇒ the public hostname can never reach it) and the **MAIN's** public surface. What the standalone serves is the MAIN'S PATH with the **`roots` FIELD dropped** — the enumeration oracle §15a names is **NOT present in the standalone's body** |
| 5 | **The discriminator** | the body carries **`role`** (`public-surface` vs `main`) ⇒ the two processes are distinguishable at the same path |
| 6 | **The two ACCEPTED COSTS** | the bodies **DIFFER** (the main keeps `roots` in its neutral shape; the public shape is the safe one) and the reduced body **must NOT grow a `roots` field back** |
| 7 | **The keeping-check** | `test_health_drops_roots` + `test_health_anonymous_body_is_exactly_the_disclosure_set` (phase A §13.1) hold item 6 true; **LEG 8**'s census-vs-edge-scope gate holds item 3 true |
| 8 | **The owner** | the **ENSEMBLE-53 plan lane** (the owner of this amendment and of `plan.md` §8's D-7 row; the leader ruled the merits, the plan lane carries the row) |

**WHAT DID NOT MOVE:** the path artifact (`public-path-scope.txt` — one line, 14 bytes, sha256 `f6bc7498…f04d`), **§15a**, and every other section of this census.

### 15c. Answer (1) METRICS CONTENTION — carried into implementation

**The standalone MUST NOT START the metrics listener.** Derive rule = main port + 1 (`metrics_listener.py:149/:152`, `api.py:3259-3336`, `derive_metrics_port` `:3313-3317`); a standalone whose main port resolved to 9797 would try 9798, and on its own port it would try **9851**; if it ever did contend, the loser **SILENTLY loses its metrics listener and keeps running** (`start()` catches at `metrics_listener.py:578-602`; `api.py:3324-3330`) — which is why **the started-set allowlist test must assert the metrics listener is ABSENT, not merely that the port is free**.

### 15d. Answer (2) CONFIG PATH — carried into implementation

The standalone's unit must set **`WorkingDirectory=/home/nea/agents-ensemble`** so it reads the SAME install-root `config.yaml` as the main (`ENSEMBLE_CONFIG` unset; `load_config` is CWD-relative — `daemon/config.py:10194/:10214`, startup `daemon/__main__.py:721`, `daemon/api.py:7544`); a second process with a different CWD reads a different file.

### 15e. Answer (3) ENABLE SEMANTICS — carried into implementation

`live_views.enabled` does **not** un-mount the router today (include at `daemon/api.py:8215` is unconditional; disabled collapses handlers to uniform 404 at `daemon/routers/live_views.py:2371/2553/3168` and refuses `view_link` minting), so **"disabled mounts nothing" is a CHANGE this release makes** and is specified as such in the plan.

---

*End of census. Raw dumps: `route-dump.json`, `route-dump.md`. Script: `/tmp/lv-standalone-census/route_dump.py` (verbatim in Appendix A).*
