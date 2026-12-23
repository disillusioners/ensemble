# Design of Record — RAG dependency health probe on `MaintenanceService` (Engine Arc = cutover target): Leg A in-daemon + Leg B daemon-down

**Line-number pins (GLOBAL):** every `file:line` cited in this document anchors the
BASE tip `e877d238db9ee364bb9648ec357afbb6abe89371` (the tree this design was
written against); they drift as code lands above them.  Cite the SYMBOL when
precision matters and read the code's own docstrings for current numbers — do
not re-derive them from this document.  (The §9.1 row-2 note says the same for
the loader; this line makes it global.)

Date: 2026-12-21 · **Revision 3** (final amendment pass, loop 3 of 3) — loop-2 verdict NEEDS-REVISION (4 document edits, no redesign); loop-1 revision 2 cured B1–B9/A1–A15; change logs for both revisions at the end · Lane: `rag-health-probe-engine-migration` · Worktree tip: `e877d238db9ee364bb9648ec357afbb6abe89371` (zero lane commits) · Branch: `feature/rag-health-probe-engine-migration`
Status: **DESIGN — the design council's input (reviewer + fresh approver). No code is written until this clears.** Author: Architect (controller). Nothing in this document is implemented, staged, or committed.

**Emperor's steer (2026-12-21, verbatim):** "i think better move to the centralized engine now." **His law (verbatim):** "reuse battle tested engine, centralized feature rich is always better." **Ruling on the boot gate (verbatim, binding):** "leave it, it have big feature our system depend, degrade will too much" — `RAG_IS_REQUIRED` stays strict; no degrade path is designed here.

**Evidence legend.** Every `file:line` was re-derived at the tip by one of three read-only analysts (A = data-flow, B = structural, C = resilience), by the design reviewer (**[reviewer]**), or by the architect directly (*architect-verified*), unless marked **[recon]** or **UNKNOWN**. Workers ran no pytest, no DB, no network, no git mutation. **Environment note:** during loop 3 the fleet RAM budget was negative (`budget-exhausted`; two foreign `ensemble-exec-*` units holding ~4 GB), so the bash lane refused the architect's commands — the enumerator source in §4.1.1 is therefore **pasted inline and NOT executed by the architect**; it is the developer's first commit, run at the pristine tip.

---

## 0. Decision summary (one screen)

