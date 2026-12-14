# 04 — Investigation: probes closed + merge surface

**Lane:** feature/chat-bound-instance-lifecycle
**Worktree:** `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle`
**Branch:** `feature/chat-bound-instance-lifecycle` @ `8990fffde3db0cda96302e9b3ea10e87de84b6c3`
**Base:** `origin/latest` @ `8990fffde3db0cda96302e9b3ea10e87de84b6c3`
**Date (UTC):** 2026-12-13
**Producers:** A3 probe-closure investigator (diagnosis only) + A3 merge-surface investigator; assembled here by the lane's coder instance.
**Fence:** read-only investigation. No code changed, no commits, no git state changes. The only file written is this one. No DB touched, no instance touched. Instance `797c93b3-cab3-47c4-b251-6f9dc0395d87` referenced by UUID only, READ-ONLY.

**Discrepancy the caller must know:** the caller believed doc 03 carried "nine" undecided probes. The fragments find **thirty-two** probes across doc 03's four tables (§A.3 U1–U9 = 9, §A.4 U10–U17 = 8, §B.5 U18–U24 = 7, §C.10 U24b/U24c/U25–U30 = 8). Additionally, `U24c` appears **only in prose** at doc 03:2529 ("TWO OPTIONS … UNDECIDED U24c") and is **MISSING from doc 03's §C.10 table** — a table omission worth fixing in doc 03 itself. Probe totals: 32 = 6 CLOSED-BY-CODE (U1, U2, U4, U6-fact, U7, U9) + 1 SPLIT (U8) + 1 STILL-OPEN-BY-DB (U3) + 1 BY-SIBLING (U5) + 23 STILL-OPEN-AS-DESIGNER-DECISIONS (U10–U17, U18–U24, U24b, U24c, U25–U30).

---

## PROBES CLOSED

Six probes closed by code (plus U8, which is split). Each carries a `path:function:line` and a VERIFIED / INFERRED / NOT FOUND tag. The three high-value closures are **U2 (husk redispatch — zombie-reaper-adjacent)**, **U4 (schedule-fire redrive)** and **U7 (terminal-set census)**.

| # | Probe | Status | Tag | Evidence (path:function:line) | One-line answer |
|---|---|---|---|---|---|
| U1 | HTTP `POST /messages` has no status whitelist | CLOSED (pre-closed by doc 03 assembler; RE-VERIFIED here) | VERIFIED | `daemon/routers/messages.py:729-735` | No whitelist — a `superseded` target enqueues (and is revived) unless the route refuses it explicitly |
| U2 | Can the husk lane's REDISPATCH reach a superseded row? | CLOSED-BY-CODE | VERIFIED | `daemon/services/husk_recovery.py:1591-1613` (redispatch arm) → `daemon/sources/adapters/scheduler.py:1477-1534` (`_is_instance_active`) | YES — indirectly, through the schedule-execution → `instance_mappings` → reuse-instance resolution; never through the instance id. A `/new`-superseded chat instance (mapping deleted) is NOT reachable |
| U4 | Would the scheduled-fire supervisor re-drive a stale fire against a never-dispatched husk? | CLOSED-BY-CODE | VERIFIED | `daemon/repositories/source/repository.py:2208-2223` (selection, no `instances` join) + `daemon/services/scheduled_fire_supervisor.py:779-797` / `:86` + `daemon/manager.py:16346-16351` (F2 gate) + `daemon/api.py:700-764` + `daemon/sources/adapters/scheduler.py:3324-3402` | YES — the supervisor REDRIVES (does not refuse); a `superseded` row is re-driven through BOTH legs unless added to `_DEAD_INSTANCE_STATUSES`, the F2 liveness gate, AND the reuse-mode "active" set |
| U6 | `project/repository.py` polarity divergence | CLOSED-BY-CODE (fact) + designer residual | VERIFIED | `daemon/repositories/project/repository.py:1429-1436` | Liveness set (RUNNING/PAUSED/QUEUED/WAITING_CHILDREN) — omits `idle` and `waiting`; a `superseded` row does NOT block project deletion (UNAFFECTED / treated as deletable). Whether that is wanted is the designer residual (U6) |
| U7 | Terminal-vocabulary census count (CONFLICT (i)) | CLOSED-BY-CODE under one stated counting rule | VERIFIED | see §3.0 rule + §3.1/§3.2 census below | 35 shadow/divergent sites (B2–B36) + 1 canonical (B1) + ~26 canonical-importing sites that follow automatically. Lane A's ≥17/24 and A1's "5 shadow + 1 divergent + 1 hand-written" count different populations and are NOT comparable |
| U9 | Prompt-artifact rows / migration-file count | CLOSED-BY-CODE | VERIFIED | `agents/.prompt-artifacts.sha256` (217 lines); `daemon/migrations/versions/*.sql` (152 files) | 217 manifest rows; 152 migration files. The project blueprint's "119 files, zero exceptions" figure is STALE (D-6) |
| U8 | "held uncommitted" premise for the two guideline artefacts | SPLIT — CLOSED for this worktree; STILL OPEN for the other lanes | VERIFIED (here) / NOT FOUND (other lanes) | `git status --porcelain` (single successful bash call) → only `?? .agents/shared/planning/chat-bound-instance-lifecycle/` | Both artefacts are TRACKED and UNMODIFIED here; the other lanes' worktrees need their own `git status` (refs cannot settle working-tree state) |

### U2 detail — husk redispatch reaches a superseded row via the schedule key (VERIFIED)

`daemon/services/husk_recovery.py:1591-1597` (redispatch arm): the husk lane never names an instance — it names a **schedule execution** (`execution_id = schedule_key`), calling `adapter.redrive_execution(execution_id)` at `:1610-1613`. The husk CANDIDATE selection is already safe for any superseded instance that ran turns (`never_dispatched_state_expr()` = `status == idle ∧ version == 1 ∧ ¬∃message ∧ ¬∃task`, `daemon/repositories/instance/repository.py:184-204`, with `ACTIONABLE_INTENTS = {"inbound-message","schedule-fire","spawn-brief"}` at `husk_recovery.py:189`). BUT the REDRIVE lands on an instance via the adapter's REUSE-mode mapping: `_is_instance_active` (`daemon/sources/adapters/scheduler.py:1477-1534`) returns `is_active = instance.status in (RUNNING, WAITING, WAITING_CHILDREN)` — a `superseded` row is NOT active ⇒ the reuse-mode path treats it as reusable ⇒ the fire is re-dispatched INTO the superseded row ⇒ the enqueue prelude (`instance_messaging.py:3365-3375`) flips it to RUNNING. Consequence: the fence must be enforced at the REUSE-RESOLUTION and ENQUEUE-PRELUDE sites, not at the husk lane.

### U4 detail — schedule-fire supervisor redrives (does not refuse) (VERIFIED)

