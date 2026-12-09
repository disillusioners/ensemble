# Runbook — the C7 blueprint build lease

Commission: **background-claim-gate-parity** (lane `fix/background-claim-gate-parity`).
Owner surface: `daemon/services/blueprint_trigger_coordinator.py`.

The blueprint build lease (`blueprint_build_lease`, project metadata) is
the chokepoint that keeps a project from enqueueing two blueprint builds
at once. It is a **PROJECT-WIDE** lease: while it is held, every
trigger for that project **coalesces** onto the in-flight build instead of
enqueuing another.

> **A held lease is a BLOCKED PROJECT, not a broken one.**
> The lease is held on purpose for as long as the build runs. The
> failure mode worth knowing about is the opposite: a lease that is held
> for **longer than the build could possibly take** — a wedged lease.
> This runbook is how you recognise one and how you clear it.

---

## 1. The lease lifecycle

| Phase | What happens | Where |
|---|---|---|
| **Claim** | A trigger calls `try_claim(project_id, mode, job_id)`. The coordinator writes the lease (`run_token`, `job_id`, `mode`, `claimed_at`) into the project's metadata. A second trigger for the same mode **coalesces** (returns the in-flight `job_id`); a trigger for a different mode gets `conflict_mode` (HTTP 409). | `BlueprintTriggerCoordinator.try_claim` |
| **Agent release** | The blueprinter agent calls `blueprint_release_lease` with the `run_token` it received in the job message. The token is checked — a stale token never frees a later lease. | `BlueprintTriggerCoordinator.release` |
| **Daemon release** | The job-feedback observer releases the lease **when the blueprinter job terminalizes**, keyed on the lease's `job_id` (not the token — a stranded build's token never matches a later lease). | `JobFeedbackObserver._maybe_release_blueprint_lease` → `BlueprintTriggerCoordinator.release_by_job` |
| **Reconcile (boot)** | On daemon start, leases whose backing job is gone / soft-deleted / terminal are released. This is the guaranteed-due pass — a wedged lease is exactly what it exists for. | `BlueprintTriggerCoordinator.reconcile_on_startup` |
| **Sweep (every 30 min)** | The same lost-lease evaluation, on the maintenance registry (`blueprint_lease_sweep`, `IdlePolicy.UN_GATED`). | `BlueprintTriggerCoordinator.sweep_expired_leases` |
| **Expiry (absolute TTL)** | A lease past the TTL whose backing job is **GONE** is treated as absent and released. A lease whose job is still **ALIVE** is **KEPT**, however old it is — the TTL recovers a *lost* lease, it never abandons a *running* one. | `_lease_is_lost` |

TTL: `BLUEPRINT_LEASE_TTL_MINUTES`, default **180**, read per run.

---

## 2. The two release keys — and the guards on each

There are exactly **two** ways to release a lease, and each has a
different key and a different guard.

| Seam | Key | Guard |
|---|---|---|
| **Agent release** (`blueprint_release_lease`) | the `run_token` | The token must match the live lease. A stale token releases nothing. |
| **Daemon release** (`release_by_job`) | the lease's `job_id` | **SELF-GUARDED (2026-12-09):** the release fires **only when the backing job is TERMINAL** (`done` / `dead` / gone / soft-deleted). A job that is **ALIVE** is REFUSED, and an **INDETERMINATE** probe (the queue raised, no usable API, an unrecognised `admission_state`, or no queue service wired) is REFUSED as well — "I could not look" never licenses an actuating decision. Every refusal is logged at **WARNING** with the actor (`job-feedback-observer`). |

**Why the daemon release needs the guard.** It bypasses the TTL-age test
*and* the terminality test by design — it is the "the job is done, free
the lease now" seam. A release that fires while the build is still
RUNNING would let the next scan enqueue a **duplicate** build of a live
project.

**The observer race.** The observer commits the JobItem's terminal
transition and *then* calls the release. A probe that landed inside that
window would read the row as still alive. The guard therefore probes a
**bounded** number of times (3 attempts, 0.1 s apart) before it refuses.
If the job is still not terminal, the release is **refused** (fail
closed) and the lease stays held — which is correct for a job that is
genuinely still running.

---

## 3. Recognising a wedged lease

A wedged lease looks like this in the logs:

