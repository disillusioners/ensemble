# Agent Snapshot subsystem — READ-ONLY FORENSICS

**Commission:** "Is the snapshot system working good today?" (Emperor, via the front door)
**Scope:** snapshot subsystem ONLY (no POK / skill / RAG-KB / context-dir / project-metadata review).
**Lane:** sonic-leader (read-only forensics; no code change, no lane dispatch — the deliverable is this document).
**Measurement window:** 2026-12-02 02:15Z → 02:35Z (all "measured at" stamps below are inside it).
**Fences honored:** read-only. No code change, no DB write, no config/managed-key write, no daemon restart, no release stage/promote, no POK write, no board item. The only write is this file (plus nothing else). All DB access is SELECT-only against the live Postgres. No bare `env` was executed; the DB password was read from `.env` into a shell variable and passed to `psql` via `PGPASSWORD` — never printed.

---

## 0. Verdict (one sentence)

**The snapshot system is mechanically alive but effectively narrow: it works exactly where it has been wired (the tester lane), reaches 23.5% of eligible warm starts, and NO instrument anywhere measures whether the lessons it carries were useful.**

**Scorecard**

| # | Question | Headline number | Surface |
|---|---|---|---|
| 1 | Creation on in live config? | **ON** (`snapshot_create_enabled="on"`, set 2026-10-05, unchanged) | `project_metadata_records` (live PG) |
| 1 | How many snapshots? | **60 rows** (28 active / 31 failed / 1 superseded); 74 capture invocations | `snapshots`, `snapshot_usage_counters` |
| 1 | Trend | **flat/bursty**, ~6.7/week over 9 ISO weeks; no growth | `snapshots.created_at` |
| 1 | By agent family/version | tester **22** (6 active), worker 4, coder 1, **NULL/version-unattributable 33**; **developer / developer[v2] / sonic-* / video-* = 0, ever** | `snapshots.agent_space_key` |
| 2 | Warm starts ever | **235** (23 distinct snapshots); 158 pre-vsss, 77 post-vsss | `snapshot_usage_counters` (`spawn:snapshot:*`) |
| 2 | Warm starts, last 5.4 d | **40** (all tester) | `[SnapshotSpawnWarm]` log lines |
| 2 | Eligible vs actual | **40 of 170 agent-driven eligible spawns = 23.5%** (40/173 = 23.1% incl. system spawns); gap = **130 cold (76.5%)** | log spawn lines + live meta.json |
| 2 | Per-family warm rate | tester **72.7%** (40/55); developer **0%** (0/95); sonic-tester 0/11; sonic-reviewer 0/9 | log + `instances` |
| 3 | Stage 3 reached | **47** times (40 warm-path + 6 R9 pre-create + 1 empty) | `decision_overlay_shadow` (`seam_id=snapshot.l3.selection`) |
| 3 | Stage 3 answered vs deferred | **46/47 answered (97.9%)**, 0 deferred to stage 2 | same |
| 3 | Stage 1 / stage 2 counters | **NONE EXIST** (reach UNKNOWN); stage 2 failed twice (404) | source + logs |
| 3 | Zero-result rate (warm path) | **130/170 = 76.5% cold**; 115 of them = empty target space | `instances` + `snapshots` |
| 4 | Age at consumption (25 measured) | <1d **7**, 1–7d **18**, 7–30d **0**, ≥30d **0** | `instances.created_at` − `snapshots.created_at` |
| 4 | Freshness guard | **YES** — 30d hard refuse (expired), 7d drift note (stale); `verify=git` is opt-in | `daemon/services/snapshot_executor.py` |
| 4 | Cross-version pickup | **prevented BY CONSTRUCTION** since 2026-11-12; 0 cross-space warm starts in 19 days | SQL predicate + counters |
| 5 | v0.29.8 malformed→stage-2 fix | **PRESENT in the live binary** (manifest→commit→sha256 chain) | `manifest.json` + `ensemble-prod` |
| 5 | Third class (ids don't resolve) | **OBSERVED LIVE once** in the window → the spawn ran cold | `ensemble.log.3` + `instances` row |
| 6 | Any "this snapshot was USEFUL" metric? | **NONE — zero, anywhere** | `daemon/checkpoint_metrics.py` (11 families, all checkpoint) |
| 6 | Cost side measured? | capture cost **YES** (~83k input tokens, ~63s wall); benefit side **NEVER** | `[SnapshotCapture]` log lines |
| 7 | Where do snapshots live? | **Postgres only** (3 tables). No file payload → **no release-dir eviction exposure** | live PG + `find` on install dir |
| 7 | Retention | **NONE** — no delete path; rows accumulate forever; expiry is computed at query time only | `daemon/repositories/snapshot/repository.py` |

---

## 1. CREATION — is capture on, how many, what trend?

**Surfaces:** live PG `ensemble_prod` @ 10.44.0.2:5432 (confirmed identical to the running daemon's `POSTGRES_*` via `/proc/85173/environ`); `project_metadata_records`; `snapshots`; `snapshot_usage_counters`; `agents/*/meta.json` in the live release tree.

- **Live knob: ON.** `snapshot_create_enabled = "on"` on project `71931ae0-0f25-5fbf-853b-2a78cc978d7e` (the `SYSTEM_DEFAULT_PROJECT_ID`), written **2026-10-05T13:15:38Z**, `updated_at` unchanged since. This is the R15 managed toggle consulted by `snapshot_create` (`daemon/services/snapshot_settings_utils.py`); default would be OFF, so this row is what turns capture on.
- **Rows vs invocations.** 60 rows in `snapshots`; the capture counter totals **74** invocations (`tester` 62, `worker` 10, `coder` 2). Rows < invocations because the R9 verdict returns REUSE without creating a row.
- **Windows** (measured 2026-12-02 02:32Z, `now()` = 2026-12-02 02:32:29Z):

  | window | all statuses | active only |
  |---|---|---|
  | 7 d | 6 | 6 |
  | 30 d | 35 | 17 |
  | 90 d (= all) | 60 | 28 |

  First snapshot 2026-10-07T19:04:46Z; last 2026-12-01T18:25:24Z.
- **By agent family / version space** (`agent_space_key`, the versioned identity `registry.compose_agent_space_key`):

  | space | total | active | d7 | d30 |
  |---|---|---|---|---|
  | `tester` | 22 | 6 | 3 | 22 |
  | `worker` | 4 | 3 | 2 | 4 |
  | `coder` | 1 | 1 | 1 | 1 |
  | `NULL` (version-unattributable) | 33 | 18 | 0 | 8 |
  | `developer` / `developer[v2]` | **0** | 0 | 0 | 0 |
  | `sonic-reviewer` / `sonic-tester` / `video-*` | **0** | 0 | 0 | 0 |

  Creator distribution: `tester` 49, `worker` 9, `coder` 2. Project distribution: 57 rows in `83da04de`, 2 in `54debc61`, 1 in `71931ae0`.
- **Trend (ISO week, all statuses):** W41 3 · W42 6 · W43 11 · W44 5 · W45 4 · W46 8 · W47 16 · W48 4 · W49 3 → **flat/bursty, ~6.7/week, no growth**. No snapshot was created on 2026-12-02 so far.
- **Failure mode:** all **31 failed rows** carry `digest.error = "TimeoutError: "`. Failure rate by week: W41 66.7% · W42 33.3% · W43 54.5% · W44 60% · W45 25% · W46 50% · **W47 81.3% (13/16)** · **W48 0% · W49 0%**. The timeout storm stopped after 2026-11-22 — but nothing monitors it (the capture counter counts invocations, not failures; the failure lives only in the row).

---

## 2. CONSUMPTION — warm starts vs eligible spawns

**Surfaces:** `snapshot_usage_counters` (durable, cumulative); `[SnapshotSpawnWarm]` log lines (every warm spawn); `daemon.services.instance_lifecycle` "Spawning instance …" log lines (every spawn, including rows later GC'd from `instances`); `instances` table; live `agents/*/meta.json` (`snapshot_enabled`).

- **Warm starts ever: 235** (sum of 23 `spawn:snapshot:*` counters). Split by era, from each counter's `updated_at` (last consumption): **158 pre-vsss** (NULL-space snapshots, all with last consumption ≤ 2026-11-12T20:49Z) and **77 post-vsss** (space-keyed snapshots, all with last consumption ≥ 2026-11-16).
- **Warm starts in the log window** (2026-11-26T01:03:00Z → 2026-12-02T02:34:02Z = **7.06 days**; 6 log files, ~57 MB; the window boundaries are NOT file mtimes — each file's first/last `Spawning instance` id was joined to `instances.created_at`): **40**, and the DB join proves **all 40 targets were `tester`**. They drew on only **6 distinct snapshots** (one snapshot — `0fdabce3` — served **22** warm starts).
- **Eligible spawns** = spawns of an agent whose live meta carries `snapshot_enabled: true`. **The live v0.32.3 registry has NINE such agents**, not two: `tester`, `developer`, `developer[v2]`, `sonic-reviewer`, `sonic-tester`, `video-capturer`, `video-editor`, `video-producer`, `video-verifier`. (The commission's premise "tester and developer[v2] today" understates the live surface — measured from `releases/v0.32.3/agents/*/meta.json`, 2026-12-02.)
- **Eligible-vs-actual (log window 2026-11-26T01:03Z → 2026-12-02T02:34Z = 7.06 days, every spawn counted):**

  | target | agent-driven spawns | warm | cold | warm rate |
  |---|---|---|---|---|
  | tester | 55 | 40 | 15 | **72.7%** |
  | developer / developer[v2] | 95 | 0 | 95 | **0%** |
  | sonic-tester | 11 | 0 | 11 | 0% |
  | sonic-reviewer | 9 | 0 | 9 | 0% |
  | video-* | 0 | 0 | 0 | — |
  | **total** | **170** | **40** | **130** | **23.5%** |

  "Agent-driven" = the spawn log line carries a parent id (the tool path always sets `parent_id=current_instance_id`); only 3 of the 173 eligible spawns in the window were parent-less (system/scheduler).
- **DB cross-check over the same 7.06-day window** (surviving rows only — 15 of the 40 warm instances were GC'd from `instances`, so this under-counts warm): 125 eligible spawns, 25 warm (all tester) = 20.0%.
- **Root cause of the gap — the producer/consumer grant matrix is inverted (structural, not tuning).**
  - `snapshot_create` + `snapshot_search` are granted (live `tools.allow`) to: **tester, worker, coder**.
  - `snapshot_enabled: true` (consume) is on: **tester, developer, developer[v2], sonic-reviewer, sonic-tester, video-***.
  - Net: only `tester` holds both. `developer`/`developer[v2]`/`sonic-*` can consume but can **never produce** — their spaces have never held a row, so their searches return zero candidates at Stage 0 and they warm-start 0% of the time, permanently. `worker`/`coder` can produce but **cannot consume** — their 13 snapshot rows are reachable only by an explicit `snapshot_id`.
- **Second structural blocker — D8 project scope.** In the DB-surviving eligible subset (125), **27 spawns had a parent in a non-live project** (`71931ae0` sys-default ×7, `a5f20438` ×16, `54debc61` llm-supervisor-proxy ×4) and **0 of them warmed** — the search is project-scoped and 57 of the 60 snapshot rows live in `83da04de`. All 25 warm tester spawns had a parent in `83da04de`.

---

## 3. SEARCH INSTRUMENTATION — is the 3-stage path exercised?

**Surfaces:** `daemon/services/snapshot_search_service.py` (v0.32.3 source); `decision_overlay_shadow` log lines; `[SnapshotSearch]` WARNING lines; `snapshot_embeddings`.

- **Per-stage counters: NONE.** The search service emits no counter at any stage. The ONLY per-stage evidence in the live system is (a) WARNING lines on the two failure paths and (b) the decision-overlay shadow recorder, which fires from inside `_llm_select` and logs the LLM's picked-id list as sha256s.
- **Stage 0 (candidate fetch):** invoked on every warm-path search. Not counted.
- **Stage 1 (BM25):** reached only when Stage 0 returned candidates. **Reach count UNKNOWN** (no counter). For developer/sonic targets Stage 0 returns zero, so stage 1 is never reached for them.
- **Stage 2 (cosine rerank):** reached when stage 1 returns ≥1. **Failed twice** — `[SnapshotSearch] Embedding rerank failed, falling back to BM25+tag-overlap: 404 page not found` at **2026-12-01 00:55:36Z and 01:41:18Z** (`ensemble.log.1`). Those two searches silently degraded to the BM25+tag-overlap order, which is a *different* score scale than the happy path (documented in-code as non-comparable). Embedding-side data does exist: `snapshot_embeddings` holds **240 rows across 29 snapshots** (8 trigger queries each); the 31 failed snapshots have **0** embedding rows.
- **Stage 3 (LLM select): reached 47 times in the window**, decomposed by the shadow lines (`seam_id=snapshot.l3.selection`, `reason=switch_off` — the S1 decision seam is OFF, but the shadow recorder still logs the heuristic outcome):

  | heuristic_outcome | count | what it is |
  |---|---|---|
  | `kind=list;count=1` | **40** | the warm-path searches that succeeded (1:1 with the 40 warm starts) |
  | `kind=list;count=5` | **6** | the R9 "search-before-create" pre-search at capture time (1:1 with the 6 `[SnapshotCapture]` lines) |
  | `kind=list;count=0` | **1** | a well-formed but EMPTY selection — the third class (§5b) |

  47 = 40 + 6 + 1 → **every stage-3-reaching search in the window is accounted for**.
- **Stage 3 answered vs deferred:** answered (picked ≥1) **46/47 = 97.9%**; deferred to the stage-2 order **0/47** — there is no `[SnapshotSearch] LLM select failed` line for the snapshot path in the window (the two "LLM select failed" lines present belong to the sibling `skill_search_service`).
- **Zero-result rate (the caller-visible one):** **130 of 170 eligible spawns ended cold (76.5%)**. Attribution of the cold set, measured parts:
  - **115 (67.6% of all eligible): Stage-0 empty** — the target's space holds zero snapshots (developer 95 + sonic-tester 11 + sonic-reviewer 9). Stage 1 is never even reached.
  - **27 of the 125 DB-surviving eligible spawns: cross-project** (D8) → Stage-0 empty.
  - **1: stage-3 empty selection** (§5b).
  - Remainder (same project, same space, Stage 0 non-empty): **4 measured** in the DB subset (1 = the stage-3 empty, 3 = BM25 zero-match / other). The exact stage-1 zero count is **UNKNOWN** — no counter exists.
- **Search reach:** of 170 eligible spawns, only **41 (24.1%)** reached stage 3 at all.

---

## 4. STALENESS — age distribution and the freshness guard

- **Age at consumption, measured exactly** (`instances.created_at` − `snapshots.created_at`, 25 warm instances whose rows survive): **<1d = 7 · 1–7d = 18 · 7–30d = 0 · ≥30d = 0**. Every measured warm start in the current era consumed a snapshot younger than 7 days.
- **Upper bound over the whole history** (each consumed snapshot's `counter.updated_at` − `snapshots.created_at`; the last consumption is the oldest-age bound for that snapshot): max **29.0 days**; **12 snapshots were consumed at 7–30 days** (the "stale" class, warmed with a drift note); **0 at ≥30 days** → the 30-day expiry gate has **never** been breached in the recorded history.
- **Guards that DO exist** (`daemon/services/snapshot_executor.py`, `daemon/tools/snapshot_tools.py` at v0.32.3):
  - `SNAPSHOT_FRESH_MAX_AGE_DAYS = 7` → `freshness="stale"` → the warm start still happens, but a mandatory drift note is appended to the citation line AND to the injected staleness warnings ("snapshot is stale (age Xd > 7d) — verify digest assumptions against the current state before acting on them").
  - `SNAPSHOT_EXPIRED_AGE_DAYS = 30` → `freshness="expired"` → **hard refuse**, cold spawn. Enforced in two independent places (the search top-hit check and the post-consume staleness re-read).
  - Plus: `status='active'` only; D8 project scope; vsss version-space scope; a belt-and-braces TOCTOU re-read that refuses on space mismatch.
  - **What does NOT exist:** `verify=git` (the repo-divergence anchor) is **opt-in** — `spawn_instance`'s default is `verify="metadata"`, so by default a snapshot that is 29 days old (inside the window, "stale") warms with a *prose* warning and no content check. There is no per-project TTL, no per-task-type TTL, and no measurement of drift between capture and consumption.
- **Does the versioned space prevent the cross-version stale pickup by construction, or by convention? — BY CONSTRUCTION.** Stage 0 is a SQL predicate `project_id + status='active' + agent_space_key = :key`; NULL-key rows match no version (fail-closed); a missing/unresolvable key short-circuits to cold without searching; and the re-read belt refuses a TOCTOU space flip. Empirically: **all 17 NULL-space snapshots have their last consumption on or before 2026-11-12T20:49Z** (vsss merged 2026-11-12T15:20:39Z, commit `ac9849bf7`); since then **0 cross-space consumptions in 19 days / 77 warm starts**, every one inside the target's own space. So the prior "dev instance warm-started from a stale tester snapshot" exposure is structurally closed — **provided the space key resolves**. Caveat: **33 of 60 rows (55%) are still NULL-key** (legacy + deleted-instance captures) and are therefore permanently unreachable by the automatic path.
- **Concentration risk (measured):** one snapshot (`0fdabce3`) served **22 of the 40** warm starts in the window. The "space" is not "the version's best recent work" — it is whatever the search ranks first, and a single long-lived tester snapshot dominated.

---

## 5. FAIL-CLOSED-TO-EMPTY

### (a) The v0.29.8 fix (malformed stage-3 selection → stage-2 order) — PRESENT in the live binary, verified by chain, not by release note

1. `/home/nea/agents-ensemble/releases/v0.32.3/manifest.json`: `version=v0.32.3`, `staged_at=2026-12-01T21:43:22Z`, **`source_commit=7f165db8e3b6c2900b6477970cdfe9b5f86bbe44`**, `binary_sha256=5a9577b87eff7b1c7386b0e79105761a146d674ddc92a339939160bfce730d8c`.
2. That commit's `daemon/services/snapshot_search_service.py` (lines 727-733) carries the local fallback: *"Malformed response — the parser could not locate a selection object. Fall back HERE, locally, to the stage-2 order … A WELL-FORMED but empty selection (`{"selected": []}`) means the LLM declined to pick — that must stay empty."* (Fix commit `e60a3e37e`, present in tag v0.29.8.)
3. `sha256sum` of the on-disk `releases/v0.32.3/ensemble-prod` == `manifest.binary_sha256` → **MATCH**.
4. The running daemon's exe is exactly that file: pid **85173**, `exe=/home/nea/agents-ensemble/releases/v0.32.3/ensemble-prod`, started **2026-12-02T00:55:54Z**.
   ⇒ the fix is in the running binary.
   **Caveat on method:** grepping the PyInstaller binary for the message text returns 0 hits — the archive is compressed (even the known-present `"SnapshotSpawnWarm"` is not greppable). The manifest→commit→sha256 chain is the valid probe; a binary grep would have been a false negative.
5. **Runtime exercise: 0** — no malformed stage-3 response occurred in the window, so the fallback path is present but unproven at runtime.

### (b) The third class (well-formed selection whose ids do not resolve → empty result) — OBSERVED LIVE, once

- **2026-11-27T20:41:36Z** (`ensemble.log.3`): `[SnapshotSearch] LLM picked unknown id='0fdabce3-478f-4ae9-bf35-884b50d4875b' — dropped`. The real snapshot id ends `…-584b50d4875b` — the LLM **hallucinated one character**. The picked list became empty; the shadow line for the same timestamp records `heuristic_outcome=kind=list;count=0`.
- The spawn that triggered it: **instance `7301e749-a167-4e98-8d4c-5b0dcda92edc`** (`tester`, name `r1-frontdoor-tester`, created 2026-11-27T20:41:36.927Z). DB row: **no `spawned_from_snapshot_id`, no `snapshot_digest`** → it ran **COLD** although a **1.2-day-old, perfectly good** tester-space snapshot existed and was the space's top hit.
- **What the caller sees:** the spawn tool's string return carries `[snapshot] started: cold — No matching snapshot (searched: <task text, 80-char trim>; reason: no-hit)`. The child receives **no digest at all**. The only trace of the real cause is a WARNING line in the daemon log; nothing surfaces it to the parent or the child, and no counter counts it.
- **Rate:** **1 of 41** stage-3-reaching warm-path searches (**2.4%**) ended this way; **1 of 170** eligible spawns (**0.6%**). Cost per occurrence: one lost warm start with a good snapshot in hand.

---

## 6. THE HONESTY CHECK — is there ANY metric that says a snapshot was USEFUL?

**No. Zero, anywhere. This is the finding.**

- **The house metric registry** (`daemon/checkpoint_metrics.py`, the registry behind `GET /api/metrics` and the `/api/metrics/{families,snapshot,series}` query door) registers **11 families** — `ensemble_checkpoint_list_total`, `ensemble_checkpoint_op_seconds`, `ensemble_checkpoint_read_ops_total`, `ensemble_checkpoint_read_rows_total`, `ensemble_checkpoint_read_bytes_total`, `ensemble_checkpoint_read_size_bucket_hits_total`, `ensemble_checkpoint_read_measurement_errors_total`, `ensemble_checkpoint_leak_signal_total`, `ensemble_checkpoint_read_size_bytes`, `ensemble_checkpoint_cache_hit_total`, `ensemble_checkpoint_cache_miss_total`, plus the cap/invalid/vocabulary counters. **Every one is checkpoint-related. There is not a single snapshot family.**
- **The only snapshot instrumentation that exists** is the `snapshot_usage_counters` table with exactly two scopes: `capture:agent:<agent_id>` (invocations) and `spawn:snapshot:<snapshot_id>` (consumptions). Both are **retrieval** counters. Neither has an outcome dimension, an outcome join, or a quality dimension. Plus two log lines (`[SnapshotCapture]`, `[SnapshotSpawnWarm]`).
- **The cost/correlation door is blocked by design.** `tool_usage_daily` (the token/cost door behind `GET /api/tool-usage/summary`) is keyed `(day, project_id, tool_name, agent_id)` and its migration freezes *"NAMES ONLY: no argument / argv / content / tool_call_id / instance / session column, ever"* — so it **cannot** be joined per-instance, and it carries **call counts, not tokens**.
- **No per-instance outcome table exists.** The live DB has no table holding per-instance input/output tokens, iteration counts, rework counts, or wall-clock; the compaction module computes token estimates in memory only (never persisted). The only per-instance fields that exist are `instances.status` and `instances.last_activity_at` — and nothing joins either to the warm flag.
- **Cost side — measured, and it is the wrong side.** Each capture logs its own cost: `[SnapshotCapture] {…, "wall_clock_s": 42.6–84.4, "approx_tokens_in": 15071–109541, "approx_tokens_out": 2186–4010}` (6 samples in the window; mean ≈ **83k input tokens**, ≈ **3.2k output tokens**, ≈ **63 s wall** per capture). 31 of 60 captured snapshots are `TimeoutError` failures — i.e. **half the capture spend produced nothing**.
- **Benefit side — never measured.** There is no "warm vs cold" comparison of tokens, latency, iterations, reworks, or completion rate for the same kind of work. The subsystem can prove what it **spends**; it cannot prove what it **saves**. A subsystem that cannot show benefit cannot be shown to work.

**What would have to exist to build a usefulness metric (named):**

1. A per-instance outcome table — e.g. `instance_outcome_facts(instance_id, project_id, agent_id, warm_flag, spawned_from_snapshot_id, task_kind, turns, llm_in_tokens, llm_out_tokens, wall_clock_s, rework_count, completion_status)` — written at instance terminal transition. Nothing equivalent exists today.
2. **OR** an `instance_id` (and a tokens) column on `tool_usage_daily` — currently forbidden by the frozen schema invariant in `20261121_020000_create_tool_usage_daily.sql`; the invariant would have to be relaxed deliberately.
3. **AND** a Prometheus family in `daemon/checkpoint_metrics.py`, e.g. `ensemble_snapshot_warm_outcome_total{agent,outcome,warm}` — the registry has no snapshot family to extend.
4. **AND** a per-search stage family (`stage1_reached_total`, `stage2_reached_total`, `stage3_reached_total`, `stage3_answered_total`, `stage3_deferred_total`, `search_zero_result_total`) — the search service emits no counters at all; today only a WARNING log distinguishes the paths.
5. **AND** a "lesson landed" marker (a counter incremented when the injected digest block is actually read/acted on). There is currently **no proxy** for "the lesson was used" — not even a citation-mention counter.

---

## 7. DURABILITY + STORAGE

- **Where they physically live:** **PostgreSQL only** (the durable tier). Live tables: `snapshots` (60 rows; digest is a **JSONB** column), `snapshot_embeddings` (240 rows / 29 snapshots; JSONB float vectors), `snapshot_usage_counters` (26 rows). The captured body is never written to disk.
- **No file-side payload.** A `find` over `/home/nea/agents-ensemble` (excluding unrelated test/evidence fixtures) returns **no** snapshot body file; `releases/v0.32.3/` contains only `agents/ config.yaml daemon/ ensemble-prod frontend/ guidelines/ launcher.sh manifest.json plugins/ scripts/ tool-usage-artifacts/`. ⇒ **The house precedent ("a durable artifact written into an evictable release directory and silently deleted by retention") does NOT apply to snapshots.** Release-directory retention touches no snapshot state.
- **Retention story: THERE IS NONE — and that is deliberate-looking but unbounded.** `SnapshotRepository` exposes no delete method at all (`create_with_embeddings`, `create_successor`, `set_status`, `get`, `get_embeddings`, `add_embedding`, `list_active_by_project`, `list_with_filters`, `find_by_status`, `latest_for_target`, `count_by_project`, `filter_by_tags`, `update_capture_result`, `mark_orphaned_running_interrupted`, `stamp_agent_space_key`, `rows_missing_agent_space`). Status transitions only (`active → superseded` / `failed`). **Expiry is computed at query time** (age ≥ 30d ⇒ `expired` ⇒ refuses to warm), never enforced as a delete.
  - Consequence: rows accumulate forever — 60 rows in 56 days at ~6.7/week ⇒ ~350/yr at the current rate. Cheap in the durable tier, but it also means the **33 NULL-key rows and the 31 failed rows are permanent dead weight** that the automatic path can never reach and no job will ever reclaim.

---

## 8. THE EMPEROR'S HYPOTHESIS — "snapshots REUSE STATE but do not carry LESSONS"

**Verdict: REFUTED at the mechanism/content level, CONFIRMED at the effect level.** The subsystem is a lesson *carrier* that is wired to one lane, delivers to a quarter of eligible spawns, and has no instrument that could tell you whether it helped.

**Evidence AGAINST the hypothesis (the lessons ARE carried):**

- The digest's 8 R11 lesson sections are **populated**: of 28 active snapshots, 26 have non-empty `gotchas` / `decisions` / `conventions` / `judgment_calls` / `open_threads` / `artifact_refs`, 21 have `workflow_refinements`, 24 have `worked_vs_wasted`. Means per active snapshot: **8.2 gotchas, 5.0 decisions, 6.0 conventions, 4.9 judgment calls, 3.8 workflow refinements, 5.3 worked-vs-wasted ≈ 33 lesson items**.
- The content is genuinely transferable, not state: the most-reused snapshot's gotchas are house-level lessons (`env -u POSTGRES_*` is a silent no-op; `LC_ALL=C` on BOTH `sort` and `comm`; the vacuous-empty-digest signature; "never hand-roll slow runners"). These are exactly "a senior knows what a junior has to be told".
- The design intent is explicit and prompt-enforced: `R11_STEERING_BLOCK` = *"Distill this instance's EXPERIENCE, not its transcript … Flag timeless system knowledge for promotion (`promote-to-kb:`)"*. **23 of 28** active snapshots carry a `promote-to-kb:` marker.
- The lessons are **delivered whole**: `instance_metadata["snapshot_digest"]` → `context_messages._build_snapshot_digest_message` renders provenance + task summary + all 8 sections into the warm child's turn-1 context, capped at 25k tokens. The six consumed digests are **9.4k–14.9k chars (≈2.3k–3.7k tokens)** — far under the ceiling, so **nothing is truncated**.

**Evidence FOR the hypothesis (the lessons do not reach the work, and nothing shows they helped):**

- **Reach:** 40 of 170 eligible spawns (**23.5%**) received any digest. The developer family received **none** (0/95) — structurally impossible, since `developer`/`developer[v2]` hold no `snapshot_create` grant, so their space has never held a row.
- **Lanes:** every digest in the live DB is a **tester-lane** artifact. The "experience" is lane-local; the developer/sonic lanes cannot contribute to it or consume it.
- **No effect evidence (§6):** retrieval is instrumented; **use is not instrumented at all**. Nothing correlates a warm start with fewer iterations, fewer reworks, lower token cost, or shorter wall clock. "Carries lessons" is a mechanism claim with **zero** effect evidence.
- **One-sided ledger:** each capture costs ≈ **83k input tokens** and ≈ **63 s wall**, and half of all captures are TimeoutError failures; no saving is measured on the other side. The house cannot currently answer "is this worth it?".
- **Re-captured, not accumulated:** 60 rows from 74 invocations; the R9 REUSE verdict suppresses near-duplicates; there is no step that merges lessons into a durable per-lane canon beyond an unmeasured `promote-to-kb:` marker.
- **Two silent post-capture drops:** the D8 project scope (27 of 125 DB-surviving eligible spawns) and the stage-3 id-resolution drop (1 of 41 stage-3 searches) both discard captured lessons that were good enough to use.

---

## 9. RANKED GAPS AND WHAT EACH WOULD COST TO CLOSE

| # | Gap | Evidence | Cost to close | Payoff |
|---|---|---|---|---|
| **G1** | **No usefulness metric anywhere** (Q6) | registry: 11 families, 0 snapshot; no per-instance outcome table | 1 table + 1 writer at instance-terminal + 1 query (+1 Prometheus family) ≈ **1 lane-day** | Unblocks every other question; without it the subsystem can never be shown to work |
| **G2** | **Producer/consumer grant inversion** (Q2) — developer/developer[v2]/sonic-* consume but can never produce | 0 snapshots in those spaces, ever; 0/95 developer warm | add `snapshot_create`/`snapshot_search` to 4 `meta.json` allow-lists + a capture-quality gate ≈ **0.5 lane-day**. Needs a rate limit (≈83k tokens/capture) | Converts 0% → potentially ~70% warm for the busiest lane |
| **G3** | **Stage-3 empty-selection class** (Q5b) — a good snapshot lost to a hallucinated id | 2026-11-27T20:41:36Z live; 1/41 stage-3 searches | on an empty pick, fall back to the stage-2 order (the same treatment the malformed path already gets) ≈ **0.25 lane-day** | Highest benefit per byte in this list |
| **G4** | **Stage-2 embedding endpoint 404** (Q3) | 2 failures 2026-12-01 00:55Z / 01:41Z | fix `EMBEDDING_BASE_URL`/model for the snapshot embedding service, or accept BM25-only ≈ **0.25 lane-day** | Restores the cosine signal; whether it is still broken now is UNKNOWN (last failure 2026-12-01) |
| **G5** | **No stage counters on the search path** (Q3) | stage-1 reach and zero-result attribution UNKNOWN | 3 counters + 1 metric family ≈ **0.5 lane-day** | Turns "UNKNOWN" into measured; prerequisite for G1 |
| **G6** | **Cross-project warm starts silently dropped** (Q2) | 27/125 DB-surviving eligible spawns, 0 warm | either widen scope (a leak surface) or inherit the task's project ≈ **0.5 lane-day + a security decision** | ~22% of eligible spawns |
| **G7** | **55% of the corpus is unreachable + no retention** (Q1/Q7) | 33 NULL-key rows, 31 failed rows, no delete path | backfill/cleanup sweep + optional TTL job ≈ **0.5 lane-day** | Reclaims dead weight; makes the space's signal-to-noise honest |
| **G8** | **Capture failure has no monitor** (Q1) | 31 TimeoutErrors, 81.3% failure in W47, nothing counts failures | 1 counter + 1 alert ≈ **0.25 lane-day** | Prevents a silent repeat of the W47 storm |
| **G9** | **Single-snapshot dominance** (§4) | 1 snapshot served 22/40 warm starts | a freshness/recency tie-break in the Stage-1 ranking ≈ **0.25 lane-day** | Stops the space degenerating into one stale artifact |

---

## 10. METHOD NOTES — what is UNKNOWN and the probe that would settle it

| UNKNOWN | Why | Probe that would settle it |
|---|---|---|
| Exact stage-1 (BM25) reach count | no counter on the path | add a counter at the stage-1 return; or instrument a replay harness over the captured task texts |
| Exact per-stage zero-result attribution | same | same counter |
| Whether the stage-2 embedding 404 is still live | last failure 2026-12-01 01:41Z; no success/failure counter | one read-only probe of the embedding endpoint used by `snapshot_embedding_service` (no write, no capture) |
| Whether the v0.29.8 malformed→stage-2 fallback works at runtime | 0 malformed responses in the window | a read-only unit exercise of `_llm_select` with a malformed response (test scope only; no production mutation) |
| Whether a promoted lesson ever reached the KB | the `promote-to-kb:` marker exists in 23/28 digests; the KB side is another lane's scope | KB-side read (out of this lane's scope) |
| The 15 warm instances GC'd from `instances` | instance rows are pruned | the `[SnapshotSpawnWarm]` log lines (used here) + the durable `snapshot_usage_counters` |
| Whether `tool_usage_daily` would support a warm/cold join | it has no `instance_id` and no token columns | schema read (done) — the answer is NO without a schema change |

**Numbers that are durable vs numbers that are windowed.** Durable (survive process restart): the `snapshots` / `snapshot_embeddings` / `snapshot_usage_counters` rows and the `instances` rows. Windowed (log-retention-bound, ~6 files × 10 MB ≈ 7.06 days here): the per-spawn and per-search log lines. The live log retention (6 files × 10 MB ≈ **7.06 days**) is the binding limit on Q2/Q3 precision — **the 7/30/90-day windows for CONSUMPTION and SEARCH are therefore measured from durable counters where possible (Q2: 235 warm starts, exact) and are UNKNOWN beyond the counter's own history for the log-only series (Q3 per-stage)**.

---

## Appendix A — exact surfaces probed (2026-12-02)

| Surface | Identity |
|---|---|
| Live daemon | pid 85173, `exe=/home/nea/agents-ensemble/releases/v0.32.3/ensemble-prod`, started 2026-12-02T00:55:54Z (checked 02:30Z) |
| Live manifest | `/home/nea/agents-ensemble/releases/v0.32.3/manifest.json` — v0.32.3, staged 2026-12-01T21:43:22Z, source_commit `7f165db8`, binary_sha256 `5a9577b8…` (**matches the on-disk file**) |
| Live DB | PostgreSQL 18.4 @ 10.44.0.2:5432, db `ensemble_prod`, user `ensemble` — **confirmed identical to the running daemon's `POSTGRES_*`** (read from `/proc/85173/environ`) |
| Live logs | `/home/nea/agents-ensemble/data/logs/ensemble.log{,.1..5}` — 6 files ≈ 57 MB, window **2026-11-26T01:03:00Z → 2026-12-02T02:34:02Z (7.06 d)** — boundaries pinned by joining each file's first/last `Spawning instance` id to `instances.created_at`, NOT by file mtime |
| Live config | `/home/nea/agents-ensemble/current/config.yaml` (v0.32.3); `.env` (**variable NAMES only** were read) |
| Live registry | `/home/nea/agents-ensemble/releases/v0.32.3/agents/*/meta.json` — `snapshot_enabled` + `tools.allow` |
| Source | repo `/home/nea/ensemble-src`, tag `v0.32.3` / commit `7f165db8` |
| Skill/snapshot core | `daemon/services/snapshot_{search,executor,metrics}_service.py`, `daemon/tools/snapshot_tools.py`, `daemon/tools/instance.py`, `daemon/repositories/snapshot/`, `daemon/services/context_messages.py`, `daemon/checkpoint_metrics.py` |

## Appendix B — the key ids cited

- Warm-consumed snapshots: `0fdabce3` (22 warm), `15faa8ea` (8), `3a68c1ff` (15), `77e91f98` (26), `5c280200` (2), `f8a8d89e` (4) — all `agent_space_key='tester'`.
- The stage-3-empty spawn: `7301e749-a167-4e98-8d4c-5b0dcda92edc` (tester, `r1-frontdoor-tester`, 2026-11-27T20:41:36Z) — no `spawned_from_snapshot_id`, no `snapshot_digest`.
- The hallucinated id: `0fdabce3-478f-4ae9-bf35-884b50d4875b` (real: `…-584b50d4875b`).
