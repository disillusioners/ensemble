# Research Findings — Auto-Join Hooks, Spawn Seams, Activity Tracking, GC Patterns

> **Provenance:** verbatim report of explorer instance `plan-explorer-autojoin-gc` (`0d7bd50a-cdcd-4bf4-b57d-3cbf65958112`), delivered 2026-12-04. Staged by the planner for the plan-creation worker. Content is the explorer's own, unedited; all citations are `file:line` at worktree HEAD `d9db17884` (branch `feature/ari-nest-room`).

## Confidence: HIGH

## Concise
The Ari-room auto-join exists in this worktree exactly as the project knowledge describes: 5 hook sites → `auto_join_best_effort` → `maybe_auto_join_tree_room`, both kill-switches read at call time, and the explicit `join_room` spawn path ungated by any room flag. The decisive correction for the plan: today's room is **per-tree** (scope = the instance's `tree_root_id`, owner = tree root), not nest-wide, so a "one shared nest-wide room" does not exist yet; and activity for the prune must come from `instances.last_activity_at`/`updated_at` (not bumped on every message), with `RoomGcSweeper` + `MaintenanceService.register` as the house sweep pattern to copy.

---

### 1. THE AUTO-JOIN PATH

**Helper chain (both exist in code today):**

| Function | Location | Signature | What it does |
|---|---|---|---|
| `auto_join_best_effort` | `daemon/services/joined_room_context.py:164-188` | `async def auto_join_best_effort(manager, *, instance_id: str, agent_id: str \| None) -> "str \| None"` | Normalises agent id once (`str(agent_id or "")`), calls `maybe_auto_join_tree_room`, **never raises** (`except Exception` → warn+None, `:179-185`), logs the returned line (`:186-188`). The four non-tool sites used to discard the line. |
| `maybe_auto_join_tree_room` | `daemon/services/joined_room_context.py:191-476` | `async def maybe_auto_join_tree_room(manager, *, instance_id: str, agent_id: str) -> "str \| None"` | The policy: gates → tree-root resolution → room resolve/materialize under a tree-scoped lock → reclaim → validate → join → notify. Returns `"room join: room=… member_name='…'"` or `"auto-join: skipped (<Reason>)"`. |

Supporting helpers: `short_id_member_name` (`joined_room_context.py:154-160`), `_reclaim_dead_members` (`:517-573`), `_stamp_skip` (`:576-594`, writes instance metadata key `ari_room_auto_join`).

**Gates inside `maybe_auto_join_tree_room` (in order):**

```python
# daemon/services/joined_room_context.py:199-208
    if not resolve_auto_join_enabled():      # :199  kill switch
        return None
    if agent_id not in ARI_ROOM_JOIN_AGENT_IDS:  # :201-202  ari-only
        return None
    room_service = getattr(manager, "_room_chat_service", None)   # :203
    instance_repo = getattr(manager, "_instance_repository", None) # :206
```

**How the room is RESOLVED — by tree root, not by a literal global name, not by the joiner's owner:**

```python
# daemon/services/joined_room_context.py:131-133
ARI_ROOM_NAME = "ari-room"
SYSTEM_ROOM_KIND_ARI = "ari_room"
ARI_ROOM_JOIN_AGENT_IDS: frozenset[str] = frozenset({"ari"})

# daemon/services/joined_room_context.py:210-214  — TREE ROOT, not owner_instance_id
    tree_root: str | None = None
    ...
    tree_root = await _asyncio.to_thread(instance_repo.get_tree_root_id, instance_id)

# daemon/services/joined_room_context.py:237-242  — resolve/materialize under a TREE-scoped lock
        lock = await room_service.get_room_lock(f"ari-materialize:{tree_root}")
        async with lock:
            room = await _asyncio.to_thread(
                room_service._repo.get_system_room, tree_root, SYSTEM_ROOM_KIND_ARI, ARI_ROOM_NAME
            )

# daemon/services/joined_room_context.py:276-283  — materialize: scope=tree root, OWNER=tree root
                        created = await room_service.create_room(
                            name=ARI_ROOM_NAME,
                            tree_root_id=tree_root,
                            owner_instance_id=tree_root,
                            owner_member_name="owner",
                            owner_agent_id="ari",
                            system_kind=SYSTEM_ROOM_KIND_ARI,
                        )
```

⇒ **Today there is ONE room PER TREE**, named `"ari-room"`, owner = tree root. A nest-wide room (one shared room across the whole nest) does **not** exist in this tree. Foreign-same-name rooms are ignored, never adopted (`:253-273`); unreadable rooms re-raise so no second `system_kind='ari_room'` row can be materialised (`:243-261`).

**Join mechanics:** reclaim (`:416`) → `validate_room_join(room_id=room_id, joiner_tree_root=tree_root)` (`:429`) → `_join_member_sync` in a worker thread (`:433-440`) → `notify_spawn_join` (`:443`). A tree-root Ari self-join carve-out returns the owner row instead of a second child row (`:374-409`).

**THE 5 HOOK SITES — all call `auto_join_best_effort` (verified: exactly 5 call sites under `daemon/`):**

