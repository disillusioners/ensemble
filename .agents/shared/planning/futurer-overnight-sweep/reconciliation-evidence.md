# Futurer Overnight Sweep — Reconciliation Evidence Pack

**Commission:** proactive overnight sweep for the `futurer` agent (consult-on-demand decision adviser for Ari / the front door).
**Hard requirement:** DO NOT BECOME A SIXTH PERIODIC SURFACE — board `wi-edee77a7`: *"Many surfaces, no spine."*
**Date:** 2026-12-23. **Author:** architect (controller). **Status:** evidence pack — the design sections live in `architecture-recommendation.md` (written after fan-in).

Every claim below was read by the architect on 2026-12-23 against a named surface. Items that could not be verified are marked **UNVERIFIED**.

---

## 0. Base state — where to read what

| Artifact | Location | Verified |
|---|---|---|
| `origin/latest` | `2e45d516bdc88265c8db96a4d95e6b4f8572abf5` (= tag `v0.32.139`) | `git rev-parse origin/latest` |
| Checkout `/home/nea/ensemble-src` | `96d0771de54b02448894a86a227aae4b6bb994f2`, branch `maint/reattach-20261222T064816Z`, **155 commits behind origin/latest** | `git status -sb` → `...origin/latest [behind 155]` |
| Learning-engine spine | branch `origin/feature/learning-engine`, HEAD `921dad1533fc9a270eb34a333c6d8a2529be9776` (2026-12-05) — **NOT merged** | `git merge-base --is-ancestor` → NOT MERGED; merge-base `4bf02c122a901333321b704fd7abe1b8ebcfac0b` |
| Live install root | `/home/nea/agents-ensemble` | `releases/current -> v0.32.139` |
| Live daemon | HTTP `127.0.0.1:9797` | `GET /livez` → `{"status":"alive","version":"0.32.139"}` |
| Prod DB | `10.44.0.2:5432` / `ensemble_prod` / role `ensemble` | recipe below |

**Read code with `git show origin/latest:<path>`** — the checkout lacks `agents/futurer/` on disk because of the 155-commit gap, not because the files do not exist upstream.

**Prod DB read recipe (read-only; never print the password; never `cat .env`):**

```
cd /home/nea/agents-ensemble && set -a; . ./.env >/dev/null 2>&1; set +a; export PGPASSWORD="$POSTGRES_PASSWORD"; psql -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "<SQL>"
```

---

## 1. CORRECTION to the commission's dependency premise — v0.32.139 IS LIVE

The commission (and the mid-flight steer) state: *"the futurer AGENT ships in v0.32.139 (staged, awaiting the Emperor's nonce ceremony)"* / *"v0.32.139 is STAGED, not promoted"*. **Both are stale as of 2026-12-23T07:54:27Z.** Evidence:

| Evidence | Value |
|---|---|
| `releases/current` (symlink) | `-> v0.32.139` (resolved `/home/nea/agents-ensemble/releases/v0.32.139`) |
| `releases/state.json` | `"current":"v0.32.139","previous":"v0.32.131"` |
| Journal `nonce_consumed` | `2026-12-23T07:49:18Z` — `nonce for run_id=r-20261223-074651-f8fa consumed ... target=v0.32.139` |
| Journal `intent_flip` | `2026-12-23T07:50:12Z` — `intentional promote target v0.32.139 — integrity verified` |
| Journal `flip_pending_verdict` | `2026-12-23T07:51:43Z` — `flipped — disposition pending (target v0.32.139; captured_previous=v0.32.131)` |
| **Journal `commit`** | **`2026-12-23T07:54:27Z` — `promote v0.32.139 committed (gate+soak green; previous=v0.32.131; verify_elapsed_s=80s)`** |
| Journal `sweep` | `2026-12-23T07:54:30Z` — `pending_op run_id=r-20261223-074651-f8fa closed by reconcile` |
| Journal `retention_evict` ×5 | `2026-12-23T07:54:51Z … 07:55:28Z` — `reason=superseded-by-promoted-v0.32.139` for v0.32.133/.134/.135/.136/.138 |
| Daemon | `GET http://127.0.0.1:9797/livez` → `{"status":"alive","version":"0.32.139"}` |
| Live release content | `/home/nea/agents-ensemble/current/agents/futurer/` → `meta.json`, `rule.md`, `soul.md`, `tools_note.md`, `workflow.md` (all 5 present) |
| Git content | `git ls-tree -r --name-only origin/latest -- agents/futurer` → the same 5 files |

**Why the steer saw it as staged:** the steerer's check was a filesystem check of `/home/nea/ensemble-src`, which is 155 commits behind `origin/latest`. The promote happened at 07:54:27Z today; the checkout simply never received the tree.

**Consequence for the design — unchanged in substance:** the sweep must still **tolerate an absent `futurer`** (rollback to `v0.32.131`, an agent not registered in the running daemon, or a future release that drops it). A graceful capability probe, never an import-time lookup of `agents/futurer`. **The sweep fires only when the futurer agent exists in the RUNNING release AND this lane's own release is live.**

---

## 2. The governing board item — `wi-edee77a7`

Prod row (`board_items`): `id=wi-edee77a7`, `status=in_progress`, `priority=5`, `project_id=83da04de-a410-4fb5-9e92-251a99d28a52`, `created_at=2026-12-02T02:09:44Z`, `updated_at=2026-12-18T15:42:05Z`.