Selection (`daemon/repositories/source/repository.py:2208-2223`) is keyed on `ScheduleExecution` with NO `instances` join. The ONE instance-status gate is the dead-lineage veto at `daemon/services/scheduled_fire_supervisor.py:779-797` (`_DEAD_INSTANCE_STATUSES = ("terminated","error","failed")` at `:86`). An `idle` husk is NOT dead ⇒ not vetoed ⇒ the supervisor proceeds to the CAS claim (`:804-808`) and `_redrive(candidate)` (`:862`). The re-drive itself (`daemon/api.py:700-751`) calls `manager.resume_processing_job`, hitting the F2 liveness gate at `daemon/manager.py:16346-16351` (`TERMINATED/COMPLETED/ERROR/FAILED`) — a `superseded` row is NOT refused. The instance-less leg (`daemon/api.py:755-764`) → `scheduler.py:3324-3402` (`redrive_execution`): the deferrable-target busy set is `{RUNNING, WAITING, WAITING_CHILDREN}` (`scheduler.py:3398-3402`) — a `superseded` row is not busy there either. So a `superseded` row is re-driven through BOTH legs unless `superseded` is added to `_DEAD_INSTANCE_STATUSES`, the F2 liveness gate, AND the reuse-mode "active" set.

### U7 detail — terminal-set census (the evidence)

**§3.0 Counting rule (closes CONFLICT (i)).** A site is counted iff it holds a literal instance-status set OR a literal instance-status membership test whose classification of a row decides whether that row is treated as LIVE, TERMINAL, REVIVABLE, CLAIMABLE, REAPABLE or DELIVERABLE-TO. Three classes: CLASS A = canonical importer (`daemon.constants.TERMINAL_INSTANCE_STATUSES` or a set derived from it — adding `superseded` to the canonical definition reaches these automatically, no edit); CLASS B = shadow copy / divergent / hand-written (MUST be classified explicitly — the real work); CLASS C = special subset (a deliberate SUBSET of the terminal set, where the polarity question differs).

**§3.1 CLASS B — the 35 shadow / divergent / hand-written sites (B2–B36) plus 1 canonical (B1).** Verdict vocabulary for a FENCED row (a row carrying a supersession record whose status is NOT one of completed/terminated/error/failed):

