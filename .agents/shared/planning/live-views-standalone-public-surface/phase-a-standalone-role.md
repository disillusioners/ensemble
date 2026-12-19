# Phase A — the STANDALONE PUBLIC ROLE

**Plan item:** ENSEMBLE-53 · **Job:** `ce89f06a-b321-44ff-8929-7114f0582d48` · **Board:** `wi-d4cd7ddc`
**Branch:** `feature/live-views-standalone-public-surface` · **Base:** `origin/latest` @ `56de0a81` · **Worktree:** `/home/nea/ensemble-src-wt-live-views-standalone-public` · **Date:** 2026-12-12
**Status:** PLAN ARTIFACT **at authoring** — nothing was implemented then; **PHASE A HAS SINCE LANDED AND BEEN PUSHED — tip `b5b6df2d8` on `feature/live-views-standalone-public-surface`** (`8d65ef985` → `76d6989de` → `9fc2b3f39` → `54c43dc53` → `b5b6df2d8`) — the modules, the config surface, the wrapper, the unit artifact, the docs and the three test files are AT THE TIP; **nothing is merged, tagged, staged or promoted — NO promote**, NO live-install/systemd/DNS/ufw writes, NO port bindings.
**Sibling artifacts (cite, do not duplicate):** `plan.md` (the master) · `phase-b-main-fence.md` (the fence; the `daemon/api.py` edit) · `proofs-and-release.md` (the D7 matrix — **another planner's**).

> **READ FIRST — the two artifacts this phase MUST be consistent with.**
> `phase-b-main-fence.md` (the fence, COMPLETE) fixes the config key shape, the resolver API and the mount matrix. This phase BUILDS ON THAT API — it does not invent a parallel one. The reconciliation points are called out inline as **[RECONCILE-B]** and are also collected in §2.4.
> `proofs-and-release.md` owns the D7 leg numbers, the release mechanics and the ceremony packet. This phase names the legs it supplies and does NOT restate their steps.

---

## 1. Objective

Phase A builds the SECOND PROCESS: the same promoted artifact, started under a role marker, running a role-scoped lifespan that serves the public live-views family at the SAME `/views/public` prefix and NOTHING else, on `192.168.1.151:9850` — plus its config surface, its guard-table rows, the exec wrapper and the unit artifact, the docs, and the NEW test files.

Phase A also builds the **modules** phase B mounts: the role resolver and the refusal router. The MOUNT of the refusal router is phase B's `daemon/api.py` edit (deferred behind the fix lane's merge).

**The Emperor's words (the release this phase serves):** *"i want the main system (www.ensem.dev) will in private access only (via private network or VPN if need) and the public part serve in different domain and port, we will config proxy to serve with dns 'view.ensem.dev'"*. The split must LAND FIRST — while the public surface rides the main's port, privatizing that port takes the public surface down with it.

---

## 2. Files touched (ownership check applied)

### 2.1 The table

