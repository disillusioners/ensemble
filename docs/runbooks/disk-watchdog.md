# Runbook: the disk watchdog — trigger matrix, operator procedure, status surface

**Scope.** The system disk watchdog (`daemon/services/disk_watchdog/`), the tool
surface (`disk_watchdog_status`, `disk_watchdog_run_now`, `disk_watchdog_watch`),
and the hourly system row that backs the watchdog up.

**Doctrine, carried verbatim.** "THE DAEMON EVALUATOR IS THE ONLY AUTHORISER of a
reclaim dispatch. The CLI detector is suppress-only: it may refuse a run, it may
never authorise one." A `disk_watchdog_run_now` call is a REQUEST; the evaluator's
verdict (or the evaluator's own operator-override mint) is the only thing that
opens a lane.

**Doctrine, carried verbatim (the trigger matrix).** "1. Manual trigger (always
bypass) 2. Timer every hour (24h rule applied) 3. Metric system alert/event on
95%: run right away."

**The governing document.** `docs/guidelines/guideline-disk-watchdog-trigger-matrix.md`
(doctrine, the rules that bite, the evidence discipline). This runbook is the
PROCEDURE; the guideline is the standing rules.

---

## 1. The trigger matrix

`mode` is the single switch that selects the fence set. It is decided in three
places: the scheduled tick picks `auto-critical` when the verdict is critical
else `auto`; the request path resolves `timer` vs `manual` from the request's
`trigger` AND from the requester's own dispatch intent; the fences refuse an
unknown mode fail-closed.

| Trigger | Mode | Rule 6 (24 h / population) | Spacing + backoff | Rule 3 (one lane in flight) | Level it may act at |
|---|---|---|---|---|---|
| **MANUAL** — `disk_watchdog_run_now(trigger="manual")` | `manual` | **BYPASSED** | **BYPASSED** | APPLIES | any (`below-cap` via the operator override) |
| **TIMER** — the hourly row's request | `timer` | APPLIES | APPLIES | APPLIES | any (override for the request, fences still apply) |
| **METRIC EVENT** — the tick whose verdict is `critical` | `auto-critical` | **BYPASSED** | APPLIES | APPLIES | `critical` only |
| **CAP-LEVEL TRIGGER** — the ordinary scheduled tick | `auto` | APPLIES | APPLIES | APPLIES | `cap` (or `critical`) |

The gate order inside `pre_dispatch` (first refusal wins, but every reason is
collected so the receipt says everything at once):

1. post-void backoff — skipped for `manual`
2. anti-runaway spacing — skipped for `manual`
3. rule 6 (the 24 h anchor) — skipped for `manual` and `auto-critical`
4. rule 3 (the in-flight census) — applies in EVERY mode

**Bypasses that exist NOWHERE.** No mode bypasses the one-lane census, the class
floors, manifest-before-remove, the registration fence, the 48 h recency floor, or
the never-reclaimable set.

**Refusals that apply in EVERY mode.** One lane in flight; the census UNKNOWN
(not "none" — silence is not evidence of absence); a degraded config (the
destructive trigger fails closed); a paused job queue; the operator dry-run env;
an unresolvable target agent; an unreadable rule-6 anchor (anchor row OR dispatch ledger — a read failure of EITHER source is BARRED fail-closed with the "anchor read failed" reason); a forged or
stale capability token; an unknown `trigger`.

---

## 2. The critical level and the confirmation window

Two independent legs, each with its own sustain window:

| Leg | Condition | Window (default) | Samples needed at the 60 s cadence |
|---|---|---|---|
| CAP | `used_ratio >= cap_ratio` (0.90) OR `avail_bytes <= caution_bytes` (12 GiB) | `sustain_s` = 300 s | 6 contiguous (t, t−60, … t−300) |
| CRITICAL | `used_ratio >= relay_ratio` (0.95) | `critical_sustain_s` = 120 s | 3 contiguous (t, t−60, t−120) |

- The legs are INDEPENDENT — the critical leg fires on its own, without the cap leg.
- The rule is the two-sample rule: >= 2 contiguous breaching samples spanning >=
  the window, and the streak is walked back from the NEWEST sample — a breach
  that ended earlier is history, not a live condition. **A single sample never
  dispatches, and a one-minute spike never starts a lane.** At the default 60 s
  cadence the critical window needs THREE contiguous samples.
