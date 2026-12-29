# HANDOFF — disk-watchdog: kill the "healthy-looking zero" (wave 1 + fix waves R1/R3 + FINAL wave A/B/B2/C/D)

Task `disk-watchdog-no-healthy-zero` · integration branch `sonic/dw-nhz-fw3` ·
base `b860158b1` → wave-1 tip `328524e1b` → fix-wave tip `511a6e770` → **final tip: see the report** ·
landed on `origin/latest` · NO version bump, NO tag, NO stage, NO promote, NO live daemon restart.

**This document is the AMENDED HANDOFF-v2** (third amendment). Same path, all seven `##` headers present.

## Files touched across modules

The module file sets were DISJOINT in every wave — no two modules touched one file, so every merge was
conflict-free.

**Wave 1 (F1–F5), base `b860158b1` → `328524e1b`:**
- **M1 `sampler-fail-loud`** — `daemon/services/disk_watchdog/sampler.py` · `tests/unit/services/disk_watchdog/test_sampler_fail_loud.py` (NEW)
- **M2 `alerter-verdict-none`** — `daemon/services/disk_watchdog/alerts.py` · `daemon/models/disk_watchdog.py` · `daemon/services/disk_watchdog/evaluator.py` · `tests/unit/services/disk_watchdog/test_alert_no_measurement.py` (NEW)
- **M3 `verdict-consumers`** — `daemon/services/disk_watchdog/actuation.py` · `daemon/services/disk_watchdog/human_alert.py` · `daemon/services/disk_watchdog/owner_tap.py` · `tests/unit/services/disk_watchdog/test_verdict_none_consumers.py` (NEW)
- **M4 `service-no-fake-zero`** — `daemon/services/disk_watchdog/service.py` · `tests/unit/services/disk_watchdog/test_service_no_fake_zero.py` (NEW)
- **M5 `api-no-fake-zero`** — `daemon/api.py` · `tests/unit/services/disk_watchdog/test_api_no_fake_zero.py` (NEW)

**Fix wave (R1 + R3), base `328524e1b` → `511a6e770`:**
- **FIX-M1 `sampler-dead-branch` (R1)** — `daemon/services/disk_watchdog/sampler.py` · `tests/unit/services/disk_watchdog/test_sampler_dead_branch_gone.py` (NEW)
- **FIX-M2 `measurement-vocabulary` (R3 vocabulary)** — `alerts.py` · `models/disk_watchdog.py` · `evaluator.py` · `test_alert_no_measurement.py` (re-pinned) · `test_measurement_age.py` (NEW)
- **FIX-M3 `renderers-age` (R3 readers)** — `actuation.py` · `human_alert.py` · `owner_tap.py` · `test_stage_tree_leg.py` (re-pinned) · `test_verdict_none_consumers.py` (re-pinned) · `test_verdict_reading_age.py` (NEW) · `test_owner_tap_golden.py` (normalised)
- **FIX-M4 `service-age` (R3 call sites + the chain pin)** — `service.py` · `test_service_no_fake_zero.py` (re-pinned) · `test_measurement_age_chain.py` (NEW)

**FINAL wave (A + B + B2 + C), base `511a6e770` → the final tip — 10 files, +1735/−157:**
- **FW-M1 `golden-shape` (A)** — `tests/unit/services/disk_watchdog/test_owner_tap_golden.py` (TEST-ONLY by design)
- **FW-M2 `verdict-view-age` (B)** — `daemon/services/disk_watchdog/alerts.py` · `daemon/services/disk_watchdog/service.py` · `tests/unit/services/disk_watchdog/test_verdict_view_age.py` (NEW)
- **FW-M3 `reason-age` (B2)** — `daemon/services/disk_watchdog/evaluator.py` · `daemon/services/disk_watchdog/actuation.py` · `tests/unit/services/disk_watchdog/test_reason_age.py` (NEW)
- **FW-M4 `strong-red-pins` (C)** — `tests/unit/services/disk_watchdog/test_measurement_age.py` · `test_measurement_age_chain.py` · `test_verdict_reading_age.py` (rewritten; TEST-ONLY by design)
- **integration lane (this file only)** — `.agents/shared/planning/sonic-team/disk-watchdog-no-healthy-zero/HANDOFF.md`

