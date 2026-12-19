# HANDOFF — auth-session-auto-refresh (auth session auto-refresh: daemon + FE)

- Commission: Build auth session auto-refresh — ensemble FE + daemon. Emperor's decision (Discord, 2026-12-19): "okay, go ahead, support refresh, i think sonic team is good enough."
- Task worktree: /home/nea/ensemble-src-wt-auth-session-auto-refresh
- Feature branch: feature/auth-session-auto-refresh
- Base: origin/latest @ f77f3bec8816a50b232e784646785d8ee6c1f1c1 (v0.32.91)
- Re-synced onto: origin/latest @ e5e17714c45e4208af7f92d1dfb8c162e29326e5 (v0.32.92) — merge 9654edfd2 (clean; no overlap with our files)
- Integration tip: 9654edfd283b789132833229608870cdd61248b4
- Modules: `auth-refresh-daemon` (sonic/auth-refresh-daemon @ 1124c34c9a21a4b63e71ef01b92a4e1131f6241b, merged b772334f8); `auth-refresh-fe` (sonic/auth-refresh-fe @ 5cf8d4a6e, merged 171ef564a)
- Complexity verdict: MEDIUM

## Files touched across modules

### auth-refresh-daemon (daemon half)
- `daemon/routers/auth.py` — new `POST /api/auth/refresh` route
- `daemon/api.py` — ONE line: `"/api/auth/refresh"` added to the PUBLIC exact-template tuple in `_tag_route_classes`
- `daemon/services/auth_service.py` — `AuthService.refresh_session(session_id, *, client_ip)`
- `daemon/repositories/auth_session/repository.py` — `AuthSessionRepository.extend_session` (unconditional expiry extension)
- `daemon/middleware/auth.py` — extracted module-level `build_csrf_origin_policy`; `_csrf_origin_policy` delegates (behavior-identical)
- `tests/integration/test_auth_refresh.py` — NEW (10 tests)
- `tests/integration/test_auth_middleware_derivation.py` — expected public set gains `/api/auth/refresh`

### auth-refresh-fe (FE half)
- `frontend/src/app/services/auth-refresh.service.ts` — NEW (single-flight refresh + csrf cookie read at call time)
- `frontend/src/app/services/session.service.ts` — proactive refresh timer + visibilitychange pause/resume
- `frontend/src/app/services/auth-redirect.interceptor.ts` — 401 → single-flight refresh → retry ONCE → redirect
- `frontend/src/app/services/auth-refresh.service.spec.ts` — NEW
- `frontend/src/app/services/session.service.spec.ts` — NEW
- `frontend/src/app/services/auth-redirect.interceptor.spec.ts` — extended

## What changed

**Daemon.** New `POST /api/auth/refresh`, public-probe tagged by EXACT template `/api/auth/refresh` (never a prefix; the reserved `/api/auth/admin/*` seam stays protected). Public-exact routes bypass the middleware's auth pass, so the route self-validates the presented `ensemble_sid` fail-closed (`validate_session(..., touch=False)` → 401 `AUTH_REQUIRED` on missing/expired/invalid, ip-subnet check retained). When the EXISTING C1 CSRF predicate applies (`csrf_applies`: Origin/Referer present), it composes the shared helpers — `validate_browser_lane_origin` against a `CSRFOriginPolicy` built by the shared `build_csrf_origin_policy` (extracted from the middleware, method delegates) → 403 `CSRF_ORIGIN_MISMATCH`; then `validate_csrf_header` REQUIRED (missing or wrong `x-csrf-token` → 403 `CSRF_TOKEN_MISMATCH`). On success: UNCONDITIONAL DB expiry extension (`extend_session`: `expires_at = now + ttl`, `last_used_at = now` — NOT the min-interval-gated `renew_sessions`, which silently skips rows touched <60 s ago and would have reissued the cookie WITHOUT extending the row for active users), reissues `ensemble_sid` + `ensemble_csrf` with fresh Max-Age=`session_ttl_seconds`, returns the `/me`-shaped body `{subject, scopes, auth_method, expires_at}` with the NEW expiry, and emits exactly ONE `[AuthAudit] event=session_refreshed subject=<subject>` line (subject only, no cookie values). The middleware's only-when-present token semantics (OD-15) is byte-identical for every OTHER route; the required echo applies to `/api/auth/refresh` only.

**Frontend.** `AuthRefreshService` — single-flight `POST /api/auth/refresh` (one shared in-flight promise; `x-csrf-token` read from the readable `ensemble_csrf` cookie at CALL time; `Accept: application/json`; any non-2xx rejects all sharers, slot cleared on settle). `SessionService` — arms a proactive refresh timer at `expires_at − 60s` skew after the `/me` probe (5 s floor; missing/unparseable `expires_at` ⇒ no timer), re-arms from each refresh response, clears on `document.hidden` via ONE `visibilitychange` listener, and refreshes immediately on a past-due visible resume. `authRedirectInterceptor` — a 401 on `/api/**` (non-auth-surface) triggers the single-flight refresh then replays the original request ONCE; a 401 on the replay or a refresh failure claims the existing one-shot redirect latch (`redirectToLogin` with return URL); non-401 shapes keep prior behavior (HTML-on-2xx trap still redirects); `/api/auth/**` stays loop-guarded (the refresh call cannot recurse).

**UNCHANGED by design (explicit):** `auth.session_ttl_seconds` (8h live) and `auth.sliding_renewal` (OFF) are NOT touched by this shape; `validate_session` behavior unchanged; no auth-default changes; no new npm deps (`package.json` untouched); no schema/migration; auth-OFF behavior unchanged (router unregistered → 404, like `/me`).

