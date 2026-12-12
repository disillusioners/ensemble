# live-views standalone public surface — IMPLEMENTATION PLAN (master)

**Plan item:** ENSEMBLE-53 · **Job:** `ce89f06a-b321-44ff-8929-7114f0582d48` · **Board:** `wi-d4cd7ddc`
**Branch:** `feature/live-views-standalone-public-surface` · **Base:** `origin/latest` @ `56de0a81` · **Worktree:** `/home/nea/ensemble-src-wt-live-views-standalone-public` · **Date:** 2026-12-12
**Status:** PLAN — markdown only. Nothing implemented, nothing committed, nothing staged. No live-install / systemd / DNS / ufw writes, no port bindings, no daemon edits, no version number in this plan.

**Companions (cite, do not duplicate):** `phase-a-standalone-role.md` · `phase-b-main-fence.md` (the two implementation phases) · `proofs-and-release.md` (the D7 matrix + the release mechanics + the ceremony packet — **another planner's**) · `architecture-recommendation.md` + `approach-comparison.md` (the decisions ADOPTED here) · `route-surface-census.md` + `route-dump.*` + `public-path-scope.txt` (the D1 census).

---

## 1. Objectives

1. **Move the public live-views surface (`/views/public/**`) off the main daemon's port** into its OWN process — the same promoted artifact under a ROLE MARKER, running a ROLE-SCOPED LIFESPAN — bound to `192.168.1.151:9850`, so the main (`www.ensem.dev`) can become private-access only.
2. **Fence the MAIN**: once standalone mode is configured, the main REFUSES the public surface (410 + stable token) and KEEPS its own private views lane + the minting tools. Absent config ⇒ NEUTRAL ⇒ today's behaviour.
3. **Make the public process structurally unable to claim agent jobs** and **structurally unable to emit a CORS grant**; keep the health surface truthful in both processes.
4. **Ship as ONE artifact / ONE promote**: no new packaging; the unit is an ARTIFACT (not applied); the base-URL flip and the promote are the Emperor's ceremony acts.

## 2. Adopted decisions (recorded, not re-litigated)

| # | Decision |
|---|---|
| A1 | **MECHANISM** — the same promoted `ensemble-prod` under a ROLE MARKER, running a ROLE-SCOPED LIFESPAN (a separate slim app factory; NEVER the main lifespan). No new packaging (onefile). One artifact, one version, one promote. |
| A2 | **FENCE** — a refusal at the ROUTE level (the public handlers do not exist in a fenced main ⇒ the refusal cannot be bypassed). 410 GONE + `{"error":"live_views_public_surface_fenced","reason_token":"LIVE_VIEWS_PUBLIC_SURFACE_FENCED","serving":false}` + `no-store` + a WARN log. NOT 503 (invites retry), NOT 404 (a silent lie). |
| A3 | **MUST-NOT-START** — worker pool, `JobQueueMgmtService`, `JobProcessor`, `InstanceManager`, the upgrade-journal sweep, the metrics listener, code-server, source adapters, message recovery, the LLM client. Proved by a SEPARATE lifespan function + a `[STARTUP-MANIFEST]` log line + a unit test asserting the started set EQUALS the allowlist. It KEEPS an enqueue-only `JobQueueService` on `app.state` (without it `/notify` drops). |
| A4 | **VERSION PARITY** — compare the own `__version__` with the main's `/livez` version + the inode-vs-pointer check; mismatch ⇒ refuse at the REQUEST level (503 `stale-version`), stay alive, log loud, do NOT exit; main down ⇒ keep serving. |
| A5 | **UNIT** — `ensemble-views.service`; `PartOf=` + `After=` + `[Install] WantedBy=ensemble-main.service` (`Requires=`/`BindsTo=` REJECTED — they propagate main FAILURE and would kill the public surface with the main). Bind `192.168.1.151:9850`; `MemoryHigh=1G` / `MemoryMax=1600M` / `CPUQuota=200%`; `RestartPreventExitStatus=75 78`; a SINGLE uvicorn worker. |
| A6 | **BASE-URL FLIP** — a ROLE OVERLAY + a source-tier boot log + a loud-not-blocking tripwire. NOT a public code default (a public default contradicts absence=NEUTRAL) and NOT the install file alone (yaml beats env — `daemon/config.py:10713-10725` / `:10734-10737`; the port comes from a dedicated `live_views.standalone.*` key, never `DAEMON_PORT`). |
| A7 | **GLOBAL OFF + TRUTHFUL HEALTH** — `live_views.enabled=false` mounts NOTHING of the `/views` family in BOTH processes. Health: 200 serving / 503 disabled (not 404) / 503 degraded / 503 stale-version / 503 db-unreachable; main unreachable ⇒ 200 with `main_reachable:false`; the fenced main ⇒ 200 `{status:"fenced", serving:false}` — never "ok". Anonymous disclosure = `{status, role, enabled, stale, serving}` — no version, no base, no root names, no `roots`. |

## 3. Measured corrections carried (these OVERRIDE the architect's text)

| # | Correction |
|---|---|
| C-a | `daemon/routers/live_views.py` is FIX-LANE-OWNED (the committed CSP tip `965187724` touches it) ⇒ **NO edit**. "Construct the router in halves" is DROPPED; the fence becomes a **PREFIX-FIRST REFUSAL ROUTER** in a NEW module, mounted BEFORE the live-views router and before the SPA catch-all. The private lane stays mounted. **THE ORDERING IS THE MECHANISM.** |
| C-b | The fence's 410 is NOT the page's: it carries its OWN headers and **NO page-shaped CSP** (no `sandbox allow-scripts`). A test asserts the envelope AND that no page CSP rides on it. |
| C-c | **PUBLIC-SURFACE CONTRACT** — the standalone has its OWN middleware stack and MUST NOT mount the app-wide `CORSMiddleware` (the stray `access-control-allow-credentials:true` stamp — emitted with no ACAO, stamped AFTER the route returns, so it cannot be removed route-scoped) ⇒ that pairing DISAPPEARS PHYSICALLY and the public surface serves NO CORS headers at all (the foreign-origin deny posture is STRUCTURAL). The standalone sets NO cookie the page's script can reach; the per-view BEARER TOKEN is the only thing a write carries. Grant semantics unchanged: the field is `code` (NOT `passcode`); POST `code=…` ⇒ 303 + a path-scoped `view_grant` cookie; a MISSING or EMPTY code consumes NO strike; a wrong code consumes one. |
| C-d | **THE FLIP CHANGES MINTING, NOT FETCHING** ⇒ no CSP change, no two-keys-must-agree coupling. `live_views.external_base_url` is the MINTED-LINKS key (UNSET today) and must NOT be the page's `connect-src` source. The TRIPWIRE reads the POST-RESTART RUNTIME value (`live_view_external_base_url_fallback`, copied once at the main's lifespan — measured `daemon/api.py:4016`, logged `:4034`), NOT the config file. The flip needs a MAIN DAEMON RESTART — a production act at the Emperor's ceremony, not a lane's. |
| C-e | **THE UNIT'S ENV POSTURE** — NOT `launcher.sh` (its boot sweep reaped the live launcher+daemon pair in the 2026-10-31 incident) and NOT `EnvironmentFile=` (D-Bus exposes every secret to any local uid). An exec WRAPPER builds the child env from an EXPLICIT PER-VARIABLE ALLOW-LIST (never a glob — `env -u POSTGRES_*` is a silent no-op) and keeps the LLM PROXY KEY OUT of the public process (the key is not needed at boot). The unit states its own `Environment=` lines and mirrors the main's stop semantics (`RestartPreventExitStatus=78`, `SuccessExitStatus=143`, `KillMode`, `TimeoutStopSec=90`). |
| C-f | **GUARD TABLES** — the new unit name AND port 9850 go into `daemon/tools/_systemctl_guard.py:202-215` (reused by `daemon/tools/bash.py`), or the public surface becomes the least-protected live unit in the estate. |
| C-g | **MOUNT PREFIX** — the standalone serves the public set at the SAME `/views/public/...` prefix as the main (the edge matches `PathPrefix /views/public` and forwards unchanged). A relocated mount would need a URLRewrite filter at the edge — one more thing that can drift. |
| C-h | **FLEET RAM LEDGER** — the reservation pool leaks (anomaly `7f67bd1a`): the unit must be PRE-REGISTERED / its reservation established BEFORE its first boot, and that boot waits for the fix lane's four-coder fan-out to drain the same pool. A leg refused by the guard is a fleet-budget fact, not a defect in the work. |
| C-i | **STARGATE (ENSEMBLE-26)** — COMPATIBLE, no rework, in both worlds, subject to four conditions: preserve the XFF topology and the Host/Origin anchor set; no auth proxy interposed on the public lane; no rewriting of the opaque-origin POST; forward the write token unchanged. |

