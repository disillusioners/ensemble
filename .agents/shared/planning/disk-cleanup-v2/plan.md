# disk-cleanup-v2 — PLAN

**Companion to design.md (same directory).** Ordered work items for the developer. Each item states: what, where, acceptance. The developer implements from these two documents; a fresh reviewer holds the implementation against them.

**FENCES (repeat verbatim — bind the developer):**
- Land on `origin/latest` through the house gate (fresh reviewer + fresh tester). NO stage, bump, promote, restart, or live config change.
- Do not weaken any existing fence: rule 6 below critical, one lane in flight, the class floors (`disk_class_budget.py` `BUDGET_TABLE`), manifest-before-remove, the SYSTEM lock on thresholds, every fail-closed refusal.
- One worktree (`/home/nea/ensemble-src-wt-disk-cleanup-v2`); no `/tmp` copies; scoped tests only.
- Host free space ≈ 94% used (15.95 GiB free): stop and report if free space falls below 12 GiB. Nothing in this commission may delete anything on disk.
- The developer runs ONLY the scoped test commands listed in W16 (never the whole suite; whole-tree runs are the tester's proc_run -n 4 leg); the planner/worker ran none.
- Do not run git commit/push. Do not write to `/tmp`.

**Definition of done:** all work items below complete; `python3 -m pytest tests/unit/services/disk_watchdog -q` green; the re-pinned tests green; the reviewer's gate ledger complete.

---

## W1 — Settings knobs (constants + config + MANAGED_KEYS)

**What.** Add the seven new knobs (design §10) through the full chain.

**Where.**
- `daemon/constants.py` — add seven constants (`DISK_WATCHDOG_CRITICAL_SUSTAIN_S = 120`, `DISK_WATCHDOG_MIN_SPACING_S = 900`, `DISK_WATCHDOG_BACKOFF_BASE_S = 3600`, `DISK_WATCHDOG_BACKOFF_CAP_S = 21600`, `DISK_WATCHDOG_NOOP_THRESHOLD_BYTES = 1073741824`, `DISK_WATCHDOG_OWNER_NOTICE_ENABLED = True`, `DISK_WATCHDOG_OWNER_SIZE_FLOOR_BYTES = 314572800`) with the same comment style as the existing six (docstring stating bounds + units).
- `daemon/config.py` — add seven `LimitsConfig` fields with bounds and env vars (`LIMITS_DISK_WATCHDOG_CRITICAL_SUSTAIN_S`, etc.).
- `daemon/services/settings_service.py` — add seven `ManagedKeySpec` entries in the disk-watchdog block (value types: int/int/int/int/int/bool/int), mirroring the field bounds.

**Acceptance.** `len(MANAGED_KEYS)` == 42. The seven keys resolve through `settings_service.resolve`. No agent write path can mutate them (the prefix enumeration locks them).

---

## W2 — New tables + migrations

**What.** Add `DiskWatchdogLaneState` and `DiskWatchdogNotice` SQLModels and their SQLite DDL.

**Where.**
- `daemon/models/disk_watchdog.py` — append the two classes (per the DDL in design §13), following the existing style (Text columns, naive-UTC ISO, `__table_args__` with index names byte-identical to the migration).
- `daemon/migrations/versions/20261217_120000_create_disk_watchdog_lane_state.sql` (NEW) — `CREATE TABLE IF NOT EXISTS disk_watchdog_lane_state (...)` + `CREATE INDEX IF NOT EXISTS ...`.
- `daemon/migrations/versions/20261217_120100_create_disk_watchdog_notice.sql` (NEW) — `CREATE TABLE IF NOT EXISTS disk_watchdog_notice (...)` + the two indexes.

**Acceptance.** `SQLModel.metadata.tables` contains both tables after import. The migration runner applies both on a fresh SQLite DB. The index names match the models byte-for-byte.

---

## W3 — Manager registration

**What.** Register the two new models before `create_all`.

**Where.** `daemon/manager.py:1307` (the late-import block) — add `DiskWatchdogLaneState` and `DiskWatchdogNotice` to the `from .models.disk_watchdog import (...)` block.

**Acceptance.** A daemon boot creates both tables on PG (via `create_all`) and SQLite (via the runner).

---

## W4 — The anti-runaway lane state module

**What.** Implement `daemon/services/disk_watchdog/lane_state.py` with `read_state`, `record_outcome`, `effective_deadline`, `gate_reason` (design §4, §5). Define a `LaneState` dataclass.

**Where.** New file `daemon/services/disk_watchdog/lane_state.py`. Add storage helpers `storage.read_lane_state`, `storage.write_lane_state` in `daemon/services/disk_watchdog/storage.py`.

**Acceptance.** Unit tests in `tests/unit/services/disk_watchdog/test_lane_state.py` cover: productive outcome → min spacing; no-op outcome → doubling (1×, 2×, 3×, 4×, cap); failed outcome → void + doubling; idempotence via `last_lane_ref`; `gate_reason` returns `None` when the deadline has passed.

---

## W5 — Evaluator two-leg model

**What.** Add the critical leg, `level`, `authorised_by`, and `mint_operator_override`.

**Where.** `daemon/services/disk_watchdog/evaluator.py`:
- `ReclaimVerdict` (line 55): add `critical: bool = False`, `level: str = "none"`, `authorised_by: str = "evaluator"`.
- `authorised` property (line 82): `bool((self.sustained or self.critical) and self.token)`.
- `Evaluator.__init__` (line 91): accept `critical_sustain_s` via config (add it to `WatchdogConfig` first, W1).
- `evaluate` (line 135): compute the critical leg (`_two_sample(samples, lambda s: s.used_ratio >= cfg.relay_ratio, sustain_s=cfg.critical_sustain_s)`); set `critical`, `level`, `relay` (redefined to the critical leg). Mint on `sustained or critical`.
- Add `mint_operator_override(*, used_ratio, avail_bytes, issued_at) -> ReclaimVerdict` (a new mint method on `Evaluator`).
- `WatchdogConfig` (`config.py`, line 43): add `critical_sustain_s: int` (default 120) and `as_dict` entry.

**Acceptance.** `test_evaluator.py` still green (the `test_relay_escalates_never_bypasses` assertions still pass). New tests: critical fires independently of the cap leg; a single sample at ≥ critical does NOT fire; `authorised` is True for a critical verdict.

---

## W6 — Config module wiring

**What.** Thread the new keys through `daemon/services/disk_watchdog/config.py`.

**Where.** `KEYS` tuple (line 32), `WatchdogConfig` (line 43), `resolve_watchdog_config` (line 74), `as_dict` (line 61).

**Acceptance.** `WatchdogConfig` resolves all 13 keys; `as_dict` exposes them; `config_valid` ordering check (`cap_ratio < relay_ratio`) unchanged.

---

## W7 — Storage helpers

**What.** Add the new DB reads/writes.

**Where.** `daemon/services/disk_watchdog/storage.py`:
- `latest_reclaim_lane_anchor(engine, population, *, kind, window_s, limit=500)` — the bounded, paginated, pre-filtered ledger read (§6).
- `read_lane_state(engine, population)`, `write_lane_state(engine, row)`.
- `insert_notice(engine, row)`, `latest_notice(engine, *, kind, population="", subject="")`.

**Acceptance.** Each helper is covered by the new test files (census anchor, lane state, human alert, owner tap).

---

## W8 — Fences (mode-aware + census-derived anchor + spacing gate)

**What.** Make `pre_dispatch` mode-aware, add the census-derived anchor to `check_lane_window`, and add the spacing gate.

**Where.** `daemon/services/disk_watchdog/fences.py`:
- `FenceDecision` (line 156): add `mode: str = "auto"`.
- `check_lane_window` (line 355): consult both the anchor row and `storage.latest_reclaim_lane_anchor`; take the NEWEST `dispatched_at`; add `anchor_source` to the returned view.
- `_rule6_reason` (line 552): mode-gated (skip for `mode in ("manual", "auto-critical")`).
- `_backoff_reason` (line 596): keep the post-void backoff.
- Add `_spacing_reason` (NEW): read the lane state; mode-gated (skip for `mode == "manual"`); applied for `mode in ("auto", "auto-critical", "timer")`.
- `pre_dispatch` (line 628): signature `pre_dispatch(kind, *, mode="auto", live_probe=None)`; order: post-void backoff → spacing → rule 6 → rule 3.

**Acceptance.** The trigger matrix cases T1–T6, C1–C4, A1–A3 pass. `test_fences.py` still green.

---

## W9 — Actuator + service (mode threading, settle, triggers)

**What.** Thread `mode` through the dispatch path; add the settle branch; add the critical alert trigger; add the owner tap trigger; add the `trigger` param to `run_now`.

**Where.**
- `daemon/services/disk_watchdog/actuation.py:298` (`dispatch_reclaim_lane`): add `mode="auto"` param; pass to `pre_dispatch` (line 442).
- `daemon/services/disk_watchdog/service.py:1053` (`follow_through`): add `mode="auto"` param; pass to `actuator.dispatch_reclaim_lane(..., mode=mode)` (line 1109).
- `service.py:1156` (`run_now`): add `trigger="manual"` param; resolve the effective mode (§2); mint the operator-override verdict when `level == "none"`; pass `mode` to `follow_through`.
- `service.py:375` (`_on_sample`): `follow_through(verdict, reason=..., mode="auto-critical" if verdict.critical else "auto")`.
- `service.py:574` (`_check_lane_outcome`): add the settle branch for completed lanes (read `Task.result`, parse the PD-4a block, call `lane_state.record_outcome`); keep the existing void+post-void-backoff branch for failed lanes (and record a no-op).
- `service.py:1241` (`status`): add `spacing`, `owner_tap`, `critical_notice`, and `verdict.level`/`critical`/`authorised_by` (via `_verdict_view`, line 1493).
- `service.py:986` (`_on_tick_health`): invoke the human alert (§7) and the owner tap (§9) when the verdict is critical/at-or-above-cap.

**Acceptance.** `test_service_cycle.py` still green; `test_run_now.py` updated for the `trigger` param; the settle branch is idempotent.

---

## W10 — Tools (trigger param + status fields)

**What.** Add the `trigger` parameter to `disk_watchdog_run_now` and surface the new status fields.

**Where.** `daemon/tools/disk_watchdog.py:107` (input model) + `disk_watchdog_run_now` (line 187): add `trigger` field with `Literal["manual","timer"]` (default "manual"); pass through to `svc.run_now(..., trigger=trigger)`. The status tool (line 226) needs no change (it returns the service's dict).

**Acceptance.** The tool refuses an unknown `trigger` at the schema layer. The response carries `trigger` and `effective_mode`.

---

## W11 — New modules: human alert + owner tap

**What.** Implement R4 and R6.

**Where.**
- `daemon/services/disk_watchdog/human_alert.py` (NEW): `resolve_user_chat_binding(manager)`, `emit_critical_alert(service, verdict, mode_result)`. Uses the lazy import of `daemon.tools.notify_user`.
- `daemon/services/disk_watchdog/owner_tap.py` (NEW): `scan_tmp_entries(floor_bytes)`, `attribute(path, engine, manager)`, `run_owner_tap(service, verdict)`. Uses `os.scandir`, `/proc` file reads, `boot_subprocess_sweep._read_proc_cgroup`, `bash_spawn` repository, and `manager.enqueue_message_job`.

**Acceptance.** `test_human_alert.py` and `test_owner_tap.py` pass (mock chat, 6 h limit, no-binding fallback; holder→instance, cmdline→instance, unattributed, rate limit). Neither module contains any of the K4(a) forbidden tokens in CODE (the static pin test).

---

## W12 — Registry payload honesty (R5)

**What.** Rewrite the hourly row's payload message.

**Where.** `daemon/services/system_schedules/registry.py:184` (`_disk_watchdog_backstop_member`): rewrite `payload["message"]` per §8; extend `threshold_keys` to all 13 keys.

**Acceptance.** `test_system_schedules_registry.py` updated: the 13-key table, the honesty wording ("reports only", "metric path owns the bypass"). The seeder converges the existing row on the next boot.

---

## W13 — The re-pinned tests

**What.** Re-pin the two counts that the seven new keys change.

**Where.**
- `tests/unit/services/test_system_locked_settings_unit.py`: `LOCKED` set → 13 keys; `test_managed_keys_census_stays_thirty_five` → `test_managed_keys_census_stays_forty_two` (assert 42); update the docstring ("six" → "thirteen", "thirty-five" → "forty-two").
- `tests/unit/services/test_system_schedules_registry.py`: `test_the_default_thresholds_table_is_the_six_managed_keys` → the 13-key table; rename to `..._the_thirteen_managed_keys`.

**Acceptance.** Both tests pass with the new pins.

---

## W14 — The new test files (R8)

**What.** Implement the test matrix.

**Where.** New files under `tests/unit/services/disk_watchdog/`:
- `test_trigger_matrix.py` — M1–M6, T1–T6, C1–C4, A1–A3.
- `test_lane_state.py` — B1, B2.
- `test_census_anchor.py` — AC1.
- `test_human_alert.py` — HA1–HA3.
- `test_owner_tap.py` — OT1–OT4.

**Acceptance.** All new tests pass; the existing `test_*.py` files in the directory still pass.

---

## W15 — Documentation (R9)

**What.** Create the guideline + runbook and cross-reference.

**Where.**
- `docs/guidelines/guideline-disk-watchdog-trigger-matrix.md` (NEW) — following `TEMPLATE.md`, one entry per rule, each naming (a) the wrong move, (b) the silent consequence, (c) the signal.
- `docs/runbooks/disk-watchdog.md` (NEW) — trigger matrix, critical level + confirmation, backoff, alert path, owner tap.
- `docs/guidelines/README.md` — add a cross-reference to the new guideline.

**Acceptance.** Both files exist and follow the template structure. The guideline's §4 names the stone-rule gotchas.

---

## W16 — Final verification (scoped)

Run these (scoped only, never the whole suite):
1. `python3 -m pytest tests/unit/services/disk_watchdog -q`
2. `python3 -m pytest tests/unit/services/test_system_locked_settings_unit.py -q`
3. `python3 -m pytest tests/unit/services/test_system_schedules_registry.py -q`
4. `python3 -m pytest tests/unit/services/disk_watchdog/test_k4a_static_pins.py -q`
5. A grep for the forbidden tokens in the two new modules' CODE (the static pin test already does this — item 4 covers it).

Report the pass counts and any residual failures to the dispatcher.

---

## Hand-off notes for the reviewer

- The reviewer holds the implementation against `design.md` (every requirement R1–R9 must land as a concrete decision) and this plan.
- The reviewer must verify: the seven new knobs are system-locked (prefix enumeration); the two new tables exist; the trigger matrix cases M1–M6/T1–T6/C1–C4/A1–A3 pass; the backoff growth (doubling, cap) and reset pass; the anchor consistency with a front-door-dispatched lane passes; the alert routing with a mock chat + the 6 h limit + the no-binding fallback pass; the owner-attribution fixtures + the notice rate limit pass; the six existing thresholds and every fail-closed refusal are unchanged (PIN1).
- The reviewer must NOT approve a change that: weakens rule 6 below critical, weakens the one-lane-in-flight check, weakens the class floors, deletes anything on disk, or grants TrueAuto unilaterally.
- The developer must NOT run git commit/push, must NOT stage/bump/promote, and must NOT change live config.