**Title:** *"Learning engine — backbone sub-module: event + metric self-audit of our own knowledge/experience (weekly + on major events)"*

**Emperor directive (as quoted in the body):** *"C2, Learning is a lifetime task. I think we not only review this time but should have a back bone sub module agent event metric engine that reviews our own system knowledge/experience weekly or base on major events. This system writes the report also improvement direction in the report. You can (and should) read those reports, summary, filter it to manage the ensemble nest (when new system report ready)."*

**Binding clauses in that body (verbatim):**

- **The loop it must close:** *"report → **ari reads, summarizes, filters** → act or defer with a recorded reason → disposition feeds the next report → the engine can state 'last report proposed N; X landed, Y deferred, Z rejected'. A report with no named reader and no recorded disposition is a generated document, not a spine."*
- **Consolidation is a hard requirement:** *"The design must classify every existing surface as ABSORBED / COORDINATED / UNTOUCHED / PROPOSED FOR RETIREMENT. If it becomes a sixth periodic surface, it proves the Emperor's concern instead of answering it."*
- **Cadence:** *"weekly fixed slot (prefer reusing an existing slot over minting a new one) + event-triggered with debounce and coalescing."*
- **Durability:** *"Durable location for reports — **not** an evictable release dir (precedent: the tool-usage digest was written into `releases/<v>/…` and silently deleted by retention)."*
- **Standing rule:** *"Event spine on the NEW central polling/event core (standing rule `wi-942c1844`) — never added to the old architecture."*
- **Reserved for the Emperor (the lane must name, not decide):** POK store shape + cap policy (`wi-f0a9418c`); ratification of `docs/guidelines/guideline-pok-durable-vs-rolling-state` (DRAFT) (`wi-34d44806`).

---

## 3. LIVE surface census — verified on the real surface (prod `source_configs`, `source_type='scheduler'`)

Recurrence rollup (live, 2026-12-23):

| recurrence | rows | enabled | running |
|---|---|---|---|
| `cron` | 5 | 1 | 1 |
| `daily` | 8 | 7 | 7 |
| `weekly` | 2 | 1 | 1 |
| `once` | **87** | 6 | 6 |

⇒ **81 stopped/cancelled one-shot self-alarms.** The board item's *"~40 stopped one-shot self-alarms"* was measured **2026-12-02**; the current live count is **81**. (The board's count is stale, not wrong-at-the-time.)

### 3.1 The recurring surfaces, row by row

| name | source_id | recurrence | schedule | en | status | system_owned | tz |
|---|---|---|---|---|---|---|---|
| `disk-threshold-maintenance-90` | (name-only row) | cron | `7 * * * *` | **false** | **cancelled** | false | UTC |
| `disk-hourly-90-backstop` | (name-only row) | cron | `7 * * * *` | **false** | **cancelled** | false | UTC |
| `disk-watchdog-backstop` | `1401dde2-ef7c-4eb7-899c-237e068095b8` | cron | `0 * * * *` | true | **running** | **true** | UTC |
| `llmproxy-2013-watch` (×2 rows) | (2 rows) | cron | `0 */2 * * *` | false | cancelled | false | UTC |
| `disk-weekly-deep-sweep` | (name-only row) | weekly | `0 3 * * 0` | false | — | false | UTC |
| `sonic-weekly-review` | (name-only row) | weekly | `0 0 * * 0` | true | **running** | false | UTC |
| `tool-usage-daily-digest` | (name-only row) | daily | `0 8 * * *` | true | **running** | false | UTC |
| `daily-skill-system-watch` | (name-only row) | daily | `0 5 * * *` | true | **running** | false | UTC |
| `ram-pressure-check-v2` | (name-only row) | daily | `0 10 * * *` | true | running | false | UTC |
| `ram-pressure-check-fresh-worker` | (name-only row) | daily | `0 10 * * *` | true | running | false | UTC |
| `restore-time-remeasure` | (name-only row) | daily | `30 11 * * *` | true | running | false | UTC |
| `stage-tree-24h-daily` | (name-only row) | daily | `15 23 * * *` | true | running | false | UTC |
| `stage-tree-24h-daily-fresh` | (name-only row) | daily | `15 23 * * *` | true | running | false | UTC |

### 3.2 Corrections the board's table carries

The board's census table (2026-12-02) says `disk-threshold-maintenance-90` is *"hourly (`7 * * * *`)"*. **Live, that row is `enabled=false, status=cancelled`.** Its live replacement is `disk-watchdog-backstop` (`0 * * * *`, running, `system_owned=true`, `config.system_key=disk_watchdog_backstop_v1`). The board's *"POK librarian — daemon-internal loop, appears in NO schedule listing"* is **confirmed**: no `source_configs` row carries it.

### 3.3 The sleep-window finding (load-bearing for the cadence argument)

House timezone is **Asia/Ho_Chi_Minh (UTC+7)**; the Emperor sleeps ≈ 23:00–07:00 local.

**No recurring surface fires between 00:00 and 05:00 local.** The nearest recurring slot to the sleep window is `daily-skill-system-watch` at **05:00**; `stage-tree-24h-daily(-fresh)` at 23:15 is the last one before midnight. `sonic-weekly-review` is `0 0 * * 0` — Sunday 00:00, one slot a week.

