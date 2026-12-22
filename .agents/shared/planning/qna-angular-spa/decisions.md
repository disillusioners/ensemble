# Emperor Decision Table — Q&A live view → Angular SPA on https://view.ensem.dev

**Status:** DESIGN-FOR-APPROVAL — **v3 / post-review cycle 3 (approver iterations 001–003 applied; 003 fixes post-cap)** (no build has started; this file exists to be ruled on)
**Date:** 2026-12-16 (v3 fix pass, approver iterations 001–003 applied; 003 fixes post-cap)
**Base:** `a9e694be256d71063f479f11e78e170af770dccf` (= `origin/latest`; lane branch `feature/qna-angular-spa-design`, worktree `/home/nea/ensemble-src-wt-qna-angular-spa-design`)
**Sidecar/daemon version at base:** `0.32.79` (`daemon/__init__.py:3` — spot-checked)
**Author:** planner-lane design worker (design-only). One of two parallel workers on one shared digest; the sibling owns `plan.md` and is revising it **in parallel from this same ruling set**.
**Inputs folded:** `architecture-recommendation.md` (council) + the v3 / post-review cycle 3 ruled contested items + criticals + body-vs-ledger fixes + optional coding residuals + approver iteration 001.
**This file's job:** the **rulings**. Options → trade-offs → recommendation → reversibility → default-if-silent → owner.
**`plan.md`'s job:** the architecture and the phase order. It cites `D-ID`s from here; where it needs a ruling it points at this file.

**Revision history**

