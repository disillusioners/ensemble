# HANDOFF — disk-watchdog: kill the "healthy-looking zero" (wave 1 + FIX WAVE R1/R3)

Task `disk-watchdog-no-healthy-zero` · integration branch `sonic/dw-nhz-fixwave` · base `b860158b1` ·
wave-1 tip `328524e1b` · **fix-wave tip: see the report** · landed on `origin/latest` ·
NO version bump, NO tag, NO stage, NO promote, NO live daemon restart (all fences honoured).

**This document is the AMENDED HANDOFF-v2.** It carries the wave-1 commission (F1–F5) AND the fix wave
(R1 + R3 + the end-to-end chain pin). Same path, all seven `##` headers present.

## Files touched across modules

The module file sets were DISJOINT — no two modules touched one file, so every merge was conflict-free.

**Wave 1 (F1–F5), base `b860158b1` → `328524e1b`:**
- **M1 `sampler-fail-loud`** — `daemon/services/disk_watchdog/sampler.py` · `tests/unit/services/disk_watchdog/test_sampler_fail_loud.py` (NEW)
- **M2 `alerter-verdict-none`** — `daemon/services/disk_watchdog/alerts.py` · `daemon/models/disk_watchdog.py` · `daemon/services/disk_watchdog/evaluator.py` · `tests/unit/services/disk_watchdog/test_alert_no_measurement.py` (NEW)
- **M3 `verdict-consumers`** — `daemon/services/disk_watchdog/actuation.py` · `daemon/services/disk_watchdog/human_alert.py` · `daemon/services/disk_watchdog/owner_tap.py` · `tests/unit/services/disk_watchdog/test_verdict_none_consumers.py` (NEW)
- **M4 `service-no-fake-zero`** — `daemon/services/disk_watchdog/service.py` · `tests/unit/services/disk_watchdog/test_service_no_fake_zero.py` (NEW)
- **M5 `api-no-fake-zero`** — `daemon/api.py` · `tests/unit/services/disk_watchdog/test_api_no_fake_zero.py` (NEW)