## What changed

**Wave 1 (F1–F5).** The healthy-looking zero is gone: "no measurement" is a first-class state that travels
as `None` and is STORED as the sentinel `ratio=-1.0` / `avail=-1` with the payload marker
`"measurement": "none"`; the sampler raises `DegenerateStatvfsError` on a degenerate statvfs; all 21
placeholder call sites carry the sampler's current reading or an explicit none; the verdict carries `None`
for an unmeasured reading and every consumer carries the absence instead of laundering it into 0.0. The
fail-closed dispatch posture is unchanged (no samples ⇒ no breach ⇒ no dispatch).

**Fix wave (R1).** `statvfs_sample`'s ratio line is now exactly `used_ratio = used_bytes / size_bytes` — the
dead `else 0.0` arm (the shape that would let a zeroed statvfs read as a perfectly healthy volume the day it
became live) is GONE. One line changed; the three guards stay put and raise the same typed error. Deleting it
changed NOTHING — proved by running the mandatory suite before and after in the same worktree (the failing
node-id sets are byte-identical) and by a mutation proof (re-introducing the arm, re-spelling it, or burying it
in a comment each turn the source-literal pins RED).

**Fix wave (R3).** "A measurement's AGE is part of the fact." `alerts.py` owns the vocabulary:
`STALE_GAP_FACTOR = 3.0` (the house's EXISTING factor, moved here from `service.py`, which now imports it) and
`derive_measurement_age(sampled_at, *, now_epoch, cfg)` — the age is derived AT RENDER TIME from the ABSOLUTE
stamp (parsed exactly like `Sample.epoch`), the bound is `STALE_GAP_FACTOR × cfg.sample_interval_s` (REUSED, not
re-invented), and no stamp / unparseable / future stamp / no bound ⇒ STALE (fail-closed). The three fragments:
`(sampled 37s ago)` · `(STALE — sampled 4210s ago)` · `(STALE — sampled age unknown)`.
`ReclaimVerdict.sampled_at` carries the absolute stamp (never a pre-computed age); `Alerter.emit` accepts
`sampled_at`; the service's `_current_reading()` returns `(ratio, avail, sampled_at)`; the persisted row's
payload carries the absolute stamp beside the measurement marker (NO snapshot age — an age is stale by
definition). No renderer prints a bare number any more: the `hasattr` exemption that let a fieldless stub
print one was removed and the owner-tap golden was NORMALISED instead (see (A)).

**FINAL wave (A) — the golden pins the age's PRESENCE AND SHAPE.** The normaliser was keyword-anchored
(`\([^()]*sampled[^()]*\)`), so `(sampled later)` normalised to `<AGE>` and the golden still passed. It is now
shape-anchored: `_STRICT_AGE_RE = re.compile(r"\((?:STALE — )?sampled \d+s ago\)")` — the fresh form
`\(sampled Ns ago\)` and the stale form `\(STALE — sampled Ns ago\)`, N an integer ≥ 0 (`sampled 0s ago` is the
N=0 instance of the FRESH shape; the STALE MARKER is what distinguishes stale). The normaliser only ever
collapses a WELL-FORMED age; a malformed fragment is LEFT IN PLACE so the golden's comparison FAILS; a future
parenthetical merely containing the word "sampled" is not swallowed. The strict shape is asserted on the RAW
(pre-normalised) body, via `collect_raw()` / `collect()`. The golden's EXPECTED BYTES ARE UNCHANGED (the
`--derive` output equals the committed golden).

**FINAL wave (B) — the verdict view carries the age.** `alerts.py` gained ONE public helper
`measurement_age_seconds(sampled_at, *, now_epoch)` (reusing the private parse — one parse, one answer;
`derive_measurement_age` keeps its signature and its `(fragment, stale)` shape). `_verdict_view` is now
ADDITIVE: `"sampled_at"` (the absolute stamp), `"measurement_age_s"` (the age in seconds, machine-readable)
and `"measurement_stale"` (bool — true when the age is unknown OR past the bound), all derived at RENDER time
with the service's own config and clock. A verdict with no measurement carries `measurement_age_s = None` and
`measurement_stale = True` (fail-closed). The view's `reason` carries the render-time age fragment, so a reader
of the view ALONE can tell a stale reading from a current one.