- `level` derives the highest fired leg: `critical` > `cap` > `none`.
- `relay` NOW MEANS "the critical leg fired" (its pre-commission meaning —
  relay-breach AND cap-sustained — is superseded). The field that means
  "cap-sustained" is `sustained`.
- The used ratio is the TRUE ratio (`used/size`, root-reserved-inclusive), never a
  df-style ceiling.

---

## 3. The spacing and the backoff

Two INDEPENDENT deadlines; the effective gate is the later of the two.

**Post-void backoff (15 min, `POST_VOID_BACKOFF_S`).** A FAILED lane voids its
rule-6 anchor (so the spurious 24 h bar clears) and arms this retry delay. It is
restart-durable (a table row). Skipped for `manual`.

**Anti-runaway spacing (the lane state).** After each lane the effective anchor
names settles (the watchdog's own dispatch, or a lane dispatched by anyone else
that the dispatch ledger resolves), the lane's outcome is read from the lane's
`Task.result`:

| Outcome | Condition | Streak | Deadline armed |
|---|---|---|---|
| `productive` | the credited bytes are PRESENT and ABOVE ZERO AND `actions_taken` non-empty (not `["none"]`) — any size above zero counts; the no-op threshold is RETAINED but INERT (it is not the productivity gate) | reset to 0 | now + `min_spacing_s` (900 s = 15 min) |
| `no-op` | no byte figure at all, or a zero figure, or no real action, or the result block is missing/unparseable | +1 | now + doubling backoff |
| `failed` | the lane terminalized in failure (the anchor is voided, the 15 min post-void backoff is armed) | +1 | the 15 min post-void backoff (the lane state carries the streak) |
| `unknown` | the lane's result cannot be read | +1 | the 15 min post-void backoff |

The doubling backoff is `min(backoff_base_s * 2**(n-1), backoff_cap_s)` — base
3600 s (1 h), cap 21600 s (6 h):

| Consecutive no-op lanes (n) | Raw `3600 * 2**(n-1)` | Armed backoff |
|---|---|---|
| 1 | 3600 s | **60 min** |
| 2 | 7200 s | **120 min** |
| 3 | 14400 s | **240 min** |
| 4 | 28800 s | **360 min** (capped at `backoff_cap_s` = 6 h) |
| 5+ | >= 57600 s | **360 min** (capped) |

The cap bites at n=4, not n=5 — the code is `min(base * 2**(n-1), cap)`, so the
fourth consecutive no-op is already capped at 6 h.

Other settle facts:

- The settle is IDEMPOTENT per lane ref (`last_lane_ref`) — a lane observed on
  several ticks settles once.
- The settle reaches the lane the EFFECTIVE ANCHOR names: the watchdog's own
  anchor row (`disk_watchdog_lane_anchor`) OR, when there is no row, the newest
  in-window TERMINAL dispatch-ledger row whose commission's FINAL LINE carries
  `kind=<token>` from the actuation vocabulary (the fallback never writes an
  anchor row). A front-door lane dispatched that way DOES touch the spacing
  state.
- The reclaimed bytes are parsed out of the agent's FINAL TEXT (the PD-4a
  metrics block) by a tolerant parser: whole-text JSON → embedded JSON object →
  bare `bytes_reclaimed` regex → `None`. A `None` is a NO-OP (fail-closed toward
  the backoff), never a success.
- `manual` bypasses both deadlines.

---

## 4. The alert path (the human channel)

The critical human alert fires on every tick whose verdict is `critical`. It is
INDEPENDENT of the reclaim backoff — the human is told even while the automatic
lane is barred, which is exactly when the human must be able to act.

**Rate limit: at most ONE alert per 6 h per population.** The limit is DURABLE
(`disk_watchdog_notice`, `kind=critical_human`) — a daemon restart does not
re-alert.

**Routing:**

1. Resolve the user's bound chat destination — the most recently active chat
   instance whose `instance_metadata["original_source"]` parses as
   `source_id:external_user_id`, whose source row is registered, chat-typed,
   enabled, and whose adapter is RUNNING. The first candidate wins.
2. Send through the SAME notify pipeline as `notify_user` (the destination
   resolution, the rate ledger, the adapter gating, a 10 s bound).
3. If there is NO binding — OR the chat send FAILED — fall back to a board card
   tagged `disk-critical-alert`, deduped against OPEN items carrying that tag.
4. The notice row records the channel that actually carried it (`chat` / `board`).