| Pass | Change |
|---|---|
| v1 (2026-12-16) | First decision table from the shared digest. |
| v2 (2026-12-16) | Architect enrichment applied (no-new-route, token baked at publish, D2=K, etc.). |
| **v3 (post-review cycle 3)** | Reviewer criticals applied: **E9 = EX two-part** (+ 8-leg test contract), D5a = publish-time selection with C7 data consequence, `?spa` **removed**, **page URL = `/views/public/reports/{rel}`** (C3), **sidecar has no `reports` root → R-SIDECAR-REPORTS**, **R-ASSET-PIN = stable unhashed entry + `no-cache` (+ETag on non-media) + immutable hashed chunks**, wrapper half verified absent, C4 `base-uri 'none'` vs `<base>`, C5 four asset-lane facts, C9 token-at-rest trust boundary, C10 `FORWARDED_ALLOW_IPS` deploy gate, **D7b re-measured ABOVE gate (29 GB)** → delivery-time re-check, npm ci labelling honest, `_build_frontend.sh` exists, `optimization.styles.inlineCritical` default true, `security.autoCsp` default false, `?spa` moot/closed, E8 moot. |
| **v3 (post-review cycle 3, approver iterations 001–002 applied)** | Shell-vs-template discriminator RULED (shell marker, 64 KiB sniff, `_shell_csp_value`), **R-MARKER** added, D1a row corrected (no FE change under TL), critical path restated, budgets stated vs house defaults, `.nvmrc` label, Phase 5 deferred, rollback pointer, R-ASSET-PIN stable-entry mechanism, D4b verify moved, B1–B6 + notes applied. |
| **Round 6 (2026-12-17) — the Emperor's ruling on the sidecar notify** | The Task-less interim (A) is CLOSED by the MESSAGE-LANE DOOR: the sidecar's notify calls the SHARED `InstanceMessagingService.enqueue_message_job` through a narrow typed door (creator-bound, origin-tagged, no spawn, no revival), so MAIN claims AND finalizes the row. Escalated **(B) 202-queued-only** and **(C) MAIN-side handoff** are RULED OUT (no new handoff; reuse the existing feature). Added: the per-view notify cap (≤5 per rolling hour, DERIVED ledger, default-on, both surfaces), the additive `creator_signal` field (`consumed_mid_turn` documented-but-unreachable + never-emit pin), the **dropped `creator_instance_id`** (never leak the creator's instance id to the viewer), the superseded→`creator_instance_not_found` + `status: "superseded"` mapping, the measured trap correction (the sibling belt ⇒ ONE stuck notify pins ONE slot and starves that creator; five slots need five distinct creators), and the three deliberate divergences from MAIN (terminal refusal, no title generation, no SSE emit). Board items `wi-49329403` / anomaly `4a7b604c` / the "PK-IntegrityError spawn bug" are **NOT repo-verifiable** — the amendment leans on measured anchors only. |
| **v3 (post-review cycle 3, approver iteration 003 — HOUSE CAP 3/3 reached) → fixed post-cap** | **Approver history: 001 REJECTED → 002 REJECTED → 003 REJECTED** on 1 blocking: **W3-B1** — legacy template views left with no token-rotation path after the template renderer is retired. **Fix:** **legacy template views are FROZEN for token rotation** post-retirement (the only rotation = re-publish as a shell → conversion, C7); Phase-9 gate condition = flip-day legacy-template inventory + freeze acceptance; §10.1 rows 4/5 cross-ref; rotate-path wording; anchor corrections (CDN-SRI, middleware, `api.py:2746`, `find_view_by_path :628-638`); §5.2/threat cross-ref to R-SEED-ROOTS; build-lane gating owners (leg (y) census, leg (z) → O9, R-ASSET-PIN named in the Phase-3 gate); marker sniff content-level accepted. |

---

## How this file pairs with `plan.md`

| Artifact | Answers | Reader |
|---|---|---|
| `decisions.md` (this file) | *What do we decide, and what does each choice cost?* | **The Emperor** |
| `plan.md` (sibling) | *How is the chosen design built, in what order?* | the build lane |
| `architecture-recommendation.md` | *Why these rulings and not the v1 ones?* | reviewer / audit trail |

A deviation between the artifacts is resolved by **this** file; §4 names exactly which plan sections/phases depend on each `D-ID`.

## Approval sequence (binding, updated)

```
1. design            ← this file (v3 / post-review cycle 3, approver iterations 001–002 fixes applied) + plan.md (revised in parallel) + architecture-recommendation.md
2. approval          ← THE FRONT DOOR APPROVES THE **SECURITY** DESIGN BEFORE ANY BUILD.
                       The security package now spans:
                         D1 (no-new-route mechanism + read-only asset root + E9 EX)
                         D1a (top-level only)
                         D1b (+ the HOST-SIDE WRAPPER/UNIT EDIT — E6; verified absent)
                         D2 = K (no new endpoint; client-side sanitizer acknowledged)
                         D3 (token baked at publish; reports-root write access = trust boundary)
                         D3b (exact shell CSP + COOP + nosniff + Referrer-Policy + C4/C5; canonical shell-marker discriminator at D3b (iv))
                         D5 (publish-time dual-serve) + D5a (= (a))
                         D7b (disk re-check gate)
                         E9 — the R-ASSET-GATE exemption (NEW, blocking)
3. build             ← Angular sub-project + sidecar hook/asset-root lane + wrapper half + reports-root injection
4. stage             ← existing FE copy block carries the bundle; required-source guard added
5. promote           ← Emperor's ceremony; the host-side unit edit is NOT covered by rollback (E6); promote blocks if `FORWARDED_ALLOW_IPS` is unset
```

No code, no bundle, no file outside this lane's planning directory, and no git mutation until step 2 clears.

## Read this first — the Emperor's direction this table satisfies

> "QnA page is actually a smaller site, run on another domain, our sidecar ensemble live view process (different port) support as BE APIs for the Angular site. … The code of this site also inside our ensemble project (embedded project). It works on view.ensem.dev as I said before. This help the QnA mini project feature rich feature (expandable, popup, view mermaid in detail...), modern look, etc."

Binding design constraints: **(1)** same-origin on `view.ensem.dev`, sidecar is BE and serves the bundle, **no CORS**; **(2)** code lives inside the ensemble repo as an embedded sub-project, built with the repo toolchain, shipped in the release payload like `frontend/dist`; **(3)** `view.ensem.dev` is PUBLIC — passcode gate + write token unchanged in substance, public-domain threat model; **(4)** feature-rich + modern: expandable · popup · mermaid in the detail · responsive.

## Evidence convention

- `path:line` unmarked = **re-read this session** against the absolute worktree path.
- `[digest]` = inherited from the shared research digest, not re-read by this worker.
- `[council]` = established by `architecture-recommendation.md` (its own `[C]/[W1]/[W2]/[W3]` provenance; not independently re-read here).
- **The `bash` lane was refused for this worker** (RAM guard) on both passes — no shell measurement exists in this file. Disclosed, not papered over. (The v3 disk figure comes from a successful `df` taken 04:31:32Z.)

---

## 1. Facts the Emperor should know before deciding

1. **The shell needs no new route.** `_interactive_page_response` is already a **post-gate hook** on the published page path: fresh nonce, substitutes **only** `__CSP_NONCE__`, serves with the per-page CSP + `no-store` (`daemon/routers/live_views.py:315-389` — spot-checked). The SPA shell rides that hook; today's template bytes remain the default branch.
2. **A new shared-router route would leak onto the MAIN, anonymously.** The binding constraint is an **equality** assertion — the sidecar's public path set must equal the set derived from the main's own routers (`tests/unit/test_standalone_public_role.py:1203` — spot-checked). Putting an asset route in the shared router makes `daemon/api.py:8445` mount it on the main. **R-EQUALITY.**
3. **Static assets ride the existing catch-all from a daemon-injected READ-ONLY root** at `<BASE_DIR>/frontend/dist/frontend/browser/qa-app/` — `/views/public/{root_name}/{rel_path:path}` already exists (`daemon/standalone_public_app.py:75-79` `[digest]`), the unit is `ProtectSystem=full` with `ReadWritePaths=…/data` only `[council]`, and **never** the `reports` root (that root is agent-writable: `.html`-only extension gate, `daemon/api.py:442-492`, `daemon/services/live_views.py:1349-1355` `[council]`).
4. **🔴 The asset lane is NON-FUNCTIONAL as literally described (R-ASSET-GATE).** `_public_resolve` gate #3 requires a **passcode row for every `(root, rel)`**; `row is None → _uniform_404` (`daemon/routers/live_views.py:2756-2765` — spot-checked; `_same_host_origin_check` at `:1745`, tautology guard `:1828-1835`). An injected `qa-app` root has no rows ⇒ **every asset 404s**. Fix is the **two-part E9** (register the root + root-keyed exemption). This is a blocking decision.
5. **🔴 The sidecar has NO `reports` root at base (R-SIDECAR-REPORTS).** The default seed is `designer-artifact` / `planning` / `tmp-images` / `video-artifact` (`daemon/config.py:6369-6404` — spot-checked); `reports` is injected **only in the MAIN lifespan** (`daemon/api.py:2746`; definition `:442-492`). The sidecar lifespan builds `LiveViewsService(config=config.live_views, …)` with **no injection** (`daemon/standalone_public_lifespan.py:310-317` — spot-checked). ⇒ a granted Q&A page URL → `RootNotFoundError` → uniform 404 on `:9850`. **FIX: replicate `inject_reports_live_view_root` in the sidecar lifespan** (or share from a lower module the sidecar may import) **before** the service is constructed (registration must precede `standalone_public_lifespan.py:310`). **Pre-build probe: a granted template page must serve 200 from 9850.**
6. **🔴 The published PAGE URL is `/views/public/reports/{rel}` — not `/views/public/interactive/{view_id}`.** The interactive router has six routes and **no bare page route** (`live_view_interactive.py:1052-1444`); `/views/public/interactive/{view_id}` falls to the catch-all with `root_name="interactive"` → 404 at gate #3. The real page is a `.html` in the `reports` root: `create_view(root_name=REPORTS_ROOT_NAME, rel_path=rel, …)` (`live_view_qa.py:40, 656-663`). The grant cookie's `Path` follows the **page** (`_grant_cookie_path` = `/views/public/{root_name}/{rel_path}`, query-insensitive). **Asset URLs must be ABSOLUTE** (the document can be arbitrarily deep, and the cookie Path is depth-specific).
7. **🔴 `base-uri 'none'` conflicts with `<base href>`.** FIX = **all-absolute asset URLs** (a root-relative `deployUrl` prefix), **NO `<base>` element**, keep `base-uri 'none'`. Verify with one build; the fallback is `base-uri 'self'` plus an angular.json pin test. Treat `deployUrl` as unverified until that build lands.
8. **Four asset-lane closeouts (C5):** (1) the catch-all **does** emit `Cache-Control: private, max-age=60` via `_HARDENING_HEADERS` (`routers/live_views.py:156-159` — spot-checked) → the immutable header must **override** it (merge order needs a test); (2) `_raw_lane_csp_headers` returns `{}` for every non-`reports` root (`:202-203` — spot-checked) → `qa-app` assets get **no CSP at all** → set `Content-Security-Policy: default-src 'none'` explicitly; (3) ETag/Last-Modified/Range/206/HEAD hold for **MEDIA extensions only** (`services/live_views.py:363-385`; `routers/live_views.py:2278-2290`); `.js/.css/.woff2` go through `_fd_read` (`:2292`) + plain `Response` (`:2328-2337`) → **NO ETag** → a `no-cache` entry is a full download unless an ETag is added → **ADD the ETag on the non-media path**; (4) `woff2` is absent from `_EXT_TO_MIME` (`services/live_views.py:184-223`) → add `"woff2": "font/woff2"`.
9. **The write token is baked into the page at PUBLISH, not injected per request.** DB persistence is hash-only; publish writes `__TOKEN__` into the page file; serving substitutes only the nonce (`daemon/routers/live_views.py:374-376` — spot-checked; `daemon/tools/live_view_qa.py:685,694` render call, `:656-663` `create_view`; `live_view_interactive_service.py:577` hash-only `[council]`). ⇒ the SPA shell **is the baked published page**; token lifetime = publish → **re-publish**; rotation = re-publish (and the rotate-token path re-renders as a shell, `live_view_qa.py:1021`).
10. **Sanitization is CLIENT-SIDE today.** The server only `html.escape`s the markdown fallback; marked + DOMPurify arrive as CDN-SRI scripts (`daemon/services/live_view_qa_render.py` — the `<script … integrity=…>` tags, `:1486-1488`; CDN constants `daemon/services/live_views.py:1970-1980` — `MARKED_CDN_URL` / `MARKED_CDN_INTEGRITY` / `DOMPURIFY_CDN_URL` / `DOMPURIFY_CDN_INTEGRITY` `[council]`). v1's "already passed the server-side sanitizer" was **not buildable** without a new dependency. Under D2=K the detail pipeline is unchanged.
11. **`/state` already IS the bootstrap.** `read_state` returns view meta, questions (id/ordinal/text/answer_type/required/options/answer), counters, `can_commit`, `answer_set_hash`, `last_notified_*` (`live_view_interactive_service.py:1474-1552` `[council]`) ⇒ **no new endpoint is needed**; the six stay verbatim.
12. **Same-origin is security-superior to hybrid.** H would add CORS to a listener whose whole middleware stack is two middlewares (`daemon/standalone_public_app.py:597-602` — spot-checked), reopen the `Origin: null` class, and split a **host-only** grant cookie across hosts (`daemon/routers/live_views.py:2019-2045` `[council]`).
13. **The API is origin-unauthenticated BY DESIGN** — `_authorize` runs four checks only (service, token present, view known, token valid; `live_view_interactive.py:778-830` `[council]`); `_same_host_origin_check` has **one** callsite, `_public_post` gate #4 (`routers/live_views.py:3206` `[council]`). So **D1b changes nothing for the API** (v1 open item O1 → answered NO) — it is still mandatory for scheme trust and link minting.
14. **D1b's cost of getting it wrong is a hard outage.** With `external_base_url` unset/empty the sidecar derives no trusted host anchor, and the gate's tautology guard rejects **every** real Origin (`routers/live_views.py:1828-1835` — spot-checked) ⇒ **every passcode POST 403**. The wrapper builds the child env with `env -i` from an allow-list that **omits** `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL` (`scripts/systemd/ensemble-views:137-156`), and `UNIT_OWNED_ENV_NAMES` omits it too (`:169-175` — spot-checked).
15. **The correct D1b shape is the `trusted_front` precedent, not the bind-key one:** env wins, yaml stays the SHARED DEFAULT, resolved-then-injected (`daemon/config.py:11198-11251` — spot-checked, incl. the pop+inject at `:11245-11246`). The bind-key shape (`:11155-11196`) is env-only and would strip the **main's** `www`.
16. **Angular needs `'self'` and a nonce-clean build.** `@angular/build`'s `optimization.styles.inlineCritical` defaults to **true** (emits an inline `<style>` blocked by nonce-only `style-src` → must set `optimization.styles.inlineCritical: false`); the stock index pulls third-party fonts; mermaid-in-the-shell **cannot** coexist with nonce-only `style-src` (CSP3: a nonce voids `'unsafe-inline'` → black SVGs). `security.autoCsp` exists (hash-based, default false) — **do NOT enable** it alongside the nonce design. All three resolve to **D2=K** + `optimization.styles.inlineCritical: false` + self-hosted fonts. `[council]`
17. **Disk is ABOVE the shipping convention today:** re-measured 04:31:32Z → **29 GB available / 230 GB, 88 % used** — above the 12 GiB floor. (v1/v2 "8.1 GB" was the stale planner measurement; the gate is now a delivery-time re-check, not a blocker.) `stage.sh` has **no** disk check. The stage-tree close-gate census legs **currently refuse every candidate** → reclaim must not assume that lane clears it.
18. **Toolchain drift + honest downgrades:** host npm 11.21.3 vs pinned `npm@10.9.4` (`frontend/package.json:26` — spot-checked); `Makefile:203` runs `npm install` **today**; **`scripts/upgrade/_build_frontend.sh` EXISTS** (5526 B) and runs a **bare `npm run build`** (`:85`) — installs nothing → the `npm ci` switch belongs **there or in the Makefile**, not "precedent"; no CI exists `[digest]`. Also: the overlay tip `0daf8e62f` is **CSP-only — no modal exists** `[council]`, and board items `wi-d4cd7ddc` / `wi-49329403` remain **unread** `[digest]`.
19. **🔴 `FORWARDED_ALLOW_IPS` is unverified at deploy** (C10). Empty → uvicorn trusts nobody → `Secure` cookie attributes can be wrong behind the proxy (`standalone_mode.py:470-502`). Deploy-time gate: verify in the unit/env, record the inbound `Host`, **block promote if unset**.
20. **🔴 Token-at-rest trust boundary (C9).** The published page file (raw write token) sits in the **agent-writable `reports` root** — an agent with write access could inject XSS reading the token. This is the **existing** model, unchanged; the SPA does not widen it. **Keep assets off the `reports` root** and extend the same discipline to the shell. Reports-root write access is the trust boundary for token-at-rest.
21. **Shell vs template is selected by a content marker, not a column (D6=0).** The hook has no type information: every published view mints a row (`create_view`, `daemon/tools/live_view_qa.py:656-663`) and `_interactive_page_response` branches only on the root + a lookup hit (`daemon/routers/live_views.py:349-369`). The ruled discriminator is `<meta name="ensemble-view" content="spa-shell">` emitted by the shell renderer at publish, sniffed within the first 64 KiB; absent or sniff error → today's template CSP byte-for-byte (canonical spec: D3b (iv)). **R-MARKER** covers the forgery angle: a page author who can write the file can already inject scripts, so the marker changes *which CSP applies*, not *who can write*.

---

## 2. Summary table — rule here

| D-ID | Decision (one line) | Recommendation | Reversibility | Gate |
|---|---|---|---|---|
| **D1** | Topology, origin, and the shell/asset mechanism | **S — same-origin**; shell via the **existing post-gate hook** at the **page path** (`/views/public/reports/{rel}`); assets via a **daemon-injected read-only root** on the existing catch-all; **no new route, no StaticFiles** | Easy (drop the root registration + hook branch) | **Emperor** |
| **D1a** | Embed contract | **TL — top-level page only** (`frame-ancestors 'none'`) | Easy | **Emperor** |
| **D1b** | Per-process public origin | **CO, `trusted_front` shape** (env wins / yaml shared default; role-gated on the **env-resolved** role) **+ mandatory wrapper half** (verified absent) | Easy–moderate (+ host-side edit, not rollback-covered) | build lane prepares / **E6 operator** |
| **D2** | API surface | **K — six endpoints verbatim**, `/state` is the bootstrap, mermaid stays in the detail iframe | Easy | **E5** (Emperor) |
| **D3** | Auth model | **T — token-in-shell, corrected:** the shell **is** the published page with the token **baked at publish**; serve substitutes the nonce only; token-at-rest trust boundary named | Easy (re-publish rotates) | **Emperor** |
| **D3b** | CSP strategy | **N — nonce via `ngCspNonce`**, exact policy + COOP + nosniff + Referrer-Policy; `base-uri 'none'` + absolute asset URLs; C4/C5 closeouts | Easy | build (security pkg) |
| **D4** | Build home & shipping | **W — `frontend/projects/qa-app/`**, `outputPath` inside the already-copied `frontend/dist/frontend/browser/qa-app`; required-source guard only; absolute `deployUrl` | Easy | build lane |
| **D4b** | Mermaid | **V — vendored 12.1.0 stays in the detail doc**; the shell loads no mermaid under K; verify in the single Phase-4 probe (architect §3.8) | Easy | build lane |
| **D4c** | Reproducibility | `npm ci --prefer-offline` + corepack + keep `npm@10.9.4`; `.nvmrc` **v24** as build-lane default; npm-ci switch is **proposed**, not precedent | Easy | build lane |
| **D5** | Coexistence | **PUBLISH-TIME dual-serve** — views published during soak are SPA shells; legacy template views untouched; **no `?spa` query variant** (removed) | Trivial | **Emperor** (+ E1) |
| **D5a** | **NEW** — dual-serve vs the hash-only token | **(a) publish-time selection** — no serve-time token handling; C7 data consequence (new view_id/token; answers don't carry; old rows orphaned; never convert in-flight views) | Moderate (re-publish to change) | **Emperor** (+ front door) |
| **D6** | Data model | **0 — no schema change** | N/A | build lane |
| **D7** | The in-flight overlay fix | **T — stepping stone**, *correctly described*: CSP-only today, no modal | Easy | **Emperor** (+ E4) |
| **D7b** | Precondition | **Delivery-time re-check gate** — measure `df` before the npm build and before `stage.sh`; **NOT a blocking precondition today** (29 GB avail) | N/A | **E7** (Emperor) |
| **E1** | Canonical URL + discovery during soak | Template canonical; the variant is **not advertised** (and is no longer a query param) | Trivial | **Emperor** |
| **E2** | Soak-exit criteria + F-flip owner | Named criteria + owner (below); reworded: "N views **published as SPA shells** during soak" | Trivial | **Emperor** |
| **E3** | Retirement trigger + evidence bar | Named consumers + what must survive; plus C7 (new view id, answers restart, old rows orphaned) | N/A | **Emperor** |
| **E4** | Overlay **modal** follow-up | Commission it as a bounded lane, or drop it — **explicitly** | Trivial | **Emperor** |
| **E5** | D2 sharpened (K vs K+) | **K** | Easy | **Emperor** |
| **E6** | Accept the host-side unit/wrapper edit | **Accept**; operator applies outside the payload; promote **blocks** if absent | Not rollback-covered | **Emperor** |
| **E7** | Disk-reclaim owner + timing | Delivery-time re-check; operator-authorized reclaim if below floor | N/A | **Emperor** |
| **E8** | `?spa` param name | **MOOT / CLOSED** — the query variant is removed under D5a = publish-time selection; no param exists | N/A | — |
| **E9** | **R-ASSET-GATE** exemption vs H | **EX — two-part**: (1) register `qa-app` root on the sidecar only as `LiveViewsRootConfig(type="filesystem", path=…, allowed_extensions=[…])`; (2) root-keyed exemption branch in `_public_resolve` after reserved-name/shape checks and before gate #3 → `resolve_for_instance` + existing guards; typed misses → uniform 404; never reads cookies/session. **8-leg test contract** (below) | Moderate (remove the branch) | **Emperor** + front door |
| **E10** | D5a mechanism (a)/(b)/(c) | **(a) publish-time selection** | Moderate | **Emperor** + front door |

---

## 3. The decisions

### D1 — Topology, origin, and the mechanism

**Context.** Same-origin holds at the edge — one `PathPrefix /views/public` → `ensemble-views:9850` (`view-ensem-dev-httproute.yaml:1-37` — spot-checked). It does **not** hold at the app: no static lane, no SPA fallback `[digest]`, and the served set is an allow-list of 9 path strings (`daemon/standalone_public_app.py:515-526` — spot-checked). The v1 idea ("add a static lane + an SPA-fallback route") was reviewed and **replaced**: two mechanisms are forbidden and one is free.

**Options.**

| Label | What it is | Cost |
|---|---|---|
| **S (primary mechanism)** | **No new route.** (i) The shell is a **branch of the existing post-gate hook** `_interactive_page_response` (`routers/live_views.py:315-389`) at the **page path** `/views/public/reports/{rel}`. (ii) Assets come from a **daemon-injected READ-ONLY root** (`qa-app`) served by the **existing** catch-all, with `woff2` added to the closed MIME map and a per-root immutable `Cache-Control`. | Register one root + one hook branch + MIME entry + cache rule + one exemption (E9). **Zero new path strings** ⇒ the existing drift test and the existing order/equality tests stay untouched (order unchanged — no new route, no new path string). |
| **S′ (rejected half-measures)** | A sidecar-only route tuple, a `StaticFiles`/`app.mount`, or a route added to the **shared** router | A shared-router route reaches the **main** anonymously (`daemon/api.py:8445`) and REDs the **equality** assertion (`tests/unit/test_standalone_public_role.py:1203` — spot-checked). `StaticFiles` is a new mount with its own path semantics and its own CSP/cache story. **REJECT both.** |
| **H** | Hybrid: static host/CDN on `view.ensem.dev`, API cross-origin | CORS on a two-middleware public listener (`standalone_public_app.py:597-602` — spot-checked), `Origin: null` class reopened, host-only grant cookie split across hosts. **Fallback only** if review refuses **both** the read-only-root mechanism **and** an explicit test-contract change. |
| **M** | Main daemon serves the SPA | Main refuses `/views` under its SPA catch-all (`daemon/api.py:8471-8484` `[council]`). **Rejected.** |

**Trade-offs.**

| Axis | S (primary) | S′ | H | M |
|---|---|---|---|---|
| Complexity | **Lowest** — reuses the gate, the catch-all, the CSP builder, the copy block | M — new mount/route + new order/cache/CSP semantics | L — CORS + second deployable + second security review | L |
| Scalability | Fine — static read is the cheap path; single worker unchanged | Same | Best static scale, API still one sidecar worker | Poor |
| Maintainability | **Best** — one origin, one gate, one CSP builder, one copy block | Worse — two path mechanisms | Worst — two sources of truth for the shell | Worst |
| Risk | Low **with E9** (the gate would otherwise 404 every asset) | **High** (R-EQUALITY, R-ASSET-WRITABLE) | High (CORS + cookie split) | High |
| Cost | Low | Low but wrong | Medium | Low but wrong |

**Recommendation: S, with the no-new-route mechanism.**

- It is the only option that **adds no public path string**, so the EXISTING equality test (`:1203`), the drift test (`:1165-1178`) and the order test (`:1213-1240`) all stay green without amendment (order unchanged — no new route, no new path string) — the cheapest possible security review.
- It reuses the **existing gate** for the shell (passcode row → cookie → lockout → interstitial, then the post-gate hook), so no auth surface is widened.
- **R-ASSET-WRITABLE is structurally excluded**: the root is injected by the daemon at a payload path, the unit is `ProtectSystem=full` with only `data/` writable, and it is **never** the `reports` root (agent-writable, `.html`-only gate). The ruled mechanism: **`read_only: bool` on `LiveViewsRootConfig`** (`daemon/config.py:6127-6205`); the exemption is **REFUSED** unless `read_only` is set AND the path is exactly the release-payload `qa-app` dir — leg (viii).
- Three code closeouts are part of the ruling, not optional polish: `woff2` in `_EXT_TO_MIME` (`services/live_views.py:184-223`), a **per-root** immutable `Cache-Control` (the catch-all emits `private, max-age=60`, `routers/live_views.py:156-159` — merge order needs a test), and `nosniff` on asset responses.
- **Blocking dependency:** the asset root has no passcode rows ⇒ **E9 is required for this option to work at all**.
- **Mount order (UNCHANGED):** interactive router first, catch-all last (`standalone_public_app.py:607-618`); the E9 exemption lives **INSIDE** `_public_resolve` and adds **NO path string**; no `StaticFiles`/`app.mount`/shared-router route (R-EQUALITY `:1203`). **Phase-3 gate leg:** whole-daemon negative sweep — no `StaticFiles` / no `app.mount` anywhere under `daemon/`.

**Reversibility.** Easy — drop the root registration and the hook branch; the payload tree is inert without them.

**Default if silent.** **S** (H needs infra rulings the Emperor owns).

**Owner.** **Emperor**.

---

### D1a — Embed contract

**Context.** `view.ensem.dev` is a different site from `www`. The main FE iframes views with `sandbox="allow-scripts"` and **no** `allow-same-origin` (`frontend/src/app/components/live-view-dialog/live-view-dialog.component.html:69` — spot-checked); today's page ends `frame-ancestors 'none'` (`routers/live_views.py:311` — spot-checked).

**Options.** **TL** — top-level page only, `frame-ancestors 'none'` preserved (zero new surface; the main FE links out). **IF** — embedded in the admin dialog: requires `sandbox` `allow-same-origin`, `frame-ancestors` widened to `www`, a **cross-site** cookie analysis (the host-only `SameSite=Lax` grant cookie does not ride a third-party frame), and re-opening `Origin: null`.

**Trade-offs.** IF buys one click and costs four independent security relaxations on a public domain. Not close.

**Recommendation: TL.** Preserves the strongest single invariant of the surface; the Emperor's own framing is *"a smaller site, run on another domain"* — a site, not a widget. UX consequence accepted explicitly: from the admin FE, Q&A opens as a **top-level navigation**. IF, if ever wanted, is a **separate** security commission — never smuggled in.

**Reversibility.** Easy in the TL direction (widening later is one directive + one attribute); expensive in the reverse.

**Default if silent.** **TL.** **Owner.** **Emperor**.

---

### D1b — Per-process public origin

**Context.** Both processes share the installed `config.yaml`, whose `live_views` block lands as pydantic init kwargs that beat env (`daemon/config.py:11131` — spot-checked). Two carve-out precedents exist: bind keys — **env-only** (`:11155-11196`), and `trusted_front` — **env wins, yaml is the shared default**, resolved-then-injected (`:11198-11251`, pop+inject at `:11245-11246` — spot-checked). The wrapper execs `env -i "${CHILD_ENV[@]}"` from an allow-list that **omits** `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL` (`scripts/systemd/ensemble-views:137-156`), and `UNIT_OWNED_ENV_NAMES` omits it too (`:169-175` — spot-checked). A role-gated carve-out inside `load_config` must read the role env itself — the sidecar's `resolve_standalone_mode()` sees only `standalone_role_yaml`; the role+bind env reach the child (`ensemble-views:150-152`). The live yaml sets **no** `trusted_front` (anchor neutral today, `standalone_public_app.py:596-601,665-668`; `standalone_mode.py:773-780`). **Disambiguation (W-14):** `ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT` (bool knob, opposite ownership rule, already `.env`-carried, allow-listed) is **NOT** `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL` (the unit-owned env var that is the C6 half — absent from both wrapper lists today).

**Options.**

| Label | What it is | Cost |
|---|---|---|
| **CO (corrected shape)** | `trusted_front`-shaped resolution for `external_base_url`: **env wins, yaml stays the shared default**, value popped from the yaml block and the resolved value injected; **role-gated on the ENV-RESOLVED role** (`resolve_standalone_mode()`), never on the yaml-forgeable `config.live_views.standalone_role` field. **Plus the mandatory wrapper half:** allow-list `+` `UNIT_OWNED_ENV_NAMES` `+` unit `Environment=`. | A `config.py` resolution + role gate + tests; a wrapper allow-list line; a unit `Environment=` line applied **by the operator on the host**. |
| **AL** | Env allow-list only (and/or drop the yaml key) | **Fallback only — never the answer**: without the wrapper half the var never reaches the child; with the yaml key dropped the **main** loses `www`. Kept only as a stepping-stone sub-step of CO, never as the answer. |
| **CF** | A separate config file for the sidecar | New loader, new precedence, wrapper plumbing, drift between two files. No precedent. Rejected. |

**Trade-offs.**

| Axis | CO (corrected) | AL | CF |
|---|---|---|---|
| Complexity | M — one resolution + role gate + 2 wrapper lines + 1 unit line | Low code, **broken** | L |
| Scalability | Fine | Fine | Fine |
| Maintainability | **Best** — mirrors two existing reviewed patterns | Leaves the inversion trap armed | Worst — two sources of truth |
| Risk | Low — with the **probe set** as acceptance | **High**: empty trusted hosts ⇒ every passcode POST 403 (`routers/live_views.py:1828-1835`) | M |
| Cost | Low–M | Low but wrong | M |

**Recommendation: CO in the `trusted_front` shape, with the wrapper half treated as part of the decision, not an implementation detail.**

- Env-wins/yaml-default is the **only** shape that gives the sidecar `view.ensem.dev` while the main keeps `www` — the bind-key shape applies to both processes and would strip the main.
- **Role-gate on the env-resolved role**: yaml is copied wholesale into init kwargs and `standalone_role` is never popped, so a yaml line can forge the field; the resolver's env-only verdict is the safe gate.
- **Failure mode if the wrapper half is missing (verbatim):** `external_base_url=None` → `declared_front=None` → empty `_views_trusted_hosts` → the tautology guard rejects every Origin (`:1828-1835` — spot-checked) ⇒ **every passcode POST 403**. This is why the wrapper half is *mandatory* and why E6 exists.
- **Consumers and correct scope:** (1) `TrustedFrontSchemeMiddleware.declared_front` — scheme trust + `Secure` cookie; (2) views origin-gate leg (e)/vouch universe — `view.ensem.dev` must be anchored for passcode POSTs; (3) CSP `connect-src` declared origins — **low relevance under S** (`'self'` suffices); (4) link minting — otherwise links point at `www`, whose `/views` is refused; (5) auth audience absorb — **main-side only**; (6) boot tripwire — reporting only. **Drop the "cookie audience" consumer**: the grant cookie is **host-only** (`routers/live_views.py:2019-2045`), so the sidecar's origin does not enter cookie audience logic. `[council]`
- **Acceptance = observation on BOTH processes**, not inspection of config: (a) sidecar boot line names `external_base_url=https://view.ensem.dev` (`standalone_public_app.py:665-680`); (b) the **TEMPLATE** page CSP (`_interactive_csp_value`, `daemon/routers/live_views.py:259-303`) names `https://view.ensem.dev`; the shell CSP is `connect-src 'self'` (no declared origin); (c) passcode POST with `Origin: https://view.ensem.dev` → 303 and with `Origin: https://www.ensem.dev` → 403; (d) **no `Access-Control-*` header on any sidecar response**; (e) main regression probes unchanged — main still resolves `www` and its `view_link` host is `www`.
- **Not covered by rollback:** the wrapper/unit edit lives **outside** the release payload — a promote rollback does not un-edit it. That acceptance is **E6**.

**Reversibility.** Easy–moderate in code; the host-side edit is manual to undo (E6 names it).

**Default if silent.** **CO** (corrected shape). **Owner.** build lane prepares the diff; **operator applies** (E6).

---

### D2 — API surface

**Context.** Six endpoints: `state` (token), `answer` (token), `commit` (token), `notify` (token), `detail/{ordinal}` (anonymous, uniform 404), `embed/{ordinal}/{embed_index}` (anonymous, uniform 404) `[digest]`. `/state` already returns everything a bootstrap needs (`live_view_interactive_service.py:1474-1552` `[council]`). Detail renders through marked+DOMPurify **in the browser** (`live_view_qa_render.py` — the `<script … integrity=…>` tags, `:1486-1488`; CDN constants `services/live_views.py:1970-1980` `[council]`).

**Options.**

| Label | What it is | Cost |
|---|---|---|
| **K** | Six endpoints **verbatim**; no new endpoint; the SPA renders detail by **iframing the existing detail document** | Zero server change, zero new CSP surface, the detail pipeline (sanitizer of record = the browser's DOMPurify + server `html.escape`) is unchanged and already reviewed. |
| **K+** | Add JSON detail/bootstrap endpoint(s) | A second content path; the SPA becomes the sanitizer of record for dialog content (needs a **bundled, lockfile-pinned** DOMPurify + `script-src 'self'` + no `unsafe-eval`), and if mermaid renders in the shell it forces a CSP widening (`style-src-attr 'unsafe-inline'`). |
| **R** | Redesign | Re-opens token gating, hash dedup, commit/notify ordering, uniform 404 — all pinned. Rejected. |

**Trade-offs.** K+ was v1's pick on the assumption that "expandable + mermaid-in-detail" needed JSON. The architect found the opposite: mermaid **in the shell** is what breaks nonce-only `style-src` (CSP3: a nonce voids `'unsafe-inline'` → black SVGs). With mermaid in the **detail iframe**, the shell needs no JSON detail endpoint and no CSP widening. **R-MERMA-CSP** is resolved *by* choosing K.

**Recommendation: K — six endpoints verbatim.**

- `/state` **is** the bootstrap; a second endpoint would be a duplicate contract to keep in sync forever.
- The iframe detail path keeps the **existing** renderer, the **existing** DETAIL-document CSP — `_QA_DETAIL_CSP_TEMPLATE` (top-level) / `_QA_DETAIL_EMBED_CSP_TEMPLATE` (overlay/inline embed modes; `daemon/services/live_view_qa_render.py` — `_QA_DETAIL_CSP_TEMPLATE` `:1432` / `_QA_DETAIL_EMBED_CSP_TEMPLATE` `:1438`) — and the **existing** `sandbox="allow-scripts"` on the framing iframe. (`_EMBED_DOCUMENT_CSP`, `daemon/routers/live_view_interactive.py:245`, governs a DIFFERENT surface: the materialized-mockup bytes served by the `embed/{ordinal}/{embed_index}` route. v1's citation of it here was wrong; corrected in Phase 3, re-anchored to the definition line (F4) in round 2.) Nothing new to review, and the popup goal is met by a dialog wrapping that iframe.
- It removes the sanitizer-boundary argument entirely: sanitization stays where it is today (client-side DOMPurify in the detail doc + server `html.escape` on the fallback). **v1's "already passed the server-side sanitizer" sentence is withdrawn as not buildable.**
- If **K+** is ever ruled anyway, its full price is: `?format=json` raw markdown (a query param adds no allow-list string) **+** bundled lockfile-pinned DOMPurify **+** the boundary reworded to "SPA is sanitizer of record for dialog rendering" **+** a CSP widening if mermaid moves into the shell. That price is why K is recommended.
- `dompurify` presence in `frontend` deps is **UNKNOWN** and matters **only** under K+.

- **Real response envelopes (D2/K contract):** commit success = `committed_at` / `answer_set_hash` / `answers` (`live_view_interactive.py:1333-1334, :1381`); notify success = `{notified: true, …, job_id, …}`; dedup = `notified: false` + `reason` (`:1506-1516, :1601-1614`).

**Reversibility.** Easy — K+ is additive whenever it is wanted.

**Default if silent.** **K.** **Owner.** **Emperor (E5)** with the front door approving the (unchanged) boundary.

---

### D3 — Auth model

**Context.** The passcode gate mints a host-only `view_grant` cookie (`HttpOnly; Secure; SameSite=Lax`, Path = the exact **queryless** page path; `routers/live_views.py:1978-1995`, `:2019-2045` `[council]`). The API takes the write token from `X-View-Write-Token` or a JSON body field, verifies constant-time, `credentials: omit`, token never in a URL `[digest]`.

**Options.**

| Label | What it is | Cost |
|---|---|---|
| **T (corrected mechanism)** | The shell **is the published page**: the token is **baked into the page file at publish**; serving substitutes only `__CSP_NONCE__`. API stays token-header/body-only, `credentials: omit`; the passcode cookie gates the shell. | Shell `no-store`; token lifetime = publish → **re-publish** (rotation = re-publish). No per-request token injection exists to design around — and none is needed. |
| **C** | Cookie-session API (`credentials: include`) | Ambient credential for state-changing POSTs on a public origin → new CSRF surface. Rejected. |

**Trade-offs.** C trades a bearer token for an ambient credential on a public domain. T costs a `no-store` shell — which is required anyway (a cached shell would replay a write token to another visitor).

**Recommendation: T, stated correctly.**

- **Withdraw every "the per-request shell injects the token" phrase** (v1 carried it in three places). The truth is: DB hash-only, token baked at publish (`daemon/tools/live_view_qa.py:685,694` `[council]`), serve substitutes only the nonce (`:374-376` — spot-checked).
- Preserves: token never in a URL, `credentials: omit`, constant-time verify, no CSRF token-riding, `Origin: null` immunity on the API.
- **Token lifetime is a publish-scoped secret.** Rotation = re-publish. Passcode rotation only re-interstitials; it does not refresh the token.
- **Token-at-rest trust boundary (C9):** the published page file (raw write token) sits in the **agent-writable `reports` root** — an agent with write access could inject XSS reading the token. This is the **existing** model, unchanged; the SPA does not widen it. Keep assets off the `reports` root and extend the same discipline to the shell. Reports-root write access is the trust boundary for token-at-rest.
- **New consequence to accept (D5a):** a template-published view (i.e. **every existing view**) has the raw token **only inside its published file**. Serving SPA shell bytes for such a view therefore requires a token decision — that is D5a, and it is why D5's dual-serve cannot be "free".
- **Which CSP applies is decided by the shell marker** (canonical spec: D3b (iv)): the hook sniffs the first 64 KiB for `<meta name="ensemble-view" content="spa-shell">`; present → `_shell_csp_value`; absent or sniff error → today's template CSP byte-for-byte.
- Hardening named by the council and adopted here: reject non-JSON content types on the three POSTs (a `text/plain` body cannot set `application/json`, and a forged JSON body still cannot read the token). **Note:** this hardening is **not currently enforced** (`live_view_interactive.py:432-450`) — it is a recommended addition, carried in §6.

**Reversibility.** Easy (re-publish returns the token to a new file; the cookie model is untouched).

**Default if silent.** **T.** **Owner.** **Emperor** (auth on a public surface).

---

### D3b — CSP for the Angular shell

**Context.** Today's interactive page: `default-src 'none'; script-src 'nonce-N'; style-src 'nonce-N'; connect-src 'self' [+declared]; form-action 'none'; base-uri 'none'; frame-ancestors 'none'` (`routers/live_views.py:304-312` — spot-checked), served with `no-store` and `_HARDENING_HEADERS` (`:377-389`). Angular's nonce mechanism is `ngCspNonce` on the root element with a server-side placeholder — the same substitution the daemon already performs `[council]`.

**Options.** **N** — nonce via `ngCspNonce="__CSP_NONCE__"` (per-request shell; no `unsafe-inline`, no `'strict-dynamic'` — it would void `'self'`). **U** — `style-src 'unsafe-inline'` to allow a static/cacheable shell.

**Trade-offs.** U buys a cacheability that D3 already forbids (`no-store`, token-bearing shell) and weakens the policy for nothing. N costs `optimization.styles.inlineCritical: false` + self-hosted fonts.

**Recommendation: N, with this exact policy set (the security package's wording):**

**(i) Shell** (`Cache-Control: no-store`):
`default-src 'none'; script-src 'self' 'nonce-N'; style-src 'self' 'nonce-N'; img-src 'self' data:; font-src 'self' data:; connect-src 'self'; frame-src 'self'; worker-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`
**plus** `Cross-Origin-Opener-Policy: same-origin`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`.

**`script-src 'self'` precondition = R-SEED-ROOTS** (security-package precondition of D3b, §6): `'self'` admits any same-origin script — the premise "only our bundle is same-origin" is FALSE at base; the real invariant is gate-based (no tool mints a passcode row that grants ANONYMOUS access outside `reports`; `view_link` mints passcode-gated rows for any registered non-reserved root (by-design public sharing), and the anonymous **FILE lane** — the `/views/public/{root}/{rel}` catch-all — for non-`reports` paths is a uniform 404 (leg (x)); `board_link`'s reserved `board` pseudo-root mint is likewise by-design (own gate, never a file lane); the only exempt non-`reports` ROOT on that file lane is the read-only E9 `qa-app` root. **Carve-out named explicitly (S4, round 2):** the vendored mermaid asset alias `/views/public/assets/mermaid/mermaid.min.js` is anonymous script-MIME OUTSIDE both `reports` and `qa-app` — it is a DEDICATED ROUTE, not a file-lane path: immutable, hash-pinned vendored bundle served by its own handler, so the file-lane invariant does not govern it and it is not a `'self'` widening), pinned by legs (x)(y)(z) (Phase-3 gate). See §6 R-SEED-ROOTS.

**(ii) Hashed assets + the stable entry:** `Cache-Control: public, max-age=31536000, immutable` + `X-Content-Type-Options: nosniff` + `Content-Security-Policy: default-src 'none'`; anonymous, no cookie; read-only root only; never `.html`; `woff2` in the MIME map (C5.4); `Cache-Control` must **override** the `private, max-age=60` in `_HARDENING_HEADERS` (C5.1); `default-src 'none'` must be set explicitly because `_raw_lane_csp_headers` returns `{}` for non-`reports` roots (C5.2); **ADD an ETag on the non-media path** because `.js/.css/.woff2` go through `_fd_read` + plain `Response` with no ETag today (C5.3).

**(iii) Detail iframe:** the detail DOCUMENT's own CSP, unchanged — `_QA_DETAIL_EMBED_CSP_TEMPLATE` for the embed modes (the shared detail directive set with `frame-ancestors 'none'` → `'self'`; `daemon/services/live_view_qa_render.py` — `_QA_DETAIL_EMBED_CSP_TEMPLATE` `:1438`) + the `sandbox="allow-scripts"` IFRAME ATTRIBUTE our markup carries. (`_EMBED_DOCUMENT_CSP`, `live_view_interactive.py:245`, is the EMBED route's CSP for the materialized MOCKUP bytes — no `frame-ancestors`, the recorded C5 fallback; the opaque-PARENT mechanism is recorded on that constant, Phase 3; anchor re-checked F4, round 2.)

**(iv) CANONICAL DISCRIMINATOR SPEC (shell vs template, D6=0) — the SHELL MARKER.** *Verified fact:* `_interactive_page_response` (`daemon/routers/live_views.py:315-389`) branches **only** on `root_name == _REPORTS_ROOT` + `find_view_by_path` (`:349-369`) and always applies `_interactive_csp_value` (`:383-385`) after the nonce substitution (`:374-376`); every published view mints a row (`create_view`, `daemon/tools/live_view_qa.py:656-663`); **D6=0 adds no type column**.
- **Discriminator** = a content marker emitted by the **SHELL RENDERER at publish**: `<meta name="ensemble-view" content="spa-shell">` in `<head>` **before any `<script>`**. The template renderer emits none. The `<head>`/before-`<script>` placement is a **publish-side renderer contract**; the serve-side check is content-level within the first 64 KiB — **no `<head>` containment check (ACCEPTED**; a marker beyond 64 KiB is a miss → template branch, fail-closed).
- **Hook:** on a hit, sniff `file_bytes` for the **exact** marker within the **FIRST 64 KiB**. Present → **shell branch**: nonce substitution (`__CSP_NONCE__` → `ngCspNonce`), **NEW builder** `_shell_csp_value(nonce)` = the policy in (i), headers `no-store` + `Cross-Origin-Opener-Policy: same-origin` + `nosniff` + `Referrer-Policy: no-referrer`. Absent → **template branch** = today **byte-for-byte** (`_interactive_csp_value` + `_HARDENING_HEADERS` + `no-store`; **no `'self'` in script-src**). **Sniff error → template (fail-closed).**
- **Alternatives (rejected):** a filename convention (changes the page URL + the grant-cookie Path); reopening D6≠0 with a type column (rejected by D6=0 — fallback only if the marker proves insufficient).
- **Test pair:** (t1) template never matches; (t2) shell always matches (`script-src 'self' 'nonce-N'`); (t3) sniff bounded to 64 KiB; the marker sits in `<head>` at publish (renderer contract) — the serve-side sniff is content-level, no `<head>` containment check (ACCEPTED); (t4) a raising lookup → today's posture; (t5) the **'SPA unavailable' notice** carries HTTP 200 + `Cache-Control: no-store` + `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'` (static HTML — no scripts, no inline style attributes ⇒ no nonce and no `'unsafe-inline'`) + `X-Content-Type-Options: nosniff` + `Referrer-Policy: no-referrer` (architect §3.6).
- **Threat sentence:** `'self'` is **structurally required** (lazy chunks) and is safe **NOT** because "no agent-writable root serves a script MIME" — that precondition is **FALSE at base**: the seed roots `planning` (`daemon/config.py` `_seed_phase1_roots`) and `designer-artifact` (same seeder) carry `allowed_extensions=None` = no gate (`config.py:6184-6191`; `services/live_views.py:1349-1355`) and `.js` → `application/javascript` (`services/live_views.py:188`). The real invariant: no tool mints a passcode row that grants ANONYMOUS access outside `reports`; `view_link` mints passcode-gated rows for any registered non-reserved root (by-design public sharing), and the anonymous **FILE lane** (the `/views/public/{root}/{rel}` catch-all, gate #3, `routers/live_views.py`) for non-`reports` paths is a **uniform 404** (leg (x)); `board_link`'s reserved `board` pseudo-root mint is likewise by-design (own gate, never a file lane) (the `passcode_service.mint` call in `daemon/tools/live_view_qa.py`, the `daemon/tools/view_write.py` pair, `tools/live_views.py` view_link; `tools/board_link.py` board_link); `reports` is html-only (`api.py:486`); the only exempt non-`reports` root on that lane is the E9-exempt `qa-app` root. **Carve-out named explicitly (S4, round 2):** the vendored mermaid asset alias `/views/public/assets/mermaid/mermaid.min.js` IS anonymous script-MIME outside both — it is a DEDICATED ROUTE (immutable, hash-pinned vendored bundle, own handler), never a file-lane path, so the file-lane invariant does not govern it and it is not a `'self'` widening. Pinning legs (Phase-3 gate, **security-package precondition of D3b**): **(x)** agent-planted `.js` under `planning`/`designer-artifact` is not fetchable anonymously (via the file lane); **(y)** the mint-caller census pins the corrected invariant (no tool mints a passcode row that grants ANONYMOUS access outside `reports`; `view_link` mints passcode-gated rows for any registered non-reserved root (by-design public sharing), and the anonymous lane for non-`reports` paths is a uniform 404 (leg (x)); `board_link`'s reserved `board` pseudo-root mint is likewise by-design (own gate, never a file lane)); **(z)** the operator-session bypass (the `resolve_views_session` seam, `routers/live_views.py`) must not serve script-MIME files from non-`reports` roots on the sidecar origin (verify the session cookie is host-only / the sidecar lifespan does not wire the session verifier; else refuse script MIME outside `reports`). **"D3b is not weaker for the shell than the template CSP is for a template, provided no script-MIME FILE is anonymously fetchable on the anonymous file lane (`/views/public/{root}/{rel}`) outside `reports` and the E9-exempt `qa-app` root — the vendored mermaid alias (dedicated route, outside the file lane) being the one deliberate carve-out — which legs (x)/(y)/(z) pin."**
- **Rotate-token:** `_rewrite_published_page` (`live_view_qa.py:355,359`; rotate `:1021`) re-renders with the **SAME renderer the page was published with** (marker present → shell renderer, **NEW token baked**), **SAME view_id + rel path**. **Post template-renderer retirement (Phase 9, W3-B1 ruling):** only shell pages reach this path — legacy template views are **frozen for rotation** (rotation = re-publish as a shell, which converts — C7).

Build constraints that follow: **`optimization.styles.inlineCritical: false`** (default is true), **self-hosted fonts**, no `'strict-dynamic'`, absolute asset URLs (no `<base>`), `base-uri 'none'` (C4).

**Corrections folded in:** `frame-src 'self'` is **mandatory** under K (v1's shell policy omitted it; the sibling plan's draft had it only via R9). `connect-src` collapses to `'self'` — the declared-origin widening is redundant under S. And **no nonced mermaid script tag exists**: under K the shell loads no mermaid at all (v1 contradicted itself at `D3b`/`D4b`). `_HARDENING_HEADERS` is reused (`:382`, `:2333`) — confirm it carries `nosniff` at build (not re-read this pass, O18).

**Reversibility.** Easy (policy string).

**Default if silent.** **N** with the policy above. **Owner.** build lane (security package).

---

### D4 — Build home and shipping

**Context.** One Angular workspace (`frontend/`), `@angular/build ^21.2.5` (`frontend/package.json:64` — spot-checked), house-default budgets 1 MB warn / 6 MB error and `outputHashing: all` (`frontend/angular.json:64-76` — spot-checked). **The qa-app budget is deliberately TIGHTER than the house defaults:** 400 kB initial warn / 1 MB initial error (vs the house 1 MB/6 MB) plus 8/24 kB per component style, because the Q&A app is a single small shell with no code editor, no charts, and no mermaid in the shell. (The architect's pre-ruling figure of 500 kB/2 MB is **superseded** by 400 kB/1 MB.)

**Options.** **W** — `frontend/projects/qa-app/` (workspace `newProjectRoot`), one lockfile, one toolchain. **Q** — separate top-level `qa-app/` with its own lockfile.

**Trade-offs.** Q duplicates an install and a version policy in a repo that already has npm drift; W's only cost is a second build target in the same workspace.

**Recommendation: W.**

- **Layout:** `frontend/projects/qa-app/` (`newProjectRoot` in `frontend/angular.json:8`), not `frontend/qa-app/`.
- **Shipping — zero `stage.sh` copy-line change:** set `outputPath` **inside** `frontend/dist/frontend/browser/qa-app` so the **existing** FE copy block (`stage.sh:664-665`) carries it. Add **only** a required-source guard (the exit-78 family, `stage.sh:356-380`): guard target = the qa-app output html (`index.html` under qa-app's `outputPath`; canonical relative path pinned by one Phase-4 build check — likely `browser/index.html`; UNKNOWN until verified). `deleteOutputPath` defaults to true and the qa-app `outputPath` sits UNDER the frontend project's output tree (parent/child paths — not a shared outputPath), so a clean of the parent can delete the qa-app output → the guard keys on the qa-app output's own html. **Drop the tree-hash leg** (v1's proposal): the FE tree already rides the existing provenance/integrity loop (`stage.sh:372-391`) — a second hash over the same bytes is duplicated machinery.
- **Angular entry:** `deployUrl: "/views/public/qa-app/"` (absolute prefix, **no `baseHref` key** — `<base>` is blocked by `base-uri 'none'`, so chunks must resolve from absolute URLs), **no client router** (a single shell; hash fragments never reach the server), `outputHashing: all`, budgets **400 kB warn / 1 MB error** initial and **8/24 kB** per component style. **Phase-4 C4 pin test:** NO `<base>` element emitted; all chunk URLs resolve under `/views/public/qa-app/`.
- **Runtime discovery:** `<BASE_DIR>/frontend/dist/frontend/browser/qa-app/` (`daemon/api.py:183-188` `[council]`); the root is registered in the sidecar lifespan **before** the `LiveViewsService` is constructed (`standalone_public_lifespan.py:310`); cwd = install root.
- **Bundle-missing behaviour:** a shell-published view whose bundle is missing serves a **static 'SPA unavailable' notice + loud boot log** — **never the template renderer** (its token is not recoverable at serve under D5a = publish-time selection, since the raw token exists only in the shell bytes and the DB is hash-only; re-rendering the template would require the REJECTED (b) serve-time extraction); a boot-time bundle check emits the log. Under a future **F**, boot refusal.
- **Optional hardening:** consider Angular `subresourceIntegrity` for the entry script (only if the build supports it cleanly).

**Reversibility.** Easy — delete the project dir + its `angular.json` entry.

**Default if silent.** **W** as above. **Owner.** build lane.

---

### D4b — Mermaid

**Context.** Vendored mermaid **12.1.0** is served by the sidecar and used by the **detail document**; the main FE separately depends on `^11.4.0` (`frontend/package.json` `[digest]`, global script at `frontend/angular.json:58-60` — spot-checked). Under **D2=K** the shell loads **no** mermaid; the detail document keeps its renderer.

**Options.** **V** — vendored 12.1.0 stays the detail doc's renderer (unchanged); the shell loads nothing. **B** — bundle mermaid into the SPA (only meaningful if the shell renders diagrams, i.e. under K+ or a future move of detail into the shell).

**Trade-offs under K.** The axis mostly dissolves: V is not a *choice* so much as an accurate description of the recommended architecture. B becomes relevant only with a ruled K+ or a shell-rendered diagram, and then it must reconcile two majors on one origin and re-cut budgets.

**Recommendation: V — confirmed, and under K it is "no change to the detail doc".**

- One mermaid version on the origin for the surface that renders diagrams.
- No bundle weight against a 400 kB/1 MB budget, no ELK worker story, no `'unsafe-eval'` question (`worker-src 'none'` stays honest: ELK is unsupported and unused).
- Mermaid **12.1.0** must be verified to run under the strict policy (it lives in the detail doc, not the shell) — **verify in the single Phase-4 probe (build-time; architect §3.8)**, when the detail doc is exercised end-to-end; under K the detail doc is unchanged, so this is a confirmation, not a build task.
- If K+ is ever ruled, B returns as a **lazy bundled chunk** with a budget re-cut — as a separate ruling, not as a hedge.

**Reversibility.** Easy. **Default if silent.** **V.** **Owner.** build lane.

---

### D4c — Reproducibility

**Context.** Pin `npm@10.9.4` (`frontend/package.json:26` — spot-checked); host npm 11.21.3, node v24.23.0 `[measured 01:30Z, digest]`; `Makefile:203` runs `npm install` **today**; `scripts/upgrade/_build_frontend.sh` exists (5526 B) and runs a **bare `npm run build`** (`:85`) — installs nothing; `~/.npm` 1.7 GB; **no CI**.

**Recommendation (build-lane default, one shape):**

- **`npm ci --prefer-offline`** from the committed v3 lockfile — and note honestly that switching `Makefile:203` from `npm install` to `npm ci` is a **proposed change, not established precedent**. The switch must land **there or in `_build_frontend.sh`** (the script that actually runs the build).
- **`corepack enable`** and keep `packageManager: npm@10.9.4` — honour the pin rather than silently running 11.21.3. (Raising the pin is a separate, deliberate change.)
- **`.nvmrc` → `v24` major pinned; exact version recorded at build-lane start** — the host has only v24.x installed and the main FE builds on it (`[measured]`); the lockfile's `@angular/build` 21.2.6 engines require `^20.19.0 || ^22.12.0 || >=24.0.0` ⇒ **v24 satisfies**. The v22 proposal is adopted **only** if `engines` force it post-`npm ci`.
- Build on the build host, **ship the built bundle** — the install host must never need node.

**Reversibility.** Easy. **Default if silent.** The shape above. **Owner.** build lane.

---

### D5 — Coexistence with today's page

**Context.** Today's page lives at `/views/public/reports/{rel}` (decided, C3) and the grant cookie's `Path` is that **exact queryless** path (`routers/live_views.py:1978-1995`, RFC 6265 path-matching ignores the query `[council]`).

**Options.**

| Label | What it is | Cost |
|---|---|---|
| **U (reworded)** | **PUBLISH-TIME dual-serve:** views published during soak are SPA shells; legacy template-published views are untouched. `_interactive_page_response` picks SPA shell bytes vs today's template bytes; **the template hit is byte-for-byte today's output**; the shell gets its own CSP variant + `no-store`; the cookie `Path` is unchanged. **There is NO `?spa` query variant** (removed — meaningless under D5a = publish-time selection). | One branch in the existing hook; nothing taken away; the gate is untouched (both variants are post-gate). |
| **F** | **Publish-side DEFAULT switch** of the renderer selector: the default at publish changes from `template` to `shell`; legacy published views are **never converted** (C7) — they stay templates unless individually re-published. Retiring the **TEMPLATE** renderer deletes **ITS** baking only; the **SHELL** renderer keeps baking (D3=T). | A one-way door on flip-day; requires the SPA to be complete for every view at once; needs a new config key with its own per-process story later. **Not now** — this is the *deferred default flip*. |
| **V** | Per-view renderer column | Schema change (D6→+), migration, rollback analysis — for granularity the feature does not need. |

**Trade-offs.** U is the only option with **no irreversible step**; F is a better *end state* than U but a worse *migration*. Five-axis scoring put U first with **Risk** dominant `[council]`.

**Recommendation: U — publish-time dual-serve, NO query variant.**

**Canonical unified statement (caller's ruling, iteration 002, C-B3):** *"D5a = publish-time selection: an explicit renderer selector at publish (`template` | `shell`); DEFAULT during soak = `template`; the Phase-9 flip changes the default to `shell`; legacy published views are never converted (C7)."*

- **Wording correction (build-breaking in v1):** v1 said *"the SPA lives at its own URL"* — **deleted**. An alternative shell path fails **closed at two layers**: the cookie `Path` would not match, and `_public_resolve` requires a passcode row for that `(root, rel)` (`:2760-2765` — spot-checked) ⇒ uniform 404.
- The grant cookie survives the publish-time variant because the cookie Path is **depth-specific to the page**; hash fragments never reach the server.
- The template branch must return **today's bytes byte-for-byte** — that is the regression contract for this decision. **Byte-for-byte template regression = selector `template`, the default.** The branch is selected by the **shell marker** (canonical spec: D3b (iv)); no query param, no filename convention, no type column.
- **F is deferred, not rejected:** it is the default flip + template retirement taken later with evidence (E2/E3).
- **Coupled decision:** dual-serve is only honest once **D5a** says where the SPA view's token comes from.

**Reversibility.** Trivial — delete the branch.

**Default if silent.** **U** (+ D5a = publish-time selection). **Owner.** **Emperor** (E1).

---

### D5a (NEW) — Dual-serve vs the hash-only token  — flag **R-DUAL-TOKEN**

**Context.** A **template**-published view — which is **every existing view** — has the raw write token **only inside its published file**; the DB holds a hash (`live_view_interactive_service.py:577` `[council]`). Serving SPA shell bytes for such a view therefore requires producing a shell that carries a usable token.

**Options.**

| Label | What it is | Cost / consequence |
|---|---|---|
| **(a) Publish-time selection** | Legacy files stay templates; **new** views **publish** as SPA shells. No serve-time URL switch, **zero token handling at serve**. | Zero new secret path (the token is baked exactly as today). Cost: cannot retrofit existing views; converting an old view = **re-publish** it. |
| **(b) Serve-time extraction** | Extract the token from the published file into the shell bytes at serve time | Adds a serve-time secret-parse path + an explicit spec + tests; a parser bug is a token-handling bug on a public surface. **Rejected.** |
| **(c) Encrypted raw-token persistence** | Store an encrypted raw token to render a fresh shell | Needs a column ⇒ conflicts with **D6 = 0**; new secret-at-rest surface. **Rejected.** |
  > **Q1 RE-OPENED (S2, 2026-12-21):** option (b) is re-opened under R1's own proof clause ("prove that option safe with evidence") and **the leader RATIFIED Q1 = YES on 2026-12-21** (carried to the front door as a framed, non-blocking note; the Emperor may overrule). The rejection above is honoured, not ignored: the parse output is never trusted on its own — the extracted token must verify against that view row's stored sha256 hash (constant-time compare) after a by-id lookup and a path check, else the typed notice `legacy_view_unconvertible` serves. Cite BOTH this line (the Emperor-owned rejection of the UN-gated parser) and `:436` (the 2026-12-20 time-box that explicitly anticipates "the ruled lazy conversion"). The typed notice remains the fallback. Full design: S2-design.md D1 (§D8 Q1).

**Trade-offs.** (a) has **no new token path at all** and is the only option with zero new attack surface; its cost is a **re-publish** to convert a view. (b) buys retrofitting and pays with serve-time secret handling. (c) buys everything and pays with schema + a second token store.

**Recommendation: (a) publish-time selection.**

- Zero token handling at serve: the shell is baked exactly like today's page, so **D3's "unchanged in substance" stays literally true**.
- **Canonical unified statement (caller's ruling, iteration 002, C-B3):** *"D5a = publish-time selection: an explicit renderer selector at publish (`template` | `shell`); DEFAULT during soak = `template`; the Phase-9 flip changes the default to `shell`; legacy published views are never converted (C7)."* Legacy views stay templates unless individually re-published.
- It also makes **R-ASSET-PIN** tractable: a newly published shell can bake the *current* bundle's entry filenames at publish, and the promote-time story becomes "re-publish SPA views" rather than "rewrite served bytes".
- **C7 data consequence (binding):** re-publish always calls `create_view` (`live_view_qa.py:656`) → **NEW view_id and token** (`live_view_interactive_service.py:576-577`). Answers/commits are keyed by view_id and **do NOT carry over**; the old row stays ⇒ path lookup (`find_view_by_path`, `live_view_interactive_service.py:628-638`) returns an arbitrary one. Conversion = new view id, answers/history restart, old rows orphaned. **RULE: in-flight views are never converted.** This is stated in D5a and in E3 (retirement/evidence). **Post-Phase-9 freeze (E3, W3-B1):** legacy template views have no token-rotation path; rotation = re-publish as a shell (conversion).
  ⚠️ SUPERSEDED by R4 (S2, 2026-12-21): the clause **"in-flight views are never converted"** is overridden. The idle gate may delay PERSISTING, never RENDERING; no session is cancelled and no pending/committed answer set is touched (S2-design.md D5, §D8 B-D2). The old clause remains TRUE of the PUBLISH-time re-publish path (a re-publish mints a new view id and orphans answers — the C7 consequence above).
- (c) is excluded by D6 = 0 unless the Emperor reopens the schema.

- **`?spa` is meaningless under (a)** and is removed (E8 moot/closed).
- **Shell identification = the shell marker** (canonical spec: D3b (iv)): the SPA renderer emits `<meta name="ensemble-view" content="spa-shell">` in `<head>`; the hook sniffs the first 64 KiB and picks `_shell_csp_value` vs the template CSP. This is what keeps **D6=0** honest while giving the hook a branch that is not a schema column.

**Reversibility.** Moderate — changing mechanism later means re-publishing views again.

**Default if silent.** **(a).** **Owner.** **Emperor** (mechanism) + **front door** (security).
  > Attribution note: the R4 supersede annotation above lands on the `:427` clause; this line is its "Owner: Emperor" attribution (the same ruling), so it is annotated too.
**SUPERSEDED 2026-12-20 (Emperor directive, see plan §7.3 note):** 'DEFAULT during soak = template' is no longer in force — the default is `shell` and `template` is refused for new publishes; the rest of D5a (legacy views never converted, in-flight views never converted) stands until the follow-up lands the ruled lazy conversion.
  ⚠️ SUPERSEDED by R4 (S2, 2026-12-21): the follow-up HAS landed — S2 implements the ruled lazy conversion (serve-time, hash-verified, no mint; the idle gate delays PERSISTING only, never RENDERING; no session is cancelled and no pending/committed answer set is touched — S2-design.md D1/D5, §D8 B-D2). The C7 consequence (a re-publish mints a new view id and orphans answers) remains TRUE of the publish-time path.

---

### D6 — Data model

**Context.** Seven tables (`live_view_interactive_views` at `models.py:64` — spot-checked, plus questions/answers/commits/question_details/view_notify_state/question_embeds `[digest]`); the six endpoints express every read/write the SPA needs.

**Recommendation: 0 — no schema change.** Nothing in D1–D5 needs a column: presentation moves to the client, data does not. `+` would be required only by **D5 = V** (`views.renderer`) or **D5a = (c)** (encrypted raw token) — both rejected. Keeping 0 preserves the no-migration/rollback-safety story for the ceremony.

**Reversibility.** N/A. **Default if silent.** **0.** **Owner.** build lane.

---

### D7 — The in-flight overlay fix

**Context — corrected.** Branch `sonic/qa-detail-overlay-inline` @ `0daf8e62f` is **CSP-only**: 2 files, one directive append (`frame-ancestors 'none'; frame-src 'self'`) plus its CSP test. **There is no in-page modal in that commit** `[council]`.

**Options.** **T** — stepping stone (cheap, revertible, lands a real CSP gain). **W** — withdraw.

**Recommendation: T — with the false benefit removed.**

- **The claim "(i) detail UX improves now" is withdrawn** — there is no modal, so no UX change ships with the branch. What ships is `frame-src 'self'`, which is **exactly the directive the SPA shell needs** (D3b), plus a validated CSP-test pattern.
- Under **D5 = U** the legacy template stays alive through soak, so the branch is not dead on SPA arrival.
- Bounds unchanged: template-local, no shared abstraction, one-line append — if it grows, stop and re-ask.
- The **modal** is a separate question and is now its own row: **E4 (commission or drop)**.

**Reversibility.** Easy. **Default if silent.** **T.** **Owner.** **Emperor** (+ E4).

---

### D7b — Disk precondition

**Context.** Re-measured 04:31:32Z → **29 GB available / 230 GB, 88 % used** — **above** the 12 GiB floor. `stage.sh` has **no** disk check. The stage-tree close-gate census legs **currently refuse every candidate** → reclaim must not assume that lane clears it.

**Recommendation: a delivery-time re-check gate — not a blocking precondition today.**

- **Gates exactly two things:** the **build** (`npm ci` + `ng build`) and the **stage** payload copy. It does not gate design or review.
- Measure `df` immediately before **both**; record the numbers in the build report.
- If the floor is missed at either point: operator-authorized reclaim (respecting the standing rules — no mutating git in a shared worktree, no live-shaped path deletions from a test-shaped guess), then re-check.
- Reclaim owner/timing = **E7**.

**Reversibility.** N/A. **Default if silent.** Re-check-first. **Owner.** **Emperor** (E7), build lane executes.

---

### E1–E10 — Emperor decisions the planner missed

**E1 — Canonical URL + discovery during soak.** *Proposal:* the **template URL is canonical** during soak; the `shell` selector is **not advertised** in the agent tool docs during soak — opt-in by explicit selection only. *Why:* it keeps the stable surface stable while the new renderer earns evidence, and it makes the soak a deliberate act. *If ruled otherwise* (SPA canonical early): the link tools and any published links must be re-pointed, and the soak loses its control group. *Reversibility:* trivial. *Default:* template canonical, unadvertised. **Owner: Emperor.**

**E2 — Soak-exit criteria + F-flip trigger owner.** *Proposed bar:* (i) ≥ N real views **published as SPA shells** during soak (N named by the Emperor — propose 3); (ii) fixed duration (propose 14 days); (iii) **zero** 4xx/5xx on `answer`/`commit`/`notify` attributable to the SPA path; (iv) **zero** CSP violations in the browser console for the shell; (v) the full passcode → grant → answer → commit → notify flow green from a published SPA view on a fresh browser profile. *Owner of the flip:* propose **planner-lane leader proposes / Emperor flips**; the flip itself is an `F` ruling (default flip + retirement start). *Reversibility:* trivial (the flag is a config value). *Default if silent:* soak continues; **no flip without a ruling**. **Owner: Emperor.**

**E3 — Retirement trigger + evidence bar.** *What retiring means:* delete `render_interactive_page` — the **TEMPLATE renderer's** baking only; the **SHELL** renderer keeps baking (D3=T). The **stub page file that publish must keep creating** survives, because the passcode row and the resolver target that file path; deleting it would break the gate for every view. (DELETE the generic step of removing publish-time token baking — only the template renderer's baking is removed; the shell renderer's baking is untouched.) *Consumers that must be updated:* production `_rewrite_published_page` and the publish path (`daemon/tools/live_view_qa.py:355,359,685,694`), plus tests (`tests/browser/serve_qa_fixture.py`, `tests/unit/routers/test_live_view_interactive_csp.py`, `tests/unit/services/test_live_view_qa_render.py`) `[council]`. *Must survive:* `render_qa_detail_document`, `_EMBED_DOCUMENT_CSP` + the embed endpoint, the markdown wrapper, `_interactive_page_response` + `_interactive_csp_value` (**they become the shell branch/builder**), `find_view_by_path`, the six endpoints. *C7 consequence to state at retirement:* a re-published view gets a new view_id and token; answers/commits do not carry over; old rows orphaned. **Token rotation after retirement (W3-B1 ruling, post-cap approver fix — ONE decision):** **legacy template views are FROZEN for token rotation** — `render_interactive_page` is deleted, and with it the template branch of `_rewrite_published_page` / `rotate_token`; the ONLY rotation path for a legacy template view is **re-publishing it as a shell**, which converts it (new view_id, answers restart — C7). **Gate condition:** the flip ceremony records the flip-day inventory of still-active legacy template views and accepts the freeze; shell rotation survives unchanged (same renderer, same view_id, NEW token baked). *Evidence bar (propose):* E2's criteria met **and** one full release cycle with the flipped default **and** zero rollback-triggering incidents. *Phase 9:* Gate = E3 evidence bar + the W3-B1 freeze precondition (flip-day legacy-template inventory recorded + freeze accepted); Owner = Emperor; Rollback = release rollback (code-only, D6=0) + selector default back to `template`. *Default if silent:* nothing retired. **Owner: Emperor.**
  > ✅ CONSUMERS CLOSED (S2, 2026-12-21): the retirement this paragraph planned is EXECUTED by S2. Note two corrections: (1) `_interactive_csp_value` is DELETED (not "the shell branch/builder" — the shell builder is `_shell_csp_value`); (2) `_rewrite_published_page` SURVIVES with only its shell arm, and the legacy rotation path is now a typed REFUSAL (`legacy_view_rotation_frozen`, `rotation_deferred_in_flight`, `rotation_target_unreadable`) rather than a freeze with re-publish as the only path. See S2-design.md D6.1–D6.3.
**E4 — Overlay modal follow-up.** The branch is **CSP-only**; there is no modal. *Options:* **(i) commission** a bounded follow-up lane that adds the in-page modal over the detail document (works on the template, reusable pattern knowledge, but retires with the template under F); **(ii) drop** it — the SPA's dialog is the popup. *Recommendation:* **commission it only if the SPA cycle slips past one release**; otherwise **drop** (a modal for a page scheduled to be replaced is spend without a durable return). Either way: **decide explicitly** so the sonic lane is not left in limbo. *Reversibility:* trivial. *Default if silent:* **T-branch lands as-is (CSP only); no modal work starts.** **Owner: Emperor.**

**E5 — D2 sharpened: K vs K+.** *Criterion:* does the shell render mermaid? **No** ⇒ **K** (nonce-only CSP survives, no `style-src-attr` widening, six endpoints verbatim, detail in the iframe). **Yes** ⇒ K+ **and** a CSP widening **and** a bundled pinned DOMPurify **and** the sanitizer-boundary rewrite. *Recommendation:* **K** (see D2). *If ruled K+:* D2's price list becomes the build's definition of done, and D4b must be re-ruled to B with a lazy chunk. **Owner: Emperor.**

**E6 — Accept the host-side CO change, and name the operator.** The wrapper `UNIT_OWNED_ENV_NAMES` + unit `Environment=` edit lives **outside** the release payload: a promote **rollback does not un-edit it**, and a re-install on a fresh host must reproduce it. *Verified absent today* (`scripts/systemd/ensemble-views:137-156` + `:169-175`). *Recommendation:* **accept**, and name the operator in the promote runbook (proposed: the same human operator who owns `systemctl --user` for `opendesign-daemon` — the precedent for a host-side env file on this host). *Failure if omitted:* every passcode POST 403 (D1b). *Reversibility:* manual. *Default if silent:* the build lane prepares the diff and **blocks the promote** rather than shipping without it. **Owner: Emperor.**

**E7 — Disk-reclaim owner + timing.** *Proposal:* the reclaim is **operator-authorized** and executed before the **build**, with a second `df` check before `stage.sh`; candidate targets are release-dir eviction / stage-tree reclaim per the standing housekeeping lane, never a live install path. *Note:* the stage-tree close-gate census legs currently **refuse every candidate** → the reclaim plan must not assume that lane clears it. *Default if silent:* no build until ≥ 12 GiB. **Owner: Emperor.**

**E8 — `?spa` param name.** **MOOT / CLOSED** — the query variant is removed under D5a = publish-time selection; no param exists. **Owner: — (no decision).**

**E9 (NEW, 🔴 R-ASSET-GATE) — exemption for the injected read-only asset root: EX vs H.** *The problem, verified:* `_public_resolve` gate #3 demands a passcode row for every `(root, rel)`; `row is None → _uniform_404` (`daemon/routers/live_views.py:2756-2765` — spot-checked). An injected `qa-app` root has **no rows** ⇒ **every asset 404s** ⇒ same-origin S is **non-functional as written**. *Options:* **EX** — a **two-part** mechanism: (1) **REGISTER `qa-app` as a sidecar-only root** — `LiveViewsRootConfig(type="filesystem", path=…, allowed_extensions=["js","css","woff2",…], read_only=True)` following the `inject_reports_live_view_root` precedent (`daemon/api.py:442-492`); **new field `read_only: bool = Field(default=False)` on the class (`daemon/config.py:6127-6205`)**; the exemption is **REFUSED** unless `read_only` is set **AND** the path is **EXACTLY** `<BASE_DIR>/frontend/dist/frontend/browser/qa-app`. (2) **add a ROOT-KEYED exemption branch in `_public_resolve` AFTER the reserved-name/shape checks and BEFORE gate #3** — calls `resolve_for_instance` with the existing guard chain (containment `:1333-1347`, extension allow-list `:1350-1355`, regular file, 32 MiB cap, closed MIME map); typed misses → uniform 404; **never reads cookies/session**. Why two-part: `get_row` is a plain SELECT with no synthesis (`services/view_passcode_service.py:637-649, :1456-1468` `[council]`) and "skip gates #3–#6 → resolve_for_instance" alone raises `RootNotFoundError` for any root not in `config.live_views.roots` (`services/live_views.py:1090-1092` — spot-checked). `RESERVED_ROOT_NAMES = {"public","board"}` (`services/live_views.py:151`) leaves `qa-app` legal. **Fall back to H** only if the review refuses the exemption; a dedicated gate-free route is **REJECTED** (new path string → violates D1=S).
*Trade-offs:* EX adds one branch to the most security-sensitive function in the file — so it must be **root-keyed** (not prefix-keyed), **read-only-asserted** (the ruled mechanism: `read_only: bool` on `LiveViewsRootConfig`; the exemption refuses unless set AND the path is exactly the payload dir — leg (viii)), and **pinned by a test that proves a writable root cannot obtain the exemption**. *The 8-leg test contract (write into the D1/E9 decision text):*

- (i) 200 for a `qa-app` asset with NO passcode row; `Content-Type` = JS MIME; `X-Content-Type-Options: nosniff`; `Cache-Control: … immutable`; `Content-Security-Policy: default-src 'none'`; **no `Set-Cookie`**
- (ii) `reports` or any non-exempt root with no row → byte-identical uniform 404
- (iii) `.html`/`.htm` or an extension outside the allow-list → 404
- (iv) `..` / encoded traversal / symlink escape → 404
- (v) a root whose allow-list contains `html` cannot obtain the exemption
- (vi) POST to the exempt root → uniform 404
- (vii) main app `/views/public/qa-app/x.js` → 404 (root exists on the sidecar only)
- (viii) a root without `read_only`, or any other path, cannot obtain the exemption → uniform 404 (closes R-ASSET-WRITABLE)

*Reversibility:* moderate (remove the branch). *Default if silent:* **EX** is prepared **but the promote blocks** if the "writable root cannot obtain it" test is not green. **Owner: Emperor** + front door.

**E10 — D5a mechanism (a)/(b)/(c).** See D5a. *Recommendation:* **(a) publish-time selection**. *Owner: Emperor* + front door.

**Not an Emperor decision:** **`.nvmrc` → v24** is a build-lane default (host-only-v24, main FE builds on it, lockfile engines satisfied); it returns to the Emperor only if `@angular/build` engines force v22 (D4c).

---

## 4. What the Emperor's choices change in the plan

| Ruling | Depends on it in `plan.md` |
|---|---|
| **D1 = S (no-new-route)** | The hook-branch phase, the read-only-root registration phase, the `woff2` + per-root-cache + `nosniff` + ETag closeout phase, and **E9** (two-part). There is **no** "add a route / mount StaticFiles" phase at all. **H** re-plans all of it and adds edge/CDN + CORS + a security re-review. |
| **D1a = TL** | **No FE change under TL** — the main FE links out / navigates at top level; nothing to re-cut. **IF** (not ruled) would add sandbox + `frame-ancestors` + cross-site cookie analysis. |
| **D1b = CO (trusted_front shape)** | The `config.py` resolution + env-resolved role gate + tests; the **wrapper allow-list + UNIT_OWNED + unit `Environment=`** half; the two-process probe set; **E6**. `AL`-only is **not** a viable plan (broken alone). |
| **D2 = K** | Deletes the JSON-endpoint phase and the sanitizer-boundary rewrite; the detail dialog **iframes** the existing doc. **K+** re-adds: `?format=json`, bundled DOMPurify, boundary rewrite, and a CSP widening — plus a D4b re-rule. |
| **D3 = T (baked)** | The publish path stays; the serve hook substitutes the nonce only; **no** token-injection phase exists. **D5a** decides what a converted view's shell carries; reports-root write access is the token-at-rest trust boundary (C9). |
| **D3b = N** | The `ngCspNonce` wiring phase, `optimization.styles.inlineCritical:false`, self-hosted fonts, absolute `deployUrl` (no `baseHref` key), and the three-policy header set + C4/C5 closeouts. **U** deletes the nonce wiring and weakens the policy. |
| **R-MARKER / shell discriminator** | The marker emission in the shell renderer, the 64 KiB sniff branch + `_shell_csp_value` builder in `_interactive_page_response`, and the t1–t5 test pair (canonical spec: D3b (iv)). |
| **D4 = W** | The `frontend/projects/qa-app/` scaffold, the `angular.json` project entry, `outputPath` inside the copied tree, the required-source guard. **Q** re-cuts it as a second workspace and splits D4c. |
| **D4b = V** | Nothing to build (detail doc unchanged); it constrains **K+** if ever ruled. |
| **D4c** | The build-command phase (`npm ci --prefer-offline`, corepack), `.nvmrc` (v24), and the **proposed** `npm ci` switch in `Makefile:203` / `_build_frontend.sh`. |
| **D5 = U** | The publish-time dual-serve branch + the **byte-for-byte template contract**. **F** collapses it into a flag + retirement (E2/E3) and needs the config key. **V** flips D6→+. |
| **D5a = publish-time selection** | The publish-time selection phase: new views publish as shells; conversion = re-publish (new view_id/token; answers restart; old rows orphaned; never convert in-flight views). **(b)** adds a serve-time extraction spec + tests. **(c)** adds a migration. |
| **D6 = 0** | The "no migration" statement in the promote section. |
| **D7 = T** | A coexistence note + the three bounds + **E4**'s explicit ruling. |
| **Rollback** | ONE consolidated rollback subsection lives in `plan.md` §10.1; **E6** (host-side edit is not un-done by rollback) and **D5a** (a converted view cannot be un-converted without losing answers) both reference it rather than restating rollback semantics. |
| **D7b + E7** | Gates the **build** and the **stage** legs only (not design/review); `df` before both. **NOT a blocking precondition today** (29 GB). |
| **E6** | The host-side wrapper/unit edit is **outside the release payload** — a promote rollback does not un-edit it; named operator in the runbook. |
| **E9 = EX** | A phase in the **security-critical** path: register the sidecar-only root + root-keyed exemption + the **8-leg test contract**. **This is the gate on D1 working at all.** |
| **Phase 6 (stage)** | Verification: `stage.sh` guard `:356-380` exit-78 + payload contains the qa-app html + staged boot smoke. |
| **Phase 7 (overlay)** | Verification: overlay CSP test green. |
| **C2 (R-SIDECAR-REPORTS)** | Replicate `inject_reports_live_view_root` in the sidecar lifespan **before** `LiveViewsService` construction (`standalone_public_lifespan.py:310`); plus the pre-build probe "a granted template page serves 200 from 9850". |
| **C3 (page URL)** | Every page/cookie/asset reference in the plan must use `/views/public/reports/{rel}`; asset URLs **absolute**. |
| **C9 / token-at-rest** | Reports-root write access is the trust boundary; keep assets off `reports`; extend the discipline to the shell. |
| **C10 / FORWARDED_ALLOW_IPS** | Deploy-time gate: verify in unit/env, record inbound `Host`, block promote if unset. |

**Phasing (hard deps):** `0 approval → {2,3,4,7}` (+ `5` only if K+ is ruled); `4 → 6` (the bundle must exist to copy); `1 → 6` (the disk floor gates the build leg — now a re-check); `6 → 8` (soak needs a promoted release); `{2,3} → 8` (+ `5` only if K+ is ruled); `8 → 9`. **Parallel after approval:** `{2 ∥ 3 ∥ 4 ∥ 7}` (+ `5` only if K+ is ruled; **5 deferred**; **2 and 3 are BUILD-parallel, but the Phase-3 VERIFICATION gate requires Phase 2 landed** — passcode POSTs need the trusted origin). **Critical path: approval → 4 (Angular app) → 1 (disk re-check) → 6 (stage) → ceremony → 8 (soak)**, with **3 a HARD dep of 8**. (Phase numbering follows `plan.md` §10.) **D7b `df` attaches to Phase 4 (before the npm build) AND Phase 6 (before `stage.sh`).**

**Security package (front-door approval) spans:** D1, D1a, D1b (+E6 host-side change), D2 = K, D3, D3b, D5 (+D5a), D7b, **E9 (R-ASSET-GATE exemption)**. Everything else is build-lane default.

---

## 4a. Reconciliation history → architect enrichment applied

v1's §4a described a **pre-reconciliation divergence** between this file and `plan.md` (AL/B/F vs CO/V/U). That table is **superseded**: the council reviewed both artifacts, and `plan.md` is being revised **from this same ruling set**, so there is no standing divergence to report.

| Axis | v1 `decisions.md` | v1 `plan.md` | Council resolution (**current pick**) |
|---|---|---|---|
| **D1 mechanism** | "add a static lane + SPA fallback route" | same shape | **No new route**: post-gate hook + injected read-only root on the existing catch-all; StaticFiles and shared-router routes **rejected** (R-EQUALITY) |
| **D1b** | CO (bind-key shape implied) | AL (allow-list + drop yaml key) | **CO in the `trusted_front` shape** + **mandatory wrapper half**; AL is broken alone; cookie-audience consumer dropped |
| **D2** | K+ | K+ | **K** — `/state` is the bootstrap; mermaid in the detail iframe; sanitizer is client-side today |
| **D3** | T with "per-request shell injects token" | T similar | **T with the token baked at publish** — the phrase is withdrawn everywhere |
| **D3b** | N (nonced mermaid script tag) | N (bundled mermaid in shell) | **N, exact policy**, `frame-src 'self'`, `worker-src 'none'`, `connect-src 'self'`; **shell loads no mermaid** |
| **D4b** | V | B | **V** — under K the shell renders no diagrams; the detail doc is unchanged |
| **D4 shipping** | explicit `stage.sh` line + tree-hash | new copy line | `outputPath` inside the already-copied tree + **required-source guard only**; **tree-hash dropped** |
| **D5** | U ("its own URL") | F | **U reworded** — same page path + query variant; the "own URL" wording is deleted as build-breaking; F deferred; **then v3: ?spa removed, publish-time dual-serve, E8 moot** |
| **D5a** | — (missing) | — (missing) | **NEW** — publish-time selection, because the token is hash-only in DB |
| **D7** | T ("(i) UX improves now") | T | **T** — tip is **CSP-only**; the UX claim is withdrawn; the modal is **E4** |
| **E1–E10** | — (missing) | — (missing) | **NEW** — the council's eight + the two planner flags (E9 = two-part) |

**Still-true caveat from v1, now narrower:** `plan.md`'s draft shell `connect-src` listed `www` (unneeded under S — dropped in the ruling), and its D5=F mechanism needed a new config key (unnecessary under U). Both are plan-side details the parallel revision absorbs; this file's §4 is the authority if they diverge.

---

## 5. Open items — not decisions

**Closed in this revision:** **O1** (origin gate) → **answered NO** — the API is origin-unauthenticated by design (`_authorize` runs four checks only; `_same_host_origin_check` has one callsite, `_public_post` gate #4); D1b changes nothing for the API. **O6** (grant-cookie path) → **answered** — Path is the exact **queryless** page path, so publish-time dual-serve keeps the cookie. **U2** (FileResponse ETag) → **restated**: media extensions only (`services/live_views.py:363-385`; `routers/live_views.py:2278-2290`); non-media (`.js/.css/.woff2`) go through `_fd_read` + plain `Response` with **no ETag** → add one. **U13** (shell URL shape) → **decided**: `/views/public/reports/{rel}`. **O19/R-ASSET-PIN** → **ruled**: stable unhashed entry + `no-cache` (ETag on non-media) + immutable hashed chunks.

| # | Item | Cheapest closure |
|---|---|---|
| O8 | **Mint-caller census** (moved from plan.md) | Code-reading task: read `passcode_service.mint` callers for exhaustiveness. CORRECTED invariant (leader ruling 2026-12-16, Option A): no tool mints a passcode row that grants ANONYMOUS access outside `reports`; `view_link` mints passcode-gated rows for any registered non-reserved root (by-design public sharing), and the anonymous lane for non-`reports` paths is a uniform 404 (leg (x)); `board_link`'s reserved `board` pseudo-root mint is likewise by-design (own gate, never a file lane). The 9-site census is pinned as a drift alarm (`tests/unit/tools/test_live_view_qa_mint_census.py`) — leg (y) of R-SEED-ROOTS. **Owner: build lane; HARD GATE (no promote without it)** |
| O9 | **Session-bypass reachability on the sidecar origin** (moved from plan.md) | Deploy check: `FORWARDED_ALLOW_IPS` / session-bypass reachability on the sidecar origin (pinning leg (z) of R-SEED-ROOTS). **Gate condition: leg (z) closes only with O9 verified before promote** |
| O4 | Which release first carried phase A | `CHANGELOG` has no v0.32.75/76 or ENSEMBLE-53 entry; list `releases/` + read each `manifest.json` at promote |
| O5 | Is `npm ci` green on this host today | One timeboxed `npm ci --prefer-offline` in a scratch copy at build phase; record resolved npm/node |
| O7 | Board items `wi-d4cd7ddc` / `wi-49329403` **unread** | BOARD access; fold in if they carry constraints |
| O10 | **Raw token persistence elsewhere** (any encrypted copy?) | Read `daemon/tools/live_view_qa.py:656-663` (`create_view`) + `:685,:694` (render) + the token-mint write path; determines whether D5a (c) is even closed by D6=0 |
| O11 | **Angular 21 nonce at runtime** + `optimization.styles.inlineCritical` interaction + `style-src-attr` browser floor | One build + one browser CSP check with the shell policy from D3b |
| O12 | `.nvmrc` engines question (v22 vs v24) | Read `@angular/build` `engines` after `npm ci`; v22 only if forced |
| O13 | `_build_frontend.sh` location | **Exists** at `scripts/upgrade/_build_frontend.sh` (5526 B; `:85` bare `npm run build`); `Makefile:203` is the known entry point |
| O14 | `security.autoCsp` availability (`@angular/build ^21.2.5`) | Exists (hash-based, default false) — **do NOT enable** alongside the nonce design |
| O15 | Edge `Host: view.ensem.dev` preservation | One curl through the edge; record the inbound `Host` the sidecar sees |
| O16 | Sidecar installed/running today | `GET /views/livez` on 9850 (direct LAN) |
| O17 | `dompurify` in `frontend` deps — **only matters under K+** | Read `frontend/package.json` if E5 flips to K+ |
| O18 | `_HARDENING_HEADERS` actually carries `nosniff` | Read the constant once (not re-read this pass) |
| O19 | **R-ASSET-PIN** — how the baked shell tracks the current release's hashed asset filenames | **Ruled: post-build stable-entry step** (copy hashed entry JS/CSS → `entry.js`/`entry.css`, rewrite the shell html to absolute URLs; chunks stay hashed/immutable; `entry.*` = `no-cache` + ETag; **build gate fails if absent**); verify entry-filename stability in Phase 3 |
| O20 | `view_passcode_service.get_row` — does it synthesize rows for exempt roots? | Read the function; if yes, **E9 collapses into a no-op** |
| O21 | **Rotate-token path** (`live_view_qa.py:1021`) + **operator-session bypass** (the `resolve_views_session` seam, `routers/live_views.py`) | Must be covered by D3/D5a + the E3 consumer list |
| O22 | **`FORWARDED_ALLOW_IPS`** deploy-time value | Verify in unit/env; record inbound `Host`; block promote if unset (C10) |
| O23 | **`inject_reports_live_view_root` replication** in the sidecar lifespan | Registration must precede `standalone_public_lifespan.py:310` (service construction); add the pre-build probe "a granted template page serves 200 from 9850" |
| OP2 | **The sidecar's data-dir parity RESIDUAL** — the sidecar cannot see the MAIN's environment, so the in-process check (`daemon/standalone_public_lifespan.py:110-143`, `_assert_data_dir_parity`) cannot detect "the main has the var, the unit does not forward it" | **RULING: DEFERRED** to the **operator deploy gate** — it is **NOT a production detector**: the production entry point (`daemon/__main__.py::_serve_public_surface` → `create_public_surface_app(config)`) passes NO `data_dir`, so both sides of the comparison derive from the SAME environment and the assert is a TAUTOLOGY there; it catches only an explicit-argument disagreement. **OWNER: operator (deploy gate).** **RESIDUAL (state it at every deploy): never set `ENSEMBLE_DATA_DIR` (or `DATA_DIR`) without forwarding it to the `ensemble-views` unit** — otherwise the two processes derive DIFFERENT `reports` roots and every published view 404s anonymously with NO error anywhere. Lands with the operator's wrapper/unit env edit (the leader's operator list), before any promote that relies on D1b. |

### Round-6 record — the message-lane door (RULED 2026-12-17)

**Status:** RULED + IMPLEMENTED (2026-12-17, lane `fix/sidecar-notify-message-lane`, worktree `/home/nea/ensemble-src-wt-sidecar-notify-fix`, branch off `92abbcae1`). The round-5 interim (A) — the typed `PublicSurfaceDeliveryUnavailable` refusal — is **SUPERSEDED by the door**, and remains the **fail-closed default** when no door is injected.

**The Emperor's ruling (verbatim intent):** *"The ensemble have user messages midturn/endturn queue injection feature … Sidecar notify -> craft their own queue -> keep using that ensemble feature."* ⇒ **reuse the EXISTING message-lane enqueue**. Escalated option **(C)** (a MAIN-side handoff) is **RULED OUT** — no new handoff; the sidecar crafts the rows itself. Escalated option **(B)** (queued-only acknowledgment) is **RULED OUT** — no queued-only acknowledgment.

**D9 — the door.** A new module `daemon/services/sidecar_message_lane.py` (`PublicSurfaceMessageLane.enqueue_creator_signal`, `:209`) calls the **SHARED** `InstanceMessagingService.enqueue_message_job` (`daemon/services/instance_messaging.py:3819` — the code path `job_continue` (`daemon/tools/job_queue.py:2404`) and the messages API (`daemon/routers/messages.py:795`) use) through a narrow manager-shaped facade (`_SidecarManagerFacade`, `:132`). The sidecar therefore writes **the same rows MAIN's notify writes** — MessageQueue + Task + JobItem with `JobItem.job_id == Task.work_id` (`_prepare_enqueued_message`, `daemon/services/instance_messaging.py:2931`) — so MAIN claims **and** finalizes them normally (the terminal transition keys on the Task row: `daemon/services/job_feedback_observer.py:874`, `:962-980`, `:1089`).

**What exactly is opened in the public-role fence — ONE thing.** The door is *creator-bound* (the `instance_id` comes from the view row — `_creator_fields`, `daemon/routers/live_view_interactive.py:671` — never from the request body), *origin-tagged* (only `live-view-interactive`, `sidecar_message_lane.py:83`; any other origin ⇒ typed refusal, zero rows), and *narrower than MAIN* on one point (below). The Task-less delegation path (the B1 defect) is **GONE**: without a door the shim raises the typed interim refusal and the queue service is never consulted (`daemon/standalone_public_lifespan.py` — the shim's `enqueue_message_job`). `BOARD_SERVICE_SHIM_ATTRIBUTE_SET` (`:957`) is **UNCHANGED** (the door is a private collaborator), **no route** and **no started service** is added (`PUBLIC_ALLOWLIST`, `daemon/standalone_public_app.py:100-113`) ⇒ **R-EQUALITY holds**.

**MAJOR-1 (2026-12-17 verify→fix 1) — the zero-row claim is corrected.** A
`ValueError` raised by the shared lane's `JobQueueService.enqueue`
(`daemon/services/job_queue_service.py:1573-1577`, `:1702-1705` — "Agent not
found" / "No system … queue found") fires **AFTER** the shared prelude has
already committed MessageQueue + Task
(`daemon/services/instance_messaging.py:3114`, `:3314-3346`, `:3384-3406`;
enqueue at `:4226-4251`). The door decides by **ROW REALITY**, not by the
exception alone: a pre-commit refusal (origin / missing creator / terminal /
superseded / non-resolving agent) ⇒ typed refusal, **ZERO rows**; a
post-commit failure ⇒ the Task is authoritative ⇒ the door emits the
queued-class signal (``creator_signal="queued"``, ``rows_committed=True``)
and the router stamps ``last_notified_hash``. A non-queued lane result is adjudicated by ROW REALITY, never by the
reason token: the deferred-pause marker (the Task was SKIPPED — no row)
rides ``refused:enqueue_failed`` and is **NEVER** reported as ``"queued"``;
a task_id refresh failure (the Task WAS committed) is queued-class
(``creator_signal="queued"``, ``rows_committed=True``) because the target
WILL be woken. Empty ``job_id`` ⇒ failure. The regression pins are
``TestTheDoorErrorBranches::test_the_door_refuses_a_non_resolving_agent_with_zero_rows``
and ``…::test_the_door_reports_queued_on_a_post_commit_failure``.

**The grep-pin + negative-control contract.** (i) *Static*: neither the door nor the sidecar modules reference `spawn_instance`, `job_type="task"`, `job_queue_mgmt_service`, `job_processor` or `worker_pool`. (ii) *Negative control A*: a wrong origin / a missing creator ⇒ typed refusal, **zero rows**. (iii) *Negative control B*: the public route set contains no other job-creating path; both signalling endpoints reach the queue **only** through the door. (iv) *Negative control C*: the shim exposes no generic enqueue. (v) The door module joins `NEW_STANDALONE_MODULES` so the AC13 static import ban + the runtime import-graph detector cover it.

**The trap correction (measured — the brief's wording was imprecise).** The claim-gate sibling belt (`daemon/services/job_queue_service.py:5209-5288`) allows **at most one ACTIVE message JobItem per instance**. So **ONE** stuck (Task-less) notify pins **ONE** `job_locks` slot **forever** *and* starves that creator (every further notify for it is DECLINED); the **five** `system_parallel_queue` slots (`concurrency_limit=5`, `daemon/services/job_queue_mgmt_service.py:65`) are exhausted by **five DISTINCT creators**, not by five notifies on one view. The claim primitive is `JobQueueService.start_job` (`:5030` → `JobRepository.start_job_atomic_with_lock`, `daemon/repositories/job_queue/repository.py:3922`); the slot claim is `LockRepository.try_acquire_slot` (`daemon/repositories/job_queue/lock_repository.py:222`, UNIQUE `(project_id, queue_id, lock_slot)`, `daemon/repositories/job_queue/models.py:502-511`).

**`consumed_mid_turn` is UNREACHABLE from this lane (and pinned).** Mid-turn consumption happens through the **RAM FIFO** — `daemon/manager.py:2015` (`_pending_injections` / `set_injection`), consumed by the agent node at the next LLM call (`daemon/graph.py:316`, `InjectionSlot`) — and that FIFO lives in the **MAIN's process**. The notify lane is **durable** (MessageQueue + Task + JobItem) on BOTH surfaces and delivers at the creator's **next turn start**; the mid-turn routes are MAIN's HTTP `/messages` RUNNING branch (`daemon/routers/messages.py:224-245`) and `job_inject` (`daemon/tools/job_queue.py:3623`). ⇒ the surface emits **`queued`** on success, and a unit pin asserts it **never** emits `consumed_mid_turn`.

**The cap (D10).** ≤ **5** notify-lane signals per **rolling** hour per view, **default-on**, config-named `ENSEMBLE_LIVE_VIEW_NOTIFY_ENABLED` / `_MAX_PER_HOUR` / `_WINDOW_SECONDS` (`daemon/config.py:6760` — the ENV-ONLY knob-section precedent). The ledger is **DERIVED, not new**: the count is taken from the durable notify-lane `job_queue_items` rows themselves — the rows whose `idempotency_key` carries the view-scoped prefix `qa-notify:{view_id}:` (`daemon/services/live_view_notify_cap.py:65` — `NOTIFY_IDEMPOTENCY_PREFIX`, `:117` — `count_notify_signals_in_window`) and whose `created_at` falls inside the window. **No new table, no schema change, no migration** (the fallback — a new table + its own `.sql` — was NOT needed). The three preconditions were verified: **(a)** `job_queue_items.created_at` is an ISO-8601 TEXT column (`daemon/repositories/job_queue/models.py:357`); **(b)** nothing prunes JobItems on a routine horizon — `hard_delete_terminal()` has **no production caller** (tests only) and the only hard deletes are the instance-tree / project deletions; **(c)** the `qa-notify:` prefix is produced by exactly **one module** (`daemon/routers/live_view_interactive.py`) at exactly **two call sites** — the `/notify` signal and the `/commit` auto-signal (both build the key at the `_enqueue_creator_job` call, and both are notify-lane signals for the same `view_id`) — so the count can never pick up an unrelated message job and two views can never share a budget. **Cost bound:** ≤3 small statements per accepted notify — the JobItem the lane writes anyway, one SELECT (safety ceiling 1000 rows — the count is then filtered in Python so it agrees with ``_parse_created_at``'s tolerant parser) and the window evaluation — **no extra table and no extra write**. When capped and the oldest counted signal is unknown (non-conforming rows), ``Retry-After = window_seconds``.

**The cap's REALIZED bound (disclosed, MIN-a).** The check→enqueue pair is
NOT atomic across processes: under a burst of concurrent notifies the
realized admission can exceed M (Probe B measured accepted=10 on a cap-5
with distinct hashes, collapsing to ≤5 + burst×clients via the idempotency
partial-unique index). The realized bound is therefore
``≤ M + (concurrent clients × burst)`` per view per window — a flood bound,
not a hard ceiling. A per-process lock would not fix it (the MAIN and the
sidecar are separate processes sharing the DB); a hard ceiling needs a
DB-level constraint, which is out of scope for this ruling. The honest
statement is: the cap bounds the *typical* flood and the realized worst
case is ``M + burst × clients``.

**The deferred-question-guard divergence (disclosed, MIN-g).** The facade
stubs ``_deferred_question_pause`` as a permanently empty set
(`sidecar_message_lane.py` — the `_SidecarManagerFacade._deferred_question_pause`
attribute), which DISABLES the shared lane's deferred-pause marker guard
(`instance_messaging.py:3255-3256 → :3309-3319`). On the MAIN the marker is
set by the in-graph pause choreography, which the sidecar never runs, so
the marker can never fire there — the guard is effectively a no-op on this
surface. Disclosed as a known divergence; no code change.

**The PAUSED-creator note (disclosed, MIN-h).** A PAUSED creator is not
refused: the door enqueues (the instance flips PAUSED→RUNNING via the
shared lane's auto-resume) and MAIN claims ACTIVE, holding a
``job_locks`` slot until resume — parity with MAIN. Five paused creators
can pin all five parallel-queue slots. Disclosed as a known divergence; no
code change.

**The supersession fail_closed posture (disclosed, MIN-f).** The sidecar
facade sets ``_settings_service = None``, so the supersession fence's
read-error posture is fail-OPEN (the default) — the sidecar inherits
fail-open and cannot opt into fail_closed. The fence's gate itself is
inherited (G1, zero rows on a superseded creator). Disclosed as a known
divergence.

**The terminal-refusal TOCTOU (disclosed, MIN-e).** The door's terminal
gate reads the creator row, then the shared prelude re-reads and flips it;
a creator finalizing in that gap could be revived by the prelude before
the door's refusal lands. The G1 supersession fence is the backstop; a
post-commit re-read + compensating terminalization is out of scope for
this ruling. Disclosed as a known race. **Ordering:** the **dedup short-circuit FIRST** (a repeat with the same `answer_set_hash` costs nothing and never burns budget) and the **cap SECOND** — a capped notify writes **NOTHING** and answers **429** with an honest body + `Retry-After`; a capped `/commit` keeps its durable answer-set commit and **skips** the signal (`creator_signal: "capped"`). **Both surfaces:** the interactive router is shared ⇒ the cap binds the MAIN and the sidecar alike — **a deliberate behaviour change on the MAIN's `/notify`** (kill-switch `enabled=false`).

**THE CAP'S SCOPE — a viewer-flood bound, not an agent-rate limit.** The cap counts the interactive **router's** two call sites (above). The agent-facing QA tool's `view_qa_notify` (`daemon/tools/live_view_qa.py`) enqueues with the **same** origin string (`live-view-interactive`) but carries **no** `qa-notify:` idempotency key ⇒ its signals are **neither counted nor capped**. That is deliberate — the cap bounds an ANONYMOUS viewer's flood of the creator's queue (the write-token lane), not an agent's own notify rate — and the tool's origin constant is **NOT changed** here (that would be a behaviour change on an agent-facing surface, outside this ruling; the boundary is DISCLOSED instead).

**The superseded mapping (Q3).** A superseded creator maps to the **existing closed row** `creator_instance_not_found` with the additive `creator_instance_status: "superseded"` — **no vocabulary growth** (`_NOTIFY_ERROR_ROWS`, `daemon/routers/live_view_interactive.py:981-986`). Zero rows, the creator **not** revived, and the fence's **release semantics untouched** (the door only inherits the G1 gate inside the shared prelude — `daemon/services/instance_messaging.py:3157`; it never calls a releaser). **THE CURRENT THREE-WAY MAPPING** (2026-12-19): a **not_found** or a **superseded** creator maps to that **shared** closed row `creator_instance_not_found` with its additive status (`not_found` / `superseded`); a **terminated** creator maps to its **OWN** row `creator_instance_terminated` (status `terminated` — a deliberate act, never folded onto the not_found row); every other reason token maps onto the `enqueue_failed` catch-all row. (The pre-`61bfb4ccd` sentence — "a terminal creator maps to the same row with status `terminal`" — described a world that no longer exists and is superseded by the three-way mapping above.)

**The three deliberate divergences from MAIN (disclosed).** (1) A **terminal** creator is **refused**, not revived — the shared prelude *would* revive it (`daemon/services/instance_messaging.py:3390-3399`); the public surface never revives a finished creator. (2) **No title generation** — it is a MAIN-side LLM effect and the sidecar has no LLM client (the door's facade stubs `_generate_and_broadcast_title`). (3) **No SSE emit** — the sidecar has no live hub (the facade stubs `_live_hub.stream_status_change`); the status flip still lands in the DB, which MAIN reads.

AMENDMENT 2026-12-19 (Emperor's ruling → full delegation): divergence (1) is SUPERSEDED. The door no longer carries a status gate: `TERMINAL_CREATOR_STATUSES` and the `creator_instance_terminal` branch were removed, and the shared prelude's `is_terminal_revival` branch (`daemon/services/instance_messaging.py:3278-3400`) is now the sole wake/refuse authority, at FE-router parity — a `completed`/`error`/`failed` creator IS revived (status → `running`, MessageQueue + Task + JobItem written, MAIN claims + finalizes). Rationale: a chat-bound Ari creator's between-turns status is `completed`, so refusing it refused a LIVE creator (measured RED, `creator_instance_not_found` / `terminal`). Divergences (2) no title generation and (3) no SSE emit STAND unchanged. See commit `61bfb4ccd` on branch `fix/sidecar-notify-live-creator-refused`. **(QUALIFIED by AMENDMENT 2 below: `completed`/`error`/`failed` ARE revived; a `terminated` creator is REFUSED at the PUBLIC door and is revived only on the MAIN/FE path and via `instance_reclaim`.)**

**AMENDMENT 2 (2026-12-19, FRONT-DOOR RULING — the Emperor may overrule).** Divergence (1) is **partially re-instated, NARROWED**. The door refuses **ONLY** `status == terminated`: termination is a **deliberate act** (an audited fleet-surgery lane or an operator), so an anonymous viewer's button must not undo it — its revival requires a **human** (an FE message or `instance_reclaim`, which is authorized-agent-only with a reason + an audit row — `daemon/tools/instance_ops.py:1521-1660`). The refusal carries its **distinct slug** `creator_instance_terminated` (its OWN closed row — never folded onto `creator_instance_not_found`), zero rows written, and the creator **not** revived. `completed` / `error` / `failed` remain **fully delegated** (revived by the shared prelude, at FE-router parity). **The binding ordering:** the **terminated** check runs **AFTER** the **supersession answer** and **BEFORE** delegation — **supersession wins**, because a production superseded predecessor is written **TERMINATED** (`daemon/services/supersession_teardown.py:396`), so a blunt terminated check would shadow the superseded refusal and break the terminated-seeded superseded leg. The door therefore evaluates the supersession fence (G1) **at the door** (the shared prelude's own G1 stays the idempotent backstop). Divergences (2) no title generation and (3) no SSE emit **STAND**. `_NOTIFY_ERROR_ROWS` **grows by one row** (`creator_instance_terminated` — four → five), and the `creator_signal` derives automatically (`refused:creator_instance_terminated`). Measured RED (real boot): a truly `terminated` creator answered `200` queued (lane rows 0→1, the sidecar log "Reactivating terminal instance … (was terminated)", a continuation turn) — the door must answer `503` instead. Baselines that **must stay**: superseded + terminated → `503` superseded; `completed` → `200` queued.

**DECISION 2026-12-19 (M-1) — a notify-driven revive KEEPS priority 5 (INTENTIONAL).** A notify-driven terminal revive goes through the shared FE-equivalent lane (the SAME wake/refuse decision as an FE message) but is enqueued at **priority 5**, not the FE default 1 — the notify lane's enqueue (`daemon/routers/live_view_interactive.py:1150`) and the door's own default (`daemon/services/sidecar_message_lane.py:290`). The fresh-episode reset (the attestation/escalation reset + the mission mint) requires `priority == 1 and HUMAN` (`daemon/services/instance_messaging.py:3441-3453`), so a revived creator **INHERITS the prior episode's escalation state** — `completion_gate_escalated` is NOT reset. **Rationale:** a passcode-holding public viewer's note is NOT a human-operator turn; it must not reset the leader's attestation/escalation ledger nor mint a mission. **Aligning the notify lane's priority with the FE default (1) is a SEPARATE decision, deliberately NOT taken in this fix.**

**The `creator_signal` field (Q1).** The ruled vocabulary is
``queued`` | ``consumed_mid_turn`` | ``refused:<reason>`` | ``capped``.
The surface emits ``queued`` on success; ``consumed_mid_turn`` is
DOCUMENTED BUT UNREACHABLE from this lane (the mid-turn RAM FIFO lives
in the MAIN's process — the notify lane is durable and delivers at the
creator's next turn start), and a unit pin asserts the surface never
emits it. A refusal's reason is a row of the lane's CLOSED taxonomy, so
the signal and the ``error`` field always agree.

**The `creator_signal` honesty mapping (verify→fix 1).** A POST-COMMIT
failure (the shared prelude has already committed MessageQueue + Task
before ``JobQueueService.enqueue`` runs) does **NOT** say ``refused:*``:
the Task is authoritative, so the door emits the queued-class signal
(``creator_signal="queued"``, ``rows_committed=True``) and the router
stamps ``last_notified_hash``. A non-queued lane result is adjudicated by ROW REALITY, never by the
reason token: the deferred-pause marker (the Task was SKIPPED — no row)
rides ``refused:enqueue_failed`` and is **NEVER** reported as ``"queued"``;
a task_id refresh failure (the Task WAS committed) is queued-class
(``creator_signal="queued"``, ``rows_committed=True``) because the target
WILL be woken. Empty ``job_id`` ⇒ failure. Decide by ROW REALITY, not by
the exception alone.
The regression pins are
``TestTheDoorErrorBranches::test_the_door_refuses_a_non_resolving_agent_with_zero_rows``
and ``…::test_the_door_reports_queued_on_a_post_commit_failure``.

**MAJOR-1(a) mirror — import-path defect and its correction (fix round 1c, 2026-12-17).**
The mirror that runs inside `_build_sidecar_message_lane` (`daemon/standalone_public_lifespan.py:532-559`) was committed in `d0b52cc27` importing `create_custom_agent_config_repository` from `daemon.repositories.custom_agent_configs` — a module that does **not** export that name (the package carries the repository CLASS; the factory function lives at `daemon/repositories/factory.py:1432` and is re-exported from `daemon/repositories/__init__.py:229` / `__all__:364`). The `ModuleNotFoundError` was raised **inside the mirror's non-fatal R-B4 except**, so it was swallowed and the mirror **silently never ran**: DB-defined custom agents stayed unresolvable on the sidecar, and every notify whose creator was a custom agent was refused with `creator_agent_not_found` despite the row existing. Corrected in `2786414fb` to import from `daemon.repositories.factory`.

**Verification blind spot (durable lesson).** The availability half of MAJOR-1(a) was "verified" by reading the mirror block — a read-only diff review cannot see a runtime import failure hidden behind a non-fatal `except`. The defect was invisible to the verifier that read the diff; it only surfaces when the mirror actually executes. The positive runtime test `TestTheDoorErrorBranches::test_the_door_resolves_a_db_defined_custom_agent` (added in this round) closes that gap: it seeds a DB-defined custom agent, boots the sidecar so the mirror runs, asserts `get_registry().get_resolved(<custom id>) is not None`, then drives `enqueue_creator_signal` and asserts the enqueue succeeds (`creator_signal == "queued"`, MessageQueue + Task + JobItem written, `task_work_id == job_id`, `job_locks == 0`). **Mutation check:** breaking the import path back to the non-existent module makes the test RED (the mirror is swallowed -> the registry has no such agent -> the door's pre-validation raises `creator_agent_not_found`); restoring by editing the file back makes it GREEN again.

**The dropped `creator_instance_id`.** The notify / commit / 503 bodies no longer carry the creator's instance id — the viewer is anonymous and must not learn it (the body carries the lane's own follow-up instead). A consumer grep over the frontend, the tests and the docs found **no real consumer** (the only readers were the router's own tests, updated in this lane).

**Evidence discipline — what is NOT verifiable here.** `wi-49329403`, anomaly `4a7b604c` and the "PK-IntegrityError spawn bug" are **board items, not repo-verifiable** (decisions.md O7 records them as *unread*). The amendment leans on the **measured** anchors: MAIN's message branch is **wake-only, never spawns** (`daemon/services/job_processor.py:1660-1690`) and the W1 anti-respawn guard skips message orphans (`:1158-1162`).

**Delivery is NOT proven by this lane.** The unit evidence (the RED/GREEN pair, the door's positive + negative controls, the cap) plus the tester's **real-boot E2E** (the public sidecar port) and the browser-harness re-point together prove delivery; the sidecar's `/notify` in a live deployment is still unproven until the tester's leg lands. **The browser fixture (`tests/browser/serve_qa_fixture.py`) still wires the REAL shim over doubles with NO door ⇒ its notify legs answer the typed 503** — the tester's re-point.

---

### MAJOR-2 disclosure — registry fallback (dated 2026-12-17, sidecar lane)

A previous round changed `AgentRegistry.get_resolved` (`daemon/registry.py:1097-1140`) to fall back to `_custom_agents` when the base lookup misses. Reviewers ACCEPTED it as a global change (no narrowing, no code change) but it MUST be disclosed. Reasons a sidecar-scoped variant was rejected:

1. `JobQueueService` resolves through the module-global `get_registry()`; `get_version` never consults `_custom_agents`; pre-change semantics were incoherent — `instance_lifecycle.py:4955` starved the `is_custom` branch and a cold restore raised "Agent not found".

The TWO MAIN SEMANTICS CHANGES, stated plainly:

- `daemon/tools/_auth.py:152-164` — pre-change a DB-defined custom caller got `get_resolved → None` ⇒ blanket "Caller agent not found" denial; post-change its DB-declared `team_members` / `tools.allow` ARE evaluated ⇒ a previously-denied custom caller can now be authorized (enforcement, not a bypass — but an authorization-semantics change in MAIN).
- `daemon/routers/jobs_crud.py:503` — POST `/jobs` with a custom id goes from 404 to accepted + enqueued (`:609-610`) with the sentinel `agent_dir`.

The sentinel `agent_dir` widening (`utils.py` `validate_agent_id`; `routers/mappings.py:76/149`) is a disclosed follow-up.

Corrected PAUSED sentence: the prelude flips only IDLE / WAITING_CHILDREN / terminal (`instance_messaging.py:3396-3400`); a PAUSED creator is NOT auto-resumed.

---

### Round-5 interim record — the Task-less message row (OPEN design question)

**Status:** INTERIM (A) implemented 2026-12-16 (lane `feature/qna-angular-spa`): the public-surface sidecar's `/notify` message lane is **UNWIRED**. `BoardServiceShim.enqueue_message_job` raises the typed `PublicSurfaceDeliveryUnavailable` (not `AttributeError`), the router maps it to **503 `public_surface_delivery_unavailable`** (`creator_instance_status: "delivery_unavailable"` — never `ok`, never `creator_instance_not_found`), and **no `job_queue_items` row is created and no `job_locks` slot is consumed** (pinned by a real-boot regression test, `tests/unit/test_standalone_public_role.py::TestNotifyOnTheRealSidecarBoot`).

**The open design question (escalated — B/C, Emperor-owned):** what is the REAL delivery path for a public-surface creator notification?

> **CLOSED 2026-12-17 — see the Round-6 record above (the message-lane door).** (B) the queued-only acknowledgment and (C) the MAIN-side handoff are RULED OUT; the door reuses the EXISTING message-lane enqueue. The interim (A) survives only as the **fail-closed default** (no door ⇒ the typed 503).

**Evidence:**

- **B1 — slot-exhaustion DoS.** A Task-less message row is claimed by MAIN into ACTIVE holding a `job_locks` slot; the message branch never finalizes (the terminal transition belongs to `JobFeedbackObserver`, which needs a Task that does not exist) → reset to QUEUED on MAIN restart → re-admitted → **never terminal**. `system_parallel_queue` has `concurrency_limit=5` (`job_queue_mgmt_service.py:65`). Five distinct answer-set hashes (idempotency `qa-notify:{view_id}:{hash}`, bucket 10/min keyed on client-controlled XFF) exhaust them in ≤5 notifies / ~30 s → every further message job on that project's parallel queue is refused until restart (operator messages, scheduler fires, disk-watchdog alerts), then the block re-forms. The write token is in the page, so any page viewer triggers it under normal use.
- **B2 — false success.** `/notify` returned 200 `notified:true` / `creator_instance_status:"ok"` over a signal that provably never delivers, and dedup made the false success sticky.

**Escalated options (NOT implemented in this lane, recorded for the ruling):**

- **(B)** MAIN terminalizes Task-less message rows (DONE/DEAD, `no_task_prelude`) + sidecar returns 202 queued-only.
- **(C)** Real delivery via a MAIN-side handoff running the full prelude (carries **O1** — the authorization-fence parity — as an open sub-question).

**Forward rule (binding when a delivery path lands):** until delivery is **actually proven**, the `/notify` response MUST carry the additive field `delivery: "queued_only_unproven"` — a queued acknowledgment is never presented as a delivered signal.

**Kept by the interim (do not regress):** the real `BoardServiceShim`, the fixture fix (`tests/browser/serve_qa_fixture.py` wires the REAL shim over faithful doubles), the shim unit trio (delegation-when-injected = the future path as a WIRING change, the typed refusal, the attribute contract), and `BOARD_SERVICE_SHIM_ATTRIBUTE_SET`.

**Measurement gaps disclosed:** the `bash` lane was refused (RAM guard) on both passes; the disk figure is a successful `df` at 04:31:32Z; `[digest]`/`[council]` anchors are inherited, not re-measured; scoped `grep_files` anchors to the stale main tree (POK `skill-scope-01-anchor-is-stale-tree`).



---

## 6. Risks cross-reference

| ID | Risk | Mitigation / decision |
|---|---|---|
| **R-TOKEN** 🔴 | Raw token hash-only in DB, baked in the page at publish ⇒ no per-request injection; a converted view has no token to serve | **D3 corrected mechanism** + **D5a = publish-time selection** |
| **R-ASSET-GATE** 🔴 | `_public_resolve` gate #3 404s every asset of an injected root (no passcode rows) | **E9 = EX** (two-part, root-keyed, test-pinned) — blocking for D1 |
| **R-ASSET-WRITABLE** 🔴 | A writable asset root ⇒ same-origin executable content + SW scope + cache poisoning | **Ruled mechanism:** `read_only: bool` on `LiveViewsRootConfig` (`daemon/config.py:6127-6205`); the exemption REFUSES unless set AND the path is exactly the release-payload `qa-app` dir (leg (viii)); never `reports`; `ProtectSystem=full` |
| **R-EQUALITY** 🔴 | Any new shared-router route mounts on the **main anonymously** and REDs the equality assertion | **D1** — no new route at all |
| **R-D1B-SHAPE** 🔴 | Bind-key-shaped D1b strips main's `www`; a missing wrapper half ⇒ every passcode POST 403 | **D1b** trusted_front shape + wrapper half + **E6** |
| **R-MERMA-CSP** 🔴 | Mermaid-in-shell vs nonce-only `style-src` is self-contradictory (CSP3 voids `'unsafe-inline'`) | **D2 = K** — mermaid stays in the detail iframe |
| **R-ASSET-PIN** 🔴 | The baked shell pins the release's hashed asset URLs; after a promote, old shells point at 404s | **Stable-entry mechanism:** a post-build step copies the hashed entry JS/CSS to `entry.js`/`entry.css`, rewrites the shell html to reference them by absolute URL; chunks stay hashed/immutable; `entry.*` served `no-cache` + ETag; **the build gate fails if `entry.*` is absent**. Verify entry-filename stability in Phase 3. |
| **R-MARKER** 🔴 | The shell-vs-template discriminator is a content marker in an agent-writable file — a forged marker selects the wider (`'self'`) shell CSP | The marker only selects **which CSP applies**; reports-root write access is already the trust boundary (C9) and an author who can write the page can inject scripts regardless. `'self'` widens only to same-origin scripts — governed by the **real invariant in R-SEED-ROOTS** (no tool mints a passcode row that grants ANONYMOUS access outside `reports`; `view_link` mints passcode-gated rows for any registered non-reserved root (by-design public sharing), and the anonymous lane for non-`reports` paths is a uniform 404 (leg (x)); `board_link`'s reserved `board` pseudo-root mint is likewise by-design (own gate, never a file lane); the only exempt non-`reports` root is the read-only E9 `qa-app` root), pinned by legs (x)(y)(z). Tests t1–t5 in D3b (iv). |
| **R-SEED-ROOTS** 🔴 (security-package precondition of D3b) | The precondition "no agent-writable root serves a script MIME" is **FALSE at base**: seed roots `planning` (`daemon/config.py` `_seed_phase1_roots`) and `designer-artifact` (same seeder) carry `allowed_extensions=None` = no gate (`config.py:6184-6191`; `services/live_views.py:1349-1355`) and `.js` → `application/javascript` (`services/live_views.py:188`) | The real invariant is gate-based, not extension-based: no tool mints a passcode row that grants ANONYMOUS access outside `reports`; `view_link` mints passcode-gated rows for any registered non-reserved root (by-design public sharing), and the anonymous **FILE lane** (the `/views/public/{root}/{rel}` catch-all, gate #3, `routers/live_views.py`) for non-`reports` paths is a uniform 404 (leg (x)); `board_link`'s reserved `board` pseudo-root mint is likewise by-design (own gate, never a file lane) (the `passcode_service.mint` call in `tools/live_view_qa.py`; `daemon/tools/view_write.py:1-17, :873-889`; `tools/live_views.py` view_link; `tools/board_link.py` board_link); `reports` is html-only (`api.py:486`); the only exempt non-`reports` root on that lane is the E9-exempt `qa-app` root. **Carve-out named explicitly (S4, round 2):** the vendored mermaid asset alias `/views/public/assets/mermaid/mermaid.min.js` IS anonymous script-MIME outside both — a DEDICATED ROUTE (immutable, hash-pinned vendored bundle, own handler), never a file-lane path; the file-lane invariant does not govern it and it is not a `'self'` widening. Pinning legs (Phase-3 gate): **(x)** agent-planted `.js` under `planning`/`designer-artifact` is not fetchable anonymously (via the file lane); **(y)** mint-caller census pinned (`tests/unit/tools/test_live_view_qa_mint_census.py`) against the corrected invariant — **owner: build lane; HARD GATE (no promote without it)**; **(z)** the operator-session bypass (the `resolve_views_session` seam, `routers/live_views.py`) must not serve script-MIME files from non-`reports` roots on the sidecar origin — **gated on O9 (`FORWARDED_ALLOW_IPS` deploy gate verified before promote)** |
| **R-DUAL-TOKEN** 🔴 | Dual-serve is underspecified against the hash-only token | **D5a = publish-time selection** + C7 data consequence (new view_id/token; answers/history restart; old rows orphaned; never convert in-flight views) |
| **R-SIDECAR-REPORTS** 🔴 | The sidecar has NO `reports` root at base → granted page URLs 404 on `:9850` | Replicate `inject_reports_live_view_root` in the sidecar lifespan before service construction; pre-build probe |
| **C9 token-at-rest** 🔴 | The published page file (raw write token) sits in the agent-writable `reports` root | Reports-root write access is the trust boundary; SPA does not widen it; keep assets off `reports` |
| **C10 FORWARDED_ALLOW_IPS** 🔴 | Empty → uvicorn trusts nobody → `Secure` cookie attributes wrong behind the proxy | Deploy-time gate: verify in unit/env, record inbound `Host`, block promote if unset |
| COOP / opener theft 🟡 | Co-tenant `reports` pages run JS; same-origin opener theft | **D3b** adds `Cross-Origin-Opener-Policy: same-origin` |
| `optimization.styles.inlineCritical` 🟡 | Nonce-less `<style>` blocked by nonce-only `style-src` (default is true) | **D3b**: `optimization.styles.inlineCritical: false` + component CSS via `'self'` |
| Third-party fonts 🟡 | Stock index pulls Google/Material font origins | **D3b**: self-hosted fonts, `font-src 'self' data:` |
| Shared rate-limit bucket 🟡 | Limiter keys on ASGI peer / `FORWARDED_ALLOW_IPS` default ⇒ one bucket behind the proxy; `/state` `/answer` unlimited on one worker | Accept + document; **RULED: per-view limiter on `/state`/`/answer` (build-lane; architect delta 18)** |
| Anonymous detail/embed 🟡 | `detail`/`embed` are anonymous by URL (uniform 404 is the only gate) | Unchanged, accepted; content is authored, not secret |
| JSON-only POST 🟡 | `text/plain` fetch can forge JSON (still cannot read the token); **NOT currently enforced** (`live_view_interactive.py:432-450`) | **RULED build-lane hardening:** reject non-JSON content types on the three POSTs |
| `no-store` at the edge 🟡 | A caching edge could replay the token-bearing shell | Verify the edge does not cache `/views/public/interactive/**`; shell `no-store` asserted |
| Forwarded-proto trust 🟡 | `FORWARDED_ALLOW_IPS` empty ⇒ uvicorn trusts nobody; a wrong value trusts everyone | Verify at deploy (C10) |
| `baseHref` / traversal 🟡 | Stock `<base href="/">` 404s chunks; any new `{path:path}` needs the traversal fence | **D4** absolute `deployUrl` (no `baseHref` key); reuse the existing containment fence |
| Stale-tab 404 🟡 | Old hashed assets 404 after promote | Accept (refresh); note in the release notes |
| Two renderers diverge 🟡 | During soak the template and the shell drift | **D2=K** keeps one detail-doc contract; the byte-for-byte contract guards the template |
| Overlay no user value yet 🟡 | The branch is CSP-only | **D7** corrected + **E4** explicit ruling |
| No CSP report sink 🟡 | Violations are invisible server-side | Accept for v1; `report-to` is a follow-up (needs an endpoint ⇒ allow-list) |
| `dompurify` UNKNOWN 🟡 | Only matters under K+ | Read `frontend/package.json` if E5 flips to K+ |
| Mermaid 12.1.0 under strict CSP 🟡 | Single Phase-4 probe (build-time; architect §3.8) | Keep in the detail doc (not the shell) |
| `security.autoCsp` 🟡 | Exists (hash-based, default false) | Do not enable alongside the nonce design |

---

## 7. Appendix — anchors index

**Spot-checked this session (absolute worktree paths, `read_file`):**
- `daemon/__init__.py:3` (0.32.79)
- `daemon/config.py:6455,6461-6468,6483-6497` (LiveViewsConfig, flat origin field)
- `:11131` (yaml → init kwargs)
- `:11144-11154` (why init kwargs beat env)
- `:11155-11196` (bind-key **env-only** carve-out — *not* the shape used)
- `:11198-11251` (**trusted_front shape — env wins, yaml default**, pop/inject `:11245-11246`)
- `:6369-6404` (default roots seed — **no `reports`**)
- `daemon/standalone_public_app.py:515-526` (allow-list filter)
- `:555-584` (factory, docs off)
- `:597-602` (two-middleware stack, no CORS) — `TrustedFrontSchemeMiddleware` `daemon/standalone_public_app.py:237`; `HostCaptureMiddleware` `daemon/middleware/host_capture.py:27`
- `:607-618` (mount order)
- `:621-629` (own livez)
- `daemon/standalone_public_lifespan.py:300-320` (service construction with no root injection)
- `daemon/routers/live_views.py:156-159` (**`_HARDENING_HEADERS` = nosniff + `private, max-age=60`**)
- `:200-204` (**`_raw_lane_csp_headers` returns `{}` for non-`reports` roots**)
- `:304-312` (current interactive CSP value, ends `frame-ancestors 'none'`)
- `:315-389` (**the post-gate hook**; nonce-only substitution `:374-376`; `no-store` `:386`)
- `:1745` (**`_same_host_origin_check` def**, tautology guard `:1828-1835`)
- `:2328-2337` (catch-all merges `_HARDENING_HEADERS` = `private, max-age=60` (`:156-159`); the immutable header must override it (merge order needs a test))
- `:2756-2765` (**gate #3 row requirement ⇒ R-ASSET-GATE**)
- `daemon/services/live_views.py:184-223` (**`_EXT_TO_MIME`, `woff2` absent**)
- `:363-385` (media extensions get ETag/Range/206/HEAD)
- `:1087-1092` (`RESERVED_ROOT_NAMES` mirror + `RootNotFoundError` for unregistered roots)
- `daemon/services/live_view_qa_render.py:953-979` (detail block; no inline expand)
- `daemon/repositories/live_view_interactive/models.py:61-84` (views table)
- `frontend/package.json:1-66` (`packageManager npm@10.9.4`; `@angular/build ^21.2.5`)
- `frontend/angular.json:55-99` (mermaid global script, budgets, `outputHashing: all`)
- `frontend/src/app/components/live-view-dialog/live-view-dialog.component.html:64-73` (`sandbox="allow-scripts"`)
- `scripts/systemd/ensemble-views:130-156` (**ALLOWED_ENV_NAMES — omits `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL` (C6; verified absent from `ALLOWED_ENV_NAMES` `:137-156` and `UNIT_OWNED_ENV_NAMES` `:169-175`)**)
- `scripts/systemd/ensemble-views:169-175` (**`UNIT_OWNED_ENV_NAMES` — omits it too**)
- `daemon/api.py:2746` (inject_reports_live_view_root, main lifespan only; definition `:442-492`)
- `daemon/api.py:442-492` (root definition)
- `daemon/standalone_public_lifespan.py:300-320` (service construction; root registration must precede it).`scripts/upgrade/stage.sh:655-694` (FE copy `:664-665`, guidelines `:684`)
- `scripts/upgrade/_build_frontend.sh:85` (bare `npm run build`)
- `tests/unit/test_standalone_public_role.py:1186-1210` (**equality assertion `:1203`**; order test `:1213`)
- `daemon/tools/live_view_qa.py:40, 656-663` (`create_view`, `root_name=REPORTS_ROOT_NAME`)
- `:685,694` (render call, token baked)
- `:1021` (rotate-token re-renders)
- `/home/nea/agents-ensemble/config.yaml:192-201` (yaml pins `www`)
- `…/view-ensem-dev-httproute.yaml:1-40` (`PathPrefix /views/public` → 9850).

**Path corrections applied (council delta 12):** `_interactive_csp_value` (`routers/live_views.py:237-312`), `_grant_cookie_path` (`:1978-1995`), cookie attrs (`:2019-2045`), mermaid ETag (`:2681-2699`), catch-all cache gap (`:2328-2337`) — **all in `daemon/routers/live_views.py` (3,765 lines)**. `daemon/services/live_views.py` is **2,433 lines**; v1's `services/live_views.py:2681-2699` was beyond EOF and is corrected here.

**`[council]` anchors adopted from `architecture-recommendation.md`** (its provenance `[C]/[W1]/[W2]/[W3]`; not re-read this pass): `_authorize` four checks (`live_view_interactive.py:778-830`)
- `_same_host_origin_check` single callsite (`routers/live_views.py:3206`)
- `read_state` bootstrap payload (`live_view_interactive_service.py:1474-1552`)
- hash-only token (`:577`)
- publish-time baking (`daemon/tools/live_view_qa.py:685,694`; `_rewrite_published_page` `:355,359`)
- client-side sanitizer (`live_view_qa_render.py` — the `<script … integrity=…>` tags, `:1486-1488`; CDN constants `daemon/services/live_views.py:1970-1980`)
- `reports` root writability gate (`daemon/api.py:442-492`; `services/live_views.py:1349-1355`)
- main SPA catch-all refusal (`daemon/api.py:8471-8484`)
- `ProtectSystem=full` (`ensemble-views.service:73-131`)
- retire-consumer inventory (publish path + 3 test modules)
- the CSP/mermaid analysis (CSP3 nonce-vs-`unsafe-inline`)
- U2 closure (venv `starlette/responses.py:333-341`)
- rotate-token path (`live_view_qa.py:1021`)
- operator-session bypass (the `resolve_views_session` seam, `routers/live_views.py`)
- `security.autoCsp` (hash-based, default false)
- `optimization.styles.inlineCritical` (default true)
- `inject_reports_live_view_root` (`daemon/api.py:2746`; definition `:442-492`)
- `RESERVED_ROOT_NAMES = {"public","board"}` (`services/live_views.py:151`)
- `get_row` plain SELECT with no synthesis (`services/view_passcode_service.py:637-649, 1456-1468`)
- `RootNotFoundError` for unregistered roots (`services/live_views.py:1090-1092`).

**`[digest]` anchors still relied on:** the 9-path allow-list constants (`standalone_public_app.py:75-79,89-96`), interactive endpoint table, `_EMBED_DOCUMENT_CSP` (`live_view_interactive.py:245-263`), passcode service internals, drift test (`:1165-1178`), `daemon/api.py:8399,8420,8445`, board gap (`wi-d4cd7ddc`, `wi-49329403`), host measurements.

**POK entries relied on:** `views-public-01-include-before-catchall` · `git-01-shared-worktree-no-mutations` · `skill-scope-01-anchor-is-stale-tree`.
