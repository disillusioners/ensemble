# HANDOFF — interactive-qa-write-fix (v0.32.70, STAGED, NOT PROMOTED)

**v0.32.69 IS SUPERSEDED — DO NOT PROMOTE v0.32.69.** It was staged before the review fix; its
fence is bypassable through path aliases. **v0.32.70 is NOT promote-safe on its own** (see the
promote verdict below): it carries the canonical-path / alias refusal AND the absent-service
refusal, but its raising-lookup arm was dead code; the fail-closed authority lands after it.
Both staged trees exist in the install dir (v0.32.69 and v0.32.70); v0.32.70 is the closer of
the two, not a releasable fence.

HANDOFF_PATH (repo-relative): .agents/shared/planning/sonic-team/interactive-qa-write-fix/HANDOFF.md
HANDOFF_PATH_ABSOLUTE: (worktree-local; resolve via HANDOFF_PATH above)

Commission: Ari -> sonic-leader -> sonic-developer (STANDARD path). Lane base: 8990fffde (origin/latest at lane start). 56de0a817 = the pre-fix tree (the harness RED gate). First landing: 73c90a84e (tag v0.32.69) + docs commit 0931dc2f2. RE-DISPATCH (one fix attempt, spent): review defect fixed, re-merged on the moved origin/latest 667c72cb7. 86edafb17 = the merge commit / v0.32.70 tree.
RELEASE TAG: v0.32.70 (annotated d63e14037db032705d99dc34abd1d43bdeff3c1e, peeled
86edafb17c4f453d7636ff37e3d4c634c52658a3 — both refs verified on origin). STAGE:
/home/nea/agents-ensemble/releases/v0.32.70 (rollback_safe=true source=explicit; NO flip performed).
NO PROMOTE (the ceremony is the Emperor's).

## Files touched across modules

FIRST LANDING (v0.32.69, all of it still present in v0.32.70):
- slot 1 iqa-csp (96ca40467): daemon/routers/live_views.py (+201: the per-page CSP builder _interactive_csp_value, the hook in _serve_resolved_target, the reports-root guard), daemon/services/live_view_interactive_service.py (+43: find_view_by_path), tests/unit/routers/test_live_view_interactive_csp.py (new).
- slot 2 iqa-fence (bdc2ee24e): daemon/tools/view_write.py (the fence step), tests/unit/tools/test_view_write_interactive_fence.py (new).
- slot 3 iqa-template (2d0c64a0e + ead319c12): daemon/services/live_view_qa_render.py, tests/unit/services/test_live_view_qa_render.py (SOLE editor), tests/unit/services/_live_view_qa_page_harness.js.
- slot 4 iqa-guidance (445fdb334): daemon/tools/live_view_qa.py, agents/ari/skills-template/qa-live-view-publishing.md (NEW), agents/ari/skill-set.yaml, tests/unit/tools/test_live_view_qa_tool.py.
- slot 5 iqa-harness (ea413b49f + fcbccd9ca + 4075aa5fc): tests/browser/qa_write_path_harness.mjs (NEW), tests/browser/serve_qa_fixture.py (NEW), tests/browser/README.md (NEW).
- slot 6 iqa-bump (f43cc5314): pyproject.toml, daemon/__init__.py, uv.lock (one line), CHANGELOG.md, tests/test_api.py.

RE-DISPATCH (v0.32.70; three modules, disjoint):
- r1 iqa2-write (15ee559d8 + ad048f1bd): daemon/tools/view_write.py (canonical-rel refusal at step 3b; BOTH degraded fence arms now REFUSE), tests/unit/tools/test_view_write_interactive_fence.py (5 new cases; 14 total), tests/unit/tools/test_view_write_tool.py (fixture wired under the fail-closed contract + one tool-surface refusal test; 54 tests).
- r2 iqa2-publish (76c0870aa): daemon/tools/live_view_qa.py (the same canonical refusal before any row/file/mint), tests/unit/tools/test_live_view_qa_tool.py (4 parametrized alias cases + rows/files absent + canonical still publishes).
- r3 iqa2-bump (e2123bfe5): pyproject.toml, daemon/__init__.py, uv.lock, CHANGELOG.md, tests/test_api.py -> 0.32.70.

NOT TOUCHED across the whole lane: daemon/api.py, daemon/config.py, the app-wide middleware, the
passcode lane, daemon/routers/live_view_interactive.py. NO migration (the v0.32.69 -> v0.32.70
migration delta is EMPTY; the four interactive migrations landed in v0.32.62).

## What changed

THE MECHANISM, MEASURED (browser-real, live daemon v0.32.62): the Q&A page was served with CSP
"sandbox allow-scripts" from _raw_lane_csp_headers("reports"). That directive has no
allow-same-origin, so the document was OPAQUE-ORIGIN; every fetch from it was CROSS-ORIGIN with
Origin: null; the custom X-View-Write-Token header made a preflight mandatory; the app-wide
CORSMiddleware (auth ON, allow_origins https://www.ensem.dev) answered 400 "Disallowed CORS origin"
with NO Access-Control-Allow-Origin; the browser blocked the response and the page showed "Failed to
load state". The front door's original capture was the PASSCODE INTERSTITIAL (CSP default-src 'none';
script-src 'none'; style-src 'nonce-...'), not the Q&A page — corrected here.

THE HOUSE-READABLE FORM OF THE FIX, verbatim: "THE CHEAPEST FIX FOR A REFUSED CROSS-ORIGIN CALL IS
TO MAKE THE CALL SAME-ORIGIN — NOT TO WIDEN THE GRANT."

THE ALTERNATIVE NOT TAKEN, and why it is worse: granting Access-Control-Allow-Origin: null would make
the PUBLIC SURFACE ACCEPT A NULL-ORIGIN CALLER — a worse posture than a real origin, and permanent.

THE CORRECTED PREMISE, named: the brief's premise was WRONG as a design goal — an opaque origin and a
working save are MUTUALLY EXCLUSIVE without a null-origin grant. The measurement is the correction.

THE BEFORE/AFTER CONTRAST (the record line): BEFORE — the document was OPAQUE (sandbox allow-scripts),
every fetch cross-origin with Origin: null, the preflight refused (400, no ACAO) => the public
surface's protection rested ENTIRELY on the bearer token. AFTER — the document has a REAL ORIGIN, the
fetch is SAME-ORIGIN, and CORS IS NEVER CONSULTED.

1. Per-page CSP (slot 1): the interactive page is identified by its DB row (root_name + rel_path) via
find_view_by_path, looked up ONLY for the reports root. A HIT gets: default-src 'none';
script-src 'nonce-<per-request>'; style-src 'nonce-<per-request>'; connect-src 'self' (plus declared
API origins, deduped); form-action 'none'; base-uri 'none'; frame-ancestors 'none'. The nonce is
substituted into the SERVED copy (the file on disk is never rewritten); Cache-Control: no-store.
NO sandbox directive (that IS the fix). MISS / service missing / lookup raising => today's behaviour
byte-for-byte (fail closed).
2. Template (slot 3): ONE static daemon-side template. Full-width responsive textarea (input-debounced
~400ms, flushed on blur), radio groups, checkbox groups, the recommended option visibly marked (NOT
pre-selected), honest save states (Not saved / Saving... / Saved / Failed to save — reason), Commit
enabled only when every required answer is answered AND saved AND the server's can_commit agrees,
typed fields escaped, NO agent-supplied HTML, no form, relative fetch URLs, token in the
X-View-Write-Token header, credentials omit.
3. Write fence + canonical invariant (slots 2 and r1/r2): view_write refuses a path registered as an
interactive Q&A page; AND, under the fence's STRICT authority, EVERY degraded arm REFUSES — the
lenient lookup is never consulted;
AND a non-canonical rel (any '//' , '.' segment or trailing slash; '..' was already refused
upstream) is REFUSED in BOTH writers (view_write and view_qa_publish) before the fence lookup and
before the target computation — so a write can only ever target the exact canonical string it
tested, and a registered row can only ever carry a canonical rel. (The five-arm enumeration lives
in Known risks below; it is stated once there.)
4. Guidance (slot 4): view_qa_publish's description carries "publish a Q&A view with view_qa_publish
using typed questions; the template renders the page; do not write HTML for a Q&A view"; a new shipped
ari skill qa-live-view-publishing 1.0.0 rides the payload (verified present in both staged trees).
5. Harness (slot 5): tests/browser/qa_write_path_harness.mjs + serve_qa_fixture.py + README; six
controls; URL/passcode/expect are ALWAYS env, never hardcoded.

REAL-ORIGIN CONSEQUENCE, stated honestly (no overclaim): with a real origin the document CAN read its
own origin's cookies and storage. What the retained directives buy is: no top-level navigation, no
form posts, no framing, no base-URI escape, nonce-gated scripts (frame-ancestors 'none',
form-action 'none', base-uri 'none', script nonce). What they do NOT buy is cookie/storage
unreachability. Compensating facts, each demonstrated: (a) the grant cookie is PATH-SCOPED
(Path=/views/public/reports/<rel>; HttpOnly; Secure; SameSite=Lax) so the page's own fetch does not
carry it — control 6 shows NO Cookie header on the answer request; (b) the write path's ONLY
credential is the bearer token (control 6: X-View-Write-Token present, Cookie absent, Authorization
absent; 401 without it); (c) the page is daemon-rendered from typed question definitions with escaped
fields and NO agent-supplied HTML. PRIOR RESIDUAL (named in the previous handoff): the write token
is embedded in the page under the shared reports root; a real-origin document can read its own
origin's storage; the mitigation is the path-scoped grant cookie + the token-gated endpoints + no
agent HTML.

THE APP-WIDE POSTURE IS BYTE-FOR-BYTE UNCHANGED (for the split lane's sign-off): I inspected the
app-wide CORSMiddleware construction in daemon/api.py (~7632-7648) and every app-level middleware
(CORS, gzip, selective access log, host capture, auth). NO app-wide CSP middleware exists, and none
was added. daemon/api.py and daemon/config.py are ABSENT from the diff
(git diff --name-only 56de0a817..86edafb17). Nothing here narrows or widens the main app's perimeter.

THE STRAY access-control-allow-credentials STAMP — WHICH RELEASE REMOVES IT: it is removed PHYSICALLY
by the SPLIT LANE's standalone public-surface app (its own middleware stack; no app-wide
CORSMiddleware on the standalone public role, so the public surface emits NO CORS headers at all and
the deny posture becomes structural). NOT by this lane.

## What is UNTESTED

- The split lane's standalone listener (192.168.1.151:9850) was never driven end-to-end. FINDING FOR
  THAT LANE: the passcode interstitial cannot be satisfied over plain HTTP on a non-loopback host (the
  daemon's secure-context gate refuses and renders "Secure connection required", no grant cookie) — a
  plain-HTTP standalone listener will STALL AT THE PASSCODE GATE; it needs HTTPS or a loopback bind.
- No full-daemon boot from the staged binary and no live view_qa_publish call from the frozen payload.
  The browser proof ran a REAL uvicorn server hosting the REAL live-views + interactive routers and the
  REAL services on file-backed SQLite (the fixture prints its module paths to prove which tree it
  loaded).
- PostgreSQL parity of find_view_by_path (and of its strict twin find_view_by_path_strict, which
  is the fence's authority): SQLite only.
- The operator DIRECT lane (/views/reports/<rel>) keeps the reports-root sandbox CSP; the per-page CSP
  is applied on the public lane only. No regression (that URL behaved identically before), but the
  page stays dead there. Deliberately scoped out.
- An OUT-OF-BAND filesystem write (bash / write_file, not view_write) to a registered interactive path
  is not covered by the fence: such bytes would be served under the interactive CSP. Named residual,
  not closed (ari holds bash and filesystem; write_file takes absolute paths; the root is
  <data_dir>/reports).
- LEGACY ALIAS ROWS: rows created BEFORE this release with a non-canonical rel are not repaired (no
  backfill in scope); such a row would still be a fence blind spot for a canonical write. Exposure
  judged small (the feature shipped 2026-12-12 and the live daemon is v0.32.62; agents normally pass
  canonical paths) but it is NOT closed.
- The rate limiter was not exercised behind a real reverse proxy.
- No live promote (staged is the end state, by commission).

## Known risks

- THE FENCE IS LOAD-BEARING, not defence in depth. AS MEASURED NOW: a registered path is refused
  (the fence module is green with 46 tests, measured on 7c27f8987), non-canonical rels are refused in BOTH writers before
  the lookup and the target (so an alias cannot address a registered page), and EVERY degraded arm
  refuses — absent service, a raising authority, a raising resolver, an unavailable authority, an ambiguous answer.
  THE MEASURED CORRECTION (this line overstated closure in its previous revision): the v0.32.70
  fence consulted the LENIENT lookup FIRST — the serve path's `find_view_by_path`, which swallows a
  database failure and reports a clean miss — so its strict table-read leg sat BEHIND a lookup that
  could never raise and was UNREACHABLE in production; the "raising lookup refuses" arm was DEAD
  CODE as shipped, and a database failure at fence time became a clean miss and the write proceeded.
  The fence's AUTHORITY is now the STRICT leg (the service's `find_view_by_path_strict`, else the
  fence's own table read through the same engine), the invariant is "the write PROCEEDS iff the
  authority SUCCESSFULLY and AFFIRMATIVELY reports that no interactive view is registered at this
  path", and the lenient lookup is never consulted (the serve path's `find_view_by_path` is
  byte-intact for its callers). RESIDUALS THAT REMAIN, AS MEASURED: the LOOKUP-FAILURE PATH is
  fail-CLOSED but not free — a degraded interactive-view database at fence time REFUSES every
  view_write publish (an availability cost, not a bypass); the out-of-band filesystem write
  (bash / write_file) still bypasses the fence; LEGACY alias rows (created before the canonical
  invariant) are still a blind spot; and the read-then-write window between the fence's read and the
  atomic write is NOT closed by this lane (a row registered inside that window is not seen — a
  structural residual, not a measured one).
- The page is a real-origin document (see the honesty paragraph). Residual: the prior residual (token
  embedded in the page under the shared reports root).
- Deployment availability (fail closed): a deployment whose interactive subsystem failed to
  wire can no longer publish pages through view_write. The five degraded arms this fence refuses
  are enumerated once above, in the "THE FENCE IS LOAD-BEARING" bullet; this bullet keeps only the availability fact.
- One DB SELECT per served HTML file, reports root only (guarded; non-reports roots do ZERO lookups,
  pinned by a counting fake).
- v0.32.69 MUST NOT be promoted: its fence is bypassable. v0.32.70 carries the
  canonical-path / alias refusal AND the absent-service refusal, but its raising-lookup arm
  was dead code; the fail-closed authority (this lane, unmerged at time of writing) lands
  AFTER v0.32.70. v0.32.70 is therefore NOT promote-safe on its own.
- Pre-existing reds carried by the tree, measured identically at base: 2 x test_live_views_service.py
  TestPhase1SeedDefaults (the seed also registers video-artifact; the test asserts three roots); 11 x
  tests/test_api.py (asyncio event-loop pollution plus a fixture TypeError); the metrics mutation-pack
  marker defect MT-VQ01 names a test that does not exist (anomaly filed by the guidance lane); the
  persona-neutrality red in CHANGELOG.md / the ari skill-set entry; and the warm-payload red
  `tests/unit/tools/test_module_level_inputs_a.py::test_warm_payloads_are_byte_identical_to_the_base_fixture[create_view_write_tools]`
  (base-proven: identical failure on 8990fffde and on b54e7dbcb; the moved leaf is `path.description`,
  which exists at base). The fixture's owner is not identified in this lane — no owner named; do not
  re-baseline it here.
- The fixture's foreign-origin leg and csp-block leg are fixture-scoped proofs: they demonstrate the
  SHAPE of the mechanism, not the live infrastructure.
- The AST meta-test (every `raise _FenceAuthorityError(...)` message must be an `ast.Constant` str) is a NEXT-EDIT
  REQUIREMENT: enforcement is per raise site, so a 5th interpolated raise site that KEEPS the pinned phrase stayed GREEN.

## How to verify

Suites measured on 7c27f8987 (venv interpreter; env scrubbed):
  tests/unit/tools/test_view_write_interactive_fence.py, tests/unit/tools/test_view_write_tool.py,
  tests/unit/tools/test_live_view_qa_tool.py, tests/unit/tools/test_live_view_qa_registration.py,
  tests/unit/routers/test_live_view_interactive_csp.py, tests/unit/routers/test_live_view_interactive_router.py,
  tests/unit/services/test_live_view_qa_render.py, tests/unit/services/test_live_view_interactive_service.py
  MEASURED on 7c27f8987: 225 passed, 0 failed. The five tester-target suites are a subset
  and are green. Also: tests/test_api.py 36 passed / 11 failed (the 11 pre-existing; base-comparison
  established). The fence-module test count for THIS cycle is 46 (46 collected, 46 passed) — 43 pre-existing ids plus 3 new pins, measured on 7c27f8987. It was 43 on f7cc9b4a1 (the pre-fold tip); the fence TEST module changed in this cycle.
  Note: commit 9d87c3616 carries the typed-arm log fix (daemon/tools/view_write.py) and the import reorder (tests/unit/tools/test_live_view_qa_tool.py) despite its docs(handoff): subject, so it is NOT doc-only; classify lane commits by git diff --stat, never by subject, and do not silently drop it. Its content is correct and verified.

Browser proof (the harness IS the committed artifact, unchanged by the fix):
  PATHS: tests/browser/qa_write_path_harness.mjs, tests/browser/serve_qa_fixture.py,
  tests/browser/README.md. COMMIT: carried by 73c90a84e (first landed ea413b49f; amended fcbccd9ca,
  4075aa5fc) and present unchanged in 86edafb17.
  1) python tests/browser/serve_qa_fixture.py --port 9911   -> prints QA_URL=..., QA_PASSCODE=...
  2) QA_URL=<QA_URL> QA_PASSCODE=<QA_PASSCODE> QA_EXPECT=pass QA_OUT_DIR=<dir> node tests/browser/qa_write_path_harness.mjs
     -> MEASURED on 86edafb17: exit 0, shape pass, ALL TWELVE pass conditions true (including
     cspBlockLegPassed), cspOverride false, sameOrigin true, connect-src 'self', answer Saved, commit
     enabled, the six controls, a PNG written.
  3) same with QA_EXPECT=csp-block -> MEASURED: exit 0, shape csp-block, CSP violation naming
     connect-src for the /state URL, answerLanded false, saveState error.
  4) QA_EXPECT=fail against a pre-fix tree (56de0a817) -> console CORS/preflight error, "Failed to load
     state", commitDisabled true, csp sandbox allow-scripts (the tester reproduced this on the base).
  RUNTIME: node >= 22 (global WebSocket/fetch); Chromium at
  ~/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome (CHROME_BIN override); no npm deps.
  CONFIG expected: default ENSEMBLE_LIVE_VIEWS_*; page /views/public/reports/<rel>; endpoints
  /views/public/interactive/<id>/{state,answer,commit,notify}; a minted passcode; no auth on the public
  lane. The fixture needs no config.

