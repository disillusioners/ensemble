# HANDOFF — disk-watchdog: kill the "healthy-looking zero"

Task `disk-watchdog-no-healthy-zero` · base `b860158b1` (origin/latest) · integration branch `sonic/dw-no-healthy-zero` ·
landed on `origin/latest` · NO version bump, NO tag, NO stage, NO promote, NO live daemon restart (all fences honoured).

## Files touched across modules

The module file sets were DISJOINT — no two modules touched one file, so every merge was conflict-free.

- **M1 `sampler-fail-loud`** (merge slot 1)
  - `daemon/services/disk_watchdog/sampler.py`
  - `tests/unit/services/disk_watchdog/test_sampler_fail_loud.py` (NEW)
- **M2 `alerter-verdict-none`** (merge slot 2)
  - `daemon/services/disk_watchdog/alerts.py`
  - `daemon/models/disk_watchdog.py`
  - `daemon/services/disk_watchdog/evaluator.py`
  - `tests/unit/services/disk_watchdog/test_alert_no_measurement.py` (NEW)
- **M3 `verdict-consumers`** (merge slot 3)
  - `daemon/services/disk_watchdog/actuation.py`
  - `daemon/services/disk_watchdog/human_alert.py`
  - `daemon/services/disk_watchdog/owner_tap.py`
  - `tests/unit/services/disk_watchdog/test_verdict_none_consumers.py` (NEW)
- **M4 `service-no-fake-zero`** (merge slot 4)
  - `daemon/services/disk_watchdog/service.py`
  - `tests/unit/services/disk_watchdog/test_service_no_fake_zero.py` (NEW)
- **M5 `api-no-fake-zero`** (merge slot 5)
  - `daemon/api.py`
  - `tests/unit/services/disk_watchdog/test_api_no_fake_zero.py` (NEW)
- **integration lane (this file only)**
  - `.agents/shared/planning/sonic-team/disk-watchdog-no-healthy-zero/HANDOFF.md` (NEW)

Diff vs base: **14 files changed, 2611 insertions(+), 104 deletions(-)** (9 production files + 5 new test files).

## What changed

The healthy-looking zero is gone from the whole disk-watchdog surface. "No measurement" is now a first-class
state that travels as `None` and is STORED as an explicit sentinel — it can no longer be mistaken for a
healthy 0.0 ratio.

1. **F1 — the sampler fails loud.** `sampler.py::statvfs_sample` raises a typed, bounded
   `DegenerateStatvfsError` (mount + offending field + observed value; mount label <= 128 chars, value <= 32
   chars, control characters stripped) when the statvfs geometry is degenerate (`f_frsize <= 0`,
   `f_blocks <= 0`, `size_bytes <= 0`). The raise propagates OUT into `DiskSampler.tick`'s EXISTING error
   path: the tick logs a warning, sets `_last_error`, the ring stays EMPTY, the DB persist is not reached,
   the `up` gauge stays 0 and the EXISTING no-samples alert fires ("the watchdog is BLIND"). NO new alert
   path, no new machinery, no new state, tick's `try/except` untouched. The healthy math is byte-identical
   (`size=f_blocks*f_frsize`, `used=(f_blocks-f_bfree)*f_frsize`, `avail=f_bavail*f_frsize`,
   `used_ratio=used/size`).
2. **F2 — the alerter renders absence and stores a sentinel.** `Alerter.emit(used_ratio: float | None = None,
   avail_bytes: int | None = None)`; `_render_body` emits EXACTLY
   `Observed: (no disk measurement — this notice carries no disk reading).` (no digit) when there is no
   measurement, and keeps today's format BYTE-IDENTICAL when a number is present
   (`Observed: used_ratio=0.6423, avail=88298385408B.`). `_persist_row` stores the EXPLICIT sentinel
   `ratio=-1.0` / `avail=-1` (outside the legal ratio domain [0,1] and the legal byte domain [0,inf), so no
   query can mistake it for a reading) plus the payload marker `"measurement": "none"` (a measured notice
   carries `"measurement": "ok"`). `models/disk_watchdog.py` documents the sentinel on both Field
   descriptions — no column/type/nullability change, no migration.
