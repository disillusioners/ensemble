# HANDOFF — bg-queue-peak-gate (sonic-developer)

**REVISION 3 (receipt remediation; feature FROZEN).** The shipped feature code is UNCHANGED by this revision: `git diff --stat c8bd757b4..d81e7bf9c -- <the 26 feature paths>` is **EMPTY**. This revision (a) amends THIS RECEIPT (the honesty artifact) per the six defects the previous verdict named, (b) registers the missing PACKS.md row (reproducibility leg 6), and (c) re-stages as **v0.32.54**. The ONLY source-file change in this commission is the version string written by the repo's own `scripts/bump_version.py patch` (0.32.53 -> 0.32.54; 4 files: `daemon/__init__.py`, `pyproject.toml`, `tests/test_api.py`, `uv.lock`).

Integration branch: `sonic/bgqpg-receipt-v03254` · release tag: **v0.32.54** · version: **0.32.54**
Feature base (the live tip the feature was merged onto, carrying NONE of it): **fc1a077fcfca937db9f96cf3cba80337c3953254**
**SHIPPED RANGE: `fc1a077fc..v0.32.54`** — the tag IS the shipped tip (the commit carrying this receipt; the tip sha is reported to sonic-leader, and tag == tip).
Superseded predecessors: v0.32.50 (staged, never promoted), v0.32.51, v0.32.52, v0.32.53.
Work item: wi-5d91c60d.

## PROMOTE GATE — READ BEFORE ANY CEREMONY

**v0.32.50, v0.32.51, v0.32.52 and v0.32.53 are SUPERSEDED and MUST NOT be promoted.**
**The ONLY promote candidate is v0.32.54 (this re-stage).**

Promoting v0.32.53 is not merely redundant, it is **actively harmful**: its manifest carries `rollback_safe=false`, so once it becomes `current` the NEXT promote captures it as `previous` and **halts pre-flip** at the M5 gate (`promote.sh:751-755`, exit 78 at `:756`) with no stop and no flip, while a manual rollback back to it is refused (`rollback.sh:240-243`) and an adopt into it halts (`lib.sh:12806-12809`, exit 78 at `:12810`). v0.32.53 is a **poisoned rollback target**. Stage and promote v0.32.54 only.

## Files touched across modules

Feature modules (unchanged by this revision; union preserved per module):
- **peak-hours-core** (`sonic/bgqpg-peak-hours-core` @ 18efe0da, merge 8c8249797): `daemon/services/peak_hours.py`, `tests/unit/services/test_peak_hours.py`
- **peak-gates-ab** (`sonic/bgqpg-peak-gates-ab` @ 4a075481, merge 0927039aa): `daemon/services/job_processor.py`, `daemon/services/job_queue_service.py`, `tests/job_queue/test_peak_hours_gates_ab.py`
- **peak-claim-gate** (`sonic/bgqpg-peak-claim-gate` @ 13627075, merge 70a130037): `daemon/repositories/task/repository.py`, `tests/job_queue/test_peak_hours_claim_gate.py`
- **bg-queue-conversion** (`sonic/bgqpg-bg-queue-conversion` @ 057494f9, merges 9a8f31b99 / 08b25ce20 / **791803a8d — the alias restored in this commission**): `daemon/manager.py`, `daemon/migrations/versions/20261210_000001_system_background_queue_to_fifo_peak_gated.sql`, `daemon/repositories/job_queue/queue_repository.py`, `daemon/routers/queues.py`, `daemon/routers/schemas.py`, `daemon/services/job_queue_mgmt_service.py`, `tests/job_queue/test_ensure_system_queues.py`, `tests/job_queue/test_job_queue_mgmt_service.py`, `tests/job_queue/test_system_background_queue_conversion.py`, `tests/job_queue/test_background_queue.py`, `tests/mock_ensure_system_queues.py`, `tests/unit/test_scheduler_deferred_delivery_pin.py`, `tests/unit/test_scheduler_deferred_mechanism_probe.py`
- **oldest-pending-metric** (`sonic/bgqpg-oldest-pending-metric` @ 26f70335, merge b3879b761): `daemon/services/metrics_query/roster.py`, `daemon/services/metrics_query/wiring/adjudication.py`, `daemon/services/metrics_query/wiring/vocab.py`, `daemon/services/metrics_query/wiring/w2.py`, `tests/unit/metrics/test_metrics_family_adjudication.py`, `tests/unit/metrics/test_metrics_family_w2.py`

Revision-3 modules (this commission):
- **packs-row-v03254** (`sonic/bgqpg-packs-v03254` @ `ebeef2904`, merged `e0cdd7073` with `--no-ff`, slot 1): `.agents/tester/PACKS.md` — **+11 lines, insertions only** (one fenced block, PACKS.md:1-10).
- **receipt (integrator)**: `.agents/shared/planning/sonic-team/bg-queue-peak-gate/HANDOFF.md` (this file); version files via `scripts/bump_version.py`.

## What changed