| # | file:line | Trigger | What it passes |
|---|---|---|---|
| 1 | `daemon/manager.py:12302-12308` (inside `spawn_instance_with_mcp`, def `:12238`) | after `self.spawn_instance(...)` returns (`:12293`) — the async facade | `self, instance_id=instance_id, agent_id=effective_agent_id` (`:12305`); `effective_agent_id` = explicit param else `kwargs["agent_id"]` (`:12280`) |
| 2 | `daemon/routers/mappings.py:125-131` | HTTP source-mapping creation (external user → new instance); spawn at `:119` | `manager, instance_id=instance_id, agent_id=resolved_agent_id` (`:128`) |
| 3 | `daemon/sources/adapters/slack/thread_manager.py:230-236` | Slack thread `get_or_create_instance` — new thread ⇒ new instance; spawn at `:219` | `self._manager, instance_id=instance_id, agent_id=agent_id` (`:233`) |
| 4 | `daemon/tools/instance.py:3929-3939` (tool `spawn_instance`, def `:3593`) | agent tool call; runs **before** `_auto_dispatch_first_turn` (`:3943-3949`); keeps the line for the tool result | `manager, instance_id=new_instance_id, agent_id=agent_id` (`:3936`) |
| 5 | `daemon/tools/instance.py:4362-4368` (tool `spawn_councilor`, def `:4223`) | agent tool call; after `manager.spawn_instance(...)` at `:4349` | `manager, instance_id=new_instance_id, agent_id=resolved_agent_id` (`:4365`) |

**Two spawn surfaces exist that are NOT hooked** (both spawn `agent_id="governor"`, so today's ari-only predicate excludes them — but they are census gaps):
- `daemon/tools/instance.py:4558` (`gov_instance_id, _ = manager.spawn_instance(agent_id="governor", …)`)
- `daemon/tools/instance.py:4770` (same shape, second council-convene tool)

The guard test that owns this census: `tests/unit/tools/test_instance_auto_join.py:195-235` — AST census of every `spawn_instance(` call under `daemon/`, asserting `len(hits) == 9` (`:218`), each site classified HOOKED ∪ FUNNEL ∪ WHITELISTED with a reason (`:216-222`, `:234-235`), and a drift alarm pinning each site's enclosing function (`:224-228`).

### 2. ROOM FEATURE FLAGS

```python
# daemon/_env_flag.py:57-64, 88
def env_flag_enabled(var: str, *, disable_values=frozenset({"0","false","no","off"}),
                     truthy_values=None, warn_unknown=False, default_value="1") -> bool:
    ...
    raw = os.environ.get(var, default_value).strip().lower()   # :88  ← os.environ read INSIDE the call
```
⇒ **read-at-call-time CONFIRMED** (`daemon/_env_flag.py:88`); absent ⇒ ON (`DEFAULT_VALUE = "1"`, `:54`; unknown ⇒ ON, no warning, `:93-95`).

| Flag | Default | Resolver | Read at |
|---|---|---|---|
| `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` | **ON** (absent ⇒ enabled) | `daemon/services/joined_room_context.py:145-151` | `maybe_auto_join_tree_room:199` (per auto-join attempt) |
| `ENSEMBLE_ROOM_WORKING_TAGS_ENABLED` | **ON** | `daemon/services/joined_room_context.py:136-142` | `joined_room_context.py:852`; `daemon/tools/room.py:686, 758, 781, 957, 974, 1022, 1082, 1084` |

Both use the extended disable set `{"0","false","no","off","disabled"}` (`:141`, `:150`). `resolve_auto_join_enabled` has exactly ONE call site (`:199`) — this is the proof used in §3.

### 3. THE EXPLICIT SPAWN JOIN PATH

- **Parameter:** `daemon/tools/instance.py:3371-3380` (`join_room: Annotated[str | None, …]`), documented at `:4168`. It is an **agent-tool parameter only** — there is no HTTP route carrying `join_room` (grep over `daemon/routers/` finds none). `spawn_councilor` has no `join_room` param (`:4223-4228`).
- **Handling:** `daemon/tools/instance.py:3814-3833` — blank value ⇒ typed `RoomJoinError` (`:3820-3824`); non-blank ⇒ `_prepare_room_join(...)` (`:3826-3833`).
- **Validation:** `_prepare_room_join` — `daemon/tools/instance.py:3141-3191`: resolves the **caller's** tree root (`:3174-3176`, child.tree_root ≡ caller's root), then `room_service.validate_room_join(room_id=join_room, joiner_tree_root=tree_root)` (`:3177-3179`), then the naming cascade (`:3180-3184`).
- **The 5-conjunct admission predicate:** `daemon/repositories/room/membership.py:236-314` —
  1. room exists → `RoomJoinUnknownRoomError` (`:264-269`);
  2. `room.state == active` → `RoomJoinRoomStateError` (`:270-274`);
  3. `joiner_tree_root == room.tree_root_id`, `None` fails CLOSED → `RoomJoinCrossTreeError` (`:275-281`);
  4. `COUNT(active members) < ROOM_MAX_MEMBERS` (`=16`, `:126`) → `RoomJoinMemberCapError` (`:282-295`);
  5. sibling ACTIVE rooms in the tree `< ROOM_MAX_ACTIVE_ROOMS_PER_TREE` (`=8`, `:127`) → `RoomJoinRoomCapError` (`:296-311`).
  Refusal text mapping: `daemon/tools/instance.py:3194-3229`.
