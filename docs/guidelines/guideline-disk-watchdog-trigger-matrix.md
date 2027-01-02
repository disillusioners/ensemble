# guideline-disk-watchdog-trigger-matrix

**Status:** landed on the integration branch (M1+M2+M3a+M3b+M4+M6); code effective with the NEXT release; only the head-row cure has effect today (a DB act by a curator). Doctrine: ONE watchdog + ONE system schedule (the Emperor's words below).
**Audience:** operator / agent

## 1. Purpose & doctrine

The disk watchdog samples the host filesystem's TRUE used ratio and, when the breach is SUSTAINED, dispatches one reclaim lane. `disk-cleanup-v2` did not change what a reclaim lane does — it changed **which trigger opens the lane, and which fences still bind**. The Emperor's ruling (verbatim):

> "wait, isn't the 95% is the critical rate and should bypass? (any case: manual trigger, automatic trigger via timer, automatic trigger via metric event (the 95% reach)) Improve the cleanup system"
>
> "Let me summarize the rule: 1. Manual trigger (always bypass) 2. Timer every hour (24h rule applied) 3. Metric system alert/event on 95%: run right away."

Two doctrines bind every path and are NOT changed by this commission:

- **K4(a) — "THE DAEMON EVALUATOR IS THE ONLY AUTHORISER of a reclaim dispatch. The CLI detector is suppress-only: it may refuse a run, it may never authorise one."** The `disk_watchdog_run_now` tool is a REQUEST; the evaluator's verdict (or the evaluator's own operator-override mint) is the only thing that opens a lane. No caller ever builds a verdict.
- **The class-admissibility fences inside the lane are untouched** — the class floors (`scripts/maintenance/disk_class_budget.py` `BUDGET_TABLE`), manifest-before-remove, the registration fence, the 48 h recency floor, and the never-reclaimable set. No trigger mode bypasses them.

### ONE WATCHDOG + ONE SYSTEM SCHEDULE (Emperor's ruling, 2026-12-26)

The Emperor's words, verbatim:

> "We shouldn't have many schedule for disk. The watchdog and system schedule is enough"
> "Why not put to the hourly schedule with condition instead watchdog"
> "Go"

The doctrine: ONE watchdog + ONE system schedule. The system schedule (key
`disk_watchdog_backstop_v1`) is the TIMER; the watchdog evaluator is the
AUTHORISER of a sweep. Never agent-owned rows — they die with their instance,
not re-seeded at boot. The combined work-due metric
(`ensemble_disk_watchdog_work_due` = sustained breach OR aged stage trees >= 1)
is the row's SINGLE condition; the aged-stage-trees gauge
(`ensemble_disk_watchdog_aged_stage_trees`) is published on EVERY sample (0
when nothing is due).

The trigger matrix is the governing spec; the code that implements it is `daemon/services/disk_watchdog/fences.py` (`pre_dispatch`, mode-aware) and `daemon/services/disk_watchdog/service.py` (`run_now`, mode resolution). The operator procedure lives in `docs/runbooks/disk-watchdog.md`.

## 2. States

The feature has three orthogonal state axes. An operator reads all three.

### 2.1 The LEVEL model (`ReclaimVerdict.level`)

