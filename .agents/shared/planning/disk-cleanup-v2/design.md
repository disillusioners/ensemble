# disk-cleanup-v2 — DESIGN

**Commission:** `disk-cleanup-v2` (repo `agents-ensemble`). Author: planner (this doc). Implementer: a developer (coder). Reviewer: holds the implementation against THIS doc and plan.md.

**Base:** `6d61f6442596a88913f5822b6618d1ad9449f407` (`origin/latest` at commission open; v0.32.86). Worktree `/home/nea/ensemble-src-wt-disk-cleanup-v2`, branch `feature/disk-cleanup-v2`.

**Scope rule (binds the developer):** land on `origin/latest` through the house gate (fresh reviewer + fresh tester). NO stage, bump, promote, restart, or live config change. No deletion of anything on disk. Nothing may weaken an existing fence (rule 6 below critical, one lane in flight, the class floors, manifest-before-remove, the SYSTEM lock on thresholds, every fail-closed refusal).

**Read-only research inputs (already landed):** `daemon/services/disk_watchdog/*`, `daemon/models/disk_watchdog.py`, `daemon/tools/disk_watchdog.py`, `daemon/services/system_schedules/{registry,seeder}.py`, `daemon/constants.py:326-374`, `daemon/config.py:1084-1091`, `daemon/services/settings_service.py:1107-1227`, `daemon/services/system_locked_settings.py`, `daemon/tools/notify_user.py`, `daemon/repositories/bash_spawn/models.py`, `daemon/services/boot_subprocess_sweep.py:_read_proc_cgroup`, `daemon/models/board.py`, `daemon/services/board_service.py`. Prior art: `.agents/shared/planning/disk-cleanup-fence/`, `.agents/shared/planning/disk-safety/`.

---

## 0. The Emperor's ruling (verbatim) and the trigger matrix

> "wait, isn't the 95% is the critical rate and should bypass? (any case: manual trigger, automatic trigger via timer, automatic trigger via metric event (the 95% reach)) Improve the cleanup system"
>
> "Let me summarize the rule: 1. Manual trigger (always bypass) 2. Timer every hour (24h rule applied) 3. Metric system alert/event on 95%: run right away."

Authoritative trigger matrix (implemented exactly as stated):

| Trigger | Level | Rule 6 (24 h anchor) | Backoff + min spacing | Rule 3 (one lane in flight) | Refusal reasons |
|---|---|---|---|---|---|
| **Manual** (`disk_watchdog_run_now`, ari-only) | any (below cap / cap..critical / ≥ critical) | BYPASSED (at any level, no anchor check) | BYPASSED | APPLIES (refused while a lane is in flight, named) | in-flight census; degraded config; paused queue; dry-run; unresolvable agent; no authorisation |
| **Timer** (hourly system row) | any sustained | APPLIES (unchanged) | APPLIES | APPLIES | anchor (any kind, any dispatcher); in-flight census; backoff; min spacing; degraded config; paused queue; dry-run; unresolvable agent |
| **Metric event (critical ≥ 95%)** | ≥ critical (relay ratio sustained over `critical_sustain_s`) | BYPASSED | APPLIES | APPLIES | in-flight census; backoff; min spacing; degraded config; paused queue; dry-run; unresolvable agent |
| **Cap-level evaluator trigger** (the existing tick path) | cap (sustained) | APPLIES (unchanged) | APPLIES | APPLIES | anchor (any kind, any dispatcher); in-flight census; backoff; min spacing; degraded config; paused queue; dry-run; unresolvable agent |

Two invariants that hold on EVERY dispatch (no exception): **ONE lane in flight** (the census, rule 3) and **the class fences inside the lane** (class floors in `scripts/maintenance/disk_class_budget.py` `BUDGET_TABLE`, manifest-before-remove, the registration fence, the 48 h recency floor). The manual trigger does NOT bypass these.

---

## 1. The level model

The evaluator (`daemon/services/disk_watchdog/evaluator.py`) gains a two-leg model with TWO sustain windows:

- **Cap leg** (the existing behaviour): `used_ratio >= cap_ratio` OR `avail_bytes <= caution_bytes`, sustained over `cfg.sustain_s` (default 300 s). Unchanged semantics.
- **Critical leg** (NEW): `used_ratio >= relay_ratio` (0.95), sustained over `cfg.critical_sustain_s` (default 120 s). INDEPENDENT of the cap leg — it can fire while the cap leg has not yet fired.

`ReclaimVerdict` gains three fields:

- `critical: bool` — the critical leg fired.
- `level: str` — `"none" | "cap" | "critical"` (derived: critical if `critical` else cap if `sustained` else none).
- `authorised_by: str` — `"evaluator" | "operator-override"` (the manual path's override; see §3).

The verdict's `authorised` property (`evaluator.py:82`) becomes `bool((self.sustained or self.critical) and self.token)`.

The mint happens when `sustained or critical` (the evaluator is still the sole authoriser — see §3). `relay` is redefined to mean "the critical leg fired" (its own sustain window) and drives the alert severity (`critical` → `"critical"`, otherwise `"caution"`).

**Confirmation window, stated plainly.** The critical sustain default is 120 s. With the default 60 s sampler cadence, the two-sample rule (≥ 2 contiguous breaching samples spanning ≥ `sustain_s`) needs **three contiguous samples** (at 0 s, 60 s, 120 s). A single one-minute spike never starts a lane. The setting is exposed as `limits.disk_watchdog_critical_sustain_s` (bounds 10..3600).

---

## 2. Dispatch modes

A `mode` parameter is threaded through the dispatch path. It is the SINGLE switch that picks which fences apply:

- `mode="auto"` — the cap-level evaluator trigger (the tick path, §6) and the timer path. ALL gates apply (rule 6 + backoff/min spacing + census + the non-spacing refusals).
- `mode="auto-critical"` — the metric event at ≥ 95%. Rule 6 BYPASSED; backoff/min spacing + census + the non-spacing refusals APPLY.
- `mode="timer"` — the hourly row's request (via the tool). ALL gates apply (rule 6 + backoff/min spacing + census + the non-spacing refusals) — the 24 h rule is unchanged.
- `mode="manual"` — the operator/front-door request. Rule 6 + backoff + min spacing BYPASSED; census + the non-spacing refusals APPLY.

The mode is decided in three places:

1. The daemon's tick path (`service._on_sample`) picks `mode="auto-critical"` when `verdict.critical` else `"auto"`.
2. The tool (`disk_watchdog_run_now`) resolves the mode from the `trigger` parameter AND from the requester instance's own metadata (belt and braces). The PRIMARY belt-and-braces signal is the instance row's `instance_metadata["dispatch_intent"]` (Seam A1, written at spawn time, in the same transaction as the instance row): a requester is scheduler-spawned iff `dispatch_intent["kind"] == "schedule-fire"` AND `dispatch_intent["reason"] == "scheduler-new-instance"` (the scheduler adapter stamps these via `build_intent("schedule-fire", "scheduler-new-instance", "scheduler", key, 900)` in `daemon/sources/adapters/scheduler.py`). The detection is performed SERVICE-SIDE in `run_now` (which has `manager._instance_repository` and `manager._source_repository`), not in the tool. A SECONDARY strengthening reads `dispatch_intent["key"]` (format `scheduler:<source_id>:slot:<execution_id>`), extracts `source_id`, and reads `source_configs(source_id).config["system_key"]`; only when it equals `"disk_watchdog_backstop_v1"` is the instance confirmed to be the backstop row (as opposed to another schedule). If the source_configs row cannot be read or the system_key does not match, the instance is still treated as scheduler-spawned (timer mode) — applying timer rules to any scheduled wake is never wrong, it only makes the path stricter. If the instance row cannot be read OR `dispatch_intent` is absent (pre-stamp rows read as "unknown", Seam A1 observe-only posture), detection returns False and the declared `trigger` is honoured — the honesty predicate is still enforced service-side (the timer path applies rule 6 + backoff). `trigger="timer"` OR a scheduler-spawned requester instance → `"timer"`; otherwise `"manual"`. An unknown `trigger` value → refused (fail-closed).
3. The critical human alert and the owner tap do NOT dispatch lanes; they only notify.

`FenceDecision` gains `mode: str`. `Fences.pre_dispatch(kind, *, mode="auto", live_probe=None)` (today at `fences.py:628`) becomes mode-aware (§6). `Actuator.dispatch_reclaim_lane(verdict, *, reason="", requester="", mode="auto")` (today at `actuation.py:298`) passes the mode down and calls `pre_dispatch(kind, mode=mode)` (today at `actuation.py:442`).

---

## 3. The manual path — the operator-override authorisation

**Decision.** `disk_watchdog_run_now` (ari-only, today at `tools/disk_watchdog.py:187`) dispatches at ANY level, including below the cap, when no lane is in flight. To keep the evaluator as the sole authoriser (Emperor ruling K4(a)) while satisfying the matrix, the service's `run_now` mints an **explicit operator-override verdict** when the live tick does not produce a sustained/critical breach:

- The tick runs and evaluates (today at `service.py:1156`).
- If the verdict is sustained or critical → use it (bypassing rule 6 at the fence layer per §2).
- Otherwise (`level == "none"`) → the evaluator mints an operator-override `ReclaimVerdict` with `authorised_by="operator-override"`, `level="below-cap"`, a one-shot TTL-bound token (`VERDICT_TTL_S`), `kind=KIND_DISK_CLEANUP`, `population=self.fences.population()`, and `used_ratio`/`avail_bytes` from the live sample (honest telemetry). The token is minted through a NEW evaluator method `mint_operator_override(*, used_ratio, avail_bytes, issued_at)` — the evaluator stays the sole minting authority.
- The override path is refused when: config degraded, queue paused, dry-run env, the census shows a live same-kind lane, or no target agent resolves. These are the non-spacing refusals and they are unchanged.

The override verdict authorises the actuator (`authorised` is True). It is recorded in the alert row, the commission's "Trigger context" line, and the `disk_watchdog_status` view (`verdict.authorised_by`).

**Deliberate tension (named, not hidden).** This relaxes the "no lane without a sustained breach" gate for the MANUAL path only. It does NOT weaken a fail-closed posture: the not-sustained gate is a positive authorisation requirement, not a fail-closed stance (fail-closed in this codebase means "refuse when in doubt" — census UNKNOWN, unreadable anchor, degraded config, forged/stale token, paused queue, dry-run). All of those remain unchanged and still refuse. Every automatic path (cap, timer, critical) still requires a sustained or critical breach. The matrix in §0 is the governing spec and it requires manual-at-any-level to dispatch.

---

## 4. The anti-runaway lane state (R2)

**New table.** `disk_watchdog_lane_state` (one row per population):

| Column | Type | Default | Meaning |
|---|---|---|---|
| `population` | TEXT PK | — | `host:{mount}` |
| `consecutive_noop_lanes` | INTEGER NOT NULL | 0 | Number of consecutive no-op lanes |
| `last_lane_ref` | TEXT NOT NULL | '' | The lane's `job_id` (idempotence key) |
| `last_outcome` | TEXT NOT NULL | 'unknown' | `productive` / `no-op` / `failed` / `unknown` |
| `last_reclaimed_bytes` | INTEGER NOT NULL | 0 | Bytes reclaimed by the last lane |
| `next_auto_dispatch_at` | TEXT NOT NULL | '' | Naive-UTC ISO deadline; '' = no deadline |
| `updated_at` | TEXT NOT NULL | — | Naive-UTC ISO |

**New module.** `daemon/services/disk_watchdog/lane_state.py` owns the state machine: `read_state(engine, population) -> LaneState`, `record_outcome(engine, population, lane_ref, outcome, reclaimed_bytes, *, noop_threshold_bytes, base_s, cap_s, min_spacing_s) -> LaneState`, `effective_deadline(state) -> (backoff_until_iso, min_spacing_until_iso)`, and `gate_reason(state, now) -> str | None` (the refusal text).

**State machine.** When the watchdog's own lane reaches a terminal outcome (settled in `service._check_lane_outcome`, `service.py:574`), the settle runs ONCE per lane (idempotent via `last_lane_ref == lane_ref`):

- **Productive** (`reclaimed_bytes >= noop_threshold_bytes` (default 1 GiB) AND `actions_taken` not empty/`["none"]`): `consecutive_noop_lanes = 0`; `next_auto_dispatch_at = now + min_spacing_s` (default 900 s / 15 min).
- **No-op** (reclaimed bytes below the threshold OR `actions_taken` empty/`["none"]` OR an unparseable/missing result block): `consecutive_noop_lanes += 1`; `backoff = min(base_s * 2**(n-1), cap_s)` (n=1 → 60 min, n=2 → 120, n=3 → 240, n=4 → 480, n≥5 → capped at 360 min / 6 h); `next_auto_dispatch_at = now + backoff`.
- **Failed** (terminal failure — the existing path at `service.py:700`): voids the anchor + writes the 15-min post-void backoff; ALSO counts as a no-op for the lane state (`consecutive_noop_lanes += 1`, doubling backoff) — the reclaim did not run.
- **Unknown** (a lane whose state cannot be read — the existing UNKNOWN posture): treated as no-op (fail-closed toward backoff).

**Reclaimed-bytes extraction.** `Task.result` is `{"success": True, "message_id": ..., "content": "<agent's final text>"}` (the turn's last assistant message). The settle parses `content`: first `json.loads(content)`; on failure, regex-extract the first JSON object containing `metrics.bytes_reclaimed`; on failure, regex `bytes_reclaimed["\']?\s*[:=]\s*(\d+)`; on failure, `bytes_reclaimed = None` → no-op.

**Important.** The settle applies ONLY to lanes the watchdog dispatched (the anchor row exists, written by `actuation.py:492`). Front-door lanes do not update the spacing state (their reclaimed bytes are unknown).

**Shown in `disk_watchdog_status`.** A new `spacing` block: `{consecutive_noop_lanes, last_outcome, last_reclaimed_bytes, next_auto_dispatch_at, in_backoff, backoff_remaining_s, min_spacing_remaining_s, reason}` (§12).

---

## 5. The spacing / backoff gate (R2)

`Fences.pre_dispatch` (today at `fences.py:628`) gains the lane-state read. The gate order (first refusal wins):

1. **Post-void backoff** (the existing 15-min retry backoff, unchanged) — `fences.py:596`.
2. **Anti-runaway spacing** (NEW) — read the lane state; if `now < next_auto_dispatch_at`, refuse with `"anti-runaway spacing: next automatic dispatch not before <iso> (consecutive no-op lanes: N)"`. Mode-gated: skipped when `mode in ("manual",)`; applied for `mode in ("auto", "auto-critical", "timer")`.
3. **Rule 6** (the 24 h anchor window) — `fences.py:559` (mode-gated: skipped for `mode in ("manual", "auto-critical")`).
4. **Rule 3** (the census) — `fences.py:577` (applies in all modes).

The post-void backoff (15 min) and the anti-runaway backoff (60 min, doubling) are two independent deadlines; the effective gate is `max(post_void_until, next_auto_dispatch_at)`. The manual path bypasses both.

---

## 6. Rule 6 — anchor consistency (R3)

**Population definition.** `population = host:{mount}` (e.g. `host:/`) — the fenced unit is the FILESYSTEM, one lane per mount per 24 h (`fences.py:345-352`). The census-derived anchor is attributed to THIS population because a disk-cleanup lane targets the watchdog's mount.

**The sidestep to close.** Today, `storage.latest_anchor` (`storage.py:139`) reads only the `disk_watchdog_lane_anchor` table — written only by the watchdog's own actuator (`fences.py:422`). A `kind=disk-cleanup` lane dispatched by any OTHER dispatcher (front door, another Ari, a system wake) writes NO anchor row, so the 24 h clock is sidestepped (evidence item (a)).

**The fix.** The rule-6 read (`check_lane_window`, `fences.py:355`) now consults BOTH sources and takes the NEWEST dispatched time as the effective anchor:

1. The anchor row (`storage.latest_anchor`, `storage.py:139`) — the watchdog's own lanes.
2. A **census-derived anchor** from the JOB LEDGER — the newest TERMINAL `job_queue_items` row (`admission_state IN ('done','dead')`) whose `message`'s final line carries `kind=disk-cleanup` (parsed with `extract_kind_token`, `fences.py:169`) and whose `created_at` falls inside the 24 h window. Read via a new `storage.latest_reclaim_lane_anchor(engine, population, *, kind, window_s)` (bounded, paginated, pre-filtered with `message LIKE '%kind=%'`).

The effective anchor = the newer of the two by `dispatched_at`. The refusal text names the source (`"anchor-row"` vs `"dispatch-ledger"`) and the lane ref. The `check_lane_window` view gains `anchor_source: str`.

**Kind scope (deliberate asymmetry, stated).** The census-derived anchor is KIND-FILTERED to the requested kind (R3 names `kind=disk-cleanup`). The anchor-ROW rule stays kind-agnostic (unchanged). Broadening the ledger rule to every reclaim family would change the existing kind-agnostic-window semantics for foreign families, which this commission does not authorise.

**Live lanes stay rule 3's business.** The ledger read filters to TERMINAL rows; a live same-kind lane is refused by rule 3 (`fences.py:517`) with the existing "in flight" reason.

---

## 7. The critical human alert (R4)

**New module.** `daemon/services/disk_watchdog/human_alert.py`.

**Trigger.** On every tick where the verdict is critical, the service checks the durable notice ledger (§13, table `disk_watchdog_notice`, `kind='critical_human'`); if `now - last_notified_at >= 6 h` (or there is no prior notice), it emits ONE alert and records it. The alert fires independently of the backoff (R2).

**Routing.** The alert goes through the SAME notify pipeline as `notify_user` (the destination resolution, the rate ledger, the adapter gating, the 10 s bound): `human_alert.py` resolves the user's bound chat destination and calls `daemon.tools.notify_user._notify_user_impl(manager=..., audit_repo=..., current_instance_id=<resolved chat instance>, agent_id=NOTIFY_AUTHORIZED_AGENT, message=...)`. The import is LAZY (inside the call) to keep the package import-safe and to avoid a module-level services→tools cycle. The daemon speaks the Ari voice on this lane (the same posture as the room post author `"disk-watchdog"`). Passing `current_instance_id=<resolved chat instance>` means `_notify_user_impl` resolves the same destination and charges that instance's N=1/60 s cooldown and the destination's M=6/h budget (the latter is REQUIRED by R4 "same rate ledger"); this coupling is accepted.

**Destination resolution.** The most recently active chat-typed instance (`instance_repository.list(source="chat", limit=50, order="activity")`) whose `instance_metadata["original_source"]` parses as `source_id:external_user_id` (the same parse as `notify_user._resolve_bound_chat_source`), whose source row is registered, chat-typed, enabled, and whose adapter is RUNNING. The first candidate wins. The chosen `source_id` + `target_hash` are recorded in the notice row.

**Fallback.** If no binding exists → a board card (`BoardService.create_item`, tagged `disk-critical-alert`, deduped against OPEN items carrying that tag) — "fall back to the board when no binding exists."

**Content.** Level, rate (`used_ratio` as a percentage), what the evaluator did (dispatched / refused with reason / in backoff), and one line asking for a manual run.

**6 h limit.** Durable: the `disk_watchdog_notice` row's `notified_at`. Computed in Python from the latest matching row (bounded scan, `limit=100`).

---

## 8. The hourly row honesty (R5)

**Registry change.** `daemon/services/system_schedules/registry.py` (`_disk_watchdog_backstop_member`, line 184) — the payload `message` is rewritten so the wake:

1. Runs `disk_watchdog_status`.
2. Requests `disk_watchdog_run_now` with `trigger="timer"` ONLY when the timer path can actually dispatch: no lane in flight AND no anchor blocking AND not in backoff. Otherwise it reports only.
3. At the critical level, says honestly that the metric path owns the bypass (no run-now request at critical — the metric path is already dispatching).
4. Never reaches the human's chat (the daemon-side critical alert, §7, is the human channel).

The seeder converges the existing row in place on the next boot (it updates `config` onto `expected_config()`), so the new payload lands without a manual row edit.

**New tool parameter.** `disk_watchdog_run_now` (today at `tools/disk_watchdog.py:187`) gains `trigger: str = "manual"` (closed vocabulary `{"manual","timer"}` via pydantic `Literal`). The service's `run_now` gains `trigger: str = "manual"` and resolves the effective mode (§2), including the belt-and-braces scheduler-spawned detection (§2 item 2). An unknown `trigger` → refused (typed refusal, fail-closed).

---

## 9. The owner tap (R6)

**New module.** `daemon/services/disk_watchdog/owner_tap.py`.

**Trigger.** On every evaluator verdict at or above the cap (`verdict.sustained or verdict.critical`), the owner tap runs at most once per `OWNER_SCAN_INTERVAL_S` (600 s, an internal constant) per population while the verdict stays at/above the cap.

**Scan.** First-level `/tmp` entries (`os.scandir("/tmp")`) whose total size ≥ `owner_size_floor_bytes` (default 314 572 800 = 300 MiB) and whose `st_mtime` is within the last 24 h. Directory sizes are measured with a bounded walk (budget: 2 000 entries / 5 s); a walk that exceeds the budget records the entry as "≥ floor (walk budget exhausted)" and the entry still qualifies. `st_mtime` is the portable proxy for "created" (documented; `ctime` is metadata-change time).

**Attribution — evidence only.**

- Path (a) — live holder: scan `/proc/*/cwd`, `/proc/*/root`, `/proc/*/exe`, and `/proc/*/fd/*` for paths inside the candidate; for each holding PID, read `/proc/<pid>/cgroup` via `boot_subprocess_sweep._read_proc_cgroup`; if the cgroup path contains `ensemble-exec-<tracking>.service` (the RAM-guard unit name, `linux_cgroup.build_unit_name`), extract the tracking id and resolve it to an `instance_id` through `bash_spawn_registry` (the durable spawn ledger — `tracking_id` → `instance_id`). The holder's instance_id is the owner.
- Path (b) — spawn-event command line: query `bash_spawn_registry` rows whose `command_sanitized` contains the candidate path as a substring AND whose `created_at` falls in the entry's creation window (`[entry_mtime − 24 h, entry_mtime + 60 min]`). The row's `instance_id` is the owner.

A candidate is "attributed" only when one of the two paths yields an instance_id. Otherwise it is "unattributed" and listed for the human (no guess).

**Owner liveness.** For each attributed owner, read the instance row's status: if terminal (COMPLETED / TERMINATED / ERROR / FAILED) → no notice (the entry is listed as "owner-dead"); if alive or paused-but-resumable → eligible for a notice.

**Notice.** Delivered to the owner instance via `manager.enqueue_message_job(instance_id, message, source="system:disk_watchdog_owner_tap")`. Message: `"your process created <path> (<size>, <age>); remove it when the step ends; one sandbox per runner / review in place"`.

**Rate limit.** One notice per owner per 6 h — durable table `disk_watchdog_notice` (`kind='owner_tap'`, `subject=<instance_id>`); the latest matching row's `notified_at` is the gate.

**Record.** The attribution findings (per entry: path, size, age, attributed owner or "unattributed", notice outcome) are written to the `disk_watchdog_alert` row's payload (key `owner_tap`) and to a board card (tagged `disk-owner-tap`, deduped against OPEN items).

**NEVER deletes anything.** ✓

---

## 10. The settings (R7)

Seven new managed keys, all system-locked (the lock enumerates the `limits.disk_watchdog_` prefix from `MANAGED_KEYS`, so they lock automatically once they are in the registry):

| Key | Type | Default | Bounds | Meaning |
|---|---|---|---|---|
| `limits.disk_watchdog_critical_sustain_s` | int | 120 | 10..3600 | Critical confirmation window (§1) |
| `limits.disk_watchdog_min_spacing_s` | int | 900 | 60..86400 | Minimum spacing after a productive lane (§4) |
| `limits.disk_watchdog_backoff_base_s` | int | 3600 | 60..86400 | Anti-runaway backoff base (§4) |
| `limits.disk_watchdog_backoff_cap_s` | int | 21600 | 900..86400 | Anti-runaway backoff cap (§4) |
| `limits.disk_watchdog_noop_threshold_bytes` | int | 1073741824 | ≥ 0 | No-op threshold (§4) |
| `limits.disk_watchdog_owner_notice_enabled` | bool | true | — | Owner-tap enable (§9) |
| `limits.disk_watchdog_owner_size_floor_bytes` | int | 314572800 | ≥ 0 | Owner-tap size floor (§9) |

Chain (unchanged shape, one truth): `daemon/constants.py` default → `LimitsConfig` Field in `daemon/config.py` → `MANAGED_KEYS` spec in `daemon/services/settings_service.py` → the watchdog's `KEYS` tuple + `WatchdogConfig` + `as_dict` in `daemon/services/disk_watchdog/config.py` → the registry member's `threshold_keys` in `daemon/services/system_schedules/registry.py`.

The existing six keys and their defaults are UNCHANGED (§15). The locked-settings pin moves from 6 → 13 keys and the managed-keys census from 35 → 42 (a deliberate re-pin, documented in plan.md).

---

## 11. The status surface (R2, R8)

`disk_watchdog_status` (today at `service.py:1241`) gains:

- `verdict.level` (str) and `verdict.critical` (bool) and `verdict.authorised_by` (str) — added to `_verdict_view` (`service.py:1493`).
- `spacing` (dict) — the lane-state view (§4).
- `owner_tap` (dict) — `{enabled, size_floor_bytes}`.
- `critical_notice` (dict) — `{last_notified_at, next_eligible_at}`.
- `anchors[].anchor_source` (str) — `"anchor-row"` or `"dispatch-ledger"` (§6).

The `disk_watchdog_run_now` response gains `trigger` (str) and `effective_mode` (str).

---

## 12. The file map

| File | Change |
|---|---|
| `daemon/constants.py:326-374` | Add seven new defaults (§10). |
| `daemon/config.py:1084-1091` | Add seven `LimitsConfig` fields with bounds + env vars. |
| `daemon/services/settings_service.py` (MANAGED_KEYS, ~1107) | Add seven specs. |
| `daemon/services/disk_watchdog/config.py:32-39` (`KEYS`) and `WatchdogConfig` (line 43) and `resolve_watchdog_config` (line 74) and `as_dict` (line 61) | Add the seven keys; resolve them; expose in `as_dict`. |
| `daemon/services/system_locked_settings.py` | No code change — the prefix enumeration picks them up. |
| `daemon/services/system_schedules/registry.py:184` (`_disk_watchdog_backstop_member`) | Rewrite the payload `message` (§8). Extend `threshold_keys` to all 13. |
| `daemon/models/disk_watchdog.py` | Add two tables: `DiskWatchdogLaneState` and `DiskWatchdogNotice`. |
| `daemon/migrations/versions/20261217_XXXXXX_create_disk_watchdog_lane_state.sql` (NEW) | DDL for `disk_watchdog_lane_state`. |
| `daemon/migrations/versions/20261217_XXXXXX_create_disk_watchdog_notice.sql` (NEW) | DDL for `disk_watchdog_notice`. |
| `daemon/manager.py:1307` (late-import block) | Register the two new models before `create_all`. |
| `daemon/services/disk_watchdog/evaluator.py:55` (`ReclaimVerdict`) and `evaluate` (line 135) and `_mint` (line 241) | Add `critical`, `level`, `authorised_by`; add `critical_sustain_s` to the config; compute the critical leg; add `mint_operator_override`. |
| `daemon/services/disk_watchdog/fences.py:156` (`FenceDecision`), `pre_dispatch` (line 628), `check_lane_window` (line 355), `_backoff_reason` (line 596) | Mode-aware pre_dispatch; census-derived anchor; add the spacing gate. |
| `daemon/services/disk_watchdog/storage.py` | Add `latest_reclaim_lane_anchor`, `lane_state` read/write, `notice` read/write helpers. |
| `daemon/services/disk_watchdog/lane_state.py` (NEW) | The anti-runaway state machine. |
| `daemon/services/disk_watchdog/human_alert.py` (NEW) | The critical human alert (§7). |
| `daemon/services/disk_watchdog/owner_tap.py` (NEW) | The owner tap (§9). |
| `daemon/services/disk_watchdog/service.py:375` (`_on_sample`), `follow_through` (line 1053), `run_now` (line 1156), `status` (line 1241), `_check_lane_outcome` (line 574), `_verdict_view` (line 1493) | Thread `mode` through follow_through; trigger param on run_now; status additions; settle branch in `_check_lane_outcome`. |
| `daemon/services/disk_watchdog/actuation.py:298` (`dispatch_reclaim_lane`) | Add `mode` param; pass to `pre_dispatch`. |
| `daemon/tools/disk_watchdog.py:187` (run_now tool) and `status` view (line 226) | Add `trigger` param; pass through. |
| `daemon/services/disk_watchdog/__init__.py` | Export the new modules' public entry points (if any). |
| `docs/guidelines/guideline-disk-watchdog-trigger-matrix.md` (NEW) | The trigger matrix, the critical level + confirmation, the backoff, the alert path, the owner tap. |
| `docs/runbooks/disk-watchdog.md` (NEW) | Operator runbook: trigger matrix, critical level + confirmation, backoff, alert path, owner tap. |
| `docs/guidelines/README.md` | Cross-reference the new guideline. |

---

## 13. The new tables' DDL (summary)

### `disk_watchdog_lane_state`
```sql
CREATE TABLE IF NOT EXISTS disk_watchdog_lane_state (
    population TEXT PRIMARY KEY,
    consecutive_noop_lanes INTEGER NOT NULL DEFAULT 0,
    last_lane_ref TEXT NOT NULL DEFAULT '',
    last_outcome TEXT NOT NULL DEFAULT 'unknown',
    last_reclaimed_bytes INTEGER NOT NULL DEFAULT 0,
    next_auto_dispatch_at TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
```

### `disk_watchdog_notice`
```sql
CREATE TABLE IF NOT EXISTS disk_watchdog_notice (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    population TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    path TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    notified_at TEXT NOT NULL,
    outcome TEXT NOT NULL,
    payload JSON
);
CREATE INDEX IF NOT EXISTS idx_disk_watchdog_notice_kind_population_notified
    ON disk_watchdog_notice (kind, population, notified_at);
CREATE INDEX IF NOT EXISTS idx_disk_watchdog_notice_kind_subject_notified
    ON disk_watchdog_notice (kind, subject, notified_at);
```

Both are brand-new tables → no `_ensure_postgres_columns` mirror; the late-import block in `manager.py:1307` registers them before `create_all`. SQLite gets them via the two new `.sql` files.

---

## 14. The test matrix (R8)

| Case | Trigger | Level | Lane in flight? | Anchor | Expected |
|---|---|---|---|---|---|
| M1 | manual | below cap | none | any | dispatch (mode=manual) |
| M2 | manual | below cap | one (same kind) | any | refused — "in flight" |
| M3 | manual | cap..critical | none | any | dispatch (mode=manual) |
| M4 | manual | cap..critical | one | any | refused — "in flight" |
| M5 | manual | ≥ critical | none | any | dispatch (mode=manual) |
| M6 | manual | ≥ critical | one | any | refused — "in flight" |
| T1 | timer (mode=timer) | below cap | none | none | dispatch (mode=timer) |
| T2 | timer (mode=timer) | below cap | none | fresh | refused — anchor |
| T3 | timer (mode=timer) | below cap | one | none | refused — "in flight" |
| T4 | timer (mode=timer) | cap..critical | none | none | dispatch (mode=timer) |
| T5 | timer (mode=timer) | cap..critical | none | fresh | refused — anchor |
| T6 | timer (mode=timer) | cap..critical | one | none | refused — "in flight" |
| C1 | metric (auto-critical) | ≥ critical | none | fresh | dispatch (mode=auto-critical) — bypasses rule 6 |
| C2 | metric (auto-critical) | ≥ critical | none | none | dispatch (mode=auto-critical) |
| C3 | metric (auto-critical) | ≥ critical | one | any | refused — "in flight" |
| C4 | metric (auto-critical) | single sample at ≥ critical | none | any | NO dispatch (needs critical_sustain_s) |
| A1 | cap trigger (auto) | cap (sustained) | none | none | dispatch (mode=auto) |
| A2 | cap trigger (auto) | cap (sustained) | none | fresh | refused — anchor (rule 6) |
| A3 | cap trigger (auto) | cap (sustained) | one | none | refused — "in flight" |
| B1 | backoff growth | — | — | — | doubling, cap at 6 h |
| B2 | backoff reset | — | — | — | productive lane → min spacing (15 min) |
| AC1 | anchor consistency | — | — | front-door lane | the front-door `kind=disk-cleanup` lane anchors the 24 h window |
| HA1 | human alert (mock chat) | critical (first crossing) | — | — | alert reaches the chat; ledger row written |
| HA2 | human alert (6 h limit) | critical (stays critical) | — | — | at most one alert per 6 h |
| HA3 | human alert (no binding) | critical | — | — | board card created; no chat send |
| OT1 | owner tap (holder→instance) | cap | — | — | attributed owner receives a notice |
| OT2 | owner tap (cmdline→instance) | cap | — | — | attributed owner receives a notice |
| OT3 | owner tap (unattributed) | cap | — | — | unattributed entry listed for the human; no notice |
| OT4 | owner tap (rate limit) | cap | — | — | one notice per owner per 6 h |
| PIN1 | pins | — | — | — | the six existing thresholds unchanged; every fail-closed refusal unchanged |
| PIN2 | pins | — | — | — | `test_system_locked_settings_unit.py` re-pinned: 6 → 13 locked keys, 35 → 42 managed keys |

New test files: `test_trigger_matrix.py`, `test_lane_state.py`, `test_census_anchor.py`, `test_human_alert.py`, `test_owner_tap.py`. Updated: `test_backstop.py` (the payload's honesty wording), `test_h1_backstop_boot.py`, `test_system_schedules_registry.py` (the 13-key table), `test_system_locked_settings_unit.py` (the re-pin).

---

## 15. What is NOT changed (the fence inventory)

- The six existing thresholds and their defaults (`cap_ratio` 0.90, `caution_bytes` 12 GiB, `relay_ratio` 0.95, `sample_interval_s` 60, `sustain_s` 300, `mount` "/") — UNCHANGED.
- The post-void backoff (15 min, `POST_VOID_BACKOFF_S`) — UNCHANGED.
- Rule 3 (the typed in-flight census, kind-filtered) — UNCHANGED.
- The class floors (`disk_class_budget.py` `BUDGET_TABLE`) — UNCHANGED.
- Manifest-before-remove, the registration fence, the 48 h recency floor — UNCHANGED.
- The SYSTEM lock on thresholds (the prefix enumeration) — UNCHANGED in mechanism; it picks up the seven new keys automatically.
- Every fail-closed refusal (census UNKNOWN, unreadable anchor, degraded config, forged/stale token, paused queue, dry-run, unresolvable agent) — UNCHANGED in posture.
- The evaluator's two-sample rule (cap leg, 300 s) — UNCHANGED.
- The `disk_watchdog_run_now` ari-only layer-3 gate — UNCHANGED.

---

## 16. Risks

1. **Operator-override authorisation (§3)** — the manual path can dispatch below the cap. Mitigation: ari-only gate; the override is minted by the evaluator (sole authoriser); it is recorded in the alert row + commission + status; every automatic path still requires a sustained breach; the class fences still bind the lane.
2. **Reclaimed-bytes extraction (§4)** — the PD-4a block lives inside the agent's free-text `content`, not as a structured field. Mitigation: a tolerant parser (JSON → fenced JSON → regex) plus fail-closed toward backoff on any miss; the tightening to a fenced-JSON contract is recorded as a follow-up (§17 item 1), not done in this commission.
3. **The census-derived anchor (§6)** — scanning 24 h of `job_queue_items` for `kind=` tokens. Mitigation: a DB-side `message LIKE '%kind=%'` pre-filter, pagination with a hard cap, and fail-closed (barred) if the cap is reached without exhausting the window.
4. **The daemon-side notify lane (§7)** — a services→tools import. Mitigation: the import is lazy (inside the call); the reuse guarantees "the same destination and rate ledger"; the layer-3 agent gate is satisfied by passing the Ari-voice agent id.
5. **The trigger parameter (§8)** — a self-declared `trigger` is an attestation, not a security boundary. Mitigation: belt-and-braces — a scheduler-spawned requester instance is forced to the timer mode regardless of the declared value.
7. **Front-door-dispatched `worktree-reclaim` lane (residual, out of R3's scope).** R3 names `kind=disk-cleanup` only; a front-door-dispatched `worktree-reclaim` lane still writes no anchor row and is therefore not counted by the census-derived anchor. Named, not fixed in this commission (would broaden the ledger rule to every reclaim family, which changes the existing kind-agnostic-window semantics for foreign families).

---

## 17. Resolved questions (planner rulings, 2026-12-17)

1. **PD-4a contract — implementation is the tolerant parser only.** The IMPLEMENTATION in this commission is the tolerant parser (§4) over the lane's existing result content: JSON → fenced-JSON → regex, failing closed toward backoff on any miss. NO change to `agents/maintenancer/skills-template/lane-disk-sweep.md` in this commission (scope discipline: the skill template is outside the commission's file list and would widen the review surface). The tightening — "emit the PD-4a block as a single fenced JSON object on the final non-empty line of the RESULT text" — is recorded as a FOLLOW-UP tracked by the planner. Note explicitly that the kind token lives in the COMMISSION text (final line of the job message) while the PD-4a block lives in the RESULT text (the agent's turn content): the two contracts do not collide.
2. **Backoff gating of metric-95 — keep R2 as written.** The Leader ruling is explicit: backoff + min spacing gate metric-95, the timer row, and the cap-level trigger; manual is the escape hatch; the human alert says "in backoff".
3. **Owner-scan interval — keep an internal constant.** `OWNER_SCAN_INTERVAL_S = 600` (R7 names exactly seven knobs; no eighth).
4. **Census-derived anchor scope — keep kind-filtered.** Kind-filtered to the requested kind (R3's letter). Residual added to §16 risks: a front-door-dispatched `worktree-reclaim` lane still writes no anchor row (out of R3's scope; named, not fixed).

---

## 18. Cross-references

- Prior art: `.agents/shared/planning/disk-cleanup-fence/`, `.agents/shared/planning/disk-safety/`.
- The board card that prompted this commission: `wi-21988d6a` (volume ≥ 90% since 2026-12-16 21:22Z; two 95% crossings with no lane possible).
- The Emperor's ruling: 2026-12-17 ≈ 19:00 Z (verbatim in §0).
- The house gate: fresh reviewer + fresh tester; no stage/bump/promote/restart/live-config-change.
