# Runbook: the disk-watchdog lane settle — how a lane's report becomes credited bytes

**Scope.** The settle credit path
(`daemon/services/disk_watchdog/service.py` `_check_lane_outcome` →
`_settle_completed_lane` → `lane_state.py`), the anchor requirement that
gates it, and the two ways an authorised lane supplies that anchor. The
trigger matrix, the fences and the operator procedure live in
`docs/runbooks/disk-watchdog.md`; this runbook covers ONLY the credence
side (what books the bytes once a lane has run).

**The defect this documents.** The settle is anchor-gated:
`_check_lane_outcome` reads `storage.latest_anchor(engine, population)`
and takes the anchor's `lane_ref` — and that anchor row is written only
by the watchdog's own dispatch (the rule-6 anchor reservation in
`actuation.py` — `Fences.record_anchor(kind, "")` before the awaited
enqueue, stamped with the real reference after it lands). A lane
dispatched ANY other way — front door, another Ari, a system wake —
freed real gigabytes that the ledger booked as nothing: a NULL WRITER.
There are now two documented, minimal cures (§4).

---

## 1. The credited path, step by step

The settle runs on the sampler thread inside the tick
(`DiskWatchdogService._check_lane_outcome`). For the lane named by the
effective anchor, in order:

1. **The anchor gate.** `storage.latest_anchor(engine, population)`
   returns the newest `disk_watchdog_lane_anchor` row for the
   population (`host:<mount>`). No row ⇒ step 1b. A row whose stamp is
   older than `LANE_WINDOW_S` (24 h, naive-UTC compare) ⇒ the lane is
   out of window; nothing settles.
   **1b. The dispatch-ledger fallback.** When the anchor table has no
   row, `_dispatch_ledger_anchor_fallback` reads the DISPATCH LEDGER —
   `storage.latest_dispatch_ledger_anchor` over the actuation anchor
   vocabulary (`ANCHOR_KINDS` = `disk-cleanup`, `worktree-reclaim`,
   `stage-tree`): the newest TERMINAL `job_queue_items` row (state
   `done`/`dead`, not soft-deleted) inside the same 24 h window whose
   commission's FINAL LINE matches the frozen `kind=<token>` grammar.
   The view it returns is lightweight (`id=None`, `kind` from the row's
   own token, `lane_ref` = the job id, `dispatched_at` = the row's
   `created_at` — the DISPATCH moment, never a terminal time). It never
   writes a row.
2. **The lane read.** The JobItem is read through the daemon's OWN
   repositories. `dead`, or `done` with a discriminated non-completed
   `terminal_reason` (or a legacy row with `failed_at`) ⇒ FAILED
   branch: the anchor row (when one exists) is VOIDED, the post-void
   backoff is written, a CRITICAL alert fires, and the lane state
   records `failed`. A ledger-anchored lane has no row to void — the
   alert says so. `queued`/`active` ⇒ the anchor stands (a stall past
   `LANE_STALL_S` alerts once). `done`/`completed` ⇒ step 3.
3. **The result read.** `_read_lane_task_result(lane_ref)` reads the
   lane's `Task.result` (manager task repo first, in-process session
   fallback) and unwraps the envelope
   `{"success": true, "message_id": …, "content": "<agent text>"}` to
   the agent's final text. Unreadable ⇒ `unknown` (fail-closed toward
   the backoff — never a silent pass).
4. **The typed detectors, in precedence order** (all in
   `lane_state.py`): `classify_self_check_stop` (a STEP-0
   `stale_delivery` / `no_rm_batch` stop — the lane RAN NOTHING: the
   anchor is voided by lane_ref, outcome `self-check-stop`, exponential
   backoff + K2 row), then `classify_removed_nothing` (the close gate
   retired no tree — outcome `removed-nothing`, same release), then
   step 5.
