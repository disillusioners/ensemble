# HANDOFF — schedule metric conditions (v1)

HANDOFF_PATH = .agents/shared/planning/sonic-team/schedule-metric-conditions/HANDOFF.md
Commission: schedule metric conditions (v1) — the Emperor's reversal: ONE condition type, `metric`.
Integration branch: `feature/schedule-metric-conditions`
Release tip (tagged): `3b50688ccc51a5afcc23aeb354446ff442094232` — annotated tag `v0.32.47`
Base at plan-open: `1aa79f9f435db5f333a7c809b504d511ded2c8df`; **origin/latest moved mid-lane to `12f8ab497`** and the integration branch was rebuilt on it (see Known risks §R1).

## Files touched across modules

**slot 1 — `sched-metric-condition` (branch `sonic/sched-metric-condition`, tip `8361a1a8e`, MERGED)**
- `daemon/services/schedule_condition.py` (NEW, 436 lines) — parse/validate + `evaluate()`, detail JSON codec, freshness, hard timeout, manual-bypass detail.
- `tests/unit/services/test_schedule_condition.py` (NEW, 323 lines) — 25 nodes.

**slot 2 — `sched-metric-metrics` (branch `sonic/sched-metric-metrics`, tip `1eb0a848e`, **DROPPED — NEVER MERGED**)**
- Would have been: `daemon/services/metrics_query/wiring/w6.py` (F25, my four disk gauges), `wiring/__init__.py`, `wiring/adjudication.py`, `tests/unit/metrics/test_metrics_family_w6.py`, `tests/unit/metrics/test_metrics_family_adjudication.py`.
- **Superseded**: the parallel `host-resource-metrics-alerts` lane landed `F25 / cluster W6 / wiring/w6.py` on origin/latest `12f8ab497` first, registering the SAME FOUR metric names (`ensemble_disk_avail_bytes` / `_size_bytes` / `_used_bytes` / `_used_ratio`). Merging both would have registered duplicate metric names. The branch still exists; its commits are NOT on the release tip. The condition consumes the LANDED family by name — no metric code of our own ships.

**slot 3 — `sched-metric-gate` (branch `sonic/sched-metric-gate`, tip `3f99c7c60`, MERGED after fix rounds 1+2)**
- `daemon/sources/adapters/scheduler.py` (+417) — config parse of `condition`; `_condition_gate()` at the TOP of `_emit_scheduled_message` (immediately after `execution_id` minting, before `_resolve_deferrable_target()` / age cap / semaphore / `_execute_run`); `_write_condition_outcome`; `_condition_detail_json`; `_manual_bypass_condition_detail`; `_execute_run(..., condition_detail=None)` keyword-only.
- `daemon/sources/registry.py` (+7) — `_safe_sync_callback` `triggered` branch forwards the detail.
- `daemon/repositories/source/models.py` (+21) — `ExecutionStatus.SKIPPED_BY_CONDITION`, `CONDITION_ERROR` (+ the comment block stating why the FIRE outcome mints no new status).
- `daemon/repositories/source/repository.py` (+163) — `record_condition_outcome()`; `record_execution_start(..., detail=)`; the narrow `_preserve_condition_detail` rule applied to `record_execution_complete`, `upsert_execution_dispatched`, `record_execution_never_started`, `record_execution_failed_to_dispatch` and `record_execution_terminal_by_job` (SQL CASE).
- `tests/unit/sources/test_scheduler_condition_gate.py` (NEW, 728 lines) — 18 nodes.
- `tests/unit/services/test_execution_receipt_pins.py` (+52) — closed-vocabulary pin + terminal-preservation pin.

**slot 4 — `sched-metric-rest` (branch `sonic/sched-metric-rest`, tip `85e8527469`, MERGED)**
- `daemon/models/schedule.py` (+16) — `ScheduleCreate.condition`, `ScheduleDetailRestResponse.condition`.
- `daemon/services/scheduling_service.py` (+48) — `ScheduleCreatePayload.condition`, `_build_config_json` (omits the key when None), `ScheduleDetail.condition`, `_validate_condition_shape`.
- `daemon/routers/schedules.py` (+76) — `_schedule_create_to_payload`, GET detail echo, POST/PUT `condition_*` → HTTP 400 with the code, PUT merge-preserve.
- `tests/unit/routers/test_schedules_condition_rest.py` (NEW, 758 lines) — 18 nodes.

