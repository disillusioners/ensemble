# Architecture Recommendation — the `futurer` Proactive Overnight Sweep

> ⚠️ **SUPERSEDED (2026-12-23) — the DESIGN in this document is SUPERSEDED; the VERDICT stands.**
> The ruling (COORDINATED — the sweep belongs inside the learning-engine spine, not as a sixth surface) is unchanged and still correct. The **design is not**: it was built around a `learning-engine-report` job that **does not exist** on any branch (Phase 5 has zero commits), so its "inside the existing report job" premise is refuted.
> The authoritative successor is **`architecture-recommendation-v2.md`**; the lane's SHAPE is fixed by the Emperor's PINNED spec (critical note `bd326c9e`, board `wi-a26664e9`), folded into `plan.md` §0.
> This file is retained as the **audit trail** of the first pass. Its premises are NOT to be relied on. **Nothing below this banner has been altered.**

**Commission:** a proactive overnight sweep in which the `futurer` agent reads the nest's own open work and produces **prioritised advice** for the front door (Ari) in its eight-part shape. It **recommends only** — never acts on the nest's own work, never promotes, never writes the project ledger, never touches credentials, never reaches the Emperor's critical/breaking categories.
**Hard requirement:** DO NOT BECOME A SIXTH PERIODIC SURFACE — board `wi-edee77a7`: *"Many surfaces, no spine."*
**Date:** 2026-12-23 · **Mode:** Standard Design — 3-worker multi-dimensional fan-out (`system-decomposition`, `data-flow-design`, `security-design`), one skill per worker · **Stage:** diagnosis + design only, no implementation, no commits, no pushes.

---

## 0. VERDICT

> ### **COORDINATED — inside the learning-engine spine. It is not a sixth surface.**

The sweep becomes **one guarded section builder inside the existing `learning-engine-report` job**, writing through **two stores that already exist** (a POK pointer row + an Ari-authored board item), read by **the reader duty Ari already carries**, deduped by **the same identity rule the house already uses for system rows**, and dispositioned by **the spine's own board-status JOIN**.

**It owns no timer, no `source_configs` row, no `JobSpec`, no table, no report artifact store, and no disposition ledger.**

**Three findings block a naive build and are carried as first-class decisions, not footnotes:**

| # | Finding | Consequence |
|---|---|---|
| **B1** | **The futurer cannot read the nest's open work.** Board ❌, missions ❌, anomalies ❌ at the base. | The commission's core premise is false as written; the sweep must be **scoped by the host**, not self-served by the futurer. |
| **B2** | **The board tool path is ARI-ONLY** (`board_tools.py:104`) — the sweep cannot write a board item. | The **reader (Ari)** creates the board item and records the disposition; the sweep writes only to its own sanctioned store. |
| **B3** | **"Recommends only" is not structural.** A live laundering path runs futurer → `spawn_instance` → `worker` → `bash`. | The boundary must be enforced at the **dispatch**, by assertion — not by the Cardinal sentences. |

---

## 1. CORRECTIONS TO THE COMMISSION'S PREMISES

Seven premises in the commission (and in the mid-flight steers) are contradicted by the evidence. Each is corrected here with its citation; none is silently absorbed.

| # | Premise as given | What the evidence says | Citation |
|---|---|---|---|
| **C1** | *"v0.32.139 is STAGED, not promoted"* | **PROMOTED.** Journal `commit` **2026-12-23T07:54:27Z** — `promote v0.32.139 committed (gate+soak green; previous=v0.32.131; verify_elapsed_s=80s)`; `releases/state.json` `current=v0.32.139`; `livez` → `version 0.32.139`; `current/agents/futurer/` populated. | `/home/nea/agents-ensemble/releases/state.json`; `GET /livez` |
| **C2** | *"the futurer is NOT on origin/latest"* | **IT IS.** All five files at base `2e45d516b`; `v0.32.139` (annotated tag → `dd717d45`) **targets the base** and is an **ancestor of** it. | `git ls-tree -r 2e45d516b -- agents/futurer`; `git merge-base --is-ancestor` |
| **C3** | *"the retention machinery is INERT … ZERO `retention_evict` rows"* | **IT EVICTS.** `retention_evict` scans **only release dirs** and evicts the oldest non-pinned when superseded. **Five dirs evicted today** (v0.32.133/.134/.135/.136/.138, `reason=superseded-by-promoted-v0.32.139`); those dirs are gone from `releases/` now. | `scripts/upgrade/lib.sh:13502` (fn), `:425` `RETENTION_KEEP=3`, `:13594` `for d in "$rel"/*/`, `:13598`/`:13675` reason; live journal 07:54:51–07:55:28Z |
| **C4** | *"the POK librarian DISCARDS per-proposal detail"* | **IT PERSISTS IT — on a board item.** *"the item is the only PERSISTED artifact carrying the per-proposal [detail]"*. | `daemon/services/pok_librarian.py:1199-1200`, `:1212-1216`, `:1260-1263`; counts-only audit row `:1310-1313` |
| **C5** | *"a fixed slot carries a re-fire hazard"* | **CLOSED 2026-12-13.** Cron fires are anchored to the slot just fired. | merge `fc11e0aec` (`scheduler-cron-slot-anchor`); `daemon/sources/adapters/scheduler.py:36-47`, `:74-75`; `tests/unit/test_scheduler_cron_slot_no_refire.py` |
| **C6** | *"central maintenance … a final wave produces a DISPOSITION APPENDIX"* | **NO ARTIFACT BY THAT NAME EXISTS.** The functional carrier is the report-writer's **three-class routing** (`auto_fix_now` / `needs_emperor_word` / `route_to_lane`). | `agents/maintenancer/run-report-writer.md:45-49`; artifacts at `<install>/.agents/maintenancer/RESULTS/` (`routers/maintenance_reports.py:129`) |
| **C7** | *"the sweep reads board items, open missions, blocked lanes, anomalies, project open questions"* | **Only two of five are readable.** Board ❌ · missions ❌ · anomalies ❌ · blocked lanes ✅ · open questions ✅. | §3.1 |

