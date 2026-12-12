# public-path-scope.README.md

Context companion to `public-path-scope.txt` in the same directory.
This file is CONTEXT ONLY. It is NOT copied into any route scope.

## Copy rule
`public-path-scope.txt` is the ONLY thing to copy into the edge route's path scope.
Copy only its non-comment, non-empty lines (currently exactly one line: `/views/public`).
Do not copy anything from this README into the route.

## Intended backend
The public hostname must be pointed at the standalone public-surface listener:
192.168.1.151:9850

The public hostname must NOT be pointed at the main daemon port. The main daemon
port serves the entire admin, instance, and job API; safety would then depend
entirely on this path list being perfect and maintained. The standalone
listener is the only construction that is safe by default (see census section 14).

## Interactive router (fact for the edge lane - do not re-derive)
- MOUNT PREFIX : /views/public/interactive
- ROUTER FILE  : daemon/routers/live_view_interactive.py (build_router)
- MOUNT POINT  : daemon/api.py:8194  (app.include_router(_build_live_view_interactive_router()))
- Include order is LOAD-BEARING (Starlette first-match-wins): daemon/api.py:8171-8184
- Interactive route indices in app.routes: 259 (state), 260 (answer), 261 (commit), 262 (notify)
- These precede the public catch-all indices 269-271, which is what prevents shadowing.

## Token rotation
Token rotation is an AGENT-SIDE TOOL ONLY, not an HTTP endpoint:
- Tool: view_qa_rotate_token (daemon/tools/live_view_qa.py:594, category "view-qa")
- It is NOT registered on the interactive router (no "rotate" match in daemon/routers/live_view_interactive.py).
- Deliberately OUT of scope. It runs in the MAIN daemon only.

## Excluded public-marked probes (design decision, not in scope)
The following carry the public marker (auth_public_probe) but are NOT customer-facing
content and are deliberately excluded from public-path-scope.txt:
/, /livez, /readyz, /api/health, /api/info,
/api/maintenance/checkpoint-cleanup/availability, /docs, /redoc, /openapi.json,
/views/livez

## Point-of-use flags (keyed to the single scope line /views/public)
(a) UNVERIFIED: live process CWD / ENSEMBLE_CONFIG. This affects config precedence
    (external_base_url resolution), not the path scope itself. Owned by the parallel act.
(b) DECISION-NEEDED: /views/livez is public-marked but deliberately NOT in scope.
    Including it requires adding a line to public-path-scope.txt. Do not infer it.
(c) The scope is correct for the construction-time table at HEAD 56de0a81 under the
    worktree config (auth.enabled=false; live_views enabled by default).

## Edge-lane auth posture (one line)
Board and page lane answer **200 with a passcode-entry interstitial** when anonymous — HTTP 200 must NOT be read as "content served". The interactive lane answers **401 `write_token_invalid`** without the per-view token (reads included). The mermaid alias is the ONLY gate-free, 200-on-content path.
