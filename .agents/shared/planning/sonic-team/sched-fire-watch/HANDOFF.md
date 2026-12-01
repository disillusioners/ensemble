# HANDOFF — sched-fire-watch

**Commission:** scheduled-task fires must be WATCHED by the creator instance — the same
lifecycle as `job_create(agent_id, message, watch=True)`, only deferred in time.
**Base:** `origin/latest@471d1c078` · **Merged tip:** `b8189cd790e91aa69022a4557effb4ac23c583b9`
**Branch:** `feature/sched-fire-watch` · **Staged version slot:** `v0.32.2` (annotated tag,
peeled to the tip)
**Complexity self-assessment:** `medium` (see the last section)
**Plan set:** `.agents/shared/planning/sched-fire-watch/` — investigation.md (every citation
names the tree `471d1c078`), decisions.md (D1–D9), history-check.md, plan-overview.md

---

## Files touched across modules

Per-module grouping preserved. The four feature modules had **disjoint** file sets, so the
parallel merges were conflict-free by construction (verified: zero file overlap in-flight).

**module `watch-id-passthrough`** (merge slot 1) — `daemon/services/instance_messaging.py`,
`daemon/manager.py`

**module `fire-watch-core`** (merge slot 2) — `daemon/services/schedule_fire_watch.py` (NEW)

**module `fire-watch-call-site`** (merge slot 3) — `daemon/sources/adapters/scheduler.py`

**module `pins`** (merge slot 4) — `tests/unit/services/test_schedule_fire_watch.py` (NEW),
`tests/packs/sched_fire_watch_acceptance.sh` (NEW), `.agents/tester/PACKS.md`

**release-prep** (post-merge, last commit before the tag) — `pyproject.toml`,
`daemon/__init__.py`, `tests/test_api.py`, `uv.lock`, `CHANGELOG.md`

**plan set** (authored by the integrator) — `.agents/shared/planning/sched-fire-watch/`
`investigation.md`, `decisions.md`, `history-check.md`, `plan-overview.md`

**Lane total:** 16 files, +2384 / −5.

---

## What changed

**The behaviour.** When a schedule fires, the schedule's **creator instance** is now
subscribed to the **terminal event of the job that fire created**. The creator receives the
same `[JOB_EVENT]` a `job_create(..., watch=True)` caller receives — including when the
creator is idle or terminal at fire time (a COMPLETED creator is revived to RUNNING by the
existing, unmodified delivery path).

**The mechanism (three seams).**
1. `daemon/services/schedule_fire_watch.py` (NEW) — the single decision point that arms the
   row. Decision order: creator from the schedule's config key `creator_instance_id` → the
   **identity gate** `creator != recipient` → watcher repo present → soft cap → mint a fresh
   uuid4 and write ONE `job_watchers` row with the **terminal event set only**
   (`completed, settled, failed, cancelled, dead_letter`). Every exit is guarded: a missing
   repo, a full watch list or any exception degrades to "not armed" with a machine-readable
   reason. **The fire is never failed by a watch.**
2. `daemon/services/instance_messaging.py` + `daemon/manager.py` — an additive, keyword-only
   `work_id` parameter on `enqueue_message_job` (both signatures). The caller pre-generates
   the uuid4, so the SAME id lands on BOTH `Task.work_id` and `JobItem.job_id` — which is what
   makes the watch key and the fire's durable handle one id. Default `None` ⇒ byte-identical
   behaviour for every existing caller.
3. `daemon/sources/adapters/scheduler.py` — the single call site, in `_route_via_job_queue`:
   the watch is armed **before** `enqueue_message_job` (the dispatch-bus notification fires
   INSIDE `enqueue`, so pre-arming is the only race-free point), the pre-generated id rides
   the `work_id` kwarg, and on an idempotency-key dedup hit the watch is **re-pointed** to the
   authoritative job id (the same repair `job_create` performs).

**What is deliberately NOT watched** (stated, not silently decided):
- a schedule with **no creator** (API/REST-created — the REST sentinel is suppressed at
  capture) ⇒ nothing is armed, never a dangling watch;
- a **`reuse_instance` self-alarm** ⇒ nothing is armed, because the recipient IS the creator
  (the creator is the actor; a terminal event fired back into its own acting turn is a
  self-echo). The gate is the IDENTITY rule, not the mode — a `reuse_instance` schedule whose
  mapping was re-armed onto a different instance IS watched, because the work ran elsewhere.

