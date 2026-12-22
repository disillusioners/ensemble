# HANDOFF — owner-tap event-loop stall (anomaly 730b2f9b)

- Commission: sonic lane, STANDARD path. Project agents-ensemble.
- Base: `origin/latest` @ `ae57716f96ca4a2c3e3cea61ddc5a6e212599bbc`.
- Module tips: `owner-tap-offload` @ `68a80d178`, `owner-tap-tests` @ `af88284e1`.
- Integration tip: `824815dd5276398a0f5bfb3c06f93ab9886efe08` (pushed to `origin/latest`).
- Pushed latest sha: `824815dd5276398a0f5bfb3c06f93ab9886efe08`. NO tag cut, NO version bump,
  NO promote, NO restart, NO CHANGELOG release cut. Staged version: NONE — the stage was
  REFUSED by the tool's own discipline (see `## Known risks`).

## Files touched across modules

- `owner-tap-offload` (68a80d178) — `daemon/services/disk_watchdog/owner_tap.py` (+88 / -14;
  1267 -> 1341 lines).
- `owner-tap-tests` (af88284e1) — `tests/unit/services/disk_watchdog/test_owner_tap_golden.py`
  (NEW, 686 lines), `tests/unit/services/disk_watchdog/test_owner_tap_nonblocking.py`
  (NEW, 785 lines).

No other file changed. Total against base: 3 files, +1559 / -14.

## What changed

The tap's per-entry ledger read no longer runs on the asyncio event loop. Mechanism = BOTH
batch and offload:

- BATCH — new `_scan_ledgers(engine, manager)` reads the two SCAN-INVARIANT ledgers (spawn
  rows via `_bash_spawn_rows`, path hints via `_hint_rows`) ONCE per scan instead of once
  per entry: ~2N round-trips per scan -> 2. The live measurement was ~31 round-trips per
  scan (one pair per scanned entry).
- OFFLOAD — `asyncio.to_thread` now carries: the temp-dir walk (`scan_tmp_entries`), the
  ledger batch, the per-entry attribution (`attribute`, which carries the /proc holder walk),
  `_owner_is_dead`, `_rate_limited`, `_insert_notice`, the board card (`_post_board`), and —
  in `notify_deleted_open_holders` (same module, same stall class: `run_deleted_open` already
  offloaded only its scan) — `_owner_is_dead` / `_rate_limited` / `_insert_deleted_open_notice`.
- `manager.enqueue_message_job` stays AWAITED ON THE LOOP (it is async by contract).
- `attribute()` gained additive keyword-only `spawn_rows=None` / `hint_rows=None`; `None`
  keeps the lazy per-call read, so the direct-call seam is unchanged for existing callers.

Semantics preserved exactly: attribution precedence `holder-cgroup` -> `spawn-path-hint` ->
`spawn-cwd` -> `""`; the `legs` counts; the `entries` finding shape AND order; the card
`title` / `body_md` / `status`; `owner_notice_enabled`; `owner_size_floor_bytes`; the
never-raises posture (the outer `except Exception` still catches anything a `to_thread` hop
raises). The per-entry sequence stays strictly SEQUENTIAL — entry k+1's owner-dead /
rate-limit reads run AFTER entry k's notice write — which is what preserves the ledger
semantics where two entries of one owner in one scan yield first "notified", second
"rate-limited" (pinned by `test_ot4_a_notice_within_six_hours_is_skipped` and
`test_rate_limit_applies_to_recorded_legs`, and re-proved by the module's own order probe:
2 entries / 1 owner -> notified then rate-limited, exactly 1 delivery and 1 notice row).

Daemon health / watchdog surfaces: NO visible change. The card body, the result dict, the
notice rows and the alert payload are byte-identical — proved by the golden pin (the card
`body_md` and the whole result dict are literal-pinned against the PRE-change output) and by
the 603 pre-existing tests, which stay green. `_board_body`, `_deleted_open_body`,
`_holder_size`, `_notice_message`, `_deleted_open_message`, `scan_tmp_entries`,
`_entry_record` and `_walk_size` were not modified.

## What is UNTESTED