**Re-sync:** merge `9654edfd2` brought in v0.32.92 (`live_views` dedent fix, bump, HANDOFF/fixture) — no overlap with any module file; no conflicts.

## What is UNTESTED

- **FE↔daemon seam against a live endpoint.** Both modules were built in parallel against the fixed contract; the daemon route is tested via TestClient + fake OIDC stub; the FE specs mock `/api/auth/refresh`. No browser end-to-end smoke; no live daemon run.
- **Postgres lane** for the new repository method — module ran sqlite scratch only; full postgres lane not run here.
- **Merged-tree full suite** — integration re-ran only the 8-file auth/cage subset (daemon: 82 passed / 10 skipped) and the FE `src/app/services` dir (36 suites / 942 tests passed). The module-reported full FE suite was 179 suites, 5140 passed, 12 failed = the SAME 6 pre-existing failing suites as base (chart-panel canvas ×2, timezone picker, jobs-grouping, jobs-filter-state, timeline-tab) → net-new reds 0; the full daemon suite was not re-run post-merge.
- **Environment wrinkle (pre-existing, also at base):** the shared `node_modules` lacks `jest-canvas-mock` (declared in package.json but absent from the installed tree), so `npm test` fails to boot `setup-jest.ts` for every suite; the module (and this integration re-run) ran jest via a `/tmp` config mapping `jest-canvas-mock` to an installed copy in a stage worktree. package.json is untouched — a verifier needs the same mapping or a fresh `npm ci`.
- **Timer semantics in a real browser** — skew/floor/re-arm/hidden-tab are pinned with jest fake timers, not observed live.
- **Interception seam:** the interceptor-driven refresh does not update `SessionService.user` / re-arm the proactive timer (see Known risks) — no spec exercises that cross-path seam.
- **Machine-lane refresh** (no Origin/Referer) is pinned as 200 (the existing C1 predicate exemption) but not exercised from a real non-browser client.

## Known risks

- **INHERITED GATE — STAGE ONLY, no live promote.** The current release line carries `rollback_safe=false` (staged todo-store release + the v0.32.87 drop-release in the queue) ⇒ a promote HALTS FOR HUMAN. This feature INHERITS that gate; it is not its own. The ceremony is the Emperor's.
- **Fail-closed expiry:** refresh validates the session row BEFORE renewing; a cookie whose row has already expired → 401 → FE redirects to login. A tab hidden (or laptop asleep) past TTL lands on login rather than silently extending — deliberate fail-closed posture, not a grace window.
- **Machine-lane CSRF exemption:** per the existing C1 predicate, a request with no Origin/Referer is CSRF-exempt; a non-browser client holding a valid `ensemble_sid` can refresh without the `x-csrf-token` echo. Same exposure class as the session cookie itself (a stolen cookie is already full compromise). Browser lane is covered by the origin comparator + required echo + SameSite=Lax.
- **Stale proactive timer after an interceptor refresh:** an interceptor-driven refresh (401 on some API call) does not update `SessionService.user` or re-arm the proactive timer; the timer keeps the OLD `expires_at`, so it can fire EARLY relative to the new expiry (one redundant refresh; never late). Harmless but a real seam.
- **Duplicate-cookie parse parity:** the route reads `request.cookies` (Starlette) like `/me`'s fallback branch; the middleware uses `parse_cookies_from_scope` (first-wins). Pre-existing pattern mirrored from `/me`.
- **Test-name nit:** in `auth-redirect.interceptor.spec.ts`, the test named "redirects to login on a 401 AUTH_REQUIRED from /api/auth/** (loop-guard, no refresh)" asserts `authRedirectDispatched === false` (the assertion is correct; the name is misleading).
- **Contract drift risk:** the two modules share only the fixed contract text (header `x-csrf-token`, cookie `ensemble_csrf`, URL, body shape, 401/403 codes) — no joint test pins the pair.
- **Release line:** version slot is derived LIVE at merge (v0.32.90–.92 pushed; next free slot ≥ v0.32.93). A pushed tag is never re-cut.

## How to verify

- Daemon (repo root, scrubbed runner):
  `./scripts/run_tests_scrubbed.sh tests/integration/test_auth_refresh.py tests/integration/test_auth_routes.py tests/integration/test_auth_csrf.py tests/integration/test_auth_csrf_origin_policy.py tests/integration/test_auth_middleware_derivation.py tests/integration/test_router_class_manifest.py tests/unit/test_router_scope_manifest.py tests/test_reserved_seams.py --timeout=300`
  (NEVER `-p pytest_timeout`; never bare pytest with ambient env.)
- FE (frontend/): `./node_modules/.bin/jest --config <merged-jest-config> --maxWorkers=2 src/app/services` — see the jest-canvas-mock env wrinkle above; 36 suites / 942 tests expected green.
- Mutants the tester should hand-craft (no Stryker): daemon — skip cookie validation (401 cases red), skip CSRF echo check (CSRF_TOKEN_MISMATCH red), swap `extend_session` back to `renew_sessions` (DB-expiry-extension assertion red under the active-user path); FE — skip refresh, retry twice, disable single-flight, no re-arm, hidden-tab not clearing (each must go RED).

## Bash-raises used

none (all bash commands ≤600 s; test runs went via background `proc` under the same 600 s bound; fleet-RAM admission refusals were retried, not raised).

## Complexity self-assessment

MEDIUM — two disjoint modules (daemon: one new route + service method + unconditional repo extension + behavior-identical CSRF-policy-builder extraction + tests; FE: timer + single-flight interceptor + mutation-provable specs), no schema change, no auth-default change, no new deps. The CSRF-predicate reuse is bounded by the 26 existing behavioral tests, which stay green. No handover was raised.
