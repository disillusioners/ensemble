# live-views standalone public surface — Architecture Recommendation

**Plan item:** ENSEMBLE-53 · **Job:** ce89f06a-b321-44ff-8929-7114f0582d48 · **Board:** wi-d4cd7ddc
**Date:** 2026-12-12 · **Branch:** `feature/live-views-standalone-public-surface` · **Base:** origin/latest @ `56de0a81`
**Worktree:** `/home/nea/ensemble-src-wt-live-views-standalone-public` · **Status:** DECIDED (staged release, not promoted)
**Analysis:** competitive fan-out (4 workers) — A same-binary mechanism (`system-decomposition`), B separate-service challenger (`system-decomposition`), C security/fence (`security-design`), D resilience/deployment (`resilience-design`); plus the parallel route-surface census in this directory.
**Revision log:** rev1 - 2026-12-12 - **§18 added**: the three-shape exposure decision record (`private_shape_decision` - carried by NO artifact before this; proofs-and-release.md §3.1 disposition). **No prior section altered**; §13 item 2 and §16 act 2 are consolidated BY REFERENCE, not deleted.
**Revision log:** rev2 - 2026-12-12 - **§18 amended (leader-routed)**: every shape letter is now qualified as an **EXPOSURE-CLOSURE SHAPE** (the §18 heading, the three shape headings, the ordering recommendation) and the packet's **hostname-pointing** axis is named explicitly; shape A's operator acts now carry the **CONDITIONAL OAuth2-callback act**, the **OPERATOR-SUPPLIED pfSense fact**, and the **load-bearing SEQUENCING precondition** (the view route applied first). §18.8 records the packet-side routing. **No prior section altered.**
**Revision log:** rev3 - 2026-12-12 - **SECOND FORWARD POINTER (history preserved, nothing rewritten):** the pre-existing **handlers-absent** claims — §0 row 2 ("the public and interactive routers are **not included** in a fenced main"), §2's mount decision ("do **not** include the public half … nor the interactive router"), §2 point 1 ("**The handlers do not exist in the fenced main.**" — the historical line the phase-b leg cited as :67, preserved VERBATIM), §2's interactive row ("**refused** (router not included)") and §2's O1 ruling ("the live-views router must be **constructible in halves**") — are **SUPERSEDED by plan.md §3/D-1** (and by phase-b **B2**, and carried forward in **§18.9**): the public/interactive handlers **DO STAY MOUNTED** in the fenced main — **unreachable, not absent** — and the guarantee is the **mount ORDER** (the refusal router **before** the interactive include `daemon/api.py:8194`, **before** the live-views include `:8215`, **before** the SPA catch-all `:8266`) plus the **refusal-first, all-methods fence**; the router split is dropped. **Amend FORWARD, never rewrite history.** This revision also aligns the health bodies to the **FIVE base keys**, key-for-key (§0 row 6, §2's `/views/livez` row, §6's table) and fixes the token's carriage: the fence token rides the WARN line and the 410 envelope's `reason_token`, **never a body key**.
**Revision log:** rev4 - 2026-12-12 - **THIRD FORWARD POINTER (history preserved, nothing rewritten) - TWO SUPERSEDED CLAIMS, EACH STATED WITH THE CURRENT TRUTH:** **(a) THE CONFIG SHAPE - the nested spelling in §2's **Config (`daemon/config.py`)** line ("`live_views.standalone.role`（+ `live_views.standalone.public_base_url`, `public_port`）") is SUPERSEDED by **plan.md §6** and **phase-a §6.1** (with its §2.4(a) reconciliation): the keys are **FLAT fields on `LiveViewsConfig`** - `live_views.standalone_role` (env `ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE`), `live_views.standalone_bind_host` (`ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST`), `live_views.standalone_bind_port` (`ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT`), `live_views.trusted_front` (`ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT`) - each absent ⇒ **NEUTRAL** (the role resolves to `None`, the app behaves exactly as today), and the shared base stays the **existing flat** `live_views.external_base_url` (`ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL`), NOT a new nested key. **WHY THE OLD TEXT WOULD SILENTLY BREAK THE ROLE MARKER:** there is **no `env_nested_delimiter` anywhere in `daemon/`**, so a nested sub-model reads **NO env var** - `ENSEMBLE_LIVE_VIEWS_STANDALONE__ROLE` resolves to `None` (measured) - while the nested form still **LOADS** (it accepts a yaml-shaped init kwarg), so the config would validate, the unit's env marker would be silently dropped, the role would resolve to `None` ⇒ **NEUTRAL ⇒ no fence, no role, no split**: a break that passes every test and appears only in production. **THE FLAT FIELD IS THE ONLY SHAPE THAT GIVES THE ROLE AN ENV VAR.** **(b) THE DROPPED ROUTER SPLIT - the file-ownership entry in §14 ("`daemon/routers/live_views.py` (the public/private builder split)") is SUPERSEDED by **plan.md §3/D-1** and **phase-b B2**: the public/interactive handlers **STAY MOUNTED** in the fenced main - **unreachable, not absent** - the guarantee is the **mount ORDER** (the refusal router **before** the interactive include `daemon/api.py:8194`, **before** the live-views include `:8215`, **before** the SPA catch-all `:8266`) plus the **refusal-first, all-methods fence**, and **the router split is DROPPED** (`daemon/routers/live_views.py` is **not** edited). **ALSO IN THIS REVISION: the phase-b pins at §6's fenced row and §18.9 are refreshed to phase-b's FINAL committed sha `2efcfecbd25c14efcdc71d57746c38d6351c20582e610d77420d42c5daaa57ec`** - the two earlier readings across the set (`88f7b2f3…` here, `8a92f205…` in phase-a) **no longer resolve**: phase-b was edited twice after those reads. **Amend FORWARD, never rewrite history.**

**Emperor's directive (Discord 2026-12-12):** the public live-views surface moves to its own port and its own process serving `view.ensem.dev`, so the main system (`www.ensem.dev`) can become private-access only. The split must LAND FIRST.

**Sequencing trap this design closes:** while the public surface rides the main daemon's port, privatizing that port takes the public surface down with it. The daemon-side fence (§2) and the edge cut (§10) are two independent cuts; the daemon-side one is load-bearing.

---

## 0. Decisions at a glance

| # | Item | Decision |
|---|------|----------|
| 1 | Mechanism | **Same frozen binary, standalone public role.** No new packaging, one artifact, one promote. The public process runs a **role-scoped lifespan** — a separate slim app factory, never the main lifespan. |
| 2 | Main-process fence | **Mount/dispatch level, fail-closed.** A new `standalone_mode` resolver + a refusal router included **before** the public includes; the public and interactive routers are **not included** in a fenced main. Refusal = **410 Gone** + stable token `LIVE_VIEWS_PUBLIC_SURFACE_FENCED` + WARN log. Absence of config = NEUTRAL = today's behaviour. |
| 3 | What the standalone must not start | **The job-claim plane is the must-not:** no worker pool, no `JobProcessor`, no `InstanceManager`, no upgrade-journal sweep, no metrics listener, no code-server, no source adapters, no LLM client. Provable by a **[STARTUP-MANIFEST]** log line + a unit test asserting the started set equals the public allowlist. |
| 4 | The unit | `ensemble-views.service` — **artifact only**. `PartOf=` + `After=` + `[Install] WantedBy=ensemble-main.service` (restart-together, **no** failure coupling). Bind **192.168.1.151:9850**. ExecStart = an exec wrapper with an **env allow-list**, never `launcher.sh`, never `EnvironmentFile=`. |
| 5 | Base-URL flip | **Role overlay + source-tier boot log + mint-base tripwire.** The flip is **mandatory before the DNS/route act** — the install yaml still pins `https://www.ensem.dev`, so every minted link would otherwise be a well-formed 410. Evidence of the effective value = **the boot log**, never the file. |
| 6 | Global off + health | `live_views.enabled=false` must leave the public surface **dead in both processes**. Truthful health: 200 `serving` / 503 `disabled` / 503 `degraded` / 503 `stale-version`; the fenced main reports 200 `{status:"fenced", role:"main", enabled:true, stale:false, serving:false}` — the **FIVE base keys**, `stale` included — **never "ok"**. Anonymous disclosure = the **FIVE base keys** `{status, role, enabled, stale, serving}` plus **EXACTLY two state-specific additions** — `reason` on the `disabled` state and `main_reachable` on the main-unreachable state — and nothing else; **`roots` must be dropped** from the public listener. |
| 7 | Security read | The public process holds the DB credential + `SYSTEM_ENCRYPTION_KEY` + the view roots; it must **not** hold the LLM proxy key (per-variable allow-list scrub) and must **not** reach the instance/job/agent plane. Blast radius is a **bound with two reachable sets** (private LAN, and the internet bounded by the Cloudflare hostname set). |
| 8 | Stargate (ENSEMBLE-26) | **Compatible, no rework** — in both the private-LAN world and the internet-scoped world — provided the relay preserves the forwarded-header semantics and does not interpose an auth proxy on the public lane. |

---

## 1. MECHANISM — same frozen binary, standalone public role

**DECISION.** The standalone is the **same promoted `ensemble-prod` binary**, started under a **role marker**, running a **role-scoped lifespan** that constructs only what the public routes need. The artifact is a PyInstaller **onefile** bundle (`ensemble.spec:132` `EXE(...)`, `name='ensemble-prod'` at `:139`, no `COLLECT`), so a second artifact would be a second 85 MB onefile with its own first-boot unpack and its own provenance sidecar (`scripts/upgrade/stage.sh:301-309` write, `:325-333` verify).

**WHY.**
- **One artifact, one version, one promote.** The promote restarts exactly one unit by name (`scripts/upgrade/lib.sh:9464` `systemctl start "$ENSEMBLE_RESTART_UNIT"`), so a second artifact needs a second restart path, a second provenance sidecar and a two-artifact rollback — a permanent version-skew surface. The same binary cannot skew with itself.
- **The public closure is light.** `daemon/routers/live_views.py:138-141` imports only fastapi plus a config constant (heavy service types are TYPE_CHECKING-only, `:143-146`); `daemon/routers/live_view_interactive.py:110` pulls only the passcode service (SQLAlchemy/cryptography). Importing both routers does **not** pull `daemon/manager.py`, the tool factories or LangGraph.
- **The job-claim plane is the only thing that must be excluded**, and only a role-scoped lifespan can exclude it structurally (see §3).
- **The challenger concedes.** Approach B's own advocate: the closure is ~15–20 of 864 daemon modules, but `daemon/config.py` is an 11,234-line monolith whose unconditional top-level import of `daemon/llm_error_classifier.py:10-15` pulls `openai` + `langchain_core` + `httpx` — so B's attack-surface benefit is **mostly theoretical** unless config is split, and B should be reconsidered only after that split plus a job-enqueue seam exist.