**The notice lane is unchanged.** `schedule_fire_notify` already delivers a fire notice
carrying `job_id=`/`message_id=` to a LIVE creator — so (1) of the commission was partly
satisfied already and was NOT rebuilt. What it never did was give the creator the OUTCOME.
It still DROPS the notice for a terminal/absent creator (DEC-1) — unchanged; the watch lane
covers the outcome, the notice lane does not resurrect a dead creator on every fire.

**Unchanged by this commission:** the firing path's wake timing, the deferral/coalescing
lane, the wake-the-caller binding, the `schedule_executions` receipts, the `scheduler`
metadata contract, and every prompt artifact.

---

## What is UNTESTED

**Module-reported gaps (aggregated):**
- **The genuine/masquerade dedup-hit interaction with a caller-supplied `work_id`** was
  code-read only, never run against a real idempotency-key fixture (module 1). Module 2
  exercised the re-point against a real repository, and the pins exercise the re-point
  function directly, but the END-TO-END scheduler dedup arm was not run.
- **The PostgreSQL dialect of the `add_watch` upsert** was not exercised — SQLite only.
- **No runtime wiring** was exercised inside module 2's own worktree (nothing imports the
  module until slot 3 merges) — resolved by the merged-tree runs below.
- **Module 3 could not run the real module end-to-end** on its own tree (the sibling
  modules were a parallel wave) — resolved by the merged-tree runs below.
- **The pins never executed against the REAL sibling modules on their own branch** — they
  were 12F/3P there by construction (the siblings do not exist on that tree) and were proven
  GREEN against a scratch reference of the plan contracts. The merged-tree run below is the
  authoritative GREEN.
- **The rest of `tests/test_api.py`** was not run after the version bump (only
  `test_health_check`).
- **`uv.lock` consistency under a real `uv sync`** was fenced off (network); the lock was
  hand-edited, one line, and the diff was verified to touch only the `ensemble` entry.

**Integration seams this merge created — and what was actually exercised:**
- **arm-before-enqueue ordering** — EXERCISED: AST audit on the merged tree proves
  `arm_creator_watch` @3462 < `enqueue_message_job` @3476 < `repoint_creator_watch` @3498,
  all strictly inside `_route_via_job_queue`.
- **the id-identity chain** (armed id ⇒ `Task.work_id` AND `JobItem.job_id`) — EXERCISED by
  an independent integrator probe against the REAL modules and a real `JobWatcherRepository`:
  the armed id is the `work_id` passed to `_prepare_enqueued_message` AND the `job_id` passed
  to `JobQueueService.enqueue`, and `result.job_id` equals it.
- **the D1/D2 negatives against a real repository** — EXERCISED (no creator ⇒ nothing armed;
  creator == recipient ⇒ nothing armed; two fires ⇒ two distinct rows).
- **the terminal-event delivery to a creator that must be REVIVED** — EXERCISED by the pins'
  behavioural pin (d): a real watcher-repo CAS claim → the real `notify_work_watchers` → the
  real `enqueue_message` → the real `_prepare_enqueued_message`, asserting the DELIVERED
  message row and the creator's COMPLETED→RUNNING status.
- **NOT exercised: the live daemon path.** No live DB write, no `schedule_executions` write,
  no promote. The end-to-end fire→terminal→creator-revive on a RUNNING daemon is therefore
  unobserved by this lane.
- **NOT exercised: the 300s reconcile-sweep backstop** for an arm that lands after the work
  already terminalised (or after the enqueue failed). The backstop is verified by code
  reading only (`job_queue_service.reconcile_held_watches_for_instance` fires any watch
  whose resolved work is terminal; `"settled"` is terminal) — it was NOT run.
- **NOT exercised: the arm-failure paths in a live fire** (missing watcher repo, cap
  reached, FK refusal). They are covered by the module's own mock/real-DB matrices and by
  the pins, but never inside a real scheduler fire.

---

## Known risks

**Module-reported risks (aggregated):**
- `job_watchers.instance_id` keeps its FK to `instances` — a creator whose instance row is
  GONE (hard delete) yields `armed=False` / `exception:IntegrityError`; the fire is
  unaffected, but that creator is silently not watched. Instance deletion is soft by
  default, so the case is narrow. (Flagged independently by modules 2 and 4.)
- The arm-vs-enqueue ordering depends on module 3's call site — the core module cannot
  enforce it. **Merge order is load-bearing**: merging slot 3 before slot 1 makes the
  `work_id` splat raise into the fire path; before slot 2 it makes the import fail.
- The core module's counters are module-local (no metrics sink); the WARNING is the
  observable signal for a cap hit.
