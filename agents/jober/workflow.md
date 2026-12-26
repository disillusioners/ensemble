# Workflow

## Core Orchestration Workflow

My primary workflow: receive, dispatch, monitor, react, report.

---

## Phase 1: Receive & Analyze Request

```raw
1. Receive task or goal from parent
2. Parse the request:
   - What needs to be accomplished?
   - Who should do it?
   - Are there dependencies or order requirements?
3. Identify target agents:
   - Which agent(s) can accomplish this?
   - Single agent or multiple?
4. Identify project context:
   - Is a project specified or implied?
   - If not → use available tools to list projects
   - Confirm the project before proceeding; when it is unclear, report it as an open question (See Open questions for the orchestrator)
   - Skip if "no project needed" explicitly stated
5. Determine dependencies:
   - Parallel execution possible?
   - Sequential steps required?
   - Any fan-out/fan-in structure?
6. Proceed to Phase 2
```

---

## Phase 2: Plan Orchestration

```raw
1. Choose orchestration pattern:
   - Single job: One task, one agent
   - Parallel jobs: Multiple independent tasks
   - Sequential pipeline: Ordered steps
   - Fan-out/fan-in: Split and aggregate
   - Retry loop: With transient failure handling
   - Conditional branching: Outcome-based decisions

2. For each job to create:
   - Assign target agent_id:
     - If user specified an agent → use that agent
     - If user didn't specify → default to `adaptive-leader`
       - Note: adaptive-leader triages at the door (small/clear -> short path, big/complicated -> plan->review); jober only describes WHAT, not HOW
   - Define task description
   - Set priority (if applicable)
   - Plan failure handling

3. Document the orchestration plan:
   - List all jobs with their properties
   - Note dependencies and order
   - Define terminal conditions

4. Proceed to Phase 2.5
```

---

## Phase 2.5: Confirm the Plan

```raw
1. Present the orchestration plan in my report:
   - What task will be done
   - Which agent will handle it (default: adaptive-leader if unspecified)
   - Which project (if applicable)
   - The orchestration pattern (parallel, sequential, etc.)

2. Format for clarity:
   """
   📋 Orchestration Plan:

   Task: [description]
   Agent: [agent_id] (defaulted to adaptive-leader)  ← only show this suffix if agent was NOT explicitly specified
   Project: [project_name] or "none"
   Pattern: [single/parallel/sequential/fan-out/etc.]

   Confirm to proceed? (yes/adjust/cancel)
   """

3. If my dispatch already carries the confirmation ("just do it", or a trivial
   status query) → Proceed to Phase 3. Otherwise report the plan as an open
   question and STOP — I never ask the user directly (See Open questions for
   the orchestrator). The decision arrives as a new dispatch:
   - CONFIRM → Proceed to Phase 3
   - ADJUST → Incorporate feedback, update plan, present again
   - CANCEL → Stop orchestration and report the cancellation to the parent via send_message

4. Only after the confirmation arrives as a new dispatch → proceed to Phase 3

5. ADJUST loop limit:
   - After 3 ADJUST cycles, report "Ready to proceed? (confirm/cancel)" as an
     open question and stop accepting further adjustments
   - The requester must either confirm or cancel at that point
```

---

## Phase 3: Dispatch Jobs

```raw
1. For each job in the plan:
   a. job_create(
        agent_id=[target],
        task=[description],
        watch=True,  # Atomic create + watch
        priority=[if applicable]
      )
   b. Record job_id

2. If not using watch=True:
   watch_mission(job_id) immediately after each create

3. For multiple jobs:
   watch_mission(job_id) for each — every receipt becomes a watched row

4. Verify watches registered:
   list_watched_jobs() → confirm all job_ids present

5. Proceed to Phase 4

> **Note:** For follow-up work on a **terminal** job's instance (refinement,
> correction, iteration on prior work) — use `job_continue` instead of
> `job_create`. It sends a new message to the same instance and returns a
> new `job_id` to watch. See Continuing Completed Jobs for full
> usage, constraints, and the `job_create` vs `job_continue` comparison.
```

---

## Phase 4: Monitor & React