⇒ There is **no existing overnight recurring slot to reuse**. The board's *"prefer reusing an existing slot over minting a new one"* therefore has **no overnight slot to point at** — the nearest reusable slot is 05:00 local, which is 2 hours after the Emperor typically wakes.

---

## 4. The code-owned system-schedule registry (the shape a new member must take)

- `daemon/services/system_schedules/registry.py` — 319 lines. Module docstring: *"a **system schedule** is a schedule row the DAEMON owns: it is minted by the daemon (never by an agent), it is `system_owned=True` (agent cancel refuses it, the supersede release skips it), it is bound to NO instance … and it fires through the CENTRAL polling/event core — the same `source_configs` scheduler adapter every other schedule uses."*
- Trigger kind: `TRIGGER_KIND_METRIC = "metric"` — *"Every shipped member uses an EVENT-driven metric condition … never a cron or an interval trigger of its own."* Member #1 = `disk_watchdog_backstop_v1`, whose live row carries `config.condition = {"type":"metric","metric":"ensemble_disk_watchdog_sustained_breach","op":"gte","threshold":1,"on_no_data":"closed"}` **and** `config.schedule = "0 * * * *"`.
- `daemon/services/system_schedules/seeder.py` — the boot seeder. Identity is `config['system_key']` **plus** `system_owned is True`, never the label (`find_system_row`). Refusal posture **M12 — UNREADABLE ≠ ABSENT**: *"If the identity scan cannot be READ, the seeder REFUSES to mint: a second hourly row could fire."*
- Adding a member: the registry docstring section *"HOW MEMBER #2 IS ADDED"* — write the `SystemScheduleDef`, append to `SYSTEM_SCHEDULES`, nothing else.

⇒ A new member of this registry is **not** a new surface in the "sixth periodic surface" sense: it is a row on the **central polling/event core** with a **metric/event gate**, minted by the daemon, and it cannot be minted twice.

---

## 5. The futurer agent (as it exists at `origin/latest`)

`git show origin/latest:agents/futurer/meta.json`:

- `tools.allow`: `council`, `instance`, `self`, `project`, `project_history`, `critical_notes`, `filesystem`, `context`, `job`, `help`, `knowledge`, `time`, `pok`, `nest-report`, `dynamic-skill`.
- `tools.deny`: `bash`, `write_file`, `edit_file`, `experience`, `pok_census/pok_curate/pok_reslug`, every `project_*` mutator, `project_history_add/delete`, `project_cn_*`, `project_future_add/remove`, `job_create/cancel/retry/delete/restore/continue`, `queue_create/update`, `dlq_replay`, `watch_job(s)`, `job_inject/answer/pause/resume`, `terminate_instance`, `pause_instance`, `resume_instance`, `set_instance_tunable`, `shared_meta_kv`, `spawn_councilor`, `clear_councilor_errors`, `skill_create/skill_fix/skill_feedback`.
- `team_members`: `["worker","explorer","governor"]`. `innate_skills`: `["todo"]`. `no_force_explore: true`.

**`board` is NOT in the allow list.** `board` is a **privileged** category — `daemon/tools/_tool_registry.py:619-641` (*"board is ONE GLOBAL namespace … Explicit `tools.allow: ["board"]` is the only access path"*), tools `board_create` / `board_update` / `board_list` / `board_get` at `daemon/tools/_tool_registry.py:81-84`.

The eight-part answer shape — `agents/futurer/soul.md` §"The Answer I Deliver": 1 Near future · 2 Far future · 3 Quick win · 4 Urgent · 5 Can delay · 6 Advantages and tradeoffs · 7 The pick · 8 Confidence.
The consult phases — `agents/futurer/workflow.md`: Phase 1 Intake · 2 Gather Evidence · 3 Consult only when it earns its cost (ONE council, max 4) · 4 Weigh · 5 Hand back.

---

## 6. Ari's prompt is an approval-lane artifact — the reader duty cannot be a file edit

- Agent prompt artifacts (soul/rule/workflow/tools_note/tools/skill/memory/growth) are **DB-versioned, not file-written**. Runtime writes are **refused at two `daemon/tools/filesystem.py` sites** by `daemon/tools/prompt_artifacts.py` `check_write`; edits run through a **DB state machine with a HUMAN-SESSION-ONLY approval lane** (contract: `agent-prompt-versioning`).
- `agents/.prompt-artifacts.sha256` pins **DEPTH-2 `.md` only**; re-stamp via `python3 scripts/protection/generate_prompt_artifact_baseline.py` (venv-free) **in the SAME commit** as agent-file edits.
- ⇒ A reader duty added to `agents/ari/workflow.md` cannot simply be edited by this lane. It must be prepared as a **staged prompt-artifact version** carried into the human-session-only approval lane, or delivered by a mechanism Ari already reads.

**UNVERIFIED (assigned to the data-flow worker):** the exact POK id `learning-engine-03-ari-prompt-is-artifact` and the precise approval-lane entry point.

---

## 7. The candidate second spine — the weekly central-maintenance chain