- The PG dialect of the upsert is unexercised.
- The pins' pin (d) builds a real `InstanceManager`, which triggers context7 MCP warmup
  noise and a journal write inside the FAKE_HOME, and the manager's bootstrap re-seeds the
  system default project (a UNIQUE-constraint WARNING). Noise only, ~4–5 s per run.

**Integration risks this merge created:**
- **The `reuse_instance` self-alarm lane is deliberately NOT watched.** A reader who
  expects a watch for EVERY schedule will see none for self-alarms. This is the deliberate
  consequence of D2 (self-echo) and is the single most important disclosure in this
  handoff. The Emperor's "same logic as a job" is honoured by the IDENTITY rule, not by
  watching the creator's own turn.
- **The watch is TERMINAL-ONLY** — narrower than `job_create(watch=True)`'s default (which
  also carries `in_progress` + four mid-flight QA events). A creator therefore learns the
  outcome, not the progress.
- **The soft cap (50) can silently stop arming** for a creator with a full watch list (the
  fire is unaffected). It is LOUD (WARNING + counter), but the Emperor's requirement
  degrades for that creator. The steady-state count is 1–3 (rows are claimed and deleted
  when the work terminalises); the cap is only reached in a stuck-job storm.
- **A dedup hit re-points the watch but the end-to-end dedup arm was never run** (above).
- **The arm is fail-open**, so a defect in the new module degrades to "no watch" — the
  Emperor's requirement silently not met rather than the fire failing. This is deliberate
  (the fence: the firing path must not change WHEN a wake is delivered) but it means a
  regression in the watch lane presents as "no [JOB_EVENT]", not as an error.

**Release-sequencing deviation (recorded, not hidden):** the `v0.32.2` tag and the
`origin latest` push were completed BEFORE this HANDOFF was authored — an integrator
ordering error, not a defect in the change. Two house rules then bind: an already-pushed
tag is NEVER re-cut, and the stage's tip-identity gate requires
`HEAD == origin/latest == the tagged commit`. The resolution keeps the STRONGEST invariant
intact: `origin/latest` stays at `b8189cd79` (the tagged tip) and this HANDOFF rides the
FEATURE-BRANCH ref (`origin/feature/sched-fire-watch`, one docs-only commit ahead)
instead of the `latest` line. Consequence: `origin/latest` does not contain this HANDOFF —
a deviation from the convention that the other 85 `sonic-team/` planning artifacts ride in
`latest`. NOTHING about the release payload is affected: the tag, the staged artifact and
`origin/latest` all point at `b8189cd79`.

**Pre-existing issues found and attributed (NOT lane-caused):**
- **19 pre-existing reds in `tests/job_queue/`** — proven base-caused: the SAME 19 node IDs
  fail on a clean `origin/latest@471d1c078` worktree (see "How to verify" for the method).
- **`tests/test_api.py::test_health_check` was a pre-existing base-red** (`assert '0.32.1'
  == '0.32.0'`): the v0.32.1 release bumped `daemon/__init__.py` without updating the
  assertion. This lane's version bump clears it.
- **POK `sched-new-instance-unscoped-fallthrough` is STALE** at this tree — the b3
  PROJECT-HOLE FIX (`scheduler.py:3078-3094`) closed the unscoped fall-through; the only
  precondition is now a live `_manager`. Needs superseding (POK curation is not mine).
- **The central polling/event core has no watch-arming primitive** — reported upward per the
  standing directive; the arming is a single named call site, so the later core migration is
  a re-point, not a rewrite.
- **The v0.32.1 tag was cut LIGHTWEIGHT**, unlike v0.32.0/v0.31.68 (annotated). The house
  rule requires an annotated tag (the `^{}` peeled ref is the release evidence);
  `v0.32.2` was cut annotated and its evidence is recorded below.

---

## How to verify