**On C3 — the two board items must not be confused.** `wi-684e44c6` (🔴 *"`retention_evict()` can NEVER evict — all 7 releases are HELD"*, status **done**) is the **retention measurement set**; `wi-1ca84e44` is the **tool-usage digest** item. The first documents the defect that was *fixed* — which is precisely why five dirs evicted today. **Use `wi-684e44c6` for retention; `wi-1ca84e44` is not the retention set.**

---

## 2. THE SURFACE RECONCILIATION

Verified on the real surface (prod `source_configs`, `source_type='scheduler'`, 2026-12-23). **Two mechanisms, six surfaces.**

### 2.1 The census

| surface | source_id | recurrence / schedule / tz | en · status · sys | owner |
|---|---|---|---|---|
| `disk-threshold-maintenance-90` | `4c3a8c87-…67a6` | cron `7 * * * *` · Asia/Ho_Chi_Minh | **f · cancelled · f** | ari alarm |
| `disk-hourly-90-backstop` | `7498f3c0-…b8b5f` | cron `7 * * * *` · Asia/Ho_Chi_Minh | **f · cancelled · f** | ari alarm (interim) |
| `disk-watchdog-backstop` | `1401dde2-…095b8` | cron `0 * * * *` · UTC | **t · running · t** | `system_schedules/registry.py` member #1, `system_key=disk_watchdog_backstop_v1`, `trigger_kind="metric"` |
| `disk-weekly-deep-sweep` | `da59ccfc-…a788` | weekly `0 3 * * 0` · Asia/Ho_Chi_Minh | **f · cancelled · f** | ari alarm (superseded 2026-12-12) |
| `tool-usage-daily-digest` | `3eae388f-…409e` | daily `0 8 * * *` · Asia/Ho_Chi_Minh | **t · running · f** | `repositories/source/seed.py:135-198` (boot seeder, fail-open from `manager.py:1212-1217`) |
| `sonic-weekly-review` | `8fd766bb-…c295` | weekly `0 0 * * 0` · Asia/Ho_Chi_Minh | **t · running · f** | ari alarm (**team** performance, not knowledge) |
| `daily-skill-system-watch` | `1e723ff9-…e6c5` | daily `0 5 * * *` · Asia/Ho_Chi_Minh | **t · running · f** | ari alarm |
| `ram-pressure-check-v2` / `-fresh-worker` | `c54089d5-…` / `e4e2823a-…` | daily `0 10 * * *` | **t · running · f** | ari alarm |
| `restore-time-remeasure` | `1ac81b0f-…` | daily `30 11 * * *` · UTC | **t · running · f** | ari alarm |
| `stage-tree-24h-daily` / `-fresh` | `93b55d14-…` / `246f7532-…` | daily `15 23 * * *` | **t · running · f** | ari alarm (BR-11 event-driven) |
| `llmproxy-2013-watch` ×2 | `30e4fcbd…` / `971c947f…` | cron `0 */2 * * *` · UTC | **f · cancelled · f** | ari alarm |
| **`central-maintenance-weekly`** (chain row) | `067cdc8d-…ee381db` | once, `run_at` 2026-11-28T20:33Z | **archived/cancelled 2026-12-07** | `repositories/source/maintenance_seed.py` (`SEED_NAME`) |
| **`central-maintenance-weekly-canonical`** | `2825b3e0-…cdc79` | — | **NEVER MINTED IN PROD** | same seeder (`CANONICAL_SEED_NAME`) |
| **POK librarian** | — *(no `source_configs` row)* | daemon-internal, every **24h** | **`UN_GATED`** (`IdlePolicy`) | `manager.py:5260-5300` → `services/pok_librarian.py` (`POK_LIBRARIAN_INTERVAL_HOURS=24.0` at `:1318`) |
| central maintenance (job) | `c71d15f0` | weekly | leader · **done** · 2026-11-18T05:32Z | `job_queue_items`, metadata carries `__ens_dispatch_chain__` |

**Stopped/cancelled one-shot self-alarms: ~86** (61 stopped + 25 cancelled; 4 running). The board's *"~40"* was measured 2026-12-02. *The architect independently counted 81 in a separate pass minutes earlier — the population is live and moving; **the design must not depend on the exact number**.*

### 2.2 The four-way classification (the board's hard requirement)

