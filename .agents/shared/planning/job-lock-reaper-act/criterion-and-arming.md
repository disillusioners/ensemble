# Job-lock reaper: holder-derived reclaim criterion (seam `job-lock-reaper-act`)

**Status:** implemented in the SHARED lock-reclaim code driven by the ALWAYS-ON
legacy sweep. The NEW holder-derived leg is REPORT-ONLY (gate defaults OFF).
Pre-existing terminality-only freeing is UNTOUCHED. No live change, no arming
flip, no daemon restart, no production DB contact.
**Branch:** `feature/job-lock-reaper-act` (base `e0f84087`)
**Date:** 2026-12-08 (re-targeted after the live-forensics redirect)

---

## 1. THE TARGET MOVED — engine observer → the always-on legacy sweep

**Before:** the brief pointed at the engine's `job-lock` registration
(`daemon/services/engine/estate.py`, `job_id="job-lock"`) and its
`SKIPPED_SHADOW` telemetry.

**Now:** that registration is structurally UNARMABLE and is not the target:

| evidence | where (this tree) |
|---|---|
| the per-job flag is ENV-ONLY and COMPUTED, no literal, no managed key | `daemon/services/engine/boot.py` — `f"SERVICES_{row.service_tag.upper().replace('-','_')}_USE_ENGINE"`; `grep -rn "SERVICES_JOB_LOCK" daemon/` → no literal |
| `JobSpec` carries NO `execute_fn` ⇒ the executor is always `None` | `daemon/services/engine/spec.py` (`JobSpec` field list) + `daemon/services/engine/execution.py` shadow gate |
| the managed-key registry cannot accept a `services.*` / unknown key | `daemon/services/settings_service.py` — `UnknownManagedKeyError`, closed registry |
| only **orphan-watcher** is dual-path; `engine_owns_execution` is consulted at two sites, neither is job-lock | `daemon/api.py` (`engine_owns_execution(...)` ×2), `_DUAL_PATH_SPEC_META` in `daemon/services/engine/boot.py` |
| the legacy sweep IS always-on with NO kill switch | `daemon/api.py` — unconditional `JobLockSweepService(...)` + `.start()`; class docstring "ALWAYS ON (no env flag)" |

Therefore the criterion lives in the shared lock-reclaim code and rides the
ALWAYS-ON `JobLockSweepService` tick, on the same population the engine observer
only shadows.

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
read**, there is no TTL/age predicate, and no holder-liveness leg. `clear_terminal_job_locks`
is `return self.clear_stale_job_locks()`.

## 3. The criterion as proposed (`daemon/services/job_lock_reclaim.py`)

ONE holder-death verdict, consumed by two job legs.

### The holder verdict

**DEAD-1 — terminal status (one sample).** `instances.status ∈`
`daemon.constants.TERMINAL_INSTANCE_STATUSES` (`completed` / `terminated` /
`error` / `failed`).

**DEAD-2 — FROZEN, proven by TWO-SAMPLE EVIDENCE (never by age).** The holder's
status is `running` / `idle` / `queued` AND all three legs hold:

1. **zero checkpoint writes** — the holder thread (`thread_id == instance_id`,
   `daemon/graph.py` `_thread_config`) has an UNCHANGED
   `(COUNT(*), MAX(checkpoint_id))` over `checkpoint_ns = ''` between two
   consecutive sweep samples. ONE sample never clears
   (`progress_witness_pending`).
2. **zero live descendants** — no `instances` row with `parent_id == holder`
   in a non-terminal status.
3. **no worker claimed** — the JobItem's backing `task` row
   (`task.work_id == job_id`) exists and has `worker_id IS NULL` with a
   non-`running`/non-`paused` status.

`acquired_at` is NEVER read. A two-sample DELTA is not an age threshold: the
measured false-fire class (168× healthy PENDING tasks under pool saturation) is
not a lock-holding population, and a live holder mid-LLM-call is protected by
leg 3 (its task carries a worker) and by any progress on leg 1.

### The invariant — NEVER free a lock whose holder is ALIVE

`paused` (suspended-but-occupying) and `waiting_children` are ALIVE
unconditionally; `running` / `idle` / `queued` are ALIVE with any witnessed
liveness (a claim, a live descendant, or ANY checkpoint progress).