**Fix wave (R1 + R3), base `328524e1b`:**
- **FIX-M1 `sampler-dead-branch` (R1)** — `daemon/services/disk_watchdog/sampler.py` · `tests/unit/services/disk_watchdog/test_sampler_dead_branch_gone.py` (NEW)
- **FIX-M2 `measurement-vocabulary` (R3 — the vocabulary owner)** — `daemon/services/disk_watchdog/alerts.py` · `daemon/models/disk_watchdog.py` · `daemon/services/disk_watchdog/evaluator.py` · `tests/unit/services/disk_watchdog/test_alert_no_measurement.py` (EXISTING — re-pinned) · `tests/unit/services/disk_watchdog/test_measurement_age.py` (NEW)
- **FIX-M3 `renderers-age` (R3 — the verdict's readers)** — `daemon/services/disk_watchdog/actuation.py` · `daemon/services/disk_watchdog/human_alert.py` · `daemon/services/disk_watchdog/owner_tap.py` · `tests/unit/services/disk_watchdog/test_stage_tree_leg.py` (EXISTING — re-pinned) · `tests/unit/services/disk_watchdog/test_verdict_none_consumers.py` (EXISTING — re-pinned) · `tests/unit/services/disk_watchdog/test_verdict_reading_age.py` (NEW) · `tests/unit/services/disk_watchdog/test_owner_tap_golden.py` (EXISTING — normalised)
- **FIX-M4 `service-age` (R3 — the call sites + the end-to-end chain pin)** — `daemon/services/disk_watchdog/service.py` · `tests/unit/services/disk_watchdog/test_service_no_fake_zero.py` (EXISTING — re-pinned) · `tests/unit/services/disk_watchdog/test_measurement_age_chain.py` (NEW)
- **integration lane (this file only)** — `.agents/shared/planning/sonic-team/disk-watchdog-no-healthy-zero/HANDOFF.md`

Fix-wave diff vs `328524e1b`: **17 files changed, 2766 insertions(+), 116 deletions(-)**.
Whole commission diff vs `b860158b1`: 21 files changed.

## What changed

**Wave 1 (F1–F5).** The healthy-looking zero is gone from the whole disk-watchdog surface. "No measurement"
is a first-class state that travels as `None` and is STORED as an explicit sentinel:
F1 the sampler raises a typed `DegenerateStatvfsError` on a degenerate statvfs instead of returning 0.0;
F2 the alerter renders `Observed: (no disk measurement — this notice carries no disk reading).` and stores
`ratio=-1.0` / `avail=-1` with the payload marker `"measurement": "none"`; F3 all 21 placeholder call sites
carry the sampler's current reading or an explicit none (the census DISABLED notice carries NO measurement);
F4 the verdict carries `None` for an unmeasured reading and every consumer carries the absence instead of
laundering it into 0.0; the fail-closed dispatch posture is unchanged (no samples ⇒ no breach ⇒ no dispatch).

**FIX WAVE — R1 (the dead `else 0.0`).** `sampler.py::statvfs_sample`'s ratio line is now EXACTLY
`used_ratio = used_bytes / size_bytes`. The three guards immediately above it (f_frsize ≤ 0, f_blocks ≤ 0,
size_bytes ≤ 0) already raise `DegenerateStatvfsError`, so `size_bytes > 0` is guaranteed and the dead
`else 0.0` arm — the shape that would let a zeroed statvfs read as a PERFECTLY healthy volume the day it
became live — is GONE. **One line changed (2+/1−).** The guards stayed in place, in the same order, raising
the same typed error; the healthy math, the Sample shape, the ring, the thread and the interval are
untouched. **Deleting the branch changed NOTHING: proved by running the mandatory suite before and after in
the same worktree — the failing node-id sets are byte-identical (md5 `b088aebce7ce0f309a718c146744e6ab`)
and the only delta is the +13 new pins.** The pin bites: re-introducing the arm (or re-spelling it, or
burying it in a comment) turns the source-literal pins RED.

**FIX WAVE — R3 ("a measurement's AGE is part of the fact").** The age now travels with the measurement, and
NO renderer can print a bare number that could be minutes or hours old.

* **The vocabulary (`alerts.py`, the owner).** `STALE_GAP_FACTOR = 3.0` — the house's EXISTING factor, MOVED
  here from `service.py` (the service now imports it; the value is unchanged and
  `from daemon.services.disk_watchdog.service import STALE_GAP_FACTOR` still resolves to the same object).
  `derive_measurement_age(sampled_at, *, now_epoch, cfg)` derives the age from the ABSOLUTE stamp and
  returns the fragment + a stale flag. The age is computed **at render time** from the stamp (never
  snapshotted at sample time), using the Alerter's own clock. The stamp is parsed exactly like `Sample.epoch`
  does (naive-UTC ISO-8601 with the timezone pinned to UTC).
* **The three fragments.** `(sampled 37s ago)` (inside the bound) · `(STALE — sampled 4210s ago)` (past the
  bound) · `(STALE — sampled age unknown)` (no stamp / unparseable / future stamp / no bound). The bound is
  the house's `STALE_GAP_FACTOR × cfg.sample_interval_s` — REUSED, never re-invented.
* **The alert surface.** `Alerter.emit(..., sampled_at: str | None = None)`; the measured Observed line is
  now `Observed: used_ratio=0.6419, avail=88408952832B (sampled 37s ago).`; the NO-MEASUREMENT line is
  byte-identical to wave 1: `Observed: (no disk measurement — this notice carries no disk reading).`
* **The verdict.** `ReclaimVerdict.sampled_at: str | None = None` — the ABSOLUTE stamp of the reading it
  carries (never a pre-computed age), set in BOTH `evaluate()` branches; `mint_operator_override` and
  `mint_work_due` carry it onto the minted verdict; the `_mint` digest is UNCHANGED (a measured mint's token
  is byte-identical to the historical formula — the stamp is not in the digest).
* **The readers.** `actuation.build_commission`, `human_alert._build_content` and `owner_tap._board_body`
  derive the age from `verdict.sampled_at`; the two actuation receipts pass `sampled_at` to the emitter so
  the alerter renders it; the job metadata and the human-alert notice payload carry the stamp.
* **The service.** `_current_reading()` returns `(ratio, avail, sampled_at)` — the stamp is the SAMPLE's own
  `ts`; the fourteen measurement-bearing sites pass it; the five no-measurement sites are unchanged; both
  mints carry the fresh sample's stamp.
* **The persisted row.** The payload carries the ABSOLUTE stamp (`"sampled_at"`) alongside
  `"measurement": "ok" | "none"`. **No snapshot age is stored** — an age is stale by definition; the durable
  truth is the stamp plus the row's own `ts`.

Measured in-process on the merged fix-wave tree (no daemon restart, no live DB):
`statvfs_sample('/')` → size 246918062080, used 163195691008, avail 83705593856, **used_ratio 0.660931**;
`df -B 1 /home/nea` → 246918062080 / 163195695104 / 83705589760 / 67%. The size is IDENTICAL and used/avail
differ by **4096 B (one block — live writes between the two reads)**; the ratios agree to 6 decimals
(0.660931 vs 0.660931); df's 67% is the same ratio (66.09%) rounded UP.

## What is UNTESTED

- **The live daemon path.** The daemon was never armed and never restarted (fence). The operator surfaces
  (room post, anomaly ledger, watcher fan-out) were exercised only through the alerter's seams against a
  hermetic in-memory SQLite engine; the LIVE room/anomaly services were not.
- **The live PG path.** The `-1.0`/`-1` sentinel and the payload's stamp ride the unchanged
  Float/BigInteger/JSON columns; PG was never contacted.
- **The census-ENABLED path.** The census stays DISABLED by design, so the two census notices' rendering
  under a live census was not exercised.
- **The CHAIN PIN's scope (the tester's UNVERIFIED gap, now closed by a shipped pin).** The new
  `test_measurement_age_chain.py::test_pin_a_the_measurement_age_survives_the_whole_chain` walks ONE
  reading through EVERY hop and asserts at each: (1) `sample.ts` (the absolute source) → (2) the evaluator's
  `verdict.sampled_at` → (3) the service's `_current_reading()` → (4) `_alert_once(sampled_at=…)` →
  `Alerter.emit(sampled_at=…)`, asserted both on a direct `_alert_once` call and on a real site
  (`_alert_lane_unknown`) → (5) the render (the age derived at render time from the stamp; the bare
  `used_ratio=…/avail=…B.` line ABSENT; "age unknown" ABSENT) → (6) the persisted row
  (`payload["sampled_at"] == sample.ts`, `payload["measurement"] == "ok"`, the row's ratio/avail, and NO
  snapshot-age key). **NOT spanned by that pin:** the actuation dispatch-receipt leg (covered by
  `test_verdict_reading_age.py`), the human-alert/owner-tap/api renderers (their own pins), and the
  room/anomaly/watcher fan-out (stubbed — they receive the asserted body).
