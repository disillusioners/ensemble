# Q1-Q8 — Turn-start surfaces, lifecycle model, release handles (read-only investigation)

**Provenance.** Worktree `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle`, branch
`feature/chat-bound-instance-lifecycle`, HEAD `8990fffde3db0cda96302e9b3ea10e87de84b6c3` (== `origin/latest`
tip). Date 2026-12-12. Assembled from four read-only investigator drafts (part 1 turn-start, part 2
lifecycle, part 3 release-audit, part 4 baseline-column) plus a consolidation pass that re-read the
decisive lines in THIS worktree to resolve five cross-part conflicts. No code was edited; no DB was
touched; no live instance was messaged, nudged, paused or terminated; no git state was changed.

**Tag legend.**
- **VERIFIED** — the code that does it was read in this worktree; the decisive line is quoted or pinpointed.
- **INFERRED** — reasoned from code that was read; the inference names its basis.
- **NOT FOUND** — absent; the place it was looked for is named. Evidence of absence is evidence.

---

## Verdict in brief

1. **Choke-point verdict.** No single "start a turn" function; **two convergent gates** — the durable enqueue prelude
   `_prepare_enqueued_message` (`daemon/services/instance_messaging.py:2931`; shared by `enqueue_message` `:3601` +
   `enqueue_message_job` `:3794`; ~43 enqueue sites; flips a terminal row to RUNNING `:3362-3383`) and the funnel
   `_process_message_with_tracking` (`:4620`; the ONLY `graph.astream` `:6429-6430`), which EVERY turn-start passes. VERIFIED.
2. **Leak mechanics (5 bullets).** (i) `/new` deletes the mapping and terminates the old instance
   (`daemon/sources/registry.py:1248-1268`) but **writes no supersession record** (NOT FOUND —
   `instance/models.py:47-126`; `dispatch_intent.py:42-62`); (ii) terminate keeps the instance row
   (`instance_lifecycle.py:5627-5635`), so the mapper's existence-only check (`mapper.py:248`, `:477`) still resolves it as
   target; (iii) both revive sites key on **terminal-set membership only** — no supersession, key, budget or audit
   (`instance_messaging.py:3362-3377`; `manager.py:13230-13241`); (iv) both bump `last_activity_at`
   (`instance_messaging.py:3515`; `manager.py:13240`) — the field that kept moving; (v) the backstop is **fail-open**
   (`instance_messaging.py:4705`) and the claim gate excludes only PAUSED/TERMINATED, so COMPLETED/ERROR/FAILED stay
   claimable (`task/repository.py:4822-4823`). VERIFIED.
3. **Release gap, one line.** Terminate releases 6 of 12 instance-keyed wake artefacts; **6 have no wired releaser** —
   `report_injections`, `instance_mappings`, `chatroom_members`, the scheduler reuse/creator keys (`source_configs`,
   `schedule_executions`), `mission_records` epochs + `mission_commissions`, `stored_watches` rehydration (VERIFIED — §Q6).
4. **Zero-behaviour-change constraint, one line.** Every wake/revive/heal/resume path is load-bearing in the *other*
   direction too (board `wi-c888fc93`: an enqueued nudge DID wake an idle root ~1 min later), so the fence must be surgical:
   **zero observable behaviour change for every non-superseded instance** — the §Q2 baseline column is the pin set (VERIFIED).
5. **Three decisions that most shape the design.** (a) where the durable supersession record lives and who writes it (a new
   `instances` column vs a metadata stamp vs a new table — nothing exists today); (b) which binding key it is minted under
   (`(source, channel, user)` from `metadata.original_source` vs the code's `(source_id, external_user_id)` — §Open
   questions); (c) where the fence lives (§Q8.4) — a merely-completed chat session must stay revivable by the next chat
   message.

---

# Q1 - THE CHOKE POINT

## Q1(a) The three layers (bottom-up)

**Layer 1 — durable enqueue (queue write + pool wake).**
- `daemon/services/instance_messaging.py:InstanceMessagingService.enqueue_message:3601` — VERIFIED: docstring
  `:3617-3624` — "All messages flow through the same single dispatcher: 1. `_prepare_enqueued_message` writes
  `MessageQueue` + `Task` rows in a single transaction. 2. `worker_pool.notify_work()` wakes a worker to claim the
  Task"; pool wake `safe_notify_all_pools(self._manager, site_label="instance_messaging")` `:3729-3732`.
- `daemon/services/instance_messaging.py:InstanceMessagingService.enqueue_message_job:3794` — the JobItem-mirror
  variant; the prelude is shared (`:3817-3830` docstring).
- Facade delegates: `daemon/manager.py:InstanceManager.enqueue_message:12777` -> `self._messaging_service.enqueue_message`
  `:12827`; docstring `:12793-12802` — "All public / external entry points (HTTP POST /messages, external source
  chokepoint, agent `send_message` tool, `job_continue` tool, scheduler, PAUSED cascade-resume) must call
  `enqueue_message_job`". `daemon/manager.py:InstanceManager.enqueue_message_job:12846` -> `:12904`.
- **THE FREE REVIVE LIVES HERE** — `daemon/services/instance_messaging.py:_prepare_enqueued_message:2931`.
  Decisive code, re-read this session (`instance_messaging.py:3362-3383`):

  ```python
  3362  if instance:
  3363      instance_agent_id = instance.agent_id
  3364      previous_status = instance.status
  3365      is_terminal_revival = previous_status in (
  3366          InstanceStatus.COMPLETED.value,
  3367          InstanceStatus.TERMINATED.value,
  3368          InstanceStatus.ERROR.value,
  3369          InstanceStatus.FAILED.value,
  3370      )
  3371      if instance.status in (
  3372          InstanceStatus.IDLE.value,
  3373          InstanceStatus.WAITING_CHILDREN.value,
  3374      ) or is_terminal_revival:
  3375          instance.status = InstanceStatus.RUNNING.value
  ...
  3380              logger.info(
  3381                  f"Reactivating terminal instance {instance_id[:8]}... "
  3382                  f"(was {previous_status}) for new message{suffix}"
  3383              )
  ```

  Policy comment `:3338-3358` — "terminal only records WHY the last run stopped; the checkpoint, message history,
  and LangGraph thread all persist in the DB ... so reviving a terminated instance is the same machinery as reviving
  a completed one". **PAUSED is deliberately excluded** (`:3346-3350`). **No supersession / binding-key state is
  consulted anywhere in the prelude.** VERIFIED.
  - `last_activity_at` + `version` bump: `instance_messaging.py:3513-3516` — at the `if instance:` level, i.e.
    **unconditional on every enqueue**, not only on the flip (VERIFIED, part 4 §0-C4; re-read).

**Layer 2 — claim.**
- `daemon/services/worker_pool.py:Worker.run:295` -> `TaskProcessor.claim_task`
  (`daemon/services/task_processor.py:1831`) -> `TaskRepository.claim_pending_task`
  (`daemon/repositories/task/repository.py:4217`).
- Claim gate — re-read this session (`daemon/repositories/task/repository.py:4822-4823`):

  ```sql
  4822  SELECT instance_id FROM instances
  4823  WHERE status IN (:status_paused, :status_terminated)
  ```

  **COMPLETED / ERROR / FAILED are NOT excluded.** VERIFIED. The in-code comment at
  `instance_messaging.py:4691-4697` says exactly this: "the claim gate excludes only PAUSED/TERMINATED so a
  COMPLETED root's report Task IS claimable".

**Layer 3 — the funnel (the actual turn).**
- `daemon/services/instance_messaging.py:InstanceMessagingService._process_message_with_tracking:4620` — contains the
  ONLY production `graph.astream` in the daemon. Re-read this session (`instance_messaging.py:6429-6430`):

  ```python
  6429  async with self._llm_semaphore:
  6430      async for event in graph.astream(graph_input, config, stream_mode=["updates"]):
  ```

  VERIFIED. Repo-wide search: the only other model-arming code is `daemon/services/long_tool_nudge.py:798` (and
  `:906`) `bare.ainvoke` = the wrapped tools node executing tools **inside** a live turn — re-read this session
  (`long_tool_nudge.py:793-798`: `return await bare.ainvoke(state, config)`) — **not** a turn-start. VERIFIED.
- Convergent drivers into the funnel (each wraps its work in the per-instance `ExecutionGate` lock —
  `daemon/services/execution_gate.py:ExecutionGateService.run:118`; gate instantiated `daemon/manager.py:2616-2617`;
  exposed `:4759-4776` — "The Execution Gate is the single owner of `graph.astream`"):
  1. `daemon/services/message_processing_pipeline.py:MessageProcessingPipeline.execute._do_process:458` ->
     `self._manager._process_message_with_tracking(...)` `:466-489` (the worker-pool claim path;
     `ProcessMessageProcessor.process` builds the pipeline at `daemon/services/task_processor.py:128`, `process` at `:354`).
  2. `daemon/manager.py:InstanceManager._resume_processing_background:17174` -> `_do_process` `:17249` ->
     `self._process_message_with_tracking(..., is_retry=True, message_source="cascade_resume", ...)` `:17285-17304`,
     under `self._execution_gate.run(...)` `:17309-17317`. Its own comment `:17273-17276`: "cascade_resume bypasses
     enqueue (this call goes directly to `_process_message_with_tracking`, not through `enqueue_message` ->
     task_processor -> ProcessingContext)".
- **Turn-start terminal reactivation backstop (the second unconditional revive site)** — top of
  `_process_message_with_tracking`, `daemon/services/instance_messaging.py:4685-4719`. Re-read this session
  (`:4699-4711`):

  ```python
  4705      # Best-effort fail-open: a failed flip never blocks the turn.
  4706      _reactivate = getattr(
  4707          self._manager, "_revive_terminal_instance", None
  4708      )
  4709      if _reactivate is not None:
  4710          try:
  4711              await _reactivate(instance_id)
  ```

  Comment `:4691-4697` names the bypassing lanes it covers: "the child-completion PROCESS_REPORT delivery Task ...,
  cascade-resume, and resume_processing_job - all converge on this funnel. At turn start a terminal row is flipped to
  RUNNING". **Fail-open** (`:4705`). VERIFIED.
- The row write — `daemon/manager.py:InstanceManager._revive_terminal_instance:13149`. Re-read this session
  (`:13230-13241`):

  ```python
  13230  if inst_row.status not in (
  13231      InstanceStatus.COMPLETED.value,
  13232      InstanceStatus.TERMINATED.value,
  13233      InstanceStatus.ERROR.value,
  13234      InstanceStatus.FAILED.value,
  13235  ):
  13236      return True
  13237  inst_row.status = InstanceStatus.RUNNING.value
  13240  inst_row.last_activity_at = now_utc_naive()
  13241  inst_row.version = (inst_row.version or 1) + 1
  ```

  Docstring `:13161-13170` (part 2): "the top of `_process_message_with_tracking` calls this for EVERY dispatched
  turn"; "The write is a ROW WRITE, not a revive decision: no revive budget is consumed and F7 revivable-terminal
  semantics are untouched. PAUSED is not in the terminal set — a paused row is never flipped here." VERIFIED.
- Resume scheduling: `daemon/manager.py:_schedule_explicit_handle_resume:16604` -> dedup vs in-flight graph task
  `:16677-16687` -> `asyncio.create_task(self._resume_processing_background(...))` `:17153-17165`.

## Q1(b) Caller census (non-test), by subsystem

**A. `manager.enqueue_message` sites (internal, no JobItem) — 36 sites:**
- Routers/API: `daemon/routers/messages.py:478` (PAUSED auto-resume fallback inside POST /instances/{id}/messages);
  `daemon/routers/answer_helper.py:531` (`_fallback_enqueue_or_raise:462`); `daemon/routers/instances.py:989`
  (POST /{id}/resume fallback, endpoint `resume_instance` `:900-901`).
- Tools: `daemon/tools/instance.py:5310` (send_message tool enqueue lane), `:1074` (`_auto_dispatch_first_turn` — NEW
  instance first turn), `:4589` + `:4803` (convene_council / convene_council_with_skill);
  `daemon/tools/instance_ops.py:1539` (instance_reclaim), `:1706` (instance_nudge);
  `daemon/tools/job_queue.py:3678` + `:3735` (job_inject); `daemon/tools/chart_tools.py:544`;
  `daemon/tools/compare_tools.py:517`.
- Services: `daemon/services/child_reports.py:1430` (`_fire_terminal_child_and_deliver` — bus watcher delivery);
  `daemon/services/watchover_service.py:695`, `:749`, `:1416` (cascade-resume enqueue fallbacks; `:1416` grep-verified,
  body not read); `daemon/services/instance_lifecycle.py:484` (pause/terminate bus-followup delivery; dead-letter gate
  `:472-480` when the parent is already terminal) + `:6376` (restart Pass-1 recovery);
  `daemon/services/job_processor.py:1319`, `:1425` (orphan PROCESSING job recovery: re-spawn + enqueue), `:1745`
  (job queue dispatch); `daemon/services/job_feedback_observer.py:5071` (job-driven dispatch, `work_id` binding);
  `daemon/services/report_delivery_recovery.py:4014` (mission-settled wake, busy-gated `:3986-4006`);
  `daemon/services/room_delivery.py:790`, `:866`, `:957`, `:1153` (room notifications, status-gated lanes);
  `daemon/services/waiting_children_watchdog.py:2319` (release wake), `:2367`, `:2417`, `:2936` (nudges; grep-verified);
  `daemon/services/error_reporting.py:1032` (child error report to parent);
  `daemon/services/long_tool_nudge.py:1471` (long-tool notice to parent);
  `daemon/services/memoir_keepsake_proposal_service.py:1227` (grep-verified);
  `daemon/manager.py:16472` (B2 WC-wake on silent resume); `daemon/utils.py:769` (`invoke_and_wait` — spawn+enqueue, NEW
  instance).
- `enqueue_message_job` sites (public, JobItem mirror) — 7: `daemon/routers/messages.py:762` (POST /messages normal
  path); `daemon/sources/adapters/scheduler.py:2674` (schedule-fire deferred lane; enclosing def name NOT FOUND — body read
  at `:2590-2694`, def above `:2400` not captured) + `:3620` (`_route_via_job_queue:3452`);
  `daemon/sources/registry.py:1607` (`SourceRegistry._handle_message:1157` — THE chat ingress for Discord/Telegram/Slack/
  WhatsApp; generic, source-agnostic); `daemon/tools/job_queue.py:2372` (job_continue);
  `daemon/services/husk_recovery.py:1732`; `daemon/services/job_queue_service.py:2745` (grep-verified).

**B. `resume_processing_job` sites (bypass the enqueue prelude; funnel via `_resume_processing_background`) — 14:**
`daemon/routers/messages.py:440` (PAUSED auto-resume), `daemon/routers/answer_helper.py:671` + `:824`,
`daemon/routers/instances.py:1054` + `:1096` (POST /{id}/resume), `daemon/api.py:717` (boot recovery),
`daemon/tools/job_queue.py:4247` + `:4277`, `daemon/tools/instance.py:6681` + `:6708` (resume_instance tool),
`daemon/services/watchover_service.py:657`, `daemon/services/instance_ops_service.py:254` + `:315`,
`daemon/services/question_pause_set.py:1082` + `:1126` (grep-verified call sites; `:1082` region read in doc context only).

**C. Boot passes that drive turns without any enqueue** — `daemon/api.py:4209-4236` wires
`continue_running_instances_after_restart` (`daemon/services/auto_continue_boot_pass.py:461` — re-read this session:
`async def continue_running_instances_after_restart(` at `:461`, VERIFIED), scheduling via
`manager._schedule_explicit_handle_resume` `:692`, and `sweep_orphaned_live_turns` (`:956`, schedules `:1147`).

## Q1(c) VERDICT — one function, and every bypass

**There is no single "start a turn" function; there are two convergent gates, and the load-bearing one is
`InstanceMessagingService._process_message_with_tracking` (`daemon/services/instance_messaging.py:4620`).**
- Every durable message dispatch funnels through `_prepare_enqueued_message` (`instance_messaging.py:2931`) — both
  `enqueue_message` and `enqueue_message_job` share it — so a fence there covers ~43 enqueue sites. But the resume
  family deliberately BYPASSES enqueue (`daemon/manager.py:17273-17276`).
- Every actual turn — enqueued OR resumed — passes through `_process_message_with_tracking` (the only
  `graph.astream`, `:6429-6430`). A supersession refusal placed at its top (beside the existing turn-start
  reactivation seam `:4685-4719`) covers every turn-start in the daemon, including boot auto-continue (which schedules
  `_schedule_explicit_handle_resume` -> `_resume_processing_background` -> the funnel).
- **Callers that reach the model WITHOUT passing through the funnel: NONE found that start an instance turn.** The
  only other model-arming code: (a) `long_tool_nudge.py:798`/`:906` `bare.ainvoke` = the ToolNode inside a live turn
  (VERIFIED not a turn-start); (b) title generation `daemon/services/title_generation.py:90-94` builds a dedicated LLM
  client (fire-and-forget title summarization, `:51-56`) — a model call ABOUT the instance, never an instance turn;
  (c) compaction `_maybe_compact_context` (`instance_messaging.py:2138`) runs inside a turn.
  **NOT FOUND**: any other `graph.astream` / `ainvoke` turn path.
- **Both existing gates are currently UNCONDITIONAL revive sites**: the enqueue prelude flip
  (`instance_messaging.py:3362-3383`) and the turn-start `_revive_terminal_instance` backstop
  (`instance_messaging.py:4706-4711` -> `daemon/manager.py:13149`). Neither reads any supersession, binding-key, or
  chat-identity state. `grep supersede|supersession` across `daemon/` returns only unrelated uses (snapshot
  supersession, graph-nudge "supersede in place", plan docs) — **the durable supersession record does not exist**
  (NOT FOUND; part-1 greps `07_supersede.txt`). VERIFIED by part 4 §B.3 as well.

## Q1(d) Paths that run the model with NO newly queued user message

1. **Boot auto-continue** (default ON, `ENSEMBLE_AUTO_CONTINUE_RUNNING_ON_RESTART`, kill-switch doc
   `auto_continue_boot_pass.py:83-94`): `continue_running_instances_after_restart:461` re-schedules every instance that
   was `status='running'` when the daemon died via `_schedule_explicit_handle_resume(silent=True)` — "the graph resumes
   from its last LangGraph checkpoint with no HumanMessage injection" (`:9-12`, `:27-29` RUNNING-only selection;
   PAUSED excluded `:31-34`; WC excluded `:44-50`). Sister pass `sweep_orphaned_live_turns:956` (RUNNING instance whose
   task row is gone -> synthetic-work_id silent resume `:1147`). **Supersession hazard: selection reads ONLY
   task/instance status; a superseded instance that was RUNNING at supersession time WILL be continued at next boot.**
   VERIFIED (part 1 + part 4 A.15; the selection body itself was read only via docstring — part 4 flags this as
   INFERRED for the non-running classes).
2. **Retry / stuck-message re-drive**: `MessageQueueRepository.find_retry_ready_messages:626` /
   `move_retry_ready_to_ready:641` / `reset_stuck_message_to_ready:599`
   (`daemon/repositories/message_queue/repository.py`); callers `daemon/services/message_queue_boot_recovery.py:96`
   (boot) and StaleTaskRecovery (`daemon/services/stale_task_recovery.py` — reaps stale turns and re-drives; terminal
   notifications via notify_work_watchers `:1230-1232`). A retried row re-claims and re-runs a full turn —
   re-execution of an EXISTING message, no new user message. VERIFIED (part 4 A.16).
3. **Watchdog synthesized turns**: `waiting_children_watchdog.py:2319` (release wake after N nudges), `:2367`/`:2417`
   (escalation nudges) — synthesized "continue"-class turns to WAITING_CHILDREN parents, priority 0. VERIFIED
   (part 4 A.17: three distinct durable wake shapes — hang notice / release / escalation, all metadata-tagged).
4. **B2 WC wake on silent resume**: `daemon/manager.py:16467-16495` — WC parent + silent=True ->
   `enqueue_message(..., "continue", source="system:resume_wake")`. VERIFIED (part 4 A.9).
5. **Watchover cascade fallbacks**: `watchover_service.py:695`/`:749` — enqueue "continue"/"resume" carrier turns when
   `resume_processing_job` returns None/raises. VERIFIED (part 1).
6. **Mission-settled wake**: `report_delivery_recovery.py:4008-4026` — "[system:mission-settled] re-evaluate your
   parked state" to a parked anchor (busy-gated `:3986-4006`). VERIFIED (part 4 A.18).
7. **Long-tool nudge wake**: `long_tool_nudge.py:1471` enqueues a notice turn to the PARENT while the child is mid-tool.
   Has a terminal-parent pre-refusal (AD-40, `:1443-1451`) AND a documented post-enqueue TOCTOU residual: "a parent
   that transitions to a terminal status DURING the enqueue commit is revived anyway" (`:1478-1489`). VERIFIED (part 1).
8. **In-turn drains (not standalone turns)**: `_drain_deferred_watchover_terminate` (`instance_messaging.py:2832`) and
   `_drain_pending_system_executions` (`:2895`) run inside `_process_message_with_tracking` (`:6730`, `:6736`).
   Compaction LLM call (`:2138`) likewise. VERIFIED (part 1).
9. **No proactive-idle-turn generator found**: `_record_proactive_skip`/`_set_proactive_escalation`
   (`instance_messaging.py:2506-2762`) only count skips and write sticky context metadata — **NOT FOUND**: any path
   that opens a turn on an idle/terminal instance unprompted. VERIFIED (part 1).
10. **HEAL-named paths: NOT FOUND as turn-starters** (part 4 A.19). `_heal_poisoned_checkpoint_tail:412` is called
    from INSIDE a live turn (`instance_messaging.py:6413`); `mission_strand_healer.heal_instance:507` contains **zero**
    `enqueue_message`/`enqueue_message_job` calls and reaches the choke point through the normal bus lane
    (`child_reports._process_child_completion_and_notify_parent(root_id, ...)`, `:772-774`). VERIFIED (part 4, grep).

## Q1(e) The binding-mapping table and its rotation writes

**The table.** `instance_mappings` — `daemon/repositories/source/models.py:InstanceMapping:138-176`:
`__tablename__ = "instance_mappings"` (`:140`); `UniqueConstraint("source_id", "external_user_id",
name="uq_instance_mappings_source_user")` (`:141-147`); `mapping_id` PK (`:149`), `source_id` FK→`source_configs.source_id`,
indexed (`:150`), `external_user_id` indexed (`:151`), `agent_instance_id` indexed (`:152`), `agent_id` (`:153`), `agent_dir`
(`:154`), `mapping_metadata` JSONB (`:156-159`), `last_message_at` (`:161`), `created_at` (`:162`). **There is NO status
column and NO `updated_at`** — the row carries no liveness state of its own. VERIFIED.

**The READ — how the binding's CURRENT instance is resolved.**
- `SQLModelSourceRepository.get_instance_mapping(source_id, external_user_id)` (`daemon/repositories/source/repository.py:1282-1293`)
  — an exact lookup on the unique key. VERIFIED.
- `InstanceMapper.get_mapping` (`daemon/sources/mapper.py:296-323`) turns the row into a dict; `_mapping_instance_exists`
  (`:248-294`) checks **EXISTENCE ONLY** — the in-memory `manager.instances` dict first (`:272-274`), then
  `instance_repo.get(...)` (`:283`), failing OPEN on a read error (`:284-294`). **No status is read anywhere.** The
  status-blind return is `mapper.py:477` (`return mapping["agent_instance_id"]`). VERIFIED.
- Consequence: a mapping pointing at a TERMINATED instance still resolves as "current" until the row is deleted or
  repointed. VERIFIED.

**The WRITES.**
- `create_instance_mapping` (`repository.py:1221-1280`) — an atomic dialect-aware upsert
  `INSERT … ON CONFLICT(source_id, external_user_id) DO UPDATE` (`:1257-1266`); the conflict SET replaces
  `agent_instance_id`, `agent_id`, `agent_dir`, `mapping_metadata`, `last_message_at` (`:1259-1265`) — **NOT `mapping_id`,
  NOT `created_at`** → an in-place repoint keeps the original row id and first-message timestamp. VERIFIED.
- `delete_instance_mapping(mapping_id)` (`repository.py:1330-1342`) — DELETE by PK in its own `Session` + commit (`:1332-1339`).
  VERIFIED.
- `update_mapping_last_message(source_id, external_user_id)` (`repository.py:1306-1328`) — bumps only `last_message_at`.
  VERIFIED.
- Writer call sites: the mapper's create-new path (`daemon/sources/mapper.py:528-536`; binding-key carry-forward
  `:497-526`); the self-alarm binding `create_instance_mapping(source_id=…, external_user_id=source_id,
  agent_instance_id=caller_instance_id, …)` (`daemon/tools/self_alarm.py:968-982`); the scheduler's fire path
  `mapper.get_or_create_instance(source_id=self.source_id, external_user_id=self.source_id, …)`
  (`daemon/sources/adapters/scheduler.py:3497-3519`); the REST relink `POST /api/sources/{source_id}/mappings`
  (`daemon/routers/mappings.py:143-150`, write at `:144`; the delete route `:190`). VERIFIED.