The two house errors this deliberately does NOT inherit:
`ALIVE_INSTANCE_STATUSES` alone would treat a frozen `running` holder as alive
forever (never frees the wedge — DEAD-2 exists to fix that);
`_LIVE_INSTANCE_NOT_EXISTS_GUARD` (`daemon/repositories/task/repository.py`,
the `status IN (waiting_children, paused, running)` arm) treats `idle` /
`queued` holders as DEAD (would free LIVE work — `idle`/`queued` go through
DEAD-2's three legs here, never a status shortcut). That guard is untouched.

### The job legs

**LEG 1 — TERMINAL JOB:** `admission_state ∈ {done, dead}`, or the JobItem row
is GONE, or `deleted_at IS NOT NULL` — plus a DEAD holder verdict.

**LEG 2 — LIVE JOB + DEAD HOLDER (the wedge):** `admission_state ∈ {queued,
active}` + a DEAD holder verdict + the JobItem is not owned by a DIFFERENT
instance (`job_owner_mismatch` refuses).

`terminal_reason` is never consulted (live rows carry `aborted`, not
`cancelled`).

## 4. Transaction + idempotency

`LockRepository.reclaim_locks`:

* ONE `with self.engine.begin() as conn:` for the whole batch — all or none;
* `DELETE FROM job_locks WHERE lock_id = :lock_id AND job_id = :job_id` per
  target (`lock_id` is minted per acquisition, so a re-acquired row can never
  be hit by a stale enumeration);
* after each delete, an in-transaction `SELECT COUNT(*) … WHERE (project_id,
  queue_id, lock_slot)` must be 0 — `uq_job_locks_slot` is what
  `try_acquire_slot` conflicts on, so "no row" IS "the admission check can no
  longer conflict". A non-zero count RAISES `JobLockSlotNotReleased` and the
  transaction rolls back (fail-closed).
* **why a READ and not a probe INSERT:** the PROD-shape PG constraint trigger
  `trg_job_locks_active_guard` is `AFTER INSERT OR UPDATE` (deferred) and
  requires every `job_locks` row to have an `active` JobItem — a probe row for
  a LEG-1 candidate would abort the whole transaction at COMMIT on PostgreSQL
  while passing on SQLite. The read proves the same property dialect-neutrally.
  (The trigger NEVER fires on DELETE, so the reclaim's DELETEs are
  unobstructed — confirmed against the trigger DDL.)

Idempotent: the second pass sees `rowcount == 0` per target → `reclaimed == 0`,
and `evaluate()` re-enumerates nothing.

## 5. Enablement surface for the new dry-run leg

| item | value |
|---|---|
| **the lever IS a dry-run flag**: OFF = the new leg only enumerates + logs | — |
| managed key | `job_lock_reclaim_enabled` (`daemon/services/settings_service.py`) |
| env var | `JOB_LOCK_RECLAIM_ENABLED` |
| type / default | `bool` / **`False`** |
| config_path | `None` (DB/ENV-only — no backing `Config` field) |
| `requires_restart` | `True` — resolved ONCE at BOOT (`JobLockManager.__init__` → `resolve_reclaim_enabled`) |
| ladder | `settings_service.resolve`: DB `app_settings` row > `os.environ` > registry default |
| accepted env spellings | managed-key bool contract — `true` / `false`. `1`/`yes`/`on` are skipped (fail-closed to OFF) |

**There is NO arming flip to perform in this cut.** Turning the new leg from
dry-run to destructive is a managed-key/env flip + daemon restart — never a
code edit. Owner: the Emperor's ceremony. Nothing is armed here.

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
loop, whose liveness does not depend on any engine kill switch. The mass-rollback
lever question is therefore out of this lane's blast radius (and, per
`CHANGELOG.md`, the exec-wiring defect itself is recorded CLOSED at a later
version than this tree).

## 7. Collision plan

**No registration patch is owed and none is deferred.** The lane rides the
EXISTING `JobLockSweepService` tick, so `daemon/manager.py` and
`daemon/services/maintenance.py` (owned by the claim-gate lane at `e0f84087`)
are NOT touched — verified by `git diff --stat` (neither path appears).

## 8. The two wedged rows — FALSIFIED

`a56fdd8d-016d-4672-bc14-1f8abf2615e8` and
`e50db700-30dc-4366-9742-9671ea4084dc` were RELEASED at
`2026-12-08T04:46:42-44Z`; both JobItems are `admission_state='done'`,
`terminal_reason='aborted'`, `deleted_at IS NULL`; both queues hold 0 lock rows.
The hypothesized `job-locks-not-released-on-cancel` defect did NOT manifest —
**FALSIFIED**, not a live defect. (Not freed by this lane; not absorbed into
this seam.)