| Level | Meaning | Minted when |
|---|---|---|
| `none` | no sustained breach | the two-sample rule is unmet on both legs |
| `cap` | the CAP leg fired — `used_ratio >= cap_ratio` (0.90) OR `avail_bytes <= caution_bytes` (12 GiB), sustained over `sustain_s` (300 s) | the cap leg's two-sample rule is met |
| `critical` | the CRITICAL leg fired — `used_ratio >= relay_ratio` (0.95), sustained over `critical_sustain_s` (120 s) | the critical leg's two-sample rule is met |
| `below-cap` | the OPERATOR OVERRIDE — a manual/timer request at a non-breaching level | `mint_operator_override` (the evaluator's own mint) |

`critical` and `cap` are INDEPENDENT legs: the critical leg can fire while `sustained` is still False, and the level then reads `critical`. `below-cap` is NOT a breach and never reads as one — the receipt's trigger phrase says `operator override (manual)`.

### 2.2 The dispatch MODES (`Fences.pre_dispatch(mode=...)`)

`mode` is the single switch that selects the fence set. The closed vocabulary is `("auto", "auto-critical", "timer", "manual")`; an unknown mode refuses fail-closed.

| Mode | Entered by | Rule 6 (24 h) | Spacing + backoff | Rule 3 (one lane in flight) |
|---|---|---|---|---|
| `manual` | `disk_watchdog_run_now(trigger="manual")` from a non-scheduler requester | BYPASSED | BYPASSED | APPLIES |
| `timer` | `disk_watchdog_run_now(trigger="timer")`, or ANY scheduler-spawned requester | APPLIES | APPLIES | APPLIES |
| `auto-critical` | the metric event — the scheduled tick whose verdict is `critical` | BYPASSED | APPLIES | APPLIES |
| `auto` | the cap-level scheduled tick | APPLIES | APPLIES | APPLIES |

The TIMER-PATH REQUEST is the backstop seat's EXACTLY ONE permitted action
beyond reporting: `disk_watchdog_run_now(trigger="timer")`, AUTHORISED or
REFUSED by the evaluator under rule 6 + in-flight census + spacing + backoff;
NEVER `trigger="manual"`; the seat never deletes anything itself.

### 2.3 The lane STATE (`disk_watchdog_lane_state`, one row per population)

The anti-runaway state machine's outcomes — `productive`, `no-op`, `failed`, `unknown`. `productive` re-arms the minimum spacing (15 min); every other outcome grows the streak and doubles the backoff (see §4, R2). A population with no state row has NO deadline — rule 6 and rule 3 still govern.

The VOID-ON-SELF-CHECK-STOP rule: a lane that hard-stops at its own STEP-0
self-check (0 B, before the census: stale_delivery / no_rm_batch) RELEASES
its rule-6 anchor instead of spending the 24 h window, carrying the
post-void backoff (base 3600 s -> cap 21600 s: 1h/2h/4h/6h/6h) and the
consecutive-void cap (3 consecutive self-check-stop lanes => dispatch
STOPPED + a notice; a productive lane lifts the cap). A lane that DELETED
bytes keeps the anchor (a productive lane spends the window). A plain no-op
lane (ran the census, found nothing) does NOT void.

### 2.4 What is INERT in each state

- **Never in any state:** the class floors, manifest-before-remove, the registration fence, the 48 h recency floor, and the one-lane census (rule 3). A `manual` request that finds a live same-kind lane is REFUSED, and the refusal names the census.
- **Degraded config** (`valid=False`): the destructive trigger fails CLOSED (nothing dispatches, and the refusal is SAID); the alert path fails OPEN (alerting still works). This is the NEUTRAL posture and it applies to every mode.
- **Dry-run** (`ENSEMBLE_DISK_WATCHDOG_DRY_RUN`): the dispatch is suppressed; rule 6 is untouched (no anchor is reserved).
- **Paused job queue**: the dispatch is refused.

The FAIL-LOUD posture: the row fails closed on no data (`on_no_data=closed`)
and the row-health surface turns RED + notices when the metric is never
published; the watchdog's own failure paths (evaluator failed, no samples)
alert; the ONE log-only residual (the boot `ensure_backstop_schedule`
failure) is a disclosed residual, not a silence.

### 2.5 The room-relay decision (`room_decision`, per emission)

Every alert emission carries ONE room-relay decision, in its receipt and in its `disk_watchdog_alert` payload: `posted` | `digest` | `skipped` | `muted` | `failed` | `unavailable`. The relay itself is STATE CHANGE ONLY (§4): the decision says what the room leg did with THIS emission — never whether the other surfaces fired. The anomaly ledger, the watcher fan-out and the alert row record every tick regardless of the decision.

## 3. EXACT enablement steps

There is no per-feature enable flag to turn on: the watchdog is armed at boot and the trigger matrix is always live. What an operator can change is the ARM and the fourteen thresholds.

### 3.1 The arm (the only switch that stops the service)

- `ENSEMBLE_DISK_WATCHDOG_ENABLED` — default **ON**; **absent ⇒ ON**; only the values `0` / `false` / `no` / `off` (case-insensitive, stripped) disable it. Read at BOOT (restart required).
- `ENSEMBLE_DISK_WATCHDOG_DRY_RUN` — the operator dry-run seam. Default OFF; truthy set is `1` / `true` / `yes` / `on` (case-insensitive, stripped). While set, the dispatch is suppressed and no anchor is reserved. Restart required.

There is **NO managed-key kill switch**: no `limits.disk_watchdog_enabled` exists, and the K4(a) static pin (`tests/unit/services/disk_watchdog/test_k4a_static_pins.py::test_no_enable_disable_managed_key_for_service`) fails if one appears. The one allowlisted key is `limits.disk_watchdog_owner_notice_enabled` — an owner-TAP toggle, not a service switch.

### 3.2 The fourteen thresholds — all SYSTEM-LOCKED, all boot-applied

Resolution order is the house ladder: **DB override > env var > `config.yaml` literal > default**. Every key is `requires_restart=True` (read ONCE at arm time — a live re-read would produce two threshold sets in one process). Every key with the `limits.disk_watchdog_` prefix is SYSTEM-LOCKED: `settings_set` / `settings_clear` REFUSE it with `SYSTEM_SETTING_READ_ONLY`, and `settings_get` reports `{"locked": true, "writable": false}`. The operator path is the daemon control surface (env / yaml / boot), never a managed-key write.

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

Absent / empty / garbage values: the resolution ladder's own rule applies (an unparseable tier value falls through to the next tier; a value outside the declared bounds is refused at the registry). A resolution failure of ANY key degrades the whole config to `valid=False` (the NEUTRAL posture of §2.4) rather than raising. A semantic ordering violation (`cap_ratio >= relay_ratio`) is also INVALID config — the schema cannot express cross-key ordering, so the check lives in `resolve_watchdog_config`.

### 3.3 The two operator-facing calls

- `disk_watchdog_run_now(reason="...", trigger="manual"|"timer")` — **ari-only** (a layer-3 runtime gate in the tool body; the category alone cannot spell "ari only"). The receipt carries `trigger`, `effective_mode`, `mode`, `level`, `scheduler_spawned`, `spawn_view`, `authorised_by`, `dispatched`, `refused`, `verdict`, `sample`.
- `disk_watchdog_status()` — read-only, NO agent gate (every agent that carries the `disk-watchdog` category may read it).

### 3.4 What NOT to do

- Do not try to turn the watchdog off with a settings write — every `limits.disk_watchdog_*` key is refused (`SYSTEM_SETTING_READ_ONLY`), and that refusal is CORRECT, not a bug ("can't disable" also means "can't neuter": a threshold that never fires is the same act as cancelling the protected lane).
- Do not hand-write a `limits.disk_watchdog_*` block into `config.yaml` expecting it to be ignored — the yaml tier IS honoured; the lock is on the SETTINGS interface, not on the file.
- Do not add a `disk_watchdog_enabled` managed key "just for a toggle" — the K4(a) static pin goes RED.
- Do not re-order the enablement: arm first (env), then the thresholds, then restart. The thresholds are read at arm time; a restart with the arm off arms nothing.

## 4. The rules that bite

Each entry names (a) the wrong move, (b) the silent consequence, (c) the signal.

- **A `manual` request bypasses rule 6 AND the spacing/backoff — but NOT the one-lane census.** The wrong move: treat "manual always bypasses" as "manual always dispatches". The silent consequence: a second lane is enqueued while the first is still running — two reclaim lanes on one filesystem. The signal: the refusal names rule 3 (`live same-kind (disk-cleanup) lane(s) cross-project`), and the refusal arrives BEFORE any anchor is reserved.

- **A `timer` request obeys EVERY gate.** The wrong move: treat the hourly row as a free pass because it is "just a backstop". The silent consequence: the hourly row re-dispatches a lane every hour, defeating the 24 h rule. The signal: the receipt's `effective_mode` reads `timer` and the refusal names the gate that stopped it (`rule 6`, `post-void backoff`, `anti-runaway spacing`, `rule 3`).

- **The metric event at the critical level bypasses rule 6 ONLY.** The wrong move: read "95% should bypass" as "95% bypasses everything". The silent consequence: the anti-runaway backoff is skipped and a no-op lane re-dispatches every tick (the runaway this commission exists to stop). The signal: `effective_mode` reads `auto-critical`; the receipt names the backoff or spacing refusal when it is barred.

- **The cap-level trigger is UNCHANGED.** The wrong move: assume the cap path also got a bypass. The silent consequence: the 24 h rule is silently dropped at 90 % while operators believe it holds. The signal: the cap tick's receipt says `mode=auto` and any rule-6 refusal names the anchor's source and lane ref.

- **A single sample never dispatches — and at the critical level a ONE-MINUTE SPIKE NEVER STARTS A LANE.** The wrong move: read the 95 % threshold as "one sample above 95 % opens a lane". The silent consequence: a transient spike starts a destructive lane. The signal: the critical leg needs >= 2 contiguous breaching samples spanning >= `critical_sustain_s` (120 s) — at the default 60 s cadence that is THREE contiguous samples (at 0 s, 60 s, 120 s). A breach that clears before the window closes produces `level=none` and no lane.

- **A scheduler-spawned requester is FORCED to `timer` service-side, whatever it declares.** The wrong move: trust the request's declared `trigger`. The silent consequence: the hourly row (or any scheduled wake) mints a manual bypass and skips rule 6, spacing and the backoff. The signal: the receipt's `scheduler_spawned` reads `true` and `effective_mode` reads `timer`; the `spawn_view` carries the dispatch intent's `detected` / `source` / `system_key` / `is_backstop_row`. An unreadable instance row or an absent `dispatch_intent` leaves the DECLARED trigger honoured (the fail-open direction; the timer path is the strict one either way).

- **An unknown `trigger` is REFUSED, fail-closed.** The wrong move: coerce an unrecognised trigger to `manual` (the forgiving default). The silent consequence: a typo'd or invented trigger word becomes a bypass. The signal: the receipt's `result` reads `refused: unknown trigger '...' (fail-closed)` and `effective_mode` is empty. The tool's own schema (`Literal["manual","timer"]`) refuses it earlier still.

- **A `run_now` at a NON-BREACHING level mints an operator-override verdict — for BOTH `manual` AND `timer` requests.** The wrong move: assume a timer request at a quiet level is refused for want of a breach. The silent consequence: the hourly row silently stops reporting (the operator sees no receipt), or — worse — an operator concludes the watchdog "does nothing" and disables it. The signal: the receipt's `authorised_by` reads `operator-override` and `verdict.level` reads `below-cap`; `effective_mode` (`manual` vs `timer`) tells the two apart. The fences still apply in both — the override authorises the LANE, it does not bypass the census or the (timer-path) gates.

- **An operator override carries NO BREACH BY CONSTRUCTION — read `authorised`, not `sustained`.** The wrong move: treat `verdict.authorised == False` as "the evaluator did not authorise this". The silent consequence: an operator reads a manual dispatch as unauthorised when it was authorised by the override, and (the other way round) reads a forged verdict as authorised. The signal: `authorised` is True iff `(sustained or critical or authorised_by == "operator-override")` AND a live, bound, unexpired token is present — the override's marker stands in for the breach legs, and the token is still the evaluator's own one-shot mint (`VERDICT_TTL_S` = 600 s).

- **`verdict.relay` NOW MEANS "the critical leg fired" — the old meaning is superseded.** The wrong move: read `relay` as "relay-breach AND cap-sustained" (its pre-commission meaning). The silent consequence: a reader concludes the critical leg cannot fire before the cap leg, and under-estimates the critical path — or, worse, treats a `relay=True` as proof of a cap breach. The signal: the severity switch (`critical` vs `caution` in the alert rows) now follows the critical leg; the field that means "cap-sustained" is `sustained`.

- **The anti-runaway settle reads the lane's `Task.result` — and a MISS is a no-op, not a success.** The wrong move: treat an unreadable result as "the lane reclaimed something". The silent consequence: a lane that reclaimed nothing (or whose result never arrived) resets the no-op streak and the watchdog re-dispatches it. The signal: the tolerant parser is `json.loads` → embedded JSON object → bare `bytes_reclaimed` regex → `None`; a `None` classifies as `no-op`, the streak grows, and `status.spacing.last_outcome` reads `unknown` / `no-op`.

- **"Productive" is a MEASURED fact, not a caller's label.** The wrong move: let a lane's own report claim productivity. The silent consequence: a lane that reclaimed NOTHING (or whose result never arrived) resets the streak and the backoff, and the watchdog re-dispatches a lane that is still working. The signal: the classification is the MEASURED reclaim — `productive` iff the credited bytes are PRESENT and ABOVE ZERO and `actions_taken` is a non-empty list other than `["none"]`; a real reclaim of ANY size above zero (a 3 MiB reclaim with a real action) IS `productive`. **The no-op threshold is RETAINED but INERT** (its name, its managed key and its default are read by files outside the package, but since v0.33.21 it is NOT the productivity gate — THE KNOB BEING READABLE DOES NOT MEAN IT GATES).

- **The settle reaches THE LANE THE EFFECTIVE ANCHOR NAMES — the watchdog's own anchor row OR, failing that, the DISPATCH LEDGER.** The wrong move: settle any lane that happens to be a disk-cleanup job — or read the watchdog's own anchor table as the ONLY reach. The silent consequence: a lane dispatched by the front door, another Ari or a system wake freed real gigabytes that the ledger booked as nothing (the NULL WRITER — the house's only automated reclaim lever reads its own working lanes as idle). The signal: the settle reads the anchor table first (`disk_watchdog_lane_anchor`) and, when that table has NO row, falls back to the DISPATCH LEDGER — the newest in-window TERMINAL `job_queue_items` row whose commission's FINAL LINE carries `kind=<token>` from the actuation vocabulary (`storage.latest_dispatch_ledger_anchor`, `daemon/services/disk_watchdog/storage.py:837`; `daemon/services/disk_watchdog/service.py:1453` / `:1470` / `:1495`, `anchor_source="dispatch-ledger"`); the fallback NEVER writes an anchor row. An UNREADABLE result stays `unknown` (fail-closed toward the backoff), never a silent pass. The settled lane's ref is the state row's `disk_watchdog_lane_state.last_lane_ref` (the status view exposes the outcome and the streak, not the ref).

- **The settle is IDEMPOTENT per lane ref.** The wrong move: settle on every tick. The silent consequence: the streak doubles per tick (a 1-hour backoff becomes a 6-hour one after three ticks of the same lane). The signal: the state machine returns the stored state unchanged when `last_lane_ref` already equals the lane ref; `status.spacing.consecutive_noop_lanes` does not move for a re-observed lane.

- **Rule 6 takes the NEWEST of the ANCHOR ROW and the DISPATCH-LEDGER anchor.** The wrong move: read only the watchdog's own anchor table. The silent consequence: a `kind=disk-cleanup` lane dispatched by another dispatcher (front door, another Ari, a system wake) writes no anchor row, so the 24 h clock is sidestepped and a second lane runs. The signal: the refusal names its source (`anchor-row` or `dispatch-ledger`) and the lane ref; `status.anchors[].anchor_source` names the same. A read failure of EITHER source (anchor row or dispatch ledger) is BARRED fail-closed with the "anchor read failed" reason.

- **The dispatch-ledger anchor's TIME is the job row's `created_at` — never a terminal time.** The wrong move: anchor on when the lane finished. The silent consequence: a lane that ran for 23 h anchors the window at its END, and the effective 24 h window stretches to 47 h. The signal: the anchor view's `dispatched_at` is the row's creation stamp; the ledger read is bounded (terminal rows only, newest first, 500 rows, `created_at` inside the window).

- **The ledger side of rule 6 is KIND-FILTERED; the anchor-ROW side stays KIND-AGNOSTIC.** The wrong move: generalise the ledger rule to every reclaim family. The silent consequence: a `worktree-reclaim` lane's terminal row would bar a `disk-cleanup` lane on the same population — a change to the kind-agnostic window semantics for foreign families that this commission does not authorise. The signal: `status.anchors[]` reports the REQUESTED kind and the anchor's own kind separately (`kind` vs `anchor_kind`).

- **A LIVE same-kind lane is rule 3's business, not rule 6's.** The wrong move: extend rule 6 to live (non-terminal) ledger rows. The silent consequence: the 24 h window opens on a dispatch that never finished, and a failed dispatch's window never clears. The signal: the ledger read filters to TERMINAL rows (`done` / `dead`); a live lane is refused by the census with the "in flight" reason.

- **The critical human alert fires INDEPENDENTLY of the reclaim backoff.** The wrong move: gate the alert on the dispatch succeeding. The silent consequence: the human is never told about a critical disk precisely when the automatic lane is barred — the moment they are needed. The signal: the alert body carries the "what the evaluator did" line (`the metric path is dispatching a reclaim lane now` / `refused: <reason>`) and, when the gate is closed, the "automatic dispatch in backoff until <iso>" line.

- **The critical alert is rate-limited to once per 6 h — DURABLY.** The wrong move: rate-limit in memory. The silent consequence: a daemon restart re-alerts the human immediately (and the chat's own rate ledger then refuses the send, so the alert is LOST, not repeated). The signal: the `disk_watchdog_notice` ledger row (`kind=critical_human`); `status.critical_notice.last_notified_at` and `next_eligible_at` show the window.

- **The critical alert falls back to the BOARD when there is no chat binding — and also when the chat send FAILS.** The wrong move: assume "no binding" is the only board case. The silent consequence: a chat adapter that is down leaves the human with NO alert at all (the send failed and the board was never tried). The signal: the board card is tagged `disk-critical-alert` and is deduped against OPEN items carrying that tag; the notice row's `outcome` records the channel that actually carried it (`chat` / `board`).

- **The critical alert NEVER dispatches a lane, and the hourly row NEVER messages the human's chat.** The wrong move: have the alert lane (or the schedule row) also enqueue a reclaim lane. The silent consequence: the human-facing path becomes a dispatch path — the fences no longer stand between an alert and a destructive action. The signal: `human_alert.py` and `owner_tap.py` write notice rows and board cards only; the schedule row's payload says the daemon-side critical alert is the human channel.

- **The room relay is STATE CHANGE ONLY — a repeated state is a digest, never a re-post.** The wrong move: relay every tick's alert to the global system room. The silent consequence: the room floods with the same breach line every tick and the human stops reading it. The signal: `room_decision` reads `posted` only for a state change — a verdict transition (`resolved` on the way back), a dispatch, a refusal whose REASON changes (not the same anchor text each tick), a lane settled (bytes + outcome), a critical notice sent, a deleted-open alert above its threshold, an owner-tap run whose findings changed. The same state inside the window reads `skipped`; a persisting breach reads `digest` — at most ONE `[digest]` line per 30 min while it persists (`ROOM_DIGEST_INTERVAL_S` = 1800 s, a code constant in `alerts.py`, NOT a knob). The alert rows, the anomaly ledger, the watcher fan-out and the board cards keep recording EVERY tick — no data loss; only the room relay is throttled. The gate is IN-MEMORY: a daemon restart may re-post a persistent state once.

- **The owner tap attributes by EVIDENCE ONLY — three legs, tried in order.** The wrong move: guess an owner from a path shape or a timestamp. The silent consequence: the wrong instance is told to delete a file it never created — and a real owner's leftover is never cleaned. The signal: the finding carries its evidence (`holder-cgroup` — a LIVE `/proc` holder whose cwd/root/exe/fd points inside the entry and whose cgroup names the RAM-guard unit, resolved through the spawn registry; `spawn-path-hint` — a recorded bash-tool spawn whose privacy-safe `/tmp` path hints name the entry or its parent, inside the entry's creation window; `spawn-cwd` — a recorded spawn whose cwd lies under the entry, inside the same window). An entry with no evidence is `unattributed` and is listed for the human; it is never guessed.

- **The command-line attribution leg is RETIRED — it could never fire.** The wrong move: keep matching `command_sanitized` for the candidate path and read the leg as attribution coverage. The silent consequence: `command_sanitized` stores only the program token, so the leg matches nothing — 0 notices in the feature's first 24 h — while the tap looks like it owns a second path. The signal: the tap's `legs` counts name `holder-cgroup` / `spawn-path-hint` / `spawn-cwd` / `unattributed` only; an entry with no live holder and no recorded hint/cwd is unattributable BY DESIGN (entries older than the feature, non-bash-tool creators, commands that never named the path) and is listed for the human, never guessed.

- **The owner tap NEVER deletes anything.** The wrong move: treat the tap as a sweeper. The silent consequence: a file a live instance is still writing is removed under it. The signal: `owner_tap.py` only reads the filesystem and writes notice rows / board cards; the card is tagged `disk-owner-tap` and lists `attributed`, `owner-dead` and `unattributed` separately.

- **A dead owner gets NO notice.** The wrong move: notify a terminal instance. The silent consequence: a notice is enqueued for an instance that will never read it — a dead-end job in the queue for every stale artefact. The signal: the finding's outcome reads `owner-dead` and the entry is listed on the board card instead.

- **The owner tap is rate-limited twice — once per population (600 s) and once per owner (6 h).** The wrong move: treat the scan interval as the only limit. The silent consequence: one instance's leftover produces a notice every scan. The signal: `skipped_reason` reads `scan-interval` (the population scan was too recent) and a per-owner finding reads `rate-limited`.

- **The owner-notice toggle is NOT a service kill switch.** The wrong move: read `limits.disk_watchdog_owner_notice_enabled=false` as "the watchdog is off". The silent consequence: an operator believes the watchdog is disabled while the sampler, the evaluator and the dispatch path keep running. The signal: the watchdog's arm stays the startup env (`ENSEMBLE_DISK_WATCHDOG_ENABLED`); the K4(a) static pin keeps the allowlist EXPLICIT and SINGULAR, and the status surface still shows `verdict` / `spacing` / `anchors` while the tap is off.

- **The hourly row REPORTS unless it can dispatch.** The wrong move: have the wake always call `run_now`. The silent consequence: the row manufactures refusals every hour (noise in the alert stream) and — worse — teaches an operator that a refusal is normal. The signal: the row's payload names the exact conditions (`census counts empty`, `every anchors[].admissible is true`, no anchor blocking, not in backoff) and says REPORT ONLY otherwise.

- **At the critical level the hourly row makes NO run-now request.** The wrong move: let the hourly row request a run at the critical level. The silent consequence: the metric path (which owns the critical bypass) and the hourly path both open lanes for the same breach. The signal: the row's payload says "the metric path owns that bypass and dispatches immediately".

- **The deleted-but-open estimate is a LOWER BOUND whenever an entry could not be sized.** The wrong move: read the byte total as exact. The silent consequence: an operator concludes the held-open space is small while the biggest holder's size was unreadable. The signal: the scan carries `sized_entries` / `count_only_entries` / `lower_bound`, and the alert line says "at least" when any entry was count-only.

- **A scan that cannot run is UNAVAILABLE, never 0.** The wrong move: render a failed `/proc` scan as `0 bytes`. The silent consequence: the one signal that would explain a full disk with an unchanged `du` reads as "nothing held open" exactly when it could not be measured. The signal: `available: false`, `deleted_open_bytes: null`, and the alert line `deleted-but-open estimate UNAVAILABLE: <error>`.

- **The deleted-open path is NOTIFY-only.** The wrong move: treat the named holders as targets to clean. The silent consequence: an fd is closed (or a process signalled) under a live instance still writing through it. The signal: the module only reads `/proc` and only enqueues a notice (one per holder path per owner per 6 h, the shared owner-tap ledger); it never kills, signals, closes an fd or deletes.

- **`limits.disk_watchdog_deleted_open_alert_bytes` gates ONE line, not the estimate.** The wrong move: read a below-threshold estimate as "not reported". The silent consequence: an operator waits for the threshold line and misses the estimate already in the alert. The signal: the estimate line always renders; only the extra "exceed the alert threshold" line is gated (default 2 GiB, SYSTEM-locked like its thirteen siblings).

- **The thresholds are SYSTEM-locked, and "can't disable" also means "can't neuter".** The wrong move: raise `cap_ratio` to `0.99` (or set `relay_ratio` below `cap_ratio`) to quiet the lane. The silent consequence: a threshold that never fires is the same act as cancelling the protected lane — the watch is silently disarmed while the schedule row still reports "armed". The signal: the write is REFUSED (`SYSTEM_SETTING_READ_ONLY`); a cross-key ordering violation degrades the config to NEUTRAL (fail-closed dispatch, fail-open alert) instead of arming a nonsense ladder.

## 5. Verification & probe

The scoped test commands (run from the repo root; never the whole suite — a whole-tree run is the tester's leg):

```
python3 -m pytest tests/unit/services/disk_watchdog -q
python3 -m pytest tests/unit/services/test_system_locked_settings_unit.py -q
python3 -m pytest tests/unit/services/test_system_schedules_registry.py -q
```

What each proves, and what an UNRUN check means:

- `tests/unit/services/disk_watchdog/test_trigger_matrix.py` — the matrix cases M1–M6 (manual), T1–T6 (timer), C1–C4 (metric-critical), A1–A3 (cap). An unrun matrix means the trigger semantics are UNVERIFIED at that tree — the refusal paths are silent when they do not fire.
- `tests/unit/services/disk_watchdog/test_lane_state.py` — the outcome state machine (B1 doubling + cap, B2 reset), the tolerant parser and the idempotence.
- `tests/unit/services/disk_watchdog/test_census_anchor.py` — the dispatch-ledger anchor (AC1).
- `tests/unit/services/disk_watchdog/test_human_alert.py` — HA1 (chat), HA2 (6 h limit), HA3 (board fallback).
- `tests/unit/services/disk_watchdog/test_owner_tap.py` — OT1 (holder → instance), OT2 (path-hint / cwd → instance), OT3 (unattributed), OT4 (per-owner rate limit).
- `tests/unit/services/disk_watchdog/test_k4a_static_pins.py` — the authoriser rule, the forbidden-token pins and the singular owner-notice allowlist.
- `tests/unit/services/test_system_locked_settings_unit.py` — the locked-key count (13) and the managed-keys census (42).
- `tests/unit/services/test_system_schedules_registry.py` — the 13-key threshold table and the hourly row's honest payload.

The RUNTIME probe (the live proof, in this order):

1. `disk_watchdog_status` — read `verdict.level`, `verdict.critical`, `verdict.authorised_by`, `spacing.*`, `post_void_backoff_until`, `owner_tap.*`, `critical_notice.*`, `anchors[].anchor_source`, `census.counts`. A `verdict.level` of `none` with `critical_notice.last_notified_at` empty is the quiet state; it is NOT a fault.
2. `disk_watchdog_run_now(reason="<why>", trigger="manual")` — the receipt proves the mode resolution (`trigger`, `effective_mode`, `scheduler_spawned`, `authorised_by`) and the gate that refused it, if any.
3. A dispatch that is REFUSED is a design outcome, not an error — the receipt names the gate. Only a refusal with NO named reason is a defect.

A skipped probe is an open risk, not a pass: the watchdog's refusals are quiet by design (a lane that never fires produces no alert).

## 6. Evidence discipline

The evidence the feature leaves behind, and where:

| Surface | What it carries |
|---|---|
| `disk_watchdog_sample` | the sampled TRUE used ratio + available bytes (the ring + the table; the ring is re-seeded at arm) |
| `disk_watchdog_lane_anchor` | the rule-6 reservation: `kind`, `population`, `dispatched_at`, `lane_ref` — written BEFORE the enqueue (the reservation), stamped with the real lane ref after, DELETED on a failed dispatch |
| `disk_watchdog_backoff` | the post-void retry backoff's `until_ts` (restart-durable) |
| `disk_watchdog_lane_state` | the anti-runaway state: `consecutive_noop_lanes`, `last_lane_ref`, `last_outcome`, `last_reclaimed_bytes`, `next_auto_dispatch_at` |
| `disk_watchdog_notice` | the durable rate-limit ledgers: `kind=critical_human` (per population) and `kind=owner_tap` (per owner instance) |
| `bash_spawn_path_hints` | the privacy-safe `/tmp` path hints recorded with each bash-tool spawn (one row per spawn, written with the spawn row): absolute `/tmp` path tokens from the command string + the exec's cwd when it lies under `/tmp`; never env values, never file contents; capped at 16 tokens × 256 chars |
| `disk_watchdog_alert` | the alert rows (dispatched / refused / config-degraded / critical human / owner tap) with their payload — including the per-emission `room_decision` (`posted` / `digest` / `skipped` / `muted` / `failed` / `unavailable`) and the owner tap's per-leg `legs` counts |
| `job_queue_items` + `message_queue` | the dispatch ledger the rule-3 census and the rule-6 ledger anchor read |
| `instances.metadata["dispatch_intent"]` | the scheduler-spawn signal the service-side mode resolution reads |
| the board | the fallback surfaces: cards tagged `disk-critical-alert` and `disk-owner-tap` |

Deliberately NOT recorded: the raw chat destination (only the `target_hash` and the `source_id` are stored), the environment, the raw argv of a spawn (only the privacy-safe `/tmp` path hints are recorded — §4), and the CONTENT of a reclaim beyond the `bytes_reclaimed` / `actions_taken` metrics the lane reports. The notice payload keeps a truncated copy of the alert text (2000 chars) — the provenance is content-free, not value-free.

The "nothing happened" troubleshooting path (the feature ships inert most of the time):

1. `status.armed` is `true` and `status.verdict` is `None` ⇒ the evaluator has never run a tick (the sampler has no sample yet) — read `status.sampler.last_error` and `status.sampler.running`.
2. `status.sampler.running` is `false` ⇒ the sampler thread is not up; the arm env is the switch.
3. `status.verdict.config_valid` is `false` ⇒ the NEUTRAL posture: the destructive trigger is refused (fail-closed) and the alert path still works (fail-open). Read `status.config.invalid_reason`.
4. `status.spacing.in_backoff` is `true` ⇒ the anti-runaway gate is closed; `status.spacing.reason` names the deadline and the streak.
5. `status.post_void_backoff_until` is in the future ⇒ the last lane FAILED and the retry is deliberately delayed (15 min).
6. `status.anchors[*].admissible` is `false` ⇒ rule 6; `status.anchors[*].anchor_source` names which source won, and `status.census.counts` names the live lanes.

## 7. Rollback

The schema delta is **additive**: two new tables (`disk_watchdog_lane_state`, `disk_watchdog_notice`) with their own migration files. The old binary coexists with the new schema (it references neither table), so a rollback needs no operator act beyond re-deploying the old release. The cost is **fix-loss-only**: the lane-state rows and the notice ledgers survive the rollback but are not read by the old binary — they become inert history (and the old binary's `create_all` leaves them alone).

Two things do NOT roll back with the code:

- The hourly row's payload converges ON THE NEXT BOOT (the seeder writes `expected_config()` onto the existing row by system key). Rolling the code back does not restore the old payload text unless the old seeder runs again — and the old seeder WILL restore it, because it owns the row's shape.
- The rule-6 anchors already written stay in `disk_watchdog_lane_anchor` and keep barring the window. A rollback does not clear them (they are DB rows, not code).

## 8. First real use

Has not happened yet. This guideline is written against the branch `feature/disk-cleanup-v2` (the commission's landed code, NOT merged and NOT promoted). The lane must not be relied upon until the feature is merged, staged and promoted, and the live install has run at least one full cycle (a sample, a verdict, a dispatch and a settle). The first live use, when it happens, must be recorded here: what it proved, and what surprised.

## 9. Status

**Status: landed on integration branch** (2026-12-26). Code effective only with the NEXT release; the only piece with effect TODAY is the head-row cure (a DB act performed by a curator). Written by the `disk-cleanup-v2` commission's W15 documentation lane against the branch `feature/disk-cleanup-v2` (base `6d61f644`, branch tip `7466df61`). Every factual claim in §2–§4 was re-derived from the code in this tree, not from the design document; the design-vs-code differences are listed in the commissioning report and are the reviewer's to adjudicate.

Gaps, marked honestly:

- §8 (first real use) is UNVERIFIED — the feature has never run in production.
- The status-surface field names in §5/§6 were reconciled against `daemon/services/disk_watchdog/service.py` at commit time; a concurrent edit to that file can rename a field (the service is under active development in this commission).
- The numeric bounds in §3.2 were taken from the settings registry (`MANAGED_KEYS`) and the constants; a later registry change moves them (the registry is the one truth).

## 10. Source-of-truth pointers

- Runbook: `docs/runbooks/disk-watchdog.md`
- Planning: `.agents/shared/planning/disk-cleanup-v2/design.md`, `.agents/shared/planning/disk-cleanup-v2/plan.md` (W15 = this document)
- Trigger matrix + fences: `daemon/services/disk_watchdog/fences.py` (`DISPATCH_MODES`, `pre_dispatch`, `check_lane_window`, `_rule6_reason`, `_backoff_reason`, `_spacing_reason`), `daemon/services/disk_watchdog/service.py` (`run_now`, `_scheduler_spawn_view`, `follow_through`, `_on_sample`)
- Evaluator / level model: `daemon/services/disk_watchdog/evaluator.py` (`ReclaimVerdict`, `authorised`, `mint_operator_override`, `evaluate`)
- Anti-runaway state: `daemon/services/disk_watchdog/lane_state.py` (`record_outcome`, `parse_reclaimed_bytes`, `classify_outcome`, `gate_reason`), `daemon/services/disk_watchdog/storage.py` (`latest_reclaim_lane_anchor`, `read_lane_state`, `latest_notice`)
- Critical alert: `daemon/services/disk_watchdog/human_alert.py` (`emit_critical_alert`, `resolve_user_chat_binding`)
- Owner tap: `daemon/services/disk_watchdog/owner_tap.py` (`scan_tmp_entries`, `attribute`, `run_owner_tap`)
- Tool surface: `daemon/tools/disk_watchdog.py` (`disk_watchdog_run_now`, `disk_watchdog_status`)
- Hourly row: `daemon/services/system_schedules/registry.py` (`_disk_watchdog_backstop_member`)
- Settings chain: `daemon/constants.py` (defaults), `daemon/config.py` (`LimitsConfig`), `daemon/services/settings_service.py` (`MANAGED_KEYS`), `daemon/services/disk_watchdog/config.py` (`KEYS`, `WatchdogConfig`), `daemon/services/system_locked_settings.py` (the prefix lock)
- Tests: `tests/unit/services/disk_watchdog/test_trigger_matrix.py`, `test_lane_state.py`, `test_census_anchor.py`, `test_human_alert.py`, `test_owner_tap.py`, `test_k4a_static_pins.py`; `tests/unit/services/test_system_locked_settings_unit.py`; `tests/unit/services/test_system_schedules_registry.py`
- No board item: the commission is tracked in the repository planning directory above.
