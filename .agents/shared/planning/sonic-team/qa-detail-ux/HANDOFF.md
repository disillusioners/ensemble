# HANDOFF — qa-detail-ux (sonic STANDARD path)

Commission: Q&A Angular SPA — question-detail UX rework (the Emperor's improvement request), the new
optional publisher field `detail_short`, additive `/state` detail keys, a browser-harness proof, and
three screenshots + the template PNG. **Stage-only, NO promote.**

**Integration state (refreshed 2026-12-19 for T1 — re-synced BEFORE the gate):**
- Branch `sonic/qa-detail-ux-integration`, worktree `/home/nea/ensemble-src-wt-qa-detail-ux`,
  **T1 = this branch's tip after this HANDOFF refresh** (the merged code tip before the refresh
  commit is `3648bd6932e10ed735c6c9c8f11a23e0efd5816a`), working tree clean.
- Base at plan-open: `e8ad743af` (origin/latest = v0.32.90). `origin/latest` moved **four times**
  while the lane ran; each time the lane re-synced (`merge --no-ff`, never force) and re-cut the
  release slot: `f77f3bec8` (v0.32.91) -> `e5e17714c` (v0.32.92) -> `1ffdb75c2` (v0.32.93) ->
  `15666aa71` (v0.32.97) -> `a52485e5b` (v0.32.98, current `origin/latest`, confirmed an ancestor
  of the tip).
- **Re-sync merge sha:** `3648bd693` (integration) = merge of `sonic/qa-detail-ux-bump @ 893c0d8fe`
  (re-cut #4: that branch merged `--no-ff origin/latest a52485e5b`; CHANGELOG.md was the ONLY
  conflicting file — origin's `## [v0.32.98]` section kept verbatim, ours retitled to
  `## [v0.32.99] — 2026-12-19` above it; four pins 0.32.98 -> 0.32.99). No non-bump file conflicted.
- **Release slot pinned: `v0.32.99`** (pyproject.toml, daemon/__init__.py, tests/test_api.py,
  uv.lock; CHANGELOG top entry `## [v0.32.99] — 2026-12-19`). Verified free at re-cut time: newest
  pushed tag = `v0.32.98` (`7950b5a04`); live = `v0.32.93`. Re-verify at push time — if the race is
  lost, re-cut the bump only (5 files) and disclose T1..T2.
- **NOT pushed, NOT tagged, NOT staged.** When the gate passes: push
  `origin sonic/qa-detail-ux-integration:latest` FIRST, then the annotated tag `v0.32.99` at the
  integration tip (explicit refspecs — never `--tags`), then the house stage (no promote), then the
  Close Gate. Never reuse a pushed tag.

## Files touched across modules