- The PostgreSQL path. Every test here runs on in-memory SQLite + `StaticPool` +
  `check_same_thread=False`. The production engine (PostgreSQL `QueuePool`,
  `daemon/repositories/factory.py:463` — `pool_size=manager_pool_size`, `max_overflow=10`,
  `pool_pre_ping`) is NOT exercised by this change's tests. The per-call `Session(engine)`
  from a worker thread is the package's established posture (the sampler tick writes via
  `storage`; `run_deleted_open` already calls `_bash_spawn_rows(engine, manager)` inside its
  `to_thread`), but PG-specific behaviour under the offload is not proven here.
- Concurrent multi-task load: no test drives the tap alongside other loop tasks, so the
  enlarged interleaving surface (see Known risks) is reasoned about, not measured.
- Live effect: NO live verification was performed by this lane and none is claimed. The
  live before/after of the heartbeat-block volume belongs to the ceremony seat AFTER the
  promote, over several scan cycles, on the same instrument and the same window length. A
  short quiet window is NOT evidence of a fix — the tap runs on a ~10-minute cadence and
  nothing of ours had landed when the window was quiet.
- No boot-smoke, no `/livez` evidence, no daemon restart: the daemon was never started with
  this change in this lane.
- No staged-artifact verification exists for this change (no stage happened — see Known
  risks): no provenance sidecar, manifest, or payload check was performed.
- The non-blocking test's 2.0 s safety-timer path is exercised on BASE only (on the fixed
  tree the gate is released by the test immediately, so the timer is a no-op).
- The golden's reproducibility (`--derive` byte-equal to the embedded literal) was confirmed
  by the module author on the base tree; the developer independently confirmed the golden
  passes on the merged (changed) tree, which is the byte-identical pre/post proof.

## Known risks

- DELTA 1 (snapshot, the deliberate one): the spawn-ledger and path-hint rows are now a
  scan-START snapshot (one read per scan) instead of a fresh read per entry. A row written
  DURING a scan is invisible to that scan's later entries. Direction matters: the new
  attribution set is a SUBSET of the old one — this change can attribute FEWER entries,
  never more. (A newly-notified owner after the promote can NOT be caused by this change.)
- DELTA 2 (extra reads): an EMPTY scan now performs the 2 ledger reads it previously
  skipped. No result field, card, alert row or notice changes; it is +2 SELECTs per
  ~10-minute scan.
- DELTA 3 (yield points): the new awaits give the loop more yield points between entries,
  so the interleaving surface grows (another task may now run between two entries of one
  scan). The per-entry ledger reads stay fresh, so the observable sequence for a fixed
  world is unchanged.
- DELTA 4 (cancellation): a cancellation between the enqueue and the notice insert can
  leave an enqueued notice without its rate-limit row (the worker thread completes the
  write regardless).
- LIVE STALL FIGURE: the 2026-12-22 day total of discord.py `heartbeat blocked for more
  than 10 seconds` is **77** (not 37) and was still climbing at 17:27Z; hourly
  2/7/9/10/9/5/5 for 10h-16h UTC; ~25 of 54 loop dumps name the tap. The tap's card was
  still rewritten after each stall (a stall, not a crash; the never-raise guard was present).
- STAGE CONFLICT (reported, NOT resolved — by design): `scripts/upgrade/stage.sh` enforces
  ADR-009 D3 — `VERSION` must equal an exact tag at HEAD (`git describe --tags --exact-match`)
  else exit 78 — and the tag must match `daemon/__init__.py` `__version__` for the
  promote-time version-verify gate. The next free slot (v0.32.132; v0.32.131 is already
  staged) therefore needs BOTH a tag cut AND a version bump, and the commission fence
  forbids both ("NO release tag push, NO version bump / CHANGELOG release cut"). Measured
  refusal: `VERSION 'v0.32.132' does not match the exact tag at HEAD (git describe:
  '<untagged>') - refusing (ADR-009 D3 ...)`, rc=78, before any journal write, lock or
  build (the check is at stage.sh:205; the first journal write is at :249). Cutting a tag
  ALONE would stage a payload whose manifest `binary_version` (0.32.132) disagrees with the
  running binary's self-report (0.32.131) and the promote gate would fail closed. This
  conflict is the ceremony seat's to resolve; the lane stopped at it.