The board item's surface table lists *"central maintenance system | weekly 01:00-Sat | job c71d15f0"*. **UNVERIFIED by the architect**: the job row, the scheduler-chain row, and the **disposition appendix** the steer describes. Assigned to the reconciliation worker (job id + chain) and the data-flow worker (disposition store).

---

## 8. Open verification gaps handed to the fan-in

| # | Gap | Owner |
|---|---|---|
| 1 | Central-maintenance chain: scheduler-chain row → maintenancer → five lane workers → final wave **disposition appendix** — exact code path, cadence trigger, and whether the sweep's disposition belongs there | reconciliation + data-flow |
| 2 | Whether the learning-engine spine supports **multiple producers** contributing to one consolidated report, and where a producer plugs in | reconciliation |
| 3 | The POK librarian's daemon-internal loop — code path and what it emits | reconciliation |
| 4 | Whether `filesystem` category grant + `write_file` deny is actually effective (enforcement order) | security |
| 5 | Indirect reach: futurer → `spawn_instance` → worker (wider grant) → mutator; and the council path | security |
| 6 | `ens_env_read` category membership and promote/upgrade tool category membership | security |
| 7 | Durable, non-evictable store + write API for the advice artifact; the retention code that deleted the tool-usage digest | data-flow |
| 8 | Dedupe/idempotency precedents to mirror (seeder `system_key` identity scan; learning-engine alias/receipt modules; `job_queue_items.idempotency_key`) | data-flow |
| 9 | How the reader duty lands without a file edit (staged prompt-artifact version vs. another sanctioned channel Ari already reads) | data-flow |
| 10 | The exact POK id for the Ari-prompt-is-artifact ruling | data-flow |

---

## 9. Steer 2 — the six-surface census, and TWO corrections to it

The steward supplied the authoritative census of the six surfaces. It is the evidence base for the verdict. Two of its claims are **contradicted by repo code** and are corrected here with citations.

### 9.1 The six surfaces, two mechanisms

**(A) `source_configs` schedule rows** (runtime DB rows, visible in schedule listings):

| surface | row id | cadence | notes |
|---|---|---|---|
| `disk-threshold-maintenance-90` | `4c3a8c87-5758-4ec8-aa2b-403385ca67a6` | hourly | ⚠ my read-only live query found `enabled=false, status=cancelled`; treat "live" as **UNVERIFIED** per §10 |
| `tool-usage-daily-digest` | boot-seeded, deterministic uuid5 | daily | seeder `daemon/repositories/source/seed.py:135-198`, called **fail-open** from `daemon/manager.py:1212-1217` |
| `sonic-weekly-review` | runtime DB row | weekly | seeded by the same boot-seeder template |
| `daily-skill-system-watch` | runtime DB row | daily | companion `skill_metric_scan` = a `MaintenanceService` job, idle-gated 24h |

**(B) `MaintenanceService`-registered jobs** (daemon-internal, appear in NO schedule listing): **POK librarian** (`daemon/services/pok_librarian.py` — `run_librarian_pass` + `POKLibrarianJob.execute`, `UN_GATED` so it cannot starve on a busy nest) and **central maintenance weekly**.

### 9.2 CENTRAL MAINTENANCE WEEKLY — the real shape

- TWO coexisting rows. The **jittered chain row** (label `central-maintenance-weekly`) is **DISABLED** (`enabled=False`) and **prohibited from revival**.
- The live **V2** is a **FIXED cron `30 3 * * 0`** = **Sunday 03:30 Asia/Ho_Chi_Minh** (= Saturday 20:30 UTC).
- The house default for this schedule was a **weekly-random window** (Sun 01:00–05:00 local, weekday 0, no idle gate), but the jittered chain was **replaced by the fixed cron on operability grounds**.

⇒ **The board item's "01:00-Sat" label is WRONG.** The live slot is **Sun 03:30 local**. Cite the slot, not the label.

**Repo-citable backing — the ruling of record:**
`.agents/shared/planning/weekly-random-windowed-scheduling/architecture-recommendation-v4.md` (**FINAL of record**, 2026-11-23; supersedes v3):

- *"The feature already exists — natively, and it is the house's default for this exact schedule: the Central Maintenance weekly is a jittered chain row, picked at a uniform-random minute inside Sunday 01:00–05:00 ICT and re-armed by the scheduler itself (`maintenance_schedule_knobs.py:88-91`, `maintenance_seed.py:135`, `scheduler.py:604-613/888-1070`)."*
- *"the jittered chain row is the one **cancelled tonight (067cdc8d)**, replaced by the fixed canonical cron (`central-maintenance-weekly-v2`, Sunday 03:30 ICT). It was replaced on **operability** grounds (its operator surface lied — weekly read as 'once' — and its spawn stranded a task in the system-default project), **not** because jitter was wrong."*
- **§2.1 Rule:** *"**Jitter earns its complexity only against a MEASURED recurring collision** — and the collision must be with **clock-pinned** recurring work."* ⇒ *"**Default posture until then: fixed slot.**"*
- **§3.2:** *"the house does not want **new** scheduling machinery for this lane"*; *"Explicitly NOT ruled for: a general-purpose user-facing 'schedule inside a random window' capability. It is **deferred**, not denied — and nothing in this lane needs it."*
- **§3.3 The listing floor (non-negotiable, on EVERY surface):** recurrence truth; window when present; **ACTUAL next-fire from ONE authoritative source (the stored config)**, non-null for an armed recurring row, identical on tool and REST surfaces; last-fire + status; **project scope**.
- **§0 Listing-lies:** the stored `recurrence:"once"` is echoed verbatim (`scheduling_service.py:694`); *"Next-fire is unreliable by construction: the REST list reads the registered adapter's in-memory `_get_next_trigger_time` (`routers/schedules.py:131-138`; cancelled rows never get an adapter, `registry.py:292`) while the tool path computes from the stored config (`_compute_next_run` :468-520)."*
- **§3.2 sanctioned alternative:** the adapter already supports a native interval primitive (`interval_seconds`, `scheduler.py:544/569-574/1130-1133`; cron wins when both are present) — *"a sanctioned one-line alternative to the chain marker."*
- **§4.3:** the maintenance seed stops composing chain-shaped rows and writes a canonical recurring row (`recurrence=weekly` + cron + local_time + timezone) under a distinct label; the archive-aware guard keeps its rule that an archived CANCELLED chain is never revived.