**WHAT THE PUBLIC PROCESS ACTUALLY EXECUTES.**
*Constructs:* the SQLAlchemy engine (directly, **not** `InstanceManager`); `BoardService(engine)` (`daemon/manager.py:2199`) behind a small **manager shim** exposing `.board_service` + the project-workdir resolvers (the board page's only manager use is `daemon/routers/live_views.py:2171-2174`); `LiveViewsService` (`daemon/api.py:2766`, which builds the `BaseURLResolver` once from `config.live_views.external_base_url` + bind evidence); `ViewPasscodeService` + `ViewPasscodeCipher` (`daemon/api.py:2810-2820` — fails fast without `SYSTEM_ENCRYPTION_KEY`); `LiveViewInteractiveService` (`daemon/api.py:908-966`); an **enqueue-only** `JobQueueService` (see §3); the public live-views router; the interactive router (`daemon/api.py:8194`); CORS (`daemon/api.py:7640-7646`); `HostCaptureMiddleware` (`daemon/api.py:7674`); a reduced health route.
*Does not construct:* `InstanceManager` (`daemon/api.py:1271`, `:3718`), the worker pool (`daemon/api.py:1331`), `JobQueueMgmtService` (`:986`), `JobQueueService` **claimer**/`JobProcessor` (`:2011`, `:3651`), the upgrade-journal sweep (`:4114`), the metrics listener (`:3250-3332`), code-server (`:4855`), source adapters, the stale-pause sweeper (`:4328`), stuck-message recovery (`:1302`), boot-epoch capture (`:1289`), and the LLM client.
*Route set:* `/views/public/{root_name}/{rel_path:path}` (GET/HEAD/POST), `/views/public/board/index.html` (GET/HEAD), `/views/public/assets/mermaid/mermaid.min.js` (GET/HEAD), `/views/public/interactive/{view_id}/{state,answer,commit,notify}`, plus the reduced health route. **No `api_router`, no SPA, no private lane, no metrics.** (Route inventory confirmed against the census in this directory: `route-surface-census.md` §2–§4, 21 public-candidate routes, interactive prefix `/views/public/interactive` mounted at `daemon/api.py:8194`.)

**FAILURE MODE BOUGHT.** No second artifact to promote, roll back or skew; and no path by which the public process claims an agent job.

**HONEST COST.** The same binary inherits the **main's DB credential** and the shared `SYSTEM_ENCRYPTION_KEY`; the LLM proxy key is removable (see §7); a **reduced DB role** is *not* reachable under this shape (the same process runs migrations and touches agent tables), so that remains the standing residual, with the minimal separate service as the follow-on hardening.

**WHAT WOULD CHANGE IT.** A split of `daemon.config` into a minimal core **plus** a shared job-enqueue seam would make B's advantage real; then B becomes worth re-evaluating.

**REJECTED VARIANT — A2, in-process second listener.** It buys no isolation: a public-surface RCE reaches the main's in-memory agent state, credentials, engine pool and job queue; it shares the failure domain; it saves no memory (same 717.6 MiB process); and it cannot deliver the Emperor's "own process" requirement.

---

## 2. THE MAIN-PROCESS FENCE — fail-closed, in the action's own path

**DECISION.** Fence at the **mount/dispatch level**, in files this lane owns, touching **none** of the fix lane's files.

**New module `daemon/services/standalone_mode.py`** — a pure resolver: `role ∈ {main-fenced, public-surface, None}`, `fenced: bool`, `public_base_url`, and the stable token `LIVE_VIEWS_PUBLIC_SURFACE_FENCED`.
**Config (`daemon/config.py`)** — `live_views.standalone.role` (+ `live_views.standalone.public_base_url`, `public_port`). **Absent ⇒ `None` ⇒ NEUTRAL ⇒ today's behaviour for any other deployment.** **[SUPERSEDED — rev4: the keys are FLAT fields on `LiveViewsConfig` (`standalone_role`, `standalone_bind_host`, `standalone_bind_port`, `trusted_front`); a nested sub-model reads NO env var.]**
**Tier:** the role must be **per-process** and the install `config.yaml` is **shared** by both processes, so the role is read from `os.environ` **after** the yaml merge (a documented post-merge tier). This is not a workaround of the precedence rule — it is required by it: yaml is applied to pydantic-settings as **init kwargs** (`daemon/config.py:10713-10725`), an explicitly-passed init kwarg — even `None` — beats env (`:10734-10737`), and `None`-valued yaml keys are stripped (`:10715-10716`), so **any yaml value beats env**: a `DAEMON_PORT=9850` in a unit would be silently shadowed by the install yaml's `daemon.port: 9797`. The **shared public base** stays a yaml key, because both processes must agree on it.
**`daemon/api.py`** — extract a `_mount_live_views_surface(app, config)` seam; when fenced: do **not** include the public half of the live-views router (`:8215`) nor the interactive router (`:8194`); **do** include the refusal router **before** them and before the SPA catch-all (`:8266`).
**New `daemon/routers/live_views_fenced.py`** — the refusal router.

**WHY THIS PLACEMENT CANNOT BE BYPASSED.**
1. **The handlers do not exist in the fenced main.** The two includes are the only registrations of those routers; the SPA catch-all answers `views`-prefixed paths with a JSON 404, never `index.html` (`daemon/api.py:8274-8282`); `/api/*` covers no `/views` path; the public prefix-tag pass (`:8240`) then has nothing to tag. There is no middleware to order around and no alternate mount.
2. **The refusal is in the route table**, so every request under the namespace hits it. It is not app-level middleware (which is bypassable by registration order and scope) and not a handler-level check (which would require editing the fix lane's router).
3. **It is a refusal, not a skip.** Status **410 Gone** — not 503 (which invites a retry here) and not 404 (which is the silent lie). Body `{"error":"live_views_public_surface_fenced","reason_token":"LIVE_VIEWS_PUBLIC_SURFACE_FENCED","serving":false}` **(THE THREE-KEY ENVELOPE `{error, reason_token, serving}` — `plan.md` A2 is its DEFINING SITE; if two literals ever disagree, trust A2)**, `Cache-Control: no-store`. Log: `logger.warning("[LiveViews] public surface refused reason_token=LIVE_VIEWS_PUBLIC_SURFACE_FENCED method=%s path=%s client=%s")`. The refusal route is **deliberately public-tagged** so an anonymous client receives the 410 rather than an OAuth2 redirect.
4. **The refusal matcher is exhaustive over the namespace** — the whole public family sits under `/views/public` (census §2–§4), so a single catch-all under that prefix shadows every public route, including the board page, the gate-free mermaid alias and the interactive endpoints.

**ENTRY-BY-ENTRY CLASSIFICATION.**

| Entry | Verdict in a fenced main |
|---|---|
| public passcode lane GET/HEAD/POST `/views/public/{root}/{rel}` (`daemon/routers/live_views.py:3275/:3281/:3287`) | **refused** (410) |
| public board GET/HEAD `/views/public/board/index.html` (`:3224/:3254`) | **refused** |
| gate-free mermaid alias `/views/public/assets/mermaid/mermaid.min.js` (`:2447/:2462`) | **refused** — it is gate-free, so leaving it reachable would be a hole |
| interactive state/answer/commit/notify (`daemon/routers/live_view_interactive.py:745/:772/:812/:869`, prefix `:116`) | **refused** (router not included) |
| private mermaid alias `/views/assets/mermaid/mermaid.min.js` (`daemon/routers/live_views.py:2303/:2326`) | **main-only** (stays with the private half) |
| DIRECT private lane GET/HEAD `/{root}/{rel}` (`:3293/:3431`) | **main-only — the main keeps its own views surface** (see the ruling below) |
| `/views/livez` (`daemon/api.py:8242`) | **main-only** — the body is the **FIVE BASE KEYS** `{status, role, enabled, stale, serving}` (`status="fenced"`, `role="main"`, `enabled=true`, `stale=false`, `serving=false`) — **never "ok"**. **The fence token is NOT a body key:** `LIVE_VIEWS_PUBLIC_SURFACE_FENCED` rides the **WARN log line** and the **410 refusal envelope's `reason_token`** field (§2 point 3) — a different shape from the health body. |
| mint actions: `view_link` (`daemon/tools/live_views.py:113`), `board_link` (`daemon/tools/board_link.py:172`), passcode mint/refresh, `view_qa_publish` (`daemon/tools/live_view_qa.py:302`), `view_qa_rotate_token` (`:594`) | **main-only — must keep working.** Token rotation is an **agent-side tool, not an HTTP endpoint** (census `public-path-scope.txt`); it never belongs on the public listener. |

**RULING (worker's O1): the fenced main KEEPS the private lane.** The Emperor privatizes the main; he does not disable the main's own views surface. The private lane has no daemon-side auth and sits behind the operator's OAuth proxy — that is its posture today and it stays. Implementation consequence: the live-views router must be **constructible in halves** (public half / private half) inside `daemon/routers/live_views.py` — a file this lane owns, **not** fix-lane — and the refusal router must be included **before the private half too**, because the private catch-all `/views/{root_name}/{rel_path:path}` would otherwise match `root_name="public"` and serve the public content **without the passcode gate**. The legacy template is never swept into the public tag (`_template_prefix_matches` truncates at the first `{`), so the private catch-all stays auth-protected — but it must not be the thing that answers `/views/public/**`.

**FAILURE MODE BOUGHT.** The main cannot serve the public surface even if the edge route is left untouched; and the refusal is loud, stable-token and testable — never a silent skip that an operator reads as "the views are fine".

**TESTABILITY.** `tests/unit/test_standalone_mode_fence.py` against the extracted `_mount_live_views_surface(app, config)` seam (a bare `FastAPI()` harness suffices): (a) role absent → the public paths and `/views/livez` exist and behave as today; (b) role `main-fenced` → no public/interactive handler in the route table, the refusal route present, `GET /views/public/x/y` → 410 + token, `POST /views/public/interactive/{id}/answer` → 410 + token, `/views/livez` reports fenced, `caplog` contains the token; (c) role `public-surface` → the main's route table contains no `/views/public` handler.

---

## 3. WHAT THE STANDALONE MUST NOT START — and how that is provable

**DECISION.** The public role runs a **role-scoped lifespan**: a separate slim app factory that never contains the main lifespan's body. It is not a set of `if role != "public"` guards scattered inside the main lifespan — that shape lets a service added to the main lifespan tomorrow leak into the public process tomorrow.

**MUST NOT START (each with its trigger site).**

| Service | Trigger | Why it must not start |
|---|---|---|
| worker pool | `daemon/api.py:1331` `setup_worker_pool` | claims queued jobs |
| `JobQueueMgmtService` | `daemon/api.py:986` | claims/manages the same queue |
| `JobProcessor` | `daemon/api.py:3651` | **claims and executes agent jobs with the daemon's LLM credentials** — the public surface would reach the instance/job/agent plane |
| `InstanceManager` | `daemon/api.py:1271`, `:3718` | drags the job/LLM surface; the public role needs only the engine + a board shim |
| upgrade-journal sweep + `supervision_boot` advisory | `daemon/api.py:4114`; `daemon/services/upgrade_journal_sweep.py:3591` `reclaim_stale_txn`, `:418-462` | a second process on the same install dir can **reclaim a live promote txn** and add twin supervision rows |
| metrics listener | `daemon/api.py:3250-3332`; `daemon/services/metrics_listener.py:79-150` | the public role exposes **no metrics**; port derivation is `main_port + 1` (`:79-146`), loopback-only (`LISTENER_HOST :149`), bind failure is non-fatal (`:597-605`) — so an inherited `LIMITS_METRICS_LISTENER_PORT` could silently disable it or contend. **With no metrics listener there is nothing to pin.** |
| code-server | `daemon/api.py:4855` | not needed; a child process inside a public listener is a liability |
| source adapters, stale-pause sweeper, report-delivery recovery, MCP/RAG/skill-bank/blueprint wiring | `daemon/api.py` lifespan | not needed for the public surface |
| boot-epoch capture, stuck-message recovery | `daemon/api.py:1289-1291`, `:1302` | the public role has no job queue; message recovery would race the main |
| the LLM client | `daemon/manager.py:918` and friends | the public role never calls an LLM |
| boot stale-subprocess sweep | `daemon/__main__.py:708-718` → `daemon/services/boot_subprocess_sweep.py:356` | see the mutual-reap analysis below |

**THE ENQUEUE/CLAIM SPLIT — the one thing the public role keeps.** The interactive lane's `/commit` and `/notify` enqueue **creator jobs** through `app.state.job_queue_service` (`daemon/routers/live_view_interactive.py:618-660`; the endpoints are `:812`/`:869`). The queue is **DB-backed** (`job_queues`, `job_queue_items`, `job_locks`, `dead_letter_items` — `daemon/repositories/job_queue/models.py:190/:272/:501/:600`; `JobQueueService` built at `daemon/api.py:2011`, state `:3721`). **Decision:** the public app sets `app.state.job_queue_service` to an **enqueue-only** instance (same tables, **no** `JobProcessor`, no worker pool) — so the main's worker pool claims and executes those rows, and the public process never claims. Because the router reads `app.state` and the binding is done by our own public app module, **this requires no edit to the fix lane's file**. Without it, `/notify` logs "job queue service not wired — creator notification dropped" (`daemon/routers/live_view_interactive.py:628-633`) and the Q&A channel is write-only.

**HOW "STARTS NONE OF THEM" IS PROVABLE.**
1. **Structural:** the public role's code path is a **different lifespan function**; the main lifespan's body is not reachable from it. A future service added to the main lifespan cannot leak into the public process.
2. **Observable:** a `[STARTUP-MANIFEST]` boot log line enumerating every service the role started (`role=public services=[...]`).
3. **Tested:** a unit test asserting `set(started) == PUBLIC_ALLOWLIST` for the public role, and that the allowlist contains no claim surface.

**MUTUAL REAP — resolved, and it was the scariest item.** The boot sweep only reaps processes **in the same cgroup** whose starttime is older than its own (`daemon/services/boot_subprocess_sweep.py:31-49`, `:469`). A separate systemd unit is a **separate cgroup** ⇒ the main can never reap the standalone and vice versa; the 2026-10-31 incident shape required a sweep run from a shell **inside** the live cgroup. Two rules follow: (a) **the unit is the only supported start path** — a hand-started standalone from a daemon-child shell inherits the main's cgroup and becomes reapable; (b) pin `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` in the unit as belt-and-braces (the explicit override wins in both lanes, `daemon/services/boot_subprocess_sweep.py:188-200`).

**THE SHARED-DB / SHARED-VERSION CHECK.**
- **Version is the only available parity proxy.** There is **no** automatic DB schema-version guard at boot (`daemon/__main__.py:63-69` defers it; the exit-78 path is a later phase). The standalone therefore compares its own `__version__` (`daemon/__init__.py:3`) against the main's `/livez` version (`daemon/api.py:8014-8028`) on `127.0.0.1:9797`. Because the main runs migrations at its boot, **equal versions ⇒ the same migration set ⇒ the same schema**.
- **Plus a local, network-free check:** the running binary's inode vs the release pointer — the daemon already has a release-pointer boot check (`daemon/__main__.py:733-739` → `daemon/services/release_pointer_check.py`), which the standalone inherits.
- **On mismatch: refuse at the request level, do not exit.** The public routes answer **503 `stale-version`**, `/views/livez` reports 503 `stale-version`, the process stays alive, and the boot log shouts `[LiveViews] stale-version self=<v> main=<v>`. Exiting would turn a skew into an outage the unit may not promptly clear; refusing to serve is the risk that must actually be closed. (This reconciles the two workers' positions: fail-closed on *serving*, not on *existence*.)
- **Main unreachable ⇒ keep serving.** The public process holds its own DB handle; it must not depend on the main's liveness — that is the point of the split. Health reports `200` with `main_reachable:false`; the tripwire (§5) logs.
- **DB unreachable ⇒ 503 `db-unreachable`** (passcode verification cannot proceed — fail closed).

---

## 4. THE UNIT (artifact only — not applied)

**DECISION.** `ensemble-views.service`, hand-installed, `User=nea`, `WorkingDirectory=/home/nea/agents-ensemble` (the install root, so `load_config()` resolves `./config.yaml` and `run_app.py:11-31` finds the install `.env` next to the binary path).

```
[Unit]
  Description=Ensemble public live-views surface (standalone role)
  After=network-online.target ensemble-main.service
  Wants=network-online.target
  PartOf=ensemble-main.service        # stop/restart propagates; FAILURE does not
  # NO Requires=, NO BindsTo=
[Service]
  Type=simple
  User=nea
  WorkingDirectory=/home/nea/agents-ensemble
  ExecStart=/home/nea/agents-ensemble/current/ensemble-views   # wrapper -> exec current/ensemble-prod
  Environment=MALLOC_ARENA_MAX=2
  Environment=ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public
  Environment=ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
  Restart=on-failure
  RestartSec=10
  RestartPreventExitStatus=75 78     # 75 = DB preflight, 78 = auth/config refusal
  SuccessExitStatus=143
  KillMode=mixed
  TimeoutStopSec=90
  MemoryHigh=1G
  MemoryMax=1600M
  CPUQuota=200%
[Install]
  WantedBy=ensemble-main.service
```

**WHY THESE DEPENDENCY SEMANTICS.** `PartOf=` propagates the promote's **stop and restart** of `ensemble-main` (`scripts/stop-ensemble.sh:794` stop; `scripts/upgrade/lib.sh:9464` start) to the views unit, and `[Install] WantedBy=ensemble-main.service` writes `ensemble-main.service.wants/ensemble-views.service`, so `systemctl start "$ENSEMBLE_RESTART_UNIT"` **also starts the views unit** — both come up on the new `current/`, closing the skew window. `Requires=`/`BindsTo=` are **rejected**: they propagate main *failure*, so the public surface would die with the main (the opposite of the goal). The pair gives restart-together **without** failure-coupling: a main crash leaves the public surface serving.

**THREE pipeline additions this requires — items 1 and 2 below, both in `scripts/upgrade/lib.sh`; ITEM 3, THE THIRD ARM, is in `scripts/upgrade/promote.sh`: stop the views unit BEFORE the promote's PID sweep** (the promote's `2. STOP` region `promote.sh:822-854`; the unit-stop machinery `scripts/stop-ensemble.sh:745-835` via `SU_UNIT`) — because the sweep TERMs the **same** `<INSTALL_DIR>/current/ensemble-prod` path and **`PartOf=` alone does NOT protect it**. **The arm is defined in `plan.md:66` (D9) and `proofs-and-release.md` §A.7 (LEG 7).**
1. A **preflight** that the `.wants` symlink exists — a missing `enable` silently skips the views unit on every promote.
2. A **second hand-back verification leg** on the views port. The existing primitive `_handback_serving_probe` (`lib.sh:8428-8476`) already compares `/livez`'s `version` against `PROMOTE_EXPECTED_VERSION` (`:8463-8474`) and fail-fasts on `livez-version-mismatch` — but it probes `http://localhost:$port` (`lib.sh:6343`, `:6508`, `:6623`), so **a LAN-IP-bound standalone is invisible to it**. The new leg must probe `http://192.168.1.151:9850`.

**EXECSTART — what it needs from the launcher, and what it must not inherit.** The main unit's `ExecStart` is `launcher.sh` (a self-contained launcher that runs the boot sweep; the 2026-10-31 incident killed the live launcher+daemon pair from a sweep run inside the live cgroup). The standalone therefore **must not** invoke `launcher.sh` or any boot sweep. It needs: the install `.env` loaded (`launcher.sh:213-261` house rule), `MALLOC_ARENA_MAX=2` (`launcher.sh:6144`), the install dir resolution (`:6081/:6100`), the cwd (`:6102`), the binary resolution (`:5853-5873` → `current/ensemble-prod`) and the run loop (`:5922` → replaced by `Restart=on-failure`). It must **not** inherit: `_journal_sweep` (`launcher.sh:5394`), the upgrade-journal boot sweep, the adoption logic, or any sweep.
**Why not `EnvironmentFile=`:** unit `Environment=` is exposed over the **system D-Bus** to any local uid via `systemctl show -p Environment` — unit-file mode 600 does not mitigate it (the zero-env contract, `scripts/systemd/ensemble-daemon.service:19-25`, `:82-89`; the live fix was a drop-in with a lone `Environment=`, 2026-10-24). So the unit carries **no secrets** and a small exec wrapper loads the `.env` and then **builds the child environment from an explicit allow-list** (§7).

**BIND ADDRESS AND PORT — named explicitly.** `192.168.1.151:9850`. The edge is a **remote** Envoy Gateway that reaches this host as a **LAN peer** (Service `ensemble/ensemble-live` headless → Endpoints `192.168.1.151:9797`; connections from `192.168.1.103`), and this host has only `lo` + `eth0 192.168.1.151/24` ⇒ **a 127.0.0.1 bind is unreachable by the edge**. `127.0.0.1` survives only as the *co-located-proxy variant*, which would require installing a proxy on this host (a separate system-change act). Port **9850** is free, differs from 9797/9798/7979 in 3/3/4 digit positions, and is outside the ephemeral range. `ufw` is **active** with an unreadable rule set ⇒ a **privileged allow-rule scoped to the Envoy/cluster source range** (not the whole LAN) is an **operator act** — UNVERIFIED, and named as such.

**RESOURCE LIMITS.** `MemoryHigh=1G` (soft throttle) / `MemoryMax=1600M` / `CPUQuota=200%`, against the measured live daemon (RSS 717.6 MiB; unit `MemoryCurrent` 806–830 MiB; host 11952 MiB total, ~9787 MiB available, 16 CPUs). The standalone's RSS under a trimmed lifespan is **UNVERIFIED until measured** (0.7–0.85 GiB is the full-lifespan estimate; a slim lifespan should be materially lower). An **OOM of the public process = the public surface is down until restart**; nothing lets its death take the main down (separate unit, separate cgroup, separate `MemoryMax`, one-way `PartOf`).

**ONE MORE HAZARD TO DESIGN AROUND.** `scripts/stop-ensemble.sh` classifies processes by install dir / binary path (`${ESC_DIR}/(current/)?ensemble-prod(|$)`, `:480-481`; classification `:521`, `:840-870`) and **TERMs them as OWNED**. A standalone running the same release path therefore dies on a promote stop **regardless of its own unit**. ⇒ the standalone needs a **distinct binary path or argv[0]** (UNVERIFIED whether an argv[0] rename is safe under the PyInstaller bootloader), or the promote must stop the views unit explicitly.

**GUARD TABLES MUST BE EXTENDED (this lane's file).** `daemon/tools/_systemctl_guard.py:202-208` (`LIVE_NAME_PATTERNS`) and `:211-215` (`MEANINGFUL_PATH_PATTERNS`), reused by `daemon/tools/bash.py:2321-2327`, protect agent-issued `systemctl`/`kill`/`pkill` against the ensemble's own live units and ports. **The new unit name (`ensemble-views.service`) and the new port (9850) MUST be added** — otherwise `systemctl stop ensemble-views.service` and `kill $(lsof -ti:9850)` are **not refused** while `ensemble-main` stays protected, and the new public surface becomes the least-protected live surface in the estate. Nothing else breaks: the tables are tool-side only. The name is already admissible to the house polkit pattern `^ensemble-[0-9A-Za-z@._-]+\.service$` (`scripts/upgrade/adopt-unit.sh:36-47`, `:340-347`).

---

## 5. THE BASE-URL FLIP

**DECISION — option (c): a role overlay, plus a source-tier boot log, plus a mint-base tripwire.**
Not (a) a code-default change: making the default `https://view.ensem.dev` makes the *default* a public claim, against the house rule that absence resolves to NEUTRAL. Not (b) the install file alone: that is exactly the drift already on record — the install `config.yaml` was edited at 12:47:21Z to pin `https://www.ensem.dev` while the running daemon (up since 10:53:16Z, config read once at lifespan) still has it **unset**, so the file and the running value already disagree, and the yaml tier cannot be overridden by env anyway (`daemon/config.py:10713-10725`, `:10734-10737`).

**MECHANISM.**
1. **Role overlay** applied after the yaml merge: when the role is `public`, the role's bind host/port and public base are read **explicitly from `os.environ`** (not via pydantic) — a documented post-merge tier for the role's fields only; the main role keeps the operator's yaml value. The **shared** public base stays a yaml key (`live_views.external_base_url`, `daemon/config.py:6373-6379`) because both processes must agree on it.
2. **Boot log = the evidence of record, never the file.** One line per process, in the existing source-tier shape (`daemon/config.py:10708-10712`): `[LiveViews] role=public external_base_url=https://view.ensem.dev source=role-overlay bind=192.168.1.151:9850 version=v0.32.x` and, on the main, `[LiveViews] role=main external_base_url=… source=yaml|env|default`.
3. **Tripwire** in `daemon/services/standalone_mode.py`: compare the **effective mint base** against the **configured public base** at boot and at each mint ⇒ divergence ⇒ **LOUD, NOT BLOCKING** warn with token `LIVE_VIEWS_MINT_BASE_MISMATCH` (or `..._UNSET` when no public base is pinned); never raise — the main's minting is legitimate work during the transition. Boot site: the live-views wiring region of the lifespan (`daemon/api.py:2810-2820`), where the resolver is built.
   *Why a sidecar, not HTTP:* the main is going private-access-only and the standalone holds no OAuth2 credential. The main writes `$INSTALL_DIR/.views-fence.json` (`mint_base, base_source, version, boot_epoch`) at boot; the standalone reads it at boot and every 60 s.

**WHY THE FLIP IS MANDATORY BEFORE THE DNS/ROUTE ACT.** Every mint action shares one resolver — `daemon/services/live_views.py:1453 build_public_url` → `:1414 build_url` → `BaseURLResolver.resolve()` `:770-830`, precedence `:630-660`: (1) `live_views.external_base_url` (operator override) → (2) **host-capture auto-detect** (the most recent inbound Host the daemon actually served — the pre-auth Host-poisoning site, `daemon/services/live_views.py:354-362`) → (3) bind evidence `http://<bind-host>:<port>` → (4) path-relative. With the value unset on a fenced main, tier 2 yields the last Host served (e.g. `www.ensem.dev`), tier 3 yields the **private** `http://192.168.1.151:9797/...` (unreachable), tier 4 is relative. With the yaml still pinning `www.ensem.dev`, **every customer link minted after the cut is a well-formed 410.** Consumers to re-point: `daemon/tools/live_views.py:293-296` (`view_link`), `daemon/tools/board_link.py:294-300`, `daemon/tools/live_view_qa.py:468` (`view_qa_publish` — this mints the Q&A page URL).

**VALUES THAT MUST AGREE.** main's mint base == standalone's serving base == `https://view.ensem.dev` == membership in `auth.allowed_origins`; and `auth.external_redirect_base` plus `config.auth.live_view_external_base_url_fallback` — copied one-shot **at lifespan** (`daemon/api.py:4015-4018`, logged `:4030-4035`) — must carry the new base, so **a main restart is part of the flip**.

**FAILURE MODE BOUGHT.** A release that documents `view.ensem.dev` while the daemon still mints `www.ensem.dev` can never be silent: the boot log states the effective value and its tier, and the tripwire fires loudly on divergence.

---

## 6. THE GLOBAL OFF + TRUTHFUL HEALTH

**DECISION.** `live_views.enabled=false` (`daemon/config.py:6368-6372`, boot-read) must leave the public surface **dead in both processes** — on the main, the router mount becomes **conditional** (today it is unconditional, `daemon/api.py:8215`, so the paths exist and answer a uniform 404); on the standalone, **nothing of the `/views` family is mounted**. Today the passcode substrate and the interactive service are built only when enabled (`daemon/api.py:2808-2906`), `enabled()` mirrors the flag (`daemon/services/live_views.py:971-972`), the routers collapse to a uniform 404 (`daemon/routers/live_views.py:2371`, `:2553`, `:3168`), `/views/livez` returns that same 404 (`daemon/api.py:8253-8256`), and `view_link` returns "could not build URL" (`daemon/tools/live_views.py:293-295`).

**HEALTH SPEC — the surface tells the truth about what it is doing.** **The rows below are phase-a §5.3's table (the standalone, the authoritative one) and phase-b's B4 (the fenced main) REPRODUCED VERBATIM: EVERY row carries the FIVE base keys `{status, role, enabled, stale, serving}` — `stale` on EVERY state — plus EXACTLY two per-state extras (`reason` on the disabled state, `main_reachable` on the main-unreachable state) and NOTHING ELSE; the fence token `LIVE_VIEWS_PUBLIC_SURFACE_FENCED` is NOT a body key (it rides the WARN log line and the 410 refusal envelope's `reason_token` field). On the MAIN the same states carry `role":"main"` (phase-b B4).**

| State | HTTP | Body |
|---|---|---|
| serving (public role) | 200 | `{"status":"ok","role":"public-surface","enabled":true,"stale":false,"serving":true}` |
| disabled by config | **503** | `{"status":"disabled","reason":"live_views.enabled=false","role":"public-surface","enabled":false,"stale":false,"serving":false}` |
| degraded (cipher or DB absent) | 503 | `{"status":"degraded","role":"public-surface","enabled":true,"stale":false,"serving":false}` |
| stale vs main | 503 | `{"status":"stale-version","role":"public-surface","enabled":true,"stale":true,"serving":false}` — **version fields go to the OPERATOR route, not to the anonymous one** |
| main unreachable | **200** | `{"status":"ok","role":"public-surface","enabled":true,"stale":false,"serving":true,"main_reachable":false}` — it holds its own DB handle |
| DB unreachable | 503 | `{"status":"db-unreachable","role":"public-surface","enabled":true,"stale":false,"serving":false}` |
| **fenced (the main)** | 200 | `{"status":"fenced","role":"main","enabled":true,"stale":false,"serving":false}` — **never "ok"** — the **FIVE base keys, `stale` INCLUDED, the SAME base-key set as the standalone's public body** (phase-a §5.3 · census rev6 §15b · phase-b **B4**, final @ sha `2efcfecbd25c14efcdc71d57746c38d6351c20582e610d77420d42c5daaa57ec`, with **B7** asserting the set key-for-key) — and **the fence token is NOT a body key** (it rides the WARN line and the 410 envelope's `reason_token`) |

**NOT 404 FOR A DISABLED SURFACE.** A 404 is ambiguous for a probe and is the uniform-404 lie the public lane uses to avoid path disclosure; on a health route the truth is the product.

**MINIMUM ANONYMOUS DISCLOSURE = `{status, role, enabled, stale, serving}`.** No version, no mint base, no source tier, no main version, **no root names**. Two concrete corrections: **`/views/livez` today returns `roots`** (`daemon/api.py:8256-8262`) — an enumeration oracle against the uniform-404 posture, and it must be dropped on the public listener; and **`/api/info` is public-tagged** (`daemon/api.py:7170`) — it must not be mounted on the public app. The health route itself must be reachable **without** the passcode (the edge probe needs it, and it is the only way to learn 9850 is bound); `/views/livez` is already public-tagged for exactly that reason (`daemon/api.py:7171`).

**A MISLEADING ABSENT-CONFIG RESOLUTION TO FIX.** With the subsystem disabled, the `view_link` envelope reports the cause as a **missing `SYSTEM_ENCRYPTION_KEY`** (`daemon/tools/live_views.py:293-295`, `:319-324`) — an operator reading a config-off as a secret misconfiguration, and vice versa. The envelope must distinguish `subsystem_disabled` from `cipher_missing`. (House discipline: a reported value must describe the system's actual behaviour.)

---

## 7. THE SECURITY READ

**WHAT THE PUBLIC PROCESS HOLDS (minimum).** The SQLAlchemy engine; `SYSTEM_ENCRYPTION_KEY` (the passcode Fernet cipher — absent ⇒ the cipher is absent ⇒ the lane fails closed, `daemon/api.py:2810-2820`); the DB credential; the passcode tables `live_view_passcodes` / `live_view_passcode_audit` (`daemon/repositories/view_passcodes/models.py:182`, `:370`); the Q&A tables `live_view_interactive_views|questions|answers|commits` (`daemon/repositories/live_view_interactive/models.py:55/:105/:149/:186`); the registered view roots (`designer-artifact`, `planning`, `tmp-images` — `daemon/config.py:6460-6465`; resolution `daemon/services/live_views.py:1099-1100`, `:1141`; tmp-image sidecars `:1229`, `:1262`); and a **single** uvicorn worker process (with N workers the effective rate-limit capacity is N×5).

**WHAT IT MUST NOT HOLD.** **The LLM proxy credential** (`OPENAI_API_KEY` / `BYOK_API_KEY`). The same binary inherits the **whole** `.env` through the exec wrapper, and `/proc/<pid>/environ` is same-user readable. **Mechanism:** the wrapper builds the child environment from an **explicit allow-list** — `SYSTEM_ENCRYPTION_KEY`, the `POSTGRES_*` family, `PATH`/`HOME`/`LANG`, the role marker — and exports nothing else; it scrubs **per variable, by name** (the house rule: `env -u POSTGRES_*` is a silent no-op because bash does not glob env names).
**Is the LLM key needed at boot? No.** `LLMConfig.api_key: str = Field(default="")` (`daemon/config.py:240` class, `:271` field) — no required-ness and no validation error; the manager only passes it as a config value (`daemon/manager.py:918` and peers). The only boot hard-fails are the DB preflight (exit 75/78, `daemon/__main__.py:70-90`) and the auth-config preflight (78). ⇒ the public role boots **without** an LLM key.

**WHAT IT MUST NOT REACH.** The instance/job/agent plane (structurally: no claimer), the LLM credential, the SPA (`daemon/api.py:8266`), the private lane, `/api/resources` (**no per-route scope gate** — grep for `require_`/`auth`/`Depends` in `daemon/routers/resources.py` returns no hits; only the app-wide default-deny tag pass `daemon/api.py:7153-7157`, which is inert when auth is off — the deployed posture is documented as auth-OFF + 0.0.0.0 bind at `daemon/routers/metrics.py:73`), `/api/metrics` (fail-closed 503 `AUTH_NOT_CONFIGURED` only when auth is off, `daemon/routers/metrics.py:139-145`), the metrics listener, tool/agent APIs, and the filesystem outside the registered roots.

**THE AUTH CHAIN ON THE PUBLIC SURFACE (it holds, with two residues).**
1. **Passcode gate** — `daemon/routers/live_views.py:3287`, gates: bucket `:2978-2981`, row `:2983-2986`, locked `:2988-2990`, **origin** `:3005-3007`, constant-time compare `:3030-3033` → grant cookie `:2964`/`:3072` → `_grant_success_response :2763`.
2. **Per-view write token** — `daemon/routers/live_view_interactive.py:559 _authorize`, ordering service→404, token→401, view→404, invalid→401 (no enumeration oracle); view ids are 128-bit random hex (`:568-570`).
3. **Origin veto** — `daemon/routers/live_views.py:1560` (the widely-quoted `:721` is stale); **sole call site is the POST gate #4 at `:3005`**; rules `:1568-1605`: both headers absent ⇒ ALLOW; an Origin present must match a server-derivable trusted host else REJECT; **no derivable anchor ⇒ REJECT (fail-closed)**. A LAN peer can forge both Host and Origin ⇒ this is a browser-CSRF control, not a LAN-attacker control — by design.
4. **Secure context** — `:1653 _is_https_request` with `_is_loopback_https_exempt :1744`, composed `:1790`. **Correction to an earlier brief:** the exemption is **peer-conjuncted** (`peer_is_loopback(scope.client)` AND an exact loopback Host, `:1758-1767`), so a LAN client cannot flip it by forging Host. **Residue 🟡:** `X-Forwarded-Proto` is trusted blindly (`:1663-1669`), so a LAN peer can force the HTTPS branch over plain HTTP and obtain a `Secure` grant cookie. The fast-follow hardening bundle (peer-gate conjunction + XFP proxy anchor) is **not** a precondition of the cut — the passcode, the write token, the uniform 404 and the durable lock are all XFP-independent — but it **should land before the DNS act**, and it can be done without touching fix-lane files (`daemon/routers/live_views.py:1653`/`:1744`, `daemon/auth/cookie.py:375`, plus a config anchor).
5. **CSP / opaque origin** — strict board CSP + `no-store` (`:3224-3250`); `_ASSET_HEADERS` `default-src 'none'` on the mermaid alias (`:2447-2499`); `sandbox allow-scripts` **only** on the reports root ⇒ the page is an **opaque origin** ⇒ its POST is `credentials:'omit'` ⇒ **CORS must stay wildcard** (`daemon/api.py:7640-7646`). Tightening CORS is **not** free hardening: it would break the opaque-origin POST. The passcode and the write token are the controls.
6. **Uniform 404** — `:749` — holds (except the `roots` leak on the health route, §6).
7. **Rate limiter** — verify bucket capacity 5, refill 5/min (`daemon/config.py:6382-6395`; map `:1802`, LRU cap 50 k) keyed at `daemon/routers/live_views.py:1034`; job bucket (10/10) keyed at `daemon/routers/live_view_interactive.py:295`.
8. **Durable lockout is row-scoped** — strikes increment the row's `failed_attempts` and flip the row's `locked` bit (`daemon/services/view_passcode_service.py:819-860`; wrapper `:1358-1382`) ⇒ a shared IP key does **not** create a global lockout; one attacker can lock **one** view, which is the intended control.

**CLIENT IP UNDER CLOUDFLARE — a real, bounded weakness.** The key is the **rightmost** `X-Forwarded-For` entry (`daemon/services/view_passcode_service.py:1806-1866`, `candidates[-1]`) — a deliberate house convention whose docstring states the trust model and that under direct exposure "the bucket is NOT a security control; the durable 10-strike lock remains the authoritative control" (`:1808-1845`, follow-up ticket `:1847-1856`). `CF-Connecting-IP` is read nowhere in `daemon/`. Behind Cloudflare → Envoy → LAN the socket peer is the Envoy node, so the rightmost entry is the **Cloudflare edge IP, not the client** ⇒ every client behind that edge node **shares one bucket key**.
*Consequences:* (a) the verify bucket degenerates to a per-edge-node bucket ⇒ one attacker exhausts it ⇒ **429 for every legitimate customer of that edge node** — a trivial DoS of the passcode **entry** lane, self-healing in ≈1 minute (5/min refill; over-throttle is the documented worst direction); (b) the durable lock is row-scoped ⇒ **no global lockout**; (c) on the LAN-reachable port the key is **attacker-chosen** (XFF is client-supplied) ⇒ the bucket is not a control at all and the throttle is self-evading. 🟡 overall; **no credential bypass**.
*Mitigation, no fix-lane files:* **operator/infra act** — Envoy must **replace** `X-Forwarded-For` with the CF-asserted client IP (`CF-Connecting-IP`) rather than appending the edge IP; and **code** — a trusted-front anchor in `daemon/config.py` (`live_views.trusted_front` + an XFF-topology declaration: "rightmost is client" vs "rightmost is proxy") consumed by the single-homed parser `daemon/services/view_passcode_service.py:1806` and `daemon/routers/live_views.py:1034`, **absent = NEUTRAL = today's behaviour** — exactly the shape the docstring's follow-up ticket already asks for.
*OVERLAP (fix lane, reported not proposed):* `daemon/routers/live_view_interactive.py:295` must switch to the shared resolver (it already imports `_rightmost_xff_ip` at `:311`) — a one-call change **in the fix lane's file**.

**BLAST RADIUS — stated as a bound, not a slogan.**
**Two reachable sets:** (i) everything on the private/cluster LAN that can route to `192.168.1.151` — the Envoy node `192.168.1.103` and every other peer; (ii) the public internet, **bounded by the Cloudflare hostname set** (a public client reaches the origin only for a hostname Cloudflare actually serves; `view.ensem.dev` → `172.67.141.214` / `104.21.27.81`, and `www.ensem.dev` is NXDOMAIN publicly).
**The port's protection is the ENVOY VHOST + the passcode gate + the per-view write token — NOT loopback.** The LAN set reaches 9850 directly, **bypassing Cloudflare and its XFF**; that is why the §7 client-IP item matters and why the ufw allow-rule must be scoped to the Envoy source range.
**An attacker who reaches 9850 CAN:** enumerate `/views/public/*` paths (the uniform 404 limits it; `/views/livez` currently leaks root names — §6), attempt passcode guessing (bucket + row-scoped durable lock), steal or replay a grant cookie (the blind XFP trust lets a LAN peer force the HTTPS branch — 🟡), POST the Q&A lane **if it holds a valid per-view write token**, and force the shared-bucket throttle. **CANNOT** (minimal route set + role-scoped lifespan + scrubbed env): reach the instance/job/agent plane, the LLM credential, the SPA, the private lane, `/api/resources`, `/api/metrics`, or the filesystem outside the registered roots.
**What the second port means for the main:** the split makes the public surface **separable** — it does **not** harden the main, which still holds the agent plane, the LLM key and the full DB credential. The win is **segregation**.

---

## 8. STARGATE COMPATIBILITY (ENSEMBLE-26 — a later relay; not designed here)

**COMPATIBLE — no rework — in both the private-LAN world (today) and the internet-scoped world (after the DNS act).**
**The internal interface this design exposes** is *a listener speaking the public routes under `/views/public/**`, with the daemon-side passcode gate, the origin veto, the forwarded-header semantics, and a reduced health route.* A relay can front that listener without touching the daemon, because the gate, the veto and the XFF keying already assume a trusted-proxy front.
**What a relay would change:** the **bind** (LAN IP → loopback or a unix socket) and possibly the **CORS allow-list** — both configuration, not code.
**What a relay MUST preserve (the compatibility conditions):**
1. the **forwarded-header semantics** — the XFF topology (rightmost-is-client vs rightmost-is-proxy, §7) and the Host/Origin anchor set — otherwise the client-IP keying and the origin veto change meaning;
2. **no interposed auth proxy on the public lane** — the passcode gate is the gate; a proxy would recreate exactly the defect the public tag-pass exists to prevent;
3. the **opaque-origin POST posture** — no header rewriting that breaks `credentials:'omit'` + wildcard CORS;
4. the **write-token** header/body forwarded unchanged.
**Stated plainly:** the design does not foreclose the Stargate relay, and the relay does not require rework of this release. The one thing that would need a change is the **trusted-front declaration**, because the relay becomes a second hop in the forwarded chain — which is precisely what the `live_views.trusted_front` anchor is for.

---

## 9. TRADE-OFF MATRIX (5 axes)

| Approach | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A — same frozen binary, role-scoped minimal lifespan** | Med — new role marker, a slim app factory, a config overlay, a fence, a unit | Med — one public process; the lane is low-traffic, so no horizontal story is needed | **High** — one artifact, one version, one promote, one rollback | Med — holds the main's DB credential + `SYSTEM_ENCRYPTION_KEY`; loads the whole binary; mitigated by the env allow-list, the role-scoped lifespan and the minimal route set | Med — one unit, one port, two guard-table rows; RSS estimate 0.7–0.85 GiB (to be measured) | **RECOMMENDED** |
| **A2 — same process, second in-process listener** | Low | Low | High | **High** — no isolation: a public-surface RCE reaches the main's agent state, credentials, engine pool and job queue; one failure domain | Low | Rejected — it does not deliver the Emperor's "own process" |
| **B — separate minimal service** | High — new spec, new unit, own config schema, enqueue bridge, own provenance and rollback | Med | **Low** — two artifacts to promote and roll back together; a permanent skew window | Med-High — the enqueue bridge is a new failure mode; the credential advantage is real only after a config split | High — a second 85 MB onefile, second pipeline legs, second unit, second guard rows | Not now — revisit after `daemon.config` is split and a job-enqueue seam exists |

**Winner: A**, decided on **Maintainability** (one artifact, one version, one promote) and **Cost**, with **Risk** the one axis where B has a genuine but currently unrealisable advantage (a reduced DB role).

---

## 10. EDGE-ROUTE REQUIREMENTS (D6 — requirements only; the artifact belongs to the `data-center-scripts` lane)

**My lane does not produce the route.** The route's source of truth is the GitOps project `data-center-scripts` (ensemble project `d5ef370a-d517-476e-9cbd-ce59b7229e8c`); a dedicated lane there owns the commit. This section states what that commit must satisfy.

**Must be satisfied.**
- **Hostname:** `view.ensem.dev`. **Backend:** `192.168.1.151:9850` — **not** `ensemble-live:9797`. **parentRef/listener:** the same HTTPS listener/Gateway that terminates `*.ensem.dev`, so the wildcard certificate and SNI apply.
- **Rule shape:** exact **host** match (`host=view.ensem.dev`) plus `PathPrefix /` → the 9850 backend; **timeout ≥ 30 m** (match today's catch-all; Q&A sessions are long); **no oauth2-proxy sidecar** on the public lane.
- **The `www` catch-all must stop forwarding `/views/public/*` to the main port.** RE2 has no negative lookahead, so "everything except" is not expressible: the cut is a **more-specific rule ordered ahead of the catch-all**, on the live object `ensemble/ensemble-ensem-dev-route`. (A separate `view.ensem.dev` HTTPRoute does **not** remove the `/views/public/*` path from the `www` vhost.)
- **DNS and TLS are already done** — no certificate step: `view.ensem.dev` resolves publicly to Cloudflare (`172.67.141.214` / `104.21.27.81`) and privately to `10.44.0.1`; the wildcard `*.ensem.dev` certificate already covers the name on both paths.

**Security invariants the route change must not break.**
1. the daemon's CSP `sandbox allow-scripts` on the reports root and the strict board CSP (`daemon/routers/live_views.py:3224-3250`, `:2447-2499`) — the edge must not rewrite or strip CSP;
2. the opaque-origin `credentials:'omit'` POST posture ⇒ CORS stays wildcard (`daemon/api.py:7640-7646`);
3. the passcode gate and its row-scoped durable lock;
4. the per-view write token;
5. the `/views/public` namespace boundary — the route must not expose `/api/**` or the SPA, and **the standalone's own route set is the boundary**, not the route;
6. no auth proxy on the public lane;
7. the daemon-side fence standing alone (§2) — the route is not the security boundary.

**Operational (not invariant):** timeouts, weights, retries, probe path and period, header-propagation order, and the XFF/XFP trust declaration.

**FINDING FOR THE OWNING LANE.** `public-path-scope.txt` in this directory — the census lane's verbatim-relay artifact for the edge lane — currently heads **`view.ensem.dev -> 192.168.1.151:9797`**, i.e. it names the **main** port, not 9850. Used as-is it would route the public hostname to the main daemon — the exact outcome this design exists to prevent. That file belongs to the census/edge lane; I have not modified it.

---

## 11. ORDERING GATE (two actors; a GitOps push IS the production act)

| # | Actor | Action | Gate |
|---|---|---|---|
| 1 | this lane | release staged with the split (fence, role, slim app, unit artifact) | — |
| 2 | operator | promote the release; the main restarts, the views unit follows via `PartOf` + `.wants`; the base flip lands in the same ceremony (`external_base_url` → `https://view.ensem.dev`) | promote complete **and** the boot log shows `source=…` with the new base |
| 3 | operator | **verify 9850 answers from the edge path** (the second hand-back leg must probe `192.168.1.151:9850`, not `localhost`) | a real `GET /views/livez` → 200 `serving` from the LAN address |
| 4 | `data-center-scripts` lane | **push** the route commit | only after 2 **and** 3 |
| 5 | Emperor/infra | the public-DNS / public-audience act | separate act; the `www` vhost question below |

**Failure mode if the order is broken.** Pushing the route **before** 9850 answers is harmless only if it adds *only* the `view.ensem.dev` route (that hostname 404s today — the measured state). Pushing the **`www` `/views/public/*` drop in the same commit** while 9850 is unbound takes the public surface down on **both paths simultaneously** — the catch-all no longer serves `/views/public/*` and the new hostname has no listener. That is precisely the "privatize before the split lands" failure this release exists to prevent. **The ceremony packet must reference the route commit sha once it exists.**

---

## 12. RISKS (severity order)

🔴 **The public process must not boot the full lifespan.** A full lifespan wires `setup_worker_pool` (`daemon/api.py:1331`), `JobQueueMgmtService` (`:986`), `JobQueueService` (`:2011`) and `JobProcessor` (`:3651`) against the same Postgres ⇒ the public surface would **claim and execute agent jobs with the daemon's LLM credentials**. Structural mitigation: the role-scoped lifespan + the enqueue-only seam (§3). Not optional.
🔴 **Config shadowing.** yaml beats env (`daemon/config.py:10713-10725`, `:10734-10737`) ⇒ `DAEMON_PORT` in a unit is silently ignored; the role overlay is the only env-independent way to move the port and the base (§5).
🔴 **Fleet RAM admission.** The daemon's RAM guard refused a shell lane fleet-wide this session (`budget-reservation-saturated`, fleet remaining ≈ 41 MB). A second long-lived daemon may be **refused admission** unless the views unit is **pre-registered as its own lane/reservation** in the fleet ledger.
🟡 **Promote-stop coupling.** `scripts/stop-ensemble.sh` matches the binary path/install dir (`:480-481`, `:521`, `:840-870`) and TERMs it as OWNED ⇒ a standalone on the same release path dies on a promote stop regardless of its unit (§4).
🟡 **Promote-journal coupling.** `reclaim_stale_txn` (`daemon/services/upgrade_journal_sweep.py:3591`) from a second process can reclaim a live promote txn (§3).
🟡 **Hand-back probe blind to a LAN-bound unit.** The existing verifier probes `localhost` (`lib.sh:6343`, `:6508`, `:6623`) ⇒ the views unit is invisible to it ⇒ the second verification leg is mandatory (§4).
🟡 **`/views/livez` discloses `roots` anonymously** (`daemon/api.py:8256-8262`) on a listener about to be internet-reachable ⇒ drop it on the public listener (§6).
🟡 **XFP is trusted blindly** (`daemon/routers/live_views.py:1663-1669`) ⇒ a LAN peer can force the HTTPS branch and obtain a `Secure` grant cookie. Pre-existing, but the split makes the surface newly internet-reachable ⇒ the fast-follow hardening bundle should land before the DNS act (§7).
🟡 **The per-IP verify bucket degenerates to a per-edge-node key behind Cloudflare** ⇒ a trivial throttle-DoS of the passcode entry lane (no credential bypass, no global lockout) (§7).
🟡 **`/api/resources` has no per-route scope gate** and the default-deny tagging is inert when auth is off ⇒ any `/api` mount on the public listener is a hole; the minimal route set excludes it (§7).
🟡 **A half-applied base flip mints dead or wrong-host links** — with the yaml still pinning `www.ensem.dev`, every link after the cut is a well-formed 410 (§5).
🟢 **The disabled-surface envelope misreports the cause** as a missing `SYSTEM_ENCRYPTION_KEY` (`daemon/tools/live_views.py:293-295`, `:319-324`) ⇒ operators read a config-off as a secret misconfiguration (§6).
🟢 **The standalone's RSS is unmeasured** ⇒ `MemoryHigh`/`MemoryMax` are set from the full-lifespan estimate; measure and tighten at the first boot (§4).

---

## 13. UNVERIFIED (carried, not assumed)

1. **XFF append-vs-overwrite topology** at the edge (does Envoy append the Cloudflare edge IP, or replace the chain with the CF-asserted client IP?) ⇒ decides whether the §7 mitigation is an edge act or a code change. The repo's own pointer is the ceremony drill in `docs/runbooks/live-view-passcode-deployment.md` §3.4-X (referenced at `daemon/services/view_passcode_service.py:1836-1843`) — "pin at ceremony, don't assume".
2. **Whether the Envoy's public path also serves the `www.ensem.dev` vhost.** The name is private-only (NXDOMAIN at 1.1.1.1 and 8.8.8.8), but a vhost reachable by IP+SNI would still be reachable by anyone who knows the address. **Branch (i)** — not publicly reachable ⇒ "privatise www" is **already true** and the Emperor's remaining edge list is the route alone. **Branch (ii)** — publicly reachable by IP+SNI ⇒ privatisation stays on his list and the edge cut must also cover that vhost. This recommendation holds under both; only the Emperor's list changes.
3. **The standalone's RSS** under the slim lifespan (memory limits are sized from the full-lifespan estimate).
4. **Whether an argv[0]/path rename is safe under the PyInstaller bootloader** (the stop-path hazard mitigation).
5. **Whether a hand-named unit is acceptable to the promote pipeline** — `adopt-unit.sh:36-47` derives the main's name from the install-dir basename; the views unit is hand-installed and rides `PartOf` + `.wants`.
6. **Which `JobQueueService` setters the enqueue-only path strictly needs** (`daemon/api.py:2017-2046` sets event loop, config, watcher repo, stored-watch repo, dispatch bus, work resolver, retry engine).
7. **Whether `LLMConfig` requires a key anywhere beyond the default** (the boot path does not; the worker's grep over `manager.py`/`__main__.py`/`api.py` found no missing-key preflight).
8. **The exact `PartOf`/`Wants` propagation behaviour** on the host's systemd version (documented systemd semantics; not exercised here).
9. **The token entropy of the per-view write token** — the fix lane's service owns it (view ids are 128-bit hex, `daemon/routers/live_view_interactive.py:568-570`).

---

## 14. FILE OWNERSHIP AND OVERLAPS

**This lane's files (the split):** `daemon/services/standalone_mode.py` (NEW — role resolver, fence predicate, refusal token, mint-base tripwire, trusted-front/XFF topology resolver); `daemon/routers/live_views_fenced.py` (NEW — the refusal router); `daemon/api.py` (conditional includes at `:8194`/`:8215`, the refusal include before both and before the SPA catch-all `:8266`, the reduced `/views/livez` disclosure `:8253-8262`, the boot tripwire log, the extracted `_mount_live_views_surface(app, config)` seam, the conditional mount under `live_views.enabled`); `daemon/config.py` (`live_views.standalone.*`, the trusted-front anchor, the documented post-merge role tier); `daemon/routers/live_views.py` (the public/private builder split; the XFP trusted-proxy anchor); `daemon/services/view_passcode_service.py` (trusted-front-aware client-IP resolution); `daemon/services/live_views.py` (the public app's service construction); `daemon/tools/_systemctl_guard.py` (the new unit name + port 9850); the unit artifact + exec wrapper (infra lane); `tests/unit/test_standalone_mode_fence.py`, `tests/unit/test_standalone_mode_mint_base.py` (NEW).

**NOT touched by this lane:** `daemon/routers/live_view_interactive.py`, `daemon/services/live_view_qa_render.py`, any template — the fix lane owns them.
**OVERLAP reported, not proposed:** `daemon/routers/live_view_interactive.py:295` (the job-bucket client-IP key) must move to the shared trusted-front resolver; it already imports `_rightmost_xff_ip` at `:311`, so it is a one-call change **in the fix lane's file**. The fix lane's transport work (the opaque-origin CORS defect) must land on the tip **before** our cut — the split must not ship a public surface whose write path is broken. The D7 proof is **browser-real** (a real browser against the real service on the new port); the fix lane's harness is reused, not duplicated.

---

## 15. PRECONDITIONS OF THE CUT

1. the fix lane's transport-layer work is on the tip and included in the release;
2. the base flip (`external_base_url` → `https://view.ensem.dev`) lands in the same ceremony as the promote, and the boot log shows the effective value and its tier;
3. the `www` vhost question (UNVERIFIED 2) is answered — it changes the Emperor's edge list, not this design;
4. a **privileged ufw allow-rule** for `192.168.1.151:9850` scoped to the Envoy/cluster source range (operator act, UNVERIFIED);
5. the views unit is **pre-registered** in the fleet RAM reservation ledger (the fleet budget is currently saturated);
6. the promote pipeline gains **THREE legs** — the preflight (`.wants` symlink), the second hand-back leg (LAN-IP probe), **and THE THIRD ARM: stop the views unit BEFORE the promote's PID sweep** (`PartOf=` alone does NOT protect it — `plan.md:66`, proofs §A.7);
7. the guard tables list `ensemble-views.service` and `9850`;
8. the edge route commit is prepared but **not pushed** until the release is promoted and 9850 answers.

---

## 16. NAMED ACTS FOR THE EMPEROR / OPERATOR (not assumptions)

1. **ufw allow-rule** for the new inbound port, scoped to the Envoy/cluster source range — privileged, unreadable rule set, UNVERIFIED.
2. **The `www` vhost visibility question** (UNVERIFIED 2) — if the vhost is publicly reachable by IP+SNI, privatisation stays on the list and the edge cut must cover it too.
3. **The public-DNS / public-audience act** — separate from the release; until it lands, "public" means "reachable by the edge" (a private-LAN/VPN audience today).
4. **The XFF topology pin at the edge** (UNVERIFIED 1) — Envoy must present the client IP as the rightmost entry, or the per-IP bucket stays degenerate.
5. **The fleet RAM reservation** for the second long-lived process.
6. **The promote-pipeline additions — THREE legs** (preflight + second hand-back leg + **THE THIRD ARM: stop the views unit BEFORE the promote's PID sweep** — `PartOf=` alone does NOT protect it; `plan.md:66`, proofs §A.7) and the decision on the second process's binary path / argv[0].

---

## 17. WHAT I WAIT FOR

The recommendation is complete and decided. Two things are outstanding and neither changes the mechanism:
- the **edge-lane artifact correction** (`public-path-scope.txt` names 9797, not 9850) — owned by the census/edge lane, not by me;
- the **UNVERIFIED edge facts** (2 and 1 above), which change the Emperor's edge list and the XFF mitigation, not this design.
---

## 18. THE THREE-SHAPE EXPOSURE-CLOSURE DECISION RECORD — the main app's public exposure after the split

**WHAT THIS SECTION IS.** The decision record for `private_shape_decision` — the exposure choice for the **MAIN** app once the split lands. It was carried by **NO artifact**: proofs-and-release.md §3.1 records it as "**NOT CARRIED, AND NOT IN THE PLAN, THE CENSUS OR THE ARCHITECTURE FILE EITHER — MISSING FROM ALL FOUR**", with only fragments surviving (§13 item 2 and §16 act 2 of this file, plus `phase-a-standalone-role.md:925` — "closing it on the main is the privatisation's job, not this release's"). **This section PRESENTS the choice; it does not make it** (§18.5). It does not change the mechanism: **§1–§17 stand as written.** It is ADDITIVE to §17's list of outstanding items — the shape choice is a **third** outstanding item, and it is a **reserved decision**, not an unverified fact.

**CONSOLIDATION BY REFERENCE — NOTHING IS DELETED.** The two fragments stay in place and are carried here, not replaced: **§13 item 2** (the `www` vhost visibility question — now **ANSWERED**, §18.4) and **§16 act 2** (the same question as a named act for the Emperor — now carried as §18.5 items (e)/(f)). This section adds what they never carried: the three **exposure-closure** shapes, the ordering, the current-state statement, and the verification legs.

**THE AXIS, DEFINED ONCE. THE OTHER AXIS, NAMED ONCE.** Every letter in this section is an **EXPOSURE-CLOSURE SHAPE** — a way to close the main app's public exposure — and **no letter appears here without that axis**.
**THE CEREMONY PACKET'S D-13 "(A)/(B)" IS THE HOSTNAME-POINTING AXIS AND IS NOT THIS ONE** (D-13 asks where a public hostname **POINTS** — the standalone vs the main port). The packet's owner carries the same qualification on their side (§18.8); **the two axes are never merged in either file**.

### 18.1 THE THREE EXPOSURE-CLOSURE SHAPES

**THE THREE EXPOSURE-CLOSURE SHAPES, EACH NAMED WITH ITS AXIS:** **exposure-closure shape A** — narrow the www route (+ its 301) · **exposure-closure shape B** — Cloudflare-only firewall · **exposure-closure shape C** — both (shape A + shape B).

| | **EXPOSURE-CLOSURE SHAPE A — NARROW THE WWW ROUTE (+ its 301)** | **EXPOSURE-CLOSURE SHAPE B — CLOUDFLARE-ONLY FIREWALL** | **EXPOSURE-CLOSURE SHAPE C — BOTH (SHAPE A + SHAPE B)** |
|---|---|---|---|
| **What it changes** | Keeps the `www.ensem.dev` **name** resolving, but removes it from the **PUBLIC listener's ROUTES**: the HTTPRoute `ensemble/ensemble-ensem-dev-route` (ns `ensemble`; `hostnames: ["www.ensem.dev"]`; parentRef `envoy-gateway`/`gateway` sectionName `https-gateway-ensem-dev`) — deleted from the listener or **re-parented** to a private one — **together with** its companion **301** route `ensemble/ensemble-ensem-dev-route-redirect-to-https` (same hostname, `http-gateway-ensem-dev`, `RequestRedirect` scheme https, 301). *(edge repo `infranstructure/k8s/ensemble/httproute.yaml`)* | Changes **nothing at the origin**: the origin's routes, the wildcard listener and the `*.ensem.dev` certificate stay as they are. The **perimeter** admits only Cloudflare's published egress ranges to the origin's `:80`/`:443`, so **only Cloudflare's edges can reach the origin at all**. | **Both**, in the order **shape A → shape B** (§18.3). |
| **What it leaves exposed** | The **perimeter is unchanged** (the WAN/pfSense source rule stays as it is — the open operator question, proofs §C.4); every **other** name on the shared wildcard listener is untouched (llm / door / public / 9router / plane / mcp — edge manifest `view-ensem-dev-httproute.yaml:3-6`); the main app stays reachable from **INSIDE** by its LAN/VPN path (MEASURED: `10.44.0.1:443` answers www today — §18.4). The www name still **resolves** and still **terminates TLS** (wildcard cert) — it answers the origin's **bare 404** instead of the app. | The **ORIGIN's routes stay intact** ⇒ the main still answers `www.ensem.dev` **by IP+SNI** to any source that can reach the origin — every LAN/VPN peer, and any perimeter-admitted source. shape B closes the **INTERNET** path and leaves the **INTERNAL** path fully open: a **perimeter** control, not an **origin** control. | Neither the **origin** (shape A) nor the **perimeter** (shape B) stays open to the www vhost. The main's **internal** reachability remains — that **is** private access, by design. |
| **Blast radius** | Every consumer of `www.ensem.dev` that reaches the **ORIGIN by name** loses the app — public **and** internal alike (a **404**, not a connection failure; the wildcard cert still terminates). Named dependency at risk: the **OAuth2 callback is pinned to the www name** — `--redirect-url=https://www.ensem.dev/oauth2/callback` (edge repo `oauth2-proxy.yaml:37`) — while the live www route does **not** front that proxy (`httproute.yaml:1-19`) ⇒ a **LATENT** dependency that shape A turns live-negative. The public surface at `view.ensem.dev` is **unaffected** (its own route object). | Every consumer that reaches the origin **DIRECTLY** is cut at the perimeter — **including any public name whose Cloudflare record is DNS-only rather than proxied**. ⚠️ **NAMED, UNVERIFIED HAZARD:** the zone's per-record proxy state is a **DASHBOARD** fact (the same class as the SSL MODE — proofs item 13); a DNS-only record's traffic goes straight to the origin and shape B would block it. The rule may be written **only** after every public name's proxy state is read. | The **union** of shape A and shape B — plus whatever shape B's DNS-only hazard carries. |
| **Reversibility** | **HIGH**, but the rollback must be **AUTHORED, not reverted**: the pre-split shape (catch-all `/` → `ensemble-live:9797`, **no** `/views/public` rule) is **not** what `git revert 6cfddf6` restores — that restores the `/views/public` → 9850 re-point **on top of** the catch-all. A rollback commit is needed. The manifest itself is declarative. | **MEDIUM-HIGH** — one dashboard place, one rule set; but it is state that lives **outside any repo** (the zone is manual, §18.6(a)) and **drifts silently** as Cloudflare's published ranges change. | Both of the above. |
| **Operator acts it requires** | **1** edge-lane commit + **1** `kubectl apply` on the shared cluster (the edge lane's **PUSH** is gated on the Emperor's credential ruling — proofs §C.2 **G1**; the **APPLY** is gated on the release binding `192.168.1.151:9850` — **G3**). The **listener-narrowing** variant is **not** a single-lane act (the shared `*.ensem.dev` listener also carries llm/door/public/9router/plane/mcp) ⇒ **listener narrowing is DEFENCE IN DEPTH, not the minimum act**. **+ CONDITIONAL — the OAuth2 callback:** VERIFY first whether the OAuth2 callback flow is live on the www name today (§18.7 item 5 — **it stays UNVERIFIED until probed**); **if it is live, REPOINT IT BEFORE the route narrowing** (`oauth2-proxy.yaml:37`). **+ the load-bearing SEQUENCING precondition:** `view.ensem.dev` must be **applied and answering first** (§18.3) — otherwise the public surface is unreachable at **both** names. **+ the perimeter premise:** the pfSense WAN source rule is an **OPERATOR FACT TO BE SUPPLIED** (§18.5(f)), never a lane's. | A **Cloudflare dashboard / perimeter** change (source-range rules for the origin's `:80`/`:443`) — an **Emperor/infra** act, never a lane's. The **pfSense WAN source rule** (§18.5(f)) is the **operator-supplied premise** shape B rests on. Plus a **public-vantage** verification run. | shape A's acts **plus** shape B's act. |
| **How it is VERIFIED after the act** | 4 legs — §18.1.1. | 3 legs — §18.1.2. | shape A's legs **and** shape B's leg. |

#### 18.1.1 EXPOSURE-CLOSURE SHAPE A — THE FOUR VERIFICATION LEGS (in order)

1. **THE MAIN IS GONE BY NAME:** `--resolve www.ensem.dev:443:10.44.0.1 https://www.ensem.dev/livez` ⇒ **404** (it is **200** today, §18.4). A 200 here means the narrowing did not take.
2. **THE INVARIANT (the negative control — the cheapest read of "did the narrowing take?"):** `--resolve <nonsense>.ensem.dev:443:<listener>` must return **404 — never 200 and never 302**. It is the negative control for the whole claim: the listener's hostname is a **wildcard** and does **not** discriminate at the TLS/SNI layer (edge manifest `:10-13`), so a name that **no route claims** must fall through to the origin's bare 404. **Baseline measured today: 404** (§18.4) ⇒ **if it ever answers 200 or 302, a catch-all or the 301 route has survived the narrowing.** The technique is the edge repo's own (`curl --resolve public.ensem.dev:443:10.44.0.1 …` — `public-artifacts/README.md:48-52`).
3. **THE 301 COMPANION IS GONE:** `curl --resolve www.ensem.dev:80:10.44.0.1 http://www.ensem.dev/` ⇒ **404, not 301** (it is **301 → https://www.ensem.dev/** today, §18.4). A 301 here means the companion route survived — the name still answers on the HTTP listener.
4. **ANTI-REGRESSION — THE PUBLIC SURFACE MUST SURVIVE:** `--resolve view.ensem.dev:443:10.44.0.1 https://view.ensem.dev/views/public/board/index.html` ⇒ the public surface still answers (it is **404** today because the route is committed-but-not-applied — §18.6(b)). A 404 **here** after shape A broke the public surface: the www route's `/views/public` re-point (`6cfddf6`) dies with the route it lives in.

#### 18.1.2 EXPOSURE-CLOSURE SHAPE B — THE THREE VERIFICATION LEGS

1. **FROM A PUBLIC VANTAGE (not the LAN):** a direct-to-origin request for the www name must **fail** — timeout / connection refused / perimeter block. **The LAN vantage cannot prove shape B** — it is inside the perimeter, where shape B changes nothing; a LAN probe of a blocked path still succeeds.
2. **THE PUBLIC SURFACE MUST SURVIVE SHAPE B:** the same public vantage must still reach `view.ensem.dev` and get the public surface ⇒ shape B must not cut the view lane's ingress.
3. **THE DNS-ONLY HAZARD MUST BE CLOSED:** every public name in the zone (llm / door / public / 9router / plane / mcp / view) must be read from the dashboard for its proxy state **before** the rule is written, and each DNS-only name must be shown to survive shape B (or to not need the origin). **UNVERIFIED here** — a dashboard fact (proofs item 13).

### 18.2 THE PREMISE ALL THREE EXPOSURE-CLOSURE SHAPES STAND ON

**THE CHAIN (as measured, 2026-12-12):** public client → **Cloudflare DNS** → **WAN** → **pfSense NAT** → **Envoy LB VIP `10.44.0.1:80/443`** → the **wildcard `*.ensem.dev` listener** (`envoy-gateway`/`gateway`, sectionName `https-gateway-ensem-dev`, cert `ensem-dev-cert`, SAN `*.ensem.dev`). `10.44.0.1` is the **VPN ingress VIP** (cilium lb-ipam on envoy-gateway) — edge repo `infranstructure/k8s/public-artifacts/README.md:42-46`; the listener/cert/wildcard shape — `view-ensem-dev-httproute.yaml:1-8`.

**⇒ A HOSTNAME RULE ALONE CANNOT ACHIEVE PRIVATE-ONLY ACCESS.** The listener's hostname is a **wildcard** and does **not** discriminate at the TLS/SNI layer (edge manifest `:10-13`): **every** ensem.dev name terminates TLS on the public edge, and **the HTTPRoute hostname match is the only thing that selects a backend**. So the exposure decision is about **ROUTES** (shape A) and **PERIMETER** (shape B) — never about the name. This is the same fact the packet carries at proofs §C.3 (iv): "A client that **names the host itself is NOT stopped by DNS** — it reaches the origin by IP+SNI."

**THE pfSense LEG IS NAMED, NOT MEASURED.** Whether a **non-Cloudflare external source** is admitted to the origin on WAN `:80`/`:443` is the operator/Emperor question (proofs §C.4) and was **not** measured from this seat (§18.7). The claims below are stated **at the origin**; the perimeter half of the exposure is carried as the operator's question.

### 18.3 ORDERING RECOMMENDATION — EXPOSURE-CLOSURE SHAPE A FIRST, THEN SHAPE B ⇒ SHAPE C

**RECOMMENDATION: TAKE EXPOSURE-CLOSURE SHAPE A FIRST. THE END STATE IS EXPOSURE-CLOSURE SHAPE C (SHAPE A, THEN SHAPE B).** Never shape B before shape A.

**WHY SHAPE A GOES FIRST.**
1. **It is the MINIMUM ACT.** shape A = one edge commit + one apply on the **same two objects** this release's edge lane already touches (`ensemble-ensem-dev-route` and its 301 companion). shape B = one dashboard act **plus** the maintenance of a rule set that lives outside every repo (§18.1, row 4). "Defence in depth versus the number of production acts" resolves in shape A's favour on **acts** (1 vs 2 + maintenance).
2. **It closes the exposure at the ORIGIN, so it does not inherit the perimeter's error budget.** shape A's correctness is a **declarative route table** — auditable, reviewable in a diff, verifiable by a named probe. shape B's correctness is a **perimeter rule set** that drifts (Cloudflare's ranges change; the zone is manual) and whose failure mode is **silent**.
3. **Its verification is deterministic and cheap** (§18.1.1: four probes, one of them the standing invariant); **shape B's verification needs a public vantage** and cannot be done from the LAN at all (§18.1.2 leg 1).
4. **The daemon-side half of the same cut is already in this release** (§2's fence: the public surface is off the main's route table). **Shape A is the edge-side half of that same cut** — taking it closes the pair, and it is the shape the release's own ordering already assumes (proofs §C.2 G1–G4).

**THE TRADE-OFF, STATED PLAINLY.** **Shape A buys ORIGIN-SIDE closure with ONE production act, and leaves the perimeter open** (the WAN still terminates TLS for every ensem.dev name; the origin's other vhosts stay reachable by name; the perimeter's source rule stays as it is). **Shape B buys PERIMETER closure with ONE dashboard act, and leaves the ORIGIN's routes intact** — so everything inside the perimeter (LAN/VPN peers) still reaches the main app by name, and the rule set is state that can drift out of the repo. **Neither alone is defence in depth; shape C is.** The recommendation is therefore the **sequence**: take the **cheap, deterministic, repo-visible** act first (shape A), then the **perimeter** act (shape B), and stop at shape C.

**THE ORDERING CONSTRAINT INSIDE SHAPE A — SHAPE A MUST NOT PRECEDE THE VIEW ROUTE.** The www route must **not** be narrowed **before** the dedicated `view.ensem.dev` route is applied and answering; otherwise the public surface is unreachable at **both** names (the www re-point `6cfddf6` dies with the route it is committed in, and the view route `e2715e7` is not yet applied). That is the same "apply-before-cut" failure the release exists to prevent (proofs §C.2 **G3**; edge manifest `endpoint-views.yaml:16-18`: "This endpoint must not be applied before the daemon release that binds `192.168.1.151:9850` — until then `/views/public` resolves to a dead endpoint and Envoy answers **503**"). **⇒ shape A's slot is after G3, and shape A's own apply is the act that privatises the main.**

**THE NUMBER OF PRODUCTION ACTS, COUNTED.** **Shape A** = 1 edge commit + 1 apply (+ the Emperor's credential ruling for the push — G1). **Shape B** = 1 perimeter/dashboard act + its ongoing rule-set maintenance (+ the DNS-only hazard check, §18.1.2 leg 3). **Shape C** = shape A + shape B = 2 production acts + 1 dashboard act.

### 18.4 THE CURRENT STATE — MEASURED 2026-12-12 (and what the packet needs verbatim in substance)

**THE MEASUREMENT TABLE.** Vantage: **this seat** (the ensemble-src VM, `192.168.1.151`) → the origin's **VPN ingress VIP** `10.44.0.1:443`/`:80`, i.e. **INSIDE** the perimeter; `--resolve` supplies the name (the edge repo's own documented technique — `public-artifacts/README.md:48-52`).

| Probe (2026-12-12, this seat) | Result | What it establishes |
|---|---|---|
| `https://www.ensem.dev/livez` (IP+SNI → `10.44.0.1:443`) | **200** | **the MAIN answers `www.ensem.dev` by IP+SNI today** |
| `https://www.ensem.dev/api/v1/instances` (same) | **302 → `https://www.ensem.dev/api/auth/login?return_to=/api/v1/instances`** | the main's **API** is reachable by name and its auth redirect is live |
| `https://nonsense.ensem.dev/` **and** `https://nonsense.ensem.dev/livez` (IP+SNI) | **404** | the route table is **NAME-SCOPED** — the wildcard listener does **not** catch-all (this is §18.1.1 leg 2's **baseline**) |
| `http://www.ensem.dev/` (IP, `:80`) | **301 → `https://www.ensem.dev/`** | the **companion 301 route is LIVE** today |
| `https://view.ensem.dev/livez` **and** `https://view.ensem.dev/views/public/board/index.html` | **404** | the view route is **COMMITTED but NOT APPLIED** (§18.6(b)) |
| `dig +short www.ensem.dev @1.1.1.1` **and** `@8.8.8.8` | **no answer (NXDOMAIN)** | the www **NAME is private** |
| `dig +short view.ensem.dev @1.1.1.1` / `@8.8.8.8` | **`172.67.141.214` / `104.21.27.81`** | the view **NAME resolves publicly** (to Cloudflare) today |
| `getent hosts www.ensem.dev` (private resolver) | **`10.44.0.1`** | the name resolves **inside** |

**THE STATEMENT THE PACKET NEEDS.** **The main app answers by IP+SNI today ⇒ the current state does NOT meet the goal of private access only.** The **www NAME is private** (NXDOMAIN at 1.1.1.1 and 8.8.8.8) while the **SERVICE is reachable by IP+SNI** ⇒ **"privatise-www is already true" is a COUNTERFACTUAL, never a finding.** It is true only **if** the origin did not serve the www vhost by name — which is **not** the case: **branch (ii)** of §13 item 2 holds, **MEASURED**.

**WHAT §13 ITEM 2 IS NOW.** §13 item 2 asks whether the Envoy's public path also serves the `www.ensem.dev` vhost. **ANSWERED: it does (branch ii)** — the origin answers www by name from any vantage that can reach the origin IP (§18.4's first two rows). **The item stays in place as written**; this section carries the answer by reference.

**WHAT IS *NOT* MEASURED HERE.** The **WAN-perimeter leg** — whether a **non-Cloudflare external source** is admitted to the origin on WAN `:80`/`:443` (pfSense) — is the **named operator/Emperor question** (proofs §C.4) and was **not** measured from this seat: the measurement above reaches the **ORIGIN directly**, so it does not by itself prove that the perimeter admits an internet source. **⇒ every claim in this record is stated AT THE ORIGIN; the perimeter half is carried as the operator's question.** (This also completes what proofs §3.1 left open: `exposure_measured` was "**PARTLY**" carried — the verdict by reference, the vantage detail "NOT CARRIED"; the vantage detail is now carried, with the vantage named.)

### 18.5 WHAT REMAINS THE EMPEROR'S DECISION

| # | the decision | what the record carries into it |
|---|---|---|
| **(a)** | **THE CHOICE ITSELF** — exposure-closure shape A, B or C (§18.1). | The record recommends the **ORDER** (shape A → shape B ⇒ shape C, §18.3) and states the trade-off; it does **not** take the choice. |
| **(b)** | **THE BIND ADDRESS** of the standalone. | `192.168.1.151` recommended; **a public bind is the Emperor's call** (proofs §C.3 (i), D-11). The same question governs whether the **main's own port** can be reached directly from a public source. |
| **(c)** | **THE FLIP MOMENT** of the base-URL. | proofs §C.3 (ii) / §C.2 **G4** — after the edge answers, with a main restart in the same window. |
| **(d)** | **THE ALLOW-LIST SCOPE.** | proofs §C.3 (iii) — the one-line `/views/public` allow-list; the file is **PROVISIONAL** ⇒ re-read at apply. |
| **(e)** | **THE WWW CONSUMERS** — who, if anyone, still reaches `www.ensem.dev` from outside, and what happens to them when it goes private. | proofs §C.3 (iv) + §18.1's blast-radius row: **Shape A (the exposure-closure narrowing) changes the outcome for every consumer that can reach the ORIGIN, not only for public ones** — and the OAuth2 callback pinned to the www name (`oauth2-proxy.yaml:37`) is a named latent dependency. |
| **(f)** | **THE WAN SOURCE-RULE QUESTION** — whether a non-Cloudflare external source is admitted to the origin on WAN `:80`/`:443`. | proofs §C.4 — **name the choice; do not make it.** This is the perimeter half of shape B and **the one leg of the exposure claim that cannot be probed from inside the perimeter** (§18.7 item 1) ⇒ it is an **OPERATOR FACT TO BE SUPPLIED**, never a lane's. |
| **(g)** | **THE RE-PARENT TARGET** if shape A takes the re-parent variant — which listener becomes the www name's home — and whether the main stays reachable **by name** at all from inside. | §18.1, row 1. No re-parent target is proposed here; the record names the decision. |
| **(h)** | **THE PERIMETER RULE'S SCOPE** if shape B is chosen (which ports, which source ranges, and the DNS-only-name hazard). | §18.1.2 leg 3 — a dashboard read of every public name's proxy state before the rule is written. |

### 18.6 TWO FACTS THAT MUST NOT BE RE-DERIVED WRONG

**(a) THE DNS-OWNERSHIP RISK IS CLOSED.** The `data-center-scripts` repo **does not manage the ensem.dev zone**: **no `external-dns`** on the cluster — "DNS: NO external-dns on this cluster. A-record needed (manual, Cloudflare zone): `public.ensem.dev -> 10.44.0.1`" (edge repo `infranstructure/k8s/public-artifacts/httproute.yaml:13-15`) and "No external-dns on this cluster; records are **manual in the Cloudflare zone** for ensem.dev" (`public-artifacts/README.md:42`); **no `cloudflare_record` / `api.cloudflare.com` / `flarectl` resource anywhere** in the repo (repo-wide sweep, 2026-12-12: the only hits are those two prose comments); and **no zone Terraform** (the repo's only `.tf` file is `hetzner/org-daoduc-bluemidi/kube.tf`, which is not a DNS zone). ⇒ **the Emperor's hand-made `view.ensem.dev` record CANNOT be pruned by a sync of that repo.** (Verified at `data-center-scripts` HEAD `6cfddf6`.) **Corollary, stated so the next reader does not "fix" it:** the record is also **not reproducible** by a repo sync — it lives in the **Cloudflare dashboard** only.

**(b) THE ROUTE'S APPLY IS LIVE-ON-APPLY.** `view.ensem.dev` is **already a proxied Cloudflare record whose path reaches Envoy**: the name resolves **publicly to Cloudflare** (`172.67.141.214` / `104.21.27.81` — MEASURED §18.4; architecture §10) and **privately to `10.44.0.1`**, and the shared wildcard `*.ensem.dev` listener + cert already cover the name (edge manifest `:1-8` — **no new Certificate, no new listener, no change to the Gateway**). Meanwhile the route objects are **COMMITTED but NOT APPLIED**: `https://view.ensem.dev/livez` and `https://view.ensem.dev/views/public/board/index.html` both answer **404** today (§18.4), and the edge commits **`e2715e7`** (the path-scoped `view.ensem.dev` route → `192.168.1.151:9850` + its companion 301) and **`6cfddf6`** (the `www` `/views/public/*` re-point) are on **NO origin ref** — MEASURED against the live remote: `git ls-remote origin` shows `refs/heads/latest` = `27b295df…` and `refs/heads/main` = `2003f2b…`, neither of which contains them; the local branch `feature/view-ensem-dev-public-lane` is their only holder. ⇒ **the apply is the last gate between committed and public** — and it is a **gated** act: the release must bind `192.168.1.151:9850` first (**G3**, and edge manifest `endpoint-views.yaml:16-18`: "until then `/views/public` resolves to a dead endpoint and Envoy answers **503**"), and the **push** needs the Emperor's credential ruling (**G1**).

### 18.7 WHAT IS UNVERIFIED IN THIS RECORD

1. **The WAN-perimeter leg** — whether pfSense admits a non-Cloudflare external source to the origin on `:80`/`:443` (**not** measured from this seat; the operator's question, proofs §C.4).
2. **The public-vantage behaviour** of the origin's WAN path (no public vantage was used for any probe here; every probe is from inside the perimeter).
3. **The zone's per-record proxy state** (Cloudflare proxied vs DNS-only) — a **dashboard** fact, the same class as the SSL MODE (proofs item 13); it gates shape B's rule set (§18.1.2 leg 3).
4. **The perimeter rule's exact source-range spelling** — not enumerated in any repo, the same class as the five cluster node IPs (proofs §C.6 item 1): **an operator-supplied input; do not invent the addresses.**
5. **Whether the OAuth2 callback flow is live on the www name today** — the edge manifest pins `--redirect-url=https://www.ensem.dev/oauth2/callback` (`oauth2-proxy.yaml:37`) while the live www route does **not** front that proxy (`httproute.yaml:1-19`); the flow's live state was not probed here (§18.1's blast-radius row records the **latent** dependency either way). ⇒ **it stays UNVERIFIED, and it is a CONDITIONAL operator act: if the flow is live, REPOINT the callback BEFORE the route narrowing** (§18.1, shape A's operator acts).
6. **The `www` route's exact live generation/rule content in the cluster** — the manifest was read, the **cluster's applied object** was not (no `kubectl` from this seat); the route's live shape is quoted from the edge repo's own reconciliation to the live object (generation 2, applied 2026-11-08).
### 18.8 THE PACKET-SIDE HALF (routed — the ceremony packet is NOT edited here)

**This section is the spine; `proofs-and-release.md` is the packet owner's file and was NOT edited by this lane.** Three additions are routed to that owner and are recorded here so the release set is self-contained:

1. **D-13 QUALIFIES ITS OWN AXIS** and points at §18 for the full decision list. D-13's "(A)/(B)" is the **hostname-pointing** axis (where a public hostname points); §18's letters are the **exposure-closure** axis. **Neither file may use a bare letter for a shape without its axis.**
2. **THE CONDITIONAL OAUTH2 OPERATOR ACT** — VERIFY whether the OAuth2 callback flow is live on the www name today (§18.7 item 5 — **it stays UNVERIFIED until probed**); **if it is live, REPOINT IT BEFORE the route narrowing** (`oauth2-proxy.yaml:37`).
3. **THE pfSense WAN SOURCE-RULE QUESTION** — the **perimeter half** of the exposure claim and the one leg that **cannot be probed from inside the perimeter**; it is an **OPERATOR FACT TO BE SUPPLIED** and it is the Emperor's decision (f) (§18.5(f)).

**Plus the load-bearing SEQUENCING fact** that goes into the packet's operator acts: **narrowing www before `view.ensem.dev` is applied and answering leaves the public surface unreachable at BOTH names** (§18.3).
### 18.9 THE DISCLOSURE SET — ONE SET, KEY FOR KEY, IN BOTH PROCESSES

**The health bodies are ONE set: the FIVE base keys `{status, role, enabled, stale, serving}` — `stale` on EVERY state — plus EXACTLY two per-state extras (`reason` on the disabled state, `main_reachable` on the main-unreachable state) — and NOTHING ELSE.** The authoritative tables are **phase-a §5.3** (the standalone) and **phase-b B4** (the fenced main; final @ sha `2efcfecbd25c14efcdc71d57746c38d6351c20582e610d77420d42c5daaa57ec`, with **B7** asserting the set key-for-key); **§6's rows and §0 row 6 now reproduce them verbatim**, and **NO ROW CARRIES A SIXTH KEY** — in particular **the fence token `LIVE_VIEWS_PUBLIC_SURFACE_FENCED` is NOT a body key**: it rides the **WARN log line** and the **410 refusal envelope's `reason_token`** field — a different shape from the health body. **A silently shorter disclosure set is a disclosure question**, and the release's value here is disclosing **exactly** the agreed keys and nothing else.

**(The fence SHAPE is a different axis from the exposure shapes of §18.1.)** The ratified fence is **plan.md §3/D-1** + phase-b **B2**: the public/interactive handlers **STAY MOUNTED** in the fenced main — **unreachable, not absent** — and the guarantee is the **mount ORDER** (the refusal router **before** the interactive include `daemon/api.py:8194`, **before** the live-views include `:8215`, **before** the SPA catch-all `:8266`) plus the **refusal-first, all-methods fence**. The pre-existing handlers-absent statements in §0/§2 are **superseded**, not rewritten (revision-log rev3).
