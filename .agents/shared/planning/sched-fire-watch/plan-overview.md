# Plan — sched-fire-watch

**Branch:** `feature/sched-fire-watch` · **Base:** `origin/latest@471d1c078`
**Worktree:** `/home/nea/ensemble-src-wt-sched-fire-watch`
**Emperor's words (Discord 2026-12-02 00:52 ICT):** *"the task that scheduled by you not
watch/monitor by you (system tool lack of ability) … you should received event for task
scheduled and watched for job event too (logic should same as run a job it just at a point in
future)"*.

**Complexity verdict: `medium`** (see §7).

---

## 1. What this commission adds (one sentence)

At fire time, the schedule's **creator instance** subscribes to the **terminal event of the
job that fire created**, so the creator receives the same `[JOB_EVENT]` a
`job_create(..., watch=True)` caller receives — including when the creator is idle/terminal
at fire time.

**NOT added:** a new scheduler, a new poller, a new event bus, a new notice format, a change
to WHEN a wake is delivered, a change to deferral/coalescing, a change to wake-the-caller.

---

## 2. Module split (4 modules, DISJOINT file sets, ONE parallel wave)

| # | Module slug | FILES (exact, disjoint) | Merge slot |
|---|---|---|---|
| 1 | `watch-id-passthrough` | `daemon/services/instance_messaging.py`, `daemon/manager.py` | 1 (foundational) |
| 2 | `fire-watch-core` | `daemon/services/schedule_fire_watch.py` **(NEW)** | 2 |
| 3 | `fire-watch-call-site` | `daemon/sources/adapters/scheduler.py` | 3 (after 1, 2) |
| 4 | `pins` | `tests/unit/services/test_schedule_fire_watch.py` **(NEW)**, `tests/packs/sched_fire_watch_acceptance.sh` **(NEW)**, `.agents/tester/PACKS.md` | 4 (after 1–3) |

No two modules touch the same file ⇒ the parallel merges are conflict-free by construction.

### 2.1 Pinned interface contracts (the seams the modules meet at)

**I-1 — the id passthrough (module 1 → module 3).**
`daemon/services/instance_messaging.py::InstanceMessagingService.enqueue_message_job` gains a
**keyword-only** parameter `work_id: str | None = None`, placed AFTER `audit_sink`. When it is
not None it MUST be used as the job/work id for BOTH `_prepare_enqueued_message(work_id=...)`
and `job_queue_service.enqueue(job_id=...)` (today: `job_id = str(uuid.uuid4())` at
`instance_messaging.py:3605`). When None the behaviour is byte-identical to today.
`daemon/manager.py::InstanceManager.enqueue_message_job` (`:12381`) gains the SAME
keyword-only parameter and forwards it. The supplied id MUST be a fresh uuid4 and MUST NOT be
reused across jobs (the caller owns that contract; the scheduler mints one per fire).

**I-2 — the watch API (module 2 → module 3).**
`daemon/services/schedule_fire_watch.py` exports EXACTLY:

```python
SYSTEM_WATCH_CAP: int = 50   # mirrors daemon/tools/job_queue.py:116 MAX_WATCHES_PER_INSTANCE

@dataclass(frozen=True)
class FireWatchArming:
    armed: bool              # True iff a watch row was written
    job_id: str | None       # the pre-generated id to pass as work_id (None when not armed)
    creator_instance_id: str | None
    reason: str              # machine-readable reason when not armed

async def arm_creator_watch(
    manager: Any, *, schedule_config: Any, recipient_instance_id: str | None,
) -> FireWatchArming: ...

async def repoint_creator_watch(
    manager: Any, *, creator_instance_id: str | None,
    stale_job_id: str | None, authoritative_job_id: str | None,
) -> bool: ...
```

