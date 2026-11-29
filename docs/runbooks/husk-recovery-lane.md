# Runbook — the engine-native husk-recovery lane (`husk-recovery`)

Lane: `fix/never-dispatched-husk-recovery` @ base `5cc5912f7` · Commission: never-dispatched-husk-recovery · Design of record: `.agents/shared/planning/never-dispatched-husk-recovery/architecture-recommendation.md` (D3.12 / D3.13 / D7.5 / D7.9 / D7.12) · Durable evidence: `evidence.md` (same dir).

**Status: STAGED ONLY — the lane ships DORMANT and this ladder is DOCUMENTED, NOT EXECUTED (ruling R4). The Emperor's promote ceremony owns every flip.** Nothing in this document authorizes an operator to arm the lane on live.

## 1. What the lane is

`husk-recovery` is an engine-native job (one paragraph version of design D3): the reconcile-on-read half of the never-dispatched-husk fix. On its own cadence (default 300 s, `SERVICES_HUSK_RECOVERY_INTERVAL_SECONDS`) it classifies husk candidates (spawned instances that never received their dispatch) and class-4 rows (non-terminal instances whose LATEST task is terminal with no live task), writes `observed` rows into `husk_recovery_ledger`, and ACTS only when explicitly armed — identify before it re-dispatches, refuse before it acts, one audit row per act. **Observe-only by default** (`ENSEMBLE_HUSK_RECOVERY_MODE=observe`); the intake half (Seam A) makes inbound loss LOUD and re-dispatchable independently of the lane's mode.

## 2. The two subjects (evidence of record: `evidence.md`)

| Specimen | What it is | The lane's disposition |
|---|---|---|
| `4ae353b5` | BY-DESIGN idle — a native Discord `/new` conversation root: `idle`, v1, evidence-free, `source_type=discord`. Gate 0: stamp absent ⇒ structural test ⇒ CONVERSATION ⇒ `BY_DESIGN_IDLE_INFERRED` | **LEAVE. Never touched by lane tests or acts** — the refusal rule fails conjuncts 2, 5 and 8 by construction. It appears in the `by_design` list, never in the husk list |
| `375b80f3` | **Class-4 zombie** — `project-manager` ROOT, `running` 51 h, its task `48253` FAILED 11 s after a restart wiped its message; latest task terminal, no live task | **The FIRST PROPOSED ACTION once `ACT_TERMINALIZE=1`** (step 4 of the ladder) — proposed by the plan, executed only by the armed lane at the Emperor's ceremony. NEVER touched by lane tests (shape fixture with synthetic uuids only) |

The one-line discriminator is **CONVERSATION vs WORK** (Gate 0): a conversation root with an empty dispatch record is a session, not a husk; a WORK-kind row (or any row with an actionable stamp) with a terminal latest task is a class-4 zombie. Neither specimen is contacted by any lane test.

## 3. Switch hierarchy (design D3.12 verbatim — widest → narrowest; a narrower switch never widens a wider one)

```
ENSEMBLE_ENGINE_ENABLED                 # 1 — does the engine tick loop run at all?
  → ENSEMBLE_ENGINE_SHADOW_MODE         # 2 — is due-ness evaluated but execution skipped (shadow)?
    → SERVICES_HUSK_RECOVERY_USE_ENGINE # 3 — the lane's kill-switch / ownership key (lane OFF ⇒ tick skips it)
      → ENSEMBLE_HUSK_RECOVERY_MODE     # 4 — observe | act (default observe)
        → ENSEMBLE_HUSK_RECOVERY_ACT_TERMINALIZE  # 5 — class-4 terminalize-to-match   (default 0)
        → ENSEMBLE_HUSK_RECOVERY_ACT_REDISPATCH   # durable re-dispatch               (default 1)
        → ENSEMBLE_HUSK_RECOVERY_ACT_NUDGE        # parent nudge                      (default 1)
        → ENSEMBLE_HUSK_RECOVERY_ACT_NOTIFY       # user-facing loss notices          (default 0)
        → ENSEMBLE_HUSK_RECOVERY_ACT_RETIRE       # UNRECOVERABLE_OWNER_GONE retire   (default 0)
```