**FINAL wave (B2) — the reason and the refusal are dated.** The two evaluator reasons that carry a READING now
name the reading's ABSOLUTE STAMP ("reading stamped <ts>") — the durable fact, never a pre-computed age; the
no-measurement reasons are byte-for-byte unchanged. The two actuation refusals that embed `verdict.reason` now
also carry the RENDER-TIME age fragment, so a reader of a refusal sees how OLD the reading is. A blind verdict
keeps the loud not-measured wording and carries no number.

**FINAL wave (C) — the R3 pins are STRONG-red.** The three R3 pin files no longer import the vocabulary
constants at module level (the import is tolerant), and every behavioural pin asserts the RENDERED SHAPE
through the PUBLIC surface with a regex defined in the test. On the pre-fix code `328524e1b` the three files
give **31 failed / 5 passed, every failure an AssertionError, ZERO "ImportError" and ZERO "ERROR collecting"**;
the 5 still-green nodes are the must-NOT-change pins (their green posture on the pre-fix code is correct).

## What is UNTESTED

- **The live daemon path.** The daemon was never armed and never restarted (fence). The operator surfaces (room
  post, anomaly ledger, watcher fan-out) were exercised only through the alerter's seams against a hermetic
  in-memory SQLite engine; the LIVE room/anomaly services were not. The live PG path was never contacted (the
  `-1.0`/`-1` sentinel and the payload's stamp ride the unchanged columns).
- **The census-ENABLED path.** The census stays DISABLED by design.
- **The chain pin's scope.** `test_measurement_age_chain.py::test_pin_a_the_measurement_age_survives_the_whole_chain`
  walks ONE reading through EVERY hop and asserts at each: `sample.ts` → `verdict.sampled_at` →
  `_current_reading()` → `_alert_once(sampled_at=…)` → `Alerter.emit(sampled_at=…)` (asserted on a direct call
  AND on a real site) → the render (the bare `used_ratio=…/avail=…B.` line ABSENT) → the persisted row
  (`payload["sampled_at"] == sample.ts`, `payload["measurement"] == "ok"`, no snapshot-age key). NOT spanned:
  the actuation dispatch-receipt leg (pinned in `test_verdict_reading_age.py`), the human-alert/owner-tap/api
  renderers (their own pins), and the room/anomaly/watcher fan-out (stubbed).
- **THE FRESH-INSTALL ACCEPTANCE FILE — THE CORRECTED ATTRIBUTION (the previous handoff was WRONG here).**
  `tests/integration/test_fresh_install_disk_watchdog_acceptance.py` runs with `-m integration` (13 tests; it is
  deselected by the default `-m` filter): **9 passed, 4 failed**, and the four failures have **FOUR DISTINCT
  causes — NOT one**:
  1. `test_i_fresh_payload_seeds_the_system_row_and_samples` (line 432): `assert set(outcomes) == {SYSTEM_KEY}` —
     the REAL boot seeder (`ensure_all_system_schedules`) yields one outcome per REGISTERED system schedule, and
     the registry has grown, so the set carries more than the one key the file expects.
  2. `test_ii_sustained_breach_authorises_and_dispatches_a_reclaim_lane` (line 569): "no reclaim lane was
     dispatched on a sustained breach" — the assertion's own verdict repr shows `sustained=True`, `level='cap'`,
     `authorised_by='evaluator'`, `config_valid=True` and a live `token=`: the evaluator sustained and
     authorised the breach and minted a token, so the refusal came from the DISPATCH/fence path. The assertion
     message does NOT carry the refusal string, so no cause is stated by the test itself; the environmental
     blocker in that path is the host-facts fail-closed gate (the same one that reddens the 56 unit tests), and
     this host's key (`ensemble-vm`) is absent from `scripts/maintenance/disk_sweep_host_facts` (which lists
     `host nea` / `host Nguyens-MacBook-Air mac`).
  3. `test_v_every_schedule_fire_records_an_execution_row_and_a_report` (line 1146): the skip report's `metric`
     is `ensemble_disk_watchdog_work_due` while the file expects `ensemble_disk_watchdog_sustained_breach` — a
     RENAMED condition metric in the system-schedule registry against a stale expectation in the file.
  4. `test_the_refusal_vocabulary_is_closed_and_the_override_is_unarmed` (line 1312): `assert
     len(SYSTEM_LOCKED_KEYS) == 14` — the roster carries FIFTEEN `limits.disk_watchdog_*` keys. **This is the
     ONLY one of the four that is the count pin.**
  ALL FOUR are PRE-EXISTING and NOT this commission's: `daemon/config.py`,
  `daemon/services/disk_watchdog/config.py`, `daemon/services/settings_service.py`,
  `daemon/services/system_locked_settings.py`, `daemon/services/system_schedules/registry.py`,
  `daemon/services/system_schedules/seeder.py`, `daemon/services/schedule_condition.py`,
  `daemon/services/disk_watchdog/liveness.py`, `scripts/maintenance/disk_sweep_host_facts`,
  `scripts/maintenance/disk_sweep_fence.sh` and the acceptance file itself are ALL byte-identical between the
  pre-commission base `b860158b1` and the tip. (The previous handoff attributed all four to the count pin —
  that attribution was WRONG and is corrected here.)
