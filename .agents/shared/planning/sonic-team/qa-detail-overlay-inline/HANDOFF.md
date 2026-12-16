# HANDOFF — qa-detail-overlay-inline (FIX, sonic STANDARD path)

Commission: Q&A detail control — in-page popup (collapsed) + TRUE inline expanded (expanded), reusing
the existing same-origin detail document. Lane base `a9e694be2` (origin/latest at 00:48Z, v0.32.79);
concurrent lane cut v0.32.80 at 01:09Z, so the lane synced onto `921bccbfb` mid-flight and the release
slot is **v0.32.81**. Integration branch `sonic/qa-detail-overlay-inline`, tip at handoff authorship
`9f5c0b00a`; the HANDOFF commit `a9968bafa` carries the annotated tag **v0.32.81**
(`e25386f37`) and is the pushed `origin/latest`.

**RELEASE STATE (updated 2026-12-16T04:12Z): STAGED — NOT promoted.** `releases/v0.32.81`
staged at `/home/nea/agents-ensemble/releases/v0.32.81` from a detached clean worktree at the tag
(`/home/nea/ensemble-src-wt-stage-v0.32.81`), `stage.sh live --version v0.32.81` exit 0,
`staged_at=2026-12-16T04:10:03Z`, manifest `binary_version=0.32.81`,
`source_commit=a9968bafafcc7b0e4bbfc8ff069202f5adcb93a0`, `rollback_safe=true`
(source=explicit=true — see Known risks), `known_schema_gen=20261214_070000_create_disk_watchdog_backoff.sql`.
`current` untouched (`releases/v0.32.76`) — the promote is the Emperor's ceremony.

Merge order actually executed: slot 1 `qa-render` (727dcf424) -> slot 2 `qa-router` (2ca9b3ef0) ->
sync origin/latest 921bccbfb (78af4cfb9) -> slot 3 `qa-browser` (4307846c3) -> slot 4 `qa-bump`
(9f5c0b00a). Every merge is `merge --no-ff`, pathspec-limited commits only, no stash, no force-push.

## Files touched across modules

**qa-render** (`745356cff` + fix-turn `793fe85b3`, slot 1 — 5 files, +627/−94):
`daemon/services/live_view_qa_render.py`; `daemon/routers/live_view_interactive.py` (detail route
`embed` query param, +2 lines); `tests/unit/services/test_live_view_qa_render.py` (+171);
`tests/unit/services/_live_view_qa_page_harness.js` (+199); `tests/unit/routers/test_live_view_interactive_router.py` (+60).

**qa-router** (`0daf8e62f`, slot 2 — 2 files, +57/−17):
`daemon/routers/live_views.py` (`_interactive_csp_value` only); `tests/unit/routers/test_live_view_interactive_csp.py`.

**qa-browser** (`0e93caaa4`, slot 3 — 2 files, +809/−286):
`tests/browser/qa_write_path_harness.mjs`; `tests/browser/serve_qa_fixture.py`.

**qa-bump** (`fc0462a15`, slot 4 — 5 files, +14/−4):
`pyproject.toml`; `daemon/__init__.py`; `tests/test_api.py`; `uv.lock`; `CHANGELOG.md`.

Integrated: **12 files vs origin/latest, +~1500/−380. NO migration, NO schema change, NO new tool,
`daemon/api.py` untouched** (ENSEMBLE-53 phase B owns it).

## What changed

1. **collapsed (default)** — the excerpt span is unchanged and the control is now
   `<button type="button" class="detail-link" data-detail-open="N" aria-haspopup="dialog">More detail</button>`
   (no `href`, no `target`, no `<a>`, no `window.open`). The page script lazily creates ONE
   `<dialog class="detail-dialog" role="dialog" aria-modal="true" aria-label="Question detail">`
   in the SAME document holding `<button class="detail-dialog-close">Close</button>` and
   `<iframe class="detail-dialog-frame" src="/views/public/interactive/<view_id>/detail/N?embed=overlay">`.
   Close: Close button, Escape keydown on the page document, backdrop click (`ev.target === dialog`),
   the dialog `cancel` event, or a same-origin `message {type:"qa-detail-close"}` from the iframe;
   on close the `open` state goes, the iframe `src` is removed and focus returns to the trigger.
   CSS lives in the existing nonce'd `<style>` (mobile: `@media (max-width:600px)` full-viewport dialog).