```
WARNING  daemon.services.blueprint_trigger_coordinator: C7: AGED lease KEPT for
project <project-id> (job=<job-id>, age=3649094.6 min, ttl=180 min) — the backing
job is ALIVE, so the TTL does not release it; ...
```

That line is emitted **once per project per hour** (the rate limiter is
what makes the warning safe on the hot paths — `try_claim` and
`is_active` both pass through it). Its presence means:

* the lease is **older than the TTL**, AND
* the backing job still reads as **ALIVE** (`queued` / `active`),
  **INDETERMINATE** (the probe could not determine terminality),
  **NO-QUEUE-SERVICE** (no queue was wired to consult), or the probe
  **RAISED** (the queue errored). The line carries a `reason=` field
  naming which of the four arms kept the lease (ALIVE /
  INDETERMINATE / NO-QUEUE-SERVICE / PROBE-RAISED). Only the ALIVE
  case was warned before; all three aged keep arms now warn.

Two questions decide what to do:

1. **Is the build really still running?** Look for the job in the job
   queue (`admission_state`, `started_at`, `last_heartbeat_at`). A
   background-lane build is claimed **only when the fleet is idle**, so a
   dispatched-but-unclaimed background task is observationally identical
   to a wedge — the lease seam does **not** author liveness.
2. **Is the job row terminal or gone?** Then the lease is LOST and the
   next sweep / boot pass releases it on its own. Nothing to do.

**If the job is genuinely still alive** (a long build), the lease is
correctly held. Do **not** clear it: clearing it lets the next scan
enqueue a duplicate build.

---

## 4. Clearing a wedged lease — the operator recovery path

Only after you have established that the backing job is **not** going to
finish (crashed, its instance is gone, its agent never ran).

1. **Confirm the job is dead.** Its `admission_state` is terminal, or
   the JobItem row is gone / soft-deleted. If the row reads `queued` or
   `active` with no progress, the job is **alive** and the lease is
   correctly held — stop here.
2. **Wait one sweep.** The `blueprint_lease_sweep` maintenance job runs
   every 30 minutes and releases LOST leases (TTL-aged + job gone). A
   daemon restart also runs `reconcile_on_startup`, which applies the
   same evaluation immediately.
3. **If the job row is still `queued`/`active` and you are certain the
   build is dead**, cancel/terminalize the job through the normal job
   queue surface (the operator tooling — not by editing the lease). The
   observer's daemon release then fires (the job is terminal ⇒ the
   guard passes) and the lease is freed.
4. **Last resort — manual release.** The lease lives in the project's
   metadata under the key `blueprint_build_lease`. Removing that key
   releases the lease. This is a **manual, out-of-band** edit: take the
   daemon's write path into account (a running daemon caches nothing
   here — the lease is read from the DB on every claim — but a manual
   edit made while a claim is in flight can be overwritten by that
   claim's own write).

> **Never shorten the TTL to "unstick" a lease.** `BLUEPRINT_LEASE_TTL_MINUTES`
> is a backstop for a **lost** lease. Lowering it does not release a
> lease whose job is alive — and if it ever did, it would abandon a
> running build and let the next scan enqueue a duplicate.

---

## 5. What the lease does NOT do

* It does **not** author liveness. A liveness/"zombie" arm was proposed
  and **withdrawn** (2026-12-08): a background build is claimed only
  when the fleet is idle, so a dispatched-but-unclaimed background task
  is indistinguishable from a wedge. Expiring on that shape would
  release a live build's lease and enqueue a duplicate.
* It does **not** expire while the job is alive, and it does **not**
  release on an indeterminate probe. Both keep the lease.
* It is not a heartbeat. There is no heartbeat field and no LLM-dependent
  renewal — expiry is absolute, derived from `claimed_at` alone.

---

## 6. Related surfaces

| Surface | Where |
|---|---|
| The coordinator | `daemon/services/blueprint_trigger_coordinator.py` |
| The daemon-side release | `daemon/services/job_feedback_observer.py::_maybe_release_blueprint_lease` |
| The sweep registration | `daemon/manager.py` (`blueprint_lease_sweep`, `daemon/services/maintenance.py::JOB_IDLE_POLICIES`) |
| The agent-side tool | `daemon/tools/blueprint.py` (`blueprint_release_lease`) |
| Tests | `tests/services/test_blueprint_lease_release.py`, `tests/services/test_blueprint_trigger_coordinator.py` |