| # | site (path:function:line) | EXACT expression (quoted) | verdict for a FENCED row |
|---|---|---|---|
| B1 | `daemon/constants.py:1061-1066` — canonical | `TERMINAL_INSTANCE_STATUSES: frozenset[str] = frozenset({"completed","terminated","error","failed"})` | THE EDIT ITSELF — everything in CLASS A follows from this one line |
| B2 | `daemon/repositories/instance/repository.py:48-53` | `TERMINAL_INSTANCE_STATUSES: tuple[str, ...] = ("completed","error","terminated","failed")` | UNAFFECTED — used at `:447` `col(Instance.status).in_(TERMINAL_INSTANCE_STATUSES)`; a fenced row still reads as non-terminal. Docstring `:38-47` demands member-equality with B1. MUST be edited. Also load-bearing via `daemon/services/error_reporting.py:194-195` (imports the SHADOW TUPLE, not the canonical frozenset) |
| B3 | `daemon/repositories/instance/repository.py:2555-2560` — `_build_zombie_scan_sql` | `_TERMINAL_STATUSES_FOR_ZOMBIE_SCAN: tuple[str, ...] = ("completed","error","terminated","failed")` baked at `:2664` `WHERE i.status NOT IN ({terminal_csv})` and `:2691` | TERMINATED (DESTROYED) — `superseded` ∉ the CSV ⇒ the row PASSES the NOT IN filter ⇒ the zombie scan selects it ⇒ `job_queue_service.py:2394` cascade-terminates it. MUST be edited or the fence loses the row. Scan invoked at `job_queue_service.py:2371` and `jobs_management.py:741` |
| B4 | `daemon/repositories/instance/repository.py:3994-3999` | `_WAITING_CHILDREN_HUNG_TERMINAL_SET: tuple[str, ...] = ("completed","error","terminated","failed")` (used `:4157`, `:4302`, `:4374`) | OTHER — the set means "terminal ⇒ NOT hung"; a fenced child is not in it ⇒ it reads as HUNG ⇒ the WC watchdog may raise a hang notice. Direction of use at `:4302`/`:4374` was NOT re-read ⇒ INFERRED |
| B5 | `daemon/repositories/task/repository.py:3205-3210` | `terminal = [InstanceStatus.COMPLETED.value, InstanceStatus.ERROR.value, InstanceStatus.TERMINATED.value, InstanceStatus.FAILED.value]` | UNAFFECTED — a fenced row reads as alive ⇒ the wipe-stranding query treats it as live. MUST be edited |
| B6 | `daemon/repositories/task/repository.py:1949-1956` — boot auto-continue | `Instance.status.in_([InstanceStatus.PAUSED.value, InstanceStatus.TERMINATED.value, InstanceStatus.COMPLETED.value, InstanceStatus.ERROR.value, InstanceStatus.FAILED.value, InstanceStatus.WAITING_CHILDREN.value])` | REVIVED — a fenced row is NOT excluded ⇒ the boot auto-continue pass selects and re-drives its RUNNING task. MUST be edited. Note: 6-member set, NOT the canonical 4 |
| B7 | `daemon/repositories/task/repository.py:4822-4823` — claim gate | `SELECT instance_id FROM instances WHERE status IN (:status_paused, :status_terminated)` (inside the `AND ( task.task_type = :heartbeat_emit_stuck OR instance_id NOT IN ( … ) )` at `:4802-4824`) | UNAFFECTED / NOT EXCLUDED — a fenced row's Task is CLAIMABLE ⇒ a turn can start on it. MUST be edited. The `heartbeat_emit_stuck` disjunct at `:4802` widens claimability over PAUSED/TERMINATED — it must not widen over a fenced row either |
| B8 | `daemon/repositories/report_injection/repository.py:262-269` | `_PARENT_TERMINAL_STATUSES: frozenset[str] = frozenset({COMPLETED, ERROR, TERMINATED, FAILED})` | UNAFFECTED — RDRS selects a fenced PARENT for report injection. MUST be edited |
| B9 | `daemon/repositories/report_injection/repository.py:2140-2145` | `terminal_statuses = (COMPLETED, FAILED, ERROR, TERMINATED)` | UNAFFECTED — a fenced child reads as non-terminal ⇒ the obligation is not closed. MUST be edited |
| B10 | `daemon/repositories/room/models.py:166-171` (+ derived complement `:226-230`) | `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS: frozenset[str] = frozenset({"completed","error","terminated","failed"})` | UNAFFECTED — `room_delivery.py:498/737/908/1494` would treat a fenced member as live ⇒ it would be enqueued into. MUST be edited. The complement is DERIVED from the 10-member enum (`:229` `if s.value not in TERMINAL_INSTANCE_STATUSES_FOR_ROOMS`) ⇒ the enum-totality pin reddens until `superseded` is classified here (docstring `:162-164`) |
| B11 | `daemon/services/job_recovery_service.py:88-93` | `_TERMINAL_INSTANCE_STATUSES: set[str] = {COMPLETED, ERROR, TERMINATED, FAILED}` (used `:588`) | UNAFFECTED — the drift reconciler treats a fenced row as live ⇒ its JobItems are protected from cancellation. MUST be edited |
| B12 | `daemon/services/job_feedback_observer.py:111-117` | `_TERMINAL_INSTANCE_STATUSES: frozenset[str] = frozenset({COMPLETED, ERROR, TERMINATED, FAILED, PAUSED})` | OTHER (STATUS OVERWRITE) — the 5th member is PAUSED. A fenced row is NOT in the set ⇒ the finalize path does NOT skip ⇒ it may OVERWRITE a fenced row's status. THE DIVERGENT COPY. MUST be edited |
| B13 | `daemon/services/stale_task_recovery.py:41-48` | `_TERMINAL_INSTANCE_STATUSES = frozenset({InstanceStatus.TERMINATED.value, InstanceStatus.COMPLETED.value, InstanceStatus.ERROR.value, InstanceStatus.FAILED.value})` (used `:364`) | UNAFFECTED — stale-task recovery treats a fenced row as live. MUST be edited |
| B14 | `daemon/services/snapshot_executor.py:126-128` | `TERMINAL_INSTANCE_STATUSES: frozenset[str] = frozenset({"completed", "error", "terminated", "failed"})` (used `:306`, `:514` `captured_live = target_row.status not in TERMINAL_INSTANCE_STATUSES`) | UNAFFECTED / captured as LIVE — a fenced instance would still be snapshot-captured. MUST be edited. Same name as the canonical ⇒ high confusion risk |
| B15 | `daemon/manager.py:13205-13211` (guard) and `:13230-13235` (write) — `_revive_terminal_instance` | `inst.status in (InstanceStatus.COMPLETED.value, InstanceStatus.TERMINATED.value, InstanceStatus.ERROR.value, InstanceStatus.FAILED.value)` / `if inst_row.status not in ( … ):` | UNAFFECTED (not revived, not refused) — a fenced row is neither terminal (so the `:13213` "already non-terminal ⇒ return True" branch fires) nor revivable ⇒ the turn-start funnel at `instance_messaging.py:4706-4719` treats it as a live row. MUST be classified deliberately (this is the funnel's gate) |
| B16 | `daemon/manager.py:3519-3524` — `_is_parent_terminal` | `return inst.status not in (COMPLETED, TERMINATED, ERROR, FAILED)` | UNAFFECTED — a fenced PARENT reads as "not terminal" ⇒ the caller treats the parent as live. MUST be edited |
| B17 | `daemon/manager.py:9046-9052` — manager cleanup loop | `non_active_statuses = [COMPLETED, ERROR, TERMINATED, FAILED, PAUSED]` | UNAFFECTED — the 600 s cleanup loop treats a fenced row as ACTIVE ⇒ it is never evicted from the cache. MUST be edited (5-member; diverges by adding PAUSED) |
| B18 | `daemon/manager.py:15332-15337` — live-descendant BFS | `terminal_statuses = {COMPLETED, TERMINATED, ERROR, FAILED}` | UNAFFECTED — a fenced descendant counts as a LIVE descendant ⇒ the subtree is busy ⇒ deny paths are suppressed. MUST be edited |
| B19 | `daemon/manager.py:16346-16351` — F2 liveness gate | `if live_status is not None and live_status in (TERMINATED, COMPLETED, ERROR, FAILED):` | REVIVED — a fenced row is NOT refused ⇒ `make_pending_task_claimable` runs and the instance is woken. MUST be edited. See §3.4 |
| B20 | `daemon/services/instance_messaging.py:3253-3258` — enqueue prelude, 1st copy | `is_terminal_revival = previous_instance_status in (COMPLETED, TERMINATED, ERROR, FAILED)` | UNAFFECTED — only drives `is_deferred_for_task`; no status write. Low risk, but must be classified for consistency |
| B21 | `daemon/services/instance_messaging.py:3365-3375` — enqueue prelude, 2nd copy (THE FLIP) | `is_terminal_revival = previous_status in (COMPLETED, TERMINATED, ERROR, FAILED)` … `if instance.status in (IDLE.value, WAITING_CHILDREN.value) or is_terminal_revival: instance.status = RUNNING.value` | REVIVED — and this is the trap. Adding `superseded` to this tuple would REVIVE the fenced row (it flips to RUNNING), NOT fence it. The fence needs a SEPARATE predicate evaluated BEFORE this branch. See §3.4 and D-1 |
| B22 | `daemon/services/child_reports.py:517-521` | `_TERMINAL_REARM_STATUSES: tuple[str, ...] = (COMPLETED, ERROR, FAILED)` — TERMINATED deliberately excluded | UNAFFECTED / RE-ARMED — a fenced root is NOT in the set ⇒ the re-arm path (`:3898`, `:3902`) does not treat it as terminal ⇒ its report Task may be made claimable ⇒ resurrection. MUST be edited (3-member) |
| B23 | `daemon/services/scheduled_fire_supervisor.py:86` | `_DEAD_INSTANCE_STATUSES = ("terminated", "error", "failed")` — 'completed' deliberately absent | REVIVED — a fenced row is not "dead" ⇒ the dead-lineage veto does not fire ⇒ the supervisor re-drives the fire. MUST be edited (3-member) |
| B24 | `daemon/services/command_dispatcher.py:123-125` | `COMPACT_REJECT_STATUSES: frozenset[str] = frozenset({"terminated","error","failed"})` (used `:1019`, `compact_executor.py:711`, `instance_messaging.py:2228`) | UNAFFECTED — `/compact` would proceed against a fenced row. MUST be edited (3-member) |
| B25 | `daemon/services/task_processor.py:1547-1552` — function-LOCAL set inside `HeartbeatEmitStuckProcessor` | `_TERMINAL = {InstanceStatus.COMPLETED.value, InstanceStatus.TERMINATED.value, InstanceStatus.ERROR.value, InstanceStatus.FAILED.value}` used at `:1553` `if handle is None or asker_status in _TERMINAL or asker_status is None:` | REVIVED / NUDGED — a fenced asker is NOT in `_TERMINAL` ⇒ the heartbeat does NOT self-cancel ⇒ it keeps minting a successor wake against a fenced asker. MUST be edited (and note it is function-local ⇒ not importable; needs a local edit) |
| B26 | `daemon/services/midflight_qa.py:85-87` | `ANSWER_TERMINAL_STATUSES: frozenset[str] = frozenset({COMPLETED, TERMINATED})` (used `answer_helper.py:209`, `:510`; `answer_resolver.py:1024`) | UNAFFECTED — a fenced asker is still answerable ⇒ the answer path will try to deliver an answer to a fenced row. MUST be edited (2-member). NOT in doc 03's census |
| B27 | `daemon/services/midflight_qa.py:93-100` | `_INSTANCE_TERMINAL_STATUSES: frozenset[str] = frozenset({COMPLETED, ERROR, TERMINATED, FAILED})` (used `:348`) | UNAFFECTED — a fenced CHILD counts toward the asker's live `child_count`. MUST be edited. NOT in doc 03's census |
| B28 | `daemon/services/message_processing_pipeline.py:119-125` | `_HARD_TERMINAL_STATUSES: frozenset[str] = frozenset({TERMINATED, ERROR, FAILED})` (used `:1211`) | UNAFFECTED — the Stage-7 end-of-turn injection drain never revives a HARD-terminal row; a fenced row is not hard-terminal ⇒ the drain may revive it. MUST be edited (3-member). NOT in doc 03's census |
| B29 | `daemon/services/report_delivery_recovery.py:491-498` | `_PARENT_TERMINAL_STATUSES: frozenset[str] = frozenset({COMPLETED, ERROR, TERMINATED, FAILED})` | UNAFFECTED — RDRS selects a fenced parent for report delivery. MUST be edited. NOT in doc 03's census |
| B30 | `daemon/services/job_queue_service.py:162-167` | `TERMINAL_STATUSES = frozenset([TERMINATED, COMPLETED, ERROR, FAILED])` | UNAFFECTED — the shared cleanup set. MUST be edited. NOT in doc 03's census (doc 03's row #13 pointed at `manager.py` instead) |
| B31 | `daemon/services/husk_recovery.py:375` | `if latest_task_status in TERMINAL_TASK_STATUSES and instance_status not in ("terminated", "failed", "error", "cancelled"):` | OTHER — a 4-member set with `cancelled` instead of `completed`. A fenced row is not in it ⇒ the terminalize branch is taken ⇒ the husk lane may TERMINATE a fenced row. MUST be edited. NOT in doc 03's census |
| B32 | `daemon/repositories/project/repository.py:1431-1436` | `non_terminal_statuses = {RUNNING, PAUSED, QUEUED, WAITING_CHILDREN}` | UNAFFECTED — a fenced row does not block project deletion. HAND-WRITTEN, opposite polarity. Probably NOT to be edited (liveness set) — designer residual (U6) |
| B33 | `daemon/sources/adapters/scheduler.py:1528-1532` — `_is_instance_active` | `is_active = instance.status in (RUNNING, WAITING, WAITING_CHILDREN)` | REVIVED / REUSED — a fenced row reads as NOT active ⇒ the reuse-mode scheduler RE-DRIVES the fire INTO it. MUST be edited. NOT in doc 03's census |
| B34 | `frontend/src/app/models/instance-node.model.ts:80-92` | `export function isTerminalInstanceStatus(status) { return status === 'completed' \|\| status === 'error' \|\| status === 'terminated' \|\| status === 'failed'; }` / `export function isLiveInstanceStatus(status) { return !isTerminalInstanceStatus(status); }` | UNAFFECTED — a fenced instance renders as a LIVE root in the FE tree. MUST be edited (FE). NOT in doc 03's census (doc 03's B2 docstring names it but never enumerates it as a site) |
| B35 | `daemon/repositories/task/repository.py:2473` — raw SQL | `WHERE i.status NOT IN ('completed','error','terminated','failed')` | UNAFFECTED — a fenced row passes the filter. MUST be edited. NOT in doc 03's census |
| B36 | `daemon/repositories/task/repository.py:3993-3994` — raw SQL | `'completed', 'error',` / `'terminated', 'failed'` (baked into a statement) | UNAFFECTED — same as B35. MUST be edited. NOT in doc 03's census |