26 commission files, +2714 / -130 vs `e8ad743af` (commission files only; the origin/latest re-syncs
brought other lanes' files verbatim and are not listed).

**qa-daemon** (slot 1, `70d886adb` -> merge `f3623b962`) — 6 files, +138/-2:
- `daemon/repositories/live_view_interactive/models.py` (`detail_short` column on the detail sidecar)
- `daemon/migrations/versions/20261219_000001_add_live_view_interactive_question_detail_short.sql` (NEW, additive)
- `daemon/services/live_view_interactive_service.py` (`QA_DETAIL_SHORT_MAX_CHARS = 280`, validation, persistence, `/state` keys)
- `daemon/routers/live_view_interactive.py` (additive `setdefault` of the three keys in `_normalize_state`)
- `daemon/tools/live_view_qa.py` (tool validation + `view_qa_publish` schema/docstring description)
- `agents/ari/skills-template/qa-live-view-publishing.md` (publishing-LLM doc for `detail_short`)

**qa-spa** (slot 2, `87b01e08a` -> merge `35dc752f1`) — 7 files, +722/-14:
- `frontend/projects/qa-app/src/app/models/qa.models.ts` (`has_detail`, `detail_short`, `detail_visibility`)
- `frontend/projects/qa-app/src/app/services/qa-api.service.ts` (`inlineDetailUrl(ordinal)` -> `?embed=inline`)
- `frontend/projects/qa-app/src/app/components/question-card/question-card.component.ts`
- `frontend/projects/qa-app/src/app/components/question-card/question-card.component.html`
- `frontend/projects/qa-app/src/app/components/question-card/question-card.component.scss`
- `frontend/projects/qa-app/src/app/components/question-card/question-card.component.spec.ts` (NEW)
- `frontend/projects/qa-app/src/app/models/qa.models.spec.ts` (NEW)

**qa-daemon-tests** (slot 3, `1c2ad9eb4` -> merge `b3ed91ca0`) — 4 test files, +538:
- `tests/unit/tools/test_live_view_qa_tool.py`
- `tests/unit/services/test_live_view_interactive_service.py`
- `tests/unit/routers/test_live_view_interactive_router.py`
- `tests/unit/services/test_live_view_interactive_detail_short.py` (NEW)

**qa-browser** (slot 4; `debcb7ae2` -> `f58df9cef`, `bc34a069f` -> `430ba80b6`, `3efdc8032` -> `fc165be0f`) — 3 files:
- `tests/browser/serve_qa_fixture.py` (SPA shell page + qa-app asset root + `public_surface_role` + 5 seeded SPA questions)
- `tests/browser/qa_write_path_harness.mjs` (SPA detail-UX legs + named screenshot capture + SPA-gatable verdict)
- `tests/browser/README.md`

**qa-bump** (slot 5, re-cut 3x: `fc5284b40`, `51562b98d`, `91a2a2470`, `d3e25cf36` -> merges `8f70943ad`, `56a636ab3`, `0726b0e27`, `02f8ba07d`) — 5 files:
- `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock`, `CHANGELOG.md`

**Untouched by design:** `daemon/api.py`; `daemon/services/live_view_qa_render.py` (frozen renderer,
only imported lazily); the legacy interactive TEMPLATE page renderer.

## What changed

1. **SPA card — detail row placement.** The rectangle-with-'i' button at the right of the question
   (`data-testid="detail-btn"`) is gone. A detail row now sits UNDER the question text and ABOVE the
   options (`card-head` < `detail-row` < `card-body`): an expandable text link
   (`data-testid="detail-toggle"`, reads "Show detail"/"Hide detail", `aria-expanded`) plus a small
   always-visible icon button (`data-testid="detail-popup-btn"`) that opens the existing in-page
   popup (MatDialog + `?embed=overlay` detail document, unchanged path). Questions with NO detail
   render no row at all.
2. **Collapsed (default).** Under the row, the short detail as PLAIN TEXT (`data-testid="detail-short"`),
   clamped to 3 lines with ellipsis (CSS line clamp — measured `-webkit-line-clamp: 3`,
   clientHeight 39 in the browser). Source: `/state` `detail_short` (publisher's value when present,
   else the server-derived excerpt); null while `has_detail` is true simply renders no short text.
3. **Expanded.** The FULL detail renders INLINE via the existing sanitized detail document
   (`?embed=inline`, design D2=K — never in-app markdown) inside a bounded block
   (`data-testid="detail-inline"`, `max-height: 360px`, `overflow-y: auto`) that scrolls internally
   when the content exceeds it. The card installs NO `qa-detail-height`/`qa-detail-close` listener
   (no auto-size; bounded height + internal scroll is the ruling).
4. **Publisher `detail_visibility: "expanded"`** starts the card ALREADY expanded (inline block
   open, `aria-expanded="true"`, no short text) — fixes the Emperor's reported "NO" regression.
5. **Daemon — `detail_short`.** New optional publisher field: plain text, <=280 chars,
   `QA_DETAIL_SHORT_MAX_CHARS = 280` single-sourced in the service and lazily imported by the tool;
   REFUSED when the question has no non-blank `detail` (it would be silently inert); persisted on a
   new additive nullable column `live_view_interactive_question_details.detail_short` with its own
   additive migration (`ALTER TABLE ... ADD COLUMN detail_short TEXT`; DOWN drops only that column).
   `view_qa_publish`'s schema description and docstring and the `qa-live-view-publishing` skill doc
   instruct the publishing LLM to write a 1-3 line plain-text summary of the detail.
6. **Daemon — `/state` additive keys (per question).** `has_detail` (bool: sidecar row exists AND
   `detail.strip() != ""`), `detail_short` (EFFECTIVE short text: stored publisher value trimmed when
   non-empty, else `_flatten_detail_excerpt(detail)` from the frozen renderer, else null),
   `detail_visibility` ("collapsed"|"expanded"|null). The raw detail markdown NEVER appears in
   `/state`. The commit-echo question shape is unchanged (`_QUESTION_KEYS` untouched); the router
   `setdefault`s the three keys on the state listing only.
7. **Legacy TEMPLATE page: frozen and unchanged** — it simply ignores `detail_short` (no renderer
   change; the template drive still passes all 28 legs / 40 passConditions).
8. **Browser harness + fixture.** The fixture publishes a second page with the SPA shell renderer
   (`QA_SPA_URL` / `QA_SPA_PASSCODE`, 5 seeded SPA questions: long detail, publisher `detail_short`,
   publisher-expanded, no-detail, custom), registers the read-only `qa-app` asset root and sets
   `app.state.public_surface_role`. The harness auto-detects the SPA page and runs 8 SPA legs with
   named screenshot capture; on the SPA page the template-only passConditions are dropped and
   `questionsRendered`/`answerSaved` re-derive from SPA observations, so the SPA drive is gateable.
9. **Release pin** re-cut to `v0.32.99` (the slot moved four times: 0.32.91 -> 0.32.92 -> 0.32.93 -> 0.32.94 -> 0.32.98 -> 0.32.99), CHANGELOG top entry added (origin's sections kept verbatim).

## What is UNTESTED

- **Canonical `npx jest` is red host-wide** (PRE-EXISTING): the shared `frontend/node_modules` lacks
  the declared devDependency `jest-canvas-mock`, so every suite fails at setup (reproduced on an
  untouched main-frontend spec; anomaly `b91448a3`). The qa-app specs (2 suites, **32/32 pass**) were
  run with a `/tmp`-only derived config adding a one-line `moduleNameMapper` stub; no repo file was
  changed for it. The specs have not been run under the canonical config on a healthy node_modules.
- **Full repo test suite not run** in this lane. Scoped sweep on T1 (the five live-view suites +
  `test_live_view_qa_render.py` + `test_live_view_qa_detail_sanitizer.py` + `tests/test_api.py -k
  "not db_offload"`): **343 passed, 12 failed** — 11 are the PRE-EXISTING event-loop errors in
  `tests/test_api.py` (`RuntimeError: Task ... attached to a different loop`), and 1 is
  `tests/unit/services/test_live_view_qa_render.py::test_real_lane_end_to_end`, which fails
  IDENTICALLY at `origin/latest` `a52485e5b` (reproduced in a detached probe worktree: it asserts
  `page_path == "/views/public/reports/qa.html"` while `origin/latest`'s `live_view_qa.py:934` now
  appends `?passcode=` — a base failure left by the passcode-URL-param lane, not this commission).
  The five live-view contract suites, the render/sanitizer suites and the router/CSP suites pass.
- **Migration SQL not executed against PostgreSQL** in this lane: the migration file is the record
  (additive `ADD COLUMN`), the fixture used file-backed SQLite via SQLModel `create_all` (which
  builds the column from the model). Prefix uniqueness asserted (163 files, 0 duplicate prefixes).
- **Inline iframe contents are opaque to the harness**: the frame is `sandbox="allow-scripts"`
  (opaque origin), so the SPA legs cannot read inside it. The expanded state is proven by iframe src
  (`?embed=inline`), computed `max-height: 360px` + `overflow-y: auto`, and the screenshot — not by
  reading the detail document's inner DOM. `mermaid` inside the sandboxed frame is CORS-blocked (a
  known, accepted dependency gap; unchanged).
- **Mobile widths** of the new row were not exercised in a browser (component SCSS only; the
  harness drives the default viewport).
- `detail_short` refusal paths and the `/state` fields are covered by unit tests; the browser fixture
  seeds `detail_short` directly through `define_questions`, not through the `view_qa_publish` tool
  end-to-end.
- The `qa-app` build was run on the final tip (`build:qa-app` + postbuild shell gate PASS), not the
  full `npm run build` (main frontend + qa-app) — the origin/latest merge brought main-frontend
  auth-refresh changes that were not re-built in this lane.

## Known risks

- **`origin/latest` keeps moving** (four moves during this lane, each consuming a version slot).
  `v0.32.99` is pinned and free as of this handoff; re-verify at push time and re-cut the bump ONLY
  if retired. Never reuse a pushed tag, never force-push.
- **Pre-existing red tests** (anomaly `b91448a3` missing `jest-canvas-mock`; 11 event-loop failures
  in `tests/test_api.py`; `test_live_view_qa_render.py::test_real_lane_end_to_end` failing at
  `origin/latest` `a52485e5b` because of the `?passcode=` URL change) — not introduced by this
  commission, but they make a "whole suite green" claim impossible until fixed.
- **Initial-expansion seed is once per card**: `detail_visibility: "expanded"` seeds the card's
  expanded state when it is created; a publisher flipping visibility mid-session does not re-expand
  an already-rendered card.
- **SPA `answerSaved`** in the harness verdict is keyed on the SPA custom-answer leg; if that card's
  markup changes the SPA gate follows it. The SPA drive treats template-only negative controls as
  skipped (documented in `tests/browser/README.md`).
- **Expanded panel visual**: the detail document (unchanged, D2=K) renders its own heading/question
  title at display size inside the 360px bounded block; the screenshot shows the block clipped at
  the card bottom in the viewport (it scrolls internally). This is the existing document's rendering.
- **Process / harness incidents (recorded for honesty):** the qa-daemon module report arrived
  corrupted by a substitution envelope (anomaly `79619df6`; branch verified directly); the first
  `qa-browser-verdict` attempt lost its edits to a forbidden `git stash`/`git checkout -- .` sequence
  and committed nothing — redone as `3efdc8032` and verified green.
- **Host memory is shared and tight**: background procs run under a ~1.75 GiB unit cap and a fleet
  budget that occasionally refuses bash (`ram_limit_exceeded`); run browser drives one at a time and
  give the SPA drive `QA_TIMEOUT_MS=8000` (otherwise template-leg polls burn the default 30 s each).

## How to verify

From `/home/nea/ensemble-src-wt-qa-detail-ux` (integration tip T1 `3648bd693`; this HANDOFF refresh commit sits on top):

1. Unit (5 live-view suites — all pass):
   `/home/nea/ensemble-src/.venv/bin/python -m pytest -q -p no:cacheprovider tests/unit/tools/test_live_view_qa_tool.py tests/unit/services/test_live_view_interactive_service.py tests/unit/services/test_live_view_interactive_detail_short.py tests/unit/routers/test_live_view_interactive_router.py tests/unit/routers/test_live_view_interactive_csp.py`
   plus `test_live_view_qa_render.py`, `test_live_view_qa_detail_sanitizer.py` and `tests/test_api.py -k "not db_offload"` -> 343 passed / 12 failed (11 pre-existing event-loop + 1 pre-existing base failure `test_real_lane_end_to_end`); the five contract suites are green on T1.
2. Migration corpus: `ls daemon/migrations/versions/*.sql | wc -l` = 163, zero duplicate prefixes;
   the new file is `20261219_000001_add_live_view_interactive_question_detail_short.sql`.
3. Build: `cd frontend && npm run build:qa-app` -> postbuild shell gate PASS (marker, nonce literal,
   stable entry.js/entry.css, budget under 400 kB warn).
4. Browser (the fixture now publishes BOTH pages):
   - start fixture: `PYTHONPATH=$PWD /home/nea/ensemble-src/.venv/bin/python tests/browser/serve_qa_fixture.py --port 17473 --host 127.0.0.1` (prints QA_URL/QA_PASSCODE + QA_SPA_URL/QA_SPA_PASSCODE).
   - template drive: `QA_URL=<QA_URL> QA_PASSCODE=<QA_PASSCODE> QA_OUT_DIR=/home/nea/qa-detail-ux-evidence QA_CDP_PORT=17899 CHROME_BIN=/home/nea/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome /home/nea/.nvm/versions/node/v24.23.0/bin/node tests/browser/qa_write_path_harness.mjs` -> shape pass, rc 0, 28 legs / 40 passConditions.
   - SPA drive: same with `QA_URL=<QA_SPA_URL> QA_PASSCODE=<QA_SPA_PASSCODE> QA_TIMEOUT_MS=8000` -> shape pass, rc 0, 8/8 spa legs, 13 passConditions.
   - `QA_CDP_PORT` must never equal FIXTURE_PORT+1 (17474); 17899 is safe.
5. Jest (qa-app specs; needs the jest-canvas-mock stub workaround described above): from `frontend`,
   `npx jest projects/qa-app` under a derived config mapping `jest-canvas-mock` -> 32/32 pass.
6. Screenshots (durable absolute paths, verified by an image reader):
   - `/home/nea/qa-detail-ux-evidence/qa-detail-ux-collapsed.png`
   - `/home/nea/qa-detail-ux-evidence/qa-detail-ux-expanded.png`
   - `/home/nea/qa-detail-ux-evidence/qa-detail-ux-popup.png`
   - `/home/nea/qa-detail-ux-evidence/qa-detail-ux-template.png`

## Bash-raises used

none. (Long-running work — unit sweep, fixture, browser drives, Angular build — ran in background
procs with their own timeouts; no blocking bash call exceeded the 600 s default.)

## Complexity self-assessment

**medium** — the plan-open verdict, unchanged (no handover raised, no override). The split needed
more waves than first planned: the browser module was too coarse (fixture, harness legs, verdict
gating as three separate turns); the first verdict attempt lost its edits to a forbidden
`git stash`/`git checkout -- .` and was redone as `3efdc8032`; the moving `origin/latest` forced four re-syncs and re-cuts.
The product surface itself is additive and low-risk: one additive migration, three additive `/state`
keys, one optional publisher field, one SPA component rework; no auth change, no `daemon/api.py`,
no template-renderer change.