| surface | placement | reason |
|---|---|---|
| `disk-watchdog-backstop` | **UNTOUCHED** | Live, `system_owned`, on the central polling core, metric-gated. Not the sweep's subject. |
| `tool-usage-daily-digest` | **UNTOUCHED** | Live, different subject (tool telemetry), durable home already outside `releases/`. |
| `sonic-weekly-review` | **UNTOUCHED** | Live, **team** performance — explicitly *not* knowledge/work-stack. |
| `daily-skill-system-watch` | **UNTOUCHED** | Live, found real incidents (`wi-e7947658`, `wi-bd02b359`). |
| `ram-pressure-*`, `restore-time-remeasure`, `stage-tree-*` | **UNTOUCHED** | Live resource/timing instrumentation. |
| `disk-threshold-maintenance-90`, `disk-hourly-90-backstop`, `disk-weekly-deep-sweep`, `llmproxy-2013-watch` | **PROPOSED FOR RETIREMENT** (already cancelled — confirm the burial) | All `enabled=false`/`cancelled`; their function moved to `disk-watchdog-backstop`. **They still occupy listing rows and still mislead a census** — the board's own complaint (*"a listing that hides live things"*) applies in reverse: dead rows that read as live. |
| `central-maintenance-weekly` (chain row) | **PROPOSED FOR RETIREMENT** (already archived; the canonical row was never minted) | Archived 2026-12-07; the V2 fixed cron was the replacement. **It must not be revived** (the archive-aware guard already forbids it). |
| POK librarian | **ABSORBED as a PRECEDENT, not as a surface** | Its *shape* is the template the sweep copies (§5). Its function is untouched. |
| **The `futurer` sweep itself** | **COORDINATED** | §4 |

**No existing surface is retired *in favour of* the sweep** — the sweep replaces nothing. The retirement candidates above are retired on their own evidence (dead rows), and naming them here is a by-product of the census, not a cost of the sweep.

---

## 3. THE INPUT CENSUS — and the finding that reshapes the design

### 3.1 What the futurer can actually read (verified at the base)

`agents/futurer/meta.json` — **15 allow categories, 58 denied tool names**, `team_members: ["worker","explorer","governor"]`:

`council`, `instance`, `self`, `project`, `project_history`, `critical_notes`, `filesystem`, `context`, `job`, `help`, `knowledge`, `time`, `pok`, `nest-report`, `dynamic-skill`