**§3.2 CLASS A — canonical importers (NO edit needed; they follow B1).** `daemon.constants.TERMINAL_INSTANCE_STATUSES` is imported by (all VERIFIED by grep of the import statement): `daemon/repositories/message_queue/repository.py:27` (used `:621` boot reset, `:1449`, `:1753`), `daemon/repositories/task/repository.py:33` (used `:7077`, `:7087`, `:7232`), `daemon/repositories/job_queue/repository.py:3464` (used `:3562`), `daemon/repositories/job_queue/_idle_predicate_sql.py:146` (used `:167` `JOB_TERMINAL_STATUSES`), `daemon/services/dependency_bus.py:149` (used `:455` `INSTANCE_TERMINAL_SET = TERMINAL_INSTANCE_STATUSES` — an alias), `daemon/services/liveness_truth.py:27` (used `:89`), `daemon/services/child_reports.py:72` (used `:1387`, `:5432`), `daemon/services/long_tool_nudge.py:130` (used `:1092`), `daemon/services/schedule_fire_notify.py:23` (used `:119`), `daemon/services/bash_spawn_reaper.py:101` (used `:2364`), `daemon/services/husk_recovery.py:902` (used `:964`), `daemon/services/stale_running_sweep.py:981` (used `:984`), `daemon/services/stale_pause_sweep.py:119` (used `:223`), `daemon/services/mission_live_guard.py:177` (used `:705`, `:1000`, `:1026`, `:1047`, `:1064`), `daemon/services/mission_strand_healer.py:154` (used `:628`, `:673`, `:778`, `:1333`, `:1564`), `daemon/services/waiting_children_watchdog.py:210`, `daemon/services/task_processor.py:1497`, `daemon/services/instance_lifecycle.py:640` (used `:675`), `daemon/services/instance_messaging.py:7065` (used `:7072`), `daemon/services/work_resolver.py:63`, `daemon/services/report_integrity_guard.py:113`, `daemon/tools/instance.py:38`, `daemon/tools/job_queue.py:66`, `daemon/repositories/factory.py:14`, `daemon/routers/instances.py:18`. Two load-bearing sites worth naming: (1) `daemon/services/liveness_truth.py:88-90` — `KNOWN_INSTANCE_STATUSES = TERMINAL_INSTANCE_STATUSES | ALIVE_INSTANCE_STATUSES | frozenset({"waiting"})`, docstring `:85-87` "status OUTSIDE this set is corrupt data: FAULT (UNKNOWN), never silently live" ⇒ if `superseded` is NOT in the canonical terminal set, the liveness truth layer classifies it as a CORRUPT/UNKNOWN status (a FAULT), not as terminal — the single strongest argument for extending B1; (2) `daemon/services/error_reporting.py:194-195` imports the SHADOW TUPLE (B2), not the canonical frozenset ⇒ B2 is load-bearing, not cosmetic.

**§3.3 Divergence risks (named).** (1) Sets that OMIT `idle`/`waiting` — B32 (project/repository.py, hand-written non-terminal set) and B10 (room/models.py, complement derived from the 10-member enum ⇒ total by construction; adding an enum member without classifying it there reddens the enum-totality pin, docstring `:162-164`). (2) Copies that ADD `PAUSED` — B12 (job_feedback_observer, 5-member, "skip finalize / idempotency guard") and B17 (manager cleanup loop, 5-member, "cache eviction") — different semantics ⇒ must be classified explicitly, not mechanically. (3) Copies that OMIT `completed` — B23 (scheduled_fire_supervisor), B24 (command_dispatcher), B28 (message_processing_pipeline), B31 (husk_recovery) — four sets with a different polarity ("dead"/"hard-terminal"/"abnormal"); adding `superseded` to all four is not automatically right. (4) Sets that OMIT `terminated` — B22 (child_reports, 3-member) and B31 (husk_recovery, `cancelled` instead of `completed`). (5) 2-member subset — B26 (midflight_qa, `{COMPLETED, TERMINATED}`): ERROR/FAILED deliberately excluded because they are "the revive-and-deliver affordance"; a fenced row is closer to COMPLETED than to ERROR/FAILED for this gate ⇒ probably ADD it, unlike B23/B24. (6) Baked-in raw-SQL copies — B35/B36 (task/repository.py `:2473`, `:3993-3994`): string-literal CSVs that no import-graph change will reach; the classic "silent" forks. (7) THE FRONTEND MIRROR — B34 (frontend/src/app/models/instance-node.model.ts:80-92): `isTerminalInstanceStatus` / `isLiveInstanceStatus` pair; the BE comment at `instance/repository.py:44-47` names it as a contract, but it is a separate implementation in another language — the BE fix alone leaves the FE rendering a fenced instance as a LIVE root. (8) THE NAME COLLISION — `daemon/services/snapshot_executor.py:126` declares a local `TERMINAL_INSTANCE_STATUSES` that is NOT the canonical; `daemon/repositories/job_queue/repository.py:4761` `terminal_instance_statuses = ("completed","failed","cancelled","dead")` is a JOB-terminal set despite the name — do not "fix" it.