3. **F3 — the 21 placeholder call sites carry a real reading or an explicit none.**
   `service.py` has ONE private helper `_current_reading()` -> `(ratio, avail)` from
   `self.sampler.last_sample`, `(None, None)` when there is no sample. FIVE notices carry NO measurement
   (the boot-BLIND notice, the on-loop hand-off FAILURE notice, the "produced NO sample" notice, the
   STALLED-sampler notice — its reading is stale — and the stage-tree census DISABLED notice, a CONFIG
   state, not a disk reading); the other FOURTEEN carry the sampler's CURRENT REAL READING.
   `daemon/api.py`'s two boot-failure notices carry NO measurement (no service instance exists at boot).
   The census notice keeps its text, severity, alert key, once-per-arm cadence, enablement, key and
   `work_due` logic EXACTLY — only its shared "Observed:" line changed. The census was NOT enabled and
   `limits.disk_watchdog_stage_tree_repo` was NOT set.
4. **F4 — the verdict path treats absence as a LOUD failure state.** `ReclaimVerdict.used_ratio` is
   `float | None` and `avail_bytes` is `int | None`; BOTH placeholder branches of `evaluate()` (the normal
   path and the config-degraded path) carry `None` when there is no sample, and the no-sample reason says
   the watchdog is BLIND (NOT "no samples yet — nothing to evaluate"). `actuation.py`,
   `human_alert.py` and `owner_tap.py` carry the absence through instead of laundering it
   (`float(getattr(verdict, "used_ratio", 0.0) or 0.0)` is gone everywhere) and render an explicit
   not-measured wording instead of "0.0% used" / "0B free". `service.py::_maybe_alert_level_transition`
   renders the loud no-measurement wording instead of "0.0% used, 0B avail" (which read as healthy AND as
   disk-full). `Evaluator.mint_work_due` no longer fabricates a zero from an absent measurement, and
   `mint_operator_override` REFUSES a missing measurement (no token) instead of minting one.
   The two MINT call sites in `run_now` now pass the REAL reading (the fresh sample's own numbers; the
   verdict's value only as a fallback) and refuse a blind reading fail-closed.
   The fail-closed dispatch posture is UNCHANGED: no samples => no breach => NO dispatch.

Measured in-process on the merged tree (no daemon restart, no live DB):
`statvfs_sample('/')` -> size 246918062080, used 161636950016, avail 85264334848, **used_ratio 0.654618**;
`df -B 1 /home/nea` -> 246918062080 / 161636950016 / 85264334848 / 66% — the two readers AGREE byte for byte
on size, used and avail (delta 0 B); df's 66% is the same ratio (65.46%) rounded UP.

## What is UNTESTED

- **The live daemon path.** The daemon was never armed and never restarted (fence). The operator-facing
  surfaces (the room post, the anomaly ledger, the watcher fan-out) were exercised only through the
  alerter's seams against a hermetic in-memory SQLite engine; the LIVE room/anomaly services were not.
- **The live PG path.** The `-1.0`/`-1` sentinel rides the unchanged Float/BigInteger columns; PG was never
  contacted. The sentinel's behaviour on PG (NOT NULL columns, no CHECK constraint) is inferred from the
  schema, not measured.
- **The census-ENABLED path.** The census stays DISABLED by design, so the two census notices' rendering
  under a live census was not exercised; the 14 measurement-bearing notices were pinned with a stubbed
  sampler.
- **Cross-module integration seams.** Each module's pins are INTRA-module. The end-to-end flow
  (a None verdict from the evaluator -> the alerter -> the service's notices -> the persisted row) was
  exercised by the in-process proof and by the module suite, but NO shipped unit test spans modules.
- `tests/integration/test_fresh_install_disk_watchdog_acceptance.py` — 13 tests DESELECTED in this
  environment, never executed.
- The whole-repo suite outside `tests/unit/services/disk_watchdog/` was not run (M4 additionally ran 5
  adjacent non-package suites: 55 passed / 13 deselected / 0 failed).
- The MIXED case (ratio measured, avail absent) is rendered but not pinned end-to-end.
- The "unparseable value" branch of the `actuation`/`human_alert`/`owner_tap` measurement helper is
  implemented but not pinned by a test.
- `human_alert.py`'s headline still reads "disk CRITICAL — the host filesystem is nearly full." on a
  no-measurement verdict (left as-is on purpose: an existing pin asserts it); only its level line states
  the absence.

## Known risks

- **The base suite is RED in this environment (56 failures) and stays red.** One cause: the host-facts
  fail-closed gate ("host facts unresolved - protected set unknown" — the host key is not in
  `scripts/maintenance/disk_sweep_host_facts`), which fail-closes every destructive dispatch. These 56 are
  PRE-EXISTING and are NOT this lane's: the failing node-id set is byte-identical to the base's
  (base 610 passed / 56 failed -> tip 660 passed / 56 failed, +50 new pins). Accept by BASE-DIFF, not by a
  green count. Filed as anomalies 44b3ee5f / 68286785 / 9a0eb76a by the module lanes.
- `_current_reading()` reads `sampler.last_sample` AT NOTICE TIME, so a notice about an OLD event carries
  the NEWEST reading. That is the commissioned "current real reading" contract, but it is not the reading
  that event observed.
- The two mints now prefer the FRESH SAMPLE over the verdict's value. Identical in the normal path; a
  divergence is possible when the ring's tail differs from the tick's return.
- The sentinel is outside the legal domains, so any consumer that assumes `ratio in [0,1]` would see
  `-1.0`. No such consumer exists today (grep-proven: `disk_watchdog_alert.ratio` is written, never read
  for a threshold decision) — but a future reader must filter `ratio >= 0`.
- The tree-wide static pins are LITERAL scans: a future legitimate measured call site carrying
  `used_ratio=0.0` / `avail_bytes=0` would trip them (intended — that pair IS the placeholder shape).
- A genuinely MEASURED ratio of exactly 0.0 (an empty filesystem) still renders `used_ratio=0.0000`,
  byte-identically — that is the commissioned measured-path byte-identity. The pin therefore forbids the
  PLACEHOLDER, not a true zero.
- The stage-tree census remains INERT by design; the census notice now says "no disk measurement" instead
  of a fake zero. If the census is enabled later, its two notices (census-error, eligibility) will carry
  the current reading.
- The dispatch was TWO waves, not one (see "Complexity self-assessment") — a deliberate deviation, not an
  accident.
- A revision bounce landed after the first merge (the `mint_work_due` zero-fabrication hole); the tip
  includes it, and the tip's suite was re-run from scratch.

## How to verify

THE SAMPLE PRODUCER (named per the commission): `daemon/services/disk_watchdog/sampler.py::statvfs_sample`
-> `DiskWatchdogSample` rows (`disk_watchdog_sample`) -> `evaluator.evaluate()` -> the verdict -> the
alerter body (`daemon/services/disk_watchdog/alerts.py::Alerter._render_body`), which is the
operator-facing disk-pressure surface (the room posts carry the SAME "Observed:" line) and the
`disk_watchdog_alert` row (which has ratio/avail columns). `disk_watchdog_notice` is a DIFFERENT producer
(the owner-tap / human-alert surface: kind/population/subject/path/size_bytes/outcome — no disk-pressure
semantics) and is NOT the disk instrument.

```bash
# 0. pin the tree under test — the shared venv's editable .pth points at ANOTHER worktree
cd <TREE_UNDER_TEST> && PYTHONPATH="$PWD" python -c "import daemon;print(daemon.__file__)"   # must print <TREE_UNDER_TEST>

# 1. the suite (the command the commission named)
cd <TREE_UNDER_TEST> && env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST \
  -u POSTGRES_PORT -u DATABASE_URL -u PGHOST -u PGPORT -u PGUSER -u PGPASSWORD -u ENSEMBLE_TEST_PG_URL \
  PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 \
  timeout 300 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/services/disk_watchdog/ -q -p no:cacheprovider
#    expected: 660 passed, 56 failed (the 56 are the PRE-EXISTING host-facts family — base-diff them, do not count them)

# 2. the tree-wide placeholder pin (must print nothing)
grep -rn 'used_ratio=0\.0\|avail_bytes=0\b' daemon/services/disk_watchdog/ daemon/api.py
#    expected: only the two EXPLANATORY COMMENT lines in actuation.py (a comment, not a call site)

# 3. the in-process proof (statvfs vs df, and both notice bodies)
cd <TREE_UNDER_TEST> && PYTHONPATH="$PWD" python /tmp/dw-nhz-proof.py   # the lane's proof script
#    expected: statvfs ratio 0.654618 == df's 0.654618 (df's Use% 66% is it rounded UP);
#              a measurement-bearing body "Observed: used_ratio=0.6546, avail=85264318464B." and
#              a no-measurement body "Observed: (no disk measurement — this notice carries no disk reading).";
#              the persisted rows carry ratio=-1.0/avail=-1 + "measurement":"none" for the no-measurement one

# 4. the new pins (50 nodes across 5 files)
tests/unit/services/disk_watchdog/test_sampler_fail_loud.py       (11)  degenerate statvfs RAISES; the tick contains it; healthy math unchanged
tests/unit/services/disk_watchdog/test_alert_no_measurement.py    (10)  no number rendered; the -1.0/-1 sentinel; measured byte-identity; None verdicts; fail-closed; no fabricated zero
tests/unit/services/disk_watchdog/test_verdict_none_consumers.py  (10)  a None verdict never crashes/renders zero; the measured commission is byte-identical
tests/unit/services/disk_watchdog/test_service_no_fake_zero.py     (13)  no fake zero anywhere; the census notice untouched; the real reading; the loud verdict; run_now with a failed statvfs; the mints
tests/unit/services/disk_watchdog/test_api_no_fake_zero.py          (6)  both boot-failure notices carry no measurement; fail-open shape unchanged; api.py has no placeholder pair
```

## Bash-raises used

none — every command ran under the 600 s default; the three ~85 s suite runs went to background
`proc_run` processes (no raise consumed).

## Complexity self-assessment

**medium** (the band assessed at plan-open, and the band the handoff carries).

Reasons from the plan: 21 enumerated placeholder call sites + a bounded type ripple (30 reads across 5
files, of which 5 were crash-sites and 25 were pass-throughs); no new machinery, no new alert path, no DB
migration (the sentinel reuses the existing NOT NULL columns), no threshold/mount/config change, no
census-enablement change. The F4 optional-verdict ripple was NOT too wide — the `float | None` verdict was
kept, with no narrowing of the loud-failure posture and no laundering of `None` back into `0.0` anywhere.

**Two recorded deviations from the default plan:**

1. **TWO dispatch waves, not one.** Slots 4-5 (`service.py`, `daemon/api.py`) have a RUNTIME dependency on
   slot 2: the base `Alerter._render_body` formats `f"{used_ratio:.4f}",` so a `None` handed to the base
   alerter raises `TypeError` (in `daemon/api.py` it is swallowed by the fail-open `except`, so the alert is
   silently LOST). A service/api module dispatched in wave 1 would have been unverifiable standalone. The
   `None`-at-the-emit-boundary contract was kept EXACTLY as commissioned (no second representation was
   smuggled in); slots 4-5 were branched from the merged wave-1 tip and dispatched as wave 2.
2. **ONE revision bounce.** After the first merge, the service module reported that `mint_work_due` still
   laundered an absent measurement into a fabricated `0.0` — a site in the evaluator (M2's file), which the
   service module correctly refused to touch. The finding was bounced back to the OWNING coder, who fixed
   it (carrying the absence through rather than refusing the mint — refusing would have turned two
   existing pins in files it does not own RED) and added a pin. The tip includes the fix and the tip's
   suite was re-run from scratch.