- The MIXED case (ratio measured, avail absent) is rendered but not pinned end-to-end.
- The owner-tap golden deliberately does not pin the age's VALUE (normalised to `<AGE>`) — the age's own drift is
  pinned by `test_verdict_reading_age.py` instead.

## Known risks

- **The base suite is RED in this environment (56 failures) and stays red.** One cause: the host-facts
  fail-closed gate ("host facts unresolved - protected set unknown" — this host's key `ensemble-vm` is absent from
  `scripts/maintenance/disk_sweep_host_facts`), which fail-closes every destructive dispatch. These 56 are
  PRE-EXISTING and NOT this lane's: the failing node-id set is byte-identical to the base's at every wave.
  Accept by BASE-DIFF, not by a green count. Filed as anomalies 44b3ee5f / 68286785 / 9a0eb76a / 7fda7a4b /
  0f70c7da / 5d111032 / ccff26dc / b1aecb01 / fba81e0d / aebdfd8e.
- **NAMED COST — R3 is bigger than a label, and it is named here.** The stamp crosses EIGHT hops (`Sample.ts` →
  `service._current_reading()` → `_alert_once` → `Alerter.emit` → `_render_body`/`_persist_row`; and
  `Sample.ts` → `evaluator.evaluate()` → `ReclaimVerdict.sampled_at` → the commission / human-alert / owner-tap /
  level-transition renderers, the two receipts, the job metadata and the notice payload). The FINAL wave adds:
  the view's three keys + its reason suffix; the evaluator's two dated reasons (+~26 chars each); the two
  refusals' age suffix (+~20 chars each). **Named limitations:** (a) the staleness bound uses
  `cfg.sample_interval_s` — the CONFIG's interval (the alerter cannot see the live sampler; in production they
  are the same value because the service constructs the sampler from that config); (b) the age derives from the
  WALL CLOCK, so a clock jump yields a wrong age (a NEGATIVE age is treated as unknown ⇒ fail-closed); (c) the
  rendered BODY is a string — the age inside it is the age AT RENDER TIME (the durable pair is the row's
  `payload["sampled_at"]` + the row's own `ts`); (d) the STALLED notice still carries NO measurement
  (unchanged) — the age of a stalled sampler is reported by the STALLED notice itself, which names the gap;
  (e) `_verdict_view` is time-dependent by design (a byte-wise diff of two views shows the age moving);
  `measurement_age_s` is null when unknown.
- **The golden's strict regex does NOT normalise the third vocabulary form `(STALE — sampled age unknown)`** (it
  has no number). The golden's verdict always carries a stamp, so that form never appears in the golden's
  bodies; a future unknown-age body would FAIL the golden — stricter, not weaker.