**Content:** the level, the rate (used ratio as a percentage) and the free bytes,
what the evaluator did (`the metric path is dispatching a reclaim lane now` /
`refused: <reason>`), the "automatic dispatch in backoff until <iso>" line when
the gate is closed, and one line asking for a manual run.

**The room relay — STATE CHANGE ONLY.** The alert path also relays each emission
to the global system room (the ONE `ari_room` keyed by `SYSTEM_ROOM_KIND_ARI`,
resolved by sentinel-kind lookup and never created here; the post's author name
is `disk-watchdog`). The relay posts a STATE CHANGE, never a repetition:

- POSTED: a verdict transition (`none` → `cap` → `critical` → back — a
  transition alert, `resolved` on the way back); a dispatch; a refusal whose
  REASON changes (never the same anchor text each tick); a lane settled (bytes
  + outcome); a critical notice sent; a deleted-open alert above its threshold;
  an owner-tap run whose findings changed.
- NOT POSTED: the same state repeated inside the window — instead at most ONE
  `[digest]` line per 30 min while a breach persists (`ROOM_DIGEST_INTERVAL_S` =
  1800 s, a code constant in `alerts.py`; no new knob was added).

The alert rows, the anomaly ledger, the watcher fan-out and the board cards keep
recording EVERY tick — no data loss; only the room relay is throttled. The
receipt and the alert row's payload carry `room_decision`: `posted` | `digest` |
`skipped` | `muted` | `failed` | `unavailable`. The gate is IN-MEMORY: a daemon
restart may re-post a persistent state once.

**The alert NEVER dispatches a lane.** It writes a notice row and (maybe) a board
card. The hourly row never messages the human's chat — this daemon-side alert is
the human channel.

**The owner tap has its own, separate 6 h limit** (per owner instance, not per
population) — see §5.

---

## 5. The owner tap

Who left the big temporary artefacts? The tap answers with EVIDENCE ONLY — it
never guesses, and it NEVER deletes anything.

**When it runs.** On every verdict at or above the cap (`sustained` or
`critical`), at most once per 600 s per population while the verdict stays there.
Gated by `limits.disk_watchdog_owner_notice_enabled` (default ON).

**What it scans.** The FIRST level of `/tmp`. An entry qualifies when its total
size is >= `owner_size_floor_bytes` (300 MiB default) and its `st_mtime` is
within the last 24 h. A directory's size is a bounded walk (2000 entries / 5 s);
a walk that exhausts its budget still qualifies, recorded as "at least the floor".
`st_mtime` is the documented proxy for "created" (`ctime` is metadata-change
time).

**How it attributes** (three legs, tried in order, evidence only):

- **(a) `holder-cgroup`** — a LIVE process whose `/proc/<pid>/cwd`,
  `/proc/<pid>/root`, `/proc/<pid>/exe` or `/proc/<pid>/fd/*` points inside the
  entry. The process's cgroup must name the RAM-guard unit
  (`ensemble-exec-<tracking>.service`); the tracking id resolves to an instance
  through the spawn registry. The cgroup read is done INLINE (the boot sweep's
  helper may not be imported into this package).
- **(b) `spawn-path-hint`** — a recorded bash-tool spawn whose privacy-safe
  `/tmp` PATH HINTS name the entry or its parent, with the spawn inside the
  entry's creation window (`mtime − 24 h … mtime + 1 h`). The hints are recorded
  at spawn time in the sibling table `bash_spawn_path_hints` (one row per
  spawn, written with the spawn row): only ABSOLUTE path tokens under `/tmp`
  that appear in the command string — never env values, never file contents —
  capped at 16 tokens × 256 chars, plus the exec's cwd when it lies under
  `/tmp`. The row's instance is the owner.
- **(c) `spawn-cwd`** — a recorded spawn whose cwd lies UNDER the entry, inside
  the same window. The row's instance is the owner.