2. **expanded** — `_detail_block` now emits
   `<iframe class="detail-inline" data-detail-inline="N" src="…/detail/N?embed=inline" title="Question detail" loading="lazy">`
   under the question: no excerpt, no button, no link. The detail document posts
   `{type:"qa-detail-height", height: scrollHeight}` to `window.parent` (targetOrigin
   `window.location.origin`); the page sets that iframe's `style.height` (CSSOM), so the content
   shows in full without internal scroll.
3. **absent detail** — `_detail_block` returns `""` for `detail in {None, "", "   "}`: ZERO bytes,
   byte-identical to today (pinned by `test_absent_detail_*` and by the fieldset byte-identity pins).
4. **detail document embed modes** — `render_qa_detail_document(..., embed=None)` accepts
   `"overlay" | "inline"` (anything else normalizes to `None`). Embed mode omits the topbar, sets
   `<body class="embed">` + `body.embed .detail-body { max-height: none; }`, and in overlay mode
   Escape posts `qa-detail-close` to the parent (never `history.back()`, which inside an iframe walks
   the PARENT's session history). The default (no `embed`) document keeps its topbar, its
   `window.close()`/`history.back()` close behaviour and its exact CSP.
5. **CSP delta — EXACT** (two directives total, both same-origin, both minimal):
   * Q&A page (`_interactive_csp_value`), ONE added directive appended LAST:
     `default-src 'none'; script-src 'nonce-<n>'; style-src 'nonce-<n>'; connect-src 'self'<origins>; form-action 'none'; base-uri 'none'; frame-ancestors 'none'; frame-src 'self'`
   * detail document, embed-mode responses ONLY — the trailing `frame-ancestors 'none'` is REPLACED by
     `frame-ancestors 'self'` (appending a second frame-ancestors directive would NOT override the first):
     `default-src 'self'; script-src 'self' https://cdn.jsdelivr.net 'nonce-<n>'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'; frame-src 'self'`
     The DEFAULT detail document is unchanged: `… frame-ancestors 'none'; frame-src 'self'`.
   * No `'unsafe-inline'` added anywhere; script nonces unchanged; the detail document's nonce-free
     `style-src 'self' 'unsafe-inline'` deliberately untouched (CSP3: a nonce there makes browsers
     ignore `'unsafe-inline'` and black-fills mermaid SVG styles).
6. **Why iframes and not injected HTML** — the detail document is server-rendered and sanitized by its
   own marked→DOMPurify pipeline under its own CSP; an iframe reuses it verbatim and injects NOTHING
   into the parent page (the sanitised-detail contract is untouched). The iframes are same-origin and
   carry NO `sandbox` attribute: a `sandbox="allow-scripts"` frame is opaque-origin and
   `frame-ancestors 'self'` then matches nothing → a blank frame (the same failure that forced the
   embed route to drop frame-ancestors as the C5 fallback).
7. **Browser legs (real Chromium, real served page)** — the harness's detail legs now drive the
   in-page overlay; new legs `detailOverlayLeg`, `overlayCloseLeg`, `inlineExpandedLeg`,
   `absentDetailLeg`; `cspDeltaLeg` now requires the page's `frame-src 'self'` exactly once. Fixture
   gained an `expanded` detail question and a no-detail question (real routers/services, no stubs).
   Negative controls kept: detail `<script>` stripped, `javascript:` blocked, non-allow-listed iframe
   refused, and the page WITH details still saves + the ONE notify button notifies.

## What is UNTESTED

- **The browser harness was run in the module worktree** (`0e93caaa4`, base `78af4cfb9`), NOT re-run on
  the final merged tip `9f5c0b00a`. The delta between the two app trees is ONLY `pyproject.toml`,
  `daemon/__init__.py`, `tests/test_api.py`, `uv.lock`, `CHANGELOG.md` and the harness/fixture files
  themselves — the daemon code the fixture serves is byte-identical — but the exact final tip has no
  browser run of its own.
- **`QA_EXPECT=csp-block` negative-control run was NOT executed** this lane (the harness's other
  negative controls — token-required, foreign-origin, write-credential — ran as part of the pass run).
- **No staged-binary boot smoke** — the staged `releases/v0.32.81` payload was assembled and integrity-walked (`stage.sh` exit 0) but never booted from the staged binary; that leg belongs to the ceremony ladder.
- **PostgreSQL**: interactive tables/service exercised on file-backed SQLite only (unchanged from the
  feature's prior handoffs; this lane adds no schema).
- **`uv sync` was not run** after the bump (hand edits are byte-identical to what uv would write; the
  dependency set is unchanged so the lock is consistent by construction).
- **`tests/test_api.py` has 11 pre-existing reds** (async event-loop RuntimeError class, instance/
  project-id tests) — A/B-proven identical at base `78af4cfb9` by the bump module; the version-pin test
  itself passes with 0.32.81.
- **Real mobile hardware**: the mobile layout is CSS + the harness's viewport only; no real phone.

## Known risks

- **STAGED v0.32.81 — receipt.** Stage ran 2026-12-16T04:10Z from an isolated clean worktree detached at the
  annotated tag `/home/nea/ensemble-src-wt-stage-v0.32.81` (`stage.sh live --version v0.32.81`, no
  `--allow-stale-stage`; L1 tip-identity passed: HEAD == origin/latest == tag). Manifest
  `/home/nea/agents-ensemble/releases/v0.32.81/manifest.json`: `version=v0.32.81`,
  `binary_version=0.32.81`, `source_commit=a9968bafafcc7b0e4bbfc8ff069202f5adcb93a0`,
  `rollback_safe=true`, `contains_contract_phase=true`,
  `known_schema_gen=20261214_070000_create_disk_watchdog_backoff.sql`,
  `pipeline_scripts_rev=pipeline_scripts_floor_commit=873d088e96b5aafe1a62bd4984b003b751e150c4`,
  `scripts_pin_commit=a9968bafafcc7b0e4bbfc8ff069202f5adcb93a0`,
  `staged_at=2026-12-16T04:10:03Z`, `binary_sha256=82f63e40713983b800470500e37db968c864580c5a8f2a24bfa8f6bd38a04e80`.
  Provenance sidecars (both `git_head=a9968bafafcc7b0e4bbfc8ff069202f5adcb93a0`, `git_dirty=false`):
  BO `dist/ensemble-prod` sha256 `82f63e40…4e80`, `build_at=2026-12-16T04:06:05Z`,
  `build_tool=pyinstaller:ensemble.spec`; FE `frontend/dist/frontend/browser/index.html` sha256
  `77586ecd498a22cad57a9f824602e4856fe0fc2ffddfec80595913461a845fa7`, `build_at=2026-12-16T04:03:17Z`,
  `build_tool=npm run build:frontend`. `releases/state.json` history carries `staged` at
  `2026-12-16T04:10:51Z` + `stage-scripts-advance` at `04:10:34Z`; `current` still `releases/v0.32.76`.
  Disk: df free `31,538,540,544` B before → `30,401,523,712` B after (delta −1,136,816,832 B ≈ −1.06 GiB).
- **`rollback_safe=true` was set by the sanctioned author knob (`ENSEMBLE_ROLLBACK_SAFE=1`), not derived.**
  The full-history destructive-DDL grep tripped (exit 78, ADR-035). The override is legitimate by
  ADR-035's own encoded test: the migration delta `v0.32.80..v0.32.81` is EMPTY (0 files) and this
  lane's whole delta `921bccbfb..a9968bafa` touches 0 migration files — the destructive DDL is
  inherited from the disk-watchdog lane (merged 2026-12-15, `d3ff8f33b`), already applied upstream.
- **`known_schema_gen` moved vs the v0.32.76/v0.32.77 baselines** (`20261214_000003_…question_embeds`
  → `20261214_070000_create_disk_watchdog_backoff.sql`): this is INHERITED, not from this lane. Three
  disk-watchdog migrations landed between v0.32.77 and v0.32.80 (`20261213_161500_create_disk_watchdog`,
  `20261213_171500_add_source_configs_system_owned`, `20261214_070000_create_disk_watchdog_backoff`);
  this lane's own delta `921bccbfb..a9968bafa` adds ZERO migration files and v0.32.80→v0.32.81 adds zero.
- **No promote executed.** The exact ceremony command (Emperor-only) is:
  `ENSEMBLE_UPGRADE_LIVE=1 bash scripts/upgrade/promote.sh live VERSION=v0.32.81 --f2-verified-closed`
  — guard env + the `--f2-verified-closed` second factor; promote owns the `current` flip and the restart.
- **Same-origin iframe grants a capability the old `window.open(..., "noopener")` did not**: the framed
  detail document can reach `window.parent`. Mitigations: the detail document's `script-src` is
  nonce-gated with NO `'unsafe-inline'` (an injected inline script/handler cannot execute even if the
  sanitizer were bypassed), its content is DOMPurify-sanitized client-side, and the parent's message
  handler is origin-checked and acts only on two message types.
- **`history.back()` hazard avoided but load-bearing**: the embed overlay's Escape path posts to the
  parent instead of walking history. Any future edit that restores `history.back()` inside the iframe
  would navigate the PARENT's session history on Esc.
- **Timing-sensitive legs** (module report): the overlay close postMessage path uses a 1.5 s sleep for
  the iframe script to load; `detailIframeLeg`'s materialized branch waits for iframes/links to render
  (slow CDN can flake). The harness shares one CDP session events stream across legs (CSP violations
  are delta-counted).
- **Default detail document is not byte-identical to the pre-change bytes** (an empty `{embed_css}` line
  in the style block and reworded close-mechanics comments). Its CSP, topbar, close behaviour and
  sanitisation are unchanged; the byte-identity requirement applied to the Q&A page with an ABSENT
  detail, which holds.
- **Concurrent-lane hazard**: origin/latest moved twice during this lane (a9e694be2 → 921bccbfb). Any
  further move before the promote requires re-syncing `latest` into this branch.

## How to verify

On the merged tree (`sonic/qa-detail-overlay-inline`, tag `v0.32.81`):
```
git merge-base --is-ancestor origin/latest HEAD && echo synced
/home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/test_live_view_qa_render.py \
  tests/unit/routers/test_live_view_interactive_router.py \
  tests/unit/routers/test_live_view_interactive_csp.py -q      # 141 passed (37 + 75 + 29)
# real browser (fixture + harness), from a worktree at the tag:
/home/nea/ensemble-src/.venv/bin/python tests/browser/serve_qa_fixture.py --port 9899 &
QA_URL=<printed> QA_PASSCODE=<printed> QA_EXPECT=pass node tests/browser/qa_write_path_harness.mjs
#   -> exit 0; 21/21 legVerdicts true, 33/33 passConditions true (module run at 0e93caaa4)
```
Exact CSP check: the served page header must end `frame-ancestors 'none'; frame-src 'self'`; a
`?embed=overlay` detail response must carry `frame-ancestors 'self'`, the no-param detail response
`frame-ancestors 'none'`.

## Bash-raises used

none — every command stayed under the 600 s default (long test runs were split; no leader raise was
requested or consumed).

## Complexity self-assessment

**medium** — three code modules + a release bump; no schema, no new tool, no `daemon/api.py` change;
the depth is in the CSP reasoning (frame-ancestors × opaque-origin iframe) and the real-browser harness
rewrite. No handover was raised.

## What the Emperor should see on view 96a19721f9edbe145cb5f287fefe814c after the next promote

- Collapsed detail ("Yes, clear" answer): the excerpt line is still there; **"More detail" opens an
  in-page dialog** over the question — no new tab, no navigation. It closes on the Close button, Esc,
  or a click on the dimmed backdrop; the detail content (markdown, mermaid, data: images, allow-listed
  embeds) renders inside it; focus returns to the "More detail" button.
- Expanded detail ("No" answer): the detail content is **already inline under the question in full** —
  no click, no link, no excerpt line.
- A question with no detail: unchanged — no detail block at all.
- The custom-answer leg ("Other / custom answer") and the ONE "Notify the creator" button behave
  exactly as before (regression legs green).