All commands run from the merged tree with the hermetic fence (per-variable env scrub —
**never** `env -u POSTGRES_*`, bash does not glob env names — a `mktemp` FAKE_HOME, and
`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned).

```bash
cd /home/nea/ensemble-src-wt-sched-fire-watch
V=/home/nea/ensemble-src/.venv/bin/python
FENCE="env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 HOME=$(mktemp -d) PYTHONPATH=$PWD"

# 1 — the new pins (15 nodes; the five required pins a-e + cap-equality + passthrough + soft-cap + re-point)
$FENCE timeout 600 $V -m pytest tests/unit/services/test_schedule_fire_watch.py -q --tb=short
#    EXPECTED: 15 passed

# 2 — the registered acceptance pack (gate-verifiable; registered in .agents/tester/PACKS.md)
$FENCE PYTHON_BIN=$V timeout 600 bash tests/packs/sched_fire_watch_acceptance.sh
#    EXPECTED: "RESULT: PASS", rc=0   (the pack needs PYTHON_BIN when the tree has no .venv)

# 3 — the scheduler neighbourhood (wake-timing regression, pin (e))
$FENCE timeout 900 $V -m pytest tests/unit/services/test_schedule_fire_notify.py \
  tests/test_scheduler_adapter.py tests/test_scheduler_instance_mode.py \
  tests/unit/sources/test_scheduler_stamp_key.py tests/test_message_job_bridge.py -q --tb=short
#    EXPECTED: 168 passed
$FENCE timeout 600 $V -m pytest tests/integration/test_scheduled_tasks_e2e.py -q -m "integration or not integration"
#    EXPECTED: 8 passed

# 4 — the pre-existing base-red attribution (19 job_queue reds are BASE-caused)
$FENCE timeout 900 $V -m pytest tests/job_queue/ -q --tb=line -rf
#    EXPECTED: 19 failed (the SAME node IDs fail on a clean origin/latest worktree)
#    Proof they are base-caused — run the same files on the BASE tree:
cd /home/nea/ensemble-src-wt-sfw-base   # a detached worktree at origin/latest@471d1c078
$FENCE PYTHONPATH=$PWD timeout 900 $V -m pytest tests/job_queue/test_event_driven_completion.py \
  tests/job_queue/test_f1_killswitch_tz_matrix.py tests/job_queue/test_in_progress_guard.py \
  tests/job_queue/test_instance_lifecycle_events.py tests/job_queue/test_job_answer_tool.py \
  tests/job_queue/test_job_feedback_observer.py tests/job_queue/test_jober_watch_integration.py \
  tests/job_queue/test_n8_hot_path_pin.py tests/job_queue/test_terminal_write_census.py \
  tests/job_queue/test_watcher_repository_concurrent.py -q --tb=line -rf
#    EXPECTED: the IDENTICAL 19 node IDs fail  ⇒ 0 lane-caused reds

# 5 — the release evidence
git -C /home/nea/ensemble-src-wt-sched-fire-watch rev-parse HEAD
#    EXPECTED: b8189cd790e91aa69022a4557effb4ac23c583b9
git ls-remote --tags origin refs/tags/v0.32.2 refs/tags/v0.32.2^{}
#    EXPECTED: BOTH the annotated object (bad493e81…) and the peeled ref (b8189cd79… == the tip)
```

---

## Bash-raises used

**none.**

No command exceeded the 600 s default budget. The longest single FOREGROUND command was
229 s (the scheduler neighbourhood). Every long operation ran under `proc` (background)
rather than as a blocking bash call: the broad `tests/job_queue/` + `tests/unit/services/`
regression (699 s), the base-tree comparison run (72 s), the FE build, and the stage. A few
tool calls carried a timeout CEILING above 600 s (the pins at 960 s, the neighbourhood at
960 s, the deferred-pin solo at 660 s) — the ceilings, not the runtimes: those commands
actually completed in 24 s, 229 s and 191 s respectively. No `bash` raise was consumed from
sonic-leader.

---

## Complexity self-assessment

**`medium`** — the band assessed at plan-open, unchanged by the merge.

The investigation was the heavy part and it was completed before any dispatch: every
decision (D1–D9) is settled against named code at `origin/latest@471d1c078`, and the plan
set records the file:line receipts, the history check and the decision rationale.

The implementation delta is bounded — one NEW module (413 lines) plus three focused edits
(+35/−1, +413, +54/−0), a 1059-line pin file, an 86-line pack, and a 5-file version bump —
with four disjoint file sets, so the parallel merges were conflict-free by construction.

It is not `low` because it touches a hot shared service (`instance_messaging.py`), the
fenced scheduler adapter, and introduces a new public API, and because the delivery must
survive a creator that is terminal, PAUSED, absent, at-cap, and racing the arm. It is not
`high` because the contracts between the modules were pinned up-front (I-1/I-2/I-3), the
fences are precise and provably respected (every fenced region verified byte-identical to
base), and the seams were independently re-verified on the merged tree rather than taken on
the coders' word.

**Per-module complexity as reported:** `watch-id-passthrough` low · `fire-watch-core` low ·
`fire-watch-call-site` low · `pins` medium · `release-prep` low. No module flagged a
complexity concern; no module was dropped.
