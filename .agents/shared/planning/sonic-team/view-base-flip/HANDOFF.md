# HANDOFF-v2 — view-base-flip (ENSEMBLE-53 step 4 / plan.md D5 — the live-views base-URL flip)

HANDOFF_PATH = .agents/shared/planning/sonic-team/view-base-flip/HANDOFF.md
Commission: ENSEMBLE-53 step 4 (plan.md D5, "THE BASE-URL FLIP"; board wi-d4cd7ddc; job ce89f06a) —
mint view.ensem.dev public links instead of www.ensem.dev. Emperor approval 2026-12-20 (verbatim:
"Yes — flip to view.ensem.dev"). Integration branch: feature/view-base-flip from origin/latest 672022fce.

## Files touched across modules

Module `mint-authenticated-base` (slot 0, branch sonic/mint-authenticated-base @ f8d6a9e7e):
- `config.yaml` — active `live_views:` block: `external_base_url: https://view.ensem.dev` + NEW `authenticated_base_url: https://www.ensem.dev`; comment block rewritten truthfully (operator-override model kept).
- `daemon/config.py` — `LiveViewsConfig.authenticated_base_url` (optional, env `ENSEMBLE_LIVE_VIEWS_AUTHENTICATED_BASE_URL`, absent ⇒ NEUTRAL) + class docstring bullet.
- `daemon/services/live_views.py` — `LiveViewsService.authenticated_base()` (validated override else `public_base()`; malformed ⇒ one-shot `[LiveViews] authenticated_base_url malformed (...)` warning + public-base fallback); `build_url()` mints on it; `build_public_url()` / `declared_external_base_url` unchanged.
- `daemon/tools/board_link.py` — Authenticated URL line composes from `service.authenticated_base()`; docstrings (public line keeps `public_base()`).
- `daemon/tools/live_views.py` · `daemon/tools/view_write.py` · `daemon/tools/live_view_qa.py` — docstrings only.
- `tests/unit/services/test_live_views_base_url.py` (+85) · `tests/unit/config/test_live_views_config.py` (+34) · NEW `tests/unit/test_shipped_live_views_mint_base.py` (221 lines: loads the SHIPPED config.yaml and drives ALL FOUR tools).
- `.agents/shared/planning/live-views-standalone-public-surface/plan.md` — appended `## 13. Execution record — D5 / ceremony gate G4 (2026-12-20)` naming module commit 7d2ff2e87; no existing row edited.

Module `mint-base-docs` (slot 1, branch sonic/mint-base-docs @ 5fa4f3953):
- `docs/runbooks/live-views.md` · `docs/runbooks/live-views-standalone.md` · `docs/runbooks/live-view-passcode-deployment.md` · `docs/runbooks/ensemble-views-standalone.md` · `docs/deployment.md` · `docs/guidelines/guideline-live-views-standalone.md`.

Integration: `.agents/shared/planning/sonic-team/view-base-flip/HANDOFF.md` (this file).

## What changed

