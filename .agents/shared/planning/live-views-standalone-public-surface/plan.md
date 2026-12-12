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
| A6 | **BASE-URL FLIP** — a ROLE OVERLAY + a source-tier boot log + a loud-not-blocking tripwire. NOT a public code default (a public default contradicts absence=NEUTRAL) and NOT the install file alone (yaml beats env — `daemon/config.py:10713-10725` / `:10734-10737`; the port comes from a dedicated `live_views.standalone.*` key, never `DAEMON_PORT`). The flip's target is `https://view.ensem.dev`; today's value `https://www.ensem.dev` is named as the ROLLBACK; after the flip minted links become `https://view.ensem.dev/...`. |
| A7 | **GLOBAL OFF + TRUTHFUL HEALTH** — `live_views.enabled=false` mounts NOTHING of the `/views` family in BOTH processes. Health: 200 serving / 503 disabled (not 404) / 503 degraded / 503 stale-version / 503 db-unreachable; main unreachable ⇒ 200 with `main_reachable:false`; the fenced main ⇒ 200 `{status:"fenced", serving:false}` — never "ok". Anonymous disclosure = `{status, role, enabled, stale, serving}` — no version, no base, no root names, no `roots`. The standalone's health signal is ONE NEW reduced route OUTSIDE the `/views/public` prefix. |

## 3. Measured corrections carried (these OVERRIDE the architect's text)

| # | Correction |
|---|---|
| C-a | `daemon/routers/live_views.py` is FIX-LANE-OWNED (the committed CSP tip `965187724` touches it) ⇒ **NO edit**. "Construct the router in halves" is DROPPED; the fence becomes a **PREFIX-FIRST REFUSAL ROUTER** in a NEW module, mounted BEFORE the live-views router and before the SPA catch-all. The private lane stays mounted. **THE ORDERING IS THE MECHANISM.** |
| C-b | The fence's 410 is NOT the page's: it carries its OWN headers and **NO page-shaped CSP** (no `sandbox allow-scripts`). A test asserts the envelope AND that no page CSP rides on it. |
| C-c | **PUBLIC-SURFACE CONTRACT** — the standalone has its OWN middleware stack and MUST NOT mount the app-wide `CORSMiddleware` (the stray `access-control-allow-credentials:true` stamp — emitted with no ACAO, stamped AFTER the route returns, so it cannot be removed route-scoped) ⇒ that pairing DISAPPEARS PHYSICALLY and the public surface serves NO CORS headers at all (the foreign-origin deny posture is STRUCTURAL). The standalone sets NO cookie the page's script can reach; the per-view BEARER TOKEN is the only thing a write carries. Grant semantics unchanged: the field is `code` (NOT `passcode`); POST `code=…` ⇒ 303 + a path-scoped `view_grant` cookie; a MISSING or EMPTY code consumes NO strike; a wrong code consumes one. |
| C-d | **THE FLIP CHANGES MINTING, NOT FETCHING** ⇒ no CSP change, no two-keys-must-agree coupling. `live_views.external_base_url` is the MINTED-LINKS key (UNSET today) and must NOT be the page's `connect-src` source. The TRIPWIRE reads the POST-RESTART RUNTIME value (`live_view_external_base_url_fallback`, populated ONCE at lifespan — measured `daemon/api.py:4016`, logged `:4034`; the tier-2/3 Host-capture fallback remains the other tier), NOT the config file. The flip needs a MAIN DAEMON RESTART — a production act at the Emperor's ceremony, not a lane's. |
| C-e | **THE UNIT'S ENV POSTURE** — NOT `launcher.sh` (its boot sweep reaped the live launcher+daemon pair in the 2026-10-31 incident) and NOT `EnvironmentFile=` (D-Bus exposes every secret to any local uid). An exec WRAPPER builds the child env from an EXPLICIT PER-VARIABLE ALLOW-LIST (never a glob — `env -u POSTGRES_*` is a silent no-op) and keeps the LLM PROXY KEY OUT of the public process (the key is not needed at boot). The unit states its own `Environment=` lines and mirrors the main's stop semantics (`RestartPreventExitStatus=78`, `SuccessExitStatus=143`, `KillMode`, `TimeoutStopSec=90`). |
| C-f | **GUARD TABLES** — the new unit name AND port 9850 go into `daemon/tools/_systemctl_guard.py:202-215` (reused by `daemon/tools/bash.py`), or the public surface becomes the least-protected live unit in the estate. |
| C-g | **MOUNT PREFIX** — the standalone serves the public set at the SAME `/views/public/...` prefix as the main (the edge matches `PathPrefix /views/public` and forwards unchanged). A relocated mount would need a URLRewrite filter at the edge — one more thing that can drift. |
| C-h | **FLEET RAM LEDGER** — the reservation pool leaks (anomaly `7f67bd1a`): the unit must be PRE-REGISTERED / its reservation established BEFORE its first boot, and that boot waits for the fix lane's four-coder fan-out to drain the same pool. A leg refused by the guard is a fleet-budget fact, not a defect in the work. |
| C-i | **STARGATE (ENSEMBLE-26)** — COMPATIBLE, no rework, in both worlds, subject to four conditions: preserve the XFF topology and the Host/Origin anchor set; no auth proxy interposed on the public lane; no rewriting of the opaque-origin POST; forward the write token unchanged. |