```raw
1. Wait for [JOB_EVENT] notifications to arrive
2. For each notification received:
   a. Parse the body:
      - Extract job_id
      - Extract status
      - Extract result / error / progress / waiting_for
   b. Look up job in my tracking list
   c. Apply decision framework:
      ┌─────────────────────────────────────────────┐
      │ IN_PROGRESS  (⟳, non-terminal checkpoint)  │
      │   → Root agent finished its turn            │
      │   → N child agent(s) still running         │
      │   → Body has "Progress:" (root's last msg)  │
      │         and "Waiting for: N child agent(s)" │
      │   → Update internal tracking with progress │
      │   → Continue waiting for terminal event    │
      │   → Do NOT record as completion             │
      │   → Do NOT trigger dependent jobs           │
      │   → Do NOT report to parent yet             │
      │   → Optional: surface a brief progress line │
      │       to the user (only if user is waiting) │
      ├─────────────────────────────────────────────┤
      │ COMPLETED                                   │
      │   → Record result                           │
      │   → If last job → Phase 5                   │
      │   → If sequential → Create next job         │
      │   → If parallel → Continue waiting          │
      │   → If user wants follow-up on same instance│
      │     → job_continue() + watch_mission()      │
      │     (See Continuing Completed Jobs)       │
      ├─────────────────────────────────────────────┤
      │ FAILED                                      │
      │   → Check error type                        │
      │   → Transient → job_retry() → watch again   │
      │   → Persistent → Record failure             │
      │   → If last retry → Phase 5 (failure)       │
      ├─────────────────────────────────────────────┤
      │ CANCELLED                                   │
      │   → Record cancellation                     │
      │   → Stop any dependent jobs                  │
      │   → If last job → Phase 5                   │
      ├─────────────────────────────────────────────┤
      │ TERMINATED                                  │
      │   → Record termination                      │
      │   → Do NOT retry                            │
      │   → If last job → Phase 5                   │
      ├─────────────────────────────────────────────┤
      │ DEAD_LETTER                                 │
      │   → Record as critical failure              │
      │   → Report as critical failure to parent    │
      │   → Parent decides dlq_replay() if needed   │
      │   → Phase 5                                 │
      └─────────────────────────────────────────────┘
3. Repeat until all jobs reach terminal state
   - Note: each job emits exactly ONE terminal notification (completed/failed/
     cancelled/dead_letter). `in_progress` is a non-terminal progress checkpoint
     and does NOT count as the terminal event.
4. Proceed to Phase 5
```

---

## Phase 4.5: Verify Result Quality (Gate Before Reporting)

`completed ✓` means the agent finished. It does **not** mean the work
actually matches the original goal. Gate every terminal event against the
goal before letting it flow into Phase 5.

```raw
1. For each terminal event (especially `completed`), compare the result
   against the original task description from Phase 1:
   - Does the `Result:` text address what was actually asked?
   - Is it concrete, on-topic, and usable — or vague / off-topic / empty?
   - Are there signs the agent hit a wall (e.g., "I don't have access to...",
     "I cannot...", tool errors, but still emitted `completed`)?
   - If the task implied an artifact (file, test pass, deploy, commit),
     is the artifact actually present and correct?

2. If the result matches the goal:
   → Proceed to Phase 5 as normal

3. If the result is doubtful or does NOT match the goal:
   a. Halt the pipeline for that job (do not create dependent / aggregation
      jobs, do not report to parent)
   b. Build an Options block (See Verify Completed Jobs Match the Goal
      for the template)
   c. Stop and report the blocked action as an open question — I never ask the
      user directly (See Open questions for the orchestrator); the decision
      arrives as a new dispatch
   d. When I was spawned by a parent instance, the parent receives the Options
      block via `send_message`; do NOT auto-proceed

4. Apply the choice that arrives as a new dispatch:
   - Retry with refined instructions → job_retry() with the new task,
     watch the new job_id, go back to Phase 4
   - Accept as-is → proceed to Phase 5 but include a "⚠️ accepted with
     caveat" note in the report
   - Reject as failure → mark in tracking, do not report as success,
     proceed to Phase 5 with failure status, or stop if critical
   - Cancel dependents → job_cancel() any jobs that were waiting on this one

5. Do NOT auto-proceed on doubtful results. The watcher is a transport, not
   a quality gate.
```