- PACK REGISTRY GAP: the `disk_watchdog_unit_test` pack row named in the commission does
  NOT exist at base — a grep over `.agents/tester/PACKS.md`, `test/packs/` and `tests/packs/`
  finds only `fresh_install_disk_watchdog_acceptance`. The new tests are picked up by
  pytest's `testpaths = ["tests"]` and by any directory-level run, but they are NOT
  registered as a gate-verifiable pack. Registering one is outside this commission's file
  scope (PACKS.md is the shared registry) — flagged for the leader.
- MODULE HISTORY: `owner-tap-tests` died mid-turn once (both files written, nothing
  committed, no report) and was completed on a revive. Its final content was verified by
  the developer's own gate run on the merged tree; its first-turn self-test evidence is the
  coder's, not the developer's.
- SCOPE: this change closes NO part of anomaly 26e2cb0e. It adds no human surface and no
  attribution capability — the tap remains blind to live-but-idle workspaces, and
  unattributed entries still reach only the card's "unattributed (no evidence - never
  guessed)" section. It does not reclaim or delete anything.
- The live release pointer moved under this lane (`releases/current`: v0.32.114 at lane
  start -> v0.32.131 at handoff time). Neither contains this change: the live payload's
  tag commit is `2e3c59f72`, and this tip was never tagged, staged or promoted.

## How to verify

On the merged tree (`824815dd5`):

    cd /home/nea/.ens-scratch/sonic-owner-tap
    ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 \
      /home/nea/ensemble-src/.venv/bin/python -m pytest \
      tests/unit/services/disk_watchdog/ tests/repositories/test_bash_spawn_path_hints.py \
      -q -p no:cacheprovider
    # -> 618 passed in 69.56s

The two new files (15 tests: 12 gated blocking sites, the golden, the real-engine leg, the
signature-guarded preloaded-`attribute` case):

    /home/nea/ensemble-src/.venv/bin/python -m pytest \
      tests/unit/services/disk_watchdog/test_owner_tap_golden.py \
      tests/unit/services/disk_watchdog/test_owner_tap_nonblocking.py -v -p no:cacheprovider
    # -> 15 passed in 4.06s (0 skipped — the preloaded-attribute case RUNS)

Sensitivity proof (the same two files against the BASE tree `ae57716f96`):
`12 failed, 2 passed, 1 skipped` — every blocking case failing with the starvation
`pytest.fail("the event loop was starved: wait_for(heartbeat) TimeoutError ... (the
blocking call ran ON the loop thread)")`. That RED->GREEN flip is the proof the reads moved
off the loop. On the base tree each case burns ~2 s (the starved loop waits out the safety
timer); on the fixed tree the whole file runs in 4 s.

Golden re-derivation (run on a BASE tree, never on a post-change implementation):

    /home/nea/ensemble-src/.venv/bin/python -m \
      tests.unit.services.disk_watchdog.test_owner_tap_golden --derive
    # byte-equal to the embedded GOLDEN_JSON literal (base sha ae57716f96, 2026-12-22)

Static pin: `tests/unit/services/disk_watchdog/test_k4a_static_pins.py` (no `subprocess` /
DSN text under the package) is inside the 618.

Live (ceremony seat, AFTER the promote — NOT this lane): count discord.py `heartbeat
blocked for more than 10 seconds` per scan window before vs after, over several scan cycles,
same instrument and same window length.

## Bash-raises used

none. Every command stayed under the 600 s default. The two long test runs were background
`proc` jobs, not blocking bash calls: `proc-5970b908` (603 passed in 72.19 s) and
`proc-12bed57a` (618 passed in 69.56 s).

## Complexity self-assessment

**medium** — the verdict assessed at plan-open, unchanged, and no handover was raised.

Why medium: one source module plus two new test files; the mechanism (`asyncio.to_thread`)
is already this package's posture for the sibling deleted-open scan; the semantics are
pinned by 603 pre-existing tests plus a byte-identical golden; no schema, config,
dependency, public-contract or consumer-shape change. The one non-trivial hazard was the
sequential notice-ledger semantics (first "notified" / second "rate-limited" for two
entries of one owner) — preserved deliberately, re-proved by an order probe and pinned by
the golden's `07-pair-a` / `08-pair-b` entries.

Not high: no cross-module coupling, no new dependency, no protocol change, and the risky
part (per-entry ordering) was provable from the existing contract tests before any edit.