- **The whole-repo suite.** Only `tests/unit/services/disk_watchdog/` plus a few sibling files were run.
  `tests/integration/test_fresh_install_disk_watchdog_acceptance.py` (13 tests) was RUN by this lane with
  `-m integration` (it is deselected by the default `-m` filter): **9 passed, 4 failed** — the four failures
  are the acceptance file's own `assert 15 == 14` pin on the managed-key roster (the roster has FIFTEEN
  `limits.disk_watchdog_*` keys; the file still says fourteen). That drift is PRE-EXISTING and NOT this
  lane's: the roster is identical at `b860158b1` (before this commission), and `config.py` is byte-identical
  (untouched by both waves).
- The MIXED case (ratio measured, avail absent) is rendered but not pinned end-to-end.
- The owner-tap golden deliberately does not pin the age's VALUE (it is normalised to `<AGE>`) — the age's
  own drift is pinned by `test_verdict_reading_age.py` instead.

## Known risks

- **The base suite is RED in this environment (56 failures) and stays red.** One cause: the host-facts
  fail-closed gate ("host facts unresolved - protected set unknown" — the host key is absent from
  `scripts/maintenance/disk_sweep_host_facts`), which fail-closes every destructive dispatch. These 56 are
  PRE-EXISTING and are NOT this lane's: the failing node-id set is byte-identical to the base's. Accept by
  BASE-DIFF, not by a green count. Filed as anomalies 44b3ee5f / 68286785 / 9a0eb76a / 7fda7a4b / 0f70c7da /
  5d111032 / ccff26dc.