Stage provenance (v0.32.70): the release dir /home/nea/agents-ensemble/releases/v0.32.70; BE
git_head 86edafb17c4f453d7636ff37e3d4c634c52658a3, git_dirty false, build_at 2026-12-12T20:09:15Z,
build_tool pyinstaller:ensemble.spec, artifact_sha256
5b2ff600319b9ea8169422b4822a327f8b7e4047d5239da75ec6147e5baf052f == manifest binary_sha256; FE
git_head 86edafb17c4f, git_dirty false, build_at 2026-12-12T20:06:28Z, build_tool
npm run build:frontend, artifact_sha256
77586ecd498a22cad57a9f824602e4856fe0fc2ffddfec80595913461a845fa7; manifest version v0.32.70,
rollback_safe true (source explicit), known_schema_gen
20261212_000004_create_live_view_interactive_commits.sql, contains_contract_phase true,
launcher_sha256 caee887f81d191942ea99c996a06c9f527ab24fa0fd9a8937d5ed03b78b9d496,
frontend_tree_sha256 f991ce6ec940153403f5e08b799808765fab30f570a1f043848c3d0c430a4f60,
agents_tree_sha256 a51efe9584a75ea1026149c23aeb2148cb7d3389756ec02a2f34e3b7416e4576,
pipeline_scripts_rev f84502d3da24be7debe382a05ca3368888c02996. The frozen binary carries
daemon.tools.view_write, daemon.tools.live_view_qa, daemon.routers.live_views,
daemon.routers.live_view_interactive, daemon.services.live_view_interactive_service,
daemon.services.live_view_qa_render and the four interactive migrations; the payload's
agents/ari/skills-template/qa-live-view-publishing.md is present (2988 bytes). current still points at
releases/v0.32.62 (NO promote).

## Bash-raises used

- The stage (both slots): ENSEMBLE_UPGRADE_LIVE=1 (the documented unlock for the live target; the stage
  performs NO flip) and ENSEMBLE_ROLLBACK_SAFE=1 with the precondition VERIFIED (git diff --stat
  v0.32.68...v0.32.69 and v0.32.69...v0.32.70 over daemon/migrations/ are both EMPTY).
- PyInstaller builds: ~2.5 min each, inside a proc budget (2400 s) far above the 600 s default.
- npm ci in the stage trees: ~25 s each (the registry probe returned HTTP 200).
- FE builds (scripts/upgrade/_build_frontend.sh): ~5 min each, inside the 600 s default.
- stage.sh assembly + checksum walks: ~2 min each.
- No bash command exceeded 600 s; no raise above the default was needed in the end.

## Complexity self-assessment

medium. Nine single-turn modules across two waves (six first-landing, three re-dispatch), all on
disjoint file sets; the heavy parts were the mechanism measurement, the template rewrite, the
real-browser harness, and the release ceremony twice. No handover was raised. The security-critical
seam for the next lane: the fence + serving-gate composition (now closed on the sanctioned path) and
the two named residuals (out-of-band filesystem writes; legacy alias rows).