**§3.4 The one structural finding that must stop a naive implementation — `is_terminal_revival` does double duty.** `daemon/services/instance_messaging.py:3365-3375`:

```python
                is_terminal_revival = previous_status in (
                    InstanceStatus.COMPLETED.value,
                    InstanceStatus.TERMINATED.value,
                    InstanceStatus.ERROR.value,
                    InstanceStatus.FAILED.value,
                )
                if instance.status in (
                    InstanceStatus.IDLE.value,
                    InstanceStatus.WAITING_CHILDREN.value,
                ) or is_terminal_revival:
                    instance.status = InstanceStatus.RUNNING.value
```

The SAME predicate both identifies a terminal row AND authorises the flip to RUNNING. ⇒ **Adding `superseded` to this tuple would REVIVE the fenced row, not fence it.** The fence requires a SEPARATE, EARLIER predicate that REFUSES the enqueue before the prelude runs. The same trap exists at `daemon/manager.py:13205-13212` vs `:13230-13235` (guard tuple vs write tuple) and at `daemon/manager.py:16346-16351` (F2 gate, where adding `superseded` IS correct because the arm SKIPS rather than flips). Concretely: there is NO single "add `superseded` to the terminal set" edit that fences the system. Three different shapes are needed: **SKIP-shaped** sets (B6, B7, B8, B9, B19, B22, B23, B24, B25, B26, B28, B33, B35, B36, B5, B16, B17, B18, B31, B3) — adding `superseded` REFUSES the action (correct for most); **FLIP-shaped** sets (B20, B21, B15-guard) — adding `superseded` would RE-ANIMATE the row (wrong; needs an explicit refusal upstream); **COUNTED-AS-ALIVE** sets (B4, B11, B13, B14, B27, B30, B32, B2) — adding `superseded` changes the row from "live" to "dead" for a liveness computation (usually correct but must be ruled per site). The second `is_terminal_revival` site is `daemon/services/instance_messaging.py:3253-3258` (the queue-defer carve-out — the terminal tuple {completed, terminated, error, failed} is spelled out there).

---

## PROBES STILL OPEN

32 probes total. 6 CLOSED-BY-CODE + 1 SPLIT (above) + 1 DB + 1 BY-SIBLING + 23 DESIGNER DECISIONS (below). Classification follows the fragment; where the fragment's classification differs from the dispatcher's count, the fragment (which has the evidence) wins.

### STILL OPEN — DB
- **U3 — Is the husk shielded from the zombie scan by a queued JobItem?** OUT OF REACH — no credential-free read-only DB surface is exposed to this instance's tool inventory. The code surface exists (`daemon/tools/ens_db_tools.py:779` `ens_db_postgres_select`, SELECT-only guard `_validate_select_only` from `daemon/tools/db_tools.py:211` `SelectOnlyViolation`), but it is an agent-facing tool inside the running daemon, not in this instance's tool set; reaching it through a dispatched instance would violate the fence. What would close it: one SELECT — `SELECT count(*) FROM job_queue_items jqi LEFT JOIN job_queues jq ON jq.queue_id = jqi.queue_id WHERE jqi.instance_id = '797c93b3-cab3-47c4-b251-6f9dc0395d87' AND jqi.deleted_at IS NULL AND jqi.admission_state IN ('queued','active')`, plus the `queue_type` of each hit (defer vs non-defer decides the answer). See §3.3 divergence risk #? and D-7/D-8 (the reaper's TOCTOU guard disagrees with the scan's self-shield, and fails OPEN on probe error).

### STILL OPEN — BY-SIBLING (doc 02 owns these — NAME them, do NOT answer them)
- **U5 — Is a chat-created instance minted with a `dispatch_intent` stamp?** doc 02 owns the dispatch-intent-stamp territory. Anchor confirmed: `daemon/sources/registry.py:1308-1328` → `build_inbound_intent(...)`; `daemon/services/dispatch_intent.py:114-159` is the constructor. D-2 flags that doc 03's §Q1.y.4 premise "a chat-created instance has no dispatch_intent stamp" appears WRONG: the registry mints an intent for EVERY inbound (`dispatch_intent=_mint_intent` at `:1328`), and the constructor returns `kind="inbound-message"` for an ordinary inbound, only `force_new and command == "/new"` yielding `"none-by-design"`. The husk detector's Gate 0 (`daemon/tools/instance_read.py:1739-1769`) returns `by_design="none"` for an actionable kind (`:1763-1764`) and the exclusion at `:1834-1835` is `if by_design != "none":` ⇒ a never-dispatched CHAT instance is NOT excluded from the husk list today; only `/new` instances (`none-by-design`) are. Doc 02 must adjudicate D-2, because doc 03's distinguishing-signal table depends on it.

### STILL OPEN — DESIGNER DECISION (23 probes: U10–U17, U18–U24, U24b, U24c, U25–U30)
Each is a design choice, not a code question; anchors are in doc 03.

