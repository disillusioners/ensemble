# System Schedules — the daemon-owned schedule row class

Status: current (system-schedule-row-class, 2026-12-15).
Scope: `source_configs` rows of `source_type="scheduler"` that the DAEMON
owns (the class is generic; member #1 is the disk-watchdog hourly backstop).

## 1. What a system schedule row IS

A schedule row belongs to exactly one OWNER CLASS:

| Owner class | Classification rule |
|---|---|
| `system` | `system_owned is True` **OR** `config["system_key"]` is a non-empty string — **either signal suffices** |
| `agent`  | everything else (minted by an agent tool or the REST interface) |

The stable identity is `config["system_key"]` (e.g. `disk_watchdog_backstop_v1`),
**never** the human label: a rename cannot shadow, duplicate, or hijack a
system row. `system_owned` is the protection column (server-default FALSE;
only a daemon write path sets it TRUE). Both signals are set on every
seeder-minted row, so a freshly minted row is protected from the first
second.

The classification + typed refusal chokepoint is
`daemon/services/schedule_row_class.py`:
`is_system_row()` / `owner_class()` / `assert_row_mutable()` /
`SystemScheduleRefused(code, verb, system_key, message)`.

Read surfaces carry the class explicitly: `owner: "system" | "agent"`,
`system_key`, and a one-line `condition_summary` (e.g.
`metric ensemble_disk_watchdog_sustained_breach gte 1 (on_no_data=closed)`)
on the REST list/detail/PUT echo and on the `task_schedule_list` tool
output.

## 2. The verb matrix — ALLOWED / REFUSED per surface

`REFUSED` means the row-class chokepoint raises `SystemScheduleRefused`
with the listed reason code. Routers map it to **HTTP 403** with
`detail = {"code": <code>, "legacy_code": ..., "verb": ..., "message": ...}`
(agents' tools render `ERROR: <message>` with the code inside). The ONLY
override is the daemon env `ENSEMBLE_SYSTEM_OWNED_WRITE_OVERRIDE=1`
(operator, at daemon start — never a request parameter, never agent-reachable).

### Agent tools (`daemon/tools/scheduling.py` — `scheduling` category)

| Tool | System row | Reason code on refusal |
|---|---|---|
| `task_schedule` (create) | **ALLOWED** (mints an AGENT row; cannot mint a system row) | — (create-as-system is refused if a payload ever carried `system_key`: `SYSTEM_SCHEDULE_CREATE_AS_SYSTEM`) |
| `task_schedule_list` | **ALLOWED** (read; emits `owner: "system"`) | — |
| `task_schedule_update` (message/label/when/timezone/priority) | **REFUSED** | `SYSTEM_SCHEDULE_UPDATE` |
| `task_schedule_update(paused=True)` | **REFUSED** ("can't disable") | `SYSTEM_SCHEDULE_PAUSE` |
| `task_schedule_update(paused=False)` | **REFUSED** ("can't re-arm") | `SYSTEM_SCHEDULE_RESUME` |
| `task_schedule_cancel` (by id or label) | **REFUSED** (terminal) | `SYSTEM_SCHEDULE_CANCEL` |
| `task_schedule_run_now` | **ALLOWED only through the owning service's fence path** (see §4) | `SYSTEM_SCHEDULE_RUN_NOW_*` (§4) |

### HTTP (`daemon/routers/schedules.py`, `daemon/routers/sources.py`)

| Route | System row | Reason code on refusal |
|---|---|---|
| `GET /api/schedules`, `GET /api/schedules/{id}` | **ALLOWED** (read; emits `owner`/`system_key`/`condition_summary`) | — |
| `GET /api/schedules/{id}/executions` | **ALLOWED** (read ledger) | — |
| `POST /api/schedules` (create) | **ALLOWED** (mints an agent row; the typed body cannot carry a system identity) | — |
| `PUT /api/schedules/{id}` — with `config.condition` | **REFUSED** (condition-edit) | `SYSTEM_SCHEDULE_CONDITION_EDIT` |
| `PUT /api/schedules/{id}` — any other field/config | **REFUSED** (update) | `SYSTEM_SCHEDULE_UPDATE` |
| `DELETE /api/schedules/{id}` (cancel) | **REFUSED** (terminal) | `SYSTEM_SCHEDULE_CANCEL` |
| `POST /api/schedules/{id}/stop` | **REFUSED** ("can't disable") | `SYSTEM_SCHEDULE_STOP` |
| `POST /api/schedules/{id}/start` | **REFUSED** ("can't re-arm") | `SYSTEM_SCHEDULE_START` |
| `POST /api/schedules/{id}/trigger` | **ALLOWED by the row class, but the REST caller carries no agent identity** (`caller_agent_id=""`, hardcoded in the router) and the run-now caller gate is ari-only → REST trigger on a system row ALWAYS answers **403** `SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED` (the router's success branch is unreachable for system rows). The live run-now path is the agent verb `task_schedule_run_now` (§4). | `SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED` |
| `PUT /api/sources/{id}` — `enabled` toggle | **REFUSED** (PRECEDENCE: for a SCHEDULER-typed row the scheduler type-guard fires FIRST → **400** `SCHEDULER_SOURCE_UPDATE_NOT_ALLOWED`; the 403 `SYSTEM_SCHEDULE_ENABLE_DISABLE` is reachable only for a system row of ANOTHER source type) | `SYSTEM_SCHEDULE_ENABLE_DISABLE` |
| `PUT /api/sources/{id}` — `config` | **REFUSED** | `SYSTEM_SCHEDULE_CONFIG_REPLACE` |
| `PUT /api/sources/{id}` — `name` / `autostart` | **REFUSED** | `SYSTEM_SCHEDULE_UPDATE` |
| `DELETE /api/sources/{id}` | **REFUSED** (scheduler rows are never purgeable here: `SCHEDULER_SOURCE_UPDATE_NOT_ALLOWED`) | — |
| `POST /api/sources/{id}/start|stop` | **REFUSED** for scheduler rows (type guard) | — |

### Service layer (`daemon/services/scheduling_service.py`)

Every mutating service entry re-asserts the chokepoint, so ANY caller
(tool, router, internal) inherits it: `create_schedule` (create-as-system),
`update_schedule` (pause/resume/update), `cancel_schedule` (cancel),
`run_schedule_now` (run-now), and the supersede release
(`release_schedules_for_supersede`) **skips** system rows
(`not_released_skipped_protected`).

### Full typed reason-code vocabulary (closed set)

`SYSTEM_SCHEDULE_CREATE_AS_SYSTEM`, `SYSTEM_SCHEDULE_UPDATE`,
`SYSTEM_SCHEDULE_CONDITION_EDIT`, `SYSTEM_SCHEDULE_PAUSE`,
`SYSTEM_SCHEDULE_RESUME`, `SYSTEM_SCHEDULE_STOP`, `SYSTEM_SCHEDULE_START`,
`SYSTEM_SCHEDULE_CANCEL`, `SYSTEM_SCHEDULE_DELETE`,
`SYSTEM_SCHEDULE_ENABLE_DISABLE`, `SYSTEM_SCHEDULE_CONFIG_REPLACE`, and the
run-now family `SYSTEM_SCHEDULE_RUN_NOW_{FENCE_REFUSED, LANE_IN_FLIGHT,
LANE_WINDOW, BACKOFF, NOT_AUTHORISED, CONFIG_DEGRADED, NOT_PERMITTED,
UNAVAILABLE}`.

## 3. Settings lock — "can't disable" includes "can't neuter"

The system row's threshold knobs are SYSTEM-LOCKED
(`daemon/services/system_locked_settings.py`): exactly the six
`limits.disk_watchdog_*` managed keys, ENUMERATED from the settings
registry (a future watchdog knob extends the lock by construction).

* `settings_set` / `settings_clear` (the agent tools) and the HTTP settings
  `PUT`/`DELETE` are **REFUSED** with `SYSTEM_SETTING_READ_ONLY` — flipping a
  threshold so the lane never fires is the same act as cancelling it. On the
  HTTP surface the refusal is a typed **403** with
  `{"code": "SYSTEM_SETTING_READ_ONLY", "key": …, "message": …}` (never a 500).
* `settings_get` (the agent tool) AND `GET /api/settings/daemon[/{key}]`
  (HTTP) report `locked: true` / `writable: false` for those keys, so the
  settings UI can render the lock.
* Operator changes go through the daemon control surface (env / yaml at
  boot), never a managed-key write. `len(MANAGED_KEYS)` stays 35 (this lane
  adds no key).

## 4. Run-now on a system row — the fence path (A4)

`task_schedule_run_now` (tool) and `POST /api/schedules/{id}/trigger` (REST)
on a SYSTEM row do NOT fire the stored message. They CALL the owning
service's `run_now()` — the SAME `pre_dispatch` fence path an automatic
fire uses (fresh tick → evaluator → follow-through → `Fences.pre_dispatch`
→ dispatch). Nothing is reimplemented:

* **rule 6** — one lane per 24 h per population (typed `kind=`, in-process
  census): a lane already dispatched inside the window → REFUSED
  `RUN_NOW_LANE_WINDOW`;
* **rule 3** — an in-flight same-kind lane (or the in-process dispatch lock)
  suppresses → REFUSED `RUN_NOW_LANE_IN_FLIGHT`; a census that cannot be
  READ (census UNKNOWN) is NOT "in flight" → REFUSED the generic
  `RUN_NOW_FENCE_REFUSED` (fail-closed);
* **backoff** — the post-void backoff is live → REFUSED `RUN_NOW_BACKOFF`;
* **evaluator authority** — no sustained breach → REFUSED
  `RUN_NOW_NOT_AUTHORISED` (the daemon evaluator is the ONLY authoriser);
* **degraded config** → REFUSED `RUN_NOW_CONFIG_DEGRADED`;
* **caller gate** (mirrors `disk_watchdog_run_now`, ari-only) →
  `RUN_NOW_NOT_PERMITTED`; **owner unarmed** → `RUN_NOW_UNAVAILABLE`
  (also the answer for an UNREGISTERED system key — the owner is resolved
  by `system_key` through the code-owned registry, so a forged key-only row
  dispatches nothing);
* any other fence refusal → `RUN_NOW_FENCE_REFUSED`.

Wire status: `RUN_NOW_NOT_PERMITTED` → **403** (authorization); every other
run-now refusal → **409** (the state refuses), both with the
`{"code", "legacy_code", "message"}` envelope. Rule 5 holds inside the
owner: the cycle's report is emitted ALWAYS, even when nothing is reclaimed.
The manual run-now ALSO writes a `schedule_executions` receipt (the same
ledger `GET /api/schedules/{id}/executions` reads): `dispatched` on a lane,
`skipped_by_condition` when the evaluator authorises nothing, `failed`
(carrying the typed code + refusal text) otherwise.

An AGENT row's run-now keeps the classic manual-trigger semantics (the live
adapter enqueues the fire; the execution ledger records it).

## 5. How to watch a system schedule

* **Executions**: `GET /api/schedules/{id}/executions` (REST) — the stored
  fire ledger; a system row's fires show there like any schedule fire.
* **The owning service's state**: the disk watchdog publishes
  `ensemble_disk_watchdog_sustained_breach` (the gauge the backstop's
  `condition` reads) and liveness metrics; `disk_watchdog_status` (agent
  tool) reads samples, the current verdict, the in-flight census, the
  rule-6 anchors and next-allowed times.
* **Alerts**: fence refusals and dispatched lanes emit through the
  watchdog's alert stream (deduped) — a refusal is REPORTED, never silent.
* **The runbook for the metric condition contract**:
  `docs/runbooks/schedule-metric-conditions.md`.

## 6. Stopping a system schedule — the ONLY stop is host-level

There is NO in-app stop verb for a system row (stop/start/pause/cancel/
delete/update are all REFUSED; the settings that neuter it are locked).
The only ways to stop one:

1. **Stop the daemon unit** on the host (`systemctl stop ensemble-main`
   — the system-level unit; `systemctl --user` reads the wrong manager and
   reports inactive — see the live-unit POK note).
2. **Host configuration** — the owning service's arm env / config at daemon
   start (e.g. `ENSEMBLE_DISK_WATCHDOG_ENABLED=0` for the watchdog), or
   removing the member from the code-owned registry in a release.

Both are operator actions on the host, never an agent-reachable API call.