Measured defaults in `daemon/services/husk_recovery.py` (`ACT_DEFAULTS`): terminalize 0 / redispatch 1 / nudge 1 / notify 0 / retire 0. The engine keys are read by `daemon/services/engine/killswitch.py` in exactly this order.

**Granularity:** levels 1–3 are boot/resolver inputs (restart- or resolver-scoped — flipping them needs a daemon restart to take effect); levels 4–5 are read by the executor on **every tick** (tick-scoped — a flip lands at the next 300 s tick, no restart). Design §10-Q2 ("are `os.environ` flips reachable without a restart on the live daemon?"): structurally answered by that granularity — levels 4–5 yes (tick-scoped read), levels 1–3 no (restart required); the END-TO-END live confirmation (a real flip observed on the running daemon) is **verify at ceremony**.

## 4. THE ARMING LADDER — DOCUMENTED, NOT EXECUTED (R4)

Design D3.13 as re-sequenced by D7.5 (class 4 is the cheapest first action). **This ladder is the Emperor's at promote; the lane does NOT execute it.**

| Step | State | What it proves | Rollback |
|---|---|---|---|
| 0 | Staged release (Seams A + B + C + E) through tester + approver gates; live untouched | — | — |
| 1 | Boot with defaults: engine enabled, shadow ON, lane flag unset, MODE=observe | Job registered (version 1); a `SKIPPED_SHADOW` `engine_runs` row every 300 s — "dormant is not absent" | none needed |
| 2 | Confirm the pilot's flag is OFF/unset (`SERVICES_ORPHAN_WATCHER_SWEEP_USE_ENGINE`), then `ENSEMBLE_ENGINE_SHADOW_MODE=0` + `SERVICES_HUSK_RECOVERY_USE_ENGINE=1`, MODE=observe (restart-scoped) | First real executor run: `SUCCEEDED` runs, ledger `observed` rows (DEDUPED per `(instance, classification)` per `boot_id` — a steady population writes NO new row per tick; `observed` rows are retained 30 days by the lane's own prune; act / refusal / loss rows are never pruned), ZERO acts; parity check vs the read-only detector; **the class-4 population is reported explicitly — the first count is the BASELINE (compare: 23 stranded-running, class_2 = 18 measured 2026-11-26)** | shadow ON (or flag `0` — tick-scoped) |
| 3 | Hold MODE=observe ≥ 24 h (one full age-floor cycle) | Classification stable; `4ae353b5` reads `BY_DESIGN_IDLE_INFERRED` / LEAVE; the `375b80f3` shape reads `ZOMBIE_TERMINALIZE_TO_MATCH` + `refused:act-switch`; completed-latest roots read `SESSION_IDLE_BY_DESIGN` (not counted); completed-latest children `COMPLETED_NOT_LANDED_CHILD` (surface-only) | — |
| 4 | `MODE=act`, **`ACT_TERMINALIZE=1`**, `ACT_REDISPATCH=0`, `ACT_NUDGE=0`, `ACT_NOTIFY=0`, `ACT_RETIRE=0` (tick-scoped) | **First mutations = class 4 ONLY:** terminalize-to-match of zombies whose latest task is FAILED or CANCELLED (a COMPLETED latest task is NEVER terminalized in v1 — a root is a reusable session, a child belongs to the landing ladder; no payload, no re-dispatch, one conditional transition + one audit row, both in ONE transaction). `375b80f3` is the first proposed action | `ACT_TERMINALIZE=0` (or `MODE=observe`) — tick-scoped; an act's reversal is an operator revive (`send_message` to the terminal instance revives it) |
| 5 | `ACT_REDISPATCH=1`, `ACT_NUDGE=1` (tick-scoped) | Durable re-dispatches + parent nudges only | `ACT_REDISPATCH=0` / `ACT_NUDGE=0` |
| 6 | `ACT_NOTIFY=1` (optional) | User-facing notices for `RECOVERABLE_REUSABLE_PAYLOAD_LOST` | `ACT_NOTIFY=0` |
| 7 | `ACT_RETIRE=1` (optional, LAST) | Retire of `UNRECOVERABLE_OWNER_GONE`, non-protected only, audit row per act | `ACT_RETIRE=0` |

