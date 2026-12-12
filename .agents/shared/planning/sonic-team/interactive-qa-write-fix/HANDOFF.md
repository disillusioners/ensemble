# HANDOFF — interactive-qa-write-fix (v0.32.69, STAGED, NOT PROMOTED)

HANDOFF_PATH (repo-relative): .agents/shared/planning/sonic-team/interactive-qa-write-fix/HANDOFF.md
HANDOFF_PATH_ABSOLUTE: /home/nea/ensemble-src-wt-interactive-qa-write-fix/.agents/shared/planning/sonic-team/interactive-qa-write-fix/HANDOFF.md

Commission: Ari -> sonic-leader -> sonic-developer (STANDARD path). Base: origin/latest 56de0a817 (re-fetched at plan-open; unchanged at landing). Integration branch: feature/interactive-qa-write-fix. MERGE TIP: 73c90a84e. RELEASE TAG: v0.32.69 (annotated 6737e7590a6b3502076ce6a185a6d9ab85ab4388, peeled 73c90a84e4fe211f009ab876b2c1ba1c47289c5e; both refs verified on origin). STAGE: /home/nea/agents-ensemble/releases/v0.32.69 (rollback_safe=true source=explicit; NO flip performed). NO PROMOTE (the ceremony is the Emperor's).

## Files touched across modules

Per module (merge slot, branch tip):
- slot 1 iqa-csp (96ca40467): daemon/routers/live_views.py (+201: the per-page CSP builder _interactive_csp_value, the hook in _serve_resolved_target, the reports-root guard), daemon/services/live_view_interactive_service.py (+43: find_view_by_path), tests/unit/routers/test_live_view_interactive_csp.py (new; 15 tests).
- slot 2 iqa-fence (bdc2ee24e): daemon/tools/view_write.py (+200: the step-5 fence), tests/unit/tools/test_view_write_interactive_fence.py (new; 9 tests).
- slot 3 iqa-template (2d0c64a0e + ead319c12): daemon/services/live_view_qa_render.py (rewritten), tests/unit/services/test_live_view_qa_render.py (SOLE editor; adds the per-page-CSP branch), tests/unit/services/_live_view_qa_page_harness.js.
- slot 4 iqa-guidance (445fdb334): daemon/tools/live_view_qa.py (description/docstring), agents/ari/skills-template/qa-live-view-publishing.md (NEW), agents/ari/skill-set.yaml, tests/unit/tools/test_live_view_qa_tool.py.
- slot 5 iqa-harness (ea413b49f + fcbccd9ca + 4075aa5fc): tests/browser/qa_write_path_harness.mjs (NEW), tests/browser/serve_qa_fixture.py (NEW), tests/browser/README.md (NEW).
- slot 6 iqa-bump (f43cc5314): pyproject.toml, daemon/__init__.py, uv.lock (one line), CHANGELOG.md, tests/test_api.py.

NOT TOUCHED: daemon/api.py, daemon/config.py, the app-wide middleware, the passcode lane, daemon/routers/live_view_interactive.py. NO migration, NO schema change (the four interactive migrations landed in v0.32.62; the v0.32.68 -> v0.32.69 migration delta is EMPTY, verified).

## What changed

THE MECHANISM, MEASURED (browser-real, live daemon v0.32.62): the Q&A page was served with CSP "sandbox allow-scripts" from _raw_lane_csp_headers("reports"). That directive has no allow-same-origin, so the document was OPAQUE-ORIGIN; every fetch from it was CROSS-ORIGIN with Origin: null; the custom X-View-Write-Token header made a preflight mandatory; the app-wide CORSMiddleware (auth ON, allow_origins https://www.ensem.dev) answered 400 "Disallowed CORS origin" with NO Access-Control-Allow-Origin; the browser blocked the response and the page showed "Failed to load state". The front door's original capture was the PASSCODE INTERSTITIAL (CSP default-src 'none'; script-src 'none'; style-src 'nonce-...'), not the Q&A page — corrected here.

THE HOUSE-READABLE FORM OF THE FIX, verbatim: "THE CHEAPEST FIX FOR A REFUSED CROSS-ORIGIN CALL IS TO MAKE THE CALL SAME-ORIGIN — NOT TO WIDEN THE GRANT."

THE ALTERNATIVE NOT TAKEN, and why it is worse: granting Access-Control-Allow-Origin: null would make the PUBLIC SURFACE ACCEPT A NULL-ORIGIN CALLER — a worse posture than a real origin, and permanent.

THE CORRECTED PREMISE, named: the brief's premise was WRONG as a design goal — an opaque origin and a working save are MUTUALLY EXCLUSIVE without a null-origin grant. The measurement is the correction.

THE BEFORE/AFTER CONTRAST (the record line): BEFORE — the document was OPAQUE (sandbox allow-scripts), every fetch cross-origin with Origin: null, the preflight refused (400, no ACAO) => the public surface's protection rested ENTIRELY on the bearer token. AFTER — the document has a REAL ORIGIN, the fetch is SAME-ORIGIN, and CORS IS NEVER CONSULTED.

1. Per-page CSP (slot 1): the interactive page is identified by its DB row (root_name + rel_path) via find_view_by_path, looked up ONLY for the reports root. A HIT gets: default-src 'none'; script-src 'nonce-<per-request>'; style-src 'nonce-<per-request>'; connect-src 'self' (plus declared API origins, deduped); form-action 'none'; base-uri 'none'; frame-ancestors 'none'. The nonce is substituted into the SERVED copy (the file on disk is never rewritten); Cache-Control: no-store. NO sandbox directive (that IS the fix). MISS / service missing / lookup raising => today's behaviour byte-for-byte (fail closed).
2. Template (slot 3): ONE static daemon-side template. Full-width responsive textarea (input-debounced ~400ms, flushed on blur), radio groups, checkbox groups, the recommended option visibly marked (NOT pre-selected), honest save states (Not saved / Saving... / Saved / Failed to save — reason), Commit enabled only when every required answer is answered AND saved AND the server's can_commit agrees, typed fields escaped, NO agent-supplied HTML, no form, relative fetch URLs, token in the X-View-Write-Token header, credentials omit.
3. Write fence (slot 2): view_write refuses to write or overwrite a path registered as an interactive Q&A page, naming the view id and pointing at view_qa_rotate_token. Service absent or lookup raising => the fence skips itself (documented); the serving gate is fail-closed for that case.
4. Guidance (slot 4): view_qa_publish's description carries "publish a Q&A view with view_qa_publish using typed questions; the template renders the page; do not write HTML for a Q&A view"; a new shipped ari skill qa-live-view-publishing 1.0.0 rides the payload (verified present: releases/v0.32.69/agents/ari/skills-template/qa-live-view-publishing.md, 2988 bytes).
5. Harness (slot 5): tests/browser/qa_write_path_harness.mjs + serve_qa_fixture.py + README; six controls; URL/passcode/expect are ALWAYS env, never hardcoded.

REAL-ORIGIN CONSEQUENCE, stated honestly (no overclaim): with a real origin the document CAN read its own origin's cookies and storage. What the retained directives buy is: no top-level navigation, no form posts, no framing, no base-URI escape, nonce-gated scripts (frame-ancestors 'none', form-action 'none', base-uri 'none', script nonce). What they do NOT buy is cookie/storage unreachability. Compensating facts, each demonstrated: (a) the grant cookie is PATH-SCOPED (Path=/views/public/reports/<rel>; HttpOnly; Secure; SameSite=Lax) so the page's own fetch does not carry it — control 6 shows NO Cookie header on the answer request; (b) the write path's ONLY credential is the bearer token (control 6: X-View-Write-Token present, Cookie absent, Authorization absent; 401 without it); (c) the page is daemon-rendered from typed question definitions with escaped fields and NO agent-supplied HTML. PRIOR RESIDUAL, named (F8 in the previous handoff): the write token is embedded in the page under the shared reports root; a real-origin document can read its own origin's storage; the mitigation is the path-scoped grant cookie + the token-gated endpoints + no agent HTML.

THE APP-WIDE POSTURE IS BYTE-FOR-BYTE UNCHANGED (for the split lane's sign-off): I inspected the app-wide CORSMiddleware construction in daemon/api.py (~7632-7648: allow_origins from auth_config.allowed_origins else the wildcard, allow_credentials=True, allow_methods and allow_headers wildcard) and every app-level middleware (CORS, gzip, selective access log, host capture, auth). NO app-wide CSP middleware exists, and none was added. daemon/api.py and daemon/config.py are ABSENT from the diff (git diff --name-only v0.32.68...v0.32.69). Nothing here narrows or widens the main app's perimeter.

THE STRAY access-control-allow-credentials STAMP — WHICH RELEASE REMOVES IT: it is removed PHYSICALLY by the SPLIT LANE's standalone public-surface app (its own middleware stack; no app-wide CORSMiddleware on the standalone public role, so the public surface emits NO CORS headers at all and the deny posture becomes structural). NOT by this lane. It cannot be removed route-scoped (Starlette's CORSMiddleware stamps it onto the response AFTER the route returns), and completing the pairing with an ACAO would grant cross-origin access the design does not need.

## What is UNTESTED

- The split lane's standalone listener (192.168.1.151:9850) was never driven end-to-end. FINDING FOR THAT LANE: the passcode interstitial cannot be satisfied over plain HTTP on a non-loopback host (the daemon's secure-context gate refuses and renders "Secure connection required", no grant cookie) — a plain-HTTP standalone listener will STALL AT THE PASSCODE GATE; it needs HTTPS or a loopback bind.
- No full-daemon boot from the staged binary and no live view_qa_publish call from the frozen payload. The browser proof ran a REAL uvicorn server hosting the REAL live-views + interactive routers and the REAL services on file-backed SQLite (the fixture prints its module paths to prove which tree it loaded).
- PostgreSQL parity of find_view_by_path: SQLite only.
- The operator DIRECT lane (/views/reports/<rel>) keeps the reports-root sandbox CSP; the per-page CSP is applied on the public lane only. No regression (that URL behaved identically before), but the page stays dead there. Deliberately scoped out.
- An OUT-OF-BAND filesystem write (bash, not view_write) to a registered interactive path is not covered by the fence: such bytes would be served under the interactive CSP. Named residual, not closed.
- The rate limiter was not exercised behind a real reverse proxy.
- No live promote (staged is the end state, by commission).

## Known risks

- THE FENCE IS LOAD-BEARING, not defence in depth: the serving gate is keyed by the DB row, so agent bytes AT a registered path would inherit the same-origin CSP and even receive the real nonce (a literal placeholder in agent HTML would be substituted). The serving gate is fail-closed only for a MISSING service or a RAISING lookup. The sanctioned write path refuses; the out-of-band filesystem path does not.
- The page is a real-origin document (see the honesty paragraph). Residual: the prior F8 (token embedded in the page under the shared reports root).
- The fence fails OPEN when the interactive service is absent or the lookup raises (documented in the tool); serving stays fail-closed in that case, so such a page gets the ordinary sandbox CSP.
- One DB SELECT per served HTML file, reports root only (guarded; non-reports roots do ZERO lookups, pinned by a counting fake).
- Pre-existing reds carried by the tree, measured identically at base: 2 x test_live_views_service.py TestPhase1SeedDefaults (the seed also registers video-artifact; the test asserts three roots); 11 x tests/test_api.py (asyncio event-loop "Future attached to a different loop" pollution plus a fixture TypeError); the metrics mutation-pack marker defect MT-VQ01 names a test that does not exist (anomaly filed by the guidance lane); the persona-neutrality red in CHANGELOG.md / the ari skill-set entry.
- The fixture's foreign-origin leg and csp-block leg are fixture-scoped proofs: they demonstrate the SHAPE of the mechanism, not the live infrastructure.

## How to verify

Suites (merged tip 73c90a84e; venv interpreter; env scrubbed):
  cd <tree> && env -u OPENAI_API_KEY -u SYSTEM_ENCRYPTION_KEY -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/routers/test_live_view_interactive_csp.py tests/unit/routers/test_live_view_interactive_router.py tests/unit/services/test_live_view_qa_render.py tests/unit/services/test_live_view_interactive_service.py tests/unit/repositories/test_live_view_interactive_models.py tests/unit/tools/test_view_write_interactive_fence.py tests/unit/tools/test_live_view_qa_tool.py tests/unit/tools/test_live_view_qa_registration.py tests/unit/tools/test_module_level_inputs_a.py tests/unit/tools/test_tool_full_doc_scheduling.py tests/unit/services/test_live_views_service.py -q -p no:cacheprovider
  MEASURED on 73c90a84e: 2 failed, 310 passed (the two pre-existing seed-root reds; both also fail at base 56de0a817).
  Also: tests/test_api.py 36 passed / 11 failed; base-comparison 35/12 — the delta is only the version pin (the bump is live); the 11 are pre-existing.

Browser proof (the harness IS the committed artifact):
  PATHS: tests/browser/qa_write_path_harness.mjs, tests/browser/serve_qa_fixture.py, tests/browser/README.md
  COMMIT: carried by the merged tip 73c90a84e; first landed ea413b49f; amended fcbccd9ca and 4075aa5fc.
  1) start the fixture (real routers + real services, file-backed SQLite, the live restrictive CORS mirrored):
     python tests/browser/serve_qa_fixture.py --port 9901
     prints QA_URL=..., QA_PASSCODE=..., QA_VIEW_ID=..., QA_ORDINARY_URL=...
  2) PASS leg: QA_URL=<QA_URL> QA_PASSCODE=<QA_PASSCODE> QA_EXPECT=pass QA_OUT_DIR=/tmp/iqa node tests/browser/qa_write_path_harness.mjs
     -> ONE JSON line + a PNG; exit 0; TWELVE pass conditions true; cspOverride false; connect-src 'self'; sameOrigin true; the six controls.
  3) csp-block leg: same command with QA_EXPECT=csp-block (the harness appends ?omit_connect_self=1)
     -> exit 0, shape csp-block, the console CSP violation naming connect-src 'none', answerLanded false.
  4) FAIL shape (pre-fix tree): QA_EXPECT=fail -> console CORS/preflight error, "Failed to load state", commitDisabled true, csp sandbox allow-scripts.
  RUNTIME: node >= 22 (global WebSocket/fetch; tested with /home/nea/.nvm/versions/node/v24.23.0/bin/node); Chromium at ~/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome (CHROME_BIN override); no npm dependencies.
  DAEMON CONFIG expected: the public lane on default ENSEMBLE_LIVE_VIEWS_* settings; the page at /views/public/reports/<rel>; the endpoints at /views/public/interactive/<view_id>/{state,answer,commit,notify}; a minted passcode; NO auth needed on the public lane. The fixture itself needs no config.
  NEGATIVE CONTROLS, measured on 73c90a84e: (1) 401 write_token_invalid and the answer unchanged; (2) connect-src 'none' => the browser BLOCKED the save (violation quoted), answer not landed; (3) the ordinary page keeps sandbox allow-scripts (byte-identical, no script-src/connect-src/nonce) and its inline script RUNS (measured truth: that directive PERMITS scripts; the script-src 'none' page is the passcode interstitial); (4) a foreign origin (:9902) is blocked with "No Access-Control-Allow-Origin header is present"; (5) the token is required; (6) the answer request carries X-View-Write-Token and NO Cookie and NO Authorization.