| # | Decision | Evidence |
|---|---|---|
| D1 | **The house's "centralized polling/event engine" is the Engine Arc, `daemon/services/engine/`** (`config.py:4286`; started `api.py:4774`). `MaintenanceService` is the **legacy-generation centralized core** — not a facade; coupled to the engine only by a read-side join (`engine/metrics.py:95-130`). | §1 |
| D2 | **A job registered on the Engine Arc is DORMANT by construction** (no `execute_fn`, `spec.py:42/:265-268`; shadow gate `execution.py:439-440`; `shadow_mode=True` default `config.py:4335-4343`). Arming = executor in `api.py` + a **global** `ENSEMBLE_ENGINE_SHADOW_MODE=false` (also arms husk-recovery + supersession-reconcile). No estate table to seed (`estate.py` is code). | §1 |
| D3 | **Leg A is registered on MAINT-CORE — RECORDED LEADER RULING E1 (YES on the record; Emperor-confirmable).** The Engine Arc is named as the dormant house core and the cutover target. | §1(iv), §11 |
| D4 | **Fast cadence = a per-job own-tick task inside the SAME MaintenanceService** — a TRAILING field `check_interval_seconds` (position `:520+`, after `consecutive_skips` `:519`), validated **against the module global at call time** (A1) and again in `__post_init__` (A8); `_job_tasks` created in `start()` (no `__init__` change); `_task` first (`:699` unchanged); job tasks spawned inside a **loud** try/except (A3); cancelled and awaited with the house `CancelledError` swallow (`:708-713`); **30 s initial delay** before the first cycle (A2). | §3 |
| D5 | **Reuse, do not re-implement:** Leg A calls the landed core and the landed delivery (`deliver_rag_health_notice(engine=manager.engine)`) — identical verdict logic and transport as Leg B. `_detect_transition` (EDGE-triggered) and the 1-in-N selector move verbatim into the core. | §2.5 |
| D6 | **The alert channel is the REAL delivery** (ari-seat chat + one ari-room post + `notify_audit` ledger), never metrics (the metrics door is 503 `AUTH_NOT_CONFIGURED` whenever auth is off). **Metrics = exactly the 5 the commission names; events = 3; both SEQUENCED LAST** (recorded ruling E13; defer-with-statement if the shared-SSOT pin or the `category` collision blocks). | §2.3–2.4 |
| D7 | **Leg B stays** as the daemon-down safety net, with an ownership protocol whose pending-latch now has a **clearing write**: one shared latch file; the owner heartbeat (epoch-float `ts`, pid) after each save; **FAIL-OPEN** lease reader; pid-liveness OR-condition with a **300 s** hard-stale bound (A12); non-blocking `flock` around load→probe→evaluate→save, **re-taken after delivery to clear the pending** (N1a); a **~300 s grace window** on `pending_since` (N1b); **AT-LEAST-ONCE** semantics (N1c); the clear predicate is **`delivered=True` OR `captured=True`** (N3); the room cap binds **Leg A only** — Leg B is **not** cap-bounded (N2, honest restatement). | §5.3 |
| D8 | **No DB migration, no new table, no new SQLModel model.** The job writes no `maintenance_runs` rows. | §9.2 |
| D9 | **Boot gate untouched** (`RAG_IS_REQUIRED=true` → `RAGRequiredError` → `SystemExit(1)`, `api.py:1245-1253`; `disable_rag()` reachable only on the not-required branch `rag/config.py:221-222`). Zero diff allowed. | §2.7 |
| D10 | **Deployment order is a 5-step gate (§9.5):** kill switch → advance `/home/nea/ensemble-src` (or repoint `ExecStart`) → LEG 8 receipt `reason=owner_lease` → promote → remove the kill switch (evidenced by the state file's `cycles` advancing). The transitional damage if Leg A goes live against a stale runner is a **DOUBLE ALERT**, not merely a rate overrun (A15). | §9.5 |
| D11 | **Wire delivery must be PROVEN, not captured:** a REQUIRED acceptance item sends one real alert + one real recovery, capture OFF, synthetic transition, to a **TEST room only** (never production) **and attempts the seat leg to the operator's own ari-seat DM** (no third party); daemon absence asserted; from the deployed unit's `ExecStart` path. If either target is not configurable, the acceptance states "room delivery UNPROVEN" / "seat delivery UNPROVEN" explicitly. | §9.4 item 11 |

---

## 1. Q0 — which seam is "the centralized polling/event engine" (answered first)

### (i) The house means **(B) `daemon/services/engine/`** — proof

- `daemon/config.py:4286` — `class EngineConfig(BaseSettings)`: *"Configuration for the central polling/event engine (Engine Arc P1)."* env prefix `ENSEMBLE_ENGINE_` (`:4324`).
- `daemon/services/engine/__init__.py:1-18` — package docstring maps the 16 modules to the Engine Arc phases P1→P6.
- `daemon/api.py:4503-4508` — the P4 boot block header: *"central engine boot wiring … DORMANT POSTURE (CS-1)"*; the engine is started at **`api.py:4774`**. **NOT started in `daemon/manager.py`** (zero engine imports there).
- `daemon/routers/engine.py:201/:269/:320` — `GET /engine/jobs`, `/engine/jobs/{id}`, `/engine/events`.
- `daemon/services/engine/estate.py:11-13` cites the frozen design `central-polling-engine-study/decision-report.md`.
- POK `polling-core-01` ("new services go on the NEW central polling/event core … move it to the new core **if that can be done safely**") names the **engine package**; POK `polling-core-02` ("per-service timers … are LEGACY") describes what the engine's own `dualpath.py:5-6` calls *"the module's legacy loop"*.

### (ii) Is (A) `MaintenanceService` legacy, a facade over (B), or the same thing? — **LEGACY, not a facade, not the same thing**

| Test | Result (A-report, tip-verified) |
|---|---|
| Does `maintenance.py` import `daemon.services.engine`? | **No.** 41 `engine` hits, all prose or SQLAlchemy `Engine` (`:151`, `:1289`, `:1989`, `:3524`). |
| Does `engine/` wrap/dispatch/shadow `MaintenanceService`? | **No.** Zero references. The only coupling is the read-side union `engine/metrics.py:95-130 project_merged(...)`, consumed by `routers/engine.py:184`. |
| Shared state/clock? | **No.** (A) owns `maintenance_runs` + project-metadata KV (`manager.py:5083-5108`, `DbMaintenanceStateStore` `maintenance.py:1262`); (B) owns `engine_jobs` + `engine_runs` (`repositories/engine/models.py:125,:348`; migrations `20261121_120000/120001`). |
| The engine's own words | `dualpath.py:5-6`: *"OFF ⇒ the engine unregisters the job and the module's legacy loop starts; ON ⇒ the legacy loop does not start and the engine owns it."* |

Verdict: (A) is the legacy-generation centralized scheduler (15 jobs, live, executing); (B) is the new centralized polling/event core (dormant). They are peers with one observability join.

### (iii) Does the handover's gap (`maintenance.py:548`) sit on the legacy side? — **Yes, plainly**

- `maintenance.py:548` is `self._check_interval = check_interval_minutes * 60` (in `__init__` `:541`); the loop `:719-737` sleeps it at `:736` (initial `sleep(60)` `:728`). It is **MAINT-CORE's service-wide wake-up granularity** (default 15 min: `daemon/constants.py:561`, knob `daemon/config.py:2133` [C2]). Per-job due logic exists there (`_is_due` `:1034-1061`, `min_interval_hours` `:497`, idle policy `:763-784`) — (A) is granularity-**coarse**, not granularity-less.
- **The real per-job granularity seam on the core (B):** `JobSpec.trigger → IntervalTrigger.seconds` (`spec.py:204`, ≥1 s) → `engine_jobs.interval_seconds` (`spec.py:322-325`) → `state.effective_interval_seconds` (`state.py:187-205`) → `execution._is_due` (`execution.py:288-292`). Engine tick 1.0 s (`config.py:4344-4353`; loop `execution.py:146-172`).
- The HANDOFF (`.agents/shared/planning/sonic-team/rag-dependency-health-probe/HANDOFF.md:114-124`) scoped the whole gap to `:548` and named `MaintenanceService` "the centralized engine" — a misnomer this Q0 corrects.

### (iv) Which target this design uses, and why (one paragraph)

**The executing job (Leg A) is registered on (A) MAINT-CORE; (B) the Engine Arc is the named house core and the cutover target, but it is out of reach for an executing job in this commission.** Three code-grounded reasons. First, (B) is dormant *by construction*: a `JobSpec` cannot carry a callable, executors are attached out-of-band in `api.py`, and the shadow gate skips everything until a **global** `ENSEMBLE_ENGINE_SHADOW_MODE=false` — a flip that also activates husk-recovery and supersession-reconcile (executors attached unconditionally, `api.py:4584`, `:4641`); the disk-watchdog lane hit exactly this wall and registered an observability-only spec (`disk_watchdog/engine_job.py:64-73`). Second, even if armed, (B)'s tick **awaits each due job's dispatch inline** (`execution.py:198-200`; due set computed once per tick `:186-189`; the only `create_task` is the loop itself `engine.py:134`), so a probe with ~25 s of httpx timeouts would delay *every* engine job's due evaluation by up to 25 ticks. Third, (A) is the only live executing centralized core; it already has per-job `min_interval_hours` + `IdlePolicy.UN_GATED`, and the one missing primitive (a per-job tick) is a small additive seam that leaves its main loop and `__init__` byte-for-byte alone (§3). **Recorded leader ruling E1 (YES, on the record):** proceed on MAINT-CORE — POK `polling-core-01`'s own text ("move it to the new core if that can be done safely") supports it; arming the Engine Arc is a global flip that also goes live for husk-recovery/supersession-reconcile, and the serial tick would stall every engine job. Carried in the final report as an Emperor-CONFIRMABLE ruling, not an open blocker (§11). The job adapter is deliberately transport-agnostic so the later cutover is a registration change, not a rewrite.

### (B)-specific answer required by the commission: does a job registered on the engine EXECUTE by default?

**No — it is DORMANT until armed, and the derived USE_ENGINE key / "estate row" is NOT the arming mechanism.**
- Default posture, verbatim `config.py:4307-4309`: *"enabled=True + shadow_mode=True + zero USE_ENGINE flags: registered, observing, executing nothing."* `SKIPPED_SHADOW` stamped per due tick (`execution.py:438-455`) — one `engine_runs` row per due tick (a 60 s job ⇒ 1,440 rows/day in shadow; `state.py:158-172`), with **no retention anywhere** (`models.py:342-343`).
- The per-job `SERVICES_{TAG}_USE_ENGINE` key (`boot.py:210-212` → `JobSpec.kill_switch_key` `:238`) is read at tick time **only as a KILL switch** (`killswitch.py:98-110`: absent ⇒ survives; `1/true/yes/on` ⇒ survives; `0/false/no/off` ⇒ killed; garbage/empty ⇒ killed). Ownership semantics for that flag are boot-scoped and hard-coded to the orphan-watcher pilot (`orphan_watcher_sweep.py:88-138`). The "estate row" is not a row: `estate.py` = `CONTINUITY_JOBS`, an in-code tuple of 12 `ContinuitySpec` (`:67-169`), *"DATA ONLY … No registration. No execution."* (`:15-18`).
- **Exact arming step for a new engine job:** (1) lane code — `await registry.aregister(spec)` inside `run_boot_pass(...)` and `_engine_svc.set_executor(job_id, fn)` in the `api.py` P4 block (pattern `api.py:4566-4600`); (2) operator — env `ENSEMBLE_ENGINE_SHADOW_MODE=false` (live at next tick; `killswitch.py:10-14`); (3) Emperor ceremony — the decision to flip the global.
- **Honest delivery shape if (B) were the target:** *"lands dormant; fires only after arming"* — until that ceremony the probe would never alert from inside the daemon.
- Named defects on the new core (house rule: report it by name): CN 91cd80d3 splits in three — config-object `EngineConfig.enabled` inert at runtime (`engine.py:127-145`), env `ENSEMBLE_ENGINE_ENABLED` live (`killswitch.py:78-86`), per-row `engine_jobs.enabled` inert (`spec.py:319`; anomaly `0f6f8511`); `timeout_policy="cancel"` releases the single-flight lock while the worker thread survives (`dispatch.py:145-146` → `execution.py:535-539`; anomaly `7386da6e`); `DEDICATED_EXECUTOR` silently awaits coroutine executors inline (`dispatch.py:66-67`) while `DB_OFFLOAD` refuses them (`:53-58`); `USE_ENGINE` derivation drift (`dualpath.py:31` vs `boot.py:211`).

---

## 2. LEG A — the probe as a job on MAINT-CORE

### 2.1 Registration seam + exact call shape

- **Seam:** `MaintenanceService.register()` — fixed signature `maintenance.py:576-584`: `(name, min_interval_hours, execute_fn, last_run=None, idle_policy=None, max_staleness_hours=None)` **plus the new trailing kwarg `check_interval_seconds: float | None = None`**; `MaintenanceJob` built at `:607-622` with `idle_policy = idle_policy if idle_policy is not None else JOB_IDLE_POLICIES.get(name, IdlePolicy.IDLE_GATED)` (`:615`). **A name absent from `JOB_IDLE_POLICIES` defaults to IDLE_GATED** — the probe passes `idle_policy=IdlePolicy.UN_GATED` explicitly (no edit to `JOB_IDLE_POLICIES` `:268-339`).
- **Return-value change (A4):** `register()` now returns `bool` — `True` = registered, `False` = **refused** (a fast-interval job offered after `start()`, §3.1 step 8). The refusal is not silent: it logs **ERROR** with the job name and the reason, and the caller may check the return. The 15 existing call sites ignore the return ⇒ no behaviour change.
- **Call site:** one new `self._maintenance_service.register(` in `daemon/manager.py` immediately after the last existing registration (`:5546 anomaly_retention`) and therefore **before** `await self._maintenance_service.start()` (`:5619`) — pinned by test (A5): all 16 registrations precede `start()`. Env-guarded the way the backstop is (`manager.py:5177` guard reads `_env_flag` `maintenance.py:206-215`; house `=0` disables).
- **Shape (proposed, illustrative — not code):**

```python
# daemon/manager.py — after :5546, before :5619
if _env_flag("ENSEMBLE_RAG_HEALTH_PROBE_ENABLED", default=True):
    interval_s = float(self.config.services.rag_health_probe_interval_seconds)  # default 60.0 (E3)
    ok = self._maintenance_service.register(
        name="rag_health_probe",
        min_interval_hours=interval_s / 3600.0,          # >0 mandatory: <=0 == DISABLED (:1054)
        execute_fn=build_rag_health_probe_executor(manager_getter=lambda: self, interval_s=interval_s),
        idle_policy=IdlePolicy.UN_GATED,                 # explicit — absent-name default is IDLE_GATED (:615)
        check_interval_seconds=interval_s,               # NEW per-job own tick (§3); None for every existing job
    )
    if not ok:  # refused (e.g. registered after start()) — visible, never silent
        logger.error("rag_health_probe registration REFUSED — check_interval_seconds after start()")
```

- `execute_fn` contract: `Callable[[], Coroutine[Any, Any, None]]` (`:499`, `:580`), **awaited directly on the daemon's main loop** (`:792`), return value ignored, exception ⇒ ERROR log (`:797-798`) + `last_run` unchanged ⇒ retried next cycle. A sync fn raises `TypeError` at the await. ⇒ the adapter is `async def`; the sync `probe_health` (`health_probe.py:475`) is offloaded with `asyncio.to_thread` (its docstring `:479-480`); `probe_fidelity` (`:529`, async) is awaited. The `asyncio.run` bridge at `orphan_watcher_sweep.py:239` is the *engine's* sync-executor pattern — **not** applicable here.
- **Thread discipline (A6):** `to_thread` threads are **not interruptible** — the probe's thread is bounded by the 10 s httpx timeout and carries **HTTP only** (no DB handle, no pool), so it can never race `dispose_db_pools`. The delivery module's own `to_thread` DB calls (11 sites) do hold the daemon's sync engine; that window is disclosed in §12 (F19) and bounded by the same shutdown ordering (the maintenance stop at `manager.py:18535` precedes `dispose_db_pools`).
- **`manager.py:5619` is unguarded** (`await self._maintenance_service.start()` has no try/except — *architect-verified* `:5614-5622`), so any exception raised out of `start()` aborts boot for all 15 jobs. That is why the new task spawning inside `start()` is wrapped in its own logging try/except (§3.1 step 6).

### 2.2 Period semantics

- Period = `check_interval_seconds` (own task: run-if-due, then `sleep(interval)`), floored by `min_interval_hours` inside `_is_due` (`:1054-1061`: `<=0` ⇒ never due; `last_run is None` ⇒ due now; `elapsed_hours >= min_interval_hours`). `job.last_run` is stamped at run **end** (`:792`), so observed period = interval + run time: ~60.1–60.5 s healthy (one GET ≈ 100–500 ms), ~70–85 s during an outage (httpx 10 s `:475`; fidelity grace `AUTO_TEST_TIMEOUT + 5 s` `:113`).
- **Initial delay 30 s (A2):** the fast lane sleeps **30 s** before its first cycle, so the probe's first RAG request does not land seconds after the boot auto-test (`api.py:1249 auto_test_rag()`) against a host with two outages today. The first probe therefore lands ≈30–35 s after `manager.start()`.
- Idle policy UN_GATED ⇒ the idle probe (`:765-771`) is skipped; staleness inert (`max_staleness_hours=None` ⇒ `_is_stale` False, `:822-823`).
- No hot reload exists for any maintenance interval (`settings_service.py:90-94` [B]); a cadence change is restart-applied.
- After a restart the latch is NOT reset: it lives in the state file (§5.3), not in `job.last_run`.

### 2.3 The METRIC family — exactly the 5 the commission names, with `service_tag` + `category` (recorded ruling E13: sequenced LAST; defer-with-statement if blocked)

MAINT-CORE emits **no** metrics today (B: zero `record(`/`register_family_metric` in `maintenance.py`; observability is `job_metrics()` `:866-885` + logs).

- **Registration seam:** `register_family_metric(*, family, cluster, name, kind, verdict, seam, label_keys, allowed_values, help, buckets, source_idiom, durability, cardinality_weight)` — `metrics_query/wiring/registry.py:74-…` (def) / `:88` [recon] (call block). The import IS the registration (`wiring/__init__.py:32-38`). Name regex `^ensemble_[a-z0-9_]+$` (`checkpoint_metrics.py:110` [recon]); emission `metric.inc/set` (`checkpoint_metrics.py:860/:901` [recon]).
- **AM-2:** every label key declares `allowed_values` (`registry.py:96-105`). `service_tag` has **zero precedent** in `wiring/`; `category` exists on F23 with the **anomaly** vocabulary (`w4.py:93-94`, `:115`, `:140-141`) — **the collision is resolved with the metrics-door owner FIRST**; if it (or the shared family-count pin, `tests/unit/metrics/test_metrics_family_adjudication.py:592` `== 31`) blocks, the family is **DEFERRED with an explicit statement** — the alert path is the load-bearing early warning, not the metric.

> **⛔ STATUS — THE 5-METRIC FAMILY IS DEFERRED** (recorded ruling **E13**, defer-with-statement branch; Phase 1 Stage 2b, commit `fc6af5201`). The blocker is real and two-fold: **(i)** the shared-SSOT family-count pin in `tests/unit/metrics/test_metrics_family_adjudication.py` — `len(CATALOG_FAMILY_VERDICTS) == 31` (`:592`), `len(full) == 15`, `len(partial) == 6`, the registered-vs-verdict set equality (`:603-613`) and the band-coverage pin (`:620`); and **(ii)** the `category` vocabulary collision with F23's anomaly vocabulary (`service_tag` has zero precedent in `wiring/`). Building the family is **ONE coupled commit**: `wiring/w8.py` (new), a `CATALOG_FAMILY_VERDICTS` row (F27), a `REGISTERED_FAMILIES` member, a `FAMILY_SERIES_BANDS` entry, the closed label vocabularies in `vocab.py`, and the four census-pin bumps in the adjudication test. **The lane did NOT edit the `== 31` pin and did NOT rename a `category` to force a fit.** The deferral is safe by this section's own reasoning: the **ALERT path** (ari-seat chat + ari-room post) is the load-bearing early warning, not the metric, and the metrics door answers **503 `AUTH_NOT_CONFIGURED`** whenever auth is off. The probe's numbers stay observable in the latch file (`cycles`, the two streaks, `alert_fired_at`, `recovery_at`) and in the service log; the adapter's `_record_metrics` seam is a **documented no-op carrying this statement**. **The EVENTS (3) WERE BUILT** — see §2.4 and `daemon/services/event_registry/catalog.py`. *Note:* `test_metrics_family_adjudication.py` is **already RED on the base** for an unrelated tool-category vocabulary drift (`VOCABULARY_VERSION` 13 / 70 categories vs the pinned 11 / 67); the lane never touched `tests/unit/metrics/`, `daemon/services/metrics_query/` or `daemon/checkpoint_metrics.py`, and this deferral is **independent** of that pre-existing red (anomaly `021d9864`).

| metric (5) | kind | labels (closed vocab) | meaning |
|---|---|---|---|
| `ensemble_rag_health_probe_cycles_total` | counter | `service_tag={rag_health_probe}`, `category={dependency_health}`, `outcome={ok,failed}`, `check={health,fidelity}` | probe count |
| `ensemble_rag_health_failure_streak` | gauge | base + `check={health,fidelity}` | current consecutive failures per check |
| `ensemble_rag_health_last_success_timestamp_seconds` | gauge | base | last OK cycle (epoch) |
| `ensemble_rag_health_last_alert_timestamp_seconds` | gauge | base | last alert transition (epoch; 0 until first) |
| `ensemble_rag_health_last_recovery_timestamp_seconds` | gauge | base | last recovery transition (epoch; 0 until first) |

Dropped from revision 1 (A6): the `alert_active` gauge and `notice_total`; the undelivered-notice signal is the `rag_health_notice_undelivered` event + an ERROR log.

- **Ceremony cost (same commit as the family, sequenced LAST):** `wiring/wN.py` (new), `wiring/adjudication.py` (`REGISTERED_FAMILIES` `:145-172`, `FAMILY_SERIES_BANDS` `:222-…`, `CATALOG_FAMILY_VERDICTS`), `wiring/vocab.py` (closed vocabularies; a vocab edit re-declares the band `adjudication.py:246-266`), optional `roster.py:14-16`, and the pack pins (`:590-601` count → 32, set equality, band per family `:615-627`, label values `:655-660`, idiom/durability `:662-667`).
- **Honest limitation:** the metrics door answers **503 `AUTH_NOT_CONFIGURED`** whenever auth is off (`routers/metrics.py:124/:153` via `_require_auth_on` `:139-155`; `app.state.auth_config` set only when auth is enabled, `api.py:7971-7975`, `:4069-4073`; same gate on `engine.py:91`, `maintenance_reports.py:173` and seven other routers). Not an early-warning path.

### 2.4 The EVENTS (3) and where they land; the ALERT path

- **Event seam:** `daemon/services/event_registry/` — `record(kind_id, **dims) -> bool` (`emit.py:96-167`), catalog-first (unknown kind refused `:120-131`); kinds are `KindSpec` entries in `catalog.py` (`CATALOG` `:134-136`, `KIND_INDEX` `:492/:485`); **no table, no migration** (`event_registry/__init__.py:27-29`). Pattern: `catalog.py:137-153`; call idiom `routers/answer_helper.py:77`, `:470-471`.
- **Where events land:** an in-process bounded ring (`RING_CAP=1024`, `emit.py:42/:49`) + per-kind totals (`:58-64`), read via `projection.event_view` (`projection.py:503-517`) → `GET /engine/events` (`routers/engine.py:320`). *"a debug/observability buffer, not a queue"* (`emit.py:38-40`). `record()` returning False must never affect the alert.
- **Kinds (3)** — standalone snake_case; `service_tag="rag_health_probe"`; `module_info` → `daemon/services/rag_health_job.py`; `klass` = the `EventClass` member the catalog already uses for health/dependency signals (**UNKNOWN** here; developer picks from `catalog.py`); posture `FAIL_MISS`:

| kind_id | dims (names only; values sanitised via `sanitize_reason`) | emitted when |
|---|---|---|
| `rag_health_alert_fired` | `host, check, health_streak, fidelity_streak, threshold, owner, seat_delivered, room_delivered, reason` | an alert transition (once per outage edge) |
| `rag_health_recovered` | `host, outage_seconds, owner, seat_delivered, room_delivered` | a recovery transition |
| `rag_health_notice_undelivered` | `transition, surface, owner, reason` | a due notice a surface failed to deliver (in-daemon equivalent of the runner's exit 4); adapter-internal errors are an ERROR log, not an event |

- **ALERT path — a REAL channel:** Leg A calls **`rag_health_delivery.deliver_rag_health_notice(*, message, notice_kind, engine=manager.engine, capture_only=False)`** (`rag_health_delivery.py:1508-1514`) — ari-seat chat (Discord REST `:735-838`; credential decrypted from `source_configs` `:585-655` under `SYSTEM_ENCRYPTION_KEY`) + ONE ari-room post (`RoomChatService(engine).append_message` `:1444`, `:1475-1481`) + `notify_audit` ledger (`NotifyAuditRepository` `:380-386`) + per-surface `DeliveryOutcome{surface, delivered, captured}`. Never raises (`:1557-1572`). `Manager.engine` is the daemon's **sync** engine (`manager.py:4578-4585` → `create_postgres_engine` `repositories/factory.py:328-337`); the module bridges every DB call with `asyncio.to_thread` ⇒ usable as-is. **Capture mode returns `delivered=False, captured=True` BEFORE either surface runs** (`:1544-1553`) — a captured payload has not arrived; that is why §9.4 item 11 requires a real send.
- Why this transport and not `notify_user._notify_user_impl` (gateway path; disk-watchdog precedent `human_alert.py:358-390`, `agent_id=NOTIFY_AUTHORIZED_AGENT` to clear the ari-only gate `notify_user.py:704-709`): (1) the commission requires REUSE of the runner's transport; (2) one message shape and one capture seam on both legs keeps the de-dup/latch reasoning and the proof harness valid; (3) the gateway path needs a resolved seat binding + RUNNING adapter and is a second transport to prove. Costs (runbook, A15): REST is `discord`-only (telegram/slack/whatsapp degrade to "unavailable" `:1068-1091`); no >2000-char split (payload capped `MAX_PAYLOAD_CHARS=2000` `:108`, `:745`); ledger attribution `agent_id="ari"` (documented divergence `:182-191`). The gateway path remains the Emperor's alternative (E4).
- **Room-leg cap (E9, recorded) — and its honest scope (N2):** `_deliver_ari_room` gains `MAX_ROOM_POSTS_PER_HOUR` (default 4) as an **in-process counter**, so it binds **Leg A** (a long-lived process) and **NOT Leg B** — Leg B is one process per cycle, so its effective room-post rate is **≤1 post per cycle (≈60/h) while a pending is outstanding**; the ledger writes no row for the room leg. **Honest restatement (leader ruling):** *"Leg B is not cap-bounded — ≤1 room post per cycle; the lease + the pending-clearing write + the grace window are the duplicate-preventers."* No shared counter store is introduced ("Simple always better" — a new persistence surface for a bound the lease already provides).

### 2.5 Reuse of the existing runner's transport + verdict logic (no duplicated probe logic, no second scheduler)

| Concern | Reused as-is | Becomes unnecessary in-daemon |
|---|---|---|
| Verdict | `health_probe.evaluate(state, outcomes, threshold=3)` (`:604-663`, pure), `_apply_recovery` (`:672-683`) | — |
| Probes | `probe_health(config)` (`:475`, sync, via `to_thread`), `probe_fidelity(config)` (`:529`, async) — ONE request per cycle | — |
| State | `load_state` (`:246-290`), `save_state_atomic` (`:302-336`), `default_state_path` (`:234-243`) — same file as Leg B (§5.3) | — |
| Payloads | `build_alert_payload` (`:689`), `build_recovery_payload` (`:722`) | — |
| Transport | `deliver_rag_health_notice` (`:1508`) with `engine=manager.engine` | the runner's lazy `_build_engine` (`scripts/…/rag_health_probe.py:279-324`) |
| Transition detection | **move** `_detect_transition` (runner `:354-372`, **EDGE-triggered**) verbatim into `daemon/rag/health_probe.py`; both legs import it | — |
| 1-in-N fidelity selection | **move** the selector (runner `:443-455`) into the core as `select_check(cycles, fidelity_every)` | — |
| Not reused | — | `_apply_env` (`:264-277`), exit codes (`:114-119`), the min-gap/jitter guard (`:421-441`), the capture seam except as a test seam (`RAG_HEALTH_CAPTURE_ONLY` `:241/:306-310`) |

`_detect_transition` being edge-triggered is why a daemon death between save and delivery loses the CURRENT alert unless a pending notice is recorded — the `pending_notice` protocol (§5.3 item 6, E8 adopted) closes that. `RAGConfig` from the daemon's env (`daemon/rag/config.py:42-78`); fidelity reuses `config._attempt_auto_test` (`mode="naive"`; graph modes 500 — `config.py:125-135`).

### 2.6 Idempotency, no-daemon dependency, rate discipline

- **Idempotency is EDGE-based, delivery is AT-LEAST-ONCE (N1c):** one outage produces **one alert edge** (`alert_fired_at`, one `rag_health_alert_fired` event) and one recovery edge. A *delivery* may repeat if it failed (retry is intended) — repeats are **bounded** by the ~300 s grace window and the lease, and every attempt is recorded (receipt + `rag_health_notice_undelivered` event + the delivery counter). The guarantee is **at-least-once delivery of an edge, never zero**, not exactly-once.
- **No daemon dependency of the core:** `health_probe.py` imports no DB/manager (`:55-71`); the delivery module is *"daemon-INDEPENDENT"* by declared intent (`rag_health_delivery.py:26-35`) — Leg A hands it the daemon's engine. The engine-only inversion is why Leg B exists.
- **Rate discipline — CONDITIONAL on lease health (A11):** ONE request per cycle (2 of 3 `GET /health`, 1 of 3 the sanctioned auto-test POST) ⇒ **~60 req/h total across both legs while the lease is healthy** (Leg B makes zero requests then). **If the lease is degraded** — the heartbeat write fails, the sidecar is unreadable, or the owner pid is dead — **both legs probe (≤ ~120 req/h)**; the rate acceptance (§9.4 item 7) is therefore conditional and evidenced by the receipt reason (`owner_lease` / `lease_unreadable` / `lease_stale` / `owner_dead`). Boot adds `auto_test_rag()` (≤2 attempts, `config.py:198-199`). Nothing writes to the RAG host.
- **Capture-only in the daemon env is a silent dead alert on both legs (A10):** if `RAG_HEALTH_CAPTURE_ONLY` is set in the daemon's env, the adapter logs a WARNING at registration and on every captured transition; the runbook forbids it outside rigs. In capture mode the clear predicate still fires (`captured=True`), so the pending does not accumulate (§5.3 item 6).
- **Wording (A12):** `job_metrics()["rag_health_probe"]["last_success_ts"]` means *"the job ran without raising"* — NOT *"RAG is healthy"*. Health is the state file's streaks + `alert_active` (and the `last_success_timestamp_seconds` metric when the family lands).

### 2.7 Coexistence with the UNTOUCHED boot gate

- `is_rag_required()` `daemon/rag/config.py:33-38`; `auto_test_rag()` `:173-223` raises `RAGRequiredError` (`:215-219`); `api.py:1245-1253` → `SystemExit(1)`. `disable_rag()` only at `:221-222` (not-required branch) — **no degrade path exists with `RAG_IS_REQUIRED=true`**, none designed. Acceptance: zero diff in `daemon/rag/config.py`, `daemon/api.py:1245-1253`, `daemon/rag/__init__.py`.

---

## 3. FAST CADENCE — the "60 s probe" with zero change to any existing job

### 3.1 The seam (exact, revision 3)

MAINT-CORE has **no per-job tick**: `_loop` `:719-737` (`sleep(60)` `:728` → `while running` `:730` → `try: await self._run_pending_jobs() except Exception: log` `:731-734` → `sleep(_check_interval)` `:736`); `_run_pending_jobs` `:738-799` iterates ALL jobs (`:752`) with the body inline.

**Mechanism: a per-job interval field + one dedicated task per such job inside the same service.**

1. **Field — TRAILING, after `consecutive_skips`** (`:519`): `check_interval_seconds: float | None = None` at `:520+`. It must NOT sit next to `min_interval_hours` (`:497`): `last_run` and `execute_fn` (`:498-499`) are non-default fields that follow it, and a defaulted field before them is a `TypeError` at import (B1).
2. **`register(..., check_interval_seconds: float | None = None)`** — new trailing kwarg on the fixed signature `:576-584`. Validation **reads the module global AT CALL TIME** (A1): `if check_interval_seconds is not None and check_interval_seconds < MIN_CHECK_INTERVAL_SECONDS: raise ValueError(...)` — the comparison must reference the module global `MIN_CHECK_INTERVAL_SECONDS` (module level, `= 1.0`) rather than a captured default, otherwise M1's monkeypatch silently no-ops and the test registers an illegal interval. Finite-value check + `min_interval_hours > 0` when set (because `<=0` disables the job `:1054`).
3. **`__post_init__` guard (A8):** validation also lives on the dataclass — `MaintenanceJob.__post_init__` raises `ValueError` if `check_interval_seconds` is set, non-finite, or `< MIN_CHECK_INTERVAL_SECONDS` (module global read at construction time), or if `min_interval_hours <= 0` while a fast interval is requested. Without it, a direct `MaintenanceJob(check_interval_seconds=0)` construction would busy-loop (the dataclass is constructible outside `register()`).
4. **Extract the per-job body into `async def _run_one(self, job)`** — the statements of `:755-798` with **exactly one token changed: the idle-gate `continue` at `:771` becomes `return`** (A1). "Verbatim" is impossible; the invariance test pins the substitution (I1b). `_run_pending_jobs` calls `await self._run_one(job)` at the same position.
5. In `_run_pending_jobs`, right after `for job in self._jobs:` (`:752`): `if job.check_interval_seconds is not None: continue` — fast jobs are owned by their own task and never run from the main loop. **No new try/except is added to `_run_pending_jobs`** — the tick-abort at `:731-734` stays the only outer guard (A2 of loop 2).
6. **`async def _job_loop(self, job)`** — implementation discipline (A9): **`_is_due` and `_run_one` are INSIDE the try; `asyncio.sleep` is OUTSIDE it** (so a `CancelledError` raised at the sleep await is never swallowed by the `except Exception` and M5's propagation holds). Body: `await asyncio.sleep(30)` **first** (the 30 s initial delay, A2) → then loop: `while self._running:` → `try: if self._is_due(job): await self._run_one(job) except Exception: logger.error(...)` → `await asyncio.sleep(job.check_interval_seconds)`. `except Exception` only — `CancelledError` must propagate for `stop()`.
7. **`start()`** (`:678-700`): `__init__` is NOT touched (B2 — `__init__ :541-575` stays protected). After the existing `self._task = asyncio.create_task(self._loop())` (`:699`, unchanged — the main loop task is created FIRST), `start()` creates `self._job_tasks: dict[str, asyncio.Task] = {}` and spawns one task per fast job **inside a logging try/except** (a spawn failure logs ERROR and leaves that job unowned — it is skipped by the main loop at step 5 and retried only on the next `start()`; it can never abort boot, because `manager.py:5619` is unguarded). **A spawn failure is LOUD (A3):** ERROR-level log naming the job and the exception, plus the failure recorded in `job_metrics()` (e.g. `spawn_error`) so the operator sees it; the probe is then unowned for the process lifetime — Leg B covers it only as redundant probing (§12 F20).
8. **`stop()`** (`:702-717`): before the existing `_task` cancel/await (`:708-713`, unchanged), cancel each `_job_tasks` entry and await it with **the house swallow**: `try: await t except asyncio.CancelledError: pass` (mirrors `:710-713`). Use `getattr(self, "_job_tasks", None) or {}` so a never-started service stops cleanly. **Why this is a gate item (B3):** `manager.stop()` runs its shutdown steps in a loop that catches `Exception` only [reviewer]; a stray `CancelledError` out of `stop()` would skip `dispose_db_pools` and every later step — a stop-semantics change for every job. Mutation M5 pins it.
9. **Post-`start()` registration of a fast job is REFUSED visibly (A4):** `register()` detects `check_interval_seconds is not None and self._running`, logs **ERROR**, and returns `False` (no job registered) — the refusal is not silent to the caller. Test pin: all 16 registrations in `manager.py` precede `start()` (`:5619`).

Same `register`/`start`/`stop` contract; one service; one main loop task; not a second scheduler service; the new task reuses `_is_due` and `_run_one`.

### 3.2 Proof that existing jobs cannot be perturbed

| What is read where | Existing 15 jobs | Probe row |
|---|---|---|
| `_loop` `:719-737`, `_check_interval` `:548/:736`, tick-abort `:731-734` | read exactly as today; **unchanged code** | never runs it (filtered at step 5) |
| `_run_pending_jobs` `:738-799` | `:752` iterate → **new `continue` does not match** → `_is_due` `:753-754` → `_run_one` = the old `:755-798` statements, identical except `continue`→`return` at `:771` (pinned by I1b) | skipped at the new `continue` |
| `_is_due` `:1034-1061` | unchanged | reads its own `min_interval_hours=60/3600`, `last_run` |
| `JOB_IDLE_POLICIES` `:268-339`, `JOB_MAX_STALENESS_HOURS` `:354-357` | **byte-identical** (not edited) — and now **pinned by the enumerator's EFFECTIVE-policy resolution** (§4.1.1) | explicit `idle_policy=UN_GATED`, `max_staleness_hours=None` |
| `__init__` `:541-575` | **byte-identical** (the `_job_tasks` dict is created in `start()`) | — |
| `start()`/`stop()` `:678-717` | `_task` creation `:699` first and cancel/await `:708-713` unchanged; new statements only create/cancel tasks for jobs with the field set (none of the 15) | one task |
| Sleep cadence | main loop still sleeps `_check_interval` (15 min default) | own `sleep(60)` after a 30 s initial delay |

The only new reads are `job.check_interval_seconds` at the new sites; for every existing row it is `None`, so each new branch is a no-op. **The gate is written against OBSERVED frequency:** `blueprint_lease_reaper` declares 5 min (`manager.py:5466`) but is IDLE_GATED by the absent-name default (`:615`) with no staleness escape — observed resolution today is the 15-min tick; "set `check_interval_minutes=1`" would fire it ~3× more often — **fails the gate** (§10 row B).

### 3.3 Why the rejected mechanisms are rejected

- Engine Arc `IntervalTrigger(seconds=60)`: structurally right but dormant + serial tick (§1(iv)); cutover target.
- Event-driven: wrong shape for a periodic poll; dormant.
- A second scheduler service / a second asyncio loop: forbidden by the note and unnecessary.

---

## 4. BLAST-RADIUS TABLES (gate input) — produced MECHANICALLY, re-runnable

### 4.1 How the BEFORE table was produced, and how to re-run it

Worker B wrote a small stdlib-only enumerator (the architect's draft) and ran it with a per-variable scrubbed env (`env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT python3 -I <enumerator> <worktree>` — the glob form `env -u POSTGRES_*` is a silent no-op and was not used). **The SHIPPED artefact is the lane's first commit: `tests/unit/services/_enumerate_maintenance_jobs.py` — a ~1.3 k-line stdlib-only AST enumerator (generator `phase0-enumerator/3`) plus the fixture it produced.** Revision 1 of this document described that script only in prose; **revision 3 pastes its exact, extended source inline (§4.1.1)** because the developer must commit it as the lane's FIRST commit and the bash lane may still be refused at that moment. **Update (Phase 0, 2026-12-21): the §4.1.1 paste is the architect's UNEXECUTED DEFECTIVE DRAFT (banner at the top of the block) — the committed enumerator is a REWRITE that produced the committed fixture at the pristine tip; §4.1 and §4.5 below are reconciled to what it actually emits.**

**The enumerator contract (N4) — as IMPLEMENTED by the committed enumerator:**

1. **File discovery by GLOB**, never a hand-written list: `daemon/**/*.py` + `scripts/**/*.py`, excluding `__pycache__`, `.venv`, `node_modules`, `.git`, `site-packages`. The **discovered file set is recorded in the fixture** — so a registration added in a NEW file is discovered and the name-set pin goes RED (the loop-1 "12 files" hole).
2. **EFFECTIVE idle policy / staleness resolution by AST** — for each registration, in this order: (i) the call-site keyword (`idle_policy=` / `max_staleness_hours=`) when not `None`; (ii) else `JOB_IDLE_POLICIES[name]` / `JOB_MAX_STALENESS_HOURS[name]` (parsed from `daemon/services/maintenance.py`); (iii) else the `register()` signature default; (iv) else the `MaintenanceJob` **constructor default — PARSED, never hard-coded**: the enumerator reads the `IfExp` at `maintenance.py:612-616`, takes its ELSE branch (`JOB_IDLE_POLICIES.get(name, IdlePolicy.IDLE_GATED)` at `:615`, `JOB_MAX_STALENESS_HOURS.get(name)` at `:620`) and **pins the value AND the source line in the fixture** (`ctor_defaults` — the line is reviewer-visible evidence; the GATE compares the value + source expression, see F2). This is what makes the commission's "no job may change idle policy" gate real: a `JOB_IDLE_POLICIES` edit changes **no call site** but changes the resolved value ⇒ RED.
3. **Cadence** is captured as the **source expression** (a textual pin) plus the **resolved default value of the knob it names** (`cadence_config_default`). The resolution ladder: literal → module constant (incl. a cross-module import) → config class attribute (`self.config.<section>.<attr>`, resolved through `daemon/config.py`'s `Field(default=…)` payload and the `daemon/constants.py` import chain) → numeric arithmetic → the `or`-fallback → an `int()`/`float()` cast → `max()`/`min()` → the house env helper's DEFAULT argument (`_env_int`/`_env_float`/`_env_bool`/`_env_flag`) → `dict.get(key, default)` → **a BOUNDED string method over an ALREADY-RESOLVED string** (a fixed allow-list — `upper`, `lower`, `casefold`, `strip`, `title`, `capitalize`, `replace(a, b)` — with **literal-string arguments only**; anything else ⇒ the `"UNRESOLVED"` sentinel with a reason; **no arbitrary evaluation**) → a module-level function's `return` (its parameters bound to the call arguments; a tuple return is unpacked). An ambiguous config attribute (the same tail in two classes with DIFFERENT values) resolves to `"UNRESOLVED"` with an explicit reason — **never a guess**.
4. **Output:** a single JSON document (schema below) written to `--out` (default stdout). `--check <baseline.json>` runs the I1 gate instead: it prints a machine-readable JSON report on stdout (one entry per rule with `status` GREEN/RED and the evidence) and a human-readable per-rule summary on stderr; exit code 0 = GREEN, 1 = RED.
   - **Provenance + reproducibility contract:** the fixture records the enumerating tip in `generated_at_tip` — **by default the invoking HEAD**, overridable with `--generated-at-tip <sha>`. **The committed fixture is stamped with the LANDABLE tip `M` = `0e246a83adce8150d9df5a7a0f953f2347d4ae54`** (the `--no-ff` merge of `origin/latest` `ae57716f9` into the v2 branch), while the enumeration it certifies was **derived from `M^2` = `ae57716f9` — the UPSTREAM side of that merge** (the parent whose ancestry does NOT contain the lane's commits). That is deliberate: the baseline certifies *"the jobs as they are where this lands, WITHOUT the lane's own changes"* — the lane's two new files stay OUT of the baseline and the live scan is a strict SUPERSET of it — while the stamp names the sha that will actually be pushed (`M` is the merge commit; **`M+1` is the landable tip** the fresh tester certifies and the giter pushes by sha-refspec, so **landed sha == verified sha**). **`--check` ignores this field entirely.** A re-run at a different tip differs **ONLY** in `generated_at_tip` — every other byte is identical — so the byte-compare reproducibility check must **exclude that one line**. The fixture is otherwise fully deterministic (no wall-clock timestamp, no run-order artefact).
5. **The fixture is generated at the pristine tip** — originally `e877d238db9ee364bb9648ec357afbb6abe89371`, **re-derived at the pristine UPSTREAM side `M^2` = `ae57716f9`** and stamped `M` (item 4's provenance contract; the change log's V2-2 and V2-6) — **before any source edit** — **15 A rows + 15 B rows**, plus the discovered file set (**979 files** at the v2 tip: the harness's OLD `scripts/maintenance/` path out, its NEW `tests/manual/rag-health-probe/` path + 4 upstream files in), the registration files (**8**), the policy tables, the parsed constructor defaults and the sha256 digests (A-4 — tamper-evidence over the LISTS; CONTENT changes are detected by the raw comparisons).

**Fixture schema** (`tests/unit/services/fixtures/maintenance_jobs_baseline.json`) — the REAL shape the committed enumerator emits (`schema: 3`). The committed fixture's `generated_at_tip` is **`M` = `0e246a83adce8150d9df5a7a0f953f2347d4ae54`** (the landable tip) while its enumeration was derived from **`M^2` = `ae57716f9`**, the upstream side of that merge (item 4):

```json
{
  "schema": 3,
  "generator": "phase0-enumerator/3",
  "generated_at_tip": "0e246a83adce8150d9df5a7a0f953f2347d4ae54",
  "files_scanned": ["daemon/...", "scripts/..."],
  "files_scanned_sha256": "<sha256 over the newline-joined file list>",
  "registration_files": ["daemon/api.py", "daemon/manager.py", "..."],
  "registration_files_sha256": "<sha256>",
  "policy_tables": {"JOB_IDLE_POLICIES": {"checkpoint_cleanup": "idle_gated", "...": "..."},
                     "JOB_MAX_STALENESS_HOURS": {"checkpoint_cleanup": "24.0", "vacuum_maintenance": "24.0"}},
  "policy_tables_sha256": "<sha256>",
  "ctor_defaults": {"idle_policy": {"value": "idle_gated", "source": "JOB_IDLE_POLICIES.get(name, IdlePolicy.IDLE_GATED)", "source_line": 615},
                    "max_staleness_hours": {"value": "none", "source": "JOB_MAX_STALENESS_HOURS.get(name)", "source_line": 620}},
  "maintenance_jobs": [{"name": "checkpoint_cleanup",
                        "cadence_expr": "self.config.persistence.checkpoint_cleanup_interval",
                        "cadence_config_default": "24",
                        "idle_policy": "idle_gated", "idle_policy_source": "table",
                        "max_staleness_hours": "24.0", "staleness_source": "table",
                        "check_interval_seconds": "none",
                        "file": "daemon/manager.py", "line": 5145}],
  "engine_jobs": [{"id": "watch-reconcile", "kind": "continuity",
                   "interval_expr": "300", "interval_default": "300",
                   "kill_switch_key": "UNRESOLVED",
                   "file": "daemon/services/engine/estate.py", "line": 68}],
  "engine_spec_factory_sites": [{"file": "daemon/services/engine/boot.py", "line": 228, "id_expr": "row.job_id"},
                                 {"file": "daemon/services/engine/engine.py", "line": 219, "id_expr": "job.id"}],
  "engine_register_sites": [{"file": "daemon/api.py", "line": 4571, "arg": "_spec"},
                            {"file": "daemon/api.py", "line": 4628, "arg": "_spec"},
                            {"file": "daemon/api.py", "line": 4706, "arg": "_spec"},
                            {"file": "daemon/api.py", "line": 8676, "arg": "spec"}],
  "errors": []
}
```

**I1 invariant rules** — **§4.5 is the AUTHORITATIVE compared-field list** (A-3); §4.1 is reconciled to it:

- **Compared fields, A rows (§4.5):** `name`, `cadence_expr`, `cadence_config_default`, `idle_policy`, `idle_policy_source`, `max_staleness_hours`, `staleness_source`, `check_interval_seconds`, `file`, `line`.
- **Compared fields, B rows (§4.5):** `id`, `kind`, `interval_expr`, `interval_default`, `kill_switch_key`, `file`, `line` — **with one exemption: `kill_switch_key` is exempt on the 12 engine CONTINUITY rows**, where the field is legitimately absent (the key is derived at boot from the row's service tag, `engine/boot.py:210-212`).

The gate (implemented as `--check <baseline.json>` inside the committed enumerator; every rule reports GREEN/RED with its evidence):

| rule | what is compared | what turns RED |
|---|---|---|
| `i1_a_rows` | every baseline A row present with identical compared fields (§4.5) | a baseline row is missing, or any compared field differs |
| `i1_a_row_count` | the live A row count vs `baseline + --expect-added` (Phase 1: **16**) | any other count |
| `i1_a_name_set` | the live A name set vs `baseline ∪ --expect-added` (Phase 1: baseline ∪ {`rag_health_probe`}) | a name is missing or unexpected |
| `i1_b_rows` | every baseline B row present with identical compared fields (minus the exempt `kill_switch_key`) | a baseline row is missing, or any compared field differs |
| `i1_b_row_count` | the live B row count vs the baseline (15) | any other count |
| `i1_registration_files` | the `registration_files` SET | any addition or removal (a new registration file ⇒ RED) |
| `i1_policy_tables` | `JOB_IDLE_POLICIES` + `JOB_MAX_STALENESS_HOURS` | any table edit (an `IDLE_GATED`→`UN_GATED` flip ⇒ RED even though no call site changed) |
| `i1_files_scanned` | **SUPERSET** (A-2): the baseline file set ⊆ the live file set | a baseline file DISAPPEARS (a routine file addition is NOT a RED) |
| `i1_ctor_defaults` | the parsed constructor-default **VALUE + SOURCE TEXT** (the expression) — **not** the absolute line (F2: Phase 1 adds lines above `:615`) | the value or the expression changes (an edit at `maintenance.py:615` ⇒ RED). The source LINE stays in the fixture as reviewer-visible evidence (N4-e) — it is not a gate field |
| `i1_unresolved_clause` | every compared field that is NOT EXEMPT resolves to a **VALUE** — no sentinel, no source proxy | a compared field is `"UNRESOLVED"` — in the baseline or in the live enumeration. The 12 continuity rows' `kill_switch_key` is EXEMPT: its baseline `"UNRESOLVED"` is an accepted pin (N4-b) |

**N4-b resolution: OPTION A** — at the pristine tip every compared field that is **not exempt** resolves to a **VALUE** (no sentinel, no source proxy); the only `"UNRESOLVED"` values in the whole fixture are the 12 continuity rows' `kill_switch_key`, which is EXEMPT from the comparison (a source proxy — a bare identifier — is forbidden in a compared field: see F1 below). The clause is nevertheless enforced: a compared field that is `"UNRESOLVED"` — in the baseline or in the live enumeration — is RED.

**The I1 mutation recipes** (each applied in a SCRATCH COPY — the lane tree is never mutated):

| id | exact edit | expected RED signature |
|---|---|---|
| **I1** | scratch copy, `daemon/manager.py:5496` — `min_interval_hours=0.5,` → `min_interval_hours=0.25,` (the `blueprint_lease_sweep` cadence) | `i1_a_rows` RED — the `blueprint_lease_sweep` row's `cadence_expr` and `cadence_config_default` differ |
| **I1b** | **PHASE-1 source mutation — the `_run_one` extraction does not exist yet.** In `daemon/services/maintenance.py:771`, the idle-gate `continue` inside the block that becomes `_run_one` becomes `return` (one token). The enumerator deliberately does NOT gate it — it pins the registration/policy tables, not control flow — so its RED signature is the **PHASE-1 pytest assertion** in `tests/unit/services/test_maintenance_fast_tick.py` (M1b: the main loop must never run a fast-cadence job), NOT an enumerator rule | the Phase-1 test fails on the `_run_one` return path; the enumerator stays GREEN (stated, not faked) |
| **I1c** | `daemon/services/maintenance.py:274` — `"checkpoint_cleanup": IdlePolicy.IDLE_GATED,` → `"checkpoint_cleanup": IdlePolicy.UN_GATED,` | `i1_policy_tables` RED **and** `i1_a_rows` RED (the row's `idle_policy` becomes `un_gated`) |
| **I1c-sibling** (N4-c) | `daemon/services/maintenance.py:355` — `"checkpoint_cleanup": 24.0,` → `"checkpoint_cleanup": 48.0,` (or `0.0` to disable the anti-starvation guarantee) | `i1_policy_tables` RED **and** `i1_a_rows` RED (the row's `max_staleness_hours` becomes `48.0`). **This is the mutation the old `norm()` hid** — `"24.0"` used to normalise to `"0"`, so the edit was invisible |
| **I1d** | add a NEW file `daemon/rogue_probe.py` containing a `self._maintenance_service.register("rogue_probe", min_interval_hours=1.0, execute_fn=…)` call | `i1_a_row_count` RED (16 vs the expected 15), `i1_a_name_set` RED (`rogue_probe` unexpected), `i1_registration_files` RED (the new file). `i1_files_scanned` stays GREEN — the file set only GREW (A-2 SUPERSET) |

**PROVEN (2026-12-21, at the pristine tip).** The four mutations were applied in a SCRATCH COPY (`/tmp/ragscratch/base` — `daemon/` + `scripts/` copied out of the worktree; **the lane tree was never mutated**) and run with the committed enumerator against the committed fixture:

| run | mutation | exit | status | RED rules (observed) |
|---|---|---|---|---|
| CONTROL | none | 0 | GREEN | — (all 10 rules GREEN) |
| **I1** | `manager.py:5496` `min_interval_hours=0.5` → `0.25` | 1 | RED | `i1_a_rows` — 2 compared fields differ on `blueprint_lease_sweep` (`cadence_expr`, `cadence_config_default`) |
| **I1c** | `maintenance.py:274` `IdlePolicy.IDLE_GATED` → `IdlePolicy.UN_GATED` | 1 | RED | `i1_a_rows` (`idle_policy` on `checkpoint_cleanup`) **and** `i1_policy_tables` (`JOB_IDLE_POLICIES.checkpoint_cleanup`) |
| **I1c-sibling** | `maintenance.py:355` `"checkpoint_cleanup": 24.0` → `48.0` | 1 | RED | `i1_a_rows` (`max_staleness_hours` on `checkpoint_cleanup`) **and** `i1_policy_tables` (`JOB_MAX_STALENESS_HOURS.checkpoint_cleanup`) — **the mutation the old `norm()` hid** |
| **I1d** | new file `daemon/rogue_probe.py` | 1 | RED | `i1_a_row_count` (16 ≠ 15), `i1_a_name_set` (`rogue_probe` unexpected), `i1_registration_files` (`daemon/rogue_probe.py` added) — `i1_files_scanned` GREEN (the set only GREW, A-2) |

**A-1 — the receiver heuristic limit (documented, enforced):** a MAINT-CORE registration is detected by a CALLEE ALLOW-LIST — the receiver's final attribute name ∈ {`_maintenance_service`, `_maint`, `maintenance_service`, `maint_service`, `maintenance`} — plus the house convention ("`maint`" in the receiver source). **Known limit:** a registration on a receiver outside that set (e.g. `self._some_service.register(...)`) is INVISIBLE to the enumerator; the house convention `self._maintenance_service.register(...)` is therefore REQUIRED (the I1d recipe uses it). The engine side is detected by the callee name (`JobSpec` / `ContinuitySpec`); a `JobSpec` whose `id` is an ATTRIBUTE access (`row.job_id`, `job.id`) is a FACTORY site — one spec per table/DB row — and is EXCLUDED from the B rows (reported under `engine_spec_factory_sites`).

### 4.1.1 The enumerator's source — **HISTORICAL DEFECTIVE DRAFT (audit trail), DO NOT COMMIT**

**Path:** `tests/unit/services/_enumerate_maintenance_jobs.py` (the lane's first commit, run at the pristine tip to generate the fixture). **Status: the enumerator was NEVER EXECUTED BY THE ARCHITECT** — the architect's bash lane was refused under the negative fleet RAM budget during loop 3 — **so the §4.2/§4.3 BEFORE tables below are ARCHITECT-REPORTED, pending verification at the pristine tip, and COMMIT #1 OF THIS LANE IS WHAT VERIFIES THEM** (it did: the row counts and the file set are CONFIRMED — see the emitted counts below). The enumerator was then **EXECUTED by the developer on 2026-12-21 at the pristine tip `e877d238db9ee364bb9648ec357afbb6abe89371`** (worktree `feature/rag-health-probe-engine-migration`), **BEFORE any source edit**. The source pasted below is the **architect's UNEXECUTED DRAFT** — it was **DEFECTIVE** and it was **rewritten** in the lane's first commit; the committed file (`generator: phase0-enumerator/3`) is the one that produced the committed fixture. **Do not paste the draft below** — commit the committed enumerator instead.

**Emitted counts at the pristine tip (the committed fixture — the verification of the architect-reported BEFORE tables):** **15 A rows** (`maintenance_jobs`), **15 B rows** (`engine_jobs`), **975 discovered files** (`files_scanned`), **8 registration files** (`registration_files`), **2** `JobSpec` factory sites (excluded from the B rows), **14** `JOB_IDLE_POLICIES` rows, **2** `JOB_MAX_STALENESS_HOURS` rows, **0** parse errors, and **0** `"UNRESOLVED"` values in any **non-exempt** compared field (the only sentinels in the whole fixture are the **12 exempt** engine-continuity `kill_switch_key` pins). The fixture is `tests/unit/services/fixtures/maintenance_jobs_baseline.json`; the enumerator's own self-check (`--check` against that fixture) is **GREEN** (10 rules, exit 0).

**NAMED DEFECT LIST — the draft's defects (all fixed in the committed enumerator). Start from this list, not from a crash:**

| id | symptom (one line) | fix in the committed enumerator |
|---|---|---|
| **N4-a** | **CRASH** — the callee's `func.value` was read unguarded; a bare `ast.Name` callee (`daemon/services/background_admission.py:391` — `register(_on_override_changed)`) raised `AttributeError: 'Name' object has no attribute 'value'` | the callee is type-checked (`ast.Attribute`) before the receiver is read; the draft died on the FIRST file it walked |
| **N4-b** | **FALSE-GREEN PROMISE** — the contract said "UNRESOLVED ⇒ gate FAILURE" but the I1 rule had no UNRESOLVED clause, so an unresolvable value could pass silently | **OPTION A**: every compared field that is NOT EXEMPT resolves to a VALUE — no sentinel, no source proxy; the 12 engine continuity rows' `kill_switch_key` is EXEMPT (legitimately absent on engine rows); the I1 rule now carries the clause (`i1_unresolved_clause`) |
| **N4-c** | **`norm()` MANGLES NUMERICS** — `rsplit(".",1)[-1]` turned `"24.0"` into `"0"`, so a behaviour-changing `JOB_MAX_STALENESS_HOOURS` edit (24.0 → 48.0, or → 0.0 to disable the anti-starvation guarantee) produced an IDENTICAL parsed table and the gate stayed GREEN | `norm_policy()` strips a namespace prefix ONLY on an identifier-dot-identifier (`IdlePolicy.IDLE_GATED` → `idle_gated`); numerics are emitted **VERBATIM** (`"24.0"` stays `"24.0"`); the staleness-table mutation is now the **I1c-sibling** recipe |
| **N4-d** | **ROW-COUNT CONTRADICTION** — the draft emitted **17** B rows (it counted the two `JobSpec` **FACTORY** sites, `daemon/services/engine/boot.py:228` `id=row.job_id` and `daemon/services/engine/engine.py:219` `id=job.id`) while the doc claimed 15 in four places | the factory sites are filtered by the callee allow-list (a `JobSpec` whose `id` is an ATTRIBUTE access is a factory) and reported separately under `engine_spec_factory_sites`; the doc and the enumerator now agree on **15** |
| **N4-e** | **HARDCODED CTOR DEFAULT** — the draft hard-coded `"idle_gated"`/`"none"` against the contract's "else the `MaintenanceJob` constructor default (`:615`)" | the constructor default is **PARSED** from `maintenance.py:612-616` and the fixture pins **both** the parsed value **and** its source line (`ctor_defaults`: `idle_policy` → `idle_gated` @ `:615`, `max_staleness_hours` → `none` @ `:620`) |
| **N4-f** | **UNRESOLVED SCHEMA VALUE** — `cadence_config_default` emitted the raw `Field(default=CHECKPOINT_CLEANUP_INTERVAL_HOURS)` source instead of the resolved default the contract/schema promise (`"24"`), and the config table was keyed by the bare tail name (23 classes define `enabled`/`model`/…) — a latent name collision | the config attribute table is keyed by the **FULLY-QUALIFIED class path** and the **RESOLVED VALUE** is emitted (`"24"`); the section→class rule is "`<section>Config` after normalising underscores", and an ambiguous tail across classes with DIFFERENT values yields `"UNRESOLVED"` with an explicit reason — never a guess |
| **A-1** | **RECEIVER HEURISTIC LIMIT** — `self._maint.register(...)` is invisible to the `"maintenance" in receiver` heuristic | a CALLEE ALLOW-LIST (`_maintenance_service`, `_maint`, `maintenance_service`, `maint_service`, `maintenance`) plus the house convention; the residual limit is documented in §4.1 and in the enumerator's docstring |
| **A-2** | `files_scanned` equality is a **false-RED trap** (975 files; a routine file addition would fail the gate) | `i1_files_scanned` is a **SUPERSET** check (baseline ⊆ current) |
| **A-3** | §4.1 and §4.5 **disagreed** on the compared-field list (`idle_policy_source`/`staleness_source` appeared in one only) | **§4.5 is AUTHORITATIVE**; §4.1 is reconciled to it |
| **A-4** | the fixture's raw lists did not carry tamper-evidence of their own | the fixture carries **sha256 digests** over the LISTS (the file set, the registration files, the policy tables) beside the raw lists — **tamper-evidence over the lists** (a hand-edited list breaks its digest); CONTENT changes are detected by the **raw comparisons**, not by the digests |
| **F1** | **VERIFICATION FINDING (independent verifier, MAJOR) — a COMPARED field carried a SOURCE PROXY, not a value.** The native supersession lane's `kill_switch_key` was emitted as the bare identifier `"KILL_SWITCH_KEY"` (the constant is composed: `"SERVICES_" + SERVICE_TAG.upper().replace("-","_") + "_USE_ENGINE"`), so a change to that kill switch's VALUE was invisible to the gate — a silent false-green, and a contradiction of "every compared field resolves". | **CLOSED.** The ladder now folds a **BOUNDED string method** over an already-resolved string (`.upper()`, `.lower()`, `.casefold()`, `.strip()`, `.title()`, `.capitalize()`, `.replace(a,b)` — nothing else is ever evaluated), and a value that cannot be resolved is emitted as the `"UNRESOLVED"` sentinel, **never as a bare identifier**. The row now carries the RESOLVED value `SERVICES_SUPERSESSION_RECONCILE_USE_ENGINE`, which is **identical** to the string the daemon itself computes at boot (`daemon/services/engine/boot.py:210-212`: `f"SERVICES_{row.service_tag.upper().replace('-', '_')}_USE_ENGINE"`) and to the constant's own expression (`daemon/services/supersession_reconcile.py:156`). |
| **F2** | **VERIFICATION FINDING (independent verifier, MAJOR) — a guaranteed false-RED in Phase 1.** `i1_ctor_defaults` compared the constructor default's pinned **source line** (615/620); Phase 1 adds lines ABOVE it ⇒ the line shifts while the VALUE is unchanged ⇒ RED on a pure addition, contradicting §9.4 item 1's GREEN expectation. | **CLOSED.** The rule compares the constructor default's **VALUE + SOURCE TEXT** (the expression) — never the absolute line. The line stays in the fixture as reviewer-visible evidence (N4-e keeps the pin visible); it simply stops being a gate field. **Proof:** inserting a line above `maintenance.py:615` in a scratch copy leaves `--check` **GREEN** (exit 0, no RED rule). |
| **R1** | **VERIFICATION FINDING (independent verifier, MINOR — the F1 defect class on a different field).** The A-row **`name`** field still fell back to the call-site **SOURCE TEXT** (`keywords.get("name")`), so a registration whose name is constant-computed would have pinned the **expression** instead of the value — and `name` is also the **row key** for `compare_rows`, so the key itself would change with the source text. | **CLOSED.** `name` now resolves through the **same bounded resolver** as `_string_value` (the call's first positional argument, else the `name=` keyword) and falls back to the **`UNRESOLVED` sentinel** — never a bare identifier / source text. The source-proxy guarantee therefore covers **every** compared field (A-row `name`; B-row `id`/`kill_switch_key`); `cadence_expr`/`interval_expr` remain **deliberate** source pins by contract. |

> ### ⛔ HISTORICAL — DEFECTIVE DRAFT, DO NOT COMMIT
>
> **The block below is the architect's UNEXECUTED DRAFT, kept ONLY as the audit trail for the named defect list above.** It was **never executed** (the architect's bash lane was refused under the negative fleet RAM budget during loop 3), it is **defective** — the N4-a crash, the N4-c numeric mangling, the N4-d 17-vs-15 row count, the N4-e hard-coded default and the N4-f unresolved schema value are all still in it — and it is **superseded**. **Commit `tests/unit/services/_enumerate_maintenance_jobs.py`, not this block.** The committed enumerator is the corrected rewrite (generator `phase0-enumerator/3`); it produced the committed fixture.

```python
#!/usr/bin/env python3
"""Maintenance/engine job registration enumerator - STDlib only.

Emits a JSON snapshot of every job registration on the two cores so the
blast-radius gate is re-runnable at any tip.  See design doc section 4.1.

Contract:
  * FILES are discovered by GLOB (daemon/**/*.py + scripts/**/*.py), never
    a hand-written list, so a registration added in a NEW file is seen.
  * The EFFECTIVE idle policy / staleness is resolved per registration:
        1. the call-site keyword argument, when not None
        2. else JOB_IDLE_POLICIES[name] / JOB_MAX_STALENESS_HOURS[name]
        3. else the register() signature default
        4. else the MaintenanceJob constructor default
           (JOB_IDLE_POLICIES.get(name, IdlePolicy.IDLE_GATED))
  * Cadence is captured as the SOURCE EXPRESSION plus the resolved config
    default when the expression is a dotted attribute path into
    daemon/config.py.
  * Unresolved values are emitted as "UNRESOLVED" - the gate treats that
    as a FAILURE, never as a silent pass.

Usage:
    env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \
        -u POSTGRES_HOST -u POSTGRES_PORT \
        python3 -I tests/unit/services/_enumerate_maintenance_jobs.py \
        <repo-root> --out <fixture.json>
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

GLOB_ROOTS = ("daemon", "scripts")
SKIP_DIRS = {"__pycache__", ".venv", "node_modules", ".git", "site-packages"}
MAINT_PATH = "daemon/services/maintenance.py"
CONFIG_PATH = "daemon/config.py"
UNRESOLVED = "UNRESOLVED"


def discover(root: Path) -> list[Path]:
    found: list[Path] = []
    for base in GLOB_ROOTS:
        top = root / base
        if not top.is_dir():
            continue
        for path in top.rglob("*.py"):
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            found.append(path)
    return sorted(found)


def seg(src: str, node) -> str:
    try:
        text = ast.get_source_segment(src, node)
    except Exception:
        text = None
    if not text:
        try:
            text = ast.unparse(node)
        except Exception:
            return UNRESOLVED
    return " ".join(text.split())


def literal(node):
    try:
        return ast.literal_eval(node)
    except Exception:
        return None


def norm(text: str) -> str:
    """'IdlePolicy.UN_GATED' -> 'un_gated'."""
    if not text or text == UNRESOLVED:
        return UNRESOLVED
    return text.rsplit(".", 1)[-1].strip().lower()


def module_dicts(src: str, tree) -> dict:
    """Module-level dict literals by name (JOB_IDLE_POLICIES, ...)."""
    out: dict = {}
    for node in tree.body:
        target = value = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            target, value = node.targets[0].id, node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target, value = node.target.id, node.value
        if target and isinstance(value, ast.Dict):
            table = {}
            for key, val in zip(value.keys, value.values):
                name = literal(key) if key is not None else None
                if name is None:
                    continue
                table[str(name)] = norm(seg(src, val))
            out[target] = table
    return out


def register_defaults(src: str, tree) -> dict:
    """register() parameter defaults by name."""
    defaults: dict = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "register":
            args = node.args
            for arg, dflt in zip(args.args[len(args.args) - len(args.defaults):], args.defaults):
                defaults[arg.arg] = seg(src, dflt)
    return defaults


def class_attr_defaults(src: str, tree) -> dict:
    """Attribute name -> default expression source (for config knobs)."""
    out: dict = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for stmt in node.body:
            target = value = None
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                target, value = stmt.target.id, stmt.value
            elif (
                isinstance(stmt, ast.Assign)
                and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
            ):
                target, value = stmt.targets[0].id, stmt.value
            if target and value is not None:
                out.setdefault(target, seg(src, value))
    return out


def effective(call_kw: dict, tables: dict, defaults: dict, name: str, key: str, ctor_default: str):
    """-> (effective value, where it came from)."""
    site = call_kw.get(key)
    if site and site not in {"None", "null"}:
        return norm(site), "call-site"
    table = tables.get(key.replace("idle_policy", "JOB_IDLE_POLICIES").replace("max_staleness_hours", "JOB_MAX_STALENESS_HOURS"), {})
    if name in table:
        return table[name], "table"
    dflt = defaults.get(key)
    if dflt and dflt not in {"None", "null"}:
        return norm(dflt), "register-default"
    return ctor_default, "absent-name-default"


def cadence_attr(expr: str) -> str:
    """'self.config.persistence.checkpoint_cleanup_interval' -> 'checkpoint_cleanup_interval'."""
    if not expr or expr == UNRESOLVED:
        return UNRESOLVED
    tail = expr.rsplit(".", 1)[-1]
    return tail if tail.isidentifier() else UNRESOLVED


def call_parts(src: str, node):
    kw = {k.arg: seg(src, k.value) for k in node.keywords if k.arg}
    pos = [seg(src, a) for a in node.args]
    return kw, pos


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--out", default="-")
    args = ap.parse_args()
    root = Path(args.root).resolve()

    maint_src = (root / MAINT_PATH).read_text(encoding="utf-8")
    maint_tree = ast.parse(maint_src)
    tables = module_dicts(maint_src, maint_tree)
    defaults = register_defaults(maint_src, maint_tree)
    cfg_src = (root / CONFIG_PATH).read_text(encoding="utf-8")
    cfg_defaults = class_attr_defaults(cfg_src, ast.parse(cfg_src))

    files = discover(root)
    maint_jobs: list[dict] = []
    engine_jobs: list[dict] = []
    engine_sites: list[dict] = []
    registration_files: list[str] = []
    errors: list[dict] = []

    for path in files:
        rel = str(path.relative_to(root))
        src = path.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(src, filename=rel)
        except SyntaxError as exc:
            errors.append({"file": rel, "error": f"syntax: {exc}"})
            continue
        touched = False
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            attr = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            kw, pos = call_parts(src, node)
            if attr == "register" and "maintenance" in seg(src, func.value).lower():
                touched = True
                raw_name = literal(node.args[0]) if node.args else literal_by_keyword(kw, "name")
                name = str(raw_name) if raw_name is not None else kw.get("name", UNRESOLVED)
                cadence = pos[1] if len(pos) > 1 else kw.get("min_interval_hours", UNRESOLVED)
                idle, idle_src = effective(kw, tables, defaults, name, "idle_policy", "idle_gated")
                stale, stale_src = effective(kw, tables, defaults, name, "max_staleness_hours", "none")
                maint_jobs.append({
                    "name": name,
                    "cadence_expr": cadence,
                    "cadence_config_default": cfg_defaults.get(cadence_attr(cadence), UNRESOLVED),
                    "idle_policy": idle,
                    "idle_policy_source": idle_src,
                    "max_staleness_hours": stale,
                    "staleness_source": stale_src,
                    "file": rel,
                    "line": node.lineno,
                })
            elif attr == "JobSpec":
                touched = True
                engine_jobs.append({
                    "id": kw.get("id", UNRESOLVED),
                    "interval_expr": kw.get("trigger", UNRESOLVED),
                    "kill_switch_key": kw.get("kill_switch_key", UNRESOLVED),
                    "kind": "native",
                    "file": rel,
                    "line": node.lineno,
                })
            elif attr == "ContinuitySpec":
                touched = True
                engine_jobs.append({
                    "id": kw.get("job_id", UNRESOLVED),
                    "interval_expr": kw.get("default_seconds", UNRESOLVED),
                    "kill_switch_key": UNRESOLVED,
                    "kind": "continuity",
                    "file": rel,
                    "line": node.lineno,
                })
            elif attr == "aregister":
                engine_sites.append({"file": rel, "line": node.lineno, "arg": pos[0] if pos else UNRESOLVED})
        if touched:
            registration_files.append(rel)

    doc = {
        "schema": 2,
        "files_scanned": [str(p.relative_to(root)) for p in files],
        "registration_files": sorted(registration_files),
        "policy_tables": tables,
        "maintenance_jobs": sorted(maint_jobs, key=lambda r: (r["file"], r["line"])),
        "engine_jobs": sorted(engine_jobs, key=lambda r: (r["file"], r["line"])),
        "engine_register_sites": sorted(engine_sites, key=lambda r: (r["file"], r["line"])),
        "errors": errors,
    }
    text = json.dumps(doc, indent=2, sort_keys=True)
    if args.out == "-":
        print(text)
    else:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    return 0


def literal_by_keyword(kw: dict, key: str):
    """Keyword values arrive pre-segmented; re-parse a simple literal if possible."""
    raw = kw.get(key)
    if raw is None:
        return None
    try:
        return ast.literal_eval(raw)
    except Exception:
        return None


if __name__ == "__main__":
    sys.exit(main())
```

### 4.2 BEFORE — core A: MAINT-CORE (15 register sites — as enumerated at the pristine tip, `manager.py:5145-5546`; tick 15 min; start `:5619`, stop `:18535`)

| # | job | cadence (declared → observed) | effective idle policy | effective staleness | start/stop semantics | file:line |
|---|---|---|---|---|---|---|
| 1 | checkpoint_cleanup | 24 h → 24 h tick-quantised | IDLE_GATED (table) | 24 h (table) | unconditional register; runs when idle/stale | manager.py:5145 |
| 2 | checkpoint_backstop_prune | `backstop_interval_minutes/60` (60 min default) → tick-quantised | UN_GATED (table) | none | conditional on `ENSEMBLE_CHECKPOINT_BACKSTOP` (`=0` disables) | manager.py:5177 |
| 3 | room_gc_sweep | `ROOM_GC_INTERVAL_HOURS` (6 h) | UN_GATED | none | unconditional | manager.py:5205 |
| 4 | vacuum_maintenance | `persistence.vacuum_interval_hours` (24 h) | IDLE_GATED (table) | 24 h (table) | conditional on `persistence.vacuum_enabled` | manager.py:5235 (job object `:5225`) |
| 5 | pok_librarian | `POK_LIBRARIAN_INTERVAL_HOURS` (24 h) | UN_GATED | none | unconditional | manager.py:5294 |
| 6 | skill_metric_scan | `skill_evolution.metric_scan_interval_hours` (24 h) | UN_GATED | none | conditional on skill_evolution | manager.py:5325 |
| 7 | skill_orphan_sweep | same (24 h) | UN_GATED | none | conditional on skill_evolution | manager.py:5338 |
| 8 | skill_ab_inactivity_sweep | same (24 h) | UN_GATED | none | conditional on skill_evolution | manager.py:5357 |
| 9 | project_skill_gc | `PROJECT_SKILL_GC_INTERVAL_HOURS` (24 h) | UN_GATED | none | conditional on project-skill source | manager.py:5377 |
| 10 | blueprint_daily_scan | 5.0 h | UN_GATED | none | conditional on repos+coordinator; `last_run` seeded | manager.py:5423 |
| 11 | blueprint_lease_reaper | `BLUEPRINT_LEASE_REAPER_INTERVAL_MINUTES/60` (5 min) → **observed 15 min** | **IDLE_GATED — absent-name default** (`:615`) | none | conditional on pending repo | manager.py:5466 |
| 12 | blueprint_lease_sweep | 0.5 h (30 min) | UN_GATED | none | unconditional | manager.py:5494 |
| 13 | malloc_trim | 1.0 h | UN_GATED | none | unconditional | manager.py:5510 |
| 14 | dependency_bus_lock_reap | 1.0 h | UN_GATED | none | unconditional | manager.py:5528 |
| 15 | anomaly_retention | 24 h | UN_GATED | none | unconditional | manager.py:5546 |

Totals: **15 jobs — 12 UN_GATED / 3 IDLE_GATED** (14 explicit dict rows + 1 absent-name default). Default values in parentheses are [recon]/B-reported; cadence *expressions* and the effective-policy *sources* are enumerator output.

### 4.3 BEFORE — core B: the Engine Arc (15 engine rows per boot — 12 `ContinuitySpec` estate rows + 3 native `JobSpec`s; tick 1 s; start `api.py:4774`, stop `:5818`; ALL dormant)

| job | cadence | idle policy | start/stop semantics | file:line |
|---|---|---|---|---|
| watch-reconcile | 300 s | none exists on the engine | observer, no executor → SHADOW | estate.py:68 → api.py:4706 |
| mission-strand-heal | 300 s | none | observer → SHADOW | estate.py:76 → api.py:4706 |
| report-delivery-recovery | 300 s | none | observer → SHADOW | estate.py:84 → api.py:4706 |
| sources-gc | 3600 s | none | observer → SHADOW | estate.py:94 → api.py:4706 |
| eligible-pending | 90 s | none | observer → SHADOW | estate.py:102 → api.py:4706 |
| orphan-watcher | 90 s | none | observer; pilot executor only if flag ∧ enabled ∧ ¬shadow (api.py:4724-4748) | estate.py:110 → api.py:4706 |
| job-lock | 90 s | none | observer → SHADOW | estate.py:118 → api.py:4706 |
| tmp-image | 3600 s | none | observer → SHADOW | estate.py:126 → api.py:4706 |
| plane-sync-watchdog | 300 s | none | observer → SHADOW | estate.py:134 → api.py:4706 |
| stale-pause | 300 s | none | observer → SHADOW | estate.py:142 → api.py:4706 |
| waiting-children-watchdog | 3600 s | none | observer → SHADOW | estate.py:150 → api.py:4706 |
| drift-reconcile | 300 s | none | observer → SHADOW | estate.py:158 → api.py:4706 |
| husk-recovery | `husk_recovery_interval_seconds` (300 s), jitter 30, first tick +120 s | none | native executor, fail-soft register | husk_recovery.py:299 → api.py:4571 |
| supersession-reconcile | `supersession_reconcile_interval_seconds` (300 s), jitter 30, first tick +120 s | none | native executor, fail-soft register | supersession_reconcile.py:323 → api.py:4628 |
| disk-watchdog | 60 s | none | observability only, NO executor | disk_watchdog/engine_job.py:87 → api.py:8676 |

### 4.4 AFTER (same rows, unchanged in every column) + the new row

- Core A: rows 1–15 **identical** + **row 16**:

| # | job | cadence | effective idle policy | start/stop semantics | file:line |
|---|---|---|---|---|---|
| 16 | rag_health_probe | 60 s own tick → observed ~60.1–60.5 s (after a 30 s initial delay) | UN_GATED (explicit kwarg — call-site source) | own task created in `start()` after `_task`, cancelled first in `stop()` with the house swallow; registration conditional on `ENSEMBLE_RAG_HEALTH_PROBE_ENABLED`; refuses after `start()` | manager.py (after :5546, before :5619) |

  Counts: **15 → 16**; 12→13 UN_GATED / 3 IDLE_GATED; `JOB_IDLE_POLICIES` **stays at 14 rows**.
- Core B: **15 → 15** — no `JobSpec` added (an observability-only mirror would write 1,440 `SKIPPED_SHADOW` rows/day into an unbounded table; E2 open).

### 4.5 The gate, restated mechanically (what the tester re-runs)

**Fresh-gate clause (F-01):** a **fresh reviewer** and a **fresh tester — NEITHER the implementer** — re-run §4.5 and §9.4 against the **FINAL TIP**, and their verdicts are recorded **together with the tip SHA**. The implementer's own green run is **not** acceptance evidence.

1. Re-run the **committed** enumerator at the lane tip; I1 compares against the committed baseline fixture. **§4.5 is the AUTHORITATIVE compared-field list** (A-3) — §4.1 is reconciled to it:
   - **A rows (10 compared fields):** `name`, `cadence_expr`, `cadence_config_default`, `idle_policy`, `idle_policy_source`, `max_staleness_hours`, `staleness_source`, `check_interval_seconds`, `file`, `line`.
   - **B rows (7 compared fields):** `id`, `kind`, `interval_expr`, `interval_default`, `kill_switch_key`, `file`, `line` — **with one exemption: `kill_switch_key` is exempt on the 12 engine CONTINUITY rows** (the field is legitimately absent there; the key is derived at boot from the row's service tag).
   - **The baseline holds 15 A rows + 15 B rows.** After the Phase-1 registration the live A row count is **16** and the name set is exactly baseline ∪ {`rag_health_probe`}; the 15 B rows are identical; `registration_files` and `policy_tables` are identical; `files_scanned` is a **SUPERSET** check (A-2) with its sha256 digest surfaced (tamper-evidence over the list — CONTENT changes are caught by the raw comparisons); the parsed constructor defaults (**value + source expression** — the source LINE is fixture evidence, not a gate field, see F2) are identical; and every compared field that is NOT EXEMPT resolves to a VALUE (N4-b OPTION A — a compared field that is `"UNRESOLVED"`, in the baseline or live, is RED; only the exempt continuity `kill_switch_key` may stay `"UNRESOLVED"`).
   - The gate is runnable: `python3 -I tests/unit/services/_enumerate_maintenance_jobs.py <root> --check tests/unit/services/fixtures/maintenance_jobs_baseline.json [--expect-added rag_health_probe]` — machine-readable JSON on stdout (one entry per rule), exit 0 GREEN / 1 RED. The mutation recipes and their exact RED signatures are in §4.1.
   - **Provenance + reproducibility:** the fixture's `generated_at_tip` records the enumerating tip — the invoking HEAD by default, overridable with `--generated-at-tip <sha>` (the committed fixture is stamped **`M`** — the landable tip — and certifies the enumeration derived from **`M^2`**, the upstream side of that merge, so it keeps certifying the **pristine-tip** enumeration **without the lane's own changes**). **`--check` ignores that field.** A re-run at a different tip differs **ONLY** in `generated_at_tip`; the byte-compare reproducibility check therefore **excludes that one line**.
2. `git diff origin/latest -- daemon/services/maintenance.py`: **no removed/modified lines** inside `__init__` (`:541-575`), `_loop` (`:719-737`), `_is_due` (`:1034-1061`), `JOB_IDLE_POLICIES` (`:268-339`), `JOB_MAX_STALENESS_HOURS` (`:354-357`), the existing `register` parameters; the body move `:755-798 → _run_one` is the one relocated block (identical except `continue`→`return` at `:771`, pinned by I1b); `start()`/`stop()` hunks additive around `:699` and `:708-713`.
3. `git diff origin/latest -- daemon/manager.py`: exactly one hunk — additions between `:5546` and `:5619`; the 15 existing call sites untouched.
4. Existing calls still pass no `idle_policy=`/`max_staleness_hours=`; the new call is the only one that does.
5. Observed-frequency check on a dev daemon (never live) is **optional under the no-boot fence (A13)** — the P1 fake-clock evidence substitutes; when a dev boot is available: `last_run` deltas of every existing job unchanged in the service log; `blueprint_lease_reaper` still evaluates only at the 15-min tick.

---

## 5. LEG B — minimal, out-of-daemon, for the case the daemon structurally cannot cover

### 5.1 Why it must exist

**BOUNDARY — stated once and plainly: Leg B detects RAG-HOST health, NOT daemon liveness.** It probes the RAG host and reports the **host's** health. It does **not** detect, assert or report whether the daemon is alive: Leg A's existence *is* the daemon-side probe, and the **lease's absence** is what tells Leg B to probe. Any reading in which "Leg B watches the daemon" is **wrong** — and the phrase must not appear anywhere in this document.

On 2026-12-21 the RAG host outage (4 h 10 m) made `RAG_IS_REQUIRED=true` refuse **336 boots**; the daemon was down essentially 100 % of the window. A job inside the daemon cannot fire while the daemon cannot boot.

### 5.2 Decision: **keep the existing timer + runner as-is**, plus the ownership protocol in §5.3 and the deployment order in §9.5

- `tests/manual/rag-health-probe/ensemble-rag-health-probe.timer` — **the census-rule home** (only the RUNNER stays declared under `scripts/maintenance/`; the unit pair and the proof harness are DECLARED under `tests/manual/rag-health-probe/` and are referenced BY PATH) — `OnCalendar=*:0/1` (`:45`), `Persistent=true` (`:48`), `AccuracySec=5s` (`:49`), `Unit=ensemble-rag-health-probe.service` (`:50`), `WantedBy=timers.target` (`:53`). **Coverage hole, stated (A11/A18):** the user bus dies with the user session — the instrument is blind from logout to the next login; **the SYSTEM bus is the RECOMMENDED deployment** for a net that must survive a logout, not merely "the operator's alternative" (`:14-24`).
- `tests/manual/rag-health-probe/ensemble-rag-health-probe.service` — `Type=oneshot` (`:77`), `EnvironmentFile=-<live env>` (`:78`, names only), **`ExecStart=/home/nea/ensemble-src/.venv/bin/python /home/nea/ensemble-src/scripts/maintenance/rag_health_probe.py --once --env-file /home/nea/agents-ensemble/.env` (`:79`)** — the header (`:19-22`) hard-assumes that checkout; `TimeoutStartSec=180` (`:82`). (The unit's line numbers moved with the RELOCATION: the earlier `:78 → :148` correction of this anchor is SUPERSEDED — the ExecStart is at `:79` in the relocated unit.) (`--once` is declared `:554-559` but never read — the runner is one-shot by construction, `:694-695`; harmless; fold-in (e) DEFER.)
- No daemon process required: the runner's only daemon imports are the two sibling modules (`_load_core` `:338-348`); no `Manager`, no `daemon.__main__`, no `daemon.api`. Own sync engine lazily, only when a notice is due (`:491`, `_build_engine` `:279-324`); failure → `None`, never aborts the probe.
- Folding into an existing unit's check was rejected: no existing out-of-daemon unit owns dependency health (UNKNOWN whether the satellites manager is a candidate — not read; different lane).

### 5.3 Ownership / de-duplication versus Leg A — the protocol, revision 3

Shared facts: the latch is a **file** (`health_probe.py:234-243`; atomic `:302-336`; fields `:177-188`: `cycles, health_consecutive_failures, fidelity_consecutive_failures, health_first_failure_at, fidelity_first_failure_at, last_failure_at, last_failure_reason, last_probe_at, alert_active, alert_fired_at, recovery_at, last_transition`, plus the pending-notice trio `pending_notice`/`pending_since`/`pending_clear_deferred` — §9.1 row 2). No cross-process lock today; the `notify_audit` ledger is a rate budget, not an outage latch (≥60 s `:1093-1159`, M=6/h `:1161-1231`); the room leg writes no ledger row. **`load_state` is per-field tolerant** (*architect-verified* `:276-277`) — new state fields with defaults load from old files.

Protocol (shared by both legs through a new `daemon/rag/health_probe_ownership.py`):

1. **One latch, one owner at a time.** Both legs use the **same** state file (one `alert_active`), so a transition latched by one leg suppresses the other. Two separate latch files would re-alert the same outage after a takeover — rejected.
2. **Owner heartbeat (daemon → timer only), after each state save.** Sidecar `rag-health-state.owner.json` next to the state file (path derived from the resolved state path): `{"owner":"daemon","pid":N,"ts":<epoch float>}` (epoch float — the core's `_now_iso` is naive UTC `health_probe.py:198-200` while the runner is tz-aware `rag_health_probe.py:173-174`). **No release-on-shutdown write**: useless under SIGKILL and a write under cancellation. **A heartbeat-WRITE failure is LOUD (A11):** the adapter logs ERROR and emits a `lease_degraded` signal (the receipt/event carries `reason="lease_degraded"`); the lease then reads as absent ⇒ Leg B probes (fail-open).
3. **Lease reader — FAIL-OPEN, with reasons (B7, A11).** Leg B stands down only when `owner == "daemon"` **and** (`age < RAG_HEALTH_OWNER_LEASE_SECONDS` (default 180) **or** (`pid` alive via `os.kill(pid, 0)` **and** `age < RAG_HEALTH_OWNER_HARD_STALE_SECONDS` (default **300**, A12 — the 900 s bound was superseded by the Emperor's ruling; a daemon-alive-but-broken host must not blind the net for 15 minutes)). Any missing, corrupt, unparseable, non-numeric or negative-age sidecar ⇒ **NO OWNER ⇒ Leg B probes**. **Age is clamped to |age| ≤ 5 s** (A11): a larger skew is treated as unreadable (no owner). Receipt reasons: `owner_lease` (stood down, healthy), `lease_unreadable` (sidecar missing/corrupt ⇒ probe), `lease_stale` (age beyond the lease but the pid alive ⇒ probe), `owner_dead` (pid not alive ⇒ probe). Takeover: normal shutdown or SIGKILL ⇒ the pid is dead ⇒ Leg B probes at its next tick (≤60 s). When standing down the runner writes a receipt `{"ok":true,"skipped":true,"reason":"owner_lease",…}` as the last stdout line and exits **0** — no request, no state write. The runner's own min-gap guard (`:421-441`) is unchanged.
4. **Race closure (boot window) — and the delivery window (N1a).** Both legs take an exclusive, non-blocking `fcntl.flock` on `rag-health-state.lock` (same dir) around **load → probe → evaluate → save**; the loser skips the cycle (Leg B: receipt `reason="busy"`, exit 0; Leg A: log, next tick). **The lock is then RELEASED for delivery** (delivery can take seconds; holding the lock would stall the peer) — the peer's duplicate-prevention during that window is the **grace window (item 6)**, NOT the lock. **After the delivery, the writer RE-TAKES the flock, RE-LOADS the state, and clears `pending_notice`/`pending_since` ONLY IF the re-loaded pending still matches the payload it just delivered** (a peer that already re-delivered and cleared it must not be resurrected), then saves and writes the heartbeat. Non-POSIX fallback: no-op lock (tests), documented. **Degraded lock (None):** when the lock FILE cannot be opened, the lock yields ``None``; the cycle still runs, but the deferred-clear (and any marker stamp/clear) is REFUSED — the pending and the marker are left for the next cycle.
   - **THE N1 RULE, stated once for BOTH legs — a degraded lock REFUSES every clear and LEAVES the marker.** `state_lock` is a **THREE-VALUED** contract: `True` = acquired, `False` = the peer holds it, **`None` = the lock FILE could not be OPENED (DEGRADED — there is NO cross-process protection at all)**. **`None` is never an "acquired"**, so in BOTH legs every clear is gated on an ACQUIRED lock and the degraded case **REFUSES the clear and LEAVES the `pending_clear_deferred` marker**: the pending survives and the next cycle re-delivers the notice **ONCE** after the grace window — a bounded duplicate. **NEVER clear unlocked:** a clear without the lock races the peer's concurrent update, and that update can be a FRESH alert/recovery edge — a LOST alert, which is strictly worse than a duplicate. The lost-alert direction therefore stays SHUT in both directions.
   - **The clear sites, by SYMBOL** (the line numbers are the v2 tree's; cite the SYMBOL when precision matters): the daemon leg (`daemon/services/rag_health_job.py`) — the marker stamp `deferred_clear is not None and acquired is True` (`:354`), the deferred-clear gate `payload is not None and acquired is True` (`:359`, whose clear call is `:365`), and the post-delivery re-lock refusal `reacquired is not True` (`:564`, whose clear is `:606`); the runner (`scripts/maintenance/rag_health_probe.py`) — the marker clear `marker_payload is not None and acquired is True` (`:642`, clear at `:643`) and the post-delivery re-lock `_relock_and_clear`'s `acquired is True` (`:929`, whose clear runs inside `_clear_delivered_pending_locked` at `:966`/`:969`). The shared rule both legs now share is `state_lock`'s three-valued contract, imported by each leg from `daemon/rag/health_probe_ownership.py` (one protocol, one implementation).
   - **The consequence under a PERMANENT degradation, and its cure (§5.4.1 (c)):** if the lock is degraded on EVERY cycle the pending can never clear, so the notice RE-DELIVERS on EVERY cycle after the grace — the bounded duplicate becomes an UNBOUNDED one, and the in-process room cap does not bind the out-of-daemon leg. The cure is **OBSERVABILITY, not a cleared marker**: a distinct `lock_degraded` receipt reason plus a **RATE-LIMITED WARNING** in both legs. **Never clear unlocked** — that re-opens the lost-alert direction.
   - **Post-delivery re-lock FAILURE path (F-05) — DEFINED:** if the writer **cannot re-take the flock after a SUCCESSFUL delivery**, then: **do NOT clear** the pending (a clear without the lock would race the peer); **keep the delivered payload in memory**; the next LOCKED cycle **stamps the durable marker** `pending_clear_deferred` = `"<kind>:<pending_since>"` into the state file (under the lock, peer-visible) **and clears the pending WITHOUT re-delivering it** — but ONLY if the file's pending still MATCHES the delivered payload (the N1a predicate, shared with the post-delivery clear). The delivery is NOT rolled back and the cycle is NOT an error; the receipt reason is `pending_clear_deferred`. The marker semantics are shared helpers in `daemon/rag/health_probe_ownership.py` (`pending_awaits_clear`, `pending_delivered_payload`, `mark_pending_delivered`, `clear_delivered_pending`, `clear_stale_marker`) so Leg B imports them instead of re-implementing them. **THE GATE COMPARES:** suppression happens ONLY when the marker's payload equals the file's pending; **the NON-MATCHING branch:** when the file's pending no longer matches the delivered payload (a new edge replaced it, or it was already cleared), the marker is CLEARED as stale (`clear_stale_marker`) and the fresh pending is delivered normally — so a dangling marker can never permanently suppress the alert channel, and the state file never retains a marker that does not match its pending (self-healing). An UNPARSEABLE marker (e.g. the legacy bool build's `True`, which reloads as the string `"True"`) is treated as ABSENT: it does not suppress delivery (a bounded duplicate is the correct failure mode; a stuck pending is not). **In-process the deferral is CLOSED.** The residual is (i) a peer running OLD code that does not know the marker (§9.5 step 2's deployment order) and (ii) the RESTART window: a process death between the successful delivery and the next locked cycle leaves the pending on disk WITHOUT the marker ⇒ the next process re-delivers it ONCE (bounded by the room cap and the seat ledger). That is **F23's accepted damage, precisely scoped** — and no deployment action closes it. **LEG-B ADAPTATION (Stage 2a, as built):** Leg A keeps the deferred payload **in memory** (a long-lived process — the next cycle of the SAME process stamps the marker). **Leg B is one-shot, so the in-memory payload dies with the process:** it stamps the DURABLE marker ITSELF (`mark_pending_delivered`, under the N1a predicate — only if the file's pending still matches the delivered payload) and reports `reason="pending_clear_deferred"`; the NEXT Leg B cycle's locked branch reads the marker (`pending_delivered_payload`) and clears the pending **without re-delivering** it. **THE STAMP IS ATTEMPTED UNDER THE LOCK, WITH A BOUNDED RETRY** (the peer holds the flock across its own load → probe → evaluate → save, i.e. across an HTTP request, so the re-lock is polled — 0.2 s interval, 10 s total budget — rather than attempted once). **IF THE LOCK CANNOT BE TAKEN WITHIN THE BOUND, THE STAMP IS SKIPPED — NEVER AN UNLOCKED WRITE:** the pending survives without a marker and the next process re-delivers it ONCE after the grace (F23's accepted, bounded damage). The rejected alternative was an unlocked read-modify-write of the whole state file: it is atomic and self-healing, but it can clobber the peer's concurrent update — and the update in that window is a fresh alert/recovery edge, i.e. a **LOST alert**, not a duplicate. The lane's failure-mode preference is explicit: **a bounded DUPLICATE is acceptable, a LOST alert is not.** **Leg B never writes the owner heartbeat** — the sidecar says `owner="daemon"` and Leg B is not the owner (writing it would make Leg B stand ITSELF down).
5. **Path resolution — MANDATORY in the runbook (A11).** Both legs resolve the state path through `resolve_state_path()` = env `RAG_HEALTH_STATE_FILE` → else `health_probe.default_state_path()`. The runbook **requires** the operator to set `RAG_HEALTH_STATE_FILE` (or pass `--state-file`, `:567-571`) identically for the daemon env and the unit: a split path splits the latch and double-alerts on every new outage (the most damaging failure mode, F3).
6. **Pending notice — E8 ADOPTED IN-LANE, with the clearing write (N1).** `RagHealthState` gains `pending_notice: str = ""` (`"alert"|"recovery"`; `""` = none) and **`pending_since: int = 0` (whole-second epoch — INT, NOT `float` and NOT `str`; see the coercion note below)**, set **at the same save** that records the transition edge.
   - **WHY `pending_since` MUST BE `int` (N-04 — leader ruling 2026-12-21, superseding the earlier "float epoch" instruction):** `load_state` coerces numerically ONLY `isinstance(default, bool)` (`daemon/rag/health_probe.py:281`) and `isinstance(default, int)` (`:283`); every OTHER default — `float` included — falls to the else branch `"" if value is None else str(value)` (`:288-289`; the `str(value)` is at `:289`). `isinstance(0.0, int)` is False, so a `float`-typed `pending_since` reloads as the STRING `"1766346000.0"` and `now - pending_since` raises **TypeError** — the grace comparison never runs and the **clearing write is skipped** (the pending becomes immortal: a re-delivery every cycle, unbounded in the daemon-down mode Leg B serves). The declaration must therefore be an **INT** (whole-second epoch — sufficient for the ~300 s grace), and every writer/reader in the lane must treat it as a number. **The shared loader is NOT changed:** `daemon/rag/health_probe.py` is the probe core shared by both legs and its fix must never regress; any OTHER new float field obeys the same constraint (declare it `int`, or extend the loader explicitly AND state that edit here).
   - **Grace window (N1b):** `RAG_HEALTH_PENDING_GRACE_SECONDS` (default **300**). While `now - pending_since < grace`, the **peer** does not re-deliver a pending it did not create — this protects the writer's delivery window (item 4) and bounds duplicates.
   - **Clear predicate (N3):** the pending is cleared when **any** surface reports **`delivered=True` OR `captured=True`** — *capture is the evidence sink*: in rig mode a captured surface satisfies the predicate, so the pending does not accumulate and the capture file does not grow one line per cycle. A **failed** delivery leaves the pending set (retry is intended behaviour, not a storm) and produces `rag_health_notice_undelivered`.
   - **Clearing write (N1a):** the clearing is performed by the **delivery writer** in the post-delivery re-lock/re-load step (item 4) — this is the step revision 2 omitted; without it the pending would be immortal (a re-delivery every cycle ≈60/h).
   - **Semantics (N1c):** **AT-LEAST-ONCE delivery of an edge.** The *edge* fires once per outage (one `alert_fired_at`, one `rag_health_alert_fired` event); a *delivery* may repeat when it failed, bounded by the grace window and the lease, and every attempt is recorded. The guarantee is never-zero, not exactly-once.
   - **Honest bound statement (N2):** the room leg's cap binds **Leg A only**; **Leg B is not cap-bounded — ≤1 room post per cycle** while a pending is outstanding. The duplicate-preventers are (i) the lease, (ii) the pending-clearing write, (iii) the grace window. A sustained outage therefore produces ONE alert when a delivery succeeds; the pending survives only when delivery FAILED — retry is the intended behaviour.
7. **Kill switches stay leg-local.** `ENSEMBLE_RAG_HEALTH_PROBE_ENABLED=0` unregisters Leg A (no heartbeat ⇒ Leg B runs). `ENSEMBLE_NOTIFY_USER_ENABLED=0` gates the chat leg on both (`notify_user.py:717-734`, via `_resolve_bounds` `:1328`); the room leg is the always surface (capped on Leg A only).

### 5.4 RIG PROOF — how a rig with NO daemon process demonstrates delivery, including a REAL send

- **Hard fence: never stop the live daemon.** The house bash lane refuses any mutating `systemctl` on `ensemble*` units (`daemon/tools/_systemctl_guard.py`: `_UNIT_FAMILY_RE` `:794`, mutating verbs `:250-262`; the probe's own unit matches the family prefix). The rig never touches the live daemon.
- **"No daemon process" is demonstrated structurally and asserted, never by killing anything:** (a) structural — the runner imports only `daemon.rag.health_probe` + `daemon.services.rag_health_delivery` (`:341-348`); the harness's child env is minimal (`_child_env` `:394-410`); (b) asserted — the rig runbook step `ss -ltn` shows **no listener on the test env's `DAEMON_PORT`** (this worktree's fenced `.env` uses 8079; the live daemon's port is different and untouched); (c) honest limit, carried verbatim into acceptance evidence (A14): *"whether a daemon was running during the recorded proof runs is not establishable from the tree (C)."*
- **Live vs simulated vs captured (proof harness `rag_health_probe_proof.py`):** LIVE — the real RAG host (8 good-host cycles), the real state file (tmp), the real process boundary (LEG 5, two PIDs); SIMULATED — the bad host `127.0.0.1:9` and the loopback partial-outage stub (LEG 7); CAPTURED — both surfaces (`--capture-only` always last `:559-560`). In capture mode the delivery module **opens no DB connection at all** (`:1544-1553` returns before either leg) and, with the N3 predicate, the pending clears on the capture ⇒ **one capture line per surface per transition, not per cycle**.
- **The real send (REQUIRED — §9.4 item 11; leader ruling: TEST room only, never production).** A new harness LEG 9 runs the runner **from the deployed unit's `ExecStart` path** with capture OFF against a synthetic transition (`--host http://127.0.0.1:9 --threshold 1` for the alert; then the good host for the recovery), `--state-file` in a tmp dir, an env file whose DSN points at the dev DB, and `RAG_HEALTH_TEST_ROOM_ID=<test room>` — a small additive override in `_deliver_ari_room` that targets that room instead of the active system room. **Seat leg (A17):** the same run attempts the SEAT leg to the **operator's own ari-seat DM** (no third party, no prod room); if the seat target is not configurable for a test, the acceptance records **"seat delivery UNPROVEN"** beside the room proof. Assertions: one alert and one recovery visible in the **test room** (operator read-back or screenshot); `delivered=true` (or the seat outcome) in the receipt; `pending_notice == ""` afterwards; daemon absence asserted per (b).
    - **LEG 9 preconditions (F-02) — the leg is NOT DISCHARGED unless all three hold:** **(a)** `pending_notice`, `pending_since` and `RAG_HEALTH_TEST_ROOM_ID` are asserted **PRESENT ON THE EXECUTED PATH** — if any is absent the leg is **NOT DISCHARGED**, not a PASS; **(b)** the run **NEVER inherits the unit's live `--env-file`** — the **fenced dev env only**; **(c)** the **PROD-ROOM / PROD-LEDGER HAZARD, stated explicitly (the approver's finding — the implementer is fenced off the stale tree and did not re-verify it):** the stale runner at `/home/nea/ensemble-src` has **NO `pending_notice` and NO `RAG_HEALTH_TEST_ROOM_ID` (0 hits)** ⇒ running it verbatim posts to the **PRODUCTION ari room** and writes the **PRODUCTION `notify_audit` ledger**, and its `pending_notice == ""` is **VACUOUS**. **Until §9.5 step 2 the dischargeable evidence is LEG 8; LEG 9 is OPERATOR-GATED.**
- **Exposure to close in the rig runbook:** the harness's `--env-file` defaults to the LIVE env (`rag_health_probe_proof.py:1936-1938`, candidates `:302-313`, `:338-357`); the capture flag is the only thing preventing prod `notify_audit` writes and a prod room post if it were dropped. Fold-in (f): `--env-file` becomes REQUIRED (no live default). The rig always passes a **fenced env file** (mktemp FAKE_HOME; DSN names pointing at a nonexistent host for capture runs; the dev DB only for LEG 9) plus `RAG_HEALTH_CAPTURE_ONLY=1` as a second, env-level fence on every non-LEG-9 run.
- **The harness's GLOBAL safety audit is scoped to LEG 1–8 (N-07):** LEG 9 deliberately posts a real message and opens a real (fenced dev) DB session, so the global audit — which asserts that no live surface was touched — **WILL FAIL on LEG 9**. The audit therefore runs over **LEG 1–8** only, and LEG 9 is audited by its own three preconditions (F-02) instead of by the global audit. **The scoping is a property of the harness, not a weakening of the fence:** the prod-room/prod-ledger hazard is covered by precondition (c), not by the global audit.

### 5.4.1 THE RIG'S RULINGS (the fresh-tester's finding F13 — LEG 8's isolation, the exit code, the LEG 9 vocabulary)

> **Provenance:** the fresh tester's FINAL re-strike (tip `346f64cb9`) closed every leg — the pack GREEN (17/17), the static fences 12/12, the harness's full LEG 1–9 run exiting 0, 137 pytest nodes green — and left exactly ONE documentation finding open: **this section is its cure.** (The id `F13` here is the TESTER's finding id; it is **NOT** §12's own F-numbering, which is a different sequence — §12's F13 is the "reuse battle tested engine" ambiguity.)

**(a) LEG 8's ISOLATION — "no lock file" is a REAL assertion.** LEG 8 (the unit-path stand-down proof) runs in its OWN `leg8/` tmp sub-directory: its state file, its capture file, its env file AND the lock file that `state_lock` would take all live INSIDE that sub-directory (the harness's `leg8_unit_path_stands_down`: `leg8_dir = ctx.tmp / "leg8"`, then `leg8-state.json` / `leg8-capture.log` / `leg8-env.env` / the lock file inside it).
   - **Why:** under the earlier SHARED tmp directory the assertion "no lock file was left behind" was **ORDER-DEPENDENT and VACUOUS BY ACCIDENT** — LEGS 1–7 ran first in that same directory and their cycles created `rag-health-state.lock` (`O_CREAT`, never removed), so a lock file found there could have come from ANY earlier leg and the check could not attribute it. The harness's own note records the incident verbatim: the LEG 1–9 run reported **LEG 8 FAIL (7/8)** even though the stand-down itself was correct. Under its OWN directory a lock file found there could **ONLY have come from LEG 8 ITSELF** — the assertion becomes a real, attributable, NEGATIVE assertion (and it is what the pack's LEG 8 leg now asserts: `LEG8_STATUS=pass` 8/8, `LEG8_REQUESTS=0`, `LEG8_STATE_WRITTEN=False`, exit 0, `reason=owner_lease`).
   - **The residual, stated honestly:** the isolation gives up one detection the shared directory had — a **CROSS-LEG lock leak into a SHARED directory** is no longer detectable by LEG 8. Catching that would need a **PATH SPLIT** between the legs' state/lock directories — the same **F3** hazard this design already names separately (two legs writing different latch files would double-alert every outage). The trade is deliberate: a vacuous, order-dependent assertion is worth less than a real one, and the shared-directory leak belongs to the F3 path rule, not to LEG 8.

**(b) THE EXIT-CODE RULING — LEG 1–8 decide the exit; LEG 9 is LOUD but EXIT-NEUTRAL.** The harness's process exit is decided by **LEG 1–8**: `harness_legs` = the legs that are NOT operator-gated, and a `fail` **OR** a `not_proven` on ANY of them ⇒ **non-zero** (`harness_complete` = the safety audit OK AND no harness `fail` AND no harness `not_proven`; the exit is `EXIT_OK` only when `fail == 0 and harness_complete`, and `EXIT_LEG_FAILED` for BOTH a failed and a not-proven harness leg). **LEG 9's operator-gated status is LOUD but EXIT-NEUTRAL:** it is printed to stdout AND stderr, it is carried in the receipt (`operator_gated_legs`), and it holds **`proof_complete` FALSE** — but it does NOT move the exit code.
   - **Why (not just what):** LEG 9 is a REAL send that discharges an **OPERATOR** obligation (the operator's own read-back of the test-room message). If LEG 9's status counted towards the exit, the full LEG 1–9 run could **NEVER exit 0** while that send is outstanding — the harness would report FAILED for a run in which every leg the IMPLEMENTER owns actually passed, and the operator's pending action would be laundered into an implementer failure. The split keeps two questions apart: **"did the machinery behave?" is the EXIT CODE (LEG 1–8); "has the human obligation been discharged?" is `proof_complete` + the operator's record** — and "the gate must never close on LEG 1–8 alone" is enforced by `proof_complete`, not by the exit code. A `not_proven` on LEG 1–8 is NOT operator-gated: nothing but the operator may excuse it, so it is non-zero.

**(d) THE LEG 9 VOCABULARY CAVEAT — this cure WAS TAKEN, and it is the load-bearing one.** `operator_gated` is set **ONLY on the by-design branch** (`leg9_real_send_operator_gated`: status `operator_gated`, `operator_gated=True`), and the harness's `harness_legs` **EXCLUDES** operator-gated legs from the exit computation. **Consequence — the reviewer's point, and the reason the cure is load-bearing:** a **FUTURE** LEG 9 that swallowed a real error into a `not_proven` would **NOT** inherit exit-neutrality: its status would be `not_proven` with `operator_gated` False, so it **WOULD** count as a harness leg and **WOULD** turn the exit NON-ZERO. LEG 9's exit-neutrality is therefore **NOT a blanket amnesty**: it is BOUND to the by-design marking, and a future error would fail to earn that marking. (The DISTINCT `operator_gated` STATUS is itself part of the cure — the leg no longer hides behind a `not_proven` that looks like a harness gap.)

**(c) THE DEGRADED LOCK's OBSERVABILITY (the N1 rule's other half — §5.3 item 4).** The N1 rule above keeps the lost-alert direction shut, but it has a cost under a **PERMANENT** degradation: the pending can never clear, so the notice RE-DELIVERS on EVERY cycle after the grace — the bounded duplicate becomes an **UNBOUNDED** one, and the in-process room cap does not bind the out-of-daemon leg. **The cure is OBSERVABILITY, not a cleared marker:** a distinct **`lock_degraded`** receipt reason — in the shared vocabulary of `daemon/rag/health_probe_ownership.py`, beside `busy` / `pending_clear_deferred` / `lease_degraded`, so the two legs cannot drift into two spellings — plus a **RATE-LIMITED WARNING** (one per `RAG_HEALTH_LOCK_DEGRADED_WARN_SECONDS`, default 300 s) in **BOTH** legs, so a sustained degradation is operator-visible without flooding the journal. **Never clear unlocked** — that would re-open the lost-alert direction.

**(e) THE DEGRADED-LOCK WARNING's CLOCK AND ITS `0` (F14 — the fresh tester's finding, RESOLVED).** The limiter that carries (c) had **two clocks, and both were wrong in the same direction: a wall-clock step could MOVE the limiter.** Two rules now bind it, and both are in the shared module (`daemon/rag/health_probe_ownership.py`), so the two legs cannot drift:
- **The IN-PROCESS limiter is MONOTONIC** (`time.monotonic()`). A monotonic clock cannot be moved by a wall-clock step, so an NTP correction (or an operator's `date -s`) can never silence a warning that is due, nor make one fire early.
- **The CROSS-PROCESS channel carries its stamp INSIDE the sidecar** (`{"ts": <epoch float>}`), **not in the sidecar's mtime**: another process has to read it, and an mtime is a filesystem property rather than a value the file carries (a copy, a restore or a bare `touch` would move it without any warning having happened). The stamp is a **wall-clock** epoch float — a monotonic value would be meaningless outside the process that produced it — and it is compared against the wall clock, where **a BACKWARDS step (`now < last`) is treated as ELAPSED: the limiter FAILS LOUD.** With that rule **both** directions of a clock step can only make the limiter warn **MORE**, never less: a **forward** step makes the stored stamp look old (⇒ warn), a **backward** step is read as elapsed (⇒ warn). A missing, unparsable or legacy sidecar is likewise "no stamp" ⇒ the in-process fallback applies — a missing stamp must never silence the signal on its own.
- **`0` MEANS NO LIMIT ⇒ ALWAYS WARN — NEVER SILENT.** This is the conventional rate-limiter reading, and the lane takes it **because of the failure direction**: misreading `0` as "silent" **HIDES a sustained degradation from the operator** — the human channel — which is exactly the **lost-alert** direction this lane exists to prevent; misreading it as "always warn" merely floods the journal at the cycle rate, which is a bounded, visible cost, and it is the lane's own chosen direction (**a duplicate over a lost alert**). An operator who wants quiet sets an **EXPLICIT large period** (e.g. `86400` = once a day) — visible and deliberate, never a hidden trap.
- **THE INVARIANTS ARE UNCHANGED.** The limiter rate-limits the **WARNING LINE** only: the **`lock_degraded` reason rides EVERY degraded receipt** (both legs set it unconditionally), and **the clear stays REFUSED under a degraded lock** (never an unlocked write). A limiter can therefore never hide the degradation itself.

---

## 6. MUTATION-PROOF DESIGN (a defined RED for the tester)

Artifacts the tests read: the fake job's invocation log + `MaintenanceService.job_metrics()`; the shared state file (`cycles`, `last_probe_at`, `alert_active`, `pending_notice`, `pending_since` — the last one an **int** whole-second epoch, N-04 — and `pending_clear_deferred` — a **str** marker carrying the delivered payload `"<kind>:<pending_since>"` (F-05), never a float, so the loader's `str(value)` branch round-trips it exactly); the runner's receipt JSON (last stdout line; keys `ok, skipped, transition, check, host, checked_at, consecutive{health,fidelity}, reason, alert_active, state_file, delivered[]` `:387-402`); the capture file; the committed baseline fixture; the test room read-back. Tests use an **injectable clock** (A8) — no wall-clock sleeps beyond the patched floor; the clock's `now` MUST be a whole-second epoch **int** (the same type as `pending_since`), so the grace comparison is `int - int` and can never raise TypeError (R3).

| # | Mutation (RED) | Positive control (GREEN) | Observed signal / assertion | Artifact read |
|---|---|---|---|---|
| M1 | In `start()`, do not create the per-job task (or `_job_loop` returns immediately) — "revert the granularity change" | unmutated, with `MIN_CHECK_INTERVAL_SECONDS` monkeypatched to `0.05` and `check_interval_seconds=0.05`, `min_interval_hours=0.05/3600`: the fast job runs ≥3 times in 0.4 s; main `check_interval_minutes` = 15 | `calls >= 3` → RED shows `calls == 0`; `job_metrics()["rag_health_probe"]["last_success_ts"] is None` | fake job call log; `job_metrics()` |
| M1b | Remove the `continue` for fast jobs in `_run_pending_jobs` | unmutated: the main loop never invokes a fast job even when its tick is tiny | spy on `_run_one` callers: main-loop invocations for the fast job == 0 | spy log |
| P1 | (control) a default job with the field `None` and the main tick tiny runs exactly from the main loop; with the main tick large it does not run in the window | — | — | fake job call log |
| I1 | Edit any cadence expression / config default of the 15 existing jobs (e.g. `0.5`→`0.25` at `manager.py:5496` — the `min_interval_hours=0.5,` line of the `blueprint_lease_sweep` registration, whose `register(` call opens at `:5494` — or a config default) | unmutated: live enumeration == baseline fixture ∪ the one new row (16) | any drift on a baseline row, or a name-set other than baseline ∪ {`rag_health_probe`} → RED | committed fixture vs live enumerator |
| I1b | Change any other token in `_run_one` relative to the original `:755-798` (beyond `continue`→`return` at `:771`) | unmutated: AST-equivalent modulo the one token | RED on the structural pin | AST of `_run_one` vs the frozen baseline |
| **I1c** | **Flip `JOB_IDLE_POLICIES["checkpoint_cleanup"]` → `UN_GATED`** (`maintenance.py:268-339`) — invisible at every call site | unmutated: the resolved policy in that row is `idle_gated` (source `table`) | the resolved `idle_policy` for `checkpoint_cleanup` changes ⇒ RED (a call-site-only enumerator would stay green — this is the mutation that proves the EFFECTIVE resolution works) | fixture vs live enumerator |
| **I1d** | **Add a registration in a NEW file** under `daemon/` (e.g. `daemon/services/rogue.py`) | unmutated: A count 16, `registration_files` unchanged | the glob finds the new file ⇒ A count 17 and `registration_files` changes ⇒ RED | fixture vs live enumerator |
| M2 | Remove the runner's lease check | unmutated, injectable clock: fresh daemon heartbeat + live pid ⇒ `skipped=true`, `reason="owner_lease"`, exit 0, **zero** hits on a fake host | fake-host hit counter stays 0 → RED shows ≥1 | receipt JSON; hit counter |
| M2b | Remove the `flock` (busy skip) | unmutated: lock held by the test ⇒ `reason="busy"` | receipt `reason=="busy"` → RED shows a probe | receipt JSON |
| M2c | Make the lease reader fail-CLOSED (treat a corrupt sidecar as "owned") | unmutated: a corrupt / non-JSON / negative-age / non-numeric sidecar ⇒ NO OWNER ⇒ the runner probes, receipt `reason="lease_unreadable"` | fake-host hit counter ≥1 and `skipped=false` → RED shows a stand-down | receipt JSON; hit counter |
| M3 | Reintroduce the bare `limit` NameError in `sanitize_reason`'s transport branch (the `1418b5bf2` regression) | unmutated: the test **imports** `MAX_REASON_DETAIL_CHARS`, asserts `== 120`, and for a 500-char transport message asserts `len(out) <= len("ReadTimeout: ") + 120` and `out.endswith("...")`; for a message under the cap asserts no `"..."` | `NameError` → RED (asserted on the exception class) | `sanitize_reason` output |
| M4 | Break `sanitize_reason` (e.g. return raw) | unmutated: the restored `:164` assertion (secret redaction) holds | RED on the restored assertion | test output |
| M5 | Remove the `CancelledError` swallow in `stop()`'s job-task await | unmutated: `stop()` returns normally with a fast job mid-run; a sentinel set AFTER the `_task` await is reached | `CancelledError` escapes `stop()` → RED; sentinel not set → RED | sentinel + exception |
| M6 | Remove the pending-clearing write (the post-delivery re-lock/re-load/clear step) **or** narrow the predicate to `delivered=True` only (dropping `captured=True`) **or** — the FORCED re-lock-failure arm (F-05) — let the writer clear the pending when it cannot re-take the flock | unmutated: a state with `pending_notice="alert"` and a dead owner ⇒ the next cycle re-delivers the alert payload once and clears it; a **captured** delivery also clears it (rig mode); with the flock un-re-lockable after a successful delivery ⇒ the pending is **NOT** cleared, `pending_clear_deferred` **is** recorded, and the next cycle retries the clear | no re-delivery → RED; `pending_notice` stays set → RED; a capture-only run that keeps re-delivering → RED; **a pending cleared WITHOUT the lock → RED; a missing `pending_clear_deferred` record → RED** | fake delivery log; state file; capture file |

No-regression pin: the transport branch of `sanitize_reason` references `MAX_REASON_DETAIL_CHARS` (=120, `:105`) at `:369-370` — never a bare `limit` (*architect-verified*; zero test files reference the constant today). The fix commit to pin is **`1418b5bf2`**, not `29d7845e4` (docs-only; §8).

### 6.1 THE PACK's INTERRUPT CLASSIFICATION (F15 — an external signal is NEVER a pin failure)

> **Provenance:** the fresh tester's FINAL v2 re-strike (tip `be477f70c` — the verified-PASS fallback) closed every leg, but its **run 1** produced `RESULT: FAIL` on `I1C_SIBLING` **with no OOM** (the kernel log carried zero `oom-kill` hits): the cause was an **external SIGTERM** to the exec lane (a foreground tool-exec unit teardown SIGTERMs the whole cgroup), not a pin failure — the identical invocation was green four times elsewhere. The finding id `F15` here is the **TESTER's** id (it is not §12's own F-numbering, a different sequence).

**THE DEFECT — the pack's trap ran the handler but did NOT exit.** The pack installed `trap 'restore_all; cleanup_scratch' EXIT INT TERM`: the INT/TERM handler ran the restore and then the script **CONTINUED**, so the interrupted leg's **0-byte** output was counted as `MUTATION I1C_SIBLING: NOT GREEN after the restore [FAIL]` ⇒ `MUTATION CEREMONY: 1 leg(s) FAILED` ⇒ `RESULT: FAIL` on a green tree. **An external signal became a FALSE PIN FAILURE.**

**THE INVARIANT THAT OUTRANKS THE CURE — no interrupt may leave the tree MUTATED.** A naive `exit` from the signal handler would skip the restore and leave a **planted mutation** behind; a dirty tree silently invalidates the **NEXT** run, which is **strictly worse** than a false red. So the order is fixed:
1. **`on_harness_signal` (INT/TERM)** — **only** sets `INTERRUPTED=1` and exits with the **distinct** interrupt code. No other work: a handler that touched the tree would plant the very mutation the restore has to undo.
2. **`on_pack_exit` (EXIT)** — **RESTORES FIRST** (`restore_all`, then the scratch cleanup), and only then prints the **LOUD** `HARNESS-INTERRUPT` line on **stderr** and exits with the distinct code; otherwise it exits with the preserved `$?`. The restore is **TOTAL**: the backup is taken **BEFORE** the mutation is written, so a signal that lands **mid-mutation** still leaves a backup to restore from; and a second signal is ignored for the duration of the restore window, so the restore itself cannot be cut short.

**THE INTERRUPT FAMILY (classified BEFORE every leg decision).** `rc 143` (SIGTERM) · `rc 130` (SIGINT) · `rc 124` (the `timeout` wrapper) · an **EMPTY** output file (the command was cut short before it could write a verdict) · the shell's `Terminated` marker. The classifier is consulted **BEFORE** the "NOT GREEN after the restore" decision, so **an interrupt is NEVER counted as a leg failure**.

**THE VERDICT — LOUD and NON-GREEN.** An interrupt prints `RESULT: INTERRUPTED` and exits with the **distinct** code **130** (never `0` = PASS, never `1` = FAIL, never `124` = TIMEOUT), plus a `HARNESS-INTERRUPT` line on stderr naming the cause. **The strictness direction is preserved exactly: a REAL failure still fails** (`RESULT: FAIL`, rc 1) — a real failure produces a verdict (a non-empty output), and the classifier claims only the runs that produced **none**. The pack's own outer timeout (leg 0's baseline) keeps its `RESULT: TIMEOUT` / rc-124 verdict: that is a **PACK-level** verdict, not a leg decision, and it is already loud and non-green.
**RESIDUAL 1 — THE INTERRUPT IS A PROCESS-GROUP EVENT.** A SIGTERM to the pack's **PID ALONE** is **deferred by bash** until the foreground child exits, so the trap runs LATE (the child is not killed, and the leg may keep running to its own timeout). The real teardown SIGTERMs the **CGROUP**, which kills the child too — **and that group-kill shape is the one the cure was PROVEN with — by RECONSTRUCTION, not by a committed file: the F-01 tester rebuilt the handler's pattern harness from the pack's OWN bytes and it passed 15/15 (a process-group SIGTERM mid-M6 ⇒ exit 130, `HARNESS-INTERRUPT`, `RESULT: INTERRUPTED`, ZERO `RESULT: PASS`, no false leg verdict, the tree NOT mutated).** **That pattern harness is DELIBERATELY NOT COMMITTED — a reader will find no such file in the tree, BY DESIGN: the PACK ITSELF is the artifact of record**, and a committed duplicate would be a second thing to keep in sync with the handler it mirrors. (This lane has already been burned once by a record claiming an artefact that did not exist — the `--env-file` test — so the pointer is worded to be checkable: the proof is the tester's reconstruction + the live F-01 reproduction, and the artifact to read is the pack.) **Anyone relying on a PID-only TERM needs to know this:** signal the **process group / cgroup**, not the PID alone, or the interrupt will be late rather than prompt. **The group-kill form has its own trap (POK `f15-live-group-kill-dash-syntax`): under `dash`, `kill -TERM -- -PGID` fails with `Illegal number` and delivers NO signal — use `kill -TERM -PGID` WITHOUT the `--`, or use `bash`.** The pack's `setsid` fence keeps PID = PGID = SID, so the group kill stays inside the pack tree.

**RESIDUAL 2 — THE RESTORE WINDOW IGNORES A SECOND SIGNAL (a named trade-off).** `on_pack_exit` sets `trap '' INT TERM` for the duration of the restore, so a **second** signal cannot cut the restore short — that is exactly what the invariant (*no interrupt may leave the tree MUTATED*) requires. **The trade-off, named rather than discovered at 03:00:** a **HUNG** restore would then ignore TERM, and only KILL would stop it. The restore is a bounded file operation (`restore_all` over the pack's own backup set), so the risk is low — but it is a real trade and it is recorded here.
---

## 7. FOLD-IN decisions (do or defer, with reasons — revision 3)

| # | Item | True anchor | Decision | Reason |
|---|---|---|---|---|
| a | Vacuous `... or True` assertion | `tests/unit/rag/test_rag_health_probe.py:164` (meaningful assertion `:162` [recon]) | **DO** — drop `or True` | hides M4; one line |
| b | Missing transport-branch truncation pin | branch `health_probe.py:366-371`, cap `:105`; nearest test `:191-193` asserts only the HTTP branch | **DO** — M3 | the regression `1418b5bf2` fixed |
| c | Env test scrubs only `POSTGRES_PASSWORD` | `tests/unit/scripts/test_rag_health_probe_env.py:40-48` (`:47`); asserts `:95-96` | **DO** — scrub **per-variable** `POSTGRES_HOST/DB/USER/PORT/PASSWORD` **and `DATABASE_URL`**; make `:96` ambient-proof | ambient false-FAIL; the glob form is a no-op |
| d | "12 files" vs 13 | `HANDOFF.md:8` (13) / `:9` (12); tip diff 14; set 15 | **STATE only** — do not edit HANDOFF.md | another lane's artifact |
| e | Inert `--once` flag | `rag_health_probe.py:554-559` | **DEFER** (document) | cosmetic |
| f | Harness `--env-file` defaults to LIVE | `rag_health_probe_proof.py:1936-1938` | **DO** — require an explicit `--env-file` | the capture flag must not be the only fence |
| g | `_detect_transition` + 1-in-N selector move | runner `:354-372`, `:443-455` | **DO** (verbatim relocation into the core) | reuse without duplication |
| h | `engine_runs`/`maintenance_runs` retention | `models.py:342-343` | **DEFER to E7** | not this lane; the probe writes no run rows |
| i | `RAG_HEALTH_CAPTURE_ONLY` in the daemon env | `rag_health_delivery.py:241`, `:306-310` | **DO** — WARNING at registration + on every captured transition | silent dead alert on both legs (A10) |
| j | Test-target room override for the real send | `_deliver_ari_room` `:1405-1502` | **DO** — `RAG_HEALTH_TEST_ROOM_ID` override (additive) | B4: the real send must go to a TEST room, never production |
| k | Surface precheck | runner CLI; delivery resolution `:534`, `:1405-1489` | **DO** — `--check-surfaces` (resolution-only; no send, no ledger write; exit 0/5) | A7 operator precheck, read-only |
| l | **Seat-leg test target (A17)** | `_deliver_ari_seat` `:1387-1399`; seat resolution `:534` | **DO** — attempt the seat leg to the operator's own ari-seat DM in LEG 9; if not configurable, record "seat delivery UNPROVEN" | the seat is the human-facing channel; the room proof alone leaves it unproven |
| m | **System-bus deployment recommendation (A18)** | timer header `:13-23` | **DO** — the runbook recommends a SYSTEM-bus timer (a user-bus unit dies at logout, leaving a crash-looping daemon with a blind net — exactly the 2026-12-21 zero-coverage window) | the instrument's whole purpose is coverage while the daemon is down |
| n | **Deployment-order 5 steps (A15)** | `tests/manual/rag-health-probe/ensemble-rag-health-probe.service:79`; §9.5 | **DO** — runbook + acceptance 12 | ordering ambiguity = a possible double alert |

---

## 8. Wrong handover anchors (claimed vs true, re-derived at the tip)

| # | Claimed | True | Verdict |
|---|---|---|---|
| 1 | `maintenance.py` `register(...)` ~`:141` | `:141` is the module docstring; `register()` `:576-624` (sig `:576-584`) | **WRONG** |
| 2 | `start/stop` ~`:208/:218` | `:208` inside `_env_flag`, `:218` `class IdlePolicy`; real `start()` `:678-700`, `stop()` `:702-717` | **WRONG** |
| 3 | `IdlePolicy.UN_GATED` ~`:250`, "12+ jobs" | `:250`; 12 UN_GATED + 3 IDLE_GATED of 15 | TRUE |
| 4 | `min_interval_hours` float ~`:497` | `:497` | TRUE |
| 5 | Check loop ~`:548` | `:548` is the constant; the loop is `:719-737` | TRUE (lines added) |
| 6 | Registrations `manager.py` ~`:4571-4768` | construct `:5058-5060`; 15 sites `:5145 … :5546` | **WRONG (stale)** |
| 7 | Service started ~`:4792` | `:5619`; stop `:18535` | **WRONG (stale)** |
| 8 | (implied) the engine is wired in `manager.py` | `api.py:4539/:4774/:5818` | **WRONG (premise)** |
| 9 | POK `engine-01` `boot.py:210-212` | verbatim | TRUE — the "row" is a code tuple |
| 10 | CN 4ca877d7 self-describing JobSpec | `spec.py:143-162`, `:256-281`, `:294-300` | TRUE — `metrics_labels` has no runtime consumer |
| 11 | CN 57f33246 dormant | `config.py:4335-4343`, `:4307-4309`; `execution.py:439-440` | TRUE |
| 12 | CN 91cd80d3 inert | config-object inert (`engine.py:127-145`); env live (`killswitch.py:78-86`); `engine_jobs.enabled` inert (`spec.py:319`) | **PARTIAL** |
| 13 | "estate table / seed / migration" | `estate.py` = code tuple `:67-169` | **WRONG (premise)** |
| 14 | HANDOFF "centralized `MaintenanceService` engine" | the house core is the Engine Arc | **WRONG (misnomer)** |
| 15 | Base "`29d7845e4` = the probe's FIX" | docs-only (HANDOFF +249); the fix is **`1418b5bf2`** (+2/−2); family also `b55c5e661` | **WRONG** (*architect-verified*) |
| 16 | Runner `--once` ~`:555` | declared `:554-559`, never read | TRUE / inert |
| 17 | `... or True` ~`:164` | `test_rag_health_probe.py:164` | TRUE |
| 18 | Env scrub ~`:40-48` | `test_rag_health_probe_env.py:40-48`, asserts `:95-96` | TRUE |
| 19 | "12 files" / "13 files" | 12 = `29d7845e4..df0affdf9`; 13 = `29d7845e4..19e0572d0`; tip diff 14; set 15 | **STALE** |
| 20 | 16 engine modules | 16 | TRUE |
| 21 | [recon] `:522`, `:1054`, `:268-339`, `:354-357`, `:866`, `:695` | confirmed by B | TRUE |
| 22 | [recon] `register_family_metric` `:88` | def `:74-…`, call block `:88` | TRUE |
| 23 | Ancestry gates | all YES (*architect-verified*) | TRUE — pin `1418b5bf2`, not `29d7845e4` |
| 24 | (revision 1) "field next to `min_interval_hours :497`" | non-default fields `:498-499` follow ⇒ import-time `TypeError`; trailing position is `:520+` after `consecutive_skips` `:519` | **WRONG — corrected (B1)** |
| 25 | (revision 1) "`_job_tasks` in `__init__`" vs "`__init__` protected" | contradiction; resolved by creating the dict in `start()` | **corrected (B2)** |
| 26 | (revision 1) "Leg B covers the next transition" | edge-triggered `_detect_transition`: a mid-delivery daemon death loses the CURRENT alert while the latch silences Leg B | **FALSE claim — corrected (B7 + N1)** |
| 27 | (revision 2) "`_run_one` = the body, verbatim" | the idle-gate `continue` at `:771` must become `return` — "verbatim" is impossible | **WRONG — corrected (A1/loop-2)** |
| 28 | (revision 2) "the pending is cleared when any surface reports `delivered=True`" | no step performed the clearing write; capture never satisfies `delivered=True` | **INCOMPLETE — corrected (N1a/N3)** |
| 29 | (revision 2) "the enumerator pins resolved policy/staleness" | revision 2's enumerator printed only call-site kwargs; the effective policy comes from `JOB_IDLE_POLICIES.get(name, …)` (`:615`) | **INCOMPLETE — corrected (N4a)** |
| 30 | (revision 2) "the room cap bounds the re-delivery" | the cap is an in-process counter and binds Leg A only; Leg B is not cap-bounded | **OVERSTATED — corrected (N2)** |

Count: **9 wrong/stale handover anchors** (#1, #2, #6, #7, #8, #13, #14, #15, #19) + 2 partials (#10, #12); plus 7 self-corrections (#24–#30).

---

## 9. IMPLEMENTATION-PLAN SHAPE (for the developer)

### 9.1 Files to touch (each with a one-line reason) — sequenced: probe leg FIRST, observability LAST

| Order | File | Change | Reason |
|---|---|---|---|
| 0 | `tests/unit/services/_enumerate_maintenance_jobs.py` **(new — the COMMITTED enumerator; §4.1.1's paste is the architect's DEFECTIVE DRAFT, superseded — see the §4.1.1 defect list)** + `tests/unit/services/fixtures/maintenance_jobs_baseline.json` **(new, generated at `e877d238db9ee364bb9648ec357afbb6abe89371` before any source edit)** | the enumerator + the **15 A + 15 B** baseline rows, the discovered file set (975), the registration files (8), the policy tables, the parsed constructor defaults and the sha256 digests (tamper-evidence over the lists) | re-runnable gate (B6/N4) — `--check` runs I1 |
| 1 | `daemon/services/maintenance.py` | trailing field `check_interval_seconds` at `:520+` (`consecutive_skips` is the field at `:519`); `MIN_CHECK_INTERVAL_SECONDS = 1.0`; `__post_init__` guard (A8); `register()` trailing kwarg + call-time validation (A1) + `bool` return with an ERROR log on refusal (A4); `_run_one` extraction of `:755-798` (`continue`→`return` at `:771`); `continue` after `:752`; `_job_loop` with the 30 s initial delay (A2) and the try/sleep discipline (A9); `_job_tasks` created in `start()` after `:699` inside a loud try/except (A3); cancel + house swallow in `stop()` before `:708-713` | the seam (§3.1) |
| 2 | `daemon/rag/health_probe.py` | move `_detect_transition` + the 1-in-N selector here verbatim; `RagHealthState` += `pending_notice: str = ""`, **`pending_since: int = 0` (whole-second epoch — INT, NOT `float` and NOT `str`: the loader coerces numerically only `bool` and `int`; a `float` default falls to the `str(value)` branch, reloads as a STRING and makes `now - pending_since` raise TypeError, skipping the clearing write — N-04, leader ruling 2026-12-21)**, and **`pending_clear_deferred: str = ""`** (the F-05 deferred-clear MARKER carrying the DELIVERED payload `"<kind>:<pending_since>"`: the next locked cycle clears the pending WITHOUT re-delivering, predicated on the N1a match, and no leg re-delivers a pending carrying it; STR because the loader's `str(value)` branch round-trips it exactly and a float would reload as a STRING anyway; the semantics are shared helpers in `daemon/rag/health_probe_ownership.py`; N1/N2/N5) | shared helpers (§2.5); E8 (§5.3 item 6) |

**Line-number convention note (row 2):** this document cites line numbers of the tree the design was written against, and they DRIFT as code lands above them. Cite the SYMBOL when precision matters — e.g. "the loader's `isinstance(default, bool)` branch", "`_as_bool`", "the `str(value)` branch" — and for current numbers read the code's own docstrings in `daemon/rag/health_probe.py`; do not re-derive them from this document.
| 3 | `daemon/rag/health_probe_ownership.py` **(new, ~90 lines)** | `resolve_state_path()`, `write_owner_heartbeat()` (epoch float, pid; loud on failure), `owner_lease_active()` (FAIL-OPEN, pid-liveness OR, hard-stale 300 s, age clamp ±5 s, reasons), `state_lock()` (`fcntl.flock`, non-blocking, no-op fallback) | the protocol (§5.3) |
| 4 | `daemon/services/rag_health_job.py` **(new)** | `build_rag_health_probe_executor(manager_getter, interval_s, …) -> async fn`: lock → load → one request (health via `to_thread`, HTTP only — A6 / fidelity 1-in-3 awaited) → `evaluate` → save (+`pending_notice` on an edge) → heartbeat → unlock → **deliver** → **re-lock → re-load → clear the pending if it still matches** (N1a) → save + heartbeat → events (3) + metrics (5); capture-only WARNING; never raises | the adapter |
| 5 | `daemon/manager.py` | one env-guarded `register(...)` between `:5546` and `:5619`, with the refusal handled (§2.1) | registration |
| 6 | `daemon/config.py` | `ServicesConfig.rag_health_probe_interval_seconds: float = 60.0` (env prefix UNKNOWN, not re-read) | E3 |
| 7 | `scripts/maintenance/rag_health_probe.py` | FAIL-OPEN lease check with reasons (`owner_lease`/`lease_unreadable`/`lease_stale`/`owner_dead`); `state_lock` around load→save; pending re-delivery + clearing write; import the two moved helpers; `--check-surfaces`; `--state-file` honoured — **AS BUILT (Stage 2a)**: the lease, the lock and the pending latch are IMPORTED from `daemon/rag/health_probe_ownership` (never re-implemented); the state path resolves through `resolve_state_path()` with `--state-file` winning; the delivery gate uses `pending_awaits_clear` (the marker COMPARES the pending), the locked branch clears a delivered pending with `clear_delivered_pending` (N1a) and a NON-matching marker with `clear_stale_marker`; the edge save sets `pending_notice`/`pending_since` (a whole-second epoch INT); the post-delivery re-lock is retried for a **BOUNDED** wait (0.2 s interval / 10 s total) and the stamp is taken **UNDER the lock**; **if the lock cannot be taken within the bound the stamp is SKIPPED — never an unlocked write** (a lost peer edge is not an acceptable trade for one bounded duplicate), so **Leg B never leaves a durable marker behind**: on a successful re-lock the pending is cleared in the same transaction, and on exhaustion the pending survives and is re-delivered **once** after the grace; the receipt reason is `pending_clear_deferred`; `RAG_HEALTH_CAPTURE_ONLY` is honoured on this leg too (with a loud stderr warning); the receipt keeps its documented key set and carries the lease regime in `reason` | Leg B side |
| 8 | `tests/manual/rag-health-probe/rag_health_probe_proof.py` — **the census-rule home** (the proof harness is DECLARED here and referenced BY PATH; only the RUNNER stays under `scripts/maintenance/`) | `--env-file` REQUIRED; LEG 8 (stand-down: fresh heartbeat / live pid / corrupt sidecar / held lock) and **LEG 9 (real send to the TEST room + the operator's ari-seat DM, capture OFF, from the unit's `ExecStart` path)**; the **global safety audit is scoped to LEG 1–8** (it will fail LEG 9 by design — N-07) — **AS BUILT (Stage 2a)**: `--env-file` is `required=True` with NO live default, and the DEAD live-candidate list (the repo `.env`, the live checkout's `.env`, `~/agents-ensemble/.env`) was removed, so the named env file is the ONLY source | rig proof (§5.4) |
| 9 | `tests/manual/rag-health-probe/ensemble-rag-health-probe.service` / `.timer` — **the census-rule home** (the unit pair is DECLARED here and referenced BY PATH; only the RUNNER stays under `scripts/maintenance/`); the unit's ExecStart is at `:79` | explicit `--state-file "${RAG_HEALTH_STATE_FILE}"`; **a SYSTEM-bus variant of the timer** (A18) — **AS BUILT (Stage 2a)**: the `--state-file` is passed explicitly, the SYSTEM-bus variant is DOCUMENTED in the unit header (`User=` + `Environment=HOME=` + `Environment=XDG_STATE_HOME=` — a deployment without them is NOT acceptable), the transitional kill switch `ENSEMBLE_RAG_HEALTH_PROBE_ENABLED=0` and the five deployment steps are documented in the unit comments, and the ExecStart repoint rules (A16) are stated there too. The variant is a DOCUMENTED BLOCK, not a third file: the lane's file set is the two unit files | A11, m |
| 10 | `daemon/services/rag_health_delivery.py` | `MAX_ROOM_POSTS_PER_HOUR` cap in `_deliver_ari_room` (E9, Leg A only); `RAG_HEALTH_TEST_ROOM_ID` override (j) | E9, B4 |
| 11 | `daemon/services/event_registry/catalog.py` | 3 `KindSpec` entries | events |
| 12 (LAST) | `daemon/services/metrics_query/wiring/wN.py` **(new)** + `adjudication.py` + `vocab.py` (+ `roster.py`) + `tests/unit/metrics/test_metrics_family_adjudication.py` | the 5-metric family (E13); **defer with an explicit statement if the door owner or the `== 31` pin blocks** — **AS BUILT (Stage 2b): DEFERRED.** The explicit statement is in **§2.3**; the blockers are the shared-SSOT census pin (`tests/unit/metrics/test_metrics_family_adjudication.py:592` `len(CATALOG_FAMILY_VERDICTS) == 31`, plus `len(full) == 15`, `len(partial) == 6`, the set equality and the band-coverage pin) and the `category` vocabulary collision with F23's anomaly vocabulary. **Neither the pin nor a `category` was edited.** The adapter's `_record_metrics` seam is a documented no-op. **The 3 EVENTS (row 11) WERE built.** | sequenced last |
| 13 | `docs/runbooks/rag-dependency-health-probe.md` | ownership protocol (incl. the clearing write, the grace window, at-least-once semantics), MANDATORY `RAG_HEALTH_STATE_FILE`, env names, receipt reasons, the deployment-order 5 steps (§9.5), the ExecStart repoint rules (A16), operator precheck, the SYSTEM-bus recommendation, the user-bus hole, Discord-only REST / no >2000 split / `agent_id="ari"` / room cap, `last_success_ts` wording | operator truth |
| 14 | `tests/unit/rag/test_rag_health_probe.py` | `:164` fix; M3 | a, b |
| 15 | `tests/unit/scripts/test_rag_health_probe_env.py` | per-variable scrub incl. `DATABASE_URL`; ambient-proof `:96` | c |
| 16 | `tests/unit/services/test_maintenance_fast_tick.py` **(new)** | M1, M1b, P1, I1, I1b, **I1c**, **I1c-sibling**, **I1d**, M5, post-start refusal pin, "16 registrations precede `start()`" pin, `__post_init__` guard, call-time validation (monkeypatch) | seam proof |
| 17 | `tests/unit/services/test_rag_health_job.py` **(new)** | adapter: one-request selection, offload, save-before-deliver with `pending_notice`, **post-delivery clearing write**, heartbeat, delivery with `manager.engine`, re-delivery (M6), capture-clears-pending (N3), events/metrics, capture-only WARNING, never raises, lock-busy skip | adapter proof |
| 18 | `tests/unit/scripts/test_rag_health_probe_ownership.py` **(new)** | M2 (injectable clock), M2b, M2c, pending re-delivery + clearing, receipt reasons | runner proof |
| 19 | `test/packs/rag_health_probe_engine_migration_unit_test.sh` **(new)** | RED/GREEN ceremony for M1–M6 | the tester's defined RED |

### 9.2 DB / migration question

**None.** No new SQLModel table ⇒ no `*.sql` file; no new row either (no `JobSpec` on the Engine Arc; no `maintenance_runs` rows; the latch is the existing state file; events are catalog code; the metrics family is registry code). Nothing to seed.

### 9.3 Test surface — which test proves what

| Test | Proves |
|---|---|
| `test_maintenance_fast_tick.py` | fast cadence (M1); main loop never runs it (M1b); default jobs untouched (P1); baseline invariance (I1) including the invisible policy edit (I1c), the invisible staleness-table edit (I1c-sibling) and the new-file registration (I1d); the one-token extraction (I1b); `stop()` swallow (M5); registration-order, post-start refusal, `__post_init__` and call-time validation pins |
| `test_rag_health_job.py` | reuse of core + delivery with `manager.engine`; one request per cycle; offload; save-before-deliver with `pending_notice` (`str`) and `pending_since` (**int**, whole-second epoch — N-04); **the post-delivery clearing write**; re-delivery (M6, incl. the forced re-lock-failure arm); **capture clears the pending** (N3); events/metrics; capture-only WARNING; never raises |
| `test_rag_health_probe_ownership.py` | stand-down on a fresh heartbeat / live pid (M2), on a held lock (M2b); FAIL-OPEN on a corrupt sidecar (M2c); receipt reasons; takeover without re-alerting; pending re-delivery + clearing |
| `test_rag_health_probe.py` (edited) | `:164` meaningful (M4); transport-branch pin (M3) |
| `test_rag_health_probe_env.py` (edited) | ambient-proof; exact allowlist |
| `test_metrics_family_adjudication.py` (**NOT edited — the 5-metric family is DEFERRED**, see §2.3; this file is also already RED on the base for an unrelated vocabulary drift — anomaly `021d9864`) | — (nothing to prove: no family was registered) |
| existing `test_rag_health_delivery.py`, `tests/unit/rag/` | unchanged behaviour after the two helper moves and the two new state fields (`pending_notice: str`, `pending_since: int` whole-second epoch — N-04) |
| proof harness LEG 8 / LEG 9 | end-to-end stand-down with the real runner; the real send to the TEST room (+ the operator's ari-seat DM attempt) from the `ExecStart` path |

### 9.4 Acceptance criteria (tester)

**Fresh-gate clause (F-01):** a **fresh reviewer** and a **fresh tester — NEITHER the implementer** — re-run §4.5 and §9.4 against the **FINAL TIP**, and their verdicts are recorded **together with the tip SHA**. The implementer's own green run is **not** acceptance evidence.

1. Mechanical table: `python3 -I tests/unit/services/_enumerate_maintenance_jobs.py <root> --check tests/unit/services/fixtures/maintenance_jobs_baseline.json --expect-added rag_health_probe` is **GREEN** — the live enumeration == the committed baseline (15 A + 15 B rows identical on the §4.5 compared fields) + exactly one new A row (**16**); name-set pin; `registration_files` and `policy_tables` identical; `files_scanned` a superset; every compared field that is NOT exempt resolves to a VALUE (no sentinel, no source proxy). The mutation recipes (I1, I1b, I1c, I1c-sibling, I1d) and their exact RED signatures are in §4.1; the phase-1 proof is `tests/unit/services/test_maintenance_fast_tick.py`.
2. Diffs: `maintenance.py` additions only outside the protected ranges (`__init__ :541-575`, `_loop :719-737`, `_is_due :1034-1061`, `JOB_IDLE_POLICIES :268-339`, `JOB_MAX_STALENESS_HOURS :354-357`, existing `register` params); the `start()`/`stop()` hunks additive around `:699` and `:708-713`; `manager.py` one additive hunk between `:5546` and `:5619`; zero diff in `daemon/rag/config.py`, `daemon/api.py:1245-1253`, `daemon/rag/__init__.py`.
3. Mutations: M1, M1b, M2, M2b, M2c, M3, M4, M5, M6, **I1c**, **I1c-sibling**, **I1d** RED; P1, I1, I1b GREEN unmutated. (The I1 recipes and their exact RED signatures are in §4.1; I1b's RED signature is the Phase-1 pytest assertion, not an enumerator rule.)
4. Observed cadence (dev daemon when available — optional under the no-boot fence, A13; P1 substitutes): state file `cycles` +6 ±1 over 6 min, `last_probe_at` fresh; the 14 other jobs' run cadence unchanged in the service log.
5. Ownership (**the daemon halves are OPERATOR-GATED — F-03**): dev daemon up ⇒ Leg B's receipt `skipped=true, reason=owner_lease`, zero RAG requests; dev daemon stopped **by the operator** (never the live daemon) ⇒ Leg B probes after ≈180–240 s (pid dead; the lease is checked before the pid test); corrupt sidecar ⇒ probes with `reason=lease_unreadable` (M2c); restart ⇒ Leg A takes over within one cycle; a latched outage is not re-alerted; a `pending_notice` IS re-delivered and then cleared (M6). **The lane's lease-evidence substitute is LEG 8** — a LEG 8 stand-down run **from the unit's own path** proves the lease read and `reason=owner_lease` **without** a daemon at all; the dev-daemon halves above are executed **by the operator** and are recorded as operator acts, never as implementer evidence.
6. **Alert semantics (N1c restated):** ONE alert **edge** per outage (one `alert_fired_at`, one `rag_health_alert_fired` event); any repeat **delivery** is bounded (≤1 per grace window per leg) and is RECORDED (receipt + `rag_health_notice_undelivered` + the delivery counter). The acceptance asserts edge-count == 1 and that any repeat is within the documented bound and appears in the receipts — it does **not** assert delivery-count == 1.
7. Rate: ≤1 request per cycle per leg; **~60 req/h aggregate while the lease is healthy**, **≤ ~120 req/h while the lease is degraded** (heartbeat-write failure / unreadable sidecar / dead owner) — the receipt reason evidences which regime applies; zero writes to the RAG host.
8. Observability (LAST): `GET /engine/events` (dev) lists the 3 kinds after a transition; the 5-metric family is present in the registry snapshot — **or the lane carries an explicit deferral statement naming the blocking pin/collision (E13)**; a failed surface yields `rag_health_notice_undelivered` + an ERROR log.
9. Boot gate: with `RAG_IS_REQUIRED=true` and the host unreachable the daemon still refuses to boot; with the probe disabled the daemon boots exactly as today.
10. Rig: LEG 1–8 pass with a fenced env file; the "never stop the live daemon" fence is stated; `--capture-only` and `RAG_HEALTH_CAPTURE_ONLY=1` both set on every non-LEG-9 run; **the capture file grows one line per surface per TRANSITION, not per cycle** (N3); the harness's **global safety audit is scoped to LEG 1–8** (it will fail LEG 9 by design — N-07); evidence carries verbatim: *"whether a daemon was running during the recorded proof runs is not establishable from the tree."* **The exit-code ruling (§5.4.1 (b)):** **LEG 1–8 decide the exit** — a `fail` **OR** a `not_proven` on any of them ⇒ **non-zero**; **LEG 9's operator-gated status is LOUD** (stdout + stderr + receipt + `proof_complete=false`) but **EXIT-NEUTRAL**, because the real send is an OPERATOR obligation — otherwise the full LEG 1–9 run could never exit 0 while that obligation is outstanding. **LEG 8's isolation (§5.4.1 (a)):** LEG 8 runs in its OWN `leg8/` tmp sub-directory (state file + capture file + env file + lock file), so "no lock file" is a real, attributable assertion rather than an order-dependent one — with the stated residual: a cross-leg lock leak into a SHARED directory is no longer detectable by LEG 8 (that needs the F3 path split).
11. **Real send (REQUIRED):** one real alert + one real recovery, capture OFF, synthetic transition (bad host, threshold 1 → good host), to a **TEST room only** (never production) **and an attempt at the operator's own ari-seat DM**, from the deployed unit's `ExecStart` path, daemon absence asserted (`ss -ltn`: no listener on the test `DAEMON_PORT`); the room posts visible in the test room; the seat outcome recorded; `pending_notice == ""` afterwards. **If the room is not configurable for a test target, the record states "room delivery UNPROVEN"; if the seat is not, "seat delivery UNPROVEN".** **The LEG 9 vocabulary (§5.4.1 (d)):** the leg's by-design status is the DISTINCT `operator_gated` — it is the only branch that sets that flag, so a FUTURE LEG 9 that swallowed a real error into `not_proven` would count as a harness leg and turn the exit non-zero; the exit-neutrality is bound to the by-design marking, not blanket.
    - **LEG 9 PRECONDITIONS (F-02) — the leg is NOT DISCHARGED unless all three hold:**
      **(a) NEW-SYMBOL PRESENCE** — `pending_notice`, `pending_since` and `RAG_HEALTH_TEST_ROOM_ID` are asserted **PRESENT ON THE EXECUTED PATH** (the very modules the unit executes). **If any is absent, the leg is NOT DISCHARGED — it is NOT a PASS.**
      **(b) NEVER INHERIT THE UNIT'S LIVE `--env-file`** — the run uses the **fenced dev env only** (mktemp FAKE_HOME, DSN at the dev DB); the unit's live env is never inherited.
      **(c) THE PROD-ROOM / PROD-LEDGER HAZARD, STATED EXPLICITLY (the approver's F-02 finding — not re-verified by the implementer, who is fenced off the stale tree):** the stale runner at `/home/nea/ensemble-src` contains **NO `pending_notice` and NO `RAG_HEALTH_TEST_ROOM_ID` (0 hits)** ⇒ executing it verbatim posts to the **PRODUCTION ari room** and writes the **PRODUCTION `notify_audit` ledger**, and its `pending_notice == ""` assertion is **VACUOUS** (the field does not exist there). **Until §9.5 step 2 (the checkout is advanced) the lane's dischargeable evidence is LEG 8, and LEG 9 is OPERATOR-GATED.**
12. **Deployment order (§9.5) — RE-SCOPED (F-04):** what the lane discharges is **the order is DOCUMENTED + step 3 (LEG 8 from the unit's own path) is EVIDENCED**; **steps 2/4/5 are TRACKED AS OPERATOR OBLIGATIONS** (advance the checkout or repoint `ExecStart` → promote → remove the kill switch), each carrying its owner and its evidence — the kill-switch removal is evidenced by the state file's `cycles` advancing. The implementer's acceptance does **not** require the operator steps to have been executed by the implementer.
13. Operator precheck (read-only, A7): `ENSEMBLE_NOTIFY_USER_ENABLED` not false; seat binding decrypts; an active ari room resolves (`--check-surfaces` exit 0) — else the acceptance records that the alert is exit-4-in-journal (Leg B) or an unread ring entry (Leg A).

### 9.5 DEPLOYMENT ORDER (the deployed timer runs a checkout this commission must never read) — five steps, no ambiguity (A15/A16)

The deployed unit executes `/home/nea/ensemble-src/.venv/bin/python /home/nea/ensemble-src/scripts/maintenance/rag_health_probe.py` (`tests/manual/rag-health-probe/ensemble-rag-health-probe.service:79`); the header (`:19-22`) hard-assumes that checkout, and that checkout is the stale detached tree. Landing on `origin/latest` does **not** put the lease/flock/pending-clearing code where the timer executes. **Mandatory order:**

> **0. INSTALL + ENABLE + START the timer (N-08 / F21 — the unit was NEVER installed).** Install the unit files, **enable and start** the timer (`systemctl --user enable --now ensemble-rag-health-probe.timer`, or the SYSTEM-bus variant below), and VERIFY it is armed (`systemctl list-timers` shows a NEXT elapse). **F21, stated plainly: on 2026-12-21 the unit was never installed ⇒ ZERO instrument coverage — the deployment is NOT complete until the timer is installed, enabled and running.**
>
> **1.** Set `ENSEMBLE_RAG_HEALTH_PROBE_ENABLED=0` on the daemon (Leg A does not exist yet). **2. [FRONT-DOOR / OPERATOR ACT]** Advance `/home/nea/ensemble-src` to ≥ the merge commit that carries this lane — **or** repoint the unit's `ExecStart` to the release tree. **3.** Verify from the unit's `ExecStart` path that the lease **and the deferred-clear marker** are present and working: `grep -c owner_lease <ExecStart script>` ≥ 1, `grep -c pending_awaits_clear <ExecStart script>` ≥ 1 (the runner's delivery gate honours the deferred-clear marker — a Leg B shipping WITHOUT it would pass an owner_lease-only check and then re-post every cycle), **and** a LEG 8 run from that path returns `reason=owner_lease` against a synthetic heartbeat. **4. [FRONT-DOOR / OPERATOR ACT]** Promote (Leg A arms). **5. [FRONT-DOOR / OPERATOR ACT]** Remove the kill switch — **evidenced by the state file's `cycles` advancing**, so Leg A is provably live; if step 5 is skipped, the goal is silently unmet and the kill-switch removal MUST be tracked as an open operator action until evidenced.
> **OPERATOR NOTE — `RAG_HEALTH_LOCK_DEGRADED_WARN_SECONDS=0` NO LONGER MEANS SILENT.** The degraded-lock WARNING's rate limit reads `0` as **NO LIMIT ⇒ ALWAYS WARN** (the conventional rate-limiter reading); it used to mean *"fully silent"*. **This is a behavioural change for anyone who set `0` expecting silence — they now get a warning on every degraded cycle.** The limiter rate-limits the **WARNING LINE** only: the `lock_degraded` reason still rides **every** degraded receipt, and the clear is still **refused** under a degraded lock. To go quiet, set an **explicit** period (e.g. `86400` = once a day). See `docs/runbooks/rag-dependency-health-probe.md` §3.
**The SYSTEM-bus timer variant MUST carry the daemon identity (N-02 — the plan's #1 damage mode):** a SYSTEM-bus unit runs as **root** by default, so without `User=<daemon uid>` **plus `HOME` and `XDG_STATE_HOME`** the latch files are created **root-owned** and the **shared latch SPLITS** (the daemon leg and the timer leg then write two different state files ⇒ a double alert on every new outage — F3, the most damaging mode). The variant therefore sets, at minimum:

```ini
[Service]
User=<daemon uid>
Environment=HOME=/home/<daemon user>
Environment=XDG_STATE_HOME=/home/<daemon user>/.local/state
```

and the runbook requires the **same** `RAG_HEALTH_STATE_FILE` for the daemon env and the unit (§5.3 item 5). **A SYSTEM-bus deployment without `User=` + `HOME` + `XDG_STATE_HOME` is NOT an acceptable deployment of this lane.**

**Repointing rules (A16):** the interpreter path `/home/nea/ensemble-src/.venv/bin/python` **may stay** if the dependencies are unchanged, but the **SCRIPT path must move** to the tree that carries the merge, and the moved runner **must import the core and delivery from that same tree** — the runner puts `REPO_ROOT` on `sys.path` (`:109-112`), so a moved script with a stale `daemon` package earlier on the path would import the OLD core. Verification: from the unit's environment, `python -c "import daemon.rag.health_probe as m, daemon.services.rag_health_delivery as d; print(m.__file__, d.__file__)"` must print paths inside the intended tree.

**Transitional damage, stated honestly:** if Leg A goes live while the runner is still stale (the kill switch removed before step 2/3, or the promote ordered wrongly), the stale runner **ignores the lease and the flock** ⇒ both legs probe (**≤ ~120 req/h** against a host with two outages today) **and the boot-window race is open ⇒ a DOUBLE ALERT is possible** — not merely a rate overrun. The kill switch is the only control that prevents that window; removing it before step 3 is the one ordering mistake that converts a rate overrun into a double alert. No data loss either way; the live install (`/home/nea/agents-ensemble`) is never touched by this lane — its `.env` path appears only as the unit's `EnvironmentFile`/`--env-file` operand (names only). **AS BUILT (Stage 2a):** the two unit files now CARRY this order in their own comments (the five steps, the transitional kill switch, the ExecStart repoint rules and the SYSTEM-bus identity block), so the operator reads it where the deployment happens; the operator-facing copy is `docs/runbooks/rag-dependency-health-probe.md` §12.

---

## 10. TRADE-OFF MATRIX — fast-lane options (5 axes) and the "Simple always better" test

| Option | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A. Per-job own-tick task inside MaintenanceService** | **Low** — one trailing field, one kwarg, one extracted method (one token changed), one small loop, start/stop additions; ~110 lines | Good — N light sleeping tasks; the main loop unchanged | Good — reuses `_is_due`/`_run_one`; cutover deletes it | **Low** — existing rows `None`; proven by M1/M1b/P1/I1/I1b/I1c/I1d/M5 | ~1 day + tests | **CHOSEN** |
| B. Lower the service-wide `check_interval_minutes` to 1 | Lowest | Poor — 15× wake-ups | Poor — one constant couples every job | **High — FAILS the gate** | minutes | Rejected |
| C. Engine Arc `IntervalTrigger(seconds=60)` + executor | Medium + Emperor arming | Good in principle | Good | **High now** — dormant; serial tick; 1,440 unbounded rows/day | lane + ceremony | Cutover target |
| D. Event-driven trigger | Medium | n/a | n/a | Wrong shape; dormant | — | Rejected |
| E. Timer only (status quo) | None | n/a | n/a | Fails the commission; user-bus coverage hole | — | Rejected |

"Simple always better" (Emperor 2026-11-17) applied to each extra:

| Extra | Required by | Verdict |
|---|---|---|
| Per-job own tick | the note (60 s, zero perturbation) | **keep** |
| `flock` on load→save **+ re-lock/re-load/clear after delivery** | the invariant "no double-alert storm" (N1a) | **keep** |
| Owner heartbeat + FAIL-OPEN lease + pid-liveness (300 s hard-stale) | rate discipline + single ownership; ≈180–240 s takeover after SIGKILL (lease checked before pid test) | **keep** |
| `pending_notice` + clearing write + ~300 s grace | truthfulness of "the alert arrives" across a mid-delivery daemon death; AT-LEAST-ONCE semantics | **keep** (E8 adopted, N1a/b/c) |
| Room-leg cap (Leg A only) | the uncapped always-surface on a flapping host (long-lived process) | **keep, scoped honestly** (E9/N2) |
| 3 events | the note (EVENTS) | **keep** |
| 5-metric family | the note (METRIC family) — heaviest extra | **keep, sequenced LAST; defer-with-statement if blocked** (E13) |
| 30 s fast-lane initial delay | the boot auto-test must not be followed seconds later by a probe hit | **keep** (A2) |
| Release-on-shutdown heartbeat | not required (pid-liveness covers shutdown and SIGKILL) | **drop** (A3 of loop 2) |
| Shared cross-process room-post counter store | not required (the lease + clearing write + grace already bound duplicates) | **drop** (N2, "Simple always better") |
| Per-surface pending (`pending_seat`/`pending_room`) | the "any surface clears" coarseness (A10) | **DEFER to v2** — disclosed in §12 F18 |
| Engine mirror `JobSpec` | not required | **drop** (E2) |
| DB-backed lease row | not required | **drop** |
| `maintenance_runs` audit rows for the probe | not required; 1,440 rows/day unbounded | **drop** |
| Config hot-reload of the cadence | not required | **drop** |

---

## 11. RULINGS

### 11.1 Recorded leader rulings (decided — do not re-litigate; carried in the final report as stated)

| # | Ruling | As recorded |
|---|---|---|
| **E1** | **Executing target = MAINT-CORE — YES, ON THE RECORD — CONFIRMED as recorded.** | Proceed on `MaintenanceService`. POK `polling-core-01`'s own text ("move it to the new core **if that can be done safely**") supports it; arming the Engine Arc is a global flip that also goes live for husk-recovery/supersession-reconcile, and the serial tick would stall every engine job. **CONFIRMED as recorded: Leg A registers on MAINT-CORE now; the Engine Arc is the CUTOVER TARGET (= E2).** It stays **Emperor-CONFIRMABLE with both branches** (the wording "if that can be done safely" admits the other reading) and it is **NOT an open blocker**. **It is NOT clearance to implement: Phase 1 remains gated on the leader's brief.** |
| **E6** | **Real send: TEST room only, never production**; the seat leg is attempted to the operator's own ari-seat DM (A17). | The REQUIRED acceptance item 11 sends one real alert + one real recovery to a test room (`RAG_HEALTH_TEST_ROOM_ID`); "room delivery UNPROVEN" / "seat delivery UNPROVEN" are recorded if either target is not configurable. |
| **E8** | **Adopted in-lane — with the clearing write (N1a), the ~300 s grace (N1b), AT-LEAST-ONCE semantics (N1c) and the `delivered OR captured` predicate (N3).** | `pending_notice` set at save, cleared by the delivery writer's post-delivery re-lock/re-load/clear step; either leg may re-deliver within the grace; the clear predicate is `delivered=True` OR `captured=True`. |
| **E9** | **CAP — binding Leg A only; Leg B is NOT cap-bounded** (N2 honest restatement). | `MAX_ROOM_POSTS_PER_HOUR` (default 4) in `_deliver_ari_room`; Leg B posts ≤1 room message per cycle. The duplicate-preventers are the lease, the pending-clearing write and the grace window. |
| **E13** | **Metrics: exactly the 5 the commission names + 3 events, SEQUENCED LAST; defer-with-statement if the shared-SSOT family-count pin (`== 31`, `:592`) or the `category` vocab collision blocks.** | The ALERT path is the load-bearing early warning, not the metric. |

### 11.2 Open Emperor rulings (each with what I would do under each answer)

| # | Ruling | Under YES | Under NO |
|---|---|---|---|
| **E2** | Observability-only mirror on the Engine Arc now (a `JobSpec` with `service_tag="rag_health_probe"`, no executor, like disk-watchdog)? | ~40 lines mirroring `disk_watchdog/engine_job.py:40-102`; +1,440 `SKIPPED_SHADOW` rows/day. | Nothing on the engine until the cutover commission (my recommendation). |
| **E3** | Cadence: a managed config field, a constant, or a DB-backed key? | `ServicesConfig.rag_health_probe_interval_seconds` (default 60, restart-applied, env-overridable — the house pattern; my recommendation). | A named constant in the adapter. (A DB-backed managed key would be a new primitive for MAINT-CORE; I would not build it here.) |
| **E4** | Leg A's alert channel: the runner's delivery transport, or the gateway `_notify_user_impl` path? | Keep `deliver_rag_health_notice` — one transport on both legs (my recommendation). | Switch Leg A to `notify_user._notify_user_impl` (disk-watchdog precedent; needs a resolved seat binding + RUNNING adapter; a second transport to prove). Never the event registry as the alert channel. |
| **E5** | Leg B's lifetime: forever as the daemon-down safety net, or retired once Leg A proves stable? | Keep forever; the lease keeps it silent while Leg A is alive. | Retire after an agreed window — accepting that the next `RAG_IS_REQUIRED` boot refusal (336 on 2026-12-21) has no out-of-daemon detector. I advise against. |
| **E7** | `engine_runs`/`maintenance_runs` have no prune path (`models.py:342-343`; shadow observers ≈2,950 rows/day). Commission a retention lane? | A separate commission. | Unbounded growth continues (pre-existing; this lane adds 0 run rows). |
| **E10** | Engine defects found by name (serial tick; cancel-policy lock release → overlap; `DEDICATED_EXECUTOR` async asymmetry; inert enable tiers; `USE_ENGINE` derivation drift). Commission a fix lane? | A dedicated engine-hardening lane (anomalies `0f6f8511`, `7386da6e`). | They remain; the cutover commission must carry them as prerequisites. |
| **E11** | Scope: this probe only, or also the remaining legacy per-service timers (a programme)? | Surgical (my recommendation). | A programme with its own gate. |
| **E12** | `RAG_IS_REQUIRED` exposure — **closed by the Emperor's ruling ("leave it")**; recorded, no action. | — | — |

---

## 12. WHAT WOULD MAKE THIS DESIGN WRONG (falsifiers) + residual risks

| # | Falsifier / risk | Mitigation or honest UNKNOWN |
|---|---|---|
| F1 | If `register()`'s signature is pinned by an existing test, the trailing kwarg breaks it. | UNKNOWN — the developer greps `register(` in `tests/unit/services/test_maintenance*` first; fallback: `register_fast()`. The return-type change to `bool` is source-compatible for existing callers. |
| F2 | If `asyncio.to_thread(probe_health)` starves under load, the cycle stalls. | One short thread per 60 s is negligible; fidelity is awaited natively. |
| F3 | **Most damaging mode:** if the daemon's env and the timer's env resolve different state paths, the lease never stands Leg B down (120 req/h) and the latch splits (double alert on every new outage). | `RAG_HEALTH_STATE_FILE` is **MANDATORY in the runbook** (A11), honored by both legs; acceptance 5 proves it on dev. UNKNOWN whether the live env sets `XDG_STATE_HOME`. |
| F4 | If the approver reads the own-tick task as "a second scheduler". | One service, one main loop, reused `_is_due`/`_run_one`; the leader prescribed this shape. Fallback: 15-min cadence or timer-only. |
| F5 | If delivery is called with the daemon's engine during shutdown (pool disposed), delivery fails. | Never raises; recorded `delivered=false` with `pending_notice` left set ⇒ the peer re-delivers after the grace (E8). **Claim corrected:** Leg B does not cover a mid-delivery daemon death *by edge detection* — it covers it *only because* `pending_notice` is set and the grace expires. |
| F6 | `RoomChatService`'s per-room lock cache is per event loop. | n/a in-daemon (same loop); Leg B is one-shot per process. |
| F7 | The RAG host's behaviour under a real fault is unmeasured (`HANDOFF.md:106-107`). | Honest UNKNOWN; threshold 3 is the landed value; acceptance 11 observes a real transition end-to-end (to a test room). |
| F8 | If `ENSEMBLE_NOTIFY_USER_ENABLED=0` on live, the chat leg is dead on both legs. | Room leg + ledger carry the alert; per-surface outcome visible; precheck 13. UNKNOWN whether set on live. **The SEAT wire stays unproven unless LEG 9's DM attempt succeeds** (A17) — acceptance 11 records "seat delivery UNPROVEN" otherwise. |
| F9 | The live prod ari-room APPEND path and the live `source_configs` Fernet blob were never exercised (`HANDOFF.md:100-103`). | UNKNOWN; acceptance 11 proves the room path against a **TEST** room on the dev DB, never prod. |
| F10 | The harness's `--env-file` LIVE default + a dropped `--capture-only` would write prod ledger rows and post to the prod room. | Fold-in f + fenced env + env-level capture fence. |
| F11 | Engine defects bite the future cutover. | Reported by name (E10). |
| F12 | Run-table growth is pre-existing and not worsened. | E7. |
| F13 | "Reuse battle tested engine" could be read as the Engine Arc. | E1 recorded with both readings. |
| F14 | The deployed timer runs the stale detached tree's runner (`tests/manual/rag-health-probe/ensemble-rag-health-probe.service:79`); a promote before the checkout advances leaves Leg B without the lease/flock. | §9.5's five-step order + acceptance 12; transitional damage is a possible **DOUBLE ALERT** (A15), not merely a rate overrun. |
| F15 | New state fields (`pending_notice`, `pending_since`) vs old state files. | *Architect-verified:* `load_state` is per-field tolerant (`:276-277`); old files load with defaults; string defaults coerce via `"" if value is None else str(value)` (`:288-289`; the `str(value)` is at `:289`), and ONLY `bool` (`:281`) and `int` (`:283`) defaults are coerced numerically. **That is exactly why `pending_since` MUST be declared `int` (whole-second epoch) — not `float`, and not `str` (N-04, leader ruling 2026-12-21): a `float` default falls to the `str(value)` branch, reloads as a STRING, and the grace comparison raises TypeError, skipping the clearing write.** |
| F16 | A wedged daemon (pid alive, job not running) silences Leg B until the hard-stale bound. | Bounded at **300 s** (A12 supersedes the earlier 900 s); the alert delay in that mode is ≤5 min + threshold; stated, accepted. |
| **F17** | **A corrupt latch file returns DEFAULTS** (`load_state` `:256-273`: corrupt → defaults) ⇒ an ongoing outage looks NEW ⇒ a **duplicate alert** for the same outage, plus a possible spurious recovery edge. | Not fixable without a second durable store; disclosed. Mitigation: the state write is atomic (`:302-336`) so corruption is unlikely; the `alert_active` latch is re-armed from nothing ⇒ expect one duplicate alert per corruption event, bounded by the streak threshold. |
| **F18** | **The pending clears on ANY surface's success** ⇒ a successful room post discards a failed SEAT DM, which is never retried. | Disclosed (A10). The refined fix is per-surface pending (`pending_seat`/`pending_room`, kill-switch-disabled surfaces excluded) — **deferred to v2**; until then, one failed DM is lost while the room post stands in for it. |
| **F19** | The delivery module's `to_thread` DB calls hold the daemon's sync engine; at shutdown they are not interruptible (the same class as anomaly `7386da6e`). | Bounded by the shutdown order (the maintenance stop at `manager.py:18535` precedes `dispose_db_pools`) and by the delivery timeouts; the probe's own thread is HTTP-only (A6) so it cannot race the pool disposal. |
| **F20** | A fast-task **spawn failure** leaves the probe unowned for the process lifetime (retried only on restart). | Disclosed (A3): the failure is LOUD (ERROR log + `job_metrics()` entry); Leg B covers it as redundant probing (it cannot stand down — no heartbeat is written ⇒ no owner). |
| **F21** | The **user-bus deployment hole** is incident-relevant: during a logout the daemon may be crash-looping **and** Leg B is blind — the 2026-12-21 window had **ZERO instrument coverage** (the unit was never installed either). | The runbook now recommends a **SYSTEM-bus** timer (fold-in m) as the deployment that survives logout; the incident consequence is stated here explicitly rather than as a coverage footnote. |
| **F22** | The lease's own failure modes are silent unless the receipt is read (A11). | The receipt carries `owner_lease` / `lease_unreadable` / `lease_stale` / `owner_dead`; a heartbeat-write failure logs ERROR and emits `lease_degraded`; acceptance 7 treats the rate as **conditional on the regime** evidenced by the receipt. |
| **F23** | **A post-delivery re-lock FAILURE (F-05) leaves the pending set** | **CLOSED in-process** (§5.3 item 4): the delivered payload is kept in memory, the next LOCKED cycle persists the marker `pending_clear_deferred="<kind>:<since>"` and clears the pending WITHOUT re-delivering (only if it still matches the delivered payload). No leg re-delivers a marker-carrying pending. **The dangling-marker case is CLOSED too (code residual, iteration 3):** the gate COMPARES the marker against the file's pending, and a non-matching marker is cleared as stale (`clear_stale_marker`) so the fresh pending is delivered normally — a marker can never permanently suppress the alert channel. **Residual, precisely scoped:** (i) a peer running OLD code that does not know the marker (deployment order, §9.5 step 2) and (ii) the RESTART window (a process death between the successful delivery and the next locked cycle ⇒ one bounded re-delivery by the next process, bounded by the room cap and the seat ledger). Neither is closed by a deployment action; both are stated, not hidden. **LEG B (Stage 2a, as built — the lock discipline):** Leg B is ONE-SHOT, so the in-memory payload cannot survive — it stamps the DURABLE marker itself (`mark_pending_delivered`, N1a-guarded). **THE STAMP IS ATTEMPTED UNDER THE LOCK, WITH A BOUNDED RETRY** (the re-lock is polled: 0.2 s interval, 10 s total budget — the peer's hold spans its own HTTP request, so a single attempt is not enough). **IF THE LOCK CANNOT BE TAKEN WITHIN THE BOUND, THE STAMP IS SKIPPED — NEVER AN UNLOCKED WRITE:** the pending survives without a marker and the next process re-delivers it ONCE after the grace (a bounded duplicate — the accepted trade). The rejected alternative was an unlocked read-modify-write of the whole state file: atomic and self-healing, but it can clobber the peer's concurrent update, and that update is a fresh alert/recovery edge ⇒ a **LOST alert**, not a duplicate. **A bounded duplicate is acceptable; a lost alert is not.** |
| **F24** | **The `--check-surfaces` precheck reaches into the delivery module's private resolvers** (`_instance_repo`, `_resolve_ari_seat`, `_source_repo`, `_decrypt_credentials`, and `notify_user._resolve_bounds`) — Stage 2a, Leg B. | The delivery module was NOT editable by this lane (it belongs to the sibling/Stage-1), and the precheck must NOT re-implement the resolution. The private reach is the least-duplication option and it is READ-ONLY; the risk is a rename in the delivery module breaking the precheck (it would surface as a loud exit 1, never as a silent wrong answer). The alternative — a public resolution API in the delivery module — is the v2 shape. |
| **F25** | **The runner's `--state-file` argument and the systemd `${RAG_HEALTH_STATE_FILE}` expansion** can disagree, or the expansion can yield an empty value. | The runner's own resolution is the fallback (`--state-file` → `resolve_state_path()` → the env → the core's default), and an EMPTY `--state-file` is falsy ⇒ it falls back to the shared resolution. The runbook makes `RAG_HEALTH_STATE_FILE` MANDATORY for the daemon env and the unit, and the unit passes it explicitly. The remaining ambiguity (an unset variable ⇒ an empty argument) is a usage error (exit 2), never a silent wrong path. |

---

## Appendix — evidence index

- Worker A (data-flow-design, `7052149b`): Q0, dormancy/arming, events, metrics ceremony, executor contract, serial tick.
- Worker B (structural-design, `e20eeed7`): enumerator + verbatim output, BEFORE/AFTER, own-tick seam, run-record/retention, `register()` signature, env-flag pattern.
- Worker C (resilience-design, `0495bfe7`): probe/delivery API, in-daemon alert channels, metrics-door 503, boot gate, Leg B units + LEGs 1–7, anchors (a)–(d), capture-only DB-free, receipt/state shapes, disk-watchdog precedent, job-fn contract.
- Reviewer [reviewer]: loop-1 B1–B9/A1–A15, loop-2 N1–N4/A1–A19, the `manager.stop()` steps loop, capture-return lines `:1544-1553`, harness default `:1936-1938`, family-count pin `:592`.
- Anomalies filed: `0f6f8511` (inert enable tiers), `7386da6e` (cancel-policy overlap; serial tick; executor asymmetry).
- Architect-verified directly: tip/porcelain/branch; ancestry of `19e0572d0`, `3ffc46c8c`, `29d7845e4`, `b55c5e661`, `df0affdf9`, `1418b5bf2`; `1418b5bf2` = `health_probe.py` +2/−2 and `29d7845e4` = HANDOFF +249; `health_probe.py:364-372` pin lines, `:105`; `load_state` `:246-290` per-field tolerance; `maintenance.py:493-525` field order (`consecutive_skips` `:519`), `:566-586`, `:678-737` (start/stop/loop), `:738-800` (`_run_pending_jobs`, `continue` `:771`, tick-abort `:731-734`); `manager.py:5614-5622` unguarded `start()` call.

---

## CHANGE LOG — revision 2 (review loop 1: NEEDS-REVISION → amended in place)

### Blocking

| # | Section(s) changed | Fix now in the document |
|---|---|---|
| **B1** | §0 D4, §3.1 step 1, §3.2, §9.1 row 1, §8 #24 | `check_interval_seconds` is a **TRAILING field after `consecutive_skips` (`:519`)** at `:520+`, never next to `min_interval_hours` (`:497`) — the non-default `last_run`/`execute_fn` (`:498-499`) follow it. |
| **B2** | §2.1 last bullet, §3.1 step 6, §4.5 item 2, §9.1 row 1 | `_job_tasks` is created **in `start()`** (no `__init__` hunk — `__init__ :541-575` stays protected); `_task` created first (`:699` unchanged); job tasks spawn inside a logging try/except because `manager.py:5619` is unguarded. |
| **B3** | §3.1 step 7, §6 (new M5), §9.4 item 3 | `stop()` awaits cancelled job tasks with the house swallow (`try/except asyncio.CancelledError: pass`, mirrors `:708-713`); the `manager.stop()` steps-loop consequence stated; **M5** = remove the swallow → the `stop()` sentinel test goes RED. |
| **B4** | §0 D11, §2.4, §5.4, §7 (j), §9.1 rows 8/10, §9.4 item 11, §11.1 E6 | REQUIRED acceptance item 11: one real alert + one real recovery, capture OFF, synthetic transition, to a **TEST room only**, from the deployed unit's `ExecStart` path, daemon absence asserted; "wire delivery UNPROVEN" recorded if no test target is configurable. |
| **B5** | §3.1 step 2, §6 M1 | `MIN_CHECK_INTERVAL_SECONDS = 1.0` module constant (patchable in tests); M1 runs with the floor monkeypatched to 0.05. |
| **B6** | §4.1, §4.5 item 1, §6 I1, §9.1 row 0 | The enumerator + a JSON baseline fixture (15 A + 15 B rows) are the lane's FIRST commit, generated at `e877d238d` before any source edit; I1 asserts 16 A rows / name-set baseline ∪ {probe} / 15 B rows. |
| **B7** | §0 D7, §2.5, §5.3 items 2–3 and 6, §6 (M2c, M6), §7 (g), §11.1 E8/E9, §12 F5/F15/F16 | Lease reader is **FAIL-OPEN**; sidecar `ts` is epoch float; pid-liveness OR-condition; release heartbeat dropped; **E8 adopted**: `pending_notice`/`pending_since` set at save, cleared on a delivered surface, re-delivered by either leg; **E9 = CAP**; the false "Leg B covers the next transition" claim replaced (§8 #26). |
| **B8** | §0 D10, §5.2, §5.4, §9.4 item 12, **§9.5**, §12 F14 | Deployment-order rule; transitional safety; LEG 8 run from the unit's path as the verification. |
| **B9** | §2.3, §5.2, §5.4, §7h, §11, §12 F9 | Body refs re-pointed (canary → E6, metrics → E13, retention → E7); new recorded row **E13**. |

### Advisory (loop 1)

| # | Disposition | Section changed / reason |
|---|---|---|
| A1 | **APPLIED** | §3.1 step 3, §3.2, §4.5 item 2, §6 I1b, §8 #27 — "statements identical except `continue`→`return` at `:771`", pinned by I1b. |
| A2 | **APPLIED** | §3.1 steps 4–5 — `_job_loop` catches `Exception` only; no new try/except in `_run_pending_jobs`; tick-abort `:731-734` kept. |
| A3 | **APPLIED** | §5.3 items 2–3, §10 — release heartbeat dropped; `os.kill(pid,0)` OR-condition; takeover ≈180–240 s after SIGKILL (lease checked before pid test). |
| A4 | **APPLIED** | §5.3 items 2 and 4 — epoch-float `ts`; parse failure ⇒ NO OWNER; sidecar/lock paths derived from the resolved state path. |
| A5 | **APPLIED** | §2.1, §3.1 step 8, §9.1 row 16 — post-`start()` fast registration refused; "all 16 registrations precede `start()`" pinned. |
| A6 | **APPLIED** | §0 D6, §2.3 (5 metrics), §2.4 (3 events), §9.1 row 12 (LAST), §11.1 E13 — `category` collision resolved with the door owner first; defer-with-statement fallback. |
| A7 | **APPLIED** | §7 (k), §9.1 row 7, §9.4 item 13 — `--check-surfaces` precheck. |
| A8 | **APPLIED** | §6 — M3 imports the constant, asserts `== 120`, no `"..."` under the cap; injectable clock; M2c, M5, M6 added. |
| A9 | **APPLIED** | §7 — a/b/c DO (scrub includes `DATABASE_URL`), d STATE-only, e/h DEFER, f DO. |
| A10 | **APPLIED** | §2.6, §7 (i), §9.1 row 4 — WARNING when `RAG_HEALTH_CAPTURE_ONLY` is in the daemon env. |
| A11 | **APPLIED** | §5.2, §5.3 item 5, §9.1 row 13, §12 F3 — `RAG_HEALTH_STATE_FILE` MANDATORY. |
| A12 | **APPLIED** | §2.6 — `last_success_ts` = "job ran", not "RAG healthy". |
| A13 | **APPLIED** | §4.5 item 5, §9.4 item 4 — dev-daemon observation optional; P1 substitutes. |
| A14 | **APPLIED** | Title retitled; §5.4(c) carried verbatim into §9.4 item 10. |
| A15 | **APPLIED** | §2.4, §9.1 row 13 — runbook carries Discord-only REST, no >2000 split, `agent_id="ari"`, room cap. |

---

## CHANGE LOG — revision 3 (review loop 2: NEEDS-REVISION, narrow — 4 document edits)

### Blocking

| # | Section(s) changed | Fix now in the document |
|---|---|---|
| **N1** | §0 D7, §2.6, §5.3 items 4 and 6, §6 (M6), §9.1 rows 3–4/7/17, §9.4 items 6/10, §10, §12 F5, §8 #28 | **(a)** The delivery writer RE-TAKES the flock after delivery, RE-LOADs the state and clears `pending_notice`/`pending_since` **only if the re-loaded pending still matches the payload just delivered**, then saves + writes the heartbeat (§5.3 item 4/6, §9.1 row 4 step "deliver → re-lock/re-load/clear"). **(b)** A **~300 s grace** on `pending_since` (`RAG_HEALTH_PENDING_GRACE_SECONDS`) so the peer does not re-deliver inside the writer's delivery window (§5.3 item 6). **(c)** **AT-LEAST-ONCE** semantics stated in §2.6 and §5.3, with acceptance 6 restated as "ONE alert **edge**; repeat deliveries bounded and recorded" (§9.4 item 6). The lock-release rationale no longer claims the peer stays silent — the grace window does that (§5.3 item 4). |
| **N2** | §0 D7, §2.4 (cap scope), §5.3 item 6, §10, §11.1 E9 | The cap binds **Leg A only**; the honest statement is recorded verbatim: *"Leg B is not cap-bounded — ≤1 room post per cycle; the lease + the pending-clearing write + the grace window are the duplicate-preventers."* No shared counter store is introduced (leader ruling, "Simple always better"). |
| **N3** | §5.3 item 6, §6 M6, §9.4 items 6/10, §2.6 | The clear predicate is **`delivered=True` OR `captured=True`** — capture is the evidence sink: in rig mode the pending clears on the first capture, so the capture file grows one line per surface per **transition**, not per cycle (§9.4 item 10). |
| **N4** | §4.1 (contract), **§4.1.1 (inline source)**, §4.2 (effective-policy columns), §6 (I1c, I1d), §9.1 row 0, §9.4 item 1 | (a) The enumerator resolves the **EFFECTIVE** policy/staleness by AST: call-site kwarg → `JOB_IDLE_POLICIES`/`JOB_MAX_STALENESS_HOURS` by name → `register()` signature default → the `MaintenanceJob` constructor default (`:615`); unresolved ⇒ `"UNRESOLVED"` ⇒ gate failure. (b) Files are **GLOB-discovered** (`daemon/**`, `scripts/**`) and the discovered set is recorded in the fixture. (c) Two new I1 mutations: **I1c** flip `JOB_IDLE_POLICIES["checkpoint_cleanup"]` → `UN_GATED` (invisible at every call site) and **I1d** add a registration in a NEW file. The enumerator's exact source is pasted inline (§4.1.1) for verbatim commit as the lane's first commit. |

### Advisory (loop 2)

| # | Disposition | Section changed / reason |
|---|---|---|
| A1 | **APPLIED** | §3.1 steps 2–3 — validation reads the module global **at call time** (`check_interval_seconds < MIN_CHECK_INTERVAL_SECONDS`) so M1's monkeypatch takes effect; a `__post_init__` guard (A8) covers direct construction. |
| A2 | **APPLIED** | §0 D4, §2.2, §3.1 step 6, §9.1 row 1 — the fast lane sleeps **30 s** before its first cycle, so the first probe request does not land seconds after `auto_test_rag()` (`api.py:1249`). |
| A3 | **APPLIED** | §3.1 step 7, §12 F20 — a spawn failure is LOUD (ERROR log + `job_metrics()` entry) and its consequence (the probe unowned for the process lifetime; Leg B covers only as redundant probing) is disclosed. |
| A4 | **APPLIED** | §2.1, §3.1 step 9 — `register()` returns `bool` and logs ERROR on refusal; the caller checks it. |
| A6 | **APPLIED** | §2.1, §9.1 row 4, §12 F19 — the probe's `to_thread` worker is **HTTP-only** (bounded by the 10 s httpx timeout) so it can never race `dispose_db_pools`. |
| A8 | **APPLIED** | §3.1 step 3 — `MaintenanceJob.__post_init__` rejects a non-finite / below-floor interval (and a non-positive `min_interval_hours` with a fast interval), so a direct construction cannot busy-loop. |
| A9 | **APPLIED** | §3.1 step 6 — `_is_due`/`_run_one` INSIDE the try, `asyncio.sleep` OUTSIDE (M5's propagation depends on it). |
| A10 | **APPLIED** | §5.3 item 6, §10 (per-surface pending → v2), §12 F18 — "any surface clears the pending" ⇒ a room success discards a failed seat DM, which is never retried; disclosed, refinement deferred. |
| A11 | **APPLIED** | §5.3 items 2–3, §2.6, §9.4 item 7, §12 F22 — the heartbeat-write failure is LOUD (`lease_degraded`); the receipt carries `owner_lease`/`lease_unreadable`/`lease_stale`/`owner_dead`; \|age\| is clamped to ≤5 s; §2.6's rate claim restated **conditionally** on the lease regime. |
| A12 | **APPLIED (ruling)** | §5.3 item 3, §12 F16 — `RAG_HEALTH_OWNER_HARD_STALE_SECONDS = 300` (the 900 s bound is dropped); pid-liveness stays the OR-condition (≈180–240 s takeover, lease checked before pid test). |
| A13 | **APPLIED** | §12 **F17** — a corrupt latch file returns defaults ⇒ the outage looks new ⇒ a duplicate alert + a possible spurious recovery edge; disclosed, not fixable without a second durable store. |
| A15 | **APPLIED** | §9.5 (five-step order, kill-switch removal evidenced by `cycles` advancing), §9.4 item 12, §12 F14 — the transitional damage is stated as a possible **DOUBLE ALERT**, not merely a rate overrun. |
| A16 | **APPLIED** | §9.5 (repointing rules) — the interpreter path may stay if deps are unchanged, but the **SCRIPT path must move** and the moved runner must import the core/delivery from the **same tree** (the runner puts `REPO_ROOT` on `sys.path`, `:109-112`); the `__file__` verification one-liner is given. |
| A17 | **APPLIED (ruling)** | §7 (l), §9.4 item 11, §11.1 E6, §12 F8/F9 — the seat leg is attempted to the operator's own ari-seat DM in LEG 9; if not configurable, "seat delivery UNPROVEN" is recorded beside the room proof. |
| A18 | **APPLIED** | §5.2, §7 (m), §9.1 row 9, §12 **F21** — the user-bus hole's incident consequence is stated (a crash-looping daemon **and** a blind net ⇒ ZERO coverage, as on 2026-12-21) and a **SYSTEM-bus** timer becomes the recommended deployment. |
| A19 | **APPLIED** | §8 #27 added, so the change-log pointer for A1 resolves (the "verbatim" claim was wrong: the `continue`→`return` token). |
| A5, A7, A14 | **APPLIED (loop 1; unchanged)** | §3.1 step 9, §7 (k), title/§5.4(c). |

---

## CHANGE LOG — review round 3 (approver iteration-001 REJECTED + independent verifier PASS-WITH-FINDINGS) — folded into the lane's FIRST commit

**No redesign.** Every item below is a DOCUMENT edit except the two the independent verifier raised against the enumerator's CODE (F1/F2), which changed the enumerator and the fixture it produced. The lane's first commit is **amended**, never supplemented.

### Blocking (approver iteration-001)

| # | Section(s) changed | Fix now in the document |
|---|---|---|
| **F-01** | §4.5 preamble, §9.4 preamble | **Fresh-gate clause:** a fresh reviewer and a fresh tester — **neither the implementer** — re-run §4.5 and §9.4 against the **FINAL TIP**, and their verdicts are recorded with the tip SHA. The implementer's own green run is not acceptance evidence. |
| **F-02** | §9.4 item 11, §5.4 (the real send) | **LEG 9 carries THREE preconditions** — (a) `pending_notice` / `pending_since` / `RAG_HEALTH_TEST_ROOM_ID` asserted PRESENT ON THE EXECUTED PATH (absent ⇒ **NOT DISCHARGED**, not a PASS); (b) the run **never inherits the unit's live `--env-file`** (fenced dev env only); (c) the **prod-room / prod-ledger hazard stated explicitly** (the stale runner has 0 hits for the two new symbols ⇒ it posts to the PROD room, writes the PROD ledger, and its `pending_notice == ""` is vacuous) ⇒ until §9.5 step 2 the dischargeable evidence is **LEG 8** and LEG 9 is **OPERATOR-GATED**. |
| **F-03/F-04** | §9.4 item 5, §9.5 steps 2/4/5, §9.4 item 12 | The daemon halves of acceptance 5 are **OPERATOR-GATED**, with **LEG 8** named as the lane's lease-evidence substitute; §9.5's steps 2/4/5 are labelled **FRONT-DOOR / OPERATOR ACTS**; acceptance 12 is re-scoped to "the order is documented + step 3 (LEG 8 from the unit's path) evidenced; steps 2/4/5 are tracked as operator obligations". |
| **F-05** | §5.3 item 4, §6 (M6), §12 (**F23** added) | The **post-delivery re-lock FAILURE path is DEFINED**: do **NOT** clear, record `pending_clear_deferred`, retry the clear next cycle, delivery not rolled back. Because **Leg B is NOT cap-bounded**, a sustained outage whose delivery SUCCEEDED can still produce repeated room posts — stated as **F23**; **M6** gains the forced re-lock-failure arm. |
| **N-02** | §9.5 (new paragraph) | The **SYSTEM-bus timer variant MUST carry `User=<daemon uid>` plus `HOME` and `XDG_STATE_HOME`** — without them the latch files are root-owned and the shared latch **SPLITS** (the plan's #1 damage mode, F3). A SYSTEM-bus deployment without them is not acceptable. |
| **N-04** | §5.3 item 6, §9.1 row 2, §6, §9.3, §12 F15 | `pending_since` is declared **`int = 0` (whole-second epoch) — NOT `float`, NOT `str`** (leader ruling 2026-12-21, superseding the earlier "float epoch" instruction): the loader coerces numerically only `bool` and `int`; a `float` default falls to the `str(value)` branch, reloads as a STRING and makes the grace comparison raise TypeError, **skipping the clearing write**. **The shared loader is NOT changed** (probe core, shared by both legs). The reason is stated inline at every declaration site. **Update (iteration 3):** the deferred-clear marker `pending_clear_deferred` is declared **`str = ""`** carrying `"<kind>:<pending_since>"` — the DELIVERED payload, so any leg can predicate its clear on a still-matching pending (N1/N2) via the shared helpers in `daemon/rag/health_probe_ownership.py` (N5). **The gate COMPARES** (a non-matching marker never suppresses delivery and is cleared as stale — self-healing), and an unparseable marker is treated as absent (fail-safe: a bounded duplicate, never a stuck pending). In-process the deferral is CLOSED; §12 F23 carries the precisely scoped residual (old-code peer; restart window). |
| **N-07** | §5.4, §9.4 item 10, §9.1 row 8 | The proof harness's **global safety audit is scoped to LEG 1–8** — it will fail LEG 9 by design; LEG 9 is audited by its own three preconditions instead. |
| **N-08** | §9.5 (new step 0) | **INSTALL + ENABLE + START the timer** is now step 0 of the deployment order — F21: on 2026-12-21 the unit was never installed ⇒ ZERO instrument coverage; the deployment is not complete until the timer is installed, enabled and running. |
| **anchor** | §2.1 | The `MaintenanceJob` construction range is corrected `:605-618` → **`:607-622`** (no other occurrence in the document). |
| **Leg-B boundary** | §5.1 (one statement) | **Leg B detects RAG-HOST health, NOT daemon liveness** — stated once, plainly, and it must not appear elsewhere. |
| **§4.1.1 status** | §4.1.1 | The enumerator was **NEVER EXECUTED BY THE ARCHITECT**; the §4.2/§4.3 BEFORE tables are **architect-reported, pending verification at the pristine tip**, and **commit #1 is what verifies them** (15 A / 15 B, 975 files, 8 registration files — CONFIRMED). The named defect list is kept and the two verification findings (F1/F2) are added as **closed** items. |
| **E1** | §11.1 | E1 is **CONFIRMED as recorded** (Leg A registers on MAINT-CORE now; the Engine Arc is the cutover target = E2), stays Emperor-CONFIRMABLE with both branches, is **not an open blocker** — and is explicitly **not clearance to implement** (Phase 1 stays gated on the leader's brief). |

### Independent verifier — code findings (both FIXED in the enumerator; the fixture was regenerated)

| # | Finding | Fix |
|---|---|---|
| **F1** | **MAJOR — a COMPARED field carried a SOURCE PROXY, not a value:** the native supersession lane's `kill_switch_key` was emitted as the bare identifier `"KILL_SWITCH_KEY"`, so a change to that kill switch's VALUE was invisible (silent false-green). | **Option (i) taken:** the ladder folds a **BOUNDED string method** over an already-resolved string (`.upper/.lower/.casefold/.strip/.title/.capitalize/.replace(a,b)` — nothing else is evaluated) and emits the **RESOLVED** value `SERVICES_SUPERSESSION_RECONCILE_USE_ENGINE`; a value that still cannot be resolved is emitted as the `"UNRESOLVED"` sentinel, **never as a bare identifier** (option (ii)'s fallback is applied as well). **Proof:** the resolved string equals the daemon's own boot derivation (`daemon/services/engine/boot.py:210-212`) and the constant's expression (`daemon/services/supersession_reconcile.py:156`) — all three identical. |
| **F2** | **MAJOR — a guaranteed false-RED in Phase 1:** the constructor-default rule compared the pinned **source line**, which shifts when Phase 1 adds lines above `:615`. | The rule compares the **VALUE + SOURCE TEXT**; the line stays in the fixture as reviewer-visible evidence (N4-e) and stops being a gate field. **Proof:** inserting a line above `maintenance.py:615` in a scratch copy leaves `--check` **GREEN** (exit 0, no RED rule). |

### Independent verifier — MINOR findings (all FIXED in the document)

| # | Fix |
|---|---|
| **A-4 overstated** | The digests are **tamper-evidence over the LISTS** (a hand-edited list breaks its digest); **CONTENT** changes are detected by the **raw comparisons** — the "a change is visible even when a raw list is unchanged" claim is removed from both the enumerator's docstring and §4.1.1. |
| **"40-line" descriptor** | §4.1 now describes the **shipped** artefact (~1.3 k-line stdlib-only AST enumerator, generator `phase0-enumerator/3`), and the §4.1.1 draft block carries a **"HISTORICAL — DEFECTIVE DRAFT, DO NOT COMMIT"** banner (the block is kept as the audit trail). |
| **UNRESOLVED wording** | "every compared field resolves (ZERO UNRESOLVED)" → **"every compared field that is NOT EXEMPT resolves to a VALUE (no sentinel, no source proxy)"** (docstring, §4.1, §4.1.1, §4.5, §9.4, and the rule's own detail text). |
| **§6's I1 anchor** | The cadence-edit anchor is corrected `:5494` → **`:5496`** (`:5494` is the enclosing `register(` call). |
| **§4.1 schema example** | `engine_register_sites` now shows **all four** entries (`api.py:4571`, `:4628`, `:4706`, `:8676`) instead of one. |
| **R1 (final delta)** | The A-row **`name`** now resolves through the same bounded resolver as `_string_value` and falls back to the **`UNRESOLVED` sentinel** — the F1 defect class is closed on the last compared field; `name` is also the row KEY, so a source-text fallback would have moved the key. Listed as a CLOSED row in §4.1.1. |
| **R2 (final delta)** | §4.1 item 3's ladder now lists the **BOUNDED string-method rung** (`upper/lower/casefold/strip/title/capitalize/replace(a,b)` over an **already-resolved** string, literal-string arguments only; anything else ⇒ `"UNRESOLVED"` with a reason — no arbitrary evaluation), matching the enumerator's R6 and the F1 row. |

### Provenance / reproducibility contract (new, §4.1 item 4 and §4.5 item 1)

The fixture's `generated_at_tip` records the enumerating tip — the **invoking HEAD** by default, overridable with `--generated-at-tip <sha>`; the committed fixture is stamped **`M`** (the landable tip) and certifies the enumeration derived from **`M^2`** — the upstream side of that merge — so it keeps certifying the pristine-tip enumeration, **without the lane's own changes**. **`--check` ignores that field.** A re-run at a different tip differs **ONLY** in `generated_at_tip`; the byte-compare reproducibility check **excludes that one line**.

---

## CHANGE LOG — the v2 re-derivation (the tip move + the fresh-tester's finding F13 + NP1/NP2)

| # | Change | Where |
|---|---|---|
| **V2-1** | **The scan roots widened by ONE relocated home.** The enumerator's `GLOB_ROOTS` is now `("daemon", "scripts", "tests/manual/rag-health-probe")`. The census rule keeps **only the RUNNER** declared under `scripts/maintenance/` — the probe's unit pair and its proof harness are DECLARED at their new home and referenced **BY PATH** — so the scan names that ONE relocated home (never the whole of `tests/`): without it the relocated proof harness would not be scanned and `i1_files_scanned` (the SUPERSET check) would go RED with *"files_scanned lost 1 baseline file(s)"*, because the harness's OLD `scripts/maintenance/` path no longer exists. The new root adds no registration (the harness contains no `register(` / `JobSpec(` / `ContinuitySpec(` call), so A = 15 and B = 15 are unchanged. | the enumerator's docstring + `GLOB_ROOTS`; §4.1 |
| **V2-2** | **The baseline fixture was REGENERATED at the pristine base `b8967e2e4`** — the tip this lane lands on. (`origin/latest` had ADVANCED to `28955f23c` after the dispatch; the enumeration at the two tips is **byte-identical except `generated_at_tip`** — precisely the reproducibility contract recorded above — so the fixture is valid at both.) 15 A rows / 15 B rows, every legacy row `check_interval_seconds = "none"`, the policy tables and the constructor defaults (VALUE + SOURCE) UNCHANGED, `files_scanned` 975 → **979** (the harness's OLD path out; its NEW path + 4 upstream files in). The 15 legacy rows carry **ZERO** compared-field drift against the previous fixture — **no upstream job changed cadence, idle policy or staleness**; nothing was added or removed upstream. | §4.1 item 4; the fixture |
| **V2-3** | **The unit-pair + proof-harness PATHS and the unit's line anchors were re-pointed** at the relocated home (`tests/manual/rag-health-probe/…`); the `ExecStart` anchor is **`:79`** in the relocated unit — the earlier `:78 → :148` correction is **SUPERSEDED** by the relocation (and the unit's other anchors moved with it). | §5.2; §9.1 rows 8–9; §9.5; §12 F14 |
| **V2-4** | **F13 — the rig's three rulings are now IN the design of record**: (a) LEG 8's `leg8/` isolation (with its honest residual — a cross-leg lock leak into a SHARED directory now needs the F3 path split to be detectable), (b) the exit-code ruling (LEG 1–8 decide the exit; LEG 9's operator-gated status is LOUD but EXIT-NEUTRAL), (c) the N1 rule stated ONCE for both legs — a degraded lock REFUSES every clear and LEAVES the marker — plus its observability cure, and (d) the LEG 9 vocabulary caveat (the cure WAS taken: `operator_gated` is set only on the by-design branch, so a future error-swallowing LEG 9 would turn the exit non-zero). | **§5.4.1 (new)**; §5.3 item 4; §9.4 items 10–11 |
| **V2-5** | **NP1 — the degraded lock became OBSERVABLE, and the N1 rule is stated once.** The shared reason vocabulary (in `daemon/rag/health_probe_ownership.py`) gained **`lock_degraded`** beside `busy` / `pending_clear_deferred` / `lease_degraded`, and **BOTH** legs surface it — the daemon leg in a log WARNING, the runner in the receipt's `reason` — with a **RATE-LIMITED** WARNING (one per `RAG_HEALTH_LOCK_DEGRADED_WARN_SECONDS`, default 300 s) so a sustained degradation is operator-visible without flooding the journal. The clear is still REFUSED under a degraded lock (**never an unlocked write** — the lost-alert direction stays shut). **NP2** — the redundant nested `acquired is True` inside the identical gate was removed; the OUTER gate still requires an ACQUIRED lock, so the N1 rule is unchanged. | §5.3 item 4; §5.4.1 (c) |
| **V2-6** | **The baseline was RE-STAMPED to the LANDABLE tip `M` = `0e246a83adce8150d9df5a7a0f953f2347d4ae54`** (the `--no-ff` merge of `origin/latest` `ae57716f9` into the v2 branch; 0 conflicts). The enumeration was **derived from `M^2` = `ae57716f9` — the UPSTREAM side** (the parent whose ancestry does NOT contain the lane's commits) and stamped **`M`**. Rationale: the baseline certifies the jobs **as they land, WITHOUT the lane's own changes** (the lane's two new files stay out of it; the live scan is a strict superset of it), while the stamp names the sha that is actually pushed — **`M+1` is the landable tip** the fresh tester certifies and the giter pushes by sha-refspec, so **landed sha == verified sha**. The re-proof at `M^2`: the enumeration is **byte-identical to the previous fixture except `generated_at_tip`** — A rows 15, B rows 15, the policy tables, the constructor defaults, `registration_files`, `errors` and `files_scanned`/`files_scanned_sha256` all unchanged — consistent with the giter's independent finding that the upstream range touches **ZERO** `register(`/`JobSpec(` call sites and **NEITHER** policy table, and with no `.py` file added or removed across it. | §4.1 item 4; §4.5 item 1; the provenance contract; this table |
| **V2-7** | **F15 + F14 — the fresh tester's two findings are RESOLVED at the code level.** **F15 (the pack turned an external signal into a FALSE PIN FAILURE):** the pack's `trap 'restore_all; cleanup_scratch' EXIT INT TERM` ran the handler on INT/TERM **WITHOUT exiting**, so the script CONTINUED and the interrupted leg's 0-byte output was counted as `MUTATION <leg>: NOT GREEN after the restore [FAIL]` ⇒ `RESULT: FAIL` on a green tree. **The cure, in the order the invariant demands:** a signal handler that **only** flags the interrupt and exits with a **distinct** code (**130**); an EXIT trap that **RESTORES FIRST** and only then prints a LOUD `HARNESS-INTERRUPT` line on stderr and exits with that code — **no interrupt may leave the tree MUTATED**, because a planted mutation silently invalidates the NEXT run (strictly worse than a false red), and the restore is TOTAL because the backup is taken BEFORE the mutation is written (a signal landing mid-mutation still has a backup to restore from) and a second signal is ignored for the restore window; and an **INTERRUPT FAMILY** (`rc 143/130/124`, an EMPTY output, a `Terminated` marker) classified **BEFORE** every leg decision ⇒ an interrupt is **LOUD and NON-GREEN** (`RESULT: INTERRUPTED`, rc 130) and is **never** counted as a leg failure, while a REAL failure still fails (`RESULT: FAIL`, rc 1). **F14 (NP1's clock and its `0`):** the **IN-PROCESS** limiter is now **MONOTONIC** (`time.monotonic()` — a wall-clock step cannot move it); the **CROSS-PROCESS** sidecar carries the stamp **INSIDE** the file (not in its mtime) and compares it against the wall clock with a **BACKWARDS step treated as ELAPSED** (the limiter **FAILS LOUD**), so **both** clock directions can only warn **MORE**, never less; and **`0` now means NO LIMIT ⇒ ALWAYS WARN** — never silent, because reading `0` as "silent" would **HIDE a sustained degradation from the operator** (the lost-alert direction this lane exists to prevent) while "always warn" merely floods the journal at the cycle rate; an operator who wants quiet sets an **EXPLICIT large period** (e.g. `86400`). **The invariants are unchanged:** `lock_degraded` rides EVERY degraded receipt and the clear stays REFUSED under a degraded lock. | §5.4.1 (e) (new); §6.1 (new); the pack; `daemon/rag/health_probe_ownership.py` |
| **V2-8** | **F17 — the design's PATTERN-test pointer was made TRUE (the fresh tester's finding).** §6.1's residual claimed the interrupt shape "is the shape the PATTERN test reproduces", but that pattern harness is **not committed** — the reference pointed at vapor. **Reworded to what a reader can actually check:** the cure was proven **by RECONSTRUCTION** (the F-01 tester rebuilt the harness from the pack's own bytes, 15/15, and then reproduced it LIVE at M+3: a process-group SIGTERM mid-M6 ⇒ exit 130, `HARNESS-INTERRUPT`, `RESULT: INTERRUPTED`, zero `RESULT: PASS`, the tree not mutated); the pattern harness is **DELIBERATELY NOT COMMITTED** — **the pack itself is the artifact of record**. The same pass records the **group-kill trap** (POK `f15-live-group-kill-dash-syntax`): under `dash`, `kill -TERM -- -PGID` fails with `Illegal number` and delivers **no signal** — use `kill -TERM -PGID` without the `--`, or `bash`; the pack's `setsid` fence keeps PID = PGID = SID so the group kill stays inside the pack tree. **Docs only — no code moved.** | §6.1 residual 1; this table |