- **Membership row is created INSIDE the spawn transaction:** `daemon/services/instance_lifecycle.py:5930-5945` (`join_room_in_session`), instance row `:5950-5963`, hierarchy row `:5966-5974`, one commit `:5992-5993`; the spawn runs under the per-room lock (`daemon/tools/instance.py:3843-3855`).

**Claim "the explicit spawn join path is never gated by the room feature flags" — CONFIRMED:** `resolve_auto_join_enabled` / `resolve_working_tags_enabled` are referenced only at `joined_room_context.py:199` and `joined_room_context.py:852` + `tools/room.py`; nothing in `_prepare_room_join`, `validate_room_join`, `join_room_in_session` or the spawn transaction consults them. (There is also **no ari-only check** on the explicit path — any agent may join any room in its own tree.)

### 4. JOB / TASK-DRIVEN SPAWN (instance_mode=new_instance)

**Seam:** `daemon/services/job_processor.py` — three spawn sites, **all** through `spawn_instance_with_mcp`:

| Site | Context |
|---|---|
| `job_processor.py:1296-1304` | re-spawn of a crashed/orphaned PROCESSING job (reuses the job's `instance_id`) |
| `job_processor.py:1402-1410` | resume of a genuine orphan (no instance row) |
| `job_processor.py:1683-1694` | **TASK path** — the scheduled-fire new-instance spawn (`dispatch_intent=build_intent("schedule-fire","job-processor","scheduler", …)`) |
| `job_processor.py:1679-1681` | message path — *"message jobs use the existing instance"* ⇒ **no spawn** |

**Does the job path run the auto-join? YES.** All three call `spawn_instance_with_mcp`, whose body contains hook #1 (`daemon/manager.py:12302-12308`). The auto-join therefore runs for job-created instances (best-effort, non-fatal). It **accepts no `join_room`** — the job spawn calls pass only `agent_id`, `instance_id`, `project_id`, `dispatch_intent`.

**instance_mode plumbing:** `daemon/services/scheduling_service.py:124` (`_VALID_INSTANCE_MODES = ("new_instance","reuse_instance")`), config field `:172-175`, stored into the schedule/source config `:485`, read `:1000`, validated `:1113`; `daemon/models/schedule.py:156-166` (default `new_instance`) and `:232` (`Literal["new_instance","reuse_instance"]`). The mode rides the source/schedule config; a fire enqueues a job and the job processor's TASK path performs the spawn (`reuse_instance` jobs reuse an existing instance ⇒ **no spawn ⇒ no auto-join**).

**WHERE tree_root_id / tree-rootness is assigned:**

```python
# daemon/services/instance_lifecycle.py:5950-5974
            new_instance = Instance(
                instance_id=instance_id,
                ...
                parent_id=parent_id,            # :5957  ← the ONLY tree link
                status=InstanceStatus.IDLE.value,
                instance_metadata=effective_metadata,
                version=1, created_at=now_iso, updated_at=now_iso,
            )
            session.add(new_instance)
            if parent_id is not None:            # :5967
                session.add(InstanceHierarchy(parent_id=parent_id, child_id=instance_id, created_at=now_iso))
```

```python
# daemon/repositories/instance/repository.py:840-858
    def get_tree_root_id(self, instance_id: str) -> str | None:
        current_id = instance_id
        for _ in range(_MAX_TRAVERSAL_DEPTH):
            instance = db_session.get(Instance, current_id)
            if instance is None: return None
            if instance.parent_id is None: return current_id   # :855-856  ← THIS instance IS the tree root
            current_id = instance.parent_id
        return None
```

⇒ **A "tree root" is an instance whose `parent_id` is NULL.** Job/scheduler-spawned instances are created with **no `parent_id`** ⇒ each is **its own tree root** ⇒ each job-created Ari would get **its own private `ari-room`**, not a shared one. (Corollary for the plan: the "one nest-wide room" must change the scope key from `tree_root_id` to a nest-level id.)
Hierarchy rows are transient by construction — deleted on child completion (`child_reports.py:1959-1962`) and on terminate (`instance_lifecycle.py:3331`), never re-inserted on revive (`daemon/repositories/instance/repository.py:860-869`).

### 5. INSTANCE ACTIVITY TRACKING

**Instance-row columns** (`daemon/repositories/instance/models.py`):

| Column | Line | Notes |
|---|---|---|
| `last_activity_at: datetime \| None` | `:72` | tz-naive on PG; serialized `:155` |
| `updated_at: str` | `:87` | ISO-8601 TEXT; **no DB-level onupdate** — an ORM listener auto-stamps it on EVERY ORM UPDATE: `_bump_instance_updated_at` `:199-201` |
| `created_at` | (constructor use `:5961`) | |
| `status` | (`:5958`) | idle/running/waiting_children/completed/terminated/error/failed/… |

**EVERY write site of `instances.last_activity_at` (complete list):**

| Site | What it stamps |
|---|---|
| `daemon/manager.py:12790-12796` (`_revive_terminal_instance`) | terminal→RUNNING revival: `inst_row.last_activity_at = now_utc_naive()` (`:12793`), `version` bump (`:12794`) |
| `daemon/services/child_reports.py:1950-1953` | on a child completing: `parent.last_activity_at = now_utc_naive()` + `version` bump |
| `daemon/services/child_reports.py:6186-6188` | second parent-activity bump site |
| `daemon/services/child_reports.py:4977-4987` | atomic CAS UPDATE (WAITING_CHILDREN→RUNNING discharge): `updated_at=now_iso, last_activity_at=now_dt, version=Instance.version+1` |
| `daemon/services/child_reports.py:5032, 5342, 5529` | further atomic UPDATEs carrying `last_activity_at=now_dt` |

**⚠ Decisive gap for the plan:** `instances.last_activity_at` is **NOT** bumped on every message send or tool call. It moves on child reports, revivals and WAITING_CHILDREN discharges. `instances.updated_at` is broader (auto-stamped by the ORM listener on any UPDATE + explicit writes at `daemon/repositories/instance/repository.py:1915, 1947, 2139, 2188, 2300, 2336, 2363, 3002, 3017, 3167, 3181, 3268, 3289`).

**Existing "last activity" helpers:**
- `get_max_last_activity_in_instances` — `daemon/repositories/instance/repository.py:975-1003` — MAX(`last_activity_at`) over a SET of instances (tree aggregate; NULL rows ignored by MAX). Its docstring warns `last_activity_at` **FREEZES** on waiting_children parents (`:982-987`) — which is why it aggregates.
- Hang detection SQL (age of `last_activity_at`, PG `EXTRACT(EPOCH …)` / SQLite `julianday`, NULL rows skipped) — `daemon/repositories/instance/repository.py:4040-4098`.
- Idle predicate selects `i.last_activity_at` — `daemon/repositories/job_queue/_idle_predicate_sql.py:524`.

**Other activity signals (not on the instance row):**
- `Task.last_heartbeat_at` — `daemon/repositories/task/models.py:284` (indexed), refreshed by the worker: `daemon/repositories/report_injection/repository.py:2220-2232` (`UPDATE task SET last_heartbeat_at = :now`), read by the recovery service `daemon/repositories/task/repository.py:2985-3010`. **This is the true "is this instance alive" signal.**
- `MessageQueue.last_activity_at` — `daemon/repositories/message_queue/models.py:87`, refreshed by `update_activity` (`daemon/repositories/message_queue/repository.py:1050-1066`) — per message row, not per instance.

**`instance_hierarchy` rows carry NO activity:** columns are `parent_id`, `child_id`, `created_at` only (written `instance_lifecycle.py:5966-5974` and `repository.py:666-672`).

### 6. GC / PERIODIC SWEEP PATTERNS

**The house periodic-loop substrate — `MaintenanceService`** (`daemon/services/maintenance.py`):
- `__init__(check_interval_minutes: int = 15)` — `:531`, `:538` (`self._check_interval = check_interval_minutes * 60`).
- `register(name, min_interval_hours, execute_fn, last_run=None, idle_policy=None, max_staleness_hours=None)` — `:566-614`; idle policy resolves from the `JOB_IDLE_POLICIES` table (`:602-611`; `"room_gc_sweep": IdlePolicy.UN_GATED` at `:285`).
- `start()` → `self._task = asyncio.create_task(self._loop())` — `:689`; started by the manager at `daemon/manager.py:5289`.
- `_loop()` — `:709-726`: `await asyncio.sleep(60)` (boot stabilization) then `while self._running: await self._run_pending_jobs(); await asyncio.sleep(self._check_interval)`.
- `_run_pending_jobs()` — `:728-789`: per-job idle gate, attempt stamped before the call (`:781`), failure logged and retried next cycle (`:787-789`).

**THE ONE pattern to copy: `RoomGcSweeper` — `daemon/services/room_gc.py:131-544`**

| Aspect | Value |
|---|---|
| File / class | `daemon/services/room_gc.py:131` `class RoomGcSweeper` |
| Construction | `daemon/manager.py:2602-2605` — `RoomGcSweeper(manager=self, logger=logger)`; import `daemon/manager.py:164` |
| Registration | `daemon/manager.py:4903-4907` — `self._maintenance_service.register("room_gc_sweep", ROOM_GC_INTERVAL_HOURS, self._room_gc_sweeper.execute)` |
| Interval config | `ROOM_GC_INTERVAL_HOURS = 6.0` (`room_gc.py:97`); age knobs `ROOM_GC_CLOSE_AGE_DAYS = 14` (`:90`), `ROOM_GC_IDLE_AGE_HOURS = 72` (`:94`) |
| Loop structure | **no own loop** — it is a registered maintenance job; the service owns the `while`+`sleep` |
| Entry point | `async def execute()` `:278-326` — NEVER raises; dry-run-first latch; logs `room gc: sweep complete — %d candidate(s), %d purged, %d skipped` (`:318-324`) |
| Sweep body | `async def sweep(*, dry_run=False)` `:330-464` — scan → decide → purge; per-room independence; returns `{dry_run, candidates, purged, skipped, errors, unavailable}` |
| Error handling | whole sweep wrapped (`:325-326`); per-room try/except with per-room warn (`:437-454`) |
| Durable latch | `ROOM_GC_KV_CONTEXT_KEY = "room_gc_sweeper"` (`:102`), `ROOM_GC_KV_DRY_RUN_KEY = "dry_run_completed"` (`:105`); read side `_load_dry_run_flag` `:173-238`, write side `_mark_dry_run_done` `:240-274` |
| Batching/limits | room list scans + one batched instance fetch per level (`_liveness_map` `:468-535`, ancestry walk bounded by `_ANCESTRY_WALK_DEPTH = 256`, `:109`) |
| Tests | `tests/unit/services/test_room_gc_sweeper.py` (own suite); **wiring pin** `tests/unit/services/test_room_p6_wiring_pin.py:96-144` (constructed EXACTLY once under `daemon/`; registered EXACTLY once with interval `ROOM_GC_INTERVAL_HOURS` and callback `self._room_gc_sweeper.execute`); `tests/unit/repositories/test_room_capability_row_pin.py:201` (`await RoomGcSweeper(manager=manager).sweep(dry_run=False)`); `tests/unit/repositories/test_room_close_producer.py:197`; idle-starvation list `tests/unit/test_maintenance_idle_starvation.py:111` |

**YES — a room cleanup/purge/retention loop already exists, and it purges ROOMS:** `RoomRepository.purge_room` — `daemon/repositories/room/repository.py:1212-1291`: one transaction per room → count rows → insert ONE content-free `room_purged` Event (`:1254-1269`) → `DELETE room_messages` → `DELETE chatroom_members` → `DELETE chatrooms` (child-first, `:1271-1285`) → commit (`:1286`). It never touches instance rows.

**Purge policy (the collision with the planned nest-wide room):** P-close (closed > 14d) **or** P-idle (active, no activity > 72h, **zero living participants**) — `room_gc.py:349-422`; liveness = `members(state=active) ∪ owner ∪ owner-ancestry`, alive iff the instance row exists AND status is non-terminal (`waiting` counts as alive) — `room_gc.py:468-535` + `daemon/repositories/room/models.py:161-177`. Two additional guards: `rooms_with_undelivered_tagged` (the P-idle **cursor guard** — a tagged row above a member's delivered cursor blocks the purge) — `daemon/repositories/room/repository.py:1645-1688`, used at `room_gc.py:397`.
⇒ **A nest-wide Ari room that is quiet for 72h with no live Ari member is PURGEABLE by the existing sweeper** (unless purge-immunity is added, or the room keeps one live member). The auto-join path re-materializes it lazily (`joined_room_context.py:276-283`), so a purge is survivable but loses the room's message log.

**An existing membership-only prune already exists** — `_reclaim_dead_members` (`daemon/services/joined_room_context.py:517-573`): selects active non-owner members (`:531-536`), batch-fetches the Instance rows (`:548-553`), computes reclaimable = members whose instance row is **missing** or whose status ∈ `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` (`:537-538`, `:554-556`), then `room_service.leave_room(room_id=…, instance_id=…)` per member (`:561-573`). It runs on **every auto-join attempt** (`joined_room_context.py:416`). `leave_room` = membership `state → 'left'`, owner exempt + content-free `room_left` event — `daemon/repositories/room/service.py:396-411` (`daemon/repositories/room/repository.py:973`, `daemon/repositories/room/membership.py:464`).

Other periodic services (reference set): `SourcesGcService` (`daemon/services/sources_gc_service.py:96`), `AuthSessionSweeper` (`daemon/services/auth_session/sweeper.py:59`), `BashSpawnRetentionSweepService` (`daemon/services/bash_spawn_reaper.py:2102`), `UpgradeJournalSweepService` (`daemon/services/upgrade_journal_sweep.py:242`), `StalePauseSweepService` (`daemon/services/stale_pause_sweep.py:479`), `StaleRunningSweepService` (`daemon/services/stale_running_sweep.py:483`), `OrphanWatcherSweepService` (`daemon/services/orphan_watcher_sweep.py:268`), `JobLockSweepService` (`daemon/services/job_lock_sweep.py:93`), `EligiblePendingSweepService` (`daemon/services/eligible_pending_sweep.py:72`), `WatchReconcileSweepService` (`daemon/services/watch_reconcile_sweep.py:91`), `TmpImageCleanupService` (`daemon/services/tmp_image_cleanup_service.py:89`), `WaitingChildrenWatchdog` (`daemon/services/waiting_children_watchdog.py:631`), `CheckpointCleanupJob` (`daemon/services/maintenance.py:1942`).

### 7. INSTANCE DELETION PATHS (instance ROWS)

| # | Site | What is deleted | Trigger |
|---|---|---|---|
| 1 | `daemon/repositories/instance/repository.py:3406-3421` `delete(instance_id)` | the **instance row** (`db_session.delete(instance)`, `:3414`) + `_cascade_instance_deps` (`:3370-3404`: JobWatcher, Task, Event, MessageQueue, InstanceUiPrefs, InstanceHierarchy both directions) | maintenance checkpoint cleanup (below), i.e. the periodic TTL/history-cap path |
| 2 | `daemon/services/maintenance.py:2505` (op B) and `:2745-2763` (op C "Keep only max_instance_history terminal instances", "prunes oldest instances by **updated_at**") → `_cleanup_instance()` → `adelete_thread()` + `instance_repo.delete()` (`:4186`) + `on_instance_deleted` callback (`:4245-4247`) | instance row + checkpoints, for **terminal** instances beyond `max_instance_history` (default 300) | the maintenance cycle (`CheckpointCleanupJob`, `daemon/services/maintenance.py:1942-1991`; ops A–E) |
| 3 | `daemon/repositories/instance/repository.py:3423+` `hard_delete_tree(tree_ids)` — job_locks → job_queue_items → job_watchers → tasks → events → message_queue → instance_hierarchy → **instances** | whole tree, destructive | `daemon/services/instance_lifecycle.py:3489` (`await asyncio.to_thread(repo.hard_delete_tree, tree_ids)`) and the HTTP route `hard_delete=true` (`daemon/routers/instances.py:780-825`, docstring `:816-820`) |
| 4 | `daemon/repositories/project/repository.py:1552-1554` `sql_delete(Instance).where(Instance.project_id == project_id)` (+ hierarchy `:1533-1539`, tasks/events/message_queue `:1543-1549`) | all instance rows of a project | project deletion |
| 5 | `daemon/services/instance_lifecycle.py:5419+` `_terminate_instance_db_sync` | **NOT** the instance row — step 2 is `UPDATE instances SET status='terminated'` (`:5439-5441`); it deletes job_locks / message_queue / task rows | terminate cascade |
| 6 | `daemon/services/child_reports.py:1957-1962` | only the **hierarchy** row: `DELETE FROM instance_hierarchy WHERE child_id=…` — with the explicit comment *"Do NOT delete the instance from instances table — terminate means stop tasks, not delete"* | child completion |

**Consequences for the plan:**
- **No instance-deletion path is triggered by room membership**, so a membership-only prune cannot collide with instance deletion.
- **The inverse does happen:** `_cascade_instance_deps` (path 1) does **not** delete `chatroom_members` rows (there is no FK on `chatroom_members.instance_id` — it is a plain TEXT column, `daemon/repositories/room/models.py:320-323`). So when an instance row is deleted (paths 1–4), its membership rows are **orphaned** — and the existing `_reclaim_dead_members` (which treats a missing instance row as reclaimable, `joined_room_context.py:554-556`) flips them to `state='left'` on the next auto-join attempt. A prune sweep should do the same explicitly.
- Also note the **auto-join's own cap pressure**: membership rows in `state='left'` do not count against `ROOM_MAX_MEMBERS` (`daemon/repositories/room/membership.py:282-295` counts only `state=active`), so a membership-only prune is the only way to keep the roster readable.

---

## SEAMS WHERE A NEST-WIDE AUTO-JOIN MUST HOOK

The decisive structural fact: **today the room scope is `tree_root_id`** (scope = the instance's tree root, owner = tree root). A "nest-wide" room means the scope key must change from *tree root* to *nest id* — that touches the resolution block, the validation predicate, and the owner carve-out.

1. **`maybe_auto_join_tree_room` — `daemon/services/joined_room_context.py:191-476`** (the one helper to change)
   - Tree-root resolution `:210-230` → replace `instance_repo.get_tree_root_id(instance_id)` with a nest-scope resolution (e.g. the daemon/manager instance id). The unresolved-branch stamp/skip (`:218-230`) must survive the change.
   - Materialize lock key `:237` — `f"ari-materialize:{tree_root}"` → nest-scoped key (one global lock for one global room).
   - `get_system_room(tree_root, SYSTEM_ROOM_KIND_ARI, ARI_ROOM_NAME)` `:240-242` → the scope column must hold the **nest id**, not the tree root.
   - `create_room(..., tree_root_id=tree_root, owner_instance_id=tree_root, owner_agent_id="ari", system_kind=SYSTEM_ROOM_KIND_ARI)` `:276-283` → nest id as scope; owner = the nest root (a sentinel/nil owner is **known-broken**: owner-targeted notices and `room_task_decision` are owner-gated — see Related Experience).
   - Owner self-join carve-out `:374-409` keys on `instance_id == tree_root` → must key on the nest root id.
2. **`validate_room_join` — `daemon/repositories/room/membership.py:236-314`** — conjunct 3 (`joiner_tree_root == room.tree_root_id`, `:275-281`) and conjunct 5 (sibling active rooms **in the tree** < `ROOM_MAX_ACTIVE_ROOMS_PER_TREE=8`, `:296-311`) are tree-scoped. A room whose members come from many trees **fails the cross-tree conjunct for every join**. Either a nest-scoped variant of the predicate is needed, or the auto-join path must call a different admission function (`daemon/repositories/room/service.py:307` wrapper → `daemon/repositories/room/repository.py:915-928`).
3. **The 5 hook sites stay the hook points** — `daemon/manager.py:12302-12308`, `daemon/routers/mappings.py:125-131`, `daemon/sources/adapters/slack/thread_manager.py:230-236`, `daemon/tools/instance.py:3929-3939`, `daemon/tools/instance.py:4362-4368`. The census guard `tests/unit/tools/test_instance_auto_join.py:195-235` must be extended to also classify `daemon/tools/instance.py:4558` and `:4770` (governor spawns) — today they are unhooked (ari-only predicate excludes them, but the census counts 9 sites and any new site must be HOOKED ∪ WHITELISTED with a reason).
4. **The explicit `join_room` path** (`daemon/tools/instance.py:3814-3833` → `_prepare_room_join` → `validate_room_join`) stays strict and unchanged — it is the only way a non-Ari enters a room. But "the ONE room an Ari auto-joins" collides with the tool path's ability to create a **second** membership (`tests/unit/tools/test_instance_auto_join.py:742` pins "explicit join yields TWO room join lines") — the plan must state whether a second membership is allowed.
5. **The prune** — new sweeper on the maintenance seam (see below). The activity predicate must read `instances.last_activity_at` **and/or** `instances.updated_at` (item 5 — `last_activity_at` is not bumped per message) or `task.last_heartbeat_at`; the removal mechanism is `RoomChatService.leave_room` (`daemon/repositories/room/service.py:396-411`) ⇒ membership `state='left'` only, never an instance-row delete.
6. **`RoomGcSweeper` collision** — `daemon/services/room_gc.py:330-464`: the nest-wide room must be exempted from P-idle (72h) / P-close (14d) purge, or it is purged out from under the nest (P-idle also needs a live-participant or a purge-immunity rule; the P-idle cursor guard `daemon/repositories/room/repository.py:1645-1688` blocks purge once a tagged row is undelivered).
7. **Reuse, don't duplicate, the existing membership reclaim** — `_reclaim_dead_members` (`daemon/services/joined_room_context.py:517-573`) already prunes membership (missing/terminal instances) on every auto-join; the 7-day prune is the same mechanism with a different predicate.
8. **Durable identity of the one room** — the `chatrooms.system_kind='ari_room'` marker + `get_system_room(scope, system_kind, name)` (`daemon/services/joined_room_context.py:240-242`) with a nest-scoped `scope` column; without it, every tree materializes its own `ari-room` (which is what happens today).

## BEST GC PATTERN TO REUSE

**`RoomGcSweeper` — `daemon/services/room_gc.py:131-544`**, wired as `self._maintenance_service.register("room_gc_sweep", ROOM_GC_INTERVAL_HOURS, self._room_gc_sweeper.execute)` (`daemon/manager.py:4903-4907`), constructed exactly once on the manager (`daemon/manager.py:2602-2605`), running on `MaintenanceService`'s `while`+`sleep` loop (`daemon/services/maintenance.py:689`, `:709-726`; check interval 15 min, `:531`).

Adopt verbatim: the manager-owned sweeper object shape; the `execute()` = never-raises entry point; the `sweep()` = scan → decide → act, per-item independence, summary dict `{candidates, purged/pruned, skipped, errors}`; the per-item try/except + per-item warn log; the `self._log.info("… sweep complete — %d candidate(s), %d purged, %d skipped")` logging style; the dry-run-first durable latch (own KV context key + `dry_run_completed` key) if the prune is destructive-adjacent; the `leave_room` mechanism for the membership-only mutation.

New names/knobs to add (following the same convention): a sweeper class (e.g. `AriRoomMembershipPruneSweeper` in `daemon/services/`), an interval constant (e.g. `ARI_ROOM_PRUNE_INTERVAL_HOURS`), an inactivity constant (`ARI_ROOM_PRUNE_INACTIVITY_DAYS = 7`), a registration on the maintenance seam next to `"room_gc_sweep"` (`daemon/manager.py:4903-4907`), an `IdlePolicy.UN_GATED` entry in `JOB_IDLE_POLICIES` (`daemon/services/maintenance.py:285` area), and a wiring pin in the shape of `tests/unit/services/test_room_p6_wiring_pin.py:96-144` (constructed EXACTLY once under `daemon/`, registered EXACTLY once with the constant interval and the sweeper's own `execute`).

## Related Experience
- 📋 **Prior knowledge CONFIRMED in code**: "5 hook sites → `auto_join_best_effort` → `maybe_auto_join_tree_room`; both switches read at call time (`env_flag_enabled` reads `os.environ` per call); the explicit `join_room` path is never gated" — all three clauses verified above (`joined_room_context.py:191`, `_env_flag.py:88`, and the single resolver call site at `joined_room_context.py:199`).
- ⚠️ **Correction to the plan's premise**: the current room is **PER-TREE** (`tree_root_id` scope, owner = tree root), so "one nest-wide room" is NEW work — the scope key, the cross-tree admission conjunct, and the owner carve-out all move.
- ⚠️ **Reclaim-loop location**: the per-member membership reclaim lives in `daemon/services/joined_room_context.py::_reclaim_dead_members` — **not** in `repositories/room/service.py` or `repository.py` (advisory lists mis-cite those).
- ⚠️ **Room capability ≠ membership**: joining an agent to a room admits it to the roster and injects roster/guidelines into its system message, but does **not** grant the `room` tool category — posting/reading need `room` in the agent's `meta.json` allow set (v0.31.0 gotcha). A nest-wide membership alone does not make ari able to post/read.
- ⚠️ **System-owned room breakage**: the code assumes "the room owner is a LIVE instance"; a SYSTEM-owned (sentinel/nil-UUID) room silently loses the terminal-member proposal notice (owner-targeted), `room_task_decision` (owner-gated), and the room's SSE anchor. Correct authority for a system room = the **member's own tree root** — relevant if the nest-wide room's owner is not a live instance.
- ⚠️ **GC dry-run latch divergence**: `room_gc.py::_load_dry_run_flag` pins the RAM mirror only on a successful read, but `execute()` calls `_mark_dry_run_done()` at the end of the same dry-run sweep (pins unconditionally) ⇒ only a RESTART re-arms the dry run. Measure the docstrings in the **sweep cycle**, not only the primitive.
- ⚠️ **Purge-immunity vs cursor guard**: the global room becomes P-idle-PURGEABLE once no real Ari is alive; the P-idle cursor guard blocks the purge forever once any tagged post exists (`repositories/room/repository.py:1645-1688`).
- ⚠️ **Reclaim bug already fixed in code**: `maybe_auto_join_tree_room` must pass the **real** member-name set to `short_id_member_name` (`joined_room_context.py:337-354`, `:410`) — an empty collision set defeats the 8→12→16 extension.

## Sources
- RAG knowledge base (mode: hybrid) — prior ari-room/room-GC experience records (hook chain, kill-switch timing, GC purge sweeper, reclaim-loop location, cursor guard, room capability gotcha).
- Files (worktree `/home/nea/ensemble-src-wt-ari-nest-room`, branch `feature/ari-nest-room`, read-only):
  - `daemon/services/joined_room_context.py` (:131-133, :136-151, :154-160, :164-188, :191-476, :517-573, :576-594)
  - `daemon/_env_flag.py` (:43, :54, :57-106)
  - `daemon/manager.py` (:164, :12089, :12151, :12238, :12280, :12293, :12302-12308, :12790-12796, :2602-2605, :4903-4907, :5289)
  - `daemon/routers/mappings.py` (:119-131)
  - `daemon/sources/adapters/slack/thread_manager.py` (:219-236)
  - `daemon/tools/instance.py` (:3141-3191, :3194-3229, :3371-3380, :3593, :3814-3855, :3929-3949, :4168, :4223-4228, :4349-4368, :4558, :4770)
  - `daemon/services/instance_lifecycle.py` (:5419-5463, :5930-5974, :5992-5993)
  - `daemon/services/job_processor.py` (:1296-1304, :1402-1410, :1679-1694)
  - `daemon/services/child_reports.py` (:1950-1962, :4977-4987, :6186-6188)
  - `daemon/services/room_gc.py` (:90-109, :131-544)
  - `daemon/services/maintenance.py` (:285, :531-614, :668-789, :1942-1991, :2505, :2745-2763, :4186, :4245-4247)
  - `daemon/repositories/room/membership.py` (:126-127, :236-314, :320-345, :464)
  - `daemon/repositories/room/repository.py` (:915-978, :1212-1291, :1645-1688)
  - `daemon/repositories/room/service.py` (:307, :323, :396-411, :621)
  - `daemon/repositories/room/models.py` (:161-177, :193, :277-368, :374)
  - `daemon/repositories/instance/repository.py` (:622-677, :840-869, :975-1003, :3370-3421, :3423+, :4040-4098)
  - `daemon/repositories/instance/models.py` (:72, :87, :179-201)
  - `daemon/repositories/project/repository.py` (:1533-1554)
  - `daemon/repositories/task/models.py` (:284); `daemon/repositories/report_injection/repository.py` (:2220-2232)
  - `daemon/routers/instances.py` (:780-825)
  - `tests/unit/services/test_room_p6_wiring_pin.py` (:96-144); `tests/unit/services/test_room_gc_sweeper.py`; `tests/unit/repositories/test_room_capability_row_pin.py` (:201); `tests/unit/repositories/test_room_close_producer.py` (:197); `tests/unit/tools/test_instance_auto_join.py` (:195-235); `tests/unit/test_maintenance_idle_starvation.py` (:111)