| Required input | Read surface | Granted? |
|---|---|---|
| Board items (open / in_progress / blocked) | `board_list` / `board_get` (`board_tools.py:401`/`:466`) → `BoardService.list_items` (`board_service.py:314`) | ❌ **NO** |
| Open missions | `list_missions` / `get_mission` (`missions.py:841`/`:611`; read-only category) | ❌ **NO** |
| Blocked / stuck lanes | `job_list(statuses=[pending,processing,failed])` (`job_queue.py:1726`); `list_instances` (`instance.py:6940`) | ✅ |
| Anomalies | `anomaly_clusters` / `anomaly_report_detail` (`nest_report_read.py:453`/`:530`) | ❌ **NO** — the futurer holds **`nest-report`** (the **WRITE** category: `report_anomaly`), **not** `nest-report-read` (PRIVILEGED #18, `_tool_registry.py:1560-1582`) |
| Project open questions | `project_future_list`, `project_cn_list`, `project_history_list/search`, `pok_query` | ✅ |
| Own advice history | `pok_query` over `futurer-*` slugs | ✅ |

**Board is doubly gated.** It is a **privileged category** (`_tool_registry.py:619-641` — *"board is ONE GLOBAL namespace … Explicit `tools.allow: ["board"]` is the only access path"*) **and** every tool body carries the layer-2 authority gate:

```
daemon/tools/board_tools.py:104
BOARD_AUTHORIZED_AGENTS: frozenset[str] = frozenset({"ari"})
```

with the ruling text at `:96-103` — *"**ARI-ONLY — the user ruling of 2026-10-20 (Discord, direct) is BINDING and RETRACTS the earlier 'ari + leader' audience**"* — and `_is_board_authorized` (`:107`, returning `agent_id in BOARD_AUTHORIZED_AGENTS` at `:121`) as the **first statement of all four tool bodies** (`:293`, `:352`, `:409`, `:468`).

> **⇒ Granting the category alone is worthless:** the futurer would see four tools that all refuse at the body.

### 3.2 Consequence — the sweep is scoped by the host, not self-served

Because the futurer cannot read the board, missions, or anomalies, the commission's *"the futurer reads the nest's own open work"* **cannot be implemented literally**. Two mechanisms, and the design takes the first:

**(P) PRIMARY — scoped consult, no new grant.** The **daemon-side** section builder (a service, reading tables directly — the precedent is `anomaly_service._ensure_board_surface`, `anomaly_service.py:1091-1140`, and `maintenance_seed._surface_board_notice`, `maintenance_seed.py:1405-1460`, `created_by_instance="daemon:central-maintenance"` at `:158`) **selects** ≤N candidate subjects and computes their fingerprints. The dispatch envelope carries **each subject's own open-state facts** — bounded per subject, not a board dump. The futurer then gathers the rest of its evidence with the readers it **does** hold (`project`, `job`, `critical_notes`, `pok`, `knowledge`, `filesystem`), which is exactly its Phase-2 design (`agents/futurer/workflow.md`).

This **answers the objection to a host-assembled digest**: the objection is fatal when 123 open items are forced through a 4,000-char channel and the judge weighs *someone else's filter*. It is not fatal when a **sweep selects** — selecting is the sweep's job; advising is the futurer's. A consult is scoped by design; the futurer's own workflow says *"My caller hands me a question."*

**(A) ALTERNATIVE — read/write split of the board gate.** `BOARD_READ_AUTHORIZED_AGENTS = {"ari","futurer"}` / `BOARD_WRITE_AUTHORIZED_AGENTS = {"ari"}`; `board_list`/`board_get` check read, `board_create`/`board_update` keep write. Same-PR pin moves: `tests/unit/test_board_gap_pins.py:381` (asserts exactly `{"ari"}`), `tests/unit/tools/test_board_tools.py:445`, the category comment, and the pin sites at `_tool_registry.py:646-648`.

> 🟡 **This touches a binding user ruling and requires the Emperor's word.** A worker reported a pinned spec row (`futurer-sweep-emperor-pinned-spec`) stating *"board (your board readonly)… a read-only board grant for futurer is IN SCOPE"* — **UNVERIFIED by the architect**; if it holds, (A) is authorised but the pins must still move in the same PR. **Do not build (A) on an unverified spec row.**

**The 4,000-char channel is for the envelope only, never for evidence:** `_TASK_CONTEXT_MAX_CHARS = 4000` (`daemon/tools/instance.py:130`), truncated with `[... truncated, N chars total]` (`:189-196`). Measured today the board holds **123 open items** (todo 97 + in_progress 23 + blocked 3) ≈ 12–18k chars raw — 3–4× over the cap.

### 3.3 The delivery seam (B2-adjacent, and unsolved by grants)

`send_message` is **caller-side team-membership gated** (`_auth.py:90`). The futurer's `team_members` is `[worker, explorer, governor]` — **`ari` is unreachable**. The futurer also holds no `room` grant.

> **⇒ The memo travels the ordinary child→parent report channel, and the PARENT performs the delivery to the front door.** The futurer's authority stays untouched; this is not a gap to be closed by widening its grant.

---

## 4. THE SEAM — precisely

**Placement:** a new **guarded section builder** inside the existing `learning-engine-report` job — `section_futurer_advice` — following the spine's independently-guarded builder pattern (phase5 **D5.24**), emitting `proposed_actions[]` entries tagged `agent=futurer` with `group_id` / `depends_on` under the **D5.26 typed contract** (FIFO-packaged ≤8 reports / ≤40 actions, **never splitting a group** — **T5.2**).

| Aspect | What it does | What it must NOT own |
|---|---|---|
| **Trigger** | rides `learning-engine-report`'s **hourly** tick | ❌ no new `JobSpec`, ❌ no new `source_configs` row, ❌ no new timer |
| **Read** | open-work set from the DB (service-level); prior dispositions from the board | ❌ no board **authority** — it reads as a service, it does not act as an agent |
| **Write** | (1) POK pointer row; (2) a counts-only `maintenance_runs` audit row (POK-librarian shape, `pok_librarian.py:1310-1313`) | ❌ **no board item** (B2); ❌ no `releases/<v>/` (C3); ❌ no new table |
| **Compute** | per-subject fingerprint + dedupe comparison (§7) | ❌ no new metrics family (P3 owns the single +1) |
| **Skip** | capability probe for an absent futurer → **counted skip**, continue | ❌ never crash, never an import-time lookup of `agents/futurer` |

**Standing rule `wi-942c1844` (Emperor, Discord 2026-11-28) — binding, verbatim:**

> *"1. A NEW service is written under the NEW polling core architecture. Never added to the old. 2. When an OLD service is updated, find a chance to move it to the new architecture. 3. The new central polling engine is better in the long term, but it MAY HAVE BUGS. 4. If a root cause is related to the new polling engine, REPORT IT."*

The sweep complies by construction: it adds **no service at all**. If the core cannot express a required behaviour, **that gap is REPORTED, not worked around.**

### 4.1 The two spines — which carries it, and why

| | **Learning-engine spine** ✅ | **Central-maintenance chain** ❌ |
|---|---|---|
| state | on `origin/feature/learning-engine` @ `921dad1533`, **NOT merged** | chain row **archived/cancelled 2026-12-07**; canonical row **never minted in prod** |
| cadence | **hourly** `IntervalTrigger` ×3 JobSpecs (`-cost-rollup`, `-report`, `-consumer`), `DB_OFFLOAD` | weekly |
| delivery | report artifact + PENDING board items + **ari consumer** | file-grain `run-*.md`, keyed to `run_id` |
| disposition | **JOIN over board items by batch tag** (D5.8) — *no fifth status, no second ledger table* | report-writer's **three-class routing** (`auto_fix_now`/`needs_emperor_word`/`route_to_lane`) |
| dormancy | ships **DORMANT** (`enabled=True`+`shadow_mode=True` ⇒ executor `SKIPPED_SHADOW`, `engine/execution.py:438-452`) | n/a |
| verdict | **CARRIES THE SWEEP** | **does NOT** — a **dead surface**; building on it builds on a dead thing. Its disposition is **not queryable by tag** and its cadence is wrong. |

**A new store for dispositions would be a SECOND spine and is rejected.** The board+POK pair below *is* the shared disposition surface the learning engine already chose.

---

## 5. THE DURABLE HOME — two existing stores, two roles

**The defect to avoid (C3), verified in code:** `retention_evict` (`scripts/upgrade/lib.sh:13502`) scans **only release dirs** (`for d in "$rel"/*/`, `:13594`), keep-3 (`:425`), evicting the oldest non-pinned when superseded (`:13598`/`:13675`). The tool-usage digest was staged **into** the release dir (`stage.sh:549-608` → `releases/<ver>/tool-usage-artifacts/`), so promoting a greater version deleted it.

### 5.1 Store 1 — the POK pointer row (the sweep's own sanctioned store)

| | |
|---|---|
| **Table** | `project_operating_knowledge` (`repositories/pok/models.py:273`) |
| **Write API** | tool `pok_upsert` (`daemon/tools/pok.py:2389`) → `POKService.upsert` (`daemon/services/pok_service.py:509`) |
| **Granted today?** | ✅ **YES** — `pok` is allowed; `pok_upsert` is **not** in the 58-name deny list |
| **Slug** | `futurer-<subject-kind>-<subject-id>-<digest8>` |
| **Body** | ≤240 chars, ONE paragraph, no `#`-led lines — **pointer only** (subject ids + top-pick one-liner + board-item id + last input digest) |
| **Identity** | slug; same slug + same content = **no-op echo**; changed content = **SUPERSEDE** (lineage preserved, `intentional_supersede`) |
| **Evictable?** | **NO** — retention never touches it |

### 5.2 Store 2 — the advice board item (the reader's surface, and the disposition ledger)

| | |
|---|---|
| **Tables** | `board_items` / `board_notes` / `board_item_tags` (`models/board.py`; migration `20261020_060000_create_board_tables.sql`) — **ONE GLOBAL namespace** |
| **Created by** | **ARI** (the reader) — never the sweep (B2) |
| **Tags** | `[futurer-advice, <advice-slug>]` — `tags` are **create-only / IMMUTABLE** (`board_tools.py:230-234`) ⇒ **identity cannot drift** |
| **`body_md`** | the eight-part memo. **`body_md` is a STALE SNAPSHOT — the live scope rides the append-only notes.** |
| **`board_notes`** | **APPEND-ONLY child timeline**; FK **NO ACTION** ⇒ a hard parent delete is **refused by the DB by design**; no `updated_at`, never edited (`models/board.py:311-329`) |
| **`status`** | `todo → in_progress → blocked → done` — **the disposition vocabulary** (the board invents no fifth status) |
| **Evictable?** | **NO** |

**Split-brain rule: the BOARD wins.** The board item's status is the authoritative disposition; the POK row is the **index** and is superseded on the next pass that observes the closed disposition.

**Rejected homes:** any new table/migration (a second spine) · `releases/<v>/` (C3) · `.agents` file writes (`write_file` denied to the futurer) · `project_history_add` (denied, **and** it is the project ledger the sweep must never write) · `project_metadata_records` (single-value-per-key KV — wrong grain for a per-advice ledger).

---

## 6. THE READER DUTY — and the two ways it lands

The commission requires Ari's prompt to carry: **read → summarise → filter → record a disposition**. **Ari's prompt is a DB-versioned approval-lane artifact and cannot be edited by this lane** — runtime writes are **refused** at two `daemon/tools/filesystem.py` sites by `daemon/tools/prompt_artifacts.py` `check_write` (`:265-300`); edits run through a DB state machine with a **HUMAN-SESSION-ONLY** approval lane. Baseline pins: `agents/.prompt-artifacts.sha256` (futurer's four at `:90-93`; `meta.json` unpinned — DEPTH-2 `.md` only), re-stamped by `scripts/protection/generate_prompt_artifact_baseline.py` **in the same commit**.

**⇒ Two landing paths. Land the first now; the second is the Emperor's open question.**

### 6.1 Path A — the MECHANICAL duty (no approval required)

The duty is delivered by mechanisms Ari **already reads**, with **zero prompt-artifact change**:

1. **The dispatch payload text** of the job that carries the report — Ari receives the duty as the task itself.
2. **A POK operating entry** (`audience=operation`) — Ari receives POK at dispatch via the **`daemon/services/pok_ari_seam.py`**, which **EXISTS on `origin/latest`** (verified). This is the strongest available mechanism: POK is injected into Ari's context, so the duty arrives *with the evidence*.
3. **An Ari-authored board rule item** — Ari holds **full board authority today** (`BOARD_AUTHORIZED_AGENTS`), so Ari can write its own standing rule. No new authority is granted to anyone.

### 6.2 Path B — the PROMPT-ARTIFACT version (Emperor's approval REQUIRED)

A staged `ari` `workflow.md`/`rule.md` version via the prompt-version lane:

`POST /api/prompts/versions` (`routers/prompts.py:801-828`) → `submit` (`:700-735`) → **HUMAN-SESSION-ONLY `approve`** (`:616-663`; `_require_human_lane`, `prompt_version_service.py:1226-1289`; bearer refused **403 `HUMAN_LANE_REQUIRED`**) → selected by tag (`:828-867`).

> ### ⚠️ OPEN QUESTION FOR THE EMPEROR
> **Path B cannot land without your approval, and this lane will not pretend otherwise.** The prompt-artifact baseline re-stamp must ride the same commit. **Decision requested:** approve the staged `ari` prompt version carrying the reader duty, or rule that Path A (POK + payload + board rule) is sufficient.

---

## 7. THE DEDUPE DESIGN

**Requirement:** the same question must not produce a fresh recommendation every night.

### 7.1 The key shape

```
advice-identity = project_id + subject-kind + subject-id + input-digest8
input-digest8  = sha256( SORTED open-state facts of that subject )[0:8]
```

**Precedents mirrored — nothing invented:**

| Precedent | What it contributes | Citation |
|---|---|---|
| System-schedule seeder | **identity is the KEY, never the label** (`config['system_key']` + `system_owned=True`) | `system_schedules/seeder.py:130-168`; `registry.py:94-99` |
| Knowledge tools | the deterministic content-hash pattern | `sha256("experience:{project_id}:{text}")[:32]`, `knowledge_tools.py:262-272` |
| Job queue | **enforced at rest** — partial UNIQUE index + `ON CONFLICT DO NOTHING` | `idx_job_idempotency`, `repositories/job_queue/models.py:282-306`; `create_or_get_by_idempotency_key`, `repository.py:718-743` |
| Learning engine | **JOIN, not a table**; overflow token | D5.8; D5.9 `DISPOSITION_UNREADABLE(joins_or_overflow)` |

**Where last-seen state lives:** the POK row itself (`content_sha256` + body digest + board-item id). **No new column, no new table.**

### 7.2 The comparison rule — four cases

| case | condition | behaviour |
|---|---|---|
| **(i) suppress** | digest identical **∧** board item **open** | **NO-POK-WRITE** + skip. The row's `updated_at` shows last-checked. |
| **(ii) never re-raise** | digest unchanged **∧** a disposition is recorded (`done` / deferred-with-reason) | **suppress.** The digest hashes the *underlying state*, so a real change yields a **new** digest = genuinely new advice. |
| **(iii) supersede** | digest **changed** | `intentional_supersede` the prior POK row; the new memo carries **delta-since-last** (the board's report contract). |
| **(iv) M12 — unreadable ≠ absent** | a board/POK read **fails** | **NEVER mint "no change."** Emit named unknowns. (`seeder.py:138`, `:161` `SCAN_UNREADABLE`) |

**Read order:** the board **first** (`board_list(tag="futurer-advice", status="open", with_notes=True)` — notes oldest-first = prior dispositions, `board_service.py:322-348`), then the POK rows.

**Overflow:** `board_list` caps at **200** with no offset (`board_service.py:404-425`). Above it, emit `DISPOSITION_UNREADABLE(joins_or_overflow)` — **never** "all complete."

**The loop self-heals:** the POK row is written by the futurer (atomic); the board item **only** by Ari's reader duty. If Ari never acts, the next pass sees *unchanged digest + open board item* and re-raises with a **"still open"** marker — the rot becomes visible instead of silent.

---

## 8. THE NON-MUTATION BOUNDARY

### 8.1 What is already outside the futurer's reach — **no new guard needed**

`system_upgrade`, `secrets`, `ens-env`, `board`, `view-write`, `self-alarm` are all **privileged default-deny** and **none are held**. No promote path. No credential read path (`ens-env` is PRIVILEGED, `_tool_registry.py:532-560`; `filesystem` is bounded by `WorkspaceGuard`, `workspace_guard.py:32-70`).

**The deny is effective — verified twice, independently.** `resolve_tool_filter` (`instance.py:471-483`): *"If allow is set → start with allowed items, **expand categories**. Apply deny → remove denied items (**deny wins conflicts**)."* So `filesystem` in the allow list does **not** leak `write_file`/`edit_file`. **Closed.**

### 8.2 🔴 The laundering path — the boundary is NOT structural

```
futurer ──spawn_instance──▶ worker ──▶ bash / write_file / edit_file
           (_auth.py:90 team gate)      (worker meta.json allows bash+fs)
```

`team_members: ["worker","explorer","governor"]` is a **designed capability** — the futurer's own `description` says it *"convenes governor-council deep review for contested choices."* A council pointed at `councilor_agent_id="worker"` is **the same hole with a review-shaped label**.

**🔴 And a second, quieter one:** `pok_upsert` and `pok_gate_answer` are **not** in the 58-name deny list. They write project operating knowledge. **"Never writes the project ledger" is currently convention, not structure.**

**🟡 Convention-level fences to harden:** the **`critical_notes` category is not privileged** — the per-tool deny list is the only fence, so deny-list drift silently reopens the Emperor's categories. And `inner_soul` is granted (persona self-mutation, backstopped only by the human-session approval lane).

### 8.3 The guard rails

| # | Guard rail | Enforcement point |
|---|---|---|
| **(a)** | The dispatch payload grants **no mutator**; the tool set comes from `meta.json` at spawn. The sweep **asserts at dispatch time** that `resolve_tool_filter(...)` for the futurer yields zero mutators. | `_apply_tool_filter` (`instance.py:8256`) → `resolve_tool_filter` (`:471`); assertion in the sweep's dispatcher |
| **(b)** | The advice artifact is written by a **daemon-side writer the futurer does not hold** — never by a tool it has. | precedent `view_write.py` (ari-only, in-body gate); the POK row is the one write the futurer *does* hold, and it is pointer-only |
| **(c)** | **The assertion shape** (below) | the test states it; it is not a prose promise |
| **(d)** | Promotion / ledger / credential exclusions — **already privileged**; harden the two convention-level fences (deny `pok_upsert`+`pok_gate_answer`, or gate by role; make the `critical_notes` write arm privileged) | `_tool_registry.py` PRIVILEGED set + `meta.json` deny |
| **(e)** | The Emperor's critical/breaking categories stay with Ari and the Emperor — the sweep **additionally refuses** any consult recommending an action in a privileged category, and treats futurer output as **advisory only** (never fed into an action-binding nonce or an approval flow) | the sweep's dispatcher |

**The assertion shape (c) — verbatim:**

> *"The futurer's effective tool set, post-`_apply_tool_filter`, contains **zero** tools whose name is in `MUTATOR_TOOL_NAMES` **and zero** tools whose category is in `MUTATOR_CATEGORIES`; **AND** the futurer's `team_members` contains **no agent whose own effective tool set contains a mutator**."*

> ### ⚠️ OPEN QUESTION FOR THE FRONT DOOR
> **The last clause collides with the futurer's designed council capability.** Closing the laundering path structurally means either **(i)** a server-side councilor/team allowlist rejecting mutator-capable agents when the caller is the futurer, or **(ii)** removing `worker` from its `team_members` — which **degrades the on-demand consult** the Emperor already uses. **This is a front-door decision, not an architect's call.**

---

## 9. THE CADENCE ARGUMENT

**The spine's actual cadence:** **hourly** `IntervalTrigger` on three `JobSpec`s (`learning-engine-cost-rollup`, `-report`, `-consumer`), `concurrency_class="DB_OFFLOAD"`, kill-switch `ENSEMBLE_LEARNING_ENGINE_ENABLED` resolved per tick (`engine/killswitch.py:98-132`). The board's *"weekly + on major events"* is the **intended content cadence**, implemented as hourly ticks + a 12h consumer throttle + 168-artifact retention (≈7 days).

**The nightly requirement is satisfied by containment, not by a new timer.** The Emperor's sleep window is ≈23:00–07:00 local (Asia/Ho_Chi_Minh, UTC+7). **No recurring surface fires between 00:00 and 05:00 local** — verified empty. The spine's hourly tick already covers it.

**Therefore no separate cadence paragraph is owed**, because the commission's requirement 3 (*"if you conclude a genuinely separate cadence is needed"*) is not triggered: **the spine's cadence strictly contains the nightly requirement.** A nightly gate rides the spine's own tick — the four-case gate pattern the spine already uses (D5.5):

| gate | condition | action |
|---|---|---|
| (i) | a sweep is **in flight**, or its job is non-terminal | **SKIP** |
| (ii) | last sweep **< N hours** ago | **SKIP** |
| (iii) | **not** inside the night window | **SKIP** |
| (iv) | open-work fingerprint **unchanged** ∧ no unacted item crossed a priority threshold | **SKIP** |
| — | all clear | fire |

**🟡 One consequence to confirm:** the consumer's **12h throttle** means Ari — and therefore the futurer advice — is delivered **at most every 12h**. That is compatible with a nightly read, but it is not "overnight-fresh at 06:00." **Confirm this matches intent.**

**The board's "prefer reusing an existing slot" is satisfied by reusing the spine itself** — no slot is minted. The nearest reusable *slot* would be `daily-skill-system-watch` at **05:00** (2h after waking) or `stage-tree-24h-daily` at **23:15** (pre-sleep); neither is needed.

---

## 10. THE DEPENDENCY — stated plainly

**The sweep FIRES only when ALL THREE hold:**

1. **This lane's own release is live.** *(Not yet — this is a design-only lane.)*
2. **The `futurer` agent is present in the running release.** ✅ **TRUE TODAY** — `v0.32.139` was promoted **2026-12-23T07:54:27Z**; `/home/nea/agents-ensemble/current/agents/futurer/` holds all five files.
3. **The learning-engine spine is merged and its flag is flipped.** ❌ **NOT YET** — `origin/feature/learning-engine` @ `921dad1533` is **NOT merged** into `origin/latest`; and it **ships DORMANT** (`shadow_mode=True` ⇒ `SKIPPED_SHADOW`), with the flag flip being a **user-owned ceremony**.

> **The futurer agent's presence alone does not enable the sweep.** Until (1) and (3) land, the seam is **dormant by construction** — which is the correct, observable behaviour: *"a broken spine renders zero, not one"* (`tests/unit/metrics/test_metrics_family_w1.py`).

**The seam MUST tolerate an absent futurer** (rollback to `v0.32.131`, an agent not registered, a future release that drops it): a **soft, late-bound registry lookup at execution time**, a **counted skip** (`futurer_absent_total`), recorded in the report's per-section status. **Never a hard import, never a crash.**

---

## 11. RISKS

| sev | risk | mitigation |
|---|---|---|
| 🔴 | **The spine is not merged.** A premature implementation is orphaned. | Build the section builder **against the spine's declared shapes** (D5.24/D5.26/D5.8), land only after the spine merges. |
| 🔴 | **B1 — the futurer cannot read the board/missions/anomalies.** | §3.2 (P) scoped consult; (A) read-split only on the Emperor's word. |
| 🔴 | **B3 — the laundering path** futurer → worker → `bash`. | §8.3(c) assertion + **front-door decision** on the council capability. |
| 🟡 | **B2 — the sweep cannot write the board.** | Correct by design: the reader writes it. Do not "fix" this by widening a grant. |
| 🟡 | **The 12h consumer throttle** caps delivery freshness. | §9 — confirm intent. |
| 🟡 | **Board read-split touches a binding user ruling**; pins must move in the same PR or the tree goes red. | `test_board_gap_pins.py:381`, `test_board_tools.py:445` — same PR. |
| 🟡 | **POK write-gate friction** — an automated `pok_upsert` may return a `gate_id` envelope. | Answer via `pok_gate_answer`, or surface the failure. **Never silently retry; never treat a gate refusal as "suppressed."** |
| 🟡 | **`critical_notes` category not privileged** — deny-list drift reopens the Emperor's categories. | §8.3(d). |
| 🟢 | **The Ari Room was measured AT ITS MEMBER CAP** 2026-12-23T08:07Z. | The memo travels child→parent; the parent delivers. Room-cap stays the sibling lane's, flagged not assumed. |
| 🟢 | **In-memory-only state: none.** Both homes are DB rows. | — |

---

## 12. DECISIONS PENDING

| # | decision | owner | what I would do under each answer |
|---|---|---|---|
| **D1** | **Approve the staged `ari` prompt-artifact version carrying the reader duty?** (§6.2) | **Emperor** | **Yes** → Path B lands via the human-session lane with a same-commit baseline re-stamp. **No** → Path A (POK + payload + board rule) is the duty's whole delivery, and the design is complete without it. |
| **D2** | **Is the board read/write split (A) authorised** under the ARI-ONLY ruling of 2026-10-20? | **Emperor** | **Yes** → split `BOARD_READ_AUTHORIZED_AGENTS`, move the pins in the same PR. **No** → the primary design (P) stands unchanged; no grant is touched. |
| **D3** | **Close the laundering path structurally** — councilor allowlist, or strip `worker` from `team_members`? | **Front door (Ari)** | **Allowlist** → the on-demand consult keeps its capability; the sweep is bounded. **Strip** → simpler and stronger, but it degrades the consult the Emperor already uses. **I recommend the allowlist.** |
| **D4** | **Deny `pok_upsert`/`pok_gate_answer` to the futurer**, or keep them for POK authoring? | **Front door** | **Deny** → "recommends only" becomes structural, and the sweep's POK pointer must then be written by a daemon-side writer instead. **Keep** → the pointer stays futurer-written, and the commission's "never writes the project ledger" must be restated as "never writes the *PM* ledger." |

---

## 13. OPEN QUESTIONS (unresolved, not guessed)

1. **"Pledge note" — no surface by that name exists** (repo-wide grep = 0 hits). Nearest real surfaces: memoir (ari-only, PRIVILEGED #19), critical notes, board notes. Recommended substitute: `pok_query` over the futurer's own `futurer-*` rows. **UNVERIFIED pending the Emperor's intent.**
2. **Plane tickets read path** — the futurer holds no `plane`/`mcp` grant; `plane_*` tools arrive via `DYNAMIC_TOOL_PREFIXES` expansion (`instance.py:543-551`), and a bare `"plane"` allow token grants the **whole live surface including write verbs**. Either deny-list the mutator names in the same grant, or pass a bounded ticket digest in the envelope. **Needs a ruling.**
3. **Whether the spine has an event-spine / metric-condition trigger for "major events"** — the plan describes only hourly `IntervalTrigger`s. **UNVERIFIED; treat as aspirational.**
4. **The Emperor-pinned spec row `futurer-sweep-emperor-pinned-spec`** (worker-reported, authorising the board read-split). **UNVERIFIED by the architect.**
5. **Whether the futurer's installed instance workdir is bounded by `WorkspaceGuard` to a path excluding `.env`.** **UNVERIFIED.**

---

## 14. EVIDENCE INDEX

- **This document:** `.agents/shared/planning/futurer-overnight-sweep/architecture-recommendation.md` (worktree `/home/nea/ensemble-src-wt-futurer-overnight-sweep`, base `2e45d516b`)
- **Evidence pack** (every surface, every citation, the full steer corrections): `.agents/shared/planning/futurer-overnight-sweep/reconciliation-evidence.md`
- **Fan-in:** `system-decomposition` (verdict + seam + cadence) · `data-flow-design` (input census, home, dedupe, disposition) · `security-design` (boundary, laundering, guard rails) — one skill per worker.
- **Base state:** `origin/latest` = `2e45d516bdc88265c8db96a4d95e6b4f8572abf5` (= tag `v0.32.139`'s target) · learning-engine spine `origin/feature/learning-engine` @ `921dad1533fc9a270eb34a333c6d8a2529be9776`, **NOT merged** (merge-base `4bf02c122a`).

---

### Appendix — the eight-part contract, verbatim from the base

`agents/futurer/soul.md:33-46` — *"Every consult returns these eight sections, in this order. I never reorder them and never drop one:"*

> 1. **Near future** — what is better now, and why.
> 2. **Far future** — what pays off later, and what it costs now.
> 3. **Quick win** — the cheapest step that yields a visible result.
> 4. **Urgent** — what cannot wait, and why.
> 5. **Can delay** — what can wait, and the cost of waiting.
> 6. **Advantages and tradeoffs** — per option, stated as tradeoffs rather than sales.
> 7. **The pick** — one recommended option, and the concrete next action that brings it about.
> 8. **Confidence** — how sure I am, and what evidence would change the answer.
>
> *An unknown is never smoothed over: it appears inside the section that owns it, marked as unknown, with what would resolve it.*

**Note on the 53 = 37 readers + 18 bounded mutators figure:** it is the **commission's derived count**, not a verbatim fact. The verbatim facts are **15 categories / 58 denies**. The expansion runs through `list_tools_by_category()` at runtime, and the house has already been burned exactly there — `wi-1ca84e44`'s third defect was comparing category-shaped allow lists against tool-name-shaped ledgers with exact string equality. **Treat the split as derived.**
