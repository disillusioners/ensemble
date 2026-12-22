# HANDOFF-v2 — "Ari Room delivery truthfulness v1"

Lane: sonic-developer · Task: ari-room-delivery-truthfulness · Commissioned by the front door
(c0bf0f34) for the Emperor, 2026-12-21. Board: wi-24f01aa2. Anomaly: a5a7364f.

Branch `feature/ari-room-delivery-truthfulness` · base `45376a676877011bf06fffaa61e252ae08e8897f`
(origin/latest at plan-open) · merged tip `a6a813c69f6b3d8b263a3a2227fedf16a1183a2a` (the handoff commit and the final version bump sit on
top of it). Release slot **v0.32.124**; version 0.32.123 -> 0.32.124 by the house
`scripts/bump_version.py patch` (4-file version fileset).

THE SLOT MOVED TWICE UNDER THIS LANE (a release-slot race with the ba-agent
lane, recorded here rather than hidden). v0.32.122 was free when the plan was cut
and this lane's first bump took it — but the ba-agent lane's fix round then
bumped and PUSHED v0.32.122; `origin/latest` moved twice under this lane
(49ec0ae1b -> 04337ad8d -> df79688c6), and the ba-agent lane then took and
pushed v0.32.123 as well. Every move was handled the house way: `git fetch
origin latest`, verify the moved commits touch none of this lane's files, merge
--no-ff, re-run the gates, re-cut the version, never a force-push, never a
force-updated tag. This lane's slot is therefore v0.32.124 (verified free on
origin immediately before the push).

STAGE ONLY. No live promote, no daemon restart, no config flip — the Emperor's 3-factor nonce
ceremony owns the flip.

## Files touched across modules

Six production files and ten test/fixture files. The union across the four modules, grouped by
owner (one writer per file; no file is owned by two modules):

- **room-liveness-core** (slot 1) — `daemon/services/room_revive.py` (NEW),
  `daemon/repositories/room/repository.py`, `daemon/repositories/room/service.py`,
  `tests/unit/repositories/test_room_liveness_core.py` (NEW)
- **room-interrupt-lanes** (slot 2) — `daemon/services/room_delivery.py`,
  `tests/unit/services/test_room_interrupt_lanes.py` (NEW),
  `tests/unit/services/test_room_delivery.py`,
  `tests/unit/services/test_room_delivery_refactor_pins.py`
- **room-for-you-block** (slot 3) — `daemon/services/joined_room_context.py`,
  `tests/unit/services/test_joined_room_for_you.py` (NEW),
  `tests/unit/services/test_joined_room_context.py`,
  `tests/unit/services/test_context_module_split.py`
- **room-author-feedback** (slot 4) — `daemon/tools/room.py`,
  `tests/unit/tools/test_room_post_author_feedback.py` (NEW),
  `tests/unit/tools/test_room_tools.py`,
  `tests/unit/tools/fixtures/module_level_inputs_c_base.json` (the "room" entry only)
- **release version fileset** (not a module) — `daemon/__init__.py`, `pyproject.toml`,
  `tests/test_api.py`, `uv.lock`

NOT touched by this lane: any agent prompt file, any `.prompt-artifacts.sha256`, any router or
`daemon/api.py`, any migration, and no file under `scripts/` (so the executor-family census
requirement does not apply to this lane — verified: zero `scripts/**` paths in the lane diff).

## What changed

**The defect, reproduced on the live nest (read-only, `ensemble_prod`, room
70212319-32b5-4562-9ce4-de16f96805d7):**
- 215 membership rows, 15 seats with ACTIVE membership. Crosstab of membership state vs instance
  status: `completed|active` = 12 seats, `idle|active` = 2, `running|active` = 1,
  `no instance row|active` = 1. **12 of 15 "active" members are terminal** — membership is not
  liveness.
- 32 `task_proposal` bounce rows: **31 with trigger `addressed_terminal`** (the `to:` route path),
  1 with `tag_terminal`. On 2026-12-21 alone: 37 messages + 15 proposals + 3 decisions — 27% of
  the day's room rows were bounce noise.