1. **FIFO conversion (dual-driver).** `daemon/migrations/versions/20261210_000001_system_background_queue_to_fifo_peak_gated.sql` (SQLite) and `daemon/manager.py:10721-10737` (PostgreSQL boot-time mirror, inside `_ensure_postgres_columns`, def `:9463`) carry the SAME two statements — **SEMANTICALLY identical** (`UPDATE job_queues SET queue_type='fifo', description=... WHERE queue_name='system_background_queue' AND queue_type='background'`; `UPDATE task SET is_background=FALSE WHERE task.is_background=TRUE AND EXISTS(... ji.job_id=task.work_id AND q.queue_name='system_background_queue' AND ji.deleted_at IS NULL)`). Precision: statement 2 is **not literally byte-identical** — it differs by **2 whitespace characters adjacent to the parens** (`EXISTS ( SELECT` in the .sql vs `EXISTS (SELECT` in the Python mirror); stripping whitespace makes the two byte-equal. Both statements are idempotent by their WHERE guards. **New projects provision as `fifo` at `daemon/services/job_queue_mgmt_service.py:148-156`** (`queue_type="fifo"` literal at `:154`, `concurrency_limit=1`). *Pointer note: an earlier revision cited `daemon/manager.py:10713` for the provisioning site — that is WRONG: `manager.py:10713` is a COMMENT inside the PostgreSQL mirror's comment/SQL region. The provisioning site is the service above.*
2. **Peak-hours pull gate.** `daemon/services/peak_hours.py` is the ONE owner of the predicate. It reads `blueprint_peak_hours_start` / `_end` / `_tz_offset` from the SYSTEM-DEFAULT project's metadata KV (`constants.SYSTEM_DEFAULT_PROJECT_ID`, **`daemon/services/peak_hours.py:147`**; key constants at **`:43-45`**, `MAX_CONTINUOUS_HOLD_SECONDS=86400` at `:46`) — the same SSOT `daemon/routers/settings.py:686` writes to (VERIFIED: writer and reader target the SAME project id — no write/read mismatch). Absent / partial / unparsable window => NO window => always eligible (fail-OPEN). A continuous hold beyond `MAX_CONTINUOUS_HOLD_SECONDS=86400` overrides and admits (`peak_hold_overridden`).
3. **The gates — FOUR peak-gate call sites, covering all three required gates (admission, selection, claim).** **admission** `daemon/services/job_queue_service.py:4169`; **selection** `daemon/services/job_processor.py:1107`; **claim** `daemon/repositories/task/repository.py:4639-4661` and `:5057-5063` (the `peak_verdict_provider` seam at `:517,:645`; bind `is_background_false` at `:5059`, `peak_holds` at `:5065`). A **fourth** site sits inside the same selection path: **`daemon/services/job_queue_service.py:4627`** (`if job.queue_id in peak_gated_ids:` inside `_select_next_eligible_job`, def at `:4244`). Coverage is therefore a SUPERSET of the three required gates — **no gap**.
4. **Suppression visibility + age metric.** `held_for_peak_hours` (`daemon/routers/schemas.py:630`, `daemon/services/job_queue_mgmt_service.py:330,416`) and `oldest_pending_age_seconds` (`daemon/repositories/job_queue/queue_repository.py:353` (`oldest_pending_created_at`), `daemon/services/job_queue_mgmt_service.py:307-316`, `daemon/routers/schemas.py:626`).
5. **Alias restoration (load-bearing).** `daemon/repositories/job_queue/queue_repository.py:412` — `count_jobs_by_status = count_jobs_by_admission`. Without it `daemon/services/job_queue_mgmt_service.py:287,375` raise AttributeError in `list_queues` / `get_queue_with_counts`. Merged as `791803a8d` (module tip `057494f9`) BEFORE anything else.
6. **`concurrency_limit` stays 1** on every `system_background_queue` row (26 per-project rows live at the last measurement).

### Feature contract — 9 non-negotiables, ALL PASS (carried forward VERBATIM)
1. SSOT `constants.SYSTEM_DEFAULT_PROJECT_ID`; absent => admit; no default window in the module — PASS.
2. tz +/-1 min both directions — PASS.
3. midnight wrap — PASS.
4. static — `held_for_peak_hours` readable (fenced-daemon hold NOT verifiable) — PASS (static).
5. `start==end` => admit; in-peak t+24h => `peak_hold_overridden` at 86400 s — PASS.
6. `concurrency_limit=1` kept — PASS.
7. gates key on the reserved NAME only (`is_peak_gated_queue` matches ONLY `system_background_queue`) — PASS.
8. static — `oldest_pending_age_seconds` exists (value not measured) — PASS (static).
9. admission `job_queue_service.py:4169`, selection `job_processor.py:1107`, claim `task/repository.py:4639-4660` + `:5057-5063` plus a FOURTH site `:4627` — a superset, no gap — PASS.
   *Pointer re-derivation note for #9: the claim range closed at `:4639-4661` at the shipped tip (the cited `:4639-4660` omitted the closing paren of the `AND NOT (...)`); the substance of the non-negotiable is unchanged.*