**slot 5 — `sched-metric-packs` (branch `sonic/sched-metric-packs`, tip `8174ed4db`, MERGED after fix round)**
- `tests/packs/schedule_metric_conditions_acceptance.sh` (NEW, 121 lines, 100755) — 4-file pack, loud SKIP for absent paths.
- `.agents/tester/PACKS.md` (+14) — one row.
- `docs/runbooks/schedule-metric-conditions.md` (NEW, 203 lines) — operator runbook (reattributed to the landed F25 family).

**integration-level (mine, docs/version only)**
- `daemon/__init__.py`, `pyproject.toml`, `tests/test_api.py`, `uv.lock` — version bump 0.32.46 → **0.32.47** (via `scripts/bump_version.py patch`, not hand-edited).
- `.agents/shared/planning/sonic-team/schedule-metric-conditions/HANDOFF.md` (this file).

## What changed

1. **A scheduler source_config may carry an OPTIONAL `condition` block** (v1 = exactly one type, `metric`). No `condition` key ⇒ today's behaviour, byte-for-byte (proved by test + by the live row firing unchanged for two hourly ticks after conversion).
2. **Evaluation sits in the fire path before any side effect**: first statement of `_emit_scheduled_message` after the execution id is minted. A false predicate creates **no instance, no message_queue row, no Task, no turn** — only ONE terminal `schedule_executions` row.
3. **One arithmetic comparison, in-process.** No LLM, no shell, no subprocess, no network, no HTTP. Metrics are resolved from `daemon.checkpoint_metrics` by name with a freshness bound (default 60 s) and a hard timeout (default 3 s, ceiling 30 s); a stale/missing value is UNKNOWN, decided by `on_no_data` (default open = fire + loud detail).
4. **Three distinct, operator-answerable outcomes**: `skipped_by_condition` (predicate false), `condition_error` (could not evaluate — unknown metric, provider raise, timeout, malformed condition), and the FIRE outcome which **keeps today's status vocabulary** (`triggered` → `dispatched` → `executed`) and carries the condition detail on `error_message` as bounded JSON prefixed `{"condition":` with `decision: "fired"`. `condition_error` rows carry `resolution: fired|skipped`.
5. **Manual trigger bypasses the condition** (an operator asking now) and records `condition_bypassed: manual` in the detail.
6. **REST surface**: POST accepts `condition`, GET detail echoes it, PUT can add/update it, a PUT that omits it preserves the stored one, `condition: null` removes it; shape errors → HTTP 400 with the `condition_*` code. Metric EXISTENCE is not checked at write time (a typo surfaces as `condition_error` at fire time, never as a silent skip).
7. **The worked example converted on the live row** (see Known risks §R6 for the arithmetic decision): `disk-threshold-maintenance-90` now carries `{type: metric, metric: ensemble_disk_avail_bytes, op: lt, threshold: 11958000000, on_no_data: open}`. It is INERT until the release is promoted: the live v0.32.42 parser ignores unknown config keys (verified in the tag source AND empirically — two hourly fires after the conversion, 0 `skipped_by_condition`/`condition_error` rows).
8. **The metric provider ships in the landed F25 host-resource family** (`ensemble_disk_avail_bytes` = `f_bavail * f_frsize`; `_size_bytes`; `_used_bytes` = `(f_blocks − f_bfree) * f_frsize`; `_used_ratio` = used/size), probed from the daemon data dir (`_data_dir()`) once per sampler tick, MISSING ≠ ZERO.

## What is UNTESTED