**The retired leg.** The old command-line leg is RETIRED: it matched
`command_sanitized`, which stores only the program token, so it could never
fire (live evidence: 0 notices in the feature's first 24 h).

**Unattributable BY DESIGN.** No live holder and no recorded hint/cwd — entries
older than the feature, non-bash-tool creators, commands that never named the
path. Such entries are listed for the human, never guessed.

The rate limit is unchanged — one notice per owner per 6 h, through the durable
notice ledger — and the tap stays NOTIFY-ONLY: nothing is ever deleted or
killed.

**Outcomes:**

| Finding | Meaning | Action |
|---|---|---|
| `notified` | an alive owner was attributed | one notice to that instance (`enqueue_message_job`, source `system:disk_watchdog_owner_tap`) |
| `rate-limited` | that owner was notified within the last 6 h | no second notice |
| `owner-dead` | the attributed owner is terminal (completed / terminated / error / failed) | no notice; listed on the board card |
| `unattributed` | no evidence yielded an instance | listed for the human; NEVER guessed, never notified |

The findings are recorded in the alert row's payload and on a board card tagged
`disk-owner-tap` (deduped against OPEN items), with the attributed / owner-dead /
unattributed entries listed separately. The tap result carries per-leg counts
(`legs`: `holder-cgroup` / `spawn-path-hint` / `spawn-cwd` / `unattributed`) and
the alert line shows them.

---

## 5b. The deleted-but-open estimate (R10)

Space that `df` counts but `du` cannot see: files UNLINKED while a process
still holds them open. The 2026-12-17 reboot was the evidence (ext4 recovery
freed ~72 GB with every visible `du` total unchanged). The watchdog now
estimates it on every verdict at or above the cap.

**What it scans.** `/proc/<pid>/fd/*` links whose target ends in `" (deleted)"`,
filtered to the ROOT mount by `st_dev` (== `os.stat(root_mount).st_dev`). The
former size comes from `os.stat("/proc/<pid>/fd/<n>")` (the deleted inode still
resolves). No external process is ever launched (`lsof` is NOT spawned).

**Honest sizing.** An entry whose stat fails is COUNT-ONLY: the byte total is
then a LOWER BOUND and the line says "at least". The scan result carries
`sized_entries` / `count_only_entries` / `lower_bound` so the split is always
visible.

**The clean output.** One holder line per PID — the MAX bytes across that PID's
fds, rendered `×N fds` when N > 1 (a PID is never named twice). The status line
is SUPPRESSED when the scan measures zero entries: a measured zero is silence,
not a line.

**Never a false 0.** A scan that cannot run (unreadable proc root or mount)
reports `available: false`, `deleted_open_bytes: null` and an error text; the
alert line reads `deleted-but-open estimate UNAVAILABLE: <error>` — unavailable
is UNAVAILABLE / `None`, never a false 0.

**Where it lands.** The alert row's payload (`deleted_open`) and
`disk_watchdog_status`'s `deleted_open` field (the last scan dict; `null` until
the first scan). Top holders are named (`pid`, `comm`, unit, bytes).

**The holder notices.** A top holder whose cgroup resolves to an instance
(the `holder-cgroup` leg — the same evidence-only attribution as the owner tap)
is notified ONCE per holder path per owner per 6 h: `your process holds a
deleted <size> file (<path>); close/reopen it to free`. NOTIFY ONLY — the
watchdog never kills, signals, closes an fd, or deletes. Unattributed holders
are listed for the human.

**The bounds.** One scan per population per 600 s (its own gate, independent
of the owner-notice knob), plus the walk bounds (5000 pids / 20000 fds / 5 s).

---

## 6. The status surface (`disk_watchdog_status`)

Read-only, NO agent gate. This is the whole operator view.