> **⚠ G1 COUPLING WARNING (bold by design):** flipping the estate-wide `ENSEMBLE_ENGINE_SHADOW_MODE` is ALSO the green-light for the engine pilot (the orphan watcher). Read the pilot flag FIRST (step 2) and take the first armed window in a quiet one. There is no per-job shadow posture (design G1).

Knobs an operator may see in the code (all measured, `daemon/services/husk_recovery.py`): tick budget `TICK_MAX_RUNTIME_S=45`, per-tick act cap `ACT_CAP_PER_TICK=5`, retire cap `RETIRE_CAP_PER_TICK=2`, per-row attempt budget `ATTEMPT_BUDGET=3`, act timeout `ACT_TIMEOUT_S=20`, age floors 900 s (stamped inbound only) / 86400 s (everything else), candidate caps `CLASSIFY_CAP_PER_TICK=200` (never-dispatched steps) and `CLASS4_CAP_PER_TICK=200` (the class-4 step's OWN cap).

## 5. Reading the ledger (`husk_recovery_ledger`)

`kind` vocabulary — exactly 8, CHECK-constrained, fail-closed at the DB (D3.11): `observed | loss | redispatched | nudged | notified | retired | refused | terminalized` (`terminalized` added cycle 2).

`classification` vocabulary — exactly 18, CHECK-constrained (D3.8a): the never-dispatched family (`BY_DESIGN_IDLE`, `BY_DESIGN_IDLE_INFERRED`, `PROTECTED_SURFACE`, `AMBIGUOUS_SURFACE`, `UNRECOVERABLE_IDENTITY_LOST`, `UNRECOVERABLE_OWNER_GONE`, `UNRECOVERABLE_DISPATCH_FAILING`, `RECOVERABLE_REUSABLE_PAYLOAD_LOST`, `RECOVERABLE_RECONSTRUCTABLE`, `RECOVERABLE_REDISPATCHABLE`), the class-4 family (`SESSION_IDLE_BY_DESIGN`, `COMPLETED_NOT_LANDED_CHILD`, `ZOMBIE_TERMINALIZE_TO_MATCH`, `ZOMBIE_IDLE_SUSPECTED`, `ZOMBIE_WITH_LIVE_CHILDREN`), and the torn-pair refusals (`TORN_INSTANCE_WITHOUT_MAPPING`, `TORN_SPOOL_PAYLOAD`, `TORN_STAMP_WITHOUT_SPOOL` — counted SEPARATELY so the observe phase trends the stop-path generator, F22). `HELD_USER_ORIGIN` is RETIRED. A NULL classification passes (the intake loss row carries none); any other value is REFUSED by the CHECK.

Other columns: `rule` (the refusal-rule id that refused an act), `actor` (`intake` for loss rows vs `husk-recovery` for lane rows), `idempotency_key` (UNIQUE where not null — join a duplicate redelivery back to its `redispatched` row via `detail.idempotency_key`), `attempts`, `detail`.

**Retention / prune rule (n-b):** `observed` rows are DEDUPED per `(instance, classification)` per `boot_id` (written only on first-seen per boot or on classification CHANGE) and are pruned by the lane's OWN sweep after `OBSERVED_RETENTION_DAYS = 30`, in batches of `OBSERVED_PRUNE_BATCH = 5000`, at most daily (`OBSERVED_PRUNE_INTERVAL_S = 86400`). **`act` / refusal / `loss` rows are NEVER pruned** — they are the audit trail. Un-deduped, a steady population would write ≈ 57,600 rows/day; the dedup is what makes 30 days bounded.

Queries an operator actually runs:

```sql
-- counts by (kind, classification)
SELECT kind, classification, count(*) FROM husk_recovery_ledger GROUP BY 1, 2 ORDER BY 3 DESC;
-- latest row per instance
SELECT DISTINCT ON (instance_id) instance_id, created_at, kind, classification, rule
  FROM husk_recovery_ledger WHERE instance_id IS NOT NULL
  ORDER BY instance_id, created_at DESC;
-- refusals by rule, last 24 h
SELECT rule, count(*) FROM husk_recovery_ledger
  WHERE kind = 'refused' AND created_at > now() - interval '24 hours' GROUP BY 1;
-- class-4 terminalized rows (step-4 audit)
SELECT instance_id, created_at, detail FROM husk_recovery_ledger WHERE kind = 'terminalized' ORDER BY created_at DESC;
-- torn refusals (the F22 trend signal)
SELECT classification, count(*) FROM husk_recovery_ledger
  WHERE classification LIKE 'TORN_%' GROUP BY 1;
```

`engine_runs` is **LANE LIVENESS ONLY** (`SUCCEEDED` / `SKIPPED_SHADOW` / `SKIPPED_KILL_SWITCHED` / `SKIPPED_OVERLAP` / `FAILED_BACKOFF`) — never the audit trail; its retention knob has no sweep (G12). Read the ledger for truth.

## 6. Read surface — the `instance_read` husk list

The detector's read surface renders per row: `intent` (the dispatch-intent stamp kind: `inbound-message` / `schedule-fire` / `spawn-brief` / `none-by-design` / absent), `by_design` (`stamped` — an explicit `none-by-design` stamp; `inferred` — the structural conversation test on a legacy row; `none`), `classification` (the 18-code vocabulary above), and `lane_disposition`. **How to read the by-design lists:** `BY_DESIGN_IDLE_INFERRED` rows are a SEPARATE list, not husks — an operator seeing a session there does nothing; the husk list is actionable-candidates only (Gate 0: when a stamp is PRESENT it decides — `none-by-design` ⇒ exempt whatever the structure; `inbound-message` on a conversation root ⇒ a CANDIDATE, the lost-Discord-inbound case). The mapping's `message_id IS NULL` is NOT a signal (12 of 14 Discord-root mappings carry NULL — the normal state).

## 6b. Reading `instance_health` — the by-design lists

`instance_health` (the wedge report — `daemon/tools/instance_read.py:1112`, `async def instance_health(stale_minutes=...)`) runs SEVEN read-only detectors and never repairs anything. It is a DIFFERENT surface from the `instance_read` husk list of §6 (which is the detector's classification read surface); `instance_health` is the operator's WEDGE report. The by-design lists live ON the seventh detector row (`never-dispatched-husk`), not at the top level of the payload.

**What `stale_minutes` does — and does NOT do.** It sets the idle threshold in seconds (`threshold_seconds = stale_minutes * 60`) for the FIRST SIX detectors (`stale-running`, `waiting-on-a-dead-parent`, `question-paused-without-task-row`, `zombie-pending`, `orphans`, `failed-with-unreported-result`). It does NOT touch the seventh detector: `never-dispatched-husk` uses its own age floor `DEFAULT_HUSK_MIN_AGE_SECONDS` (86400 s) — a husk is aged ≥ 24 h regardless of the `stale_minutes` you pass. Passing `stale_minutes=90` will not hide a 25-hour husk, and `stale_minutes=1` will not surface a 23-hour one.

**The seventh detector's extra fields** (`daemon/tools/instance_read.py`, `_build_health_report` at `:1872`; the Gate-0 helper at `:1641` `_husk_gate0`; the row builder at `:1674` `_by_design_row`): in addition to the standard row shape (`detector`, `instances`, `count`, `disagreement_pin`), the `never-dispatched-husk` row carries:
- `by_design_stamped` — rows that WOULD have been husks but were exempted because an explicit `none-by-design` stamp was present (a positive declaration — e.g. `none-by-design/slash-new`, `none-by-design/operator-mapping`).
- `by_design_inferred` — rows that WOULD have been husks but were exempted by the STRUCTURAL conversation test on a legacy (pre-stamp) row.
- `evidence_legs` — `"ok"` or `"degraded"`; `"degraded"` means an evidence leg could not run, so the husk `count` is a LOWER BOUND, not the truth.
Each by-design row carries `instance_id`, `agent_id`, `status`, `idle_seconds` (the AGE since `created_at` — a husk never did anything, so "idle since" has no answer), `pause_marker`, `detail` (e.g. `"by-design idle (stamped); intent=none-by-design; excluded from the husk list and count"`), `intent`, `by_design` (`"stamped"` or `"inferred"`), `parent_id`, `source_type`.

**How to read the by-design lists — they are EVIDENCE, not defects:**
- A by-design row is a session the detector PROVED would otherwise be a husk candidate, but Gate 0 (`_husk_gate0`) exempted it. It is reported so an operator can DISAGREE with the exemption — not because anything is broken.
- `by_design_stamped` (`by_design="stamped"`) maps to the ledger classification **`BY_DESIGN_IDLE`** — the operator (or the `/new` path) declared it a session. If you believe it is actually a husk, the stamp is wrong: fix the stamp, do not delete the row.
- `by_design_inferred` (`by_design="inferred"`) maps to **`BY_DESIGN_IDLE_INFERRED`** — a pre-stamp row whose structural kind is a conversation (Gate 0's `_is_user_facing_root(parent_id, source_type)`). The specimen `4ae353b5` lands here. If you disagree, the disagreement is about the structural test, not about this row.
- Neither list is a husk, and neither counts toward `total_flagged`'s husk contribution. The husk `count` is the actionable population only.
- Relation to the class-4 family: `SESSION_IDLE_BY_DESIGN` (a running root with a COMPLETED latest task — the lane's observe-only class) is a DIFFERENT class produced by the lane's class-4 classifier, NOT by `instance_health`. `instance_health` does not render class-4 rows; the lane does (ledger `observed` rows + the detector report). Do not conflate the two.

**Operator disagreement playbook:** a by-design row you think is a husk is a disagreement about the EXEMPTION, not about the detector. Check (in order): (1) does the row carry a `none-by-design` stamp that should not be there? (2) for inferred rows, is `source_type` actually `discord`/a conversation source, or was it mis-stamped? (3) is the row's `age` past the 24 h floor? If all three hold and you still disagree, file it as a routed finding — the lane never auto-acts on a by-design row.

## 7. Rollback / disable

- Stop the lane entirely: `SERVICES_HUSK_RECOVERY_USE_ENGINE=0` (tick-scoped, no restart — level 3 read per tick).
- Stop ACTS only, keep observing: `MODE=observe` (tick-scoped).
- Stop one act family: the matching `ENSEMBLE_HUSK_RECOVERY_ACT_*` = 0 (tick-scoped).
- The staged release rolls back via the standard N-1 machinery (the lane's migrations are additive-only — `rollback_safe` reasoning in the stage manifest; see the plan set `seam-d-ops-closeout.md` §4). Rolling back loses only the lane's ledger rows and spool state — never user data.
- An act's reversal: `send_message` to the terminalized instance revives it (documented revive semantics); the ledger row and the `InstanceOpsAudit(action="husk_terminalize")` row remain as the record.

## 8. Reported core gaps (one line each — full table: design §G1–G13, point of record for the engine-arc lane)

**G1** no per-job shadow posture (arming this lane flips the estate-wide shadow switch — the pilot's green-light) · **G2** no shadow-observer hook (in shadow the executor never runs — observe evidence only) · **G3** no module-registration seam (a new engine-native service must edit `api.py`) · **G4** `JobSpec` has ONE `kill_switch_key` (ownership flag and kill switch collapse) · **G5** hyphen-normalization drift between dual-path sites · **G6** interval-only triggers in practice (no event payload / delay) · **G7** single-flight is in-process only (two daemons on one DB need the ledger's DB-level idempotency) · **G8** the tick is serial across due jobs (one slow job delays all) · **G9** the executor gets no run context (ledger rows correlate by `(job_id, started_at)` only) · **G10** `engine_runs.outcome` is closed with no result payload (the lane needed its own ledger) · **G11** no tick-latency signal below the 123 s stall threshold (the 85 s gap around the subject's birth raised nothing) · **G12** `engine_runs` retention is a knob without its sweep · **G13** `DB_OFFLOAD` competes on the default thread pool.

## 9. Hygiene

No live DB writes from this lane's tests: scratch DB only for the PG pack (explicit per-variable `POSTGRES_*` scrub, never `env -u POSTGRES_*` — bash does not glob env names); the live specimens are never contacted; secrets appear as names + fingerprint prefixes only, never values; every shell command time-boxed (`timeout N`).

## 10. Losses the lane cannot recover (operator section — CG-3c)

A message lost during a LIVE INJECTION (target mid-turn; `set_injection` cancelled or timed out) is loud + ledgered (`kind='loss'`, `stage='inject'`, spool `state='lost'` with the payload kept) but is **NOT lane-recoverable in v1** — the target already exists with its original stamp, so the stamp-key join cannot match the message and refusal conjunct 3 fails (the target is `running`, v > 1). **Operator recovery:** read the `loss` row, read the spool payload (`state='lost'`), re-send by hand. `stage='inject'` losses appear in the §5 counts-by-kind query.

### 10c. The at-most-once EDGE (operator section — cycle 4, note n2)

A redrive against a TERMINAL JobItem (the original `inbound:{source_id}:{external_msg_id}` JobItem already `done`) is NOT deduped — the substrate's terminal/TTL fallback rewrites the idempotency key and the masquerade is disabled for a non-scheduler key (`daemon/services/instance_messaging.py:3812-3833`), so `compensate_dedup_hit` never runs and the enqueue is re-submitted ⇒ **the inbound is delivered a SECOND time**. The message is never silently lost; the duplicate is visible in the Task/MQ counts and the substrate WARNING. At-most-once EXECUTION holds only while the original JobItem is non-terminal. Join a duplicate back to its ledger row via `detail.idempotency_key` on the `redispatched` row.

## 11. Routed findings from this lane (carried, NOT fixed — the authoritative table with anchors lives in the plan set: `seam-d-ops-closeout.md` §11)

**NONE of the findings below is fixed by this lane.** A torn-pair refusal count RISING in the ledger is the F22 trend signal (surface to the B-5 owner; the lane never repairs a torn pair by guessing, R10).

Headline rows (anchors in the plan-set table): **F14** boot `discard_on_startup` task/message split (the measured generator of 375b80f3; `manager.py:1705`) · **F15** observer finalize `InvalidTransitionError` race (`job_feedback_observer.py` — verified chain: `_finalize_instance` def `:3145` → `_finalize_instance_db_sync` def `:3605`; raise `:4460`; terminal-status skip `:4520`; instance write `:4554`) · **F16** claim-guard starvation of a PENDING task on a just-spawned running root · **F17** Pattern (f1) self-hold (the husk's own `running` row is the live member, ×7) · **F18** the recency lie (`task.started_at` does not move `instances.last_activity_at`) · **F19** stale_running_sweep leg 8 scopes out FAILED-only artifacts · **F20** `ens_system_log_search` line counter wrong · **F21** DEBUG httpcore lines dump response headers incl. a Cloudflare `__cf_bm` cookie (NAME only — never the value in any doc) · **F22** stop path: janitorial sweeps before durability, no `wait_for` in lifespan shutdown (`manager.py:17699-17727`) — the torn-prefix generator · **F23** pre-existing failure-path log lines truncate ids to `[:8]` and carry the error TEXT (`message_processing_errors.py:262-272`, `task_processor.py:685`, `worker_pool.py:648`) · **F24** completed-not-landed children (parent `51239018` in `waiting_children` ≥ 29 h on child `2f964ca3`, carrier completed 39 h ago; 7 children live with a completed latest task) · **F25** 11 of 14 Discord mapping rows dangling (no `instances` row) · **F26** the stale-running detector fires on a heartbeating 65-min worker turn (same root as F18) · **F27** the resume-path DEAD writer (`manager.py:17076-17085` calls `update_instance`, NOT DEFINED on `InstanceRepository` ⇒ `AttributeError` swallowed ⇒ silently non-terminal since 2026-06-17; ROUTED not fixed, R12 — owner: liveness lane) · **F28** stale-recovery loudness half-closed: the `fail_task(` sites in `stale_task_recovery.py` NOW carry the full-id line (this lane, leader dispatch), but their error-report route remains routed · **F29 (PRE-EXISTING — PROMINENT): `_send_error_report_db_sync`'s child-status write at `error_reporting.py:250` never commits on the bus-present path** — the commit-bearing branch `:336-435` is dead (bus=None raises at `:311-315`), `WriteGuardSession.close()` rolls back — i.e. a CHILD's ERROR status write may never land. Route to the liveness commission 57a9e9dd as the terminal-authority owner · **F12** the boot pass does not surface class 4 (`classify_stranded_running_instances` short-circuits at `task/repository.py:1697-1706` before any task read — lane-only detection covers it here; a boot-pass surfacing leg is a SEPARATE lane's work) · **F13** "no retry pending" leg so `idle` + FAILED/CANCELLED can act · **F11** declared front-facing agent property · **I1** informational: the detector's headline class has NO genuine live member besides the by-design subject (the `terminal-carrier-non-terminal-instance` 8 = the specimen + 7 children = the class-4 pool) · **X1** cross-lane OWNER (not a defect): the `child_reports.py` report-mint path (`:4677-4705` / `:4901-4917` / `:4967` / `:5270-5332`) and the COMPLETED-revive never-terminalizes pattern (anomaly 84b994c1) are owned by the liveness commission 57a9e9dd / board wi-e14ad425 via `fix/revive-wedge-terminalization` @ `c3eded04a` (gate-passed, UNLANDED — the owed successor); this lane's only `child_reports.py` hunk is `_ghost_child_filter` `:3556-3590` (Seam B) · Round-1 items **F1–F10** (dispatcher `_progressive_sent_sources` swallow, anomaly 4d21de10 candidate; WC-watchdog unwired `list_live_delivery_tasks_for_instance`, root cause of anomaly 1a6eb883; sync DB on the inbound loop; stranded-surfacing switch comment/code inversion; mappings route with no log/audit; `engine_runs` prune knob-only; the pilot's `asyncio.run`-in-thread bridge; evidence-derived liveness; pre-stamp backfill — ruled NO backfill, R6).

**Population boundary (R16):** the liveness lane owns TERMINAL AUTHORITY for the revived-child landing ladder; THIS lane owns exactly (i) the root-failure POINT RECORD — id-bearing text-free ERROR + root-only anomaly row (Seam E) — and (ii) the class-4 TERMINALIZE-TO-MATCH act on ROOT rows whose latest task is FAILED/CANCELLED (Seam C Gate 1). The lane READS the landing-ladder legs only and never mints, suppresses, re-mints or terminalizes through the report path.

## 12. Class-4 arming / rollout (DOCUMENTED, NOT EXECUTED)

- **Posture:** observe → act. Class 4 is the CHEAPEST first action once armed: no payload, no re-dispatch, a deterministic verdict from the task row, one conditional transition + one audit row.
- **What class 4 IS (ONE definition — taxonomy / AC-C23 / proof 8 / `evidence.md` §5 / this §):** a non-terminal instance with NO live task whose LATEST task is terminal — `completed`, `failed` OR `cancelled`. ALL three are DETECTED every tick in BOTH modes (the tick's explicit `tick_class4()` step — never act-gated, own cap `CLASS4_CAP_PER_TICK=200`); the classifier splits them: `completed` ⇒ observe-only (root `SESSION_IDLE_BY_DESIGN` — a reusable session; child `COMPLETED_NOT_LANDED_CHILD` — the landing ladder's domain, surfaced with its three ladder legs, never mutated); `failed` / `cancelled` ⇒ `ZOMBIE_TERMINALIZE_TO_MATCH` (armed only). Detection EXCLUDES the healthy `idle` ∧ `completed` turn-end shape at the SQL; a feed returning exactly the cap logs ONE id-bearing truncation WARNING ("oldest rows may be waiting" — not a defect).
- **What TERMINALIZE does:** terminalizes the instance TO MATCH its task's verdict (`failed → error`, `cancelled → terminated`), `terminal_reason="task_terminal_mismatch_failed"` / `"task_terminal_mismatch_cancelled"` (per verdict, B3), ONE `husk_recovery_ledger` row + ONE `InstanceOpsAudit(action="husk_terminalize")` row, BOTH inside the act's transaction (the idempotency key is claimed ONLY by a COMMITTED act — a refused / timed-out act leaves no act row and is retried next tick, budget-bounded at `ATTEMPT_BUDGET=3`). It NEVER re-dispatches and NEVER touches a protected row, a row with live children / a live watcher / a pause marker; the task row SURVIVES the act (evidence preserved) and BOTH post-commit emits carry the verdict status. **A COMPLETED latest task is NEVER terminalized in v1.**
- **Order:** (1) observe ≥ 24 h — the class-4 population reported explicitly, the first count is the BASELINE; (2) **TERMINALIZE first** (`ACT_TERMINALIZE=1`, class 4 only — ladder step 4); (3) REDISPATCH / NUDGE later (step 5); (4) NOTIFY (step 6); (5) **RETIRE last** (step 7).
- **First proposed action:** the subject `375b80f3` — it waits for the lane to exist and for the Emperor's ceremony; the plan proposes it, never executes it.
- **The two writers' census pointer (Seam E §3):** the failure-path instance-status writer census (W1 live / W2 self-guarded / W3 DEAD / W4 conditional) lives in `seam-e-root-failure-escalation.md` §3 and is pinned live by `tests/unit/services/test_instance_status_writer_census.py` — a `dead` writer is never relied upon for a status transition.
- **Trend to watch:** torn-pair refusals (`TORN_*`) rising = the F22 stop-path generator at work — surface to the B-5 owner.

## 13. The `work_status.py` full-file seal — re-stamp procedure

The pin `tests/unit/services/test_husk_b3_work_status_pin.py` (AC-B7 + M-B15) is a FULL-FILE seal: `test_every_other_byte_is_unchanged` asserts `daemon/services/work_status.py` equals **the two permitted additive map lines** (`"task_terminal_mismatch_failed": "failed"` and `"task_terminal_mismatch_cancelled": "cancelled"`) plus every pre-existing byte — verified by a sha256 of the module with those two lines removed, held in the test constant `_BASE_MINUS_TWO_SHA256` (`57bc93fe6029aba846653cff3b43869263de1deed405b93644ae387cac87f1ae`).

**Consequence:** ANY legitimate future edit to `work_status.py` REDs this pin until the digest is re-stamped. **The exact re-stamp step:** (1) make the reviewed edit to `work_status.py`; (2) recompute `sha256` of the module with the two permitted lines removed (the test's own `minus_two` construction is the recipe); (3) replace `_BASE_MINUS_TWO_SHA256` in `tests/unit/services/test_husk_b3_work_status_pin.py` with the new digest, in the SAME commit as the `work_status.py` edit; (4) run the pin file and record the new digest in the commit message. **A re-stamp must be a REVIEWED change, never a reflex** — the seal exists so a drive-by edit to the canonical status map (fleet views, FE aggregations, `instance_list` all consume it) is impossible to land silently; re-stamping without review defeats it. If the edit ADDS a third `task_terminal_mismatch*` token or changes a target, `_EXPECTED` and the two permitted lines re-pin too.
