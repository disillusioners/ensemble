# Schedule Metric Conditions — Operator Runbook

Operator-facing reference for the OPTIONAL `condition` block on a scheduler
source_config: what it can express, where it evaluates, what the ledger
records, and how to answer "why did this schedule not fire?" from the ledger
alone.

**Effectiveness.** The converted configuration takes effect only after the
release carrying it is PROMOTED — the live daemon (v0.32.42) ignores unknown
keys inside the scheduler `config` JSON, so live firing is unchanged until
the promotion lands. **Scope guard.** v1 supports EXACTLY ONE condition type:
`metric`. There is no shell condition, and there never will be under this
feature — see [Refusals](#refusals-v1) and
[What this does NOT do](#what-this-does-not-do).

---

## The condition shape

A scheduler source_config's `config` JSON may carry an OPTIONAL `condition`
block alongside the existing keys (`schedule` / `interval_seconds` / `run_at`,
`agent`, `message`, `chain`). No `condition` key ⇒ exactly today's behaviour,
byte-for-byte. Example (the full shape — every field is shown here):

```json
{"type": "metric", "metric": "ensemble_disk_avail_bytes", "op": "lt", "threshold": 11958000000, "on_no_data": "open"}
```

| Field | Values | Meaning |
|---|---|---|
| `type` | `metric` (ONLY) | The v1 condition language has exactly one type. Anything else is refused (see below). |
| `metric` | a REGISTERED metric name | Must match a published metric (F25 registry below). Existence is NOT checked at write time — a typo surfaces at fire time. |
| `op` | `lt` \| `lte` \| `gt` \| `gte` \| `eq` | Comparison of the observed value against `threshold`. |
| `threshold` | number | The comparison bound. |
| `on_no_data` | `open` \| `closed` (default `open`) | What to do when the metric's value is stale or missing: `open` = fire anyway (with a loud detail); `closed` = skip. |

A stale or missing value is **UNKNOWN — never a reading**. `on_no_data`
decides. A metric-NAME typo is a `condition_error`, never a silent skip.

## Where evaluation sits

Evaluation happens in the **scheduler fire path, BEFORE any instance,
message, Task, or turn is created** — **in-process** (no HTTP call, no LLM
call, no subprocess), **hard-timeout-bounded** (default **3 s**, ceiling
**30 s**), once per fire attempt, immediately before the fire decision. A
condition that cannot be evaluated inside the bound is a `condition_error`
(a ledger row), not a hang and not a silent pass-through.

**Freshness.** The metric must have published within a freshness bound —
default **60 s**, overridable with env `ENSEMBLE_SCHEDULE_CONDITION_FRESHNESS_S`.
A value older than the bound, or absent entirely, is UNKNOWN (see
`on_no_data`). A failed `statvfs` publishes NOTHING, so the previous value
ages out rather than looking fresh.

## Refusals (v1)

These are refused **at validation with a loud code** and are **NEVER
executed**:

| Forbidden content | Refusal code |
|---|---|
| `type: command`, an `argv` key, or a `shell_command` key | `condition_command_forbidden` |
| `sustained_for_s` (any placement) | `condition_sustained_unsupported` |

`condition_sustained_unsupported` is a refusal, not a silent ignore — a
config carrying it never passes validation, so it can never "sort of work".

## Manual trigger bypass

`POST /schedules/{schedule_id}/trigger` **BYPASSES the condition entirely**
and records `condition_bypassed: manual` in the execution detail. A manual
trigger is an operator override, not an evaluation: it fires regardless of
the metric's current value.

## REST surface

| Endpoint | Condition behaviour |
|---|---|
| `POST /schedules` | Accepts `condition` in the body. Shape errors → **HTTP 400** with the `condition_*` code. |
| `GET /schedules/{id}` | Echoes the stored `condition` verbatim. |
| `PUT /schedules/{id}` | Can add or update `condition`. A PUT that **omits** it preserves the stored one; `condition: null` **removes** it. Shape errors → HTTP 400 with the `condition_*` code. |
| `GET /schedules/{id}/executions` | The API view of the ledger rows below. |

Metric existence is NOT checked at write time: a typo'd metric name is
accepted and surfaces later as a `condition_error` at fire time.

## The ledger: three outcomes

`schedule_executions` carries ONE terminal row per non-fire, and today's
status vocabulary for fires. Read-only, always — every snippet wraps psql
with a read-only transaction guard; the DSN comes from your environment and a
password is never inlined.

**1. `skipped_by_condition`** — the predicate evaluated FALSE. No instance,
no turn. The row's `error_message` carries the bounded condition detail.

```bash
PGOPTIONS='-c default_transaction_read_only=on' psql "$ENSEMBLE_PG_DSN" -c \
  "SELECT execution_id, triggered_at, error_message
     FROM schedule_executions
    WHERE schedule_id = '<schedule-id>'
      AND status = 'skipped_by_condition'
    ORDER BY triggered_at DESC LIMIT 10;"
```

**2. `condition_error`** — the condition could NOT be evaluated: unknown
metric name, provider raised, evaluation timed out, malformed condition, or
stale-under-a-closed-policy. These rows carry `resolution: fired|skipped` in
the detail, so a reader can tell whether an instance was created anyway.

```bash
PGOPTIONS='-c default_transaction_read_only=on' psql "$ENSEMBLE_PG_DSN" -c \
  "SELECT execution_id, triggered_at,
          error_message::jsonb->'condition'->>'reason'    AS reason,
          error_message::jsonb->'condition'->>'resolution' AS resolution
     FROM schedule_executions
    WHERE schedule_id = '<schedule-id>'
      AND status = 'condition_error'
    ORDER BY triggered_at DESC LIMIT 10;"
```

**3. A fire** — today's status vocabulary is unchanged
(`triggered` → `dispatched` / `executed` / …). When a condition was attached,
its detail rides the row's `error_message` as bounded JSON **prefixed
`{"condition":`** with keys `metric`, `op`, `threshold`, `observed`,
`decision`, `reason`, `age_s`, `on_no_data`, `resolution` (+ optional
`error`).

```bash
PGOPTIONS='-c default_transaction_read_only=on' psql "$ENSEMBLE_PG_DSN" -c \
  "SELECT execution_id, triggered_at, status,
          error_message::jsonb->'condition'->>'observed'  AS observed,
          error_message::jsonb->'condition'->>'decision'  AS decision
     FROM schedule_executions
    WHERE schedule_id = '<schedule-id>'
      AND error_message LIKE '{\"condition\":%'
    ORDER BY triggered_at DESC LIMIT 10;"
```

### "Why did this not fire?" — the decision tree

Read the LATEST row for the schedule and answer from the ledger alone:

- `skipped_by_condition` ⇒ the metric said NO. Read the detail: `observed`
  vs `threshold` under `op`, plus `on_no_data` and `age_s`.
- `condition_error` ⇒ we could not even evaluate. Read `reason` (unknown
  metric / provider raise / timeout / malformed / stale-closed) and
  `resolution` (did an instance get created anyway?).
- Fire vocabulary but nothing downstream ⇒ the condition passed; look past
  the condition (dispatch / turn) for the cause.
- NO recent row at all ⇒ the schedule never reached its fire time (check its
  `schedule` / `interval_seconds` / `run_at` and `enabled` / `status`), not a
  condition verdict.

## F25 metrics (in-process registry)

The condition feature owns **no metric of its own** — it consumes registered
metrics by name. The four disk metrics below are published by the **F25
host-resource family** (16 unlabelled gauges, cluster W6, file
`daemon/services/metrics_query/wiring/w6.py`), landed by the
`host-resource-metrics-alerts` lane on origin/latest `12f8ab497`. One
`os.statvfs` probe of the daemon data-dir volume feeds all of them.

| Metric | Meaning |
|---|---|
| `ensemble_disk_avail_bytes` | `f_bavail * f_frsize` — bytes available to non-root. |
| `ensemble_disk_size_bytes` | `f_blocks * f_frsize` — total volume size. |
| `ensemble_disk_used_bytes` | `(f_blocks − f_bfree) * f_frsize` — used (includes root-reserved blocks; NOT `size − avail`). |
| `ensemble_disk_used_ratio` | `used / size` with THAT `used` — NOT df's rounded-up `Use%`. |

**Path.** The probe path is the daemon data dir (`_data_dir()`); `statvfs`
only needs SOME path on the volume. A failed `statvfs` publishes NOTHING —
the last value ages out of the freshness window rather than looking fresh.

## Worked example: converting `disk-threshold-maintenance-90`

The skill's caution line is 11.958 GiB free. The converted condition:

```json
{"type": "metric", "metric": "ensemble_disk_avail_bytes", "op": "lt", "threshold": 11958000000, "on_no_data": "open"}
```

⚠️ **UNIT DISCREPANCY — documented, not smoothed.** The literal
11,958,000,000 B is **11.137 GiB** (÷ 2^30), while the skill's caution line is
**11.958 GiB = 12,839,804,731 B** (11.958 × 2^30). The literal therefore fires
**~0.82 GiB EARLIER** than the caution line — the SAFE direction (it alerts
sooner, not later). If you want the exact caution-line bound, use
`12839804731` instead. Context (volume measured 2026-12-10): size
246,918,062,080 B; the 1.5% floor is 3,703,770,931 B — both bounds sit far
above the floor. The converted row takes effect only after the release is
promoted: the live v0.32.42 daemon ignores the unknown `condition` key, so
live firing is unchanged until then.

## What this does NOT do

- **No shell conditions, ever.** `command` / `argv` / `shell_command` are
  refused with `condition_command_forbidden` and never executed.
- **No LLM, no HTTP, no subprocess** — evaluation is in-process only.
- **No second sampling loop** — metrics publish from the existing in-process
  registry; the condition reads at fire time.
- **No performance promises** — the 3 s / 30 s timeout bounds the evaluation;
  it does not guarantee sampling freshness beyond the freshness window.

## Acceptance pack

`tests/packs/schedule_metric_conditions_acceptance.sh` runs the four feature
node files (condition module, scheduler gate, F25 metrics, REST). In a
pre-merge module tree it SKIPs LOUDLY for each absent file; the behavioural
verdict belongs to the integration tip.