- **NAMED COST — R3 is bigger than a label, and it is named here.** The stamp travels through EIGHT hops:
  `Sample.ts` → `service._current_reading()` → `_alert_once` → `Alerter.emit` → `_render_body` /
  `_persist_row`; and separately `Sample.ts` → `evaluator.evaluate()` → `ReclaimVerdict.sampled_at` → the
  commission / human-alert / owner-tap / level-transition renderers, the two receipts, the job metadata and
  the notice payload. The width: 8 production files, 2 new test files, 4 re-pinned test files; the verdict
  dataclass gains a field; `Alerter.emit` and both mint APIs gain a keyword; the service's 14 call sites and
  10 verdict pass-throughs change. **NAMED LIMITATIONS:** (a) the alerter computes the staleness bound from
  `cfg.sample_interval_s` — the CONFIG's interval (it cannot see the live sampler); in production the two
  are the same value because the service constructs the sampler from that config, but a runtime sampler
  configured with a different interval would be judged against the config's; (b) the age is derived from the
  WALL CLOCK, so a host clock jump yields a wrong age (a NEGATIVE age is treated as unknown → fail-closed);
  (c) the rendered BODY is a string — the age inside it is the age AT RENDER TIME; the durable pair is the
  row's `payload["sampled_at"]` plus the row's own `ts`, from which the age at any later moment is
  reconstructible (this is why no snapshot age is stored); (d) the STALLED notice still carries NO
  measurement (unchanged) — the age of a stalled sampler is reported by the STALLED notice itself, which
  names the gap; (e) the `_verdict_view` status view still shows the reading without its age (out of the
  commission's scope, unchanged).
- `_current_reading()` reads `sampler.last_sample` AT NOTICE TIME, so a notice about an OLD event carries
  the NEWEST reading — the commissioned "current real reading" contract, but not the reading that event
  observed.
- The two mints now prefer the FRESH SAMPLE over the verdict's value; identical in the normal path, a
  divergence possible when the ring's tail differs from the tick's return.
- The sentinel is outside the legal domains, so any consumer assuming `ratio in [0,1]` would see `-1.0`. No
  such consumer exists today (grep-proven); a future reader must filter `ratio >= 0`.
- The tree-wide static pins are LITERAL scans: a future legitimate measured call site carrying
  `used_ratio=0.0` / `avail_bytes=0` would trip them (intended — that pair IS the placeholder shape). A
  genuinely MEASURED ratio of exactly 0.0 still renders `used_ratio=0.0000` byte-identically (the measured
  path's byte-identity rule) — the pins forbid the PLACEHOLDER, not a true zero.
- The owner-tap golden was NORMALISED (the age fragment → `<AGE>`) rather than exempted from the renderer;
  its `result`/`attributes` payloads are byte-identical and each of the three body strings differs by the
  inserted token alone.
- The dispatch was TWO waves in BOTH waves of this commission (see "Complexity self-assessment").

## How to verify

THE SAMPLE PRODUCER (named per the commission): `daemon/services/disk_watchdog/sampler.py::statvfs_sample`
→ `DiskWatchdogSample` rows (`disk_watchdog_sample`) → `evaluator.evaluate()` → the verdict (which now also
carries the reading's `sampled_at` stamp) → the alerter body
(`daemon/services/disk_watchdog/alerts.py::Alerter._render_body`), the operator-facing disk-pressure surface
(the room posts carry the SAME "Observed:" line) and the `disk_watchdog_alert` row (ratio/avail columns +
the payload's absolute stamp). `disk_watchdog_notice` is a DIFFERENT producer (the owner-tap / human-alert
surface: kind/population/subject/path/size_bytes/outcome — no disk-pressure semantics) and is NOT the disk
instrument.

```bash
# 0. pin the tree under test — the shared venv's editable .pth points at a FOREIGN worktree
cd <TREE_UNDER_TEST> && PYTHONPATH="$PWD" python -c "import daemon;print(daemon.__file__)"   # must print <TREE_UNDER_TEST>

# 1. the suite (the commission's command)
cd <TREE_UNDER_TEST> && env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST \
  -u POSTGRES_PORT -u DATABASE_URL -u PGHOST -u PGPORT -u PGUSER -u PGPASSWORD -u ENSEMBLE_TEST_PG_URL \
  PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 \
  timeout 600 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/services/disk_watchdog/ -q -p no:cacheprovider
#    expected: 709 passed, 56 failed (the 56 are the PRE-EXISTING host-facts family — base-diff them)

# 2. the fresh-install acceptance file (deselected by the default -m filter; run it explicitly)
cd <TREE_UNDER_TEST> && PYTHONPATH="$PWD" timeout 900 /home/nea/ensemble-src/.venv/bin/python \
  -m pytest tests/integration/test_fresh_install_disk_watchdog_acceptance.py -m integration -q -p no:cacheprovider
#    expected: 9 passed, 4 failed (the file's own `assert 15 == 14` managed-key pin — PRE-EXISTING)

# 3. the tree-wide placeholder pin (must print nothing)
grep -rn 'used_ratio=0\.0\|avail_bytes=0\b' daemon/services/disk_watchdog/ daemon/api.py
#    expected: only EXPLANATORY COMMENT lines (a comment, not a call site)

# 4. the in-process proof (statvfs vs df, and the STALE / FRESH / no-measurement bodies)
cd <TREE_UNDER_TEST> && PYTHONPATH="$PWD" python /tmp/dw-nhz-fx-proof.py
#    expected: the two readers AGREE (size identical, used/avail within one block);
#              a FRESH body "Observed: used_ratio=0.6609, avail=83705413632B (sampled 0s ago).";
#              a STALE body "Observed: used_ratio=0.6609, avail=83705413632B (STALE — sampled 4210s ago).";
#              the no-measurement body unchanged; the rows carry payload["sampled_at"]

# 5. the new pins (49 nodes across 4 new files + 4 re-pinned files)
tests/unit/services/disk_watchdog/test_sampler_dead_branch_gone.py   (13) R1: the degenerate statvfs RAISES; the dead `else 0.0` is GONE (source-literal, mutation-proven)
tests/unit/services/disk_watchdog/test_measurement_age.py             (16) R3: the age is derived at RENDER time; fresh / STALE / unknown; the row carries the stamp; the verdict carries the stamp; the mint digest is byte-identical
tests/unit/services/disk_watchdog/test_verdict_reading_age.py          (16) R3: every reader ages its reading; a fieldless verdict renders the UNKNOWN-AGE fragment, never a bare number
tests/unit/services/disk_watchdog/test_measurement_age_chain.py         (4)  R3: the END-TO-END chain — sample stamp -> verdict -> service -> alerter -> persisted row
```

## Bash-raises used

none — every command ran under the 600 s default; the suite runs (~90 s each) and the integration acceptance
run (~55 s) went to background `proc_run` processes (no raise consumed).

## Complexity self-assessment

**medium** (the band assessed at plan-open for the commission, and the band this handoff carries). The fix
wave did not raise the band: R1 is a one-line deletion plus its pins; R3 is a bounded vocabulary + a bounded
plumbing, with no new machinery, no DB migration (the sentinel and the stamp ride the unchanged columns and
the JSON payload), no threshold/mount/config change, no census-enablement change.

**Three recorded deviations from the default plan:**

1. **TWO dispatch waves, per wave of the commission.** The service/api modules have a RUNTIME dependency on
   the alerter's contract (the base `_render_body` formats `f"{used_ratio:.4f}"`, so a `None` raised
   `TypeError` — in `daemon/api.py` the fail-open `except` swallowed it and the alert was silently LOST). The
   `None`-at-the-emit-boundary contract was kept exactly as commissioned; the dependent modules were
   branched from the merged upstream tip and dispatched as wave 2.
2. **ONE revision bounce (wave 1).** The service module found that `mint_work_due` still laundered an absent
   measurement into a fabricated `0.0` — a site in the evaluator (another module's file), which it correctly
   refused to touch. It was bounced back to the OWNING coder, who fixed it (carrying the absence through
   rather than refusing the mint — refusing would have turned two existing pins in files it does not own
   RED) and added a pin. The tip includes the fix and the tip's suite was re-run from scratch.
3. **ONE revision bounce (fix wave).** The renderers module exempted a verdict object carrying no
   `sampled_at` FIELD, so a foreign stub still printed a BARE number — fail-open in exactly the direction
   the ruling closed. It was bounced back to the OWNING coder, who removed the exemption from all three
   readers (a fieldless verdict now renders the UNKNOWN-AGE fragment) and NORMALISED the owner-tap golden
   (the one volatile field) instead of exempting the renderer, with a new pin for the fieldless case. The
   tip includes the fix and the tip's suite was re-run from scratch.