Stage provenance (read from the build tree and the release manifest):
  BE: git_head 73c90a84e4fe211f009ab876b2c1ba1c47289c5e, git_dirty false, build_at 2026-12-12T18:46:36Z, build_tool pyinstaller:ensemble.spec, artifact_sha256 1e823168babf78d243a07e310961fe8af049da2e625d212be5c20350b8eb12a4 == manifest binary_sha256.
  FE: git_head 73c90a84e4fe, git_dirty false, build_at 2026-12-12T18:55:09Z, build_tool npm run build:frontend, artifact_sha256 77586ecd498a22cad57a9f824602e4856fe0fc2ffddfec80595913461a845fa7.
  manifest: version v0.32.69, rollback_safe true (source explicit), known_schema_gen 20261212_000004_create_live_view_interactive_commits.sql, contains_contract_phase true, launcher_sha256 caee887f81d191942ea99c996a06c9f527ab24fa0fd9a8937d5ed03b78b9d496, frontend_tree_sha256 f991ce6ec940153403f5e08b799808765fab30f570a1f043848c3d0c430a4f60, agents_tree_sha256 a51efe9584a75ea1026149c23aeb2148cb7d3389756ec02a2f34e3b7416e4576.
  PAYLOAD: the frozen binary carries daemon.tools.live_view_qa, daemon.services.live_view_qa_render, daemon.services.live_view_interactive_service, daemon.routers.live_view_interactive, daemon.routers.live_views and the four interactive migrations; the payload's agents/ari/skills-template/qa-live-view-publishing.md is present and agents/ari/meta.json carries view-qa.

## Bash-raises used

- The stage: ENSEMBLE_UPGRADE_LIVE=1 (the documented unlock for the live target; the stage performs NO flip) and ENSEMBLE_ROLLBACK_SAFE=1 with the precondition VERIFIED (git diff --stat v0.32.68...v0.32.69 -- daemon/migrations/ is EMPTY; zero migration files in the diff).
- The PyInstaller build: ~2.5 min inside a 2400 s proc budget (the stage leg), far under the 600 s per-command default.
- npm ci in the stage tree: 898 packages in 25 s (the registry probe returned HTTP 200, so the network was available).
- The FE build (scripts/upgrade/_build_frontend.sh): ~5 min, inside the 600 s default.
- stage.sh assembly + checksum walks: ~2 min.
- No bash command exceeded 600 s without proc_run; no raise above the default was needed in the end.

## Complexity self-assessment

medium. Six single-turn modules on disjoint file sets; the heavy parts were the mechanism measurement, the template rewrite and the real-browser harness. No handover was raised. The security-critical seam for the next lane: the fence + serving-gate composition, and the out-of-band filesystem residual, which is real.
