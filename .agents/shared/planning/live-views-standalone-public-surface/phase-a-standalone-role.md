# Phase A — the STANDALONE PUBLIC ROLE

**Plan item:** ENSEMBLE-53 · **Job:** `ce89f06a-b321-44ff-8929-7114f0582d48` · **Board:** `wi-d4cd7ddc`
**Branch:** `feature/live-views-standalone-public-surface` · **Base:** `origin/latest` @ `56de0a81` · **Worktree:** `/home/nea/ensemble-src-wt-live-views-standalone-public` · **Date:** 2026-12-12
**Status:** PLAN (staged release, not promoted). Markdown only — no code, no commits, no installs, no binds.
**Sibling artifacts (cite, do not duplicate):** `plan.md` (the master) · `phase-b-main-fence.md` (the fence; the `daemon/api.py` edit) · `proofs-and-release.md` (the D7 matrix — **another planner's**).

---

## 1. Objective

Phase A builds the SECOND PROCESS: the same promoted artifact, started under a role marker, running a role-scoped lifespan that serves the public live-views family at the SAME `/views/public` prefix and NOTHING else, on `192.168.1.151:9850` — plus its config surface, its guard-table rows, the exec wrapper and the unit artifact, the docs, and the two NEW test files.

Phase A also builds the **modules** phase B mounts: the role resolver and the refusal router. The MOUNT of the refusal router is phase B's `daemon/api.py` edit (deferred).

## 2. Files touched (ownership check applied)

| File | Action | Ownership note |
|---|---|---|
| `daemon/services/standalone_mode.py` | **NEW** — the pure role resolver + the mint-base tripwire function | NEW — mine |
| `daemon/routers/live_views_fenced.py` | **NEW** — the prefix-first refusal router | NEW — mine |
| `daemon/standalone_public_app.py` | **NEW** — the slim app factory + the role-scoped lifespan + the reduced health route + the `[STARTUP-MANIFEST]` line + the version-parity gate (the module NAME is this plan's proposal) | NEW — mine |
| `daemon/config.py` | EDIT — the `live_views.standalone.*` keys + Field descriptions that EXPOSE each absent-config resolution | MINE (the brief's list) |
| `daemon/__main__.py` | EDIT — the role dispatch (which app factory, which bind, which boot steps) | MINE (the brief's list) |
| `daemon/tools/_systemctl_guard.py` | EDIT — `ensemble-views` into `LIVE_NAME_PATTERNS` (`:202-208`), `9850` into `MEANINGFUL_PATH_PATTERNS` (`:211-215`) | MINE (the brief's list) |
| `daemon/tools/bash.py` | EDIT only if the reuse path needs it (the matcher is imported at `:37-43`) — verify, do not assume | MINE (the brief's list) |
| `scripts/systemd/ensemble-views` | **NEW** — the exec wrapper (explicit per-variable env allow-list) | NEW — mine (ARTIFACT only, never applied) |
| `scripts/systemd/ensemble-views.service` | **NEW** — the unit artifact | NEW — mine (ARTIFACT only, never applied) |
| `docs/guidelines/guideline-live-views-standalone.md` | **NEW** — a config-armed feature owes a guideline: every absent-config resolution, the post-merge tier, the tripwire tokens, the health states | NEW — mine |
| `docs/runbooks/live-views-standalone.md` | **NEW** — install / enable / flip / disable / rollback; the operator acts | NEW — mine (cross-reference pointers in the two existing live-views runbooks are optional) |
| `tests/unit/test_standalone_public_role.py` | **NEW** — the standalone-role test file | NEW — mine (the ONLY standalone test file) |
| `tests/unit/test_standalone_mode_fence.py` | **NEW** — the fence test file (the resolver, the refusal router, the tripwire; phase B adds the mount-level assertions) | NEW — mine (the ONLY fence test file) |
| `daemon/api.py` | **NOT TOUCHED** | FIX-LANE-OWNED (phase B, deferred) |
| `daemon/routers/live_views.py`, `daemon/services/live_view_interactive_service.py` | **NOT TOUCHED** | FIX-LANE-OWNED (tip `965187724`) |
| `tests/unit/services/test_live_view_qa_render.py`, `tests/unit/routers/test_live_view_interactive_csp.py` | **NOT TOUCHED** | NO-TOUCH list |
| `.agents/tester/PACKS.md`, `docs/guidelines/guideline-absent-config-neutral.md`, `tests/unit/test_guideline_absent_config_neutral_pins.py`, `daemon/tools/live_views.py` | **NOT TOUCHED** — reported by path (plan.md §10 Q1–Q3) | ownership UNCONFIRMED |

## 3. Steps

| # | Step | Done when |
|---|---|---|
| **A1** | **The config surface** (`daemon/config.py`): `live_views.standalone.role` (per-process), `live_views.standalone.public_base_url` (SHARED — both processes must agree on the public origin), `live_views.standalone.public_host` + `public_port` (the bind; NEVER `DAEMON_PORT` — the install yaml would shadow it). The ROLE is read POST-MERGE from the environment (a documented tier: yaml beats env for every other key — `config.py:10713-10725` / `:10734-10737`, and the install yaml is shared by both processes ⇒ the role cannot be a shared yaml value). Each Field description STATES the absent-config resolution. | the keys resolve; absent role ⇒ NEUTRAL; absent port ⇒ the public role refuses to start with a loud refusal (exit 78), never a silent default port |
| **A2** | **The resolver** (`daemon/services/standalone_mode.py`): pure; role ∈ {`main-fenced`, `public-surface`, `None`}; `fenced`; the shared public base; the stable token `LIVE_VIEWS_PUBLIC_SURFACE_FENCED`; and the mint-base tripwire (pure): compare the POST-RESTART RUNTIME value against the expected public origin ⇒ LOUD, NON-BLOCKING `LIVE_VIEWS_MINT_BASE_MISMATCH` (or `..._UNSET`); never raises. | unit-testable with no daemon state; the tripwire reads the runtime value, not the config file |
| **A3** | **The refusal router** (`daemon/routers/live_views_fenced.py`): prefix-first — matches `/views/public` and everything under it; 410 GONE + `{"error":"live_views_public_surface_fenced","reason_token":"LIVE_VIEWS_PUBLIC_SURFACE_FENCED","serving":false}` + `Cache-Control: no-store` + its OWN headers + **NO page-shaped CSP** + a WARN log line carrying the token. It is deliberately public-tagged so an anonymous client gets the 410, never an auth redirect. | the router answers the whole namespace in a bare `FastAPI()` harness (the MOUNT is phase B) |
| **A4** | **The slim app factory** (`daemon/standalone_public_app.py`): its OWN middleware stack — **NO app-wide `CORSMiddleware`** and no auth middleware that would redirect; it mounts ONLY the public allow-list (census §11) at the SAME `/views/public` prefix — the public passcode lane, the board page, the gate-free mermaid alias and the interactive endpoints (`/views/public/interactive/{view_id}/{state,answer,commit,notify}`) — plus the reduced health route. NO `api_router`, NO SPA catch-all, NO private lane, NO metrics, NO `/api/info`, NO `/docs`. `/views/livez` on the public listener drops `roots` (the enumeration oracle) and exposes only `{status, role, enabled, stale, serving}`. `live_views.enabled=false` ⇒ NOTHING of the `/views` family is mounted and the health route answers 503 `disabled`. | the route inventory of the public app == the public half; the negative families (census §12) are absent |
| **A5** | **The role-scoped lifespan** (same module): constructs ONLY the SQLAlchemy engine, the board shim (`.board_service` + the project-workdir resolvers), `LiveViewsService` (with the ROLE OVERLAY for the serving base), `ViewPasscodeService` + cipher, `LiveViewInteractiveService`, and an **ENQUEUE-ONLY** `JobQueueService` on `app.state` (without it `/notify` drops the creator notification). It starts NOTHING else: no worker pool, no `JobQueueMgmtService`, no `JobProcessor`, no `InstanceManager`, no upgrade-journal sweep, no metrics listener, no code-server, no source adapters, no message recovery, no LLM client. It emits ONE `[STARTUP-MANIFEST] role=public services=[…]` line naming every started service. **The version-parity gate**: own `__version__` vs the main's `/livez` version + the inode-vs-pointer check ⇒ mismatch ⇒ 503 `stale-version` at the REQUEST level, the process STAYS ALIVE, loud log; main unreachable ⇒ keep serving (health 200 with `main_reachable:false`); DB unreachable ⇒ 503 `db-unreachable`. | the started set == the allowlist; a service added to the main's lifespan tomorrow cannot leak in (structural: a different lifespan function) |
| **A6** | **The role dispatch** (`daemon/__main__.py`): after `load_config()`, resolve the role; the public role ⇒ the slim factory, its own bind (host/port from the standalone keys), and the main-only boot steps SKIPPED (the boot stale-subprocess sweep, the adoption/journal logic — never `launcher.sh`); the main role ⇒ today's path, unchanged. The role marker is an environment variable; the sweep guard is pinned to `0` explicitly. | the main's boot path is byte-unchanged for the main role; the public role never reaches the sweep |
| **A7** | **The guard tables** (`daemon/tools/_systemctl_guard.py`, and `bash.py` only if needed): add the unit name and the port ⇒ `systemctl stop ensemble-views.service` and a kill on 9850 are refused by the agent tools. | the guard refuses both, and the main's existing protections still hold |
| **A8** | **The artifacts** (NOT applied): `scripts/systemd/ensemble-views` (the exec wrapper: an EXPLICIT per-variable env allow-list — never a glob; the LLM proxy key kept OUT; exec `current/ensemble-prod`) and `scripts/systemd/ensemble-views.service` (`PartOf=` + `After=` + `[Install] WantedBy=ensemble-main.service`; NO `Requires=`/`BindsTo=`; `Type=simple`; one uvicorn worker; the bind; `MemoryHigh=1G`/`MemoryMax=1600M`/`CPUQuota=200%`; `RestartPreventExitStatus=75 78`; `SuccessExitStatus=143`; `KillMode`; `TimeoutStopSec=90`; NO `EnvironmentFile=`; NO `launcher.sh`; the sweep guard pinned to `0`). | `systemd-analyze verify` passes offline; the wrapper's env list has no glob and no LLM proxy key |
| **A9** | **The docs + the tests**: the new guideline (every absent-config resolution documented AND exposed; the post-merge tier; the tripwire tokens; the health states) and the new runbook (the operator acts: the unit install, the fleet reservation, the ufw allow rules, the flip + the main restart, the disable, the rollback). The two NEW test files — no existing test file is edited. | the guideline resolves each absent key to a stated behaviour; the runbook names the operator acts |

## 4. Acceptance criteria

| # | Criterion | How it is checked |
|---|---|---|
| AC1 | The started set EQUALS the public allowlist (no claim surface) | the role test: `set(started) == PUBLIC_ALLOWLIST` |
| AC2 | The mounted route set == the public half + the health route (no `/api/*`, no SPA catch-all, no private lane, no `/docs`, no `/api/info`) | the role test's route inventory |
| AC3 | NO CORS header on ANY public response (no ACAO / ACAC / allow-methods / allow-headers / `vary: origin`) | the role test over the public route set; the standalone mounts no CORS middleware |
| AC4 | The ONLY cookie is the path-scoped `view_grant` (no `Path=/`, no prefix-wide path, no `Domain=`); the per-view BEARER TOKEN is the only thing a write carries | the role test's `Set-Cookie` inventory |
| AC5 | Grant semantics unchanged: field `code` (NOT `passcode`); a wrong code consumes one strike; a missing/empty code consumes none; success ⇒ 303 + the path-scoped cookie | the role test against the mounted public router |
| AC6 | Health truthfulness: 200 serving / 503 disabled (not 404) / 503 degraded / 503 stale-version / 503 db-unreachable / 200 with `main_reachable:false`; the anonymous body carries `{status, role, enabled, stale, serving}` and NOTHING else (no version, no base, no root names, no `roots`) | the role test's health matrix |
| AC7 | Version parity: equal ⇒ serve; mismatch ⇒ 503 `stale-version`, the process alive, the PID unchanged, a loud log; the main down ⇒ still serving | the role test (the live skew is LEG 5) |
| AC8 | The refusal router: 410 + the three required keys + `no-store` + NO page-shaped CSP + a WARN line carrying the token | the fence test file |
| AC9 | Neutrality: the role absent ⇒ today's behaviour everywhere (no fence, no mount change) | the fence test file |
| AC10 | The tripwire: the runtime mint base ≠ the expected public origin ⇒ LOUD, non-blocking `LIVE_VIEWS_MINT_BASE_MISMATCH` (or `..._UNSET`); never raises | the fence test file |
| AC11 | The guard tables refuse the new unit name and the new port | the guard's own unit path |
| AC12 | The unit artifact states no `EnvironmentFile=`, no `Requires=`/`BindsTo=`, one worker, the limits, the exit codes; the wrapper's env allow-list has no glob and no LLM proxy key | the artifact review + `systemd-analyze verify` |
| AC13 | The import graph of the public process does NOT reach `daemon.api` (the module-level `app = create_app()` builds the full main app twice) or `daemon.manager` | the role test snapshots `sys.modules`; a leak is a FINDING to report, not a silent pass |

## 5. The D7 legs this phase closes

| D7 leg (name = the stable key; the number is as of `proofs-and-release.md` §A.0 read 2026-12-12) | What phase A supplies |
|---|---|
| **LEG 2 — the standalone serves the public set and nothing else** | the mounted route set, the `[STARTUP-MANIFEST]` started set, the health surface, the deny-list behaviour |
| **LEG 3 — foreign-origin / CORS on the standalone** | the middleware stack without CORS, the cookie posture, the unchanged strike semantics |
| **LEG 5 — shared DB + shared version** | the version-parity gate (503 stale-version, alive, loud), the main-down survival, the DB-unreachable refusal |
| **LEG 6 — boot/restart safety + failure isolation, both directions** | the unit artifact (a separate unit ⇒ a separate cgroup ⇒ no mutual reap) and the role-scoped lifespan |
| **LEG 7 — the unit artifact** | the dependency semantics (restart-together, NOT failure-coupled) and the env posture |
| **LEG 4 — the end-to-end write flow on the new port (browser-real)** | the SURFACE only: the served prefix, the token-carrying write path, the no-CORS posture. The harness is the FIX LANE's — reused as-is, never rewritten (LEG 4's own precondition) |
| LEG 1 (the main refuses) | **phase B** |
| LEG 8 (census-vs-edge-scope) | the census (D1) + the edge lane (D6); phase A supplies the served set it is compared against |

## 6. Risks carried into the implementation

- The import-graph leak (AC13) is the one that would silently import the whole main into the public process — measure it, report it.
- The fleet reservation pool leaks: the unit's reservation is established BEFORE its first boot, and that boot waits for the fix lane's fan-out to drain the pool. A guard refusal is a fleet-budget fact, not a defect in the work.
- The wrapper path vs the release pointer (`current/` is re-pointed at every promote) — the wrapper belongs at the install root (deviation D-3 in `plan.md`); the install-dir guard is UNVERIFIED.
- The role tier (post-merge env) is the ONE documented precedence exception ⇒ it must be exposed in the config surface and the guideline, and it must never be applied to a second field.

## 7. Out of scope for phase A

The `daemon/api.py` mount-site edit (phase B) · the edge route/DNS/TLS/ufw (the data-center-scripts lane + operator acts) · the promote, the flip and the unit install (the Emperor's ceremony) · the D7 matrix and the release mechanics (the other planner's) · the fix lane's files and its browser harness · new packaging / a second artifact / a reduced DB role · the `.views-fence.json` sidecar (deviation D-5) · the `roots`-dropping and `/api/info` behaviour of the MAIN's own `/views/livez` (phase B).

## 8. What phase A waits for

Nothing in-repo. The first BOOT waits for the operator's unit install and the fleet reservation; the cut waits for the D7 legs and the Emperor's ceremony. The PACKS.md registration rows and the absent-config ledger rows are pending the leader's ownership call (`plan.md` §10).