Semantics: `arm_creator_watch` resolves the creator from `schedule_config["creator_instance_id"]`
(D1), applies the identity gate `creator != recipient` (D2), mints a fresh uuid4, and writes
ONE `job_watchers` row via `manager._watcher_repo.add_watch(job_id, creator,
ALL_TERMINAL_STATES)`. It NEVER raises (fail-open: the fire must not fail because of a watch).
It returns `armed=False` with a reason for: no creator / creator == recipient / no watcher
repo / at cap / any exception. `repoint_creator_watch` re-points a watch after a dedup hit
(add on the authoritative id, remove the stale one) and never raises.

**I-3 — the call site (module 3).**
In `daemon/sources/adapters/scheduler.py::_route_via_job_queue` (the durable dispatch site,
`:3307`), AFTER the mapper resolves `instance_id` (`:3352`) and BEFORE
`enqueue_message_job` (`:3447`):
1. `arming = await _schedule_fire_watch_mod.arm_creator_watch(self._manager, schedule_config=getattr(self.config, "config", None), recipient_instance_id=instance_id)`
2. `if arming.armed: enqueue_kwargs["work_id"] = arming.job_id`
3. after the enqueue returns: `if arming.armed and getattr(result, "job_id", None) != arming.job_id: await _schedule_fire_watch_mod.repoint_creator_watch(self._manager, creator_instance_id=arming.creator_instance_id, stale_job_id=arming.job_id, authoritative_job_id=result.job_id)`

The module imports the new service as
`from daemon.services import schedule_fire_watch as _schedule_fire_watch_mod` (mirroring the
existing `schedule_fire_notify` import style at `scheduler.py:160`).

### 2.2 Merge order and rationale

`1 → 2 → 3 → 4`. Module 3 is the only one that consumes the other two's contracts, and it
consumes them by NAME, so it can be coded in parallel; module 4's pins exercise the merged
tree. Each merge is `git merge --no-ff` with a pathspec-limited commit.

---

## 3. Behaviour matrix (what the merged tree must do)

| # | Scenario | Expected |
|---|---|---|
| A | `new_instance` schedule with a creator; fire | ONE `job_watchers` row `(fire_work_id, creator)`; the notice lane unchanged |
| B | `reuse_instance` (self_alarm) fire | **NO** watch row (creator == recipient — D2) |
| C | REST-created schedule (no creator) | **NO** watch row (D1) |
| D | recurring (cron) schedule, N fires | N rows, N distinct work ids (delta-arm, D3) |
| E | the watched job terminalises | the creator receives `[JOB_EVENT] Job …` — and a COMPLETED creator is REVIVED to RUNNING (D5) |
| F | the watched job FAILS | the creator receives the terminal `[JOB_EVENT]` with the error — the Emperor's "an unwatched job can fail silently" is closed |
| G | the enqueue raises after the arm | the fire still behaves exactly as today; the orphaned watch row is retired by the 300s sweep as a zombie |
| H | dedup hit (one-time slot replay) | the watch is re-pointed to the authoritative job id; the stale row is removed |
| I | the creator is at the watch cap | the arming is SKIPPED (WARNING + counter); the FIRE is unaffected |
| J | manual trigger | unchanged — `_execute_immediate`, no work handle, no watch |

---

## 4. Test plan — five discriminating pins (the brief's (a)–(e))

New file `tests/unit/services/test_schedule_fire_watch.py` + new pack
`tests/packs/sched_fire_watch_acceptance.sh` (registered in `.agents/tester/PACKS.md`).

