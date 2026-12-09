# Job-lock reaper: holder-derived reclaim criterion (seam `job-lock-reaper-act`)

**Status:** implemented in the SHARED lock-reclaim code driven by the ALWAYS-ON
legacy sweep. The NEW holder-derived leg is REPORT-ONLY (gate defaults OFF).
Pre-existing terminality-only freeing is UNTOUCHED. No live change, no arming
flip, no daemon restart, no production DB contact.
**Branch:** `feature/job-lock-reaper-act` (base `e0f84087`; v1 = `4d867ee51`,
v2 = this rework)
**Date:** 2026-12-08 (re-targeted after the live-forensics redirect; REWORKED
the same day after the code-map's three DECIDED RULINGS)

---

## 0. What changed in v2 (the three DECIDED RULINGS)

| ruling | v1 | v2 (this tree) |
|---|---|---|
| **K-1 — TIER** | rides the legacy sweep (already correct) | UNCHANGED — no registration in `daemon/manager.py`, none in `daemon/services/maintenance.py`, no engine registration, no `SERVICES_*_USE_ENGINE` flag |
| **K-2 — LEVER** | a `ManagedKeySpec` (`job_lock_reclaim_enabled`) + a 26→27 registry census | **REMOVED.** The lever is a CONFIG knob (`services.job_lock_sweep_holder_derived_reclaim_enabled`, env `SERVICES_JOB_LOCK_SWEEP_HOLDER_DERIVED_RECLAIM_ENABLED`, bool, default `False`, RESTART-scoped). `tests/test_settings_resolution.py` is back at the base census (26) |
| **K-3 — ADDITIVE** | the new lane duplicated the terminality criterion | UNCHANGED in shape: the pre-existing terminality DELETE is EXACTLY as it was and stays ALWAYS-ON; only the NEW holder-derived leg ships report-only |

Plus the two REWORK items: **R1** — the liveness discriminator is the PORTED
Pattern-(h) zombie-close leg (v1's bespoke discriminator is gone);
**R2/R3** — the transaction is the `force_finalize_orphan` idiom
(dialect-branched, DELETE-only) with the C4 TOCTOU re-check.

## 1. THE TARGET — the always-on legacy sweep

The engine's `job-lock` registration (`daemon/services/engine/estate.py`,
`job_id="job-lock"`) is structurally UNARMABLE and is NOT the target:

| evidence | where (this tree) |
|---|---|
| the per-job flag is ENV-ONLY and COMPUTED, no literal, no managed key | `daemon/services/engine/boot.py` — `f"SERVICES_{row.service_tag.upper().replace('-','_')}_USE_ENGINE"` |
| `JobSpec` carries NO `execute_fn` ⇒ the executor is always `None` | `daemon/services/engine/spec.py` + `daemon/services/engine/execution.py` shadow gate |
| the managed-key registry is closed | `daemon/services/settings_service.py` — `UnknownManagedKeyError` |
| the legacy sweep IS always-on with NO kill switch | `daemon/api.py` — unconditional `JobLockSweepService(...)` + `.start()`; class docstring "ALWAYS ON (no env flag)" |

⇒ The criterion rides the ALWAYS-ON `JobLockSweepService` tick
(`job_lock_sweep.py::sweep_once` → `JobLockManager.cleanup_terminal_job_locks`
→ `LockRepository.clear_stale_job_locks`).

## 2. The criterion as it exists TODAY (verbatim)

`daemon/repositories/job_queue/lock_repository.py` (`clear_stale_job_locks`):

```python
        stmt = text(
            f"""
            DELETE FROM job_locks
            WHERE job_id NOT IN ({_ACTIVE_JOB_IDS_SUBQUERY})
            """
        )
        with self.engine.begin() as conn:
            result = conn.execute(stmt)
            return result.rowcount or 0
```

with:

```python
_ACTIVE_JOB_IDS_SUBQUERY = (
    "SELECT job_id FROM job_queue_items "
    f"WHERE admission_state IN {active_admission_states_sql()} "
    "  AND deleted_at IS NULL"
)
```

TERMINALITY-ONLY. It joins `job_queue_items` only — **`instances` is never
read**, there is no TTL/age predicate, and no holder-liveness leg.
`clear_terminal_job_locks` is `return self.clear_stale_job_locks()`.

## 3. The criterion as implemented in v2 (`daemon/services/job_lock_reclaim.py`)

ONE holder-liveness verdict (the ported (h) leg), consumed by two job legs.

### The holder verdict — the (h) PORT (R1)

`evaluate_mission_live(discount_instance_id=<holder>, bus_pending_count=0)`
(`daemon/services/mission_live_guard.py:373-383`) PLUS the (h)
instance-inflight probe (`SELECT 1 FROM task WHERE instance_id = :iid AND
status IN (:nt_pending, :nt_running, :nt_paused, :nt_processing)` — the same
NOT-EXISTS arm the (h) candidate SQL and `force_finalize_orphan`'s A2 in-txn
recheck use).

The tri-state, adopted from the (h) leg VERBATIM:

| guard verdict | ours | effect |
|---|---|---|
| `live=True` (incl. `live=True, error=True` — the UNKNOWN HOLD) | **ALIVE** | HOLD the lock |
| `live=False` + `error=True` (the guard failed open) | **INDETERMINATE** | KEEP the lock |
| `live=False` + `timed_out=True` (the zombie backstop fired) | **INDETERMINATE** | KEEP the lock |
| `live=False` clean | **PROVEN DEAD** | reclaim candidate |

`None` MUST mean KEEP. Every indeterminate path carries a NAMED token
(`holder_liveness_error`, `holder_liveness_timed_out`, `holder_state_missing`,
`holder_state_unreadable`, `inflight_probe_unreadable`, `bus_unavailable`,
`backing_task_missing`, `backing_task_not_terminal`, `job_owner_mismatch`, …).

**`Instance.status` is NEVER the liveness authority.** The zombie's own
non-terminal status is circular bookkeeping, not liveness — that is exactly why
the (h) leg DISCOUNTS the job's own instance. Without the discount the port
frees NOTHING. The holder's status is read ONLY as a CHANGE DETECTOR in the
reclaim transaction (§4).

**The (h) legs NOT ported, and why:**

* the (h) **age bound** — it protects a TERMINAL WRITE (finalizing a job whose
  task finished seconds ago kills the mission). A LOCK reclaim releases a slot
  whose backing task is already TERMINAL — the work is done, the worker has
  exited; only the DB finalize is pending. NAMED DIVERGENCE.
* the (h) **bus gate** IS ported (`bus_pending == 0`; an unavailable bus is a
  FAIL-SAFE SKIP).

### The invariant — NEVER free a lock whose holder is ALIVE

On BOTH legs. Asserted POSITIVELY (the row survives AND the report names the
exact HOLD token). The two house errors are not inherited: the port never
infers death from a status literal, and it never lets the holder's own
non-terminal status hold the tree forever.

### The job legs

**LEG 1 — TERMINAL JOB:** `admission_state ∈ {done, dead}`, or the JobItem row
is GONE, or `deleted_at IS NOT NULL` — plus a PROVEN-DEAD holder.

**LEG 2 — LIVE JOB + DEAD HOLDER (the wedge):** `admission_state ∈ {queued,
active}` + a PROVEN-DEAD holder + the (h) zombie predicate (the backing task
carries an ORGANIC terminal verdict) + the bus gate is quiet + the JobItem is
not owned by a DIFFERENT instance.

`terminal_reason` is never consulted (live rows carry `aborted`, not
`cancelled`).

## 4. Transaction + idempotency (R2/R3)

`LockRepository.reclaim_locks` — the `force_finalize_orphan` idiom
(`daemon/repositories/job_queue/repository.py:4623`):

* ONE `with self.engine.begin() as conn:` for the whole batch — all or none;
* raw `text()` statements, `rowcount` as the result — NEVER `DELETE …
  RETURNING` (the pysqlite driver leaves the cursor open and the commit then
  raises `sqlite3.OperationalError: cannot commit transaction - SQL statements
  in progress`);
* **DIALECT-BRANCHED** on `self.engine.dialect.name` — the holder-row read
  takes `FOR UPDATE` on PostgreSQL (the row cannot move under the
  transaction) and plain `SELECT` on SQLite (whose writers serialise on the
  database file);
* **DELETE-ONLY**: the transaction NEVER writes `job_queue_items.
  admission_state` and never writes `job_locks`. That is the CRUX condition;
* after each delete, an in-transaction `SELECT COUNT(*) … WHERE (project_id,
  queue_id, lock_slot)` must be 0 — `uq_job_locks_slot` is what
  `try_acquire_slot` / `start_job_atomic_with_lock` conflict on, so "no row"
  IS "the admission check can no longer conflict". A non-zero count RAISES
  `JobLockSlotNotReleased` and the transaction rolls back (fail-closed);
* **why a READ and not a probe INSERT:** the PROD-shape PG constraint trigger
  `trg_job_locks_active_guard` is `AFTER INSERT OR UPDATE` (deferred) and
  requires every `job_locks` row to have an `active` JobItem — a probe row for
  a LEG-1 candidate would abort the whole transaction at COMMIT on PostgreSQL
  while passing on SQLite.

**The C4 TOCTOU re-check (R3).** `send_message` revives a
COMPLETED/TERMINATED/ERROR/FAILED instance, so a holder can become ALIVE
inside the enumeration→delete window. Two layers:

1. **PHASE A (immediately before the write)** — the holder's liveness is
   RE-EVALUATED per candidate (the mission-live verdict + the (h)
   instance-inflight probe). A candidate that is no longer PROVEN DEAD is
   DROPPED with a named token. It runs OUTSIDE the transaction on purpose: the
   guard walks the tree over its OWN pooled connections, and running it inside
   the open write transaction would need a second connection while the
   transaction holds one (a `pool_size=1` engine would deadlock) and would
   open a reader against a write-locked SQLite database.
2. **PHASE B (inside the ONE transaction)** — three CHEAP SAME-CONNECTION
   guards (the `recheck_instance_inflight` idiom): the holder's
   instance-inflight probe; the live-descendant probe; and the holder-row
   CHANGE DETECTOR — the row's `updated_at` is compared with the
   enumeration-time snapshot (the revival path bumps `updated_at`, so a
   revived holder is caught). The transaction NEVER reads the holder's
   `status` — the snapshot is a stability check, not a liveness verdict.

Idempotent: the second pass sees `rowcount == 0` per target → `reclaimed == 0`.

## 5. Enablement surface for the new dry-run leg (K-2)

| item | value |
|---|---|
| the lever IS a dry-run flag: OFF = the new leg only enumerates + logs | — |
| **config knob** | `services.job_lock_sweep_holder_derived_reclaim_enabled` (`daemon/config.py::ServicesConfig`) |
| env var | `SERVICES_JOB_LOCK_SWEEP_HOLDER_DERIVED_RECLAIM_ENABLED` |
| type / default | `bool` / **`False`** (⇒ REPORT-ONLY) |
| where read | `daemon/api.py` — the job-lock sweep wiring, ONCE, at BOOT |
| restart semantics | RESTART-SCOPED (like `services.job_lock_sweep_interval_seconds`) |
| managed key | **NONE — deliberately.** A `ManagedKeySpec` here would be a DEAD OVERRIDE: the engine resolver never consults the settings service, so a registry entry alone would look writable and be inert. A managed-key surface is a SEPARATE lane needing BOTH the registry entry AND a re-point of the resolver at `daemon/api.py:4283` (the `EngineSwitchResolver(resolver=os.environ.get)` construction — the engine's kill-switch READ point; the class is imported at `daemon/api.py:4271`) |

**There is NO arming flip to perform in this cut.** Turning the new leg from
dry-run to destructive is a config/env flip + daemon restart — never a code
edit. Owner: the Emperor's ceremony. Nothing is armed here.

### The armed lane's RUNTIME shape (2026-12-09)

* **THE CADENCE.** While the holder-derived lane is ARMED it runs on EVERY
  sweep tick. While it is REPORT-ONLY it runs at most once every
  `DEFAULT_HOLDER_DERIVED_REPORT_ONLY_EVERY_N_TICKS` (= 10) ticks ⇒ every
  900 s at the default 90 s sweep interval; the FIRST tick after start always
  runs it. The lane walks the mission-live tree per distinct holder and logs
  a line per row, so running it on the always-on cadence taxed the LIVE
  daemon for a lane that frees NOTHING — while its report-only ENUMERATION
  must keep running, because it is this ceremony's measurement input (§10's
  ARMING PRECONDITION) and the §10 guard's own evidence. The throttle bounds
  the COST without destroying the MEASUREMENT. The terminality sweep stays
  unconditional and always-on.
* **THE STATUS-FREE FRESHNESS GUARD.** When the lane is ARMED, a candidate
  whose holder row was touched inside the guard's EFFECTIVE bound
  (`HOLDER_ROW_FRESHNESS_GUARD_SECONDS` = 120 s FLOOR, widened to the configured
  sweep interval — `max(120, interval)`, see §10.2) is REFUSED BY NAME
  (`holder_row_fresh`) — see §10.2. It has NO disabling knob; while the lane is
  report-only it is INERT and the candidate is still enumerated.

### ARMING-RUNBOOK PREREQUISITE (A5 — the forward hazard)

**THE HAZARD.** After a LEG-2 reclaim the JobItem is still `active` with **NO**
`job_locks` row; a later re-arm of that job to `admission_state='active'` is
REJECTED by the PROD-shape deferred constraint trigger
`trg_job_queue_items_active_lock_guard` ("admission_state=active requires a
job_locks row", `daemon/manager.py:10352-10353` (defs) / `:10356-10357` (trigger lines)). ⇒ **RECLAIMED WORK CAN NEVER
RETURN TO `active` THROUGH A DIRECT RE-ARM** — the JobItem is stuck: it still
reads `active`, it holds no lock, and the trigger refuses any UPDATE that puts
it back to `active`. LEG 1 has no such interaction (a terminal-job lock's
JobItem is already terminal).

**WHY IT IS A PREREQUISITE AND NOT A FOOTNOTE.** The reclaim is DELETE-ONLY by
design (§4 — the CRUX), so the lane never finalizes the JobItem and never
re-arms it. The consequence lands on whatever re-arms that job later: the
normal admission path (`try_acquire_slot` / `start_job_atomic_with_lock`)
re-acquires the slot and INSERTs the `job_locks` row in the SAME transaction,
so a job that goes back through `queued` → admission is fine; a job that is
re-armed straight to `active` is NOT.

**WHAT THE CEREMONY MUST OWN BEFORE ARMING.**

1. the PG pin must be GREEN on the ceremony's own PG lane —
   `tests/postgres/test_joblock_holder_derived_reclaim_pg.py`
   (`test_rearm_after_leg2_reclaim_is_rejected_by_the_active_lock_guard_pg`)
   pins the rejection;
2. the operator must know which re-arm path the deployment uses (the
   `rearm_with_lock` path INSERTs its `job_locks` row in the same transaction
   — see the CRUX's downstream note — so it is safe; a bare
   `admission_state='active'` UPDATE is not);
3. the runbook must carry the recovery: a JobItem stranded in this state is
   moved to `queued` (no trigger fires on `queued`) and re-admitted through the
   normal path, which re-acquires the slot and INSERTs the lock row.

**THE PG LANE IS DEFERRED IN THIS CUT** — `PG_TEST_PASSWORD` is unset here, so
the 4 PG nodes were NOT executed; the PG parity result quoted below is the
2026-12-08 tester lane's (4/4 on real PG 16.15), NOT this cut's.

### ARMING-RUNBOOK PREREQUISITE (the guard's bound vs the SWEEP INTERVAL)

**STATUS: RETIRED — CLOSED BY DERIVATION (2026-12-09).** The prerequisite
below ("verify `SERVICES_JOB_LOCK_SWEEP_INTERVAL_SECONDS ≤ 120` … and re-verify
on any later change to that knob") is **NO LONGER A PREREQUISITE**: the guard's
effective bound is now **DERIVED from the configured sweep interval** in code,
so the two numbers can no longer drift apart.

**THE DERIVED BOUND.** The guard's EFFECTIVE bound is
`max(HOLDER_ROW_FRESHNESS_GUARD_SECONDS, sweep_interval_seconds)` — the 120 s
**FLOOR** plus the configured interval — resolved **ONCE at construction**:
`JobLockReclaimEvaluator.__init__` takes `sweep_interval_seconds`, and
`daemon/api.py` passes `config.services.job_lock_sweep_interval_seconds` — the
**same config value** the sweep service ticks on (`daemon/api.py`, the
`JobLockSweepService(..., interval_seconds=job_lock_sweep_interval)` call). The
effective bound is exposed read-only as
`JobLockReclaimEvaluator.freshness_bound_seconds`.

**WHY THE DERIVATION CLOSES IT.**

* the bound now **MOVES WITH the interval**, so the soundness claim ("a holder
  revived between two ticks is ALWAYS caught by the next tick") holds for **ANY**
  configured interval — a revival at t=0 is at most `interval` old at the next
  tick, and the bound is at least the interval ⇒ FRESH ⇒ refused by name (the
  §10.1 hazard stays closed);
* the **FLOOR is never lowered** — a FAST interval (`< 120`) leaves the bound at
  120 s, so the guard's race window can never be narrowed (let alone disabled)
  by configuration. The constructor parameter can only **WIDEN** the window;
* ⇒ the invariant "never free a lock whose holder is ALIVE" no longer depends on
  an unrelated, unbounded dial. The knob (`job_lock_sweep_interval_seconds`,
  `ge=1`, no upper bound) may now be set to any value an operator wants without
  re-opening the hazard.

**WHAT THE CEREMONY MUST OWN BEFORE ARMING.** **Nothing** for this prerequisite:
the guard's bound is derived from the same config value the sweep runs on, so
the previous "verify ≤ 120 … re-verify on any later change to that knob"
obligation is **RETIRED** — "re-verify on any later change to that knob" is
**no longer needed**, because a later change to the knob moves the bound with
it. (The knob remains a boot-scoped, restart-scoped setting like any other
`SERVICES_*` value; changing it still requires the ordinary restart — but it no
longer requires a guard-specific re-verification.)

**THE HISTORICAL HAZARD (kept on purpose — CLOSED BY DERIVATION).** The
constraint as it stood before the derivation: the §10.2 STATUS-FREE FRESHNESS
GUARD's bound (`HOLDER_ROW_FRESHNESS_GUARD_SECONDS` = 120) **ASSUMED
`job_lock_sweep_interval_seconds ≤ 120`**. The shipped default is 90 ✓ — but the
field's ONLY constraint is `ge=1` (`daemon/config.py:2809-2811`): there was **no
upper bound** and **nothing in the code tied the two numbers together**.

* interval 90 s ⇒ a revival at t=0 is 0-90 s old at the next tick ⇒ FRESH ⇒
  **refused by name** (the §10.1 hazard stays closed);
* interval 300 s (`SERVICES_JOB_LOCK_SWEEP_INTERVAL_SECONDS=300`) ⇒ a revival at
  t=0 is up to 300 s old at the next tick ⇒ NOT fresh ⇒ **the guard passes** ⇒
  the §10.1 hazard **RE-OPENED** for that configuration: the armed lane could
  again free the lock of a holder that was revived before the enumeration.

The failure direction was the safe one — the guard then **under-refused** rather
than over-refused (it is monotone-safe; it never freed anything the criterion
would not have freed) — but it **stopped catching the race**, which is the whole
reason it shipped. ⇒ **CLOSED BY DERIVATION** (the bound now tracks the
interval), not by an operator discipline.

Cross-referenced from §10.2 (the guard's own section).

## 6. Critical note `91cd80d3` — how honoured

`91cd80d3` = "EngineConfig.enabled + engine-wide kill switch INERT in execution
path — documented mass-rollback lever is boot-scoped only; own lane before
JobLockSweep." Honoured by NOT moving job-lock execution ownership onto the
engine: this lane adds NO engine registration, NO `SERVICES_*_USE_ENGINE` flag,
and NO boot-scoped ownership conjunct. The criterion rides the always-on legacy
loop, whose liveness does not depend on any engine kill switch.

The disposition recovered from the tree (the note's VERBATIM BODY was not
readable — no critical-notes tool was available to this lane):

* `.agents/shared/planning/job-lock-reaper-act/criterion-and-arming.md:259-264`
  reproduces the note summary — "EngineConfig.enabled + engine-wide kill switch
  INERT in execution path — documented mass-rollback lever is boot-scoped only;
  own lane before JobLockSweep" (the `91cd80d3 = …` paragraph at the head of
  THIS section — the summary itself is :259-261 and the "how honoured"
  sentence that follows it runs to :264);
* `CHANGELOG.md:564` records "Kill-switch execution-path wiring (defect
  91cd80d3 CLOSED)" — the ladder is now read at tick time via the resolution
  ladder, closing the engine-core inertness defect;
* `.agents/shared/planning/engine-arc-phase1/phase2-pilot-recommendation.md:12`
  — "the ladder IS read on every dispatch as of the exec-wiring commit
  688042646; what stays boot-scoped is the pilot's per-module OWNERSHIP, not
  the ladder."

## 7. Collision plan

**No registration patch is owed and none is deferred.** The lane rides the
EXISTING `JobLockSweepService` tick, so `daemon/manager.py` and
`daemon/services/maintenance.py` (owned by the claim-gate lane at `e0f84087`)
are NOT touched — neither path appears in the branch diff. The only wiring
outside the lane's own modules is `daemon/api.py` (the config read) and
`daemon/config.py` (the knob) — neither is a collision file.

## 8. The two wedged rows — FALSIFIED

`a56fdd8d-016d-4672-bc14-1f8abf2615e8` and
`e50db700-30dc-4366-9742-9671ea4084dc` were RELEASED at
`2026-12-08T04:46:42-44Z`; both JobItems are `admission_state='done'`,
`terminal_reason='aborted'`, `deleted_at IS NULL`; both queues hold 0 lock rows.
The hypothesized `job-locks-not-released-on-cancel` defect did NOT manifest —
**FALSIFIED**, not a live defect. (Not freed by this lane; not absorbed into
this seam.)

## 9. Test registration (house doctrine)

A dir-glob is NOT a registration (`.agents/tester/PACKS.md:4`). The seam's
suites are registered by **adding them to the OWNING pack's FILE LIST** —
`test/packs/claim_guard_locks_unit_test.sh` (the pack row at
`.agents/tester/PACKS.md:4557`, whose scope cell names every file and the
MEASURED per-file node counts). The pack's three pre-existing files are
UNCHANGED. The v1 PACKS.md block (three rows for pack scripts that DO NOT
EXIST, plus a row pinning the managed-key registry census that v2 REVERTS)
was REMOVED as a loose end.

**THE REGISTERED FILE LIST (2026-12-09).** The owning pack's FILE LIST (the
pytest invocation AND the "Files covered" comment block — the explicit list IS
the registration) carries SEVEN files:

1. `tests/message_queue_redesign/test_task_repository.py` (74 — pre-existing)
2. `tests/job_queue/test_lock_repository.py` (36 — pre-existing)
3. `tests/job_queue/test_seam_invariants.py` (68 — pre-existing)
4. `tests/unit/job_queue/test_joblock_holder_derived_reclaim.py` (18 — the
   criterion's core: the legs, the transaction, idempotency, report-only,
   scoping, the write-seam re-checks)
5. `tests/unit/job_queue/test_joblock_holder_derived_reclaim_refusals.py`
   (21 — the fail-closed refusal vocabulary; SPLIT out of file 4 on
   2026-12-09 because the 37-node file ran 108.48 s against the house's
   120 s per-file cap — the two halves now measure 35.44 s / 34.54 s)
6. `tests/unit/job_queue/test_joblock_reaper_gate_behaviours.py` (6 — the
   gate-behaviour gap-fills, incl. the GATE 8 report-only cadence-throttle
   pins)
7. `tests/unit/job_queue/test_joblock_reaper_residual_revived_before_enumeration.py`
   (10 — the §10 residual and its closure)

⇒ the pack's MEASURED total is **233 nodes** (per-file counts DERIVED by
`--collect-only -q`, not copied from any prior receipt).

**THE POSTGRESQL PARITY LANE IS NAMED, NOT EXECUTED BY THIS PACK.**
`tests/postgres/test_joblock_holder_derived_reclaim_pg.py` (4 nodes) is a
PG-dialect leg: it is a repo-layer SQLite pack and must not run it. It is
registered by its OWN PACKS.md row (the house precedent for a PG leg without
a pack script — `source_gc_lock_interleave_pg`), with the exact inline
invocation and the PG-credential requirement. **No PG credential is available
in this lane, so no PASS is claimed for it** — the 4 nodes must be re-run on
real PG (this cycle changed that file's holder stamp for the §10 guard).

## 10. The §10 RESIDUAL — a holder revived BEFORE the enumeration (PRE-GUARD
##     hazard record) — and the STATUS-FREE FRESHNESS GUARD that CLOSES it

**STATUS: the residual is CLOSED when the lane is ARMED.** The guard that
closes it SHIPPED in the 2026-12-09 bounded fix cycle (it used to be "a
CEREMONY OPTION, not a shipped change"). This section keeps BOTH: the
PRE-GUARD hazard record (what the armed lane used to do) and the shipped
guard (what it does now).

### 10.1 THE PRE-GUARD HAZARD (the historical record — kept on purpose)

**THE RESIDUAL.** A holder that was REVIVED **before** the enumeration — its
`instances` row already reads a NON-TERMINAL status and its `updated_at`
snapshot is already POST-revival — with **no live task row** and **no live
descendant**, was still judged **PROVEN DEAD** by this criterion and was still
enumerated as a reclaim candidate.

**MECHANISM (three steps, each verified in the tree):**

1. the `discount_instance_id` conjunct removes the holder's OWN non-terminal
   status from `any_non_terminal` (`daemon/services/mission_live_guard.py`
   :998-1006) — BY DESIGN (§3: the zombie's own status is circular
   bookkeeping, not liveness);
2. with no other live leg, the tree is ALL-TERMINAL as far as the walk is
   concerned, so the C1 ALL-TERMINAL branch returns `live=False` **clean**
   immediately and NEVER consults the witness anchor
   (`mission_live_guard.py` :1074-1094);
3. the in-transaction `updated_at` CHANGE DETECTOR (§4, PHASE B guard 1) is
   **blind** here: the snapshot was taken AFTER the revival, so the
   enumeration-time value and the transaction-time value AGREE — the row did
   not MOVE inside the enumeration→delete window, it moved BEFORE it.

**THE PRE-GUARD ARMED OUTCOME (the hazard this section used to accept).**
With the destructive flag ON, the lane DELETED the residual's lock row — the
armed lane freed the lock of a holder whose `instances` row read `RUNNING`.
The pin that recorded it asserted, in substance:

* the residual candidate IS in SET B (`len(report.set_b) == 1`, its
  `instance_id` is the revived holder, its `leg` is `dead_holder`, its
  `death_reason` is `proven_dead`);
* `report.reclaimed == 1` and `report.reclaimed_lock_ids == [lock_id]` — the
  lock row of a RUNNING-status holder was GONE;
* the JobItem's `admission_state` was untouched (`active` — the transaction
  is DELETE-ONLY, so the worst case was "a slightly-early slot release", not
  corruption).

**WHY THAT WAS ACCEPTABLE FOR THE REPORT-ONLY FIRST RELEASE (the historical
ruling).**

* **Nothing was freed.** In report-only the lane enumerates and LOGS; a false
  candidate is precisely what report-only exists to MEASURE. The residual was
  an observable, countable false-positive rate — not a mutation.
* **LEG-1 exposure was DUPLICATED by the pre-existing always-on legacy
  sweep.** The legacy terminality sweep frees a terminal-job lock REGARDLESS
  of the holder's liveness — it joins `job_queue_items` ONLY and never reads
  `instances` (`LockRepository.clear_stale_job_locks`,
  `daemon/repositories/job_queue/lock_repository.py:307-342`) — and it is
  ALWAYS-ON by project-owner hard policy (RULING K-3). A revived holder
  holding a terminal-job lock was therefore ALREADY exposed by the shipped
  path.
* **LEG-2 exposure was narrow.** LEG 2 additionally requires the backing task
  to carry an ORGANIC TERMINAL verdict and the bus to be quiet.

**THE RESIDUAL WAS AN ARMING BLOCKER, NOT A SHIPPED DEFECT** — it freed
nothing while the lane was report-only. Leaving its closure to a future
ceremony, though, invited it being forgotten ⇒ it is now SHIPPED (10.2).

### 10.2 THE SHIPPED CLOSURE — the STATUS-FREE FRESHNESS GUARD

**THE GUARD** (`daemon/services/job_lock_reclaim.py` — the 120 s FLOOR
`HOLDER_ROW_FRESHNESS_GUARD_SECONDS = 120` plus the **DERIVED EFFECTIVE BOUND**
`max(HOLDER_ROW_FRESHNESS_GUARD_SECONDS, sweep_interval_seconds)`, resolved once
at construction and exposed read-only as
`JobLockReclaimEvaluator.freshness_bound_seconds`): a candidate whose HOLDER ROW
was touched inside the guard's **effective** bound is REFUSED BY NAME
(`REFUSAL_HOLDER_ROW_FRESH` = `holder_row_fresh`) instead of being reclaimed.
A revival bumps `updated_at`, so a holder revived inside the window is FRESH
— and its liveness CANNOT be established. A NULL/unparseable stamp is
refused by the sibling token `REFUSAL_HOLDER_ROW_TIMESTAMP_UNREADABLE`
(`holder_row_timestamp_unreadable`) — freshness that cannot be established is
never assumed.

* **STATUS-FREE** — it reads a TIMESTAMP, never `Instance.status`. Reading
  the status as a liveness authority would re-introduce the (h) circularity
  and would free NOTHING (§3). The guard can only UNDER-reclaim (refuse a
  candidate the criterion would have freed), never over-reclaim.
* **PLACEMENT** — ONE check immediately AFTER the liveness verdict resolves to
  PROVEN DEAD and BEFORE the LEG 1 / LEG 2 split, so it covers BOTH legs (the
  seam's invariant — "never free a lock whose holder is ALIVE" — is stated
  for both). The ALIVE / INDETERMINATE early-returns keep their own tokens.
* **ARMED-ONLY, AND INERT WHILE REPORT-ONLY** — while the lane is report-only
  the candidate is still ENUMERATED (the report-only soak measures the
  false-positive rate through `holder_status`), so the guard changes NOTHING
  in the measurement path. When the lane is armed the guard is ON, and there
  is **NO knob that disables or narrows it** (no config field, no env var,
  and no constructor parameter that can disable or narrow the guard; the
  one bound-affecting constructor parameter, `sweep_interval_seconds`,
  can only WIDEN the bound — effective bound `max(120, interval) >= 120`,
  so the 120 s floor always holds — pinned by
  `test_freshness_guard_is_default_on_and_has_no_disable_surface`).
* **120 s IS DELIBERATE — IT IS THE FLOOR, NOT THE WHOLE BOUND** — it MUST
  exceed the sweep's 90 s interval, so a holder revived BETWEEN two ticks is
  ALWAYS caught by the next tick. It is a RACE-WINDOW bound, NOT a retention
  policy (it never reads a lock's age).
  **THE "ALWAYS" IS NOW UNCONDITIONAL:** the guard's EFFECTIVE bound is
  **DERIVED from the configured sweep interval** —
  `max(HOLDER_ROW_FRESHNESS_GUARD_SECONDS, sweep_interval_seconds)`, resolved
  once at construction, with the SAME config value the sweep service ticks on
  (`config.services.job_lock_sweep_interval_seconds`). The bound therefore
  **MOVES WITH the interval**: a revival landing between two ticks is at most
  `interval` old at the next tick, and the effective bound is at least the
  interval ⇒ the row is FRESH ⇒ refused by name ⇒ the §10.1 hazard cannot
  re-open, for ANY configured interval. And because the 120 s floor is never
  lowered, a FAST interval cannot narrow the window either (the bound can only
  WIDEN). ⇒ **the earlier caveat — "the bound assumes
  `job_lock_sweep_interval_seconds ≤ 120` … the field's only constraint is
  `ge=1` and nothing in the code couples the two numbers" — is NO LONGER TRUE:
  the two numbers ARE coupled in code now.**
  **⇒ see §5's ARMING-RUNBOOK PREREQUISITE, whose operator obligation
  ("verify the interval ≤ 120" and "re-verify it on any later change to that
  knob") is RETIRED — the bound moves with the knob, so no re-verification is
  needed.** (The bound is pinned by
  `test_freshness_guard_bound_is_derived_from_the_sweep_interval` and
  `test_freshness_guard_keeps_the_120s_floor_with_a_fast_interval`.)
* **THE REVIVAL ANCHOR** (re-derived against this tree): the revival write is
  `daemon/services/instance_messaging.py:2975`
  (`instance.status = InstanceStatus.RUNNING.value`; the terminal-revival
  detection is :2965-2970), and the `updated_at` bump is the ORM
  `before_update` listener (`daemon/repositories/instance/models.py:199-203`).

**WHAT IS NOW CLOSED:** the pre-enumeration-revival race — the exact shape
this section used to accept. The armed lane no longer frees the lock of a
holder that was revived (and is therefore ALIVE) before the enumeration.

**WHAT REMAINS (the irreducible status-free limit):** a holder revived
OUTSIDE the guard's window and idle since is still judged PROVEN DEAD and can
still be reclaimed. Status-free liveness cannot close that without reading
`Instance.status` as an authority — the (h) circularity the ruling forbids.
The remaining exposure is the (h) instance-inflight probe's job (a revived
holder that has already claimed its new turn's task row is caught by it), and
it is the arming ceremony's residual risk to weigh.

**THE ARMING PRECONDITION (unchanged).** Before ANY arming, measure the
real-world incidence of a NON-TERMINAL `holder_status` among the SET A / SET B
candidates during the report-only soak. The candidate log line carries it
(`daemon/services/job_lock_sweep.py` — `holder_status=%s` on every enumerated
candidate). A non-zero count is the residual's shape occurring; a zero count
means it does not occur in this deployment's population. That number is an
INPUT to the arming gate, not an afterthought — and the guard does not
disturb the measurement (it is inert while report-only).

**PG PARITY SUITE — NOT RUN IN THIS LANE.** The PostgreSQL parity suite
(`tests/postgres/test_joblock_holder_derived_reclaim_pg.py`, **4 nodes**) was
NOT executed here: `PG_TEST_PASSWORD` is UNSET in this lane's environment, so
the suite cannot reach a PostgreSQL instance. It is **DEFERRED to the
tester's PG lane** (and the 2026-12-09 cycle changed that file's holder
stamp — the guard needs a holder row OLDER than 120 s — so the 4 nodes MUST
be re-run on real PG). The SQLite results in this lane (the unit suite + the
registered pack) do NOT exercise the PROD-shape deferred constraint triggers
(`trg_job_locks_active_guard`, `trg_job_queue_items_active_lock_guard`) —
the PG suite is the only thing that does.