- **The manager-ful dispatch path end-to-end.** The gate tests run a manager-less harness (`_execute_immediate` + `on_message`). The detail-preservation on the manager-ful terminal row (`record_execution_terminal_by_job`) is pinned at the REPOSITORY level, not through a live manager/job queue.
- **The deferred leg's condition detail.** In `reuse_instance` mode a busy caller defers (`_defer_delivery`) BEFORE `_execute_run`, so the condition detail is NOT attached to a `deferred` row. The converted live row is `new_instance` and never takes that branch; a future `reuse_instance` row with a condition would have an answer-less `deferred` row. Untested and unattached by construction.
- **A real daemon restart with this code.** Nobody has run v0.32.47 against the live DB; promote is the ceremony lane's call. The gate's live behaviour on 47 armed schedules is unproven beyond the scratch harness.
- **Cross-fire concurrency.** The detail is threaded as a parameter (no shared attribute), but two simultaneous fires on one adapter were not exercised.
- **`no_data` against a REAL never-published metric inside a live process** — the no_data legs use an injected reader and a monkeypatched publish age.
- **Freshness ageing end-to-end** — the sampler's 10 s cadence / publisher's 15 s cadence were verified by reading, not by watching a gauge age out in the live process.
- **The REST surface against the real app with auth ON** — the router tests run with `ENSEMBLE_AUTH_ENABLED=false` (the auth-enabled legs hang on the live discovery URL in this environment; that is also the pre-existing red family).
- **The runbook's psql snippets** — verified syntactically against the real column set, never executed.
- **The F25 family under a failing statvfs in a live sampler tick** — the host-resource adapter's failure path is that lane's unit surface, not ours.
- **`tests/unit/services` as a directory** — it times out in this environment (pre-existing; not this lane's surface).

## Known risks

- **R1 — origin/latest moved mid-lane; my slot 2 died of it.** `F25` and `wiring/w6.py` were claimed at plan-open (family list verified free by grepping `family="F2[0-9]"`), then the `host-resource-metrics-alerts` lane pushed F25 + `w6.py` + the same four metric names to origin/latest. Two same-named metrics would have been a real registry defect, so **slot 2 is dropped unmerged**. The condition survives because it resolves by name. Cost: my adjudication arithmetic work is discarded; the cost did NOT reach the release tip.
- **R2 — my own split error.** I gave `tests/packs/schedule_metric_conditions_acceptance.sh` and the `PACKS.md` row to BOTH slot 3 and slot 5. Both branches carried different versions; I resolved by re-briefing the gate owner to drop its duplicate (fix round 2) so the acceptance surface has ONE owner. No hand-resolution of anyone's source was performed.
- **R3 — the fire outcome mints no `fired` status (deliberate).** `triggered` is keyed by four call sites (`get_running_executions`, `_RECEIPT_OPEN_STATES`, `stale_dispatched`, `_REDRIVABLE_RECEIPT_STATES`); a new start status would blind the supervisor. The commission's "fired" lives in the detail (`decision: "fired"`). **If the Emperor wants the literal status, that is a follow-up, not a silent difference.**
- **R4 — `sustained_for_s` is REFUSED, not ignored** (`condition_sustained_unsupported`). Its semantics (sustained before fire vs before skip) are undefined; a loud refusal is safer than an ambiguous gate.
- **R5 — the freshness/no-data coupling.** If the sampler thread dies, every metric ages out → `no_data` → `on_no_data: open` fires (loud in the ledger). For the disk alarm that is the safe direction, but a `closed` schedule would go permanently silent. Operator choice, documented in the runbook.
- **R6 — the unit discrepancy is UNSMOOTHED.** The Emperor's literal `11958000000` B = **11.137 GiB**; the skill's caution line `11.958 GiB` = **12,839,804,731 B**. The literal fires ~0.82 GiB EARLIER (safe direction). The literal is what is converted. The Emperor decides.
- **R7 — the runbook's metric attribution changed once.** It first documented my dropped module's `ENSEMBLE_DISK_METRIC_PATH` and `used = size − avail`; it now documents the landed F25 family (`_data_dir()`, `used = (f_blocks − f_bfree) × f_frsize`). `grep -c ENSEMBLE_DISK_METRIC_PATH` on the runbook prints 0. `used_bytes` therefore INCLUDES root-reserved blocks; the condition uses `avail`, which is the unprivileged figure.
- **R8 — the probe volume is the daemon data dir.** If the data dir ever moves off `/dev/sda1`, the condition silently measures a different volume. It currently resolves inside `/home/nea/agents-ensemble/data` = the same 230 GiB volume.
- **R9 — one live DB write was made** (the conversion), backed up and rollback-documented in §R6/How to verify. No other live DB write, no adapter restart, no second daemon.
- **R10 — the tag precedes this HANDOFF commit.** `v0.32.47` = `3b50688cc` (the tested tip). The handoff lands one docs-only commit later on `latest`; the stage's tip-identity guard therefore ran against the tagged tip BEFORE this commit moved the branch.
- **R11 — disk headroom moved a lot during the lane** (avail 97.3 GB at plan-open → 88.0 GB at proof time), driven by other lanes' scratch. Unrelated to this lane, but the disk alarm is live and its threshold is the literal above.

## How to verify

```bash
WT=/home/nea/ensemble-src-wt-sched-metric   # or any checkout of latest @ v0.32.47

# 1. the four feature suites on the merged tree (77 nodes)
cd $WT && env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES \
  ENSEMBLE_SELF_ENV=dev ENSEMBLE_AUTH_ENABLED=false ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONPATH="$PWD" \
  timeout 600 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/test_schedule_condition.py tests/unit/sources/test_scheduler_condition_gate.py \
  tests/unit/routers/test_schedules_condition_rest.py tests/unit/metrics/test_metrics_family_w6.py \
  -q -p no:cacheprovider --timeout=120

# 2. the registered pack (same four files, fences built in)
cd $WT && timeout 600 bash tests/packs/schedule_metric_conditions_acceptance.sh   # RESULT: PASS (4 ran, 0 SKIP)

# 3. the scheduler surface did not regress (203+ nodes)
cd $WT && env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES \
  ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONPATH="$PWD" \
  timeout 600 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/test_scheduler_adapter.py tests/unit/sources \
  tests/unit/services/test_execution_receipt_pins.py -q -p no:cacheprovider --timeout=120

# 4. the ledger, from the DB alone ("why did this not fire?")
PGOPTIONS='-c default_transaction_read_only=on' psql -h "$POSTGRES_HOST" -U "$POSTGRES_USER" -d ensemble_prod -At -F'|' -c \
  "select triggered_at, status, coalesce(instance_id,'NULL'), coalesce(error_message,'-') from schedule_executions \
   where schedule_id='4c3a8c87-5758-4ec8-aa2b-403385ca67a6' order by triggered_at desc limit 6;"

# 5. rollback the converted row (removes ONLY the added key)
#    UPDATE source_configs SET config = config - 'condition'
#    WHERE source_id='4c3a8c87-5758-4ec8-aa2b-403385ca67a6';
#    backup: /tmp/sched-cond-conversion-backup-20261210T110450Z.json
```

Live proof (re-run against the release tip, real F25 adapter, real `os.statvfs`, scratch SQLite store):
`avail = 88,031,059,968 B`, `size = 246,918,062,080 B`, `used_ratio = 0.64341`, publish age `0.0 s`.
- threshold `11958000000` → **skip**: 0 turns, 1 row `skipped_by_condition`, **0 instances / 0 message_queue / 0 tasks**, detail `{"observed":88031059968.0,"decision":"skipped","reason":"comparison_false","resolution":"skipped"}`.
- threshold `avail + 1` → **fire**: 1 turn, row `completed` carrying `{"decision":"fired","reason":"comparison_true","resolution":"fired"}` (detail survived terminal closure).
- no-condition control → today's path, no detail.

## Bash-raises used

none. Every command stayed inside the default ≤600 s cap; the PyInstaller build ran as a BACKGROUND process (`proc`), never as a blocking bash call. No `ENSEMBLE_UPGRADE_LIVE=1`-style raise was consumed from the leader; the stage used the documented live-lane override flag of the stage script itself (the script refuses `live` without it — that refusal was hit once and answered, not silenced).

## Complexity self-assessment

**medium** (assessed at plan-open after explore + plan, before dispatch; the band did not change). Basis: breadth-large but fully design-prescribed — one new pure module, one fire-path gate, one ledger writer family, one REST surface, one pack/doc set, five disjoint file partitions, each fitting one coder turn. NOT high: no architectural decision was left open, the file map was verified on origin/latest before splitting, and every risky seam carried a prescribed test (skip-without-instance, timeout, no-command, backward-compat).
Qualifier stated honestly: **two events pushed this toward the top of the band** — (a) origin/latest moved mid-lane and my slot 2 was superseded (a full branch rebuild on a new base), and (b) my own split error created a duplicate pack file that required an extra fix round. Neither was a design defect; both cost wall-clock. Had the commission asked me to design the condition language or the ledger storage myself, this would have been HIGH.