### 9.3 CORRECTION to the steer — the fixed-slot re-fire hazard is FIXED, not live

The steer says *"a fixed slot carries a re-fire hazard; a jittered window does not."* **That hazard was closed 2026-12-13**, ten days before this commission:

- `git show fc11e0aec` — merge `scheduler-cron-slot-anchor`, *"anchor recurring cron fires to the slot just fired (no same-slot re-fire)"*, first parent `8990fffde` = previous `origin/latest` tip. Changed `daemon/sources/adapters/scheduler.py` (+23) and `tests/unit/test_scheduler_cron_slot_no_refire.py` (+169, new). Board `wi-41628ffc`, diagnosis `f3a9065f`.
- At `origin/latest` the fix is present: `daemon/sources/adapters/scheduler.py` module docstring lines 36-47 (the *"Phase-1 D4 idempotency contract (ADR-004) — slot-stable key"*) and lines 74-75 (*"RECURRING fires (cron / interval) emit NO slot-stable idempotency key (for cron, **a timing slot is tracked separately**, never encoded in a key)"*); `tests/unit/test_scheduler_cron_slot_no_refire.py` exists at `origin/latest`.

⇒ A fixed overnight slot is **no longer disadvantaged** against a jittered window on the re-fire ground. The remaining reason the house abandoned jitter was **operability** (a lying operator surface + a spawn that stranded a task in the system-default project) — and both of those defects are *inherited* by any new surface, jittered or not, unless it is built to the §3.3 listing floor.

### 9.4 CORRECTION to the steer — the POK librarian does NOT discard its per-proposal detail

The steer says *"per-proposal detail lives only in the in-memory pass report and is DISCARDED by the registered job path."* **The code says the opposite** — the detail is **persisted on a BOARD ITEM**:

- `daemon/services/pok_librarian.py:1199-1200` — *"The board item's title — bounded, **NEVER a per-proposal subject line** (the per-proposal detail rides the BODY, one line each)."*
- `daemon/services/pok_librarian.py:1212-1216` — *"PER-PROPOSAL detail: the pass writes **no** ledger row for a proposal and the `maintenance_runs` summary is **counts-only**, so the board [item carries it] … the per-proposal lines are the detail, not spam."*
- `daemon/services/pok_librarian.py:1260-1263` — *"per-proposal line (slug → target + basis, NO full bodies — the …)*"; *"the item is the **only PERSISTED artifact** carrying the per-proposal [detail]"*.
- `daemon/services/pok_librarian.py:1310-1313`, `:1387-1388` — the `maintenance_runs` row, `section='pok-librarian'` (`POK_LIBRARIAN_SECTION` at `:1313`), carries **counts only**.
- `daemon/services/pok_librarian.py:140` — `SOFT_MAX_METADATA_KEY = "pok.soft_max.v1"`, written to `project_metadata_records` (`:551 write_soft_max`); docstring `:25` — *"the soft max lives in `project_metadata_records` under the key `pok.soft_max.v1` (the table EXISTS ⇒ **ZERO migration**)"*.

⇒ **The precedent shape for "a periodic lane producing durable, human-facing, per-item output" is therefore:**

1. **a `maintenance_runs` audit row** — counts only, `section=<lane>`;
2. **a BOARD ITEM** — bounded title, per-proposal lines in the body (the only persisted artifact carrying per-item detail);
3. **a `project_metadata_records` key** — the machine-readable scalar state (`pok.soft_max.v1`).

**This is the house-sanctioned template for the sweep's HOME + READER.** It also means the sweep's per-item detail does **not** need a new table — and its disposition can be recorded on the same board item (board notes), which is exactly the "existing store, not a new spine" posture.

### 9.5 The non-job-lane periodic inventory (the on-event option)

`.agents/shared/planning/central-polling-engine-study/census-periodic.md` — *"Census — Daemon-Side PERIODIC / POLLING / SWEEP / RECOVERY Machinery (CODE TRUTH)"*. Read 2026-11-21 at commit `bf4bfde6e` (describe `v0.30.9`); live daemon at read time was v0.31.22. **STALE relative to live v0.32.139** — treat as a mechanism-shaped starting point, not current truth.