- The room's only `@` in all 518 rows (seq 501) targeted a seat whose last turn had ended
  **0.28h (17 min)** earlier — and it STILL bounced (seq 502). That same seat was addressed four
  more times over the next 4h (target ages at post time 0.28h / 1.73h / 2.68h / 4.16h) — every
  one a bounce. After the bounce the sender waited ~50 min and ran its own claim-guarded lane on
  the addressee's files (seq 505-511): the cross-seat overlap the Emperor saw.

**I1 — `@seat` / `tag:<t>` IS AN INTERRUPT.** The tagged lane's terminal branch became a
classification, not a verdict. The target's liveness is read from the durable substrate
(`instances.last_activity_at` + the supersession record) and classified by ONE pure function
(`room_revive.classify_member`): live -> today's behaviour unchanged; sleeping -> REVIVE-ON-SEND,
with the row injected; gone (old or unknown age) -> today's bounce, but the outcome now carries
the seat's state and last-turn age. Four guards, first refusal wins: the kill-switch, the
supersession fence, a KNOWN age, the per-seat rolling-hour budget. Any refusal falls through to
the GONE behaviour, so the row is never lost.

**I2 — `to:seat` IS A ROUTE AND NEVER WAKES ANYONE.** The addressed lane's terminal bounce is
**removed** (that mint was the source of 31 of the room's 32 proposal rows). A route to a sleeping
or gone seat is not an error: no proposal row, no parent notice, no wake. The row is held for the
addressee and surfaces through the durable "waiting for me" projection and `room_read`; the author
gets a WARNING in the tool response naming the addressee and its state.

**I3 — NOTHING IS LOST OR DUPLICATED.** Every row stays in the log. "Waiting for me" is derived
DURABLY: a row is pending for a member iff (tagged OR addressed) contains that member's name AND
`seq` exceeds BOTH of that member's cursors AND it is not that member's own post. It is the
COMPOSED projection of the existing boot substrate (same tables, same cursor pair) — no second
scheduler, no second queue. This also closes POK `gc-boot-01-addressed-rows-never-derive`: the
boot substrate only ever derived TAGGED rows, so addressed-only rows never entered the delivery
set.

**I4 — THE `[TEAM ROOM]` BLOCK IS HONEST AND PERSONAL, AND IT DID NOT GROW.** It now leads with
`FOR YOU: n routed · m interrupts since seq <cursor>` (one bounded, escaped, flattened line per
pending row); the shared RECENT digest no longer lets a `task_proposal` eat a shared slot (a
bounce belongs to its author); the unread count excludes the member's own posts; the roster renders
every seat's REAL liveness (live / sleeping / gone) with the gone seats collapsed to a count.

  MEASURED BEFORE / AFTER on the same live-shaped fixture (15 active seats = 2 live / 4 sleeping /
  8 gone + the caller, 518 log rows, cursor 515, 3 unread of which 2 are the caller's own):
  **1265 chars / 316 est-tokens -> 1253 chars / 313 est-tokens (12 chars SMALLER, 3 tokens
  smaller).** The block went from `ROSTER: gone-0, gone-1, ... live-0, live-1, sleep-0 ...` with
  `unread 3` to `ROSTER: live: live-0, live-1, c0bf0f34 (owner) · sleeping: sleep-0, sleep-1,
  sleep-2, sleep-3 · +8 gone` with `unread 1`. The FOR-YOU section's budget is reserved FIRST and
  the digest body shrinks to pay for it.

**I5 — A SUPERSEDED CHAT-BOUND INSTANCE IS NEVER REVIVED.** The revive path reads the dedicated
supersession record (row existence on `instance_supersessions.predecessor_instance_id`, the house
fence semantics) and refuses with reason `superseded` before any wake. A seat whose age is
unknown is treated as GONE (fail-closed), so an unmeasurable seat is never woken.

**I6 — BACKWARD COMPATIBLE.** No row kind, table, column or route changed. The new fields are
additive: the outcome dicts gained liveness / last_turn_at / age_seconds / revived / reason /
options / warning; the tool response gained ONE top-level `delivery` key; the ten existing
`room_post` response keys are byte-identical. No frontend surface changed (no router or
`daemon/api.py` touched). The only behavioural change to row kinds is that NO NEW
`addressed_terminal` proposals are minted — historical rows stay readable and `room_task_decision`
still works on them.

**DESIGN DECISIONS AND THE CHOSEN DEFAULTS, WITH THEIR EVIDENCE.**
- **Revive window 6h (`ROOM_REVIVE_WINDOW_SECONDS = 21600`) — OVERRULES the prior 2h.** The one
  observed `@` hit a seat idle 17 minutes and still bounced, and the same seat was addressed
  across a 4.16h span, so a 2h window would STILL bounce two of those four attempts. 6h covers 12
  of the 15 completed-target routes (2h covers 10 of 15) while still excluding a route target that
  was 22.9h old at post time; a 24h window would revive a seat gone since yesterday.
- **Budget 3 revives per seat per rolling hour** (the prior kept). At most 4 attempts hit one seat
  in 4h and exactly ONE of them was an `@` — the budget must not starve a real interrupt.
- **Kill-switch `ENSEMBLE_ROOM_REVIVE_ON_SEND_ENABLED`, default ON**, via the house
  `daemon._env_flag.env_flag_enabled` pattern (no `daemon/config.py` flag — a live lane may hold
  that sealed file). The switch, the window and the budget live in ONE new policy module, so the
  delivery lane, the roster and the tool share one decision.
- **ONE classifier, ONE truth.** The roster's live/sleeping/gone labels and the delivery lane's
  revive/bounce decision come from the same pure `classify_member`; they cannot disagree.
- **The revive bypasses the lane-(b) CAS on purpose.** `cas_instance_status_to_running` accepts only
  the non-terminal idle family, so a terminal seat misses it and falls straight back into the
  bounce; the revive calls the manager's `enqueue_message` directly (which transitions the seat
  terminal -> RUNNING and dispatches the turn).
- **The revive advances the DELIVERED CURSOR.** That is what makes the completion-gate re-attempt
  safe: without it the gate would re-derive the same row after the seat finishes and wake it again.
- **Boot stays MINT-ONLY.** A daemon restart must never wake a fleet of seats.
- **The roster renders liveness in GROUPS, not as a per-member suffix.** A literal per-member
  reading measured +9 chars over the before baseline — the size invariant would break. The group
  carries the state and every seat is still rendered with it.
- **Prompt cost, measured both ways.** The per-turn injected block SHRANK (-12 chars). The tool
  SCHEMA (a per-seat surface, not per-turn) GREW: the canonical warm-payload `room` entry went
  4474 -> 4669 chars (**+195**; `tagged` +105, `addressed_to` +90) and `CATEGORY_DOC` grew 62
  source chars. The blueprint token-cost lane (board wi-871d05f7) measures tool-schema cost on
  this exact surface and should re-measure it.
- **The warm-payload golden was re-blessed by the producer's owner only.** Our schema change moved
  the byte-for-byte fixture; the red was proven NOT pre-existing (the pin passes at the base) and
  the fixture's own history shows the room tool's producer re-blessing it at 19e4c68b1, ac8a2dca9
  and 50b548fe4. ONLY the "room" entry was rewritten (memoir / metrics / nest_report_read are
  byte-identical by sha256); inside it the tool count stayed 7, the names and key order are
  unchanged, and only the two description strings moved — no hoist drift.

## What is UNTESTED

- **PostgreSQL.** Every new statement was exercised on SQLite only (the house room harness). The
  PG dialect of the three new reads is unproven; `daemon/repositories/room/repository.py` compiles
  for both, but no PG execution happened in this lane (no PG reachable from this host).
- **The live room and the live daemon.** No live daemon or DB was touched beyond the read-only
  reproduction at the top of this document. No live boot, and no daemon-restart proof that the
  FOR-YOU rows survive a restart — the durability claim rests on `derive_pending_for_member`
  reading the same durable substrate, not on an observed restart.
- **The real wake inside the daemon.** `enqueue_message`'s terminal -> RUNNING auto-transition is
  exercised through a mock; the pin asserts the CALL, not the internals.
- **The FOR-YOU section with MANY pending rows.** The fixture has 2 pending rows, so the
  "…+N more waiting" marker and the counts-vs-rendered split never rendered. The >50-pending case
  (the derivation's own cap) and a member whose read cursor exceeds its delivered cursor (the
  binding cursor is the max) are also unexercised.
- **The full `tests/unit/services` suite (339 files).** The room-scoped sweep completed; the full
  suite hit a wall clock under fleet RAM contention and did not finish (the tester owns full
  execution). `ruff`/lint is not installed in the venv, so no lint pass ran.
- **The completion gate end-to-end** (a real seat finishing a turn with a pending tagged row) is
  exercised at unit level only.

## Known risks

- **The completion gate can now WAKE the member that just completed** (its last turn is fresh, so
  it classifies as sleeping). This is the intended reading of I1 and it is bounded by the 3-per-
  rolling-hour budget, but it IS a behaviour change on the gate. A member with several pending
  tagged rows can be woken up to the budget limit.
- **A failed wake spends a budget slot**: the budget is consumed before the enqueue attempt, so a
  failed wake costs the seat one revive.
- **One extra liveness SELECT per targeted member** (one per tagged/addressed target).
- **Three new room-scoped reads per room per turn** (the pending projection, one BULK liveness read
  for the whole roster, and the author's proposal scan). Bounded and per-room; never one query per
  roster member (that N+1 is a mutation-proven pin).
- **The header counts come from the 50-row derivation cap**: a member with more than 50 pending rows
  sees "50 routed" — an under-count, not a lie about what it shows. The header carries only two
  counts, so an author's own bounce proposal counts in the ROUTED bucket.
- **The author-scoped proposal scan covers only the room's NEWEST 50 rows**: an older unread bounce
  authored by the member is silently not counted, and the digest's lookback of 6 means a run of
  more than 6 consecutive proposals leaves the shared digest short of 3 rows.
- **A DECIDED bounce proposal can still read as "waiting"** in the author's FOR YOU. The scan
  selects by kind + author + cursor and I could find no filter excluding a proposal that already
  has a `task_decision` row. I raised this with the module's owner; the question was not answered
  before the release window closed, so it is carried here as an open residual. Mitigations that
  hold today: the decision row is visible in the shared digest, the proposal row is immutable, and
  the author's read cursor retires it when they read the room. The fix, when taken, is free — the
  decision rows are already inside the same scan window (filter by `source_message_id`, no new
  query, no block growth).
- **The FOR-YOU section is FIXED content in the budget**: 5 rows x ~150 chars can empty the digest
  body in a multi-room share. The section is kept and the digest body is not — the tight-budget pin
  stays true, but a reviewer should accept "RECENT (last 3 · unread N):" with nothing under it.
- **Two semantic changes a consumer could notice**: the unread number now excludes own posts (the
  intended live-defect fix), and the section ORDER changed (the roster now renders AFTER the
  digest). The guidelines constant still reads "the roster below" and no agent prompt file moved;
  grep found no daemon or agent code that parses the block's shape.
- **A caller mid-turn can read as "sleeping"** in its own roster (the classifier uses the last turn
  END). One truth with the delivery lane, but odd to the caller itself.
- **A room-store fault in any new read degrades to "room skipped"** (no block for that room) —
  the same posture as today.
- **The addressed lane's old spellings are gone from NEW rows**: `digest_only`, `parent_notice` and
  the `addressed_terminal` trigger no longer appear. Historical rows stay readable and
  `room_task_decision` still works on them; no new ones are minted.
- **One vocabulary token lives outside the policy module**: `REASON_REVIVE_FAILED = "revive-failed"`
  (delivery-side: the wake was attempted and the enqueue raised -> fall back to the bounce) is in
  `daemon/services/room_delivery.py`, because the policy module was frozen by contract. A later
  lane adding a reason token should decide whether it belongs there.
- **PRE-EXISTING RED, NOT OURS, NOT RE-BLESSED**: `tests/unit/services/test_context_module_split.py::test_context_messages_is_under_three_thousand_lines`
  — `daemon/services/context_messages.py` is 3515 lines at the base (the pin wants <= 3000). It was
  grown by the token-cost lane and that file is outside this lane's fence; this lane touched it 0
  times. It stays red for whoever merges it next (anomaly f1828dfc).
- **The fleet RAM admission wall** repeatedly refused bash/proc in this lane (anomalies e1a8abc6,
  c239f273) — a fleet condition, not a repo problem; this lane's own reservation was 0 throughout.

**POK SUPERSESSION NOTE.** POK `room-01-address-seats-by-liveness-not-roster` ("a front-door seat
reads completed whenever it is not mid-turn, so an @ to it bounces to the author and to: only
labels the row; roster active means member, not live") describes TODAY'S TRAP. It is superseded by
this change when it goes live: after it, an `@` to a recently-finished seat is REVIVED, a `to:`
route is HELD rather than bounced, and the roster carries each seat's real liveness. The other
room POK rows still stand and were honoured: `room-01-roster-listing-is-not-membership`,
`room-01-membership-left-is-not-a-purge`, `gc-boot-01-addressed-rows-never-derive` (now closed by
the composed projection), `sidecar-notify-01-completed-is-live-but-idle`,
`discriminating-pin-withholds-only-the-signal`, `envelope-golden-rebless-needs-owner`.

## How to verify

On the MERGED tree (the branch tip, or the pushed `origin/latest`):

```bash
# 1. the four modules' own pin files (74 pins)
.venv/bin/python -m pytest \
  tests/unit/services/test_room_interrupt_lanes.py \
  tests/unit/services/test_joined_room_for_you.py \
  tests/unit/repositories/test_room_liveness_core.py \
  tests/unit/tools/test_room_post_author_feedback.py -q

# 2. the whole room-scoped surface incl. the warm-payload golden (809 passed, 1 skipped)
.venv/bin/python -m pytest tests/unit/services/ tests/unit/tools/ tests/unit/repositories/ \
  -q -k "room or chat or joined"

# 3. the block's before/after size, on the live-shaped fixture
/home/nea/ensemble-src/.venv/bin/python /tmp/ariroom/measure_block.py
#    expect chars_total=1253 est_tokens=313 (the BEFORE baseline was 1265 / 316)

# 4. the I1/I2 behaviour through the real router (not a stub)
#    - an @ to a seat whose last turn ended < 6h ago  => outcome "revived", seat enqueued,
#      delivered cursor advanced, NO task_proposal row
#    - an @ to a seat whose last turn ended > 6h ago  => outcome "proposal" + a proposal row
#    - a to: route to any seat                       => outcome "routed", NO proposal row, NO wake
```

Reviewer entry points, in the order I would look at them: the four guards in
`daemon/services/room_delivery.py::_try_revive`; the removal of the addressed lane's mint; the
FOR-YOU budget reservation in `daemon/services/joined_room_context.py`; the "room"-only re-bless of
`tests/unit/tools/fixtures/module_level_inputs_c_base.json`.

## Bash-raises used

**none.** No formal bash raise was consumed by this lane. The fleet RAM guard REFUSED many
bash/proc calls (anomalies e1a8abc6, c239f273, 66e9c36e) — that is a fleet condition, and the
intake states that a raise must come from sonic-leader; the work proceeded on retries and on the
file tools.

## Complexity self-assessment

**medium** — the band assessed in the plan, unchanged. The design intent was fixed by the Emperor
(7 invariants, mechanism free); the work composed with four existing substrates (the gc boot
pending-pair derivation, the manager's `enqueue_message` wake, the supersession fence predicate,
the house env-flag kill-switch) and added NO new table, NO migration, NO queue, NO scheduler and NO
frontend change. The riskiest seam was ONE — the revive-on-send wake — and it is bounded by four
independent guards plus a fail-closed fallback to today's visible bounce.

One deliberate deviation, recorded here rather than hidden: the plan's ONE-wave dispatch was split
into a foundation wave plus a parallel consumer wave. The three consumer modules import the
foundation's symbols, and in parallel worktrees those symbols do not exist — a single wave would
have shipped two modules whose pins could not run. The foundation was merged first; the three
consumers then went out in one parallel wave off its tip.