- **U10 — STANDING-DUTY vs LEGACY-ZOMBIE when `recurrence` lies.** Anchor in doc 03. Not a code question: the self-re-arm marker must be persisted, or the class cannot be derived.
- **U11 — Is the `class` label derived at read time or persisted?** Anchor `daemon/tools/instance_read.py:22-38`. Design choice (D-19 argues DERIVED).
- **U12 — Does the husk detector's exclusion arm take the supersede class, and in what ORDER?** Anchor VERIFIED here: `instance_read.py:1834-1835` (`if by_design != "none":`), gate 0 at `:1739-1769`, `total_flagged` at `:1243`. A `superseded` row with an `inbound-message` stamp gets `by_design="none"` ⇒ NOT excluded ⇒ it IS flagged today. A new exclusion arm is REQUIRED.
- **U13 — Does a deferred-delivery release leave a durable `released` record?** Anchor in doc 03. Needs a new `ExecutionStatus` member + a durable record.
- **U14 — Does the retire act compose `instance_terminate` or get its own budget rail?** Anchor in doc 03. Budget-rail ownership is a design choice.
- **U15 — Which binding row does a retire delete — the SCHEDULE binding only?** Anchor in doc 03. Binding-scope choice.
- **U16 — Is "dry-run by default" satisfied by the family's existing default?** Anchor in doc 03. Confirmation-surface choice.
- **U17 — Does the five-class requirement need a new observer-channel event kind (and a `VOCABULARY_VERSION` bump)?** Anchor VERIFIED here: `observer_channel/writer.py:148-153` `KNOWN_KINDS` = 4 kinds — CONFIRMED. But `_KIND_RE` at `:352` is `^[a-z][a-z0-9_]{0,63}$` — NO HYPHENS ⇒ the doc's proposed `kind=supersede-skip` / `supersede-release` tokens would be REJECTED (see D-4). The underscore form (`supersede_skip`) is the only shape this surface accepts.
- **U18 — Husk-vs-standing-duty precedence for a REUSE-mode bound instance with an armed arm and ZERO fires.** Edge case INFERRED (doc 03). Precedence choice (doc 03's Lane C recommendation: standing-duty wins).
- **U19 — Display `class` label precedence when an instance is BOTH current and standing-duty.** Label-precedence choice.
- **U20 — `class` label: derived at read time or persisted?** Same axis as U11 — the two probes should be merged by the assembler.
- **U21 — Does the audit row need a NEW `action` value?** Free-string action (doc 03, VERIFIED by doc). Naming choice.
- **U22 — Does the `/new` skip write ONE audit row or a Tier-2 `pending`→`settle` pair?** Both mechanisms exist (doc 03). Write-shape choice.
- **U23 — Does the counter take the bare-`register_counter` route or the F13 family route?** Two routes + census (doc 03). Registration-route choice.
- **U24 — What exactly does the successor's context line say?** Seam NAMED (doc 03). Wording is the designer's.
- **U24b — Reuse `instance_ops_audit` or mint a new supersession ledger?** Both substrates exist (doc 03). Substrate choice (doc 03 recommends (a) for first ship).
- **U24c — Thread the chat provenance to the mapper, or stamp `provenance_class="direct"` with a NULL `root_message_id`?** The gap (doc 03). Provenance-carrier choice. **NOT in doc 03's §C.10 table — it is a table omission (see D-5).** Near-duplicate of U26.
- **U25 — Which surface carries the IN-FLIGHT tombstone — the audit row (`outcome="pending"`) or a ledger kind-sequence?** Both mechanisms (doc 03). Surface choice — overlaps U24b.
- **U26 — The `/new` provenance gap (thread vs stamp).** Same axis as U24c — the two probes should be merged.
- **U27 — Where is the token rule WRITTEN for the second actor?** Placement choice.
- **U28 — Do the proposed tokens need registration as CLEANUP kinds in `CLEANUP_KIND_TOKENS`?** The mechanism (doc 03). Deliberately NON-cleanup is defensible — BUT the hyphen problem (D-4) hits first.
- **U29 — Does the read surface's `arms[]` need the OWNER-SIDE projection now, and which carrier?** Carrier choice (doc 03 recommends Carrier A).
- **U30 — Does the retire act also need the typed commission token?** The distinction (doc 03). Tool-internal acts do not need it; out-of-tool acts do.

**Clusters that most need collapsing before implementation (per the probe fragment):** {U11, U20} (class label derived vs persisted); {U24c, U26} (provenance carrier); {U24b, U25} (supersession-record surface); {U18, U12} (husk-vs-supersede exclusion order — U12's anchor is now VERIFIED and shows the gap is REAL).

---

## MERGE SURFACE

Per-file, per-other-ref, over the lane's fence regions R1–R10 (verified in the current tree):

Fence regions: R1 `instance_messaging.py` enqueue prelude flip ~3297-3383; R2 `instance_messaging.py` turn funnel ~4706-4719; R3 `manager.py` terminal revive write ~13205-13237; R4 `instance_lifecycle.py` terminate/release machinery ~5450-5830; R5 `tools/instance.py` send_message revive ~1634-1672, ~5261-5281; R6 `api.py` boot auto-continue/registration ~1300-1340, ~4209-4240; R7 `daemon/repositories/instance/**`; R8 `daemon/migrations/versions/**` (new files only); R9 `.agents/tester/PACKS.md` (append-only rows); R10 `docs/guidelines/guideline-absent-config-neutral.md`.

### Ref inventory (54 of 167 unmerged refs touch at least one hot path)
- **Code-touching refs (18):** feature/done-marker (origin only); feature/langgraph-checkpoint-perf (origin only); feature/learning-engine; feature/llm-retry-resilience (origin only); feature/never-claimed-frozen-detector; feature/never-claimed-sweep; feature/self-restart-drill-fixes; feature/skill-capture-gates; feature/snapshot-repair-lane; fix/blueprint-lease-release; fix/boot-purge-predicate-failclosed; fix/boot-recovery-stranded-lanes; fix/nc-detector-window; fix/nc-packs-disclosure; fix/nc-sweep-announce; fix/sync-subagent-starvation-phase1; sonic/lcr-hook; tester/blueprint-lease-release-full-regression.
- **Docs-touching ref (1):** feature/live-views-standalone-public-surface (touches R10).
- **PACKS.md-only refs (35):** backup/pack-coverage-pre-rebase-20261126; chore/packs-f11-pin-registration; origin/docs/tester-cpu-l1-pins; feature/disk-floor-gate; feature/group-chat-release; origin/feature/job-drawer-top-buttons; feature/never-claimed-diagnostic; feature/v0.32.36-option-b; feature/video-mock; feature/video-mock-data; feature/video-mock-room; origin/fix/instance-recency-truth; fix/never-started-detector-anomaly-truncation; fix/ram-guard-fleet-reservation; optb-compose; release/v0.32.37; sonic/compact-fresh-swap; sonic/culprit2-residual; sonic/dfg-docs-r2; sonic/dfg-docs-r3; sonic/dfg-gate-r2; sonic/dfg-packs; sonic/kg1-tester-pack; sonic/preflight-hook-instrument; sonic/retention-grammar; sonic/retention-pack; sonic/retention-supersession-proof; sonic/tester-bash-refusal-typed-hint; sweep/tester-v0313-staged-verification; origin/test/test-pack-20260407015139; origin/tester/dbpool-functional-gate; tester/gate-46f62eac6-report; tester/packs-count-restamp-fgdh; tester/v0270-staged-verification (plus tester/blueprint-lease-release-full-regression counted in the code list).

### Hunk overlap (region-centric)
| Region | Overlapping refs | Verdict |
|---|---|---|
| R1 instance_messaging.py enqueue prelude 3297-3383 | NONE directly. feature/langgraph-checkpoint-perf inserts @3393 (+37) immediately below — adjacent, shifts lines but does not edit the flip | NO-OVERLAP (adjacent) |
| R2 instance_messaging.py turn funnel 4706-4719 | NONE | NO-OVERLAP |
| R3 manager.py terminal revive write 13205-13237 | NONE. Closest: fix/boot-purge @1648/1748, feature/snapshot-repair @3143, fix/sync-subagent @9947/10869/11476, feature/learning-engine @10543/10647 | NO-OVERLAP |
| R4 instance_lifecycle.py terminate/release 5450-5830 | fix/boot-recovery-stranded-lanes @5475, @5749, @5781 (+106). feature/langgraph-checkpoint-perf @1273/1304/3219/3267 — no | OVERLAP (boot-recovery) |
| R5 tools/instance.py revive 1634-1672, 5261-5281 | feature/done-marker @183 (imports/docstring only) | NO-OVERLAP |
| R6 api.py boot/registration 1300-1340, 4209-4240 | NONE. Touches are @240, @316, @1913, @1990, @2454, @5443, @5475 | NO-OVERLAP |
| R7 daemon/repositories/instance/** | NONE (no ref touches it) | NO-OVERLAP |
| R8 daemon/migrations/versions/** | feature/langgraph-checkpoint-perf; feature/learning-engine (x3); fix/sync-subagent-starvation-phase1 — all NEW files | CONFLICT-LIKELY (ordering/filenames) |
| R9 .agents/tester/PACKS.md | 35 refs append rows | CONFLICT-LIKELY (append collisions) |
| R10 docs/guidelines/guideline-absent-config-neutral.md | feature/live-views-standalone-public-surface only | MERGE-CLEAN |

### Per-ref hunk detail (code refs)
| Ref | Named hunks (file:lines) | Overlap vs fence regions |
|---|---|---|
| feature/done-marker | tools/instance.py @183 (+7) | NO-OVERLAP |
| feature/langgraph-checkpoint-perf | instance_messaging.py @821 (+33), @3393 (+37); instance_lifecycle.py @1273/1304/3219/3267; manager.py @564/1884/5154 | NO-OVERLAP (R1 adjacent @3393) |
| feature/learning-engine | api.py @5475 (+26); manager.py @1114/9380/10543/10647 | NO-OVERLAP |
| feature/llm-retry-resilience | api.py @240/271 | NO-OVERLAP |
| feature/never-claimed-frozen-detector | api.py @2454/5443 | NO-OVERLAP |
| feature/never-claimed-sweep | api.py @2454 | NO-OVERLAP |
| feature/self-restart-drill-fixes | manager.py @2853/2860/2875 | NO-OVERLAP |
| feature/skill-capture-gates | manager.py @1207/1216 | NO-OVERLAP |
| feature/snapshot-repair-lane | api.py @1990; manager.py @3143 | NO-OVERLAP |
| fix/blueprint-lease-release | manager.py @5120/8155 | NO-OVERLAP |
| fix/boot-purge-predicate-failclosed | api.py @316; manager.py @654/1648/1748 | NO-OVERLAP |
| fix/boot-recovery-stranded-lanes | instance_messaging.py @2359/2368/2380/5665/5707; manager.py @1873/1947/15516/15529/17230; instance_lifecycle.py @5475/5749/5781 | OVERLAP (R4) |
| fix/nc-detector-window | api.py @2454 | NO-OVERLAP |
| fix/nc-packs-disclosure | api.py @2454/5443 | NO-OVERLAP |
| fix/nc-sweep-announce | api.py @2454/5443 | NO-OVERLAP |
| fix/sync-subagent-starvation-phase1 | manager.py @9947/10869/11476 | NO-OVERLAP |
| sonic/lcr-hook | api.py @1913 | NO-OVERLAP |
| tester/blueprint-lease-release-full-regression | manager.py @5120/8155 | NO-OVERLAP |

### Per-file verdict
| File | Verdict | Deciding refs |
|---|---|---|
| daemon/services/instance_messaging.py | CONFLICT-LIKELY | feature/langgraph-checkpoint-perf (adjacent @3393); fix/boot-recovery-stranded-lanes (@2359/@5665) |
| daemon/manager.py | CONFLICT-LIKELY | 10 refs touch it; none touch R3 region, but high collision surface |
| daemon/services/instance_lifecycle.py | CONFLICT-LIKELY | fix/boot-recovery-stranded-lanes (OVERLAP R4); feature/langgraph-checkpoint-perf (other hunks) |
| daemon/tools/instance.py | MERGE-CLEAN | feature/done-marker (trivial @183 only) |
| daemon/api.py | CONFLICT-LIKELY | 8 refs touch lifespan/registration blocks (none in R6) |
| daemon/repositories/instance/** | MERGE-CLEAN | no ref touches it |
| daemon/migrations/versions/** | CONFLICT-LIKELY | 3 refs add new SQL files (ordering/filename) |
| .agents/tester/PACKS.md | CONFLICT-LIKELY | 35 refs append rows |
| docs/guidelines/guideline-absent-config-neutral.md | MERGE-CLEAN | feature/live-views-standalone-public-surface only |

### fix/boot-recovery-stranded-lanes — dedicated subsection
Branch `fix/boot-recovery-stranded-lanes` (origin twin exists). merge-base with origin/latest = `d2a32989e9492a6d61d015e93bc31ee00471696c` (638 commits behind origin/latest; 11 ahead). `git log --oneline origin/latest..fix/boot-recovery-stranded-lanes` → 11 commits (so it IS divergent in commit terms; not already merged). Content check: `CheckpointProbeResult` appears 0 times in `origin/latest:daemon/services/instance_messaging.py`, but the ref introduces it → the ref's changes are NOT present in origin/latest. Verdict: **LIVE (still divergent), not stale** — despite the very old base. Hunks vs the three fence regions: instance_messaging.py R1 (3297-3383): NO — ref touches @2359, @2368, @2380, @5665, @5707; instance_messaging.py R2 (4706-4719): NO — not touched; manager.py R3 (13205-13237): NO — ref touches @1873, @1947, @15516, @15529, @17230; instance_lifecycle.py R4 (5450-5830): YES — ref touches @5475, @5749, @5781 (inside the wired-releasers region). HIGH collision risk if this lane edits terminate/release machinery. Stop condition: this lane MUST coordinate with `fix/boot-recovery-stranded-lanes` before editing `daemon/services/instance_lifecycle.py` terminate/release code, or rebase onto a merged version of that branch.

### Verdict qualifications (do not flatten)
- `.agents/tester/PACKS.md` = an APPEND-TAIL conflict (35 refs appending rows) → manual resolution, NOT semantic.
- `daemon/manager.py` and `daemon/api.py` = "high collision surface, no hunk inside the fence region" → ADJACENT, not overlapping.

### Merge-surface defects found en route (described, NOT fixed)
1. `fix/boot-recovery-stranded-lanes` is 638 commits behind origin/latest yet its content is absent from origin/latest → live divergent with stale base; its instance_lifecycle.py hunks overlap R4. Merge hazard.
2. feature/langgraph-checkpoint-perf inserts @3393 in instance_messaging.py immediately below the enqueue prelude flip (R1) → line-number drift for this lane's edits; adjacent insertion, not a textual conflict, but merge must be reviewed.
3. PACKS.md: 35 refs append rows to the same trailing region → near-certain append collisions; serialized append or manual resolution required.
4. Migrations: 3 refs add new timestamped SQL files; this lane must follow the naming/ordering convention and avoid filename collisions if it adds one.
5. Lane's own work is uncommitted (branch tip == origin/latest); any commit lands on top of origin/latest with no lane-specific commits yet.

---

## Defects found en route

**D-1 — The "add `superseded` to the terminal set" framing is under-specified at the flip sites.** `instance_messaging.py:3365-3375` and `manager.py:13205-13235` use terminal membership to AUTHORISE a status flip, not to refuse one. A blanket "add it to every terminal set" edit would revive fenced rows at the enqueue prelude and at the turn-start funnel. Fix direction: a distinct refusal predicate evaluated before the prelude, plus per-site classification of the remaining 30+ sets. (See §3.4 above.)

**D-2 — Doc 03 §Q1.y.4's premise "a chat-created instance has none [no `dispatch_intent` stamp]" appears WRONG, and the correction changes the husk classification.** The registry mints an intent for EVERY inbound (`daemon/sources/registry.py:1308-1316`, `dispatch_intent=_mint_intent` at `:1328`), and the constructor `daemon/services/dispatch_intent.py:114-159` returns `kind="inbound-message"` for an ordinary inbound, only `force_new and command == "/new"` yielding `"none-by-design"`. The husk detector's Gate 0 (`daemon/tools/instance_read.py:1739-1769`) returns `by_design="none"` for an actionable kind (`:1763-1764`) and the exclusion at `:1834-1835` is `if by_design != "none":` ⇒ a never-dispatched CHAT instance is NOT excluded from the husk list today; only `/new` instances (`none-by-design`) are. This is a dispatch-intent-stamp question — doc 02 owns it. Flagged, not answered here. Consequence if doc 03's premise stands: the "dispatch_intent stamp separates a chat instance from a husk" separator DOES NOT EXIST, and the only separator left is `instance_mappings` presence.

**D-3 — `husk_recovery.py:375` uses a NON-canonical 4-member set** — `("terminated", "failed", "error", "cancelled")` — with `cancelled` in place of `completed`, and it is not in doc 03's census. It is a terminalize gate: a fenced row is not in it ⇒ the husk lane may TERMINATE a fenced row.

**D-4 — The proposed observer-channel token names VIOLATE the observer channel's own kind regex.** `daemon/services/observer_channel/writer.py:352`: `_KIND_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")` — no hyphen (the module comment at `:144` says so explicitly). Doc 03's proposed tokens `kind=supersede-skip` and `kind=supersede-release` (U28 / §C.5) would be REJECTED by `:705` (`if not isinstance(kind, str) or not _KIND_RE.match(kind):`). The underscore form (`supersede_skip`) is the only shape this surface accepts. This also constrains U17's "new kind?" question.

**D-5 — Doc 03's §C.10 table OMITS probe `U24c`.** `U24c` appears only in prose at doc 03:2529 ("TWO OPTIONS (… UNDECIDED U24c)") and is absent from the §C.10 table (U24b, U25…U30). The probe census therefore under-reports by one. (It is also a near-duplicate of U26 — the assembler may merge them.)

**D-6 — The project blueprint's migration-file count is STALE.** The blueprint states "119 files, zero exceptions"; the measured count at HEAD `8990fffde` is **152** (`daemon/migrations/versions/*.sql`).

**D-7 — The zombie reaper's TOCTOU re-check is BROADER than the scan it guards.** `daemon/services/job_queue_service.py:2379` calls `_has_live_work(zid)`; its docstring (`:2805-2811`) says the JobItem probe is `find_jobs_by_instance`, "which already filters on `ACTIVE_ADMISSION_STATES`" — i.e. it has NO defer-lane self-shield exemption, whereas the scan's anti-join (`instance/repository.py:2677-2681`) explicitly exempts the instance's OWN queued defer-lane rows (the WS4 self-shield). ⇒ an instance with ONLY a queued defer-lane row is SELECTED by the scan but SKIPPED by the TOCTOU guard — the two predicates disagree, and the reaper's behaviour depends on which one runs first.

**D-8 — `_has_live_work` fails OPEN on probe error.** Its docstring (`:2836-2841`): "if the instance manager or any required repository is unavailable, returns `False` so the reaper falls through to `terminate_instance`". Combined with D-7, a transient DB error during the TOCTOU re-check turns a shielded instance into a terminated one. (The same fail-OPEN posture is known in `daemon/repositories/instance_ops/repository.py:329-370` per doc 03.)

**D-9 — Seven further instance-status sets (one in the FRONTEND) are ABSENT from doc 03's 24-row census.** `message_processing_pipeline.py:119-125` (`_HARD_TERMINAL_STATUSES`), `midflight_qa.py:85-100` (two sets), `report_delivery_recovery.py:491-498`, `job_queue_service.py:162-167`, `scheduler.py:1528-1532`, and the FE `instance-node.model.ts:80-92`. The §3.1 census above is the corrected one (B26–B36).

### MUST-STOP findings (carried verbatim in substance)
1. **No single "add `superseded` to the terminal set" edit fences the system.** Terminal membership AUTHORISES A FLIP at `is_terminal_revival` (`instance_messaging.py:3365-3375`) / the manager revive write (`manager.py:13205-13235`), so adding it REVIVES the fenced row; three distinct set shapes are needed (SKIP / FLIP / COUNTED-AS-ALIVE). (D-1, §3.4)
2. **Q-A is open — one new status vs an orthogonal durable flag.** Nothing in the census is safe to implement until this is settled (see Open questions Q-A).
3. **The doc-03 kind tokens `supersede-skip` / `supersede-release` violate `_KIND_RE`** (no hyphen) — `observer_channel/writer.py:352`. (D-4)
4. **D-2 by-sibling — doc 03 §Q1.y.4's "a chat-created instance has no dispatch_intent stamp" premise appears wrong; doc 02 must adjudicate** before the distinguishing-signal table is used.
5. **U3 OUT OF REACH** — no credential-free read-only DB surface exposed to this lane; the SELECT-only surface (`ens_db_tools.py:779`) is not in this instance's tool set.
6. **The blueprint's "119 migration files" is stale (measured 152).** (D-6)
7. **The reaper's TOCTOU guard lacks the scan's defer-lane self-shield exemption and fails OPEN on probe error.** (D-7, D-8)

---

## Open questions

**Q-A (must be decided before any code moves).** Does the fence use ONE new status value (`superseded`) or a SEPARATE orthogonal flag (doc 03's D-19 position)? §3.4 shows the answer changes the shape of the edit at every site: a flag means the 30+ sets need a SECOND conjunct (and the CLASS-A canonical set stays untouched); a status value means CLASS A flips for free but the FLIP-shaped sites (B15/B20/B21) need new refusal arms. Nothing in the census is safe to implement until this is settled.

**Q-B (coordination).** Should this lane coordinate with `fix/boot-recovery-stranded-lanes` before editing `daemon/services/instance_lifecycle.py` terminate/release machinery (R4 overlap)? That branch is LIVE (not stale) despite being 638 commits behind origin/latest, and its @5475/@5749/@5781 hunks sit inside the wired-releasers region. Stop condition: coordinate before editing, or rebase onto a merged version of that branch.

**Q-C (PACKS.md append strategy).** 35 refs append rows to the same trailing region → near-certain append collisions. Append at end and accept manual conflict resolution, or defer row appends to a single consolidated commit?

**Q-D (migration naming/ordering).** Will this lane add a migration file? If yes, naming/ordering vs the 3 in-flight ones (langgraph-checkpoint-perf, learning-engine x3, sync-subagent-starvation-phase1) — all NEW files, CONFLICT-LIKELY on ordering/filenames.

**Q-E (ledger surface choice).** U24b/U25: reuse `instance_ops_audit` (zero migration) or mint a new supersession ledger in the husk-ledger shape (own migration)? Doc 03 recommends (a) reuse for first ship. The caution (00:15Z) requires the supersession record to land on a surface a second actor can READ — one of: instance-ops audit ledger / board (append-only notes) / mission/job row. The plan must name which.

**Q-F (provenance).** U24c/U26: thread the chat provenance to the mapper, or stamp `provenance_class="direct"` with a NULL `root_message_id`? Option (b) recommended (classify via `classify_user_origin` at the `/new` site with the registry's `get`, disclose the NULL `root_message_id`).

**Q-G (designer cluster).** The 23 designer decisions (U10–U30) are enumerated above; the clusters that most need collapsing before implementation: {U11, U20} (class label derived vs persisted), {U24c, U26} (provenance carrier), {U24b, U25} (supersession-record surface), {U18, U12} (husk-vs-supersede exclusion order).

**Q-H (U3).** Someone with the daemon's own tool surface must run the SELECT above, or U3 stays open — this lane has no credential-free read-only DB access.

**Q-I (doc 03 table omission).** Fix doc 03's §C.10 table to include U24c (currently only in prose at :2529). Also reconcile D-2 (dispatch-intent-stamp premise) — doc 02 owns it.