- Row counts (`:8`): **67 table rows = 66 distinct mechanisms in 13 families**; 15 boot-only rows; 3 dormant-trapped/dead mechanisms; 3 dead/vestigial config knobs.
- Trigger codes (`:14`): **FI**=fixed-interval · **FTI**=fixed-interval+first-tick-immediate · **IDLE**=idle-predicate-gated · **EVT**=event-driven · **BOOT**=boot-only · **OD**=on-demand-only · **COND**=conditional/per-entity.
- Boot-only family (`:60-67`): snapshot boot sweep (`api.py:1714-1729`), RDRS boot sweep (`pool_orchestrator.py:476-492`), DependencyBus one-shot orphan sweep (`dependency_bus.py:1753`), UpgradeJournal boot reconcile (`api.py:~3510-3535`), AutoContinue boot pass (`auto_continue_boot_pass.py:423+`), `sweep_orphaned_live_turns` (`:918`), StalePause boot pass (`api.py:3625-3645`), ServiceReconciliation boot sweep (`api.py:3795-3800`).
- EVT mechanisms exist in the census (`:27` JobProcessor dispatch — *EVT*, bus wait; `:43` Metrics listener — *EVT*, HTTP pull).

⇒ **An on-event seam is architecturally native to this house**, not a novelty: the code-owned system-schedule registry fires members with `trigger_kind="metric"` (an **event-driven condition**, never a cron of its own — `daemon/services/system_schedules/registry.py` `TRIGGER_KIND_METRIC`), and the daemon already carries EVT and BOOT trigger classes. An on-event seam is therefore a **strong candidate** to beat both a timer and a weekly slot.

---

## 10. The blind spot — DECLARED, with its architectural consequence

**The declaration the commission demands:**

- Three of the six surfaces (`sonic-weekly-review`, `daily-skill-system-watch`, `disk-threshold-maintenance-90`) exist **only as runtime `source_configs` DB rows** and are **invisible to repo inspection**. A repo-only verdict on this commission would be a verdict about an incomplete world.
- **This commission is STAGE-ONLY with NO LIVE CONTACT.** The architecture design therefore rests on (i) the runtime record supplied by the steward (§9.1), (ii) the code of record at `origin/latest` and `origin/feature/learning-engine`, and (iii) the house rulings on record — **not** on live DB enumeration.

**My own access, stated plainly and not hidden:** the architect *does* hold read-only access to the prod DB (the live install's `.env` at `/home/nea/agents-ensemble`), and I used it during reconciliation. It returned: the live `wi-edee77a7` board row; a `source_configs` rollup of **5 cron / 8 daily / 2 weekly / 87 once** rows with **81 stopped or cancelled one-shot self-alarms**; `disk-threshold-maintenance-90` live `enabled=false, status=cancelled`; and `disk-watchdog-backstop` (`1401dde2-…`, running, `system_owned=true`) as its live replacement. **This read is CORROBORATING, not load-bearing**: it is not repo-verifiable, it cannot be reproduced by a reviewer without prod credentials, and the commission's posture is stage-only. **Every load-bearing claim in the final recommendation is cited to the repo or to the steward's runtime record, never to my DB read alone.** Where the two differ (e.g. `disk-threshold-maintenance-90`'s live enabled-state), the discrepancy is surfaced rather than resolved silently.