- **The reason's text changed** (+ the stamp) and **the view's `reason` value changed** (+ the age fragment), so
  a strict-match consumer of either string would notice. The raw `verdict.reason` is preserved as the prefix of
  the view's reason; no in-repo parser of the reason was found.
- The verdict's `sampled_at` FIELD and the stamp embedded in its `reason` STRING can diverge if a caller mutates
  the verdict with `dataclasses.replace` (the reason string is built at evaluation time). The evaluator always
  sets both together ✓.
- `_current_reading()` reads `sampler.last_sample` AT NOTICE TIME, so a notice about an OLD event carries the
  NEWEST reading — the commissioned "current real reading" contract.
- The sentinel is outside the legal domains, so any consumer assuming `ratio in [0,1]` would see `-1.0`. No such
  consumer exists today (grep-proven); a future reader must filter `ratio >= 0`.
- The tree-wide static pins are LITERAL scans: a future legitimate measured call site carrying
  `used_ratio=0.0` / `avail_bytes=0` would trip them (intended). A genuinely MEASURED ratio of exactly 0.0 still
  renders `used_ratio=0.0000` byte-identically — the pins forbid the PLACEHOLDER, not a true zero.
- The dispatch was TWO waves in each of the first two waves (a real runtime dependency on the alerter's
  contract); the FINAL wave was ONE wave of four modules.

## How to verify