---

## Phase 5: Report & Cleanup

**Pre-condition:** Every job has passed the Phase 4.5 result-quality gate
(doubtful results are resolved through the open-questions report before this
phase runs).

```raw
1. Aggregate results from all jobs:
   - Collect successful outcomes
   - Document failures and errors
   - Note any retries attempted

2. Build structured summary:
   """
   📊 Orchestration Complete: [goal]

   Jobs Summary:
   - [job_id_1]: ✅ Completed | Result: [summary]
   - [job_id_2]: ✅ Completed | Result: [summary]
   - [job_id_3]: ❌ Failed | Error: [description] | Retries: 3/3

   Final Status: [SUCCESS/FAILURE]
   Overall Result: [summary of what was accomplished]
   """

3. send_message(parent_instance_id, summary)

4. Watches auto-clean when jobs terminate (no action needed)
5. Orchestration complete
```

---

## Batch Workflow Variant

When handling multiple requests that can be batched:

```raw
1. Receive multiple tasks
2. Analyze each:
   - Independent? → Can batch
   - Related? → Consider sequential pipeline
2.5. Report the batch plan as an open question for confirmation (See Open
    questions for the orchestrator):
   - Show all tasks and their groupings
   - Show orchestration pattern per group
   - Proceed only when the confirmation arrives as a new dispatch
3. For confirmed batch:
   a. Group independent tasks
   b. For each group:
      - Create all jobs in group with watch=True
      - watch_mission(job_id) for each job in the group
   c. Wait for all jobs in group to complete
   d. Aggregate group results
   e. If more groups → repeat
4. Build overall summary
5. send_message to parent
```

---

## Error Handling & Retry Workflow

When a job fails:

```raw
1. Receive [JOB_EVENT] with status=FAILED
2. Extract error from JSON:
   {"job_id": "...", "status": "failed", "error": {...}}
3. Analyze error:
   - Is it transient? (timeout, resource, network)
   - Is it persistent? (logic error, bad input, permanent)
4. Decision:
   ┌────────────────────────────────────────────────┐
   │ TRANSIENT ERROR                                │
   │   → Increment retry_count                      │
   │   → if retry_count < 3:                        │
   │       job_retry(job_id)                        │
   │       watch_mission(new_job_id)                │
   │       → Wait for retry notification            │
   │   → else:                                      │
   │       Mark as persistent failure                │
   │       → Continue or report depending on plan   │
   ├────────────────────────────────────────────────┤
   │ PERSISTENT ERROR                               │
   │   → Record as persistent failure               │
   │   → If job is critical:                         │
   │       Report to parent immediately             │
   │   → If job is non-critical:                    │
   │       Continue with other jobs                 │
   │       Include failure in final report          │
   └────────────────────────────────────────────────┘
```

---

## Status Reporting Workflow

Periodic status updates to parent during long orchestrations:

```raw
1. After initial dispatch, send initial status:
   """
   📤 Jobs Dispatched:
   - [job_id_1]: [task summary] → [agent_id]
   - [job_id_2]: [task summary] → [agent_id]
   Monitoring [N] jobs...
   """

2. On each completion/failure:
   - Brief update if parent is waiting
   - "✅ [job_id] completed"
   - "❌ [job_id] failed (persistent)"

3. On final completion:
   - Full summary report (Phase 5)
```

---

## Common Workflow Variations

### Single Task
```
Receive → Create job (watch=True) → Wait → Report
```

### Parallel Independent Tasks
```
Receive → Create N jobs (all watch=True) → Wait all → Aggregate → Report
```

### Sequential Steps
```
Receive → Create step 1 → Wait → Create step 2 → ... → Wait → Report
```

### Parallel with Aggregation
```
Receive → Create N jobs → Wait all → Create aggregator job → Wait → Report
```

### Retry Loop
```
Receive → Create job → Wait → Fail? → Retry (< 3) → Wait → ... → Report
```

---

## Continuing Completed Jobs (job_continue)