5. **The parse.** `lane_state.parse_reclaimed_bytes(content)` reads the
   PD-4a metrics block (the whole text as JSON → a fenced ```json
   block → the first embedded JSON object → the bare regex). The credit
   precedence (`lane_state.py` PD-4a split):
   - `bytes_deleted` alone → that figure (`bytes_archived` ignored);
   - `bytes_reclaimed` + `bytes_archived` → `bytes_reclaimed −
     bytes_archived` floored at 0 (`bytes_reclaimed` is the INCLUSIVE
     sum, deleted + archived);
   - `bytes_reclaimed` alone (legacy) → the figure VERBATIM
     (uncorroborated-but-credited — failing closed would classify every
     productive lane as a no-op; the residual is named, not hidden);
   - `bytes_archived` alone → 0 (archived bytes are NEVER a reclaim —
     a same-filesystem move frees zero bytes).
6. **The v0.33.17 stage-tree fallback.** Only when PD-4a found NOTHING
   and the lane's kind is `stage-tree`:
   `stage_tree_leg.parse_stage_tree_receipt(content)` supplies
   `bytes_freed` and the retired paths. Unchanged by the ledger
   fallback — it keys on the kind, which the ledger view carries.
7. **The classify.** `lane_state.classify_outcome(reclaimed, actions,
   noop_threshold_bytes=…)` — **the no-op threshold is RETAINED but INERT:**
   its name, its managed key and its default are read by files outside
   this package, but since v0.33.21 the byte floor is NOT the
   productivity gate — the old downgrade of a sub-1 GiB reclaim is GONE,
   and a real reclaim of any size above zero IS productive. **THE KNOB
   BEING READABLE DOES NOT MEAN IT GATES.** The rule itself:
   `productive` iff the credited bytes are PRESENT and ABOVE ZERO and
   `actions_taken` is a non-empty list other than `["none"]`; anything
   else (missing block, zero figure, empty action list) is `no-op`.
8. **The record.** `lane_state.record_outcome(...)` upserts the
   population's `disk_watchdog_lane_state` row: a productive lane
   resets the streak and arms the minimum-spacing deadline; a no-op /
   failed / unknown / stopped lane grows the streak and doubles the
   exponential backoff (capped). The write is IDEMPOTENT per
   `lane_ref` — a second observe of the same lane settles nothing.
   `productive`/`no-op` additionally emit the once-per-lane SETTLED
   alert (room `settled`).

## 2. The anchor requirement

The settle only ever looks at the LATEST lane for the population — the
one the effective anchor names. The anchor requirement is satisfied by
EITHER source, checked in this order:

1. **The anchor row** (`disk_watchdog_lane_anchor`) — written by the
   watchdog's own dispatch, or by an authorised external dispatcher
   (§4.1).
2. **The dispatch-ledger row** (`job_queue_items`) — no row needed;
   the lane is discovered from its own terminal job row (§4.2).

Both sources apply the same 24 h window and the same
dispatch-moment stamp rule. The fence's rule-6 gate
(`Fences.check_lane_window`) already reads BOTH sources (newest wins)
before any dispatch; the settle fallback makes the CREDENCE side match
what the FENCE side already sees. No fence is weakened: the window, the
void-streak cap, the ownership/liveness gates and the PD-4a-first
credit order are untouched.

## 3. Reading the state (operators)

```
# the lane state row (what the settle booked)
SELECT population, consecutive_noop_lanes, last_lane_ref, last_outcome,
       last_reclaimed_bytes, next_auto_dispatch_at
FROM disk_watchdog_lane_state;

# the anchor rows (source 1)
SELECT id, kind, population, dispatched_at, lane_ref
FROM disk_watchdog_lane_anchor ORDER BY dispatched_at DESC LIMIT 5;

# the dispatch ledger rows (source 2 — terminal lanes carrying a kind token)
SELECT job_id, admission_state, terminal_reason, created_at, message
FROM job_queue_items
WHERE admission_state IN ('done','dead') AND deleted_at IS NULL
  AND message LIKE '%kind=%'
ORDER BY created_at DESC LIMIT 10;
```

`last_outcome='productive'` with a real byte figure is the credited
settle; the settled alert (severity `caution`, room `settled`) names the
lane, the outcome and the credited bytes.

## 4. Supplying the anchor — exactly how an authorised lane does it

### 4.1 The anchor row: `actuation.anchor_external_lane`

The one-call supply path for an authorised dispatcher (a front-door
lane, an Ari-dispatched sweep, a wake path) that knows the job id:

```python
from daemon.services.disk_watchdog.actuation import anchor_external_lane

anchor_id = anchor_external_lane(
    engine,                      # the daemon's own engine (manager.engine)
    kind="disk-cleanup",         # MUST be in ANCHOR_KINDS (the actuation vocabulary)
    lane_ref="<job_id>",         # the REAL job id of the dispatched lane
    population="host:/",         # the rule-6 population: host:<mount>
)
```

- `kind` MUST be one of `ANCHOR_KINDS` (`disk-cleanup`,
  `worktree-reclaim`, `stage-tree`); `lane_ref` MUST be the real
  non-empty job id; `population` MUST be `host:<mount>` — exactly what
  `Fences.population()` reads. Any miss refuses the write (returns
  `None`, writes NOTHING — fail-closed).
- The row is the same table, shape and stamps the internal dispatch
  writes, so the settle treats the lane as first-class from the next
  tick on.
- The row CLAIMS the 24 h rule-6 window: while it stands, the
  watchdog's own dispatch for the same population is barred (that is
  rule 6 working — one lane per population per day, whoever dispatched
  it).
- If the dispatch then FAILS to land, void the reservation:
  `storage.void_anchor(engine, anchor_id)` — no live anchor survives a
  failed dispatch. For an awaited enqueue, the reservation-then-stamp
  pattern is the internal one (`Fences.record_anchor(kind, "")` before
  the await, `storage.update_anchor_lane_ref(engine, anchor_id,
  lane_ref)` after it lands).

### 4.2 No row at all: the dispatch-ledger path

A lane dispatched by any writer is ALREADY discoverable when its
commission ends with the typed token line — the same grammar the rule-6
fence and the one-lane census already parse:

- the commission message's FINAL LINE is exactly `kind=<token>` with
  `<token>` in the frozen vocabulary (`disk-cleanup`,
  `worktree-reclaim`, `stage-tree`) — nothing before or after it on
  that line (a backticked or mid-sentence mention does NOT count);
- the job row reaches a TERMINAL admission state (`done`/`dead`) and is
  not soft-deleted;
- all inside the 24 h window from the row's `created_at`.

The watchdog's own `build_commission` already appends this line, so its
lanes qualify by construction; a front-door dispatch that appends the
same final line qualifies too. The settle then credits the lane through
step 1b without any anchor row.

**Which path to use.** Prefer §4.1 when the dispatcher knows the job id
at dispatch time (strongest credence: the row carries the dispatch
moment explicitly and voids cleanly on failure). Use §4.2 when the lane
is dispatched by a writer that cannot call the daemon's storage layer —
the token line is plain text in the commission.

## 5. Unchanged contracts (do not "fix" these here)

- The PD-4a credit order stays FIRST (`bytes_deleted` →
  `bytes_reclaimed − bytes_archived` → legacy-verbatim → archived-0);
  the stage-tree receipt fallback stays SECOND and only for
  `kind=stage-tree`.
- `lane_state.classify_outcome`'s signature and outcome vocabulary are
  frozen (`productive`, `no-op`, `failed`, `unknown`,
  `self-check-stop`, `removed-nothing`).
- ARCHIVED bytes are never credited; a legacy-only
  `bytes_reclaimed` is credited verbatim and stays uncorroborated.
- No fence is weakened: the 24 h window, the void-streak cap, the
  one-lane census, ownership/liveness gates all apply exactly as
  before.
- The lane skill's own contract lives in
  `agents/maintenancer/skills-template/lane-disk-sweep.md`
  (`Contract` → "Settle credit"): `metrics.bytes_reclaimed` present
  even when zero, the split keys for a corroborated figure, and a
  NON-EMPTY `actions_taken` for a productive settle.