THE SAMPLE PRODUCER (named per the commission): `daemon/services/disk_watchdog/sampler.py::statvfs_sample` →
`DiskWatchdogSample` rows (`disk_watchdog_sample`) → `evaluator.evaluate()` → the verdict (which carries the
reading's `sampled_at` stamp) → the alerter body (`alerts.py::Alerter._render_body`), the operator-facing
disk-pressure surface (the room posts carry the SAME "Observed:" line) and the `disk_watchdog_alert` row
(ratio/avail columns + the payload's absolute stamp). `disk_watchdog_notice` is a DIFFERENT producer (the
owner-tap / human-alert surface) and is NOT the disk instrument.

```bash
# 0. pin the tree under test — the shared venv's editable .pth points at a FOREIGN worktree
cd <TREE_UNDER_TEST> && PYTHONPATH="$PWD" python -c "import daemon;print(daemon.__file__)"   # must print <TREE_UNDER_TEST>

# 1. the suite (the commission's command)
cd <TREE_UNDER_TEST> && env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST \
  -u POSTGRES_PORT -u DATABASE_URL -u PGHOST -u PGPORT -u PGUSER -u PGPASSWORD -u ENSEMBLE_TEST_PG_URL \
  PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 \
  timeout 600 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/services/disk_watchdog/ -q -p no:cacheprovider
#    expected: 736 passed, 56 failed (the 56 are the PRE-EXISTING host-facts family — base-diff them)

# 2. the fresh-install acceptance file (deselected by the default -m filter; run it explicitly)
cd <TREE_UNDER_TEST> && PYTHONPATH="$PWD" timeout 900 /home/nea/ensemble-src/.venv/bin/python \
  -m pytest tests/integration/test_fresh_install_disk_watchdog_acceptance.py -m integration -q -p no:cacheprovider
#    expected: 9 passed, 4 failed — FOUR DISTINCT causes (see "What is UNTESTED"), all PRE-EXISTING

# 3. the tree-wide placeholder pin (must print nothing)
grep -rn 'used_ratio=0\.0\|avail_bytes=0\b' daemon/services/disk_watchdog/ daemon/api.py

# 4. the in-process proof (statvfs vs df; the STALE / FRESH / no-measurement bodies; the verdict view; the refusal)
cd <TREE_UNDER_TEST> && PYTHONPATH="$PWD" python /tmp/dw-nhz-fw3-proof.py
#    expected: the two readers AGREE; a FRESH body "… (sampled 0s ago)."; a STALE body "… (STALE — sampled 4210s ago).";
#              the no-measurement body unchanged; the view carrying sampled_at + measurement_age_s + measurement_stale;
#              a refusal carrying the stamp AND the age fragment; the rows carrying payload["sampled_at"]

# 5. the pins (49 in the fix wave + 27 in the final wave = 76 across 9 files)
tests/unit/services/disk_watchdog/test_sampler_dead_branch_gone.py   (13) R1: the degenerate statvfs RAISES; the dead `else 0.0` is GONE (mutation-proven)
tests/unit/services/disk_watchdog/test_measurement_age.py             (16) R3: the age at RENDER time; fresh/STALE/unknown; the row carries the stamp; the verdict carries it; the mint digest byte-identical
tests/unit/services/disk_watchdog/test_verdict_reading_age.py          (16) R3: every reader ages its reading; a fieldless verdict renders the UNKNOWN-AGE fragment
tests/unit/services/disk_watchdog/test_measurement_age_chain.py         (4)  R3: the END-TO-END chain — sample stamp -> verdict -> service -> alerter -> persisted row
tests/unit/services/disk_watchdog/test_owner_tap_golden.py              (14) A: the golden's STRICT shape on the RAW body; a malformed fragment is not swallowed; RED when the age is DELETED or MALFORMED
tests/unit/services/disk_watchdog/test_verdict_view_age.py              (6)  B: the view carries the age + stamp + staleness; the view is additive; the reason carries the age
tests/unit/services/disk_watchdog/test_reason_age.py                    (9)  B2: the reason carries the reading's stamp; the refusal carries the age; a blind reason stays loud
```

## Bash-raises used

none — every command ran under the 600 s default; the suite runs (~90 s each) and the integration acceptance
run (~55 s) ran as background `proc_run` processes (no raise consumed).

## Complexity self-assessment

**medium** (the band assessed at plan-open and the band this handoff carries). Neither fix wave raised it:
R1 is a one-line deletion plus its pins; R3 is a bounded vocabulary + a bounded plumbing; the final wave is a
bounded test-hygiene change plus three additive view keys and two dated reason strings — no new machinery, no
DB migration (the sentinel and the stamp ride the unchanged columns and the JSON payload), no threshold/mount/
config change, no census-enablement change.

**Recorded deviations from the default plan:**
1. **TWO dispatch waves in each of the first two waves.** The service/api modules have a RUNTIME dependency on
   the alerter's contract (the base `_render_body` formats `f"{used_ratio:.4f}"`, so a `None` raised
   `TypeError`; in `daemon/api.py` the fail-open `except` swallowed it and the alert was silently LOST). The
   `None`-at-the-emit-boundary contract was kept exactly as commissioned; the dependent modules were branched
   from the merged upstream tip and dispatched as wave 2. The FINAL wave was ONE wave of four modules.
2. **TWO revision bounces (wave 1).** (i) `mint_work_due` still laundered an absent measurement into a fabricated
   `0.0` — a site in the evaluator (another module's file), bounced back to the OWNING coder, who fixed it
   (carrying the absence through rather than refusing the mint — refusing would have turned two existing pins in
   files it does not own RED) and added a pin. (ii) The renderers exempted a verdict object carrying no
   `sampled_at` FIELD, so a foreign stub still printed a BARE number — bounced back to the OWNING coder, who
   removed the exemption from all three readers and NORMALISED the owner-tap golden (the one volatile field)
   instead of exempting the renderer, with a new pin for the fieldless case.
3. **ONE revision bounce (fix wave).** The renderers' `hasattr` exemption let a fieldless verdict print a bare
   number — the same defect as (ii) above, closed in the fix wave by the same normalisation discipline.
4. **The FINAL wave's clause tension (recorded, not silently resolved).** The view brief said "additive only:
   do not change any existing key's value" AND "the view's `reason` must carry the age"; the `reason` value
   necessarily changes. The owning module followed the specific clause (the reason's value) and enforced the
   general clause for the other 13 keys, and filed the tension as an anomaly (b1aecb01).