| Field | What the operator reads it for |
|---|---|
| `armed` | the service handle is present |
| `config` | the fourteen resolved knobs + `valid` + `invalid_reason` (the NEUTRAL posture's reason) |
| `sampler.running` / `tick_count` / `interval_s` / `ring_depth` | is the sampler alive and how fresh is the data |
| `sampler.last_error` / `persist_errors` | a failed sample / a failed DB write |
| `sampler.avg_sample_cost_ms` / `last_sample_cost_ms` / `last_sample_age_s` | the sample cost and the age of the newest sample |
| `last_sample` | `mount`, `ts`, `size_bytes`, `used_bytes`, `avail_bytes`, `used_ratio` (the TRUE ratio) |
| `verdict.level` | `none` / `below-cap` / `cap` / `critical` |
| `verdict.critical` | the critical leg's own flag (it can be true while `sustained` is false) |
| `verdict.authorised_by` | `evaluator` or `operator-override` |
| `verdict.authorised` | the verdict may open a lane (a live, bound, unexpired token is present) |
| `verdict.sustained` / `ratio_breach` / `avail_breach` / `relay` | the cap leg and the critical leg's own legs |
| `verdict.reason` / `config_valid` / `issued_at_epoch` | why the verdict reads as it does |
| `census.counts` / `census.error` | the live same-kind lanes (per kind); `error` non-empty ⇒ the census was UNKNOWN (the read failed — never "none") |
| `anchors[]` | per requested kind: `admissible`, `next_allowed_at`, `dispatched_at`, `lane_ref`, `anchor_kind`, `anchor_source` (`anchor-row` / `dispatch-ledger`), `expired` |
| `spacing.consecutive_noop_lanes` | the anti-runaway streak |
| `spacing.last_outcome` / `last_reclaimed_bytes` | what the last settled lane did (the settled lane's ref is in the `disk_watchdog_lane_state` row, not in this view) |
| `spacing.next_auto_dispatch_at` / `in_backoff` / `backoff_remaining_s` / `min_spacing_remaining_s` / `reason` | when the next automatic dispatch is allowed, and why it is barred |
| `post_void_backoff_until` | the post-failure retry delay |
| `owner_tap.enabled` / `owner_tap.size_floor_bytes` | whether the tap runs and at what floor |
| `deleted_open` | the last deleted-but-open scan (`deleted_open_bytes`, `lower_bound`, `sized_entries`, `count_only_entries`, `top_holders`); `null` until the first scan |
| `critical_notice.last_notified_at` / `next_eligible_at` | the 6 h human-alert window |
| `watchers.active` | the watch roster |
| `backstop_schedule_id` / `backstop_label` | the hourly row's identity |
| `armed_at` | when the service armed |
| `authoriser` | the K4(a) doctrine line, verbatim |

The `run_now` receipt carries: `armed`, `trigger`, `effective_mode`, `mode`,
`level`, `scheduler_spawned`, `spawn_view`, `authorised_by`, `verdict`,
`sample`, `dispatched`, `lane_ref`, `agent`, `refused`, `result`, `reason`,
`requester`.

---

## 7. The manual operator procedure

### 7.1 The call

```
disk_watchdog_run_now(reason="<why>", trigger="manual")
```

- **ari-only** — the tool carries a layer-3 runtime gate; a non-ari caller is
  refused before anything happens.
- `trigger` is a CLOSED vocabulary: `manual` | `timer`. Anything else is refused
  (fail-closed) — and the tool's own schema refuses it before the service sees
  it.
- `reason` (1–500 chars) is echoed in the receipt.

### 7.2 What `trigger="manual"` bypasses — and what it does NOT

| Gate | Bypassed by `manual`? |
|---|---|
| rule 6 — the 24 h anchor window | **YES** |
| the anti-runaway spacing | **YES** |
| the post-void backoff | **YES** |
| rule 3 — the one-lane census | **NO** — a live same-kind lane still refuses the request |
| the degraded-config posture | **NO** |
| the paused-queue / dry-run / unresolvable-agent refusals | **NO** |
| the class floors and manifest-before-remove INSIDE the lane | **NO** — no mode touches them |

A `manual` request at a non-breaching level is authorised by the EVALUATOR's
operator-override mint (`authorised_by="operator-override"`, `level="below-cap"`).
It carries no breach by construction; the evaluator stays the only authoriser.
A manual request with NO sample is refused (the override needs honest telemetry).

### 7.3 `trigger="timer"` and the scheduler-spawn forcing

- `trigger="timer"` obeys EVERY gate: rule 6 + spacing + backoff + census.
- A requester whose instance row carries
  `metadata["dispatch_intent"] = {kind: "schedule-fire", reason:
  "scheduler-new-instance"}` is FORCED to the timer path SERVICE-SIDE, whatever
  it declares. The secondary signal (the intent key's `source_id` resolved
  against the source row's `system_key` == `disk_watchdog_backstop_v1`) is
  INFORMATIONAL only — it never changes the decision.
- An unreadable instance row or an absent dispatch intent leaves the DECLARED
  trigger honoured. (The fail-open direction is the safe one: applying timer
  rules to any scheduled wake only makes the path stricter.)

### 7.4 Reading the receipt

| Receipt field | Reading |
|---|---|
| `effective_mode` | `manual` / `timer` — the fence set that actually applied |
| `scheduler_spawned` | `true` ⇒ the requester was a scheduled wake and was forced to `timer` |
| `authorised_by` | `evaluator` (a real breach) or `operator-override` (a below-cap request) |
| `dispatched` | `true` ⇒ a lane was enqueued; read `lane_ref` / `agent` |
| `refused` | the gate that refused it — a design outcome, not an error |
| `result` | the refusal text (e.g. `refused: unknown trigger 'x' (fail-closed)`) |

### 7.5 The hourly row's honesty contract

The wake: (1) runs `disk_watchdog_status`; (2) requests a `timer` run ONLY
when WORK IS DUE (status.work_due is true: a sustained breach OR
aged_stage_trees.count >= 1) AND the timer path can actually dispatch — no
reclaim lane in flight (the census counts are empty AND every
`anchors[].admissible` is true), no anchor blocking, and not in backoff
(`spacing.in_backoff` false, `spacing.next_auto_dispatch_at` passed,
`post_void_backoff_until` passed) — otherwise it REPORTS ONLY; (3) it NEVER
requests trigger="manual" (the manual trigger is the operator's bypass); (4) at
the critical level it makes NO run-now request (the metric path owns that
bypass and dispatches immediately); (5) it never deletes anything itself (the
evaluator authorises the stage-tree leg and the LANE runs the Stage-Tree Close
Gate); (6) it never messages the human's chat. The watchdog service owns the
two-sample decision — this schedule is a backstop, not the mechanism.

---

## 8. The knobs — defaults, bounds, and how to change them

All fourteen are SYSTEM-LOCKED (a `settings_set` / `settings_clear` is refused
with `SYSTEM_SETTING_READ_ONLY`; `settings_get` reports
`{"locked": true, "writable": false}`) and all are BOOT-APPLIED
(`requires_restart=True` — the values are read ONCE at arm time).

| Key | Env var | Type | Default | Bounds |
|---|---|---|---|---|
| `limits.disk_watchdog_mount` | `LIMITS_DISK_WATCHDOG_MOUNT` | str | `/` | — |
| `limits.disk_watchdog_cap_ratio` | `LIMITS_DISK_WATCHDOG_CAP_RATIO` | float | `0.90` | `> 0`, `<= 1` |
| `limits.disk_watchdog_caution_bytes` | `LIMITS_DISK_WATCHDOG_CAUTION_BYTES` | int | `12884901888` (12 GiB) | `>= 0` |
| `limits.disk_watchdog_relay_ratio` | `LIMITS_DISK_WATCHDOG_RELAY_RATIO` | float | `0.95` | `> 0`, `<= 1` |
| `limits.disk_watchdog_sample_interval_s` | `LIMITS_DISK_WATCHDOG_SAMPLE_INTERVAL_S` | int | `60` | `10 .. 300` |
| `limits.disk_watchdog_sustain_s` | `LIMITS_DISK_WATCHDOG_SUSTAIN_S` | int | `300` | `10 .. 86400` |
| `limits.disk_watchdog_critical_sustain_s` | `LIMITS_DISK_WATCHDOG_CRITICAL_SUSTAIN_S` | int | `120` | `10 .. 3600` |
| `limits.disk_watchdog_min_spacing_s` | `LIMITS_DISK_WATCHDOG_MIN_SPACING_S` | int | `900` | `60 .. 86400` |
| `limits.disk_watchdog_backoff_base_s` | `LIMITS_DISK_WATCHDOG_BACKOFF_BASE_S` | int | `3600` | `60 .. 86400` |
| `limits.disk_watchdog_backoff_cap_s` | `LIMITS_DISK_WATCHDOG_BACKOFF_CAP_S` | int | `21600` | `900 .. 86400` |
| `limits.disk_watchdog_noop_threshold_bytes` | `LIMITS_DISK_WATCHDOG_NOOP_THRESHOLD_BYTES` | int | `1073741824` (1 GiB) | `>= 0` — **RETAINED but INERT for classification since v0.33.21: it is NOT the productivity gate (the knob being readable does not mean it gates)** |
| `limits.disk_watchdog_owner_notice_enabled` | `LIMITS_DISK_WATCHDOG_OWNER_NOTICE_ENABLED` | bool | `true` | — |
| `limits.disk_watchdog_owner_size_floor_bytes` | `LIMITS_DISK_WATCHDOG_OWNER_SIZE_FLOOR_BYTES` | int | `314572800` (300 MiB) | `>= 0` |
| `limits.disk_watchdog_deleted_open_alert_bytes` | `LIMITS_DISK_WATCHDOG_DELETED_OPEN_ALERT_BYTES` | int | `2147483648` (2 GiB) | `>= 0` |

**The resolution ladder:** DB override > env var > `config.yaml` literal >
default. The operator path is the daemon control surface (env / yaml / boot) —
never a managed-key write.

**The arm env** (the only switch that stops the service):
`ENSEMBLE_DISK_WATCHDOG_ENABLED` — default ON; absent means ON; only `0` /
`false` / `no` / `off` disable it; read at boot.

**The dry-run env** (the operator seam): `ENSEMBLE_DISK_WATCHDOG_DRY_RUN` —
default OFF; truthy set `1` / `true` / `yes` / `on`. While set, the dispatch is
suppressed and NO rule-6 anchor is reserved.

**Cross-key rule:** `cap_ratio` MUST be `< relay_ratio`. A violation (or any
resolution failure) degrades the whole config to NEUTRAL — the destructive
trigger fails closed and the alert path fails open.

---

## 9. What never to do

- **Do not look for a kill switch — there is none in the settings interface.**
  No `limits.disk_watchdog_enabled` key exists, and one appearing turns the
  K4(a) static pin RED. The arm env (`ENSEMBLE_DISK_WATCHDOG_ENABLED`, read at
  boot) is the only service-level switch. `limits.disk_watchdog_owner_notice_enabled`
  switches the owner NOTICE only — the sampler, the evaluator and the dispatch
  path keep running.
- **Do not neuter the thresholds.** "Can't disable" also means "can't neuter": a
  threshold that never fires is the same act as cancelling the protected lane.
  The thresholds are SYSTEM-LOCKED, and the refusal is CORRECT.
- **Do not expect a managed-key write to work.** `settings_set` on any
  `limits.disk_watchdog_*` key is refused by design. Use the env / yaml tier and
  restart.
- **Do not read a refusal as a failure.** "rule 6", "rule 3", "post-void
  backoff", "anti-runaway spacing", "census UNKNOWN", "config degraded" are
  DESIGN OUTCOMES with named reasons. Only a refusal without a named reason is a
  defect.
- **Do not treat the owner tap as a sweeper.** It NEVER deletes anything, and it
  NEVER guesses an owner. An unattributed entry is for the human.
- **Do not assume the human alert and the dispatch are coupled.** The alert never
  dispatches; the dispatch never messages the human's chat.
- **Do not treat a single 95 % reading as an emergency that may act.** The
  confirmation window exists: 3 contiguous samples at the default cadence.
- **Do not hand-craft a verdict, a token, or a job row to open a lane.** The
  evaluator mints one-shot, bound, TTL-limited tokens; a hand-built verdict is
  refused.
- **Do not run the CLI detector as an authoriser.** It is suppress-only.
- **Do not delete, move or compress anything from this runbook.** Nothing in the
  watchdog feature deletes: the reclaim lane's own class rulings govern that, and
  the class floors, manifest-before-remove, the registration fence and the 48 h
  recency floor stand.

---

## 10. The evidence surfaces

| Surface | What it carries |
|---|---|
| `disk_watchdog_sample` | the sampled TRUE ratio + available bytes |
| `disk_watchdog_lane_anchor` | the rule-6 reservation (`kind`, `population`, `dispatched_at`, `lane_ref`) |
| `disk_watchdog_backoff` | the post-void retry deadline |
| `disk_watchdog_lane_state` | the anti-runaway state (streak, last outcome, last reclaimed bytes, next deadline) |
| `disk_watchdog_notice` | the durable 6 h ledgers (`critical_human` per population, `owner_tap` per owner) |
| `bash_spawn_path_hints` | the privacy-safe `/tmp` path hints recorded with each bash-tool spawn (absolute `/tmp` path tokens from the command string + the exec's cwd when under `/tmp`; never env values, never file contents; 16 tokens × 256 chars) |
| `disk_watchdog_alert` | the alert rows (dispatched / refused / degraded / critical human / owner tap); the payload carries `room_decision` and the owner tap's per-leg `legs` counts |
| `job_queue_items` + `message_queue` | the dispatch ledger the census and the rule-6 ledger anchor read |
| the board | the fallback cards: `disk-critical-alert`, `disk-owner-tap` |

Deliberately NOT recorded: the raw chat destination (only `source_id` +
`target_hash`), the environment, and the raw argv of a spawn (only the
privacy-safe `/tmp` path hints are recorded — §5).