- Deleters: the mapper's force_new branch (`mapper.py:418`), the mapper's orphan cleanup (`:469`), the chat `/new`
  (`daemon/sources/registry.py:1258`), the REST delete (`routers/mappings.py:190`), source delete/GC
  (`repository.py:880`, `:1166-1170`). VERIFIED (the last two by the callers' list in the same repository module).

**`/new` — the ordered sequence and its transaction boundaries.** In `daemon/sources/registry.py`:
1. `:1249` reads `force_new = msg.metadata.get("force_new_instance", False)`. VERIFIED.
2. `:1254` reads the binding with `get_instance_mapping(source_id, msg.external_user_id)` — the CODE binding key is
   `(source_id, the raw msg.external_user_id)`. VERIFIED.
3. `:1258` `delete_instance_mapping(mapping_id)` — **the mapping is deleted FIRST**, in its own committed transaction
   (`repository.py:1332-1339`). VERIFIED.
4. `:1265` `await self._manager.terminate_instance(old_instance_id)` inside a `try` — **the failure is SWALLOWED**
   (`:1267-1268`, `logger.warning(f"Could not terminate old instance {old_instance_id}: {e}")`) and the flow continues.
   VERIFIED.
5. `:1321-1329` `mapper.get_or_create_instance(..., force_new=force_new, …)` — the mapping is already gone, so the
   mapper's force_new branch (`mapper.py:411-418`) is NOT taken; a new instance is spawned and the new mapping is written
   (`mapper.py:528-536`). VERIFIED.
6. `:1342-1347` the user payload: `"✨ Started new conversation! Your chat history has been reset."` (`:1344`) sent through
   `adapter.send(confirmation)`; the branch returns at `:1378` (`# Don't queue to agent`). VERIFIED.
- **The atomicity gap — FOUR separate commits, not one transaction:** mapping delete → terminate → spawn → mapping write.
  A crash between them leaves a binding with no target, or a live orphan with no binding. VERIFIED for the four
  independent commit boundaries (each writer owns its own `Session`); INFERRED as a crash-window claim.
- **Scope correction for the designer:** the chat `/new` deletes ONLY the CHAT source's `(source_id, external_user_id)`
  row. A self-alarm's binding is a DIFFERENT row keyed by `(schedule_id, schedule_id)` (`self_alarm.py:968-982`) — a chat
  `/new` does NOT release a schedule bound to the old chat instance. VERIFIED.

**BASELINE (mandatory — what a non-superseded binding observes at rotation).**
- `/new`: BEFORE = one `instance_mappings` row `(source_id, external_user_id, agent_instance_id=old)`; AFTER = one row
  with `agent_instance_id=new`, a NEW `mapping_id` and a fresh `created_at` (because the row was deleted first —
  `registry.py:1258`), `last_message_at` refreshed, and `mapping_metadata` rebuilt from `extra_mapping_metadata` plus the
  three carried binding keys (`mapper.py:497-526`). The old instance's status transitions via `terminate_instance` — or
  STAYS AS-IS if the terminate exception is swallowed (`registry.py:1267-1268`). The user receives the confirmation string
  above (`:1344`); the log lines are `"🗑️ Deleted existing mapping for /new …"` (`:1259-1262`), `"Terminated old instance: …"`
  (`:1266`) or `"Could not terminate old instance …"` (`:1268`), and `"✅ Sent /new confirmation to user …"` (`:1348`).
  VERIFIED.
- A non-`/new` first message: the mapping row is ABSENT before and present after; the old instance (if any) is untouched;
  no user-visible payload; an info log (logger.info) `"Created instance mapping: mapping_id=…, agent_instance_id=…"`
  (`mapper.py:538-541`). VERIFIED.

---

# Q2 - SURFACE TABLE

## Q2.0 The shared baseline legend (choke-point observables TODAY)

Everything below is the **choke-point observable set** that the baseline column refers to. Every row of the baseline
column is a *pin candidate*: if a fence changes any of these for a NON-superseded instance, the change is a defect.
(part 4 §0, citations carried intact; C2/C3/C4/C8/C9 re-read this session.)

| # | Choke-point observable TODAY | Citation | Tag |
|---|---|---|---|
| C1 | `_prepare_enqueued_message` writes the atomic trio: a `MessageQueue` row **unconditionally**, a `Task` row **conditionally** (skipped only by the deferred-pause marker guard -> `ctx.task_id is None`), and a `MESSAGE_RECEIVED` event; then commits. | `daemon/services/instance_messaging.py:2949-2970` (docstring), `:3165`+`:3193` (`MessageQueue(...)`/`session.add`), `:3297`+`:3321` (`Task(...)`/`session.add`), `:3523-3530` (event) | VERIFIED |
| C2 | **Status flip**: `if instance.status in (IDLE, WAITING_CHILDREN) or is_terminal_revival: instance.status = RUNNING`; terminal set = `COMPLETED, TERMINATED, ERROR, FAILED`; **PAUSED is explicitly excluded**. | `daemon/services/instance_messaging.py:3362-3377` (re-read this session), exclusion comment `:3346-3350` | VERIFIED |
| C3 | **Revive log line**: `f"Reactivating terminal instance {instance_id[:8]}... (was {previous_status}) for new message{suffix}"` (INFO). | `daemon/services/instance_messaging.py:3378-3383` | VERIFIED |
| C4 | **Every enqueue bumps the instance row**: `instance.last_activity_at = now_utc_naive()` and `instance.version = (instance.version or 1) + 1` — at the `if instance:` level, i.e. **unconditional**, NOT inside the flip branch. | `daemon/services/instance_messaging.py:3513-3516` (re-read this session; indent = sibling of `:3371`/`:3378`) | VERIFIED |
| C5 | **Fresh-episode reset** on revive-from-COMPLETED: only when `priority == 1 AND msg_type == HUMAN` -> `attestation_denied_count = 0`, `completion_gate_escalated = False`, `attestation:denial_epochs = []` (metadata reassigned, not mutated), + `mint_revive_epoch_fail_open`. Internal reports / agent-to-agent messages do NOT reset the counter. | `daemon/services/instance_messaging.py:3416-3452`, `:3504-3512` | VERIFIED |
| C6 | **Return payload** of `enqueue_message`: `AsyncMessageResult(message_id, instance_id, status="queued", job_id=ctx.work_id, queued=ctx.task_id is not None, not_queued_reason=ctx.not_queued_reason)`. `status` is ALWAYS the literal `"queued"`. | `daemon/services/instance_messaging.py:3752-3772` | VERIFIED |
| C7 | **Post-commit side effects**: SSE `live_hub.stream_status_change(instance_id, RUNNING, agent_id)` **only if** `ctx.status_changed_to_running`; then `_maybe_trigger_title_generation(instance_id, message, ctx.is_idle_to_running)`; then `safe_notify_all_pools(manager, site_label="instance_messaging")` (the worker-pool wake). | `daemon/services/instance_messaging.py:3700-3703`, `:3707-3709`, `:3729-3732` | VERIFIED |
| C8 | **Turn-start backstop (the second, unconditional revive site)**: at the top of `_process_message_with_tracking`, `await self._manager._revive_terminal_instance(instance_id)` — best-effort, fail-open. | `daemon/services/instance_messaging.py:4685-4711` (re-read this session) | VERIFIED |
| C9 | `_revive_terminal_instance` row write: `status=RUNNING`, `last_activity_at=now_utc_naive()`, `version=(version or 1)+1`, `updated_at`, explicit `session.commit()`; log `"_revive_terminal_instance: revived terminal parent {id[:8]}... {status} -> RUNNING"`. **No SSE, no audit row, no pool notify** in this path. Returns `True` (revived or not needed) / `False` (missing row / write failed). | `daemon/manager.py:13149-13181` (docstring), `:13205-13212` (terminal set), `:13224-13255` (write + log; re-read this session `:13230-13250`) | VERIFIED |
| C10 | `original_source` is **write-once**: stored only if unset and only if the source does not start with `internal_`; later messages log `"original_source already set"` and skip. | `daemon/services/instance_messaging.py:4845-4864` | VERIFIED |
| — | **The claim gate**: `claim_pending_task` excludes only `PAUSED` and `TERMINATED` instances (`daemon/repositories/task/repository.py:4822-4823`) — `COMPLETED`/`ERROR`/`FAILED` rows are claimable. | re-read this session | VERIFIED |
| — | **What does NOT re-arm on a revive**: dependency-watcher re-arm is a **RESUME-only** mechanism. `_rearm_cancelled_watchers_for_resumed` (`daemon/services/instance_lifecycle.py:4179`) runs per resumed node inside `resume_instance_cascade` (called at `:4608`); candidates are `state='CANCELLED' AND enqueued_at IS NULL` for the resumed parent (`daemon/repositories/dependency_bus/repository.py:917-928`); the write is a rowcount-guarded `CANCELLED -> PENDING` (`:930-974`). Kill-switch `ENSEMBLE_WATCHER_REARM_ON_RESUME`, default ON (`daemon/services/instance_lifecycle.py:259-300`). **A terminal revive does NOT re-arm any watcher.** | part 4 §0 | VERIFIED |

## Q2.1 Surfaces that can START a turn on an EXISTING instance

Numbering is the briefed numbering (1,2,3,5,6,9,10,11,13); extras are labelled **ADDED**. Sibling surfaces 4/7/8 are
listed only as "where they ENTER the choke point" (Q2.2). Each row: **target-state class** x **what happens TODAY**.
The last column is the **mandatory baseline column** (addendum (a)) — the exact observable behaviour today for a
NON-superseded instance, to be pinned.

### 1. Job-event / watch delivery (`[JOB_EVENT]`)

`daemon/services/work_notifier.py:notify_work_watchers:658` -> enqueue at `:1571-1575` (re-read this session:
`await instance_manager.enqueue_message(instance_id=watcher.instance_id, message=notification, source=_job_event_source(work_id, status))` at `:1571-1574`).

| target-state class | TODAY on COMPLETED/TERMINATED (free revive?) | state it reads | passes the choke point? | TODAY on a non-superseded instance — baseline to pin |
|---|---|---|---|---|
| idle | idle -> RUNNING (C2) — free revive of a NON-terminal row | watcher rows + work status; NO target-status check pre-enqueue (only delivery-once ledger/CAS claim) | YES (`enqueue_message`) | caller gets an **int** = number of watchers notified (`:1576`); per-watcher enqueue result ignored; C1+C4+C7; delivery ledger row `_record_work_delivered(work_id, watcher.instance_id)` **only for terminal statuses** (`:1595-1596`); detector: return count + `instances.status` |
| running | running -> running (no flip) | same | YES | same int; C1+C4+C7 but **no** `stream_status_change` (because `status_changed_to_running` is False); detector: return count |
| waiting_children | waiting_children -> RUNNING (C2) | same | YES | same int; C1+C4+C7; detector: return count + status |
| paused | paused -> paused (**no flip**, C2 exclusion) | same | YES | same int; the message is queued and a Task row is created, but the claim gate blocks the turn (`task/repository.py:4822-4823`); C1 + C4; detector: `instances.status` unchanged + a PENDING `task` row exists |
| completed / terminated / error / failed | terminal -> RUNNING (**free revive**, C2+C3) | same | YES | same int; the "Reactivating terminal instance" INFO line fires; C1+C3+C4+C5+C7; detector: that INFO log + status |
| enqueue failure (any class) | no transition | — | — | **the watcher row is re-inserted** (S15 compensation) -> at-least-once, never silent loss; watcher row back to PENDING + a log warning; detector: presence of the watcher row after the call |

Message text carried to the instance: `f"[JOB_EVENT] Job {work_id[:8]}... {status_display}"` + `"  Agent: {agent_id}"`
(+ `Progress:` / `Result:` / `Error:` lines) — `work_notifier.py:641-655`. VERIFIED.

### 2. instance_nudge (agent tool)

`daemon/tools/instance_ops.py:instance_nudge:1603`; lane split `:1698-1708` (live graph -> `set_injection` `:1701`;
else enqueue `:1706`); dry-run reports `would_revive` `:1654`/`:1674`.

| target-state class | TODAY on COMPLETED/TERMINATED (free revive?) | state it reads | passes the choke point? | TODAY on a non-superseded instance — baseline to pin |
|---|---|---|---|---|
| (pre-choke, all classes) | — | — | — | refusals return the `_refusal(label, code, message)` string: `reason-required` (`:1613-1614`), `message-required` (`:1615-1616`), `instance-not-found` (`:1651-1652`), `self-surgery-refused` (`:1638-1649`, verbatim "an act tool never operates on its own session"); **no row writes**; detector: the refusal code string |
| dry-run (any class) | no transition | `_target_state` status read `:1650` | — | JSON `{"dry_run": true, "action": "instance_nudge", "target", "status", "message", "would_revive": <bool>, "audit_preview_row", "note": "NO mutation happened (dry-run)"}` + `"\nNO mutation happened (dry-run)"` (`:1666-1681`); `would_revive = status in {completed,terminated,error,failed}` (`:1653-1654`); audit **preview** row only; detector: the `would_revive` key + the dry-run note |
| running **with** a live graph task | running -> running; **NO new turn** | in-memory `_graph_tasks` `:1698` | NO (injection lane) | the nudge takes the **injection** lane: `manager.set_injection(target_id, message, source=...)` (`:1698-1704`); RAM-FIFO entry only; no MessageQueue/Task row; no status change; detector: `manager._graph_tasks[target]` present => injection, not enqueue |
| running **without** a live graph task | running -> running | same | YES (enqueue lane `:1706-1708`) | C1+C4+C7; detector: a `message_queue` row appears for a "running" target |
| idle | idle -> RUNNING (C2) | status | YES | tool result string (post-act); C1+C2+C4+C7; detector: status |
| waiting_children | waiting_children -> RUNNING (C2) | status | YES | tool result string; C1+C2+C4+C7; detector: status |
| paused | paused -> paused (**no refusal in this tool**, no flip) | status | YES (rows written, turn not claimable) | tool result string; the message is queued, not claimable; C1 (MessageQueue + Task) + C4; the claim gate blocks the turn; detector: status unchanged + PENDING task row |
| completed / terminated / error / failed | terminal -> RUNNING (free revive, C2+C3) | status | YES | `would_revive: true` in dry-run; post-act result string; C1+C2+C3+C4+C5+C7; detector: the `"Reactivating terminal instance"` INFO line |

Audit tier: Tier-2 write-ahead row (`write_audit_ahead` `:1684-1691`), settled after the act; a mid-act failure leaves
the row at `pending` (`:1710-1712`). VERIFIED.

### 3. instance_reclaim (agent tool)

`daemon/tools/instance_ops.py:instance_reclaim:1447`; terminal-only gate `:1470-1500`; audited `:1527-1537`; enqueue `:1539`.

| target-state class | TODAY on COMPLETED/TERMINATED (free revive?) | state it reads | passes the choke point? | TODAY on a non-superseded instance — baseline to pin |
|---|---|---|---|---|
| idle / running / waiting_children / paused | **none — REFUSED** (the tool's purpose is the opposite) | terminal set {completed,terminated,error,failed} `:1470` | NO (refused pre-choke) | refusal code `target-not-terminal` with the long D-20 copy naming `instance_terminate(dry_run=True)`, `instance_health`/`instance_get`, `instance_mark(marker='park')`, and the F9 hazard "a nudge DISPATCHES a context-free turn" (`:1470-1500`, copy at `:1576-1583`); **no row writes** (dry-run writes an audit *preview* row only); detector: the refusal code `target-not-terminal` |
| completed / terminated / error / failed | terminal -> RUNNING (free revive) — "The message IS the revival record" `:1566-1570` | same | YES | dry-run JSON `{"dry_run": true, "action": "instance_reclaim", "target", "status", "message", "audit_preview_row", "note": "NO mutation happened (dry-run)"}` (`:1512-1526`); act result JSON `{"revived": <bool>, "action": "instance_reclaim", "target", "message_delivered", "audit": "committed (Tier-2 write-ahead)"}` (`:1552-1560`); C1+C2+C3+C4+C5+C7; Tier-2 audit row written BEFORE the act (`:1529-1537`), settled `"committed"` after (`:1550-1551`); detector: the `"revived": true` key + the audit row outcome |

### 5. Child-report -> parent wake (RDRS orphan lane)

`daemon/services/report_delivery_recovery.py:_try_revive_terminal_parent:1744` -> `manager._revive_terminal_instance`
called at `:1818-1823` (re-read this session: `asyncio.run_coroutine_threadsafe(self._manager._revive_terminal_instance(parent_id), self._get_event_loop()).result(timeout=8.0)` at `:1818-1822`).

| target-state class | TODAY on COMPLETED/TERMINATED (free revive?) | state it reads | passes the choke point? | TODAY on a non-superseded instance — baseline to pin |
|---|---|---|---|---|
| terminal parent, **live tree root** | terminal -> RUNNING (row write, NOT via enqueue) | recipient status + ancestor-root terminality (`:1831 _ancestor_root_is_terminal`) | REVIVE bypasses enqueue (direct manager seam); the delivery then enqueues | the method returns `True` (bool); sweep counter `orphan.recovered` increments; INFO log `"_revive_terminal_instance: revived terminal parent ... -> RUNNING"`; **row write only** (C9): status/last_activity_at/version/updated_at + commit — **no** MessageQueue/Task row, **no** SSE, **no** pool notify, **no** audit row; detector: the INFO line + `instances.version` bump |
| terminal parent, **terminal tree root** | **none — SUPPRESSED** (`:1795-1808`) | same | — | returns `False`; WARNING `"sweep suppressed_root_terminal: recipient=... is terminal AND its tree root ... is TERMINAL — revival suppressed ..."`; the row is held **DEFERRED** (not dead-lettered); counter `suppressed_root_terminal` (`:578`, `:594`); detector: that counter / WARNING line |
| non-terminal parent | none (no revival needed) | same | — | `_revive_terminal_instance` returns `True` ("no revival needed") (`manager.py:13213-13217`); no row write; detector: the return value |
| missing row | none | same | — | returns `False` + WARNING `"... not found in DB"` (`manager.py:13199-13204`); detector: the return value |

Sweep-level observable: per-lane dicts `{"deferred": {"recovered", "skipped_busy", "busy_check_failed", "already_recovered", "errors"}, "orphan": {"recovered", "skipped_busy", "busy_check_failed", "orphan_disposition", ...}}` plus `total_recovered` (`report_delivery_recovery.py:326-332`, `:767-778`). VERIFIED.

### 6. DependencyBus follow-up -> parent

fire: `daemon/services/dependency_bus.py:fire_for_terminal_child:1921` ("The bus does NOT enqueue" `:1971-1975`);
deliver: `daemon/services/child_reports.py:_fire_terminal_child_and_deliver` (claim `:1403`; enqueue `:1430-1435`,
re-read this session: `await self._manager.enqueue_message(instance_id=fu.target_instance_id, message=fu.message, source=fu.source, metadata=...)` at `:1430-1435`; stamp `:1474-1476`); restart recovery: `daemon/services/instance_lifecycle.py:484` (dead-letter gate `:472-480` parent-terminal) + `:6376` (Pass-1).

| target-state class | TODAY on COMPLETED/TERMINATED (free revive?) | state it reads | passes the choke point? | TODAY on a non-superseded instance — baseline to pin |
|---|---|---|---|---|
| idle parent | idle -> RUNNING (C2) | bus watcher rows (source_task_id/target_instance_id keys, `dependency_bus/repository.py:691-751`) | YES (enqueue_message) | no direct return value to the caller; the enqueue result's `message_id` is collected into `_enqueued_targets` (`child_reports.py:1461-1466`); C1+C2+C4+C7; the bus watcher row goes PENDING->FIRED (exactly-once, rowcount-guarded) and is stamped `enqueued_at`; detector: the watcher row state (FIRED + `enqueued_at` set) + the parent's status |
| **waiting_children parent** (the lost-parent-wake class) | waiting_children -> RUNNING (C2) — **this is the wake** | same | YES | same; C1+C2+C4+C7 — the durable MessageQueue+Task rows are what actually wake it (`safe_notify_all_pools`, C7); detector: the PENDING->FIRED watcher transition + the parent's status flip + the new `task` row |
| completed / terminated / error / failed parent | terminal -> RUNNING (free revive, C2+C3) | same | YES | same; C1+C2+C3+C4+C5+C7; detector: the `"Reactivating terminal instance"` INFO line |
| paused parent | paused -> paused (no flip) | same (PAUSED-only skip in the sibling helper `_emit_terminal_via_bus` `:1065-1072`) | YES (rows written, turn not claimable) | same; C1 (rows written) + C4; the claim gate defers the turn; detector: status unchanged |
| enqueue failure | none | same | — | log WARNING: the row **stays FIRED and unstamped**, so the wake is **DEFERRED** to the next Pass-1 recovery — the delivery marker does not block that path (`:1441-1459`); detector: `dependency_watchers.enqueued_at IS NULL` |

**What re-arms on revive**: *nothing at the bus level* — the watcher row is FIRED and stamped; dependency-watcher
re-arm is the RESUME-only mechanism (Q2.0 legend). **What wakes an idle / waiting-children root**: the durable enqueue
(C1) + the pool notify (C7). VERIFIED.

### 9. Answers: instance_answer / POST /answer / job_answer + cascade resume

tool: `daemon/tools/instance_ops.py:instance_answer:2089` -> `answer_questions_via_instance` (`daemon/routers/answer_helper.py`);
HTTP: POST /api/instances/{id}/answer + /api/jobs/{work_id}/answer (`answer_helper.py:5-7`); job tool:
`daemon/tools/job_queue.py:job_answer:3772` (same helper `:3783`); routes: `manager.resume_processing_job:15975`
(answer_gate_existing_turn `:16083-16098`, report_or_external_resume `:16124-16139`, deferred-report recovery `:16178-16275`
incl. terminal-parent revive `:16208`, F2 pending-redrive `:16331-16357`, B2 WC wake `:16467-16495`).

| target-state class | TODAY on COMPLETED/TERMINATED (free revive?) | state it reads | passes the choke point? | TODAY on a non-superseded instance — baseline to pin |
|---|---|---|---|---|
| asker terminal **at delivery time** (TOCTOU) | none — **HTTP 410 REFUSED** (unless ERROR/FAILED by design) | asker status re-read | NO (refused pre-choke) | HTTP **410** with `ErrorCodes.ANSWER_TARGET_TERMINAL` and details `{"instance_id", "status", "resume_route": "defect3_refused_terminal"}`; message: "... became {status!r} while the answer was being delivered (terminal TOCTOU, Defect-3 fallback) — the answer was stored but cannot be injected; refusing to enqueue onto (or revive) a terminal asker." (re-read this session, `answer_helper.py:509-529`); the answer IS stored; detector: HTTP 410 + `resume_route` |
| asker live (fallback lane) | asker status unchanged unless terminal | suspension handles | MIXED (fallback -> enqueue) | fallback `enqueue_message(source="api_answer_fallback")` (`:531-535`) -> `job_result = {"status": "enqueued_as_fresh_message", "message_id", "job_id", "instance_id", "route": "api_answer_fallback"}`; `resume_route` = `"revived_error_target"` (ERROR/FAILED asker) or `"enqueue_as_fresh_message"` (`:536-545`); C1+C2+C4+C7; detector: the `route`/`resume_route` strings |
| resume target PAUSED / suspended | paused -> running (cascade) | question pack status, write-pause flag, suspension handles | via the funnel (resume) | `resume_processing_job` returns one of four documented outcomes — `answer_gate_existing_turn`, `report_or_external_resume`, `internal_child_noop`, or `None` for `invalid_or_missing_handle` (`:15995-16018`) — `None` is the "no fabrication" outcome; detector: the returned dict's `status` |
| target **terminal** (F2 pending-redrive leg) | none — REFUSED | instance status (re-read) | NO | INFO log `"[RESUME] instance=... pending task ... skipped — instance is terminal (...); the boot reconciler / wipe owns that shape"` (re-read this session, `manager.py:16346-16357`); **no** task claim, **no** turn; no row write; detector: that INFO log line |
| target **terminal** (deferred-report leg) | terminal -> RUNNING (revive) | deferred row | NO for the revive (manager path); the delivery still passes the funnel | INFO `"[RESUME] deferred row ... parent ... revived terminal->RUNNING"` (`:16220-16225`); on failure `"terminal revival failed; structured log only (NEVER silent)"` (`:16212-16218`); C9 row write + the deferred row transitions DEFERRED->PENDING (`:16227-16230`); detector: the `"revived terminal->RUNNING"` log |
| target **waiting_children** (B2 WC wake) | waiting_children -> RUNNING (C2) | instance status | YES (enqueue) | returns `{"instance_id", "job_id", "message_id", "status": "wake_enqueued"}`; message = the resume text or `"continue"`; source `"system:resume_wake"`, priority 0 (`:16467-16495`); C1+C2+C4+C7; detector: `status == "wake_enqueued"` |

### 10. job_continue

`daemon/tools/job_queue.py:job_continue:2092`; terminal-work gate `:2171-2178`; in-flight gate `:2290-2295`; FAILED
revive-once refusal `:2333-2341`; enqueue_message_job `:2372`.

| target-state class | TODAY on COMPLETED/TERMINATED (free revive?) | state it reads | passes the choke point? | TODAY on a non-superseded instance — baseline to pin |
|---|---|---|---|---|
| work not found | none — REFUSED | work record | NO | `{"error": "Job {id} not found"}` (`:2121-2122`); detector: the `error` key |
| work soft-deleted (JobItem only) | none — REFUSED | work record | NO | `{"error": "Job {id} has been deleted and cannot be continued"}` (`:2160-2161`); detector: `error` |
| work not terminal | none — REFUSED | work record | NO | `{"error": "Job {id} is not in a terminal state (current: {status}). Only terminal jobs (completed/settled/failed/cancelled/dead_letter/orphaned_no_task) can be continued."}` (`:2171-2178`); detector: `error` |
| work `job_type='message'` | none — REFUSED | work record | NO | `{"error": "job_continue is not supported for message-type jobs (job_id=..., job_type='message'). Use send_message(instance_id=..., message=...) ..."}` (`:2227-2235`); detector: `error` |
| instance **terminated / error** | none — REFUSED | instance status | NO | `{"error": "Instance is {status} — spawn a new instance instead"}` (`:2253-2257`); detector: `error` |
| instance **paused** | none — REFUSED | instance status | NO | `{"error": "Instance is paused — unpause it first"}` (`:2258-2259`); detector: `error` |
| instance has a live task (PENDING/RUNNING/PAUSED) | none — REFUSED | task rows | NO | `{"error": "Instance {id} has a task still in flight — wait for it to complete first"}` (`:2294-2295`); detector: `error` |
| instance **failed**, budget already consumed | none — REFUSED | in-memory revive counter `:2334` | NO | `{"error": "Refused: Instance '{id}' has already been revived once and failed again. Spawn a replacement instance instead."}` (`:2333-2341`); the budget is NOT consumed by a refusal; detector: `error` |
| instance **completed** (give-more-work flow) | completed -> RUNNING (**free revive**, "the designed give-more-work continue flow" `:2301-2304`) | work record terminality (`work_status.is_terminal`), instance status | YES (`enqueue_message_job`) | `{"old_job_id", "instance_id", "message_id", "new_job_id", "status"}` where `status` is the literal `"queued"` (`:2435-2441`); C1+C2+C3+C4+C5+C7 + a **new mission epoch** (`mint_continuation_epoch_fail_open`, `:2367-2371`); the revive budget is NOT consumed; detector: `status == "queued"` + `new_job_id` |
| instance **failed**, first continue | failed -> RUNNING (free revive) | same | YES | same success dict; the budget IS consumed after the successful enqueue (`:2429-2432`); detector: `status == "queued"` + the in-memory revive counter |

### 11. resume_instance (agent tool)

`daemon/tools/instance.py:resume_instance:6629`; pending-question guard `:6644-6662`; resume_processing_job `:6681-6685`;
cascade `:6701`; silent children `:6708-6712`.

| target-state class | TODAY on COMPLETED/TERMINATED (free revive?) | state it reads | passes the choke point? | TODAY on a non-superseded instance — baseline to pin |
|---|---|---|---|---|
| pending question pack | none — REFUSED | question pack status | NO | `{"error": "instance has a pending question; answer it via job_answer(work_id) instead of resume_instance", "resumed": false, "instance_id": id}` (`:6655-6662`); no service call, no cascade, nothing enqueued; detector: the `error` key |
| writes paused (migration) | none — REFUSED | write-pause flag | NO | `{"error": "Writes are paused for database migration", "resumed": false}` (`:6665-6666`); detector: `error` |
| unknown instance | none — REFUSED | — | NO | `{"error": "Instance not found: {id}", "resumed": false}` (`:6668-6671`); detector: `error` |
| access denied | none — REFUSED | project access | NO | the access-deny dict from `_check_instance_project_access` (`:6674-6676`); detector: `error` |
| paused target + lineage | paused -> running (DB-only cascade) | suspension handles | via the funnel (resume) | `{"resumed": true, "resumed_ids": [...], "skipped_ids": [...], "target_id", "resume_results": {...}}` (+ optional `"reason"`) (`:6717-6726`); `resume_results` statuses are **verbatim** from the service: `resuming`, `silent_resume`, `wake_enqueued`, `wake_failed`, `pending_redrive`, `already_resuming`, `deferred_report_recovery`, `no_active_job` (`:6742-6760`); cascade DB flip + **dependency-watcher re-arm** (`instance_lifecycle.py:4179`, called `:4608`) + task-row re-arm; `resume_processing_job` may enqueue a wake turn for a WC parent; detector: `resume_results[...]["status"]` |
| terminal target | normally **skipped** (idempotent, `skipped_ids`) — but the deferred-report leg **can** revive it (row 9) and the F2 leg **refuses** it | instance status | MIXED | `skipped_ids` contains the id; or the F2 INFO log; detector: `skipped_ids` |

### 13. HTTP messages API + internal follow-ups

POST /instances/{id}/messages: `daemon/routers/messages.py:214` (`async def send_message`); PAUSED -> cascade `:413-450`;
RUNNING + live-graph -> RAM-FIFO injection `:582-584` + `:621`; everything else -> `enqueue_message_job` `:762`
(comment `:729-735`); resume endpoint `daemon/routers/instances.py:900` (calls `:1054`/`:1096`, fallback `:989`).

| target-state class | TODAY on COMPLETED/TERMINATED (free revive?) | state it reads | passes the choke point? | TODAY on a non-superseded instance — baseline to pin |
|---|---|---|---|---|
| paused | paused -> running (cascade resume) | instance status + `has_live_graph_task` (DEFECT-A guard `:570-581`) | via the funnel (resume) | **HTTP 200** with body `{message_id, role: "user", content, thinking: null, thinking_extracted: null, tool_calls: null, images: null, created_at, "auto_resumed": true, "resume_info": {resumed, resumed_ids, skipped_ids, target_id, resume_results}}` (`:524-548`); the target's message is delivered via `resume_processing_job`, falling back to `enqueue_message(source="api_resume_fallback")` (`:478-495`); cascade resume + watcher re-arm; fallback -> C1+C4; detector: `auto_resumed: true` + `resume_info.resumed_ids` |
| running **with** a live graph task | running -> running; **NO new turn** | same | NO (injection) | **HTTP 202** with body `{status: "injected", instance_id, content, timestamp, created_at, pending_count, message_id}` (`:709-727`); SSE `injection_pending` + a POST-time `user_message` echo; RAM-FIFO entry only; detector: `status == "injected"` + HTTP 202 |
| running **without** a live graph task | running -> running | same | YES (enqueue branch) | falls through to the enqueue branch -> **HTTP 200** `MessageResponse`; C1+C4+C7; detector: HTTP 200 + a `message_queue` row |
| idle / waiting / queued | idle->RUNNING, waiting_children->RUNNING | status | YES | **HTTP 200** `MessageResponse`: `{message_id, role: "assistant", content: "", thinking, thinking_extracted, tool_calls, images, created_at, job_id, queued}` + `auto_resumed: false`, `resume_info: null` (`:803-823`); C1+C2+C4+C7; detector: HTTP 200 + the `queued` key |
| completed / error / failed / terminated | terminal -> RUNNING (free revive, C2+C3) — the router comment `:729-735` says "IDLE / WAITING / QUEUED / COMPLETED / ERROR / FAILED / TERMINATED all fall through" | status | YES | same 200 `MessageResponse`; C1+C2+C3+C4+C5+C7; detector: HTTP 200 + the "Reactivating terminal instance" log |

### ADDED surfaces found by the investigators

**ADDED-A. agent `send_message` (the busiest agent-to-agent wake).**
`daemon/tools/instance.py:_route_send_message:1634` -> act at `:5310`. Reads ONLY `manager.get_instance_info(target).status`
(`:1706`, `:1714`); "enqueue-revive" for COMPLETED/TERMINATED/ERROR/FAILED (`:1666-1672`, "which already revives the
instance via `_prepare_enqueued_message`"). Revive-once guard: refusal `:5296-5302`
(`manager.get_agent_tool_revive_count >= 1`), IN-MEMORY counter ("daemon restart resets it" `:5261-5262`), and
COMPLETED/TERMINATED revives are deliberately GRANTED without consuming the budget (`:5274-5281`).

| target-state class | TODAY on COMPLETED/TERMINATED (free revive?) | state it reads | passes the choke point? | TODAY on a non-superseded instance — baseline to pin |
|---|---|---|---|---|
| paused | none — REFUSED | status | NO | verbatim: "Instance '{id}' is PAUSED. Paused instances cannot receive messages; delivery is rejected to respect the pause (operator/lifecycle intent). Wait for it to be resumed via the API/UI, or proceed with other work." (`:5074-5081`); detector: the refusal sentence |
| running (injection-eligible) | running -> running; **NO new turn** | status + graph task | NO (injection) | the tool result is the generic "Message queued and sent to ..." text; RAM-FIFO entry; detector: the **absence** of a `message_queue` row (`:5091-5100`) |
| running but the queue is busy | none — REFUSED | pending/processing counts | NO | "ERROR: Instance '{id}' already has a message in progress. Pending: {n}, Processing: {n}. Please wait for the current message to complete before sending another. Plain sends can inject mid-turn; load_skill requires the target to be free." (`:5249-5254`); detector: the `ERROR:` prefix |
| running but graphless | running -> running | status | YES (enqueue lane) | downgrade to the enqueue lane, log field `routed_via="enqueue_graphless_guard"` (`:5061-5066`); C1+C4; detector: the log field |
| idle / waiting / queued / waiting_children | idle->RUNNING / waiting_children->RUNNING | status | YES | generic tool result; C1+C2+C4+C7; detector: status |
| completed / terminated | terminal -> RUNNING (free revive) | status | YES | the result text is prefixed `"Instance was {prior_status} — revived and message dispatched. "` (`:5363-5367`); C1+C2+C3+C4+C5+C7; detector: the prefix |
| error / failed, budget already consumed | none — REFUSED | in-memory counter | NO | "Refused: Instance '{id}' has already been revived once and failed again. Spawn a replacement instance instead." (`:5296-5302`); the counter is NOT consumed by a refusal; detector: the `Refused:` sentence |
| error / failed, first revive | terminal -> RUNNING | status | YES | generic text; the counter IS consumed **after** the successful enqueue (`:5327-5330`); the counter is **in-memory** (a daemon restart resets it, `:5261-5262`); C1+C2+C3+C4+C5+C7 + the revive counter; detector: the counter |
| (post-enqueue, all enqueue lanes) | — | — | — | `_register_child_completion_watcher` arms a DependencyBus watcher **only when the target is a child of the sender**; its failure returns a well-formed error result (`:5354-5358`); detector: the watcher row |

**ADDED-B. boot auto-continue (two passes)** — `daemon/services/auto_continue_boot_pass.py:continue_running_instances_after_restart:461`,
`:sweep_orphaned_live_turns:956`; wired at `daemon/api.py:4209-4236`.

| target-state class | TODAY on COMPLETED/TERMINATED (free revive?) | state it reads | passes the choke point? | TODAY on a non-superseded instance — baseline to pin |
|---|---|---|---|---|
| running (the selected class) | running -> running (checkpoint continuation, **no new user message**) | status='running' + task row | via the funnel (silent resume) | `ContinueResult` counters: `scheduled`, `candidates`, `skipped_kill_switch`, `skipped_no_boot_epoch`, `errors`, `auto_continue_mode`, `auto_continue_raw_env`, `duration_seconds`; per-candidate INFO log `"[BOOT_CONTINUE] instance=<id8> work_id=<wid8> epoch=<iso>"` (`:520-526`); `mark_task_auto_continued(task.id, boot_epoch)` CAS stamp; the graph resumes from the checkpoint (no MessageQueue row); detector: the `scheduled` counter + the `[BOOT_CONTINUE]` log line |
| running **without** a checkpoint | none | — | — | INFO skip, **no stamp**; the orphan is re-considered next boot (`:508-511`); detector: the absence of the stamp |
| non-running (idle / waiting_children / paused / terminal) | none — **not selected** | — | — | not selected (the selection reads only RUNNING rows) — **INFERRED** from part 1's `:27-34`, `:44-50`; the selection body was not read line-by-line by the investigator; detector: the selection count |
| kill-switch OFF / no boot epoch | none | — | — | `skipped_kill_switch=1` / `skipped_no_boot_epoch=1`, the pass returns immediately (`:555-560`, `:1004-1011`); detector: the counter |

**ADDED-C. retry / stuck-message re-drive** — `daemon/repositories/message_queue/repository.py:reset_stuck_message_to_ready:599`,
`:find_retry_ready_messages:626`, `:move_retry_ready_to_ready:641`; boot caller `daemon/services/message_queue_boot_recovery.py:96`.

| target-state class | TODAY on COMPLETED/TERMINATED (free revive?) | state it reads | passes the choke point? | TODAY on a non-superseded instance — baseline to pin |
|---|---|---|---|---|
| message row `PROCESSING`, instance non-terminal | **no status change** (the instance is already RUNNING) | message row + instance status | re-drives the SAME message (no new user message) | `reset_stuck_message_to_ready` returns `bool` (rowcount == 1) — the CAS sets `status='ready'`, `processing_started_at=NULL` **only if** the instance is not TERMINAL **and** no task row is `running`/`paused` (`:599-624`); the `message_queue` row flips PROCESSING->READY; detector: the row's `status` |
| message row `RETRYING` with `next_retry_at <= now` | none | message row | — | `find_retry_ready_messages()` returns the rows; `move_retry_ready_to_ready(ids)` returns the moved count (`:626-650`); detector: the moved count |
| boot pass | none | — | — | log `"[HardReboot] MQ boot pass: reset=%d"`; the pass returns the reset count (`:96-102`); detector: the `reset=` count |
| instance TERMINATED | none | instance status | — | the CAS **skips** the row (the "revive hazard" guard) (`:620-621`); the row stays PROCESSING; detector: the row's `status` |

**ADDED-D. waiting-children watchdog synthesized turns** — `daemon/services/waiting_children_watchdog.py`.

| target-state class | TODAY on COMPLETED/TERMINATED (free revive?) | state it reads | passes the choke point? | TODAY on a non-superseded instance — baseline to pin |
|---|---|---|---|---|
| waiting_children parent | waiting_children -> RUNNING (C2) | status | YES | three distinct durable wake shapes, all `enqueue_message(..., source=WATCHDOG_SOURCE, priority=0)`: **hang notice** (`:2417-2431`, metadata `watchdog_notice`), **release** after N nudges (`:2319-2332`, metadata `watchdog_release`), **escalation** (`:2367-2380`, metadata `watchdog_escalation`); C1+C2+C4+C7; the watchdog keeps in-memory counters `_release_notices_enqueued_total`, `_escalation_notices_enqueued_total` and sets `_release_notified`/`_escalation_notified`; detector: the metadata key on the queued row |

This family is the house's answer to "a parent whose turn ended was not re-started when the thing it waited for
arrived" (board `wi-c888fc93`): the wake is a **durable enqueue**, never an injection. VERIFIED.

**ADDED-E. mission-settled wake (RDRS)** — `daemon/services/report_delivery_recovery.py:4008-4026`.

| target-state class | TODAY on COMPLETED/TERMINATED (free revive?) | state it reads | passes the choke point? | TODAY on a non-superseded instance — baseline to pin |
|---|---|---|---|---|
| anchor **waiting_children**, not busy | waiting_children -> RUNNING (C2) | anchor status + busy check | YES | message literal: `"[system:mission-settled] Your mission's outstanding commissions are settled — re-evaluate your parked state."`; `source=MISSION_SETTLED_WAKE_SOURCE`, priority 1, metadata `{mission_settled: True, mission_id, commission_id}`; C1+C2+C4+C7; detector: the queued message text |
| anchor not waiting_children | none | anchor status | — | `mission_settled_reevaluation_skips += 1` and return (`:3982-3984`); detector: the skip counter |
| anchor busy | none | busy check | — | `mission_settled_reevaluation_skips += 1`; a busy-check **failure** fails CLOSED (busy) with reason `busy_check_failed` (`:3986-4006`); detector: the skip counter |

**ADDED-F. husk_recovery re-dispatch** — `daemon/services/husk_recovery.py:1732` -> `enqueue_message_job`, target = the husk
or its parent. The lane is an existing *recovery* path (not a wake path) and was not baselined in detail — **NOT
COVERED** (part 4 named this explicitly). VERIFIED as a surface; baseline INFERRED.

**ADDED-G. invoke_and_wait / spawn auto-dispatch** — `daemon/utils.py:769`; `daemon/tools/instance.py:1046` (enqueue `:1074`).
NEW instances only; listed for completeness.

## Q2.2 Sibling entry points — where they ENTER the choke point (surfaces 4 / 7 / 8)

| # | entry | path:function:line | observable NOW at the choke point | tag |
|---|---|---|---|---|
| 4 | **scheduler fire** (deferred lane) | `daemon/sources/adapters/scheduler.py:2674-2682` | `enqueue_message_job(instance_id, message=scrubbed, source="scheduler", priority=self._priority, metadata, idempotency_key=key)`; the creator's watch is armed **before** the enqueue (`:2656-2669`) | VERIFIED |
| 4b | **scheduler fire** (direct lane) | `daemon/sources/adapters/scheduler.py:3620-3628` | same shape, `message=formatted_message` | VERIFIED |
| 8 | **chat ingress** (Discord/Telegram/Slack/WhatsApp — one handler) | `daemon/sources/registry.py:_handle_message:1157` -> enqueue at `:1607-1626` | `enqueue_message_job(instance_id, message=msg.content, source=<adapter source>, priority, images, metadata, mission_id, idempotency_key=f"inbound:{source_id}:{external_msg_id}")`; the intake envelope advances stage by stage (`"mission"` -> `"enqueue"` -> `"post"`); `mark_enqueued` runs **after** the durable commit (`:1632-1640`) | VERIFIED |
| 7 | **Ari-room delivery** (the ONE family that already refuses terminal targets) | `daemon/services/room_delivery.py:957-961` (addressed parent) and `:1153-1157` (proposal) | lane (b): `enqueue_message(parent, notice_text[:_PARENT_NOTICE_MAX_CHARS], source=f"internal_agent:{sender}", metadata={"room_id", "seq", "kind": "task_proposal"})`; lane (a): `set_injection` when the parent is running **with** a live graph task (`:935-949`); **paused** parent -> room event outcome `"parked_paused"` (`:967-977` / `:1163-1175`); **terminal** parent -> **NO routing at all**: a one-hop durable pending room event `ROOM_PROPOSAL` with `{"trigger": "addressed_terminal", "outcome": "pending"}` (`:979-988`) | VERIFIED |

**Surface 7 is the precedent to copy**: it is the only wake family that already refuses to route to a terminal target,
and it does so by *not enqueueing* — the observable is a room event, not a status change.

---

# Q3 - LIFECYCLE MODEL

## Q3.1 The status enum

**VERIFIED** — `daemon/repositories/instance/models.py:20-31`, `class InstanceStatus(str, enum.Enum)` (re-read this
session). Ten members:

| Name | Value | Terminal? |
|---|---|---|
| `IDLE` | `idle` | no (alive) |
| `RUNNING` | `running` | no (alive) |
| `WAITING` | `waiting` | no — **in NO liveness set** (§Q3.3) |
| `PAUSED` | `paused` | no (alive) |
| `COMPLETED` | `completed` | **yes** |
| `ERROR` | `error` | **yes** |
| `TERMINATED` | `terminated` | **yes** |
| `QUEUED` | `queued` | no (alive) |
| `WAITING_CHILDREN` | `waiting_children` | no (alive) |
| `FAILED` | `failed` | **yes** |

`InstanceStatus.is_valid` at `models.py:33-35` (re-read this session).

## Q3.2 Where "terminal" is defined — ONE canonical home + FIVE copies

**Canonical (SSOT)**: `daemon/constants.py:1061-1066` (re-read this session):

```python
1061  TERMINAL_INSTANCE_STATUSES: frozenset[str] = frozenset({
1062      "completed",
1063      "terminated",
1064      "error",
1065      "failed",
1066  })
```

The docstring at `constants.py:1045-1060` states the set is the routing-relevant terminal-revive set and was hoisted
from a module-local copy in `daemon/tools/instance.py` precisely to avoid a fork. VERIFIED.

**Alive (companion)**: `daemon/constants.py:1119-1125` `ALIVE_INSTANCE_STATUSES = frozenset({"idle","running","paused",
"queued","waiting_children"})` — 5 members (re-read this session). Docstring `constants.py:1078-1117` names both consumers
(`daemon/manager.py::_is_parent_alive`, `daemon/services/job_recovery_service.py::_is_instance_alive`).

**The copies (5)** — all VERIFIED by the investigator reading each definition:

| # | Location | Shape | Members | Relation to canonical |
|---|---|---|---|---|
| 1 | `daemon/repositories/instance/repository.py:48-53` | tuple | completed, error, terminated, failed | member-equal; deliberately NOT consolidated (deterministic SQL bind order) — comment at `:39-47` |
| 2 | `daemon/repositories/instance/repository.py:2555-2560` `_TERMINAL_STATUSES_FOR_ZOMBIE_SCAN` | tuple | same 4 | member-equal |
| 3 | `daemon/repositories/room/models.py:166-171` `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` | frozenset | same 4 | member-equal; the non-terminal set is DERIVED structurally at `room/models.py:226-230` (`enum - terminal`) so the partition holds by construction |
| 4 | `daemon/services/job_recovery_service.py:88-93` `_TERMINAL_INSTANCE_STATUSES` | set | same 4 | member-equal |
| 5 | **`daemon/services/job_feedback_observer.py:111-117`** | frozenset | same 4 **+ `PAUSED`** | **DIVERGENT** — deliberate, documented at `:105-110` ("skip finalize / idempotency guard, where PAUSED belongs"); re-read this session (`:116` carries the inline comment "question() tool — guard against PAUSED -> COMPLETED overwrite"). Nothing pins member-equality to the canonical set. |

**A sixth, hand-written set**: `daemon/repositories/project/repository.py:1431-1436`
`non_terminal_statuses = {running, paused, queued, waiting_children}` — the project-delete guard. It omits `idle`
**and** `waiting` relative to the canonical 5-member ALIVE set. VERIFIED.

**VERDICT**: "terminal" is one predicate (`constants.py:1061`) plus five shadow copies, one of which carries different
semantics (`job_feedback_observer.py:111`). The canonical set is the right home for a supersession fence to consult —
but note that none of these sets encodes "superseded", and a superseded chat instance is legitimately `completed`.

## Q3.3 Every liveness check (the scattered set)

Selected decision sites (VERIFIED — each line read by the investigator):

| Path:line | Check | Decides |
|---|---|---|
| `daemon/tools/instance.py:1741` | `if prior_status in TERMINAL_INSTANCE_STATUSES:` | terminal-revive branch of `_route_send_message` |
| `daemon/services/instance_messaging.py:3253-3258` | `is_terminal_revival = previous_instance_status in (COMPLETED, TERMINATED, ERROR, FAILED)` | defer-queue carve-out for a revived instance |
| `daemon/services/instance_messaging.py:3365-3375` | same tuple -> `instance.status = RUNNING` | **enqueue-time revive** (re-read this session) |
| `daemon/manager.py:13230-13236` | `if inst_row.status not in (COMPLETED, TERMINATED, ERROR, FAILED): return True` | `_revive_terminal_instance` guard (re-read this session) |
| `daemon/services/instance_lifecycle.py:675` | `or _meta.status not in TERMINAL_INSTANCE_STATUSES` | cascade/terminal classification |
| `daemon/services/instance_messaging.py:7072` | `_instance_meta.status in TERMINAL_INSTANCE_STATUSES` | enqueue eligibility |
| `daemon/services/mission_live_guard.py:705` | `status not in TERMINAL_INSTANCE_STATUSES` | mission liveness leg |
| `daemon/services/mission_strand_healer.py:628, 673, 778, 1333` | `... not in / in TERMINAL_INSTANCE_STATUSES` | strand-heal dispositions |
| `daemon/services/stale_pause_sweep.py:223` | `statuses.get(owner_id) not in TERMINAL_INSTANCE_STATUSES` | sweep eligibility |
| `daemon/services/stale_running_sweep.py:984` | same | sweep eligibility |
| `daemon/services/room_delivery.py:498, 737, 908, 1494` | `status in TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` | room delivery gating |
| `daemon/services/joined_room_context.py:812` | `status in TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` | room context |
| `daemon/services/job_feedback_observer.py:3216, 3812, 4676` | `in _TERMINAL_INSTANCE_STATUSES` (the PAUSED-inclusive copy) | finalize skip |
| `daemon/services/job_recovery_service.py:588` | `instance_status in _TERMINAL_INSTANCE_STATUSES` | drift-reconcile |
| `daemon/tools/instance_read.py:2195` | `status != "waiting_children" and status not in TERMINAL_INSTANCE_STATUSES` | front-door liveness |
| `daemon/repositories/room/repository.py:909` | `status in TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` | room membership GC |
| `daemon/repositories/message_queue/repository.py:621, 1440, 1590, 1744` | `i.status IN (...)` | mq delivery gating |
| `daemon/repositories/job_queue/repository.py:3562` | `not in TERMINAL_INSTANCE_STATUSES` | job fire predicate |
| `daemon/services/attestation_resolver_activation.py:243` | (docstring) | attestation resolution |

**`waiting` is in NO liveness set** (VERIFIED): absent from `TERMINAL_INSTANCE_STATUSES` (correct) and from
`ALIVE_INSTANCE_STATUSES`, yet it IS non-terminal for rooms (`room/models.py:226` derives it) and IS "active" for the
scheduler (`daemon/sources/adapters/scheduler.py`, `_is_instance_active`: `RUNNING, WAITING, WAITING_CHILDREN`).
**INFERRED**: an instance awaiting user input reads as *not alive* to `job_recovery_service._is_instance_alive` and
`manager._is_parent_alive`, but *alive* to the room machinery and the scheduler — divergent semantics for the same
status across lanes.

## Q3.4 Writers of a terminal transition (instance row)

**VERIFIED** — every row read:

| Path:line | Write |
|---|---|
| `daemon/services/instance_lifecycle.py:5627-5635` | `UPDATE instances SET status = :status, updated_at = :now, version = COALESCE(version,1)+1 WHERE instance_id = :iid` (+ optional `AND status = :expect_status`) — terminate, inside `_terminate_instance_db_sync` (re-read this session) |
| `daemon/repositories/task/repository.py:2798-2802` | `UPDATE instances SET status = 'completed', updated_at = :updated_at, version = version + 1 WHERE instance_id = :iid AND status = 'running'` — guarded CAS terminalizer (re-read this session) |
| `daemon/services/child_reports.py:2092` | `parent.status = InstanceStatus.COMPLETED.value` |
| `daemon/services/child_reports.py:6327` | `parent.status = InstanceStatus.COMPLETED.value` |
| `daemon/services/error_reporting.py:298` | `instance.status = InstanceStatus.ERROR.value` |
| `daemon/services/error_reporting.py:427` | `parent.status = InstanceStatus.COMPLETED.value` |
| `daemon/services/job_feedback_observer.py:3358-3360` | `new_status = COMPLETED / ERROR` |
| `daemon/services/job_queue_service.py:5353, 5512` | `target_status = "completed"` |
| `daemon/services/job_recovery_service.py:4623` | `target_status = "failed"` |
| `daemon/manager.py:17649-17653` | `transition_status_if(instance_id, ERROR, allowed_from=RESUME_FAILURE_ALLOWED_FROM)` — CAS terminal write on resume failure |

The guarded-CAS pattern (`... WHERE status = 'running'`, rowcount==1) is the house style
(`daemon/repositories/task/repository.py:2789-2800`; `daemon/manager.py:17646-17653`). A supersession fence should use the
same CAS shape so a concurrent terminalizer loses cleanly.

## Q3.5 The revive carve-out(s) — EXACT location and conditions

**The brief's leads are stale.** `instance_messaging.py:1944-1953` is a usage-history token counter
(`_usage_history_tokens`), and `instance_messaging.py:2432` is inside `_prepare_enqueued_message`'s docstring region —
neither is the carve-out. VERIFIED by reading both regions (part 2). Part 4 independently found **nine stale
cross-references** to the revive block and verified each cited range is something else (`:1486-1510` =
`InstanceMessagingService.__init__`; `:2432-2440` = a comment about ToolMessage pairing loss; `:3855-3862` = a docstring
for an enqueue helper): `daemon/tools/instance.py:1602`, `:1738`; `daemon/manager.py:13157`, `:13220`, `:16160`, `:16193`;
`daemon/services/report_delivery_recovery.py:1324`, `:1637`, `:1748`, `:1772-1773`. **The authoritative ranges are
`:3362-3383` (flip) and `:13237-13250` (turn-start revive).** VERIFIED (part 4 defect 6).

There are **TWO** revive paths, plus a **third write site** for the same row write.

### (A) Enqueue-time flip — `daemon/services/instance_messaging.py:3362-3383`

Authoritative range (re-read this session): the predicate `is_terminal_revival` at `:3365-3370`; the flip
`instance.status = InstanceStatus.RUNNING.value` at `:3371-3375`; the INFO log at `:3378-3383`. The same transaction also
stamps `instance.last_activity_at = now_utc_naive()` (`:3515`) and `instance.version = (instance.version or 1) + 1`
(`:3516`). Policy comment at `:3340-3358`: *"terminal only records WHY the last run stopped; the checkpoint, message
history, and LangGraph thread all persist in the DB ... so reviving a terminated instance is the same machinery as
reviving a completed one"*. **PAUSED is excluded** (`:3346-3350`). VERIFIED.

### (B) Turn-start chokepoint — `daemon/services/instance_messaging.py:4685-4719`

The `getattr` at `:4706-4708` and the `await _reactivate(instance_id)` at `:4711` (re-read this session). Comment at
`:4685-4705` names it the *"Terminal-row reactivation (turn-start chokepoint, 2026-10-31 — 9f0ed4f5 incident family)"*
and lists the lanes that bypass enqueue: the child-completion PROCESS_REPORT delivery Task, cascade-resume,
`resume_processing_job`. **Fail-open** — a failed flip never blocks the turn (`:4705`).

### (C) The row write — `daemon/manager.py:13149-13260` `_revive_terminal_instance`

Authoritative range (re-read this session): the guard `if inst_row.status not in (COMPLETED, TERMINATED, ERROR,
FAILED): return True` at `:13230-13236`; the write `status = RUNNING` at `:13237`, `last_activity_at` at `:13240`,
`version` at `:13241`, `updated_at` at `:13242`, explicit `session.commit()` at `:13250`. Docstring at `:13166-13170`:
*"The write is a ROW WRITE, not a revive decision: no revive budget is consumed and F7 revivable-terminal semantics are
untouched. PAUSED is not in the terminal set — a paused row is never flipped here."*

**Every caller of the turn-start revive helper** (VERIFIED — repo-wide search re-run in this worktree):
1. `daemon/services/instance_messaging.py:4707` (getattr) -> awaited `:4711` — the turn-start chokepoint (site B).
2. `daemon/manager.py:16208` — the resume deferred-report leg (it can revive a terminal parent).
3. `daemon/services/report_delivery_recovery.py:1820` — the RDRS `_try_revive_terminal_parent` orphan lane
   (`asyncio.run_coroutine_threadsafe(self._manager._revive_terminal_instance(parent_id), ...)` at `:1818-1822`).
(One further mention is documentation only: `daemon/write_pause_guard.py:201`.)

**Conditions of the carve-out — VERIFIED**: the ONLY condition is membership in the 4-member terminal set. There is
**no** supersession check, no binding check, no budget, no audit row.

**INFERRED (this is the observed leak)**: the observed 20 h-past-supersession activity on
`ceebe857-933f-4af9-8b7a-c6edcd0eb692` is explained by path (B): any lane that dispatches a turn to a terminal row (a
queued message, a report delivery, a watch fire, a schedule) flips it to RUNNING and starts a fresh LLM turn.
`last_activity_at` is bumped in the same write, so the field keeps moving after supersession.

## Q3.6 `pause_instance_cascade` — `daemon/services/instance_lifecycle.py:3627`

| Aspect | What it does | Citation |
|---|---|---|
| Status | `UPDATE instances SET status='paused', paused_at, updated_at WHERE instance_id IN tree_ids AND status IN ('running','idle','waiting_children')` — one batched statement, one transaction | `_pause_cascade_db_sync` def `:6060`; SQL `:6142-6151` (re-read this session); binds `:6152-6155` |
| Skipped | already-`paused` and terminal nodes -> `skipped_ids`; never-dispatched ghost children | docstring `:3672-3686` |
| In-flight LLM requests | `_request_registry.cancel_by_instance(node_id, CancellationReason.USER_STOPPED)` | `:3869` |
| In-flight graph task | `graph_task = self._manager._graph_tasks.pop(node_id, None)` then `graph_task.cancel()` | `:3875`, `:3888` |
| RAM injection queue | `cleared_injection = self._manager.clear_injection(node_id)` | `:3907` |
| Task rows | delegated to `SuspendTurn` inside the same `WriteGuardSession` (all-or-nothing pause boundary) | docstring `:6074-6077` |
| Pre-pause status | `pre_pause_status[node_id] = meta.status` (so a `waiting_children` parent returns to `waiting_children`) | `:3923`, comment `:3917-3922` |
| Cascade root | `cascade_to_root=True` (default) walks to the tree root; `False` = target subtree only | `:3729-3755` |
| Question-pause guard | refuses a pause whose question is no longer outstanding | `:3692-3727` |
| Explicit non-teardown | *"Unlike terminate_instance, we do NOT: Remove from instances dict / Release project locks / Mark jobs as cancelled / Clean up live hub connections"* | `:4040-4044` |
| Dependency-bus watchers | **PRESERVED on pause** (no bus call on the pause path; the bus helper's call graph is terminate-only) | `daemon/services/instance_lifecycle.py:365-370` ("the currently-reachable call graph for this helper is terminate-only (pause-side `cancel_for_target` invocation was removed pre-Phase-2 …)") — VERIFIED, re-read this session |

## Q3.7 `CancellationReason` — `daemon/cancellation.py:10-17`

(re-read this session)

| Member | Value | Used where |
|---|---|---|
| `TIMEOUT` | `timeout` | `daemon/services/timeout_monitor.py:70`; `daemon/services/worker_pool.py:575` |
| `WATCHDOG_RETRY` | `watchdog_retry` | **NOT FOUND in `daemon/`** — only `tests/test_cancellation.py` (dead member) |
| `MANUAL` | `manual` | default in `daemon/cancellation.py:65` and `:94` |
| `SHUTDOWN` | `shutdown` | `daemon/services/cancellation.py:87` |
| `SESSION_TERMINATED` | `session_terminated` | `daemon/manager.py:8274`; default at `daemon/request_registry.py:120` |
| `USER_STOPPED` | `user_stopped` | `daemon/services/instance_lifecycle.py:3869` (the pause path) |

## Q3.8 "Next safe checkpoint boundary" — mechanically

**VERIFIED**: LangGraph checkpoints at node boundaries; cancelling the graph task raises `asyncio.CancelledError`
inside the streaming coroutine, so the turn unwinds at the next node boundary and the persisted checkpoint becomes the
resume point.

- `daemon/tools/instance.py:6592` — *"In-flight turns are cancelled at the next graph checkpoint boundary"*
- `daemon/services/watchover_service.py:459` — *"the in-flight graph task at a node boundary"*
- `daemon/services/watchover_service.py:895` — *"committed LangGraph node boundary"*
- `daemon/graph.py:644` — *"persisted on the next checkpoint superstep"*
- `daemon/services/message_tap.py:65` — *"checkpoint boundary. On Python 3.13+ `CancelledError` is promoted"*
- `daemon/manager.py:333` — *"a legitimately-parked waiting_children parent"*

The enforcing code is the `graph_task.cancel()` at `daemon/services/instance_lifecycle.py:3888` (pause) and `:2879`
(terminate); the boundary itself is a LangGraph property, not daemon code.

## Q3.9 Boot behaviour for rows left RUNNING by a dead daemon

### Boot-epoch amnesty — `daemon/services/boot_epoch.py`
- `BOOT_EPOCH_FLOOR = datetime.min` (`:64`); `get_boot_epoch()` (`:70`); `set_boot_epoch()` (`:79`);
  `capture_boot_epoch(engine)` (`:91`) — captures `SELECT now()` in DB time, naive-UTC digits.
- Module docstring `:1-48`: a heartbeat older than the boot epoch was written by a **dead** process and cannot prove a
  stall of *this* daemon. Consumers treat the epoch as a floor: readiness `queue_freshness`
  (`daemon/services/readiness.py`) ignores pre-epoch beats; StaleTaskRecovery (`daemon/repositories/task/repository.py`,
  `find_cancellable_tasks` / `find_stale_running_tasks`) runs its stale clock from the epoch.
- **Fail-closed to stricter**: capture failure => epoch stays `None` => consumers fall back to pre-amnesty (stricter)
  behaviour (`:49-56`, `:118-127`).

### Boot recovery — `daemon/services/boot_consistency_reconciler.py`
- Purpose (`:1-11`): reconcile the durable row-state of RUNNING instances at boot so no instance is left
  `status='running'` with nothing to consume and no row-state decision.
- Structural invariants (`:13-31`): **100 % PG-derived candidate set**
  (`task_repo.find_boot_consistency_candidates(boot_epoch)`), **no enqueue** (Tier 1 re-mints rows and re-drives via the
  checkpoint-resume primitive only), **boot_epoch only** (no `datetime.now`), **single resume call site** (`_drive_resume`),
  **no resume_instance_cascade** (PAUSED excluded).
- Dispositions (`:33-50`): Tier 1 re-mint + re-drive (`deleted_trace` with Event content); Tier 2
  `terminate_instance(terminal_reason='orphan_retired')` with an ERROR log (never a silent skip); `blocked_claim` ->
  continue-in-place re-drive; `completed_task` ROOT -> defer to `mission_strand_healer`; `completed_task` NON-ROOT ->
  finalize to COMPLETED.
- Kill-switch: `ENSEMBLE_AUTO_CONTINUE_RUNNING_ON_RESTART` (default ON) (`:86-93`).
- CAS marker `instances.boot_re_drive_at` (`:66-82`); the **status flip** is the exactly-once authority for finalize,
  the epoch CAS is idempotency-of-selection only.

**HAZARD for supersession (INFERRED from the code read)**: the candidate set is `status='running'`. A superseded
instance left RUNNING — precisely what the revive carve-out produces — is a boot-recovery candidate and will be
re-driven at the next boot.

## Q3.10 Writers of `last_activity_at` (instance row) — exhaustive

**VERIFIED** — `daemon/repositories/instance/repository.py` never WRITES the column (grep: only reads at `:450`,
`:1014-1039`, `:1521`, `:1598-1599`, `:1703-1704`, `:4151-4209`). All writes are in services:

| # | Path:line | Writer | Note |
|---|---|---|---|
| 1 | `daemon/manager.py:13240` | `_revive_terminal_instance` | **turn-start revive** — bumps on every revived terminal row (re-read this session) |
| 2 | `daemon/services/instance_messaging.py:3515` | `_prepare_enqueued_message` | **enqueue-time revive** — and, per C4, on EVERY enqueue (re-read this session) |
| 3 | `daemon/services/job_feedback_observer.py:3834` | `instance.last_activity_at = now_d9.replace(tzinfo=None)` | observer finalize path (re-read this session) |
| 4 | `daemon/services/job_feedback_observer.py:4712` | `instance.last_activity_at = now_dt` | observer finalize path |
| 5 | `daemon/services/error_reporting.py:335` | `parent.last_activity_at = now_utc_naive()` | error report to parent (re-read this session) |
| 6 | `daemon/services/child_reports.py:1952` | `parent.last_activity_at = now_utc_naive()` | completion report to parent (re-read this session) |
| 7 | `daemon/services/child_reports.py:6188` | `parent.last_activity_at = now_utc_naive()` | completion report to parent |
| 8-11 | `daemon/services/child_reports.py:4984, 5032, 5342, 5529` | `last_activity_at=now_dt` (constructor kwargs) | instance-row construction |

The instance listing coalesces a live-heartbeat subquery over the column:
`func.coalesce(live_hb.c.max_hb, Instance.last_activity_at)` (`daemon/repositories/instance/repository.py:450`).

**INFERRED**: writers #1 and #2 are the only ones that can fire on a row whose last *real* work ended long ago — they
are exactly the 20 h-past-supersession movement.

## Q3.11 Three classes — never-dispatched husk vs merely-completed vs superseded

### (a) The never-dispatched husk (e.g. `797c93b3-cab3-47c4-b251-6f9dc0395d87`)

**The canonical, SINGLE-HOMED discriminator already exists in the repository** (VERIFIED — re-read this session):

- `never_dispatched_evidence_expr()` — `daemon/repositories/instance/repository.py:147-181`: the two `~exists(...)`
  clauses — zero `message_queue` rows (`:173-177`) and zero `task` rows (`:178-180`). Docstring: "the ONLY copy of that
  predicate in the repository module"; both callers compose it.
- `never_dispatched_state_expr()` — `daemon/repositories/instance/repository.py:184-204`:
  `idle AND version == 1 AND not-exists(message_queue) AND not-exists(task)`.

**Places the code already special-cases a husk (TODAY)**:

| # | special case | path:function:line | what it does | tag |
|---|---|---|---|---|
| 1 | **ghost-child filter** (the parent must not wait forever for a husk child) | `daemon/services/child_reports.py:_ghost_child_filter:3998` (docstring `:4000-4025`) — composes `never_dispatched_state_expr` (`:4022-4024`); used at `:4335` with `~` to exclude ghosts from the live-children count | a ghost child (idle, v1, never dispatched) does **not** hold its parent at `waiting_children` | VERIFIED |
| 2 | **canonical ghost probe** | `daemon/repositories/instance/repository.py:1117` (`.where(never_dispatched_state_expr())`) | the pause cascade skips ghosts instead of pausing them | VERIFIED |
| 3 | **husk-recovery lane** (the never-dispatched family) | `daemon/services/husk_recovery.py:classify:335` — the `source == "never-dispatched"` branch at `:397-412` maps `intent` -> taxonomy: `inbound-message` -> `RECOVERABLE_REDISPATCHABLE` (durable payload) / `RECOVERABLE_REUSABLE_PAYLOAD_LOST`; `spawn-brief` -> `RECOVERABLE_RECONSTRUCTABLE`; `schedule-fire` -> `RECOVERABLE_REDISPATCHABLE` (or `UNRECOVERABLE_IDENTITY_LOST` with no schedule/identity key) (re-read this session `:397-412`) | the lane's own taxonomy | VERIFIED |
| 4 | **Gate 0 exemption** | `daemon/services/husk_recovery.py:gate0:319-331` — a stamped `none-by-design` intent -> `BY_DESIGN_IDLE`; an inferred structural root -> `BY_DESIGN_IDLE_INFERRED` | a husk that is a standing duty is exempt from the recovery lane | VERIFIED |
| 5 | **the "graphless husk" copy** (operator-facing text, NOT a code gate) | `daemon/tools/instance_ops.py:1576-1583` (the F9 paragraph in `instance_reclaim`'s `_full_doc_`) | "a nudge to an idle, evidence-free target dispatches a context-free turn ... On a graph-less target the nudge falls through to a durable enqueue: a bare new turn, with no context and no evidence" | VERIFIED |
| 6 | **evidence-preserving mode** (husk-recovery class 4) | `daemon/services/instance_lifecycle.py:5814-5816` — the `task` row delete is **skipped** so the terminal task row survives as the audit evidence (re-read this session) | a terminate in evidence mode keeps the task row | VERIFIED |
| 7 | **the claim gate** (NOT a husk special case — important negative) | `daemon/repositories/task/repository.py:4822-4823` — excludes only `PAUSED`/`TERMINATED` | an IDLE husk is *claimable*, but it has no `task` row at all, so nothing claims it. A husk is therefore idle-forever by *absence of work*, not by a gate. | VERIFIED |
| 8 | **husk census (operator surface)** | `daemon/tools/instance_read.py` (inside `instance_fleet_summary:1418`; the census block at `:2360-2407`) — payload keys `instances`, `count`, `by_design_stamped`, `by_design_inferred`, `evidence_legs`, `disagreement_pin`; the pin text states the containment rule: "EVIDENCE-CONJUNCT CONTAINMENT ONLY: every husk-flagged row satisfies no-message-rows AND no-task-rows ... AND non-terminal AND spawn-stamp-only activity (last_activity_at IS NULL OR last_activity_at within SPAWN_STAMP_WINDOW_SECONDS of created_at) AND age > DEFAULT_HUSK_MIN_AGE_SECONDS" | the house's own husk-vs-ghost statement | VERIFIED |
| 9 | **the schedule-fire birth** (the husk in the addendum) | `daemon/sources/adapters/scheduler.py:3497-3519` — `mapper.get_or_create_instance(..., dispatch_intent=build_intent("schedule-fire", "scheduler-new-instance", "scheduler", key_for_schedule(source_id, execution_id), 900))` | a schedule-fire birth stamps `dispatch_intent` in the instance metadata; the intent vocabulary is closed: kinds `{inbound-message, schedule-fire, spawn-brief, none-by-design}` (`daemon/services/dispatch_intent.py:42-44`), reasons include `scheduler-new-instance` (`:53`) | VERIFIED |

**Husk verdict**: a never-dispatched husk IS distinguishable today, by a **conjunction**, not by one field:
`status == idle` AND `version == 1` AND **zero `message_queue` rows** AND **zero `task` rows** (AND an age /
`last_activity_at` window for the husk-census variant). The two evidence conjuncts are the discriminant; `idle` +
`version==1` are corroborating.

### (b) The merely-completed instance (legitimately revived later)

| field / query | value for a completed-but-real instance | citation | tag |
|---|---|---|---|
| `instances.status` | `completed` (one of the canonical terminal four) | `daemon/repositories/instance/models.py:62`; terminal set `daemon/manager.py:13205-13212` | VERIFIED |
| `instances.version` | **> 1** (every enqueue bumps it, C4) | `daemon/services/instance_messaging.py:3516` | VERIFIED |
| `instances.last_activity_at` | non-null | `daemon/services/instance_messaging.py:3515` | VERIFIED |
| `message_queue` rows | **>= 1** (the evidence conjunct) | `daemon/repositories/instance/repository.py:173-177` | VERIFIED |
| `task` rows | **>= 1** | `daemon/repositories/instance/repository.py:178-180` | VERIFIED |
| checkpoint | exists (the turn produced one) | `daemon/services/auto_continue_boot_pass.py:508-511` (`_has_checkpoint` gate) | VERIFIED |
| the revive path itself | enqueue -> free revive; `_revive_terminal_instance` -> row write | C2/C3/C9 | VERIFIED |

So a completed instance is distinguishable from a husk by the **same two evidence conjuncts, inverted** (>=1 message row
/ >=1 task row vs zero), plus `version > 1`.

### (c) Is ANY field distinguishing a SUPERSEDED instance today? — NO

**VERIFIED — no supersession record exists.**
- The `instances` model has **no** supersession column. Full field list of `Instance`
  (`daemon/repositories/instance/models.py:47-126`): `instance_id`, `project_id`, `agent_id`, `agent_dir`, `agent_name`,
  `agent_tag`, `parent_id`, `status`, `instance_metadata`, `version`, `last_activity_at`, `boot_re_drive_at`,
  `created_at`, `updated_at`, `paused_at`, `attestation_denied_count`, `completion_gate_escalated`.
- `grep -rn "supersed" daemon/repositories/instance/ daemon/migrations/versions/` returns **zero** hits for the
  `instances` table (the hits are for `memoir_episodes`, `mission_commissions`, `critical_notes`,
  `project_operating_knowledge` — unrelated tables).
- Repo-wide `grep -rn "supersede|supersession|superseded" --include=*.py daemon/` = **717** hits, all in unrelated
  domains (LangGraph in-place graph supersession, snapshot supersession, question-pack `status="superseded"` at
  `daemon/routers/instances.py:937-958`, project/plan supersession).
- The `dispatch_intent` vocabulary has **no** supersession kind/reason: kinds = `{inbound-message, schedule-fire,
  spawn-brief, none-by-design}`, reasons = 14 fixed strings (`daemon/services/dispatch_intent.py:42-62`).
- One house precedent for a typed "superseded" state exists on a DIFFERENT entity: `prompt_assent_tokens` carries a
  `superseded` status value (`daemon/repositories/prompt_assent/models.py:109-118`) — but that table is not
  instance-keyed.

**Consequence for the design**: a fence keyed on "superseded" needs a NEW durable record. It cannot be derived from
the instance row today. The nearest precedents are `dispatch_intent` (a write-once metadata stamp,
`daemon/services/dispatch_intent.py:69-89`) and the `question_paused` tombstone. Any new field must be added to
`Instance` **and** to `daemon/migrations/versions/*.sql` (the house rule: every new SQLModel table needs its own
migration file; a new *column* likewise needs a migration + the PostgreSQL `_ensure_postgres_columns` path).

---

# Q4 - PARK / TOMBSTONE

## Q4.1 What "park" is — TWO distinct vocabularies (conflict C2, resolved)

**Reading A — the deliberate-pause tombstone.** In this codebase "park" = **a DELIBERATE PAUSE**, marked by a
**TOMBSTONE** in the instance's JSONB metadata:

```
instances.metadata["question_paused"] = {"deliberate": true, "cleared_at": "<iso>"}
```

| Element | Location |
|---|---|
| Writer | `daemon/services/question_pause_set.py:618-665` `mark_deliberate_pause_override` -> `repo.set_metadata(instance_id, QUESTION_PAUSED_MARKER_METADATA_KEY, payload)` (`:649-655`) |
| Key constant | `daemon/services/question_pause_set.py:125` `QUESTION_PAUSED_MARKER_METADATA_KEY = "question_paused"` |
| Predicate | `daemon/services/question_pause_set.py:697-699` `is_deliberate_pause_override(marker)` -> `marker.get("deliberate") is True` (re-read this session) |
| Collector | `daemon/services/question_pause_set.py:702-735` `deliberate_pause_exclusions` |
| Release path | `daemon/services/question_pause_set.py:738-...` `resume_instance_cascade_with_exclusions` |
| Tool entry | `daemon/tools/instance_ops.py:1936-1984` `instance_mark(park)` (Tier-2 write-ahead audit) |
| Other writers | `daemon/services/instance_lifecycle.py:4091, 4133`; `daemon/manager.py:15963` |

**The decisive docstring** — `daemon/services/question_pause_set.py:630-637` (re-read this session):

> "The tombstone (not the absence of the marker) is what **the release path defers on**. That distinction is
> load-bearing: * a TOMBSTONE means 'a deliberate pause owns this instance' -> the release leaves it parked and does NOT
> re-arm its turn; * an ABSENT marker means 'the marker write failed' -> the release stays FAIL-OPEN (it is the primary
> recovery path — a failed marker write must not strand the instance on BOTH paths)."

**Reading B — the wake-path "park" (the S3 park/fulfillable predicate).** A SECOND, unrelated "park" exists in the
dependency-bus machinery, and it is the one the POK row points at. **It was NOT FOUND by the part-2 investigator because
that search was scoped to the bus REPOSITORY** (`daemon/repositories/dependency_bus/*.py`); the vocabulary lives in the
bus SERVICE (`daemon/services/dependency_bus.py`). Re-read this session — the frozen predicate ledger at
`daemon/services/dependency_bus.py:442-455`:

```python
442  # ── S3 (wake-path-carrier-fix, phase 3) — the park-predicate vocabulary ────
447  # * ``INSTANCE_TERMINAL_SET`` — INSTANCE-status values ONLY ...
449  # * ``FULFILLABLE(w)`` =
450  #       NOT (w.follow_up_payload.metadata.child_id == w.target_instance_id)
451  #       AND (w.follow_up_payload.metadata.child_id IS NULL
452  #            OR instance-status-of(w.follow_up_payload.metadata.child_id)
453  #               NOT IN INSTANCE_TERMINAL_SET)
454  # * ``PARK(parent)`` = count_fulfillable_pending_for_target(parent) > 0
455  INSTANCE_TERMINAL_SET: frozenset[str] = TERMINAL_INSTANCE_STATUSES
```

- The pure per-row predicate: `watcher_row_is_fulfillable(row, child_statuses)` at
  `daemon/services/dependency_bus.py:470-491` — fail-CLOSED: "an id ABSENT from the map (instance row missing, or the
  whole read failed upstream) counts as FULFILLABLE — fail-closed: the park holds unless the child is PROVEN terminal,
  or the row is self-referential (the only positive exclusion)".
- The counts: `count_fulfillable_pending_for_target_sync:1495` (sync twin) and `:1597` (async variant); the
  qualified count docstring `:1501-1510` — "**S3** — the QUALIFIED park count ... replacing the raw
  `count_pending_for_target[_sync]` at every park door".
- The helper wrapper: `daemon/services/child_reports.py:_bus_count_fulfillable_pending_for_target_sync:837-859` —
  "S3 (wake-path-carrier-fix): the QUALIFIED park count ... only FULFILLABLE PENDING watchers (child_id null /
  missing-row / ghost / read-failure all count — the park holds; a TERMINAL child or a self-referential row does NOT)".
- The park decision computed INSIDE the transaction: `daemon/services/child_reports.py:4646-4654` (raw PENDING rows for
  `target_instance_id`), with the child-status leg as a separate batched by-id read (`:4615-4621`).
- Consumers of the qualified count: `child_reports.py:3499`, `:4439`, `:4520`, `:4657`;
  `mission_strand_healer.py:568`, `:1251`; `stale_running_sweep.py:713`.
- **The repository has no park/fulfillable symbol at all** — `grep -nE "fulfillable" daemon/repositories/dependency_bus/*`
  returns **zero hits** (VERIFIED, re-run in this worktree). The vocabulary is service-layer only.

**CONFLICT C2 RESOLUTION.** The POK row's claim ("the durable discriminator belongs to the PARK/fulfillable predicate
(child INSTANCE status), not the fire predicate") **maps to real code** — but not where part 2 looked. The park is a
*derived* state of a PARENT that is waiting on children: `PARK(parent) = count_fulfillable_pending_for_target(parent) > 0`,
and the durable discriminator it reads is the CHILD INSTANCE's status (`instance-status-of(child_id) NOT IN
INSTANCE_TERMINAL_SET`), not the fire predicate. Part 2's "NOT FOUND" was **scope-accurate but over-concluded**: it was
true of the bus *repository* and false of the bus *service*. The machinery that part 3 found — `report_injections`
PENDING/DEFERRED rows plus the age sweeper `find_pending_past_age`
(`daemon/repositories/report_injection/repository.py:1488-1492`) — is a **third**, unrelated thing: a durable
child->parent *obligation* store, not a park predicate. Three distinct concepts were being collapsed into the word
"park": (1) the deliberate-pause tombstone; (2) the S3 parent-park / fulfillable-child predicate; (3) the deferred
report obligation. **None of them is a supersession record.**

## Q4.2 "The release path defers to it" — the actual code (deliberate-pause tombstone)

Three deferral sites:
1. **Question-answer release** — `daemon/services/question_pause_set.py:702-735` collects the recorded instances carrying
   a tombstone; `daemon/routers/answer_helper.py:636-644` passes them as EXCLUSIONS to the tree-scoped resume cascade;
   `daemon/routers/instances.py:1377-1401` `_deliberate_pause_exclusions` + `:1017`;
   `daemon/services/instance_ops_service.py:98-122`. Effect (`question_pause_set.py:705-711`): *"the cascade must not
   flip them to `running` and must not re-claim their suspended turns — the operator's park stands (C2, end-to-end)."*
2. **Cascade-resume** — `daemon/manager.py:15963` and `daemon/services/instance_lifecycle.py:4385` honour the exclusions.
3. **Stale-pause sweep** — a deliberate pause is never swept, and the mechanism is *structural*, not a runtime check: the
   sweep's SQL selector requires a **positive question marker**
   (`daemon/repositories/instance/repository.py:1318-1340`):

   ```python
   # The marker must be a POSITIVE QUESTION marker — i.e. it
   # must carry a ``pack_id``. A DELIBERATE-pause tombstone
   # ({"deliberate": true, "cleared_at": ...}) carries no
   # pack_id, so the backstop can never revert an operator's
   # park (C2).
   marker_present = text("metadata -> 'question_paused' ->> 'pack_id' IS NOT NULL")
   ```
   Config knob rationale: `daemon/config.py:3076-3078` — *"This knob decides 'stranded vs deliberately parked': a
   deliberate pause carries a tombstone instead of a question marker and is never swept."*

**Also load-bearing for liveness** — `daemon/tools/instance_read.py:43-49`:
*"A deliberately parked instance (paused + the deliberate-pause tombstone) has a FROZEN `last_activity_at`, so past the
staleness threshold it is byte-identical to a genuinely wedged one under any liveness derivation. The park marker exists
precisely to keep the two apart."*

## Q4.3 VERDICT — reuse vs dedicated durable record

**VERDICT: a DEDICATED durable record is cleaner. Do not reuse the `question_paused` slot, and do not reuse the S3
park predicate.** Evidence-based reasons:

1. **Different fact type.** The tombstone answers *"was this pause deliberate?"* — a boolean flag plus `cleared_at`
   (`question_pause_set.py:645-648`). A supersession record must answer *"who superseded me, on which binding, when"* —
   a tuple with a successor pointer and a binding key. The tombstone has neither. (VERIFIED the payload shape.)
2. **Different consumers, different chokepoints.** The tombstone is consulted on the **release/resume** path and by the
   stale-pause **sweep selector**. The supersession fence must be consulted at the **turn-start chokepoint**
   (`instance_messaging.py:4706-4711` -> `manager.py:13149`) — a path that never reads the marker. Reusing the key would
   either fence nothing, or would make the sweep/resume machinery treat a superseded-but-not-paused instance as
   deliberately parked.
3. **Semantic collision.** `instances.metadata["question_paused"]` is a QUESTION-PAUSE-shaped slot whose
   absence-vs-presence semantics are load-bearing (tombstone-vs-failed-write distinction, `question_pause_set.py:630-637`).
   Overloading it with a supersession flag would make "is this a deliberate park?" ambiguous and would require editing a
   slot whose consumers key on `pack_id` and `paused_at` (`daemon/repositories/instance/repository.py:1318-1340`).
4. **The S3 park predicate is derived, not durable.** `PARK(parent)` is a live count over PENDING watcher rows qualified
   by the CHILD's status (`dependency_bus.py:449-455`); it has no row of its own, it disappears when the child is proven
   terminal, and it describes a parent's *waiting* state, not a predecessor's *closed* state. A fence cannot read it to
   decide "this instance was superseded" — the predicate's subject is the parent, the superseded instance is the child.
5. **Durability/auditability do NOT favour reuse — they favour the same PATTERN.** The tombstone is already durable (DB
   JSONB) and audited (the `instance_ops` ledger). So a supersession record can have both without borrowing the
   tombstone's storage. Reuse would add nothing on those axes and cost on the axes above.
6. **"completed must never read as superseded" demands a positive record.** Neither `status` nor the park tombstone can
   express it: `completed` is the legitimate resting state of a chat session that will be revived (§Q3.5 treats them
   identically), and the tombstone is absent on essentially every live row.

**The best PRECEDENT to copy is a different marker** — `dispatch_intent` (`daemon/services/dispatch_intent.py`): a v1
durable stamp in `instances.metadata["dispatch_intent"]` = `{v, kind, reason, by, key, expected_within_s, minted_at}`
(`:69-89`, re-read this session), written once at intake (`build_inbound_intent`, `:114-159`), merged WRITE-ONCE
(`merge_dispatch_intent`, `:179-205` — same kind is a no-op, a different kind RAISES `DispatchIntentConflict`). Its key
helpers are `key_for_inbound(source_id, ext_id)` -> `f"inbound:{source_id}:{ext_id}"` (`:92-95`),
`key_for_spawn(parent, child)` (`:98-99`), `key_for_schedule(source_id, run_at)` (`:102-103`), `key_for_job(job_id)`
(`:106-107`), `key_for_slack_thread(workspace_id, channel_id, thread_ts)` -> `"slack-thread:{workspace}:{channel}:{thread_ts}"`
(`:110-111`) — the last one is the only 3-part (channel-shaped) key in the house. VERIFIED (re-read this session).

**INFERRED**: a supersession record should be a *sibling* shape (or a new kind in the same family) with fields
`{predecessor_instance_id, successor_instance_id, binding_key, superseded_at, reason}`, written in the same transaction as
the mapping-delete + old-instance terminate at `daemon/sources/registry.py:1254-1268`, and read at the turn-start
chokepoint.

---

# Q5 - INSTANCE OPS

## Q5.1 The files

`daemon/tools/instance_ops.py` is the ONLY `instance_ops*.py` (2470 lines). It calls
`daemon/services/instance_ops_service.py`, the audit ledger `daemon/repositories/instance_ops/{models,repository}.py`, and
`daemon/tools/instance.py::_is_user_facing_root`.

## Q5.2 The protected-target predicate — EXACT

**`daemon/tools/instance_ops.py:357-394` `_protection_reasons(manager, info)`** (re-read this session, `:357-372`) —
three layers, closed reason vocabulary:

```python
def _protection_reasons(manager: Any, info: dict[str, Any]) -> list[str]:
    """The protection layers that apply to a target (F7 — ONE home).

    Three layers, three CLOSED reason values (D-19 discipline — no open vocabulary):

    1. ``leader`` — STATIC: the target is the leader's session.
    2. ``chat-root`` — STATIC: a user-facing chat root
       (``_is_user_facing_root_target``, fail-closed on both legs).
    3. ``marker`` — DYNAMIC: an ``instance_ops.protect`` marker in the
       target's metadata.
    ...
    reasons: list[str] = []
    if (info.get("agent_id") or "") == "leader":
        reasons.append("leader")
    metadata = info.get("metadata") or {}
    source_type = metadata.get("source_type") if isinstance(metadata, dict) else None
    if _is_user_facing_root_target(parent_id=info.get("parent_id"), source_type=source_type):
        reasons.append("chat-root")
    if isinstance(metadata, dict):
        marker = metadata.get(PROTECT_MARKER_KEY)
        if isinstance(marker, dict) and marker.get("protected") is True:
            reasons.append("marker")
```

`PROTECT_MARKER_KEY = "instance_ops.protect"` (`:194`). `_is_protected_target` (`:397-411`) = `bool(_protection_reasons(...))`.

**The static predicate** — `daemon/tools/instance_ops.py:293-309` delegates to
`daemon/tools/instance.py:3485-3516`:

```python
def _is_user_facing_root(*, parent_id: str | None, source_type: str | None) -> bool:
    if parent_id is not None and parent_id != "":
        return False
    ...
    return isinstance(source_type, str) and source_type in CHAT_SOURCE_TYPES_FOR_ROOT
```

`CHAT_SOURCE_TYPES_FOR_ROOT = frozenset(CHAT_SOURCE_TYPES)` (`daemon/tools/instance.py:3482`) =
`("telegram", "slack", "discord", "whatsapp")` (`daemon/repositories/instance/repository.py:1418`).

**Fields the predicate reads**: `agent_id`, `parent_id`, `metadata.source_type`,
`metadata["instance_ops.protect"]`.
**Fields it does NOT read**: `metadata.original_source`, `metadata.dispatch_intent`, `metadata.source_id`, `status`,
`created_at` (the latter only for the separate 600 s age guard).

## Q5.3 Terminate budgets

`daemon/tools/instance_ops.py:185-189`: `TERMINATE_BUDGET_24H = 3` (fleet-wide) and `PROTECTED_TERMINATE_BUDGET_24H = 1`.

- **Storage**: the `instance_ops_audit` ledger table (`daemon/repositories/instance_ops/models.py`, `repository.py`). Rows
  carry `action`, `outcome` (`previewed|pending|committed|refused|error`), `before_snapshot`, timestamps
  (`repository.py:59-68`).
- **Checked**: `daemon/tools/instance_ops.py:1096-1128` — `audit.count_committed_terminates(hours=24)` and
  `audit.count_committed_protected_terminates(hours=24)`.
- **How**: `daemon/repositories/instance_ops/repository.py:328-345` (fleet) and `:347-372` (protected). The protected
  variant reads the rows and filters on `before_snapshot["protected"] is True` (`repository.py:412-417`) — no extra column.
- **Consumed**: NOT atomically. See Defect D3.

## Q5.4 What terminate does TODAY — teardown PRESENT vs ABSENT (conflict C5, one coherent map)

**One map, caller -> callee:**

```
terminate_instance                       daemon/services/instance_lifecycle.py:2684   (async orchestrator)
  |- enumerate-first cascade over repo.get_cascade_tree_ids(...)   :2773-2783
  |- [PRE-DB, in-memory] cancel in-flight LLM requests            :2839  PRESENT
  |- [PRE-DB] cancel the graph task (graph_task.cancel())         :2879  PRESENT
  |- [PRE-DB] MCP client cleanup                                  :2913  PRESENT
  |- [PRE-DB] background process cleanup                           :2922  PRESENT
  |- [PRE-DB] bash process registry cleanup                       :2940  PRESENT
  |- [PRE-DB] remove from in-memory instances dict                :2955-2957
  |- [PRE-DB] remove JobWatcher rows (best-effort)                :2966  PRESENT
  |- [DB, asyncio.to_thread] _terminate_instance_db_sync          :2992-3002 -> :5450
  |    |- Step 1  UPDATE instances SET status=... (row kept!)      :5627-5635
  |    |- Step 2  UPDATE job_queue_items admission_state='done'   :5757-5774
  |    |- Step 3  DELETE FROM job_locks                           :5791-5794
  |    |- Step 4  DELETE FROM message_queue                       :5799-5802
  |    |- Step 4b DELETE FROM task (SKIPPED in evidence mode)      :5814-5823
  |    |- Step 5  DELETE FROM instance_hierarchy WHERE parent_id   :5831-5834
  |    `- audit_sink hook (Tier-1, same txn, before commit)        :5836+
  |- [POST-COMMIT] live hub cleanup                               :3116  PRESENT
  |- [POST-COMMIT] project lock release                           :3126  PRESENT
  |- [POST-COMMIT] step 7.8 _cancel_bus_watchers_for(...)         :3243  PRESENT (bus release, NOT a DELETE)
  |    |- UP-side:   bus.fire_for_terminated_target(instance_id)  :397  (PENDING -> FIRED, Outcome(status='terminated'))
  |    |-            each fired FollowUp is enqueued onto the waiting parent  :372-379 (docstring)
  |    |- `- DOWN-side: bus.cancel_for_target(instance_id)        :577  (PENDING -> CANCELLED)
  |- [POST-COMMIT] lifecycle event publish                        :3247-3255
  `- [POST-COMMIT] dispatch-bus notify                            :3200-3213
```

**PRESENT** (from part 2's inventory, re-verified where quoted above): request cancel `:2839`; graph cancel `:2879`;
MCP `:2913`; background process `:2922`; bash registry `:2940`; JobWatcher rows `:2966`
(`daemon/repositories/job_queue/watcher_repository.py:259-272`, re-read this session:
`sql_delete(JobWatcher).where(JobWatcher.instance_id == instance_id)` at `:269-271`); live hub `:3116`; project lock
`:3126`; DB `UPDATE instances` `:5629`; DB `UPDATE job_queue_items` `:5759`; DB `DELETE job_locks` `:5792`; DB `DELETE
message_queue` `:5800`; DB `DELETE task` `:5818`; DB `DELETE instance_hierarchy` `:5832`; the bus release `:3243`/`:397`/
`:577`.

**ABSENT — the release gap the design must close:**

| Not released | Evidence |
|---|---|
| **DependencyBus watcher ROWS** (as rows — they are *transitioned*, not deleted) | No `DELETE FROM dependency_watchers` in `_terminate_instance_db_sync` (`:5450-5870` deletes only job_locks / message_queue / task / instance_hierarchy). The only `DELETE FROM dependency_watchers` in the file is at `:6558`, which belongs to `_compact_fired_watchers_for_paused` (def `:6230`) — a PAUSED-instance compaction, **not** terminate. The hard-delete path DOES clean it (`daemon/repositories/instance/repository.py:3744-3748`). VERIFIED (token census re-run this session: `dependency_watchers` appears at `:237`, `:430-431` (comments), `:3395`, `:3457` (counts), `:6349` (SELECT, paused compaction), `:6558` (DELETE, paused compaction) — **no terminate-side DELETE**). |
| **Source instance mapping** (`InstanceMapping`, source_id -> instance_id) | No DELETE in the terminate DB half. Cleaned only by `hard_delete_tree` (`daemon/repositories/instance/repository.py:3750-3760`, re-read this session) or by the explicit `/new` pre-step (`daemon/sources/registry.py:1258`). VERIFIED (token census: `instance_mappings` appears only at `:3395-3396` and `:3458` — comments/counts). |
| **Room membership** (`chatroom_members`) | **Zero** `room`/`schedule` hits in the whole terminate body `2684-3370` (VERIFIED by grep). `leave_room` exists (`daemon/repositories/room/repository.py:1155-1156`, re-read this session) but terminate never calls it (token census: `leave_room` = 0 hits in `instance_lifecycle.py`; `chatroom_members` = 1 hit, a docstring at `:1873`). |
| **Schedules / `reuse_instance` self-alarms** | Same grep — zero `schedule` hits in the terminate body. The scheduler's liveness check is `_is_instance_active` (`daemon/sources/adapters/scheduler.py`, `is_active = instance.status in (RUNNING, WAITING, WAITING_CHILDREN)`) — a **COMPLETED** instance is *not* active, so the fire proceeds to a new turn. |
| **Stored watches** (`stored_watches`) | Not in the terminate DB half (token census: 0 hits in `instance_lifecycle.py`). |
| **Deferred alarm deliveries** (`schedule_executions.status='deferred'`) | No instance-keyed releaser (token census: 0 hits in `instance_lifecycle.py`). |
| **A supersession record** | Does not exist anywhere (NOT FOUND — §Q3.11(c)). |

## Q5.5 The `/new` supersession path (the site that must change)

`daemon/sources/registry.py:1248-1268` (re-read this session):

```
1248  # Check for force_new_instance flag (e.g., /new command)
1249  force_new = msg.metadata.get("force_new_instance", False) if msg.metadata else False
1250  command = msg.metadata.get("command") if msg.metadata else None
1252  if force_new:
1253      # Delete existing mapping if exists
1254      existing_mapping = await asyncio.to_thread(self._source_repo.get_instance_mapping, source_id, msg.external_user_id)
1255      if existing_mapping:
1256          mapping_id = existing_mapping.mapping_id
1257          old_instance_id = existing_mapping.agent_instance_id
1258          await asyncio.to_thread(self._source_repo.delete_instance_mapping, mapping_id)
1263      # Also terminate the old instance
1264      try:
1265          await self._manager.terminate_instance(old_instance_id)
1268      except Exception as e:
1269          logger.warning(f"Could not terminate old instance {old_instance_id}: {e}")
```

Mapping key = `(source_id, msg.external_user_id)` (`:1254`; the source string is built at `:1381`
`source = f"{source_id}:{msg.external_user_id}"`). **No durable record of the supersession is written.** VERIFIED.
Note the ORDER: the mapping is deleted **before** the successor exists and before the old instance is terminalized — and
the terminate failure is swallowed (`:1268-1269`), so a `/new` can leave the old instance alive with **no** mapping.

## Q5.6 Is the protected predicate sound as the scope predicate for "chat-created instances"?

**VERDICT: NO — it is too broad in two named ways and too narrow in one, and it reads the WRONG FIELD for the
supersession scope.**

### Too broad (a) — the orphan population. Field: `metadata.source_type`.
The predicate keys on `metadata.source_type` only. The evidence's orphan rows (`source_type="discord"`, `parent_id`
NULL, **no** `original_source`, **no** `dispatch_intent`, status idle, version 1, `last_activity_at` null) therefore PASS
`_is_user_facing_root` -> classified `chat-root` -> **PROTECTED**. But they carry **no chat binding at all** — they are not
user-facing chat sessions. Consequence: they consume the scarce 1/24 h PROTECTED budget
(`daemon/tools/instance_ops.py:1108-1118`) and cannot be cleaned by the ordinary path. The field that would exclude them is
`metadata.original_source` (absent) — precisely the field the predicate does NOT read.

### Too broad (b) — `source_type` is a platform tag, not a binding. Field: `metadata.source_type`.
`source_type` is written ONCE at spawn and never updated —
`daemon/services/instance_lifecycle.py:2472-2476`: *"SINGLE WRITER — this is the only site that stamps
`instance_metadata["source_type"]`."* Every instance ever spawned by a chat adapter carries it forever, so the predicate
cannot distinguish "currently bound to a live chat session" from "was once created by a chat adapter".

### Too narrow (c) — the `parent_id` leg drops chat children. Field: `parent_id`.
`parent_id` must be NULL/empty. A chat-created instance that is not a root (a delegated worker spawned from a chat
session) is therefore **not** protected. If the scope predicate is meant to be "instances created for a chat binding", the
`parent_id` leg drops exactly the children of a chat session.

### The missing dimension — no binding key at all.
The predicate has no notion of the binding key, so it cannot express "the instance that currently holds binding B" —
which is precisely the supersession scope. The binding lives in `metadata.original_source` (the source adapter string),
in the `InstanceMapping` row, and in the `dispatch_intent` key.

---

# Q6 - RELEASE-HANDLE INVENTORY

**Scope note (part 3):** "wired" = invoked by the terminate cascade (`daemon/services/instance_lifecycle.py::terminate_instance`
-> `_terminate_instance_db_sync:5450`) or the hard-delete cascade (`SQLModelInstanceRepository.hard_delete_tree`,
`daemon/repositories/instance/repository.py:3660+`). "Exists, NOT wired" = the function is present in the codebase but no
supersession/terminate path calls it. Terminate is the only existing "release everything" implementation; supersession
needs the same inventory minus the destructive parts.

## Q6.1 Artefact inventory

| artefact | storage | list-by-owner fn | releaser fn | releaser exists? / wired? |
|---|---|---|---|---|
| Queued messages (pending/ready/retrying) | `message_queue.instance_id` (`message_queue/models.py:61`; status vocabulary `:42-53`) | `MessageQueueRepository.get_by_instance` (`message_queue/repository.py:292`); `list_pending` `:1200`; `get_pending_for_instances` `:1218` | `delete_by_instance` (`message_queue/repository.py:1342-1348`, re-read this session: `sql_delete(MessageQueue).where(MessageQueue.instance_id == instance_id)`); audited boot purge `capture_doomed_ids_and_audit` `:1351` + `delete_doomed_ids` `:1528` | YES — **wired**: terminate Step 4 `DELETE FROM message_queue WHERE instance_id` (`instance_lifecycle.py:5799-5802`) |
| Delivery/turn tasks (PROCESS_MESSAGE, PROCESS_REPORT, HEARTBEAT_EMIT_STUCK future-dated wake rows; `is_deferred` `:245`, `is_background` `:260`) | `task.instance_id`; HEARTBEAT_EMIT_STUCK = "future-dated Task row bound to the ASKER instance" (`task/models.py:52-63`) | terminate in-line `SELECT * FROM task WHERE instance_id` (`instance_lifecycle.py:~5595`) | terminate Step 4b `DELETE FROM task WHERE instance_id` (`:5817-5820`) — **SKIPPED** in evidence-preserving mode (husk class 4, `:5814-5816`) | YES — wired (with an evidence-mode carve-out) |
| Owned jobs (AdmissionState QUEUED/ACTIVE) | `job_queue_items.instance_id` | terminate in-line job SELECT (docstring step 3 `:5473-5481`) | terminate Step 2 `UPDATE job_queue_items SET admission_state='done', terminal_reason=...` (`:5757-5774`) | YES — wired |
| Job locks | `job_locks.instance_id` | (no dedicated list-by-instance fn read) | terminate Step 3 `DELETE FROM job_locks WHERE instance_id` (`:5791-5794`) | YES — wired |
| Job watches (job terminal notifications wake the watcher) | `job_watchers.instance_id` (`job_queue/watcher_models.py`; unique `(job_id, instance_id)`, `idx_job_watchers_instance_id`) | `JobWatcherRepository.get_watches_for_instance` (`job_queue/watcher_repository.py:246-257`); `count_watches_for_instance` `:454` | `remove_all_watches_for_instance` (`watcher_repository.py:259-272`, re-read this session) | YES — **wired** best-effort post-commit at `instance_lifecycle.py:2963-2970` |
| Dependency-bus watchers, UP side (children's terminal events deliver FollowUps INTO I) | `dependency_watchers.target_instance_id` (`dependency_bus/models.py:177-180`; states PENDING/FIRED/CANCELLED `:49-76`) | `fetch_pending_for_target` (`dependency_bus/repository.py:183-190`, re-read this session); `count_pending_for_target` `:477` | `bus.fire_for_terminated_target` (`instance_lifecycle.py:397`) — PENDING -> FIRED with `Outcome(status='terminated')`; each fired FollowUp is enqueued onto the waiting parent | YES — **wired in terminate ONLY**; pause deliberately PRESERVES bus watchers (`instance_lifecycle.py:365-370` — "DEPENDENCY-BUS WATCHERS ARE PRESERVED ON PAUSE") |
| Dependency-bus watchers, DOWN side (I waits on children) | same table, `target_instance_id = I` | same | `bus.cancel_for_target` (`instance_lifecycle.py:577`; implementation `daemon/services/dependency_bus.py:1634-1699`) — PENDING -> CANCELLED, guarded `transition_state` WHERE state='PENDING' | YES — wired (see conflict C1) |
| Child->parent report obligations | `report_injections.parent_instance_id` (+ child_instance_id; states PENDING/DEFERRED open, INJECTED/TASK_DELIVERED terminal) | `count_pending_for_parent` (`report_injection/repository.py:2033`); `find_deferred_for_parent` `:978`; `has_open_obligation_for_parent` `:1011-1056` | **NONE for instance death.** Only claim paths (`claim_for_injection` `:1555`, `claim_for_task_delivery` `:1844`) and an age sweeper `find_pending_past_age` (`:1488-1492`, re-read this session). Terminate deletes the task+message *vehicles* (steps 4/4b) but leaves the obligation ROW alive | **NO** — row survives; the recovery lanes can transition DEFERRED->PENDING (`:1057`) and re-arm delivery at a revived instance |
| Chat binding mapping (THE chat wake route) | `instance_mappings.agent_instance_id` (`source/models.py:152`; unique `(source_id, external_user_id)` `:141-147`) | `get_instance_mapping_by_instance` (`source/repository.py:1295-1298`, re-read this session) | repo-side: `delete_instance_mapping` `:1330-1336` (re-read this session); `cleanup_inactive_mappings` `:1361`; hard_delete_tree cascade (`instance/repository.py:3756-3760`) | **EXISTS, NOT WIRED** to terminate/supersession — NOT FOUND anywhere in `instance_lifecycle.py`. Mapper returns the mapped id on mere *existence* (`mapper.py:248` existence-only check; `:477` return) -> revive path |
| Scheduler `reuse_instance` wake target | resolves THROUGH `instance_mappings`: `external_user_id = source_id` for scheduler rows (`sources/adapters/scheduler.py:1501`), target read at fire time `mapping.agent_instance_id` (`:1517`; liveness check `:1480-1534`) | scheduler `_check_instance_active` (`:1480-1534`) | none instance-keyed (same as mapping row) | **NO** — a fire in the window before the next message repoints the mapping resolves the OLD instance |
| Schedule rows / self-alarms | `source_configs.config` JSONB carries `creator_instance_id` (`scheduling_service.py:1178-1180`; REST-created rows never carry it `:107-117`) | source repo list/delete **by source_id** (`source/repository.py:880`) — schedule-keyed, not instance-keyed | schedule-fire notify gate drops creator only when TERMINAL (`schedule_fire_notify.py:119-128`, re-read this session: `if status_str in TERMINAL_INSTANCE_STATUSES:` at `:119`) | **NO** instance-keyed releaser; COMPLETED-between-turns chat sessions are NOT terminal -> notify enqueues -> wake |
| Deferred alarm deliveries | `schedule_executions.status='deferred'` = "DURABLE PENDING delivery to the pinned caller" (`daemon/repositories/source/models.py:48-55` — the status vocabulary; the deferral BOOKKEEPING is NOT on this row: it lives in the SCHEDULE row's config JSON, `daemon/sources/adapters/scheduler.py:1572-1589`); re-drive ladder reuse-mode-with-mapping vs re-arm (`scheduler.py:2926-2929`) | schedule execution queries by schedule_id | none instance-keyed | **NO** — §Q6.4 (storage, ownership, LIST/RELEASE both NOT FOUND, and the release item list) |
| Room membership | `chatroom_members.instance_id` (`room/models.py`) | `list_members` (`room/repository.py:877`); `list_member_rooms` `:944` | `leave_room(room_id, instance_id)` (`room/repository.py:1155-1156`, re-read this session — "The row is NEVER deleted (roster history + cursor substrate)") | **EXISTS, NOT WIRED** — NOT FOUND in `instance_lifecycle.py`. Room delivery lane map: idle/queued/waiting/waiting_children members get "(b) enqueue-family under the status CAS" (`room_delivery.py:17-21`) -> a room post wakes a superseded member |
| Mission epochs | `mission_records.anchor_instance_id` (`mission_record/models.py:321`) | `find_open_epoch_by_anchor` (`mission_record/repository.py:92`); `count_epochs_for_anchor` `:314` | `supersede_open_epochs_for_anchor` (`mission_record/repository.py:889-922`) — record-side `open -> superseded` | **EXISTS, wired ONLY in the job_continue lane** (docstring `:896-906`); NOT wired to terminate/supersession |
| Mission commissions | `mission_commissions.worker_instance_id` (`mission_record/models.py`) | `find_outstanding_commission_for_worker` (`mission_record/repository.py:137`) | `transition_commission_state` (`:724`) exists | **NOT WIRED** to instance death |
| Stored watches (mission-GC quarantine) | `stored_watches.watcher_instance_id` / `mission_instance_id` / `work_instance_id` (`job_queue/stored_watch_models.py`; status armed/released/rehydrated) | GC queries by work ids | GC status CAS `armed->released/rehydrated`; the **rehydrated** path re-INSERTS a pure `mission_terminal` row on `original_work_id` (model docstring) — i.e. it re-ARMS a wake | **NO** instance-death releaser; rehydration is a post-mortem wake vector |
| Pause state | `instances.status='paused'` + `paused_at` (`instance/models.py:25`, `:88`); `task.status='paused'` (`task/models.py:84`) | — | resume: Task `PAUSED -> PENDING` (`turn_transitions.py:273`) via dispatch `is_retry` | YES for resume; PAUSED is non-terminal, so supersession must terminalize — a superseded instance left PAUSED keeps every preserved wake (bus watchers, deferred reports) |
| Parent/child hierarchy links | `instance_hierarchy.parent_id/child_id` (`instance/models.py:42-43`) | `get_tree_ids` family | terminate Step 5 parent-side DELETE (`instance_lifecycle.py:5831-5834`); hard_delete both sides (`instance/repository.py:3766-3771`) | YES — wired (parent-link, not wake) |

**Nudge-armed watchers** ride the dependency-bus rows: `instance_nudge` mints a `dependency_watchers` row for out-of-tree
targets (`instance_ops.py:~596-604` docstring) — released by the same terminate bus drain.

## Q6.2 Instance-keyed table census

ORM scan over all `daemon/repositories/**` models: **103 SQLModel tables**, of which **42 carry an instance-ish column**
(field name contains `instance`/`parent`). Migration audit trail: **152 files** under `daemon/migrations/versions/`
(spot-checked against `hard_delete_tree`, which names exactly 10 tables + `instance_ui_prefs` —
`instance_lifecycle.py:3391-3396`, counts dict `:3450-3461`; `instance/repository.py:3773`).

Class key: **(a) wake handle** — can start a new turn on the keyed instance later; **(b) parent-link** — tree/ownership edge
consumed by gates; **(c) bookkeeping** — provenance/audit/usage, never a wake.

| table | key column(s) | class | notes |
|---|---|---|---|
| instances | instance_id, parent_id, metadata JSONB | (the row itself) | NO supersession column/record anywhere (VERIFIED: full model read, `instance/models.py:1-201`) |
| instance_hierarchy | parent_id, child_id | (b) parent-link | released by terminate (parent side) + hard_delete (both) |
| message_queue | instance_id | **(a) wake** | releaser wired (terminate step 4) |
| task | instance_id | **(a) wake** | releaser wired (terminate step 4b; skipped in husk evidence mode) |
| job_queue_items | instance_id | **(a) wake** | releaser wired (terminate step 2) |
| job_locks | instance_id | **(a) wake** (claim serialization) | releaser wired (terminate step 3) |
| job_watchers | instance_id | **(a) wake** | releaser wired (terminate 3.5) |
| dependency_watchers | target_instance_id | **(a) wake** | releaser wired (terminate bus fire+cancel) |
| report_injections | parent_instance_id, child_instance_id, commissioner_instance_id | **(a) wake** (obligation) | **NO instance-death releaser** |
| instance_mappings | agent_instance_id | **(a) wake** (chat + scheduler reuse routing) | repo-side releaser exists; **NOT wired** |
| chatroom_members | instance_id | **(a) wake** (room fan-out enqueue) | `leave_room` exists; **NOT wired** |
| chatrooms | owner_instance_id | (b) ownership | room GC owns lifecycle |
| room_messages | author_instance_id | (c) bookkeeping | transcript |
| mission_records | anchor_instance_id, commissioner_instance_id | **(a) wake** (open epochs gate attestation; nudge lane re-arms) | `supersede_open_epochs_for_anchor` exists; job_continue-only |
| mission_commissions | worker_instance_id, commissioner_instance_id | **(a) wake** (outstanding commission gates) | **NOT wired** |
| stored_watches | watcher_instance_id, mission_instance_id, work_instance_id | **(a) wake** (GC rehydration re-arms mission_terminal watch) | **NOT wired** |
| schedule_executions / _archive | instance_id (the fired target), schedule_id FK | **(a) wake** when status='deferred' (durable pending delivery) | **NOT wired** |
| source_configs | config JSONB `creator_instance_id` (schedule creator) | **(a) wake** (notify target; reuse-mode mapping) | **NOT wired** |
| event | instance_id | (c) bookkeeping (durable bus events) | deleted by hard_delete only |
| instance_ui_prefs | instance_id | (c) bookkeeping | hard_delete only |
| notify_audit | instance_id (actor) | (c) audit ledger | append-only; must SURVIVE |
| instance_ops_audit | created_by_instance_id, target | (c) audit ledger | append-only; must SURVIVE |
| mcp_gateway_audit | instance_id | (c) audit | |
| anomalies (anomaly_reports/anomaly_clusters) | instance_id, tree_root_instance_id | (c) bookkeeping | |
| bash_spawn_registry | instance_id | (c) bookkeeping (process ownership; `cleanup_instance` exists in-memory, terminate `:2940`) | |
| service_tracking | started_by_instance_id | (c) bookkeeping (outlives instance by design) | |
| husk_recovery_ledger | instance_id, parent_id | (b) recovery substrate (+ fabricated `husk-{instance_id}` rows) | `husk_recovery.py:407` |
| snapshots | target_instance_id (SOFT ref) | (c) bookkeeping | |
| skill_usage_records | instance_id | (c) bookkeeping | |
| tool-usage (ToolUsageDaily) | agent-scoped, not instance | (c) | |
| processed_external_messages | instance_id (best-effort pointer) | (c) spool pointer | |
| project_history / project_future | source_instance_id | (c) provenance | |
| projects | creator_instance_id | (c) provenance | |
| prompt_versions | submitter_instance_id | (c) provenance | |
| repair_log (ens_db) | created_by_instance_id | (c) audit | |
| live_view_interactive_views | creator_instance_id | (b) ownership (Q&A answers route to creator; commit lane) | commit delivery wakes creator — release question for the designer |
| prompt_assent_tokens | NOT instance-keyed — mint context is (source, channel, user) | (c) binding-scoped bookkeeping | carries a `superseded` status value (`prompt_assent/models.py:109-118`) — a house precedent for a typed superseded state |
| engine_jobs / engine_runs | no instance column | (c) | |
| blueprint* / memoir* / skill* / pok* / auth* / secrets / view_passcodes / etc. | no instance columns | (c) | |

**Headline:** 42 instance-keyed tables; **12 carry wake semantics**; wired releasers today cover exactly **6**
(message_queue, task, job_queue_items, job_locks, job_watchers, dependency_watchers — all via terminate) + pause-resume;
**6 wake artefacts have NO wired releaser**: `report_injections` obligation rows, `instance_mappings`, the scheduler
reuse/creator keys riding `source_configs` + `schedule_executions`, `chatroom_members`, `mission_records` open epochs +
`mission_commissions`, `stored_watches` rehydration.
**Counting units — the three numbers count DIFFERENT populations; read each against its own unit.** (a) **42** = TABLES
carrying an instance-ish column (scan unit: table; 103 SQLModel tables in total). (b) **12** = wake-semantic ARTEFACT
FAMILIES, not tables: the 6 wired + the 6 unwired families listed above, where the scheduler pair (`source_configs` +
`schedule_executions`) is counted ONCE and the mission pair (`mission_records` + `mission_commissions`) is counted ONCE.
(c) The **14** class-(a) ROWS of the §Q6.2 table = the same population counted per TABLE (12 families + the 2 family-merges
= 14 table rows). (d) The **18** rows of the §Q6.1 inventory are a THIRD unit — ARTEFACT-INVENTORY ROWS (the dependency bus
contributes TWO rows, UP `:1226` and DOWN `:1227`, for ONE table), so 18 is not comparable to 42 or 14. VERIFIED (the rows
were counted in this tree).

## Q6.3 What a husk holds vs a dispatched instance

| | never-dispatched husk (e.g. `797c93b3-cab3-47c4-b251-6f9dc0395d87`) | merely-completed / dispatched instance |
|---|---|---|
| `instances.status` | `idle` (the canonical ghost signature) | `completed` (or running / idle after a turn) |
| `instances.version` | `1` (never bumped — no enqueue happened) | `> 1` (every enqueue bumps it, C4) |
| `instances.last_activity_at` | `NULL` (or within the 60 s spawn-stamp window of `created_at`) | non-null |
| `message_queue` rows | **zero** (`never_dispatched_evidence_expr`, `instance/repository.py:173-177`) | **>= 1** |
| `task` rows | **zero** (`instance/repository.py:178-180`) | **>= 1** |
| checkpoint | none | exists |
| `metadata.dispatch_intent` | stamped at spawn (e.g. kind `schedule-fire`, reason `scheduler-new-instance`, key `scheduler:{source_id}:slot:{run_at}` — `scheduler.py:3497-3519`, `dispatch_intent.py:102-103`) | stamped at spawn as well |
| room roster | may be present (the husk in the addendum sits in the Ari-room roster) | may be present |
| recovery lane | `husk_recovery.classify` maps it to `RECOVERABLE_*` / `BY_DESIGN_IDLE*` (`husk_recovery.py:397-412`, `:319-331`) | not in the husk lane |
| code that already special-cases it | ghost-child filter (`child_reports.py:3998`), canonical ghost probe (`instance/repository.py:1117`), evidence-preserving terminate (`:5814-5816`) | — |
| **what a fence must NOT confuse it with** | a husk is **not** superseded and **not** a standing duty to wake | a completed instance is **not** superseded either |

**A superseded instance is distinguishable from NEITHER today** (§Q3.11(c)) — that is the gap.

## Q6.4 DEFERRED schedule-delivery rows — storage, ownership, LIST/RELEASE, and what a release must touch

**Storage — two different stores, and the lead's path correction.**
- Status vocabulary: `daemon/repositories/source/models.py:ExecutionStatus` (`:40-96`) — **`DEFERRED = "deferred"` at
  `:55`**, with the comment at `:48-54`: a PURE PYTHON member over the existing TEXT column, **NO migration** (the
  migration file set stays byte-for-byte identical). VERIFIED.
- Execution row: `ScheduleExecution` (`:234-248`) — `__tablename__ = "schedule_executions"` (`:236`), indexes on
  `(schedule_id, status)` and `triggered_at` (`:237-240`), `execution_id` PK (`:242`), `schedule_id` FK→`source_configs`
  (`:243`), `triggered_at` (`:244`), **`instance_id` indexed (`:245`)**, `status` (`:246`), `error_message` (`:247`),
  `completed_at` (`:248`); receipt columns `:257-275`. VERIFIED.
- **CORRECTION TO THE LEAD — the deferral bookkeeping is NOT on the execution row.** The episode carrier lives in the
  SCHEDULE row's `source_configs.config` JSON under four keys: `_defer_gen`, `_defer_message_id`, `_defer_count`,
  `_defer_since` (reader `daemon/sources/adapters/scheduler.py:_defer_state:1572-1589`, keys named `:1575-1576`). The
  execution row carries the OUTCOME only; it has no next-fire/reschedule column — its only ordering field is `triggered_at`
  (`:244`). VERIFIED.

**The decisive deferral branch.** `daemon/sources/adapters/scheduler.py:4048-4063` (inside `_emit_scheduled_message`):
`if self._instance_mode == SchedulerInstanceMode.REUSE_INSTANCE:` → `is_active, instance_id, instance_status =
self._is_instance_active()` (`:4049`) → `if is_active and instance_id:` → `await self._defer_delivery(execution_id,
instance_id, instance_status, reason=f"busy_caller: instance still {instance_status}")` (`:4055-4062`) → `return` (`:4063`).
The busy set is `_is_instance_active` (`:1480-1534`): mapping read `get_instance_mapping(self.source_id, self.source_id)`
(`:1503-1506`), instance read `mapping.agent_instance_id` (`:1517`), and
`is_active = instance.status in (RUNNING, WAITING, WAITING_CHILDREN)` (`:1528-1532`) — **`waiting_children` IS in the
deferrable set**. The deferred audit row is written by `_record_execution_complete(deferred_exec_id,
ExecutionStatus.DEFERRED.value, reason)` (`:2811-2813`); the carrier write is `_apply_defer_state(count_delta=1,
count_cap=cap, gen_delta=…, reset_count=…, set_message_id=…, set_since=…)` (`:2788-2795`); the fire outcome is
`FIRE_OUTCOME_DEFERRED_DURABLE` (`:2824`, vocabulary `:417`). VERIFIED.

**Live fixture (front-door evidence, 23:40Z — not re-derivable from code in this worktree).** Schedule
`c0b4320c-6184-486d-a4d6-ec10c498e176` (an hourly re-armed `once` arm) was DEFERRED twice in two consecutive fires while
its owning instance was `waiting_children` — the 23:00Z fire deferred and ran at 23:07Z; the schedule row's
`deferred_count` read 1 after the first deferral and 2 after the second, with `last_execution_status: deferred`. This is
an OBSERVATION, not a code reading; every code claim drawn from it is cited below. (The arm's shape matches §Q8.11: an
agent-driven one-shot re-arms itself while its stored recurrence stays `"once"` and it carries no `chain` block —
`daemon/tools/self_alarm.py:865-897` (payload: `recurrence` `:892`, no `chain` key), re-arm guard `:789-803`, reuse branch
`:814-831`. VERIFIED.)

**Which storage carries `deferred_count` and `last_execution_status` — RESOLVED (neither is a column).**
- `deferred_count` is NOT a column on the schedule model; it is the SCHEDULE row's config-JSON key `_defer_count`, surfaced
  read-side: model field `daemon/services/scheduling_service.py:243`; the docstring states it is "read straight off the
  row's `config` JSON (`_defer_count` — the carrier's authoritative counter)" (`:974-975`); the read is
  `deferred_count = int(config.get("_defer_count") or 0)` (`:999`), assembled into the detail (`:1020`). The carrier write
  increments it (`count_delta=1`, `scheduler.py:2788-2795`). ⇒ the fixture's **`deferred_count: 1 → 2` maps to the config
  key `_defer_count`**, not to a column. VERIFIED.
- `last_execution_status` is NOT a column either; it is a READ-SIDE DERIVATION from the LATEST `schedule_executions` row:
  `scheduling_service.py:_last_execution_status:932-953` (`repo.get_latest_execution(schedule_id)` → `.status`), model field
  `:248`, assembled `:1021`, and the same derivation on the REST surface `daemon/routers/schedules.py:181-190` (echoed
  `:216`) and `:674-705`. The row whose status is `"deferred"` is the audit row written at `scheduler.py:2811-2813`. ⇒ the
  fixture's **`last_execution_status: deferred` maps to the latest execution row's `status`**, NOT to a schedule column.
  VERIFIED.
- The model's own comment is the trap-avoidance for the release design: `deferred_count` RESETS to 0 on the next DIRECT
  dispatch, so "the authoritative pending-delivery indicator is the generation marker, not this field"
  (`scheduling_service.py:237-242`); the reset is `_clear_episode` → `_apply_defer_state(clear_since=True,
  clear_message_id=True, reset_count=True)` (`scheduler.py:2896-2898`). VERIFIED.

**Ownership expression — the lead's `wake_target_instance_id` COLUMN is NOT FOUND; the owner is resolved at FIRE time.**
- **NOT FOUND as storage.** The schedule row (`daemon/repositories/source/models.py:SourceConfig:99-119`) has no
  `wake_target_instance_id` column (fields: `source_id`, `source_type`, `name`, `config`, `credentials`, `enabled`,
  `autostart`, `status`, `error_message`, `created_at`, `updated_at`). The only occurrences of the string in `daemon/` are a
  TOOL-RESULT payload key: `daemon/tools/self_alarm.py:1286` and `:1437`. VERIFIED (the column does not exist).
- **How the deferral decision actually learns the owning instance:** at fire time, through the reuse resolution — the
  mapping read `get_instance_mapping(self.source_id, self.source_id)` (`scheduler.py:1503-1506`) → `mapping.agent_instance_id`
  → the instance read (`:1517`) → the active set (`:1528-1532`). The mapping row is written by the fire path
  `mapper.get_or_create_instance(source_id=self.source_id, external_user_id=self.source_id, …)` (`:3497-3519`) and by the
  self-alarm binding `create_instance_mapping(source_id=…, external_user_id=source_id, agent_instance_id=caller_instance_id,
  metadata={source, bound_to_caller, caller_instance_id})` (`daemon/tools/self_alarm.py:968-982`). The creator key is a
  SEPARATE, weaker link — `config["creator_instance_id"]` (`daemon/services/scheduling_service.py:1179-1180`), which
  REST-created rows never carry (`:107-112`). VERIFIED.

**LIST by owner instance — NOT FOUND.** `schedule_executions.instance_id` is indexed (`models.py:245`) but NO selector
filters on it: the only listers are schedule-keyed — `list_schedule_executions(schedule_id, …)` (`repository.py:1739-1754`),
`get_latest_execution` (`:1756-1765`), `get_running_executions` (`:1767-1778`), `select_supervisor_candidates`
(`:2178-2223`); the only two `ScheduleExecution.instance_id` predicates in `daemon/` are WRITES
(`repository.py:2070`, `:2161`/`:2165`), never a list. VERIFIED (searched the whole tree). An implementation would have to
compose: **instance → mapping** (`get_instance_mapping_by_instance`, `repository.py:1295-1304` — `.first()` only, no
source_type filter, so an instance with both a chat mapping and a self-alarm mapping is AMBIGUOUS) → `mapping.source_id`
(for a self-alarm this IS the schedule id) → `list_schedule_executions(schedule_id)` → filter `status == "deferred"`
client-side. VERIFIED for each function; INFERRED as the composed path (no such composed function exists).

**RELEASE by owner instance — NOT FOUND.** Nearest partials, all of them schedule- or message-keyed rather than
instance-keyed:
1. `SQLModelMessageQueueRepository.abandon_pending(message_id)` (`daemon/repositories/message_queue/repository.py:860-892`)
   — ONE guarded `status IN ('ready','retrying')` abandon of a single still-pending delivery; used by the age-cap leg
   (`scheduler.py:2251-2277`). VERIFIED.
2. `_clear_episode` (`scheduler.py:2883-2908`) → `_apply_defer_state(clear_since=True, clear_message_id=True,
   reset_count=True)` (`:2896-2898`) — a SCHEDULE-scoped carrier clear on a DELIVERED occurrence; it does NOT clear
   `_defer_gen` and is not instance-keyed. VERIFIED.
3. terminate's queue/task delete — `DELETE FROM message_queue WHERE instance_id` (`daemon/services/instance_lifecycle.py:5799-5802`)
   and `DELETE FROM task WHERE instance_id` (`:5817-5820`; skipped in evidence-preserving mode `:5814-5816`). VERIFIED.
4. source GC by schedule — `gc_archive_and_delete` deletes `ScheduleExecution` rows **by `schedule_id`**
   (`daemon/repositories/source/repository.py:1176-1180`): the only place deferred rows are ever removed. VERIFIED.

**What terminate does to a deferred delivery TODAY.** The pending DELIVERY is destroyed (the queue row + the Task row) but
the AUDIT row and the CARRIER survive: `schedule_executions` keeps a `deferred` row whose `instance_id` points at a dead
instance, and the schedule row's `_defer_message_id` points at a deleted queue row. VERIFIED (by the four anchors above).
The supervisor's candidate selector EXCLUDES `deferred` (`repository.py:2200-2223` — it selects only
`never-started`/`failed-to-dispatch`, or stale `dispatched`/`triggered`), so a reconcile sweep cannot hang there unchanged.
VERIFIED.
- **Natural seam (INFERRED):** the terminate seam itself — `daemon/services/instance_lifecycle.py:5450`
  `_terminate_instance_db_sync`, where the six wired releasers live (e.g. `:5799-5820`) — so the tombstone write and a
  schedule release become adjacent. The periodic alternative is the supervisor (`daemon/services/scheduled_fire_supervisor.py:274`
  `_run` → `:534` `sweep_once`) but it needs a NEW selection clause; the boot alternative is
  `daemon/services/boot_consistency_reconciler.py:341` `reconcile_boot_consistency` (instance/task-scoped, not
  schedule-scoped). INFERRED (the seams exist; the choice is the designer's).

**RELEASE CONSEQUENCE — "a release for instance I must reset or delete the following so a fire deferred before T can never be
delivered after T".** The items, each cited:
1. **The pending delivery vehicles for I** — the `message_queue` row(s) (`message_queue.instance_id`; releaser
   `delete_by_instance`, `daemon/repositories/message_queue/repository.py:1342-1349`; the terminate path's DELETE
   `instance_lifecycle.py:5799-5802`) and the PENDING `task` row(s) (`task.instance_id`; terminate `:5817-5820`, skipped in
   evidence mode `:5814`). A single guarded abandon exists (`abandon_pending`, `message_queue/repository.py:860-892`). VERIFIED.
2. **The carrier keys on the SCHEDULE row's config JSON** — `_defer_message_id` (the stale marker), `_defer_since` (the
   age-cap clock), `_defer_count` (the visible counter) and `_defer_gen` (the generation marker): writer
   `apply_scheduler_defer_state` (the four key semantics at
   `daemon/repositories/source/repository.py:525-535`, the dialect-aware SQL fragments `:594-600`); the nearest clear is
   `_clear_episode` (`scheduler.py:2896-2898`), which does NOT touch `_defer_gen`. VERIFIED.
3. **The deferred AUDIT rows** — the `schedule_executions` rows with `status='deferred'` and `instance_id = I` (`:245`):
   there is NO instance-keyed selector (NOT FOUND — LIST/RELEASE above); the only removal path is the schedule-scoped GC
   (`repository.py:1176-1180`). Whether they are deleted or kept as history is a designer choice. VERIFIED / NOT FOUND.
4. **Any in-memory pending state in the adapter** — the age-cap clock `self._defer_since_in_memory` (`scheduler.py:2801`,
   cleared only by `_clear_episode` `:2907`); process-local, reset by a restart. VERIFIED.
5. **THE ENQUEUE-SIDE POINT — and a correction to the premise.** A deferred delivery is not a pending *intent*: it is a REAL
   enqueue — `enqueue_message_job(instance_id=…, message=scrubbed, source="scheduler", priority=…, metadata=…,
   idempotency_key=key)` (`scheduler.py:2673-2682`) creates the PENDING Task + `message_queue` row + JobItem, and the
   instance's next turn picks it up through the ordinary queue claim. The LATER PASS on the next fire is the
   coalesce-then-enqueue branch of `_defer_delivery`: the carrier is re-read (`:2511-2516`), `_delivery_task_is_live(marker)`
   decides (`:2528`), a live delivery is COALESCED IN PLACE (`:2541-2543` → `update_ready_content`,
   `daemon/repositories/message_queue/repository.py:786-826`, guarded `status IN ('ready','retrying')` `:801-803`), and a
   vanished row is a ROLLOVER to a fresh generation (`:2566-2572`) whose fresh delivery is enqueued again (`:2573-2580`).
   ⇒ **Removing the carrier alone does NOT make the later pass a no-op**: with no marker the next fire takes the
   marker-miss branch (`:2582-2589`) and enqueues a FRESH deferred delivery to the SAME target, because the binding still
   resolves to I (`scheduler.py:1503-1506`, `:1517`). What makes the later pass a no-op is DISARMING the arm
   (`enabled=False`, or `status` in {`cancelled`, `stopped`} — the derived armed gate
   `daemon/services/scheduling_service.py:is_armed:680-690`, surfaced as `armed` `:256-258` and computed `:1024`) or
   REPOINTING the binding away from I (delete/repoint the mapping row — `repository.py:1330-1342`). The carrier clear plus
   the vehicle deletes are what make the PRE-T delivery impossible and the operator surface honest (the authoritative
   pending-delivery indicator is the generation marker, not `deferred_count` — `scheduling_service.py:237-242`). VERIFIED.

**BASELINE (mandatory — zero behaviour change for a NON-superseded `waiting_children` instance).** What such an instance
observes TODAY on a deferred fire — the pin set:
1. The fire's outcome is `FIRE_OUTCOME_DEFERRED_DURABLE` (`scheduler.py:2824`; vocabulary `:417`); the branch returns at
   `:4063` — no new instance, no direct turn. VERIFIED.
2. The instance's own row is UNCHANGED — the deferral path writes no instance row (`:2483-2835`). VERIFIED.
3. A PENDING Task + `message_queue` row + JobItem is created for that instance (`:2673-2682`) and is delivered on its next
   turn by the ordinary queue claim. VERIFIED (the enqueue); INFERRED (the claim semantics — the pool loop body was not read).
4. Body: `[DEFERRED — <n|cap+> occurrence(s) coalesced]` plus the continuation text (`:1686-1708`). VERIFIED.
5. Metadata: `scheduler.execution_id = "deferred-<uuid>"`, `trigger_type="scheduled"`, `trigger_time`, `instance_mode`,
   `deferred=True`, `deferred_count`, `target_status="waiting_children"`; plus `agent`, `force_new_instance=False`,
   `deferred_execution_id` (`:1710-1733`). VERIFIED.
6. `schedule_executions` row: `execution_id="deferred-<uuid>"`, `instance_id=<the pinned caller>`, `status="deferred"`,
   `error_message="busy_caller: instance still waiting_children"`, `triggered_at=now`, `completed_at` set by the completion
   write (`models.py:242-248`; write `scheduler.py:2811-2813`). VERIFIED.
7. Schedule-row config keys after the deferral: `_defer_count` (incremented), `_defer_message_id`, `_defer_since`, and
   `_defer_gen` (bumped on a fresh generation) (`:2788-2795`). VERIFIED.
8. Log line (WARNING): `"Scheduler %s: scheduled fire DEFERRED to the pinned caller %s (status=%s, message_id=%s,
   generation=%s, reason=%s)"` (`:2814-2823`). VERIFIED.
9. Operator surface: `last_execution_status == "deferred"` and `deferred_count == n` on the schedule listing
   (`daemon/routers/schedules.py:181-190`, `:216`, `:674-705`; `scheduling_service.py:932-953`, `:999`, `:1020-1021`). VERIFIED.
10. Bounds: count cap 16, age cap 86400 s (`daemon/config.py:4060-4078`; `_defer_bounds` `scheduler.py:1552-1570`). VERIFIED.

**Branch inventory (defer vs deliver vs drop).**

| condition | outcome | anchor |
|---|---|---|
| reuse_instance + status RUNNING/WAITING/WAITING_CHILDREN | DEFER (durable pending delivery + a `deferred` audit row) | `scheduler.py:4048-4063`, `:1528-1532` |
| semaphore timeout + a resolvable deferrable target | DEFER (same `_defer_delivery`) | `scheduler.py:2951-2962` |
| semaphore timeout + no deferrable target | RE-ARM: a `deferred`-status audit row for a RE-ARM (not a pending delivery), one-shot NOT consumed | `scheduler.py:2963-2966`, `:2986-3015` |
| reuse_instance, target not active / new_instance mode | DELIVER (normal `_execute_run`) | `scheduler.py:4084-4095` |
| metric condition says skip/error | DROP: one `skipped_by_condition`/`condition_error` row, NO instance/Task/queue row | `scheduler.py:3984-4000` |
| past-lateness-cap one-time | SKIPPED audit row, no dispatch | `scheduler.py:1386-1392` |
| manual trigger to a busy caller | legacy SKIPPED callback (NO deferral) | `scheduler.py:4166-4185` |
| adapter without the delivery substrate | legacy SKIPPED / `FIRE_OUTCOME_FAILED` | `scheduler.py:2504-2509`, `:4064-4082` |
[all rows VERIFIED]

---

# Q7 - AUDIT + METRICS PATTERN

## Q7.1 Two concrete typed-refusal examples to copy

**Example 1 — the instance-ops protected-gate refusal (DB ledger, two-tier).**
- Typed token constants: `GATE_TOKEN_CONFIRMATION_REQUIRED = "protected-target-confirmation-required"`,
  `GATE_TOKEN_CONFIRMATION_MISMATCH = "confirmed-target-mismatch"`,
  `GATE_TOKEN_NO_USER_PROVENANCE = "no-user-provenance"` — `daemon/tools/instance_ops.py:211-213` (re-read this session;
  the agent-satisfiable vs not split `:200-219`).
- House refusal envelope: `_refusal(label, token, message)` -> `f"Error: {label} REFUSED — reason={token}: {message}"` —
  `daemon/tools/instance_ops.py:259-261` (re-read this session). The token is returned STRUCTURALLY, never regex-recovered
  (`:221-228`).
- Audit row: `_write_protected_refusal` -> `audit.write_refusal(...)` (`daemon/tools/instance_ops.py:546-565`) ->
  `InstanceOpsAuditRepository.write_refusal` (`daemon/repositories/instance_ops/repository.py:284-311`) -> **table
  `instance_ops_audit`**, `outcome="refused"` (constant `OUTCOME_REFUSED` `repository.py:63`), `error_message` = full refusal
  text, plus provenance columns from the same verdict object the gate keyed on (`models.py:74-91`).
- Tier contract: **Tier 1 same-transaction** (terminate via the `audit_sink` hook — `instance_lifecycle.py:5836+` "Invoked
  AFTER the cascade writes and BEFORE the commit") vs **Tier 2 write-ahead** (`pending -> committed/error`;
  `models.py:9-27` docstring). A destructive act that cannot be audited never happens.

**Example 2 — the notify_user refusal ledger (security-signal audit, budget-neutral).**
- Typed outcome: `OUTCOME_REFUSED = "refused"` — `daemon/repositories/notify_audit/models.py:86` (terminal outcomes
  vocabulary `:86-90`).
- Writer: `NotifyAuditRepository.write_refusal(agent_id, instance_id, source_id, target_hash, refusal_reason, body_length,
  body_sha256, detail)` (`daemon/repositories/notify_audit/repository.py:145-174`) -> **table `notify_audit`**,
  `action="notify_user"`, refusal rows NEVER consume budget ("the security signal", N3, `:151-153`).
- Variant on a different substrate (journal, not DB): db-preflight refusal event `EVENT_REFUSED = "db_preflight_refused"`
  (`daemon/tools/upgrade_db_preflight.py:145`) appended best-effort-never-raises via
  `uj.journal_history_append(install_dir, udp.EVENT_REFUSED, detail)` (`daemon/tools/upgrade_tools.py:2014`) — the
  upgrade-journal history ledger.

**Pattern to copy for a supersession fence:** token constant(s) + `_refusal`-shaped envelope + a `write_refusal` row in an
append-only audit table keyed (action, target, outcome, reason) — `instance_ops_audit` is the closest fit
(action=`instance_superseded`/`wake_refused_superseded`, target=the superseded instance id).

## Q7.2 Counters / structured log events — registration path

Two registries; both are catalog-first (an unregistered name is REFUSED, never silently accepted):

1. **Event kinds** (structured emissions): `daemon/services/event_registry/catalog.py` — a `KindSpec` in `CATALOG` (`:134`;
   worked example `instance_terminalized` `:137-174`; the event_bus family derives one KindSpec per EventKind enum member
   `:99-131`). `KIND_INDEX` builds at `:432`; `DEFERRED_V2_KINDS` at `:436`. Emission: `record(kind_id, **dims)` —
   `daemon/services/event_registry/emit.py:96-142`; an unknown kind is refused + counted
   (`record_refused_unknown_kind_total`, `emit.py:121-130`); a lag dim on a non-measurable kind is stripped + counted
   (`:133-139`). Module counters live in `_counters` (`emit.py:57-65`).
2. **Metrics families** (the `/metrics` exposition): the P6/T6.3 ceremony requires FOUR artifacts, all in
   `daemon/services/metrics_query/wiring/adjudication.py`: a verdict row in `CATALOG_FAMILY_VERDICTS` (`:67`), a member in
   `REGISTERED_FAMILIES` (`:128`), a band in `FAMILY_SERIES_BANDS` (`:202`), plus label `allowed_values` in the closed
   vocabulary `daemon/services/metrics_query/wiring/vocab.py` (AM-2: "a producer that grows a new value must grow the
   vocabulary with it, or the value folds to `other`", `vocab.py:8-22`).
   `daemon/services/engine/projection.py:43-44` states the same three-part contract.

**Concrete steps to register a new counter/event for supersession:**
1. Event kind: add `KindSpec(kind_id="instance_superseded", klass=EventClass.TERMINALIZATION, ...)` to `CATALOG` in
   `catalog.py` (KIND_INDEX is derived; do NOT add to DEFERRED_V2_KINDS). Emit via `record("instance_superseded", ...)`.
2. Metrics family: verdict row + `REGISTERED_FAMILIES` member + `FAMILY_SERIES_BANDS` band in `adjudication.py`; declare
   every label's `allowed_values` in `vocab.py`; if a label category (e.g. tool-category) changes, bump
   `VOCABULARY_VERSION` in `daemon/checkpoint_metrics.py:301` and regenerate
   `.agents/shared/metrics/tool-categories.json` (never hand-edited; generator mode
   `ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT`).
3. Pins that must move IN THE SAME CHANGE: `tests/unit/metrics/test_metrics_family_adjudication.py` (registry ==
   REGISTERED_FAMILIES `:577-592`, every metric family registered `:633`, VOCABULARY_VERSION assert `:1056`);
   `tests/unit/metrics/test_metrics_vocabulary_amendment.py` (`:49`); `tests/unit/test_pok_grant_pins.py` (`:323`); the
   per-tool registration pins (`tests/unit/test_*_registration.py` — precedent: commit 988e84188 updated 9 of them for the
   view-qa grant).

## Q7.3 Existing pin candidates (tests that already reference the surface)

No tests were run. Counts are `grep -rl` over `tests/` (files containing the token) — part 4's census, carried intact.

| surface | token | files | representative test files |
|---|---|---|---|
| S1 JOB_EVENT delivery | `notify_work_watchers` | 31 | `tests/job_queue/test_work_notifier_defect1_pins.py`, `tests/e2e/test_sched_fire_watch_pg_out_of_tree.py` |
| S2 instance_nudge | `instance_nudge` | 19 | `tests/unit/test_instance_ops_behaviour.py`, `tests/integration/test_report_recipient_routing_d1.py` |
| S3 instance_reclaim | `instance_reclaim` | 3 | `tests/unit/test_instance_ops_behaviour.py`, `tests/unit/test_instance_ops_registration.py` |
| S5 RDRS terminal-parent revive | `_try_revive_terminal_parent` | 2 | `tests/unit/test_report_delivery_recovery_service.py`, `tests/unit/services/test_wc_orphan_and_suppression_pins.py` |
| S6 bus fire -> child report | `fire_for_terminal_child` | 2 | `tests/test_dependency_bus.py`, `tests/unit/services/event_registry/test_bridges.py` |
| S6 delivery | `_fire_terminal_child_and_deliver` | 2 | `tests/unit/test_reconciler_wedge_fix.py`, `tests/unit/services/event_registry/test_bridges.py` |
| S9 answers (helper) | `answer_questions_via_instance` | 8 | `tests/job_queue/test_job_answer_tool.py`, `tests/job_queue/test_job_answer_target_resolution.py` |
| S9 answers (resume family) | `resume_processing_job` | 37 | `tests/e2e/test_answer_dismiss_flow.py`, `tests/test_question_dismiss.py` |
| S10 job_continue | `job_continue` | 32 | `tests/e2e/test_e2e_jober_orchestration.py`, `tests/job_queue/test_observer_hardening_f13_f14_f15.py` |
| S11 resume_instance | `resume_instance` | 48 | `tests/e2e/test_resume_after_pause_with_children_completing_during_pause.py` |
| S13 HTTP messages | `instances/{instance_id}/messages` | 13 | `tests/e2e/test_e2e_workflows.py`, `tests/e2e/test_mcp_tools.py` |
| A14 agent send_message | `_route_send_message` | 3 | `tests/tools/test_send_message_status_guard.py`, `tests/unit/tools/test_instance_tools.py`, `tests/unit/services/test_b1_wc_durable_send.py` |
| A15 boot auto-continue | `continue_running_instances_after_restart` | 5 | `tests/unit/test_wedge_capture_boot_record.py`, `tests/unit/tools/test_promote_txn_hold.py` |
| A15 orphan sweep | `sweep_orphaned_live_turns` | 3 | `tests/unit/services/test_boot_orphan_sweep.py`, `tests/unit/services/test_boot_consistency_pins.py` |
| A16 retry re-drive | `reset_stuck_message_to_ready` / `find_retry_ready_messages` | **0 / 0** | **NOT FOUND by symbol** — but covered under other names: `tests/unit/test_message_queue_boot_recovery.py` (3 files), `tests/message_queue_redesign/test_atomic_dequeue.py`, `tests/message_queue_redesign/test_message_flow.py` |
| A17 watchdog | `waiting_children_watchdog` | 28 | `tests/job_queue/test_vgap_greens.py` + 27 more |
| A18 mission-settled | `mission-settled` | 1 | `tests/unit/services/test_mission_obligation_parity_pins.py` |
| A19 heal paths | `mission_strand_healer` / `heal_instance` | 2 | NOT FOUND as a dedicated "heal starts a turn" pin — correctly, because no heal path starts a turn |
| S-a chat ingress | `_handle_message` | 13 | `tests/test_discord_adapter.py`, `tests/e2e/test_e2e_mock_source_jobs.py` |
| S-d Ari-room | `room_delivery` | 16 | `tests/unit/routers/test_room_sse_resolution.py`, `tests/packs/engine_mutation_matrix.py` |
| B.1 husk discriminators | `never_dispatched_state_expr` | 2 | `tests/unit/repositories/test_never_dispatched_state_expr_fingerprint.py`, `tests/unit/services/test_husk_recovery_instance_side.py` |
| B.1 canonical ghost | `never_dispatched` | 14 | `tests/unit/test_pause_never_dispatched_ghosts.py` (lockstep pin named at `daemon/repositories/instance/repository.py:160`), `tests/job_queue/test_watcher_loss_terminal_strand.py` |
| choke point | `enqueue_message_job` | 71 | `tests/test_injection_api.py`, `tests/job_queue/test_option_b_message_routing.py` |

**Coverage verdict:** 19 of 21 surface tokens have at least one existing test reference. The two NOT FOUND by symbol are
covered by behavioural pins under other names. VERIFIED by grep (part 4).

## Q7.4 ANSWER — can the house pattern carry a NEW NAMED COUNTER and an audited "skipped" outcome with NO LLM call?

**Verdict: YES — both are supported deterministically, and neither needs a migration, a vocabulary bump, or an LLM call.
The cost is (a) a canonical metric NAME, (b) a family decision, and (c) ONE new audit outcome token.** Every claim below is
read in this worktree; tags are per claim.

**(1) The exact declaration site for a new named counter.** The canonical registry is
`daemon/checkpoint_metrics.py` (rendered by `render_metrics`; registry objects appended in `_register` `:526-529`); the
declaration function is **`register_counter(name, label_keys=(), allowed_values=None, help=None, *, family=None,
source_idiom="registry", durability="process", cardinality_weight=1, chart_role=None)` (`:1179-1208`)** — a worked example is
`ensemble_metrics_cap_rejected_total` (`:1365-1372`). VERIFIED.
- **The name must be canonical**: `_validate_metric_name` (`:547-556`) enforces `^ensemble_[a-z0-9_]+$` (`_NAME_RE` `:110`).
  The ruling's bare `supersede_skipped_standing_duty` is therefore NOT a legal metric name — the canonical form is
  `ensemble_supersede_skipped_standing_duty_total` (house convention: `ensemble_` prefix, `_total` suffix). VERIFIED.
- **Labels**: a counter registered with NO label keys declares NO `allowed_values`, so nothing is owed to the closed label
  vocabulary (`daemon/services/metrics_query/wiring/vocab.py:8-22` — AM-2 binds per LABEL KEY) and **no
  `VOCABULARY_VERSION` bump** is needed (`daemon/checkpoint_metrics.py:301` = 12); that bump is owed only when a label
  vocabulary grows. VERIFIED (constant read; the bump rule is §Q7.2's house contract).
- **Family**: a metric registered WITHOUT an explicit `family=` IS its own family (`checkpoint_metrics.py:686`), and the
  family catalog is DERIVED from the registry (`:306-307`). But the metrics-query lane's pins make a NEW family expensive:
  `registered_families() == set(adjudication.REGISTERED_FAMILIES)`
  (`tests/unit/metrics/test_metrics_family_adjudication.py:579-581`), every registered family needs a band entry
  (`:583-595`), and every registered family metric's family must be in `REGISTERED_FAMILIES` (`:630-636`). ⇒ either give
  the counter an EXISTING registered family (`family="F0.2"`, the canonical-registry family) so it joins that family and
  creates no new one, or register the new family in THREE places (`CATALOG_FAMILY_VERDICTS` `adjudication.py:67`,
  `REGISTERED_FAMILIES` `:128`, `FAMILY_SERIES_BANDS` `:202`) and set its band. VERIFIED (pins read).
- **The remaining pins are absence-style, not exhaustive**, so a new name does not break them: `test_no_out_metric_is_registered`
  (`:598-602`) forbids only the `OUT_METRIC_NAMES`; `test_the_f21_phase_families_are_absent` (`:615-619`) forbids two
  specific names. The narrowing pin (`tests/unit/metrics/test_metrics_registry_narrowing.py:139-147`) requires any
  non-P4-family metric to carry `source_idiom="registry"`, `durability="process"`, `cardinality_weight=1`,
  `chart_role=None` — the `register_counter` DEFAULTS satisfy it exactly. VERIFIED.
- **The house-native alternative: an EVENT KIND instead of a counter.** Add `KindSpec(...)` to `CATALOG`
  (`daemon/services/event_registry/catalog.py:134`; worked example `instance_terminalized` `:137`), emit via
  `record(kind_id, **dims)` (`daemon/services/event_registry/emit.py:96-146`); `KIND_INDEX` is DERIVED (`:432`), the catalog
  is validated at import (`:425-429`), and an unregistered kind is REFUSED and counted (`:121-126`). A dim of
  `reason="standing-duty"` carries the discriminator with no label vocabulary at all. VERIFIED.

**(2) The audit OUTCOME vocabulary — it IS closed, and the cost is code-level only.**
- `instance_ops_audit` declares exactly FIVE outcome values: `OUTCOME_PREVIEWED`, `OUTCOME_PENDING`, `OUTCOME_COMMITTED`,
  `OUTCOME_REFUSED`, `OUTCOME_ERROR` (`daemon/repositories/instance_ops/repository.py:59-64`); the model docstring repeats
  the closed set (`daemon/repositories/instance_ops/models.py:74-75`). **There is no `skipped` token** (NOT FOUND — grep
  over `daemon/repositories/instance_ops/`). VERIFIED.
- **The COLUMN is plain TEXT, so no DDL is owed**: `outcome: str = Field(sa_column=Column("outcome", Text, nullable=False))`
  (`models.py:152`); the migration is `outcome TEXT NOT NULL`
  (`daemon/migrations/versions/20261021_120000_create_instance_ops_audit.sql:105`) with only an index on
  `(outcome, created_at)` (`:121-122`) — **no CHECK constraint, no enum type**. ⇒ a new "skipped" token needs **NO migration
  and no DDL delta**; the closure is a PYTHON-level convention only. Cost: one constant beside `:59-64` + one line in the
  model docstring (`:74-75`). VERIFIED.
- `notify_audit` is a DIFFERENT store with its own closed terminal vocabulary
  (`daemon/repositories/notify_audit/models.py:82-86` — dispatched/delivery_failed/rate_limited/delivery_unknown/refused) and
  is the wrong home for a supersession decision (it is a notification/budget ledger). VERIFIED.

**(3) Which existing writer an audit row would use — `write_refusal` is the WRONG one; name the non-refusal sibling.**
- `InstanceOpsAuditRepository.write_refusal(...)` (`repository.py:284-315`) hardcodes `outcome=OUTCOME_REFUSED` (`:308`) and
  puts the refusal text in `error_message`. A "skipped" row written through it would be a FALSE refusal — nothing was
  refused; the act was deliberately NOT taken. VERIFIED.
- **The non-refusal sibling is `write_audit_and_act`** (`repository.py:88-152`): it takes `outcome` as a PARAMETER (`:98`),
  writes it (`:134`), and `act` is OPTIONAL (`:108`, invoked only when given `:150-151`) — so it can write a row with NO
  destructive act. It is the Tier-1 shape: the CALLER owns the `Session`, the row is added and flushed into the caller's
  transaction (`:145-149`), so a "skipped" row can ride the caller's own transaction. VERIFIED.
- `write_preview` (`:244-282`) hardcodes `outcome=OUTCOME_PREVIEWED` (`:267`) — a dry-run preview, NOT a skip;
  `write_audit_ahead` (`:157` ff.) hardcodes `outcome=OUTCOME_PENDING` (`:186`) — the Tier-2 write-ahead. Neither fits a
  terminal "skipped". VERIFIED.
- ⇒ the cheapest correct shape is `write_audit_and_act(session, action="instance_supersede_skipped_standing_duty",
  target=<instance id>, outcome="skipped", error_message=<reason>)` with `act=None`, after adding the token to the constants;
  or a small `write_skip` sibling mirroring `write_refusal` if the row must not share a caller's transaction. VERIFIED
  (the writers, read); INFERRED (this recommendation).
- **Budget**: the terminate budget rail counts rows with `outcome='committed'` under the specific action
  (`repository.py:335`, `:361`; `ACTION_TERMINATE` `:68`) — a "skipped" row under a DIFFERENT action therefore consumes no
  terminate budget, and even under the same action the `outcome == OUTCOME_COMMITTED` predicate excludes it. VERIFIED.

**(4) The path is deterministic.** The whole decision is DB reads plus pure-Python writes: read the supersession record,
read the schedule's `enabled`/`status` + the binding, decide "standing-duty", skip, then increment a counter (arithmetic
under a lock) and write one audit row (SQL). `emit.record` never raises and never calls a model
(`daemon/services/event_registry/emit.py:96-120`); the audit writers are SQL-only. **No LLM call exists on this path.**
VERIFIED.

## Q7.5 The IN-FLIGHT question and the typed-token conventions (front door, 00:15Z)

**The rule this lane must design to.** Tonight a sanctioned retire run executed IN-SEAT carried **NO job row and NO typed
`kind=` token**, so a cross-project census read "no reclaim lane in flight" while a reclaim was live. The rule: **EVERY
lifecycle act — supersede, skip, release, retire — writes an auditable record with a typed reason AT the moment of the act,
INCLUDING its in-flight state** (e.g. tombstone written, releases still pending), **never only in the actor's transcript or
context.** This subsection answers the two questions that rule poses for the pattern §Q7.4 cites.

### (1) Can the §Q7.4 pattern represent an IN-FLIGHT state that a SECOND ACTOR can READ BACK? — YES, but only in aggregate.

- **The ledger is append-only with OUTCOME TOKENS, not a status column.** `instance_ops_audit`
  (`daemon/repositories/instance_ops/models.py:50-160`; `__tablename__` `:93`); the only state-ish column is
  `outcome: str = Field(sa_column=Column("outcome", Text, nullable=False))` (`:152`) — plain TEXT, DDL `outcome TEXT NOT
  NULL` (`daemon/migrations/versions/20261021_120000_create_instance_ops_audit.sql:105`), no CHECK constraint. VERIFIED.
- **In-flight IS expressible — with the EXISTING token `OUTCOME_PENDING` (`:61`).** The Tier-2 write-ahead writer
  `write_audit_ahead` (`daemon/repositories/instance_ops/repository.py:157` ff.; `outcome=OUTCOME_PENDING` `:186`) inserts
  the intent FIRST, and `settle_audit(row_id, outcome, error_message, after)` (`:205-239`) moves the row to
  `committed`/`error` (`:226`). A crash mid-act leaves a durable `pending` row. VERIFIED.
- **The read-back path a second actor uses today:** `count_pending()`
  (`daemon/repositories/instance_ops/repository.py:374-388`) and `oldest_pending_age_seconds()` (`:390-411`), surfaced as
  the `audit_pending` block of the `fleet_capacity_summary` tool (`daemon/tools/instance_read.py:2581-2591`; the tool
  `:1332`; its docstring `:1384`). VERIFIED.
- **⚠ THE GAP — say it plainly: there is NO per-target reader.** Both readers are AGGREGATE. No repository function
  returns the in-flight row for a given instance: the repository's complete method set is `write_audit_and_act`,
  `write_audit_ahead`, `settle_audit`, `write_preview`, `write_refusal`, `count_committed_terminates`,
  `count_committed_protected_terminates`, `count_pending`, `oldest_pending_age_seconds`. The `action` and `target` columns
  ARE indexed (`idx_instance_ops_audit_action_created`, `idx_instance_ops_audit_target`, migration `:115-122`), so a
  per-target query is possible — **the FUNCTION does not exist**. ⇒ a second actor asking "is instance I's supersession in
  flight?" gets NO answer today. VERIFIED.
- **The nearest pattern that expresses in-flight AND is readable PER INSTANCE: `notify_audit`.** It is append-only with
  outcome tokens (`daemon/repositories/notify_audit/models.py:82-86` plus `OUTCOME_ACCEPTED`), and its in-flight state is
  "accepted, not yet delivered": `insert_accepted` (`daemon/repositories/notify_audit/repository.py:82-106`,
  `outcome=OUTCOME_ACCEPTED` `:106`) then `update_outcome` (`:118` ff.). It HAS the per-instance reader
  `last_accepted_class_created_at(instance_id=...)` (`:177`), the per-target counter `count_accepted_for_target(...)`
  (`:198`), and the sweeper `sweep_stale_accepted(...)` (`:231`; accepted → `delivery_unknown` `:252`/`:258`). VERIFIED.
- **The house's canonical DURABLE in-flight record: the upgrade journal's `pending_op`** — "null | D-FA1.1 record (ONE op
  at a time)" (`daemon/tools/upgrade_journal.py:48`; the journal field map `:44-54`) — with the shell-owned `in_flight`
  heartbeat (`in_flight.last_heartbeat` `:166`/`:573`; `in_flight.owner_pid` `:673`; default `None` `:179`), the liveness
  predicates `txn_heartbeat_stale` (`:643`), `txn_owner_dead` (`:661`), `txn_identity` (`:721`), and **the reader a second
  actor uses: `reconcile_pending_op(install_dir)` (`:5368`)** — the periodic reconcile sweep calls exactly that function
  (`daemon/services/upgrade_journal_sweep.py:7-10`). VERIFIED. This is the pattern the front door's rule describes: a
  durable record whose IN-FLIGHT state (written, not yet settled) is readable and sweepable by an actor that was not the
  writer.
- **A job row is today's in-flight signal — and it is NOT sufficient.** `job_queue_items.admission_state` carries the
  four-value `AdmissionState` vocabulary (`daemon/repositories/job_queue/models.py:40-43`; `is_valid()` `:45-48`) with the
  explicit in-flight set `ACTIVE_ADMISSION_STATES = {queued, active}` (`:56-58`; the single-spelling SQL helper
  `active_admission_states_sql()` `:61-69`); the transitions are `daemon/services/job_state_machine.py:54-61`. VERIFIED.
  The census read "no job row" because a job row IS today's in-flight signal and the in-seat retire run carried none — so
  the new act must NOT rely on job rows alone.
- **A supersession-shaped precedent already in this lane: mission epochs.** `find_open_epoch_by_anchor`
  (`daemon/repositories/mission_record/repository.py:92`) and `supersede_open_epochs_for_anchor` (`:889`): an OPEN epoch is
  a durable in-flight record with an explicit SUPERSEDE transition — a state change, not an append-only token. VERIFIED.
- ⇒ **Synthesis for this lane (INFERRED):** the skip/supersede/release act writes a DURABLE `instance_ops_audit` row with
  the EXISTING `outcome="pending"` token AT the moment of the act (tombstone written, releases pending), settles it to the
  new terminal token when the releases complete (§Q7.4 (2)), and adds ONE per-target reader (the indexes already exist). A
  job row may MIRROR it; it may not be its only signal.

### (2) The existing TYPED-TOKEN conventions for such acts — the `kind=` tokens the retire run lacked.

| convention | vocabulary / validation site | the tokens | fit for a supersede / skip / release |
|---|---|---|---|
| `dispatch_intent` stamp | `KINDS` (`daemon/services/dispatch_intent.py:42-44`), `REASONS` (`:45-61`); validated in `build_intent` (`:69-89`; raises `:77-80`); merge contract `merge_dispatch_intent` (`:179-205`) | kinds: `inbound-message`, `schedule-fire`, `spawn-brief`, `none-by-design`; reasons: `slash-new`, `typed-new`, `operator-mapping`, `api-spawn`, `room-join`, `mapper-inbound`, `scheduler-new-instance`, `spawn-tool`, `sync-subagent`, `council-spawn`, `governor-spawn`, `slack-thread`, `job-processor`, `feedback-observer` | ❌ the stamp is WRITE-ONCE and `merge_dispatch_intent` RAISES `DispatchIntentConflict` on a kind change (`:202-205`; the exception class `:65-66`) — a supersession is by definition a SECOND stamp, so it cannot live here without changing that contract (already flagged in §Q8.10) |
| event registry `KindSpec` | `CATALOG` (`daemon/services/event_registry/catalog.py:134`), validated at import by `validate_catalog()` (`:425-429`); `KIND_INDEX` derived (`:432`); `DEFERRED_V2_KINDS` (`:436-440`); emission `record(kind_id, **dims)` (`daemon/services/event_registry/emit.py:96-146`) — an unregistered kind is REFUSED + counted (`:121-126`) | the registered kind ids (e.g. `instance_terminalized` `:137`) | ✅ registered + validated + readable by any second actor — **but the ring is IN-MEMORY** (`emit.py:50-51`, a bounded deque), so it is telemetry, NOT the durable in-flight record |
| job-queue kind tokens | `AdmissionState` (`daemon/repositories/job_queue/models.py:40-43`; `is_valid()` `:45-48`); `ACTIVE_ADMISSION_STATES` (`:56-58`); `job_type` (`:372`, default `"task"`; the in-repo literals are `"task"`/`"message"`/`"skill_evolution"` — `daemon/repositories/job_queue/repository.py:45`) | `queued`/`active`/`done`/`dead`; job_type strings | ⚠ describes JOB ADMISSION, not an act — a job row is today's in-flight signal, but it must not be the only signal |
| instance-ops refusal tokens | `daemon/tools/instance_ops.py:211-213` (+ `GATE_CONFIRMATION_TOKENS` `:216-219`; the "returned STRUCTURALLY, never regex-recovered" contract `:221-228`; the `_refusal` envelope `:259-261`); the audit outcome constants `daemon/repositories/instance_ops/repository.py:59-64` | `protected-target-confirmation-required`, `confirmed-target-mismatch`, `no-user-provenance`; outcomes `previewed`/`pending`/`committed`/`refused`/`error` | ✅ the right SHAPE for a skip (a typed, structurally returned token plus an audit row) — but the existing tokens are REFUSAL-shaped and the ledger's budget rail counts `committed` rows under one action (`repository.py:335`, `:361`) |
| journal event kinds | `ALERT_KIND_BY_EVENT` (`daemon/tools/upgrade_journal.py:2976` ff.; the lookup `:3108`); the append-only history writer `journal_history_append(install_dir, event, detail)` (`:1691`); the refusal event `EVENT_REFUSED = "db_preflight_refused"` (`daemon/tools/upgrade_db_preflight.py:145`) | `halt`/`refusal`/`rollback`/`sweep_rollback`/`quarantine`/… (the event→alert-kind map at `:2976`) | ⚠ upgrade-scoped; the vocabulary is an event→alert-kind map, not a lifecycle-act kind set |

**The ONE convention judged best fit for a supersede / skip / release act (INFERRED): the EVENT REGISTRY `KindSpec`.**
Reason: it is the house's only REGISTERED, import-time-VALIDATED, second-actor-readable kind vocabulary, and its `dims`
carry the discriminator (e.g. `reason="standing-duty"`) without a label vocabulary — where every alternative is either
free-text, write-once-and-raising, upgrade-scoped, or a job-admission state rather than an act. **But it must be EMITTED
ALONGSIDE the durable row, not instead of one**: the registry's ring is in-memory (`emit.py:50-51`), so the event cannot be
what a boot reconcile or a later census reads back. The durable pair is: the `instance_ops_audit` row at
`outcome="pending"` → the new terminal token (§Q7.4 (2)+(3)) → settled by `settle_audit` (`repository.py:205-239`).

## Q7.6 — Where a lifecycle act's record LANDS, how it is TOKEN-SHAPED, and its PROVENANCE (front-door pointer, 2026-12-12T00:25Z)

**Caution folded in (not a question to answer elsewhere).** The front-door pointer (2026-12-12T00:25Z) states three
rules this subsection answers, with citations. The retire-run failure it names: a sanctioned in-seat retire run carried
NO job row and NO typed `kind=` token, so a cross-project census read "no reclaim lane in flight" while a reclaim was
live. The rule it imposes: EVERY lifecycle act — supersede, skip, release, retire — writes an auditable record with a
typed reason AT the moment of the act, INCLUDING its in-flight state (tombstone written, releases pending), never only
in the actor's transcript or context.

### (1) Typed-token shape — the parser the disk lane uses, and the shape a supersede record must take.

**Parser found.** `extract_kind_token` at `scripts/maintenance/disk_inflight_detector.py:748-770`. Decisive check
(`:767`): `re.fullmatch(r"kind=([a-z][a-z-]*)", final)` where `final = lines[-1].rstrip()` after
`text.rstrip().splitlines()` (`:761`) plus popping trailing empty lines (`:762-763`). **No `lstrip`** — an indented
token is invisible forever; a mid-string mention returns `None`. Grammar: lowercase letters and hyphens only (no
digits, no underscores). VERIFIED (parser read; the rule is also pinned by
`tests/unit/test_skill_dispatch_grammar.py`, `INSTRUCTION_PHRASE`="FINAL non-empty line", `WHITESPACE_PHRASE`="NO
LEADING WHITESPACE").

**The shape that satisfies the rule** (own line, final non-empty, unindented):
```
kind=instance-supersede
kind=instance-supersede-skip-standing-duty
kind=instance-release
```
- `kind=` with NO space before `=`, on its own line, nothing before, nothing after (trailing whitespace accepted via
  `rstrip`). Lowercase letters + hyphens only.
- Mid-string forms (`COMMISSION — kind=disk-cleanup — …`) and indented forms are SILENTLY non-matching.

**Where the rule must be stated so a second actor parses it (the actor's read site).** Today the actor reads via
`extract_kind_token` itself (`scripts/maintenance/disk_inflight_detector.py:748`) and the skill templates that teach
writers carry the phrases pinned by `test_skill_dispatch_grammar.py`. **Hazard:** the parser module is PRESENT at
`scripts/maintenance/disk_inflight_detector.py` (VERIFIED — file exists; `scripts/maintenance/` holds 15 files), but it
lives OUTSIDE the daemon package. The only in-repo consumer reaches it through an explicit `sys.path.insert` at
`tests/unit/test_skill_dispatch_grammar.py:179` (test `test_part2_documented_kind_example_matches_the_real_parser`,
lines 156-190); `daemon/` imports it NOWHERE (NOT FOUND — searched `daemon/` for `disk_inflight_detector`; only string
mentions at `daemon/tools/upgrade_journal.py:6032` and `:6042`, in a file list, not imports). The test's file-absence skip
(`tests/unit/test_skill_dispatch_grammar.py:170-178`) does NOT fire on this tree because the file is present, so Part 2
RUNS after the `sys.path.insert`. So a daemon-side second
actor (e.g. a
census reading `instance_ops_audit` rows) has NO parser today. ⇒ if the lifecycle-act record lands in the
`instance_ops_audit` ledger (§(3) below), the typed token must be carried in a field the daemon actor reads (e.g.
`action` or `reason`) with the grammar documented at THAT read site, OR the rule must be restated in daemon code / a
skill template. (This gap is front-door-relevant; the parser's non-importability is a documented hazard, not a NOT
FOUND.)

### (2) Provenance — does the instance-ops audit ledger carry a USER-ORIGIN stamp today?

**Provenance fields on `instance_ops_audit`** (`daemon/repositories/instance_ops/models.py`):
- `created_by_instance_id` (`:119-121`) — actor instance.
- `created_by_agent_id` (`:123-125`) — actor agent.
- `provenance_class` (`:158-160`) — `"direct"` | `"inherited"` | `None` (OBSERVABILITY ONLY — not a gate input;
  D-18 superseded by DF-4).
- `provenance_depth` (`:162-164`) — verdict's depth.
- `root_source` (`:166-168`) — window's root_source.
- `root_message_id` (`:170-172`) — user's root_message_id (what a reviewer compares `confirmed_target_id` against).
- `confirmed_target_id` (`:154-156`) — D-17 named-target confirmation.

**User-origin stamp: NO explicit column today.** `grep user_origin` over `daemon/repositories/instance_ops/` and the
migration `daemon/migrations/versions/20261021_120000_create_instance_ops_audit.sql` returns only the `provenance_class`
docstring. The live-restart lane's mechanism is IN-MEMORY: `manager._user_origin_windows` (dict), stamped by
`manager.stamp_user_origin_window` (`daemon/manager.py:6786-6848`), called from `_process_message_with_tracking`
(`:12998-13003`); classification is `upgrade_journal.classify_user_origin` (`daemon/tools/upgrade_journal.py:8028`).
Classification reads registry metadata only (write-once `source_type`), fail-closed. The durable capture on the audit
row is via `root_source` + `root_message_id` + `provenance_class` (written by the protected-target gate's verdict).

**What a user-authorised supersede row writes today:** `created_by_instance_id` = actor; `provenance_class` =
`"direct"` (or `"inherited"`); `root_source` = the user-origin source (a source passing `classify_user_origin`,
e.g. `"api"` or a chat source_type); `root_message_id` = the user's root message id; `confirmed_target_id` = the
target the user consented to.

**What a system-initiated one writes today:** `provenance_class` = `None` (or `"inherited"` with no user window);
`root_source` = `None` / a system source; `root_message_id` = `None`; `confirmed_target_id` = `None`.

**To make it explicit (not inferred):** add a column e.g. `user_origin: bool` (or `origin_class: str` with
`"user"`/`"system"`). Cost: one `*.sql` migration (the zero-exceptions rule — every new column/table needs its own
file; 119+ files, zero exceptions), one SQLModel field, one writer change in the protected-target gate /
`write_audit_and_act`. Zero-cost alternative: reuse `root_source` + `root_message_id` and define "user-authorised iff
`root_message_id IS NOT NULL` AND `root_source` passes `classify_user_origin`" — inference, not a stamp; matches the
live-restart lane's in-memory window shape (source + message_id + stamped_at) but is not a durable boolean.

### (3) The ONE surface the lifecycle-act record lands in, and in-flight representability.

**Chosen surface: the `instance_ops_audit` ledger** (`daemon/repositories/instance_ops/models.py:50-160`;
`__tablename__` `instance_ops_audit`). Reason (cited):
- It is the house's audit surface that already carries acts, verdicts and provenance fields (Q7.4 built the pattern
  on it: `write_audit_and_act` `repository.py:88-152`, outcome vocabulary `:59-64`, counter declaration
  `checkpoint_metrics.py:1179-1208`).
- Tier-1 same-transaction / Tier-2 write-ahead (`write_audit_and_act` takes `outcome` as a parameter `:98`, writes it
  `:134`, `act` optional `:108`/`:150-151`; `write_audit_ahead` `:157` ff. inserts intent FIRST with
  `outcome=OUTCOME_PENDING` `:186`; `settle_audit` `:205-239` moves `pending` → committed/error `:226`).
- No new table or migration: the column is plain TEXT with NO CHECK (`models.py:152`; migration `:105`), so a new
  terminal token costs only a Python constant + docstring line (§Q7.4 (2)).
- Readable by any DB reader; the indexes already exist (`idx_instance_ops_audit_target` `migration :119-120`,
  `idx_instance_ops_audit_outcome_created` `:121-122`).

**Why NOT the other two:**
- **Board** (`daemon/services/board_service.py`, `list_items` `:314`, `get_item` `:428`, `_append_note` `:594`):
  append-only notes inherited by a successor session, but project-scoped ITEM storage with statuses
  `todo/in_progress/blocked/done` — no outcome/in-flight token concept, no per-instance act ledger, no second-actor
  census reader. It can carry a NOTE about an act, not the act's in-flight state.
- **Mission/job row** (`job_queue_items.admission_state`, `AdmissionState` `daemon/repositories/job_queue/models.py:40-43`,
  `ACTIVE_ADMISSION_STATES` `:56-58`, `active_admission_states_sql()` `:61-69`): today's in-flight signal — and the retire
  run proved it is NOT sufficient alone: it carried NO job row, so the census read "no reclaim lane in flight" while a
  reclaim was live (§Q7.5). A job row may MIRROR the record; it may not be its only signal.

**In-flight representability: YES — the surface CAN hold both states.**
- In-flight: `outcome="pending"` written by `write_audit_ahead` (`repository.py:157` ff., `:186`), settled by
  `settle_audit` (`:205-239`). A crash mid-act leaves a durable `pending` row (Tier-2 write-ahead).
- Done: the new terminal token (`OUTCOME_COMMITTED` or the supersede token) written via `write_audit_and_act`
  (`:88-152`) / `settle_audit` (`:226`).
- Read back by a second actor: in-flight via `count_pending()` (`repository.py:374-388`) and
  `oldest_pending_age_seconds()` (`:390-411`), surfaced as the `audit_pending` block of `fleet_capacity_summary`
  (`daemon/tools/instance_read.py:2581-2591`); done-state via `count_committed_terminates` (`:328`) for the
  terminate action. **Caveat (gap):** both readers are AGGREGATE — no per-target function exists today (the repository's
  method set is `write_audit_and_act`, `write_audit_ahead`, `settle_audit`, `write_preview`, `write_refusal`,
  `count_committed_terminates`, `count_committed_protected_terminates`, `count_pending`,
  `oldest_pending_age_seconds`). The per-target index `idx_instance_ops_audit_target` (`migration :119-120`) exists, so a
  per-target reader is a ONE-FUNCTION addition; until it lands, durable per-target in-flight is carried by the companion
  record — the upgrade-journal `pending_op` precedent (`reconcile_pending_op`, `daemon/tools/upgrade_journal.py:5368`),
  reused, not re-derived (§Q7.5). The `notify_audit` per-target readers (`last_accepted_class_created_at` `:177`,
  `count_accepted_for_target` `:198`, sweeper `sweep_stale_accepted` `:231`) are the model for that addition.

**Retire-run visibility (the failure this pointer describes).** The retire run carried NO job row and NO typed `kind=`
token, so the census read "no reclaim lane in flight" while a reclaim was live. Had it written an `instance_ops_audit`
row at act time — `outcome="pending"` + `action` + `target` + a KindSpec event (`kind=...`) — the census reading
`instance_ops_audit` (or the aggregate `count_pending`) would have seen "a reclaim lane in flight." The job row would
NOT have caught it (none created); the board would NOT have (the census does not read it, and it is project-scoped,
not instance-scoped).

**Designer's call:** whether the supersede row reuses the existing `action` vocabulary or mints a new action string
(e.g. `instance_supersede`); whether the in-flight state is the `OUTCOME_PENDING` token or a new one; and whether the
per-target reader is added now or deferred (with the `pending_op` companion carrying in-flight in the interim).

---

# Q8 - DESIGN QUESTIONS THE CODE MAKES NON-OBVIOUS

Synthesized across the four parts, each anchored to code, each phrased as a decision with the options the code permits.

**Q8.1 — Is the fence a status, a flag, or a record?**
*Anchored to*: `daemon/repositories/instance/models.py:47-126` (no supersession column), `daemon/constants.py:1061-1066`
(canonical terminal set) + five shadow copies (one divergent at `daemon/services/job_feedback_observer.py:111-117`),
`daemon/repositories/instance/repository.py:184-204` (the single-homed `never_dispatched_state_expr` — the house's own
answer to "a state I need to recognise").
*Options the code permits*: (a) a **new terminal status value** — changes every terminal set in the house and changes the
observable status of a superseded instance (and the claim gate's `status IN (paused, terminated)` SQL would need a third
value); (b) a **durable flag orthogonal to `status`** (e.g. `instances.superseded_at` + `superseded_by`, or a
`metadata` sibling of `dispatch_intent`) — leaves every existing status-based pin green and makes the zero-behaviour-change
requirement mechanically provable; (c) a **new table** (own `*.sql` migration; the 152-file, zero-exceptions audit-trail
rule) — the most expressive, the heaviest read at the choke point.
*Designer's call*: which of the three the fence reads at the choke point.

**Q8.2 — Which write site owns the stamp, and what is the ordered choreography at T?**
*Anchored to*: `daemon/sources/registry.py:1248-1268` — the mapping is deleted **first** (`:1258`), then the old instance is
terminated (`:1265`, failure swallowed at `:1268-1269`), and the successor is created afterwards (`:1270`+). The mapper's
existence-only check (`daemon/sources/mapper.py:248`, `:477`) means a still-mapped terminated instance keeps resolving as the
binding's delivery target.
*Options the code permits*: (a) stamp **then** repoint **then** terminalize **then** release wakes; (b) delete the mapping
(re-opens the mapper's mapping-miss spawn — `mapper.py:479+` — and the E1 `BoundCallerRefusal` path shows the danger of a
bound mapping resolving to a dead caller, `mapper.py:391-393`, `:442-462`); (c) **repoint** the mapping to the successor
(keeps scheduler reuse-mode alive but requires the successor to exist first — which `/new` currently does not do).
*Designer's call*: the ordering, and whether the stamp is written in the same transaction as the mapping change.

**Q8.3 — Which binding key does the record carry? (the C4 conflict, unresolved by code)**
*Anchored to*: `daemon/sources/registry.py:1254` (`(source_id, msg.external_user_id)`), `daemon/sources/adapters/discord/adapter.py:1030`
(DM `dm:{user_id}`), `:1036-1038` (thread `{guild}:{parent}:{channel}`), `:1041-1042` (regular channel `{guild}:{channel}`);
`daemon/sources/adapters/slack/adapter.py:1131-1133` (DM), `:1134-1140` (channel / thread);
`daemon/sources/adapters/telegram.py:869-871` (group -> `chat_id`);
`daemon/services/dispatch_intent.py:92-95` (`key_for_inbound` = `inbound:{source_id}:{ext_id}`), `:110-111`
(`key_for_slack_thread` = `slack-thread:{workspace}:{channel}:{thread_ts}` — the only 3-part key in the house);
`daemon/services/instance_messaging.py:4845-4864` (`original_source` = the write-once source string);
`daemon/tools/notify_user.py:647-659` (parses `original_source` back into `source_id:external_user_id`).
*Options the code permits*: (a) the **adapter session identity** `(source_id, external_user_id)` — the only key the CODE
uses to route, and channel-scoped for Discord/Slack/Telegram groups; (b) the **`original_source` triple** as observed
(`my-discord-bot:<A>:<B>`), whose components are NOT user-scoped under the adapter shapes; (c) a **new explicit 3-part
key** minted at supersession time (the `key_for_slack_thread` precedent).
*Designer's call*: which key the stamp is minted under — and whether the fence keys on the binding at all, or only on the
instance id (see Q8.6).

**Q8.4 — Where does the fence read, and what is the fail-open / fail-closed ruling at the turn-start backstop?**
*Anchored to*: `daemon/services/instance_messaging.py:3362-3383` (enqueue flip), `:4706-4711` (turn-start backstop —
explicitly **fail-open**: "a failed flip never blocks the turn", `:4705`), `daemon/manager.py:13149-13260` (the row write),
the three callers of that helper (§Q3.5).
*Options the code permits*: (a) **enqueue-only** — refuses early, but the resume family and the RDRS/deferred legs can
still revive a terminal predecessor (the manager seam is reachable without enqueue); (b) **turn-start-only** — covers every
turn but leaves durable queued rows sitting on a superseded instance and keeps
`get_queued_or_expected_wakeups` (`instance_messaging.py:6884-7038`) counting it live; (c) **both** — enqueue refuses +
releases the held rows, turn-start is the last-resort guard.
*Designer's call*: the placement AND the fail-mode. The invariant ("NO code path may start a new LLM turn on I", "refused
with a typed, audited reason") **inverts the fail-open default at exactly this seam** — that inversion needs an explicit
ruling.

**Q8.5 — What does the refusal look like on the wire, and does it write an audit row?**
*Anchored to*: `daemon/tools/instance_ops.py:259-261` (`_refusal` envelope) + `:211-213` (typed tokens);
`daemon/repositories/instance_ops/repository.py:284-311` (`write_refusal` -> `instance_ops_audit`);
`daemon/routers/answer_helper.py:509-529` (HTTP 410 `ANSWER_TARGET_TERMINAL` — a refusal with a status code and a
`resume_route`);
`daemon/services/room_delivery.py:979-988` (the one wake family that refuses a terminal target — it does NOT enqueue and
emits a durable `ROOM_PROPOSAL` pending event instead).
*Options the code permits*: an error-shaped tool result (like `target-not-terminal`), an HTTP 4xx (like the 410), or a
silent no-op with a structured event (like the room lane). **The three shapes are not interchangeable**: a silent no-op is
invisible to the caller; an error breaks existing callers. And a refusal with no row would be the only mutation in the
daemon with no audit trail.
*Designer's call*: the observable contract per surface, and the audit row (which store, which `action`, and whether a
refusal consumes budget — note the in-memory revive counter would be reset by a daemon restart).

**Q8.6 — Must the fence key on the BINDING, or only on the instance id?**
*Anchored to*: `daemon/sources/registry.py:1254` (the mapping key), `daemon/sources/mapper.py:248`/`:477` (existence-only
resolution), `daemon/services/instance_messaging.py:4845-4864` (`original_source` write-once, and write-race-open — check
then set with no CAS), `daemon/services/instance_lifecycle.py:2472-2476` (`source_type` is a write-once platform tag),
`daemon/repositories/instance/repository.py:184-204` (the single-homed never-dispatched expression).
*Options the code permits*: (a) a **per-instance durable flag only** — the fence keys on "is this instance superseded",
which needs no binding key at all and keeps the zero-behaviour-change proof trivial; (b) a **binding-keyed** fence — "the
instance that currently holds binding B" — which needs the key decision (Q8.3) and must also handle the mapping repoint
(Q8.2); (c) **both** — the flag decides, the key explains (audit).
*Designer's call*: whether the binding is load-bearing for the fence or only for the record's contents.

**Q8.7 — What exactly is released at T, and does supersession imply cancelling the in-flight turn?**
*Anchored to*: the §Q6.1 inventory (6 of 12 wake artefacts have no wired releaser), the terminate teardown map (§Q5.4), and
`daemon/services/instance_lifecycle.py:3627`/`:3888` (pause cancels the graph task at a checkpoint boundary),
`daemon/services/auto_continue_boot_pass.py:461` (boot selection is RUNNING-only), and the S3 park predicate
(`daemon/services/dependency_bus.py:449-455`) — which is the house's existing answer to "this parent is still waiting".
*Options the code permits*: (a) **call the existing terminate path** (and extend it with the 6 missing releasers) —
heavier, but one teardown map; (b) a **separate release routine** scoped to wake artefacts — lighter, but a second map to
maintain; (c) **defer the terminalization** and let the "park" machinery hold the obligations — but the S3 park predicate is
derived from child status, so it cannot express "this predecessor is closed".
*Designer's call*: the release scope; and whether a superseded instance that was **RUNNING** at T has its in-flight turn
cancelled (a pause/terminate-class action) or is merely barred from **starting** a new one.

**Q8.8 — What is the interaction with the existing revival semantics that the house depends on?**
*Anchored to*: `daemon/services/instance_messaging.py:3362-3383` (a merely-COMPLETED chat session is revived by the next
chat message, by design), `daemon/repositories/task/repository.py:4822-4823` (the claim gate lets COMPLETED claims through),
`daemon/tools/instance.py:5274-5281` (the agent-tool revive budget is NOT consumed for COMPLETED/TERMINATED revives),
`daemon/services/schedule_fire_notify.py:119-128` (the notify gate drops only TERMINAL creators — so a COMPLETED chat
session is still notified), `daemon/sources/adapters/scheduler.py` `_is_instance_active` (COMPLETED counts as inactive, so a
`reuse_instance` self-alarm fires).
*Designer's call*: the exact allowance that keeps "completed means revivable" intact while "superseded means refused" is
new. A fence keyed on the terminal SET would break the first; a fence keyed on the durable record keeps it.

**Q8.9 — The zero-behaviour-change baseline as a first-class requirement: what exactly must be pinned?**
*Anchored to*: board `wi-c888fc93` (the lost-parent-wake class: an enqueued nudge DID wake an idle root ~1 min later) and
the §Q2 baseline column (each surface names its smallest change-detector).
*Designer's call*: (a) which surfaces get pins (the 19 existing pin anchors in §Q7.3 are the natural home), (b) whether
the baseline is asserted per-surface or via the shared choke-point observables (C1-C10), (c) the fence's own positive
observable — because "no status change, no `message_queue` row" is indistinguishable from "the target was paused" or "the
enqueue failed"; the house answer is a registered event kind (`daemon/services/event_registry/catalog.py:134`) and/or an
audit row.

**Q8.10 — Where does the durable record live, and what is the migration cost?**
*Anchored to*: `daemon/migrations/versions/` (152 files, zero exceptions — every new SQLModel table needs its own `*.sql`),
`daemon/repositories/instance/models.py:47-126` (the `Instance` field list — a new COLUMN also needs a migration and the
PostgreSQL `_ensure_postgres_columns` path), `daemon/services/dispatch_intent.py:69-89` (the write-once metadata-stamp
precedent; `merge_dispatch_intent` `:179-205` RAISES `DispatchIntentConflict` on a kind change — so a supersession stamp
cannot be a `dispatch_intent` kind without changing that merge contract).
*Designer's call*: table vs column vs metadata stamp — and, if metadata, whether it extends `dispatch_intent`'s closed
vocabulary (`KINDS`/`REASONS` `:42-62`) or sits beside it.

**Q8.11 — Design rulings (binding, 2026-12-12T23:10Z).**
These rulings are BINDING for the design lane and supersede clauses (a), (b) and (d) of the earlier refinement. They are
recorded here, in the ruling's own terms, with the code anchors each one depends on — because two of them (the standing-duty
predicate and the release seam) are NOT directly expressible in today's schema, and the designer must see that gap here
rather than discover it in implementation.
- **(a')** `/new` re-routes the chat but NEVER supersedes a standing-duty (armed) session — whether or not it is current.
  That case keeps today's behaviour for that one instance AND MUST BE LOUD: an audit row, a counter
  `supersede_skipped_standing_duty`, and a line in the successor's opening context naming the predecessor and its arms.
  The plain case is unchanged: the binding's current instance that holds NO armed schedule is superseded, fully released,
  fenced.
- **(b')** STANDING-DUTY (armed) = the instance has at least one schedule row that is `enabled` AND `armed` AND bound to
  it — ANY recurrence, including a rolling one-shot it re-arms. "Recurring" is never inferred.
- **(d')** LEGACY ZOMBIE = detached chat-origin instance with no armed schedule. Classification is ADVISORY until an
  explicit act runs.
- **(e)** unchanged: a deferred fire to a `waiting_children` instance must be released together with its deferral
  bookkeeping; a fire landing between "tombstone written" and "schedules released" must be swept by the reconcile.
- **The earlier discriminator — "recurring cannot be inferred", so standing-duty is undecidable — is CLOSED by (b').**
  Standing-duty is decided by `enabled` + `armed` + bound, NEVER by recurrence. (The code facts that made the old
  discriminator look necessary are still true, and are recorded below as the trap (b') removes.)
- **The counter + audit row that (a') demands:** see §Q7.4 for the exact declaration sites and the cost.

**Q8.11(a) — the standing-duty predicate in code: `enabled` EXISTS, `armed` is DERIVED (not a field), and "bound" is a
MAPPING ROW.** Read in this worktree:
- **`enabled` IS a column** on the schedule row: `SourceConfig.enabled: bool = Field(default=True)`
  (`daemon/repositories/source/models.py:113`; the class spans `:99-119`). VERIFIED.
- **⚠ `armed` does NOT exist as a stored field — NOT FOUND.** It is a DERIVED read-side flag:
  `daemon/services/scheduling_service.py:256-258` — "Derived armed flag: `enabled` is True AND `status` not in
  {cancelled, stopped}. A disarmed row renders NO next-fire."; computed by `is_armed(enabled, status)` (`:680-690`),
  surfaced as `ScheduleDetail.armed` (`:258`) and `ScheduleUpdateResponse.armed` (`:294`), and populated at `:1024` and
  `:1565`. ⇒ the ruling's "enabled AND armed" IS expressible — it reduces to `enabled AND is_armed(enabled, status)` — but
  `armed` must be COMPUTED at decision time; a durable marker would have to be a new column or a new config key.
  **This is a loud flag against the ruling's wording: (b') presumes a field named `armed`, and the schema has none.**
  VERIFIED (searched the schedule model, the scheduling service and the scheduler adapter).
- **"Bound to it" is a MAPPING ROW, not a schedule column**: `instance_mappings(source_id, external_user_id) →
  agent_instance_id` (`daemon/repositories/source/models.py:138-176`; read
  `daemon/repositories/source/repository.py:1282-1293`), where the scheduler/self-alarm binding key is
  `(schedule_id, schedule_id)` (`daemon/sources/adapters/scheduler.py:1503-1506`; the write `:3497-3519`;
  `daemon/tools/self_alarm.py:968-982`). The creator key `config["creator_instance_id"]`
  (`daemon/services/scheduling_service.py:1179-1180`) is a SEPARATE and weaker link — REST-created rows never carry it
  (`:107-112`). VERIFIED.
- ⇒ **the code-expressible form of (b')**: for instance I, take the schedule rows bound to I (mapping rows whose
  `agent_instance_id` = I) and keep I standing-duty iff at least one of those rows is `enabled` AND `is_armed(enabled,
  status)`. **The query is NOT FOUND** — the closest is `get_instance_mapping_by_instance(agent_instance_id)`
  (`daemon/repositories/source/repository.py:1295-1304`), which returns `.first()` only, with NO source_type filter, so an
  instance holding BOTH a chat mapping and a self-alarm mapping is AMBIGUOUS; and because `armed` is derived, the
  predicate must read each schedule row's own `enabled` + `status`. VERIFIED (the pieces); INFERRED (the composition).
- **The recurrence trap — CONFIRMED, and it is exactly what (b') removes.** Recurrence is NOT a column: it is a config-JSON
  key (`daemon/services/scheduling_service.py:486`; vocabulary `:118-122`; validated `:1106-1111`) that the ADAPTER IGNORES —
  `_parse_schedule_config` (`daemon/sources/adapters/scheduler.py:694-757`) derives the schedule type from the config SHAPE
  (`schedule` → cron `:715-717`, `interval_seconds` → interval `:730-735`, `run_at` → one_time `:739-751`). The only durable
  "will fire again" marker is the `chain` block (`scheduler.py:797-802`; read side `scheduling_service.py:592-604`,
  `DERIVED_CHAIN_RECURRENCE` `:584`) — and the agent-driven one-shot re-arm NEVER writes it: `_create_payload` writes
  `recurrence` and no `chain` key (`daemon/tools/self_alarm.py:865-897`), while the re-arm guard proves the row's recurrence
  stays `"once"` as the behaviour recurs (`:789-803`; reuse branch `:814-831`). ⇒ a standing-duty one-shot is
  INDISTINGUISHABLE from a spent one-shot by recurrence alone — which is why (b') defines standing-duty by
  enabled + armed + bound instead. VERIFIED.

**Q8.11(b) — the FIVE classes on the read surface, and what distinguishes each TODAY.** (The ruling's scope rule: `/new`
supersedes exactly ONE instance — the binding's CURRENT instance at T, read from the binding's own mapping; a non-current
chat-origin instance with a recurring schedule is STANDING-DUTY (untouched); a non-current chat-origin instance with no
recurring schedule is a LEGACY ZOMBIE (cleanup census); a deferred fire to a `waiting_children` instance must be released
including its deferral bookkeeping.)

| class | defining condition (the ruling) | distinguishable TODAY? | by which field / query | the gap |
|---|---|---|---|---|
| current | the instance the binding's mapping points at | YES | `instance_mappings(source_id, external_user_id) → agent_instance_id` (`repository.py:1282-1293`; `mapper.py:296-323`) | the mapper's return is status-blind (`mapper.py:477`) — a TERMINATED target still reads as current |
| superseded | the instance a `/new` replaced | NO | nothing — inferable only as "the binding now points elsewhere" | NOT FOUND: no column/table/vocabulary records supersession; `dispatch_intent` `KINDS`/`REASONS` have no supersession member (`daemon/services/dispatch_intent.py:39-62`) |
| standing-duty | non-current instance with an armed schedule bound to it (ANY recurrence) | PARTIAL | mapping row → `mapping.source_id` → the schedule row's `enabled` + `status` → `is_armed` (`scheduling_service.py:680-690`) | the per-instance query is NOT FOUND (`get_instance_mapping_by_instance` is `.first()`-only and unfiltered, `repository.py:1295-1304`); `armed` is derived, not stored |
| legacy zombie | non-current chat-origin instance with no armed schedule | PARTIAL (negative) | the same chain, minus the schedule | a negative-space query; no function proves "no schedule bound"; the same `.first()` ambiguity |
| husk | status `idle` ∧ `version == 1` ∧ no `message_queue` row ∧ no `task` row | YES | `never_dispatched_state_expr()` (`daemon/repositories/instance/repository.py:184-204`) | orthogonal to the binding classes: a husk can still be a current mapping target |

[all anchors VERIFIED; the class-condition mapping is the ruling's.]

---

# Defects found en route

Deduplicated across the four parts. Described, NOT fixed. Each: path:function:line + what is wrong + relevance to
supersession.

**D1 — The turn-start revive has no supersession check.** `daemon/manager.py:InstanceManager._revive_terminal_instance:13149`
/ `daemon/services/instance_messaging.py:_process_message_with_tracking:4706-4711`. The ONLY condition is membership in the
4-member terminal set (`:13230-13236`). A superseded instance (terminal status) receiving any dispatched turn is flipped to
RUNNING and a new LLM turn starts; `last_activity_at` is bumped in the same write (`:13240`). *Why it matters*: this is the
primary leak path and the only chokepoint every dispatch lane converges on — the fence must live here.

**D2 — The enqueue-time revive has no supersession check either.** `daemon/services/instance_messaging.py:3362-3383`
(the same transaction stamps `last_activity_at` at `:3515`). *Why it matters*: an earlier resurrection point; the fence must
cover it too or the enqueue alone re-arms the row.

**D3 — TWO unconditional terminal->RUNNING write sites + a third write site for the same row.** Enqueue prelude
(`instance_messaging.py:3371-3383`), turn-start backstop (`instance_messaging.py:4706-4711`), and the manager revive seam
(`manager.py:13237-13250`, called from `report_delivery_recovery.py:1820` and the resume deferred leg `manager.py:16208`).
A supersession fence that guards only one of them is defeated by the others. The backstop is explicitly FAIL-OPEN
(`:4705`) — the designer must decide fail-open vs fail-closed for a fenced instance.

**D4 — Claim-gate asymmetry.** `claim_pending_task` excludes only PAUSED/TERMINATED instances
(`daemon/repositories/task/repository.py:4822-4823`); COMPLETED/ERROR/FAILED claims pass. Combined with the enqueue prelude
flip, the TERMINATED exclusion is moot for message dispatches (the flip happens first). Matches the observed leak: a
superseded instance keeps taking turns because nothing is TERMINATED in a way that matters.

**D5 — Long-tool-nudge TOCTOU residual, admitted in code.** `daemon/services/long_tool_nudge.py:1478-1489` — a parent
going terminal during the enqueue commit is revived anyway; the lane only logs. Direct in-code evidence that the
enqueue-side flip is unconditional and race-prone.

**D6 — Nudge on a graphless idle husk = a context-free durable turn.** `daemon/tools/instance_ops.py:1576-1583` (the F9
note) documents that such a dispatch also CLEARS the target's provenance windows — but the note is **copy only**: no code
enforces it (`instance_nudge` has no husk check, `:1650-1709` — only the self-surgery refusal at `:1638`). *Why it matters*:
the closest thing in the house to a "husk must not be nudged" rule, and it is not a rule. (Part 4 defect 4.)

**D7 — The revive-once counter is in-memory.** `daemon/tools/instance.py:5261-5262` — "daemon restart resets it";
confirmed by POK `predicate-discriminator-01-durable-key`: in-memory counters cannot be the discriminator; the supersession
record must be durable.

**D8 — `get_queued_or_expected_wakeups` counts held wakeups on any instance**
(`daemon/services/instance_messaging.py:6884-7038`: message_queue pending/retrying rows + held wakeup counts) — a superseded
instance with surviving queued rows keeps counting as "expected to wake", consistent with the observed front-door
"processing" reading of the orphan rows.

**D9 — The resume F2 leg is a positive template.** `daemon/manager.py:16346-16357` re-reads liveness and REFUSES terminal
instances ("the boot reconciler / wipe owns that shape"); the answer fallback's 410 TOCTOU guard
(`daemon/routers/answer_helper.py:509-529`) is another. The fence can copy these shapes — the codebase already knows how to
refuse. (Also `daemon/services/room_delivery.py:979-988` — the only wake family that refuses a terminal target.)

**D10 — The terminate budget is read-then-act, not atomic, and fails OPEN.**
`daemon/repositories/instance_ops/repository.py:328-345` (fleet), `:347-372` (protected), checked at
`daemon/tools/instance_ops.py:1096-1128`. The count is a plain SELECT over `outcome='committed'` rows; there is no
reservation, no `FOR UPDATE`, no unique constraint. Two concurrent terminates can both read 2 and both commit -> 4 in the
window. A Tier-2 write-ahead row sitting at `outcome='pending'` (the in-flight act) is **not** counted, so in-flight acts
are invisible to the budget. Both counters return 0 on a DB exception (`:339-345`, `:365-371`) -> **fail-open grants a
fresh full budget**. *Why it matters*: the budget is the only brake on mass termination; it does not hold under
concurrency.

**D11 — `WAITING` is in NO liveness set.** Absent from `TERMINAL_INSTANCE_STATUSES` (`daemon/constants.py:1061`) and from
`ALIVE_INSTANCE_STATUSES` (`:1119`), yet it IS non-terminal for rooms (`daemon/repositories/room/models.py:226`) and IS
"active" for the scheduler. *Why it matters*: an instance awaiting user input reads as not-alive to the drift reconciler but
alive to the room machinery — two lanes disagree about the same status.

**D12 — One terminal-set copy has divergent semantics and nothing pins the divergence.**
`daemon/services/job_feedback_observer.py:111-117` adds `PAUSED` to the 4-member canonical set (deliberate, documented at
`:105-110`); `daemon/repositories/project/repository.py:1431-1436` hand-writes a 4-member non-terminal set that omits
`idle` and `waiting`. *Why it matters*: a supersession fence placed on a shadow copy inherits its drift risk.

**D13 — The soft terminate leaves live wake handles: the source mapping and the room membership.**
`daemon/services/instance_lifecycle.py:5791-5834` (no `instance_mappings` / `chatroom_members` DELETE; the
`dependency_watchers` rows are TRANSITIONED by the bus, not deleted) vs
`daemon/repositories/instance/repository.py:3744-3760` (the hard-delete path cleans both). *Why it matters*: "at T the
system proactively releases everything that could wake I" — a mapping row plus an existing instance row is a live wake
source (the mapper resolves on existence only).

**D14 — `original_source` is write-once and therefore stale as a binding record.**
`daemon/services/instance_messaging.py:4845-4864`: the write is guarded by `if not current and not
message_source.startswith("internal_")`, so the FIRST external message's source wins and is never refreshed; and the
check-then-set is a read followed by a separate write with no CAS, so two concurrent first messages could both see it
empty. *Why it matters*: a supersession design that reads `original_source` as "the current binding" reads a stale,
race-open value; the binding must be captured from the adapter at supersession time.

**D15 — `CancellationReason.WATCHDOG_RETRY` is dead.** Declared `daemon/cancellation.py:13`; **NOT FOUND** anywhere in
`daemon/` (only `tests/test_cancellation.py`). Minor.

**D16 — The Telegram group binding is channel-scoped despite its own comment.**
`daemon/sources/adapters/telegram.py:857` says "For group chats: reply to the group, but session is per-user", but the code
at `:869-871` uses `session_user_id = chat_id` for groups (shared session). Comment/code contradiction.

**D17 — The scheduler treats `COMPLETED` as "not active".**
`daemon/sources/adapters/scheduler.py` `_is_instance_active`: `is_active = instance.status in (RUNNING, WAITING,
WAITING_CHILDREN)`. *Why it matters*: a `reuse_instance` self-alarm whose mapped instance is `completed` (the normal resting
state of a chat session) proceeds to fire -> the revive carve-out -> a new LLM turn on a superseded instance. This is a
second, independent wake path onto a superseded instance, separate from D1/D2.

**D18 — The revive hole behind the observed leak.** `SQLModelSourceMapper._mapping_instance_exists` checks EXISTENCE ONLY
(in-memory dict or repo.get; no status read — `daemon/sources/mapper.py:248-280`), and `get_or_create_instance` returns the
mapped `agent_instance_id` whenever the row exists (`:471-477`). A superseded instance whose row still exists (terminate
keeps the row, UPDATE status only — `instance_lifecycle.py` docstring step 1 `:5470-5472`) therefore remains the legitimate
delivery target of its binding until the mapping is repointed. Terminate does NOT touch `instance_mappings` (NOT FOUND in
`instance_lifecycle.py`; only `hard_delete_tree` does, `instance/repository.py:3756`). This is a mechanism consistent with
the `ceebe857-933f-4af9-8b7a-c6edcd0eb692` wake-at-2026-12-12T02:40Z observation (which specific artefact woke it — chat
message, schedule fire, room post, watch notification — is **not determinable from code alone**).

**D19 — The schedule-fire notify gate is status-shaped, not supersession-shaped.**
`daemon/services/schedule_fire_notify.py:119-128` drops the notice only when the creator row is TERMINAL. Ari chat sessions
legitimately go COMPLETED between turns, so `completed` must never read as released; conversely an IDLE superseded instance
passes the gate and gets a wake enqueue. The gate has no supersession predicate to consult.

**D20 — Stale docstring in schedule_fire_notify.** The module docstring says the guard protects "`_route_via_job_queue` or
`_defer_delivery`" (`daemon/services/schedule_fire_notify.py:14-15`) but neither function exists in the file (NOT FOUND;
full 249-line read). Cosmetic, but it misleads a designer tracing the deferred-delivery path.

**D21 — No supersession vocabulary exists.** `dispatch_intent` KINDS/REASONS (`daemon/services/dispatch_intent.py:42-62`)
have no supersession kind/reason; the `instances` row has no superseded-by column; `instance_ops` actions have no supersede
action. The durable supersession record the invariant requires has no home yet.

**D22 — The prelude docstring over-promises.** `daemon/services/instance_messaging.py:2967-2968` says "Auto-resume `IDLE` /
`WAITING_CHILDREN` / `COMPLETED` instances to `RUNNING` and bump `last_activity_at` / `version`", but (a) the flip also covers
`TERMINATED`/`ERROR`/`FAILED` (C2) and (b) the bump is **unconditional** — it happens on every enqueue, including a RUNNING
target (C4). A baseline written from the docstring would be wrong on both counts. *Relevance: high* — the baseline column is
what the pins will be written against. (Part 4 defect 1.)

**D23 — The turn-start revive is silent to SSE.** `daemon/manager.py:13224-13255` writes the row and logs, but does **not**
call `live_hub.stream_status_change`, unlike the enqueue prelude (C7). A terminal->RUNNING transition is observable in the DB
and in the log but **not** in the SSE status stream. *Relevance: medium* — any baseline that assumes "status change => SSE"
is wrong for this path; and a fence placed only on the enqueue prelude leaves this path untouched. (Part 4 defect 2.)

**D24 — The version bump is an unguarded read-modify-write.** `daemon/services/instance_messaging.py:3513-3516` bumps
`version` on a row that the turn-start revive also bumps (`daemon/manager.py:13241`). Two concurrent bumps can lose one
increment. The column is described as "Optimistic locking version"
(`daemon/repositories/instance/models.py:69-70`) but no CAS predicate uses it here. *Relevance: low-medium* — `version` is
therefore a weak discriminator for the three classes (§Q3.11): monotonic-ish but not strictly. (Part 4 defect 3.)

**D25 — Nine stale cross-references to the revive block.** The house points at "the send_message revive block" as
`instance_messaging.py:1522-1540` / `:1486-1510` / `:3855-3889` / `:2432-2466`; in THIS tree the flip is at `:3362-3383`.
The stale citations live at `daemon/tools/instance.py:1602` and `:1738`, `daemon/manager.py:13157`, `:13220`, `:16160`,
`:16193`, and `daemon/services/report_delivery_recovery.py:1324`, `:1637`, `:1748`, `:1772-1773`. *Relevance: medium-high* —
every one of them should be corrected. (Part 4 defect 6; verified by opening each cited range.)

**D26 — VOCABULARY_VERSION pin drift at HEAD.** `daemon/checkpoint_metrics.py:301` says `VOCABULARY_VERSION: int = 12`
(bumped by commit 988e84188, whose comment says "the contract requires the marker to move (11 -> 12)"), but three pins
still assert `== 11`: `tests/unit/metrics/test_metrics_vocabulary_amendment.py:49`,
`tests/unit/metrics/test_metrics_family_adjudication.py:1056`, `tests/unit/test_pok_grant_pins.py:323`. Worktree clean, no
skip/xfail markers, no conftest override. Tests were NOT run (read-only lane) — but on the code as written these three are
red at tip. *Relevance*: it is the exact failure mode (bump the code, miss the pins) the supersession lane must not repeat.

**D27 — The "graphless husk" hazard is copy-only, and the husk lane is a recovery lane, not a wake lane.**
`daemon/tools/instance_ops.py:1576-1583` (D6 above) and `daemon/services/husk_recovery.py` (the lane's acts were not read;
it is an existing *recovery* path and was deliberately not baselined — part 4 named this). *Relevance: medium* — the husk
class must not be mistaken for the superseded class.

---

# Open questions for the designer

**OQ-1 (MANDATORY — the binding-key conflict; NOT resolved here, both readings presented with their evidence).**
The commission's evidence says the binding is `(source, channel, user)`, derived from
`metadata.original_source = "my-discord-bot:<channel_id>:<user_id>"`, with three live sessions sharing one channel id under
three user ids. The code says the binding is `(source_id, external_user_id)` and that `external_user_id` is CHANNEL-SCOPED
for Discord, Slack and Telegram groups.
- *Reading A (the commission's evidence)*: the triple's third component is a USER id; three rows differ only in the user
  dimension, so the binding is per-user-per-channel and a `/new` in channel X by user U1 must not fence user U2's session in
  the same channel.
- *Reading B (the code)*: `external_user_id` for a Discord regular channel is `f"{guild_id}:{channel_id}"`
  (`daemon/sources/adapters/discord/adapter.py:1041-1042`), for a thread `f"{guild_id}:{parent_id}:{channel_id}"`
  (`:1036-1038`), for a DM `f"dm:{user_id}"` (`:1030`); Slack channel `{workspace}:{channel_id}` and DM
  `{workspace}:{user}` (`daemon/sources/adapters/slack/adapter.py:1131-1140`); Telegram groups use `chat_id` as the session
  (`daemon/sources/adapters/telegram.py:869-871`) — i.e. **there is NO user dimension for channels**. Under Reading B, the
  observed triple's FIRST component is the guild and the SECOND is the channel, so "three sessions sharing one id under
  three other ids" means three DIFFERENT CHANNELS in one guild, and the binding is channel-scoped, not user-scoped.
  `original_source` is confirmed to be the 2-part `source_id:external_user_id` pair by the notify_user parser
  (`daemon/tools/notify_user.py:647-659`) and by the mapper's key (`daemon/sources/registry.py:1254`,
  `source = f"{source_id}:{msg.external_user_id}"` at `:1381`).
- *Where the user dimension would have to be minted*: **NOT FOUND in the code** for the channel case. The only 3-part key
  in the house is `key_for_slack_thread(workspace_id, channel_id, thread_ts)`
  (`daemon/services/dispatch_intent.py:110-111`) — a thread, not a user. The commission's "user id" component therefore
  has no code-level producer identified here (the Discord adapter's `guild_id`/`channel_id` are the two components it
  actually builds).
- *Decision needed*: which notion the supersession record carries — the adapter session identity, the `original_source`
  triple as observed, or a NEW explicit 3-part key minted at supersession time (the `key_for_slack_thread` precedent) — and
  consequently whether a `/new` on one user/channel pair may fence another pair's session.

**OQ-2 — Does the fence key on the binding at all, or only on the instance id?** (Q8.6.) A per-instance durable flag needs
no binding key and keeps the zero-behaviour-change proof trivial; a binding-keyed fence needs OQ-1 answered first and must
also handle the mapping repoint.

**OQ-3 — Where does the durable supersession record live?** A new `instances` column (`superseded_at` + `superseded_by`),
a `dispatch_intent`-style metadata stamp (or a new kind in that vocabulary — noting `merge_dispatch_intent` raises on a kind
change, `daemon/services/dispatch_intent.py:179-205`), or a new table with its own `daemon/migrations/versions/*.sql`. Which
is the fence's source of truth?

**OQ-4 — Which write site owns the stamp, and what is the ordered choreography at T?** (§Q8.2.) The current `/new` order
(delete mapping -> terminate old -> create successor) has no stamp and swallows the terminate failure
(`daemon/sources/registry.py:1258`, `:1265`, `:1268-1269`). Does the fence's record get written in the same transaction as
the mapping change, and who owns it — the chat ingress (`registry.py:_handle_message:1157`), the command dispatcher, or the
`/new` handler itself?

**OQ-5 — Is the refusal a status code, an error-shaped tool result, or a structured event?** (§Q8.5, and part 4's
question 4.) The house has three incompatible precedents: `instance_reclaim`'s `target-not-terminal` refusal string, the
answer path's HTTP 410 `ANSWER_TARGET_TERMINAL`, and the room lane's "do not enqueue, emit a durable pending event". Which
per surface? And does a refusal write an audit row (`instance_ops_audit.write_refusal`), and does it consume budget?

**OQ-6 — Fail-open or fail-closed at the turn-start backstop?** The backstop is fail-open by design
(`daemon/services/instance_messaging.py:4705`). The invariant requires refusal with a typed, audited reason — that inverts
the default at exactly this seam. Explicit ruling needed, including what happens if the record read itself fails (the house
pattern elsewhere is fail-closed for park/release decisions — `question_pause_set.py:630-637`,
`dependency_bus.py:470-491`).

**OQ-7 — What is released at T, and does supersession imply cancelling an in-flight turn?** (§Q8.7.) Six of the twelve
instance-keyed wake artefacts have no wired releaser (§Q6.1). Does T call the terminate path (extended), or a separate
release routine? And a superseded instance that was RUNNING at T: cancel the turn (pause/terminate-class) or merely bar new
turns?

**OQ-8 — What is the interaction with the scheduler's `reuse_instance` fire?** `daemon/sources/adapters/scheduler.py`
`_is_instance_active` treats `completed` as inactive, so a self-alarm on a superseded (completed) instance fires. Is the
scheduler fire in scope for the fence, or is it out of scope because the release at T should have disarmed the schedule?
(CLOSED by the 23:10Z ruling — see §Q8.11: `/new` NEVER supersedes a standing-duty (armed) session, and standing-duty is
decided by `enabled` + `armed` + bound, NEVER by recurrence. The armed predicate's anchors — and the fact that `armed` is
DERIVED rather than stored — are in §Q8.11(a). The residual the ruling does not cover: the fence's PLACEMENT for a
non-standing-duty instance remains §Q8.4 / OQ-4 / OQ-6.)

**⚠ OPEN QUESTION (E6, front door 23:40Z) — `armed` does NOT exist as a field; the ruling's predicate rests on a derived
flag.** The 23:10Z ruling defines STANDING-DUTY as "a schedule row that is `enabled` AND `armed` AND bound to it". In this
tree `enabled` IS a real column (`daemon/repositories/source/models.py:113`), but **`armed` is NOT a stored field — NOT
FOUND** as a column: it is a DERIVED read-side flag (`daemon/services/scheduling_service.py:256-258`; `is_armed` `:680-690`)
computed as `enabled AND status ∉ {cancelled, stopped}`, surfaced at `:258`/`:294`/`:1024`. Two decisions are therefore owed
to the designer: (i) is the standing-duty predicate evaluated at DECISION TIME from `enabled` + `status` (derived), or does
it need a NEW durable marker (a column or a config key) so the choke-point read is one indexed read? (ii) "bound" is a
MAPPING ROW (`instance_mappings(source_id, external_user_id) → agent_instance_id`, `repository.py:1282-1293`), and the
per-instance lookup is NOT FOUND — `get_instance_mapping_by_instance` is `.first()`-only and unfiltered
(`repository.py:1295-1304`), so an instance with both a chat mapping and a self-alarm mapping is ambiguous: which query is
authoritative? (The (e) release items for a deferred fire are enumerated in §Q6.4.) VERIFIED / NOT FOUND.

**OQ-9 — Does the fence consume the revive budget?** The agent-tool revive-once counter is in-memory and only
ERROR/FAILED prior statuses consume it (`daemon/tools/instance.py:5274-5281`); the user-API revive path is a different
authority (`:5269-5272`). Is supersession a *budget* question (bounded revives) or a *durability* question (a durable
record)? A durable record is required; the budget is not.

**OQ-10 — Should a superseded PAUSED instance be terminalized before release?** Pause deliberately PRESERVES bus watchers
(`daemon/services/instance_lifecycle.py:365-370`) and holds PAUSED task rows; releasing "everything that could wake I" on a
paused instance contradicts the pause contract unless the pause is resolved first.

**OQ-11 — Is `completed` ever allowed to mean superseded?** No — but the design must state it explicitly: the fence keys on
the durable record, never on a status inference (§Q3.11(c), `daemon/services/schedule_fire_notify.py:119-128` as the
cautionary example).

**OQ-12 — What is the pin set for the zero-behaviour-change requirement?** Which of the 19 existing pin anchors
(§Q7.3) cover the fence, does the baseline get asserted per-surface or through the shared C1-C10 observables, and what is the
fence's own positive observable (a registered event kind? an audit row?) so a pin can assert that the fence FIRED rather than
merely that nothing changed?

---

*End of document. Assembled 2026-12-12 from parts 1-4 in worktree
`/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle` @ `8990fffde3db0cda96302e9b3ea10e87de84b6c3`; cross-part
conflicts C1-C5 resolved by re-reading the decisive lines in that tree (see the Verdict in brief and the per-section
"conflict C#" notes).*
