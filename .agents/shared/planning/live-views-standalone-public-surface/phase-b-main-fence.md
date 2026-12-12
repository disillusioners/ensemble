# Phase B — the MAIN-PROCESS FENCE (DEFERRED)

**Plan item:** ENSEMBLE-53 · **Job:** `ce89f06a-b321-44ff-8929-7114f0582d48` · **Board:** `wi-d4cd7ddc`
**Branch:** `feature/live-views-standalone-public-surface` · **Base:** `origin/latest` @ `56de0a81` · **Worktree:** `/home/nea/ensemble-src-wt-live-views-standalone-public` · **Date:** 2026-12-12
**Status:** PLAN (staged release, not promoted). Markdown only — no code, no commits, no installs, no binds.
**Sibling artifacts (cite, do not duplicate):** `plan.md` (the master) · `phase-a-standalone-role.md` (the standalone role, its modules, the config surface, the unit artifact) · `proofs-and-release.md` (the D7 matrix — **another planner's**).

> **D4 FENCE FILE: `daemon/api.py`.** The fence's mount-site edit is DEFERRED behind the fix lane's merge landing on `origin/latest`. That merge's sha is a PRECONDITION of this phase.

---

## 1. Objective

Once standalone mode is configured, the MAIN must REFUSE the public live-views family (410 GONE + the stable token `LIVE_VIEWS_PUBLIC_SURFACE_FENCED` + `no-store` + a WARN log) while KEEPING its own private views lane and the minting tools. The refusal is a ROUTE-TABLE entry, not middleware and not a handler check. **The public handlers STAY MOUNTED in a fenced main** — the live-views router is NOT split and NOT edited (plan.md D-1); its public routes remain in the table (`daemon/routers/live_views.py:3275`, `:3281`, `:3287`) — **but they are UNREACHABLE**: the refusal router is matched on the public prefix FIRST — before the live-views router and before the SPA catch-all — it declares the path shapes itself (the bare `/views/public` included), and it REFUSES EVERY METHOD. **THE ORDERING IS THE MECHANISM.** The order carries that guarantee only with an all-methods refusal: Starlette keeps routing on a partial match (`starlette/routing.py:733-747` — a path match on a method the route does not declare returns `Match.PARTIAL`, `:264-265`, and the Router keeps scanning), so a GET-only refusal would LOSE `POST /views/public/{root_name}/{rel_path}` to the passcode-verify route.

Phase B delivers exactly one production edit (the `daemon/api.py` mount site) plus the mount-level assertions in phase A's NEW fence test file.

## 2. Files touched (ownership check applied)

| File | Action | Ownership note |
|---|---|---|
| `daemon/api.py` | EDIT — the mount-site fence edit (the seam, the conditional includes, the ORDER, the fenced-main health, the main-side tripwire wiring, the main's role-aware boot log) | FIX-LANE-OWNED until the fix lane's merge lands on `origin/latest`; this phase is DEFERRED behind it. If anything needs this file sooner, the overlap is reported BY FILE PATH — never edited early. |
| `tests/unit/test_standalone_mode_fence.py` | EDIT (the NEW file from phase A) — add the mount-level assertions | MINE (NEW file; no other existing test file is touched) |
| `daemon/services/standalone_mode.py` | USE (no edit) — the resolver + the tripwire function come from phase A | phase A's file |
| `daemon/routers/live_views_fenced.py` | USE (no edit) — the refusal router comes from phase A | phase A's file |
| `daemon/routers/live_views.py` | **NOT TOUCHED** — it is FIX-LANE-OWNED (tip `965187724`); "construct the router in halves" is DROPPED | FIX-LANE-OWNED |
| `tests/unit/services/test_live_view_qa_render.py`, `tests/unit/routers/test_live_view_interactive_csp.py` | **NOT TOUCHED** | NO-TOUCH list |
| `daemon/tools/live_views.py` | **NOT TOUCHED** — the truthful envelope is a PHASE A item (ruling Q3), not a fence item | phase A (S13) |

## 3. Preconditions

| # | Precondition | Status |
|---|---|---|
| P1 | The fix lane's merge lands on `origin/latest`; its sha is recorded in `plan.md` | **BLOCKING for §4 entirely** |
| P2 | Phase A's resolver, refusal router, config keys and tripwire function exist (they are the inputs of the mount) | satisfied by phase A |
| P3 | The fix lane's transport work (the opaque-origin CORS defect) lands before the cut | a `plan.md`/release gate, not a phase-B gate — recorded so phase B is not read as clearing it |

## 4. Steps

| # | Step | Done when |
|---|---|---|
| **B1** | **The seam** in `daemon/api.py`: extract `_mount_live_views_surface(app, config)`; the live-views include (`:8215`), the interactive include (`:8194`) and the refusal include become conditional on the resolved role and on `live_views.enabled`. | the main's route table is role-dependent and the seam is one call site |
| **B2** | **The ORDER, and an ALL-METHODS refusal**: the refusal router is included FIRST — before the interactive include (`:8194` — ahead of the live-views include today; prefix `/views/public/interactive`, `daemon/routers/live_view_interactive.py:116`), before the live-views router (`:8215`) and before the SPA catch-all (`:8266`). It is a prefix-first refusal BY DECLARATION: it declares the path shapes itself — the bare `/views/public` included — so the WHOLE namespace is refused (`/views/public`, `/views/public/` and everything under), and it refuses EVERY METHOD, because Starlette keeps routing on a partial match (`starlette/routing.py:733-747`): a method-scoped refusal is only a `Match.PARTIAL` for the other methods, so a GET-only refusal would LOSE `POST /views/public/{root_name}/{rel_path}` to the passcode-verify route (`daemon/routers/live_views.py:3287`). The public handlers stay mounted behind it, unchanged (`:3275`, `:3281`, `:3287`) — unreachable, not absent — so it answers the WHOLE namespace (the passcode lane, the board page, the gate-free mermaid alias, the interactive endpoints) and the private catch-all can never match `root_name="public"` and serve public content. The ordering AND the method coverage are pinned by a test (a route-table index assertion + B7's verify-POST and bare-path probes), not by a comment. | the refusal answers every path shape in the namespace — the bare one included — for every method; the private catch-all never answers it |
| **B3** | **The fenced main KEEPS its private lane**: the direct `/views/{root}/{rel}` lane, the private mermaid alias and the minting tools (`view_link`, `board_link`, `view_qa_publish`, the passcode mint/refresh, `view_qa_rotate_token` — an agent-side tool, main-only, never an HTTP endpoint) stay mounted and keep working. | a real-root private read still answers on the fenced main; the minting tools still mint |
| **B4** | **The fenced main's health is truthful**: `/views/livez` answers 200 `{status:"fenced", role:"main", enabled:true, stale:false, serving:false}` — NEVER "ok". **THE BODY IS EXACTLY THE FIVE BASE KEYS AND NOTHING ELSE — `stale` INCLUDED — THE SAME BASE-KEY SET AS THE STANDALONE'S PUBLIC BODY** (plan.md A7 · phase-a §5.3 · census rev6 §15b): it is NOT a shorter disclosure set, and no later edit may drop or add a key. **The token `LIVE_VIEWS_PUBLIC_SURFACE_FENCED` is NOT a body key**: it rides the WARN log line (B7) and the 410 REFUSAL envelope's `reason_token` field — a different shape from this one. `stale` is `false` here by the flag's own definition — phase-a's table names the state "stale vs the main", the STANDALONE's own version measured against the MAIN's (plan.md A4); the main is the reference side of that comparison. What DOES differ from the standalone's rows is stated here, not left to a diff: the `role` (`main`, not `public-surface`) and the `status` (`fenced` is a main-only state — the standalone has no fenced row). And with `live_views.enabled=false` NO `/views` content route is mounted and the health route answers 503 `disabled` (verify — today's mount is unconditional and the routers collapse to a uniform 404; do not assume). | the health body matches the surface's behaviour; the fenced body carries all five base keys key-for-key with the standalone's (asserted by B7's `/views/livez` probe, so the set cannot silently shrink); a disabled subsystem is never reported as "ok" |
| **B5** | **The main-side tripwire wiring**: call phase A's tripwire function at the live-views wiring region of the lifespan, comparing the POST-RESTART RUNTIME value (`config.auth.live_view_external_base_url_fallback`, populated ONCE at lifespan — measured `daemon/api.py:4016`, logged `:4034`) against the expected public origin ⇒ LOUD, NON-BLOCKING `LIVE_VIEWS_MINT_BASE_MISMATCH` (or `..._UNSET`); never raises. | the main warns loudly when the running value is not the public origin, and reads the RUNTIME value, not the config file |
| **B6** | **The main's role-aware boot log**, in the existing source-tier shape: `[LiveViews] role=main external_base_url=… source=yaml\|env\|default` (and the public role's counterpart line in phase A). | the effective value AND its tier are on the record; the file is never the evidence |
| **B7** | **The mount-level assertions** in `tests/unit/test_standalone_mode_fence.py`: role absent ⇒ today's behaviour (the public paths exist and answer as they do now — NOT 410); role `main-fenced` ⇒ the public handlers are STILL in the route table (`daemon/routers/live_views.py:3275`, `:3281`, `:3287` — mounted behind the refusal, not removed) and the refusal answers the namespace: the test MUST cover the passcode-VERIFY POST (`POST /views/public/{root_name}/{rel_path}` — the method + shape of `:3287`, the request a GET-only refusal loses) AND the BARE `/views/public` (and `/views/public/`) — not only a GET and an interactive POST, which stay as further probes; every probe answers the 410 envelope, never a handler's answer; the private lane still answers; the ORDER pin holds (every refusal route's table index is below the first route of the interactive include (`:8194`), of the live-views include (`:8215`) and of the SPA catch-all (`:8266`)); no page-shaped CSP rides on the 410; `/views/livez` says fenced with ALL FIVE base keys — `status`, `role`, `enabled`, `stale`, `serving` — and nothing else; the WARN line carries the token; role `public-surface` ⇒ the main's route table carries NO public-family SERVICE handler (the refusal's own entries excepted). | all three directions asserted, in the NEW test file only |

## 5. Acceptance criteria

| # | Criterion |
|---|---|
| AC1 | Role absent ⇒ the main's behaviour is today's (both directions of the proof — one direction proves nothing). |
| AC2 | Role `main-fenced` ⇒ every path shape in the public namespace — the bare `/views/public` and `/views/public/` included — answers 410 + `{"error":"live_views_public_surface_fenced","reason_token":"LIVE_VIEWS_PUBLIC_SURFACE_FENCED","serving":false}` + `Cache-Control: no-store` + its OWN headers + **NO page-shaped CSP** for EVERY METHOD (the passcode-VERIFY POST included), and the WARN log carries the token. |
| AC3 | The refusal is in the ROUTE TABLE, before the interactive router (`:8194` — included ahead of the live-views router), before the live-views router and before the SPA catch-all (`:8266`) (the order is asserted by route-table index). |
| AC4 | The private lane keeps answering on the fenced main, and the minting tools keep working. |
| AC5 | The main's role `public-surface` ⇒ its route table carries no public-family SERVICE handler (the refusal's own entries excepted; the main never serves the public surface in any role). |
| AC6 | `/views/livez` on a fenced main ⇒ 200 `{status:"fenced", role:"main", enabled:true, stale:false, serving:false}` — the FIVE base keys, EXACTLY B4's body (`stale` included; the token is NOT a body key) — never "ok"; with `live_views.enabled=false` ⇒ 503 `disabled` and no `/views` content route mounted. |
| AC7 | The tripwire fires on a runtime mint base ≠ the public origin, is non-blocking, and never raises. |
| AC8 | The main's boot log states the role, the effective base and its source tier. |

## 6. The D7 leg this phase closes

**LEG 1 — the main refuses when configured, and still serves when not.** Phase B supplies the refusal body, the refusal headers, the ordering invariant, the fenced-main health and the two-direction mount test. (LEG 8 compares the census's allow-list with the edge scope; LEG 4's harness is the fix lane's; LEG 2/3/5/6/7 are phase A's.)

**D8 (the security read) — cross-referenced here.** The fence is what bounds the second port's blast radius: after this phase the MAIN cannot serve the public family at all, and the private lane + the minting tools stay behind the operator's auth — architect §7 (the D8 security read); LEG 2/LEG 6 read it from here and from phase A.

## 7. Risks and residuals

- A later include inserted before the refusal router silently unfences ⇒ the ORDER is a pinned test assertion. So does a refusal narrowed to fewer than every method (a method-scoped route is only a partial match for the rest — `starlette/routing.py:733-747`) ⇒ the method coverage is a pinned test assertion too (B7's verify-POST probe).
- A merge collision on `daemon/api.py` ⇒ the phase waits for the fix lane's merge sha; any earlier need is reported by path.
- The "private catch-all swallows `root_name=public`" hazard is closed by the ORDER (not by splitting the router, which is not ours to split). The content-leak half is already closed at the data layer.
- The fenced main still holds the minting tools ⇒ the flip (a main restart) is a ceremony act, and the tripwire is what makes a missed flip loud.

## 8. Out of scope for phase B

The standalone process and its artifacts (phase A) · the base-URL flip act and the main restart it needs (the Emperor's ceremony) · the edge ARTIFACTS (the data-center-scripts lane + operator acts; phase A contributes only the requirements, D6) · the fix lane's files · the D7 matrix and the release mechanics (the other planner's) · splitting the live-views router into halves (dropped — the file is fix-lane-owned) · the truthful `view_link` envelope (phase A, ruling Q3).

## 9. What phase B waits for

**The fix lane's merge on `origin/latest`** (its sha recorded at landing). Nothing else. Until it lands, this phase's only permitted activity is the report-by-path of any overlap.