| File | Action | Ownership note |
|---|---|---|
| `daemon/services/standalone_mode.py` | **NEW** — the role resolver (phase B's API), the fence token, the mint-base tripwire, the trusted-front scheme resolver | NEW — mine (phase B's file table says "the resolver + the tripwire function come from phase A") |
| `daemon/routers/live_views_fenced.py` | **NEW** — the prefix-first refusal router | NEW — mine (phase B mounts it; phase B does not edit it) |
| `daemon/standalone_public_app.py` | **NEW** — the slim app factory + the reduced health route at the main's path (`/views/livez`, §4.4) + the `[STARTUP-MANIFEST]` line + the version-parity gate (the module NAME is this plan's proposal) | NEW — mine |
| `daemon/standalone_public_lifespan.py` | **NEW** — the role-scoped lifespan as a SEPARATE module from the app factory (so the "the main lifespan's body is unreachable" property is structural at the FILE level, not merely at the function level) | NEW — mine |
| `daemon/config.py` | EDIT — the flat `standalone_*` fields on `LiveViewsConfig` + the `trusted_front` anchor + Field descriptions that EXPOSE each absent-config resolution | MINE (the brief's list). **Concurrently-edited by other lanes** ⇒ every pin is TOKEN-form (§6.4) |
| `daemon/__main__.py` | EDIT — the role dispatch (which app factory, which bind, which boot steps) | MINE (the brief's list) |
| `daemon/tools/_systemctl_guard.py` | EDIT — `ensemble-views` into `LIVE_NAME_PATTERNS` (`:202-208`), `9850` into `MEANINGFUL_PATH_PATTERNS` (`:211-215`), and the third family list `_ENSEMBLE_TOKEN_RE` (`:678-680`) | MINE (the brief's list) |
| `daemon/tools/bash.py` | EDIT only if the reuse path needs it (the matcher is imported — verify, do not assume) | MINE (the brief's list) |
| `daemon/tools/live_views.py` | **EDIT — the truthful `view_link` envelope** (ASSIGNED TO PHASE A by the planner; see §9.4). NOT fix-lane-owned ⇒ the edit may be planned | MINE (assigned) |
| `daemon/tools/board_link.py` | **EDIT — the same truthful envelope** on the twin surface (see §9.4) | NOT named in the fix lane's file list ⇒ MINE, with the report-by-path caveat in §9.4 |
| `scripts/systemd/ensemble-views` | **NEW** — the exec wrapper (explicit per-variable env allow-list) | NEW — mine (ARTIFACT only, never applied) |
| `scripts/systemd/ensemble-views.service` | **NEW** — the unit artifact | NEW — mine (ARTIFACT only, never applied) |
| `docs/guidelines/guideline-live-views-standalone.md` | **NEW** — a config-armed feature owes a guideline: every absent-config resolution, **the two tier rules and the invariant (the role and the bind are ENV-ONLY; the trusted front lets the yaml serve as a shared default under the env tier; the shared yaml NEVER DEFEATS the environment tier)**, the post-merge tier for the shared base, the tripwire tokens, the health states | NEW — mine |
| `docs/runbooks/live-views-standalone.md` | **NEW** — install / enable / flip / disable / rollback; the operator acts | NEW — mine (cross-reference pointers in the two existing live-views runbooks are optional) |
| `tests/unit/test_standalone_public_role.py` | **NEW** — the standalone-role test file | NEW — mine |
| `tests/unit/test_standalone_mode_fence.py` | **NEW** — the fence test file (the resolver, the refusal router, the tripwire; phase B adds the mount-level assertions) | NEW — mine (phase B's file table: "EDIT (the NEW file from phase A)") |
| `tests/unit/test_standalone_mode_mint_base.py` | **NEW** — the mint-base / tripwire test file | NEW — mine (the architect's file list names it) |
| `daemon/api.py` | **NOT TOUCHED** | FIX-LANE-OWNED (phase B, deferred) |
| `daemon/routers/live_views.py`, `daemon/services/live_view_interactive_service.py` | **NOT TOUCHED** | FIX-LANE-OWNED (tip `965187724`) |
| `daemon/routers/live_view_interactive.py`, `daemon/services/live_view_qa_render.py` | **NOT TOUCHED** | FIX-LANE-OWNED |
| `daemon/tools/view_write.py` | **NOT TOUCHED** — see §9.4 for the report-by-path | FIX-LANE-OVERLAPPED (`sonic/iqa-fence` tip `bdc2ee24e`, +200 plus a new fence test) |
| `tests/unit/services/test_live_view_qa_render.py`, `tests/unit/routers/test_live_view_interactive_csp.py` | **NOT TOUCHED** | NO-TOUCH list |
| `.agents/tester/PACKS.md`, `docs/guidelines/guideline-absent-config-neutral.md`, `tests/unit/test_guideline_absent_config_neutral_pins.py` | **SPLIT OWNERSHIP:** PACKS.md **NOT TOUCHED** (the tester's file — one editor per file); the guideline + the pins test **EDIT — MINE** (Q2's RULING STANDS: the absent-config ledger rows, the pin re-stamp and the `EXPECTED_PIN_COUNT` change ARE this plan's work — step **A17**; the exact row text, the exact §3 rows, the exact §7 pins and the re-stamp arithmetic are in §6.4) | the guideline + the pins test are MINE — **NEITHER IS FIX-LANE-OWNED** (the fix lane's three tips touch neither) ⇒ the edit does not cross the fix lane. **THE PROOF (A17):** the pins test parses the §7 register, asserts the pin count by `==` (`EXPECTED_PIN_COUNT`, 43 at the shipped tip), asserts the kind mix and resolves EVERY pin green ⇒ a missing pin, a stale count or a rewired token REDS it; the §3 rows are added in the SAME change as their pins (never rows without pins), because a row deletion is caught by REVIEW, not by the suite. **SEQUENCING, NOT OWNERSHIP:** the prod-fence-libpq-fix lane edits the same two files (`a9b14d262`, `8f242638b`) and the pin count is an `==` assertion ⇒ the re-stamp is taken from `--collect-only` AT THE SHIPPED TIP, after that lane's merges (§6.4) |

### 2.2 The FIX-LANE OWNERSHIP FACT (why the route-filter mechanism matters)

`daemon/routers/live_views.py` is now **FIX-LANE-OWNED** (the fix lane's CSP tip `965187724` is committed on branch `sonic/iqa-csp` and touches `daemon/routers/live_views.py` +191, `daemon/services/live_view_interactive_service.py` +43, `tests/unit/routers/test_live_view_interactive_csp.py` +513). **PHASE A MUST NOT EDIT IT.** This is why finding (A)'s route-filter mechanism is load-bearing rather than merely convenient: the standalone mounts the public half of that router WITHOUT touching the file. The fix lane also owns `daemon/routers/live_view_interactive.py` and `daemon/services/live_view_qa_render.py`.

**TEST-FILE NO-TOUCH LIST (explicit):** phase A's leg tests go in NEW FILES — with **ONE EXCEPTION, NAMED HERE SO IT IS FINDABLE**: `tests/unit/test_guideline_absent_config_neutral_pins.py` is an **EDIT to an existing test file** (step **A17** — `EXPECTED_PIN_COUNT` 36 → 43; OURS by Q2's ruling, and it is NOT on the fix lane's list). Beyond that exception, we do **NOT** touch `tests/unit/services/test_live_view_qa_render.py` (touched by one lane and committed by another — the lost-diff shape the fix lane has already ordered) NOR `tests/unit/routers/test_live_view_interactive_csp.py`.

### 2.3 The overlaps, reported BY FILE PATH

| Overlapping file | Who else touches it | What I report |
|---|---|---|
| `daemon/routers/live_views.py` | fix lane (`sonic/iqa-csp` tip `965187724`) | **NO EDIT.** The standalone mounts the public half via the route filter (§4). The `X-Forwarded-Proto` hardening at `:1653` is therefore **NOT phase A's** — see §11.6 |
| `daemon/routers/live_view_interactive.py` | fix lane | **NO EDIT.** The interactive router is mounted whole (all four of its routes are public-prefixed) — no filter needed, and no edit |
| `daemon/tools/view_write.py` | fix lane (`sonic/iqa-fence` tip `bdc2ee24e`, +200, plus a new fence test) | **NO EDIT.** Its `enabled` check at `:368` already distinguishes the disabled case and it carries no cipher envelope ⇒ no change is needed there (§9.4) |
| `daemon/api.py` | phase B (deferred behind the fix lane's merge) | **NO EDIT.** The main-side tripwire wiring and the main's `/views/livez` bodies are phase B's; phase A ships the tripwire FUNCTION |
| `daemon/services/view_passcode_service.py` | — | **NO EDIT.** The XFF trust knob is the file's own follow-up ticket (`:1840-1848`: *"a separate commission … do not introduce it inline"*) ⇒ the trusted-front anchor phase A ships covers the SCHEME chain only; the XFF-topology half stays with that ticket (§11.5) |

### 2.4 [RECONCILE-B] — the reconciliations with `phase-b-main-fence.md`

**(a) The config key shape is phase B's, not mine.** The role knob is a **FLAT field on `LiveViewsConfig`** named `standalone_role`, whose env var is `ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE` (`LiveViewsConfig.model_config = SettingsConfigDict(env_prefix="ENSEMBLE_LIVE_VIEWS_")`, `daemon/config.py:6376`; the field list starts `:6378`). It is NOT a nested `standalone:` block: there is **no `env_nested_delimiter` anywhere in `daemon/`** (grep: zero hits), so a nested sub-model reads NO env var here — `ENSEMBLE_LIVE_VIEWS_STANDALONE__ROLE` resolves to `None` (measured against this worktree's own `.venv` pydantic-settings). A nested sub-model DOES accept a yaml-shaped init kwarg (`LiveViewsConfig(standalone={"role":"public"})` works — measured) because `load_config` passes the yaml block as init kwargs — but an env var is the only per-process channel that matters here. **⇒ THE FLAT FIELD IS THE ONLY SHAPE THAT GIVES THE ROLE AN ENV VAR.** **⇒ AND THE ROLE IS HONOURED ONLY FROM THAT ENV TIER — THE SHARED `config.yaml` CANNOT SELECT IT (§6.1).** This phase uses phase B's key and env var name verbatim so the two artifacts describe ONE system.

**The resolver API is phase B's, and phase A builds on it:** `daemon/services/standalone_mode.py` exposes `ROLE_MAIN_FENCED` / `ROLE_PUBLIC_SURFACE` / `FENCE_REASON_TOKEN` / `STANDALONE_ROLE_ENV_VAR`, plus a frozen `StandaloneMode` dataclass with `resolve_standalone_mode()`, a **pure** `resolve_role(env_value, yaml_value)` and **one impure** `read_role_from_env(env)`. Phase A adds two functions to that module and changes no existing signature: the mint-base tripwire (§8.4) and the trusted-front scheme resolver (§11.5). **THE ROLE IS HONOURED ONLY FROM THE ENV TIER (§6.1) — SO `resolve_role`'s YAML ARM NEVER SELECTS THE ROLE: a yaml-sourced role resolves to `None` (NEUTRAL) WITH A LOUD LOG, and the resolved role's SOURCE LABEL REPORTS `env` TRUTHFULLY (env-set roles are currently mislabelled `source=yaml`). **THE LABEL AND THE RAW PROVENANCE ARE TWO DIFFERENT THINGS: the LABEL function returns EXACTLY TWO VALUES — `env` or `none`, NEVER `yaml`; the resolver's RETURN carries the role's provenance in its `source` slot and THE RAW VALUE'S PROVENANCE in its THIRD slot (`raw_source` — `env` / `yaml` / absent), and THAT third slot is what the LOUD refusal line names.**

**Phase B's `fenced` semantics carry into the standalone's posture:** `fenced` means *"this app REFUSES the public surface"*. So `role=public-surface` on the **main** app also yields `fenced=True` — the main is not the public surface. The standalone's app mounts the public half and **never consults `fenced`**.

**(b) Phase B's mount matrix vs the standalone's own app.** **THE RATIFIED FENCE SHAPE (master A2 + D-1/C-a): in the FENCED MAIN the PUBLIC HANDLERS STAY MOUNTED** (the live-views router is **NOT split into halves** and is **NOT edited** — it is fix-lane-owned), **and the refusal router, mounted FIRST, consumes the WHOLE namespace for EVERY METHOD** (§12 step A3 states the two path shapes — the bare `/views/public` and `/views/public/{path:path}` — and the method-agnostic refusal). **⇒ THE GUARANTEE IS MOUNT ORDER, NOT THE ABSENCE OF A MOUNT.** **The standalone is NOT phase B's seam.** The standalone's app factory (`daemon/standalone_public_app.py`) does **not call** phase B's `_mount_live_views_surface(app, config)` at all: it mounts the **public half** of the live-views router via the route filter (§4) and does **NOT** mount phase B's refusal router — there is nothing to refuse, because it **IS** the public surface. Phase B's `public-surface` row describes the MAIN app misconfigured with the public role — a fail-closed degradation (the main would refuse its own public surface), **not** the standalone's normal posture. **The two artifacts are therefore not contradictory; they describe two different apps.** **⇒ THE STANDALONE'S FILTER (§4) IS NOT THE DROPPED SPLIT:** the dropped split is the MAIN's "construct the router in halves" (D-1/C-a, on the fix-lane-owned file); the standalone filters the route list **at include time, inside its own NEW module, without touching that file** — and the master keeps the standalone's served set at "the public set ∪ {`/views/livez`}" (C-g), which is exactly what the filter produces.

**(c) Phase B's `/views/livez` bodies.** Phase B encoded: `roots` is DROPPED in every role-aware shape and RETAINED in the neutral shape (byte-preservation of today's deployment wins). The standalone is role-aware ⇒ **its health body DROPS `roots`** (the enumeration-oracle correction the brief requires), and its `role` value is **`public-surface`**. The standalone's own health table is in §5.3 (the authoritative table — §9.1 carries only the additional points and points back at it).

**AGREED WITH THE MASTER (the master's A6 row now names `live_views.external_base_url` and states that there is NO `live_views.standalone.public_base_url` — the divergence this phase flagged is CLOSED):** the shared public base stays the EXISTING flat key `live_views.external_base_url` (`daemon/config.py:6382-6389`, env `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL`) — it is already flat, already env-populatable, already shared, and the resolver already reads it (`daemon/services/live_views.py:659-681`, tier 1 at `:769-771`). A second base key would be a second thing to keep in agreement. **The two artifacts now describe ONE system.**

---

## 3. The role mechanism

### 3.1 The role marker

| Item | Value | Why |
|---|---|---|
| Env var name | **`ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE`** | phase B's `STANDALONE_ROLE_ENV_VAR` (§2.4a). Flat field ⇒ the env prefix derives the name; there is NO hand-written name to drift |
| Values | `main-fenced` · `public-surface` · absent | phase B's `ROLE_MAIN_FENCED` / `ROLE_PUBLIC_SURFACE`; absent ⇒ `None` ⇒ NEUTRAL. **AND ONLY THE ENV TIER CAN SELECT IT — THE SHARED YAML CANNOT (§6.1)** |
| Who sets it | **the exec wrapper** (§7.3), from the unit's own `Environment=` line | the unit's `Environment=` is not secret-bearing; the wrapper passes it into the child's env allow-list |
| Tier | **THE ENVIRONMENT TIER ONLY — the env var is the role's ONE channel** | **THE ROLE IS HONOURED ONLY FROM THE ENVIRONMENT TIER (§6.1).** The shared `config.yaml` CANNOT SELECT THE ROLE: it is the ONE file BOTH processes read, so it is NOT A PER-PROCESS CHANNEL — a role line there would convert the MAIN into the public surface, and the operator's env var could not pull it back (an explicitly-passed init kwarg beats env — `daemon/config.py:11195-11200`; the precise rule, §6.2). **⇒ A YAML-SOURCED ROLE RESOLVES TO `None` (NEUTRAL) WITH A LOUD LOG — NEVER A WARNING THAT STILL DISPATCHES.** **THE RESOLVED ROLE'S SOURCE LABEL REPORTS `env` TRUTHFULLY** (env-set roles are currently mislabelled `source=yaml`). **THE BIND (rows 2–3) IS ENVIRONMENT-ONLY TOO — THERE IS NO YAML FALLBACK FOR IT EITHER (§6.1's rows 2–3); only `trusted_front` (row 4) keeps a yaml default.** |
| Fallback | **NONE — THERE IS NO YAML FALLBACK.** The env var absent ⇒ the role is `None` ⇒ **NEUTRAL** (and under the standalone's unit, the WRAPPER'S ROLE GUARD exits 78 — fail-closed, §7.3) | phase B's pure `resolve_role(env_value, yaml_value)` — **the signature is UNCHANGED, but the yaml arm NEVER selects the role: it resolves NEUTRAL with a LOUD log** (§6.1). **THE BIND HAS NO YAML FALLBACK EITHER (§6.1's rows 2–3)** |

**The precedence trap, stated once:** a `DAEMON_PORT=9850` in the unit would be **SILENTLY SHADOWED** by the install yaml's `daemon.port: 9797`. That is why the bind port is its own `standalone_bind_port` key (§6.1), never `DAEMON_PORT`.

### 3.2 The slim app factory

**New module `daemon/standalone_public_app.py`** — `create_public_surface_app(config, ...) -> FastAPI`. It is a SEPARATE factory; it never calls `create_app()`.

**Its middleware stack is EXPLICIT AND MINIMAL** — §10.1 states it in full. The short form: `HostCaptureMiddleware` (the resolver's tier-2 feeder — `daemon/api.py:7674` in the main), the trusted-front scheme middleware (§11.5), and **NOTHING ELSE**. **NO `CORSMiddleware`** (§10.1, clause 1). **NO auth middleware** (the public surface is anonymous; the passcode gate and the per-view write token are the credentials — §10.3, clause 3). **NO SPA catch-all, NO `api_router`, NO `/docs`, NO `/api/info`, NO metrics, NO `/vscode`.**

**Why a separate factory and not a flag on the main's app:** the main's `create_app()` registers the SPA catch-all (`daemon/api.py:8266`), `/api/info` (public-tagged at `:7170`), the CORS middleware (`:7642-7647`), the `/docs`+`/redoc` public tags (`:7176-7177`) and the `api_router`. A flag cannot un-register a mounted router. Only a separate factory can produce an app whose ROUTE TABLE is the public half.

**The import-graph consequence (AC13):** the main's `daemon/api.py` ends with a module-level `app = create_app()` — importing `daemon.api` builds the FULL main app (twice, with the lifespan not entered). The standalone's factory therefore lives in a module that does **not** import `daemon.api`, and the role test snapshots `sys.modules` to prove the public process never pulls `daemon.api` or `daemon.manager` in. **A leak here is a FINDING to report, not a silent pass** — it would mean the public process holds the agent plane.

**THE GUARD AND THE DETECTOR ARE DIFFERENT INSTRUMENTS — AND ONLY ONE OF THEM IS A GUARD.** The `sys.modules` snapshot is a **DETECTOR**: by the time it runs, an import of `daemon.api` has ALREADY executed the module-level `app = create_app()` **twice** (`daemon/api.py:8308`, `:8311`) ⇒ the snapshot can only REPORT that the full main app was built inside the public process; it can never prevent it. **⇒ THE GUARD IS A STATIC IMPORT BAN:** the four new modules (`daemon/services/standalone_mode.py`, `daemon/routers/live_views_fenced.py`, `daemon/standalone_public_app.py`, `daemon/standalone_public_lifespan.py`) are parsed with `ast` — **their SOURCE IS READ, NEVER IMPORTED** — and NEITHER `daemon.api` NOR `daemon.manager` may appear in their **transitive static import closure** (AC13, §13.1's node). The static ban runs BEFORE anything is imported, so it fails the build rather than the report. **THE CLOSURE TIER IS MODULE-SCOPE (AC13): THE CLOSURE IS THE MODULE-SCOPE STATIC IMPORT CLOSURE — `TYPE_CHECKING` BLOCKS AND FUNCTION-LOCAL IMPORTS ARE EXCLUDED FROM IT.**

### 3.3 The role-scoped lifespan (a SEPARATE FUNCTION, in a SEPARATE FILE)

**New module `daemon/standalone_public_lifespan.py`** — `public_surface_lifespan(app)`.

**Why a separate function (and a separate file), not `if role != "public"` guards inside the main lifespan:** that shape lets a service added to the main lifespan tomorrow leak into the public process tomorrow. A separate function makes the main lifespan's body **unreachable** from the public role — the property is structural, not a matter of discipline. A separate FILE makes it greppable: `grep -rn "setup_worker_pool\|JobProcessor\|InstanceManager" daemon/standalone_public_lifespan.py` returns nothing.

**The allowed construction set** (each on the standalone's OWN engine — §3.6, §3.7, §3.8, §3.9):

| Constructed thing | Construction site in the MAIN | Notes |
|---|---|---|
| `ensemble_config` | `daemon/api.py:1056` `EnsembleConfig.load_or_create(data_dir)` → `app.state.ensemble_config` at `:1063` | the standalone loads it the same way |
| the DB engine | `daemon/manager.py:1023-1026` `create_postgres_engine(self._ensemble_config, manager_pool_size=self.config.limits.manager_pool_size)`; SQLite dev path `daemon/manager.py:1028-1029` | the standalone constructs its OWN — §3.6 (pool sizing) |
| `tmp_image_store` | `daemon/api.py:1115-1126` (`build_tmp_image_store`, else `None`) | the standalone must build it or the `tmp-images` root cannot serve |
| `host_recorder` | `daemon/api.py:2684-2685` — `HostRecorder()` then `app.state.host_recorder` | **the recorder is CONSTRUCTED there**, and the `LiveViewsService` block at `:2766-2789` merely CONSUMES it (`host_recorder=host_recorder` at `:2787`). The architect's claim that the recorder is created at `:2775-2789` is **FALSE** — corrected |
| `live_views_service` | `daemon/api.py:2766-2789` | plus the manager-free shortname resolver (§3.7) |
| `view_passcode_cipher` + `view_passcode_service` | `daemon/api.py:2810-2850` region (the cipher raises `ViewPasscodeCipherUnavailable` on a missing key — `daemon/services/view_passcode_service.py:227-247`) | the standalone's OWN engine |
| `verify_rate_limiter` | `daemon/api.py:2837-2843` region | one bucket per client IP for the whole public lane |
| `live_view_interactive_service` | `daemon/api.py:908-966` `_wire_live_view_interactive_service` → `LiveViewInteractiveService(engine=manager.engine)` | the standalone's OWN engine |
| `board_service` | `daemon/manager.py:2199` `BoardService(engine=self._engine)`, exposed by the property at `daemon/manager.py:18064-18077` | **there is NO api.py board-service construction site** — the standalone constructs it itself (§3.8) |
| `job_queue_service` (ENQUEUE-ONLY) | `daemon/api.py:2011-2016` | the standalone's OWN construction — §3.9 |

### 3.4 What the standalone must NOT start

**Each with its trigger site.** The measured line numbers are used; the architect's stale ones are named.

| Service | Trigger site (MEASURED) | The architect's cite | Why it must not start |
|---|---|---|---|
| worker pool | `daemon/api.py:1331` `setup_worker_pool` | same | claims queued jobs |
| `JobQueueMgmtService` | `daemon/api.py:1997` | `:986` — **STALE** | claims/manages the same queue |
| `JobProcessor` | `daemon/api.py:3651` | same | **claims and executes agent jobs with the daemon's LLM credentials** — the public surface would reach the instance/job/agent plane |
| `InstanceManager` | `daemon/api.py:1271`, `:3718` | same | drags the job/LLM surface; the public role needs only the engine + a board shim |
| upgrade-journal sweep | `daemon/api.py:4357` | `:4114` — **STALE** | a second process on the same install dir can **reclaim a live promote txn** and add twin supervision rows (`daemon/services/upgrade_journal_sweep.py:3591` `reclaim_stale_txn`) |
| metrics listener | `daemon/api.py:3250-3332`; `daemon/services/metrics_listener.py:79-150` | same | the public role exposes NO metrics. **The port derivation is `base+1` (`daemon/services/metrics_listener.py:136`, `DEFAULT_LISTENER_PORT=9798` at `:152`) ⇒ 9850 must NEVER be derived that way** — and since the standalone starts no metrics listener, nothing derives a port at all |
| code-server | `daemon/api.py:4855` | same | not needed; a child process inside a public listener is a liability |
| source adapters | the main lifespan | same | not needed for the public surface |
| message recovery | `daemon/api.py:1302` | same | the public role has no job queue; recovery would race the main |
| boot-epoch capture | `daemon/api.py:1289-1291` | same | no job queue |
| the LLM client | `daemon/manager.py:918` and peers | same | the public role never calls an LLM. `LLMConfig.api_key` defaults to `""` (`daemon/config.py:248` class, `:279` field) ⇒ **the public role boots with no LLM key** |
| boot stale-subprocess sweep | `daemon/__main__.py:949-967` → `daemon/services/boot_subprocess_sweep.py:356` | same | see §3.5 |

### 3.5 The `[STARTUP-MANIFEST]` line and the `PUBLIC_ALLOWLIST`

**The exact format** (one line, at the end of the public role's lifespan):

```
[STARTUP-MANIFEST] role=public-surface services=[board_service,host_recorder,job_queue_service,live_view_interactive_service,live_views_service,tmp_image_store,verify_rate_limiter,view_passcode_cipher,view_passcode_service] version=<runtime:__version__>
```

Rules: the `services=[…]` list is **sorted**; it names every service the role STARTED (not every attribute on `app.state` — `engine`, `ensemble_config` and `config` are infrastructure, not services, and are listed in a separate `infra=` list if the implementer prefers; the test asserts the SERVICES set). The line carries **no secret** (no key, no credential, no DSN). It is the **observable** half of the "starts none of them" proof; the **structural** half is the separate lifespan function (§3.3); the **tested** half is the allowlist assertion (§5).

**`PUBLIC_ALLOWLIST`** (the constant the test asserts against):

```python
PUBLIC_ALLOWLIST = frozenset({
    "board_service",
    "host_recorder",
    "job_queue_service",          # ENQUEUE-ONLY (§3.9)
    "live_view_interactive_service",
    "live_views_service",
    "tmp_image_store",
    "verify_rate_limiter",
    "view_passcode_cipher",
    "view_passcode_service",
})
```

**And the negative half** — the allowlist must contain NO claim surface. The test asserts both directions:

```python
CLAIM_SURFACE = frozenset({
    "worker_pool", "job_queue_mgmt_service", "job_processor",
    "instance_manager", "upgrade_journal_sweep", "metrics_listener",
    "code_server", "source_adapters", "message_recovery",
    "boot_epoch_capture", "llm_client", "dispatch_event_bus",
})
assert set(started) == PUBLIC_ALLOWLIST
assert not (set(started) & CLAIM_SURFACE)
```

`dispatch_event_bus` is in the negative set **deliberately**: the standalone's queue service is enqueue-only and has NO dispatch bus wired (§3.9) — the bus is an in-process `asyncio.Event` map (`daemon/services/dispatch_event_bus.py:13-31`) and cannot wake a processor in another process.

**The mutual-reap argument (why a separate unit is the isolation):** the boot sweep only reaps processes **in the same cgroup** whose starttime is older than its own (`daemon/services/boot_subprocess_sweep.py:31-49`, `:469`). A separate systemd unit is a separate cgroup ⇒ the main can never reap the standalone and vice versa. Two rules follow: (a) **the unit is the only supported start path** (a hand-started standalone from a daemon-child shell inherits the main's cgroup and becomes reapable); (b) the unit pins `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` **explicitly** — never `env -u` on it (that strips the ambient guard and the sweep then kills LIVE processes).

### 3.6 The engine and the POOL BUDGET (the standalone constructs its OWN)

**THE STANDALONE CONSTRUCTS ITS OWN ENGINE — EXPLICITLY, WITH A PINNED POOL SIZE.** The comment at `daemon/api.py:2817-2821` says the passcode service REUSES the manager's shared engine because *"InstanceManager.__init__ creates ONE engine for the process; a second engine to the same DB would double the connection pool for zero gain"*. **That claim is TRUE FOR THE MAIN PROCESS and FALSE FOR THE STANDALONE**, which is a SEPARATE PROCESS: its own engine ADDS its own pool on top of the main's.

**THE ARITHMETIC (stated, because it is a budget item and not a zero-gain myth):** the canonical PG engine's pool is `pool_size = manager_pool_size` (the ladder default tier 15, floor 15, ceiling 30) + `max_overflow = 10` ⇒ **up to ~25 connections per pool ⇒ TWO PROCESSES ≈ 50 CONNECTIONS against the same database at peak.**

**⇒ THE STANDALONE'S POOL SIZE IS PINNED TO A VALUE WELL BELOW THE MANAGER'S LADDER TIER.** The public process is LOW-TRAFFIC (a handful of page views and Q&A writes) and must not hold a manager-sized pool. **The plan's pick: `manager_pool_size = 5`** (a quarter of the manager's default tier; with `max_overflow = 10` the standalone's ceiling is ~15 against the main's ~25, so the pair's peak is ~40 rather than ~50). The value is a **named constant in the standalone's lifespan module**, not a config knob — it is a process-shape decision, not an operator knob, and an operator knob here would be a second thing to keep in agreement.

**THE CONSTRUCTION:**

- PG: `create_postgres_engine(ensemble_config, manager_pool_size=<the pinned value>)` — `daemon/repositories/factory.py:328-491`; the manager's call is `daemon/manager.py:1023-1026` (`create_postgres_engine(self._ensemble_config, manager_pool_size=self.config.limits.manager_pool_size)`).
- SQLite (dev): `create_engine_from_config(DatabaseConfig.sqlite(db_path=str(self.db_path)))` — the manager's dev path at `daemon/manager.py:1028-1029`; the factory's `create_engine_from_config` at `daemon/repositories/factory.py:192-255`.
- **THE DB CONFIG SOURCE IS `EnsembleConfig`** (`daemon/ensemble_config.py`), loaded exactly as the main loads it: `EnsembleConfig.load_or_create(data_dir)` at `daemon/api.py:1056`, put on `app.state.ensemble_config` at `:1063`. The standalone loads it the same way and puts it on `app.state` the same way.

**THE UNVERIFIED part:** the exact ladder tier / floor / ceiling values and the `max_overflow` constant must be re-read from `daemon/repositories/factory.py` and the limits ladder at implementation time — the numbers above are the measured planning figures, and the PIN is what matters, not the exact figure.

### 3.7 The MANAGER-FREE shortname resolver (the project-scoped roots depend on it)

**THE COUPLING (measured, and it is the reason this subsection exists):** `daemon/api.py:2766-2789` builds

```python
live_views_service = LiveViewsService(
    config=config.live_views,
    tmp_image_store=tmp_image_store,
    project_workdir_by_shortname_resolver=_resolve_project_workdir_by_shortname,
    ...
    bind_host=config.daemon.host, bind_port=config.daemon.port,
    host_recorder=host_recorder,
)
```

and `_resolve_project_workdir_by_shortname` (defined at `daemon/api.py:2687-2705`) **CLOSES OVER THE MANAGER**: it calls `manager._project_repository.get_by_shortname(shortname)` at `daemon/api.py:2705`. ⇒ **the `planning` and `designer-artifact` roots (the project-scoped ones) resolve their working directory THROUGH THE MANAGER's project repository.** A standalone that omits this resolver ⇒ those two roots cannot resolve ⇒ **uniform 404** on the public lane.

**⇒ THE STANDALONE MUST SUPPLY A MANAGER-FREE shortname→workdir RESOLVER, backed by a `ProjectRepository` ON THE STANDALONE'S OWN ENGINE.** The construction is the manager's own (`create_project_repository(engine=self._engine, create_tables=False)` at `daemon/manager.py:2428`; the factory arm at `daemon/repositories/factory.py:665`), and the lookup is `ProjectRepository.get_by_shortname(shortname)` → `project.main_directory` (`daemon/repositories/project/repository.py:427-436`; the model's `main_directory` + the shortnames join at `daemon/repositories/project/models.py:168-405`).

**THE SEMANTICS ARE MIRRORED EXACTLY** from `daemon/api.py:2687-2705`: an empty/unknown shortname ⇒ `None` ⇒ uniform 404; a repository failure ⇒ `None` + a DEBUG breadcrumb (**never a 500, never a stack trace**); a project with no `main_directory` ⇒ `None`.

**THE `HostRecorder` ORDERING IS LOAD-BEARING.** `host_recorder` is **CONSTRUCTED** at `daemon/api.py:2684-2685` (`host_recorder = HostRecorder()` then `app.state.host_recorder = host_recorder`) — **NOT** in the `2766-2789` block, which merely **CONSUMES** it (`host_recorder=host_recorder` at `:2787`). The architect's claim that the recorder is created at `:2775-2789` is **FALSE** — corrected. The code's own comment says why the order matters (`:2680-2683`): *"The recorder MUST be created BEFORE the service so the service's resolver constructor captures the same instance the middleware writes to."* **⇒ THE STANDALONE CREATES ITS OWN `HostRecorder` FIRST, then the service.** Same for `tmp_image_store` — built at `daemon/api.py:1115-1126` (`build_tmp_image_store`, else `None`); without it the `tmp-images` root cannot serve.

### 3.8 The BOARD SERVICE — the construction site and the shim

**THE SITE IS `daemon/manager.py:2199`:** `self._board_service = BoardService(engine=self._engine)` — exposed by the read-only property at `daemon/manager.py:18064-18077`. **THERE IS NO `daemon/api.py` BOARD-SERVICE CONSTRUCTION SITE** (the architect's wording implied one; there is none) ⇒ **the standalone MUST CONSTRUCT `BoardService(engine=<the standalone's own engine>)` ITSELF** (`daemon/services/board_service.py:122` — `def __init__(self, engine: Engine)`, one engine-bound dependency, no manager) **and expose it through the `app.state.manager` shim** — §5.2 carries the shim's shape and the degrade-to-"unavailable" contract.

**WHY THE STANDALONE MUST CONSTRUCT IT (rather than let the board degrade):** the board page is one of the public routes (`/views/public/board/index.html`), and the board's only manager use is `daemon/routers/live_views.py:2171-2174` (with the degrade at `:2176-2179` — `render_unavailable`, never a 500). A permanently-"unavailable" board on a public surface is a broken product. The shim is a dozen lines; the engine is already there.

**THE FULL ALLOWED CONSTRUCTION SET, EACH ON THE STANDALONE'S OWN ENGINE:** `LiveViewsService` (+ `HostRecorder`), `ViewPasscodeCipher`, `ViewPasscodeService`, `VerifyRateLimiter`, `LiveViewInteractiveService`, `BoardService` — plus the engine itself, the `EnsembleConfig`, the `tmp_image_store` and the enqueue-only queue service (§3.9). **Nothing else.**

### 3.9 The ENQUEUE-ONLY `JobQueueService` — the construction problem, RESOLVED EXPLICITLY

**THE PROBLEM (measured, and the architect did not name it):** the interactive lane's `_enqueue_creator_job` reads `request.app.state.job_queue_service` (`daemon/routers/live_view_interactive.py:630-636`) and **LOGS** *"job queue service not wired — creator notification dropped"* when it is absent; `/notify` returns **503 `job_service_unavailable`** when it is absent (`:889-891`, `:911`); `/commit`'s creator signal is best-effort (`:836-839`, `:855-862`). **BUT the `JobQueueService` constructor takes `instance_manager=manager`** (`daemon/api.py:2011-2016`, `:2015`) — as do several of its setters (`:2017-2029`) ⇒ **the standalone CANNOT NAIVELY CONSTRUCT THE MAIN'S `JobQueueService` without an `InstanceManager` — which it must NOT start.**

**THE RESOLUTION — OPTION (a): A GENUINELY ENQUEUE-ONLY CONSTRUCTION PATH.** The plan takes (a), NOT the accepted-degradation option (b). The evidence that (a) is achievable, in the tree:

- **`instance_manager` is OPTIONAL** — `daemon/services/job_queue_service.py:288` `instance_manager: "InstanceManager" | None = None` (the body at `:301`). It is used only to terminate PROCESSING jobs — a claim-side concern the standalone never has.
- **The `enqueue` path touches NO unset collaborator.** Reading `JobQueueService.enqueue` (`daemon/services/job_queue_service.py:1413-1720`): it resolves the default queue through `self._queue_repo.get_by_name` (`:1680` region) and inserts through `self._repository.create` (`:1715` region); the ONLY optional collaborator is the dispatch bus, which is guarded — `if self._dispatch_bus is not None:` (`:1626-1629`, and again at `:1719`). **No `_instance_manager`, no `_work_resolver`, no `_watcher_repo`, no `_retry_engine` is touched on the enqueue path.**
- ⇒ **THE STANDALONE CONSTRUCTS `JobQueueService(repository=JobRepository(engine=<own>), lock_manager=JobLockManager(lock_repo=LockRepository(engine=<own>)), queue_repo=JobQueueRepository(engine=<own>), instance_manager=None)`** — every repository is engine-bound and manager-free (`daemon/repositories/job_queue/repository.py:530-540`, `daemon/repositories/job_queue/queue_repository.py:15`, `daemon/services/job_lock_manager.py:64-77` with `LockRepository` at `daemon/repositories/job_queue/lock_repository.py:77`). **It sets the event loop and the config, and it wires NO dispatch bus, NO watcher repo, NO stored-watch repo, NO work resolver and NO retry engine** — every one of those is a claim/dispatch-side collaborator.

**⇒ WHY IT CANNOT CLAIM (the structural answer, since the whole point is that the public process must never claim):** the claim path lives in `JobProcessor` (`daemon/api.py:3651`) and the worker pool (`daemon/api.py:1331`) — **neither is constructed by the standalone** (§3.4) ⇒ **there is no claimer in the process at all.** The queue is DB-backed (`job_queues` / `job_queue_items` / `job_locks` / `dead_letter_items`), so the row the standalone writes is picked up by the **main's** worker pool.

**⇒ THE CONSEQUENCE, STATED PLAINLY (this is the honest cost of option (a)):** **the creator notification is enqueued by the standalone and CLAIMED BY THE MAIN** — the standalone writes a `PENDING` row; the main's `JobProcessor` claims it on its poll cycle (`daemon/services/job_processor.py:687-716` — the event-driven wakeup is the in-process dispatch bus, and the **pure-polling fallback** at `:712` is what actually picks up a row enqueued by ANOTHER process). ⇒ **the notification latency is the main's poll interval, not the in-process event's latency.** That is the correct trade: a few tens of seconds of notification latency in exchange for a public process that structurally cannot execute an agent job. The alternative (option (b) — no queue service at all) would mean `/notify` answering **503** and the Q&A channel being write-only with no creator notification at all.

**THE ACCEPTANCE OBLIGATION:** the role test proves the enqueue leg end-to-end against a scratch DB — a `PENDING` row appears, no exception is raised, and **no claim happens in the process** (AC17). The plan's own reading of the enqueue path is the *reasoning*; the test is the *proof* — a reading is not a measurement.

### 3.10 The role dispatch and the boot steps

The role dispatch lives in `daemon/__main__.py` (step **A10** in §12): after `load_config()`, resolve the role **FROM THE ENVIRONMENT TIER ONLY (§6.1 — the shared yaml CANNOT select the role; a yaml-sourced role resolves NEUTRAL with a LOUD log, and the resolved role's source label reports `env` truthfully)**; the public role ⇒ the slim factory, its own bind, and the main-only boot steps SKIPPED (the boot stale-subprocess sweep, `daemon/__main__.py:949-967` → `daemon/services/boot_subprocess_sweep.py:356`; the adoption/journal logic) — **never `launcher.sh`**; the main role ⇒ today's path, byte-unchanged. The role marker is an environment variable (§3.1) and the sweep guard is pinned to `0` explicitly (§3.5). **REFUSE-ON-CONFLICT: WHEN THE ENVIRONMENT TIER SAYS `public-surface` AND THE RESOLVER DOES NOT RESOLVE IT, THE PROCESS REFUSES — IT NEVER FALLS THROUGH TO THE MAIN'S BOOT.** A fall-through under the public unit would run the MAIN's lifespan, which holds the host-wide boot sweep (§3.5) ⇒ the public unit would boot the main's path, with the main's sweep, the main's bind and the main's surface. The refusal is LOUD and FATAL (the daemon's exit-78 config-refusal class), and there is NO degraded mode.

---

## 4. The route set the standalone mounts

### 4.1 The mechanism (finding A — VERIFIED)

`daemon/routers/live_views.py:2261` `def build_router() -> APIRouter`; inside it `router = APIRouter(prefix="/views", tags=["live_views"])` at `:2301`. FastAPI bakes the prefix into each route's path at **DECORATION** time (`fastapi/routing.py:1116` and `:1223` construct the route with `self.prefix + path`) ⇒ the RESOLVED `route.path` strings are already `/views/…`. `fastapi/routing.py:1461` iterates `for route in router.routes:` inside `include_router` ⇒ **a pre-filtered `router.routes` list is exactly what gets included.**

⇒ **The standalone builds the router with the existing `build_router()` and FILTERS `router.routes` BEFORE calling `app.include_router(router)` — WITHOUT EDITING `daemon/routers/live_views.py` (fix-lane-owned).**

### 4.2 The ALLOW-LIST (exact resolved paths) — and why it is an allow-list

The filter is an **EXPLICIT ALLOW-LIST OF RESOLVED PATH PREFIXES**, never a denylist. A future route added to the router is therefore **EXCLUDED BY DEFAULT** rather than accidentally mounted.

```python
# The PUBLIC half of the live-views router (resolved paths, VERIFIED against
# daemon/routers/live_views.py — the file is FIX-LANE-OWNED and is NOT edited).
PUBLIC_LIVE_VIEWS_PATHS = (
    "/views/public/assets/mermaid/mermaid.min.js",   # GET :2447, HEAD :2462
    "/views/public/board/index.html",                # GET :3224, HEAD :3254
    "/views/public/{root_name}/{rel_path:path}",      # GET :3275, HEAD :3281, POST :3287
)
# The interactive router is ENTIRELY public-prefixed
# (INTERACTIVE_PREFIX = "/views/public/interactive", daemon/routers/live_view_interactive.py:116),
# so it is filtered by the same allow-list (a no-op today, structurally future-proof).
PUBLIC_INTERACTIVE_PATHS = (
    "/views/public/interactive/{view_id}/state",      # GET :745
    "/views/public/interactive/{view_id}/answer",     # POST :772
    "/views/public/interactive/{view_id}/commit",     # POST :812
    "/views/public/interactive/{view_id}/notify",     # POST :869
)
```

**The EXCLUDED paths — the private half — are exactly four route objects on two path strings:** `/views/assets/mermaid/mermaid.min.js` (GET `:2303`, HEAD `:2326` — PRIVATE) and `/views/{root_name}/{rel_path:path}` (HEAD `:3293`, GET `:3431` — the DIRECT lane). Both are dropped by the filter because their resolved paths are not in the allow-list.

**Drift detection (the allow-list earns its keep):** the role test asserts `set(public paths present in the built routers) == set(PUBLIC_LIVE_VIEWS_PATHS) | set(PUBLIC_INTERACTIVE_PATHS)` — so a NEW public route fails the test until it is explicitly enumerated. **Fail-closed AND drift-detecting.**

### 4.3 The byte-identical-prefix constraint (BINDING)

The standalone's public routes are mounted at **BYTE-IDENTICAL PREFIXES** to the main's. The edge route's `PathPrefix /views/public` forwards unchanged; a relocated mount would need a `URLRewrite` filter at the edge — one more thing that can drift. **The constraint binds the PUBLIC SET's prefixes; the health route is OUTSIDE that set by construction (§4.4) and is therefore unaffected by it.**

### 4.4 The health route (the standalone's OWN, reduced) — AT THE MAIN'S PATH

**THE STANDALONE SERVES `/views/livez` — THE MAIN'S PATH — WITH THE `roots` FIELD DROPPED AND THE BODY REDUCED TO `{status, role, enabled, stale, serving}`.**

| Item | Ruling |
|---|---|
| The path | **`/views/livez`** — the SAME path the main serves it on (`daemon/api.py:8242` — the main's own decorator, MEASURED in this worktree: `@app.get("/views/livez", include_in_schema=False)`; the handler is `async def live_views_livez(request: Request)` at `:8243`). **NOT a new path.** |
| Whose handler | **the standalone's OWN** — its own route, its own reduced body. The main's handler and its bodies are phase B's (the main is a different app; the standalone never mounts the main's route) |
| The `roots` field | **DROPPED.** This IS the enumeration-oracle correction: **the ORACLE IS THE `roots` FIELD, NOT THE ROUTE.** Today `/views/livez` returns `roots` (`daemon/api.py:8262` — `"roots": service.root_names()`) ⇒ an enumeration oracle against the uniform-404 posture. The architect's §6 wording is *"must be DROPPED on the public listener"* ⇒ the FIELD is dropped; the route remains the subsystem probe |
| The body | the reduced set `{status, role, enabled, stale, serving}` (§5.3) — no version, no mint base, no source tier, no main version, **no root names**. **The 200 serving body carries BOTH `status:"ok"` (the architect's adopted status token) AND `serving: true`** ⇒ the proofs' expectation of *"200 `serving`"* is satisfied by the `serving` field, and a probe reading `status` gets the adopted token — the two readings cannot disagree |
| `enabled` | **part of the adopted disclosure set** — it is the subsystem's own state, not a secret, and the adopted health table names it. The reduced body therefore satisfies the requirement |
| Reachability | **reachable WITHOUT the passcode** — that is the point of the probe: it is how an operator (or the ceremony) learns 9850 is bound and whether it is serving |
| Tagging | **public-tagged for the same reason the main's is** — the main's public-tag list at `daemon/api.py:7171` includes `/views/livez` (alongside `/livez`, `/readyz`, `/api/health`, `/api/info` at `:7167-7170`). The standalone's tag is needed for the same reason: the probe must reach it without a credential |
| NOT `/api/info` | `/api/info` (public-tagged at `daemon/api.py:7170`) is **NOT mounted** on the standalone — see §9.2 |

**RECONCILIATION WITH THE EDGE SCOPE (so the two artifacts do not read as contradictory):** the edge's scope copy (`public-path-scope.txt`) scopes **`/views/public` only** ⇒ **the EDGE NEVER FORWARDS `/views/livez`** — the health probe is a **DIRECT LAN probe** on `192.168.1.151:9850`, which is exactly what the ceremony gate G3 states (*"a real `GET /views/livez` → 200 `serving` **from the LAN address**, not `localhost`"*) and what proofs LEG 6 step (b) probes. **NO `URLRewrite` filter is needed**, and the byte-identical-prefix constraint (§4.3) is unaffected — it binds the PUBLIC SET's prefixes, and the health route is outside that set by construction. **The edge's scope file governs what the EDGE FORWARDS, not what the standalone SERVES.** **RECORDED NOTE — AN OPERATOR EXPECTATION TO RECONCILE (NOT FIXED HERE): `/views/livez` SITS OUTSIDE THE EDGE'S `/views/public` PREFIX, AND THE `view_grant` COOKIE IS `Secure` (`HttpOnly; Secure; SameSite=Lax` — `daemon/routers/live_views.py`) ⇒ OVER PLAIN HTTP THE GRANT-COOKIE READ LANE IS INERT (a `Secure` cookie is not sent over `http://`). THE TWO FACTS SIT TOGETHER: THE HEALTH PROBE IS A DIRECT-LAN PROBE (never edge-forwarded) AND THE COOKIE LANE IS INERT WITHOUT TLS ⇒ THE OPERATOR'S EXPECTATION OF GETTING THE PROBE AND THEN USING THE COOKIE OVER THE SAME ORIGIN NEEDS RECONCILING WITH THE `Secure` POSTURE. RECORDED, NOT FIXED HERE.**

**⇒ THE STANDALONE'S HEALTH SIGNAL IS: the standalone's own `/views/livez`, at the main's path, OUTSIDE the `/views/public` prefix (so the edge's `PathPrefix /views/public` never forwards it) and with the `roots` field DROPPED.**

**THE PATH IS NAMED — THE CENSUS'S rev6 AMENDMENT (its §15b) CARRIES IT.** The census's §15b was amended (rev6, 2026-12-12) to NAME the standalone's health-signal path: **`/views/livez` — THE MAIN'S OWN PATH** (`daemon/api.py:8242` — the decorator `@app.get("/views/livez", include_in_schema=False)`, measured); **THE ROUTE IS NOT NEW, THE BODY IS** — the standalone serves its OWN handler with the reduced body and **NO `roots` FIELD**, while the main's own `/views/livez` keeps its own body (phase B's) and the standalone never mounts the main's route. The body carries `{status, role, enabled, stale, serving}` — **NO version, NO base, NO root names** (§5.3's table IS that body, key for key). **THE EDGE SAFETY IS UNCHANGED:** `/views/livez` starts `/views/l` ⇒ it never matches the edge's `PathPrefix /views/public` ⇒ the edge never forwards it ⇒ it is a **DIRECT LAN probe** on `192.168.1.151:9850` ⇒ **NO `URLRewrite` filter is needed**, and **`public-path-scope.txt` DOES NOT MOVE** (one line `/views/public`; 14 bytes; sha256 `f6bc7498…f04d`). **§15a IS NOT AMENDED AND NOT WEAKENED:** its `EXCLUDED — FINAL` ruling continues to govern the **EDGE SCOPE** and the **MAIN's** public surface; what the standalone serves is the MAIN'S PATH with the **`roots` FIELD dropped** — the enumeration oracle §15a names is **NOT present in the standalone's body**. **⇒ ONE probe path serves BOTH processes, and the proofs' LEG 6 step (b) + ceremony gate G3 (`GET /views/livez` → 200 `serving` from the LAN address) are satisfied as written.**

### 4.5 The interactive router

`daemon/routers/live_view_interactive.py:670` `def build_router(job_rate_limiter: VerifyRateLimiter | None = None) -> APIRouter`, prefix `INTERACTIVE_PREFIX = "/views/public/interactive"` (`:116`); its four routes are `/{view_id}/state` (`:745`), `/{view_id}/answer` (`:772`), `/{view_id}/commit` (`:812`), `/{view_id}/notify` (`:869`).

It reads `request.app.state.live_view_interactive_service` (`:292`) and `request.app.state.job_queue_service` (`:630`) at REQUEST TIME ⇒ it binds to whatever the app installs on `app.state` — **the standalone must set both** (§3.9).

**The include ORDER inside the standalone:** the interactive router is included **before** the (filtered) live-views router, mirroring the main's load-bearing order (`daemon/api.py:8194` before `:8215`) — the comment block at `daemon/api.py:8171-8185` says the order is load-bearing twice: first-match-wins shadowing, and an untagged route is OAuth2-protected by default. On the standalone there is no OAuth2 default-deny pass, so the ordering pin is the **shadowing** half only; the test asserts `max(interactive path index) < min(catch-all index)` on the STANDALONE's own table (the precedent: `tests/unit/routers/test_live_view_interactive_router.py:785-813`).

---

## 5. The `app.state` contract, the manager shim, and the health surface

### 5.1 The exact `app.state` attributes the standalone must populate

Every service the routers read is fetched defensively via `getattr(request.app.state, <name>, None)` — **there are ZERO `Depends(` hits in `daemon/routers/live_views.py`** (grep). The full list the standalone must populate:

| `app.state` attribute | Read at | If absent |
|---|---|---|
| `live_views_service` | `daemon/routers/live_views.py:1442`, `:1872` | uniform 404 |
| `view_passcode_service` | `:1893` | the public lane collapses to a uniform 404 |
| `view_passcode_cipher` | `:2574`, `:2802`, `:2805`, `:3182` | the grant cannot be issued |
| `verify_rate_limiter` | `:1952` | the verify lane degrades fail-open |
| `live_view_interactive_service` | `daemon/routers/live_view_interactive.py:292` | the interactive endpoints 404 |
| `job_queue_service` | `daemon/routers/live_view_interactive.py:630` | `/notify` → 503 `job_service_unavailable`; `/commit`'s creator signal is dropped |
| `manager` (the SHIM) | `daemon/routers/live_views.py:2171-2174` | the board page renders "unavailable" — never a 500 |
| `host_recorder` | the resolver's tier-2 feeder (`daemon/services/live_views.py:772-790`) | the resolver falls to bind evidence |
| `tmp_image_store` | the `tmp-images` root | that root cannot serve |
| `ensemble_config` | the engine's construction | — |
| `auth_config` | the auth chain | **the standalone has no auth chain** ⇒ not set; the tripwire's auth-gate observation (§8.4) must tolerate its absence |

### 5.2 The manager SHIM

The board page's ONLY manager use is `daemon/routers/live_views.py:2171-2174`: it reads `getattr(request.app.state, "manager", None)` then `getattr(manager, "board_service", None)`, and a missing manager degrades to `render_unavailable` (`:2176-2179`) — **never a 500**.

**DECISION (phase A takes the constructive posture):** the standalone constructs `BoardService(engine=<the standalone's own engine>)` ITSELF (`daemon/services/board_service.py:122` `def __init__(self, engine: Engine)`; the manager's construction site is `daemon/manager.py:2199` `BoardService(engine=self._engine)`, exposed by the property at `daemon/manager.py:18064-18077`) and exposes it through a small `app.state.manager` shim carrying `.board_service`.

**Why construct rather than degrade:** the board page is one of the public routes (`/views/public/board/index.html`). A permanently-"unavailable" board on a public surface is a broken product, not a graceful degradation — and the shim is a dozen lines with one engine-bound dependency. The shim **must satisfy the defensive `getattr` contract**: absent ⇒ the board renders "unavailable", never a 500 (that is the property the shim is *allowed* to fail, and the test asserts it).

**The shim carries ONLY `.board_service`.** It is not a manager: it must not expose the agent plane. A test asserts `not hasattr(shim, "instance_manager")` and that the shim's attribute set is exactly `{"board_service"}`.

### 5.3 The health table (the standalone)

**THE STANDALONE'S `/views/livez` — AT THE MAIN'S PATH (§4.4), `roots` DROPPED, the body reduced to `{status, role, enabled, stale, serving}`.**

| State | HTTP | Body (the anonymous body — the REAL one, §9.3) |
|---|---|---|
| serving | **200** | `{"status":"ok","role":"public-surface","enabled":true,"stale":false,"serving":true}` |
| disabled by config | **503** | `{"status":"disabled","reason":"live_views.enabled=false","role":"public-surface","enabled":false,"stale":false,"serving":false}` |
| degraded (cipher or DB absent) | **503** | `{"status":"degraded","role":"public-surface","enabled":true,"stale":false,"serving":false}` |
| stale vs the main | **503** | `{"status":"stale-version","role":"public-surface","enabled":true,"stale":true,"serving":false}` — the version fields go to the OPERATOR route, not to the anonymous one |
| main unreachable | **200** | `{"status":"ok","role":"public-surface","enabled":true,"stale":false,"serving":true,"main_reachable":false}` — it holds its own DB handle |
| DB unreachable | **503** | `{"status":"db-unreachable","role":"public-surface","enabled":true,"stale":false,"serving":false}` |

**THE ENVELOPE — ONE TABLE, KEY FOR KEY (this table IS the definition; §9.3 binds the implementer to copy the rows verbatim — it is not a sketch).** **EVERY ROW CARRIES ALL FIVE BASE KEYS — `status`, `role`, `enabled`, `stale`, `serving` — `stale` ON EVERY STATE** (the 200 serving row, the 200 main-unreachable row and all four 503 states; `stale:true` ONLY on the stale-version state). **EXACTLY TWO ROWS CARRY ONE EXTRA KEY EACH:** `reason` (the disabled state) and `main_reachable` (the main-unreachable state) — the master plan's A7 wording, verbatim in substance: *the anonymous body is EXACTLY `{status, role, enabled, stale, serving}` plus `reason` on the disabled state and `main_reachable` on the main-unreachable state*. **NO ROW CARRIES ANYTHING ELSE — AND IN PARTICULAR NO SIXTH KEY: the fence token `LIVE_VIEWS_PUBLIC_SURFACE_FENCED` is NOT a body key** (it rides the WARN log line and the 410 refusal envelope's `reason_token` field — step A3; see the phase-B note below). ⇒ an implementer coding to AC6 (§14) cannot strip a key this table carries — AC6 POINTS AT THIS TABLE instead of restating it, precisely so that a second restatement cannot drift from it.

**NO `roots` IN ANY ROW — THAT IS THE ENUMERATION-ORACLE CORRECTION (§4.4).** The `enabled` flag is part of the adopted disclosure set (the subsystem's own state, not a secret); no version, no mint base, no source tier, no main version and no root names appear in any row.

**THE SERVING ROW IS THE PROBE TARGET.** The proofs' LEG 6 step (b) and ceremony gate G3 both expect *"`GET /views/livez` → 200 `serving`"* on `192.168.1.151:9850` ⇒ the 200 body MUST carry `serving: true` (it does — the row above) **and** the adopted `status:"ok"` token, so a probe reading either field sees a serving surface. **THIS IS THE SAME ROUTE THE MAIN SERVES** (§4.4) ⇒ the operator probe and the LAN probe use one URL.

**NOT 404 for a disabled surface.** A 404 is ambiguous for a probe and is the uniform-404 lie the public lane uses to avoid path disclosure; on a health route the truth is the product.

**Reconciliation with phase B (§2.4c):** the disabled body keeps phase B's shape (the base keys + `reason`); the standalone's `role` is `public-surface` (the main's is `main`); `roots` is **DROPPED** on the standalone (it is role-aware). **THE TWO BODIES ARE NOW THE SAME BASE-KEY SET, KEY-FOR-KEY — THE EARLIER FOUR-KEY READING WAS A PRE-RULE ARTIFACT, PHASE B HAS CORRECTED IT, AND THE DIVERGENCE THIS NOTE USED TO REPORT NO LONGER EXISTS.** `phase-b-main-fence.md` B4 (final COMMITTED state: sha `2efcfecbd25c14efcdc71d57746c38d6351c20582e610d77420d42c5daaa57ec`, 82 lines, nine lines changed — the body, B4's done-when, AC6 and B7) now specifies the fenced main's body as `{status:"fenced", role:"main", enabled:true, stale:false, serving:false}` — **ALL FIVE BASE KEYS, `stale` INCLUDED, THE SAME BASE-KEY SET AS THE STANDALONE'S PUBLIC BODY** (plan.md A7 · this table · census rev6 §15b): it is **NOT a shorter disclosure set, and no later edit may drop a key**. **⇒ THE POINT THAT SURVIVES THE CORRECTION, AND IT IS WHY B4's DONE-WHEN NOW RIDES ON THE PROBE: THE TWO BODIES MUST BE CHECKED KEY-FOR-KEY, NEVER ASSUMED.** The base-key set has three independent consumers (this table, phase B's B4, the census's rev6 §15b); one of them dropping a key is invisible until a probe **COMPARES** them — which is exactly what phase B's **B7** now does (its done-when asserts the key-for-key check on the `/views/livez` probe), so the set cannot silently shrink. **THE TOKEN IS NOT A BODY KEY:** `LIVE_VIEWS_PUBLIC_SURFACE_FENCED` rides the **WARN log line** and the **410 refusal envelope's `reason_token`** field (step A3) ⇒ **the health body is EXACTLY `{status, role, enabled, stale, serving}` — the five base keys — with only the two ratified per-STATE extras (`reason` on the disabled state, `main_reachable` on the main-unreachable state; plan.md A7) and NOTHING else;** a token key in a health body would be a **SIXTH key** and is not permitted. **AND `stale` KEEPS ITS TABLE DEFINITION:** the state is *"stale vs the main"* — the **STANDALONE's own version measured against the MAIN's, with the MAIN as the REFERENCE side** (the fenced main's own `stale` is `false` by that definition); **nobody has ratified making the MAIN's own inode-vs-pointer skew a `stale:true`, so it is NOT introduced here** — the pointer check in A9 is the STANDALONE's OWN release-pointer skew (`daemon/__main__.py:1073-1077`), measured against the main's version.

**THE MAIN'S OWN BODIES REMAIN PHASE B'S — THIS PHASE DOES NOT TOUCH THEM.** Phase B's rule, restated so the two artifacts do not read as contradictory: **the MAIN's `roots` is RETAINED in the NEUTRAL shape** (byte-preservation of today's deployment — `daemon/api.py:8262`) **and DROPPED in every role-aware shape** (fenced / disabled / stale). **The standalone is role-aware ⇒ its `roots` is dropped** — the enumeration-oracle correction, at the same path (§4.4).

**THE ANONYMOUS DISCLOSURE SET IS §5.3's TABLE — ONE SOURCE, NO SECOND RESTATEMENT: the five base keys (`status`, `role`, `enabled`, `stale`, `serving`) on EVERY state, plus `reason` on the disabled state and `main_reachable` on the main-unreachable state, and NOTHING else.** (The master plan's A7 row says the same and calls this file's §5.3 table one of "the three artifacts [that] are one table" — this paragraph is that table's single restatement, not a second one.) **No version, no mint base, no source tier, no main version, no root names, no `roots`.** **AC6 POINTS AT THE TABLE — it does not restate the key set (a second restatement is exactly how the two would drift).**

---

## 6. The config contract

### 6.1 The new keys (FLAT on `LiveViewsConfig`, env prefix `ENSEMBLE_LIVE_VIEWS_`)

**The key-shape choice is EXPLICIT and CITED.** `LiveViewsConfig` is `daemon/config.py:6351`; `model_config = SettingsConfigDict(env_prefix="ENSEMBLE_LIVE_VIEWS_")` at `:6376`; **there is no `env_nested_delimiter` anywhere in `daemon/`** (grep: zero hits). Measured behaviour against this worktree's own `.venv` pydantic-settings:

- a **NESTED** sub-model under `LiveViewsConfig` reads **NO env var at all** here — `ENSEMBLE_LIVE_VIEWS_STANDALONE__ROLE` resolves to `None` (measured);
- a nested sub-model DOES accept a yaml-shaped **init kwarg** (`LiveViewsConfig(standalone={"role":"public"})` works — measured), because `load_config` passes the yaml block as init kwargs;
- a **FLAT** field reads `ENSEMBLE_LIVE_VIEWS_<FIELD>` normally (measured), and adding `env_nested_delimiter="__"` would also make the nested form work while leaving flat fields and the `roots` dict parsing intact (measured).

⇒ **THE CHOICE: FLAT FIELDS.** The role MUST be settable per-process from the environment (the install yaml is shared by both processes), and only a flat field gives that without touching the shared `LiveViewsConfig.model_config` (which would change the env surface of every existing live-views knob). **The architect's assumption that a `live_views.standalone.*` nested block gets an env var is UNVERIFIED and, on this tree, FALSE without an explicit delimiter — stated plainly here.** **⇒ AND THE ROLE IS READ FROM THE ENV TIER ONLY (§6.1): the yaml is the ONE file both processes share, so it is NOT a per-process channel and CANNOT select the role.** **THE UNIT-VS-`.env` PRECEDENCE — WHICH VALUE WINS FOR THESE FIELDS — STATED HERE IN THE CONFIG-FIELD AREA (the full form is §7.3 item 2): the house loader `load_env_file` EXPORTS EVERY PARSED KEY UNCONDITIONALLY (`launcher.sh:258` — `export "$key=$value"`) ⇒ THE `.env` OVERRIDES AN ALREADY-PRESENT ENVIRONMENT KEY (last-wins); the ONE exception is `PATH`, which the loader REFUSES outright (`launcher.sh:251-254`). THE STANDALONE'S WRAPPER LAYERS ITS OWN TIER ON TOP (`scripts/systemd/ensemble-views:278-291`): the UNIT-OWNED names (the role marker, the two bind knobs, the sweep pin, the RAM-guard pin) KEEP THE UNIT'S VALUE, and every OTHER allow-listed name takes THE `.env`'S VALUE, with the inherited value as the fallback ⇒ for the rows above, the unit's `Environment=` line WINS for the role and the binds, and the shared `.env` wins for the rest.**

| # | Field (yaml key under `live_views`) | Env var | Type | Default | ABSENT ⇒ |
|---|---|---|---|---|---|
| 1 | `standalone_role` | `ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE` | `str \| None` | `None` | **NEUTRAL** — no standalone role ⇒ the app behaves exactly as today (phase B's `resolve_role(None, None) → None`). **THE ROLE IS HONOURED ONLY FROM THE ENVIRONMENT TIER — THE SHARED `config.yaml` CANNOT SELECT IT** (the yaml is the one file BOTH processes read ⇒ not a per-process channel): a yaml-sourced role resolves **NEUTRAL with a LOUD log**, never a warning that still dispatches, and the resolved role's **source label reports `env` truthfully** (the LABEL has exactly two values — `env` or `none`, never `yaml`; the resolver's return's THIRD slot is the RAW VALUE'S PROVENANCE, and that is what the loud refusal line names). **CONSEQUENCES: (a) the MAIN with a yaml role line ⇒ NEUTRAL ⇒ it boots as the MAIN (safe); (b) the STANDALONE without its env var ⇒ NEUTRAL ⇒ the WRAPPER'S ROLE GUARD EXITS 78 (fail-closed, §7.3); (c) the STANDALONE with its env var ⇒ `public-surface`.** |
| 2 | `standalone_bind_host` | `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST` | `str \| None` | `None` | **NEUTRAL** — the public role falls back to `config.daemon.host` (the bind-evidence tier of the resolver, `daemon/services/live_views.py:791-817`). **ENVIRONMENT-ONLY — NO YAML FALLBACK:** the role, the bind host and the bind port are the STANDALONE'S PER-PROCESS KNOBS, and the yaml is the ONE file BOTH processes share, so it cannot be the per-process channel for any of them. **A YAML-SOURCED BIND VALUE IS IGNORED, AND THE IGNORING IS LOUD** (the ignored value rides the resolution, so the caller can name it): the failure it closes — the operator sets the bind per-unit, a `config.yaml` copied from another host carries `0.0.0.0`, and the public surface would end up on EVERY interface. |
| 3 | `standalone_bind_port` | `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT` | `int \| None` | `None` | **NEUTRAL** — the public role falls back to `config.daemon.port`; **the unit sets it explicitly to 9850**, because the fallback is the main's 9797 and two processes cannot share a port. **ENVIRONMENT-ONLY — NO YAML FALLBACK** (the same rule as row 2, for the same reason: a shared yaml cannot carry a per-process interface); a yaml-sourced port is IGNORED, LOUDLY. |
| 4 | `trusted_front` | `ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT` | `bool` | `False` | **NEUTRAL** — no front is declared ⇒ the forwarded-scheme chain behaves exactly as today (the blind read at `daemon/routers/live_views.py:1663-1669`); see §11.5. **SHAPED DIFFERENTLY, ON PURPOSE: THE ENVIRONMENT WINS, THE YAML MAY SERVE AS A DEFAULT, AND A DISAGREEMENT IS WARNED — NAMING BOTH VALUES.** Both processes sit behind the SAME edge, so a shared default is coherent, and the MAIN's unit is not this lane's artifact, so environment-only would silently strip XFF trust from the main — a regression this release will not introduce. **What must NOT happen is the operator's per-process statement being DEFEATED.** (The comparison is on the PARSED bools, never the raw strings; a malformed ENV value is ignored and reported LOUDLY; a malformed YAML value FAILS LOUD.) **AND THIS ANCHOR'S SOURCE LABEL MAY READ `yaml` — ON PURPOSE: the `env`/`none` vocabulary belongs to the ROLE's label ALONE (the role's yaml tier is REFUSED, never honoured), while this anchor's yaml tier IS honoured as a default. The two labels are different fields and must not be read as one rule.** |

**The pre-existing shared base is NOT a new key:** `live_views.external_base_url` (`daemon/config.py:6382-6389`, env `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL`) stays as it is — it is the MINTED-LINKS key (§8) and it is already flat, env-populatable and shared by both processes. **THE YAML CANNOT SELECT THE ROLE OR THE BIND (§6.1's rows 1–3): the `config.yaml` is the ONE file BOTH processes share ⇒ it is NOT a per-process channel ⇒ the role and the bind are honoured ONLY from the ENVIRONMENT tier (a yaml-sourced value resolves NEUTRAL — or the field's default — and is IGNORED LOUDLY). ONLY `trusted_front` (row 4) keeps a yaml default. ⇒ THE INVARIANT, STATED ONCE: THE SHARED YAML NEVER DEFEATS THE ENVIRONMENT TIER — the yaml may serve as a DEFAULT for a SHARED concept (the trusted front), but it may NOT select a PER-PROCESS identity or interface (the role, the bind).**

### 6.2 The post-merge tier — WHY it exists (not a workaround) — **AND THE TWO CARVE-OUTS: THE ROLE AND THE BIND LEAVE IT**

**THE PRECEDENCE RULE, STATED PRECISELY — the broad form "any yaml value beats env" is WRONG, and this phase does not rely on it.** **THE GENERAL RULE (pydantic-settings):** the yaml block is applied as **init kwargs**, and an explicitly-passed init kwarg beats env — **even an explicit `None`** (the tree's own note at `daemon/config.py:11195-11200`: *"pydantic-settings treats an explicitly-passed init kwarg — even `None` — as taking priority over environment variables"*). **THE TWO NARROW EXCEPTIONS:** `load_config` **strips the None-valued keys** of the `live_views` block (`:11052-11055`) and of the `skill_evolution` block (`:11194-11208`) **before** the block is applied ⇒ **for a key IN THOSE TWO BLOCKS, a None-valued yaml key does NOT shadow env** — the env tier (else the default) fills it. **⇒ THE RULE THIS PHASE RELIES ON, FOR THE FOUR NEW KEYS (they live in the `live_views` block):** a **NON-NONE** yaml value beats env; an **ABSENT or None-valued** yaml key does **not** (the env tier, else the default, fills it). **MEASURED** against the tree's own `.venv` (pydantic 2.12.5 / pydantic-settings 2.13.1): a nested init kwarg beats env; an ABSENT nested key IS filled by the env; an explicit nested `None` is NOT (it shadows env) — which is exactly why the `live_views` None-strip is load-bearing here. **THE ROLE AND THE BIND ARE THE CARVE-OUTS (§6.1's rows 1–3): the ROLE and the BIND are honoured ONLY from the ENVIRONMENT tier, so a NON-NONE yaml `standalone_role` does NOT beat env — it resolves NEUTRAL with a LOUD log — and a yaml-sourced bind value does NOT beat env either: it is IGNORED, LOUDLY. Only `trusted_front` (row 4) keeps the yaml tier, as a DEFAULT under the env tier.** Consequences:

1. The install `config.yaml` is **shared** by the main and the standalone ⇒ a yaml-only role could never distinguish them.
2. A `DAEMON_PORT=9850` in the unit would be **silently shadowed** by the install yaml's `daemon.port: 9797`.
3. ⇒ the role and the bind must be **per-process**. **BOTH ARE HONOURED ONLY FROM THE ENVIRONMENT TIER (§6.1's rows 1–3) — the yaml CANNOT select either (a yaml-sourced role resolves NEUTRAL with a LOUD log; a yaml-sourced bind is IGNORED, LOUDLY), and the role's SOURCE LABEL reports `env` truthfully. The `trusted_front` anchor (row 4) is the ONE exception: the env tier wins, the yaml may serve as a shared default, and a disagreement is warned naming both values.**

**The tier is applied to the ROLE AND THE BIND ONLY — never to a second family of knobs.** It is exposed in the config surface (§6.1), in the guideline (§6.3) and in the absent-config ledger (§6.4).

### 6.3 The guideline

**NEW `docs/guidelines/guideline-live-views-standalone.md`** using the EXACT 1–10 skeleton of `docs/guidelines/TEMPLATE.md`: `## 1. Purpose & doctrine` · `## 2. States` · `## 3. EXACT enablement steps` · `## 4. The rules that bite` · `## 5. Verification & probe` · `## 6. Evidence discipline` · `## 7. Rollback` · `## 8. First real use` · `## 9. Status` · `## 10. Source-of-truth pointers`. **"A section with nothing to say says 'none' — it is never deleted."**

Its content, in skeleton order: the doctrine (one artifact, one version, one promote; the public surface is a SEPARATE PROCESS; absence resolves to NEUTRAL; **the role is ENV-ONLY — the shared yaml cannot select it**); the states (role absent / role `main-fenced` / role `public-surface`; enabled / disabled; fresh / stale-version); the EXACT enablement steps (the unit install, the role env, the bind, the fleet reservation, the ufw allow rules, the flip + the main restart); **the rules that bite** (the yaml-beats-env precedence **AND ITS TWO CARVE-OUTS — the role and the bind are ENV-ONLY and the trusted front lets the yaml serve as a shared default under the env tier, with the invariant stated once: the shared yaml NEVER DEFEATS the environment tier**; the post-merge tier for the shared base; the tripwire reads the RUNTIME value; the boot log is the evidence; the guard tables; the single worker; the env allow-list; the no-CORS posture); the verification & probe (`curl` the health route; the `[STARTUP-MANIFEST]` line; the tripwire token); the evidence discipline (**the boot log is the evidence of record, never the file**); the rollback (stop the unit; unset the role; the main serves the public surface again); the first real use; the status; the pointers (the runbook, the passcode deployment runbook, the two stale runbooks §6.5).

### 6.4 The absent-config ledger rows + the pin re-stamp — **OWNED** (step **A17**; `plan.md` §10 Q2: the ruling STANDS — these ARE this plan's work)

**OWNERSHIP — SETTLED, NOT PENDING.** The two files are MINE: `docs/guidelines/guideline-absent-config-neutral.md` (the §3 exception-table rows + the §7 TOKEN pins) and `tests/unit/test_guideline_absent_config_neutral_pins.py` (`EXPECTED_PIN_COUNT` + the kind-mix assertion). **NEITHER IS FIX-LANE-OWNED** (the fix lane's three tips touch neither) ⇒ the edit does not cross the fix lane. **THE PROOF IS THE PINS TEST ITSELF:** it parses the §7 register, asserts the pin count by `==` (`EXPECTED_PIN_COUNT`, 43 at the shipped tip), asserts the kind mix and resolves EVERY pin green against the tree ⇒ a missing pin, a stale count or a rewired token REDS it. **THE §3 ROWS ARE PROVEN BY REVIEW, NOT BY THE SUITE** (no test asserts a table row) ⇒ the rows are added in the SAME change as their pins — never rows without pins, never pins without rows. **THE RE-STAMP IS DONE — THE COUNT IS 43 AT THE SHIPPED TIP (the prod-fence-libpq-fix lane's merges `a9b14d262`, `8f242638b` are BOTH ancestors of the tip):** the count was re-stamped from `--collect-only` AT THE SHIPPED TIP, after the prod-fence-libpq-fix lane's merges into the same two files (`a9b14d262`, `8f242638b`) — a stale count breaks BOTH lanes. **PACKS.md IS NOT OURS (Q1): the rows below are RECORDED for the tester, not edited.**

**§3 rows** (the table shape is `| # | Knob | ABSENT => | Direction | Code site (pinned) | DOCUMENTED + EXPOSED by |`; the existing table ends at row 11):

| # | Knob | ABSENT => | Direction | Code site (pinned) | DOCUMENTED + EXPOSED by |
|---|---|---|---|---|---|
| 12 | `ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE` | NEUTRAL — no standalone role ⇒ the app behaves exactly as today (no fence, no second process, no mount change) — **AND THE ENV TIER IS THE ROLE'S ONLY SOURCE (the shared yaml CANNOT select it — §6.1)** | NEUTRAL | `daemon/config.py` (token-pinned at the field anchor) | the Field description + the new guideline §2 + the resolver docstring — **AND THE ENV-ONLY RULE ITSELF IS EXPOSED BY ALL THREE (the Field description says the ENV TIER is the role's only source; the guideline §2 says the shared yaml cannot select it; the resolver docstring says the yaml arm resolves NEUTRAL, LOUD — and that the source label reports `env` truthfully)** — **LANDED** (`docs/guidelines/guideline-absent-config-neutral.md:102`) |
| 13 | `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST` | NEUTRAL — the public role falls back to `config.daemon.host` — **AND THE ENV TIER IS ITS ONLY SOURCE (a yaml bind is IGNORED, LOUDLY — §6.1)** | NEUTRAL | `daemon/config.py` (token-pinned) | the Field description + the guideline §4 — **AND THE ENV-ONLY RULE ITSELF IS EXPOSED BY BOTH (the Field description says the ENV TIER is the bind host's only source and names the yaml value as IGNORED; the guideline §4 says a yaml-sourced bind DOES NOT TAKE EFFECT and names the `0.0.0.0`-copied-config failure it closes)** — **LANDED** (`docs/guidelines/guideline-absent-config-neutral.md:103`) |
| 14 | `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT` | NEUTRAL — the public role falls back to `config.daemon.port` (the unit sets 9850 explicitly) — **AND THE ENV TIER IS ITS ONLY SOURCE (a yaml bind is IGNORED, LOUDLY — §6.1)** | NEUTRAL | `daemon/config.py` (token-pinned) | the Field description + the guideline §4 — **AND THE ENV-ONLY RULE ITSELF IS EXPOSED BY BOTH (the Field description says the ENV TIER is the bind port's only source and names the yaml value as IGNORED; the guideline §4 says a yaml-sourced port DOES NOT TAKE EFFECT and names the port-collision failure it closes)** — **LANDED** (`docs/guidelines/guideline-absent-config-neutral.md:104`) |
| 15 | `ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT` | NEUTRAL — no front declared ⇒ the forwarded-scheme chain behaves exactly as today (the blind read) | NEUTRAL (the ANCHOR's absence is the no-op; the tightening is opt-in) | `daemon/config.py` (token-pinned) + `daemon/services/standalone_mode.py` (token-pinned) | the Field description + the guideline §4 — **AND ITS SHAPE IS DIFFERENT ON PURPOSE: the ENV tier wins, the yaml may serve as a shared default, and a disagreement is WARNED naming both values (§6.1's row 4)** — **AND THAT DIFFERENT SHAPE IS EXPOSED BY ALL THREE (the Field description says the ENV tier wins and the yaml is a DEFAULT; the guideline §4 says a disagreement is WARNED with BOTH values named; the resolver returns the PARSED env/yaml pair so the caller can name both — and its `source` may read `yaml` ON PURPOSE, unlike the role's label)** — **LANDED** (`docs/guidelines/guideline-absent-config-neutral.md:105`) |

**§7 pins — TOKEN form by default.** The register's own rule: TOKEN pins are the DEFAULT because sibling lanes edit the cited files and line numbers rot; LINE pins only for files no concurrent lane edits. `daemon/config.py` is concurrently edited ⇒ **every new pin is TOKEN**. The proposed additions (7):

```
daemon/config.py :: standalone_role: str | None = Field(
daemon/config.py :: standalone_bind_host: str | None = Field(
daemon/config.py :: standalone_bind_port: int | None = Field(
daemon/config.py :: trusted_front: bool = Field(
daemon/services/standalone_mode.py :: STANDALONE_ROLE_ENV_VAR
daemon/services/standalone_mode.py :: def evaluate_mint_base(
daemon/standalone_public_app.py :: PUBLIC_ALLOWLIST
```

**The pin COUNT — LANDED, RE-STAMPED AT THE SHIPPED TIP.** The register now ships **43** pins (4 line/range + 39 token) and the test asserts `EXPECTED_PIN_COUNT == 43` exactly (`tests/unit/test_guideline_absent_config_neutral_pins.py:165` — `EXPECTED_PIN_COUNT` — asserted in THAT file at `:744`; **the SAME test file's** `MIN_PINS` floor is **43** at `tests/unit/test_guideline_absent_config_neutral_pins.py:172`, asserted in THAT file at `:748` — **ALL FOUR NUMBERS ARE LINES OF THE TEST FILE, NOT OF THIS ONE; this document's own `:165`/`:172` are PUBLIC_ALLOWLIST entries and must never be read as the pin constants**) — a delete REDs, an add REDs. **THE SEVEN NEW TOKEN PINS ARE IN THE REGISTER** (`docs/guidelines/guideline-absent-config-neutral.md:296-301`). **COUNTS IN A REGISTRY ARE CLAIMS — the count is re-stamped from `--collect-only`/the register AT THE SHIPPED TIP; the number above is the SHIPPED value, not the plan's arithmetic.**

**The PACKS.md rows — RECORDED FOR THE TESTER, NOT EDITED** (Q1: `.agents/tester/PACKS.md` is NOT OURS — one editor per file; the tester's leg registers the THREE new phase-A unit-test files and its own proof pack). This phase RECORDS the rows and the three test-file paths below; the tester writes them into PACKS.md. (Two rows; the row shape is `| Pack / leg | Invocation | Scope | Last run | Status |`; the pack id shape is `<slug>_unit_test` with the script at `test/packs/<pack_id>.sh`; "a pack that is not registered is not gate-verifiable"):

| Pack / leg | Invocation | Scope | Last run | Status |
|---|---|---|---|---|
| `standalone_public_role_unit_test` (NEW) | `cd $WT && PYTHON_BIN=${PYTHON_BIN:-$WT/.venv/bin/python} timeout 300 bash test/packs/standalone_public_role_unit_test.sh` — fences CARRIED IN-SCRIPT: per-variable DB unset (never the glob form), `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned EXPLICITLY, `PYTHONDONTWRITEBYTECODE=1`, a NON-VOLATILE scratch root | `tests/unit/test_standalone_public_role.py` + `tests/unit/test_standalone_mode_mint_base.py` — **LANDED: BOTH FILES EXIST at the shipped tip** (the row carries the `--collect-only` count, never a guess) | — | — |
| `standalone_mode_fence_unit_test` (NEW) | same fence shape | `tests/unit/test_standalone_mode_fence.py` — **LANDED: THE FILE EXISTS at the shipped tip** (phase B adds the mount-level assertions to the same file ⇒ the count is re-stamped AFTER phase B lands) | — | — |

**One row may cover two files** — the precedent `ram_guard_truth_unit_test` covers two. If the leader prefers one-row-per-file, the first row splits into two; either way the NODE COUNTS are re-stamped from `--collect-only` at the shipped tip.

### 6.5 The two runbooks that become STALE (report by path — not edited by this phase)

- `docs/runbooks/live-views.md` — §0's "the single edge rule" and the nginx block pointing at `127.0.0.1:9797`; §9.1's "pointing at the existing `ensemble-live:9797` Service". Both describe a single-port world that no longer exists.
- `docs/runbooks/live-views.md` — §9.1 says the lane is the canonical gate **"in BOTH deployment states"** (`docs/runbooks/live-views.md:270`), and there is now a **THIRD** placement (the standalone's own port). **THE PASSCODE-DEPLOYMENT RUNBOOK IS NOT THE STALE ONE: it already says the namespace holds "in every deployment placement" (`docs/runbooks/live-view-passcode-deployment.md:9-12`) and it ALREADY names the third placement at `:14`.**
- `docs/guidelines/guideline-live-views-passcode.md` §2 — the "State A backend + timeout 5m" description.

These three files are **NOT owned by this phase** (the brief's list names only the two new docs). They are **REPORTED BY PATH** with the exact stale text quoted above, for the owner to update. The new runbook `docs/runbooks/live-views-standalone.md` carries the current truth.

---

## 7. The unit artifact (ARTIFACT ONLY — never applied) — **CORRECTED 2026-12-19: applied on the live host 2026-12-18 (installed + enabled + running)**

### 7.1 `scripts/systemd/ensemble-views.service` — the full content this plan specifies

```ini
# Ensemble public live-views surface (standalone role) — ARTIFACT, not applied.
# The house shape is inherited from scripts/systemd/ensemble-daemon.service
# (the ONLY .service in the repo, and a TEMPLATE that is never installed
# as-is — scripts/upgrade/adopt-unit.sh:352-363 resolves it by a hard-coded
# path, so a second template needs an explicit resolver arm: §7.5).
[Unit]
Description=Ensemble public live-views surface (standalone role)
After=network-online.target ensemble-main.service
Wants=network-online.target
# PartOf propagates the promote's STOP and RESTART of ensemble-main to this
# unit; it does NOT propagate FAILURE.
# NO Requires=, NO BindsTo= — those would kill the public surface with the
# main, which is the opposite of the goal.
PartOf=ensemble-main.service

[Service]
Type=simple
User=nea
WorkingDirectory=/home/nea/agents-ensemble
# The exec WRAPPER, NOT launcher.sh (launcher.sh runs the boot sweep that
# reaped the live launcher+daemon pair in the 2026-10-31 incident) and NOT
# EnvironmentFile= (D-Bus exposes every secret in it to any local uid).
# The wrapper is at <INSTALL_DIR>/scripts/systemd/ — STABLE, UNDER the install
# root, NOT under current/ (re-pointed at every promote — a wrapper there would
# be LOST). BOTH lines below are needed — the wrapper takes the install root
# from ENSEMBLE_INSTALL_DIR and finds launcher.sh there; without it the wrapper
# resolves its OWN directory (scripts/systemd) as the install root, finds
# no launcher.sh beside it and refuses (exit 78) before anything else runs.
ExecStart=/home/nea/agents-ensemble/scripts/systemd/ensemble-views
Restart=on-failure
RestartSec=10
# 75 = the boot DB preflight's tempfail (the wrapper retries it in-process
# with a capped backoff; systemd must not add a second supervisor);
# 78 = a configuration refusal (never retried).
RestartPreventExitStatus=75 78
SuccessExitStatus=143
KillMode=mixed
StandardOutput=journal
StandardError=journal
TimeoutStopSec=90
# The unit carries NO .env-derived Environment= lines (the zero-env
# contract: systemd exposes Environment= to ANY local uid via D-Bus, and
# unit-file mode 0600 does not gate that read). Every line below is a
# NON-SECRET operational marker; the secrets are supplied by the wrapper
# from an explicit per-variable allow-list.
Environment=MALLOC_ARENA_MAX=2
Environment=ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface
Environment=ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST=192.168.1.151
Environment=ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT=9850
# Pinned EXPLICITLY — never `env -u` on it (that strips the ambient guard
# and the boot sweep then kills LIVE processes).
Environment=ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
# The RAM-guard boot sweep is host-wide and prefix-only (it reaped a
# SIBLING commission's live execution at 2026-12-12 18:36:11Z): run here it
# would stop the MAIN's live tool lanes. Pinned OFF for the same reason as
# the sweep pin above — the unit states the intent explicitly and the
# wrapper passes the name through its allow-list, so the value reaches the
# daemon. Belt-and-braces with the sweep pin: a fall-through to the MAIN
# path would otherwise inherit the guard's default.
Environment=ENSEMBLE_RAM_GUARD=0
# The install root — NON-SECRET, and the WRAPPER ALONE consumes it (it is
# NOT in the wrapper's allow-list, so it never reaches the daemon's
# environment). The wrapper lives in scripts/systemd/, so its own directory
# is not the install root; without this line the wrapper refuses (exit 78).
Environment=ENSEMBLE_INSTALL_DIR=/home/nea/agents-ensemble

# ── The sandbox (the perimeter) ────────────────────────────────────────────
# This unit is INTERNET-FACING and runs as the MAIN's uid, whose environment
# holds the LLM proxy key: an RCE in the public surface would reach the
# MAIN's secrets laterally. These directives are the blast-radius bound.
#
# DELIBERATELY ABSENT (each for a stated reason):
#   ProtectHome=yes             — ExecStart and the install live under /home;
#                                 it would stop the start outright.
#   MemoryDenyWriteExecute=yes  — PyInstaller needs W->X mappings.
#   SystemCallFilter=…          — only after a MEASURED boot (an unmeasured
#                                 seccomp filter breaks the binary silently).
NoNewPrivileges=yes
ProtectSystem=full
ProtectHome=read-only

# ── The write paths (the surface must be able to WRITE) ───────────────────
# THE RULING: "the boot surviving is not the contract; the public surface
# must be able to WRITE." ProtectSystem=full and ProtectHome=read-only make
# the WHOLE hierarchy read-only, and the install lives under /home — so
# without the line below the daemon's own data dir would be unwritable and
# the tmp-images substrate could never be created at boot.
#
# ReadWritePaths= TAKES PRECEDENCE over both. systemd.exec(5) (the host's
# own man page, systemd 255): "Paths listed in ReadWritePaths= are
# accessible from within the namespace with the same access modes as from
# outside of it." and "Nest ReadWritePaths= inside of ReadOnlyPaths= in
# order to provide writable subdirectories within read-only directories."
# ⇒ ONE read-write PARENT re-opens its whole subtree: the data dir's ROOT
# is the entry, and every substrate under it is covered by it.
#
# THE DATA DIR — <install>/data. It resolves to the RELATIVE "./data": the
# house chain is ENSEMBLE_DATA_DIR > DATA_DIR > ./data
# (daemon/__main__.py:239-243 and daemon/standalone_public_lifespan.py:
# 96-107), the wrapper cd's to the install root (scripts/systemd/
# ensemble-views:234), this unit states WorkingDirectory= and
# ENSEMBLE_INSTALL_DIR= at that same install root, and NEITHER DATA_DIR
# NOR ENSEMBLE_DATA_DIR is in the wrapper's allow-list — so the daemon's
# environment never sees one and the relative default is what resolves.
#
# EVERY WRITE IT COVERS (each sourced):
#   * ensemble.json     — the config persist, atomic (temp + os.replace):
#                         daemon/ensemble_config.py:228-242 (save) and
#                         :185-226 (load_or_create → save at :225);
#   * tmp_images/       — the tmp-images substrate: the store's init()
#                         mkdir's it AT BOOT (daemon/services/
#                         tmp_image_store.py:149,153,160-166; the public
#                         role builds the store at daemon/
#                         standalone_public_lifespan.py:269-275), and the
#                         blobs + their sidecars land in it
#                         (tmp_image_store.py:361-369, :402-406);
#   * logs/ensemble.log — the rotating file log (10 MB x 5):
#                         daemon/logging_setup.py:81 (./data/logs — the
#                         house default of DAEMON_LOG_DIR) and :155-157
#                         (makedirs + RotatingFileHandler); the installer
#                         runs on this role's serve path
#                         (daemon/__main__.py:499-509);
#   * instances.db      — the sqlite fallback backend (the live install is
#                         postgres): PersistenceConfig.db_path, the field
#                         default "./data/instances.db" (daemon/config.py:
#                         1937 as of 2026-12-13 — cited by NAME because
#                         daemon/config.py is being edited in flight), and
#                         daemon/persistence.py:205 (the parent mkdir);
#   * every other file the daemon writes under its data dir.
#
# NOT HERE, AND WHY: the port-ownership claim file
# (/tmp/ensemble-port-claims-<uid> — daemon/services/port_ownership.py:
# 127-142) and the PyInstaller extraction dir (_MEI*) live under the
# unit's PRIVATE /tmp (PrivateTmp=yes below). The project-scoped live-view
# roots (planning, designer-artifact) are READ-ONLY roots served from the
# projects' workdirs; the public role's write path is the DB-backed
# interactive service, not the filesystem.
ReadWritePaths=/home/nea/agents-ensemble/data
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
SystemCallArchitectures=native
CapabilityBoundingSet=
UMask=0077
MemorySwapMax=0

# A SINGLE uvicorn worker: N workers would multiply the passcode
# rate-limit capacity (5 burst / 5 per minute per IP by default) by N.
MemoryHigh=1G
MemoryMax=1600M
CPUQuota=200%
# NO WatchdogSec — sd_notify is not wired (the house precedent).

[Install]
# The .wants symlink makes `systemctl start "$ENSEMBLE_RESTART_UNIT"`
# bring BOTH units onto the new current/ — closing the skew window.
WantedBy=ensemble-main.service
```

**The zero-env contract, stated precisely:** the prohibition is on **SECRET-BEARING** `Environment=` lines. The `Environment=` lines above carry a libc tunable, a role name, a bind host/port, a sweep pin, a RAM-guard pin and the install root (the last one consumed by the WRAPPER ALONE — it is not in the wrapper's allow-list, so it never reaches the daemon's environment) — **no secret** — and their D-Bus visibility is harmless. The secrets (`SYSTEM_ENCRYPTION_KEY`, the `POSTGRES_*` family) are supplied by the wrapper's allow-list, NOT by the unit.

**The main's stop semantics are mirrored** (the main's unit has NO `EnvironmentFile=` and NO `Memory*`/`CPU*` limits at all — measured): `RestartPreventExitStatus` (78 on the main, 75 **and** 78 here — the superset is the standalone's own DB-preflight exit), `SuccessExitStatus=143`, `KillMode=mixed`, `TimeoutStopSec=90`.

**The bind is `192.168.1.151:9850`** — a `127.0.0.1` bind is unreachable by the remote Envoy (the edge reaches this host as a LAN peer).

**The blast radius is TIGHTER than the architect's "anything on the private/cluster LAN" — MEASURED AND CORRECTED:** `ufw` is ACTIVE with `Default: deny (incoming)` and `9797/tcp` allowed from the five node IPs `192.168.1.101-105` ONLY (plus `22/tcp`). **There is NO wildcard-port rule ⇒ 9850 needs FIVE PER-NODE ALLOW RULES — an OPERATOR ACT, not ours.** Reachability is the **cluster nodes' EGRESS** (where the Envoy pods live) plus loopback; the public path still works without `192.168.1.151` being publicly routable because traffic arrives from the Envoy's node. **The port's protection is the Envoy vhost + the passcode gate + the per-view write token — NOT loopback.**

### 7.2 The unit's dependencies (the semantics and their reason)

`PartOf=` propagates the promote's stop/restart of `ensemble-main` to this unit; `[Install] WantedBy=ensemble-main.service` writes `ensemble-main.service.wants/ensemble-views.service`, so `systemctl start "$ENSEMBLE_RESTART_UNIT"` **also starts the views unit** — both come up on the new `current/`, closing the skew window. `Requires=`/`BindsTo=` are **REJECTED**: they propagate main FAILURE, so the public surface would die with the main (the opposite of the goal). The pair gives restart-together **without** failure-coupling: a main crash leaves the public surface serving.

### 7.3 The exec wrapper's contract (`scripts/systemd/ensemble-views`)

1. **Resolve `INSTALL_DIR` the house way** (`launcher.sh:6081` — resolve through the symlink to the physical dir) and `cd` to it (`:6102`).
2. **Load `<INSTALL_DIR>/.env`** with the house `load_env_file` semantics (`launcher.sh:213-261`): `KEY=VALUE` lines; `#` comments; an optional `export` prefix; optional surrounding quotes; whitespace trimmed; keys must match `^[A-Za-z_][A-Za-z0-9_]*$`; `PATH=` is REFUSED as supervisor-owned; quote-aware, inline-comment-aware value resolution; **no `eval`**; last-wins; loaded ONCE per process. **THE PRECEDENCE RULE — STATED HERE AND IN THE CONFIG-FIELD AREA (§6.1), MEASURED: `load_env_file` EXPORTS EVERY PARSED KEY UNCONDITIONALLY (`launcher.sh:258` — `export "$key=$value"`) ⇒ THE `.env` OVERRIDES AN ALREADY-PRESENT ENVIRONMENT KEY (last-wins); the ONE exception is `PATH`, which the loader REFUSES outright (`launcher.sh:251-254`). THE WRAPPER LAYERS ITS OWN TIER ON TOP OF THAT HOUSE RULE (`scripts/systemd/ensemble-views:278-291`): the UNIT-OWNED names (`ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE`, the two bind knobs, the sweep pin, the RAM-guard pin) KEEP THE UNIT'S VALUE, and every OTHER allow-listed name takes THE `.env`'S VALUE, with the inherited value as the fallback.**
3. **Build the child environment from an EXPLICIT PER-VARIABLE ALLOW-LIST** — **scrubbed per variable BY NAME, NEVER by glob** (the house rule: `env -u POSTGRES_*` is a silent no-op because bash does not glob env names).
   - **Allowed (18 names):** `SYSTEM_ENCRYPTION_KEY`; the `POSTGRES_*` family **by name** (`POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`) **plus `ENSEMBLE_POSTGRES_ENV_OVERRIDE`**; `PATH`, `HOME`, `LANG`; `MALLOC_ARENA_MAX`; the role marker and the bind knobs (`ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE`, `..._BIND_HOST`, `..._BIND_PORT`); `ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT` (**the .env's trusted front must reach BOTH processes — the main directly, the standalone through this wrapper; without it the main's per-IP bucket keys on the REAL client IP while the standalone's keys on the EDGE's — the asymmetry the bucket exists to prevent**); `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES`; **`ENSEMBLE_RAM_GUARD`** (WITH ITS VALUE — the wrapper passes only non-empty names, so an empty value would leave the guard at its default); **`FORWARDED_ALLOW_IPS`** — **THE 18th NAME ADDED TO THIS ALLOW-LIST (it is the 12th ENTRY of the 18-entry array — `scripts/systemd/ensemble-views:149`), NOT an array position. THE ANCHOR ALONE CANNOT CARRY THE ADDRESS: `trusted_front` is a BOOL and CANNOT CARRY AN ADDRESS, so the ADDRESSES live in uvicorn's own trusted-proxy list.** **WHAT THE NAME ACTUALLY DOES — RE-DERIVED FROM THE CODE: IT SUPPLIES THE ADDRESSES FOR UVICORN'S TWO REWRITES — the SCHEME chain from `X-Forwarded-Proto` (`scope["scheme"]`) and `scope["client"]` (the first-UNTRUSTED XFF entry) — and ONLY when the immediate peer is in the list; it does NOT strip the header. **THE ANCHOR IS NOT THE MASTER SWITCH — TWO INDEPENDENT GATES.** (a) **UVICORN's `ProxyHeadersMiddleware` is gated on the LIST and its peer check, NOT on the anchor:** with the anchor DECLARED the resolver passes `{"proxy_headers": True, "forwarded_allow_ips": <the parsed env list>}` (`daemon/services/standalone_mode.py:470-502`), and an EMPTY parsed list is passed as `[]` — which trusts NOBODY, fail-closed (`:487-492`); with the anchor ABSENT the resolver passes NO KWARG, and uvicorn then falls back to ITS OWN default — `os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1")` (`uvicorn/config.py:338-342`) ⇒ **an UNSET list does NOT mean nobody is trusted: the default trusts `127.0.0.1`.** (b) **The APP-layer `TrustedFrontSchemeMiddleware` (`daemon/standalone_public_app.py:229-274`) IS the one gated on the ANCHOR:** `not self._anchor_declared` ⇒ a PASS-THROUGH (`:271-274`), the request untouched. **AND THE WRAPPER EXPORTS `FORWARDED_ALLOW_IPS` WHENEVER IT IS NON-EMPTY, REGARDLESS OF THE ANCHOR** (allow-listed and NOT unit-owned — §7.3, `scripts/systemd/ensemble-views:285-291`). **⇒ THE INVERSE MUST BE STATED: ANCHOR OFF + LIST SET ⇒ uvicorn's env-var fallback still takes the list ⇒ uvicorn REWRITES the scheme ⇒ the `Secure` grant cookie IS issued.** The N7 consequence therefore holds for its OWN reason, not the anchor's: **with the anchor DECLARED but the list EMPTY the explicit `[]` makes uvicorn trust NOBODY** — NO uvicorn rewrite ⇒ the app sees the HOP SCHEME behind the edge ⇒ the `Secure` grant cookie is NEVER issued ⇒ the cookie-read lane goes INERT over plain HTTP (the plan's own N7 observation).** **WHAT IT DOES NOT DO — THE NAME DOES NOT CHANGE THE PASSCODE BUCKET KEY: the bucket PARSES `X-Forwarded-For` ITSELF (`_rightmost_xff_ip` — the RIGHTMOST entry; the socket peer is only the no-XFF FALLBACK — `daemon/routers/live_views.py:1034-1063`) and NOTHING gates that parse, so the trusted list does not reach it. The earlier rationale in this packet (a bucket-key asymmetry closed by the 18th name) named a mechanism the code does NOT have — it is KEPT IN THE RECORD as HISTORY, not deleted.**
   - **`ENSEMBLE_RAM_GUARD` IS ALLOW-LISTED, WITH ITS VALUE** — the unit pins it to `0` (§7.1) and the wrapper passes only NON-EMPTY names, so the VALUE must travel or the guard sits at its default. The RAM-guard boot sweep is unreachable in the standalone's role lifespan and is host-wide/prefix-only in any case (§7.8) ⇒ the pin is the belt-and-braces for the fall-through case (a config-conflict fall-through to the MAIN path would otherwise inherit the guard's default).
   - **EXCLUDED — the LLM proxy key** (`OPENAI_API_KEY` / `BYOK_API_KEY`): the key is **not needed at boot** (`LLMConfig.api_key` defaults to `""` — `daemon/config.py:248` class, `:279` field; the manager only passes it as a config value, `daemon/manager.py:918` and peers; the only boot hard-fails are the DB preflight (exit 75/78, `daemon/__main__.py:208`, `:347`) and the auth-config preflight (78)). The exclusion is load-bearing: `/proc/<pid>/environ` is same-user readable.
   - The wrapper **FORKS the binary as its CHILD and WAITS** (`scripts/systemd/ensemble-views:425` — `env -i "${CHILD_ENV[@]}" "$BIN" &`, then `CHILD_PID=$!` and `wait "$CHILD_PID"`; the trap at `:377-379` FORWARDS every signal to that child) — **it does NOT `exec`**, so the wrapper's process image STAYS THE WRAPPER and the daemon is its CHILD (the runtime verifier's TERM → forward → graceful shutdown → exit 143 is fork-plus-forward behaviour, not exec behaviour). Never `launcher.sh`, never a boot sweep, never the adoption logic, never `_journal_sweep` (`launcher.sh:5394`). **THE ROLE GUARD RUNS BEFORE ANY BINARY IS LAUNCHED (fail-closed): the wrapper reads the child's role env var from the CHILD ENV it just built; if the unit's role is `public-surface` and the child env does NOT carry `ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface`, the wrapper REFUSES — exit 78, FATAL log naming the reason — and does NOT launch the binary. The guard is EXACT (quoted, case-sensitive, no pattern). ⇒ THE STANDALONE WITHOUT ITS ENV VAR RESOLVES NEUTRAL (§6.1) AND THIS GUARD IS WHAT STOPS IT.** **AND THE SECOND FAIL-CLOSED REFUSAL — THE F-1 `.env` REFUSAL: after the binary resolves, the wrapper takes the binary's PHYSICAL directory and REFUSES (exit 78, FATAL log naming the reason) IF A `.env` SITS THERE, because the frozen entry (`run_app.py`) loads a `.env` from the binary's OWN directory AFTER exec and would restore every key the allow-list dropped (`scripts/systemd/ensemble-views:21-24`, `:123-124`, `:362`) — the allow-list holds because the wrapper ENFORCES it, and `/proc/<pid>/environ` shows only the exec-time block, so the natural runtime check on it is a FALSE NEGATIVE.**
4. **The boot-retry budget on exit 75.** The standalone has no launcher, so the launcher's capped-backoff retry loop for a DB-unreachable boot is re-implemented in the wrapper (bounded). Consequence: if the budget is exhausted, the surface stays down until the unit is restarted — the runbook carries the recovery step, and `proofs-and-release.md` §A.7's SECOND pipeline leg (the LAN-IP hand-back leg probing `192.168.1.151:9850`; also §B item 8) is what fails a promote whose 9850 does not answer.
5. **FORK the binary as the wrapper's CHILD — NEVER `exec`.** The wrapper's own path does NOT match the stop-script's `ensemble-prod` pattern, but the CHILD's image IS the binary (and the CHILD — not the wrapper — is what the stop script classifies by path and TERMs) — hence the stop-path mitigation in §7.6.

**The wrapper's location.** The wrapper lives at **`<INSTALL_DIR>/scripts/systemd/ensemble-views`** — i.e. `<INSTALL_DIR>/scripts/systemd/` is a STABLE SIBLING of `current/`, directly UNDER the install root, and NOT under `current/` (a symlink re-pointed at every promote, so a wrapper placed there would be LOST at the flip) (deviation D-3 in `plan.md`; the unit's own `ExecStart` names the same path — `scripts/systemd/ensemble-views.service:29`).

### 7.4 The shipping path (the executor-family declaration)

`scripts/upgrade/executor_family.sh:83-91` — "**THE LIST IS THE SHIPPED SET — DECLARING == SHIPPING**", per-FILE, fail-closed. A wrapper script under `scripts/` that is NOT declared there does **not** ship in the payload.

⇒ **The plan requires TWO shipping declarations:**
1. **`scripts/systemd/ensemble-views` must be ADDED to `executor_family_paths()`** (`scripts/upgrade/executor_family.sh:99-131`) — the per-FILE list.
2. **`scripts/systemd/` is NOT in that list today**, so the UNIT artifact's own shipping path needs an explicit answer: either `scripts/systemd/ensemble-views.service` is added to the per-FILE list too, or a second arm is added to `scripts/upgrade/adopt-unit.sh:352-363` (which resolves the template by a HARD-CODED path — a second template needs an explicit resolver arm). **DECISION: add BOTH files to the per-FILE list** (one transport, no directory-shaped copy — a directory copy is fail-OPEN per the file's own header).

### 7.5 The stop-path mitigation — the EXPLICIT CHOICE (finding H)

**MEASURED HAZARD:** `scripts/stop-ensemble.sh:521` classifies any process whose argv executable path matches `(${ESC_DIR}|${ESC_PHYS})/(current/)?ensemble-prod( |$)` as OWNED and TERMs it (candidates `:477-494`, classification `:510-534`, TERM-as-owned `:838-884`). Tier 1b additionally matches on `comm ~ /ensemble-prod/` (`:533`). Since the mechanism is the SAME frozen binary, a standalone started as `<INSTALL_DIR>/current/ensemble-prod` **matches exactly and IS KILLED BY A PROMOTE STOP regardless of its systemd unit** — `PartOf=`/`WantedBy=` do not protect against a PID sweep.

**THE THREE OPTIONS, AND THE CHOICE:**

| Option | What it is | Verdict |
|---|---|---|
| (1) a distinct binary path | does not match `ensemble-prod` | **REJECTED** — it re-opens adopted decision #1 (one artifact, one version, one promote): `ensemble.spec:139` pins the name `ensemble-prod` and a second artifact buys a permanent skew window |
| (2) an argv[0]/path shape | tier 1a anchors on the PATH TOKEN under `INSTALL_DIR`; tier 1b still matches on `comm` unless the cwd is not the install dir | **REJECTED** — fragile (two tiers, a cwd dependency) and UNVERIFIED under the PyInstaller bootloader (`architecture-recommendation.md` §13.4) |
| (3) an **explicit views-unit stop in the pipeline** | stop the views unit BEFORE the PID sweep | **CHOSEN** |

**THE CHOSEN OPTION (3), and its consequence, stated plainly.** The promote pipeline **MUST** stop the views unit BEFORE the PID sweep runs (the promote's `2. STOP` region `scripts/upgrade/promote.sh:822-854`; the unit-stop machinery that exists today lives in `scripts/stop-ensemble.sh:745-835` via `SU_UNIT` / `ENSEMBLE_SUPERVISION_RESULT`). **AT THIS COMMIT THAT BEHAVIOUR IS NOT IMPLEMENTED — IT IS A PENDING REQUIREMENT, NOT A SHIPPED STEP: there is NO `ensemble-views`-family reference anywhere in `scripts/upgrade/promote.sh`, `scripts/upgrade/lib.sh` or `scripts/stop-ensemble.sh` (grep: zero hits in all three); the arm is a release-mechanics obligation owned by `plan.md` item D9 and it lands with the release mechanics, NOT here.** The mechanism works because the process exits and is then absent from the candidate list.

**CONSEQUENCE (named, not buried):** **the promote now OWNS the views unit's lifecycle at stop and start.** The price of running the public surface from the same binary under the same install dir. Two consequences follow, and both are already priced into the sibling artifacts: (a) the public surface is briefly DOWN during every promote (restart-together via `PartOf` + the `.wants` link); (b) the second hand-back leg (`proofs-and-release.md` §A.7 — LEG 7's negative control (ii): the LAN-IP probe on `192.168.1.151:9850`; also §B item 8) becomes **mandatory** rather than optional: it is the proof that the public surface came back on the new release. If the views unit is not running when the hand-back fires, that leg must START it (guarded by "the unit is installed"), not merely report it down — otherwise a promote leaves the public surface silently down, which is the exact failure this release exists to prevent.

**Note — THE PLACEMENT, RE-DERIVED FROM THE SCRIPT ITSELF (the earlier premise was WRONG).** `scripts/stop-ensemble.sh` **DOES source `lib.sh`** (`. "$SELF_DIR/upgrade/lib.sh"` at `:274`), so lib.sh's helpers are in scope for its whole body — the `:428-437` comment claiming it "intentionally does NOT source lib.sh" is a **STALE COMMENT contradicted by the code 150 lines above it**, and it is NOT a premise to plan against. **The PID sweep that reaps the standalone's child is in the stop script's OWN body** (`pgrep -f "${ESC_DIR}/ensemble-prod( |$)"` at `:480`, the `current/` form at `:481`, the ps-based tier-1b sweep at `:483-491`, classified by path at `:521-533`), and the promote reaches that body through `stop_via_stop_script` (`promote.sh:833` → `lib.sh:7111`, whose UNIT_MANAGED path hands the daemon stop to `systemctl stop <unit>` at `:7149-7156`). ⇒ **THE ARM'S NATURAL PLACEMENT IS THE STOP SCRIPT'S OWN BODY, IMMEDIATELY BEFORE THAT SWEEP (`:478`) — where `lib.sh` is already sourced — or in `lib.sh`'s `stop_via_stop_script` before it delegates; either way it is a real placement choice, NOT duplicated-by-design work. THE ARM IS PENDING (the chosen-option paragraph above): nothing implements it at this commit.**

### 7.6 The guard tables (finding I)

`daemon/tools/_systemctl_guard.py`:

| Table | Site | ADD |
|---|---|---|
| `LIVE_NAME_PATTERNS` (plain SUBSTRING on lower-cased command text; matched at `:745-747`) | `:202-208` | `"ensemble-views"` |
| `MEANINGFUL_PATH_PATTERNS` (REGEX whole-word; matched at `:748-750`) | `:211-215` | `("9850", r"\b9850\b")` |
| `_ENSEMBLE_TOKEN_RE` (the **third** family list — the laundering family) | `:678-680` | `"ensemble-views"` |

**What is already covered, and what is NOT:**

- `systemctl stop ensemble-views.service` issued by an agent is **ALREADY refused today** — the SYSTEMCTL leg is a STRUCTURAL parser, not the substring table: `_UNIT_FAMILY_RE = ^(?:ensemble|ens|agents[-_]?ensemble)(?:[-@.:]|$)` at `:688` matches `ensemble-views.service` by family. **No edit needed there** — but the *name* must still enter `LIVE_NAME_PATTERNS` for the non-systemctl shapes.
- `pkill -f ensemble-views` and `kill $(lsof -ti:9850)` are **NOT refused today** — the KILL leg is gated on a kill shape first (`is_kill_like`, `:717-733`) and then consults the name/port tables ⇒ **the two table rows above are the fix.**
- `daemon/tools/bash.py:2321-2327` are **ALIASES** (no literal copy) ⇒ a row added in `_systemctl_guard.py` propagates automatically. **Verify, do not assume.**
- **A THIRD family list exists** (`_ENSEMBLE_TOKEN_RE`, `:678-680`) and is easy to miss: it is the laundering family's token set. It is added to so the new unit is not the one family list that under-covers.
- The unit name is admissible to the house polkit pattern `^ensemble-[0-9A-Za-z@._-]+\.service$` (`scripts/upgrade/adopt-unit.sh:36-47`, enforced `:342-345`).
- `daemon/services/metrics_listener.py` derives its port as `base+1` (`:136`) with `DEFAULT_LISTENER_PORT=9798` (`:152`) ⇒ **9850 must never be derived that way.** The standalone starts no metrics listener, so nothing derives a port — but the guard row is what stops an agent from inventing one.

### 7.7 The RAM posture (finding J) — the REAL mechanism

**The architect's step DOES NOT EXIST.** `daemon/services/ram_guard/budget.py:288` `class BudgetLedger` is **IN-MEMORY ONLY** — it dies with the daemon, has no file, no CLI and no cross-process surface, and `reset()` has no boot-time caller; the ledger is **DERIVED from the registry** (records ∪ in-flight) every tick, never accumulated (`:60-61`). The guard governs **bash/proc EXECUTION ADMISSION**, not long-lived services — so a second long-lived daemon is not "refused admission" by the guard; it shrinks the fleet budget **INDIRECTLY** via `MemAvailable`.

**THE REAL MECHANISM FOR A LONG-LIVED SERVICE** is the unit's own **kernel cgroup `MemoryMax`** — `MemoryHigh=1G` / `MemoryMax=1600M` in the unit (§7.1), the same shape the guard uses for its own executions (`systemd-run --unit=… --property=MemoryMax=<reservation> --property=MemorySwapMax=0 --property=OOMPolicy=stop --property=KillMode=control-group`; `docs/runbooks/ram-guard-and-unit-bounds.md:146-162`, `:1195-1206`). **The cgroup cap is the containment; the ledger is not.**

**THE POOL LEAKS (measured; filed as an anomaly):** `fleet_reserved_bytes` grew `2,968,272,896 → 3,236,708,352` and `fleet_remaining_bytes` fell `2,756,018,176 → 2,474,454,220` while only **THREE** exec units were live and host `MemAvailable` **ROSE** to `9,228,596 kB` — reservations for units whose cgroup vanished are never released, so the budget tightens **MONOTONICALLY** while the memory frees up.

⇒ **THIS PLAN REQUIRES:** (a) the views unit's **FIRST BOOT MUST BE SEQUENCED AFTER the fix lane's four-coder fan-out drains** (both spend the same pool); (b) **A LEG REFUSED BY THE GUARD IS A FLEET-BUDGET FACT, NOT A DEFECT IN THE WORK** — report it; do not weaken the leg, do not "fix" the work. *(This lane hit exactly that refusal during this plan's own measurement: an exec was refused with `budget-reservation-saturated`, `fleet_remaining_bytes=80,932,864` — the evidence that the pool is saturated on this host right now.)*

**The `MemoryMax` is sized from an ESTIMATE, not a measurement** — the standalone's RSS under the trimmed lifespan is **UNVERIFIED** until it is measured (the live main's unit shows `MemoryCurrent` 806–830 MiB; a slim lifespan should be materially lower). Measure at the first boot and tighten.

### 7.8 The RAM-GUARD SWEEP — **the unit carries `Environment=ENSEMBLE_RAM_GUARD=0` WITH ITS VALUE, and the wrapper's allow-list carries the row**

**THE SWEEP CANNOT RUN IN THE STANDALONE'S ROLE LIFESPAN — IT RUNS INSIDE THE MAIN's LIFESPAN.** The boot sweep is called from the MAIN's lifespan only: `daemon/api.py:5753` `if config.ram_guard_derived_switch:` → `:5759` `_swept, _sweep_errors = _ram_boot_sweep()` (the proofs' C.5 D-9 cites the same block as `:5756-5759`), and the guard object itself is constructed only there — `_boot_ram_guard` (`daemon/api.py:5993`), called from the main's lifespan at `:3245`. **Phase A's role-scoped lifespan is a SEPARATE FILE (§3.3) that never enters either** ⇒ ****⇒ THE UNIT'S `Environment=` BLOCK CARRIES `Environment=ENSEMBLE_RAM_GUARD=0` (WITH ITS VALUE) AND THE WRAPPER'S PER-VARIABLE ALLOW-LIST CARRIES THE ROW** (§7.1's unit artifact, §7.3's allow-list). **WHY THE PIN IS THERE EVEN THOUGH THE SWEEP CANNOT RUN IN THIS LIFESPAN:** the guard's only consumers are the bash/proc TOOL lanes (`daemon/tools/bash.py:137`, `daemon/tools/proc_tools.py:150`), which the standalone does not register — but a **FALL-THROUGH to the MAIN path** (the config-conflict case the dispatch REFUSES, §3.10) would otherwise inherit the guard's DEFAULT, and the guard's boot sweep is host-wide and prefix-only: it reaped a SIBLING commission's live execution at 2026-12-12 18:36:11Z. The pin states the intent explicitly and the wrapper passes the name (with its value) through, so the value reaches the daemon.

**AND EVEN IF IT DID RUN THERE, IT WOULD BE THE WRONG THING TO RUN — THE SWEEP IS HOST-WIDE AND PREFIX-ONLY, WITH NO OWNERSHIP FILTER.** `list_exec_units` (`daemon/services/ram_guard/platform/linux_cgroup.py:727-745`) runs `systemctl list-units --type=service --all` and keeps every unit whose name starts with `UNIT_PREFIX = "ensemble-exec-"` (`:112`); `boot_sweep` (`:753-790`) then STOPS and cleans them. **Those units are the MAIN's live tool lanes** ⇒ a sweep inside the public process would stop the MAIN's running tool lanes — the exact opposite of the isolation this release exists to create.

**⇒ THE RULE, AS SPECIFIED:** `Environment=ENSEMBLE_RAM_GUARD=0` in the unit (WITH ITS VALUE — an empty value is dropped by the wrapper and the guard would sit at its default) and an `ENSEMBLE_RAM_GUARD` row in the wrapper's allow-list. **IF IMPLEMENTATION FINDS THE GUARD IS CONSULTED FROM A PATH THIS PLAN MISSED** (a path the standalone's lifespan reaches), **that path is REPORTED** — never silently added, never silently omitted. **THE OWNER-SCOPED SWEEP (the fix that would make a second process safe under a sweep) IS A SEPARATE COMMISSION** — the proofs' C.5 D-15 records it as boarded elsewhere and sequenced after its own release; **it is NOT this release's work and this release does not wait for it.**

---

## 8. The base-URL flip

### 8.1 What the flip changes — and what it does NOT (the corrected framing)

**THE FLIP CHANGES WHAT THE DAEMON MINTS, NOT WHAT THE PAGE MAY FETCH.** The fix lane makes `connect-src 'self'` an **UNCONDITIONAL FLOOR** (plus the resolved external base URL when one exists), which makes the page **ORIGIN-AGNOSTIC BY CONSTRUCTION** — it works on `www.ensem.dev` today, on `view.ensem.dev` after the flip, and under any private console name.

⇒ **THE FLIP REQUIRES NO CSP CHANGE AND CREATES NO TWO-KEYS-MUST-AGREE COUPLING. The page cannot break because the base URL moved. THERE IS EXACTLY ONE KEY IN THE FLIP'S PATH, AND THE PAGE DOES NOT READ IT.**

**What `live_views.external_base_url` IS and IS NOT.** It is the key for **MINTED LINKS** — the share URLs and the public links. It is **EMPTY today** (measured on the live daemon: there is no `LIVE_VIEWS_*` key in the live daemon's environment at all, nor in the staged `.env`). **IT IS NOT THE PAGE'S ORIGIN AND MUST NOT BE THE PAGE'S `connect-src` SOURCE: a CSP derived from an empty key is an empty CSP, and an empty `connect-src` blocks the save.**

### 8.2 The mechanism — option (c)

**NOT (a) a public code default** (a public default contradicts absence=NEUTRAL) **and NOT (b) the install file alone** (that is the drift already on record — the install `config.yaml` was edited at 12:47:21Z to pin `https://www.ensem.dev` while the running daemon (up since 10:53:16Z, config read once at lifespan) still has it **unset**, so the file and the running value already disagree, and **a NON-NONE yaml value in the `live_views` block cannot be overridden by env** anyway (the precise precedence rule, §6.2 — `daemon/config.py:11052-11056`, `:11195-11200`).

**THE MECHANISM (option (c)):**

1. **The role overlay.** When the role is `public-surface`, the role's bind host/port are read from the **ENVIRONMENT TIER ONLY (§6.1's rows 2–3 — env-only, no yaml fallback, and a yaml-sourced bind is IGNORED LOUDLY)**, while the effective public base is read from the **post-merge** tier (§3.1, §6.2). **THE ROLE ITSELF IS READ FROM THE ENVIRONMENT TIER ONLY (§6.1) — the shared yaml CANNOT select it; a yaml-sourced role resolves NEUTRAL with a LOUD log, and the role's SOURCE LABEL reports `env` truthfully.** The **shared** public base stays the yaml key `live_views.external_base_url` — both processes must agree on it.
2. **The boot log = the evidence of record, NEVER the file.** **ONE LINE, FROM THE ONE PROCESS THAT EMITS IT — the STANDALONE's slim factory (`daemon/standalone_public_app.py:663-664`), which logs ONCE; the `daemon/config.py:11047-11051` line is a DIFFERENT log (the `max_media_bytes` source-tier line), NOT this one:**
   `[LiveViews] role=public-surface role_source=env external_base_url=https://view.ensem.dev source=role-overlay bind=192.168.1.151:9850`
   **AND THERE IS NO MAIN-SIDE LINE — THE MAIN-SIDE EXPECTATION IS DROPPED, STATED NOT IMPLIED:** NO main-side emitter exists anywhere in `daemon/` (a grep for `LiveViews] role=` / `role_source=` / `source=role-overlay` returns `daemon/standalone_public_app.py` ONLY), adding one would be a **SECOND production edit in `daemon/api.py`** (phase B's contract is ONE edit — the fence mount), and the main's effective value is **ALREADY on the record through phase-B B5's tripwire**, which reads the POST-RESTART RUNTIME value and logs LOUD on a mismatch. **`source=role-overlay` IS A LITERAL IN THE FORMAT STRING, NOT a resolved tier — never expect it as a `yaml|env|default` value; `role_source=` is the DIFFERENT field that carries the role's own label. THE ROLE'S OWN SOURCE LABEL IS `env` OR `none` — NEVER `yaml`: the yaml cannot select the role (§6.1), so the role's source label has exactly two honest values, `env` (the env tier supplied it) and `none` (NEUTRAL); an env-set role is NEVER labelled `yaml`, and a yaml-sourced role is NEUTRAL and is logged LOUD, not as a source label.**
3. **The tripwire** (§8.4) — LOUD, NOT BLOCKING.

### 8.3 The resolver precedence (CORRECTED citations)

The architect's `:630-660` is the **class header + `__init__`**, NOT the chain. The precedence is **DOCUMENTED** at `daemon/services/live_views.py:633-654` and **IMPLEMENTED** at `:769-828`:

| Tier | Meaning | Implementation |
|---|---|---|
| 1 | operator override — `config.live_views.external_base_url` | `:769-771` |
| 2 | host-capture auto-detect — the most recent inbound Host the daemon actually served | `:772-790`; the machinery is `HostRecorder` at `:516-630` (**the architect's `:354-362` is `mime_for_extension`'s tail — WRONG**) |
| 3 | bind evidence `http://<bind-host>:<port>` | `:791-817` |
| 4 | path-relative | `:818-828` |

`resolve()`'s def is at `:742`. `build_public_url`'s def is at `:1456` (the architect's `:1453` is `build_url`'s return line). The resolver is constructed once, inside `LiveViewsService.__init__` (`:962`), from `config.live_views.external_base_url` ⇒ **the resolver holds a SNAPSHOT of the config value taken at construction** (a second instance of the "runtime vs config" shape — noted, not re-litigated).

### 8.4 The tripwire — the RUNTIME read, and its three states

**THE TRAP (mechanically proven, not asserted).** The authoritative CONFIGURED side is `config.live_views.external_base_url` — **read from the RUNNING process's config object (the post-merge value), NOT from the install-root `config.yaml` on disk.** A tripwire that reads the file would read the NEW value and call the flip applied while the running daemon still holds the OLD one.

**THE RUNTIME side.** The runtime mint base is the **effective base the resolver actually produces** (§8.3's chain) — NOT a re-derivation, and NOT a config read.

**THE FALLBACK FIELD — why it cannot be read from a file, and why it may be absent.** `config.auth.live_view_external_base_url_fallback` is declared at `daemon/config.py:6843-6851` with the description *"NOT an env var. Populated once at lifespan from `config.live_views.external_base_url`…"*, and the class validator `_strip_non_env_fields` (`daemon/config.py:6875-6886`) **POPS it (and `kb_mcp_auth_enabled`) from EVERY input source** — env, yaml init kwargs, and direct construction. **The ONLY legitimate writer is the documented post-construction lifespan assignment.** ⇒ **the field cannot even be set by config**; any implementation that reads the file will see a value the running daemon does not hold.

**AND THE COPY IS AUTH-ON ONLY.** `daemon/api.py:4015-4017` sits inside `if config.auth.enabled:` (the block starts at `:4014` — *"Auth ON only — with auth OFF neither the config mutation nor the app.state attributes exist"*). The copy is `config.auth.live_view_external_base_url_fallback = config.live_views.external_base_url`, followed by `app.state.auth_config = config.auth` at `:4018`. ⇒ **WHEN AUTH IS OFF, THE FALLBACK FIELD IS NEVER POPULATED.** *(The brief's cites `daemon/config.py:5582-5583` / `:5645` for this are **STALE** — those lines are the MEMOIR_POIGNANCY config block; the measured sites are `daemon/api.py:4014-4018` and `daemon/config.py:6843-6851` / `:6875-6886`.)*

⇒ **THE TRIPWIRE MUST NOT ASSUME THE FALLBACK EXISTS. IT MUST HANDLE BOTH WORLDS AND REPORT WHICH ONE IT OBSERVED.**

**THE THREE OBSERVED STATES (the tripwire names the tier it saw):**

| State | Observed | Meaning | Tripwire |
|---|---|---|---|
| **(a) THE TRAP** | the CONFIGURED key is SET **in the running object** but the RUNTIME fallback is `None` or **stale** (≠ the configured value) | the running daemon predates the flip, or the auth chain was never re-copied | **LOUD** — `LIVE_VIEWS_MINT_BASE_MISMATCH`; the message names "the auth-chain tier-2 fallback is stale — the running daemon predates the flip" |
| **(b)** | the key is UNSET **and** the runtime fallback is `None` | the daemon is minting **Host-derived** links (tier 2) or bind-evidence links (tier 3) — **this is the CURRENT live state** (the front door measured `live_views.external_base_url` as UNSET on the live daemon) | **LOUD** — `LIVE_VIEWS_MINT_BASE_UNSET`; the message names the effective tier (`host-capture` / `bind-evidence`) |
| **(c) LIVE** | the key is SET **and** the runtime fallback **EQUALS** the configured value | the flip is live | INFO — the boot log carries it |

**With AUTH OFF, state (a) is INDISTINGUISHABLE from a benign state by the fallback alone** — because the fallback is never populated. ⇒ **The tripwire must therefore ALSO report the AUTH GATE explicitly:** *"auth OFF ⇒ the auth-chain tier-2 fallback does not exist by construction; the mint base is tier-1 (operator override) and IS applied"* — a **distinct, non-alarming** observation, so the reader is never told "the flip is stale" when the flip is in fact live. **The tripwire's message names the tier it observed** (`yaml` / `env` / `host-capture` / `bind-evidence`) so the reader can tell which state they are in.

**LOUD, NOT BLOCKING, NEVER RAISING.** The main's minting is legitimate work during the transition ⇒ the tripwire WARNS and never raises; the tokens are `LIVE_VIEWS_MINT_BASE_MISMATCH` and `LIVE_VIEWS_MINT_BASE_UNSET`.

**WHERE IT RUNS.** At BOOT (after the resolver is built — the live-views wiring region of the lifespan) and at EACH MINT (the resolver's `resolve()` is cheap and the divergence is the thing that matters). **The MAIN-side call site is phase B's `daemon/api.py` edit** (phase B's file table: "USE (no edit) — the resolver + the tripwire function come from phase A"). **The STANDALONE's own call site is phase A's app factory.** The tripwire FUNCTION is a pure-ish function in `daemon/services/standalone_mode.py`:

```python
def evaluate_mint_base(*, configured_base, effective_base, effective_tier,
                       runtime_fallback_base, auth_enabled) -> MintBaseObservation
```
— pure, no I/O, no logging; the caller logs. That makes it unit-testable with no daemon state and keeps the "the tripwire never raises" property testable.

### 8.5 The flip's dependency on a MAIN RESTART — and the ORDER

**THE FLIP TAKES EFFECT ONLY AFTER A DAEMON RESTART.** The runtime fallback is populated ONCE at the lifespan; the resolver snapshots the config value at construction. ⇒ **THE TRIPWIRE MUST READ THE POST-RESTART RUNTIME VALUE, NOT THE CONFIG FILE.**

**THE ORDER (the edge route before the flip):** because the page is origin-agnostic, the flip COULD happen before the edge route is applied — but **the MINTED LINKS resolve only once the route exists**, so **THE EDGE ROUTE MUST BE APPLIED BEFORE THE FLIP**, and the flip's own effect needs the restart, which must be scheduled **AFTER** the route is live.

**THE RESTART IS A PRODUCTION ACT performed AT THE EMPEROR'S CEREMONY, NOT IN A LANE'S HANDS.** Phase A schedules nothing; it ships the tripwire, the boot log and the runbook steps.

**The sidecar is DEFERRED (deviation D-5 in `plan.md`):** the architect's `$INSTALL_DIR/.views-fence.json` sidecar needs a main-side write at the lifespan (an `api.py` edit ⇒ phase B) plus a reader in the public process. The main-side tripwire already covers the blocking divergence (the flip IS a main restart), so the sidecar adds a second channel without adding a decision.

---

## 9. The health + global-off surfaces, and the truthful tool envelope

### 9.1 The health table

§5.3 above. The additional points:

- **NOT 404 for a disabled surface** — a 404 is ambiguous for a probe and is the uniform-404 lie the public lane uses to avoid path disclosure; on a health route the truth is the product.
- **The stale-version state carries NO version fields in the anonymous body.** The versions go to the OPERATOR route (a separate path served only to a local operator, or to the journal), never to the anonymous one.
- **The main-unreachable state is 200, not 503** — the public process holds its own DB handle; depending on the main's liveness would defeat the split.

### 9.2 The global off, the `roots` drop, and `/api/info`

- **`live_views.enabled=false` mounts NOTHING of the `/views` family in BOTH processes.** On the main the mount becomes conditional (today it is **UNCONDITIONAL** at `daemon/api.py:8215`, so the paths exist and answer a uniform 404) — that is phase B's seam. On the standalone, the app factory mounts nothing of the `/views` **CONTENT** family and the health route answers 503 `disabled`. **THE `/views/livez` HEALTH ROUTE IS NOT PART OF THAT FAMILY — IT STAYS MOUNTED (it is what answers the 503 `disabled`), so "mounts NOTHING" is about the CONTENT routes, NEVER about the health route.**
- **`roots` is DROPPED on the public listener.** `daemon/api.py:8262` returns `roots` today — an enumeration oracle against the uniform-404 posture. **THE ORACLE IS THE `roots` FIELD, NOT THE ROUTE** ⇒ the standalone keeps the ROUTE at the main's path (`/views/livez`, §4.4) and drops the FIELD; its health body carries no `roots` (§5.3). Phase B's rule for the MAIN's own bodies: `roots` is dropped in every role-aware shape and retained only in the neutral shape (byte-preservation of today's deployment wins) — **those bodies are phase B's, not this phase's.**
- **`/api/info` is NOT mounted on the public app.** It is public-tagged (`daemon/api.py:7170`, among the exact templates at `:7166-7177`) ⇒ on a listener about to be internet-reachable it is a disclosure surface. The standalone mounts it nowhere.
- **The `/docs` + `/redoc` tags** (`daemon/api.py:7176-7177`) ⇒ the standalone mounts no docs.

### 9.3 The truthfulness rule

**A REPORTED VALUE MUST DESCRIBE THE SYSTEM'S ACTUAL BEHAVIOUR** (Clause 3 of `docs/guidelines/guideline-absent-config-neutral.md`). The health/disclosure bodies in §5.3 are the **real** ones — the implementer copies them into the router verbatim; they are not placeholders.

### 9.4 The truthful `view_link` envelope — **ASSIGNED TO PHASE A** (the planner's adjudication)

**The brief's framing, corrected by measurement.** The brief says *"with the subsystem DISABLED, the `view_link` envelope reports the cause as a MISSING `SYSTEM_ENCRYPTION_KEY`"*. **On this tree that is NOT what happens, and the plan says so:**

- `daemon/tools/live_views.py:338-339` already checks `if not service.enabled(): return "Error: live-views subsystem is disabled"` — **the disabled case IS already distinguished**, and it is checked BEFORE the cipher-dependent branch. (`LiveViewsService.enabled()` returns `self._config.enabled` — `daemon/services/live_views.py:971-972`; the `LiveViewsService` itself is constructed unconditionally at `daemon/api.py:2766`, and only the passcode substrate is gated on `config.live_views.enabled` at `:2808`.)
- **The reproducible defect is the CONFLATION at `:175-182`:** when the passcode service is absent, the envelope names **"missing SYSTEM_ENCRYPTION_KEY"** — but that absence has (at least) three distinct causes: the cipher could not construct, the lifespan failed for a **DB** reason (`daemon/api.py:2864-2872` catches ANY exception — "any DB failure propagates" — and leaves the service unwired), or the lifespan never ran. **The operator cannot tell them apart, and the message asserts a cause it cannot know.**
- `daemon/tools/live_views.py:388-390` is the **"could not build URL"** envelope (`service.build_url(...)` returned `None`), not the cipher envelope — the architect's line cite is imprecise; the file cites above are the measured ones.

**THE CHANGE PHASE A DELIVERS (concrete, not a cross-reference):**

**Step A14(a) — the truthful envelope in `daemon/tools/live_views.py` (MINE — the file is NOT fix-lane-owned).** The `view_link` tool's absence handling becomes a **cause-named** envelope with a small classifier, in the same shape as the other three tool surfaces' `enabled` checks:

```python
# daemon/tools/live_views.py — new module-private helper
def _passcode_absence_reason(manager, service) -> str:
    """Return the ACTUAL reason the passcode substrate is absent.
    "subsystem_disabled" | "cipher_missing" | "substrate_not_wired"
    """
    if not service.enabled():
        return "subsystem_disabled"
    try:
        ViewPasscodeCipher()          # raises ViewPasscodeCipherUnavailable
    except ViewPasscodeCipherUnavailable:
        return "cipher_missing"      # the key is unset OR invalid
    return "substrate_not_wired"     # the cipher WOULD construct ⇒ another cause
```

and the envelope at `:175-182` becomes a cause-named string, e.g.:
- `subsystem_disabled` ⇒ *"Error: live-views subsystem is disabled"* (unchanged text; it is the honest report);
- `cipher_missing` ⇒ *"Error: view-passcode service not initialized (SYSTEM_ENCRYPTION_KEY is missing or invalid — the live-views passcode substrate cannot be constructed)"*;
- `substrate_not_wired` ⇒ *"Error: view-passcode service not initialized (the passcode substrate was not wired at boot — check daemon logs for the init failure; this is NOT a missing SYSTEM_ENCRYPTION_KEY)"*.

The `ViewPasscodeCipherUnavailable` import is a **runtime import** from `daemon.services.view_passcode_service` (the same module the service lives in) — `daemon/services/view_passcode_service.py:158-165` (the typed error), `:227-247` (the constructor's two failure modes: unset ⇒ "is not set", invalid ⇒ "is invalid"). The classifier's own construction of a Fernet is microseconds and is safe: it constructs nothing persistent and leaks nothing (no key is logged).

**Step A14(b) — the SAME distinction on the twin surface `daemon/tools/board_link.py:238-246`** (which carries a byte-identical conflated envelope). Same helper, same three causes. **`daemon/tools/board_link.py` is NOT named in the fix lane's file list ⇒ it is MINE — with the caveat that if the fix lane's tip touches it, this is a report-by-path conflict, not a silent overwrite.**

**Step A14(c) — the decision on the other two surfaces, with the reasoning (the planner asked for this explicitly).**

| Surface | Measured | Decision |
|---|---|---|
| `daemon/tools/live_views.py:338-339` | already distinguishes the disabled case; carries the conflated cipher envelope at `:175-182` | **EDIT** (A14(a)) |
| `daemon/tools/board_link.py:233` + `:238-246` | already distinguishes the disabled case; carries the same conflated envelope | **EDIT** (A14(b)) |
| `daemon/tools/view_write.py:368` | `if not service.enabled(): return _error("live-views subsystem is disabled")` — truthful about the disabled case; **carries NO cipher envelope** | **NO EDIT.** The distinction is not needed there: the surface never reports a cipher cause. **AND the file is fix-lane-overlapped** (`sonic/iqa-fence` tip `bdc2ee24e`, `daemon/tools/view_write.py` +200 plus a new fence test) ⇒ an edit there would put this lane's change inside the fix lane's review surface. **REPORTED BY FILE PATH + BRANCH TIP, as instructed** |
| `daemon/tools/live_view_qa.py:334` | `if not live_views_service.enabled(): return _error("live-views subsystem is disabled")` — truthful; **no cipher envelope** | **NO EDIT** — the same reasoning: the distinction is confined to the two surfaces that actually assert a cipher cause |

**⇒ THE REASONING, STATED:** the defect is not "the disabled case is misreported" — it is **"an envelope asserts a SPECIFIC cause (`missing SYSTEM_ENCRYPTION_KEY`) for an absence that can have several causes."** The fix is to name the cause that is ACTUALLY observed. Two surfaces assert a cipher cause ⇒ they need the distinction. Two surfaces do not ⇒ they do not, and one of them is fix-lane-owned anyway.

---

## 10. The public-surface contract (four DESIGN CLAUSES)

These are **design clauses for the standalone role**, not footnotes.

### 10.1 CLAUSE 1 — the standalone app MUST NOT mount the app-wide `CORSMiddleware`

The app-wide CORS registration is `daemon/api.py:7642-7647`:

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_kwargs.get("allow_origins", ["*"]),   # :7645 — the wildcard default
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

*(The addendum's older cite `daemon/api.py:5407-5411` for the wildcard+credentials pairing is **STALE** — the pairing is at `:7642-7647`; `allowed_origins` also appears at `:7492` and `:7638-7640`.)*

**THE STRAY `access-control-allow-credentials: true` STAMP (PRESENT WITH NO `Access-Control-Allow-Origin` — A BROKEN PAIRING) CANNOT BE REMOVED ROUTE-SCOPED**, because Starlette's `CORSMiddleware` stamps it onto the response **AFTER the route returns**. On a standalone public app with its own middleware stack, **that header can simply NEVER BE EMITTED — the broken pairing DISAPPEARS PHYSICALLY INSTEAD OF LINGERING INERT.**

**THE STANDALONE'S MIDDLEWARE STACK IS EXPLICIT AND MINIMAL:**

| Middleware | Why |
|---|---|
| `HostCaptureMiddleware` | the resolver's tier-2 feeder (`daemon/api.py:7674` in the main) — without it the resolver falls to bind evidence |
| the trusted-front scheme middleware | §11.5 — one implementation of the forwarded-scheme trust rule, shared by both processes |
| **NOTHING ELSE** | |

**NO `CORSMiddleware`. NO auth middleware. NO SPA catch-all. NO compression middleware** (the main adds response compression at `daemon/api.py:7649+` — the standalone does not need it). **WHY THE APP-WIDE STACK CANNOT BE MOUNTED AND WHAT IT WOULD COST IF IT WERE:** the app-wide stack is the mechanism that **GRANTS foreign origins** — with `allow_origins=["*"]` and `allow_credentials=True` it is exactly the CWE-942 posture (§11.7). Mounting it on the public listener would re-create the defect the standalone exists to avoid, and the CORS stack is precisely what made the opaque-origin POST possible in the first place — which the fix lane's work replaces with a **real origin** on the interactive page.

### 10.2 CLAUSE 2 — the public surface serves NO CORS headers at all

⇒ **THE FOREIGN-ORIGIN DENY POSTURE IS STRUCTURAL (there is nothing to grant) RATHER THAN INCIDENTAL (a header that happens to be absent).**

**THE LANE'S SIGN-OFF SENTENCE GROWS A THIRD CLAUSE:** *"it serves the public set — **AND NOTHING ELSE** — **WITH NO CORS STACK**."* **RECORDED NOTE (NOT FIXED HERE — ANOTHER LANE'S FILE): the interactive router's OWN DOCUMENTED CONTRACT DEPENDS ON THE GLOBAL `CORSMiddleware`'s `Access-Control-Allow-Origin: *`** (`daemon/routers/live_view_interactive.py` — the module docstring's assertion that the daemon's global CORSMiddleware already answers with `Access-Control-Allow-Origin: *` for the sandboxed page) **AND THE STANDALONE DELIBERATELY HAS NO CORS STACK ⇒ A SANDBOXED / OPAQUE-ORIGIN PAGE MAY BE BLOCKED.** This is CONTRACT-COMPLIANT (the contract says no CORS headers on any public response — §10.2, AC3) but PRODUCT-RELEVANT, and the file is ANOTHER LANE'S ⇒ RECORDED, NOT FIXED, AND NOT THIS PHASE'S TO EDIT.

### 10.3 CLAUSE 3 — no cookie the page's script could reach

With a real origin the document can read its own origin's cookies/storage ⇒ the standalone must set **NO cookie the page's script could reach**.

**THE COMPLETE COOKIE INVENTORY of the standalone's public responses:**

| Cookie | Where | Scope | Script-reachable from the page? |
|---|---|---|---|
| `view_grant` | `daemon/routers/live_views.py:901` (the name), `:2576`, `:3184` | **PATH-SCOPED** by `_grant_cookie_path` (`:1793`) — the exact queryless public view URL path, not the `/views/public` prefix | **NO** — the page's own `fetch()` to a sibling path does not carry a path-scoped cookie for a different path |
| any other `Set-Cookie` | — | — | **NONE — asserted.** The role test enumerates every `Set-Cookie` on every public response and asserts the set == `{"view_grant"}` and that its `Path` is neither `/` nor a prefix-wide path |

**THE RULE:** **THE ONLY CREDENTIAL A WRITE CARRIES IS THE VIEW WRITE TOKEN** (this contract's earlier wording said *'bearer token'* — **THERE IS NO `Authorization: Bearer` ANYWHERE IN IT**). The view write token travels in **EITHER** the **`X-View-Write-Token` header** (`daemon/routers/live_view_interactive.py:120` `WRITE_TOKEN_HEADER`) **OR THE BODY TOKEN** (the `token` field of the write body — `daemon/routers/live_view_interactive.py:41`, `:349` — `C2: the header X-View-Write-Token OR the body field token`) — **never in a URL, never in a cookie.** The passcode grant cookie is path-scoped, so the page's own fetch never carries it.

**⇒ THIS IS A STATED PROPERTY OF THE PUBLIC ROLE, NOT AN ASSUMPTION.** The role test asserts it (AC4).

### 10.4 CLAUSE 4 — the passcode grant semantics must not break in the standalone

**MEASURED ON THE LIVE DAEMON, AND VERIFIED IN THE TREE:**

| # | Semantic | The tree's site |
|---|---|---|
| 1 | the form field name is **`code`** (NOT `passcode`) | `daemon/routers/live_views.py:3020` `presented = form.get("code")`; the comment at `:3008-3011` states the field name is `code` (the interstitial template emits it) |
| 2 | a **MISSING or NON-STRING** code consumes **NO STRIKE** — **BUT AN EMPTY CODE CONSUMES ONE STRIKE** | `:3020-3032` — the `isinstance(presented, str)` check maps a missing/non-string form to the failure page **BEFORE** `verify()` is called, *"so the strike counter is never touched on a malformed form (the binding posture: only a real compare attempt consumes a strike)"* — **THE EMPTY STRING IS A REAL VALUE: `verify()` HAS NO EMPTY-STRING SHORT-CIRCUIT ⇒ AN EMPTY CODE REACHES `verify()` AND STRIKES (ONE STRIKE).** |
| 3 | a **WRONG** code consumes **ONE STRIKE** | the constant-time compare is gate #5 at `:3033-3035` (`passcode_service.verify(row, presented)`) |
| 4 | **SUCCESS ⇒ 303 + a PATH-SCOPED `view_grant` cookie** | the grant path; the cookie's `Path` from `_grant_cookie_path` (`:1793`) |

**THE IMPLEMENTATION SITE THAT CARRIES IT (the substrate is SHARED):** `ViewPasscodeService` + `ViewPasscodeCipher` + `VerifyRateLimiter` on `app.state` — the same construction the architect specifies at `daemon/api.py:2810-2850` (the cipher raises `ViewPasscodeCipherUnavailable` on a missing key — `daemon/services/view_passcode_service.py:227-247`; the strike ceiling comes from `config.live_views.passcode_lockout_threshold`). **The standalone's grant path is the SAME code** — the router is the shared, fix-lane-owned `daemon/routers/live_views.py`, mounted with the route filter (§4) ⇒ **the semantics cannot drift.** The role test still asserts all four behaviours against the mounted public router (AC5), because "it is the same code" is an argument, not a measurement.

### 10.5 The proof obligation this creates (REFERENCED, not written here)

**"A foreign-origin request to the interactive endpoints gets NO CORS grant" MUST HOLD ON THE STANDALONE TOO** — and the cleanest way to hold it is that **the standalone has no CORS middleware to grant with.** The leg asserts: **NO CORS headers on ANY public response** (specifically no `access-control-allow-origin` and no `access-control-allow-credentials`); **the preflight outcome for the write headers**; **that no cookie the page's script can reach is set**; and **the passcode strike semantics** (a wrong code consumes a strike; **a MISSING or non-string code consumes NONE, but an EMPTY code consumes ONE — `verify()` has no empty-string short-circuit, so an empty string is a real value and it strikes**; 303 + a path-scoped `view_grant` on success). **The granted page's own header shape** (`cache-control: private, max-age=60`; `nosniff`; the ~9,982-byte body) **is preserved.**

**This leg is the PROOFS WORKER's (it has been routed there as an additional D7 leg). Phase A REFERENCES it and does NOT write its steps, and does not duplicate its assertions.** Phase A's own role test covers the same four facts at the UNIT level (AC3, AC4, AC5) — the unit assertions and the leg are different instruments, not the same one written twice.

---

## 11. The security posture

### 11.1 What the public process HOLDS

- the SQLAlchemy engine (its own — §3.6);
- `SYSTEM_ENCRYPTION_KEY` — **the cipher fails fast without it** (`daemon/services/view_passcode_service.py:227-247`);
- the DB credential (the `POSTGRES_*` family, by name, via the wrapper's allow-list);
- the passcode tables (`live_view_passcodes` / `live_view_passcode_audit`) and the Q&A tables;
- the registered view roots (`designer-artifact`, `planning`, `tmp-images` — `daemon/config.py:6561-6569`);
- a **single** uvicorn worker (with N workers the effective rate-limit capacity is N×5).

### 11.2 What it must NOT hold

- **the LLM proxy credential** (`OPENAI_API_KEY` / `BYOK_API_KEY`) — excluded by the wrapper's per-variable allow-list (§7.3); `/proc/<pid>/environ` is same-user readable, so the exclusion is load-bearing, and the key is not needed at boot;
- any reach into the **instance/job/agent plane** — structurally: no claimer (§3.4), no `InstanceManager`, no `JobProcessor`;
- the **SPA**, the **private lane**, **`/api/resources`** (no per-route scope gate — the default-deny tag pass is inert when auth is off), **`/api/metrics`**, **`/api/info`**, the **metrics listener**, the tool/agent APIs, and the filesystem outside the registered roots.

### 11.3 The auth chain on the public surface (it holds, with two residues)

1. **Passcode gate** — `daemon/routers/live_views.py:3287`; bucket `:2978-2981`, row `:2983-2986`, locked `:2988-2990`, origin `:3005-3007`, constant-time compare `:3030-3033` ⇒ grant cookie `:2964` / `:3072`.
2. **Per-view write token** — `daemon/routers/live_view_interactive.py:559` `_authorize`; ordering service→404, token→401, view→404, invalid→401 (no enumeration oracle); view ids are 128-bit random hex (`:568-570`).
3. **Origin veto** — `daemon/routers/live_views.py:1560`; the sole call site is the POST gate #4 at `:3005`; rules `:1568-1605`; **no derivable anchor ⇒ REJECT (fail-closed)**. A LAN peer can forge both Host and Origin ⇒ this is a browser-CSRF control, not a LAN-attacker control — by design.
4. **Secure context** — `_is_https_request` at `:1653`; the loopback exemption is `_is_loopback_https_exempt` at `:1745` with its **peer conjunct** at `:1761-1768` over `_LOOPBACK_HTTPS_EXEMPT_HOSTS` (`:1702-1709`), **fail-closed on missing peer info**; composed at `:1790`.

### 11.4 RESIDUE 🟡 — `X-Forwarded-Proto` is trusted blindly

`daemon/routers/live_views.py:1653-1669` trusts ANY client-supplied `X-Forwarded-Proto` with **no trusted-proxy gate** ⇒ **a LAN peer can force the HTTPS branch over plain HTTP and obtain a `Secure` grant cookie.** The peer-conjuncted loopback exemption does not close this (it only narrows the exemption).

**This is a PRE-EXISTING defect in a FIX-LANE-OWNED file.** The hardening bundle belongs to the fix lane (or to a later lane), NOT to phase A: `daemon/routers/live_views.py` is not ours to edit (§2.2). **Phase A's contribution is the ANCHOR (the config knob + the shared resolver, §11.5), so the tightening is a configuration act, not a code act.** The consequence is named: **until the fix lane lands the XFP anchor, the standalone inherits the blind read** — and the credential impact is bounded (a `Secure` cookie over plain HTTP is a *tighter* posture for the client, and the passcode + the per-view token + the uniform-404 + the durable row-scoped lock are all XFP-independent).

### 11.5 The `trusted_front` anchor — the ABSENT = NEUTRAL anchor

**THE HOUSE PATTERN TO COPY (do NOT copy the blind read into a second process):** `daemon/middleware/auth.py:621-647` `_effective_request_scheme` — the "C-2c" pattern: **trust `X-Forwarded-Proto` ONLY when an operator-declared external base exists** (the `BaseURLResolver` tier-1 semantics), **else use `scope["scheme"]` and treat a client XFP as UNTRUSTED.**

**THE ANCHOR:** `live_views.trusted_front` (flat field, env `ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT`, default `False` ⇒ **ABSENT = NEUTRAL** ⇒ the forwarded-scheme chain behaves exactly as today — the blind read).

**WHY ABSENT = NEUTRAL AND NOT "STRICTER":** the standalone's cookie semantics must be IDENTICAL to the main's on the day of the cut. A divergence in scheme trust between the two processes would be a **second source of drift** on the public surface's core credential. ⇒ **the anchor is a knob that is safe to declare LATER**, and the ceremony's recommended posture is to declare it (the standalone IS behind Envoy).

**HOW IT IS IMPLEMENTED WITHOUT TOUCHING THE FIX-LANE FILE.** The shared resolver lives in `daemon/services/standalone_mode.py` (phase A's file) and the STANDALONE applies it in its own middleware: when the anchor is absent (or the declared front does not match), the middleware **normalises the forwarded-scheme inputs** — it removes the client-supplied `x-forwarded-proto` from the ASGI scope headers and sets `scope["scheme"]` to the trusted scheme (the operator-declared base's scheme, else the socket scheme). The shared router's `_is_https_request` then finds no XFP header and falls back to `request.url.scheme` — the C-2c posture, achieved **without editing the fix-lane file**.

**THE XFF TOPOLOGY HALF IS NOT PHASE A'S.** `_rightmost_xff_ip` (`daemon/services/view_passcode_service.py:1806-1866`) returns `candidates[-1]` — the **RIGHTMOST** XFF entry — and there is **NO trusted-proxy anchor for it either**; the file carries an explicit, unimplemented **FOLLOW-UP TICKET at `:1840-1848`**: *"The XFF trust knob … is a separate commission … do not introduce it inline."* ⇒ **phase A does not introduce it** (overriding a house ticket would be re-litigating it). The anchor phase A ships covers the **scheme** chain; the XFF-topology knob remains the ticket's commission.

**UNVERIFIED:** the exact Starlette/uvicorn mechanics of rewriting `scope["headers"]` and `scope["scheme"]` in a pure-ASGI middleware must be VERIFIED at implementation time (the role test asserts the OBSERVABLE outcome — the scheme the shared router sees — not the mechanism).

### 11.6 RESIDUE 🟡 — the client-IP key degenerates to the Cloudflare edge IP

**THE KEY IS THE RIGHTMOST XFF ENTRY** (`daemon/services/view_passcode_service.py:1806-1866`, `candidates[-1]`) — a deliberate house convention whose docstring states the trust model: under direct exposure *"the bucket is NOT a security control; the durable 10-strike lock remains the authoritative control"* (`:1808-1845`).

**BEHIND CLOUDFLARE ⇒ THE SOCKET PEER IS THE ENVOY NODE ⇒ THE RIGHTMOST ENTRY IS THE CLOUDFLARE EDGE IP, NOT THE CLIENT** ⇒ every client behind that edge node **shares one bucket key**.

**CONSEQUENCES:** (a) the verify bucket degenerates to a per-edge-node bucket ⇒ one attacker exhausts it ⇒ **429 for every legitimate customer of that edge node** — a trivial **throttle-DoS of the passcode ENTRY lane** (self-healing in ≈1 minute at 5/min refill; over-throttle is the documented worst direction); (b) the durable lock is **row-scoped** (`daemon/services/view_passcode_service.py:819-860`; the wrapper `:1358-1382`) ⇒ **no global lockout**; (c) on the LAN-reachable port the key is **attacker-chosen** (XFF is client-supplied) ⇒ the bucket is not a control at all and the throttle is self-evading. **Overall 🟡 — NO CREDENTIAL BYPASS.**

**THE STANDALONE'S OWN `/notify` + `/commit` JOB BUCKET IS A SEPARATE ONE:** `daemon/routers/live_view_interactive.py:295` `_client_ip_for_job_bucket`, the `_rightmost_xff_ip` import at `:312`, consumed at `:725-727`; **one shared bucket for both endpoints**, capacity 10 / refill 10 per minute (`:140-141`). The same rightmost-XFF degeneracy applies to it ⇒ the same EDGE mitigation applies to it.

**MITIGATION — TWO PARTS, AND THE CODE HALF IS NOT PHASE A'S:**
- **an EDGE act** — the Envoy must **replace** `X-Forwarded-For` with the CF-asserted client IP (`CF-Connecting-IP`) rather than appending the edge IP. `CF-Connecting-IP` is read NOWHERE in `daemon/` (measured). This is an operator/infra act, and the XFF topology is **UNVERIFIED** — "pin at ceremony, don't assume" (the file's own pointer: `docs/runbooks/live-view-passcode-deployment.md` §3.4-X).
- **the code half — PARTLY PHASE A's NOW:** the wrapper's allow-list carries **`FORWARDED_ALLOW_IPS`** (§7.3, the 18th name) so the standalone's uvicorn TRUSTS THE FRONT for its TWO REWRITES — the SCHEME chain from `X-Forwarded-Proto` (`scope["scheme"]`) and `scope["client"]` (the first-UNTRUSTED XFF entry) — **the `trusted_front` anchor is a BOOL and cannot carry an address, so the anchor alone cannot supply the addresses.** **WHAT THE NAME DOES NOT DO — RE-DERIVED: IT DOES NOT CHANGE THE BUCKET KEY. The bucket parses `X-Forwarded-For` ITSELF (`_rightmost_xff_ip` — the RIGHTMOST entry; the socket peer is only the no-XFF FALLBACK — `daemon/routers/live_views.py:1034-1063`) and NOTHING gates that parse ⇒ the trusted list does not reach the bucket, and the EDGE-IP DEGENERACY STATED ABOVE IS NOT CLOSED BY THE 18th NAME.** **THE EARLIER RATIONALE IS KEPT IN THE RECORD, NOT DELETED: this packet's earlier claim — that the 18th name closes a BUCKET-KEY ASYMMETRY (the standalone's bucket keying on the edge's IP while the main's keyed on the real client's) — is what was ruled, and the code does NOT support it: the bucket never consulted the trusted list, so the name cannot have moved it.** The REMAINING part — the anchor + an XFF-topology declaration, consumed by the single-homed parser — is the **follow-up ticket's commission** (§11.5), not phase A's.

### 11.7 The CWE-942 boundary — a NAMED RESIDUAL-SCOPE BOUNDARY

**THE KNOWN PRE-EXISTING DEFECT** — critical note `7413d71f`: `AuthConfig` accepting `allowed_origins ['*']` **WITH AUTH ON**; wildcard + CORS-with-credentials; **CWE-942**.

**IT IS A PROPERTY OF THE MAIN APP'S MIDDLEWARE STACK** — the app-wide `CORSMiddleware` registration at `daemon/api.py:7642-7647` with the wildcard default at `:7645` (and `allowed_origins` also at `:7492`, `:7638-7640`).

⇒ **THE STANDALONE PUBLIC ROLE DOES NOT MOUNT THAT STACK AT ALL (§10.1) ⇒ THE STANDALONE DOES NOT INHERIT THE DEFECT.**

**⇒ THE MAIN STILL DOES, AND CLOSING IT ON THE MAIN IS THE PRIVATISATION'S JOB, NOT THIS RELEASE'S.** Stated here as a **named residual-scope boundary** so it is not lost between the two: this release removes the public surface from the main's blast radius; it does not close CWE-942 on the main's own private-access surface.

### 11.8 The blast radius — a BOUND, not a slogan

**TWO REACHABLE SETS:** (i) the private/cluster LAN that can route to `192.168.1.151` — the Envoy node `192.168.1.103` and every other peer — **narrowed by ufw's per-node allow rules (§7.1)**; (ii) the public internet, **bounded by the Cloudflare hostname set** (`view.ensem.dev` resolves to the Cloudflare addresses; `www.ensem.dev` has no public record).

**AN ATTACKER WHO REACHES 9850 CAN:** enumerate `/views/public/*` paths (the uniform 404 limits it; `roots` is dropped from the health route — §9.2); attempt passcode guessing (bucket + the row-scoped durable lock); POST the Q&A lane **if it holds a valid per-view write token**; force the shared-bucket throttle (§11.6).

**CANNOT:** reach the instance/job/agent plane, the LLM credential, the SPA, the private lane, `/api/resources`, `/api/metrics`, `/api/info`, the metrics listener, or the filesystem outside the registered roots.

**THE PORT'S PROTECTION IS THE ENVOY VHOST + THE PASSCODE GATE + THE PER-VIEW WRITE TOKEN — NOT LOOPBACK.**

---

## 12. Steps — **ALL STEPS A1–A17 LANDED (tip `b5b6df2d8`); the table below is the SHIPPED shape, not a to-do**

| # | Step | Done when |
|---|---|---|
| **A1** | **The config surface** (`daemon/config.py`): the flat `standalone_role` / `standalone_bind_host` / `standalone_bind_port` fields on `LiveViewsConfig` (§6.1) + the `trusted_front` anchor. Each Field description STATES the absent-config resolution (NEUTRAL) and names the env var. **The key shape is phase B's** (§2.4a) — flat, not nested. **THE ROLE IS READ FROM THE ENV TIER ONLY (§6.1).** | the keys resolve; absent role ⇒ NEUTRAL; the env var reaches the resolver |
| **A2** | **The resolver** (`daemon/services/standalone_mode.py`): phase B's API (`ROLE_MAIN_FENCED` / `ROLE_PUBLIC_SURFACE` / `FENCE_REASON_TOKEN` / `STANDALONE_ROLE_ENV_VAR` / `StandaloneMode` / `resolve_standalone_mode()` / `resolve_role()` / `read_role_from_env()`) **plus** the mint-base tripwire function `evaluate_mint_base(...)` (§8.4) **plus** the trusted-front scheme resolver (§11.5). All pure except `read_role_from_env`. **THE ROLE IS READ FROM THE ENV TIER ONLY (§6.1) — THE YAML ARM RESOLVES NEUTRAL WITH A LOUD LOG; THE SOURCE LABEL REPORTS `env` TRUTHFULLY.** | unit-testable with no daemon state; the tripwire never raises; the resolver's API is byte-compatible with phase B's |
| **A3** | **The refusal router** (`daemon/routers/live_views_fenced.py`) — **THE RATIFIED FENCE SHAPE (master A2 + D-1/C-a): THE PUBLIC HANDLERS STAY MOUNTED IN THE FENCED MAIN** (the live-views router is **NOT split into halves** and is **NOT edited** — it is fix-lane-owned), **and the guarantee is MOUNT ORDER: the refusal router is mounted FIRST**, before the live-views router and before the SPA catch-all ⇒ first-match-wins ⇒ the public namespace is unreachable. **THE PATH SHAPES ARE DECLARED EXPLICITLY (the bare path is NOT left to a loose prefix):** (1) **the bare `/views/public`**, and (2) **`/views/public/{path:path}`** — the subtree, which also covers `/views/public/` (the private catch-all `/views/{root_name}/{rel_path:path}` would match `root_name="public"`, `rel_path=""` ⇒ the trailing-slash shape must be refused too), while the bare path needs its OWN shape because the subtree pattern does not match it. **THE REFUSAL IS METHOD-AGNOSTIC — IT REFUSES EVERY METHOD:** a method-scoped route returns Starlette's `Match.PARTIAL` (`starlette/routing.py:264-265`, starlette 0.52.1 — the tree's locked version, `uv.lock:2244-2245`) and the Router **keeps scanning** (`:731-747` — the Router's scan loop: a PARTIAL match is remembered and the scan CONTINUES; the proofs' D-3 cites the same block as `:733-741`) ⇒ **a GET-only refusal would let `POST /views/public/{root}/{rel}` fall through to the public POST lane** (`daemon/routers/live_views.py:3287` `post_public_verify` — the passcode-verify/write handler) ⇒ **the refusal route is declared with NO method filter** (a Starlette `Route` with `methods=None` ⇒ `self.methods = None` ⇒ `Match.FULL` for EVERY method — `starlette/routing.py:244`) **AND THE ENDPOINT MUST BE A CLASS (ASGI) ENDPOINT — a FUNCTION endpoint's `methods=None` is REWRITTEN to `["GET"]` (`starlette/routing.py:234`) ⇒ POST IS SILENTLY LOST**, so it consumes the namespace for GET, HEAD, POST, PUT, PATCH, DELETE and OPTIONS alike. The body: 410 GONE + `{"error":"live_views_public_surface_fenced","reason_token":"LIVE_VIEWS_PUBLIC_SURFACE_FENCED","serving":false}` + `Cache-Control: no-store` + its OWN headers + **NO page-shaped CSP** + a WARN log line carrying the token. Deliberately public-tagged so an anonymous client gets the 410, never an auth redirect. **The MOUNT is phase B's** (the ORDER is the mechanism). | the router answers the WHOLE namespace — BOTH declared path shapes — **for EVERY method**, in a bare `FastAPI()` harness: GET/HEAD/POST/OPTIONS all answer 410 and NONE of them reaches a later route (the ORDER + the method-agnostic refusal are what make it true); **the fence test covers the BARE `/views/public` and the VERIFY POST (`POST /views/public/{root}/{rel}`) — the two shapes a GET-only refusal would lose (the proofs' C.5 D-3 names both)** |
| **A4** | **The slim app factory** (`daemon/standalone_public_app.py`): its OWN middleware stack (§10.1) — **NO `CORSMiddleware`**, no auth middleware; it mounts ONLY the public allow-list (§4.2) at the SAME `/views/public` prefix (§4.3) + its OWN health route at the MAIN'S PATH `/views/livez` (§4.4, §5.3) — reachable without the passcode, public-tagged, **`roots` DROPPED**, body reduced to `{status, role, enabled, stale, serving}`. NO `api_router`, NO SPA catch-all, NO private lane, NO metrics, NO `/api/info`, NO `/docs`, NO `/vscode`. `live_views.enabled=false` ⇒ NOTHING of the `/views` family is mounted and the health route answers 503 `disabled`. | the route inventory of the public app == the public half; the negative families are absent |
| **A5** | **The role-scoped lifespan** (`daemon/standalone_public_lifespan.py`, a SEPARATE FILE — §3.3): constructs ONLY the allowed set (§3.3) on the standalone's OWN engine; starts NOTHING from §3.4; wires `app.state` per §5.1; emits ONE `[STARTUP-MANIFEST] role=public-surface services=[…]` line (§3.5). | the started set == `PUBLIC_ALLOWLIST`; a service added to the main's lifespan tomorrow cannot leak in |
| **A6** | **The board shim** (§5.2): `BoardService(engine=<own engine>)` + an `app.state.manager` shim carrying ONLY `.board_service` | the board page renders real content; a missing shim degrades to "unavailable", never a 500 |
| **A7** | **The manager-free shortname resolver** (§3.7): a `ProjectRepository` on the standalone's own engine + a `get_by_shortname` → `main_directory` resolver, mirroring `daemon/api.py:2687-2705` WITHOUT the manager | the `planning` and `designer-artifact` roots resolve; an unknown shortname ⇒ `None` ⇒ uniform 404 |
| **A8** | **The enqueue-only `JobQueueService`** (§3.9) on `app.state` | `/notify` enqueues instead of 503; the standalone never claims |
| **A9** | **The version-parity gate** (§8.1, and A4's health): the own `__version__` vs the main's `/livez` version (`daemon/api.py:8014-8028`) + the inode-vs-pointer check (`daemon/__main__.py:1073-1077` → `daemon/services/release_pointer_check.py`); mismatch ⇒ **503 `stale-version` at the REQUEST level, the process STAYS ALIVE, loud log — NEVER exit**; main unreachable ⇒ keep serving (health 200 with `main_reachable:false`); DB unreachable ⇒ 503 `db-unreachable`. | the skew is refused at the request level and the process survives it |
| **A10** | **The role dispatch** (`daemon/__main__.py`): after `load_config()`, resolve the role; the public role ⇒ the slim factory, its own bind, and the main-only boot steps SKIPPED (the boot stale-subprocess sweep `daemon/__main__.py:949-967`, the adoption/journal logic); the main role ⇒ today's path, unchanged. **THE ROLE IS READ FROM THE ENV TIER ONLY (§6.1); THE ENV TIER SAYS `public-surface` AND THE RESOLVER DOES NOT RESOLVE IT ⇒ THE PROCESS REFUSES (exit 78, LOUD) — IT NEVER FALLS THROUGH TO THE MAIN'S BOOT** (§3.10 — a fall-through would run the MAIN's lifespan, which holds the host-wide boot sweep). | the main's boot path is byte-unchanged for the main role; the public role never reaches the sweep; the refuse-on-conflict leg REDS on a fall-through |
| **A11** | **The guard tables** (§7.6) | `systemctl stop ensemble-views.service` and a kill on 9850 are refused; the main's existing protections still hold |
| **A12** | **The artifacts** (NOT applied): `scripts/systemd/ensemble-views` (the wrapper, §7.3) and `scripts/systemd/ensemble-views.service` (the unit, §7.1); plus the **two shipping declarations** (§7.4) | `systemd-analyze verify` passes offline; the wrapper's env list has no glob and no LLM proxy key; both files are in the executor family list |
| **A13** | **The tripwire** (§8.4) + the boot log (§8.2): the standalone's own call site is in the app factory; the MAIN-side call site is phase B's `daemon/api.py` edit | the standalone warns loudly on a divergence; the main's wiring is phase B's |
| **A14** | **The truthful `view_link` envelope** (§9.4, sub-steps A14(a)/A14(b) above): the cause-named classifier in `daemon/tools/live_views.py` (+ the twin in `daemon/tools/board_link.py`). **`daemon/tools/view_write.py` is NOT touched** — fix-lane-overlapped; reported by path + tip | a disabled subsystem is reported as disabled; a missing cipher as a missing cipher; a failed substrate as a failed substrate — never as one another's cause |
| **A15** | **The docs** (§6.3, §6.5): the new guideline (the 1–10 skeleton) and the new runbook; the two stale runbooks and the passcode guideline are REPORTED BY PATH with the stale text quoted | the guideline resolves each absent key to a stated behaviour; the runbook names the operator acts |
| **A16** | **The tests** (§13): the three NEW test files **PLUS ONE EDIT TO AN EXISTING TEST FILE** — `tests/unit/test_guideline_absent_config_neutral_pins.py` (step **A17**: `EXPECTED_PIN_COUNT` 36 → 43 with the register's seven added TOKEN pins); **NO OTHER existing test file is edited** — the fix-lane-owned pair and the QA-render test stay untouched (§2.2's NO-TOUCH list) | all three NEW files green; the node counts re-stamped from `--collect-only` at the shipped tip; **the pins test green with the re-stamped count** |
| **A17** | **The absent-config ledger + the pin re-stamp** (§6.4 — **OURS**, Q2's ruling): in `docs/guidelines/guideline-absent-config-neutral.md`, the §3 exception-table rows for the four new `live_views.standalone_*` knobs + the `trusted_front` anchor (each absent ⇒ NEUTRAL, with its Field description naming the resolution) and the §7 TOKEN pins (the seven proposed pins, §6.4); in `tests/unit/test_guideline_absent_config_neutral_pins.py`, the `EXPECTED_PIN_COUNT` re-stamp (36 → the new count) and the kind-mix assertion. **PACKS.md is NOT touched (Q1)** — the two rows are RECORDED for the tester (§6.4). | the pins test is GREEN at the shipped tip: the exception rows and their TOKEN pins are present, every pin resolves green, and the count matches the register re-stamped from `--collect-only` AFTER the prod-fence-libpq-fix lane's merges (§6.4) |

---

## 13. The test plan

### 13.1 The files and the node names

**`tests/unit/test_standalone_public_role.py`** (NEW) — the role, the route set, the health matrix, the public-surface contract:

| Node | Asserts |
|---|---|
| `test_started_set_equals_public_allowlist` | `set(started) == PUBLIC_ALLOWLIST` |
| `test_started_set_contains_no_claim_surface` | `not (set(started) & CLAIM_SURFACE)` |
| `test_startup_manifest_line_lists_every_started_service` | the `[STARTUP-MANIFEST]` line's `services=[…]` == the started set, sorted |
| `test_startup_manifest_line_carries_no_secret` | the line contains no key, no credential, no DSN |
| `test_route_filter_allowlist_excludes_the_private_lane` | no route's resolved path starts with `/views/{` and the private mermaid alias is absent |
| `test_route_filter_allowlist_excludes_future_routes_by_default` | a synthetic route added to the router under a NON-public path is dropped by the filter |
| `test_public_route_set_is_the_allowlist` | the set of public paths present == the allow-list (the drift detector, §4.2) |
| `test_public_routes_are_byte_identical_prefixes` | every public path is byte-identical to the main's resolved path (the §4.3 binding constraint) |
| `test_interactive_router_is_mounted_before_the_catch_all` | `max(interactive index) < min(catch-all index)` — **RELATIVE ORDER, not absolute indices** (the runtime `/vscode` insert, §13.4) |
| `test_no_api_routes_are_mounted` | no `/api/**`, no `/api/info`, no `/docs`, no `/redoc`, no `/livez`, no `/readyz` |
| `test_no_cors_headers_on_any_public_response` | over the whole public route set: no `access-control-allow-origin`, no `access-control-allow-credentials`, no `access-control-allow-methods`, no `access-control-allow-headers`, no `vary: origin` |
| `test_no_cookie_the_page_script_can_reach_is_set` | the `Set-Cookie` inventory == `{"view_grant"}`; its `Path` is neither `/` nor prefix-wide |
| `test_grant_semantics_field_is_code` | the form field is `code` (NOT `passcode`) |
| `test_grant_semantics_empty_code_consumes_no_strike` | a missing (or non-string) code ⇒ NO strike. **THE EMPTY CASE IS A SEPARATE ASSERTION — `test_grant_semantics_empty_code_consumes_one_strike_per_the_measured_tree` — BECAUSE `verify()` HAS NO EMPTY-STRING SHORT-CIRCUIT: AN EMPTY STRING IS A REAL VALUE AND IT STRIKES.** (One row, two node names, deliberately — the node count is re-stamped from `--collect-only` at the shipped tip, §13.5, so a split costs nothing.) |
| `test_grant_semantics_wrong_code_consumes_one_strike` | a wrong code ⇒ one strike |
| `test_grant_semantics_success_is_303_and_path_scoped_cookie` | 303 + a path-scoped `view_grant` |
| `test_write_token_never_travels_in_a_url` | no token in any URL (query or path) on any public response |
| `test_health_matrix_states_and_codes` | the whole §5.3 table, state by state |
| `test_health_anonymous_body_is_exactly_the_disclosure_set` | the anonymous body carries EXACTLY §5.3's envelope — the five base keys on EVERY state (incl. `stale`) + the one state key on the two rows that have one; no version, no base, no tier, no `roots` |
| `test_health_drops_roots` | `roots` is absent |
| `test_health_disabled_is_503_not_404` | 503 `disabled` |
| `test_disabled_mounts_nothing_of_the_views_family` | with `live_views.enabled=false`, NO `/views/**` content route is mounted |
| `test_stale_version_refuses_at_request_level_and_stays_alive` | 503 `stale-version`; the process/PID is unchanged; the log is loud |
| `test_main_unreachable_keeps_serving` | 200 with `main_reachable:false` |
| `test_db_unreachable_is_503_db_unreachable` | 503 |
| `test_import_graph_does_not_reach_daemon_api_or_daemon_manager` | `sys.modules` snapshot — a leak is a FINDING, not a silent pass (**THE DETECTOR**: it can only observe an import that already ran `create_app()` twice) |
| `test_new_modules_have_no_static_import_of_daemon_api_or_manager` | **THE STATIC IMPORT BAN — THE GUARD** (AC13): the four new modules are parsed with `ast` (their source is READ, NEVER IMPORTED) and NEITHER `daemon.api` NOR `daemon.manager` appears in their **transitive static import closure** — a static import of `daemon.api` would run the module-level `app = create_app()` TWICE (`daemon/api.py:8308`, `:8311`) and build the FULL main app inside the public process **— AND THE CLOSURE IS MODULE-SCOPE: `TYPE_CHECKING` BLOCKS AND FUNCTION-LOCAL IMPORTS ARE EXCLUDED FROM IT** |

**`tests/unit/test_standalone_mode_mint_base.py`** (NEW) — the resolver + the tripwire:

| Node | Asserts |
|---|---|
| `test_resolve_role_is_neutral_when_absent` | absent ⇒ NEUTRAL |
| `test_resolve_role_env_beats_absent_yaml` | **THE ENV TIER IS THE ROLE'S ONLY CHANNEL (§6.1)** — an absent yaml is irrelevant, and a yaml value never selects the role |
| `test_resolve_role_yaml_wins_when_explicitly_set` | **THE YAML ARM RESOLVES NEUTRAL — LOUD, NEVER A WARNING THAT STILL DISPATCHES (§6.1)**: a yaml-sourced role is not a role; the env tier is the only source that can select it |
| `test_resolve_role_reads_the_phase_b_env_var_name` | `STANDALONE_ROLE_ENV_VAR == "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE"` — and the resolved role's SOURCE LABEL reports `env` truthfully (§6.1) |
| `test_tripwire_state_a_key_set_fallback_stale` | state (a) ⇒ the mismatch token, loud, non-blocking |
| `test_tripwire_state_b_key_unset_fallback_none` | state (b) ⇒ the unset token, naming the tier |
| `test_tripwire_state_c_key_set_fallback_equals_configured` | state (c) ⇒ INFO |
| `test_tripwire_reports_the_auth_gate_distinctly` | with auth OFF, the fallback's absence is reported as "auth OFF ⇒ no fallback exists", NOT as a stale flip |
| `test_tripwire_names_the_observed_tier` | the message names yaml / env / host-capture / bind-evidence |
| `test_tripwire_never_raises` | no exception on any input, including garbage |
| `test_tripwire_reads_the_runtime_object_not_a_file` | the function takes the runtime values as arguments — there is no file path in its signature |

**`tests/unit/test_standalone_mode_fence.py`** (NEW; phase B ADDS the mount-level assertions to it) — the resolver's neutral/fenced/public-surface directions, the refusal router's envelope + headers + no-page-CSP + WARN line, and the tripwire's unit-level legs.

### 13.2 The house test conventions this phase follows

- unit tests live at `tests/unit/test_<subject>.py`;
- the best precedents for the assertions: `tests/unit/routers/test_live_view_interactive_router.py:785-813` (route-table ORDERING + public-tagging assertions against the REAL app — `max(interactive) < min(catch_all)`, plus an `AUTH_PUBLIC_ATTR` check) and `:816-829` (a `TestClient` black-box leg, which handler wins); `tests/unit/metrics/test_metrics_query_routes.py:128-147` (`create_app()` then assert paths in `app.routes`); `tests/unit/routers/test_live_views_public_lane.py:633-655` (status + CSP + `x-content-type-options` + `cache-control: no-store` + `referrer-policy`) and `:823`/`:1067` (the envelope is NOT 401/403, NEVER 500); WARN-log assertions via `caplog` at `tests/unit/routers/test_tmp_image_router.py:525-542` and `tests/unit/routers/test_missions_api.py:763-786`.
- **NO existing test asserts status + body + no-store + WARN-log TOGETHER** ⇒ this phase creates one (the refusal legs) and says so.
- **The NO-PAGE-CSP-ON-THE-410 assertion** belongs to **phase B's fence** (the main's refusal) — phase A asserts the refusal ROUTER's own headers in its own file; phase B adds the mount-level assertion. **The two files must not duplicate the node.**
- **The NO-TOKEN-IN-URL assertion** — the write token must never appear in a URL (query or path); the token travels in the `X-View-Write-Token` header (`daemon/routers/live_view_interactive.py:120`).

### 13.3 The PACKS.md registration rows

§6.4 — **TWO rows** (`standalone_public_role_unit_test`, `standalone_mode_fence_unit_test`), each with the house fences carried in-script (per-variable DB scrub — **never the `env -u POSTGRES_*` glob**; `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned EXPLICITLY; `PYTHONDONTWRITEBYTECODE=1`; a non-volatile scratch root outside the repo). **The node counts are RE-STAMPED at the shipped tip from `--collect-only`** — counts in a registry are claims.

### 13.4 The route-index assertions must tolerate the runtime insert

**The indexes in the census are CONSTRUCTION-TIME indexes** (the census ran `create_app()` with the lifespan NOT entered). **At RUNTIME** the `/vscode` Mount is appended by the lifespan (`daemon/api.py:4875`) and then MOVED to just before the catch-all (the pop/insert at `:4899-4905`) ⇒ the runtime table becomes `/vscode` at one index and the SPA catch-all at the next.

⇒ **ANY INDEX-BASED ASSERTION MUST BE WRITTEN AGAINST THE CONSTRUCTION-TIME TABLE AND MUST TOLERATE THE RUNTIME INSERT** — i.e. assert **RELATIVE ORDER** (`refusal/public < private catch-all < SPA catch-all`), never absolute indices. **THE STANDALONE HAS NO `/vscode` MOUNT** (it starts no code-server) ⇒ its own table differs from the main's anyway ⇒ **assert relative order, not absolute numbers.** (The same rule applies to phase B's ORDERING pin.)

### 13.5 The re-stamped node counts

**The three test files NOW EXIST at the shipped tip (`tests/unit/test_standalone_public_role.py`, `tests/unit/test_standalone_mode_fence.py`, `tests/unit/test_standalone_mode_mint_base.py`) ⇒ the node counts are NOT numbers in this plan.** They are re-stamped from `--collect-only` at the shipped tip, into the PACKS.md rows (§6.4) and into this section. **A count written before the file exists is a claim, not a measurement** — the house's standing rule ("COUNTS IN A REGISTRY ARE CLAIMS").

---

## 14. Acceptance criteria

| # | Criterion | How it is checked |
|---|---|---|
| AC1 | The started set EQUALS the public allowlist, and the allowlist contains no claim surface | the role test: `set(started) == PUBLIC_ALLOWLIST` and `not (set(started) & CLAIM_SURFACE)` |
| AC2 | The mounted route set == the public half + the health route (no `/api/*`, no SPA catch-all, no private lane, no `/docs`, no `/api/info`, no `/vscode`) | the role test's route inventory |
| AC3 | NO CORS header on ANY public response (no ACAO / ACAC / allow-methods / allow-headers / `vary: origin`) — the standalone mounts NO `CORSMiddleware` | the role test over the public route set |
| AC4 | The ONLY cookie is the path-scoped `view_grant` (no `Path=/`, no prefix-wide path, no `Domain=`); the per-view **VIEW WRITE TOKEN** (the `X-View-Write-Token` header **OR** the body token — **not** an `Authorization: Bearer`, which does not exist here) is the only thing a write carries; no token in any URL | the role test's `Set-Cookie` inventory + the token-in-URL assertion |
| AC5 | Grant semantics unchanged: field `code` (NOT `passcode`); a wrong code consumes one strike; **a missing or non-string code consumes NONE, but an EMPTY code consumes ONE — `verify()` has no empty-string short-circuit, so an empty string is a real value and it strikes**; success ⇒ 303 + the path-scoped cookie | the role test against the mounted public router |
| AC6 | **Health truthfulness — THE MATRIX AND THE KEY SET ARE §5.3's TABLE, VERBATIM (one table, key for key):** its six states with their HTTP codes, and its envelope — the five base keys (`status`, `role`, `enabled`, `stale`, `serving`) on **EVERY** state, plus `reason` on the disabled state and `main_reachable` on the main-unreachable state, and **nothing else** (no version, no base, no tier, no root names, no `roots`). **AC6 does not restate the table — it points at it, so an implementer coding to AC6 cannot strip a key the table carries.** | the role test's health matrix (§13.1: `test_health_matrix_states_and_codes` + `test_health_anonymous_body_is_exactly_the_disclosure_set`) |
| AC7 | Version parity: equal ⇒ serve; mismatch ⇒ 503 `stale-version`, the process alive, the PID unchanged, a loud log; the main down ⇒ still serving | the role test (the live skew is LEG 5) |
| AC8 | The refusal router: 410 + the three required keys + `no-store` + NO page-shaped CSP + a WARN line carrying the token | the fence test file |
| AC9 | Neutrality: the role absent ⇒ today's behaviour everywhere (no fence, no mount change) | the fence test file |
| AC10 | The tripwire reads the RUNTIME value, names the tier, distinguishes the three states and the auth gate, is loud and non-blocking, and NEVER raises | the mint-base test file |
| AC11 | The guard tables refuse the new unit name and the new port | the guard's own unit path |
| AC12 | The unit artifact states no `EnvironmentFile=`, no `Requires=`/`BindsTo=`, one worker, the limits, the exit codes; the wrapper's env allow-list has no glob and no LLM proxy key | the artifact review + `systemd-analyze verify` |
| AC13 | The public process does NOT reach `daemon.api` (the module-level `app = create_app()` builds the full main app — TWICE, at `daemon/api.py:8308` and `:8311`) or `daemon.manager` | **TWO INSTRUMENTS, IN THIS ORDER:** (1) **THE STATIC IMPORT BAN — THE GUARD**: the four new modules are parsed with `ast` (their source is READ, NEVER IMPORTED) and NEITHER `daemon.api` NOR `daemon.manager` appears in their **transitive static import closure** — a static import of `daemon.api` would run the module-level `app = create_app()` TWICE and build the FULL main app inside the public process; (2) **the runtime `sys.modules` snapshot — THE DETECTOR**: it can only observe an import that ALREADY HAPPENED ⇒ it reports the leak, it does not prevent it. A leak is a FINDING to report, not a silent pass **— AND THE CLOSURE TIER (AC13) IS MODULE-SCOPE: `TYPE_CHECKING` BLOCKS AND FUNCTION-LOCAL IMPORTS ARE EXCLUDED FROM THE CLOSURE** |
| AC14 | The `view_link` (and `board_link`) envelope names the ACTUAL cause: `subsystem_disabled` / `cipher_missing` / `substrate_not_wired` — never one another's cause | the tool test (in the role test file — it is a NEW file, so no existing test file is touched) |
| AC15 | The pool budget is bounded: the standalone's engine is constructed EXPLICITLY with a pinned `manager_pool_size` well below the manager's ladder tier, and the arithmetic is stated | the role test's construction assertions + the plan's arithmetic |
| AC16 | The standalone's shortname resolver is MANAGER-FREE (a `ProjectRepository` on its own engine) — the `planning` and `designer-artifact` roots resolve | the role test |
| AC17 | The standalone's queue service is ENQUEUE-ONLY: it can enqueue, and it CANNOT claim (no `JobProcessor`, no worker pool, no dispatch bus) | the role test's construction assertions + the enqueue leg (a scratch DB, a PENDING row, no exception) |

---

## 15. The D7 legs this phase closes

**The leg numbers are `proofs-and-release.md`'s — `proofs-and-release.md` §A.0 (the Matrix summary) is the numbering OF RECORD; this phase supplies SURFACES, not leg steps.** ⚠️ **THE EIGHT LEGS WERE RENUMBERED when the foreign-origin/CORS leg was folded into the matrix** ⇒ a reader following a stale number would run the WRONG leg. The rows below are keyed to §A.0 leg-for-leg.

| D7 leg (per `proofs-and-release.md` §A.0) | What phase A supplies |
|---|---|
| **LEG 2 — the standalone serves the public set and NOTHING ELSE** (the negative control) | the mounted route set + the route-filter allow-list, the `[STARTUP-MANIFEST]` started set, the health surface, the deny-list behaviour, the import-graph assertion |
| **LEG 3 — foreign-origin / CORS on the standalone** | the public-surface contract (§10) — the four clauses, the middleware stack without CORS, the cookie posture, the unchanged strike semantics (§10.5). **The leg itself is the PROOFS WORKER's; this phase supplies the SURFACE** (the curl halves are provable now; the BROWSER half of this leg is LEG 4's harness) |
| **LEG 4 — the end-to-end write flow on the new port (browser-real)** | the SURFACE only: the served prefix (byte-identical), the token-carrying write path, the no-CORS posture, the grant semantics. **The harness is the FIX LANE's — reused as-is, never rewritten** (its own precondition). LEG 4 proves the browser END-TO-END shape; LEG 3 proves the CORS/cookie/strike surface — the two overlap legitimately, they are not duplicates |
| **LEG 5 — shared DB + shared version** (and a skew refusing at the request level) | the version-parity gate (503 `stale-version`, alive, loud), the main-down survival, the DB-unreachable refusal |
| **LEG 6 — boot/restart safety + failure isolation, BOTH directions** | the unit artifact (a separate unit ⇒ a separate cgroup ⇒ no mutual reap) and the role-scoped lifespan. LEG 6 step (b) probes `GET /views/livez` → 200 `serving` on `192.168.1.151:9850` ⇒ the standalone serves that path (§4.4) with the reduced body |
| **LEG 7 — the unit artifact** | the dependency semantics (restart-together, NOT failure-coupled), the env posture, the pool arithmetic, the stop-path choice's consequence |
| LEG 1 (the main refuses when configured, and still serves when not) | **phase B** |
| LEG 8 (the census-vs-edge-scope comparison) | the census (D1) + the edge lane (D6); phase A supplies the served set it is compared against |

---

## 16. The file-ownership table for this phase (the fix-lane check applied)

**APPLIED TO EVERY FILE IN §2.1.** The check: *is this file touched by the fix lane's branch (`sonic/iqa-csp` tip `965187724`, `sonic/iqa-fence` tip `bdc2ee24e`, `sonic/iqa-guidance`)?* If yes ⇒ NO EDIT; report by path.

| File | Phase A's action | The fix-lane check | Overlap reported? |
|---|---|---|---|
| `daemon/routers/live_views.py` | **NO EDIT** | **FIX-LANE-OWNED** (tip `965187724`, +191) | **YES — by path.** The standalone mounts the public half via the route filter; the XFP hardening at `:1653` and the `roots` drop in the MAIN's `/views/livez` are NOT ours |
| `daemon/routers/live_view_interactive.py` | **NO EDIT** | **FIX-LANE-OWNED** | **YES — by path.** Its four routes are all public-prefixed ⇒ mounted whole |
| `daemon/services/live_view_interactive_service.py` | **NO EDIT** | **FIX-LANE-OWNED** (tip `965187724`, +43) | **YES — by path.** The standalone CONSTRUCTS it (`daemon/api.py:949-951`) but does not edit it |
| `daemon/services/live_view_qa_render.py` | **NO EDIT** | **FIX-LANE-OWNED** | **YES — by path** |
| `daemon/tools/view_write.py` | **NO EDIT** | **FIX-LANE-OVERLAPPED** (`sonic/iqa-fence` tip `bdc2ee24e`, +200 + a new fence test) | **YES — by path + tip.** Its `enabled` check at `:368` is already truthful and carries no cipher envelope ⇒ no change is needed (§9.4) |
| `daemon/api.py` | **NO EDIT** | phase B's file (itself deferred behind the fix lane's merge) | **YES — by path.** Phase A ships the tripwire FUNCTION; phase B wires the main-side call site |
| `daemon/tools/live_views.py` | **EDIT** (the truthful envelope, §9.4) | NOT fix-lane-owned | no overlap — the planner assigned it to phase A |
| `daemon/tools/board_link.py` | **EDIT** (the twin envelope, §9.4) | NOT named in the fix lane's list | **WATCH** — if the fix lane's tip touches it, report by path rather than overwrite |
| `tests/unit/services/test_live_view_qa_render.py` | **NO EDIT** | fix-lane-owned | **YES — the NO-TOUCH list** |
| `tests/unit/routers/test_live_view_interactive_csp.py` | **NO EDIT** | fix-lane-owned | **YES — the NO-TOUCH list** |
| `tests/unit/test_guideline_absent_config_neutral_pins.py` | **EDIT** (the `EXPECTED_PIN_COUNT` re-stamp, 36 → 43 — step A17) | **NOT fix-lane-owned** (Q2's ruling) | **NO overlap — and it is the ONE existing test file phase A edits**, named in this table so the edit is findable |
| everything else in §2.1 | as stated | not fix-lane-owned | — |

**The test-file rule:** phase A's legs go in **NEW FILES** — `tests/unit/test_standalone_public_role.py`, `tests/unit/test_standalone_mode_mint_base.py`, `tests/unit/test_standalone_mode_fence.py` — **PLUS EXACTLY ONE EDIT TO AN EXISTING TEST FILE: `tests/unit/test_guideline_absent_config_neutral_pins.py`** (step **A17** — `EXPECTED_PIN_COUNT` 36 → 43 with the register's seven added TOKEN pins; OURS by Q2's ruling, NOT on the fix lane's list). **NO OTHER EXISTING TEST FILE IS EDITED** — the fix-lane-owned pair (`tests/unit/services/test_live_view_qa_render.py`, `tests/unit/routers/test_live_view_interactive_csp.py`) and the QA-render test stay untouched (§2.2's NO-TOUCH list). (Phase B's mount-level assertions land in the NEW fence file — a new file, not an existing one.)

---

## 17. Risks + mitigations

| # | Risk | Severity | Mitigation |
|---|---|---|---|
| R1 | **The standalone claims a job** (the must-not) | 🔴 | the separate lifespan function in a separate FILE (§3.3) + the `[STARTUP-MANIFEST]` line (§3.5) + the started-set assertion (AC1) + the enqueue-only construction that wires NO dispatch bus and NO claimer (§3.9) |
| R2 | **The standalone's mount accidentally includes a private route** — the filter is the boundary, and the "a future route is mounted by default" failure mode | 🔴 | the filter is an **ALLOW-LIST of resolved path prefixes**, never a denylist (§4.2); the drift detector asserts the present public set == the allow-list, so a new public route REDS the test until it is enumerated; the byte-identical-prefix assertion (AC2/§4.3) |
| R3 | **The role silently reads NEUTRAL because the role's env var is MISSING** (the yaml can no longer shadow it — the role is env-only, §6.1) | 🔴 | the loud boot log is the only defence: the role's effective value AND its source label are on the record (§8.2 — and the source label reports `env` truthfully); a yaml-sourced role is NEUTRAL with a LOUD log, never a warning that still dispatches; the standalone's wrapper role guard exits 78 (§7.3); the dispatch refuses rather than falling through to the main's boot (§3.10) |
| R4 | **The env allow-list leaks the LLM proxy key** into the public process (`/proc/<pid>/environ` is same-user readable) | 🔴 | the wrapper builds the child env from an EXPLICIT per-variable allow-list, scrubbing **per variable BY NAME** (never a glob); the LLM key is excluded and is **not needed at boot** (`LLMConfig.api_key` defaults to `""`); a test asserts the child's env contains no `*_API_KEY` |
| R5 | **The promote stop kills the standalone** (the same frozen binary matches the stop script's `ensemble-prod` pattern) | 🟡 | **option (3) chosen — PENDING, NOT IN THE TREE AT THIS COMMIT:** the pipeline **MUST** stop the views unit BEFORE the PID sweep (§7.5); **no `ensemble-views`-family reference exists yet in `promote.sh`, `lib.sh` or `stop-ensemble.sh` (grep: zero)** — the consequence is named (the promote would own the views unit's lifecycle; the second hand-back leg becomes mandatory) and the arm is `plan.md` **D9**'s to land |
| R6 | **The guard tables do not cover the new unit/port** — the public surface becomes the least-protected live surface in the estate | 🟡 | both table rows added (§7.6) + the third family list `_ENSEMBLE_TOKEN_RE`; `bash.py`'s aliases verified, not assumed |
| R7 | **The RAM admission refusal at the first boot** | 🟡 | the first boot is sequenced AFTER the fix lane's four-coder fan-out drains (§7.7); the cgroup `MemoryMax` is the real containment; **a refused leg is a FLEET-BUDGET FACT, not a defect** — report it |
| R8 | **The standalone's RSS is unmeasured** ⇒ `MemoryMax` is sized from an estimate | 🟡 | measure at the first boot and tighten; the cgroup cap bounds the blast radius in the meantime; the numbers are UNVERIFIED here |
| R9 | **The config-file-vs-runtime-value trap in the tripwire** (a config read wearing the costume of a runtime read) | 🔴 | the tripwire takes the runtime values as ARGUMENTS (no file path in its signature); the fallback field is mechanically unreadable from config (`daemon/config.py:6875-6886`); the auth gate is reported distinctly (§8.4) |
| R20 | **The connection-pool doubling** (the standalone's own pool adds to the main's) | 🟡 | the engine is constructed EXPLICITLY with a pinned `manager_pool_size` well below the manager's ladder tier (§3.6); the arithmetic is stated |
| R11 | **The manager-free shortname resolver is forgotten** ⇒ the `planning` and `designer-artifact` roots return a uniform 404 on the standalone | 🟡 | it is a named step (A7) with its own acceptance criterion (AC16); the resolver mirrors `daemon/api.py:2687-2705` minus the manager |
| R12 | **The enqueue-only construction is impossible** (the service is manager-coupled) ⇒ the Q&A creator notification never fires | 🟡 | resolved EXPLICITLY by measurement: `instance_manager` is OPTIONAL (`daemon/services/job_queue_service.py:288`) and the `enqueue` path touches no unset collaborator (§3.9) — the consequence (the main claims the row on its poll interval) is stated, and the acceptance leg proves it |
| R13 | **The XFP blind trust** (a LAN peer forces the HTTPS branch) | 🟡 | the anchor + the shared resolver are phase A's; the CONSUMER is a fix-lane file ⇒ **not phase A's to edit** (§11.4); the credential impact is bounded and named |
| R14 | **The shared-bucket throttle-DoS** of the passcode entry lane behind Cloudflare | 🟡 | an EDGE act (the Envoy presents the CF-asserted client IP) + the XFF-topology knob is the follow-up ticket's commission (§11.6); no credential bypass; the durable lock is row-scoped |
| R15 | **The tripwire cries wolf** (auth OFF ⇒ the fallback never exists) | 🟡 | the auth gate is reported DISTINCTLY, so the "auth OFF" observation is not read as "the flip is stale" (§8.4) |
| R16 | **A half-applied flip** — the yaml pins the new base while the running daemon still mints the old one | 🔴 | the tripwire is loud and non-blocking; the boot log is the evidence of record; the flip's own effect needs the MAIN RESTART (a ceremony act) |
| R17 | **The import-graph leak** — the public process pulls `daemon.api`/`daemon.manager` and holds the agent plane | 🔴 | the factory lives in a module that does not import `daemon.api`; the role test snapshots `sys.modules`; a leak is a FINDING to report **— and the static ban's closure tier is MODULE-SCOPE: `TYPE_CHECKING` blocks and function-local imports are EXCLUDED (AC13)** |
| R18 | **A route-index assertion rots** at runtime (the `/vscode` insert) | 🟢 | relative-order assertions only (§13.4) |
| R19 | **The board page degrades to "unavailable"** if the shim is wrong | 🟢 | the shim carries exactly `.board_service`; the defensive `getattr` contract keeps it a graceful degradation, never a 500 |

---

## 18. The UNVERIFIED list (honestly marked)

1. **The standalone's RSS** under the slim lifespan — the `MemoryHigh`/`MemoryMax` are sized from the full-lifespan estimate.
2. **The XFF topology at the edge** (does the Envoy append the Cloudflare edge IP, or replace the chain with the CF-asserted client IP?) ⇒ decides whether the client-IP mitigation is an edge act or a code change. The repo's own pointer is the ceremony drill in `docs/runbooks/live-view-passcode-deployment.md` §3.4-X — *"pin at ceremony, don't assume"*.
3. **The `argv[0]`/path rename under the PyInstaller bootloader** — and it is **not used** (the stop-path mitigation chosen in §7.5 is the pipeline-level unit stop, which needs no binary rename).
4. **The exact `PartOf`/`Wants` propagation behaviour** on the host's systemd version (documented systemd semantics; not exercised here) (CORRECTED 2026-12-19, promote-supervised-satellites §7.8; job `444af3e6`, board `wi-a6590db9`: the unit **IS installed, enabled and running** on the live host since 2026-12-18 — unit file sha256 `91bc7669…`, `.wants` link present, live pids in `…/ensemble-views.service`; a restart/propagation EVENT is still unexercised).
5. **Whether a hand-named unit is acceptable to the promote pipeline** — `scripts/upgrade/adopt-unit.sh:36-47` derives the main's name from the install-dir basename; the views unit is hand-installed and rides `PartOf` + the `.wants` link.
6. **The main's effective `Environment=` list** — the brief's measurement (a drop-in `10-zero-env-reset.conf` with a lone `Environment=`) is an OPERATOR-side fact about the live host, not a repo fact; the unit artifact mirrors the house SHAPE (`scripts/systemd/ensemble-daemon.service`) regardless.
7. **The `MemoryCurrent` of the live main** (806–830 MiB) is a point measurement from the brief, not re-measured here.
8. **The Starlette/uvicorn mechanics of rewriting `scope["headers"]` / `scope["scheme"]`** in a pure-ASGI middleware (§11.5) — the OBSERVABLE outcome is asserted by the test; the mechanism is to be verified at implementation.
9. **The `VerifyRateLimiter` bucket-dict line numbers** (`:1963`/`:2010`/`:2022`/`:2031`) and the interactive job-bucket constants (`:140-141`) are cited from the brief's measurement; the class anchors this plan verified are `_TokenBucket` (`daemon/services/view_passcode_service.py:1869`) and `_client_ip_for_job_bucket` (`daemon/routers/live_view_interactive.py:295`) with the import at `:312`.
10. **The unit's `systemd-analyze verify` result** — the artifact is not applied and not verified here.
11. **Whether the `enqueue` path touches no unset collaborator** — the reading of `daemon/services/job_queue_service.py:1413-1720` supports it, and the acceptance leg (AC17) is what proves it; it is not proven by reading alone.
12. **The `POSTGRES_*` env-var names the DB config actually reads** — the wrapper's allow-list names them explicitly; the implementer must confirm the exact set against `daemon/ensemble_config.py` before finalising the allow-list.

---

## 19. Out of scope for phase A

The `daemon/api.py` mount-site edit (phase B) · the edge route / DNS / TLS / ufw (the data-center-scripts lane + operator acts) · the promote, the flip and the unit install (the Emperor's ceremony) · the D7 matrix and the release mechanics (`proofs-and-release.md`) · the fix lane's files and its browser harness · new packaging / a second artifact / a reduced DB role · the `.views-fence.json` sidecar (deviation D-5) · the `roots`-dropping and `/api/info` behaviour of the MAIN's own `/views/livez` (phase B) · the XFP consumer in `daemon/routers/live_views.py` (fix-lane-owned) · the XFF-topology knob (the follow-up ticket at `daemon/services/view_passcode_service.py:1840-1848`) · the CWE-942 closure on the MAIN (the privatisation's job — §11.7) · the **D10 deliverable report** (`report.md`, **in this directory**, **OWNER: the ENSEMBLE-53 plan lane**, written at the cut — it does NOT exist yet; `plan.md` §5's D10 row names it and its owner) · the owner-scoped boot sweep (the proofs' C.5 D-15 — a separate commission, sequenced after its own release).

---

## 20. What phase A waits for

**Nothing in-repo.** The first BOOT waits for the operator's unit install, the fleet reservation and the ufw per-node allow rules; the cut waits for the D7 legs and the Emperor's ceremony. **THE OWNERSHIP CALLS ARE SETTLED — the absent-config ledger rows, the pin re-stamp and the `EXPECTED_PIN_COUNT` change ARE this plan's work (step **A17**; `plan.md` §10 Q2), specified here (§6.4) and OWNED, not pending.** The PACKS.md rows are NOT ours (Q1) — they are RECORDED here for the tester (§6.4). **`daemon/tools/board_link.py` — OWNERSHIP CONFIRMED (one line): the edit is PHASE A's.** It is not named in the fix lane's file list (`sonic/iqa-csp` `965187724`, `sonic/iqa-fence` `bdc2ee24e`, `sonic/iqa-guidance`) ⇒ the truthful twin envelope (step A11 / §9.4) is MINE — the same ruling the master plan's §6 file table carries (with its WATCH caveat: if a fix-lane tip touches it, that is a report-by-path conflict, never a silent overwrite).