| Pin | Requirement | Discrimination |
|---|---|---|
| (a) | fire ⇒ watch row armed for the creator, per instance mode in scope | asserts the ROW EXISTS with the creator as `instance_id` and the fire's work id as `job_id`; asserts the `reuse_instance` case arms nothing |
| (b) | recurring fire arms per fire | two fires ⇒ two rows, two distinct work ids, no row reuse |
| (c) | no-creator schedule arms nothing | REST-shaped config ⇒ zero rows (negative) |
| (d) | the terminal `[JOB_EVENT] REACHES and REVIVES the creator | **behavioural, not a row check**: the creator's row is flipped terminal, the terminal event is fired, and the creator receives the `[JOB_EVENT]` message and is back to RUNNING |
| (e) | wake delivery timing unchanged | a regression pin: the fire's delivery to the target instance is unchanged (same instance, same message, same source) — no new wake, no moved wake |

**Mutation discipline:** every pin must fail when its behaviour is removed (the coder must
show the RED on the base tree / with the behaviour reverted, and report the mutation result).

**Neighbourhood:** the existing scheduler suites must stay green —
`tests/unit/test_scheduler_adapter.py`, `tests/unit/test_scheduler_api.py`,
`tests/integration/test_scheduled_tasks_e2e.py`, `tests/unit/services/test_schedule_fire_notify.py`,
`tests/unit/test_scheduler_deferred_delivery_pin.py` (the latter is a STANDING QUARANTINE:
run it SOLO, never in a full-file/shard run — see `.agents/tester/PACKS.md` QUARANTINE rows).

---

## 5. Binding fences (unchanged by this commission)

1. **The firing path must NOT change WHEN a wake is delivered** (wi-e7947658). The arming
   adds a SUBSCRIPTION; it adds no wake and moves no wake.
2. **No change to deferral/coalescing** (v0.27.3) — the deferred site is untouched.
3. **No change to wake-the-caller** (v0.26.2) — the mapping binding is untouched.
4. **The metadata contract** at `scheduler.py:3050-3072` (`scheduler.execution_id` — the key
   path the supervisor's delivery-lineage legs and the claim's portable guard read) is NOT
   modified. Not a key added, not a key renamed, not a key moved.
5. **No live DB writes, no `schedule_executions` writes, no promote.** Staged release only.
6. **No prompt-artifact change** — `agents/ari/tools_note.md` / `workflow.md` are NOT touched,
   so no seal/baseline re-pin ceremony is triggered.
7. **Never `git add -A`; never `git stash`; never force-push; never `git push --tags`.**

---

## 6. Release cycle (mine, at the end)

- Integration tip → `git push origin <branch>:latest` (explicit refspec) FIRST.
- Then the tag with an explicit refspec: `git push origin refs/tags/<version>`.
- Then `VERSION=<version> bash scripts/upgrade/stage.sh live` (NO `--allow-stale-stage`).
- **Version slot:** derived LIVE at release time. At plan time the latest pushed tag is
  `v0.32.1` and `pyproject.toml` says `0.32.0` / `daemon/__init__.py` says `0.32.1` — a
  DRIFT. The next free slot is therefore **`v0.32.2`**, and `bump_version.py patch` MUST NOT
  be used (it would compute `0.32.1` from the stale pyproject value — a tag already pushed,
  which must NEVER be re-cut). The bump is explicit: `0.32.0 → 0.32.2` in `pyproject.toml`
  and `0.32.1 → 0.32.2` in `daemon/__init__.py`, plus the CHANGELOG entry.
- The stage runs from an isolated clean worktree detached at the tag, with `dist/` and
  `frontend/dist/` removed first.

---

## 7. Complexity self-assessment — `medium`

**Why not `low`:** the commission touches a hot shared service (`instance_messaging.py`), the
fenced scheduler adapter, and a NEW module with a new public API; the delivery semantics
must survive a creator that is terminal, PAUSED, absent, at-cap, and racing the arm.

**Why not `high`:** the investigation (the heavy part) is DONE and every decision is settled
against named code; the implementation delta is ~4 files + 1 new module + pins; the fences are
precise and respected; the seam contracts are pinned so the parallel wave merges cleanly.

**The riskiest element, named honestly:** the `work_id` passthrough into
`instance_messaging.py` is a change to a shared service. It is additive, keyword-only, and
default-None (byte-identical for every existing caller), and the guard it satisfies
(`work_id_required`) already exists. The alternative — arming AFTER the enqueue — leaves a
real race (a fast-failing job terminalises before the watch lands) and was rejected (D7).