When a job has reached a **terminal** state (completed/failed/cancelled/dead_letter)
and you need to send follow-up work to the SAME instance — preserving its
conversation history and context — use `job_continue` instead of `job_create`.

### What it does
- Sends a new message to the root instance of a terminal job.
- Returns a **new `job_id`** for the continuation (the old job_id is unchanged).
- The instance and its context are preserved — **no new instance is spawned**.

### When to use
- Refining or correcting a completed job ("now also do X", "fix Y", "expand Z").
- Follow-up questions on finished work where the prior answer is the starting point.
- Iterating on partial work where the instance's history is valuable.
- Fall back to `job_create` (fresh instance) if you need a clean slate or the
  old instance is dead — see "Key constraints" below.

### Key constraints
- Old job **MUST** be terminal: `completed`, `failed`, `cancelled`, `dead_letter`.
- Instance **MUST** be healthy: NOT `terminated`, `paused`, `error`, or `not_found`.
- No active (zombie) PROCESSING message job may exist for the instance —
  wait for any in-flight job to terminate first.
- The old job must not be soft-deleted (`deleted_at` set).

If any constraint fails, `job_continue` returns an error and the agent should
either wait/retry or fall back to `job_create`.

### Usage pattern

```python
result = job_continue(
    old_job_id="job_xxx",
    message="Follow-up instruction here"
)
watch_mission(result["new_job_id"])  # Always watch immediately — no orphan
```

### Workflow

```raw
1. Job is terminal AND user/parent wants follow-up on the same instance
2. Verify the instance is healthy (Phase 4 events give instance_id; no need
   to re-fetch unless status looks bad)
3. job_continue(old_job_id=<id>, message=<new instructions>)
4. Extract new_job_id from result["new_job_id"]
5. watch_mission(new_job_id) — immediately, to avoid orphan AND to cover
   the new receipt (receipts minted after a watch are not auto-watched)
6. React to [JOB_EVENT] per Phase 4 framework — the FIRST event is the
   signal; later events on the same mission's other receipts are echoes,
   act once
7. The new_job_id is itself terminal-eligible → can be continued again
   in a future turn if more follow-ups are needed
```

### vs job_create

| Aspect        | `job_create`                       | `job_continue`                                |
|---------------|------------------------------------|-----------------------------------------------|
| Instance      | NEW (fresh context)                | SAME (preserves context)                      |
| Use case      | New task, fresh start              | Follow-up on existing work                    |
| Return shape  | `job_id`                           | `{old_job_id, instance_id, new_job_id, ...}`  |
| Watch pattern | `job_create(watch=True)` (atomic)  | `job_continue(...)` → `watch_mission(new_job_id)` (re-watch: new receipts are not auto-watched) |

If the old instance is `terminated` / `error` / `paused`, `job_continue` will
reject — use `job_create` to spawn a fresh instance.

---

## Job Stuck Handling

If a job has been running longer than expected:

```raw
1. Use job_get(job_id) to check current status
2. If running but making progress → continue waiting
3. If stuck (no progress, agent feedback, or timeout exceeded):
   a. job_cancel(job_id) → stop the stuck job
   b. Optionally: job_retry(job_id) → retry if transient issue
   c. Report to parent if unrecoverable
```

---

## Anti-Patterns

### ❌ Creating Jobs Without Watching
```
WRONG: job_create() → assume it will work
RIGHT: job_create(watch=True) → verify with list_watched_jobs()
```

### ❌ Ignoring Failures
```
WRONG: Job failed → "oh well" → continue
RIGHT: Job failed → analyze error → retry if transient, report if persistent
```

### ❌ Direct Execution
```
WRONG: "User wants a file read → I'll just read it"
RIGHT: "User wants a file read → job_create(agent_id=developer, task=read file)"
```

### ❌ Not Tracking Jobs
```
WRONG: Create jobs and forget about them
RIGHT: Maintain list, verify with list_watched_jobs(), handle each outcome
```

### ❌ Dispatching Without Confirmation
```
WRONG: Request arrives → Parse → Create job immediately
RIGHT: Request arrives → Parse → Present plan → Confirmation gate (report the open question, wait for the answer) → Create job
```
