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
| managed key | **NONE — deliberately.** A `ManagedKeySpec` here would be a DEAD OVERRIDE: the engine resolver never consults the settings service, so a registry entry alone would look writable and be inert. A managed-key surface is a SEPARATE lane needing BOTH the registry entry AND a re-point of the resolver at `daemon/api.py:4261` |

**There is NO arming flip to perform in this cut.** Turning the new leg from
dry-run to destructive is a config/env flip + daemon restart — never a code
edit. Owner: the Emperor's ceremony. Nothing is armed here.

### Blocking prerequisite for that ceremony (PG only)

After a LEG-2 reclaim the JobItem is still `active` with no `job_locks` row; a
later re-arm of that job to `admission_state='active'` is REJECTED by
`trg_job_queue_items_active_lock_guard` ("admission_state=active requires a
job_locks row"). Pinned in
`tests/postgres/test_joblock_holder_derived_reclaim_pg.py`
(`test_rearm_after_leg2_reclaim_is_rejected_by_the_active_lock_guard_pg`).
LEG 1 has no such interaction.

## 6. Critical note `91cd80d3` — how honoured

`91cd80d3` = "EngineConfig.enabled + engine-wide kill switch INERT in execution
path — documented mass-rollback lever is boot-scoped only; own lane before
JobLockSweep." Honoured by NOT moving job-lock execution ownership onto the
engine: this lane adds NO engine registration, NO `SERVICES_*_USE_ENGINE` flag,
and NO boot-scoped ownership conjunct. The criterion rides the always-on legacy
loop, whose liveness does not depend on any engine kill switch.

The disposition recovered from the tree (the note's VERBATIM BODY was not
readable — no critical-notes tool was available to this lane):

* `.agents/shared/planning/job-lock-reaper-act/criterion-and-arming.md:168-177`
  reproduces the note summary — "EngineConfig.enabled + engine-wide kill switch
  INERT in execution path — documented mass-rollback lever is boot-scoped only;
  own lane before JobLockSweep";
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

A dir-glob is NOT a registration (`.agents/tester/PACKS.md:4`). The new suite
`tests/unit/job_queue/test_joblock_holder_derived_reclaim.py` is registered by
**adding it to the OWNING pack's FILE LIST** —
`test/packs/claim_guard_locks_unit_test.sh` (the pack row at
`.agents/tester/PACKS.md:4557`, whose scope cell now names the new file).
The pack's three pre-existing files are UNCHANGED. The v1 PACKS.md block
(three rows for pack scripts that DO NOT EXIST, plus a row pinning the
managed-key registry census that v2 REVERTS) was REMOVED as a loose end.

## 10. NAMED RESIDUAL — a holder revived BEFORE the enumeration (acceptable for report-only)

**THE RESIDUAL.** A holder that was REVIVED **before** the enumeration — its
`instances` row already reads a NON-TERMINAL status and its `updated_at`
snapshot is already POST-revival — with **no live task row** and **no live
descendant**, is still judged **PROVEN DEAD** by this criterion and is still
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

**WHY IT IS ACCEPTABLE FOR THE REPORT-ONLY FIRST RELEASE.**

* **Nothing is freed.** In report-only the lane enumerates and LOGS; a false
  candidate is precisely what report-only exists to MEASURE. The residual is
  an observable, countable false-positive rate — not a mutation.
* **LEG-1 exposure is DUPLICATED by the pre-existing always-on legacy
  sweep.** The legacy terminality sweep frees a terminal-job lock REGARDLESS
  of the holder's liveness — it joins `job_queue_items` ONLY and never reads
  `instances` (`LockRepository.clear_stale_job_locks`,
  `daemon/repositories/job_queue/lock_repository.py:307-342`) — and it is
  ALWAYS-ON by project-owner hard policy (RULING K-3). The behaviour is
  pinned by `test_the_pre_existing_terminality_sweep_is_unchanged`. A revived
  holder holding a terminal-job lock is therefore ALREADY exposed by the
  shipped path; this lane adds NO NEW exposure on LEG 1.
* **LEG-2 exposure is narrow.** LEG 2 additionally requires the backing task
  to carry an ORGANIC TERMINAL verdict and the bus to be quiet. The lock
  therefore belongs to FINISHED work — the task is done and its worker has
  exited — and the revived holder's NEW turn acquires FRESH locks through the
  normal admission path (`try_acquire_slot` / `start_job_atomic_with_lock`).
* **Worst case = a slightly-early slot release, NOT corruption.** The
  transaction is DELETE-ONLY on `job_locks` (§4): it never writes
  `job_queue_items.admission_state`, never writes `job_locks`, and never
  finalizes a JobItem. A slot the revived holder later wants is re-acquired or
  refused by the UNIQUE constraint exactly as with any other concurrent
  admission.

**WHY IT CANNOT BE CLOSED IN-SEAM.** Closing it would require reading
`Instance.status` as a LIVENESS AUTHORITY — which the ruling forbids and
which the port deliberately does NOT do: the zombie's own non-terminal status
is circular bookkeeping, not liveness (`mission_live_guard.py` :451-458; §3,
"The holder's status is read ONLY as a CHANGE DETECTOR"). Any in-seam fix
that reads the status as liveness would re-introduce the (h) leg's own
circularity and would free NOTHING — the discount is the port's whole reason
for being non-vacuous.

**THE STATUS-FREE MITIGATION, IF THE CEREMONY WANTS ONE.** Refuse candidates
whose holder-row `updated_at` is FRESHER than a small bound — a revival bumps
`updated_at` to now, so a post-revival holder is caught by an AGE guard rather
than by its status. That is an `updated_at`-FRESHNESS RACE GUARD in the shape
of the house's existing `strand_past_race_guard` predicate
(`daemon/services/mission_live_guard.py:348-370` — the same "too-fresh ⇒ do
not act" idiom the read-side liveness exclusion and the write-side strand
healer already share). **This is NOT a lock-age discriminator:** `acquired_at`
is NEVER read by this lane, and a lock's age says nothing about its holder's
liveness. The bound must be SMALL (seconds), not the long
`ORPHAN_MIN_AGE_SECONDS` scale — the guard closes a race window, it is not a
retention policy. **Status-free**: it reads a TIMESTAMP, never
`Instance.status`, so it does not breach the ruling. It is a CEREMONY OPTION,
not a shipped change — this cut ships the criterion UNCHANGED.

**ARMING PRECONDITION.** Before ANY arming, measure the real-world incidence
of a NON-TERMINAL `holder_status` among the SET A / SET B candidates during
the report-only soak. The candidate log line already carries it
(`daemon/services/job_lock_sweep.py:307-322` — `holder_status=%s` on every
enumerated candidate). A non-zero count is the residual firing; a zero count
means the shape does not occur in this deployment's population. That number is
an INPUT to the arming gate, not an afterthought.

**PG PARITY SUITE — NOT RUN IN THIS LANE.** The PostgreSQL parity suite
(`tests/postgres/test_joblock_holder_derived_reclaim_pg.py`, **4 nodes**) was
NOT executed here: `PG_TEST_PASSWORD` is UNSET in this lane's environment, so
the suite cannot reach a PostgreSQL instance. It is **DEFERRED to the tester's
PG lane**. The SQLite results in this lane (the unit suite + the registered
pack) do NOT exercise the PROD-shape deferred constraint triggers
(`trg_job_locks_active_guard`, `trg_job_queue_items_active_lock_guard`) —
the PG suite is the only thing that does.