## 4. Phase map

| Phase | Name | Delivers | Blocked by | Files |
|---|---|---|---|---|
| **A** | Standalone public role | the resolver, the refusal router (module only), the config surface, the role dispatch, the slim app factory + role-scoped lifespan, the health surface, the version-parity gate, the tripwire, the guard tables, the exec wrapper, the unit artifact, the absent-config ledger rows, the guideline, the runbook, the `view_link` envelope fix, 2 NEW test files | nothing in-repo (the first BOOT waits on the fleet pool + the operator's unit install) | NEW files + `daemon/config.py`, `daemon/__main__.py`, `daemon/tools/_systemctl_guard.py`, `daemon/tools/bash.py`, `daemon/tools/live_views.py`, `docs/guidelines/guideline-absent-config-neutral.md`, `tests/unit/test_guideline_absent_config_neutral_pins.py` |
| **B** | Main-process fence (**DEFERRED**) | the mount-site edit in `daemon/api.py` — the seam, the conditional includes, the ORDER (refusal first), the fenced-main health, the main-side tripwire wiring, the mount-level assertions | **the fix lane's merge landing on `origin/latest`** (recorded sha) | `daemon/api.py` only (+ assertions in the NEW fence test file) |
| Cut | not this plan's | the staged release, the promote, the edge apply, the base-URL flip, the unit install | the D7 legs green | — |

**Order:** A → B (B consumes A's resolver + refusal router). A and B touch disjoint files, so they may be prepared in parallel; B lands only behind its precondition. The cut needs both plus the D7 legs.

## 5. DELIVERABLE → PHASE → PROOF map (D1–D8)

| D | Deliverable | Phase | Closed by (D7 leg) |
|---|---|---|---|
| **D1** | **ROUTE-SURFACE CENSUS** — the route inventory, the public allow-list, the main deny-list | **INPUT**, not a phase deliverable (consumed by A and by the edge lane) | **LEG 8** (census-vs-edge-scope comparison) |
| **D2** | **MECHANISM, WITH A RECOMMENDATION** — same binary / standalone public mode; why it wins; what would have to be true for a separate minimal service to win instead (the architect's recommendation + the approach comparison) | A + B | LEG 1, LEG 2 |
| **D3** | **THE UNIT** — the systemd unit artifact for the standalone listener | A | **LEG 7** (the unit artifact) + LEG 6 (boot/restart isolation) |
| **D4** | **THE MAIN-PROCESS FENCE** — fail-closed, enforced in the action's own path; absent config = today's behaviour. **Fence file: `daemon/api.py`** | B | **LEG 1** (the main refuses when configured and still serves when not) |
| **D5** | **THE BASE-URL FLIP** — the default → `https://view.ensem.dev`; today's value `https://www.ensem.dev` named as the ROLLBACK; minted links become `https://view.ensem.dev/...` | A (the mechanism: role overlay + source-tier boot log + tripwire) + the ceremony step (the Emperor's) | LEG 3 (the minted link resolves on the new port); the tripwire's own assertion is phase A's AC10 |
| **D6** | **THE EDGE ARTIFACTS** — the server block / ingress stanza for `view.ensem.dev`, the DNS instruction, the TLS requirement | **REQUIREMENTS ONLY** — the artifacts are the data-center-scripts lane's; phase A contributes the requirements it must satisfy, not the artifacts | LEG 8 |
| **D7** | **THE PROOFS** — tests with negative controls (the other planner's matrix) | — (the other planner's; the phase files supply the expectations the legs read) | is the proof |
| **D8** | **THE SECURITY READ** — what the public process can reach and must not; the auth chain; what else answers publicly; the blast radius of a second port (the architect's security section + the report) | the architect's section + the report; cross-referenced from BOTH phases | LEG 2 (the boundary), LEG 3 (the foreign-origin posture), LEG 6 (the blast radius) |

The D-labels above are the commission's list (leader-ruled 2026-12-12). D9 and D10 belong to the other planner — not written here.

## 6. Files by phase (ownership check applied)

| Phase | File | Action | Ownership |
|---|---|---|---|
| A | `daemon/services/standalone_mode.py`, `daemon/routers/live_views_fenced.py`, `daemon/standalone_public_app.py`, `scripts/systemd/ensemble-views`, `scripts/systemd/ensemble-views.service`, `docs/guidelines/guideline-live-views-standalone.md`, `docs/runbooks/live-views-standalone.md`, `tests/unit/test_standalone_public_role.py`, `tests/unit/test_standalone_mode_fence.py` | NEW | MINE (the two NEW test files + the absent-config pin test, by ruling — no other existing test file is touched) |
| A | `daemon/config.py` (the `live_views.standalone.*` keys) · `daemon/__main__.py` (the role dispatch) · `daemon/tools/_systemctl_guard.py` + `daemon/tools/bash.py` (the guard tables) · `daemon/tools/live_views.py` (the truthful `view_link` envelope, Q3) | EDIT | MINE (the brief's list + Q3's ruling) |
| A | `docs/guidelines/guideline-absent-config-neutral.md` (the exception-table rows + TOKEN pins + the register re-stamp) · `tests/unit/test_guideline_absent_config_neutral_pins.py` (`EXPECTED_PIN_COUNT`) | EDIT | MINE (Q2's ruling) |
| B | `daemon/api.py` — the mount-site fence edit | EDIT — DEFERRED | FIX-LANE-OWNED until the merge lands; the overlap is reported BY FILE PATH, never edited early |
| — | `daemon/routers/live_views.py`, `daemon/services/live_view_interactive_service.py`, the fix lane's tests | NOT TOUCHED | FIX-LANE-OWNED (tip `965187724`) |
| — | `tests/unit/services/test_live_view_qa_render.py`, `tests/unit/routers/test_live_view_interactive_csp.py` | NOT TOUCHED | NO-TOUCH list |
| — | `.agents/tester/PACKS.md` | **NOT OURS** — the tester's file (one editor per file); the tester's leg registers both new phase-A unit-test files AND its own proof pack | phase A RECORDS the two paths for the tester; no edit is planned here |

## 7. Risks + mitigations

| # | Risk | Mitigation |
|---|---|---|
| R1 | A later include is inserted before the refusal router ⇒ the main silently un-fences | The route-table ORDER is a pinned test assertion (refusal index < live-views router index < SPA catch-all index) — LEG 1 |
| R2 | Phase B lands on a stale `daemon/api.py` (fix lane unmerged) ⇒ merge collision | B is DEFERRED; its precondition is the fix lane's merge sha on `origin/latest`; any earlier need is reported by path |
| R3 | The slim factory imports `daemon.api` ⇒ the module-level `app = create_app()` (twice, `:8308`/`:8311`) builds the FULL main app inside the public process | The standalone module MUST NOT import `daemon.api`/`daemon.manager`; the role test snapshots `sys.modules`; a leak is a FINDING to report, not a silent pass — **AC13** |
| R4 | Base-URL drift after the flip ⇒ every minted customer link is a well-formed 410 | The tripwire reads the post-restart runtime value and fires LOUD + non-blocking; the flip is a main restart at the ceremony |
| R5 | A version-skew window at the promote (two processes, one artifact) | `.wants` + `PartOf=` bring both up on the new `current/`; a mismatch ⇒ 503 `stale-version`, alive, loud — the pipeline legs are the other planner's |
| R6 | The fleet reservation pool leaks; a second daemon-sized process has no headroom | Pre-register/reserve BEFORE the first boot; the unit's kernel `MemoryMax` is the real lever; boot after the fan-out drains; a guard refusal is a finding, not a defect |
| R7 | The public process holds the main's DB credential + `SYSTEM_ENCRYPTION_KEY` | The env allow-list keeps the LLM proxy key out; a reduced DB role is NOT reachable under this shape (standing residual; the minimal separate service is the follow-on hardening) — the D8 security read carries it |
| R8 | Port 9850 reachability: ufw default-deny; per-node allow rules are an OPERATOR act; the node source range is not in the repo | Named as an operator act in the runbook; the port's protection is the edge vhost + the passcode gate + the per-view write token — NOT loopback |
| R9 | The wrapper's path vs the release pointer (`current/` is re-pointed at every promote) | The wrapper lives at the INSTALL ROOT (stable across the flip) — deviation D-3; the release-pointer path is UNVERIFIED against the install-dir guard |
| R10 | `scripts/stop-ensemble.sh` classifies `ensemble-prod` by path and TERMs it as OWNED | With `PartOf=` the views unit is already stopped when the main stops ⇒ the kill is a no-op; verified in LEG 6/7, not by code |
| R11 | The standalone's RSS under the slim lifespan is UNMEASURED | Measure at the first boot; `MemoryMax=1600M`; an OOM of the public process = the public surface down until restart (one-way `PartOf` — the main survives) |
| R12 | The edge route's scope and the FINAL allow-list (`/views/public`, one line, sha256 `f6bc7498…f04d`) disagree ⇒ the edge exposes more than the allow-list | LEG 8 exists for exactly this; the allow-list is FINAL, so a disagreement is an AMEND to the edge artifact, not to the scope file |
| R13 | The main's `/views/livez` returns `roots` (`:8256-8262`) — an enumeration oracle | `/views/livez` is EXCLUDED from the public role (the standalone's health is a NEW route outside the prefix); the main's copy is main-only and stays behind the operator's auth |
| R14 | A claim-surface service leaks into the public process on a later main-lifespan edit | Structural separation (a different lifespan function) + the started-set test + the `sys.modules` snapshot (R3) |
| R15 | A host-wide `boot_sweep` reached from the public process ⇒ it would stop the MAIN's live tool lanes | The role-scoped lifespan MUST NOT call it — phase A's criterion A1; the unit also sets `ENSEMBLE_RAM_GUARD=0` |
| R16 | A metrics-listener port collision (the port derives as MAIN PORT + 1) ⇒ the loser SILENTLY loses its listener and keeps running | The standalone MUST NOT start the metrics listener — phase A's criterion A2; the allowlist test asserts the listener is ABSENT, not that the port is free |

## 8. Deviations from the architect (and why)

**All six are ACCEPTED by the leader (2026-12-12).**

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
2. The edge route ARTIFACTS (server block / ingress stanza, the DNS instruction, the TLS certificate act) — the data-center-scripts lane + operator acts; phase A contributes only the REQUIREMENTS (D6).
3. The promote, the base-URL flip act, the main restart that the flip requires — the Emperor's ceremony.
4. The fix lane's files (the live-views router, the interactive service, their tests, the `connect-src` floor, the browser harness) and `daemon/api.py` until its merge lands.
5. The live install's config and units — this plan produces ARTIFACTS only (never applied).
6. New packaging, a second artifact, a split of `daemon.config`, a reduced DB role (the "separate minimal service" follow-on).
7. Token rotation as an HTTP endpoint (it stays an agent-side tool, main-only).
8. Stargate relay work (ENSEMBLE-26) — compatible by construction; no rework.
9. The `/api/info` non-mount, the `roots` drop and the health truthfulness of the PUBLIC listener — those ARE phase A deliverables (§2 A7); the MAIN's own `/views/livez` shape beyond the fenced state is phase B.
10. `.agents/tester/PACKS.md` — the tester's file; phase A records the two new test paths for the tester instead.
11. D9 and D10 — the other planner's.

## 10. The Q1–Q4 rulings (leader-ruled 2026-12-12)

| # | Item | Ruling | Where it lands |
|---|---|---|---|
| Q1 | `.agents/tester/PACKS.md` | **NOT OURS** — the tester's file (one editor per file); the tester's leg registers both new phase-A unit-test files AND its own proof pack | phase A S9 RECORDS the two paths — `tests/unit/test_standalone_mode_fence.py` and `tests/unit/test_standalone_public_role.py` — for the tester to register. **No PACKS.md edit is planned.** |
| Q2 | `docs/guidelines/guideline-absent-config-neutral.md` + `tests/unit/test_guideline_absent_config_neutral_pins.py` | **OURS** | phase A **S10** (the exception-table rows for the new `live_views.standalone.*` knobs — absent ⇒ NEUTRAL — plus TOKEN pins for the new config fields), **S11** (the pin-register re-stamp IN THE SAME change if any pinned TOKEN is reworded or removed), **S12** (`EXPECTED_PIN_COUNT` → the new count in the pin test; the constant is asserted with `==`, so it changes WITH the register and is never silently loosened) |
| Q3 | `daemon/tools/live_views.py:293-295` / `:319-324` | **OURS** (the `view_link`/`view_write` tools — NOT the fix lane's `daemon/tools/live_view_qa.py`) | phase A **S13** — fix the misleading envelope that reports a disabled subsystem as a missing `SYSTEM_ENCRYPTION_KEY` |
| Q4 | `daemon/tools/bash.py` | still open — verify first (the matcher lives in `_systemctl_guard.py` and is imported at `:37-43`) | phase A S7 — edit only if the reuse path needs it |

## 11. UNVERIFIED (honestly marked — not filled by re-derivation)

1. The live process's CWD / `ENSEMBLE_CONFIG` (census §0(e)) — affects which config file a second process reads; owned by the parallel act.
2. The edge artifacts' content (the server block / ingress stanza, the DNS instruction, the TLS requirement) is the data-center-scripts lane's; phase A contributes only the REQUIREMENTS it must satisfy (D6).
3. The main's effective env list is EMPTIED by the `10-zero-env-reset.conf` drop-in ⇒ the main's role must come from the SHARED yaml, and the ROLE is the one field read post-merge from the environment (the documented tier); the exact operator wiring for the main's fence arm is an operator/ceremony act.
4. The standalone's RSS under the slim lifespan; the fleet reservation headroom (the pool leaks).
5. The stop-script classification path and the install-root wrapper path against the install-dir guard.
6. Whether the main's `/views` content routes are mounted today when `live_views.enabled=false` (the census records a uniform-404 collapse, not a conditional mount) — phase B VERIFIES, does not assume.
7. The fix lane's branch tips MOVE; the reviewed merge sha is a precondition, never a remembered tip.
8. The ufw source range for the port is operator-supplied and not in the repo.
9. The exact shape of the boot sweep's unit-prefix filter and the metrics listener's contention behaviour — the two criteria (A1, A2) are stated from the measured findings; their implementation sites are confirmed at edit time.

## 12. What this plan waits for

- **Phase B** waits for the fix lane's merge on `origin/latest` (the sha is recorded at landing).
- **The cut** waits for the D7 legs (the other planner's matrix), the operator's unit install, and the Emperor's ceremony.
- **This plan** waits for nothing further from the leader: the D-labels and Q1–Q4 are ruled (2026-12-12). The only open items are the operator acts and the fix lane's merge.