- **The mint base.** Shipped config now sets `live_views.external_base_url: https://view.ensem.dev`, so every Public URL (`/views/public/<root>/<rel>`, passcode param preserved) mints on view.ensem.dev.
- **Decision for the Authenticated URL (the direct behind-OAuth lane) — "keep it on the base where the direct lane works", proven by measurement.** Measured 2026-12-20 ~21:25Z (HEAD-only, no passcode): `view.ensem.dev` routes ONLY `/views/public` → ensemble-views:9850 (`/views/board/index.html`, `/views/reports/…`, `/views/designer-artifact/…`, `/views/livez`, `/api/instances` all → 404). `www.ensem.dev`: direct lane ALIVE (`/views/board/index.html` → 302 `/api/auth/login?return_to=…`), but `/views/public/qa-app/entry.js` → 404 application/json on www (served by main 9797) vs 200 application/javascript on view ⇒ Angular SHELL views render ONLY on view.ensem.dev; template-rendered pages self-contain assets. So: Public URL → `external_base_url` (view); Authenticated URL → new optional `authenticated_base_url` (shipped www), fallback the public base when unset/malformed (absent ⇒ neutral). No dead link is minted on view. Board's Authenticated line stays INFORMATIONAL (the direct board lane 404s by design on every base; board is a reserved root with no behind-OAuth variant).
- **Trust seam untouched.** `declared_external_base_url` (FIX-7 origin-gate/declaration accessor) is not widened; `authenticated_base_url` is a MINT base only. `build_public_url` unchanged.
- **Tool output after the promote** (shipped values): board_link → `Public URL: https://view.ensem.dev/views/public/board/index.html?passcode=<6>` + `Authenticated URL: https://www.ensem.dev/views/board/index.html`; view_link → `…view.ensem.dev/views/public/<root>/<rel>?passcode=<6>` + `https://www.ensem.dev/views/<root>/<rel>`; view_write → `…view.ensem.dev/views/public/reports/<rel>?passcode=<6>` + `https://www.ensem.dev/views/reports/<rel>`; view_qa_publish → `Public URL: https://view.ensem.dev/views/public/reports/<rel>?passcode=<6>` (NO Authenticated line).
- **Docs**: two-key mint rule; flip/rollback incl. the install-config edit at promote; public-lane share instructions and probes moved to view.ensem.dev (direct-lane probes stay on www with the measured why); dated MEASURED 2026-12-20 blocks; the repo-vs-live divergence (the repo manifest's www `/views/public`→9850 rule is NOT what is live: qa-app 404 on www) recorded as an OBSERVATION for the edge lane — no edge change made or prescribed.

## What is UNTESTED

- **Nothing is live.** No promote, no restart, no install-config edit was performed (out of this lane's scope by commission). The flip takes effect only when a release carrying these commits is promoted AND the install config is edited at that time (see Known risks).
- **Post-flip auth/origin behavior** (www leaving the declared anchor set; www Origin unvouched unless www stays in `auth.allowed_origins`) is derived from code (`daemon/auth/cookie.py` audience absorb, `daemon/middleware/auth.py` CSRF policy, `daemon/routers/live_views.py` CSP origins/origin gate) + the boot-log fact `redirect chain tier-1=set tier-2=set` — NOT measured live post-flip. `auth.allowed_origins` was not read (.env out of scope).
- **The install-config edit ordering** (adding `authenticated_base_url` before a carrying release is staged would crash-loop the current daemon: `LiveViewsConfig` is `extra=forbid`, verified) — operator act, untested in this lane.
- **Satellite process**: it already resolves view.ensem.dev via its unit-owned env (boot log DISAGREEMENT line, env wins); `authenticated_base_url` is unused there (the satellite never mints; no dedicated pin that it cannot affect the public lane/CSP — argued from `build_public_url` + `declared_external_base_url` being unchanged).
- **Rendered docs**: the `docs/deployment.md` mermaid diagram edit is eye-reviewed only (no doc build/lint exists).
- **Session-order test hygiene (pre-existing)**: `tests/unit/test_standalone_public_role.py::test_import_graph_does_not_reach_daemon_api_or_daemon_manager` asserts ABSOLUTE `sys.modules` state and fails when run in one pytest session with `tests/unit/tools/test_view_write_tool.py`; passes isolated on this tip and with the new shipped-mint test. Not caused by this lane, not fixed here.

## Known risks

- **EMPEROR MUST DO (fact 2, analyzed read-only): the INSTALL `config.yaml` does not travel with releases.** `scripts/upgrade/lib.sh:5919` — a promote swaps only `launcher.sh`; the install config is persistent (`/home/nea/agents-ensemble/config.yaml:201` currently `external_base_url: https://www.ensem.dev`) and the main's role gate is OFF, so the main mints from the install YAML (boot log: "carve-out not armed … resolves from the yaml/init-kwarg tier ('https://www.ensem.dev')"). The shipped-config change alone will NOT flip the live mint. At promote time the operator must edit the install config: `external_base_url: https://view.ensem.dev` AND add `authenticated_base_url: https://www.ensem.dev` (only once the target release carrying the field is staged/promoted — `extra=forbid` on the old daemon), then the promote's restart applies it. The satellite already flips via its unit-owned env; after the install edit both agree and the DISAGREEMENT log line disappears.
- **Auth seams after the flip** (boot log: `redirect chain tier-1=set tier-2=set` ⇒ the OIDC callback is pinned by tier-1 and does NOT move; `daemon/api.py:4070` one-shot copy of `external_base_url` → `auth.live_view_external_base_url_fallback` feeds the CSRF audience, CSP connect-src `<origins>`, and the views origin gate → they anchor on view.ensem.dev). Operator check: `auth.allowed_origins` should still carry `https://www.ensem.dev` if any browser UI is used on the private www Origin; a www-Origin passcode POST is UNVOUCHED post-flip unless it does.
- **Edge divergence reported, not fixed**: the live www lane serves `/views/public/qa-app/entry.js` as 404 (the repo's www `/views/public`→9850 rule in data-center-scripts httproute.yaml is not live); the Emperor asked for report-only — route it to the front door/edge lane.
- **Pre-existing test failures on origin/latest 672022fce (unchanged by this lane, verified on the base)**: `tests/unit/services/test_live_views_service.py::TestPhase1SeedDefaults` (2, video-artifact seed root); `tests/unit/test_guideline_absent_config_neutral_pins.py::TestRealRegister` (3, ram_guard anchor rot); `tests/test_skill_evolution_config.py` (2, ab_sample_size defaults). Plus the order-dependent import-graph test above (1 when combined).
- **No absent-config-neutral register row added** for `authenticated_base_url`: the Field description states absent ⇒ NEUTRAL; the register table (`docs/guidelines/guideline-absent-config-neutral.md`, EXPECTED_PIN_COUNT=47) is the g8 lane's scoped register and sibling lanes edit those files. Deliberate omission.
- **Docs were written before slot 0's code landed**; cross-checked on the merged tree: key `authenticated_base_url`, env `ENSEMBLE_LIVE_VIEWS_AUTHENTICATED_BASE_URL`, warning token `[LiveViews] authenticated_base_url malformed`, and the mint rule all match.

## How to verify

On the merged tip (run from the worktree, with `ENSEMBLE_RAM_GUARD=0 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` and per-var POSTGRES scrub, interpreter `/home/nea/ensemble-src/.venv/bin/python`):
- `python -m pytest tests/unit/test_shipped_live_views_mint_base.py tests/unit/services/test_live_views_base_url.py tests/unit/config/test_live_views_config.py tests/unit/config/test_live_views_external_base_url_role_gate.py tests/unit/tools/test_board_link_tool.py tests/unit/tools/test_live_views_tool.py tests/unit/tools/test_view_write_tool.py tests/unit/tools/test_live_view_qa_tool.py -q` — all green.
- `python -m pytest tests/unit/test_guideline_absent_config_neutral_pins.py -q` — same 3 pre-existing TestRealRegister failures, no new ones (EXPECTED_PIN_COUNT still 47).
- `python -c "from daemon.config import load_config; from pathlib import Path; c=load_config(Path('config.yaml')); print(c.live_views.external_base_url, c.live_views.authenticated_base_url)"` → `https://view.ensem.dev https://www.ensem.dev`.
- `git grep -n 'www\.ensem\.dev' -- docs/ tests/browser/ daemon/ frontend/` — classify: daemon/ + frontend/ ZERO; remaining hits are the authenticated-base VALUE, sample origins in gate tests, the pre-flip STALE value in test_standalone_mode_mint_base.py:401, the browser fixture's live-CORS mirror, and history.
- HEAD-only live probes (never a passcode GET): `curl -sI https://view.ensem.dev/views/public/board/index.html` → 200; `…/views/board/index.html` → 404; `https://www.ensem.dev/views/board/index.html` → 302 login; `https://www.ensem.dev/views/public/qa-app/entry.js` → 404.

## Bash-raises used

none — every bash command ran ≤600 s; the long pytest gate runs went through proc_run (auto-kill timeouts 1700 s / 1600 s; inner `timeout 800/1500`). No leader raise consumed.

## Complexity self-assessment

medium (as assessed before dispatch — one optional config field, one resolver accessor, one minted-line change in board_link, docstrings, tests, docs; no migration/router/auth change; no override; no handover raised).