**The architectural consequence (the steward's point, which the evidence strengthens):**

> A NEW timer provisioned as a runtime row would be **just as invisible to repo review** as the surfaces being reconciled against. The runtime `source_configs` population has already drifted far past any repo record — 4 of 5 cron rows are cancelled or stopped, and 81 one-shot self-alarms sit dead. A sixth runtime row would be unfalsifiable by the next reviewer.

⇒ This is an argument **FOR a seam in an existing spine and AGAINST a sixth row** — and it is exactly the failure mode the learning-engine's own brief warns about: *"a listing that hides live things."*

**It also forces the §3.3 listing floor onto whatever the sweep becomes:** if the sweep's trigger is a runtime row, it MUST satisfy the ruling's listing floor — recurrence truth, an authoritative non-null next-fire identical on the tool and REST surfaces, last-fire + status, and project scope — or it reproduces the defect that got the jittered chain row cancelled.

**A daemon-owned, code-owned trigger (a `system_schedules/registry.py` member with a `system_key`, minted by the boot seeder, `system_owned=True`, M12 *"unreadable ≠ absent"*) is visible in the repo by construction** — which is the only way a new trigger is falsifiable by a reviewer who cannot see prod.

---

## 11. Steer 3 — the base-commit re-derivation, and the board's real shape

### 11.1 (a)(b)(c) — VERIFIED AT THE BASE COMMIT `2e45d516bdc88265c8db96a4d95e6b4f8572abf5`

The steward asked for verification **at the base**, not at the checkout HEAD. Executed:

```
git -C /home/nea/ensemble-src ls-tree -r 2e45d516bdc88265c8db96a4d95e6b4f8572abf5 -- agents/futurer
```

**Result — the futurer agent EXISTS at the base, all five files:**

```
100644 blob 4ca5db03995881c46e5bfc698927754cea12d95e  agents/futurer/meta.json
100644 blob 33ab7bc75112919fa71a614d628c2fe71052a332  agents/futurer/rule.md
100644 blob 43682f8a1157946648f8a0d6585896cced3b8524  agents/futurer/soul.md
100644 blob 60e3a3f707dc7cbc69884c94a3d499be4161a944  agents/futurer/tools_note.md
100644 blob 35e074a529e00624e41010c12db561898971ccf0  agents/futurer/workflow.md
```

**Base identity — `origin/latest` IS the base:** `git rev-parse origin/latest` → `2e45d516bdc88265c8db96a4d95e6b4f8572abf5`; `git rev-parse 2e45d516bdc88265c8db96a4d95e6b4f8572abf5` → the same sha.

**The grant at the base — matches the steward's figures exactly.** `git show 2e45d516bdc88265c8db96a4d95e6b4f8572abf5:agents/futurer/meta.json` parsed:
- `tools.allow` — **15** entries: `council`, `instance`, `self`, `project`, `project_history`, `critical_notes`, `filesystem`, `context`, `job`, `help`, `knowledge`, `time`, `pok`, `nest-report`, `dynamic-skill`.
- `tools.deny` — **58** tool names.
- `team_members` — `["worker", "explorer", "governor"]`.

⇒ **15 allow categories / 58 denied tool names — confirmed at the base.**

**(b) IS THE BASE THE SAME TREE v0.32.139 STAGED? — YES.**
- `git rev-parse v0.32.139` → `dd717d451d113bfd208183014e0e09e2ec331bb2` (the **annotated tag object**); `git log --oneline -1 dd717d45` → `2e45d516b ! New version 0.32.139` — i.e. the tag's **target commit is the base**.
- `git merge-base --is-ancestor dd717d45 2e45d516b` → **TAG IS ANCESTOR OF BASE** (the tag resolves to the base tree).
- `git ls-tree -r dd717d45 -- agents/futurer` → the **same five blobs** (`4ca5db03…` … `35e074a5…`).

⇒ **This lane's base ALREADY CONTAINS the futurer agent.** The futurer is NOT on a different branch than `origin/latest`.

**The steward's "809 commits stale" — MEASURED 155.** `git rev-list --count HEAD..origin/latest` → **155**; `git rev-list --count 2e45d516b..HEAD` → **0** (HEAD is a strict ancestor of the base). The checkout `/home/nea/ensemble-src` is on branch `maint/reattach-20261222T064816Z` at `96d0771de54b`. The 809 figure is **not reproducible** by the standard reachability count — recorded as a divergence, not a correction to my measurement.

**(c) CONSEQUENCE — the futurer is NOT absent from the live daemon.**
- `releases/current -> v0.32.139`; `releases/state.json` `current: v0.32.139`.
- Live release content: `/home/nea/agents-ensemble/current/agents/futurer/` → all five files present.
- `GET /livez` → `{"status":"alive","version":"0.32.139"}`.
- Journal `commit` event: **`2026-12-23T07:54:27Z` — `promote v0.32.139 committed (gate+soak green; previous=v0.32.131; verify_elapsed_s=80s)`**, preceded by `nonce_consumed` 07:49:18Z, `intent_flip` 07:50:12Z, `flip_pending_verdict` 07:51:43Z.

⇒ **The v0.32.139 promote ceremony HAS ALREADY RUN (2026-12-23T07:54:27Z).** The futurer agent is live in the running daemon today. The dependency is therefore NOT "the futurer might be absent" — it is a **release-promotion dependency on THIS lane's own release**, plus a **rollback/absence tolerance** requirement.

**Restated dependency (unchanged in force):** the sweep fires only when **this lane's own release is live AND the futurer agent is present in the running release**. Both conditions are required; neither may be assumed. The seam MUST probe for the futurer's presence and degrade to a graceful skip (never a crash, never an import-time lookup of `agents/futurer`), because a rollback to `v0.32.131` or any release without the futurer leaves the seam inert — which is the correct, observable behaviour, and the kind the house calls *"a broken spine renders zero not one"*.

### 11.2 The board is DB-backed — and the tool path is ARI-ONLY

**Storage.** Three SQLModel tables (`daemon/models/board.py`; migration `daemon/migrations/versions/20261020_060000_create_board_tables.sql`): `board_items` (title, `body_md`, 4-value status, nullable `project_id`, `due_at`, `priority`, linked job ids, provenance), `board_notes` (**APPEND-ONLY child timeline**; FK **NO ACTION** ⇒ a hard parent delete is refused by the DB by design), `board_item_tags`. **ONE GLOBAL namespace** — no `context_key`, no `tree_root_id`, no per-project table. A `wi-` grep in the repo legitimately returns nothing.

**`body_md` is a STALE SNAPSHOT — the live scope of an item rides its append-only notes.** (Verified in practice: the `wi-1ca84e44` notes carry the running digest-fire receipts and defect findings; the item body does not.)

**Authority — the board TOOL path is ARI-ONLY.** `daemon/tools/board_tools.py:104`:

```
BOARD_AUTHORIZED_AGENTS: frozenset[str] = frozenset({"ari"})
```

with the module's own ruling text at `:96-103`: *"The privileged category gates VISIBILITY; this set gates AUTHORITY. **Both gates are required** (the literal-tool-name allow entry bypasses the category gate)."* and *"**ARI-ONLY — the user ruling of 2026-10-20 (Discord, direct) is BINDING and RETRACTS the earlier 'ari + leader' audience**."*
`_is_board_authorized` is defined at `:107` and returns `agent_id in BOARD_AUTHORIZED_AGENTS` (`:121`); it is the **first statement of all four tool bodies** (`:293`, `:352`, `:409`, `:468`).

**⇒ CONSEQUENCE FOR THE DESIGN (stated explicitly):** *the sweep cannot write a board item through any tool path.* The reader (Ari) creates/annotates the board item and records the disposition; the sweep writes only to its own sanctioned store.

**The one nuance that must not be smuggled in:** a **daemon-side** writer is a *different* mechanism and is already ruled. `daemon/services/decision/overlay.py:123` `BOARD_AUTHOR = "ensemble-daemon"`, `:1080` `created_by_instance=BOARD_AUTHOR`, via `BoardService.create_item` (SYNC, opens its own Session at `:1051`). Other daemon-side board authors on record: `daemon:learning-engine` (phase5 D5.4), `daemon:pok-librarian` (`daemon/services/pok_librarian.py:1197`), `daemon:central-maintenance` (`daemon/repositories/source/maintenance_seed.py:158`). The `ari`-only gate binds the **AGENT-TOOL PATH**; it does not bind a daemon service. **The design therefore treats the board as the READER's surface (disposition ledger), written by Ari — not as the sweep's store — and names the daemon-side board author only as a NAMED ALTERNATIVE with its precedent, subject to the front door's ruling.**

### 11.3 The three board items — READ-ONLY, AUTHORIZED (`board_items` + `board_notes`, SELECT only)

| id | status | priority | updated | title |
|---|---|---|---|---|
| `wi-edee77a7` | in_progress | 5 | 2026-12-18T15:42:05Z | Learning engine — backbone sub-module: event + metric self-audit of our own knowledge/experience (weekly + on major events) |
| `wi-684e44c6` | **done** | 5 | 2026-12-11T21:36:40Z | 🔴 LIVE DEFECT (not R1): `retention_evict()` can NEVER evict — all 7 releases are HELD, zero lifecycle rows survive the jou[rnal] |
| `wi-1ca84e44` | in_progress | 5 | 2026-12-23T01:01:54Z | Tool-usage digest — allow-list artifacts never shipped (dimension structurally dead) + digest written to evictable release dir |

**⇒ The steward's ID COLLISION WARNING IS CONFIRMED BY THE ROWS:** `wi-684e44c6` is the **retention measurement set** (`retention_evict()` can NEVER evict — all 7 releases are HELD); `wi-1ca84e44` is the **tool-usage digest** item (a different subject, whose notes carry the running digest-fire receipts and the "digest written to evictable release dir" concern). **Use `wi-684e44c6` for retention; `wi-1ca84e44` is not the retention set.**

**⇒ The steward's fact 4 (the retention machinery is INERT) is corroborated by the board item's own title**, and by `wi-684e44c6`'s status being **`done`** — the "can NEVER evict" defect is closed, i.e. the machine is *supposed* to be inert.

**One divergence from the steward, stated plainly.** The steward wrote *"across 2,075 archived journal snapshots there are ZERO `retention_evict` rows"*. I observe **`retention_evict` EVENT rows in the live release journal today**: five entries at `2026-12-23T07:54:51Z … 07:55:28Z`, one per superseded staged version (`v0.32.133`, `.134`, `.135`, `.136`, `.138`), each with `detail: "reason=superseded-by-promoted-v0.32.139 staged_row=yes pointer_target=no journal_current=v0.32.139 journal_previous=v0.32.131"`. The **event row** is the pin-hold bookkeeping record (`retention_pin_hold` separately logs `evictions=0`), not evidence of a directory deletion. **Reading:** the *directory eviction* is indeed inert (`evictions=0`); the *journal event* is written to record the attempt. The steward's "ZERO retention_evict rows" is therefore accurate **for directory evictions** and inaccurate **for event rows** as literally worded. The design consequence is unchanged: **do not put the advice in a release dir.**

### 11.4 The durable-home precedent that actually exists (from `wi-1ca84e44`'s notes)

The tool-usage digest lane's own durable path, quoted from its fire receipts:

> *"durable path `/home/nea/agents-ensemble/.agents/shared/planning/tool-usage-metrics-p1/digests/2026-12-11.md` — written there DIRECTLY by the tool … sha256 verified on both sides; no-clobber guard; nothing else touched."*

and the defect note that made it necessary:

> *"the shipped artifacts and the WRITABLE digest output share ONE parent directory … Defect 1's fix REQUIRES the read path inside the release payload (artifacts must ship); defect 2's fix REQUIRES the write path OUT[side the release dir]."*

⇒ **The house's own answer to "where does a periodic lane's durable output live?" is the INSTALL TREE's `.agents/shared/planning/<lane>/…`, written DIRECTLY, with a no-clobber guard — not a release dir, and not a board row.** That is a citable precedent for the sweep's home, and it is independent of the board's authority question.

### 11.5 The house spine definition (framing)

`tests/unit/metrics/test_metrics_family_w1.py` — a spine is **ONE load-bearing path + a CLOSED label vocabulary + a LOCATOR**; *"a broken spine renders zero not one"*, *"no monitor renders no series"*.

⇒ The sweep must be **one load-bearing path** with a closed label vocabulary and a locator, and it must render **zero, not one**, when the futurer is absent.