### Acceptance triad (three numbers, labelled — none of them is "a drain")
- **(1) MECHANISM: STAGED, NOT LIVE.** After the promote, `job_queues` rows named `system_background_queue` read `queue_type='fifo'`, `concurrency_limit=1`. **The promote has NOT fired** (see Known risks (xii), Promote gate). Last live measurement: **26 rows, ALL `queue_type='background'`** — this conversion has NEVER been live.
- **(2) PIPELINE: NOT MOVED.** The drain rate is bounded by the **SCANNER's cadence**, its default **12-20 GMT+7** window and the idle gates — **NOT by the queue type**. This release is **NOT a backlog fix**. (Numbers and their provenance: see Known risks (iii) and (xiv).)
- **(3) FEATURE: PROVEN BY EXECUTION.** The gate holds only with a window SET on the SYSTEM-DEFAULT project in a TEST/fenced DB (never the live one). Executed verdict (front door, stub provider): absent/partial/unparsable => admit; in-window => hold; 08:59 admit / 09:01 hold / 16:59 hold / 17:01 admit (tz boundaries both directions); midnight-wrap 22-06 => 23:00 and 05:00 hold, 12:00 admit; `start==end` => admit; in-peak at t+24h => `hold=False reason=peak_hold_overridden streak=86400s`.

