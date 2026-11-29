# Architecture Recommendation — Never-Dispatched Husk: Mechanism Fix + Engine-Arc Detect/Recover Lane

Date: 2026-11-28 (UTC)
Lane: `fix/never-dispatched-husk-recovery` @ `origin/latest` 5cc5912f7 (worktree `/home/nea/ensemble-src-wt-husk-recovery`)
Mode: Standard Design — synthesis of the investigators' evidence digest (fan-in pre-completed by the leader's investigators; the commission forbade sub-agents), plus bounded read-only verification of every anchor this design depends on. Markdown only: no code change, no git write, no live daemon/DB contact.

## 0. Status, scope and verification ledger

**Status:** COMPLETE (design of record). The §9 decisions are RULED / CLOSED (leader / Emperor) — not gaps.

**Subject disposition (resolved by the leader's discriminator, folded in):** 4ae353b5 is a BY-DESIGN idle session — the native Discord `/new` slash interaction (mapping `discord.message_id = NULL`, adapter.py:1252) minted a fresh root with no dispatch intent. Correct disposition: **LEAVE** (mapping intact; the next #data-center message routes to it). It is a detector false-positive of class (v), not a lost message. The design holds for the genuine-loss family that remains: (i-child) spawn committed + parent dispatch lost, (i-inbound) handler loss between mapping upsert and enqueue, (i-schedule) `new_instance` fire whose enqueue failed, (v-operator) the mapping route's dispatch-less root.

**Anchors verified read-only at HEAD 5cc5912f7 (only those the design depends on):**

| Anchor | Verified fact |
|---|---|
| `daemon/services/engine/spec.py:81-92,257-283,405-592` | `JobSpec` fields + `validate_spec` rules R1-R8: interval ≥1 s, `priority` 0..9, concurrency ∈ {MAIN_LOOP, DB_OFFLOAD, DEDICATED_EXECUTOR}, timeout policy ∈ {cancel, extend}, first tick ∈ {immediate, delayed}; NO `execute_fn` field |
| `daemon/services/engine/boot.py:188-243` | Specs come ONLY from `build_observer_specs(config)` over `CONTINUITY_JOBS` (estate.py:69-163, the 12 legacy knobs); `kill_switch_key` = `SERVICES_<TAG>_USE_ENGINE` with `-`→`_` |
| `daemon/api.py:4206-4323` (the engine boot block: header `:4206-4215`, `try:` `:4218`, construction `:4238-4253`, registration `:4256-4269`, pilot `:4271-4304`, wiring assertion `:4307-4312`) | The only registration seam: `EngineRegistry.aregister(spec)` in a deadlined boot pass; the only executor seam: `EngineService.set_executor(job_id, fn)` + `set_dependencies`, pilot-only, inside the same lifespan block; wiring assertion covers observer specs only |
| `daemon/services/engine/execution.py:175-199,294-330,403-446` | Tick dispatches due jobs SEQUENTIALLY; per-job lock (`JobLockTable`, in-process `asyncio.Lock`) → `OVERLAP`; **shadow gate: `shadow = shadow_active or executor is None` ⇒ SKIPPED_SHADOW, executor NEVER invoked** |
| `daemon/services/engine/killswitch.py:98-131` | Per-job key semantics: ABSENT ⇒ no opinion (run), explicit falsy ⇒ KILL_SWITCHED, unreadable ⇒ KILL_SWITCHED; tier 2 = `ENSEMBLE_ENGINE_ENABLED`; tier 3 = shadow at the gate |
| `daemon/services/engine/dispatch.py:43-60` | `DB_OFFLOAD` REFUSES coroutine functions (sync callable via `asyncio.to_thread`); `MAIN_LOOP` awaits on the loop |
| `daemon/services/orphan_watcher_sweep.py:98-134,184-250` | Pilot ownership conjunct (flag ∧ enabled ∧ ¬shadow); pilot executor is SYNC, bridges an async bus method via `asyncio.run` in the worker thread (valid only because the bus method is loop-agnostic) |
| `daemon/services/engine/state.py:33-111` | Closed skip vocabulary + transitions `RUNNING → {SUCCEEDED, FAILED_BACKOFF, TIMED_OUT} ∪ SKIPPED_*` |
| `daemon/repositories/engine/models.py:110-421` | `engine_jobs` / `engine_runs` columns; `engine_runs.outcome` is a closed vocabulary, no per-run result payload |
| `daemon/repositories/instance/repository.py:147-184,1007-1107` | `never_dispatched_evidence_expr` (single-homed E), `filter_never_dispatched_ids` (E ∧ idle ∧ v1 = G), `filter_without_any_evidence_ids` (E), containment pin G ⊆ E at :1076-1077 |
| `daemon/services/child_reports.py:3556-3590` | `_ghost_child_filter` = inline twin of E + idle ∧ v1 (staticmethod returning an `Instance`-scoped expression) |
| `daemon/tools/instance_read.py:155,216,1592-1730,2178-2194` | Detector knobs (age floor 86400, spawn-stamp window 60 s), legs E1/E2/E3/E5/E6/E7, degraded-leg suppression, `disagreement_pin` |
| `daemon/sources/registry.py:1037-1044,1082-1098,1147-1159,1360-1361` | Dedupe read is top-level `metadata["message_id"]` / `metadata["telegram"]`; `/new` returns before enqueue; handler `except` logs WITHOUT instance_id |
| `daemon/sources/adapters/discord/adapter.py:1092,1252` | Discord nests `message_id` under `metadata["discord"]`; the slash interaction hard-codes `None` |
| `daemon/sources/mapper.py:406-416,477-547` | `get_or_create_instance(force_new=True)`; mapping delete/create are SYNC on the loop; `spawn_instance_with_mcp(..., source_type=...)` is the mint |
| `daemon/services/instance_lifecycle.py:1823-1834,5821-5862` | `spawn_instance` has NO `instance_metadata` kwarg today; the internal spawn txn writes `effective_metadata` (JSON `metadata` column) in the SAME commit as the row (precedent: `member_name`, "additive keys — zero migration") |
| `daemon/repositories/instance/models.py:47-88` | `Instance.metadata` is a JSONB column (`instance_metadata`); no dedicated intent column |
| `daemon/services/instance_messaging.py:2509,3100-3125,3736-3860` | `_prepare_enqueued_message` commits MQ + Task + Event in ONE txn; `enqueue_message_job` takes an `idempotency_key` (JobItem partial UNIQUE `idx_job_idempotency`); dedup hit ⇒ `compensate_dedup_hit` deletes the phantom prelude |
| `daemon/repositories/source/repository.py:1191-1222`, `models.py:158-166` | `processed_external_messages` = (source_id, external_message_id, processed_at) ONLY — no payload; docstring: "If the caller fails to handle the message, it will be permanently dropped" |
| `daemon/tools/instance_ops.py:380-412` + `repositories/instance_ops/models.py:50-181` | `_protection_reasons` single-homed (chat-root / `leader` / protect marker); `InstanceOpsAudit` ledger exists (action, target, reason, snapshots, outcome, provenance) |
| `daemon/repositories/task/repository.py:62-100,1646` | Stranded classification 1a/1b/2/3; proven-dead bound 86400 = husk floor; selects `running` only |
| `daemon/services/auto_continue_boot_pass.py:146-158` | **Comment says "DEFAULT OFF — surface-only"; code is default ON** (`os.environ.get(ENV, "1") != "0"`) — routed finding F4 |
| `daemon/routers/mappings.py:20,66-135` | `logger` defined, ZERO `logger.` calls; POST spawns a root (:118) + mapping (:135), no dispatch, no audit |
| `daemon/services/waiting_children_watchdog.py:1357-1374` + `repositories/task/repository.py` | Leg-1 probe duck-types `list_live_delivery_tasks_for_instance`; NO such method exists on the repository (only `list_live_process_report_carriers_for_instance`) ⇒ silent `False` in production |
| `daemon/config.py:3421-3572` | Engine: tick 1.0 s, 2 dedicated workers, watchdog stall = 3×tick + 120 s, `run_retention_days` knob only (prune sweep routed) |

Not re-derived (taken from the digest): the subject's row/mapping timestamps, the 85 s tick gap, the sibling generator's history, fleet counts.

---

## D3. THE RECOVERY LANE AS AN ENGINE-ARC PARTICIPANT (primary)

### D3.1 What the lane is

A NEW, engine-native service `daemon/services/husk_recovery.py` (job id `husk-recovery`). **PARTICIPATION vs RESIDENCY (cycle 5, N8 — binding):** the lane module RESIDES at `daemon/services/husk_recovery.py` — NOT under `daemon/services/engine/` — and PARTICIPATES in the engine arc (the new central polling/event core) through registration (`build_husk_recovery_spec` → `aregister`) and executor attachment (`set_executor` / `set_dependencies`, D3.3). It is a PARTICIPANT of the core, never a resident of it: `daemon/services/engine/**` is HARD NO-HUNK (R4 / AC-C12) — the module path and the zero-hunk gate are stated together (Seam C §1 C1/C2 + the NOT-touched row). It has NO legacy twin: nothing is added to the old architecture and no legacy loop exists to suppress (Emperor rules 1-2). It is the reconcile-on-read half of the D1 mechanism fix: D1 declares intent at mint; the lane finds intent that was never satisfied and acts on it under a strict refusal rule.

Verdict carried into the record (Emperor rule 4): the husk's dispatch path is NOT routed through the new core today (zero imports from `daemon/sources/**`, `instance_messaging.py`, `job_queue_service.py` into `daemon/services/engine/`), the flagged classes (7 stale-running, 2 orphans, 1 failed wanderer) are not on it either, and the WC-watchdog carrier seam is not part of it. The 85 s tick gap is correlation only — see D4-G11 for the one core-side gap it exposes.

### D3.2 Job spec (concrete, passes `validate_spec`)

```python
JobSpec(
    id="husk-recovery",
    meta=ServiceMeta(
        service_tag="husk-recovery",                 # metrics label; stable ops id
        category="recovery_sweep",                   # starter vocabulary member
        service_name="husk-recovery",
        module_info="daemon.services.husk_recovery",
        description="Engine-native reconcile lane: classify never-dispatched "
                    "husks (intent declared at mint, never satisfied) and act "
                    "under the refusal rule; observe-only by default.",
        metadata={
            "observer": False, "engine_native": True, "legacy_owner": None,
            "acts": ["redispatch", "nudge", "notify", "retire", "terminalize"],
            "mode_env": "ENSEMBLE_HUSK_RECOVERY_MODE",
        },
    ),
    trigger=IntervalTrigger(
        seconds=config.services.husk_recovery_interval_seconds,   # default 300, ge=60
        jitter_seconds=30,
        first_tick_kind="delayed",
        first_tick_offset_seconds=120,
    ),
    max_runtime_s=45.0,
    timeout_policy="cancel",
    concurrency_class="DB_OFFLOAD",
    priority=6,                                     # yields to reconcilers/guards (5), above housekeeping (7+)
    retry_max=0,
    kill_switch_key="SERVICES_HUSK_RECOVERY_USE_ENGINE",
)
```

| Field | Value | Why |
|---|---|---|
| interval | 300 s (knob `husk_recovery_interval_seconds`, `ge=60`) | The lane's age floor is 24 h (15 min for stamped inbound intent, §D3.6); a 5-minute cadence costs nothing in recovery latency and keeps a 6k-row candidate scan trivial |
| jitter | 30 s | De-phases the first tick from the other 90/300 s sweeps that share the boot anchor |
| first tick | `delayed` + 120 s | Outside the Boot SLO window (boot_epoch → readyz ≤ 120 s, Emperor 2026-11-21); zero recovery-latency cost against a 24 h floor |
| max_runtime / policy | 45 s / `cancel` | The tick is SERIAL across due jobs (execution.py:196-198): an over-running lane delays every other engine job; `cancel` never leaves a zombie thread holding the job lock |
| concurrency_class | `DB_OFFLOAD` | The lane's work is sync SQL (repositories) ⇒ must run in a worker thread; `DB_OFFLOAD` refuses coroutines (dispatch.py:43-60), so the executor is a SYNC callable |
| priority | 6 | Lower urgency than `reconciler`/`realtime_guard` rows (5), higher than pure housekeeping |
| retry_max | 0 | The job is interval-driven and idempotent; a failed tick is naturally retried by the next interval. Retry backoff inside a serial tick only delays sibling jobs |
| kill_switch_key | `SERVICES_HUSK_RECOVERY_USE_ENGINE` | The core's ONLY per-job switch vocabulary (see D4-G4): for this lane it is an ENABLE key — ABSENT/`1` ⇒ run, explicit `0` ⇒ `KILL_SWITCHED` at the next tick, no restart |

### D3.3 The executor-attachment seam (named)

There is **no module-registration seam**. Verified: specs are built only by `build_observer_specs(config)` from the legacy continuity table, registered in `daemon/api.py:4256-4269` (`_observer_specs` built `:4256`; `await _engine_registry.aregister(_spec)` at `:4262` inside `run_boot_pass(..., "engine_registration")` `:4265-4269`), and executors attach only in the same lifespan block (`_engine_svc.set_executor(...)` `:4285-4288` / `set_dependencies(...)` `:4292-4299`; the pilot block `:4280-4304`; pilot log `:4300-4304`). The boot wiring assertion (api.py:4307-4312) iterates `_observer_specs` only.

Required api.py edit (following the pilot, with the deviations called out):

1. `_native_specs = build_husk_recovery_spec(config)` (owned by the lane module) and register it inside the SAME deadlined registration pass. **Container-type reconciliation (cycle 5, A2-1 — binding; ONE idiom at BOTH sites):** `build_observer_specs(config)` returns `tuple(specs)` (`boot.py:243`) while `build_husk_recovery_spec` returns `list[JobSpec]` (D3.2) — the raw `_observer_specs + _native_specs` is a `tuple + list` ⇒ `TypeError` in the registration pass (`api.py:4261`) = the daemon does not boot (exactly the risk D5 names). The idiom is ONE lane-owned helper, `compose_boot_specs(observer_specs, native_specs) -> tuple[JobSpec, ...]` = `(*observer_specs, *native_specs)` (a TUPLE from both, independent of either builder's return type; it lives in `daemon/services/husk_recovery.py`, NOT in engine core): `_all_specs = compose_boot_specs(_observer_specs, _native_specs)` → `for _spec in _all_specs: await _engine_registry.aregister(_spec)` (`api.py:4260-4262`). The helper is single-homed so the boot-wiring TYPE pin exercises PRODUCTION code — an inline expression in the lifespan closure is not importable, and a test-local copy of the expression would be vacuous. Pin: AC-C15c (real spec builders + real registration sequence, no `TypeError`, `husk-recovery` registered); mutation leg M-C38 = revert the helper body to `observer_specs + native_specs` ⇒ RED by `TypeError`.
2. Feed the SAME `_all_specs` tuple (not `_native_specs` alone, never a re-mixed `+`) into the `assert_dependencies_resolvable` input (`api.py:4307-4312` — the SECOND site of the A2-1 idiom) so a missing dependency is caught at boot.
3. Attach the executor and its late-bound dependency right after the registration pass:
   `_engine_svc.set_executor("husk-recovery", build_husk_recovery_executor(main_loop=asyncio.get_running_loop()))` and
   `_engine_svc.set_dependencies("husk-recovery", [DependencyRef(label="manager", getter=_get_manager)])` — the manager getter is resolved at EVERY due-time (never ctor-captured; the born-dead trap the pilot documents, api.py:4289-4291). **`_get_manager` is a PLACEHOLDER (n-d, final fix pass): the IMPLEMENTER defines the late-bound getter in the api.py boot block, mirroring the pilot's `get_dependency_bus as _get_pilot_bus` idiom (`api.py:4281-4283` — a closure reading the live `manager` object at CALL time); it is NOT a pre-existing symbol; AC-C15 pins the call-time read (M-C15).**

**Deviation from the pilot (deliberate, stated):** the pilot attaches its executor under the boot-time ownership conjunct `flag ∧ enabled ∧ ¬shadow` because it must also SUPPRESS a legacy loop at the construct site (api.py:2202). The husk lane has no legacy loop, so the conjunct's purpose (single-executor by construction) is vacuous; attaching unconditionally makes the core's tick-time gates the ONLY gates — which upgrades the kill switch from restart-scoped (the pilot's documented limitation, execution.py:306-315) to tick-scoped for this lane. The lane's own act gate is the tick-scoped `ENSEMBLE_HUSK_RECOVERY_MODE` (§D3.9).

**Executor contract (sync, DB_OFFLOAD):** `Callable[[], dict[str, Any]]` returning a count digest (`{"scanned", "evidence_free", "by_class": {...}, "acted": {...}, "refused": {...}, "degraded": bool}`). Inside: all SQL runs in the worker thread (it IS the thread); the ACT path hands loop-bound async primitives (`enqueue_message_job`, terminate) back to the MAIN loop via `asyncio.run_coroutine_threadsafe(coro, main_loop).result(timeout=20)`, where `main_loop` is captured once in the lifespan (the uvicorn main loop lives as long as the daemon). The pilot's `asyncio.run(...)`-in-thread bridge is NOT acceptable here: it is valid only for loop-agnostic bus methods (orphan_watcher_sweep.py:190-195), and `InstanceMessagingService` state is not proven loop-agnostic.

### D3.4 Dual-path flag naming

`SERVICES_HUSK_RECOVERY_USE_ENGINE` — derived exactly as the core derives `kill_switch_key` from the service tag (`boot.py:222-225`: upper + `-`→`_`), so the spec's switch and the documented flag are one string. Semantics for an engine-native job (no legacy twin):

| Value | Engine behavior (tick time) |
|---|---|
| unset | no opinion ⇒ may run (subject to shadow + mode) |
| `1` / truthy | may run |
| `0` / falsy | `SKIPPED_KILL_SWITCHED` every due tick (lane dead, counted) |
| unreadable | `SKIPPED_KILL_SWITCHED` (fail-safe) |

This borrowing of the migration-flag family as an enable key is a core limitation, reported as D4-G4.

### D3.5 Shadow-mode contract

By construction (execution.py:439-446): under `ENSEMBLE_ENGINE_SHADOW_MODE=1` the core acquires the lock and stamps `SKIPPED_SHADOW`; **the executor is never invoked**. Therefore:

- In shadow the lane = registration + due-ness evidence: one `engine_runs` row (`SKIPPED_SHADOW`, reason `SHADOW`) per due tick. NO classification, NO ledger rows, NO acts.
- Observation during shadow continues through the existing read-only detector (`instance_read` husk list), which this lane does not change semantically (D2).
- "Act ONLY when the engine is acting" holds without any lane code: an act can only occur inside an executor invocation, which only happens with shadow OFF and the kill switch un-tripped.
- "Classify + observe + emit in shadow" is NOT expressible today (no shadow-observer hook). This is reported as D4-G2, not worked around: the lane must not run a shadow classifier on a private loop — that would be a silent second architecture.

### D3.6 Cadence and batch caps

| Knob | Default | Rationale |
|---|---|---|
| `husk_recovery_interval_seconds` | 300 (`ge=60`) | §D3.2 |
| `HUSK_MIN_AGE_SECONDS` (stamped `inbound-message` intent) | 900 | The intent is declared, so an evidence-free inbound mint after 15 min is already anomalous; the JobProcessor's measured spawn→start latency reaches 20 min on a loaded lane (task/repository.py:88-92) — 15 min is below that, so the lane relies on E3 (JobItem) for in-flight spawns: a queued JobItem ⇒ NOT evidence-free ⇒ never a candidate. |
| `DEFAULT_HUSK_MIN_AGE_SECONDS` (everything else, incl. pre-stamp rows) | 86400 | Unchanged; aligned with the stranded-running proven-dead bound |
| candidates classified per tick | 200 | Candidate SQL is bounded by the age floor; the fleet is ~6k rows |
| re-dispatch / nudge acts per tick | 5 | Blast cap; the ledger's attempt budget (3 per instance) bounds the total |
| retire acts per tick | 2 | Blast cap for the only irreversible act |
| per-instance attempt budget | 3, then `UNRECOVERABLE_DISPATCH_FAILING` (surface) | Prevents a poison husk from consuming the lane forever. **Final fix pass (D7.12 §2): an ATTEMPT is any non-`echo` try — a COMMITTED act row OR a `refused:race` / `refused:timeout` row (the act row is written INSIDE the act transaction, so a refused try leaves no act row and MUST still count — Seam C §11.3); the budget pin (M-C7) is writable from refused tries alone** |
| executor act timeout | 20 s per act, 45 s per tick | Serial-tick courtesy (§D3.2) |
| class-4 candidates per tick (step 3, `tick_class4()`) | `CLASS4_CAP_PER_TICK = 200` | **Final fix pass (D7.12 §1, ruling (ii)):** the class-4 step's OWN budget — its rows never share the 200-candidate slice of steps (1)+(2) (appended after it, they were starved a second time); the SQL excludes the healthy `idle` ∧ `completed` shape (ruling (a)) so the cap's reach no longer depends on the healthy-idle population (unmeasured — `evidence.md` §5); a feed returning exactly the cap logs ONE id-bearing WARNING |
| `observed` ledger rows | deduped per `(instance, classification)` per `boot_id`; retained `OBSERVED_RETENTION_DAYS = 30` (lane-owned prune, `OBSERVED_PRUNE_BATCH = 5000` per tick, at most once per `OBSERVED_PRUNE_INTERVAL_S = 86400`) | **Final fix pass (D7.12 §4, n-b):** the un-deduped per-tick `observed` row cost ≈ 57,600 rows/day at the cap (200 × 288 ticks); act / refusal-attempt / `loss` rows are never pruned by the lane — Seam C AC-C31 |

### D3.7 THE UNIFIED POPULATION (one shared expression, no widening)

```
E  = never_dispatched_evidence_expr()            # ¬∃message_queue ∧ ¬∃task   (repository.py:147-184) — THE evidence expression
S  = never_dispatched_state_expr()               # NEW module-level factory in the same module: returns E's two clauses
                                                 #   + (status == 'idle') + (version == 1)   — the strict STATE set, single-homed
G  = E ∧ S                                        # filter_never_dispatched_ids   (pause-cascade skip; the lane's ACTING gate)
H  = E ∧ non-terminal ∧ spawn-stamp-only ∧ age > floor ∧ ¬children ∧ ¬question-pack
     ∧ ¬pause-marker ∧ E3(no job_queue_items) ∧ E7(no checkpoints)              # the detector's OBSERVING set — UNCHANGED
A  = H ∩ G ∧ intent ∈ {inbound-message, schedule-fire, spawn-brief} ∧ ¬protected   # the lane's ACTING set
```

- **OBSERVING set = H (evidence-only legs + the detector's existing exclusions).** Unchanged. Contains non-idle / version>1 evidence-free rows on purpose (a `running` evidence-free row is a husk the stranded-running lane owns, status `running` only — task/repository.py:1673-1674).
- **ACTING set = A.** A row must satisfy the strict state set through the SAME predicate the pause cascade uses (containment pin G ⊆ E at repository.py:1076-1077; H ⊆ E by the detector's `disagreement_pin`, instance_read.py:2178-2194). The idle ∧ version==1 conjuncts stay load-bearing: a paused or revived child (version>1) is never acted on.
- **`_ghost_child_filter` re-pointed WITHOUT changing its contract:** it becomes `return S()` (compose the shared factory) — still a `@staticmethod` returning the `Instance`-scoped boolean expression "True when ghost", callers still wrap with `~`. Its docstring's claim of being "the OTHER canonical copy" and the matching note at repository.py:160-171 are updated to "single-homed". Proof of semantic identity = the existing lockstep pin `tests/unit/test_pause_never_dispatched_ghosts.py` stays green with ZERO fixture edits.
- **By-design idles are excluded through the intent stamp, never through the evidence expression:** the detector's row-local candidate filter adds the EXCLUSION `¬(metadata.dispatch_intent.kind == "none-by-design")`. This is a narrowing by positive declaration, not a widening; E stays pure. Pre-stamp rows are never excluded on inference — they get the `BY_DESIGN_IDLE_INFERRED` label and the LEAVE disposition (§D3.8).

### D3.8 CLASSIFICATION (typed, stable codes for the ledger)

Evaluated in order; the first match wins. `intent` = the stamp's kind, or `unknown` for pre-stamp rows.

| Code | Definition | Disposition | Act |
|---|---|---|---|
| `BY_DESIGN_IDLE` | intent `none-by-design` (slash `/new`, typed `/new`, operator mapping route, API/UI spawn, room-join-only) | NOT a husk — excluded from H | none |
| `BY_DESIGN_IDLE_INFERRED` | **SUPERSEDED by D7.9(2)(b) — restated:** pre-stamp row: stamp ABSENT ∧ structural CONVERSATION (`_is_user_facing_root`, def `daemon/tools/instance.py:3484`). The round-1 mapping conjuncts are WITHDRAWN (D7.9(1) — the mapping signal is DROPPED; the mapping-age conjunct is gone) | LEAVE — observe-only | none (ledger `observed` row so the count is honest) |
| `PROTECTED_SURFACE` | any `_protection_reasons(...)` non-empty (chat-root, `leader`, protect marker) | surface, never mutate | `refused:protected` row + operator command rendered |
| `AMBIGUOUS_SURFACE` | any evidence leg degraded/unavailable; state drifted since the candidate read; intent `unknown` AND not classifiable below | surface, never mutate | `refused:ambiguous` row |
| `UNRECOVERABLE_IDENTITY_LOST` | no stamp, no mapping, no `parent_id`, no schedule link | REFUSE | `refused:identity-lost` row |
| `UNRECOVERABLE_OWNER_GONE` | `spawn-brief` intent, parent terminal, no durable brief | retire CANDIDATE (sub-switch, default off) | `retire` (§D3.10) |
| `UNRECOVERABLE_DISPATCH_FAILING` | attempt budget (3) exhausted | surface | `refused:budget` row |
| `RECOVERABLE_REUSABLE_PAYLOAD_LOST` | identity known (mapped chat root / mapped user), first inbound never persisted (pre-spool rows) | session REUSABLE — keep instance + mapping; surface (+ optional notify) | `surfaced` (+ `notify` behind sub-switch, once per instance) |
| `RECOVERABLE_RECONSTRUCTABLE` | brief derivable from a durable owner: `spawn-brief` with a LIVE parent (the parent is the source of truth — nudge it), or a schedule key whose prompt lives in the source config | recover via the owner | `nudge` to parent (stable key, once) / `redispatch` with the schedule's durable prompt |
| `RECOVERABLE_REDISPATCHABLE` | the payload is durable: spool row (post-D1 inbound), persisted spawn brief (post-D1), schedule prompt | re-dispatch with a stable key | `redispatch` |

Decision on "identity known, payload lost": it is a FIRST-CLASS recoverable class (`RECOVERABLE_REUSABLE_PAYLOAD_LOST`) whose recovery is *reuse the session and tell the truth* — the lane never fabricates a message, never retires a mapped chat root (those are protected anyway), and never deletes a mapping. With D1's spool in place, new rows of this kind stop existing (the payload becomes durable ⇒ `RECOVERABLE_REDISPATCHABLE`); the class remains for pre-spool history.

**D3.8a — the `classification` enumeration of record (CLOSED, 18 codes — final fix pass, n-a; the set the A-ledger `classification` CHECK enforces):** `BY_DESIGN_IDLE`, `BY_DESIGN_IDLE_INFERRED`, `PROTECTED_SURFACE`, `AMBIGUOUS_SURFACE`, `UNRECOVERABLE_IDENTITY_LOST`, `UNRECOVERABLE_OWNER_GONE`, `UNRECOVERABLE_DISPATCH_FAILING`, `RECOVERABLE_REUSABLE_PAYLOAD_LOST`, `RECOVERABLE_RECONSTRUCTABLE`, `RECOVERABLE_REDISPATCHABLE` (the ten D3.8 codes) + the cycle-2 codes `SESSION_IDLE_BY_DESIGN`, `COMPLETED_NOT_LANDED_CHILD`, `ZOMBIE_TERMINALIZE_TO_MATCH`, `ZOMBIE_IDLE_SUSPECTED`, `ZOMBIE_WITH_LIVE_CHILDREN`, `TORN_INSTANCE_WITHOUT_MAPPING`, `TORN_SPOOL_PAYLOAD`, `TORN_STAMP_WITHOUT_SPOOL` (D7.2 / D7.9(3) / Seam C §4 / §12). `HELD_USER_ORIGIN` is RETIRED — never in the set, never written. The `kind` enumeration of record is D3.11 (8 kinds). AC-B16(b) parses both enumerations from this file at run time and asserts EQUALITY with the two CHECK sets in the A-ledger create migration (seam-a §1) — fail-closed at the DB.

### D3.9 REFUSAL RULE (identify before re-dispatch)

The lane MUTATES nothing beyond its own ledger unless ALL seven conjuncts hold at act time:

1. **Identity resolved** — a typed identity key exists: mapping key `(source_id, external_user_id)`, `parent_id`, or schedule key `scheduler:{source_id}:slot:{run_at}`. Never `UNRECOVERABLE_IDENTITY_LOST`.
2. **Intent resolved** — stamp kind ∈ actionable set, or a durable record that proves the expected dispatch (schedule key, spool row, live parent). `unknown` intent is observe-only.
3. **Strict state** — the row is in G (idle ∧ version==1) re-read inside the act's conditional transition.
4. **Evidence complete** — every leg evaluated; a degraded leg ⇒ refuse.
5. **Not protected** — `_protection_reasons` empty (single-homed import from `instance_ops`; never a second predicate).
6. **Mode + act switch** — `MODE=act` and the specific `ENSEMBLE_HUSK_RECOVERY_ACT_<X>` is on.
7. **Budget** — attempts < 3 for this instance — an ATTEMPT is any non-`echo` try (a COMMITTED act row OR a `refused:race` / `refused:timeout` row; D7.12 §2).

Any failed conjunct ⇒ a `refused` ledger row naming the rule id, zero mutation. Ambiguity ALWAYS resolves to observe. The subject 4ae353b5 fails conjunct 2 (unknown intent; the interaction-shaped mapping wording is SUPERSEDED by D7.9(1) — the mapping signal is dropped) AND conjunct 5 (mapped chat root = chat-root protected) ⇒ LEAVE, by rule, not by special case.

### D3.10 RECOVERY ACTIONS

| Act | Mechanism | Stable key (idempotency) | Notes |
|---|---|---|---|
| `redispatch` | `enqueue_message_job(instance_id, message=<durable payload>, source=<original source or `internal_agent:husk-recovery`>, idempotency_key=K, metadata={"husk_recovery": {"ledger_id": ...}})` on the MAIN loop | `husk-recovery:{instance_id}:redispatch:{intent_kind}:v1` | JobItem `idx_job_idempotency` dedups; the prelude's phantom Task/MQ on a dedup hit is already compensated (`compensate_dedup_hit`). Schedule fires: enqueue with the schedule's durable prompt into the SAME instance — this re-delivers the job, it does not re-fire the slot. |
| `nudge` | one system-origin message to the LIVE parent: "child `<id>` (`<name>`) was spawned at `<t>` and never received its brief — re-send it or terminate it" | `husk-recovery:{child_id}:nudge:{parent_id}:v1` | Mirrors the WC-watchdog nudge shape (`source=internal_agent:...`). Once per child. |
| `notify` | one outbound notice to the mapped channel: "A message you sent around `<window>` was not delivered. Please re-send it." — never quotes content it does not have | `husk-recovery:{instance_id}:notify:v1` | Sub-switch default OFF (user-facing). |
| `retire` | (1) write `InstanceOpsAudit(action="husk_retire", created_by_agent_id="husk-recovery", target, reason=<rule id>, before_snapshot)` → (2) `terminate_instance(id)` → (3) `after_snapshot`; the LEDGER act row is written INSIDE the act's transaction through the in-txn sink (D7.12 §2 — final fix pass) | `husk-recovery:{instance_id}:retire:v1` | Sub-switch default OFF; `UNRECOVERABLE_OWNER_GONE` only in v1. The lane does NOT go through the tool-layer protected gate (it has no user provenance) — it re-evaluates `_protection_reasons` itself and refuses on ANY reason. |

**Mapping disposition on retire:** by construction the lane never retires a mapped chat root (protected ⇒ `PROTECTED_SURFACE`). For the operator path (`instance_terminate` with confirm) the recommendation is **keep the mapping**: the mapper already verifies the mapped instance's liveness and re-mints on the next inbound (mapper.py:417-418 "Mappings can outlive…"); deleting the mapping (`DELETE /sources/{id}/mappings/{mapping_id}`) is the explicit-reset alternative, as the `/new` path does.

### D3.11 OBSERVABILITY

- **One new table `husk_recovery_ledger`** (+ its own migration `daemon/migrations/versions/20261128_<HHMMSS>_create_husk_recovery_ledger.sql`, house rule: every new table = its own `.sql`; 141 files today). Append-only; one row per observation / act / refusal:
  `id uuid PK, created_at, boot_id, engine_job_id, kind ('observed'|'loss'|'redispatched'|'nudged'|'notified'|'retired'|'refused'|'terminalized'), instance_id, agent_id, parent_id, source_id, identity_key, intent_kind, classification, rule (text id of the fired rule), evidence (JSON: the leg results), actor ('intake'|'husk-recovery'), action, outcome, idempotency_key (UNIQUE where not null), attempts, error_class, detail (JSON)`.
  Indexes: `(instance_id, created_at)`, `(kind, created_at)`, `UNIQUE(idempotency_key)`.
  **Cycle-5 amendment (A2-3, binding): `'terminalized'` is ADDED to the `kind` enumeration above (8 kinds).** The seams already carry it (the D7.2 ledger bullet, seam-a §1, seam-c §11.5, seam-d §5); the design omitted it. The enumeration is CLOSED (AC-L1 FAIL-CLOSED): a code vocabulary built from an enumeration missing `'terminalized'` REFUSES the class-4 ledger row ⇒ the idempotency key `husk-recovery:{instance_id}:terminalize:v1` is never claimed ⇒ the irreversible act is REPEATABLE PER TICK. The code's `kind` vocabulary MUST EQUAL this enumeration — pinned by AC-B16 (M-B16: drop one kind from the code ⇒ RED; M-B17: drop it here ⇒ RED); the residue sweep AC-B14 / AC-B15 covers every `kind` enumeration in the plan dir. **Cycle-6 amendment (final fix pass, n-a — binding): both `kind` AND `classification` are table-level CHECK constraints in the A-ledger create migration (seam-a §1) — fail-closed at the DB (a `NULL` `classification` passes); AC-B16(b) parses the design enumeration == the CHECK set (M-B18 / M-B19); the `classification` enumeration of record is D3.8a (18 codes).**
  D1's **loss record at the point** is `kind='loss'` in the SAME table — one durable substrate for "what / evidence / rule / actor".
- **Counters trendable as a rising count:** the ledger is append-only, so `SELECT kind, classification, count(*)` is monotonic by construction; the lane exports a snapshot (`counters()` on the same shape as the pilot's legacy service) consumed by the engine's `EngineMetrics.snapshot()` labels `service_tag=husk-recovery, category=recovery_sweep` (bounded cardinality, spec.py:294-299).
- **`engine_runs` outcome usage:** liveness of the LANE only — `SUCCEEDED` per executed tick, `SKIPPED_SHADOW` / `SKIPPED_KILL_SWITCHED` / `SKIPPED_OVERLAP` as posture evidence, `FAILED_BACKOFF` + `error_class` when the tick itself failed. It is NOT the audit trail (closed vocabulary, no result payload, 30-day retention with the prune sweep still routed — D4-G10/G12).
- **Logs:** every line carries `instance_id` (the exact defect of registry.py:1360-1361). One ERROR per `loss`, one INFO per act, one WARNING per refusal.
- **Read surface:** the `instance_read` husk list renders `intent`, `classification`, `lane_disposition` (latest ledger row per instance) so an operator sees LEAVE vs ACT and the rule that decided it.

### D3.12 KILL-SWITCH HIERARCHY (widest → narrowest; a narrower switch never widens a wider one) — **SUPERSEDED IN PART by D7.5 (marker added cycle 5, N9): this table lacks the class-4 act switch — D7.5 adds `ENSEMBLE_HUSK_RECOVERY_ACT_TERMINALIZE=0` at level 5 (default 0); where this table and D7.5 disagree, D7.5 is the hierarchy of record (levels 1–4 stand unchanged).**

| # | Switch | Scope | Granularity | Effect |
|---|---|---|---|---|
| 1 | `ENSEMBLE_ENGINE_ENABLED=0` | every engine job | tick | all jobs `KILL_SWITCHED`; no tick ownership |
| 2 | `ENSEMBLE_ENGINE_SHADOW_MODE=1` | every engine job | tick (live resolver) | no executor invoked; `SKIPPED_SHADOW` |
| 3 | `SERVICES_HUSK_RECOVERY_USE_ENGINE=0` | this job | tick | `SKIPPED_KILL_SWITCHED` |
| 4 | `ENSEMBLE_HUSK_RECOVERY_MODE=observe` (default) | this lane | tick (read by the executor every run) | classify + ledger only; every act conjunct 6 fails |
| 5 | `ENSEMBLE_HUSK_RECOVERY_ACT_{REDISPATCH,NUDGE,NOTIFY,RETIRE}=0` (REDISPATCH/NUDGE default 1, NOTIFY/RETIRE default 0) | one act | tick | that act refuses |

### D3.13 EXACT ARMING SEQUENCE (live) — **SUPERSEDED IN PART by D7.5 (marker added cycle 5, N9): steps 4–6 below lack the class-4 TERMINALIZE step — D7.5 re-sequences step 4 = `ACT_TERMINALIZE=1` (class 4 only), step 5 = `ACT_REDISPATCH` + `ACT_NUDGE`, step 6 = `ACT_NOTIFY`, step 7 = `ACT_RETIRE`; D7.5's sequence (mirrored in seam-c §11.6 and the runbook §12) is the sequence of record; steps 0–3 stand unchanged.**

| Step | State | What it proves | Rollback |
|---|---|---|---|
| 0 | Staged release (D1 + D2 + D3) through tester + approver gates; live untouched | — | — |
| 1 | Boot with defaults: engine enabled, shadow ON, lane flag unset, MODE=observe | Job registered (version 1); `SKIPPED_SHADOW` run row every 300 s — "dormant is not absent". Verify via the engine router: job row + runs | none needed |
| 2 | Confirm the pilot's flag is OFF/unset (`SERVICES_ORPHAN_WATCHER_SWEEP_USE_ENGINE`), then `ENSEMBLE_ENGINE_SHADOW_MODE=0` + `SERVICES_HUSK_RECOVERY_USE_ENGINE=1`, MODE=observe (restart-scoped: both are boot/resolver inputs) | First real executor run: `SUCCEEDED` runs, ledger `observed` rows, ZERO acts. Parity check: ledger classifications vs the read-only detector's list on the same fleet | shadow ON (or flag `0`: tick-scoped) |
| 3 | Hold MODE=observe for ≥ 24 h (one full age-floor cycle) | The classification is stable; the subject reads `BY_DESIGN_IDLE_INFERRED / LEAVE` | — |
| 4 | `MODE=act`, `ACT_REDISPATCH=1`, `ACT_NUDGE=1`, `ACT_NOTIFY=0`, `ACT_RETIRE=0` (tick-scoped) | First mutations: re-dispatch of durable payloads and parent nudges only | `MODE=observe` (tick-scoped) |
| 5 | `ACT_NOTIFY=1` (optional) | User-facing notices for `RECOVERABLE_REUSABLE_PAYLOAD_LOST` | `ACT_NOTIFY=0` |
| 6 | `ACT_RETIRE=1` (optional, last) | Retire of `UNRECOVERABLE_OWNER_GONE`, non-protected only, audit row per act | `ACT_RETIRE=0` |

Step 2 is where the coupling bites: flipping the estate-wide shadow switch is also the pilot's green-light. The runbook MUST read the pilot flag first, and the lane's first armed window should be a quiet one. The decoupling is a core change (D4-G1).

---

## D1. THE MECHANISM FIX AT THE DISPATCH SEAM

### D1.1 The seam as it stands (why husks are possible)

Five independent commits stand between "a root exists" and "work is queued" on the inbound path: (a) the instance row (`instance_lifecycle.py:5896`), (b) the mapping (`mapper.py:525-533`, sync on the loop), (c) `update_last_message` (`mapper.py:608`), (d) `_prepare_enqueued_message`'s txn — MQ + Task + Event in one commit (`instance_messaging.py:3119`), (e) the JobItem (`job_queue_service.enqueue`). Between them sit `to_thread` DB calls and mission-record side effects (registry.py:1323-1327). The handler is one `try` whose `except` logs `"❌ Error in _handle_message: {e}"` WITHOUT `instance_id` (registry.py:1360-1361); the mapper's is id-less too (mapper.py:542-547). The dedupe mark precedes processing (registry.py:1044) and the store keeps NO payload — its own docstring: "If the caller fails to handle the message, it will be permanently dropped" (source/repository.py:1199-1201). Class (ii) is refuted (version==1 ∧ last_activity NULL ⇒ the enqueue txn never entered `_prepare_enqueued_message`); the remaining generators are by-design mints (v), and genuine loss between (a) and (e) (i-child, i-inbound, i-schedule).

### D1.2 Component 1 — the intent stamp at mint (write-once, zero migration)

```json
instances.metadata["dispatch_intent"] = {
  "v": 1,
  "kind": "inbound-message" | "schedule-fire" | "spawn-brief" | "none-by-design",
  "reason": "slash-new" | "typed-new" | "operator-mapping" | "api-spawn" | "room-join"
          | "mapper-inbound" | "scheduler-new-instance" | "spawn-tool" | "job-processor",
  "by": "<parent_id> | intake | operator | scheduler",
  "key": "inbound:{source_id}:{external_msg_id} | scheduler:{sid}:slot:{run_at} | spawn:{parent}:{child}",
  "expected_within_s": 900 | 3600 | 0,
  "minted_at": "<iso>"
}
```

- **Home:** the existing JSONB `Instance.metadata` column (`instance_metadata`), written in the spawn txn — the `member_name` precedent ("additive keys — zero migration", instance_lifecycle.py:5843-5848). No new column, no migration.
- **Plumbing:** one new optional kwarg `dispatch_intent: Mapping | None = None` on `spawn_instance` (instance_lifecycle.py:1823), merged into `effective_metadata` at :5821; it flows through `spawn_instance_with_mcp(**kwargs)` (manager.py:12157) unchanged. Every existing caller keeps default `None` ⇒ a missing stamp on legacy rows reads as `unknown` (observe-only), never as a husk-by-default.
- **Write-once:** only the spawn txn writes it. A later write with a different `kind` is refused (fail-closed). "Satisfied" is DERIVED from evidence (MQ/Task rows exist) and never written — one writer, no race, no second truth.
- **Per mint path:**

| Mint path | Stamps | Why |
|---|---|---|
| `mapper.get_or_create_instance` (inbound) | `inbound-message`, key `inbound:{source_id}:{external_msg_id}`, 900 s | The triggering message IS the expected first dispatch |
| `registry` `/new` — native slash AND typed `/new` (both set `force_new_instance=True`, adapter.py:1153-1156) | `none-by-design` (`slash-new` / `typed-new`), 0 | The registry knows BEFORE the mint and returns before enqueue (registry.py:1147-1159) — it passes the intent into `get_or_create_instance(force_new=True, dispatch_intent=…)` |
| `POST /sources/{id}/mappings` (operator) | `none-by-design` (`operator-mapping`), 0 | Held idle until the first inbound; today leaves NO log and NO audit (routers/mappings.py) — D1 also adds one INFO line with `instance_id` + `mapping_id` |
| `POST /instances` (API/UI spawn) | `none-by-design` (`api-spawn`), 0 | Held idle until the first user message |
| Spawn tool (`daemon/utils.py:747-755` → `spawn_kwargs`) | `spawn-brief`, by parent, key `spawn:{parent}:{child}`, 3600 s | The parent's `send_message(task=…)` normally lands within seconds |
| JobProcessor re-spawn / delegation spawns | `schedule-fire` or `spawn-brief` (`job-processor`) | Crash recovery of a missing instance for an existing job / delegation |
| Scheduler `new_instance` mode | `schedule-fire`, key = the slot key | The fire's job is the expected first dispatch |

### D1.3 Component 2 — loud loss AT THE POINT

- **Stage-tracked envelope** around the registry handler's post-mint section: `stage ∈ {mint, mapping, mission, enqueue, post}`. Any exit after the mint commit without an enqueue commit emits ONE id-bearing ERROR — `instance_id, source_id, external_msg_id, stage, intent.kind` — and ONE ledger row `kind='loss'` (same table as D3.11; the write is best-effort and fails open to the log line).
- **Exits covered:** `except Exception` (id-bearing rewrite of registry.py:1360-1361); `except asyncio.CancelledError` → record, then RE-RAISE (adapter stop, registry.py:964-979 — never swallow cancellation); the write-pause `RuntimeError` (write_pause_guard.py:166-172 → instance_messaging.py:2596) now lands in the id-bearing handler.
- **The no-log exits (indefinite `to_thread` / DB-lock waits):** every DB await AFTER the mint is wrapped in `asyncio.wait_for(…, timeout=intake_deadline_s)` (default 120 s) so an indefinite wait becomes a loud `TimeoutError` at the point instead of a silent hang. The stall class is additionally caught by the lane (the stamp's unmet intent) — belt and braces, because a process that is merely slow, not dead, deserves a loud timeout first.
- **Mapper except:** the mapper generates `instance_id` BEFORE the spawn (mapper.py:483) — log it.

### D1.4 Component 3 — retry-ability

**(a) Dedupe-mark ordering — mark AFTER the enqueue commit.** Today mark-then-process means a handler failure is a permanent, invisible drop. New order: persist → process → mark `enqueued`. The enqueue carries `idempotency_key = inbound:{source_id}:{external_msg_id}` so a redelivered message is a JobItem dedup hit (`idx_job_idempotency`) and its phantom prelude is compensated (`compensate_dedup_hit`, instance_messaging.py:3830-3856): at-least-once DELIVERY, at-most-once EXECUTION.

**(b) Payload persistence — the intake spool (what makes loss re-dispatchable).** Extend `processed_external_messages` (identity: `UNIQUE(source_id, external_message_id)`) with nullable `payload JSONB`, `state TEXT` (`marked` | `enqueued` | `lost`), `instance_id TEXT`, `updated_at` — ONE migration `20261128_<HHMMSS>_add_processed_message_payload.sql` (house rule). The row is written by `check_and_mark_processed` itself (mark = persist), `state='enqueued'` is stamped after the enqueue commit (best-effort), and the lane re-drives `state='marked'` rows past the intent's floor ⇒ `RECOVERABLE_REDISPATCHABLE`. Retention inherits `cleanup_old_processed_messages`. Rejected alternative: a separate `inbound_intake_spool` table — two tables keyed on the same identity drift apart.

**(c) Discord dedupe key flatten — IN D1 (same seam, needs a pin).** `registry.py:1037` reads the top-level `metadata["message_id"]` or `metadata["telegram"]["message_id"]`; Discord nests it under `metadata["discord"]` (adapter.py:1092; the registry itself reads that nesting at :1122-1126) ⇒ `external_msg_id` is falsy for every Discord inbound ⇒ NO `processed_external_messages` row ⇒ Discord has no redelivery dedupe and no id-bearing record at all. It belongs in D1 because (a) and (b) key on this id: without the flatten, mark-after-enqueue and the spool are moot for Discord. Fix: ONE source-aware resolver (top-level → `telegram.message_id` → `discord.message_id`), single-homed. Pins: Discord-shaped metadata resolves; typed `/new` (str id) dedupes; the slash interaction (`None`, adapter.py:1252) does not dedupe and mints `none-by-design`. **Pre-flight (blocking for this sub-item only):** confirm how Discord EDIT events are keyed — if an edit re-arrives with the same message id, the resolver must include the edit discriminator or edits would be deduped away.

### D1.5 Atomicity options — 5-axis matrix

| Option | Complexity | Scalability | Maintainability | Risk | Cost |
|---|---|---|---|---|---|
| **A. Single transaction** (instance + mapping + MQ/Task/Event + JobItem in one DB txn) | **High** — five writers across three services plus a substrate with its own admission/claim semantics; the mapping upsert is sync-on-loop; every future `await` inside the txn is a hazard | **Low** — one txn holding locks on `instances`, `instance_mappings`, `message_queue`, `task`, `job_queue_items` for the whole intake; PG-only in practice (SQLite parity paths break) | **Low** — couples intake, messaging and the job queue forever | **Med** — a failure leaves NO husk (everything rolls back), but couples three subsystems' txn lifetimes and the MCP preload boundary | **High** |
| **B. Compensating write** (on any post-mint exit: terminate the mint + unmap, log) | Med — one compensator per exit class, incl. `CancelledError` | Good — no long txn | Med — the compensator duplicates the mint's knowledge of what to undo | **High** — the compensator itself can fail or never run (crash between mint and compensator = still a husk); covers none of the no-log waits unless they are bounded first | Med |
| **C. Reconcile-on-read** (write-once intent stamp; the engine lane detects unmet intent and acts) | **Low-Med** — one JSON key at mint + one lane (D3) | Good — nothing on the hot path but a dict entry | **High** — one stamp, one reconciler, the five commits untouched | Med — detection latency = floor + cadence; the payload is lost unless persisted (so C alone yields `RECOVERABLE_REUSABLE_PAYLOAD_LOST`, not a re-dispatch) | **Low** |
| **D. Spool-first + stamp + reconcile** (persist the envelope FIRST; stamp intent at mint; the lane re-drives) — **RECOMMENDED** | Med — one column set + migration, mark reordering, one stamp | Good — the spool write is the first and only synchronous addition to the hot path | **High** — the durable record is the single source of truth; the stamp is its per-instance projection | **Low** — every exit class is covered, including process death (the one class no compensator can catch) | Med-Low |

**Recommendation: D, plus D1.3's loud loss at the point.** The dominant axis is Risk: the only exit classes that matter are the ones that leave no trace (waits, cancellation, process death), and only a durable record written BEFORE the loss can survive them. A is rejected (coupling three subsystems' transactions to save a reconcile lane that is needed anyway for historical rows and for the child-spawn crash path). B is not a separate mechanism here — the compensator IS the lane's act, running with identity and evidence in hand rather than in a blind `except`. C is D minus the spool: correct for every path whose payload is already durable (schedule prompt, parent brief via the parent), insufficient for inbound payloads.

### D1.6 Coverage

| Path | Fork / class | What D1 does | What the lane then does |
|---|---|---|---|
| Native slash `/new` (the SUBJECT) | (B) by-design | Stamp `none-by-design/slash-new`; the mapping's `discord.message_id IS NULL` no longer matters for classification | Excluded from H; never acts. Pre-stamp row: `BY_DESIGN_IDLE_INFERRED`, LEAVE |
| Typed `/new` | (B) by-design | Stamp `none-by-design/typed-new`; the str message id dedupes | Excluded from H |
| Ordinary inbound lost between mapping and enqueue | (A) i-inbound | Id-bearing ERROR + `loss` row + spool row `state='marked'` | `RECOVERABLE_REDISPATCHABLE` → `redispatch` from the spool (pre-spool rows: `RECOVERABLE_REUSABLE_PAYLOAD_LOST` → surface/notify, session kept) |
| Child spawn committed, parent crashed before `send_message` (716908e7) | (i-child) | Stamp `spawn-brief`, by parent, key `spawn:{parent}:{child}` | Parent alive → `nudge` (R2); parent terminal → `UNRECOVERABLE_OWNER_GONE` → retire candidate |
| Scheduler `new_instance` fire, enqueue failed | (i-schedule) | Stamp `schedule-fire`, slot key; loud loss | `redispatch` with the schedule's durable prompt (R1) |
| Operator mapping route | (v-operator) | Stamp `none-by-design/operator-mapping` + one INFO line | Excluded from H |

### D1.7 What D1 does NOT do

No change to the five-commit structure; no second writer on the stamp; no new `instances` column; no change to the mapper's sync-on-loop writes (routed F3); no behavior change for callers that pass no intent.

---

## D2. DETECTOR RECONCILIATION

**One shared expression, no predicate widening.**

1. **`never_dispatched_evidence_expr()` stays THE evidence expression** (repository.py:147-184). The detector keeps composing it through `filter_without_any_evidence_ids` (evidence-only). No new leg is added to E; E3/E5/E6/E7 stay in the detector's batched/row-local legs exactly as they are.
2. **Factor the strict state conjuncts into a sibling factory `never_dispatched_state_expr()`** in the same module (E's two clauses + `status == 'idle'` + `version == 1`). `filter_never_dispatched_ids` composes it (its SQL is unchanged) and **`ChildReportsService._ghost_child_filter` is re-pointed to return it** — still a staticmethod, still an `Instance`-scoped boolean expression, callers still negate it. The twin copy (child_reports.py:3576-3590) is deleted.
3. **What re-points and what pins it:**
   - Lockstep pin `tests/unit/test_pause_never_dispatched_ghosts.py` — must stay green with ZERO fixture edits (semantic-equivalence proof of the re-point). Both directions: pause-cascade skip set == ghost set on the fixture DB.
   - Containment pin repository.py:1076-1077 (`G ⊆ E`) — unchanged.
   - Detector `disagreement_pin` (instance_read.py:2178-2194) — its TEXT is corrected (it names `_ghost_child_filter` as "the OTHER canonical copy"); its claim (H ⊄ G, H ⊆ E on the evidence conjunct) is unchanged. Likewise the docstring at repository.py:160-171.
   - New pins: `test_husk_e7_checkpoint_leg.py` and `test_instance_read_husk_spawn_stamp.py` keep passing untouched; add the by-design exclusion pin (a `none-by-design` stamped row is absent from H; a `spawn-brief` stamped row is present).
4. **By-design exclusion lives in the detector's row-local candidate filter, not in E** — a narrowing by positive declaration (§D3.7). Pre-stamp rows are never excluded on inference; they are labelled.
5. **The idle → processing liveness vocabulary: ROUTED, not fixed here.** `_liveness_for` is a pure lookup on `_STATUS_CANONICAL_MAP` by design ("NO parallel vocabulary set is maintained here", instance_read.py:293-304; work_status.py:67-169 — N5: the `_STATUS_CANONICAL_MAP` span). Changing `idle → "idle"` or consulting task evidence inside it alters every consumer of the canonical map (fleet views, FE work-status aggregations, `instance_list`) — cross-system blast radius with no recovery value: the husk truth is carried by the detector's classification and the lane's `lane_disposition`, which are rendered alongside liveness. Routed follow-up (F9): a distinct evidence-derived liveness (`spawned-never-dispatched`) for idle ∧ version==1 ∧ E rows, added to the canonical map in its own commission.

---

## D4. CAPABILITY-GAP REPORT — what Engine Arc cannot express for this lane (for the Emperor)

Rule 3/4 compliance: each item is a FINDING, not a silent fallback. None of them blocks the lane; G1 and G2 shape the arming sequence and the shadow contract.

| # | Gap | Evidence (HEAD) | Consequence for this lane | What the core would need |
|---|---|---|---|---|
| **G1** | **Execution requires the GLOBAL shadow switch OFF.** No per-job shadow posture | `shadow = self.shadow_active or executor is None` (execution.py:440); `shadow_mode` is one `EngineConfig` bool (config.py:3471) | Arming this lane means flipping `ENSEMBLE_ENGINE_SHADOW_MODE=0` estate-wide — the same switch that green-lights the pilot. The lane cannot go live while the estate stays in shadow | A per-job posture (`JobSpec.shadow_exempt: bool` or `posture: "engine" \| "job"`) evaluated in the shadow gate per spec |
| **G2** | **No shadow-observer hook.** In shadow the executor is never invoked | execution.py:439-446 stamps `SKIPPED_SHADOW` and returns | "Classify + observe + emit in shadow" is inexpressible; shadow yields due-ness evidence only. The lane's first classification can only happen after G1's flip | An optional read-only `shadow_probe` callable invoked under shadow, stamped with its own outcome (e.g. `SHADOW_OBSERVED`), forbidden from mutating |
| **G3** | **No module-registration seam.** Specs come only from the legacy continuity table; executors attach only in `api.py`'s lifespan | `build_observer_specs` over `CONTINUITY_JOBS` (boot.py:188-243; estate.py:69-163 — "the 12 in-scope `SERVICES_*` continuity rows"); api.py:4256-4304 | A NEW engine-native service must edit `api.py` boot wiring and cannot use the estate row without pretending to have a legacy knob | An entry-point registry for engine-native modules (`build_spec(config)` + `attach(engine_svc, …)` discovered at boot), so "new services go under the new core" needs no api.py edit per service |
| **G4** | **The dual-path flag family presupposes a legacy twin; `JobSpec` has ONE `kill_switch_key`** | dualpath.py:28-39 ("OFF ⇒ the legacy loop owns"); spec.py:282 | An engine-native job must borrow `SERVICES_<X>_USE_ENGINE` as a plain enable key, and "migration flag" and "kill switch" collapse into one variable | An engine-native enable key family, or a `kill_switch_key` distinct from the ownership flag |
| **G5** | **Hyphen-normalization drift inside the core** (pre-reported in code as "reported not patched"; restated per rule 4) | `dualpath.py:31` derives `SERVICES_{slug.upper()}_USE_ENGINE` WITHOUT `-`→`_`; `boot.py:210-212` derives the spec's `kill_switch_key` WITH it | A hyphenated service tag reads two different env keys at the legacy site and the engine spec (the pilot normalizes locally to survive it) | Single-home the derivation (one function both sites call) |
| **G6** | **Interval-only in practice.** `EventTrigger` is a data spec; executors receive no event payload; no delay-after-event trigger | `ingest_event` only sets a `pending_event` latch (execution.py:638-658); executor contract is `Callable[[], …]` | The ideal trigger ("instance minted" + a delay) is inexpressible; v1 uses interval + age floor, which is adequate | Pass the event payload to event-triggered executors; a debounce/delay attribute on `EventTrigger` |
| **G7** | **Single-flight is in-process only** | `JobLockTable` = `asyncio.Lock` per job (locks.py:16-41) | Two daemons on one DB would both run the lane; the lane must carry DB-level idempotency itself (ledger `UNIQUE(idempotency_key)` + JobItem unique) | An optional DB advisory-lock backend for `JobLockTable` |
| **G8** | **The tick is serial across due jobs** | `for job_id in due_ids: await self._dispatch_one(...)` (execution.py:196-198) | One slow job delays every other due job up to its `max_runtime_s`; the lane must be bounded (caps, 45 s) | Per-job supervised tasks with a join deadline |
| **G9** | **The executor gets no run context** | `Callable[[], dict]`; `_executors.get(job_id)` then called with no args | Ledger rows cannot cite `engine_run_id`/`attempt`; correlation is by `(job_id, started_at)` only | Pass a `RunContext(job_id, run_id, attempt, boot_id)` |
| **G10** | **`engine_runs.outcome` is a closed vocabulary with no result payload** | state.py:33-48, 73-82; models.py:383-411 | Per-classification counts cannot live in `engine_runs`; the lane needs its own ledger for trendable counts | An optional `result_digest` JSON on `engine_runs` |
| **G11** | **No tick-latency signal below the stall threshold** | Stall = `3 × tick_resolution + boot_max_window` = 123 s (watchdog.py:13-14; config.py:3480-3518) | The 85 s engine tick gap that brackets the subject's birth (11:41:27.8 → 11:42:52.8) is BELOW the threshold: it raised nothing. If the gap was loop starvation (F3 is a candidate), the core cannot see it. Correlation only — not excluded, not proven | A tick-latency budget metric + a "slow tick" warning an order of magnitude below the stall threshold |
| **G12** | **`engine_runs` retention is a knob without its sweep** | `run_retention_days` default 30, "the prune sweep itself rides the module-migration tail" (config.py:3565-3572) | `engine_runs` is neither pruned nor a durable audit; the ledger must not depend on it | The prune sweep (already routed in the engine plan) |
| **G13** | **`DB_OFFLOAD` runs on the loop's DEFAULT executor** | `asyncio.to_thread(fn, …)` (dispatch.py:43-60); `tick_workers` sizes only `DEDICATED_EXECUTOR` (config.py:3490-3498) | The lane's thread competes with every other `to_thread` caller in the daemon (repositories, adapters); its latency is not tunable per job | A bounded engine-owned offload pool, or per-job `max_concurrency` on the class |

---

## D5. RISKS / BLAST RADIUS / WHAT NOT TO DO / TEST STRATEGY

### Risks

| Sev | Risk | Mitigation (design) |
|---|---|---|
| 🔴 | **Retiring a live-but-quiet session** (false positive on an irreversible act) — user context and mapping lost | Retire is `UNRECOVERABLE_OWNER_GONE` ONLY in v1 (parent terminal, no durable brief); protected targets never; sub-switch default OFF; the audit row and the status flip COMMIT IN THE SAME TRANSACTION (in-txn `audit_sink`, never a separate pre-act commit); 2/tick cap; dry-run ledger rows exist from the observe phase for every candidate |
| 🔴 | **Re-dispatching a turn that actually started** (a degraded evidence leg, e.g. the checkpoints table absent) ⇒ double execution | Refusal conjunct 4: ANY degraded leg ⇒ refuse; E3 (JobItem) and E7 (checkpoints) both mandatory for an act; strict state re-read inside a conditional transition; stable idempotency key on the JobItem |
| 🔴 | **Blocking the loop inside the executor** stalls the engine tick and every engine job | `DB_OFFLOAD` with SQL in the worker thread; acts via `run_coroutine_threadsafe` to the main loop with a 20 s timeout; never `asyncio.run` on loop-bound services; `max_runtime 45 s`, policy `cancel` |
| 🟡 | **Global shadow coupling** (G1): arming this lane arms the pilot if its flag is ON | Arming runbook reads the pilot flag first (§D3.13 step 2); first armed window in a quiet period; or wait for G1 |
| 🟡 | **A wrong stamp mis-classifies silently** (a mint path stamped `none-by-design` by mistake would hide real husks) | Per-path stamp pins (T10); `unknown` is the fail-safe (observe-only, never excluded); the stamp is write-once so a bad value is loud at the first audit, not drifting |
| 🟡 | **Spool write volume on the hot inbound path** (payload JSON per message) | Payload + refs only; retention inherits `cleanup_old_processed_messages`; measure before/after on the staged release |
| 🟡 | **Discord dedupe activation changes behavior** (D1.4): previously re-processed redeliveries/edits become deduped | Pre-flight edit-key check (D1.4); ship behind the same staged release; a pin for the edit discriminator if needed |
| 🟡 | **Discord dedupe + slash `/new`**: the interaction has no message id — must never be deduped (it would block consecutive `/new`) | Pin: `None` id ⇒ no dedupe ⇒ `none-by-design/slash-new` |
| 🟢 | Candidate scan cost at 300 s on a ~6k-row fleet | Bounded by the age floor in SQL; 200/tick classify cap |

**Blast radius:** D3 adds one engine-native module, one api.py boot edit, one table + migration. D1 touches the registry handler's error envelope, the dedupe ordering, `spawn_instance` (one optional kwarg), five mint call sites, one column set + migration. D2 is a re-point inside two functions plus docstrings. Nothing in the lane mutates source code paths the pilot owns; the pilot's conjunct is untouched.

### What NOT to do

- Do NOT act on the subject (LEAVE). Do NOT delete or rewrite its mapping.
- Do NOT widen the evidence expression; do NOT add a second copy of the ghost predicate; do NOT touch `_liveness_for` / the canonical status map (routed F9).
- Do NOT add an `instances` column for intent (JSON key; zero migration).
- Do NOT bridge `InstanceMessagingService` with `asyncio.run` in a worker thread.
- Do NOT change the pilot's ownership conjunct or its flag.
- Do NOT run the lane's classifier on a private loop "for shadow" — that is the silent second architecture the Emperor's rules forbid.
- Do NOT write to the live DB or restart the live daemon from this lane; staged release only; no live instance surgery.

### Test-strategy outline (pins BOTH directions; RED-confirm each at HEAD in a throwaway per POK mutproof-01/02)

| # | Pin | Passes when | RED control |
|---|---|---|---|
| T1 | A repaired spawn dispatches | `spawn-brief` stamped child + enqueue ⇒ MQ/Task exist ⇒ absent from E, G, H, A; lane classifies `not-a-husk` | Remove the enqueue ⇒ present in H and A |
| T2 | A genuine husk is still detected | zero rows ∧ idle ∧ v1 ∧ age > floor ⇒ in H; in A when intent is actionable; `test_pause_never_dispatched_ghosts.py` green with ZERO fixture edits after the re-point | Blind the E2 leg ⇒ the lockstep test REDs |
| T3 | A by-design idle is NOT flagged | `none-by-design` stamped row absent from H; pre-stamp root with the STRUCTURAL test = conversation ⇒ `BY_DESIGN_IDLE_INFERRED`, disposition LEAVE, zero acts (the round-1 'interaction-shaped mapped root' wording is SUPERSEDED by D7.9(1)/(2)(b)) | Delete the exclusion ⇒ the stamped row appears in H |
| T4 | Refusal on identity-lost | no stamp / mapping / parent / schedule ⇒ `refused:identity-lost` ledger row; status unchanged; zero MQ/Task/JobItem rows | Remove conjunct 1 from the rule ⇒ the fixture is acted on (RED) |
| T5 | Double-tick idempotency | two concurrent classify+act on one row ⇒ exactly ONE JobItem (idempotency key), ONE `act` ledger row (UNIQUE), second = `echo`; engine-level: second tick while in flight ⇒ `SKIPPED_OVERLAP` | Drop the stable key ⇒ two JobItems (RED) |
| T6 | Protected-target refusal | chat-root / `leader` / protect-marker fixtures ⇒ `refused:protected`; status and mapping unchanged | Remove conjunct 5 ⇒ RED |
| T7 | D1 loss at the point | exception after mint ⇒ ERROR carries `instance_id` + `loss` row; `CancelledError` ⇒ recorded AND re-raised; a hung `to_thread` ⇒ `TimeoutError` at the deadline + `loss` row | Revert to the id-less except ⇒ the id assertion REDs |
| T8 | D1 mark-after-enqueue | crash between enqueue and mark ⇒ redelivery is a JobItem dedup hit; no second Task survives (phantom compensated) | Revert ordering ⇒ the "marked, never handled" fixture reappears (RED) |
| T9 | D1.4 Discord key | nested `discord.message_id` resolves; typed `/new` dedupes; slash interaction (`None`) does not dedupe | Revert the resolver ⇒ the Discord pin REDs |
| T10 | Stamp pins | each mint path writes the expected kind/reason/key; a second write with a different kind is refused | Stamp the wrong kind on one path ⇒ RED |
| T11 | Engine participation | spec passes `validate_spec`; re-register with a change bumps `version`; shadow ⇒ `SKIPPED_SHADOW` and the executor is NOT invoked; flag `0` ⇒ `SKIPPED_KILL_SWITCHED`; `MODE=observe` ⇒ ledger rows only; the executor is sync (`DB_OFFLOAD` refuses a coroutine); the manager dependency resolves at due-time, never at construction | Register a coroutine executor ⇒ TypeError (RED) |
| T12 | Degraded-leg refusal | checkpoints table absent (SQLite fixture) ⇒ no act, `refused:ambiguous` | — |

---

## D6. ROUTED FINDINGS (not in scope — carried, not dropped)

| # | Finding | Verification at HEAD | Route |
|---|---|---|---|
| F1 | Outbound dispatcher's stale `_progressive_sent_sources` swallow: a leftover set member silently drops a `dispatch_completed` (dispatcher.py:526-529: `if source in …: discard; return`) | Code shape verified. Causal link to anomaly 4d21de10 (the ~11:45Z lost outbound reply) is a HYPOTHESIS, not proven | Outbound dispatcher owner: TTL/eviction on the set, or a per-message guard instead of per-source |
| F2 | WC-watchdog leg-1 probe is unwired: `waiting_children_watchdog.py:1370` duck-types `list_live_delivery_tasks_for_instance`; the task repository has NO such method (only `list_live_process_report_carriers_for_instance`) ⇒ leg 1 returns `False` ("no evidence") in production | Verified by grep (no definition in repositories/task/repository.py) | Root cause of anomaly 1a6eb883 per the digest — watchdog owner: add the method or re-point the probe; pin the wiring (a `None` probe must be UNKNOWN, not `False`) |
| F3 | Loop-blocking sync DB on the inbound path: `mapper.py:406` `self.get_mapping(...)` and `:525-533` `create_instance_mapping` run synchronously inside async `get_or_create_instance`; `registry.py:1199` sync read | mapper lines verified | Candidate contributor to the 85 s tick gap (correlation only). Wrap in `to_thread` in its own commission (touches the mapping upsert path) |
| F4 | Stranded-surfacing switch comment/code inversion: `auto_continue_boot_pass.py:146-149` says "DEFAULT OFF — surface-only … anything other than '1' means surface-only"; the code at :156 is default ON (`os.environ.get(ENV, "1") != "0"`, docstring "Default ON") | Verified | Fix the comment (an operator reading it believes retire is off by default). Anomaly report filed |
| F5 | Discord inbounds never reach the dedupe mark (registry.py:1037 vs adapter.py:1092 nesting) | Verified | IN D1 (D1.4). If the leader routes it out instead, it must land as its own pin-backed commission — never dropped |
| F6 | Operator mapping route leaves no log/audit: `routers/mappings.py` defines `logger` (:20) with ZERO `logger.` calls; POST spawns (:118) + maps (:135) with no dispatch | Verified | D1 stamps it `none-by-design/operator-mapping` + one INFO line; a full request audit row is routed |
| F7 | `engine_runs` prune sweep not implemented (knob only) | config.py:3565-3572 | Already routed in the engine plan (G12) |
| F8 | Pilot's `asyncio.run`-in-thread bridge is valid only for loop-agnostic bus methods | orphan_watcher_sweep.py:190-195 | Informational for every future migration: do not copy the bridge to loop-bound services |
| F9 | Evidence-derived liveness for idle ∧ v1 ∧ E rows (`spawned-never-dispatched`) | — | Canonical status map owner (D2.5) |
| F10 | Pre-stamp rows: a one-time intent backfill for history | — | Operator one-off AFTER the staged release (no live DB writes from this lane); optional — `unknown` is observe-only by rule |

---

## 9. Decisions — RULED / CLOSED (leader / Emperor)

1. **Spool home** — extend `processed_external_messages` (recommended: one identity, existing cleanup) vs a new `inbound_intake_spool` table. — **RULED (round 1, R1): extend `processed_external_messages`** (one migration; payload columns; cleared on enqueue).
2. **D1.4 Discord dedupe in this lane** — recommended IN (the spool and mark-after-enqueue key on it), gated by the edit-key pre-flight; alternative: route as its own commission. — **RULED (round 1, R2): IN-LANE**, with the edit-key pre-flight pin (AC-A5.5).
3. **Shorter floor for stamped inbound intent** — recommended 900 s for `inbound-message` stamps only; everything else keeps 86400 s. Alternative: uniform 86400 s (slower recovery of lost user messages, simpler). — **RULED (round 1, R3): 900 s for `inbound-message` stamps only.**
4. **Arming vs G1** — flip the estate-wide shadow for step 2 (pilot flag verified OFF first) or wait for the per-job posture (G1) before the first live classification. — **RULED (round 1, R4): Engine Arc AS-IS — no engine-core changes; the ladder is DOCUMENTED, not executed.**
5. **Retire in v1** — recommended: `UNRECOVERABLE_OWNER_GONE` only, sub-switch default OFF (step 6). Alternative: no retire at all in v1 (surface only). — **RULED (round 1, R5): `UNRECOVERABLE_OWNER_GONE` only, sub-switch default OFF.**
6. **Backfill of pre-stamp rows** — recommended: none in this lane (F10). — **RULED (round 1, R6): NO backfill** (pre-stamp rows are labelled, never excluded on inference).

## 10. Open questions (non-blocking)

> **Cycle-3 namespace fix:** the questions below are `§10-Q1` and `§10-Q2` (the design's own namespace). Seam E's questions are `E-Q1` / `E-Q2` (see `seam-e-root-failure-escalation.md`). The two sets are never both written as "Q1"/"Q2".

1. **§10-Q1.** Does the scheduler expose a re-drive seam for an orphaned `new_instance` mint? If none, the lane enqueues the schedule's durable prompt into the SAME instance with its own stable key (re-delivers the job; never re-fires the slot) — the design assumes this.
2. **§10-Q2.** Are `os.environ` flips reachable without a restart on the live daemon (settings surface)? If not, step 2 of the arming sequence is restart-scoped and steps 4-6 are not — the runbook states both.

---

## Appendix A — Anchor precision notes (supersede the approximate cites above)

- `kill_switch_key` derivation: `daemon/services/engine/boot.py:210-212` (cited as ~222-225 in D3.4).
- `compensate_dedup_hit` call site: `daemon/services/instance_messaging.py:3835` (cited as 3830-3856 in D1.4).
- Mapper pre-generates `instance_id`: `daemon/sources/mapper.py:485` (cited as 483 in D1.3).
- Born-dead-trap comment: `daemon/api.py:4289` (cited as 4284-4287 in D3.3 — corrected in the cycle-3 anchor pass to `:4289-4291`).

## Appendix B — Set glossary

E evidence-only · S strict state (idle ∧ v1) · G = E ∧ S (acting gate via the containment pin) · H detector observing set (unchanged) · A = H ∩ G ∧ actionable intent ∧ ¬protected (the lane's acting set). By-design idles are excluded from H through the stamp, never through E.

---

## D7 — class 4 (terminal task, non-terminal instance), the structural agent-kind gate, root-failure escalation, torn-write robustness

Addendum of record (2026-11-28). Supplements D1-D6; nothing above is rewritten. Where D7 narrows D3, the narrowing is stated explicitly in §D7.1.4.

**Specimens.** (1) 4ae353b5 — Ari root, Discord #data-center, the Emperor's native `/new` slash, no follow-up message: CONVERSATION, by design, LEAVE. (2) 375b80f3 — `project-manager` ROOT spawned by the job_processor (`parent=None`, `source=default`), `running`, version 2, zero checkpointed messages, task 48253 FAILED 11 s after the 01:01:47 restart (`task.error = 'Message 0d54db6d-… not found in message_queue for task 48253'`), never terminalized for 51 h. The chain is leader-measured; I verified the code sites it runs through: the raise at `daemon/services/task_processor.py:418-423`, the manager wrapper `daemon/manager.py:14337` → `_send_error_report`, the root skip at `daemon/services/error_reporting.py:505-508`, the ERROR write at `:207-208`, the finalize race at `daemon/services/job_feedback_observer.py` (raise at `:4460`; the instance write at `:4554` is skipped for a terminal instance by the `:4520` guard — cycle-3 anchor pass), the boot wording at `daemon/manager.py:1705`.

**Emperor's structural correction (binding):** front-facing agents are spawned for a CONVERSATION (empty + no task = by design); internal agents are spawned for a PIECE OF WORK (empty + no task = ALWAYS a failure; empty + TERMINAL task = ZOMBIE). Gate 0 derives the kind from a DECLARED property, never a hardcoded id list.

### D7.1 GATE 0 — the structural agent-kind gate (R7) — **superseded in part by D7.9 (cycle-2 correction: stamp-first ORDER; the mapping signal is dropped)**

**Predicate (reused, unchanged):** `_is_user_facing_root(parent_id=…, source_type=…)` — `daemon/tools/instance.py:3484` (the `def` line — ONE citation form everywhere): parent empty ∧ `source_type ∈ CHAT_SOURCE_TYPES_FOR_ROOT` (frozenset, DEFINED at `daemon/tools/instance.py:3480` — N11; `repository.py:1355` is the base `CHAT_SOURCE_TYPES` tuple) (= `("telegram", "slack", "discord", "whatsapp")`, repository.py:1355); fail-closed on BOTH legs. It is the same predicate `_protection_reasons` uses for the `chat-root` reason (instance_ops.py:380-392), so **the by-design-exempt set equals the act surface's protected set** — an exemption can never become a mutation target. `source_type` is read from `instances.metadata["source_type"]`, written at spawn only when provided (instance_lifecycle.py:2439-2441).

| Gate 0 output | Condition | Meaning for the empty/no-task family |
|---|---|---|
| `CONVERSATION` | `_is_user_facing_root` is True | empty + no task = BY DESIGN (never a husk) |
| `WORK` | everything else — any child, any root with a non-chat or missing `source_type` (job_processor spawns, spawn-tool children, schedule mints, API/UI roots) | empty + no task = ALWAYS a failure (D3 lane, by identity); empty + TERMINAL task = ZOMBIE (Gate 1) |
| `AMBIGUOUS` | a secondary signal CONTRADICTS Gate 0 (a `WORK` row stamped `none-by-design`; a `CONVERSATION` row stamped `spawn-brief`/`schedule-fire`) | surface-only, never mutate, never exempt |

**RETIRED (D7.9(2)(a)) — superseded in full by the cycle-2 correction.** The whole secondary-confirmation rule below is WITHDRAWN: the mapping signal (`discord.message_id IS NULL`, slash-minted) is DROPPED (D7.9(1)), and the `HELD_USER_ORIGIN` refusal class is RETIRED (D7.9(2)(a)). **What replaces it:** the stamp DECIDES — a `none-by-design` stamp on a `WORK`-kind row is `BY_DESIGN_IDLE` (exempt) with the kind contradiction TAGGED on the observed row, NEVER a refusal; a stamp-ABSENT row is judged by the STRUCTURAL test (`_is_user_facing_root`), fail-closed to WORK. (Historical text, kept for the record only — not operative: mapping `discord.message_id IS NULL` and the `none-by-design` stamp used to raise the confidence of a `CONVERSATION` classification and used to tag a `WORK` row as `HELD_USER_ORIGIN` → `refused:identity-lost`.)

**How the lane tells the two specimens apart — by construction, no special case:**

| Input | 4ae353b5 | 375b80f3 |
|---|---|---|
| `parent_id` | null | null |
| `metadata.source_type` (spawn) | `discord` (mapper.py:489 passes the source's type) | absent / `default` (job_processor spawn passes none) |
| **Gate 0** | **CONVERSATION** | **WORK** |
| Evidence | empty (E holds: no MQ, no task) | NOT empty: one task row, FAILED; zero MQ; zero checkpoints |
| Gate applicable | D3 (empty + no task) → by design | Gate 1 (empty + TERMINAL task) → ZOMBIE |
| `_protection_reasons` | `chat-root` → protected | none (`project-manager` ≠ `leader`, no marker) |
| Disposition | LEAVE; observed once as `BY_DESIGN_IDLE` (or `_INFERRED` pre-stamp) | `ZOMBIE_TERMINALIZE_TO_MATCH` → terminalize to ERROR when armed |

The partition is structural: D3's sets are built on E (no MQ ∧ no task) and its acting set additionally requires version == 1 — 375b80f3 has a task row and version 2, so it is in NO D3 set; Gate 1 selects exactly the complement shape (¬E with a terminal latest task). A row can never be both.

#### D7.1.4 Narrowing of D3 (stated, binding)

- `BY_DESIGN_IDLE_INFERRED` (D3.8) may be assigned ONLY to `CONVERSATION`-kind rows. A `WORK`-kind empty row is never inferred by-design.
- D3's refusal conjunct 2 ("intent resolved") stands; for `WORK`-kind rows the classification is always a failure class, and the ACTION still requires identity (R1/R2) — otherwise `UNRECOVERABLE_IDENTITY_LOST` (refuse).
- The detector's by-design exclusion (D2.4) is tightened from "stamp says none-by-design" to "Gate 0 says CONVERSATION ∧ (stamp says none-by-design ∨ stamp absent)". A `WORK` row stamped `none-by-design` is NOT excluded — it is EXEMPT with the kind contradiction TAGGED (SUPERSEDED by D7.9(2)(a): the `HELD_USER_ORIGIN` refusal class is RETIRED — never a refusal row).
- No meta.json field in this lane (R7). Routed hardening F11: a declared front-facing property on `AgentMetadata`, consumed by `_is_user_facing_root` as a third leg, so API/UI spawns of front-facing agents classify as CONVERSATION instead of the RETIRED `HELD_USER_ORIGIN` class (SUPERSEDED by D7.9(2)(a)).

### D7.2 GATE 1 — class 4 `ZOMBIE_TERMINALIZE_TO_MATCH` (R8) — **superseded in part by D7.9 (a COMPLETED latest task is never terminalized in v1)**

**Detection signal:** `instances.status` non-terminal ∧ NO live task (no task in `pending`/`running`/`paused`) ∧ the LATEST task (by `created_at`) is terminal (`completed`/`failed`/`cancelled`). Read from the task table directly — never from the API's derived `current_task` (instance_read.py:960-978) and never from `last_activity_at` (the recency lie: `task.started_at` does not move it).

**Detection leg — a NEW read-only repository method, NOT a leg on `classify_stranded_running_instances`** (cycle-4 leader ruling, B2). The original design put one grouped read on `classify_stranded_running_instances` (task/repository.py:1646+); **that is SUPERSEDED.** The method SHORT-CIRCUITS on the boot-epoch comparison at `:1697-1706` (`activity_ts > boot_epoch` ⇒ `classification="3"`, `continue`) BEFORE any task read (`:1711+`) ⇒ on a RUNNING daemon (where `last_activity_at` is after the last boot) EVERY class-4 zombie is dropped into class "3" and never reaches class "4". **The lane therefore uses a NEW read-only method** `TaskRepository.find_terminal_task_on_non_terminal_instances(limit)` — `instances.status` non-terminal ∧ NO live task (pending/running/paused/processing) ∧ the LATEST task's status ∈ (`completed`, `failed`, `cancelled`) ∧ **NOT (`instances.status = 'idle'` ∧ the latest task's status = `completed`)** — the known-healthy turn-end shape is EXCLUDED at the SQL (final fix pass, approver 003 — leader ruling (a); D7.2 conjunct 2, fixture `healthy_turn_end`) — **ALL terminal-latest rows EXCEPT that healthy shape (cycle 5, A2-2(i); instance-status scope narrowed by the final fix pass, D7.12 §1; binding: the cycle-4 `{failed, cancelled}` filter is SUPERSEDED — it never returned a COMPLETED carrier, i.e. the census's 8 = the specimen + 7 children; the 3 leader roots are SESSION_IDLE_BY_DESIGN (by-design idle sessions, not defects), and contradicted this paragraph's own status-agnostic claim)**; newest-first; bounded — **called with `limit=CLASS4_CAP_PER_TICK`, the step's OWN cap (D3.6 — final fix pass, ruling (ii))**. **Why the exclusion (approver 003 — the class-4 source was STARVED):** `idle` is non-terminal and `idle` ∧ latest `completed` is the healthy end of every conversation turn, so under a newest-first, `limit`-bounded, cursor-less feed every idle session with ≥ 1 completed turn outranked OLDER zombie rows; a healthy set > the cap ⇒ the zombies were NEVER returned, and the shared candidate cap compounded it. KEPT in the feed: `running` ∧ `completed` (the census's 8 = the specimen + 7 children; the 3 leader roots are SESSION_IDLE_BY_DESIGN (by-design idle sessions, not defects) — the two observe-only classes), `idle` ∧ `failed`/`cancelled` (`ZOMBIE_IDLE_SUSPECTED`) and `running` ∧ `failed`/`cancelled` (the specimen). The predicate is STATUS-ONLY (no `parent_id` leg) and is a DETECTION-scope rule ONLY — the classifier and the taxonomy are unchanged. Measured shapes: `evidence.md` §5 (all 8 census carriers are `running`; the healthy-idle population is UNMEASURED — the exclusion makes the cap's reach independent of it). Stated residual: newest-first is KEPT as ruled — a post-exclusion population larger than the cap still starves its oldest rows; the lane logs ONE id-bearing truncation WARNING. **The LANE CLASSIFIER applies the act split (A2-2(ii), binding):** latest task `completed` ⇒ observe-only — ROOT ⇒ `SESSION_IDLE_BY_DESIGN`, CHILD ⇒ `COMPLETED_NOT_LANDED_CHILD` (the observed row carries the three ladder legs); latest task `failed` / `cancelled` ⇒ `ZOMBIE_TERMINALIZE_TO_MATCH` (armed only; the lane conjuncts below). The repository leg is STATUS-AGNOSTIC over the terminal set; the taxonomy and the act split live ONLY in the lane classifier. **Canonical tick (A2-2(iii), binding):** the executor produces class-4 candidates in BOTH observe and act modes through an explicit `tick_class4()` step placed AFTER the never-dispatched candidates (seam-c §3 step 3) — the step is never act-gated and is the ONLY class-4 source (the never-dispatched expression and the spool side never yield a class-4 row). Pins AC-C22c / AC-C22d (incl. the population-pressure pin AC-C22d(e) — final fix pass, ruling (iii)); legs M-C24c / M-C24d / M-C24f / M-C24g / M-C24h. **`classify_stranded_running_instances` and the the stranded classes 1a/1b/2/3 (N6: the class strings LIVE in `daemon/repositories/task/repository.py`; the boot pass only CONSUMES them) stay BYTE-IDENTICAL** — no hunk, no new class there, no boot-epoch interaction. **The boot pass does NOT surface class 4 in this lane** — lane-only detection covers it on the lane's own cadence (ledger + detector report); a boot-pass surfacing leg is a SEPARATE lane's work ⇒ **F12 is ROUTED, not fixed here** (see the F12 row). The ACT lives in the engine lane as designed.

**Lane conjuncts for the ACTING class (all must hold; evaluated on the main-loop hand-off):**

1. Gate 0 = `WORK` ∧ `_protection_reasons` empty (leader / protect-marker rows are surfaced).
2. `status == running` in v1. (`idle` + terminal latest task is the HEALTHY end of a conversation turn; `idle` + FAILED/CANCELLED latest task is `ZOMBIE_IDLE_SUSPECTED` → surface-only until a "no retry pending" leg exists — routed F13.) **Final fix pass (approver 003, ruling (a)): the HEALTHY half of this conjunct is now enforced at the DETECTION SQL — `idle` ∧ `completed` rows are NOT returned by the repository leg (they starved the bounded feed); `idle` ∧ FAILED/CANCELLED rows are still returned and classify `ZOMBIE_IDLE_SUSPECTED`.**
3. No live task; no live JobItem (E3); no `ready`/`pending` message_queue rows.
4. No non-terminal children (else `ZOMBIE_WITH_LIVE_CHILDREN`, surface-only); no pending dependency watcher (a watcher may still re-drive); no pause marker; not `waiting`/`waiting_children`/`paused`/`queued`.
5. The task's terminal stamp is older than a 15-minute grace and the row is past one full lane interval since boot (the observer finalize and the boot sweeps get first claim; the specimen failed 11 s after boot — a boot-time owner must be allowed to win).

**Verdict map (terminalize TO MATCH the task):**

| Latest task | Instance target | Why |
|---|---|---|
| `failed` | `error` | What the failure path would have written had the root guard not skipped (error_reporting.py:207-208; R9(i) makes that path root-complete). `failed` ("task-level failure") is left to the paths that already set it — one convention, not two |
| `cancelled` | `terminated` | The work was cancelled; the instance has nothing left to do |
| `completed` | `completed` | Only when stuck `running` (the finalize race); `idle`+`completed` is healthy and never selected |

**The act primitive (one mutation path, race-safe by construction):** `terminate_instance(instance_id, terminal_reason=<PER-VERDICT token: "task_terminal_mismatch_failed" (canonical `failed`, instance `error`) / "task_terminal_mismatch_cancelled" (canonical `cancelled`, instance `terminated")>, audit_sink=…, target_status=…, expect_status=…, verdict_guard=…)` (instance_lifecycle.py:2648-2652). The three new parameters are OPTIONAL with defaults that reproduce today's behavior (`TERMINATED`, no expectation, no guard). Inside the single `WriteGuardSession` transaction of `_terminate_instance_db_sync` (H10: status + job cancel + MQ delete + lock release + hierarchy cleanup in ONE txn; `audit_sink` runs inside it), apply the `fail_task` template (task/repository.py:4529-4556): re-read instance AND latest task inside the transaction → check `instance.status == expect_status` and `verdict_guard(task_row)` (still terminal, same verdict) → conditional `UPDATE instances SET status = :target … WHERE instance_id = :id AND status = :expect_status` → TRUST THE ROWCOUNT (`== 1` else rollback, return `False`). The lane records `refused:race` on `False` and re-classifies next tick. **Terminal-reason registration (cycle-4 leader ruling, B3):** `task_terminal_mismatch_failed` → `failed` and `task_terminal_mismatch_cancelled` → `cancelled` must be registered ADDITIVELY in the canonical `terminal_reason → status` table (`canonicalize_status` / `_STATUS_CANONICAL_MAP`) — ONE token cannot map to TWO canonical statuses, so the SINGLE-token form `task_terminal_mismatch` is **RETIRED** and must not be written anywhere. The explicit `target_status` is authoritative for the instance; the JobItem column carries the reason. **Cycle-4 additions (B4):** when `expect_status` / `verdict_guard` are supplied, Step 4b's `DELETE FROM task` is SKIPPED (the terminal task row IS the audit evidence and must survive the act) and `effective_target_status` is threaded into BOTH post-commit emits (the SSE `stream_status_change` and the instance lifecycle event — which otherwise hardcode `"terminated"`); `Manager.terminate_instance` forwards `target_status` / `expect_status` / `verdict_guard` to the lifecycle service.

- **NEVER re-dispatch** a class-4 row (pin: zero MQ / Task / JobItem rows created by the act).
- **Ledger:** `kind='terminalized'`, `classification='ZOMBIE_TERMINALIZE_TO_MATCH'`, `rule='gate1-verdict-map'`, `evidence={task_id, work_id, task_status, task_terminal_at, mq_rows, live_jobitem, live_children}`, plus the `InstanceOpsAudit` row (`action="husk_terminalize"`, `created_by_agent_id="husk-recovery"`, before/after snapshots) written through `audit_sink` in the same transaction.
- **Cascade note:** `terminate_instance` cascades to children; conjunct 4 guarantees the cascade is a no-op for class 4.

### D7.3 GATE 2 — silent root-internal failure (R9): mechanism fix, new Seam E (in-lane, small)

Today a ROOT task failure is silent end to end: the raise (task_processor.py:418-423) has no log; the worker's failure path calls `fail_task` + `_send_error_report` (manager.py:14337); the parent guard returns early for roots with only a DEBUG line (error_reporting.py:505-508); the observer's finalize is race-aborted when the JobItem mirror is already terminal (job_feedback_observer.py — raise at `:4460`; the write at `:4554` is never reached). The instance stays non-terminal and every sweep skips it.

| Fix | Site | Change | Pin |
|---|---|---|---|
| (i) root failure flips the instance | error_reporting.py:505-508 | Replace the no-else guard: when `parent_id` is empty, STILL run the instance half of `_send_error_report_db_sync` (status → ERROR, :207-208) and skip only the parent-scoped steps (report enqueue, parent counter/cache, hierarchy). Children unchanged | root failure → instance ERROR (RED at base); child failure → parent report byte-identical |
| (ii) id-bearing ERROR at the failure point | the worker's exception handler that calls `fail_task` + `_send_error_report` (callers of manager.py:14337) | ONE `logger.error` with `instance_id, task_id, work_id, message_id, error_type, exc_class` and a sha256 prefix of the error text — NEVER the text itself (exception messages can embed user content) | the record carries every id; an assertion that no formatted arg equals the error text / payload |
| (iii) anomaly row | same handler, ROOT-internal failures only (children already surface via the parent report) | `service = _anomaly_service(manager)`; `await service.accept_report(...)` — the house service the nest_report tool uses (daemon/tools/nest_report.py:54, :490): board sink + WARNING + counter. Content-free description (ids + error_type). Service absent → WARNING and continue (fail-open, never blocks the failure path) | anomaly row written (mock service); `None` service → no raise |

### D7.4 Torn writes (R10): spool-first + reconcile-on-read under a torn durable write

The stop path spends its budget on janitorial sweeps before durability (manager.py:17699-17727 is the sweep sequence the leader measured at 63/70 s); a SIGKILL mid-shutdown is therefore a realistic generator of TORN prefixes. NOT fixed in this lane (B-5, next release). The write sequence post-D1: **W1** spool INSERT (identity + `state='marked'` + payload, ONE statement) → **W2** spawn txn (instance row + intent stamp) → **W3** mapping upsert (separate, sync) → **W4** enqueue txn (MQ + Task + Event) → **W5** JobItem → **W6** spool `state='enqueued'`.

| Class | Prefix present | Verdict | Lane behavior |
|---|---|---|---|
| T0 | nothing | undetectable, harmless | — |
| T1 | W1 only (spool `marked`, no instance) | CLEAN (not torn) | re-drive: mapped live instance exists → `redispatch` from the spool; else `refused:no-instance` + surface |
| **T2** | W1+W2, **no mapping** (instance row present ∧ mapping missing) | **TORN** | **REFUSE + SURFACE** (`TORN_INSTANCE_WITHOUT_MAPPING`) — the reconstruction recipe (source_id, external_user_id from the spool/stamp key) is RENDERED for the operator, never executed |
| T3 | W1+W2+W3, no W4 (no evidence) | CLEAN — the designed case | `RECOVERABLE_REDISPATCHABLE` (D3) |
| T4 | W4 without W5 (Task+MQ, no JobItem) | not a husk (E fails) | owned by the eligible-pending / job-lock sweeps (existing lanes) |
| **T5** | spool row `marked` ∧ payload NULL / corrupt JSON | **TORN / corrupt** | **REFUSE + SURFACE** (`TORN_SPOOL_PAYLOAD`). W1 is a single INSERT with the payload, so this can only arise from corruption or a non-inbound writer |
| **T6** | intent stamp `inbound-message` present ∧ spool row missing | **TORN pair** | **REFUSE + SURFACE** (`TORN_STAMP_WITHOUT_SPOOL`). Not torn when the external id is `None` — the slash interaction mints `none-by-design` with no spool by design (adapter.py:1252) |
| T7 | stamp contradicts evidence (`none-by-design` but MQ rows exist) | not torn | evidence wins; classify by evidence; surface the contradiction once |

Rule: a torn pair is identified by the ABSENCE of a later write given the presence of an earlier one, evaluated only after the age floor. The lane never repairs a torn pair by guessing; every T-class is a ledger `kind='refused'` with the class code, counted separately so the observe phase trends the stop-path generator (B-5) before it is fixed.

### D7.5 Arming implications

- **Class 4 is the cheapest first action once armed:** no payload, no re-dispatch, a deterministic verdict from the task row, and the instance is already dead by its own task's verdict; the act is one conditional transition with an audit row. Re-sequence §D3.13: step 4 = `ACT_TERMINALIZE=1` (class 4 only); step 5 = `ACT_REDISPATCH` + `ACT_NUDGE`; step 6 = `ACT_NOTIFY`; step 7 = `ACT_RETIRE`. `ENSEMBLE_HUSK_RECOVERY_ACT_TERMINALIZE` joins the hierarchy at level 5 (default 0).
- The observe phase (step 2-3) reports the class-4 population explicitly; the 23 stranded-running candidates the leader measured at 02:59:49 (class_2 = 18) are the pool to compare against — class 4 is a NEW leg, so the first count is the baseline.
- Highest residual risk for class 4 is a `running` instance whose latest task is terminal but which is legitimately mid-transition (a new task about to be created, a watcher about to re-drive): covered by conjuncts 4-5 and by the in-transaction guard (a new live task ⇒ `verdict_guard` False ⇒ refuse).

### D7.6 Test pins for D7 (SHAPE fixtures only — synthetic uuids replicating the measured shape; the specimen 375b80f3 is never touched: no live id, no live DB) — **P1/P3 are updated by D7.9 (stamp-first ORDER; the mapping signal dropped; COMPLETED negatives) — the plan set's ACs govern**

| # | Pin | RED control |
|---|---|---|
| P1 | Gate 0: chat root → CONVERSATION; job_processor-shaped root (no source_type) → WORK; child with chat source_type → WORK; unknown source_type → WORK; WORK + `none-by-design` stamp → EXEMPT + contradiction TAGGED (SUPERSEDED by D7.9(2)(a) — the `HELD_USER_ORIGIN` refusal class is RETIRED; the governing pins are AC-C21(a) / M-C22c) | — |
| P2 | Class 4 detection: the shape (running, v2, zero checkpoints, task failed, zero MQ, a boot in between) → `ZOMBIE_TERMINALIZE_TO_MATCH`; the old boot pass surfaces it and mutates nothing | task still running → not class 4 |
| P3 | **SUPERSEDED by D7.9(3) — retained as history, never run (n-c, final fix pass):** Verdict map: failed → ERROR, cancelled → TERMINATED, ~~completed → COMPLETED (running only)~~; `idle`+completed → NOT a zombie. GOVERNING pins: AC-C23 / AC-C24 — failed → `error`, cancelled → `terminated`; COMPLETED is NEVER terminalized (root `SESSION_IDLE_BY_DESIGN`, child `COMPLETED_NOT_LANDED_CHILD`); since the final fix pass an `idle` ∧ `completed` row is not even returned by the detection leg (D7.12 §1) | — |
| P4 | Race safety: a new task inserted between classify and act → `refused:race`, instance unchanged; status changed → rowcount 0 → refuse | guard removed → RED |
| P5 | Never re-dispatch: the class-4 act creates zero MQ / Task / JobItem rows | — |
| P6 | Protected: chat-root / leader / marker → `refused:protected`, unchanged | — |
| P7 | `waiting_children`, live children, live watcher, pause marker → surface-only sub-classes | — |
| P8 | R9: root failure → ERROR (RED at base); child → parent report unchanged; log has all ids and no payload; anomaly row via `accept_report`; `None` service → WARNING only | guard restored → RED |
| P9 | Torn: T2/T5/T6 → refused + surfaced; T3 → redispatchable; slash mint (no spool, `none-by-design`) → not torn | — |

### D7.7 Routed under R11 (anchors leader-measured unless marked; NOT fixed here)

| # | Finding | Anchor |
|---|---|---|
| F14 | Boot `discard_on_startup` task/message split — the measured generator of 375b80f3 (Task survives, message wiped ⇒ guaranteed post-boot failure); WARNING wording says "wipe task rows" while the task survived | manager.py:1705 (wording verified) |
| F15 | Observer finalize `InvalidTransitionError` race — why non-root failures also stay unterminalized, race-dependently | job_feedback_observer.py — `_finalize_instance` def `:3145` → `_finalize_instance_db_sync` def `:3605`; raise `:4460`; terminal-status skip `:4520`; instance write `:4554` (cycle-3 anchor pass; the `:4308-4330` / `:4454-4458` / `:4502` cites were not re-verified and are replaced by the verified chain) |
| F16 | Claim-guard starvation of a PENDING task on a just-spawned running root (3 m 11 s) | task.repository `[GUARD] claim_pending_task returned None` |
| F17 | Pattern (f1) self-hold — the husk's own `running` row is the live member | — |
| F18 | Recency lie — `task.started_at` does not move `instances.last_activity_at` | — |
| F19 | stale_running_sweep leg 8 scopes out FAILED-only artifacts | — |
| F20 | `ens_system_log_search` line counter wrong | — |
| F21 | DEBUG httpcore lines dump response headers incl. a Cloudflare `__cf_bm` cookie | — |
| F22 | Stop path: janitorial sweep before durability, no `wait_for` in lifespan shutdown (B-5, next release) | manager.py:17699-17727 (sweep sequence verified) |
| F11 | Declared front-facing agent property (hardening for Gate 0) | — |
| F12 | **Boot-pass class-4 surfacing (cycle-4 leader ruling — ROUTED, NOT fixed here; owner: SEPARATE LANE / unassigned):** the boot pass (`auto_continue_boot_pass`) does NOT surface class 4 (a terminal task on a non-terminal instance) — `classify_stranded_running_instances` short-circuits at `task/repository.py:1697-1706` before any task read, so on a running daemon every class-4 zombie is invisible to it. **Lane-only detection covers it IN THIS LANE** (the lane's own cadence → ledger rows + the detector report). A boot-pass surfacing leg — and any migration of the old service (Emperor rule 2) — is a SEPARATE lane's work | task/repository.py:1697-1706 (short-circuit) · `auto_continue_boot_pass` |
| F13 | "No retry pending" leg so `idle` + FAILED/CANCELLED latest task can act | — |

### D7.8 Decisions — RULED / CLOSED (additions) — **items 8 (`completed` option) and 9 (`HELD_USER_ORIGIN` noise) are CLOSED by D7.9**

7. **Failed verdict target:** `error` (recommended — matches R9(i) and the child path) vs `failed`. — **RULED (cycle 3, R17): `error`.**
8. **Class-4 acting scope in v1:** `running` only (recommended) vs also `idle` + FAILED/CANCELLED (needs F13).
9. **API/UI-spawned held idles:** accept `HELD_USER_ORIGIN` observe-only noise until F11 lands (recommended) vs block arming on F11. — **CLOSED / RETIRED by D7.9(2)(a)** (the class no longer exists: the stamp decides; a WORK-kind contradiction is TAGGED, never a refusal).

### D7.9 — CYCLE-2 CORRECTION (live census 2026-11-28 05:03Z — binding; supersedes D7.1's secondary-confirmation rule, D7.1.4's exclusion wording, and D7.2's `completed → completed` verdict)

**Evidence:** `evidence.md` §5 (14 flagged ids; 12 of 14 Discord-root Ari mappings carry `message_id IS NULL` — the census fact behind (1) — the signal was DROPPED; 3 leader roots `running` with completed tasks — DB status `running`; classified `SESSION_IDLE_BY_DESIGN` (the census wording is a historical snapshot, the classification is the interpretation); 7 completed-latest children; parent `51239018` `waiting_children` ≥ 29 h on child `2f964ca3`).

**1. The mapping `discord.message_id IS NULL` signal is DROPPED entirely** — from the design and from every pin. It is the NORMAL state of these mappings (sessions predating any `/new` path and a live `waiting_children` session included), not a discriminator. (D7.1's "secondary confirmation", D3.8's third conjunct and T3's wording are superseded to that extent.)

**2. GATE 0 — ORDER OF EVALUATION (replaces D7.1's kind-first rule):**
- **(a) intent stamp PRESENT ⇒ the stamp DECIDES.** `none-by-design` ⇒ `BY_DESIGN_IDLE` (exempt — whatever the structural kind; a WORK-kind contradiction is TAGGED, never a refusal; `HELD_USER_ORIGIN` is RETIRED). `inbound-message` / `schedule-fire` / `spawn-brief` ⇒ a dispatch was expected ⇒ proceed to classification — **EVEN for a conversation root** (that is how a future lost Discord inbound is told apart from `/new`).
- **(b) intent stamp ABSENT (legacy rows) ⇒ the structural test** `_is_user_facing_root(parent_id, source_type)` ⇒ conversation ⇒ `BY_DESIGN_IDLE_INFERRED` (exempt, reported separately — 4ae353b5 lands here); else ⇒ work ⇒ proceed (`unknown` intent ⇒ observe-only).
- Both branches are pinned (Seam B AC-B10/B11/B13/B14; Seam C AC-C21; the SAME mutation M-B12 ≡ M-C22 inverts the order).

**3. GATE 1 — SCOPE (replaces D7.2's verdict-map row `completed → completed`):** act ONLY when the latest task is **FAILED or CANCELLED** ⇒ `ZOMBIE_TERMINALIZE_TO_MATCH` (armed only; race-safe; never re-dispatch; `failed → error`, `cancelled → terminated`). A **COMPLETED** latest task is NEVER terminalized in v1: ROOT ⇒ `SESSION_IDLE_BY_DESIGN` (a reusable session — not a defect, not counted); CHILD ⇒ `COMPLETED_NOT_LANDED_CHILD` (surface-only; the class reads the landing ladder's own legs — `dependency_watchers` PENDING / live children / own queue; routed F24). Pins: completed-latest ROOT ⇒ no mutation; completed-latest CHILD ⇒ no mutation; failed-latest ⇒ terminalize-to-match when armed, surface-only in observe (AC-C23, M-C24b).

**4. Routed from the census (Seam D §11):** F24 landing ladder · F25 dangling mappings (11 of 14) · F26 stale-running detector false positive on a heartbeating turn · I1 informational (the "row exists, carrier never minted" family has no genuine live member besides the subject). D7.8-8's `completed` option is closed by this correction.

---

## D7.10 — CYCLE-3 AMENDMENTS (binding; owner: Seam B, one commit B-3 — R13)

Addendum of record (2026-11-28, cycle 3). Supersedes D7.9 only where stated; nothing else is rewritten.

**1. D3.8's `BY_DESIGN_IDLE_INFERRED` definition is RESTATED** (`:175`): pre-stamp row = stamp ABSENT ∧ structural CONVERSATION (`_is_user_facing_root`, def `daemon/tools/instance.py:3483`). The round-1 mapping-age (≤ 2 s) and mapping-shape conjuncts are WITHDRAWN (D7.9(1)). The row carries the inline `SUPERSEDED by D7.9(2)(b)` marker.

**2. D7.1's secondary-confirmation rule is RETIRED** (`:479`, marker `RETIRED (D7.9(2)(a))`): the `HELD_USER_ORIGIN` refusal class does not exist; the stamp decides and a WORK-kind contradiction is TAGGED, never refused.

**3. Residue sweep.** Every remaining residue literal in the plan dir (`message_id IS NULL`, `interaction-shaped`, `slash-minted`, `HELD_USER_ORIGIN`) now sits on a line carrying an explicit marker (`SUPERSEDED` / `RETIRED` / `DROPPED` / `CLOSED` / `NOT a signal` / `no longer matters` / `WITHDRAWN`) or on an AC/leg line — pinned by **AC-B15** (grep scope: the WHOLE plan dir).

**4. `HELD_USER_ORIGIN` is retired everywhere in the design** — the sweep is CONTENT-BASED (every line carrying the literal must carry an explicit marker or be an AC/leg line — AC-B14 / AC-B15); the line numbers here are DESCRIPTIVE only, never the sweep's input (at HEAD 5cc5912f7: D7.1.4 ≈ `:497`–`:498`, D7.6 pin P1 ≈ `:567` — the pin ROW, NOT the `:565` table header —, D7.8-9 ≈ `:596`, D7.9(2)(a) ≈ `:605`; the RETIRED marker paragraph itself is `:479`) — the operative text is the stamp-first rule.

**5. Rulings closed.** Design §9 items 1–6 are RULED by R1–R6; D7.8-7 is RULED (`error`, R17); §10's questions are `§10-Q1` / `§10-Q2`; Seam E's are `E-Q1` / `E-Q2`.

**6. Anchor corrections (cycle-3 anchor pass — the api.py engine boot block).** `api.py` block `:4206-4323` (was `:4238-4304`); registration `:4256-4269` (was `:4256-4268`); pilot block `:4280-4304` (was `:4280-4296`); pilot `set_executor` `:4285-4288`; pilot log `:4300-4304`; wiring assertion `:4307-4312` (was `:4307-4311`); born-dead comment `:4289-4291` (was `:4284-4287`); `boot.py` `:188-243` (was `:187-241`); `execution.py` serial loop `:196-198` (was `:193-197`); restart-scoped note `:306-315` (was `:308-316`). Method + full table: `seam-c-d3-husk-recovery-lane.md` §13.

**7. F27 (routed, not fixed) and the cross-lane owner.** The resume path (`manager.py:17076-17085`) is a DEAD writer (`update_instance` is not defined on `InstanceRepository`) — routed to the liveness lane (R12). The `child_reports.py` report-mint path is owned by the liveness commission 57a9e9dd (R14, AC-C28a).

## D7.11 — CYCLE-5 AMENDMENTS (binding; approver iteration 002 — blockers A2-1 / A2-2 / A2-3 + notes N1–N11; owner: Seam B, the SAME markdown commit B-3)

Addendum of record (2026-11-28, cycle 5). Supersedes only where stated; the iteration-001 blockers (B1–B4) stay CLOSED at anchor level and were not reopened. Every anchor below was re-verified read-only at HEAD 5cc5912f7 in the worktree `/home/nea/ensemble-src-wt-husk-recovery` (never `/home/nea/ensemble-src`).

**1. A2-1 — boot-wiring TYPE defect (D3.3 amended).** `api.py:4261` (`for _spec in _observer_specs:` inside `_engine_registration_pass`, def `:4260-4262`) iterates a TUPLE (`build_observer_specs` → `return tuple(specs)`, `boot.py:243`); the cycle-4 plan text `_observer_specs + _native_specs` added a `list[JobSpec]` ⇒ `TypeError` in the registration pass = the daemon does not boot; the `:4307-4312` `assert_dependencies_resolvable` comprehension had the same mixing. RULED: ONE idiom at BOTH sites — `_all_specs = compose_boot_specs(_observer_specs, _native_specs)` (a TUPLE; lane-owned helper, D3.3 item 1). Pin AC-C15c + M-C38 + tester proof (15).

**2. A2-2 — class-4 act unreachable (D7.2 amended).** (i) Detection = ALL terminal-latest {completed, failed, cancelled} — the `{failed, cancelled}` filter is SUPERSEDED; (ii) the lane CLASSIFIER applies the act split (completed ⇒ observe-only: `SESSION_IDLE_BY_DESIGN` root / `COMPLETED_NOT_LANDED_CHILD` child with the three ladder legs; failed/cancelled ⇒ `ZOMBIE_TERMINALIZE_TO_MATCH`, armed only); (iii) the canonical tick carries an explicit `tick_class4()` step AFTER the never-dispatched candidates, in BOTH observe and act modes; (iv) M-C24b's completed leg is RED-CAPABLE (M-C24c / M-C24d / M-C24f); (v) ONE class-4 definition — non-terminal instance ∧ no live task ∧ LATEST task terminal — aligned across the Seam C taxonomy, AC-C23, tester proof 8, `evidence.md` §5, the runbook §12 and Seam C §3. Pins AC-C22c / AC-C22d; proof (16).

**3. A2-3 — ledger `kind` vocabulary (D3.11 amended).** `'terminalized'` ADDED to D3.11's enumeration (8 kinds). The residue sweep AC-B14 / AC-B15 is EXTENDED to the `kind` enumeration; NEW AC-B16 pins code-vocabulary == design enumeration (M-B16 / M-B17); proof (17).

**4. N1 — AC-C24b narrowed.** Step 4's `DELETE FROM message_queue WHERE instance_id = :iid` (`instance_lifecycle.py:5676-5679`; the code comment labels it "Step 4") still runs in the evidence-preserving mode (B4 skips ONLY Step 4b's `DELETE FROM task`, `:5700-5703`); it is safe ONLY via Gate-1 conjunct 3 (no live work). AC-C24b now asserts the `task` count EQUAL and ZERO rows created across the three tables; M-C24e pins the conjunct-3 coupling.

**5. N8 — PARTICIPATION vs RESIDENCY (D3.1 amended).** The module lives at `daemon/services/husk_recovery.py` and participates via registration + executor attachment; `engine/**` is HARD NO-HUNK (AC-C12).

**6. N9 — SUPERSEDED-IN-PART markers (D3.12 / D3.13 headings).** Both tables predate D7.5 (the class-4 act switch and the re-sequenced arming ladder); D7.5 is the record where they disagree.

**7. Anchor corrections (notes N3 / N4 / N5 / N6 / N7 / N11).** N3: the stamp-merge hop is `_spawn_instance_db_sync(..., dispatch_intent=…)` (def `instance_lifecycle.py:5753`; the `effective_metadata` merge at `:5821-5862` INSIDE its transaction) — AC-A1.11 / M-A1-i. N4: the `child_reports.py` twin writes the CONSTANT `InstanceStatus.IDLE.value` — AC-B4 is re-pinned on the constant (a `status == "idle"` string pin was vacuous). N5: `_STATUS_CANONICAL_MAP` spans `daemon/services/work_status.py:67-169` (dict opens `:67`, closes `:169`; `_TERMINAL_STATUSES` at `:194` is a different symbol) — every `:67-169` / `:67-92` cite corrected. N6: the stranded class strings (1a/1b/2/3, `StrandedClassification`) LIVE in `daemon/repositories/task/repository.py` (`classify_stranded_running_instances` def `:1646`); `auto_continue_boot_pass.py` only CONSUMES them — every "auto_continue_boot_pass classes" attribution corrected. N7: `InstanceManager.spawn_instance` is defined at `daemon/manager.py:12010`; the forward `return self._lifecycle_service.spawn_instance(` opens at `:12071` (`:12021` is the `room_join` line; `:12081` sits inside the forwarded argument list) — every cite corrected. N11: `CHAT_SOURCE_TYPES_FOR_ROOT` is the frozenset DEFINED at `daemon/tools/instance.py:3480` (`= frozenset(CHAT_SOURCE_TYPES)`); `daemon/repositories/instance/repository.py:1355` is the base `CHAT_SOURCE_TYPES` tuple — a DIFFERENT symbol; cites corrected.

## D7.12 — FINAL PLAN FIX PASS (binding; approver 003 — 1 blocker + 1 execution-critical note + notes n-a…n-d; leader rulings under TrueAuto; the LAST planning edit before implementation)

Addendum of record (2026-11-28, cycle 6). Supersedes only where stated; the iteration-001/002 blockers (B1–B4, A2-1…A2-3) and N1–N11 stay CLOSED and were NOT reopened. Plan-only pass (markdown; no code, no git writes, no live contact).

**1. Class-4 candidate source STARVED (D7.2 / D3.6 amended — Seam C C5b / §3 / §11.4 / §11.6 / AC-C22c / AC-C22d(e) / AC-C23; Seam D §12; tester proof 16).** `find_terminal_task_on_non_terminal_instances(limit)` is newest-first, cursor-less and was consumed at `limit=200`: `idle` is non-terminal and `idle` ∧ latest `completed` is the HEALTHY turn-end shape (D7.2 conjunct 2, `healthy_turn_end`), so every idle session with ≥ 1 completed turn outranked OLDER zombie rows; a healthy set > the cap ⇒ the zombies were NEVER returned, and the shared candidate cap compounded it (class-4 rows appended after steps 1+2). RULED (a): the SQL EXCLUDES `status == idle ∧ latest == completed`; KEPT: `running` ∧ `completed` (the census's 8 = the specimen + 7 children; the 3 leader roots are SESSION_IDLE_BY_DESIGN (by-design idle sessions, not defects) — the two observe-only classes), `idle` ∧ `failed`/`cancelled` (`ZOMBIE_IDLE_SUSPECTED`), `running` ∧ `failed`/`cancelled` (the specimen). (ii) step (3) `tick_class4()` gets its OWN cap `CLASS4_CAP_PER_TICK` — never the shared candidate cap. (iii) population-pressure pin AC-C22d(e): `limit`+1 healthy rows + ONE OLD zombie ⇒ the zombie is returned and classified through the REAL tick; M-C24g (healthy-shape revert) / M-C24h (shared-cap revert) ⇒ RED. (iv) `evidence.md` §5 records the measured shapes — all 8 census carriers are `running`; the healthy-idle population is UNMEASURED, and the exclusion is what makes the cap's reach independent of it. The exclusion is a DETECTION-scope rule ONLY — the classifier and the taxonomy are unchanged (it never changes a verdict). Stated residuals: newest-first is KEPT as ruled (a post-exclusion population > the cap still starves its oldest rows — ONE id-bearing truncation WARNING makes it visible); the predicate is status-only (an `idle` ∧ `completed` CHILD is excluded with the root — not a census pool member; F24 keeps its surfacing).

**2. Ledger act-row ORDERING (D3.6 / D3.9 / D3.10 amended — Seam C §3 / §5 / §11.3 / §11.5 / AC-C4 / AC-C25 / M-C7 / M-C39; Seam D §12; tester proof 8 + proof 18).** The cycle-5 §3 text claimed the act row BEFORE `perform` (`append(act_row(…key…))` → `if written: perform`) while §11.3 promised a retry after `refused:race`: the literal ordering burned the ONE-SHOT key on a refused / timed-out act (next tick `echo` ⇒ never retried) and left a `terminalized` row for an instance that was NOT terminalized. RULED: the act row is written INSIDE the act's transaction through the in-txn sink (`audit_sink` — the pattern `InstanceOpsAudit` already uses; C5c forwards it) — **the idempotency key is CONSUMED only by a COMMITTED act.** Pre-check `has_key` is a read (never the claim); the `UNIQUE(idempotency_key)` index is the in-txn claim; rollback (`refused:race`) / timeout (`refused:timeout` — outcome UNKNOWN, a late commit ⇒ next tick `echo`) leave NO act row ⇒ the row is re-classified and RETRIED next tick. AC-C25(a) asserts NO `terminalized` row on race / refusal (+ (e) timeout, (f) committed — the sink is the writer); the SAME rule binds every lane act (each act's in-txn sink attaches to that act's OWN write transaction). M-C7's budget pin is writable from REFUSED tries alone: an ATTEMPT is any non-`echo` try (a committed act row OR a `refused:race` / `refused:timeout` row) — 3 refused tries ⇒ the 4th is `refused:budget`.

**3. n-a — DB CHECK constraints (D3.8a NEW; D3.11 amended — Seam A §1 + cycle-2 note; Seam B AC-B16(b) / M-B18 / M-B19; tester proof 17).** AC-B16 named a `kind` CHECK that seam-a's migration row did not carry. RULED: the A-ledger create migration carries table-level CHECK constraints on BOTH `kind` (D3.11's 8) and `classification` (D3.8a's 18; `NULL` passes — the intake `loss` row carries none) — fail-closed at the DB. AC-B16(b) PARSES both CHECK sets from the migration SQL and asserts EQUALITY with the design enumerations of record (M-B18 / M-B19).

**4. n-b — `observed`-row dedup + lane-owned retention (D3.6 amended — Seam C §3 step (4), C1 / C6 / AC-C18 / AC-C31, M-C40 / M-C41; tester proof 18; Seam D §2).** One `observed` row per candidate per tick cost ≈ 57,600 rows/day at the cap. RULED: per-`(instance, classification)` dedup per `boot_id` — a row is written ONLY when the classification CHANGES or on first-seen per boot; the observe-mode `refused:act-switch` twin rides the SAME key (same per-tick volume), while `refused:race` / `refused:timeout` rows are ATTEMPTS and are never deduped; the lane prunes its OWN `observed` rows older than `OBSERVED_RETENTION_DAYS = 30` (batches of `OBSERVED_PRUNE_BATCH = 5000`, at most once per `OBSERVED_PRUNE_INTERVAL_S = 86400` and on the first tick after boot) and never an act / refusal / `loss` row. `counters()` and the digest are computed over the latest-observed-per-instance view and the tick's own candidates — the dedup never shrinks a reported population.

**5. n-c — residues.** D7.6 pin P3 carries a SUPERSEDED marker (D7.9(3)) — marked in place; D3.2 `metadata.acts` gains `"terminalize"` (the class-4 act switch, D7.5).

**6. n-d — `_get_manager` placeholder (D3.3 amended — Seam C C3 / AC-C15).** The plan names a PLACEHOLDER: the implementer defines the late-bound getter in the api.py boot block, mirroring `get_dependency_bus as _get_pilot_bus` (`api.py:4281-4283`); AC-C15 pins the call-time read (M-C15 — a wiring-time value capture REDs).