## 4. Phase map

| Phase | Name | Delivers | Blocked by | Files |
|---|---|---|---|---|
| **A** | Standalone public role | the resolver, the refusal router (module only), the config surface, the role dispatch, the slim app factory + role-scoped lifespan, the health surface, the version-parity gate, the tripwire, the guard tables, the exec wrapper, the unit artifact, the guideline, the runbook, 2 NEW test files | nothing in-repo (the first BOOT waits on the fleet pool + the operator's unit install) | NEW files + `daemon/config.py`, `daemon/__main__.py`, `daemon/tools/_systemctl_guard.py`, `daemon/tools/bash.py`, `docs/` |
| **B** | Main-process fence (**DEFERRED**) | the mount-site edit in `daemon/api.py` — the seam, the conditional includes, the ORDER (refusal first), the fenced-main health, the main-side tripwire wiring, the mount-level assertions | **the fix lane's merge landing on `origin/latest`** (recorded sha) | `daemon/api.py` only (+ assertions in the NEW fence test file) |
| Cut | not this plan's | the staged release, the promote, the edge apply, the base-URL flip, the unit install | the D7 legs green | — |

**Order:** A → B (B consumes A's resolver + refusal router). A and B touch disjoint files, so they may be prepared in parallel; B lands only behind its precondition. The cut needs both plus the D7 legs.

## 5. DELIVERABLE → PHASE → PROOF map (D1–D8)

| D | Deliverable | Phase | Closed by (D7 leg) |
|---|---|---|---|
| **D1** | Route-surface census — the public allow-list, the deny-list, `public-path-scope.txt` (**PROVISIONAL**: being restructured to PATH PREFIXES ONLY, one per line, no prose, no hostname→backend mapping; the intended backend is `192.168.1.151:9850`) | input (done); consumed by A (the mounted set) and by the edge lane | **LEG 8** (census-vs-edge-scope comparison) |
| **D2** | Architecture recommendation — the decision of record (ADOPTED, not re-litigated) | A + B | LEG 1, LEG 2 |
| **D3** | Approach comparison — mechanism A chosen; A2 (in-process second listener) and B (separate service) rejected with their residual costs (ADOPTED) | A | LEG 2, LEG 6 |
| **D4** | MAIN-PROCESS FENCE — **the D4 fence file is `daemon/api.py`** (fix-lane-owned until its merge lands; the phase is DEFERRED) | B | **LEG 1** (the main refuses when configured and still serves when not) |
| **D5** | Standalone public role — the process, the role-scoped lifespan, the health surface, the version parity, the guard tables, the exec wrapper, the unit artifact | A | LEG 2, LEG 3, LEG 5, LEG 6, LEG 7 |
| **D6** | Edge-route REQUIREMENTS (requirements only — the artifact belongs to the data-center-scripts lane) | A (the served set + the mount-prefix parity it constrains) | LEG 8 |
| **D7** | The proof matrix — eight legs — plus the release mechanics and the ceremony packet (`proofs-and-release.md`) | — (another planner's; not written here) | is the proof |
| **D8** | The implementation plan — this master + the two phase files | A + B | LEG 1–LEG 7 read their expectations from it |

**D-label provenance.** D1 / D4 / D6 / D7 are verified by the artifacts' own labels. **D2 / D3 / D5 / D8 are INFERRED** — the commission's D-list is not among the files this plan was told to read, so the rows are keyed by artifact and may need relabelling (one-line correction). D9 and D10 belong to the other planner — not written here.

## 6. Files by phase (ownership check applied)

| Phase | File | Action | Ownership |
|---|---|---|---|
| A | `daemon/services/standalone_mode.py`, `daemon/routers/live_views_fenced.py`, `daemon/standalone_public_app.py`, `scripts/systemd/ensemble-views`, `scripts/systemd/ensemble-views.service`, `docs/guidelines/guideline-live-views-standalone.md`, `docs/runbooks/live-views-standalone.md`, `tests/unit/test_standalone_public_role.py`, `tests/unit/test_standalone_mode_fence.py` | NEW | MINE (the two test files are the ONLY test files touched — no existing test file is edited) |
| A | `daemon/config.py` (the `live_views.standalone.*` keys) · `daemon/__main__.py` (the role dispatch) · `daemon/tools/_systemctl_guard.py` + `daemon/tools/bash.py` (the guard tables) | EDIT | MINE |
| B | `daemon/api.py` — the mount-site fence edit | EDIT — DEFERRED | FIX-LANE-OWNED until the merge lands; the overlap is reported BY FILE PATH, never edited early |
| — | `daemon/routers/live_views.py`, `daemon/services/live_view_interactive_service.py`, the fix lane's tests | NOT TOUCHED | FIX-LANE-OWNED (tip `965187724`) |
| — | `tests/unit/services/test_live_view_qa_render.py`, `tests/unit/routers/test_live_view_interactive_csp.py` | NOT TOUCHED | NO-TOUCH list |
| — | `daemon/tools/live_views.py` (the envelope that reports a disabled subsystem as a missing `SYSTEM_ENCRYPTION_KEY`, `:293-295` / `:319-324`), `.agents/tester/PACKS.md` (the 2 registration rows), `docs/guidelines/guideline-absent-config-neutral.md` + `tests/unit/test_guideline_absent_config_neutral_pins.py` (the ledger rows + the pin-count re-stamp) | NOT TOUCHED — ownership UNCONFIRMED → §10 | see §10 |

## 7. Risks + mitigations

| # | Risk | Mitigation |
|---|---|---|
| R1 | A later include is inserted before the refusal router ⇒ the main silently un-fences | The route-table ORDER is a pinned test assertion (refusal index < live-views router index < SPA catch-all index) — LEG 1 |
| R2 | Phase B lands on a stale `daemon/api.py` (fix lane unmerged) ⇒ merge collision | B is DEFERRED; its precondition is the fix lane's merge sha on `origin/latest`; any earlier need is reported by path |
| R3 | The slim factory imports `daemon.api` ⇒ the module-level `app = create_app()` (twice, `:8308`/`:8311`) builds the FULL main app inside the public process | The standalone module MUST NOT import `daemon.api`/`daemon.manager`; the role test snapshots `sys.modules`; a leak is a FINDING to report, not a silent pass |
| R4 | Base-URL drift after the flip ⇒ every minted customer link is a well-formed 410 | The tripwire reads the post-restart runtime value and fires LOUD + non-blocking; the flip is a main restart at the ceremony |
| R5 | A version-skew window at the promote (two processes, one artifact) | `.wants` + `PartOf=` bring both up on the new `current/`; a mismatch ⇒ 503 `stale-version`, alive, loud — the pipeline legs are the other planner's |
| R6 | The fleet reservation pool leaks; a second daemon-sized process has no headroom | Pre-register/reserve BEFORE the first boot; the unit's kernel `MemoryMax` is the real lever; boot after the fan-out drains; a guard refusal is a finding, not a defect |
| R7 | The public process holds the main's DB credential + `SYSTEM_ENCRYPTION_KEY` | The env allow-list keeps the LLM proxy key out; a reduced DB role is NOT reachable under this shape (standing residual; the minimal separate service is the follow-on hardening) |
| R8 | Port 9850 reachability: ufw default-deny; per-node allow rules are an OPERATOR act; the node source range is not in the repo | Named as an operator act in the runbook; the port's protection is the edge vhost + the passcode gate + the per-view write token — NOT loopback |
| R9 | The wrapper's path vs the release pointer (`current/` is re-pointed at every promote) | The wrapper lives at the INSTALL ROOT (stable across the flip) — deviation D-3; the release-pointer path is UNVERIFIED against the install-dir guard |
| R10 | `scripts/stop-ensemble.sh` classifies `ensemble-prod` by path and TERMs it as OWNED | With `PartOf=` the views unit is already stopped when the main stops ⇒ the kill is a no-op; verified in LEG 6/7, not by code |
| R11 | The standalone's RSS under the slim lifespan is UNMEASURED | Measure at the first boot; `MemoryMax=1600M`; an OOM of the public process = the public surface down until restart (one-way `PartOf` — the main survives) |
| R12 | The edge route's scope and the census's allow-list disagree ⇒ the edge exposes more than the allow-list | LEG 8 exists for exactly this; `public-path-scope.txt` is PROVISIONAL and re-read at apply time |
| R13 | The main's `/views/livez` returns `roots` (`:8256-8262`) — an enumeration oracle | Dropped on the PUBLIC listener (phase A); the main's copy is main-only and stays behind the operator's auth |
| R14 | A claim-surface service leaks into the public process on a later main-lifespan edit | Structural separation (a different lifespan function) + the started-set test + the `sys.modules` snapshot (R3) |

## 8. Deviations from the architect (and why)

| # | Deviation | Why |
|---|---|---|
| D-1 | The fence is a NEW prefix-first refusal router; the live-views router is NOT split into halves and is NOT edited | C-a — the file is fix-lane-owned; the ordering invariant carries the guarantee instead |
| D-2 | The resolver, the refusal-router module and the `live_views.standalone.*` config keys are PHASE A deliverables; phase B is only the `daemon/api.py` mount-site edit | The brief's ownership list puts the NEW files in phase A; the old phase-b file assigned them to B |
| D-3 | The exec wrapper is an install-root path, not a `current/` path | `current/` is re-pointed at every promote ⇒ a wrapper placed there is lost at the flip; the install root is stable |
| D-4 | The standalone mounts NO CORS middleware at all (the architect's "Constructs" list included CORS) | C-c — the stray `access-control-allow-credentials:true` pairing disappears physically only if the middleware is absent |
| D-5 | The tripwire is a PURE function in the new resolver module, wired on the main side in phase B; the architect's `.views-fence.json` sidecar is DEFERRED | The sidecar needs a main-side write at the lifespan (an `api.py` edit ⇒ phase B) plus a reader in the public process; the main-side tripwire already covers the blocking divergence (the flip is a main restart) |
| D-6 | The refusal body REQUIRES the three keys (`error`, `reason_token`, `serving`); the architect's extra `"role":"main"` is permitted but not required | The D7 matrix asserts the three required keys and allows an extra key |

## 9. Explicitly out of scope

1. The D7 proof matrix, the release mechanics (the two new pipeline legs, the payload declaration), the ceremony packet — the other planner's.
2. The edge route artifact, DNS, TLS, the ufw rules — the data-center-scripts lane + operator acts.
3. The promote, the base-URL flip act, the main restart that the flip requires — the Emperor's ceremony.
4. The fix lane's files (the live-views router, the interactive service, their tests, the `connect-src` floor, the browser harness) and `daemon/api.py` until its merge lands.
5. The live install's config and units — this plan produces ARTIFACTS only (never applied).
6. New packaging, a second artifact, a split of `daemon.config`, a reduced DB role (the "separate minimal service" follow-on).
7. Token rotation as an HTTP endpoint (it stays an agent-side tool, main-only).
8. Stargate relay work (ENSEMBLE-26) — compatible by construction; no rework.
9. The `/api/info` non-mount, the `roots` drop and the health truthfulness of the PUBLIC listener — those ARE phase A deliverables (§2 A7); what is out of scope is the MAIN's own `/views/livez` shape beyond the fenced state (phase B).
10. D9 and D10 — the other planner's.

## 10. Open ownership questions (reported by path; NOT edited)

| # | Item | Why it matters | Proposal |
|---|---|---|---|
| Q1 | `.agents/tester/PACKS.md` — 2 rows for the 2 new unit test files | Without them the new tests are not gate-verifiable | confirm ownership, then add the 2 rows in phase A |
| Q2 | `docs/guidelines/guideline-absent-config-neutral.md` §3 rows + §7 pins, and `tests/unit/test_guideline_absent_config_neutral_pins.py` (`EXPECTED_PIN_COUNT`) | the house rule wants every absent-config resolution documented + exposed; the pin register re-stamp is an EXISTING test file | the feature's own guideline (phase A) carries the resolutions; ask whether a ledger row + re-stamp is wanted (it touches a file outside my list) |
| Q3 | `daemon/tools/live_views.py:293-295` / `:319-324` — the envelope that reports a disabled subsystem as a missing `SYSTEM_ENCRYPTION_KEY` | a REPORTED VALUE MUST DESCRIBE THE SYSTEM'S ACTUAL BEHAVIOUR | confirm ownership; it is a truthfulness fix separable from the fence |
| Q4 | `daemon/tools/bash.py` — whether the guard row needs an edit there at all | the matcher lives in `_systemctl_guard.py` and is imported into bash.py | verify at implementation; edit only if the reuse path needs it |

## 11. UNVERIFIED (honestly marked — not filled by re-derivation)

1. The D-labels D2/D3/D5/D8 (see §5) — inferred; the commission's D-list was not in the read set.
2. `public-path-scope.txt` is PROVISIONAL (being restructured) — this plan depends only on the PREFIX `/views/public`; re-read at apply time (LEG 8).
3. The live process's CWD / `ENSEMBLE_CONFIG` (census §0(e)) — affects which config file a second process reads; owned by the parallel act.
4. The main's effective env list is EMPTIED by the `10-zero-env-reset.conf` drop-in ⇒ the main's role must come from the SHARED yaml, and the ROLE is the one field read post-merge from the environment (the documented tier); the exact operator wiring for the main's fence arm is an operator/ceremony act.
5. The standalone's RSS under the slim lifespan; the fleet reservation headroom (the pool leaks).
6. The stop-script classification path and the install-root wrapper path against the install-dir guard.
7. Whether the main's `/views` content routes are mounted today when `live_views.enabled=false` (the census records a uniform-404 collapse, not a conditional mount) — phase B VERIFIES, does not assume.
8. The fix lane's branch tips MOVE; the reviewed merge sha is a precondition, never a remembered tip.
9. The ufw source range for the port is operator-supplied and not in the repo.

## 12. What this plan waits for

- **Phase B** waits for the fix lane's merge on `origin/latest` (the sha is recorded at landing).
- **The cut** waits for the D7 legs (the other planner's matrix), the operator's unit install, and the Emperor's ceremony.
- **This plan** waits for the leader's confirmation on Q1–Q4 and on the D-label attributions (§5, §10).