### is_background blast-radius census — 15 DECISION sites (+ the pass-through/inheritance sites)
All 15 re-verified against the shipped tree `d81e7bf9c` this revision.
| # | site | kind | effect of clearing the flag |
|---|---|---|---|
| 1 | `daemon/migrations/versions/20261210_000001_system_background_queue_to_fifo_peak_gated.sql:38` | DML (SQLite) | clears the flag on tasks linked to the queue (UP); restores it (DOWN) |
| 2 | `daemon/manager.py:10728` | DML (PostgreSQL live path) | same clear, semantically identical to (1) |
| 3 | `daemon/manager.py:10703` | DML (earlier backfill) | `SET is_background=TRUE` for background-queue tasks — superseded by (1)/(2) |
| 4 | `daemon/repositories/task/models.py:164,260` | column | `is_background` column, `default=False`, indexed |
| 5 | `daemon/services/instance_messaging.py:85` (def `_derive_task_flags_from_queue_type`; logic `:124-134`) | stamp | `background`->True; `fifo`->False — after conversion new tasks are stamped False |
| 6 | `daemon/services/job_processor.py:1331` | stamp | `is_background=(queue.queue_type=="background")` -> False after conversion |
| 7 | `daemon/services/job_processor.py:1437` | stamp | same, second enqueue site |
| 8 | `daemon/services/job_processor.py:1757` | stamp | same, third enqueue site |
| 9 | `daemon/repositories/task/repository.py:791-799` | gate (claim SELECT) | filters `t.is_background = :is_background_true` — cleared tasks leave the background lane |
| 10 | `daemon/repositories/task/repository.py:4639` | write (claim) | claim stamps `task.is_background = false` |
| 11 | `daemon/repositories/task/repository.py:5220` | read | claim-side read of `row.is_background` |
| 12 | `daemon/repositories/task/repository.py:5636` | payload | claimed-row payload carries `is_background` |
| 13 | `daemon/repositories/task/repository.py:6623-6631` | gate (admission) | `flag_column='is_background'`, bind `is_background_false` |
| 14 | `daemon/repositories/job_queue/_idle_predicate_sql.py:1106-1107` | gate (idle predicate) | `flag_column="is_background"` / `:is_background_false` |
| 15 | `daemon/repositories/job_queue/_idle_predicate_sql.py:1416-1417` | gate (idle predicate #2) | same, second predicate |

**Completeness qualification.** The census counts DECISION sites only. These additional sites PASS THROUGH or INHERIT the value and therefore also change behaviour when the flag flips: `daemon/manager.py:12774,12822,12843,12899` (task-creation parameter pass-through), `daemon/repositories/task/models.py:340` (model->dict export), `daemon/services/instance_messaging.py:2944,3308,3695,3730,3848` (stamping call sites), `daemon/repositories/task/repository.py:7388,7858` (child-task inheritance from the parent row), and the historical backfill `daemon/migrations/versions/20260810_000001_fix_idle_gate_stuck_task_flags.sql:48-49`. The decision-site list remains the complete set of places that SET the value.

### Pointer drift — re-derived at the shipped tip (`d81e7bf9c`), this revision
Every file:line pointer above was re-derived against the shipped tree. MOVED (corrected here):
- `daemon/services/peak_hours.py:154` -> **`:147`** (`pid = constants.SYSTEM_DEFAULT_PROJECT_ID`; `:154` is now the except-handler assignment).
- `daemon/services/peak_hours.py:42-45` -> **`:43-45`** (the three `blueprint_peak_hours_*` keys); `MAX_CONTINUOUS_HOLD_SECONDS` at **`:46`**; `:42` is `PEAK_GATED_QUEUE_NAME`.
- `daemon/repositories/task/repository.py:4639-4660` -> **`:4639-4661`** (the cited range omitted the closing paren of `AND NOT (...)`).
- `daemon/services/instance_messaging.py:117-129` -> **def at `:85`**, logic **`:124-134`** (the cited range was the body only).
- FIFO provisioning: `daemon/manager.py:10713` -> **`daemon/services/job_queue_mgmt_service.py:148-156`** (`queue_type="fifo"` at `:154`); `manager.py:10713` is a comment in the PostgreSQL mirror.
CONFIRMED UNCHANGED: `routers/settings.py:686` and `:86-88,:668-670`; `job_queue_service.py:4169`,`:4627`(def `:4244`); `job_processor.py:1107,1331,1437,1757`; `task/repository.py:5057-5063`(bind `:5059`), seam `:517,:645`, `:791-799,:5220,:5636,:6623-6631,:7388,:7858`; `_idle_predicate_sql.py:1106-1107,:1416-1417`; `job_queue_mgmt_service.py:287,307-316,330,375,416`; `queue_repository.py:412,353`; `routers/schemas.py:626,630`; `manager.py:10721-10737,10703,10728,12774,12822,12843,12899`; `task/models.py:164,260,340`; migrations `20261210...:38` and `20260810...:48-49`; `blueprint_scan_service.py:122-141,125,129`.

## What is UNTESTED

- **THE PROMOTE HAS NOT FIRED.** Not re-observed this revision (no prod contact allowed in this lane; the front door owns live state). Last recorded evidence (revision 2): `GET /livez` -> `version":"0.32.49"`; `releases/state.json` -> `current=v0.32.49`, `previous=v0.32.48`, `in_flight=null`. Nothing is live from this feature.
- **The first live application of the migration is UNTESTED.** The PostgreSQL path is the boot-time mirror `daemon/manager.py:10721-10737`; it runs when the daemon starts on the promoted release. It has NO down-path (see Known risks (ix)). Live evidence it has not run: all 26 `system_background_queue` rows still read `queue_type='background'`; `schema_migrations` is EMPTY in production (the `.sql` runner is SQLite-only — `daemon/migrations/runner.py:837-842` early-returns "Skipping migrations for non-Sqlite database").
- **The headline peak-hold behaviour is INERT as configured live.** Zero `blueprint_peak_hours_*` rows exist for ANY project => `is_peak_gated_queue` cannot match => the gate is a no-op. A tester must set the window on the SYSTEM-DEFAULT project (`peak_hours.py:147`; writer `routers/settings.py:686`) in a TEST/fenced DB, NEVER live.
- **The census is a STATIC read** (grep + line inspection of the shipped tree), not an executed behaviour test.
- **No live drain is claimed and none was observed.** See Known risks (iii)/(xiv) for the numbers and their provenance.
- **The repo-wide sweep was NOT completed in this environment** (revision 2's four strategies; see "How to verify"). This revision did not re-attempt it.
- **The v0.32.54 staged payload was NOT measured before this commit.** The stage runs AFTER this commit by design (a post-stage commit would put the tip ahead of the staged payload). The v0.32.54 payload measurement is taken at stage time and reported to sonic-leader — see Known risks (x).
- **The v0.32.54 scripts-pin journal row is produced at stage time**, after this commit. It is read from the journal after the stage and reported to sonic-leader — see Known risks (xi).

## Known risks

- **(i) THREE CONSUMERS, TWO ABSENT-WINDOW SEMANTICS, ONE SSOT.** `daemon/routers/settings.py:86-88,668-670` GET returns DEFAULTS 12-20 GMT+7 when nothing is configured (as if a window existed); `daemon/services/blueprint_scan_service.py:122-141` SKIPS during 12-20 when nothing is configured; `daemon/services/peak_hours.py:14-17` says NO WINDOW => ALWAYS ELIGIBLE. Same three keys, same system-default project, three behaviours. PRE-EXISTING; NOT fixed here.
- **(ii) THE SCANNER'S FALSY-ZERO READ.** `daemon/services/blueprint_scan_service.py:125,129` — `int(value or _DEFAULT)` turns a configured `start=0` (midnight, valid per the 0-23 schema) into 12. Our gate reads it correctly (`is not None`), so the two DISAGREE on midnight windows. PRE-EXISTING, outside this diff; NOT fixed here.
- **(iii) THIS RELEASE DOES NOT MOVE THE BACKLOG COUNTER.** The queue-type conversion removes one gate from the DISPATCH side; the ENQUEUE side is unchanged. A feature that lands and does not move the number is a document, not a fix. Numbers with provenance: **(xiv)**.
- **(iv) THE PG MIRROR RUNS AT DAEMON BOOT.** `daemon/manager.py:10721-10737` executes when the daemon starts; if the daemon is not restarted after the promote, the queue rows stay `queue_type='background'` and the migration has not applied.
- **(v) MERGE-ARITHMETIC / CROSS-LANE PINS.** The 24 pre-existing failures are **16 in `tests/job_queue/`** (`event_driven_completion` x3, `in_progress_guard` x2, `instance_lifecycle_events` x1, `job_answer_tool` x1, `job_feedback_observer` x1, `jober_watch_integration` x3, `n8_hot_path_pin` x1, `terminal_write_census` x2, `watcher_repository_concurrent` x2) and **8 in `tests/unit/metrics/`** — 16 + 8 = 24. All 24 are red AT THE BASE `fc1a077fc` (base leg executed, same node IDs) => ZERO branch-attributable failures. `test_metrics_family_adjudication.py::...::test_the_daemon_diff_is_confined_to_the_allowed_files` shells `git diff --name-only LANE_BASE` — a TREE-LEVEL diff listing 177 changed `daemon/` paths, overwhelmingly OTHER lanes' files. NOT a peak-gate defect.
- **(vi) THE REPO-WIDE SWEEP IS ENVIRONMENT-BOUND IN THIS HOST.** 4 workers exceed the proc's 4 GiB cgroup cap; 2 workers are reaped at ~390 s by the daemon's RAM fleet ledger while host RAM is free; a single serial process is reaped at ~14 min. `tests/e2e/` needs a live daemon on `localhost:8079`.
- **(vii) PRE-EXISTING PACK ARTEFACT.** `tests/packs/g7_unique_index_smoke_test.py:121` calls `sys.exit(0)` at MODULE IMPORT; pytest's `*_test.py` glob collects it and aborts under xdist. Excluded from the pytest scope; run as its own script (PASS, 3/3).
- **(viii) `scripts/maintenance/` IS THE SIBLING LANE'S SURFACE.** This release touches ZERO files under it; a conflict there is not ours — stop and report.
- **(ix) ROLLBACK SAFETY — CORRECTED.** *An earlier revision claimed "the promote cannot auto-roll-back from it". That is WRONG and is corrected here.* The flag is read on the **ROLLBACK TARGET**, not on the release being promoted: `promote.sh:751-755` requires the CAPTURED PREVIOUS to be `rollback_safe=true` or refuses pre-flip (exit 78 at `:756`, no stop, no flip, txn left open); `promote.sh:1396-1403` halts for a human if `previous` is not safe (exit 78 at `:1405`); `rollback.sh:240-243` refuses a manual rollback INTO a target whose manifest says false; `lib.sh:12806-12809` halts an adopt into a non-safe previous (exit 78 at `:12810`). **Consequence:** promoting v0.32.53 is not blocked by its own flag (the captured previous, v0.32.49, is `rollback_safe=true`), but v0.32.53 becomes a POISONED ROLLBACK TARGET that halts the NEXT promote pre-flip. **The ceremony must promote v0.32.54, never v0.32.53 first.** Full statement below.
- **(x) TOOL-USAGE PAYLOAD — which payload was measured, and which journal row belongs to which release.** MEASURED this revision on the **superseded v0.32.50** payload `releases/v0.32.50/tool-usage-artifacts/allowlists.json`: `agents.project-manager.allow` ALLOWS `plane_create_project` (job_pause/job_resume absent); `agents.sonic-leader.allow` ALLOWS `job_pause` + `job_resume` (plane_create_project absent); the committed dev-mode artifact `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` withholds ALL THREE (all-false). *JSON-shape note: the live key is `agents.<persona>.allow`, NOT `.tools.allow`.* **For v0.32.54 the payload to measure is `releases/v0.32.54/tool-usage-artifacts/allowlists.json` — measured at stage time and reported to sonic-leader; the v0.32.50 numbers above are NOT copied forward as v0.32.54's.** The drift warning is **PRE-EXISTING and informational** per `stage.sh:585-600` (the shipped payload is regenerated from the tree being staged, so it is correct by construction): 11 rows in the current journal, spanning 2026-12-09T11:32:56Z, 2026-12-10T11:16:13Z, 11:46:00Z, 12:28:57Z, 12:56:21Z, 2026-12-11T04:54:39Z, 06:47:41Z, 07:02:49Z, 07:49:28Z, 07:56:58Z, 07:58:34Z — each adjacent to the release staged at that moment (the 07:52-08:01 cluster belongs to v0.32.52/v0.32.53). The journal is trimmed to 2026-12-09, so it cannot establish anything earlier than that.
- **(xi) THE STAGE ADVANCED THE EXECUTOR-SCRIPTS PIN — FOUR TIMES.** The pin moved on every stage; all four rows are disclosed (release journal `/home/nea/agents-ensemble/releases/state.json`, event `stage-scripts-advance`):
  `06:50:23Z T_old=fc1a077fc T_new=c8bd757b4 floor=5c301fea` (v0.32.50) | `07:05:30Z T_old=c8bd757b4 T_new=69fca014b floor=5c301fea` (v0.32.51) | `07:52:10Z T_old=69fca014b T_new=0d55c111f6c76dcd448378477d210ba8f979b268 floor=9ef06d62` (v0.32.52; floor moved `5c301fea`->`9ef06d62`) | **`08:01:11Z T_old=0d55c111f T_new=d81e7bf9cd1225d66adeaed2c7ee483cab6df4d6 floor=9ef06d62` (v0.32.53 — THE FINAL PIN ADVANCE OF THE PRECEDING RELEASE)**.
  For **v0.32.54** the advance is **`T_new = the v0.32.54 tag tip (the commit carrying this receipt)`**; **its verbatim journal row is produced at STAGE time, AFTER this commit** — it is read from the journal after the stage and reported to sonic-leader (no second commit is made after the stage; that would put the tip ahead of the staged payload). `coverage=empty(17 paths)` is a HARDCODED LITERAL in the journal message (`stage.sh:1141`); the real gate (`executor_family.sh:391-401`) prints the MISSING list, which was EMPTY => coverage is COMPLETE.
- **(xii) THE RECEIPT/CARRIER RANGE — the "0 files under agents/" claim was FALSE at the shipped range.** *An earlier revision asserted "the review range touches 0 files under `agents/`".* **That is true ONLY at `fc1a077fc..c8bd757b4`, the range the fix was VALIDATED against** (`git diff --stat fc1a077fc..c8bd757b4 -- agents/` = EMPTY). **At the SHIPPED range `fc1a077fc..d81e7bf9c` it is FALSE: MEASURED 3 files** — `agents/ari/skill-set.yaml`, `agents/ari/skills-template/resource-threshold-response.md`, `agents/ari/skills-template/lane-disk-sweep.md`. These are **sibling-lane (ari) deltas this receipt CARRIES but did not author**. The feature's OWN path set is unchanged between the two tips: `git diff --stat c8bd757b4..d81e7bf9c -- <the 26 feature paths>` = EMPTY.
- **(xiii) NOTHING IS LIVE; v0.32.50/51/52/53 MUST NOT BE PROMOTED.** See the Promote gate. v0.32.54 is the ONLY promote candidate. The v0.32.50 stage was never promoted; v0.32.53 carried `rollback_safe=false source=explicit=false` and is a poisoned rollback target.
- **(xiv) ARITHMETIC — labelled, contradicted, and one figure WITHDRAWN.** The previous revision asserted BOTH "7 scan runs in 7 days" AND "~one run per ~11 h" (risk (iii)) — 7 runs at 11 h spacing is ~3.2 days, not 7; 7 runs in 7 days is a ~24 h cadence. **The two cannot coexist. Resolution: KEEP "7 scan runs in 7 days" (a count over a stated window) and WITHDRAW "~one run per ~11 h"** as an inference that is arithmetically incompatible with it and that no measurement in this lane supports.
  **The tree cannot arbitrate the cadence.** `daemon/services/blueprint_scan_service.py` registers NO cadence constant; its window defaults ARE in the tree (`_DEFAULT_PEAK_START=12` `:46`, `_DEFAULT_PEAK_END=20` `:47`, `_DEFAULT_TZ_OFFSET=7` `:48`), and the job registration is `min_interval_hours = 5.0` (`daemon/manager.py:5294`, job `blueprint_daily_scan`), which the service's OWN docstring contradicts ("every 24 hours", `:54-56`). Cadence is RUNTIME state (persisted `blueprint_scan_last_run`, the runtime peak window, `auto_rebuild_enabled` — itself contradictory: `config.py:8041` default True vs service docstring ~`:107` default False) and is ABSENT from the tree. So "7 runs in 7 days" is a prior-lane COUNT, labelled as such and NOT re-verified here.
  **"24 applied in the last 7 days" is WITHDRAWN as superseded** by the front door's measurement of **245 applied in 3 days (2026-12-11)** — kept visible here, marked WITHDRAWN, never silently dropped. No replacement number is invented in this lane and NO prod query was run.
  Every number and its provenance:
  | number | source | window | timestamp | environment | measured by | status |
  |---|---|---|---|---|---|---|
  | 26 rows `queue_type='background'`, `concurrency_limit=1` | live `job_queues` | point-in-time | revision 2 (pre-2026-12-11) | live prod | prior lane | current (not re-verified here) |
  | 7 scan runs | scanner run count | 7 days | prior lane | live prod | prior lane | KEPT (count; not re-verified) |
  | ~1 run / ~11 h | inferred spacing | — | prior lane | live prod | prior lane | **WITHDRAWN** (incompatible with the 7-in-7 count) |
  | 3218 `status='available'` / 3146 `applied` | `project_blueprint_pending_updates` (project 83da04de) | point-in-time | prior lane | live prod | prior lane | current (not re-verified here) |
  | 624 available rows created | pending-update rows | 7 days | prior lane | live prod | prior lane | kept as a count (not re-verified) |
  | 24 applied | pending-update rows | 7 days | prior lane | live prod | prior lane | **WITHDRAWN** — superseded |
  | **245 applied** | front door | **3 days** | **2026-12-11** | live prod | **front door** | **CURRENT** |
- **(xv) THE RUNBOOK SECTION LABEL WAS WRONG.** The rollback-safety constraint sentence lives in `docs/runbooks/upgrade-drills.md` **§5 (DR-4), line 292 — NOT §2**. §2 is DR-1 tempfail. Quoted verbatim: *"Releases built from this repo derive **`rollback_safe=false`** — the migration set contains `DROP TABLE` (→ `contains_contract_phase=true`). DR-4's rollback legs (b)/(c) therefore stage drill releases with the documented **`ENSEMBLE_ROLLBACK_SAFE=1` author override at STAGE time** (`stage.sh`'s sanctioned author-call knob — P2.1 demo-evidence precedent: drill payloads are byte-identical across the drill set, so intra-set rollback is schema-neutral). **Record EVERY use of the override in the evidence.** Real releases from this repo keep the derived `false` until the migration set is delta-scoped."* NOTE: the phrase "sanctioned for DRILL releases only" was the previous handoff's GLOSS; the runbook does not use the word "only".

### rollback_safe statement for the release this ships (v0.32.54)

**What the flag gates.** Schema-drift safety (D-FA4.5) of a ROLLBACK TARGET — not data-state reversibility, and not the release being promoted.

**v0.32.54 ships `rollback_safe=true source=explicit=true`.** Reason: stage-time `ENSEMBLE_ROLLBACK_SAFE=1`, which `stage.sh`'s own override-legitimacy rule sanctions ("only set `ENSEMBLE_ROLLBACK_SAFE=1` when the migration delta between the previous release tag and `$VERSION` is EMPTY", comment `stage.sh:429-431`) because the delta **`v0.32.53..v0.32.54` is EMPTY** — v0.32.54 adds no `.sql` (`git diff v0.32.53 v0.32.54 -- daemon/migrations/versions/` = EMPTY). This matches its siblings v0.32.51 and v0.32.52, which both staged `true explicit=true`.

**Why v0.32.53 shipped `false`.** It was staged with the EXPLICIT operator override `ENSEMBLE_ROLLBACK_SAFE=0` (journal verbatim: `release v0.32.53 staged at /home/nea/agents-ensemble/releases/v0.32.53 (rollback_safe=false source=explicit=false) — awaiting ceremony (promote.sh owns current)`). That is an explicit CHOICE, not a derivation: with the override unset, the `CONTAINS_CONTRACT_PHASE=true` branch refuses with `exit 78` (`stage.sh:433` warn / `:437` exit). The four staged releases disagree with **no mechanical difference between them** — v0.32.53's migration delta vs v0.32.52 is EMPTY of migrations (the migration landed in v0.32.50), so `=1` was mechanically legitimate for v0.32.53 too.

**What would make it true**: `=1` at stage time, when the migration delta since the previous release tag is EMPTY (as here).

**Residual disclosure (state plainly).** `rollback_safe=true` asserts SCHEMA-drift safety, **not data-state reversibility**. For this migration the live PostgreSQL path is the BOOT-TIME MIRROR in `daemon/manager.py:10721-10737`, which has **NO down-path**, and the `.sql` runner is **SQLite-only** (`daemon/migrations/runner.py:837-842`), so the migration's DOWN section does not exist on PostgreSQL. An automatic rollback restores the **BINARY only**; the old binary's background-lane selection filters on `queue_type='background'` / `task.is_background=TRUE`, and the migration CLEARED exactly those, so a binary rollback applied AFTER the migration has run leaves the background lane selecting **ZERO tasks (silent starvation)**. **"The migration applied" is the point of no automatic return**; re-applying the inverse UPDATEs is a HUMAN step.

**Tension disclosed.** `docs/runbooks/upgrade-drills.md` §5 says real releases "keep the derived `false` until the migration set is delta-scoped" (`=1` called an "author-call knob"), while ADR-035's rider legitimises `=1` by a delta-scoped test — *"The full-history grep is **not delta-scoped** between the previous release tag and `$VERSION` — it fires on DDL applied upstream of the staged release too, where it has no bearing on THIS release's rollback semantics."* (ADR-035, `.agents/shared/planning/self-restart-upgrade-phase2/decisions.md:218`; rider at `:238`). Practice has already departed from the runbook reading: v0.32.51 and v0.32.52 staged `=1` on this same live install dir.

### IN-REPO POINTER STALENESS (disclosed, NOT fixed — out of scope)

`stage.sh`'s own comment at **`:424`** says the full-history destructive-DDL grep is at "`stage.sh:163-171`". **That pointer is STALE at this tip**: `:163-171` is now the `--allow-stale-stage` case arm; the grep actually lives at **`:408-412`** (block `:408-413`). Editing `stage.sh` is out of scope for this commission (not feature code) — disclosed so no reviewer re-derives it.

### Leg 6 — PACKS.md registration (PREVIOUSLY NOT REGISTERED; NOW REGISTERED)

The previous lane's Leg 6 read: *"No new row registered: pytest files were invoked directly; no new pack script was added under test/packs/. Reproducibility relies on the command lines recorded in Legs 1-2."* — and that RESULTS file lives in an EPHEMERAL SCRATCH path (`/home/nea/.ens-scratch/bgqpg/tip/.agents/tester/RESULTS/...`, UNTRACKED, not in the repo), so reproducibility rested on nothing durable.

**NOW REGISTERED**: `.agents/tester/PACKS.md` **lines 1-10** (block `<!-- bgqpg-peak-gate-pack-20261211-begin -->` .. `-end -->`; table row `bgqpg_peak_gate_pack` at **line 9**), naming the five COMMITTED test files from the tree — `tests/unit/services/test_peak_hours.py` (18), `tests/unit/test_settings_peak_hours.py` (10), `tests/job_queue/test_peak_hours_claim_gate.py` (9), `tests/job_queue/test_peak_hours_gates_ab.py` (10), `tests/job_queue/test_system_background_queue_conversion.py` (8) = **55 nodes** — with the exact per-variable-scrubbed runnable command, the date (2026-12-11), the interpreter (Python 3.13.15 / pytest 9.0.2), and the pass receipt (`55 passed in 13.80s`). Registration is ADDITIVE: PACKS.md 6595 -> 6606 lines, insertions only, no existing row dropped, reordered or duplicated. Guard: `tests/unit/test_packs_row_citations.py` -> **3 passed** on the merged tree.

## How to verify

**REVIEW RANGE = `fc1a077fc..v0.32.54`** — base `fc1a077fc` is the LIVE tip the feature was merged onto (it carries NONE of this feature), so `base..tag` is the WHOLE feature PLUS the receipt/packs/version amendment. For the amendment ALONE the delta of interest is `d81e7bf9c..v0.32.54` (doc + PACKS.md + version string only).

Feature suites (exact files, runnable from the merged tree) — same five-file command registered in PACKS.md:
```
cd <merged-tree> && env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG -u PGHOST -u PGPORT -u PGUSER -u PGPASSWORD -u PGDATABASE -u PLANE_MCP_URL -u PLANE_MCP_API_KEY -u PORT ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/services/test_peak_hours.py tests/unit/test_settings_peak_hours.py tests/job_queue/test_peak_hours_claim_gate.py tests/job_queue/test_peak_hours_gates_ab.py tests/job_queue/test_system_background_queue_conversion.py --tb=short -q -rfE -p no:cacheprovider --timeout=120
```
Citation guard (registry integrity):
```
cd <merged-tree> && <same env> /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_packs_row_citations.py --tb=short -q -rfE -p no:cacheprovider --timeout=120
```

### Test-suite receipts
- **Feature suites (five files, COMPLETE)** — revision 2: `55 passed, 46 warnings in 13.06s` (rc=0). Revision 3 re-ran the same five files in the packs module: `55 passed, 46 warnings in 13.80s` (rc=0).
- **Citation guard on the MERGED tree** — `3 passed in 8.08s` (rc=0).
- **Feature chunk (COMPLETE)** — `24 failed, 3450 passed, 38 skipped, 3 deselected in 1068.85s` (rc=1); **BASE LEG (EXECUTED, identical)** — the same 24 node IDs at `fc1a077fc` => **ZERO branch-attributable failures**.
- **Excluded pack, as its own script** — `bash tests/packs/g7_unique_index_smoke_test.sh` => `RESULT: PASS` (3/3).
- **Repo-wide sweep — ATTEMPTED, NOT COMPLETED** (revision 2; four strategies, RAM-reaped; `tests/e2e/` needs a live daemon). NOT re-attempted this revision.

Live checks after the promote (provisioned DB path, PostgreSQL `ensemble_prod` — the CEREMONY lane runs these; this lane ran no prod query):
```
psql ... -c "select queue_type, concurrency_limit, count(*) from job_queues where queue_name='system_background_queue' group by 1,2;"
psql ... -c "select status, count(*) from project_blueprint_pending_updates group by 1;"
psql ... -c "select meta_key, meta_value from project_metadata_records where meta_key like 'blueprint_peak_hours%';"
```
Expected after the first live boot on the promoted release: `queue_type='fifo'`, `concurrency_limit=1`, 26 rows; and — for (3) only — the three `blueprint_peak_hours_*` rows on the system-default project, set in a TEST/fenced DB.

## Bash-raises used

- **Stage (v0.32.54)** — the pre-authorized 1800 s raise (PyInstaller build + FE payload + copy). Run as a background proc, not a blocking bash call; no other command exceeded the 600 s default.
- **FE build** — `npm ci` + `scripts/upgrade/_build_frontend.sh`, background proc under the same raise.
- Failed-worktree-add probe: one `git worktree add` batch was REFUSED by the harness repo-root probe; re-issued as single commands (no state changed). Not a bash-raise.
- No force-push, no `--tags` push, no `--force`/`-D` worktree/branch removal, no `git add -A`, no `git stash`.

## Complexity self-assessment

**MEDIUM** (unchanged). The feature code was NOT authored in this commission and is unchanged (`c8bd757b4..d81e7bf9c` over the feature paths = EMPTY). The depth is in RELEASE MECHANICS and RECEIPT HONESTY: re-deriving ~35 file:line pointers at the shipped tip, reconciling arithmetic with labelled provenance, correcting the rollback_safe semantics (target-vs-release, four gate sites), disclosing two in-repo/runbook pointer faults, and executing bump -> merge -> push -> tag -> FE-rebuild -> stage -> Close Gate. No high-coupling or risky design decision was required; the split was one writing module (PACKS.md) plus three read-only evidence modules (pointer audits + payload/journal evidence) and the integrator's receipt.
